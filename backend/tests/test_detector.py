"""触发检测：按来源采集、评论规则过滤、唯一键去重、CLI 失败隔离。"""

import subprocess

from douyin_content_assistant.core.config import TriggerSettings
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError, python_runner
from douyin_content_assistant.douyin.parsers import DouyinPayloadError, VideoRef
from douyin_content_assistant.triggers.detector import (
    MAX_PROMPT_CHARS,
    SOURCE_COMMENT,
    SOURCE_FAVORITE,
    TriggerCandidate,
    TriggerDetector,
)

from .conftest import fixture_responses


def make_detector(db, responses=None) -> tuple[TriggerDetector, DouyinCli]:
    cli = DouyinCli("fake-cli", runner=python_runner(responses or fixture_responses()))
    return TriggerDetector(cli, db), cli


def test_collect_favorites_only_by_default_with_favorite_level(db):
    detector, cli = make_detector(db)
    result = detector.collect(TriggerSettings())
    assert len(result.candidates) == 3
    assert {c.source for c in result.candidates} == {SOURCE_FAVORITE}
    assert {c.level for c in result.candidates} == {"parse"}
    assert result.candidates[0].video.author_name == "示例作者0"
    assert result.errors == {}
    assert all("likes" not in call and "history" not in call for call in cli._runner.calls)


def test_like_level_is_independent(db):
    detector, _ = make_detector(db)
    result = detector.collect(TriggerSettings(favorite=False, like=True, like_level="save"))
    assert {c.level for c in result.candidates} == {"save"}


def test_collect_comments_applies_levels(db):
    detector, _ = make_detector(db)
    result = detector.collect(TriggerSettings(favorite=False, comment=True))
    # 夹具评论：bc #方法论 存一下 / jx 帮我总结三个要点 / zl 提炼方法论
    assert [(c.level, c.prompt) for c in result.candidates] == [
        ("save", "#方法论 存一下"),
        ("parse", "帮我总结三个要点"),
        ("distill", "提炼方法论"),
    ]
    assert all(c.source == SOURCE_COMMENT for c in result.candidates)


def test_prompt_is_capped(db):
    detector, _ = make_detector(db)
    long_text = "jx " + "很" * (MAX_PROMPT_CHARS + 50)
    responses = fixture_responses()
    responses["history comment"] = {
        "ok": True,
        "data": {"data": {"comments": [{"cid": "1", "text": long_text, "aweme_id": "9", "create_time": 1}]}},
    }
    detector, _ = make_detector(db, responses)
    result = detector.collect(TriggerSettings(favorite=False, comment=True))
    assert len(result.candidates[0].prompt) == MAX_PROMPT_CHARS


def test_register_is_idempotent(db):
    detector, _ = make_detector(db)
    candidates = [
        TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="1"), level="save", occurred_at=1),
        TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="1"), level="save", occurred_at=2),
        TriggerCandidate(SOURCE_COMMENT, VideoRef(video_id="1"), comment_cid="c1", level="distill", occurred_at=3),
    ]
    first = detector.register(candidates)
    assert [(e.video_id, e.level) for e in first] == [("1", "save"), ("1", "distill")]
    assert detector.register(candidates) == []


def test_cli_failure_is_recorded_per_source(db):
    responses = fixture_responses()
    responses["user favorites"] = DouyinCliError("API", "登录失效")
    detector, _ = make_detector(db, responses)
    result = detector.collect(TriggerSettings(favorite=True, like=True))
    assert result.errors == {SOURCE_FAVORITE: "[API] 登录失效"}
    assert {c.source for c in result.candidates} == {"like"}


def test_malformed_list_payload_is_recorded_not_raised(db):
    responses = fixture_responses()
    responses["user favorites"] = {"ok": True, "data": {"data": {"Items": "not-a-list"}}}
    detector, _ = make_detector(db, responses)
    result = detector.collect(TriggerSettings())
    assert SOURCE_FAVORITE in result.errors


def test_real_runner_exception_becomes_error(db):
    def boom(argv):
        raise subprocess.TimeoutExpired(argv, 1)

    detector = TriggerDetector(DouyinCli("x", runner=boom), db)
    result = detector.collect(TriggerSettings())
    assert "TIMEOUT" in result.errors[SOURCE_FAVORITE]


def test_events_carry_asset_id_after_join(db):
    detector, _ = make_detector(db)
    candidates = [TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="1"), level="parse", occurred_at=1)]
    detector.register(candidates)
    from douyin_content_assistant.assets.repository import AssetRepository
    from douyin_content_assistant.triggers.detector import list_events

    AssetRepository(db).upsert_from_video(VideoRef(video_id="1"), "favorite", level="parse")
    events = list_events(db)
    assert events[0].asset_id is not None and events[0].level == "parse"
    assert DouyinPayloadError is not None
