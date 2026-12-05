# SteamGitHub

官网：<https://zhangst0413.github.io/SteamGitHub/> ｜ [下载 Windows x64 最新版](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)

极简桌面端：Python 后端 + pywebview + 原生 HTML/CSS/JavaScript 前端，通过本地代理实现 GitHub 加速，**不需要管理员权限**。深色界面，文字与按钮居中显示，只有「开启 / 关闭加速」一个操作。窗口固定大小、不可最大化；点击关闭按钮只会隐藏到系统托盘，需通过托盘菜单「退出」真正关闭软件。前端不依赖 Node.js 或任何前端框架，也不需要构建步骤。

## 目录

- `main.py`：仅入口启动器，全部实现位于 `app/` 包。
- `app/dns.py`：节点缓存、多 DoH A 解析、系统 DNS 与静态 GitHub IPv4 兜底、TCP/TLS 健康候选、逐 IP 回退与失败节点短期隔离。
- `app/proxy.py`：本地 HTTP CONNECT 代理；只加速 `github.com` / `www.github.com`，其他域名直连或走原上游代理。
- `app/system_proxy.py`：当前用户级代理配置与退出恢复，无需管理员。
- `app/watchdog.py`：加速开启后 2 秒复查、启动后 3 秒首次检查、之后每 20 秒检查；异常时只切换故障域名。
- `app/api.py`：暴露给 pywebview 前端的 API。
- `app/gui.py`：pywebview 窗口与系统托盘。
- `app/cli.py`：CLI 分发。
- `app/paths.py`：源码与打包后的路径解析。
- `frontend/`：原生前端，通过 `window.pywebview.api` 调用后端。
- `scripts/build.py`：Nuitka 打包脚本。
- `scripts/test_report.py`：生成测试报告与指标汇总图。
- `reports/`：测试报告、原始数据和指标图。
- `book.toml`、`site/src/`：mdBook 官网源码；`.github/workflows/deploy.yml` 部署到 GitHub Pages。
- `pyproject.toml`、`uv.lock`：uv 项目依赖与锁定文件。

## 工作原理

点击「开启加速」后：

1. 在本机启动一个随机端口的 HTTP 代理；
2. 将当前用户的系统代理设置为 `127.0.0.1:<随机端口>`；
3. 浏览器/Git 等流量进入本地代理；
4. GitHub 主站走多 DoH 解析出的可用 IP，连不上时逐个尝试备用节点；其他域名保持直连或沿用原代理；
5. 退出程序时自动恢复原代理配置。

已验证过的节点缓存到 `%LOCALAPPDATA%/steamgithub/nodes.json`；内存中的单个有效节点 60 秒内复用，解析结果缓存 30 秒，健康候选列表缓存 10 秒。选点先做 TCP/TLS 验证，HTTP 4xx/5xx 不再误判为节点失效；同一个 CONNECT 会按健康列表逐个尝试备用节点。磁盘缓存与静态 IP 只作为兜底，避免旧缓存长期锁定慢节点。github.com 不可访问时会自动切换节点；连接失败的节点会被短期隔离。

代理主要解决 DNS 污染和解析错误；当系统 DNS 本身可用且返回优质 CDN 节点时，真实直连通常更快，本地代理不会改善国际链路质量。hosts 方案同样可以避免 DNS 污染且开销更低，但需要管理员权限、无法自动健康检查/换节点，静态 IP 失效后影响全部应用。

## 开发

需要 Python 3.13+、uv；打包还需要本机 C 编译器（Windows 为 MSVC）。

```bash
uv sync
uv run python main.py
```

## 构建

使用 Nuitka 生成独立可执行文件夹（Windows 为 `dist/SteamGitHub.dist/SteamGitHub.exe`）：

```bash
uv run python scripts/build.py
```

Windows 构建会禁用控制台窗口并使用 `build/tray.ico` 作为应用图标；前端页面与图标会自动复制到输出目录。

## 发布

推送 `v` 开头的 tag 会触发 `.github/workflows/release.yml`：自动用 Nuitka 构建 Windows x64 版本，打成 `SteamGitHub-Windows-x64-<tag>.zip`（内含 `.sha256` 校验文件），并上传到 GitHub Release。同时生成固定文件名 `SteamGitHub-Windows-x64.zip` / `.sha256`，供官网 latest 直链使用。

```bash
git tag v0.1.3
git push origin v0.1.3
```

也可以在 GitHub Actions 页面手动运行 `Build and Release` 并填写版本号。发布使用仓库内置 `GITHUB_TOKEN`，无需额外 Secret；若提示权限不足，请在仓库 `Settings → Actions → General → Workflow permissions` 中选择 `Read and write permissions`。

## CLI

```bash
uv run python main.py --status    # 查看当前用户代理状态
uv run python main.py --test      # 测试 github.com 连通性
uv run python main.py --serve     # 仅启动代理（Ctrl+C 停止并恢复配置）
```

未带参数启动 GUI。

## 测试报告

```bash
uv run python scripts/test_report.py
```

默认并行进行 30 分钟、每 2 秒一次的连续 GitHub HTTPS 测试：一组真实直连（显式禁用代理、直接使用系统 DNS），一组走本地代理并启用 Watchdog；同时定期执行 `git ls-remote`。报告直接对比两组成功率、延迟、失败类型和分段表现。可用 `--duration`、`--interval`、`--git-interval` 缩短本地验证。生成 `reports/TEST_REPORT.md`、`reports/metrics.png`、`reports/raw.json`。

## 官网

官网使用 mdBook，推送到 `main` 或 `develop` 分支后由 `.github/workflows/deploy.yml` 自动构建并发布到 GitHub Pages。本地预览：

```bash
mdbook serve
```

首次使用需在仓库 Settings → Pages 中将 Source 设置为 `gh-pages` 分支（Actions 会自动创建该分支）。
