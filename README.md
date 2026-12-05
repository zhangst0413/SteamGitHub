# GitHub Hosts Desktop

极简桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，深色界面，文字与按钮居中显示，只有「开启 / 关闭加速」一个操作。窗口固定大小、不可最大化；点击关闭按钮只会隐藏到系统托盘，需通过托盘菜单「退出」真正关闭软件。前端不依赖 Node.js 或任何前端框架，也不需要构建步骤。

## 目录

- `main.py`：仅入口启动器，全部实现位于 `app/` 包。
- `app/dns.py`：节点缓存、DoH A 解析、系统 DNS 与静态 GitHub IP 兜底、TLS 优选与 HTTP 健康检查。
- `app/hosts.py`：hosts 标记段写入/恢复、状态读取、节点切换与 DNS 缓存刷新。
- `app/elevate.py`：权限判断与 UAC / pkexec / osascript 提权。
- `app/api.py`：暴露给 pywebview 前端的 API。
- `app/gui.py`：pywebview 窗口与系统托盘。
- `app/watchdog.py`：加速开启后 2 秒复查、启动后 5 秒首次检查、之后每 60 秒检查；异常时自动切换节点。
- `app/cli.py`：CLI 分发。
- `app/paths.py`：源码与打包后的路径/入口解析。
- `frontend/`：原生前端，通过 `window.pywebview.api` 调用后端。
- `scripts/build.py`：Nuitka 打包脚本。
- `pyproject.toml`、`uv.lock`：uv 项目依赖与锁定文件。

## 开发

需要 Python 3.13+、uv；打包还需要本机 C 编译器（Windows 为 MSVC）。

```bash
uv sync
uv run python main.py
```

也可运行模块入口：

```bash
uv run python -m app --status
```

## 构建

使用 Nuitka 生成独立可执行文件夹（Windows 为 `dist/GitHub Hosts.dist/GitHub Hosts.exe`）：

```bash
uv run python scripts/build.py
```

Windows 构建会禁用控制台窗口并使用 `build/tray.ico` 作为应用图标；前端页面与图标会自动复制到输出目录。

Windows/macOS/Linux 写入 hosts 需要管理员/root。GUI 启动时会立即请求一次管理员/root 权限（Linux 需要 `pkexec`），随后窗口直接显示在前台，之后开启/关闭加速不再重复弹窗；CLI 直接执行 `--apply` / `--restore` 需要在已提权的终端中运行。

加速启用后，后台会立即复查并定期检查 github.com 是否可访问，不可达时自动切换到备用节点并刷新 hosts。已验证过的节点会缓存到 `%LOCALAPPDATA%/github-hosts/nodes.json`，下次开启可更快命中。

## CLI

未带参数启动 GUI；带参数时进入 CLI 模式（提权子进程也走这里）：

```bash
uv run python main.py --status    # 查看状态
uv run python main.py --test      # 测试 github.com 连通性
uv run python main.py --apply     # 写入加速 hosts
uv run python main.py --restore   # 恢复 hosts
```
