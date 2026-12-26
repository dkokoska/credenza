from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys

import pytest

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core import backup_vault, clips, database as core_db, metis_db, metis_telegram, omnisearch
from credenza_mcp import CredenzaMcpServer


def _make_isolated_core_db(tmp_path: Path, monkeypatch) -> Path:
    db_file = tmp_path / "stockpicker.db"
    monkeypatch.setattr(core_db, "DB_PATH", db_file)
    core_db.init_db(db_file)
    return db_file


def test_clip_detection_crud_routing_and_telegram(tmp_path, monkeypatch):
    db_file = _make_isolated_core_db(tmp_path, monkeypatch)
    conn = core_db.get_connection(db_file)
    try:
        # Detection rules
        assert clips.detect_clip_destination(url="https://www.seriouseats.com/chicken-piccata")[1] == "chef"
        assert clips.detect_clip_destination(url="https://example.com/p", html_text='{"@type":"Recipe"}')[1] == "chef"
        assert clips.detect_clip_destination(url="https://www.youtube.com/watch?v=abc", title="NVDA earnings breakdown")[1] == "stocks"
        assert clips.detect_clip_destination(url="https://www.imdb.com/title/tt12345/")[1] == "watchroom"
        assert clips.detect_clip_destination(url="https://www.reuters.com/world/hormuz-update")[1] == "sitroom"
        assert clips.detect_clip_destination(note="plain quick note")[1] == "metis"

        # CRUD
        c1 = clips.create_clip(
            conn,
            url="https://www.seriouseats.com/crispy-chicken",
            title="Crispy Chicken",
            note="Weekend dinner",
            skip_fetch=True,
        )
        assert c1["suggested_app"] == "chef"
        listed = clips.list_clips(conn, app="chef")
        assert len(listed) == 1 and listed[0]["id"] == c1["id"]

        updated = clips.update_clip(conn, c1["id"], note="Friday night", tags=["favorite"])
        assert updated["note"] == "Friday night"
        assert "favorite" in updated["tags"]

        # Route to Metis memory
        r_metis = clips.route_clip_to_app(conn, c1["id"], "metis")
        assert r_metis["clip"]["routed_to"] == "metis"
        assert r_metis["clip"]["routed_ref"].startswith("memory:")

        # Route to Briefcase dossier
        c2 = clips.create_clip(
            conn,
            url="https://www.reuters.com/world/red-sea-watch",
            title="Red Sea Update",
            skip_fetch=True,
        )
        r_sit = clips.route_clip_to_app(conn, c2["id"], "sitroom")
        assert r_sit["clip"]["routed_to"] == "sitroom"
        assert r_sit["clip"]["routed_ref"].startswith("case:")

        # Telegram /clip shortcut
        sent = []
        monkeypatch.setattr(metis_telegram, "send_telegram_push", lambda c, text, **kw: sent.append(text))
        monkeypatch.setattr(metis_telegram, "get_metis_config", lambda c: {"telegram_allowed_chat_id": "42", "telegram_bot_token": "tok"})
        monkeypatch.setattr(clips, "fetch_url_metadata", lambda url: {"domain": "imdb.com", "title": "Severance", "excerpt": "", "image_url": "", "html_snippet": ""})

        res = metis_telegram.process_telegram_update(
            conn,
            {"update_id": 100, "message": {"chat": {"id": 42}, "text": "/clip https://www.imdb.com/title/tt11280740/ watch next"}},
        )
        assert res["status"] == "clipped"
        assert any("Severance" in s and "watchroom" in s for s in sent)

        assert clips.delete_clip(conn, c1["id"]) is True
    finally:
        conn.close()


def test_omnisearch_respects_alpha_lock_and_quick_actions(tmp_path, monkeypatch):
    db_file = _make_isolated_core_db(tmp_path, monkeypatch)
    alpha_file = tmp_path / "alpha.db"
    from app.apps.stocks import db as stocks_db

    stocks_db.init_alpha_db(alpha_file)
    monkeypatch.setattr(stocks_db, "get_alpha_connection", lambda db_path=None: core_db.get_connection(alpha_file))

    sconn = core_db.get_connection(alpha_file)
    sconn.execute(
        "INSERT OR REPLACE INTO stocks (symbol, name, sector, signal_tier, composite_score) VALUES (?, ?, ?, ?, ?)",
        ("TESTX", "Test Holding Corp", "Technology", "Buy", 85.0),
    )
    sconn.execute(
        "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("TESTX", 10.0, 100.0, "", "2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
    )
    sconn.commit()
    sconn.close()

    conn = core_db.get_connection(db_file)
    try:
        # When Alpha unlocked -> shows "Held"
        unlocked = omnisearch.search_suite(conn, "TESTX", alpha_unlocked=True)
        hit = next(r for r in unlocked["results"] if r["id"] == "stock:TESTX")
        assert hit["badge"] == "Held"
        assert hit["meta"].get("held") is True

        # When Alpha locked -> still allows public ticker jump, NEVER reveals "Held"
        locked = omnisearch.search_suite(conn, "TESTX", alpha_unlocked=False)
        hit_locked = next(r for r in locked["results"] if r["id"] == "stock:TESTX")
        assert hit_locked["badge"] != "Held"
        assert "held" not in hit_locked["meta"]

        # Quick actions
        rem = omnisearch.execute_quick_action(conn, "add_reminder", {"title": "Call vet"})
        assert rem["ok"] is True
        assert any(t["title"] == "Call vet" for t in metis_db.list_tasks(conn, status="open"))

        tmr = omnisearch.execute_quick_action(conn, "start_timer", {"minutes": 10, "label": "Tea"})
        assert tmr["ok"] is True and tmr["timer"]["status"] == "running"

        with pytest.raises(PermissionError):
            omnisearch.execute_quick_action(conn, "quick_prices", {}, alpha_unlocked=False)
    finally:
        conn.close()


