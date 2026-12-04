"""解析层：真实返回结构（脱敏夹具）→ 规范模型。"""

import pytest

from douyin_content_assistant.douyin.parsers import (
    DouyinPayloadError,
    parse_comment_history,
    parse_engagement_list,
    parse_video_get,
    parse_video_text,
)

from .conftest import load_fixture


def test_parse_favorites_maps_fields():
    items = parse_engagement_list(load_fixture("favorites"))
    assert len(items) == 3
    first = items[0]
    assert first.video.video_id == "7714745161825226019"
    assert first.video.title == "不买房结不了婚——我该怎么办？"
    assert first.video.author_name == "示例作者0"
    assert first.video.author_unique_id == "demo0"
    assert first.video.share_url == "https://www.iesdouyin.com/share/video/7714745161825226019/"
    assert first.video.cover_url == "https://example.com/cover.jpg"
    assert first.video.published_at == 1796263200
    assert first.video.stats["digg"] == 411
    assert first.collected is True
    assert first.digged is True


def test_parse_likes_accepts_aweme_list_key():
    items = parse_engagement_list(load_fixture("likes"))
    assert len(items) >= 1
    assert items[0].video.video_id


def test_parse_comment_history():
    comments = parse_comment_history(load_fixture("history_comment"))
    assert [c.text for c in comments] == ["解析 这个讲得很清楚", "jx 帮我总结三个要点", "普通评论不触发"]
    assert all(c.video_id for c in comments)
    assert comments[0].created_at > 0


def test_parse_video_text_and_get():
    assert parse_video_text(load_fixture("video_text")).startswith("世界想象史")
    video = parse_video_get(load_fixture("video_get"), "7714745161825226019")
    assert video is not None
    assert video.author_name == "示例作者0"
    assert parse_video_get(load_fixture("video_get"), "999") is None


def test_parse_rejects_item_without_id():
    with pytest.raises(DouyinPayloadError):
        parse_engagement_list({"data": {"data": {"Items": [{"ItemInfo": {"BaseInfo": {}}}]}}})


def test_parse_tolerates_empty_payload():
    assert parse_engagement_list({"ok": True, "data": {"data": {}}}) == []
    assert parse_comment_history({"ok": True}) == []
    assert parse_video_text({"ok": True}) == ""
