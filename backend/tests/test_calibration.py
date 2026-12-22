import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks.models import PtBuilderInputs, PtMethodInput
from app.apps.stocks.pt_builder import calculate_pt_preview
from app.apps.stocks.scoring import build_scoring_context, score_stock
from app.core import database


@pytest.fixture
def calib_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    db_file = tmp_path / "test_calibration.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    now = "2026-12-17T12:00:00+00:00"
    conn = database.get_connection(db_file)
    try:
        stocks = [
            # Financial / Bank: FCF & EV/EBITDA should be disabled automatically
            (
                "JPM",
                "JPM",
                "JPMorgan Chase",
                "Financial Services",
                "Banks—Diversified",
                0,
                1,
                210.0,
                590_000_000_000.0,
                12.5,
                11.5,
                0.08,
                0.06,
                0.07,
                16.8,
                15.9,
                1.1,
                20_000_000_000.0,
                0.95,
                180.0,
                245.0,
                290.0,
                1.4,
                "Moderate",
                84,
                75.0,
                "Buy",
                now,
            ),
            # Tech peers + falling-knife candidate
            (
                "MSFT",
                "MSFT",
                "Microsoft Corp",
                "Technology",
                "Software—Infrastructure",
                0,
                1,
                420.0,
                3_100_000_000_000.0,
                30.0,
                26.0,
                0.17,
                0.15,
                0.18,
                14.0,
                12.8,
                0.4,
                75_000_000_000.0,
                0.92,
                360.0,
                510.0,
                590.0,
                2.25,
                "Low",
                90,
                78.0,
                "Buy",
                now,
            ),
            (
                "ORCL",
                "ORCL",
                "Oracle Corp",
                "Technology",
                "Software—Infrastructure",
                0,
                1,
                180.0,
                490_000_000_000.0,
                28.0,
                24.0,
                0.12,
                0.10,
                0.12,
                6.4,
                5.9,
                1.8,
                11_000_000_000.0,
                1.05,
                150.0,
                200.0,
                240.0,
                1.1,
                "Low",
                76,
                71.0,
                "Buy",
                now,
            ),
            (
                "NOW",
                "NOW",
                "ServiceNow",
                "Technology",
                "Software—Infrastructure",
                0,
                1,
                920.0,
                190_000_000_000.0,
                46.0,
                40.0,
                0.24,
                0.21,
                0.25,
                20.0,
                18.0,
                0.5,
                9_000_000_000.0,
                1.15,
                780.0,
                1080.0,
                1250.0,
                1.8,
                "Low",
                86,
                74.0,
                "Buy",
                now,
            ),
            (
                "XOM",
                "XOM",
                "Exxon Mobil",
                "Energy",
                "Oil & Gas Integrated",
                0,
                1,
                115.0,
                480_000_000_000.0,
                13.0,
                8.5,
                0.06,
                0.04,
                0.05,
                8.8,
                8.2,
                0.9,
                25_000_000_000.0,
                0.90,
                95.0,
                105.0,
                130.0,
                0.0,
                "Elevated",
                72,
                68.0,
                "Buy",
                now,
            ),
        ]
        conn.executemany(
            """
            INSERT INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, pe_fwd, price_to_cf, eps_growth_fwd, revenue_fwd, ebitda_fwd,
                eps_estimate, eps_actual, debt_to_fcf, total_cash, beta_24m,
                model_bear_target, model_base_target, model_bull_target, model_asymmetry_rr,
                cycle_risk_level, durability_score, composite_score, signal_tier, last_updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            stocks,
        )
        # Seed moving averages and weak momentum on ORCL for falling-knife check
        conn.execute(
            "UPDATE stocks SET sma_50 = 195.0, sma_200 = 205.0, rsi_14 = 33.0, perf_3m = -0.22, durability_score = 42 WHERE symbol = 'ORCL'"
        )
        # Portfolio holding missing PT vs Pre-Buy below spot
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, updated_at) VALUES ('JPM', 25, 190.0, ?)",
            (now,),
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, added_at, updated_at)
            VALUES ('XOM', 'ready', 112.0, 96.0, 125.0, 5000.0, ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, added_at, updated_at)
            VALUES ('ORCL', 'pullback', 165.0, 145.0, 195.0, 4000.0, ?, ?)
            """,
            (now, now),
        )
        stale_ts = "2026-09-01T12:00:00+00:00"
        orcl_inputs = PtBuilderInputs(
            cyclical_haircut_pct=0.0,
            mos_discount_pct=5.0,
            ntm_eps=6.4,
            eps_source="NTM",
            street_target=230.0,
            methods=[PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=100.0, target_multiple=23.4)],
        )
        conn.execute(
            """
            INSERT INTO custom_price_targets (
                symbol, updated_at, payload_json, raw_pt, final_base_pt, bear_pt, bull_pt,
                asymmetry_rr, override_group, cyclical_haircut_pct, mos_discount_pct,
                haircut_note, thesis_note
            ) VALUES ('ORCL', ?, ?, 150.0, 150.0, 120.0, 185.0, 0.0, 'sector:Technology', 0.0, 5.0, '', 'Stale test PT')
            """,
            (stale_ts, orcl_inputs.model_dump_json()),
        )
        conn.execute(
            "UPDATE stocks SET model_base_target = 150.0, model_pt_is_custom = 1, model_updated_at = ? WHERE symbol = 'ORCL'",
            (stale_ts,),
        )
        # Seed cached Contraction macro regime so Macro MOS and Macro Tilt trigger deterministically
        macro_payload = {
            "quadrant": "Contraction",
            "composite_score": -35,
            "action_posture": {
                "favored_sectors": ["Healthcare", "Utilities", "Consumer Defensive"],
                "headwind_sectors": ["Energy", "Technology", "Consumer Cyclical"],
            },
        }
        conn.execute(
            """
            INSERT INTO macro_regime_history (
                market_date_et, captured_at, composite_score, quadrant, drift_target,
                regime_label, liquidity_score, credit_score, growth_score,
                positioning_score, cross_asset_score, payload_json
            ) VALUES (?, ?, -35, 'Contraction', 'Contraction', 'Contraction', -30, -35, -40, -25, -30, ?)
            """,
            ("2026-12-17", now, json.dumps(macro_payload)),
        )
        conn.execute(
            """
            INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('macro_horizon_snapshot', ?, 'test', ?)
            """,
            (json.dumps(macro_payload), now),
        )
        conn.commit()
    finally:
        conn.close()
    return db_file


