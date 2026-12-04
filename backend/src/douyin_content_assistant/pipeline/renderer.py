"""资产 → Markdown（带 frontmatter，可直接放进 Obsidian 库）。"""

from __future__ import annotations

from datetime import UTC, datetime

from douyin_content_assistant.assets.repository import Asset


def _yaml(value: object) -> str:
    """JSON 字符串就是合法的 YAML 流式标量，省得自己处理引号转义。"""
    import json

    return json.dumps(value, ensure_ascii=False)


def _iso_ms(ms: int | None) -> str:
    if not ms:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=UTC).astimezone().isoformat(timespec="seconds")


def _iso_s(s: int | None) -> str:
    if not s:
        return ""
    return datetime.fromtimestamp(s, tz=UTC).astimezone().isoformat(timespec="seconds")


def _count_line(asset: Asset) -> str:
    parts = [f"作者：{asset.author_name or '未知'}"]
    if asset.published_at:
        parts.append(f"发布：{_iso_s(asset.published_at)}")
    stats = asset.stats or {}
    numbers = [
        f"{label} {stats[key]}"
        for key, label in (("digg", "赞"), ("comment", "评论"), ("collect", "收藏"), ("share", "分享"))
        if key in stats
    ]
    if numbers:
        parts.append(" · ".join(numbers))
    return " · ".join(parts)


def render_markdown(asset: Asset, notes: str | None = None) -> str:
    """notes 传空串表示清空笔记；传 None 沿用资产现有笔记。"""
    body_notes = asset.notes if notes is None else notes
    transcript = (asset.transcript or "").strip()
    lines = [
        "---",
        f"title: {_yaml(asset.title)}",
        f"video_id: {_yaml(asset.video_id)}",
        f"source: {_yaml(asset.source)}",
        f"author: {_yaml(asset.author_name)}",
        f"author_id: {_yaml(asset.author_unique_id)}",
        f"published: {_yaml(_iso_s(asset.published_at))}",
        f"captured: {_yaml(_iso_ms(asset.captured_at))}",
        f"kind: {_yaml(asset.content_kind)}",
        f"status: {_yaml(asset.status)}",
        f"tags: {_yaml(asset.tags)}",
        f"share_url: {_yaml(asset.share_url)}",
        f"stats: {_yaml(asset.stats or {})}",
        "---",
        "",
        f"# {asset.title or asset.video_id}",
        "",
        f"> {_count_line(asset)}",
        "",
        "## 转写",
        "",
        transcript or "（未取到转写文本）",
        "",
        "## 笔记",
        "",
        body_notes.strip() or "",
        "",
        "## 来源",
        "",
        f"- 抖音作品 `{asset.video_id}`",
        f"- 分享页：{asset.share_url or '（无）'}",
        "",
    ]
    return "\n".join(lines)
