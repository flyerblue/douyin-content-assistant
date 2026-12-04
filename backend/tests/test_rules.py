"""评论触发规则。"""

import pytest

from douyin_content_assistant.core.config import TriggerSettings
from douyin_content_assistant.triggers.rules import TriggerRules


def test_parse_prefix_matches_without_agent():
    rules = TriggerRules(["解析", "jx", "T"], "jx")
    intent = rules.evaluate("  解析 这个讲得好 ")
    assert intent.matched and not intent.is_agent and intent.prefix == "解析"


def test_jx_with_prompt_becomes_agent_task():
    rules = TriggerRules(["解析", "jx", "T"], "jx")
    intent = rules.evaluate("jx 帮我总结三个要点")
    assert intent.matched and intent.is_agent
    assert intent.prompt == "帮我总结三个要点"


def test_jx_alone_is_plain_parse_and_ascii_is_case_insensitive():
    rules = TriggerRules(["解析", "jx", "T"], "jx")
    alone = rules.evaluate("jx")
    assert alone.matched and not alone.is_agent
    upper = rules.evaluate("JX 总结一下")
    assert upper.is_agent and upper.prompt == "总结一下"


def test_t_prefix_matches():
    rules = TriggerRules(["解析", "jx", "T"], "jx")
    assert rules.evaluate("T 这个视频里的模型叫什么").matched


def test_plain_comment_does_not_match():
    rules = TriggerRules(["解析", "jx", "T"], "jx")
    assert not rules.evaluate("普通评论不触发").matched
    assert not rules.evaluate("").matched


def test_longest_prefix_wins_over_agent_prefix():
    rules = TriggerRules(["jx", "jx2"], "jx")
    intent = rules.evaluate("jx2 这是自定义前缀")
    assert intent.prefix == "jx2" and not intent.is_agent


def test_settings_normalizes_prefixes():
    settings = TriggerSettings(comment_prefixes=[" jx ", "", "解析", "jx"])
    assert settings.comment_prefixes == ["jx", "解析"]
    rules = TriggerRules.from_settings(settings)
    assert rules.evaluate("jx 总结").is_agent


@pytest.mark.parametrize("bad", [[], ["   "]])
def test_no_prefixes_never_matches(bad):
    settings = TriggerSettings(comment_prefixes=bad)
    assert not TriggerRules.from_settings(settings).evaluate("解析 一下").matched
