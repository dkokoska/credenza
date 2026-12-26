from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database
from app.apps.stocks import schema as stock_schema
from app.apps.stocks.scoring import score_stock
from app.apps.stocks.technicals import compute_technicals


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_stockpicker.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return db_file


def test_technicals_synthetic_series():
    dates = pd.date_range("2025-01-01", periods=260, freq="B")
    prices = 100.0 + np.cumsum(np.sin(np.linspace(0, 12, 260)) * 1.5 + 0.15)
    df = pd.DataFrame(
        {
            "Open": prices - 0.5,
            "High": prices + 1.0,
            "Low": prices - 1.0,
            "Close": prices,
            "Volume": np.full(260, 1_000_000.0),
        },
        index=dates,
    )
    res = compute_technicals(df)
    latest = res["latest"]
    assert 0.0 <= latest["rsi_14"] <= 100.0
    assert latest["sma_20"] is not None
    assert latest["sma_50"] is not None
    assert latest["sma_200"] is not None
    assert latest["macd"] is not None
    assert latest["macd_signal"] is not None
    assert len(res["series"]["candles"]) == 260
    assert len(res["series"]["bb_upper"]) > 200
    assert len(res["series"]["bb_lower"]) > 200

    ov = res["overview"]
    assert ov["overall_signal"] in ("Bullish", "Neutral", "Bearish")
    assert 0 <= ov["buy_signals_pct"] <= 100
    assert 0.0 <= ov["stoch_k"] <= 100.0
    assert ov["atr_14"] > 0.0
    assert ov["atr_pct"] > 0.0
    assert ov["bb_lower"] < ov["bb_upper"]
    assert ov["bb_pct"] is not None

    assert len(ov["moving_averages"]) == 5
    assert ov["ma_trend"] in ("Golden Cross", "Death Cross", "Neutral")
    sr = ov["support_resistance"]
    cur_rows = [r for r in sr if r["type"] == "Current"]
    assert len(cur_rows) == 1
    cur_lvl = cur_rows[0]["level"]
    for r in sr:
        if r["type"] == "Resistance":
            assert r["level"] > cur_lvl
        elif r["type"] == "Support":
            assert r["level"] < cur_lvl


def test_scoring_bounds_and_weight_sensitivity():
    settings_balanced = {
        "weights": {"valuation": 30, "growth": 25, "health": 20, "technical": 25},
        "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
    }
    settings_growth = {
        "weights": {"valuation": 10, "growth": 70, "health": 10, "technical": 10},
        "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
    }

    # High-growth non-dividend stock (should not be penalized for missing dividend)
    growth_stock = {
        "symbol": "TESTG",
        "price": 138.81,
        "week52_low": 124.5,
        "week52_high": 243.37,
        "pe_fwd": 15.6,
        "peg_fwd": 0.33,
        "price_to_cf": 22.8,
        "eps_growth_fwd": 0.77,
        "revenue_fwd": 0.77,
        "ebitda_fwd": 0.78,
        "debt_to_fcf": 0.38,
        "lt_debt_to_cap": 0.125,
        "total_cash": 97e9,
        "market_cap": 3.6e12,
        "rsi_14": 36.0,
    }
    s1 = score_stock(growth_stock, settings_balanced)
    s2 = score_stock(growth_stock, settings_growth)
    assert 0.0 <= s1["composite_score"] <= 100.0
    assert 0.0 <= s2["composite_score"] <= 100.0
    assert s1["composite_score"] >= 75.0
    assert s1["composite_score"] != s2["composite_score"]


def test_fastapi_endpoints(temp_db, monkeypatch):
    from app.apps.stocks.routers import stocks as stocks_router

    # Prevent background refresh and live lookup from hitting network during test
    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(stocks_router, "refresh_single_stock", lambda conn, sym: (True, None))

    with TestClient(main.app) as client:
        r_stocks = client.get("/api/stocks")
        assert r_stocks.status_code == 200
        stocks = r_stocks.json()
        assert len(stocks) > 490

        r_bench = client.get("/api/benchmarks")
        assert r_bench.status_code == 200
        bench_syms = [b["symbol"] for b in r_bench.json()]
        assert bench_syms == ["SPX:IND", "COMP:IND", "DJI", "BTC-USD", "GC=F", "CL=F"]

        r_settings = client.put(
            "/api/settings",
            json={
                "weights": {"valuation": 40, "growth": 20, "health": 20, "technical": 20},
                "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
                "refresh_interval_minutes": 15,
            },
        )
        assert r_settings.status_code == 200
        assert r_settings.json()["weights"]["valuation"] == 40

        r_compare = client.post("/api/stocks/compare", json={"symbols": ["NVDA", "AMD", "AAPL"]})
        assert r_compare.status_code == 200
        compared = r_compare.json()
        assert [c["symbol"] for c in compared] == ["NVDA", "AMD", "AAPL"]


def test_next_earnings_date_migration(tmp_path):
    import sqlite3

    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.execute(
        "CREATE TABLE stocks (symbol TEXT PRIMARY KEY, is_benchmark INTEGER DEFAULT 0, in_watchlist INTEGER DEFAULT 1, price REAL)"
    )
    conn.execute("INSERT INTO stocks (symbol, price) VALUES ('AAPL', 345.87)")
    conn.commit()
    conn.close()

    database.init_db(legacy_db)
    conn2 = database.get_connection(legacy_db)
    try:
        cols = {r["name"] for r in conn2.execute("PRAGMA table_info(stocks)").fetchall()}
        assert "next_earnings_date" in cols
        row = conn2.execute("SELECT symbol, price FROM stocks WHERE symbol = 'AAPL'").fetchone()
        assert row["price"] == pytest.approx(345.87)
    finally:
        conn2.close()


def test_parse_news_items_formats():
    from app.apps.stocks.market_data import _parse_news_items

    raw = [
        {
            "content": {
                "title": "Nvidia unveils next-gen AI chip",
                "pubDate": "2026-12-05T10:00:00Z",
                "provider": {"displayName": "Reuters"},
                "canonicalUrl": {"url": "https://example.com/nvda"},
                "summary": "Strong data center demand.",
            }
        },
        {
            "title": "Apple expands services margin",
            "publisher": "Bloomberg",
            "link": "https://example.com/aapl",
            "providerPublishTime": 1765000000,
        },
    ]
    parsed = _parse_news_items(raw)
    assert len(parsed) == 2
    assert parsed[0]["title"] == "Nvidia unveils next-gen AI chip"
    assert parsed[0]["publisher"] == "Reuters"
    assert parsed[0]["link"] == "https://example.com/nvda"
    assert parsed[1]["title"] == "Apple expands services margin"
    assert parsed[1]["publisher"] == "Bloomberg"
    assert parsed[1]["link"] == "https://example.com/aapl"


def test_catalysts_endpoint(temp_db, monkeypatch):
    from app.apps.stocks.routers import stocks as stocks_router

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(
        stocks_router,
        "fetch_stock_catalysts",
        lambda yahoo_sym: {
            "next_earnings_date": "2027-01-28",
            "earnings_history": [
                {"quarter": "2026-06-30", "eps_estimate": 1.85, "eps_actual": 1.98, "surprise_pct": 0.0703},
                {"quarter": "2026-09-30", "eps_estimate": 2.05, "eps_actual": 2.10, "surprise_pct": 0.0244},
            ],
            "news": [
                {
                    "title": "Apple Q1 outlook beats consensus",
                    "publisher": "CNBC",
                    "link": "https://example.com/aapl-q1",
                    "published_at": "2026-12-05T12:00:00Z",
                    "summary": "Services revenue rises.",
                }
            ],
            "analyst_targets": {
                "target_low": 300.0,
                "target_mean": 375.0,
                "target_median": 372.0,
                "target_high": 420.0,
                "analyst_count": 38,
                "recommendation": "Buy",
                "upside_pct": 0.084,
            },
        },
    )
    monkeypatch.setattr(
        stocks_router,
        "get_wsj_news_for_stock",
        lambda sym, name=None, conn=None, limit=6: [
            {
                "title": "Apple Eyes Custom Silicon Milestone",
                "publisher": "WSJ",
                "link": "https://www.wsj.com/articles/apple-silicon",
                "published_at": "2026-12-05T13:00:00Z",
                "summary": "Apple expands internal chip design.",
            }
        ],
    )

    with TestClient(main.app) as client:
        r = client.get("/api/stocks/AAPL/catalysts")
        assert r.status_code == 200
        body = r.json()
        assert body["symbol"] == "AAPL"
        assert body["next_earnings_date"] == "2027-01-28"
        assert len(body["earnings_history"]) == 2
        assert len(body["news"]) == 2
        assert body["news"][0]["publisher"] == "WSJ"
        assert body["news"][1]["publisher"] == "CNBC"
        assert body["analyst_targets"]["target_mean"] == pytest.approx(375.0)
        assert body["analyst_targets"]["analyst_count"] == 38

        # Verify next_earnings_date was persisted to SQLite
        stocks = client.get("/api/stocks").json()
        aapl = next(s for s in stocks if s["symbol"] == "AAPL")
        assert aapl["next_earnings_date"] == "2027-01-28"


def test_compute_performance_from_candles():
    from app.apps.stocks.market_data import compute_performance_from_candles

    # Empty candles fallback
    fb_perf = compute_performance_from_candles([], {"change_pct": -0.02, "perf_3m": 0.15, "perf_3y": 0.85})
    assert fb_perf["d1"] == pytest.approx(-0.02)
    assert fb_perf["m3"] == pytest.approx(0.15)
    assert fb_perf["y3"] == pytest.approx(0.85)
    assert fb_perf["ytd"] is None

    # Synthetic multi-year candles
    candles = [
        {"time": "2023-12-01", "close": 100.0},
        {"time": "2025-12-01", "close": 200.0},
        {"time": "2025-12-31", "close": 250.0},
        {"time": "2026-06-01", "close": 160.0},
        {"time": "2026-09-01", "close": 180.0},
        {"time": "2026-11-01", "close": 190.0},
        {"time": "2026-11-27", "close": 195.0},
        {"time": "2026-12-03", "close": 198.0},
        {"time": "2026-12-04", "close": 200.0},
    ]
    perf = compute_performance_from_candles(candles)
    assert perf["d1"] == pytest.approx((200.0 - 198.0) / 198.0)
    assert perf["w1"] == pytest.approx((200.0 - 195.0) / 195.0)
    assert perf["m1"] == pytest.approx((200.0 - 190.0) / 190.0)
    assert perf["m3"] == pytest.approx((200.0 - 180.0) / 180.0)
    assert perf["m6"] == pytest.approx((200.0 - 160.0) / 160.0)
    assert perf["y1"] == pytest.approx((200.0 - 200.0) / 200.0)
    assert perf["ytd"] == pytest.approx((200.0 - 250.0) / 250.0)
    assert perf["y3"] == pytest.approx((200.0 - 100.0) / 100.0)


def test_market_sentiment_calculation():
    from app.apps.stocks.markets import SECTOR_ETFS, compute_sentiment_from_frames

    dates = pd.date_range("2026-01-01", periods=220, freq="B")
    frames = {}
    for idx, sym in enumerate(SECTOR_ETFS + ["^GSPC", "^IXIC", "^DJI", "^RUT", "SPY"]):
        closes = 100.0 + np.linspace(0, 20 + idx * 0.5, 220)
        frames[sym] = pd.DataFrame(
            {
                "Open": closes - 0.2,
                "High": closes + 0.5,
                "Low": closes - 0.5,
                "Close": closes,
                "Volume": np.full(220, 50_000_000.0),
            },
            index=dates,
        )
    frames["^VIX"] = pd.DataFrame(
        {"Close": np.full(220, 15.0)},
        index=dates,
    )

    res = compute_sentiment_from_frames(frames)
    assert 0 <= res["score"] <= 100
    assert res["sentiment"] in ("Extreme Fear", "Fear", "Neutral", "Greed", "Extreme Greed")
    assert len(res["indicators"]) == 7
    assert sum(ind["weight"] for ind in res["indicators"]) == 100
    assert len(res["history"]) == 30


def test_markets_overview_endpoint(temp_db, monkeypatch):
    from app.apps.stocks.routers import markets as markets_router

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(
        markets_router,
        "get_markets_overview",
        lambda force_refresh=False: {
            "indices": [
                {
                    "symbol": "^GSPC",
                    "display_symbol": "SPX",
                    "name": "S&P 500",
                    "category": "indices",
                    "price": 6050.25,
                    "change": 24.5,
                    "change_pct": 0.0041,
                    "perf_1w": 0.012,
                    "perf_1m": 0.035,
                    "trend": "Bullish",
                    "sparkline": [5900.0, 6000.0, 6050.25],
                }
            ],
            "europe": [
                {
                    "symbol": "^FTSE",
                    "display_symbol": "FTSE",
                    "name": "FTSE 100 (UK)",
                    "category": "europe",
                    "price": 8300.5,
                    "change": 15.2,
                    "change_pct": 0.0018,
                    "perf_1w": 0.008,
                    "perf_1m": 0.021,
                    "trend": "Bullish",
                    "sparkline": [8200.0, 8250.0, 8300.5],
                }
            ],
            "asia": [
                {
                    "symbol": "^N225",
                    "display_symbol": "N225",
                    "name": "Nikkei 225 (Japan)",
                    "category": "asia",
                    "price": 39100.0,
                    "change": 210.0,
                    "change_pct": 0.0054,
                    "perf_1w": 0.015,
                    "perf_1m": 0.042,
                    "trend": "Bullish",
                    "sparkline": [38000.0, 38600.0, 39100.0],
                }
            ],
            "fx_rates": [
                {
                    "symbol": "DX-Y.NYB",
                    "display_symbol": "DXY",
                    "name": "US Dollar Index",
                    "category": "fx_rates",
                    "price": 103.4,
                    "change": -0.25,
                    "change_pct": -0.0024,
                    "perf_1w": -0.006,
                    "perf_1m": 0.011,
                    "trend": "Neutral",
                    "sparkline": [102.5, 103.1, 103.4],
                }
            ],
            "crypto": [],
            "commodities": [],
            "sectors": [
                {
                    "symbol": "XLK",
                    "display_symbol": "XLK",
                    "name": "Technology",
                    "category": "sectors",
                    "price": 245.5,
                    "change": 2.5,
                    "change_pct": 0.0103,
                    "perf_1w": 0.025,
                    "perf_1m": 0.055,
                    "trend": "Bullish",
                    "sparkline": [230.0, 240.0, 245.5],
                }
            ],
            "sentiment": {
                "score": 62,
                "sentiment": "Greed",
                "indicators": [
                    {
                        "key": "breadth",
                        "name": "Market Breadth",
                        "weight": 20,
                        "score": 65,
                        "sentiment": "Greed",
                        "description": "Advance/decline ratio",
                    }
                ],
                "history": [
                    {
                        "date": "Dec 4",
                        "score": 62,
                        "sentiment": "Greed",
                        "breadth": 65,
                        "highs_lows": 60,
                        "momentum": 64,
                        "volatility": 58,
                    }
                ],
            },
            "updated_at": "2026-12-05T15:45:00+00:00",
        },
    )

    with TestClient(main.app) as client:
        r = client.get("/api/markets/overview")
        assert r.status_code == 200
        body = r.json()
        assert body["indices"][0]["display_symbol"] == "SPX"
        assert body["europe"][0]["display_symbol"] == "FTSE"
        assert body["asia"][0]["display_symbol"] == "N225"
        assert body["fx_rates"][0]["display_symbol"] == "DXY"
        assert body["sectors"][0]["display_symbol"] == "XLK"
        assert body["sentiment"]["score"] == 62
        assert body["sentiment"]["sentiment"] == "Greed"


def test_score_history_and_deltas(temp_db):
    from datetime import datetime, timedelta, timezone

    conn = database.get_connection(temp_db)
    try:
        today = datetime.now(timezone.utc).date()
        d_prev = (today - timedelta(days=5)).strftime("%Y-%m-%d")
        d_curr = today.strftime("%Y-%m-%d")

        stock_schema.record_score_snapshot(conn, "NVDA", 72.5, 130.0, "Buy", snapshot_date=d_prev)
        stock_schema.record_score_snapshot(conn, "NVDA", 81.2, 138.81, "Strong Buy", snapshot_date=d_curr)
        stock_schema.record_score_snapshot(conn, "AAPL", 58.0, 345.87, "Hold / Watch", snapshot_date=d_curr)
        conn.commit()

        hist = stock_schema.get_score_history(conn, "NVDA")
        assert len(hist) == 2
        assert hist[0]["composite_score"] == pytest.approx(72.5)
        assert hist[1]["composite_score"] == pytest.approx(81.2)

        deltas = stock_schema.get_score_deltas_7d(conn)
        assert deltas["NVDA"] == pytest.approx(8.7)
        assert "AAPL" not in deltas
    finally:
        conn.close()


def test_seed_sp500_into_db(temp_db):
    from app.apps.stocks.sp500_seeder import seed_sp500_into_db

    conn = database.get_connection(temp_db)
    try:
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, pe_fwd, debt_to_fcf, notes, data_source
            ) VALUES (
                'NVDA', 'NVDA', 'NVIDIA Corporation', 'Information Technology',
                0, 1, 138.81, 15.6, 0.38, 'Core AI holding', 'yahoo_live'
            )
            """
        )
        conn.commit()

        before_nvda = dict(conn.execute("SELECT * FROM stocks WHERE symbol = 'NVDA'").fetchone())
        res = seed_sp500_into_db(conn)
        assert res["total_watchlist"] > 490
        assert res["added"] > 470

        after_nvda = dict(conn.execute("SELECT * FROM stocks WHERE symbol = 'NVDA'").fetchone())
        # Existing fundamentals and notes must be preserved
        assert after_nvda["pe_fwd"] == pytest.approx(before_nvda["pe_fwd"])
        assert after_nvda["debt_to_fcf"] == pytest.approx(before_nvda["debt_to_fcf"])
        assert after_nvda["notes"] == "Core AI holding"
        assert after_nvda["sector"] == "Information Technology"

        brk = dict(conn.execute("SELECT * FROM stocks WHERE symbol = 'BRK-B'").fetchone())
        assert brk["in_watchlist"] == 1
        assert brk["sector"] == "Financials"
    finally:
        conn.close()


def test_hydrate_fundamentals_endpoints(temp_db, monkeypatch):
    import time
    from app.apps.stocks import market_data

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    market_data._HYDRATE_STATE["running"] = False

    conn = database.get_connection(temp_db)
    try:
        conn.execute(
            """
            INSERT INTO stocks (symbol, yahoo_symbol, name, is_benchmark, in_watchlist, price, data_source)
            VALUES ('JPM', 'JPM', 'JPMorgan Chase', 0, 1, 240.0, 'sp500_seed'),
                   ('XOM', 'XOM', 'Exxon Mobil', 0, 1, 115.0, 'sp500_seed')
            """
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        market_data,
        "fetch_yahoo_fundamentals_only",
        lambda ysym: {
            "ok": True,
            "yahoo_symbol": ysym,
            "fields": {
                "market_cap": 500_000_000_000.0,
                "pe_fwd": 14.5,
                "peg_fwd": 1.15,
                "eps_growth_fwd": 0.14,
                "revenue_fwd": 0.09,
                "yield_fwd": 0.025,
            },
        },
    )

    with TestClient(main.app) as client:
        st0 = client.get("/api/stocks/hydrate-status")
        assert st0.status_code == 200
        assert st0.json()["missing_count"] == 2

        res = client.post("/api/stocks/hydrate-fundamentals?only_missing=true")
        assert res.status_code == 200

        body = res.json()
        for _ in range(40):
            st = client.get("/api/stocks/hydrate-status").json()
            body = st
            if not st["running"]:
                break
            time.sleep(0.05)

        assert body["running"] is False
        assert body["succeeded"] == 2
        assert body["missing_count"] == 0

        stocks = client.get("/api/stocks").json()
        jpm = next(s for s in stocks if s["symbol"] == "JPM")
        assert jpm["pe_fwd"] == pytest.approx(14.5)
        assert jpm["market_cap"] == pytest.approx(500_000_000_000.0)
        assert jpm["data_source"] == "yahoo_live"
        assert jpm["composite_score"] is not None


def test_wsj_rss_parse_and_ticker_tagging():
    from app.apps.stocks.news import parse_wsj_rss, tag_articles_with_watchlist

    xml_sample = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>WSJ.com: Markets</title>
        <item>
          <title>Nvidia Rallies on AI Demand While (AAPL) Holds Steady</title>
          <link>https://www.wsj.com/articles/nvda-ai-demand?mod=rss</link>
          <description>&lt;p&gt;Investors are &lt;b&gt;now&lt;/b&gt; watching all chipmakers closely.&lt;/p&gt;</description>
          <pubDate>Sat, 05 Dec 2026 15:30:00 GMT</pubDate>
        </item>
      </channel>
    </rss>"""

    articles = parse_wsj_rss(xml_sample, "Markets")
    assert len(articles) == 1
    art = articles[0]
    assert art["publisher"] == "WSJ"
    assert art["category"] == "Markets"
    assert art["summary"] == "Investors are now watching all chipmakers closely."
    assert art["published_at"].startswith("2026-12-05T15:30:00")

    tag_articles_with_watchlist(
        articles,
        [
            ("NVDA", "NVIDIA Corporation"),
            ("AAPL", "Apple Inc."),
            ("NOW", "ServiceNow, Inc."),
            ("ALL", "The Allstate Corporation"),
        ],
    )
    assert art["tickers"] == ["AAPL", "NVDA"]


def test_news_endpoint(temp_db, monkeypatch):
    from app.apps.stocks.routers import news as news_router

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(
        news_router,
        "get_wsj_news",
        lambda conn=None, force_refresh=False: {
            "articles": [
                {
                    "title": "Treasury Yields Ease Ahead of Fed Decision",
                    "link": "https://www.wsj.com/articles/yields-ease",
                    "summary": "Benchmark 10-year yields edged lower.",
                    "published_at": "2026-12-05T16:00:00+00:00",
                    "category": "Markets",
                    "publisher": "WSJ",
                    "tickers": ["JPM"],
                }
            ],
            "categories": ["Markets", "Business", "Tech", "World"],
            "sources": ["WSJ", "Seeking Alpha", "CNBC", "MarketWatch", "FT", "Fed", "SEC EDGAR"],
            "updated_at": "2026-12-05T16:05:00+00:00",
        },
    )

    with TestClient(main.app) as client:
        r = client.get("/api/news")
        assert r.status_code == 200
        body = r.json()
        assert body["categories"] == ["Markets", "Business", "Tech", "World"]
        assert "SEC EDGAR" in body["sources"]
        assert len(body["articles"]) == 1
        assert body["articles"][0]["publisher"] == "WSJ"
        assert body["articles"][0]["tickers"] == ["JPM"]


def test_atom_sec_edgar_feed_parsing():
    from app.apps.stocks.news import parse_feed_xml, tag_articles_with_watchlist

    atom_sample = """<?xml version="1.0" encoding="ISO-8859-1" ?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>Latest Filings - 8-K</title>
      <entry>
        <title>8-K - NVIDIA CORP (0001045810) (Filer)</title>
        <link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/1045810/index.htm"/>
        <summary type="html">&lt;b&gt;Filed:&lt;/b&gt; 2026-12-05 &lt;b&gt;AccNo:&lt;/b&gt; 0001045810-26-000123</summary>
        <updated>2026-12-05T16:45:00-05:00</updated>
      </entry>
    </feed>"""

    articles = parse_feed_xml(atom_sample, "SEC EDGAR", "Filings")
    assert len(articles) == 1
    art = articles[0]
    assert art["publisher"] == "SEC EDGAR"
    assert art["category"] == "Filings"
    assert art["link"] == "https://www.sec.gov/Archives/edgar/data/1045810/index.htm"
    assert art["summary"] == "Filed: 2026-12-05 AccNo: 0001045810-26-000123"
    assert art["published_at"].startswith("2026-12-05T21:45:00")

    tag_articles_with_watchlist(articles, [("NVDA", "NVIDIA Corporation")])
    assert art["tickers"] == ["NVDA"]


