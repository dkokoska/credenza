"""Offline unit tests for the AI Private Credit Monitor engine and API route."""

import sqlite3
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.apps.stocks import ai_credit
from app.apps.stocks.routers import markets as markets_router


def _make_memory_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def test_parse_edgar_efts_hits_dedup_and_url():
    payload = {
        "hits": {
            "total": {"value": 143, "relation": "eq"},
            "hits": [
                {
                    "_id": "0001193125-26-347347:ck0002052153-20260630.htm",
                    "_source": {
                        "file_date": "2026-08-13",
                        "form": "10-Q",
                        "display_names": ["Apollo Origination II (UL) Capital Trust  (CIK 0002052153)"],
                        "ciks": ["0002052153"],
                    },
                },
                {
                    "_id": "0001193125-26-455668:ck0002052153-20260930.htm",
                    "_source": {
                        "file_date": "2026-11-10",
                        "form": "10-Q",
                        "display_names": ["Apollo Origination II (UL) Capital Trust  (CIK 0002052153)"],
                        "ciks": ["0002052153"],
                    },
                },
                {
                    "_id": "0001193125-26-455665:none-20260930.htm",
                    "_source": {
                        "file_date": "2026-11-10",
                        "form": "10-Q",
                        "display_names": ["Apollo Origination II (Levered) Capital Trust  (CIK 0002052152)"],
                        "ciks": ["0002052152"],
                    },
                },
            ],
        }
    }
    parsed = ai_credit.parse_edgar_efts_hits(payload, "Databricks", "arr_software")
    assert parsed["borrower"] == "Databricks"
    assert parsed["bucket"] == "arr_software"
    assert parsed["total_filings"] == 143
    assert parsed["distinct_funds"] == 2
    assert parsed["latest_file_date"] == "2026-11-10"
    assert len(parsed["recent_filings"]) == 2
    # Freshest filing for CIK 2052153 should be kept
    apollo_ul = next(f for f in parsed["recent_filings"] if f["cik"] == "0002052153")
    assert apollo_ul["file_date"] == "2026-11-10"
    assert apollo_ul["url"] == "https://www.sec.gov/Archives/edgar/data/2052153/000119312526455668/ck0002052153-20260930.htm"


def test_parse_edgar_efts_fallback_url():
    payload = {
        "hits": {
            "total": 1,
            "hits": [
                {
                    "_id": "no-colon-id",
                    "_source": {
                        "file_date": "2026-09-01",
                        "form": "10-K",
                        "display_names": ["Sample BDC (CIK 0001234567)"],
                        "ciks": ["0001234567"],
                    },
                }
            ],
        }
    }
    parsed = ai_credit.parse_edgar_efts_hits(payload, "TestCo", "gpu_neocloud")
    assert parsed["total_filings"] == 1
    assert "browse-edgar" in parsed["recent_filings"][0]["url"]
    assert "0001234567" in parsed["recent_filings"][0]["url"]


def test_enrich_deals_and_rollups():
    deals, vol, lenders = ai_credit.enrich_deals_and_rollups(
        ai_credit.AI_CREDIT_DEALS,
        sofr_pct=4.20,
        quote_map={"BX": {"ret_3m_pct": 5.5}, "OWL": {"ret_3m_pct": -1.2}},
    )
    assert len(deals) == len(ai_credit.AI_CREDIT_DEALS) == 16
    dbx = next(d for d in deals if d["id"] == "databricks-2025-package")
    assert dbx["est_all_in_yield_pct"] == 8.70  # 4.20 + 4.50
    assert vol["deal_count"] == 16
    assert vol["total_tracked_b"] > 100.0
    assert round(sum(b["share_pct"] for b in vol["buckets"]), 0) == 100.0
    bx_row = next(r for r in lenders if r["name"] == "Blackstone")
    assert bx_row["ticker"] == "BX"
    assert bx_row["ret_3m_pct"] == 5.5
    assert bx_row["deal_count"] >= 4


