"""触发检测：从收藏 / 喜欢 / 评论历史里找出"新事件"并以唯一键去重。

不负责取转写或建资产——那是管线与调度器的事。CLI 失败按来源分别记录，不拖垮其它来源。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from douyin_content_assistant.core.config import TriggerSettings
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.triggers.rules import TriggerRules

SOURCE_FAVORITE = "favorite"
SOURCE_LIKE = "like"
SOURCE_COMMENT = "comment"


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True)
class TriggerCandidate:
    source: str
    video: VideoRef
    comment_cid: str = ""
    comment_text: str = ""
    prompt: str = ""
    occurred_at: int = 0  # 毫秒


@dataclass(frozen=True)
class TriggerEvent:
    id: int
    source: str
    video_id: str
    comment_cid: str
    comment_text: str
    prompt: str
    occurred_at: int
    processed_at: int | None = None
    job_id: int | None = None


@dataclass
class CollectResult:
    candidates: list[TriggerCandidate] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


class TriggerDetector:
    def __init__(self, cli: DouyinCli, db: Database, clock=now_ms):
        self.cli = cli
        self.db = db
        self.clock = clock

    def collect(self, settings: TriggerSettings) -> CollectResult:
        result = CollectResult()
        rules = TriggerRules.from_settings(settings)
        ts = self.clock()
        size = settings.poll_page_size
        if settings.favorite:
            self._collect_list(SOURCE_FAVORITE, size, ts, result)
        if settings.like:
            self._collect_list(SOURCE_LIKE, size, ts, result)
        if settings.comment:
            self._collect_comments(settings, rules, ts, result)
        return result

    def _collect_list(
        self, source: str, size: int, ts: int, result: CollectResult
    ):
        try:
            items = self.cli.favorites(size) if source == SOURCE_FAVORITE else self.cli.likes(size)
        except DouyinCliError as exc:
            result.errors[source] = str(exc)
            return
        for item in items:
            if item.video.video_id:
                result.candidates.append(TriggerCandidate(source=source, video=item.video, occurred_at=ts))

    def _collect_comments(
        self, settings: TriggerSettings, rules: TriggerRules, ts: int, result: CollectResult
    ):
        lookback = settings.comment_lookback_hours * 3600
        end_sec = ts // 1000
        size = settings.poll_page_size
        try:
            comments = self.cli.comments(end_sec - lookback, end_sec, count=size)
        except DouyinCliError as exc:
            result.errors[SOURCE_COMMENT] = str(exc)
            return
        for comment in comments:
            if not comment.video_id:
                continue
            intent = rules.evaluate(comment.text)
            if not intent.matched:
                continue
            result.candidates.append(
                TriggerCandidate(
                    source=SOURCE_COMMENT,
                    video=VideoRef(video_id=comment.video_id),
                    comment_cid=comment.cid,
                    comment_text=comment.text,
                    prompt=intent.prompt if intent.is_agent else "",
                    occurred_at=ts,
                )
            )

    def register(self, candidates: list[TriggerCandidate]) -> list[TriggerEvent]:
        """按 (source, video_id, comment_cid) 去重写入，只返回本次新插入的事件。"""
        events: list[TriggerEvent] = []
        with self.db.transaction() as conn:
            for cand in candidates:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO trigger_events
                       (source, video_id, comment_cid, comment_text, prompt, occurred_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        cand.source,
                        cand.video.video_id,
                        cand.comment_cid,
                        cand.comment_text,
                        cand.prompt,
                        cand.occurred_at,
                    ),
                )
                if cur.rowcount != 1:
                    continue
                events.append(
                    TriggerEvent(
                        id=int(cur.lastrowid),
                        source=cand.source,
                        video_id=cand.video.video_id,
                        comment_cid=cand.comment_cid,
                        comment_text=cand.comment_text,
                        prompt=cand.prompt,
                        occurred_at=cand.occurred_at,
                    )
                )
        return events

    @staticmethod
    def mark_processed(db: Database, event_id: int, job_id: int | None, ts: int) -> None:
        with db.transaction() as conn:
            conn.execute(
                "UPDATE trigger_events SET processed_at = ?, job_id = ? WHERE id = ?",
                (ts, job_id, event_id),
            )


def list_events(db: Database, limit: int = 100) -> list[TriggerEvent]:
    conn = db.read()
    try:
        rows = conn.execute(
            """SELECT id, source, video_id, comment_cid, comment_text, prompt, occurred_at,
                      processed_at, job_id
               FROM trigger_events ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [TriggerEvent(**dict(row)) for row in rows]
