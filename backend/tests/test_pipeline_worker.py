"""Worker + 管线端到端：触发事件（带层级）→ 转写 → 分类 → Markdown → 蒸馏 → 资产入库 → 通知。"""

import json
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
from douyin_content_assistant.notify.wecom import NotifyResult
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


class RecordingNotifier:
    name = "recording"

    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    def send(self, title, body):
        self.sent.append((title, body))
        return NotifyResult(True, self.name, "已记录")


class Harness:
    """把真实模块按生产装配方式拼起来，只替换 CLI 与 agent。"""

    def __init__(self, db: Database, data_dir: Path, responses=None, agent=None, skill_text="# 仓颉 skill 说明"):
        self.db = db
        self.data_dir = data_dir
        data_dir.mkdir(parents=True, exist_ok=True)
        self.store = SettingsStore(data_dir)
        self.cli = DouyinCli("fake-cli", runner=python_runner(responses or fixture_responses()))
        self.assets = AssetRepository(db)
        self.agent = agent or FakeAgent("# 蒸馏结果\n\n## 核心要点\n\n- 要点一\n- 要点二\n" + "填充" * 60)
        self.notifier = RecordingNotifier()
        self.pipeline = PipelineRunner(
            db, self.assets, self.cli, self.agent, self.notifier, self.store, data_dir,
            skill_loader=lambda path: skill_text,
        )
        self.scheduler = Scheduler(db, TriggerDetector(self.cli, db), self.assets, self.store)
        self.worker = Worker(db, _make_handler(self.pipeline, self.store, self.notifier), idle_sleep=0.05)

    def enqueue(self, candidate: TriggerCandidate) -> int:
        events = self.scheduler.detector.register([candidate])
        return self.scheduler.enqueue(events[0], candidate.video, 1000)

    def run_until_finished(self, job_id: int, timeout: float = 10.0) -> dict:
        self.worker = Worker(self.db, _make_handler(self.pipeline, self.store, self.notifier), idle_sleep=0.05)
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
        conn = self.db.read()
        try:
            row = dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
        finally:
            conn.close()
        row["log"] = json.loads(row.pop("log_json"))
        return row


def test_save_level_writes_markdown_notes_and_tags_but_never_distills(db, data_dir):
    h = Harness(db, data_dir)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie"}}})  # 即使配了默认 skill，保存层级也不蒸馏
    video = VideoRef(video_id="7714745161825226019", title="世界想象史", author_name="示例作者0")
    job_id = h.enqueue(
        TriggerCandidate(SOURCE_COMMENT, video, comment_cid="c1", comment_text="bc #方法论 存着写方案",
                         prompt="#方法论 存着写方案", level="save", occurred_at=1000)
    )
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.level == "save" and asset.notes == "存着写方案" and asset.tags == ["方法论"]
    assert Path(asset.markdown_path).is_file()
    assert 'tags: ["方法论"]' in Path(asset.markdown_path).read_text("utf-8")
    assert asset.distill_status == "none" and h.agent.prompts == []


def test_parse_level_content_video_distills_with_default_skill(db, data_dir):
    h = Harness(db, data_dir)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie", "agent": "codex", "params": {"focus": "决策"}, "min_spoken_chars": 100}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "content" and asset.distill_status == "done"
    assert "蒸馏结果" in asset.distill and asset.distill.startswith("# 蒸馏结果")
    agent, prompt = h.agent.prompts[0]
    assert agent == "codex" and "仓颉 skill 说明" in prompt and '"focus": "决策"' in prompt
    assert "https://example.com/keyframe/1.jpg" not in prompt  # 关键帧 URL 已剥离
    assert (data_dir / "distill" / "7714745161825226019-cangjie.md").is_file()


def test_parse_level_without_default_skill_only_parses(db, data_dir):
    h = Harness(db, data_dir)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert Path(asset.markdown_path).is_file() and asset.distill_status == "none" and h.agent.prompts == []


