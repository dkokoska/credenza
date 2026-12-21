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
from app.apps.stocks import finnhub as fh_mod
from app.apps.stocks import finra as finra_mod
from app.apps.stocks import retail_buzz as rb_mod
from app.core import database


@pytest.fixture
def fh_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_fh_rb.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with database.get_connection(db_file) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, composite_score, signal_tier, sma_50, sma_200, rsi_14
            ) VALUES (?, ?, ?, ?, 0, 1, ?, ?, ?, ?, ?, ?)
            """,
            ("NVDA", "NVDA", "NVIDIA Corp", "Technology", 160.0, 86.0, "Strong Buy", 150.0, 130.0, 74.0),
        )
        conn.commit()
    with TestClient(main.app) as client:
        yield client


def test_apewisdom_normalization_cache_and_errors(fh_client, monkeypatch):
    raw = [
        {"rank": 1, "ticker": "SPY", "name": "SPDR S&amp;P 500 ETF Trust", "mentions": 120, "upvotes": 400, "rank_24h_ago": 3, "mentions_24h_ago": 50},
        {"rank": 2, "ticker": "NVDA", "name": "NVIDIA", "mentions": 80, "upvotes": 250, "rank_24h_ago": 2, "mentions_24h_ago": 30},
        {"rank": 40, "ticker": "MSFT", "name": "Microsoft", "mentions": 10, "upvotes": 20, "rank_24h_ago": 45, "mentions_24h_ago": 10},
    ]
    norm = rb_mod.normalize_apewisdom_results(raw)
    assert norm[0]["name"] == "SPDR S&P 500 ETF Trust"
    assert norm[0]["mention_ratio_24h"] == 2.4
    assert norm[0]["rank_change"] == 2
    assert norm[0]["crowding_level"] == "Surging Buzz"
    assert norm[2]["crowding_level"] == "Active Buzz"

    calls = {"n": 0}

    def fake_fetch():
        calls["n"] += 1
        return norm

    monkeypatch.setattr(rb_mod, "fetch_apewisdom_top", fake_fetch)

    r1 = fh_client.get("/api/markets/retail-buzz?limit=10")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["available"] is True
    assert d1["cached"] is False
    assert d1["items"][1]["ticker"] == "NVDA"
    assert d1["items"][1]["in_watchlist"] is True
    assert calls["n"] == 1

    # Symbol endpoint reuses the shared 30m cache (0 extra calls)
    rs = fh_client.get("/api/stocks/NVDA/retail-buzz")
    assert rs.status_code == 200
    assert rs.json()["trending"] is True
    assert rs.json()["cached"] is True
    assert calls["n"] == 1

    # Untrended symbol
    ru = fh_client.get("/api/stocks/ZZZZ/retail-buzz")
    assert ru.status_code == 200
    assert ru.json()["trending"] is False
    assert calls["n"] == 1

    # Transient failure does not overwrite valid cache
    def boom():
        raise RuntimeError("ApeWisdom returned HTTP 503")

    monkeypatch.setattr(rb_mod, "fetch_apewisdom_top", boom)
    rf = fh_client.get("/api/markets/retail-buzz?force_refresh=true")
    assert rf.status_code == 200
    assert rf.json()["available"] is True
    assert rf.json()["cached"] is True
    assert "503" in (rf.json()["error"] or "")


def test_finnhub_settings_sync_verify_pulse_cache_and_429(fh_client, monkeypatch):
    # Unconfigured cleanly returns status="unconfigured"
    ru = fh_client.get("/api/stocks/NVDA/finnhub-pulse")
    assert ru.status_code == 200
    assert ru.json()["configured"] is False
    assert ru.json()["status"] == "unconfigured"

    # Save key via /api/system/settings and confirm masking + sync hook
    synced = []
    monkeypatch.setattr(fh_mod, "sync_finnhub_key_to_alpha_db", lambda val: synced.append(val))
    rs = fh_client.put("/api/system/settings", json={"finnhub_api_key": "fh_test_secret_1234"})
    assert rs.status_code == 200
    assert rs.json()["finnhub_api_key_configured"] is True
    assert rs.json()["finnhub_api_key_masked"].endswith("1234")
    assert rs.json()["finnhub_api_key"] == ""
    assert synced == ["fh_test_secret_1234"]

    # Verify key endpoint
    monkeypatch.setattr(
        fh_mod,
        "_finnhub_get",
        lambda path, params, key, conn=None: {"c": 248.35},
    )
    rv = fh_client.get("/api/system/finnhub/status?verify=true")
    assert rv.status_code == 200
    assert rv.json()["ok"] is True
    assert rv.json()["sample_price"] == 248.35

    # Recommendation drift + Insider MSPR math
    recs_down = [
        {"period": "2026-09-01", "strongBuy": 5, "buy": 10, "hold": 5, "sell": 0, "strongSell": 0},  # 75%
        {"period": "2026-10-01", "strongBuy": 4, "buy": 9, "hold": 7, "sell": 0, "strongSell": 0},   # 65%
        {"period": "2026-11-01", "strongBuy": 4, "buy": 8, "hold": 7, "sell": 1, "strongSell": 0},   # 60%
        {"period": "2026-12-01", "strongBuy": 3, "buy": 7, "hold": 8, "sell": 2, "strongSell": 0},   # 50%
    ]
    ins_acc = [
        {"year": 2026, "month": 10, "change": 2000, "mspr": 18.0},
        {"year": 2026, "month": 11, "change": 3000, "mspr": 22.0},
        {"year": 2026, "month": 12, "change": 1500, "mspr": 20.0},
    ]
    p_down = fh_mod.build_finnhub_pulse_payload("NVDA", recs_down, ins_acc)
    assert p_down["revision_trend"] == "Downgrading"
    assert p_down["buy_pct_drift"] == -25.0
    assert p_down["insider_stance"] == "Accumulating"
    assert p_down["avg_3m_mspr"] == 20.0

    # Cache hit on second request
    calls = {"n": 0}

    def fake_recs(sym, key, conn=None):
        calls["n"] += 1
        return recs_down

    monkeypatch.setattr(fh_mod, "fetch_finnhub_recommendations", fake_recs)
    monkeypatch.setattr(fh_mod, "fetch_finnhub_insider_sentiment", lambda sym, key, conn=None: ins_acc)

    rp1 = fh_client.get("/api/stocks/NVDA/finnhub-pulse")
    assert rp1.status_code == 200
    assert rp1.json()["available"] is True
    assert rp1.json()["cached"] is False
    assert calls["n"] == 1

    rp2 = fh_client.get("/api/stocks/NVDA/finnhub-pulse")
    assert rp2.status_code == 200
    assert rp2.json()["cached"] is True
    assert calls["n"] == 1

    # Clear key via settings
    rc = fh_client.put("/api/system/settings", json={"clear_finnhub_api_key": True})
    assert rc.status_code == 200
    assert rc.json()["finnhub_api_key_configured"] is False
    assert synced[-1] == ""

    # 429 cooldown persistence
    with database.get_connection() as conn:
        fh_mod._set_cooldown(conn, 90)
        assert fh_mod._get_cooldown_until(conn) is not None


def test_signal_conflicts_finnhub_and_apewisdom_without_score_change(fh_client):
    with database.get_connection() as conn:
        fh_payload = fh_mod.build_finnhub_pulse_payload(
            "NVDA",
            [
                {"period": "2026-09-01", "strongBuy": 10, "buy": 6, "hold": 4, "sell": 0, "strongSell": 0},
                {"period": "2026-12-01", "strongBuy": 5, "buy": 5, "hold": 8, "sell": 2, "strongSell": 0},
            ],
            [],
        )
        fh_mod._save_cache(conn, "NVDA", fh_payload)

        rb_payload = {
            "available": True,
            "status": "ok",
            "source": "ApeWisdom (Reddit)",
            "items": rb_mod.normalize_apewisdom_results(
                [{"rank": 2, "ticker": "NVDA", "name": "NVIDIA", "mentions": 150, "upvotes": 400, "rank_24h_ago": 8, "mentions_24h_ago": 40}]
            ),
        }
        rb_mod._save_cache(conn, rb_payload)

        finra_payload = finra_mod.build_finra_short_flow_payload(
            "NVDA",
            [
                {"date": f"2026-12-{10 + i:02d}", "short_volume": 580000, "short_exempt_volume": 5000, "total_volume": 1000000, "short_ratio_pct": 58.0, "short_exempt_pct": 0.5}
                for i in range(6)
            ],
        )
        finra_mod._save_cache_row(conn, "NVDA", finra_payload)

        res = ai_mod.compute_signal_conflicts(conn, "NVDA")
        pillar_names = [p["pillar"] for p in res["pillars"]]
        assert "Street Revisions" in pillar_names
        assert "Short / Dark-Pool" in pillar_names
        pairs = {c["pair"] for c in res["conflicts"]}
        assert "Quant vs. Street Drift" in pairs
        assert "Retail Crowding Alert" in pairs

        # Composite score untouched
        score = conn.execute("SELECT composite_score FROM stocks WHERE symbol = 'NVDA'").fetchone()["composite_score"]
        assert score == 86.0
