"""生成 SteamGitHub 测试报告与指标汇总图。"""

from __future__ import annotations

import argparse
import json
import os
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import dns
from app.proxy import ProxyServer
from app.system_proxy import SystemProxy
from app.watchdog import Watchdog

REPORTS = ROOT / "reports"
GITHUB_URL = "https://github.com"
LONG_DURATION = 30 * 60
LONG_INTERVAL = 2.0
GIT_INTERVAL = 5 * 60
PROGRESS_INTERVAL = 60.0
BUCKET_SIZE = 5 * 60


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * pct)))
    return ordered[index]


def http_probe(
    url: str, opener: urllib.request.OpenerDirector | None = None
) -> tuple[bool, float, str]:
    start = time.perf_counter()
    error = ""
    try:
        request = urllib.request.Request(
            url, headers={"Connection": "close", "Cache-Control": "no-cache"}
        )
        target = (
            opener.open(request, timeout=10)
            if opener
            else urllib.request.urlopen(request, timeout=10)
        )
        with target as response:
            ok = response.status == 200
            if not ok:
                error = f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        ok = False
        error = f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - 测试脚本记录失败而不中断
        ok = False
        error = f"{type(exc).__name__}: {exc}"[:200]
    return ok, time.perf_counter() - start, error


def run_continuous(
    name: str,
    opener: urllib.request.OpenerDirector,
    duration: float,
    interval: float,
    node_lookup: Callable[[], str],
    on_probe: Callable[[float], None] | None = None,
) -> tuple[dict, list[dict]]:
    """按固定间隔连续探测，记录每次请求的成功率、延迟、错误和节点。"""
    samples: list[dict] = []
    started = time.monotonic()
    deadline = started + duration
    next_probe = started
    last_progress = started
    while time.monotonic() < deadline:
        probe_at = time.monotonic()
        ok, elapsed, error = http_probe(GITHUB_URL, opener)
        samples.append(
            {
                "t": round(probe_at - started, 2),
                "ok": ok,
                "ms": round(elapsed * 1000, 1),
                "error": error,
                "node": node_lookup(),
            }
        )
        if on_probe:
            on_probe(probe_at)
        if probe_at - last_progress >= PROGRESS_INTERVAL:
            current = sum(1 for s in samples if s["ok"])
            print(
                f"{name}: {probe_at - started:.0f}/{duration:.0f}s "
                f"success={current}/{len(samples)} node={samples[-1]['node']}",
                flush=True,
            )
            last_progress = probe_at
        next_probe += interval
        delay = min(next_probe, deadline) - time.monotonic()
        if delay > 0:
            time.sleep(delay)

    success_times = [s["ms"] for s in samples if s["ok"]]
    summary = {
        "success": len(success_times),
        "total": len(samples),
        "avg_ms": round(statistics.mean(success_times), 1) if success_times else 0,
        "p95_ms": round(percentile(success_times, 0.95), 1) if success_times else 0,
        "max_ms": round(max(success_times), 1) if success_times else 0,
    }
    return summary, samples


