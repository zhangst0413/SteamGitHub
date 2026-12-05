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
DOH = "https://doh.pub/dns-query"
SSL = ssl.create_default_context()
CONNECT_TIMEOUT = 2.0
REQUEST_TIMEOUT = 3.0
CACHE_LOCK = threading.Lock()
VALIDATED: dict[str, tuple[str, float]] = {}
VALID_TTL = 60.0
BAD_IPS: dict[str, dict[str, float]] = {}
BAD_TTL = 10.0
DOMAIN_LOCKS: dict[str, threading.Lock] = {}
GITHUB_IPS = (
    "140.82.114.3",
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
FASTLY_IPS = (
    "185.199.108.153",
    "185.199.109.153",
    "185.199.110.133",
    "185.199.111.133",
)
DOMAINS = (
    "github.com",
    "gist.github.com",
    "pages.github.com",
    "api.github.com",
    "raw.githubusercontent.com",
    "githubusercontent.com",
    "avatars.githubusercontent.com",
    "objects.githubusercontent.com",
    "github.githubassets.com",
    "github.dev",
    "github.io",
)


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


def invalidate(domain: str) -> None:
    """节点切换前清除内存中的有效标记。"""
    with CACHE_LOCK:
        VALIDATED.pop(domain, None)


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
    """从 DoH 获取指定类型的全部 A/AAAA 记录。"""
    url = f"{DOH}?{urlencode({'name': domain, 'type': typ})}"
    with urlopen(url, timeout=3) as response:
        answers = json.load(response).get("Answer", [])
    want = 28 if typ == "AAAA" else 1
    return [a["data"] for a in answers if a.get("type") == want and a.get("data")]


def system_ips(domain: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(domain, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        LOG.debug("system DNS %s failed: %s", domain, exc)
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def reachable(addr: str, host: str) -> bool:
    """完整检查：TCP + TLS(SNI) + HTTP 2xx/3xx 都正常才算可用。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host) as tls,
        ):
            tls.settimeout(REQUEST_TIMEOUT)
            tls.sendall(
                f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
            )
            line = tls.recv(4096).split(b"\r\n", 1)[0].split()
            return (
                len(line) >= 2
                and line[0].startswith(b"HTTP/1.")
                and 200 <= int(line[1]) < 400
            )
    except (OSError, ValueError, IndexError):
        return False


def http_ok(addr: str, host: str) -> bool:
    return reachable(addr, host)


def first_reachable(addrs: list[str], host: str) -> str:
    """并发探测并返回最快通过检查的节点。"""
    if not addrs:
        return ""
    with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
        tasks = {pool.submit(reachable, addr, host): addr for addr in addrs}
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


def select(domain: str, exclude: str = "") -> str:
    """有效内存缓存 → 当前 DNS → 磁盘缓存 → 静态 IP；失败节点短期隔离。"""
    bad = bad_addrs(domain)
    memo = validated_addr(domain)
    if memo and memo != exclude and memo not in bad:
        return memo

    cached = load_nodes().get(domain, "")
    fresh: list[str] = []
    try:
        fresh += resolve(domain, "A")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.debug("DoH %s failed: %s", domain, exc)
    fresh += system_ips(domain)

    seen: set[str] = set()

    def usable(addrs: list[str]) -> list[str]:
        result = []
        for addr in addrs:
            if addr and addr != exclude and addr not in bad and addr not in seen:
                seen.add(addr)
                result.append(addr)
        return result

    # 当前 DNS 优先，避免旧的静态缓存把慢节点长期锁定。
    for candidates in (
        usable(fresh),
        usable([cached]),
        usable(list(GITHUB_IPS if domain == "github.com" else FASTLY_IPS)),
    ):
        if not candidates:
            continue
        addr = first_reachable(candidates, domain)
        if addr:
            save_node(domain, addr)
            set_validated(domain, addr)
            return addr
    return ""


def ip(domain: str, exclude: str = "") -> str:
    """同一域名串行选点，避免多线程重复探测与缓存互相覆盖。"""
    with domain_lock(domain):
        return select(domain, exclude)


def test() -> None:
    host = "github.com"
    addr = ip(host)
    if not addr:
        raise RuntimeError("DNS 解析/健康检查失败：github.com 无可用节点")
    with (
        socket.create_connection((addr, 443), timeout=REQUEST_TIMEOUT) as sock,
        SSL.wrap_socket(sock, server_hostname=host) as tls,
    ):
        tls.sendall(
            f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
        )
        line = tls.recv(4096).split(b"\r\n", 1)[0].decode("latin-1")
    print(f"{host} -> {addr}: {line}")
