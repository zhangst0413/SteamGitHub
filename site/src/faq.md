# 常见问题

## 需要管理员权限吗？

不需要。程序只写当前用户的 `HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`，不写 hosts、不装驱动、不改系统证书，不会弹出 UAC。

## 会修改 hosts 文件吗？

不会。SteamGitHub 使用本地 HTTP CONNECT 代理处理 GitHub 流量，并在退出时恢复原系统代理配置。

## 会不会替换 HTTPS 证书？

不会。代理只透传 TLS 字节流，证书仍由浏览器直接与 GitHub 协商。

## 为什么有时加速效果不明显，甚至比直连慢？

代理主要解决 DNS 污染与解析错误，不改善国际链路质量。如果系统 DNS 已经正常并返回优质 CDN 节点，真实直连通常更快。此时 SteamGitHub 的价值在于动态选点、故障隔离和自动恢复，而不是带宽提升。

## 为什么关闭窗口后程序还在？

点击窗口关闭按钮只会隐藏到系统托盘，避免误退出导致代理未恢复。请通过托盘菜单「退出」真正关闭，程序会先停止代理再恢复原配置。

## 支持 SOCKS 上游代理吗？

当前只支持 HTTP 上游代理。开启加速前已有的 HTTP 代理会用于非 GitHub 流量；GitHub 流量仍走 DoH 选中的节点直连。SOCKS 上游会被忽略。

## 支持哪些 GitHub 域名？

只加速 GitHub 主站 `github.com` 和 `www.github.com`。`raw.githubusercontent.com`、`codeload.github.com`、`api.github.com` 等域名保持直连，或沿用开启加速前已有的 HTTP 上游代理。这样可以把选点和健康检查集中在主站，避免为很少访问的域名增加探测开销。

## 关闭或崩溃后会残留代理设置吗？

正常关闭和退出都会恢复。程序还会备份 `ProxyEnable`、`ProxyServer`、`AutoConfigURL`，在停止代理时按原值写回。

## 需要 WebView2 吗？

需要。界面基于 pywebview，Windows 11 通常已内置 WebView2；Windows 10 可能需要安装 Evergreen Runtime。

## 如何查看当前状态？

打包版和源码都支持 CLI：

```bash
SteamGitHub.exe --status
python main.py --status
```

还可以用 `--test` 检查 GitHub 连通性，用 `--serve` 只启动代理。
