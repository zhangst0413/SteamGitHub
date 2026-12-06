# 功能特性

## 本地代理，而不是全局破解

启动软件后，程序在 `127.0.0.1` 的随机端口启动 HTTP CONNECT 代理，并向当前用户写入系统代理设置：

```text
ProxyEnable = 1
ProxyServer = 127.0.0.1:<随机端口>
AutoConfigURL = ""
```

关闭或退出时恢复开启前备份的三个值。整个过程只写 `HKCU`，不需要管理员权限。

GitHub 主站 `github.com` / `www.github.com` 通过 CONNECT 隧道透传 TLS，证书链完全由浏览器与 GitHub 正常协商，程序不做中间人解密。其余域名直连，或沿用开启前已存在的 HTTP 上游代理。

## 动态选点

节点选择顺序：

1. 内存中已验证节点，60 秒内直接复用；
2. 多个 DoH 端点（`doh.pub`、`dns.alidns.com`、`doh.360.cn`，必要时再试 `dns.google`）与系统 DNS，结果缓存 30 秒；
3. 上次保存的磁盘缓存；
4. 内置 GitHub IPv4 兜底。

候选节点先做 TCP → TLS(SNI) 并发验证，健康列表缓存 10 秒。HTTP 4xx/5xx 不再被误判为节点失效；同一个 CONNECT 会依次尝试健康列表中的节点，前一个连接失败就换下一个。缓存过期后重新验证当前 DNS 结果，避免旧节点长期锁定。

## 故障切换

- 实际连接失败的节点隔离 10 秒，期间立即改选；
- CONNECT 空响应同样判定节点失败；
- Watchdog 在开启 2 秒后复查，首次 3 秒检查，之后每 20 秒检查；
- 轮换只针对故障域名，成功切换后 5 秒复查；无备用节点时 30 秒退避。

## 桌面体验

- 没有窗口界面，启动后直接进入系统托盘；
- 启动时自动开启 GitHub 主站加速；
- 托盘菜单显示当前状态并提供「退出并关闭加速」；
- 退出时停止代理并恢复系统代理配置；
- 无前端构建步骤，无 Node.js、无 WebView2 依赖。

## CLI

```bash
python main.py --status    # 查看当前用户代理状态
python main.py --test      # 测试 github.com 连通性
python main.py --serve     # 仅启动代理，Ctrl+C 停止并恢复
```

CLI 只加载标准库；托盘依赖仅在无参启动分支中延迟导入。

## 明确不做的事

- 不写 hosts，不需要 UAC；
- 不安装系统证书，不做 HTTPS 中间人；
- 不修改国际链路质量；
- 不处理 SOCKS 上游代理（仅支持 HTTP 上游）。
