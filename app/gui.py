"""pywebview 窗口与系统托盘。"""

from __future__ import annotations

import sys

import pystray
import webview
from PIL import Image

from app.api import Api
from app.paths import ROOT
from app.proxy import ProxyServer
from app.system_proxy import SystemProxy
from app.watchdog import Watchdog

WIDTH, HEIGHT = 400, 360


def gui() -> None:
    proxy = ProxyServer(SystemProxy())
    watchdog = Watchdog(proxy)
    watchdog.start()
    api = Api(proxy, watchdog)

    screen = webview.screens[0] if webview.screens else None  # 显式居中到主屏
    window = webview.create_window(
        "SteamGitHub",
        str(ROOT / "frontend" / "index.html"),
        js_api=api,
        width=WIDTH,
        height=HEIGHT,
        x=(screen.width - WIDTH) // 2 if screen else None,
        y=(screen.height - HEIGHT) // 2 if screen else None,
        screen=screen,
        resizable=False,
        min_size=(WIDTH, HEIGHT),
        background_color="#090B0E",
        text_select=False,
    )
    if window is None:
        watchdog.stop()
        proxy.stop()
        return

    quitting = False

    def on_closing():
        if quitting:
            return True
        window.hide()
        return False  # 取消关闭，仅隐藏到托盘。

    window.events.closing += on_closing

    def start_tray():
        def show():
            window.restore()
            window.show()

        def quit():
            nonlocal quitting
            quitting = True
            watchdog.stop()
            proxy.stop()
            window.destroy()
            icon.stop()

        with Image.open(ROOT / "build" / "tray.ico") as img:
            icon_image = img.copy()
        icon = pystray.Icon(
            "SteamGitHub",
            icon_image,
            "SteamGitHub",
            pystray.Menu(
                pystray.MenuItem("显示界面", show, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", quit),
            ),
        )
        icon.run()

    icon_file = ROOT / (
        "build/tray.ico" if sys.platform == "win32" else "build/appicon.png"
    )
    webview.start(start_tray, icon=str(icon_file) if icon_file.exists() else None)
