"""DNS 解析、节点缓存与健康检查。"""

from __future__ import annotations

import json
import logging
import os
import socket
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

LOG = logging.getLogger("steamgithub")
DOH_ENDPOINTS = (
    "https://doh.pub/dns-query",
    "https://dns.alidns.com/resolve",
    "https://doh.360.cn/resolve",
)
DOH_FALLBACK = ("https://dns.google/resolve",)
DOH = DOH_ENDPOINTS[0]
SSL = ssl.create_default_context()
CONNECT_TIMEOUT = 2.0
REQUEST_TIMEOUT = 3.0
CACHE_LOCK = threading.Lock()
VALIDATED: dict[str, tuple[str, float]] = {}
VALID_TTL = 60.0
FRESH: dict[str, tuple[list[str], float]] = {}
FRESH_TTL = 30.0
HEALTHY: dict[str, tuple[list[str], float]] = {}
HEALTHY_TTL = 10.0
BAD_IPS: dict[str, dict[str, float]] = {}
BAD_TTL = 10.0
DOMAIN_LOCKS: dict[str, threading.Lock] = {}
GITHUB_IPS = (
    "20.205.243.166",
    "140.82.114.3",
    "140.82.114.4",
    "20.27.177.113",
    "20.247.166.64",
    "140.82.112.3",
    "140.82.113.3",
    "140.82.116.3",
    "140.82.121.3",
    "192.30.255.112",
    "192.30.255.113",
    "20.6.7.17",
)
DOMAINS = ("github.com", "www.github.com")


def cache_path() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "steamgithub" / "nodes.json"


def load_nodes() -> dict[str, str]:
    try:
        with CACHE_LOCK:
            data = json.loads(cache_path().read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_node(domain: str, addr: str) -> None:
    with CACHE_LOCK:
        path = cache_path()
        data = {}
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            pass
        data[domain] = addr
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data), encoding="utf-8")
        except OSError as exc:
            LOG.debug("cache save failed: %s", exc)


def domain_lock(domain: str) -> threading.Lock:
    """同一域名只允许一个线程执行健康检查，避免并发重复探测。"""
    with CACHE_LOCK:
        return DOMAIN_LOCKS.setdefault(domain, threading.Lock())


def bad_addrs(domain: str) -> set[str]:
    """返回短期内连接失败、暂时不应复用的节点。"""
    with CACHE_LOCK:
        marked = BAD_IPS.get(domain, {})
        now = time.monotonic()
        for addr in [addr for addr, at in marked.items() if now - at >= BAD_TTL]:
            marked.pop(addr, None)
        return set(marked)


def mark_bad(domain: str, addr: str) -> None:
    """连接失败后立即隔离节点，并清除它的有效缓存。"""
    if not addr:
        return
    with CACHE_LOCK:
        BAD_IPS.setdefault(domain, {})[addr] = time.monotonic()
        memo = VALIDATED.get(domain)
        if memo and memo[0] == addr:
            VALIDATED.pop(domain, None)
        HEALTHY.pop(domain, None)


def invalidate(domain: str) -> None:
    """节点切换前清除内存中的有效标记和解析结果。"""
    with CACHE_LOCK:
        VALIDATED.pop(domain, None)
        FRESH.pop(domain, None)
        HEALTHY.pop(domain, None)


def set_validated(domain: str, addr: str) -> None:
    with CACHE_LOCK:
        if addr in BAD_IPS.get(domain, {}):
            return
        VALIDATED[domain] = (addr, time.monotonic())


def validated_addr(domain: str) -> str:
    with CACHE_LOCK:
        memo = VALIDATED.get(domain)
    if memo and time.monotonic() - memo[1] < VALID_TTL:
        return memo[0]
    return ""


def resolve(domain: str, typ: str) -> list[str]:
    """从多个 DoH 端点汇总记录，任一端点可用即可。"""
    result: list[str] = []
    seen: set[str] = set()
    for base in DOH_ENDPOINTS:
        url = f"{base}?{urlencode({'name': domain, 'type': typ})}"
        try:
            with urlopen(url, timeout=3) as response:
                answers = json.load(response).get("Answer", [])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            LOG.debug("DoH %s %s failed: %s", base, domain, exc)
            continue
        want = 28 if typ == "AAAA" else 1
        for answer in answers:
            addr = answer.get("data")
            if answer.get("type") == want and addr and addr not in seen:
                seen.add(addr)
                result.append(addr)
        if len(result) >= 2:
            break
    if not result:
        for base in DOH_FALLBACK:
            url = f"{base}?{urlencode({'name': domain, 'type': typ})}"
            try:
                with urlopen(url, timeout=2) as response:
                    answers = json.load(response).get("Answer", [])
            except (OSError, ValueError, KeyError, TypeError) as exc:
                LOG.debug("DoH fallback %s %s failed: %s", base, domain, exc)
                continue
            want = 28 if typ == "AAAA" else 1
            for answer in answers:
                addr = answer.get("data")
                if answer.get("type") == want and addr and addr not in seen:
                    seen.add(addr)
                    result.append(addr)
            if result:
                break
    return result


