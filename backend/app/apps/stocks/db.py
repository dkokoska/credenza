"""Dedicated SQLite database management for Alpha (stocks domain).

Both embedded Credenza (:8080) and Standalone Alpha (:8085) resolve Alpha data
through ``get_alpha_connection()``, pointing to ``backend/alpha.db`` by default
(or ``ALPHA_DB_PATH`` when set).

For full backward compatibility with legacy tests that only monkeypatch
``core.database.DB_PATH``, ``resolve_alpha_db_path()`` automatically returns
``database.DB_PATH`` whenever ``DB_PATH`` differs from ``DEFAULT_DB_PATH`` and
no explicit ``ALPHA_DB_PATH`` override is set.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, Iterator, List, Optional, Tuple

from ...core import database

logger = logging.getLogger(__name__)

DEFAULT_ALPHA_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "alpha.db"
ALPHA_DB_PATH: Optional[Path] = None

_ALPHA_MIGRATION_SENTINEL = "__alpha_db_migrated_v1"
CREDENZA_ALPHA_LEASE_KEY = "__credenza_alpha_scheduler_lease"
CREDENZA_ALPHA_LEASE_TTL_SEC = 90
_ALPHA_SCHEMA_LOCK = threading.Lock()
_ALPHA_INITIALIZED_PATHS: set[str] = set()

ALPHA_TABLES: Tuple[str, ...] = (
    "ai_cache",
    "alerts",
    "alpha_academy_guides",
    "alpha_academy_walkthrough_cache",
    "custom_price_targets",
    "endgame_plan",
    "endgame_scenarios",
    "investment_theses",
    "macro_regime_history",
    "portfolio_holdings",
    "portfolio_snapshots",
    "portfolio_transactions",
    "prebuy_items",
    "prebuy_promote_history",
    "price_target_history",
    "score_history",
    "scoring_settings_history",
    "screener_cache",
    "settings",
    "signal_ledger",
    "stock_company_profiles",
    "stocks",
    "thesis_checkpoints",
    "youtube_analyses",
    "youtube_channels",
)


def reset_alpha_db_state() -> None:
    """Clear in-memory initialization cache (used in tests)."""
    with _ALPHA_SCHEMA_LOCK:
        _ALPHA_INITIALIZED_PATHS.clear()


def resolve_alpha_db_path(db_path: Optional[Path] = None) -> Path:
    """Resolve the active Alpha SQLite database file path."""
    if db_path is not None:
        return Path(db_path)
    if ALPHA_DB_PATH is not None:
        return Path(ALPHA_DB_PATH)
    env_override = os.environ.get("ALPHA_DB_PATH", "").strip()
    if env_override:
        return Path(env_override)
    try:
        cur_core = Path(database.DB_PATH).resolve()
        default_core = Path(database.DEFAULT_DB_PATH).resolve()
        if cur_core != default_core:
            # Legacy tests monkeypatch database.DB_PATH without touching ALPHA_DB_PATH.
            # When running Standalone Alpha via alpha_main.py, ALPHA_DB_PATH is explicitly set.
            return Path(database.DB_PATH)
    except Exception:
        pass
    return DEFAULT_ALPHA_DB_PATH


def _table_exists(conn: sqlite3.Connection, table_name: str, schema_name: str = "main") -> bool:
    row = conn.execute(
        f'SELECT 1 FROM "{schema_name}".sqlite_master WHERE type = \'table\' AND name = ?',
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str, schema_name: str = "main") -> List[str]:
    rows = conn.execute(f'PRAGMA "{schema_name}".table_info("{table_name}")').fetchall()
    return [str(r[1]) for r in rows]


def _get_target_db_file(conn: sqlite3.Connection) -> Optional[Path]:
    try:
        for row in conn.execute("PRAGMA database_list").fetchall():
            if row[1] == "main" and row[2]:
                return Path(str(row[2]))
    except Exception:
        pass
    return None


def migrate_alpha_from_legacy_db(
    source_db_path: Path,
    target_conn: sqlite3.Connection,
    *,
    force: bool = False,
) -> Dict[str, int]:
    """Non-destructively copy Alpha tables from a legacy stockpicker.db into alpha.db.

    Never modifies or drops anything in ``source_db_path``. Idempotent via the
    ``__alpha_db_migrated_v1`` sentinel in Alpha's ``settings`` table.
    """
    copied: Dict[str, int] = {}
    src = Path(source_db_path)
    if not src.exists():
        return copied

    target_file = _get_target_db_file(target_conn)
    if target_file is not None:
        try:
            if src.resolve() == target_file.resolve():
                return copied
        except Exception:
            pass

    if not force:
        try:
            if _table_exists(target_conn, "settings"):
                sentinel = target_conn.execute(
                    "SELECT value FROM settings WHERE key = ?",
                    (_ALPHA_MIGRATION_SENTINEL,),
                ).fetchone()
                if sentinel is not None:
                    return copied
            if _table_exists(target_conn, "stocks"):
                existing_stocks = int(
                    target_conn.execute("SELECT COUNT(*) FROM stocks").fetchone()[0]
                )
                if existing_stocks > 0:
                    target_conn.execute(
                        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, 'true')",
                        (_ALPHA_MIGRATION_SENTINEL,),
                    )
                    target_conn.commit()
                    return copied
        except Exception as exc:
            logger.debug("Alpha migration sentinel check failed: %s", exc)
            return copied

    src_conn: Optional[sqlite3.Connection] = None
    try:
        src_uri = f"file:{src.resolve().as_posix()}?mode=ro"
        src_conn = sqlite3.connect(src_uri, uri=True, timeout=15.0)
        src_conn.row_factory = sqlite3.Row

        # Preserve youtube_channels / stocks parent rows first
        ordered_tables: List[str] = [
            "settings",
            "stocks",
            "youtube_channels",
            *[t for t in ALPHA_TABLES if t not in ("settings", "stocks", "youtube_channels")],
        ]

        target_conn.execute("PRAGMA foreign_keys=OFF;")
        try:
            for tbl in ordered_tables:
                if not _table_exists(src_conn, tbl, "main"):
                    continue
                if not _table_exists(target_conn, tbl, "main"):
                    continue
                src_cols = _table_columns(src_conn, tbl, "main")
                dst_cols = set(_table_columns(target_conn, tbl, "main"))
                common_cols = [c for c in src_cols if c in dst_cols]
                if not common_cols:
                    continue
                col_list = ", ".join(f'"{c}"' for c in common_cols)
                placeholders = ", ".join("?" for _ in common_cols)
                rows = src_conn.execute(f'SELECT {col_list} FROM "{tbl}"').fetchall()
                if not rows:
                    continue
                if tbl == "youtube_channels":
                    # Replace pre-seeded DEFAULT_YOUTUBE_CHANNELS with the user's legacy channels
                    # so previously deleted default channels are not resurrected during migration.
                    target_conn.execute('DELETE FROM "youtube_channels"')
                insert_verb = "INSERT OR REPLACE" if tbl == "settings" else "INSERT OR IGNORE"
                before_changes = target_conn.total_changes
                target_conn.executemany(
                    f'{insert_verb} INTO "{tbl}" ({col_list}) VALUES ({placeholders})',
                    [tuple(r) for r in rows],
                )
                delta = target_conn.total_changes - before_changes
                if delta > 0:
                    copied[tbl] = delta

            target_conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, 'true') "
                "ON CONFLICT(key) DO UPDATE SET value = 'true'",
                (_ALPHA_MIGRATION_SENTINEL,),
            )
            target_conn.commit()
        finally:
            target_conn.execute("PRAGMA foreign_keys=ON;")

        if copied:
            logger.info(
                "Migrated Alpha data non-destructively from %s (%d tables, %d rows)",
                src.name,
                len(copied),
                sum(copied.values()),
            )
    except Exception as exc:
        logger.warning("Alpha legacy migration skipped/failed from %s: %s", src, exc)
        try:
            target_conn.rollback()
        except Exception:
            pass
    finally:
        if src_conn is not None:
            try:
                src_conn.close()
            except Exception:
                pass
    return copied


def init_alpha_db(
    db_path: Optional[Path] = None,
    *,
    migrate_from_legacy: bool = True,
    legacy_source_path: Optional[Path] = None,
) -> Path:
    """Initialize Alpha SQLite schema and run one-time non-destructive migration if needed."""
    from .schema import init_schema

    target = resolve_alpha_db_path(db_path)
    resolved = str(target.resolve())
    with _ALPHA_SCHEMA_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = database.get_connection(target)
        try:
            init_schema(conn)
            testing_mode = os.environ.get("CREDENZA_TESTING", "").strip().lower() in ("1", "true", "yes")
            should_migrate = migrate_from_legacy and (legacy_source_path is not None or not testing_mode)
            if should_migrate:
                src = Path(legacy_source_path) if legacy_source_path is not None else Path(database.DEFAULT_DB_PATH)
                if src.resolve() != target.resolve():
                    migrate_alpha_from_legacy_db(src, conn)
            conn.commit()
            _ALPHA_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()
    return target


def get_alpha_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a SQLite connection to the active Alpha database (initializing schema once)."""
    target = resolve_alpha_db_path(db_path)
    resolved = str(target.resolve())
    if resolved not in _ALPHA_INITIALIZED_PATHS or not target.exists():
        init_alpha_db(target)
    return database.get_connection(target)


