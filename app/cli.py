"""命令行入口。"""

from __future__ import annotations

import sys

from app import dns, hosts
from app.elevate import ensure_admin


def gui_main() -> None:
    from app.gui import gui  # 延迟导入 GUI 依赖，CLI 只加载标准库。

    gui()


def main() -> int:
    if len(sys.argv) <= 1:
        if not ensure_admin():
            return 0  # 提权子进程已启动 GUI，父进程等待结束后退出。
        gui_main()
        return 0

    action = sys.argv[1]
    if action == "--elevated-gui":
        gui_main()  # 内部标记：已由 ensure_admin() 提权启动。
        return 0

    try:
        if action == "--status":
            s = hosts.status()
            print(f"enabled={str(s['enabled']).lower()} hosts={s['hosts_path']}")
        elif action == "--apply":
            hosts.apply()
        elif action == "--restore":
            hosts.restore()
        elif action == "--test":
            dns.test()
        else:
            print("Usage: python main.py [--status|--test|--apply|--restore]")
            return 2
    except Exception as exc:  # noqa: BLE001 - CLI 统一输出错误
        print(exc, file=sys.stderr)
        return 1
    return 0
