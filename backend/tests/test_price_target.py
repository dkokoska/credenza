from datetime import datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from app import main
from app.apps.stocks import markets as stocks_markets
from app.apps.stocks import price_target as pt_mod
from app.apps.stocks import schema as stocks_schema
from app.core import database


@pytest.fixture
def pt_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_price_target.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.init_db(db_path)

    stocks_markets._CACHE["ts"] = None
    stocks_markets._CACHE["data"] = None
    stocks_markets._CACHE["frames"] = None

    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        # 5 Semiconductors peers (high multiple ~28x P/E, ~20x P/CF) + 5 Hardware/Other Technology peers (low multiple ~14x P/E)
        peers = [
            ("SM1", "Technology", "Semiconductors", 26.0, 18.0),
            ("SM2", "Technology", "Semiconductors", 28.0, 20.0),
            ("SM3", "Technology", "Semiconductors", 30.0, 22.0),
            ("SM4", "Technology", "Semiconductors", 32.0, 24.0),
            ("SM5", "Technology", "Semiconductors", 29.0, 21.0),
            ("HW1", "Technology", "Computer Hardware", 13.0, 10.0),
            ("HW2", "Technology", "Computer Hardware", 14.0, 11.0),
            ("HW3", "Technology", "Computer Hardware", 15.0, 12.0),
            ("HW4", "Technology", "Computer Hardware", 16.0, 12.5),
            ("HW5", "Technology", "Computer Hardware", 14.5, 11.5),
        ]
        for sym, sec, ind, pe, pcf in peers:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, name, sector, industry, is_benchmark, in_watchlist,
                    price, pe_fwd, price_to_cf, eps_growth_fwd, beta_24m, last_updated
                ) VALUES (?, ?, ?, ?, 0, 1, 100.0, ?, ?, 0.15, 1.1, ?)
                """,
                (sym, sym, sec, ind, pe, pcf, now_iso),
            )

        # Target test stock in Semiconductors
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, pe_fwd, price_to_cf, eps_growth_fwd, beta_24m,
                debt_to_fcf, lt_debt_to_cap, yield_fwd, payout_ratio,
                week52_low, week52_high, sma_200, eps_actual, eps_estimate, short_interest,
                last_updated
            ) VALUES (
                'NVTST', 'NV Test Semi', 'Technology', 'Semiconductors', 0, 1,
                100.0, 22.0, 16.0, 0.20, 1.2,
                0.5, 0.10, 0.032, 0.40,
                80.0, 130.0, 92.0, 1.30, 1.10, 0.02,
                ?
            )
            """,
            (now_iso,),
        )
        conn.commit()
        yield conn
    finally:
        stocks_markets._CACHE["ts"] = None
        stocks_markets._CACHE["data"] = None
        stocks_markets._CACHE["frames"] = None
        conn.close()


def _set_macro_frames(tnx_val: float, hyg_chg_20d: float) -> None:
    dates = pd.date_range("2026-10-01", periods=25, freq="B")
    tnx_df = pd.DataFrame({"Close": [tnx_val] * len(dates)}, index=dates)
    ief_df = pd.DataFrame({"Close": [100.0] * len(dates)}, index=dates)
    hyg_vals = [100.0] * 4 + [100.0] + [100.0 * (1.0 + hyg_chg_20d)] * 20
    hyg_df = pd.DataFrame({"Close": hyg_vals}, index=dates)
    stocks_markets._CACHE["frames"] = {
        "^TNX": tnx_df,
        "HYG": hyg_df,
        "IEF": ief_df,
    }


def test_live_macro_hurdle_and_leverage_spread(pt_db):
    # Calm macro + net-cash fortress
    _set_macro_frames(tnx_val=3.80, hyg_chg_20d=0.01)
    pt_calm = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.0,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=120.0,
        consensus={"next_year_eps": 5.0, "cur_year_eps": 4.2, "next_year_eps_growth": 0.19, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 6, "normalized_pe": 21.0, "median_op_margin": 0.28},
        bs={"fcf_to_net_income": 1.0},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"debt_to_fcf": 0.4, "lt_debt_to_cap": 0.10, "price_to_cf": 16.0},
    )
    assert pt_calm is not None
    assert pt_calm["macro_rate_source"] == "live_tnx"
    assert pt_calm["risk_free_rate"] == pytest.approx(0.038, abs=1e-4)

    # Higher ^TNX + credit widening (HYG/IEF down -3.5%) + levered balance sheet
    _set_macro_frames(tnx_val=5.20, hyg_chg_20d=-0.035)
    pt_stress = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.0,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=120.0,
        consensus={"next_year_eps": 5.0, "cur_year_eps": 4.2, "next_year_eps_growth": 0.19, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 6, "normalized_pe": 21.0, "median_op_margin": 0.28},
        bs={"fcf_to_net_income": 1.0},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"debt_to_fcf": 7.5, "lt_debt_to_cap": 0.72, "price_to_cf": 16.0},
    )
    assert pt_stress is not None
    assert pt_stress["risk_free_rate"] == pytest.approx(0.052, abs=1e-4)
    assert pt_stress["discount_rate"] > pt_calm["discount_rate"] + 0.025


