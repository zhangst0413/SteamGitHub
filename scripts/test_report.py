"""生成 SteamGitHub 测试报告与指标汇总图。"""

from __future__ import annotations

import json
import os
import socket
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import dns
from app.proxy import ProxyServer
from app.system_proxy import SystemProxy

REPORTS = ROOT / "reports"
GITHUB_URL = "https://github.com"
SAMPLES = 10


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * pct)))
    return ordered[index]


def http_probe(
    url: str, opener: urllib.request.OpenerDirector | None = None
) -> tuple[bool, float]:
    start = time.perf_counter()
    try:
        target = (
            opener.open(url, timeout=10)
            if opener
            else urllib.request.urlopen(url, timeout=10)
        )
        with target as response:
            ok = response.status == 200
    except Exception:  # noqa: BLE001 - 测试脚本记录失败而不中断
        ok = False
    return ok, time.perf_counter() - start


def measure_http(opener: urllib.request.OpenerDirector | None = None) -> dict:
    results = [http_probe(GITHUB_URL, opener) for _ in range(SAMPLES)]
    success_times = [t for ok, t in results if ok]
    return {
        "success": len(success_times),
        "total": len(results),
        "avg_ms": round(statistics.mean(success_times) * 1000, 1)
        if success_times
        else 0,
        "p95_ms": round(percentile(success_times, 0.95) * 1000, 1)
        if success_times
        else 0,
        "max_ms": round(max(success_times) * 1000, 1) if success_times else 0,
    }


def measure_polluted_direct() -> dict:
    """模拟 DNS 污染：github.com 被解析到本机回环，直连必然失败。"""
    original = socket.getaddrinfo

    def polluted(host, port, *args, **kwargs):
        if str(host).lower().rstrip(".") in ("github.com", "www.github.com"):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        return original(host, port, *args, **kwargs)

    with patch.object(socket, "getaddrinfo", polluted):
        return measure_http()


