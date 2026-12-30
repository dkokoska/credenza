"""Offline tests for Quiver Supercharge: 13F options skew, Top-Fund annotations, Congress Tape & Cluster Buys, zero-credit summaries/badges, and book refresh preview."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.apps.stocks import alexandria_intel
from app.core import alexandria_client
from app.main import app


def _make_core_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO core_settings VALUES ('firecrawl_api_key', '\"fc-test\"')")
    alexandria_client.init_alexandria_schema(conn)
    return conn


def _make_alpha_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE portfolio_holdings (symbol TEXT, shares REAL)")
    conn.execute("CREATE TABLE prebuy_items (symbol TEXT)")
    conn.execute("CREATE TABLE stocks (symbol TEXT, is_benchmark INTEGER)")
    conn.execute("INSERT INTO portfolio_holdings VALUES ('NVDA', 10)")
    conn.execute("INSERT INTO prebuy_items VALUES ('AAPL')")
    conn.execute("INSERT INTO stocks VALUES ('NVDA', 0), ('AAPL', 0), ('MSFT', 0)")
    conn.commit()
    return conn


def test_institutions_option_holders_and_top_fund_ranking():
    lb_map = alexandria_intel._build_leaderboard_map(
        {
            "funds": [
                {"rank": 1, "fund": "Bridgewater Associates, LP", "estimated_return_pct": 24.5},
                {"rank": 4, "fund": "Citadel Advisors LLC", "estimated_return_pct": 19.2},
            ]
        }
    )
    raw = {
        "holders": [
            {"fund": "Citadel Advisors LLC", "shares": 1000000, "change_shares": 250000, "value_usd": 1e8, "report_period": "2026-09-30", "new_position": False},
            {"fund": "Passive Index Fund", "shares": 500000, "change_shares": -10000, "value_usd": 5e7, "report_period": "2026-09-30", "new_position": False},
        ],
        "option_holders": [
            {"fund": "NOMURA HOLDINGS INC", "option_type": "Call", "shares": 3000000, "change_shares": 1200000, "report_period": "2026-09-30"},
            {"fund": "SUSQUEHANNA", "option_type": "Put", "shares": 1000000, "change_shares": -200000, "report_period": "2026-09-30"},
        ],
    }
    norm = alexandria_intel._normalize_institutions(raw, leaderboard_map=lb_map)
    assert norm is not None
    assert norm["holders"][0]["top_fund_rank"] == 4
    assert norm["holders"][0]["top_fund_est_return_pct"] == 19.2
    assert norm["holders"][1]["top_fund_rank"] is None
    assert len(norm["option_holders"]) == 2
    assert norm["call_shares"] == 3000000.0
    assert norm["put_shares"] == 1000000.0
    assert norm["call_put_ratio"] == pytest.approx(3.0)
    assert norm["options_sentiment"] == "Bullish"


def test_congress_tape_cluster_buys_and_badges_and_preview():
    core = _make_core_conn()
    alpha = _make_alpha_conn()
    now_iso = datetime.now(timezone.utc).isoformat()
    old_iso = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()

    # Seed market-wide congress tape with bipartisan cluster buy on NVDA (held)
    tape_payload = {
        "trades": [
            {"trade_id": "t1", "ticker": "NVDA", "politician": "Rep Alpha", "party": "D", "chamber": "House", "transaction": "Purchase", "amount_range": "$50k-$100k", "traded_date": "2026-12-20", "filed_date": "2026-12-28"},
            {"trade_id": "t2", "ticker": "NVDA", "politician": "Sen Beta", "party": "R", "chamber": "Senate", "transaction": "Purchase", "amount_range": "$15k-$50k", "traded_date": "2026-12-21", "filed_date": "2026-12-27"},
            {"trade_id": "t3", "ticker": "AAPL", "politician": "Rep Gamma", "party": "R", "chamber": "House", "transaction": "Sale", "amount_range": "$15k-$50k", "traded_date": "2026-12-19", "filed_date": "2026-12-26"},
        ]
    }
    core.execute(
        "INSERT INTO alexandria_cache VALUES (?, ?, ?, ?, ?, ?)",
        ("quiver:congress:market_tape", "quiverquant-com", "congress_trades", json.dumps(tape_payload), 5, now_iso),
    )
    # Seed fresh 13F for NVDA (5 days old, still fresh under 7d TTL!)
    inst_5d = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    inst_payload = {
        "holders": [{"fund": "Citadel Advisors LLC", "shares": 100, "change_shares": 25}],
        "option_holders": [{"fund": "Nomura", "option_type": "Call", "shares": 500000}, {"fund": "X", "option_type": "Put", "shares": 100000}],
    }
    core.execute(
        "INSERT INTO alexandria_cache VALUES (?, ?, ?, ?, ?, ?)",
        ("quiver:institutions:NVDA", "quiverquant-com", "stock_institutional_holders", json.dumps(inst_payload), 5, inst_5d),
    )
    # Seed stale targets for NVDA (10 days old)
    core.execute(
        "INSERT INTO alexandria_cache VALUES (?, ?, ?, ?, ?, ?)",
        ("quiver:targets:NVDA", "quiverquant-com", "stock_analyst_targets", json.dumps({"analyst_count": 2, "analysts": [{"price_target": 180, "prior_price_target": 160}, {"price_target": 190, "prior_price_target": 175}]}), 5, old_iso),
    )
    core.commit()

    tape = alexandria_intel.get_congress_tape(core_conn=core, alpha_conn=alpha, cache_only=True)
    assert tape["ok"] is True
    assert tape["summary"]["held_hits"] == 2
    assert tape["summary"]["staged_hits"] == 1
    assert len(tape["cluster_buys"]) == 1
    cb = tape["cluster_buys"][0]
    assert cb["symbol"] == "NVDA"
    assert cb["bipartisan"] is True
    assert cb["count"] == 2

    # 0-credit summary (includes market tape congress + 13F options + targets)
    summary = alexandria_intel.get_cached_quiver_summary("NVDA", core_conn=core)
    assert summary is not None
    assert summary["targets"]["raises"] == 2
    assert summary["institutions"]["options_sentiment"] == "Bullish"
    assert summary["congress"]["buys"] == 2

    # 0-credit badges map
    badges = alexandria_intel.get_cached_quiver_badges_map(core_conn=core)
    assert "NVDA" in badges
    assert badges["NVDA"]["congress_buys"] == 2
    assert badges["NVDA"]["options_sentiment"] == "Bullish"
    assert "AAPL" in badges and badges["AAPL"]["congress_sells"] == 1

    # Preview respects 7d TTL on institutions (NVDA 13F 5d old = FRESH, not counted!)
    prev = alexandria_intel.preview_book_quiver_refresh(alpha, core_conn=core)
    assert prev["symbols_count"] == 2  # AAPL + NVDA
    assert prev["by_section"]["institutions"] == 1  # only AAPL missing; NVDA fresh!
    assert prev["by_section"]["targets"] == 2  # both stale/missing
    assert prev["by_section"]["congress"] == 2  # per-ticker congress missing
    assert prev["estimated_credits"] == prev["calls_needed"] * 5

    core.close()
    alpha.close()


def test_quiver_supercharge_api_routes(monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    client = TestClient(app)

    r1 = client.get("/api/markets/congress-tape?cache_only=true")
    assert r1.status_code == 200
    assert "trades" in r1.json() and "cluster_buys" in r1.json()

    r2 = client.get("/api/markets/institution-leaderboard?cache_only=true")
    assert r2.status_code == 200
    assert "funds" in r2.json()

    r3 = client.get("/api/stocks/alt-data/badges")
    assert r3.status_code == 200
    assert "badges" in r3.json()

    r4 = client.get("/api/stocks/alt-data/book-preview")
    assert r4.status_code == 200
    assert "estimated_credits" in r4.json()
