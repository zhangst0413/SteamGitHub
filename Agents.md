# Agents.md

## 项目概述

SteamGitHub 加速桌面端：Rust + 系统托盘，无窗口界面、无前端、无 Node.js、无 Python。当前实现为 hosts 加速模式：通过管理员权限临时写入 hosts，把 GitHub 主站引流到本机 443 端口；参考 SteamTools 的 hosts 方案，但不做 TLS 中间人和根证书安装。

## 目录

- `Cargo.toml` / `Cargo.lock`：Rust 依赖与锁定文件。
- `src/main.rs`：CLI、提权、托盘与 CLI 分发。
- `src/lib.rs`：模块导出。
- `src/hosts.rs`：标记式 hosts 写入与还原，只管理 `github.com` / `www.github.com`。
- `src/forwarder.rs`：监听 `127.0.0.1:443`，按健康候选逐 IP 连接并原样转发 TLS 字节。
- `src/dns.rs`：多 DoH + 可信 UDP DNS、静态 IP 兜底、健康候选、逐 IP 回退、失败节点隔离。
- `src/service.rs`：加速服务与 Watchdog。
- `src/tray.rs`：系统托盘。
- `src/bin/compare.rs`：直连与 hosts 引流的 15 分钟对比测试。
- `build/tray.ico`：托盘与应用图标。
- `reports/`：测试报告与原始数据。
- `book.toml`、`site/src/`：mdBook 官网源码；`.github/workflows/deploy.yml` 发布到 GitHub Pages。

## 核心功能

- hosts 模式：非管理员启动会 UAC 提权；管理员进程监听 `127.0.0.1:443`，用标记区把 `github.com` / `www.github.com` 指向 `127.0.0.1`；退出时还原 hosts。
- DNS 安全：不使用系统 DNS 和本地/回环地址，避免把加速域名再次解析回本机。
- 节点选择：多 DoH + 可信 UDP DNS → 磁盘缓存 → 静态 GitHub IPv4；TCP/TLS/HTTP 探测并按响应延迟排序，健康列表缓存 30 秒。
- 故障切换：连接失败或空响应立即隔离节点并换下一个；Watchdog 启动 3 秒后首查，之后每 20 秒检查，只轮换 `github.com`。
- TLS：`127.0.0.1:443` 只做字节透传，证书由客户端与 GitHub 正常协商，不解密、不安装根证书。
- CLI：`--status`、`--test`、`--serve`；无参启动托盘模式。

## 开发约定

- 使用 **cargo** 管理 Rust 依赖与构建。
- 修改后必须执行：
  - `cargo fmt --all`
  - `cargo clippy --all-targets -- -D warnings`
  - `cargo build --release`
- 基础验证：
  - `cargo test`
  - `cargo run --release -- --status`
  - `cargo run --release -- --test`
- hosts 写入只允许带标记区，必须保存用户原有映射并在退出时还原；不得把静态 GitHub IP 直接写进 hosts。
- 提权仅通过 `ShellExecuteW(runas)` 启动自身并带 `--elevated`，避免重复弹 UAC。
- 所有运行时子进程调用必须显式忽略标准输入，避免无控制台时句柄无效。
- 托盘退出必须先还原 hosts、停止 watchdog 和 443 服务，再退出托盘。
- 不做 TLS 中间人、不安装根证书、不做脚本注入。

## 打包约定

- 使用 `cargo build --release` 构建。
- Windows 产物为 `target/release/steamgithub.exe`。
- Release ZIP 只包含一个带版本号的 `SteamGitHub-Windows-x64-<version>.zip` 与对应 `.sha256`。
- README 和官网只链接到发布页/最新发布页，用户自行点击下载。
- 打包需携带 `build/tray.ico`，托盘图标从 exe 同级 `build/tray.ico` 加载。

## 关于加速边界

- hosts 模式解决 DNS 污染，并让不读取系统代理的程序（如 Git/VS Code）也走加速通道。
- 本地转发和 TLS 探测会增加握手开销，可用性通常更好但单次延迟不一定低于直连。
- 真正提速需要上游优质代理/VPN；当前实现不会把 GitHub 流量交给上游代理。

## 常用命令

```bash
cargo build --release
cargo fmt --all
cargo clippy --all-targets -- -D warnings
cargo run --release -- --status
cargo run --release -- --test
cargo run --release --bin compare -- --duration 900 --interval 2 --rounds 5
```