def test_scoring_all_three_regimes():
    # Abundant Fuel
    bull = ai_credit.score_and_classify_ai_credit(
        fred={
            "SOFR": {"latest_value": 2.8, "latest_date": "2026-12-30"},
            "BAMLH0A0HYM2": {"latest_value": 2.7, "delta_3m": -0.3, "latest_date": "2026-12-30"},
            "BAMLC0A4CBBB": {"latest_value": 0.95, "latest_date": "2026-12-30"},
            "DRTSCILM": {"latest_value": -8.0, "latest_date": "2026-10-01"},
        },
        baskets={
            "lenders": {"ret_3m_median_pct": 12.0, "vs_spy_3m_pp": 9.0},
            "bdcs": {"ret_3m_median_pct": 9.0, "vs_spy_3m_pp": 6.0, "median_price_to_nav": 1.03, "median_div_yield_pct": 9.2},
            "borrowers": {"ret_3m_median_pct": 18.0, "drawdown_52w_median_pct": -12.0},
        },
        edgar_filings=[{"borrower": "Databricks", "total_filings": 260}],
        deals=[{"status": "Performing"}, {"status": "Performing"}],
    )
    assert bull["regime"] == "Abundant Fuel"
    assert bull["tone"] == "bullish"
    assert bull["composite_score"] >= 62.0

    # Selective / Bifurcated
    mid = ai_credit.score_and_classify_ai_credit(
        fred={
            "SOFR": {"latest_value": 4.2, "latest_date": "2026-12-30"},
            "BAMLH0A0HYM2": {"latest_value": 4.1, "delta_3m": 0.2, "latest_date": "2026-12-30"},
            "BAMLC0A4CBBB": {"latest_value": 1.4, "latest_date": "2026-12-30"},
            "DRTSCILM": {"latest_value": 10.0, "latest_date": "2026-10-01"},
        },
        baskets={
            "lenders": {"ret_3m_median_pct": 1.0, "vs_spy_3m_pp": -2.0},
            "bdcs": {"ret_3m_median_pct": -1.0, "vs_spy_3m_pp": -4.0, "median_price_to_nav": 0.91, "median_div_yield_pct": 10.1},
            "borrowers": {"ret_3m_median_pct": -3.0, "drawdown_52w_median_pct": -28.0},
        },
        edgar_filings=[{"borrower": "Databricks", "total_filings": 120}],
        deals=[{"status": "Performing"}, {"status": "Watch / Stress"}, {"status": "Performing"}, {"status": "Performing"}],
    )
    assert mid["regime"] == "Selective / Bifurcated"
    assert mid["tone"] == "neutral"
    assert 42.0 <= mid["composite_score"] < 62.0

    # Credit Treadmill Stress
    bear = ai_credit.score_and_classify_ai_credit(
        fred={
            "SOFR": {"latest_value": 5.8, "latest_date": "2026-12-30"},
            "BAMLH0A0HYM2": {"latest_value": 6.4, "delta_3m": 1.5, "latest_date": "2026-12-30"},
            "BAMLC0A4CBBB": {"latest_value": 2.2, "latest_date": "2026-12-30"},
            "DRTSCILM": {"latest_value": 34.0, "latest_date": "2026-10-01"},
        },
        baskets={
            "lenders": {"ret_3m_median_pct": -18.0, "vs_spy_3m_pp": -16.0},
            "bdcs": {"ret_3m_median_pct": -16.0, "vs_spy_3m_pp": -14.0, "median_price_to_nav": 0.79, "median_div_yield_pct": 13.5},
            "borrowers": {"ret_3m_median_pct": -26.0, "drawdown_52w_median_pct": -54.0},
        },
        edgar_filings=[{"borrower": "Databricks", "total_filings": 10}],
        deals=[{"status": "Watch / Stress"}, {"status": "Watch / Stress"}],
    )
    assert bear["regime"] == "Credit Treadmill Stress"
    assert bear["tone"] == "bearish"
    assert bear["composite_score"] < 42.0


