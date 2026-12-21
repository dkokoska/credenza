from datetime import datetime, timedelta, timezone
import json

from fastapi.testclient import TestClient

from app.apps.stocks import ai as stocks_ai
from app.apps.stocks import news as stocks_news
from app.apps.stocks import signal_backtest
from app.core import database
from app.main import app


def _make_bars(start_date: str, prices: list[tuple[float, float, float, float]]):
    dt = datetime.strptime(start_date, "%Y-%m-%d")
    bars = []
    for i, (o, h, l, c) in enumerate(prices):
        d = (dt + timedelta(days=i)).strftime("%Y-%m-%d")
        bars.append({"date": d, "open": o, "high": h, "low": l, "close": c})
    return bars


def test_evaluate_signal_path_gap_down_target_and_short_alpha():
    # Gap-down below stop fills at open (85.0), not stop_loss (92.0)
    gap_bars = _make_bars(
        "2026-11-02",
        [
            (99.0, 101.0, 98.0, 100.0),
            (85.0, 88.0, 84.0, 86.0),
            (87.0, 89.0, 86.0, 88.0),
        ],
    )
    spy_flat = _make_bars("2026-11-01", [(500, 501, 499, 500)] + [(500, 501, 499, 500)] * 4)
    res_gap = signal_backtest.evaluate_signal_path(
        entry_price=100.0,
        direction="long",
        stop_loss=92.0,
        target_price=120.0,
        forward_bars=gap_bars,
        spy_bars=spy_flat,
        signal_date="2026-11-01",
    )
    assert res_gap["path_outcome"] == "stop_hit"
    assert res_gap["exit_price"] == 85.0
    assert res_gap["path_return_pct"] == -15.0

    # Target hit + multi-horizon SPY alpha on a 30-bar upward drift
    up_bars = _make_bars(
        "2026-11-02",
        [(100 + i, 102 + i, 99 + i, 101 + i) for i in range(31)],
    )
    spy_up = _make_bars(
        "2026-11-01",
        [(500, 501, 499, 500)] + [(500 + i * 0.5, 501 + i * 0.5, 499 + i * 0.5, 500 + i * 0.5) for i in range(1, 32)],
    )
    res_tgt = signal_backtest.evaluate_signal_path(
        entry_price=100.0,
        direction="long",
        stop_loss=92.0,
        target_price=115.0,
        forward_bars=up_bars,
        spy_bars=spy_up,
        signal_date="2026-11-01",
    )
    assert res_tgt["path_outcome"] == "target_hit"
    assert res_tgt["exit_price"] == 115.0
    assert res_tgt["ret_5d_pct"] == 5.0
    assert res_tgt["ret_14d_pct"] == 14.0
    assert res_tgt["ret_30d_pct"] == 30.0
    assert res_tgt["alpha_14d_pct"] > 0

    # Short / Avoid call profits when stock falls more than SPY
    down_bars = _make_bars(
        "2026-11-02",
        [(100 - i, 101 - i, 99 - i, 99 - i) for i in range(15)],
    )
    spy_down = _make_bars(
        "2026-11-01",
        [(500, 501, 499, 500)] + [(500 - i * 0.5, 501 - i * 0.5, 499 - i * 0.5, 500 - i * 0.5) for i in range(1, 16)],
    )
    res_short = signal_backtest.evaluate_signal_path(
        entry_price=100.0,
        direction="short",
        stop_loss=108.0,
        target_price=80.0,
        forward_bars=down_bars,
        spy_bars=spy_down,
        signal_date="2026-11-01",
    )
    assert res_short["ret_14d_pct"] > 0
    assert res_short["alpha_14d_pct"] > 0


