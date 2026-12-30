"""Offline unit & API tests for Fundamental Chart Workbench and IPO & Lockup Radar."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import sqlite3
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import pytest

from app.apps.stocks.db import get_alpha_connection, reset_alpha_db_state
from app.apps.stocks.fundamental_charts import (
    INDICATOR_CATALOG,
    delete_saved_fundamental_chart,
    extract_symbol_fundamentals_from_xbrl,
    get_fundamental_chart_data,
    list_saved_fundamental_charts,
    save_fundamental_chart,
)
from app.apps.stocks.ipo_radar import (
    ensure_ipo_cache_table,
    get_ipo_radar_data,
    get_lockup_map,
    parse_filings_html,
    parse_lockups_html,
    parse_recent_ipos_html,
    parse_sec_efts_filings,
    parse_upcoming_html,
)
from app.core import database
from app.main import app


def _sample_xbrl_facts() -> dict:
    """Synthetic two-year SEC EDGAR companyfacts JSON with Q1-Q3 standalone + FY 10-K."""
    return {
        "entityName": "Test Semiconductor Corp",
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            # FY2024
                            {"start": "2024-01-01", "end": "2024-03-31", "val": 100.0, "form": "10-Q", "filed": "2024-05-01"},
                            {"start": "2024-04-01", "end": "2024-06-30", "val": 110.0, "form": "10-Q", "filed": "2024-08-01"},
                            {"start": "2024-07-01", "end": "2024-09-30", "val": 120.0, "form": "10-Q", "filed": "2024-11-01"},
                            {"start": "2024-01-01", "end": "2024-12-31", "val": 470.0, "form": "10-K", "filed": "2025-02-15"},
                            # FY2025 (growth)
                            {"start": "2025-01-01", "end": "2025-03-31", "val": 150.0, "form": "10-Q", "filed": "2025-05-01"},
                            {"start": "2025-04-01", "end": "2025-06-30", "val": 165.0, "form": "10-Q", "filed": "2025-08-01"},
                            {"start": "2025-07-01", "end": "2025-09-30", "val": 180.0, "form": "10-Q", "filed": "2025-11-01"},
                            {"start": "2025-01-01", "end": "2025-12-31", "val": 705.0, "form": "10-K", "filed": "2026-02-15"},
                        ]
                    }
                },
                "GrossProfit": {
                    "units": {
                        "USD": [
                            {"start": "2024-01-01", "end": "2024-12-31", "val": 282.0, "form": "10-K", "filed": "2025-02-15"},
                            {"start": "2025-01-01", "end": "2025-12-31", "val": 493.5, "form": "10-K", "filed": "2026-02-15"},
                            {"start": "2025-01-01", "end": "2025-03-31", "val": 105.0, "form": "10-Q", "filed": "2025-05-01"},
                        ]
                    }
                },
                "NetCashProvidedByUsedInOperatingActivities": {
                    "units": {
                        "USD": [
                            # Reported as YTD 3M / 6M / 9M / FY
                            {"start": "2025-01-01", "end": "2025-03-31", "val": 50.0, "form": "10-Q", "filed": "2025-05-01"},
                            {"start": "2025-01-01", "end": "2025-06-30", "val": 120.0, "form": "10-Q", "filed": "2025-08-01"},
                            {"start": "2025-01-01", "end": "2025-09-30", "val": 200.0, "form": "10-Q", "filed": "2025-11-01"},
                            {"start": "2025-01-01", "end": "2025-12-31", "val": 310.0, "form": "10-K", "filed": "2026-02-15"},
                        ]
                    }
                },
                "PaymentsToAcquirePropertyPlantAndEquipment": {
                    "units": {
                        "USD": [
                            {"start": "2025-01-01", "end": "2025-12-31", "val": 60.0, "form": "10-K", "filed": "2026-02-15"},
                        ]
                    }
                },
                "CashAndCashEquivalentsAtCarryingValue": {
                    "units": {
                        "USD": [
                            {"end": "2024-12-31", "val": 200.0, "form": "10-K", "filed": "2025-02-15"},
                            {"end": "2025-12-31", "val": 350.0, "form": "10-K", "filed": "2026-02-15"},
                        ]
                    }
                },
                "LongTermDebtNoncurrent": {
                    "units": {
                        "USD": [
                            {"end": "2025-12-31", "val": 100.0, "form": "10-K", "filed": "2026-02-15"},
                        ]
                    }
                },
            }
        },
    }


def _use_temp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_alpha.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setenv("ALPHA_DB_PATH", str(db_file))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()
    return db_file


def test_xbrl_extracts_derived_q4_ytd_ttm_margins_and_growth():
    ds = extract_symbol_fundamentals_from_xbrl("TST", _sample_xbrl_facts())
    assert ds["source"] == "sec_xbrl"
    assert ds["name"] == "Test Semiconductor Corp"

    # Annual values & derived FCF / gross margin / YoY growth
    rev_a = {p["period"]: p["value"] for p in ds["annual"]["revenue"]}
    assert rev_a["2024"] == 470.0
    assert rev_a["2025"] == 705.0

    rev_g_a = {p["period"]: p["value"] for p in ds["annual"]["revenue_growth"]}
    assert rev_g_a["2025"] == pytest.approx(50.0, rel=1e-3)

    gm_a = {p["period"]: p["value"] for p in ds["annual"]["gross_margin"]}
    assert gm_a["2024"] == pytest.approx(60.0, rel=1e-3)
    assert gm_a["2025"] == pytest.approx(70.0, rel=1e-3)

    fcf_a = {p["period"]: p["value"] for p in ds["annual"]["free_cashflow"]}
    assert fcf_a["2025"] == pytest.approx(250.0, rel=1e-3)

    net_cash_a = {p["period"]: p["value"] for p in ds["annual"]["net_cash"]}
    assert net_cash_a["2025"] == pytest.approx(250.0, rel=1e-3)

    # Derived Q4 from FY - (Q1+Q2+Q3)
    rev_q = {p["period"]: p["value"] for p in ds["quarterly"]["revenue"]}
    assert rev_q["2024-Q4"] == pytest.approx(140.0, rel=1e-3)
    assert rev_q["2025-Q4"] == pytest.approx(210.0, rel=1e-3)

    # Quarterly YoY growth
    rev_g_q = {p["period"]: p["value"] for p in ds["quarterly"]["revenue_growth"]}
    assert rev_g_q["2025-Q1"] == pytest.approx(50.0, rel=1e-3)
    assert rev_g_q["2025-Q4"] == pytest.approx(50.0, rel=1e-3)

    # YTD differencing for operating cashflow (Q2 = 120-50 = 70, Q3 = 200-120 = 80, Q4 = 310-200 = 110)
    ocf_q = {p["period"]: p["value"] for p in ds["quarterly"]["operating_cashflow"]}
    assert ocf_q["2025-Q2"] == pytest.approx(70.0, rel=1e-3)
    assert ocf_q["2025-Q3"] == pytest.approx(80.0, rel=1e-3)
    assert ocf_q["2025-Q4"] == pytest.approx(110.0, rel=1e-3)

    # TTM rolling 4Q sum
    rev_ttm = {p["period"]: p["value"] for p in ds["ttm"]["revenue"]}
    assert rev_ttm["2024-Q4"] == pytest.approx(470.0, rel=1e-3)
    assert rev_ttm["2025-Q4"] == pytest.approx(705.0, rel=1e-3)


def test_saved_fundamental_charts_crud_and_api(tmp_path, monkeypatch):
    _use_temp_db(tmp_path, monkeypatch)
    conn = get_alpha_connection()
    try:
        # Seed cache for NVDA so endpoint returns populated dataset offline
        ds = extract_symbol_fundamentals_from_xbrl("NVDA", _sample_xbrl_facts())
        from app.apps.stocks.fundamental_charts import _save_cached_symbol, ensure_fundamental_chart_tables
        ensure_fundamental_chart_tables(conn)
        _save_cached_symbol(conn, "NVDA", ds)

        # CRUD directly
        created = save_fundamental_chart(conn, "NVDA Growth", {"symbols": ["NVDA"], "range": "5Y"})
        assert created["name"] == "NVDA Growth"
        assert len(list_saved_fundamental_charts(conn)) == 1
        assert delete_saved_fundamental_chart(conn, created["id"]) is True
        assert list_saved_fundamental_charts(conn) == []
    finally:
        conn.close()

    client = TestClient(app)
    r = client.get("/api/stocks/fundamentals/chart?symbols=NVDA")
    assert r.status_code == 200
    body = r.json()
    assert body["symbols"] == ["NVDA"]
    assert len(body["catalog"]) == len(INDICATOR_CATALOG)
    assert body["datasets"]["NVDA"]["source"] == "sec_xbrl"

    r_post = client.post("/api/stocks/fundamentals/saved", json={"name": "Margins Check", "config": {"symbols": ["NVDA"]}})
    assert r_post.status_code == 200
    cid = r_post.json()["id"]

    r_list = client.get("/api/stocks/fundamentals/saved")
    assert r_list.status_code == 200
    assert any(it["id"] == cid for it in r_list.json()["items"])

    r_del = client.delete(f"/api/stocks/fundamentals/saved/{cid}")
    assert r_del.status_code == 200
    assert r_del.json()["ok"] is True


def test_ipo_html_parsers_and_sec_efts():
    lockups_html = """
    <html><body>
      <h2>This Week</h2>
      <table>
        <thead><tr><th>Symbol</th><th>Company Name</th><th>Lockup Date</th><th>Days Left</th><th>Shares Unlocking</th><th>Unlock Value</th><th>Lockup Trigger</th><th>Filing</th></tr></thead>
        <tbody>
          <tr>
            <td>ITG</td><td>ITG, Inc.</td><td>Dec 28, 2026</td><td>-</td><td>101.72M</td><td>802.56M</td><td>180 days after prospectus</td>
            <td><a href="https://www.sec.gov/Archives/edgar/data/123/abc.htm">sec.gov</a></td>
          </tr>
        </tbody>
      </table>
      <h2>Next Week</h2>
      <table>
        <thead><tr><th>Symbol</th><th>Company Name</th><th>Lockup Date</th><th>Days Left</th><th>Shares Unlocking</th><th>Unlock Value</th><th>Lockup Trigger</th><th>Filing</th></tr></thead>
        <tbody>
          <tr>
            <td>ANT</td><td>Anthropic, PBC</td><td>Jan 5, 2027</td><td>6</td><td>303.00M</td><td>45.90B</td><td>Free from Jan 5, 2027</td>
            <td><a href="https://www.sec.gov/Archives/edgar/data/456/def.htm">sec.gov</a></td>
          </tr>
        </tbody>
      </table>
      <h2>Conditional</h2>
      <table>
        <thead><tr><th>Symbol</th><th>Company Name</th><th>Shares Unlocking</th><th>Unlock Value</th><th>Lockup Trigger</th><th>Filing</th></tr></thead>
        <tbody>
          <tr>
            <td>CND</td><td>Cond Corp</td><td>10M</td><td>150M</td><td>Price target trigger</td><td></td>
          </tr>
        </tbody>
      </table>
    </body></html>
    """
    items = parse_lockups_html(lockups_html, today_utc=datetime(2026, 12, 30, tzinfo=timezone.utc))
    assert len(items) == 3
    by_sym = {i["symbol"]: i for i in items}
    assert by_sym["ITG"]["bucket"] == "this_week"
    assert by_sym["ITG"]["days_left"] == -2
    assert by_sym["ANT"]["bucket"] == "next_week"
    assert by_sym["ANT"]["days_left"] == 6
    assert by_sym["ANT"]["unlock_value_usd"] == pytest.approx(45.9e9)
    assert by_sym["ANT"]["filing_url"].startswith("https://www.sec.gov/")
    assert by_sym["CND"]["bucket"] == "conditional"

    recent_html = """
    <table>
      <thead><tr><th>IPO Date</th><th>Symbol</th><th>Company Name</th><th>IPO Price</th><th>Current</th><th>Return</th></tr></thead>
      <tbody>
        <tr><td>Nov 18, 2026</td><td>CSQR</td><td>Csquare, Inc.</td><td>$22.00</td><td>$16.75</td><td>-23.86%</td></tr>
        <tr><td>Oct 09, 2026</td><td>JMKE</td><td>Jersey Mike's</td><td>$18.00</td><td>$24.15</td><td>+34.17%</td></tr>
      </tbody>
    </table>
    """
    recent = parse_recent_ipos_html(recent_html)
    assert len(recent) == 2
    assert recent[0]["symbol"] == "CSQR"
    assert recent[0]["return_pct"] == -23.86
    assert recent[1]["return_pct"] == 34.17

    upcoming = parse_upcoming_html(
        "<table><thead><tr><th>Date</th><th>Symbol</th><th>Company Name</th><th>Price Range</th></tr></thead>"
        "<tbody><tr><td>Jan 15, 2027</td><td>NEWC</td><td>New Co</td><td>$12-$14</td></tr></tbody></table>"
    )
    assert len(upcoming) == 1 and upcoming[0]["symbol"] == "NEWC"

    filings = parse_filings_html(
        "<table><thead><tr><th>Filing Date</th><th>Symbol</th><th>Company Name</th><th>Price Range</th><th>Shares Offered</th></tr></thead>"
        "<tbody><tr><td>Dec 20, 2026</td><td>-</td><td>Stealth AI Inc.</td><td>$15-$18</td><td>10M</td></tr></tbody></table>"
    )
    assert len(filings) == 1 and filings[0]["symbol"] == "TBD"

    efts = parse_sec_efts_filings({
        "hits": {
            "hits": [{
                "_source": {
                    "display_names": ["Acme Bio Corp  (CIK 0001234567)"],
                    "form": "S-1",
                    "file_date": "2026-12-22",
                    "ciks": ["0001234567"],
                    "adsh": "0001234567-26-000001",
                }
            }]
        }
    })
    assert len(efts) == 1
    assert efts[0]["company_name"] == "Acme Bio Corp"
    assert efts[0]["filing_url"] == "https://www.sec.gov/Archives/edgar/data/1234567/000123456726000001/"


def test_ipo_radar_endpoints_and_lockup_map(tmp_path, monkeypatch):
    _use_temp_db(tmp_path, monkeypatch)
    conn = get_alpha_connection()
    try:
        ensure_ipo_cache_table(conn)
        payload = {
            "year": 2026,
            "lockups": [
                {"symbol": "ANT", "company_name": "Anthropic", "bucket": "next_week", "lockup_date": "Jan 5, 2027", "days_left": 6, "shares_unlocking": "303M", "unlock_value": "45.9B", "unlock_value_usd": 45.9e9, "lockup_trigger": "Free", "filing_url": None},
                {"symbol": "ANT", "company_name": "Anthropic", "bucket": "after_next_week", "lockup_date": "Jan 19, 2027", "days_left": 20, "shares_unlocking": "354M", "unlock_value": "53.6B", "unlock_value_usd": 53.6e9, "lockup_trigger": "Free", "filing_url": None},
                {"symbol": "OLD", "company_name": "Old Co", "bucket": "expired", "lockup_date": "Dec 1, 2026", "days_left": -29, "shares_unlocking": "1M", "unlock_value": "10M", "unlock_value_usd": 10e6, "lockup_trigger": "180d", "filing_url": None},
            ],
            "recent_ipos": [
                {"symbol": "CSQR", "company_name": "Csquare", "ipo_price": 22.0, "current_price": 16.5, "return_pct": -25.0},
            ],
            "upcoming_ipos": [],
            "filings": [],
            "sources": {"lockups": "stockanalysis", "recent_ipos": "stockanalysis", "upcoming_ipos": "empty", "filings": "none"},
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        conn.execute(
            "INSERT INTO alpha_ipo_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("ipo_radar_v1", json.dumps(payload), datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()

        lmap = get_lockup_map(conn)
        assert "ANT" in lmap and lmap["ANT"]["days_left"] == 6
        assert "OLD" not in lmap
    finally:
        conn.close()

    client = TestClient(app)
    r = client.get("/api/markets/ipos")
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["upcoming_lockups_count"] == 2
    assert body["summary"]["lockups_7d_count"] == 1
    assert body["summary"]["recent_pullbacks_count"] == 1

    r2 = client.get("/api/markets/ipos/lockups-by-symbol")
    assert r2.status_code == 200
    assert r2.json()["lockups"]["ANT"]["days_left"] == 6
