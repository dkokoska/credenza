import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .apps.baseball.router import router as baseball_router
from .apps.essays.router import router as essays_router
from .apps.sitroom.intel import warm_sitroom_caches
from .apps.sitroom.router import router as sitroom_router
from .apps.watchroom.firetv import clear_firetv_sessions
from .apps.watchroom.googletv import clear_googletv_sessions
from .apps.watchroom.router import router as watchroom_router
from .apps.trips.db import init_trips_db
from .apps.trips.router import router as trips_router
from .apps.games.db import init_games_db
from .apps.games.router import router as games_router
from .apps.stocks.durability import backfill_baseline_price_targets
from .apps.stocks.market_data import refresh_watchlist_stocks
from .apps.stocks.routers import ai, insider, markets, news, portfolio, prebuy, settings, stocks, youtube
from .apps.stocks.schema import get_settings
from .apps.stocks.scoring import rescore_all_stocks
from .apps.stocks.sp500_seeder import seed_sp500_into_db
from .core import agent_router, system_router
from .core.agent_toolkits import register_builtin_app_agents
from .core.database import get_connection, get_core_settings, init_db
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
    try:
        yield
    finally:
        task.cancel()
        sitroom_task.cancel()
        for t in (task, sitroom_task):
            try:
                await t
            except asyncio.CancelledError:
                pass
        clear_firetv_sessions()
        clear_googletv_sessions()


app = FastAPI(title="Credenza API", version="1.0.0", lifespan=lifespan)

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
app.include_router(markets.router)
app.include_router(news.router)
app.include_router(youtube.router)
app.include_router(ai.router)
app.include_router(portfolio.router)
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
