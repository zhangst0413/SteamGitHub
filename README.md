# SteamGitHub

官网：<https://zhangst0413.github.io/SteamGitHub/> ｜ [下载 Windows x64 最新版](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)

极简桌面端：Python 后端 + 系统托盘，没有窗口界面，通过 hosts 引流实现 GitHub 加速。启动软件后 UAC 提权并直接进入托盘，自动把 GitHub 主站指向本机 443 端口；退出托盘时还原 hosts 并停止加速。不依赖 Node.js、前端框架或 WebView2。

## 目录

- `main.py`：仅入口启动器，全部实现位于 `app/` 包。
- `app/dns.py`：节点缓存、多 DoH + 可信 UDP DNS、静态 GitHub IPv4 兜底、健康候选、逐 IP 回退与失败节点隔离。
- `app/hosts.py`：标记式 hosts 写入与还原，只管理 `github.com` / `www.github.com`。
- `app/forwarder.py`：本地 443 转发器，对 GitHub IP 逐个尝试并原样透传 TLS。
- `app/service.py`：统一的启动/停止流程，托盘和 `--serve` 共用。
- `app/watchdog.py`：加速开启后 2 秒复查、启动后 3 秒首次检查、之后每 20 秒检查；异常时只切换故障域名。
- `app/tray.py`：纯托盘入口，启动即提权、写 hosts 并开启加速，退出时自动还原。
- `app/cli.py`：CLI 分发。
- `app/paths.py`：源码与打包后的路径解析。
- `scripts/build.py`：Nuitka 打包脚本。
- `scripts/compare_hosts.py`：对比直连与 hosts 引流效果。
- `reports/`：测试报告、原始数据和指标图。
- `book.toml`、`site/src/`：mdBook 官网源码；`.github/workflows/deploy.yml` 部署到 GitHub Pages。
- `pyproject.toml`、`uv.lock`：uv 项目依赖与锁定文件。

## 工作原理

启动软件后：

1. 非管理员进程通过 UAC 启动管理员实例；
2. 管理员实例监听 `127.0.0.1:443`；
3. 在 hosts 中把 `github.com` / `www.github.com` 指向 `127.0.0.1`，并保存用户原有映射；
4. 浏览器、Git、VS Code 等程序的 GitHub 主站流量都会被系统解析到本机；
5. 本机按多 DoH + 可信 UDP DNS/缓存/静态 IP 选择节点，逐个尝试连接并原样转发 TLS；
6. 退出时删除标记区并还原用户原有 hosts 内容。

已验证过的节点缓存到 `%LOCALAPPDATA%/steamgithub/nodes.json`；解析结果和健康候选列表各缓存 30 秒。DNS 只走多个 DoH 和可信 UDP 服务器，不使用系统解析器，并跳过本地/回环地址，避免再次解析回本机。选点接受任意 HTTP 状态码作为可达证明，按响应延迟排序；连接失败或隧道空响应时会立即隔离节点并换下一个。

hosts 模式解决 DNS 污染，并让不读取系统代理的程序（如 Git/VS Code）也能走加速通道。它不需要逐应用配置代理，但会临时修改 hosts 并要求管理员权限。程序不做 TLS 中间人，也不会安装根证书。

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

Windows 构建使用 `build/tray.ico` 作为应用与托盘图标；图标会自动复制到输出目录。

## 发布

推送 `v` 开头的 tag 会触发 `.github/workflows/release.yml`：自动用 Nuitka 构建 Windows x64 版本，打成 `SteamGitHub-Windows-x64-<tag>.zip`（内含 `.sha256` 校验文件），并上传到 GitHub Release。同时生成固定文件名 `SteamGitHub-Windows-x64.zip` / `.sha256`，供官网 latest 直链使用。

```bash
git tag v0.1.3
git push origin v0.1.3
```

也可以在 GitHub Actions 页面手动运行 `Build and Release` 并填写版本号。发布使用仓库内置 `GITHUB_TOKEN`，无需额外 Secret；若提示权限不足，请在仓库 `Settings → Actions → General → Workflow permissions` 中选择 `Read and write permissions`。

## CLI

```bash
uv run python main.py --status    # 查看 hosts 加速状态
uv run python main.py --test      # 测试 github.com 连通性
uv run python main.py --serve     # 仅启动 hosts 加速（Ctrl+C 停止并还原）
```

未带参数启动托盘模式并自动开启加速。

## 效果对比

```bash
uv run python scripts/compare_hosts.py
```

脚本用 `curl --resolve github.com:443:127.0.0.1` 模拟 hosts 引流，不修改系统文件；交替测试直连与 hosts 的可用率和延迟。可用 `--duration`、`--interval`、`--rounds` 缩短本地验证。生成 `reports/HOSTS_COMPARISON.md` 与 `reports/hosts_comparison_raw.json`。

## 官网

官网使用 mdBook，推送到 `main` 或 `develop` 分支后由 `.github/workflows/deploy.yml` 自动构建并发布到 GitHub Pages。本地预览：

```bash
mdbook serve
```

首次使用需在仓库 Settings → Pages 中将 Source 设置为 `gh-pages` 分支（Actions 会自动创建该分支）。
