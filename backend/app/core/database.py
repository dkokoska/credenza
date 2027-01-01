import importlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

from .registry import (
    get_default_background_jobs,
    get_default_enabled_apps,
    get_default_job_intervals_sec,
    list_registered_jobs,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "stockpicker.db"
DB_PATH = DEFAULT_DB_PATH

DEFAULT_MARKET_REFRESH_SCHEDULE: Dict[str, Any] = {
    "mode": "work_hours",                 # "work_hours" | "rth_only" | "always_fast"
    "timezone": "America/New_York",       # "America/New_York" | "local"
    "work_start_hour": 7,                 # 0..23
    "work_end_hour": 18,                  # 1..24
    "weekdays_only": True,                # Mon-Fri
    "active_interval_sec": 60,            # 30..3600 (default 1 min)
    "offhours_mode": "23x5_crypto",       # "23x5_crypto" | "throttled" | "paused"
    "offhours_interval_sec": 900,         # 60..14400 (default 15 min)
    "offhours_full_refresh": "throttled", # "throttled" | "paused"
    "desk_extended_tickers": True,        # Show pre/post & ES/NQ futures on Desk ticker outside RTH
}

_VALID_SCHEDULE_MODES = {"work_hours", "rth_only", "always_fast"}
_VALID_SCHEDULE_TIMEZONES = {"America/New_York", "local"}
_VALID_OFFHOURS_MODES = {"23x5_crypto", "throttled", "paused"}
_VALID_OFFHOURS_FULL = {"throttled", "paused"}

DEFAULT_UI_THEME = "midnight"
VALID_UI_THEMES = (
    "midnight",
    "oled",
    "amber",
    "emerald",
    "crimson",
    "tokyo",
    "nordic",
    "gruvbox",
    "monochrome",
    "catppuccin",
    "rosepine",
    "dracula",
    "solarized",
    "copper",
    "everforest",
)


def normalize_ui_theme(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    return val if val in VALID_UI_THEMES else DEFAULT_UI_THEME


def normalize_market_refresh_schedule(raw: Any) -> Dict[str, Any]:
    merged = dict(DEFAULT_MARKET_REFRESH_SCHEDULE)
    if not isinstance(raw, dict):
        return merged

    mode = str(raw.get("mode") or merged["mode"]).strip().lower()
    if mode in _VALID_SCHEDULE_MODES:
        merged["mode"] = mode

    tz = str(raw.get("timezone") or merged["timezone"]).strip()
    if tz in _VALID_SCHEDULE_TIMEZONES:
        merged["timezone"] = tz

    try:
        if raw.get("work_start_hour") is not None:
            merged["work_start_hour"] = max(0, min(23, int(raw["work_start_hour"])))
    except (TypeError, ValueError):
        pass

    try:
        if raw.get("work_end_hour") is not None:
            merged["work_end_hour"] = max(1, min(24, int(raw["work_end_hour"])))
    except (TypeError, ValueError):
        pass

    if raw.get("weekdays_only") is not None:
        merged["weekdays_only"] = bool(raw["weekdays_only"])

    try:
        if raw.get("active_interval_sec") is not None:
            merged["active_interval_sec"] = max(30, min(3600, int(raw["active_interval_sec"])))
    except (TypeError, ValueError):
        pass

    off_mode = str(raw.get("offhours_mode") or merged["offhours_mode"]).strip().lower()
    if off_mode in _VALID_OFFHOURS_MODES:
        merged["offhours_mode"] = off_mode

    try:
        if raw.get("offhours_interval_sec") is not None:
            merged["offhours_interval_sec"] = max(60, min(14400, int(raw["offhours_interval_sec"])))
    except (TypeError, ValueError):
        pass

    off_full = str(raw.get("offhours_full_refresh") or merged["offhours_full_refresh"]).strip().lower()
    if off_full in _VALID_OFFHOURS_FULL:
        merged["offhours_full_refresh"] = off_full

    if raw.get("desk_extended_tickers") is not None:
        merged["desk_extended_tickers"] = bool(raw["desk_extended_tickers"])

    return merged


DEFAULT_CHEF_FLUX_BATCH_SIZE = 24
DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE = 2
DEFAULT_PHOTOS_VISION_BATCH_SIZE = 24


def normalize_chef_flux_batch_size(raw: Any) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_CHEF_FLUX_BATCH_SIZE
    return max(1, min(200, val))


def normalize_chef_flux_gpu_batch_size(raw: Any) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE
    return max(1, min(4, val))


def normalize_photos_vision_batch_size(raw: Any) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_PHOTOS_VISION_BATCH_SIZE
    return max(1, min(100, val))


def normalize_job_intervals_sec(raw: Any) -> Dict[str, int]:
    defaults = get_default_job_intervals_sec()
    if not isinstance(raw, dict):
        return defaults
    defs_by_id = {j.id: j for j in list_registered_jobs()}
    out = dict(defaults)
    for k, v in raw.items():
        job_def = defs_by_id.get(str(k))
        if not job_def:
            continue
        try:
            sec = int(v)
            out[job_def.id] = max(job_def.min_interval_sec, min(job_def.max_interval_sec, sec))
        except (TypeError, ValueError):
            continue
    return out

_SCHEMA_INITIALIZERS: List[Callable[[sqlite3.Connection], None]] = []
_WAL_LOCK = threading.Lock()
_WAL_INITIALIZED: set[str] = set()


def register_schema_initializer(fn: Callable[[sqlite3.Connection], None]) -> Callable[[sqlite3.Connection], None]:
    if fn not in _SCHEMA_INITIALIZERS:
        _SCHEMA_INITIALIZERS.append(fn)
    return fn


def _ensure_builtin_app_schemas_registered() -> None:
    from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

    mods = ["app.core.metis_db"]
    if is_alpha_standalone():
        mods.append("app.apps.stocks.schema")
    elif is_briefcase_standalone():
        mods.append("app.apps.sitroom.schema")
    else:
        mods.extend(
            [
                "app.apps.stocks.schema",
                "app.apps.baseball.schema",
                "app.apps.sitroom.schema",
                "app.apps.watchroom.schema",
            ]
        )
    for mod_name in mods:
        importlib.import_module(mod_name)


def _get_conn_db_file(conn: sqlite3.Connection) -> Path | None:
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            name = row["name"] if isinstance(row, sqlite3.Row) else row[1]
            filepath = row["file"] if isinstance(row, sqlite3.Row) else row[2]
            if name == "main" and str(filepath or "").strip():
                return Path(str(filepath).strip())
    except Exception:
        pass
    return None


def _is_same_db_file(conn: sqlite3.Connection, target_path: Path) -> bool:
    conn_file = _get_conn_db_file(conn)
    if conn_file is None:
        return True
    try:
        return conn_file.resolve() == Path(target_path).resolve()
    except Exception:
        return False


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path or DB_PATH
    resolved_key = str(Path(target).resolve())
    conn = sqlite3.connect(str(target), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000;")
    with _WAL_LOCK:
        if resolved_key not in _WAL_INITIALIZED:
            conn.execute("PRAGMA journal_mode=WAL;")
            _WAL_INITIALIZED.add(resolved_key)
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    # Transparently attach dedicated metis.db when configured for this core DB
    try:
        from . import metis_store

        metis_path = metis_store.resolve_metis_db_path(Path(target))
        if metis_path is not None and metis_path.resolve() != Path(target).resolve():
            metis_store.init_metis_db(metis_path, legacy_source_db_path=Path(target))
            conn.execute("ATTACH DATABASE ? AS metis", (str(metis_path),))
    except Exception:
        pass
    return conn


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if row is not None:
        return True
    try:
        attached = {
            str(r[1]) for r in conn.execute("PRAGMA database_list").fetchall()
        }
        if "metis" in attached:
            row_m = conn.execute(
                "SELECT 1 FROM metis.sqlite_master WHERE type = 'table' AND name = ?",
                (table_name,),
            ).fetchone()
            return row_m is not None
    except Exception:
        pass
    return False


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """Public schema-aware table existence check (checks main and attached metis DB)."""
    return _table_exists(conn, table_name)


def _default_core_settings() -> Dict[str, Any]:
    return {
        "gemini_api_key": "",
        "gemini_model": "gemini-3.5-flash-lite",
        "gemini_live_model": "gemini-4-live",
        "local_llm_enabled": False,
        "local_llm_url": "http://127.0.0.1:8081",
        "local_llm_model": "",
        "local_llm_routing": "hybrid",
        "local_llm_app_routes": {},
        "tmdb_api_key": "",
        "google_places_api_key": "",
        "ticketmaster_api_key": "",
        "nps_api_key": "",
        "firecrawl_api_key": "",
        "finnhub_api_key": "",
        "home_city": "",
        "home_airport": "",
        "ui_theme": DEFAULT_UI_THEME,
        "enabled_apps": get_default_enabled_apps(),
        "background_jobs": get_default_background_jobs(),
        "job_intervals_sec": get_default_job_intervals_sec(),
        "market_refresh_schedule": dict(DEFAULT_MARKET_REFRESH_SCHEDULE),
        "chef_flux_batch_size": DEFAULT_CHEF_FLUX_BATCH_SIZE,
        "chef_flux_gpu_batch_size": DEFAULT_CHEF_FLUX_GPU_BATCH_SIZE,
        "photos_vision_batch_size": DEFAULT_PHOTOS_VISION_BATCH_SIZE,
        "batch_gpu_lane_paused": False,
        "photos_auto_trash_on_scan": False,
    }


def init_db(db_path: Path | None = None) -> None:
    _ensure_builtin_app_schemas_registered()
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS core_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS core_agent_threads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                app_id TEXT NOT NULL,
                title TEXT NOT NULL,
                context_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS core_agent_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tool_steps_json TEXT NOT NULL DEFAULT '[]',
                cards_json TEXT NOT NULL DEFAULT '[]',
                model TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (thread_id) REFERENCES core_agent_threads(id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_core_agent_threads_app ON core_agent_threads(app_id, updated_at DESC)"
        )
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
            CREATE TABLE IF NOT EXISTS firecrawl_scrape_cache (
                url TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                markdown TEXT NOT NULL DEFAULT '',
                html TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'firecrawl',
                credits_used INTEGER NOT NULL DEFAULT 1,
                fetched_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS core_clips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                excerpt TEXT NOT NULL DEFAULT '',
                image_url TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                clip_type TEXT NOT NULL DEFAULT 'note',
                suggested_app TEXT NOT NULL DEFAULT 'metis',
                tags_json TEXT NOT NULL DEFAULT '[]',
                routed_to TEXT NOT NULL DEFAULT '',
                routed_ref TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_core_clips_archived_created "
            "ON core_clips(archived, created_at DESC)"
        )

        target_db = Path(db_path or DB_PATH).resolve()
        is_active_core_db = target_db == Path(DB_PATH).resolve()
        try:
            from ..apps.stocks.db import resolve_alpha_db_path

            alpha_shares_core = resolve_alpha_db_path().resolve() == target_db
        except Exception:
            alpha_shares_core = True

        from . import metis_store

        target_core = Path(db_path or DB_PATH)
        metis_target = metis_store.resolve_metis_db_path(target_core)
        separate_metis = (
            metis_target is not None and metis_target.resolve() != target_core.resolve()
        )
        for init_fn in _SCHEMA_INITIALIZERS:
            if (
                is_active_core_db
                and not alpha_shares_core
                and getattr(init_fn, "__module__", "") == "app.apps.stocks.schema"
            ):
                continue
            if separate_metis and getattr(init_fn, "__module__", "") == "app.core.metis_db":
                continue
            init_fn(conn)

        if separate_metis and metis_target is not None:
            metis_store.init_metis_db(metis_target, legacy_source_db_path=target_core)

        from .curated_lists import init_curated_lists_schema
        init_curated_lists_schema(conn)

        defaults = _default_core_settings()
        for key, val in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO core_settings (key, value) VALUES (?, ?)",
                (key, json.dumps(val)),
            )

        # One-time migration: copy legacy settings.gemini_api_key if core_settings key is empty
        core_key_row = conn.execute(
            "SELECT value FROM core_settings WHERE key = 'gemini_api_key'"
        ).fetchone()
        current_core_key = ""
        if core_key_row is not None:
            try:
                current_core_key = str(json.loads(core_key_row["value"]) or "").strip()
            except Exception:
                current_core_key = str(core_key_row["value"] or "").strip()

        if not current_core_key and _table_exists(conn, "settings"):
            legacy_row = conn.execute(
                "SELECT value FROM settings WHERE key = 'gemini_api_key'"
            ).fetchone()
            if legacy_row is not None:
                try:
                    legacy_key = str(json.loads(legacy_row["value"]) or "").strip()
                except Exception:
                    legacy_key = str(legacy_row["value"] or "").strip()
                if legacy_key:
                    conn.execute(
                        "INSERT INTO core_settings (key, value) VALUES ('gemini_api_key', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (json.dumps(legacy_key),),
                    )

        conn.commit()
    finally:
        conn.close()


def get_core_settings(conn: sqlite3.Connection) -> Dict[str, Any]:
    defaults = _default_core_settings()
    if not _table_exists(conn, "core_settings"):
        # If caller passed an Alpha-only connection (alpha.db), read core_settings from core DB
        if not _is_same_db_file(conn, DB_PATH) and Path(DB_PATH).exists():
            core_conn = get_connection(DB_PATH)
            try:
                if _table_exists(core_conn, "core_settings"):
                    return get_core_settings(core_conn)
            finally:
                core_conn.close()
        return defaults

    rows = conn.execute("SELECT key, value FROM core_settings").fetchall()
    result: Dict[str, Any] = {
        "gemini_api_key": defaults["gemini_api_key"],
        "gemini_model": defaults["gemini_model"],
        "gemini_live_model": defaults["gemini_live_model"],
        "local_llm_enabled": defaults["local_llm_enabled"],
        "local_llm_url": defaults["local_llm_url"],
        "local_llm_model": defaults["local_llm_model"],
        "local_llm_routing": defaults["local_llm_routing"],
        "local_llm_app_routes": dict(defaults["local_llm_app_routes"]),
        "tmdb_api_key": defaults["tmdb_api_key"],
        "google_places_api_key": defaults["google_places_api_key"],
        "ticketmaster_api_key": defaults["ticketmaster_api_key"],
        "nps_api_key": defaults["nps_api_key"],
        "firecrawl_api_key": defaults["firecrawl_api_key"],
        "finnhub_api_key": defaults["finnhub_api_key"],
        "home_city": defaults["home_city"],
        "home_airport": defaults["home_airport"],
        "ui_theme": defaults["ui_theme"],
        "enabled_apps": dict(defaults["enabled_apps"]),
        "background_jobs": dict(defaults["background_jobs"]),
        "job_intervals_sec": dict(defaults["job_intervals_sec"]),
        "market_refresh_schedule": dict(defaults["market_refresh_schedule"]),
        "chef_flux_batch_size": defaults["chef_flux_batch_size"],
        "chef_flux_gpu_batch_size": defaults["chef_flux_gpu_batch_size"],
        "photos_vision_batch_size": defaults["photos_vision_batch_size"],
        "batch_gpu_lane_paused": defaults["batch_gpu_lane_paused"],
        "photos_auto_trash_on_scan": defaults["photos_auto_trash_on_scan"],
    }
    for row in rows:
        key = row["key"]
        if key == "alpha_lock_config":
            continue
        try:
            parsed = json.loads(row["value"])
        except Exception:
            parsed = row["value"]
        if key in ("enabled_apps", "background_jobs") and isinstance(parsed, dict):
            merged = dict(defaults[key])
            for k, v in parsed.items():
                merged[str(k)] = bool(v)
            result[key] = merged
        elif key == "job_intervals_sec":
            result[key] = normalize_job_intervals_sec(parsed)
        elif key == "market_refresh_schedule":
            result[key] = normalize_market_refresh_schedule(parsed)
        elif key == "chef_flux_batch_size":
            result[key] = normalize_chef_flux_batch_size(parsed)
        elif key == "chef_flux_gpu_batch_size":
            result[key] = normalize_chef_flux_gpu_batch_size(parsed)
        elif key == "photos_vision_batch_size":
            result[key] = normalize_photos_vision_batch_size(parsed)
        elif key == "local_llm_app_routes" and isinstance(parsed, dict):
            result[key] = {str(k): str(v) for k, v in parsed.items()}
        elif key in ("local_llm_enabled", "batch_gpu_lane_paused", "photos_auto_trash_on_scan"):
            result[key] = bool(parsed)
        elif key == "ui_theme":
            result[key] = normalize_ui_theme(parsed)
        else:
            result[key] = parsed
    return result


def save_core_settings(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    to_save = dict(payload)

    # Keep stocks_ticker_pulse interval <-> market_refresh_schedule.active_interval_sec aligned
    has_intervals = "job_intervals_sec" in to_save and isinstance(to_save["job_intervals_sec"], dict)
    has_schedule = "market_refresh_schedule" in to_save and isinstance(to_save["market_refresh_schedule"], dict)
    if has_intervals or has_schedule:
        existing = get_core_settings(conn)
        merged_intervals = normalize_job_intervals_sec(
            {**(existing.get("job_intervals_sec") or {}), **(to_save.get("job_intervals_sec") or {})}
        )
        merged_schedule = normalize_market_refresh_schedule(
            {**(existing.get("market_refresh_schedule") or {}), **(to_save.get("market_refresh_schedule") or {})}
        )
        if has_schedule and to_save["market_refresh_schedule"].get("active_interval_sec") is not None:
            merged_intervals["stocks_ticker_pulse"] = max(30, min(3600, int(merged_schedule["active_interval_sec"])))
        elif has_intervals and to_save["job_intervals_sec"].get("stocks_ticker_pulse") is not None:
            merged_schedule["active_interval_sec"] = max(30, min(3600, int(merged_intervals["stocks_ticker_pulse"])))
        if has_intervals:
            to_save["job_intervals_sec"] = merged_intervals
        elif has_schedule:
            to_save["job_intervals_sec"] = merged_intervals
        to_save["market_refresh_schedule"] = merged_schedule

    if "chef_flux_batch_size" in to_save and to_save["chef_flux_batch_size"] is not None:
        to_save["chef_flux_batch_size"] = normalize_chef_flux_batch_size(to_save["chef_flux_batch_size"])
    if "chef_flux_gpu_batch_size" in to_save and to_save["chef_flux_gpu_batch_size"] is not None:
        to_save["chef_flux_gpu_batch_size"] = normalize_chef_flux_gpu_batch_size(to_save["chef_flux_gpu_batch_size"])
    if "photos_vision_batch_size" in to_save and to_save["photos_vision_batch_size"] is not None:
        to_save["photos_vision_batch_size"] = normalize_photos_vision_batch_size(to_save["photos_vision_batch_size"])
    if "batch_gpu_lane_paused" in to_save and to_save["batch_gpu_lane_paused"] is not None:
        to_save["batch_gpu_lane_paused"] = bool(to_save["batch_gpu_lane_paused"])
    if "photos_auto_trash_on_scan" in to_save and to_save["photos_auto_trash_on_scan"] is not None:
        to_save["photos_auto_trash_on_scan"] = bool(to_save["photos_auto_trash_on_scan"])
    if "ui_theme" in to_save and to_save["ui_theme"] is not None:
        to_save["ui_theme"] = normalize_ui_theme(to_save["ui_theme"])

    for key in (
        "gemini_api_key",
        "gemini_model",
        "gemini_live_model",
        "local_llm_enabled",
        "local_llm_url",
        "local_llm_model",
        "local_llm_routing",
        "local_llm_app_routes",
        "tmdb_api_key",
        "google_places_api_key",
        "ticketmaster_api_key",
        "nps_api_key",
        "firecrawl_api_key",
        "finnhub_api_key",
        "home_city",
        "home_airport",
        "ui_theme",
        "enabled_apps",
        "background_jobs",
        "job_intervals_sec",
        "market_refresh_schedule",
        "chef_flux_batch_size",
        "chef_flux_gpu_batch_size",
        "photos_vision_batch_size",
        "batch_gpu_lane_paused",
        "photos_auto_trash_on_scan",
        "photos_library_root",
    ):
        if key in to_save and to_save[key] is not None:
            conn.execute(
                "INSERT INTO core_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(to_save[key])),
            )

    def _sync_alpha_setting(key: str, value: Any) -> None:
        if _table_exists(conn, "settings"):
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            return
        try:
            from ..apps.stocks.db import get_alpha_connection, resolve_alpha_db_path

            alpha_path = resolve_alpha_db_path()
            if not _is_same_db_file(conn, alpha_path):
                aconn = get_alpha_connection(alpha_path)
                try:
                    if _table_exists(aconn, "settings"):
                        aconn.execute(
                            "INSERT INTO settings (key, value) VALUES (?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                            (key, json.dumps(value)),
                        )
                        aconn.commit()
                finally:
                    aconn.close()
        except Exception:
            pass

    if "gemini_api_key" in to_save and to_save["gemini_api_key"] is not None:
        _sync_alpha_setting("gemini_api_key", str(to_save["gemini_api_key"]))

    if (
        isinstance(to_save.get("job_intervals_sec"), dict)
        and to_save["job_intervals_sec"].get("stocks_watchlist_refresh") is not None
    ):
        mins = max(1, int(round(int(to_save["job_intervals_sec"]["stocks_watchlist_refresh"]) / 60)))
        _sync_alpha_setting("refresh_interval_minutes", mins)

    conn.commit()
    return get_core_settings(conn)
