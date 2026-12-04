"""测试装配：临时数据目录、假 CLI（回放脱敏夹具）、假 agent、关闭后台线程的应用。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from douyin_content_assistant.agents.runner import FakeAgent
from douyin_content_assistant.core.config import SettingsStore
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, python_runner
from douyin_content_assistant.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))


def fixture_responses() -> dict[str, object]:
    """按子命令名索引夹具；键与 python_runner 的 "user favorites" 这类前缀对应。"""
    return {
        "user favorites": load_fixture("favorites"),
        "user likes": load_fixture("likes"),
        "history comment": load_fixture("history_comment"),
        "video text": load_fixture("video_text"),
        "video get": load_fixture("video_get"),
        "auth status": load_fixture("auth_status"),
    }


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def db(tmp_path) -> Database:
    return Database(tmp_path / "dca.db")


@pytest.fixture
def settings_store(data_dir) -> SettingsStore:
    data_dir.mkdir(parents=True, exist_ok=True)
    return SettingsStore(data_dir)


@pytest.fixture
def fake_cli() -> DouyinCli:
    return DouyinCli("fake-cli", runner=python_runner(fixture_responses()))


@pytest.fixture
def fake_agent() -> FakeAgent:
    return FakeAgent("# 蒸馏结果\n\n- 要点一\n- 要点二\n")


@pytest.fixture
def app(data_dir, fake_cli, fake_agent):
    return create_app(
        data_dir,
        SettingsStore(data_dir),
        web_dist=data_dir / "no-web",
        start_threads=False,
        cli=fake_cli,
        agents=fake_agent,
    )


@pytest.fixture
def client(app) -> TestClient:
    # 服务只认本机 Host；写请求要带会话令牌，和页面行为一致
    client = TestClient(app, base_url="http://127.0.0.1")
    client.headers["X-DCA-Token"] = client.get("/api/session").json()["token"]
    return client
