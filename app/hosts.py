"""Windows hosts 加速入口：只接管 GitHub 主站，退出时还原。"""

from __future__ import annotations

import ctypes
import os
import stat
import sys
from pathlib import Path

MARK_START = "# SteamGitHub Start"
MARK_END = "# SteamGitHub End"
BAK_START = "# SteamGitHub Backup Start"
BAK_END = "# SteamGitHub Backup End"
LOCAL_IP = "127.0.0.1"
MANAGED = ("github.com", "www.github.com")


class HostsError(RuntimeError):
    """hosts 文件不可写或状态异常。"""


def hosts_path() -> Path:
    return (
        Path(os.environ.get("WINDIR", r"C:\Windows"))
        / "System32"
        / "drivers"
        / "etc"
        / "hosts"
    )


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _read(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError as exc:
        raise HostsError(f"读取 hosts 失败：{exc}") from exc
    return text.splitlines()


def _write(path: Path, lines: list[str]) -> None:
    try:
        path.chmod(path.stat().st_mode | stat.S_IWRITE)
        with path.open(
            "w", encoding="utf-8", errors="surrogateescape", newline="\r\n"
        ) as file:
            file.write("\n".join(lines) + "\n")
    except OSError as exc:
        raise HostsError(f"写入 hosts 失败：{exc}") from exc


def _marker_range(lines: list[str], start: str, end: str) -> tuple[int, int] | None:
    try:
        first = lines.index(start)
    except ValueError:
        return None
    try:
        last = lines.index(end, first + 1)
    except ValueError:
        raise HostsError(f"hosts 标记不完整：缺少 {end}")
    return first, last


def _strip_managed(lines: list[str]) -> tuple[list[str], list[tuple[int, str]]]:
    """移除本程序标记区，并记录用户原有的 GitHub 主站映射。"""
    cleaned: list[str] = []
    backups: list[tuple[int, str]] = []
    skipping = False
    for index, raw in enumerate(lines):
        line = raw.strip()
        if line == MARK_START or line == BAK_START:
            skipping = True
            continue
        if line == MARK_END or line == BAK_END:
            skipping = False
            continue
        if skipping:
            continue
        if line.startswith("#") or not line:
            cleaned.append(raw)
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1].lower().rstrip(".") in MANAGED:
            backups.append((index, raw))
            continue
        cleaned.append(raw)
    return cleaned, backups


def current() -> tuple[bool, list[str]]:
    """返回是否已启用，以及当前标记区内的映射。"""
    path = hosts_path()
    if not path.exists():
        return False, []
    lines = _read(path)
    span = _marker_range(lines, MARK_START, MARK_END)
    if span is None:
        return False, []
    return True, [line.strip() for line in lines[span[0] + 1 : span[1]] if line.strip()]


def apply() -> None:
    if sys.platform != "win32":
        raise HostsError("hosts 模式仅支持 Windows")
    if not is_admin():
        raise HostsError("需要以管理员权限运行才能修改 hosts")
    path = hosts_path()
    lines = _read(path)
    cleaned, backups = _strip_managed(lines)
    cleaned.extend(("", MARK_START))
    cleaned.extend(f"{LOCAL_IP} {domain}" for domain in MANAGED)
    cleaned.append(MARK_END)
    if backups:
        cleaned.append("")
        cleaned.append(BAK_START)
        cleaned.extend(f"#{index} {line}" for index, line in backups)
        cleaned.append(BAK_END)
    _write(path, cleaned)


def restore() -> None:
    if sys.platform != "win32":
        return
    if not is_admin():
        return
    path = hosts_path()
    if not path.exists():
        return
    lines = _read(path)
    if _marker_range(lines, MARK_START, MARK_END) is None:
        return

    cleaned, _ = _strip_managed(lines)
    backups: list[tuple[int, str]] = []
    bak_span = _marker_range(lines, BAK_START, BAK_END)
    if bak_span is not None:
        for raw in lines[bak_span[0] + 1 : bak_span[1]]:
            line = raw.strip()
            if not line.startswith("#") or not line[1:2].isdigit():
                continue
            prefix, _, original = line[1:].partition(" ")
            if original:
                backups.append((int(prefix), original))

    for index, original in sorted(backups, key=lambda item: item[0]):
        position = min(index, len(cleaned))
        if original not in cleaned:
            cleaned.insert(position, original)
    _write(path, cleaned)
