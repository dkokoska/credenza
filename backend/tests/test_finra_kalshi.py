from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import ai as ai_mod
from app.apps.stocks import finra as finra_mod
from app.apps.stocks import macro_engine as me
from app.core import database


@pytest.fixture
def finra_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_finra_kalshi.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with database.get_connection(db_file) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, composite_score, signal_tier, short_interest,
                sma_50, sma_200, rsi_14
            ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("NVDA", "NVDA", "NVIDIA Corp", "Technology", 160.0, 86.0, "Strong Buy", 0.014, 150.0, 130.0, 58.0),
        )
        conn.commit()
    with TestClient(main.app) as client:
        yield client


def test_finra_aggregate_multi_facility_and_regimes():
    raw_rows = [
        # Multi-facility rows for same date should sum cleanly
        {"tradeReportDate": "2026-12-16", "reportingFacilityCode": "NCTRF", "shortParQuantity": 300, "shortExemptParQuantity": 5, "totalParQuantity": 500},
        {"tradeReportDate": "2026-12-16", "reportingFacilityCode": "NQTRF", "shortParQuantity": 200, "shortExemptParQuantity": 5, "totalParQuantity": 500},
        {"tradeReportDate": "2026-12-17", "reportingFacilityCode": "NYTRF", "shortParQuantity": 600, "shortExemptParQuantity": 10, "totalParQuantity": 1000},
        # Invalid zero-volume row skipped
        {"tradeReportDate": "2026-12-18", "reportingFacilityCode": "ADF", "shortParQuantity": 0, "shortExemptParQuantity": 0, "totalParQuantity": 0},
    ]
    daily = finra_mod.aggregate_finra_regsho_rows(raw_rows)
    assert len(daily) == 2
    assert daily[0]["date"] == "2026-12-16"
    assert daily[0]["short_volume"] == 500
    assert daily[0]["short_exempt_volume"] == 10
    assert daily[0]["total_volume"] == 1000
    assert daily[0]["short_ratio_pct"] == 50.0
    assert daily[1]["short_ratio_pct"] == 60.0

    # Build 4 regimes
    def _mk_days(ratios):
        base = datetime(2026, 11, 20)
        return [
            {
                "date": (base + timedelta(days=i)).strftime("%Y-%m-%d"),
                "short_volume": int(r * 1000),
                "short_exempt_volume": 100,
                "total_volume": 100000,
                "short_ratio_pct": r,
                "short_exempt_pct": 0.1,
            }
            for i, r in enumerate(ratios)
        ]

    heavy = finra_mod.build_finra_short_flow_payload("NVDA", _mk_days([48.0] * 10 + [57.0] * 5), yahoo_short_interest=0.014)
    assert heavy["regime"] == "Heavy Short Flow"
    assert heavy["tone"] == "bearish"
    assert heavy["yahoo_short_interest_pct"] == 1.4
    assert heavy["elevated_days_5d"] == 5
    assert heavy["trend_delta_pct"] > 0

    elevated = finra_mod.build_finra_short_flow_payload("NVDA", _mk_days([44.0] * 10 + [50.0] * 5))
    assert elevated["regime"] == "Elevated Short Flow"
    assert elevated["tone"] == "warning"

    balanced = finra_mod.build_finra_short_flow_payload("NVDA", _mk_days([43.0] * 15))
    assert balanced["regime"] == "Balanced Flow"
    assert balanced["tone"] == "neutral"

    light = finra_mod.build_finra_short_flow_payload("NVDA", _mk_days([42.0] * 10 + [35.0] * 5))
    assert light["regime"] == "Light / Covering"
    assert light["tone"] == "bullish"


