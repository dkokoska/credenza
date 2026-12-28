from datetime import date, datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient

from app.apps.stocks import alerts as stocks_alerts
from app.apps.stocks import portfolio as stocks_portfolio
from app.apps.stocks import quant_lab, theses
from app.core import database
from app.main import app


def _make_close_series(start_date: str, closes: list[float]):
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    return [((dt + timedelta(days=i)).strftime("%Y-%m-%d"), float(c)) for i, c in enumerate(closes)]


def _make_ohlc(start_date: str, rows: list[tuple[float, float, float, float]]):
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    return [
        {"date": (dt + timedelta(days=i)).strftime("%Y-%m-%d"), "open": o, "high": h, "low": l, "close": c}
        for i, (o, h, l, c) in enumerate(rows)
    ]


def test_risk_xray_signed_vol_and_hedge_math():
    # Create an oscillating stock A (50%) and an exact inverse hedge H (50%? use 70/30 so net vol > 0)
    a_closes = [100.0]
    h_closes = [100.0]
    for i in range(40):
        step = 0.04 if i % 2 == 0 else -0.03
        if i in (10, 11, 12):
            step = -0.05  # explicit drawdown episode
        a_closes.append(a_closes[-1] * (1.0 + step))
        h_closes.append(h_closes[-1] * (1.0 - step * 0.5))

    series = {
        "AAA": _make_close_series("2026-10-01", a_closes),
        "HDG": _make_close_series("2026-10-01", h_closes),
    }
    holdings = [
        {"symbol": "AAA", "name": "Alpha Growth", "weight_pct": 70.0},
        {"symbol": "HDG", "name": "Gold Hedge", "weight_pct": 30.0},
    ]
    res = quant_lab.compute_risk_xray_from_series(holdings, series, period="3M")
    assert res["sample_days"] == 40
    assert res["annualized_vol_pct"] > 0
    assert res["var_95_daily_pct"] < 0
    assert res["cvar_95_daily_pct"] <= res["var_95_daily_pct"]
    assert len(res["drawdown_episodes"]) >= 1

    total_share = sum(a["risk_share_pct"] for a in res["assets"])
    assert abs(total_share - 100.0) < 0.2
    hdg = next(a for a in res["assets"] if a["symbol"] == "HDG")
    assert hdg["is_hedge"] is True
    assert hdg["risk_share_pct"] < 0


def test_brinson_attribution_identity():
    series = {
        "NVDA": _make_close_series("2026-01-01", [100.0, 130.0]),  # +30%
        "JPM": _make_close_series("2026-01-01", [100.0, 105.0]),   # +5%
    }
    for sec, (etf, _) in quant_lab.SECTOR_ETF_MAP.items():
        if etf == "XLK":
            series[etf] = _make_close_series("2026-01-01", [100.0, 120.0])  # +20%
        elif etf == "XLF":
            series[etf] = _make_close_series("2026-01-01", [100.0, 110.0])  # +10%
        else:
            series[etf] = _make_close_series("2026-01-01", [100.0, 108.0])  # +8%

    holdings = [
        {"symbol": "NVDA", "sector": "Technology", "market_value": 6000.0},
        {"symbol": "JPM", "sector": "Financial Services", "market_value": 4000.0},
    ]
    res = quant_lab.compute_brinson_from_series(holdings, series, period="1Y")
    decomposed = res["total_allocation_pct"] + res["total_selection_pct"] + res["total_interaction_pct"]
    assert abs(decomposed - res["active_return_pct"]) < 0.05


def test_shadow_account_trailing_stop_and_gap_down():
    # Trade climbs +20% then drops 10%+ from peak -> triggers trailing stop (not hit fixed target of +50%)
    bars = _make_ohlc(
        "2026-10-02",
        [
            (100, 108, 99, 107),
            (107, 120, 106, 118),  # +20% high activates trailing stop at 108.0
            (118, 125, 117, 124),  # peak 125 -> trailing stop rises to 112.5
            (123, 123, 111, 112),  # hits trailing stop 112.5
        ],
    )
    sim = quant_lab.simulate_playbook_twin_trade(
        entry_price=100.0,
        shares=10.0,
        stop_loss=92.0,
        target_price=150.0,
        forward_bars=bars,
        entry_date="2026-10-01",
        actual_exit_price=105.0,
        actual_pnl=50.0,
    )
    assert sim["twin_exit_reason"] == "trailing_stop"
    assert sim["twin_exit_price"] == 112.5
    assert sim["twin_pnl"] == 125.0
    assert sim["leak_category"] == "Cut Winner Early"

    # Gap-down stop fills at open (84.0) rather than stop_loss (92.0)
    gap_bars = _make_ohlc("2026-10-02", [(84, 86, 82, 85)])
    sim_gap = quant_lab.simulate_playbook_twin_trade(
        entry_price=100.0,
        shares=10.0,
        stop_loss=92.0,
        target_price=125.0,
        forward_bars=gap_bars,
        entry_date="2026-10-01",
        actual_exit_price=75.0,
        actual_pnl=-250.0,
    )
    assert sim_gap["twin_exit_reason"] == "stop_hit"
    assert sim_gap["twin_exit_price"] == 84.0
    assert sim_gap["leak_category"] == "Held Past Stop"


