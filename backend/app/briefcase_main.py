"""Standalone FastAPI entrypoint for Briefcase (:8086).

Scopes core settings, Metis/Whisper, Live Voice, and background scheduler
strictly to Briefcase (OSINT, active theaters, homeland watch, dossiers) with
zero Alpha, Chef, Darkroom, Sidequest, Wayfinder, Tube, Bullpen, or plugin data,
and serves ``frontend/dist-briefcase/``.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3

# Declare standalone Briefcase scope before importing suite core modules.
os.environ.setdefault("BRIEFCASE_STANDALONE", "1")

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .apps.sitroom.router import router as sitroom_router
from .core import agent_router, database, metis_router, system_router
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
DEFAULT_BRIEFCASE_DB_PATH = BACKEND_DIR / "briefcase.db"
_BOOTSTRAP_SENTINEL = "__briefcase_core_bootstrapped_v1"

_BRIEFCASE_CORE_BOOTSTRAP_KEYS = (
    "gemini_api_key",
    "firecrawl_api_key",
    "gemini_model",
    "gemini_live_model",
    "local_llm_enabled",
    "local_llm_url",
    "local_llm_model",
    "local_llm_routing",
    "ui_theme",
)

_PATH_APP_PREFIXES = (
    ("/api/metis/", "metis"),
    ("/api/sitroom/", "sitroom"),
)


def configure_standalone_db_paths() -> None:
    """Point core DB to briefcase.db unless overridden via env vars."""
    env_data_dir = os.environ.get("BRIEFCASE_DATA_DIR", "").strip()
    env_briefcase_db = os.environ.get("BRIEFCASE_DB_PATH", "").strip()

    data_dir: Path | None = None
    if env_data_dir:
        data_dir = Path(env_data_dir)
        data_dir.mkdir(parents=True, exist_ok=True)

    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    if testing_mode:
        if env_briefcase_db:
            database.DB_PATH = Path(env_briefcase_db)
        elif data_dir is not None:
            database.DB_PATH = data_dir / "briefcase.db"
        return

    if env_briefcase_db:
        database.DB_PATH = Path(env_briefcase_db)
    elif data_dir is not None:
        database.DB_PATH = data_dir / "briefcase.db"
    else:
        database.DB_PATH = DEFAULT_BRIEFCASE_DB_PATH


def _bootstrap_briefcase_core_settings(source_db_path: Path | None = None) -> int:
    """One-time non-destructive copy of LLM/theme prefs from stockpicker.db."""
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
                    placeholders = ",".join("?" for _ in _BRIEFCASE_CORE_BOOTSTRAP_KEYS)
                    rows = src_conn.execute(
                        f"SELECT key, value FROM core_settings WHERE key IN ({placeholders})",
                        _BRIEFCASE_CORE_BOOTSTRAP_KEYS,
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
        logger.debug("Briefcase core settings bootstrap skipped: %s", exc)
    finally:
        conn.close()
    return copied


configure_standalone_db_paths()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_standalone_db_paths()
    init_db()
    _bootstrap_briefcase_core_settings()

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


app = FastAPI(title="Briefcase Standalone API", version="1.0.0", lifespan=lifespan)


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


_ACCESS_COOKIE_NAME = "briefcase_token"
_ACCESS_EXEMPT_PATHS = frozenset(
    {
        "/api/health",
        "/api/system/access-status",
        "/api/system/access-unlock",
    }
)


def _configured_access_token() -> str:
    return os.environ.get("BRIEFCASE_ACCESS_TOKEN", "").strip()


def _extract_request_token(request: Request) -> str:
    auth = (request.headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    header_tok = (request.headers.get("x-briefcase-token") or "").strip()
    if header_tok:
        return header_tok
    return (request.cookies.get(_ACCESS_COOKIE_NAME) or "").strip()


def _is_access_authorized(request: Request) -> bool:
    expected = _configured_access_token()
    if not expected:
        return True
    provided = _extract_request_token(request)
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


@app.middleware("http")
async def _bind_active_llm_app(request: Request, call_next):
    path = request.url.path or ""
    if (
        path.startswith("/api/")
        and path not in _ACCESS_EXEMPT_PATHS
        and request.method.upper() != "OPTIONS"
        and not _is_access_authorized(request)
    ):
        return JSONResponse(
            status_code=401,
            content={"detail": "Briefcase access token required."},
        )
    app_id = _infer_app_id_from_path(path)
    token = set_active_llm_app(app_id)
    try:
        response = await call_next(request)
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response
    finally:
        reset_active_llm_app(token)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5175",
        "http://127.0.0.1:5175",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_builtin_app_agents()

app.include_router(system_router.router)
app.include_router(metis_router.router)
app.include_router(agent_router.router)
app.include_router(live_router)
app.include_router(sitroom_router)


@app.get("/api/health")
def health():
    return get_health_payload()


@app.get("/api/system/access-status")
def access_status(request: Request):
    protected = bool(_configured_access_token())
    return {
        "protected": protected,
        "unlocked": _is_access_authorized(request),
    }


@app.post("/api/system/access-unlock")
async def access_unlock(request: Request):
    expected = _configured_access_token()
    if not expected:
        return {"protected": False, "unlocked": True}
    try:
        body = await request.json()
    except Exception:
        body = {}
    provided = str((body or {}).get("token") or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid access token.")
    resp = JSONResponse(content={"protected": True, "unlocked": True})
    resp.set_cookie(
        key=_ACCESS_COOKIE_NAME,
        value=expected,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return resp


FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist-briefcase"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="briefcase_frontend_assets")

    _dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_briefcase_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            if candidate.is_relative_to(_dist_root) and candidate.is_file():
                if full_path == "sw.js":
                    return FileResponse(
                        candidate,
                        media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"},
                    )
                return FileResponse(candidate)
        index_file = _dist_root / "index.html"
        if not index_file.exists():
            index_file = _dist_root / "briefcase.html"
        return FileResponse(index_file, headers={"Cache-Control": "no-store"})
