import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .apps.baseball.media import run_local_player_badge_tagger
from .apps.baseball.router import router as baseball_router
from .apps.essays.router import router as essays_router
from .apps.sitroom.ai_brief import run_local_osint_triage
from .apps.sitroom.intel import warm_sitroom_caches
from .apps.sitroom.router import router as sitroom_router
from .apps.watchroom.firetv import clear_firetv_sessions
from .apps.watchroom.googletv import clear_googletv_sessions
from .apps.watchroom.router import router as watchroom_router
from .apps.trips.db import init_trips_db
from .apps.trips.router import router as trips_router
from .apps.games.db import init_games_db
from .apps.games.router import router as games_router
from .apps.sidequest.db import init_sidequest_db
from .apps.sidequest.router import router as sidequest_router
from .apps.stocks.ai import generate_local_watchlist_digest
from .apps.stocks.durability import backfill_baseline_price_targets
from .apps.stocks.market_data import refresh_watchlist_stocks
from .apps.stocks.routers import ai, endgame, insider, markets, news, portfolio, prebuy, settings, stocks, youtube
from .apps.stocks.schema import get_settings
from .apps.stocks.scoring import rescore_all_stocks
from .apps.stocks.sp500_seeder import seed_sp500_into_db
from .core import agent_router, spotify_router, system_router
from .core.agent_toolkits import register_builtin_app_agents
from .core.database import get_connection, get_core_settings, init_db
from .core.llm import reset_active_llm_app, set_active_llm_app
from .core.live_router import router as live_router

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


def _get_refresh_interval_minutes() -> int:
    conn = get_connection()
    try:
        cfg = get_settings(conn)
        return max(1, int(cfg.get("refresh_interval_minutes", 15)))
    finally:
        conn.close()


def _run_scheduled_stocks_refresh() -> None:
    conn = get_connection()
    try:
        if _should_run_stocks_refresh(conn):
            refresh_watchlist_stocks(conn)
    finally:
        conn.close()


def _run_scheduled_sitroom_refresh() -> None:
    conn = get_connection()
    try:
        if _should_run_sitroom_refresh(conn):
            warm_sitroom_caches(conn)
    finally:
        conn.close()


async def _sitroom_background_refresh_loop():
    try:
        await asyncio.sleep(20)
        while True:
            try:
                await asyncio.to_thread(_run_scheduled_sitroom_refresh)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Background sitroom intel refresh failed")
            await asyncio.sleep(600)
    except asyncio.CancelledError:
        return


def _run_scheduled_sitroom_local_triage() -> None:
    conn = get_connection()
    try:
        if _should_run_local_job(conn, "sitroom", "sitroom_local_triage"):
            run_local_osint_triage(conn, force=True)
    finally:
        conn.close()


async def _sitroom_local_triage_loop():
    try:
        await asyncio.sleep(45)
        while True:
            try:
                await asyncio.to_thread(_run_scheduled_sitroom_local_triage)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Background sitroom local triage skipped or failed", exc_info=True)
            await asyncio.sleep(900)
    except asyncio.CancelledError:
        return


def _run_scheduled_stocks_local_digest() -> None:
    conn = get_connection()
    try:
        if _should_run_local_job(conn, "stocks", "stocks_local_digest"):
            generate_local_watchlist_digest(conn, force_refresh=True)
    finally:
        conn.close()


def _run_scheduled_baseball_local_scout() -> None:
    conn = get_connection()
    try:
        if _should_run_local_job(conn, "baseball", "baseball_local_scout"):
            run_local_player_badge_tagger(conn, force_refresh=True)
    finally:
        conn.close()


async def _local_digest_and_scout_loop():
    try:
        await asyncio.sleep(90)
        while True:
            for fn, label in (
                (_run_scheduled_stocks_local_digest, "Alpha local watchlist digest"),
                (_run_scheduled_baseball_local_scout, "Bullpen local role tagger"),
            ):
                try:
                    await asyncio.to_thread(fn)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.warning("%s skipped or failed", label, exc_info=True)
            await asyncio.sleep(1800)
    except asyncio.CancelledError:
        return


async def _background_refresh_loop():
    while True:
        try:
            interval_min = await asyncio.to_thread(_get_refresh_interval_minutes)
            await asyncio.sleep(interval_min * 60)
            await asyncio.to_thread(_run_scheduled_stocks_refresh)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Background stocks refresh failed")
            await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    init_trips_db()
    init_games_db()
    init_sidequest_db()
    conn = get_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
            ) VALUES (?, ?, ?, 1, 0, '', 'sp500_seed', ?)
            """,
            [
                ("COMP:IND", "^IXIC", "Nasdaq Composite", now),
                ("DJI", "^DJI", "Dow Jones Industrial Average", now),
                ("BTC-USD", "BTC-USD", "Bitcoin", now),
            ],
        )
        conn.commit()
        non_bench_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM stocks WHERE is_benchmark = 0"
        ).fetchone()["cnt"]
        if non_bench_count == 0:
            seed_sp500_into_db(conn)
            cfg = get_settings(conn)
            rescore_all_stocks(conn, cfg)
        backfill_baseline_price_targets(conn)
    finally:
        conn.close()

    task = asyncio.create_task(_background_refresh_loop())
    sitroom_task = asyncio.create_task(_sitroom_background_refresh_loop())
    sitroom_triage_task = asyncio.create_task(_sitroom_local_triage_loop())
    local_digest_task = asyncio.create_task(_local_digest_and_scout_loop())
    try:
        yield
    finally:
        task.cancel()
        sitroom_task.cancel()
        sitroom_triage_task.cancel()
        local_digest_task.cancel()
        for t in (task, sitroom_task, sitroom_triage_task, local_digest_task):
            try:
                await t
            except asyncio.CancelledError:
                pass
        clear_firetv_sessions()
        clear_googletv_sessions()


app = FastAPI(title="Credenza API", version="1.0.0", lifespan=lifespan)

_PATH_APP_PREFIXES = (
    ("/api/essays/", "essays"),
    ("/api/baseball/", "baseball"),
    ("/api/sitroom/", "sitroom"),
    ("/api/watchroom/", "watchroom"),
    ("/api/trips/", "trips"),
    ("/api/games/", "games"),
    ("/api/sidequest/", "sidequest"),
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
    app_id = _infer_app_id_from_path(request.url.path)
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
app.include_router(spotify_router.router)
app.include_router(agent_router.router)
app.include_router(live_router)
app.include_router(stocks.router)
app.include_router(insider.router)
app.include_router(essays_router)
app.include_router(baseball_router)
app.include_router(sitroom_router)
app.include_router(watchroom_router)
app.include_router(trips_router)
app.include_router(games_router)
app.include_router(sidequest_router)
app.include_router(markets.router)
app.include_router(news.router)
app.include_router(youtube.router)
app.include_router(ai.router)
app.include_router(portfolio.router)
app.include_router(endgame.router)
app.include_router(prebuy.router)
app.include_router(settings.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend_assets")

    _dist_root = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if full_path:
            candidate = (_dist_root / full_path).resolve()
            if candidate.is_relative_to(_dist_root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(_dist_root / "index.html", headers={"Cache-Control": "no-store"})
