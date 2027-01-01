import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timezone
import logging
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("yfinance.scrapers.quote").setLevel(logging.CRITICAL)
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .apps.baseball.router import router as baseball_router
from .apps.chef.db import init_chef_db
from .apps.chef.router import router as chef_router
from .apps.sitroom.router import router as sitroom_router
from .apps.watchroom.firetv import clear_firetv_sessions
from .apps.watchroom.googletv import clear_googletv_sessions
from .apps.watchroom.router import router as watchroom_router
from .apps.reel.db import init_reel_db
from .apps.reel.router import router as reel_router
from .apps.trips.db import init_trips_db
from .apps.trips.router import router as trips_router
from .apps.games.db import init_games_db
from .apps.games.router import router as games_router
from .apps.photos.db import init_photos_db
from .apps.photos.router import router as photos_router
from .apps.sidequest.db import init_sidequest_db
from .apps.sidequest.router import router as sidequest_router
from .apps.stocks.db import ensure_alpha_seeded, init_alpha_db
from .apps.stocks.routers import academy, ai, endgame, insider, markets, metis_portfolio, news, portfolio, prebuy, pt_builder, settings, stocks, youtube
from .core import agent_router, alpha_lock, curated_lists_router, metis_router, spotify_router, system_router, twitch_relay
from .core.agent_toolkits import register_builtin_app_agents
from .core.backup_vault import start_backup_scheduler, stop_backup_scheduler
from .core.database import get_connection, get_core_settings, init_db
from .core.llm import reset_active_llm_app, set_active_llm_app
from .core.live_router import router as live_router
from .core.metis_telegram import start_telegram_poller, stop_telegram_poller
from .core.plugins import discover_app_plugins
from .core.scheduler import start_background_scheduler, stop_background_scheduler
from .core.server_control import (
    clear_runtime_handles,
    get_health_payload,
    register_runtime_handles,
)

logger = logging.getLogger(__name__)


def _should_run_stocks_refresh(conn) -> bool:
    core_cfg = get_core_settings(conn)
    enabled_apps = core_cfg.get("enabled_apps") or {}
    background_jobs = core_cfg.get("background_jobs") or {}
    return bool(
        enabled_apps.get("stocks", True)
        and background_jobs.get("stocks_watchlist_refresh", True)
    )


def _should_run_sitroom_refresh(conn) -> bool:
    core_cfg = get_core_settings(conn)
    enabled_apps = core_cfg.get("enabled_apps") or {}
    background_jobs = core_cfg.get("background_jobs") or {}
    return bool(
        enabled_apps.get("sitroom", True)
        and background_jobs.get("sitroom_intel_refresh", True)
    )


def _should_run_local_job(conn, app_id: str, job_id: str) -> bool:
    core_cfg = get_core_settings(conn)
    enabled_apps = core_cfg.get("enabled_apps") or {}
    background_jobs = core_cfg.get("background_jobs") or {}
    return bool(
        core_cfg.get("local_llm_enabled", False)
        and enabled_apps.get(app_id, True)
        and background_jobs.get(job_id, False)
    )


async def _background_refresh_loop():
    """Backward-compatible placeholder retained for existing test monkeypatches."""
    return


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    init_alpha_db()
    init_chef_db()
    init_trips_db()
    init_games_db()
    init_sidequest_db()
    init_reel_db()
    for _plugin in discover_app_plugins():
        for _init_fn in _plugin.init_dbs:
            _init_fn()
    try:
        init_photos_db()
    except Exception as exc:
        logger.warning("Darkroom photos vault deferred initialization: %s", exc)
    ensure_alpha_seeded()

    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    scheduler_tasks = [] if testing_mode else start_background_scheduler()
    telegram_task = None if testing_mode else start_telegram_poller()
    backup_task = None if testing_mode else start_backup_scheduler()
    register_runtime_handles(scheduler_tasks, telegram_task, running=not testing_mode)
    async with AsyncExitStack() as exit_stack:
        if _MNEMOSYNE_MCP_INSTANCE is not None:
            try:
                await exit_stack.enter_async_context(_MNEMOSYNE_MCP_INSTANCE.session_manager.run())
            except Exception as exc:
                logger.warning("Mnemosyne MCP session_manager skipped: %s", exc)
        try:
            yield
        finally:
            clear_runtime_handles()
            await stop_backup_scheduler(backup_task)
            await stop_telegram_poller(telegram_task)
            await stop_background_scheduler(scheduler_tasks)
            clear_firetv_sessions()
            clear_googletv_sessions()


app = FastAPI(title="Credenza API", version="1.0.0", lifespan=lifespan)

