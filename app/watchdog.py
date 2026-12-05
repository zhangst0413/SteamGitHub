"""后台健康检查：GitHub 不可达时自动切换节点。"""

from __future__ import annotations

import logging
import threading

from app import hosts

LOG = logging.getLogger("github-hosts")
FIRST_CHECK = 5.0
INTERVAL = 60.0
RETRY_DELAY = 10.0


class Watchdog:
    def __init__(self) -> None:
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(
            target=self._run, name="github-hosts-watchdog", daemon=True
        ).start()

    def stop(self) -> None:
        self._stop.set()

    def check_once(self, delay: float = 0.0) -> None:
        """开关加速后快速复查一次。"""
        threading.Thread(target=self._check_after, args=(delay,), daemon=True).start()

    def _check_after(self, delay: float) -> None:
        if self._stop.wait(delay):
            return
        if hosts.status()["enabled"] and not hosts.healthy():
            self._rotate()

    def _rotate(self) -> None:
        LOG.warning("github.com 不可用，切换节点")
        if hosts.rotate():
            LOG.info("节点已切换")
        else:
            LOG.warning("暂无可用备用节点，稍后重试")

    def _run(self) -> None:
        if self._stop.wait(FIRST_CHECK):
            return
        while not self._stop.is_set():
            if hosts.status()["enabled"] and not hosts.healthy():
                self._rotate()
                if self._stop.wait(RETRY_DELAY):
                    return
            if self._stop.wait(INTERVAL):
                return
