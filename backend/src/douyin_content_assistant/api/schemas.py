"""API 出入参模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AssetListItem(BaseModel):
    id: int
    video_id: str
    source: str
    title: str
    description: str
    author_name: str
    author_unique_id: str
    cover_url: str
    share_url: str
    published_at: int | None
    captured_at: int
    content_kind: str
    status: str
    transcript_chars: int
    has_markdown: bool
    distill_status: str
    stats: dict[str, Any]
    updated_at: int
    tags: list[str]


class AssetDetail(AssetListItem):
    caption: str
    transcript: str
    markdown_path: str
    distill: str
    notes: str


class AssetListResponse(BaseModel):
    items: list[AssetListItem]
    total: int
    page: int
    page_size: int


class AssetPatch(BaseModel):
    status: str | None = None
    notes: str | None = None
    tags: list[str] | None = None


class DistillRequest(BaseModel):
    skill: str = Field(pattern=r"^(none|cangjie|nuwa|agent)$")
    agent: str = "claude"
    params: dict[str, Any] = Field(default_factory=dict)


class JobOut(BaseModel):
    id: int
    kind: str
    asset_id: int | None
    status: str
    stage: str
    error: str
    log: list[dict]
    params: dict
    created_at: int
    started_at: int | None
    finished_at: int | None


class JobListResponse(BaseModel):
    items: list[JobOut]
    total: int


class RunOut(BaseModel):
    id: int
    started_at: int
    finished_at: int | None
    status: str
    found: int
    created: int
    message: str


class EventOut(BaseModel):
    id: int
    source: str
    video_id: str
    comment_cid: str
    comment_text: str
    prompt: str
    occurred_at: int
    processed_at: int | None
    job_id: int | None
    asset_id: int | None


class SettingsOut(BaseModel):
    settings: dict[str, Any]
    cli_path_resolved: str
    cli_available: bool
    skills: dict[str, bool]
    agents: list[str]


class NotifyTestResponse(BaseModel):
    ok: bool
    provider: str
    detail: str


class StatusOut(BaseModel):
    version: str
    data_dir: str
    web_dist: bool
    cli: dict[str, Any]
    scheduler: dict[str, Any]
    worker: dict[str, Any]
    counts: dict[str, int]
