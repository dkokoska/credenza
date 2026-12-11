from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from app import main
from app.apps.stocks import portfolio as portfolio_mod
from app.core import database


@pytest.fixture
def closed_trades_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_closed_trades.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    database.init_db(db_path)

    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        stocks = [
            # Current price $95 -> exited at $120 -> Good Exit (-20.8% since sold) AND below Model Bear $98 -> At Model Bear
            ("GOODX", "Good Exit Corp", "Technology", 95.0, 74.0, 42.0, 98.0, 130.0),
            # Current price $150 -> exited at $120 -> Left on Table (+25% since sold)
            ("MISSX", "Missed Rally Inc", "Industrials", 150.0, 68.0, 58.0, 110.0, 165.0),
            # Exited at loss $80 (cost $100) -> current $70 (Pullback / Good Exit)
            ("LOSSX", "Cut Loss Co", "Consumer Discretionary", 70.0, 70.0, 38.0, 65.0, 95.0),
        ]
        for sym, name, sec, px, score, rsi, bear, base in stocks:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                    price, composite_score, rsi_14, model_bear_target, model_base_target, last_updated
                ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?)
                """,
                (sym, sym, name, sec, px, score, rsi, bear, base, now_iso),
            )
        conn.commit()
        yield conn
    finally:
        conn.close()


def test_closed_trades_scorecard_and_postmortem_tags(closed_trades_db):
    conn = closed_trades_db
    client = TestClient(main.app)

    # Verify schema migration added exit_tag column
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(portfolio_transactions)").fetchall()}
    assert "exit_tag" in cols

    # Seed GOODX bought 60d ago at $80, partial trim 10sh at $120 with Hit Target tag
    d60 = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
    d5 = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    conn.execute(
        "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('GOODX', 20, 80.0, '', ?)",
        (d60,),
    )
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('GOODX', 'BUY', 20, 80.0, -1600.0, NULL, 'Initial entry', '', ?)
        """,
        (d60,),
    )
    conn.commit()

    # Execute full exit on GOODX via API trade endpoint with exit_tag
    resp = client.post(
        "/api/portfolio/holdings/GOODX/trade",
        json={
            "action": "sell",
            "shares": 20,
            "price": 120.0,
            "adjust_cash": True,
            "notes": "Reached fair value",
            "exit_tag": "Hit Target",
        },
    )
    assert resp.status_code == 200, resp.text
    summary = resp.json()
    assert summary["realized_pnl_total"] == pytest.approx(800.0)
    assert summary["recent_transactions"][0]["exit_tag"] == "Hit Target"

    # Insert MISSX (bought $100, sold $120) and LOSSX (bought $100, sold $80) + 1 older exit (>1y ago) for timeframe test
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('MISSX', 'BUY', 10, 100.0, -1000.0, NULL, '', '', ?)
        """,
        (d60,),
    )
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('MISSX', 'TRIM', -10, 120.0, 1200.0, 200.0, 'Trimmed early', 'Trim / Rebalance', ?)
        """,
        (d5,),
    )
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('LOSSX', 'BUY', 10, 100.0, -1000.0, NULL, '', '', ?)
        """,
        (d60,),
    )
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('LOSSX', 'SELL', -10, 80.0, 800.0, -200.0, 'Thesis broken', 'Thesis Broken', ?)
        """,
        (d5,),
    )
    d400 = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
    conn.execute(
        """
        INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at)
        VALUES ('GOODX', 'SELL', -5, 90.0, 450.0, 50.0, 'Old exit', '', ?)
        """,
        (d400,),
    )
    conn.commit()

    sc_res = client.get("/api/portfolio/closed-trades?timeframe=all")
    assert sc_res.status_code == 200, sc_res.text
    sc = sc_res.json()
    assert sc["trade_count"] == 4
    assert sc["winners_count"] == 3
    assert sc["losers_count"] == 1
    assert sc["win_rate_pct"] == pytest.approx(0.75)
    assert sc["total_realized_pnl"] == pytest.approx(850.0)
    assert sc["gross_wins"] == pytest.approx(1050.0)
    assert sc["gross_losses"] == pytest.approx(200.0)
    assert sc["profit_factor"] == pytest.approx(5.25)
    assert sc["good_exits_count"] == 2  # recent GOODX (now $95 vs $120) and LOSSX (now $70 vs $80)
    assert sc["left_on_table_count"] == 2  # MISSX (+25% vs $120) and old GOODX (+5.56% vs $90)
    # Net timing: GOODX (+20*(120-95)=+500) + MISSX (+10*(120-150)=-300) + LOSSX (+10*(80-70)=+100) + old GOODX (+5*(90-95)=-25) = +275
    assert sc["net_exit_timing_dollars"] == pytest.approx(275.0)
    assert sc["reentry_count"] >= 2  # Current GOODX and old GOODX both at Model Bear <= $98

    by_sym_newest = {t["symbol"]: t for t in reversed(sc["trades"])}
    assert by_sym_newest["GOODX"]["exit_verdict"] == "Good Exit"
    assert by_sym_newest["GOODX"]["reentry_badge"] == "At Model Bear"
    assert by_sym_newest["GOODX"]["days_held"] == 60
    assert by_sym_newest["GOODX"]["realized_return_pct"] == pytest.approx(0.5)
    assert by_sym_newest["MISSX"]["exit_verdict"] == "Left on Table"

    # Timeframe 90d excludes the 400-day old trade
    sc_90 = client.get("/api/portfolio/closed-trades?timeframe=90d").json()
    assert sc_90["trade_count"] == 3

    # Patch exit_tag and notes retroactively
    miss_tx_id = by_sym_newest["MISSX"]["tx_id"]
    patch_res = client.patch(
        f"/api/portfolio/transactions/{miss_tx_id}",
        json={"exit_tag": "Cash Need", "notes": "Raised cash for tax bill"},
    )
    assert patch_res.status_code == 200, patch_res.text
    patched = patch_res.json()
    assert patched["exit_tag"] == "Cash Need"
    assert patched["notes"] == "Raised cash for tax bill"

    sc_after = client.get("/api/portfolio/closed-trades?timeframe=90d").json()
    tags = {row["tag"]: row for row in sc_after["by_exit_tag"]}
    assert "Cash Need" in tags
    assert tags["Hit Target"]["total_realized_pnl"] == pytest.approx(800.0)
