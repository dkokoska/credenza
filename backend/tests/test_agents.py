import json
import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import agent_runtime, database, live_router


@pytest.fixture
def agents_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_agents_core.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    database.init_db(core_db)
    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": "fake-agent-key"})
    # Seed one sample stock for Stock Scavenger tests
    conn.execute(
        """
        INSERT OR REPLACE INTO stocks (
            symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
            price, change_pct, composite_score, valuation_score, growth_score,
            health_score, technical_score, signal_tier, pe_fwd, peg_fwd, rsi_14,
            model_base_target, model_asymmetry_rr, durability_score
        ) VALUES ('MSFT', 'MSFT', 'Microsoft Corp', 'Technology', 'Software', 0, 1,
                  420.0, 1.2, 82.5, 72.0, 88.0, 91.0, 79.0, 'Buy', 31.0, 2.1, 56.0,
                  485.0, 2.4, 92)
        """
    )
    conn.commit()
    conn.close()
    return core_db, TestClient(main.app)


def test_standard_agents_meta_for_all_4_apps(agents_client):
    _, client = agents_client

    for app_id in ("stocks", "baseball", "sitroom", "watchroom"):
        r = client.get(f"/api/agents/{app_id}/meta")
        assert r.status_code == 200
        data = r.json()
        assert data["app_id"] == app_id
        assert len(data["sample_prompts"]) == 6
        assert len(data["tools"]) >= 5

    assert client.get("/api/agents/unknown_app/meta").status_code == 404


def test_stocks_and_watchroom_mutating_agent_workflows(agents_client, monkeypatch):
    _, client = agents_client

    # 1. Stocks: inspect MSFT -> stage_stock_in_prebuy (mutating) -> summary
    st_turns = {"n": 0}

    def fake_stocks_turn(api_key, contents, function_declarations, **kwargs):
        st_turns["n"] += 1
        if st_turns["n"] == 1:
            return {
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "inspect_stock_detail", "args": {"symbol": "MSFT"}}}],
                },
                "function_calls": [{"name": "inspect_stock_detail", "args": {"symbol": "MSFT"}}],
                "text": "",
            }
        if st_turns["n"] == 2:
            return {
                "content": {
                    "role": "model",
                    "parts": [
                        {
                            "functionCall": {
                                "name": "stage_stock_in_prebuy",
                                "args": {
                                    "symbol": "MSFT",
                                    "stage": "ready",
                                    "target_entry": 410.0,
                                    "stop_loss": 385.0,
                                    "price_target": 485.0,
                                },
                            }
                        }
                    ],
                },
                "function_calls": [
                    {
                        "name": "stage_stock_in_prebuy",
                        "args": {
                            "symbol": "MSFT",
                            "stage": "ready",
                            "target_entry": 410.0,
                            "stop_loss": 385.0,
                            "price_target": 485.0,
                        },
                    }
                ],
                "text": "",
            }
        return {
            "content": {"role": "model", "parts": [{"text": "Inspected MSFT and staged it in Pre-Buy at $410."}]},
            "function_calls": [],
            "text": "Inspected MSFT and staged it in Pre-Buy at $410.",
        }

    monkeypatch.setattr(agent_runtime, "call_gemini_tool_turn", fake_stocks_turn)
    st_res = client.post("/api/agents/stocks/chat", json={"message": "Inspect MSFT and stage in Pre-Buy."})
    assert st_res.status_code == 200
    st_body = st_res.json()
    assert st_body["mutated"] is True
    assert len(st_body["message"]["tool_steps"]) == 2
    assert any(c["action_hash"] == "#/prebuy" for c in st_body["message"]["cards"])

    # Verify thread list, detail & delete for stocks
    tid = st_body["thread"]["id"]
    assert len(client.get("/api/agents/stocks/threads").json()) == 1
    assert len(client.get(f"/api/agents/stocks/threads/{tid}").json()["messages"]) == 2
    assert client.delete(f"/api/agents/stocks/threads/{tid}").status_code == 200
    assert client.get(f"/api/agents/stocks/threads/{tid}").status_code == 404

    # 2. WatchRoom: add_title_to_queue (mutating)
    wr_turns = {"n": 0}

    def fake_wr_turn(api_key, contents, function_declarations, **kwargs):
        wr_turns["n"] += 1
        if wr_turns["n"] == 1:
            return {
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "add_title_to_queue", "args": {"title": "Severance", "media_type": "tv", "status": "want"}}}],
                },
                "function_calls": [{"name": "add_title_to_queue", "args": {"title": "Severance", "media_type": "tv", "status": "want"}}],
                "text": "",
            }
        return {
            "content": {"role": "model", "parts": [{"text": "Added Severance to your WatchRoom queue."}]},
            "function_calls": [],
            "text": "Added Severance to your WatchRoom queue.",
        }

    monkeypatch.setattr(agent_runtime, "call_gemini_tool_turn", fake_wr_turn)
    wr_res = client.post("/api/agents/watchroom/chat", json={"message": "Queue Severance."})
    assert wr_res.status_code == 200
    assert wr_res.json()["mutated"] is True
    assert wr_res.json()["message"]["cards"][0]["action_hash"] == "#/watchroom/queue"


