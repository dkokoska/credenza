from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import zipfile

from fastapi.testclient import TestClient
import pandas as pd
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.stocks import ai as ai_mod
from app.apps.stocks import macro_engine as me
from app.apps.stocks import portfolio as port_mod
from app.apps.stocks import prebuy as prebuy_mod
from app.apps.stocks import schema as stock_schema
from app.core import database


@pytest.fixture
def macro_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_macro_horizon.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    async def noop_loop():
        return

    monkeypatch.setattr(main, "_background_refresh_loop", noop_loop)
    with database.get_connection(db_file) as conn:
        stock_schema.save_settings(conn, {"gemini_api_key": "test-gemini-key"})
    with TestClient(main.app) as client:
        yield client


def _sample_raw_sources(*, goldilocks: bool = True, diverge: bool = False):
    dates = [f"2026-10-{d:02d}" for d in range(1, 31)] + [f"2026-11-{d:02d}" for d in range(1, 31)]
    walcl = [(dt, 6750000.0 + idx * 1500.0 if not diverge else 6750000.0 - idx * 4500.0) for idx, dt in enumerate(dates)]
    tga = [(dt, 850000.0 - idx * 1500.0 if not diverge else 850000.0 + idx * 2500.0) for idx, dt in enumerate(dates)]
    rrp = [(dt, 25.0 - idx * 0.2 if not diverge else 15.0 + idx * 0.5) for idx, dt in enumerate(dates)]
    hy = [(dt, 3.25 - idx * 0.004 if not diverge else 3.40 + idx * 0.015) for idx, dt in enumerate(dates)]
    ccc = [(dt, 8.90 - idx * 0.005 if not diverge else 11.2 + idx * 0.04) for idx, dt in enumerate(dates)]
    nfci = [(dt, -0.45) for dt in dates]
    sloos = [("2026-07-01", 8.0), ("2026-10-01", -2.0)]

    gdp_val = 2.6 if goldilocks else 0.4
    wei_pts = [(dt, (2.2 + idx * 0.01) if goldilocks else (0.9 - idx * 0.01)) for idx, dt in enumerate(dates)]
    t5_pts = [(dt, (2.10 - idx * 0.002) if goldilocks else (2.75 + idx * 0.005)) for idx, dt in enumerate(dates)]
    dfii_pts = [(dt, (1.65 - idx * 0.003) if goldilocks else (2.65 + idx * 0.008)) for idx, dt in enumerate(dates)]
    icsa_pts = [(dt, 195000.0 if goldilocks else 275000.0) for dt in dates]
    sahm_pts = [("2026-10-01", -0.02 if goldilocks else 0.52)]
    bk_pts = [(dt, 20100.0 + idx * 5.0) for idx, dt in enumerate(dates)]

    spx_close = pd.Series([5900.0 + idx * 2.0 for idx in range(len(dates))], index=pd.to_datetime(dates))
    xhb_close = pd.Series([115.0 + idx * 0.15 for idx in range(len(dates))], index=pd.to_datetime(dates))
    spy_close = pd.Series([590.0 + idx * 0.2 for idx in range(len(dates))], index=pd.to_datetime(dates))
    vvix_close = pd.Series([92.0] * len(dates), index=pd.to_datetime(dates))
    skew_close = pd.Series([128.0] * len(dates), index=pd.to_datetime(dates))

    return {
        "fred": {
            "WALCL": walcl,
            "RRPONTSYD": rrp,
            "TOTBKCR": bk_pts,
            "BAMLH0A0HYM2": hy,
            "BAMLH0A3HYC": ccc,
            "NFCI": nfci,
            "DRTSCILM": sloos,
            "GDPNOW": [("2026-10-01", gdp_val - 0.3), ("2026-11-15", gdp_val)],
            "WEI": wei_pts,
            "SAHMREALTIME": sahm_pts,
            "ICSA": icsa_pts,
            "T5YIFR": t5_pts,
            "DFII10": dfii_pts,
            "TSIFRGHT": [("2026-08-01", 132.0), ("2026-11-01", 136.0 if goldilocks else 128.0)],
        },
        "treasury": {"tga_series": tga, "debt_series": [("2026-11-30", 36100.0)]},
        "nyfed": {
            "date": "2026-11-30",
            "sofr": 4.16 if not diverge else 4.35,
            "effr": 4.14,
            "sofr_effr_bps": 2.0 if not diverge else 21.0,
            "sofr_tail_bps": 8.0 if not diverge else 32.0,
            "sofr_history": [4.14, 4.15, 4.16],
        },
        "gscpi": {
            "date": "2026-11-01",
            "value": -0.25 if goldilocks else 1.45,
            "delta_3m": -0.15 if goldilocks else 0.75,
            "sparkline": [-0.1, -0.2, -0.25],
        },
        "oecd": {
            "USA": {
                "period": "2026-11",
                "value": 100.6 if goldilocks else 99.1,
                "delta_3m": 0.28 if goldilocks else -0.35,
                "sparkline": [100.2, 100.4, 100.6],
            }
        },
        "cftc": [
            {
                "key": "spx",
                "label": "E-mini S&P 500",
                "report_date": "2026-11-28",
                "open_interest": 2500000,
                "lev_net_pct": -11.5 if not diverge else 21.0,
                "am_net_pct": 38.0,
                "lev_chg_4w": -2.0,
                "am_chg_4w": 1.2,
            }
        ],
        "odds": [
            {
                "source": "Kalshi",
                "title": "Will there be a recession in 2027?",
                "category": "Recession",
                "probability_pct": 18.0 if not diverge else 48.0,
                "volume_usd": 120000.0,
            }
        ],
        "xasset": {
            "^GSPC": spx_close,
            "XHB": xhb_close,
            "SPY": spy_close,
            "^VVIX": vvix_close,
            "^SKEW": skew_close,
        },
        "internal": {
            "universe_count": 50,
            "pct_above_50dma": 64.0 if not diverge else 36.0,
            "pct_above_200dma": 68.0,
            "upgrades_7d": 18,
            "downgrades_7d": 4,
            "breadth_net_7d": 14,
            "insider_buys": 8,
            "insider_sells": 4,
            "insider_buy_pct": 66.7,
            "filings_checked": 4,
            "escalating_risk_pct": 0.0 if not diverge else 50.0,
        },
    }


