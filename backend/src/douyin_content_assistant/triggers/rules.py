"""评论触发规则：前缀 → 处理层级 + 提示词。

用户约定（默认）：`bc` 保存、`jx` 解析、`zl` 蒸馏，前缀后面跟的文本作为提示词。
前缀匹配只看去首尾空白后的开头，ASCII 前缀不区分大小写；多个前缀同时命中时取最长的，
避免 `jx` 抢在 `jx2` 这类自定义前缀前面。前缀与层级的映射来自设置，可任意增删。
"""

from __future__ import annotations

from dataclasses import dataclass

from douyin_content_assistant.core.config import LEVEL_LABELS, TriggerSettings


@dataclass(frozen=True)
class CommentIntent:
    matched: bool
    level: str = "parse"
    prompt: str = ""
    prefix: str = ""


_SEPARATORS = set(":：,，-—·;；.。!！?？")


def _starts_with(text: str, prefix: str) -> bool:
    """ASCII 前缀不区分大小写，且后面必须紧跟结尾 / 空白 / 分隔标点 / 非 ASCII 字符。

    否则 `bc` 会命中 `bcc`、`T` 会命中 `Thanks`；中文评论里 `jx帮我总结` 这种紧跟汉字的写法则要放行。
    """
    if not prefix.isascii():
        return text.startswith(prefix)
    if not text.lower().startswith(prefix.lower()):
        return False
    rest = text[len(prefix) :]
    if not rest:
        return True
    head = rest[0]
    return head.isspace() or not head.isascii() or head in _SEPARATORS or not head.isalnum()


class TriggerRules:
    def __init__(self, levels: list[tuple[str, str, str]], favorite_level: str = "parse"):
        unique = {(p, lv, lb) for p, lv, lb in levels if p}
        self.levels = sorted(unique, key=lambda item: len(item[0]), reverse=True)
        self.favorite_level = favorite_level

    @classmethod
    def from_settings(cls, settings: TriggerSettings) -> TriggerRules:
        return cls(settings.rules(), settings.favorite_level)

    def evaluate(self, text: str) -> CommentIntent:
        stripped = (text or "").strip()
        if not stripped:
            return CommentIntent(matched=False, level=self.favorite_level)
        for prefix, level, _label in self.levels:
            if not _starts_with(stripped, prefix):
                continue
            rest = stripped[len(prefix) :].strip()
            return CommentIntent(matched=True, level=level, prompt=rest, prefix=prefix)
        return CommentIntent(matched=False, level=self.favorite_level)


def level_label(level: str) -> str:
    return LEVEL_LABELS.get(level, level)