def test_youtube_video_id_and_atom_parsing():
    from app.apps.stocks.news import tag_articles_with_watchlist
    from app.apps.stocks.youtube import extract_video_id, parse_youtube_atom

    assert extract_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("https://youtu.be/dQw4w9WgXcQ?t=12") == "dQw4w9WgXcQ"
    assert extract_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_video_id("https://example.com/not-yt") is None

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
      <title>Eurodollar University</title>
      <entry>
        <yt:videoId>abc12345678</yt:videoId>
        <title>Why Bonds Signal Trouble While Nvidia Surges</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=abc12345678"/>
        <published>2026-12-05T14:00:00+00:00</published>
        <media:group>
          <media:description>Macro liquidity and (MSFT) outlook.</media:description>
          <media:thumbnail url="https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"/>
        </media:group>
      </entry>
    </feed>"""

    videos = parse_youtube_atom(atom_xml, "UCTr_aOQc1oX7r88J209U2hw", "Eurodollar University", "Macro & Rates")
    assert len(videos) == 1
    assert videos[0]["video_id"] == "abc12345678"
    assert videos[0]["channel_name"] == "Eurodollar University"
    assert videos[0]["published_at"].startswith("2026-12-05T14:00:00")

    temp = [{"title": videos[0]["title"], "summary": videos[0]["description"]}]
    tag_articles_with_watchlist(temp, [("NVDA", "NVIDIA Corporation"), ("MSFT", "Microsoft Corporation")])
    assert temp[0]["tickers"] == ["MSFT", "NVDA"]


def test_youtube_analyze_and_cache_endpoint(temp_db, monkeypatch):
    from app.apps.stocks import youtube as yt_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    yt_mod.invalidate_youtube_cache()

    calls = {"gemini": 0}
    monkeypatch.setattr(
        yt_mod,
        "_fetch_video_oembed",
        lambda vid: {
            "title": "Meet Kevin Macro & Tech Outlook",
            "channel_name": "Meet Kevin",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        },
    )
    monkeypatch.setattr(
        yt_mod,
        "_fetch_transcript_text",
        lambda vid: "Today we examine Nvidia and Treasury yields heading into 2027.",
    )

    def fake_gemini(api_key, title, channel_name, transcript):
        calls["gemini"] += 1
        return {
            "stance": "Bullish",
            "summary": "Constructive on AI capex with moderating yields.",
            "thesis": ["AI capex remains resilient", "10Y yields stabilizing near 4.1%"],
            "risks": ["Sticky inflation could delay rate cuts"],
            "valuation_notes": ["10Y Yield ~4.1%", "NVDA fwd P/E"],
            "tickers": ["NVDA"],
        }

    monkeypatch.setattr(yt_mod, "_call_gemini_analysis", fake_gemini)

    conn = database.get_connection(temp_db)
    try:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
    finally:
        conn.close()

    with TestClient(main.app) as client:
        r1 = client.post("/api/youtube/analyze", json={"url": "https://www.youtube.com/watch?v=xyz12345678"})
        assert r1.status_code == 200
        body1 = r1.json()
        assert body1["video_id"] == "xyz12345678"
        assert body1["stance"] == "Bullish"
        assert body1["model_used"] == "gemini-3.5-flash-lite"
        assert "NVDA" in body1["tickers"]
        assert calls["gemini"] == 1

        # Second call hits SQLite cache without re-invoking Gemini
        r2 = client.post("/api/youtube/analyze", json={"url": "xyz12345678"})
        assert r2.status_code == 200
        assert calls["gemini"] == 1

        r_list = client.get("/api/youtube/analyses")
        assert r_list.status_code == 200
        assert len(r_list.json()) == 1


def test_youtube_channels_and_feed_endpoint(temp_db, monkeypatch):
    from app.apps.stocks import youtube as yt_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    yt_mod.invalidate_youtube_cache()
    monkeypatch.setattr(yt_mod, "_fetch_channel_videos", lambda ch: [])

    with TestClient(main.app) as client:
        r = client.get("/api/youtube/feed")
        assert r.status_code == 200
        body = r.json()
        assert len(body["channels"]) == 7
        names = {c["name"] for c in body["channels"]}
        assert {"Meet Kevin", "Eurodollar University", "Steven Van Metre"}.issubset(names)

        first_cid = body["channels"][0]["channel_id"]
        r_del = client.delete(f"/api/youtube/channels/{first_cid}")
        assert r_del.status_code == 200

        r_after = client.get("/api/youtube/feed")
        assert len(r_after.json()["channels"]) == 6

        # Cold-start persistence in ai_cache & invalidation on channel delete
        monkeypatch.setattr(
            yt_mod,
            "_fetch_channel_videos",
            lambda ch: [
                {
                    "video_id": f"Vid_{ch['channel_id'][-5:]}",
                    "title": f"Macro Update {ch['name']}",
                    "channel_id": ch["channel_id"],
                    "channel_name": ch["name"],
                    "category": ch.get("category") or "Macro & Markets",
                    "published_at": "2026-12-12T12:00:00+00:00",
                    "thumbnail_url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                    "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "description": "Macro liquidity update.",
                    "tickers": [],
                }
            ]
            if ch["channel_id"] == body["channels"][1]["channel_id"]
            else [],
        )
        r_pop = client.get("/api/youtube/feed?force_refresh=true")
        assert r_pop.status_code == 200
        assert len(r_pop.json()["videos"]) == 1

        yt_mod.invalidate_youtube_cache()  # clear RAM only, keep SQLite ai_cache
        monkeypatch.setattr(yt_mod, "_fetch_channel_videos", lambda ch: (_ for _ in ()).throw(AssertionError("Should hydrate from SQLite ai_cache")))
        r_cold = client.get("/api/youtube/feed")
        assert r_cold.status_code == 200
        assert len(r_cold.json()["videos"]) == 1

        second_cid = body["channels"][1]["channel_id"]
        assert client.delete(f"/api/youtube/channels/{second_cid}").status_code == 200
        c_check = database.get_connection(temp_db)
        try:
            row = c_check.execute(
                "SELECT 1 FROM ai_cache WHERE cache_key = ?",
                (yt_mod._STOCKS_YT_DB_CACHE_KEY,),
            ).fetchone()
            assert row is None
        finally:
            c_check.close()


def test_ai_brief_memo_and_copilot_endpoints(temp_db, monkeypatch):
    from app.apps.stocks import ai as ai_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(ai_mod, "get_markets_overview", lambda force_refresh=False: {"indices": [], "sentiment": {"score": 58, "sentiment": "Neutral"}})
    monkeypatch.setattr(ai_mod, "get_wsj_news", lambda conn=None, force_refresh=False: {"articles": []})
    monkeypatch.setattr(ai_mod, "get_wsj_news_for_stock", lambda sym, name=None, conn=None, limit=5: [])
    monkeypatch.setattr(ai_mod, "fetch_stock_catalysts", lambda ysym: {"news": [], "analyst_targets": None})
    monkeypatch.setattr(ai_mod, "fetch_chart_series", lambda ysym, period="1Y": {"technical_overview": {}})

    conn = database.get_connection(temp_db)
    try:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
        conn.execute(
            """
            INSERT OR IGNORE INTO stocks (symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist, price, composite_score, signal_tier)
            VALUES ('NVDA', 'NVDA', 'NVIDIA Corporation', 'Information Technology', 0, 1, 138.81, 86.5, 'Strong Buy')
            """
        )
        conn.commit()
    finally:
        conn.close()

    calls = {"brief": 0, "memo": 0, "copilot": 0}

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        if "morning briefing" in prompt.lower():
            calls["brief"] += 1
            return {
                "headline": "AI Leadership Drives Markets Higher as Yields Steady",
                "regime": "Risk-On",
                "macro_summary": "Equities advance with US10Y stable and neutral sentiment.",
                "key_themes": ["Semiconductor capex strength", "Steady Treasury yields"],
                "watchlist_highlights": ["NVDA leads Strong Buy cohort"],
                "risks_to_watch": ["Sticky inflation prints"],
                "featured_tickers": ["NVDA"],
            }
        if "investment memo for nvda" in prompt.lower():
            calls["memo"] += 1
            return {
                "verdict": "Strong Buy",
                "conviction": "High",
                "executive_summary": "NVDA combines rapid AI earnings growth with strong margins.",
                "bull_case": ["Data center momentum", "Reasonable forward PEG"],
                "bear_case": ["Multiple compression risk"],
                "catalyst_watch": ["Upcoming earnings release"],
                "entry_timing": "Constructive above 50D SMA.",
            }
        calls["copilot"] += 1
        return {
            "answer": "NVDA is top-ranked at 86.5 (Strong Buy) in Information Technology.",
            "tickers": ["NVDA"],
            "follow_ups": ["Show NVDA upcoming earnings"],
        }

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_gemini)

    with TestClient(main.app) as client:
        # 1. Brief: uncached -> POST -> cached
        assert client.get("/api/ai/brief").json() is None
        r_b1 = client.post("/api/ai/brief", json={"force_refresh": False})
        assert r_b1.status_code == 200
        assert r_b1.json()["regime"] == "Risk-On"
        assert "NVDA" in r_b1.json()["featured_tickers"]
        assert calls["brief"] == 1

        r_b_cached = client.get("/api/ai/brief")
        assert r_b_cached.status_code == 200
        assert r_b_cached.json()["headline"] == r_b1.json()["headline"]
        assert calls["brief"] == 1

        # 2. Stock Memo: uncached -> POST -> cache hit on repeat POST
        assert client.get("/api/ai/memo/NVDA").json() is None
        r_m1 = client.post("/api/ai/memo/NVDA", json={"force_refresh": False})
        assert r_m1.status_code == 200
        assert r_m1.json()["verdict"] == "Strong Buy"
        assert r_m1.json()["conviction"] == "High"
        assert calls["memo"] == 1

        r_m2 = client.post("/api/ai/memo/NVDA", json={"force_refresh": False})
        assert r_m2.status_code == 200
        assert calls["memo"] == 1

        # 3. Copilot
        r_c = client.post("/api/ai/copilot", json={"question": "What is top tech stock?", "history": []})
        assert r_c.status_code == 200
        c_body = r_c.json()
        assert "NVDA" in c_body["tickers"]
        assert len(c_body["follow_ups"]) == 1
        assert calls["copilot"] == 1


def test_portfolio_crud_kpis_and_ai_review(temp_db, monkeypatch):
    from app.apps.stocks import portfolio as port_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(port_mod, "get_markets_overview", lambda force_refresh=False: {"sentiment": {"score": 55, "sentiment": "Neutral"}})

    conn = database.get_connection(temp_db)
    try:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
        conn.executemany(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, change, yield_fwd, beta_24m, composite_score, signal_tier
            ) VALUES (?, ?, ?, 'Information Technology', 0, 1, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("NVDA", "NVDA", "NVIDIA Corp", 140.0, 2.0, 0.0003, 1.8, 88.0, "Strong Buy"),
                ("AAPL", "AAPL", "Apple Inc.", 220.0, -1.0, 0.005, 1.1, 74.0, "Buy"),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    calls = {"review": 0}

    def fake_review_gemini(api_key, prompt, temperature=0.25, timeout=45):
        calls["review"] += 1
        return {
            "grade": "B+",
            "summary": "High-conviction tech tilt with strong composite quality.",
            "risks": ["Heavy Information Technology concentration"],
            "trim_candidates": ["NVDA weight exceeds 60%"],
            "add_ideas": ["Consider healthcare or financials for balance"],
            "action_tickers": ["NVDA", "AAPL"],
        }

    monkeypatch.setattr(port_mod, "call_gemini_json", fake_review_gemini)

    with TestClient(main.app) as client:
        # Empty initial portfolio
        p0 = client.get("/api/portfolio").json()
        assert p0["holdings"] == []
        assert p0["total_value"] == 0.0

        # Add NVDA (10 sh @ 100) and AAPL (5 sh @ 200), cash = 1000
        client.put("/api/portfolio/cash", json={"cash": 1000.0})
        client.post("/api/portfolio/holdings", json={"symbol": "NVDA", "shares": 10, "avg_cost": 100, "notes": "Core"})
        p1 = client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "shares": 5, "avg_cost": 200, "notes": ""}).json()

        # NVDA MV = 1400, AAPL MV = 1100 => equities = 2500, cash = 1000, total = 3500
        assert p1["equities_value"] == pytest.approx(2500.0)
        assert p1["total_value"] == pytest.approx(3500.0)
        assert p1["total_cost"] == pytest.approx(2000.0)
        assert p1["total_pnl"] == pytest.approx(500.0)
        assert p1["day_pnl"] == pytest.approx(10 * 2.0 + 5 * (-1.0))
        assert p1["holdings"][0]["symbol"] == "NVDA"
        assert p1["holdings"][0]["weight_pct"] == pytest.approx(40.0)
        expected_weighted_score = (88.0 * 1400.0 + 74.0 * 1100.0) / 2500.0
        assert p1["weighted_score"] == pytest.approx(expected_weighted_score, abs=0.1)

        # Edit AAPL inline
        p_upd = client.put("/api/portfolio/holdings/AAPL", json={"shares": 10, "avg_cost": 200, "notes": "Added"}).json()
        assert p_upd["equities_value"] == pytest.approx(3600.0)

        # AI Review + Cache
        assert client.get("/api/portfolio/ai-review").json() is None
        rev = client.post("/api/portfolio/ai-review", json={"force_refresh": False})
        assert rev.status_code == 200
        assert rev.json()["grade"] == "B+"
        assert calls["review"] == 1

        rev_cached = client.get("/api/portfolio/ai-review")
        assert rev_cached.status_code == 200
        assert rev_cached.json()["summary"] == rev.json()["summary"]
        assert calls["review"] == 1

        # Delete AAPL invalidates cached review and updates holdings
        p_del = client.delete("/api/portfolio/holdings/AAPL").json()
        assert len(p_del["holdings"]) == 1
        assert client.get("/api/portfolio/ai-review").json() is None


def test_portfolio_auto_plan_levels_atr_and_fallback(temp_db, monkeypatch):
    from app.apps.stocks import portfolio as port_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)

    conn = database.get_connection(temp_db)
    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, beta_24m, sma_50, sma_200,
                model_bear_target, model_base_target, model_bull_target
            ) VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                # ATR=5.0 -> 2*ATR=10 => stop 190.0 (-5%)? wait 200-10=190.0; sma_50=182 in [170,190] -> 182*0.99=180.18; base 250 (>= 200*1.08) -> TP=250
                ("AAPL", "AAPL", "Apple Inc.", 200.0, 1.1, 182.0, 175.0, 160.0, 250.0, 290.0),
                # High volatility ATR=12 -> 2*ATR=24 => 100-24=76 clamped to min_stop 85.0 (-15%); model_base < px, model_bull=135 -> TP=135
                ("NVDA", "NVDA", "NVIDIA Corp.", 100.0, 1.8, 99.0, 98.0, 70.0, 88.0, 135.0),
                # No ATR -> beta fallback: beta 1.0 -> cushion 8% -> 100*(1-0.08)=92.0; no model PT above px -> 2.5x R:R = 100 + 2.5*(100-92) = 120.0
                ("MSFT", "MSFT", "Microsoft Corp.", 100.0, 1.0, 105.0, 102.0, 120.0, 95.0, 104.0),
                # Manual stop & target preserved when overwrite=False
                ("HBAN", "HBAN", "Huntington", 15.0, 0.9, 14.0, 13.5, 12.0, 20.0, 24.0),
            ],
        )
        conn.execute(
            "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES "
            "('portfolio_review', '{}', 'm', '2026-12-10T00:00:00Z'), "
            "('prebuy_ai_ranker_with_portfolio', '{}', 'm', '2026-12-10T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    atr_lookup = {"AAPL": 5.0, "NVDA": 12.0, "MSFT": None, "HBAN": 0.4}
    monkeypatch.setattr(port_mod, "_fetch_atr_14", lambda ysym: atr_lookup.get(ysym))

    with TestClient(main.app) as client:
        client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "shares": 5, "avg_cost": 195})
        client.post("/api/portfolio/holdings", json={"symbol": "NVDA", "shares": 10, "avg_cost": 98})
        client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "shares": 4, "avg_cost": 99})
        client.post(
            "/api/portfolio/holdings",
            json={"symbol": "HBAN", "shares": 20, "avg_cost": 13, "stop_loss": 12.22, "price_target": 19.6},
        )

        # Restore cache keys after holding posts so auto-plan invalidation itself is tested
        c_tmp = database.get_connection(temp_db)
        try:
            c_tmp.execute(
                "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES "
                "('portfolio_review', '{}', 'm', '2026-12-10T00:00:00Z'), "
                "('prebuy_ai_ranker_with_portfolio', '{}', 'm', '2026-12-10T00:00:00Z')"
            )
            c_tmp.commit()
        finally:
            c_tmp.close()

        # 1. Fill missing only (overwrite=False)
        r1 = client.post("/api/portfolio/holdings/auto-plan", json={"atr_multiplier": 2.0, "overwrite": False})
        assert r1.status_code == 200, r1.text
        by_sym = {h["symbol"]: h for h in r1.json()["holdings"]}

        assert by_sym["AAPL"]["stop_loss"] == pytest.approx(180.18)
        assert by_sym["AAPL"]["price_target"] == pytest.approx(250.0)
        assert by_sym["NVDA"]["stop_loss"] == pytest.approx(85.0)
        assert by_sym["NVDA"]["price_target"] == pytest.approx(135.0)
        assert by_sym["MSFT"]["stop_loss"] == pytest.approx(92.0)
        assert by_sym["MSFT"]["price_target"] == pytest.approx(120.0)
        # HBAN manual levels preserved
        assert by_sym["HBAN"]["stop_loss"] == pytest.approx(12.22)
        assert by_sym["HBAN"]["price_target"] == pytest.approx(19.6)

        # Caches invalidated
        c_chk = database.get_connection(temp_db)
        try:
            assert c_chk.execute("SELECT count(*) FROM ai_cache").fetchone()[0] == 0
        finally:
            c_chk.close()

        # 2. Single-symbol Recalc with overwrite=True updates HBAN only
        r2 = client.post(
            "/api/portfolio/holdings/auto-plan",
            json={"symbol": "HBAN", "atr_multiplier": 2.0, "overwrite": True},
        )
        assert r2.status_code == 200, r2.text
        hban = next(h for h in r2.json()["holdings"] if h["symbol"] == "HBAN")
        # 15 - 2*0.4 = 14.2 clamped to max_stop 15*0.95=14.25 -> 14.2; supports_in_band has sma_50=14.0, sma_200=13.5 => 14.0*0.99 = 13.86
        assert hban["stop_loss"] == pytest.approx(13.86)
        assert hban["price_target"] == pytest.approx(20.0)


def test_news_digest_endpoint(temp_db, monkeypatch):
    from app.apps.stocks import ai as ai_mod

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(
        ai_mod,
        "get_wsj_news",
        lambda conn=None, force_refresh=False: {
            "articles": [
                {
                    "publisher": "WSJ",
                    "category": "Markets",
                    "title": "Stocks Rally as Treasury Yields Retreat",
                    "summary": "S&P 500 advances led by mega-cap tech.",
                    "tickers": ["NVDA", "AAPL"],
                }
            ]
        },
    )

    calls = {"digest": 0}

    def fake_digest_gemini(api_key, prompt, temperature=0.25, timeout=45):
        calls["digest"] += 1
        return {
            "tone": "Bullish",
            "summary": "Broad equity strength as yields ease.",
            "top_stories": ["S&P 500 rallies on softer yields"],
            "catalyst_highlights": ["NVDA gains ahead of AI demand updates"],
            "tickers": ["NVDA", "AAPL"],
        }

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_digest_gemini)

    conn = database.get_connection(temp_db)
    try:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
    finally:
        conn.close()

    with TestClient(main.app) as client:
        assert client.get("/api/news/digest").json() is None
        r1 = client.post("/api/news/digest", json={"force_refresh": False})
        assert r1.status_code == 200
        body = r1.json()
        assert body["tone"] == "Bullish"
        assert "NVDA" in body["tickers"]
        assert calls["digest"] == 1

        r2 = client.get("/api/news/digest")
        assert r2.status_code == 200
        assert r2.json()["summary"] == body["summary"]
        assert calls["digest"] == 1


def test_macro_signals_and_bb_squeeze():
    from app.apps.stocks.markets import compute_macro_signals
    from app.apps.stocks.technicals import compute_technicals

    dates = pd.date_range("2026-01-01", periods=160, freq="B")
    frames = {
        "^TNX": pd.DataFrame({"Close": np.linspace(4.0, 4.3, 160)}, index=dates),
        "^IRX": pd.DataFrame({"Close": np.linspace(4.5, 4.1, 160)}, index=dates),
        "HYG": pd.DataFrame({"Close": np.linspace(76.0, 80.0, 160)}, index=dates),
        "IEF": pd.DataFrame({"Close": np.linspace(95.0, 95.5, 160)}, index=dates),
        "HG=F": pd.DataFrame({"Close": np.linspace(4.0, 4.4, 160)}, index=dates),
        "GC=F": pd.DataFrame({"Close": np.linspace(2600.0, 2620.0, 160)}, index=dates),
        "DX-Y.NYB": pd.DataFrame({"Close": np.linspace(104.0, 102.0, 160)}, index=dates),
    }

    macros = compute_macro_signals(frames)
    keys = [m["key"] for m in macros]
    assert keys == ["yield_curve_10y_3m", "credit_hyg_ief", "copper_gold", "us_dollar"]
    yc = next(m for m in macros if m["key"] == "yield_curve_10y_3m")
    assert yc["value"] == pytest.approx(0.2, abs=0.05)

    # Tight low-volatility tail should trigger bb_squeeze == 1
    early = 100.0 + np.sin(np.linspace(0, 12, 130)) * 6.0
    tight = np.full(30, 100.0) + np.sin(np.linspace(0, 3, 30)) * 0.05
    closes = np.concatenate([early, tight])
    df = pd.DataFrame(
        {
            "Open": closes - 0.02,
            "High": closes + 0.05,
            "Low": closes - 0.05,
            "Close": closes,
            "Volume": np.full(160, 1_000_000.0),
        },
        index=dates,
    )
    tech = compute_technicals(df)
    assert tech["latest"]["bb_squeeze"] == 1
    assert tech["overview"]["bb_squeeze"] == 1


def test_insider_feed_on_demand_and_persistent_cache(temp_db, monkeypatch):
    from app.apps.stocks import insider

    insider.invalidate_insider_cache()
    client = TestClient(main.app)

    def fail_network(*args, **kwargs):
        raise AssertionError("SEC EDGAR should not be called on initial on-demand load")

    monkeypatch.setattr(insider.requests, "get", fail_network)

    # Default load returns empty on-demand snapshot without network call
    r0 = client.get("/api/insider/feed")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["transactions"] == []
    assert d0["updated_at"] == ""

    # On-demand force_refresh fetches Form 4 entries and persists to SQLite
    sample_atom = """<?xml version="1.0" encoding="ISO-8859-1"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>4 - Apple Inc (0000320193) (Issuer)</title>
        <link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/320193/000032019326000001-index.htm"/>
        <updated>2026-12-06T20:00:00-05:00</updated>
      </entry>
    </feed>"""

    class FakeResp:
        status_code = 200
        text = sample_atom

    monkeypatch.setattr(insider.requests, "get", lambda *args, **kwargs: FakeResp())
    monkeypatch.setattr(
        insider,
        "_fetch_single_form4",
        lambda entry: [
            {
                "symbol": "AAPL",
                "company_name": "Apple Inc",
                "insider_name": "Tim Cook",
                "insider_title": "CEO",
                "action": "Buy",
                "transaction_code": "P",
                "transaction_date": "2026-12-05",
                "filed_at": entry["filed_at"],
                "shares": 5000.0,
                "price": 190.0,
                "value": 950000.0,
                "shares_after": 3280000.0,
                "filing_url": entry["index_url"],
                "in_watchlist": False,
                "is_owned": False,
                "source": "SEC EDGAR",
            }
        ],
    )

    r1 = client.get("/api/insider/feed?force_refresh=true")
    assert r1.status_code == 200
    d1 = r1.json()
    assert len(d1["transactions"]) == 1
    assert d1["buy_count"] == 1
    assert d1["buy_value"] == 950000.0
    assert d1["updated_at"] != ""

    # Clear RAM cache and block network again -> default GET restores persisted snapshot + timestamp
    insider.invalidate_insider_cache()
    monkeypatch.setattr(insider.requests, "get", fail_network)
    r2 = client.get("/api/insider/feed")
    assert r2.status_code == 200
    d2 = r2.json()
    assert len(d2["transactions"]) == 1
    assert d2["transactions"][0]["symbol"] == "AAPL"
    assert d2["updated_at"] == d1["updated_at"]

    insider.invalidate_insider_cache()


def test_company_profile_extraction_in_catalysts(temp_db, monkeypatch):
    from app.apps.stocks import market_data
    from app.apps.stocks.routers import stocks as stocks_router

    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist, price, data_source
            ) VALUES ('GOOG', 'GOOG', 'Alphabet Inc.', '', '', 0, 1, 190.0, 'test')
            """
        )
        conn.commit()

    class FakeTicker:
        def __init__(self, sym):
            self.info = {
                "longBusinessSummary": "Alphabet Inc. offers various products and platforms globally across Google Services, Google Cloud, and Other Bets.",
                "sector": "Communication Services",
                "industry": "Internet Content & Information",
                "website": "https://abc.xyz",
                "city": "Mountain View",
                "state": "CA",
                "country": "United States",
                "fullTimeEmployees": 183323,
                "exchange": "NMS",
                "quoteType": "EQUITY",
                "companyOfficers": [
                    {"name": "Sundar Pichai", "title": "Chief Executive Officer & Director"},
                    {"name": "Anat Ashkenazi", "title": "Chief Financial Officer"},
                ],
                "grossMargins": 0.582,
                "operatingMargins": 0.321,
                "profitMargins": 0.277,
                "returnOnEquity": 0.329,
                "returnOnAssets": 0.168,
                "totalRevenue": 350000000000.0,
                "freeCashflow": 72800000000.0,
                "enterpriseToEbitda": 18.4,
                "priceToBook": 7.1,
                "heldPercentInstitutions": 0.614,
                "currentPrice": 190.0,
                "targetMeanPrice": 215.0,
            }
            self.earnings_history = None
            self.earnings_dates = None
            self.news = []

        def get_calendar(self):
            return {}

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(stocks_router, "get_wsj_news_for_stock", lambda *args, **kwargs: [])

    client = TestClient(main.app)
    r = client.get("/api/stocks/GOOG/catalysts")
    assert r.status_code == 200, r.text
    prof = r.json()["company_profile"]
    assert prof is not None
    assert prof["exchange"] == "NASDAQ"
    assert prof["headquarters"] == "Mountain View, CA, United States"
    assert prof["employees"] == 183323
    assert prof["ceo"] == "Sundar Pichai"
    assert prof["website"] == "https://abc.xyz"
    assert prof["gross_margin"] == pytest.approx(0.582)
    assert prof["free_cashflow"] == pytest.approx(72800000000.0)

    # Also verified sector/industry backfilled onto stocks table
    with database.get_connection() as conn:
        row = conn.execute("SELECT sector, industry FROM stocks WHERE symbol = 'GOOG'").fetchone()
        assert row["sector"] == "Communication Services"
        assert row["industry"] == "Internet Content & Information"


