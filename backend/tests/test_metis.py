import asyncio
from datetime import datetime, timezone
import json
import smtplib
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.sidequest import db as sidequest_db
from app.apps.stocks import portfolio as stocks_portfolio
from app.core import database, live_router, metis_agent, metis_db, metis_gmail, metis_telegram


@pytest.fixture
def metis_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_metis_core.db"
    sq_db = tmp_path / "test_metis_sidequest.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sidequest_db, "SIDEQUEST_DB_PATH", sq_db)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    metis_db.reset_ui_commands()
    database.init_db(core_db)
    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": "fake-metis-key"})
    conn.close()
    return core_db, sq_db, TestClient(main.app)


def test_metis_schema_seed_once_and_secret_masking(metis_client):
    core_db, _, client = metis_client

    st = client.get("/api/metis/state")
    assert st.status_code == 200
    body = st.json()
    assert len(body["memories"]) == 3
    first_id = body["memories"][0]["id"]

    # Deleting a starter memory and re-running init_metis_schema must NOT re-seed it
    del_res = client.delete(f"/api/metis/memories/{first_id}")
    assert del_res.status_code == 200
    conn = database.get_connection(core_db)
    try:
        metis_db.init_metis_schema(conn)
        remaining = metis_db.list_memories(conn, limit=20)
        assert len(remaining) == 2
    finally:
        conn.close()

    # Secret masking in PUT /api/metis/config and GET /api/metis/config
    cfg_res = client.put(
        "/api/metis/config",
        json={
            "gmail_enabled": True,
            "gmail_address": "investor@example.com",
            "gmail_app_password": "abcd efgh ijkl mnop",
            "gmail_client_id": "client-123.apps.googleusercontent.com",
            "gmail_client_secret": "gsec-super-secret-value",
            "telegram_enabled": True,
            "telegram_bot_token": "987654:XYZ_SECRET_TOKEN_99",
            "telegram_allowed_chat_id": "123456",
        },
    )
    assert cfg_res.status_code == 200
    masked = cfg_res.json()
    assert masked["gmail_app_password_configured"] is True
    assert masked["gmail_client_secret_configured"] is True
    assert masked["telegram_bot_token_configured"] is True
    raw_dump = json.dumps(masked)
    assert "abcd efgh ijkl mnop" not in raw_dump
    assert "gsec-super-secret-value" not in raw_dump
    assert "XYZ_SECRET_TOKEN_99" not in raw_dump


def test_metis_tools_memory_socratic_ui_and_sidequest(metis_client):
    core_db, sq_db, client = metis_client

    # Memory tool create + recall + HTTP CRUD
    conn = database.get_connection(core_db)
    try:
        cards: Dict[str, Dict[str, Any]] = {}
        out_save, _ = metis_agent.execute_metis_tool(
            conn,
            "remember_mentor_fact",
            {
                "category": "investing_rule",
                "title": "RSI Exhaustion Cap",
                "content": "Never chase breakouts when RSI-14 exceeds 68.",
                "importance": 5,
            },
            cards,
        )
        assert out_save["saved"] is True
        assert out_save["memory"]["title"] == "RSI Exhaustion Cap"

        out_recall, _ = metis_agent.execute_metis_tool(
            conn,
            "recall_mentor_memories",
            {"category": "investing_rule", "query": "RSI"},
            cards,
        )
        assert out_recall["count"] >= 1
        assert any("RSI" in m["title"] for m in out_recall["memories"])

        # Seed stock + prebuy row for Socratic stress test
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO stocks (symbol, name, price, composite_score, signal_tier, pe_fwd, peg_fwd, rsi_14)
            VALUES ('NVDA', 'NVIDIA Corp', 140.0, 78.0, 'BUY', 32.0, 2.9, 74.0)
            """
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, notes, added_at, updated_at)
            VALUES ('NVDA', 'ready', 120.0, 'Accumulate on pullback', ?, ?)
            """,
            (now, now),
        )
        conn.commit()

        soc_out, _ = metis_agent.execute_metis_tool(
            conn,
            "socratic_stress_test",
            {"topic_type": "trade", "symbol": "NVDA", "proposed_action": "Buy 50 shares now", "shares_or_amount": 50},
            cards,
        )
        assert len(soc_out["red_flags"]) >= 3
        assert any("RSI-14" in f for f in soc_out["red_flags"])
        assert any("PEG" in f for f in soc_out["red_flags"])
        assert any("Pre-Buy target" in f for f in soc_out["red_flags"])
        assert len(soc_out["devil_advocate_questions"]) >= 1

        # UI navigation command bus
        nav_out, _ = metis_agent.execute_metis_tool(
            conn,
            "navigate_credenza_ui",
            {"target_screen": "endgame", "desk_mode": "video", "video_preset": "bloomberg"},
            cards,
        )
        assert nav_out["ok"] is True
    finally:
        conn.close()

    # Poll UI commands via HTTP state endpoint
    s1 = client.get("/api/metis/state?after_cmd_seq=0").json()
    cmds = s1["commands"]
    assert any(c["type"] == "navigate_main" and c["hash"] == "#/endgame" for c in cmds)
    assert any(c["type"] == "set_desk_mode" and c["mode"] == "video" and c["video_preset"] == "bloomberg" for c in cmds)
    s2 = client.get(f"/api/metis/state?after_cmd_seq={s1['cmd_seq']}").json()
    assert s2["commands"] == []

    # Sidequest Gaming Co-Pilot pin drop + nearest resources
    sconn = sidequest_db.get_sidequest_connection(sq_db)
    sconn.close()
    conn = database.get_connection(core_db)
    try:
        cards2: Dict[str, Dict[str, Any]] = {}
        drop_out, _ = metis_agent.execute_metis_tool(
            conn,
            "sidequest_gaming_copilot",
            {
                "action": "drop_pin",
                "pin_title": "Metis Tin Camp",
                "categories": ["Copper Ore"],
                "x": 420.0,
                "y": 510.0,
                "pan_map": True,
            },
            cards2,
        )
        assert drop_out["pin"]["title"] == "Metis Tin Camp"
        assert any(c["type"] == "sidequest_map" and c["action"] == "focus_pin" for c in drop_out["ui_commands"])

        near_out, _ = metis_agent.execute_metis_tool(
            conn,
            "sidequest_gaming_copilot",
            {"action": "nearest_resources", "categories": ["Copper Ore"], "pan_map": True},
            cards2,
        )
        assert "groups" in near_out
    finally:
        conn.close()


def test_metis_interactive_arcade_modes(metis_client):
    _, _, client = metis_client

    # Trivia Duel
    t_start = client.post("/api/metis/arcade/action", json={"action": "start", "mode": "trivia_duel", "topic": "History"}).json()
    assert t_start["status"] == "started"
    assert t_start["game"]["mode"] == "trivia_duel"
    assert "answer" not in t_start["game"]
    assert "target" not in t_start["game"]

    t_hint = client.post("/api/metis/arcade/action", json={"action": "hint"}).json()
    assert t_hint["status"] == "hint"
    assert t_hint["game"]["hints_used"] == 1

    t_resp = client.post("/api/metis/arcade/action", json={"action": "respond", "user_input": "Metis"}).json()
    assert t_resp["status"] == "scored"
    assert t_resp["correct"] is True
    assert t_resp["game"]["score_user"] == 1

    # 20 Questions
    q_start = client.post("/api/metis/arcade/action", json={"action": "start", "mode": "twenty_questions"}).json()
    assert q_start["status"] == "started"
    assert q_start["game"]["mode"] == "twenty_questions"
    assert "target" not in q_start["game"]
    q_miss = client.post("/api/metis/arcade/action", json={"action": "respond", "user_input": "completely_unrelated_guess_xyz"}).json()
    assert q_miss["status"] == "turn"
    assert q_miss["correct"] is False

    # Tactical Riddle
    r_start = client.post("/api/metis/arcade/action", json={"action": "start", "mode": "tactical_riddle"}).json()
    assert r_start["status"] == "started"
    assert r_start["game"]["mode"] == "tactical_riddle"
    r_end = client.post("/api/metis/arcade/action", json={"action": "end"}).json()
    assert r_end["status"] == "ended"
    assert r_end["game"] is None


def test_metis_guarded_financial_actions(metis_client):
    core_db, _, client = metis_client
    conn = database.get_connection(core_db)
    try:
        initial_cash = stocks_portfolio.get_portfolio_summary(conn)["cash"]
        cards: Dict[str, Dict[str, Any]] = {}
        staged_cash, _ = metis_agent.execute_metis_tool(
            conn,
            "stage_guarded_financial_action",
            {"action_type": "portfolio_cash", "cash_amount": 50000.0, "notes": "Set reserve"},
            cards,
        )
        aid_reject = staged_cash["pending_action"]["id"]
    finally:
        conn.close()

    # Reject first -> cash unchanged
    rej = client.post(f"/api/metis/actions/{aid_reject}/resolve", json={"approve": False})
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    conn = database.get_connection(core_db)
    try:
        assert stocks_portfolio.get_portfolio_summary(conn)["cash"] == initial_cash
        staged_cash2, _ = metis_agent.execute_metis_tool(
            conn,
            "stage_guarded_financial_action",
            {"action_type": "portfolio_cash", "cash_amount": 50000.0, "notes": "Approved cash"},
            {},
        )
        aid_approve_cash = staged_cash2["pending_action"]["id"]
    finally:
        conn.close()

    app_cash = client.post(f"/api/metis/actions/{aid_approve_cash}/resolve", json={"approve": True})
    assert app_cash.status_code == 200
    assert app_cash.json()["status"] == "approved"

    # Now seed MSFT and stage a BUY trade
    conn = database.get_connection(core_db)
    try:
        conn.execute(
            "INSERT INTO stocks (symbol, name, price) VALUES ('MSFT', 'Microsoft', 400.0)"
        )
        conn.commit()
        staged_trade, _ = metis_agent.execute_metis_tool(
            conn,
            "stage_guarded_financial_action",
            {"action_type": "portfolio_trade", "symbol": "MSFT", "trade_side": "buy", "shares": 10, "price": 400.0},
            {},
        )
        aid_trade = staged_trade["pending_action"]["id"]
    finally:
        conn.close()

    app_trade = client.post(f"/api/metis/actions/{aid_trade}/resolve", json={"approve": True})
    assert app_trade.status_code == 200
    assert app_trade.json()["status"] == "approved"

    conn = database.get_connection(core_db)
    try:
        summary = stocks_portfolio.get_portfolio_summary(conn)
        assert summary["cash"] == pytest.approx(46000.0)
        msft = next((h for h in summary["holdings"] if h["symbol"] == "MSFT"), None)
        assert msft is not None
        assert msft["shares"] == pytest.approx(10.0)
    finally:
        conn.close()