def test_signal_backtest_backfill_and_api(monkeypatch):
    database.init_db()
    conn = database.get_connection()
    try:
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, price, composite_score, signal_tier, model_base_target, in_watchlist, is_benchmark, last_updated) "
            "VALUES ('NVDA', 'NVDA', 'NVIDIA', 'Technology', 120.0, 86.0, 'Strong Buy', 150.0, 1, 0, ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.execute(
            "INSERT INTO score_history (symbol, date, composite_score, price, signal_tier, model_base_target) "
            "VALUES ('NVDA', '2026-11-01', 85.0, 100.0, 'Strong Buy', 125.0)"
        )
        conn.execute(
            "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?)",
            (
                "memo:NVDA",
                json.dumps(
                    {
                        "symbol": "NVDA",
                        "verdict": "Strong Buy",
                        "conviction": "High",
                        "executive_summary": "Strong AI demand.",
                        "generated_at": "2026-11-02T12:00:00+00:00",
                    }
                ),
                "gemini-test",
                "2026-11-02T12:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    ohlc = {
        "NVDA": _make_bars("2026-11-02", [(101 + i, 103 + i, 100 + i, 102 + i) for i in range(20)]),
        "SPY": _make_bars("2026-11-01", [(500, 501, 499, 500)] + [(500, 502, 499, 501)] * 20),
    }
    monkeypatch.setattr(signal_backtest, "_fetch_forward_ohlc_map", lambda syms, min_d: ohlc)

    client = TestClient(app)
    r = client.post("/api/prebuy/signal-backtest/run")
    assert r.status_code == 200
    body = r.json()
    assert body["total_signals"] >= 2
    assert body["win_rate_14d_pct"] == 100.0
    sources = {x["label"] for x in body["by_source"]}
    assert "stock_memo" in sources
    assert "quant_history" in sources

    # Filtering by source updates KPIs and signal list
    r_filt = client.get("/api/prebuy/signal-backtest?source=stock_memo")
    assert r_filt.status_code == 200
    assert all(s["source"] == "stock_memo" for s in r_filt.json()["signals"])


def test_signal_conflicts_and_memo_lenses(monkeypatch):
    database.init_db()
    conn = database.get_connection()
    try:
        database.save_core_settings(conn, {"gemini_api_key": "fake-key"})
        conn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, price, sma_50, sma_200, rsi_14, composite_score, signal_tier, model_base_target, in_watchlist, is_benchmark, last_updated) "
            "VALUES ('ACME', 'ACME', 'Acme Corp', 'Technology', 80.0, 95.0, 105.0, 32.0, 82.0, 'Strong Buy', 110.0, 1, 0, ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.execute(
            "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?)",
            (
                "memo:ACME",
                json.dumps(
                    {
                        "symbol": "ACME",
                        "verdict": "Avoid",
                        "conviction": "Medium",
                        "executive_summary": "Cautious baseline memo.",
                        "bull_case": [],
                        "bear_case": [],
                        "catalyst_watch": [],
                        "entry_timing": "",
                        "model_used": "gemini-test",
                        "generated_at": "2026-12-01T12:00:00+00:00",
                    }
                ),
                "gemini-test",
                "2026-12-01T12:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    client = TestClient(app)
    r_conf = client.get("/api/ai/conflicts/ACME")
    assert r_conf.status_code == 200
    conf = r_conf.json()
    assert conf["alignment"] == "Conflicted"
    pairs = {c["pair"] for c in conf["conflicts"]}
    assert "Valuation vs. Technicals" in pairs
    assert "Quant vs. AI Memo" in pairs

    # Mock network helpers + Gemini call for tactical_swing lens memo
    captured_prompts = []

    monkeypatch.setattr(stocks_ai, "fetch_stock_catalysts", lambda y: {})
    monkeypatch.setattr(stocks_ai, "fetch_chart_series", lambda y, period="1Y": {})
    monkeypatch.setattr(stocks_ai, "get_markets_overview", lambda force_refresh=False: {})
    monkeypatch.setattr(stocks_ai, "fetch_extended_quotes", lambda syms, force_refresh=False: {})
    monkeypatch.setattr(stocks_ai, "get_wsj_news_for_stock", lambda *a, **kw: [])

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45):
        captured_prompts.append(prompt)
        return {
            "verdict": "Hold / Watch",
            "conviction": "Medium",
            "executive_summary": "Swing lens waits for reclaim of 50D SMA.",
            "bull_case": ["Deep value upside."],
            "bear_case": ["Below 50D and 200D SMA."],
            "catalyst_watch": ["Earnings ahead."],
            "entry_timing": "Wait for stabilization.",
            "conflict_reconciliation": "Technicals dominate under Tactical Swing lens.",
        }

    monkeypatch.setattr(stocks_ai, "call_gemini_json", fake_gemini)

    r_lens = client.post("/api/ai/memo/ACME", json={"lens": "tactical_swing", "force_refresh": True})
    assert r_lens.status_code == 200
    memo = r_lens.json()
    assert memo["lens"] == "tactical_swing"
    assert memo["conflict_reconciliation"] == "Technicals dominate under Tactical Swing lens."
    assert "Tactical Swing" in captured_prompts[0]
    assert "date_unknown=true" in captured_prompts[0]

    # Balanced cache remains separate from tactical_swing cache
    r_bal = client.get("/api/ai/memo/ACME?lens=balanced")
    assert r_bal.status_code == 200
    assert r_bal.json()["verdict"] == "Avoid"

    # Tactical swing memo logged into signal_ledger
    conn = database.get_connection()
    try:
        row = conn.execute(
            "SELECT source, action, lens FROM signal_ledger WHERE symbol = 'ACME' AND lens = 'tactical_swing'"
        ).fetchone()
        assert row is not None
        assert row["source"] == "stock_memo"
        assert row["action"] == "Hold / Watch"
    finally:
        conn.close()