def test_fetch_chart_series_all_time_downsampling(monkeypatch):
    from app.apps.stocks import market_data

    # 2200 business days (~8.5 years) triggers weekly downsampling when period='ALL'
    dates = pd.date_range("2018-01-01", periods=2200, freq="B")
    closes = 50.0 + np.linspace(0, 150, 2200)
    hist_df = pd.DataFrame(
        {
            "Open": closes - 0.5,
            "High": closes + 1.0,
            "Low": closes - 1.0,
            "Close": closes,
            "Volume": np.full(2200, 1_000_000.0),
        },
        index=dates,
    )

    seen_periods = []

    class FakeTicker:
        def __init__(self, sym):
            pass

        def history(self, period="3y", interval="1d"):
            seen_periods.append(period)
            return hist_df

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTicker)

    res_all = market_data.fetch_chart_series("AAPL", period="ALL")
    assert seen_periods[-1] == "max"
    assert res_all["period"] == "ALL"
    # Weekly downsampled so significantly fewer than 2200 daily bars (~450 weeks), keeping full 2018 start
    assert 300 < len(res_all["candles"]) < 600
    assert res_all["candles"][0]["time"].startswith("2018-")
    # First ~200 trading days (~39 weeks) lack SMA 200; every emitted SMA 200 timestamp aligns cleanly to a candle
    candle_times = [c["time"] for c in res_all["candles"]]
    sma200_times = [p["time"] for p in res_all["sma_200"]]
    assert candle_times == sorted(candle_times)
    assert sma200_times == sorted(sma200_times)
    assert set(sma200_times).issubset(set(candle_times))
    assert len(sma200_times) > 350


def test_fetch_chart_series_1w_intraday_and_daily_fallback(temp_db, monkeypatch):
    from datetime import datetime, timezone
    from app.apps.stocks import charts, market_data

    charts.clear_chart_cache()

    daily_dates = pd.date_range(end=datetime.now(timezone.utc).strftime("%Y-%m-%d"), periods=260, freq="B")
    daily_closes = 100.0 + np.linspace(0, 30, len(daily_dates))
    daily_df = pd.DataFrame(
        {
            "Open": daily_closes - 0.5,
            "High": daily_closes + 1.0,
            "Low": daily_closes - 1.0,
            "Close": daily_closes,
            "Volume": np.full(len(daily_dates), 2_000_000.0),
        },
        index=daily_dates,
    )

    # 8 ET trading sessions of 30m bars (13 bars per day, 09:30..15:30 ET)
    intra_slots = []
    for d in pd.date_range("2026-12-04", periods=8, freq="B"):
        for hh, mm in [
            (9, 30), (10, 0), (10, 30), (11, 0), (11, 30), (12, 0),
            (12, 30), (13, 0), (13, 30), (14, 0), (14, 30), (15, 0), (15, 30),
        ]:
            intra_slots.append(pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=hh, minute=mm, tz="America/New_York"))
    intra_closes = 125.0 + np.linspace(0, 5, len(intra_slots))
    intra_df = pd.DataFrame(
        {
            "Open": intra_closes - 0.2,
            "High": intra_closes + 0.4,
            "Low": intra_closes - 0.4,
            "Close": intra_closes,
            "Volume": np.full(len(intra_slots), 100_000.0),
        },
        index=pd.DatetimeIndex(intra_slots),
    )

    state = {"allow_intraday": True}

    class FakeTicker:
        def __init__(self, sym):
            pass

        def history(self, period="3y", interval="1d"):
            if interval == "30m":
                return intra_df if state["allow_intraday"] else pd.DataFrame()
            return daily_df

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTicker)

    # 1. Intraday 30m 1W returns Unix epoch ints for last 5 ET trading sessions + daily perf/overview
    res_1w = market_data.fetch_chart_series("AAPL", period="1W")
    assert res_1w["period"] == "1W"
    assert len(res_1w["candles"]) == 5 * 13
    assert isinstance(res_1w["candles"][0]["time"], int)
    assert res_1w["candles"] == sorted(res_1w["candles"], key=lambda c: c["time"])
    assert res_1w["performance"]["y1"] is not None or res_1w["performance"]["m6"] is not None
    assert "ma_trend" in res_1w["technical_overview"]

    # 2. HTTP endpoint GET /api/stocks/{symbol}?period=1W succeeds
    with database.get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO stocks (symbol, yahoo_symbol, name, is_benchmark, in_watchlist, price, data_source) "
            "VALUES ('AAPL', 'AAPL', 'Apple Inc.', 0, 1, 130.0, 'test')"
        )
        conn.commit()
    client = TestClient(main.app)
    r_ep = client.get("/api/stocks/AAPL?period=1W")
    assert r_ep.status_code == 200
    assert r_ep.json()["chart"]["period"] == "1W"
    assert len(r_ep.json()["chart"]["candles"]) == 65

    # 3. Empty intraday falls back cleanly to recent daily bars
    charts.clear_chart_cache()
    state["allow_intraday"] = False
    res_fb = market_data.fetch_chart_series("AAPL", period="1W")
    assert res_fb["period"] == "1W"
    assert len(res_fb["candles"]) > 0
    assert isinstance(res_fb["candles"][0]["time"], str)


def test_catalysts_financials_name_backfill_and_cache(temp_db, monkeypatch):
    from app.apps.stocks import market_data
    from app.apps.stocks.routers import stocks as stocks_router

    stocks_router._CATALYSTS_CACHE.clear()

    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist, price, data_source
            ) VALUES ('OXY', 'OXY', 'Occidental Petroleum Corporatio', 'Energy', '', 0, 1, 54.5, 'test')
            """
        )
        conn.commit()

    calls = {"count": 0}

    class FakeTicker:
        def __init__(self, sym):
            calls["count"] += 1
            self.info = {
                "longName": "Occidental Petroleum Corporation",
                "sector": "Energy",
                "industry": "Oil & Gas E&P",
                "currentPrice": 54.5,
            }
            self.earnings_history = None
            self.earnings_dates = None
            self.news = []
            self.income_stmt = pd.DataFrame(
                {
                    pd.Timestamp("2025-12-31"): [28_000_000_000.0, 4_200_000_000.0],
                    pd.Timestamp("2024-12-31"): [26_500_000_000.0, 3_800_000_000.0],
                },
                index=["Total Revenue", "Net Income"],
            )
            self.cashflow = pd.DataFrame(
                {
                    pd.Timestamp("2025-12-31"): [5_500_000_000.0],
                    pd.Timestamp("2024-12-31"): [4_900_000_000.0],
                },
                index=["Free Cash Flow"],
            )
            self.quarterly_income_stmt = pd.DataFrame(
                {
                    pd.Timestamp("2025-12-31"): [7_100_000_000.0, 1_100_000_000.0],
                    pd.Timestamp("2025-09-30"): [6_900_000_000.0, 950_000_000.0],
                },
                index=["Total Revenue", "Net Income"],
            )
            self.quarterly_cashflow = pd.DataFrame(
                {
                    pd.Timestamp("2025-12-31"): [1_450_000_000.0],
                    pd.Timestamp("2025-09-30"): [1_200_000_000.0],
                },
                index=["Free Cash Flow"],
            )
            self.dividends = pd.Series(
                [0.22, 0.24],
                index=[pd.Timestamp("2025-09-10"), pd.Timestamp("2025-12-10")],
            )

        def get_calendar(self):
            return {}

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(stocks_router, "get_wsj_news_for_stock", lambda *args, **kwargs: [])

    client = TestClient(main.app)
    r1 = client.get("/api/stocks/OXY/catalysts")
    assert r1.status_code == 200, r1.text
    body1 = r1.json()
    assert calls["count"] == 1
    assert body1["company_profile"]["company_name"] == "Occidental Petroleum Corporation"
    assert [p["period"] for p in body1["financials_annual"]] == ["2024", "2025"]
    assert body1["financials_annual"][-1]["revenue"] == pytest.approx(28_000_000_000.0)
    assert body1["financials_annual"][-1]["free_cashflow"] == pytest.approx(5_500_000_000.0)
    assert [p["period"] for p in body1["financials_quarterly"]] == ["2025-Q3", "2025-Q4"]
    assert body1["dividend_events"] == [
        {"date": "2025-09-10", "amount": 0.22},
        {"date": "2025-12-10", "amount": 0.24},
    ]

    # Truncated name should be backfilled in SQLite
    with database.get_connection() as conn:
        row = conn.execute("SELECT name FROM stocks WHERE symbol = 'OXY'").fetchone()
        assert row["name"] == "Occidental Petroleum Corporation"

    # Second call hits cache without invoking Ticker again
    r2 = client.get("/api/stocks/OXY/catalysts")
    assert r2.status_code == 200
    assert calls["count"] == 1

    # force_refresh=true bypasses cache
    r3 = client.get("/api/stocks/OXY/catalysts?force_refresh=true")
    assert r3.status_code == 200
    assert calls["count"] == 2


def test_notes_upsert_for_non_watchlist_ticker(temp_db):
    client = TestClient(main.app)
    r = client.put("/api/stocks/QQQ/notes", json={"notes": "Core tech index DCA level"})
    assert r.status_code == 200, r.text
    assert r.json()["symbol"] == "QQQ"
    assert r.json()["notes"] == "Core tech index DCA level"

    with database.get_connection() as conn:
        row = conn.execute("SELECT notes, in_watchlist FROM stocks WHERE symbol = 'QQQ'").fetchone()
        assert row is not None
        assert row["notes"] == "Core tech index DCA level"
        assert row["in_watchlist"] == 0


def test_ai_memo_enriched_inputs_and_cross_app_surfacing(temp_db, monkeypatch):
    import json
    from app.apps.stocks import ai as ai_mod
    from app.apps.stocks import portfolio as port_mod
    from app.apps.stocks import prebuy as prebuy_mod
    from app.apps.stocks import routers
    from app.apps.stocks.insider import INSIDER_FEED_CACHE_KEY

    monkeypatch.setattr(ai_mod, "get_markets_overview", lambda force_refresh=False: {"sentiment": {"score": 68, "sentiment": "Greed"}})
    monkeypatch.setattr(ai_mod, "get_wsj_news_for_stock", lambda sym, name=None, conn=None, limit=5: [])
    monkeypatch.setattr(ai_mod, "get_recent_form4_symbols", lambda: {"NVDA"})
    monkeypatch.setattr(
        ai_mod,
        "fetch_stock_catalysts",
        lambda ysym: {
            "next_earnings_date": "2027-02-25",
            "earnings_history": [{"quarter": "2026-11-18", "eps_estimate": 0.85, "eps_actual": 0.92, "surprise_pct": 0.082}],
            "financials_annual": [{"period": "2025", "revenue": 130_000_000_000.0, "net_income": 72_000_000_000.0, "free_cashflow": 60_000_000_000.0}],
            "financials_quarterly": [{"period": "2026-Q3", "revenue": 35_000_000_000.0, "net_income": 19_000_000_000.0, "free_cashflow": 16_000_000_000.0}],
            "company_profile": {"industry": "Semiconductors", "gross_margin": 0.75, "roe": 0.91},
            "analyst_targets": {"target_mean": 170.0},
            "news": [],
        },
    )
    monkeypatch.setattr(
        prebuy_mod,
        "get_markets_overview",
        lambda force_refresh=False: {"sentiment": {"score": 68, "sentiment": "Greed"}},
    )
    monkeypatch.setattr(
        port_mod,
        "get_markets_overview",
        lambda force_refresh=False: {"sentiment": {"score": 68, "sentiment": "Greed"}},
    )
    monkeypatch.setattr(
        ai_mod,
        "fetch_chart_series",
        lambda ysym, period="1Y": {
            "technical_overview": {
                "overall_signal": "Bullish",
                "ma_trend": "Golden Cross",
                "ma_stack": "Stage 2 Bull Stack",
                "atr_14": 4.2,
                "ext_from_sma50_pct": 0.06,
                "room_to_run_rr": 2.4,
                "support_resistance": [
                    {"type": "Resistance", "level": 155.0, "distance_pct": 0.123, "touches": 3, "strength": "Major", "confluence": ["52W High"]},
                    {"type": "Support", "level": 127.5, "distance_pct": -0.076, "touches": 3, "strength": "Major", "confluence": ["SMA 50", "S/R Flip"]},
                ],
            }
        },
    )
    from app.apps.stocks.routers import stocks as stocks_router
    monkeypatch.setattr(
        stocks_router,
        "fetch_chart_series",
        lambda ysym, period="1Y", fallback=None: {
            "period": period,
            "candles": [],
            "sma_20": [],
            "sma_50": [],
            "sma_200": [],
            "ema_12": [],
            "ema_26": [],
            "rsi_14": [],
            "macd": [],
            "bb_upper": [],
            "bb_lower": [],
            "performance": {},
            "technical_overview": {},
        },
    )

    with database.get_connection(temp_db) as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-key"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, pe_fwd, peg_fwd, eps_growth_fwd, composite_score, signal_tier, notes
            ) VALUES
                ('NVDA', 'NVDA', 'NVIDIA Corporation', 'Information Technology', 0, 1, 138.0, 32.0, 1.1, 0.35, 86.5, 'Strong Buy', 'AI datacenter moat'),
                ('AMD', 'AMD', 'Advanced Micro Devices', 'Information Technology', 0, 1, 145.0, 28.0, 1.3, 0.25, 74.0, 'Buy', '')
            """
        )
        stock_schema.record_score_snapshot(conn, "NVDA", 82.0, 132.0, "Strong Buy", "2026-11-30")
        stock_schema.record_score_snapshot(conn, "NVDA", 86.5, 138.0, "Strong Buy", "2026-12-06")
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, 'sec-edgar', '2026-12-06T12:00:00+00:00')
            """,
            (
                INSIDER_FEED_CACHE_KEY,
                json.dumps({
                    "transactions": [
                        {"symbol": "NVDA", "insider_name": "Jensen Huang", "insider_title": "CEO", "action": "Buy", "transaction_date": "2026-12-04", "value": 2500000}
                    ]
                }),
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('NVDA', 10, 110.0, 'Core AI hold', '2026-12-06T00:00:00Z')"
        )
        conn.execute(
            "INSERT OR REPLACE INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, notes, added_at, updated_at) VALUES ('NVDA', 'pullback', 128.0, 115.0, 175.0, 2000.0, 'Add on dip', '2026-12-06T00:00:00Z', '2026-12-06T00:00:00Z')"
        )
        conn.commit()

    captured_prompts = []

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        captured_prompts.append(prompt)
        low = prompt.lower()
        if "investment memo for nvda" in low:
            return {
                "verdict": "Hold / Watch",
                "conviction": "High",
                "executive_summary": "Rich short-term multiple vs AMD.",
                "bull_case": ["Dominant CUDA ecosystem"],
                "bear_case": ["Customer capex digestion risk"],
                "catalyst_watch": ["Earnings 2027-02-25"],
                "entry_timing": "Wait for pullback toward 128 target entry.",
            }
        if "pre-buy watch queue" in low:
            return {
                "headline": "Stage NVDA cautiously",
                "summary": "Wait for pullback.",
                "ranked_picks": [
                    {
                        "rank": 1,
                        "symbol": "NVDA",
                        "action": "Wait for Pullback",
                        "suggested_allocation": 1500,
                        "rationale": "AI memo favors pullback to 128.",
                        "risk_flag": "",
                    }
                ],
                "portfolio_fit_notes": ["Already held at 10 shares"],
                "cash_plan": "Deploy on dip.",
            }
        return {
            "grade": "B+",
            "summary": "Solid AI exposure.",
            "risks": ["Concentration in IT"],
            "trim_candidates": ["Watch NVDA valuation"],
            "add_ideas": ["Diversify outside tech"],
            "action_tickers": ["NVDA"],
        }

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(prebuy_mod, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(port_mod, "call_gemini_json", fake_gemini)

    client = TestClient(main.app)

    # 1. Generate memo and confirm enriched context was fed in prompt
    memo_res = client.post("/api/ai/memo/NVDA", json={"force_refresh": True})
    assert memo_res.status_code == 200, memo_res.text
    memo_prompt = captured_prompts[0]
    for expected in (
        "Semiconductors",
        "130000000000.0",
        "AMD",
        "Jensen Huang",
        "AI datacenter moat",
        "Core AI hold",
        "128.0",
        "Greed",
        "Stage 2 Bull Stack",
        "127.5",
        "S/R Flip",
    ):
        assert expected in memo_prompt

    # 2. Confirm cached AI rating surfaces across stocks list, detail, compare, prebuy, and portfolio
    #    while composite_score & signal_tier remain purely quantitative
    stocks_list = client.get("/api/stocks").json()
    nvda_list = next(s for s in stocks_list if s["symbol"] == "NVDA")
    assert nvda_list["composite_score"] == pytest.approx(86.5)
    assert nvda_list["signal_tier"] == "Strong Buy"
    assert nvda_list["ai_verdict"] == "Hold / Watch"
    assert nvda_list["ai_conviction"] == "High"

    detail_json = client.get("/api/stocks/NVDA").json()["stock"]
    assert detail_json["ai_verdict"] == "Hold / Watch"
    assert detail_json["ai_conviction"] == "High"

    cmp_json = client.post("/api/stocks/compare", json={"symbols": ["NVDA", "AMD"]}).json()
    nvda_cmp = next(s for s in cmp_json if s["symbol"] == "NVDA")
    assert nvda_cmp["ai_verdict"] == "Hold / Watch"

    pb_json = client.get("/api/prebuy").json()
    nvda_pb = next(i for i in pb_json["items"] if i["symbol"] == "NVDA")
    assert nvda_pb["ai_verdict"] == "Hold / Watch"
    assert nvda_pb["ai_conviction"] == "High"

    port_json = client.get("/api/portfolio").json()
    nvda_port = next(h for h in port_json["holdings"] if h["symbol"] == "NVDA")
    assert nvda_port["ai_verdict"] == "Hold / Watch"
    assert nvda_port["ai_conviction"] == "High"

    # 3. Confirm Pre-Buy AI Ranker & Portfolio AI Review receive cached AI memos in their prompts
    r_rank = client.post("/api/prebuy/ai-rank", json={"force_refresh": True})
    assert r_rank.status_code == 200, r_rank.text
    assert "cached_ai_memo" in captured_prompts[1]
    assert "Dominant CUDA ecosystem" in captured_prompts[1]

    r_rev = client.post("/api/portfolio/ai-review", json={"force_refresh": True})
    assert r_rev.status_code == 200, r_rev.text
    assert "cached_ai_memos" in captured_prompts[2]
    assert "Customer capex digestion risk" in captured_prompts[2]


def test_technicals_sr_touches_confluence_slopes_and_stack():
    from app.apps.stocks.technicals import compute_technicals

    dates = pd.date_range("2025-09-01", periods=250, freq="B")
    # Build steady uptrend with periodic pullbacks that create repeated swing highs/lows
    trend = np.linspace(100.0, 220.0, 250)
    wave = np.sin(np.linspace(0, 12 * np.pi, 250)) * 2.5
    closes = trend + wave
    df = pd.DataFrame(
        {
            "Open": closes - 0.5,
            "High": closes + 1.5,
            "Low": closes - 1.5,
            "Close": closes,
            "Volume": np.full(250, 2_000_000.0),
        },
        index=dates,
    )

    res = compute_technicals(df)
    ov = res["overview"]
    assert ov["ma_stack"] in ("Stage 2 Bull Stack", "Pullback in Uptrend", "Mixed")
    assert ov["ext_from_sma50_pct"] is not None
    assert ov["ext_from_sma50_atr"] is not None

    slopes = {row["indicator"]: row["slope"] for row in ov["moving_averages"]}
    for row in ov["moving_averages"]:
        assert row["distance_pct"] is not None
        assert row["slope"] in ("Rising", "Flat", "Falling")
    assert slopes["SMA (50)"] == "Rising"
    assert slopes["SMA (200)"] == "Rising"

    sr = ov["support_resistance"]
    supports = [r for r in sr if r["type"] == "Support"]
    resistances = [r for r in sr if r["type"] == "Resistance"]
    assert len(supports) >= 1
    assert len(resistances) >= 1
    assert all("touches" in r and "strength" in r and "confluence" in r for r in sr)
    assert any(r["strength"] in ("Major", "Moderate") for r in sr if r["type"] != "Current")
    assert ov["room_to_run_rr"] is not None and ov["room_to_run_rr"] > 0


def test_sec_filings_summarize_earnings_call_and_official_youtube(temp_db, monkeypatch):
    from app.apps.stocks import filings as filings_mod

    filings_mod._CIK_CACHE["ts"] = None
    filings_mod._CIK_CACHE["map"] = {}
    filings_mod._SUBMISSIONS_CACHE.clear()

    with database.get_connection(temp_db) as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist, price)
            VALUES ('AAPL', 'AAPL', 'Apple Inc.', 'Information Technology', 0, 1, 225.0)
            """
        )
        conn.commit()

    class FakeResp:
        def __init__(self, status_code=200, text="", json_data=None):
            self.status_code = status_code
            self.text = text
            self._json = json_data

        def json(self):
            return self._json

    requested_urls = []

    def fake_get(url, headers=None, timeout=10):
        requested_urls.append(url)
        if "company_tickers.json" in url:
            return FakeResp(json_data={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}})
        if "CIK0000320193.json" in url:
            return FakeResp(
                json_data={
                    "filings": {
                        "recent": {
                            "form": ["8-K", "10-Q", "10-K"],
                            "accessionNumber": [
                                "0000320193-26-000010",
                                "0000320193-26-000008",
                                "0000320193-25-000106",
                            ],
                            "filingDate": ["2026-11-01", "2026-08-02", "2025-11-01"],
                            "reportDate": ["2026-09-28", "2026-06-29", "2025-09-27"],
                            "primaryDocument": ["aapl-8k.htm", "aapl-10q.htm", "aapl-10k.htm"],
                            "primaryDocDescription": ["8-K", "10-Q", "10-K"],
                            "items": [["2.02", "9.01"], [], []],
                        }
                    }
                }
            )
        if url.endswith("/index.json"):
            return FakeResp(
                json_data={
                    "directory": {
                        "item": [
                            {"name": "aapl-8k.htm"},
                            {"name": "ex99-1earnings.htm"},
                        ]
                    }
                }
            )
        if "ex99-1earnings.htm" in url:
            return FakeResp(
                text="<html><body><h1>Apple Q4 Results</h1><p>Revenue reached $95.0B, up 8% YoY with Services record margin and strong iPhone demand.</p></body></html>"
            )
        if "apple.com" in url:
            return FakeResp(
                text='<html><head><script type="application/ld+json">{"@type":"Organization","sameAs":["https://www.youtube.com/@Apple","https://x.com/apple"]}</script></head><body><a href="https://www.youtube.com/watch?v=ignored">Watch</a></body></html>'
            )
        return FakeResp(status_code=404, text="")

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        low = prompt.lower()
        if "summarizing an sec" in low:
            return {
                "headline": "Apple delivers $95B revenue with Services strength",
                "tone": "Bullish",
                "executive_summary": "Top-line rose 8% YoY on Services record margins.",
                "key_metrics": ["Revenue $95.0B (+8% YoY)"],
                "guidance_updates": ["Gross margin guided 46-47%"],
                "segment_highlights": ["Services grew double digits"],
                "risk_flags": ["FX headwinds in Europe"],
            }
        return {
            "quarter_label": "Q4 2026",
            "management_tone": "Confident",
            "headline": "Management confident on AI upgrade cycle and Services expansion",
            "executive_summary": "Prepared remarks highlighted ecosystem retention and solid Q&A margin defense.",
            "guidance_highlights": ["Q1 gross margin 46.5%"],
            "qa_pushback": ["Analysts pressed on China demand elasticity"],
            "key_quotes": ["Services reached an all-time revenue record."],
            "bullish_signals": ["Active installed base hit new high"],
            "red_flags": ["Component cost inflation"],
        }

    monkeypatch.setattr(filings_mod, "call_gemini_json", fake_gemini)

    client = TestClient(main.app)

    # 1. List SEC filings
    f_res = client.get("/api/stocks/AAPL/filings")
    assert f_res.status_code == 200, f_res.text
    f_body = f_res.json()
    assert f_body["cik"] == "0000320193"
    assert len(f_body["filings"]) == 3
    eight_k = next(x for x in f_body["filings"] if x["form"] == "8-K")
    assert eight_k["is_earnings_release"] is True
    assert eight_k["has_summary"] is False

    # 2. Summarize 8-K (verifies Exhibit 99.1 resolution + caching)
    s_res = client.post(
        "/api/stocks/AAPL/filings/summarize",
        json={
            "accession_number": eight_k["accession_number"],
            "form": eight_k["form"],
            "primary_document": eight_k["primary_document"],
            "filing_url": eight_k["filing_url"],
        },
    )
    assert s_res.status_code == 200, s_res.text
    s_body = s_res.json()
    assert s_body["tone"] == "Bullish"
    assert any("ex99-1earnings.htm" in u for u in requested_urls)

    f_res2 = client.get("/api/stocks/AAPL/filings")
    assert f_res2.json()["latest_brief"]["headline"] == s_body["headline"]
    assert any(x["has_summary"] for x in f_res2.json()["filings"])

    # 3. Earnings call transcript analyzer + cached GET
    long_transcript = "Good afternoon everyone and welcome to Apple Q4 2026 earnings conference call. " * 6
    c_res = client.post(
        "/api/stocks/AAPL/earnings-call",
        json={"transcript_text": long_transcript, "quarter_label": "Q4 2026"},
    )
    assert c_res.status_code == 200, c_res.text
    assert c_res.json()["management_tone"] == "Confident"
    c_cached = client.get("/api/stocks/AAPL/earnings-call")
    assert c_cached.status_code == 200
    assert c_cached.json()["headline"] == c_res.json()["headline"]

    # 4. Official YouTube discovery from website JSON-LD
    y_res = client.get("/api/stocks/AAPL/official-youtube?website=https://www.apple.com")
    assert y_res.status_code == 200, y_res.text
    y_body = y_res.json()
    assert y_body["channel_url"] == "https://www.youtube.com/@Apple"
    assert y_body["channel_handle"] == "@Apple"
    assert y_body["source"] == "website"
    assert y_body["is_followed"] is False


