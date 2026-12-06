"""命令行入口；托盘依赖只在无参启动时加载。"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading

from app import dns, hosts
from app.paths import ROOT


def _elevate() -> bool:
    if sys.platform != "win32":
        return False
    from app import COMPILED

    command = (
        [sys.argv[0], "--elevated"]
        if COMPILED
        else [sys.executable, str(ROOT / "main.py"), "--elevated"]
    )
    result = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", command[0], subprocess.list2cmdline(command[1:]), None, 0
    )
    return int(result) > 32


def serve() -> int:
    from app.service import Acceleration

    accel = Acceleration()
    try:
        accel.start()
        print("hosts acceleration running (Ctrl+C to stop)")
        threading.Event().wait()
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI 统一输出错误
        print(exc, file=sys.stderr)
        return 1
    finally:
        accel.stop()
    return 0


def main() -> int:
    elevated = "--elevated" in sys.argv
    if elevated:
        sys.argv.remove("--elevated")
    if len(sys.argv) <= 1:
        if not elevated and not hosts.is_admin() and _elevate():
            return 0
        from app.tray import tray

        tray()
        return 0

    action = sys.argv[1]
    try:
        if action == "--status":
            enabled, entries = hosts.current()
            node = dns.load_nodes().get("github.com", "")
            print(
                f"hosts={'enabled' if enabled else 'disabled'} "
                f"node={node} entries={','.join(entries)}"
            )
        elif action == "--test":
            dns.test()
        elif action == "--serve":
            if not hosts.is_admin() and _elevate():
                return 0
            return serve()
        else:
            print("Usage: python main.py [--status|--test|--serve]")
            return 2
    except Exception as exc:  # noqa: BLE001 - CLI 统一输出错误
        print(exc, file=sys.stderr)
        return 1
    return 0
