"""应用装配与命令行入口。

`create_app` 是唯一的组装点：谁依赖谁在这里说清（见设计说明 §5）。测试可以注入假的 CLI / agent，
并以 `start_threads=False` 关掉后台线程。
"""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from douyin_content_assistant import __version__
from douyin_content_assistant.api.context import AppContext
from douyin_content_assistant.api.routes_assets import router as assets_router
from douyin_content_assistant.api.routes_assets import tags_router
from douyin_content_assistant.api.routes_system import router as system_router
from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore, default_data_dir
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli
from douyin_content_assistant.jobs.scheduler import Scheduler
from douyin_content_assistant.jobs.worker import Worker
from douyin_content_assistant.notify.wecom import DynamicNotifier, Notifier
from douyin_content_assistant.pipeline.runner import JobRecord, PipelineRunner
from douyin_content_assistant.triggers.detector import TriggerDetector


def default_web_dist() -> Path:
    """打包后的页面目录：仓库内 `web/dist`，或已安装包旁的 `web-dist`。"""
    here = Path(__file__).resolve().parent
    for candidate in (here.parent.parent.parent / "web" / "dist", here.parent / "web-dist"):
        if (candidate / "index.html").is_file():
            return candidate
    return here.parent.parent.parent / "web" / "dist"


def create_app(
    data_dir: Path,
    settings_store: SettingsStore | None = None,
    *,
    web_dist: Path | None = None,
    start_threads: bool = True,
    cli: DouyinCli | None = None,
    agents=None,
    notifier: Notifier | None = None,
) -> FastAPI:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    settings_store = settings_store or SettingsStore(data_dir)
    db = Database(data_dir / "douyin-content-assistant.db")
    settings = settings_store.get()
    assets = AssetRepository(db)
    cli = cli or DouyinCli(settings.cli_path)
    notifier = notifier or DynamicNotifier(settings_store)
    agents = agents if agents is not None else _default_agents(settings)
    pipeline = PipelineRunner(db, assets, cli, agents, notifier, settings_store, data_dir)
    detector = TriggerDetector(cli, db)

    scheduler: Scheduler | None = None
    worker: Worker | None = None
    if start_threads:
        scheduler = Scheduler(db, detector, assets, settings_store)
        worker = Worker(db, _make_handler(pipeline))
        scheduler.start()
        worker.start()

    app = FastAPI(title="抖音内容助手", version=__version__, lifespan=_lifespan)
    app.state.ctx = AppContext(
        db=db,
        settings=settings_store,
        assets=assets,
        cli=cli,
        pipeline=pipeline,
        scheduler=scheduler,
        worker=worker,
        data_dir=data_dir,
        version=__version__,
    )
    dist = Path(web_dist) if web_dist else default_web_dist()
    app.state.web_dist = dist
    app.include_router(system_router)
    app.include_router(assets_router)
    app.include_router(tags_router)
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")
    return app


@asynccontextmanager
async def _lifespan(app: FastAPI):
    yield
    ctx = app.state.ctx
    if ctx.scheduler:
        ctx.scheduler.stop()
    if ctx.worker:
        ctx.worker.stop()


def app_factory() -> FastAPI:
    """`uvicorn douyin_content_assistant.main:app_factory --factory` 的开发入口，数据目录用默认位置。"""
    return create_app(default_data_dir())


def _default_agents(settings):
    from douyin_content_assistant.agents.runner import AgentRunner

    return AgentRunner(settings.agents.commands, settings.agents.timeout_seconds)


def _make_handler(pipeline: PipelineRunner):
    """Worker 拿到任务后按类型分派；蒸馏任务的参数存在 jobs.params_json。"""

    def handle(job: JobRecord) -> None:
        if job.kind == "pipeline":
            pipeline.run(job)
            return
        params = job.params or {}
        pipeline.run_distill(
            job, params.get("skill", "agent"), params.get("agent", "claude"), params.get("params", {})
        )

    return handle


def _wait_until_ready(url: str, timeout: float = 15.0) -> bool:
    import httpx

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/api/health", timeout=1).status_code == 200:
                return True
        except httpx.HTTPError:
            time.sleep(0.2)
    return False


def _pywebview_available() -> bool:
    try:
        import webview  # noqa: F401
    except ImportError:
        return False
    return True


def _open_window(url: str) -> bool:
    """用 pywebview 开一个原生窗口并阻塞到关闭；没装 pywebview 返回 False。"""
    try:
        import webview
    except ImportError:
        return False
    webview.create_window("抖音内容助手", url, width=1280, height=840, min_size=(900, 600))
    webview.start()
    return True


def _open_browser_when_ready(url: str) -> None:
    if _wait_until_ready(url):
        webbrowser.open(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="douyin-content-assistant", description="抖音内容助手")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir(), help="数据目录")
    parser.add_argument("--host", default=None, help="覆盖设置里的监听地址")
    parser.add_argument("--port", type=int, default=None, help="覆盖设置里的监听端口")
    parser.add_argument("--web-dist", type=Path, default=None, help="前端构建产物目录")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开任何界面")
    parser.add_argument(
        "--window", action="store_true", help="强制原生窗口（需要 pywebview；默认装了就用窗口）"
    )
    parser.add_argument("--browser", action="store_true", help="强制用浏览器，即使装了 pywebview")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args(argv)

    settings_store = SettingsStore(args.data_dir)
    settings = settings_store.get()
    host = args.host or settings.host
    port = args.port or settings.port
    url = f"http://{host}:{port}"
    use_window = args.window or (not args.browser and _pywebview_available())

    # 单实例：已有服务在跑就只把界面叫出来，不抢端口、不开第二套后台线程
    if _wait_until_ready(url, timeout=1.5):
        if not args.no_browser:
            if not (use_window and _open_window(url)):
                webbrowser.open(url)
        return 0

    app = create_app(args.data_dir, settings_store, web_dist=args.web_dist)

    if use_window:
        if not _pywebview_available():
            print(
                "未安装 pywebview：uv sync --directory backend --extra desktop 后再用 --window，"
                "本次改为浏览器。"
            )
        else:
            import uvicorn

            server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level=args.log_level))
            threading.Thread(target=server.run, daemon=True).start()
            if not _wait_until_ready(url, timeout=20):
                print("本地服务启动失败，请查看上方日志。")
                return 1
            _open_window(url)
            server.should_exit = True  # 窗口关了就让服务收尾，进程随之退出
            return 0

    if not args.no_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()

    import uvicorn

    uvicorn.run(app, host=host, port=port, log_level=args.log_level)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