def test_yahoo_fundamentals_mapping_and_yield_scaling(monkeypatch):
    import pandas as pd
    from app.apps.stocks import market_data

    # Low percentage yield (0.20%) disambiguated against dividendRate / price (0.40 / 200.0 = 0.002)
    assert abs(market_data._normalize_dividend_yield(
        {"dividendYield": 0.20, "dividendRate": 0.40}, price=200.0
    ) - 0.002) < 1e-6
    assert abs(market_data._normalize_dividend_yield(
        {"dividendYield": 2.45, "dividendRate": 4.90}, price=200.0
    ) - 0.0245) < 1e-6
    assert abs(market_data._normalize_dividend_yield(
        {"dividendYield": 0.0245, "dividendRate": 4.90}, price=200.0
    ) - 0.0245) < 1e-6

    dates = pd.date_range("2025-01-01", periods=70, freq="B")
    hist_df = pd.DataFrame(
        {
            "Open": [100.0] * 70,
            "High": [101.0] * 70,
            "Low": [99.0] * 70,
            "Close": [100.0] * 69 + [100.45],
            "Volume": [1_000_000] * 70,
        },
        index=dates,
    )
    eh_df = pd.DataFrame(
        {
            "epsEstimate": [1.80, 2.00],
            "epsActual": [1.85, 2.20],
        },
        index=pd.to_datetime(["2026-06-30", "2026-09-30"]),
    )

    class FakeTicker:
        def __init__(self, sym):
            self.info = {
                "shortName": "Test Corp",
                "currentPrice": None,
                "previousClose": None,
                "regularMarketChangePercent": 0.45,  # +0.45%, below 1.0 threshold
                "marketCap": 20_000_000_000,
                "operatingCashflow": 1_000_000_000,
                "ebitdaMargins": 0.42,  # Should NEVER populate ebitda_fwd
                "forwardEps": 12.0,     # Should NEVER populate eps_estimate
                "trailingEps": 8.0,     # Should NEVER populate eps_actual
                "dividendYield": 0.20,  # 0.20% -> 0.002 via div_rate/price
                "dividendRate": 0.20,
            }
            self.earnings_history = eh_df

        def history(self, period="3y", interval="1d"):
            return hist_df

    # Force candles fallback not to compute change_pct from prev_close -> test raw regularMarketChangePercent branch
    class FakeTickerQuoteOnly(FakeTicker):
        def history(self, period="3y", interval="1d"):
            return pd.DataFrame()

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTicker)
    res = market_data.fetch_yahoo_ticker_data("TEST")
    assert res["ok"] is True
    fields = res["fields"]
    assert abs(fields["price_to_cf"] - 20.0) < 1e-6
    assert "ebitda_fwd" not in fields
    assert fields["eps_estimate"] == 2.00
    assert fields["eps_actual"] == 2.20
    assert abs(fields["yield_fwd"] - 0.002) < 1e-6

    monkeypatch.setattr(market_data.yf, "Ticker", FakeTickerQuoteOnly)
    res_q = market_data.fetch_yahoo_ticker_data("TEST")
    assert abs(res_q["fields"]["change_pct"] - 0.0045) < 1e-6


def test_sec_8k_sorting_newest_first_and_latest_brief_date_guard(temp_db, monkeypatch):
    from app.apps.stocks import filings as filings_mod
    from app.core.database import get_connection

    filings_mod._CIK_CACHE["ts"] = None
    filings_mod._CIK_CACHE["map"] = {}
    filings_mod._SUBMISSIONS_CACHE.clear()

    # 6 earnings 8-Ks ordered newest->oldest as SEC submissions returns them
    forms = ["8-K"] * 6
    dates = ["2026-10-30", "2026-07-30", "2026-04-30", "2026-01-30", "2025-10-30", "2025-07-30"]
    accs = [f"0000320193-26-00000{i}" for i in range(1, 7)]
    docs = [f"k{i}.htm" for i in range(1, 7)]
    items = ["2.02,9.01"] * 6

    class FakeResp:
        def __init__(self, status_code=200, payload=None, text=""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    def fake_get(url, headers=None, timeout=None):
        if "company_tickers.json" in url:
            return FakeResp(200, {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}})
        if "CIK0000320193.json" in url:
            return FakeResp(200, {
                "filings": {
                    "recent": {
                        "form": forms,
                        "filingDate": dates,
                        "reportDate": dates,
                        "accessionNumber": accs,
                        "primaryDocument": docs,
                        "primaryDocDescription": ["8-K"] * 6,
                        "items": items,
                    }
                }
            })
        return FakeResp(
            200,
            text="<html><body>" + ("Apple quarterly revenue, EPS beat, and gross margin guidance summary. " * 4) + "</body></html>",
        )

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)
    monkeypatch.setattr(filings_mod, "_require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(
        filings_mod,
        "call_gemini_json",
        lambda *args, **kwargs: {
            "headline": "Filing Brief",
            "tone": "Bullish",
            "executive_summary": "Strong quarter.",
            "key_metrics": [],
            "guidance_updates": [],
            "segment_highlights": [],
            "risk_flags": [],
        },
    )

    conn = get_connection()
    try:
        res = filings_mod.get_sec_filings_for_stock(conn, "AAPL", force_refresh=True)
        returned_dates = [f["filing_date"] for f in res["filings"]]
        assert returned_dates == ["2026-10-30", "2026-07-30", "2026-04-30", "2026-01-30"]

        # Summarize newer filing first, then older filing -> latest_brief should remain the newer one
        filings_mod.summarize_sec_filing(
            conn, "AAPL", accs[0], "8-K", docs[0], "https://www.sec.gov/Archives/edgar/data/320193/1/k1.htm",
            filing_date="2026-10-30",
        )
        filings_mod.summarize_sec_filing(
            conn, "AAPL", accs[5], "8-K", docs[5], "https://www.sec.gov/Archives/edgar/data/320193/6/k6.htm",
            filing_date="2025-07-30",
        )
        refetched = filings_mod.get_sec_filings_for_stock(conn, "AAPL")
        assert refetched["latest_brief"]["accession_number"] == accs[0]
        assert refetched["latest_brief"]["filing_date"] == "2026-10-30"
    finally:
        conn.close()


def test_official_youtube_failed_fetch_not_cached(temp_db, monkeypatch):
    from app.apps.stocks import filings as filings_mod
    from app.core.database import get_connection

    calls = {"n": 0}

    def fake_get(url, headers=None, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient timeout")

        class OkResp:
            status_code = 200
            text = '<html><a href="https://www.youtube.com/@MockCorp">YT</a></html>'

        return OkResp()

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)
    conn = get_connection()
    try:
        r1 = filings_mod.discover_official_youtube_channel(conn, "MSFT", website="https://example.com")
        assert r1["channel_url"] is None
        # Must NOT have cached the transient failure
        cached_row = conn.execute("SELECT payload_json FROM ai_cache WHERE cache_key = 'yt_official:MSFT'").fetchone()
        assert cached_row is None

        # Next call without force_refresh retries and succeeds
        r2 = filings_mod.discover_official_youtube_channel(conn, "MSFT", website="https://example.com")
        assert r2["channel_url"] == "https://www.youtube.com/@MockCorp"
        assert calls["n"] == 2
    finally:
        conn.close()


def test_prebuy_placeholder_row_and_refresh_coverage(temp_db, monkeypatch):
    from app.apps.stocks import market_data, portfolio, prebuy
    from app.core.database import get_connection

    # Make initial Yahoo fetch fail when staging a non-watchlist Pre-Buy ticker
    monkeypatch.setattr(portfolio, "fetch_yahoo_ticker_data", lambda sym: {"ok": False})

    conn = get_connection()
    try:
        res = prebuy.upsert_prebuy_item(conn, symbol="PLTR", stage="pullback", target_entry=60.0)
        assert res["total_count"] == 1

        row = conn.execute("SELECT symbol, data_source, in_watchlist FROM stocks WHERE symbol = 'PLTR'").fetchone()
        assert row is not None
        assert row["data_source"] == "pending_refresh"
        assert row["in_watchlist"] == 0

        # Next refresh should include PLTR because it is in prebuy_items
        refreshed_symbols = []

        def fake_fetch(ysym):
            refreshed_symbols.append(ysym)
            return {"ok": True, "fields": {"price": 62.5, "name": "Palantir Technologies"}}

        monkeypatch.setattr(market_data, "fetch_yahoo_ticker_data", fake_fetch)
        out = market_data.refresh_watchlist_stocks(conn)
        assert "PLTR" in refreshed_symbols
        assert "PLTR" in out["symbols"]

        row_after = conn.execute("SELECT price, data_source FROM stocks WHERE symbol = 'PLTR'").fetchone()
        assert row_after["price"] == 62.5
        assert row_after["data_source"] == "yahoo_live"
    finally:
        conn.close()


def test_ssrf_url_validation_and_endpoint_rejection(temp_db):
    from app.core.url_safety import validate_outbound_url

    assert validate_outbound_url(
        "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/aapl.htm",
        allowed_hosts={"sec.gov"},
        allow_subdomains=True,
    ).startswith("https://www.sec.gov/")

    for bad in (
        "http://127.0.0.1:8000/api/system/settings",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://evil.example.com/payload.htm",
    ):
        with pytest.raises(ValueError):
            validate_outbound_url(bad, allowed_hosts={"sec.gov"}, allow_subdomains=True)

    client = TestClient(main.app)

    r_filing = client.post(
        "/api/stocks/AAPL/filings/summarize",
        json={
            "accession_number": "0000320193-26-000001",
            "form": "8-K",
            "primary_document": "bad.htm",
            "filing_url": "http://127.0.0.1:8000/secret",
        },
    )
    assert r_filing.status_code == 400

    r_yt = client.post(
        "/api/youtube/channels",
        json={"channel_input": "http://127.0.0.1:8000/secret"},
    )
    assert r_yt.status_code == 400

    r_feed = client.post(
        "/api/baseball/news/feeds",
        json={"publisher": "Evil", "url": "http://127.0.0.1:8000/rss", "category": "News"},
    )
    assert r_feed.status_code == 400


def test_legacy_settings_masks_gemini_key(temp_db):
    from app.core import database
    from app.core.database import get_connection

    conn = get_connection()
    try:
        database.save_core_settings(conn, {"gemini_api_key": "secret-gemini-xyz"})
    finally:
        conn.close()

    client = TestClient(main.app)
    r_get = client.get("/api/settings")
    assert r_get.status_code == 200
    assert r_get.json()["gemini_api_key"] == ""

    r_put = client.put("/api/settings", json={"gemini_api_key": "", "refresh_interval_minutes": 20})
    assert r_put.status_code == 200
    assert r_put.json()["gemini_api_key"] == ""
    assert r_put.json()["refresh_interval_minutes"] == 20

    conn2 = get_connection()
    try:
        assert database.get_core_settings(conn2)["gemini_api_key"] == "secret-gemini-xyz"
    finally:
        conn2.close()


def test_post_gemini_json_wraps_network_and_parse_errors(monkeypatch):
    import requests as req_lib
    from app.core import llm

    def fail_net(*args, **kwargs):
        raise req_lib.Timeout("upstream timeout")

    monkeypatch.setattr(llm.requests, "post", fail_net)
    with pytest.raises(ValueError, match="network error"):
        llm._post_gemini_json("fake-key", [{"text": "hi"}])

    class BadJsonResp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "{not valid json"}]}}]}

    monkeypatch.setattr(llm.requests, "post", lambda *args, **kwargs: BadJsonResp())
    with pytest.raises(ValueError, match="invalid JSON"):
        llm._post_gemini_json("fake-key", [{"text": "hi"}])


def test_prebuy_promote_rejects_unstaged_and_rolls_back_atomically(temp_db, monkeypatch):
    from app.apps.stocks import prebuy
    from app.core.database import get_connection

    conn = get_connection()
    try:
        with pytest.raises(ValueError, match="not staged"):
            prebuy.promote_prebuy_to_portfolio(conn, "NVDA", shares=5, avg_cost=120.0)

        prebuy.upsert_prebuy_item(conn, symbol="NVDA", stage="ready", target_entry=120.0)
        from app.apps.stocks.schema import save_settings
        save_settings(conn, {"portfolio_cash": 5000.0})

        def boom(*args, **kwargs):
            raise RuntimeError("simulated cash write failure")

        monkeypatch.setattr(prebuy, "save_settings", boom)
        with pytest.raises(RuntimeError, match="simulated cash write failure"):
            prebuy.promote_prebuy_to_portfolio(conn, "NVDA", shares=10, avg_cost=100.0, deduct_cash=True)

        # Verify atomic rollback: holding must NOT exist and NVDA must still be staged in prebuy_items
        holding = conn.execute("SELECT * FROM portfolio_holdings WHERE symbol = 'NVDA'").fetchone()
        staged = conn.execute("SELECT * FROM prebuy_items WHERE symbol = 'NVDA'").fetchone()
        assert holding is None
        assert staged is not None
    finally:
        conn.close()


def test_inkwell_routes_removed_from_credenza(temp_db):
    # Inkwell moved to CogWorks; verify routes and app registration are removed from Credenza.
    client = TestClient(main.app)
    res = client.get("/api/system/settings")
    assert res.status_code == 200
    assert "essays" not in {a["id"] for a in res.json().get("registered_apps", [])}
    assert client.post("/api/essays/extract-file").status_code in (404, 405)


def test_batch_c_scoring_technicals_settings_invalidation_and_form4_fallback(temp_db):
    import json
    import pandas as pd
    from app.apps.stocks import news, scoring, technicals
    from app.core.database import get_connection

    # 1. _score_technical formats price above 52W high without double-minus "--"
    _, items = scoring._score_technical({
        "price": 105.0,
        "week52_high": 100.0,
        "week52_low": 70.0,
        "rsi_14": 55.0,
    })
    pb_item = next(it for it in items if it["metric"] == "pullback_52w")
    assert "--" not in pb_item["display_value"]
    assert "above high" in pb_item["display_value"]

    # 2. _compute_support_resistance deduplicates rolling spans vs pivot bars & guards lvl <= 0
    assert technicals._classify_level_details(0.0, 2, "Support", [], {}, None, None) == ("Minor", [])
    dates = pd.date_range("2025-01-01", periods=100, freq="B")
    highs = [105.0] * 100
    lows = [95.0] * 100
    closes = [100.0] * 100
    # Single spike at bar 85 (inside 20D/60D/120D/252D AND 5-bar pivot window)
    highs[85] = 130.0
    lows[85] = 70.0
    df = pd.DataFrame({"High": highs, "Low": lows, "Close": closes, "Open": closes, "Volume": [1000] * 100}, index=dates)
    rows, _ = technicals._compute_support_resistance(df, last_close=100.0, latest={})
    res_130 = next((r for r in rows if r["type"] == "Resistance" and abs(r["level"] - 130.0) < 0.01), None)
    assert res_130 is not None
    assert res_130["touches"] == 1

    # 3. PUT /api/settings invalidates memo:*, compare:*, prebuy_ai_ranker in ai_cache
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at) "
            "VALUES ('memo:AAPL', '{}', 'm', '2026-12-01T00:00:00Z'), "
            "('prebuy_ai_ranker', '{}', 'm', '2026-12-01T00:00:00Z'), "
            "('insider_form4_feed', ?, 'sec_edgar', '2026-12-01T00:00:00Z')",
            (json.dumps({"transactions": [{"symbol": "TSLA"}]}),),
        )
        conn.commit()
    finally:
        conn.close()

    # 4. get_recent_form4_symbols falls back to persisted insider_form4_feed when _NEWS_CACHE is empty
    old_news = news._NEWS_CACHE.get("data")
    news._NEWS_CACHE["data"] = None
    try:
        syms = news.get_recent_form4_symbols()
        assert "TSLA" in syms
    finally:
        news._NEWS_CACHE["data"] = old_news

    client = TestClient(main.app)
    r_put = client.put("/api/settings", json={"refresh_interval_minutes": 15})
    assert r_put.status_code == 200
    conn2 = get_connection()
    try:
        assert conn2.execute("SELECT 1 FROM ai_cache WHERE cache_key = 'memo:AAPL'").fetchone() is None
        assert conn2.execute("SELECT 1 FROM ai_cache WHERE cache_key = 'prebuy_ai_ranker'").fetchone() is None
        assert conn2.execute("SELECT 1 FROM ai_cache WHERE cache_key = 'insider_form4_feed'").fetchone() is not None
    finally:
        conn2.close()


