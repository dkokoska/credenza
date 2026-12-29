"""Unit tests for Frankfurter ECB FX rates, caching, converter, and API routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.apps.stocks import alexandria_intel, frankfurter_fx
from app.core import database
from app.main import app


def _sample_series() -> dict:
    # 22 business-day points with USD strengthening vs EUR (EUR per 1 USD goes 0.90 -> 0.94, so EUR/USD drops)
    # and USD strengthening vs JPY (JPY per 1 USD goes 150 -> 160)
    rates = {}
    base_dt = datetime(2026, 11, 27, tzinfo=timezone.utc)
    for i in range(22):
        dt_str = (base_dt + timedelta(days=i)).strftime("%Y-%m-%d")
        t = i / 21.0
        rates[dt_str] = {
            "EUR": round(0.90 + 0.04 * t, 5),
            "GBP": round(0.75 + 0.03 * t, 5),
            "JPY": round(150.0 + 10.0 * t, 2),
            "CHF": round(0.84 + 0.02 * t, 5),
            "CAD": round(1.40 + 0.03 * t, 4),
            "AUD": round(1.50 + 0.04 * t, 4),
            "CNY": round(6.60 + 0.08 * t, 4),
            "MXN": round(19.50 + 0.40 * t, 4),
        }
    return {
        "amount": 1.0,
        "base": "USD",
        "start_date": "2026-11-27",
        "end_date": "2026-12-18",
        "rates": rates,
    }


def _make_temp_conn(tmp_path: Path):
    db_path = tmp_path / "test_fx.db"
    conn = database.get_connection(db_path)
    frankfurter_fx.init_fx_ecb_schema(conn)
    return db_path, conn


def test_normalize_frankfurter_series_inversions_and_pulse():
    raw = _sample_series()
    norm = frankfurter_fx.normalize_frankfurter_series(raw, fetched_at="2026-12-29T12:00:00+00:00", cached=False)
    assert norm is not None
    assert len(norm["pairs"]) == 8
    by_pair = {p["pair"]: p for p in norm["pairs"]}

    eur = by_pair["EUR/USD"]
    assert eur["inverted"] is True
    assert eur["rate"] == pytest.approx(round(1.0 / 0.94, 4), abs=1e-4)
    assert eur["chg_1m_pct"] < 0
    assert eur["usd_1m_direction"] == "stronger"

    jpy = by_pair["USD/JPY"]
    assert jpy["inverted"] is False
    assert jpy["rate"] == pytest.approx(160.0, abs=0.01)
    assert jpy["chg_1m_pct"] > 0
    assert jpy["usd_1m_direction"] == "stronger"

    assert norm["usd_pulse"]["usd_stronger_count"] == 8
    assert norm["usd_pulse"]["usd_weaker_count"] == 0
    assert "USD stronger vs 8/8" in norm["usd_pulse"]["summary"]
    assert norm["usd_rates"]["USD"] == 1.0
    assert norm["usd_rates"]["EUR"] == 0.94


def test_cache_freshness_and_stale_fallback(tmp_path: Path, monkeypatch):
    _, conn = _make_temp_conn(tmp_path)
    try:
        t0 = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
        norm = frankfurter_fx.normalize_frankfurter_series(_sample_series(), fetched_at=t0.isoformat(), cached=False)
        assert norm is not None
        frankfurter_fx._write_cache(conn, frankfurter_fx.FX_CACHE_KEY, norm, ttl_seconds=6 * 3600, now_utc=t0)

        # Within TTL -> cache hit even in offline mode
        res_fresh = frankfurter_fx.get_ecb_fx_snapshot(core_conn=conn, force=False, now_utc=t0 + timedelta(hours=1))
        assert res_fresh["ok"] is True
        assert res_fresh["cached"] is True
        assert res_fresh["fx"]["as_of_date"] == norm["as_of_date"]

        # Expired TTL + network error -> stale fallback
        monkeypatch.delenv("CREDENZA_TESTING", raising=False)
        bad_get = MagicMock(side_effect=RuntimeError("network down"))
        monkeypatch.setattr(frankfurter_fx.requests, "get", bad_get)
        res_stale = frankfurter_fx.get_ecb_fx_snapshot(core_conn=conn, force=False, now_utc=t0 + timedelta(hours=12))
        assert res_stale["ok"] is True
        assert res_stale["stale"] is True
        assert res_stale["fx"]["as_of_date"] == norm["as_of_date"]
    finally:
        conn.close()


def test_convert_ecb_fx_and_alexandria_tool_wrapper(tmp_path: Path):
    _, conn = _make_temp_conn(tmp_path)
    try:
        norm = frankfurter_fx.normalize_frankfurter_series(_sample_series(), fetched_at="2026-12-29T12:00:00+00:00")
        assert norm is not None
        frankfurter_fx._write_cache(conn, frankfurter_fx.FX_CACHE_KEY, norm, ttl_seconds=6 * 3600)

        # Cross-rate EUR -> JPY via USD pivot: 100 EUR / 0.94 * 160
        conv = frankfurter_fx.convert_ecb_fx(100, "EUR", "JPY", core_conn=conn)
        assert conv["ok"] is True
        expected = round(100.0 * (160.0 / 0.94), 2)
        assert conv["converted"] == pytest.approx(expected, abs=0.05)

        # Shared tool executor with kind="fx_ecb"
        payload, summary = alexandria_intel.execute_alexandria_tool(
            {"kind": "fx_ecb", "from_ccy": "USD", "to_ccy": "EUR", "amount": 50},
            core_conn=conn,
        )
        assert payload["conversion"]["ok"] is True
        assert payload["conversion"]["converted"] == pytest.approx(47.0, abs=0.05)
        assert "50.0 USD = 47.0 EUR" in summary
    finally:
        conn.close()


def test_fx_routes_with_cached_db(tmp_path: Path, monkeypatch):
    db_path, conn = _make_temp_conn(tmp_path)
    try:
        norm = frankfurter_fx.normalize_frankfurter_series(_sample_series(), fetched_at="2026-12-29T12:00:00+00:00")
        assert norm is not None
        frankfurter_fx._write_cache(conn, frankfurter_fx.FX_CACHE_KEY, norm, ttl_seconds=6 * 3600)
    finally:
        conn.close()

    monkeypatch.setattr(frankfurter_fx, "get_core_connection", lambda: database.get_connection(db_path))
    client = TestClient(app)

    r1 = client.get("/api/markets/fx-ecb")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["ok"] is True
    assert len(d1["fx"]["pairs"]) == 8

    r2 = client.get("/api/markets/fx-convert?amount=200&from_ccy=USD&to_ccy=EUR")
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["ok"] is True
    assert d2["converted"] == pytest.approx(188.0, abs=0.05)
