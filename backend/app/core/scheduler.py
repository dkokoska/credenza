import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .database import (
    DEFAULT_MARKET_REFRESH_SCHEDULE,
    get_connection,
    get_core_settings,
    normalize_market_refresh_schedule,
    normalize_photos_vision_batch_size,
)
from .llm import background_local_llm_scope, is_interactive_local_llm_busy
from .plugins import discover_app_plugins
from .registry import BackgroundJobDefinition, get_registered_job, list_registered_jobs

logger = logging.getLogger(__name__)

_STARTUP_DELAYS_SEC: Dict[str, float] = {
    "stocks_ticker_pulse": 10.0,
    "sitroom_intel_refresh": 20.0,
    "photos_library_scan": 25.0,
    "metis_proactive_pulse": 30.0,
    "stocks_watchlist_refresh": 35.0,
    "sitroom_local_triage": 45.0,
    "sitroom_wire_synthesis": 52.0,
    "sitroom_video_summaries": 60.0,
    "stocks_local_digest": 75.0,
    "stocks_local_filings": 85.0,
    "stocks_maintenance": 110.0,
    "stocks_metis_portfolio": 125.0,
    "baseball_local_scout": 90.0,
    "photos_local_vision": 105.0,
    "chef_local_photo_painter": 120.0,
    "photos_local_faces": 135.0,
}

for _plugin in discover_app_plugins():
    _STARTUP_DELAYS_SEC.update(_plugin.job_startup_delays)

_TELEMETRY_LOCK = threading.Lock()
_JOB_TELEMETRY: Dict[str, Dict[str, Any]] = {}
_JOB_EXEC_LOCKS: Dict[str, threading.Lock] = {}
_HYDRATED_DB_KEY: Optional[str] = None

# Dedicated lane executors keep fast-lane polling isolated from long Batch/GPU work
_EXECUTOR_LOCK = threading.Lock()
_FAST_LANE_EXECUTOR: Optional[ThreadPoolExecutor] = None
_BATCH_GPU_EXECUTOR: Optional[ThreadPoolExecutor] = None
_BATCH_GPU_SERIAL_LOCK = threading.Lock()
_ACTIVE_BATCH_GPU_JOB: Optional[str] = None


def _get_lane_executor(lane: str) -> ThreadPoolExecutor:
    global _FAST_LANE_EXECUTOR, _BATCH_GPU_EXECUTOR
    with _EXECUTOR_LOCK:
        if lane == "batch_gpu":
            if _BATCH_GPU_EXECUTOR is None:
                _BATCH_GPU_EXECUTOR = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="credenza-batch-gpu"
                )
            return _BATCH_GPU_EXECUTOR
        if _FAST_LANE_EXECUTOR is None:
            _FAST_LANE_EXECUTOR = ThreadPoolExecutor(
                max_workers=4, thread_name_prefix="credenza-fast"
            )
        return _FAST_LANE_EXECUTOR


def _shutdown_lane_executors() -> None:
    global _FAST_LANE_EXECUTOR, _BATCH_GPU_EXECUTOR
    with _EXECUTOR_LOCK:
        executors = [ex for ex in (_FAST_LANE_EXECUTOR, _BATCH_GPU_EXECUTOR) if ex is not None]
        _FAST_LANE_EXECUTOR = None
        _BATCH_GPU_EXECUTOR = None
    for ex in executors:
        ex.shutdown(wait=False, cancel_futures=True)