def test_durability_and_cycle_signals_endpoint(temp_db, monkeypatch):
    import pandas as pd
    from app.apps.stocks import durability as dur_mod
    from app.core.database import get_connection

    dur_mod._DURABILITY_CACHE.clear()
    dur_mod._XBRL_CACHE.clear()
    dur_mod._ECOSYSTEM_CACHE.clear()

    # Seed NVDA with high forward market cap & forward P/E
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, market_cap, pe_fwd, price,
                is_benchmark, in_watchlist, data_source, last_updated
            ) VALUES ('NVDA', 'NVDA', 'NVIDIA Corp', 'Technology', 'Semiconductors',
                      3000000000000.0, 30.0, 130.0, 0, 1, 'yahoo_live', '2026-12-06T00:00:00Z')
            """
        )
        conn.commit()
    finally:
        conn.close()

    q_dates = pd.to_datetime([
        "2025-07-31", "2025-10-31", "2026-01-31", "2026-04-30", "2026-07-31", "2026-10-31"
    ])
    # Revenue growth decelerates to +20% while Inventory grows +55% YoY
    q_inc = pd.DataFrame(
        {
            col: [rev, ni]
            for col, rev, ni in zip(
                q_dates,
                [20e9, 22e9, 25e9, 26e9, 26e9, 26.4e9],
                [10e9, 11e9, 12e9, 12.5e9, 12.5e9, 12.5e9],
            )
        },
        index=["Total Revenue", "Net Income"],
    )
    q_bs = pd.DataFrame(
        {
            col: [inv, rec]
            for col, inv, rec in zip(
                q_dates,
                [5e9, 6e9, 7e9, 8e9, 9e9, 9.3e9],
                [8e9, 9e9, 10e9, 11e9, 11.5e9, 12e9],
            )
        },
        index=["Inventory", "Accounts Receivable"],
    )
    q_cf = pd.DataFrame(
        {
            col: [8e9, -1e9, 7e9]
            for col in q_dates
        },
        index=["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow"],
    )

    class FakeTicker:
        def __init__(self, sym):
            self.sym = sym
            self.info = {"sector": "Technology", "industry": "Semiconductors", "marketCap": 3e12, "forwardPE": 30.0}
            if sym == "NVDA":
                self.earnings_estimate = pd.DataFrame(
                    {"avg": [4.0, 4.72], "growth": [0.65, 0.18], "numberOfAnalysts": [40, 40]},
                    index=["0y", "+1y"],
                )
                self.revenue_estimate = pd.DataFrame({"growth": [0.60, 0.20]}, index=["0y", "+1y"])
                self.eps_trend = pd.DataFrame(
                    {"current": [4.0, 4.72], "30daysAgo": [4.15, 4.90], "90daysAgo": [4.30, 5.10]},
                    index=["0y", "+1y"],
                )
                self.eps_revisions = pd.DataFrame(
                    {"upLast30days": [2, 3], "downLast30days": [12, 14]},
                    index=["0y", "+1y"],
                )
                self.quarterly_income_stmt = q_inc
                self.quarterly_balance_sheet = q_bs
                self.quarterly_cashflow = q_cf
            else:
                # Hyperscaler proxy with +28% Capex YoY & 22% capex/rev intensity -> Elevated / Watch Peak
                a_cols = pd.to_datetime(["2025-12-31", "2026-12-31"])
                self.financials = pd.DataFrame(
                    {a_cols[0]: [200e9], a_cols[1]: [250e9]},
                    index=["Total Revenue"],
                )
                self.cashflow = pd.DataFrame(
                    {a_cols[0]: [90e9, -43e9], a_cols[1]: [110e9, -55e9]},
                    index=["Operating Cash Flow", "Capital Expenditure"],
                )

    monkeypatch.setattr(dur_mod.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(dur_mod, "_get_cik_for_symbol", lambda s: "0001045810")

    # 6-year XBRL cycle: prior years at 30% op margin, latest year peaking at 60% op margin -> Mid-Cycle P/E distortion
    xbrl_rev = [
        {"form": "10-K", "start": f"{yr}-01-01", "end": f"{yr}-12-31", "val": val, "filed": f"{yr+1}-02-15"}
        for yr, val in [(2021, 16e9), (2022, 26e9), (2023, 27e9), (2024, 60e9), (2025, 110e9), (2026, 130e9)]
    ]
    xbrl_op = [
        {"form": "10-K", "start": f"{yr}-01-01", "end": f"{yr}-12-31", "val": val, "filed": f"{yr+1}-02-15"}
        for yr, val in [(2021, 4.8e9), (2022, 7.8e9), (2023, 8.1e9), (2024, 30e9), (2025, 64e9), (2026, 78e9)]
    ]
    xbrl_gp = [
        {"form": "10-K", "start": f"{yr}-01-01", "end": f"{yr}-12-31", "val": val, "filed": f"{yr+1}-02-15"}
        for yr, val in [(2021, 10e9), (2022, 17e9), (2023, 16e9), (2024, 44e9), (2025, 84e9), (2026, 91e9)]
    ]

    class FakeResp:
        status_code = 200

        def json(self):
            return {
                "facts": {
                    "us-gaap": {
                        "Revenues": {"units": {"USD": xbrl_rev}},
                        "OperatingIncomeLoss": {"units": {"USD": xbrl_op}},
                        "GrossProfit": {"units": {"USD": xbrl_gp}},
                    }
                }
            }

    monkeypatch.setattr(dur_mod.requests, "get", lambda *a, **kw: FakeResp())

    client = TestClient(main.app)
    res = client.get("/api/stocks/NVDA/durability")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["symbol"] == "NVDA"
    assert body["cycle_valuation"]["source"] == "sec_xbrl"
    assert body["cycle_valuation"]["years_analyzed"] == 6
    assert body["cycle_valuation"]["normalized_pe"] > 45.0  # Mid-cycle P/E > Forward 30x
    assert body["consensus"]["revision_trend"] == "Cutting"
    assert body["consensus"]["eps_deceleration_pp"] < -0.4
    assert body["balance_sheet"]["inv_vs_rev_spread"] > 0.20
    assert body["ecosystem_capex"]["ecosystem_id"] == "ai_hyperscaler_capex"
    assert body["ecosystem_capex"]["signal"] == "Elevated / Watch Peak"
    assert body["durability_score"] < 40
    assert body["cycle_risk_level"] in ("Elevated", "High")
    flag_ids = {f["id"] for f in body["watchout_flags"]}
    assert {"growth_cliff", "estimates_cut", "inv_buildup"} & flag_ids

    pt = body.get("price_target")
    assert pt is not None
    assert pt["bear_target"] < pt["base_target"] < pt["bull_target"]
    assert pt["weighting_regime"] == "Mid-Cycle Heavy"
    assert pt["confidence"] == "High"
    anchors = pt["anchors"]
    assert len(anchors) == 3
    assert sum(a["weight_pct"] for a in anchors) == pytest.approx(100.0, abs=0.2)
    mid_anchor = next(a for a in anchors if a["id"] == "mid_cycle")
    assert mid_anchor["weight_pct"] == pytest.approx(45.0, abs=0.2)


def test_price_target_dynamic_weighting_and_fallbacks(temp_db):
    import json
    from app.apps.stocks.durability import _compute_price_target
    from app.core.database import get_connection

    conn = get_connection()
    try:
        # 1. Low cycle-risk compounder -> Growth-Led (45% Fade-DCF, 35% +1Y Consensus, 20% Mid-Cycle)
        pt_low = _compute_price_target(
            conn=conn,
            sym="COMPOUNDER",
            current_price=150.0,
            beta=1.0,
            forward_pe=22.0,
            eps_growth_fwd=0.16,
            sector="Technology",
            wall_street_target=175.0,
            consensus={
                "cur_year_eps": 6.0,
                "next_year_eps": 7.0,
                "next_year_eps_growth": 0.167,
                "eps_rev_90d_pct": 0.04,
                "revision_trend": "Upgrading",
            },
            cycle_val={
                "years_analyzed": 7,
                "normalized_pe": 21.0,
                "median_op_margin": 0.25,
            },
            bs={"fcf_to_net_income": 1.02, "inv_vs_rev_spread": -0.02},
            eco={"signal": "Accelerating"},
            cycle_risk_level="Low",
        )
        assert pt_low is not None
        assert pt_low["weighting_regime"] == "Growth-Led"
        assert pt_low["confidence"] == "High"
        assert pt_low["bear_target"] < pt_low["base_target"] < pt_low["bull_target"]
        assert pt_low["wall_street_target"] == pytest.approx(175.0)
        assert pt_low["vs_wall_street_pct"] is not None
        weights_low = {a["id"]: a["weight_pct"] for a in pt_low["anchors"]}
        assert weights_low["fade_dcf"] == pytest.approx(45.0, abs=0.2)
        assert weights_low["consensus_1y"] == pytest.approx(35.0, abs=0.2)
        assert weights_low["mid_cycle"] == pytest.approx(20.0, abs=0.2)

        # 2. Missing SEC Mid-Cycle anchor -> cleanly renormalizes remaining 2 anchors to 100% with Medium confidence
        pt_partial = _compute_price_target(
            conn=conn,
            sym="PARTIAL",
            current_price=100.0,
            beta=1.1,
            forward_pe=18.0,
            eps_growth_fwd=0.12,
            sector="Healthcare",
            wall_street_target=None,
            consensus={
                "cur_year_eps": 5.0,
                "next_year_eps": 5.6,
                "next_year_eps_growth": 0.12,
                "revision_trend": "Stable",
            },
            cycle_val={"years_analyzed": 2, "normalized_pe": None, "median_op_margin": None},
            bs={},
            eco=None,
            cycle_risk_level="Moderate",
        )
        assert pt_partial is not None
        assert len(pt_partial["anchors"]) == 2
        assert sum(a["weight_pct"] for a in pt_partial["anchors"]) == pytest.approx(100.0, abs=0.2)
        assert pt_partial["confidence"] == "Medium"
        assert pt_partial["bear_target"] < pt_partial["base_target"] < pt_partial["bull_target"]

        # 3. Escalating cached YoY 10-Q/K risk drift increases discount rate and cuts bear target
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, 'gemini', '2026-12-07T00:00:00Z')
            """,
            ("filing_diff_latest:COMPOUNDER", json.dumps({"risk_drift": "Escalating"})),
        )
        conn.commit()
        pt_escalating = _compute_price_target(
            conn=conn,
            sym="COMPOUNDER",
            current_price=150.0,
            beta=1.0,
            forward_pe=22.0,
            eps_growth_fwd=0.16,
            sector="Technology",
            wall_street_target=175.0,
            consensus={
                "cur_year_eps": 6.0,
                "next_year_eps": 7.0,
                "next_year_eps_growth": 0.167,
                "eps_rev_90d_pct": 0.04,
                "revision_trend": "Upgrading",
            },
            cycle_val={
                "years_analyzed": 7,
                "normalized_pe": 21.0,
                "median_op_margin": 0.25,
            },
            bs={"fcf_to_net_income": 1.02, "inv_vs_rev_spread": -0.02},
            eco={"signal": "Accelerating"},
            cycle_risk_level="Low",
        )
        assert pt_escalating is not None
        assert pt_escalating["discount_rate"] > pt_low["discount_rate"]
        assert pt_escalating["bear_target"] < pt_low["bear_target"]
    finally:
        conn.close()


def test_sec_yoy_filing_diff_endpoints(temp_db, monkeypatch):
    from app.apps.stocks import filings as filings_mod

    filings_mod._CIK_CACHE["ts"] = None
    filings_mod._CIK_CACHE["map"] = {}
    filings_mod._SUBMISSIONS_CACHE.clear()

    class FakeResp:
        def __init__(self, status_code=200, payload=None, text=""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    cur_html = "<html><body>Item 1A. Risk Factors: New customer digestion risk and tighter export controls. " * 3 + "</body></html>"
    prior_html = "<html><body>Item 1A. Risk Factors: Supply constraints limit near-term shipments. " * 3 + "</body></html>"

    def fake_get(url, headers=None, timeout=None):
        if "company_tickers.json" in url:
            return FakeResp(200, {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}})
        if "CIK0000320193.json" in url:
            return FakeResp(200, {
                "filings": {
                    "recent": {
                        "form": ["10-Q", "10-Q", "10-Q"],
                        "filingDate": ["2026-08-01", "2026-05-01", "2025-08-02"],
                        "accessionNumber": ["0000320193-26-000090", "0000320193-26-000050", "0000320193-25-000080"],
                        "primaryDocument": ["q3_26.htm", "q2_26.htm", "q3_25.htm"],
                    }
                }
            })
        if "q3_26.htm" in url:
            return FakeResp(200, text=cur_html)
        if "q3_25.htm" in url:
            return FakeResp(200, text=prior_html)
        return FakeResp(404)

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)
    monkeypatch.setattr(filings_mod, "_require_gemini_key", lambda conn: "fake-key")
    monkeypatch.setattr(
        filings_mod,
        "call_gemini_json",
        lambda *args, **kwargs: {
            "headline": "Risk language shifted from supply bottlenecks to customer digestion.",
            "risk_drift": "Escalating",
            "executive_summary": "Management added explicit warnings around cloud digestion and export rules.",
            "demand_and_backlog_shifts": ["Added digestion language"],
            "margin_and_pricing_shifts": ["Flagged promotional discounting"],
            "customer_concentration_changes": ["Top 2 customers rose from 34% to 41%"],
            "new_risk_factors": ["Export licensing tightening"],
            "removed_or_eased_risks": ["Wafer supply bottleneck language eased"],
        },
    )

    client = TestClient(main.app)
    r_post = client.post("/api/stocks/AAPL/filings/diff", json={"form": "10-Q", "force_refresh": False})
    assert r_post.status_code == 200, r_post.text
    body = r_post.json()
    assert body["current_filing_date"] == "2026-08-01"
    assert body["prior_filing_date"] == "2025-08-02"
    assert body["risk_drift"] == "Escalating"
    assert len(body["new_risk_factors"]) == 1

    r_get = client.get("/api/stocks/AAPL/filings/diff?form=10-Q")
    assert r_get.status_code == 200
    assert r_get.json()["headline"] == body["headline"]


def test_quick_price_refresh_endpoint(temp_db, monkeypatch):
    import pandas as pd
    from app.apps.stocks import market_data as md
    from app.core.database import get_connection

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, price, prev_close, composite_score,
                rsi_14, pe_fwd, week52_high, week52_low, is_benchmark, in_watchlist
            ) VALUES
                ('AAPL', 'AAPL', 'Apple Inc.', 220.0, 218.0, 82.0, 55.0, 28.0, 230.0, 170.0, 0, 1),
                ('MSFT', 'MSFT', 'Microsoft', 410.0, 405.0, 84.0, 58.0, 31.0, 460.0, 360.0, 0, 0),
                ('META', 'META', 'Meta Platforms', 500.0, 495.0, 80.0, 52.0, 24.0, 580.0, 410.0, 0, 0)
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('MSFT', 5, 390.0, '', '2026-12-07T00:00:00Z')"
        )
        conn.execute(
            "INSERT OR REPLACE INTO prebuy_items (symbol, stage, added_at, updated_at) VALUES ('META', 'pullback', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    download_calls = []

    def fake_download(tickers, period="5d", interval="1d", group_by="ticker", threads=True, progress=False):
        download_calls.append({"tickers": tickers, "period": period, "interval": interval})
        idx = pd.to_datetime(["2026-12-04", "2026-12-07"])
        data = {
            ("AAPL", "Open"): [219.0, 231.0],
            ("AAPL", "High"): [221.0, 235.0],
            ("AAPL", "Low"): [218.0, 230.0],
            ("AAPL", "Close"): [220.0, 234.0],
            ("AAPL", "Volume"): [40_000_000.0, 52_000_000.0],
            ("MSFT", "Open"): [411.0, 418.0],
            ("MSFT", "High"): [415.0, 422.0],
            ("MSFT", "Low"): [409.0, 416.0],
            ("MSFT", "Close"): [412.0, 420.0],
            ("MSFT", "Volume"): [20_000_000.0, 25_000_000.0],
            ("META", "Open"): [498.0, 512.0],
            ("META", "High"): [505.0, 518.0],
            ("META", "Low"): [496.0, 510.0],
            ("META", "Close"): [500.0, 515.0],
            ("META", "Volume"): [12_000_000.0, 15_000_000.0],
        }
        return pd.DataFrame(data, index=idx)

    monkeypatch.setattr(md.yf, "download", fake_download)

    client = TestClient(main.app)
    res = client.post("/api/stocks/refresh-prices")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mode"] == "prices_only"
    assert body["refreshed"] >= 3
    assert set(["AAPL", "MSFT", "META"]).issubset(set(body["symbols"]))
    assert download_calls[0]["period"] == "5d"
    assert download_calls[0]["interval"] == "1d"

    conn2 = get_connection()
    try:
        aapl = conn2.execute("SELECT * FROM stocks WHERE symbol = 'AAPL'").fetchone()
        assert aapl["price"] == pytest.approx(234.0)
        assert aapl["prev_close"] == pytest.approx(220.0)
        assert aapl["change"] == pytest.approx(14.0)
        assert aapl["change_pct"] == pytest.approx(14.0 / 220.0)
        assert aapl["week52_high"] == pytest.approx(235.0)
        assert aapl["composite_score"] == pytest.approx(82.0)
        assert aapl["rsi_14"] == pytest.approx(55.0)
        assert aapl["pe_fwd"] == pytest.approx(28.0)
    finally:
        conn2.close()


def test_model_pt_persistence_and_cross_app_surfacing(temp_db, monkeypatch):
    import pandas as pd
    from app.apps.stocks import durability as dur_mod
    from app.core.database import get_connection

    dur_mod._DURABILITY_CACHE.clear()
    dur_mod._XBRL_CACHE.clear()
    dur_mod._ECOSYSTEM_CACHE.clear()

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, market_cap, pe_fwd, price,
                composite_score, signal_tier, is_benchmark, in_watchlist, data_source, last_updated
            ) VALUES ('NVDA', 'NVDA', 'NVIDIA Corp', 'Technology', 'Semiconductors',
                      3000000000000.0, 30.0, 130.0, 84.0, 'Strong Buy', 0, 1, 'yahoo_live', '2026-12-07T00:00:00Z')
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('NVDA', 10, 110.0, '', '2026-12-07T00:00:00Z')"
        )
        conn.execute(
            "INSERT OR REPLACE INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, added_at, updated_at) VALUES ('NVDA', 'pullback', 105.0, 95.0, 150.0, '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')"
        )
        conn.commit()
    finally:
        conn.close()

    q_dates = pd.to_datetime(["2025-10-31", "2026-01-31", "2026-04-30", "2026-07-31", "2026-10-31"])
    q_inc = pd.DataFrame(
        {col: [30e9, 15e9] for col in q_dates},
        index=["Total Revenue", "Net Income"],
    )
    q_bs = pd.DataFrame(
        {col: [6e9, 9e9] for col in q_dates},
        index=["Inventory", "Accounts Receivable"],
    )
    q_cf = pd.DataFrame(
        {col: [16e9, -1e9, 15e9] for col in q_dates},
        index=["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow"],
    )

    class FakeTicker:
        def __init__(self, sym):
            self.info = {"sector": "Technology", "industry": "Semiconductors", "marketCap": 3e12, "forwardPE": 30.0}
            self.earnings_estimate = pd.DataFrame(
                {"avg": [4.3, 5.2], "growth": [0.25, 0.21], "numberOfAnalysts": [38, 38]},
                index=["0y", "+1y"],
            )
            self.revenue_estimate = pd.DataFrame({"growth": [0.22, 0.18]}, index=["0y", "+1y"])
            self.eps_trend = pd.DataFrame(
                {"current": [4.3, 5.2], "30daysAgo": [4.2, 5.0], "90daysAgo": [4.0, 4.8]},
                index=["0y", "+1y"],
            )
            self.eps_revisions = pd.DataFrame({"upLast30days": [15, 16], "downLast30days": [1, 1]}, index=["0y", "+1y"])
            self.quarterly_income_stmt = q_inc
            self.quarterly_balance_sheet = q_bs
            self.quarterly_cashflow = q_cf
            a_cols = pd.to_datetime(["2025-12-31", "2026-12-31"])
            self.financials = pd.DataFrame({a_cols[0]: [200e9], a_cols[1]: [230e9]}, index=["Total Revenue"])
            self.cashflow = pd.DataFrame({a_cols[0]: [80e9, -24e9], a_cols[1]: [95e9, -27e9]}, index=["Operating Cash Flow", "Capital Expenditure"])

    monkeypatch.setattr(dur_mod.yf, "Ticker", FakeTicker)
    monkeypatch.setattr(dur_mod, "_get_cik_for_symbol", lambda s: None)

    client = TestClient(main.app)
    r_dur = client.get("/api/stocks/NVDA/durability")
    assert r_dur.status_code == 200, r_dur.text
    pt = r_dur.json()["price_target"]
    assert pt is not None
    base_pt = pt["base_target"]
    bear_pt = pt["bear_target"]

    # Confirm persisted in SQLite
    conn2 = get_connection()
    try:
        row = conn2.execute("SELECT * FROM stocks WHERE symbol = 'NVDA'").fetchone()
        assert row["model_base_target"] == pytest.approx(base_pt)
        assert row["model_bear_target"] == pytest.approx(bear_pt)
        assert row["model_bull_target"] == pytest.approx(pt["bull_target"])
        assert row["cycle_risk_level"] == r_dur.json()["cycle_risk_level"]
        assert row["durability_score"] == r_dur.json()["durability_score"]
        assert row["model_updated_at"] is not None

        # Simulate a live price change (e.g. Quick Prices moved NVDA to $145)
        conn2.execute("UPDATE stocks SET price = 145.0 WHERE symbol = 'NVDA'")
        conn2.commit()
    finally:
        conn2.close()

    expected_upside = round((base_pt - 145.0) / 145.0, 4)

    # Verify live dynamic upside across Screening Room, Portfolio, Pre-Buy, and Compare
    stocks_list = client.get("/api/stocks").json()
    nvda_s = next(x for x in stocks_list if x["symbol"] == "NVDA")
    assert nvda_s["model_base_target"] == pytest.approx(base_pt)
    assert nvda_s["model_upside_pct"] == pytest.approx(expected_upside)

    port = client.get("/api/portfolio").json()
    nvda_p = next(x for x in port["holdings"] if x["symbol"] == "NVDA")
    assert nvda_p["model_base_target"] == pytest.approx(base_pt)
    assert nvda_p["model_upside_pct"] == pytest.approx(expected_upside)

    pb = client.get("/api/prebuy").json()
    nvda_pb = next(x for x in pb["items"] if x["symbol"] == "NVDA")
    assert nvda_pb["model_base_target"] == pytest.approx(base_pt)
    assert nvda_pb["model_upside_pct"] == pytest.approx(expected_upside)

    cmp_list = client.post("/api/stocks/compare", json={"symbols": ["NVDA"]}).json()
    assert cmp_list[0]["model_base_target"] == pytest.approx(base_pt)
    assert cmp_list[0]["model_upside_pct"] == pytest.approx(expected_upside)

    # Batch valuation refresh endpoint works for Portfolio + Pre-Buy union when symbols omitted
    r_batch = client.post("/api/stocks/refresh-valuations", json={})
    assert r_batch.status_code == 200, r_batch.text
    assert r_batch.json()["refreshed"] >= 1
    assert "NVDA" in r_batch.json()["symbols"]