def test_net_liquidity_math_and_kalshi_parsing():
    walcl = [("2026-11-01", 6700000.0), ("2026-11-08", 6800000.0)]  # Millions
    tga = [("2026-11-01", 800000.0), ("2026-11-08", 900000.0)]      # Millions
    rrp = [("2026-11-01", 20.0), ("2026-11-08", 10.0)]              # Billions
    pts = me._compute_net_liquidity_series(walcl, tga, rrp)
    # 2026-11-01: (6700000 - 800000)/1000 - 20 = 5900 - 20 = 5880.0
    # 2026-11-08: (6800000 - 900000)/1000 - 10 = 5900 - 10 = 5890.0
    assert pts == [("2026-11-01", 5880.0), ("2026-11-08", 5890.0)]
    assert me._kalshi_prob_pct({"yes_bid_dollars": "0.26", "yes_ask_dollars": "0.28"}) == 27.0
    assert me._kalshi_prob_pct({"last_price_dollars": "0.42"}) == 42.0
    assert me._clean_prediction_title("Will **real GDP** rise?") == "Will real GDP rise?"
    assert me._parse_polymarket_yes_prob({"outcomePrices": '["0.635", "0.365"]'}) == 63.5


def test_form4_buy_sell_count_and_freight_scoring(macro_client):
    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, 'test', ?)
            """,
            (
                me.INSIDER_FEED_CACHE_KEY,
                '{"buy_count": 7, "sell_count": 3, "transactions": []}',
                now_iso,
            ),
        )
        conn.commit()
        internal = me._compute_internal_micro_macro(conn)
        assert internal["insider_buys"] == 7
        assert internal["insider_sells"] == 3
        assert internal["insider_buy_pct"] == 70.0

        snap = me._synthesize_macro_horizon(conn, _sample_raw_sources(goldilocks=True, diverge=False))
        gi_pillar = next(p for p in snap["pillars"] if p["key"] == "growth_inflation")
        assert any(ind["key"] == "freight" and ind["display_value"] == "136.0" for ind in gi_pillar["indicators"])


def test_macro_horizon_quadrants_divergences_cache_history_and_forecast(macro_client, monkeypatch):
    calls = {"n": 0}

    def fake_collect(conn):
        calls["n"] += 1
        return _sample_raw_sources(goldilocks=True, diverge=False)

    monkeypatch.setattr(me, "_collect_all_macro_sources", fake_collect)

    # 1. Cold fetch populates Goldilocks, 4h cache, and 1 history row
    r1 = macro_client.get("/api/markets/macro-horizon")
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    assert calls["n"] == 1
    assert b1["quadrant"] == "Goldilocks"
    assert b1["composite_score"] > 10
    assert len(b1["pillars"]) == 5
    assert b1["divergences"] == []
    assert len(b1["history"]) == 1

    # 2. Second GET hits 4h SQLite cache without calling external collectors
    r2 = macro_client.get("/api/markets/macro-horizon")
    assert r2.status_code == 200
    assert calls["n"] == 1

    # 3. Force refresh with diverging Stagflation inputs triggers Stagflation + multiple divergences
    monkeypatch.setattr(
        me,
        "_collect_all_macro_sources",
        lambda conn: _sample_raw_sources(goldilocks=False, diverge=True),
    )
    r3 = macro_client.get("/api/markets/macro-horizon?force_refresh=true")
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["quadrant"] == "Stagflation"
    assert b3["composite_score"] < 0
    div_ids = {d["id"] for d in b3["divergences"]}
    assert "liquidity_drain" in div_ids
    assert "repo_plumbing" in div_ids
    assert "credit_equity_div" in div_ids
    assert "sahm_trigger" in div_ids
    assert "cfo_risk_drift" in div_ids

    # 4. On-demand AI Macro Forecast generates & caches in SQLite
    monkeypatch.setattr(
        me,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.25, **kw: {
            "headline": "Stagflation plumbing drain warrants defensive posture",
            "regime_conviction": "High",
            "outlook_30_90d": "Tightening repo and widening spreads argue for 1/3 starters.",
            "bull_case": "TGA drawdown restores reserves.",
            "base_case": "Range-bound tape with healthcare & energy leadership.",
            "bear_case": "HY OAS breaks above 500 bps.",
            "key_triggers_to_watch": ["SOFR-EFFR < 5 bps", "HY OAS < 400 bps"],
            "entry_exit_playbook": "Use 1/3 tranches and raise cash above Barbell buffer.",
            "favored_themes": ["Healthcare", "Energy"],
        },
    )
    assert macro_client.get("/api/markets/macro-horizon/forecast").json() is None
    rf = macro_client.post("/api/markets/macro-horizon/forecast", json={"force_refresh": False})
    assert rf.status_code == 200, rf.text
    fb = rf.json()
    assert fb["quadrant"] == "Stagflation"
    assert fb["regime_conviction"] == "High"
    assert macro_client.get("/api/markets/macro-horizon/forecast").json()["headline"] == fb["headline"]


def test_macro_fault_isolation_and_prebuy_ai_wiring(macro_client, monkeypatch):
    # Partial failure tolerance: empty remote feeds should still synthesize cleanly without raising
    with database.get_connection() as conn:
        snap = me._synthesize_macro_horizon(
            conn,
            {
                "fred": {},
                "treasury": {"tga_series": [], "debt_series": []},
                "nyfed": {},
                "gscpi": {},
                "oecd": {},
                "cftc": [],
                "odds": [],
                "xasset": {},
                "internal": me._compute_internal_micro_macro(conn),
            },
        )
        assert snap["quadrant"] in ("Goldilocks", "Reflation", "Stagflation", "Deflationary Slowdown")
        assert -100 <= snap["composite_score"] <= 100

    # Save Goldilocks cache and verify Pre-Buy item sector stances + AI prompts receive macro_horizon
    monkeypatch.setattr(
        me,
        "_collect_all_macro_sources",
        lambda conn: _sample_raw_sources(goldilocks=True, diverge=False),
    )
    assert macro_client.get("/api/markets/macro-horizon?force_refresh=true").status_code == 200

    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        stock_schema.save_settings(conn, {"portfolio_cash": "30000"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, composite_score, signal_tier, data_source, last_updated
            ) VALUES
                ('NVDA', 'NVDA', 'NVIDIA', 'Information Technology', 0, 1, 140.0, 88.0, 'Strong Buy', 'test', ?),
                ('DUK', 'DUK', 'Duke Energy', 'Utilities', 0, 1, 110.0, 65.0, 'Hold / Watch', 'test', ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()

    macro_client.post("/api/prebuy", json={"symbol": "NVDA", "stage": "ready", "target_entry": 142.0, "planned_amount": 5000})
    macro_client.post("/api/prebuy", json={"symbol": "DUK", "stage": "pullback", "target_entry": 105.0, "planned_amount": 3000})

    pb = macro_client.get("/api/prebuy").json()
    assert pb["macro_quadrant"] == "Goldilocks"
    by_sym = {it["symbol"]: it for it in pb["items"]}
    assert by_sym["NVDA"]["macro_sector_stance"] == "tailwind"
    assert by_sym["DUK"]["macro_sector_stance"] == "headwind"

    # Confirm both AI Desk Brief & Pre-Buy Ranker embed macro_horizon without calling live macro feeds
    captured = []
    monkeypatch.setattr(ai_mod, "get_markets_overview", lambda force_refresh=False: {"indices": [], "sentiment": {"score": 55, "sentiment": "Neutral"}})
    monkeypatch.setattr(ai_mod, "get_wsj_news", lambda conn=None, force_refresh=False: {"articles": []})
    monkeypatch.setattr(prebuy_mod, "get_markets_overview", lambda force_refresh=False: {"indices": [], "sentiment": {"score": 55, "sentiment": "Neutral"}})
    monkeypatch.setattr(
        ai_mod,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.25, **kw: captured.append(prompt) or {
            "headline": "Ok", "regime": "Risk-On", "macro_summary": "Ok",
            "key_themes": ["Rates"], "watchlist_highlights": ["NVDA"],
            "risks_to_watch": ["CPI"], "featured_tickers": ["NVDA"],
        },
    )
    monkeypatch.setattr(
        prebuy_mod,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.25, **kw: captured.append(prompt) or {
            "headline": "Ok", "summary": "Ok",
            "ranked_picks": [{"rank": 1, "symbol": "NVDA", "action": "Buy Now", "suggested_allocation": 5000, "rationale": "Fit.", "risk_flag": ""}],
            "portfolio_fit_notes": ["Ok"], "cash_plan": "Ok",
        },
    )

    assert macro_client.post("/api/ai/brief", json={"force_refresh": True}).status_code == 200
    assert macro_client.post("/api/prebuy/ai-rank", json={"force_refresh": True}).status_code == 200
    assert len(captured) == 2
    assert '"macro_horizon":' in captured[0]
    assert '"macro_horizon":' in captured[1]


def test_parse_fred_zip_bytes_extracts_frequencies_and_filters_cutoff():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("README.txt", "Series list\n")
        zf.writestr(
            "daily.csv",
            "observation_date,DFII10,BAMLH0A0HYM2\n"
            "2023-12-29,2.10,3.80\n"
            "2025-01-02,.,3.55\n"
            "2025-01-03,2.25,3.50\n",
        )
        zf.writestr(
            "monthly.csv",
            "observation_date,TSIFRGHT\n"
            "2024-05-01,134.2\n"
            "2025-02-01,136.4\n",
        )

    parsed = me._parse_fred_zip_bytes(
        buf.getvalue(),
        ["DFII10", "BAMLH0A0HYM2", "TSIFRGHT"],
        start_dt="2025-01-01",
    )
    assert parsed["DFII10"] == [("2025-01-03", 2.25)]
    assert parsed["BAMLH0A0HYM2"] == [("2025-01-02", 3.55), ("2025-01-03", 3.50)]
    assert parsed["TSIFRGHT"] == [("2025-02-01", 136.4)]


def test_briefcase_geo_bridge_emits_divergence_and_dynamic_refresh(macro_client, monkeypatch):
    monkeypatch.setattr(
        me,
        "_collect_all_macro_sources",
        lambda conn: _sample_raw_sources(goldilocks=True, diverge=False),
    )
    assert macro_client.get("/api/markets/macro-horizon?force_refresh=true").status_code == 200

    # Initially no Briefcase snapshot entries -> zero briefcase divergence, clean empty geo_pulse
    initial = macro_client.get("/api/markets/macro-horizon").json()
    assert initial.get("briefcase_geo_pulse") == {}
    assert not any(d.get("id") == "briefcase_geo_energy" for d in initial.get("divergences", []))

    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        has_sitroom = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sitroom_snapshot_cache'"
        ).fetchone()
        if has_sitroom is None:
            pytest.skip("Briefcase integration test skipped in Standalone Alpha")
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            (
                "market_proxies",
                json.dumps(
                    [
                        {"symbol": "CL=F", "name": "WTI Crude Oil", "price": 89.50, "change_pct": 0.032},
                        {"symbol": "BZ=F", "name": "Brent Crude Oil", "price": 92.10, "change_pct": 0.028},
                        {"symbol": "XLE", "name": "Energy Select", "price": 61.20, "change_pct": 0.015},
                    ]
                ),
                now_iso,
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            (
                "polymarket_markets",
                json.dumps(
                    [
                        {
                            "title": "Military action against key transit strait by Q2?",
                            "theater": "iran_me",
                            "yes_prob": 44.0,
                            "change_24h_pts": 12.0,
                            "volume_24h": 45000.0,
                        },
                        {
                            "title": "US-Iran effective ceasefire continues through year end?",
                            "theater": "iran_me",
                            "yes_prob": 92.0,
                            "change_24h_pts": 6.0,
                            "volume_24h": 50000.0,
                        },
                    ]
                ),
                now_iso,
            ),
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            (
                "local_osint_triage",
                json.dumps(
                    {
                        "clusters": [
                            {
                                "headline": "Maritime tanker disruptions escalate across Strait",
                                "theater": "iran_me",
                                "severity": "critical",
                                "escalation_score": 91,
                            }
                        ],
                        "watch_triage": [
                            {
                                "rule_keyword": "Strait of Hormuz",
                                "urgency": "high",
                                "rationale": "Multiple tanker advisories issued.",
                            }
                        ],
                    }
                ),
                now_iso,
            ),
        )
        conn.commit()

    # Pure cached GET dynamically picks up Briefcase SQLite bridge without force_refresh
    refreshed = macro_client.get("/api/markets/macro-horizon").json()
    geo = refreshed.get("briefcase_geo_pulse") or {}
    assert geo.get("has_stress") is True
    assert len(geo.get("escalation_odds") or []) == 1  # ceasefire market excluded
    assert len(geo.get("critical_clusters") or []) == 1
    assert len(geo.get("watch_alerts") or []) == 1
    divs = [d for d in refreshed.get("divergences", []) if d.get("id") == "briefcase_geo_energy"]
    assert len(divs) == 1
    assert divs[0]["action_hash"] == "#/sitroom/desk"
    assert "WTI Crude" in divs[0]["detail"]

    # Fault-isolation: missing sitroom_snapshot_cache table returns {} cleanly
    with database.get_connection() as conn:
        conn.execute("DROP TABLE sitroom_snapshot_cache")
        conn.commit()
        assert me._read_briefcase_geo_pulse(conn) == {}


def test_portfolio_macro_alignment_and_ai_audit_context(macro_client, monkeypatch):
    monkeypatch.setattr(
        me,
        "_collect_all_macro_sources",
        lambda conn: _sample_raw_sources(goldilocks=True, diverge=False),
    )
    assert macro_client.get("/api/markets/macro-horizon?force_refresh=true").status_code == 200

    now_iso = datetime.now(timezone.utc).isoformat()
    with database.get_connection() as conn:
        stock_schema.save_settings(conn, {"portfolio_cash": "5000"})
        conn.execute(
            """
            INSERT OR REPLACE INTO stocks (
                symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist,
                price, composite_score, signal_tier, data_source, last_updated
            ) VALUES
                ('MSFT', 'MSFT', 'Microsoft', 'Information Technology', 0, 1, 400.0, 86.0, 'Strong Buy', 'test', ?),
                ('NEE', 'NEE', 'NextEra Energy', 'Utilities', 0, 1, 75.0, 62.0, 'Hold / Watch', 'test', ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()

    assert macro_client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "shares": 25, "avg_cost": 350.0, "sleeve": "core"}).status_code == 200
    assert macro_client.post("/api/portfolio/holdings", json={"symbol": "NEE", "shares": 40, "avg_cost": 70.0, "sleeve": "core"}).status_code == 200

    resp = macro_client.get("/api/portfolio")
    assert resp.status_code == 200
    body = resp.json()
    by_sym = {h["symbol"]: h for h in body["holdings"]}
    assert by_sym["MSFT"]["macro_sector_stance"] == "tailwind"
    assert by_sym["NEE"]["macro_sector_stance"] == "headwind"

    ma = body.get("macro_alignment")
    assert ma is not None
    assert ma["quadrant"] == "Goldilocks"
    assert ma["tailwind_count"] == 1
    assert ma["headwind_count"] == 1
    # MSFT=10000 (55.6%), NEE=3000 (16.7%), Cash=5000 (27.8%), Invested=72.2% vs Goldilocks 75-95%
    assert ma["tailwind_weight_pct"] > ma["headwind_weight_pct"]
    assert ma["exposure_status"] == "below_band"

    captured_prompts = []
    monkeypatch.setattr(port_mod, "get_markets_overview", lambda force_refresh=False: {"sentiment": {"score": 55, "sentiment": "Neutral"}})
    monkeypatch.setattr(port_mod, "summarize_opening_tape_for_ai", lambda ov: {})
    monkeypatch.setattr(
        port_mod,
        "call_gemini_json",
        lambda api_key, prompt, temperature=0.25, **kw: captured_prompts.append(prompt) or {
            "grade": "B+",
            "summary": "Portfolio leans secular growth in Goldilocks.",
            "risks": ["Under-invested vs 75-95% band."],
            "trim_candidates": ["NEE (headwind sector)."],
            "add_ideas": ["Deploy cash selectively into tech compounders."],
            "action_tickers": ["MSFT", "NEE"],
        },
    )
    rev = macro_client.post("/api/portfolio/ai-review", json={"force_refresh": True})
    assert rev.status_code == 200
    assert len(captured_prompts) == 1
    assert '"macro_horizon":' in captured_prompts[0]
    assert '"Goldilocks"' in captured_prompts[0]