def test_compute_shadow_account_reads_shares_sold(monkeypatch):
    from app.apps.stocks import portfolio

    monkeypatch.setattr(
        portfolio,
        "get_closed_trades_scorecard",
        lambda conn, timeframe="all": {
            "timeframe": timeframe,
            "trade_count": 1,
            "trades": [
                {
                    "tx_id": 1,
                    "symbol": "TESTCO",
                    "action": "SELL",
                    "closed_at": "2026-10-10T15:00:00+00:00",
                    "shares_sold": 10.0,
                    "entry_price": 100.0,
                    "exit_price": 108.0,
                    "realized_pnl": 80.0,
                    "days_held": 8,
                    "model_base_target": 120.0,
                }
            ],
        },
    )
    monkeypatch.setattr(
        quant_lab,
        "_fetch_shadow_ohlc_map",
        lambda symbols, min_date: {
            "TESTCO": _make_ohlc(
                "2026-10-03",
                [
                    (100, 106, 99, 105),
                    (105, 112, 104, 110),
                    (110, 121, 109, 120),
                ],
            )
        },
    )
    database.init_db()
    with database.get_connection() as conn:
        res = quant_lab.compute_shadow_account(conn, timeframe="all")
    assert res["trade_count"] == 1
    assert len(res["trades"]) == 1
    assert res["trades"][0]["symbol"] == "TESTCO"
    assert res["trades"][0]["shares"] == 10.0
    assert res["actual_total_pnl"] == 80.0
    assert res["twin_total_pnl"] == 200.0


def test_rebalancer_drift_alert_and_living_theses_lifecycle():
    database.init_db()
    conn = database.get_connection()
    now_iso = datetime.now(timezone.utc).isoformat()
    old_date = (date.today() - timedelta(days=45)).isoformat()
    try:
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, price, composite_score, signal_tier, model_base_target, in_watchlist, is_benchmark, last_updated) "
            "VALUES ('AAPL', 'AAPL', 'Apple', 'Technology', 200.0, 75.0, 'Buy', 240.0, 1, 0, ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, price, composite_score, signal_tier, model_base_target, in_watchlist, is_benchmark, last_updated) "
            "VALUES ('MSFT', 'MSFT', 'Microsoft', 'Technology', 400.0, 80.0, 'Strong Buy', 480.0, 1, 0, ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, target_weight_pct, sleeve, notes, updated_at) "
            "VALUES ('AAPL', 30, 180.0, 40.0, 'core', '', ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, target_weight_pct, sleeve, notes, updated_at) "
            "VALUES ('MSFT', 5, 380.0, 50.0, 'core', '', ?)",
            (now_iso,),
        )
        # Seed an old transaction so AAPL thesis auto-opens > 30d ago (1M review due)
        conn.execute(
            "INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, notes, created_at) "
            "VALUES ('AAPL', 'BUY', 30, 180.0, -5400.0, 'Initial buy', ?)",
            (f"{old_date}T12:00:00+00:00",),
        )
        # Seed cached AI memo for MSFT (for 0-LLM thesis seeding)
        conn.execute(
            "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?)",
            (
                "memo:MSFT",
                json.dumps(
                    {
                        "symbol": "MSFT",
                        "verdict": "Strong Buy",
                        "conviction": "High",
                        "executive_summary": "Cloud AI leader with durable margins.",
                        "bull_case": ["Azure growth re-accelerating", "Strong FCF margin"],
                        "bear_case": ["Capex intensity compresses FCF"],
                        "catalyst_watch": [],
                        "entry_timing": "",
                        "model_used": "gemini-test",
                        "generated_at": now_iso,
                    }
                ),
                "gemini-test",
                now_iso,
            ),
        )
        conn.commit()

        # Auto-skeleton theses created and alerts fire for both drift & 1M review due
        al = stocks_alerts.get_stock_alerts(conn)
        cats = {a["category"] for a in al["alerts"]}
        assert "WEIGHT_DRIFT" in cats
        assert "THESIS_REVIEW" in cats
    finally:
        conn.close()

    client = TestClient(app)

    # Seed MSFT thesis from cached memo (0 LLM cost)
    r_seed = client.post("/api/portfolio/theses/MSFT/seed-memo")
    assert r_seed.status_code == 200
    msft_t = r_seed.json()
    assert msft_t["is_skeleton"] is False
    assert "Cloud AI leader" in msft_t["thesis_summary"]
    assert "Capex intensity" in msft_t["invalidation_rule"]

    # Log 1M checkpoint on AAPL -> clears 1M due state
    r_cp = client.post(
        "/api/portfolio/theses/AAPL/checkpoints",
        json={"horizon": "1M", "verdict": "Intact", "notes": "Services growth on track"},
    )
    assert r_cp.status_code == 200
    aapl_t = r_cp.json()
    assert aapl_t["review_due"] is False
    assert len(aapl_t["checkpoints"]) == 1

    # Rebalancer preview + apply with Pre-Buy staging
    r_prev = client.post("/api/portfolio/rebalance/preview", json={"target_weights": {"AAPL": 30.0, "MSFT": 60.0}})
    assert r_prev.status_code == 200
    assert any(r["symbol"] == "MSFT" and r["action"] == "Buy" for r in r_prev.json()["rows"])

    r_app = client.post(
        "/api/portfolio/rebalance/apply",
        json={"target_weights": {"AAPL": 30.0, "MSFT": 60.0}, "stage_buys_to_prebuy": True},
    )
    assert r_app.status_code == 200
    assert r_app.json()["saved_count"] == 2
    assert r_app.json()["staged_count"] == 1