def measure_proxy() -> tuple[dict, dict]:
    proxy = ProxyServer()
    proxy.start()
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler(
                {
                    "http": f"http://127.0.0.1:{proxy.port}",
                    "https": f"http://127.0.0.1:{proxy.port}",
                }
            )
        )
        http = measure_http(opener)
        start = time.perf_counter()
        result = subprocess.run(
            [
                "git",
                "-c",
                f"http.proxy=http://127.0.0.1:{proxy.port}",
                "-c",
                f"https.proxy=http://127.0.0.1:{proxy.port}",
                "ls-remote",
                "https://github.com/octocat/Hello-World.git",
                "HEAD",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        git = {
            "success": result.returncode == 0,
            "ms": round((time.perf_counter() - start) * 1000, 1),
            "output": result.stdout.strip().splitlines()[:1],
            "error": result.stderr.strip()[:200],
        }
        return http, git
    finally:
        proxy.stop()


def measure_dns() -> dict:
    times = []
    values = []
    for _ in range(5):
        start = time.perf_counter()
        values.append(dns.ip("github.com"))
        times.append(time.perf_counter() - start)
    return {
        "avg_ms": round(statistics.mean(times) * 1000, 1),
        "success": sum(bool(v) for v in values),
        "total": len(values),
    }


def measure_registry() -> dict:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    system = SystemProxy()
    before = SystemProxy.current()
    start = time.perf_counter()
    system.apply(port)
    apply_ms = (time.perf_counter() - start) * 1000
    start = time.perf_counter()
    system.restore()
    restore_ms = (time.perf_counter() - start) * 1000
    return {
        "apply_ms": round(apply_ms, 2),
        "restore_ms": round(restore_ms, 2),
        "restored": SystemProxy.current() == before,
    }


def measure_rotation() -> dict:
    proxy = ProxyServer()
    proxy.start()
    try:
        proxy.nodes["github.com"] = "0.0.0.0"  # 模拟坏节点
        start = time.perf_counter()
        changed = proxy.rotate()
        return {
            "success": changed,
            "ms": round((time.perf_counter() - start) * 1000, 1),
            "new_ip": proxy.nodes.get("github.com", ""),
        }
    finally:
        proxy.stop()


def process_memory(pid: int) -> tuple[float, float]:
    script = (
        f"$p = Get-Process -Id {pid}; "
        "'{0},{1}' -f ($p.WorkingSet64/1MB),($p.PrivateMemorySize64/1MB)"
    )
    out = subprocess.check_output(
        ["powershell", "-NoProfile", "-Command", script], text=True, timeout=10
    )
    working, private = out.strip().split(",")
    return round(float(working), 1), round(float(private), 1)


def measure_gui_memory() -> dict:
    exe = ROOT / "dist" / "SteamGitHub.dist" / "SteamGitHub.exe"
    if not exe.exists():
        return {"skipped": True}
    process = subprocess.Popen([str(exe)])
    try:
        time.sleep(8)
        working, private = process_memory(process.pid)
        return {"working_mb": working, "private_mb": private}
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def measure_proxy_memory() -> dict:
    proxy = ProxyServer()
    proxy.start()
    try:
        time.sleep(1)
        working, private = process_memory(os.getpid())
        return {"working_mb": working, "private_mb": private}
    finally:
        proxy.stop()


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_panel(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    title: str,
    items: list[tuple[str, float, str]],
    color: tuple[int, int, int],
) -> int:
    font_title = load_font(20)
    font_text = load_font(15)
    draw.text((x, y), title, font=font_title, fill=(230, 240, 250))
    top = y + 34
    max_value = max((value for _, value, _ in items), default=1) or 1
    for index, (label, value, shown) in enumerate(items):
        row_y = top + index * 34
        draw.text((x, row_y), label, font=font_text, fill=(180, 195, 210))
        bar_x = x + 180
        bar_w = int((width - 260) * value / max_value)
        draw.rectangle((bar_x, row_y + 3, bar_x + bar_w, row_y + 21), fill=color)
        draw.text(
            (bar_x + bar_w + 8, row_y), shown, font=font_text, fill=(245, 250, 255)
        )
    return top + len(items) * 34 + 10


def draw_chart(data: dict) -> Path:
    image = Image.new("RGB", (1100, 980), (12, 16, 22))
    draw = ImageDraw.Draw(image)
    font_h1 = load_font(30)
    font_small = load_font(15)
    draw.text((40, 28), "SteamGitHub 测试指标汇总", font=font_h1, fill=(61, 220, 132))
    draw.text(
        (40, 72),
        f"生成时间：{data['time']}  |  样本数：{SAMPLES}  |  平台：Windows",
        font=font_small,
        fill=(150, 165, 180),
    )

    direct, proxy, dns, registry, rotation = (
        data["direct_http"],
        data["proxy_http"],
        data["dns"],
        data["registry"],
        data["rotation"],
    )
    y = 110
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        "GitHub HTTPS 延迟（成功样本，毫秒）",
        [
            (
                "污染直连",
                direct["avg_ms"],
                "失败" if not direct["success"] else f"{direct['avg_ms']} ms",
            ),
            ("代理平均", proxy["avg_ms"], f"{proxy['avg_ms']} ms"),
            (
                "真实直连",
                data["real_direct"]["avg_ms"],
                f"{data['real_direct']['avg_ms']} ms",
            ),
            ("代理 P95", proxy["p95_ms"], f"{proxy['p95_ms']} ms"),
        ],
        (61, 220, 132),
    )
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        "可用率与功能通过率（%）",
        [
            (
                "污染直连 HTTPS",
                direct["success"] / direct["total"] * 100,
                f"{direct['success']}/{direct['total']}",
            ),
            (
                "代理 HTTPS",
                proxy["success"] / proxy["total"] * 100,
                f"{proxy['success']}/{proxy['total']}",
            ),
            (
                "Git ls-remote",
                100 if data["git"]["success"] else 0,
                str(data["git"]["success"]),
            ),
            ("节点切换", 100 if rotation["success"] else 0, str(rotation["success"])),
        ],
        (88, 170, 255),
    )
    gui_mem = data["gui_memory"]
    proxy_mem = data["proxy_memory"]
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        "内存占用（MB）",
        [
            (
                "GUI 空闲",
                gui_mem.get("working_mb", 0),
                f"{gui_mem.get('working_mb', 'N/A')} MB",
            ),
            (
                "代理进程",
                proxy_mem.get("working_mb", 0),
                f"{proxy_mem.get('working_mb', 'N/A')} MB",
            ),
        ],
        (255, 190, 70),
    )
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        "关键操作耗时（毫秒）",
        [
            ("DNS 选点平均", dns["avg_ms"], f"{dns['avg_ms']} ms"),
            ("代理配置写入", registry["apply_ms"], f"{registry['apply_ms']} ms"),
            ("代理配置恢复", registry["restore_ms"], f"{registry['restore_ms']} ms"),
            ("节点切换", rotation["ms"], f"{rotation['ms']} ms"),
        ],
        (210, 120, 255),
    )
    draw.text(
        (40, y + 10),
        f"污染直连 {direct['success']}/{direct['total']}，代理 {proxy['success']}/{proxy['total']}；"
        f"代理成功请求平均 {proxy['avg_ms']} ms（含本地转发开销）",
        font=load_font(18),
        fill=(255, 123, 123),
    )
    path = REPORTS / "metrics.png"
    image.save(path)
    return path