def test_industry_peer_preference_and_cash_flow_anchor(pt_db):
    peers = pt_mod._get_peer_multiples(pt_db, "NVTST", "Technology", "Semiconductors")
    assert peers["peer_group_scope"] == "Industry"
    # Semiconductors median (~29x) should stay well above blended broad sector median (~21.5x)
    assert peers["peer_median_pe"] > 25.0
    assert peers["peer_median_pcf"] > 17.0

    pt = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.1,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus={"next_year_eps": 5.0, "cur_year_eps": 4.2, "next_year_eps_growth": 0.18, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 6, "normalized_pe": 22.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 16.0, "yield_fwd": 0.036, "payout_ratio": 0.45, "debt_to_fcf": 0.5},
    )
    assert pt is not None
    assert pt["peer_group_scope"] == "Industry"
    anchor_ids = {a["id"] for a in pt["anchors"]}
    assert anchor_ids == {"consensus_1y", "mid_cycle", "fade_dcf", "cash_flow"}
    cf_anchor = next(a for a in pt["anchors"] if a["id"] == "cash_flow")
    assert "yield credit" in cf_anchor["summary"]


def test_next_year_revision_velocity_and_ws_dispersion(pt_db):
    base_cons = {
        "next_year_eps": 5.0,
        "cur_year_eps": 4.2,
        "next_year_eps_growth": 0.18,
        "eps_rev_90d_pct": -0.05,          # Stale 0Y cut should be superseded by +1Y velocity
        "next_year_rev_90d_pct": 0.10,      # Strong +1Y upgrades
        "up_30d": 12,
        "down_30d": 1,
        "revision_trend": "Upgrading",
    }
    pt_tight = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.0,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=130.0,
        wall_street_low=120.0,
        wall_street_high=140.0,
        wall_street_analysts=18,
        consensus=base_cons,
        cycle_val={"years_analyzed": 6, "normalized_pe": 22.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Low",
        stock_metrics={"price_to_cf": 16.0},
    )
    pt_wide = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.0,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=130.0,
        wall_street_low=60.0,
        wall_street_high=195.0,
        wall_street_analysts=18,
        consensus=base_cons,
        cycle_val={"years_analyzed": 6, "normalized_pe": 22.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Low",
        stock_metrics={"price_to_cf": 16.0},
    )
    assert pt_tight is not None and pt_wide is not None
    c1_tight = next(a for a in pt_tight["anchors"] if a["id"] == "consensus_1y")
    assert "+1Y rev" in c1_tight["summary"]
    assert pt_tight["confidence"] == "High"
    assert pt_wide["confidence"] == "Medium"
    assert pt_wide["volatility_band_scale"] > pt_tight["volatility_band_scale"]


