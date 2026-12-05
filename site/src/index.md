# SteamGitHub

**免管理员的 GitHub 加速桌面端。**

[![Release](https://img.shields.io/github/v/release/zhangst0413/SteamGitHub?style=flat-square)](https://github.com/zhangst0413/SteamGitHub/releases/latest)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D4?style=flat-square)](./download.md)
[![Downloads](https://img.shields.io/github/downloads/zhangst0413/SteamGitHub/total?style=flat-square)](https://github.com/zhangst0413/SteamGitHub/releases/latest)

SteamGitHub 通过**本地 HTTP CONNECT 代理**处理 GitHub 流量：DoH 获取地址、健康检查优选节点、失败自动隔离与轮换，并在退出时恢复原系统代理配置。它不写 hosts、不需要管理员权限、不修改浏览器证书。

## 快速开始

1. [下载 Windows x64 最新版](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)
2. 解压后运行 `SteamGitHub.exe`
3. 点击「开启加速」；退出请使用系统托盘菜单「退出」

> 需要 Windows 10/11 自带的 WebView2。只需当前用户权限，不会弹出 UAC。

## 为什么选择它

- **免管理员**：不写 hosts、不装驱动、不改证书，只操作当前用户的代理配置。
- **自动选点**：内存缓存 → 当前 DoH/系统 DNS → 磁盘缓存 → 静态 IP，健康检查通过才使用。
- **故障自愈**：连接失败的节点短期隔离，Watchdog 周期复查并轮换。
- **可恢复**：开启前备份 `ProxyEnable`、`ProxyServer`、`AutoConfigURL`，关闭或退出时恢复。
- **极简界面**：只有一个开关；关闭窗口隐藏到托盘，托盘菜单退出。

[查看功能特性](./features.md) · [查看性能数据](./performance.md) · [下载最新版](./download.md)

## 适用边界

SteamGitHub 主要解决 **DNS 污染和 hosts 权限问题**，不改善国际链路质量。当系统 DNS 已经正常且返回优质 CDN 节点时，真实直连通常会更快；此时代理的优势体现在动态选点和自动恢复，而不是带宽。

详情见[性能数据](./performance.md)和[常见问题](./faq.md)。
