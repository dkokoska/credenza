from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import filings as filings_mod
from app.apps.stocks import news as news_mod
from app.apps.stocks import schema as stock_schema
from app.core import database


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_quarterly_filings.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with database.get_connection(db_file) as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
    with TestClient(main.app) as client:
        yield client


def test_news_feeds_includes_sec_10q():
    assert any(
        pub == "SEC EDGAR" and "type=10-Q" in url
        for pub, _cat, url in news_mod.NEWS_FEEDS
    )


def test_quarterly_filings_feed_merges_dedups_and_hydrates(isolated_client, monkeypatch):
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, is_benchmark, in_watchlist, data_source, last_updated)
            VALUES
                ('AAPL', 'Apple Inc.', 0, 1, 'test_seed', ?),
                ('MSFT', 'Microsoft Corporation', 0, 1, 'test_seed', ?),
                ('NVDA', 'NVIDIA Corporation', 0, 1, 'test_seed', ?)
            """,
            (now_iso, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, created_at, updated_at)
            VALUES ('AAPL', 10, 200.0, ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO prebuy_items (symbol, stage, target_entry, added_at, updated_at)
            VALUES ('MSFT', 'Ready', 400.0, ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()

    monkeypatch.setattr(
        filings_mod,
        "_get_cik_map",
        lambda: {
            "AAPL": "0000320193",
            "MSFT": "0000789019",
            "NVDA": "0001045810",
        },
    )

    submissions_by_cik = {
        "0000320193": {
            "name": "Apple Inc.",
            "filings": {
                "recent": {
                    "form": ["10-Q", "10-K"],
                    "accessionNumber": ["0000320193-26-000010", "0000320193-25-000099"],
                    "filingDate": ["2026-12-10", "2026-11-01"],
                    "reportDate": ["2026-09-26", "2026-09-26"],
                    "primaryDocument": ["aapl-20260926.htm", "aapl-10k.htm"],
                    "primaryDocDescription": ["Quarterly Report", "Annual Report"],
                }
            },
        },
        "0000789019": {
            "name": "Microsoft Corporation",
            "filings": {
                "recent": {
                    "form": ["10-Q"],
                    "accessionNumber": ["0000789019-26-000020"],
                    "filingDate": ["2026-12-08"],
                    "reportDate": ["2026-09-30"],
                    "primaryDocument": ["msft-20260930.htm"],
                    "primaryDocDescription": ["Form 10-Q"],
                }
            },
        },
    }
    monkeypatch.setattr(
        filings_mod,
        "_get_submissions_json",
        lambda cik, force_refresh=False: submissions_by_cik[cik],
    )

    atom_10q = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>10-Q - Apple Inc. (0000320193) (Filer)</title>
        <link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/320193/000032019326000010/0000320193-26-000010-index.htm"/>
        <updated>2026-12-10T16:30:00-05:00</updated>
        <summary>Quarterly report duplicate of book filing</summary>
      </entry>
      <entry>
        <title>10-Q - NVIDIA Corporation (0001045810) (Filer)</title>
        <link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000055/0001045810-26-000055-index.htm"/>
        <updated>2026-12-12T17:15:00-05:00</updated>
        <summary>Quarterly report for FY27</summary>
      </entry>
    </feed>"""

    atom_10k = """<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>10-K/A - NVIDIA Corporation (0001045810) (Filer)</title>
        <link rel="alternate" href="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000054/0001045810-26-000054-index.htm"/>
        <updated>2026-12-11T16:05:00-05:00</updated>
        <summary>Amended annual report</summary>
      </entry>
    </feed>"""

    fetch_counts = {"calls": 0}

    def fake_requests_get(url, headers=None, timeout=12, **kwargs):
        fetch_counts["calls"] += 1
        if "type=10-Q" in url:
            return SimpleNamespace(status_code=200, text=atom_10q, encoding="utf-8")
        if "type=10-K" in url:
            return SimpleNamespace(status_code=200, text=atom_10k, encoding="utf-8")
        return SimpleNamespace(status_code=404, text="", encoding="utf-8")

    monkeypatch.setattr(filings_mod.requests, "get", fake_requests_get)

    r1 = isolated_client.get("/api/news/filings/feed")
    assert r1.status_code == 200
    d1 = r1.json()
    assert fetch_counts["calls"] == 2
    assert d1["total_filings"] == 5  # 3 book (AAPL 10-Q/10-K, MSFT 10-Q) + 2 unique EDGAR (NVDA 10-Q, NVDA 10-K/A)
    assert d1["count_10q"] == 3
    assert d1["count_10k"] == 2
    assert d1["portfolio_matches"] == 2  # AAPL 10-Q + 10-K
    assert d1["prebuy_matches"] == 1  # MSFT 10-Q
    assert d1["watchlist_matches"] == 5

    # AAPL duplicate accession kept the richer 'book' record rather than Atom 'edgar'
    aapl_10q = [x for x in d1["filings"] if x["symbol"] == "AAPL" and x["form"] == "10-Q"][0]
    assert aapl_10q["source"] == "book"
    assert aapl_10q["primary_document"] == "aapl-20260926.htm"
    assert aapl_10q["is_owned"] is True

    # Write cached AI summary & diff, then re-hit cached GET -> hydrates without calling SEC again
    with database.get_connection() as conn:
        filings_mod._save_cached_ai_local(
            conn,
            "filing_brief:NVDA:0001045810-26-000055",
            {"tone": "Bullish", "headline": "Blackwell Demand Drives Record Margin"},
            "gemini-test",
        )
        filings_mod._save_cached_ai_local(
            conn,
            "filing_diff:AAPL:10-Q",
            {"risk_drift": "Escalating"},
            "gemini-test",
        )

    r2 = isolated_client.get("/api/news/filings/feed")
    assert r2.status_code == 200
    assert fetch_counts["calls"] == 2  # served from SQLite cache
    d2 = r2.json()
    assert d2["analyzed_count"] == 2
    nvda_q = [x for x in d2["filings"] if x["symbol"] == "NVDA" and x["form"] == "10-Q"][0]
    assert nvda_q["has_summary"] is True
    assert nvda_q["summary_tone"] == "Bullish"
    assert nvda_q["summary_headline"] == "Blackwell Demand Drives Record Margin"
    aapl_q2 = [x for x in d2["filings"] if x["symbol"] == "AAPL" and x["form"] == "10-Q"][0]
    assert aapl_q2["has_diff"] is True
    assert aapl_q2["risk_drift"] == "Escalating"


