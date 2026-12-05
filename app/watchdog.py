"""后台健康检查：GitHub 不可达时自动换节点。"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.proxy import ProxyServer

LOG = logging.getLogger("steamgithub")
FIRST_CHECK = 5.0
INTERVAL = 60.0
RETRY_DELAY = 10.0


class Watchdog:
    def __init__(self, proxy: ProxyServer) -> None:
        self.proxy = proxy
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(
            target=self._run, name="steamgithub-watchdog", daemon=True
        ).start()

    def stop(self) -> None:
        self._stop.set()

    def check_once(self, delay: float = 0.0) -> None:
        threading.Thread(target=self._check_after, args=(delay,), daemon=True).start()

    def _check_after(self, delay: float) -> None:
        if self._stop.wait(delay):
            return
        if self.proxy.status()["enabled"] and not self.proxy.healthy():
            self._rotate()

    def _rotate(self) -> None:
        LOG.warning("github.com 不可用，切换节点")
        if self.proxy.rotate():
            LOG.info("节点已切换")
        else:
            LOG.warning("暂无可用备用节点，稍后重试")

    def _run(self) -> None:
        if self._stop.wait(FIRST_CHECK):
            return
        while not self._stop.is_set():
            if self.proxy.status()["enabled"] and not self.proxy.healthy():
                self._rotate()
                if self._stop.wait(RETRY_DELAY):
                    return
            if self._stop.wait(INTERVAL):
                return
