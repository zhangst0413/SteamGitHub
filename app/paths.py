"""路径与入口程序解析，兼容源码运行和 Nuitka 打包。"""

from __future__ import annotations

import sys
from pathlib import Path

from app import COMPILED

ROOT = (
    Path(sys.argv[0]).resolve().parent
    if COMPILED
    else Path(__file__).resolve().parents[1]
)


def entrypoint() -> list[str]:
    """返回用于提权执行的命令；源码模式优先使用 pythonw.exe 避免黑框。"""
    if COMPILED:
        return [sys.argv[0]]

    script = ROOT / "main.py"
    if sys.platform == "win32":
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if pythonw.exists():
            return [str(pythonw), str(script)]
    return [sys.executable, str(script)]
