"""连续对比直连与 hosts 接管的 GitHub 主站访问效果和资源占用。"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.forwarder import HostsServer
from app.watchdog import Watchdog

REPORTS = ROOT / "reports"
TARGETS = (
    "https://github.com/",
    "https://github.com/zhangst0413/SteamGitHub",
    "https://github.com/zhangst0413/SteamGitHub/tree/develop",
)
MEMORY_INTERVAL = 30.0


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * pct))]


def memory_usage() -> tuple[float, float]:
    """返回当前进程的 working set / private bytes（MB）。"""
    if sys.platform != "win32":
        return 0.0, 0.0
    script = (
        f"$p = Get-Process -Id {os.getpid()}; "
        "'{0},{1}' -f ($p.WorkingSet64/1MB),($p.PrivateMemorySize64/1MB)"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        text=True,
        timeout=10,
        check=False,
    )
    try:
        working, private = result.stdout.strip().split(",")
        return round(float(working), 1), round(float(private), 1)
    except ValueError:
        return 0.0, 0.0


def probe(url: str, host_mode: bool) -> dict:
    command = [
        "curl",
        "-sS",
        "-o",
        "NUL",
        "-w",
        "%{http_code} %{time_total}",
        "--noproxy",
        "*",
        "--max-time",
        "12",
    ]
    if host_mode:
        command += ["--resolve", "github.com:443:127.0.0.1"]
    command.append(url)
    start = time.perf_counter()
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            timeout=15,
            check=False,
        )
        parts = result.stdout.strip().split()
        status = int(parts[0]) if parts and parts[0].isdigit() else 0
        ok = status == 200
        error = (result.stderr.strip() or f"HTTP {status}")[:180] if not ok else ""
    except Exception as exc:  # noqa: BLE001 - 测试脚本记录失败而不中断
        ok, status = False, 0
        error = f"{type(exc).__name__}: {exc}"[:180]
    return {
        "ok": ok,
        "ms": round((time.perf_counter() - start) * 1000, 1),
        "status": status,
        "error": error,
    }


def summarize(samples: list[dict]) -> dict:
    ok = [sample for sample in samples if sample["ok"]]
    times = [sample["ms"] for sample in ok]
    streak = longest = 0
    for sample in samples:
        streak = 0 if sample["ok"] else streak + 1
        longest = max(longest, streak)
    nodes = [sample["node"] for sample in samples if sample.get("node")]
    changes = sum(1 for a, b in zip(nodes[1:], nodes[:-1]) if a != b)
    reasons = Counter(
        sample["error"].split(":", 1)[0]
        for sample in samples
        if not sample["ok"] and sample["error"]
    )
    return {
        "total": len(samples),
        "success": len(ok),
        "availability": round(len(ok) / len(samples) * 100, 1) if samples else 0.0,
        "avg_ms": round(statistics.mean(times), 1) if times else 0.0,
        "p95_ms": percentile(times, 0.95),
        "max_ms": round(max(times), 1) if times else 0.0,
        "longest_failure_streak": longest,
        "node_changes": changes,
        "failure_reasons": dict(reasons),
    }


def summarize_memory(samples: list[dict]) -> dict:
    working = [sample["working_mb"] for sample in samples]
    private = [sample["private_mb"] for sample in samples]
    return {
        "samples": len(samples),
        "avg_working_mb": round(statistics.mean(working), 1) if working else 0.0,
        "max_working_mb": round(max(working), 1) if working else 0.0,
        "avg_private_mb": round(statistics.mean(private), 1) if private else 0.0,
        "max_private_mb": round(max(private), 1) if private else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=900.0, help="总测试秒数")
    parser.add_argument("--interval", type=float, default=2.0, help="请求间隔秒数")
    parser.add_argument("--rounds", type=int, default=5, help="交替轮数")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be >= 1")

    server = HostsServer()
    watchdog = Watchdog(server)
    samples: dict[str, list[dict]] = {"direct": [], "hosts": []}
    block = args.duration / (2 * args.rounds)
    started = time.monotonic()
    baseline_working, baseline_private = memory_usage()
    memory_samples: list[dict] = []
    last_memory = started

    try:
        server.start()
        watchdog.start()
        for round_index in range(args.rounds):
            modes = ("direct", "hosts") if round_index % 2 == 0 else ("hosts", "direct")
            for mode in modes:
                deadline = min(time.monotonic() + block, started + args.duration)
                index = round_index
                while time.monotonic() < deadline:
                    url = TARGETS[index % len(TARGETS)]
                    sample = probe(url, mode == "hosts")
                    now = time.monotonic()
                    sample.update(
                        {
                            "t": round(now - started, 2),
                            "round": round_index + 1,
                            "mode": mode,
                            "url": url,
                            "node": server.nodes.get("github.com", ""),
                        }
                    )
                    samples[mode].append(sample)
                    if now - last_memory >= MEMORY_INTERVAL:
                        working, private = memory_usage()
                        memory_samples.append(
                            {
                                "t": round(now - started, 2),
                                "working_mb": working,
                                "private_mb": private,
                            }
                        )
                        last_memory = now
                    index += 1
                    time.sleep(args.interval)
    finally:
        watchdog.stop()
        server.stop()

    summary = summarize_memory(memory_samples)
    REPORTS.mkdir(parents=True, exist_ok=True)
    raw = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "duration_s": args.duration,
        "interval_s": args.interval,
        "rounds": args.rounds,
        "memory": {
            "baseline": {
                "working_mb": baseline_working,
                "private_mb": baseline_private,
            },
            "samples": memory_samples,
            "summary": summary,
        },
        "samples": samples,
    }
    raw_path = REPORTS / "hosts_comparison_raw.json"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# hosts 加速效果对比",
        "",
        f"- 生成时间：{raw['time']}",
        f"- 总时长：{args.duration / 60:.1f} 分钟，{args.rounds} 轮交替，每模式约 {args.duration / 2 / 60:.1f} 分钟，间隔 {args.interval:g} 秒",
        "- hosts 模式用 `curl --resolve github.com:443:127.0.0.1` 模拟 hosts 引流，不修改系统 hosts；TLS 仍端到端保留",
        "- 内存为测试进程（含转发器与 Watchdog）的采样值，PowerShell 子进程为瞬时采样",
        "",
        "| 模式 | 成功/总数 | 可用率 | 平均延迟 | P95 | 最长连续失败 | 节点切换 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mode in ("direct", "hosts"):
        item = summarize(samples[mode])
        lines.append(
            f"| {mode} | {item['success']}/{item['total']} | {item['availability']}% | "
            f"{item['avg_ms']} ms | {item['p95_ms']} ms | "
            f"{item['longest_failure_streak']} | {item['node_changes']} |"
        )

    lines.extend(
        [
            "",
            "## 内存占用",
            "",
            "| 指标 | 工作集 MB | 私有字节 MB |",
            "|---|---:|---:|",
            f"| 启动前 | {baseline_working} | {baseline_private} |",
            f"| 平均 | {summary['avg_working_mb']} | {summary['avg_private_mb']} |",
            f"| 峰值 | {summary['max_working_mb']} | {summary['max_private_mb']} |",
            "",
            "## 失败类型",
            "",
        ]
    )
    for mode in ("direct", "hosts"):
        item = summarize(samples[mode])
        detail = (
            ", ".join(
                f"{key}: {value}" for key, value in item["failure_reasons"].items()
            )
            or "无"
        )
        lines.append(f"- {mode}: {detail}")

    report_path = REPORTS / "HOSTS_COMPARISON.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report: {report_path}")
    print(f"raw: {raw_path}")
    for mode in ("direct", "hosts"):
        item = summarize(samples[mode])
        print(
            f"{mode}: {item['success']}/{item['total']} ({item['availability']}%) "
            f"avg={item['avg_ms']}ms p95={item['p95_ms']}ms "
            f"streak={item['longest_failure_streak']}"
        )
    print(
        f"memory: working avg={summary['avg_working_mb']}MB "
        f"max={summary['max_working_mb']}MB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
