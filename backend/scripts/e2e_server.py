"""端到端冒烟用的本地服务：假 CLI（回放脱敏夹具）+ 假 agent + 预置资产 + 托管前端构建产物。

只监听 127.0.0.1:18799，数据目录在临时目录下，不碰真实 CLI 与登录态。
用法（在仓库根目录）：uv run --directory backend python scripts/e2e_server.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "src"))

import uvicorn  # noqa: E402

from douyin_content_assistant.agents.runner import FakeAgent  # noqa: E402
from douyin_content_assistant.douyin.client import DouyinCli  # noqa: E402
from douyin_content_assistant.main import create_app  # noqa: E402

FIXTURES = BACKEND / "tests" / "fixtures"
CONTENT_VIDEO_ID = "7714745161825226019"
VISUAL_TEXT = "舞蹈片段\n画面中舞者随音乐起舞。\nhttps://example.com/k1.jpg\n镜头切换到全身动作。\n"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))


def runner(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """按子命令回放夹具；`video text` 按作品 ID 区分内容视频与纯画面视频。"""
    sub = argv[1:3]
    payload: object
    if sub == ["user", "favorites"]:
        payload = load("favorites")
    elif sub == ["user", "likes"]:
        payload = load("likes")
    elif sub == ["history", "comment"]:
        payload = load("history_comment")
    elif sub == ["video", "get"]:
        payload = load("video_get")
    elif sub == ["auth", "status"]:
        payload = load("auth_status")
    elif sub == ["video", "text"]:
        video_id = argv[argv.index("--video-id") + 1]
        payload = (
            load("video_text")
            if video_id == CONTENT_VIDEO_ID
            else {"ok": True, "data": {"data": {"high_quality_text": VISUAL_TEXT}}}
        )
    else:
        payload = {"ok": False, "error": {"code": "E2E", "message": f"未预置命令 {sub}"}}
    return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(payload, ensure_ascii=False), stderr="")


def main() -> None:
    data_dir = Path(tempfile.mkdtemp(prefix="dca-e2e-"))
    app = create_app(
        data_dir,
        web_dist=BACKEND.parent / "web" / "dist",
        start_threads=True,
        cli=DouyinCli("fake-cli", runner=runner),
        agents=FakeAgent("# 蒸馏结果\n\n- 来自假 agent 的要点一\n- 要点二"),
    )
    app.state.ctx.scheduler.poll_once()
    uvicorn.run(app, host="127.0.0.1", port=18799, log_level="warning")


if __name__ == "__main__":
    main()
