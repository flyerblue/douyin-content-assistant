"""管线执行器：取转写 → 分类 → 落 Markdown → 可选蒸馏 → 通知。

一个 job 对应一个触发事件（收藏 / 点赞 / 评论）。资产在调度器预创建，这里负责补齐转写与后续产物；
纯画面视频只补转写与分类，跳过结构化与蒸馏。蒸馏失败会让 job 失败，但已落盘的资产与 Markdown 保留。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from douyin_content_assistant.agents.runner import AgentError
from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.classifier import ContentKind, analyze_transcript, classify
from douyin_content_assistant.core.config import LEVEL_LABELS, Settings, SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, DouyinCliError, is_platform_restriction
from douyin_content_assistant.douyin.parsers import DouyinPayloadError, VideoRef
from douyin_content_assistant.notify.wecom import Notifier
from douyin_content_assistant.pipeline.renderer import render_markdown
from douyin_content_assistant.pipeline.skills import (
    DEFAULT_DISTILL_PROMPT,
    SkillError,
    build_prompt,
    clean_distill_output,
    load_skill_text,
    skill_paths,
    strip_url_lines,
    validate_distill_output,
)
from douyin_content_assistant.triggers.detector import TriggerEvent
from douyin_content_assistant.triggers.rules import level_label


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


_HASHTAG_RE = __import__("re").compile(r"(^|\s)#([^\s#，,。；;]+)")


def split_hashtags(text: str) -> tuple[list[str], str]:
    """`bc #方法论 #谈判 留着写方案参考` → (["方法论", "谈判"], "留着写方案参考")。"""
    tags: list[str] = []
    remainder = _HASHTAG_RE.sub(lambda m: (tags.append(m.group(2)) or m.group(1)), text or "")
    return tags, " ".join(remainder.split())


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
        """完整管线：由触发事件驱动。层级决定深度——save 只落 .md，parse 选择性蒸馏，distill 总是蒸馏。"""
        current = self.settings.get()
        event = self._event_for_job(job.id)
        if event is None:
            raise JobFailed(f"任务 {job.id} 没有对应的触发事件")
        self.log(job.id, f"触发层级：{level_label(event.level)}")
        video = self._fetch_meta(job.id, event.video_id)
        asset, created = self.assets.upsert_from_video(video, event.source, level=event.level)
        self._stage(job.id, "fetch", f"取转写 {event.video_id}")
        transcript = self._fetch_transcript(job.id, event.video_id)
        classification = classify(
            current.pipeline.classify.strategy, transcript, current.pipeline.classify.model_dump()
        )
        fields: dict = {"transcript": transcript, "content_kind": classification.kind.value}
        if event.level == "save" and event.prompt:
            tags, note = split_hashtags(event.prompt)
            if note:
                fields["notes"] = f"{asset.notes}\n{note}".strip() if asset.notes else note
            if tags:
                self.assets.set_tags(asset.id, sorted(set(asset.tags) | set(tags)))
            self.log(job.id, f"保存层级：提示词已写入笔记{'，标签 ' + ' '.join(tags) if tags else ''}")
        self.assets.update(asset.id, **fields)
        asset = self.assets.get(asset.id)
        self.log(job.id, f"分类 {classification.kind.value}：{classification.reason}")

        # 所有层级都自动转 .md（纯画面视频也留一份元信息 + 画面描述）
        if current.pipeline.structure.enabled:
            self._stage(job.id, "structure", "结构化为 Markdown")
            path = self._write_markdown(asset)
            self.assets.update(asset.id, markdown_path=str(path))
            self.log(job.id, f"已写入 {path}")

        distill = self._resolve_distill(job.id, current, event, classification, transcript)
        if distill is None:
            self.log(job.id, "未蒸馏")
        else:
            skill, agent, params = distill
            self._stage(job.id, "distill", f"{skill} via {agent}")
            self.assets.update(asset.id, distill_status="running")
            try:
                output, status = self._distill(job.id, current, skill, agent, params, asset)
            except JobFailed:
                self.assets.update(asset.id, distill_status="failed")
                raise
            path = self._write_distill(event.video_id, skill, output)
            self.assets.update(asset.id, distill=output, distill_status=status)
            self.log(job.id, f"蒸馏{'跳过' if status == 'skipped' else '完成'}，已写入 {path}")

        # 资产在调度器预建，这里的 created 恒为 False；是否新资产以调度器记在任务参数里的为准
        is_new = bool((job.params or {}).get("new_asset"))
        if is_new and current.pipeline.notify.on_new_asset:
            self._notify_asset(job.id, asset, LEVEL_LABELS.get(event.level, event.level))
        self.log(job.id, "完成")

    def run_distill(self, job: JobRecord, skill: str, agent: str, params: dict) -> None:
        """对已有资产单独跑一次蒸馏（详情页触发），不受触发层级约束。"""
        current = self.settings.get()
        if job.asset_id is None:
            raise JobFailed("蒸馏任务缺少资产")
        asset = self.assets.get(job.asset_id)
        if asset is None:
            raise JobFailed(f"资产 {job.asset_id} 不存在")
        self._stage(job.id, "distill", f"{skill} via {agent}")
        self.assets.update(asset.id, distill_status="running")
        try:
            output, status = self._distill(job.id, current, skill, agent, params, asset)
        except JobFailed:
            self.assets.update(asset.id, distill_status="failed")
            raise
        path = self._write_distill(asset.video_id, skill, output)
        self.assets.update(asset.id, distill=output, distill_status=status)
        self.log(job.id, f"蒸馏{'跳过' if status == 'skipped' else '完成'}，已写入 {path}")

    # ---- 步骤 ----

    def _event_for_job(self, job_id: int) -> TriggerEvent | None:
        conn = self.db.read()
        try:
            row = conn.execute(
                """SELECT id, source, video_id, comment_cid, comment_text, prompt, level, occurred_at,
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
        except (DouyinCliError, DouyinPayloadError) as exc:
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
            reason = "平台限制" if is_platform_restriction(str(exc)) else "转写不可用"
            self.log(job_id, f"{reason}，按无文本处理：{exc}")
            return ""

    def _write_markdown(self, asset) -> Path:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        if asset.markdown_path and self.safe_markdown_path(asset) is None:
            raise JobFailed(f"Markdown 路径越界，拒绝写入：{asset.markdown_path}")
        path = self.assets_dir / f"{asset.video_id}.md"
        path.write_text(render_markdown(asset), encoding="utf-8")
        return path

    def _write_distill(self, video_id: str, skill: str, output: str) -> Path:
        self.distill_dir.mkdir(parents=True, exist_ok=True)
        path = self.distill_dir / f"{video_id}-{skill}.md"
        stamp = datetime.now(UTC).astimezone().isoformat(timespec="seconds")
        path.write_text(f"<!-- {skill} · {stamp} -->\n\n{output.strip()}\n", encoding="utf-8")
        return path

    def _resolve_distill(
        self,
        job_id: int,
        current: Settings,
        event: TriggerEvent,
        classification,
        transcript: str,
    ) -> tuple[str, str, dict] | None:
        """按触发层级决定蒸馏：save 不蒸馏；parse 只对够长的内容视频蒸馏；distill 总是蒸馏。

        评论里带了提示词就是用户明确要处理，parse / distill 都直接按提示词走。
        """
        distill = current.pipeline.distill
        agent = distill.agent
        if event.level == "save":
            self.log(job_id, "保存层级：不蒸馏")
            return None
        if not (transcript or "").strip():
            self.log(job_id, "没有文本，跳过蒸馏")
            return None
        if event.prompt:
            return "agent", agent, {"prompt": event.prompt}
        default_prompt = str(distill.params.get("prompt", "")).strip()
        if event.level == "parse":
            # 只排除明确的纯画面；关掉分类时全部是 unknown，仍按内容处理
            if classification.kind is ContentKind.VISUAL:
                self.log(job_id, "解析层级：纯画面视频不蒸馏")
                return None
            spoken = analyze_transcript(transcript).spoken_chars
            if spoken < distill.min_spoken_chars:
                self.log(job_id, f"解析层级：口播 {spoken} 字低于 {distill.min_spoken_chars}，不蒸馏")
                return None
            if distill.skill == "none" or (distill.skill == "agent" and not default_prompt):
                self.log(job_id, "解析层级：未配置默认蒸馏步骤，不蒸馏")
                return None
            return distill.skill, agent, dict(distill.params)
        # distill 层级：没提示词也没配 skill 时用内建的知识卡片提示词
        if distill.skill == "none" or (distill.skill == "agent" and not default_prompt):
            return "agent", agent, {"prompt": DEFAULT_DISTILL_PROMPT}
        return distill.skill, agent, dict(distill.params)

    def _distill(
        self, job_id: int, current: Settings, skill: str, agent: str, params: dict, asset
    ) -> tuple[str, str]:
        """跑一次蒸馏并清洗校验；返回 (正文, 状态 done|skipped)。结果无效时抛 JobFailed。"""
        content = self._content_for_distill(asset)
        skill_text = None
        if skill in ("cangjie", "nuwa"):
            skill_text = self._skill_loader(skill_paths(current)[skill])
        params = dict(params)
        if skill == "nuwa" and not str(params.get("subject", "")).strip():
            fallback = asset.author_name or asset.title[:30]
            if fallback:
                params["subject"] = fallback
                self.log(job_id, f"女娲未指定对象，按视频作者提炼：{fallback}")
        spoken = analyze_transcript(asset.transcript).spoken_chars
        try:
            prompt = build_prompt(skill, params, content, skill_text, spoken_chars=spoken)
        except SkillError as exc:
            raise JobFailed(f"蒸馏参数不完整：{exc}") from exc
        try:
            result = self.agents.run(agent, prompt)
        except AgentError as exc:
            raise JobFailed(f"蒸馏失败：{exc}") from exc
        if result.partial:
            self.log(job_id, "agent 超时，但已拿到部分结果，按部分结果入库")
        output = clean_distill_output(result.output)
        verdict = validate_distill_output(output)
        if verdict.status == "invalid":
            raise JobFailed(f"蒸馏结果无效：{verdict.reason}")
        if not output.lstrip().startswith("# "):
            output = f"# {asset.title or asset.video_id} · 蒸馏\n\n{output}"
        if verdict.status == "skipped":
            self.log(job_id, verdict.reason)
        return output, verdict.status

    def safe_markdown_path(self, asset) -> Path | None:
        """只认数据目录 assets/ 下的文件：数据库里的路径被篡改也不能读写到外面。"""
        if not asset.markdown_path:
            return None
        path = Path(asset.markdown_path).resolve()
        if not path.is_relative_to(self.assets_dir.resolve()):
            return None
        return path

    def _content_for_distill(self, asset) -> str:
        """蒸馏用正文：与落盘 Markdown 一致，但去掉关键帧 URL 行。"""
        trimmed = replace(asset, transcript=strip_url_lines(asset.transcript))
        return render_markdown(trimmed)

    def _notify_asset(self, job_id: int, asset, kind: str) -> None:
        try:
            result = self.notifier.send(
                "抖音内容助手 · 新资产",
                f"{asset.title or asset.video_id}\n"
                f"作者：{asset.author_name or '未知'} · 层级：{kind}\n{asset.share_url or ''}",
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
