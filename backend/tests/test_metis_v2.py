from datetime import datetime, timezone
import json
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.sidequest import db as sidequest_db
from app.core import database, metis_agent, metis_db


@pytest.fixture
def v2_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_metis_v2_core.db"
    sq_db = tmp_path / "test_metis_v2_sq.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sidequest_db, "SIDEQUEST_DB_PATH", sq_db)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    metis_db.reset_ui_commands()
    database.init_db(core_db)
    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": ""})
    conn.close()
    return core_db, TestClient(main.app)


def test_schema_migration_and_idempotent_phrase_seeding(v2_client):
    core_db, client = v2_client
    conn = database.get_connection(core_db)
    try:
        t_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_tasks)").fetchall()}
        assert {"priority", "app_tag", "recurrence", "pinned_today"}.issubset(t_cols)

        m_cols = {r["name"] for r in conn.execute("PRAGMA table_info(core_agent_messages)").fetchall()}
        assert "quick_replies_json" in m_cols

        phrases = metis_db.list_phrases(conn)
        assert len(phrases) >= 5
        # Ensure zero optional-plugin strings in starter phrases
        from app.core.plugins import discover_app_plugins

        optional_ids = {plug.id.lower() for plug in discover_app_plugins() if getattr(plug, "id", "")}
        assert all(
            opt_id not in (p["label"] + p["prompt"] + p["app_scope"]).lower()
            for opt_id in optional_ids
            for p in phrases
        )

        # Delete all phrases and re-run init_metis_schema -> must NOT re-seed
        for p in phrases:
            assert metis_db.delete_phrase(conn, p["id"]) is True
        assert metis_db.list_phrases(conn) == []
        metis_db.init_metis_schema(conn)
        assert metis_db.list_phrases(conn) == []
    finally:
        conn.close()

    # Verify REST CRUD for phrases
    cr = client.post(
        "/api/metis/phrases",
        json={"label": "Check Cash", "prompt": "What is my barbell cash?", "app_scope": "alpha"},
    )
    assert cr.status_code == 200
    pid = cr.json()["phrase"]["id"]
    up = client.put(f"/api/metis/phrases/{pid}", json={"label": "Cash Buffer"})
    assert up.status_code == 200
    assert up.json()["phrase"]["label"] == "Cash Buffer"
    lst = client.get("/api/metis/phrases?app_scope=alpha").json()["phrases"]
    assert any(p["id"] == pid for p in lst)
    assert client.delete(f"/api/metis/phrases/{pid}").status_code == 200


def test_tasks_v2_top3_pin_limit_and_recurrence_spawn(v2_client):
    core_db, client = v2_client
    et = ZoneInfo("America/New_York")
    # Friday 2026-12-18 09:00 ET
    ref_utc = datetime(2026, 12, 18, 9, 0, tzinfo=et).astimezone(timezone.utc)

    conn = database.get_connection(core_db)
    try:
        # Weekend parsing
        wknd_iso = metis_db.parse_natural_due_at("weekend", now_utc=ref_utc)
        assert wknd_iso is not None
        wknd_et = datetime.fromisoformat(wknd_iso).astimezone(et)
        assert wknd_et.weekday() == 5  # Saturday

        # Pin 4 tasks -> max 3 stay pinned_today
        ids = []
        for idx in range(1, 5):
            t = metis_db.create_task(
                conn,
                title=f"Focus {idx}",
                priority=1 if idx == 4 else 2,
                app_tag="alpha",
                pinned_today=True,
                now_utc=ref_utc,
            )
            ids.append(t["id"])
        summary = metis_db.get_task_rollup_summary(conn, now_utc=ref_utc)
        assert summary["pinned_today_count"] == 3
        assert len(summary["top_three_items"]) == 3
        assert any(it["id"] == ids[-1] for it in summary["pinned_today_items"])

        # Recurring weekdays task completed on Friday -> next due Monday!
        rec_t = metis_db.create_task(
            conn,
            title="Check Pre-Market",
            due_at=metis_db.parse_natural_due_at("today 8:30am", now_utc=ref_utc),
            priority=1,
            app_tag="alpha",
            recurrence="weekdays",
            pinned_today=True,
            now_utc=ref_utc,
        )
        done_res = metis_db.update_task(conn, rec_t["id"], status="done", now_utc=ref_utc)
        assert done_res["status"] == "done"
        assert done_res["pinned_today"] is False
        nxt = done_res.get("next_task")
        assert nxt is not None
        assert nxt["status"] == "open"
        assert nxt["recurrence"] == "weekdays"
        assert nxt["priority"] == 1
        assert nxt["app_tag"] == "alpha"
        nxt_et = datetime.fromisoformat(nxt["due_at"]).astimezone(et)
        assert nxt_et.weekday() == 0  # Monday
        assert (nxt_et.hour, nxt_et.minute) == (8, 30)
    finally:
        conn.close()


