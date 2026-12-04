"""资产相关路由：列表 / 详情 / 更新 / 删除 / Markdown / 蒸馏 / 导出 / 标签。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from douyin_content_assistant.api.context import AppContext
from douyin_content_assistant.api.schemas import (
    AssetDetail,
    AssetListItem,
    AssetListResponse,
    AssetPatch,
    DistillRequest,
    JobOut,
)
from douyin_content_assistant.assets.repository import STATUSES
from douyin_content_assistant.pipeline.renderer import render_markdown
from douyin_content_assistant.pipeline.skills import SKILL_STEPS

router = APIRouter(prefix="/api/assets", tags=["assets"])
tags_router = APIRouter(prefix="/api/tags", tags=["tags"])


def _ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _list_item(asset) -> AssetListItem:
    return AssetListItem(
        id=asset.id,
        video_id=asset.video_id,
        source=asset.source,
        title=asset.title,
        description=asset.description,
        author_name=asset.author_name,
        author_unique_id=asset.author_unique_id,
        cover_url=asset.cover_url,
        share_url=asset.share_url,
        published_at=asset.published_at,
        captured_at=asset.captured_at,
        content_kind=asset.content_kind,
        status=asset.status,
        transcript_chars=len(asset.transcript or ""),
        has_markdown=bool(asset.markdown_path),
        distill_status=asset.distill_status,
        stats=asset.stats,
        updated_at=asset.updated_at,
        tags=asset.tags,
    )


def _detail(asset) -> AssetDetail:
    base = _list_item(asset).model_dump()
    return AssetDetail(
        **base,
        caption=asset.caption,
        transcript=asset.transcript,
        markdown_path=asset.markdown_path,
        distill=asset.distill,
        notes=asset.notes,
    )


def _job_out(row) -> JobOut:
    data = dict(row)
    data["log"] = json.loads(data.pop("log_json") or "[]")
    data["params"] = json.loads(data.pop("params_json") or "{}")
    return JobOut(**data)


@router.get("", response_model=AssetListResponse)
def list_assets(
    request: Request,
    q: str = "",
    kind: str = "",
    status: str = Query(""),
    tag: str = "",
    source: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> AssetListResponse:
    if status and status not in STATUSES:
        raise HTTPException(400, f"status 只能是 {', '.join(STATUSES)}")
    items, total = _ctx(request).assets.search(q, kind, status, tag, source, page, page_size)
    return AssetListResponse(
        items=[_list_item(a) for a in items], total=total, page=page, page_size=page_size
    )


@router.get("/export")
def export_assets(request: Request, format: str = "json"):
    """format=json → 全量 JSON；format=md → 所有资产的 Markdown 拼接下载。"""
    ctx = _ctx(request)
    assets = ctx.assets.export_all()
    if format == "md":
        body = "\n\n---\n\n".join(render_markdown(a) for a in assets)
        return PlainTextResponse(
            body or "（暂无资产）",
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="douyin-content-assistant-export.md"'},
        )
    payload = {
        "exported_at": ctx.assets.clock(),
        "count": len(assets),
        "assets": [
            {**_detail(a).model_dump(), "markdown": render_markdown(a)} for a in assets
        ],
    }
    return PlainTextResponse(
        json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="douyin-content-assistant-export.json"'},
    )


@router.get("/{asset_id}", response_model=AssetDetail)
def get_asset(asset_id: int, request: Request) -> AssetDetail:
    asset = _ctx(request).assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    return _detail(asset)


@router.patch("/{asset_id}", response_model=AssetDetail)
def patch_asset(asset_id: int, body: AssetPatch, request: Request) -> AssetDetail:
    ctx = _ctx(request)
    fields: dict = {}
    if body.status is not None:
        fields["status"] = body.status
    if body.notes is not None:
        fields["notes"] = body.notes
    if fields:
        try:
            asset = ctx.assets.update(asset_id, **fields)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if asset is None:
            raise HTTPException(404, "资产不存在")
        if asset.markdown_path and Path(asset.markdown_path).is_file():
            Path(asset.markdown_path).write_text(render_markdown(asset), encoding="utf-8")
    if body.tags is not None:
        ctx.assets.set_tags(asset_id, body.tags)
    asset = ctx.assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    return _detail(asset)


@router.delete("/{asset_id}")
def delete_asset(asset_id: int, request: Request) -> dict:
    asset = _ctx(request).assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    ctx = _ctx(request)
    ctx.assets.delete(asset_id)
    if asset.markdown_path and Path(asset.markdown_path).is_file():
        Path(asset.markdown_path).unlink(missing_ok=True)
    return {"ok": True, "id": asset_id}


@router.get("/{asset_id}/markdown", response_class=PlainTextResponse)
def asset_markdown(asset_id: int, request: Request) -> PlainTextResponse:
    asset = _ctx(request).assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    return PlainTextResponse(render_markdown(asset), media_type="text/markdown; charset=utf-8")


@router.post("/{asset_id}/distill", response_model=JobOut, status_code=202)
def start_distill(asset_id: int, body: DistillRequest, request: Request) -> JobOut:
    ctx = _ctx(request)
    asset = ctx.assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    if body.skill not in SKILL_STEPS or body.skill == "none":
        raise HTTPException(400, "skill 必须是 cangjie / nuwa / agent")
    if body.skill == "nuwa" and not str(body.params.get("subject", "")).strip():
        raise HTTPException(400, "nuwa 需要 params.subject（人物或主题名）")
    if body.skill == "agent" and not str(body.params.get("prompt", "")).strip():
        raise HTTPException(400, "agent 需要 params.prompt")
    with ctx.db.transaction() as conn:
        cur = conn.execute(
            """INSERT INTO jobs (kind, asset_id, status, created_at, params_json)
               VALUES ('distill', ?, 'queued', ?, ?)""",
            (
                asset_id,
                ctx.assets.clock(),
                json.dumps(
                    {"skill": body.skill, "agent": body.agent, "params": body.params}, ensure_ascii=False
                ),
            ),
        )
        job_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE assets SET distill_status = 'queued', updated_at = ? WHERE id = ?",
            (ctx.assets.clock(), asset_id),
        )
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_out(row)


@tags_router.get("")
def list_tags(request: Request) -> list[dict]:
    return _ctx(request).assets.list_tags()
