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
    assert pt["accounting_lens"] == "operating_owner_dcf"
    assert pt["pure_quant_target"] is not None
    assert pt["reverse_dcf"] is not None
    anchor_ids = {a["id"] for a in pt["anchors"]}
    assert "pure_quant_dcf" in anchor_ids
    assert "peer_cross_check" in anchor_ids
    assert pt["cross_checks"]["peer_implied_pt"] is not None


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
    rev_ev = next(e for e in pt_tight["evidence_adjustments"] if e["id"] == "consensus_rev")
    assert "+10.0%" in rev_ev["detail"]
    assert rev_ev["delta_usd"] > 0
    assert pt_tight["confidence"] == "Medium" or pt_tight["confidence"] == "High"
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
    low_rel = (pt_low_vol["bull_target"] - pt_low_vol["bear_target"]) / pt_low_vol["base_target"]
    high_rel = (pt_high_vol["bull_target"] - pt_high_vol["bear_target"]) / pt_high_vol["base_target"]
    assert high_rel > low_rel * 1.4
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
    assert pt_fang["accounting_lens"] == "operating_owner_dcf"
    assert pt_fang["base_target"] < 290.0
    assert pt_fang["cross_checks"]["peer_implied_pt"] is not None

    # PFG-like Asset Management / Financial uses excess-return or restrained DCF and stays sensible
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


def test_ceg_structural_growth_utility_and_durability_capex_logic(pt_db, monkeypatch):
    from app.apps.stocks import durability as dur_mod

    monkeypatch.setattr(dur_mod, "_get_cik_for_symbol", lambda *_args, **_kwargs: None)

    # 1. Equity-comparable normalized_pe avoids double-counting net debt against NOPAT
    class _DummyTicker:
        financials = None
        cashflow = None
        quarterly_balance_sheet = None

    # Test _extract_cycle_valuation leverage handling directly via a minimal fake financials frame
    dates = pd.to_datetime(["2023-12-31", "2024-12-31", "2025-12-31"])
    inc_df = pd.DataFrame(
        {
            dates[0]: [10e9, 1.5e9, 0.2e9, 1.0e9],
            dates[1]: [12e9, 2.0e9, 0.25e9, 1.2e9],
            dates[2]: [15e9, 3.0e9, 0.35e9, 1.8e9],
        },
        index=["Total Revenue", "Operating Income", "Tax Provision", "Pretax Income"],
    )
    t = _DummyTicker()
    t.financials = inc_df
    cv_levered = dur_mod._extract_cycle_valuation(
        "CEGTST",
        t,
        market_cap=80e9,
        forward_pe=18.0,
        force_refresh=True,
        total_debt=40e9,
        total_cash=5e9,
    )
    # Without EV/NOPAT double-count, normalized_pe uses equity market_cap / equity_norm_ni
    # norm_ni = 15e9 * (2/12) * (1 - 0.20) = 2.0e9; int_drag = min(0.9e9, 35e9*0.05*0.8=1.4e9) = 0.9e9
    # equity_norm_ni = 1.1e9 -> normalized_pe ~= 80e9 / 1.1e9 ~= 72.7 (vs old EV/NOPAT ~57.5 or worse at low margin)
    assert cv_levered["normalized_pe"] is not None
    assert cv_levered["normalized_pe"] < 120.0

    # 2. Growth CapEx & structural margin expansion get gentler durability penalties
    cons = {"next_year_eps_growth": 0.45, "revision_trend": "Upgrading", "eps_deceleration_pp": 0.10}
    cv_exp = {
        "op_margin_vs_median_bps": 1400,
        "cycle_pe_premium_pct": 0.45,
        "normalized_pe": 26.0,
        "forward_pe": 17.6,
        "gross_margin_off_peak_bps": 0,
    }
    bs_growth_cx = {"fcf_to_net_income": 0.30, "capex_to_revenue": 0.22, "latest_rev_yoy": 0.30}
    score_growth, _, _, flags_growth = dur_mod._compute_durability_assessment(cons, cv_exp, bs_growth_cx, None)
    assert any(f["id"] == "growth_capex_drag" for f in flags_growth)

    bs_weak_conv = {"fcf_to_net_income": 0.30, "capex_to_revenue": 0.03, "latest_rev_yoy": 0.02}
    cons_weak = {"next_year_eps_growth": 0.02, "revision_trend": "Cutting", "eps_deceleration_pp": -0.30}
    score_weak, _, _, flags_weak = dur_mod._compute_durability_assessment(cons_weak, cv_exp, bs_weak_conv, None)
    assert any(f["id"] == "weak_fcf_conv" for f in flags_weak)
    assert score_growth >= score_weak + 25

    # 3. Structural high-growth utility/IPP isn't crushed by 0.64x haircut or stale pre-AI margins
    pt_ceg = pt_mod._compute_price_target(
        conn=pt_db,
        sym="CEGTST",
        current_price=282.12,
        beta=1.15,
        forward_pe=17.59,
        eps_growth_fwd=0.745,
        sector="Utilities",
        industry="Utilities - Independent Power Producers",
        wall_street_target=None,
        consensus={"next_year_eps": 13.40, "cur_year_eps": 12.44, "revision_trend": "Stable"},
        cycle_val={"years_analyzed": 5, "normalized_pe": 65.0, "median_op_margin": 0.12},
        bs={"fcf_to_net_income": 0.4},
        eco=None,
        cycle_risk_level="High",
        stock_metrics={"price_to_cf": 14.33, "revenue_fwd": 0.454, "lt_debt_to_cap": 0.41},
        peer_multiples_override={
            "peer_median_pe": 14.83,
            "peer_median_pcf": 9.04,
            "peer_group_scope": "Industry/Sector",
            "peer_count": 29,
        },
        durability_score=36,
    )
    assert pt_ceg is not None
    assert pt_ceg["base_target"] > 282.12 * 0.60


