"""应用装配与命令行入口。

`create_app` 是唯一的组装点：谁依赖谁在这里说清（见设计说明 §5）。测试可以注入假的 CLI / agent，
并以 `start_threads=False` 关掉后台线程。

安全边界：只监听本机；校验 Host 防 DNS rebinding；写请求必须带每次启动随机生成的令牌
（页面自己从 /api/session 取），恶意网页既读不到令牌也过不了自定义头的 CORS 预检。
"""

from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from douyin_content_assistant import __version__
from douyin_content_assistant.api.context import AppContext
from douyin_content_assistant.api.routes_assets import router as assets_router
from douyin_content_assistant.api.routes_assets import tags_router
from douyin_content_assistant.api.routes_system import router as system_router
from douyin_content_assistant.assets.repository import AssetRepository
from douyin_content_assistant.core.config import SettingsStore, default_data_dir
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.client import DouyinCli, resolve_cli_path
from douyin_content_assistant.jobs.scheduler import Scheduler
from douyin_content_assistant.jobs.worker import Worker
from douyin_content_assistant.notify.wecom import DynamicNotifier, Notifier
from douyin_content_assistant.pipeline.runner import JobRecord, PipelineRunner
from douyin_content_assistant.triggers.detector import TriggerDetector

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "::1"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class SettingsBoundCli(DouyinCli):
    """每次调用时按当前设置解析 CLI 路径，设置页改完立刻生效。"""

    def __init__(self, store: SettingsStore):
        super().__init__("")
        self._store = store

    @property
    def cli_path(self) -> str:  # type: ignore[override]
        return resolve_cli_path(self._store.get().cli_path)

    @cli_path.setter
    def cli_path(self, value: str) -> None:  # 父类构造函数会赋值，这里忽略
        return None


def _settings_bound_agents(store: SettingsStore):
    from douyin_content_assistant.agents.runner import AgentRunner

    class SettingsBoundAgents(AgentRunner):
        def __init__(self) -> None:
            super().__init__({})
            self._store = store

        @property
        def commands(self):  # type: ignore[override]
            return {k: list(v) for k, v in self._store.get().agents.commands.items()}

        @commands.setter
        def commands(self, value) -> None:
            pass

        @property
        def timeout_seconds(self) -> int:  # type: ignore[override]
            return self._store.get().agents.timeout_seconds

        @timeout_seconds.setter
        def timeout_seconds(self, value: int) -> None:
            pass

        @property
        def max_prompt_chars(self) -> int:  # type: ignore[override]
            return self._store.get().agents.max_prompt_chars

        @max_prompt_chars.setter
        def max_prompt_chars(self, value: int) -> None:
            pass

    return SettingsBoundAgents()


def default_web_dist() -> Path:
    """页面目录：源码树的 `web/dist`、PyInstaller 单文件解包目录里的 `web/dist`，或 exe 旁的 `web-dist`。"""
    here = Path(__file__).resolve().parent
    candidates = [
        Path(getattr(sys, "_MEIPASS", "")) / "web" / "dist",  # PyInstaller onefile 运行时目录
        here.parent.parent.parent / "web" / "dist",  # backend/src/<包>/main.py → 仓库根
        here.parent / "web" / "dist",  # 冻结后 <包>/main.py → 解包根
        Path(sys.executable).resolve().parent / "web-dist",  # onedir / 绿色版：exe 旁边
    ]
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return candidates[0]


