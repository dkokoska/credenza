from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    call_gemini_json,
    get_last_llm_model_used,
)

ACADEMY_TRACKS: List[str] = [
    "Financial Statements",
    "Valuation & Ratios",
    "Balance Sheet & Risk",
    "Alpha Scoring & Signals",
    "Technicals & Entries",
    "Position Sizing & Catalysts",
]

ACADEMY_LEVELS: List[str] = ["Foundations", "Alpha Mastery"]

SEED_ACADEMY_GUIDES: List[Dict[str, Any]] = [
    {
        "slug": "forward-pe-and-peg",
        "title": "Forward P/E vs. PEG: Pricing Growth Without Overpaying",
        "track": "Valuation & Ratios",
        "level": "Foundations",
        "difficulty": "Beginner",
        "read_minutes": 4,
        "summary": (
            "Forward P/E measures what you pay per dollar of next-12-month expected earnings; "
            "PEG divides that multiple by expected EPS growth so fast growers and mature compounders can be compared fairly."
        ),
        "formula": "Forward P/E = Price / Fwd EPS  |  PEG = Forward P/E / (Fwd EPS Growth %)",
        "healthy_range": "Forward P/E: 12x–24x  |  PEG < 1.5x (Deep GARP <= 1.1x)",
        "metric_keys": ["pe_fwd", "peg_fwd", "deep_garp"],
        "steps": [
            {"title": "Start with Forward P/E against sector peers", "detail": "Compare the stock's Forward P/E against both its 5-year history and industry median rather than an isolated market-wide multiple."},
            {"title": "Check whether growth earns the multiple (PEG)", "detail": "A 28x Forward P/E growing EPS at 25% gives a PEG of 1.12x — often cheaper than a stagnant 15x stock growing at 4% (PEG 3.75x)."},
            {"title": "Confirm earnings quality with cash flow", "detail": "Pair PEG with Price / Cash Flow to verify expected GAAP/non-GAAP EPS is turning into real operating cash."},
        ],
        "red_flags": [
            {"mistake": "Buying a sub-8x P/E without checking growth or cyclicals", "fix": "Verify revenue/EBITDA isn't rolling over and Debt/FCF isn't stressed — cyclicals look cheapest right before peak earnings collapse."},
            {"mistake": "Trusting PEG built on one-off rebound EPS", "fix": "Look at 3Y sales growth and multiple quarters of upward estimate revisions alongside forward EPS growth."},
        ],
        "keywords": ["pe_fwd", "peg_fwd", "garp", "valuation", "earnings"],
    },
    {
        "slug": "price-to-cash-flow",
        "title": "Price to Cash Flow & Free Cash Flow Conversion",
        "track": "Financial Statements",
        "level": "Foundations",
        "difficulty": "Beginner",
        "read_minutes": 4,
        "summary": (
            "Accounting net income can be smoothed with accruals and stock-based compensation adjustments, "
            "whereas operating and free cash flow track real cash hitting the bank after running the business."
        ),
        "formula": "P/CF = Market Cap / Operating Cash Flow  |  FCF = Operating CF - CapEx",
        "healthy_range": "P/CF < 18x  |  High-quality compounders convert >80% of net income to FCF",
        "metric_keys": ["price_to_cf", "market_cap"],
        "steps": [
            {"title": "Compare P/CF against Forward P/E", "detail": "When P/CF is much lower than P/E, heavy non-cash depreciation is muting accounting EPS while cash pours in."},
            {"title": "Watch capital intensity (CapEx)", "detail": "A low P/CF business still struggles to fund buybacks or debt paydown if mandatory maintenance CapEx consumes most of operating cash flow."},
            {"title": "Check share count trajectory", "detail": "True cash-flow compounders shrink share count or reinvest at high returns rather than diluting away cash flow via stock-based compensation."},
        ],
        "red_flags": [
            {"mistake": "P/CF far higher than Forward P/E", "fix": "Investigate rising receivables, inventory buildup, or aggressive non-GAAP adjustments inflating EPS over cash flow."},
            {"mistake": "Ignoring one-time working capital tailwinds", "fix": "Check multi-year cash flow trends so a single inventory drawdown isn't mistaken for durable FCF yield."},
        ],
        "keywords": ["cash flow", "fcf", "price_to_cf", "earnings quality"],
    },
    {
        "slug": "growth-quality-eps-rev-ebitda",
        "title": "Revenue, EBITDA & EPS Growth: Spotting Durable Operating Leverage",
        "track": "Financial Statements",
        "level": "Foundations",
        "difficulty": "Beginner",
        "read_minutes": 4,
        "summary": (
            "Healthy growth flows top-down: durable revenue growth feeds faster EBITDA expansion and even faster EPS compounding "
            "through operating leverage rather than temporary financial engineering."
        ),
        "formula": "Operating Leverage = EBITDA or EPS Growth % > Revenue Growth %",
        "healthy_range": "Revenue >= 8%  |  EBITDA >= 10%  |  EPS >= 12% Fwd",
        "metric_keys": ["eps_growth_fwd", "revenue_fwd", "ebitda_fwd"],
        "steps": [
            {"title": "Verify the top line first (Revenue Fwd)", "detail": "Revenue growth proves real customer demand and pricing power. Buybacks or cost cuts can lift EPS temporarily without expanding demand."},
            {"title": "Look for margin expansion in EBITDA Fwd", "detail": "When forward EBITDA growth outpaces revenue growth, fixed costs are scaling efficiently across incremental sales."},
            {"title": "Compare Consensus EPS Actual vs. Estimate", "detail": "Consistent modest beats paired with rising forward estimates indicate conservative management guidance and real business momentum."},
        ],
        "red_flags": [
            {"mistake": "25% EPS growth with 0%–2% flat revenue", "fix": "Check if cost cutting or debt-funded buybacks are masking stagnating product demand."},
            {"mistake": "Rapid revenue with falling EBITDA growth", "fix": "Customer acquisition costs or margin compression may be eating incremental profitability."},
        ],
        "keywords": ["revenue_fwd", "ebitda_fwd", "eps_growth_fwd", "margins"],
    },
    {
        "slug": "debt-to-fcf-balance-sheet",
        "title": "Debt / FCF, Cash Cushion & Balance Sheet Survival",
        "track": "Balance Sheet & Risk",
        "level": "Foundations",
        "difficulty": "Beginner",
        "read_minutes": 4,
        "summary": (
            "Balance sheets decide which companies compound through a recession and which are forced to dilute shareholders or halt dividends when credit tightens."
        ),
        "formula": "Debt / FCF = Total Debt / Annual Free Cash Flow",
        "healthy_range": "Debt / FCF <= 3.0x  |  LT Debt / Capital < 45%  |  Cash covers near-term maturities",
        "metric_keys": ["debt_to_fcf", "total_cash", "lt_debt_to_cap"],
        "steps": [
            {"title": "Count years of cash flow needed to erase debt", "detail": "Debt / FCF shows how many years of current free cash flow would completely pay off total debt. Under 2.5x–3.0x gives plenty of shock absorption."},
            {"title": "Measure Total Cash vs. Debt load", "detail": "Net cash positions (Total Cash > Total Debt) turn downturns into opportunities for bolt-on acquisitions and opportunistic buybacks."},
            {"title": "Inspect LT Debt / Capital alongside rate exposure", "detail": "Capital-intensive sectors naturally carry more leverage, so check whether LT Debt / Capital sits below peer norms and maturities are laddered."},
        ],
        "red_flags": [
            {"mistake": "Debt / FCF above 5x on a cyclical business", "fix": "Wait for deleveraging or insist on a wide margin of safety — earnings dips turn 5x into 10x+ fast."},
            {"mistake": "Negative FCF paired with rising LT Debt / Capital", "fix": "Avoid funding ongoing operations with debt or equity issuance unless turnaround catalysts are concrete."},
        ],
        "keywords": ["debt", "balance sheet", "cash", "credit", "leverage"],
    },
    {
        "slug": "dividends-yield-and-payout",
        "title": "Dividend Yield vs. 4Y Avg & Payout Sustainability",
        "track": "Balance Sheet & Risk",
        "level": "Foundations",
        "difficulty": "Beginner",
        "read_minutes": 3,
        "summary": (
            "A dividend yield well above its 4-year average can signal either an undervalued income grower or an impending dividend cut — Payout Ratio and FCF separate the two."
        ),
        "formula": "Yield Spread = Yield FWD - 4Y Avg Yield  |  Payout Ratio = Dividends / Earnings",
        "healthy_range": "Payout Ratio < 65% (non-REIT/utility)  |  >= 5+ yrs consecutive growth",
        "metric_keys": ["yield_fwd", "yield_4y_avg", "payout_ratio", "div_years_growth"],
        "steps": [
            {"title": "Check the 4-year average yield anchor", "detail": "For stable dividend growers, Yield FWD trading 15%+ above its 4Y average often marks historical valuation support — provided fundamentals hold."},
            {"title": "Stress-test the Payout Ratio", "detail": "A payout ratio under 60% leaves ample room to keep raising dividends through sluggish quarters."},
            {"title": "Respect multi-year dividend streaks", "detail": "10+ years of dividend growth signals management prioritizes capital return discipline across cycles."},
        ],
        "red_flags": [
            {"mistake": "Chasing an 8%+ yield simply for income", "fix": "Verify payout ratio isn't >85% and Debt/FCF isn't climbing; outsized yields often price in a coming cut."},
            {"mistake": "Ignoring dividend cuts in shrinking businesses", "fix": "Confirm EPS and FCF growth still cover the cash dividend comfortably."},
        ],
        "keywords": ["dividend", "yield", "payout", "income"],
    },
    {
        "slug": "reading-10k-10q-8k-form4",
        "title": "SEC Filings Decoded: 10-K, 10-Q, 8-K & Form 4 Insiders",
        "track": "Financial Statements",
        "level": "Foundations",
        "difficulty": "Intermediate",
        "read_minutes": 5,
        "summary": (
            "You do not need to read 200 pages of a 10-K cover to cover. Know exactly which sections hold risks, cash truth, material changes, and insider conviction."
        ),
        "formula": "10-K (Annual Audit) -> 10-Q (Quarterly Delta) -> 8-K (Material Shock) -> Form 4 (Insider Skin)",
        "healthy_range": "Cluster open-market insider buys (Form 4) with clean 8-K disclosures",
        "metric_keys": ["insider_pct", "sec_filings", "form4", "eps_actual"],
        "steps": [
            {"title": "In 10-K & 10-Q: jump to MD&A and Cash Flows first", "detail": "Management's Discussion & Analysis explains *why* gross margins and segment volumes moved, while the cash flow statement reveals CapEx and SBC."},
            {"title": "Scan 8-K Item numbers for what actually happened", "detail": "Items 2.02/7.01 are earnings/presentations; Item 5.02 is C-suite/CFO turnover; Item 1.01/2.06 flags major agreements or impairments."},
            {"title": "Filter Form 4 to open-market buys", "detail": "Planned 10b5-1 executive sales are routine compensation liquidity; unscheduled open-market cluster purchases carry genuine signal."},
        ],
        "red_flags": [
            {"mistake": "Treating routine tax-withholding/10b5-1 sales as bearish", "fix": "Focus on discretionary open-market buys or abrupt CFO departures (8-K Item 5.02)."},
            {"mistake": "Skipping footnote changes between 10-K and 10-Q", "fix": "Use Alpha's SEC Diff tool in Earnings & News to spot subtle language shifts on customer concentration or debt covenants."},
        ],
        "keywords": ["10-k", "10-q", "8-k", "form 4", "insiders", "sec"],
    },
    {
        "slug": "beta-volatility-and-short-interest",
        "title": "Beta, Short Interest & Crowd Positioning Risk",
        "track": "Balance Sheet & Risk",
        "level": "Foundations",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Understanding volatility (Beta) and bearish crowding (Short Interest) helps size positions calmly instead of getting shaken out on normal swings."
        ),
        "formula": "24M Beta = Stock Covariance vs. S&P 500 Variance  |  Short % = Shares Short / Float",
        "healthy_range": "Low-vol core: Beta 0.7–1.2, Short Interest < 5%  |  Squeeze watch: >= 8%–10%",
        "metric_keys": ["beta_24m", "short_interest", "bb_squeeze"],
        "steps": [
            {"title": "Use 24M Beta to calibrate position weight", "detail": "A 1.8x Beta stock moves roughly 80% more than SPY in risk-off tapes — size it smaller than a 0.85x Beta compounder."},
            {"title": "Check why Short Interest is elevated", "detail": "Moderate short interest (4%–8%) in a profitable grower breaking above resistance can fuel a Squeeze; 15%+ in a cash-burning business often reflects smart forensic shorts."},
            {"title": "Combine Insider Ownership with Short Interest", "detail": "High insider skin-in-the-game plus shrinking short interest strengthens the fundamental floor."},
        ],
        "red_flags": [
            {"mistake": "Running oversized positions in 2.0+ Beta names right before FOMC/earnings", "fix": "Trim or stagger tranches via Pre-Buy Pad when volatility clusters."},
            {"mistake": "Assuming high Short Interest guarantees a short squeeze", "fix": "Demand strong Health & Valuation scores before playing squeeze setups."},
        ],
        "keywords": ["beta", "short interest", "volatility", "squeeze"],
    },
    {
        "slug": "moats-and-value-traps",
        "title": "Economic Moats vs. Classic Value Traps",
        "track": "Valuation & Ratios",
        "level": "Foundations",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Not every cheap stock is a bargain. Learn how durable competitive advantages preserve margins while value traps erode capital at low P/E multiples."
        ),
        "formula": "Durable Moat = Pricing Power + High Switching Costs/Scale + Disciplined Capital Allocation",
        "healthy_range": "Rising multi-year revenue & stable/expanding margins alongside reasonable valuation",
        "metric_keys": ["market_cap", "durability_score", "cycle_risk_level"],
        "steps": [
            {"title": "Name the moat source explicitly", "detail": "Can you state in one sentence why competitors cannot steal their customers (network effect, switching cost, cost scale, intangible brand/IP)?"},
            {"title": "Cross-check Durability Score & Cycle Risk", "detail": "High cyclical sensitivity means earnings can plunge during macro slowdowns, making trailing low P/E multiples misleading."},
            {"title": "Insist on a catalyst or stabilizing technical trend", "detail": "Cheap stocks without improving fundamentals or price stabilization stay cheap far longer than expected."},
        ],
        "red_flags": [
            {"mistake": "Buying solely because price dropped 50% from its peak", "fix": "Verify estimates are stabilizing and the company isn't classified as a Falling Knife or High Cycle Risk without margin of safety."},
            {"mistake": "Mistaking temporary peak demand for a permanent moat", "fix": "Compare 3Y performance and normalize EBITDA margins across prior cycle troughs."},
        ],
        "keywords": ["moat", "value trap", "durability", "cycle risk"],
    },
    {
        "slug": "alpha-four-pillar-score",
        "title": "Decoding Alpha's 4-Pillar Score (Valuation, Growth, Health, Technicals)",
        "track": "Alpha Scoring & Signals",
        "level": "Alpha Mastery",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Alpha's composite 0–100 score balances four independent pillars so a hyped momentum name can't hide weak finances and a cheap value stock can't ignore structural decay."
        ),
        "formula": "Composite = WeightedBlend(Valuation, Growth, Financial Health, Technicals)",
        "healthy_range": "Strong Buy >= 75  |  Buy >= 65  |  Watch out if any single pillar < 35",
        "metric_keys": ["composite_score", "valuation_score", "growth_score", "health_score", "technical_score", "strong_buy"],
        "steps": [
            {"title": "Inspect pillar balance, not just the headline number", "detail": "A balanced 76/72/78/70 stock behaves very differently from a 95 Valuation / 25 Technicals falling knife."},
            {"title": "Track 7-Day Score Deltas", "detail": "Rising composite score deltas identify names gaining fundamental revisions or breaking technical bases before they top headlines."},
            {"title": "Adjust weights deliberately in Scoring Settings", "detail": "Alpha lets you tilt toward Valuation/Health in rocky macro regimes or Growth/Technicals in confirmed bull tapes."},
        ],
        "red_flags": [
            {"mistake": "Chasing a high Technical score with a <35 Health score", "fix": "Low Health scores expose you to dilution or earnings misses on any macro wobble."},
            {"mistake": "Treating 75+ Strong Buy as an automatic market-order trigger", "fix": "Pair high scores with RSI, 50-DMA proximity, and Pre-Buy target entry math."},
        ],
        "keywords": ["composite_score", "pillars", "buy score", "strong buy"],
    },
    {
        "slug": "relative-strength-and-leadership",
        "title": "Relative Strength (RS vs. SPY) & Tight Squeeze Setups",
        "track": "Alpha Scoring & Signals",
        "level": "Alpha Mastery",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "True institutional leaders outperform the S&P 500 during consolidations (RS) while coiling into narrow Bollinger volatility (Squeeze) prior to expansion."
        ),
        "formula": "3M Relative Strength = Stock 3M Return - SPY 3M Return",
        "healthy_range": "RS Leader > +5% vs. SPY over 3M  |  BB Squeeze active inside healthy uptrend",
        "metric_keys": ["rs_vs_spy_3m", "perf_3m", "bb_squeeze", "rs"],
        "steps": [
            {"title": "Check whether outperformance happens quietly or after a blow-off", "detail": "Best RS leaders hold above their 20/50-DMA while SPY chops sideways, building constructive bases."},
            {"title": "Combine Squeeze + Fundamental Score", "detail": "A Bollinger Squeeze merely signals coiled energy (low volatility). Positive RS + Strong Buy fundamentals bias the breakout upward."},
            {"title": "Wait for volume confirmation on breakout", "detail": "Real institutional accumulation shows up powerfully when volume exceeds 1.5x average volume as price clears resistance."},
        ],
        "red_flags": [
            {"mistake": "Buying an extended stock +25% above its 50-DMA just because RS is high", "fix": "Look for constructive pullbacks toward the 20/50-DMA or stage limits in Pre-Buy Pad."},
            {"mistake": "Playing a Bollinger Squeeze on a downtrending name below its 200-DMA", "fix": "Volatility squeezes below broken moving averages can break down sharply too."},
        ],
        "keywords": ["relative strength", "rs", "squeeze", "bollinger", "momentum"],
    },
    {
        "slug": "rsi-macd-and-moving-averages",
        "title": "RSI-14, MACD & Moving Average Stack for Cleaner Timing",
        "track": "Technicals & Entries",
        "level": "Alpha Mastery",
        "difficulty": "Beginner",
        "read_minutes": 4,
        "summary": (
            "Fundamentals tell you *what* to buy; moving averages, RSI, and MACD help keep you from buying at short-term exhaustion or catching falling knives."
        ),
        "formula": "Trend Stack = Price > SMA-50 > SMA-200  |  RSI 40–65 Constructive",
        "healthy_range": "RSI 35–65 in an uptrend  |  Overbought > 72  |  Oversold < 32",
        "metric_keys": ["rsi_14", "sma_20", "sma_50", "sma_200", "macd"],
        "steps": [
            {"title": "Check the SMA-50 and SMA-200 posture first", "detail": "Uptrends where Price > SMA-50 > SMA-200 offer tailwinds. Below a declining 200-DMA, rallies often stall at resistance."},
            {"title": "Use RSI-14 to spot pullbacks vs. FOMO", "detail": "When a Strong Buy leader dips to RSI 38–48 near support, risk/reward beats chasing it at RSI 76."},
            {"title": "Confirm turn via MACD histogram", "detail": "Wait for negative MACD histogram bars to shrink and curl upward before committing aggressive capital."},
        ],
        "red_flags": [
            {"mistake": "Buying RSI < 30 blindly without checking trend", "fix": "Cheap RSI on a broken stock can stay oversold for weeks; pair with Entry Guard stabilization."},
            {"mistake": "Ignoring distance to SMA-200", "fix": "Extended rallies 35%+ above the 200-DMA frequently mean-revert suddenly."},
        ],
        "keywords": ["rsi", "macd", "sma", "moving average", "timing"],
    },
    {
        "slug": "support-resistance-and-pullbacks",
        "title": "Support/Resistance Levels & Anti-Knife Entry Guard",
        "track": "Technicals & Entries",
        "level": "Alpha Mastery",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Good entries sit close to proven demand shelves (Support) so your invalidation stop is tight and upside to the next ceiling (Resistance / Base Target) is asymmetric."
        ),
        "formula": "Asymmetry R/R = (Target Upside - Entry) / (Entry - Stop Loss)",
        "healthy_range": "Target >= 2.0:1 Reward/Risk  |  Entry within 2%–5% of strong support",
        "metric_keys": ["bargain_score", "model_asymmetry_rr", "model_base_target"],
        "steps": [
            {"title": "Anchor entries near multi-touch Support", "detail": "Prefer horizontal shelves backed by prior volume nodes and the 50-DMA or 200-DMA."},
            {"title": "Respect Alpha's Falling Knife vs. Stabilized guard", "detail": "Falling Knife means price is breaking moving averages with accelerating downside; Stabilized means higher lows and narrowing ranges."},
            {"title": "Define the stop loss *before* buying", "detail": "If you cannot point to a price level where the thesis is technically broken, your risk is undefined."},
        ],
        "red_flags": [
            {"mistake": "Setting stops right at obvious round numbers", "fix": "Give volatile names a slight buffer beneath actual support structure (1%–2% past the shelf)."},
            {"mistake": "Buying directly underneath heavy overhead Resistance", "fix": "Either wait for a pullback to support or wait for a decisive high-volume breakout above resistance."},
        ],
        "keywords": ["support", "resistance", "bargain", "falling knife", "entry"],
    },
    {
        "slug": "prebuy-risk-reward-and-sizing",
        "title": "Pre-Buy Plan, Staged Tranches & Position Sizing Discipline",
        "track": "Position Sizing & Catalysts",
        "level": "Alpha Mastery",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Even great stock picks lose money with sloppy sizing. Alpha's Pre-Buy workflow enforces target entry, stop loss, price target, and staged tranches before a dollar goes in."
        ),
        "formula": "Max Dollar Risk = Account Value × Risk % (e.g. 0.5%–1.0%)  ->  Shares = Max Risk / (Entry - Stop)",
        "healthy_range": "Target R/R >= 2.0x  |  Tranche 1 (50%) -> Tranche 2 (50%) on confirmation",
        "metric_keys": ["prebuy", "weight_pct", "model_bear_target", "model_bull_target"],
        "steps": [
            {"title": "Write Entry, Stop & Target while emotions are zero", "detail": "Stage the ticker in Pre-Buy Pad away from intraday noise so market opens only execute pre-vetted plans."},
            {"title": "Split high-conviction buys into 2 tranches", "detail": "Take half a position near support or initial stabilization, and add the second half only if price proves the thesis."},
            {"title": "Check portfolio correlation & sector weight", "detail": "Five semiconductor names don't make a diversified 5-stock portfolio — inspect Sector Exposure before promoting."},
        ],
        "red_flags": [
            {"mistake": "Moving stops lower after the trade turns red", "fix": "If the stop triggers, honor the plan and re-evaluate cleanly rather than turning a swing entry into an unplanned bag-hold."},
            {"mistake": "Uniformly allocating 10% to both low-Beta utility and 2.2 Beta small cap", "fix": "Scale dollar size inversely with volatility."},
        ],
        "keywords": ["prebuy", "position sizing", "risk reward", "tranches", "stop loss"],
    },
    {
        "slug": "earnings-surprises-and-revisions",
        "title": "Earnings Surprises, Estimate Revisions & Catalyst Windows",
        "track": "Position Sizing & Catalysts",
        "level": "Alpha Mastery",
        "difficulty": "Intermediate",
        "read_minutes": 4,
        "summary": (
            "Post-earnings drift rewards companies whose forward consensus estimates climb *after* results — not companies that beat backward estimates while guiding down."
        ),
        "formula": "EPS Surprise % = (Actual - Estimate) / |Estimate|",
        "healthy_range": "Positive beat + raised forward EPS/Revenue revisions + >= 14 days buffer before binary event",
        "metric_keys": ["eps_actual", "eps_estimate", "next_earnings_date"],
        "steps": [
            {"title": "Check how close the next earnings date is", "detail": "Within 10–14 days of reporting, gap risk dominates technical levels; verify whether you want binary earnings exposure."},
            {"title": "Read forward guidance over backward beats", "detail": "Markets look 6–12 months ahead: a tiny beat with raised full-year revenue/EPS guidance beats a large beat with soft outlook."},
            {"title": "Review Earnings Call Tone via Alpha's Transcript Tool", "detail": "Watch whether CFO/CEO tone on demand visibility and margins matches headline press release spin."},
        ],
        "red_flags": [
            {"mistake": "Buying full-size 2 days before earnings hoping for a pop", "fix": "Wait until after earnings to let post-earnings drift establish trend, or use a tiny starter tranche."},
            {"mistake": "Focusing solely on EPS beats fueled by tax rate changes", "fix": "Check top-line revenue beat and gross margin guidance."},
        ],
        "keywords": ["earnings", "eps", "catalysts", "guidance", "revisions"],
    },
]


