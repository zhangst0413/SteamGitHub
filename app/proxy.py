"""本地 HTTP CONNECT 代理：GitHub 走 DoH 节点，其他域名直连或走原上游代理。"""

from __future__ import annotations

import logging
import socket
import threading
from urllib.parse import urlsplit

from app import dns
from app.system_proxy import SystemProxy, upstream_hostport

LOG = logging.getLogger("steamgithub")
GITHUB_SUFFIXES = (
    "github.com",
    "githubusercontent.com",
    "githubassets.com",
    "github.dev",
    "github.io",
)
CHUNK = 65536


def is_github(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == s or host.endswith("." + s) for s in GITHUB_SUFFIXES)


def _pipe(src: socket.socket, dst: socket.socket) -> int:
    total = 0
    try:
        while True:
            data = src.recv(CHUNK)
            if not data:
                break
            dst.sendall(data)
            total += len(data)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    return total


class ProxyServer:
    def __init__(self, system: SystemProxy | None = None) -> None:
        self.system = system or SystemProxy()
        self.sock: socket.socket | None = None
        self.port = 0
        self.upstream = ""
        self.nodes: dict[str, str] = {}
        self._clients: set[socket.socket] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self.sock:
            return
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(32)
        try:
            self.upstream = self.system.apply(sock.getsockname()[1])
        except Exception:
            sock.close()
            raise
        self.sock = sock
        self.port = int(sock.getsockname()[1])
        threading.Thread(target=self._accept, daemon=True).start()
        LOG.info("proxy listening on 127.0.0.1:%s", self.port)

    def stop(self) -> None:
        self.system.restore()
        sock, self.sock = self.sock, None
        if sock:
            sock.close()
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            client.close()
        self.upstream = ""

    def status(self) -> dict:
        return {
            "enabled": self.sock is not None,
            "hosts_path": f"127.0.0.1:{self.port}" if self.sock else "",
        }

    def rotate(self, domains: tuple[str, ...] = ("github.com",)) -> bool:
        """只轮换指定域名，避免一次故障重探全部 GitHub 域名。"""
        changed = False
        for host in domains:
            old = self.nodes.get(host, "")
            dns.invalidate(host)
            new = dns.ip(host, exclude=old)
            if new and new != old:
                self.nodes[host] = new
                changed = True
        return changed

    def healthy(self) -> bool:
        addr = self.nodes.get("github.com") or dns.load_nodes().get("github.com", "")
        return bool(addr) and dns.http_ok(addr, "github.com")

    def _accept(self) -> None:
        while self.sock:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            with self._lock:
                self._clients.add(client)
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    @staticmethod
    def _read_headers(sock: socket.socket) -> bytes:
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            chunk = sock.recv(4096)
            if not chunk:
                return b""
            buf += chunk
        return buf

    def _connect(self, host: str, port: int) -> socket.socket | None:
        if is_github(host):
            addr = dns.ip(host)
            if not addr:
                return None
            self.nodes[host] = addr
            try:
                return socket.create_connection((addr, port), timeout=5)
            except OSError as exc:
                LOG.debug("connect %s via %s failed: %s", host, addr, exc)
                dns.mark_bad(host, addr)
                self.nodes.pop(host, None)
                return None
        if self.upstream:
            up = socket.create_connection(upstream_hostport(self.upstream), timeout=5)
            up.sendall(
                f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode()
            )
            response = self._read_headers(up)
            if (
                not response.startswith(b"HTTP/1.1 200")
                and b" 200 " not in response.split(b"\r\n", 1)[0]
            ):
                up.close()
                return None
            return up
        return socket.create_connection((host, port), timeout=5)

    def _handle(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        try:
            buf = self._read_headers(client)
            if not buf:
                return
            parts = buf.split(b"\r\n", 1)[0].decode("latin-1").split()
            if len(parts) < 2:
                return
            method, target = parts[0].upper(), parts[1]

            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                upstream = self._connect(host, int(port or 80))
                if not upstream:
                    client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                    return
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                transferred = self._relay(client, upstream)
                if transferred == 0 and is_github(host):
                    dns.mark_bad(host, self.nodes.pop(host, ""))
                return

            parsed = urlsplit(target)
            host = parsed.hostname or ""
            if not host:
                for line in buf.split(b"\r\n")[1:]:
                    if line.lower().startswith(b"host:"):
                        host = line.split(b":", 1)[1].decode("latin-1").strip()
                        break
            port = parsed.port or 80
            if not host:
                client.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
                return

            if self.upstream:
                upstream = socket.create_connection(
                    upstream_hostport(self.upstream), timeout=5
                )
                upstream.sendall(buf)
            else:
                upstream = self._connect(host, port)
                if not upstream:
                    client.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
                    return
                path = parsed.path or "/"
                if parsed.query:
                    path += "?" + parsed.query
                version = parts[2] if len(parts) > 2 else "HTTP/1.1"
                head, _, body = buf.partition(b"\r\n\r\n")
                lines = head.split(b"\r\n")
                lines[0] = f"{method} {path} {version}".encode("latin-1")
                upstream.sendall(b"\r\n".join(lines) + b"\r\n\r\n" + body)
            transferred = self._relay(client, upstream)
            if transferred == 0 and is_github(host):
                dns.mark_bad(host, self.nodes.pop(host, ""))
        except (OSError, ValueError) as exc:
            LOG.debug("proxy handle failed: %s", exc)
        finally:
            for sock in (client, upstream):
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
            with self._lock:
                self._clients.discard(client)

    @staticmethod
    def _relay(a: socket.socket, b: socket.socket) -> int:
        thread = threading.Thread(target=_pipe, args=(a, b), daemon=True)
        thread.start()
        transferred = _pipe(b, a)  # b → a 是服务端响应方向
        thread.join(timeout=5)
        return transferred
