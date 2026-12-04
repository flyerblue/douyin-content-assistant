# 安装桌面窗口依赖（pywebview），并在当前用户桌面创建“抖音内容助手”快捷方式。
# 用法：右键“使用 PowerShell 运行”，或在 PowerShell 里：powershell -ExecutionPolicy Bypass -File scripts\setup-desktop.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

uv sync --directory backend --extra desktop
if (-not (Test-Path "web\dist\index.html")) {
    pnpm --dir web install
    pnpm --dir web build
}

$ws = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcut = $ws.CreateShortcut((Join-Path $desktop "抖音内容助手.lnk"))
$shortcut.TargetPath = "$env:SystemRoot\System32\wscript.exe"
$shortcut.Arguments = '"' + (Join-Path $root "scripts\start-desktop.vbs") + '"'
$shortcut.WorkingDirectory = $root
$shortcut.Save()
Write-Host "完成：桌面快捷方式“抖音内容助手”已创建，双击即可打开。"
