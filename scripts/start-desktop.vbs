' 抖音内容助手 · 桌面启动器（无终端窗口）
' 双击本文件：以原生窗口打开应用；若已有实例在运行，只会把窗口叫出来。
' 依赖：uv 与 Python 3.12（backend/.venv 由 uv 管理），前端需已构建（pnpm build）。
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root
sh.Run "cmd /c uv run --directory backend python -m douyin_content_assistant --window", 0, False
