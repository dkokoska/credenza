from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks.durability import _persist_durability_snapshot
from app.apps.stocks.models import PtBuilderInputs, PtMethodInput, PtSotpSegment
from app.apps.stocks.price_target import backfill_baseline_price_targets
from app.apps.stocks.pt_builder import apply_custom_pt_overlay, calculate_pt_preview
from app.core import database


@pytest.fixture
def pt_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    db_file = tmp_path / "test_pt_builder.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    now = "2026-12-16T12:00:00+00:00"
    conn = database.get_connection(db_file)
    try:
        stocks = [
            (
                "ANET",
                "ANET",
                "Arista Networks",
                "Technology",
                "Communication Equipment",
                0,
                1,
                196.89,
                239_000_000_000.0,
                31.3,
                45.6,
                0.30,
                0.28,
                0.35,
                6.04,
                3.73,
                0.0,
                14_000_000_000.0,
                1.2,
                130.0,
                180.0,
                230.0,
                1.5,
                "Moderate",
                78,
                now,
            ),
            (
                "CSCO",
                "CSCO",
                "Cisco Systems",
                "Technology",
                "Communication Equipment",
                0,
                1,
                58.0,
                230_000_000_000.0,
                15.0,
                14.0,
                0.06,
                0.05,
                0.05,
                3.85,
                3.60,
                1.2,
                10_000_000_000.0,
                0.9,
                48.0,
                62.0,
                75.0,
                0.4,
                "Low",
                80,
                now,
            ),
            (
                "JNPR",
                "JNPR",
                "Juniper Networks",
                "Technology",
                "Communication Equipment",
                0,
                1,
                37.0,
                12_000_000_000.0,
                18.0,
                16.0,
                0.08,
                0.07,
                0.08,
                2.05,
                1.80,
                1.8,
                1_200_000_000.0,
                0.95,
                30.0,
                38.0,
                45.0,
                0.14,
                "Moderate",
                65,
                now,
            ),
            (
                "MSFT",
                "MSFT",
                "Microsoft Corp",
                "Technology",
                "Software - Infrastructure",
                0,
                1,
                420.0,
                3_100_000_000_000.0,
                28.0,
                26.0,
                0.18,
                0.16,
                0.20,
                15.0,
                12.5,
                0.4,
                65_000_000_000.0,
                0.95,
                350.0,
                480.0,
                560.0,
                0.86,
                "Low",
                88,
                now,
            ),
            (
                "ORCL",
                "ORCL",
                "Oracle Corp",
                "Technology",
                "Software - Infrastructure",
                0,
                1,
                170.0,
                470_000_000_000.0,
                24.0,
                22.0,
                0.15,
                0.14,
                0.16,
                7.08,
                6.10,
                3.5,
                10_000_000_000.0,
                1.1,
                140.0,
                190.0,
                235.0,
                0.67,
                "Moderate",
                72,
                now,
            ),
            (
                "NEGFCF",
                "NEGFCF",
                "No Free Cash Co",
                "Technology",
                "Software - Infrastructure",
                0,
                1,
                50.0,
                5_000_000_000.0,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                1.3,
                None,
                None,
                None,
                None,
                "High",
                35,
                None,
            ),
        ]
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, pe_fwd, price_to_cf, eps_growth_fwd, revenue_fwd, ebitda_fwd,
                eps_estimate, eps_actual, debt_to_fcf, total_cash, beta_24m,
                model_bear_target, model_base_target, model_bull_target, model_asymmetry_rr,
                cycle_risk_level, durability_score, model_updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            stocks,
        )
        conn.execute(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at)
            VALUES ('ANET', 25, 165.0, 'Core network AI holding', ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, added_at, updated_at)
            VALUES ('ANET', 'pullback', 180.0, 160.0, 220.0, 5000.0, ?, ?)
            """,
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return db_file


def test_pt_builder_cascade_and_peer_groups(pt_env):
    with TestClient(main.app) as client:
        resp = client.get("/api/stocks/pt-builder/ANET")
        assert resp.status_code == 200
        data = resp.json()

        assert data["symbol"] == "ANET"
        assert data["current_price"] == pytest.approx(196.89, abs=0.01)
        assert data["is_custom_published"] is False

        # Cascade checks
        assert data["metrics"]["ntm_eps"]["source"] == "NTM"
        assert data["metrics"]["ntm_eps"]["value"] == pytest.approx(6.04, abs=0.02)
        assert data["metrics"]["fcf_per_share"]["source"] == "TTM Fallback"
        # 196.89 / 45.6 ~= 4.32
        assert data["metrics"]["fcf_per_share"]["value"] == pytest.approx(4.32, abs=0.05)
        assert data["metrics"]["ebitda_per_share"]["source"] == "Unavailable"

        # Peer groups should contain industry & sector groups
        keys = {pg["key"] for pg in data["peer_groups"]}
        assert "industry:Communication Equipment" in keys
        assert "sector:Technology" in keys


def test_pt_builder_blend_reweight_waterfall_and_exceptions():
    inputs = PtBuilderInputs(
        cyclical_haircut_pct=10.0,
        mos_discount_pct=5.0,
        haircut_note="",
        fcf_per_share=5.0,
        fcf_source="TTM Fallback",
        ntm_eps=10.0,
        eps_source="NTM",
        ebitda_per_share=None,
        ebitda_source="Unavailable",
        net_debt_per_share=0.0,
        street_target=None,
        methods=[
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=30.0, target_multiple=30.0),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=30.0, target_multiple=25.0),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=20.0, target_multiple=16.0),
            PtMethodInput(id="street_anchor", label="Street Consensus", enabled=True, weight=20.0, target_multiple=None),
        ],
        bear_spread_pct=20.0,
        bull_spread_pct=25.0,
    )

    out = calculate_pt_preview(current_price=150.0, inputs=inputs, algo_base_pt=165.0, algo_haircut_pct=25.0)

    # FCF implies 150, Fwd P/E implies 250 -> equal weights reweighted 50% / 50% -> raw = 200
    assert out.raw_blended_pt == pytest.approx(200.0, abs=0.05)
    # 200 * (1 - 0.10) = 180
    assert out.after_haircut_pt == pytest.approx(180.0, abs=0.05)
    # 180 * (1 - 0.05) = 171
    assert out.final_base_pt == pytest.approx(171.0, abs=0.05)
    assert out.bear_pt == pytest.approx(136.80, abs=0.05)
    assert out.bull_pt == pytest.approx(213.75, abs=0.05)

    eff_map = {m.id: m.effective_weight_pct for m in out.methods}
    assert eff_map["fcf_multiple"] == pytest.approx(50.0, abs=0.1)
    assert eff_map["forward_pe"] == pytest.approx(50.0, abs=0.1)
    assert eff_map["ev_ebitda"] == 0.0
    assert eff_map["street_anchor"] == 0.0
    assert len(out.waterfall) == 4
    assert len(out.sensitivity.cells) == 5
    assert len(out.sensitivity.cells[0]) == 5

    codes = {e.code for e in out.exceptions}
    assert "USED_TTM_FCF_FALLBACK" in codes
    assert "METHOD_UNAVAILABLE" in codes
    assert "HAIRCUT_WAIVED_WITHOUT_NOTE" in codes

    # Extreme upside & negative FCF & below-price check
    extreme_inputs = PtBuilderInputs(
        fcf_per_share=None,
        fcf_source="Unavailable",
        ntm_eps=20.0,
        eps_source="NTM",
        methods=[
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=100.0, target_multiple=30.0)
        ],
    )
    ext_out = calculate_pt_preview(current_price=100.0, inputs=extreme_inputs)
    ext_codes = {e.code for e in ext_out.exceptions}
    assert "NEGATIVE_OR_MISSING_FCF" in ext_codes
    assert "UPSIDE_ABOVE_150PCT" in ext_codes

    below_inputs = PtBuilderInputs(
        fcf_per_share=1.0,
        fcf_source="NTM",
        ntm_eps=3.0,
        eps_source="NTM",
        methods=[
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=100.0, target_multiple=10.0)
        ],
    )
    below_out = calculate_pt_preview(current_price=100.0, inputs=below_inputs)
    assert "PT_BELOW_PRICE" in {e.code for e in below_out.exceptions}

    empty_inputs = PtBuilderInputs(methods=[])
    empty_out = calculate_pt_preview(current_price=100.0, inputs=empty_inputs)
    assert "NO_ACTIVE_METHODS" in {e.code for e in empty_out.exceptions}


def test_publish_protection_overlay_and_reset(pt_env):
    with TestClient(main.app) as client:
        ctx_resp = client.get("/api/stocks/pt-builder/ANET")
        assert ctx_resp.status_code == 200
        ctx = ctx_resp.json()

        inputs = PtBuilderInputs(**ctx["inputs"])
        inputs.valuation_mode = "multiples"
        inputs.override_group = "sector:Technology"
        inputs.cyclical_haircut_pct = 0.0
        inputs.mos_discount_pct = 10.0
        inputs.haircut_note = "Secular AI networking cycle"
        inputs.thesis_note = "Custom multi-method conviction target"
        inputs.ntm_eps = 7.0
        inputs.eps_source = "Manual Override"
        inputs.fcf_per_share = 5.0
        inputs.fcf_source = "Manual Override"
        inputs.methods = [
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=50.0, target_multiple=50.0),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=50.0, target_multiple=40.0),
        ]
        # Raw: (250 + 280)/2 = 265, MOS 10% -> Base 238.50
        pub_resp = client.post(
            "/api/stocks/pt-builder/ANET/publish",
            json={"inputs": inputs.model_dump()},
        )
        assert pub_resp.status_code == 200
        pub = pub_resp.json()
        assert pub["is_custom_published"] is True
        assert pub["preview"]["final_base_pt"] == pytest.approx(238.50, abs=0.05)

        # Verify custom list endpoint
        custom_list = client.get("/api/stocks/pt-builder/custom").json()
        assert len(custom_list) == 1
        assert custom_list[0]["symbol"] == "ANET"
        assert custom_list[0]["final_base_pt"] == pytest.approx(238.50, abs=0.05)

        # Verify propagation to Watchlist / Portfolio / Pre-Buy
        stocks_resp = client.get("/api/stocks").json()
        anet_summary = next(s for s in stocks_resp if s["symbol"] == "ANET")
        assert anet_summary["model_pt_is_custom"] is True
        assert anet_summary["model_base_target"] == pytest.approx(238.50, abs=0.05)

        port_resp = client.get("/api/portfolio").json()
        anet_holding = next(h for h in port_resp["holdings"] if h["symbol"] == "ANET")
        assert anet_holding["model_pt_is_custom"] is True
        assert anet_holding["model_base_target"] == pytest.approx(238.50, abs=0.05)

        pb_resp = client.get("/api/prebuy").json()
        anet_pb = next(i for i in pb_resp["items"] if i["symbol"] == "ANET")
        assert anet_pb["model_pt_is_custom"] is True
        assert anet_pb["model_base_target"] == pytest.approx(238.50, abs=0.05)

        # Verify overwrite protection on _persist_durability_snapshot and backfill_baseline_price_targets
        conn = database.get_connection(pt_env)
        try:
            _persist_durability_snapshot(
                conn,
                "ANET",
                score=85,
                risk="Low",
                price_target={
                    "current_price": 196.89,
                    "bear_target": 120.0,
                    "base_target": 160.0,
                    "bull_target": 195.0,
                    "asymmetry_rr": 0.0,
                },
                now_iso="2026-12-16T13:00:00+00:00",
            )
            backfill_baseline_price_targets(conn)
            row = conn.execute("SELECT * FROM stocks WHERE symbol = 'ANET'").fetchone()
            assert row["model_pt_is_custom"] == 1
            assert row["model_base_target"] == pytest.approx(238.50, abs=0.05)
            # Durability metadata still updated without clobbering custom PT
            assert row["durability_score"] == 85
            assert row["cycle_risk_level"] == "Low"

            # Verify apply_custom_pt_overlay preserves algo_base_target and overlays Custom PT
            overlaid = apply_custom_pt_overlay(
                conn,
                "ANET",
                196.89,
                {
                    "current_price": 196.89,
                    "bear_target": 130.0,
                    "base_target": 180.0,
                    "bull_target": 230.0,
                    "confidence": "High",
                    "weighting_regime": "Balanced",
                    "anchors": [],
                },
            )
            assert overlaid is not None
            assert overlaid["is_custom"] is True
            assert overlaid["base_target"] == pytest.approx(238.50, abs=0.05)
            assert overlaid["algo_base_target"] == pytest.approx(180.0, abs=0.05)
            assert overlaid["custom_note"] == "Custom multi-method conviction target"
        finally:
            conn.close()

        # Verify Reset to Algo restores Algo PT & clears custom state
        reset_resp = client.delete("/api/stocks/pt-builder/ANET")
        assert reset_resp.status_code == 200
        reset_data = reset_resp.json()
        assert reset_data["is_custom_published"] is False

        custom_after = client.get("/api/stocks/pt-builder/custom").json()
        assert custom_after == []

        stocks_after = client.get("/api/stocks").json()
        anet_after = next(s for s in stocks_after if s["symbol"] == "ANET")
        assert anet_after["model_pt_is_custom"] is False
        assert anet_after["model_base_target"] is not None
        assert anet_after["model_base_target"] != pytest.approx(238.50, abs=0.05)


def test_pt_builder_profile_hydration_real_peers_and_archetypes(pt_env):
    import json

    conn = database.get_connection(pt_env)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES (?, ?, '2026-12-20T00:00:00+00:00')
            """,
            (
                "ANET",
                json.dumps(
                    {
                        "free_cashflow": 6_000_000_000.0,
                        "ev_to_ebitda": 31.5,
                        "total_revenue": 9_000_000_000.0,
                        "price_to_book": 12.0,
                    }
                ),
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES (?, ?, '2026-12-20T00:00:00+00:00')
            """,
            (
                "CSCO",
                json.dumps(
                    {
                        "free_cashflow": 14_000_000_000.0,
                        "ev_to_ebitda": 11.2,
                        "total_revenue": 54_000_000_000.0,
                        "price_to_book": 4.8,
                    }
                ),
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, pe_fwd, eps_growth_fwd, beta_24m, durability_score, cycle_risk_level
            ) VALUES ('JPMX', 'JPMX', 'Test Bank Corp', 'Financial Services', 'Banks - Diversified', 0, 1,
                      120.0, 300_000_000_000.0, 12.0, 0.08, 1.0, 75, 'Low')
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES ('JPMX', ?, '2026-12-20T00:00:00+00:00')
            """,
            (json.dumps({"price_to_book": 1.6, "total_revenue": 150_000_000_000.0}),),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, eps_growth_fwd, revenue_fwd, beta_24m, durability_score, cycle_risk_level
            ) VALUES ('HYGR', 'HYGR', 'Pre-FCF Growth Co', 'Technology', 'Software - Application', 0, 1,
                      80.0, 8_000_000_000.0, 0.35, 0.30, 1.4, 55, 'Low')
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES ('HYGR', ?, '2026-12-20T00:00:00+00:00')
            """,
            (json.dumps({"total_revenue": 1_000_000_000.0, "price_to_book": 8.0}),),
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        # ANET should hydrate true FCF/sh from profile (not OCF proxy), EBITDA/sh, Rev/sh, TBV/sh, and real peer medians
        anet = client.get("/api/stocks/pt-builder/ANET").json()
        assert anet["metrics"]["fcf_per_share"]["source"] == "NTM"
        assert "Profile TTM FCF/sh" in anet["metrics"]["fcf_per_share"]["candidates"][1]["label"]
        assert anet["metrics"]["ebitda_per_share"]["value"] is not None
        assert anet["metrics"]["revenue_per_share"]["value"] is not None
        assert anet["metrics"]["tbv_per_share"]["value"] is not None
        assert anet["multiple_anchors"]["forward_pe"]["peer"] is not None
        # Real peer EV/EBITDA median across ANET(31.5) & CSCO(11.2) = 21.4 (not synthetic 0.72 * pe)
        comm_pg = next(pg for pg in anet["peer_groups"] if pg["key"] == "industry:Communication Equipment")
        assert comm_pg["median_ev_ebitda"] == pytest.approx(21.4, abs=0.2)
        assert comm_pg["median_ev_sales"] > 1.0
        assert comm_pg["median_p_tbv"] > 1.0

        # Financials archetype enables P/TBV lens
        bank = client.get("/api/stocks/pt-builder/JPMX").json()
        assert bank["detected_archetype_key"] == "financials"
        ptbv_m = next(m for m in bank["inputs"]["methods"] if m["id"] == "p_tbv")
        assert ptbv_m["enabled"] is True
        assert ptbv_m["weight"] == pytest.approx(30.0, abs=0.1)

        # Pre-FCF High-Growth enables EV/Sales lens
        hygr = client.get("/api/stocks/pt-builder/HYGR").json()
        assert hygr["detected_archetype_key"] == "high_growth"
        evs_m = next(m for m in hygr["inputs"]["methods"] if m["id"] == "ev_sales")
        assert evs_m["enabled"] is True
        assert evs_m["weight"] == pytest.approx(45.0, abs=0.1)


def test_pt_builder_sbc_expectations_and_outlier_exception():
    # SBC drag >= 20% flags HIGH_SBC_DRAG when not subtracted
    sbc_inputs = PtBuilderInputs(
        fcf_per_share=10.0,
        fcf_source="NTM",
        ntm_eps=10.0,
        eps_source="NTM",
        sbc_per_share=3.0,
        subtract_sbc_from_fcf=False,
        methods=[
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=50.0, target_multiple=20.0),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=50.0, target_multiple=20.0),
        ],
    )
    out = calculate_pt_preview(current_price=150.0, inputs=sbc_inputs, min_upside_pct=18.0, eps_growth_fwd=0.25)
    assert "HIGH_SBC_DRAG" in {e.code for e in out.exceptions}
    assert out.expectations is not None
    assert out.expectations.verdict == "Underpriced Bar"
    assert out.expectations.implied_3y_cagr_for_hurdle_pct is not None

    # Subtracting SBC lowers FCF/sh from 10 -> 7 (140 vs 200 -> blend 170) and clears HIGH_SBC_DRAG
    sbc_inputs.subtract_sbc_from_fcf = True
    adj_out = calculate_pt_preview(current_price=150.0, inputs=sbc_inputs, min_upside_pct=18.0, eps_growth_fwd=0.25)
    assert adj_out.raw_blended_pt == pytest.approx(170.0, abs=0.1)
    assert "HIGH_SBC_DRAG" not in {e.code for e in adj_out.exceptions}

    # Wide dispersion identifies exact outlier lens in action_meta
    disp_inputs = PtBuilderInputs(
        fcf_per_share=10.0,
        fcf_source="NTM",
        ntm_eps=10.0,
        eps_source="NTM",
        ebitda_per_share=10.0,
        ebitda_source="NTM",
        net_debt_per_share=0.0,
        methods=[
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=34.0, target_multiple=10.0),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=33.0, target_multiple=11.0),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=33.0, target_multiple=30.0),
        ],
    )
    disp_out = calculate_pt_preview(current_price=100.0, inputs=disp_inputs)
    disp_exc = next(e for e in disp_out.exceptions if e.code == "WIDE_METHOD_DISPERSION")
    assert disp_exc.action_hint == "drop_outlier_lens"
    assert disp_exc.action_meta is not None
    assert disp_exc.action_meta["outlier_id"] == "ev_ebitda"

    # Rich expectations verdict when hurdle requires way above consensus growth
    rich_out = calculate_pt_preview(current_price=280.0, inputs=sbc_inputs, min_upside_pct=18.0, eps_growth_fwd=0.05)
    assert rich_out.expectations is not None
    assert rich_out.expectations.verdict == "Rich Expectations"


def test_pt_builder_anet_expectations_cap_and_peer_mismatch():
    # Exact ANET scenario: Spot $224.38, Base ~$71-$75 from depressed 11.8x P/E vs 8.4x peers & 47x 5Y median
    anet_inputs = PtBuilderInputs(
        fcf_per_share=3.80,
        fcf_source="NTM",
        ntm_eps=6.04,
        eps_source="NTM",
        ebitda_per_share=5.82,
        ebitda_source="NTM",
        net_debt_per_share=-13.48,
        methods=[
            PtMethodInput(id="fcf_multiple", label="FCF Multiple", enabled=True, weight=40.0, target_multiple=22.3),
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=35.0, target_multiple=11.8),
            PtMethodInput(id="ev_ebitda", label="EV / EBITDA", enabled=True, weight=15.0, target_multiple=9.2),
        ],
    )
    out = calculate_pt_preview(
        current_price=224.38,
        inputs=anet_inputs,
        min_upside_pct=18.0,
        eps_growth_fwd=0.821,
        hist_5y_pe=47.0,
        peer_median_pe=8.4,
    )
    assert out.expectations is not None
    assert out.expectations.verdict == "Rich Expectations"
    assert "25% capped 3Y benchmark" in out.expectations.summary
    mismatch = next((e for e in out.exceptions if e.code == "PEER_MULTIPLE_MISMATCH"), None)
    assert mismatch is not None
    assert mismatch.action_hint == "snap_5y_multiples"


def test_pt_builder_dual_class_hypergrowth_auto_oem_and_optionality(pt_env):
    import json

    conn = database.get_connection(pt_env)
    try:
        # 1. Dual-class share count consistency (FOXX vs FOXAX sharing identical company-wide FCF/rev)
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, market_cap, pe_fwd, eps_growth_fwd, revenue_fwd, beta_24m,
                lt_debt_to_cap, durability_score, cycle_risk_level
            ) VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("FOXX", "FOXX", "Fox Test Corp", "Communication Services", "Entertainment", 64.0, 26_000_000_000.0, 13.1, 0.67, 0.22, 0.60, 0.37, 76, "Low"),
                ("FOXAX", "FOXAX", "Fox Test Corp", "Communication Services", "Entertainment", 72.0, 39_600_000_000.0, 13.1, 0.67, 0.22, 0.60, 0.37, 68, "Moderate"),
                # 2. Pre-profit hypergrowth (ANTX)
                ("ANTX", "ANTX", "Anthropic Test", "Technology", "Software - Application", 144.0, 1_640_000_000_000.0, -200.0, None, 5.0, 1.2, 0.20, 70, "Moderate"),
                # 3. Captive-finance Auto OEM (GMX)
                ("GMX", "GMX", "GM Test Corp", "Consumer Cyclical", "Auto Manufacturers", 91.0, 70_000_000_000.0, 5.6, 1.76, 0.03, 1.4, 0.67, 56, "Moderate"),
            ],
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES (?, ?, '2026-12-20T00:00:00+00:00')
            """,
            [
                ("FOXX", json.dumps({"free_cashflow": 1_200_000_000.0, "total_revenue": 18_000_000_000.0, "ev_to_ebitda": 6.5})),
                ("FOXAX", json.dumps({"free_cashflow": 1_200_000_000.0, "total_revenue": 18_000_000_000.0, "ev_to_ebitda": 7.4})),
                ("ANTX", json.dumps({"total_revenue": 35_000_000_000.0})),
                ("GMX", json.dumps({"free_cashflow": 28_000_000_000.0, "total_revenue": 187_000_000_000.0, "ev_to_ebitda": 9.3})),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        # Dual-class FOXAX and FOXX should share consolidated share count (550M) for per-share revenue & FCF
        foxx = client.get("/api/stocks/pt-builder/FOXX").json()
        foxax = client.get("/api/stocks/pt-builder/FOXAX").json()
        assert foxx["metrics"]["revenue_per_share"]["value"] == pytest.approx(
            foxax["metrics"]["revenue_per_share"]["value"], abs=0.1
        )
        assert foxx["detected_archetype_key"] == "compounder_garp"

        # Pre-profit hypergrowth enables EV/Sales at 80% with growth-scaled multiple & 200% rev growth clamp
        antx = client.get("/api/stocks/pt-builder/ANTX").json()
        assert antx["detected_archetype_key"] == "high_growth"
        evs_m = next(m for m in antx["inputs"]["methods"] if m["id"] == "ev_sales")
        assert evs_m["enabled"] is True
        assert evs_m["weight"] == pytest.approx(80.0, abs=0.1)
        assert evs_m["target_multiple"] >= 15.0
        # TTM rev/sh ~= 35B / (1640B/144) ~= $3.07; +200% clamp => ~$9.22 (well above old +50% $4.61)
        assert antx["metrics"]["revenue_per_share"]["value"] > 8.0

        # Captive-finance Auto OEM disables FCF Multiple & caps Forward P/E / EV-EBITDA
        gmx = client.get("/api/stocks/pt-builder/GMX").json()
        assert gmx["detected_archetype_key"] == "cyclical"
        gm_methods = {m["id"]: m for m in gmx["inputs"]["methods"]}
        assert gm_methods["fcf_multiple"]["enabled"] is False
        assert gm_methods["forward_pe"]["target_multiple"] <= 9.5
        assert gm_methods["ev_ebitda"]["target_multiple"] <= 8.5

    # 4. EXTREME_MULTIPLE_OPTIONALITY exception fires for TSLA-like inputs
    opt_inputs = PtBuilderInputs(
        fcf_per_share=1.4,
        fcf_source="NTM",
        ntm_eps=2.16,
        eps_source="NTM",
        street_target=290.0,
        methods=[
            PtMethodInput(id="forward_pe", label="Forward P/E", enabled=True, weight=100.0, target_multiple=10.0)
        ],
    )
    opt_out = calculate_pt_preview(current_price=393.90, inputs=opt_inputs, forward_pe=167.5)
    opt_exc = next((e for e in opt_out.exceptions if e.code == "EXTREME_MULTIPLE_OPTIONALITY"), None)
    assert opt_exc is not None
    assert opt_exc.action_hint == "blend_street_optionality"


def test_pt_builder_dcf_mode_default_toggle_and_publish(pt_env):
    import json
    from datetime import datetime, timezone

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = database.get_connection(pt_env)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('filing_brief_latest:ANET', ?, 'test', ?)
            """,
            (
                json.dumps(
                    {
                        "form": "10-Q",
                        "tone": "Bullish",
                        "headline": "Strong AI Ethernet demand and expanding backlog",
                        "generated_at": now_iso,
                        "valuation_signals": {
                            "margin_durability": "expanding_structural",
                            "moat_trend": "widening",
                            "growth_confidence": "accelerating",
                            "segment_mix_shift": "positive",
                            "rationale": "Cloud Ethernet mix structurally lifts margins.",
                        },
                    }
                ),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        ctx = client.get("/api/stocks/pt-builder/ANET").json()
        # Unlocked stocks default to DCF + Evidence
        assert ctx["inputs"]["valuation_mode"] == "dcf_evidence"
        dcf = ctx["inputs"]["dcf_inputs"]
        assert dcf is not None
        assert any(ev["id"] == "filing_brief" for ev in dcf["evidence_items"])
        assert ctx["preview"]["dcf_pure_quant_pt"] is not None
        assert ctx["preview"]["reverse_dcf"] is not None

        # Toggling off the filing_brief evidence removes its dollar adjustment
        inputs_with = PtBuilderInputs(**ctx["inputs"])
        out_with = calculate_pt_preview(current_price=ctx["current_price"], inputs=inputs_with)

        inputs_without = PtBuilderInputs(**ctx["inputs"])
        assert inputs_without.dcf_inputs is not None
        inputs_without.dcf_inputs.disabled_evidence_ids = ["filing_brief"]
        out_without = calculate_pt_preview(current_price=ctx["current_price"], inputs=inputs_without)
        assert out_with.dcf_evidence_delta_usd != pytest.approx(out_without.dcf_evidence_delta_usd or 0.0, abs=0.05)
        assert out_with.final_base_pt > out_without.final_base_pt

        # Publish DCF Custom PT and verify saved valuation_mode persists
        inputs_with.mos_discount_pct = 5.0
        inputs_with.thesis_note = "DCF + Evidence conviction lock"
        pub = client.post("/api/stocks/pt-builder/ANET/publish", json={"inputs": inputs_with.model_dump()})
        assert pub.status_code == 200
        pub_data = pub.json()
        assert pub_data["is_custom_published"] is True
        assert pub_data["preview"]["valuation_mode"] == "dcf_evidence"

        reloaded = client.get("/api/stocks/pt-builder/ANET").json()
        assert reloaded["inputs"]["valuation_mode"] == "dcf_evidence"
        assert reloaded["is_custom_published"] is True


def test_pt_builder_sotp_mode_draft_and_publish(pt_env):
    import json

    conn = database.get_connection(pt_env)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stock_company_profiles (symbol, profile_json, updated_at)
            VALUES ('MSFT', ?, '2026-12-20T00:00:00+00:00')
            """,
            (json.dumps({"total_revenue": 240_000_000_000.0, "operating_margin": 0.44}),),
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        draft_resp = client.post("/api/stocks/pt-builder/MSFT/draft-sotp")
        assert draft_resp.status_code == 200
        draft = draft_resp.json()
        assert draft["source"] == "starter_template"
        assert len(draft["segments"]) == 2
        assert draft["shares_out_m"] > 0

        ctx = client.get("/api/stocks/pt-builder/MSFT").json()
        inputs = PtBuilderInputs(**ctx["inputs"])
        inputs.valuation_mode = "sotp"
        inputs.shares_out_m = 1000.0
        inputs.net_debt_per_share = 10.0  # $10B net debt
        inputs.sotp_segments = [
            PtSotpSegment(id="seg_1", name="Cloud", metric_type="revenue", value_b=100.0, multiple=4.0, enabled=True),
            PtSotpSegment(id="seg_2", name="Core", metric_type="ebit", value_b=20.0, multiple=10.0, enabled=True),
        ]
        # Total EV = 400 + 200 = $600B, minus $10B net debt = $590B / 1000M = $590.00/sh
        inputs.mos_discount_pct = 0.0
        inputs.cyclical_haircut_pct = 0.0
        pub = client.post("/api/stocks/pt-builder/MSFT/publish", json={"inputs": inputs.model_dump()})
        assert pub.status_code == 200
        pub_data = pub.json()
        assert pub_data["preview"]["valuation_mode"] == "sotp"
        assert pub_data["preview"]["sotp_total_ev_b"] == pytest.approx(600.0, abs=0.1)
        assert pub_data["preview"]["sotp_equity_b"] == pytest.approx(590.0, abs=0.1)
        assert pub_data["preview"]["final_base_pt"] == pytest.approx(590.0, abs=0.1)


def test_pt_builder_ai_synthesis_precedence_and_clear(pt_env, monkeypatch):
    import json
    from datetime import datetime, timezone
    from app.apps.stocks import pt_builder_ai
    from app.apps.stocks.economic_dcf import _collect_evidence_levers, _load_evidence_inputs

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = database.get_connection(pt_env)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES
              ('filing_brief_latest:MSFT', ?, 'test', ?),
              ('call_brief:MSFT', ?, 'test', ?)
            """,
            (
                json.dumps({"form": "10-Q", "tone": "Bearish", "headline": "Temporary caution", "generated_at": now_iso}),
                now_iso,
                json.dumps({"management_tone": "Cautious", "headline": "Qtr commentary", "generated_at": now_iso}),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(pt_builder_ai, "resolve_gemini_api_key", lambda _conn: "mock-key")
    monkeypatch.setattr(
        pt_builder_ai,
        "call_gemini_json",
        lambda _key, _prompt, temperature=0.2: {
            "g0_delta_pct": 12.0,  # should clamp to 6.0
            "decay_delta": 0.05,
            "hurdle_delta_bps": -40,
            "margin_delta_pct": 2.0,
            "summary": "Cloud backlog outweighs near-term CapEx caution.",
            "drivers": [
                {"label": "Cloud backlog", "direction": "positive", "rationale": "Strong multi-year RPO."}
            ],
        },
    )

    with TestClient(main.app) as client:
        syn_resp = client.post("/api/stocks/pt-builder/MSFT/synthesize-evidence?force_refresh=true")
        assert syn_resp.status_code == 200
        syn_data = syn_resp.json()
        assert syn_data["synthesis"]["g0_delta_pct"] == pytest.approx(6.0, abs=0.01)
        assert syn_data["price_target"] is not None

        conn = database.get_connection(pt_env)
        try:
            ev = _load_evidence_inputs(conn, "MSFT")
            levers = _collect_evidence_levers(ev, {"revision_trend": "Upgrading"}, None)
            ids = {lv["id"] for lv in levers}
            # AI synthesis takes precedence over raw text briefs/calls while preserving quantitative consensus_rev
            assert "ai_synthesis" in ids
            assert "filing_brief" not in ids
            assert "call_brief" not in ids
            assert "consensus_rev" in ids
        finally:
            conn.close()

        # DELETE reverts cleanly back to deterministic raw briefs
        del_resp = client.delete("/api/stocks/pt-builder/MSFT/synthesize-evidence")
        assert del_resp.status_code == 200
        assert del_resp.json()["cleared"] is True

        conn = database.get_connection(pt_env)
        try:
            ev2 = _load_evidence_inputs(conn, "MSFT")
            levers2 = _collect_evidence_levers(ev2, {"revision_trend": "Upgrading"}, None)
            ids2 = {lv["id"] for lv in levers2}
            assert "ai_synthesis" not in ids2
            assert "filing_brief" in ids2
            assert "call_brief" in ids2
        finally:
            conn.close()


def test_economic_dcf_structured_valuation_signals(pt_env):
    import json
    from datetime import datetime, timezone
    from app.apps.stocks.economic_dcf import _collect_evidence_levers, _load_evidence_inputs

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = database.get_connection(pt_env)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('filing_brief_latest:ANET', ?, 'test', ?)
            """,
            (
                json.dumps(
                    {
                        "form": "10-Q",
                        "tone": "Neutral",
                        "headline": "Headline neutral but structured signals show cyclical peak",
                        "generated_at": now_iso,
                        "valuation_signals": {
                            "margin_durability": "cyclical_peak",
                            "moat_trend": "eroding",
                            "growth_confidence": "decelerating",
                            "segment_mix_shift": "negative",
                            "rationale": "Peak cycle pricing expected to normalize.",
                        },
                    }
                ),
                now_iso,
            ),
        )
        conn.commit()
        ev = _load_evidence_inputs(conn, "ANET")
        levers = _collect_evidence_levers(ev, {}, None)
        fb_lever = next(lv for lv in levers if lv["id"] == "filing_brief")
        assert fb_lever["sentiment"] == "negative"
        assert fb_lever["g0_delta"] < 0
        assert fb_lever["margin_delta"] < 0
        assert fb_lever["hurdle_delta"] > 0
        assert "Peak cycle pricing" in fb_lever["detail"]
    finally:
        conn.close()


