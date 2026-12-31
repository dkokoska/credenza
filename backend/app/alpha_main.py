"""Standalone FastAPI entrypoint for Alpha (:8085).

Shares the exact same ``app.apps.stocks`` code and ``backend/alpha.db`` database
as embedded Credenza (:8080), while scoping core settings/Metis/Live Voice/scheduler
strictly to Alpha and serving ``frontend/dist-alpha/``.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
import logging
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("yfinance.scrapers.quote").setLevel(logging.CRITICAL)
import os
from pathlib import Path
import sqlite3

# Declare standalone Alpha scope before importing suite core modules.
os.environ.setdefault("ALPHA_STANDALONE", "1")

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .apps.stocks import db as stocks_db
from .apps.stocks.routers import (
    academy,
    ai,
    endgame,
    insider,
    markets,
    metis_portfolio,
    news,
    portfolio,
    prebuy,
    pt_builder,
    settings,
    stocks,
    youtube,
)
from .core import alpha_lock, curated_lists_router, database, metis_router, system_router, agent_router
from .core.agent_toolkits import register_builtin_app_agents
from .core.database import get_connection, init_db
from .core.live_router import router as live_router
from .core.llm import reset_active_llm_app, set_active_llm_app
from .core.metis_telegram import start_telegram_poller, stop_telegram_poller
from .core.scheduler import start_background_scheduler, stop_background_scheduler
from .core.server_control import (
    clear_runtime_handles,
    get_health_payload,
    register_runtime_handles,
)

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ALPHA_CORE_DB_PATH = BACKEND_DIR / "alpha_core.db"
_BOOTSTRAP_SENTINEL = "__alpha_core_bootstrapped_v1"

_ALPHA_CORE_BOOTSTRAP_KEYS = (
    "gemini_api_key",
    "firecrawl_api_key",
    "finnhub_api_key",
    "gemini_model",
    "gemini_live_model",
    "local_llm_enabled",
    "local_llm_url",
    "local_llm_model",
    "local_llm_routing",
    "ui_theme",
    "market_refresh_schedule",
)

_PATH_APP_PREFIXES = (
    ("/api/metis/", "metis"),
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


def configure_standalone_db_paths() -> None:
    """Point core DB to alpha_core.db and Alpha DB to alpha.db unless overridden."""
    env_data_dir = os.environ.get("ALPHA_DATA_DIR", "").strip()
    env_alpha_core = os.environ.get("ALPHA_CORE_DB_PATH", "").strip()
    env_alpha = os.environ.get("ALPHA_DB_PATH", "").strip()

    data_dir: Path | None = None
    if env_data_dir:
        data_dir = Path(env_data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)

    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    if testing_mode:
        # Respect explicit test monkeypatches (e.g., pytest tmp_path DB files)
        if env_alpha_core:
            database.DB_PATH = Path(env_alpha_core)
        elif data_dir is not None:
            database.DB_PATH = data_dir / "alpha_core.db"

        if env_alpha:
            stocks_db.ALPHA_DB_PATH = Path(env_alpha)
        elif data_dir is not None:
            stocks_db.ALPHA_DB_PATH = data_dir / "alpha.db"
        return

    if env_alpha_core:
        database.DB_PATH = Path(env_alpha_core)
    elif data_dir is not None:
        database.DB_PATH = data_dir / "alpha_core.db"
    else:
        database.DB_PATH = DEFAULT_ALPHA_CORE_DB_PATH

    if env_alpha:
        stocks_db.ALPHA_DB_PATH = Path(env_alpha)
    elif data_dir is not None:
        stocks_db.ALPHA_DB_PATH = data_dir / "alpha.db"
    else:
        stocks_db.ALPHA_DB_PATH = stocks_db.DEFAULT_ALPHA_DB_PATH


def _bootstrap_alpha_core_settings(source_db_path: Path | None = None) -> int:
    """One-time non-destructive copy of LLM/theme/schedule prefs from stockpicker.db."""
    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    if testing_mode and source_db_path is None:
        return 0
    src = Path(source_db_path) if source_db_path is not None else Path(database.DEFAULT_DB_PATH)
    if not src.exists():
        return 0
    if src.resolve() == Path(database.DB_PATH).resolve():
        return 0

    copied = 0
    conn = get_connection()
    try:
        sentinel = conn.execute(
            "SELECT value FROM core_settings WHERE key = ?",
            (_BOOTSTRAP_SENTINEL,),
        ).fetchone()
        if sentinel is not None:
            return 0

        existing_key_row = conn.execute(
            "SELECT value FROM core_settings WHERE key = 'gemini_api_key'"
        ).fetchone()
        existing_key = ""
        if existing_key_row is not None:
            try:
                existing_key = str(json.loads(existing_key_row["value"]) or "").strip()
            except Exception:
                existing_key = str(existing_key_row["value"] or "").strip()

        if not existing_key:
            src_uri = f"file:{src.resolve().as_posix()}?mode=ro"
            src_conn = sqlite3.connect(src_uri, uri=True, timeout=15.0)
            src_conn.row_factory = sqlite3.Row
            try:
                has_tbl = src_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='core_settings'"
                ).fetchone()
                if has_tbl is not None:
                    placeholders = ",".join("?" for _ in _ALPHA_CORE_BOOTSTRAP_KEYS)
                    rows = src_conn.execute(
                        f"SELECT key, value FROM core_settings WHERE key IN ({placeholders})",
                        _ALPHA_CORE_BOOTSTRAP_KEYS,
                    ).fetchall()
                    for r in rows:
                        conn.execute(
                            "INSERT INTO core_settings (key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                            (r["key"], r["value"]),
                        )
                        copied += 1
            finally:
                src_conn.close()

        conn.execute(
            "INSERT INTO core_settings (key, value) VALUES (?, 'true') "
            "ON CONFLICT(key) DO UPDATE SET value = 'true'",
            (_BOOTSTRAP_SENTINEL,),
        )
        conn.commit()
    except Exception as exc:
        logger.debug("Alpha core settings bootstrap skipped: %s", exc)
    finally:
        conn.close()
    return copied


configure_standalone_db_paths()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_standalone_db_paths()
    init_db()
    stocks_db.init_alpha_db()
    _bootstrap_alpha_core_settings()
    stocks_db.ensure_alpha_seeded()

    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    scheduler_tasks = [] if testing_mode else start_background_scheduler()
    telegram_task = None if testing_mode else start_telegram_poller()
    register_runtime_handles(scheduler_tasks, telegram_task, running=not testing_mode)
    try:
        yield
    finally:
        clear_runtime_handles()
        await stop_telegram_poller(telegram_task)
        await stop_background_scheduler(scheduler_tasks)


app = FastAPI(title="Alpha Standalone API", version="1.0.0", lifespan=lifespan)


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
        conn = get_connection()
        try:
            alpha_unlocked = alpha_lock.is_alpha_unlocked_for_cookie(
                conn,
                request.cookies.get(alpha_lock.ALPHA_SESSION_COOKIE),
                client_host=request.client.host if request.client else None,
                headers=request.headers,
            )
        finally:
            conn.close()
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
        "http://localhost:5174",
        "http://127.0.0.1:5174",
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
app.include_router(agent_router.router)
app.include_router(curated_lists_router.router)
app.include_router(live_router)
app.include_router(pt_builder.router)
app.include_router(metis_portfolio.router)
app.include_router(stocks.router)
app.include_router(insider.router)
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


FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist-alpha"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="alpha_frontend_assets")

    _dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_alpha_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            if candidate.is_relative_to(_dist_root) and candidate.is_file():
                if full_path in ("manifest-alpha.webmanifest", "manifest.webmanifest"):
                    return FileResponse(candidate, media_type="application/manifest+json")
                if full_path in ("alpha-favicon.svg", "favicon.ico"):
                    return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
                if full_path == "sw.js":
                    return FileResponse(
                        candidate,
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"},
                    )
                return FileResponse(candidate)
        index_file = _dist_root / "index.html"
        if not index_file.exists():
            index_file = _dist_root / "alpha.html"
        return FileResponse(index_file, headers={"Cache-Control": "no-store"})
