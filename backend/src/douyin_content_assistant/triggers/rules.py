"""评论触发规则。

用户约定：评论以 `解析` / `jx` / 自定义前缀开头即触发；`jx <提示词>` 把提示词连同视频内容送 agent。
前缀匹配只看去首尾空白后的开头，ASCII 前缀不区分大小写；多个前缀同时命中时取最长的前缀，
避免 `jx` 抢在 `jx2` 这类自定义前缀前面。
"""

from __future__ import annotations

from dataclasses import dataclass

from douyin_content_assistant.core.config import TriggerSettings


@dataclass(frozen=True)
class CommentIntent:
    matched: bool
    is_agent: bool = False
    prompt: str = ""
    prefix: str = ""


def _starts_with(text: str, prefix: str) -> bool:
    if prefix.isascii():
        return text.lower().startswith(prefix.lower())
    return text.startswith(prefix)


class TriggerRules:
    def __init__(self, prefixes: list[str], agent_prefix: str):
        self.prefixes = sorted({p for p in prefixes if p}, key=len, reverse=True)
        self.agent_prefix = agent_prefix.strip()

    @classmethod
    def from_settings(cls, settings: TriggerSettings) -> TriggerRules:
        return cls(settings.comment_prefixes, settings.agent_prefix)

    def evaluate(self, text: str) -> CommentIntent:
        stripped = (text or "").strip()
        if not stripped:
            return CommentIntent(matched=False)
        for prefix in self.prefixes:
            if not _starts_with(stripped, prefix):
                continue
            rest = stripped[len(prefix) :].strip()
            is_agent_prefix = bool(self.agent_prefix) and prefix.lower() == self.agent_prefix.lower()
            if is_agent_prefix:
                return CommentIntent(matched=True, is_agent=bool(rest), prompt=rest, prefix=prefix)
            return CommentIntent(matched=True, prefix=prefix)
        return CommentIntent(matched=False)
