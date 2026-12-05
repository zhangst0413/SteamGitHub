# Agents.md

## 项目概述

GitHub Hosts 加速桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，无 Node.js、无前端构建步骤。目标是极简、高效、单文件后端。

## 目录

- `main.py`：全部后端逻辑（DoH 解析、hosts 标记段管理、权限提权、CLI）与 pywebview GUI 入口。
- `frontend/`：`index.html`、`app.css`、`app.js`，通过 `window.pywebview.api` 调用后端。
- `build/appicon.png`、`build/tray.ico`：应用与托盘图标。
- `pyproject.toml`、`uv.lock`：uv 管理的项目依赖与锁定文件。
- `Agents.md`：本文件，记录项目功能与 AI/开发者注意事项。

## 核心功能

- DoH 解析：`https://doh.pub/dns-query`，候选顺序为 DoH AAAA → DoH A → 系统 DNS；11 个 GitHub 域名，4 并发。每个候选 IP 必须通过 TCP 443 + TLS(SNI) 证书校验后才写入 hosts。
- hosts 管理：使用 `# Steam++ Github Start` / `# Steam++ Github End` 标记段，只替换该段，保留其他内容。
- 权限：写 hosts 失败且判定为权限错误时，启动提权子进程执行 `--apply` / `--restore`；GUI 进程本身不提权。Windows 优先用 `pythonw.exe` 并配合 `-WindowStyle Hidden`，避免提权时闪出控制台黑框。
- CLI：`--status`、`--test`、`--apply`、`--restore`。
- GUI：400×360、固定大小、主屏居中；点击关闭按钮隐藏到托盘，托盘「退出」才真正退出。
- 前端：`get_status()` / `set_enabled(enabled)`，返回 `{ enabled, hosts_path }`；等待 `pywebviewready` 后再调用 API。

## 开发约定

- 使用 **uv** 管理项目：依赖、虚拟环境和锁定文件统一由 uv 维护，不要手动 pip 安装。
- 使用 **ruff** 格式化和检查项目，修改后必须执行并保持无输出错误：
  - `uv run ruff format .`
  - `uv run ruff check .`
- 使用 **ty** 确保类型安全，修改后必须执行并保持无诊断：
  - `uv run ty check`
- 基础验证命令：
  - `uv lock --check`
  - `uv run python -m py_compile main.py`
  - `uv run python main.py --status`
- 尽量保持后端为纯标准库实现；pywebview、pystray、Pillow 等 GUI 依赖只在 `gui()` 内延迟导入，保证 CLI 与提权子进程只加载标准库。
- 不要重新引入 Go/Wails 文件或依赖；前端也不要恢复 `wailsjs` 绑定。
- 保持代码简洁，不新增前端框架或构建步骤。
- hosts 文件按字节处理（latin-1 往返），避免改写非 UTF-8 注释。
- 不要直接信任 DoH 返回的 IP：doh.pub 偶发返回不可达或非 GitHub 的地址，写入前必须验证；IPv6 地址也必须实际连通才采用。
- 窗口居中坐标相对主屏计算，兼容不同 pywebview 平台的 x/y 语义。
- 托盘退出需先设置 `quitting = True` 再 `window.destroy()`，否则 `closing` 事件会再次把窗口隐藏。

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
```
