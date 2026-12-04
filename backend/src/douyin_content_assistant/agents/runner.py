"""agent 子进程封装（Claude Code / Codex 等）。

prompt 固定通过 stdin 传入：转写加 SKILL.md 可达上万字符，走命令行参数会撞 Windows 的长度限制。
命令模板来自设置（`agents.commands`），例如 claude → `["claude", "-p"]`、codex → `["codex", "exec", "-"]`。
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass

ProcessRunner = Callable[[list[str], str, int], "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class AgentResult:
    agent: str
    output: str
    duration_s: float
    argv: tuple[str, ...]


class AgentError(RuntimeError):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def _default_process_runner(argv: list[str], prompt: str, timeout: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        check=False,
    )


class AgentRunner:
    def __init__(
        self,
        commands: dict[str, list[str]],
        timeout_seconds: int = 900,
        process_runner: ProcessRunner | None = None,
    ):
        self.commands = {name: list(argv) for name, argv in commands.items()}
        self.timeout_seconds = timeout_seconds
        self._process_runner = process_runner or _default_process_runner

    def available(self) -> list[str]:
        return sorted(self.commands)

    def run(self, agent: str, prompt: str) -> AgentResult:
        argv = self.commands.get(agent)
        if not argv:
            options = ", ".join(self.available())
            raise AgentError("UNKNOWN_AGENT", f"未配置的 agent：{agent}（可选：{options}）")
        started = time.monotonic()
        try:
            completed = self._process_runner(argv, prompt, self.timeout_seconds)
        except FileNotFoundError as exc:
            raise AgentError(
                "NOT_FOUND", f"找不到命令 {argv[0]}，请先安装 {agent} 或修改设置里的命令"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AgentError("TIMEOUT", f"{agent} 超过 {self.timeout_seconds}s 未返回") from exc
        duration = time.monotonic() - started
        if completed.returncode != 0:
            tail = (completed.stderr or completed.stdout or "")[-400:]
            raise AgentError("FAILED", f"{agent} 退出码 {completed.returncode}：{tail}")
        output = (completed.stdout or "").strip()
        if not output:
            raise AgentError("EMPTY", f"{agent} 没有输出任何内容")
        return AgentResult(agent=agent, output=output, duration_s=duration, argv=tuple(argv))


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
