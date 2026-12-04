"""管线执行器：取转写 → 分类 → 落 Markdown → 可选蒸馏 → 通知。

一个 job 对应一个触发事件（收藏 / 点赞 / 评论）。资产在调度器预创建，这里负责补齐转写与后续产物；
纯画面视频只补转写与分类，跳过结构化与蒸馏。蒸馏失败会让 job 失败，但已落盘的资产与 Markdown 保留。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from douyin_content_assistant.agents.runner import AgentError
from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.classifier import ContentKind, classify
from douyin_content_assistant.core.config import Settings, SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.notify.wecom import Notifier
from douyin_content_assistant.pipeline.renderer import render_markdown
from douyin_content_assistant.pipeline.skills import SkillError, build_prompt, load_skill_text, skill_paths
from douyin_content_assistant.triggers.detector import TriggerEvent


def _now_ms() -> int:
    return int(datetime.now(UTC).timestamp() * 1000)


@dataclass(frozen=True)
class JobRecord:
    id: int
    kind: str
    asset_id: int | None
    params: dict | None = None


class JobFailed(RuntimeError):
    pass


def _is_systemic(exc: DouyinCliError) -> bool:
    """登录失效、找不到 CLI、超时属于系统性问题；某条作品的 API / 进程错误只影响它自己。"""
    text = str(exc)
    return exc.kind in ("NOT_FOUND", "TIMEOUT") or "AUTH_" in text or "登录" in text


class PipelineRunner:
    def __init__(
        self,
        db: Database,
        assets: AssetRepository,
        cli: DouyinCli,
        agents,
        notifier: Notifier,
        settings: SettingsStore,
        data_dir: Path,
        skill_loader=load_skill_text,
    ):
        self.db = db
        self.assets = assets
        self.cli = cli
        self.agents = agents
        self.notifier = notifier
        self.settings = settings
        self.data_dir = Path(data_dir)
        self.assets_dir = self.data_dir / "assets"
        self.distill_dir = self.data_dir / "distill"
        self._skill_loader = skill_loader

    # ---- 对外 ----

    def run(self, job: JobRecord) -> None:
        """完整管线：由触发事件驱动。"""
        current = self.settings.get()
        event = self._event_for_job(job.id)
        if event is None:
            raise JobFailed(f"任务 {job.id} 没有对应的触发事件")
        video = self._fetch_meta(job.id, event.video_id)
        asset, created = self.assets.upsert_from_video(video, event.source)
        self._stage(job.id, "fetch", f"取转写 {event.video_id}")
        transcript = self._fetch_transcript(job.id, event.video_id)
        classification = classify(
            current.pipeline.classify.strategy, transcript, current.pipeline.classify.model_dump()
        )
        self.assets.update(asset.id, transcript=transcript, content_kind=classification.kind.value)
        asset = self.assets.get(asset.id)
        self.log(job.id, f"分类 {classification.kind.value}：{classification.reason}")

        if classification.kind is ContentKind.CONTENT and current.pipeline.structure.enabled:
            self._stage(job.id, "structure", "结构化为 Markdown")
            path = self._write_markdown(asset)
            self.assets.update(asset.id, markdown_path=str(path))
            self.log(job.id, f"已写入 {path}")

        distill = self._resolve_distill(current, event, classification.kind)
        if distill is None:
            self.log(job.id, "跳过蒸馏")
        else:
            skill, agent, params = distill
            self._stage(job.id, "distill", f"{skill} via {agent}")
            output = self._distill(current, skill, agent, params, asset)
            path = self._write_distill(event.video_id, skill, output)
            self.assets.update(asset.id, distill=output, distill_status="done")
            self.log(job.id, f"蒸馏完成，已写入 {path}")

        if created and current.pipeline.notify.on_new_asset:
            self._notify_asset(job.id, asset, classification.kind.value)
        self.log(job.id, "完成")

    def run_distill(self, job: JobRecord, skill: str, agent: str, params: dict) -> None:
        """对已有资产单独跑一次蒸馏（设置页 / 详情页触发）。"""
        current = self.settings.get()
        if job.asset_id is None:
            raise JobFailed("蒸馏任务缺少资产")
        asset = self.assets.get(job.asset_id)
        if asset is None:
            raise JobFailed(f"资产 {job.asset_id} 不存在")
        self._stage(job.id, "distill", f"{skill} via {agent}")
        self.assets.update(asset.id, distill_status="running")
        try:
            output = self._distill(current, skill, agent, params, asset)
        except JobFailed:
            self.assets.update(asset.id, distill_status="failed")
            raise
        path = self._write_distill(asset.video_id, skill, output)
        self.assets.update(asset.id, distill=output, distill_status="done")
        self.log(job.id, f"蒸馏完成，已写入 {path}")

    # ---- 步骤 ----

    def _event_for_job(self, job_id: int) -> TriggerEvent | None:
        conn = self.db.read()
        try:
            row = conn.execute(
                """SELECT id, source, video_id, comment_cid, comment_text, prompt, occurred_at,
                          processed_at, job_id FROM trigger_events WHERE job_id = ?""",
                (job_id,),
            ).fetchone()
        finally:
            conn.close()
        return TriggerEvent(**dict(row)) if row else None

    def _fetch_meta(self, job_id: int, video_id: str) -> VideoRef:
        """作品详情用于补作者 / 标题；失败不致命，退化为只有 ID 的引用。"""
        try:
            video = self.cli.video_get(video_id)
        except DouyinCliError as exc:
            self.log(job_id, f"作品详情获取失败（继续）：{exc}")
            return VideoRef(video_id=video_id)
        if video is None:
            self.log(job_id, "作品详情不可用（可能已删除或不可访问），仅登记作品 ID")
        return video or VideoRef(video_id=video_id)

    def _fetch_transcript(self, job_id: int, video_id: str) -> str:
        """取转写。单条作品不可用（已删除、无文本）时降级为空串继续；系统性问题才让任务失败。"""
        try:
            return self.cli.video_text(video_id)
        except DouyinCliError as exc:
            if _is_systemic(exc):
                raise JobFailed(f"取转写失败：{exc}") from exc
            self.log(job_id, f"转写不可用，按无文本处理：{exc}")
            return ""

    def _write_markdown(self, asset) -> Path:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        path = self.assets_dir / f"{asset.video_id}.md"
        path.write_text(render_markdown(asset), encoding="utf-8")
        return path

    def _write_distill(self, video_id: str, skill: str, output: str) -> Path:
        self.distill_dir.mkdir(parents=True, exist_ok=True)
        path = self.distill_dir / f"{video_id}-{skill}.md"
        stamp = datetime.now(UTC).astimezone().isoformat(timespec="seconds")
        path.write_text(f"<!-- {skill} · {stamp} -->\n\n{output.strip()}\n", encoding="utf-8")
        return path

    def _resolve_distill(self, current: Settings, event: TriggerEvent, kind: ContentKind):
        """评论 jx 提示词优先；否则按设置的 skill（仅内容视频）。"""
        if event.prompt:
            return "agent", current.pipeline.distill.agent, {"prompt": event.prompt}
        distill = current.pipeline.distill
        if distill.skill == "none" or kind is not ContentKind.CONTENT:
            return None
        if distill.skill == "agent" and not str(distill.params.get("prompt", "")).strip():
            return None
        return distill.skill, distill.agent, dict(distill.params)

    def _distill(self, current: Settings, skill: str, agent: str, params: dict, asset) -> str:
        content = self._content_for_distill(asset)
        skill_text = None
        if skill in ("cangjie", "nuwa"):
            skill_text = self._skill_loader(skill_paths(current)[skill])
        try:
            prompt = build_prompt(skill, params, content, skill_text)
        except SkillError as exc:
            raise JobFailed(f"蒸馏参数不完整：{exc}") from exc
        try:
            result = self.agents.run(agent, prompt)
        except AgentError as exc:
            raise JobFailed(f"蒸馏失败：{exc}") from exc
        return result.output

    def _content_for_distill(self, asset) -> str:
        if asset.markdown_path and Path(asset.markdown_path).is_file():
            return Path(asset.markdown_path).read_text("utf-8")
        return render_markdown(asset)

    def _notify_asset(self, job_id: int, asset, kind: str) -> None:
        try:
            result = self.notifier.send(
                "抖音内容助手 · 新资产",
                f"{asset.title or asset.video_id}\n"
                f"作者：{asset.author_name or '未知'} · 类型：{kind}\n{asset.share_url or ''}",
            )
            self.log(job_id, f"通知 {result.provider}：{result.detail}")
        except Exception as exc:  # 通知失败不能影响主流程
            self.log(job_id, f"通知异常：{exc}")

    # ---- 任务日志 ----

    def _stage(self, job_id: int, stage: str, message: str) -> None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT log_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
            log = json.loads(row["log_json"]) if row else []
            log.append({"ts": _now_ms(), "stage": stage, "message": message})
            conn.execute(
                "UPDATE jobs SET stage = ?, log_json = ? WHERE id = ?",
                (stage, json.dumps(log, ensure_ascii=False), job_id),
            )

    def log(self, job_id: int, message: str) -> None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT log_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
            log = json.loads(row["log_json"]) if row else []
            log.append({"ts": _now_ms(), "stage": "log", "message": message})
            conn.execute(
                "UPDATE jobs SET log_json = ? WHERE id = ?",
                (json.dumps(log, ensure_ascii=False), job_id),
            )