def test_parse_level_visual_video_gets_markdown_but_no_distill(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = {"ok": True, "data": {"data": {"high_quality_text": VISUAL_TEXT}}}
    h = Harness(db, data_dir, responses)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie"}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "visual"
    assert Path(asset.markdown_path).is_file()  # 全部层级都自动转 .md
    assert asset.distill_status == "none" and h.agent.prompts == []


def test_parse_level_skips_short_content(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = {"ok": True, "data": {"data": {"high_quality_text": "这段口播讲的是短内容" * 16}}}
    h = Harness(db, data_dir, responses)
    h.store.update({"pipeline": {"distill": {"skill": "cangjie", "min_spoken_chars": 300}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done" and h.agent.prompts == []
    assert any("低于 300" in e["message"] for e in job["log"])


def test_distill_level_visual_without_skill_uses_builtin_prompt(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = {"ok": True, "data": {"data": {"high_quality_text": VISUAL_TEXT}}}
    h = Harness(db, data_dir, responses)
    job_id = h.enqueue(TriggerCandidate(SOURCE_COMMENT, VideoRef(video_id="7714745161825226019"), level="distill"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    agent, prompt = h.agent.prompts[0]
    assert agent == "claude" and "可复用知识卡片" in prompt and "<task>" in prompt
    assert h.assets.get_by_video_id("7714745161825226019").distill_status == "done"


def test_comment_prompt_always_distills_with_agent(db, data_dir):
    h = Harness(db, data_dir)
    video = VideoRef(video_id="7714745161825226019", title="世界想象史")
    job_id = h.enqueue(
        TriggerCandidate(SOURCE_COMMENT, video, comment_cid="c1", comment_text="jx 总结三点", prompt="总结三点",
                         level="parse", occurred_at=1000)
    )
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    agent, prompt = h.agent.prompts[0]
    assert agent == "claude" and "<task>\n总结三点" in prompt and "世界想象史" in prompt
    assert "source_content_" in prompt  # 数据区用随机标签隔离


def test_nuwa_without_subject_falls_back_to_author(db, data_dir):
    h = Harness(db, data_dir)
    h.store.update({"pipeline": {"distill": {"skill": "nuwa", "params": {}}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="distill"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    assert "示例作者0" in h.agent.prompts[0][1]


def test_insufficient_content_marked_skipped_not_failed(db, data_dir):
    agent = FakeAgent("# 蒸馏跳过：内容不足\n\n- **判定**：INSUFFICIENT_CONTENT\n- **原因**：纯音乐\n- **原文要点**：无\n")
    h = Harness(db, data_dir, agent=agent)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="distill"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done"
    assert h.assets.get_by_video_id("7714745161825226019").distill_status == "skipped"


def test_agent_stuck_at_checkpoint_is_invalid(db, data_dir):
    agent = FakeAgent("我已经读完内容，结构也看过了，整体信息量不算大。" + "请确认是否继续下一阶段？你希望聚焦哪个方向？" * 3)
    h = Harness(db, data_dir, agent=agent)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="distill"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "failed" and "检查点" in job["error"]
    assert h.assets.get_by_video_id("7714745161825226019").distill_status == "failed"


def test_new_asset_notification_fires_once(db, data_dir):
    h = Harness(db, data_dir)
    h.store.update({"pipeline": {"notify": {"on_new_asset": True}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    h.run_until_finished(job_id)
    assert len(h.notifier.sent) == 1 and "新资产" in h.notifier.sent[0][0] and "层级：解析" in h.notifier.sent[0][1]
    # 同一作品再次触发（已有资产）不再通知
    job_id2 = h.enqueue(TriggerCandidate(SOURCE_COMMENT, VideoRef(video_id="7714745161825226019"), comment_cid="c2",
                                         prompt="再总结", level="parse"))
    h.run_until_finished(job_id2)
    assert len(h.notifier.sent) == 1


def test_job_failure_notification(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = DouyinCliError("API", "登录失效")
    h = Harness(db, data_dir, responses)
    h.store.update({"pipeline": {"notify": {"on_job_failed": True}}})
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "failed" and len(h.notifier.sent) == 1 and "任务失败" in h.notifier.sent[0][0]


def test_level_only_upgrades_never_downgrades(db, data_dir):
    h = Harness(db, data_dir)
    vid = "7714745161825226019"
    a, _ = h.assets.upsert_from_video(VideoRef(video_id=vid), "comment", level="distill")
    b, _ = h.assets.upsert_from_video(VideoRef(video_id=vid), "favorite", level="save")
    assert b.level == "distill"
    c, _ = h.assets.upsert_from_video(VideoRef(video_id=vid), "comment", level="parse")
    assert c.level == "distill"


def test_cli_failure_marks_job_failed_but_keeps_asset(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = DouyinCliError("API", "登录失效")
    h = Harness(db, data_dir, responses)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "failed" and "登录失效" in job["error"]
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset is not None and asset.content_kind == "unknown"


def test_unavailable_video_degrades_instead_of_failing(db, data_dir):
    responses = fixture_responses()
    responses["video text"] = DouyinCliError("API", "err_no=28001007 message=item_id not available")
    responses["video get"] = {"ok": True, "data": {"data": {"VideoInfo": {}, "NotExistVideos": [1]}}}
    h = Harness(db, data_dir, responses)
    job_id = h.enqueue(TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="parse"))
    job = h.run_until_finished(job_id)
    assert job["status"] == "done", job
    asset = h.assets.get_by_video_id("7714745161825226019")
    assert asset.content_kind == "unknown" and asset.transcript == ""
    assert any("平台限制，按无文本处理" in e["message"] and "item_id not available" in e["message"] for e in job["log"])


def test_pending_events_are_enqueued_on_next_poll(db, data_dir):
    h = Harness(db, data_dir)
    h.scheduler.detector.register([TriggerCandidate(SOURCE_FAVORITE, VideoRef(video_id="7714745161825226019"), level="save")])
    assert h.db.scalar("SELECT COUNT(*) FROM jobs") == 0  # 登记了但没入队（模拟上次中途崩溃）
    h.scheduler.poll_once()
    assert h.db.scalar("SELECT COUNT(*) FROM jobs") == 3  # 1 条补入队 + 2 条新收藏
    assert all(e.processed_at is not None for e in list_events(h.db))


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
    time.sleep(0.05)
    assert worker.is_alive()
    worker.stop()
    assert db.scalar("SELECT status FROM jobs") == "failed"
    assert "炸了" in db.scalar("SELECT error FROM jobs")


def test_worker_survives_claim_error(db, capsys):
    worker = Worker(db, lambda job: None, idle_sleep=0.02)
    with db.transaction() as conn:
        conn.execute("INSERT INTO jobs (kind, status, created_at, params_json) VALUES ('pipeline', 'queued', 1, 'not json')")
    worker.start()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and "轮询异常" not in capsys.readouterr().err:
        time.sleep(0.05)
    worker.stop()
    assert worker.is_alive()