def test_baseline_price_target_backfill(temp_db):
    from app.apps.stocks.durability import backfill_baseline_price_targets
    from app.core.database import get_connection

    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, price, pe_fwd, eps_growth_fwd,
                is_benchmark, in_watchlist
            ) VALUES
                ('BASE1', 'BASE1', 'Base One', 'Technology', 100.0, 20.0, 0.14, 0, 1),
                ('FULL1', 'FULL1', 'Full One', 'Technology', 100.0, 20.0, 0.14, 0, 1)
            """
        )
        conn.execute(
            """
            UPDATE stocks
            SET model_base_target = 123.45,
                cycle_risk_level = 'Low',
                durability_score = 88,
                model_updated_at = '2026-12-07T00:00:00Z'
            WHERE symbol = 'FULL1'
            """
        )
        conn.commit()

        updated = backfill_baseline_price_targets(conn)
        assert updated >= 1

        b1 = conn.execute("SELECT * FROM stocks WHERE symbol = 'BASE1'").fetchone()
        assert b1["model_base_target"] is not None and b1["model_base_target"] > 0
        assert b1["model_bear_target"] < b1["model_base_target"] < b1["model_bull_target"]
        assert b1["cycle_risk_level"] is None
        assert b1["model_updated_at"] is None

        # Must not overwrite full cycle-adjusted targets
        f1 = conn.execute("SELECT * FROM stocks WHERE symbol = 'FULL1'").fetchone()
        assert f1["model_base_target"] == pytest.approx(123.45)
        assert f1["cycle_risk_level"] == "Low"
    finally:
        conn.close()


def test_universe_packs_list_and_seed(temp_db, monkeypatch):
    from app.apps.stocks import universe_packs as up
    from app.core.database import get_connection

    def fake_refresh(conn, sym):
        conn.execute(
            """
            UPDATE stocks
            SET price = 180.0,
                pe_fwd = 22.0,
                eps_growth_fwd = 0.18,
                composite_score = 78.0,
                signal_tier = 'Buy',
                data_source = 'yahoo_live',
                last_updated = '2026-12-07T00:00:00Z'
            WHERE symbol = ?
            """,
            (sym,),
        )
        conn.commit()
        return True, {"symbol": sym}

    monkeypatch.setattr(up, "refresh_single_stock", fake_refresh)

    client = TestClient(main.app)
    r_list = client.get("/api/stocks/universe-packs")
    assert r_list.status_code == 200, r_list.text
    pack_ids = {p["id"] for p in r_list.json()}
    assert {"sp500", "global_adrs", "hard_assets", "etfs"} <= pack_ids
    assert "midcap_growth" not in pack_ids

    r_seed = client.post("/api/stocks/universe-packs/global_adrs/seed")
    assert r_seed.status_code == 200, r_seed.text
    body = r_seed.json()
    assert body["pack_id"] == "global_adrs"
    assert body["added"] == 24
    assert body["refreshed"] == 24

    stocks_list = client.get("/api/stocks").json()
    by_sym = {s["symbol"]: s for s in stocks_list}
    assert "TSM" in by_sym and "ASML" in by_sym
    assert by_sym["TSM"]["universe_pack"] == "global_adrs"
    assert by_sym["TSM"]["model_base_target"] is not None

    r_bad = client.post("/api/stocks/universe-packs/does_not_exist/seed")
    assert r_bad.status_code == 400


def test_hydration_excludes_live_etfs_and_handles_pack_seed(temp_db, monkeypatch):
    import time
    from app.apps.stocks import market_data

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    market_data._HYDRATE_STATE["running"] = False

    class _FakeTicker:
        def __init__(self, sym):
            self.info = {
                "quoteType": "ETF",
                "shortName": "iShares 20+ Year Treasury Bond",
                "sector": None,
                "forwardPE": -4025.5,
                "dividendYield": 4.8,
                "fiftyTwoWeekLow": 78.0,
                "fiftyTwoWeekHigh": 95.0,
            }
            self.calendar = {}

    monkeypatch.setattr(market_data.yf, "Ticker", lambda sym: _FakeTicker(sym))
    etf_res = market_data.fetch_yahoo_fundamentals_only("TLT")
    assert etf_res["ok"] is True
    assert "pe_fwd" not in etf_res["fields"]

    conn = database.get_connection(temp_db)
    try:
        conn.execute(
            """
            INSERT INTO stocks (symbol, yahoo_symbol, name, sector, universe_pack, is_benchmark, in_watchlist, price, data_source)
            VALUES ('SPY', 'SPY', 'SPDR S&P 500 ETF', 'ETF', 'etfs', 0, 1, 600.0, 'yahoo_live'),
                   ('TSM', 'TSM', 'Taiwan Semiconductor', 'Technology', 'global_adrs', 0, 1, 180.0, 'pack_seed')
            """
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        market_data,
        "fetch_yahoo_fundamentals_only",
        lambda ysym: {
            "ok": True,
            "yahoo_symbol": ysym,
            "fields": {
                "market_cap": 900_000_000_000.0,
                "pe_fwd": 22.0,
                "peg_fwd": 1.1,
                "eps_growth_fwd": 0.22,
            },
        },
    )

    with TestClient(main.app) as client:
        st0 = client.get("/api/stocks/hydrate-status").json()
        assert st0["missing_count"] == 1

        res = client.post("/api/stocks/hydrate-fundamentals?only_missing=true")
        assert res.status_code == 200
        body = res.json()
        for _ in range(40):
            body = client.get("/api/stocks/hydrate-status").json()
            if not body["running"]:
                break
            time.sleep(0.05)

        assert body["running"] is False
        assert body["succeeded"] == 1
        assert body["missing_count"] == 0

        stocks = client.get("/api/stocks").json()
        tsm = next(s for s in stocks if s["symbol"] == "TSM")
        assert tsm["data_source"] == "yahoo_live"
        assert tsm["pe_fwd"] == pytest.approx(22.0)


def test_local_watchlist_digest_and_private_portfolio_audit(temp_db, monkeypatch):
    from app.apps.stocks import ai as stocks_ai
    from app.apps.stocks import portfolio as stocks_portfolio

    conn = database.get_connection(temp_db)
    try:
        conn.execute(
            """
            INSERT INTO stocks (symbol, yahoo_symbol, name, sector, universe_pack, is_benchmark, in_watchlist, price, data_source)
            VALUES ('AAPL', 'AAPL', 'Apple Inc.', 'Technology', 'mega_cap', 0, 1, 225.0, 'yahoo_live'),
                   ('MSFT', 'MSFT', 'Microsoft Corp.', 'Technology', 'mega_cap', 0, 1, 440.0, 'yahoo_live')
            """
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(
        stocks_ai,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.2, timeout=75: (
            {
                "headline": "Cloud and AI leaders hold technical uptrends",
                "ticker_signals": [
                    {
                        "symbol": "AAPL",
                        "stance": "Bullish",
                        "catalyst": "Services margin expansion",
                        "risk_flag": "",
                        "summary": "Strong cash flow supports valuation.",
                    }
                ],
                "top_action_items": ["Monitor AAPL earnings guidance"],
            },
            "local/Phi-4-mini",
        ),
    )
    monkeypatch.setattr(
        stocks_portfolio,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.25, timeout=90: (
            {
                "grade": "A-",
                "summary": "Balanced core equity exposure.",
                "risks": ["Tech weight elevated"],
                "trim_candidates": ["None"],
                "add_ideas": ["Consider healthcare defensive"],
                "action_tickers": ["AAPL"],
            },
            "local/Phi-4-mini",
        ),
    )

    with TestClient(main.app) as client:
        r_hold = client.post(
            "/api/portfolio/holdings",
            json={"symbol": "AAPL", "shares": 10.0, "avg_cost": 180.0, "notes": "Core"},
        )
        assert r_hold.status_code == 200, r_hold.text

        r_empty = client.get("/api/ai/local-watchlist-digest")
        assert r_empty.status_code == 200
        assert r_empty.json() is None

        r_gen = client.post("/api/ai/local-watchlist-digest")
        assert r_gen.status_code == 200, r_gen.text
        digest = r_gen.json()
        assert digest["model_used"] == "local/Phi-4-mini"
        assert digest["cached"] is False
        assert digest["tickers_scanned"] >= 2
        assert len(digest["ticker_signals"]) == 1
        assert digest["ticker_signals"][0]["symbol"] == "AAPL"

        r_cached = client.get("/api/ai/local-watchlist-digest")
        assert r_cached.status_code == 200
        assert r_cached.json()["cached"] is True

        r_audit = client.post(
            "/api/portfolio/ai-review",
            json={"force_refresh": True, "local_only": True},
        )
        assert r_audit.status_code == 200, r_audit.text
        audit = r_audit.json()
        assert audit["model_used"] == "local/Phi-4-mini"
        assert audit["grade"] == "A-"


def test_cycle_pt_background_upgrade_job_and_limit(temp_db, monkeypatch):
    import time
    from app.apps.stocks import durability

    conn = database.get_connection(temp_db)
    try:
        for idx in range(25):
            sym = f"TST{idx:02d}"
            conn.execute(
                """
                INSERT INTO stocks (symbol, yahoo_symbol, name, sector, universe_pack, is_benchmark, in_watchlist, price, composite_score, data_source)
                VALUES (?, ?, ?, 'Technology', 'mega_cap', 0, 1, 100.0, ?, 'yahoo_live')
                """,
                (sym, sym, f"Test Corp {idx}", 90.0 - idx * 0.5),
            )
        conn.commit()
    finally:
        conn.close()

    def _fake_durability(c, sym, force_refresh=False):
        c.execute(
            """
            UPDATE stocks
            SET durability_score = 78,
                cycle_risk_level = 'Moderate',
                model_base_target = 120.0
            WHERE symbol = ?
            """,
            (sym,),
        )
        c.commit()
        return {"symbol": sym, "price_target": {"base_target": 120.0}}

    monkeypatch.setattr(durability, "get_stock_durability", _fake_durability)

    with TestClient(main.app) as client:
        st0 = client.get("/api/stocks/upgrade-cycle-pts/status")
        assert st0.status_code == 200, st0.text
        assert st0.json()["remaining_baseline_count"] == 25

        res = client.post("/api/stocks/upgrade-cycle-pts", json={"limit": 20})
        assert res.status_code == 200, res.text
        body = res.json()
        for _ in range(60):
            body = client.get("/api/stocks/upgrade-cycle-pts/status").json()
            if not body["running"]:
                break
            time.sleep(0.05)

        assert body["running"] is False
        assert body["total"] == 20
        assert body["completed"] == 20
        assert body["succeeded"] == 20
        assert body["failed"] == 0
        assert body["remaining_baseline_count"] == 5


def test_cycle_pt_stale_refresh_mode(temp_db, monkeypatch):
    import time
    from datetime import datetime, timedelta, timezone
    from app.apps.stocks import durability

    now = datetime.now(timezone.utc)
    fresh_iso = (now - timedelta(days=2)).isoformat()
    stale_iso = (now - timedelta(days=12)).isoformat()

    conn = database.get_connection(temp_db)
    try:
        rows = [
            ("FRESH1", "Fresh Corp", fresh_iso),
            ("STALE1", "Stale Corp One", stale_iso),
            ("STALE2", "Stale Corp Two", stale_iso),
        ]
        for sym, name, updated_at in rows:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, sector, universe_pack, is_benchmark, in_watchlist,
                    price, composite_score, cycle_risk_level, durability_score, model_base_target,
                    model_updated_at, data_source
                )
                VALUES (?, ?, ?, 'Technology', 'mega_cap', 0, 1, 100.0, 80.0, 'Low', 85, 115.0, ?, 'yahoo_live')
                """,
                (sym, sym, name, updated_at),
            )
        conn.commit()
    finally:
        conn.close()

    def _fake_durability(c, sym, force_refresh=False):
        assert force_refresh is True
        c.execute(
            """
            UPDATE stocks
            SET durability_score = 88,
                cycle_risk_level = 'Moderate',
                model_base_target = 135.0,
                model_updated_at = ?
            WHERE symbol = ?
            """,
            (datetime.now(timezone.utc).isoformat(), sym),
        )
        c.commit()
        return {"symbol": sym, "price_target": {"base_target": 135.0}}

    monkeypatch.setattr(durability, "get_stock_durability", _fake_durability)

    with TestClient(main.app) as client:
        st0 = client.get("/api/stocks/upgrade-cycle-pts/status")
        assert st0.status_code == 200, st0.text
        assert st0.json()["stale_cycle_count"] == 2

        res = client.post("/api/stocks/upgrade-cycle-pts", json={"stale_days": 7})
        assert res.status_code == 200, res.text
        body = res.json()
        for _ in range(60):
            body = client.get("/api/stocks/upgrade-cycle-pts/status").json()
            if not body["running"]:
                break
            time.sleep(0.05)

        assert body["running"] is False
        assert body["total"] == 2
        assert body["completed"] == 2
        assert body["succeeded"] == 2
        assert body["failed"] == 0
        assert body["stale_cycle_count"] == 0


def test_alpha_track_a_quant_and_filing_fixes(temp_db, monkeypatch):
    from datetime import datetime, timezone
    import pandas as pd
    from app.apps.stocks import charts as charts_mod, durability as dur_mod, filings as filings_mod, price_target as pt_mod
    from app.apps.stocks.routers import stocks as stocks_router
    from app.core import database as db_mod

    # 1. Wall Street target cache bridge reads from stocks_router._CATALYSTS_CACHE
    cache_key = (str(db_mod.DB_PATH), "WSBRIDGE")
    with stocks_router._CATALYSTS_LOCK:
        stocks_router._CATALYSTS_CACHE[cache_key] = (
            datetime.now(timezone.utc),
            {"analyst_targets": {"target_mean": 212.5}},
        )
    try:
        assert pt_mod._peek_cached_wall_street_target("WSBRIDGE") == pytest.approx(212.5)
    finally:
        with stocks_router._CATALYSTS_LOCK:
            stocks_router._CATALYSTS_CACHE.pop(cache_key, None)

    # 2. SEC filing TOC skipping
    toc_prefix = "Item 1. Business 3\nItem 1A. Risk Factors 12\nItem 7. Management's Discussion and Analysis 24\n"
    padding = ("Filler intro paragraph. " * 250)
    real_body = (
        "\nItem 1A. Risk Factors\nActual risk factors body describing supply chain concentration. " * 30
        + "\nItem 7. Management's Discussion and Analysis\nActual MD&A revenue commentary. " * 40
    )
    full_filing = toc_prefix + padding + real_body
    sliced_mda = filings_mod._slice_filing_text(full_filing, "10-K", limit=5000)
    assert "Actual MD&A revenue commentary" in sliced_mda
    assert "Item 1A. Risk Factors 12" not in sliced_mda

    diff_sections = filings_mod._extract_diff_sections(full_filing, "10-K", limit=6000)
    assert "Actual risk factors body" in diff_sections
    assert "Actual MD&A revenue commentary" in diff_sections

    # 3. ASC 606 XBRL multi-tag merge & date-aware quarterly YoY alignment
    facts_root = {
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {"form": "10-K", "start": "2023-01-01", "end": "2023-12-31", "filed": "2024-02-01", "val": 500e6},
                            {"form": "10-K", "start": "2024-01-01", "end": "2024-12-31", "filed": "2025-02-01", "val": 550e6},
                            {"form": "10-K", "start": "2025-01-01", "end": "2025-12-31", "filed": "2026-02-01", "val": 600e6},
                        ]
                    }
                },
                "Revenues": {
                    "units": {
                        "USD": [
                            {"form": "10-K", "start": "2017-01-01", "end": "2017-12-31", "filed": "2018-02-01", "val": 200e6},
                            {"form": "10-K", "start": "2018-01-01", "end": "2018-12-31", "filed": "2019-02-01", "val": 240e6},
                        ]
                    }
                },
            }
        }
    }
    merged_revs = dur_mod._extract_annual_xbrl_series(
        facts_root,
        ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues"),
    )
    assert set(merged_revs.keys()) == {"2017", "2018", "2023", "2024", "2025"}

    # Missing Q4 2025 means index-based i-4 would compare 2026-03-31 vs 2024-12-31 (455d) -> skipped
    q_gap_map = {
        "2024-12-31": 100.0,
        "2025-03-31": 110.0,
        "2025-06-30": 120.0,
        "2025-09-30": 130.0,
        "2026-03-31": 132.0,
    }
    latest_yoy, traj = dur_mod._yoy_from_quarterly_map(q_gap_map)
    assert len(traj) == 1
    assert traj[0]["quarter"] == "2026-03-31"
    assert latest_yoy == pytest.approx(0.20)

    # 4. Quant scoring hardening: negative FCF & dist-volume penalties, plus damped single low-weight valuation
    cfg = {
        "weights": {"valuation": 30, "growth": 25, "health": 20, "technical": 25},
        "thresholds": {"strong_buy": 80, "buy": 65, "hold": 45},
    }
    s_burn = score_stock(
        {"price": 50.0, "change_pct": -0.06, "volume": 3000000, "avg_vol": 1000000, "pe_fwd": -12.0, "price_to_cf": -5.0, "debt_to_fcf": -4.0},
        cfg,
    )
    s_accum = score_stock(
        {"price": 50.0, "change_pct": 0.04, "volume": 3000000, "avg_vol": 1000000, "pe_fwd": 15.0, "price_to_cf": 12.0, "debt_to_fcf": 1.0},
        cfg,
    )
    assert s_burn["valuation_score"] < s_accum["valuation_score"]
    assert s_burn["health_score"] < s_accum["health_score"]
    assert s_burn["technical_score"] < s_accum["technical_score"]

    s_yield_only = score_stock({"yield_fwd": 0.05}, cfg)
    assert s_yield_only["valuation_score"] < 75.0  # Damped toward 50 instead of 90.0

    # 5. Live model_asymmetry_rr does not leak stale DB value below bear target
    conn = database.get_connection(temp_db)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, price,
                model_bear_target, model_base_target, model_bull_target, model_asymmetry_rr
            ) VALUES ('BELOWBEAR', 'BELOWBEAR', 'Below Bear Inc', 0, 1, 70.0, 80.0, 110.0, 130.0, 3.25)
            """
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        rows = client.get("/api/stocks").json()
        bb = next(x for x in rows if x["symbol"] == "BELOWBEAR")
        assert bb["model_upside_pct"] is not None and bb["model_upside_pct"] > 0
        assert bb["model_asymmetry_rr"] is None

    # 6. Chart TTL cache reuses underlying history across period switches
    charts_mod.clear_chart_cache()
    fetch_calls = {"n": 0}
    idx = pd.date_range(end=datetime.now(timezone.utc).date(), periods=300, freq="B")
    df_bars = pd.DataFrame(
        {
            "Open": [100.0 + i * 0.1 for i in range(len(idx))],
            "High": [102.0 + i * 0.1 for i in range(len(idx))],
            "Low": [99.0 + i * 0.1 for i in range(len(idx))],
            "Close": [101.0 + i * 0.1 for i in range(len(idx))],
            "Volume": [1_000_000] * len(idx),
        },
        index=idx,
    )

    class _FakeChartTicker:
        def __init__(self, _sym):
            pass

        def history(self, period="3y", interval="1d"):
            fetch_calls["n"] += 1
            return df_bars

    monkeypatch.setattr(charts_mod.yf, "Ticker", _FakeChartTicker)
    try:
        c_1y = charts_mod.fetch_chart_series("CACHEME", period="1Y")
        c_3m = charts_mod.fetch_chart_series("CACHEME", period="3M")
        assert len(c_1y["candles"]) > len(c_3m["candles"]) > 0
        assert fetch_calls["n"] == 1
    finally:
        charts_mod.clear_chart_cache()


def test_alpha_track_b_portfolio_risk_promote_and_alerts(temp_db, monkeypatch):
    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)

    conn = database.get_connection(temp_db)
    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, beta_24m, composite_score, signal_tier, rsi_14,
                model_bear_target, model_base_target, model_bull_target,
                cycle_risk_level, durability_score
            ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("ACME", "ACME", "Acme Tech", "Technology", 90.0, 1.2, 62.0, "Hold / Watch", 45.0, 75.0, 120.0, 140.0, "Low", 82),
                ("BZON", "BZON", "BuyZone Co", "Healthcare", 48.0, 0.9, 86.0, "Strong Buy", 38.0, 42.0, 65.0, 80.0, "Low", 88),
            ],
        )
        from datetime import datetime, timedelta, timezone

        d_old = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
        d_new = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        conn.execute(
            "INSERT OR REPLACE INTO score_history (symbol, date, composite_score, price, signal_tier) VALUES ('ACME', ?, 75.0, 95.0, 'Buy')",
            (d_old,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO score_history (symbol, date, composite_score, price, signal_tier) VALUES ('ACME', ?, 62.0, 90.0, 'Hold / Watch')",
            (d_new,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO score_history (symbol, date, composite_score, price, signal_tier) VALUES ('BZON', ?, 78.0, 50.0, 'Buy')",
            (d_old,),
        )
        conn.execute(
            "INSERT OR REPLACE INTO score_history (symbol, date, composite_score, price, signal_tier) VALUES ('BZON', ?, 86.0, 48.0, 'Strong Buy')",
            (d_new,),
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(main.app) as client:
        client.put("/api/portfolio/cash", json={"cash": 2000.0})

        # Stage ACME with stop=95 (currently breached @ 90!) and target=130, and BZON @ target_entry=50 (in buy zone!)
        r_pb1 = client.post(
            "/api/prebuy",
            json={"symbol": "ACME", "stage": "ready", "target_entry": 92.0, "stop_loss": 95.0, "price_target": 130.0, "planned_amount": 900.0},
        )
        assert r_pb1.status_code == 200, r_pb1.text
        r_pb2 = client.post(
            "/api/prebuy",
            json={"symbol": "BZON", "stage": "ready", "target_entry": 50.0, "stop_loss": 44.0, "price_target": 70.0},
        )
        assert r_pb2.status_code == 200, r_pb2.text

        # Promote ACME without re-specifying stop/target -> carries forward stop_loss=95, price_target=130
        promo = client.post(
            "/api/prebuy/ACME/promote",
            json={"shares": 10.0, "avg_cost": 92.0, "deduct_cash": True},
        )
        assert promo.status_code == 200, promo.text
        port = promo.json()["portfolio"]
        assert port["cash"] == pytest.approx(1080.0)
        acme = port["holdings"][0]
        assert acme["stop_loss"] == pytest.approx(95.0)
        assert acme["price_target"] == pytest.approx(130.0)
        assert acme["stop_distance_pct"] < 0
        assert "Stop Hit" in acme["risk_flags"]
        assert "Score Drop" in acme["risk_flags"]
        assert port["concentration_hhi"] > 0
        assert len(port["sector_weights"]) >= 2  # Technology + Cash
        assert port["bear_case_drawdown_pct"] < 0
        assert port["stress_spy_down_15_pnl"] < 0

        # Live alerts should report STOP_BREACH:ACME, SCORE_DROP:ACME, and BUY_ZONE_HIT:BZON
        al = client.get("/api/stocks/alerts")
        assert al.status_code == 200, al.text
        al_json = al.json()
        ids = {a["id"] for a in al_json["alerts"]}
        assert "STOP_BREACH:ACME" in ids
        assert "SCORE_DROP:ACME" in ids
        assert "BUY_ZONE_HIT:BZON" in ids
        assert al_json["critical_count"] >= 1

        # Dismiss STOP_BREACH:ACME and confirm it disappears cleanly
        al_after = client.post("/api/stocks/alerts/STOP_BREACH:ACME/dismiss")
        assert al_after.status_code == 200, al_after.text
        ids_after = {a["id"] for a in al_after.json()["alerts"]}
        assert "STOP_BREACH:ACME" not in ids_after
        assert "BUY_ZONE_HIT:BZON" in ids_after

        # Clear all remaining alerts and confirm both response and subsequent GET are empty
        al_cleared = client.post("/api/stocks/alerts/dismiss-all")
        assert al_cleared.status_code == 200, al_cleared.text
        cleared_json = al_cleared.json()
        assert cleared_json["total_count"] == 0
        assert cleared_json["alerts"] == []
        assert cleared_json["critical_count"] == 0
        assert cleared_json["warning_count"] == 0
        assert cleared_json["opportunity_count"] == 0

        al_recheck = client.get("/api/stocks/alerts")
        assert al_recheck.status_code == 200, al_recheck.text
        assert al_recheck.json()["total_count"] == 0
        assert al_recheck.json()["alerts"] == []


def test_portfolio_cash_sync_trades_ledger_history_and_correlation(temp_db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.stocks import charts

    charts.clear_chart_cache()
    try:
        today = datetime.now(timezone.utc).date()
        start_dt = today - timedelta(days=140)
        dates = pd.bdate_range(start=start_dt.isoformat(), end=today.isoformat())
        n = len(dates)
        t = np.linspace(0.0, 6.0, n)
        now_iso = datetime.now(timezone.utc).isoformat()
        ex_soon = (today + timedelta(days=5)).isoformat()

        # Seed two stocks (AAPL & MSFT) in DB with prices & dividend metadata
        with database.get_connection() as conn:
            for sym, name, px, div_yld, ex_dt in [
                ("AAPL", "Apple Inc.", 190.0, 0.0055, ex_soon),
                ("MSFT", "Microsoft Corp.", 420.0, 0.0075, ex_soon),
            ]:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO stocks (
                        symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                        price, yield_fwd, ex_div_date, data_source, last_updated
                    ) VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?, ?, 'test_seed', ?)
                    """,
                    (sym, sym, name, px, div_yld, ex_dt, now_iso),
                )
            conn.commit()

        # Mock yf.Ticker so AAPL and MSFT move together (correlation >= 0.70) and SPY rises moderately
        class _FakeTicker:
            def __init__(self, sym: str):
                self.sym = sym.upper()

            def history(self, period="3y", interval="1d"):
                if self.sym == "AAPL":
                    closes = 160.0 * np.exp(0.0012 * np.arange(n) + 0.03 * np.sin(t))
                elif self.sym == "MSFT":
                    closes = 360.0 * np.exp(0.0011 * np.arange(n) + 0.031 * np.sin(t))
                else:
                    closes = 480.0 * np.exp(0.0005 * np.arange(n) + 0.005 * np.cos(t))
                return pd.DataFrame(
                    {
                        "Open": closes * 0.995,
                        "High": closes * 1.008,
                        "Low": closes * 0.992,
                        "Close": closes,
                        "Volume": np.full(n, 2_500_000.0),
                    },
                    index=dates,
                )

        monkeypatch.setattr(charts.yf, "Ticker", lambda sym: _FakeTicker(sym))

        with TestClient(main.app) as client:
            # 1. Cash deposit & withdraw
            dep = client.post("/api/portfolio/cash-flow", json={"action": "deposit", "amount": 10000.0, "notes": "Seed cash"})
            assert dep.status_code == 200, dep.text
            assert dep.json()["cash"] == pytest.approx(10000.0)

            wdr = client.post("/api/portfolio/cash-flow", json={"action": "withdraw", "amount": 1000.0, "notes": "Transfer out"})
            assert wdr.status_code == 200, wdr.text
            assert wdr.json()["cash"] == pytest.approx(9000.0)

            # 2. Add holdings with adjust_cash=True and target_weight_pct
            add_aapl = client.post(
                "/api/portfolio/holdings",
                json={
                    "symbol": "AAPL",
                    "shares": 10.0,
                    "avg_cost": 180.0,
                    "target_weight_pct": 40.0,
                    "adjust_cash": True,
                },
            )
            assert add_aapl.status_code == 200, add_aapl.text
            s1 = add_aapl.json()
            assert s1["cash"] == pytest.approx(7200.0)
            aapl_row = next(h for h in s1["holdings"] if h["symbol"] == "AAPL")
            assert aapl_row["target_weight_pct"] == pytest.approx(40.0)
            assert len(s1["upcoming_dividends"]) >= 1

            add_msft = client.post(
                "/api/portfolio/holdings",
                json={
                    "symbol": "MSFT",
                    "shares": 5.0,
                    "avg_cost": 400.0,
                    "target_weight_pct": 30.0,
                    "adjust_cash": True,
                },
            )
            assert add_msft.status_code == 200, add_msft.text
            assert add_msft.json()["cash"] == pytest.approx(5200.0)

            # 3. Trade buy & sell trim (weighted cost + realized P&L + cash sync)
            buy_more = client.post(
                "/api/portfolio/holdings/AAPL/trade",
                json={"action": "buy", "shares": 10.0, "price": 200.0, "adjust_cash": True, "notes": "Scale in"},
            )
            assert buy_more.status_code == 200, buy_more.text
            s_buy = buy_more.json()
            assert s_buy["cash"] == pytest.approx(3200.0)
            aapl_after_buy = next(h for h in s_buy["holdings"] if h["symbol"] == "AAPL")
            assert aapl_after_buy["shares"] == pytest.approx(20.0)
            assert aapl_after_buy["avg_cost"] == pytest.approx(190.0)

            trim_aapl = client.post(
                "/api/portfolio/holdings/AAPL/trade",
                json={"action": "sell", "shares": 5.0, "price": 210.0, "adjust_cash": True, "notes": "Take partial profits"},
            )
            assert trim_aapl.status_code == 200, trim_aapl.text
            s_trim = trim_aapl.json()
            assert s_trim["cash"] == pytest.approx(4250.0)
            assert s_trim["realized_pnl_total"] == pytest.approx(100.0)
            aapl_after_trim = next(h for h in s_trim["holdings"] if h["symbol"] == "AAPL")
            assert aapl_after_trim["shares"] == pytest.approx(15.0)

            # 4. Delete with adjust_cash=true credits market value back to cash
            del_msft = client.delete("/api/portfolio/holdings/MSFT?adjust_cash=true")
            assert del_msft.status_code == 200, del_msft.text
            assert del_msft.json()["cash"] == pytest.approx(4250.0 + 5.0 * 420.0)

            # Re-add MSFT without altering cash so we have 2 holdings for history & correlation
            readd_msft = client.post(
                "/api/portfolio/holdings",
                json={"symbol": "MSFT", "shares": 5.0, "avg_cost": 420.0, "adjust_cash": False},
            )
            assert readd_msft.status_code == 200, readd_msft.text

            # 5. Ledger list & delete a transaction
            tx_resp = client.get("/api/portfolio/transactions?limit=50")
            assert tx_resp.status_code == 200, tx_resp.text
            txs = tx_resp.json()
            actions = {tx["action"] for tx in txs}
            assert "CASH_DEPOSIT" in actions
            assert "CASH_WITHDRAW" in actions
            assert "TRIM" in actions or "SELL" in actions
            first_id = txs[0]["id"]
            del_tx = client.delete(f"/api/portfolio/transactions/{first_id}")
            assert del_tx.status_code == 200, del_tx.text

            # 6. Historical performance (backfill vs SPY & recorded snapshots)
            hist_bf = client.get("/api/portfolio/history?period=3M&mode=backfill")
            assert hist_bf.status_code == 200, hist_bf.text
            hb = hist_bf.json()
            assert hb["mode"] == "backfill"
            assert len(hb["points"]) >= 30
            assert hb["portfolio_return_pct"] is not None
            assert hb["spy_return_pct"] is not None
            assert hb["alpha_vs_spy_pct"] is not None

            hist_snap = client.get("/api/portfolio/history?period=3M&mode=snapshots")
            assert hist_snap.status_code == 200, hist_snap.text
            assert hist_snap.json()["snapshot_count"] >= 1

            # 7. 90D correlation matrix & high-overlap pairs
            corr_resp = client.get("/api/portfolio/correlation?days=90")
            assert corr_resp.status_code == 200, corr_resp.text
            corr = corr_resp.json()
            assert sorted(corr["symbols"]) == ["AAPL", "MSFT"]
            assert len(corr["matrix"]) == 2
            assert corr["matrix"][0][0] == pytest.approx(1.0)
            assert corr["matrix"][0][1] >= 0.70
            assert len(corr["high_overlap_pairs"]) == 1
    finally:
        charts.clear_chart_cache()


