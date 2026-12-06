# 常见问题

## 需要管理员权限吗？

需要。SteamGitHub 现在使用 hosts 模式，启动时会通过 UAC 提权，才能临时写入 `C:\Windows\System32\drivers\etc\hosts`。进程不装驱动、不安装根证书、不改系统全局代理。

## 会修改 hosts 文件吗？

会临时修改，但只处理 `github.com` 和 `www.github.com`，并把它们指向 `127.0.0.1`。程序使用固定标记区写入，同时保存你原本的映射；退出时会删除标记区并还原原内容。

## 会不会替换 HTTPS 证书？

不会。本机 443 端口只做 TCP/TLS 字节透传，证书仍由浏览器、Git 或 VS Code 与 GitHub 正常协商，程序不做中间人解密。

## 为什么有时加速效果不明显，甚至比直连慢？

hosts 解决 DNS 污染和代理感知问题，让不读取系统代理的程序也能走加速通道，但不改善国际链路质量。本机转发和节点探测会增加一次握手开销，因此单次延迟不一定低于直连；优势主要体现在连接成功率和自动恢复。

## 软件启动后在哪里？

软件没有窗口界面，启动后会直接进入系统托盘并自动开启加速。请通过托盘菜单「退出并关闭加速」退出，程序会先还原 hosts 再停止服务。

## 支持 SOCKS 上游代理吗？

不支持。GitHub 主站流量由程序通过多 DoH、可信 UDP DNS 和静态 IP 自行建立连接，不使用 SOCKS 或 HTTP 上游代理。

## 支持哪些 GitHub 域名？

只加速 GitHub 主站 `github.com` 和 `www.github.com`。`raw.githubusercontent.com`、`codeload.github.com`、`api.github.com` 等域名保持系统默认解析，不经过本机 443。

## 关闭或崩溃后会残留 hosts 设置吗？

正常关闭和退出都会还原。程序用 `# SteamGitHub Start` / `# SteamGitHub End` 标记区管理自己的条目，并在退出时删除；用户原有映射会被写回。若系统强制断电，开机后再次启动程序会清理残留标记区。

## 需要 WebView2 吗？

不需要。软件只有系统托盘入口，没有网页界面，也不依赖 pywebview。

## 如何查看当前状态？

打包版和源码都支持 CLI：

```bash
SteamGitHub.exe --status
python main.py --status
```

还可以用 `--test` 检查 GitHub 连通性，用 `--serve` 只启动 hosts 加速。
