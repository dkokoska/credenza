from datetime import datetime, timedelta, timezone
import json
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.sidequest import db as sidequest_db
from app.core import daily_briefing, database, metis_agent, metis_db, metis_telegram


@pytest.fixture
def tasks_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_metis_tasks_core.db"
    sq_db = tmp_path / "test_metis_tasks_sq.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sidequest_db, "SIDEQUEST_DB_PATH", sq_db)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    metis_db.reset_ui_commands()
    database.init_db(core_db)
    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": ""})
    conn.close()
    return core_db, TestClient(main.app)


def test_task_quick_parser_and_natural_due_dates():
    et = ZoneInfo("America/New_York")
    # Tuesday 2026-12-15 10:00 ET -> 15:00 UTC
    ref_utc = datetime(2026, 12, 15, 10, 0, tzinfo=et).astimezone(timezone.utc)

    p1 = metis_db.parse_quick_task_command('new reminder - "add reminders to metis"', now_utc=ref_utc)
    assert p1 is not None
    assert p1["title"] == "add reminders to metis"
    assert p1["due_at"] is None
    assert p1["kind"] == "todo"

    p2 = metis_db.parse_quick_task_command('new reminder - "check NVDA" tomorrow 9am', now_utc=ref_utc)
    assert p2 is not None
    assert p2["title"] == "check NVDA"
    assert p2["kind"] == "reminder"
    dt2_et = datetime.fromisoformat(p2["due_at"]).astimezone(et)
    assert (dt2_et.year, dt2_et.month, dt2_et.day, dt2_et.hour, dt2_et.minute) == (2026, 12, 16, 9, 0)

    p3 = metis_db.parse_quick_task_command("todo: review cash buffer", now_utc=ref_utc)
    assert p3 is not None
    assert p3["title"] == "review cash buffer"
    assert p3["due_at"] is None

    p4 = metis_db.parse_quick_task_command("remind me to check SNDK in 2 hours", now_utc=ref_utc)
    assert p4 is not None
    assert p4["title"] == "check SNDK"
    dt4 = datetime.fromisoformat(p4["due_at"])
    assert dt4 == ref_utc + timedelta(hours=2)

    # Natural weekday & clock time
    fri_iso = metis_db.parse_natural_due_at("Fri 3pm", now_utc=ref_utc)
    fri_et = datetime.fromisoformat(fri_iso).astimezone(et)
    assert fri_et.weekday() == 4
    assert (fri_et.hour, fri_et.minute) == (15, 0)

    five_iso = metis_db.parse_natural_due_at("at 5pm", now_utc=ref_utc)
    five_et = datetime.fromisoformat(five_iso).astimezone(et)
    assert (five_et.day, five_et.hour, five_et.minute) == (15, 17, 0)


