"""Unit tests for Firecrawl Alexandria client, cache, soft cap, and Alpha intel normalizers."""

from __future__ import annotations

import json
import sqlite3
from unittest.mock import MagicMock

from app.apps.stocks import alexandria_intel
from app.core import alexandria_client
from app.core.agent_toolkits import _exec_stocks_tool


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO core_settings VALUES ('firecrawl_api_key', '\"fc-test-key\"')")
    alexandria_client.init_alexandria_schema(conn)
    return conn


def _mock_resp(status: int, body: dict):
    m = MagicMock()
    m.status_code = status
    m.json.return_value = body
    return m


def test_call_alexandria_caching_and_daily_cap(monkeypatch):
    conn = _make_conn()
    calls = {"n": 0}

    def _fake_post(url, headers=None, json=None, timeout=25):
        calls["n"] += 1
        return _mock_resp(
            200,
            {
                "success": True,
                "data": {
                    "alexandria": [
                        {
                            "provider": "cmegroup-com",
                            "capability": "fomc-rate-probabilities/fedwatch_meetings",
                            "creditsCost": 5,
                            "data": {"hello": "fed"},
                        }
                    ]
                },
            },
        )

    monkeypatch.setattr(alexandria_client.requests, "post", _fake_post)

    # First call hits network and charges 5 cr
    r1 = alexandria_client.call_alexandria(
        conn,
        provider="cmegroup-com",
        capability="fomc-rate-probabilities/fedwatch_meetings",
        cache_key="test:cme",
        ttl_hours=6.0,
        estimated_cost=5,
    )
    assert r1["ok"] is True
    assert r1["cached"] is False
    assert r1["credits_cost"] == 5
    assert r1["budget"]["daily_used"] == 5
    assert calls["n"] == 1

    # Second call served strictly from SQLite cache (0 cr, 0 HTTP)
    r2 = alexandria_client.call_alexandria(
        conn,
        provider="cmegroup-com",
        capability="fomc-rate-probabilities/fedwatch_meetings",
        cache_key="test:cme",
        ttl_hours=6.0,
        estimated_cost=5,
    )
    assert r2["ok"] is True
    assert r2["cached"] is True
    assert r2["credits_cost"] == 0
    assert calls["n"] == 1

    # Exhaust daily soft cap (148 used -> 5 cr call blocked unless allow_over_cap=True)
    today = alexandria_client._today_et()
    conn.execute(
        "UPDATE alexandria_daily_usage SET credits_used = 148 WHERE usage_date_et = ?",
        (today,),
    )
    conn.commit()

    blocked = alexandria_client.call_alexandria(
        conn,
        provider="benzinga",
        capability="news/wiims",
        cache_key="test:wiim",
        force=True,
        estimated_cost=45,
    )
    assert blocked["ok"] is False
    assert blocked["cap_reached"] is True
    assert calls["n"] == 1

    allowed = alexandria_client.call_alexandria(
        conn,
        provider="cmegroup-com",
        capability="fomc-rate-probabilities/fedwatch_meetings",
        cache_key="test:cme2",
        force=True,
        estimated_cost=5,
        allow_over_cap=True,
    )
    assert allowed["ok"] is True
    assert calls["n"] == 2
    conn.close()


def test_normalizers_and_tool_execution(monkeypatch):
    conn = _make_conn()

    # FedWatch normalizer
    fw_raw = {
        "data_as_of": "29 Dec 2026 11:06:16 CT",
        "data_as_of_iso": "2026-12-29T11:06:16-06:00",
        "meetings": [{"index": 0, "label": "27 Jan27", "meeting_date": "2027-01-27", "selected": True}],
        "selected_meeting": {
            "meeting_date": "2027-01-27",
            "contract": "ZQF7",
            "current_target_range_bps": "400-425",
            "probabilities_pct": {"ease": 12.5, "no_change": 87.5, "hike": 0},
            "target_rates": [
                {"range_bps": "125-150", "current": False, "now_pct": None, "one_day_pct": None, "one_week_pct": None, "one_month_pct": None},
                {"range_bps": "400-425", "current": True, "now_pct": 87.5, "one_day_pct": 85.0, "one_week_pct": 80.0, "one_month_pct": 75.0},
            ],
        },
    }
    fw = alexandria_intel._normalize_fedwatch(fw_raw, fetched_at="2026-12-29T17:00:00+00:00")
    assert fw is not None
    assert fw["selected_meeting"]["contract"] == "ZQF7"
    assert len(fw["selected_meeting"]["target_rates"]) == 1
    assert fw["selected_meeting"]["probabilities_pct"]["no_change"] == 87.5

    # Quiver Targets normalizer
    tgt = alexandria_intel._normalize_targets(
        {
            "analyst_count": 3,
            "analysts": [
                {"analyst_name": "A", "firm": "F1", "price_target": 100},
                {"analyst_name": "B", "firm": "F2", "price_target": 200},
                {"analyst_name": "C", "firm": "F3", "price_target": 150},
            ],
        }
    )
    assert tgt["median_target"] == 150.0
    assert tgt["low_target"] == 100.0
    assert tgt["high_target"] == 200.0

    # Benzinga WIIMs & Ratings normalizers (both list and dict shapes)
    wiims = alexandria_intel._normalize_benzinga_wiims([{"id": 1, "title": "Export rules", "url": "https://bz.test"}])
    assert len(wiims["items"]) == 1
    ratings = alexandria_intel._normalize_benzinga_ratings({"ratings": [{"id": 2, "firm": "GS", "rating_current": "Buy", "pt_current": "180"}]})
    assert ratings["items"][0]["pt_current"] == 180.0

    # Tool dispatch via Quant Agent
    monkeypatch.setattr(alexandria_intel, "get_core_connection", lambda: conn)
    monkeypatch.setattr(
        alexandria_client.requests,
        "post",
        lambda *_a, **_kw: _mock_resp(
            200,
            {
                "data": {
                    "alexandria": [
                        {
                            "provider": "quiverquant-com",
                            "capability": "congress-and-insider-trading/congress_trades",
                            "creditsCost": 5,
                            "data": {"matched": 1, "trades": [{"ticker": "NVDA", "politician": "Rep Test", "transaction": "Purchase"}]},
                        }
                    ]
                }
            },
        ),
    )
    out, summary = _exec_stocks_tool(conn, "lookup_alexandria_market_intel", {"kind": "quiver_congress", "symbol": "NVDA"}, {})
    assert "quiver_congress" in summary
    assert out["congress"]["trades"][0]["politician"] == "Rep Test"

    # CNBC fallback skips cleanly during CREDENZA_TESTING=1
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    assert alexandria_intel.fetch_cnbc_quote_fallback(["NVDA"]) == {}
    conn.close()