def system_ips(domain: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(domain, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        LOG.debug("system DNS %s failed: %s", domain, exc)
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def fresh_addrs(domain: str) -> list[str]:
    """短时间内复用解析结果，避免每次 CONNECT 都重新查询 DoH。"""
    with CACHE_LOCK:
        memo = FRESH.get(domain)
    if memo and time.monotonic() - memo[1] < FRESH_TTL:
        return list(memo[0])
    addrs: list[str] = []
    try:
        addrs += resolve(domain, "A")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.debug("DoH %s failed: %s", domain, exc)
    addrs += system_ips(domain)
    unique = list(dict.fromkeys(addr for addr in addrs if addr))
    with CACHE_LOCK:
        FRESH[domain] = (unique, time.monotonic())
    return unique


def select_candidates(domain: str, exclude: str = "") -> list[str]:
    """按优先级返回去重后的候选节点：有效缓存 → 当前 DNS → 磁盘缓存 → 静态 IP。"""
    bad = bad_addrs(domain)
    seen: set[str] = set()
    result: list[str] = []

    def add(addr: str) -> None:
        if addr and addr != exclude and addr not in bad and addr not in seen:
            seen.add(addr)
            result.append(addr)

    add(validated_addr(domain))
    for addr in fresh_addrs(domain):
        add(addr)
    add(load_nodes().get(domain, ""))
    for addr in GITHUB_IPS:
        add(addr)
    return result


def tls_ok(addr: str, host: str) -> bool:
    """TCP + TLS(SNI) 探测；HTTP 状态码由真实请求决定，不作为节点健康标准。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host),
        ):
            return True
    except (OSError, ValueError):
        return False


def http_status(addr: str, host: str) -> str:
    """返回一次 TCP + TLS(SNI) + HTTP 请求的状态行，失败返回空字符串。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host) as tls,
        ):
            tls.settimeout(REQUEST_TIMEOUT)
            tls.sendall(
                f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
            )
            return tls.recv(4096).split(b"\r\n", 1)[0].decode("latin-1")
    except (OSError, ValueError):
        return ""


def reachable(addr: str, host: str, success_only: bool = False) -> bool:
    """完整检查：TCP + TLS(SNI) + HTTP 响应；4xx/5xx 也证明节点可达。"""
    parts = http_status(addr, host).split()
    if len(parts) < 2 or not parts[0].startswith("HTTP/1."):
        return False
    try:
        status = int(parts[1])
    except ValueError:
        return False
    return 100 <= status < 600 and (not success_only or 200 <= status < 400)


def http_ok(addr: str, host: str) -> bool:
    """Watchdog 使用的严格状态检查。"""
    return reachable(addr, host, success_only=True)


def first_reachable(addrs: list[str], host: str) -> str:
    """并发探测并返回最快通过 TLS 检查的节点。"""
    if not addrs:
        return ""
    with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
        tasks = {pool.submit(tls_ok, addr, host): addr for addr in addrs}
        for future in as_completed(tasks):
            addr = tasks[future]
            try:
                ok = future.result()
            except OSError:
                ok = False
            if ok:
                for task in tasks:
                    task.cancel()
                return addr
    return ""


def healthy_candidates(domain: str, exclude: str = "") -> list[str]:
    """返回短期内通过 TLS 检查的全部候选，供连接失败时逐个回退。"""
    with CACHE_LOCK:
        memo = HEALTHY.get(domain)
    if memo and time.monotonic() - memo[1] < HEALTHY_TTL:
        return [addr for addr in memo[0] if addr != exclude]

    addrs = select_candidates(domain, exclude)
    healthy: list[str] = []
    if addrs:
        with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
            tasks = {pool.submit(tls_ok, addr, domain): addr for addr in addrs}
            for future in as_completed(tasks):
                addr = tasks[future]
                try:
                    ok = future.result()
                except OSError:
                    ok = False
                if ok:
                    healthy.append(addr)
    with CACHE_LOCK:
        HEALTHY[domain] = (healthy, time.monotonic())
    return healthy


def select(domain: str, exclude: str = "") -> str:
    """从健康候选中选出第一个节点，并保留其余节点用于回退。"""
    addrs = healthy_candidates(domain, exclude)
    if not addrs:
        return ""
    save_node(domain, addrs[0])
    set_validated(domain, addrs[0])
    return addrs[0]


def ip(domain: str, exclude: str = "") -> str:
    """同一域名串行选点，避免多线程重复探测与缓存互相覆盖。"""
    with domain_lock(domain):
        return select(domain, exclude)


def test() -> None:
    host = "github.com"
    for addr in healthy_candidates(host):
        line = http_status(addr, host)
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("HTTP/1."):
            save_node(host, addr)
            set_validated(host, addr)
            print(f"{host} -> {addr}: {line}")
            return
    raise RuntimeError("DNS 解析/健康检查失败：github.com 无可用节点")
