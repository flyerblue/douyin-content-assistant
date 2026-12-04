"""应用上下文：所有模块实例在这里组装，路由只读 `request.app.state.ctx`。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli
from douyin_content_assistant.jobs.scheduler import Scheduler
from douyin_content_assistant.jobs.worker import Worker
from douyin_content_assistant.pipeline.runner import PipelineRunner


@dataclass
class AppContext:
    db: Database
    settings: SettingsStore
    assets: AssetRepository
    cli: DouyinCli
    pipeline: PipelineRunner
    scheduler: Scheduler | None
    worker: Worker | None
    data_dir: Path
    version: str
