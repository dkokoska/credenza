"""Tests for Desk Pad Saved Notes CRUD and manage_desk_pad tool actions."""

import sqlite3

import pytest

from app.core import metis_db, metis_desk_pad_notes, metis_tools


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    metis_db.init_metis_schema(conn)
    metis_desk_pad_notes.init_desk_pad_notes_schema(conn)
    return conn


def test_save_list_update_delete_desk_pad_notes():
    conn = _make_conn()

    with pytest.raises(ValueError):
        metis_desk_pad_notes.save_desk_pad_note(conn, title="Empty", content="   ")

    # Auto-title strips leading Markdown heading / checklist markers
    n1 = metis_desk_pad_notes.save_desk_pad_note(
        conn,
        content="## NVDA Thesis Notes\n- [ ] Check backlog\n- [x] Verify margins",
    )
    assert n1["title"] == "NVDA Thesis Notes"
    assert n1["line_count"] == 3

    n2 = metis_desk_pad_notes.save_desk_pad_note(
        conn,
        content="- [ ] Buy milk\n- [ ] Pick up ginger",
    )
    assert n2["title"] == "Buy milk"

    # Explicit title overrides derived title
    n3 = metis_desk_pad_notes.save_desk_pad_note(
        conn,
        title="Custom Title",
        content="Raw body line",
    )
    assert n3["title"] == "Custom Title"

    # Update in place preserves ID
    updated = metis_desk_pad_notes.save_desk_pad_note(
        conn,
        note_id=n3["id"],
        title="Renamed Title",
        content="Updated body text",
    )
    assert updated["id"] == n3["id"]
    assert updated["title"] == "Renamed Title"
    assert updated["content"] == "Updated body text"

    # Search filters title and content case-insensitively
    all_notes = metis_desk_pad_notes.list_desk_pad_notes(conn)
    assert len(all_notes) == 3

    hits = metis_desk_pad_notes.list_desk_pad_notes(conn, query="ginger")
    assert [h["id"] for h in hits] == [n2["id"]]

    assert metis_desk_pad_notes.delete_desk_pad_note(conn, n2["id"]) is True
    assert metis_desk_pad_notes.delete_desk_pad_note(conn, n2["id"]) is False
    assert metis_desk_pad_notes.get_desk_pad_note(conn, n2["id"]) is None
    conn.close()


def test_manage_desk_pad_tool_saved_notes_actions():
    conn = _make_conn()
    cards = {}

    # Seed live Desk Pad
    metis_db.manage_desk_pad(
        conn,
        action="replace",
        content="# Market Check\n- Watch **MSFT** entry",
        updated_by="user",
        emit_ui_command=False,
    )

    # save_note defaults to live Desk Pad content
    res_save, summary_save = metis_tools.execute_metis_tool(
        conn,
        "manage_desk_pad",
        {"action": "save_note"},
        cards,
    )
    assert res_save["ok"] is True
    assert res_save["note"]["title"] == "Market Check"
    assert "Saved Desk Pad note" in summary_save
    nid = res_save["note"]["id"]
    assert any(c.get("badge") == "Saved Note" for c in cards.values())

    # list_notes returns the saved note with full content when <= 3 notes
    res_list, _ = metis_tools.execute_metis_tool(
        conn,
        "manage_desk_pad",
        {"action": "list_notes", "query": "MSFT"},
        cards,
    )
    assert res_list["ok"] is True
    assert res_list["count"] == 1
    assert res_list["notes"][0]["id"] == nid
    assert "MSFT" in res_list["notes"][0]["content"]

    # read_note by id and by query
    res_read, _ = metis_tools.execute_metis_tool(
        conn,
        "manage_desk_pad",
        {"action": "read_note", "note_id": nid},
        cards,
    )
    assert res_read["ok"] is True
    assert res_read["note"]["title"] == "Market Check"

    res_miss, _ = metis_tools.execute_metis_tool(
        conn,
        "manage_desk_pad",
        {"action": "read_note", "query": "nonexistent-xyz"},
        cards,
    )
    assert res_miss["ok"] is False
    conn.close()
