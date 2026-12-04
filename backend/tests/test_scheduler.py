"""调度器 poll_once：新事件 → 预建资产 + 排队任务；重复轮询幂等；CLI 失败记入运行记录。"""

import json

from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError, python_runner
from douyin_content_assistant.jobs.scheduler import Scheduler, list_runs
from douyin_content_assistant.triggers.detector import TriggerDetector, list_events

from .conftest import fixture_responses


def make_scheduler(db: Database, data_dir, responses=None) -> tuple[Scheduler, SettingsStore]:
    cli = DouyinCli("fake-cli", runner=python_runner(responses or fixture_responses()))
    store = SettingsStore(data_dir)
    scheduler = Scheduler(db, TriggerDetector(cli, db), AssetRepository(db), store)
    return scheduler, store


def test_poll_once_creates_assets_events_and_jobs(db, data_dir):
    scheduler, _ = make_scheduler(db, data_dir)
    run = scheduler.poll_once()
    assert run["status"] == "ok" and run["found"] == 3 and run["created"] == 3
    assert run["message"] == "扫描到 3 条，新入库 3 条"
    assert run["finished_at"] >= run["started_at"]
    assert len(list_events(db)) == 3
    assert db.scalar("SELECT COUNT(*) FROM jobs WHERE status = 'queued'") == 3
    assert db.scalar("SELECT COUNT(*) FROM assets") == 3
    assert list_runs(db)[0]["id"] == run["id"]


def test_second_poll_is_idempotent(db, data_dir):
    scheduler, _ = make_scheduler(db, data_dir)
    scheduler.poll_once()
    run = scheduler.poll_once()
    assert run["created"] == 0 and run["found"] == 3
    assert db.scalar("SELECT COUNT(*) FROM jobs") == 3


def test_cli_failure_marks_run_failed(db, data_dir):
    responses = fixture_responses()
    responses["user favorites"] = DouyinCliError("API", "登录态失效")
    scheduler, _ = make_scheduler(db, data_dir, responses)
    run = scheduler.poll_once()
    assert run["status"] == "failed" and "登录态失效" in run["message"]
    assert db.scalar("SELECT COUNT(*) FROM jobs") == 0


def test_partial_failure_when_one_source_works(db, data_dir):
    responses = fixture_responses()
    responses["user favorites"] = DouyinCliError("API", "x")
    scheduler, store = make_scheduler(db, data_dir, responses)
    store.update({"triggers": {"like": True}})
    run = scheduler.poll_once()
    assert run["status"] == "partial" and run["created"] >= 1


def test_comment_trigger_precreates_placeholder_asset(db, data_dir):
    scheduler, store = make_scheduler(db, data_dir)
    store.update({"triggers": {"favorite": False, "comment": True}})
    run = scheduler.poll_once()
    assert run["created"] == 3
    titles = [r[0] for r in db.read().execute("SELECT title FROM assets").fetchall()]
    assert all(t.startswith("评论触发 · ") for t in titles)
    events = list_events(db)
    assert {e.level for e in events} == {"save", "parse", "distill"}
    assert all(e.processed_at and e.job_id for e in events)
    # 任务参数里记着"是否新资产"，管线靠它决定要不要发通知
    params = [json.loads(r[0]) for r in db.read().execute("SELECT params_json FROM jobs").fetchall()]
    assert all(p["new_asset"] is True for p in params)
