# 把构建好的单文件 exe 安装到固定目录，并在当前用户桌面创建“抖音内容助手”快捷方式。
# 用法：powershell -ExecutionPolicy Bypass -File scripts\install-exe.ps1 [-ExePath dist\DouyinContentAssistant.exe]
param(
    [string]$ExePath = "dist\DouyinContentAssistant.exe"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not [System.IO.Path]::IsPathRooted($ExePath)) { $ExePath = Join-Path $root $ExePath }
if (-not (Test-Path $ExePath)) { throw "找不到 exe：$ExePath" }

# 固定安装目录：用户本地应用数据，不需要管理员权限
$installDir = Join-Path $env:LOCALAPPDATA "douyin-content-assistant\app"
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
$target = Join-Path $installDir "DouyinContentAssistant.exe"
# 正在运行的 exe 不能被覆盖：先结束旧实例（数据目录不受影响）
Get-Process -Name "DouyinContentAssistant" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
Copy-Item -Path $ExePath -Destination $target -Force

$ws = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcut = $ws.CreateShortcut((Join-Path $desktop "抖音内容助手.lnk"))
$shortcut.TargetPath = $target
# 复用同名旧快捷方式（比如早期指向 vbs 的那个）时，Arguments / WindowStyle 会残留，必须显式清空
$shortcut.Arguments = ""
$shortcut.WindowStyle = 1
$shortcut.WorkingDirectory = $installDir
$shortcut.IconLocation = "$target,0"
$shortcut.Description = "抖音内容助手：收藏 / 评论触发，自动取转写、落成 Markdown、按需蒸馏"
$shortcut.Save()
Write-Host "完成：已安装到 $target"
Write-Host "桌面快捷方式“抖音内容助手”已指向该 exe，双击即可打开。"
