"""本地 443 TLS 转发器：hosts 负责引流，TLS 仍与 GitHub 端到端协商。"""

from __future__ import annotations

import logging
import socket
import threading

from app import dns

LOG = logging.getLogger("steamgithub")
HOST = "github.com"
PORT = 443
CHUNK = 65536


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


class HostsServer:
    def __init__(self) -> None:
        self.sock: socket.socket | None = None
        self.nodes: dict[str, str] = {}
        self._clients: set[socket.socket] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self.sock:
            return
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", PORT))
            sock.listen(128)
        except OSError:
            sock.close()
            raise
        self.sock = sock
        threading.Thread(target=self._accept, daemon=True).start()
        LOG.info("hosts tunnel listening on 127.0.0.1:%s", PORT)

    def stop(self) -> None:
        sock, self.sock = self.sock, None
        if sock:
            sock.close()
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            client.close()

    @property
    def running(self) -> bool:
        return self.sock is not None

    def healthy(self) -> bool:
        addr = self.nodes.get(HOST) or dns.load_nodes().get(HOST, "")
        return bool(addr) and dns.http_ok(addr, HOST)

    def rotate(self) -> bool:
        old = self.nodes.get(HOST, "")
        dns.invalidate(HOST)
        new = dns.ip(HOST, exclude=old)
        if not new or new == old:
            return False
        self.nodes[HOST] = new
        return True

    def _accept(self) -> None:
        while self.sock:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            with self._lock:
                self._clients.add(client)
            threading.Thread(target=self._handle, args=(client,), daemon=True).start()

    def _upstream(self) -> socket.socket | None:
        for addr in dns.healthy_candidates(HOST):
            try:
                upstream = socket.create_connection((addr, PORT), timeout=5)
            except OSError as exc:
                LOG.debug("connect %s via %s failed: %s", HOST, addr, exc)
                dns.mark_bad(HOST, addr)
                continue
            self.nodes[HOST] = addr
            dns.save_node(HOST, addr)
            return upstream
        return None

    def _handle(self, client: socket.socket) -> None:
        upstream: socket.socket | None = None
        try:
            upstream = self._upstream()
            if upstream is None:
                return
            result: list[int] = []

            def relay_server() -> None:
                result.append(_pipe(upstream, client))

            server_to_client = threading.Thread(target=relay_server, daemon=True)
            server_to_client.start()
            client_to_server = _pipe(client, upstream)
            server_to_client.join(timeout=5)
            if client_to_server == 0 or (result and result[0] == 0):
                dns.mark_bad(HOST, self.nodes.pop(HOST, ""))
        except OSError as exc:
            LOG.debug("tunnel failed: %s", exc)
        finally:
            for sock in (client, upstream):
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
            with self._lock:
                self._clients.discard(client)
