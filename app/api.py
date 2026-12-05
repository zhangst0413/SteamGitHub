"""暴露给前端的 pywebview API。"""

from __future__ import annotations

from app import hosts


class Api:
    """前端调用：window.pywebview.api.get_status() / set_enabled()。"""

    def get_status(self) -> dict:
        return hosts.status()

    def set_enabled(self, enabled: bool) -> dict:
        # GUI 启动时已提权，开关不再触发 UAC。
        hosts.apply() if enabled else hosts.restore()
        return hosts.status()