def test_hypergrowth_ev_sales_auto_oem_rebound_sndk_and_optionality(pt_db):
    # 1. Pre-profit hypergrowth (ANT-like): EV/Sales anchor fires instead of $8 stub EPS
    pt_ant = pt_mod._compute_price_target(
        conn=pt_db,
        sym="ANTTST",
        current_price=144.53,
        beta=None,
        forward_pe=-370.0,
        eps_growth_fwd=None,
        sector="Technology",
        industry="Software - Application",
        wall_street_target=None,
        consensus={"next_year_eps": 0.50, "cur_year_eps": -9.49, "revision_trend": "Stable"},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={
            "revenue_fwd": 11.27,
            "total_revenue": 35.28e9,
            "market_cap": 1646.9e9,
            "price_to_cf": 278.0,
        },
    )
    assert pt_ant is not None
    assert pt_ant["accounting_lens"] == "hypergrowth_rev_dcf"
    assert pt_ant["valuation_regime_flag"] == "hypergrowth_rev_dcf"
    assert 80.0 < pt_ant["base_target"] < 260.0

    # 2. Auto OEM with captive finance (GM-like): peak haircut triggers, cash_flow excluded, capped OEM multiple
    pt_gm = pt_mod._compute_price_target(
        conn=pt_db,
        sym="GMTST",
        current_price=91.15,
        beta=1.41,
        forward_pe=5.63,
        eps_growth_fwd=1.763,
        sector="Consumer Cyclical",
        industry="Auto Manufacturers",
        wall_street_target=None,
        consensus={"next_year_eps": 14.72, "cur_year_eps": 4.57, "revision_trend": "Stable"},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={
            "price_to_cf": 3.0,
            "debt_to_fcf": 4.58,
            "lt_debt_to_cap": 0.67,
            "revenue_fwd": 0.029,
            "ev_to_ebitda": 9.33,
        },
        peer_multiples_override={
            "peer_median_pe": 15.4,
            "peer_median_pcf": 14.85,
            "peer_group_scope": "Industry/Sector",
            "peer_count": 58,
        },
        durability_score=56,
    )
    assert pt_gm is not None
    assert pt_gm["peak_cycle_haircut_applied"] is True
    assert "cash_flow" not in {a["id"] for a in pt_gm["anchors"]}
    assert pt_gm["base_target"] < 130.0

    # 3. Low-multiple cyclical media rebound (FOX-like): no secular 24x P/E / 35% DCF spike
    pt_fox = pt_mod._compute_price_target(
        conn=pt_db,
        sym="FOXTST",
        current_price=64.40,
        beta=0.60,
        forward_pe=13.08,
        eps_growth_fwd=0.667,
        sector="Communication Services",
        industry="Entertainment",
        wall_street_target=None,
        consensus={"next_year_eps": 4.765, "cur_year_eps": 4.64, "revision_trend": "Stable"},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Low",
        stock_metrics={
            "price_to_cf": 9.68,
            "debt_to_fcf": 6.34,
            "revenue_fwd": 0.223,
            "ev_to_ebitda": 6.55,
        },
        peer_multiples_override={
            "peer_median_pe": 16.29,
            "peer_median_pcf": 14.55,
            "peer_group_scope": "Industry",
            "peer_count": 6,
        },
        durability_score=76,
    )
    assert pt_fox is not None
    assert pt_fox["base_target"] < 95.0

    # 4. Extreme super-cycle memory peak (SNDK-like): tightened peak haircut + capped P/CF
    pt_sndk = pt_mod._compute_price_target(
        conn=pt_db,
        sym="SNDKTST",
        current_price=90.90,
        beta=1.35,
        forward_pe=2.43,
        eps_growth_fwd=69.1,
        sector="Technology",
        industry="Computer Hardware",
        wall_street_target=None,
        consensus={"next_year_eps": 35.48, "cur_year_eps": 15.68, "revision_trend": "Stable"},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Elevated",
        stock_metrics={"price_to_cf": 5.59, "debt_to_fcf": 0.02},
        peer_multiples_override={
            "peer_median_pe": 11.21,
            "peer_median_pcf": 23.17,
            "peer_group_scope": "Industry",
            "peer_count": 6,
        },
        durability_score=50,
    )
    assert pt_sndk is not None
    assert pt_sndk["peak_cycle_haircut_applied"] is True
    assert pt_sndk["base_target"] < 160.0

    # 5. Optionality premium (TSLA-like): flags optionality_premium with explanatory note
    pt_tsla = pt_mod._compute_price_target(
        conn=pt_db,
        sym="TSLATST",
        current_price=393.90,
        beta=1.71,
        forward_pe=167.47,
        eps_growth_fwd=-0.037,
        sector="Consumer Cyclical",
        industry="Auto Manufacturers",
        wall_street_target=None,
        consensus={"next_year_eps": 2.16, "cur_year_eps": 0.91, "revision_trend": "Stable"},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level="Moderate",
        stock_metrics={"price_to_cf": 89.74, "ev_to_ebitda": 132.2},
        durability_score=60,
    )
    assert pt_tsla is not None
    assert pt_tsla["valuation_regime_flag"] == "optionality_premium"
    assert "optionality" in pt_tsla["methodology_summary"].lower()