def test_cache_round_trip_and_ai_summary():
    conn = _make_memory_db()
    assert ai_credit.get_cached_ai_credit(conn) is None

    fake_fred = {
        "SOFR": {"id": "SOFR", "label": "SOFR", "unit": "%", "freq": "daily", "latest_date": "2026-12-30", "latest_value": 4.2, "history": []},
        "BAMLH0A0HYM2": {"id": "BAMLH0A0HYM2", "label": "HY OAS", "unit": "%", "freq": "daily", "latest_date": "2026-12-30", "latest_value": 3.56, "history": []},
    }
    fake_baskets = {
        "benchmarks": {"spy_ret_3m_pct": 3.0, "hyg_ret_3m_pct": 1.0},
        "lenders": {"tickers": [], "ret_3m_median_pct": 4.0, "vs_spy_3m_pp": 1.0},
        "bdcs": {"tickers": [], "ret_3m_median_pct": -1.0, "vs_spy_3m_pp": -4.0, "median_price_to_nav": 0.95, "median_div_yield_pct": 9.8},
        "borrowers": {"tickers": [], "ret_3m_median_pct": -2.0, "drawdown_52w_median_pct": -22.0},
        "quote_map": {},
    }
    fake_edgar = [{"borrower": "Databricks", "bucket": "arr_software", "total_filings": 143, "distinct_funds": 3, "latest_file_date": "2026-11-10", "recent_filings": []}]
    fake_marks = [{"borrower": "Databricks", "bucket": "arr_software", "fund_name": "HPS", "form": "10-Q", "file_date": "2026-11-13", "filing_url": "https://www.sec.gov/x.htm", "instrument": "Term Loan", "spread_label": "SOFR + 4.50%", "interest_rate_pct": 8.19, "maturity": "1/5/2032", "par_k": 137478.0, "cost_k": 136897.0, "fair_value_k": 136995.0, "mark_to_par_cents": 99.6, "mark_vs_cost_cents": 100.1, "mark_status": "Healthy", "pik": False}]
    fake_marks_summary = {"count": 1, "median_mark_to_par_cents": 99.6, "pik_count": 0, "below_97_count": 0, "total_fair_value_m": 137.0}
    fake_wire = [{"id": "abc123", "title": "CoreWeave secures $4.3B credit facility", "source": "Reuters", "published_date": "2026-12-15", "url": "https://news.google.com/", "amount_badge": "$4.3B", "bucket": "gpu_neocloud", "tag": "Deal / Facility"}]

    with (
        patch.object(ai_credit, "_fetch_fred_credit_series", return_value=fake_fred),
        patch.object(ai_credit, "_fetch_market_baskets", return_value=fake_baskets),
        patch.object(ai_credit, "_fetch_edgar_ai_credit_filings", return_value=fake_edgar),
        patch.object(ai_credit, "_fetch_bdc_soi_marks", return_value=(fake_marks, fake_marks_summary)),
        patch.object(ai_credit, "_fetch_ai_credit_deal_wire", return_value=fake_wire),
    ):
        snap = ai_credit.get_ai_credit(conn, force_refresh=True)

    cached = ai_credit.get_cached_ai_credit(conn)
    assert cached is not None
    assert cached["volume_summary"]["deal_count"] == 16
    assert cached["generated_at"] == snap["generated_at"]
    assert cached["bdc_marks_summary"]["median_mark_to_par_cents"] == 99.6
    assert len(cached["deal_wire"]) == 1

    summary = ai_credit.summarize_ai_credit_for_ai(cached)
    assert summary is not None
    assert summary["sofr_pct"] == 4.2
    assert summary["hy_oas_pct"] == 3.56
    assert summary["deal_count"] == 16
    assert summary["bdc_marks_count"] == 1
    assert summary["bdc_marks_median_cents"] == 99.6
    assert summary["deal_wire_count"] == 1