def test_portfolio_day_pnl_intraday_vs_overnight_lots(temp_db):
    from datetime import datetime, timedelta, timezone

    yesterday_iso = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with database.get_connection() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, prev_close, change, change_pct, day_low, day_high,
                data_source, last_updated
            ) VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?, ?, ?, ?, ?, 'test_seed', ?)
            """,
            [
                # Overnight stock: price 110, prev_close 100 (+10/sh)
                ("OVRN", "OVRN", "Overnight Corp", 110.0, 100.0, 10.0, 0.10, 101.0, 112.0, yesterday_iso),
                # Stock bought today at 44.96: price 44.715, prev_close 44.62 (+0.095 stock 1D, but -0.245 vs buy)
                ("INTR", "INTR", "Intraday Buy Corp", 44.715, 44.62, 0.095, 0.002129, 44.47, 45.085, yesterday_iso),
                # Historical position imported without adjust_cash: price 50, avg_cost 30, prev_close 48 (+2/sh)
                ("HIST", "HIST", "Historical Corp", 50.0, 48.0, 2.0, 0.041667, 48.0, 51.0, yesterday_iso),
            ],
        )
        # Seed OVRN as held since yesterday (10 sh @ avg 90)
        conn.execute(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at)
            VALUES ('OVRN', 10.0, 90.0, 'Overnight position', ?, ?)
            """,
            (yesterday_iso, yesterday_iso),
        )
        conn.commit()

    with TestClient(main.app) as client:
        assert client.put("/api/portfolio/cash", json={"cash": 10000.0}).status_code == 200

        # 1. Buy brand-new INTR today (100 sh @ 44.96 with adjust_cash=True) -> Day P&L = 100 * (44.715 - 44.96) = -24.50
        r_intr = client.post(
            "/api/portfolio/holdings",
            json={"symbol": "INTR", "shares": 100.0, "avg_cost": 44.96, "adjust_cash": True},
        )
        assert r_intr.status_code == 200, r_intr.text

        # 2. Add 5 intraday shares of OVRN @ 108 via /trade -> blended: 10*10 + 5*(110-108) = +110.00
        r_add = client.post(
            "/api/portfolio/holdings/OVRN/trade",
            json={"action": "buy", "shares": 5.0, "price": 108.0, "adjust_cash": True},
        )
        assert r_add.status_code == 200, r_add.text

        # 3. Record historical import HIST (20 sh @ avg 30, adjust_cash=False) -> uses 20 * 2.0 = +40.00
        r_hist = client.post(
            "/api/portfolio/holdings",
            json={"symbol": "HIST", "shares": 20.0, "avg_cost": 30.0, "adjust_cash": False},
        )
        assert r_hist.status_code == 200, r_hist.text

        summary = r_hist.json()
        by_sym = {h["symbol"]: h for h in summary["holdings"]}

        assert by_sym["INTR"]["day_pnl"] == pytest.approx(-24.50)
        assert by_sym["INTR"]["intraday_basis"] is True
        assert by_sym["OVRN"]["day_pnl"] == pytest.approx(110.00)
        assert by_sym["OVRN"]["intraday_basis"] is True
        assert by_sym["HIST"]["day_pnl"] == pytest.approx(40.00)
        assert by_sym["HIST"]["intraday_basis"] is False

        expected_total_day_pnl = -24.50 + 110.00 + 40.00
        assert summary["day_pnl"] == pytest.approx(expected_total_day_pnl)
        assert summary["equities_day_pnl_pct"] is not None
        assert summary["day_pnl_pct"] is not None
        assert summary["equities_day_pnl_pct"] > summary["day_pnl_pct"]