FALLBACK_PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>抖音内容助手</title>
<body style="font-family:system-ui;padding:40px;line-height:1.8"><h1>页面资源缺失</h1>
<p>接口正常，但没有找到前端构建产物（web/dist）。
请在仓库里执行 <code>pnpm --dir web build</code> 后重新打包。</p></body>"""


def recover_interrupted(db: Database) -> dict:
    """进程重启后把上次被硬杀的任务收尾：running 的任务重新排队，运行记录与蒸馏状态标失败。"""
    stamp = int(time.time() * 1000)
    note = json.dumps(
        [{"ts": stamp, "stage": "log", "message": "进程重启，任务重新排队"}], ensure_ascii=False
    )
    with db.transaction() as conn:
        jobs = conn.execute(
            "UPDATE jobs SET status = 'queued', stage = '', log_json = ? WHERE status = 'running'", (note,)
        ).rowcount
        runs = conn.execute(
            "UPDATE runs SET status = 'failed', finished_at = ?, message = '进程重启，检查被中断' "
            "WHERE status = 'running'",
            (stamp,),
        ).rowcount
        assets = conn.execute(
            "UPDATE assets SET distill_status = 'failed' WHERE distill_status IN ('running', 'queued')"
        ).rowcount
    return {"jobs": jobs, "runs": runs, "assets": assets}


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
    recover_interrupted(db)
    assets = AssetRepository(db)
    cli = cli or SettingsBoundCli(settings_store)
    notifier = notifier or DynamicNotifier(settings_store)
    agents = agents if agents is not None else _settings_bound_agents(settings_store)
    pipeline = PipelineRunner(db, assets, cli, agents, notifier, settings_store, data_dir)
    detector = TriggerDetector(cli, db)

    scheduler: Scheduler | None = None
    worker: Worker | None = None
    if start_threads:
        scheduler = Scheduler(db, detector, assets, settings_store)
        worker = Worker(db, _make_handler(pipeline, settings_store, notifier))
        scheduler.start()
        worker.start()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        ctx = app.state.ctx
        if ctx.scheduler:
            ctx.scheduler.stop()
        if ctx.worker:
            ctx.worker.stop()

    app = FastAPI(title="抖音内容助手", version=__version__, lifespan=lifespan)
    app.state.token = secrets.token_urlsafe(24)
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
    else:

        @app.get("/", include_in_schema=False)
        def _fallback_page() -> HTMLResponse:
            return HTMLResponse(FALLBACK_PAGE)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0].strip("[]").lower()
        if host not in ALLOWED_HOSTS:
            return JSONResponse(status_code=403, content={"detail": "只接受本机访问"})
        if request.method in WRITE_METHODS:
            origin = request.headers.get("origin")
            if origin:
                try:
                    origin_host = (urlsplit(origin).hostname or "").lower()
                except ValueError:
                    origin_host = ""
                if origin_host not in ALLOWED_HOSTS:
                    return JSONResponse(status_code=403, content={"detail": "拒绝跨站写请求"})
            if request.headers.get("x-dca-token") != app.state.token:
                return JSONResponse(status_code=403, content={"detail": "缺少本机会话令牌"})
        return await call_next(request)

    return app


def _make_handler(pipeline: PipelineRunner, settings: SettingsStore, notifier: Notifier):
    """Worker 拿到任务后按类型分派；失败时按设置推企微。"""

    def handle(job: JobRecord) -> None:
        try:
            if job.kind == "pipeline":
                pipeline.run(job)
                return
            params = job.params or {}
            pipeline.run_distill(
                job, params.get("skill", "agent"), params.get("agent", "claude"), params.get("params", {})
            )
        except Exception as exc:
            if settings.get().pipeline.notify.on_job_failed:
                try:
                    notifier.send("抖音内容助手 · 任务失败", f"任务 #{job.id}：{str(exc)[:300]}")
                except Exception:  # 通知失败不能盖住原始错误
                    pass
            raise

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


def app_factory() -> FastAPI:
    """`uvicorn douyin_content_assistant.main:app_factory --factory` 的开发入口，数据目录用默认位置。"""
    return create_app(default_data_dir())


def _redirect_output_when_frozen(data_dir: Path) -> None:
    """打包成无控制台的 exe 后 stdout / stderr 是 None，日志落到数据目录，否则出错了看不到任何信息。"""
    if not getattr(sys, "frozen", False):
        return
    data_dir.mkdir(parents=True, exist_ok=True)
    log = open(data_dir / "app.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    sys.stdout = sys.stderr = log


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
    _redirect_output_when_frozen(args.data_dir)
    host = args.host or settings.host
    if host not in ALLOWED_HOSTS:
        print(f"只允许监听本机地址（{'/'.join(sorted(ALLOWED_HOSTS))}），当前：{host}", file=sys.stderr)
        return 2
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
