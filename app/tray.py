"""托盘模式：启动即开启 GitHub 加速，退出托盘时自动关闭。"""

from __future__ import annotations

import logging
import sys

import pystray
from PIL import Image

from app.paths import ROOT
from app.proxy import ProxyServer
from app.system_proxy import SystemProxy
from app.watchdog import Watchdog

LOG = logging.getLogger("steamgithub")


def _icon_image() -> Image.Image:
    path = ROOT / ("build/tray.ico" if sys.platform == "win32" else "build/appicon.png")
    with Image.open(path) as image:
        return image.copy()


def tray() -> None:
    proxy = ProxyServer(SystemProxy())
    watchdog = Watchdog(proxy)

    def quit() -> None:
        watchdog.stop()
        proxy.stop()
        icon.stop()

    icon = pystray.Icon(
        "SteamGitHub",
        _icon_image(),
        "SteamGitHub（启动中）",
        pystray.Menu(
            pystray.MenuItem("GitHub 加速已开启", lambda: None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出并关闭加速", quit),
        ),
    )

    try:
        proxy.start()
        watchdog.start()
        icon.title = "SteamGitHub（加速中）"
    except Exception as exc:
        LOG.exception("acceleration startup failed")
        icon.title = "SteamGitHub（启动失败）"
        icon.notify(str(exc), "SteamGitHub 加速启动失败")

    try:
        icon.run()
    finally:
        watchdog.stop()
        proxy.stop()
