from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import market_data, markets
from app.core import database


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_extended_hours.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    market_data.clear_extended_quote_cache()
    return TestClient(main.app)


def _seed_stock(
    symbol: str,
    name: str,
    price: float,
    change: float = 1.0,
    change_pct: float = 0.01,
):
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, change, change_pct, composite_score, signal_tier,
                data_source, last_updated
            ) VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?, ?, 80.0, 'Buy', 'test_seed', ?)
            """,
            (symbol, symbol, name, price, change, change_pct, now_iso),
        )
        conn.commit()


def test_compute_opening_tape_regimes_and_session():
    # Risk-Off Open during pre-market ET (08:30 ET = 13:30 UTC in Jan/EST)
    pre_utc = datetime(2026, 1, 15, 13, 30, tzinfo=timezone.utc)
    futures_down = [
        {"symbol": "ES=F", "price": 5900.0, "change_pct": -0.011},
        {"symbol": "NQ=F", "price": 20500.0, "change_pct": -0.015},
        {"symbol": "YM=F", "price": 43000.0, "change_pct": -0.008},
        {"symbol": "RTY=F", "price": 2200.0, "change_pct": -0.012},
    ]
    tape = markets.compute_opening_tape(
        futures=futures_down,
        europe=[{"symbol": "^GDAXI", "change_pct": -0.007}],
        asia=[{"symbol": "^N225", "change_pct": -0.009}],
        indices=[{"symbol": "^VIX", "price": 21.5, "change_pct": 0.085}],
        fx_rates=[{"symbol": "DX-Y.NYB", "price": 107.2, "change_pct": 0.004}],
        commodities=[{"symbol": "CL=F", "price": 75.0, "change_pct": 0.012}],
        now_utc=pre_utc,
    )
    assert tape["regime"] == "Risk-Off Open"
    assert tape["tone"] == "bearish"
    assert tape["session"] == "premarket"
    assert tape["lead_index"] == "Tech lagging"
    assert tape["avg_futures_pct"] < -0.010
    assert len(tape["drivers"]) >= 2

    # Risk-On Open during overnight futures (20:30 ET = 01:30 UTC next day in Jan/EST)
    ovn_utc = datetime(2026, 1, 16, 1, 30, tzinfo=timezone.utc)
    futures_up = [
        {"symbol": "ES=F", "price": 6050.0, "change_pct": 0.0105},
        {"symbol": "NQ=F", "price": 21400.0, "change_pct": 0.014},
        {"symbol": "YM=F", "price": 43800.0, "change_pct": 0.007},
        {"symbol": "RTY=F", "price": 2290.0, "change_pct": 0.011},
    ]
    tape_up = markets.compute_opening_tape(
        futures=futures_up,
        europe=[{"symbol": "^GDAXI", "change_pct": 0.006}],
        asia=[],
        indices=[{"symbol": "^VIX", "price": 14.8, "change_pct": -0.05}],
        fx_rates=[],
        commodities=[],
        now_utc=ovn_utc,
    )
    assert tape_up["regime"] == "Risk-On Open"
    assert tape_up["tone"] == "bullish"
    assert tape_up["session"] == "overnight"
    assert tape_up["avg_futures_pct"] >= 0.010


def test_fetch_extended_quotes_and_cache(monkeypatch, isolated_client):
    calls = {"count": 0}

    def fake_ticker(sym: str):
        calls["count"] += 1
        if sym == "SPY":
            info = {
                "marketState": "PRE",
                "regularMarketPrice": 600.0,
                "regularMarketPreviousClose": 598.0,
                "regularMarketChangePercent": 0.3344,
                "preMarketPrice": 594.0,
                "preMarketChange": -6.0,
                "preMarketChangePercent": -1.0,  # Yahoo uses percentage points
            }
        elif sym == "AAPL":
            info = {
                "marketState": "POST",
                "regularMarketPrice": 200.0,
                "regularMarketPreviousClose": 199.0,
                "regularMarketChangePercent": 0.5025,
                "postMarketPrice": 204.0,
                "postMarketChange": 4.0,
                "postMarketChangePercent": 2.0,
            }
        else:
            info = {
                "marketState": "REGULAR",
                "regularMarketPrice": 100.0,
            }
        return SimpleNamespace(info=info)

    monkeypatch.setattr(market_data.yf, "Ticker", fake_ticker)

    first = market_data.fetch_extended_quotes(["SPY", "AAPL"])
    assert calls["count"] == 2
    assert first["SPY"]["ext_session"] == "pre"
    assert first["SPY"]["ext_price"] == pytest.approx(594.0)
    assert first["SPY"]["ext_change"] == pytest.approx(-6.0)
    assert first["SPY"]["ext_change_pct"] == pytest.approx(-0.01)

    assert first["AAPL"]["ext_session"] == "post"
    assert first["AAPL"]["ext_price"] == pytest.approx(204.0)
    assert first["AAPL"]["ext_change_pct"] == pytest.approx(0.02)

    # Cached read should not invoke yfinance again
    second = market_data.fetch_extended_quotes(["SPY", "AAPL"])
    assert calls["count"] == 2
    assert second["SPY"]["ext_price"] == pytest.approx(594.0)

    # HTTP endpoint with force_refresh triggers fresh fetch
    resp = isolated_client.get("/api/markets/extended-quotes?symbols=SPY&force_refresh=true")
    assert resp.status_code == 200
    payload = resp.json()
    assert calls["count"] == 3
    assert payload["quotes"]["SPY"]["ext_price"] == pytest.approx(594.0)


def test_portfolio_extended_hours_enrichment(monkeypatch, isolated_client):
    _seed_stock("NVDA", "NVIDIA Corp.", price=130.0, change=2.0, change_pct=0.0156)
    res = isolated_client.post(
        "/api/portfolio/holdings",
        json={"symbol": "NVDA", "shares": 10, "avg_cost": 120.0},
    )
    assert res.status_code == 200

    def fake_fetch(symbols, force_refresh=False):
        return {
            "NVDA": {
                "symbol": "NVDA",
                "market_state": "PRE",
                "regular_price": 130.0,
                "regular_change_pct": 0.0156,
                "ext_session": "pre",
                "ext_price": 126.5,
                "ext_change": -3.5,
                "ext_change_pct": -3.5 / 130.0,
            }
        }

    monkeypatch.setattr("app.apps.stocks.portfolio.fetch_extended_quotes", fake_fetch)

    # Fast path leaves extended fields empty
    fast = isolated_client.get("/api/portfolio").json()
    assert fast["extended_session"] is None
    assert fast["holdings"][0]["ext_price"] is None

    # Extended path computes unrealized ext P&L delta cleanly
    ext = isolated_client.get("/api/portfolio?include_extended=true").json()
    assert ext["extended_session"] == "pre"
    assert ext["extended_quote_count"] == 1
    assert ext["extended_pnl"] == pytest.approx(-35.0)
    assert ext["extended_pnl_pct"] == pytest.approx(-35.0 / 1300.0, abs=1e-5)
    h = ext["holdings"][0]
    assert h["ext_session"] == "pre"
    assert h["ext_price"] == pytest.approx(126.5)
    assert h["ext_pnl"] == pytest.approx(-35.0)


def test_prebuy_extended_hours_buy_zone(monkeypatch, isolated_client):
    # Regular price 205 is ABOVE target_entry 200 (not in regular buy zone)
    _seed_stock("AAPL", "Apple Inc.", price=205.0)
    stage = isolated_client.post(
        "/api/prebuy",
        json={"symbol": "AAPL", "stage": "ready", "target_entry": 200.0},
    )
    assert stage.status_code == 200

    def fake_fetch(symbols, force_refresh=False):
        # Pre-market drops to 195 -> crosses into pre-market buy zone (-2.5% vs entry)
        return {
            "AAPL": {
                "symbol": "AAPL",
                "market_state": "PRE",
                "regular_price": 205.0,
                "regular_change_pct": 0.0,
                "ext_session": "pre",
                "ext_price": 195.0,
                "ext_change": -10.0,
                "ext_change_pct": -10.0 / 205.0,
            }
        }

    monkeypatch.setattr("app.apps.stocks.prebuy.fetch_extended_quotes", fake_fetch)

    pb = isolated_client.get("/api/prebuy?include_extended=true").json()
    assert pb["extended_session"] == "pre"
    assert pb["extended_in_buy_zone_count"] == 1
    item = pb["items"][0]
    assert item["in_buy_zone"] is False
    assert item["ext_in_buy_zone"] is True
    assert item["ext_price"] == pytest.approx(195.0)
    assert item["ext_pct_to_entry"] == pytest.approx(-2.5)



def test_advisors_receive_opening_tape_and_extended_quotes(monkeypatch, isolated_client):
    from app.apps.stocks import ai as ai_mod, endgame as endgame_mod, portfolio as portfolio_mod, prebuy as prebuy_mod, schema as stock_schema
    from app.core import agent_toolkits

    _seed_stock("NVDA", "NVIDIA Corp.", price=130.0, change=2.0, change_pct=0.0156)
    _seed_stock("AAPL", "Apple Inc.", price=205.0, change=0.0, change_pct=0.0)

    # Seed portfolio holding & prebuy item + Gemini API key
    assert isolated_client.put("/api/portfolio/cash", json={"cash": 5000.0}).status_code == 200
    assert (
        isolated_client.post(
            "/api/portfolio/holdings",
            json={"symbol": "NVDA", "shares": 10, "avg_cost": 120.0},
        ).status_code
        == 200
    )
    assert (
        isolated_client.post(
            "/api/prebuy",
            json={"symbol": "AAPL", "stage": "ready", "target_entry": 200.0},
        ).status_code
        == 200
    )
    with database.get_connection() as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})

    fake_overview = {
        "futures": [
            {"symbol": "ES=F", "display_symbol": "ES=F", "name": "S&P 500 Futures", "price": 5900.0, "change_pct": -0.011},
            {"symbol": "NQ=F", "display_symbol": "NQ=F", "name": "Nasdaq 100 Futures", "price": 20500.0, "change_pct": -0.015},
        ],
        "indices": [{"symbol": "^VIX", "price": 22.0, "change_pct": 0.08}],
        "europe": [],
        "asia": [],
        "fx_rates": [],
        "commodities": [],
        "sentiment": {"score": 38, "sentiment": "Fear"},
        "opening_tape": {
            "session": "premarket",
            "session_label": "Pre-Market (23×5)",
            "regime": "Risk-Off Open",
            "tone": "bearish",
            "headline": "US equity futures pointing lower (-1.28% wtd) ahead of the cash open with tech lagging.",
            "avg_futures_pct": -0.0128,
            "es_change_pct": -0.011,
            "nq_change_pct": -0.015,
            "lead_index": "Tech lagging",
            "drivers": ["ES -1.10% · NQ -1.50%", "VIX 22.0 (elevated)"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    }

    def fake_ext(symbols, force_refresh=False):
        out = {}
        for s in symbols:
            su = str(s).upper()
            if su == "NVDA":
                out["NVDA"] = {
                    "symbol": "NVDA",
                    "market_state": "PRE",
                    "regular_price": 130.0,
                    "regular_change_pct": 0.0156,
                    "ext_session": "pre",
                    "ext_price": 126.5,
                    "ext_change": -3.5,
                    "ext_change_pct": -3.5 / 130.0,
                }
            elif su == "AAPL":
                out["AAPL"] = {
                    "symbol": "AAPL",
                    "market_state": "PRE",
                    "regular_price": 205.0,
                    "regular_change_pct": 0.0,
                    "ext_session": "pre",
                    "ext_price": 195.0,
                    "ext_change": -10.0,
                    "ext_change_pct": -10.0 / 205.0,
                }
        return out

    for mod in (markets, ai_mod, portfolio_mod, prebuy_mod, agent_toolkits):
        if hasattr(mod, "get_markets_overview"):
            monkeypatch.setattr(mod, "get_markets_overview", lambda force_refresh=False: fake_overview)
    for mod in (market_data, ai_mod, portfolio_mod, prebuy_mod):
        if hasattr(mod, "fetch_extended_quotes"):
            monkeypatch.setattr(mod, "fetch_extended_quotes", fake_ext)

    monkeypatch.setattr(ai_mod, "get_wsj_news", lambda conn=None, force_refresh=False: {"articles": []})
    monkeypatch.setattr(ai_mod, "get_wsj_news_for_stock", lambda sym, name=None, conn=None, limit=5: [])
    monkeypatch.setattr(ai_mod, "fetch_stock_catalysts", lambda ysym: {"news": [], "analyst_targets": None})
    monkeypatch.setattr(ai_mod, "fetch_chart_series", lambda ysym, period="1Y": {"technical_overview": {}})

    prompts = {}

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        pl = prompt.lower()
        if "morning briefing" in pl:
            prompts["brief"] = prompt
            return {
                "headline": "Futures weak pre-market",
                "regime": "Risk-Off",
                "macro_summary": "Risk-Off Open led by NQ futures.",
                "key_themes": ["Futures pressure"],
                "watchlist_highlights": ["NVDA active"],
                "risks_to_watch": ["Gap down open"],
                "featured_tickers": ["NVDA"],
            }
        if "investment memo for nvda" in pl:
            prompts["memo"] = prompt
            return {
                "verdict": "Buy",
                "conviction": "High",
                "executive_summary": "Solid setup.",
                "bull_case": ["Growth"],
                "bear_case": ["Pre-market dip"],
                "catalyst_watch": ["Earnings"],
                "entry_timing": "Pre-market pullback offers entry.",
            }
        if "pre-buy watch queue" in pl:
            prompts["prebuy"] = prompt
            return {
                "headline": "AAPL hits pre-market buy zone",
                "summary": "Futures point to Risk-Off Open.",
                "ranked_picks": [
                    {
                        "rank": 1,
                        "symbol": "AAPL",
                        "action": "Starter Position",
                        "suggested_allocation": 2000,
                        "rationale": "Pre-market price enters target zone.",
                        "risk_flag": "Risk-Off Open",
                    }
                ],
                "portfolio_fit_notes": ["Preserves cash."],
                "cash_plan": "Deploy starter tranche.",
            }
        if "live portfolio" in pl:
            prompts["portfolio"] = prompt
            return {
                "grade": "B+",
                "summary": "Pre-market pressure on NVDA.",
                "risks": ["Tech concentration"],
                "trim_candidates": ["None"],
                "add_ideas": ["AAPL on dip"],
                "action_tickers": ["NVDA", "AAPL"],
            }
        if "certified financial planner" in pl:
            prompts["endgame"] = prompt
            return {
                "grade": "A-",
                "readiness_verdict": "On Track",
                "summary": "Plan holds steady.",
                "strengths": ["Funded buffer"],
                "risks": ["Near-term volatility"],
                "action_plan": ["Keep cash buffer"],
            }
        prompts["copilot"] = prompt
        return {
            "answer": "Futures show Risk-Off Open with NVDA at $126.50 pre-market.",
            "tickers": ["NVDA"],
            "follow_ups": ["Check pre-buy zone"],
        }

    def fake_local(conn, prompt, temperature=0.2, timeout=75):
        prompts["local_digest"] = prompt
        return {
            "headline": "Risk-Off Open keeps NVDA in focus",
            "ticker_signals": [
                {
                    "symbol": "NVDA",
                    "stance": "Bullish",
                    "catalyst": "Watchlist leader",
                    "risk_flag": "Pre-market futures weak",
                    "summary": "Monitor support.",
                }
            ],
            "top_action_items": ["Stage entries carefully"],
        }, "local:qwen-test"

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(ai_mod, "call_local_loaded_json", fake_local)
    monkeypatch.setattr(portfolio_mod, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(prebuy_mod, "call_gemini_json", fake_gemini)
    monkeypatch.setattr(endgame_mod, "call_gemini_json", fake_gemini)

    with database.get_connection() as conn:
        ai_mod.generate_morning_brief(conn, force_refresh=True)
        ai_mod.generate_stock_memo(conn, "NVDA", force_refresh=True)
        ai_mod.ask_copilot(conn, "How is NVDA looking pre-market?", active_symbol="NVDA")
        ai_mod.generate_local_watchlist_digest(conn, force_refresh=True)
        portfolio_mod.generate_portfolio_review(conn, force_refresh=True)
        prebuy_mod.generate_prebuy_ranker(conn, force_refresh=True)
        endgame_mod.generate_endgame_review(conn, force_refresh=True)

    assert "Risk-Off Open" in prompts["brief"]
    assert "ES=F" in prompts["brief"] and "opening_tape" in prompts["brief"]

    assert "opening_tape" in prompts["memo"] and "extended_hours_quote" in prompts["memo"]
    assert "126.5" in prompts["memo"]

    assert "Opening Tape & 23x5 Futures" in prompts["copilot"]
    assert "Risk-Off Open" in prompts["copilot"]
    assert "126.5" in prompts["copilot"]

    assert "Risk-Off Open" in prompts["local_digest"]
    assert "Opening Tape (23x5 Futures)" in prompts["local_digest"]

    assert "Risk-Off Open" in prompts["portfolio"]
    assert "opening_tape" in prompts["portfolio"]
    assert "extended_hours_snapshot" in prompts["portfolio"]
    assert "-35.0" in prompts["portfolio"]

    assert "Risk-Off Open" in prompts["prebuy"]
    assert "opening_tape" in prompts["prebuy"]
    assert '"ext_in_buy_zone": true' in prompts["prebuy"]

    assert "market_opening_tape" in prompts["endgame"]
    assert "Risk-Off Open" in prompts["endgame"]


def test_stocks_agent_toolkit_includes_extended_and_opening_tape(monkeypatch, isolated_client):
    from app.core import agent_toolkits

    _seed_stock("AAPL", "Apple Inc.", price=205.0)
    assert (
        isolated_client.post(
            "/api/portfolio/holdings",
            json={"symbol": "AAPL", "shares": 5, "avg_cost": 190.0},
        ).status_code
        == 200
    )
    assert (
        isolated_client.post(
            "/api/prebuy",
            json={"symbol": "AAPL", "stage": "ready", "target_entry": 200.0},
        ).status_code
        == 200
    )

    monkeypatch.setattr(
        "app.apps.stocks.portfolio.fetch_extended_quotes",
        lambda symbols, force_refresh=False: {
            "AAPL": {
                "symbol": "AAPL",
                "market_state": "PRE",
                "regular_price": 205.0,
                "regular_change_pct": 0.0,
                "ext_session": "pre",
                "ext_price": 198.0,
                "ext_change": -7.0,
                "ext_change_pct": -7.0 / 205.0,
            }
        },
    )
    monkeypatch.setattr(
        "app.apps.stocks.prebuy.fetch_extended_quotes",
        lambda symbols, force_refresh=False: {
            "AAPL": {
                "symbol": "AAPL",
                "market_state": "PRE",
                "regular_price": 205.0,
                "regular_change_pct": 0.0,
                "ext_session": "pre",
                "ext_price": 198.0,
                "ext_change": -7.0,
                "ext_change_pct": -7.0 / 205.0,
            }
        },
    )
    monkeypatch.setattr(
        agent_toolkits,
        "get_markets_overview",
        lambda force_refresh=False: {
            "futures": [{"symbol": "ES=F", "display_symbol": "ES=F", "price": 5950.0, "change_pct": -0.005}],
            "opening_tape": {"session": "premarket", "regime": "Soft Open", "tone": "bearish"},
            "sentiment": {"score": 45, "sentiment": "Fear"},
        },
    )

    with database.get_connection() as conn:
        cards = {}
        port_res, _ = agent_toolkits._exec_stocks_tool(conn, "get_portfolio_and_prebuy", {}, cards)
        assert port_res["portfolio"]["extended_session"] == "pre"
        assert port_res["portfolio"]["extended_pnl"] == pytest.approx(-35.0)
        assert port_res["prebuy"]["extended_in_buy_zone_count"] == 1
        assert port_res["prebuy"]["items"][0]["ext_in_buy_zone"] is True

        pulse_res, _ = agent_toolkits._exec_stocks_tool(
            conn,
            "get_insider_and_market_pulse",
            {"include_markets": True, "include_insiders": False},
            cards,
        )
        assert pulse_res["markets"]["opening_tape"]["regime"] == "Soft Open"
        assert pulse_res["markets"]["futures"][0]["symbol"] == "ES=F"


def test_trailing_nan_daily_bar_repairs_holdings_and_prevents_rollback(monkeypatch, isolated_client):
    import pandas as pd

    with database.get_connection() as conn:
        for sym, px, chg in (("CF", 107.03, -8.54), ("WST", 50.0, 1.2)):
            conn.execute(
                """
                INSERT OR REPLACE INTO stocks (
                    symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                    price, change, change_pct, composite_score, signal_tier,
                    data_source, last_updated
                ) VALUES (?, ?, ?, 'Basic Materials', 0, 1, ?, ?, ?, 78.0, 'Buy', 'yahoo_live', '2026-12-11T21:00:00+00:00')
                """,
                (sym, sym, sym, px, chg, chg / px),
            )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at) "
            "VALUES ('CF', 200.0, 110.80, '', '2026-12-11T17:24:00+00:00', '2026-12-11T17:24:00+00:00')"
        )
        conn.commit()

    idx = pd.to_datetime(["2026-12-09", "2026-12-10", "2026-12-11"])
    cf_raw = pd.DataFrame(
        {
            "Open": [116.78, 117.15, float("nan")],
            "High": [119.46, 117.36, float("nan")],
            "Low": [116.56, 114.42, float("nan")],
            "Close": [117.16, 115.57, float("nan")],
            "Volume": [1000.0, 1200.0, float("nan")],
        },
        index=idx,
    )
    wst_raw = pd.DataFrame(
        {
            "Open": [54.0, 55.0, float("nan")],
            "High": [55.0, 56.0, float("nan")],
            "Low": [53.0, 54.0, float("nan")],
            "Close": [54.5, 55.0, float("nan")],
            "Volume": [500.0, 600.0, float("nan")],
        },
        index=idx,
    )

    monkeypatch.setattr(
        market_data,
        "_download_chunk_frames",
        lambda targets, period, chunk_size=180: {
            "CF": market_data._clean_download_frame(cf_raw),
            "WST": market_data._clean_download_frame(wst_raw),
        },
    )
    monkeypatch.setattr(
        market_data,
        "fetch_extended_quotes",
        lambda symbols, force_refresh=False: {
            "CF": {
                "symbol": "CF",
                "market_state": "POSTPOST",
                "regular_market_date": "2026-12-11",
                "regular_price": 107.03,
                "regular_prev_close": 115.57,
                "regular_change": -8.54,
                "regular_change_pct": -8.54 / 115.57,
            }
        },
    )

    with database.get_connection() as conn:
        market_data._apply_5d_price_frames(conn, [("CF", "CF"), ("WST", "WST")])
        cf_row = conn.execute("SELECT price, change FROM stocks WHERE symbol = 'CF'").fetchone()
        wst_row = conn.execute("SELECT price FROM stocks WHERE symbol = 'WST'").fetchone()
        assert cf_row["price"] == pytest.approx(107.03)
        assert cf_row["change"] == pytest.approx(-8.54)
        assert wst_row["price"] == pytest.approx(50.0)


def test_portfolio_extended_quotes_override_stale_db_regular_price(monkeypatch, isolated_client):
    _seed_stock("CF", "CF Industries", price=115.57, change=-1.59, change_pct=-1.59 / 117.16)
    with database.get_connection() as conn:
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, created_at, updated_at) "
            "VALUES ('CF', 200.0, 110.80, '', '2026-12-11T17:24:00+00:00', '2026-12-11T17:24:00+00:00')"
        )
        conn.execute(
            "INSERT INTO portfolio_transactions (symbol, action, shares_delta, price, cash_delta, notes, created_at) "
            "VALUES ('CF', 'PROMOTE', 200.0, 110.80, -22160.0, 'test promote', '2026-12-11T17:24:00+00:00')"
        )
        conn.commit()

    monkeypatch.setattr(
        "app.apps.stocks.portfolio.fetch_extended_quotes",
        lambda symbols, force_refresh=False: {
            "CF": {
                "symbol": "CF",
                "market_state": "POSTPOST",
                "regular_market_date": "2026-12-11",
                "regular_price": 107.03,
                "regular_prev_close": 115.57,
                "regular_change": -8.54,
                "regular_change_pct": -0.073895,
                "ext_session": "post",
                "ext_price": 107.55,
                "ext_change": 0.52,
                "ext_change_pct": 0.52 / 107.03,
            }
        },
    )

    ext = isolated_client.get("/api/portfolio?include_extended=true").json()
    h = ext["holdings"][0]
    assert h["price"] == pytest.approx(107.03)
    assert h["market_value"] == pytest.approx(21406.0)
    assert h["total_pnl"] == pytest.approx(-754.0)
    assert h["day_pnl"] == pytest.approx(-754.0)


def test_record_portfolio_snapshot_uses_eastern_trading_date(monkeypatch, isolated_client):
    from app.apps.stocks import portfolio

    _seed_stock("NVDA", "NVIDIA Corp.", price=130.0, change=2.0, change_pct=0.0156)
    isolated_client.put("/api/portfolio/cash", json={"cash": 5000.0})
    monkeypatch.setattr(
        portfolio,
        "_now_utc",
        lambda: datetime(2026, 12, 12, 1, 30, tzinfo=timezone.utc),  # 2026-12-11 20:30 EST
    )
    with database.get_connection() as conn:
        snap = portfolio.record_portfolio_snapshot(conn, commit=True)
        assert snap is not None
        assert snap["date"] == "2026-12-11"
        row = conn.execute("SELECT date FROM portfolio_snapshots WHERE date = '2026-12-11'").fetchone()
        assert row is not None