def test_backup_vault_discovery_online_snapshot_verify_and_prune(tmp_path, monkeypatch):
    db_file = _make_isolated_core_db(tmp_path, monkeypatch)
    # Create a fake active DB and a fake *_catalog.db
    notes_db = tmp_path / "notes.db"
    c1 = sqlite3.connect(str(notes_db))
    c1.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
    c1.execute("INSERT INTO t (val) VALUES ('hello')")
    c1.commit()
    c1.close()

    cat_db = tmp_path / "sample_catalog.db"
    c2 = sqlite3.connect(str(cat_db))
    c2.execute("CREATE TABLE cat (id INTEGER PRIMARY KEY)")
    c2.commit()
    c2.close()

    monkeypatch.setattr(backup_vault, "discover_app_plugins", lambda refresh=False: [])
    # Ensure photos lookup doesn't pull live user DB during test
    from app.apps.photos import db as photos_db
    monkeypatch.setattr(photos_db, "resolve_photos_root", lambda core_conn=None: (tmp_path / "empty_photos", False))

    discovered = backup_vault.discover_backup_databases()
    tiers = {d["name"]: d["tier"] for d in discovered}
    assert tiers["stockpicker.db"] == "active"
    assert tiers["notes.db"] == "active"
    assert tiers["sample_catalog.db"] == "catalog"

    bdir = tmp_path / "backups"
    conn = core_db.get_connection(db_file)
    try:
        backup_vault.save_backup_config(conn, {"backup_dir": str(bdir), "daily_keep": 2, "weekly_keep": 1})

        # Default snapshot skips *_catalog.db
        snap = backup_vault.run_backup_snapshot(conn, include_catalogs=False, run_rsync=False)
        file_names = {f["name"] for f in snap["files"]}
        assert "stockpicker.db" in file_names
        assert "notes.db" in file_names
        assert "sample_catalog.db" not in file_names
        assert snap["integrity_ok"] is True

        # Verify integrity + sha256
        v = backup_vault.verify_backup_snapshot(bdir, snap["snapshot_id"])
        assert v["ok"] is True

        # Path traversal rejected
        with pytest.raises(ValueError):
            backup_vault.verify_backup_snapshot(bdir, "../etc")

        # Full snapshot includes catalog DB
        snap_full = backup_vault.run_backup_snapshot(conn, include_catalogs=True, run_rsync=False)
        assert "sample_catalog.db" in {f["name"] for f in snap_full["files"]}

        # Pruning keeps daily_keep=2 plus up to weekly_keep=1
        old_dir = bdir / "snap-20260101-010000"
        old_dir.mkdir(parents=True, exist_ok=True)
        (old_dir / "manifest.json").write_text(
            json.dumps({"snapshot_id": "snap-20260101-010000", "created_at": "2026-01-01T01:00:00+00:00", "files": []}),
            encoding="utf-8",
        )
        old_dir2 = bdir / "snap-20260115-010000"
        old_dir2.mkdir(parents=True, exist_ok=True)
        (old_dir2 / "manifest.json").write_text(
            json.dumps({"snapshot_id": "snap-20260115-010000", "created_at": "2026-01-15T01:00:00+00:00", "files": []}),
            encoding="utf-8",
        )
        removed = backup_vault._prune_old_snapshots(bdir, daily_keep=2, weekly_keep=1)
        assert len(removed) == 1
        assert removed[0] == "snap-20260101-010000"
    finally:
        conn.close()


def test_mcp_server_permissions_and_protocol(tmp_path, monkeypatch):
    _make_isolated_core_db(tmp_path, monkeypatch)

    ro = CredenzaMcpServer(allow_writes=False)
    init = ro.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "credenza-mcp"

    # Notification returns None
    assert ro.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    ro_tools = ro.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    ro_names = {t["name"] for t in ro_tools}
    assert "credenza_search" in ro_names
    assert "metis_add_reminder" not in ro_names

    # Write rejected in read-only mode
    blocked = ro.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "metis_add_reminder", "arguments": {"title": "Blocked"}},
        }
    )
    assert blocked["result"]["isError"] is True

    # Write allowed with --allow-writes
    rw = CredenzaMcpServer(allow_writes=True)
    rw_tools = rw.handle_message({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})["result"]["tools"]
    assert "metis_add_reminder" in {t["name"] for t in rw_tools}

    ok_write = rw.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "metis_add_reminder", "arguments": {"title": "Allowed via MCP"}},
        }
    )
    assert ok_write["result"]["isError"] is False
    parsed = json.loads(ok_write["result"]["content"][0]["text"])
    assert parsed["task"]["title"] == "Allowed via MCP"

    # Read resource
    res = ro.handle_message(
        {"jsonrpc": "2.0", "id": 6, "method": "resources/read", "params": {"uri": "credenza://backups/status"}}
    )
    assert "contents" in res["result"]
    assert res["result"]["contents"][0]["mimeType"] == "application/json"