def test_extract_soi_marks_from_html_real_layouts_and_guards():
    html_sample = """
    <table>
      <tr><td>Databricks, Inc.</td><td>(8)</td><td>Term Loan</td><td>8.58 %</td><td>SOFR</td><td>4.50 %</td><td>8/14/2026</td><td>1/5/2032</td><td>68,305</td><td>68,634</td><td>68,362</td></tr>
      <tr><td>Databricks Inc (4)(6)(7)</td><td>1/3/2031</td><td>30,597</td><td>(153)</td><td>(108)</td></tr>
      <tr><td>Total Databricks, Inc.</td><td>68,305</td><td>68,634</td><td>68,362</td></tr>
      <tr><td>Databricks, Inc.</td><td>Equity investment</td><td>10,000</td><td>10,000</td><td>12,000</td></tr>
      <tr><td>xAI Corp</td><td>(4)(6)</td><td>Term Loan PIK</td><td>11.12 %</td><td>SOFR</td><td>7.25 %</td><td>6/20/2025</td><td>6/30/2030</td><td>49,750</td><td>48,002</td><td>45,000</td></tr>
      <tr><td>First Advantage Holdings, LLC</td><td>SOFR +</td><td>2.75 %</td><td>6.82 %</td><td>7/24/2025</td><td>10/31/2031</td><td>5,084</td><td>5,100</td><td>5,092</td></tr>
      <tr><td>CoreWeave - Delayed Draw Term Loan</td><td>(6)</td><td>S + 6.00 %</td><td>0.00 %</td><td>9.87 %</td><td>8/26/2030</td><td>34,994</td><td>34,587</td><td>34,994</td><td>1.07</td></tr>
    </table>
    """
    dbx = ai_credit.extract_soi_marks_from_html(
        html_sample, "Databricks", ai_credit.EDGAR_BORROWER_REGEX["Databricks"],
        "Diameter Credit Co", "10-Q", "2026-11-13", "https://www.sec.gov/dbx.htm", "arr_software"
    )
    assert len(dbx) == 1  # unfunded, total, and equity rows skipped
    assert dbx[0]["spread_label"] == "SOFR + 4.50%"
    assert dbx[0]["interest_rate_pct"] == 8.58
    assert dbx[0]["maturity"] == "1/5/2032"
    assert dbx[0]["mark_to_par_cents"] == 100.1
    assert dbx[0]["pik"] is False

    xai = ai_credit.extract_soi_marks_from_html(
        html_sample, "xAI", ai_credit.EDGAR_BORROWER_REGEX["xAI"],
        "Diameter Credit Co", "10-Q", "2026-11-13", "https://www.sec.gov/dbx.htm", "gpu_neocloud"
    )
    assert len(xai) == 1
    assert xai[0]["pik"] is True
    assert xai[0]["mark_to_par_cents"] == 90.5
    assert xai[0]["mark_status"] == "Distressed"

    vantage = ai_credit.extract_soi_marks_from_html(
        html_sample, "Vantage Data Centers", ai_credit.EDGAR_BORROWER_REGEX["Vantage Data Centers"],
        "BCRED", "10-Q", "2026-11-12", "https://www.sec.gov/bcred.htm", "dc_infra_jv"
    )
    assert vantage == []  # First Advantage must NOT match Vantage Data

    crwv = ai_credit.extract_soi_marks_from_html(
        html_sample, "CoreWeave", ai_credit.EDGAR_BORROWER_REGEX["CoreWeave"],
        "MSD Investment Corp.", "10-Q", "2026-11-16", "https://www.sec.gov/msd.htm", "gpu_neocloud"
    )
    assert len(crwv) == 1
    assert crwv[0]["spread_label"] == "SOFR + 6.00%"
    assert crwv[0]["instrument"] == "DDTL"
    assert crwv[0]["mark_to_par_cents"] == 100.0


