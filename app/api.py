"""暴露给前端的 pywebview API。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.proxy import ProxyServer
    from app.watchdog import Watchdog


class Api:
    """前端调用：window.pywebview.api.get_status() / set_enabled()。"""

    def __init__(self, proxy: ProxyServer, watchdog: Watchdog) -> None:
        self._proxy = proxy
        self._watchdog = watchdog

    def get_status(self) -> dict:
        return self._proxy.status()

    def set_enabled(self, enabled: bool) -> dict:
        if enabled:
            self._proxy.start()
            self._watchdog.check_once(delay=2.0)
        else:
            self._proxy.stop()
        return self._proxy.status()
