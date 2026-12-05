"""GitHub Hosts 桌面端。"""

from __future__ import annotations

import sys
from pathlib import Path

# Nuitka 会注入 __compiled__；standalone 中 sys.argv[0] 与内置 python.exe 同目录。
COMPILED = (
    getattr(sys, "frozen", False)
    or "__compiled__" in globals()
    or (
        Path(sys.argv[0]).is_file()
        and Path(sys.executable).is_file()
        and Path(sys.argv[0]).parent.resolve() == Path(sys.executable).parent.resolve()
    )
)