def test_hurdle_max_buy_solver_and_archetypes(calib_env):
    inputs = PtBuilderInputs(
        cyclical_haircut_pct=0.0,
        mos_discount_pct=0.0,
        fcf_per_share=10.0,
        fcf_source="NTM",
        ntm_eps=10.0,
        eps_source="NTM",
        methods=[
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=100.0, target_multiple=12.0),
        ],
        bear_spread_pct=25.0,
        bull_spread_pct=25.0,
    )
    # Final Base = $120, Bear = $90.
    # For min_upside=18% -> p_up = 120 / 1.18 = 101.69
    # For min_rr=1.75 -> p_rr = (120 + 1.75 * 90) / 2.75 = 277.5 / 2.75 = 100.91 (binding)
    out = calculate_pt_preview(
        current_price=100.0,
        inputs=inputs,
        min_upside_pct=18.0,
        min_asymmetry_rr=1.75,
    )
    assert out.hurdle_max_buy_price == pytest.approx(100.91, abs=0.02)
    assert out.hurdle_limiting_factor == "rr"
    assert out.hurdle_clears_now is True

    with TestClient(main.app) as client:
        # Bank / Financials auto-archetype disables FCF & EV/EBITDA
        jpm = client.get("/api/stocks/pt-builder/JPM").json()
        assert jpm["detected_archetype_key"] == "financials"
        method_map = {m["id"]: m for m in jpm["inputs"]["methods"]}
        assert method_map["fcf_multiple"]["enabled"] is False
        assert method_map["ev_ebitda"]["enabled"] is False
        assert method_map["p_tbv"]["enabled"] is True
        assert method_map["p_tbv"]["weight"] == pytest.approx(30.0, abs=0.1)
        assert method_map["forward_pe"]["weight"] == pytest.approx(55.0, abs=0.1)

        # Cyclical Energy stock during Contraction gets +8% Contraction + +4% Headwind = +12% Macro MOS default
        xom = client.get("/api/stocks/pt-builder/XOM").json()
        assert xom["detected_archetype_key"] == "cyclical"
        assert xom["macro_quadrant"] == "Contraction"
        assert xom["macro_sector_stance"] == "headwind"
        assert xom["macro_mos_suggested_pct"] == pytest.approx(12.0, abs=0.1)
        assert xom["inputs"]["mos_discount_pct"] == pytest.approx(12.0, abs=0.1)

        # Audit queue route works without being shadowed by /{symbol}
        audit_resp = client.get("/api/stocks/pt-builder/audit")
        assert audit_resp.status_code == 200
        audit_syms = {item["symbol"]: item for item in audit_resp.json()}
        assert "ORCL" in audit_syms
        assert {"stale_custom", "wide_street_divergence", "below_spot"}.issubset(set(audit_syms["ORCL"]["flags"]))


