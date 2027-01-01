"""Offline unit tests for Metis routes, fast-mode pruning, and Alpha/Reel tool handlers."""

import sqlite3

from app.core import metis_constants, metis_db, metis_tool_pruning, metis_tools


def test_screen_hash_map_new_routes():
    smap = metis_constants._SCREEN_HASH_MAP
    assert smap["macro"] == "#/macro"
    assert smap["macro_pillars"] == "#/macro?tab=pillars"
    assert smap["labor"] == "#/macro?tab=pillars"
    assert smap["labor_wages"] == "#/macro?tab=pillars"
    assert smap["macro_cycle"] == "#/macro?tab=cycle_odds"
    assert smap["ai_diffusion"] == "#/macro?tab=diffusion"
    assert smap["ai_credit"] == "#/macro?tab=ai_credit"
    assert smap["private_credit"] == "#/macro?tab=ai_credit"
    assert smap["macro_playbook"] == "#/macro?tab=playbook"
    assert smap["metis_portfolio"] == "#/metis-portfolio"
    assert smap["metis_book"] == "#/metis-portfolio"
    assert smap["reel_queue"] == "#/reel/queue"


def test_fast_mode_tool_pruning_selects_new_domains(monkeypatch):
    monkeypatch.setattr(metis_tool_pruning, "is_alpha_unlocked_in_context", lambda: True)
    monkeypatch.setattr(metis_tool_pruning, "is_alpha_standalone", lambda: False)
    monkeypatch.setattr(metis_tool_pruning, "is_briefcase_standalone", lambda: False)

    def _names(prompt: str) -> set[str]:
        decls = metis_tool_pruning.select_metis_tools(prompt, speed_mode="fast")
        return {d["name"] for d in decls}

    assert "query_alpha_and_endgame" in _names("how do jobless claims and unemployment look right now?")
    assert "query_alpha_and_endgame" in _names("what is core pce and the yield curve telling us?")
    assert "query_alpha_and_endgame" in _names("check ai private credit and bdc spreads")
    assert "query_alpha_and_endgame" in _names("how is your rising star doing in metis portfolio?")
    assert "query_suite_app" in _names("what is in my reel watch queue?")


def test_execute_metis_tool_macro_ai_credit_and_metis_portfolio(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    metis_db.init_metis_schema(conn)

    from app.apps.stocks import ai_credit, ai_diffusion, macro_engine
    from app.core import agent_toolkits, metis_tools as mt_mod

    monkeypatch.setattr(mt_mod, "is_alpha_unlocked_in_context", lambda: True)

    fake_macro = {
        "market_date_et": "2027-01-01",
        "quadrant": "Reflation",
        "composite_score": 6,
        "regime_label": "Boom / Rising Prices",
        "tone": "neutral",
        "growth_axis": 14,
        "inflation_axis": 32,
        "drift_label": "Anchored in Reflation",
        "action_posture": {"buy_hurdle_delta_pct": 2.0, "tranche_modifier": 0.85},
        "labor_pulse": {"score": 40, "status": "Healthy", "unemp_pct": 4.0, "wage_yoy_pct": 2.97},
        "divergences": [{"id": "hawkish_fed_repricing", "severity": "warning", "title": "Hawkish Fed Hike Repricing"}],
        "pillars": [
            {
                "key": "labor_wages",
                "name": "Labor & Wages",
                "weight": 0.15,
                "score": 40,
                "status": "Healthy",
                "indicators": [{"name": "Initial Jobless Claims", "display_value": "188k", "delta_label": "+7k", "status": "Tight Labor"}],
            }
        ],
        "prediction_markets": [],
        "cftc_positioning": [],
    }
    fake_credit = {
        "generated_at": "2027-01-01T21:00:00+00:00",
        "regime": "Selective / Bifurcated",
        "tone": "neutral",
        "composite_score": 52.0,
        "verdict": "Tiered AI credit pricing.",
        "volume_summary": {"total_tracked_b": 42.5, "deal_count": 12, "buckets": []},
        "baskets": {"bdcs": {"median_price_to_nav": 0.94, "ret_3m_median_pct": -1.2}, "lenders": {"ret_3m_median_pct": 2.1}},
        "fred": {},
        "signals": [],
    }
    monkeypatch.setattr(macro_engine, "get_cached_macro_horizon", lambda _c: fake_macro)
    monkeypatch.setattr(macro_engine, "get_macro_horizon", lambda _c, force_refresh=False: fake_macro)
    monkeypatch.setattr(ai_diffusion, "get_cached_ai_diffusion", lambda _c: None)
    monkeypatch.setattr(ai_credit, "get_cached_ai_credit", lambda _c: fake_credit)
    monkeypatch.setattr(ai_credit, "get_ai_credit", lambda _c, force_refresh=False: fake_credit)

    cards_m = {}
    out_m, sum_m = metis_tools.execute_metis_tool(
        conn, "query_alpha_and_endgame", {"focus": "macro_horizon"}, cards_m
    )
    assert out_m["quadrant"] == "Reflation"
    assert out_m["labor_pulse"]["score"] == 40
    assert out_m["ai_credit"]["regime"] == "Selective / Bifurcated"
    assert "Macro Horizon: Reflation (+6)" in sum_m
    assert any(c.get("action_hash") == "#/macro?tab=pillars" for c in cards_m.values())

    cards_c = {}
    out_c, sum_c = metis_tools.execute_metis_tool(
        conn, "query_alpha_and_endgame", {"focus": "ai_credit"}, cards_c
    )
    assert out_c["regime"] == "Selective / Bifurcated"
    assert "AI Private Credit" in sum_c
    assert any(c.get("action_hash") == "#/macro?tab=ai_credit" for c in cards_c.values())

    def _fake_stocks_tool(_c, fn, _args, cards):
        assert fn == "inspect_metis_portfolio"
        cards["metis-portfolio-card"] = {"id": "metis-portfolio-card", "title": "Metis Portfolio", "action_hash": "#/metis-portfolio"}
        return {"season": "Season 1", "equity": 100000}, "Inspected Metis Portfolio"

    monkeypatch.setattr(agent_toolkits, "_exec_stocks_tool", _fake_stocks_tool)
    cards_p = {}
    out_p, _ = metis_tools.execute_metis_tool(
        conn, "query_alpha_and_endgame", {"focus": "metis_portfolio"}, cards_p
    )
    assert out_p["season"] == "Season 1"
    assert any(c.get("action_hash") == "#/metis-portfolio" for c in cards_p.values())
    conn.close()