def test_news_relevance_tiering_and_date_guardrail(monkeypatch):
    fake_feed = {
        "articles": [
            {
                "title": "Fed Holds Rates Steady Ahead of Payroll Report",
                "link": "https://example.com/fed",
                "summary": "Central bank signals patience on inflation.",
                "published_at": "2026-12-20T12:00:00+00:00",
                "category": "Economy",
                "publisher": "Fed",
                "tickers": [],
            },
            {
                "title": "Semiconductor Foundry Capex Climbs on AI Demand",
                "link": "https://example.com/semi",
                "summary": "Chip equipment orders rise globally.",
                "published_at": "2026-12-20T14:00:00+00:00",
                "category": "Tech",
                "publisher": "WSJ",
                "tickers": [],
            },
            {
                "title": "NVDA Unveils Next-Gen Data Center Rack",
                "link": "https://example.com/nvda",
                "summary": "NVIDIA expands GPU interconnect bandwidth.",
                "published_at": None,  # undated guardrail test
                "category": "Catalysts",
                "publisher": "Seeking Alpha",
                "tickers": ["NVDA"],
            },
        ],
        "categories": ["Economy", "Tech", "Catalysts"],
        "sources": ["Fed", "WSJ", "Seeking Alpha"],
        "updated_at": "2026-12-21T12:00:00+00:00",
    }

    for art in fake_feed["articles"]:
        stocks_news.classify_article_relevance(art, {"Technology"})

    assert fake_feed["articles"][0]["relevance_tier"] == "macro"
    assert fake_feed["articles"][1]["relevance_tier"] == "sector"
    assert fake_feed["articles"][2]["relevance_tier"] == "direct"
    assert fake_feed["articles"][2]["date_unknown"] is True

    monkeypatch.setattr(stocks_news, "get_wsj_news", lambda conn=None, force_refresh=False: fake_feed)
    ranked = stocks_news.get_wsj_news_for_stock("NVDA", name="NVIDIA", sector="Technology", limit=6)
    assert len(ranked) == 2  # macro dropped because direct news exists
    assert ranked[0]["relevance_tier"] == "direct"
    assert ranked[0]["date_unknown"] is True
    assert "do not cite" in ranked[0]["date_warning"].lower()
    assert ranked[1]["relevance_tier"] == "sector"
