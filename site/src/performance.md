# 性能数据

> 网络环境会显著影响结果。下列数值用于展示测试方法和量级，不代表所有地区/运营商的固定表现。

## 连续 15 分钟对比

数据来自 `scripts/compare_hosts.py`：总时长 15 分钟，5 轮交替，每模式约 7.5 分钟，每 2 秒请求一次。hosts 模式用 `curl --resolve github.com:443:127.0.0.1` 模拟 hosts 引流，不修改系统 hosts；TLS 仍端到端保留。

| 指标 | 真实直连 | hosts 引流 |
|---|---:|---:|
| 成功 / 总数 | 36 / 84 | 53 / 86 |
| 可用率 | 42.9% | 61.6% |
| 成功请求平均延迟 | 3300 ms | 3389 ms |
| P95 延迟 | 6949 ms | 5860 ms |
| 最长连续失败 | 35 次 | 21 次 |
| 节点切换 | - | 2 次 |

在网络较差的这轮测试中，hosts 引流可用率更高，连续失败更短，延迟与直连接近。此前网络较好时，两者都达到 100% 成功。

## 内存占用

内存为测试进程（含转发器与 Watchdog）的采样值：

| 指标 | 工作集 MB | 私有字节 MB |
|---|---:|---:|
| 启动前 | 27.0 | 15.8 |
| 平均 | 31.1 | 18.0 |
| 峰值 | 32.2 | 19.4 |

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

- `HOSTS_COMPARISON.md`：15 分钟 hosts 引流对比
- `hosts_comparison_raw.json`：逐次请求、失败类型和内存采样

复现：

```bash
uv sync
uv run python scripts/compare_hosts.py
```