def test_volatility_band_scaling_and_technical_bear_note(pt_db):
    cons = {"next_year_eps": 5.0, "cur_year_eps": 4.5, "next_year_eps_growth": 0.10, "revision_trend": "Stable"}
    pt_low_vol = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=0.65,
        forward_pe=20.0,
        eps_growth_fwd=0.10,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus=cons,
        cycle_val={"years_analyzed": 5, "normalized_pe": 20.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"week52_low": 90.0, "week52_high": 112.0, "sma_200": 95.0, "price_to_cf": 15.0},
    )
    pt_high_vol = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.85,
        forward_pe=20.0,
        eps_growth_fwd=0.10,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus=cons,
        cycle_val={"years_analyzed": 5, "normalized_pe": 20.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"week52_low": 60.0, "week52_high": 160.0, "sma_200": 95.0, "price_to_cf": 15.0},
    )
    assert pt_low_vol is not None and pt_high_vol is not None
    low_width = pt_low_vol["bull_target"] - pt_low_vol["bear_target"]
    high_width = pt_high_vol["bull_target"] - pt_high_vol["bear_target"]
    assert high_width > low_width * 1.4
    # Low vol bear should trigger technical note near 52W low or 200-DMA if close, let's verify explicit 200-DMA proximity
    pt_sma_check = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=0.65,
        forward_pe=20.0,
        eps_growth_fwd=0.10,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus=cons,
        cycle_val={"years_analyzed": 5, "normalized_pe": 20.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"week52_low": 90.0, "week52_high": 112.0, "sma_200": pt_low_vol["bear_target"], "price_to_cf": 15.0},
    )
    assert pt_sma_check is not None
    assert pt_sma_check["technical_bear_note"] is not None
    assert "200-DMA" in pt_sma_check["technical_bear_note"]


def test_signal_conviction_overlay_and_eco_symmetry(pt_db):
    now_iso = datetime.now(timezone.utc).isoformat()
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        (
            "insider_form4_feed",
            json.dumps({
                "transactions": [
                    {"symbol": "NVTST", "action": "Buy"},
                    {"symbol": "NVTST", "action": "Buy"},
                ]
            }),
            now_iso,
        ),
    )
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        ("memo:NVTST", json.dumps({"verdict": "Strong Buy"}), now_iso),
    )
    pt_db.execute(
        """
        INSERT OR REPLACE INTO youtube_analyses (
            video_id, title, video_url, stance, summary, tickers_json, analyzed_at
        ) VALUES ('vid1', 'Semis Boom', 'https://youtube.com/watch?v=1', 'Bullish', 'Great setup', ?, ?)
        """,
        (json.dumps(["NVTST"]), now_iso),
    )
    pt_db.commit()

    cons = {"next_year_eps": 5.0, "cur_year_eps": 4.2, "next_year_eps_growth": 0.18, "revision_trend": "Stable"}
    pt_bull_sig = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.1,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus=cons,
        cycle_val={"years_analyzed": 6, "normalized_pe": 22.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco={"signal": "Accelerating"},
        cycle_risk_level="Moderate",
        stock_metrics={"eps_actual": 1.40, "eps_estimate": 1.15, "short_interest": 0.02, "price_to_cf": 16.0},
    )
    assert pt_bull_sig is not None
    assert pt_bull_sig["signal_alignment"] == "Supportive"
    assert pt_bull_sig["conviction_score"] >= 75

    # Contracting eco + Bearish signals
    pt_db.execute("DELETE FROM ai_cache WHERE cache_key = 'insider_form4_feed'")
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        ("memo:NVTST", json.dumps({"verdict": "Caution"}), now_iso),
    )
    pt_db.execute("UPDATE youtube_analyses SET stance = 'Bearish' WHERE video_id = 'vid1'")
    pt_db.commit()

    pt_bear_sig = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.1,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus=cons,
        cycle_val={"years_analyzed": 6, "normalized_pe": 22.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco={"signal": "Contracting"},
        cycle_risk_level="Moderate",
        stock_metrics={"eps_actual": 0.80, "eps_estimate": 1.10, "short_interest": 0.18, "price_to_cf": 16.0},
    )
    assert pt_bear_sig is not None
    assert pt_bear_sig["signal_alignment"] == "Cautious"
    assert pt_bear_sig["bear_target"] < pt_bull_sig["bear_target"]
    assert pt_bear_sig["bull_target"] < pt_bull_sig["bull_target"]


