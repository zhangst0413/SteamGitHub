"""暴露给前端的 pywebview API。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app import hosts

if TYPE_CHECKING:
    from app.watchdog import Watchdog


class Api:
    """前端调用：window.pywebview.api.get_status() / set_enabled()。"""

    def __init__(self, watchdog: Watchdog | None = None) -> None:
        self._watchdog = watchdog

    def get_status(self) -> dict:
        return hosts.status()

    def set_enabled(self, enabled: bool) -> dict:
        # GUI 启动时已提权，开关不再触发 UAC。
        hosts.apply() if enabled else hosts.restore()
        if enabled and self._watchdog:
            self._watchdog.check_once(delay=2.0)
        return hosts.status()
