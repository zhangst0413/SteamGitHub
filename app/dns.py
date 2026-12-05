"""DNS 解析、HTTP(S) 健康检查与节点切换候选。"""

from __future__ import annotations

import json
import logging
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode
from urllib.request import urlopen

LOG = logging.getLogger("github-hosts")
DOH = "https://doh.pub/dns-query"
SSL = ssl.create_default_context()
CONNECT_TIMEOUT = 2.0
REQUEST_TIMEOUT = 4.0
GITHUB_IPS = (
    "140.82.112.3",
    "140.82.113.3",
    "140.82.114.3",
    "140.82.116.3",
    "140.82.121.3",
    "192.30.255.112",
)
FASTLY_IPS = (
    "185.199.108.153",
    "185.199.109.153",
    "185.199.110.153",
    "185.199.111.153",
    "185.199.108.133",
    "185.199.109.133",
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


def resolve(domain: str, typ: str) -> list[str]:
    """从 DoH 获取指定类型的全部 A/AAAA 记录。"""
    url = f"{DOH}?{urlencode({'name': domain, 'type': typ})}"
    with urlopen(url, timeout=6) as response:
        answers = json.load(response).get("Answer", [])
    want = 28 if typ == "AAAA" else 1
    return [a["data"] for a in answers if a.get("type") == want and a.get("data")]


def system_ips(domain: str) -> list[str]:
    """系统 DNS 作为兜底；它本身被污染时也会被健康检查拒绝。"""
    try:
        infos = socket.getaddrinfo(domain, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        LOG.debug("system DNS %s failed: %s", domain, exc)
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def reachable(addr: str, host: str) -> bool:
    """验证节点：TCP 443 + TLS(SNI) + HTTP 响应行，三者都正常才可用。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host) as tls,
        ):
            tls.settimeout(REQUEST_TIMEOUT)
            tls.sendall(
                f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
            )
            line = tls.recv(4096).split(b"\r\n", 1)[0]
            return line.startswith(b"HTTP/")
    except OSError:
        return False


def first_reachable(addrs: list[str], host: str) -> str:
    """并发验证同一来源的候选 IP，返回最快可用地址。"""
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
    """DoH A → 系统 DNS → 静态 GitHub/Fastly IP；均经健康检查。"""
    sources: list[list[str]] = []
    try:
        sources.append(resolve(domain, "A"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.debug("DoH %s failed: %s", domain, exc)
    sources.append(system_ips(domain))
    sources.append(list(GITHUB_IPS if domain == "github.com" else FASTLY_IPS))
    for addrs in sources:
        addrs = [addr for addr in addrs if addr != exclude]
        if addr := first_reachable(addrs, domain):
            return addr
    return ""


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
