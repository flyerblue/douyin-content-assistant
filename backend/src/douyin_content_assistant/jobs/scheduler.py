"""调度线程：按设置间隔轮询触发源，把新事件预建为资产并排入任务队列。

`poll_once` 由线程和 API（"立即检查"）共用，用锁保证同一时刻只有一次轮询在跑。
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable

from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.triggers.detector import TriggerDetector, TriggerEvent, list_events


def _now_ms() -> int:
    return int(time.time() * 1000)


class PollBusy(RuntimeError):
    pass


class Scheduler(threading.Thread):
    def __init__(
        self,
        db: Database,
        detector: TriggerDetector,
        assets: AssetRepository,
        settings: SettingsStore,
        clock: Callable[[], int] = _now_ms,
        startup_delay_s: float = 3.0,
    ):
        super().__init__(name="dca-scheduler", daemon=True)
        self.db = db
        self.detector = detector
        self.assets = assets
        self.settings = settings
        self.clock = clock
        self.startup_delay_s = startup_delay_s
        self._stop_event = threading.Event()
        self._poll_lock = threading.Lock()
        self.next_poll_at: int | None = None
        self.last_error: str = ""

    # ---- 线程 ----

    def stop(self) -> None:
        self._stop_event.set()

    def is_running(self) -> bool:
        return self.is_alive() and not self._stop_event.is_set()

    def run(self) -> None:  # noqa: D401 - 线程入口
        if self.settings.get().poll_on_startup:
            self._stop_event.wait(self.startup_delay_s)
            if self._stop_event.is_set():
                return
            self._safe_poll()
        while not self._stop_event.is_set():
            interval = max(0.5, float(self.settings.get().poll_interval_minutes)) * 60
            self.next_poll_at = self.clock() + int(interval * 1000)
            if self._stop_event.wait(interval):
                break
            self._safe_poll()

    def _safe_poll(self) -> None:
        try:
            self.poll_once()
        except PollBusy:
            pass
        except Exception as exc:  # 调度不能因为一次异常停掉
            self.last_error = str(exc)

    # ---- 轮询 ----

    def poll_once(self) -> dict:
        """同步执行一次轮询，返回 runs 表里的记录。已有轮询在跑时抛 PollBusy。"""
        if not self._poll_lock.acquire(blocking=False):
            raise PollBusy("已有一次检查在进行中")
        try:
            return self._poll_locked()
        finally:
            self._poll_lock.release()

    def _poll_locked(self) -> dict:
        settings = self.settings.get()
        started = self.clock()
        with self.db.transaction() as conn:
            cur = conn.execute("INSERT INTO runs (started_at, status) VALUES (?, 'running')", (started,))
            run_id = int(cur.lastrowid)
        status, found, created, message = "ok", 0, 0, ""
        try:
            # 上次轮询若在"登记事件"与"入队"之间中断，这些事件会占着唯一键再也不会被采集到；先补入队
            self.enqueue_pending(started)
            collected = self.detector.collect(settings.triggers)
            events = self.detector.register(collected.candidates)
            found = len(collected.candidates)
            videos = {(c.source, c.video.video_id, c.comment_cid): c.video for c in collected.candidates}
            for event in events:
                video = videos.get((event.source, event.video_id, event.comment_cid)) or VideoRef(
                    video_id=event.video_id
                )
                self.enqueue(event, video, started)
                created += 1
            triggers = settings.triggers
            enabled = sum(1 for flag in (triggers.favorite, triggers.like, triggers.comment) if flag)
            if collected.errors and len(collected.errors) >= max(enabled, 1):
                status = "failed"
            elif collected.errors:
                status = "partial"
            message = f"扫描到 {found} 条，新入库 {created} 条"
            if collected.errors:
                message += "；失败：" + "；".join(f"{k}: {v}" for k, v in collected.errors.items())
        except Exception as exc:
            status, message = "failed", f"轮询异常：{exc}"
        finished = self.clock()
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE runs SET finished_at = ?, status = ?, found = ?, created = ?, message = ?
                   WHERE id = ?""",
                (finished, status, found, created, message, run_id),
            )
        return {"id": run_id, "started_at": started, "finished_at": finished, "status": status,
                "found": found, "created": created, "message": message}

    def enqueue_pending(self, ts: int) -> int:
        """把 processed_at 为空的事件补入队（进程重启 / 上次轮询中途失败的遗留）。"""
        conn = self.db.read()
        try:
            rows = conn.execute(
                """SELECT id, source, video_id, comment_cid, comment_text, prompt, level, occurred_at
                   FROM trigger_events WHERE processed_at IS NULL ORDER BY id"""
            ).fetchall()
        finally:
            conn.close()
        count = 0
        for row in rows:
            event = TriggerEvent(**dict(row))
            asset = self.assets.get_by_video_id(event.video_id)
            video = VideoRef(video_id=event.video_id, title=asset.title if asset else "")
            self.enqueue(event, video, ts)
            count += 1
        return count

    def enqueue(self, event: TriggerEvent, video: VideoRef, ts: int) -> int:
        """预建资产（占位，管线会补全）并排入任务，同时把事件标记为已处理。"""
        if not video.title:
            video = VideoRef(video_id=video.video_id, title=f"评论触发 · {video.video_id}")
        asset, created = self.assets.upsert_from_video(video, event.source, level=event.level)
        params_json = json.dumps(
            {
                "event_id": event.id,
                "prompt": event.prompt,
                "level": event.level,
                "new_asset": created,  # 管线里再 upsert 时 created 必为 False，通知只能靠这里
            },
            ensure_ascii=False,
        )
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO jobs (kind, asset_id, status, created_at, params_json)
                   VALUES ('pipeline', ?, 'queued', ?, ?)""",
                (asset.id, ts, params_json),
            )
            job_id = int(cur.lastrowid)
            conn.execute(
                "UPDATE trigger_events SET processed_at = ?, job_id = ? WHERE id = ?",
                (ts, job_id, event.id),
            )
        return job_id


def list_runs(db: Database, limit: int = 50) -> list[dict]:
    conn = db.read()
    try:
        rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


__all__ = ["PollBusy", "Scheduler", "list_events", "list_runs"]
