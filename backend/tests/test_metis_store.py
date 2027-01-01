"""Unit tests for dedicated metis.db extraction, lossless migration & ATTACH routing."""

from __future__ import annotations

import sqlite3

from app.core import database, metis_store
from app.core.metis_db import create_memory, create_task, init_metis_schema, list_memories, list_tasks
from app.core.metis_desk_pad_notes import init_desk_pad_notes_schema, list_desk_pad_notes, save_desk_pad_note
from app.core.metis_sleep_v2 import ensure_default_playbooks, list_playbooks


def test_metis_db_migration_and_transparent_attach(tmp_path, monkeypatch):
    core_db = tmp_path / "core_legacy.db"
    metis_db = tmp_path / "metis.db"

    # 1. Build a legacy single-file core DB containing Metis tables + data
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(metis_store, "METIS_DB_PATH", None)
    metis_store.reset_metis_db_state()

    database.init_db(core_db)
    lconn = database.get_connection(core_db)
    try:
        init_metis_schema(lconn)
        init_desk_pad_notes_schema(lconn)
        m = create_memory(
            lconn,
            category="investing_rule",
            title="Nuclear Baseload",
            content="24/7 carbon-free power backs AI data centers.",
        )
        t = create_task(lconn, title="Review AVGO guidance", priority=1)
        ensure_default_playbooks(lconn)
        save_desk_pad_note(lconn, content="Remember to check 10Y yield", title="Macro Note")
        lconn.execute(
            "INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at) VALUES (?, ?, 0.85, 'supports', 'Grid link', '2027-01-01T00:00:00Z')",
            (m["id"], m["id"] + 1),
        )
        lconn.execute(
            "INSERT INTO metis_zettel_interviews (deck, topic, status, created_at, updated_at) VALUES ('holdings', 'AVGO', 'completed', '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')"
        )
        lconn.commit()
        legacy_mem_cnt = len(list_memories(lconn, status="all", limit=100))
        legacy_pb_cnt = len(list_playbooks(lconn))
        legacy_task_id = t["id"]
    finally:
        lconn.close()

    # 2. Switch on dedicated metis.db & run init_db -> lossless migration + legacy drop
    monkeypatch.setattr(metis_store, "METIS_DB_PATH", metis_db)
    metis_store.reset_metis_db_state()
    database.init_db(core_db)

    assert metis_db.is_file()

    # Legacy core DB should no longer have metis_* tables
    raw_core = sqlite3.connect(str(core_db))
    try:
        assert raw_core.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert raw_core.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        leftover = [
            r[0]
            for r in raw_core.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'metis_%'"
            ).fetchall()
            if not r[0].startswith("metis_portfolio_") and r[0] != "metis_meta"
        ]
        assert leftover == []
    finally:
        raw_core.close()

    # Dedicated metis.db should pass quick_check, be WAL, and hold all migrated rows
    raw_metis = sqlite3.connect(str(metis_db))
    try:
        assert raw_metis.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert raw_metis.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert int(raw_metis.execute("SELECT COUNT(*) FROM metis_memories").fetchone()[0]) == legacy_mem_cnt
        assert int(raw_metis.execute("SELECT COUNT(*) FROM metis_playbooks").fetchone()[0]) == legacy_pb_cnt
        assert int(raw_metis.execute("SELECT COUNT(*) FROM metis_memory_links").fetchone()[0]) == 1
        assert int(raw_metis.execute("SELECT COUNT(*) FROM metis_zettel_interviews").fetchone()[0]) == 1
        assert int(raw_metis.execute("SELECT COUNT(*) FROM metis_desk_pad_notes").fetchone()[0]) == 1
    finally:
        raw_metis.close()

    # 3. Transparent reads, FTS5 MATCH, table_exists & writes via database.get_connection(core_db)
    conn = database.get_connection(core_db)
    try:
        assert database.table_exists(conn, "metis_memories") is True
        assert database.table_exists(conn, "metis_memory_links") is True
        assert database.table_exists(conn, "core_settings") is True
        fts_hits = conn.execute(
            "SELECT rowid FROM metis_memories_fts WHERE metis_memories_fts MATCH ?",
            ("nuclear",),
        ).fetchall()
        assert len(fts_hits) == 1
        assert any(tk["id"] == legacy_task_id for tk in list_tasks(conn, status="open"))
        assert len(list_desk_pad_notes(conn)) == 1

        # Write through core conn -> must persist into metis.db, NOT create shadow table in core_db
        new_mem = create_memory(conn, category="note", title="Post-Split Note", content="Written via attach.")
        assert new_mem["id"] > 0
    finally:
        conn.close()

    raw_metis2 = sqlite3.connect(str(metis_db))
    try:
        assert raw_metis2.execute(
            "SELECT title FROM metis_memories WHERE title = 'Post-Split Note'"
        ).fetchone() is not None
    finally:
        raw_metis2.close()
