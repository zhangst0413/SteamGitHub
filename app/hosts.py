"""hosts 标记段管理、加速写入与节点切换。"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.dns import DOMAINS, ip, reachable

START = "# Steam++ Github Start"
END = "# Steam++ Github End"
BLOCK = re.compile(rf"\n?{re.escape(START)}.*?{re.escape(END)}\n?", re.DOTALL)


def hosts_path() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        return root / "System32" / "drivers" / "etc" / "hosts"
    return Path("/etc/hosts")


def read_text() -> str:
    path = hosts_path()
    raw = path.read_bytes().replace(b"\r\n", b"\n") if path.exists() else b""
    # latin-1 与字节一一对应，避免改写 hosts 中非 UTF-8 注释。
    return raw.decode("latin-1")


def status() -> dict:
    return {
        "enabled": START in read_text(),
        "hosts_path": str(hosts_path()),
    }


def entries() -> dict[str, str]:
    """读取当前加速块中的域名 → IP 映射。"""
    match = BLOCK.search(read_text())
    if not match:
        return {}
    result = {}
    for line in match.group(0).splitlines():
        parts = line.split()
        if len(parts) >= 2 and not parts[0].startswith("#"):
            result[parts[1]] = parts[0]
    return result


def format_entries(data: dict[str, str]) -> str:
    return "".join(f"{data[d]} {d}\n" for d in DOMAINS if d in data)


def write(block_entries: str) -> None:
    path = hosts_path()
    text = BLOCK.sub("", read_text()).rstrip("\n")
    if block_entries:
        out = f"{text}\n\n" if text else ""
        out += f"{START}\n{block_entries}{END}\n"
    else:
        out = f"{text}\n"
    path.write_bytes(out.encode("latin-1"))
    flush_dns()


def resolve_entries(exclude: dict[str, str] | None = None) -> dict[str, str]:
    exclude = exclude or {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        ips = list(pool.map(lambda d: ip(d, exclude.get(d, "")), DOMAINS))
    return {domain: addr for domain, addr in zip(DOMAINS, ips) if addr}


def apply() -> None:
    data = resolve_entries()
    if "github.com" not in data:
        raise RuntimeError("DNS 解析/健康检查失败：github.com 无可用节点，未修改 hosts")
    write(format_entries(data))


def restore() -> None:
    write("")


def rotate() -> bool:
    """切换到备用节点；成功返回 True。"""
    current = entries()
    data = resolve_entries(current)
    if not data or data.get("github.com") == current.get("github.com"):
        return False
    write(format_entries(data))
    return True


def healthy() -> bool:
    """检查当前 github.com 节点是否仍能正常访问。"""
    addr = entries().get("github.com", "")
    return bool(addr) and reachable(addr, "github.com")


def flush_dns() -> None:
    cmd = {
        "win32": ("ipconfig", "/flushdns"),
        "darwin": ("dscacheutil", "-flushcache"),
    }.get(sys.platform, ("resolvectl", "flush-caches"))
    try:
        subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            check=False,
        )
    except OSError:
        pass  # 缓存刷新失败不影响开关结果。
