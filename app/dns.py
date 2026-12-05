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


def invalidate(domain: str) -> None:
    """节点切换前清除内存中的有效标记。"""
    VALIDATED.pop(domain, None)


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
    """完整检查：TCP + TLS(SNI) + HTTP 响应行都正常才算可用。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host) as tls,
        ):
            tls.settimeout(REQUEST_TIMEOUT)
            tls.sendall(
                f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
            )
            return tls.recv(4096).startswith(b"HTTP/")
    except OSError:
        return False


def http_ok(addr: str, host: str) -> bool:
    return reachable(addr, host)


def first_reachable(addrs: list[str], host: str) -> str:
    if not addrs:
        return ""
    with ThreadPoolExecutor(max_workers=min(4, len(addrs))) as pool:
        tasks = {pool.submit(reachable, addr, host): addr for addr in addrs}
        for future in as_completed(tasks):
            if future.result():
                for task in tasks:
                    task.cancel()
                return tasks[future]
    return ""


def ip(domain: str, exclude: str = "") -> str:
    """缓存 → DoH A → 系统 DNS → 静态 IP；健康检查只做优选，不作为硬门槛。"""
    memo = VALIDATED.get(domain)
    if memo and memo[0] != exclude and time.monotonic() - memo[1] < VALID_TTL:
        return memo[0]

    cached = load_nodes().get(domain, "")
    if cached and cached != exclude and reachable(cached, domain):
        VALIDATED[domain] = (cached, time.monotonic())
        return cached

    addrs = [cached]
    try:
        addrs += resolve(domain, "A")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.debug("DoH %s failed: %s", domain, exc)
    addrs += system_ips(domain)
    addrs += list(GITHUB_IPS if domain == "github.com" else FASTLY_IPS)
    addrs = list(dict.fromkeys(a for a in addrs if a and a != exclude))
    if not addrs:
        return cached if cached and cached != exclude else ""

    # 分批并发探测，只返回真正通过 HTTP 检查的节点；宁可 502，也不返回空响应节点。
    addr = first_reachable(addrs[:8], domain) or first_reachable(addrs[8:], domain)
    if not addr:
        return ""
    save_node(domain, addr)
    VALIDATED[domain] = (addr, time.monotonic())
    return addr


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