def test_metis_gmail_dual_auth_and_external_email_lock(metis_client, monkeypatch):
    core_db, _, client = metis_client
    sent_messages: List[Any] = []

    class _FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def login(self, user, pw):
            self.user = user

        def send_message(self, msg):
            sent_messages.append(msg)

        def quit(self):
            return None

    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP)

    client.put(
        "/api/metis/config",
        json={
            "gmail_enabled": True,
            "gmail_auth_mode": "app_password",
            "gmail_address": "me@example.com",
            "gmail_app_password": "app-pw-value",
            "gmail_client_id": "cid-123.apps.googleusercontent.com",
            "gmail_client_secret": "csec-123",
        },
    )

    conn = database.get_connection(core_db)
    try:
        # 1. Self-email sends immediately
        self_res, _ = metis_agent.execute_metis_tool(
            conn,
            "send_email_via_metis",
            {"to": "me@example.com", "subject": "Daily Note", "body": "Note to self"},
            {},
        )
        assert self_res["status"] == "sent"
        assert len(sent_messages) == 1

        # 2. External email MUST be staged and CANNOT be self-approved by LLM tool or without UI/Telegram flag
        ext_res, _ = metis_agent.execute_metis_tool(
            conn,
            "send_email_via_metis",
            {"to": "friend@external.com", "subject": "Hello", "body": "External text"},
            {},
        )
        assert ext_res["status"] == "pending_approval"
        aid = ext_res["pending_action"]["id"]
        assert len(sent_messages) == 1

        blocked_res, _ = metis_agent.execute_metis_tool(
            conn,
            "confirm_or_reject_pending_action",
            {"action_id": aid, "approve": True},
            {},
        )
        assert blocked_res["status"] == "blocked_needs_button"
        assert len(sent_messages) == 1

        with pytest.raises(PermissionError):
            metis_agent.resolve_metis_pending_action(conn, aid, approve=True, via_ui_or_telegram=False)
        assert len(sent_messages) == 1
    finally:
        conn.close()

    # Explicit UI button approval transmits external email
    ok_res = client.post(f"/api/metis/actions/{aid}/resolve", json={"approve": True})
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "approved"
    assert len(sent_messages) == 2

    # OAuth2 PKCE flow + callback token storage
    auth_res = client.get("/api/metis/gmail/auth-url")
    assert auth_res.status_code == 200
    auth_body = auth_res.json()
    assert "code_challenge_method=S256" in auth_body["auth_url"]
    state = auth_body["state"]

    class _FakeHttpResp:
        def __init__(self, status_code: int, payload: Dict[str, Any]):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    monkeypatch.setattr(
        metis_gmail.requests,
        "post",
        lambda url, data=None, timeout=15, **kw: _FakeHttpResp(
            200,
            {"access_token": "ya29.fake_access", "refresh_token": "1//fake_refresh", "expires_in": 3600},
        ),
    )
    monkeypatch.setattr(
        metis_gmail.requests,
        "get",
        lambda url, headers=None, timeout=10, **kw: _FakeHttpResp(200, {"emailAddress": "oauth_user@gmail.com"}),
    )

    cb_res = client.get(f"/api/metis/gmail/callback?code=authcode123&state={state}")
    assert cb_res.status_code == 200
    assert "oauth_user@gmail.com" in cb_res.text

    cfg_after = client.get("/api/metis/config").json()
    assert cfg_after["gmail_oauth_connected"] is True
    assert cfg_after["gmail_address"] == "oauth_user@gmail.com"


def test_metis_telegram_gating_and_callbacks(metis_client, monkeypatch):
    core_db, _, client = metis_client
    tg_calls: List[Dict[str, Any]] = []

    def fake_tg_call(token, method, *, http_method="GET", params=None, json_body=None, timeout=12):
        tg_calls.append({"method": method, "params": params, "json": json_body})
        if method == "getMe":
            return {"ok": True, "result": {"username": "credenza_metis_bot"}}
        if method == "getUpdates":
            return {
                "ok": True,
                "result": [
                    {
                        "update_id": 501,
                        "message": {"chat": {"id": 999111, "username": "david"}, "text": "hi metis"},
                    }
                ],
            }
        return {"ok": True, "result": {"message_id": 1}}

    monkeypatch.setattr(metis_telegram, "_tg_call", fake_tg_call)

    # Save token + probe + pair
    client.put("/api/metis/config", json={"telegram_bot_token": "111222:fake_tg_token"})
    probe = client.post("/api/metis/telegram/probe", json={})
    assert probe.status_code == 200
    assert probe.json()["username"] == "credenza_metis_bot"

    pair = client.post("/api/metis/telegram/pair")
    assert pair.status_code == 200
    assert pair.json()["chat_id"] == "999111"

    turn_calls: List[str] = []

    def fake_run_metis_turn(conn, message, **kw):
        turn_calls.append(message)
        return {"reply": f"Echo: {message}", "pending_actions": []}

    monkeypatch.setattr(metis_agent, "run_metis_turn", fake_run_metis_turn)

    conn = database.get_connection(core_db)
    try:
        # Unauthorized chat is strictly dropped
        unauth = metis_telegram.process_telegram_update(
            conn,
            {"update_id": 502, "message": {"chat": {"id": 777000}, "text": "steal portfolio"}},
        )
        assert unauth["status"] == "ignored"
        assert turn_calls == []

        # Authorized chat routes to run_metis_turn and replies
        auth = metis_telegram.process_telegram_update(
            conn,
            {"update_id": 503, "message": {"chat": {"id": 999111}, "text": "Market check?"}},
        )
        assert auth["status"] == "replied"
        assert turn_calls == ["Market check?"]

        # Stage cash update & resolve via Telegram inline button callback
        staged, _ = metis_agent.execute_metis_tool(
            conn,
            "stage_guarded_financial_action",
            {"action_type": "portfolio_cash", "cash_amount": 32500.0},
            {},
            source_channel="telegram",
        )
        aid = staged["pending_action"]["id"]

        cb_out = metis_telegram.process_telegram_update(
            conn,
            {
                "update_id": 504,
                "callback_query": {
                    "id": "cbq-1",
                    "data": f"approve:{aid}",
                    "message": {"chat": {"id": 999111}},
                },
            },
        )
        assert cb_out["status"] == "callback_resolved"
        assert stocks_portfolio.get_portfolio_summary(conn)["cash"] == pytest.approx(32500.0)
        assert any(c["method"] == "answerCallbackQuery" for c in tg_calls)
    finally:
        conn.close()


def test_metis_proactive_pulse_and_quiet_hours(metis_client, monkeypatch):
    core_db, _, _ = metis_client

    # Quiet hours 22:00-07:00 ET check (UTC 08:00 = 03:00/04:00 ET; UTC 19:00 = 14:00/15:00 ET)
    cfg = metis_db.normalize_metis_config({"quiet_hours_enabled": True, "quiet_hours_start": 22, "quiet_hours_end": 7})
    assert metis_db.is_in_quiet_hours(cfg, now_utc=datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc)) is True
    assert metis_db.is_in_quiet_hours(cfg, now_utc=datetime(2026, 6, 15, 19, 0, tzinfo=timezone.utc)) is False

    from app.apps.stocks import markets as stocks_markets
    from app.apps.watchroom import sports as watchroom_sports

    monkeypatch.setattr(
        stocks_markets,
        "summarize_opening_tape_for_ai",
        lambda: {"regime": "Risk-On Rally", "avg_futures_chg_pct_pts": 0.65},
    )
    monkeypatch.setattr(
        watchroom_sports,
        "get_my_teams_slate",
        lambda conn, days_ahead=2, force=False: {"events": []},
    )

    conn = database.get_connection(core_db)
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO stocks (symbol, name, price) VALUES ('AAPL', 'Apple', 180.0)"
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, target_entry, added_at, updated_at) VALUES ('AAPL', 'ready', 190.0, ?, ?)",
            (now, now),
        )
        conn.commit()

        # Quiet Hours (04:00 ET / 08:00 UTC in EDT) suppresses both prebuy and morning_brief until morning
        quiet_pulse = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc),
        )
        assert quiet_pulse["nudges"] == []

        # Morning ET (09:30 ET / 13:30 UTC) creates morning_brief and prebuy
        pulse1 = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 13, 30, tzinfo=timezone.utc),
        )
        assert pulse1["created"] == 2
        assert {n["category"] for n in pulse1["nudges"]} == {"morning_brief", "prebuy"}

        # Second run same ET day (09:35 ET / 13:35 UTC) deduplicates identical brief & prebuy alert
        pulse2 = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 13, 35, tzinfo=timezone.utc),
        )
        assert pulse2["created"] == 0
    finally:
        conn.close()


class _FakeMetisUpstreamWS:
    def __init__(self) -> None:
        self.sent: List[Dict[str, Any]] = []
        self._incoming: asyncio.Queue = asyncio.Queue()

    async def send(self, raw: str) -> None:
        msg = json.loads(raw)
        self.sent.append(msg)
        if "setup" in msg:
            await self._incoming.put(json.dumps({"setupComplete": {}}))
        elif "realtimeInput" in msg and "text" in msg["realtimeInput"]:
            await self._incoming.put(
                json.dumps(
                    {
                        "toolCall": {
                            "functionCalls": [
                                {
                                    "id": "metis-tc-1",
                                    "name": "navigate_credenza_ui",
                                    "args": {"target_screen": "markets"},
                                }
                            ]
                        }
                    }
                )
            )
        elif "toolResponse" in msg:
            await self._incoming.put(
                json.dumps(
                    {
                        "serverContent": {
                            "outputTranscription": {"text": "Opening Markets now."},
                            "turnComplete": True,
                        }
                    }
                )
            )

    async def recv(self) -> str:
        return await self._incoming.get()

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        item = await self._incoming.get()
        if item is None:
            raise StopAsyncIteration
        return item


class _FakeMetisUpstreamCtx:
    def __init__(self, ws: _FakeMetisUpstreamWS) -> None:
        self._ws = ws

    async def __aenter__(self) -> _FakeMetisUpstreamWS:
        return self._ws

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        self._ws._incoming.put_nowait(None)
        return False