def test_resolve_index_url_and_summarize_10q_atom_entry(isolated_client, monkeypatch):
    requested_urls = []

    def fake_get(url, headers=None, timeout=12, **kwargs):
        requested_urls.append(url)
        if url.endswith("/index.json"):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "directory": {
                        "item": [
                            {"name": "0001045810-26-000055-index.htm", "size": 5000},
                            {"name": "FilingSummary.htm", "size": 9000},
                            {"name": "R1.htm", "size": 4000},
                            {"name": "ex31_1.htm", "size": 3000},
                            {"name": "nvda-20261025x10q.htm", "size": 250000},
                        ]
                    }
                },
            )
        if url.endswith("/nvda-20261025x10q.htm"):
            body = "Item 2. Management's Discussion and Analysis of Financial Condition. " + ("Revenue grew sharply. " * 20)
            return SimpleNamespace(status_code=200, text=body, encoding="utf-8")
        return SimpleNamespace(status_code=404, text="", encoding="utf-8")

    monkeypatch.setattr(filings_mod.requests, "get", fake_get)
    monkeypatch.setattr(
        filings_mod,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.2, **kwargs: {
            "headline": "NVDA Q3 10-Q Highlights Data Center Growth",
            "tone": "Bullish",
            "executive_summary": "Strong data center revenue and gross margins.",
            "key_metrics": ["Revenue $35B"],
            "guidance_updates": ["Next quarter solid"],
            "segment_highlights": ["Compute up"],
            "risk_flags": ["Export controls"],
        },
    )

    with database.get_connection() as conn:
        brief = filings_mod.summarize_sec_filing(
            conn,
            "NVDA",
            accession_number="0001045810-26-000055",
            form="10-Q",
            primary_document="",
            filing_url="https://www.sec.gov/Archives/edgar/data/1045810/000104581026000055/0001045810-26-000055-index.htm",
            filing_date="2026-12-12",
        )

    assert brief["tone"] == "Bullish"
    assert any(u.endswith("/index.json") for u in requested_urls)
    assert any(u.endswith("/nvda-20261025x10q.htm") for u in requested_urls)