_PATH_APP_PREFIXES = (
    ("/api/metis/", "metis"),
    ("/api/baseball/", "baseball"),
    ("/api/chef/", "chef"),
    ("/api/sitroom/", "sitroom"),
    ("/api/watchroom/", "watchroom"),
    ("/api/reel/", "reel"),
    ("/api/trips/", "trips"),
    ("/api/games/", "games"),
    ("/api/photos/", "photos"),
    ("/api/sidequest/", "sidequest"),
    *(
        (prefix, _plugin.app_id)
        for _plugin in discover_app_plugins()
        for prefix in _plugin.api_prefixes
    ),
    ("/api/stocks/", "stocks"),
    ("/api/portfolio/", "stocks"),
    ("/api/endgame/", "stocks"),
    ("/api/prebuy/", "stocks"),
    ("/api/markets/", "stocks"),
    ("/api/news/", "stocks"),
    ("/api/insider/", "stocks"),
    ("/api/youtube/", "stocks"),
    ("/api/ai/", "stocks"),
)


def _infer_app_id_from_path(path: str) -> str:
    clean = (path or "").strip().lower()
    if clean.startswith("/api/agents/"):
        parts = clean[len("/api/agents/") :].split("/", 1)
        if parts and parts[0]:
            return parts[0]
    for prefix, app_id in _PATH_APP_PREFIXES:
        if clean == prefix.rstrip("/") or clean.startswith(prefix):
            return app_id
    return ""


@app.middleware("http")
async def _bind_active_llm_app(request: Request, call_next):
    path = request.url.path or ""
    app_id = _infer_app_id_from_path(path)
    token = set_active_llm_app(app_id)
    if path.startswith("/assets/"):
        alpha_unlocked = True
    else:
        alpha_unlocked = alpha_lock.is_alpha_unlocked_fast(
            request.cookies.get(alpha_lock.ALPHA_SESSION_COOKIE),
            client_host=request.client.host if request.client else None,
            headers=request.headers,
        )
    alpha_tok = alpha_lock.set_alpha_unlocked_context(alpha_unlocked)
    try:
        if request.method != "OPTIONS" and not alpha_unlocked and alpha_lock.is_alpha_api_path(path):
            return JSONResponse(
                status_code=423,
                content={"detail": "Alpha is locked. Enter your PIN to unlock.", "alpha_locked": True},
            )
        response = await call_next(request)
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response
    finally:
        alpha_lock.reset_alpha_unlocked_context(alpha_tok)
        reset_active_llm_app(token)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_builtin_app_agents()

app.include_router(alpha_lock.router)
app.include_router(system_router.router)
app.include_router(metis_router.router)
app.include_router(spotify_router.router)
app.include_router(agent_router.router)
app.include_router(curated_lists_router.router)
app.include_router(live_router)
app.include_router(twitch_relay.router)
app.include_router(pt_builder.router)
app.include_router(metis_portfolio.router)
app.include_router(stocks.router)
app.include_router(insider.router)
app.include_router(baseball_router)
app.include_router(chef_router)
app.include_router(sitroom_router)
app.include_router(watchroom_router)
app.include_router(reel_router)
app.include_router(trips_router)
app.include_router(games_router)
app.include_router(photos_router)
app.include_router(sidequest_router)
for _plugin in discover_app_plugins():
    if _plugin.get_router is not None:
        _plugin_router = _plugin.get_router()
        if _plugin_router is not None:
            app.include_router(_plugin_router)
app.include_router(markets.router)
app.include_router(news.router)
app.include_router(youtube.router)
app.include_router(academy.router)
app.include_router(ai.router)
app.include_router(portfolio.router)
app.include_router(endgame.router)
app.include_router(prebuy.router)
app.include_router(settings.router)


@app.get("/api/health")
def health():
    return get_health_payload()


_MNEMOSYNE_MCP_INSTANCE = None
try:
    from .core.metis_mcp import create_mnemosyne_mcp_http_app, mcp as _mnemo_mcp

    _MNEMOSYNE_MCP_INSTANCE = _mnemo_mcp
    app.mount("/mcp/mnemosyne", create_mnemosyne_mcp_http_app())
except Exception as _mcp_exc:
    logger.warning("Mnemosyne MCP HTTP mount disabled: %s", _mcp_exc)


FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend_assets")

    _dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/") or full_path == "mcp" or full_path.startswith("mcp/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            if candidate.is_relative_to(_dist_root) and candidate.is_file():
                if full_path == "manifest.webmanifest":
                    return FileResponse(candidate, media_type="application/manifest+json")
                if full_path == "sw.js":
                    return FileResponse(
                        candidate,
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"},
                    )
                return FileResponse(candidate)
        return FileResponse(_dist_root / "index.html", headers={"Cache-Control": "no-store"})