def test_price_target_history_score_history_and_calibration(pt_db):
    old_date = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y-%m-%d")
    today_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    stocks_schema.record_score_snapshot(
        pt_db, "NVTST", 78.5, 85.0, "Buy", snapshot_date=old_date, model_base_target=105.0
    )
    stocks_schema.record_price_target_snapshot(
        pt_db,
        "NVTST",
        {
            "current_price": 85.0,
            "bear_target": 72.0,
            "base_target": 105.0,
            "bull_target": 128.0,
            "weighting_regime": "Balanced",
            "confidence": "High",
            "discount_rate": 0.095,
            "signal_alignment": "Supportive",
        },
        snapshot_date=old_date,
    )
    stocks_schema.record_price_target_snapshot(
        pt_db,
        "NVTST",
        {
            "current_price": 100.0,
            "bear_target": 84.0,
            "base_target": 122.0,
            "bull_target": 148.0,
            "weighting_regime": "Growth-Led",
            "confidence": "High",
            "discount_rate": 0.091,
            "signal_alignment": "Supportive",
        },
        snapshot_date=today_date,
    )
    pt_db.commit()

    sh = stocks_schema.get_score_history(pt_db, "NVTST")
    assert len(sh) == 1
    assert sh[0]["model_base_target"] == pytest.approx(105.0)

    pth = stocks_schema.get_price_target_history(pt_db, "NVTST")
    assert len(pth) == 2
    assert pth[0]["date"] == old_date
    assert pth[1]["base_target"] == pytest.approx(122.0)

    # Current price of NVTST is 100.0: within [72, 128], and realized +17.6% >= 0.75 * implied (+23.5% -> 17.6%)
    client = TestClient(main.app)
    resp = client.get("/api/stocks/valuation/calibration?min_age_days=30")
    assert resp.status_code == 200
    cal = resp.json()
    assert cal["evaluated_count"] == 1
    assert cal["within_band_pct"] == pytest.approx(1.0)
    assert cal["hit_base_pct"] == pytest.approx(1.0)
    assert len(cal["by_regime"]) == 1
    assert cal["by_regime"][0]["regime"] == "Balanced"


def test_cyclical_peak_earnings_haircut_and_spinoff_guard(pt_db):
    pt_cyclical = pt_mod._compute_price_target(
        conn=pt_db,
        sym="SNDK_TST",
        current_price=90.0,
        beta=1.35,
        forward_pe=2.9,
        eps_growth_fwd=69.0,
        sector="Technology",
        industry="Computer Hardware",
        wall_street_target=None,
        consensus={
            "next_year_eps": 31.0,
            "cur_year_eps": 30.0,
            "next_year_eps_growth": 0.60,
            "revision_trend": "Stable",
        },
        cycle_val={"years_analyzed": 1, "normalized_pe": 3.1, "median_op_margin": 0.26},
        bs={"fcf_to_net_income": 0.90},
        eco=None,
        cycle_risk_level="Elevated",
        stock_metrics={"price_to_cf": 6.6, "week52_low": 25.0, "week52_high": 294.0},
        durability_score=50,
    )
    assert pt_cyclical is not None
    assert pt_cyclical["peak_cycle_haircut_applied"] is True
    assert pt_cyclical["cyclical_adjustment_note"] is not None
    assert "Peak-cycle" in pt_cyclical["methodology_summary"]
    assert pt_cyclical["bear_target"] < 90.0 < pt_cyclical["base_target"] < 210.0
    assert pt_cyclical["asymmetry_rr"] is not None and pt_cyclical["asymmetry_rr"] > 0

    # Normal Low-risk compounder does not trigger cyclical haircut
    pt_compounder = pt_mod._compute_price_target(
        conn=pt_db,
        sym="NVTST",
        current_price=100.0,
        beta=1.0,
        forward_pe=22.0,
        eps_growth_fwd=0.18,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=125.0,
        consensus={"next_year_eps": 5.2, "cur_year_eps": 4.5, "next_year_eps_growth": 0.16, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 6, "normalized_pe": 21.0, "median_op_margin": 0.25},
        bs={"fcf_to_net_income": 0.95},
        eco=None,
        cycle_risk_level="Low",
        stock_metrics={"price_to_cf": 16.0},
        durability_score=80,
    )
    assert pt_compounder is not None
    assert pt_compounder["peak_cycle_haircut_applied"] is False
    assert pt_compounder["cyclical_adjustment_note"] is None


def test_adr_currency_mismatched_price_to_cf_rejected(pt_db):
    pt_adr = pt_mod._compute_price_target(
        conn=pt_db,
        sym="ADR_TST",
        current_price=210.0,
        beta=0.95,
        forward_pe=14.0,
        eps_growth_fwd=0.08,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus={"next_year_eps": 16.0, "cur_year_eps": 15.0, "next_year_eps_growth": 0.07, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 6, "normalized_pe": 14.5, "median_op_margin": 0.22},
        bs={"fcf_to_net_income": 0.90},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 0.15},
        durability_score=65,
    )
    assert pt_adr is not None
    assert "cash_flow" not in {a["id"] for a in pt_adr["anchors"]}
    assert pt_adr["base_target"] < 450.0