def test_parse_deal_wire_rss():
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>CoreWeave secures further $4.3 billion credit facility for GPU purchases - Data Center Dynamics</title>
        <link>https://news.google.com/rss/articles/1</link>
        <pubDate>Tue, 15 Dec 2026 12:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Blue Owl Sells $400 Million CMBS on Amazon-Leased Data Center - Bloomberg.com</title>
        <link>https://news.google.com/rss/articles/2</link>
        <pubDate>Thu, 03 Dec 2026 10:00:00 GMT</pubDate>
      </item>
      <item>
        <title>AI debt selloff exposes growing divide - Yahoo Finance</title>
        <link>https://news.google.com/rss/articles/3</link>
        <pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    items = ai_credit.parse_deal_wire_rss(rss)
    assert len(items) == 3
    assert items[0]["amount_badge"] == "$4.3B"
    assert items[0]["bucket"] == "gpu_neocloud"
    assert items[0]["tag"] == "Deal / Facility"
    assert items[0]["source"] == "Data Center Dynamics"
    assert items[0]["published_date"] == "2026-12-15"
    assert items[1]["amount_badge"] == "$400M"
    assert items[1]["tag"] == "CMBS / ABS"
    assert items[2]["tag"] == "Stress / Risk"


def test_parse_xbrl_mini_financials_filters_ytd_and_computes_margin():
    facts = {
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            # 9-month YTD row (must be ignored!)
                            {"start": "2026-01-01", "end": "2026-09-30", "val": 9_500_000_000, "form": "10-Q", "filed": "2026-11-10"},
                            # Single-quarter Q3 2026
                            {"start": "2026-07-01", "end": "2026-09-30", "val": 3_661_000_000, "form": "10-Q", "filed": "2026-11-10"},
                            # Single-quarter Q2 2026
                            {"start": "2026-04-01", "end": "2026-06-30", "val": 3_100_000_000, "form": "10-Q", "filed": "2026-08-10"},
                        ]
                    }
                },
                "OperatingIncomeLoss": {
                    "units": {
                        "USD": [
                            {"start": "2026-07-01", "end": "2026-09-30", "val": 207_000_000, "form": "10-Q", "filed": "2026-11-10"},
                            {"start": "2026-04-01", "end": "2026-06-30", "val": -50_000_000, "form": "10-Q", "filed": "2026-08-10"},
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            {"start": "2026-07-01", "end": "2026-09-30", "val": -709_000_000, "form": "10-Q", "filed": "2026-11-10"},
                        ]
                    }
                },
                "CashAndCashEquivalentsAtCarryingValue": {
                    "units": {"USD": [{"end": "2026-09-30", "val": 4_122_000_000, "form": "10-Q", "filed": "2026-11-10"}]}
                },
                "LongTermDebt": {
                    "units": {"USD": [{"end": "2026-03-31", "val": 24_859_000_000, "form": "10-Q", "filed": "2026-05-10"}]}
                },
            }
        }
    }
    parsed = ai_credit.parse_xbrl_mini_financials(facts)
    assert len(parsed["quarters"]) == 2
    q3 = parsed["quarters"][0]
    assert q3["period_end"] == "2026-09-30"
    assert q3["revenue_m"] == 3661.0
    assert q3["operating_income_m"] == 207.0
    assert q3["operating_margin_pct"] == 5.7
    assert q3["net_income_m"] == -709.0
    assert parsed["cash_m"] == 4122.0
    assert parsed["long_term_debt_m"] == 24859.0