def test_backfill_excludes_self_from_peer_median(pt_db):
    # Insert 4 auto OEM peers where excluding GMX lifts peer median from ~9.8x to ~13.8x -> triggers peak haircut
    rows = [
        ("GMX", "GMX", "Consumer Cyclical", "Auto Manufacturers", 91.15, 5.63, 3.0, 0.67, 4.58),
        ("FRDX", "FRDX", "Consumer Cyclical", "Auto Manufacturers", 12.50, 6.21, 3.1, 0.70, 5.00),
        ("TMX", "TMX", "Consumer Cyclical", "Auto Manufacturers", 217.0, 13.31, 10.0, 0.30, 2.00),
        ("RACEX", "RACEX", "Consumer Cyclical", "Auto Manufacturers", 405.0, 31.74, 26.8, 0.25, 1.50),
        ("RETX1", "RETX1", "Consumer Cyclical", "Specialty Retail", 100.0, 18.0, 14.0, 0.20, 1.00),
        ("RETX2", "RETX2", "Consumer Cyclical", "Specialty Retail", 100.0, 17.0, 15.0, 0.20, 1.00),
        ("RETX3", "RETX3", "Consumer Cyclical", "Specialty Retail", 100.0, 19.0, 16.0, 0.20, 1.00),
    ]
    pt_db.executemany(
        """
        INSERT INTO stocks (
            symbol, name, sector, industry, is_benchmark, in_watchlist,
            price, pe_fwd, price_to_cf, lt_debt_to_cap, debt_to_fcf, eps_growth_fwd, beta_24m
        ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, 0.10, 1.3)
        """,
        rows,
    )
    pt_db.commit()

    updated = pt_mod.backfill_baseline_price_targets(pt_db, force_non_custom=True, include_upgraded=True)
    assert updated >= 1

    gmx = pt_db.execute("SELECT model_base_target FROM stocks WHERE symbol = 'GMX'").fetchone()
    assert gmx is not None and gmx["model_base_target"] is not None
    # With self excluded, peer_pe=13.81 triggers peak_eps_haircut (0.72x) -> ~$108.67 (vs ~$153 without haircut)
    assert gmx["model_base_target"] < 120.0


