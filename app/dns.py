"""多 DoH 选点、健康候选缓存与失败节点隔离。"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import random
import socket
import ssl
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

LOG = logging.getLogger("steamgithub")
DNS_SERVERS = ("223.5.5.5", "119.29.29.29", "114.114.114.114")
DOH_SERVERS = (
    ("https://doh.pub/dns-query", 3.0),
    ("https://dns.alidns.com/resolve", 3.0),
    ("https://doh.360.cn/resolve", 3.0),
    ("https://dns.google/resolve", 2.0),
)
SSL = ssl.create_default_context()
CONNECT_TIMEOUT = 2.0
REQUEST_TIMEOUT = 3.0
CACHE_LOCK = threading.Lock()
FRESH: dict[str, tuple[list[str], float]] = {}
FRESH_TTL = 30.0
HEALTHY: dict[str, tuple[list[str], float]] = {}
HEALTHY_TTL = 30.0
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
        data = json.loads(cache_path().read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_node(domain: str, addr: str) -> None:
    try:
        data = load_nodes()
        data[domain] = addr
        path = cache_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError as exc:
        LOG.debug("cache save failed: %s", exc)


def bad_addrs(domain: str) -> set[str]:
    with CACHE_LOCK:
        marked = BAD_IPS.get(domain, {})
        now = time.monotonic()
        for addr in [addr for addr, at in marked.items() if now - at >= BAD_TTL]:
            marked.pop(addr, None)
        return set(marked)


def mark_bad(domain: str, addr: str) -> None:
    """连接失败后隔离节点，并让下次请求重新探测。"""
    if not addr:
        return
    with CACHE_LOCK:
        BAD_IPS.setdefault(domain, {})[addr] = time.monotonic()
        HEALTHY.pop(domain, None)


def invalidate(domain: str) -> None:
    """Watchdog 轮换时清除所有内存缓存。"""
    with CACHE_LOCK:
        FRESH.pop(domain, None)
        HEALTHY.pop(domain, None)


def is_local(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return True
    return ip.is_loopback or ip.is_unspecified or ip.is_link_local


def resolve(domain: str) -> list[str]:
    """从多个 DoH 端点汇总 A 记录，任一端点可用即可。"""
    result: list[str] = []
    for base, timeout in DOH_SERVERS:
        url = f"{base}?{urlencode({'name': domain, 'type': 'A'})}"
        try:
            with urlopen(url, timeout=timeout) as response:
                answers = json.load(response).get("Answer", [])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            LOG.debug("DoH %s failed: %s", base, exc)
            continue
        for answer in answers:
            addr = answer.get("data")
            if answer.get("type") == 1 and addr and addr not in result:
                result.append(addr)
        if len(result) >= 2:
            break
    return result


def _dns_packet(domain: str) -> tuple[int, bytes]:
    query_id = random.randrange(65536)
    question = (
        b"".join(
            bytes([len(part)]) + part.encode() for part in domain.rstrip(".").split(".")
        )
        + b"\0"
    )
    packet = struct.pack(">HHHHHH", query_id, 0x0100, 1, 0, 0, 0)
    return query_id, packet + question + struct.pack(">HH", 1, 1)


def _skip_name(data: bytes, pos: int) -> int:
    while True:
        length = data[pos]
        if length == 0:
            return pos + 1
        if length & 0xC0:
            return pos + 2
        pos += 1 + length


def udp_resolve(domain: str) -> list[str]:
    """直接向可信 DNS 查询 A 记录，绕开被 hosts 改写的系统解析器。"""
    query_id, packet = _dns_packet(domain)
    result: list[str] = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2)
    try:
        for server in DNS_SERVERS:
            try:
                sock.sendto(packet, (server, 53))
                data, _ = sock.recvfrom(4096)
            except OSError as exc:
                LOG.debug("DNS %s failed: %s", server, exc)
                continue
            if len(data) < 12 or struct.unpack(">H", data[:2])[0] != query_id:
                continue
            count = struct.unpack(">H", data[6:8])[0]
            pos = _skip_name(data, 12) + 4
            for _ in range(count):
                pos = _skip_name(data, pos)
                if pos + 10 > len(data):
                    break
                typ, _, _, length = struct.unpack(">HHIH", data[pos : pos + 10])
                pos += 10
                address = data[pos : pos + length]
                pos += length
                if typ == 1 and length == 4:
                    addr = socket.inet_ntoa(address)
                    if addr not in result:
                        result.append(addr)
            if len(result) >= 2:
                break
    finally:
        sock.close()
    return result


def fresh_addrs(domain: str) -> list[str]:
    """DoH + 可信 UDP DNS；不使用系统解析器，避免解析回本机。"""
    with CACHE_LOCK:
        memo = FRESH.get(domain)
    if memo and time.monotonic() - memo[1] < FRESH_TTL:
        return list(memo[0])
    try:
        addrs = resolve(domain)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.debug("DoH %s failed: %s", domain, exc)
        addrs = []
    try:
        addrs += udp_resolve(domain)
    except OSError as exc:
        LOG.debug("UDP DNS %s failed: %s", domain, exc)
    unique = list(dict.fromkeys(addr for addr in addrs if not is_local(addr)))
    with CACHE_LOCK:
        FRESH[domain] = (unique, time.monotonic())
    return unique


def select_candidates(domain: str, exclude: str = "") -> list[str]:
    """有效节点 → DoH → 磁盘缓存 → 静态 IP。"""
    bad = bad_addrs(domain)
    result: list[str] = []

    def add(addr: str) -> None:
        if addr and addr != exclude and addr not in bad and addr not in result:
            result.append(addr)

    for addr in fresh_addrs(domain):
        add(addr)
    cached = load_nodes().get(domain, "")
    if not is_local(cached):
        add(cached)
    for addr in GITHUB_IPS:
        add(addr)
    return result


def http_status(addr: str, host: str) -> str:
    """一次 TCP + TLS(SNI) + HTTP 请求的状态行；失败返回空串。"""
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


def _status_code(line: str) -> int:
    parts = line.split()
    if len(parts) < 2 or not parts[0].startswith("HTTP/1.") or not parts[1].isdigit():
        return 0
    return int(parts[1])


def http_ok(addr: str, host: str) -> bool:
    """Watchdog 使用的严格检查。"""
    code = _status_code(http_status(addr, host))
    return 200 <= code < 400


def probe_ok(addr: str, host: str) -> bool:
    """HTTP 探测；4xx/5xx 也证明节点可达。"""
    return 100 <= _status_code(http_status(addr, host)) < 600


def healthy_candidates(domain: str, exclude: str = "") -> list[str]:
    """返回健康候选列表，供连接失败时逐个回退。"""
    with CACHE_LOCK:
        memo = HEALTHY.get(domain)
    if memo and time.monotonic() - memo[1] < HEALTHY_TTL:
        return [addr for addr in memo[0] if addr != exclude]

    addrs = select_candidates(domain, exclude)
    healthy: list[str] = []
    if addrs:
        with ThreadPoolExecutor(max_workers=min(8, len(addrs))) as pool:
            tasks = {pool.submit(probe_ok, addr, domain): addr for addr in addrs}
            for future in as_completed(tasks):
                addr = tasks[future]
                try:
                    ok = future.result()
                except OSError:
                    ok = False
                if ok:
                    healthy.append(addr)
                    if len(healthy) >= 3:
                        for task in tasks:
                            task.cancel()
                        break
    with CACHE_LOCK:
        HEALTHY[domain] = (healthy, time.monotonic())
    return healthy


def ip(domain: str, exclude: str = "") -> str:
    """选择首个健康节点；同一域名串行避免重复探测。"""
    with DOMAIN_LOCKS.setdefault(domain, threading.Lock()):
        addrs = healthy_candidates(domain, exclude)
        if not addrs:
            return ""
        save_node(domain, addrs[0])
        return addrs[0]


def test() -> None:
    host = "github.com"
    for addr in healthy_candidates(host):
        line = http_status(addr, host)
        if _status_code(line):
            save_node(host, addr)
            print(f"{host} -> {addr}: {line}")
            return
    raise RuntimeError("DNS 解析/健康检查失败：github.com 无可用节点")
