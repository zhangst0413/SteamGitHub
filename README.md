# SteamGitHub

Rust 实现、纯托盘的 GitHub 主站加速工具。[前往最新发布页](https://github.com/zhangst0413/SteamGitHub/releases/latest) ｜ [官网](https://zhangst0413.github.io/SteamGitHub/)

## 它做什么

GitHub 主站访问失败常由 DNS 污染或不可达节点导致。SteamGitHub 把 `github.com` / `www.github.com` 临时写入 hosts 指向 `127.0.0.1`，本机 443 端口选择可用 GitHub IP 并原样转发 TLS。浏览器、Git、VS Code 等程序无需单独配置代理。

只加速 GitHub 主站，不处理 `api.github.com`、`raw.githubusercontent.com`、`codeload.github.com` 等资源域名。

## 适合谁

- Windows 10 / 11 x64
- 需要访问 GitHub 主站、Git 推送/拉取的用户
- 不想给每个软件单独配置代理的用户

启动时会弹出 UAC，需要管理员权限临时写入 hosts；不需要 WebView2、Node.js 或 Python 运行时。

## 使用

1. 从[最新发布页](https://github.com/zhangst0413/SteamGitHub/releases/latest)下载 Windows x64 ZIP 并解压；
2. 运行 `SteamGitHub.exe`，在 UAC 弹窗中确认；
3. 软件直接进入系统托盘并自动开启加速；
4. 通过托盘菜单「退出并关闭加速」退出，程序会还原 hosts。

程序不安装证书、不做 HTTPS 中间人、不安装驱动。

## 效果

Rust 版本 15 分钟连续测试中，直连 149/149、hosts 引流 147/147 成功，平均延迟 1022 ms / 1054 ms；进程工作集平均 13.1 MB、峰值 13.5 MB。两者可用率接近，hosts 主要解决 DNS 污染和连接失败问题，不改善国际链路质量。

数据与复现方式见 [`reports/HOSTS_COMPARISON.md`](reports/HOSTS_COMPARISON.md)。

## 参考项目

实现思路参考 [SteamTools](https://github.com/BeyondDimension/SteamTools) 的 GitHub hosts 加速：hosts 引流、多 DNS 解析、健康检查和逐 IP 回退。本项目为 Rust 独立实现，不做 TLS 中间人、不安装根证书、不注入脚本。

## 文档

- 用户文档：[官网](https://zhangst0413.github.io/SteamGitHub/)
- 开发与维护说明：[`Agents.md`](Agents.md)
- 效果对比：[`reports/HOSTS_COMPARISON.md`](reports/HOSTS_COMPARISON.md)