def test_economic_dcf_lenses_evidence_bridge_and_reverse_dcf(pt_db):
    from app.apps.stocks import economic_dcf as edcf

    now = datetime.now(timezone.utc)
    recent_iso = (now - timedelta(days=20)).isoformat()
    stale_iso = (now - timedelta(days=300)).isoformat()

    # 1. REIT AFFO lens (CPT-like: crazy GAAP P/E 194x, healthy 13.8x P/CF, 4.4% yield)
    cpt = edcf.compute_economic_valuation(
        conn=pt_db,
        sym="CPTTST",
        current_price=98.0,
        sector="Real Estate",
        industry="REIT - Residential",
        market_cap=10e9,
        forward_pe=194.0,
        price_to_cf=13.8,
        eps_growth_fwd=7.71,
        revenue_fwd=-0.02,
        beta=0.77,
        yield_fwd=0.044,
        payout_ratio=0.80,
        lt_debt_to_cap=0.40,
        debt_to_fcf=6.0,
        eps_estimate=0.5,
        shares_out=100e6,
        profile={"operating_margin": 0.17, "price_to_book": 2.2},
    )
    assert cpt is not None
    assert cpt["accounting_lens"] == "reit_affo"
    assert 60.0 < cpt["final_fair_value"] < 140.0

    # 2. Financials Excess-Return lens (JPM-like)
    jpm = edcf.compute_economic_valuation(
        conn=pt_db,
        sym="JPMTST",
        current_price=306.0,
        sector="Financial Services",
        industry="Banks - Diversified",
        market_cap=850e9,
        forward_pe=11.5,
        price_to_cf=None,
        eps_growth_fwd=0.10,
        revenue_fwd=0.10,
        beta=1.03,
        yield_fwd=0.022,
        payout_ratio=0.30,
        lt_debt_to_cap=0.35,
        debt_to_fcf=None,
        eps_estimate=26.6,
        shares_out=2.77e9,
        profile={"roe": 0.18, "price_to_book": 2.2},
    )
    assert jpm is not None
    assert jpm["accounting_lens"] == "financials_excess_return"
    assert 200.0 < jpm["final_fair_value"] < 400.0

    # 3. Evidence Bridge reconciliation, ±40% cap, and staleness decay (>240d dropped)
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        (
            "filing_brief_latest:EVTST",
            json.dumps({
                "tone": "Bullish",
                "headline": "Record cloud backlog accelerating margin expansion.",
                "segment_highlights": ["Cloud revenue +35% with expanding AI backlog"],
                "generated_at": recent_iso,
            }),
            recent_iso,
        ),
    )
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        (
            "filing_diff_latest:EVTST",
            json.dumps({
                "risk_drift": "Improving",
                "headline": "Pricing power improving and supply chain risks easing.",
                "demand_and_backlog_shifts": ["Strong demand and expanding backlog"],
                "generated_at": recent_iso,
            }),
            recent_iso,
        ),
    )
    pt_db.execute(
        "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, 'test', ?)",
        (
            "call_brief:EVTST",
            json.dumps({
                "management_tone": "Cautious",
                "headline": "Stale cautious tone should expire after 240 days.",
                "generated_at": stale_iso,
            }),
            stale_iso,
        ),
    )
    pt_db.commit()

    ev = edcf.compute_economic_valuation(
        conn=pt_db,
        sym="EVTST",
        current_price=150.0,
        sector="Technology",
        industry="Software - Infrastructure",
        market_cap=200e9,
        forward_pe=20.0,
        price_to_cf=18.0,
        eps_growth_fwd=0.16,
        revenue_fwd=0.16,
        beta=1.05,
        yield_fwd=0.005,
        payout_ratio=0.15,
        lt_debt_to_cap=0.20,
        debt_to_fcf=1.0,
        eps_estimate=7.5,
        shares_out=1.33e9,
        profile={"roe": 0.30, "roa": 0.14, "operating_margin": 0.32, "gross_margin": 0.68},
    )
    assert ev is not None
    ev_ids = {r["id"] for r in ev["evidence_adjustments"]}
    assert "filing_brief" in ev_ids
    assert "filing_diff" in ev_ids
    assert "call_brief" not in ev_ids  # >240d expired
    sum_deltas = round(sum(r["delta_usd"] for r in ev["evidence_adjustments"]), 2)
    assert sum_deltas == pytest.approx(ev["evidence_delta_usd"], abs=0.02)
    assert ev["final_fair_value"] == pytest.approx(ev["pure_quant_target"] + ev["evidence_delta_usd"], abs=0.02)
    assert abs(ev["evidence_delta_pct"]) <= 0.401

    # 4. 5Y Reverse DCF accuracy check (plugging implied_5y_growth_pct back reproduces spot within ~1%)
    rdcf = ev["reverse_dcf"]
    assert rdcf is not None and rdcf["implied_5y_growth_pct"] is not None
    assert rdcf["implied_exit_multiple"] is not None
    g_imp = rdcf["implied_5y_growth_pct"] / 100.0
    m = ev["metric0"]
    pv = 0.0
    r_d = ev["effective_discount_rate"]
    oe_c = 0.76 + (ev["moat_score"] / 100.0) * 0.14
    for t in range(1, 6):
        m *= 1.0 + g_imp
        pv += (m * oe_c) / ((1.0 + r_d) ** t)
    pv += (m * rdcf["assumed_exit_multiple"]) / ((1.0 + r_d) ** 5)
    assert abs(pv - 150.0) / 150.0 < 0.05

    # 5. Optionality Bet market bar label for TSLA-like stock
    tsla_ev = edcf.compute_economic_valuation(
        conn=pt_db,
        sym="TSLAOPT",
        current_price=393.9,
        sector="Consumer Cyclical",
        industry="Auto Manufacturers",
        market_cap=1433e9,
        forward_pe=167.5,
        price_to_cf=89.7,
        eps_growth_fwd=-0.037,
        revenue_fwd=0.078,
        beta=1.71,
        yield_fwd=0.0,
        payout_ratio=0.0,
        lt_debt_to_cap=0.13,
        debt_to_fcf=3.16,
        eps_estimate=2.16,
        shares_out=3.64e9,
        profile={"roe": 0.038, "roa": 0.015, "operating_margin": 0.034, "gross_margin": 0.193},
    )
    assert tsla_ev is not None
    assert tsla_ev["reverse_dcf"]["market_bar_label"] == "Optionality Bet"


