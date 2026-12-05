"""资源路径解析，兼容源码运行和 Nuitka 打包。"""

from __future__ import annotations

import sys
from pathlib import Path

from app import COMPILED

ROOT = (
    Path(sys.argv[0]).resolve().parent
    if COMPILED
    else Path(__file__).resolve().parents[1]
)