def test_baseball_sitroom_and_core_live_save(agents_client, monkeypatch):
    _, client = agents_client

    for app_id, tool_name, tool_args, reply in [
        ("baseball", "get_consensus_summary", {}, "Consensus loaded."),
        ("sitroom", "get_watch_rules_and_metrics", {}, "SitRoom rules reviewed."),
    ]:
        state = {"n": 0}

        def fake_turn(api_key, contents, function_declarations, _t=tool_name, _a=tool_args, _r=reply, _s=state, **kwargs):
            _s["n"] += 1
            if _s["n"] == 1:
                return {
                    "content": {"role": "model", "parts": [{"functionCall": {"name": _t, "args": _a}}]},
                    "function_calls": [{"name": _t, "args": _a}],
                    "text": "",
                }
            return {
                "content": {"role": "model", "parts": [{"text": _r}]},
                "function_calls": [],
                "text": _r,
            }

        monkeypatch.setattr(agent_runtime, "call_gemini_tool_turn", fake_turn)
        res = client.post(f"/api/agents/{app_id}/chat", json={"message": f"Run {tool_name}"})
        assert res.status_code == 200
        assert res.json()["message"]["tool_steps"][0]["status"] == "ok"
        assert res.json()["message"]["content"] == reply

    # Verify Live Voice save-transcript works for core standardized agent apps
    save_res = client.post(
        "/api/live/save-transcript",
        json={
            "app": "stocks",
            "model": "gemini-4-live",
            "turns": [
                {"role": "user", "text": "Check MSFT setup"},
                {"role": "assistant", "text": "MSFT scores 82.5 with strong durability."},
            ],
            "tool_steps": [{"tool": "inspect_stock_detail", "status": "ok", "summary": "Inspected MSFT", "duration_ms": 5.0}],
            "cards": [{"id": "stk-msft", "title": "MSFT", "action_hash": "#/stock/MSFT"}],
        },
    )
    assert save_res.status_code == 200
    saved = save_res.json()
    thread_det = client.get(f"/api/agents/stocks/threads/{saved['thread_id']}").json()
    assert len(thread_det["messages"]) == 2
    assert thread_det["messages"][1]["cards"][0]["action_hash"] == "#/stock/MSFT"


def test_modular_agent_toolkits_reexports():
    from app.core import agent_toolkits, toolkits

    attrs = (
        "CHEF_TOOLS",
        "CHEF_PROMPTS",
        "_exec_chef_tool",
        "GAMES_TOOLS",
        "GAMES_PROMPTS",
        "_exec_games_tool",
        "PHOTOS_TOOLS",
        "PHOTOS_PROMPTS",
        "_exec_photos_tool",
        "SIDEQUEST_TOOLS",
        "SIDEQUEST_PROMPTS",
        "_exec_sidequest_tool",
        "WATCHROOM_TOOLS",
        "WATCHROOM_PROMPTS",
        "_exec_watchroom_tool",
    )

    for attr in attrs:
        assert getattr(agent_toolkits, attr) is getattr(toolkits, attr)
