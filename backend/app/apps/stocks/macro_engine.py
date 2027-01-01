from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import math
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple
import zipfile

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
)
from .insider import INSIDER_FEED_CACHE_KEY
from .schema import get_score_deltas_7d

MACRO_CACHE_KEY = "macro_horizon_snapshot"
MACRO_FORECAST_CACHE_PREFIX = "macro_horizon_ai_forecast"
MACRO_TTL_SECONDS = 4 * 3600

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
}

_SECTOR_ALIASES: Dict[str, str] = {
    "technology": "technology",
    "information technology": "technology",
    "consumer cyclical": "consumer cyclical",
    "consumer discretionary": "consumer cyclical",
    "consumer defensive": "consumer defensive",
    "consumer staples": "consumer defensive",
    "financial services": "financial services",
    "financials": "financial services",
    "healthcare": "healthcare",
    "health care": "healthcare",
    "basic materials": "basic materials",
    "materials": "basic materials",
    "communication services": "communication services",
    "industrials": "industrials",
    "energy": "energy",
    "utilities": "utilities",
    "real estate": "real estate",
}

ALL_SECTORS: List[str] = [
    "Technology",
    "Communication Services",
    "Consumer Cyclical",
    "Industrials",
    "Financial Services",
    "Energy",
    "Basic Materials",
    "Healthcare",
    "Consumer Defensive",
    "Utilities",
    "Real Estate",
]

QUADRANT_PLAYBOOKS: Dict[str, Dict[str, Any]] = {
    "Goldilocks": {
        "quadrant": "Goldilocks",
        "regime_label": "Expansion / Disinflation",
        "favored_sectors": ["Technology", "Communication Services", "Consumer Cyclical", "Industrials"],
        "headwind_sectors": ["Utilities", "Consumer Defensive", "Energy"],
        "equity_exposure_band": "75%–95% Invested",
        "cash_posture": "Minimal reserve above Barbell safety buffer",
        "entry_rule": "Full / standard tranche sizing on pullbacks above rising 20D/50D SMAs; favor durable compounders and secular growth.",
        "exit_rule": "Give core winners room; trail stops below 50D SMA or structural support rather than selling early.",
        "tranche_modifier": 1.0,
        "buy_hurdle_delta_pct": 0.0,
        "historical_examples": "2017 Global Sync Expansion, 2023–2024 AI Disinflation Run",
        "education_summary": (
            "Rising real growth paired with cooling inflation compresses discount rates while expanding margins—"
            "historically the strongest regime for duration equities, semis, and cyclical growth."
        ),
    },
    "Reflation": {
        "quadrant": "Reflation",
        "regime_label": "Boom / Rising Prices",
        "favored_sectors": ["Energy", "Basic Materials", "Industrials", "Financial Services"],
        "headwind_sectors": ["Utilities", "Real Estate", "Consumer Defensive"],
        "equity_exposure_band": "65%–85% Invested",
        "cash_posture": "Keep opportunistic liquidity ready for rate spikes",
        "entry_rule": "Standard sizing in cyclicals, pricing-power producers, and financials; require wider margin of safety on long-duration high-P/E names.",
        "exit_rule": "Respect 10Y real-yield breakouts as valuation headwinds for unprofitable/high-multiple tech; rotate toward cash-flow cyclicals.",
        "tranche_modifier": 0.85,
        "buy_hurdle_delta_pct": 2.0,
        "historical_examples": "2016 Post-Oil Rebound, Late 2020–Early 2021 Reopening",
        "education_summary": (
            "Growth is accelerating alongside firmer inflation and yields. Commodities, industrials, and banks outperform, "
            "while bond proxies and ultra-long duration multiples face rate gravity."
        ),
    },
    "Stagflation": {
        "quadrant": "Stagflation",
        "regime_label": "Slowing Growth / Sticky Inflation",
        "favored_sectors": ["Energy", "Healthcare", "Consumer Defensive", "Utilities"],
        "headwind_sectors": ["Consumer Cyclical", "Technology", "Real Estate", "Financial Services"],
        "equity_exposure_band": "40%–65% Invested",
        "cash_posture": "Hold elevated T-Bill / Barbell reserve above permanent buffer",
        "entry_rule": "Restrict new entries to 1/3–1/2 starter tranches; demand +5% higher PT upside hurdle and hard margin stability.",
        "exit_rule": "Tighten trailing stops on swing sleeves and high-beta multiples; harvest rallies into resistance.",
        "tranche_modifier": 0.5,
        "buy_hurdle_delta_pct": 5.0,
        "historical_examples": "2022 Rate-Hike Inflation Shock",
        "education_summary": (
            "Slowing demand combined with sticky prices traps central banks from easing quickly. "
            "Both long-duration growth multiples and lower-margin cyclicals compress together."
        ),
    },
    "Deflationary Slowdown": {
        "quadrant": "Deflationary Slowdown",
        "regime_label": "Contracting Growth / Cooling Prices",
        "favored_sectors": ["Healthcare", "Consumer Defensive", "Utilities", "Real Estate"],
        "headwind_sectors": ["Energy", "Basic Materials", "Industrials", "Financial Services"],
        "equity_exposure_band": "45%–70% Invested (Barbell Defense)",
        "cash_posture": "Preserve cash & duration while waiting for liquidity pivot",
        "entry_rule": "Stagger 1/3 starters only into stabilized quality compounders or falling-yield beneficiaries; reject falling knives.",
        "exit_rule": "Trim economically sensitive cyclicals on high-yield credit-spread spikes; focus on balance-sheet fortress names.",
        "tranche_modifier": 0.6,
        "buy_hurdle_delta_pct": 4.0,
        "historical_examples": "2015–2016 Industrial Recession Scare, Q4 2018 Fed Tightening Scare",
        "education_summary": (
            "Cooling inflation lets bond yields fall, but weakening earnings and widening credit spreads punish cyclical leverage. "
            "Quality balance sheets, healthcare, and rate-sensitive defensives lead until Fed liquidity turns."
        ),
    },
}

INDICATOR_EDUCATION: Dict[str, Dict[str, str]] = {
    "net_liquidity": {
        "why_it_matters": "Net Liquidity (Fed Assets − Treasury General Account − ON RRP) measures actual reserve dollars circulating through US financial plumbing, alongside TGA and ON RRP valve levels.",
        "bullish_rule": "4W/13W expansions feed bank reserves and support equity P/E multiples with a 1–3 week lead.",
        "bearish_rule": "Rapid TGA refills or QT drains reserve liquidity and triggers air-pockets in high-beta multiples.",
        "lead_time": "1–3 weeks",
    },
    "m2_supply": {
        "why_it_matters": "U.S. M2 Money Supply (`M2SL`) tracks broad checking, savings, and money-market liquidity in the real economy.",
        "bullish_rule": "Steady +3% to +7% YoY growth supports nominal GDP, bank deposits, and asset valuations without overheating.",
        "bearish_rule": "Contraction (<0% YoY) drains liquidity; extreme surges (>10% YoY) risk reigniting inflation.",
        "lead_time": "3–6 months",
    },
    "broad_usd": {
        "why_it_matters": "Trade-Weighted Broad US Dollar (`DTWEXBGS`) gauges global dollar liquidity and FX translation headwinds for S&P 500 multinationals.",
        "bullish_rule": "Stable or softening USD eases global financial conditions and boosts international earnings.",
        "bearish_rule": "Sharp USD surges (+3% 13W or +4% YoY) tighten global dollar funding and pressure commodities/tech.",
        "lead_time": "2–8 weeks",
    },
    "sofr_spread": {
        "why_it_matters": "SOFR vs. EFFR and the 99th–1st percentile SOFR tail spread detect overnight Treasury collateral and dealer balance-sheet bottlenecks.",
        "bullish_rule": "SOFR–EFFR near 0 to +3 bps and tight tail spread (<12 bps) confirm frictionless repo funding.",
        "bearish_rule": "Spikes above +10–15 bps or wide intraday tails warn of acute funding stress before VIX spikes.",
        "lead_time": "Days to 2 weeks",
    },
    "bank_credit": {
        "why_it_matters": "Weekly Federal Reserve commercial bank credit (`TOTBKCR`) shows whether private banks are creating or shrinking real-economy credit.",
        "bullish_rule": "Positive 13W bank credit growth cushions corporate cash flows and small-business hiring.",
        "bearish_rule": "Contracting bank credit precedes earnings slowdowns and higher corporate default rates.",
        "lead_time": "1–3 months",
    },
    "ig_oas": {
        "why_it_matters": "ICE BofA Investment Grade Corporate Spread (`BAMLC0A0CM`) prices credit risk for blue-chip borrowers—paired against CCC distress to catch credit bifurcation.",
        "bullish_rule": "Tight spreads (<105 bps) confirm strong blue-chip balance sheets and open capital markets.",
        "bearish_rule": "Spreads >=140 bps or jumping >=+20 bps in 4W signal tightening corporate funding across quality tiers.",
        "lead_time": "2–6 weeks",
    },
    "hy_oas": {
        "why_it_matters": "ICE BofA High Yield Option-Adjusted Spread (`BAMLH0A0HYM2`) prices junk-bond default risk—credit almost always reprices stress earlier than equities.",
        "bullish_rule": "Tight/falling spreads (<350–400 bps or narrowing over 4W) validate equity risk appetite.",
        "bearish_rule": "Widening >+35 bps in 4 weeks or crossing 475+ bps signals equity drawdown risk.",
        "lead_time": "2–6 weeks",
    },
    "ccc_oas": {
        "why_it_matters": "CCC & Lower distress spreads (`BAMLH0A3HYC`) isolate the weakest corporate borrowers—the first domino in a credit cycle turn.",
        "bullish_rule": "Stable or tightening CCC spreads show healthy risk transmission down the capital stack.",
        "bearish_rule": "Surges above 1,000–1,200 bps or sharp 4W jumps warn of hidden balance-sheet stress.",
        "lead_time": "2–8 weeks",
    },
    "nfci": {
        "why_it_matters": "Chicago Fed National Financial Conditions Index (`NFCI`) blends 105 money, debt, equity, and shadow-banking indicators every week.",
        "bullish_rule": "Negative values (< 0) indicate looser-than-average financial conditions supportive of risk assets.",
        "bearish_rule": "Positive readings or rapid tightening over 4 weeks signal broad cross-market stress.",
        "lead_time": "2–6 weeks",
    },
    "sloos": {
        "why_it_matters": "Fed Senior Loan Officer Opinion Survey (`DRTSCILM`) tracks net % of banks tightening C&I business loans—a premier cycle leading indicator.",
        "bullish_rule": "Near 0% or easing (< 10%) unlocks capex and cyclical earnings growth 6–9 months ahead.",
        "bearish_rule": "Above +25% tightening reliably precedes weaker payrolls and profit contractions.",
        "lead_time": "6–9 months",
    },
    "gdpnow": {
        "why_it_matters": "Atlanta Fed GDPNow tracks real-time quarterly US GDP growth using incoming Census/BEA hard data releases.",
        "bullish_rule": "Positive momentum above +1.5%–2.0% supports cyclical revenue beat rates.",
        "bearish_rule": "Drops toward 0% or negative readings flag stall-speed macro risk.",
        "lead_time": "Real-time Coincident",
    },
    "wei": {
        "why_it_matters": "Weekly Economic Index (`WEI`) combines 10 high-frequency retail, staffing, rail, fuel, and claims series scaled to 4-quarter GDP.",
        "bullish_rule": "Steady/rising above +2.0% confirms healthy underlying real activity.",
        "bearish_rule": "Sustained drop below +1.0% or sharp 8W deceleration warns of consumer/industrial cooling.",
        "lead_time": "2–6 weeks ahead of GDP",
    },
    "sahm_rule": {
        "why_it_matters": "Real-time Sahm Rule (`SAHMREALTIME`) flags recession onset when 3M avg unemployment rises >= 0.50 pts above its 12M low. Paired with headline U-3 (`UNRATE`) to show overall labor tightness.",
        "bullish_rule": "Below 0.25 pts with low/stable U-3 signals steady labor demand without recessionary feedback loops.",
        "bearish_rule": "At or above 0.50 pts has historically marked every US recession in modern data.",
        "lead_time": "Recession onset trigger",
    },
    "claims": {
        "why_it_matters": "Weekly Initial Jobless Claims (`ICSA`) is the timeliest read on layoffs before monthly payroll revisions.",
        "bullish_rule": "Sub-235k or falling 4W trajectory confirms tight labor markets and consumer resilience.",
        "bearish_rule": "Breakouts above 260k–300k with rising 4W trend signal softening consumer spending.",
        "lead_time": "2–4 weeks",
    },
    "continued_claims": {
        "why_it_matters": "Weekly Continued Jobless Claims (`CCSA`) measures how long laid-off workers remain unemployed—catching rehiring freezes ('low fire, low hire') even when initial layoffs look calm.",
        "bullish_rule": "Sub-1.75M and falling 4W confirms laid-off workers are finding jobs quickly.",
        "bearish_rule": "Above 1.95M or rising >=8% over 13 weeks signals rehiring friction and slowing labor absorption.",
        "lead_time": "4–8 weeks ahead of U-3",
    },
    "temp_help": {
        "why_it_matters": "Temporary Help Services payrolls (`TEMPHELPS`) are the first lever employers cut when demand softens and the first they add when turning up—a classic 6–9 month cycle canary.",
        "bullish_rule": "Positive YoY and 3M growth signals employers adding flexible capacity ahead of full-time hiring.",
        "bearish_rule": "Sustained contraction below -2.5% YoY reliably precedes full-time payroll losses and recession risk.",
        "lead_time": "6–9 months",
    },
    "jolts_quits": {
        "why_it_matters": "JOLTS Quits Rate (`JTSQUR`) captures worker confidence to switch jobs voluntarily, paired with Job Openings (`JTSJOL`) to gauge unfilled labor demand.",
        "bullish_rule": "Quits around 2.0%–2.4% with rising/stable openings shows healthy churn and worker confidence.",
        "bearish_rule": "Quits slipping <=1.7% signals workers hunkering down in a frozen hiring market.",
        "lead_time": "2–4 months",
    },
    "wage_growth": {
        "why_it_matters": "Average Hourly Earnings YoY (`CES0500000003`) drives consumer income and the Fed's services-inflation reaction function.",
        "bullish_rule": "Goldilocks band of 2.5%–3.7% YoY sustains real spending without forcing Fed tightening.",
        "bearish_rule": "Overheating >=4.2% YoY risks hawkish Fed rates & margin pressure; cooling <=1.8% flags demand stall.",
        "lead_time": "1–3 months for Fed pricing",
    },
    "oecd_cli": {
        "why_it_matters": "OECD Composite Leading Indicator (`CLI`, 100 = long-term trend) catches global industrial turning points across US, Eurozone, China, and Japan.",
        "bullish_rule": "Readings >100 and rising over 3M point to synchronized global cyclical expansion.",
        "bearish_rule": "Falling below 100 signals softening global export & manufacturing demand.",
        "lead_time": "4–6 months",
    },
    "real_yield": {
        "why_it_matters": "10Y TIPS Real Yield (`DFII10`) is the true inflation-adjusted risk-free hurdle rate that anchors equity valuation multiples.",
        "bullish_rule": "Cooling or stable real yields (<2.0% or falling 1M) expand P/E tolerance for growth stocks.",
        "bearish_rule": "Rapid spikes above 2.3%–2.7% compress valuation multiples across high-multiple equities.",
        "lead_time": "Immediate valuation impact",
    },
    "t5yifr": {
        "why_it_matters": "5Y5Y Forward Inflation Expectation (`T5YIFR`) measures whether long-run bond markets trust the Fed's inflation anchor (~2.0–2.4%).",
        "bullish_rule": "Anchored between 2.0% and 2.45% gives the Fed flexibility to support growth.",
        "bearish_rule": "Breakouts >2.6% force hawkish policy risk; plunges <1.8% signal deflation scare.",
        "lead_time": "1–3 months",
    },
    "core_pce": {
        "why_it_matters": "Core PCE Price Index YoY (`PCEPILFE`) is the Federal Reserve's official inflation gauge that drives FOMC rate hikes/cuts.",
        "bullish_rule": "At or below 2.4% YoY clears the Fed to stay accommodative and supports equity multiples.",
        "bearish_rule": "Sticky readings >=2.9% YoY keep the Fed hawkish and push real yields higher even when 5Y5Y looks calm.",
        "lead_time": "1–3 months for FOMC pricing",
    },
    "yield_curve": {
        "why_it_matters": "Treasury Yield Curve (`T10Y2Y` paired with `T10Y3M`) measures bank net-interest-margin incentives and market growth vs. policy tightness.",
        "bullish_rule": "Positive and gently steepening curve supports bank lending and mid-cycle expansion.",
        "bearish_rule": "Inverted (<0%) or rapidly bear-flattening curves (<=-0.35 pts in 3M) signal restrictive policy bite.",
        "lead_time": "6–18 months",
    },
    "wti_crude": {
        "why_it_matters": "WTI Crude Oil (`DCOILWTICO`) is a real-time consumer tax and headline-inflation driver feeding freight, fuel, and Fed inflation risk.",
        "bullish_rule": "Below $75/bbl or falling YoY acts as a disinflationary tailwind for consumer margins.",
        "bearish_rule": "Surges >=+20% YoY or >=$85/bbl act as an inflation tax pushing Fed hike odds higher.",
        "lead_time": "2–6 weeks for headline CPI/PCE",
    },
    "freight": {
        "why_it_matters": "U.S. DOT Freight Transportation Services Index (`TSIFRGHT`) tracks real physical freight tonnage moved across rail, truck, pipeline, and air.",
        "bullish_rule": "Positive 3M freight momentum validates real industrial and consumer goods demand.",
        "bearish_rule": "Sustained freight contraction (> -2% over 3M) flags inventory destocking or manufacturing slowdown.",
        "lead_time": "1–3 months",
    },
    "cftc_spx": {
        "why_it_matters": "CFTC Traders in Financial Futures blends Leveraged Funds (hedge funds) and Asset Managers net % of Open Interest in E-mini S&P 500 futures.",
        "bullish_rule": "Moderate HF shorts without extreme Asset Manager crowding offer balanced upside fuel.",
        "bearish_rule": "Crowded Asset Manager longs (>+38%–45%) temper HF short-squeeze signals (basis/cash-and-carry arb), while crowded HF longs raise pullback risk.",
        "lead_time": "Contrarian 2–8 weeks",
    },
    "cftc_rates_vol": {
        "why_it_matters": "CFTC 10Y Treasury and VIX Futures net % OI tracks institutional rate bets and volatility-short complacency.",
        "bullish_rule": "Balanced VIX futures with extreme 10Y HF shorts create bond-rally / rate-relief cushion.",
        "bearish_rule": "Crowded VIX net shorts (<-15%) signal complacency vulnerable to sudden vol spikes.",
        "lead_time": "Contrarian 2–6 weeks",
    },
    "prediction_odds": {
        "why_it_matters": "Kalshi & Polymarket aggregate live, real-money implied odds on active (non-expired) NBER recession contracts faster than static economist polls.",
        "bullish_rule": "Low recession odds (<25%) validate risk-on earnings durability.",
        "bearish_rule": "Rapid jumps in recession odds (>40%) demand defensive stops and quality tilts.",
        "lead_time": "Real-time forward pricing",
    },
    "fed_rate_odds": {
        "why_it_matters": "Real-money Kalshi FOMC contracts (`KXFEDDECISION`, `KXRATECUTCOUNT`, `KXFED`) price the market's immediate policy-rate path (hikes vs. holds vs. cuts).",
        "bullish_rule": "Easing/cut odds priced in without recession risk support valuation expansion.",
        "bearish_rule": "Elevated hike odds (>=50%–55%) act as a hawkish discount-rate headwind across multiples.",
        "lead_time": "Real-time policy pricing",
    },
    "cross_asset_vol": {
        "why_it_matters": "`^SKEW` (OTM put tail hedging) and `^VVIX` (volatility of VIX) capture institutional crash-protection buying before spot VIX breaks out.",
        "bullish_rule": "Calm VVIX (<100) and moderate SKEW (<135) indicate uncrowded, orderly hedging.",
        "bearish_rule": "Simultaneous SKEW >145 and VVIX >110 indicate institutions paying up for tail protection.",
        "lead_time": "Days to 3 weeks",
    },
    "housing_banks_semis": {
        "why_it_matters": "Relative ratios `XHB/SPY` (Housing), `KRE/XLF` (Regional Credit), `SMH/SPY` (Semis), and `SPHB/SPLV` (High Beta vs Low Vol) reveal internal cyclical leadership.",
        "bullish_rule": "Broad cyclical outperformance confirms healthy transmission from rates to growth.",
        "bearish_rule": "Housing and Regional Banks lagging SPY strongly warn of rate bite beneath index caps.",
        "lead_time": "2–6 weeks",
    },
    "breadth_credit_confirm": {
        "why_it_matters": "Equal-Weight vs. Cap-Weight (`RSP/SPY`) paired with Junk vs. Investment-Grade (`HYG/LQD`) separates genuine broad-market stress from narrow sector rotation.",
        "bullish_rule": "RSP/SPY holding up and HYG/LQD firm indicate credit and average stocks refuse to confirm panic.",
        "bearish_rule": "Both RSP/SPY and HYG/LQD breaking down confirm systemic risk-off transmission.",
        "lead_time": "1–4 weeks",
    },
    "copper_gold": {
        "why_it_matters": "Copper/Gold (`HG=F / GC=F`) is the classic Street macro growth barometer, paired with Consumer Discretionary vs. Staples (`XLY/XLP`).",
        "bullish_rule": "Rising Copper/Gold and XLY/XLP confirm reflationary real-economy demand and risk appetite.",
        "bearish_rule": "Falling Copper/Gold alongside staples leadership signals defensive growth slowing.",
        "lead_time": "1–3 months",
    },
    "alpha_micro_macro": {
        "why_it_matters": "Aggregates our own 500+ stock SQLite terminal using Street-calibrated baselines: >50/200 DMA breadth, 7D quant score upgrades, Form 4 buy % (normal ~20%), and 10-Q risk drift (legal baseline ~60%).",
        "bullish_rule": "Healthy >50DMA breadth (>55%) + above-normal Form 4 buys (>25%) + positive 7D upgrades confirm bottom-up fundamentals.",
        "bearish_rule": "Weak breadth (<40% >50DMA) paired with >=72% 10-Q escalating risk flags genuine corporate deterioration.",
        "lead_time": "1–4 weeks",
    },
}


