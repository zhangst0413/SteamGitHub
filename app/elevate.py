"""权限判断与提权执行。"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys

from app.paths import entrypoint

GUI_FLAG = "--elevated-gui"


def is_admin() -> bool:
    if sys.platform == "win32":
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return hasattr(os, "geteuid") and os.geteuid() == 0


def elevate(*args: str) -> None:
    """以管理员/root 权限重新启动本程序执行 args。"""
    if not args:
        raise ValueError("提权参数不能为空")

    cmd_args = [*entrypoint(), *args]
    if sys.platform == "win32":
        quote = lambda s: "'" + s.replace("'", "''") + "'"
        # GUI 子进程必须正常显示窗口；只有隐藏的 CLI 任务才用 Hidden。
        style = "" if GUI_FLAG in args else " -WindowStyle Hidden"
        ps = (
            f"$p = Start-Process -FilePath {quote(cmd_args[0])} "
            f"-ArgumentList @({', '.join(map(quote, cmd_args[1:]))}) "
            f"-Verb RunAs -Wait -PassThru{style}; "
            "if ($p) { exit $p.ExitCode } else { exit 1 }"
        )
        cmd = ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps)
    elif sys.platform == "darwin":
        script = (
            " ".join(shlex.quote(a) for a in cmd_args)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
        )
        cmd = (
            "osascript",
            "-e",
            f'do shell script "{script}" with administrator privileges',
        )
    else:
        cmd = ("pkexec", *cmd_args)

    result = subprocess.run(
        cmd,
        stdin=subprocess.DEVNULL,  # GUI 无控制台时继承 stdin 会得到无效句柄（WinError 6）
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        check=False,
    )
    if result.returncode:
        detail = (result.stdout or "").strip() or "用户取消或权限不足"
        raise RuntimeError(f"提权失败：{detail}")


def ensure_admin() -> bool:
    """启动时确保管理员权限；返回 False 表示父进程应等待提权子进程后退出。"""
    if is_admin() or GUI_FLAG in sys.argv[1:]:
        return True
    elevate(GUI_FLAG)
    return False
