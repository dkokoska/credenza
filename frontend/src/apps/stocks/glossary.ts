export interface AlphaGlossaryEntry {
  title: string;
  summary: string;
  ideal?: string;
  why?: string;
}

export const ALPHA_GLOSSARY: Record<string, AlphaGlossaryEntry> = {
  // ── Valuation Modes & Structure ─────────────────────────────────────────────
  mode_dcf_evidence: {
    title: "10Y Economic DCF + Evidence",
    summary:
      "Discounts 10 years of future owner earnings (or AFFO / excess returns / ramped revenue) plus a ROIC-adjusted terminal value, then layers bounded qualitative adjustments from cached 10-Qs, filings diffs, calls, and videos.",
    ideal: "Default for most S&P 500 compounders, banks, REITs & cash-flow stories",
    why: "Prices a business off what it can actually earn and return over a decade rather than circular peer multiples.",
  },
  mode_sotp: {
    title: "Sum-of-the-Parts (SOTP)",
    summary:
      "Values each operating division separately (e.g., Cloud vs. Retail vs. Ads) using its own annual metric ($B) and fair multiple, adds them to Total Enterprise Value, subtracts net debt, and divides by diluted shares.",
    ideal: "Best for multi-segment mega-caps or conglomerates with very different growth/margin profiles",
    why: "A single blended multiple often undervalues high-margin growth segments hiding inside a mature core business.",
  },
  mode_multiples: {
    title: "Blended Multiples Workbench",
    summary:
      "Traditional relative valuation blending Forward P/E, FCF Multiple, EV/EBITDA, EV/Sales, P/TBV, and Street Consensus anchors against peer or 5-year historical medians.",
    why: "Useful as a quick cross-check on how the market is currently pricing peers, or for cyclical turnarounds.",
  },
  dcf_accounting_lens: {
    title: "Accounting Lens",
    summary:
      "Automatically selects the DCF math that matches how the company earns cash: Operating Owner DCF for normal businesses, Excess Return (ROE vs. CoE) for banks/insurers, AFFO for REITs, and Hypergrowth Revenue DCF for pre-profit scalers.",
    why: "Standard free cash flow breaks down for bank balance sheets, REIT depreciation, and early hypergrowth reinvestment.",
  },
  moat_score: {
    title: "Economic Moat Score (0–100)",
    summary:
      "Composite durability score derived from Return on Assets (ROA), Return on Equity (ROE), Operating Margin, and Gross Margin — capped lower for commodity cyclicals and peak-cycle margins.",
    ideal: "≥ 70 (wide moat / slower growth fade); < 45 (commodity / competitive)",
    why: "Drives how slowly high growth fades toward terminal growth, owner-earnings conversion, and the quality hurdle-rate discount.",
  },

  // ── 10Y Economic DCF Dials ──────────────────────────────────────────────────
  dcf_metric0: {
    title: "Starting Economic Metric",
    summary:
      "Year-0 per-share cash-flow base fed into the 10-year projection: forward EPS (peak-haircut when margins look unsustainable), AFFO/sh for REITs, or Revenue/sh for pre-profit hypergrowth.",
    why: "Every percentage point of error in Year 0 compounds across all 10 forecast years and the terminal value.",
  },
  dcf_g0: {
    title: "Starting Growth Rate (g0)",
    summary:
      "Year-1 annualized growth rate of the starting metric before it fades gradually toward terminal growth over years 2–10.",
    ideal: "Capped at 16%–24% for mature large-caps to respect the law of large numbers",
    why: "Near-term growth sets the slope of the entire cash-flow ramp; small changes move fair value meaningfully.",
  },
  dcf_g_term: {
    title: "Terminal Growth Rate (g_term)",
    summary:
      "Perpetual annual growth rate assumed beyond Year 10 when calculating the business's continuing (terminal) value.",
    ideal: "2.5% – 3.5% (roughly nominal GDP / inflation + modest real growth)",
    why: "No mature company can outgrow the global economy forever; inflating terminal growth quickly exaggerates DCF values.",
  },
  dcf_decay: {
    title: "Fade Persistence",
    summary:
      "Retention factor (0.42–0.88) controlling how much of the gap between starting growth (g0) and terminal growth survives each year.",
    ideal: "0.75–0.84 (durable moat); 0.45–0.55 (cyclical or fad growth)",
    why: "Higher persistence means high returns take longer for competitors to erode — a direct dial for moat duration.",
  },
  dcf_hurdle: {
    title: "Hurdle / Discount Rate (r)",
    summary:
      "Your required annual return used to discount future cash flows back to today, built from the live 10Y Treasury yield + beta equity risk premium + leverage/credit spread − moat discount.",
    ideal: "8.5% – 11.5% for high-quality equities; 11.5% – 15% for leveraged or cyclical names",
    why: "Acts as the gravity of valuation: raising r by 1 percentage point typically cuts DCF fair value by ~10%–18%.",
  },
  dcf_oe_conv: {
    title: "Owner Cash Conversion",
    summary:
      "Share of accounting earnings that converts into true distributable owner cash after maintenance CapEx and working capital needs.",
    ideal: "0.82 – 0.94 (capital-light software/brands); 0.70 – 0.78 (asset-heavy)",
    why: "Filters out paper earnings that must be continually plowed back into factories or equipment just to stand still.",
  },
  dcf_evidence: {
    title: "Cached Evidence Adjustments",
    summary:
      "Bounded DCF nudges (±40% hard cap total) pulled from cached 10-Q/10-K briefs, YoY filing diffs, earnings calls, analyst videos, Form 4 insider clusters, and 90-day estimate revisions. Older qualitative docs decay over 120–240 days.",
    why: "Separates hard quantitative baseline cash flows from qualitative thesis shifts so you can toggle any source on/off.",
  },
  ai_synthesis: {
    title: "On-Demand AI Valuation Synthesis",
    summary:
      "Uses your configured LLM to read all cached 10-Q, Filing Diff, Call Brief, and Video evidence at once and emit one coherent, bounded set of DCF lever nudges (g0, fade, hurdle, margin).",
    why: "Avoids double-counting the same headline across multiple documents while preserving quantitative Form 4 and revision signals.",
  },

  // ── Sum-of-the-Parts (SOTP) ─────────────────────────────────────────────────
  sotp_ev_equity: {
    title: "Total EV & Implied Equity Value",
    summary:
      "Total Enterprise Value (EV) sums metric × multiple across all checked segments. Equity Value subtracts Net Debt (total debt − cash; net cash adds to equity) before dividing by diluted shares.",
    why: "Segment multiples price the operating business before financing, so you must bridge EV back to equity per share.",
  },
  shares_out: {
    title: "Diluted Shares Outstanding (M)",
    summary:
      "Total consolidated diluted share count in millions (across dual-class share structures when applicable) used to convert Equity Value ($B) into per-share Fair Value.",
    why: "Using only one share class on dual-class companies (like FOX/FOXA or GOOGL/GOOG) wildly distorts per-share value.",
  },
  net_debt_per_share: {
    title: "Net Debt per Share",
    summary:
      "Total debt minus cash & equivalents divided by diluted shares. A negative number means the company has net cash (adding value per share).",
    ideal: "Negative (net cash) or modest relative to annual FCF",
    why: "EV-based lenses (SOTP, EV/EBITDA, EV/Sales) value the whole firm; subtracting net debt isolates what belongs to shareholders.",
  },

  // ── Risk, Haircuts & Verdict ────────────────────────────────────────────────
  cyclical_haircut: {
    title: "Cyclical Haircut",
    summary:
      "Additional percentage reduction applied to raw fair value when a company is near peak margins, peak demand, or elevated cycle risk (e.g., autos, memory semis, energy).",
    why: "Protects against paying peak multiples on temporarily inflated earnings right before a downturn.",
  },
  mos_discount: {
    title: "Margin of Safety (MOS)",
    summary:
      "Disciplined discount deducted from estimated intrinsic value to absorb modeling error, macro surprises, or thesis drift before setting your Base Target.",
    ideal: "10% – 20% (higher for uncertain/leveraged businesses or tense macro regimes)",
    why: "Ensures you don't need every forecast assumption to play out perfectly just to earn your target return.",
  },
  bear_bull_spread: {
    title: "Bear / Bull Scenario Spread",
    summary:
      "Symmetric or asymmetric downside/upside bands around Base Fair Value used to frame risk-reward and populate chart target lines and Pre-Buy staging.",
    why: "Anchors entry decisions to a realistic range of outcomes rather than false single-point precision.",
  },
  asymmetry_rr: {
    title: "Risk / Reward Ratio (R:R)",
    summary:
      "Ratio of implied upside to the Base Target versus implied downside to the Bear Case: (Base − Spot) ÷ (Spot − Bear).",
    ideal: "≥ 1.5x (favorable); ≥ 2.5x (strong asymmetric setup); < 0.8x (poor skew)",
    why: "Rewards buying when downside to Bear is well contained relative to the upside toward Base fair value.",
  },
  hurdle_max_buy: {
    title: "Max Buy Price (Hurdle Entry)",
    summary:
      "Highest stock price today that still clears your required minimum upside hurdle to Base Fair Value (shown alongside a suggested pullback entry band).",
    why: "Turns valuation into a clear action rule: buy below Max Buy, or wait patiently for a pullback.",
  },
  sensitivity_grid: {
    title: "2D Sensitivity Matrix",
    summary:
      "Tests how Base Fair Value shifts across a 5×5 grid of core assumptions. In DCF mode, rows vary starting growth (g0 Δ pp) and columns vary hurdle rate (r Δ pp). Click any cell to stage and apply that scenario.",
    why: "Shows which lever moves fair value most and whether your thesis holds up if growth slows or rates stay higher.",
  },

  // ── Fair Value Bridge & 5Y Reverse DCF ──────────────────────────────────────
  fair_value_bridge: {
    title: "Fair Value Bridge",
    summary:
      "Step-by-step dollar reconciliation from the Pure Quant 10Y DCF baseline, through each qualitative evidence adjustment, down to the final Fair Value target.",
    why: "Makes every dollar of the price target auditable — no black-box blending or mystery adjustments.",
  },
  pure_quant_dcf: {
    title: "Pure Quant 10Y DCF",
    summary:
      "Baseline intrinsic value computed purely from financial statements, consensus growth, live 10Y Treasury yields, leverage, and moat metrics — zero qualitative text or peer multiples.",
    why: "Gives you an objective starting anchor before checking whether recent filings or calls justify an upward or downward nudge.",
  },
  reverse_dcf: {
    title: "5Y Reverse DCF · Market-Implied Bar",
    summary:
      "Flips the DCF around to solve what the current stock price already expects: either the 5-year growth rate needed at our economic exit multiple, or the Year-5 exit multiple implied at consensus growth.",
    ideal: "'Underpriced Bar' when implied growth sits comfortably below realistic fundamentals",
    why: "Instead of only asking 'What is it worth?', asks the sharper question: 'What has to go right to justify today's price?'",
  },
  implied_5y_growth: {
    title: "Implied 5Y Growth Rate",
    summary:
      "Annualized growth rate the company must deliver over the next 5 years to justify today's stock price under our hurdle rate and economic exit multiple.",
    why: "Easier to sanity-check than a single fair-value price — compare it straight against consensus growth and the company's history.",
  },
  implied_y5_exit: {
    title: "Implied Year-5 Exit Multiple",
    summary:
      "Terminal multiple the stock must still trade at in Year 5 to justify today's price if earnings grow right along consensus expectations.",
    why: "Flags 'multiple compression risk' if the market is implicitly assuming a high exit multiple far above economic norms.",
  },
  cross_checks: {
    title: "Reference Cross-Checks (0% Weight)",
    summary:
      "Displays Peer-Implied PT and Wall Street Mean Target strictly as context — neither receives any weight inside the Economic Fair Value calculation.",
    why: "Alerts you when your intrinsic DCF strongly disagrees with consensus or peers so you can double-check why.",
  },

  // ── Wave 1: Screener, Scoring, Durability & Technicals ──────────────────────
  composite_score: {
    title: "Alpha Composite Score (0–100)",
    summary:
      "Weighted 4-pillar ranking combining Value, Growth, Quality, and Momentum into one comparable score across the watchlist.",
    ideal: "≥ 70 (high-conviction candidate); ≥ 80 (top-tier setup)",
    why: "Prevents anchoring on a single metric by rewarding cheapness, growth, balance-sheet quality, and price confirmation together.",
  },
  four_pillars: {
    title: "4-Pillar Scoring Breakdown",
    summary:
      "Splits every stock's Composite Score into Value (valuation multiples), Growth (forward EPS/revenue), Quality (margins, ROE, leverage), and Momentum (trend/relative strength).",
    why: "Quickly shows whether a high score comes from genuine fundamentals or just short-term price chasing.",
  },
  pe_fwd: {
    title: "Forward P/E (1-Year)",
    summary:
      "Current share price divided by consensus next-12-month earnings per share (EPS).",
    ideal: "Compare against historical average, peers, and expected growth rate",
    why: "Captures what you pay for upcoming earnings rather than stale trailing results — though beware cyclicals at peak earnings where low P/E can be a trap.",
  },
  peg_fwd: {
    title: "Forward PEG Ratio",
    summary:
      "Forward P/E divided by expected annualized EPS growth rate (in %).",
    ideal: "≤ 1.0 (bargain growth); 1.0–1.5 (fair GARP); > 2.5 (rich)",
    why: "Normalizes P/E for growth speed so fast compounders can be compared fairly against slower mature firms.",
  },
  durability_score: {
    title: "Multi-Year Durability Score (0–100)",
    summary:
      "Measures earnings resilience across multi-year history, margin stability, balance-sheet strength, and cash-flow consistency.",
    ideal: "≥ 70 (durable compounder); < 45 (volatile or cyclical)",
    why: "Distinguishes repeatable business models from one-off margin spikes before you commit capital.",
  },
  cycle_risk: {
    title: "Cycle Risk Level",
    summary:
      "Classifies how exposed current earnings are to peak-cycle mean reversion (Low, Moderate, Elevated, High) based on margins, CapEx intensity, and historical swings.",
    why: "Low P/E stocks with High Cycle Risk often sit near peak earnings right before a down-cycle.",
  },
  cycle_norm_pe: {
    title: "Cycle-Normalized (Mid-Cycle) P/E",
    summary:
      "Prices the stock off smoothed multi-year average margins/earnings rather than just next year's peak or trough forecast.",
    why: "Strips out boom-bust distortions on semis, energy, autos, and industrials.",
  },
  revision_velocity: {
    title: "Estimate Revision Velocity",
    summary:
      "Tracks the direction and speed of Wall Street EPS and revenue forecast changes over the last 30–90 days.",
    ideal: "Upward revisions + beating estimates = strongest fundamental momentum",
    why: "Stocks rarely trend strongly against falling earnings estimates.",
  },
  capex_cycle: {
    title: "CapEx Growth Cycle",
    summary:
      "Multi-year YoY pace of capital expenditures (factories, data centers, equipment) relative to sales and cash flow.",
    why: "Surging CapEx can fuel future growth — or signal peak-cycle overbuilding and near-term FCF/depreciation drag.",
  },
  rsi_14: {
    title: "RSI-14 (Relative Strength Index)",
    summary:
      "14-session momentum oscillator (0–100) comparing recent up-day gains against down-day losses.",
    ideal: "≤ 30–40 (oversold / pullback zone); ≥ 70 (overbought / stretched)",
    why: "Helps time entries into quality names during pullbacks instead of chasing vertical rallies.",
  },
  sma_stretch: {
    title: "SMA Stretch (50D / 200D)",
    summary:
      "Percentage distance between the current share price and its 50-day or 200-day simple moving average.",
    ideal: "Near or slightly above rising 50D/200D SMA for trend entries; deep negative stretch flags breakdown or capitulation",
    why: "Shows how extended a stock is from its intermediate and long-term trend before buying or trimming.",
  },
  finra_short_flow: {
    title: "FINRA Off-Exchange Short Flow",
    summary:
      "Daily RegSHO short-volume ratio reported by FINRA Trade Reporting Facilities (dark pools / wholesalers) — orthogonal positioning data kept outside the 4-pillar score.",
    ideal: "Elevated short-volume spikes can precede squeezes or reflect institutional hedging",
    why: "Separates short-term trading flow from long-term fundamental valuation.",
  },
  float_short_interest: {
    title: "Float Short Interest (%)",
    summary:
      "Percentage of freely tradable shares currently sold short and not yet covered.",
    ideal: "< 5% (normal); > 15% (crowded short / high squeeze or thesis-battle risk)",
    why: "Tells you how aggressively informed bears are positioned against the stock.",
  },
  tactical_outlook: {
    title: "2–5 Day Tactical Market Outlook",
    summary:
      "Short-horizon market-pulse synthesis combining volatility, breadth, rates, and technical pressure over the next few trading sessions.",
    why: "Designed for entry timing and cash pacing — not for overriding multi-year fundamental conviction.",
  },
  debt_to_fcf: {
    title: "Debt / Free Cash Flow",
    summary:
      "Total debt divided by annual free cash flow — roughly how many years of pure FCF it would take to pay off all debt.",
    ideal: "≤ 2.0x (fortress); 2.0–4.0x (manageable); > 5.0x (leveraged)",
    why: "Highlights balance-sheet vulnerability when credit spreads widen or earnings dip.",
  },
  beta_24m: {
    title: "24-Month Beta",
    summary:
      "Sensitivity of a stock's (or portfolio's) returns relative to the S&P 500 over the past 2 years. Beta 1.0 moves with the market; 1.5 moves ~50% more.",
    ideal: "0.8–1.2 balanced; > 1.5 high-volatility / high-upside & drawdown",
    why: "Sizes position risk and determines how hard a broad market selloff will hit your equity.",
  },

  // ── Wave 2: Portfolio, Risk X-Ray, Brinson & Antechamber ────────────────────
  annualized_vol: {
    title: "Annualized Volatility",
    summary:
      "Standard deviation of daily portfolio returns scaled to a full year (×√252), measuring typical return dispersion.",
    ideal: "12%–18% diversified equity; > 25% concentrated / aggressive",
    why: "Higher volatility compounds harder on the downside and tests conviction during drawdowns.",
  },
  var_cvar_95: {
    title: "95% Daily VaR & CVaR (Expected Shortfall)",
    summary:
      "VaR estimates the worst 1-day loss exceeded only 5% of the time (~1 in 20 trading days). CVaR averages the loss on those worst 5% tail days.",
    why: "VaR shows typical bad-day risk; CVaR exposes true crash-tail severity when correlations spike.",
  },
  max_drawdown: {
    title: "Max Drawdown",
    summary:
      "Largest peak-to-trough percentage decline experienced over the measured window.",
    why: "A −50% drawdown requires a +100% gain just to get back to even — the single sharpest measure of real capital pain.",
  },
  sharpe_ratio: {
    title: "Sharpe Ratio (vs. 4% Risk-Free)",
    summary:
      "Annualized excess return above a 4% cash yield divided by annualized volatility.",
    ideal: "≥ 1.0 (strong); ≥ 1.5 (exceptional); < 0.5 (undercompensated for risk)",
    why: "Tells you whether extra portfolio gains came from skill or simply taking massive volatility.",
  },
  concentration_hhi: {
    title: "Concentration Index (HHI)",
    summary:
      "Herfindahl-Hirschman Index summing the squared percentage weights of holdings (0–10,000 scale). Lower = more diversified; higher = top-heavy.",
    ideal: "< 1,000 (well diversified); 1,000–1,800 (focused); > 2,500 (highly concentrated)",
    why: "Flags hidden single-stock blow-up risk even when you hold a dozen+ tickers.",
  },
  portfolio_sleeves: {
    title: "Portfolio Sleeves (Core / Swing / Turnaround)",
    summary:
      "Groups holdings by strategy: Core (long-term compounders), Swing (tactical/momentum trades), and Turnaround (cyclical or deep-value recovery bets).",
    why: "Keeps position sizing, stop-loss discipline, and holding patience aligned with why you bought each stock.",
  },
  beta_shock: {
    title: "Beta-Weighted Shock Test",
    summary:
      "Estimates portfolio dollar/percentage drawdown during a broad market drop using each position's beta sensitivity alongside Bear and Base PT targets.",
    why: "Lets you stress-test whether a −10% or −20% index pullback breaks your comfort level before it happens.",
  },
  brinson_attribution: {
    title: "Brinson Performance Attribution",
    summary:
      "Institutional framework splitting active return vs. S&P 500 Sector ETFs into Allocation (sector over/underweights), Selection (picking winners inside each sector), and Interaction.",
    why: "Proves whether you're beating the benchmark through smart sector tilts, true stock-picking skill, or both.",
  },
  brinson_active_return: {
    title: "Active Return",
    summary:
      "Total portfolio return minus the S&P 500 benchmark return over the selected attribution window.",
    why: "The net score your decisions added (positive) or subtracted (negative) versus owning the index passively.",
  },
  brinson_allocation: {
    title: "Allocation Effect",
    summary:
      "Return gained or lost solely from overweighting winning sectors and underweighting lagging sectors relative to the S&P 500.",
    why: "Isolates macro/sector rotation skill from individual stock picks.",
  },
  brinson_selection: {
    title: "Selection Effect",
    summary:
      "Return gained or lost by picking stocks that outperformed (or trailed) their own sector ETF benchmark.",
    why: "Measures pure bottom-up stock-picking alpha inside the sectors you chose to own.",
  },
  brinson_interaction: {
    title: "Interaction Effect",
    summary:
      "Cross-term capturing the combined impact of overweighting a sector AND picking strong winners inside that same sector.",
    why: "Reconciles Allocation + Selection + Interaction to equal exact Total Active Return.",
  },
  antechamber_stages: {
    title: "Antechamber Staging Pipeline",
    summary:
      "Separates watchlist ideas by readiness: Ready (in or near buy zone), Pullback (great business waiting on a lower price), and Watch (thesis still developing).",
    why: "Prevents impulsive buys by requiring every candidate to clear an entry, stop, and R:R plan before promotion.",
  },

  // ── Wave 3: Macro Horizon, Sentiment/Breadth & Endgame ──────────────────────
  macro_regime: {
    title: "1–3M Macro Regime Score",
    summary:
      "Composite quadrant score combining Growth momentum and Inflation trajectory to classify the environment (Goldilocks, Reflation, Stagflation, Disinflation).",
    why: "Guides equity risk posture, Margin of Safety discipline, and cyclical vs. defensive sector tilts over the next quarter.",
  },
  inflation_axis: {
    title: "Inflation Axis",
    summary:
      "Directional pressure gauge tracking whether inflation expectations, commodities, and bond yields are heating up or cooling down.",
    why: "Rising inflation pressures long-duration growth multiples and pushes discount rates higher.",
  },
  cme_fedwatch: {
    title: "CME FedWatch Probabilities",
    summary:
      "Market-implied odds of Federal Reserve rate cuts, holds, or hikes at upcoming FOMC meetings derived from 30-Day Fed Funds futures.",
    why: "Tracks what bond traders are actually pricing for short-term rates rather than media headlines.",
  },
  fear_greed_index: {
    title: "Composite Fear & Greed (0–100)",
    summary:
      "Aggregates market internals, volatility, credit spreads, and safe-haven demand into one sentiment reading.",
    ideal: "≤ 20 (Extreme Fear — contrarian buy hunting); ≥ 80 (Extreme Greed — tighten risk / trim)",
    why: "Helps stay greedy when others panic and disciplined when euphoria dominates.",
  },
  yield_curve_10y3m: {
    title: "US Treasury Yield Curve (10Y–3M)",
    summary:
      "Spread between the 10-year and 3-month Treasury yield across the live 3M → 30Y sovereign curve.",
    ideal: "Positive (+50 to +150 bps) = normal growth; negative = inverted (recession warning)",
    why: "Tracks macro credit creation, bank profitability, and the market's growth vs. rate-cut expectations.",
  },
  sp500_breadth: {
    title: "S&P 500 Market Breadth",
    summary:
      "Share of S&P 500 constituents trading above key moving averages (50D / 200D) and participating in advances.",
    ideal: "> 60% healthy bull participation; < 30% washed-out / narrow leadership warning",
    why: "Reveals whether an index rally is broad and durable or propped up by just a handful of mega-caps.",
  },
  monte_carlo_success: {
    title: "Monte Carlo Success Rate",
    summary:
      "Percentage of simulated lifetime market return paths that fund your full retirement spending goal without depleting the portfolio.",
    ideal: "≥ 85%–90% (resilient plan); < 75% (tighten spend, retire later, or lower risk)",
    why: "Accounts for random return sequencing and bad decades instead of relying on one smooth average return.",
  },
  sequence_stress: {
    title: "Sequence-of-Returns Stress Regime",
    summary:
      "Tests what happens if a sharp bear market or stagflationary slump hits right at the start of retirement while you're withdrawing cash.",
    why: "Early losses hurt far more than late losses because withdrawals lock in sales at depressed prices.",
  },
  roth_conversion: {
    title: "Roth Conversion Optimizer",
    summary:
      "Models shifting pre-tax Traditional IRA/401(k) balances into tax-free Roth accounts during lower-tax gap years before RMDs start.",
    why: "Fills lower brackets deliberately today to cut forced RMD tax spikes and Medicare surcharges later.",
  },
  medicare_irmaa: {
    title: "Medicare IRMAA Surcharges",
    summary:
      "Income-Related Monthly Adjustment Amount — extra Medicare Part B/D premiums triggered when MAGI (2-year lookback) crosses strict federal cliffs.",
    why: "Crossing a cliff by even $1 triggers an entire year's higher monthly surcharge for both spouses.",
  },
  magi_cliff: {
    title: "MFJ IRMAA MAGI Cliff",
    summary:
      "Modified Adjusted Gross Income threshold for Married Filing Jointly above which Tier 1 Medicare IRMAA surcharges kick in (2-year lookback).",
    why: "Sets a hard guardrail when sizing annual Roth conversions or realizing capital gains.",
  },
  rmd_tax_drag: {
    title: "Required Minimum Distributions (RMDs)",
    summary:
      "Mandatory annual taxable withdrawals forced from pre-tax retirement accounts once you reach RMD age (based on IRS life-expectancy tables).",
    why: "Large pre-tax balances can push retirees into unexpectedly high tax brackets in their 70s and 80s.",
  },
  ss_breakeven: {
    title: "Social Security Breakeven & Survivor Matrix",
    summary:
      "Compares claiming early (62), Full Retirement Age (67), or delaying to 70 — showing the age where higher delayed checks surpass cumulative early checks, plus surviving-spouse benefit protection.",
    why: "Delaying the higher earner's benefit acts as inflation-adjusted longevity insurance for the surviving spouse.",
  },

  // ── Wave 4: Macro Divergences, Home Cockpit, Stock Detail, Metis Book & Workbench ──
  macro_divergence_warning: {
    title: "Macro Divergence Alerts (Exception-Only)",
    summary:
      "These banners only appear when an underlying indicator breaks a real stress threshold (empty = calm). Yellow warnings flag tension beneath the headline composite score; red alerts trigger the defensive starter-tranche cap.",
    ideal: "0 banners = clean tape; treat yellow warnings as risk-tightening cues even if composite is positive",
    why: "Prevents a healthy composite average from hiding acute plumbing, credit, Fed-path, or breadth fractures.",
  },
  macro_quadrant_hurdle: {
    title: "Quadrant Hurdle vs. Composite Score",
    summary:
      "The Quadrant (Goldilocks 0% / 1.00x, Reflation +2% / 0.85x, Slowdown +4% / 0.60x, Stagflation +5% / 0.50x) sets your deterministic buy-hurdle MoS premium and tranche modifier. The 6-pillar composite score (−100 to +100) measures overall macro breadth and acts as a ≤ −25 circuit breaker.",
    why: "Separates macro inflation/growth regime sizing from short-term indicator breadth.",
  },
  cycle_clock: {
    title: "4-Quadrant Cycle Clock",
    summary:
      "Plots live Growth Momentum (x-axis) against Inflation / Real-Rate Pressure (y-axis). The dashed cyan arrow projects the 1–3M drift vector from leading momentum series.",
    why: "Shows not just which quadrant we sit in today, but which quadrant markets are rotating toward next.",
  },
  growth_axis: {
    title: "Growth Axis (−100 to +100)",
    summary:
      "Weighted blend of GDPNow, Weekly Economic Index (WEI), OECD CLI, 10Y–2Y yield curve, Freight volume, Initial & Continued Claims, Sahm Rule, Temp Help, and JOLTS quits.",
    ideal: "≥ 0 signals expanding activity; < 0 flags cooling or contraction risk",
    why: "Defines the horizontal axis of the 4-Quadrant Cycle Clock.",
  },
  macro_prediction_markets: {
    title: "Real-Money Prediction Markets",
    summary:
      "Live implied probabilities from Kalshi and Polymarket across active (non-expired) recession, Fed hike/cut, inflation, GDP, and unemployment contracts.",
    why: "Real-money odds typically reprice policy and macro pivots faster than static economist polls.",
  },
  macro_cftc_positioning: {
    title: "CFTC Institutional Futures Positioning",
    summary:
      "Weekly Traders in Financial Futures (TFF) report tracking net % of Open Interest for Hedge Funds (Leveraged Funds) versus Asset Managers.",
    why: "Flags basis-trade crowding (AM long / HF short) and contrarian squeeze fuel before reversals.",
  },
  macro_entry_exit_rules: {
    title: "Deterministic Entry & Exit Posture",
    summary:
      "Translates the active Macro Quadrant and any red/alert divergences directly into tranche sizing, margin-of-safety discipline, and stop-loss tightness.",
    why: "Keeps execution disciplined when headlines feel loud.",
  },
  home_tape_macro: {
    title: "Opening Tape & Macro Posture",
    summary:
      "Snapshot of broad index moves, volatility, and the active 1–3M Macro Horizon quadrant to frame today's risk appetite before looking at individual tickers.",
    why: "Separates macro tailwinds/headwinds from stock-specific setups.",
  },
  home_portfolio_guardrails: {
    title: "Portfolio Guardrails",
    summary:
      "Live risk check across current holdings highlighting stop breaches, trim watches, macro headwind weights, and single-name concentration limits.",
    why: "Surfaces what needs attention in your existing book before hunting for new buys.",
  },
  home_buy_zone_ready: {
    title: "Buy-Zone & Ready Candidates",
    summary:
      "Staged Antechamber / Watchlist names trading inside or near target entry bands — stamped 'Hurdle ✓' when upside to Base PT clears the active macro-adjusted buy hurdle.",
    why: "Keeps new-entry triage focused strictly on pre-vetted, price-ready setups.",
  },
  home_catalysts: {
    title: "Upcoming Catalysts & Movers",
    summary:
      "Tracks earnings dates, SEC filings, Form 4 insider activity, and sharp 1D/7D score movers across your watchlist and holdings.",
    why: "Flags event risk before sizing up a position.",
  },
  detail_buy_score: {
    title: "Alpha Buy / Composite Score (0–100)",
    summary:
      "Weighted 4-pillar ranking combining Value, Growth, Quality, and Momentum into one comparable score across your universe.",
    ideal: "≥ 70 strong candidate; ≥ 80 high-conviction setup",
    why: "Prevents anchoring on a single ratio by checking valuation, growth, balance sheet, and trend together.",
  },
  detail_model_pt: {
    title: "Model Fair Value (Price Target)",
    summary:
      "Your locked or live intrinsic fair-value target from the Valuation Studio (10Y Economic DCF + Evidence, SOTP, or Multiples), independent of Wall Street consensus.",
    why: "Anchors buy/trim discipline to cash-flow fundamentals rather than analyst targets.",
  },
  detail_street_pt: {
    title: "Wall Street Mean Target (0% Weight)",
    summary:
      "Consensus sell-side analyst mean 12-month price target displayed strictly as a reference cross-check.",
    why: "Highlights where your intrinsic DCF strongly diverges from market consensus.",
  },
  detail_signals_guards: {
    title: "Signals & Guardrails Strip",
    summary:
      "Consolidates technical, valuation, filing, insider, and macro posture flags into a single scannable row before you size a trade.",
    why: "Catches hidden traps (cycle peak, risk drift, extended RSI, macro headwind) right at the top of the page.",
  },
  detail_macro_stance: {
    title: "Macro Sector Stance",
    summary:
      "Indicates whether this stock's sector is historically a Tailwind, Neutral, or Headwind under the active 1–3M Macro Horizon quadrant.",
    why: "Helps calibrate tranche sizing when fighting macro rotation.",
  },
  metis_book_equity: {
    title: "Metis Paper Portfolio Equity",
    summary:
      "Simulated paper book managed nightly by Metis (6 PM ET), pitting one Rising Star (Long) and one Floundering (Short) stock pick against SPY and your real portfolio.",
    why: "Tests Metis's nightly signal selection in real forward time with tracked stops and targets.",
  },
  metis_cash_exposure: {
    title: "Cash & Gross/Net Exposure",
    summary:
      "Remaining paper cash alongside gross (Long + |Short|) and net (Long − |Short|) market exposure across Metis's open slots.",
    why: "Shows how aggressively Metis is deployed versus hedged.",
  },
  metis_vs_spy: {
    title: "Return vs. SPY (Alpha)",
    summary:
      "Metis's cumulative paper return minus SPY over the same season window.",
    ideal: "Positive spread means Metis's picks are beating the passive S&P 500",
    why: "Checks whether active long/short selection adds real edge over owning the index.",
  },
  metis_vs_book: {
    title: "Head-to-Head vs. Your Book",
    summary:
      "Paper return spread comparing Metis's nightly portfolio against your actual Alpha holdings over the active season.",
    why: "Fun accountability benchmark for both process and stock selection.",
  },
  metis_hit_rate: {
    title: "Hit Rate & Streak",
    summary:
      "Percentage of Metis's closed and active trades finishing profitable, paired with her current win/loss streak.",
    why: "Distinguishes repeatable edge from one lucky outlier trade.",
  },
  metis_ls_spread: {
    title: "Long/Short Spread & Sharpe",
    summary:
      "Measures average return of Rising Star longs minus Floundering shorts, alongside risk-adjusted Sharpe ratio.",
    why: "Confirms Metis is actually separating winners from laggards on both sides of the book.",
  },
  prebuy_buy_hurdle: {
    title: "Macro-Adjusted Buy Hurdle",
    summary:
      "Minimum upside-to-Base-PT required after adding the active Macro Quadrant hurdle premium (e.g., +2.0% in Reflation) before stamping 'Hurdle ✓'.",
    why: "Automatically tightens entry discipline during inflationary or stagflationary regimes.",
  },
  prebuy_promotion_stats: {
    title: "Antechamber Promotion Scorecard",
    summary:
      "Tracks how staged Pre-Buy ideas performed after promotion into the real portfolio — win rate, average return since promote, and entry slippage vs. target.",
    why: "Closes the feedback loop on whether patience and entry bands are working.",
  },
  pt_builder_coverage: {
    title: "Model PT Coverage & Lock Health",
    summary:
      "Shows how many tracked portfolio and watchlist stocks have a locked Economic DCF/SOTP/Multiples target versus default or stale estimates.",
    why: "Ensures buy-zone alerts and portfolio upside math rely on current, vetted assumptions.",
  },
  markets_heatmap_internals: {
    title: "Markets Tape & Sector Rotation",
    summary:
      "Live snapshot of major indices, sector ETF performance, yields, and commodities showing where institutional capital is flowing today.",
    why: "Quickly separates broad market moves from isolated sector rotations.",
  },
  compare_factor_matrix: {
    title: "Side-by-Side Factor Matrix",
    summary:
      "Direct comparison of valuation, growth, quality, durability, and technical trend across 2–5 stocks using consistent definitions.",
    why: "Prevents story bias when choosing between two similar candidates for limited cash.",
  },
  lists_conviction: {
    title: "Curated & Custom Conviction Lists",
    summary:
      "Groups stocks by strategy or theme and ranks them by Alpha Composite Score, upside to Model PT, and signal tier.",
    why: "Focuses research time on the highest-scoring ideas inside each theme.",
  },
  news_catalyst_triage: {
    title: "AI-Triaged Market News",
    summary:
      "Aggregates earnings, analyst, macro, and filing headlines filtered for relevance to your portfolio and watchlist tickers.",
    why: "Cuts headline noise down to thesis-moving catalysts.",
  },
  youtube_research_briefs: {
    title: "YouTube Research Briefs",
    summary:
      "Structured bull/bear takeaways, thesis bullets, and evidence notes extracted from tracked finance channels — with automatic 90-day pruning for older clips.",
    why: "Lets you scan video research in seconds and feed high-signal notes into stock DCF evidence.",
  },
};