def test_local_filings_sweep_priority_diff_nudge_and_scheduler(isolated_client, monkeypatch):
    from app.core import scheduler

    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        stock_schema.save_settings(conn, {"local_llm_enabled": "true"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (symbol, name, is_benchmark, in_watchlist, data_source, last_updated)
            VALUES
                ('AAPL', 'Apple Inc.', 0, 1, 'test_seed', ?),
                ('MSFT', 'Microsoft Corporation', 0, 1, 'test_seed', ?),
                ('NVDA', 'NVIDIA Corporation', 0, 1, 'test_seed', ?),
                ('AMD', 'Advanced Micro Devices', 0, 0, 'test_seed', ?)
            """,
            (now_iso, now_iso, now_iso, now_iso),
        )
        conn.execute(
            "INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, created_at, updated_at) VALUES ('AAPL', 5, 200.0, ?, ?)",
            (now_iso, now_iso),
        )
        conn.execute(
            "INSERT OR REPLACE INTO prebuy_items (symbol, stage, target_entry, added_at, updated_at) VALUES ('MSFT', 'Ready', 400.0, ?, ?)",
            (now_iso, now_iso),
        )
        conn.commit()

    seed_feed = {
        "updated_at": now_iso,
        "filings": [
            # Broad market (newest date, but lowest priority)
            {
                "symbol": "AMD",
                "company_name": "Advanced Micro Devices",
                "cik": "0000002488",
                "accession_number": "0000002488-26-000001",
                "form": "10-Q",
                "form_group": "10-Q",
                "filing_date": "2026-12-15",
                "filing_url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000001/amd.htm",
                "index_url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000001/0000002488-26-000001-index.htm",
                "source": "edgar",
            },
            # Watchlist (priority 2)
            {
                "symbol": "NVDA",
                "company_name": "NVIDIA Corporation",
                "cik": "0001045810",
                "accession_number": "0001045810-26-000001",
                "form": "10-Q",
                "form_group": "10-Q",
                "filing_date": "2026-12-14",
                "filing_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000001/nvda.htm",
                "index_url": "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000001/0001045810-26-000001-index.htm",
                "source": "edgar",
            },
            # Pre-Buy (priority 1)
            {
                "symbol": "MSFT",
                "company_name": "Microsoft Corporation",
                "cik": "0000789019",
                "accession_number": "0000789019-26-000001",
                "form": "10-Q",
                "form_group": "10-Q",
                "filing_date": "2026-12-12",
                "filing_url": "https://www.sec.gov/Archives/edgar/data/789019/000078901926000001/msft.htm",
                "index_url": "https://www.sec.gov/Archives/edgar/data/789019/000078901926000001/0000789019-26-000001-index.htm",
                "source": "book",
            },
            # Portfolio owned (priority 0)
            {
                "symbol": "AAPL",
                "company_name": "Apple Inc.",
                "cik": "0000320193",
                "accession_number": "0000320193-26-000001",
                "form": "10-Q",
                "form_group": "10-Q",
                "filing_date": "2026-12-10",
                "filing_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/aapl.htm",
                "index_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/0000320193-26-000001-index.htm",
                "source": "book",
            },
        ],
    }
    with database.get_connection() as conn:
        filings_mod._save_cached_ai_local(conn, filings_mod.QUARTERLY_FILINGS_FEED_CACHE_KEY, seed_feed, "sec_edgar")

    call_log = []
    monkeypatch.setattr(
        filings_mod,
        "_get_cik_map",
        lambda: {"AAPL": "0000320193", "MSFT": "0000789019", "NVDA": "0001045810", "AMD": "0000002488"},
    )
    monkeypatch.setattr(
        filings_mod,
        "_get_submissions_json",
        lambda cik, force_refresh=False: {
            "name": "Test Corp",
            "filings": {
                "recent": {
                    "form": ["10-Q", "10-Q"],
                    "accessionNumber": [f"{cik}-26-000001", f"{cik}-25-000001"],
                    "filingDate": ["2026-12-10", "2025-12-10"],
                    "primaryDocument": ["cur.htm", "prev.htm"],
                }
            },
        },
    )
    body_text = "Item 2. Management's Discussion and Analysis. " + ("Demand remained solid across segments. " * 20)
    monkeypatch.setattr(
        filings_mod.requests,
        "get",
        lambda url, headers=None, timeout=12, **kwargs: SimpleNamespace(
            status_code=200, text=body_text, encoding="utf-8"
        ),
    )

    def fake_local(conn, prompt, temperature=0.2, timeout=90):
        is_diff = "forensic equity analyst comparing" in prompt.lower()
        sym = "AAPL" if "AAPL" in prompt else "MSFT" if "MSFT" in prompt else "NVDA" if "NVDA" in prompt else "AMD"
        call_log.append((sym, "diff" if is_diff else "summary"))
        if is_diff:
            return (
                {
                    "headline": f"{sym} supply risk heightened" if sym == "AAPL" else f"{sym} steady",
                    "risk_drift": "Escalating" if sym == "AAPL" else "Stable",
                    "executive_summary": f"{sym} risk commentary comparison.",
                    "demand_and_backlog_shifts": ["Backlog stable"],
                    "margin_and_pricing_shifts": ["Gross margin resilient"],
                    "customer_concentration_changes": [],
                    "new_risk_factors": ["Component tariff exposure"],
                    "removed_or_eased_risks": [],
                },
                "local:gemma-4",
            )
        return (
            {
                "headline": f"{sym} quarterly beat",
                "tone": "Bullish",
                "executive_summary": f"{sym} posted solid revenue growth.",
                "key_metrics": ["Rev +12% YoY"],
                "guidance_updates": ["Maintained"],
                "segment_highlights": ["Services strong"],
                "risk_flags": ["FX"],
            },
            "local:gemma-4",
        )

    monkeypatch.setattr(filings_mod, "call_local_loaded_json", fake_local)
    monkeypatch.setattr(filings_mod, "is_interactive_local_llm_busy", lambda: False)

    # Test API routes with local_only=True first
    r_sum_api = isolated_client.post(
        "/api/stocks/AMD/filings/summarize",
        json={
            "accession_number": "0000002488-26-000001",
            "form": "10-Q",
            "primary_document": "amd.htm",
            "filing_url": "https://www.sec.gov/Archives/edgar/data/2488/000000248826000001/amd.htm",
            "filing_date": "2026-12-15",
            "local_only": True,
        },
    )
    assert r_sum_api.status_code == 200
    assert r_sum_api.json()["model_used"] == "local:gemma-4"

    r_diff_api = isolated_client.post(
        "/api/stocks/NVDA/filings/diff",
        json={"form": "10-Q", "local_only": True},
    )
    assert r_diff_api.status_code == 200
    assert r_diff_api.json()["model_used"] == "local:gemma-4"
    call_log.clear()

    # Sweep with force_feed_refresh=False: Portfolio (AAPL) -> Pre-Buy (MSFT) run Summary + Diff;
    # NVDA already has diff so skipped unless needed; max_filings=2 picks AAPL & MSFT strictly first.
    with database.get_connection() as conn:
        res = filings_mod.run_local_filings_sweep(conn, max_filings=2, force_feed_refresh=False, pause_sec=0.0)
        nudges = conn.execute("SELECT title, category, action_hash FROM metis_nudges").fetchall()

    assert res["summarized"] == ["AAPL 10-Q", "MSFT 10-Q"]
    assert res["diffed"] == ["AAPL 10-Q", "MSFT 10-Q"]
    assert res["nudges_created"] == 1  # AAPL Escalating risk drift triggered 1 nudge (MSFT is Pre-Buy, not owned)
    assert call_log == [("AAPL", "summary"), ("AAPL", "diff"), ("MSFT", "summary"), ("MSFT", "diff")]
    assert len(nudges) == 1
    assert nudges[0]["title"] == "AAPL 10-Q Risk Drift Escalating"
    assert nudges[0]["action_hash"] == "#/stock/AAPL"

    # Yield when interactive chat is busy
    monkeypatch.setattr(filings_mod, "is_interactive_local_llm_busy", lambda: True)
    with database.get_connection() as conn:
        y_res = filings_mod.run_local_filings_sweep(conn, max_filings=4, force_feed_refresh=False, pause_sec=0.0)
    assert y_res["yielded_interactive"] is True
    assert y_res["summarized"] == []

    # Enable Local LLM in core system settings before scheduler check
    r_sys = isolated_client.put("/api/system/settings", json={"local_llm_enabled": True})
    assert r_sys.status_code == 200

    # Scheduler execution works end-to-end
    monkeypatch.setattr(filings_mod, "is_interactive_local_llm_busy", lambda: False)
    monkeypatch.setattr(filings_mod, "get_quarterly_filings_feed", lambda conn, force_refresh=False: {"filings": []})
    monkeypatch.setattr(filings_mod, "_get_cik_map", lambda: {})
    scheduler.reset_scheduler_state()
    sched_res = scheduler.execute_job_sync("stocks_local_filings", manual=True)
    assert sched_res["status"] == "ok"
    assert "all current filings summarized" in sched_res["telemetry"]["last_summary"]

