# 性能数据

> 网络环境会显著影响结果。下列数值用于展示测试方法和量级，不代表所有地区/运营商的固定表现。

## hosts 引流对比

数据来自 `scripts/compare_hosts.py`：5 轮交替，每模式约 3 分钟，每 2 秒请求一次。hosts 模式用 `curl --resolve github.com:443:127.0.0.1` 模拟 hosts 引流，不修改系统 hosts；TLS 仍端到端保留。

最近一次结果：

| 指标 | 真实直连 | hosts 引流 |
|---|---:|---:|
| 成功率 | 41 / 41（100%） | 37 / 37（100%） |
| 成功请求平均延迟 | 2691 ms | 3088 ms |
| P95 延迟 | 5176 ms | 6604 ms |

此前网络较好时，直连与 hosts 引流也都达到 100% 成功，hosts 的平均延迟约为直连的 1.4 倍。

结论：hosts 引流在可用性上持平或更好，能避免 DNS 污染导致的连接失败；但每次请求多了一次本地连接和节点探测开销，平均延迟通常高于直连约 1.4～1.5 倍。它不会改善国际链路质量。

## 与 SteamTools hosts 加速的差异

| 维度 | SteamTools hosts | SteamGitHub hosts |
|---|---|---|
| hosts 引流 | 是 | 是，仅主站 |
| 管理员权限 | 需要 | 需要，UAC 提权 |
| TLS | 本地解密后反向代理 | 原样透传，不解密 |
| 根证书 | 需要安装/信任 | 不需要 |
| 域名范围 | 多个 GitHub 域名 | 仅 `github.com` / `www.github.com` |
| 多解析线路 | DoH + UDP DNS | DoH + UDP DNS |
| 逐 IP 回退 | 是 | 是 |
| 自动健康检查 | 是 | 是，Watchdog 轮换 |
| 脚本注入 | 支持 | 不做 |

SteamGitHub 更轻，不安装根证书，也不解密 HTTPS；代价是缺少 SteamTools 的连接复用和 HTTP 层改写能力。

## 测试报告

完整报告与逐次原始数据位于仓库 `reports/`：

- `HOSTS_COMPARISON.md`：hosts 引流对比
- `hosts_comparison_raw.json`：逐次原始数据

复现：

```bash
uv sync
uv run python scripts/compare_hosts.py --duration 180 --interval 2 --rounds 5
```
