# 一键：生成图标 → 构建前端 → PyInstaller 打包 → 安装并创建桌面快捷方式
# 用法：powershell -ExecutionPolicy Bypass -File scripts\build-exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot"
Set-Location $root
python scripts\make_icon.py packaging\app.ico
uv sync --directory backend --extra desktop --group build
pnpm --dir web install --frozen-lockfile
pnpm --dir web build
uv run --directory backend pyinstaller --noconfirm --clean packaging/douyin-content-assistant.spec --distpath dist --workpath build\pyinstaller
powershell -ExecutionPolicy Bypass -File scripts\install-exe.ps1
