# 下载

## Windows x64 最新版

[![下载最新版](https://img.shields.io/badge/download-Windows%20x64-2ea44f?style=for-the-badge)](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)

- [直接下载 ZIP](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)
- [SHA256 校验文件](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip.sha256)
- [查看全部版本](https://github.com/zhangst0413/SteamGitHub/releases/latest)

以上直链始终指向**最新 Release**，由发布工作流额外生成固定文件名资产。每个版本同时保留带版本号的文件名，例如 `SteamGitHub-Windows-x64-v0.1.2.zip`。

## 运行环境

- Windows 10 / 11 x64
- WebView2（Windows 11 通常已内置；Windows 10 可能需要安装 Evergreen Runtime）
- 不需要管理员权限
- 不需要 Node.js、Python 或其他运行时

## 安装与使用

1. 下载并解压 `SteamGitHub-Windows-x64.zip`；
2. 运行目录中的 `SteamGitHub.exe`；
3. 点击「开启加速」；
4. 退出时请使用系统托盘菜单「退出」，不要只点窗口关闭按钮。

## 校验下载包

下载 ZIP 和 `.sha256` 后，在 PowerShell 中执行：

```powershell
Get-FileHash .\SteamGitHub-Windows-x64.zip -Algorithm SHA256
```

将输出与 `.sha256` 文件中的哈希对比即可。

## 从源码运行

```bash
uv sync
uv run python main.py
```

打包源码：

```bash
uv run python scripts/build.py
```

产物位于 `dist/SteamGitHub.dist/SteamGitHub.exe`。