def test_parse_quick_replies_and_stream_filter():
    raw = "NVDA trades near 24x fwd FCF.\n- Wait for pullback\n\n[[REPLIES: Stage 1/3 buy | Compare vs MSFT | Remind me tomorrow 9am]]"
    clean, chips = metis_agent.parse_quick_replies(raw)
    assert "[[REPLIES:" not in clean
    assert "NVDA trades near 24x fwd FCF." in clean
    assert chips == ["Stage 1/3 buy", "Compare vs MSFT", "Remind me tomorrow 9am"]

    # Chunked streaming filter never leaks [[REPLIES: trailer
    filt = metis_agent._RepliesStreamFilter()
    chunks = ["Tight summary.", "\n\n[[", "REPLIES: Yes", " | No | Snooze 1h]]"]
    emitted = "".join(filt.feed(c) for c in chunks) + filt.flush()
    assert emitted.strip() == "Tight summary."
    assert "[[" not in emitted
    assert "REPLIES" not in emitted


def test_zero_llm_slash_commands_sync_and_stream(v2_client):
    core_db, client = v2_client

    # /todo with !p1, #alpha, *, every weekdays, @ tomorrow 9am
    r1 = client.post(
        "/api/metis/chat",
        json={"message": "/todo Audit MSFT margin guidance !p1 #alpha * every weekdays @ tomorrow 9am"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["timings"]["llm_calls"] == 0
    assert d1["timings"]["fast_path"] is True
    assert d1["quick_replies"]
    assert len(d1["cards"]) == 1
    card = d1["cards"][0]
    assert card["kind"] == "task"
    assert card["task"]["priority"] == 1
    assert card["task"]["app_tag"] == "alpha"
    assert card["task"]["recurrence"] == "weekdays"
    assert card["task"]["pinned_today"] is True

    # /tasks returns interactive checklist cards with zero LLM calls
    r2 = client.post("/api/metis/chat", json={"message": "/tasks"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["timings"]["llm_calls"] == 0
    assert any(c.get("kind") == "task" for c in d2["cards"])

    # /timer and /pad and /go via SSE stream (zero LLM key configured!)
    with client.stream("POST", "/api/metis/chat/stream", json={"message": "/timer 15m Sprint"}) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
        assert "event: done" in body
        assert '"fast_path": true' in body

    r_pad = client.post("/api/metis/chat", json={"message": "/pad Watch COST at 905"})
    assert r_pad.status_code == 200
    assert r_pad.json()["timings"]["llm_calls"] == 0
    assert "COST" in client.get("/api/metis/desk-pad").json()["content"]

    r_go = client.post("/api/metis/chat", json={"message": "/go target lock"})
    assert r_go.status_code == 200
    d_go = r_go.json()
    assert d_go["timings"]["llm_calls"] == 0
    assert any(cmd.get("hash") == "#/pt-builder" for cmd in d_go["ui_commands"])


def test_nudge_snooze_converts_nudge_to_reminder(v2_client):
    core_db, client = v2_client
    conn = database.get_connection(core_db)
    try:
        nudge = metis_db.add_nudge_if_new(
            conn,
            dedup_key="test:v2:snooze",
            category="prebuy",
            severity="info",
            title="MSFT near Antechamber strike",
            body="Price sits 1.1% above staged zone.",
            action_hash="#/prebuy",
        )
        assert nudge is not None
        nid = nudge["id"]
    finally:
        conn.close()

    res = client.post(f"/api/metis/nudges/{nid}/snooze", json={"preset_or_due": "1h"})
    assert res.status_code == 200
    payload = res.json()
    assert payload["ok"] is True
    assert payload["task"]["title"] == "MSFT near Antechamber strike"
    assert payload["task"]["app_tag"] == "alpha"
    assert payload["task"]["due_at"] is not None

    state = client.get("/api/metis/state").json()
    assert all(n["id"] != nid for n in state["nudges"])
    assert len(state["phrases"]) >= 5