def test_metis_live_ws_video_and_ui_commands(metis_client, monkeypatch):
    _, _, client = metis_client
    fake_ws = _FakeMetisUpstreamWS()
    monkeypatch.setattr(live_router, "_open_upstream_live_ws", lambda api_key: _FakeMetisUpstreamCtx(fake_ws))

    with client.websocket_connect("/api/live/ws?app=metis&voice=Aoede") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["app"] == "metis"

        # Send Screen Peek JPEG frame and voice text prompt
        ws.send_json({"type": "video", "data": "SkPEGBASE64==", "mimeType": "image/jpeg"})
        ws.send_json({"type": "text", "text": "Open markets"})

        events: List[Dict[str, Any]] = []
        tool_done = None
        for _ in range(10):
            ev = ws.receive_json()
            events.append(ev)
            if ev.get("type") == "tool_done":
                tool_done = ev
            if any(e.get("type") == "turn_complete" for e in events) and tool_done is not None:
                break

        assert tool_done is not None
        assert tool_done["tool"] == "navigate_credenza_ui"
        assert any(c.get("hash") == "#/markets" for c in (tool_done.get("ui_commands") or []))

    # Confirm upstream received realtimeInput.video frame cleanly
    assert any(
        frame.get("realtimeInput", {}).get("video", {}).get("data") == "SkPEGBASE64=="
        and frame.get("realtimeInput", {}).get("video", {}).get("mimeType") == "image/jpeg"
        for frame in fake_ws.sent
    )


