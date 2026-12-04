"""系统路由：健康 / 状态 / 任务 / 触发事件与轮询 / 设置 / 通知测试。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request

from douyin_content_assistant import __version__
from douyin_content_assistant.api.context import AppContext
from douyin_content_assistant.api.schemas import (
    EventOut,
    JobListResponse,
    JobOut,
    NotifyTestResponse,
    RunOut,
    SettingsOut,
    StatusOut,
)
from douyin_content_assistant.core.config import Settings
from douyin_content_assistant.douyin.client import cli_available
from douyin_content_assistant.jobs.scheduler import PollBusy, list_runs
from douyin_content_assistant.notify.wecom import build_notifier
from douyin_content_assistant.pipeline.skills import load_skill_text, skill_paths
from douyin_content_assistant.triggers.detector import list_events

router = APIRouter(prefix="/api", tags=["system"])


def _ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _job_out(row) -> JobOut:
    data = dict(row)
    data["log"] = json.loads(data.pop("log_json") or "[]")
    data["params"] = json.loads(data.pop("params_json") or "{}")
    return JobOut(**data)


def _settings_out(ctx: AppContext, settings: Settings) -> SettingsOut:
    return SettingsOut(
        settings=settings.model_dump(mode="json"),
        cli_path_resolved=ctx.cli.cli_path,
        cli_available=cli_available(ctx.cli.cli_path),
        skills={name: load_skill_text(path) is not None for name, path in skill_paths(settings).items()},
        agents=list(ctx.pipeline.agents.available()),
    )


@router.get("/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@router.get("/system/status", response_model=StatusOut)
def status(request: Request) -> StatusOut:
    ctx = _ctx(request)
    settings = ctx.settings.get()
    web_dist = Path(getattr(request.app.state, "web_dist", "") or "")
    return StatusOut(
        version=__version__,
        data_dir=str(ctx.data_dir),
        web_dist=bool(web_dist and (web_dist / "index.html").is_file()),
        cli={"path": ctx.cli.cli_path, "available": cli_available(ctx.cli.cli_path)},
        scheduler={
            "alive": bool(ctx.scheduler and ctx.scheduler.is_running()),
            "next_poll_at": ctx.scheduler.next_poll_at if ctx.scheduler else None,
            "last_error": ctx.scheduler.last_error if ctx.scheduler else "",
            "interval_minutes": settings.poll_interval_minutes,
        },
        worker={
            "alive": bool(ctx.worker and ctx.worker.is_running()),
            "processed": ctx.worker.processed if ctx.worker else 0,
        },
        counts=ctx.assets.stats(),
    )


@router.get("/jobs", response_model=JobListResponse)
def list_jobs(
    request: Request, status_: str = Query("", alias="status"), limit: int = Query(50, ge=1, le=200)
) -> JobListResponse:
    ctx = _ctx(request)
    conn = ctx.db.read()
    try:
        where, params = ("WHERE status = ?", (status_,)) if status_ else ("", ())
        total = conn.execute(f"SELECT COUNT(*) FROM jobs {where}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT * FROM jobs {where} ORDER BY id DESC LIMIT ?", (*params, limit)
        ).fetchall()
    finally:
        conn.close()
    return JobListResponse(items=[_job_out(r) for r in rows], total=int(total))


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, request: Request) -> JobOut:
    conn = _ctx(request).db.read()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(404, "任务不存在")
    return _job_out(row)


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: int, request: Request) -> JobOut:
    with _ctx(request).db.transaction() as conn:
        cur = conn.execute(
            """UPDATE jobs SET status = 'queued', stage = '', error = '', started_at = NULL,
                      finished_at = NULL, log_json = '[]' WHERE id = ? AND status IN ('failed', 'done')""",
            (job_id,),
        )
        if cur.rowcount != 1:
            raise HTTPException(409, "只有失败或已完成的任务可以重试")
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_out(row)


@router.get("/triggers/events", response_model=list[EventOut])
def events(request: Request, limit: int = Query(100, ge=1, le=500)) -> list[EventOut]:
    """事件列表顺带给出对应资产 id，前端可以直接跳详情。"""
    ctx = _ctx(request)
    result: list[EventOut] = []
    for event in list_events(ctx.db, limit):
        asset = ctx.assets.get_by_video_id(event.video_id)
        result.append(EventOut(**event.__dict__, asset_id=asset.id if asset else None))
    return result


@router.post("/triggers/poll", response_model=RunOut)
def poll_now(request: Request) -> RunOut:
    ctx = _ctx(request)
    if ctx.scheduler is None:
        raise HTTPException(503, "后台调度未启动（当前以无线程模式运行）")
    try:
        return RunOut(**ctx.scheduler.poll_once())
    except PollBusy as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/runs", response_model=list[RunOut])
def runs(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[RunOut]:
    return [RunOut(**r) for r in list_runs(_ctx(request).db, limit)]


@router.get("/settings", response_model=SettingsOut)
def get_settings(request: Request) -> SettingsOut:
    ctx = _ctx(request)
    return _settings_out(ctx, ctx.settings.get())


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: dict, request: Request) -> SettingsOut:
    ctx = _ctx(request)
    try:
        settings = ctx.settings.update(body)
    except ValueError as exc:  # pydantic 校验错误是 ValueError 子类
        raise HTTPException(400, str(exc)) from exc
    return _settings_out(ctx, settings)


@router.post("/notify/test", response_model=NotifyTestResponse)
def notify_test(request: Request) -> NotifyTestResponse:
    """只读探测：复用当前设置发一条测试消息；未配置时不发。"""
    ctx = _ctx(request)
    notify = ctx.settings.get().pipeline.notify
    if notify.provider == "none" or not notify.webhook:
        raise HTTPException(400, "请先在设置里选择企微通知并填写 webhook")
    try:
        result = build_notifier(notify).send("抖音内容助手 · 测试通知", "通知通道可用。")
    except ValueError as exc:  # webhook 格式不对：按"未送达"返回，让页面能显示原因
        return NotifyTestResponse(ok=False, provider="wecom", detail=str(exc))
    return NotifyTestResponse(ok=result.ok, provider=result.provider, detail=result.detail)
