"""`douyin-open-cli` 子进程封装。

只封装只读命令；业务错误（`ok=false`）与进程级错误（找不到可执行文件、超时、非 JSON）统一抛
`DouyinCliError`，由上层决定记录还是重试。runner 可注入，测试不依赖真实 CLI。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from douyin_content_assistant.douyin.parsers import (
    CommentRecord,
    EngagementItem,
    VideoRef,
    parse_comment_history,
    parse_engagement_list,
    parse_video_get,
    parse_video_text,
)

Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class DouyinCliError(RuntimeError):
    """CLI 调用失败。`kind` 供上层区分：NOT_FOUND / TIMEOUT / PROCESS / API / PAYLOAD。"""

    def __init__(self, kind: str, message: str, log_id: str = "", raw: object = None):
        # str() 带上 kind：错误会原样进入运行记录与任务日志，排障时一眼看出是哪类问题
        super().__init__(f"[{kind}] {message}")
        self.kind = kind
        self.log_id = log_id
        self.raw = raw


def resolve_cli_path(configured: str = "") -> str:
    """按"配置值 → PATH → 官方安装目录"的顺序找可执行文件，找不到原样返回配置值交给上层报错。"""
    if configured:
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return str(candidate)
        return configured
    found = shutil.which("douyin-open-cli")
    if found:
        return found
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            exe = Path(local) / "douyin-open-cli" / "bin" / "douyin-open-cli.exe"
            if exe.is_file():
                return str(exe)
    return "douyin-open-cli"


def cli_available(path: str) -> bool:
    """绝对 / 相对路径看文件是否存在；裸命令名看 PATH。"""
    return bool(shutil.which(path) or Path(path).expanduser().is_file())


def _default_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        check=False,
    )


class DouyinCli:
    def __init__(
        self,
        cli_path: str = "",
        timeout: float = 60.0,
        runner: Runner | None = None,
    ):
        self.cli_path = resolve_cli_path(cli_path)
        self.timeout = timeout
        self._runner = runner

    def _exec(self, args: list[str]) -> dict:
        argv = [self.cli_path, *args]
        try:
            completed = (
                self._runner(argv)
                if self._runner is not None
                else _default_runner(argv, self.timeout)
            )
        except FileNotFoundError as exc:
            raise DouyinCliError(
                "NOT_FOUND",
                f"找不到 douyin-open-cli（{self.cli_path}）。请先安装官方 CLI 并在设置里填写路径。",
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise DouyinCliError("TIMEOUT", f"douyin-open-cli {args[0]} 超时（{self.timeout:.0f}s）") from exc
        stdout = (completed.stdout or "").strip()
        stderr = (completed.stderr or "").strip()
        if completed.returncode != 0:
            # 退出码非 0 时 CLI 多半把错误 JSON 打在 stdout；解析出来比截一段十六进制尾巴可读得多
            failure = _error_from_stdout(stdout) or _error_from_stdout(stderr)
            if failure:
                raise DouyinCliError("API", failure["message"], failure["log_id"], failure["raw"])
            tail = " ".join((stderr or stdout)[-300:].split())
            raise DouyinCliError(
                "PROCESS", f"douyin-open-cli {args[0]} 退出码 {completed.returncode}：{tail}"
            )
        payload = _parse_cli_json(stdout)
        if not isinstance(payload, dict):
            raise DouyinCliError("PAYLOAD", "CLI 返回不是对象")
        if not payload.get("ok", False):
            error = payload.get("error")
            error = error if isinstance(error, dict) else {}
            message = str(error.get("message") or error.get("msg") or "未知错误")
            code = str(error.get("code") or "")
            log_id = str(error.get("log_id") or _nested_log_id(payload))
            raise DouyinCliError("API", f"{code + '：' if code else ''}{message}", log_id, payload)
        return payload

    # ---- 只读命令 ----

    def favorites(self, count: int = 20) -> list[EngagementItem]:
        return parse_engagement_list(self._exec(["user", "favorites", "--count", str(count)]))

    def likes(self, count: int = 20) -> list[EngagementItem]:
        return parse_engagement_list(self._exec(["user", "likes", "--count", str(count)]))

    def comments(self, start_sec: int, end_sec: int, count: int = 20) -> list[CommentRecord]:
        """我的评论历史；起止时间按秒，必传。"""
        return parse_comment_history(
            self._exec(
                [
                    "history",
                    "comment",
                    "--start-time",
                    str(start_sec),
                    "--end-time",
                    str(end_sec),
                    "--count",
                    str(count),
                ]
            )
        )

    def video_text(self, video_id: str) -> str:
        return parse_video_text(self._exec(["video", "text", "--video-id", str(video_id)]))

    def video_get(self, video_id: str) -> VideoRef | None:
        return parse_video_get(self._exec(["video", "get", "--video-id", str(video_id)]), str(video_id))

    def version(self) -> str:
        """`--version` 不联网、输出纯文本，单独处理。"""
        argv = [self.cli_path, "--version"]
        try:
            completed = (
                self._runner(argv) if self._runner is not None else _default_runner(argv, 10)
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise DouyinCliError("NOT_FOUND", "无法执行 douyin-open-cli --version") from exc
        return (completed.stdout or completed.stderr or "").strip()

    def auth_status(self) -> dict:
        """`auth status` 只查本地票据不续期；返回 {logged_in, credential_status, expires_at, needs_login}。"""
        argv = [self.cli_path, "auth", "status"]
        try:
            completed = (
                self._runner(argv) if self._runner is not None else _default_runner(argv, 15)
            )
        except FileNotFoundError as exc:
            raise DouyinCliError("NOT_FOUND", "找不到 douyin-open-cli") from exc
        except subprocess.TimeoutExpired as exc:
            raise DouyinCliError("TIMEOUT", "auth status 超时") from exc
        try:
            payload = json.loads((completed.stdout or "").strip() or "{}")
            data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        except json.JSONDecodeError as exc:
            raise DouyinCliError("PROCESS", "auth status 输出不是 JSON") from exc
        needs_login = not bool(data.get("logged_in")) or data.get("reauthorization_required") is True
        return {
            "logged_in": bool(data.get("logged_in")),
            "credential_status": str(data.get("credential_status") or ""),
            "expires_at": str(data.get("expires_at") or ""),
            "needs_login": needs_login,
        }


def _parse_cli_json(text: str) -> object:
    """CLI 的 stdout 前面可能夹着非 JSON 的提示行（例如旧版的"请手动升级"），从第一个 { 开始解析。"""
    index = text.find("{")
    if index < 0:
        raise DouyinCliError("PROCESS", f"douyin-open-cli 输出不是 JSON：{text[:200]}")
    try:
        return json.loads(text[index:])
    except json.JSONDecodeError as exc:
        raise DouyinCliError("PROCESS", f"douyin-open-cli 输出不是 JSON：{text[:200]}") from exc


def _error_from_stdout(text: str) -> dict | None:
    """从 CLI 错误输出里取 (message, log_id)；解析不了返回 None。"""
    index = text.find("{")
    if index < 0:
        return None
    try:
        payload = json.loads(text[index:])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    error = payload.get("error")
    error = error if isinstance(error, dict) else {}
    message = str(error.get("message") or (payload.get("data") or {}).get("err_msg") or "")
    if not message:
        return None
    return {
        "message": message,
        "log_id": str(error.get("log_id") or (payload.get("data") or {}).get("log_id") or ""),
        "raw": payload,
    }


def is_platform_restriction(message: str) -> bool:
    """平台侧的限制：只能查自己的视频 / 接口已下线 / 作品不可用。不是我们的 bug，也不是登录问题。"""
    markers = ("只能查自己的视频", "已下线", "not available", "no permission")
    return any(marker in (message or "") for marker in markers)


def _nested_log_id(payload: dict) -> str:
    data = payload.get("data")
    if isinstance(data, dict):
        return str(data.get("log_id") or "")
    return ""


def python_runner(responses: dict[str, object], *, script_dir: Path | None = None) -> Runner:
    """测试用 runner：按子命令名返回预置 JSON（或抛异常）。走真实子进程需用 `script_runner`。"""
    calls: list[list[str]] = []

    def run(argv: list[str]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        key = " ".join(argv[1:3]) if len(argv) > 2 else " ".join(argv[1:])
        if key not in responses:
            raise KeyError(f"未预置的命令: {key}")
        value = responses[key]
        if isinstance(value, Exception):
            raise value
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return subprocess.CompletedProcess(argv, 0, stdout=text, stderr="")

    run.calls = calls  # type: ignore[attr-defined]
    return run


def script_runner(script: Path) -> Runner:
    """真实子进程 runner：用 `python <script>` 代替 CLI，脚本按 argv 打印预置 JSON。用于验证参数拼装。"""
    executable = sys.executable

    def run(argv: list[str]) -> subprocess.CompletedProcess[str]:
        return _default_runner([executable, str(script), *argv[1:]], 30)

    return run