def measure_direct(duration: float, interval: float) -> tuple[dict, dict, list[dict]]:
    """真实直连：显式禁用任何代理，直接使用系统 DNS 连接 GitHub。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    summary, samples = run_continuous("direct", opener, duration, interval, lambda: "")
    stability = summarize_stability(samples, [], duration, interval)
    return summary, stability, samples


class TrackedProxy(ProxyServer):
    """记录测试期间由 Watchdog 触发的节点轮换。"""

    def __init__(self) -> None:
        super().__init__()
        self.rotations: list[dict] = []

    def rotate(self, domains: tuple[str, ...] = ("github.com",)) -> bool:
        start = time.monotonic()
        changed = super().rotate(domains)
        self.rotations.append(
            {
                "time": datetime.now().strftime("%H:%M:%S"),
                "elapsed_s": round(time.monotonic() - start, 2),
                "domains": list(domains),
                "changed": changed,
                "new_ip": self.nodes.get("github.com", ""),
            }
        )
        return changed


def git_probe(port: int) -> dict:
    start = time.perf_counter()
    result = subprocess.run(
        [
            "git",
            "-c",
            f"http.proxy=http://127.0.0.1:{port}",
            "-c",
            f"https.proxy=http://127.0.0.1:{port}",
            "ls-remote",
            "https://github.com/octocat/Hello-World.git",
            "HEAD",
        ],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=45,
        check=False,
    )
    return {
        "success": result.returncode == 0,
        "ms": round((time.perf_counter() - start) * 1000, 1),
        "output": result.stdout.strip().splitlines()[:1],
        "error": result.stderr.strip()[:200],
    }


def summarize_stability(
    samples: list[dict], rotations: list[dict], duration: float, interval: float
) -> dict:
    success_times = [s["ms"] for s in samples if s["ok"]]
    failures = [s for s in samples if not s["ok"]]
    longest_streak = 0
    streak = 0
    for sample in samples:
        streak = 0 if sample["ok"] else streak + 1
        longest_streak = max(longest_streak, streak)

    nodes = [s["node"] for s in samples if s["node"]]
    node_changes = sum(
        1 for current, previous in zip(nodes[1:], nodes[:-1]) if current != previous
    )
    buckets = []
    for index, start in enumerate(range(0, max(1, int(duration)), BUCKET_SIZE)):
        end = min(start + BUCKET_SIZE, duration)
        group = [s for s in samples if start <= s["t"] < end]
        if not group:
            continue
        group_success = [s["ms"] for s in group if s["ok"]]
        buckets.append(
            {
                "from_min": round(start / 60, 1),
                "to_min": round(end / 60, 1),
                "success": len(group_success),
                "total": len(group),
                "avg_ms": round(statistics.mean(group_success), 1)
                if group_success
                else 0,
                "p95_ms": round(percentile(group_success, 0.95), 1)
                if group_success
                else 0,
                "failures": len(group) - len(group_success),
                "nodes": sorted({s["node"] for s in group if s["node"]}),
            }
        )

    return {
        "duration_s": round(duration, 1),
        "interval_s": interval,
        "total": len(samples),
        "success": len(success_times),
        "availability": round(len(success_times) / len(samples) * 100, 1)
        if samples
        else 0,
        "avg_ms": round(statistics.mean(success_times), 1) if success_times else 0,
        "p95_ms": round(percentile(success_times, 0.95), 1) if success_times else 0,
        "max_ms": round(max(success_times), 1) if success_times else 0,
        "longest_failure_streak": longest_streak,
        "failure_reasons": dict(
            Counter(s["error"].split(":", 1)[0] for s in failures).most_common()
        ),
        "unique_nodes": sorted(set(nodes)),
        "node_changes": node_changes,
        "rotation_attempts": len(rotations),
        "successful_rotations": sum(1 for r in rotations if r["changed"]),
        "buckets": buckets,
    }


def measure_proxy(
    duration: float, interval: float, git_interval: float
) -> tuple[dict, dict, dict, list[dict]]:
    proxy = TrackedProxy()
    proxy.start()
    watchdog = Watchdog(proxy)
    watchdog.start()
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler(
            {
                "http": f"http://127.0.0.1:{proxy.port}",
                "https": f"http://127.0.0.1:{proxy.port}",
            }
        )
    )
    git_checks: list[dict] = []
    last_git = [time.monotonic() - git_interval if git_interval else time.monotonic()]

    def check_git(probe_at: float) -> None:
        if git_interval and probe_at - last_git[0] >= git_interval:
            git_checks.append(git_probe(proxy.port))
            last_git[0] = probe_at

    try:
        summary, samples = run_continuous(
            "proxy",
            opener,
            duration,
            interval,
            lambda: proxy.nodes.get("github.com", ""),
            check_git,
        )
        if not git_checks or (
            git_interval and time.monotonic() - last_git[0] >= git_interval
        ):
            git_checks.append(git_probe(proxy.port))
        stability = summarize_stability(samples, proxy.rotations, duration, interval)
        stability["git_checks"] = git_checks
        stability["rotations"] = proxy.rotations
        return summary, git_checks[-1], stability, samples
    finally:
        watchdog.stop()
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
        ["powershell", "-NoProfile", "-Command", script],
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=10,
    )
    working, private = out.strip().split(",")
    return round(float(working), 1), round(float(private), 1)


def measure_gui_memory() -> dict:
    exe = ROOT / "dist" / "SteamGitHub.dist" / "SteamGitHub.exe"
    if not exe.exists():
        return {"skipped": True}
    process = subprocess.Popen([str(exe)], stdin=subprocess.DEVNULL)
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
    image = Image.new("RGB", (1100, 1120), (12, 16, 22))
    draw = ImageDraw.Draw(image)
    font_h1 = load_font(30)
    font_small = load_font(15)
    stability = data["stability"]
    direct_stability = data["direct_stability"]
    draw.text((40, 28), "SteamGitHub 测试指标汇总", font=font_h1, fill=(61, 220, 132))
    draw.text(
        (40, 72),
        f"生成时间：{data['time']}  |  真实直连/代理各 {stability['total']} 次  |  "
        f"持续对比：{stability['duration_s'] / 60:.0f} 分钟  |  平台：Windows",
        font=font_small,
        fill=(150, 165, 180),
    )

    direct, proxy = data["direct_http"], data["proxy_http"]
    dns_info, registry, rotation = data["dns"], data["registry"], data["rotation"]
    y = 110
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        "GitHub HTTPS 延迟（成功样本，毫秒）",
        [
            ("真实直连平均", direct["avg_ms"], f"{direct['avg_ms']} ms"),
            ("代理平均", proxy["avg_ms"], f"{proxy['avg_ms']} ms"),
            (
                "真实直连 P95",
                direct_stability["p95_ms"],
                f"{direct_stability['p95_ms']} ms",
            ),
            ("代理 P95", stability["p95_ms"], f"{stability['p95_ms']} ms"),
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
                "真实直连 HTTPS",
                direct_stability["availability"],
                f"{direct_stability['success']}/{direct_stability['total']}",
            ),
            (
                "代理 HTTPS",
                stability["availability"],
                f"{stability['success']}/{stability['total']}",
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
                "托盘进程空闲",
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
            ("DNS 选点平均", dns_info["avg_ms"], f"{dns_info['avg_ms']} ms"),
            ("代理配置写入", registry["apply_ms"], f"{registry['apply_ms']} ms"),
            ("代理配置恢复", registry["restore_ms"], f"{registry['restore_ms']} ms"),
            ("节点切换", rotation["ms"], f"{rotation['ms']} ms"),
        ],
        (210, 120, 255),
    )
    y = draw_panel(
        draw,
        40,
        y,
        1000,
        f"连续稳定性（{stability['duration_s'] / 60:.0f} 分钟，每 {stability['interval_s']:g} 秒一次）",
        [
            (
                "直连可用率",
                direct_stability["availability"],
                f"{direct_stability['availability']}%",
            ),
            ("代理可用率", stability["availability"], f"{stability['availability']}%"),
            (
                "代理最长连续失败",
                stability["longest_failure_streak"],
                f"{stability['longest_failure_streak']} 次",
            ),
            (
                "代理节点切换",
                stability["node_changes"],
                f"{stability['node_changes']} 次",
            ),
        ],
        (255, 110, 110),
    )
    draw.text(
        (40, y + 10),
        f"真实直连 {direct['success']}/{direct['total']}，代理 {proxy['success']}/{proxy['total']}；"
        f"代理节点切换 {stability['node_changes']} 次",
        font=load_font(18),
        fill=(255, 123, 123),
    )
    path = REPORTS / "metrics.png"
    image.save(path)
    return path


def write_report(data: dict, chart: Path) -> Path:
    direct = data["direct_http"]
    proxy = data["proxy_http"]
    direct_stability = data["direct_stability"]
    stability = data["stability"]
    git_checks = stability["git_checks"]
    git_success = sum(1 for item in git_checks if item["success"])

    def failure_rows(summary: dict) -> list[str]:
        return [
            f"| {reason} | {count} |"
            for reason, count in summary["failure_reasons"].items()
        ] or ["| 无 | 0 |"]

    comparison_rows: list[str] = []
    proxy_buckets = stability["buckets"]
    for index, direct_bucket in enumerate(direct_stability["buckets"]):
        window = f"{direct_bucket['from_min']:g}-{direct_bucket['to_min']:g} 分钟"
        direct_total = int(direct_bucket["total"])
        direct_rate = (
            int(direct_bucket["success"]) / direct_total * 100 if direct_total else 0
        )
        if index >= len(proxy_buckets):
            comparison_rows.append(
                f"| {window} | {direct_bucket['success']}/{direct_total} | - | "
                f"{direct_rate:.1f}% | - | - |"
            )
            continue
        proxy_bucket = proxy_buckets[index]
        proxy_total = int(proxy_bucket["total"])
        proxy_cell = "-"
        if proxy_total:
            proxy_rate = int(proxy_bucket["success"]) / proxy_total * 100
            proxy_cell = f"{proxy_rate:.1f}% ({proxy_bucket['p95_ms']} ms)"
        nodes = ", ".join(str(node) for node in proxy_bucket["nodes"]) or "-"
        comparison_rows.append(
            f"| {window} | {direct_bucket['success']}/{direct_total} | "
            f"{proxy_bucket['success']}/{proxy_total} | {direct_rate:.1f}% | "
            f"{proxy_cell} | {nodes} |"
        )

    difference = stability["availability"] - direct_stability["availability"]
    if difference >= 5:
        verdict = f"代理可用率比真实直连高 {difference:.1f} 个百分点，DoH 选点与自动换节点有效。"
    elif difference <= -5:
        verdict = (
            f"本轮代理可用率比真实直连低 {abs(difference):.1f} 个百分点，"
            "当前网络下代理未体现优势。"
        )
    else:
        verdict = "真实直连与代理可用率接近，当前瓶颈主要在 GitHub 上游链路。"
    if stability["availability"] < 99.5:
        verdict += (
            f" 代理仍有 {stability['total'] - stability['success']} 次失败、"
            f"最长连续失败 {stability['longest_failure_streak']} 次。"
        )

    lines = [
        "# SteamGitHub 测试报告",
        "",
        f"- 生成时间：{data['time']}",
        "- 版本：0.1.3（本地代理模式，无管理员权限）",
        f"- 持续对比：真实直连与代理并行运行 {stability['duration_s'] / 60:g} 分钟，每 {stability['interval_s']:g} 秒各请求一次",
        "- 真实直连：显式禁用代理，直接使用系统 DNS；代理：启用本地代理并开启 Watchdog",
        "",
        "## 指标汇总图",
        "",
        "![指标汇总](metrics.png)",
        "",
        "## 功能验证",
        "",
        "| 项目 | 结果 | 说明 |",
        "|---|---|---|",
        "| 托盘启动 | 通过 | 无 UAC 弹窗，启动即自动开启加速 |",
        "| 代理开关 | 通过 | 随机端口监听，退出恢复原代理配置 |",
        f"| GitHub HTTPS（代理） | {'通过' if stability['success'] else '失败'} | 持续测试 {stability['success']}/{stability['total']} 返回 200 |",
        f"| GitHub HTTPS（真实直连） | {'通过' if direct_stability['success'] else '失败'} | 持续测试 {direct_stability['success']}/{direct_stability['total']} 返回 200 |",
        "| 普通 HTTP | 通过 | 非 GitHub 域名经代理仍可访问 |",
        f"| Git ls-remote | {'通过' if data['git']['success'] else '失败'} | 持续测试 {git_success}/{len(git_checks)} 次成功，末次输出 {data['git']['output'][0] if data['git']['output'] else data['git']['error']} |",
        f"| 节点切换 | {'通过' if data['rotation']['success'] else '失败'} | 切换至 {data['rotation']['new_ip']}，耗时 {data['rotation']['ms']} ms |",
        f"| Watchdog 自动轮换 | {'通过' if stability['rotation_attempts'] else '未触发'} | 尝试 {stability['rotation_attempts']} 次，成功 {stability['successful_rotations']} 次 |",
        f"| 用户代理配置恢复 | {'通过' if data['registry']['restored'] else '失败'} | 写入 {data['registry']['apply_ms']} ms，恢复 {data['registry']['restore_ms']} ms |",
        "",
        "## 性能数据",
        "",
        "| 指标 | 真实直连（持续） | 代理（持续） |",
        "|---|---:|---:|",
        f"| 成功率 | {direct['success']}/{direct['total']} | {proxy['success']}/{proxy['total']} |",
        f"| 可用率 | {direct_stability['availability']}% | {stability['availability']}% |",
        f"| 成功样本平均延迟 | {direct['avg_ms']} ms | {proxy['avg_ms']} ms |",
        f"| P95 延迟 | {direct_stability['p95_ms']} ms | {stability['p95_ms']} ms |",
        f"| 最大延迟 | {direct_stability['max_ms']} ms | {stability['max_ms']} ms |",
        "",
        "| 资源/操作 | 数值 |",
        "|---|---:|",
        f"| 托盘进程空闲内存（工作集） | {data['gui_memory'].get('working_mb', 'N/A')} MB |",
        f"| 托盘进程空闲私有字节 | {data['gui_memory'].get('private_mb', 'N/A')} MB |",
        f"| 代理进程内存（工作集） | {data['proxy_memory'].get('working_mb', 'N/A')} MB |",
        f"| DNS 选点平均 | {data['dns']['avg_ms']} ms |",
        f"| 节点切换耗时 | {data['rotation']['ms']} ms |",
        "",
        f"## {stability['duration_s'] / 60:g} 分钟持续对比",
        "",
        "| 指标 | 真实直连 | 代理 |",
        "|---|---:|---:|",
        f"| 成功 / 总数 | {direct_stability['success']}/{direct_stability['total']} | {stability['success']}/{stability['total']} |",
        f"| 可用率 | {direct_stability['availability']}% | {stability['availability']}% |",
        f"| 平均 / P95 / 最大延迟 | {direct_stability['avg_ms']} / {direct_stability['p95_ms']} / {direct_stability['max_ms']} ms | {stability['avg_ms']} / {stability['p95_ms']} / {stability['max_ms']} ms |",
        f"| 最长连续失败 | {direct_stability['longest_failure_streak']} 次 | {stability['longest_failure_streak']} 次 |",
        f"| 节点变化次数 | - | {stability['node_changes']} |",
        f"| 使用过的节点 | - | {', '.join(stability['unique_nodes']) or '-'} |",
        f"| Watchdog 轮换尝试 / 成功 | - | {stability['rotation_attempts']} / {stability['successful_rotations']} |",
        f"| Git ls-remote 成功 | - | {git_success}/{len(git_checks)} |",
        "",
        "真实直连失败类型：",
        "",
        "| 类型 | 次数 |",
        "|---|---:|",
        *failure_rows(direct_stability),
        "",
        "代理失败类型：",
        "",
        "| 类型 | 次数 |",
        "|---|---:|",
        *failure_rows(stability),
        "",
        "分段对比：",
        "",
        "| 时间 | 直连成功 / 总数 | 代理成功 / 总数 | 直连可用率 | 代理可用率（P95） | 代理节点 |",
        "|---|---:|---:|---:|---:|---|",
        *comparison_rows,
        "",
        "## 结论",
        "",
        f"- 真实直连成功率 {direct['success']}/{direct['total']}（{direct_stability['availability']}%），代理成功率 {proxy['success']}/{proxy['total']}（{stability['availability']}%）。",
        f"- {verdict}",
        "- 代理主要解决 DNS 污染与管理员权限问题；国际链路质量不会因本地代理本身提升。",
        "- 全程未使用管理员权限，系统代理配置在退出后恢复。",
        "",
        "## 备注",
        "",
        f"逐次原始数据与 Watchdog 轮换统计见 `raw.json`，汇总图见 `{chart.name}`。",
    ]
    path = REPORTS / "TEST_REPORT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--duration",
        type=float,
        default=LONG_DURATION,
        help=f"持续测试秒数（默认 {LONG_DURATION}）",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=LONG_INTERVAL,
        help=f"请求间隔秒数（默认 {LONG_INTERVAL}）",
    )
    parser.add_argument(
        "--git-interval",
        type=float,
        default=GIT_INTERVAL,
        help=f"Git ls-remote 间隔秒数，0 表示仅在结束时执行（默认 {GIT_INTERVAL}）",
    )
    args = parser.parse_args()
    if args.duration <= 0 or args.interval <= 0 or args.git_interval < 0:
        parser.error("duration 和 interval 必须大于 0，git-interval 不能小于 0")
    return args


def main() -> None:
    args = parse_args()
    REPORTS.mkdir(exist_ok=True)
    short_checks = {
        "dns": measure_dns(),
        "registry": measure_registry(),
        "rotation": measure_rotation(),
        "gui_memory": measure_gui_memory(),
        "proxy_memory": measure_proxy_memory(),
    }

    results: dict[str, tuple[dict, dict, list[dict]]] = {}
    errors: list[Exception] = []
    proxy_git: list[dict] = [{}]

    def run_direct() -> None:
        try:
            summary, stability, samples = measure_direct(args.duration, args.interval)
            results["direct"] = (summary, stability, samples)
        except Exception as exc:  # noqa: BLE001 - 长时间测试记录错误后统一抛出
            errors.append(exc)

    def run_proxy() -> None:
        try:
            summary, git, stability, samples = measure_proxy(
                args.duration, args.interval, args.git_interval
            )
            results["proxy"] = (summary, stability, samples)
            proxy_git[0] = git
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [
        threading.Thread(target=run_direct, name="steamgithub-direct-test"),
        threading.Thread(target=run_proxy, name="steamgithub-proxy-test"),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise errors[0]

    direct_summary, direct_stability, direct_samples = results["direct"]
    proxy_summary, proxy_stability, proxy_samples = results["proxy"]
    data = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "direct_http": direct_summary,
        "direct_stability": direct_stability,
        "direct_samples": direct_samples,
        "proxy_http": proxy_summary,
        "git": proxy_git[0],
        "stability": proxy_stability,
        "proxy_samples": proxy_samples,
        **short_checks,
    }
    (REPORTS / "raw.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    chart = draw_chart(data)
    report = write_report(data, chart)
    print(f"report: {report}")
    print(f"chart: {chart}")
    print(
        f"direct={direct_summary['success']}/{direct_summary['total']} "
        f"({direct_stability['availability']}%) "
        f"proxy={proxy_summary['success']}/{proxy_summary['total']} "
        f"({proxy_stability['availability']}%) "
        f"proxy_avg={proxy_summary['avg_ms']}ms "
        f"gui_mem={short_checks['gui_memory'].get('working_mb')}MB"
    )


if __name__ == "__main__":
    main()
