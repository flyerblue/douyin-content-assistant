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
    assert "禁止提问" in prompt and "禁止调用任何工具" in prompt


def test_nuwa_requires_subject():
    with pytest.raises(SkillError, match="subject"):
        build_prompt("nuwa", {}, CONTENT, SKILL_TEXT)
    prompt = build_prompt("nuwa", {"subject": "芒格"}, CONTENT, SKILL_TEXT)
    assert "芒格" in prompt and "perspective" in prompt


def test_agent_skill_uses_prompt_param_and_ignores_skill_text():
    with pytest.raises(SkillError):
        build_prompt("agent", {}, CONTENT, None)
    prompt = build_prompt("agent", {"prompt": "总结三点"}, CONTENT, None)
    assert "<task>\n总结三点" in prompt and CONTENT in prompt
    assert "禁止提问" in prompt  # 自定义提示词同样受无人值守协议约束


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


def test_agent_runner_resolves_command_via_path(monkeypatch):
    """命令名先经 shutil.which 解析（Windows 上 npm 垫片是 .CMD，CreateProcess 不认 PATHEXT）。"""
    from douyin_content_assistant.agents import runner as runner_module

    monkeypatch.setattr(
        runner_module.shutil, "which", lambda name: sys.executable if name == "fake-python" else None
    )
    argv = ["fake-python", "-c", "import sys; print(sys.stdin.read().strip() + '!')"]
    result = AgentRunner({"echo": argv}, timeout_seconds=30).run("echo", "ping")
    assert result.output == "ping!"
    assert result.argv[0] == sys.executable


@pytest.mark.skipif(sys.platform != "win32", reason="Windows .CMD 垫片")
def test_agent_runner_runs_cmd_shim_from_path(tmp_path, monkeypatch):
    import os

    shim = tmp_path / "echo-agent.cmd"
    shim.write_text("@findstr \"^\"\r\n", encoding="utf-8")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    result = AgentRunner({"echo": ["echo-agent"]}, timeout_seconds=30).run("echo", "from shim")
    assert result.output.strip() == "from shim"
    assert result.argv[0].lower().endswith(".cmd")


def test_output_placeholder_prefers_file_over_stdout(monkeypatch):
    """`{output}` 替换成临时文件；文件有内容时优先于 stdout 的事件噪音，临时文件用完即删。"""
    from douyin_content_assistant.agents import runner as runner_module

    monkeypatch.setattr(runner_module.shutil, "which", lambda name: sys.executable)
    argv = [
        "fake-python",
        "-c",
        "import sys; open(sys.argv[1], 'w', encoding='utf-8').write('来自文件'); print('事件噪音')",
        runner_module.OUTPUT_PLACEHOLDER,
    ]
    result = AgentRunner({"x": argv}, timeout_seconds=30).run("x", "ping")
    assert result.output == "来自文件"
    assert runner_module.OUTPUT_PLACEHOLDER not in " ".join(result.argv)
    import glob

    assert not glob.glob(result.argv[-1])


def test_unattended_protocol_overrides_skill_and_isolates_data():
    from douyin_content_assistant.pipeline.skills import SKIPPED_MARK

    prompt = build_prompt("cangjie", {"focus": "决策框架", "max_units": 2}, "# 视频标题\n\n转写正文……", SKILL_TEXT, spoken_chars=500)
    assert prompt.startswith("# 运行协议")
    assert "禁止提问" in prompt and "禁止调用任何工具" in prompt and SKIPPED_MARK in prompt
    assert "不超过 3500 字" in prompt and "不超过 2 个" in prompt  # 短片档位 + 参数覆盖单元数
    assert prompt.index("<task>") < prompt.index("<skill_spec>")  # 任务在 skill 说明前
    import re

    tag = re.search(r"<(source_content_[0-9a-f]{8})>", prompt).group(1)
    assert f"</{tag}>" in prompt and "数据结束。请严格按 <task>" in prompt
    assert "<视频内容>" not in prompt


def test_size_tiers():
    from douyin_content_assistant.pipeline.skills import size_for

    assert size_for(500) == (3500, 3)
    assert size_for(5000) == (6000, 5)
    assert size_for(15000) == (8000, 6)
    assert size_for(40000) == (10000, 8)


def test_clean_and_validate_distill_output():
    from douyin_content_assistant.pipeline.skills import clean_distill_output, validate_distill_output

    raw = "<thinking>内部推理</thinking>\n好的，下面是总结：\n\```markdown\n# 标题\n\n## 要点\n- 一\n```\n"
    cleaned = clean_distill_output(raw)
    assert cleaned.startswith("# 标题") and "好的" not in cleaned and "```" not in cleaned
    assert validate_distill_output("# 标题\n\n" + "正文" * 60).status == "done"
    assert validate_distill_output("太短").status == "invalid"
    stuck = "我已经读完内容，请确认是否继续下一阶段？你希望聚焦哪个方向？" + "。" * 100
    assert validate_distill_output(stuck).status == "invalid"
    skipped = "# 蒸馏跳过：纯音乐\n\n- **判定**：INSUFFICIENT_CONTENT\n- **原因**：无有效观点\n"
    assert validate_distill_output(skipped).status == "skipped"


def test_strip_url_lines():
    from douyin_content_assistant.pipeline.skills import strip_url_lines

    assert strip_url_lines("口播\nhttps://x/y.jpg\n画面") == "口播\n画面"


def test_timeout_with_output_file_returns_partial(monkeypatch):
    """超时但 {output} 文件已有内容：当部分结果返回，而不是报超时。"""
    from douyin_content_assistant.agents import runner as runner_module

    def runner(argv, prompt, timeout):
        path = argv[argv.index("--out") + 1]
        from pathlib import Path
        Path(path).write_text("部分结果", encoding="utf-8")
        raise subprocess.TimeoutExpired(argv, timeout)

    monkeypatch.setattr(runner_module.shutil, "which", lambda name: sys.executable)
    result = AgentRunner({"x": ["py", "--out", runner_module.OUTPUT_PLACEHOLDER]}, timeout_seconds=5, process_runner=runner).run("x", "p")
    assert result.partial is True and result.output == "部分结果"
