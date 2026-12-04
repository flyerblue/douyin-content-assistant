"""可参数复用的 skill 步骤：仓颉 / 女娲。

一个 skill 步骤 = 本机 SKILL.md（流程说明）+ 参数 + 待处理内容 → 一段交给 agent 的提示词。
这样 skill 本身不用改，参数由设置传入（如 focus、max_units、subject），换 agent 也只是换命令。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


class SkillError(ValueError):
    """skill 不可用（找不到 SKILL.md、缺必填参数等）。"""


@dataclass(frozen=True)
class SkillStep:
    id: str
    name: str
    description: str
    requires_subject: bool = False
    params_help: dict[str, str] = field(default_factory=dict)


SKILL_STEPS: dict[str, SkillStep] = {
    "none": SkillStep("none", "不蒸馏", "只做结构化，不调用 agent"),
    "cangjie": SkillStep(
        "cangjie",
        "仓颉（蒸馏方法论）",
        "把视频内容当作长内容，蒸馏成方法论单元与精华长文",
        params_help={"focus": "聚焦方向（可选）", "max_units": "最多产出几个方法论单元（默认 8）"},
    ),
    "nuwa": SkillStep(
        "nuwa",
        "女娲（提炼思维框架）",
        "以视频内容为一手语料，提炼某个人物 / 主题的思维框架 skill",
        requires_subject=True,
        params_help={"subject": "人物或主题名（必填）", "focus": "聚焦维度（可选）"},
    ),
    "agent": SkillStep("agent", "自定义提示词", "把提示词和视频内容直接交给 agent"),
}


def load_skill_text(path: str) -> str | None:
    """读取 SKILL.md；路径不存在或不可读返回 None，由调用方决定是否失败。"""
    try:
        file = Path(path).expanduser()
        if not file.is_file():
            return None
        text = file.read_text("utf-8").strip()
        return text or None
    except OSError:
        return None


def skill_paths(settings) -> dict[str, str]:
    return {"cangjie": settings.skills.cangjie_path, "nuwa": settings.skills.nuwa_path}


def build_prompt(skill: str, params: dict, content_markdown: str, skill_text: str | None) -> str:
    """组装提示词。`skill_text` 对 cangjie / nuwa 必填，对 agent 忽略。"""
    step = SKILL_STEPS.get(skill)
    if step is None:
        raise SkillError(f"未知 skill：{skill}")
    if skill == "agent":
        prompt = str(params.get("prompt", "")).strip()
        if not prompt:
            raise SkillError("agent 步骤缺少 prompt 参数")
        return _wrap(prompt, content_markdown)
    if not skill_text:
        raise SkillError(f"找不到 {skill} 的 SKILL.md，请检查设置里的 skills 路径")
    if step.requires_subject and not str(params.get("subject", "")).strip():
        raise SkillError(f"{skill} 需要 subject 参数（人物或主题名）")
    params_text = json.dumps(params, ensure_ascii=False, indent=2)
    if skill == "cangjie":
        task = (
            "把下面的视频内容当作待蒸馏的长内容，按 skill 的流程产出：内容概览、"
            "通过三重验证的方法论单元列表、每个单元的 RIA++ 六段 SKILL.md、"
            "以及一份面向读者的精华长文 DIGEST。"
        )
    else:
        task = (
            "以参数中的 subject 为对象，把下面的视频内容当作一手语料，按 skill 的流程产出一份人物 "
            "perspective SKILL.md：身份卡、心智模型（含证据与失效条件）、决策启发式、表达 DNA、"
            "价值观与反模式、诚实边界。"
        )
    header = (
        "你现在按下面的 skill 说明工作。这是无人值守的自动任务：不要向我提问、不要等待确认，"
        "所有需要用户确认的检查点都按默认值继续；不要联网；只基于我提供的视频内容。"
        "最终只输出一个 Markdown 文档，中文。\n"
    )
    return (
        f"{header}\n<skill 说明>\n{skill_text}\n</skill 说明>\n\n"
        f"<参数>\n{params_text}\n</参数>\n\n任务：{task}\n\n<视频内容>\n{content_markdown}\n</视频内容>"
    )


def _wrap(prompt: str, content_markdown: str) -> str:
    return (
        "这是无人值守的自动任务：不要向我提问；只基于给出的视频内容作答，需要外部事实时明确说明。\n\n"
        f"<任务>\n{prompt}\n</任务>\n\n<视频内容>\n{content_markdown}\n</视频内容>"
    )
