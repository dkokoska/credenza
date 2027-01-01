"""Offline unit tests for the AI Diffusion Monitor and Metis tool wiring."""

import io
import sqlite3

import openpyxl

from app.apps.stocks import ai_diffusion
from app.core import metis_db, metis_tools


def _make_btos_national_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Response Estimates"
    ws.append(["Question ID", "Question", "Answer ID", "Answer", "202625", "202624", "202623", "202622", "202621", "202620", "202619"])
    ws.append([7, "Used AI?", 1, "Yes", "24.7%", "24.6%", "24.1%", "23.5%", "23.0%", "22.5%", "22.0%"])
    ws.append([7, "Used AI?", 2, "No", "70%", "70%", "70%", "70%", "70%", "70%", "70%"])
    ws.append([8, "Employee GenAI?", 1, "Yes", "27.8%", "27.6%", "27.1%", "26.8%", ".", ".", "."])
    ws.append([28, "Next 6M AI?", 1, "Yes", "29.0%", "28.3%", "28.2%", "27.6%", "27.0%", "26.5%", "26.0%"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_btos_sector_bytes() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Response Estimates"
    ws.append(["Sector", "Question ID", "Question", "Answer ID", "Answer", "202625", "202624", "202623", "202622"])
    ws.append(["51", 7, "Used AI?", 1, "Yes", "48.7%", "47.0%", "45.5%", "45.0%"])
    ws.append(["54", 7, "Used AI?", 1, "Yes", "43.2%", "42.0%", "41.5%", "41.0%"])
    ws.append(["52", 7, "Used AI?", 1, "Yes", "36.5%", "36.0%", "35.0%", "34.0%"])
    ws.append(["31", 7, "Used AI?", 1, "Yes", "24.8%", "24.0%", "23.0%", "22.0%"])
    ws.append(["23", 7, "Used AI?", 1, "Yes", "15.6%", "15.5%", "15.2%", "15.0%"])
    ws.append(["11", 7, "Used AI?", 1, "Yes", "S", "S", "S", "S"])
    ws.append(["XX", 7, "Used AI?", 1, "Yes", "39.7%", "38.0%", "37.7%", "34.4%"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_btos_national_and_sector():
    nat = ai_diffusion.parse_btos_national_bytes(_make_btos_national_bytes())
    assert nat["latest_period"] == "202625"
    assert nat["business_ai"]["latest_pct"] == 24.7
    assert nat["business_ai"]["delta_6p_pp"] == 2.7
    assert nat["employee_genai"]["latest_pct"] == 27.8
    assert nat["intent_6m"]["latest_pct"] == 29.0

    sec = ai_diffusion.parse_btos_sector_bytes(_make_btos_sector_bytes())
    codes = [s["code"] for s in sec["sectors"]]
    assert "XX" not in codes
    assert "11" not in codes  # suppressed 'S'
    assert codes == ["51", "54", "52", "31", "23"]
    assert sec["non_tech_median_pct"] == 24.8
    assert round(sec["non_tech_breadth_20_pct"], 1) == 66.7


def test_scoring_regimes_and_divergences():
    # Bullish / Diffusing
    bull = ai_diffusion.score_and_classify_diffusion(
        btos={"business_ai": {"latest_pct": 28.0, "delta_6p_pp": 3.0}, "intent_6m": {"latest_pct": 33.0}, "non_tech_breadth_20_pct": 65.0},
        fred={
            "BABATOTALSAUS": {"latest_value": 520000, "yoy_pct": 18.0},
            "BAHBATOTALSAUS": {"latest_value": 150000, "yoy_pct": 14.0},
            "OPHNFB": {"latest_value": 124.0, "yoy_pct": 3.2, "latest_date": "2026-07-01"},
            "A34SNO": {"latest_value": 32000, "yoy_pct": 16.0},
            "ACOGNO": {"latest_value": 285000, "yoy_pct": 10.0},
            "IPG2211S": {"latest_value": 106.0, "yoy_pct": 3.0, "latest_date": "2026-11-01"},
        },
        hn={"ai_launches_30d": 1200, "ai_share_pct": 25.0, "mom_pct": 5.0},
        layers_data={"layers": [{"id": "power_grid", "ret_3m_pct": 10.0}], "diffusion_rotation_spread_3m": 8.0},
        baskets={
            "hyperscalers": {"capex_yoy_median_pct": 28.0, "capex_ttm_total_b": 320.0},
            "enterprise_saas": {"revenue_yoy_median_pct": 24.0},
            "smb_gig": {"smb_revenue_yoy_median_pct": 20.0, "gig_revenue_yoy_median_pct": 3.0},
            "edge_hardware": {"revenue_yoy_median_pct": 12.0, "gross_margin_median_pct": 46.0},
        },
    )
    assert bull["regime"] == "Diffusing"
    assert bull["tone"] == "bullish"
    div_ids = {d["id"] for d in bull["divergences"]}
    assert "capex_monetization_sync" in div_ids
    assert "real_economy_broadening" in div_ids
    assert "productivity_inflection" in div_ids
    assert "smb_vs_gig_split" in div_ids

    # Bearish / CapEx Air Pocket
    bear = ai_diffusion.score_and_classify_diffusion(
        btos={"business_ai": {"latest_pct": 14.0, "delta_6p_pp": -2.5}, "intent_6m": {"latest_pct": 16.0}, "non_tech_breadth_20_pct": 20.0},
        fred={
            "BABATOTALSAUS": {"latest_value": 380000, "yoy_pct": -3.0},
            "BAHBATOTALSAUS": {"latest_value": 110000, "yoy_pct": -4.0},
            "OPHNFB": {"latest_value": 118.0, "yoy_pct": 0.4, "latest_date": "2026-07-01"},
            "A34SNO": {"latest_value": 25000, "yoy_pct": -2.0},
            "ACOGNO": {"latest_value": 240000, "yoy_pct": -1.0},
            "IPG2211S": {"latest_value": 100.0, "yoy_pct": -1.0, "latest_date": "2026-11-01"},
        },
        hn={"ai_launches_30d": 600, "ai_share_pct": 12.0, "mom_pct": -10.0},
        layers_data={"layers": [{"id": "power_grid", "ret_3m_pct": 12.0}], "diffusion_rotation_spread_3m": -18.0},
        baskets={
            "hyperscalers": {"capex_yoy_median_pct": 48.0, "capex_ttm_total_b": 400.0},
            "enterprise_saas": {"revenue_yoy_median_pct": 7.0},
            "smb_gig": {"smb_revenue_yoy_median_pct": 3.0, "gig_revenue_yoy_median_pct": -2.0},
            "edge_hardware": {"revenue_yoy_median_pct": -1.0, "gross_margin_median_pct": 41.0},
        },
    )
    assert bear["regime"] == "CapEx Air Pocket"
    assert bear["tone"] == "bearish"
    b_divs = {d["id"] for d in bear["divergences"]}
    assert "capex_vs_saas_lag" in b_divs
    assert "btos_cooling" in b_divs


def test_metis_tool_ai_diffusion(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    metis_db.init_metis_schema(conn)

    sample = {
        "generated_at": "2027-01-01T20:00:00+00:00",
        "composite_score": 65.0,
        "regime": "Diffusing",
        "tone": "bullish",
        "verdict": "Broadening into real economy.",
        "capex_monetization_spread_pp": -12.0,
        "pillars": [{"id": "micro", "score": 66.0}, {"id": "enterprise", "score": 63.0}, {"id": "physical", "score": 66.0}],
        "divergences": [{"kind": "bullish", "title": "Real-Economy Adoption Broadening", "metric_badge": "BTOS 24.7%"}],
        "btos": {"latest_period": "202625", "business_ai": {"latest_pct": 24.7}},
        "fred": {"OPHNFB": {"yoy_pct": 3.1}},
        "hn": {"ai_launches_30d": 1171, "ai_share_pct": 23.0},
        "value_chain": {"layers": [{"id": "apps_smb", "ret_3m_pct": 12.0}], "diffusion_rotation_spread_3m": 4.0},
        "baskets": {"hyperscalers": {"capex_yoy_median_pct": 34.0, "capex_ttm_total_b": 320.0}, "enterprise_saas": {"revenue_yoy_median_pct": 22.0}},
    }
    monkeypatch.setattr(ai_diffusion, "get_ai_diffusion", lambda _c, force_refresh=False: sample)
    monkeypatch.setattr(ai_diffusion, "get_cached_ai_diffusion", lambda _c: sample)

    from app.core import metis_tools as mt_mod

    monkeypatch.setattr(mt_mod, "is_alpha_unlocked_in_context", lambda: True)
    cards = {}
    out, summary = metis_tools.execute_metis_tool(
        conn,
        "query_alpha_and_endgame",
        {"focus": "ai_diffusion"},
        cards,
    )
    assert out["regime"] == "Diffusing"
    assert out["btos_business_ai_pct"] == 24.7
    assert "AI Diffusion: Diffusing" in summary
    assert any(c.get("action_hash") == "#/macro?tab=diffusion" for c in cards.values())
    conn.close()


def test_macro_forecast_includes_ai_diffusion_context(monkeypatch):
    from app.apps.stocks import macro_engine

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE ai_cache (cache_key TEXT PRIMARY KEY, payload_json TEXT, model_used TEXT, created_at TEXT)")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    fake_macro = {
        "market_date_et": "2027-01-01",
        "composite_score": 2,
        "quadrant": "Reflation",
        "drift_label": "Drifting toward Stagflation",
        "growth_axis": 5,
        "inflation_axis": 12,
        "pillars": [],
        "divergences": [],
        "briefcase_geo_pulse": {},
        "prediction_markets": [],
        "cftc_positioning": [],
        "oecd_cli": {},
        "internal_pulse": {},
        "action_posture": {},
    }
    fake_diff = {
        "generated_at": "2027-01-01T20:00:00+00:00",
        "composite_score": 58.7,
        "regime": "Buildout",
        "tone": "neutral",
        "verdict": "Infra strong while downstream catches up.",
        "capex_monetization_spread_pp": -73.5,
        "pillars": [{"id": "micro", "score": 52.1}, {"id": "enterprise", "score": 60.7}],
        "divergences": [],
        "btos": {"latest_period": "202625", "business_ai": {"latest_pct": 24.7}},
        "fred": {"OPHNFB": {"yoy_pct": 2.39}},
        "hn": {"ai_launches_30d": 1170, "ai_share_pct": 22.9},
        "value_chain": {"layers": [{"id": "apps_smb", "ret_3m_pct": -0.94}], "diffusion_rotation_spread_3m": 17.69},
        "baskets": {"hyperscalers": {"capex_yoy_median_pct": 108.7, "capex_ttm_total_b": 596.2}, "enterprise_saas": {"revenue_yoy_median_pct": 35.2}},
    }

    captured = {}

    def _fake_gemini(api_key, prompt, temperature=0.25):
        captured["prompt"] = prompt
        return {
            "headline": "Test macro headline",
            "regime_conviction": "Moderate",
            "outlook_30_90d": "Test outlook",
            "bull_case": "Bull",
            "base_case": "Base",
            "bear_case": "Bear",
            "key_triggers_to_watch": ["T1"],
            "entry_exit_playbook": "Playbook",
            "favored_themes": ["Apps"],
        }

    monkeypatch.setattr(macro_engine, "_require_gemini_key", lambda _c: "fake-key")
    monkeypatch.setattr(macro_engine, "get_macro_horizon", lambda _c, force_refresh=False: fake_macro)
    monkeypatch.setattr(macro_engine, "call_gemini_json", _fake_gemini)
    monkeypatch.setattr(ai_diffusion, "get_cached_ai_diffusion", lambda _c: fake_diff)

    macro_engine.generate_macro_forecast(conn, force_refresh=True, local_only=False)
    assert "ai_diffusion" in captured["prompt"]
    assert '"regime": "Buildout"' in captured["prompt"]
    assert "24.7" in captured["prompt"]
    assert "108.7" in captured["prompt"]
    assert "35.2" in captured["prompt"]
    conn.close()


def test_white_collar_labor_unscored_diagnostic_and_compression_flag():
    base_btos = {"business_ai": {"latest_pct": 24.7, "delta_6p_pp": 1.5}, "intent_6m": {"latest_pct": 29.0}, "non_tech_breadth_20_pct": 55.0}
    base_fred = {
        "BABATOTALSAUS": {"latest_value": 500000, "yoy_pct": 8.0},
        "BAHBATOTALSAUS": {"latest_value": 140000, "yoy_pct": 2.0},
        "OPHNFB": {"latest_value": 122.0, "yoy_pct": 2.39, "latest_date": "2026-07-01"},
        "A34SNO": {"latest_value": 31000, "yoy_pct": 12.0},
        "ACOGNO": {"latest_value": 280000, "yoy_pct": 8.0},
        "IPG2211S": {"latest_value": 105.0, "yoy_pct": 1.0, "latest_date": "2026-11-01"},
    }
    base_hn = {"ai_launches_30d": 1100, "ai_share_pct": 22.0, "mom_pct": 3.0}
    base_layers = {"layers": [{"id": "power_grid", "ret_3m_pct": 8.0}], "diffusion_rotation_spread_3m": 5.0}
    base_baskets = {
        "hyperscalers": {"capex_yoy_median_pct": 40.0, "capex_ttm_total_b": 400.0},
        "enterprise_saas": {"revenue_yoy_median_pct": 22.0},
        "smb_gig": {"smb_revenue_yoy_median_pct": 12.0, "gig_revenue_yoy_median_pct": -4.0},
        "edge_hardware": {"revenue_yoy_median_pct": 9.0, "gross_margin_median_pct": 45.0},
    }

    without_wc = ai_diffusion.score_and_classify_diffusion(
        btos=base_btos, fred=base_fred, hn=base_hn, layers_data=base_layers, baskets=base_baskets
    )
    with_wc = ai_diffusion.score_and_classify_diffusion(
        btos=base_btos,
        fred={
            **base_fred,
            "USINFO": {"latest_value": 2739.0, "yoy_pct": -3.8, "delta_6m_pct": -2.1, "latest_date": "2026-11-01"},
            "USPBS": {"latest_value": 22588.0, "yoy_pct": 0.9, "latest_date": "2026-11-01"},
            "LNS14027662": {"latest_value": 2.4, "yoy_pp": -0.5, "latest_date": "2026-11-01"},
            "UNRATE": {"latest_value": 4.0, "yoy_pp": -0.5, "latest_date": "2026-11-01"},
        },
        hn=base_hn,
        layers_data=base_layers,
        baskets=base_baskets,
    )

    # Strictly unscored diagnostic: composite and pillar scores must stay identical
    assert with_wc["composite_score"] == without_wc["composite_score"]
    assert with_wc["pillars"] == without_wc["pillars"]

    wc = with_wc["white_collar_labor"]
    assert wc is not None
    assert wc["status"] == "AI Compression"
    assert wc["tone"] == "watch"
    assert wc["bachelors_vs_headline_pp"] == -1.6
    assert any(d["id"] == "white_collar_ai_compression" for d in with_wc["divergences"])

    summary = ai_diffusion.summarize_ai_diffusion_for_ai(with_wc)
    assert summary["info_payrolls_yoy_pct"] == -3.8
    assert summary["bachelors_vs_headline_pp"] == -1.6
    assert summary["white_collar_status"] == "AI Compression"
