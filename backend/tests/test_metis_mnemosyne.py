"""Unit tests for The Mnemosyne Engine (Episodes, 6 PM Closeout, Async Handoffs & Grounded Dreaming)."""

from __future__ import annotations

import sqlite3
from unittest.mock import patch

from app.core import database
from app.core.metis_agent import build_metis_system_instruction
from app.core.metis_db import (
    create_memory,
    create_task,
    get_metis_config,
    init_metis_schema,
    list_memory_history,
    update_memory,
)
from app.core.metis_mnemosyne import (
    build_morning_huddle,
    build_resume_digest,
    create_decision,
    create_handoff,
    emit_due_decision_nudges,
    evaluate_playbook_pushback,
    execute_handoff,
    format_due_decisions_for_prompt,
    format_recent_episodes_for_prompt,
    get_handoff,
    get_mnemosyne_overview,
    list_activity_events,
    list_decisions,
    list_dreams,
    list_episodes,
    record_activity,
    resolve_decision,
    run_evening_closeout,
    run_metis_dream,
)
from app.core.metis_rituals import parse_ritual_intent


def _make_temp_db(tmp_path):
    db_path = tmp_path / "mnemosyne_test.db"
    database.init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    init_metis_schema(conn)
    return conn, str(db_path)


def test_mnemosyne_tables_and_defaults(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "metis_episodes" in tables
        assert "metis_handoffs" in tables
        assert "metis_dreams" in tables

        cfg = get_metis_config(conn)
        assert cfg["closeout_telegram_enabled"] is False
        assert cfg["dreaming_enabled"] is True
    finally:
        conn.close()


def test_evening_closeout_llm_and_prompt_injection(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        create_task(conn, title="Review NVDA multiples")
        fake_llm = (
            {
                "title": "Focused Semi Audit",
                "narrative": "Reviewed semiconductor valuations and staged a 6 PM pair.",
                "highlights": ["Audited NVDA", "Paired +AVGO / -INTC"],
                "carry_forward": ["Review NVDA multiples"],
            },
            "gemma4:26b",
        )
        with patch("app.core.metis_mnemosyne.call_local_loaded_json", return_value=fake_llm), patch(
            "app.core.metis_mnemosyne.consolidate_metis_memories",
            return_value={"ok": True, "summary": "ok"},
        ):
            res = run_evening_closeout(
                conn,
                force=True,
                pick_session={
                    "trade_date": "2027-01-01",
                    "rising_star_symbol": "AVGO",
                    "floundering_symbol": "INTC",
                    "journal_entry": "Momentum divergence.",
                },
            )
        assert res["ok"] is True
        ep = res["episode"]
        assert ep["title"] == "Focused Semi Audit"
        assert ep["pick_summary"]["rising_star"] == "AVGO"
        assert ep["delivered_telegram"] is False

        # Idempotent skip when force=False
        res2 = run_evening_closeout(conn, force=False)
        assert res2["skipped"] is True

        # Rolling 7-day prompt injection
        ep_txt = format_recent_episodes_for_prompt(conn, days=7)
        assert "Focused Semi Audit" in ep_txt
        assert "Review NVDA multiples" in ep_txt

        sys_prompt = build_metis_system_instruction(conn)
        assert "RECENT DAILY EPISODES (LAST 7 DAYS — MNEMOSYNE):" in sys_prompt
        assert "Focused Semi Audit" in sys_prompt
    finally:
        conn.close()


def test_evening_closeout_deterministic_fallback(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        with patch(
            "app.core.metis_mnemosyne.call_local_loaded_json",
            side_effect=RuntimeError("offline"),
        ), patch(
            "app.core.metis_mnemosyne.consolidate_metis_memories",
            return_value={"ok": True, "summary": ""},
        ):
            res = run_evening_closeout(
                conn,
                force=True,
                pick_session={"rising_star_symbol": "MSFT", "floundering_symbol": "IBM"},
            )
        assert res["ok"] is True
        assert res["episode"]["source_model"] == "deterministic"
        assert "+MSFT / -IBM" in res["episode"]["narrative"]
        assert len(list_episodes(conn)) == 1
    finally:
        conn.close()


def test_async_handoff_lifecycle_and_rituals(tmp_path):
    conn, db_path = _make_temp_db(tmp_path)
    try:
        # Ritual parsing
        i_local = parse_ritual_intent("/handoff Compare NVDA vs AVGO")
        assert i_local == {"ritual": "handoff", "prompt": "Compare NVDA vs AVGO", "engine": "local"}
        i_gem = parse_ritual_intent("/handoff Deep dive on tariffs --gemini")
        assert i_gem == {"ritual": "handoff", "prompt": "Deep dive on tariffs", "engine": "gemini"}
        i_nat = parse_ritual_intent("Metis, go look into copper miners using gemini.")
        assert i_nat == {"ritual": "handoff", "prompt": "copper miners", "engine": "gemini"}
        assert parse_ritual_intent("/dream") == {"ritual": "dream"}
        assert parse_ritual_intent("/closeout") == {"ritual": "closeout"}

        ho = create_handoff(
            conn,
            prompt="Check Q1 capex drivers",
            engine="local",
            auto_start=False,
        )
        assert ho["status"] == "queued"

        fake_memo = (
            {
                "title": "Q1 CapEx Brief",
                "summary": "Hyperscaler spend stays elevated.",
                "memo_markdown": "## Key Findings\n- Spend remains robust.",
                "suggested_actions": ["Re-check AVGO backlog"],
            },
            "gemma4:26b",
        )
        with patch("app.core.metis_mnemosyne.call_local_loaded_json", return_value=fake_memo), patch(
            "app.core.metis_mnemosyne.requests.post", side_effect=RuntimeError("no scraper")
        ):
            out = execute_handoff(ho["id"], db_path=db_path)

        assert out["ok"] is True
        done = get_handoff(conn, ho["id"])
        assert done is not None
        assert done["status"] == "done"
        assert done["title"] == "Q1 CapEx Brief"
        assert done["suggested_actions"] == ["Re-check AVGO backlog"]
    finally:
        conn.close()


def test_grounded_dream_llm_and_fallback(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        create_memory(conn, category="investing_rule", title="Max Position Cap", content="Cap positions at 10%.")
        create_memory(conn, category="project", title="Atlas Homelab", content="Keep 4090 under 24 GB VRAM.")

        fake_dream = (
            {
                "title": "Constraints & Headroom",
                "connections": [
                    {
                        "title": "Position Caps × VRAM Budgets",
                        "insight": "Both enforce hard buffers before crunch time.",
                        "angle": "Where else are you running without slack?",
                        "source_indices": [1, 2],
                        "debate_topic": "Hard caps vs flexible buffers",
                        "handoff_prompt": "Audit my buffer rules across Alpha and Atlas.",
                    }
                ],
            },
            "gemma4:26b",
        )
        with patch("app.core.metis_mnemosyne.call_local_loaded_json", return_value=fake_dream):
            res = run_metis_dream(conn, force=True, temperature=1.05)

        assert res["ok"] is True
        dream = res["dream"]
        assert dream["title"] == "Constraints & Headroom"
        assert len(dream["connections"]) == 1
        assert len(dream["connections"][0]["sources"]) == 2

        # Fallback path
        with patch("app.core.metis_mnemosyne.call_local_loaded_json", side_effect=RuntimeError("offline")):
            res2 = run_metis_dream(conn, force=True)
        assert res2["ok"] is True
        assert res2["dream"]["model_used"] == "deterministic"
        assert len(list_dreams(conn)) == 2

        ov = get_mnemosyne_overview(conn)
        assert "episodes" in ov and "handoffs" in ov and "dreams" in ov
    finally:
        conn.close()


def test_decisions_lifecycle_and_activity_pulse(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        # Ritual parsing for /decide and /resume
        assert parse_ritual_intent("/decide Wait for NVDA under 135 in 7d") == {
            "ritual": "decide",
            "title": "Wait for NVDA under 135",
            "review_days": 7,
        }
        assert parse_ritual_intent("Metis, log decision: trim XOM above 130 in 30 days.") == {
            "ritual": "decide",
            "title": "trim XOM above 130",
            "review_days": 30,
        }
        assert parse_ritual_intent("/resume") == {"ritual": "resume"}
        assert parse_ritual_intent("pick up where I left off") == {"ritual": "resume"}

        # Create decision with entry price snapshot & dedup_key upsert
        with patch("app.core.metis_mnemosyne._lookup_live_stock_prices", return_value={"NVDA": 140.0}):
            d1 = create_decision(
                conn,
                title="Staged NVDA @ $135",
                source="prebuy",
                symbol="NVDA",
                target_price=135.0,
                review_at="2020-01-01",
                dedup_key="prebuy:NVDA:today",
            )
            d1_dup = create_decision(
                conn,
                title="Staged NVDA @ $132",
                source="prebuy",
                symbol="NVDA",
                target_price=132.0,
                review_at="2020-01-01",
                dedup_key="prebuy:NVDA:today",
            )
        assert d1["id"] == d1_dup["id"]
        assert d1_dup["entry_price"] == 140.0
        assert d1_dup["target_price"] == 132.0

        # Live delta & due detection
        with patch("app.core.metis_mnemosyne._lookup_live_stock_prices", return_value={"NVDA": 126.0}):
            items = list_decisions(conn, status="open")
            assert len(items) == 1
            assert items[0]["is_due"] is True
            assert items[0]["price_delta_pct"] == -10.0
            prompt_txt = format_due_decisions_for_prompt(conn)
            assert "DUE" in prompt_txt and "-10.0%" in prompt_txt
            assert emit_due_decision_nudges(conn) == 1

        # Snooze & resolve
        snoozed = resolve_decision(conn, d1["id"], snooze_days=14)
        assert snoozed is not None and snoozed["is_due"] is False
        done = resolve_decision(conn, d1["id"], status="played_out", outcome_note="Filled on dip")
        assert done is not None and done["status"] == "played_out"

        # Activity dedupe + resume digest
        ev1 = record_activity(conn, app_id="stocks", kind="view", title="Viewed NVDA", symbol="NVDA", action_hash="#/stock/NVDA")
        ev2 = record_activity(conn, app_id="stocks", kind="view", title="Viewed NVDA", symbol="NVDA", action_hash="#/stock/NVDA")
        assert ev1 is not None and ev2 is None
        events = list_activity_events(conn, hours=48, limit=10)
        assert len(events) >= 1

        with patch("app.core.metis_mnemosyne.fetch_cross_suite_live_pulse", return_value={
            "atlas": {"online": True, "scraper_online": True, "adguard_online": True, "adguard_protection": True},
            "cogworks": {"online": True, "due_total": 12, "streak_days": 3, "mastery_pct": 50},
            "dude_page": {"online": True, "live_count": 1, "upcoming_count": 4},
        }):
            digest = build_resume_digest(conn)
        assert "Where you left off" in digest["summary_markdown"]
        assert "CogWorks: 12 cards due" in digest["summary_markdown"]
    finally:
        conn.close()


def test_playbook_pushback_and_morning_huddle(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        # Ritual parsing
        assert parse_ritual_intent("/challenge Should I sell GOOG?") == {
            "ritual": "challenge",
            "text": "Should I sell GOOG?",
        }
        assert parse_ritual_intent("Metis, push back on buying NVDA here.") == {
            "ritual": "challenge",
            "text": "buying NVDA here",
        }
        assert parse_ritual_intent("/huddle") == {"ritual": "huddle"}
        assert parse_ritual_intent("morning huddle") == {"ritual": "huddle"}

        # Seed saved rules + fake Alpha rows
        create_memory(
            conn,
            category="investing_rule",
            title="Core Compounders (GOOG/AMZN)",
            content="Treats GOOG and AMZN as long-term core 'never sell' compounders.",
        )
        create_memory(
            conn,
            category="investing_rule",
            title="Foreign Stock Exclusion (Antechamber)",
            content="User will not add foreign stocks to the antechamber.",
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS stocks (symbol TEXT PRIMARY KEY, name TEXT, price REAL, change_pct REAL, composite_score REAL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS prebuy_items (symbol TEXT PRIMARY KEY, stage TEXT, target_entry REAL, stop_loss REAL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS portfolio_holdings (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, shares REAL, avg_cost REAL, sleeve TEXT)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS stock_company_profiles (symbol TEXT PRIMARY KEY, profile_json TEXT, updated_at TEXT)"
        )
        conn.execute(
            "INSERT INTO stocks (symbol, name, price, change_pct, composite_score) VALUES ('GOOG', 'Alphabet', 190.0, 0.025, 84.0)"
        )
        conn.execute(
            "INSERT INTO stocks (symbol, name, price, change_pct, composite_score) VALUES ('ASML', 'ASML Holding', 720.0, -0.01, 80.0)"
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, notes, added_at, updated_at, tranches_filled, sleeve) VALUES ('GOOG', 'pullback', 170.0, 160.0, '', '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z', 0, 'core')"
        )
        conn.execute(
            "INSERT INTO stock_company_profiles (symbol, profile_json, updated_at) VALUES ('ASML', '{\"country\": \"Netherlands\"}', '')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at, sleeve) VALUES ('GOOG', 100, 150.0, '', '2027-01-01T00:00:00Z', 'core')"
        )
        conn.commit()

        from contextlib import contextmanager

        @contextmanager
        def _fake_alpha_conn(_c=None):
            yield conn

        with patch("app.apps.stocks.db.alpha_conn_for", side_effect=_fake_alpha_conn):
            # Open decision card on GOOG
            create_decision(
                conn,
                title="Hold GOOG through earnings",
                symbol="GOOG",
                review_at="2020-01-01",
                source="manual",
            )

            # Pushback: selling a never-sell core holding + open decision
            res_sell = evaluate_playbook_pushback(conn, "Should I sell GOOG right now?")
            assert res_sell["triggered"] is True
            titles = [f["rule_title"] for f in res_sell["flags"]]
            assert "Core Compounders (GOOG/AMZN)" in titles
            assert "Open Decision Card" in titles

            # Pushback: chasing above staged entry
            res_buy = evaluate_playbook_pushback(conn, "Thinking about buying GOOG here")
            assert any(f["rule_title"] == "Buy-Zone Discipline" for f in res_buy["flags"])

            # Pushback: staging a foreign stock
            res_for = evaluate_playbook_pushback(conn, "Stage ASML in the antechamber")
            assert any("Foreign Stock Exclusion" in f["rule_title"] for f in res_for["flags"])

            # Prompt injection contains pushback block
            sys_prompt = build_metis_system_instruction(conn, user_message="Should I sell GOOG?")
            assert "PLAYBOOK PUSHBACK — CHALLENGE WITH RECEIPTS:" in sys_prompt

            # Morning Huddle assembly
            create_task(conn, title="Review earnings deck", priority=1)
            with patch("app.core.metis_mnemosyne.fetch_cross_suite_live_pulse", return_value={
                "atlas": {"online": True, "scraper_online": True, "adguard_online": True, "adguard_protection": True},
                "cogworks": {"online": True, "due_total": 5, "streak_days": 2, "mastery_pct": 60},
                "dude_page": {"online": True, "live_count": 0, "upcoming_count": 3},
            }):
                huddle = build_morning_huddle(conn)
            assert len(huddle["bullets"]) >= 2
            assert huddle["spoken_script"]
            assert "Hold GOOG through earnings" in huddle["summary_markdown"]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Mnemosyne v2 Unit Tests
# ---------------------------------------------------------------------------

def test_bitemporal_memory_history(tmp_path):
    conn, _ = _make_temp_db(tmp_path)
    try:
        m = create_memory(
            conn,
            category="investing_rule",
            title="Cash Buffer",
            content="Hold at least 10% cash.",
        )
        mid = m["id"]
        assert m["valid_from"]
        assert m["valid_to"] is None

        # Non-content change (importance only) should NOT create a superseded snapshot
        update_memory(conn, mid, importance=5)
        hist0 = list_memory_history(conn, mid)
        assert len(hist0) == 1

        # Content change archives old version bi-temporally and preserves active id
        updated = update_memory(conn, mid, content="Hold at least 15% cash during earnings.")
        assert updated["id"] == mid
        assert updated["status"] == "active"

        hist = list_memory_history(conn, mid)
        assert len(hist) == 2
        assert hist[0]["status"] == "active"
        assert "15%" in hist[0]["content"]
        assert hist[1]["status"] == "superseded"
        assert "10%" in hist[1]["content"]
        assert hist[1]["valid_to"] is not None
        assert hist[1]["superseded_by_id"] == mid
    finally:
        conn.close()


def test_semantic_vectors_links_and_disable_fallback(tmp_path, monkeypatch):
    import numpy as np
    from app.core.metis_semantic import (
        find_distant_memory_pairs,
        get_semantic_status,
        rebuild_memory_links,
        reindex_all_memories,
        semantic_search_memories,
    )

    conn, _ = _make_temp_db(tmp_path)
    try:
        # Clear seeded starter memories so vector list matches active rows exactly
        conn.execute("DELETE FROM metis_memories")
        conn.commit()
        m1 = create_memory(conn, category="investing_rule", title="Max Cap", content="Cap positions at 10%.")
        m2 = create_memory(conn, category="project", title="GPU Headroom", content="Cap VRAM usage under 24 GB.")
        m3 = create_memory(conn, category="note", title="Grocery", content="Buy eggs and milk.")

        # Disabled kill-switch fallback
        monkeypatch.setenv("METIS_DISABLE_EMBEDDINGS", "1")
        status_off = get_semantic_status(conn)
        assert status_off["available"] is False
        res_off = reindex_all_memories(conn)
        assert res_off["ok"] is False
        assert semantic_search_memories(conn, "position caps") == []

        # Mocked normalized CPU vectors
        monkeypatch.delenv("METIS_DISABLE_EMBEDDINGS", raising=False)
        v1 = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        v2 = np.array([0.92, 0.3919, 0.0, 0.0], dtype=np.float32)  # cos ~ 0.92 with v1
        v3 = np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32)  # orthogonal

        with patch("app.core.metis_semantic.embed_texts", return_value=[v1, v2, v3]):
            res_on = reindex_all_memories(conn)
        assert res_on["ok"] is True
        assert res_on["indexed"] == 3
        assert res_on["links"] == 1

        # Cross-category distant pair discovered for REM dreaming
        pairs = find_distant_memory_pairs(conn, limit=3)
        assert len(pairs) == 1
        assert {pairs[0][0]["id"], pairs[0][1]["id"]} == {m1["id"], m2["id"]}
        assert pairs[0][2] >= 0.9

        # Direct rebuild preserves link
        assert rebuild_memory_links(conn, threshold=0.55) == 1

        # Semantic search ranks v1/v2 ahead of orthogonal v3
        with patch("app.core.metis_semantic.embed_texts", return_value=[v1]):
            hits = semantic_search_memories(conn, "risk buffer", min_score=0.35, limit=5)
        hit_ids = [h["id"] for h in hits]
        assert hit_ids == [m1["id"], m2["id"]]
        assert m3["id"] not in hit_ids
    finally:
        conn.close()


def test_nrem_hygiene_stage_approve_and_dismiss(tmp_path):
    from app.core.metis_sleep_v2 import (
        approve_hygiene_proposal,
        dismiss_hygiene_proposal,
        list_hygiene_proposals,
        run_memory_hygiene_pass,
    )

    conn, _ = _make_temp_db(tmp_path)
    try:
        a = create_memory(conn, category="investing_rule", title="Cash Min A", content="Keep 10% cash.")
        b = create_memory(conn, category="investing_rule", title="Cash Min B", content="Hold 10% cash reserve.")
        c = create_memory(conn, category="note", title="Old Temp Note", content="Check Q4 schedule.")

        fake_audit = (
            {
                "proposals": [
                    {
                        "kind": "merge",
                        "source_ids": [a["id"], b["id"]],
                        "proposed_title": "Cash Reserve Floor",
                        "proposed_content": "Maintain a 10% opportunistic cash floor.",
                        "proposed_category": "investing_rule",
                        "reason": "Near-duplicate cash rules.",
                    },
                    {
                        "kind": "expire",
                        "source_ids": [c["id"]],
                        "proposed_title": "Old Temp Note",
                        "proposed_content": "",
                        "proposed_category": "note",
                        "reason": "Outdated reminder.",
                    },
                ]
            },
            "gemma4:26b",
        )
        with patch("app.core.metis_sleep_v2.call_local_loaded_json", return_value=fake_audit):
            res = run_memory_hygiene_pass(conn, force=True)
        assert res["ok"] is True
        assert res["created"] == 2

        pending = list_hygiene_proposals(conn, status="pending")
        assert len(pending) == 2
        merge_prop = next(p for p in pending if p["kind"] == "merge")
        expire_prop = next(p for p in pending if p["kind"] == "expire")

        # Approve merge — updates primary, archives secondary bi-temporally
        with patch("app.core.metis_sleep_v2.sync_mnemosyne_vault", return_value={"ok": True}):
            approved = approve_hygiene_proposal(conn, merge_prop["id"])
        assert approved is not None and approved["status"] == "approved"
        hist = list_memory_history(conn, a["id"])
        assert any(h["status"] == "superseded" and h["id"] == b["id"] for h in hist)
        active_a = next(h for h in hist if h["id"] == a["id"])
        assert active_a["title"] == "Cash Reserve Floor"

        # Dismiss expire proposal leaves note untouched
        dismissed = dismiss_hygiene_proposal(conn, expire_prop["id"])
        assert dismissed is not None and dismissed["status"] == "dismissed"
        still_active = conn.execute("SELECT status FROM metis_memories WHERE id = ?", (c["id"],)).fetchone()[0]
        assert still_active == "active"
    finally:
        conn.close()


def test_pocket_briefs_and_adversarial_nightmare(tmp_path):
    from contextlib import contextmanager
    from app.core.metis_sleep_v2 import (
        delete_nightmare,
        format_pocket_briefs_for_prompt,
        list_nightmares,
        run_adversarial_nightmare,
        run_sleep_pocket_briefs,
    )

    conn, _ = _make_temp_db(tmp_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS stocks (symbol TEXT PRIMARY KEY, name TEXT, sector TEXT, price REAL, composite_score REAL, model_base_target REAL, next_earnings_date TEXT)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS prebuy_items (symbol TEXT PRIMARY KEY, stage TEXT, target_entry REAL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS portfolio_holdings (id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, shares REAL, sleeve TEXT)"
        )
        conn.execute(
            "INSERT INTO stocks (symbol, name, sector, price, composite_score, model_base_target, next_earnings_date) VALUES ('NVDA', 'Nvidia', 'Tech', 132.0, 90.0, 155.0, NULL)"
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, notes, added_at, updated_at, tranches_filled, sleeve) VALUES ('NVDA', 'pullback', 130.0, 118.0, '', '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z', 0, 'core')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at, sleeve) VALUES ('NVDA', 50, 110.0, '', '2027-01-01T00:00:00Z', 'core')"
        )
        conn.commit()

        @contextmanager
        def _fake_alpha_conn(_c=None):
            yield conn

        fake_brief = (
            {
                "summary": "NVDA is 1.5% above staged buy zone with strong score.",
                "brief_markdown": "- Setup: Near $130 zone.\n- Risk: Multiple compression.\n- Next: Watch $130.",
            },
            "gemma4:26b",
        )
        with patch("app.apps.stocks.db.alpha_conn_for", side_effect=_fake_alpha_conn), patch(
            "app.core.metis_sleep_v2.call_local_loaded_json", return_value=fake_brief
        ):
            res_b = run_sleep_pocket_briefs(conn, force=True)
        assert res_b["ok"] is True
        assert res_b["created"] >= 1

        prompt_block = format_pocket_briefs_for_prompt(conn, "How does NVDA look today?")
        assert "NVDA" in prompt_block
        assert "1.5% above staged buy zone" in prompt_block

        # Adversarial Nightmare — mocked LLM path
        fake_nm = (
            {
                "title": "AI Capex Digestion Shock",
                "shock_scenario": "Hyperscalers cut capex 25% YoY simultaneously.",
                "vulnerabilities": [{"target": "NVDA", "impact": "Multiple resets sharply"}],
                "broken_rules": ["Core never-sell conviction"],
                "mitigations": ["Verify cash buffer"],
                "debate_topic": "Are AI semis over-owned?",
            },
            "gemma4:26b",
        )
        with patch("app.apps.stocks.db.alpha_conn_for", side_effect=_fake_alpha_conn), patch(
            "app.core.metis_sleep_v2.call_local_loaded_json", return_value=fake_nm
        ):
            nm1 = run_adversarial_nightmare(conn, force=True)
        assert nm1["ok"] is True
        assert nm1["nightmare"]["title"] == "AI Capex Digestion Shock"

        # Deterministic fallback path
        with patch("app.apps.stocks.db.alpha_conn_for", side_effect=_fake_alpha_conn), patch(
            "app.core.metis_sleep_v2.call_local_loaded_json", side_effect=RuntimeError("offline")
        ):
            nm2 = run_adversarial_nightmare(conn, force=True)
        assert nm2["ok"] is True
        assert nm2["nightmare"]["model_used"] == "deterministic"
        assert len(list_nightmares(conn)) == 2

        assert delete_nightmare(conn, nm2["nightmare"]["id"]) is True
        assert len(list_nightmares(conn)) == 1
    finally:
        conn.close()


def test_playbooks_rituals_and_vault_mirror(tmp_path):
    from app.core.metis_sleep_v2 import (
        create_playbook,
        delete_playbook,
        list_playbooks,
        run_playbook,
        sync_mnemosyne_vault,
        vote_playbook,
    )

    conn, _ = _make_temp_db(tmp_path)
    try:
        # Ritual parsing for v2 commands
        assert parse_ritual_intent("/run earnings-prep NVDA") == {
            "ritual": "run_playbook",
            "slug": "earnings-prep",
            "target": "NVDA",
        }
        assert parse_ritual_intent("/nightmare") == {"ritual": "nightmare"}
        assert parse_ritual_intent("/briefs") == {"ritual": "briefs"}

        # 3 seeded starter playbooks
        pbs = list_playbooks(conn)
        slugs = {p["slug"] for p in pbs}
        assert {"earnings-prep", "antechamber-audit", "weekly-review"}.issubset(slugs)

        # CRUD + vote
        custom = create_playbook(
            conn,
            name="Macro Pulse Check",
            description="Quick rates & FX pass.",
            steps_markdown="1. Check 10Y.\n2. Check DXY.",
            engine="local",
        )
        assert custom["slug"] == "macro-pulse-check"
        voted = vote_playbook(conn, custom["id"], "up")
        assert voted is not None and voted["upvotes"] == 1

        # run_playbook dispatches an Async Handoff without spawning background thread
        ran = run_playbook(conn, custom["slug"], target="US10Y", auto_start=False)
        assert ran["ok"] is True
        ho = get_handoff(conn, ran["handoff"]["id"])
        assert ho is not None
        assert "Macro Pulse Check" in ho["title"]
        assert "US10Y" in ho["prompt"]

        assert delete_playbook(conn, custom["id"]) is True

        # Vault mirror writes expected subdirectories & Markdown files
        create_memory(conn, category="note", title="Vault Check", content="Mirror works.")
        vault_dir = tmp_path / "vault"
        v_res = sync_mnemosyne_vault(conn, vault_dir=vault_dir)
        assert v_res["ok"] is True
        assert v_res["files_written"] >= 5
        assert (vault_dir / "README.md").is_file()
        assert (vault_dir / "memories" / "note.md").is_file()
        assert (vault_dir / "playbooks" / "earnings-prep.md").is_file()
        assert (vault_dir / "decisions" / "open.md").is_file()
    finally:
        conn.close()


def test_mnemosyne_mcp_tools_safe_surface():
    import asyncio
    from app.core.metis_mcp import mcp

    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    expected = {
        "search_memories",
        "get_memory_history",
        "get_morning_huddle",
        "get_resume_digest",
        "get_episodes",
        "get_decisions",
        "get_pocket_briefs",
        "check_playbook_pushback",
        "save_memory",
        "log_decision",
        "add_todo",
        "queue_handoff",
        "run_playbook",
    }
    assert expected.issubset(names)
    assert len(names) == 13
    # Safety guard: strictly zero trade executions or email sending tools
    for forbidden in ("trade", "order", "buy", "sell", "email", "send_mail", "portfolio"):
        assert not any(forbidden in n.lower() for n in names), f"Unexpected tool containing '{forbidden}'"


def test_mnemosyne_v2_flow_polish(tmp_path, monkeypatch):
    import numpy as np
    from app.core.metis_db import delete_memory
    from app.core.metis_mnemosyne import _et_now

    conn, _ = _make_temp_db(tmp_path)
    try:
        # 1. Instant CPU semantic vector sync on create / update / delete
        monkeypatch.delenv("METIS_DISABLE_EMBEDDINGS", raising=False)
        v_a = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        v_b = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        with patch("app.core.metis_semantic.embed_texts", return_value=[v_a]) as mock_emb:
            m = create_memory(conn, category="note", title="Instant Vec", content="First text.")
            assert mock_emb.call_count == 1
        row_v1 = conn.execute("SELECT vector_blob FROM metis_memory_vectors WHERE memory_id = ?", (m["id"],)).fetchone()
        assert row_v1 is not None
        assert np.allclose(np.frombuffer(row_v1[0], dtype=np.float32), v_a)

        with patch("app.core.metis_semantic.embed_texts", return_value=[v_b]) as mock_emb2:
            update_memory(conn, m["id"], content="Updated second text.")
            assert mock_emb2.call_count == 1
        row_v2 = conn.execute("SELECT vector_blob FROM metis_memory_vectors WHERE memory_id = ?", (m["id"],)).fetchone()
        assert row_v2 is not None
        assert np.allclose(np.frombuffer(row_v2[0], dtype=np.float32), v_b)

        conn.execute(
            "INSERT INTO metis_memory_links (src_id, dst_id, score, relation, created_at) VALUES (?, ?, 0.9, 'semantic', '2027-01-01T00:00:00Z')",
            (m["id"], 9999),
        )
        conn.commit()
        assert delete_memory(conn, m["id"]) is True
        assert conn.execute("SELECT 1 FROM metis_memory_vectors WHERE memory_id = ?", (m["id"],)).fetchone() is None
        assert conn.execute("SELECT 1 FROM metis_memory_links WHERE src_id = ? OR dst_id = ?", (m["id"], m["id"])).fetchone() is None

        # 2. Morning Huddle includes fresh Pocket Briefs & Weekly Nightmare
        today = _et_now().date().isoformat()
        now_iso = "2027-01-01T10:00:00+00:00"
        conn.execute(
            """
            INSERT INTO metis_pocket_briefs (
                brief_date, target_key, kind, symbol, title, summary, brief_markdown, model_used, created_at, updated_at
            )
            VALUES (?, 'buyzone:NVDA', 'buyzone', 'NVDA', 'NVDA Near Buy Zone', 'Close to zone.', '- Check.', 'local', ?, ?)
            """,
            (today, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO metis_nightmares (
                run_date, title, shock_scenario, vulnerabilities_json, broken_rules_json, mitigations_json, debate_topic, model_used, created_at
            )
            VALUES (?, 'Rates Shock Stress Test', 'Rates spike 100 bps.', '[]', '[]', '[]', 'Cash buffer?', 'local', ?)
            """,
            (today, now_iso),
        )
        conn.commit()

        with patch("app.core.metis_mnemosyne.fetch_cross_suite_live_pulse", return_value={
            "atlas": {"online": True, "scraper_online": True, "adguard_online": True, "adguard_protection": True},
            "cogworks": {"online": True, "due_total": 3, "streak_days": 1, "mastery_pct": 40},
            "dude_page": {"online": True, "live_count": 0, "upcoming_count": 2},
        }):
            huddle = build_morning_huddle(conn)
        assert len(huddle["pocket_briefs"]) == 1
        assert huddle["latest_nightmare"] is not None
        bullet_kinds = {b["kind"] for b in huddle["bullets"]}
        assert "pocket_brief" in bullet_kinds
        assert "nightmare" in bullet_kinds

        # 3. KV-cache ordering: RECENT DAILY EPISODES appears before DESK TIMER
        conn.execute(
            """
            INSERT INTO metis_episodes (
                episode_date, title, narrative, highlights_json, carry_forward_json, pick_summary_json, stats_json, source_model, delivered_telegram, created_at, updated_at
            )
            VALUES (?, 'Test Episode', 'Summary text.', '[]', '[]', '{}', '{}', 'local', 0, ?, ?)
            """,
            (today, now_iso, now_iso),
        )
        conn.commit()
        sys_prompt = build_metis_system_instruction(conn)
        idx_ep = sys_prompt.index("RECENT DAILY EPISODES (LAST 7 DAYS — MNEMOSYNE):")
        idx_timer = sys_prompt.index("DESK TIMER:")
        assert idx_ep < idx_timer
    finally:
        conn.close()
