# Agents.md

## 项目概述

GitHub Hosts 加速桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，无 Node.js、无前端构建步骤。目标是极简、高效；后端代码按职责拆分在 `app/` 包中。

## 目录

- `main.py`：3 行入口启动器，不包含业务逻辑。
- `app/dns.py`：节点缓存（`%LOCALAPPDATA%/github-hosts/nodes.json`）、DoH A 解析、系统 DNS 与静态 GitHub/Fastly IPv4 兜底、TLS 优选与 HTTP 健康检查、`test()`。
- `app/hosts.py`：hosts 标记段管理、`status()`/`entries()`、`apply()`/`restore()`/`rotate()`/`healthy()`、DNS 缓存刷新。
- `app/elevate.py`：权限判断与 Windows/macOS/Linux 提权。
- `app/api.py`：`window.pywebview.api.get_status()` / `set_enabled()`。
- `app/gui.py`：pywebview 窗口、主屏居中、关闭隐藏、系统托盘；启动 Watchdog。
- `app/watchdog.py`：加速开启后 2 秒复查、启动 5 秒后首次检查，之后每 60 秒检查一次；不可达时调用 `hosts.rotate()`。
- `app/cli.py`：CLI 分发；GUI 依赖在此延迟导入。
- `app/paths.py`：源码与 Nuitka 打包后的路径和入口解析。
- `frontend/`：`index.html`、`app.css`、`app.js`，无框架。
- `scripts/build.py`：Nuitka 打包脚本。
- `pyproject.toml`、`uv.lock`：uv 管理的依赖与锁定文件。

## 核心功能

- 节点选择：缓存 → DoH A（`https://doh.pub/dns-query`）→ 系统 DNS → 静态 GitHub/Fastly IPv4。缓存和前几位候选做 0.8 秒 TLS 优选；全部超时时采用 DoH 首选，保证开关不被健康检查卡住。Health check（HTTP 响应行）交给 Watchdog 在开启后 2 秒及后续周期执行，失败即换节点。已弃用 AAAA，避免浏览器 IPv6 路径异常。
- hosts 管理：使用 `# Steam++ Github Start` / `# Steam++ Github End` 标记段，只替换该段，保留其他内容。
- 权限：GUI 启动时通过 `ensure_admin()` 立即请求一次管理员/root 权限；提权后运行 GUI，开关不再弹 UAC。内部标记 `--elevated-gui` 防止重复提权；CLI 的 `--apply` / `--restore` 不自动提权。源码模式 Windows 用 `pythonw.exe`，打包模式直接重启自身 exe，均配合 `-WindowStyle Hidden` 避免黑框。
- CLI：`--status`、`--test`、`--apply`、`--restore`。`apply()` 必须包含 github.com 条目，否则不写 hosts。
- 节点缓存只放在用户目录，不放程序目录，避免打包目录只读；并发读写用锁保护。
- GUI：400×360、固定大小、主屏居中；点击关闭按钮隐藏到托盘，托盘「退出」才真正退出。
- 前端：等待 `pywebviewready` 后再调用 API，返回 `{ enabled, hosts_path }`。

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
- 保持 CLI/提权子进程只加载标准库；GUI 依赖只在 `app/cli.py` 的 GUI 分支中导入。
- 不要重新引入 Go/Wails 文件或依赖；前端也不要恢复 `wailsjs` 绑定。
- 保持代码简洁，不新增前端框架或构建步骤。
- hosts 文件按字节处理（latin-1 往返），避免改写非 UTF-8 注释。
- 不要直接信任 DoH 返回的 IP：doh.pub 偶发返回不可达或非 GitHub 的地址，写入前必须验证；IPv6 地址也必须实际连通才采用。
- 窗口居中坐标相对主屏计算，兼容不同 pywebview 平台的 x/y 语义。
- 托盘退出需先设置 `quitting = True` 再 `window.destroy()`，否则 `closing` 事件会再次把窗口隐藏。
- 所有运行时 `subprocess.run` 必须显式传 `stdin=subprocess.DEVNULL`；打包 GUI 无控制台时继承 stdin 会得到无效句柄并报 `[WinError 6] 句柄无效`。
- 不要在 API 的开关路径再加提权逻辑；GUI 已在启动时提权，重复提权会让每次开关都弹 UAC。
- PowerShell 提权只有在执行隐藏 CLI 任务时才加 `-WindowStyle Hidden`；`--elevated-gui` 必须正常显示窗口，否则软件启动后只留在托盘。

## 打包约定

- 使用 **Nuitka** 打包为独立可执行文件夹：
  - `uv run python scripts/build.py`
  - Windows 输出：`dist/GitHub Hosts.dist/GitHub Hosts.exe`
- 打包脚本必须携带：
  - `--standalone`；pywebview 插件默认启用，不要再显式 `--enable-plugin` 或 `--include-package=webview`，否则会与插件排除规则冲突
  - `--include-package=app/pystray/PIL`
  - `frontend/` 和 `build/` 下的图标/页面数据文件
  - Windows 下 `--windows-console-mode=attach`（GUI 不弹控制台，CLI 从终端启动时仍可输出）与托盘图标
- 打包后 `app/paths.py` 通过 `sys.argv[0]` 定位资源目录；提权时直接重启 `sys.argv[0]`，不能再用 `sys.executable`（Nuitka 下它指向内置 python.exe）。

## 关于免管理员加速

- 继续写系统 hosts 无法真正免管理员；最多首次提权修改 hosts 文件 ACL。
- 若要做免管理员加速，应改用本地代理方案：本地 HTTP CONNECT / SOCKS5 代理 + DoH 解析 + 用户级代理配置，而不是写 hosts。
- 本地代理直连 DoH 解析出的 IP 只能绕过 DNS 污染，不能提升国际链路带宽；真正提速需要上游优质代理线路。

## 常用命令

```bash
uv sync
uv run python main.py

uv run ruff format .
uv run ruff check .
uv run ty check
uv lock --check
uv run python main.py --status

uv run python scripts/build.py
```
