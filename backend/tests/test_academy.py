from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.stocks import academy
from app.core import alpha_lock, database


@pytest.fixture
def academy_client(tmp_path, monkeypatch):
    db_path = tmp_path / "test_academy.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    alpha_lock.reset_alpha_lock_runtime_state()
    database.init_db(db_path)

    conn = database.get_connection(db_path)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO stocks (
                symbol, yahoo_symbol, name, sector, industry, is_benchmark, in_watchlist,
                price, change, change_pct, market_cap, pe_fwd, peg_fwd, price_to_cf,
                eps_growth_fwd, revenue_fwd, ebitda_fwd, debt_to_fcf, total_cash,
                lt_debt_to_cap, beta_24m, short_interest, yield_fwd, payout_ratio,
                rsi_14, sma_20, sma_50, sma_200, rs_vs_spy_3m,
                composite_score, valuation_score, growth_score, health_score, technical_score,
                signal_tier, last_updated
            ) VALUES (
                'AAPL', 'AAPL', 'Apple Inc.', 'Technology', 'Consumer Electronics', 0, 1,
                235.0, 2.5, 0.011, 3500000000000, 18.5, 1.15, 15.0,
                0.15, 0.09, 0.12, 1.4, 65000000000,
                0.35, 1.1, 0.01, 0.005, 0.16,
                54.0, 232.0, 226.0, 210.0, 0.07,
                81.5, 78.0, 82.0, 88.0, 79.0,
                'Strong Buy', ?
            )
            """,
            (now_iso,),
        )
        conn.commit()
    finally:
        conn.close()

    client = TestClient(main.app)
    yield client, db_path
    alpha_lock.reset_alpha_lock_runtime_state()


def test_alpha_academy_guides_reference_lab_ai_and_lock(academy_client, monkeypatch):
    client, _db_path = academy_client

    # 1. Seeded guides + filtering by level, track, and metric_key
    r_all = client.get("/api/stocks/academy/guides")
    assert r_all.status_code == 200, r_all.text
    guides = r_all.json()
    assert len(guides) >= 12
    assert any(g["level"] == "Foundations" for g in guides)
    assert any(g["level"] == "Alpha Mastery" for g in guides)

    r_pe = client.get("/api/stocks/academy/guides", params={"metric_key": "pe_fwd"})
    assert r_pe.status_code == 200
    pe_guides = r_pe.json()
    assert len(pe_guides) >= 1
    assert pe_guides[0]["slug"] == "forward-pe-and-peg"

    # Toggle favorite
    gid = pe_guides[0]["id"]
    r_fav = client.put(f"/api/stocks/academy/guides/{gid}", json={"favorite": True})
    assert r_fav.status_code == 200
    assert r_fav.json()["favorite"] is True

    # Built-in guide cannot be deleted
    assert client.delete(f"/api/stocks/academy/guides/{gid}").status_code == 400

    # 2. Deterministic reference cheat sheets
    r_ref = client.get("/api/stocks/academy/reference")
    assert r_ref.status_code == 200
    ref = r_ref.json()
    assert len(ref["ratio_benchmarks"]) >= 6
    assert any(sf["form"] == "10-K" for sf in ref["sec_forms"])
    assert any("Deep GARP" in sig["name"] for sig in ref["alpha_signals"])

    # 3. Live Ticker Lab (AAPL -> green lights + 4 sections; missing symbol -> 404)
    r_lab = client.get("/api/stocks/academy/ticker-lab/AAPL")
    assert r_lab.status_code == 200, r_lab.text
    lab = r_lab.json()
    assert lab["symbol"] == "AAPL"
    assert len(lab["sections"]) == 4
    assert len(lab["green_lights"]) >= 2
    assert client.get("/api/stocks/academy/ticker-lab/NOPE99").status_code == 404

    # 4. On-demand AI Guide + Walkthrough caching
    ai_calls = []
    monkeypatch.setattr(academy, "_require_gemini_key", lambda conn: "test-key")

    def fake_json_call(api_key, prompt, **kwargs):
        ai_calls.append(prompt)
        if "Respond strictly with JSON" in prompt and "formula" in prompt:
            return {
                "title": "ROIC vs. WACC Spread",
                "summary": "Return on Invested Capital shows whether growth creates real value.",
                "formula": "ROIC = NOPAT / Invested Capital",
                "healthy_range": "ROIC >= 15% and > WACC",
                "steps": [{"title": "Compute NOPAT", "detail": "Start from operating income after cash taxes."}],
                "red_flags": [{"mistake": "Ignoring leased assets", "fix": "Include operating leases in capital."}],
                "keywords": ["roic", "moat"],
            }
        return {
            "headline": f"Apple walkthrough call #{len(ai_calls)}",
            "plain_english_thesis": "Balanced quality compounder trading on reasonable cash flow.",
            "valuation_take": "Forward P/E 18.5x paired with 1.15x PEG fits GARP criteria.",
            "balance_sheet_take": "1.4x Debt/FCF leaves wide financial flexibility.",
            "technical_take": "Trading above both 50-DMA and 200-DMA at healthy RSI 54.",
            "key_questions": ["Verify iPhone mix and services margin trend in 10-Q."],
        }

    monkeypatch.setattr(academy, "call_gemini_json", fake_json_call)

    r_gen_g = client.post(
        "/api/stocks/academy/guides/generate",
        json={"topic": "ROIC vs WACC", "track": "Valuation & Ratios", "level": "Foundations"},
    )
    assert r_gen_g.status_code == 200, r_gen_g.text
    custom = r_gen_g.json()
    assert custom["is_builtin"] is False
    assert "ROIC" in custom["title"]
    assert client.delete(f"/api/stocks/academy/guides/{custom['id']}").status_code == 200

    r_wt1 = client.post("/api/stocks/academy/ticker-lab/AAPL/walkthrough")
    assert r_wt1.status_code == 200, r_wt1.text
    assert r_wt1.json()["cached"] is False
    calls_after_wt1 = len(ai_calls)

    # 2nd call without force returns cached walkthrough
    r_wt2 = client.post("/api/stocks/academy/ticker-lab/AAPL/walkthrough")
    assert r_wt2.status_code == 200
    assert r_wt2.json()["cached"] is True
    assert len(ai_calls) == calls_after_wt1

    # force=true regenerates
    r_wt3 = client.post("/api/stocks/academy/ticker-lab/AAPL/walkthrough?force=true")
    assert r_wt3.status_code == 200
    assert r_wt3.json()["cached"] is False
    assert len(ai_calls) == calls_after_wt1 + 1

    # 5. Alpha Lock blocks LAN client from /api/stocks/academy/*
    assert client.post("/api/alpha-lock/setup", json={"pin": "2468"}).status_code == 200
    lan = TestClient(main.app, client=("192.168.1.99", 50123))
    assert lan.get("/api/stocks/academy/guides").status_code == 423
    assert lan.get("/api/stocks/academy/ticker-lab/AAPL").status_code == 423
