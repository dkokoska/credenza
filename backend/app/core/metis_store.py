"""Dedicated SQLite database management for Metis & The Mnemosyne Engine.

Stores all 27 ``metis_*`` tables (plus ``metis_memories_fts``) in ``backend/metis.db``
by default (or ``METIS_DB_PATH`` when set), keeping ``stockpicker.db`` lean while
preserving zero-latency SQLite access via ``ATTACH DATABASE ... AS metis`` inside
``core.database.get_connection()``.

Backward compatibility: whenever ``database.DB_PATH`` differs from
``database.DEFAULT_DB_PATH`` (legacy temp-DB unit tests) and no explicit
``METIS_DB_PATH`` override is configured, ``resolve_metis_db_path()`` returns
``None`` so single-file test databases continue to work unchanged.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import sqlite3
import threading
from typing import Dict, List, Optional, Tuple

from . import database

logger = logging.getLogger(__name__)

DEFAULT_METIS_DB_PATH = Path(__file__).resolve().parent.parent.parent / "metis.db"
METIS_DB_PATH: Optional[Path] = None

_METIS_MIGRATION_SENTINEL = "__metis_db_migrated_v1"
_METIS_SCHEMA_LOCK = threading.Lock()
_METIS_INITIALIZED_PATHS: set[str] = set()

# All 27 non-FTS tables owned by Metis (excludes metis_portfolio_* in alpha.db)
METIS_TABLES: Tuple[str, ...] = (
    "metis_memories",
    "metis_pending_actions",
    "metis_nudges",
    "metis_nudge_feedback",
    "metis_spark_prefs",
    "metis_game_sessions",
    "metis_tasks",
    "metis_phrases",
    "metis_memory_consolidation_runs",
    "metis_episodes",
    "metis_handoffs",
    "metis_dreams",
    "metis_decisions",
    "metis_activity_events",
    "metis_memory_vectors",
    "metis_memory_links",
    "metis_zettel_interviews",
    "metis_hygiene_proposals",
    "metis_pocket_briefs",
    "metis_nightmares",
    "metis_playbooks",
    "metis_debates",
    "metis_mood_drops",
    "metis_nooner_editions",
    "metis_show_editions",
    "metis_desk_pad_notes",
    "metis_live_transcript_pins",
)

_FTS_TABLES: Tuple[str, ...] = ("metis_memories_fts",)


def reset_metis_db_state() -> None:
    """Clear in-memory initialization cache (used in tests)."""
    with _METIS_SCHEMA_LOCK:
        _METIS_INITIALIZED_PATHS.clear()


def resolve_metis_db_path(core_db_path: Optional[Path] = None) -> Optional[Path]:
    """Resolve the dedicated ``metis.db`` path, or ``None`` for single-file legacy DBs."""
    if METIS_DB_PATH is not None:
        return Path(METIS_DB_PATH)
    env_override = os.environ.get("METIS_DB_PATH", "").strip()
    if env_override:
        return Path(env_override)
    try:
        cur_core = Path(core_db_path or database.DB_PATH).resolve()
        default_core = Path(database.DEFAULT_DB_PATH).resolve()
        if cur_core != default_core:
            return None
    except Exception:
        pass
    return DEFAULT_METIS_DB_PATH


def _open_standalone_metis_conn(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def _table_exists_on(conn: sqlite3.Connection, table_name: str, schema: str = "main") -> bool:
    row = conn.execute(
        f'SELECT 1 FROM "{schema}".sqlite_master WHERE type = \'table\' AND name = ? LIMIT 1',
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str, schema: str = "main") -> List[str]:
    rows = conn.execute(f'PRAGMA "{schema}".table_info("{table_name}")').fetchall()
    return [str(r[1]) for r in rows]


def _ensure_all_metis_schemas(mconn: sqlite3.Connection) -> None:
    mconn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )
    from .metis_db import init_metis_schema
    from .metis_debate import init_metis_debate_schema
    from .metis_desk_pad_notes import init_desk_pad_notes_schema
    from .metis_listen import init_metis_listen_schema
    from .metis_mood import init_metis_mood_schema
    from .metis_nooner import init_metis_nooner_schema
    from .metis_shows import init_metis_shows_schema
    from .metis_sparks import ensure_spark_tables

    init_metis_schema(mconn)
    init_metis_debate_schema(mconn)
    init_desk_pad_notes_schema(mconn)
    init_metis_listen_schema(mconn)
    init_metis_mood_schema(mconn)
    init_metis_nooner_schema(mconn)
    init_metis_shows_schema(mconn)
    ensure_spark_tables(mconn)
    mconn.commit()


def _copy_seed_sentinels_from_legacy(legacy_path: Path, mconn: sqlite3.Connection) -> None:
    if not legacy_path.is_file():
        return
    mconn.execute(
        "CREATE TABLE IF NOT EXISTS metis_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    try:
        lconn = sqlite3.connect(str(legacy_path), timeout=15.0)
        lconn.row_factory = sqlite3.Row
        try:
            if not _table_exists_on(lconn, "core_settings"):
                return
            for key in ("metis_seeded", "metis_phrases_seeded"):
                row = lconn.execute(
                    "SELECT value FROM core_settings WHERE key = ? LIMIT 1", (key,)
                ).fetchone()
                if row is not None:
                    mconn.execute(
                        "INSERT OR IGNORE INTO metis_meta (key, value) VALUES (?, ?)",
                        (key, str(row["value"])),
                    )
            mconn.commit()
        finally:
            lconn.close()
    except Exception:
        pass


def _rebuild_memories_fts(mconn: sqlite3.Connection) -> None:
    if not _table_exists_on(mconn, "metis_memories") or not _table_exists_on(mconn, "metis_memories_fts"):
        return
    try:
        mconn.execute("DELETE FROM metis_memories_fts")
        rows = mconn.execute(
            "SELECT id, title, content, category, entity_tags FROM metis_memories WHERE status = 'active'"
        ).fetchall()
        for r in rows:
            mconn.execute(
                "INSERT INTO metis_memories_fts (rowid, title, content, category, entity_tags) VALUES (?, ?, ?, ?, ?)",
                (int(r["id"]), r["title"], r["content"], r["category"], r["entity_tags"] or ""),
            )
        mconn.commit()
    except Exception as exc:
        logger.warning("Failed rebuilding metis_memories_fts during migration: %s", exc)


def migrate_metis_from_legacy_db(
    legacy_source_db_path: Path,
    target_conn: sqlite3.Connection,
) -> Dict[str, int]:
    """Idempotently migrate all ``metis_*`` tables from legacy core DB into ``metis.db``.

    Strictly verifies ``target_count >= source_count`` for every migrated table
    before writing the sentinel or dropping legacy tables from ``legacy_source_db_path``.
    """
    if not legacy_source_db_path.is_file():
        return {}

    target_conn.execute(
        "CREATE TABLE IF NOT EXISTS metis_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    done_row = target_conn.execute(
        "SELECT value FROM metis_meta WHERE key = ? LIMIT 1", (_METIS_MIGRATION_SENTINEL,)
    ).fetchone()
    if done_row is not None:
        return {}

    # Check if legacy DB actually has any metis_* tables to migrate
    lconn = sqlite3.connect(str(legacy_source_db_path), timeout=15.0)
    lconn.row_factory = sqlite3.Row
    migrated_counts: Dict[str, int] = {}
    tables_present: List[str] = []
    try:
        for tbl in METIS_TABLES:
            if _table_exists_on(lconn, tbl):
                tables_present.append(tbl)
        fts_present = [t for t in _FTS_TABLES if _table_exists_on(lconn, t)]
        if not tables_present and not fts_present:
            target_conn.execute(
                "INSERT OR REPLACE INTO metis_meta (key, value) VALUES (?, ?)",
                (_METIS_MIGRATION_SENTINEL, datetime.now(timezone.utc).isoformat()),
            )
            target_conn.commit()
            return {}
    finally:
        lconn.close()

    # Copy via ATTACH on target_conn so column intersection + verification are atomic
    target_conn.execute("ATTACH DATABASE ? AS legacy_core", (str(legacy_source_db_path),))
    try:
        source_counts: Dict[str, int] = {}
        for tbl in tables_present:
            src_cnt = int(
                target_conn.execute(f'SELECT COUNT(*) FROM legacy_core."{tbl}"').fetchone()[0]
            )
            source_counts[tbl] = src_cnt
            if not _table_exists_on(target_conn, tbl, "main"):
                raise RuntimeError(f"Target metis.db missing schema for table '{tbl}'")
            if src_cnt == 0:
                migrated_counts[tbl] = 0
                continue
            src_cols = _table_columns(target_conn, tbl, "legacy_core")
            dst_cols = set(_table_columns(target_conn, tbl, "main"))
            common = [c for c in src_cols if c in dst_cols]
            if not common:
                raise RuntimeError(f"No common columns when migrating '{tbl}'")
            cols_sql = ", ".join(f'"{c}"' for c in common)
            target_conn.execute(
                f'INSERT OR REPLACE INTO main."{tbl}" ({cols_sql}) '
                f'SELECT {cols_sql} FROM legacy_core."{tbl}"'
            )
            dst_cnt = int(target_conn.execute(f'SELECT COUNT(*) FROM main."{tbl}"').fetchone()[0])
            if dst_cnt < src_cnt:
                raise RuntimeError(
                    f"Migration verification failed for '{tbl}': src={src_cnt}, dst={dst_cnt}"
                )
            migrated_counts[tbl] = dst_cnt

        target_conn.commit()
        _rebuild_memories_fts(target_conn)

        # Record sentinel only after every single table verified cleanly
        target_conn.execute(
            "INSERT OR REPLACE INTO metis_meta (key, value) VALUES (?, ?)",
            (_METIS_MIGRATION_SENTINEL, datetime.now(timezone.utc).isoformat()),
        )
        target_conn.commit()
    finally:
        try:
            target_conn.execute("DETACH DATABASE legacy_core")
        except Exception:
            pass

    # Only AFTER sentinel + verification succeed, drop legacy metis_* tables from core DB
    # so unqualified queries via ATTACH DATABASE 'metis.db' AS metis never shadow metis.db.
    lconn_drop = sqlite3.connect(str(legacy_source_db_path), timeout=15.0)
    try:
        lconn_drop.execute("PRAGMA busy_timeout=15000;")
        for ftbl in _FTS_TABLES:
            if _table_exists_on(lconn_drop, ftbl):
                lconn_drop.execute(f'DROP TABLE IF EXISTS "{ftbl}"')
        for tbl in tables_present:
            lconn_drop.execute(f'DROP TABLE IF EXISTS "{tbl}"')
        lconn_drop.commit()
    finally:
        lconn_drop.close()

    total_rows = sum(migrated_counts.values())
    logger.info(
        "Migrated %d Metis tables (%d total rows) from %s to metis.db",
        len(migrated_counts),
        total_rows,
        legacy_source_db_path.name,
    )
    return migrated_counts


def init_metis_db(
    metis_db_path: Optional[Path] = None,
    *,
    legacy_source_db_path: Optional[Path] = None,
) -> Path:
    """Ensure ``metis.db`` exists, has all schemas initialized, and migrates legacy data once."""
    target = Path(metis_db_path or resolve_metis_db_path() or DEFAULT_METIS_DB_PATH)
    resolved_key = str(target.resolve())
    with _METIS_SCHEMA_LOCK:
        if resolved_key in _METIS_INITIALIZED_PATHS and target.is_file():
            return target
        legacy_path = Path(legacy_source_db_path) if legacy_source_db_path is not None else Path(database.DB_PATH)
        mconn = _open_standalone_metis_conn(target)
        try:
            if legacy_path.resolve() != target.resolve():
                _copy_seed_sentinels_from_legacy(legacy_path, mconn)
            _ensure_all_metis_schemas(mconn)
            if legacy_path.resolve() != target.resolve() and legacy_path.is_file():
                migrate_metis_from_legacy_db(legacy_path, mconn)
            _METIS_INITIALIZED_PATHS.add(resolved_key)
        finally:
            mconn.close()
    return target
