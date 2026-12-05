"""当前用户级系统代理配置；不需要管理员权限。"""

from __future__ import annotations

import ctypes
import logging
from dataclasses import dataclass

LOG = logging.getLogger("steamgithub")
WIN_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"


@dataclass
class Settings:
    enable: int = 0
    server: str = ""
    pac: str = ""


def upstream_from(server: str) -> str:
    """从 ProxyServer 字符串中提取 HTTP 上游地址。"""
    server = server.strip()
    if not server or "socks" in server.lower():
        return ""
    if "=" in server:
        for item in server.split(";"):
            key, _, value = item.partition("=")
            if key.strip() in ("https", "http"):
                return value.strip()
        return ""
    return server


def upstream_hostport(server: str) -> tuple[str, int]:
    server = upstream_from(server).replace("http://", "").replace("https://", "")
    host, _, port = server.rpartition(":")
    return host, int(port or 80)


class SystemProxy:
    def __init__(self) -> None:
        self.old: Settings | None = None

    @staticmethod
    def current() -> tuple[bool, str]:
        import sys

        if sys.platform != "win32":
            return False, ""
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, WIN_PATH)

        def read(name: str, default):
            try:
                return winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                return default

        return bool(read("ProxyEnable", 0)), str(read("ProxyServer", ""))

    def apply(self, port: int) -> str:
        """启用指向本地端口的用户代理，返回原上游代理地址。"""
        import sys

        if sys.platform != "win32":
            LOG.warning("当前平台未实现用户级系统代理自动配置，请手动设置代理")
            return ""

        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, WIN_PATH, 0, winreg.KEY_READ | winreg.KEY_WRITE
        )

        def read(name: str, default):
            try:
                return winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                return default

        old = Settings(
            enable=int(read("ProxyEnable", 0)),
            server=str(read("ProxyServer", "")),
            pac=str(read("AutoConfigURL", "")),
        )
        self.old = old
        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, f"127.0.0.1:{port}")
        winreg.SetValueEx(key, "AutoConfigURL", 0, winreg.REG_SZ, "")
        try:
            ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)
        except Exception as exc:  # noqa: BLE001 - 通知失败不影响注册表设置
            LOG.debug("proxy notify failed: %s", exc)
        return upstream_from(old.server) if old.enable else ""

    def restore(self) -> None:
        if self.old is None:
            return
        import sys

        if sys.platform != "win32":
            self.old = None
            return

        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, WIN_PATH, 0, winreg.KEY_READ | winreg.KEY_WRITE
        )
        values = (
            ("ProxyEnable", self.old.enable, winreg.REG_DWORD),
            ("ProxyServer", self.old.server, winreg.REG_SZ),
            ("AutoConfigURL", self.old.pac, winreg.REG_SZ),
        )
        for name, value, typ in values:
            winreg.SetValueEx(key, name, 0, typ, value)
        try:
            ctypes.windll.wininet.InternetSetOptionW(0, 37, 0, 0)
        except Exception as exc:  # noqa: BLE001
            LOG.debug("proxy notify failed: %s", exc)
        self.old = None