def test_cyclical_and_financial_algo_pt_guardrails(pt_db):
    # FANG-like Energy E&P with +62% rebound EPS growth should NOT get a software-style 22x P/E or 14.5x P/CF
    pt_fang = pt_mod._compute_price_target(
        conn=pt_db,
        sym="FANGTST",
        current_price=175.81,
        beta=1.1,
        forward_pe=7.94,
        eps_growth_fwd=0.621,
        sector="Energy",
        industry="Oil & Gas E&P",
        wall_street_target=None,
        consensus={"next_year_eps": 21.24},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 4.47},
        peer_multiples_override={
            "peer_median_pe": 9.0,
            "peer_median_pcf": 6.6,
            "peer_group_scope": "Industry",
            "peer_count": 10,
        },
    )
    assert pt_fang is not None
    assert pt_fang["base_target"] < 250.0
    c1_fang = next(a for a in pt_fang["anchors"] if a["id"] == "consensus_1y")
    cf_fang = next(a for a in pt_fang["anchors"] if a["id"] == "cash_flow")
    # 21.24 * 12.15 <= 258
    assert c1_fang["implied_price"] <= 21.24 * 12.2 + 0.5
    # 39.33 * 8.58 <= 338
    assert cf_fang["implied_price"] <= (175.81 / 4.47) * 8.6 + 1.0

    # PFG-like Asset Management / Financial should exclude distorted cash_flow anchor and stay near peer P/E
    pt_pfg = pt_mod._compute_price_target(
        conn=pt_db,
        sym="PFGTST",
        current_price=96.95,
        beta=1.0,
        forward_pe=9.40,
        eps_growth_fwd=2.06,
        sector="Financial Services",
        industry="Asset Management",
        wall_street_target=None,
        consensus={"next_year_eps": 10.03},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 3.61, "yield_fwd": 0.03},
        peer_multiples_override={
            "peer_median_pe": 10.6,
            "peer_median_pcf": 8.0,
            "peer_group_scope": "Industry",
            "peer_count": 8,
        },
    )
    assert pt_pfg is not None
    assert "cash_flow" not in {a["id"] for a in pt_pfg["anchors"]}
    c1_pfg = next(a for a in pt_pfg["anchors"] if a["id"] == "consensus_1y")
    assert c1_pfg["implied_price"] <= 10.03 * 14.5 + 0.5
    assert pt_pfg["base_target"] < 160.0


def test_adr_foreign_currency_eps_and_norm_pe_rejected(pt_db):
    # TSM-like ADR with TWD foreign-currency EPS / normalized P/E / P/CF
    pt_tsm = pt_mod._compute_price_target(
        conn=pt_db,
        sym="TSMTST",
        current_price=342.30,
        beta=1.2,
        forward_pe=13.8,
        eps_growth_fwd=0.687,
        sector="Technology",
        industry="Semiconductors",
        wall_street_target=None,
        consensus={"next_year_eps": 780.0, "cur_year_eps": 520.0},
        cycle_val={"years_analyzed": 5, "normalized_pe": 0.45, "median_op_margin": 0.40},
        bs={},
        eco=None,
        cycle_risk_level="Elevated",
        stock_metrics={"price_to_cf": 0.54},
    )
    assert pt_tsm is not None
    anchor_ids = {a["id"] for a in pt_tsm["anchors"]}
    assert "mid_cycle" not in anchor_ids
    assert "cash_flow" not in anchor_ids
    assert pt_tsm["base_target"] < 800.0

    # SONY-like ADR with JPY foreign-currency EPS / P/CF
    pt_sony = pt_mod._compute_price_target(
        conn=pt_db,
        sym="SONYTST",
        current_price=26.34,
        beta=0.95,
        forward_pe=21.5,
        eps_growth_fwd=0.273,
        sector="Technology",
        industry="Consumer Electronics",
        wall_street_target=None,
        consensus={"next_year_eps": 185.0, "cur_year_eps": 160.0},
        cycle_val={"years_analyzed": 5, "normalized_pe": 1.2, "median_op_margin": 0.12},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 0.07},
    )
    assert pt_sony is not None
    sony_ids = {a["id"] for a in pt_sony["anchors"]}
    assert "mid_cycle" not in sony_ids
    assert "cash_flow" not in sony_ids
    assert pt_sony["base_target"] < 60.0

