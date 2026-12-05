# 工作原理

```text
浏览器 / Git
      │ HTTPS CONNECT github.com:443
      ▼
本地代理 127.0.0.1:<随机端口>
      │
      ├─ GitHub 主站：多 DoH 节点 + TCP/TLS 健康检查 → 逐个尝试健康 IP
      │
      └─ 其他域名：系统 DNS 直连，或原 HTTP 上游代理
      │
      ▼
TLS 原样透传，证书由浏览器与 GitHub 正常协商
```

## CONNECT 隧道

程序只转发加密字节流：

1. 客户端发起 `CONNECT github.com:443`；
2. 代理按域名选择健康 IP 并建立 TCP 连接；
3. 返回 `HTTP/1.1 200 Connection Established`；
4. 双向转发 TLS 字节，不解密、不替换证书。

因此浏览器看到的仍是 `github.com` 的正常证书，Cookie、HTTP/2、Git 协议行为都保持不变。

## 节点选择为什么优先当前 DNS

旧版缓存节点可能过时。即使一个旧 IP 仍返回 200，它的实际链路也可能比当前 DNS/DoH 返回的节点慢。现在的策略是：

- 单个已验证节点在 60 秒内复用，解析结果缓存 30 秒，健康候选列表缓存 10 秒；
- 过期后并发验证多个 DoH 与系统 DNS 返回的 IP；
- 当前 DNS 不可用时再验证磁盘缓存和静态 IP；
- 一个 CONNECT 连接失败时，直接换健康列表里的下一个 IP。

这样既能绕过 DNS 污染，又不会长期锁定慢节点。

## 健康检查

选点候选必须满足：

- TCP 443 可连接；
- TLS(SNI) 握手成功。

HTTP 4xx/5xx 不再被误判为节点失效，因为 `api.github.com`、`raw.githubusercontent.com` 等路径返回 403/404 也属于正常响应。Watchdog 检查 `github.com` 时才要求根路径返回 HTTP 2xx/3xx。没有通过 TCP/TLS 检查的 IP 不会交给浏览器，避免 `ERR_EMPTY_RESPONSE`。

## 系统代理恢复

开启前读取并备份：

- `ProxyEnable`
- `ProxyServer`
- `AutoConfigURL`

关闭加速或程序退出时按原值恢复。即使开启前已有代理，也会被还原，不会残留配置。

## 边界

代理主要解决 DNS 污染与管理员权限问题。它不会让国际链路变快，也不会改变运营商路由；真正的链路提速仍需优质上游代理/VPN。