def test_finra_endpoint_cache_empty_and_no_error_caching(finra_client, monkeypatch):
    orig_fetch = finra_mod.fetch_finra_regsho_daily
    calls = {"n": 0}
    sample_daily = [
        {
            "date": f"2026-12-{10 + i:02d}",
            "short_volume": 580000,
            "short_exempt_volume": 5000,
            "total_volume": 1000000,
            "short_ratio_pct": 58.0,
            "short_exempt_pct": 0.5,
        }
        for i in range(6)
    ]

    def fake_fetch(sym):
        calls["n"] += 1
        return sample_daily

    monkeypatch.setattr(finra_mod, "fetch_finra_regsho_daily", fake_fetch)

    # 1. Cold fetch populates cache
    r1 = finra_client.get("/api/stocks/NVDA/finra-short")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["available"] is True
    assert d1["cached"] is False
    assert d1["regime"] == "Heavy Short Flow"
    assert d1["yahoo_short_interest_pct"] == 1.4
    assert calls["n"] == 1

    # 2. Second fetch hits SQLite cache
    r2 = finra_client.get("/api/stocks/NVDA/finra-short")
    assert r2.status_code == 200
    assert r2.json()["cached"] is True
    assert calls["n"] == 1

    # 3. Force refresh bypasses cache
    r3 = finra_client.get("/api/stocks/NVDA/finra-short?force_refresh=true")
    assert r3.status_code == 200
    assert r3.json()["cached"] is False
    assert calls["n"] == 2

    # 4. Transient error does NOT overwrite valid cache
    def boom(sym):
        raise RuntimeError("FINRA RegSHO returned HTTP 503")

    monkeypatch.setattr(finra_mod, "fetch_finra_regsho_daily", boom)
    r4 = finra_client.get("/api/stocks/NVDA/finra-short?force_refresh=true")
    assert r4.status_code == 200
    d4 = r4.json()
    assert d4["available"] is True
    assert d4["cached"] is True
    assert "503" in (d4["error"] or "")

    # 5. Error for uncached symbol returns status='error' and is NOT cached
    r5 = finra_client.get("/api/stocks/MSFT/finra-short")
    assert r5.status_code == 200
    assert r5.json()["available"] is False
    assert r5.json()["status"] == "error"
    with database.get_connection() as conn:
        assert finra_mod.get_cached_finra_short_flow(conn, "MSFT") is None

    # 6. HTTP 204 returns empty list cleanly
    monkeypatch.setattr(finra_mod, "fetch_finra_regsho_daily", orig_fetch)
    resp_204 = MagicMock()
    resp_204.status_code = 204
    resp_204.text = ""
    monkeypatch.setattr(finra_mod.requests, "post", lambda *a, **kw: resp_204)
    assert finra_mod.fetch_finra_regsho_daily("ZZZZ") == []


def test_signal_conflicts_includes_cached_finra_only_when_present(finra_client):
    # Without cache, Short / Dark-Pool pillar is absent
    with database.get_connection() as conn:
        base = ai_mod.compute_signal_conflicts(conn, "NVDA")
        pillar_names = [p["pillar"] for p in base["pillars"]]
        assert "Short / Dark-Pool" not in pillar_names

        # Seed Heavy Short Flow cache directly
        payload = finra_mod.build_finra_short_flow_payload(
            "NVDA",
            [
                {
                    "date": f"2026-12-{10 + i:02d}",
                    "short_volume": 570000,
                    "short_exempt_volume": 5000,
                    "total_volume": 1000000,
                    "short_ratio_pct": 57.0,
                    "short_exempt_pct": 0.5,
                }
                for i in range(6)
            ],
        )
        finra_mod._save_cache_row(conn, "NVDA", payload)

        with_finra = ai_mod.compute_signal_conflicts(conn, "NVDA")
        pillar_names2 = [p["pillar"] for p in with_finra["pillars"]]
        assert "Short / Dark-Pool" in pillar_names2
        conflict_pairs = {c["pair"] for c in with_finra["conflicts"]}
        assert "Quant vs. Short Flow" in conflict_pairs
        assert "Technicals vs. Short Flow" in conflict_pairs

        # Composite score remains untouched
        row = conn.execute("SELECT composite_score FROM stocks WHERE symbol = 'NVDA'").fetchone()
        assert row["composite_score"] == 86.0


