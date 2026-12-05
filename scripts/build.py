"""使用 Nuitka 将项目打包为独立可执行文件夹。"""

from __future__ import annotations

import shlex
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "SteamGitHub"


def main() -> None:
    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        "--standalone",
        "--assume-yes-for-downloads",
        f"--output-dir={ROOT / 'dist'}",
        f"--output-filename={NAME}",
        "--include-package=app",
        "--include-package=pystray",
        "--include-package=PIL",
        f"--include-data-dir={ROOT / 'frontend'}=frontend",
        f"--include-data-files={ROOT / 'build' / 'tray.ico'}=build/tray.ico",
        f"--include-data-files={ROOT / 'build' / 'appicon.png'}=build/appicon.png",
    ]
    if sys.platform == "win32":
        cmd += [
            "--windows-console-mode=attach",
            f"--windows-icon-from-ico={ROOT / 'build' / 'tray.ico'}",
        ]
    cmd.append(str(ROOT / "main.py"))

    print(shlex.join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True, stdin=subprocess.DEVNULL)

    # Nuitka 以入口脚本名命名 .dist；重命名为应用名，便于识别。
    built = ROOT / "dist" / "main.dist"
    target = ROOT / "dist" / f"{NAME}.dist"
    if built.exists():
        if target.exists():
            shutil.rmtree(target)
        built.rename(target)
    print(f"Done: {target}")


if __name__ == "__main__":
    main()
