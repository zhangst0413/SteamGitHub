# SteamGitHub

**hosts 引流的 GitHub 加速桌面端。**

[![Release](https://img.shields.io/github/v/release/zhangst0413/SteamGitHub?style=flat-square)](https://github.com/zhangst0413/SteamGitHub/releases/latest)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D4?style=flat-square)](./download.md)
[![Downloads](https://img.shields.io/github/downloads/zhangst0413/SteamGitHub/total?style=flat-square)](https://github.com/zhangst0413/SteamGitHub/releases/latest)

SteamGitHub 通过**临时 hosts 引流**处理 GitHub 主站流量：DoH 获取地址、健康检查优选节点、失败自动隔离与轮换，并在退出时还原 hosts。它不做 HTTPS 中间人、不安装根证书，启动时需要 UAC 提权以写入 hosts。

## 快速开始

1. [下载 Windows x64 最新版](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)
2. 解压后运行 `SteamGitHub.exe`
3. UAC 确认后软件进入系统托盘并自动开启加速；退出请使用托盘菜单「退出并关闭加速」

> 不需要 WebView2；写 hosts 需要管理员权限，启动时会弹出 UAC。

## 为什么选择它

- **主站引流**：只改 `github.com` / `www.github.com` 的 hosts 映射，带标记区写入、退出还原。
- **自动选点**：多 DoH + 可信 UDP DNS → 磁盘缓存 → 静态 IP，健康检查通过才使用。
- **故障自愈**：连接失败的节点短期隔离，Watchdog 周期复查并轮换。
- **可恢复**：保存用户原有 hosts 映射，关闭或退出时写回。
- **纯托盘模式**：没有窗口界面；启动即加速，退出即恢复。

[查看功能特性](./features.md) · [查看性能数据](./performance.md) · [下载最新版](./download.md)

## 适用边界

SteamGitHub 主要解决 **DNS 污染和 hosts 权限问题**，不改善国际链路质量。当系统 DNS 已经正常且返回优质 CDN 节点时，真实直连通常会更快；此时代理的优势体现在动态选点和自动恢复，而不是带宽。

详情见[性能数据](./performance.md)和[常见问题](./faq.md)。
