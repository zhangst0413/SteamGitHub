# Agents.md

## 项目概述

SteamGitHub 加速桌面端：Python 后端 + 系统托盘，无窗口界面、无前端、无 Node.js。当前实现为**hosts 加速模式**：通过管理员权限临时写入 hosts，把 GitHub 主站引流到本机 443 端口；参考 SteamTools 的 hosts 方案，但不做 TLS 中间人和根证书安装。目标是极简、高效；代码按职责拆分在 `app/` 包中。

## 目录

- `main.py`：3 行入口启动器，不包含业务逻辑。
- `app/dns.py`：节点缓存（`%LOCALAPPDATA%/steamgithub/nodes.json`）、多 DoH + 可信 UDP DNS 解析、静态 GitHub IPv4 兜底、健康候选列表、逐 IP 回退、失败节点短期隔离、`test()`。
- `app/hosts.py`：标记式 hosts 写入与还原，只管理 `github.com` / `www.github.com`，保留用户原有映射。
- `app/forwarder.py`：监听 `127.0.0.1:443`，按健康候选逐个连接 GitHub IP 并原样转发 TLS 字节。
- `app/service.py`：统一的加速启动/停止流程，供托盘和 `--serve` 复用。
- `app/watchdog.py`：启动 3 秒后首查，之后每 20 秒检查一次；不可达时轮换节点，切换后 5 秒复查，无备用节点时 30 秒退避。
- `app/tray.py`：纯托盘入口；启动即提权、绑定 443、写 hosts 并启动 watchdog；退出时先还原 hosts 再停止服务。
- `app/cli.py`：CLI 分发；托盘依赖延迟导入。
- `app/paths.py`：源码与 Nuitka 打包后的资源路径解析。
- `scripts/build.py`：Nuitka 打包脚本。
- `scripts/compare_hosts.py`：对比直连与 hosts 引流效果。
- `reports/`：`HOSTS_COMPARISON.md`、`hosts_comparison_raw.json`。
- `book.toml`、`site/src/`：mdBook 官网源码；`.github/workflows/deploy.yml` 发布到 GitHub Pages。

## 核心功能

- hosts 模式：非管理员启动会 UAC 提权；管理员进程监听 `127.0.0.1:443`，再用标记区把 `github.com` / `www.github.com` 指向 `127.0.0.1`。退出时还原 hosts，不影响其他域名。
- GitHub 主站：本机 443 收到连接后，用多 DoH + 可信 UDP DNS/缓存/静态 IP 选择节点，原样转发 TLS 字节，证书由浏览器与 GitHub 正常协商，程序不做中间人解密。
- DNS 安全：hosts 模式下禁用系统 DNS 和所有本地/回环地址，避免把加速域名再次解析回本机形成环路。
- 节点选择：DoH（`doh.pub`、`dns.alidns.com`、`doh.360.cn`，失败再试 `dns.google`）+ 可信 UDP DNS（`223.5.5.5`、`119.29.29.29`、`114.114.114.114`），缓存 30 秒 → 磁盘缓存 → 静态 GitHub IPv4；候选做 TCP + TLS/HTTP 响应探测，按响应延迟排序，健康列表缓存 30 秒。连接失败或转发空响应时立即隔离节点并换下一个；Watchdog 只检查并轮换 `github.com`。
- 健康检查：选点接受任意 HTTP 状态码作为可达证明，4xx/5xx 不再误判；Watchdog 仍对 `github.com` 做严格 HTTP 2xx/3xx 检查。已弃用 AAAA。
- CLI：`--status`、`--test`、`--serve`。`--serve` 阻塞运行 hosts 加速，Ctrl+C 停止并还原 hosts。
- 托盘：启动软件即开启加速，托盘菜单提供状态和退出，不显示窗口。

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
- 保持 CLI/代理模式只加载标准库；托盘依赖只在 `app/cli.py` 的无参分支中导入。
- 不要重新引入 Go/Wails 文件或依赖；前端也不要恢复 `wailsjs` 绑定。
- hosts 写入只允许带标记区，必须保存用户原有映射并在退出时还原；不得把静态 GitHub IP 直接写进 hosts。
- 提权仅通过 `ShellExecuteW(runas)` 启动自身并带 `--elevated`，避免重复弹 UAC。
- 所有运行时 `subprocess.run`（若新增）必须显式传 `stdin=subprocess.DEVNULL`，避免无控制台时 `[WinError 6] 句柄无效`。
- 托盘退出必须先还原 hosts、停止 watchdog 和 443 服务，再调用 `icon.stop()`。
- 不做 TLS 中间人、不安装根证书；hosts 只负责引流，TLS 字节原样透传。

## 打包约定

- 使用 **Nuitka** 打包为独立可执行文件夹：
  - `uv run python scripts/build.py`
  - Windows 输出：`dist/SteamGitHub.dist/SteamGitHub.exe`
- 打包脚本只携带 `build/` 图标数据文件，不再包含 `frontend/` 或 pywebview。
- Release 只生成带版本号的 `SteamGitHub-Windows-x64-<version>.zip` 与 `.sha256`；README 和官网只链接到发布页/最新发布页，用户自行点击下载，不在同一 Release 中生成重复 ZIP。
- Windows 使用 `--windows-console-mode=attach`（托盘模式不弹控制台，CLI 从终端启动时仍可输出）与托盘图标。
- 打包后 `app/paths.py` 通过 `sys.argv[0]` 定位资源目录。

## 关于加速边界

- hosts 模式主要解决 DNS 污染，并让不读取系统代理的程序（如 Git/VS Code）也走加速通道。
- 本地转发和 TLS 探测会增加一次握手开销，可用性通常更好但单次延迟不一定低于直连。
- 真正提速需要上游优质代理/VPN；当前实现不会把 GitHub 流量交给上游代理。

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
uv run python scripts/compare_hosts.py
```