def test_borrower_detail_and_router():
    conn = _make_memory_db()
    with (
        patch.object(ai_credit, "_fetch_form_d_filings", return_value=[{"entity_name": "OKEANOS DATABRICKS", "form": "D/A", "file_date": "2026-09-08", "cik": "0002150911", "url": "https://www.sec.gov/d.htm"}]),
        patch.object(ai_credit, "_fetch_xbrl_mini_financials", return_value={"quarters": [{"period_end": "2026-09-30", "form": "10-Q", "revenue_m": 3661.0, "operating_income_m": 207.0, "operating_margin_pct": 5.7, "net_income_m": -709.0}], "cash_m": 4122.0, "long_term_debt_m": 24859.0, "bs_period_end": "2026-09-30"}),
    ):
        dbx = ai_credit.get_ai_credit_borrower_detail(conn, "databricks", force_refresh=True)
        assert dbx["name"] == "Databricks"
        assert dbx["latest_valuation_b"] == 236.0
        assert dbx["credit_metrics"]["tracked_debt_b"] == 7.05
        assert dbx["credit_metrics"]["debt_to_valuation_pct"] == 3.0
        assert len(dbx["form_d_filings"]) == 1

        crwv = ai_credit.get_ai_credit_borrower_detail(conn, "coreweave", force_refresh=True)
        assert crwv["ticker"] == "CRWV"
        assert crwv["xbrl_quarters"][0]["revenue_m"] == 3661.0

    app = FastAPI()
    app.include_router(markets_router.router)
    client = TestClient(app)
    with patch.object(markets_router, "get_connection", return_value=conn):
        r_ok = client.get("/api/markets/ai-credit/borrower/databricks")
        r_404 = client.get("/api/markets/ai-credit/borrower/nonexistent")
    assert r_ok.status_code == 200
    assert r_ok.json()["slug"] == "databricks"
    assert r_404.status_code == 404


def test_evaluate_entrant_gate_variants():
    # Active Eligible: >=$500M GPU + Tier-1 lender + closed
    g_ok = ai_credit.evaluate_entrant_gate("gpu_neocloud", 1.4, ["Goldman Sachs"], sec_filings_count=0, is_rumor_only=False)
    assert g_ok["passes_gate"] is True
    assert g_ok["stage"] == "Active Eligible"

    # ARR lower size floor ($250M)
    g_arr = ai_credit.evaluate_entrant_gate("arr_software", 0.3, ["JPMorgan"], sec_filings_count=0, is_rumor_only=False)
    assert g_arr["passes_gate"] is True
    assert g_arr["size_floor_b"] == 0.25

    # Pipeline / Rumored: meets size & lender, but rumor language
    g_rumor = ai_credit.evaluate_entrant_gate("gpu_neocloud", 1.0, ["JPMorgan"], sec_filings_count=0, is_rumor_only=True)
    assert g_rumor["passes_gate"] is False
    assert g_rumor["stage"] == "Pipeline / Rumored"

    # SEC 10-Q override satisfies both size and lender checks
    g_sec = ai_credit.evaluate_entrant_gate("gpu_neocloud", None, [], sec_filings_count=3, is_rumor_only=False)
    assert g_sec["passes_gate"] is True
    assert g_sec["checks"]["size_ok"] is True
    assert g_sec["checks"]["lender_ok"] is True

    # Below Gate
    g_low = ai_credit.evaluate_entrant_gate("gpu_neocloud", 0.15, [], sec_filings_count=0, is_rumor_only=False)
    assert g_low["passes_gate"] is False
    assert g_low["stage"] == "Below Gate"