def _clean_float(val: Any, decimals: int = 3) -> Optional[float]:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, decimals)


def _clamp_int(val: float, lo: int = -100, hi: int = 100) -> int:
    return int(round(max(lo, min(hi, float(val)))))


def _tone_from_score(score: int, thresh: int = 15) -> str:
    if score >= thresh:
        return "bullish"
    if score <= -thresh:
        return "bearish"
    return "neutral"


def _now_et() -> datetime:
    from .portfolio import _us_eastern_tz

    now_utc = datetime.now(timezone.utc)
    return now_utc.astimezone(_us_eastern_tz(now_utc))


def normalize_sector_name(sector: Optional[str]) -> Optional[str]:
    if not sector:
        return None
    key = str(sector).strip().lower()
    return _SECTOR_ALIASES.get(key, key)


def get_macro_sector_stance(sector: Optional[str], macro: Optional[Dict[str, Any]]) -> str:
    """Return 'tailwind', 'headwind', or 'neutral' for a stock sector given cached Macro Horizon."""
    norm = normalize_sector_name(sector)
    if not norm or not isinstance(macro, dict):
        return "neutral"
    posture = macro.get("action_posture") or {}
    favored = {normalize_sector_name(s) for s in (posture.get("favored_sectors") or [])}
    headwinds = {normalize_sector_name(s) for s in (posture.get("headwind_sectors") or [])}
    if norm in favored:
        return "tailwind"
    if norm in headwinds:
        return "headwind"
    return "neutral"


# ---------------------------------------------------------------------------
# Fault-Isolated Live Keyless Fetchers
# ---------------------------------------------------------------------------


def _parse_fred_csv(text: str) -> List[Tuple[str, float]]:
    out: List[Tuple[str, float]] = []
    reader = csv.reader(io.StringIO(text))
    next(reader, None)  # skip header
    for row in reader:
        if len(row) < 2:
            continue
        dt_str, val_str = row[0].strip(), row[1].strip()
        if not dt_str or not val_str or val_str == ".":
            continue
        try:
            out.append((dt_str, float(val_str)))
        except ValueError:
            continue
    return out


def _parse_fred_multicolumn_csv(
    raw_text: str,
    wanted_ids: List[str],
    start_dt: str,
) -> Dict[str, List[Tuple[str, float]]]:
    """Parse a single- or multi-column FRED CSV string into sorted (date, val) series."""
    out: Dict[str, List[Tuple[str, float]]] = {sid: [] for sid in wanted_ids}
    wanted_set = set(wanted_ids)
    rows = list(csv.reader(io.StringIO(raw_text)))
    if not rows:
        return out
    header = [c.strip() for c in rows[0]]
    col_indices = [(idx, col) for idx, col in enumerate(header) if idx > 0 and col in wanted_set]
    if not col_indices:
        return out
    for row in rows[1:]:
        if not row:
            continue
        dt_str = row[0].strip()
        if not dt_str or (start_dt and dt_str[:10] < start_dt):
            continue
        for idx, col in col_indices:
            if idx >= len(row):
                continue
            val_str = row[idx].strip()
            if not val_str or val_str == ".":
                continue
            try:
                out[col].append((dt_str, float(val_str)))
            except ValueError:
                continue
    for sid in out:
        out[sid].sort(key=lambda pt: pt[0])
    return out


def _parse_fred_zip_bytes(
    raw_bytes: bytes,
    wanted_ids: List[str],
    start_dt: str,
) -> Dict[str, List[Tuple[str, float]]]:
    """Parse a multi-series `fredgraph.csv` ZIP archive into sorted (date, val) series."""
    out: Dict[str, List[Tuple[str, float]]] = {sid: [] for sid in wanted_ids}
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            for name in zf.namelist():
                if not name.lower().endswith(".csv"):
                    continue
                try:
                    raw_text = zf.read(name).decode("utf-8", errors="replace")
                except Exception:
                    continue
                part = _parse_fred_multicolumn_csv(raw_text, wanted_ids, start_dt)
                for sid, pts in part.items():
                    if pts:
                        out[sid].extend(pts)
    except (zipfile.BadZipFile, OSError, ValueError):
        return out
    for sid in out:
        out[sid].sort(key=lambda pt: pt[0])
    return out


def _fetch_fred_batch(series_ids: List[str], months_back: int = 24) -> Dict[str, List[Tuple[str, float]]]:
    """Fetch multiple FRED series via chunked multi-series `fredgraph.csv` ZIP requests (max 8 per chunk)."""
    unique_ids = list(dict.fromkeys(sid for sid in series_ids if sid))
    if not unique_ids:
        return {}
    start_dt = (datetime.now(timezone.utc) - timedelta(days=months_back * 30)).strftime("%Y-%m-%d")
    results: Dict[str, List[Tuple[str, float]]] = {sid: [] for sid in unique_ids}
    chunk_size = 8
    chunks = [unique_ids[i : i + chunk_size] for i in range(0, len(unique_ids), chunk_size)]

    def _fetch_chunk(chunk: List[str]) -> Dict[str, List[Tuple[str, float]]]:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(chunk)}&cosd={start_dt}"
        for attempt in range(2):
            try:
                # Default requests headers avoid FRED WAF/CDN tarpitting on spoofed Chrome UAs
                r = requests.get(url, timeout=25)
                if r.status_code == 200:
                    if r.content[:2] == b"PK":
                        return _parse_fred_zip_bytes(r.content, chunk, start_dt)
                    r.encoding = "utf-8"
                    if len(chunk) == 1:
                        pts = [p for p in _parse_fred_csv(r.text) if p[0][:10] >= start_dt]
                        return {chunk[0]: pts}
                    return _parse_fred_multicolumn_csv(r.text, chunk, start_dt)
                break
            except requests.RequestException:
                if attempt == 0:
                    continue
        return {sid: [] for sid in chunk}

    if len(chunks) == 1:
        results.update(_fetch_chunk(chunks[0]))
        return results

    pool = ThreadPoolExecutor(max_workers=min(4, len(chunks)))
    try:
        for part in pool.map(_fetch_chunk, chunks):
            results.update(part)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return results


def _fetch_fred_series(series_id: str, months_back: int = 24) -> List[Tuple[str, float]]:
    """Fetch a single FRED series via windowed CSV endpoint (requires &cosd= to prevent timeouts)."""
    return _fetch_fred_batch([series_id], months_back=months_back).get(series_id, [])


def _fetch_treasury_tga_and_debt() -> Dict[str, Any]:
    """Fetch TGA Closing Balance (millions USD) and Debt-to-Penny (USD) from US Treasury Fiscal Data."""
    out: Dict[str, Any] = {"tga_series": [], "debt_series": []}
    try:
        url_tga = (
            "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/"
            "operating_cash_balance?sort=-record_date&page[size]=80"
        )
        r = requests.get(url_tga, headers=_BROWSER_HEADERS, timeout=8)
        r.encoding = "utf-8"
        if r.status_code == 200:
            pts: List[Tuple[str, float]] = []
            for row in r.json().get("data", []):
                acct = str(row.get("account_type") or "").lower()
                if "closing balance" not in acct:
                    continue
                raw_val = row.get("open_today_bal")
                if raw_val in (None, "", "null"):
                    raw_val = row.get("close_today_bal")
                try:
                    pts.append((str(row["record_date"]), float(raw_val)))
                except (TypeError, ValueError, KeyError):
                    continue
            pts.sort(key=lambda x: x[0])
            out["tga_series"] = pts
    except Exception:
        pass

    try:
        url_debt = (
            "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/"
            "debt_to_penny?sort=-record_date&page[size]=35"
        )
        r = requests.get(url_debt, headers=_BROWSER_HEADERS, timeout=8)
        r.encoding = "utf-8"
        if r.status_code == 200:
            dpts: List[Tuple[str, float]] = []
            for row in r.json().get("data", []):
                try:
                    dpts.append((str(row["record_date"]), float(row["tot_pub_debt_out_amt"]) / 1e9))
                except (TypeError, ValueError, KeyError):
                    continue
            dpts.sort(key=lambda x: x[0])
            out["debt_series"] = dpts
    except Exception:
        pass

    return out