def test_kalshi_v2_mve_exclude_fp_fields_and_nearest_fomc(monkeypatch):
    seen_calls = []

    def fake_get(url, params=None, headers=None, timeout=8):
        seen_calls.append((url, dict(params or {})))
        resp = MagicMock()
        resp.status_code = 200
        series = (params or {}).get("series_ticker")
        if "gamma-api.polymarket.com" in url:
            resp.json.return_value = []
            return resp
        if series == "KXFEDDECISION":
            resp.json.return_value = {
                "markets": [
                    {
                        "ticker": "KXFEDDECISION-28JAN-H0",
                        "title": "Fed maintains rates in Jan 2028?",
                        "yes_sub_title": "Hold 2028",
                        "last_price_dollars": "0.6100",
                        "volume_fp": "5000.00",
                        "volume_24h_fp": "120.00",
                        "open_interest_fp": "2500.00",
                        "close_time": "2028-01-26T19:00:00Z",
                    },
                    {
                        "ticker": "KXFEDDECISION-27JAN-H0",
                        "title": "Fed maintains rates at Jan 2027 meeting?",
                        "yes_sub_title": "Fed maintains rate",
                        "last_price_dollars": "0.6800",
                        "volume_fp": "12400.50",
                        "volume_24h_fp": "410.25",
                        "open_interest_fp": "8900.75",
                        "close_time": "2027-01-27T19:00:00Z",
                    },
                    {
                        "ticker": "KXFEDDECISION-27JAN-C25",
                        "title": "Fed cuts 25bps at Jan 2027 meeting?",
                        "yes_sub_title": "Cut 25bps",
                        "last_price_dollars": "0.2800",
                        "volume_fp": "9800.00",
                        "volume_24h_fp": "310.00",
                        "open_interest_fp": "6100.00",
                        "close_time": "2027-01-27T19:00:00Z",
                    },
                ]
            }
            return resp
        if series == "KXU3":
            resp.json.return_value = {
                "markets": [
                    {
                        "ticker": "KXU3-27JAN-T4.0",
                        "title": "Will the unemployment rate (U-3) be above 4.0%?",
                        "yes_sub_title": "Above 4.0%",
                        "last_price_dollars": "0.4500",
                        "volume_fp": "1835.65",
                        "volume_24h_fp": "95.10",
                        "open_interest_fp": "1223.80",
                        "close_time": "2027-01-08T13:30:00Z",
                    },
                    {
                        "ticker": "KXU3-27JAN-T5.0",
                        "title": "Will the unemployment rate (U-3) be above 5.0%?",
                        "yes_sub_title": "Above 5.0%",
                        "last_price_dollars": "0.0000",
                        "volume_fp": "0.00",
                        "volume_24h_fp": "0.00",
                        "open_interest_fp": "0.00",
                        "close_time": "2027-01-08T13:30:00Z",
                    },
                ]
            }
            return resp
        resp.json.return_value = {"markets": []}
        return resp

    monkeypatch.setattr(me.requests, "get", fake_get)
    odds = me._fetch_prediction_odds()

    kalshi_calls = [p for u, p in seen_calls if "kalshi.com" in u]
    assert len(kalshi_calls) == 7
    for p in kalshi_calls:
        assert p.get("mve_filter") == "exclude"
        assert p.get("limit") == 100

    fomc = [o for o in odds if o["category"] == "FOMC Next"]
    assert len(fomc) == 2
    assert {o["ticker"] for o in fomc} == {"KXFEDDECISION-27JAN-H0", "KXFEDDECISION-27JAN-C25"}
    assert fomc[0]["volume_usd"] == 12400.5
    assert fomc[0]["volume_24h_usd"] == 410.25
    assert fomc[0]["open_interest_usd"] == 8900.75
    assert fomc[0]["subtitle"] == "Fed maintains rate"

    jobs = [o for o in odds if o["category"] == "Jobs (U-3)"]
    assert len(jobs) == 1
    assert jobs[0]["ticker"] == "KXU3-27JAN-T4.0"
    assert jobs[0]["probability_pct"] == 45.0
    assert jobs[0]["open_interest_usd"] == 1223.8
