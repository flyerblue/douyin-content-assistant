"""资产相关路由：列表 / 详情 / 更新 / 删除 / Markdown / 蒸馏 / 导出 / 标签。

资产与标签的读写只经 AssetRepository；磁盘上的 .md 在字段与标签都更新完之后统一重写，
路径必须落在数据目录的 assets/ 下。
"""

from __future__ import annotations

import json
import re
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
    job_out,
)
from douyin_content_assistant.assets.repository import STATUSES
from douyin_content_assistant.pipeline.renderer import render_markdown
from douyin_content_assistant.pipeline.skills import SKILL_STEPS

router = APIRouter(prefix="/api/assets", tags=["assets"])
tags_router = APIRouter(prefix="/api/tags", tags=["tags"])

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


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
        level=asset.level,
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


def _markdown_in_data_dir(ctx: AppContext, asset) -> Path | None:
    """只操作数据目录 assets/ 下的文件；库里的路径被改了也不越界。"""
    if not asset.markdown_path:
        return None
    path = Path(asset.markdown_path).resolve()
    assets_dir = (ctx.data_dir / "assets").resolve()
    return path if path.is_relative_to(assets_dir) else None


def _rewrite_markdown(ctx: AppContext, asset) -> None:
    path = _markdown_in_data_dir(ctx, asset)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_markdown(asset), encoding="utf-8")


@router.get("", response_model=AssetListResponse)
def list_assets(
    request: Request,
    q: str = "",
    kind: str = "",
    status: str = Query(""),
    tag: str = "",
    source: str = "",
    level: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> AssetListResponse:
    if status and status not in STATUSES:
        raise HTTPException(400, f"status 只能是 {', '.join(STATUSES)}")
    items, total = _ctx(request).assets.search(q, kind, status, tag, source, level, page, page_size)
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
        "assets": [{**_detail(a).model_dump(), "markdown": render_markdown(a)} for a in assets],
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
    asset = ctx.assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    fields: dict = {}
    if body.status is not None:
        fields["status"] = body.status
    if body.notes is not None:
        fields["notes"] = body.notes
    if body.content_kind is not None:
        fields["content_kind"] = body.content_kind  # 允许人工纠偏分类
    try:
        if fields:
            ctx.assets.update(asset_id, **fields)
        if body.tags is not None:
            ctx.assets.set_tags(asset_id, body.tags)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    asset = ctx.assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    # 字段和标签都落库后再统一重写 .md，否则 frontmatter 里的 tags 是旧的
    _rewrite_markdown(ctx, asset)
    return _detail(asset)


@router.delete("/{asset_id}")
def delete_asset(asset_id: int, request: Request) -> dict:
    ctx = _ctx(request)
    asset = ctx.assets.get(asset_id)
    if asset is None:
        raise HTTPException(404, "资产不存在")
    ctx.assets.delete(asset_id)
    path = _markdown_in_data_dir(ctx, asset)
    if path is not None:
        path.unlink(missing_ok=True)
    # 同时清掉这条作品的触发记录，否则用户重新收藏会被去重表静默忽略
    with ctx.db.transaction() as conn:
        conn.execute("DELETE FROM trigger_events WHERE video_id = ?", (asset.video_id,))
    if _VIDEO_ID_RE.match(asset.video_id):
        for leftover in (ctx.data_dir / "distill").glob(f"{asset.video_id}-*.md"):
            leftover.unlink(missing_ok=True)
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
    if body.skill == "agent" and not str(body.params.get("prompt", "")).strip():
        raise HTTPException(400, "agent 需要 params.prompt")
    if body.agent not in ctx.pipeline.agents.available():
        raise HTTPException(400, f"未配置的 agent：{body.agent}")
    now = ctx.assets.clock()
    with ctx.db.transaction() as conn:
        cur = conn.execute(
            """INSERT INTO jobs (kind, asset_id, status, created_at, params_json)
               VALUES ('distill', ?, 'queued', ?, ?)""",
            (
                asset_id,
                now,
                json.dumps(
                    {"skill": body.skill, "agent": body.agent, "params": body.params}, ensure_ascii=False
                ),
            ),
        )
        job_id = int(cur.lastrowid)
        conn.execute(
            "UPDATE assets SET distill_status = 'queued', updated_at = ? WHERE id = ?", (now, asset_id)
        )
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return job_out(row)


@tags_router.get("")
def list_tags(request: Request) -> list[dict]:
    return _ctx(request).assets.list_tags()