_WAKEUP_LOCK = threading.Lock()
_WAKEUP_SUBSCRIBERS: List[Tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

_ALPHA_SHARED_JOB_IDS = frozenset(
    {
        "stocks_ticker_pulse",
        "stocks_watchlist_refresh",
        "stocks_local_digest",
        "stocks_local_filings",
        "stocks_maintenance",
        "stocks_metis_portfolio",
    }
)
_LEASE_HEARTBEAT_INTERVAL_SEC = 30.0


def _active_credenza_alpha_lease() -> Optional[Dict[str, Any]]:
    try:
        from .runtime_scope import is_alpha_standalone

        if not is_alpha_standalone():
            return None
        from ..apps.stocks import db as stocks_db

        return stocks_db.get_active_credenza_alpha_lease(exclude_self_pid=True)
    except Exception:
        return None


def _touch_credenza_alpha_lease_safe() -> None:
    try:
        from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

        if is_alpha_standalone() or is_briefcase_standalone():
            return
        from ..apps.stocks import db as stocks_db

        stocks_db.touch_credenza_alpha_lease()
    except Exception:
        pass


def _release_credenza_alpha_lease_safe() -> None:
    try:
        from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

        if is_alpha_standalone() or is_briefcase_standalone():
            return
        from ..apps.stocks import db as stocks_db

        stocks_db.release_credenza_alpha_lease()
    except Exception:
        pass


def reset_scheduler_state() -> None:
    """Clear in-memory telemetry and locks (used in tests)."""
    global _HYDRATED_DB_KEY, _ACTIVE_BATCH_GPU_JOB
    with _TELEMETRY_LOCK:
        _JOB_TELEMETRY.clear()
        _JOB_EXEC_LOCKS.clear()
        _HYDRATED_DB_KEY = None
    _ACTIVE_BATCH_GPU_JOB = None


def notify_scheduler_wakeup() -> None:
    """Wake all active scheduler loops immediately so settings/interval changes take effect."""
    with _WAKEUP_LOCK:
        subs = list(_WAKEUP_SUBSCRIBERS)
    for loop, ev in subs:
        try:
            if not loop.is_closed():
                loop.call_soon_threadsafe(ev.set)
        except Exception:
            continue


def _get_job_lock(job_id: str) -> threading.Lock:
    with _TELEMETRY_LOCK:
        lock = _JOB_EXEC_LOCKS.get(job_id)
        if lock is None:
            lock = threading.Lock()
            _JOB_EXEC_LOCKS[job_id] = lock
        return lock


def _default_telemetry_entry() -> Dict[str, Any]:
    return {
        "running": False,
        "last_run_at": None,
        "last_duration_ms": None,
        "last_status": "idle",
        "last_summary": "",
        "last_error": "",
        "next_run_at": None,
        "run_count": 0,
    }


def _get_telemetry_copy(job_id: str) -> Dict[str, Any]:
    with _TELEMETRY_LOCK:
        entry = _JOB_TELEMETRY.get(job_id)
        if entry is None:
            return _default_telemetry_entry()
        return dict(entry)


def _update_telemetry(job_id: str, **updates: Any) -> Dict[str, Any]:
    with _TELEMETRY_LOCK:
        entry = _JOB_TELEMETRY.setdefault(job_id, _default_telemetry_entry())
        entry.update(updates)
        return dict(entry)


def _resolve_db_key(conn: sqlite3.Connection) -> str:
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
        for r in rows:
            name = r["name"] if isinstance(r, sqlite3.Row) else r[1]
            filepath = r["file"] if isinstance(r, sqlite3.Row) else r[2]
            if name == "main" and str(filepath or "").strip():
                return str(filepath).strip()
    except Exception:
        pass
    return f"mem:{id(conn)}"


def _ensure_telemetry_hydrated(conn: Optional[sqlite3.Connection] = None) -> None:
    global _HYDRATED_DB_KEY
    own_conn = conn is None
    db_conn = conn if conn is not None else get_connection()
    try:
        db_key = _resolve_db_key(db_conn)
        with _TELEMETRY_LOCK:
            if _HYDRATED_DB_KEY == db_key:
                return

        loaded: Dict[str, Dict[str, Any]] = {}
        try:
            has_tbl = db_conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'core_job_telemetry'"
            ).fetchone()
            if has_tbl is not None:
                rows = db_conn.execute(
                    """
                    SELECT job_id, last_run_at, last_duration_ms, last_status,
                           last_summary, last_error, run_count
                    FROM core_job_telemetry
                    """
                ).fetchall()
                for row in rows:
                    jid = str(row["job_id"] if isinstance(row, sqlite3.Row) else row[0])
                    entry = _default_telemetry_entry()
                    entry.update(
                        {
                            "running": False,
                            "last_run_at": row["last_run_at"] if isinstance(row, sqlite3.Row) else row[1],
                            "last_duration_ms": row["last_duration_ms"] if isinstance(row, sqlite3.Row) else row[2],
                            "last_status": (row["last_status"] if isinstance(row, sqlite3.Row) else row[3]) or "idle",
                            "last_summary": (row["last_summary"] if isinstance(row, sqlite3.Row) else row[4]) or "",
                            "last_error": (row["last_error"] if isinstance(row, sqlite3.Row) else row[5]) or "",
                            "next_run_at": None,
                            "run_count": int((row["run_count"] if isinstance(row, sqlite3.Row) else row[6]) or 0),
                        }
                    )
                    loaded[jid] = entry
        except sqlite3.OperationalError:
            loaded = {}

        with _TELEMETRY_LOCK:
            if _HYDRATED_DB_KEY == db_key:
                return
            _JOB_TELEMETRY.clear()
            _JOB_TELEMETRY.update(loaded)
            _HYDRATED_DB_KEY = db_key
    finally:
        if own_conn:
            db_conn.close()