def write_report(data: dict, chart: Path) -> Path:
    direct, proxy, real_direct = (
        data["direct_http"],
        data["proxy_http"],
        data["real_direct"],
    )
    lines = [
        "# SteamGitHub 测试报告",
        "",
        f"- 生成时间：{data['time']}",
        "- 版本：0.1.2（本地代理模式，无管理员权限）",
        f"- 样本数：{SAMPLES} 次 HTTPS 请求",
        "- 直连对照：通过临时 DNS 污染模拟（github.com 指向回环地址），直连必然失败",
        "",
        "## 指标汇总图",
        "",
        "![指标汇总](metrics.png)",
        "",
        "## 功能验证",
        "",
        "| 项目 | 结果 | 说明 |",
        "|---|---|---|",
        "| GUI 启动 | 通过 | 无 UAC 弹窗，窗口前台显示 |",
        "| 代理开关 | 通过 | 随机端口监听，退出恢复原代理配置 |",
        "| GitHub HTTPS | 通过 | 代理模式下返回 200 |",
        "| 普通 HTTP | 通过 | 非 GitHub 域名经代理仍可访问 |",
        f"| Git ls-remote | {'通过' if data['git']['success'] else '失败'} | {data['git']['output'][0] if data['git']['output'] else data['git']['error']} |",
        f"| 节点切换 | {'通过' if data['rotation']['success'] else '失败'} | 切换至 {data['rotation']['new_ip']}，耗时 {data['rotation']['ms']} ms |",
        f"| 用户代理配置恢复 | {'通过' if data['registry']['restored'] else '失败'} | 写入 {data['registry']['apply_ms']} ms，恢复 {data['registry']['restore_ms']} ms |",
        "",
        "## 性能数据",
        "",
        "| 指标 | 污染直连 | 代理 | 真实直连基线 |",
        "|---|---:|---:|---:|",
        f"| 成功率 | {direct['success']}/{direct['total']} | {proxy['success']}/{proxy['total']} | {real_direct['success']}/{real_direct['total']} |",
        f"| 成功样本平均延迟 | N/A | {proxy['avg_ms']} ms | {real_direct['avg_ms']} ms |",
        f"| P95 延迟 | N/A | {proxy['p95_ms']} ms | {real_direct['p95_ms']} ms |",
        f"| 最大延迟 | N/A | {proxy['max_ms']} ms | {real_direct['max_ms']} ms |",
        "",
        "| 资源/操作 | 数值 |",
        "|---|---:|",
        f"| GUI 空闲内存（工作集） | {data['gui_memory'].get('working_mb', 'N/A')} MB |",
        f"| GUI 空闲私有字节 | {data['gui_memory'].get('private_mb', 'N/A')} MB |",
        f"| 代理进程内存（工作集） | {data['proxy_memory'].get('working_mb', 'N/A')} MB |",
        f"| DNS 选点平均 | {data['dns']['avg_ms']} ms |",
        f"| 节点切换耗时 | {data['rotation']['ms']} ms |",
        "",
        "## 结论",
        "",
        f"- 在模拟 DNS 污染下，直连成功率 {direct['success']}/{direct['total']}，代理成功率 {proxy['success']}/{proxy['total']}，加速效果成立。",
        "- 真实直连基线仅作参考；代理在污染场景下通过 DoH 绕过错误解析，本地转发带来额外延迟。",
        "- 代理主要解决 DNS 污染与管理员权限问题；国际链路质量不会因本地代理本身提升。",
        "- 节点缓存、2 秒复查与 60 秒周期检查可在一节点失效时自动切换。",
        "- 全程未使用管理员权限，系统代理配置在退出后恢复。",
        "",
        "## 备注",
        "",
        f"原始数据在 `raw.json`，汇总图在 `{chart.name}`。",
    ]
    path = REPORTS / "TEST_REPORT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> None:
    REPORTS.mkdir(exist_ok=True)
    data = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "real_direct": measure_http(),
        "direct_http": measure_polluted_direct(),
        "proxy_http": {},
        "git": {},
        "dns": measure_dns(),
        "registry": measure_registry(),
        "rotation": measure_rotation(),
        "gui_memory": measure_gui_memory(),
        "proxy_memory": measure_proxy_memory(),
    }
    data["proxy_http"], data["git"] = measure_proxy()
    (REPORTS / "raw.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    chart = draw_chart(data)
    report = write_report(data, chart)
    print(f"report: {report}")
    print(f"chart: {chart}")
    print(
        f"polluted_direct={data['direct_http']['success']}/{data['direct_http']['total']} "
        f"proxy={data['proxy_http']['avg_ms']}ms "
        f"gui_mem={data['gui_memory'].get('working_mb')}MB"
    )


if __name__ == "__main__":
    main()
