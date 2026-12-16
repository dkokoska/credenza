from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks.durability import _persist_durability_snapshot
from app.apps.stocks.models import PtBuilderInputs, PtMethodInput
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