@contextmanager
def alpha_conn_for(conn: Optional[sqlite3.Connection] = None) -> Iterator[sqlite3.Connection]:
    """Yield an Alpha DB connection, reusing ``conn`` only when it targets the active Alpha DB file."""
    target = resolve_alpha_db_path()
    reuse = False
    if conn is not None:
        conn_file = _get_target_db_file(conn)
        if conn_file is None:
            # In-memory SQLite connection (e.g., unit test)
            reuse = True
        else:
            try:
                reuse = conn_file.resolve() == target.resolve()
            except Exception:
                reuse = False
    if reuse and conn is not None:
        yield conn
        return
    aconn = get_alpha_connection(target)
    try:
        yield aconn
    finally:
        aconn.close()


def ensure_alpha_seeded() -> None:
    """Seed benchmark tickers, S&P 500 universe (if empty), and baseline price targets."""
    from .durability import backfill_baseline_price_targets
    from .schema import get_settings
    from .scoring import rescore_all_stocks
    from .sp500_seeder import seed_sp500_into_db

    conn = get_alpha_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
            ) VALUES (?, ?, ?, 1, 0, '', 'sp500_seed', ?)
            """,
            [
                ("SPX:IND", "^GSPC", "S&P 500", now),
                ("COMP:IND", "^IXIC", "Nasdaq Composite", now),
                ("DJI", "^DJI", "Dow Jones Industrial Average", now),
                ("BTC-USD", "BTC-USD", "Bitcoin", now),
                ("GC=F", "GC=F", "Gold", now),
                ("CL=F", "CL=F", "WTI Crude Oil", now),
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


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def touch_credenza_alpha_lease(
    ttl_sec: int = CREDENZA_ALPHA_LEASE_TTL_SEC,
    *,
    pid: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> None:
    """Write/refresh Credenza's scheduler heartbeat lease in shared alpha.db (WAL-safe)."""
    try:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=int(ttl_sec))
        payload = {
            "owner": "credenza",
            "pid": int(pid if pid is not None else os.getpid()),
            "heartbeat_at": now.isoformat(),
            "expires_at": expires.isoformat(),
        }
        conn = get_alpha_connection(db_path)
        try:
            conn.execute(
                """
                INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
                VALUES (?, ?, 'scheduler_lease', ?)
                """,
                (CREDENZA_ALPHA_LEASE_KEY, json.dumps(payload), now.isoformat()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        logger.debug("Failed to touch Credenza Alpha scheduler lease", exc_info=True)


def release_credenza_alpha_lease(
    *,
    pid: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> None:
    """Delete Credenza's scheduler lease only if owned by ``pid`` (default current PID)."""
    target_pid = int(pid if pid is not None else os.getpid())
    try:
        conn = get_alpha_connection(db_path)
        try:
            row = conn.execute(
                "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
                (CREDENZA_ALPHA_LEASE_KEY,),
            ).fetchone()
            if not row or not row["payload_json"]:
                return
            data = json.loads(row["payload_json"])
            if int(data.get("pid") or -1) == target_pid:
                conn.execute("DELETE FROM ai_cache WHERE cache_key = ?", (CREDENZA_ALPHA_LEASE_KEY,))
                conn.commit()
        finally:
            conn.close()
    except Exception:
        logger.debug("Failed to release Credenza Alpha scheduler lease", exc_info=True)


def get_active_credenza_alpha_lease(
    *,
    exclude_self_pid: bool = True,
    now_utc: Optional[datetime] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Return active Credenza scheduler lease dict if unexpired (and not owned by self PID)."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        conn = get_alpha_connection(db_path)
        try:
            row = conn.execute(
                "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
                (CREDENZA_ALPHA_LEASE_KEY,),
            ).fetchone()
        finally:
            conn.close()
        if not row or not row["payload_json"]:
            return None
        data = json.loads(row["payload_json"])
        if not isinstance(data, dict) or data.get("owner") != "credenza":
            return None
        expires = _parse_iso_utc(data.get("expires_at"))
        if expires is None or expires <= now:
            return None
        lease_pid = int(data.get("pid") or -1)
        if exclude_self_pid and lease_pid == os.getpid():
            return None
        return data
    except Exception:
        return None
