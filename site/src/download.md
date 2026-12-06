# 下载

## Windows x64 最新版

[![下载最新版](https://img.shields.io/badge/download-Windows%20x64-2ea44f?style=for-the-badge)](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)

- [直接下载 ZIP](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip)
- [SHA256 校验文件](https://github.com/zhangst0413/SteamGitHub/releases/latest/download/SteamGitHub-Windows-x64.zip.sha256)
- [查看全部版本](https://github.com/zhangst0413/SteamGitHub/releases/latest)

以上直链始终指向**最新 Release** 中的固定文件名资产。发布工作流每个版本只上传这一份 ZIP 和对应 `.sha256`，版本号可在 Release 标题、正文和包内 `README.txt` 中查看。

## 运行环境

- Windows 10 / 11 x64
- 不需要 WebView2
- 需要管理员权限（启动时 UAC 确认，用于临时写入 hosts）
- 不需要 Node.js、Python 或其他运行时

## 安装与使用

1. 下载并解压 `SteamGitHub-Windows-x64.zip`；
2. 右键选择「以管理员身份运行」，或直接运行并在 UAC 弹窗中确认；
3. 软件直接进入系统托盘并自动开启加速；
4. 退出时请使用托盘菜单「退出并关闭加速」，程序会自动还原 hosts 并停止本机服务。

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
