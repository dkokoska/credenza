from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import ai as ai_mod
from app.apps.stocks import schema as stock_schema
from app.core import database


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_living_brief.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with database.get_connection(db_file) as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
    with TestClient(main.app) as client:
        yield client


def _seed_book():
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        stock_schema.save_settings(conn, {"portfolio_cash": "50000"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, change, change_pct, composite_score, signal_tier,
                rsi_14, data_source, last_updated
            ) VALUES
                ('NVDA', 'NVDA', 'NVIDIA Corporation', 'Technology', 0, 1, 140.0, 2.5, 0.018, 88.0, 'Strong Buy', 54.0, 'test_seed', ?),
                ('GOOG', 'GOOG', 'Alphabet Inc.', 'Communication Services', 0, 1, 260.0, -3.5, -0.013, 76.0, 'Buy', 34.0, 'test_seed', ?)
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO portfolio_holdings (symbol, shares, avg_cost, stop_loss, price_target, created_at, updated_at)
            VALUES ('GOOG', 100, 270.0, 255.0, 320.0, ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO prebuy_items (symbol, stage, target_entry, stop_loss, price_target, planned_amount, added_at, updated_at)
            VALUES ('NVDA', 'Ready', 142.0, 128.0, 175.0, 5000.0, ?, ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()


def _mock_live_feeds(monkeypatch, *, spx_chg: float, vix_price: float, sent_score: int, tactical_score: int):
    monkeypatch.setattr(
        ai_mod,
        "get_markets_overview",
        lambda force_refresh=False: {
            "futures": [{"display_symbol": "ES=F", "name": "S&P Futures", "price": 5900.0, "change_pct": spx_chg, "perf_1w": 0.01}],
            "indices": [
                {"display_symbol": "SPX", "name": "S&P 500", "price": 5890.0, "change_pct": spx_chg, "perf_1w": 0.01},
                {"display_symbol": "IXIC", "name": "Nasdaq Composite", "price": 19100.0, "change_pct": spx_chg * 1.2, "perf_1w": 0.015},
                {"display_symbol": "VIX", "name": "CBOE Volatility Index", "price": vix_price, "change_pct": 0.02, "perf_1w": 0.05},
                {"display_symbol": "US10Y", "name": "10-Yr Yield", "price": 4.25, "change_pct": -0.005, "perf_1w": -0.01},
            ],
            "europe": [],
            "asia": [],
            "sentiment": {"score": sent_score, "sentiment": "Fear" if sent_score < 40 else "Neutral"},
        },
    )
    monkeypatch.setattr(
        ai_mod,
        "get_wsj_news",
        lambda conn=None, force_refresh=False: {
            "articles": [
                {
                    "publisher": "WSJ",
                    "category": "Markets",
                    "title": "Tech Volatility Sharpens Focus on Mega-Cap Support",
                    "tickers": ["NVDA", "GOOG"],
                    "published_at": datetime.now(timezone.utc).isoformat(),
                }
            ]
        },
    )
    from app.apps.stocks import tactical as tactical_mod

    monkeypatch.setattr(
        tactical_mod,
        "compute_tactical_horizon",
        lambda conn=None, frames=None, overview=None: {
            "composite_score": tactical_score,
            "regime": "Bearish Drift / Caution" if tactical_score < 0 else "Constructive Tape",
            "horizon_bias": "Defensive" if tactical_score < 0 else "Bullish",
            "probability_up_pct": 42 if tactical_score < 0 else 61,
            "tranche_label": "1/3 Starter Only" if tactical_score < 0 else "Standard Sizing",
            "action_posture": "Respect stops and stage entries incrementally.",
        },
    )


def test_morning_baseline_and_intraday_augment_lifecycle(isolated_client, monkeypatch):
    _seed_book()
    _mock_live_feeds(monkeypatch, spx_chg=-0.004, vix_price=18.5, sent_score=44, tactical_score=-12)

    captured_prompts = []

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        captured_prompts.append(prompt)
        if "morning briefing" in prompt.lower():
            return {
                "headline": "Futures Slip Ahead of CPI With Cash Cushion Ready",
                "regime": "Neutral",
                "macro_summary": "Premarket futures lean slightly softer while yields hold steady.",
                "portfolio_pulse": "GOOG is near its stop while NVDA sits in the Pre-Buy zone.",
                "action_calls": [
                    {"action": "Trim / Watch Stop", "symbol": "GOOG", "rationale": "Within 2% of your $255 stop loss."},
                    {"action": "Buy / Stage", "symbol": "NVDA", "rationale": "Inside $142 Pre-Buy zone; use a 1/3 starter."},
                ],
                "key_themes": ["CPI pre-print positioning"],
                "watchlist_highlights": ["NVDA holds top composite rank"],
                "risks_to_watch": ["Yield volatility"],
                "featured_tickers": ["GOOG", "NVDA"],
                "bargain_highlights": [],
            }
        return {
            "headline": "Breadth Deteriorates Midday; Protect GOOG Stop",
            "regime": "Risk-Off",
            "what_changed": [
                "SPX slid from -0.40% to -1.35% while VIX jumped +3.0 pts to 21.5.",
                "2-5D Tactical Outlook worsened by -20 pts into Bearish Drift (-32).",
            ],
            "action_calls": [
                {"action": "Hold / Wait", "symbol": None, "rationale": "Preserve cash until SPX closes off session lows."},
                {"action": "Trim / Watch Stop", "symbol": "GOOG", "rationale": "Monitor $255 stop closely if tape breaks lower."},
            ],
            "featured_tickers": ["GOOG", "NVDA"],
        }

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_gemini)

    # 1. Generate Full Morning Baseline
    r_morning = isolated_client.post("/api/ai/brief", json={"force_refresh": False})
    assert r_morning.status_code == 200
    morning = r_morning.json()
    assert morning["regime"] == "Neutral"
    assert morning["current_regime"] == "Neutral"
    assert morning["portfolio_pulse"]
    assert len(morning["action_calls"]) == 2
    assert morning["baseline_snapshot"]["tactical_score"] == -12
    assert morning["baseline_snapshot"]["in_buy_zone_count"] == 1
    assert '"portfolio":' in captured_prompts[0]
    assert '"prebuy":' in captured_prompts[0]
    assert '"tactical_outlook":' in captured_prompts[0]

    # 2. Shift market telemetry & click + Update (intraday augment)
    _mock_live_feeds(monkeypatch, spx_chg=-0.0135, vix_price=21.5, sent_score=31, tactical_score=-32)
    r_upd = isolated_client.post("/api/ai/brief/update", json={"local_only": False})
    assert r_upd.status_code == 200
    updated = r_upd.json()

    # Baseline remains anchored while current header shifts
    assert updated["headline"] == "Futures Slip Ahead of CPI With Cash Cushion Ready"
    assert updated["regime"] == "Neutral"
    assert updated["current_headline"] == "Breadth Deteriorates Midday; Protect GOOG Stop"
    assert updated["current_regime"] == "Risk-Off"
    assert len(updated["updates"]) == 1

    upd = updated["updates"][0]
    assert upd["regime_shifted"] is True
    assert upd["previous_regime"] == "Neutral"
    assert upd["deltas_vs_baseline"]["vix_delta"] == 3.0
    assert upd["deltas_vs_baseline"]["tactical_delta"] == -20
    assert upd["deltas_vs_baseline"]["spx_delta_pp"] == -0.95
    assert upd["action_calls"][0]["action"] == "Hold / Wait"

    # 3. Cached GET returns baseline + updates intact
    r_cached = isolated_client.get("/api/ai/brief")
    assert r_cached.status_code == 200
    assert len(r_cached.json()["updates"]) == 1

    # 4. Full Rebuild clears intraday updates and writes a fresh baseline
    r_rebuild = isolated_client.post("/api/ai/brief", json={"force_refresh": True})
    assert r_rebuild.status_code == 200
    assert r_rebuild.json()["updates"] == []


def test_brief_and_augment_include_cached_ranker_and_playbook(isolated_client, monkeypatch):
    from app.apps.stocks import prebuy as prebuy_mod

    _seed_book()
    _mock_live_feeds(monkeypatch, spx_chg=0.004, vix_price=16.5, sent_score=58, tactical_score=18)

    with database.get_connection() as conn:
        ai_mod._save_cached_ai(
            conn,
            prebuy_mod.PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY,
            {
                "headline": "Deploy first into NVDA inside buy zone",
                "summary": "NVDA is top priority.",
                "ranked_picks": [
                    {
                        "rank": 1,
                        "symbol": "NVDA",
                        "action": "Buy Now",
                        "suggested_allocation": 5000.0,
                        "rationale": "Strong Buy inside entry zone.",
                        "risk_flag": "",
                        "in_portfolio": False,
                    }
                ],
                "portfolio_fit_notes": ["Cash stays balanced."],
                "cash_plan": "Stage $5,000 into NVDA.",
                "model_used": "gemini-2.5-flash",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "include_portfolio": True,
            },
            "gemini-2.5-flash",
        )

    captured_prompts = []

    def fake_gemini(api_key, prompt, temperature=0.2, timeout=45, **kwargs):
        captured_prompts.append(prompt)
        if "morning briefing" in prompt.lower():
            return {
                "headline": "Constructive Tape Aligns With NVDA Queue",
                "regime": "Risk-On",
                "macro_summary": "Futures firm.",
                "portfolio_pulse": "Aligned with Ranker #1 NVDA.",
                "action_calls": [{"action": "Buy / Stage", "symbol": "NVDA", "rationale": "Ranker #1 inside zone."}],
                "key_themes": ["AI strength"],
                "watchlist_highlights": ["NVDA top pick"],
                "risks_to_watch": ["Rates"],
                "featured_tickers": ["NVDA"],
            }
        return {
            "headline": "Midday Holds Bid; Execute NVDA Tranche",
            "regime": "Risk-On",
            "what_changed": ["Breadth stayed constructive."],
            "action_calls": [{"action": "Buy / Stage", "symbol": "NVDA", "rationale": "Staged starter remains valid."}],
            "featured_tickers": ["NVDA"],
        }

    monkeypatch.setattr(ai_mod, "call_gemini_json", fake_gemini)

    r_brief = isolated_client.post("/api/ai/brief", json={"force_refresh": True})
    assert r_brief.status_code == 200
    assert '"prebuy_ranker":' in captured_prompts[0]
    assert "Stage $5,000 into NVDA." in captured_prompts[0]

    r_upd = isolated_client.post("/api/ai/brief/update", json={"local_only": False})
    assert r_upd.status_code == 200
    assert '"prebuy_ranker":' in captured_prompts[1]
    assert '"investor_playbook":' in captured_prompts[1]


def test_intraday_augment_cold_start_and_local_toggle(isolated_client, monkeypatch):
    _seed_book()
    _mock_live_feeds(monkeypatch, spx_chg=0.003, vix_price=16.0, sent_score=55, tactical_score=14)

    monkeypatch.setattr(
        ai_mod,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.2, timeout=45, **kwargs: {
            "headline": "Constructive Morning Open",
            "regime": "Risk-On",
            "macro_summary": "Futures and breadth open firm.",
            "portfolio_pulse": "Book steady with NVDA staged.",
            "action_calls": [{"action": "Watch", "symbol": "NVDA", "rationale": "Monitor opening range."}],
            "key_themes": ["Breadth expansion"],
            "watchlist_highlights": ["NVDA top ranked"],
            "risks_to_watch": ["Headline risk"],
            "featured_tickers": ["NVDA"],
        },
    )
    monkeypatch.setattr(
        ai_mod,
        "call_local_loaded_json",
        lambda conn, prompt, temperature=0.25, timeout=75: (
            {
                "headline": "Local Gemma Check-In: Tape Holds Gains",
                "regime": "Risk-On",
                "what_changed": ["Breadth stayed constructive into midday."],
                "action_calls": [{"action": "Buy / Stage", "symbol": "NVDA", "rationale": "Add planned starter."}],
                "featured_tickers": ["NVDA"],
            },
            "local:gemma-4-test",
        ),
    )

    # Cold start POST /api/ai/brief/update when no brief exists creates Morning Baseline first
    r1 = isolated_client.post("/api/ai/brief/update", json={"local_only": False})
    assert r1.status_code == 200
    assert r1.json()["headline"] == "Constructive Morning Open"
    assert r1.json()["updates"] == []

    # Second POST /api/ai/brief/update with local_only=True routes through Gemma local model
    r2 = isolated_client.post("/api/ai/brief/update", json={"local_only": True})
    assert r2.status_code == 200
    data2 = r2.json()
    assert len(data2["updates"]) == 1
    assert data2["updates"][0]["model_used"] == "local:gemma-4-test"
    assert data2["current_headline"] == "Local Gemma Check-In: Tape Holds Gains"


def test_legacy_cached_brief_normalizes_cleanly(isolated_client):
    today_key = ai_mod._today_brief_key()
    legacy_payload = {
        "headline": "Legacy Cached Morning Brief",
        "regime": "Neutral",
        "macro_summary": "Older format brief without action_calls or updates.",
        "key_themes": ["Rates"],
        "watchlist_highlights": ["NVDA"],
        "risks_to_watch": ["CPI"],
        "featured_tickers": ["NVDA"],
        "model_used": "gemini-2.5-flash",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    with database.get_connection() as conn:
        ai_mod._save_cached_ai(conn, today_key, legacy_payload, "gemini-2.5-flash")

    resp = isolated_client.get("/api/ai/brief")
    assert resp.status_code == 200
    body = resp.json()
    assert body["headline"] == "Legacy Cached Morning Brief"
    assert body["current_headline"] == "Legacy Cached Morning Brief"
    assert body["current_regime"] == "Neutral"
    assert body["updates"] == []
    assert body["action_calls"] == []
