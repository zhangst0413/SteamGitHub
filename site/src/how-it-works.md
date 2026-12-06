# 工作原理

```text
浏览器 / Git / VS Code
      │ https://github.com:443
      ▼
系统 hosts：github.com → 127.0.0.1
      ▼
本机 443 转发器
      │
      ├─ 多 DoH + 可信 UDP DNS 解析 GitHub 主站 IP
      ├─ TCP/TLS 探测并按延迟排序
      └─ 逐个尝试健康 IP，原样转发 TLS
      ▼
GitHub 真实服务器
```

## TLS 透传

程序只做四层转发：

1. 客户端按 hosts 解析到 `127.0.0.1:443`；
2. 转发器从健康候选里选一个 GitHub IP，并建立 TCP 连接；
3. 双向转发加密字节，不解密、不改写；
4. 证书由客户端直接与 GitHub 协商，行为与普通 HTTPS 一致。

## 节点选择为什么不用系统 DNS

hosts 已经把 `github.com` 指向本机。若再调用系统 DNS，会再次得到 `127.0.0.1` 并形成环路。因此程序只使用 DoH 和可信 UDP DNS，并过滤所有本地、回环和未指定地址。

- DoH 解析结果缓存 30 秒，健康候选列表缓存 30 秒；
- 连接失败或空响应时立即隔离节点并刷新健康列表；
- Watchdog 只检查并轮换 `github.com`。

## hosts 还原

程序用固定标记区管理自己的条目：

```text
# SteamGitHub Start
127.0.0.1 github.com
127.0.0.1 www.github.com
# SteamGitHub End
```

如果原本存在 GitHub 主站映射，会在退出时按原行写回。不要手动修改标记区内部内容，否则可能影响还原。

## 边界

hosts 模式解决 DNS 污染，并让不读取系统代理的程序也走加速通道。它不会让国际链路变快，也不会改变运营商路由；真正的链路提速仍需优质上游代理/VPN。
