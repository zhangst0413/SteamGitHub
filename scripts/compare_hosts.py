"""对比直连与 hosts 接管的 GitHub 主站访问效果。"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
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


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * pct))]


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
    error = ""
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
        if not ok:
            error = (result.stderr.strip() or f"HTTP {status}")[:180]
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
    return {
        "total": len(samples),
        "success": len(ok),
        "availability": round(len(ok) / len(samples) * 100, 1) if samples else 0.0,
        "avg_ms": round(statistics.mean(times), 1) if times else 0.0,
        "p95_ms": percentile(times, 0.95),
        "max_ms": round(max(times), 1) if times else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=float, default=180.0)
    parser.add_argument("--interval", type=float, default=2.0)
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()

    server = HostsServer()
    watchdog = Watchdog(server)
    samples: dict[str, list[dict]] = {"direct": [], "hosts": []}
    block = args.duration / args.rounds
    started = time.monotonic()

    try:
        server.start()
        watchdog.start()
        for round_index in range(args.rounds):
            modes = ("direct", "hosts") if round_index % 2 == 0 else ("hosts", "direct")
            for mode in modes:
                deadline = time.monotonic() + block
                index = round_index
                while time.monotonic() < deadline:
                    url = TARGETS[index % len(TARGETS)]
                    sample = probe(url, mode == "hosts")
                    sample.update(
                        {
                            "t": round(time.monotonic() - started, 2),
                            "round": round_index + 1,
                            "mode": mode,
                            "url": url,
                            "node": server.nodes.get("github.com", ""),
                        }
                    )
                    samples[mode].append(sample)
                    index += 1
                    time.sleep(args.interval)
    finally:
        watchdog.stop()
        server.stop()

    REPORTS.mkdir(parents=True, exist_ok=True)
    raw = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "duration_s": args.duration,
        "interval_s": args.interval,
        "rounds": args.rounds,
        "samples": samples,
    }
    raw_path = REPORTS / "hosts_comparison_raw.json"
    raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# hosts 加速效果对比",
        "",
        f"- 生成时间：{raw['time']}",
        f"- 每模式总时长：{args.duration / 60:.1f} 分钟，{args.rounds} 轮交替",
        "- hosts 模式用 `curl --resolve github.com:443:127.0.0.1` 模拟 hosts 引流，不修改系统 hosts；TLS 仍端到端保留",
        "",
        "| 模式 | 成功/总数 | 可用率 | 平均延迟 | P95 |",
        "|---|---:|---:|---:|---:|",
    ]
    for mode in ("direct", "hosts"):
        item = summarize(samples[mode])
        lines.append(
            f"| {mode} | {item['success']}/{item['total']} | {item['availability']}% | "
            f"{item['avg_ms']} ms | {item['p95_ms']} ms |"
        )
    report_path = REPORTS / "HOSTS_COMPARISON.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"report: {report_path}")
    print(f"raw: {raw_path}")
    for mode in ("direct", "hosts"):
        item = summarize(samples[mode])
        print(
            f"{mode}: {item['success']}/{item['total']} ({item['availability']}%) "
            f"avg={item['avg_ms']}ms p95={item['p95_ms']}ms"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
