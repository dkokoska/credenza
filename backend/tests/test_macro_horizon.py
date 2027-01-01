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
    ccsa_pts = (
        [("2025-11-01", 1840000.0), ("2026-08-30", 1740000.0), ("2026-10-30", 1680000.0), ("2026-11-30", 1640000.0)]
        if goldilocks
        else [("2025-11-01", 1720000.0), ("2026-08-30", 1820000.0), ("2026-10-30", 1920000.0), ("2026-11-30", 2010000.0)]
    )
    unrate_pts = (
        [("2025-11-01", 4.4), ("2026-11-01", 4.0)]
        if goldilocks
        else [("2025-11-01", 4.0), ("2026-11-01", 4.7)]
    )
    sahm_pts = [("2026-10-01", -0.02 if goldilocks else 0.52)]
    temp_pts = (
        [("2025-11-01", 2465.0), ("2026-08-01", 2490.0), ("2026-11-01", 2520.0)]
        if goldilocks
        else [("2025-11-01", 2560.0), ("2026-08-01", 2500.0), ("2026-11-01", 2440.0)]
    )
    jolts_open_pts = (
        [("2025-11-01", 7200.0), ("2026-11-01", 7750.0)]
        if goldilocks
        else [("2025-11-01", 7800.0), ("2026-11-01", 6800.0)]
    )
    jolts_quits_pts = (
        [("2025-11-01", 2.0), ("2026-08-01", 2.0), ("2026-11-01", 2.1)]
        if goldilocks
        else [("2025-11-01", 2.1), ("2026-08-01", 1.8), ("2026-11-01", 1.6)]
    )
    ahe_pts = (
        [("2025-11-01", 37.00), ("2026-11-01", 38.11)]  # +3.0% YoY Goldilocks
        if goldilocks
        else [("2025-11-01", 37.00), ("2026-11-01", 38.74)]  # +4.7% YoY Wage Heat
    )
    m2_pts = (
        [("2025-11-01", 22000.0), ("2026-11-01", 23100.0)]  # +5.0% YoY Expanding
        if goldilocks
        else [("2025-11-01", 22000.0), ("2026-11-01", 21600.0)]  # -1.8% YoY Contracting
    )
    usd_pts = (
        [("2025-11-01", 124.0), ("2026-08-30", 121.0), ("2026-11-30", 119.0)]  # easing USD
        if goldilocks
        else [("2025-11-01", 118.0), ("2026-08-30", 122.0), ("2026-11-30", 127.0)]  # tightening USD
    )
    ig_pts = [(dt, 0.90 - idx * 0.001 if not diverge else 1.10 + idx * 0.004) for idx, dt in enumerate(dates)]
    t10y2y_pts = (
        [("2026-08-30", 0.35), ("2026-11-30", 0.65)]
        if goldilocks
        else [("2026-08-30", 0.40), ("2026-11-30", -0.25)]
    )
    t10y3m_pts = [("2026-11-30", 0.70 if goldilocks else -0.35)]
    pce_pts = (
        [("2025-11-01", 125.0), ("2026-11-01", 127.75)]  # +2.2% YoY On Target
        if goldilocks
        else [("2025-11-01", 125.0), ("2026-11-01", 129.0)]  # +3.2% YoY Sticky
    )
    wti_pts = (
        [("2025-11-01", 72.0), ("2026-08-30", 67.0), ("2026-11-30", 64.0)]  # Disinflationary
        if goldilocks
        else [("2025-11-01", 58.0), ("2026-08-30", 74.0), ("2026-11-30", 88.0)]  # Inflation Tax
    )
    bk_pts = [(dt, 20100.0 + idx * 5.0) for idx, dt in enumerate(dates)]

    spx_close = pd.Series([5900.0 + idx * 2.0 for idx in range(len(dates))], index=pd.to_datetime(dates))
    xhb_close = pd.Series([115.0 + idx * 0.15 for idx in range(len(dates))], index=pd.to_datetime(dates))
    spy_close = pd.Series([590.0 + idx * 0.2 for idx in range(len(dates))], index=pd.to_datetime(dates))
    rsp_close = pd.Series([180.0 + idx * 0.12 for idx in range(len(dates))], index=pd.to_datetime(dates))
    hyg_close = pd.Series([78.0 + idx * 0.02 for idx in range(len(dates))], index=pd.to_datetime(dates))
    lqd_close = pd.Series([108.0 + idx * 0.01 for idx in range(len(dates))], index=pd.to_datetime(dates))
    hg_close = pd.Series([4.5 + idx * 0.008 for idx in range(len(dates))], index=pd.to_datetime(dates))
    gc_close = pd.Series([2800.0 - idx * 0.5 for idx in range(len(dates))], index=pd.to_datetime(dates))
    xly_close = pd.Series([200.0 + idx * 0.15 for idx in range(len(dates))], index=pd.to_datetime(dates))
    xlp_close = pd.Series([80.0 + idx * 0.02 for idx in range(len(dates))], index=pd.to_datetime(dates))
    vix_close = pd.Series([15.0 if not diverge else 24.0] * len(dates), index=pd.to_datetime(dates))
    vvix_close = pd.Series([92.0] * len(dates), index=pd.to_datetime(dates))
    skew_close = pd.Series([128.0] * len(dates), index=pd.to_datetime(dates))

    return {
        "fred": {
            "WALCL": walcl,
            "RRPONTSYD": rrp,
            "TOTBKCR": bk_pts,
            "M2SL": m2_pts,
            "DTWEXBGS": usd_pts,
            "BAMLH0A0HYM2": hy,
            "BAMLH0A3HYC": ccc,
            "BAMLC0A0CM": ig_pts,
            "NFCI": nfci,
            "DRTSCILM": sloos,
            "GDPNOW": [("2026-10-01", gdp_val - 0.3), ("2026-11-15", gdp_val)],
            "WEI": wei_pts,
            "T10Y2Y": t10y2y_pts,
            "T10Y3M": t10y3m_pts,
            "PCEPILFE": pce_pts,
            "DCOILWTICO": wti_pts,
            "SAHMREALTIME": sahm_pts,
            "ICSA": icsa_pts,
            "CCSA": ccsa_pts,
            "UNRATE": unrate_pts,
            "TEMPHELPS": temp_pts,
            "JTSJOL": jolts_open_pts,
            "JTSQUR": jolts_quits_pts,
            "CES0500000003": ahe_pts,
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
                "am_net_pct": 30.0 if not diverge else 48.0,
                "lev_chg_4w": -2.0,
                "am_chg_4w": 1.2,
            },
            {
                "key": "ust10y",
                "label": "10Y US Treasury",
                "report_date": "2026-11-28",
                "open_interest": 4200000,
                "lev_net_pct": -35.0,
                "am_net_pct": 42.0,
                "lev_chg_4w": -1.5,
                "am_chg_4w": 2.0,
            },
            {
                "key": "vix",
                "label": "VIX Futures",
                "report_date": "2026-11-28",
                "open_interest": 450000,
                "lev_net_pct": -4.0 if not diverge else -22.0,
                "am_net_pct": -1.0,
                "lev_chg_4w": 2.0,
                "am_chg_4w": 0.0,
            },
        ],
        "odds": [
            {
                "source": "Kalshi",
                "title": "Will there be a recession in 2027?",
                "category": "Recession",
                "probability_pct": 18.0 if not diverge else 48.0,
                "volume_usd": 120000.0,
            },
            {
                "source": "Kalshi",
                "title": "Will the Federal Reserve Cut rates by 25bps at next meeting?" if not diverge else "Will the Federal Reserve Hike rates by 25bps at their January 2027 meeting?",
                "category": "FOMC Next",
                "probability_pct": 62.0 if not diverge else 88.0,
                "volume_usd": 210000.0,
            },
        ],
        "xasset": {
            "^GSPC": spx_close,
            "XHB": xhb_close,
            "SPY": spy_close,
            "RSP": rsp_close,
            "HYG": hyg_close,
            "LQD": lqd_close,
            "HG=F": hg_close,
            "GC=F": gc_close,
            "XLY": xly_close,
            "XLP": xlp_close,
            "^VIX": vix_close,
            "^VVIX": vvix_close,
            "^SKEW": skew_close,
        },
        "internal": {
            "universe_count": 50,
            "pct_above_50dma": 64.0 if not diverge else 36.0,
            "pct_above_200dma": 68.0 if not diverge else 42.0,
            "upgrades_7d": 18,
            "downgrades_7d": 4,
            "breadth_net_7d": 14 if not diverge else -10,
            "insider_buys": 8,
            "insider_sells": 4,
            "insider_buy_pct": 30.0 if not diverge else 8.0,
            "filings_checked": 6,
            "escalating_risk_pct": 55.0 if not diverge else 80.0,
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
    assert len(b1["pillars"]) == 6
    assert round(sum(p["weight"] for p in b1["pillars"]), 4) == 1.0
    labor_p = next(p for p in b1["pillars"] if p["key"] == "labor_wages")
    assert {ind["key"] for ind in labor_p["indicators"]} == {
        "claims",
        "continued_claims",
        "sahm_rule",
        "temp_help",
        "jolts_quits",
        "wage_growth",
    }
    assert b1["labor_pulse"]["status"] == "Healthy"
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
    assert "temp_help_canary" in div_ids
    assert "wage_inflation_heat" in div_ids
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


def test_labor_wages_goldilocks_vs_freeze_and_metis_proactive_nudges(macro_client, monkeypatch):
    # 1. Goldilocks wages (3.0% YoY) score bullish; overheating wages (4.7% YoY) score bearish and push inflation axis up
    with database.get_connection() as conn:
        gold = me._synthesize_macro_horizon(conn, _sample_raw_sources(goldilocks=True, diverge=False))
        hot = me._synthesize_macro_horizon(conn, _sample_raw_sources(goldilocks=False, diverge=True))

    gold_labor = next(p for p in gold["pillars"] if p["key"] == "labor_wages")
    gold_wage = next(i for i in gold_labor["indicators"] if i["key"] == "wage_growth")
    assert gold_wage["status"] == "Goldilocks"
    assert gold_wage["tone"] == "bullish"

    hot_labor = next(p for p in hot["pillars"] if p["key"] == "labor_wages")
    hot_wage = next(i for i in hot_labor["indicators"] if i["key"] == "wage_growth")
    assert hot_wage["status"] == "Wage Heat"
    assert hot_wage["tone"] == "bearish"
    assert hot["inflation_axis"] > gold["inflation_axis"]

    # 2. Low-Fire / Low-Hire divergence when initial claims stay calm (195k) while continued claims surge (+13% 13W)
    freeze_raw = _sample_raw_sources(goldilocks=True, diverge=False)
    freeze_raw["fred"]["CCSA"] = [
        ("2025-11-01", 1700000.0),
        ("2026-08-30", 1750000.0),
        ("2026-10-30", 1880000.0),
        ("2026-11-30", 1980000.0),
    ]
    with database.get_connection() as conn:
        freeze_snap = me._synthesize_macro_horizon(conn, freeze_raw)
    assert any(d["id"] == "low_fire_low_hire" for d in freeze_snap["divergences"])

    # 3. Metis high-severity proactive labor nudges respect market-day gate & 7d cooldown
    import sqlite3
    from app.core import metis_db, metis_proactive

    mconn = sqlite3.connect(":memory:")
    mconn.row_factory = sqlite3.Row
    mconn.execute("CREATE TABLE core_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    metis_db.init_metis_schema(mconn)

    # Save hot labor snapshot in macro_client DB and redirect alpha_conn_for to read from it
    monkeypatch.setattr(me, "_collect_all_macro_sources", lambda _c: _sample_raw_sources(goldilocks=False, diverge=True))
    macro_client.get("/api/markets/macro-horizon?force_refresh=true")

    from contextlib import contextmanager

    @contextmanager
    def _fake_alpha_conn(_c):
        with database.get_connection() as aconn:
            yield aconn

    monkeypatch.setattr("app.apps.stocks.db.alpha_conn_for", _fake_alpha_conn)
    monkeypatch.setattr(metis_proactive, "is_briefcase_standalone", lambda: False)
    monkeypatch.setattr(metis_proactive, "_is_us_market_day", lambda _dt: True)
    monkeypatch.setattr("app.core.metis_sparks.maybe_emit_spark_nudge", lambda *a, **kw: None)

    now_t = datetime(2027, 1, 5, 16, 0, tzinfo=timezone.utc)
    res1 = metis_proactive.run_metis_proactive_pulse(mconn, now_utc=now_t)
    titles1 = [n["title"] for n in res1.get("nudges", []) if n.get("title", "").startswith("Macro Labor Break:")]
    assert len(titles1) == 3  # sahm, temp_help (-4.7% <= -3.0%), wage_heat (+4.7% >= 4.2%)
    assert all(n["action_hash"] == "#/macro?tab=pillars" for n in res1.get("nudges", []) if n.get("title", "").startswith("Macro Labor Break:"))

    # Immediate rerun within 7d cooldown emits 0 duplicate labor alerts
    res2 = metis_proactive.run_metis_proactive_pulse(mconn, now_utc=now_t)
    titles2 = [n["title"] for n in res2.get("nudges", []) if n.get("title", "").startswith("Macro Labor Break:")]
    assert titles2 == []
    mconn.close()


def test_parse_fred_multicolumn_csv_same_frequency_and_cutoff():
    raw_csv = (
        "observation_date,TEMPHELPS,JTSJOL,JTSQUR,CES0500000003\n"
        "2024-12-01,2500.0,7300,2.0,35.70\n"
        "2025-11-01,2465.5,7170,1.9,37.00\n"
        "2026-10-01,.,7739,2.1,37.98\n"
        "2026-11-01,2510.1,,.,38.10\n"
    )
    parsed = me._parse_fred_multicolumn_csv(
        raw_csv,
        ["TEMPHELPS", "JTSJOL", "JTSQUR", "CES0500000003"],
        "2025-01-01",
    )
    assert parsed["TEMPHELPS"] == [("2025-11-01", 2465.5), ("2026-11-01", 2510.1)]
    assert parsed["JTSJOL"] == [("2025-11-01", 7170.0), ("2026-10-01", 7739.0)]
    assert parsed["JTSQUR"] == [("2025-11-01", 1.9), ("2026-10-01", 2.1)]
    assert parsed["CES0500000003"] == [("2025-11-01", 37.0), ("2026-10-01", 37.98), ("2026-11-01", 38.1)]


def test_five_pillar_street_refinements_and_expired_odds_filter(macro_client):
    raw = _sample_raw_sources(goldilocks=True, diverge=False)
    # Inject an expired prior-year Polymarket recession contract (must be ignored!)
    raw["odds"].append(
        {
            "source": "Polymarket",
            "title": "US recession by end of 2026?",
            "category": "Recession",
            "probability_pct": 0.4,
            "volume_usd": 2600000.0,
        }
    )
    # Trigger credit bifurcation (CCC >= 1100 bps while IG <= 115 bps)
    raw["fred"]["BAMLH0A3HYC"] = [("2026-10-01", 12.80), ("2026-11-30", 13.40)]
    raw["fred"]["BAMLC0A0CM"] = [("2026-10-01", 0.92), ("2026-11-30", 0.96)]
    # Test AM crowded long tempering HF short squeeze
    raw["cftc"][0]["lev_net_pct"] = -23.3
    raw["cftc"][0]["am_net_pct"] = 50.1

    with database.get_connection() as conn:
        snap = me._synthesize_macro_horizon(conn, raw)

    by_key = {p["key"]: p for p in snap["pillars"]}
    # Pillar 1: 5 cards with TGA/RRP sub-text
    assert {i["key"] for i in by_key["liquidity"]["indicators"]} == {
        "net_liquidity", "sofr_spread", "bank_credit", "m2_supply", "broad_usd"
    }
    nl_ind = next(i for i in by_key["liquidity"]["indicators"] if i["key"] == "net_liquidity")
    assert "TGA $" in nl_ind["delta_label"] and "RRP $" in nl_ind["delta_label"]

    # Pillar 2: 5 cards + CCC-vs-IG bifurcation divergence
    assert {i["key"] for i in by_key["credit"]["indicators"]} == {
        "hy_oas", "ccc_oas", "ig_oas", "nfci", "sloos"
    }
    assert any(d["id"] == "credit_quality_bifurcation" for d in snap["divergences"])

    # Pillar 3: 9 cards including yield_curve, core_pce, wti_crude
    assert {i["key"] for i in by_key["growth_inflation"]["indicators"]} == {
        "gdpnow", "wei", "oecd_cli", "yield_curve", "freight", "real_yield", "core_pce", "t5yifr", "wti_crude"
    }

    # Pillar 4: 4 cards, expired 2026 recession contract excluded (18.0%, NOT 9.2%), AM+HF mixed status
    assert {i["key"] for i in by_key["positioning_odds"]["indicators"]} == {
        "cftc_spx", "cftc_rates_vol", "prediction_odds", "fed_rate_odds"
    }
    rec_ind = next(i for i in by_key["positioning_odds"]["indicators"] if i["key"] == "prediction_odds")
    assert rec_ind["value"] == 18.0
    spx_ind = next(i for i in by_key["positioning_odds"]["indicators"] if i["key"] == "cftc_spx")
    assert spx_ind["status"] == "Mixed (AM Crowded / HF Short)"

    # Pillar 5: 5 cards including breadth_credit_confirm & copper_gold
    assert {i["key"] for i in by_key["cross_asset_internal"]["indicators"]} == {
        "cross_asset_vol", "housing_banks_semis", "breadth_credit_confirm", "copper_gold", "alpha_micro_macro"
    }
    # Verify Street-calibrated baselines: 60% 10-Q drift & 20% Form 4 buy shouldn't drag negative
    raw_neutral = _sample_raw_sources(goldilocks=True, diverge=False)
    raw_neutral["internal"].update({"pct_above_50dma": 50.0, "pct_above_200dma": 50.0, "breadth_net_7d": 0, "insider_buy_pct": 20.0, "escalating_risk_pct": 60.0})
    with database.get_connection() as conn:
        snap_n = me._synthesize_macro_horizon(conn, raw_neutral)
    ca_n = next(p for p in snap_n["pillars"] if p["key"] == "cross_asset_internal")
    alpha_n = next(i for i in ca_n["indicators"] if i["key"] == "alpha_micro_macro")
    assert alpha_n["tone"] == "neutral"

    # Hawkish hike divergence fires when FOMC hike odds >= 55%
    hot_raw = _sample_raw_sources(goldilocks=False, diverge=True)
    with database.get_connection() as conn:
        hot_snap = me._synthesize_macro_horizon(conn, hot_raw)
    assert any(d["id"] == "hawkish_fed_repricing" for d in hot_snap["divergences"])
    assert me._is_expired_or_prior_year_contract("US recession by end of 2026?", None, datetime(2027, 1, 2, tzinfo=timezone.utc)) is True
    assert me._is_expired_or_prior_year_contract("Will there be a recession in 2027?", None, datetime(2027, 1, 2, tzinfo=timezone.utc)) is False