def test_scoring_calibration_preview_and_history_audit(calib_env):
    conn = database.get_connection(calib_env)
    try:
        ctx = build_scoring_context(conn)
        msft_row = dict(conn.execute("SELECT * FROM stocks WHERE symbol = 'MSFT'").fetchone())
        orcl_row = dict(conn.execute("SELECT * FROM stocks WHERE symbol = 'ORCL'").fetchone())
    finally:
        conn.close()

    base_cfg = {
        "weights": {"valuation": 30, "growth": 25, "health": 20, "technical": 25},
        "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
        "scoring_rules": {
            "sector_relative_valuation": True,
            "sector_relative_blend": 0.5,
            "pt_alignment_enabled": True,
            "pt_alignment_max_pts": 5.0,
            "macro_tilt_enabled": True,
            "macro_tilt_max_pts": 3.0,
            "falling_knife_guard_enabled": True,
            "falling_knife_penalty_pts": 4.0,
        },
    }
    msft_scored = score_stock(msft_row, base_cfg, context=ctx)
    orcl_scored = score_stock(orcl_row, base_cfg, context=ctx)

    msft_metrics = {b["metric"]: b for b in msft_scored["score_breakdown"]}
    assert "pt_alignment" in msft_metrics
    assert msft_metrics["pt_alignment"]["contribution"] > 0  # +21.4% upside & 2.25x R/R clears hurdle
    assert msft_metrics["macro_tilt"]["contribution"] == pytest.approx(-3.0, abs=0.1)  # Tech headwind in Contraction

    orcl_metrics = {b["metric"]: b for b in orcl_scored["score_breakdown"]}
    assert "falling_knife_guard" in orcl_metrics
    assert orcl_metrics["falling_knife_guard"]["contribution"] == pytest.approx(-4.0, abs=0.1)

    with TestClient(main.app) as client:
        # Read-only What-If Calibration Preview does not mutate stored scores
        pre_before = client.get("/api/stocks/MSFT").json()["stock"]["composite_score"]
        preview = client.post(
            "/api/settings/scoring-preview",
            json={
                "weights": {"valuation": 40, "growth": 25, "health": 20, "technical": 15},
                "thresholds": {"strong_buy": 78, "buy": 62, "hold": 45},
                "scoring_rules": base_cfg["scoring_rules"],
            },
        )
        assert preview.status_code == 200
        pdata = preview.json()
        assert pdata["total_scored"] == 5
        assert any(m["symbol"] == "JPM" for m in pdata["portfolio_movers"])
        assert any(m["symbol"] == "XOM" for m in pdata["prebuy_movers"])

        pre_after = client.get("/api/stocks/MSFT").json()["stock"]["composite_score"]
        assert pre_after == pre_before

        # Saving settings logs scoring_rules changes cleanly
        save_resp = client.put(
            "/api/settings",
            json={
                "weights": {"valuation": 30, "growth": 25, "health": 20, "technical": 25},
                "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
                "scoring_rules": {
                    **base_cfg["scoring_rules"],
                    "macro_tilt_enabled": False,
                },
                "refresh_interval_minutes": 15,
            },
        )
        assert save_resp.status_code == 200
        ov = client.get("/api/settings/scoring-overview").json()
        assert ov["current"]["scoring_rules"]["macro_tilt_enabled"] is False
        assert "Macro Tilt OFF" in ov["history"][0]["summary"]
