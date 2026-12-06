"""hosts 加速的启动与停止。"""

from __future__ import annotations

from app import hosts
from app.forwarder import HostsServer
from app.watchdog import Watchdog


class Acceleration:
    def __init__(self) -> None:
        self.server = HostsServer()
        self.watchdog = Watchdog(self.server)

    def start(self) -> None:
        self.server.start()
        try:
            hosts.apply()
        except Exception:
            self.server.stop()
            raise
        self.watchdog.start()

    def stop(self) -> None:
        self.watchdog.stop()
        try:
            hosts.restore()
        finally:
            self.server.stop()
