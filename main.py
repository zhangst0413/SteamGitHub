"""GitHub Hosts：DoH 解析 + hosts 管理 + pywebview 桌面端。"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import socket
import ssl
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
START = "# Steam++ Github Start"
END = "# Steam++ Github End"
LOG = logging.getLogger("github-hosts")
BLOCK = re.compile(rf"\n?{re.escape(START)}.*?{re.escape(END)}\n?", re.DOTALL)
DOH = "https://doh.pub/dns-query"
SSL = ssl.create_default_context()
CONNECT_TIMEOUT = 2.0
DOMAINS = (
    "github.com",
    "gist.github.com",
    "pages.github.com",
    "api.github.com",
    "raw.githubusercontent.com",
    "githubusercontent.com",
    "avatars.githubusercontent.com",
    "objects.githubusercontent.com",
    "github.githubassets.com",
    "github.dev",
    "github.io",
)


def hosts_path() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        return root / "System32" / "drivers" / "etc" / "hosts"
    return Path("/etc/hosts")


def status() -> dict:
    path = hosts_path()
    enabled = path.exists() and START.encode() in path.read_bytes()
    return {"enabled": enabled, "hosts_path": str(path)}


def resolve(domain: str, typ: str) -> list[str]:
    url = f"{DOH}?{urlencode({'name': domain, 'type': typ})}"
    with urlopen(url, timeout=6) as response:
        answers = json.load(response).get("Answer", [])
    want = 28 if typ == "AAAA" else 1
    return [a["data"] for a in answers if a.get("type") == want and a.get("data")]


def system_ips(domain: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(domain, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        LOG.debug("system DNS %s failed: %s", domain, exc)
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def reachable(addr: str, host: str) -> bool:
    """验证 IP 可用：TCP + TLS(SNI) 握手成功且证书匹配。"""
    try:
        with (
            socket.create_connection((addr, 443), timeout=CONNECT_TIMEOUT) as sock,
            SSL.wrap_socket(sock, server_hostname=host),
        ):
            return True
    except OSError:
        return False


def ip(domain: str) -> str:
    """DoH AAAA → DoH A → 系统 DNS，逐个验证后才采用。"""
    for typ in ("AAAA", "A", None):
        try:
            addrs = system_ips(domain) if typ is None else resolve(domain, typ)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            LOG.debug("resolve %s %s failed: %s", domain, typ, exc)
            continue
        for addr in addrs:
            if reachable(addr, domain):
                return addr
    return ""


def write(entries: str) -> None:
    path = hosts_path()
    # latin-1 与字节一一对应，避免改写 hosts 中非 UTF-8 注释。
    raw = path.read_bytes().replace(b"\r\n", b"\n") if path.exists() else b""
    text = BLOCK.sub("", raw.decode("latin-1")).rstrip("\n")
    if entries:
        out = f"{text}\n\n" if text else ""
        out += f"{START}\n{entries}{END}\n"
    else:
        out = f"{text}\n"
    path.write_bytes(out.encode("latin-1"))
    flush_dns()


def apply() -> None:
    with ThreadPoolExecutor(max_workers=4) as pool:
        ips = list(pool.map(ip, DOMAINS))
    entries = "".join(
        f"{addr} {domain}\n" for domain, addr in zip(DOMAINS, ips) if addr
    )
    if not entries:
        raise RuntimeError("DNS 解析/连通性验证失败：未获取到任何可用 GitHub IP")
    write(entries)


def restore() -> None:
    write("")


def flush_dns() -> None:
    cmd = {
        "win32": ("ipconfig", "/flushdns"),
        "darwin": ("dscacheutil", "-flushcache"),
    }.get(sys.platform, ("resolvectl", "flush-caches"))
    try:
        subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            check=False,
        )
    except OSError:
        pass  # 缓存刷新失败不影响开关结果。


def test() -> None:
    host = "github.com"
    addr = ip(host)
    if not addr:
        raise RuntimeError("DNS 解析/连通性验证失败：github.com 无可用 IP")
    with (
        socket.create_connection((addr, 443), timeout=8) as sock,
        ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls,
    ):
        tls.sendall(
            f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode()
        )
        line = tls.recv(4096).split(b"\r\n", 1)[0].decode("latin-1")
    print(f"{host} -> {addr}: {line}")


def is_permission_error(exc: Exception) -> bool:
    if isinstance(exc, PermissionError):
        return True
    msg = str(exc).lower()
    return any(
        k in msg
        for k in ("denied", "administrator", "operation not permitted", "权限", "拒绝")
    )


def python_exe() -> str:
    """Windows 优先用 pythonw.exe，避免提权子进程弹出控制台黑框。"""
    if sys.platform == "win32":
        gui_exe = Path(sys.executable).with_name("pythonw.exe")
        if gui_exe.exists():
            return str(gui_exe)
    return sys.executable


def elevate(action: str) -> None:
    """以管理员/root 权限重新启动本脚本，执行 apply/restore。"""
    args = [python_exe(), str(ROOT / "main.py"), f"--{action}"]
    if sys.platform == "win32":
        quote = lambda s: "'" + s.replace("'", "''") + "'"
        ps = (
            f"$p = Start-Process -FilePath {quote(args[0])} "
            f"-ArgumentList @({', '.join(map(quote, args[1:]))}) "
            "-Verb RunAs -Wait -PassThru -WindowStyle Hidden; "
            "if ($p) { exit $p.ExitCode } else { exit 1 }"
        )
        cmd = ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps)
    elif sys.platform == "darwin":
        script = (
            " ".join(shlex.quote(a) for a in args)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
        )
        cmd = (
            "osascript",
            "-e",
            f'do shell script "{script}" with administrator privileges',
        )
    else:
        cmd = ("pkexec", *args)

    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"提权失败：{(result.stdout or '').strip()}")


class Api:
    """暴露给前端的方法：window.pywebview.api.*。"""

    def get_status(self) -> dict:
        return status()

    def set_enabled(self, enabled: bool) -> dict:
        action = "apply" if enabled else "restore"
        try:
            apply() if enabled else restore()
        except Exception as exc:
            if not is_permission_error(exc):
                raise
            elevate(action)
        return status()


def gui() -> None:
    # GUI 依赖延迟导入：CLI/提权子进程只走标准库。
    import pystray
    import webview
    from PIL import Image

    api = Api()
    screen = webview.screens[0] if webview.screens else None  # 显式居中到主屏
    window = webview.create_window(
        "GitHub Hosts",
        str(ROOT / "frontend" / "index.html"),
        js_api=api,
        width=400,
        height=360,
        x=(screen.width - 400) // 2 if screen else None,
        y=(screen.height - 360) // 2 if screen else None,
        screen=screen,
        resizable=False,
        min_size=(400, 360),
        background_color="#090B0E",
        text_select=False,
    )
    if window is None:
        return

    quitting = False

    def on_closing():
        if quitting:
            return True
        window.hide()
        return False  # 取消关闭，仅隐藏到托盘。

    window.events.closing += on_closing

    def start_tray():
        def show():
            window.restore()
            window.show()

        def quit():
            nonlocal quitting
            quitting = True
            window.destroy()
            icon.stop()

        with Image.open(ROOT / "build" / "tray.ico") as img:
            icon_image = img.copy()
        icon = pystray.Icon(
            "GitHub Hosts",
            icon_image,
            "GitHub Hosts",
            pystray.Menu(
                pystray.MenuItem("显示界面", show, default=True),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", quit),
            ),
        )
        icon.run()

    icon_file = ROOT / (
        "build/tray.ico" if sys.platform == "win32" else "build/appicon.png"
    )
    webview.start(start_tray, icon=str(icon_file) if icon_file.exists() else None)


def main() -> int:
    if len(sys.argv) > 1:
        action = sys.argv[1]
        try:
            if action == "--status":
                s = status()
                print(f"enabled={str(s['enabled']).lower()} hosts={s['hosts_path']}")
            elif action == "--apply":
                apply()
            elif action == "--restore":
                restore()
            elif action == "--test":
                test()
            else:
                print("Usage: python main.py [--status|--test|--apply|--restore]")
                return 2
        except Exception as exc:  # noqa: BLE001 - CLI 统一输出错误
            print(exc, file=sys.stderr)
            return 1
        return 0

    gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
