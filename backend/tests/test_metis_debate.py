"""Unit tests for Metis Two-Voice Debate Desk backend service."""

from __future__ import annotations

import json
import sqlite3
import pytest

from app.core import metis_debate


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE stocks (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            sector TEXT,
            industry TEXT,
            is_benchmark INTEGER DEFAULT 0,
            in_watchlist INTEGER DEFAULT 0,
            price REAL,
            change_pct REAL,
            perf_3m REAL,
            week52_low REAL,
            week52_high REAL,
            market_cap REAL,
            pe_fwd REAL,
            peg_fwd REAL,
            price_to_cf REAL,
            eps_growth_fwd REAL,
            composite_score REAL,
            valuation_score REAL,
            growth_score REAL,
            health_score REAL,
            technical_score REAL,
            durability_score REAL,
            signal_tier TEXT,
            beta_24m REAL,
            debt_to_fcf REAL,
            lt_debt_to_cap REAL,
            short_interest REAL,
            rsi_14 REAL,
            model_bear_target REAL,
            model_base_target REAL,
            model_bull_target REAL,
            model_asymmetry_rr REAL,
            cycle_risk_level TEXT,
            yield_ttm REAL,
            yield_fwd REAL,
            payout_ratio REAL,
            next_earnings_date TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE portfolio_holdings (
            symbol TEXT PRIMARY KEY,
            shares REAL,
            avg_cost REAL,
            stop_loss REAL,
            price_target REAL,
            target_weight_pct REAL,
            sleeve TEXT,
            notes TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE sitroom_sitrep_cache (
            theater TEXT PRIMARY KEY,
            payload_json TEXT,
            generated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE sitroom_snapshot_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT INTO stocks (symbol, name, sector, price, change_pct, composite_score, signal_tier, in_watchlist)
        VALUES ('NVDA', 'NVIDIA Corp', 'Tech', 142.5, 2.1, 88.0, 'Buy', 1),
               ('HELDX', 'Secret Held Co', 'Health', 55.0, -0.5, 70.0, 'Hold', 0)
        """
    )
    conn.execute(
        """
        INSERT INTO portfolio_holdings (symbol, shares, avg_cost, price_target, notes)
        VALUES ('HELDX', 100, 48.0, 80.0, 'Private thesis note')
        """
    )
    conn.execute(
        """
        INSERT INTO sitroom_sitrep_cache (theater, payload_json, generated_at)
        VALUES ('iran_me', ?, '2026-12-28T00:00:00+00:00')
        """,
        (
            json.dumps(
                {
                    "theater": "iran_me",
                    "theater_name": "Iran & Middle East",
                    "headline": "Shipping lane tensions remain elevated",
                    "threat_level": "elevated",
                    "executive_summary": "Maritime insurance rates edged higher overnight.",
                    "key_developments": ["Naval patrols expanded"],
                }
            ),
        ),
    )
    conn.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES ('polymarket_markets', ?, '2026-12-28T00:00:00+00:00')
        """,
        (
            json.dumps(
                [
                    {
                        "theater": "iran_me",
                        "question": "Strait disruption before Q2?",
                        "yes_prob": 28,
                        "change_24h_pts": 4,
                    }
                ]
            ),
        ),
    )
    return conn


def test_list_foils_and_default_matching():
    foils = metis_debate.list_debate_foils()
    ids = [f["id"] for f in foils]
    assert ids == ["contrarian", "realist", "futurist"]
    assert all(f["avatar_url"].startswith("/metis/debate-") for f in foils)
    assert all(f["kokoro_voice"] and f["orpheus_voice"] for f in foils)

    assert metis_debate.choose_default_foil("stock", "NVDA valuation") == "contrarian"
    assert metis_debate.choose_default_foil("briefcase", "Iran maritime risk") == "realist"
    assert metis_debate.choose_default_foil("open", "Taiwan deterrence and tariffs") == "realist"
    assert metis_debate.choose_default_foil("open", "Will local open-weight AI models win?") == "futurist"
    assert metis_debate.choose_default_foil("open", "Should cities ban cars downtown?") == "contrarian"


def test_launchers_and_context_respect_alpha_lock(monkeypatch):
    conn = _make_conn()

    monkeypatch.setattr(metis_debate, "is_alpha_unlocked_in_context", lambda: False)
    locked = metis_debate.get_debate_launchers(conn)
    assert locked["alpha_unlocked"] is False
    assert all(not s["is_holding"] for s in locked["stocks"])
    assert len(locked["theaters"]) == 1
    assert locked["theaters"][0]["theater"] == "iran_me"

    ctx_locked = metis_debate.gather_debate_context(
        conn, mode="stock", topic="HELDX debate", symbol="HELDX"
    )
    assert "Private thesis note" not in ctx_locked["context_summary"]
    assert "shares=100" not in ctx_locked["context_summary"]

    monkeypatch.setattr(metis_debate, "is_alpha_unlocked_in_context", lambda: True)
    unlocked = metis_debate.get_debate_launchers(conn)
    assert unlocked["alpha_unlocked"] is True
    assert any(s["symbol"] == "HELDX" and s["is_holding"] for s in unlocked["stocks"])

    ctx_unlocked = metis_debate.gather_debate_context(
        conn, mode="stock", topic="HELDX debate", symbol="HELDX"
    )
    assert "Private thesis note" in ctx_unlocked["context_summary"]
    assert "shares=100" in ctx_unlocked["context_summary"]

    ctx_brief = metis_debate.gather_debate_context(
        conn, mode="briefcase", topic="Iran shipping", theater="iran_me"
    )
    assert "Iran & Middle East" in ctx_brief["context_summary"]
    assert "Strait disruption before Q2?" in ctx_brief["context_summary"]
    conn.close()


def test_start_continue_verdict_flow(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_debate, "is_alpha_unlocked_in_context", lambda: False)

    calls = []

    def fake_llm(_conn, prompt, temperature=0.5):
        calls.append(prompt)
        if "opening 4-turn clash" in prompt:
            return (
                {
                    "title": "NVDA Valuation Clash",
                    "metis_stance": "Bull Case",
                    "opponent_stance": "Bear Case",
                    "turns": [
                        {"speaker": "metis", "text": "**Growth** compounds faster than skeptics price.", "key_point": "Durable compute moat."},
                        {"speaker": "opponent", "text": "Multiples assume perfection forever.", "key_point": "Priced for perfection."},
                        {"speaker": "metis", "text": "Software lock-in cushions margin cycles.", "key_point": "CUDA switching costs."},
                        {"speaker": "opponent", "text": "Custom silicon trims those margins over time.", "key_point": "Hyperscaler competition."},
                    ],
                },
                "mock:gemini",
            )
        if "continuing a live two-voice audio debate" in prompt:
            return (
                {
                    "turns": [
                        {"speaker": "metis", "text": "Gross margins still sit near cycle highs.", "key_point": "Margin resilience."},
                        {"speaker": "opponent", "text": "High margins invite relentless capex.", "key_point": "Capex attracts rivals."},
                    ]
                },
                "mock:gemini",
            )
        return (
            {
                "turns": [
                    {"speaker": "metis", "text": "Bet on demand durability with discipline.", "key_point": "Hold with sizing rules."},
                    {"speaker": "opponent", "text": "Demand durability never excuses overpaying.", "key_point": "Wait for margin of safety."},
                ],
                "verdict": {
                    "headline": "A moat-versus-multiple debate.",
                    "metis_takeaway": "Ecosystem lock-in drives earnings.",
                    "opponent_takeaway": "Capex cycles always test peak multiples.",
                    "key_watchpoint": "Next quarter hyperscaler capex guidance.",
                },
            },
            "mock:local",
        )

    monkeypatch.setattr(metis_debate, "_call_debate_llm_json", fake_llm)

    started = metis_debate.start_debate(conn, mode="stock", symbol="NVDA")
    assert started["foil"]["id"] == "contrarian"
    assert [t["speaker"] for t in started["turns"]] == ["metis", "opponent", "metis", "opponent"]
    assert "**" not in started["turns"][0]["text"]
    assert started["model_used"] == "mock:gemini"

    cont = metis_debate.continue_debate(
        conn,
        topic=started["topic"],
        mode="stock",
        foil_id="contrarian",
        metis_stance=started["metis_stance"],
        opponent_stance=started["opponent_stance"],
        context_summary=started["context_summary"],
        history=started["turns"],
        user_steer="Push on gross margins",
    )
    assert [t["speaker"] for t in cont["turns"]] == ["metis", "opponent"]
    assert cont["turns"][0]["turn_index"] == 4
    assert "Push on gross margins" in calls[1]

    closed = metis_debate.verdict_debate(
        conn,
        topic=started["topic"],
        mode="stock",
        foil_id="contrarian",
        metis_stance=started["metis_stance"],
        opponent_stance=started["opponent_stance"],
        context_summary=started["context_summary"],
        history=started["turns"] + cont["turns"],
    )
    assert [t["speaker"] for t in closed["turns"]] == ["metis", "opponent"]
    assert closed["verdict"]["key_watchpoint"] == "Next quarter hyperscaler capex guidance."
    assert closed["model_used"] == "mock:local"
    conn.close()


def test_call_debate_llm_falls_back_to_local(monkeypatch):
    conn = _make_conn()
    monkeypatch.setattr(metis_debate, "resolve_gemini_api_key", lambda _c: "fake-key")

    def boom(*_args, **_kwargs):
        raise RuntimeError("cloud unavailable")

    monkeypatch.setattr(metis_debate, "call_gemini_json", boom)
    monkeypatch.setattr(
        metis_debate,
        "call_local_loaded_json",
        lambda _c, _p, temperature=0.5, timeout=90: ({"turns": []}, "local:gemma4:26b"),
    )
    parsed, used = metis_debate._call_debate_llm_json(conn, "test prompt")
    assert parsed == {"turns": []}
    assert used == "local:gemma4:26b"
    conn.close()


def test_saved_debates_crud_and_verdict_actions(monkeypatch):
    conn = _make_conn()
    metis_debate.init_metis_debate_schema(conn)

    sample_turns = [
        {"id": "t-1", "turn_index": 0, "speaker": "metis", "speaker_name": "Metis", "text": "Bull thesis holds.", "key_point": "Moat intact"},
        {"id": "t-2", "turn_index": 1, "speaker": "opponent", "speaker_name": "The Contrarian", "text": "Price reflects it.", "key_point": "Rich multiple"},
    ]
    saved = metis_debate.save_debate(
        conn,
        title="S&P <Leaders> & NVDA",
        mode="stock",
        topic="Bull vs Bear NVDA",
        symbol="NVDA",
        foil_id="contrarian",
        metis_stance="Bull Case",
        opponent_stance="Bear Case",
        turns=sample_turns,
        sources=["Alpha Screener (NVDA)"],
        model_used="gemini",
    )
    assert saved["id"] > 0
    assert saved["turn_count"] == 2
    assert saved["has_verdict"] is False
    assert saved["memory_saved"] is False
    assert saved["telegram_sent"] is False

    # In-place update with verdict
    verdict = {
        "headline": "Moat vs multiple <tight> & cyclical.",
        "metis_takeaway": "AI demand stays durable.",
        "opponent_takeaway": "Capex cycles always normalize.",
        "key_watchpoint": "Hyperscaler guidance next quarter.",
    }
    updated = metis_debate.save_debate(
        conn,
        debate_id=saved["id"],
        title="S&P <Leaders> & NVDA",
        mode="stock",
        topic="Bull vs Bear NVDA",
        symbol="NVDA",
        foil_id="contrarian",
        metis_stance="Bull Case",
        opponent_stance="Bear Case",
        turns=sample_turns + [{"id": "t-3", "turn_index": 2, "speaker": "metis", "speaker_name": "Metis", "text": "Closing.", "key_point": "Hold"}],
        verdict=verdict,
        sources=["Alpha Screener (NVDA)"],
        model_used="gemini",
    )
    assert updated["id"] == saved["id"]
    assert updated["turn_count"] == 3
    assert updated["has_verdict"] is True

    items = metis_debate.list_saved_debates(conn)
    assert len(items) == 1
    assert items[0]["id"] == saved["id"]
    assert "turns" not in items[0]

    fetched = metis_debate.get_saved_debate(conn, saved["id"])
    assert fetched is not None and len(fetched["turns"]) == 3

    # Save verdict to memory
    from app.core import metis_db

    captured_mem = {}

    def fake_create_memory(_conn, **kwargs):
        captured_mem.update(kwargs)
        return {"id": 42, **kwargs}

    monkeypatch.setattr(metis_db, "create_memory", fake_create_memory)
    mem_res = metis_debate.save_verdict_to_memory(
        conn,
        debate_id=saved["id"],
        title="S&P <Leaders> & NVDA",
        topic="Bull vs Bear NVDA",
        mode="stock",
        foil_name="The Contrarian",
        verdict=verdict,
    )
    assert mem_res["ok"] is True
    assert captured_mem["category"] == "investing_rule"
    assert "Hyperscaler guidance" in captured_mem["content"]
    assert metis_debate.get_saved_debate(conn, saved["id"])["memory_saved"] is True

    # Send verdict to Telegram (HTML escaped)
    from app.core import metis_telegram

    captured_tg = {}

    def fake_push(_conn, text, **kwargs):
        captured_tg["text"] = text
        captured_tg["kwargs"] = kwargs
        return {"ok": True}

    monkeypatch.setattr(metis_telegram, "send_telegram_push", fake_push)
    tg_res = metis_debate.send_verdict_to_telegram(
        conn,
        debate_id=saved["id"],
        title="S&P <Leaders> & NVDA",
        topic="Bull vs Bear NVDA",
        foil_name="The Contrarian",
        metis_stance="Bull Case",
        opponent_stance="Bear Case",
        verdict=verdict,
    )
    assert tg_res["ok"] is True
    assert "S&amp;P &lt;Leaders&gt; &amp; NVDA" in captured_tg["text"]
    assert "&lt;tight&gt;" in captured_tg["text"]
    assert captured_tg["kwargs"]["parse_mode"] == "HTML"
    assert metis_debate.get_saved_debate(conn, saved["id"])["telegram_sent"] is True

    # Delete
    assert metis_debate.delete_saved_debate(conn, saved["id"]) is True
    assert metis_debate.get_saved_debate(conn, saved["id"]) is None
    assert metis_debate.delete_saved_debate(conn, saved["id"]) is False
    conn.close()
