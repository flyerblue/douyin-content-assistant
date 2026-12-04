"""Worker + 管线端到端：触发事件 → 转写 → 分类 → Markdown → 蒸馏 → 资产入库。"""

import time
from pathlib import Path

from douyin_content_assistant.agents.runner import FakeAgent
from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError, python_runner
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.jobs.scheduler import Scheduler
from douyin_content_assistant.jobs.worker import Worker
from douyin_content_assistant.main import _make_handler
from douyin_content_assistant.notify.wecom import DynamicNotifier
from douyin_content_assistant.pipeline.runner import PipelineRunner
from douyin_content_assistant.triggers.detector import (
    SOURCE_COMMENT,
    SOURCE_FAVORITE,
    TriggerCandidate,
    TriggerDetector,
    list_events,
)

from .conftest import fixture_responses

VISUAL_TEXT = "舞蹈片段\n画面中舞者随音乐起舞。\nhttps://example.com/k.jpg\n镜头切换。\n"


class Harness:
    """把真实模块按生产装配方式拼起来，只替换 CLI 与 agent。"""

    def __init__(self, db: Database, data_dir: Path, responses=None, agent=None, skill_text="# 仓颉 skill 说明"):
        self.db = db
        self.data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self.store = SettingsStore(data_dir)
        self.cli = DouyinCli("fake-cli", runner=python_runner(responses or fixture_responses()))
        self.assets = AssetRepository(db)
        self.agent = agent or FakeAgent("# 蒸馏结果\n\n- 要点一")
        self.pipeline = PipelineRunner(
            db, self.assets, self.cli, self.agent, DynamicNotifier(self.store), self.store, data_dir,
            skill_loader=lambda path: skill_text,
        )
        self.scheduler = Scheduler(db, TriggerDetector(self.cli, db), self.assets, self.store)
        self.worker = Worker(db, _make_handler(self.pipeline), idle_sleep=0.05)

    def enqueue(self, candidate: TriggerCandidate) -> int:
        detector = self.scheduler.detector
        events = detector.register([candidate])
        return self.scheduler.enqueue(events[0], candidate.video, 1000)

    def run_until_finished(self, job_id: int, timeout: float = 10.0) -> dict:
        self.worker = Worker(self.db, _make_handler(self.pipeline), idle_sleep=0.05)
        self.worker.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            conn = self.db.read()
            try:
                row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            finally:
                conn.close()
            if row and row["status"] in ("done", "failed"):
                self.worker.stop()
                return self.job(job_id)
            time.sleep(0.05)
        self.worker.stop()
        raise AssertionError("任务未在限时内完成")


    def job(self, job_id: int) -> dict:
        import json

        conn = self.db.read()
        try:
            row = dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
        finally:
            conn.close()
        row["log"] = json.loads(row.pop("log_json"))
        return row


def test_favorite_pipeline_writes_markdown_and_asset(db, data_dir):
    h = Harness(db, data_dir)
    video = VideoRef(video_id="7714745161825226019", title="世界想象史", author_name="示例作者0")
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, video, occurred_at=1000))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "content"
    assert asset.transcript.startswith("世界想象史")
    # 标题以作品详情为准（夹具里 video_get 返回的是另一条作品的元信息，这里只验证"用了详情"）
    assert asset.title == "不买房结不了婚——我该怎么办？"
    assert Path(asset.markdown_path).is_file()
    assert f"# {asset.title}" in Path(asset.markdown_path).read_text("utf-8")
    assert asset.distill_status == "none" and h.agent.prompts == []
    assert any("分类 content" in entry["message"] for entry in job["log"])
    event = list_events(db)[0]
    assert event.processed_at and event.job_id == job_id


def test_comment_jx_prompt_runs_agent_distill(db, data_dir):
    h = Harness(db, data_dir)
    video = VideoRef(video_id="7714745161825226019", title="世界想象史")
    job_id = h.enqueue(
        TriggerCandidate(SOURCE_COMMENT, video, comment_cid="c1", comment_text="jx 总结三点", prompt="总结三点", occurred_at=1000)
    )
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.distill_status == "done" and "蒸馏结果" in asset.distill
    agent, prompt = h.agent.prompts[0]
    assert agent == "claude" and "<任务>\n总结三点" in prompt and "世界想象史" in prompt
    assert (data_dir / "distill" / "7714745161825226019-agent.md").is_file()


def test_visual_video_skips_structure_and_distill(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = {"ok": True, "data": {"data": {"high_quality_text": VISUAL_TEXT}}}
    h = Harness(db, data_dir, responses)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie", "params": {"focus": "x"}}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), occurred_at=1000))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "visual" and asset.markdown_path == "" and asset.distill_status == "none"
    assert h.agent.prompts == []


def test_configured_cangjie_distill_for_content(db, data_dir):
    h = Harness(db, data_dir)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie", "agent": "codex", "params": {"focus": "决策"}}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), occurred_at=1000))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    agent, prompt = h.agent.prompts[0]
    assert agent == "codex" and "仓颉 skill 说明" in prompt and '"focus": "决策"' in prompt


def test_unavailable_video_degrades_instead_of_failing(db, data_dir):
    """真实场景：收藏里的作品已不可访问（item_id not available / NotExistVideos）。"""
    responses = fixture_responses()
    responses["video text"] = DouyinCliError("API", "err_no=28001007 message=item_id not available")
    responses["video get"] = {"ok": True, "data": {"data": {"VideoInfo": {}, "NotExistVideos": [1]}}}
    h = Harness(db, data_dir, responses)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), occurred_at=1000))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "unknown" and asset.transcript == "" and asset.markdown_path == ""
    assert any("转写不可用" in entry["message"] for entry in job["log"])
    assert any("NotExistVideos" in entry["message"] or "作品详情不可用" in entry["message"] for entry in job["log"])


def test_cli_failure_marks_job_failed_but_keeps_asset(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = DouyinCliError("API", "登录态失效")
    h = Harness(db, data_dir, responses)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), occurred_at=1000))
    job = h.run_until_finished(job_id)
    assert job["status"] == "failed" and "登录态失效" in job["error"]
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset is not None and asset.content_kind == "unknown"


def test_distill_job_failure_is_reported(db, data_dir):
    import json

    h = Harness(db, data_dir)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), occurred_at=1000))
    h.run_until_finished(job_id)
    asset = h.assets.get_by_video_id("7714745161825226019")
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO jobs (kind, asset_id, status, created_at, params_json) VALUES ('distill', ?, 'queued', 1, ?)",
            (asset.id, json.dumps({"skill": "nuwa", "agent": "claude", "params": {}})),
        )
        distill_job = int(cur.lastrowid)
    job = h.run_until_finished(distill_job)
    assert job["status"] == "failed" and "subject" in job["error"]
    assert h.assets.get(asset.id).distill_status == "failed"


def test_worker_survives_handler_exception(db):
    def boom(job):
        raise RuntimeError("炸了")

    worker = Worker(db, boom, idle_sleep=0.02)
    with db.transaction() as conn:
        conn.execute("INSERT INTO jobs (kind, status, created_at) VALUES ('pipeline', 'queued', 1)")
    worker.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and worker.processed < 1:
        time.sleep(0.02)
    time.sleep(0.05)  # 处理完后线程应继续空转等待，而不是随异常退出
    assert worker.is_alive()
    worker.stop()
    assert db.scalar("SELECT status FROM jobs") == "failed"
    assert "炸了" in db.scalar("SELECT error FROM jobs")