def test_zero_llm_fast_path_in_chat_and_stream_without_gemini_key(tasks_client):
    core_db, client = tasks_client

    # Non-streaming /chat without Gemini key succeeds via zero-LLM fast path
    res = client.post(
        "/api/metis/chat",
        json={"message": 'new reminder - "add reminders to metis"', "channel": "web"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["model"] == "fast-path"
    assert body["timings"]["llm_calls"] == 0
    assert body["timings"]["fast_path"] is True
    assert "add reminders to metis" in body["reply"]
    assert any(c.get("type") == "tasks_changed" for c in body["ui_commands"])

    # Verify persisted in SQLite & visible in /state
    st = client.get("/api/metis/state").json()
    assert st["open_task_count"] == 1
    assert st["tasks"][0]["title"] == "add reminders to metis"
    assert st["tasks"][0]["status"] == "open"

    # Streaming /chat/stream without Gemini key succeeds via zero-LLM fast path
    tid = body["thread_id"]
    with client.stream(
        "POST",
        "/api/metis/chat/stream",
        json={"message": "remind me to verify Stop targets tomorrow 9am", "thread_id": tid, "channel": "web"},
    ) as stream_resp:
        assert stream_resp.status_code == 200
        raw_text = "".join(stream_resp.iter_text())
    assert "event: delta" in raw_text
    assert "event: done" in raw_text
    done_lines = [ln for ln in raw_text.splitlines() if ln.startswith("data: ")]
    done_payload = json.loads(done_lines[-1][6:])
    assert done_payload["model"] == "fast-path"
    assert done_payload["thread_id"] == tid
    assert "verify Stop targets" in done_payload["reply"]

    # Both messages stored in thread history
    th = client.get(f"/api/metis/threads/{tid}").json()
    assert len(th["messages"]) == 4


def test_tasks_rest_crud_and_snooze(tasks_client):
    _, client = tasks_client

    c1 = client.post(
        "/api/metis/tasks",
        json={"title": "Check AAPL ex-dividend", "notes": "Before open", "due_at": "in 2 hours"},
    )
    assert c1.status_code == 200
    t = c1.json()["task"]
    tid = t["id"]
    assert t["kind"] == "reminder"
    assert t["due_at"] is not None

    lst = client.get("/api/metis/tasks?status=open").json()
    assert len(lst["tasks"]) == 1
    assert lst["summary"]["open_count"] == 1

    # Complete -> reopen
    p1 = client.patch(f"/api/metis/tasks/{tid}", json={"status": "done"})
    assert p1.status_code == 200
    assert p1.json()["task"]["status"] == "done"
    assert p1.json()["task"]["completed_at"] is not None

    # Snooze reopens + clears notified_at + moves due_at forward
    snz = client.post(f"/api/metis/tasks/{tid}/snooze", json={"preset_or_due": "1h"})
    assert snz.status_code == 200
    snz_task = snz.json()["task"]
    assert snz_task["status"] == "open"
    assert snz_task["notified_at"] is None
    assert snz_task["is_overdue"] is False

    # Clear due_at converts reminder to to-do
    clr = client.patch(f"/api/metis/tasks/{tid}", json={"clear_due_at": True})
    assert clr.status_code == 200
    assert clr.json()["task"]["due_at"] is None
    assert clr.json()["task"]["kind"] == "todo"

    dl = client.delete(f"/api/metis/tasks/{tid}")
    assert dl.status_code == 200
    assert client.get("/api/metis/tasks").json()["tasks"] == []


def test_manage_tasks_tool_and_selection(tasks_client):
    core_db, _ = tasks_client
    assert "manage_tasks" not in {
        t["name"] for t in metis_agent.select_metis_tools("How are you?", speed_mode="fast")
    }
    assert "manage_tasks" in {
        t["name"]
        for t in metis_agent.select_metis_tools("Remind me to call my broker tomorrow", speed_mode="fast")
    }

    conn = database.get_connection(core_db)
    try:
        cards = {}
        ui_cmds = []
        res, summary = metis_agent.execute_metis_tool(
            conn,
            "manage_tasks",
            {"action": "create", "title": "Review SNDK thesis", "due_at": "tomorrow 9am"},
            cards,
            ui_cmds_out=ui_cmds,
        )
        assert res["ok"] is True
        assert res["status"] == "created"
        assert "Review SNDK thesis" in summary
        assert any(c.get("type") == "tasks_changed" for c in ui_cmds)
        tid = res["task"]["id"]

        done_res, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_tasks",
            {"action": "complete", "match_query": "SNDK"},
            cards,
            ui_cmds_out=ui_cmds,
        )
        assert done_res["task"]["id"] == tid
        assert done_res["task"]["status"] == "done"
    finally:
        conn.close()


def test_due_reminder_fires_nudge_ui_and_telegram_once_and_rearms_on_snooze(tasks_client, monkeypatch):
    core_db, _ = tasks_client
    tg_calls = []

    def fake_tg_call(token, method, *, http_method="GET", params=None, json_body=None, timeout=12):
        tg_calls.append({"method": method, "body": json_body})
        return {"ok": True, "result": {"message_id": 99}}

    monkeypatch.setattr(metis_telegram, "_tg_call", fake_tg_call)

    conn = database.get_connection(core_db)
    try:
        metis_db.save_metis_config(
            conn,
            {
                "quiet_hours_enabled": False,
                "chime_enabled": True,
                "telegram_enabled": True,
                "telegram_bot_token": "bot-tok",
                "telegram_allowed_chat_id": "12345",
            },
        )
        past_dt = datetime.now(timezone.utc) - timedelta(minutes=10)
        task = metis_db.create_task(
            conn,
            title="Take afternoon walk",
            due_at=past_dt.isoformat(),
            now_utc=datetime.now(timezone.utc),
        )
        metis_db.reset_ui_commands()

        fired1 = metis_agent.check_and_notify_due_tasks(conn)
        assert len(fired1) == 1
        assert fired1[0]["id"] == task["id"]

        # Nudge created with reminder category + task:<id> hash
        nudges = metis_db.list_nudges(conn, limit=10)
        rem_nudges = [n for n in nudges if n["category"] == "reminder"]
        assert len(rem_nudges) == 1
        assert rem_nudges[0]["action_hash"] == f"task:{task['id']}"

        # UI command with chime=True
        _, cmds = metis_db.get_ui_commands_since(0)
        due_cmds = [c for c in cmds if c.get("type") == "task_due"]
        assert len(due_cmds) == 1
        assert due_cmds[0]["chime"] is True

        # Telegram push included Done / Snooze inline buttons
        assert any(
            c["method"] == "sendMessage" and "reply_markup" in (c["body"] or {})
            for c in tg_calls
        )

        # Second check does NOT duplicate notification
        fired2 = metis_agent.check_and_notify_due_tasks(conn)
        assert fired2 == []

        # Quiet hours suppresses chime + silences Telegram
        metis_db.save_metis_config(
            conn,
            {"quiet_hours_enabled": True, "quiet_hours_start": 0, "quiet_hours_end": 23},
        )
        tg_calls.clear()
        et_noon_utc = datetime(2026, 12, 15, 17, 0, tzinfo=timezone.utc)
        snoozed = metis_db.snooze_task(
            conn,
            task["id"],
            (et_noon_utc - timedelta(minutes=1)).isoformat(),
            now_utc=et_noon_utc,
        )
        assert snoozed["notified_at"] is None
        metis_db.reset_ui_commands()
        fired3 = metis_agent.check_and_notify_due_tasks(conn, now_utc=et_noon_utc)
        assert len(fired3) == 1
        _, cmds3 = metis_db.get_ui_commands_since(0)
        due_cmds3 = [c for c in cmds3 if c.get("type") == "task_due"]
        assert due_cmds3[0]["chime"] is False
        assert tg_calls[-1]["body"]["disable_notification"] is True

        # Telegram inline callback completes the task
        cb_res = metis_telegram.process_telegram_update(
            conn,
            {
                "update_id": 500,
                "callback_query": {
                    "id": "cb-1",
                    "data": f"task_done:{task['id']}",
                    "message": {"chat": {"id": "12345"}},
                },
            },
        )
        assert cb_res["status"] == "callback_resolved"
        assert metis_db.get_task(conn, task["id"])["status"] == "done"
    finally:
        conn.close()


def test_system_prompt_morning_brief_and_daily_briefing_rollups(tasks_client):
    core_db, _ = tasks_client
    conn = database.get_connection(core_db)
    try:
        now = datetime.now(timezone.utc)
        metis_db.create_task(
            conn,
            title="Pay quarterly taxes",
            due_at=(now - timedelta(hours=2)).isoformat(),
            now_utc=now,
        )
        metis_db.create_task(conn, title="Buy coffee beans", due_at=None, now_utc=now)

        sys_inst = metis_agent.build_metis_system_instruction(conn)
        assert "ACTIVE REMINDERS & TO-DOS (2):" in sys_inst
        assert "[OVERDUE] Pay quarterly taxes" in sys_inst
        assert "[TODO] Buy coffee beans" in sys_inst

        mb = metis_agent.compose_executive_briefing(conn, brief_type="morning", now_utc=now)
        assert mb["tasks"]["overdue_count"] == 1
        assert mb["tasks"]["todo_count"] == 1
        assert "**Tasks & Reminders**" in mb["body"]

        db_payload = daily_briefing.build_daily_briefing(
            conn,
            alpha_unlocked=False,
            include_live_sports=False,
        )
        assert db_payload["suite"]["tasks"]["open_count"] == 2
        assert db_payload["suite"]["tasks"]["overdue_count"] == 1

        tg_digest = daily_briefing.format_daily_briefing_telegram(db_payload)
        assert "**Reminders & To-Dos:**" in tg_digest
        assert "Pay quarterly taxes" in tg_digest
    finally:
        conn.close()
