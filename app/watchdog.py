"""后台健康检查：GitHub 不可达时自动换节点。"""

from __future__ import annotations

import logging
import threading
from typing import Protocol

LOG = logging.getLogger("steamgithub")
FIRST_CHECK = 3.0
INTERVAL = 20.0
RETRY_DELAY = 5.0
BACKOFF = 30.0


class Backend(Protocol):
    @property
    def running(self) -> bool: ...

    def healthy(self) -> bool: ...

    def rotate(self) -> bool: ...


class Watchdog:
    def __init__(self, backend: Backend) -> None:
        self.backend = backend
        self._stop = threading.Event()
        self._rotating = threading.Lock()

    def start(self) -> None:
        threading.Thread(
            target=self._run, name="steamgithub-watchdog", daemon=True
        ).start()

    def stop(self) -> None:
        self._stop.set()

    def rotate(self) -> bool:
        if not self._rotating.acquire(blocking=False):
            return False
        try:
            LOG.warning("github.com 不可用，切换节点")
            changed = self.backend.rotate()
            LOG.info("节点已切换" if changed else "暂无可用备用节点，稍后重试")
            return changed
        finally:
            self._rotating.release()

    def _run(self) -> None:
        if self._stop.wait(FIRST_CHECK):
            return
        while not self._stop.is_set():
            if self.backend.running and not self.backend.healthy():
                delay = RETRY_DELAY if self.rotate() else BACKOFF
            else:
                delay = INTERVAL
            if self._stop.wait(delay):
                return
