"""命令行入口；代理模式不需要管理员权限。"""

from __future__ import annotations

import sys
import threading

from app import dns
from app.proxy import ProxyServer
from app.system_proxy import SystemProxy


def tray_main() -> None:
    from app.tray import tray  # 延迟导入托盘依赖，CLI 只加载标准库。

    tray()


def serve() -> int:
    proxy = ProxyServer()
    proxy.start()
    print(f"proxy listening on 127.0.0.1:{proxy.port} (Ctrl+C to stop)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        proxy.stop()
    return 0


def main() -> int:
    if len(sys.argv) <= 1:
        tray_main()
        return 0

    action = sys.argv[1]
    try:
        if action == "--status":
            enabled, server = SystemProxy.current()
            print(f"enabled={str(enabled).lower()} proxy={server}")
        elif action == "--test":
            dns.test()
        elif action == "--serve":
            return serve()
        else:
            print("Usage: python main.py [--status|--test|--serve]")
            return 2
    except Exception as exc:  # noqa: BLE001 - CLI 统一输出错误
        print(exc, file=sys.stderr)
        return 1
    return 0