def test_metis_query_suite_app_all_bridges(metis_client, tmp_path, monkeypatch):
    core_db, _, client = metis_client
    from app.apps.games import db as games_db
    from app.apps.trips import db as trips_db
    from app.apps.watchroom import sports as watchroom_sports
    from app.core import agent_toolkits

    tdb_file = tmp_path / "test_metis_trips.db"
    gdb_file = tmp_path / "test_metis_games.db"
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", tdb_file)
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", gdb_file)
    trips_db.init_trips_db(tdb_file)
    games_db.init_games_db(gdb_file)

    monkeypatch.setattr(
        watchroom_sports,
        "get_my_teams_slate",
        lambda conn, days_ahead=2, force=False: {"events": []},
    )
    monkeypatch.setattr(
        agent_toolkits,
        "get_flashpoints_radar",
        lambda conn, force=False: {"flashpoints": []},
    )

    conn = database.get_connection(core_db)
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO watchroom_queue (source, media_type, external_id, title, status, notes, updated_at)
            VALUES ('agent', 'tv', '95396', 'Severance', 'want', 'Season 2 queued', ?)
            """,
            (now,),
        )
        conn.commit()

        cards: Dict[str, Dict[str, Any]] = {}
        # 1. Watchroom / Tube (default overview, query='queue', action='queue')
        wr_ov, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "watchroom"}, cards)
        assert any(it["title"] == "Severance" for it in wr_ov["queue"])

        wr_alias, _ = metis_agent.execute_metis_tool(
            conn, "query_suite_app", {"app_id": "tube", "query": "queue"}, cards
        )
        assert any(it["title"] == "Severance" for it in wr_alias["queue"])

        wr_act, _ = metis_agent.execute_metis_tool(
            conn, "query_suite_app", {"app_id": "watchroom", "action": "queue"}, cards
        )
        assert any(it["title"] == "Severance" for it in wr_act["queue"])

        # 2. SitRoom
        sr_out, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "sitroom"}, cards)
        assert "theaters" in sr_out

        # 3. Baseball / Bullpen
        bb_out, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "baseball"}, cards)
        assert "players" in bb_out or "valuation" in str(bb_out).lower()

        # 4. Trips / Wayfinder
        tr_out, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "trips"}, cards)
        assert tr_out["count"] >= 1
        assert tr_out["active_detail"] is not None

        # 6. Games / Parlor
        gm_out, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "games"}, cards)
        assert "rooms" in gm_out
    finally:
        conn.close()

    # 7. Parlor Hint Arcade mode start uses valid Parlor tool names without falling back on NameError/ValueError
    p_res = client.post("/api/metis/arcade/action", json={"action": "start", "mode": "parlor_hint"})
    assert p_res.status_code == 200
    assert p_res.json()["status"] == "started"
    assert "Parlor Coach active" in p_res.json()["message"]


def test_metis_live_save_transcript_self_email_subroutes_and_telegram_threads(metis_client, monkeypatch):
    core_db, _, client = metis_client

    # 1. Live Voice transcript save for app="metis" creates & appends to core_agent_threads
    save1 = client.post(
        "/api/live/save-transcript",
        json={
            "app": "metis",
            "turns": [
                {"role": "user", "text": "Hey Metis check my portfolio"},
                {"role": "assistant", "text": "Your cash reserve is solid."},
            ],
            "tool_steps": [{"tool": "query_alpha_and_endgame", "status": "ok", "summary": "Portfolio loaded"}],
        },
    )
    assert save1.status_code == 200
    tid = save1.json()["thread_id"]

    th_detail = client.get(f"/api/metis/threads/{tid}").json()
    assert th_detail["thread"]["id"] == tid
    assert len(th_detail["messages"]) == 2
    assert th_detail["messages"][1]["tool_steps"][0]["tool"] == "query_alpha_and_endgame"

    # 2. Connected Comms in system prompt + to="self" resolution + Gmail disconnect
    sent_msgs: List[Any] = []

    class _FakeSMTP2:
        def __init__(self, host, port, timeout=15):
            pass

        def login(self, user, pw):
            pass

        def send_message(self, msg):
            sent_msgs.append(msg)

        def quit(self):
            return None

    monkeypatch.setattr(smtplib, "SMTP_SSL", _FakeSMTP2)
    client.put(
        "/api/metis/config",
        json={
            "gmail_enabled": True,
            "gmail_auth_mode": "app_password",
            "gmail_address": "selfuser@example.com",
            "gmail_app_password": "secret-app-password",
        },
    )

    conn = database.get_connection(core_db)
    try:
        sys_prompt = metis_agent.build_metis_system_instruction(conn)
        assert "selfuser@example.com" in sys_prompt

        self_out, _ = metis_agent.execute_metis_tool(
            conn,
            "send_email_via_metis",
            {"to": "self", "subject": "Tube Queue", "body": "Severance"},
            {},
        )
        assert self_out["status"] == "sent"
        assert self_out["to"] == "selfuser@example.com"
        assert len(sent_msgs) == 1

        # 3. Sub-tab UI navigation resolution
        cards: Dict[str, Dict[str, Any]] = {}
        for screen, expected_hash in (
            ("tube queue", "#/watchroom/queue"),
            ("sitroom_theaters", "#/sitroom/theaters"),
            ("draft_board", "#/baseball/draft"),
        ):
            nav_res, _ = metis_agent.execute_metis_tool(
                conn,
                "navigate_credenza_ui",
                {"target_screen": screen},
                cards,
            )
            assert any(c.get("hash") == expected_hash for c in nav_res["commands"])
    finally:
        conn.close()

    disc = client.post("/api/metis/gmail/disconnect")
    assert disc.status_code == 200
    assert disc.json()["gmail_enabled"] is False
    assert disc.json()["gmail_app_password_configured"] is False
    assert disc.json()["gmail_oauth_connected"] is False

    # 4. System Settings accepts "metis" in local_llm_app_routes
    cur_sys = client.get("/api/system/settings").json()
    put_sys = client.put(
        "/api/system/settings",
        json={
            "local_llm_app_routes": {"metis": "cloud"},
            "enabled_apps": cur_sys["enabled_apps"],
        },
    )
    assert put_sys.status_code == 200
    assert put_sys.json()["local_llm_app_routes"].get("metis") == "cloud"

    # 5. Multi-turn Telegram thread continuity + /new reset
    monkeypatch.setattr(metis_telegram, "_tg_call", lambda *a, **kw: {"ok": True, "result": {}})
    client.put(
        "/api/metis/config",
        json={
            "telegram_enabled": True,
            "telegram_bot_token": "111222:tg_thread_tok",
            "telegram_allowed_chat_id": "555888",
        },
    )

    seen_tids: List[Any] = []

    def fake_tg_turn(conn_arg, msg, *, thread_id=None, **kw):
        seen_tids.append(thread_id)
        if thread_id is None:
            now = datetime.now(timezone.utc).isoformat()
            cur = conn_arg.execute(
                "INSERT INTO core_agent_threads (app_id, title, context_json, created_at, updated_at) VALUES ('metis', ?, '{}', ?, ?)",
                (msg[:40], now, now),
            )
            conn_arg.commit()
            used_tid = int(cur.lastrowid)
        else:
            used_tid = int(thread_id)
        return {"reply": f"Re: {msg}", "thread_id": used_tid, "pending_actions": []}

    monkeypatch.setattr(metis_agent, "run_metis_turn", fake_tg_turn)

    conn = database.get_connection(core_db)
    try:
        metis_telegram.process_telegram_update(
            conn,
            {"update_id": 801, "message": {"chat": {"id": 555888}, "text": "Check my watchlist"}},
        )
        metis_telegram.process_telegram_update(
            conn,
            {"update_id": 802, "message": {"chat": {"id": 555888}, "text": "Now email that to me"}},
        )
        assert seen_tids[0] is None
        assert seen_tids[1] is not None and seen_tids[1] > 0

        rst = metis_telegram.process_telegram_update(
            conn,
            {"update_id": 803, "message": {"chat": {"id": 555888}, "text": "/new"}},
        )
        assert rst["status"] == "reset"
        assert metis_db.get_metis_config(conn)["telegram_active_thread_id"] == 0
    finally:
        conn.close()



def test_metis_desk_timer_lifecycle_tool_and_completion_alert(metis_client, monkeypatch):
    core_db, _, client = metis_client
    tg_sent: List[str] = []
    monkeypatch.setattr(
        metis_telegram,
        "_tg_call",
        lambda token, method, **kw: tg_sent.append(str((kw.get("json_body") or {}).get("text") or ""))
        or {"ok": True, "result": {}},
    )
    client.put(
        "/api/metis/config",
        json={
            "telegram_enabled": True,
            "telegram_bot_token": "111222:timer_tok",
            "telegram_allowed_chat_id": "555888",
        },
    )

    # 1. Start via POST /api/metis/timer with minutes + seconds + label
    res_start = client.post(
        "/api/metis/timer",
        json={"action": "start", "minutes": 10, "seconds": 30, "label": "Deep Focus"},
    )
    assert res_start.status_code == 200
    t0 = res_start.json()["timer"]
    assert t0["status"] == "running"
    assert t0["duration_sec"] == 630
    assert t0["label"] == "Deep Focus"
    assert t0["run_id"] >= 1

    # State endpoint exposes timer + desk_timer UI command
    st_res = client.get("/api/metis/state")
    assert st_res.status_code == 200
    st_json = st_res.json()
    assert st_json["timer"]["status"] == "running"
    assert any(c.get("type") == "desk_timer" for c in st_json["commands"])

    # Pause -> add_time -> resume -> mute
    res_pause = client.post("/api/metis/timer", json={"action": "pause"})
    assert res_pause.status_code == 200
    assert res_pause.json()["timer"]["status"] == "paused"

    res_add = client.post("/api/metis/timer", json={"action": "add_time", "minutes": 5})
    assert res_add.status_code == 200
    assert res_add.json()["timer"]["duration_sec"] >= 900

    res_mute = client.post("/api/metis/timer", json={"action": "mute"})
    assert res_mute.status_code == 200
    assert res_mute.json()["timer"]["muted"] is True

    # 2. Metis tool execution + system prompt injection
    conn = database.get_connection(core_db)
    try:
        cards: Dict[str, Any] = {}
        ui_cmds: List[Dict[str, Any]] = []
        tool_out, tool_sum = metis_agent.execute_metis_tool(
            conn,
            "control_desk_timer",
            {"action": "start", "minutes": 15, "label": "Tea"},
            cards,
            ui_cmds_out=ui_cmds,
        )
        assert tool_out["ok"] is True
        assert tool_out["timer"]["status"] == "running"
        assert tool_out["timer"]["label"] == "Tea"
        assert "15:00" in tool_sum
        assert any(c.get("type") == "desk_timer" for c in ui_cmds)

        sys_inst = metis_agent.build_metis_system_instruction(conn)
        assert "DESK TIMER: RUNNING" in sys_inst
        assert "Tea" in sys_inst

        # 3. Expiration transitions running -> done and emits exactly 1 deduplicated nudge + Telegram alert
        future_ms = int(tool_out["timer"]["ends_at_epoch_ms"]) + 5000
        done_timer, nudge1 = metis_agent.check_and_notify_desk_timer_completion(conn, now_ms=future_ms)
        assert done_timer["status"] == "done"
        assert done_timer["notified_done"] is True
        assert nudge1 is not None
        assert nudge1["category"] == "timer"
        assert "Tea" in nudge1["title"]
        assert any("Tea" in m for m in tg_sent)

        # Calling again must NOT duplicate nudge or Telegram send
        _, nudge2 = metis_agent.check_and_notify_desk_timer_completion(conn, now_ms=future_ms + 1000)
        assert nudge2 is None
    finally:
        conn.close()



def test_metis_briefings_rituals_nudge_dismiss_holding_guards_and_memory_edit(metis_client, monkeypatch):
    core_db, _, client = metis_client
    from app.apps.stocks import markets as stocks_markets
    from app.apps.watchroom import sports as watchroom_sports

    tg_pushes: List[str] = []
    monkeypatch.setattr(
        metis_telegram,
        "_tg_call",
        lambda token, method, **kw: tg_pushes.append(str((kw.get("json_body") or {}).get("text") or ""))
        or {"ok": True, "result": {}},
    )
    monkeypatch.setattr(
        stocks_markets,
        "summarize_opening_tape_for_ai",
        lambda: {"regime": "Soft Open", "avg_futures_chg_pct_pts": -0.55},
    )
    monkeypatch.setattr(
        watchroom_sports,
        "get_my_teams_slate",
        lambda conn, days_ahead=2, force=False: {"events": [], "live_games": []},
    )

    client.put(
        "/api/metis/config",
        json={
            "telegram_enabled": True,
            "telegram_bot_token": "111222:brief_tok",
            "telegram_allowed_chat_id": "555888",
            "telegram_nudge_filter": "all",
            "proactive_morning_brief": True,
            "morning_brief_hour": 8,
            "proactive_close_wrap": True,
            "close_wrap_hour": 16,
            "proactive_holding_alerts": True,
        },
    )

    conn = database.get_connection(core_db)
    try:
        # 1. Voice/Prompt Memory Upsert, Edit, Unpin, Delete + #id in prompt
        cards: Dict[str, Any] = {}
        r1, _ = metis_agent.execute_metis_tool(
            conn,
            "remember_mentor_fact",
            {"category": "investing_rule", "title": "Position Cap", "content": "Never exceed 12% weight."},
            cards,
        )
        assert r1["status"] == "created"
        mid = r1["memory"]["id"]

        # Re-saving same title via remember_mentor_fact updates in place (no duplicate row)
        r2, _ = metis_agent.execute_metis_tool(
            conn,
            "remember_mentor_fact",
            {"category": "investing_rule", "title": "Position Cap", "content": "Cap single positions at 10%."},
            cards,
        )
        assert r2["status"] == "updated"
        assert r2["memory"]["id"] == mid

        r3, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_mentor_memory",
            {"action": "update", "match_query": "position cap", "content": "Cap single positions at 8% + 1/3 knife starter."},
            cards,
        )
        assert r3["status"] == "updated"
        assert "8%" in r3["memory"]["content"]

        r4, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_mentor_memory",
            {"action": "unpin", "memory_id": mid},
            cards,
        )
        assert r4["memory"]["pinned"] is False

        sys_prompt = metis_agent.build_metis_system_instruction(conn)
        assert f"#{mid} [investing_rule] Position Cap:" in sys_prompt

        r5, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_mentor_memory",
            {"action": "delete", "match_query": "Position Cap"},
            cards,
        )
        assert r5["status"] == "deleted"
        assert r5["deleted_id"] == mid

        # 2. Ritual phrase triggers + 1-turn pre-execution in run_metis_turn
        assert metis_agent.detect_briefing_phrase_trigger("Good morning, Metis") == "morning"
        assert metis_agent.detect_briefing_phrase_trigger("How was our day, Metis?") == "day_wrap"
        assert metis_agent.detect_briefing_phrase_trigger("What is NVDA price?") is None

        seen_prompts: List[str] = []

        def fake_gemini_turn(api_key, *, contents, **kw):
            seen_prompts.append(str(contents[-1]["parts"][0]["text"]))
            return {"text": "Here is your concise briefing.", "function_calls": [], "model": "gemini-test"}

        monkeypatch.setattr(metis_agent, "call_gemini_tool_turn", fake_gemini_turn)

        # Seed a portfolio holding hitting stop loss + sharp drop
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO stocks (symbol, name, price, change_pct, sma_200, last_updated) VALUES ('CRM', 'Salesforce', 165.0, -0.052, 210.0, ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, stop_loss, updated_at) VALUES ('CRM', 50, 175.0, 168.0, ?)",
            (now_iso,),
        )
        conn.commit()

        turn_m = metis_agent.run_metis_turn(conn, "Good morning, Metis")
        assert any(s["tool"] == "deliver_proactive_briefing" for s in turn_m["tool_steps"])
        assert "SYSTEM BRIEFING DATA ALREADY LOADED FOR 'MORNING'" in seen_prompts[0]

        turn_w = metis_agent.run_metis_turn(conn, "How was our day, Metis?")
        assert any(s["tool"] == "deliver_proactive_briefing" for s in turn_w["tool_steps"])
        assert "SYSTEM BRIEFING DATA ALREADY LOADED FOR 'DAY_WRAP'" in seen_prompts[1]

        # 3. Clear nudges before pulse, then test Holding Guardrails + Day Wrap + Telegram Digest Bundling
        clr_res, _ = metis_agent.execute_metis_tool(conn, "manage_metis_nudges", {"action": "clear_all"}, cards)
        assert clr_res["ok"] is True

        # Trigger pulse at 16:20 ET (20:20 UTC in EDT on Mon 2026-06-15) -> Morning + Day Wrap + Holding Guardrails bundled into ONE Telegram push
        tg_pushes.clear()
        pulse = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 20, 20, tzinfo=timezone.utc),
        )
        cats = {n["category"] for n in pulse["nudges"]}
        assert "day_wrap" in cats
        assert "holding_guard" in cats
        assert len(tg_pushes) == 1
        assert "Metis Pulse (" in tg_pushes[0]
    finally:
        conn.close()

    # 4. Soft-dismiss via HTTP preserves dedup_key (same-day pulse won't recreate dismissed nudges)
    st1 = client.get("/api/metis/state").json()
    assert len(st1["nudges"]) >= 2
    first_id = st1["nudges"][0]["id"]

    d_single = client.delete(f"/api/metis/nudges/{first_id}")
    assert d_single.status_code == 200
    assert d_single.json()["dismissed"] == 1

    d_all = client.post("/api/metis/nudges/dismiss", json={"read_only": False})
    assert d_all.status_code == 200

    st2 = client.get("/api/metis/state").json()
    assert st2["nudges"] == []
    assert st2["unread_nudge_count"] == 0

    conn = database.get_connection(core_db)
    try:
        re_pulse = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 20, 25, tzinfo=timezone.utc),
        )
        assert re_pulse["created"] == 0
    finally:
        conn.close()


def test_metis_local_audio_voice_memo_and_chat(metis_client, monkeypatch):
    import base64
    from app.core import metis_router

    core_db, _, client = metis_client
    conn = database.get_connection(core_db)
    database.save_core_settings(
        conn,
        {
            "local_llm_enabled": True,
            "local_llm_url": "http://127.0.0.1:8081",
            "local_llm_model": "gemma-4-E4B-it",
        },
    )
    conn.close()

    fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + (b"\x00" * 64)
    wav_b64 = base64.b64encode(fake_wav).decode("ascii")

    # 1. Offline Voice Memo mode (saves directly to metis_memories with source='local_audio')
    monkeypatch.setattr(
        metis_router,
        "call_local_audio_json",
        lambda _conn, _prompt, _wav, **_kw: (
            {
                "transcript": "Remember to cap NVDA position size below ten percent before earnings",
                "title": "NVDA Earnings Position Cap",
                "summary": "Keep NVDA below 10% portfolio weight heading into earnings.",
                "category": "investing_rule",
            },
            "local:gemma-4-E4B-it",
        ),
    )

    r_memo = client.post("/api/metis/local-audio", json={"audio_wav_b64": wav_b64, "mode": "memo"})
    assert r_memo.status_code == 200, r_memo.text
    memo_body = r_memo.json()
    assert memo_body["mode"] == "memo"
    assert memo_body["audio_model"] == "local:gemma-4-E4B-it"
    assert memo_body["memory"]["title"] == "NVDA Earnings Position Cap"
    assert memo_body["memory"]["source"] == "local_audio"
    assert memo_body["memory"]["category"] == "investing_rule"

    # 2. Offline Chat mode (transcribes locally then calls run_metis_turn)
    monkeypatch.setattr(
        metis_router,
        "call_local_audio_json",
        lambda _conn, _prompt, _wav, **_kw: (
            {"transcript": "What did my last note say?"},
            "local:gemma-4-E4B-it",
        ),
    )
    captured_turns: List[str] = []

    def _fake_turn(_conn, message: str, **_kw):
        captured_turns.append(message)
        return {
            "reply": "You noted keeping NVDA under 10% weight.",
            "model": "local:gemma-4-E4B-it",
            "thread_id": 7,
            "thread": {"id": 7, "app_id": "metis", "title": "Voice Chat", "message_count": 2, "created_at": "", "updated_at": ""},
            "message": {
                "id": 99,
                "thread_id": 7,
                "role": "assistant",
                "content": "You noted keeping NVDA under 10% weight.",
                "tool_steps": [],
                "cards": [],
                "model": "local:gemma-4-E4B-it",
                "created_at": "",
            },
            "tool_steps": [],
            "cards": [],
            "ui_commands": [],
            "pending_actions": [],
            "active_game": None,
        }

    monkeypatch.setattr(metis_router, "run_metis_turn", _fake_turn)
    r_chat = client.post("/api/metis/local-audio", json={"audio_wav_b64": f"data:audio/wav;base64,{wav_b64}", "mode": "chat"})
    assert r_chat.status_code == 200, r_chat.text
    chat_body = r_chat.json()
    assert chat_body["mode"] == "chat"
    assert chat_body["transcript"] == "What did my last note say?"
    assert captured_turns == ["What did my last note say?"]
    assert "NVDA under 10%" in chat_body["chat"]["reply"]


def test_metis_nudge_thread_linking_and_response_capture(metis_client, monkeypatch):
    from app.core import metis_router

    core_db, _, client = metis_client
    conn = database.get_connection(core_db)
    try:
        conn.execute(
            "INSERT INTO stocks (symbol, name, price, notes) VALUES ('CRM', 'Salesforce', 174.77, 'Existing thesis: enterprise AI seat expansion.')"
        )
        nudge = metis_db.add_nudge_if_new(
            conn,
            dedup_key="hold_sharp_drop:CRM:2026-12-11",
            category="holding_guard",
            severity="high",
            title="Holding Drop Alert: CRM (-4.7%)",
            body="CRM slid -4.7% today to $174.77.",
            action_hash="#/stock/CRM",
        )
        assert nudge is not None
        assert nudge["thread_id"] is None
        nid = nudge["id"]
    finally:
        conn.close()

    monkeypatch.setattr(
        metis_router,
        "run_metis_turn",
        lambda _conn, msg, **_kw: {
            "reply": "CRM pulled back on software multiple compression; hold above stop.",
            "model": "gemini-test",
            "thread_id": 42,
            "thread": {"id": 42, "app_id": "metis", "title": "CRM Alert", "message_count": 2, "created_at": "", "updated_at": ""},
            "message": {
                "id": 201,
                "thread_id": 42,
                "role": "assistant",
                "content": "CRM pulled back on software multiple compression; hold above stop.",
                "tool_steps": [],
                "cards": [],
                "model": "gemini-test",
                "created_at": "",
            },
            "tool_steps": [],
            "cards": [],
            "ui_commands": [],
            "pending_actions": [],
            "active_game": None,
        },
    )

    r_chat = client.post(
        "/api/metis/chat",
        json={"message": "Walk me through CRM", "nudge_id": nid},
    )
    assert r_chat.status_code == 200
    assert r_chat.json()["thread_id"] == 42

    # Nudge is now read and linked to thread 42
    st = client.get("/api/metis/state").json()
    matched = next(n for n in st["nudges"] if n["id"] == nid)
    assert matched["read"] is True
    assert matched["thread_id"] == 42

    # Capture response to Metis Memory
    r_mem = client.post(
        "/api/metis/capture",
        json={
            "target": "memory",
            "title": "CRM Nudge Takeaway",
            "content": "Hold CRM unless $168 stop breaches.",
            "category": "investing_rule",
        },
    )
    assert r_mem.status_code == 200, r_mem.text
    assert r_mem.json()["memory"]["source"] == "captured"
    assert r_mem.json()["memory"]["title"] == "CRM Nudge Takeaway"

    # Capture response to CRM Stock Notes in Alpha (preserves existing thesis)
    r_stk = client.post(
        "/api/metis/capture",
        json={
            "target": "stock_notes",
            "symbol": "crm",
            "title": "Metis CRM Walkthrough",
            "content": "CRM pulled back on software multiple compression; hold above stop.",
        },
    )
    assert r_stk.status_code == 200, r_stk.text
    notes_txt = r_stk.json()["notes"]
    assert "Existing thesis: enterprise AI seat expansion." in notes_txt
    assert "Metis CRM Walkthrough" in notes_txt
    assert "hold above stop." in notes_txt

    # Unknown ticker -> 404
    r_missing = client.post(
        "/api/metis/capture",
        json={"target": "stock_notes", "symbol": "NOPE99", "content": "test"},
    )
    assert r_missing.status_code == 404


def test_metis_tool_pruning_compact_outputs_thinking_timings_and_sse_stream(metis_client, monkeypatch):
    core_db, _, client = metis_client
    # 1. Dynamic tool pruning (pure chat vs Alpha vs Deep mode)
    pure_chat = metis_agent.select_metis_tools("How are you doing today?", speed_mode="fast")
    assert pure_chat == []

    alpha_tools = metis_agent.select_metis_tools("Check NVDA and my portfolio bargains", speed_mode="fast")
    alpha_names = {t["name"] for t in alpha_tools}
    assert "query_alpha_and_endgame" in alpha_names
    assert len(alpha_tools) < 8
    assert "check_gmail_inbox" not in alpha_names
    assert "manage_chef_kitchen" not in alpha_names
    assert "sidequest_gaming_copilot" not in alpha_names
    assert "play_interactive_game" not in alpha_names

    deep_tools = metis_agent.select_metis_tools("How are you doing today?", speed_mode="deep")
    assert len(deep_tools) == len(metis_agent.METIS_TOOLS) == 29

    # 2. Compact tool payload pruning stays well under 6,000 char budget
    huge_payload = {
        "portfolio": {
            "cash": 25000.0,
            "total_value": 150000.0,
            "sector_weights": [{"sector": f"Sec{i}", "weight_pct": 10.0, "extra": "x" * 200} for i in range(12)],
            "holdings": [
                {
                    "symbol": f"T{i}",
                    "shares": 10,
                    "price": 100.0,
                    "avg_cost": 90.0,
                    "market_value": 1000.0,
                    "weight_pct": 2.0,
                    "notes": "Very long thesis " + ("z" * 400),
                    "score_breakdown": [{"k": "a", "v": 1}] * 15,
                }
                for i in range(35)
            ],
        },
        "prebuy": {
            "total_count": 20,
            "items": [
                {"symbol": f"P{i}", "stage": "ready", "price": 50.0, "notes": "note " + ("y" * 300)}
                for i in range(25)
            ],
        },
    }
    pruned = metis_agent._prune_tool_output_for_llm("query_alpha_and_endgame", huge_payload, max_chars=6000)
    assert len(json.dumps(pruned)) <= 6000
    assert len(pruned["portfolio"]["holdings"]) == 20
    assert pruned["portfolio"]["holdings_omitted"] == 15

    # 3. run_metis_turn returns timings and forwards thinking_level="LOW" in fast mode vs None in deep mode
    conn = database.get_connection(core_db)
    try:
        database.save_core_settings(conn, {"gemini_api_key": "fake-key"})
        seen_calls: List[Dict[str, Any]] = []

        def fake_tool_turn(api_key, *, contents, function_declarations, **kw):
            seen_calls.append(
                {
                    "tool_count": len(function_declarations),
                    "thinking_level": kw.get("thinking_level"),
                }
            )
            return {
                "content": {"role": "model", "parts": [{"text": "Quick clear answer."}]},
                "function_calls": [],
                "text": "Quick clear answer.",
                "model": "gemini-test-fast",
            }

        monkeypatch.setattr(metis_agent, "call_gemini_tool_turn", fake_tool_turn)

        res_fast = metis_agent.run_metis_turn(conn, "What is a Sharpe ratio?", speed_mode="fast")
        assert res_fast["timings"]["speed_mode"] == "fast"
        assert res_fast["timings"]["tools_offered"] == 0
        assert res_fast["timings"]["total_ms"] >= 0
        assert res_fast["message"]["timings"]["speed_mode"] == "fast"
        assert seen_calls[-1] == {"tool_count": 0, "thinking_level": "LOW"}

        res_deep = metis_agent.run_metis_turn(conn, "What is a Sharpe ratio?", speed_mode="deep")
        assert res_deep["timings"]["speed_mode"] == "deep"
        assert res_deep["timings"]["tools_offered"] == 29
        assert seen_calls[-1] == {"tool_count": 29, "thinking_level": None}

        # 4. POST /api/metis/chat/stream emits status, delta, and done SSE events + persists thread
        def fake_stream_turn(api_key, *, contents, **kw):
            yield {"type": "delta", "text": "Hello "}
            yield {"type": "delta", "text": "from stream."}
            yield {"type": "done", "text": "Hello from stream.", "model": "gemini-stream-test"}

        monkeypatch.setattr(metis_agent, "stream_gemini_text_turn", fake_stream_turn)

        def fake_stream_tool_turn(api_key, *, contents, **kw):
            yield {"type": "delta", "text": "Hello "}
            yield {"type": "delta", "text": "from tool stream."}
            yield {
                "type": "turn",
                "content": {"role": "model", "parts": [{"text": "Hello from tool stream."}]},
                "function_calls": [],
                "text": "Hello from tool stream.",
                "model": "gemini-stream-test",
            }

        monkeypatch.setattr(metis_agent, "stream_gemini_tool_turn", fake_stream_tool_turn)
        with client.stream(
            "POST",
            "/api/metis/chat/stream",
            json={"message": "Explain beta simply.", "speed_mode": "fast"},
        ) as resp:
            assert resp.status_code == 200
            raw_sse = "".join(resp.iter_text())

        assert "event: status" in raw_sse
        assert "event: delta" in raw_sse
        assert "Hello from stream." in raw_sse
        assert "event: done" in raw_sse

        # Extract done payload and verify timings & persistence
        done_blocks = [b for b in raw_sse.strip().split("\n\n") if "event: done" in b]
        assert len(done_blocks) == 1
        data_line = next(ln for ln in done_blocks[0].splitlines() if ln.startswith("data:"))
        done_obj = json.loads(data_line[5:].strip())
        assert done_obj["reply"] == "Hello from stream."
        assert done_obj["timings"]["streamed"] is True
        assert done_obj["timings"]["speed_mode"] == "fast"
        tid = done_obj["thread_id"]
        saved_thread = client.get(f"/api/metis/threads/{tid}").json()
        assert any(m["content"] == "Hello from stream." for m in saved_thread["messages"])

        # 5. Cross-context generator stepping (simulates Starlette StreamingResponse threadpool contexts)
        import contextvars

        for probe_prompt in ("Explain beta simply.", "Explain alpha simply."):
            gen = metis_agent.run_metis_turn_stream(conn, probe_prompt, speed_mode="fast")
            cross_events: List[Dict[str, Any]] = []
            while True:
                try:
                    ev = contextvars.copy_context().run(next, gen)
                    cross_events.append(ev)
                except StopIteration:
                    break
            assert any(e.get("event") == "done" for e in cross_events)
    finally:
        conn.close()


def test_metis_controlled_web_search_pruning_kill_switch_and_fallback(metis_client, monkeypatch):
    from app.core import metis_agent

    _, _, client = metis_client

    # 1. Default web_search_enabled is True, and Comms & Rules kill switch persists cleanly
    cfg_r = client.get("/api/metis/config")
    assert cfg_r.status_code == 200
    assert cfg_r.json()["web_search_enabled"] is True

    off_r = client.put("/api/metis/config", json={"web_search_enabled": False})
    assert off_r.status_code == 200
    assert off_r.json()["web_search_enabled"] is False
    assert client.get("/api/metis/config").json()["web_search_enabled"] is False

    # 2. Fast-mode pruning & Deep-mode exposure respect web_search_enabled + intent
    fast_local = metis_agent.select_metis_tools("how is my portfolio?", {"active_app": "stocks"}, speed_mode="fast", web_search_enabled=True)
    assert "search_web" not in {t["name"] for t in fast_local}

    fast_web_on = metis_agent.select_metis_tools("look up why HBAN dropped today", {}, speed_mode="fast", web_search_enabled=True)
    assert "search_web" in {t["name"] for t in fast_web_on}

    fast_web_off = metis_agent.select_metis_tools("look up why HBAN dropped today", {}, speed_mode="fast", web_search_enabled=False)
    assert "search_web" not in {t["name"] for t in fast_web_off}

    deep_on = metis_agent.select_metis_tools("general check", {}, speed_mode="deep", web_search_enabled=True)
    assert "search_web" in {t["name"] for t in deep_on}

    deep_off = metis_agent.select_metis_tools("general check", {}, speed_mode="deep", web_search_enabled=False)
    assert "search_web" not in {t["name"] for t in deep_off}

    # 3. Tool execution refuses when disabled
    with database.get_connection() as conn:
        cards: Dict[str, Dict[str, Any]] = {}
        out_off, _ = metis_agent.execute_metis_tool(conn, "search_web", {"query": "HBAN news"}, cards)
        assert out_off["enabled"] is False
        assert "disabled" in out_off["error"].lower()

        # Re-enable and verify Gemini Google Search grounding path when Gemini key exists
        assert client.put("/api/metis/config", json={"web_search_enabled": True}).status_code == 200
        database.save_core_settings(conn, {"gemini_api_key": "fake-gemini-key", "local_llm_enabled": False})

        monkeypatch.setattr(
            metis_agent,
            "call_gemini_grounded_json",
            lambda key, prompt, temperature=0.1, timeout=30: {
                "summary": "HBAN disclosed a vendor incident.",
                "key_facts": ["Fact 1", "Fact 2"],
                "as_of": "2026-12-11",
                "_grounding_urls": [
                    {"title": "Reuters", "uri": "https://www.reuters.com/markets/hban"},
                    {"title": "Bad Local", "uri": "http://127.0.0.1:8080/internal"},
                ],
            },
        )
        cards_cloud: Dict[str, Dict[str, Any]] = {}
        out_cloud, _ = metis_agent.execute_metis_tool(conn, "search_web", {"query": "HBAN news", "focus": "finance"}, cards_cloud)
        assert out_cloud["provider"] == "gemini_google_search"
        assert len(out_cloud["sources"]) == 1
        assert out_cloud["sources"][0]["url"] == "https://www.reuters.com/markets/hban"
        assert "web-1" in cards_cloud
        assert cards_cloud["web-1"]["badge"] == "Web"

        # 4. Keyless / local_only path falls back to DuckDuckGo snippets cleanly
        database.save_core_settings(
            conn,
            {"local_llm_enabled": True, "local_llm_routing": "local_only"},
        )
        monkeypatch.setattr(
            metis_agent,
            "_duckduckgo_snippet_search",
            lambda q, max_results=5: [
                {"title": "IRS RMD Rules", "url": "https://www.irs.gov/rmd", "snippet": "Age 73 RMD start age."}
            ],
        )
        cards_ddg: Dict[str, Dict[str, Any]] = {}
        out_ddg, _ = metis_agent.execute_metis_tool(conn, "search_web", {"query": "IRS RMD rules"}, cards_ddg)
        assert out_ddg["provider"] == "duckduckgo_snippets"
        assert out_ddg["results"][0]["title"] == "IRS RMD Rules"
        assert cards_ddg["web-1"]["action_hash"] == "https://www.irs.gov/rmd"


def test_metis_fast_web_direct_mode_sync_stream_and_kill_switch(metis_client, monkeypatch):
    from app.core import metis_agent

    _, _, client = metis_client

    # 1. select_metis_tools honors speed_mode="web" and web_search_enabled kill switch
    web_on = metis_agent.select_metis_tools("any query", {}, speed_mode="web", web_search_enabled=True)
    assert [t["name"] for t in web_on] == ["search_web", "scrape_web_page"]
    web_off = metis_agent.select_metis_tools("any query", {}, speed_mode="web", web_search_enabled=False)
    assert web_off == []

    assert client.put("/api/metis/config", json={"web_search_enabled": True}).status_code == 200

    with database.get_connection() as conn:
        database.save_core_settings(conn, {"gemini_api_key": "fake-gemini-key", "local_llm_enabled": False})

        grounded_calls: List[str] = []
        ddg_calls: List[str] = []

        def fake_grounded(key, prompt, temperature=0.1, timeout=30):
            grounded_calls.append(prompt)
            return {
                "summary": "2026 IRS RMD rules keep start age 73 under SECURE 2.0.",
                "key_facts": ["Age 73 start", "April 1 deadline for first RMD"],
                "as_of": "2026-12-11",
                "_grounding_urls": [
                    {"title": "IRS RMD Guide", "uri": "https://www.irs.gov/retirement-plans/plan-participant-employee/retirement-topics-required-minimum-distributions-rmds"},
                ],
            }

        def fake_ddg(query, max_results=5):
            ddg_calls.append(query)
            return []

        monkeypatch.setattr(metis_agent, "call_gemini_grounded_json", fake_grounded)
        monkeypatch.setattr(metis_agent, "_duckduckgo_snippet_search", fake_ddg)

        captured_sync: List[Dict[str, Any]] = []

        def fake_sync_turn(
            api_key,
            *,
            contents,
            function_declarations,
            system_instruction,
            temperature=0.3,
            timeout=65,
            thinking_level=None,
        ):
            captured_sync.append(
                {
                    "function_declarations": function_declarations,
                    "contents": contents,
                    "thinking_level": thinking_level,
                }
            )
            return {
                "text": "RMDs start at age 73 per [IRS RMD Guide](https://www.irs.gov/retirement-plans/plan-participant-employee/retirement-topics-required-minimum-distributions-rmds).",
                "function_calls": [],
                "content": {"role": "model", "parts": []},
                "model": "gemini-fast-web-test",
            }

        monkeypatch.setattr(metis_agent, "call_gemini_tool_turn", fake_sync_turn)

        # 2. Direct sync Fast Web turn: 1 LLM call, 0 tools offered, Web card + LOW thinking
        res = metis_agent.run_metis_turn(conn, "What are 2026 IRS RMD rules?", speed_mode="web")
        assert len(grounded_calls) == 1
        assert len(captured_sync) == 1
        assert captured_sync[0]["function_declarations"] == []
        assert captured_sync[0]["thinking_level"] == "LOW"
        assert "DIRECT LIVE WEB SEARCH RESULTS ALREADY LOADED" in captured_sync[0]["contents"][-1]["parts"][0]["text"]
        assert res["timings"]["speed_mode"] == "web"
        assert res["timings"]["tools_offered"] == 0
        assert res["timings"]["llm_calls"] == 1
        assert res["tool_steps"][0]["tool"] == "search_web"
        assert res["tool_steps"][0]["status"] == "ok"
        assert any(c.get("badge") == "Web" for c in res["cards"])

        # 3. Streaming Fast Web turn via SSE endpoint
        captured_stream: List[Dict[str, Any]] = []

        def fake_stream_web(
            api_key,
            *,
            contents,
            system_instruction,
            temperature=0.3,
            timeout=65,
            thinking_level=None,
        ):
            captured_stream.append({"contents": contents, "thinking_level": thinking_level})
            yield {"type": "delta", "text": "The Fed held "}
            yield {"type": "delta", "text": "rates steady."}
            yield {"type": "done", "text": "The Fed held rates steady.", "model": "gemini-fast-web-stream"}

        monkeypatch.setattr(metis_agent, "stream_gemini_text_turn", fake_stream_web)
        with client.stream(
            "POST",
            "/api/metis/chat/stream",
            json={"message": "Latest Fed rate decision", "speed_mode": "web"},
        ) as resp:
            assert resp.status_code == 200
            raw_sse = "".join(resp.iter_text())

        assert "Searching the web..." in raw_sse
        assert "Synthesizing web results..." in raw_sse
        assert "event: tool_done" in raw_sse
        assert "search_web" in raw_sse
        assert "event: delta" in raw_sse
        done_blocks = [b for b in raw_sse.strip().split("\n\n") if "event: done" in b]
        assert len(done_blocks) == 1
        done_line = next(ln for ln in done_blocks[0].splitlines() if ln.startswith("data:"))
        done_obj = json.loads(done_line[5:].strip())
        assert done_obj["timings"]["speed_mode"] == "web"
        assert done_obj["timings"]["streamed"] is True
        assert done_obj["timings"]["tools_offered"] == 0
        assert done_obj["timings"]["llm_calls"] == 1
        assert any(c.get("badge") == "Web" for c in done_obj["cards"])
        assert captured_stream[0]["thinking_level"] == "LOW"

        # 4. Kill switch disabled -> zero outbound search calls & search_web step recorded as error
        assert client.put("/api/metis/config", json={"web_search_enabled": False}).status_code == 200
        grounded_calls.clear()
        ddg_calls.clear()
        captured_sync.clear()
        res_off = metis_agent.run_metis_turn(conn, "Latest Fed rate decision", speed_mode="web")
        assert grounded_calls == []
        assert ddg_calls == []
        assert res_off["tool_steps"][0]["tool"] == "search_web"
        assert res_off["tool_steps"][0]["status"] == "error"
        assert "LIVE WEB SEARCH IS CURRENTLY DISABLED" in captured_sync[0]["contents"][-1]["parts"][0]["text"]


def test_metis_flow_hardening_active_app_pulse_live_voice_audio_and_telegram(metis_client, monkeypatch):
    import base64
    from app.apps.stocks import markets as stocks_markets
    from app.apps.watchroom import sports as watchroom_sports
    from app.core import metis_router

    core_db, _, client = metis_client

    # 1. select_metis_tools honors 'active_app' (in addition to 'app')
    chef_tools = metis_agent.select_metis_tools("what's for dinner?", {"active_app": "chef"}, speed_mode="fast")
    assert "manage_chef_kitchen" in {t["name"] for t in chef_tools}
    stocks_tools = metis_agent.select_metis_tools("check my positions", {"active_app": "stocks"}, speed_mode="fast")
    assert "query_alpha_and_endgame" in {t["name"] for t in stocks_tools}

    # 2. search_web participates in parallel/streaming/status fast-mode tables
    assert "search_web" in metis_agent._PARALLEL_SAFE_METIS_TOOLS
    assert "search_web" in metis_agent._DIRECT_STREAM_TOOLS_AFTER_STEP
    assert metis_agent._METIS_TOOL_STATUS_LABELS.get("search_web") == "Searching the web..."

    # 3. Proactive pulse manual brief isolation, sports quiet hours, and timer telegram_nudge_filter='off'
    monkeypatch.setattr(
        stocks_markets,
        "summarize_opening_tape_for_ai",
        lambda: {"regime": "Balanced Open", "avg_futures_chg_pct_pts": 0.1},
    )
    monkeypatch.setattr(
        watchroom_sports,
        "get_my_teams_slate",
        lambda conn, days_ahead=2, force=False: {
            "events": [],
            "live_games": [{"id": "esp-live-1", "short_name": "BOS @ NYY", "league": "mlb", "status_detail": "Top 5th"}],
        },
    )

    conn = database.get_connection(core_db)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute("INSERT INTO stocks (symbol, name, price) VALUES ('MSFT', 'Microsoft', 400.0)")
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, target_entry, added_at, updated_at) VALUES ('MSFT', 'ready', 420.0, ?, ?)",
            (now_iso, now_iso),
        )
        conn.commit()

        # Targeted manual morning brief must not fire unrelated prebuy or sports nudges
        manual_pulse = metis_agent.run_metis_proactive_pulse(
            conn,
            force_brief=True,
            brief_type="morning",
            now_utc=datetime(2026, 6, 15, 14, 0, tzinfo=timezone.utc),
        )
        assert {n["category"] for n in manual_pulse["nudges"]} == {"morning_brief"}

        # Live sports alerts are suppressed during Quiet Hours (08:00 UTC = 04:00 ET in EDT)
        quiet_sports_pulse = metis_agent.run_metis_proactive_pulse(
            conn,
            now_utc=datetime(2026, 6, 15, 8, 0, tzinfo=timezone.utc),
        )
        assert "sports_live" not in {n["category"] for n in quiet_sports_pulse["nudges"]}

        # Desk Timer skips Telegram push when telegram_nudge_filter == "off"
        timer_tg: List[str] = []
        monkeypatch.setattr(
            metis_telegram,
            "_tg_call",
            lambda token, method, **kw: timer_tg.append(str((kw.get("json_body") or {}).get("text") or ""))
            or {"ok": True, "result": {}},
        )
        assert client.put(
            "/api/metis/config",
            json={
                "telegram_enabled": True,
                "telegram_bot_token": "111222:timer_tok",
                "telegram_allowed_chat_id": "555888",
                "telegram_nudge_filter": "off",
            },
        ).status_code == 200
        start_out = metis_db.control_desk_timer(conn, action="start", minutes=5, label="Pasta")
        future_ms = int(start_out["ends_at_epoch_ms"]) + 5000
        done_timer, timer_nudge = metis_agent.check_and_notify_desk_timer_completion(conn, now_ms=future_ms)
        assert done_timer["status"] == "done"
        assert timer_nudge is not None
        assert timer_tg == []

        # 4. Telegram HTML formatting + /web & /deep shortcuts
        html_out = metis_telegram._markdown_to_telegram_html(
            "### Headline\n- **NVDA** [Reuters](https://www.reuters.com/nvda) & more"
        )
        assert "<b>Headline</b>" in html_out
        assert "• <b>NVDA</b>" in html_out
        assert '<a href="https://www.reuters.com/nvda">Reuters</a>' in html_out
        assert "&amp; more" in html_out

        tg_sent: List[Dict[str, Any]] = []
        monkeypatch.setattr(
            metis_telegram,
            "_tg_call",
            lambda token, method, **kw: tg_sent.append(kw.get("json_body") or {}) or {"ok": True, "result": {}},
        )
        tg_turns: List[Dict[str, Any]] = []

        def _fake_tg_turn(_conn, msg: str, *, thread_id=None, channel="web", active_context=None, screen_image_b64=None, speed_mode="fast"):
            tg_turns.append({"msg": msg, "speed_mode": speed_mode, "channel": channel})
            return {"reply": f"**Mode={speed_mode}** for {msg}", "thread_id": 12, "pending_actions": []}

        monkeypatch.setattr(metis_agent, "run_metis_turn", _fake_tg_turn)
        metis_telegram.process_telegram_update(
            conn,
            {"update_id": 9101, "message": {"chat": {"id": 555888}, "text": "/web latest Fed rate cut"}},
        )
        metis_telegram.process_telegram_update(
            conn,
            {"update_id": 9102, "message": {"chat": {"id": 555888}, "text": "/deep stress test MSFT"}},
        )
        assert tg_turns == [
            {"msg": "latest Fed rate cut", "speed_mode": "web", "channel": "telegram"},
            {"msg": "stress test MSFT", "speed_mode": "deep", "channel": "telegram"},
        ]
        assert tg_sent[0]["parse_mode"] == "HTML"
        assert "<b>Mode=web</b>" in tg_sent[0]["text"]
    finally:
        conn.close()

    # 5. Live Voice omits search_web when web_search_enabled=False
    assert client.put("/api/metis/config", json={"web_search_enabled": False}).status_code == 200
    _, decls_off, _ = live_router._build_live_session_spec("metis", None, "", "")
    assert "search_web" not in {d["name"] for d in decls_off}
    assert client.put("/api/metis/config", json={"web_search_enabled": True}).status_code == 200
    _, decls_on, _ = live_router._build_live_session_spec("metis", None, "", "")
    assert "search_web" in {d["name"] for d in decls_on}

    # 6. Local audio forwards speed_mode to run_metis_turn
    monkeypatch.setattr(
        metis_router,
        "call_local_audio_json",
        lambda _conn, _prompt, _wav, **_kw: ({"transcript": "Search 2026 IRS RMD updates"}, "local:gemma-4-E4B-it"),
    )
    audio_calls: List[Dict[str, Any]] = []

    def _fake_audio_turn(_conn, message: str, **kw):
        audio_calls.append({"message": message, "speed_mode": kw.get("speed_mode")})
        return {
            "reply": "Checked RMD updates.",
            "model": "gemini-fast-web",
            "thread_id": 15,
            "thread": {"id": 15, "app_id": "metis", "title": "Voice Web", "message_count": 2, "created_at": "", "updated_at": ""},
            "message": {"id": 101, "thread_id": 15, "role": "assistant", "content": "Checked RMD updates.", "tool_steps": [], "cards": [], "model": "gemini-fast-web", "created_at": ""},
            "tool_steps": [],
            "cards": [],
            "ui_commands": [],
            "pending_actions": [],
            "active_game": None,
        }

    monkeypatch.setattr(metis_router, "run_metis_turn", _fake_audio_turn)
    fake_wav = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 64
    wav_b64 = base64.b64encode(fake_wav).decode("ascii")
    res_aud = client.post(
        "/api/metis/local-audio",
        json={"audio_wav_b64": wav_b64, "mode": "chat", "speed_mode": "web"},
    )
    assert res_aud.status_code == 200, res_aud.text
    assert audio_calls == [{"message": "Search 2026 IRS RMD updates", "speed_mode": "web"}]


def test_metis_desk_pad_persistence_api_and_tool(metis_client):
    from app.core import alpha_lock

    _, _, client = metis_client

    # 1. Initial empty state
    r0 = client.get("/api/metis/desk-pad")
    assert r0.status_code == 200, r0.text
    d0 = r0.json()
    assert d0["content"] == ""
    assert d0["version"] == 0

    # 2. POST replace persists + exposes desk_pad & UI command in /api/metis/state
    st0 = client.get("/api/metis/state").json()
    seq_before = st0["cmd_seq"]

    r1 = client.post(
        "/api/metis/desk-pad",
        json={"action": "replace", "content": "Call pharmacy at 3pm"},
    )
    assert r1.status_code == 200, r1.text
    p1 = r1.json()["pad"]
    assert p1["content"] == "Call pharmacy at 3pm"
    assert p1["version"] == 1
    assert p1["char_count"] == len("Call pharmacy at 3pm")

    st1 = client.get(f"/api/metis/state?after_cmd_seq={seq_before}").json()
    assert st1["desk_pad"]["content"] == "Call pharmacy at 3pm"
    assert st1["desk_pad"]["version"] == 1
    assert any(c.get("type") == "desk_pad" and c["pad"]["version"] == 1 for c in st1["commands"])

    # 3. Fast-mode tool selection includes manage_desk_pad even when Alpha is locked
    fast_tools = metis_agent.select_metis_tools("jot down buy milk on my desk pad", speed_mode="fast")
    assert "manage_desk_pad" in {t["name"] for t in fast_tools}

    tok = alpha_lock.set_alpha_unlocked_context(False)
    try:
        locked_tools = metis_agent.select_metis_tools("jot down buy milk on my desk pad", speed_mode="fast")
        assert "manage_desk_pad" in {t["name"] for t in locked_tools}
    finally:
        alpha_lock.reset_alpha_unlocked_context(tok)

    # 4. Tool execution: read, append, prepend, replace, clear + system prompt preview
    conn = database.get_connection()
    try:
        cards_read: Dict[str, Dict[str, Any]] = {}
        cmds_read: List[Dict[str, Any]] = []
        res_read, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_desk_pad",
            {"action": "read"},
            cards_read,
            ui_cmds_out=cmds_read,
        )
        assert res_read["pad"]["content"] == "Call pharmacy at 3pm"
        assert cmds_read == []
        assert "metis-desk-pad" in cards_read

        cards_app: Dict[str, Dict[str, Any]] = {}
        cmds_app: List[Dict[str, Any]] = []
        res_app, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_desk_pad",
            {"action": "append", "content": "Buy milk"},
            cards_app,
            ui_cmds_out=cmds_app,
        )
        assert res_app["pad"]["content"] == "Call pharmacy at 3pm\nBuy milk"
        assert res_app["pad"]["updated_by"] == "metis"
        assert res_app["pad"]["version"] == 2
        assert any(c.get("type") == "desk_pad" for c in cmds_app)

        res_pre, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_desk_pad",
            {"action": "prepend", "content": "TOP PRIORITY:"},
            {},
            ui_cmds_out=[],
        )
        assert res_pre["pad"]["content"] == "TOP PRIORITY:\nCall pharmacy at 3pm\nBuy milk"

        prompt = metis_agent.build_metis_system_instruction(conn)
        assert "DESK PAD:" in prompt
        assert "Call pharmacy at 3pm" in prompt

        res_rep, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_desk_pad",
            {"action": "replace", "content": "Fresh note"},
            {},
            ui_cmds_out=[],
        )
        assert res_rep["pad"]["content"] == "Fresh note"

        res_clr, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_desk_pad",
            {"action": "clear"},
            {},
            ui_cmds_out=[],
        )
        assert res_clr["pad"]["content"] == ""
        assert metis_db.get_desk_pad(conn)["char_count"] == 0
    finally:
        conn.close()


def test_metis_desk_timer_resume_from_idle_and_restart_persistence(metis_client):
    from app.core import database, metis_agent, metis_db

    db_path, _, _ = metis_client
    t0_ms = 1_797_500_000_000

    conn1 = database.get_connection(db_path)
    try:
        metis_db.control_desk_timer(conn1, action="start", minutes=45, label="Focus", now_ms=t0_ms)
        reset_out = metis_db.control_desk_timer(conn1, action="reset", now_ms=t0_ms + 5_000)
        assert reset_out["status"] == "idle"
        assert reset_out["duration_sec"] == 2700
        assert reset_out["notified_done"] is True
        prev_run_id = reset_out["run_id"]

        resumed = metis_db.control_desk_timer(conn1, action="resume", now_ms=t0_ms + 10_000)
        assert resumed["status"] == "running"
        assert resumed["duration_sec"] == 2700
        assert resumed["notified_done"] is False
        assert resumed["run_id"] == prev_run_id + 1
    finally:
        conn1.close()

    # Simulate backend restart with a fresh SQLite connection
    conn2 = database.get_connection(db_path)
    try:
        still_running = metis_db.get_desk_timer(conn2, now_ms=t0_ms + 10_000 + 600_000)
        assert still_running["status"] == "running"
        assert still_running["duration_sec"] == 2700
        assert still_running["remaining_ms"] == 2100 * 1000
        assert still_running["remaining_formatted"] == "35:00"

        done_timer, nudge = metis_agent.check_and_notify_desk_timer_completion(
            conn2,
            now_ms=t0_ms + 10_000 + 2800 * 1000,
        )
        assert done_timer["status"] == "done"
        assert nudge is not None
        assert nudge["category"] == "timer"
    finally:
        conn2.close()


def test_metis_chef_hopper_and_wayfinder_bucket_tools(metis_client, tmp_path, monkeypatch):
    from app.apps.chef import db as chef_db
    from app.apps.trips import db as trips_db

    core_db, _, _ = metis_client
    c_db = tmp_path / "metis_chef_hopper.db"
    t_db = tmp_path / "metis_trips_bucket.db"
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", c_db)
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", t_db)
    chef_db.init_chef_db(c_db)
    trips_db.init_trips_db(t_db)

    tconn = trips_db.get_trips_connection(t_db)
    try:
        tconn.execute(
            """
            INSERT INTO trip_ideas (title, destination_city, destination_state, target_season, est_days, priority, created_at)
            VALUES ('Kyoto Cherry Blossoms', 'Kyoto', 'JP', 'Spring', 7, 'next', '2026-12-18T00:00:00Z')
            """
        )
        tconn.commit()
    finally:
        tconn.close()

    conn = database.get_connection(core_db)
    try:
        cards: Dict[str, Dict[str, Any]] = {}

        added, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_chef_kitchen",
            {"action": "add_to_hopper", "title": "Steak Frites au Poivre", "use_first": True},
            cards,
        )
        entry_id = added["entry"]["id"]

        hopper_res, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_chef_kitchen",
            {"action": "hopper"},
            cards,
        )
        assert any(h["title"] == "Steak Frites au Poivre" and h["use_first"] for h in hopper_res["active"])

        suite_hopper, _ = metis_agent.execute_metis_tool(
            conn,
            "query_suite_app",
            {"app_id": "chef", "action": "hopper"},
            cards,
        )
        assert any(h["title"] == "Steak Frites au Poivre" for h in suite_hopper["active"])

        cooked, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_chef_kitchen",
            {"action": "mark_hopper_cooked", "entry_id": entry_id},
            cards,
        )
        assert cooked["entry"]["status"] == "cooked"

        bucket_res, _ = metis_agent.execute_metis_tool(
            conn,
            "query_suite_app",
            {"app_id": "wayfinder", "action": "bucket"},
            cards,
        )
        assert bucket_res["bucket_ideas_count"] >= 1
        assert any(b["title"] == "Kyoto Cherry Blossoms" for b in bucket_res["bucket_ideas"])
    finally:
        conn.close()


def test_local_reasoning_effort_and_streaming_tool_turn(monkeypatch):
    from app.core import llm

    assert llm._local_reasoning_effort("LOW") == "none"
    assert llm._local_reasoning_effort("MINIMAL") == "none"
    assert llm._local_reasoning_effort("none") == "none"
    assert llm._local_reasoning_effort(None) is None
    assert llm._local_reasoning_effort("HIGH") is None

    captured_payloads: List[Dict[str, Any]] = []

    class _FakeStreamResp:
        def __init__(self, lines: List[bytes], status_code: int = 200):
            self._lines = lines
            self.status_code = status_code
            self.text = ""
            self.encoding = "utf-8"

        def iter_lines(self, decode_unicode: bool = False):
            for ln in self._lines:
                yield ln

    def _make_fake_post(lines: List[bytes]):
        def _fake_post(url, json=None, timeout=None, stream=False):
            captured_payloads.append(dict(json or {}))
            return _FakeStreamResp(lines)

        return _fake_post

    text_lines = [
        b'data: {"choices":[{"delta":{"content":"<think>hmm</think>Quick "}}]}',
        b'data: {"choices":[{"delta":{"content":"answer."}}]}',
        b"data: [DONE]",
    ]
    monkeypatch.setattr(llm.requests, "post", _make_fake_post(text_lines))
    evs_text = list(
        llm._stream_local_llm_tool_turn(
            "http://127.0.0.1:11434",
            "gemma4:26b",
            contents=[{"role": "user", "parts": [{"text": "hi"}]}],
            function_declarations=[{"name": "ping", "description": "ping", "parameters": {"type": "object", "properties": {}}}],
            thinking_level="LOW",
        )
    )
    assert captured_payloads[-1]["reasoning_effort"] == "none"
    assert captured_payloads[-1]["stream"] is True
    assert "".join(e["text"] for e in evs_text if e["type"] == "delta") == "Quick answer."
    turn_text = next(e for e in evs_text if e["type"] == "turn")
    assert turn_text["function_calls"] == []
    assert turn_text["text"] == "Quick answer."

    tc_lines = [
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_w","arguments":"{\\"city\\":"}}]}}]}',
        b'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"eather","arguments":"\\"Chicago\\"}"}}]}}]}',
        b"data: [DONE]",
    ]
    monkeypatch.setattr(llm.requests, "post", _make_fake_post(tc_lines))
    evs_tc = list(
        llm._stream_local_llm_tool_turn(
            "http://127.0.0.1:11434",
            "gemma4:26b",
            contents=[{"role": "user", "parts": [{"text": "weather"}]}],
            function_declarations=[{"name": "get_weather", "description": "w", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}}}],
            thinking_level="LOW",
        )
    )
    assert not any(e["type"] == "delta" for e in evs_tc)
    turn_tc = next(e for e in evs_tc if e["type"] == "turn")
    assert turn_tc["function_calls"] == [{"name": "get_weather", "args": {"city": "Chicago"}}]


def test_metis_system_instruction_kv_cache_order(metis_client):
    from app.core import metis_agent

    core_db, _, _ = metis_client
    conn = database.get_connection(core_db)
    try:
        prompt = metis_agent.build_metis_system_instruction(
            conn,
            active_context={"active_app": "metis"},
            voice_mode=False,
            reply_style="crisp",
            user_message="quick check",
        )
        assert "LONG-TERM MENTOR MEMORIES (PINNED CORE):" in prompt
        assert "DESK TIMER:" in prompt
        assert prompt.index("LONG-TERM MENTOR MEMORIES (PINNED CORE):") < prompt.index("DESK TIMER:")
    finally:
        conn.close()