def _slugify(text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return clean[:72] or "custom-guide"


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    try:
        parsed = json.loads(str(raw or ""))
        return parsed
    except Exception:
        return default


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS alpha_academy_guides (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            track TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT 'Foundations',
            difficulty TEXT NOT NULL DEFAULT 'Beginner',
            read_minutes INTEGER NOT NULL DEFAULT 4,
            summary TEXT NOT NULL DEFAULT '',
            formula TEXT NOT NULL DEFAULT '',
            healthy_range TEXT NOT NULL DEFAULT '',
            metric_keys_json TEXT NOT NULL DEFAULT '[]',
            steps_json TEXT NOT NULL DEFAULT '[]',
            red_flags_json TEXT NOT NULL DEFAULT '[]',
            keywords_json TEXT NOT NULL DEFAULT '[]',
            favorite INTEGER NOT NULL DEFAULT 0,
            is_builtin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS alpha_academy_walkthrough_cache (
            symbol TEXT PRIMARY KEY,
            walkthrough_json TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            generated_at TEXT NOT NULL
        );
        """
    )


def ensure_academy_guides_seeded(conn: sqlite3.Connection) -> None:
    _ensure_tables(conn)
    existing = {
        str(r["slug"])
        for r in conn.execute("SELECT slug FROM alpha_academy_guides").fetchall()
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    inserted = False
    for g in SEED_ACADEMY_GUIDES:
        if g["slug"] in existing:
            continue
        conn.execute(
            """
            INSERT INTO alpha_academy_guides (
                slug, title, track, level, difficulty, read_minutes, summary,
                formula, healthy_range, metric_keys_json, steps_json,
                red_flags_json, keywords_json, favorite, is_builtin,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
            """,
            (
                g["slug"],
                g["title"],
                g["track"],
                g["level"],
                g["difficulty"],
                int(g["read_minutes"]),
                g["summary"],
                g["formula"],
                g["healthy_range"],
                json.dumps(g.get("metric_keys") or []),
                json.dumps(g.get("steps") or []),
                json.dumps(g.get("red_flags") or []),
                json.dumps(g.get("keywords") or []),
                now_iso,
                now_iso,
            ),
        )
        inserted = True
    if inserted:
        conn.commit()


def _row_to_guide(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "slug": str(row["slug"]),
        "title": str(row["title"]),
        "track": str(row["track"]),
        "level": str(row["level"]),
        "difficulty": str(row["difficulty"]),
        "read_minutes": int(row["read_minutes"] or 4),
        "summary": str(row["summary"] or ""),
        "formula": str(row["formula"] or ""),
        "healthy_range": str(row["healthy_range"] or ""),
        "metric_keys": _safe_json_loads(row["metric_keys_json"], []),
        "steps": _safe_json_loads(row["steps_json"], []),
        "red_flags": _safe_json_loads(row["red_flags_json"], []),
        "keywords": _safe_json_loads(row["keywords_json"], []),
        "favorite": bool(row["favorite"]),
        "is_builtin": bool(row["is_builtin"]),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def list_academy_guides(
    conn: sqlite3.Connection,
    *,
    track: Optional[str] = None,
    level: Optional[str] = None,
    q: Optional[str] = None,
    metric_key: Optional[str] = None,
    favorite_only: bool = False,
) -> List[Dict[str, Any]]:
    ensure_academy_guides_seeded(conn)
    rows = conn.execute(
        """
        SELECT *
        FROM alpha_academy_guides
        ORDER BY favorite DESC, is_builtin DESC, id ASC
        """
    ).fetchall()

    clean_track = (track or "").strip().lower()
    clean_level = (level or "").strip().lower()
    clean_q = (q or "").strip().lower()
    clean_metric = (metric_key or "").strip().lower()

    out: List[Dict[str, Any]] = []
    for row in rows:
        item = _row_to_guide(row)
        if favorite_only and not item["favorite"]:
            continue
        if clean_track and clean_track != "all" and item["track"].lower() != clean_track:
            continue
        if clean_level and clean_level != "all" and item["level"].lower() != clean_level:
            continue
        if clean_metric:
            mkeys = [str(k).lower() for k in item.get("metric_keys") or []]
            if clean_metric != item["slug"].lower() and clean_metric not in mkeys:
                continue
        if clean_q:
            haystack = " ".join(
                [
                    item["title"],
                    item["track"],
                    item["level"],
                    item["summary"],
                    item["formula"],
                    " ".join(str(k) for k in item.get("keywords") or []),
                    " ".join(str(k) for k in item.get("metric_keys") or []),
                ]
            ).lower()
            if clean_q not in haystack:
                continue
        out.append(item)
    return out


def update_academy_guide(
    conn: sqlite3.Connection,
    guide_id: int,
    *,
    favorite: Optional[bool] = None,
    title: Optional[str] = None,
    summary: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_academy_guides_seeded(conn)
    row = conn.execute("SELECT * FROM alpha_academy_guides WHERE id = ?", (int(guide_id),)).fetchone()
    if row is None:
        raise KeyError("Guide not found.")
    updates: List[str] = []
    params: List[Any] = []
    if favorite is not None:
        updates.append("favorite = ?")
        params.append(1 if favorite else 0)
    if title is not None and title.strip():
        updates.append("title = ?")
        params.append(title.strip()[:140])
    if summary is not None and summary.strip():
        updates.append("summary = ?")
        params.append(summary.strip()[:1000])
    if updates:
        updates.append("updated_at = ?")
        params.append(datetime.now(timezone.utc).isoformat())
        params.append(int(guide_id))
        conn.execute(
            f"UPDATE alpha_academy_guides SET {', '.join(updates)} WHERE id = ?",
            params,
        )
        conn.commit()
    updated = conn.execute("SELECT * FROM alpha_academy_guides WHERE id = ?", (int(guide_id),)).fetchone()
    return _row_to_guide(updated)


def delete_academy_guide(conn: sqlite3.Connection, guide_id: int) -> bool:
    ensure_academy_guides_seeded(conn)
    row = conn.execute("SELECT is_builtin FROM alpha_academy_guides WHERE id = ?", (int(guide_id),)).fetchone()
    if row is None:
        return False
    if bool(row["is_builtin"]):
        raise ValueError("Built-in Academy guides cannot be deleted.")
    conn.execute("DELETE FROM alpha_academy_guides WHERE id = ?", (int(guide_id),))
    conn.commit()
    return True


def get_academy_reference_data() -> Dict[str, Any]:
    return {
        "tracks": ACADEMY_TRACKS,
        "levels": ACADEMY_LEVELS,
        "ratio_benchmarks": [
            {
                "metric": "Forward P/E",
                "formula": "Price / Consensus Fwd EPS",
                "healthy": "12x – 24x (compare to sector)",
                "caution": ">35x without 25%+ growth, or <8x cyclical peak",
                "guide_slug": "forward-pe-and-peg",
            },
            {
                "metric": "Forward PEG",
                "formula": "Forward P/E / Fwd EPS Growth %",
                "healthy": "<= 1.5x (Deep GARP <= 1.1x)",
                "caution": "> 2.2x unless ultra-durable compounder",
                "guide_slug": "forward-pe-and-peg",
            },
            {
                "metric": "Price / Cash Flow",
                "formula": "Market Cap / Operating Cash Flow",
                "healthy": "<= 18x and close to Forward P/E",
                "caution": "Far above P/E (weak cash conversion)",
                "guide_slug": "price-to-cash-flow",
            },
            {
                "metric": "Debt / FCF",
                "formula": "Total Debt / Annual Free Cash Flow",
                "healthy": "<= 3.0x (Net Cash best)",
                "caution": "> 4.5x or negative FCF",
                "guide_slug": "debt-to-fcf-balance-sheet",
            },
            {
                "metric": "LT Debt / Capital",
                "formula": "Long-Term Debt / Total Capital %",
                "healthy": "< 45% (varies for utilities/REITs)",
                "caution": "> 65% with tight interest coverage",
                "guide_slug": "debt-to-fcf-balance-sheet",
            },
            {
                "metric": "Payout Ratio",
                "formula": "Annual Dividend / EPS",
                "healthy": "< 60%–65% with 5+ yr growth streak",
                "caution": "> 85% risk of flat or cut payout",
                "guide_slug": "dividends-yield-and-payout",
            },
            {
                "metric": "RSI (14-Day)",
                "formula": "Momentum oscillator (0–100)",
                "healthy": "40 – 65 constructive uptrend / pullback",
                "caution": "> 72 stretched / < 30 falling knife risk",
                "guide_slug": "rsi-macd-and-moving-averages",
            },
            {
                "metric": "3M RS vs. SPY",
                "formula": "Stock 3M Return - SPY 3M Return",
                "healthy": "> +3% outperforming market",
                "caution": "< -10% chronic institutional distribution",
                "guide_slug": "relative-strength-and-leadership",
            },
        ],
        "sec_forms": [
            {
                "form": "10-K",
                "cadence": "Annual",
                "what_it_is": "Full audited annual report (business model, Item 1A Risk Factors, MD&A, 3 full statements, footnotes).",
                "where_to_look": "Check Cash Flow Statement, Stock-Based Comp, customer concentration, and debt maturities.",
                "guide_slug": "reading-10k-10q-8k-form4",
            },
            {
                "form": "10-Q",
                "cadence": "Quarterly",
                "what_it_is": "Unaudited quarterly update tracking sequential margin trends, guidance commentary, and balance sheet shifts.",
                "where_to_look": "Compare MD&A wording against prior quarter for early inventory or margin softening.",
                "guide_slug": "reading-10k-10q-8k-form4",
            },
            {
                "form": "8-K",
                "cadence": "Event-driven (within 4 days)",
                "what_it_is": "Material unscheduled events: earnings releases (2.02), C-suite exits (5.02), M&A/contracts (1.01), debt (2.03).",
                "where_to_look": "Read Item 5.02 (unexpected CFO departures) and Item 4.02 (non-reliance on prior financials) closely.",
                "guide_slug": "reading-10k-10q-8k-form4",
            },
            {
                "form": "Form 4",
                "cadence": "Within 2 business days",
                "what_it_is": "Insider buys, option exercises, and sales by officers, directors, and 10%+ owners.",
                "where_to_look": "Prioritize unscheduled open-market Purchase codes ('P') over automatic 10b5-1 executive sales.",
                "guide_slug": "reading-10k-10q-8k-form4",
            },
        ],
        "alpha_signals": [
            {
                "name": "Strong Buy (>= 75)",
                "meaning": "Top-tier 4-pillar score combining attractive Valuation/GARP, Growth, Balance Sheet Health, and constructive Technicals.",
                "how_to_use": "Cross-check Entry Guard & 50-DMA proximity, then stage in Pre-Buy Pad rather than chasing spikes.",
                "guide_slug": "alpha-four-pillar-score",
            },
            {
                "name": "Deep GARP",
                "meaning": "Growth At a Reasonable Price — profitable growth stocks trading around PEG <= 1.1x with solid forward EPS visibility.",
                "how_to_use": "Verify Cash Flow & Debt/FCF confirm earnings aren't low-quality accounting beats.",
                "guide_slug": "forward-pe-and-peg",
            },
            {
                "name": "BB Squeeze",
                "meaning": "Bollinger Band volatility compression: price has coiled tightly and is primed for a directional range expansion.",
                "how_to_use": "Best when aligned above SMA-50 with positive RS vs. SPY; wait for breakout volume.",
                "guide_slug": "relative-strength-and-leadership",
            },
            {
                "name": "RS Leader",
                "meaning": "Relative Strength vs. SPY over 3 months shows buyers defending the stock better than the broader index.",
                "how_to_use": "Look for controlled pullbacks to the 20/50-DMA rather than buying +25% vertical extensions.",
                "guide_slug": "relative-strength-and-leadership",
            },
            {
                "name": "Pre-Buy Stages & Tranches",
                "meaning": "Written entry price, stop loss, price target (R/R >= 2.0x), and staged fills before capital is deployed.",
                "how_to_use": "Start with 1st tranche at support/stabilization; commit 2nd tranche only on confirmation.",
                "guide_slug": "prebuy-risk-reward-and-sizing",
            },
        ],
    }


def _fmt_num(val: Any, suffix: str = "", digits: int = 2) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.{digits}f}{suffix}"
    except Exception:
        return "—"


def _fmt_pct(val: Any, digits: int = 1) -> str:
    if val is None:
        return "—"
    try:
        n = float(val)
        pct = n * 100.0 if abs(n) <= 2.0 else n
        return f"{pct:+.{digits}f}%" if pct != 0 else "0.0%"
    except Exception:
        return "—"


def _as_pct_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        n = float(val)
        return n * 100.0 if abs(n) <= 2.0 else n
    except Exception:
        return None


def _fmt_cap(val: Any) -> str:
    if val is None:
        return "—"
    try:
        n = float(val)
    except Exception:
        return "—"
    if n >= 1e12:
        return f"${n / 1e12:.2f}T"
    if n >= 1e9:
        return f"${n / 1e9:.1f}B"
    if n >= 1e6:
        return f"${n / 1e6:.0f}M"
    return f"${n:,.0f}"


def build_live_ticker_lab(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    ensure_academy_guides_seeded(conn)
    clean_sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE UPPER(symbol) = ? LIMIT 1", (clean_sym,)).fetchone()
    if row is None:
        raise KeyError(f"Symbol '{clean_sym}' is not tracked in Alpha.")

    holding = conn.execute(
        "SELECT shares, avg_cost FROM portfolio_holdings WHERE UPPER(symbol) = ? LIMIT 1",
        (clean_sym,),
    ).fetchone()
    prebuy = conn.execute(
        "SELECT stage, target_entry, stop_loss, price_target FROM prebuy_items WHERE UPPER(symbol) = ? LIMIT 1",
        (clean_sym,),
    ).fetchone()

    pe = row["pe_fwd"]
    peg = row["peg_fwd"]
    pcf = row["price_to_cf"]
    eps_gr = _as_pct_num(row["eps_growth_fwd"])
    rev_gr = _as_pct_num(row["revenue_fwd"])
    ebitda_gr = _as_pct_num(row["ebitda_fwd"])
    debt_fcf = row["debt_to_fcf"]
    lt_debt = _as_pct_num(row["lt_debt_to_cap"])
    beta = row["beta_24m"]
    short_pct = _as_pct_num(row["short_interest"])
    div_yld = _as_pct_num(row["yield_fwd"])
    payout = _as_pct_num(row["payout_ratio"])
    rsi = row["rsi_14"]
    price = row["price"]
    sma50 = row["sma_50"]
    sma200 = row["sma_200"]
    rs_3m = _as_pct_num(row["rs_vs_spy_3m"])
    comp = row["composite_score"]

    green_lights: List[str] = []
    watch_outs: List[str] = []

    def _pe_eval():
        if pe is None:
            return "missing", "Forward P/E estimate unavailable."
        v = float(pe)
        if v <= 0:
            watch_outs.append("Negative or zero forward earnings — requires cash-flow / turnaround scrutiny.")
            return "caution", "Negative forward earnings; classic P/E cannot support valuation."
        if v <= 20:
            green_lights.append(f"Reasonable Forward P/E ({v:.1f}x) limits multiple-compression downside.")
            return "strong", f"Reasonable {v:.1f}x multiple relative to historical market norms."
        if v <= 30:
            return "neutral", f"Moderate-to-growth {v:.1f}x multiple — check PEG to confirm growth justifies it."
        watch_outs.append(f"Elevated Forward P/E ({v:.1f}x) assumes sustained execution.")
        return "caution", f"Rich {v:.1f}x multiple; leaves less room if growth slows."

    def _peg_eval():
        if peg is None:
            return "missing", "PEG ratio unavailable."
        v = float(peg)
        if v <= 1.25:
            green_lights.append(f"Attractive GARP valuation (PEG {v:.2f}x <= 1.25x).")
            return "strong", f"PEG {v:.2f}x indicates strong expected earnings growth per unit of P/E."
        if v <= 2.0:
            return "neutral", f"Fair growth-adjusted valuation (PEG {v:.2f}x)."
        watch_outs.append(f"High PEG ({v:.2f}x) — price embeds high growth relative to consensus EPS.")
        return "caution", f"PEG {v:.2f}x is stretched; verify durability and margins."

    def _pcf_eval():
        if pcf is None:
            return "missing", "Price / Cash Flow unavailable."
        v = float(pcf)
        if v <= 16:
            green_lights.append(f"Healthy cash generation (P/CF {v:.1f}x).")
            return "strong", f"Strong operating cash yield at {v:.1f}x cash flow."
        if v <= 26:
            return "neutral", f"Balanced {v:.1f}x Price / Cash Flow."
        watch_outs.append(f"Expensive cash multiple (P/CF {v:.1f}x) — watch CapEx & cash conversion.")
        return "caution", f"High {v:.1f}x cash flow multiple; confirm durable FCF growth."

    def _growth_eval(val: Optional[float], label: str, hi: float = 12.0):
        if val is None:
            return "missing", f"{label} estimate unavailable."
        if val >= hi:
            green_lights.append(f"Solid {label} forecast ({val:+.1f}%).")
            return "strong", f"Healthy {val:+.1f}% forward {label.lower()} rate."
        if val >= 2.0:
            return "neutral", f"Steady {val:+.1f}% forward {label.lower()}."
        watch_outs.append(f"Sluggish {label} ({val:+.1f}%) limits organic compounding.")
        return "caution", f"Slow or shrinking ({val:+.1f}%) forward {label.lower()}."

    def _debt_eval():
        if debt_fcf is None:
            return "missing", "Debt / FCF unavailable."
        v = float(debt_fcf)
        if v < 0:
            watch_outs.append("Negative FCF makes debt service dependent on cash reserves or credit markets.")
            return "caution", "Negative free cash flow relative to debt."
        if v <= 2.5:
            green_lights.append(f"Fortress balance sheet flexibility (Debt / FCF {v:.2f}x).")
            return "strong", f"Can retire all debt in ~{v:.1f} years of FCF."
        if v <= 4.0:
            return "neutral", f"Manageable leverage ({v:.2f}x FCF) — monitor maturity schedule."
        watch_outs.append(f"Heavy Debt / FCF ({v:.2f}x) heightens downturn risk.")
        return "caution", f"Heavy debt load ({v:.2f}x FCF); verify interest coverage."

    def _rsi_eval():
        if rsi is None:
            return "missing", "RSI-14 unavailable."
        v = float(rsi)
        if 38 <= v <= 64:
            green_lights.append(f"Constructive RSI ({v:.1f}) — neither euphoric nor broken.")
            return "strong", f"RSI {v:.1f} sits in a healthy accumulation window."
        if v > 70:
            watch_outs.append(f"Short-term overbought RSI ({v:.1f}) — avoid chasing without pullback.")
            return "caution", f"RSI {v:.1f} indicates stretched short-term momentum."
        return "neutral", f"RSI {v:.1f} signals oversold/soft tape; check Entry Guard stabilization."

    def _trend_eval():
        if price is None or sma50 is None or sma200 is None:
            return "missing", "Moving averages unavailable."
        p, m50, m200 = float(price), float(sma50), float(sma200)
        if p > m50 and m50 > m200:
            green_lights.append("Clean bullish trend stack (Price > SMA-50 > SMA-200).")
            return "strong", "Healthy bullish alignment above both 50-DMA and 200-DMA."
        if p < m200:
            watch_outs.append("Trading below 200-DMA — upside rallies may face overhead supply.")
            return "caution", "Below 200-DMA long-term trend average."
        return "neutral", "Mixed/consolidating trend between 50-DMA and 200-DMA."

    pe_v, pe_msg = _pe_eval()
    peg_v, peg_msg = _peg_eval()
    pcf_v, pcf_msg = _pcf_eval()
    eps_v, eps_msg = _growth_eval(eps_gr, "EPS Growth", 12.0)
    rev_v, rev_msg = _growth_eval(rev_gr, "Revenue Growth", 8.0)
    ebit_v, ebit_msg = _growth_eval(ebitda_gr, "EBITDA Growth", 10.0)
    debt_v, debt_msg = _debt_eval()
    rsi_v, rsi_msg = _rsi_eval()
    trend_v, trend_msg = _trend_eval()

    score_v = "strong" if (comp is not None and float(comp) >= 75) else ("neutral" if (comp is not None and float(comp) >= 58) else ("missing" if comp is None else "caution"))
    score_msg = (
        f"Composite {float(comp):.1f}/100 ({row['signal_tier'] or 'Tracked'})"
        if comp is not None
        else "Run full rescore to compute 4-pillar score."
    )

    sections = [
        {
            "id": "valuation",
            "title": "Valuation & Price Check",
            "items": [
                {"key": "pe_fwd", "label": "Forward P/E", "display_value": _fmt_num(pe, "x"), "verdict": pe_v, "explanation": pe_msg, "guide_slug": "forward-pe-and-peg"},
                {"key": "peg_fwd", "label": "PEG Forward", "display_value": _fmt_num(peg, "x"), "verdict": peg_v, "explanation": peg_msg, "guide_slug": "forward-pe-and-peg"},
                {"key": "price_to_cf", "label": "Price / Cash Flow", "display_value": _fmt_num(pcf, "x"), "verdict": pcf_v, "explanation": pcf_msg, "guide_slug": "price-to-cash-flow"},
            ],
        },
        {
            "id": "growth",
            "title": "Growth & Operating Leverage",
            "items": [
                {"key": "revenue_fwd", "label": "Revenue Growth (FWD)", "display_value": _fmt_pct(row["revenue_fwd"]), "verdict": rev_v, "explanation": rev_msg, "guide_slug": "growth-quality-eps-rev-ebitda"},
                {"key": "ebitda_fwd", "label": "EBITDA Growth (FWD)", "display_value": _fmt_pct(row["ebitda_fwd"]), "verdict": ebit_v, "explanation": ebit_msg, "guide_slug": "growth-quality-eps-rev-ebitda"},
                {"key": "eps_growth_fwd", "label": "EPS Growth (FWD)", "display_value": _fmt_pct(row["eps_growth_fwd"]), "verdict": eps_v, "explanation": eps_msg, "guide_slug": "growth-quality-eps-rev-ebitda"},
            ],
        },
        {
            "id": "balance_sheet",
            "title": "Balance Sheet & Income Safety",
            "items": [
                {"key": "debt_to_fcf", "label": "Debt / FCF", "display_value": _fmt_num(debt_fcf, "x"), "verdict": debt_v, "explanation": debt_msg, "guide_slug": "debt-to-fcf-balance-sheet"},
                {"key": "lt_debt_to_cap", "label": "LT Debt / Capital", "display_value": _fmt_pct(row["lt_debt_to_cap"]), "verdict": "caution" if (lt_debt is not None and lt_debt > 65) else ("missing" if lt_debt is None else "neutral"), "explanation": "Measures long-term debt relative to total invested capital.", "guide_slug": "debt-to-fcf-balance-sheet"},
                {"key": "yield_fwd", "label": "Div Yield (FWD)", "display_value": _fmt_pct(row["yield_fwd"]) if div_yld else "—", "verdict": "caution" if (payout is not None and payout > 85) else ("neutral" if div_yld else "missing"), "explanation": f"Payout ratio {_fmt_pct(row['payout_ratio'])}; check coverage before relying on yield.", "guide_slug": "dividends-yield-and-payout"},
            ],
        },
        {
            "id": "technicals_and_score",
            "title": "Alpha Pillars & Entry Timing",
            "items": [
                {"key": "composite_score", "label": "Alpha Buy Score", "display_value": f"{float(comp):.1f}" if comp is not None else "—", "verdict": score_v, "explanation": score_msg, "guide_slug": "alpha-four-pillar-score"},
                {"key": "rsi_14", "label": "RSI (14-Day)", "display_value": _fmt_num(rsi, "", 1), "verdict": rsi_v, "explanation": rsi_msg, "guide_slug": "rsi-macd-and-moving-averages"},
                {"key": "sma_50", "label": "SMA-50 / SMA-200 Stack", "display_value": f"{_fmt_num(sma50, '', 2)} / {_fmt_num(sma200, '', 2)}", "verdict": trend_v, "explanation": trend_msg, "guide_slug": "rsi-macd-and-moving-averages"},
            ],
        },
    ]

    if short_pct is not None and short_pct >= 10.0:
        watch_outs.append(f"Elevated short interest ({short_pct:.1f}%) — check whether crowded shorts see fundamental weakness.")
    if beta is not None and float(beta) >= 1.65:
        watch_outs.append(f"High 24M Beta ({float(beta):.2f}) — scale position size conservatively.")
    if rs_3m is not None and rs_3m >= 5.0:
        green_lights.append(f"Outperforming SPY by {rs_3m:+.1f}% over 3 months (RS Leadership).")

    cached_wt = None
    wt_row = conn.execute(
        "SELECT walkthrough_json, model, generated_at FROM alpha_academy_walkthrough_cache WHERE symbol = ?",
        (clean_sym,),
    ).fetchone()
    if wt_row and wt_row["walkthrough_json"]:
        parsed_wt = _safe_json_loads(wt_row["walkthrough_json"], None)
        if isinstance(parsed_wt, dict):
            cached_wt = {
                **parsed_wt,
                "model": str(wt_row["model"] or ""),
                "generated_at": str(wt_row["generated_at"] or ""),
                "cached": True,
            }

    return {
        "symbol": clean_sym,
        "name": str(row["name"] or clean_sym),
        "sector": str(row["sector"] or ""),
        "price": row["price"],
        "change_pct": row["change_pct"],
        "market_cap": _fmt_cap(row["market_cap"]),
        "composite_score": row["composite_score"],
        "signal_tier": str(row["signal_tier"] or ""),
        "pillars": {
            "valuation": row["valuation_score"],
            "growth": row["growth_score"],
            "health": row["health_score"],
            "technical": row["technical_score"],
        },
        "held_shares": float(holding["shares"]) if holding and holding["shares"] is not None else 0.0,
        "prebuy_stage": str(prebuy["stage"]) if prebuy and prebuy["stage"] else None,
        "sections": sections,
        "green_lights": green_lights[:5],
        "watch_outs": watch_outs[:5],
        "walkthrough": cached_wt,
    }


def generate_academy_guide(
    conn: sqlite3.Connection,
    *,
    topic: str,
    track: Optional[str] = None,
    level: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_academy_guides_seeded(conn)
    clean_topic = (topic or "").strip()
    if len(clean_topic) < 3:
        raise ValueError("Topic must be at least 3 characters.")

    chosen_track = track if track in ACADEMY_TRACKS else ACADEMY_TRACKS[1]
    chosen_level = level if level in ACADEMY_LEVELS else "Foundations"

    api_key = _require_gemini_key(conn)
    prompt = (
        "You are a clear, grounded equity research mentor writing an educational playbook for a self-directed stock investor.\n"
        f"Write a practical guide on: {clean_topic}\n"
        f"Track: {chosen_track} | Level: {chosen_level}\n"
        "Focus on how to read financial metrics, distinguish real quality from traps, and act with risk discipline.\n"
        "Respond strictly with JSON:\n"
        '{"title": "<concise 6-10 word guide title>", '
        '"summary": "<2 sentence plain-English explanation>", '
        '"formula": "<key formula or mental model>", '
        '"healthy_range": "<practical benchmark range or rule of thumb>", '
        '"steps": [{"title": "<step heading>", "detail": "<concrete actionable instruction>"}], '
        '"red_flags": [{"mistake": "<common investor trap>", "fix": "<how to avoid it>"}], '
        '"keywords": ["<tag1>", "<tag2>", "<tag3>"]}\n'
    )
    parsed = call_gemini_json(api_key, prompt, temperature=0.25, timeout=60, thinking_level="LOW")
    if not isinstance(parsed, dict):
        parsed = {}

    title = str(parsed.get("title") or clean_topic).strip()[:140]
    base_slug = _slugify(title)
    slug = base_slug
    idx = 2
    while conn.execute("SELECT 1 FROM alpha_academy_guides WHERE slug = ?", (slug,)).fetchone() is not None:
        slug = f"{base_slug}-{idx}"
        idx += 1

    raw_steps = parsed.get("steps") if isinstance(parsed.get("steps"), list) else []
    steps = [
        {"title": str(s.get("title") or "").strip(), "detail": str(s.get("detail") or "").strip()}
        for s in raw_steps
        if isinstance(s, dict) and (s.get("title") or s.get("detail"))
    ][:5]
    raw_flags = parsed.get("red_flags") if isinstance(parsed.get("red_flags"), list) else []
    red_flags = [
        {"mistake": str(f.get("mistake") or "").strip(), "fix": str(f.get("fix") or "").strip()}
        for f in raw_flags
        if isinstance(f, dict) and (f.get("mistake") or f.get("fix"))
    ][:4]
    raw_kw = parsed.get("keywords") if isinstance(parsed.get("keywords"), list) else []
    keywords = [str(k).strip().lower() for k in raw_kw if str(k).strip()][:6]

    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO alpha_academy_guides (
            slug, title, track, level, difficulty, read_minutes, summary,
            formula, healthy_range, metric_keys_json, steps_json,
            red_flags_json, keywords_json, favorite, is_builtin,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, 0, 0, ?, ?)
        """,
        (
            slug,
            title,
            chosen_track,
            chosen_level,
            "Intermediate" if chosen_level == "Alpha Mastery" else "Beginner",
            4,
            str(parsed.get("summary") or "").strip()[:1000],
            str(parsed.get("formula") or "").strip()[:200],
            str(parsed.get("healthy_range") or "").strip()[:200],
            json.dumps(steps),
            json.dumps(red_flags),
            json.dumps(keywords),
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    created = conn.execute("SELECT * FROM alpha_academy_guides WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_guide(created)


def generate_ticker_walkthrough(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    force: bool = False,
) -> Dict[str, Any]:
    ensure_academy_guides_seeded(conn)
    clean_sym = (symbol or "").strip().upper()
    lab = build_live_ticker_lab(conn, clean_sym)

    if not force and lab.get("walkthrough"):
        return lab["walkthrough"]

    api_key = _require_gemini_key(conn)
    grounded = {
        "symbol": lab["symbol"],
        "name": lab["name"],
        "sector": lab["sector"],
        "price": lab["price"],
        "composite_score": lab["composite_score"],
        "signal_tier": lab["signal_tier"],
        "pillars": lab["pillars"],
        "sections": [
            {
                "title": sec["title"],
                "metrics": [
                    {"label": it["label"], "value": it["display_value"], "verdict": it["verdict"]}
                    for it in sec["items"]
                ],
            }
            for sec in lab["sections"]
        ],
        "green_lights": lab["green_lights"],
        "watch_outs": lab["watch_outs"],
    }
    prompt = (
        f"You are an equity research coach walking a learner through {lab['symbol']} ({lab['name']}) using ONLY the exact metrics below.\n"
        "Explain *why* each dimension matters in plain English and what an analyst should verify next in SEC filings or price action. Never invent figures.\n"
        'Respond strictly with JSON:\n'
        '{"headline": "<1-sentence educational takeaway>", '
        '"plain_english_thesis": "<3 sentence plain-English breakdown of what the numbers say>", '
        '"valuation_take": "<1-2 sentences interpreting Valuation metrics>", '
        '"balance_sheet_take": "<1-2 sentences interpreting Balance Sheet / Health>", '
        '"technical_take": "<1-2 sentences interpreting Trend & Timing>", '
        '"key_questions": ["<due diligence question 1>", "<question 2>", "<question 3>"]}\n\n'
        f"Live Stock Snapshot:\n{json.dumps(grounded)}"
    )
    parsed = call_gemini_json(api_key, prompt, temperature=0.25, timeout=60, thinking_level="LOW")
    if not isinstance(parsed, dict):
        parsed = {}

    model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    now_iso = datetime.now(timezone.utc).isoformat()
    raw_q = parsed.get("key_questions") if isinstance(parsed.get("key_questions"), list) else []
    payload = {
        "headline": str(parsed.get("headline") or f"Educational breakdown for {clean_sym}").strip(),
        "plain_english_thesis": str(parsed.get("plain_english_thesis") or "").strip(),
        "valuation_take": str(parsed.get("valuation_take") or "").strip(),
        "balance_sheet_take": str(parsed.get("balance_sheet_take") or "").strip(),
        "technical_take": str(parsed.get("technical_take") or "").strip(),
        "key_questions": [str(q).strip() for q in raw_q if str(q).strip()][:4],
    }
    conn.execute(
        """
        INSERT OR REPLACE INTO alpha_academy_walkthrough_cache (symbol, walkthrough_json, model, generated_at)
        VALUES (?, ?, ?, ?)
        """,
        (clean_sym, json.dumps(payload), str(model_used), now_iso),
    )
    conn.commit()
    return {
        **payload,
        "model": str(model_used),
        "generated_at": now_iso,
        "cached": False,
    }
