# 性能数据

> 网络环境会显著影响结果。下列数值用于展示测试方法和量级，不代表所有地区/运营商的固定表现。

## 连续 15 分钟对比

数据来自 Rust 对比程序 `src/bin/compare.rs`：总时长 15 分钟，5 轮交替，每模式约 7.5 分钟，每 2 秒请求一次。hosts 模式用 `resolve github.com → 127.0.0.1:443` 模拟 hosts 引流，不修改系统 hosts；TLS 仍端到端保留。

| 指标 | 真实直连 | hosts 引流 |
|---|---:|---:|
| 成功 / 总数 | 149 / 149 | 147 / 147 |
| 可用率 | 100% | 100% |
| 成功请求平均延迟 | 1022 ms | 1054 ms |
| P95 延迟 | 2053 ms | 2303 ms |

本轮网络下两者可用率接近，hosts 延迟约高 3%。此前 Python 版本在网络较差时，hosts 曾表现出更高的可用率和更短的连续失败。

## 内存占用

Rust 测试进程工作集平均 13.1 MB，峰值 13.5 MB；私有字节平均 3.7 MB，峰值 4.1 MB。

## 与 SteamTools hosts 加速的差异

| 维度 | SteamTools hosts | SteamGitHub hosts |
|---|---|---|
| 实现语言 | C# / .NET | Rust |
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
- `hosts_comparison_raw.json`：逐次请求与内存采样

复现：

```bash
cargo run --release --bin compare -- --duration 900 --interval 2 --rounds 5
```
