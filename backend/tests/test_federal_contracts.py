"""Offline tests for USAspending.gov Federal Contracts engine, convergence alerts, and API routes."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.apps.stocks import federal_contracts
from app.apps.stocks.db import get_alpha_connection, reset_alpha_db_state
from app.core import alexandria_client, database
from app.main import app


def test_recipient_alias_resolution():
    assert federal_contracts._resolve_recipient_terms("LMT", "Lockheed Martin Corp.") == ["LOCKHEED MARTIN"]
    assert federal_contracts._resolve_recipient_terms("AMZN", "Amazon.com, Inc.") == ["AMAZON WEB SERVICES", "AMAZON.COM"]
    assert federal_contracts._resolve_recipient_terms("PLTR", "Palantir Technologies") == ["PALANTIR"]
    assert federal_contracts._resolve_recipient_terms("ACME", "Acme Defense Systems, Inc.") == ["ACME DEFENSE SYSTEMS"]
    assert federal_contracts._resolve_recipient_terms("XY", "Co.") == []


def test_build_federal_contracts_payload_ttm_yoy_ratio_and_signal():
    over_time = {
        "results": [
            {"time_period": {"fiscal_year": "2025", "quarter": "1"}, "Contract_Obligations": 100e6},
            {"time_period": {"fiscal_year": "2025", "quarter": "2"}, "Contract_Obligations": 100e6},
            {"time_period": {"fiscal_year": "2025", "quarter": "3"}, "Contract_Obligations": 100e6},
            {"time_period": {"fiscal_year": "2025", "quarter": "4"}, "Contract_Obligations": 100e6},
            {"time_period": {"fiscal_year": "2026", "quarter": "1"}, "Contract_Obligations": 150e6},
            {"time_period": {"fiscal_year": "2026", "quarter": "2"}, "Contract_Obligations": 150e6},
            {"time_period": {"fiscal_year": "2026", "quarter": "3"}, "Contract_Obligations": 150e6},
            {"time_period": {"fiscal_year": "2026", "quarter": "4"}, "Contract_Obligations": 150e6},
        ]
    }
    awards = {
        "results": [
            {
                "Award ID": "W9128Z26FA001",
                "Recipient Name": "PALANTIR USG INC",
                "Award Amount": 450e6,
                "Awarding Agency": "Department of Defense",
                "Start Date": "2026-02-01",
                "Description": "AI Mission System",
                "generated_internal_id": "CONT_AWD_123",
            },
            {
                "Award ID": "70CTD026F001",
                "Recipient Name": "PALANTIR TECHNOLOGIES",
                "Award Amount": 150e6,
                "Awarding Agency": "Department of Homeland Security",
                "Start Date": "2026-03-10",
                "Description": "Data Platform",
                "generated_internal_id": "CONT_AWD_456",
            },
        ]
    }
    res = federal_contracts.build_federal_contracts_payload(
        "PLTR",
        ["PALANTIR"],
        over_time,
        awards,
        revenue_usd=3_000_000_000.0,
    )
    assert res["ttm_obligations_usd"] == pytest.approx(600e6)
    assert res["prior_ttm_obligations_usd"] == pytest.approx(400e6)
    assert res["yoy_growth_pct"] == pytest.approx(50.0)
    assert res["contracts_to_revenue_pct"] == pytest.approx(20.0)
    assert res["top_agency"] == "Department of Defense"
    assert res["signal_label"] == "Surging"
    assert len(res["agency_breakdown"]) == 2
    assert res["awards"][0]["award_url"] == "https://www.usaspending.gov/award/CONT_AWD_123"


def test_congress_contract_convergence_detection():
    alpha = sqlite3.connect(":memory:")
    alpha.row_factory = sqlite3.Row
    federal_contracts.ensure_federal_contracts_table(alpha)
    now_iso = datetime.now(timezone.utc).isoformat()
    alpha.execute(
        "INSERT INTO alpha_federal_contracts_cache VALUES (?, ?, ?)",
        (
            "PLTR",
            json.dumps({
                "ttm_obligations_usd": 1.2e9,
                "yoy_growth_pct": 48.0,
                "contracts_to_revenue_pct": 30.0,
                "top_agency": "Department of Defense",
                "signal_label": "Surging",
                "awards": [{"award_id": "A1"}],
            }),
            now_iso,
        ),
    )
    alpha.commit()

    core = sqlite3.connect(":memory:")
    core.row_factory = sqlite3.Row
    alexandria_client.init_alexandria_schema(core)
    tape = {
        "trades": [
            {"ticker": "PLTR", "politician": "Rep A", "party": "D", "transaction": "Purchase", "filed_date": "2026-12-28"},
            {"ticker": "PLTR", "politician": "Sen B", "party": "R", "transaction": "Purchase", "filed_date": "2026-12-27"},
            {"ticker": "AAPL", "politician": "Rep C", "party": "D", "transaction": "Purchase", "filed_date": "2026-12-26"},
        ]
    }
    core.execute(
        "INSERT INTO alexandria_cache VALUES (?, ?, ?, ?, ?, ?)",
        ("quiver:congress:market_tape", "quiverquant-com", "congress_trades", json.dumps(tape), 5, now_iso),
    )
    core.commit()

    hits = federal_contracts.detect_congress_contract_convergences(alpha, core_conn=core)
    assert len(hits) == 1
    assert hits[0]["symbol"] == "PLTR"
    assert hits[0]["bipartisan"] is True
    assert hits[0]["congress_buys"] == 2
    assert hits[0]["top_agency"] == "Department of Defense"

    alpha.close()
    core.close()


def test_federal_contracts_api_routes(tmp_path, monkeypatch):
    db_file = tmp_path / "test_alpha.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    monkeypatch.setenv("ALPHA_DB_PATH", str(db_file))
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    reset_alpha_db_state()

    client = TestClient(app)
    r1 = client.get("/api/stocks/PLTR/federal-contracts")
    assert r1.status_code == 200
    assert r1.json()["symbol"] == "PLTR"

    r2 = client.get("/api/markets/congress-contract-convergences")
    assert r2.status_code == 200
    assert "convergences" in r2.json()
