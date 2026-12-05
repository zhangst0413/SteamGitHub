# Agents.md

## 项目概述

SteamGitHub 加速桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，无 Node.js、无前端构建步骤。当前实现为**本地代理模式**，不需要管理员权限。目标是极简、高效；后端代码按职责拆分在 `app/` 包中。

## 目录

- `main.py`：3 行入口启动器，不包含业务逻辑。
- `app/dns.py`：节点缓存（`%LOCALAPPDATA%/steamgithub/nodes.json`）、多 DoH A 解析、系统 DNS 与静态 GitHub IPv4 兜底、TCP/TLS 健康候选列表、逐 IP 回退、失败节点短期隔离、按域名串行选点、`test()`。
- `app/proxy.py`：本地 HTTP CONNECT 代理；只加速 `github.com` / `www.github.com`，其他域名直连或走原上游代理；对健康候选逐个尝试连接。
- `app/system_proxy.py`：Windows HKCU 用户级代理设置、原配置备份与恢复；无需管理员。
- `app/watchdog.py`：加速开启后 2 秒复查、启动 3 秒后首查，之后每 20 秒检查一次；不可达时只轮换故障域名，切换后 5 秒复查，无备用节点时 30 秒退避。
- `app/api.py`：`window.pywebview.api.get_status()` / `set_enabled()`。
- `app/gui.py`：pywebview 窗口、主屏居中、关闭隐藏、系统托盘；退出时停止代理并恢复系统代理。
- `app/cli.py`：CLI 分发；GUI 依赖延迟导入。
- `app/paths.py`：源码与 Nuitka 打包后的资源路径解析。
- `frontend/`：`index.html`、`app.css`、`app.js`，无框架。
- `scripts/build.py`：Nuitka 打包脚本。
- `scripts/test_report.py`：生成测试报告、指标图与原始数据。
- `reports/`：`TEST_REPORT.md`、`metrics.png`、`raw.json`。
- `book.toml`、`site/src/`：mdBook 官网源码；`.github/workflows/deploy.yml` 发布到 GitHub Pages。

## 核心功能

- 代理模式：点击开启后监听随机本地端口，写入当前用户系统代理；关闭或退出时恢复原配置。
- GitHub 主站：`github.com` / `www.github.com` 通过多 DoH/缓存/静态 IP 选择节点，用 CONNECT 隧道透传 TLS，证书不受影响；其余 GitHub 域名不特殊处理。
- 非目标域名：直连系统 DNS，或沿用开启前已存在的 HTTP 上游代理。
- 节点选择：内存有效节点（60 秒）→ DoH（`doh.pub`、`dns.alidns.com`、`doh.360.cn`，失败再试 `dns.google`）+ 系统 DNS（缓存 30 秒）→ 磁盘缓存 → 静态 GitHub IPv4；候选做 TCP + TLS(SNI) 并发验证，健康列表缓存 10 秒。同一个 CONNECT 按健康列表逐个尝试，前一个连接失败立即换下一个节点；全部失败才返回 502，绝不把未验证 IP 交给浏览器。磁盘缓存不直接锁定旧 IP；连接失败或 CONNECT 空响应的节点隔离 10 秒，仅健康探测失败不做长期隔离。Watchdog 只检查并轮换 `github.com`。
- 健康检查：选点只看 TCP/TLS 是否成功，HTTP 4xx/5xx 不再误判为节点失效；Watchdog 仍对 `github.com` 做严格 HTTP 2xx/3xx 检查。已弃用 AAAA，避免浏览器 IPv6 路径异常。
- CLI：`--status`、`--test`、`--serve`。`--serve` 阻塞运行代理，Ctrl+C 停止并恢复配置。
- 前端：等待 `pywebviewready` 后再调用 API，只显示开关状态，不显示 hosts 路径。

## 开发约定

- 使用 **uv** 管理项目：依赖、虚拟环境和锁定文件统一由 uv 维护，不要手动 pip 安装。
- 使用 **ruff** 格式化和检查项目，修改后必须执行并保持无输出错误：
  - `uv run ruff format .`
  - `uv run ruff check .`
- 使用 **ty** 确保类型安全，修改后必须执行并保持无诊断：
  - `uv run ty check`
- 基础验证命令：
  - `uv lock --check`
  - `uv run python -m compileall -q app main.py scripts`
  - `uv run python main.py --status`
  - `uv run python main.py --test`
- 保持 CLI/代理模式只加载标准库；GUI 依赖只在 `app/cli.py` 的 GUI 分支中导入。
- 不要重新引入 Go/Wails 文件或依赖；前端也不要恢复 `wailsjs` 绑定。
- 不要重新引入管理员提权逻辑、hosts 写入逻辑或 `--apply` / `--restore` CLI。
- Windows 代理配置只写 HKCU；必须备份并恢复 `ProxyEnable`、`ProxyServer`、`AutoConfigURL`。
- 所有运行时 `subprocess.run`（若新增）必须显式传 `stdin=subprocess.DEVNULL`，避免无控制台时 `[WinError 6] 句柄无效`。
- 托盘退出需先设置 `quitting = True` 再 `window.destroy()`，否则 `closing` 事件会再次把窗口隐藏。
- PowerShell/注册表相关改动不能要求 UAC；本项目的核心卖点就是免管理员。

## 打包约定

- 使用 **Nuitka** 打包为独立可执行文件夹：
  - `uv run python scripts/build.py`
  - Windows 输出：`dist/SteamGitHub.dist/SteamGitHub.exe`
- 打包脚本携带 `frontend/` 和 `build/` 数据文件；pywebview 插件默认启用，不要再显式 `--enable-plugin=pywebview` 或 `--include-package=webview`。
- Release 除带版本号的 ZIP 外，还要生成固定文件名 `SteamGitHub-Windows-x64.zip` 与 `.sha256`，供官网 latest 直链使用。
- Windows 使用 `--windows-console-mode=attach`（GUI 不弹控制台，CLI 从终端启动时仍可输出）与托盘图标。
- 打包后 `app/paths.py` 通过 `sys.argv[0]` 定位资源目录。

## 关于加速边界

- 代理模式主要解决 DNS 污染和 hosts 权限问题，不改善国际链路质量。
- 真正提速需要上游优质代理/VPN；当前实现会把用户原有 HTTP 上游代理用于非 GitHub 流量，GitHub 流量仍走 DoH 节点直连。
- 若用户原有代理是 SOCKS，当前实现会忽略它；需要支持时应新增 SOCKS 上游转发。

## 常用命令

```bash
uv sync
uv run python main.py

uv run ruff format .
uv run ruff check .
uv run ty check
uv lock --check
uv run python main.py --status
uv run python main.py --test

uv run python scripts/build.py
uv run python scripts/test_report.py
```
