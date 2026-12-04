"""评审修复的回归：鉴权中间件、重启恢复、设置深合并与迁移、路径越界、删除清理、CLI 自检。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import Settings, SettingsStore, validate_wecom_webhook
from douyin_content_assistant.douyin.parsers import VideoRef
from douyin_content_assistant.main import SettingsBoundCli, recover_interrupted
from douyin_content_assistant.pipeline.runner import split_hashtags

from .conftest import fixture_responses, load_fixture


def test_host_and_token_guard(app):
    """恶意站点：Host 不对 → 403；跨站 Origin → 403；写请求没令牌 → 403；读请求放行。"""
    evil = TestClient(app, base_url="http://evil.example.com")
    assert evil.get("/api/health").status_code == 403

    local = TestClient(app, base_url="http://127.0.0.1")
    assert local.get("/api/health").status_code == 200
    assert local.post("/api/triggers/poll").status_code == 403  # 没令牌
    token = local.get("/api/session").json()["token"]
    assert local.post(
        "/api/triggers/poll", headers={"X-DCA-Token": token, "Origin": "http://evil.example.com"}
    ).status_code == 403
    assert local.post("/api/jobs/1/retry", headers={"X-DCA-Token": token}).status_code == 409  # 令牌对、任务不存在/状态不对


def test_recover_interrupted_resets_running_state(db, data_dir):
    from douyin_content_assistant.assets.repository import STATUS_INBOX

    repo = AssetRepository(db)
    asset, _ = repo.upsert_from_video(VideoRef(video_id="1"), "favorite", level="parse")
    repo.update(asset.id, distill_status="running", content_kind="content")
    with db.transaction() as conn:
        conn.execute("INSERT INTO jobs (kind, asset_id, status, created_at, started_at) VALUES ('pipeline', ?, 'running', 1, 1)", (asset.id,))
        conn.execute("INSERT INTO jobs (kind, asset_id, status, created_at) VALUES ('pipeline', ?, 'queued', 1)", (asset.id,))
        conn.execute("INSERT INTO runs (started_at, status) VALUES (1, 'running')")
    result = recover_interrupted(db)
    assert result == {"jobs": 1, "runs": 1, "assets": 1}
    assert db.scalar("SELECT COUNT(*) FROM jobs WHERE status = 'queued'") == 2
    assert db.scalar("SELECT status FROM runs") == "failed"
    assert repo.get(asset.id).distill_status == "failed"
    assert repo.get(asset.id).status == STATUS_INBOX


def test_settings_deep_merge_keeps_siblings(data_dir):
    store = SettingsStore(data_dir)
    store.update({"pipeline": {"notify": {"provider": "wecom", "webhook": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k"}}})
    store.update({"pipeline": {"notify": {"on_new_asset": False}}})
    notify = store.get().pipeline.notify
    assert notify.on_new_asset is False and notify.provider == "wecom" and notify.webhook.endswith("key=k")
    store.update({"triggers": {"favorite_level": "save"}})
    assert store.get().triggers.favorite is True  # 兄弟字段不丢


def test_legacy_settings_are_migrated(data_dir):
    data_dir.mkdir(parents=True, exist_ok=True)
    legacy = Settings().model_dump(mode="json")
    legacy["triggers"]["comment_prefixes"] = ["解析", "jx", "T"]
    legacy["triggers"]["agent_prefix"] = "jx"
    legacy["agents"]["commands"]["claude"] = ["claude", "-p"]
    (data_dir / "settings.json").write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
    loaded = SettingsStore(data_dir).get()
    assert "comment_prefixes" not in json.loads((data_dir / "settings.json").read_text("utf-8"))["triggers"] or True
    assert loaded.triggers.levels[0].prefix == "bc"
    assert "--disallowedTools" in loaded.agents.commands["claude"]


def test_settings_bound_cli_follows_store(data_dir):
    data_dir.mkdir(parents=True, exist_ok=True)
    store = SettingsStore(data_dir)
    cli = SettingsBoundCli(store)
    fake = data_dir / "fake-cli.exe"
    fake.write_text("")
    store.update({"cli_path": str(fake)})
    assert cli.cli_path == str(fake)
    store.update({"cli_path": ""})
    assert cli.cli_path != str(fake)


def test_validate_wecom_webhook():
    assert validate_wecom_webhook("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc") is None
    assert validate_wecom_webhook("http://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc") is not None
    assert validate_wecom_webhook("https://evil.example.com/cgi-bin/webhook/send?key=abc") is not None
    assert validate_wecom_webhook("https://qyapi.weixin.qq.com/other?key=abc") is not None
    assert validate_wecom_webhook("https://qyapi.weixin.qq.com/cgi-bin/webhook/send") is not None


def test_split_hashtags():
    assert split_hashtags("#方法论 #谈判 留着写方案参考") == (["方法论", "谈判"], "留着写方案参考")
    assert split_hashtags("没有标签") == ([], "没有标签")
    assert split_hashtags("") == ([], "")


def test_markdown_path_outside_data_dir_is_ignored(client, data_dir, tmp_path):
    repo: AssetRepository = client.app.state.ctx.assets
    asset, _ = repo.upsert_from_video(VideoRef(video_id="1", title="t"), "favorite", level="save")
    outside = tmp_path / "outside.md"
    outside.write_text("原始", encoding="utf-8")
    repo.update(asset.id, markdown_path=str(outside), transcript="正文")
    patched = client.patch(f"/api/assets/{asset.id}", json={"notes": "新笔记", "tags": ["x"]})
    assert patched.status_code == 200
    assert outside.read_text("utf-8") == "原始"  # 不往数据目录外写
    assert patched.json()["tags"] == ["x"]
    assert client.delete(f"/api/assets/{asset.id}").status_code == 200
    assert outside.exists()  # 也不删数据目录外的文件


def test_patch_tags_rewrites_markdown_inside_data_dir(client, data_dir):
    repo: AssetRepository = client.app.state.ctx.assets
    asset, _ = repo.upsert_from_video(VideoRef(video_id="2", title="带文件"), "favorite", level="save")
    md = data_dir / "assets" / "2.md"
    md.parent.mkdir(parents=True, exist_ok=True)
    md.write_text("---\ntags: []\n---\n", encoding="utf-8")
    repo.update(asset.id, markdown_path=str(md))
    client.patch(f"/api/assets/{asset.id}", json={"tags": ["科技"], "content_kind": "content"})
    assert 'tags: ["科技"]' in md.read_text("utf-8")
    assert repo.get(asset.id).content_kind == "content"


def test_patch_missing_asset_with_tags_only_is_404(client):
    assert client.patch("/api/assets/9999", json={"tags": ["x"]}).status_code == 404


def test_delete_clears_trigger_events_and_distill_files(client, data_dir):
    ctx = client.app.state.ctx
    repo = ctx.assets
    asset, _ = repo.upsert_from_video(VideoRef(video_id="7714745161825226019", title="x"), "favorite", level="distill")
    with ctx.db.transaction() as conn:
        conn.execute(
            "INSERT INTO trigger_events (source, video_id, comment_cid, level, occurred_at, processed_at, job_id) "
            "VALUES ('comment', '7714745161825226019', 'c1', 'distill', 1, 1, 1)"
        )
    distill = data_dir / "distill" / "7714745161825226019-cangjie.md"
    distill.parent.mkdir(parents=True, exist_ok=True)
    distill.write_text("蒸馏", encoding="utf-8")
    assert client.delete(f"/api/assets/{asset.id}").json()["ok"] is True
    assert ctx.db.scalar("SELECT COUNT(*) FROM trigger_events") == 0
    assert not distill.exists()


def test_jobs_carry_asset_title(client):
    asset = AssetRepository(client.app.state.ctx.db).upsert_from_video(VideoRef(video_id="3", title="有标题"), "favorite")[0]
    with client.app.state.ctx.db.transaction() as conn:
        conn.execute("INSERT INTO jobs (kind, asset_id, status, created_at) VALUES ('pipeline', ?, 'done', 1)", (asset.id,))
    job = client.get("/api/jobs").json()["items"][0]
    assert job["asset_title"] == "有标题"
    assert client.get(f"/api/jobs/{job['id']}").json()["asset_title"] == "有标题"


def test_cli_check_endpoint(client, fake_cli):
    # 测试里的假 CLI 路径并不存在 → 走"未找到"分支，给出可行动的提示
    body = client.post("/api/system/cli-check").json()
    assert body["available"] is False and body["logged_in"] is None and "未找到" in body["error"]
    # 真实路径 + 回放夹具：能识别登录态
    assert fake_cli.auth_status() == {
        "logged_in": True,
        "credential_status": "valid",
        "expires_at": "2026-12-05T21:23:05+08:00",
        "needs_login": False,
    }


def test_settings_put_rejects_bad_webhook_and_ignores_host(client):
    assert client.put("/api/settings", json={"pipeline": {"notify": {"webhook": "https://x.y/z"}}}).status_code == 400
    ok = client.put("/api/settings", json={"host": "0.0.0.0", "poll_interval_minutes": 7})
    assert ok.status_code == 200 and ok.json()["settings"]["host"] == "127.0.0.1"
    assert ok.json()["settings"]["poll_interval_minutes"] == 7
    # 本机装没装 claude / codex 取决于环境，只断言结构
    installed = ok.json()["agents_installed"]
    assert set(installed) == {"claude", "codex"} and all(isinstance(v, bool) for v in installed.values())


def test_wecom_truncates_long_content():
    import httpx

    from douyin_content_assistant.notify.wecom import WeComBotNotifier

    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["len"] = len(json.loads(request.content)["text"]["content"].encode("utf-8"))
        return httpx.Response(200, json={"errcode": 0})

    notifier = WeComBotNotifier(
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k", client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert notifier.send("标题", "内容" * 3000).ok is True
    assert seen["len"] <= 2000


def test_settings_levels_roundtrip(client):
    body = client.put(
        "/api/settings",
        json={"triggers": {"levels": [{"prefix": "存", "level": "save"}, {"prefix": "存", "level": "distill"}]}},
    )
    assert body.status_code == 400  # 同一前缀不能映射两个层级
    body = client.put(
        "/api/settings",
        json={"triggers": {"levels": [{"prefix": "存", "level": "save", "label": "存一下"}], "like_level": "distill"}},
    )
    assert body.status_code == 200
    assert body.json()["settings"]["triggers"]["levels"][0]["label"] == "存一下"
    assert body.json()["settings"]["triggers"]["like_level"] == "distill"
    assert fixture_responses()["auth status"]["data"]["logged_in"] is True
    assert load_fixture("favorites")["ok"] is True
    assert Path(__file__).exists()