def test_discover_emerging_entrants_and_lifecycle():
    wire = [
        {"title": "Nscale closes $1.4B GPU facility with Goldman Sachs", "source": "DCD", "published_date": "2026-12-28", "url": "https://x/1"},
        {"title": "Nebius in talks for $1B GPU credit line with JPMorgan", "source": "Bloomberg", "published_date": "2026-12-20", "url": "https://x/2"},
        {"title": "Databricks expands $1.8B ARR facility", "source": "Reuters", "published_date": "2026-12-29", "url": "https://x/3"},
        {"title": "Cohere raises $500M from Blackstone", "source": "CNBC", "published_date": "2026-12-25", "url": "https://x/4"},
    ]
    found = ai_credit.discover_emerging_entrants(wire, known_slugs={"databricks"}, dismissed_slugs={"cohere"})
    slugs = [f["slug"] for f in found]
    assert "databricks" not in slugs  # already known
    assert "cohere" not in slugs  # dismissed
    assert slugs == ["nscale", "nebius"]  # Active Eligible sorted before Pipeline / Rumored
    assert found[0]["gate"]["stage"] == "Active Eligible"
    assert found[1]["gate"]["stage"] == "Pipeline / Rumored"

    conn = _make_memory_db()
    # Promote custom borrower + deal
    res = ai_credit.promote_ai_credit_entrant(conn, {
        "name": "Nscale",
        "bucket": "gpu_neocloud",
        "facility_size_b": 1.4,
        "lenders": ["Goldman Sachs"],
        "headline": "Nscale closes $1.4B GPU facility",
    })
    assert res["status"] == "promoted"
    assert "nscale" in ai_credit._all_borrower_profiles(conn)
    assert any(d.get("borrower_slug") == "nscale" and d.get("size_b") == 1.4 for d in ai_credit._all_credit_deals(conn))

    # Dismiss works
    dismissed = ai_credit.dismiss_ai_credit_entrant(conn, "nebius")
    assert "nebius" in dismissed

    # Core borrower cannot be deleted
    try:
        ai_credit.delete_custom_ai_credit_borrower(conn, "databricks")
        assert False, "Expected ValueError for core borrower"
    except ValueError:
        pass

    # Delete custom borrower & its deals
    del_res = ai_credit.delete_custom_ai_credit_borrower(conn, "nscale")
    assert del_res["status"] == "deleted"
    assert "nscale" not in ai_credit._all_borrower_profiles(conn)
    assert not any(d.get("borrower_slug") == "nscale" for d in ai_credit._all_credit_deals(conn))


def test_entrant_routes_via_testclient():
    conn = _make_memory_db()

    class _NoCloseConn:
        def __getattr__(self, name):
            return getattr(conn, name)

        def close(self):
            pass

    wrapper = _NoCloseConn()
    app = FastAPI()
    app.include_router(markets_router.router)
    client = TestClient(app)

    fake_probe = {"slug": "nscale", "name": "Nscale", "gate": {"passes_gate": True, "stage": "Active Eligible"}}
    with (
        patch.object(markets_router, "get_connection", return_value=wrapper),
        patch.object(ai_credit, "probe_ai_credit_borrower", return_value=fake_probe),
    ):
        r_probe = client.post("/api/markets/ai-credit/borrower/probe", json={"query": "Nscale"})
        r_promo = client.post("/api/markets/ai-credit/entrants/promote", json={"name": "Nscale", "bucket": "gpu_neocloud", "facility_size_b": 1.4})
        r_dism = client.post("/api/markets/ai-credit/entrants/dismiss", json={"slug": "nebius"})
        r_del_core = client.delete("/api/markets/ai-credit/borrower/databricks")
        r_del_custom = client.delete("/api/markets/ai-credit/borrower/nscale")

    assert r_probe.status_code == 200 and r_probe.json()["slug"] == "nscale"
    assert r_promo.status_code == 200 and r_promo.json()["status"] == "promoted"
    assert r_dism.status_code == 200 and "nebius" in r_dism.json()["dismissed"]
    assert r_del_core.status_code == 400
    assert r_del_custom.status_code == 200 and r_del_custom.json()["status"] == "deleted"


def test_markets_router_ai_credit_endpoint():
    conn = _make_memory_db()
    app = FastAPI()
    app.include_router(markets_router.router)
    client = TestClient(app)

    fake_snap = {"generated_at": "2027-01-01T00:00:00+00:00", "composite_score": 58.2, "regime": "Selective / Bifurcated", "deals": []}
    with (
        patch.object(markets_router, "get_connection", return_value=conn),
        patch.object(ai_credit, "get_ai_credit", return_value=fake_snap),
    ):
        resp = client.get("/api/markets/ai-credit?force_refresh=false")

    assert resp.status_code == 200
    assert resp.json()["composite_score"] == 58.2
    assert resp.json()["regime"] == "Selective / Bifurcated"
