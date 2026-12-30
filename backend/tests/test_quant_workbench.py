"""Unit tests for the Alpha Quant Workbench tools, prompts, and meta endpoint."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from app.core import agent_toolkits, metis_constants
from app.main import app


def test_stocks_agent_meta_and_metis_tool_count():
    # Ensure Metis tool count remains untouched at 29
    assert len(metis_constants.METIS_TOOLS) == 29

    # Ensure Quant Agent has all 12 tools including the workbench & Metis Portfolio tools
    tool_names = {t["name"] for t in agent_toolkits.STOCKS_TOOLS}
    assert {
        "audit_playbook_and_swap",
        "get_macro_horizon_and_fx",
        "inspect_target_lock_pt",
        "inspect_metis_portfolio",
    }.issubset(tool_names)
    assert len(agent_toolkits.STOCKS_TOOLS) == 12

    prompt_ids = [p.id for p in agent_toolkits.STOCKS_PROMPTS]
    assert prompt_ids == [
        "playbook_audit",
        "macro_fedwatch_fx",
        "bargain_tactical",
        "target_lock_audit",
        "smart_money_flow",
        "swap_lab",
    ]

    client = TestClient(app)
    resp = client.get("/api/agents/stocks/meta")
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Alpha Quant Workbench"
    assert "Target Lock" in data["subtitle"]
    assert "FedWatch" in data["subtitle"]
    assert len(data["sample_prompts"]) == 6


def test_exec_stocks_workbench_tools(monkeypatch, tmp_path: Path):
    conn = sqlite3.connect(tmp_path / "alpha_test.db")
    conn.row_factory = sqlite3.Row
    cards: dict = {}

    # 1. audit_playbook_and_swap
    import app.apps.stocks.playbook as playbook_mod
    import app.apps.stocks.portfolio as portfolio_mod

    monkeypatch.setattr(
        playbook_mod,
        "get_investor_profile",
        lambda c: {"max_holdings": 19, "cash_floor_pct": 10.0, "no_fly_exclusions": [], "playbook_rules": ["Max 19 names"]},
    )
    monkeypatch.setattr(
        portfolio_mod,
        "get_portfolio_summary",
        lambda c: {
            "holdings": [{"symbol": "NVDA", "market_value": 15000.0}],
            "max_holdings": 19,
            "total_value": 100000.0,
            "cash": 20000.0,
            "position_cap_breaches": [],
            "sector_cap_breaches": [],
            "sub_floor_positions": [],
            "no_fly_breaches": [],
        },
    )
    res_pb, sum_pb = agent_toolkits._exec_stocks_tool_impl(conn, "audit_playbook_and_swap", {}, cards)
    assert res_pb["audit"]["holdings_count"] == 1
    assert res_pb["audit"]["cash_pct"] == 20.0
    assert "playbook-audit" in cards
    assert "1/19" in sum_pb

    # 2. get_macro_horizon_and_fx
    import app.apps.stocks.macro_engine as macro_mod

    monkeypatch.setattr(
        macro_mod,
        "get_macro_horizon",
        lambda c, force_refresh=False: {
            "market_date_et": "2026-12-29",
            "quadrant": "Goldilocks",
            "composite_score": 42,
            "regime_label": "Expanding + Cooling CPI",
            "tone": "bullish",
            "growth_axis": 35,
            "inflation_axis": -20,
            "drift_target": "Goldilocks",
            "drift_label": "Holding steady",
            "action_posture": {"headline": "Stay constructive"},
            "pillars": [{"name": "Growth", "score": 60, "tone": "bullish", "summary": "Solid"}],
            "divergences": [],
            "prediction_markets": [],
            "cftc_positioning": [],
            "fedwatch": {"selected_meeting": {"contract": "ZQF7"}},
            "fx_ecb": {"as_of_date": "2026-12-29"},
        },
    )
    res_mac, sum_mac = agent_toolkits._exec_stocks_tool_impl(conn, "get_macro_horizon_and_fx", {}, cards)
    assert res_mac["quadrant"] == "Goldilocks"
    assert res_mac["fx_ecb"]["as_of_date"] == "2026-12-29"
    assert "macro-horizon-card" in cards
    assert "Goldilocks" in sum_mac

    # 3. inspect_target_lock_pt (list mode)
    import app.apps.stocks.pt_builder as pt_mod

    monkeypatch.setattr(pt_mod, "list_custom_pts", lambda c: [{"symbol": "NVDA", "custom_pt": 185.0}])
    monkeypatch.setattr(pt_mod, "get_pt_calibration_audit", lambda c, limit=12: [{"symbol": "MSFT", "error_pct": 4.2}])
    res_pt, sum_pt = agent_toolkits._exec_stocks_tool_impl(conn, "inspect_target_lock_pt", {}, cards)
    assert res_pt["custom_count"] == 1
    assert res_pt["custom_pts"][0]["symbol"] == "NVDA"
    assert "pt-lock-list" in cards
    assert "1 published custom PT" in sum_pt
    conn.close()