def _fetch_nyfed_funding() -> Dict[str, Any]:
    """Fetch SOFR (with 1st/99th percentiles) and EFFR from NY Fed Markets API."""
    out: Dict[str, Any] = {}
    try:
        r_s = requests.get(
            "https://markets.newyorkfed.org/api/rates/secured/sofr/last/15.json",
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        r_s.encoding = "utf-8"
        if r_s.status_code == 200:
            refs = r_s.json().get("refRates") or []
            if refs:
                latest = refs[0]
                out["date"] = latest.get("effectiveDate")
                out["sofr"] = _clean_float(latest.get("percentRate"), 3)
                out["sofr_p1"] = _clean_float(latest.get("percentPercentile1"), 3)
                out["sofr_p99"] = _clean_float(latest.get("percentPercentile99"), 3)
                out["sofr_history"] = [
                    _clean_float(x.get("percentRate"), 3)
                    for x in reversed(refs)
                    if x.get("percentRate") is not None
                ]
    except Exception:
        pass

    try:
        r_e = requests.get(
            "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/15.json",
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        r_e.encoding = "utf-8"
        if r_e.status_code == 200:
            refs = r_e.json().get("refRates") or []
            if refs:
                out["effr"] = _clean_float(refs[0].get("percentRate"), 3)
    except Exception:
        pass

    if out.get("sofr") is not None and out.get("effr") is not None:
        out["sofr_effr_bps"] = round((out["sofr"] - out["effr"]) * 100.0, 1)
    if out.get("sofr_p99") is not None and out.get("sofr_p1") is not None:
        out["sofr_tail_bps"] = round((out["sofr_p99"] - out["sofr_p1"]) * 100.0, 1)
    return out


def _fetch_oecd_cli() -> Dict[str, Any]:
    """Fetch OECD Composite Leading Indicator (CLI, amplitude-adjusted, 100=trend) for major regions."""
    url = (
        "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI,4.1/"
        "USA+EA19+CHN+JPN.M.LI...AA...H?startPeriod=2025-01&format=csvfilewithlabels"
    )
    try:
        r = requests.get(url, headers=_BROWSER_HEADERS, timeout=10)
        r.encoding = "utf-8"
        if r.status_code != 200 or not r.text.strip():
            return {}
        by_area: Dict[str, List[Tuple[str, float]]] = {}
        reader = csv.DictReader(io.StringIO(r.text))
        for row in reader:
            area = str(row.get("REF_AREA") or "").strip().upper()
            period = str(row.get("TIME_PERIOD") or "").strip()
            val_raw = row.get("OBS_VALUE")
            if not area or not period or not val_raw:
                continue
            try:
                by_area.setdefault(area, []).append((period, float(val_raw)))
            except ValueError:
                continue
        regions: Dict[str, Dict[str, Any]] = {}
        for area, pts in by_area.items():
            pts.sort(key=lambda x: x[0])
            cur_dt, cur_val = pts[-1]
            prev_3m = pts[-4][1] if len(pts) >= 4 else pts[0][1]
            regions[area] = {
                "period": cur_dt,
                "value": round(cur_val, 3),
                "delta_3m": round(cur_val - prev_3m, 3),
                "sparkline": [round(x[1], 3) for x in pts[-12:]],
            }
        return regions
    except Exception:
        return {}


def _fetch_cftc_tff() -> List[Dict[str, Any]]:
    """Fetch weekly CFTC Traders in Financial Futures positioning for equity, rate, and VIX contracts."""
    where_clause = (
        "market_and_exchange_names like '%E-MINI S&P 500%' "
        "OR market_and_exchange_names like '%NASDAQ MINI%' "
        "OR market_and_exchange_names like '%UST 10Y NOTE%' "
        "OR market_and_exchange_names like '%10-YEAR U.S. TREASURY NOTES%' "
        "OR market_and_exchange_names like '%VIX FUTURES%'"
    )
    url = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"
    params = {
        "$where": where_clause,
        "$order": "report_date_as_yyyy_mm_dd DESC",
        "$limit": 60,
    }
    try:
        r = requests.get(url, params=params, headers=_BROWSER_HEADERS, timeout=10)
        r.encoding = "utf-8"
        if r.status_code != 200:
            return []
        rows = r.json()
        if not isinstance(rows, list):
            return []

        def _classify_contract(raw_name: str) -> Optional[Tuple[str, str]]:
            up = raw_name.upper()
            if "E-MINI S&P 500" in up and "MICRO" not in up and "SECTOR" not in up:
                return ("spx", "E-mini S&P 500")
            if "NASDAQ MINI" in up and "MICRO" not in up:
                return ("ndx", "E-mini Nasdaq-100")
            if "UST 10Y NOTE" in up or "10-YEAR U.S. TREASURY NOTES" in up:
                return ("ust10y", "10Y US Treasury")
            if "VIX FUTURES" in up:
                return ("vix", "VIX Futures")
            return None

        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            name = str(row.get("market_and_exchange_names") or "")
            cls = _classify_contract(name)
            if not cls:
                continue
            key, label = cls
            try:
                oi = float(row.get("open_interest_all") or 0)
                if oi <= 0:
                    continue
                lev_long = float(row.get("lev_money_positions_long") or 0)
                lev_short = float(row.get("lev_money_positions_short") or 0)
                am_long = float(row.get("asset_mgr_positions_long") or 0)
                am_short = float(row.get("asset_mgr_positions_short") or 0)
                lev_net_pct = round(((lev_long - lev_short) / oi) * 100.0, 2)
                am_net_pct = round(((am_long - am_short) / oi) * 100.0, 2)
                grouped.setdefault(key, []).append(
                    {
                        "key": key,
                        "label": label,
                        "report_date": str(row.get("report_date_as_yyyy_mm_dd") or "")[:10],
                        "open_interest": int(oi),
                        "lev_net_pct": lev_net_pct,
                        "am_net_pct": am_net_pct,
                    }
                )
            except (TypeError, ValueError):
                continue

        out: List[Dict[str, Any]] = []
        for key in ("spx", "ndx", "ust10y", "vix"):
            items = grouped.get(key) or []
            if not items:
                continue
            items.sort(key=lambda x: x["report_date"])
            cur = dict(items[-1])
            prev_4w = items[-5] if len(items) >= 5 else items[0]
            cur["lev_chg_4w"] = round(cur["lev_net_pct"] - prev_4w["lev_net_pct"], 2)
            cur["am_chg_4w"] = round(cur["am_net_pct"] - prev_4w["am_net_pct"], 2)
            out.append(cur)
        return out
    except Exception:
        return []


def _kalshi_prob_pct(mkt: Dict[str, Any]) -> Optional[float]:
    bid = _clean_float(mkt.get("yes_bid_dollars"), 4)
    ask = _clean_float(mkt.get("yes_ask_dollars"), 4)
    last = _clean_float(mkt.get("last_price_dollars"), 4)
    if bid is not None and ask is not None and 0.0 <= bid <= 1.0 and 0.0 <= ask <= 1.0:
        return round(((bid + ask) / 2.0) * 100.0, 1)
    if last is not None and 0.0 <= last <= 1.0:
        return round(last * 100.0, 1)
    for k in ("last_price", "yes_bid"):
        v = _clean_float(mkt.get(k), 2)
        if v is not None:
            return round(v if v > 1.0 else v * 100.0, 1)
    return None


def _clean_prediction_title(raw: str) -> str:
    return " ".join(str(raw or "").replace("**", "").split()).strip()


def _parse_polymarket_yes_prob(mkt: Dict[str, Any]) -> Optional[float]:
    raw_prices = mkt.get("outcomePrices")
    try:
        arr = json.loads(raw_prices) if isinstance(raw_prices, str) else raw_prices
        if isinstance(arr, list) and arr:
            p0 = float(arr[0])
            if 0.0 <= p0 <= 1.0:
                return round(p0 * 100.0, 1)
    except Exception:
        pass
    return None


def _kalshi_fp_float(mkt: Dict[str, Any], *keys: str) -> Optional[float]:
    """Parse Kalshi v2 fixed-point string fields (e.g. volume_fp='1835.65') or legacy numeric fields."""
    for key in keys:
        raw = mkt.get(key)
        if raw is None or raw == "":
            continue
        val = _clean_float(raw, 2)
        if val is not None:
            return val
    return None


def _kalshi_close_key(close_time: Optional[str]) -> str:
    if not close_time:
        return "9999-99-99"
    return str(close_time)[:10]


def _is_expired_or_prior_year_contract(
    title: str,
    close_time: Optional[str],
    now_dt: Optional[datetime] = None,
) -> bool:
    """Return True if a prediction contract is expired by close_time or targets only prior calendar year(s)."""
    ref_dt = now_dt or datetime.now(timezone.utc)
    today_s = ref_dt.strftime("%Y-%m-%d")
    if close_time:
        ct = str(close_time)[:10]
        if len(ct) == 10 and ct < today_s:
            return True
    years = [int(y) for y in re.findall(r"\b(202[0-9]|203[0-5])\b", str(title or ""))]
    if years and max(years) < ref_dt.year:
        return True
    return False


def _fetch_prediction_odds() -> List[Dict[str, Any]]:
    """Fetch live real-money macro probabilities from Kalshi Trade API v2 & Polymarket Gamma API."""
    results: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()
    now_dt = datetime.now(timezone.utc)
    now_iso_date = now_dt.strftime("%Y-%m-%d")

    def _add_contract(item: Dict[str, Any]) -> None:
        title_clean = _clean_prediction_title(item.get("title") or "")
        key = title_clean.lower()
        if not key or key in seen_titles:
            return
        seen_titles.add(key)
        item["title"] = title_clean
        results.append(item)

    # 1. Kalshi v2 diverse macro series (mve_filter=exclude skips parlays; _fp fields carry live volume/OI)
    kalshi_series = (
        ("KXRECSSNBER", "Recession", 1.0, 99.0, 2),
        ("KXFEDDECISION", "FOMC Next", 8.0, 92.0, 2),
        ("KXRATECUTCOUNT", "Fed Cuts", 8.0, 92.0, 2),
        ("KXFED", "Fed Rates", 12.0, 88.0, 2),
        ("KXCPI", "Inflation", 12.0, 88.0, 1),
        ("KXU3", "Jobs (U-3)", 12.0, 88.0, 1),
        ("KXGDP", "GDP", 12.0, 88.0, 1),
    )
    for series, category, min_p, max_p, cap in kalshi_series:
        try:
            url = "https://api.elections.kalshi.com/trade-api/v2/markets"
            r = requests.get(
                url,
                params={
                    "status": "open",
                    "limit": 100,
                    "series_ticker": series,
                    "mve_filter": "exclude",
                },
                headers=_BROWSER_HEADERS,
                timeout=8,
            )
            r.encoding = "utf-8"
            if r.status_code != 200:
                continue
            mkts = r.json().get("markets") or []
            candidates: List[Dict[str, Any]] = []
            for m in mkts:
                prob = _kalshi_prob_pct(m)
                if prob is None or prob < min_p or prob > max_p:
                    continue
                vol_24h = _kalshi_fp_float(m, "volume_24h_fp", "volume_24h")
                vol_total = _kalshi_fp_float(m, "volume_fp", "volume")
                oi = _kalshi_fp_float(m, "open_interest_fp", "open_interest")
                vol = vol_total if (vol_total is not None and vol_total > 0) else vol_24h
                close_time = str(m.get("close_time") or "").strip() or None
                subtitle = str(m.get("yes_sub_title") or m.get("subtitle") or "").strip() or None
                ticker = str(m.get("ticker") or "").strip() or None
                liq = (vol or 0.0) + (oi or 0.0)
                candidates.append(
                    {
                        "source": "Kalshi",
                        "title": str(m.get("title") or ticker or ""),
                        "category": category,
                        "probability_pct": prob,
                        "volume_usd": vol,
                        "ticker": ticker,
                        "volume_24h_usd": vol_24h,
                        "open_interest_usd": oi,
                        "close_time": close_time,
                        "subtitle": subtitle,
                        "_dist": abs(prob - 50.0),
                        "_liq": liq,
                        "_close_key": _kalshi_close_key(close_time),
                    }
                )
            if not candidates:
                continue

            liquid = [c for c in candidates if c["_liq"] > 0]
            pool = liquid if liquid else candidates

            if category == "FOMC Next":
                upcoming = [c for c in pool if c["_close_key"] >= now_iso_date]
                target_pool = upcoming if upcoming else pool
                earliest_close = min(c["_close_key"] for c in target_pool)
                meeting_pool = [c for c in target_pool if c["_close_key"] == earliest_close]
                meeting_pool.sort(key=lambda x: (-(x["probability_pct"] or 0.0), -x["_liq"]))
                chosen = meeting_pool[:cap]
            elif category == "Recession":
                pool.sort(key=lambda x: (-(x["probability_pct"] or 0.0), -x["_liq"]))
                chosen = pool[:cap]
            else:
                upcoming = [c for c in pool if c["_close_key"] >= now_iso_date]
                target_pool = upcoming if upcoming else pool
                # Prefer nearest upcoming close_time bucket with active liquidity
                nearest_close = min(c["_close_key"] for c in target_pool)
                bucket = [c for c in target_pool if c["_close_key"] == nearest_close]
                bucket.sort(key=lambda x: (x["_dist"], -x["_liq"]))
                chosen = bucket[:cap]

            for c in chosen:
                c.pop("_dist", None)
                c.pop("_liq", None)
                c.pop("_close_key", None)
                _add_contract(c)
        except Exception:
            continue

    # 2. Polymarket Economy Tag (with leading outcome label for multi-outcome events)
    try:
        r = requests.get(
            "https://gamma-api.polymarket.com/events",
            params={"limit": 15, "active": "true", "closed": "false", "tag_slug": "economy"},
            headers=_BROWSER_HEADERS,
            timeout=8,
        )
        r.encoding = "utf-8"
        if r.status_code == 200:
            evts = r.json()
            if isinstance(evts, list):
                keywords = ("recession", "fed", "rate", "cut", "hike", "inflation", "cpi", "gdp", "tariff")
                picked_pm = 0
                for ev in evts:
                    ev_title = _clean_prediction_title(str(ev.get("title") or ""))
                    if _is_expired_or_prior_year_contract(ev_title, str(ev.get("endDate") or "") or None, now_dt):
                        continue
                    low = ev_title.lower()
                    if not any(k in low for k in keywords):
                        continue
                    vol = _clean_float(ev.get("volume"), 0) or 0.0
                    if vol < 50_000:
                        continue
                    mkts = ev.get("markets") or []
                    if not mkts:
                        continue

                    best_prob: Optional[float] = None
                    best_label = ""
                    for mkt in mkts:
                        p0 = _parse_polymarket_yes_prob(mkt)
                        if p0 is None:
                            continue
                        if best_prob is None or p0 > best_prob:
                            best_prob = p0
                            best_label = _clean_prediction_title(str(mkt.get("groupItemTitle") or ""))
                    if best_prob is None:
                        continue

                    display_title = (
                        f"{ev_title} → {best_label}"
                        if (len(mkts) > 1 and best_label and best_label.lower() not in low)
                        else ev_title
                    )
                    cat = (
                        "Recession"
                        if "recession" in low
                        else ("Fed Cuts" if "cut" in low else ("Fed Rates" if ("fed" in low or "rate" in low) else "Macro"))
                    )
                    _add_contract(
                        {
                            "source": "Polymarket",
                            "title": display_title,
                            "category": cat,
                            "probability_pct": best_prob,
                            "volume_usd": vol,
                        }
                    )
                    picked_pm += 1
                    if picked_pm >= 4:
                        break
    except Exception:
        pass

    return results[:10]


def _fetch_cross_asset_canaries() -> Dict[str, pd.Series]:
    """Fetch 3M daily close series for cross-asset volatility & cyclical canaries in one batch."""
    tickers = [
        "^GSPC", "^SKEW", "^VVIX", "^VIX9D", "^VIX",
        "XHB", "SPY", "RSP", "KRE", "XLF", "SMH",
        "SPHB", "SPLV", "XLY", "XLP", "HYG", "LQD", "HG=F", "GC=F", "CL=F",
    ]
    out: Dict[str, pd.Series] = {}
    try:
        from .market_data import safe_yf_download

        df = safe_yf_download(
            tickers,
            period="3mo",
            interval="1d",
            progress=False,
            threads=False,
            group_by="ticker",
            auto_adjust=True,
        )
        if df is None or df.empty:
            return out
        for sym in tickers:
            try:
                sub = df[sym] if isinstance(df.columns, pd.MultiIndex) else df
                if sub is not None and "Close" in sub.columns:
                    s = pd.to_numeric(sub["Close"], errors="coerce").dropna().astype(float)
                    if not s.empty:
                        out[sym] = s
            except Exception:
                continue
    except Exception:
        pass
    return out


def _compute_internal_micro_macro(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Aggregate internal breadth, 7D quant movers, cached Form 4 insider flow, and 10-Q risk drift."""
    rows = conn.execute(
        """
        SELECT symbol, price, sma_50, sma_200, composite_score
        FROM stocks
        WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
        """
    ).fetchall()
    n50 = a50 = n200 = a200 = 0
    for r in rows:
        p = float(r["price"])
        if r["sma_50"] is not None and float(r["sma_50"]) > 0:
            n50 += 1
            if p >= float(r["sma_50"]):
                a50 += 1
        if r["sma_200"] is not None and float(r["sma_200"]) > 0:
            n200 += 1
            if p >= float(r["sma_200"]):
                a200 += 1

    pct_50dma = round(100.0 * a50 / n50, 1) if n50 else None
    pct_200dma = round(100.0 * a200 / n200, 1) if n200 else None

    deltas = get_score_deltas_7d(conn)
    upgrades = sum(1 for v in deltas.values() if v >= 1.5)
    downgrades = sum(1 for v in deltas.values() if v <= -1.5)
    breadth_net_7d = upgrades - downgrades

    # Form 4 insider buy ratio from cached insider feed (no live SEC fetch)
    insider_buys = 0
    insider_sells = 0
    try:
        row_ins = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (INSIDER_FEED_CACHE_KEY,),
        ).fetchone()
        if row_ins:
            payload_ins = json.loads(row_ins["payload_json"])
            top_buys = payload_ins.get("buy_count")
            top_sells = payload_ins.get("sell_count")
            if top_buys is not None and top_sells is not None and (int(top_buys) + int(top_sells)) > 0:
                insider_buys = int(top_buys)
                insider_sells = int(top_sells)
            else:
                for tx in payload_ins.get("transactions") or []:
                    ttype = str(tx.get("action") or tx.get("transaction_type") or "").lower()
                    tcode = str(tx.get("transaction_code") or "").upper()
                    if "purchase" in ttype or "buy" in ttype or tcode == "P":
                        insider_buys += 1
                    elif "sale" in ttype or "sell" in ttype or tcode == "S":
                        insider_sells += 1
    except Exception:
        pass
    insider_tot = insider_buys + insider_sells
    insider_buy_pct = round(100.0 * insider_buys / insider_tot, 1) if insider_tot else None

    # 10-Q/10-K risk-factor drift escalation % from cached filing diffs (no live SEC fetch)
    total_diffs = 0
    escalating_diffs = 0
    try:
        diff_rows = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key LIKE 'filing_diff:%' ORDER BY created_at DESC LIMIT 60"
        ).fetchall()
        for dr in diff_rows:
            try:
                dp = json.loads(dr["payload_json"])
                total_diffs += 1
                if str(dp.get("risk_drift") or "").lower() == "escalating":
                    escalating_diffs += 1
            except Exception:
                continue
    except Exception:
        pass
    escalating_pct = round(100.0 * escalating_diffs / total_diffs, 1) if total_diffs else None

    return {
        "universe_count": len(rows),
        "pct_above_50dma": pct_50dma,
        "pct_above_200dma": pct_200dma,
        "upgrades_7d": upgrades,
        "downgrades_7d": downgrades,
        "breadth_net_7d": breadth_net_7d,
        "insider_buys": insider_buys,
        "insider_sells": insider_sells,
        "insider_buy_pct": insider_buy_pct,
        "filings_checked": total_diffs,
        "escalating_risk_pct": escalating_pct,
    }


# ---------------------------------------------------------------------------
# Series helpers & Scoring
# ---------------------------------------------------------------------------


def _mk_indicator(
    key: str,
    name: str,
    value: Optional[float],
    display_value: str,
    delta_label: Optional[str],
    status: str,
    tone: str,
    source: str,
    as_of: Optional[str] = None,
    sparkline: Optional[List[float]] = None,
    edu_key: Optional[str] = None,
) -> Dict[str, Any]:
    edu = INDICATOR_EDUCATION.get(edu_key or key, {})
    return {
        "key": key,
        "name": name,
        "value": value,
        "display_value": display_value,
        "delta_label": delta_label,
        "status": status,
        "tone": tone,
        "source": source,
        "as_of": as_of,
        "sparkline": sparkline or [],
        "why_it_matters": edu.get("why_it_matters", ""),
        "bullish_rule": edu.get("bullish_rule", ""),
        "bearish_rule": edu.get("bearish_rule", ""),
        "lead_time": edu.get("lead_time", ""),
    }


def _series_lookback_delta(pts: List[Tuple[str, float]], days: int) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    if not pts:
        return None, None, None
    latest_dt_s, latest_val = pts[-1]
    try:
        latest_dt = datetime.strptime(latest_dt_s[:10], "%Y-%m-%d")
        target_s = (latest_dt - timedelta(days=days)).strftime("%Y-%m-%d")
        prior = [p for p in pts if p[0][:10] <= target_s]
        base_val = prior[-1][1] if prior else pts[0][1]
        return latest_val, latest_val - base_val, latest_dt_s[:10]
    except Exception:
        base_val = pts[0][1]
        return latest_val, latest_val - base_val, latest_dt_s[:10]


def _series_yoy_pct(pts: List[Tuple[str, float]]) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[str]]:
    """Return (latest_val, yoy_pct, prev_val, latest_dt) comparing to the observation ~365d prior."""
    if not pts:
        return None, None, None, None
    latest_dt_s, latest_val = pts[-1]
    latest_d_str = latest_dt_s[:10]
    try:
        latest_dt = datetime.strptime(latest_d_str, "%Y-%m-%d")
        first_dt = datetime.strptime(pts[0][0][:10], "%Y-%m-%d")
        if (latest_dt - first_dt).days < 300:
            return latest_val, None, None, latest_d_str
        target_s = (latest_dt - timedelta(days=365)).strftime("%Y-%m-%d")
        prior = [p for p in pts if p[0][:10] <= target_s]
        prev_val = prior[-1][1] if prior else pts[0][1]
        if prev_val and prev_val > 0:
            return latest_val, ((latest_val - prev_val) / prev_val) * 100.0, prev_val, latest_d_str
        return latest_val, None, prev_val, latest_d_str
    except Exception:
        return latest_val, None, None, latest_d_str


def _series_yoy_pp(pts: List[Tuple[str, float]]) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[str]]:
    """Return (latest_val, yoy_pp_diff, prev_val, latest_dt) comparing to the observation ~365d prior."""
    if not pts:
        return None, None, None, None
    latest_dt_s, latest_val = pts[-1]
    latest_d_str = latest_dt_s[:10]
    try:
        latest_dt = datetime.strptime(latest_d_str, "%Y-%m-%d")
        first_dt = datetime.strptime(pts[0][0][:10], "%Y-%m-%d")
        if (latest_dt - first_dt).days < 300:
            return latest_val, None, None, latest_d_str
        target_s = (latest_dt - timedelta(days=365)).strftime("%Y-%m-%d")
        prior = [p for p in pts if p[0][:10] <= target_s]
        prev_val = prior[-1][1] if prior else pts[0][1]
        return latest_val, latest_val - prev_val, prev_val, latest_d_str
    except Exception:
        return latest_val, None, None, latest_d_str


def _ratio_stats(
    frames: Dict[str, pd.Series],
    num: str,
    den: str,
    scale: float = 1.0,
    lookback_bars: int = 21,
) -> Optional[Dict[str, Any]]:
    sa = frames.get(num)
    sb = frames.get(den)
    if sa is None or sb is None or sa.empty or sb.empty:
        return None
    aligned = pd.concat([sa.rename("a"), sb.rename("b")], axis=1).dropna()
    aligned = aligned[aligned["b"] > 0]
    if aligned.empty:
        return None
    ratio = (aligned["a"] / aligned["b"]) * scale
    cur = float(ratio.iloc[-1])
    prev = float(ratio.iloc[-min(len(ratio), lookback_bars + 1)])
    chg_pct = ((cur - prev) / prev) * 100.0 if prev > 0 else 0.0
    return {
        "value": round(cur, 3),
        "chg_1m_pct": round(chg_pct, 2),
        "sparkline": [round(float(x), 3) for x in ratio.tail(22).tolist()],
    }


def _compute_net_liquidity_series(
    walcl: List[Tuple[str, float]],
    tga: List[Tuple[str, float]],
    rrp: List[Tuple[str, float]],
) -> List[Tuple[str, float]]:
    """Compute Net Liquidity ($B) = (WALCL_M - TGA_M) / 1000 - RRP_B aligned by date."""
    if not walcl:
        return []
    df_w = pd.DataFrame(walcl, columns=["date", "walcl"]).set_index("date").sort_index()
    if tga:
        df_t = pd.DataFrame(tga, columns=["date", "tga"]).set_index("date").sort_index()
        df_w = df_w.join(df_t, how="outer")
        df_w["tga"] = df_w["tga"].ffill().bfill()
    else:
        df_w["tga"] = 0.0
    if rrp:
        df_r = pd.DataFrame(rrp, columns=["date", "rrp"]).set_index("date").sort_index()
        df_w = df_w.join(df_r, how="outer")
        df_w["rrp"] = df_w["rrp"].ffill().bfill()
    else:
        df_w["rrp"] = 0.0
    df_w["walcl"] = df_w["walcl"].ffill()
    df_w = df_w.dropna(subset=["walcl"])
    net_b = (df_w["walcl"] - df_w["tga"]) / 1000.0 - df_w["rrp"]
    return [(str(idx), round(float(v), 2)) for idx, v in net_b.items() if not math.isnan(float(v))]


def _avg_scores(scores: List[Tuple[int, float]], default: int = 0) -> int:
    if not scores:
        return default
    tot_w = sum(w for _, w in scores)
    if tot_w <= 0:
        return default
    return _clamp_int(sum(s * w for s, w in scores) / tot_w)


def _synthesize_macro_horizon(conn: sqlite3.Connection, raw: Dict[str, Any]) -> Dict[str, Any]:
    fred = raw["fred"]
    treasury = raw["treasury"]
    nyfed = raw["nyfed"]
    gscpi = raw["gscpi"]
    oecd = raw["oecd"]
    cftc = raw["cftc"]
    odds = raw["odds"]
    xasset = raw["xasset"]
    internal = raw["internal"]

    divergences: List[Dict[str, Any]] = []

    # =====================================================================
    # PILLAR 1: LIQUIDITY PLUMBING (20%)
    # =====================================================================
    liq_indicators: List[Dict[str, Any]] = []
    liq_parts: List[Tuple[int, float]] = []

    walcl = fred.get("WALCL") or []
    tga = treasury.get("tga_series") or []
    rrp = fred.get("RRPONTSYD") or []
    net_liq_pts = _compute_net_liquidity_series(walcl, tga, rrp)
    net_cur, net_chg_4w, net_dt = _series_lookback_delta(net_liq_pts, 28)
    _, net_chg_13w, _ = _series_lookback_delta(net_liq_pts, 91)
    if net_cur is not None and net_chg_4w is not None:
        nl_sc = _clamp_int((net_chg_4w * 0.35) + ((net_chg_13w or 0.0) * 0.12))
        nl_tone = _tone_from_score(nl_sc, 15)
        nl_status = "Expanding" if nl_tone == "bullish" else ("Contracting" if nl_tone == "bearish" else "Flat")
        liq_parts.append((nl_sc, 0.35))
        nl_delta_bits = [f"{net_chg_4w:+.0f}B (4W)"]
        if tga:
            nl_delta_bits.append(f"TGA ${tga[-1][1] / 1000.0:.0f}B")
        if rrp:
            nl_delta_bits.append(f"RRP ${rrp[-1][1]:.0f}B")
        liq_indicators.append(
            _mk_indicator(
                "net_liquidity",
                "US Net Liquidity",
                net_cur,
                f"${net_cur / 1000.0:.2f}T",
                " · ".join(nl_delta_bits),
                nl_status,
                nl_tone,
                "FRED WALCL + US Treasury TGA + RRP",
                net_dt,
                [p[1] for p in net_liq_pts[-24:]],
            )
        )
        if net_chg_4w <= -150.0:
            divergences.append(
                {
                    "id": "liquidity_drain",
                    "severity": "warning",
                    "title": "Liquidity Plumbing Drain",
                    "detail": f"US Net Liquidity fell {net_chg_4w:+.0f}B over 4 weeks, draining bank reserves ahead of multiples.",
                }
            )
    else:
        liq_indicators.append(
            _mk_indicator("net_liquidity", "US Net Liquidity", None, "N/A", None, "Unavailable", "neutral", "FRED + Treasury")
        )

    # Funding Stress (SOFR - EFFR & tail)
    sofr_effr = nyfed.get("sofr_effr_bps")
    sofr_tail = nyfed.get("sofr_tail_bps")
    if sofr_effr is not None:
        tail_val = sofr_tail or 0.0
        st_sc = _clamp_int(30 - max(0.0, sofr_effr - 3.0) * 6.0 - max(0.0, tail_val - 12.0) * 2.5)
        st_tone = _tone_from_score(st_sc, 12)
        st_status = "Smooth" if st_tone == "bullish" else ("Repo Stress" if st_tone == "bearish" else "Watch")
        liq_parts.append((st_sc, 0.20))
        liq_indicators.append(
            _mk_indicator(
                "sofr_spread",
                "Repo Stress (SOFR–EFFR)",
                sofr_effr,
                f"{sofr_effr:+.1f} bps",
                f"Tail {tail_val:.0f} bps" if sofr_tail is not None else None,
                st_status,
                st_tone,
                "NY Fed Markets API",
                nyfed.get("date"),
                nyfed.get("sofr_history") or [],
            )
        )
        if sofr_effr >= 12.0 or tail_val >= 25.0:
            divergences.append(
                {
                    "id": "repo_plumbing",
                    "severity": "alert",
                    "title": "Overnight Repo Funding Stress",
                    "detail": f"SOFR–EFFR spread at {sofr_effr:+.1f} bps (tail {tail_val:.0f} bps) signals collateral/dealer funding friction.",
                }
            )

    # Bank Credit (TOTBKCR)
    bk = fred.get("TOTBKCR") or []
    bk_cur, bk_chg_13w, bk_dt = _series_lookback_delta(bk, 91)
    if bk_cur is not None and bk_chg_13w is not None and bk_cur > 0:
        bk_pct = (bk_chg_13w / (bk_cur - bk_chg_13w)) * 100.0 if (bk_cur - bk_chg_13w) > 0 else 0.0
        bk_sc = _clamp_int(bk_pct * 22.0)
        bk_tone = _tone_from_score(bk_sc, 15)
        liq_parts.append((bk_sc, 0.15))
        liq_indicators.append(
            _mk_indicator(
                "bank_credit",
                "US Commercial Bank Credit",
                bk_cur,
                f"${bk_cur / 1000.0:.2f}T",
                f"{bk_pct:+.2f}% (13W)",
                "Expanding" if bk_tone == "bullish" else ("Contracting" if bk_tone == "bearish" else "Steady"),
                bk_tone,
                "FRED TOTBKCR",
                bk_dt,
                [p[1] for p in bk[-24:]],
            )
        )

    # M2 Money Supply YoY (M2SL)
    m2 = fred.get("M2SL") or []
    m2_cur, m2_yoy, _, m2_dt = _series_yoy_pct(m2)
    if m2_cur is not None and m2_yoy is not None:
        if 3.0 <= m2_yoy <= 7.0:
            m2_sc = _clamp_int(35.0 - abs(m2_yoy - 5.0) * 6.0)
            m2_status = "Expanding"
        elif m2_yoy > 7.0:
            m2_sc = _clamp_int(25.0 - (m2_yoy - 7.0) * 8.0)
            m2_status = "Reflationary Surge" if m2_yoy > 10.0 else "Brisk Growth"
        elif m2_yoy >= 0.0:
            m2_sc = _clamp_int(-10.0 + m2_yoy * 10.0)
            m2_status = "Modest Growth"
        else:
            m2_sc = _clamp_int(-15.0 + m2_yoy * 10.0)
            m2_status = "Contracting"
        m2_tone = _tone_from_score(m2_sc, 15)
        liq_parts.append((m2_sc, 0.15))
        liq_indicators.append(
            _mk_indicator(
                "m2_supply",
                "M2 Money Supply YoY",
                round(m2_yoy, 2),
                f"{m2_yoy:+.1f}% YoY",
                f"${m2_cur / 1000.0:.2f}T",
                m2_status,
                m2_tone,
                "FRED M2SL",
                m2_dt,
                [round(p[1] / 1000.0, 2) for p in m2[-18:]],
            )
        )

    # Broad Trade-Weighted US Dollar (DTWEXBGS)
    usd = fred.get("DTWEXBGS") or []
    usd_cur, usd_yoy, _, usd_dt = _series_yoy_pct(usd)
    _, usd_chg_13w, _ = _series_lookback_delta(usd, 91)
    if usd_cur is not None:
        usd_13w_pct = None
        if usd_chg_13w is not None and (usd_cur - usd_chg_13w) > 0:
            usd_13w_pct = (usd_chg_13w / (usd_cur - usd_chg_13w)) * 100.0
        # Rising dollar tightens global liquidity
        usd_sc = _clamp_int(-((usd_13w_pct or 0.0) * 10.0 + (usd_yoy or 0.0) * 5.0))
        usd_tone = _tone_from_score(usd_sc, 15)
        liq_parts.append((usd_sc, 0.15))
        u_delta_parts: List[str] = []
        if usd_13w_pct is not None:
            u_delta_parts.append(f"{usd_13w_pct:+.1f}% (13W)")
        if usd_yoy is not None:
            u_delta_parts.append(f"{usd_yoy:+.1f}% YoY")
        liq_indicators.append(
            _mk_indicator(
                "broad_usd",
                "Broad US Dollar (TWEX)",
                round(usd_cur, 2),
                f"{usd_cur:.1f}",
                " · ".join(u_delta_parts) or None,
                "Easing Tailwind" if usd_tone == "bullish" else ("Dollar Tightening" if usd_tone == "bearish" else "Stable"),
                usd_tone,
                "FRED DTWEXBGS",
                usd_dt,
                [round(p[1], 2) for p in usd[-24:]],
            )
        )

    liq_score = _avg_scores(liq_parts)
    liq_tone = _tone_from_score(liq_score)

    # =====================================================================
    # PILLAR 2: CREDIT & LENDING (20%)
    # =====================================================================
    cred_indicators: List[Dict[str, Any]] = []
    cred_parts: List[Tuple[int, float]] = []
    ccc_bps_val: Optional[float] = None
    ig_bps_val: Optional[float] = None

    hy = fred.get("BAMLH0A0HYM2") or []
    hy_cur, hy_chg_4w, hy_dt = _series_lookback_delta(hy, 28)
    if hy_cur is not None and hy_chg_4w is not None:
        hy_bps = hy_cur * 100.0
        hy_chg_bps = hy_chg_4w * 100.0
        hy_sc = _clamp_int((380.0 - hy_bps) * 0.35 - hy_chg_bps * 0.9)
        hy_tone = _tone_from_score(hy_sc, 15)
        cred_parts.append((hy_sc, 0.28))
        cred_indicators.append(
            _mk_indicator(
                "hy_oas",
                "HY Credit Spread (OAS)",
                round(hy_bps, 0),
                f"{hy_bps:.0f} bps",
                f"{hy_chg_bps:+.0f} bps (4W)",
                "Tight / Risk-On" if hy_tone == "bullish" else ("Widening Stress" if hy_tone == "bearish" else "Contained"),
                hy_tone,
                "FRED BAMLH0A0HYM2",
                hy_dt,
                [p[1] for p in hy[-24:]],
            )
        )
    ccc = fred.get("BAMLH0A3HYC") or []
    ccc_cur, ccc_chg_4w, ccc_dt = _series_lookback_delta(ccc, 28)
    if ccc_cur is not None and ccc_chg_4w is not None:
        ccc_bps = ccc_cur * 100.0
        ccc_bps_val = ccc_bps
        ccc_chg_bps = ccc_chg_4w * 100.0
        ccc_sc = _clamp_int((950.0 - ccc_bps) * 0.14 - ccc_chg_bps * 0.35)
        ccc_tone = _tone_from_score(ccc_sc, 15)
        cred_parts.append((ccc_sc, 0.22))
        cred_indicators.append(
            _mk_indicator(
                "ccc_oas",
                "CCC Distress Spread",
                round(ccc_bps, 0),
                f"{ccc_bps:.0f} bps",
                f"{ccc_chg_bps:+.0f} bps (4W)",
                "Benign" if ccc_tone == "bullish" else ("Distress Tail" if ccc_tone == "bearish" else "Elevated"),
                ccc_tone,
                "FRED BAMLH0A3HYC",
                ccc_dt,
                [p[1] for p in ccc[-24:]],
            )
        )
    ig = fred.get("BAMLC0A0CM") or []
    ig_cur, ig_chg_4w, ig_dt = _series_lookback_delta(ig, 28)
    if ig_cur is not None:
        ig_bps = ig_cur * 100.0
        ig_bps_val = ig_bps
        ig_chg_bps = (ig_chg_4w or 0.0) * 100.0
        ig_sc = _clamp_int((115.0 - ig_bps) * 1.1 - ig_chg_bps * 1.6)
        ig_tone = _tone_from_score(ig_sc, 15)
        cred_parts.append((ig_sc, 0.15))
        cred_indicators.append(
            _mk_indicator(
                "ig_oas",
                "IG Corporate Spread (OAS)",
                round(ig_bps, 0),
                f"{ig_bps:.0f} bps",
                f"{ig_chg_bps:+.0f} bps (4W)",
                "Tight / Benign" if ig_bps < 105 and ig_chg_bps < 15 else ("Stress" if ig_bps >= 140 or ig_chg_bps >= 20 else "Normal"),
                ig_tone,
                "FRED BAMLC0A0CM",
                ig_dt,
                [round(p[1] * 100.0, 0) for p in ig[-24:]],
            )
        )
    nfci = fred.get("NFCI") or []
    nf_cur, nf_chg_4w, nf_dt = _series_lookback_delta(nfci, 28)
    if nf_cur is not None and nf_chg_4w is not None:
        nf_sc = _clamp_int((-nf_cur) * 110.0 - nf_chg_4w * 200.0)
        nf_tone = _tone_from_score(nf_sc, 15)
        cred_parts.append((nf_sc, 0.18))
        cred_indicators.append(
            _mk_indicator(
                "nfci",
                "Chicago Fed NFCI",
                nf_cur,
                f"{nf_cur:+.3f}",
                f"{nf_chg_4w:+.3f} (4W)",
                "Loose" if nf_cur < -0.15 else ("Tightening" if nf_cur > 0.05 else "Neutral"),
                nf_tone,
                "FRED NFCI",
                nf_dt,
                [p[1] for p in nfci[-24:]],
            )
        )
    sloos = fred.get("DRTSCILM") or []
    sl_cur, sl_chg_q, sl_dt = _series_lookback_delta(sloos, 120)
    if sl_cur is not None:
        sl_sc = _clamp_int((10.0 - sl_cur) * 1.8)
        sl_tone = _tone_from_score(sl_sc, 15)
        cred_parts.append((sl_sc, 0.17))
        cred_indicators.append(
            _mk_indicator(
                "sloos",
                "Fed Bank Lending (SLOOS)",
                sl_cur,
                f"{sl_cur:+.1f}%",
                f"{(sl_chg_q or 0.0):+.1f} pts (QoQ)",
                "Easing Standards" if sl_cur < 0 else ("Tightening" if sl_cur > 15 else "Balanced"),
                sl_tone,
                "FRED DRTSCILM",
                sl_dt,
                [p[1] for p in sloos[-12:]],
            )
        )

    cred_score = _avg_scores(cred_parts)
    cred_tone = _tone_from_score(cred_score)

    if ccc_bps_val is not None and ig_bps_val is not None and ccc_bps_val >= 1100.0 and ig_bps_val <= 115.0:
        divergences.append(
            {
                "id": "credit_quality_bifurcation",
                "severity": "warning",
                "title": "CCC-vs-IG Credit Bifurcation",
                "detail": (
                    f"Distressed CCC spreads sit at {ccc_bps_val:.0f} bps while Investment Grade stays calm at "
                    f"{ig_bps_val:.0f} bps — stress is isolating leveraged/weak balance sheets."
                ),
            }
        )

    # Credit-equity divergence check
    spx_s = xasset.get("^GSPC")
    if spx_s is not None and len(spx_s) >= 20 and hy_chg_4w is not None:
        spx_cur = float(spx_s.iloc[-1])
        spx_hi = float(spx_s.tail(45).max())
        spx_off_hi_pct = ((spx_cur - spx_hi) / spx_hi) * 100.0 if spx_hi > 0 else -5.0
        if spx_off_hi_pct >= -2.5 and (hy_chg_4w * 100.0 >= 30.0 or (ccc_chg_4w or 0.0) * 100.0 >= 90.0):
            divergences.append(
                {
                    "id": "credit_equity_div",
                    "severity": "alert",
                    "title": "Credit–Equity Divergence",
                    "detail": (
                        f"S&P 500 sits within {abs(spx_off_hi_pct):.1f}% of highs while HY OAS widened "
                        f"{hy_chg_4w * 100.0:+.0f} bps over 4 weeks."
                    ),
                }
            )

    # =====================================================================
    # PILLAR 3: GROWTH & INFLATION (15%)
    # =====================================================================
    gi_indicators: List[Dict[str, Any]] = []
    growth_scores: List[Tuple[int, float]] = []
    inflation_scores: List[Tuple[int, float]] = []  # +score = rising inflation pressure
    growth_mom_parts: List[float] = []
    infl_mom_parts: List[float] = []

    gdpnow = fred.get("GDPNOW") or []
    gn_cur, gn_chg, gn_dt = _series_lookback_delta(gdpnow, 30)
    if gn_cur is not None:
        g_sc = _clamp_int((gn_cur - 1.5) * 28.0 + (gn_chg or 0.0) * 15.0)
        g_tone = _tone_from_score(g_sc, 15)
        growth_scores.append((g_sc, 0.30))
        if gn_chg is not None:
            growth_mom_parts.append(gn_chg * 18.0)
        gi_indicators.append(
            _mk_indicator(
                "gdpnow",
                "Atlanta Fed GDPNow",
                gn_cur,
                f"{gn_cur:+.2f}%",
                f"{(gn_chg or 0.0):+.2f} pts (1M)",
                "Above Trend" if gn_cur >= 2.0 else ("Stall Speed" if gn_cur < 0.8 else "Moderate"),
                g_tone,
                "FRED GDPNOW",
                gn_dt,
                [p[1] for p in gdpnow[-16:]],
            )
        )

    wei = fred.get("WEI") or []
    wei_cur, wei_chg_8w, wei_dt = _series_lookback_delta(wei, 56)
    if wei_cur is not None:
        w_sc = _clamp_int((wei_cur - 1.6) * 32.0 + (wei_chg_8w or 0.0) * 22.0)
        w_tone = _tone_from_score(w_sc, 15)
        growth_scores.append((w_sc, 0.30))
        if wei_chg_8w is not None:
            growth_mom_parts.append(wei_chg_8w * 28.0)
        gi_indicators.append(
            _mk_indicator(
                "wei",
                "Weekly Economic Index (WEI)",
                wei_cur,
                f"{wei_cur:+.2f}%",
                f"{(wei_chg_8w or 0.0):+.2f} pts (8W)",
                "Expanding" if wei_cur >= 2.0 else ("Cooling" if wei_cur < 1.0 else "Steady"),
                w_tone,
                "FRED WEI",
                wei_dt,
                [p[1] for p in wei[-24:]],
            )
        )

    usa_cli = (oecd or {}).get("USA")
    if usa_cli:
        c_val = usa_cli["value"]
        c_d3 = usa_cli["delta_3m"]
        cli_sc = _clamp_int((c_val - 100.0) * 35.0 + c_d3 * 65.0)
        cli_tone = _tone_from_score(cli_sc, 12)
        growth_scores.append((cli_sc, 0.20))
        growth_mom_parts.append(c_d3 * 45.0)
        gi_indicators.append(
            _mk_indicator(
                "oecd_cli",
                "OECD Leading Indicator (US)",
                c_val,
                f"{c_val:.2f}",
                f"{c_d3:+.2f} (3M)",
                "Expansion" if c_val >= 100.0 and c_d3 >= 0 else ("Slowing" if c_d3 < -0.15 else "Neutral"),
                cli_tone,
                "OECD SDMX CLI",
                usa_cli.get("period"),
                usa_cli.get("sparkline") or [],
            )
        )

    # Inflation / Real-Rate components
    dfii = fred.get("DFII10") or []
    ry_cur, ry_chg_1m, ry_dt = _series_lookback_delta(dfii, 28)
    if ry_cur is not None:
        # Higher real yields weigh on valuations (+inflation/rate pressure when surging)
        ry_press = _clamp_int((ry_cur - 2.0) * 45.0 + (ry_chg_1m or 0.0) * 90.0)
        ry_eq_sc = _clamp_int(-ry_press)
        ry_tone = _tone_from_score(ry_eq_sc, 15)
        inflation_scores.append((ry_press, 0.35))
        if ry_chg_1m is not None:
            infl_mom_parts.append(ry_chg_1m * 95.0)
        gi_indicators.append(
            _mk_indicator(
                "real_yield",
                "10Y TIPS Real Yield",
                ry_cur,
                f"{ry_cur:.2f}%",
                f"{(ry_chg_1m or 0.0):+.2f}% (1M)",
                "Valuation Headwind" if ry_cur >= 2.4 else ("Supportive" if ry_cur <= 1.7 else "Moderate"),
                ry_tone,
                "FRED DFII10",
                ry_dt,
                [p[1] for p in dfii[-24:]],
            )
        )

    t5 = fred.get("T5YIFR") or []
    t5_cur, t5_chg_1m, t5_dt = _series_lookback_delta(t5, 28)
    if t5_cur is not None:
        inf_press = _clamp_int((t5_cur - 2.28) * 110.0 + (t5_chg_1m or 0.0) * 160.0)
        t5_eq_sc = _clamp_int(30 - abs(t5_cur - 2.20) * 90.0)
        t5_tone = _tone_from_score(t5_eq_sc, 12)
        inflation_scores.append((inf_press, 0.40))
        if t5_chg_1m is not None:
            infl_mom_parts.append(t5_chg_1m * 140.0)
        gi_indicators.append(
            _mk_indicator(
                "t5yifr",
                "5Y5Y Forward Inflation",
                t5_cur,
                f"{t5_cur:.2f}%",
                f"{(t5_chg_1m or 0.0):+.2f}% (1M)",
                "Anchored" if 1.95 <= t5_cur <= 2.45 else ("Unanchored High" if t5_cur > 2.45 else "Disinflation"),
                t5_tone,
                "FRED T5YIFR",
                t5_dt,
                [p[1] for p in t5[-24:]],
            )
        )

    # Yield Curve (T10Y2Y + T10Y3M)
    t10y2y = fred.get("T10Y2Y") or []
    t10y3m = fred.get("T10Y3M") or []
    yc_cur, yc_chg_3m, yc_dt = _series_lookback_delta(t10y2y, 91)
    yc3m_cur, _, _ = _series_lookback_delta(t10y3m, 91)
    if yc_cur is not None:
        yc_sc = _clamp_int(yc_cur * 45.0 + (yc_chg_3m or 0.0) * 35.0)
        yc_tone = _tone_from_score(yc_sc, 15)
        growth_scores.append((yc_sc, 0.15))
        if yc_chg_3m is not None:
            growth_mom_parts.append(yc_chg_3m * 35.0)
        yc_delta_parts: List[str] = []
        if yc3m_cur is not None:
            yc_delta_parts.append(f"10Y-3M {yc3m_cur:+.2f}%")
        if yc_chg_3m is not None:
            yc_delta_parts.append(f"{yc_chg_3m:+.2f} pts (3M)")
        gi_indicators.append(
            _mk_indicator(
                "yield_curve",
                "Yield Curve (10Y–2Y)",
                round(yc_cur, 2),
                f"{yc_cur:+.2f}%",
                " · ".join(yc_delta_parts) or None,
                "Inverted" if yc_cur < 0 else ("Bear Flattening" if (yc_chg_3m or 0.0) <= -0.35 else ("Steepening" if (yc_chg_3m or 0.0) >= 0.25 else "Positive")),
                yc_tone,
                "FRED T10Y2Y + T10Y3M",
                yc_dt,
                [round(p[1], 2) for p in t10y2y[-24:]],
            )
        )

    # Core PCE YoY (PCEPILFE — Fed's actual inflation target)
    pce = fred.get("PCEPILFE") or []
    pce_cur, pce_yoy, _, pce_dt = _series_yoy_pct(pce)
    if pce_cur is not None and pce_yoy is not None:
        pce_press = _clamp_int((pce_yoy - 2.3) * 75.0)
        pce_eq_sc = _clamp_int(-pce_press)
        pce_tone = _tone_from_score(pce_eq_sc, 15)
        inflation_scores.append((pce_press, 0.35))
        infl_mom_parts.append((pce_yoy - 2.4) * 28.0)
        pce_spark: List[float] = []
        if len(pce) >= 13:
            for idx in range(max(12, len(pce) - 10), len(pce)):
                cur_pt, prev_pt = pce[idx][1], pce[idx - 12][1]
                if prev_pt > 0:
                    pce_spark.append(round(((cur_pt - prev_pt) / prev_pt) * 100.0, 2))
        gi_indicators.append(
            _mk_indicator(
                "core_pce",
                "Core PCE Inflation YoY",
                round(pce_yoy, 2),
                f"{pce_yoy:+.1f}% YoY",
                "Fed target 2.0%",
                "On Target" if pce_yoy <= 2.4 else ("Sticky Above Target" if pce_yoy >= 2.9 else "Moderating"),
                pce_tone,
                "FRED PCEPILFE",
                pce_dt,
                pce_spark or [round(p[1], 2) for p in pce[-18:]],
            )
        )

    # WTI Crude Oil (DCOILWTICO — headline energy inflation tax)
    wti = fred.get("DCOILWTICO") or []
    wti_cur, wti_yoy, _, wti_dt = _series_yoy_pct(wti)
    _, wti_chg_3m, _ = _series_lookback_delta(wti, 91)
    if wti_cur is not None:
        wti_3m_pct = None
        if wti_chg_3m is not None and (wti_cur - wti_chg_3m) > 0:
            wti_3m_pct = (wti_chg_3m / (wti_cur - wti_chg_3m)) * 100.0
        wti_press = _clamp_int((wti_cur - 75.0) * 1.8 + (wti_yoy or 0.0) * 0.9)
        wti_eq_sc = _clamp_int(-wti_press)
        wti_tone = _tone_from_score(wti_eq_sc, 15)
        inflation_scores.append((wti_press, 0.20))
        if wti_3m_pct is not None:
            infl_mom_parts.append(wti_3m_pct * 0.9)
        oil_delta_parts: List[str] = []
        if wti_yoy is not None:
            oil_delta_parts.append(f"{wti_yoy:+.1f}% YoY")
        if wti_3m_pct is not None:
            oil_delta_parts.append(f"{wti_3m_pct:+.1f}% 3M")
        gi_indicators.append(
            _mk_indicator(
                "wti_crude",
                "WTI Crude Oil",
                round(wti_cur, 2),
                f"${wti_cur:.2f}/bbl",
                " · ".join(oil_delta_parts) or None,
                "Inflation Tax" if wti_cur >= 85.0 or (wti_yoy or 0.0) >= 20.0 else ("Disinflationary" if wti_cur < 70.0 else "Contained"),
                wti_tone,
                "FRED DCOILWTICO",
                wti_dt,
                [round(p[1], 2) for p in wti[-24:]],
            )
        )

    freight = fred.get("TSIFRGHT") or []
    fr_cur, fr_chg_3m, fr_dt = _series_lookback_delta(freight, 91)
    if fr_cur is not None and fr_chg_3m is not None and fr_cur > 0:
        fr_base = fr_cur - fr_chg_3m
        fr_pct_3m = (fr_chg_3m / fr_base) * 100.0 if fr_base > 0 else 0.0
        fr_sc = _clamp_int(fr_pct_3m * 16.0)
        fr_tone = _tone_from_score(fr_sc, 12)
        growth_scores.append((fr_sc, 0.20))
        growth_mom_parts.append(fr_pct_3m * 6.0)
        gi_indicators.append(
            _mk_indicator(
                "freight",
                "US Freight Volume (TSI)",
                round(fr_cur, 1),
                f"{fr_cur:.1f}",
                f"{fr_pct_3m:+.1f}% (3M)",
                "Expanding" if fr_tone == "bullish" else ("Contraction" if fr_tone == "bearish" else "Flat"),
                fr_tone,
                "FRED TSIFRGHT",
                fr_dt,
                [p[1] for p in freight[-18:]],
            )
        )
    elif gscpi and gscpi.get("value") is not None:
        gs_val = float(gscpi["value"])
        gs_d3 = float(gscpi.get("delta_3m") or 0.0)
        gs_press = _clamp_int(gs_val * 38.0 + gs_d3 * 28.0)
        inflation_scores.append((gs_press, 0.25))
        infl_mom_parts.append(gs_d3 * 30.0)

    # =====================================================================
    # PILLAR 4: LABOR & WAGES (15%)
    # =====================================================================
    labor_indicators: List[Dict[str, Any]] = []
    labor_parts: List[Tuple[int, float]] = []
    ic_k_val: Optional[float] = None
    cc_k_val: Optional[float] = None
    cc_chg_13w_pct: Optional[float] = None
    sm_cur_val: Optional[float] = None
    ur_cur_val: Optional[float] = None
    temp_yoy_val: Optional[float] = None
    jol_quits_val: Optional[float] = None
    jol_open_m_val: Optional[float] = None
    wage_yoy_val: Optional[float] = None

    icsa = fred.get("ICSA") or []
    ic_cur, ic_chg_4w, ic_dt = _series_lookback_delta(icsa, 28)
    if ic_cur is not None:
        ic_k = ic_cur / 1000.0
        ic_k_val = round(ic_k, 1)
        ic_chg_k = (ic_chg_4w or 0.0) / 1000.0
        ic_sc = _clamp_int((235.0 - ic_k) * 0.9 - ic_chg_k * 1.4)
        ic_tone = _tone_from_score(ic_sc, 15)
        labor_parts.append((ic_sc, 0.22))
        growth_scores.append((ic_sc, 0.15))
        growth_mom_parts.append(-ic_chg_k * 1.5)
        labor_indicators.append(
            _mk_indicator(
                "claims",
                "Initial Jobless Claims",
                ic_k_val,
                f"{ic_k:.0f}k",
                f"{ic_chg_k:+.0f}k (4W)",
                "Tight Labor" if ic_k <= 225 else ("Softening" if ic_k >= 260 else "Normal"),
                ic_tone,
                "FRED ICSA",
                ic_dt,
                [round(p[1] / 1000.0, 1) for p in icsa[-24:]],
            )
        )

    ccsa = fred.get("CCSA") or []
    cc_cur, cc_chg_4w, cc_dt = _series_lookback_delta(ccsa, 28)
    _, cc_chg_13w, _ = _series_lookback_delta(ccsa, 91)
    if cc_cur is not None:
        cc_k = cc_cur / 1000.0
        cc_m = cc_cur / 1_000_000.0
        cc_k_val = round(cc_k, 1)
        cc_chg_k = (cc_chg_4w or 0.0) / 1000.0
        if cc_chg_13w is not None and (cc_cur - cc_chg_13w) > 0:
            cc_chg_13w_pct = (cc_chg_13w / (cc_cur - cc_chg_13w)) * 100.0
        cc_sc = _clamp_int((1850.0 - cc_k) * 0.18 - cc_chg_k * 0.45)
        cc_tone = _tone_from_score(cc_sc, 15)
        labor_parts.append((cc_sc, 0.18))
        growth_scores.append((cc_sc, 0.10))
        labor_indicators.append(
            _mk_indicator(
                "continued_claims",
                "Continued Claims",
                round(cc_m, 2),
                f"{cc_m:.2f}M",
                f"{cc_chg_k:+.0f}k (4W)",
                "Fast Rehiring" if cc_k <= 1750 else ("Rehiring Drag" if cc_k >= 1950 else "Normal"),
                cc_tone,
                "FRED CCSA",
                cc_dt,
                [round(p[1] / 1_000_000.0, 3) for p in ccsa[-24:]],
            )
        )

    if ic_k_val is not None and cc_k_val is not None:
        if ic_k_val <= 235.0 and (cc_k_val >= 1950.0 or (cc_chg_13w_pct is not None and cc_chg_13w_pct >= 8.0)):
            detail_parts = [f"Initial claims are calm ({ic_k_val:.0f}k) while continued claims are elevated ({cc_k_val / 1000.0:.2f}M"]
            if cc_chg_13w_pct is not None:
                detail_parts.append(f", {cc_chg_13w_pct:+.1f}% 13W")
            detail_parts.append(") — workers face slower rehiring.")
            divergences.append(
                {
                    "id": "low_fire_low_hire",
                    "severity": "warning",
                    "title": "Low-Fire / Low-Hire Freeze",
                    "detail": "".join(detail_parts),
                }
            )

    sahm = fred.get("SAHMREALTIME") or []
    sm_cur, _, sm_dt = _series_lookback_delta(sahm, 60)
    unrate = fred.get("UNRATE") or []
    ur_cur, ur_yoy_pp, _, ur_dt = _series_yoy_pp(unrate)
    if ur_cur is not None:
        ur_cur_val = round(ur_cur, 1)
    if sm_cur is not None:
        sm_cur_val = round(sm_cur, 2)
        sm_sc = _clamp_int((0.25 - sm_cur) * 140.0)
        sm_tone = _tone_from_score(sm_sc, 15)
        labor_parts.append((sm_sc, 0.16))
        growth_scores.append((sm_sc, 0.12))
        if ur_cur is not None:
            if ur_yoy_pp is not None:
                sm_delta = f"U-3 {ur_cur:.1f}% ({ur_yoy_pp:+.1f} pp YoY)"
            else:
                sm_delta = f"U-3 {ur_cur:.1f}% · Trigger >= +0.50"
        else:
            sm_delta = "Trigger >= +0.50"
        labor_indicators.append(
            _mk_indicator(
                "sahm_rule",
                "Sahm Rule & Headline U-3",
                sm_cur,
                f"{sm_cur:+.2f} pts",
                sm_delta,
                "Recession Trigger" if sm_cur >= 0.50 else ("Watch" if sm_cur >= 0.30 else "Clear"),
                sm_tone,
                "FRED SAHMREALTIME + UNRATE",
                sm_dt or ur_dt,
                [p[1] for p in sahm[-18:]],
            )
        )
        if sm_cur >= 0.45:
            divergences.append(
                {
                    "id": "sahm_trigger",
                    "severity": "alert",
                    "title": "Sahm Rule Near/At Recession Trigger",
                    "detail": f"Real-time Sahm indicator reads {sm_cur:+.2f} pts (threshold +0.50 pts).",
                }
            )

    temp = fred.get("TEMPHELPS") or []
    th_cur, th_yoy, _, th_dt = _series_yoy_pct(temp)
    _, th_chg_3m, _ = _series_lookback_delta(temp, 91)
    if th_cur is not None:
        th_3m_pct = None
        if th_chg_3m is not None and (th_cur - th_chg_3m) > 0:
            th_3m_pct = (th_chg_3m / (th_cur - th_chg_3m)) * 100.0
        if th_yoy is not None:
            temp_yoy_val = round(th_yoy, 1)
        th_sc = _clamp_int((th_yoy or 0.0) * 12.0 + (th_3m_pct or 0.0) * 18.0)
        th_tone = _tone_from_score(th_sc, 12)
        labor_parts.append((th_sc, 0.16))
        growth_scores.append((th_sc, 0.12))
        growth_mom_parts.append((th_3m_pct or th_yoy or 0.0) * 10.0)
        if th_yoy is not None and th_3m_pct is not None:
            th_delta = f"{th_yoy:+.1f}% YoY · {th_3m_pct:+.1f}% 3M"
        elif th_yoy is not None:
            th_delta = f"{th_yoy:+.1f}% YoY"
        elif th_3m_pct is not None:
            th_delta = f"{th_3m_pct:+.1f}% 3M"
        else:
            th_delta = None
        labor_indicators.append(
            _mk_indicator(
                "temp_help",
                "Temp Help Payrolls",
                round(th_cur / 1000.0, 2),
                f"{th_cur / 1000.0:.2f}M",
                th_delta,
                "Expanding" if (th_yoy or 0.0) >= 1.0 else ("Contracting" if (th_yoy or 0.0) <= -2.0 else "Stabilizing"),
                th_tone,
                "FRED TEMPHELPS",
                th_dt,
                [round(p[1] / 1000.0, 3) for p in temp[-18:]],
            )
        )
        if th_yoy is not None and th_yoy <= -2.5:
            divergences.append(
                {
                    "id": "temp_help_canary",
                    "severity": "alert" if th_yoy <= -4.0 else "warning",
                    "title": "Temp Help 6–9M Layoff Canary",
                    "detail": f"Temporary Help payrolls contracted {th_yoy:+.1f}% YoY ({th_cur / 1000.0:.2f}M), historically leading full-time payroll weakness.",
                }
            )

    jtsqur = fred.get("JTSQUR") or []
    jtsjol = fred.get("JTSJOL") or []
    jq_cur, _, jq_dt = _series_lookback_delta(jtsqur, 90)
    jol_cur, jol_yoy, _, jol_dt = _series_yoy_pct(jtsjol)
    if jol_cur is not None:
        jol_open_m_val = round(jol_cur / 1000.0, 2)
    if jq_cur is not None:
        jol_quits_val = round(jq_cur, 1)
        jq_sc = _clamp_int((jq_cur - 1.95) * 65.0 + (jol_yoy or 0.0) * 2.5)
        jq_tone = _tone_from_score(jq_sc, 12)
        labor_parts.append((jq_sc, 0.14))
        growth_scores.append((jq_sc, 0.08))
        if jol_cur is not None and jol_yoy is not None:
            jq_delta = f"{jol_cur / 1000.0:.2f}M openings ({jol_yoy:+.1f}% YoY)"
        elif jol_cur is not None:
            jq_delta = f"{jol_cur / 1000.0:.2f}M openings"
        else:
            jq_delta = None
        labor_indicators.append(
            _mk_indicator(
                "jolts_quits",
                "JOLTS Quits & Openings",
                round(jq_cur, 1),
                f"{jq_cur:.1f}% Quits",
                jq_delta,
                "Healthy Churn" if jq_cur >= 2.0 else ("Frozen Hiring" if jq_cur <= 1.7 else "Balanced"),
                jq_tone,
                "FRED JTSQUR + JTSJOL",
                jq_dt or jol_dt,
                [p[1] for p in jtsqur[-18:]],
            )
        )

    ahe = fred.get("CES0500000003") or []
    wage_cur, wage_yoy, _, wage_dt = _series_yoy_pct(ahe)
    if wage_cur is not None and wage_yoy is not None:
        wage_yoy_val = round(wage_yoy, 2)
        if 2.5 <= wage_yoy <= 3.7:
            wg_sc = _clamp_int(45.0 - abs(wage_yoy - 3.1) * 25.0)
            wg_status = "Goldilocks"
        elif wage_yoy > 3.7:
            wg_sc = _clamp_int(25.0 - (wage_yoy - 3.7) * 75.0)
            wg_status = "Wage Heat" if wage_yoy >= 4.2 else "Firm"
        else:
            wg_sc = _clamp_int(25.0 - (2.5 - wage_yoy) * 65.0)
            wg_status = "Cooling"
        wg_tone = _tone_from_score(wg_sc, 15)
        labor_parts.append((wg_sc, 0.14))
        wage_infl_press = _clamp_int((wage_yoy - 3.2) * 55.0)
        inflation_scores.append((wage_infl_press, 0.25))
        infl_mom_parts.append((wage_yoy - 3.2) * 18.0)
        # Build YoY sparkline when enough history exists
        wage_spark: List[float] = []
        if len(ahe) >= 13:
            for idx in range(max(12, len(ahe) - 12), len(ahe)):
                cur_pt = ahe[idx][1]
                prev_pt = ahe[idx - 12][1]
                if prev_pt > 0:
                    wage_spark.append(round(((cur_pt - prev_pt) / prev_pt) * 100.0, 2))
        labor_indicators.append(
            _mk_indicator(
                "wage_growth",
                "Avg Hourly Earnings YoY",
                wage_yoy_val,
                f"{wage_yoy:+.1f}% YoY",
                f"${wage_cur:.2f}/hr",
                wg_status,
                wg_tone,
                "FRED CES0500000003",
                wage_dt,
                wage_spark or [round(p[1], 2) for p in ahe[-18:]],
            )
        )
        if wage_yoy >= 4.2:
            divergences.append(
                {
                    "id": "wage_inflation_heat",
                    "severity": "alert" if wage_yoy >= 4.6 else "warning",
                    "title": "Wage Growth Re-Accelerating",
                    "detail": f"Average hourly earnings hit {wage_yoy:+.1f}% YoY (${wage_cur:.2f}/hr), above the Fed's ~3.5% comfort zone.",
                }
            )

    growth_axis = _avg_scores(growth_scores, 0)
    inflation_axis = _avg_scores(inflation_scores, 0)
    gi_score = _clamp_int(growth_axis * 0.65 - abs(inflation_axis) * 0.25 - max(0, inflation_axis) * 0.15)
    gi_tone = _tone_from_score(gi_score)

    labor_score = _avg_scores(labor_parts, 0)
    labor_tone = _tone_from_score(labor_score)
    labor_status = "Healthy" if labor_tone == "bullish" else ("Weakening" if labor_tone == "bearish" else "Mixed")
    labor_pulse = {
        "score": labor_score,
        "tone": labor_tone,
        "status": labor_status,
        "claims_k": ic_k_val,
        "continued_claims_m": round(cc_k_val / 1000.0, 2) if cc_k_val is not None else None,
        "unemp_pct": ur_cur_val,
        "sahm": sm_cur_val,
        "temp_help_yoy_pct": temp_yoy_val,
        "jolts_quits_pct": jol_quits_val,
        "jolts_openings_m": jol_open_m_val,
        "wage_yoy_pct": wage_yoy_val,
    }

    # =====================================================================
    # PILLAR 5: POSITIONING & FORWARD ODDS (15%)
    # =====================================================================
    pos_indicators: List[Dict[str, Any]] = []
    pos_parts: List[Tuple[int, float]] = []

    spx_cot = next((c for c in cftc if c["key"] == "spx"), None)
    if spx_cot:
        lnp = float(spx_cot["lev_net_pct"])
        am_np = float(spx_cot.get("am_net_pct") or 0.0)
        # Contrarian HF score tempered by Asset Manager crowding (basis/cash-and-carry arb)
        if lnp >= 18.0:
            hf_sc = _clamp_int(-(lnp - 14.0) * 3.0)
        elif lnp <= -10.0:
            hf_sc = _clamp_int((-lnp - 6.0) * 2.5)
        else:
            hf_sc = 10
        am_penalty = int(round((am_np - 35.0) * 1.4)) if am_np >= 38.0 else 0
        cot_sc = _clamp_int(hf_sc - am_penalty)
        if lnp <= -10.0 and am_np >= 38.0:
            cot_status = "Mixed (AM Crowded / HF Short)"
        elif lnp >= 18.0 or am_np >= 45.0:
            cot_status = "Crowded Long"
        elif lnp <= -10.0:
            cot_status = "Squeeze Fuel (HF Short)"
        else:
            cot_status = "Balanced"
        pos_parts.append((cot_sc, 0.30))
        pos_indicators.append(
            _mk_indicator(
                "cftc_spx",
                "CFTC E-mini Crowding (HF + AM)",
                lnp,
                f"HF {lnp:+.1f}%",
                f"AM {am_np:+.1f}% · HF {spx_cot['lev_chg_4w']:+.1f} pts (4W)",
                cot_status,
                _tone_from_score(cot_sc, 12),
                "CFTC TFF API",
                spx_cot.get("report_date"),
            )
        )

    ust_cot = next((c for c in cftc if c["key"] == "ust10y"), None)
    vix_cot = next((c for c in cftc if c["key"] == "vix"), None)
    if ust_cot or vix_cot:
        u_hf = float(ust_cot["lev_net_pct"]) if ust_cot else None
        u_am = float(ust_cot.get("am_net_pct") or 0.0) if ust_cot else None
        v_hf = float(vix_cot["lev_net_pct"]) if vix_cot else None
        v_4w = float(vix_cot.get("lev_chg_4w") or 0.0) if vix_cot else None
        rv_sc = 0
        if v_hf is not None and v_hf <= -15.0:
            rv_sc += _clamp_int((v_hf + 10.0) * 1.8)  # short-vol complacency = bearish
        elif v_hf is not None and v_hf >= 5.0:
            rv_sc += 10
        if u_hf is not None and u_hf <= -30.0:
            rv_sc += 12  # heavy bond short offers rate-relief squeeze cushion
        rv_sc = _clamp_int(rv_sc)
        pos_parts.append((rv_sc, 0.20))
        disp_bits = []
        delta_bits = []
        if u_hf is not None:
            disp_bits.append(f"10Y {u_hf:+.1f}%")
            delta_bits.append(f"10Y AM {u_am:+.1f}%")
        if v_hf is not None:
            disp_bits.append(f"VIX {v_hf:+.1f}%")
            delta_bits.append(f"VIX 4W {v_4w:+.1f}")
        pos_indicators.append(
            _mk_indicator(
                "cftc_rates_vol",
                "CFTC 10Y Rates & VIX Fut",
                v_hf if v_hf is not None else u_hf,
                " · ".join(disp_bits),
                " · ".join(delta_bits) or None,
                "Vol Complacency" if (v_hf is not None and v_hf <= -15.0) else ("Bond Short Cushion" if (u_hf is not None and u_hf <= -30.0) else "Balanced"),
                _tone_from_score(rv_sc, 12),
                "CFTC TFF API",
                (ust_cot or vix_cot).get("report_date"),
            )
        )

    now_utc_dt = datetime.now(timezone.utc)
    active_odds = [
        o for o in odds
        if not _is_expired_or_prior_year_contract(str(o.get("title") or ""), o.get("close_time"), now_utc_dt)
    ]
    rec_odds = [
        o["probability_pct"]
        for o in active_odds
        if o.get("category") == "Recession" and o.get("probability_pct") is not None
    ]
    avg_rec = round(sum(rec_odds) / len(rec_odds), 1) if rec_odds else None
    if avg_rec is not None:
        odds_sc = _clamp_int((30.0 - avg_rec) * 2.0)
        pos_parts.append((odds_sc, 0.25))
        pos_indicators.append(
            _mk_indicator(
                "prediction_odds",
                "Forward Recession Odds",
                avg_rec,
                f"{avg_rec:.1f}%",
                f"{len(rec_odds)} active contract{'s' if len(rec_odds) != 1 else ''}",
                "Low Risk" if avg_rec < 25 else ("Elevated Risk" if avg_rec >= 40 else "Priced Watch"),
                _tone_from_score(odds_sc, 15),
                "Kalshi + Polymarket",
            )
        )

    # Forward Fed Rate Path (score live FOMC Next hike/cut/hold contracts directly)
    hike_probs: List[float] = []
    cut_probs: List[float] = []
    hold_probs: List[float] = []
    fed_label_note = ""
    for o in active_odds:
        cat = str(o.get("category") or "")
        if cat not in ("FOMC Next", "Fed Cuts", "Fed Rates"):
            continue
        title_l = str(o.get("title") or "").lower()
        p = _clean_float(o.get("probability_pct"), 1)
        if p is None:
            continue
        if "hike" in title_l and "0bps" not in title_l and "0 bps" not in title_l:
            hike_probs.append(p)
            if not fed_label_note:
                fed_label_note = str(o.get("title") or "")[:44]
        elif "cut" in title_l and "0 times" not in title_l and "0 cuts" not in title_l:
            cut_probs.append(p)
        elif "0 times" in title_l or "0bps" in title_l or "0 bps" in title_l or "above 4.50%" in title_l:
            hold_probs.append(p)
    if hike_probs or cut_probs or hold_probs:
        max_hike = max(hike_probs) if hike_probs else 0.0
        max_cut = max(cut_probs) if cut_probs else 0.0
        max_hold = max(hold_probs) if hold_probs else 0.0
        if max_hike >= 50.0 or (max_hike >= max_cut and max_hike >= 25.0):
            fed_sc = _clamp_int(15.0 - max_hike * 0.75)
            fed_val = max_hike
            fed_disp = f"{max_hike:.1f}% Hike"
            fed_status = "Hawkish Hike Priced" if max_hike >= 50.0 else "Hike Risk"
        elif max_cut >= 50.0 or (max_cut > max_hold and max_cut >= 30.0):
            fed_sc = _clamp_int(10.0 + (max_cut - 30.0) * 0.5)
            fed_val = max_cut
            fed_disp = f"{max_cut:.1f}% Cut"
            fed_status = "Easing Priced"
        else:
            fed_sc = 0
            fed_val = max_hold or max_cut or max_hike
            fed_disp = f"{fed_val:.1f}% Hold"
            fed_status = "Hold Priced"
        pos_parts.append((fed_sc, 0.25))
        pos_indicators.append(
            _mk_indicator(
                "fed_rate_odds",
                "Forward Fed Rate Path",
                fed_val,
                fed_disp,
                fed_label_note or f"{len(hike_probs) + len(cut_probs) + len(hold_probs)} FOMC contracts",
                fed_status,
                _tone_from_score(fed_sc, 15),
                "Kalshi FOMC Markets",
            )
        )
        if max_hike >= 55.0:
            divergences.append(
                {
                    "id": "hawkish_fed_repricing",
                    "severity": "warning",
                    "title": "Hawkish Fed Hike Repricing",
                    "detail": f"Kalshi prices a {max_hike:.1f}% probability of an upcoming Fed rate hike — valuation headwind for long-duration equities.",
                }
            )

    pos_score = _avg_scores(pos_parts)
    pos_tone = _tone_from_score(pos_score)

    # =====================================================================
    # PILLAR 6: CROSS-ASSET & ALPHA INTERNALS (15%)
    # =====================================================================
    ca_indicators: List[Dict[str, Any]] = []
    ca_parts: List[Tuple[int, float]] = []

    skew_s = xasset.get("^SKEW")
    vvix_s = xasset.get("^VVIX")
    vix_s = xasset.get("^VIX")
    if skew_s is not None or vvix_s is not None:
        sk_v = round(float(skew_s.iloc[-1]), 1) if skew_s is not None and not skew_s.empty else None
        vv_v = round(float(vvix_s.iloc[-1]), 1) if vvix_s is not None and not vvix_s.empty else None
        vix_v = round(float(vix_s.iloc[-1]), 1) if vix_s is not None and not vix_s.empty else None
        tail_sc = _clamp_int(
            (30.0 - max(0.0, (sk_v or 130.0) - 135.0) * 2.5 - max(0.0, (vv_v or 95.0) - 102.0) * 2.2)
        )
        ca_parts.append((tail_sc, 0.18))
        disp = f"SKEW {sk_v:.0f}" if sk_v is not None else "—"
        if vv_v is not None:
            disp = f"{disp} · VVIX {vv_v:.0f}" if sk_v is not None else f"VVIX {vv_v:.0f}"
        ca_indicators.append(
            _mk_indicator(
                "cross_asset_vol",
                "Tail Hedging (SKEW / VVIX)",
                vv_v or sk_v,
                disp,
                f"Spot VIX {vix_v:.1f}" if vix_v is not None else None,
                "Tail Hedging Heavy" if tail_sc <= -15 else ("Calm" if tail_sc >= 15 else "Normal"),
                _tone_from_score(tail_sc, 15),
                "Yahoo Finance",
                sparkline=[round(float(x), 1) for x in (vvix_s if vvix_s is not None else skew_s).tail(22).tolist()],
            )
        )

    canary_ratios: List[Tuple[str, str, str]] = [
        ("xhb_spy", "Housing vs SPY (XHB/SPY)", "XHB/SPY"),
        ("kre_xlf", "Regional Banks vs XLF (KRE/XLF)", "KRE/XLF"),
        ("smh_spy", "Semis vs SPY (SMH/SPY)", "SMH/SPY"),
        ("sphb_splv", "High Beta vs Low Vol (SPHB/SPLV)", "SPHB/SPLV"),
    ]
    canary_specs = [("XHB", "SPY"), ("KRE", "XLF"), ("SMH", "SPY"), ("SPHB", "SPLV")]
    canary_chgs: List[float] = []
    canary_sparks: List[List[float]] = []
    canary_labels: List[str] = []
    for (num, den), (_, title, short) in zip(canary_specs, canary_ratios):
        st = _ratio_stats(xasset, num, den)
        if st:
            canary_chgs.append(st["chg_1m_pct"])
            canary_sparks.append(st["sparkline"])
            canary_labels.append(f"{short} {st['chg_1m_pct']:+.1f}%")
    if canary_chgs:
        avg_canary = sum(canary_chgs) / len(canary_chgs)
        cn_sc = _clamp_int(avg_canary * 10.0)
        ca_parts.append((cn_sc, 0.22))
        ca_indicators.append(
            _mk_indicator(
                "housing_banks_semis",
                "Cyclical Canaries (XHB·KRE·SMH)",
                round(avg_canary, 2),
                f"{avg_canary:+.1f}% (1M avg)",
                " · ".join(canary_labels[:3]),
                "Cyclical Risk-On" if cn_sc >= 15 else ("Defensive Lag" if cn_sc <= -15 else "Mixed"),
                _tone_from_score(cn_sc, 15),
                "Yahoo Finance",
                sparkline=canary_sparks[0] if canary_sparks else [],
            )
        )

    # Equal-Weight Breadth & Credit Confirmers (RSP/SPY · HYG/LQD)
    rsp_1m_st = _ratio_stats(xasset, "RSP", "SPY", lookback_bars=21)
    rsp_3m_st = _ratio_stats(xasset, "RSP", "SPY", lookback_bars=63)
    hyg_1m_st = _ratio_stats(xasset, "HYG", "LQD", lookback_bars=21)
    if rsp_1m_st or hyg_1m_st:
        rsp_1m = rsp_1m_st["chg_1m_pct"] if rsp_1m_st else 0.0
        rsp_3m = rsp_3m_st["chg_1m_pct"] if rsp_3m_st else 0.0
        hyg_1m = hyg_1m_st["chg_1m_pct"] if hyg_1m_st else 0.0
        bc_sc = _clamp_int((rsp_1m * 10.0) + (hyg_1m * 16.0) + (rsp_3m * 3.0))
        bc_tone = _tone_from_score(bc_sc, 12)
        ca_parts.append((bc_sc, 0.20))
        bc_disp = f"RSP/SPY {rsp_1m:+.1f}%" if rsp_1m_st else f"HYG/LQD {hyg_1m:+.1f}%"
        bc_delta_bits: List[str] = []
        if rsp_3m_st:
            bc_delta_bits.append(f"RSP 3M {rsp_3m:+.1f}%")
        if hyg_1m_st:
            bc_delta_bits.append(f"HYG/LQD {hyg_1m:+.1f}% 1M")
        ca_indicators.append(
            _mk_indicator(
                "breadth_credit_confirm",
                "Breadth & Credit Confirm (RSP·HYG)",
                round(rsp_1m if rsp_1m_st else hyg_1m, 2),
                bc_disp,
                " · ".join(bc_delta_bits) or None,
                "Confirming" if bc_tone == "bullish" else ("Stress Confirmed" if bc_tone == "bearish" else "Holding Up"),
                bc_tone,
                "Yahoo Finance",
                sparkline=(rsp_1m_st or hyg_1m_st)["sparkline"],
            )
        )

    # Copper / Gold & Consumer Cyclical Ratio (HG=F/GC=F · XLY/XLP)
    cg_st = _ratio_stats(xasset, "HG=F", "GC=F", lookback_bars=21)
    xly_st = _ratio_stats(xasset, "XLY", "XLP", lookback_bars=21)
    if cg_st or xly_st:
        cg_1m = cg_st["chg_1m_pct"] if cg_st else 0.0
        xly_1m = xly_st["chg_1m_pct"] if xly_st else 0.0
        cu_sc = _clamp_int(cg_1m * 5.0 + xly_1m * 7.0)
        cu_tone = _tone_from_score(cu_sc, 12)
        ca_parts.append((cu_sc, 0.18))
        cu_disp = f"{cg_1m:+.1f}% (1M)" if cg_st else f"XLY/XLP {xly_1m:+.1f}%"
        cu_delta_bits: List[str] = []
        if cg_st:
            cu_delta_bits.append(f"Cu/Au {cg_st['value']:.4f}")
        if xly_st:
            cu_delta_bits.append(f"XLY/XLP {xly_1m:+.1f}% 1M")
        ca_indicators.append(
            _mk_indicator(
                "copper_gold",
                "Copper / Gold & Consumer",
                round(cg_1m if cg_st else xly_1m, 2),
                cu_disp,
                " · ".join(cu_delta_bits) or None,
                "Growth / Reflation" if cu_tone == "bullish" else ("Defensive" if cu_tone == "bearish" else "Balanced"),
                cu_tone,
                "Yahoo Finance",
                sparkline=(cg_st or xly_st)["sparkline"],
            )
        )

    # Alpha internal breadth + Form 4 (20% neutral) + 10-Q risk drift (60% neutral) + 7D score net
    p50 = internal.get("pct_above_50dma")
    p200 = internal.get("pct_above_200dma")
    bnet = internal.get("breadth_net_7d")
    esc_pct = internal.get("escalating_risk_pct")
    ins_pct = internal.get("insider_buy_pct")
    int_sc = 0
    if p50 is not None:
        int_sc += int(round((p50 - 50.0) * 1.3))
    if p200 is not None:
        int_sc += int(round((p200 - 50.0) * 0.4))
    if bnet is not None:
        int_sc += max(-12, min(12, int(round(bnet * 0.3))))
    if ins_pct is not None:
        int_sc += max(-15, min(25, int(round((ins_pct - 20.0) * 0.8))))
    if esc_pct is not None:
        int_sc -= min(20, int(round(max(0.0, esc_pct - 60.0) * 0.7)))
    int_sc = _clamp_int(int_sc)
    ca_parts.append((int_sc, 0.22))
    int_delta_parts = []
    if bnet is not None:
        int_delta_parts.append(f"7D Score Net {bnet:+d}")
    if ins_pct is not None:
        int_delta_parts.append(f"Form 4 Buy {ins_pct:.0f}%")
    if esc_pct is not None:
        int_delta_parts.append(f"10-Q Drift {esc_pct:.0f}%")
    ca_indicators.append(
        _mk_indicator(
            "alpha_micro_macro",
            "Alpha Breadth & Filings Pulse",
            p50,
            f"{p50:.0f}% > 50D" if p50 is not None else "N/A",
            " · ".join(int_delta_parts) or None,
            "Broadening" if int_sc >= 15 else ("Weak Internals" if int_sc <= -15 else "Selective"),
            _tone_from_score(int_sc, 15),
            "Alpha SQLite Universe",
        )
    )

    if spx_cot and (float(spx_cot["lev_net_pct"]) >= 16.0 or float(spx_cot.get("am_net_pct") or 0.0) >= 45.0) and p50 is not None and p50 < 48.0:
        divergences.append(
            {
                "id": "crowded_long_narrow_breadth",
                "severity": "warning",
                "title": "Crowded Positioning on Narrow Breadth",
                "detail": (
                    f"CFTC E-mini positioning is extended (HF {spx_cot['lev_net_pct']:+.1f}%, AM "
                    f"{float(spx_cot.get('am_net_pct') or 0.0):+.1f}%) while only {p50:.0f}% of tracked stocks sit above their 50-DMA."
                ),
            }
        )
    if esc_pct is not None and esc_pct >= 72.0 and int(internal.get("filings_checked") or 0) >= 5:
        divergences.append(
            {
                "id": "cfo_risk_drift",
                "severity": "warning",
                "title": "10-Q/10-K Risk-Factor Escalation",
                "detail": f"{esc_pct:.0f}% of recently diffed SEC filings escalated risk-factor warnings (above 72% alert threshold).",
            }
        )

    ca_score = _avg_scores(ca_parts)
    ca_tone = _tone_from_score(ca_score)

    # =====================================================================
    # COMPOSITE MACRO REGIME + 4-QUADRANT CYCLE CLOCK
    # =====================================================================
    pillars: List[Dict[str, Any]] = [
        {
            "key": "liquidity",
            "name": "Liquidity Plumbing",
            "weight": 0.20,
            "score": liq_score,
            "tone": liq_tone,
            "status": "Expanding" if liq_tone == "bullish" else ("Draining" if liq_tone == "bearish" else "Neutral"),
            "summary": "Fed/TGA/RRP net reserves, SOFR repo spread, bank credit, M2 money supply YoY, and Broad US Dollar.",
            "indicators": liq_indicators,
        },
        {
            "key": "credit",
            "name": "Credit & Lending",
            "weight": 0.20,
            "score": cred_score,
            "tone": cred_tone,
            "status": "Benign" if cred_tone == "bullish" else ("Stressed" if cred_tone == "bearish" else "Balanced"),
            "summary": "HY/CCC/IG corporate spreads (bifurcation watch), Chicago Fed NFCI, and Fed SLOOS bank lending standards.",
            "indicators": cred_indicators,
        },
        {
            "key": "growth_inflation",
            "name": "Growth & Inflation",
            "weight": 0.15,
            "score": gi_score,
            "tone": gi_tone,
            "status": "Constructive" if gi_tone == "bullish" else ("Headwind" if gi_tone == "bearish" else "Mixed"),
            "summary": "GDPNow, WEI, OECD CLI, 10Y–2Y/3M curve, Freight vs. Core PCE YoY, 10Y real yields, 5Y5Y, and WTI crude.",
            "indicators": gi_indicators,
        },
        {
            "key": "labor_wages",
            "name": "Labor & Wages",
            "weight": 0.15,
            "score": labor_score,
            "tone": labor_tone,
            "status": labor_status,
            "summary": "Initial & continued claims, Sahm Rule/U-3, Temp Help 6–9M canary, JOLTS quits/openings, and hourly wage inflation.",
            "indicators": labor_indicators,
        },
        {
            "key": "positioning_odds",
            "name": "Positioning & Forward Odds",
            "weight": 0.15,
            "score": pos_score,
            "tone": pos_tone,
            "status": "Supportive" if pos_tone == "bullish" else ("Crowded / Cautious" if pos_tone == "bearish" else "Balanced"),
            "summary": "CFTC E-mini (HF+AM), 10Y/VIX futures positioning, active Recession odds, and live Kalshi Fed Rate Path.",
            "indicators": pos_indicators,
        },
        {
            "key": "cross_asset_internal",
            "name": "Cross-Asset & Alpha Internals",
            "weight": 0.15,
            "score": ca_score,
            "tone": ca_tone,
            "status": "Risk-On" if ca_tone == "bullish" else ("Cautious" if ca_tone == "bearish" else "Selective"),
            "summary": "SKEW/VVIX hedging, cyclical canaries, RSP/SPY & HYG/LQD confirmers, Copper/Gold, and Street-calibrated Alpha internals.",
            "indicators": ca_indicators,
        },
    ]

    composite_score = _clamp_int(sum(p["score"] * p["weight"] for p in pillars))
    overall_tone = _tone_from_score(composite_score, 12)

    if growth_axis >= 0 and inflation_axis < 0:
        quadrant = "Goldilocks"
    elif growth_axis >= 0 and inflation_axis >= 0:
        quadrant = "Reflation"
    elif growth_axis < 0 and inflation_axis >= 0:
        quadrant = "Stagflation"
    else:
        quadrant = "Deflationary Slowdown"

    # Compute 1-3M Drift Vector from growth & inflation momentum
    g_mom = sum(growth_mom_parts) / len(growth_mom_parts) if growth_mom_parts else 0.0
    i_mom = sum(infl_mom_parts) / len(infl_mom_parts) if infl_mom_parts else 0.0
    proj_g = max(-100.0, min(100.0, growth_axis + g_mom))
    proj_i = max(-100.0, min(100.0, inflation_axis + i_mom))
    if proj_g >= 0 and proj_i < 0:
        drift_target = "Goldilocks"
    elif proj_g >= 0 and proj_i >= 0:
        drift_target = "Reflation"
    elif proj_g < 0 and proj_i >= 0:
        drift_target = "Stagflation"
    else:
        drift_target = "Deflationary Slowdown"

    drift_label = (
        f"Anchored in {quadrant}"
        if drift_target == quadrant
        else f"Drifting toward {drift_target}"
    )

    playbook = QUADRANT_PLAYBOOKS[quadrant]
    # Escalate defensive rules if divergences or composite stress warrant
    sev_count = len(divergences)
    if composite_score <= -25 or any(d.get("severity") == "alert" for d in divergences):
        entry_rule = (
            f"Macro Risk Alert ({quadrant}, {composite_score:+d}): "
            + playbook["entry_rule"]
            + " Cap initial entries at 1/3–1/2 size until credit/liquidity stabilizes."
        )
        exit_rule = (
            f"Macro Tightening ({sev_count} divergence{'s' if sev_count != 1 else ''}): "
            + playbook["exit_rule"]
        )
    else:
        entry_rule = playbook["entry_rule"]
        exit_rule = playbook["exit_rule"]

    action_posture = {
        "quadrant": quadrant,
        "regime_label": playbook["regime_label"],
        "tone": overall_tone,
        "equity_exposure_band": playbook["equity_exposure_band"],
        "cash_posture": playbook["cash_posture"],
        "entry_rule": entry_rule,
        "exit_rule": exit_rule,
        "tranche_modifier": playbook["tranche_modifier"],
        "buy_hurdle_delta_pct": playbook["buy_hurdle_delta_pct"],
        "favored_sectors": playbook["favored_sectors"],
        "headwind_sectors": playbook["headwind_sectors"],
        "historical_examples": playbook["historical_examples"],
        "education_summary": playbook["education_summary"],
    }

    now_utc_iso = datetime.now(timezone.utc).isoformat()
    market_date_et = _now_et().strftime("%Y-%m-%d")

    geo_pulse = _read_briefcase_geo_pulse(conn)
    geo_div = _build_geo_energy_divergence(geo_pulse)
    if geo_div:
        divergences.append(geo_div)

    return {
        "generated_at": now_utc_iso,
        "market_date_et": market_date_et,
        "composite_score": composite_score,
        "tone": overall_tone,
        "quadrant": quadrant,
        "regime_label": playbook["regime_label"],
        "growth_axis": int(round(growth_axis)),
        "inflation_axis": int(round(inflation_axis)),
        "growth_momentum": int(round(max(-60.0, min(60.0, g_mom)))),
        "inflation_momentum": int(round(max(-60.0, min(60.0, i_mom)))),
        "drift_target": drift_target,
        "drift_label": drift_label,
        "pillars": pillars,
        "divergences": divergences,
        "briefcase_geo_pulse": geo_pulse,
        "prediction_markets": odds,
        "cftc_positioning": cftc,
        "oecd_cli": oecd,
        "internal_pulse": internal,
        "labor_pulse": labor_pulse,
        "action_posture": action_posture,
        "playbooks": list(QUADRANT_PLAYBOOKS.values()),
        "history": [],
    }


_GEO_PROXY_SYMBOLS = ("CL=F", "BZ=F", "XLE", "BDRY", "GLD", "ITA")
_GEO_ESCALATION_TERMS = (
    "strike",
    "war",
    "invad",
    "invasion",
    "attack",
    "military action",
    "hormuz",
    "blockade",
    "nuclear",
    "missile",
    "icbm",
    "mobilization",
    "conflict",
    "clash",
    "escalation",
    "retaliat",
)
_GEO_EXCLUDE_TERMS = (
    "ceasefire continues",
    "peace deal",
    "prisoner exchange",
    "meet with",
)


def _read_briefcase_geo_pulse(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Zero-network SQLite read of cached Briefcase proxy, escalation odds, and OSINT triage alerts."""
    try:
        rows = conn.execute(
            """
            SELECT cache_key, payload_json, updated_at
            FROM sitroom_snapshot_cache
            WHERE cache_key IN ('market_proxies', 'polymarket_markets', 'local_osint_triage')
            """
        ).fetchall()
    except Exception:
        return {}

    if not rows:
        return {}

    by_key: Dict[str, Dict[str, Any]] = {}
    latest_ts: Optional[str] = None
    for r in rows:
        ck = str(r["cache_key"])
        ts = str(r["updated_at"] or "")
        if ts and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
        try:
            by_key[ck] = {"payload": json.loads(r["payload_json"]), "updated_at": ts}
        except Exception:
            continue

    if not by_key:
        return {}

    energy_proxies: List[Dict[str, Any]] = []
    energy_shock_reasons: List[str] = []
    proxies_raw = (by_key.get("market_proxies") or {}).get("payload")
    if isinstance(proxies_raw, list):
        by_sym = {
            str(item.get("symbol") or "").upper(): item
            for item in proxies_raw
            if isinstance(item, dict) and item.get("symbol")
        }
        for sym in _GEO_PROXY_SYMBOLS:
            item = by_sym.get(sym)
            if not item:
                continue
            px = _clean_float(item.get("price"), 2)
            raw_chg = _clean_float(item.get("change_pct"), 6)
            chg_pts = round(raw_chg * 100.0, 2) if raw_chg is not None else None
            name = str(item.get("name") or sym)
            energy_proxies.append(
                {
                    "symbol": sym,
                    "name": name,
                    "price": px,
                    "change_pct_pts": chg_pts,
                }
            )
            if sym == "CL=F":
                if (px is not None and px >= 85.0) or (chg_pts is not None and chg_pts >= 2.5):
                    energy_shock_reasons.append(
                        f"WTI Crude ${px:.2f} ({chg_pts:+.1f}%)" if px is not None and chg_pts is not None else f"WTI Crude spike"
                    )
            elif sym == "BZ=F":
                if (px is not None and px >= 88.0) or (chg_pts is not None and chg_pts >= 2.5):
                    energy_shock_reasons.append(
                        f"Brent ${px:.2f} ({chg_pts:+.1f}%)" if px is not None and chg_pts is not None else f"Brent spike"
                    )
            elif sym == "XLE" and chg_pts is not None and chg_pts >= 2.5:
                energy_shock_reasons.append(f"XLE {chg_pts:+.1f}%")
            elif sym == "BDRY" and chg_pts is not None and chg_pts >= 3.0:
                energy_shock_reasons.append(f"Dry Bulk (BDRY) {chg_pts:+.1f}%")

    escalation_odds: List[Dict[str, Any]] = []
    pm_raw = (by_key.get("polymarket_markets") or {}).get("payload")
    if isinstance(pm_raw, list):
        candidates: List[Dict[str, Any]] = []
        for m in pm_raw:
            if not isinstance(m, dict):
                continue
            title = str(m.get("title") or m.get("question") or "").strip()
            tl = title.lower()
            if not tl:
                continue
            if any(ex in tl for ex in _GEO_EXCLUDE_TERMS):
                continue
            if not any(term in tl for term in _GEO_ESCALATION_TERMS):
                continue
            prob = _clean_float(m.get("yes_prob"), 1)
            chg24 = _clean_float(m.get("change_24h_pts"), 1)
            vol24 = _clean_float(m.get("volume_24h"), 0) or 0.0
            if prob is None:
                continue
            if (chg24 is not None and chg24 >= 5.0) or (prob >= 35.0 and vol24 >= 2500.0):
                candidates.append(
                    {
                        "title": title,
                        "theater": m.get("theater"),
                        "yes_prob": prob,
                        "change_24h_pts": chg24,
                        "volume_24h": vol24,
                    }
                )
        candidates.sort(
            key=lambda c: (abs(c["change_24h_pts"] or 0.0), c["yes_prob"] or 0.0),
            reverse=True,
        )
        escalation_odds = candidates[:3]

    critical_clusters: List[Dict[str, Any]] = []
    watch_alerts: List[Dict[str, Any]] = []
    triage_raw = (by_key.get("local_osint_triage") or {}).get("payload")
    if isinstance(triage_raw, dict):
        for cl in triage_raw.get("clusters") or []:
            if not isinstance(cl, dict):
                continue
            sev = str(cl.get("severity") or "").lower()
            esc = int(cl.get("escalation_score") or 0)
            if sev == "critical" or esc >= 80:
                critical_clusters.append(
                    {
                        "headline": str(cl.get("headline") or "").strip(),
                        "theater": cl.get("theater"),
                        "severity": sev or "high",
                        "escalation_score": esc,
                    }
                )
        critical_clusters.sort(key=lambda c: c["escalation_score"], reverse=True)
        critical_clusters = critical_clusters[:3]

        for wa in triage_raw.get("watch_triage") or []:
            if not isinstance(wa, dict):
                continue
            urg = str(wa.get("urgency") or "").lower()
            if urg in ("critical", "high"):
                watch_alerts.append(
                    {
                        "rule_keyword": str(wa.get("rule_keyword") or "").strip(),
                        "urgency": urg,
                        "rationale": str(wa.get("rationale") or "").strip(),
                    }
                )
        watch_alerts = watch_alerts[:3]

    has_stress = bool(energy_shock_reasons or escalation_odds or critical_clusters or watch_alerts)
    return {
        "updated_at": latest_ts,
        "energy_proxies": energy_proxies,
        "energy_shock_reasons": energy_shock_reasons,
        "escalation_odds": escalation_odds,
        "critical_clusters": critical_clusters,
        "watch_alerts": watch_alerts,
        "has_stress": has_stress,
    }


def _build_geo_energy_divergence(geo_pulse: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(geo_pulse, dict) or not geo_pulse.get("has_stress"):
        return None

    parts: List[str] = []
    reasons = geo_pulse.get("energy_shock_reasons") or []
    if reasons:
        parts.append(", ".join(reasons[:2]))

    watch_alerts = geo_pulse.get("watch_alerts") or []
    critical_clusters = geo_pulse.get("critical_clusters") or []
    if watch_alerts:
        wa = watch_alerts[0]
        parts.append(f"Watch: {wa['rule_keyword']} ({wa['urgency']})")
    elif critical_clusters:
        cl = critical_clusters[0]
        parts.append(f"OSINT [{cl['escalation_score']}/100]: {cl['headline'][:68]}")

    esc_odds = geo_pulse.get("escalation_odds") or []
    if esc_odds:
        eo = esc_odds[0]
        chg_str = f" ({eo['change_24h_pts']:+.1f}p)" if eo.get("change_24h_pts") is not None else ""
        parts.append(f"{eo['title'][:48]}: {eo['yes_prob']:.1f}%{chg_str}")

    if not parts:
        return None

    has_crit = any(c.get("severity") == "critical" for c in critical_clusters) or any(
        w.get("urgency") == "critical" for w in watch_alerts
    )
    proxies = {p.get("symbol"): p for p in (geo_pulse.get("energy_proxies") or [])}
    wti = proxies.get("CL=F") or {}
    brent = proxies.get("BZ=F") or {}
    oil_alert = (
        (wti.get("price") is not None and wti["price"] >= 90.0)
        or (wti.get("change_pct_pts") is not None and wti["change_pct_pts"] >= 4.0)
        or (brent.get("price") is not None and brent["price"] >= 95.0)
    )
    severity = "alert" if (has_crit or oil_alert) else "warning"

    return {
        "id": "briefcase_geo_energy",
        "severity": severity,
        "title": "Geopolitical & Energy Shock (Briefcase)",
        "detail": " · ".join(parts[:3]),
        "action_hash": "#/sitroom/desk",
        "action_label": "Open Briefcase →",
    }


def _load_macro_history(conn: sqlite3.Connection, limit: int = 90) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT market_date_et, captured_at, composite_score, quadrant, drift_target, regime_label,
               liquidity_score, credit_score, growth_score, positioning_score, cross_asset_score
        FROM macro_regime_history
        ORDER BY market_date_et ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def _save_macro_snapshot(conn: sqlite3.Connection, snapshot: Dict[str, Any]) -> None:
    now_iso = str(snapshot.get("generated_at") or datetime.now(timezone.utc).isoformat())
    payload_copy = dict(snapshot)
    payload_copy.pop("history", None)
    serialized = json.dumps(payload_copy)
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, 'deterministic_macro_v1', ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (MACRO_CACHE_KEY, serialized, now_iso),
    )

    p_map = {p["key"]: p["score"] for p in (snapshot.get("pillars") or [])}
    conn.execute(
        """
        INSERT INTO macro_regime_history (
            market_date_et, captured_at, composite_score, quadrant, drift_target, regime_label,
            liquidity_score, credit_score, growth_score, positioning_score, cross_asset_score, payload_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(market_date_et) DO UPDATE SET
            captured_at = excluded.captured_at,
            composite_score = excluded.composite_score,
            quadrant = excluded.quadrant,
            drift_target = excluded.drift_target,
            regime_label = excluded.regime_label,
            liquidity_score = excluded.liquidity_score,
            credit_score = excluded.credit_score,
            growth_score = excluded.growth_score,
            positioning_score = excluded.positioning_score,
            cross_asset_score = excluded.cross_asset_score,
            payload_json = excluded.payload_json
        """,
        (
            snapshot["market_date_et"],
            now_iso,
            int(snapshot["composite_score"]),
            str(snapshot["quadrant"]),
            snapshot.get("drift_target"),
            str(snapshot["regime_label"]),
            p_map.get("liquidity"),
            p_map.get("credit"),
            p_map.get("growth_inflation"),
            p_map.get("positioning_odds"),
            p_map.get("cross_asset_internal"),
            serialized,
        ),
    )
    conn.commit()


def get_cached_macro_horizon(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Pure SQLite read of the cached Macro Horizon snapshot (zero network calls)."""
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (MACRO_CACHE_KEY,),
    ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["payload_json"])
        if isinstance(data, dict):
            data["history"] = _load_macro_history(conn)
            geo_pulse = _read_briefcase_geo_pulse(conn)
            data["briefcase_geo_pulse"] = geo_pulse
            divs = [
                d
                for d in (data.get("divergences") or [])
                if isinstance(d, dict) and d.get("id") != "briefcase_geo_energy"
            ]
            geo_div = _build_geo_energy_divergence(geo_pulse)
            if geo_div:
                divs.append(geo_div)
            data["divergences"] = divs
            return data
    except Exception:
        pass
    return None


def _is_cache_fresh(snapshot: Optional[Dict[str, Any]]) -> bool:
    if not snapshot:
        return False
    raw_ts = str(snapshot.get("generated_at") or "").strip()
    if not raw_ts:
        return False
    try:
        dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        return age < MACRO_TTL_SECONDS
    except Exception:
        return False


def _collect_all_macro_sources(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Fetch all external feeds concurrently (fault-isolated, sequential FRED Session) + internal SQLite pulse."""
    fred_ids = [
        "WALCL", "RRPONTSYD", "TOTBKCR", "M2SL", "DTWEXBGS",
        "BAMLH0A0HYM2", "BAMLH0A3HYC", "BAMLC0A0CM", "NFCI", "DRTSCILM",
        "GDPNOW", "WEI", "T10Y2Y", "T10Y3M", "PCEPILFE", "T5YIFR", "DFII10", "DCOILWTICO", "TSIFRGHT",
        "ICSA", "CCSA", "UNRATE", "SAHMREALTIME", "TEMPHELPS", "JTSJOL", "JTSQUR", "CES0500000003",
    ]
    internal = _compute_internal_micro_macro(conn)
    fred_results: Dict[str, List[Tuple[str, float]]] = {}
    treasury: Dict[str, Any] = {"tga_series": [], "debt_series": []}
    nyfed: Dict[str, Any] = {}
    oecd: Dict[str, Any] = {}
    cftc: List[Dict[str, Any]] = []
    odds: List[Dict[str, Any]] = []
    xasset: Dict[str, pd.Series] = {}

    def _safe_fut(f, default, wait_sec: int = 16):
        try:
            return f.result(timeout=wait_sec)
        except Exception:
            return default

    pool = ThreadPoolExecutor(max_workers=8)
    try:
        fut_fred = pool.submit(_fetch_fred_batch, fred_ids, 24)
        fut_treas = pool.submit(_fetch_treasury_tga_and_debt)
        fut_nyfed = pool.submit(_fetch_nyfed_funding)
        fut_oecd = pool.submit(_fetch_oecd_cli)
        fut_cftc = pool.submit(_fetch_cftc_tff)
        fut_odds = pool.submit(_fetch_prediction_odds)
        fut_xasset = pool.submit(_fetch_cross_asset_canaries)

        fred_results = _safe_fut(fut_fred, {}, wait_sec=35)
        treasury = _safe_fut(fut_treas, {"tga_series": [], "debt_series": []})
        nyfed = _safe_fut(fut_nyfed, {})
        oecd = _safe_fut(fut_oecd, {})
        cftc = _safe_fut(fut_cftc, [])
        odds = _safe_fut(fut_odds, [])
        xasset = _safe_fut(fut_xasset, {})
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    return {
        "fred": fred_results,
        "treasury": treasury,
        "nyfed": nyfed,
        "gscpi": {},
        "oecd": oecd,
        "cftc": cftc,
        "odds": odds,
        "xasset": xasset,
        "internal": internal,
    }


_MACRO_REFRESH_LOCK = threading.Lock()


def get_macro_horizon(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Any]:
    """Return 4h-cached Macro Horizon telemetry & regime synthesis, refreshing concurrently when stale."""
    def _attach_live_overlays(snap: Dict[str, Any]) -> Dict[str, Any]:
        try:
            from .alexandria_intel import get_cme_fedwatch

            fw_res = get_cme_fedwatch(force=False)
            if fw_res.get("fedwatch") is not None:
                snap["fedwatch"] = fw_res["fedwatch"]
        except Exception:
            pass
        try:
            from .frankfurter_fx import get_ecb_fx_snapshot

            fx_res = get_ecb_fx_snapshot(force=False)
            if fx_res.get("fx") is not None:
                snap["fx_ecb"] = fx_res["fx"]
        except Exception:
            pass
        return snap

    if not force_refresh:
        cached = get_cached_macro_horizon(conn)
        if _is_cache_fresh(cached):
            return _attach_live_overlays(cached)  # type: ignore[arg-type]

    with _MACRO_REFRESH_LOCK:
        if not force_refresh:
            cached2 = get_cached_macro_horizon(conn)
            if _is_cache_fresh(cached2):
                return _attach_live_overlays(cached2)  # type: ignore[arg-type]
        raw = _collect_all_macro_sources(conn)
        snapshot = _synthesize_macro_horizon(conn, raw)
        _save_macro_snapshot(conn, snapshot)
        snapshot["history"] = _load_macro_history(conn)
        return _attach_live_overlays(snapshot)


# ---------------------------------------------------------------------------
# On-Demand AI Macro Strategist 30-90D Forecast
# ---------------------------------------------------------------------------


def get_cached_macro_forecast(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    key = f"{MACRO_FORECAST_CACHE_PREFIX}:{_now_et().strftime('%Y-%m-%d')}"
    row = conn.execute("SELECT payload_json FROM ai_cache WHERE cache_key = ?", (key,)).fetchone()
    if not row:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key LIKE ? ORDER BY created_at DESC LIMIT 1",
            (f"{MACRO_FORECAST_CACHE_PREFIX}:%",),
        ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["payload_json"])
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def generate_macro_forecast(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    key = f"{MACRO_FORECAST_CACHE_PREFIX}:{_now_et().strftime('%Y-%m-%d')}"
    if not force_refresh:
        cached = get_cached_macro_forecast(conn)
        if cached and cached.get("market_date_et") == _now_et().strftime("%Y-%m-%d"):
            return cached

    api_key = "" if local_only else _require_gemini_key(conn)
    macro = get_macro_horizon(conn, force_refresh=False)

    ai_diffusion_ctx: Optional[Dict[str, Any]] = None
    try:
        from .ai_diffusion import get_cached_ai_diffusion, summarize_ai_diffusion_for_ai

        ai_diffusion_ctx = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(conn))
    except Exception:
        ai_diffusion_ctx = None

    compact_ctx = {
        "market_date_et": macro["market_date_et"],
        "composite_score": macro["composite_score"],
        "quadrant": macro["quadrant"],
        "drift_label": macro["drift_label"],
        "growth_axis": macro["growth_axis"],
        "inflation_axis": macro["inflation_axis"],
        "pillars": [
            {
                "name": p["name"],
                "score": p["score"],
                "status": p["status"],
                "indicators": [
                    {
                        "name": ind["name"],
                        "value": ind["display_value"],
                        "delta": ind["delta_label"],
                        "status": ind["status"],
                    }
                    for ind in (p.get("indicators") or [])
                ],
            }
            for p in (macro.get("pillars") or [])
        ],
        "divergences": macro.get("divergences") or [],
        "briefcase_geo_pulse": macro.get("briefcase_geo_pulse") or {},
        "prediction_markets": macro.get("prediction_markets") or [],
        "cftc_positioning": macro.get("cftc_positioning") or [],
        "oecd_cli": macro.get("oecd_cli") or {},
        "internal_pulse": macro.get("internal_pulse") or {},
        "labor_pulse": macro.get("labor_pulse") or {},
        "action_posture": macro.get("action_posture") or {},
        "ai_diffusion": ai_diffusion_ctx,
    }

    prompt = (
        "You are a chief global macro strategist & institutional portfolio allocator.\n"
        "Using the live multi-pillar telemetry below across all 6 pillars (Net Liquidity with TGA/RRP, Repo Plumbing, Bank Credit, M2 YoY & Broad USD; HY/CCC/IG Credit Spreads & bifurcation, NFCI, SLOOS; GDPNow/WEI/OECD CLI, 10Y–2Y/3M Yield Curve, Freight, Real Yields, Core PCE YoY, 5Y5Y Inflation & WTI Crude; Labor & Wages — Initial & Continued Claims, Sahm Rule/U-3, Temp Help 6–9M canary, JOLTS Quits/Openings, Avg Hourly Earnings YoY; CFTC E-mini HF+AM, 10Y/VIX positioning, active Recession odds & live Kalshi Fed Rate Path; SKEW/VVIX, cyclical canaries, RSP/SPY & HYG/LQD confirmers, Copper/Gold & XLY/XLP, Alpha breadth/Form 4/10-Q drift; Briefcase geopolitical/energy shock signals; and the companion AI Diffusion Monitor — Census BTOS adoption, Hyperscaler CapEx vs. SaaS monetization spread, 4-layer stack rotation Power→Silicon→Cloud→Apps/SMB, SMB vs. Gig split, Labor Productivity, and the unscored White-Collar AI Labor Pulse: USINFO/USPBS payrolls & Bachelor's+ unemployment vs. U-3), generate an original, educational 30–90 day macro perspective and actionable entry/exit playbook.\n"
        "Cite exact numbers and divergences from the payload rather than generic platitudes. Explicitly incorporate `labor_pulse` (tightness, rehiring friction, Temp Help canary, and wage-inflation pressure vs. Fed path) and, when `ai_diffusion` is present, weave both diffusion regimes and `white_collar_labor` (headcount compression vs. margin expansion / per-seat SaaS risk) into your outlook, bull/base/bear cases, triggers, and favored themes.\n\n"
        f"Macro Telemetry:\n{json.dumps(compact_ctx, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence 30–90D macro thesis\n'
        '- "regime_conviction": one of "High", "Moderate", or "Low / Transition"\n'
        '- "outlook_30_90d": 2–3 sentences synthesizing liquidity trajectory, credit health, growth/inflation quadrant drift, and positioning\n'
        '- "bull_case": 1–2 sentences describing what unlocks sustained upside over the next 30–90 days\n'
        '- "base_case": 1–2 sentences describing the most probable path and sector leadership\n'
        '- "bear_case": 1–2 sentences identifying the primary left-tail risk or plumbing break\n'
        '- "key_triggers_to_watch": array of 3–4 concrete indicator thresholds to watch next\n'
        '- "entry_exit_playbook": 2 sentences translating this macro call into stock entry pacing, stop discipline, and cash posture\n'
        '- "favored_themes": array of 3–4 favored equity themes or sectors\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=90)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    conv = str(parsed.get("regime_conviction") or "Moderate").strip()
    if conv not in ("High", "Moderate", "Low / Transition"):
        conv = "Moderate"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "headline": str(parsed.get("headline") or f"{macro['quadrant']} Macro Outlook").strip(),
        "regime_conviction": conv,
        "outlook_30_90d": str(parsed.get("outlook_30_90d") or "").strip(),
        "bull_case": str(parsed.get("bull_case") or "").strip(),
        "base_case": str(parsed.get("base_case") or "").strip(),
        "bear_case": str(parsed.get("bear_case") or "").strip(),
        "key_triggers_to_watch": _str_list(parsed.get("key_triggers_to_watch"), 5),
        "entry_exit_playbook": str(parsed.get("entry_exit_playbook") or "").strip(),
        "favored_themes": _str_list(parsed.get("favored_themes"), 5),
        "market_date_et": macro["market_date_et"],
        "quadrant": macro["quadrant"],
        "composite_score": macro["composite_score"],
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (key, json.dumps(result), actual_model, now_iso),
    )
    conn.commit()
    return result
