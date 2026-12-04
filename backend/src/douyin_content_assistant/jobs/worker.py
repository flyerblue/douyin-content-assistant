"""任务执行线程：串行领取 queued 任务交给处理器，记录完成 / 失败。

串行是有意为之：CLI 调用带设备通参，agent 蒸馏动辄几分钟，并行只会互相拖慢并放大限流风险。
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable

from douyin_content_assistant.core.db import Database
from douyin_content_assistant.pipeline.runner import JobRecord


def _now_ms() -> int:
    return int(time.time() * 1000)


class Worker(threading.Thread):
    def __init__(self, db: Database, handler: Callable[[JobRecord], None], idle_sleep: float = 0.5):
        super().__init__(name="dca-worker", daemon=True)
        self.db = db
        self.handler = handler
        self.idle_sleep = idle_sleep
        self._stop_event = threading.Event()
        self.processed = 0

    def stop(self) -> None:
        self._stop_event.set()

    def is_running(self) -> bool:
        return self.is_alive() and not self._stop_event.is_set()

    def run(self) -> None:  # noqa: D401 - 线程入口
        while not self._stop_event.is_set():
            try:
                job = self.claim()
                if job is None:
                    self._stop_event.wait(self.idle_sleep)
                    continue
                self.processed += 1
                try:
                    self.handler(job)
                except Exception as exc:  # 任务失败只影响自己，线程必须活着
                    self.finish(job.id, "failed", str(exc))
                else:
                    self.finish(job.id, "done", "")
            except Exception as exc:  # 领取 / 收尾自身出错（坏 JSON、锁）：退避后继续，别让队列停摆
                print(f"[dca-worker] 轮询异常，1 秒后继续：{exc}", file=sys.stderr)
                self._stop_event.wait(1.0)

    def claim(self) -> JobRecord | None:
        """原子领取最早的 queued 任务：同一事务内读取并置为 running。"""
        with self.db.transaction() as conn:
            row = conn.execute(
                "SELECT id, kind, asset_id, params_json FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE jobs SET status = 'running', started_at = ? WHERE id = ?",
                (_now_ms(), row["id"]),
            )
            return JobRecord(
                id=int(row["id"]),
                kind=row["kind"],
                asset_id=row["asset_id"],
                params=json.loads(row["params_json"] or "{}"),
            )

    def finish(self, job_id: int, status: str, error: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE jobs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
                (status, _now_ms(), error, job_id),
            )
