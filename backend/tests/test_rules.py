"""评论触发规则：前缀 → 层级 + 提示词。"""

import pytest

from douyin_content_assistant.core.config import TriggerLevel, TriggerSettings
from douyin_content_assistant.triggers.rules import TriggerRules


def default_rules() -> TriggerRules:
    return TriggerRules.from_settings(TriggerSettings())


def test_default_levels_map_prefixes():
    rules = default_rules()
    assert rules.evaluate("bc 留着以后看").level == "save"
    assert rules.evaluate("jx 这个讲得好").level == "parse"
    assert rules.evaluate("zl 提炼方法论").level == "distill"
    assert rules.evaluate("解析 一下").level == "parse"
    assert rules.favorite_level == "parse"


def test_prefix_text_after_prefix_is_the_prompt_and_case_insensitive():
    rules = default_rules()
    intent = rules.evaluate("  JX 帮我总结三个要点 ")
    assert intent.matched and intent.level == "parse" and intent.prompt == "帮我总结三个要点"
    alone = rules.evaluate("jx")
    assert alone.matched and alone.prompt == ""


def test_ascii_prefix_needs_a_boundary():
    """`bc` 不能命中 `bcc`，`T` 不能命中 `Thanks`；但 `jx帮我总结` 这种紧跟汉字的写法要放行。"""
    rules = TriggerRules([("bc", "save", ""), ("T", "parse", ""), ("jx", "parse", "")])
    assert not rules.evaluate("bcc everyone").matched
    assert not rules.evaluate("Thanks for the video").matched
    assert not rules.evaluate("jx2 something").matched
    assert rules.evaluate("jx帮我总结").matched
    assert rules.evaluate("jx:帮我总结").matched
    assert rules.evaluate("jx，帮我总结").matched


def test_plain_comment_and_blank_do_not_match():
    rules = default_rules()
    assert not rules.evaluate("普通评论不触发").matched
    assert not rules.evaluate("").matched
    assert rules.evaluate("").level == "parse"  # 未命中时给出收藏层级


def test_longest_prefix_wins():
    rules = TriggerRules([("jx", "parse", ""), ("jx2", "distill", "")])
    assert rules.evaluate("jx2 这是自定义前缀").level == "distill"


def test_settings_validate_prefixes():
    with pytest.raises(ValueError):
        TriggerSettings(levels=[TriggerLevel(prefix="bc", level="save"), TriggerLevel(prefix="BC", level="parse")])
    with pytest.raises(ValueError):
        TriggerSettings(levels=[])
    with pytest.raises(ValueError):
        TriggerLevel(prefix="has space", level="save")
    with pytest.raises(ValueError):
        TriggerLevel(prefix="   ", level="save")
    assert TriggerLevel(prefix="save", level="save").label == "保存"


def test_custom_levels_and_favorite_level():
    settings = TriggerSettings(
        levels=[TriggerLevel(prefix="存", level="save"), TriggerLevel(prefix="蒸", level="distill")],
        favorite_level="distill",
    )
    rules = TriggerRules.from_settings(settings)
    assert rules.evaluate("存一下").level == "save"
    assert rules.evaluate("蒸 发挥一下").level == "distill"
    assert not rules.evaluate("jx 总结").matched
    assert rules.favorite_level == "distill"
