"""HTTP API：资产 / 标签 / 任务 / 设置 / 通知 / 状态 / 轮询。"""


from fastapi.testclient import TestClient

from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.douyin.client import DouyinCli
from douyin_content_assistant.jobs.scheduler import Scheduler
from douyin_content_assistant.triggers.detector import TriggerDetector

from .conftest import load_fixture


def seed(client: TestClient, video_id="7714745161825226019", title="世界想象史：赛博朋克"):
    repo: AssetRepository = client.app.state.ctx.assets
    from douyin_content_assistant.douyin.parsers import VideoRef

    asset, _ = repo.upsert_from_video(
        VideoRef(video_id=video_id, title=title, author_name="示例作者0", share_url="https://www.iesdouyin.com/share/video/x/"),
        "favorite",
    )
    repo.update(asset.id, transcript=load_fixture("video_text")["data"]["data"]["high_quality_text"], content_kind="content")
    return repo.get(asset.id)


def test_health_and_empty_states(client):
    assert client.get("/api/health").json()["ok"] is True
    body = client.get("/api/assets").json()
    assert body == {"items": [], "total": 0, "page": 1, "page_size": 50}
    assert client.get("/api/assets/999").status_code == 404
    assert client.get("/api/tags").json() == []


def test_list_search_detail_patch_delete(client):
    asset = seed(client)
    body = client.get("/api/assets", params={"q": "权力"}).json()
    assert body["total"] == 1 and body["items"][0]["id"] == asset.id
    assert body["items"][0]["transcript_chars"] > 100 and "transcript" not in body["items"][0]

    detail = client.get(f"/api/assets/{asset.id}").json()
    assert detail["transcript"].startswith("世界想象史") and detail["tags"] == []

    assert client.patch(f"/api/assets/{asset.id}", json={"status": "bogus"}).status_code == 400
    patched = client.patch(f"/api/assets/{asset.id}", json={"status": "read", "notes": "已读", "tags": ["科技", "科技"]})
    assert patched.status_code == 200
    assert patched.json()["status"] == "read" and patched.json()["tags"] == ["科技"]
    assert client.get("/api/assets", params={"status": "inbox"}).json()["total"] == 0
    assert client.get("/api/assets", params={"tag": "科技"}).json()["total"] == 1
    assert client.get("/api/tags").json() == [{"name": "科技", "count": 1}]

    md = client.get(f"/api/assets/{asset.id}/markdown")
    assert md.status_code == 200 and "## 转写" in md.text and "已读" in md.text

    assert client.delete(f"/api/assets/{asset.id}").json()["ok"] is True
    assert client.get(f"/api/assets/{asset.id}").status_code == 404


def test_export_json_and_markdown(client):
    seed(client)
    export = client.get("/api/assets/export", params={"format": "json"})
    payload = export.json()
    assert payload["count"] == 1 and "## 转写" in payload["assets"][0]["markdown"]
    md = client.get("/api/assets/export", params={"format": "md"})
    assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
    assert md.text.startswith("---")


def test_distill_job_validation_and_lifecycle(client):
    asset = seed(client)
    assert client.post(f"/api/assets/{asset.id}/distill", json={"skill": "none"}).status_code == 400
    assert client.post(f"/api/assets/{asset.id}/distill", json={"skill": "agent", "params": {}}).status_code == 400
    assert client.post(f"/api/assets/{asset.id}/distill", json={"skill": "cangjie", "agent": "nope"}).status_code == 400
    assert client.post(f"/api/assets/{asset.id}/distill", json={"skill": "agent", "params": {}}).status_code == 400
    created = client.post(f"/api/assets/{asset.id}/distill", json={"skill": "nuwa", "agent": "codex", "params": {"subject": "芒格"}})
    assert created.status_code == 202
    job = created.json()
    assert job["status"] == "queued" and job["params"]["params"] == {"subject": "芒格"}
    assert client.get(f"/api/assets/{asset.id}").json()["distill_status"] == "queued"
    assert client.get("/api/jobs").json()["total"] == 1
    assert client.get(f"/api/jobs/{job['id']}").json()["kind"] == "distill"
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 409  # 排队中不能重试


def test_settings_roundtrip_and_validation(client):
    settings = client.get("/api/settings").json()
    assert settings["settings"]["triggers"]["favorite"] is True
    assert settings["agents"] == ["claude", "codex"]
    assert set(settings["skills"]) == {"cangjie", "nuwa"}

    bad = client.put("/api/settings", json={"poll_interval_minutes": 0})
    assert bad.status_code == 400
    updated = client.put(
        "/api/settings",
        json={
            "triggers": {"like": True},
            "pipeline": {"distill": {"skill": "cangjie"}},
            "skills": {"cangjie_path": "Z:/nowhere/SKILL.md"},
        },
    )
    assert updated.status_code == 200
    body = updated.json()["settings"]
    assert body["triggers"]["like"] is True and body["triggers"]["favorite"] is True
    assert body["pipeline"]["distill"]["skill"] == "cangjie" and body["pipeline"]["classify"]["strategy"] == "heuristic"
    assert updated.json()["skills"]["cangjie"] is False


def test_notify_test_requires_config(client):
    assert client.post("/api/notify/test").status_code == 400
    bad = client.put("/api/settings", json={"pipeline": {"notify": {"provider": "wecom", "webhook": "https://bad.example.com"}}})
    assert bad.status_code == 400  # 非企微域名在保存时就拦下
    client.put("/api/settings", json={"pipeline": {"notify": {"provider": "wecom", "webhook": "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=bad"}}})
    result = client.post("/api/notify/test")
    assert result.status_code == 200 and result.json()["ok"] is False  # 格式不对按"未送达"返回，不 500


def test_status_and_poll(client):
    seed(client)
    status = client.get("/api/system/status").json()
    assert status["counts"]["total"] == 1 and status["scheduler"]["alive"] is False and status["worker"]["alive"] is False
    assert client.post("/api/triggers/poll").status_code == 503
    assert client.get("/api/runs").json() == []

    ctx = client.app.state.ctx
    ctx.scheduler = Scheduler(ctx.db, TriggerDetector(ctx.cli, ctx.db), ctx.assets, ctx.settings)
    run = client.post("/api/triggers/poll")
    assert run.status_code == 200 and run.json()["created"] == 3
    events = client.get("/api/triggers/events").json()
    assert len(events) == 3 and events[0]["asset_id"] is not None
    assert client.get("/api/runs").json()[0]["status"] == "ok"
    # 预置的那条资产与收藏夹具里的第一条是同一作品，所以总数是 3 而不是 4
    assert client.get("/api/system/status").json()["counts"]["total"] == 3


def test_app_uses_injected_fake_cli(client):
    ctx = client.app.state.ctx
    assert isinstance(ctx.cli, DouyinCli) and ctx.cli.cli_path == "fake-cli"
    assert ctx.cli.favorites(1)[0].video.title == "不买房结不了婚——我该怎么办？"