def test_durability_loads_company_profile_for_moat_and_financials_lens(pt_db, monkeypatch):
    from app.apps.stocks import durability as dur_mod

    now_iso = datetime.now(timezone.utc).isoformat()
    pt_db.executemany(
        """
        INSERT OR REPLACE INTO stocks (
            symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
            price, market_cap, pe_fwd, eps_growth_fwd, revenue_fwd, beta_24m,
            lt_debt_to_cap, debt_to_fcf, eps_estimate
        ) VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("MOATCO", "MOATCO", "Wide Moat Tech", "Technology", "Software - Infrastructure", 200.0, 900e9, 20.0, 0.16, 0.18, 1.1, 0.15, 1.0, 10.0),
            ("INSCO", "INSCO", "Insurer Test Corp", "Financial Services", "Insurance - Life", 90.0, 60e9, 8.0, 0.10, 0.06, 0.85, 0.35, None, 11.2),
        ],
    )
    pt_db.executemany(
        """
        INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
        VALUES (?, ?, ?)
        """,
        [
            (
                "MOATCO",
                json.dumps({
                    "roe": 0.42,
                    "roa": 0.16,
                    "operating_margin": 0.35,
                    "gross_margin": 0.68,
                    "price_to_book": 8.0,
                    "total_revenue": 250e9,
                }),
                now_iso,
            ),
            (
                "INSCO",
                json.dumps({
                    "roe": 0.18,
                    "roa": 0.01,
                    "operating_margin": 0.10,
                    "gross_margin": 0.30,
                    "price_to_book": 2.1,
                    "total_revenue": 60e9,
                }),
                now_iso,
            ),
        ],
    )
    pt_db.commit()

    class _DummyTicker:
        info = {}

    monkeypatch.setattr(dur_mod.yf, "Ticker", lambda _sym: _DummyTicker())
    monkeypatch.setattr(dur_mod, "_extract_consensus_trajectory", lambda _t: {"revision_trend": "Stable", "cur_year_eps": 9.0, "next_year_eps": 10.5, "next_year_eps_growth": 0.16, "cur_year_rev_growth": 0.14})
    monkeypatch.setattr(dur_mod, "_extract_balance_sheet_signals", lambda _t: {"rev_yoy_trajectory": []})
    monkeypatch.setattr(dur_mod, "_extract_cycle_valuation", lambda *_a, **_kw: {"years_analyzed": 0})
    monkeypatch.setattr(dur_mod, "_get_ecosystem_capex", lambda *_a, **_kw: None)
    monkeypatch.setattr(dur_mod, "_peek_cached_wall_street_details", lambda _s: {})

    moat_res = dur_mod.get_stock_durability(pt_db, "MOATCO", force_refresh=True)
    moat_pt = moat_res.get("price_target")
    assert moat_pt is not None
    assert moat_pt["moat_score"] > 70.0

    fin_res = dur_mod.get_stock_durability(pt_db, "INSCO", force_refresh=True)
    fin_pt = fin_res.get("price_target")
    assert fin_pt is not None
    assert fin_pt["weighting_regime"] == "Financials Excess Return"


