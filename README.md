# GitHub Hosts Desktop

极简桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，深色界面，文字与按钮居中显示，只有「开启 / 关闭加速」一个操作。窗口固定大小、不可最大化；点击关闭按钮只会隐藏到系统托盘，需通过托盘菜单「退出」真正关闭软件。前端不依赖 Node.js 或任何前端框架，也不需要构建步骤。

## 目录

- `main.py`：全部后端逻辑（DNSPod DoH 解析、hosts 标记段写入/恢复、权限提权、CLI）与 pywebview 桌面入口。
- `frontend/`：原生前端（`index.html`、`app.css`、`app.js`），通过 `window.pywebview.api` 调用后端。
- `build/appicon.png`、`build/tray.ico`：应用图标与托盘图标。
- `pyproject.toml`、`uv.lock`：uv 项目依赖与锁定文件。

## 开发

需要 Python 3.13+ 和 uv。

```bash
uv sync
uv run main.py
```

## 构建

按需使用 PyInstaller 等工具打包；源码运行无需构建：

```bash
uv run main.py
```

Windows/macOS/Linux 写入 hosts 需要管理员/root：普通调用遇到权限错误时会自动以 UAC / 系统授权重启本程序完成写入（Linux 需要 `pkexec`）。

## CLI

未带参数启动 GUI；带参数时进入 CLI 模式（提权子进程也走这里）：

```bash
uv run main.py --status    # 查看状态
uv run main.py --test      # 测试 github.com 连通性
uv run main.py --apply     # 写入加速 hosts
uv run main.py --restore   # 恢复 hosts
```
