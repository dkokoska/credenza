import importlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

from .registry import get_default_background_jobs, get_default_enabled_apps

DB_PATH = Path(__file__).resolve().parent.parent.parent / "stockpicker.db"

_SCHEMA_INITIALIZERS: List[Callable[[sqlite3.Connection], None]] = []
_WAL_LOCK = threading.Lock()
_WAL_INITIALIZED: set[str] = set()


def register_schema_initializer(fn: Callable[[sqlite3.Connection], None]) -> Callable[[sqlite3.Connection], None]:
    if fn not in _SCHEMA_INITIALIZERS:
        _SCHEMA_INITIALIZERS.append(fn)
    return fn


def _ensure_builtin_app_schemas_registered() -> None:
    for mod_name in (
        "app.apps.stocks.schema",
        "app.apps.essays.schema",
        "app.apps.baseball.schema",
        "app.apps.sitroom.schema",
        "app.apps.watchroom.schema",
    ):
        importlib.import_module(mod_name)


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
    return conn


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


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
        "home_city": "",
        "home_airport": "",
        "enabled_apps": get_default_enabled_apps(),
        "background_jobs": get_default_background_jobs(),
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

        for init_fn in _SCHEMA_INITIALIZERS:
            init_fn(conn)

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
        "home_city": defaults["home_city"],
        "home_airport": defaults["home_airport"],
        "enabled_apps": dict(defaults["enabled_apps"]),
        "background_jobs": dict(defaults["background_jobs"]),
    }
    for row in rows:
        key = row["key"]
        try:
            parsed = json.loads(row["value"])
        except Exception:
            parsed = row["value"]
        if key in ("enabled_apps", "background_jobs") and isinstance(parsed, dict):
            merged = dict(defaults[key])
            for k, v in parsed.items():
                merged[str(k)] = bool(v)
            result[key] = merged
        elif key == "local_llm_app_routes" and isinstance(parsed, dict):
            result[key] = {str(k): str(v) for k, v in parsed.items()}
        elif key == "local_llm_enabled":
            result[key] = bool(parsed)
        else:
            result[key] = parsed
    return result


def save_core_settings(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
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
        "home_city",
        "home_airport",
        "enabled_apps",
        "background_jobs",
    ):
        if key in payload and payload[key] is not None:
            conn.execute(
                "INSERT INTO core_settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(payload[key])),
            )

    if "gemini_api_key" in payload and payload["gemini_api_key"] is not None and _table_exists(conn, "settings"):
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('gemini_api_key', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(str(payload["gemini_api_key"])),),
        )

    conn.commit()
    return get_core_settings(conn)