def test_portfolio_intraday_lot_anchor_and_prepre_overnight_rollover(temp_db, monkeypatch):
    from datetime import datetime, timezone
    from app.apps.stocks import portfolio as port_mod

    clock = {"now": datetime(2026, 12, 11, 6, 10, tzinfo=timezone.utc)}  # 01:10 AM ET (PREPRE)
    monkeypatch.setattr(port_mod, "_now_utc", lambda: clock["now"])

    with database.get_connection() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, prev_close, change, change_pct, day_low, day_high,
                data_source, last_updated
            ) VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?, ?, ?, ?, ?, 'test_seed', ?)
            """,
            [
                ("NEM", "NEM", "Newmont Corp.", 107.53, 114.58, -7.05, -0.061529, 106.5, 114.9, "2026-12-10T21:00:00+00:00"),
                ("MIX", "MIX", "Mixed Lots Corp.", 110.0, 106.0, 4.0, 0.037736, 106.0, 111.0, "2026-12-10T21:00:00+00:00"),
                ("PRIOR", "PRIOR", "Prior Held Corp.", 100.0, 102.0, -2.0, -0.019608, 99.5, 102.5, "2026-12-10T21:00:00+00:00"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at)
            VALUES (?, ?, ?, '', ?, ?)
            """,
            [
                ("NEM", 150.0, 107.57, "2026-12-10T20:59:30+00:00", "2026-12-10T20:59:30+00:00"),
                ("MIX", 15.0, 99.3333, "2026-12-09T19:00:00+00:00", "2026-12-10T20:40:00+00:00"),
                ("PRIOR", 10.0, 90.0, "2026-12-09T19:00:00+00:00", "2026-12-09T19:00:00+00:00"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, created_at)
            VALUES (?, ?, ?, ?, ?, NULL, '', ?)
            """,
            [
                ("NEM", "PROMOTE", 150.0, 107.57, -16135.5, "2026-12-10T20:59:30+00:00"),
                ("MIX", "BUY", 10.0, 95.0, -950.0, "2026-12-09T19:00:00+00:00"),
                ("MIX", "PROMOTE", 5.0, 108.0, 0.0, "2026-12-10T20:40:00+00:00"),
                ("PRIOR", "BUY", 10.0, 90.0, -900.0, "2026-12-09T19:00:00+00:00"),
            ],
        )
        conn.commit()

    ext_state = {
        "mode": "PREPRE",
        "reg_date": "2026-12-10",
    }

    def fake_ext(symbols, force_refresh=False):
        if ext_state["mode"] == "PREPRE":
            return {
                sym: {
                    "symbol": sym,
                    "market_state": "PREPRE",
                    "regular_market_date": ext_state["reg_date"],
                    "ext_session": None,
                    "ext_price": None,
                }
                for sym in symbols
            }
        if ext_state["mode"] == "PRE":
            return {
                "NEM": {
                    "symbol": "NEM",
                    "market_state": "PRE",
                    "regular_market_date": ext_state["reg_date"],
                    "ext_session": "pre",
                    "ext_price": 108.0,
                    "ext_change": 0.47,
                    "ext_change_pct": 0.47 / 107.53,
                }
            }
        return {
            sym: {
                "symbol": sym,
                "market_state": "REGULAR",
                "regular_market_date": ext_state["reg_date"],
                "ext_session": None,
                "ext_price": None,
            }
            for sym in symbols
        }

    monkeypatch.setattr(port_mod, "fetch_extended_quotes", fake_ext)

    with TestClient(main.app) as client:
        # 1. PREPRE overnight rollover before 4:00 AM ET: Dec 10 PROMOTE lots stay anchored & header labels Prior Close
        s1 = client.get("/api/portfolio?include_extended=true").json()
        by_sym1 = {h["symbol"]: h for h in s1["holdings"]}
        assert by_sym1["NEM"]["day_pnl"] == pytest.approx(-6.00)
        assert by_sym1["NEM"]["intraday_basis"] is True
        assert by_sym1["MIX"]["day_pnl"] == pytest.approx(50.00)  # 10*4.0 + 5*(110-108)
        assert by_sym1["MIX"]["intraday_basis"] is True
        assert by_sym1["PRIOR"]["day_pnl"] == pytest.approx(-20.00)
        assert by_sym1["PRIOR"]["intraday_basis"] is False
        assert s1["quote_date"] == "2026-12-10"
        assert s1["market_state"] == "PREPRE"
        assert s1["extended_quote_count"] == 0
        assert s1["prepre_rollover"] is True
        assert s1["day_pnl_label"] == "Prior Close Day P&L"

        # 2. Pre-market prints arrive at 4:05 AM ET -> clears PREPRE rollover banner
        clock["now"] = datetime(2026, 12, 11, 9, 5, tzinfo=timezone.utc)
        ext_state["mode"] = "PRE"
        s2 = client.get("/api/portfolio?include_extended=true").json()
        assert s2["extended_quote_count"] == 1
        assert s2["prepre_rollover"] is False
        assert s2["day_pnl_label"] == "Day's Change"

        # 3. Regular market open on Dec 11 -> Dec 10 PROMOTE lot rolls over to close-to-close basis
        clock["now"] = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc)
        ext_state["mode"] = "REGULAR"
        ext_state["reg_date"] = "2026-12-11"
        s3 = client.get("/api/portfolio?include_extended=true").json()
        by_sym3 = {h["symbol"]: h for h in s3["holdings"]}
        assert s3["quote_date"] == "2026-12-11"
        assert s3["prepre_rollover"] is False
        assert by_sym3["NEM"]["intraday_basis"] is False
        assert by_sym3["NEM"]["day_pnl"] == pytest.approx(-1057.50)


def test_alpha_local_video_auto_analyze_news_pulse_flip_and_signals(temp_db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.stocks import ai as ai_mod, alerts as alerts_mod, youtube as yt_mod
    from app.core import metis_db

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    yt_mod.invalidate_youtube_cache()

    now = datetime.now(timezone.utc)
    recent_1h = (now - timedelta(hours=1)).isoformat()
    recent_3h = (now - timedelta(hours=3)).isoformat()
    recent_30m = (now - timedelta(minutes=30)).isoformat()
    stale_10d = (now - timedelta(days=10)).isoformat()

    conn = database.get_connection(temp_db)
    try:
        # Ensure watchlist & portfolio holding exist (no Gemini API key set!)
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, sector, price, in_watchlist, is_benchmark, last_updated)
            VALUES ('AAPL', 'Apple Inc.', 'Technology', 200.0, 1, 0, ?),
                   ('MSFT', 'Microsoft Corp.', 'Technology', 410.0, 1, 0, ?)
            """,
            (now.isoformat(), now.isoformat()),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at)
            VALUES ('AAPL', 10.0, 180.0, '', ?)
            """,
            (now.isoformat(),),
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Endpoint test: /api/youtube/analyze with local_only=True succeeds without Gemini key
    monkeypatch.setattr(
        yt_mod,
        "_fetch_video_oembed",
        lambda vid: {
            "title": f"Local Video {vid}",
            "channel_name": "Macro Desk",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        },
    )

    transcript_calls = []

    def fake_transcript(vid: str) -> str:
        transcript_calls.append(vid)
        if vid == "noCapVid222":
            raise ValueError("TranscriptsDisabled: Subtitles are disabled")
        return f"Transcript discussing AAPL and MSFT outlook for {vid}."

    monkeypatch.setattr(yt_mod, "_fetch_transcript_text", fake_transcript)
    monkeypatch.setattr(
        yt_mod,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.2, timeout=90: (
            {
                "stance": "Bearish" if "heldVid3333" in prompt else "Bullish",
                "summary": f"Local Gemma thesis for {prompt[:40]}",
                "thesis": ["Margin pressure ahead"],
                "risks": ["Multiple compression"],
                "valuation_notes": ["25x fwd P/E"],
                "tickers": ["AAPL"] if "heldVid3333" in prompt or "vidLocal111" in prompt else ["MSFT"],
            },
            "local:gemma4:e4b",
        ),
    )

    with TestClient(main.app) as client:
        r_loc = client.post(
            "/api/youtube/analyze",
            json={"url": "https://www.youtube.com/watch?v=vidLocal111", "local_only": True},
        )
        assert r_loc.status_code == 200, r_loc.text
        b_loc = r_loc.json()
        assert b_loc["model_used"] == "local:gemma4:e4b"
        assert "AAPL" in b_loc["tickers"]

    # 2. Auto-analyze sweep: age filter, held-stock prioritization, cap, and transcript skip cache
    mock_feed_videos = [
        {
            "video_id": "oldVideo111",
            "title": "Stale MSFT Macro Review",
            "channel_name": "Old Ch",
            "category": "Macro",
            "published_at": stale_10d,
            "thumbnail_url": "https://i.ytimg.com/vi/oldVideo111/hqdefault.jpg",
            "video_url": "https://www.youtube.com/watch?v=oldVideo111",
            "tickers": ["MSFT"],
        },
        {
            "video_id": "noCapVid222",
            "title": "AAPL Live Stream (no captions)",
            "channel_name": "Stream Ch",
            "category": "Macro",
            "published_at": recent_1h,
            "thumbnail_url": "https://i.ytimg.com/vi/noCapVid222/hqdefault.jpg",
            "video_url": "https://www.youtube.com/watch?v=noCapVid222",
            "tickers": ["AAPL"],
        },
        {
            "video_id": "heldVid3333",
            "title": "AAPL Supply Chain Deep Dive",
            "channel_name": "Supply Ch",
            "category": "Equities",
            "published_at": recent_3h,
            "thumbnail_url": "https://i.ytimg.com/vi/heldVid3333/hqdefault.jpg",
            "video_url": "https://www.youtube.com/watch?v=heldVid3333",
            "tickers": ["AAPL"],
        },
        {
            "video_id": "watchVid444",
            "title": "MSFT Cloud Growth Setup",
            "channel_name": "Tech Ch",
            "category": "Tech",
            "published_at": recent_30m,
            "thumbnail_url": "https://i.ytimg.com/vi/watchVid444/hqdefault.jpg",
            "video_url": "https://www.youtube.com/watch?v=watchVid444",
            "tickers": ["MSFT"],
        },
    ]
    monkeypatch.setattr(
        yt_mod,
        "get_youtube_feed",
        lambda conn, force_refresh=True: {"channels": [], "videos": mock_feed_videos, "updated_at": now.isoformat(), "has_gemini_key": False},
    )

    transcript_calls.clear()
    conn = database.get_connection(temp_db)
    try:
        conn.execute("DELETE FROM youtube_analyses WHERE video_id != 'vidLocal111'")
        conn.commit()

        res_yt1 = yt_mod.auto_analyze_new_youtube_videos(conn, max_videos=1, max_age_hours=72, force_feed_refresh=True)
        assert [v["video_id"] for v in res_yt1["analyzed"]] == ["heldVid3333"]
        assert res_yt1["skipped_no_transcript"] == 1
        assert "noCapVid222" in transcript_calls
        assert "oldVideo111" not in transcript_calls
        assert "watchVid444" not in transcript_calls  # capped at 1

        # Second run must NOT re-attempt noCapVid222 thanks to 24h skip cache
        transcript_calls.clear()
        res_yt2 = yt_mod.auto_analyze_new_youtube_videos(conn, max_videos=2, max_age_hours=72, force_feed_refresh=True)
        assert [v["video_id"] for v in res_yt2["analyzed"]] == ["watchVid444"]
        assert "noCapVid222" not in transcript_calls
        assert "oldVideo111" not in transcript_calls

        # 3. Smart News Pulse local refresh + tone flip detection
        feed_state = {
            "articles": [
                {"publisher": "WSJ", "category": "Markets", "title": "Stocks Rally on Soft CPI", "link": "https://example.com/a1", "summary": "Broad gains", "tickers": ["AAPL"]}
            ],
            "tone": "Bullish",
        }
        monkeypatch.setattr(
            ai_mod,
            "get_wsj_news",
            lambda conn=None, force_refresh=False: {"articles": feed_state["articles"]},
        )

        pulse_llm_calls = {"digest": 0, "watchlist": 0, "last_watchlist_prompt": ""}

        def fake_ai_local_json(conn, prompt, temperature=0.25, timeout=75):
            if "Write a crisp News Pulse" in prompt or "financial news editor" in prompt:
                pulse_llm_calls["digest"] += 1
                return (
                    {
                        "tone": feed_state["tone"],
                        "summary": f"Market tone is {feed_state['tone']}.",
                        "top_stories": ["Macro story"],
                        "catalyst_highlights": ["AAPL catalyst"],
                        "tickers": ["AAPL"],
                    },
                    "local:gemma4:e4b",
                )
            pulse_llm_calls["watchlist"] += 1
            pulse_llm_calls["last_watchlist_prompt"] = prompt
            return (
                {
                    "headline": "Watchlist tracks defensive tone shift",
                    "ticker_signals": [
                        {"symbol": "AAPL", "stance": "Bearish", "catalyst": "Supply risk", "risk_flag": "Tone flip", "summary": "Monitor stop closely."}
                    ],
                    "top_action_items": ["Review AAPL stop level"],
                },
                "local:gemma4:e4b",
            )

        monkeypatch.setattr(ai_mod, "call_local_loaded_json", fake_ai_local_json)

        p1 = ai_mod.refresh_local_news_pulse(conn)
        assert p1["refreshed"] is True
        assert p1["tone"] == "Bullish"
        assert p1["tone_flipped"] is False
        assert pulse_llm_calls["digest"] == 1

        # Unchanged headlines -> skipped cleanly
        p2 = ai_mod.refresh_local_news_pulse(conn)
        assert p2["refreshed"] is False
        assert p2["skipped_reason"] == "unchanged_headlines"
        assert pulse_llm_calls["digest"] == 1

        # New headlines flipping tone -> Bearish + end-to-end intelligence sweep + nudges + alerts
        feed_state["articles"] = [
            {"publisher": "CNBC", "category": "Markets", "title": "Tariff Shock Hits AAPL Supply Chain", "link": "https://example.com/a2", "summary": "Sharp selloff risk", "tickers": ["AAPL"]}
        ]
        feed_state["tone"] = "Bearish"

        # Reset heldVid3333 so sweep re-discovers it and emits holding_video nudge cleanly
        conn.execute("DELETE FROM youtube_analyses WHERE video_id = 'heldVid3333'")
        conn.commit()

        sweep_res = ai_mod.run_stocks_local_intelligence_sweep(conn, force_refresh=True, force_news_pulse=False, max_videos=2)
        assert sweep_res["news_pulse_refreshed"] is True
        assert sweep_res["news_tone"] == "Bearish"
        assert sweep_res["tone_flipped"] is True
        assert sweep_res["videos_analyzed"] == 1
        assert sweep_res["nudges_created"] == 2
        assert sweep_res["digest_updated"] is True

        # Watchlist digest prompt must include both AI News Pulse & YouTube sections
        assert "AI News Pulse:" in pulse_llm_calls["last_watchlist_prompt"]
        assert "Recent Analyzed YouTube Videos:" in pulse_llm_calls["last_watchlist_prompt"]

        nudges = metis_db.list_nudges(conn, limit=20)
        cats = {n["category"] for n in nudges}
        assert {"news_pulse", "holding_video"}.issubset(cats)

        stock_alerts = alerts_mod.get_stock_alerts(conn)
        alert_cats = {a["category"]: a for a in stock_alerts["alerts"]}
        assert "NEWS_PULSE_FLIP" in alert_cats
        assert alert_cats["NEWS_PULSE_FLIP"]["action_tab"] == "news"
        assert "VIDEO_SIGNAL" in alert_cats
        assert alert_cats["VIDEO_SIGNAL"]["symbol"] == "AAPL"
    finally:
        conn.close()


def test_alpha_ticker_pulse_optimizations(temp_db, monkeypatch):
    from datetime import datetime, timezone
    import threading
    from app.apps.stocks import market_data, markets, portfolio
    from app.core import scheduler

    conn = database.get_connection(temp_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    market_data.reset_price_pulse_state()
    with markets._MARKETS_LOCK:
        markets._CACHE.update({"ts": None, "baseline_ts": None, "data": None, "frames": None})

    try:
        # 1. Seed 50 watchlist stocks + 2 portfolio holdings + 1 prebuy + 1 benchmark + 1 crypto pair
        for idx in range(50):
            sym = f"STK{idx:02d}-USD" if idx == 4 else f"STK{idx:02d}"
            conn.execute(
                """
                INSERT INTO stocks (symbol, yahoo_symbol, name, sector, in_watchlist, is_benchmark, price, prev_close, last_updated)
                VALUES (?, ?, ?, 'Technology', 1, ?, 100.0, 99.0, ?)
                """,
                (sym, sym, f"Stock {idx}", 1 if sym == "STK00" else 0, now_iso),
            )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('STK01', 10, 95.0, '', ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at) VALUES ('STK02', 5, 98.0, '', ?)",
            (now_iso,),
        )
        conn.execute(
            "INSERT INTO prebuy_items (symbol, stage, target_entry, planned_amount, notes, added_at, updated_at) VALUES ('STK03', 'Ready', 96.0, 400.0, '', ?, ?)",
            (now_iso, now_iso),
        )
        conn.commit()

        dl_calls: list[tuple[list[str], str]] = []
        snap_calls: list[str] = []
        mono_clock = {"t": 1000.0}

        monkeypatch.setattr(market_data.time, "monotonic", lambda: mono_clock["t"])

        def _fake_download_chunks(targets, period, chunk_size=80):
            syms = [s for s, _ in targets]
            dl_calls.append((syms, period))
            dates = pd.date_range("2026-12-09", periods=2, freq="B")
            price_val = 105.0 if len(dl_calls) == 1 else (106.5 if len(dl_calls) == 2 else 108.0)
            return {
                s: pd.DataFrame(
                    {
                        "Open": [100.0, price_val - 0.5],
                        "High": [101.0, price_val + 1.0],
                        "Low": [99.0, price_val - 1.0],
                        "Close": [100.0, price_val],
                        "Volume": [1_000_000.0, 1_200_000.0],
                    },
                    index=dates,
                )
                for s in syms
            }

        monkeypatch.setattr(market_data, "_download_chunk_frames", _fake_download_chunks)
        monkeypatch.setattr(market_data, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
        monkeypatch.setattr(portfolio, "record_portfolio_snapshot", lambda _c, commit=True: snap_calls.append("snap"))

        # First call -> full tier (50 stocks) + snapshot recorded
        res1 = market_data.refresh_watchlist_prices(conn)
        assert res1["tier"] == "full"
        assert res1["refreshed"] == 50
        assert len(dl_calls[0][0]) == 50
        assert len(snap_calls) == 1
        assert conn.execute("SELECT price FROM stocks WHERE symbol = 'STK10'").fetchone()[0] == pytest.approx(105.0)

        # Second call 60s later (< 300s) -> active tier ONLY (benchmark STK00, holdings STK01/02, prebuy STK03, crypto STK04-USD) & snapshot throttled
        mono_clock["t"] = 1060.0
        res2 = market_data.refresh_watchlist_prices(conn)
        assert res2["tier"] == "active"
        assert set(dl_calls[1][0]) == {"STK00", "STK01", "STK02", "STK03", "STK04-USD"}
        assert res2["refreshed"] == 5
        assert len(snap_calls) == 1  # Throttled!
        assert conn.execute("SELECT price FROM stocks WHERE symbol = 'STK01'").fetchone()[0] == pytest.approx(106.5)
        assert conn.execute("SELECT price FROM stocks WHERE symbol = 'STK10'").fetchone()[0] == pytest.approx(105.0)

        # Third call >= 300s later -> back to full tier + snapshot recorded
        mono_clock["t"] = 1365.0
        res3 = market_data.refresh_watchlist_prices(conn)
        assert res3["tier"] == "full"
        assert res3["refreshed"] == 50
        assert len(dl_calls[2][0]) == 50
        assert len(snap_calls) == 2

        # 2. Markets overview delta 5d patching, incremental sentiment, and RTH futures skip
        all_mkt_syms = list(
            dict.fromkeys(
                [s[0] for s in markets.US_FUTURES]
                + [s[0] for s in markets.INDICES]
                + [s[0] for s in markets.EUROPEAN_INDICES]
                + [s[0] for s in markets.ASIAN_INDICES]
                + [s[0] for s in markets.FX_RATES]
                + [s[0] for s in markets.CRYPTO]
                + [s[0] for s in markets.COMMODITIES]
                + markets.SECTOR_ETFS
                + markets.MACRO_PROXIES
                + ["SPY"]
            )
        )

        def _make_frames(symbols, periods, last_bump=0.0):
            idx = pd.date_range("2026-10-01", periods=periods, freq="B")
            out = {}
            for i, sym in enumerate(symbols):
                base = np.linspace(100.0 + i, 105.0 + i, periods)
                close = base.copy()
                close[-1] = close[-1] + last_bump
                out[sym] = pd.DataFrame(
                    {
                        "Open": close - 0.5,
                        "High": close + 1.0,
                        "Low": close - 1.0,
                        "Close": close,
                        "Volume": np.full(periods, 2_000_000.0),
                    },
                    index=idx,
                )
            return out

        mkt_dl_periods: list[str] = []
        ext_calls: list[list[str]] = []
        session_state = {"key": "regular", "label": "Regular Session"}
        day_sent_calls: list[pd.Timestamp] = []

        orig_compute_day = markets._compute_day_sentiment

        def _spy_compute_day(dt, frames):
            day_sent_calls.append(dt)
            return orig_compute_day(dt, frames)

        monkeypatch.setattr(markets, "_compute_day_sentiment", _spy_compute_day)
        monkeypatch.setattr(markets, "get_us_market_session", lambda _now=None: (session_state["key"], session_state["label"]))
        monkeypatch.setattr(
            markets,
            "_download_frames",
            lambda syms, period="1y": mkt_dl_periods.append(period)
            or (_make_frames(syms, 50) if period == "1y" else _make_frames(syms, 5, last_bump=3.5)),
        )
        monkeypatch.setattr(
            markets,
            "fetch_extended_quotes",
            lambda syms, force_refresh=False: ext_calls.append(list(syms))
            or {"ES=F": {"regular_price": 6012.5, "regular_change": 12.5, "regular_change_pct": 0.0021}},
        )

        ov1 = markets.get_markets_overview(force_refresh=True)
        assert mkt_dl_periods == ["1y"]
        assert ext_calls == []  # Skipped during regular RTH when batch bars are populated
        assert len(day_sent_calls) == 30
        assert len(ov1["sentiment"]["history"]) == 30

        # Second call within 20m -> delta 5d frames + 1-day incremental sentiment update + still skips RTH ext quotes
        day_sent_calls.clear()
        ov2 = markets.get_markets_overview(force_refresh=True)
        assert mkt_dl_periods == ["1y", "5d"]
        assert ext_calls == []
        assert len(day_sent_calls) == 1
        assert len(ov2["sentiment"]["history"]) == 30
        assert len(markets._CACHE["frames"]["^GSPC"]) == 50

        # Third call in premarket DOES fetch live extended futures quotes
        session_state.update({"key": "premarket", "label": "Pre-Market (23×5)"})
        ov3 = markets.get_markets_overview(force_refresh=True)
        assert mkt_dl_periods == ["1y", "5d", "5d"]
        assert len(ext_calls) == 1
        assert next(f for f in ov3["futures"] if f["symbol"] == "ES=F")["price"] == pytest.approx(6012.5)

        # 3. Verify scheduler stocks_ticker_pulse executes price pulse & market overview concurrently
        barrier = threading.Barrier(2, timeout=2.5)

        def _parallel_prices(_c):
            barrier.wait()
            return {"refreshed": 5, "failed": 0, "symbols": [], "mode": "prices_only", "tier": "active"}

        def _parallel_overview(force_refresh=False):
            barrier.wait()
            return {"updated_at": now_iso}

        monkeypatch.setattr(market_data, "refresh_watchlist_prices", _parallel_prices)
        monkeypatch.setattr(markets, "get_markets_overview", _parallel_overview)
        res_job = scheduler.execute_job_sync("stocks_ticker_pulse", manual=True, conn_override=conn)
        assert res_job["status"] == "ok"
        assert res_job["telemetry"]["last_summary"] == "5 active tickers + market tape refreshed"
    finally:
        market_data.reset_price_pulse_state()
        with markets._MARKETS_LOCK:
            markets._CACHE.update({"ts": None, "baseline_ts": None, "data": None, "frames": None})
        conn.close()


def test_company_profile_persistent_sqlite_cache_and_fallback(temp_db, monkeypatch):
    from app.apps.stocks import market_data
    from app.apps.stocks.routers import stocks as stocks_router

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    monkeypatch.setattr(stocks_router, "get_wsj_news_for_stock", lambda *a, **kw: [])
    monkeypatch.setattr(stocks_router, "refresh_single_stock", lambda conn, sym: (False, None))
    monkeypatch.setattr(
        stocks_router,
        "fetch_chart_series",
        lambda *a, **kw: {
            "symbol": "AAPL",
            "period": "1Y",
            "candles": [],
            "events": [],
            "performance": {},
            "technical_overview": {},
        },
    )

    sample_profile = {
        "company_name": "Apple Inc.",
        "description": "Designs consumer electronics and software.",
        "sector": "Technology",
        "industry": "Consumer Electronics",
        "website": "https://www.apple.com",
        "headquarters": "Cupertino, CA",
        "country": "United States",
        "employees": 164000,
        "exchange": "NASDAQ",
        "quote_type": "EQUITY",
        "ceo": "Tim Cook",
        "officers": [{"name": "Tim Cook", "title": "Chief Executive Officer"}],
        "gross_margin": 0.46,
        "operating_margin": 0.31,
        "profit_margin": 0.26,
        "roe": 1.45,
        "roa": 0.22,
        "total_revenue": 391000000000.0,
        "free_cashflow": 108000000000.0,
        "ev_to_ebitda": 24.5,
        "price_to_book": 48.0,
        "institutional_pct": 0.62,
    }

    with TestClient(main.app) as client:
        # 1. Catalysts endpoint writes company_profile into stock_company_profiles
        monkeypatch.setattr(
            stocks_router,
            "fetch_stock_catalysts",
            lambda yahoo_sym: {
                "next_earnings_date": "2027-01-28",
                "earnings_history": [],
                "news": [],
                "analyst_targets": None,
                "company_profile": sample_profile,
                "financials_annual": [],
                "financials_quarterly": [],
                "dividend_events": [],
            },
        )
        r_cat = client.get("/api/stocks/AAPL/catalysts")
        assert r_cat.status_code == 200
        assert r_cat.json()["company_profile"]["ceo"] == "Tim Cook"

        # 2. Stock detail endpoint immediately includes cached SQLite company_profile
        r_det = client.get("/api/stocks/AAPL?period=1Y")
        assert r_det.status_code == 200
        det = r_det.json()
        assert det["company_profile"] is not None
        assert det["company_profile"]["company_name"] == "Apple Inc."
        assert det["company_profile"]["headquarters"] == "Cupertino, CA"

        # 3. Clear RAM catalysts cache & simulate Yahoo returning company_profile=None -> falls back to SQLite
        with stocks_router._CATALYSTS_LOCK:
            stocks_router._CATALYSTS_CACHE.clear()
        monkeypatch.setattr(
            stocks_router,
            "fetch_stock_catalysts",
            lambda yahoo_sym: {
                "next_earnings_date": "2027-01-28",
                "earnings_history": [],
                "news": [],
                "analyst_targets": None,
                "company_profile": None,
                "financials_annual": [],
                "financials_quarterly": [],
                "dividend_events": [],
            },
        )
        r_fallback = client.get("/api/stocks/AAPL/catalysts")
        assert r_fallback.status_code == 200
        assert r_fallback.json()["company_profile"]["ceo"] == "Tim Cook"

    # 4. refresh_single_stock persists company_profile when fetched
    updated_profile = {**sample_profile, "ceo": "Updated CEO", "employees": 170000}
    monkeypatch.setattr(
        market_data,
        "fetch_yahoo_ticker_data",
        lambda yahoo_sym: {
            "ok": True,
            "yahoo_symbol": yahoo_sym,
            "fields": {"price": 235.0},
            "series": {},
            "company_profile": updated_profile,
        },
    )
    conn = database.get_connection()
    try:
        ok, _ = market_data.refresh_single_stock(conn, "AAPL")
        assert ok is True
        persisted = stock_schema.get_cached_company_profile(conn, "AAPL")
        assert persisted is not None
        assert persisted["ceo"] == "Updated CEO"
        assert persisted["employees"] == 170000
    finally:
        conn.close()


def test_system_settings_ui_theme_persistence_and_normalization(temp_db):
    client = TestClient(main.app)

    res0 = client.get("/api/system/settings")
    assert res0.status_code == 200
    assert res0.json()["ui_theme"] == "midnight"

    res_ok = client.put("/api/system/settings", json={"ui_theme": "gruvbox"})
    assert res_ok.status_code == 200
    assert res_ok.json()["ui_theme"] == "gruvbox"
    assert client.get("/api/system/settings").json()["ui_theme"] == "gruvbox"

    for extra_theme in ("catppuccin", "rosepine", "dracula", "solarized", "copper", "everforest"):
        res_extra = client.put("/api/system/settings", json={"ui_theme": extra_theme})
        assert res_extra.status_code == 200
        assert res_extra.json()["ui_theme"] == extra_theme

    res_bad = client.put("/api/system/settings", json={"ui_theme": "neon_invalid"})
    assert res_bad.status_code == 200
    assert res_bad.json()["ui_theme"] == "midnight"


def test_llm_sse_streams_decode_utf8_when_charset_omitted(temp_db, monkeypatch):
    import json
    import requests
    from app.core import llm as core_llm

    sample_text = "APA (APA Corp) — $39.98 · Note: don’t chase"

    def _make_sse_response(raw_bytes: bytes) -> requests.Response:
        resp = requests.Response()
        resp.status_code = 200
        resp.headers["Content-Type"] = "text/event-stream"  # no charset -> defaults to ISO-8859-1 in requests
        resp._content = raw_bytes
        resp._content_consumed = True
        return resp

    # 1. Local OpenAI-compatible SSE stream
    local_sse = (
        f"data: {json.dumps({'choices': [{'delta': {'content': sample_text}}]}, ensure_ascii=False)}\n\n"
        "data: [DONE]\n\n"
    ).encode("utf-8")

    monkeypatch.setattr(core_llm, "_resolve_local_model_and_modalities", lambda *a, **kw: ("gemma-local", set()))
    monkeypatch.setattr(core_llm.requests, "post", lambda *a, **kw: _make_sse_response(local_sse))

    local_events = list(
        core_llm._stream_local_llm_text_turn(
            "http://127.0.0.1:8081",
            "gemma-local",
            contents=[{"role": "user", "parts": [{"text": "check"}]}],
        )
    )
    local_done = [e for e in local_events if e.get("type") == "done"][-1]
    assert local_done["text"] == sample_text
    assert "\u00e2" not in local_done["text"]

    # 2. Gemini SSE stream
    gemini_sse = (
        f"data: {json.dumps({'candidates': [{'content': {'parts': [{'text': sample_text}]}}]}, ensure_ascii=False)}\n\n"
    ).encode("utf-8")

    monkeypatch.setattr(core_llm, "_resolve_llm_route", lambda: {"mode": "cloud", "app_id": "core", "url": "", "model": ""})
    monkeypatch.setattr(core_llm.requests, "post", lambda *a, **kw: _make_sse_response(gemini_sse))

    gem_events = list(
        core_llm.stream_gemini_text_turn(
            "test-api-key",
            contents=[{"role": "user", "parts": [{"text": "check"}]}],
        )
    )
    gem_done = [e for e in gem_events if e.get("type") == "done"][-1]
    assert gem_done["text"] == sample_text
    assert "\u00e2" not in gem_done["text"]


def test_alpha_alerts_et_day_key_and_persistent_event_dismissals(temp_db):
    import json
    from datetime import datetime, timezone
    from app.apps.stocks import alerts as alerts_mod
    from app.core.database import get_connection

    # 1. ET day key stays on Dec 15 at 8:30 PM EST (01:30 UTC Dec 16)
    assert alerts_mod._today_dismissed_key(datetime(2026, 12, 16, 1, 30, tzinfo=timezone.utc)) == "alerts_dismissed:2026-12-15"

    conn = get_connection()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO stocks (symbol, name, price, is_benchmark, in_watchlist, composite_score, durability_score)
            VALUES ('ACME', 'Acme Corp', 88.0, 0, 1, 74.0, 70.0)
            ON CONFLICT(symbol) DO UPDATE SET price = excluded.price, durability_score = excluded.durability_score
            """
        )
        conn.execute(
            """
            INSERT INTO portfolio_holdings (symbol, shares, avg_cost, stop_loss, price_target, notes, updated_at)
            VALUES ('ACME', 10, 100.0, 90.0, 130.0, '', ?)
            ON CONFLICT(symbol) DO UPDATE SET stop_loss = excluded.stop_loss, updated_at = excluded.updated_at
            """,
            (now_iso,),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('filing_diff_latest:ACME', ?, 'test', ?)
            """,
            (
                json.dumps(
                    {
                        "symbol": "ACME",
                        "risk_drift": "Escalating",
                        "headline": "Supply chain concentration rose",
                        "current_accession": "0001-26-000001",
                        "current_filing_date": "2026-12-01",
                    }
                ),
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO youtube_analyses (video_id, channel_name, title, video_url, stance, summary, tickers_json, analyzed_at)
            VALUES ('vid_acme_1', 'Macro Desk', 'ACME Margin Warning', 'https://youtube.com/watch?v=vid_acme_1', 'Bearish', 'Margin compression risk', '["ACME"]', ?)
            """,
            (now_iso,),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('news_pulse_flip_latest', ?, 'test', ?)
            """,
            (
                json.dumps(
                    {
                        "previous_tone": "Constructive",
                        "tone": "Bearish",
                        "flipped_at": now_iso,
                        "summary": "Rates repriced higher.",
                    }
                ),
                now_iso,
            ),
        )
        conn.commit()

        initial = alerts_mod.get_stock_alerts(conn)
        initial_ids = {a["id"] for a in initial["alerts"]}
        assert "STOP_BREACH:ACME" in initial_ids
        assert "FILING_ESCALATING:ACME:0001-26-000001" in initial_ids
        assert "VIDEO_SIGNAL:ACME:vid_acme_1" in initial_ids
        assert any(aid.startswith("NEWS_PULSE_FLIP:") for aid in initial_ids)

        cleared = alerts_mod.dismiss_all_stock_alerts(conn)
        assert cleared["total_count"] == 0
        assert cleared["alerts"] == []

        # Simulate next ET midnight rollover by removing daily dismissed key while keeping persistent set
        conn.execute("DELETE FROM ai_cache WHERE cache_key LIKE 'alerts_dismissed:%'")
        conn.commit()

        next_day = alerts_mod.get_stock_alerts(conn)
        next_day_ids = {a["id"] for a in next_day["alerts"]}
        assert "STOP_BREACH:ACME" in next_day_ids
        assert "FILING_ESCALATING:ACME:0001-26-000001" not in next_day_ids
        assert "VIDEO_SIGNAL:ACME:vid_acme_1" not in next_day_ids
        assert not any(aid.startswith("NEWS_PULSE_FLIP:") for aid in next_day_ids)

        # A brand-new 10-Q/K accession surfaces a fresh FILING_ESCALATING alert
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES ('filing_diff_latest:ACME', ?, 'test', ?)
            """,
            (
                json.dumps(
                    {
                        "symbol": "ACME",
                        "risk_drift": "Escalating",
                        "headline": "New tariff exposure disclosed",
                        "current_accession": "0001-26-000002",
                        "current_filing_date": "2026-12-16",
                    }
                ),
                now_iso,
            ),
        )
        conn.commit()

        new_filing = alerts_mod.get_stock_alerts(conn)
        new_filing_ids = {a["id"] for a in new_filing["alerts"]}
        assert "FILING_ESCALATING:ACME:0001-26-000002" in new_filing_ids
        assert "FILING_ESCALATING:ACME:0001-26-000001" not in new_filing_ids
    finally:
        conn.close()


def test_scoring_settings_overview_and_change_history(temp_db):
    from datetime import datetime, timezone
    from app.core.database import get_connection
    from app.main import app

    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_connection()
    try:
        conn.executemany(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, name, price, is_benchmark, in_watchlist,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                signal_tier, last_updated
            )
            VALUES (?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("ALPHA1", "Alpha One", 100.0, 84.0, 80.0, 90.0, 75.0, 85.0, "Strong Buy", now_iso),
                ("BETA2", "Beta Two", 50.0, 70.0, 65.0, 75.0, 65.0, 70.0, "Buy", now_iso),
                ("GAMMA3", "Gamma Three", 30.0, 52.0, 50.0, 55.0, 50.0, 52.0, "Hold / Watch", now_iso),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    with TestClient(app) as client:
        ov0 = client.get("/api/settings/scoring-overview")
        assert ov0.status_code == 200, ov0.text
        d0 = ov0.json()
        assert d0["current"]["preset_label"] == "Balanced GARP"
        assert d0["current"]["scored_count"] >= 3
        assert d0["current"]["tier_counts"]["Strong Buy"] >= 1
        assert len(d0["current"]["top_stocks"]) >= 3
        assert d0["history"] == []

        r_put = client.put(
            "/api/settings",
            json={
                "weights": {"valuation": 15, "growth": 45, "health": 15, "technical": 25},
                "thresholds": {"strong_buy": 82, "buy": 65, "hold": 45},
                "refresh_interval_minutes": 15,
            },
        )
        assert r_put.status_code == 200, r_put.text

        ov1 = client.get("/api/settings/scoring-overview")
        assert ov1.status_code == 200, ov1.text
        d1 = ov1.json()
        assert d1["current"]["preset_label"] == "Growth & Momentum"
        assert d1["current"]["last_changed_at"] is not None
        assert len(d1["history"]) == 1
        h0 = d1["history"][0]
        assert h0["preset_label"] == "Growth & Momentum"
        assert h0["rescored_count"] >= 3
        assert "Val 30% → 15%" in h0["summary"]
        assert "Growth 25% → 45%" in h0["summary"]
        assert "Strong Buy 80 → 82" in h0["summary"]
        assert set(h0["tier_counts"].keys()) == {"Strong Buy", "Buy", "Hold / Watch", "Caution"}
        assert sum(h0["tier_counts"].values()) == d1["current"]["scored_count"]


def test_stock_memo_inflight_status_and_deduplication(tmp_path, monkeypatch):
    import threading
    import time
    from fastapi.testclient import TestClient
    from app import main
    from app.apps.stocks import ai as stocks_ai
    from app.apps.stocks import db as stocks_db
    from app.apps.stocks import schema as stocks_schema
    from app.core import database as core_db

    core_file = tmp_path / "core_memo.db"
    alpha_file = tmp_path / "alpha_memo.db"
    monkeypatch.setattr(core_db, "DB_PATH", core_file)
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_file)
    core_db.init_db(core_file)
    stocks_db.init_alpha_db(alpha_file)

    conn = stocks_db.get_alpha_connection(alpha_file)
    conn.execute(
        "INSERT OR REPLACE INTO stocks (symbol, name, sector, price, composite_score, signal_tier, in_watchlist, is_benchmark) "
        "VALUES (?, ?, ?, ?, ?, ?, 1, 0)",
        ("HBAN", "Huntington Bancshares", "Financials", 14.5, 72.0, "Buy"),
    )
    conn.commit()
    conn.close()

    cconn = core_db.get_connection(core_file)
    core_db.save_core_settings(cconn, {"gemini_api_key": "fake-key-for-test"})
    cconn.close()

    started = threading.Event()
    release = threading.Event()
    call_count = {"n": 0}
    count_lock = threading.Lock()

    def _fake_impl(c, sym, *, eff_lens, cache_key, local_only=False):
        with count_lock:
            call_count["n"] += 1
        started.set()
        release.wait(timeout=5.0)
        return {
            "symbol": sym,
            "verdict": "Buy",
            "conviction": "Medium",
            "lens": eff_lens,
            "executive_summary": "Steady regional bank.",
            "bull_case": ["Solid deposit base"],
            "bear_case": ["NIM pressure"],
            "catalyst_watch": ["Earnings"],
            "entry_timing": "Scale in",
            "conflict_reconciliation": "Broadly aligned.",
            "signal_conflicts": None,
            "model_used": "fake-model",
            "generated_at": "2026-12-24T15:00:00+00:00",
        }

    monkeypatch.setattr(stocks_ai, "_generate_stock_memo_impl", _fake_impl)

    results = []
    errors = []

    def _run_gen():
        c = stocks_db.get_alpha_connection(alpha_file)
        try:
            results.append(stocks_ai.generate_stock_memo(c, "HBAN", force_refresh=True, lens="balanced"))
        except Exception as exc:
            errors.append(exc)
        finally:
            c.close()

    t1 = threading.Thread(target=_run_gen)
    t2 = threading.Thread(target=_run_gen)
    t1.start()
    assert started.wait(timeout=3.0)

    client = TestClient(main.app)
    st_running = client.get("/api/ai/memo/HBAN/status?lens=balanced")
    assert st_running.status_code == 200
    assert st_running.json()["running"] is True
    assert st_running.json()["elapsed_sec"] is not None

    # Other lens stays independent
    st_other = client.get("/api/ai/memo/HBAN/status?lens=tactical_swing")
    assert st_other.status_code == 200
    assert st_other.json()["running"] is False

    # Second concurrent call joins the first instead of firing a duplicate LLM request
    t2.start()
    time.sleep(0.08)
    release.set()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    assert not errors
    assert len(results) == 2
    assert call_count["n"] == 1
    assert results[0]["symbol"] == "HBAN"
    assert results[1]["executive_summary"] == "Steady regional bank."

    st_done = client.get("/api/ai/memo/HBAN/status?lens=balanced")
    assert st_done.status_code == 200
    assert st_done.json()["running"] is False

















