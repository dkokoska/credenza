from datetime import datetime, timedelta, timezone
import json
from typing import Dict

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.stocks import markets as stocks_markets
from app.apps.stocks import portfolio as stocks_portfolio
from app.apps.stocks import tactical
from app.core import database, metis_agent


@pytest.fixture
def tactical_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_tactical.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.init_db(db_path)
    stocks_markets._CACHE["ts"] = None
    stocks_markets._CACHE["data"] = None
    stocks_markets._CACHE["frames"] = None

    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        soon_date = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
        far_date = (datetime.now(timezone.utc) + timedelta(days=45)).strftime("%Y-%m-%d")

        # Benchmark row
        conn.execute(
            """
            INSERT INTO stocks (symbol, name, is_benchmark, in_watchlist, price, change_pct, rsi_14, sma_20, sma_50, sma_200, last_updated)
            VALUES ('COMP:IND', 'Nasdaq Composite', 1, 0, 21000.0, -0.025, 36.0, 22000.0, 22500.0, 21500.0, ?)
            """,
            (now_iso,),
        )

        # 1. Falling knife quality washout (e.g. CRM-like setup below 20/50/200 DMA)
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                model_bear_target, model_base_target, model_bull_target, durability_score,
                next_earnings_date, last_updated
            ) VALUES (
                'CRMT', 'CloudCRM Test', 'Technology', 0, 1, 167.5, -0.045,
                8000000, 5000000, 166.0, 175.0, 240.0,
                1.1, 1.1, 25.4, 185.0, 195.0, 210.0, -1.8,
                72.0, 84.0, 74.0, 78.0, 35.0,
                162.0, 235.0, 280.0, 82,
                ?, ?
            )
            """,
            (far_date, now_iso),
        )

        # 2. Stabilized 200-DMA reversal + insider buy confluence (high CLV, high volume)
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                model_bear_target, model_base_target, model_bull_target, durability_score,
                next_earnings_date, last_updated
            ) VALUES (
                'AMZT', 'Commerce Test', 'Consumer Discretionary', 0, 1, 249.5, 0.008,
                60000000, 35000000, 241.0, 251.0, 290.0,
                1.25, 1.15, 42.0, 246.0, 248.0, 248.5, 0.35,
                76.0, 75.0, 78.0, 80.0, 68.0,
                235.0, 315.0, 355.0, 85,
                ?, ?
            )
            """,
            (far_date, now_iso),
        )

        # 3. Stock with imminent earnings within 3 days
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                model_bear_target, model_base_target, model_bull_target, durability_score,
                next_earnings_date, last_updated
            ) VALUES (
                'EARN', 'Imminent Earnings Co', 'Industrials', 0, 1, 100.0, -0.055,
                4000000, 2000000, 99.0, 105.0, 130.0,
                1.0, 1.0, 28.0, 108.0, 112.0, 101.0, -0.9,
                70.0, 78.0, 70.0, 72.0, 42.0,
                96.0, 132.0, 150.0, 74,
                ?, ?
            )
            """,
            (soon_date, now_iso),
        )

        # 4. Extended overbought stock (not a bargain)
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                last_updated
            ) VALUES (
                'HYPE', 'Overbought AI Test', 'Technology', 0, 1, 300.0, 0.025,
                5000000, 4500000, 294.0, 301.0, 302.0,
                3.2, 1.4, 76.0, 265.0, 240.0, 200.0, 2.5,
                64.0, 30.0, 82.0, 70.0, 75.0,
                ?
            )
            """,
            (now_iso,),
        )

        # Cached Form 4 insider purchase for AMZT
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('insider_form4_feed', ?, 'sec', ?)
            """,
            (
                json.dumps(
                    {
                        "transactions": [
                            {"symbol": "AMZT", "action": "Buy", "shares": 5000, "value": 1245000}
                        ]
                    }
                ),
                now_iso,
            ),
        )

        # Stage CRMT in prebuy for tranche modal / guard check
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, notes, added_at, updated_at)
            VALUES ('CRMT', 'ready', 175.0, 150.0, 235.0, 25000.0, 'Starter test', ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return db_path, TestClient(main.app)


def _make_ohlcv_series(closes: list[float], *, clv: float = 0.5, vol_mult: float = 1.0) -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp.now("UTC").normalize(), periods=len(closes), freq="B")
    rows = []
    for i, c in enumerate(closes):
        span = max(0.5, c * 0.02)
        if i == len(closes) - 1:
            lo = c - clv * span
            hi = lo + span
        else:
            lo = c - 0.5 * span
            hi = c + 0.5 * span
        v = 10_000_000.0 * (vol_mult if i == len(closes) - 1 else 1.0)
        rows.append({"Open": c, "High": hi, "Low": lo, "Close": c, "Volume": v})
    return pd.DataFrame(rows, index=idx)


def test_tactical_horizon_bullish_vs_bearish_and_nan_safety(tactical_db):
    db_path, _ = tactical_db
    conn = database.get_connection(db_path)
    try:
        # Scenario A: Bullish Capitulation Springboard (above 200D SPY pullback + VIX/VIX3M exhaustion hook + absorption)
        n = 90
        spy_bull = [500.0 + i * 0.8 for i in range(n - 3)] + [570.0, 562.0, 558.0]
        vix_bull = [16.0] * (n - 2) + [29.0, 27.5]
        vix3m_bull = [18.0] * (n - 2) + [26.0, 25.6]  # ratio drops 1.115 -> 1.074 (hook down!)
        hyg_bull = [78.0] * (n - 6) + [78.0, 78.1, 78.2, 78.3, 78.4, 78.5]
        ief_bull = [95.0] * n
        rsp_bull = [170.0] * (n - 6) + [170.0, 170.2, 170.4, 170.6, 170.8, 171.0]
        jpy_bull = [152.0] * (n - 3) + [152.0, 152.8, 153.5]
        tnx_bull = [4.25] * (n - 3) + [4.25, 4.18, 4.12]

        frames_bull: Dict[str, pd.DataFrame] = {
            "SPY": _make_ohlcv_series(spy_bull, clv=0.82, vol_mult=1.6),
            "^VIX": _make_ohlcv_series(vix_bull),
            "^VIX3M": _make_ohlcv_series(vix3m_bull),
            "HYG": _make_ohlcv_series(hyg_bull),
            "IEF": _make_ohlcv_series(ief_bull),
            "RSP": _make_ohlcv_series(rsp_bull),
            "JPY=X": _make_ohlcv_series(jpy_bull),
            "^TNX": _make_ohlcv_series(tnx_bull),
        }
        out_bull = tactical.compute_tactical_horizon(conn, frames=frames_bull)
        assert -100 <= out_bull["composite_score"] <= 100
        assert out_bull["composite_score"] >= 20
        assert out_bull["tone"] == "bullish"
        assert len(out_bull["sub_signals"]) == 6
        json.dumps(out_bull, allow_nan=False)

        # Scenario B: Bearish Liquidation (below 200D slide + rising VIX inversion + weak CLV + JPY carry shock)
        spy_bear = [600.0 - i * 1.1 for i in range(n - 4)] + [505.0, 501.0, 504.0, 495.0]
        vix_bear = [18.0] * (n - 2) + [24.0, 31.0]
        vix3m_bear = [20.0] * (n - 2) + [23.5, 27.5]  # rising inversion -> 1.127
        hyg_bear = [78.0] * (n - 6) + [78.0, 77.5, 77.0, 76.4, 75.8, 75.0]
        rsp_bear = [170.0] * (n - 6) + [170.0, 168.5, 167.0, 165.5, 164.0, 162.5]
        jpy_bear = [155.0] * (n - 3) + [155.0, 153.0, 151.0]  # sharp yen carry unwind
        tnx_bear = [4.10] * (n - 3) + [4.10, 4.18, 4.26]     # +16 bps 2d rate shock

        frames_bear: Dict[str, pd.DataFrame] = {
            "SPY": _make_ohlcv_series(spy_bear, clv=0.08, vol_mult=1.5),
            "^VIX": _make_ohlcv_series(vix_bear),
            "^VIX3M": _make_ohlcv_series(vix3m_bear),
            "HYG": _make_ohlcv_series(hyg_bear),
            "IEF": _make_ohlcv_series(ief_bull),
            "RSP": _make_ohlcv_series(rsp_bear),
            "JPY=X": _make_ohlcv_series(jpy_bear),
            "^TNX": _make_ohlcv_series(tnx_bear),
        }
        out_bear = tactical.compute_tactical_horizon(conn, frames=frames_bear)
        assert out_bear["composite_score"] <= -30
        assert out_bear["tone"] == "bearish"
        assert out_bear["tranche_guidance"] in {"half_tranche", "starter_third"}
        json.dumps(out_bear, allow_nan=False)

        # Scenario C: Offline SQLite-only fallback (no network frames) + flat High==Low NaN guard
        flat_frame = _make_ohlcv_series([500.0] * 10, clv=0.5)
        flat_frame["High"] = flat_frame["Low"]
        out_offline = tactical.compute_tactical_horizon(conn, frames={"SPY": flat_frame})
        assert -100 <= out_offline["composite_score"] <= 100
        assert len(out_offline["sub_signals"]) == 6
        json.dumps(out_offline, allow_nan=False)
    finally:
        conn.close()


def test_bargain_radar_knife_guard_and_endpoint_precedence(tactical_db):
    db_path, client = tactical_db
    conn = database.get_connection(db_path)
    try:
        outlook = tactical.compute_tactical_horizon(conn)
        radar = tactical.scan_bargain_radar(conn, tactical_outlook=outlook, limit=15)
        by_sym = {b["symbol"]: b for b in radar["bargains"]}

        assert "AMZT" in by_sym
        assert "CRMT" in by_sym
        assert "EARN" in by_sym
        assert "HYPE" not in by_sym  # overbought/expensive must be excluded

        # AMZT should be flagged stabilized with volume absorption / floor / insider triggers
        assert by_sym["AMZT"]["knife_status"] == "stabilized"
        amzt_keys = {t["key"] for t in by_sym["AMZT"]["triggers"]}
        assert "capitulation_reversal" in amzt_keys
        assert "insider_floor" in amzt_keys

        # CRMT is a Falling Knife Quality Washout -> warns against full size
        assert by_sym["CRMT"]["knife_status"] == "falling_knife"
        crmt_keys = {t["key"] for t in by_sym["CRMT"]["triggers"]}
        assert "quality_washout" in crmt_keys

        guard_crmt = tactical.evaluate_symbol_entry_guard(conn, "CRMT", tactical_outlook=outlook)
        assert guard_crmt["should_warn_full_size"] is True
        assert guard_crmt["recommended_tranche_fraction"] <= 0.5

        guard_earn = tactical.evaluate_symbol_entry_guard(conn, "EARN", tactical_outlook=outlook)
        assert guard_earn["earnings_days"] is not None
        assert guard_earn["should_warn_full_size"] is True
    finally:
        conn.close()

    # Endpoint route precedence test (must NOT be shadowed by /api/stocks/{symbol})
    resp = client.get("/api/stocks/tactical-signals?live_markets=false&symbol=CRMT&limit=10")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["tactical_outlook"]["sub_signals"]) == 6
    assert body["symbol_guard"]["symbol"] == "CRMT"
    assert body["symbol_guard"]["knife_status"] == "falling_knife"
    assert body["symbol_guard"]["should_warn_full_size"] is True
    assert any(b["symbol"] == "AMZT" for b in body["bargains"])


def test_metis_tactical_tools_and_socratic_knife_guard(tactical_db):
    db_path, _ = tactical_db
    conn = database.get_connection(db_path)
    try:
        database.save_core_settings(conn, {"gemini_api_key": "fake-key"})
        cards = {}
        out_barg, summary_txt = metis_agent.execute_metis_tool(
            conn,
            "query_alpha_and_endgame",
            {"focus": "bargains", "symbol": "CRMT"},
            cards,
        )
        assert "tactical_outlook" in out_barg
        assert len(out_barg["bargains"]) >= 2
        assert out_barg["symbol_guard"]["knife_status"] == "falling_knife"
        assert "Outlook" in summary_txt

        stress_out, _ = metis_agent.execute_metis_tool(
            conn,
            "socratic_stress_test",
            {
                "topic_type": "stock_buy",
                "symbol": "CRMT",
                "proposed_action": "Buy 150 shares of CRMT right now",
                "shares_or_amount": 150,
            },
            cards,
        )
        assert "tactical_outlook_2_5d" in stress_out["facts"]
        assert stress_out["facts"]["entry_tranche_guard"]["knife_status"] == "falling_knife"
        assert any("Falling Knife Guard" in f for f in stress_out["red_flags"])
    finally:
        conn.close()


def test_bargain_radar_dissemination_ranking_endpoints_portfolio_and_alerts(tactical_db):
    db_path, client = tactical_db
    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        far_date = (datetime.now(timezone.utc) + timedelta(days=45)).strftime("%Y-%m-%d")

        # Held/staged low-trigger stock (should NOT crowd out higher-scoring unstaged bargain)
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                model_bear_target, model_base_target, model_bull_target, durability_score,
                next_earnings_date, last_updated
            ) VALUES (
                'LOWS', 'Held Low Trigger Co', 'Industrials', 0, 1, 100.0, -0.02,
                1200000, 1000000, 99.0, 101.0, 108.0,
                1.9, 1.0, 48.0, 101.0, 101.0, 95.0, 0.1,
                58.0, 52.0, 55.0, 60.0, 52.0,
                99.5, 112.0, 120.0, 65,
                ?, ?
            )
            """,
            (far_date, now_iso),
        )
        conn.execute(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at)
            VALUES ('LOWS', 10.0, 98.0, 'Held position', ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO prebuy_items (symbol, stage, target_entry, planned_amount, notes, added_at, updated_at)
            VALUES ('LOWS', 'ready', 101.0, 1000.0, 'Staged low score', ?, ?)
            """,
            (now_iso, now_iso),
        )

        # High-conviction unstaged stabilized bargain (score >= 55)
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, name, sector, is_benchmark, in_watchlist, price, change_pct,
                volume, avg_vol, day_low, day_high, week52_high,
                peg_fwd, beta_24m, rsi_14, sma_20, sma_50, sma_200, macd_hist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                model_bear_target, model_base_target, model_bull_target, durability_score,
                next_earnings_date, last_updated
            ) VALUES (
                'UNST', 'Unstaged Stabilized Bargain', 'Technology', 0, 1, 198.0, 0.015,
                9000000, 5000000, 190.0, 200.0, 270.0,
                0.85, 1.1, 31.0, 196.0, 197.0, 197.0, 0.4,
                84.0, 82.0, 80.0, 84.0, 64.0,
                197.0, 275.0, 320.0, 88,
                ?, ?
            )
            """,
            (far_date, now_iso),
        )
        conn.commit()

        radar = tactical.scan_bargain_radar(conn, limit=25)
        ranks = [b["symbol"] for b in radar["bargains"]]
        assert "UNST" in ranks and "LOWS" in ranks
        assert ranks.index("UNST") < ranks.index("LOWS")
        assert radar["summary"]["unstaged_count"] >= 1
    finally:
        conn.close()

    # 1. GET /api/stocks enriches full universe with Bargain/Guard fields
    stocks_resp = client.get("/api/stocks")
    assert stocks_resp.status_code == 200
    by_sym = {s["symbol"]: s for s in stocks_resp.json()}
    assert by_sym["UNST"]["knife_status"] == "stabilized"
    assert by_sym["UNST"]["bargain_score"] >= 55
    assert isinstance(by_sym["UNST"]["tactical_triggers"], list)
    assert by_sym["CRMT"]["knife_status"] == "falling_knife"

    # 2. GET /api/stocks/tactical-signals returns bargain_score & triggers on symbol_guard
    sig_resp = client.get("/api/stocks/tactical-signals?symbol=CRMT&live_markets=false")
    assert sig_resp.status_code == 200
    guard = sig_resp.json()["symbol_guard"]
    assert guard["bargain_score"] > 0
    assert len(guard["triggers"]) >= 1

    # 3. GET /api/portfolio attaches knife_status & bargain_score to holdings
    port_resp = client.get("/api/portfolio")
    assert port_resp.status_code == 200
    held = {h["symbol"]: h for h in port_resp.json()["holdings"]}
    assert "LOWS" in held
    assert held["LOWS"]["knife_status"] is not None
    assert held["LOWS"]["bargain_score"] is not None

    # 4. GET /api/stocks/alerts emits BARGAIN_RADAR for unstaged stabilized bargain (>= 55) and NOT held/staged
    alerts_resp = client.get("/api/stocks/alerts")
    assert alerts_resp.status_code == 200
    alerts = alerts_resp.json()["alerts"]
    assert any(a["id"] == "BARGAIN_RADAR:UNST" and a["category"] == "BARGAIN_RADAR" for a in alerts)
    assert not any(a["id"].startswith("BARGAIN_RADAR:CRMT") for a in alerts)
    assert not any(a["id"].startswith("BARGAIN_RADAR:LOWS") for a in alerts)
