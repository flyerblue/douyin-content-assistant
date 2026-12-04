"""skill 步骤与 agent 子进程。"""

import subprocess
import sys

import pytest

from douyin_content_assistant.agents.runner import AgentError, AgentRunner, FakeAgent
from douyin_content_assistant.pipeline.skills import (
    SKILL_STEPS,
    SkillError,
    build_prompt,
    load_skill_text,
)

SKILL_TEXT = "# 仓颉\n把长内容蒸馏成 skills。"
CONTENT = "# 视频标题\n\n转写正文……"


def test_cangjie_prompt_contains_skill_params_and_content():
    prompt = build_prompt("cangjie", {"focus": "决策框架", "max_units": 5}, CONTENT, SKILL_TEXT)
    assert SKILL_TEXT in prompt
    assert '"focus": "决策框架"' in prompt
    assert CONTENT in prompt
    assert "不要向我提问" in prompt


def test_nuwa_requires_subject():
    with pytest.raises(SkillError, match="subject"):
        build_prompt("nuwa", {}, CONTENT, SKILL_TEXT)
    prompt = build_prompt("nuwa", {"subject": "芒格"}, CONTENT, SKILL_TEXT)
    assert "芒格" in prompt and "perspective" in prompt


def test_agent_skill_uses_prompt_param_and_ignores_skill_text():
    with pytest.raises(SkillError):
        build_prompt("agent", {}, CONTENT, None)
    prompt = build_prompt("agent", {"prompt": "总结三点"}, CONTENT, None)
    assert "<任务>\n总结三点" in prompt and CONTENT in prompt


def test_missing_skill_text_and_unknown_skill():
    with pytest.raises(SkillError, match="SKILL.md"):
        build_prompt("cangjie", {}, CONTENT, None)
    with pytest.raises(SkillError):
        build_prompt("mystery", {}, CONTENT, SKILL_TEXT)
    assert set(SKILL_STEPS) == {"none", "cangjie", "nuwa", "agent"}


def test_load_skill_text(tmp_path):
    assert load_skill_text(str(tmp_path / "missing.md")) is None
    file = tmp_path / "SKILL.md"
    file.write_text("  内容  ", encoding="utf-8")
    assert load_skill_text(str(file)) == "内容"
    empty = tmp_path / "empty.md"
    empty.write_text("", encoding="utf-8")
    assert load_skill_text(str(empty)) is None


def test_agent_runner_real_subprocess_reads_stdin():
    argv = [sys.executable, "-c", "import sys; print(sys.stdin.read().upper())"]
    result = AgentRunner({"echo": argv}, timeout_seconds=30).run("echo", "hello prompt")
    assert result.output == "HELLO PROMPT"
    assert result.duration_s >= 0


def test_agent_runner_error_kinds():
    def not_found(argv, prompt, timeout):
        raise FileNotFoundError(argv)

    def timeout(argv, prompt, t):
        raise subprocess.TimeoutExpired(argv, t)

    with pytest.raises(AgentError) as unknown:
        AgentRunner({}).run("claude", "x")
    assert unknown.value.kind == "UNKNOWN_AGENT"
    with pytest.raises(AgentError) as nf:
        AgentRunner({"claude": ["claude"]}, process_runner=not_found).run("claude", "x")
    assert nf.value.kind == "NOT_FOUND"
    with pytest.raises(AgentError) as to:
        AgentRunner({"claude": ["claude"]}, process_runner=timeout).run("claude", "x")
    assert to.value.kind == "TIMEOUT"
    failed = AgentRunner(
        {"claude": ["claude"]},
        process_runner=lambda a, p, t: subprocess.CompletedProcess(a, 1, stdout="", stderr="bad"),
    )
    with pytest.raises(AgentError) as fe:
        failed.run("claude", "x")
    assert fe.value.kind == "FAILED" and "bad" in str(fe.value)
    empty = AgentRunner(
        {"claude": ["claude"]}, process_runner=lambda a, p, t: subprocess.CompletedProcess(a, 0, stdout="", stderr="")
    )
    with pytest.raises(AgentError) as ee:
        empty.run("claude", "x")
    assert ee.value.kind == "EMPTY"


def test_fake_agent_records_prompts():
    agent = FakeAgent("输出")
    agent.run("codex", "提示")
    assert agent.prompts == [("codex", "提示")]
