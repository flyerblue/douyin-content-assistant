"""触发检测：按来源采集、评论规则过滤、唯一键去重、CLI 失败隔离。"""

import subprocess

from douyin_content_assistant.core.config import TriggerSettings
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError, python_runner
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.triggers.detector import (
    SOURCE_COMMENT,
    SOURCE_FAVORITE,
    TriggerCandidate,
    TriggerDetector,
)

from .conftest import fixture_responses, load_fixture


def make_detector(db, responses=None) -> tuple[TriggerDetector, DouyinCli]:
    cli = DouyinCli("fake-cli", runner=python_runner(responses or fixture_responses()))
    return TriggerDetector(cli, db), cli


def test_collect_favorites_only_by_default(db):
    detector, cli = make_detector(db)
    result = detector.collect(TriggerSettings())
    assert len(result.candidates) == 3
    assert {c.source for c in result.candidates} == {SOURCE_FAVORITE}
    assert result.candidates[0].video.author_name == "示例作者0"
    assert result.errors == {}
    # 默认不开点赞与评论：不应调用那两个命令
    assert all("likes" not in call and "history" not in call for call in cli._runner.calls)


def test_collect_comments_applies_rules(db):
    detector, _ = make_detector(db)
    settings = TriggerSettings(favorite=False, comment=True)
    result = detector.collect(settings)
    sources = [c.source for c in result.candidates]
    assert sources == [SOURCE_COMMENT, SOURCE_COMMENT]
    prompts = [c.prompt for c in result.candidates]
    assert prompts == ["", "帮我总结三个要点"]
    assert result.candidates[1].comment_cid


def test_register_is_idempotent(db):
    detector, _ = make_detector(db)
    candidates = [
        TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="1"), occurred_at=1),
        TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="1"), occurred_at=2),
        TriggerCandidate(SOURCE_COMMENT, VideoRef(video_id="1"), comment_cid="c1", occurred_at=3),
    ]
    first = detector.register(candidates)
    assert [e.video_id for e in first] == ["1", "1"]
    assert first[0].id != first[1].id
    assert detector.register(candidates) == []


def test_cli_failure_is_recorded_per_source(db):
    responses = fixture_responses()
    responses["user favorites"] = DouyinCliError("API", "登录失效")
    responses["user likes"] = load_fixture("likes")
    detector, _ = make_detector(db, responses)
    result = detector.collect(TriggerSettings(favorite=True, like=True))
    assert result.errors == {SOURCE_FAVORITE: "[API] 登录失效"}
    assert {c.source for c in result.candidates} == {"like"}


def test_real_runner_exception_becomes_error(db):
    def boom(argv):
        raise subprocess.TimeoutExpired(argv, 1)

    cli = DouyinCli("x", runner=boom)
    detector = TriggerDetector(cli, db)
    result = detector.collect(TriggerSettings())
    assert "TIMEOUT" in result.errors[SOURCE_FAVORITE]