def test_economic_dcf_megacap_fortress_beta_cap():
    from app.apps.stocks.economic_dcf import compute_pure_quant_dcf

    base_kwargs = dict(
        current_price=200.0,
        sector="Technology",
        industry="Software - Infrastructure",
        forward_pe=20.0,
        price_to_cf=18.0,
        eps_growth_fwd=0.18,
        revenue_fwd=0.15,
        beta=2.5,
        yield_fwd=0.0,
        payout_ratio=0.0,
        lt_debt_to_cap=0.20,
        debt_to_fcf=1.5,
        eps_estimate=10.0,
        shares_out=1_000_000_000.0,
        profile={
            "roa": 0.14,
            "roe": 0.28,
            "operating_margin": 0.25,
            "gross_margin": 0.58,
            "total_revenue": 150_000_000_000.0,
        },
        macro={"ten_year_yield": 0.042},
    )
    mega = compute_pure_quant_dcf(market_cap=650_000_000_000.0, **base_kwargs)
    small = compute_pure_quant_dcf(market_cap=20_000_000_000.0, **base_kwargs)
    semi_kwargs = {**base_kwargs, "industry": "Semiconductors"}
    semi_mega = compute_pure_quant_dcf(market_cap=650_000_000_000.0, **semi_kwargs)
    assert mega is not None and small is not None and semi_mega is not None
    assert mega["r_disc"] <= 0.115
    assert small["r_disc"] > mega["r_disc"] + 0.015
    assert semi_mega["r_disc"] > mega["r_disc"] + 0.015
    assert mega["fair_value"] > small["fair_value"]


def test_economic_dcf_gaap_eps_comp_distortion_guard():
    from app.apps.stocks.economic_dcf import compute_pure_quant_dcf

    common = dict(
        current_price=60.0,
        sector="Technology",
        industry="Software - Application",
        market_cap=120_000_000_000.0,
        forward_pe=14.0,
        price_to_cf=12.0,
        eps_growth_fwd=-0.92,
        beta=1.25,
        yield_fwd=0.0,
        payout_ratio=0.0,
        lt_debt_to_cap=0.35,
        debt_to_fcf=2.2,
        eps_estimate=4.3,
        shares_out=2_000_000_000.0,
        profile={
            "roa": 0.065,
            "roe": 0.13,
            "operating_margin": 0.12,
            "gross_margin": 0.41,
            "total_revenue": 56_000_000_000.0,
        },
        macro={"ten_year_yield": 0.042},
    )
    growing = compute_pure_quant_dcf(revenue_fwd=0.096, **common)
    flat = compute_pure_quant_dcf(revenue_fwd=0.01, **common)
    assert growing is not None and flat is not None
    assert growing["g0"] >= 0.07
    assert growing["fair_value"] > flat["fair_value"] * 1.25
