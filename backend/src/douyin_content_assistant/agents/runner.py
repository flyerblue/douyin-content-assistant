"""agent 子进程封装（Claude Code / Codex 等）。

prompt 固定通过 stdin 传入：转写加 SKILL.md 可达上万字符，走命令行参数会撞 Windows 的长度限制。
命令模板来自设置（`agents.commands`），例如 claude → `["claude", "-p"]`、codex → `["codex", "exec", "-"]`。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ProcessRunner = Callable[[list[str], str, int], "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class AgentResult:
    agent: str
    output: str
    duration_s: float
    argv: tuple[str, ...]
    partial: bool = False  # 超时前已经落到 {output} 文件里的内容


class AgentError(RuntimeError):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def _default_process_runner(argv: list[str], prompt: str, timeout: int) -> subprocess.CompletedProcess[str]:
    """Popen 而不是 run：超时时要连子进程树一起杀（Windows 的 .CMD 垫片会再拉起 node）。"""
    process = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        cwd=_isolated_workdir(),
    )
    try:
        stdout, stderr = process.communicate(input=prompt, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        raise
    return subprocess.CompletedProcess(
        argv, process.returncode or 0, stdout=stdout or "", stderr=stderr or ""
    )


def _isolated_workdir() -> str:
    """agent 在空临时目录里跑：即使它想写文件也写不到用户的工作区。"""
    import tempfile

    return tempfile.mkdtemp(prefix="dca-agent-cwd-")


def _kill_tree(process: subprocess.Popen) -> None:
    import os
    import signal
    import subprocess as _sp

    try:
        if os.name == "nt":
            _sp.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
        else:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (OSError, _sp.SubprocessError):
        process.kill()


OUTPUT_PLACEHOLDER = "{output}"


class AgentRunner:
    """`commands` 里可含 `{output}` 占位符：运行器建临时文件替换进去，结束后优先读该文件作为结果。

    codex 这类 CLI 会把事件日志打到 stdout；用 `codex exec --output-last-message {output} -`
    才能拿到干净的最终回复。
    """

    def __init__(
        self,
        commands: dict[str, list[str]],
        timeout_seconds: int = 900,
        process_runner: ProcessRunner | None = None,
        max_prompt_chars: int = 60_000,
    ):
        self.commands = {name: list(argv) for name, argv in commands.items()}
        self.timeout_seconds = timeout_seconds
        self.max_prompt_chars = max_prompt_chars
        self._process_runner = process_runner or _default_process_runner

    def available(self) -> list[str]:
        return sorted(self.commands)

    def run(self, agent: str, prompt: str) -> AgentResult:
        if len(prompt) > self.max_prompt_chars:
            prompt = prompt[: self.max_prompt_chars] + "\n\n（正文因长度上限被截断）"
        argv = self.commands.get(agent)
        if not argv:
            options = ", ".join(self.available())
            raise AgentError("UNKNOWN_AGENT", f"未配置的 agent：{agent}（可选：{options}）")
        # Windows 上 npm 装的 claude / codex 是 .CMD 垫片，CreateProcess 不认 PATHEXT，必须先解析成完整路径
        output_path = _make_output_file(argv)
        try:
            resolved = [shutil.which(argv[0]) or argv[0], *argv[1:]]
            if output_path is not None:
                resolved = [part.replace(OUTPUT_PLACEHOLDER, str(output_path)) for part in resolved]
            started = time.monotonic()
            try:
                completed = self._process_runner(resolved, prompt, self.timeout_seconds)
            except FileNotFoundError as exc:
                raise AgentError(
                    "NOT_FOUND", f"找不到命令 {argv[0]}，请先安装 {agent} 或修改设置里的命令"
                ) from exc
            except subprocess.TimeoutExpired as exc:
                # 超时不等于没结果：codex 可能已把最终回复写进 {output}，有内容就当部分结果带回
                partial = _read_output_file(output_path)
                if partial:
                    return AgentResult(
                        agent=agent,
                        output=partial,
                        duration_s=self.timeout_seconds,
                        argv=tuple(resolved),
                        partial=True,
                    )
                raise AgentError("TIMEOUT", f"{agent} 超过 {self.timeout_seconds}s 未返回") from exc
            duration = time.monotonic() - started
            if completed.returncode != 0:
                tail = (completed.stderr or completed.stdout or "")[-400:]
                raise AgentError("FAILED", f"{agent} 退出码 {completed.returncode}：{tail}")
            output = _read_output_file(output_path) or (completed.stdout or "").strip()
            if not output:
                raise AgentError("EMPTY", f"{agent} 没有输出任何内容")
            return AgentResult(agent=agent, output=output, duration_s=duration, argv=tuple(resolved))
        finally:
            if output_path is not None:
                output_path.unlink(missing_ok=True)


def _make_output_file(argv: list[str]) -> Path | None:
    if not any(OUTPUT_PLACEHOLDER in part for part in argv):
        return None
    handle, name = tempfile.mkstemp(prefix="dca-agent-", suffix=".md")
    os.close(handle)
    return Path(name)


def _read_output_file(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        return path.read_text("utf-8", errors="replace").strip()
    except OSError:
        return ""


class FakeAgent:
    """测试替身：按 agent 名返回固定文本，记录收到的 prompt。"""

    def __init__(self, output: str = "（模拟蒸馏结果）", error: AgentError | None = None):
        self.output = output
        self.error = error
        self.prompts: list[tuple[str, str]] = []

    def available(self) -> list[str]:
        return ["claude", "codex"]

    def run(self, agent: str, prompt: str) -> AgentResult:
        self.prompts.append((agent, prompt))
        if self.error:
            raise self.error
        return AgentResult(agent=agent, output=self.output, duration_s=0.0, argv=("fake",))
