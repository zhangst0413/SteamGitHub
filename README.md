# SteamGitHub

免安装、纯托盘的 GitHub 主站加速工具。[下载 Windows x64 最新版](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip) ｜ [SHA256](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip.sha256) ｜ [官网](https://zhangst0413.github.io/SteamGitHub/)

## 它解决什么问题

GitHub 主站访问失败，很多时候是 DNS 污染或解析到了不可达节点。SteamGitHub 会把 `github.com` / `www.github.com` 临时指向本机，由本机选择可用 GitHub IP 并转发连接，让浏览器、Git、VS Code 等程序都能走同一条加速通道。

只加速 GitHub 主站，不处理 `api.github.com`、`raw.githubusercontent.com`、`codeload.github.com` 等资源域名。

## 适合谁

- Windows 10 / 11 x64
- 需要访问 GitHub 主站、Git 推送/拉取的用户
- 不想给每个软件单独配置代理的用户

启动时会弹出 UAC，需要管理员权限来临时写入 hosts；不需要 WebView2、Node.js 或 Python 运行时。

## 使用方法

1. 下载并解压 `SteamGitHub-Windows-x64.zip`；
2. 运行 `SteamGitHub.exe`，在 UAC 弹窗中确认；
3. 软件不显示窗口，直接进入系统托盘并自动开启加速；
4. 通过托盘菜单「退出并关闭加速」退出，程序会自动还原 hosts。

程序只修改 `github.com` / `www.github.com` 的 hosts 映射，退出时写回原有内容；不安装证书、不做 HTTPS 中间人、不安装驱动。

## 效果

最近一次连续 15 分钟交替测试：

| 模式 | 成功率 | 平均延迟 | 最长连续失败 |
|---|---:|---:|---:|
| 直连 | 42.9% | 3300 ms | 35 次 |
| SteamGitHub | 61.6% | 3389 ms | 21 次 |

测试进程内存：启动前工作集 27 MB，平均 31 MB，峰值 32 MB。

在这轮网络较差的环境下，SteamGitHub 的可用率更高、连续失败更短，延迟与直连接近。hosts 引流主要解决连接失败问题，不会改善国际链路质量，因此不等于“带宽提速”。

详细数据、失败类型和内存采样见 [`reports/HOSTS_COMPARISON.md`](reports/HOSTS_COMPARISON.md)。

## 参考项目

本项目参考了 [SteamTools](https://github.com/BeyondDimension/SteamTools) 的 GitHub hosts 加速思路，包括 hosts 引流、多 DNS 解析、健康检查和逐 IP 回退。

本项目为独立实现，差异是：只加速 GitHub 主站、不做 TLS 中间人、不安装根证书、不注入脚本。

## 文档

- 用户文档：[官网](https://zhangst0413.github.io/SteamGitHub/)
- 开发与维护说明：[`Agents.md`](Agents.md)
- 效果对比：[`reports/HOSTS_COMPARISON.md`](reports/HOSTS_COMPARISON.md)