def _persist_telemetry_entry(conn: sqlite3.Connection, job_id: str, entry: Dict[str, Any]) -> None:
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS core_job_telemetry (
                job_id TEXT PRIMARY KEY,
                last_run_at TEXT,
                last_duration_ms INTEGER,
                last_status TEXT NOT NULL DEFAULT 'idle',
                last_summary TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                run_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO core_job_telemetry (
                job_id, last_run_at, last_duration_ms, last_status,
                last_summary, last_error, run_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
                last_run_at = excluded.last_run_at,
                last_duration_ms = excluded.last_duration_ms,
                last_status = excluded.last_status,
                last_summary = excluded.last_summary,
                last_error = excluded.last_error,
                run_count = excluded.run_count,
                updated_at = excluded.updated_at
            """,
            (
                job_id,
                entry.get("last_run_at"),
                entry.get("last_duration_ms"),
                str(entry.get("last_status") or "idle"),
                str(entry.get("last_summary") or ""),
                str(entry.get("last_error") or ""),
                int(entry.get("run_count") or 0),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
    except Exception:
        logger.exception("Failed persisting telemetry for job %s", job_id)


def compute_remaining_delay_sec(
    job_id: str,
    effective_interval_sec: int,
    last_run_at: Optional[str],
    *,
    now_utc: Optional[datetime] = None,
    is_startup: bool = False,
) -> float:
    startup_stagger = float(_STARTUP_DELAYS_SEC.get(job_id, 30.0))
    interval = max(1.0, float(effective_interval_sec))
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    if last_run_at:
        try:
            last_dt = datetime.fromisoformat(str(last_run_at).replace("Z", "+00:00"))
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=timezone.utc)
            elapsed = max(0.0, (now - last_dt).total_seconds())
            remaining = max(0.0, interval - elapsed)
            return max(remaining, startup_stagger) if is_startup else remaining
        except Exception:
            pass

    return startup_stagger if is_startup else 0.0


def _fmt_interval(sec: int) -> str:
    s = max(1, int(sec))
    if s < 60:
        return f"{s}s"
    if s % 60 == 0:
        mins = s // 60
        if mins >= 60 and mins % 60 == 0:
            return f"{mins // 60}h"
        return f"{mins}m"
    return f"{s // 60}m {s % 60}s"


def _in_timezone(now_utc: datetime, tz_name: str) -> datetime:
    base = now_utc if now_utc.tzinfo is not None else now_utc.replace(tzinfo=timezone.utc)
    if tz_name == "local":
        try:
            return base.astimezone()
        except Exception:
            pass
    try:
        return base.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return base.astimezone(timezone(timedelta(hours=-5)))


def _us_market_session_safe(now_utc: datetime) -> Tuple[str, str]:
    try:
        from ..apps.stocks.markets import get_us_market_session

        return get_us_market_session(now_utc)
    except Exception:
        et = _in_timezone(now_utc, "America/New_York")
        wd = et.weekday()
        mins = et.hour * 60 + et.minute
        if wd == 5 or (wd == 6 and mins < 18 * 60) or (wd == 4 and mins >= 20 * 60):
            return ("weekend", "Weekend (Closed)")
        if wd <= 4 and (4 * 60) <= mins < (9 * 60 + 30):
            return ("premarket", "Pre-Market (23×5)")
        if wd <= 4 and (9 * 60 + 30) <= mins < (16 * 60):
            return ("regular", "Regular Session")
        if wd <= 4 and (16 * 60) <= mins < (20 * 60):
            return ("afterhours", "After-Hours (23×5)")
        return ("overnight", "Overnight Futures (23×5)")


def evaluate_market_window(
    schedule_raw: Any,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Evaluate whether the current timestamp falls inside the active work/market fast window."""
    sched = normalize_market_refresh_schedule(schedule_raw)
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    session_key, session_label = _us_market_session_safe(now)
    mode = sched["mode"]

    if mode == "always_fast":
        in_active = True
        window_label = "Always Fast (24/7)"
    elif mode == "rth_only":
        in_active = session_key == "regular"
        window_label = "Regular Market Hours (9:30–16:00 ET)" if in_active else f"Off-Hours ({session_label})"
    else:
        tz_dt = _in_timezone(now, sched["timezone"])
        wd = tz_dt.weekday()
        hour = tz_dt.hour
        start_h = int(sched["work_start_hour"])
        end_h = int(sched["work_end_hour"])
        weekdays_ok = (wd <= 4) if sched["weekdays_only"] else True

        if start_h == end_h:
            hours_ok = True
        elif start_h < end_h:
            hours_ok = start_h <= hour < end_h
        else:
            hours_ok = hour >= start_h or hour < end_h

        in_active = bool(weekdays_ok and hours_ok)
        tz_short = "Local" if sched["timezone"] == "local" else "ET"
        span = f"{start_h:02d}:00–{end_h:02d}:00 {tz_short}"
        if in_active:
            window_label = f"Work Hours Active ({span})"
        else:
            window_label = f"Off-Hours ({session_label})"

    active_sec = int(sched["active_interval_sec"])
    if in_active:
        rec_poll = max(30, min(300, active_sec))
    else:
        rec_poll = 180 if sched["offhours_mode"] != "paused" else 300

    return {
        "in_active_window": in_active,
        "window_label": window_label,
        "session_key": session_key,
        "session_label": session_label,
        "recommended_ticker_poll_sec": rec_poll,
    }


def get_active_market_cache_ttl_sec(default_ttl: int = 300) -> int:
    """Return dynamic market overview cache TTL based on active ticker turbo settings."""
    try:
        conn = get_connection()
        try:
            core_cfg = get_core_settings(conn)
        finally:
            conn.close()
        enabled_apps = core_cfg.get("enabled_apps") or {}
        background_jobs = core_cfg.get("background_jobs") or {}
        if not (enabled_apps.get("stocks", True) and background_jobs.get("stocks_ticker_pulse", True)):
            return default_ttl
        sched = normalize_market_refresh_schedule(core_cfg.get("market_refresh_schedule"))
        win = evaluate_market_window(sched)
        if win["in_active_window"]:
            return max(25, min(default_ttl, int(sched["active_interval_sec"]) - 5))
        return default_ttl
    except Exception:
        return default_ttl


def compute_job_plan(
    job_def: BackgroundJobDefinition,
    core_cfg: Dict[str, Any],
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Resolve effective state, execution mode, and effective cadence for a background job."""
    enabled_apps = core_cfg.get("enabled_apps") or {}
    background_jobs = core_cfg.get("background_jobs") or {}
    intervals = core_cfg.get("job_intervals_sec") or {}
    sched = normalize_market_refresh_schedule(core_cfg.get("market_refresh_schedule"))
    win = evaluate_market_window(sched, now_utc=now_utc)

    parent_enabled = bool(enabled_apps.get(job_def.app_id, True))
    if job_def.app_id == "metis":
        metis_cfg = core_cfg.get("metis_config")
        parent_enabled = bool(metis_cfg.get("enabled", True)) if isinstance(metis_cfg, dict) else True
    job_enabled = bool(background_jobs.get(job_def.id, job_def.default_enabled))
    local_llm_enabled = bool(core_cfg.get("local_llm_enabled", False))

    raw_cfg_sec = intervals.get(job_def.id, job_def.default_interval_sec)
    try:
        cfg_sec = max(job_def.min_interval_sec, min(job_def.max_interval_sec, int(raw_cfg_sec)))
    except (TypeError, ValueError):
        cfg_sec = job_def.default_interval_sec

    if job_def.id == "stocks_ticker_pulse":
        cfg_sec = max(job_def.min_interval_sec, min(job_def.max_interval_sec, int(sched["active_interval_sec"])))

    plan: Dict[str, Any] = {
        "job_id": job_def.id,
        "app_id": job_def.app_id,
        "name": job_def.name,
        "lane": job_def.lane,
        "requires_local_llm": bool(job_def.requires_local_llm),
        "enabled": job_enabled,
        "parent_app_enabled": parent_enabled,
        "local_llm_enabled": local_llm_enabled,
        "configured_interval_sec": cfg_sec,
        "effective_interval_sec": cfg_sec,
        "can_run": True,
        "effective_state": "active",
        "state_label": f"Active ({_fmt_interval(cfg_sec)})",
        "execution_mode": "standard",
    }

    if not parent_enabled:
        plan["can_run"] = False
        plan["effective_state"] = "paused_app"
        plan["state_label"] = "Paused (App disabled)"
        return plan

    if not job_enabled:
        plan["can_run"] = False
        plan["effective_state"] = "paused_job"
        plan["state_label"] = "Paused"
        return plan

    if job_def.lane == "batch_gpu" and bool(core_cfg.get("batch_gpu_lane_paused", False)):
        plan["can_run"] = False
        plan["effective_state"] = "paused_lane"
        plan["state_label"] = "Paused (Batch/GPU lane)"
        return plan

    if job_def.requires_local_llm and not local_llm_enabled:
        plan["can_run"] = False
        plan["effective_state"] = "paused_local_llm"
        plan["state_label"] = "Paused (Local LLM disabled)"
        return plan

    if job_def.id == "stocks_ticker_pulse":
        if win["in_active_window"]:
            plan["effective_interval_sec"] = int(sched["active_interval_sec"])
            plan["execution_mode"] = "full_prices"
            plan["effective_state"] = "active_fast"
            prefix = (
                "Work Hours"
                if sched["mode"] == "work_hours"
                else ("Market RTH" if sched["mode"] == "rth_only" else "24/7")
            )
            plan["state_label"] = f"Active · {prefix} ({_fmt_interval(plan['effective_interval_sec'])})"
        else:
            off_mode = sched["offhours_mode"]
            if off_mode == "paused":
                plan["can_run"] = False
                plan["effective_state"] = "off_hours"
                plan["state_label"] = "Off-Hours Standby"
            elif off_mode == "23x5_crypto":
                plan["effective_interval_sec"] = int(sched["offhours_interval_sec"])
                plan["execution_mode"] = "23x5_crypto"
                plan["effective_state"] = "off_hours"
                plan["state_label"] = f"Off-Hours · 23×5 & Crypto ({_fmt_interval(plan['effective_interval_sec'])})"
            else:
                plan["effective_interval_sec"] = int(sched["offhours_interval_sec"])
                plan["execution_mode"] = "full_prices"
                plan["effective_state"] = "off_hours"
                plan["state_label"] = f"Off-Hours · Throttled ({_fmt_interval(plan['effective_interval_sec'])})"
        return plan

    if job_def.id == "stocks_watchlist_refresh":
        if win["in_active_window"]:
            plan["effective_interval_sec"] = cfg_sec
            plan["execution_mode"] = "full"
            plan["effective_state"] = "active"
            plan["state_label"] = f"Active ({_fmt_interval(cfg_sec)})"
        else:
            if sched["offhours_full_refresh"] == "paused":
                plan["can_run"] = False
                plan["effective_state"] = "off_hours"
                plan["state_label"] = "Off-Hours Standby"
            else:
                eff = max(3600, cfg_sec)
                plan["effective_interval_sec"] = eff
                plan["execution_mode"] = "full"
                plan["effective_state"] = "off_hours"
                plan["state_label"] = f"Off-Hours · Throttled ({_fmt_interval(eff)})"
        return plan

    if job_def.id == "stocks_local_digest":
        if not win["in_active_window"]:
            eff = max(7200, cfg_sec)
            plan["effective_interval_sec"] = eff
            plan["effective_state"] = "off_hours"
            plan["state_label"] = f"Off-Hours · Throttled ({_fmt_interval(eff)})"
        return plan

    return plan


def _execute_job_handler(
    job_id: str,
    conn: sqlite3.Connection,
    plan: Dict[str, Any],
    *,
    manual: bool,
) -> str:
    if job_id == "stocks_ticker_pulse":
        from ..apps.stocks import markets as stocks_markets
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.market_data import refresh_23x5_and_crypto_prices, refresh_watchlist_prices

        with alpha_conn_for(conn) as aconn:
            if manual or plan.get("execution_mode") == "full_prices":
                ts = stocks_markets._CACHE.get("ts")
                fresh_cutoff = max(25, int(plan.get("effective_interval_sec") or 60) - 5)
                need_overview = (
                    manual
                    or ts is None
                    or (datetime.now(timezone.utc) - ts).total_seconds() >= fresh_cutoff
                )
                if need_overview:
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        overview_fut = pool.submit(stocks_markets.get_markets_overview, True)
                        res = refresh_watchlist_prices(aconn)
                        overview_fut.result()
                else:
                    res = refresh_watchlist_prices(aconn)
                tier_lbl = "active tickers" if res.get("tier") == "active" else "tickers"
                msg = f"{res.get('refreshed', 0)} {tier_lbl} + market tape refreshed"
                if res.get("failed"):
                    msg += f" ({res['failed']} failed)"
                return msg

            res = refresh_23x5_and_crypto_prices(aconn)
            return (
                f"{res.get('futures_refreshed', 0)} futures & {res.get('refreshed', 0)} crypto refreshed (off-hours)"
            )

    if job_id == "stocks_watchlist_refresh":
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.macro_engine import get_macro_horizon
        from ..apps.stocks.market_data import refresh_watchlist_stocks

        with alpha_conn_for(conn) as aconn:
            res = refresh_watchlist_stocks(aconn)
            try:
                get_macro_horizon(aconn, force_refresh=False)
            except Exception:
                pass
            try:
                from ..apps.stocks.ai_diffusion import get_ai_diffusion

                get_ai_diffusion(aconn, force_refresh=False)
            except Exception:
                pass
            try:
                from ..apps.stocks.ai_credit import get_ai_credit

                get_ai_credit(aconn, force_refresh=False)
            except Exception:
                pass
        msg = f"{res.get('refreshed', 0)} stocks rescored"
        if res.get("failed"):
            msg += f" ({res['failed']} failed)"
        return msg

    if job_id == "sitroom_intel_refresh":
        from ..apps.sitroom.domestic_intel import fetch_local_safety_watch, get_domestic_intel_overview
        from ..apps.sitroom.intel import warm_sitroom_caches

        warm_sitroom_caches(conn)
        try:
            get_domestic_intel_overview(conn, window="90d", force=False)
            fetch_local_safety_watch(conn, force=False)
        except Exception:
            pass
        return "Briefcase OSINT, conflict & domestic caches warmed"

    if job_id == "stocks_local_digest":
        from ..apps.stocks.ai import run_stocks_local_intelligence_sweep
        from ..apps.stocks.db import alpha_conn_for

        with background_local_llm_scope(), alpha_conn_for(conn) as aconn:
            res = run_stocks_local_intelligence_sweep(
                aconn,
                force_refresh=True,
                force_news_pulse=manual,
            )
        parts: List[str] = []
        if res.get("news_pulse_refreshed"):
            tone = res.get("news_tone") or "Mixed"
            flip_txt = " (flipped)" if res.get("tone_flipped") else ""
            parts.append(f"News Pulse ({tone}{flip_txt})")
        vid_cnt = int(res.get("videos_analyzed") or 0)
        if vid_cnt > 0:
            parts.append(f"{vid_cnt} video(s)")
        nudge_cnt = int(res.get("nudges_created") or 0)
        if nudge_cnt > 0:
            parts.append(f"{nudge_cnt} signal nudge(s)")
        parts.append("watchlist digest updated")
        return " + ".join(parts)

    if job_id == "stocks_local_filings":
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.filings import run_local_filings_sweep

        with background_local_llm_scope(), alpha_conn_for(conn) as aconn:
            res = run_local_filings_sweep(aconn, max_filings=6, force_feed_refresh=True)
        parts = []
        s_cnt = len(res.get("summarized") or [])
        d_cnt = len(res.get("diffed") or [])
        n_cnt = int(res.get("nudges_created") or 0)
        rem = int(res.get("remaining_unsummarized") or 0)
        u_cov = int(res.get("universe_covered") or 0)
        u_tot = int(res.get("universe_total") or 0)
        if s_cnt:
            parts.append(f"{s_cnt} summarized")
        if d_cnt:
            parts.append(f"{d_cnt} YoY diff(s)")
        if n_cnt:
            parts.append(f"{n_cnt} risk nudge(s)")
        if not parts:
            parts.append("all current filings summarized")
        if u_tot > 0:
            parts.append(f"{u_cov}/{u_tot} equities covered")
        if res.get("yielded_interactive"):
            parts.append("yielded to interactive chat")
        if rem > 0:
            parts.append(f"{rem} feed remaining")
        return " · ".join(parts)

    if job_id == "stocks_maintenance":
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.maintenance import run_alpha_maintenance_sweep

        with alpha_conn_for(conn) as aconn:
            res = run_alpha_maintenance_sweep(aconn)
        return str(res.get("summary") or "Alpha maintenance completed")

    if job_id == "stocks_metis_portfolio":
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.metis_portfolio import (
            run_metis_portfolio_session,
            should_run_scheduled_session,
        )

        with alpha_conn_for(conn) as aconn:
            due, reason = should_run_scheduled_session(aconn)
            if not due:
                return f"Skipped: {reason}"
            res = run_metis_portfolio_session(aconn, force=False, core_conn=conn)
        summary = str(res.get("summary") or "Metis Portfolio session completed")
        try:
            from .metis_mnemosyne import run_evening_closeout

            with background_local_llm_scope():
                c_res = run_evening_closeout(conn, force=False, pick_session=res.get("session"))
            if not c_res.get("skipped"):
                ep_title = (c_res.get("episode") or {}).get("title") or "saved"
                summary = f"{summary} · Closeout: {ep_title}"
        except Exception:
            pass
        return summary

    if job_id == "sitroom_local_triage":
        from ..apps.sitroom.ai_brief import run_local_triage_and_sitreps

        with background_local_llm_scope():
            res = run_local_triage_and_sitreps(conn, force=True)
        cnt = len(res.get("sitreps_refreshed") or [])
        pb = " + Global Brief" if res.get("global_brief_refreshed") else ""
        return f"OSINT triage + {cnt} SitRep(s){pb} refreshed locally"

    if job_id == "sitroom_wire_synthesis":
        from ..apps.sitroom.ai_brief import run_local_wire_cluster_syntheses

        with background_local_llm_scope():
            res = run_local_wire_cluster_syntheses(conn, max_clusters=8, force=False)
        cnt = int(res.get("synthesized_count") or 0)
        parts = [f"Synthesized {cnt} Intel Wire cluster(s) locally"]
        if res.get("skipped_reason"):
            parts.append(str(res["skipped_reason"]))
        if res.get("errors"):
            parts.append(f"{len(res['errors'])} error(s)")
        return " · ".join(parts)

    if job_id == "sitroom_video_summaries":
        from ..apps.sitroom.ai_brief import run_local_video_summaries

        with background_local_llm_scope():
            res = run_local_video_summaries(conn, max_videos=2)
        cnt = len(res.get("analyzed") or [])
        parts = [f"Summarized {cnt} video briefing(s) locally"]
        if res.get("skipped_no_transcript"):
            parts.append(f"{len(res['skipped_no_transcript'])} no transcript")
        if res.get("errors"):
            first_err = str(res["errors"][0]).strip().replace("\n", " ")[:100]
            parts.append(f"{len(res['errors'])} error(s): {first_err}")
        if res.get("yielded_interactive"):
            parts.append("yielded to interactive chat")
        if int(res.get("remaining") or 0) > 0:
            parts.append(f"{int(res['remaining'])} queued")
        return " · ".join(parts)

    if job_id == "baseball_local_scout":
        from ..apps.baseball.media import run_local_player_badge_tagger

        with background_local_llm_scope():
            run_local_player_badge_tagger(conn, force_refresh=True)
        return "Player news & role badges updated"

    if job_id == "metis_proactive_pulse":
        from .metis_agent import run_metis_proactive_pulse

        res = run_metis_proactive_pulse(conn, force_brief=False)
        cnt = int(res.get("created") or 0)
        return f"{cnt} new mentor nudge(s)" if cnt > 0 else "Suite checked (no new nudges)"

    if job_id == "metis_memory_consolidation":
        from .metis_memory import consolidate_metis_memories

        with background_local_llm_scope():
            res = consolidate_metis_memories(conn, force=False)
        return str(res.get("summary") or f"{res.get('auto_saved', 0)} saved, {res.get('staged', 0)} staged")

    if job_id == "metis_mnemosyne_cycle":
        from .metis_mnemosyne import run_mnemosyne_cycle

        with background_local_llm_scope():
            return run_mnemosyne_cycle(conn)

    if job_id == "photos_library_scan":
        from ..apps.photos.db import init_photos_db
        from ..apps.photos.faces import is_face_engine_available, scan_faces_batch
        from ..apps.photos.indexer import scan_photos_library
        from ..apps.photos.similarity import index_visual_embeddings_for_ids, is_visual_engine_available

        res = scan_photos_library()
        new_ids = [int(x) for x in (res.get("newly_added_photo_ids") or [])][:60]
        vis_indexed = 0
        faces_found = 0
        if new_ids:
            active_root = init_photos_db()
            if is_visual_engine_available():
                try:
                    vis_res = index_visual_embeddings_for_ids(active_root, new_ids)
                    vis_indexed = int(vis_res.get("indexed") or 0)
                except Exception:
                    pass
            if is_face_engine_available():
                try:
                    face_res = scan_faces_batch(active_root, photo_ids=new_ids, limit=len(new_ids))
                    faces_found = int(face_res.get("faces_found") or 0)
                except Exception:
                    pass
        extras: List[str] = []
        if vis_indexed > 0:
            extras.append(f"+{vis_indexed} visual")
        if faces_found > 0:
            extras.append(f"+{faces_found} faces")
        suffix = f" ({', '.join(extras)})" if extras else ""
        return f"Scanned {res['scanned']} file(s): +{res['added']} new, {res['total']} total{suffix}"

    if job_id == "photos_local_vision":
        from ..apps.photos.ai_studio import run_background_local_vision_sweep

        core_cfg = get_core_settings(conn)
        batch_limit = normalize_photos_vision_batch_size(core_cfg.get("photos_vision_batch_size"))
        with background_local_llm_scope():
            return run_background_local_vision_sweep(conn, limit=batch_limit)

    if job_id == "photos_local_faces":
        from ..apps.photos.faces import is_face_engine_available, scan_faces_batch

        if not is_face_engine_available():
            return "Skipped (offline face engine not installed)"
        res = scan_faces_batch(limit=60)
        return (
            f"Scanned {res['scanned']} photo(s): +{res['faces_found']} face(s), "
            f"{res['new_people']} new cluster(s), {res['remaining']} remaining"
        )

    if job_id == "chef_local_photo_painter":
        from ..apps.chef.db import get_chef_connection, init_chef_db
        from ..apps.chef.photo_painter import run_local_flux_photo_batch

        core_cfg = get_core_settings(conn)
        batch_limit = int(core_cfg.get("chef_flux_batch_size") or 24)
        gpu_bs = int(core_cfg.get("chef_flux_gpu_batch_size") or 2)

        init_chef_db()
        cconn = get_chef_connection()
        try:
            with background_local_llm_scope():
                res = run_local_flux_photo_batch(
                    cconn,
                    limit=batch_limit,
                    tier="priority",
                    gpu_batch_size=gpu_bs,
                    respect_contention=True,
                )
            if res["total_target"] > 0 and res["completed"] == 0 and res["failed"] > 0:
                raise RuntimeError(
                    res.get("error") or f"Local FLUX.1-schnell failed on {res['failed']} recipe(s)."
                )
            avg_s = res.get("avg_sec_per_image")
            speed_note = f" ({avg_s}s/img)" if avg_s and float(avg_s) > 0 else ""
            if res["completed"] > 0 and res["failed"] > 0:
                return (
                    f"Painted {res['completed']}/{res['total_target']} dish photo(s) "
                    f"({res['failed']} failed) locally via FLUX.1-schnell{speed_note}"
                )
            return f"Painted {res['completed']}/{res['total_target']} dish photo(s) locally via FLUX.1-schnell{speed_note}"
        finally:
            cconn.close()

    for _plugin in discover_app_plugins():
        if _plugin.run_job is not None:
            result = _plugin.run_job(job_id, conn)
            if result is not None:
                return result

    raise ValueError(f"Unknown background job '{job_id}'.")


def execute_job_sync(
    job_id: str,
    *,
    manual: bool = False,
    conn_override: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Run a single background job synchronously with telemetry and contention checks."""
    global _ACTIVE_BATCH_GPU_JOB
    from .runtime_scope import (
        ALPHA_ALLOWED_JOB_IDS,
        BRIEFCASE_ALLOWED_JOB_IDS,
        is_alpha_standalone,
        is_briefcase_standalone,
    )

    if is_alpha_standalone() and job_id not in ALPHA_ALLOWED_JOB_IDS:
        raise ValueError(f"Background job '{job_id}' is not available in Standalone Alpha.")
    if is_briefcase_standalone() and job_id not in BRIEFCASE_ALLOWED_JOB_IDS:
        raise ValueError(f"Background job '{job_id}' is not available in Standalone Briefcase.")
    job_def = get_registered_job(job_id)
    if job_def is None:
        raise KeyError(f"Unknown background job '{job_id}'.")

    own_conn = conn_override is None
    conn = conn_override if conn_override is not None else get_connection()
    try:
        _ensure_telemetry_hydrated(conn)
        core_cfg = get_core_settings(conn)
        plan = compute_job_plan(job_def, core_cfg)

        if manual:
            if not plan["parent_app_enabled"]:
                raise ValueError(f"Enable the parent app '{job_def.app_id}' before running this job.")
            if job_def.requires_local_llm and not plan["local_llm_enabled"]:
                raise ValueError("Enable Local LLM in System Settings before running this local job.")
        elif not plan["can_run"]:
            return {"status": "skipped", "plan": plan, "telemetry": _get_telemetry_copy(job_id)}

        if not manual and job_id in _ALPHA_SHARED_JOB_IDS:
            if is_alpha_standalone():
                if _active_credenza_alpha_lease() is not None:
                    telem = _update_telemetry(
                        job_id,
                        running=False,
                        last_status="deferred",
                        last_summary="Yielded — Credenza (:8080) scheduler active on shared alpha.db",
                        last_error="",
                    )
                    return {
                        "status": "deferred",
                        "retry_in_sec": 60,
                        "plan": plan,
                        "telemetry": telem,
                    }
            else:
                _touch_credenza_alpha_lease_safe()

        if not manual and job_def.requires_local_llm and is_interactive_local_llm_busy():
            telem = _update_telemetry(
                job_id,
                running=False,
                last_status="deferred",
                last_summary="Deferred — interactive Local LLM request active",
                last_error="",
            )
            return {
                "status": "deferred",
                "retry_in_sec": 30,
                "plan": plan,
                "telemetry": telem,
            }

        acquired_batch_lock = False
        if job_def.lane == "batch_gpu":
            if manual:
                acquired_batch_lock = _BATCH_GPU_SERIAL_LOCK.acquire(blocking=True, timeout=0.5)
            else:
                acquired_batch_lock = _BATCH_GPU_SERIAL_LOCK.acquire(blocking=False)
            if not acquired_batch_lock:
                active_name = _ACTIVE_BATCH_GPU_JOB or "another Batch/GPU job"
                if not manual:
                    telem = _update_telemetry(
                        job_id,
                        running=False,
                        last_status="deferred",
                        last_summary=f"Deferred — Batch/GPU lane busy ({active_name})",
                        last_error="",
                    )
                    return {
                        "status": "deferred",
                        "retry_in_sec": 30,
                        "plan": plan,
                        "telemetry": telem,
                    }
                return {
                    "status": "deferred",
                    "message": f"Batch/GPU lane is currently running {active_name}. Try again once it finishes.",
                    "plan": plan,
                    "telemetry": _get_telemetry_copy(job_id),
                }
            _ACTIVE_BATCH_GPU_JOB = job_def.name

        try:
            lock = _get_job_lock(job_id)
            if not lock.acquire(blocking=manual):
                telem = _get_telemetry_copy(job_id)
                return {"status": "already_running", "plan": plan, "telemetry": telem}

            t0 = time.perf_counter()
            _update_telemetry(job_id, running=True, last_error="")
            try:
                summary = _execute_job_handler(job_id, conn, plan, manual=manual)
                dur_ms = int(round((time.perf_counter() - t0) * 1000.0))
                prev = _get_telemetry_copy(job_id)
                telem = _update_telemetry(
                    job_id,
                    running=False,
                    last_run_at=datetime.now(timezone.utc).isoformat(),
                    last_duration_ms=dur_ms,
                    last_status="ok",
                    last_summary=summary,
                    last_error="",
                    run_count=int(prev.get("run_count") or 0) + 1,
                )
                _persist_telemetry_entry(conn, job_id, telem)
                if manual:
                    notify_scheduler_wakeup()
                return {"status": "ok", "plan": plan, "telemetry": telem}
            except Exception as exc:
                dur_ms = int(round((time.perf_counter() - t0) * 1000.0))
                err_text = str(exc) or exc.__class__.__name__
                if job_def.requires_local_llm:
                    logger.warning("%s skipped or failed: %s", job_def.name, err_text)
                else:
                    logger.exception("%s failed", job_def.name)
                telem = _update_telemetry(
                    job_id,
                    running=False,
                    last_run_at=datetime.now(timezone.utc).isoformat(),
                    last_duration_ms=dur_ms,
                    last_status="error",
                    last_summary="",
                    last_error=err_text[:400],
                )
                _persist_telemetry_entry(conn, job_id, telem)
                if manual:
                    notify_scheduler_wakeup()
                return {"status": "error", "error": err_text, "plan": plan, "telemetry": telem}
            finally:
                lock.release()
        finally:
            if acquired_batch_lock:
                _ACTIVE_BATCH_GPU_JOB = None
                _BATCH_GPU_SERIAL_LOCK.release()
    finally:
        if own_conn:
            conn.close()


def get_jobs_status_snapshot(conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Return runtime telemetry, effective states, and active market window summary for all jobs."""
    own_conn = conn is None
    db_conn = conn if conn is not None else get_connection()
    try:
        _ensure_telemetry_hydrated(db_conn)
        core_cfg = get_core_settings(db_conn)
    finally:
        if own_conn:
            db_conn.close()

    now = datetime.now(timezone.utc)
    sched = normalize_market_refresh_schedule(core_cfg.get("market_refresh_schedule"))
    win = evaluate_market_window(sched, now_utc=now)
    yielded_to_credenza = _active_credenza_alpha_lease() is not None

    jobs_out: List[Dict[str, Any]] = []
    for job_def in list_registered_jobs():
        plan = compute_job_plan(job_def, core_cfg, now_utc=now)
        telem = _get_telemetry_copy(job_def.id)
        last_status = telem.get("last_status") or "idle"
        effective_state = plan["effective_state"]
        state_label = plan["state_label"]
        if telem.get("running"):
            effective_state = "running"
            state_label = "Running..."
        elif (
            (yielded_to_credenza and job_def.id in _ALPHA_SHARED_JOB_IDS and plan["can_run"])
            or (last_status == "deferred" and plan["can_run"] and "Yielded" in (telem.get("last_summary") or ""))
        ):
            effective_state = "deferred"
            state_label = "Yielded (Credenza active)"
        elif last_status == "deferred" and plan["can_run"]:
            effective_state = "deferred"
            state_label = (
                "Deferred (Batch/GPU busy)"
                if "Batch/GPU" in (telem.get("last_summary") or "")
                else "Deferred (Local LLM busy)"
            )

        jobs_out.append(
            {
                "id": job_def.id,
                "app_id": job_def.app_id,
                "name": job_def.name,
                "description": job_def.description,
                "lane": job_def.lane,
                "requires_local_llm": job_def.requires_local_llm,
                "enabled": plan["enabled"],
                "parent_app_enabled": plan["parent_app_enabled"],
                "can_run": plan["can_run"],
                "effective_state": effective_state,
                "state_label": state_label,
                "execution_mode": plan["execution_mode"],
                "configured_interval_sec": plan["configured_interval_sec"],
                "effective_interval_sec": plan["effective_interval_sec"],
                "running": bool(telem.get("running", False)),
                "last_run_at": telem.get("last_run_at"),
                "last_duration_ms": telem.get("last_duration_ms"),
                "last_status": last_status,
                "last_summary": telem.get("last_summary") or "",
                "last_error": telem.get("last_error") or "",
                "next_run_at": telem.get("next_run_at") if plan["can_run"] else None,
                "run_count": int(telem.get("run_count") or 0),
            }
        )

    return {
        "in_active_market_window": win["in_active_window"],
        "market_window_label": win["window_label"],
        "market_session": win["session_key"],
        "market_session_label": win["session_label"],
        "recommended_ticker_poll_sec": win["recommended_ticker_poll_sec"],
        "market_refresh_schedule": sched,
        "local_llm_enabled": bool(core_cfg.get("local_llm_enabled", False)),
        "local_llm_interactive_busy": is_interactive_local_llm_busy(),
        "batch_gpu_lane_paused": bool(core_cfg.get("batch_gpu_lane_paused", False)),
        "active_batch_gpu_job": _ACTIVE_BATCH_GPU_JOB,
        "jobs": jobs_out,
        "generated_at": now.isoformat(),
    }


def _read_job_plan_sync(job_id: str) -> Dict[str, Any]:
    job_def = get_registered_job(job_id)
    if job_def is None:
        raise KeyError(f"Unknown background job '{job_id}'.")
    conn = get_connection()
    try:
        core_cfg = get_core_settings(conn)
        return compute_job_plan(job_def, core_cfg)
    finally:
        conn.close()


async def _job_loop(job_id: str) -> None:
    loop = asyncio.get_running_loop()
    ev = asyncio.Event()
    sub = (loop, ev)
    with _WAKEUP_LOCK:
        _WAKEUP_SUBSCRIBERS.append(sub)

    is_startup = True
    retry_delay_sec: Optional[float] = None

    try:
        while True:
            try:
                plan = await asyncio.to_thread(_read_job_plan_sync, job_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Failed to read plan for background job %s", job_id)
                await asyncio.sleep(30.0)
                continue

            if not plan["can_run"]:
                is_startup = False
                _update_telemetry(job_id, next_run_at=None)
                ev.clear()
                await ev.wait()
                ev.clear()
                continue

            telem = _get_telemetry_copy(job_id)
            if retry_delay_sec is not None:
                delay_sec = max(0.0, float(retry_delay_sec))
                retry_delay_sec = None
            else:
                delay_sec = compute_remaining_delay_sec(
                    job_id,
                    plan["effective_interval_sec"],
                    telem.get("last_run_at"),
                    is_startup=is_startup,
                )

            if delay_sec > 0.0:
                next_ts = (datetime.now(timezone.utc) + timedelta(seconds=delay_sec)).isoformat()
                _update_telemetry(job_id, next_run_at=next_ts)
                ev.clear()
                try:
                    await asyncio.wait_for(ev.wait(), timeout=delay_sec)
                    ev.clear()
                    # Settings changed or manual run occurred while waiting -> recompute remaining delay
                    is_startup = False
                    continue
                except asyncio.TimeoutError:
                    pass

            is_startup = False
            _update_telemetry(job_id, next_run_at=None)
            job_def = get_registered_job(job_id)
            executor = _get_lane_executor(job_def.lane if job_def else "fast")
            result = await loop.run_in_executor(executor, lambda: execute_job_sync(job_id, manual=False))
            status_val = result.get("status")
            if status_val == "deferred":
                retry_delay_sec = float(result.get("retry_in_sec") or 30.0)
            elif status_val in ("skipped", "already_running"):
                retry_delay_sec = 30.0
    except asyncio.CancelledError:
        return
    finally:
        with _WAKEUP_LOCK:
            if sub in _WAKEUP_SUBSCRIBERS:
                _WAKEUP_SUBSCRIBERS.remove(sub)
        _update_telemetry(job_id, next_run_at=None)


async def _credenza_alpha_lease_loop() -> None:
    try:
        while True:
            await asyncio.to_thread(_touch_credenza_alpha_lease_safe)
            await asyncio.sleep(_LEASE_HEARTBEAT_INTERVAL_SEC)
    except asyncio.CancelledError:
        return
    finally:
        await asyncio.to_thread(_release_credenza_alpha_lease_safe)


def start_background_scheduler() -> List[asyncio.Task]:
    """Spawn one adaptive async scheduler task per registered background job."""
    try:
        _ensure_telemetry_hydrated()
    except Exception:
        logger.exception("Failed initial job telemetry hydration")
    tasks = [asyncio.create_task(_job_loop(job.id)) for job in list_registered_jobs()]
    from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

    testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
    if not is_alpha_standalone() and not is_briefcase_standalone() and not testing_mode:
        tasks.append(asyncio.create_task(_credenza_alpha_lease_loop()))
    return tasks


async def stop_background_scheduler(tasks: List[asyncio.Task]) -> None:
    """Cancel and cleanly await all running background scheduler tasks."""
    for task in tasks:
        task.cancel()
    for task in tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass
    _release_credenza_alpha_lease_safe()
    _shutdown_lane_executors()
