# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包说明书：单文件、无控制台、默认原生窗口。

构建（在仓库根目录）：
    uv sync --directory backend --extra desktop --group build
    uv run --directory backend pyinstaller --noconfirm --clean packaging/douyin-content-assistant.spec
产物：dist/DouyinContentAssistant.exe（前端需先 pnpm --dir web build）
"""

import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
BACKEND_SRC = ROOT / "backend" / "src"
WEB_DIST = ROOT / "web" / "dist"
ICON = ROOT / "packaging" / "app.ico"

if not (WEB_DIST / "index.html").is_file():
    raise SystemExit("web/dist 不存在：先执行 pnpm --dir web build")

datas = [(str(WEB_DIST), "web/dist")]
datas += collect_data_files("webview")  # WebView2 DLL 与注入脚本

hiddenimports = collect_submodules("webview")
hiddenimports += collect_submodules("uvicorn")
hiddenimports += ["douyin_content_assistant.main"]
# httpx 依赖的 email 模块偶尔被漏掉，补上常见的几个
for module in ("email.mime.text", "email.mime.multipart", "email.parser", "email.generator", "email.policy"):
    if importlib.util.find_spec(module):
        hiddenimports.append(module)

a = Analysis(
    [str(BACKEND_SRC / "douyin_content_assistant" / "__main__.py")],
    pathex=[str(BACKEND_SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc", "doctest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="DouyinContentAssistant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # 不压缩：减少杀软误报，也避免 DLL 被改写
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.is_file() else None,
)
