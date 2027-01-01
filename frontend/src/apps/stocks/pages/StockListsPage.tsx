import React, { useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  ArrowUpDown,
  GitCompare,
  LayoutGrid,
  Search,
} from "lucide-react";
import { AiRatingBadge } from "../components/AiRatingBadge";
import { daysUntil } from "../components/CatalystsPanel";
import { InfoTooltip } from "../components/InfoTooltip";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import type { PreBuyItem, PreBuyStage, StockSummary } from "../types";
import {
  fmtCompact,
  fmtNum,
  fmtPct,
  fmtPrice,
  scoreTextColor,
  tierStyle,
} from "../utils/format";
import { computeStockBubbles } from "../utils/signals";

interface Props {
  stocks: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
  onCompareSymbols: (symbols: string[]) => void;
}

type ListCategory =
  | "Bargain & Capitulation"
  | "Market Cap"
  | "Sectors & Themes"
  | "Valuation & GARP"
  | "Growth & Balance Sheet"
  | "Dividends & Income"
  | "Super-Investor"
  | "Daily Movers & Technicals";

const CATEGORIES: ListCategory[] = [
  "Bargain & Capitulation",
  "Market Cap",
  "Sectors & Themes",
  "Valuation & GARP",
  "Growth & Balance Sheet",
  "Dividends & Income",
  "Super-Investor",
  "Daily Movers & Technicals",
];

type SortKey =
  | "symbol"
  | "composite_score"
  | "bargain_score"
  | "price"
  | "change_pct"
  | "pe_fwd"
  | "peg_fwd"
  | "eps_growth_fwd"
  | "rsi_14"
  | "yield_fwd"
  | "market_cap";

interface StockListDef {
  id: string;
  category: ListCategory;
  title: string;
  description: string;
  match: (s: StockSummary) => boolean;
  defaultSort: (a: StockSummary, b: StockSummary) => number;
  limit?: number;
}

const AI_DATACENTER_SYMS = new Set([
  "NVDA", "MSFT", "GOOG", "GOOGL", "META", "AMZN", "AVGO", "AMD", "ORCL", "ANET",
  "VRT", "SMCI", "PLTR", "CRM", "NOW", "ADBE", "SNPS", "CDNS", "EQIX", "DLR",
  "DELL", "HPE", "IBM", "CSCO", "INTU", "APH", "GLW", "STX", "WDC", "JBL",
  "ETN", "CEG", "VST", "TT", "FIX",
]);

const SEMIS_SYMS = new Set([
  "NVDA", "AVGO", "AMD", "QCOM", "TXN", "AMAT", "LRCX", "KLAC", "INTC", "MU",
  "ADI", "NXPI", "MCHP", "MPWR", "ON", "TER", "SWKS", "QRVO", "MRVL",
]);

const CYBER_CLOUD_SYMS = new Set([
  "PANW", "CRWD", "FTNT", "MSFT", "CRM", "NOW", "ORCL", "ADBE", "INTU", "WDAY",
  "ADSK", "CDNS", "SNPS", "FICO", "AKAM", "FFIV", "VRSN", "GEN",
]);

const NUCLEAR_GRID_SYMS = new Set([
  "CEG", "VST", "NRG", "NEE", "SO", "DUK", "AEP", "EXC", "ETR", "PCG", "GEV",
  "ETN", "PWR", "EMR", "HUBB", "PEG", "FE", "SRE", "XEL", "AWK",
]);

const DEFENSE_AERO_SYMS = new Set([
  "RTX", "LMT", "NOC", "GD", "BA", "LHX", "HII", "TDG", "HEI", "AXON", "HWM",
  "GE", "TXT", "LDOS",
]);

const BIOTECH_GLP1_SYMS = new Set([
  "LLY", "AMGN", "GILD", "VRTX", "REGN", "BIIB", "MRNA", "ALNY", "INCY", "BNTX",
  "PFE", "MRK", "ABBV", "JNJ", "BMY", "TMO", "DHR", "ISRG",
]);

const FINTECH_PAYMENTS_SYMS = new Set([
  "V", "MA", "AXP", "PYPL", "COF", "FIS", "FI", "GPN", "COIN", "SCHW",
  "ICE", "CME", "SPGI", "MCO", "MSCI", "NDAQ", "JKHY", "CPAY",
]);

const ROBOTICS_RESHORING_SYMS = new Set([
  "ISRG", "ROK", "ETN", "EMR", "PH", "TER", "HON", "AME", "CAT", "URI",
  "DE", "PWR", "GEV", "TT", "JCI", "DOV", "HUBB", "XYL", "ITW",
]);

const ENERGY_MATERIALS_SYMS = new Set([
  "XOM", "CVX", "COP", "EOG", "SLB", "WMB", "KMI", "OKE", "TRGP", "MPC",
  "VLO", "PSX", "FCX", "NEM", "LIN", "APD", "NUE", "STLD", "MLM", "VMC",
]);

const REITS_REAL_ASSETS_SYMS = new Set([
  "PLD", "AMT", "CCI", "EQIX", "DLR", "O", "SPG", "WELL", "PSA", "VICI",
  "IRM", "CBRE", "EXR", "AVB", "EQR",
]);

const TRAVEL_CONSUMER_SYMS = new Set([
  "BKNG", "ABNB", "MAR", "HLT", "RCL", "CCL", "NCLH", "DAL", "UAL", "EXPE",
  "DIS", "NFLX", "CMG", "LULU", "DECK", "SBUX", "MCD", "YUM", "DRI", "UBER",
]);

const DOW_30_SYMS = new Set([
  "AAPL", "AMGN", "AMZN", "AXP", "BA", "CAT", "CRM", "CSCO", "CVX", "DIS",
  "GS", "HD", "HON", "IBM", "JNJ", "JPM", "KO", "MCD", "MMM",
  "MRK", "MSFT", "NKE", "NVDA", "PG", "SHW", "TRV", "UNH", "V", "VZ", "WMT",
]);

const NASDAQ_LEADERS_SYMS = new Set([
  "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOG", "GOOGL", "AVGO", "TSLA", "COST",
  "NFLX", "AMD", "ADBE", "CRM", "QCOM", "CSCO", "PEP", "INTU", "AMAT", "TXN",
  "ISRG", "BKNG", "AMGN", "HON", "LRCX", "PANW", "SNPS", "CDNS", "KLAC", "CRWD",
  "NXPI", "ORLY", "REGN", "VRTX", "ABNB", "PLTR", "INTC", "MU", "MRVL", "PYPL",
]);

const BUFFETT_BERKSHIRE_SYMS = new Set([
  "AAPL", "AXP", "BAC", "KO", "CVX", "OXY", "MCO", "CB", "KHC", "V", "MA",
  "DVA", "KR", "AMZN", "COF", "TMUS", "CHTR", "LEN", "NVR", "STZ",
  "DPZ", "POOL", "AON", "BRK-B",
]);

const WIDE_MOAT_COMPOUNDERS_SYMS = new Set([
  "MSFT", "META", "V", "MA", "SPGI", "MCO", "COST", "ISRG", "IDXX", "FICO",
  "INTU", "ORLY", "CTAS", "LIN", "SHW", "ROP", "ANET", "APH", "SNPS", "CDNS",
  "CPRT", "KLAC",
]);

const PERSHING_ACTIVIST_SYMS = new Set([
  "GOOG", "GOOGL", "UBER", "HLT", "CMG", "AMZN", "META", "NKE", "LOW", "CP",
  "QSR", "BN", "HHH",
]);

const byScoreDesc = (a: StockSummary, b: StockSummary) =>
  (b.composite_score ?? -1) - (a.composite_score ?? -1) || a.symbol.localeCompare(b.symbol);

const STOCK_LISTS: StockListDef[] = [
  // Bargain & Capitulation
  {
    id: "stabilized_bargains",
    category: "Bargain & Capitulation",
    title: "Stabilized Bargains (Ready)",
    description: "Oversold / dislocated quality setups with Bargain Score ≥ 40 that have stabilized.",
    match: (s) => (s.bargain_score ?? 0) >= 40 && s.knife_status === "stabilized",
    defaultSort: (a, b) => (b.bargain_score ?? 0) - (a.bargain_score ?? 0),
  },
  {
    id: "capitulation_washouts",
    category: "Bargain & Capitulation",
    title: "Quality Washouts & Capitulation Floors",
    description: "Quality washouts, 200-DMA / model bear floors, or volume reversals with Bargain Score ≥ 35.",
    match: (s) =>
      (s.bargain_score ?? 0) >= 35 &&
      (s.tactical_triggers ?? []).some(
        (k) =>
          k === "quality_washout" ||
          k === "capitulation_reversal" ||
          k === "sma200_floor" ||
          k === "model_bear_floor"
      ),
    defaultSort: (a, b) => (b.bargain_score ?? 0) - (a.bargain_score ?? 0),
  },
  {
    id: "falling_knives_watch",
    category: "Bargain & Capitulation",
    title: "Falling Knives (Wait for Stabilization)",
    description: "Stocks trading below 20/50-DMA with soft momentum — wait for stabilization before full sizing.",
    match: (s) => s.knife_status === "falling_knife",
    defaultSort: (a, b) => (b.bargain_score ?? 0) - (a.bargain_score ?? 0),
  },

  // Market Cap
  {
    id: "mega_cap",
    category: "Market Cap",
    title: "Mega-Cap Leaders ($200B+)",
    description: "Dominant US equities with market capitalization exceeding $200B.",
    match: (s) => (s.market_cap ?? 0) >= 200e9,
    defaultSort: (a, b) => (b.market_cap ?? 0) - (a.market_cap ?? 0),
  },
  {
    id: "mid_cap",
    category: "Market Cap",
    title: "Mid-Cap Compounders ($2B–$10B)",
    description: "Higher-runway mid-cap equities between $2B and $10B market cap.",
    match: (s) => (s.market_cap ?? 0) >= 2e9 && (s.market_cap ?? 0) < 10e9,
    defaultSort: byScoreDesc,
  },

  // Sectors & Themes
  {
    id: "ai_datacenter",
    category: "Sectors & Themes",
    title: "AI & Data Center Infrastructure",
    description: "Hyperscalers, AI compute silicon, optical/connectors, storage, and power/cooling enablers.",
    match: (s) => AI_DATACENTER_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "semiconductors",
    category: "Sectors & Themes",
    title: "Semiconductors & Chip Equipment",
    description: "Chip designers, memory leaders, and wafer fab equipment suppliers.",
    match: (s) => SEMIS_SYMS.has(s.symbol) || (s.industry ?? "").toLowerCase().includes("semiconductor"),
    defaultSort: byScoreDesc,
  },
  {
    id: "cyber_cloud",
    category: "Sectors & Themes",
    title: "Cybersecurity & Enterprise Cloud",
    description: "Zero-trust security vendors and mission-critical SaaS platforms.",
    match: (s) => CYBER_CLOUD_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "nuclear_grid",
    category: "Sectors & Themes",
    title: "Nuclear, Power & Grid Modernization",
    description: "Independent power producers, regulated utilities, and grid electrification.",
    match: (s) => NUCLEAR_GRID_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "fintech_payments",
    category: "Sectors & Themes",
    title: "Fintech, Payments & Market Infrastructure",
    description: "Card networks, exchanges, credit ratings, and payment processors.",
    match: (s) => {
      const ind = (s.industry ?? "").toLowerCase();
      return (
        FINTECH_PAYMENTS_SYMS.has(s.symbol) ||
        ind.includes("credit services") ||
        ind.includes("financial data")
      );
    },
    defaultSort: byScoreDesc,
  },
  {
    id: "robotics_reshoring",
    category: "Sectors & Themes",
    title: "Robotics, Automation & Industrial Reshoring",
    description: "Factory automation, surgical robotics, electrical equipment, and capex beneficiaries.",
    match: (s) => ROBOTICS_RESHORING_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "defense_aero",
    category: "Sectors & Themes",
    title: "Defense & Aerospace",
    description: "Prime defense contractors, commercial aerospace, and propulsion leaders.",
    match: (s) =>
      DEFENSE_AERO_SYMS.has(s.symbol) || (s.industry ?? "").toLowerCase().includes("aerospace"),
    defaultSort: byScoreDesc,
  },
  {
    id: "biotech_glp1",
    category: "Sectors & Themes",
    title: "Pharma, Biotech & GLP-1 Leaders",
    description: "Metabolic drugs, oncology pipelines, and life sciences tools.",
    match: (s) => BIOTECH_GLP1_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "energy_materials",
    category: "Sectors & Themes",
    title: "Energy, LNG & Critical Materials",
    description: "Integrated oil & gas, midstream pipelines, industrial gases, copper, and metals.",
    match: (s) => ENERGY_MATERIALS_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "reits_real_assets",
    category: "Sectors & Themes",
    title: "REITs & Real Assets",
    description: "Data center, logistics, cell tower, healthcare, and net-lease REITs.",
    match: (s) => (s.sector ?? "") === "Real Estate" || REITS_REAL_ASSETS_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "travel_consumer",
    category: "Sectors & Themes",
    title: "Travel, Experiences & Consumer Brands",
    description: "OTAs, hotels, cruise lines, streaming, dining, and premium consumer brands.",
    match: (s) => TRAVEL_CONSUMER_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "recession_proof",
    category: "Sectors & Themes",
    title: "Recession-Proof Defensives",
    description: "Consumer staples/defensives, regulated utilities, and low-beta essential healthcare.",
    match: (s) =>
      ["Consumer Defensive", "Consumer Staples", "Utilities"].includes(s.sector ?? "") ||
      ((s.sector ?? "") === "Healthcare" && (s.beta_24m ?? 1) <= 0.8),
    defaultSort: byScoreDesc,
  },
  {
    id: "dow_30",
    category: "Sectors & Themes",
    title: "Dow Jones 30 Blue Chips",
    description: "30 blue-chip constituents of the Dow Jones Industrial Average.",
    match: (s) => DOW_30_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "nasdaq_leaders",
    category: "Sectors & Themes",
    title: "Nasdaq 100 Growth Leaders",
    description: "High-liquidity Nasdaq growth, tech, and consumer innovators.",
    match: (s) => NASDAQ_LEADERS_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },

  // Valuation & GARP
  {
    id: "quant_strong_buy",
    category: "Valuation & GARP",
    title: "Quant Strong Buys (Score ≥ 80)",
    description: "Highest-conviction 4-pillar GARP + Technical setups rated Strong Buy.",
    match: (s) => s.signal_tier === "Strong Buy" || (s.composite_score ?? 0) >= 80,
    defaultSort: byScoreDesc,
  },
  {
    id: "garp_sweet_spot",
    category: "Valuation & GARP",
    title: "GARP Sweet Spot (PEG < 1.5 & EPS ≥ 15%)",
    description: "Multi-factor quality growth: Strong Buy Score ≥ 75, PEG < 1.5x, and ≥ 15% EPS growth.",
    match: (s) =>
      s.peg_fwd != null &&
      s.peg_fwd > 0 &&
      s.peg_fwd < 1.5 &&
      (s.eps_growth_fwd ?? 0) >= 0.15 &&
      (s.composite_score ?? 0) >= 75,
    defaultSort: byScoreDesc,
  },
  {
    id: "best_peg",
    category: "Valuation & GARP",
    title: "Best Forward PEG (< 1.0)",
    description: "Growth-at-a-reasonable-price equities trading below 1.0x forward PEG.",
    match: (s) => s.peg_fwd != null && s.peg_fwd > 0 && s.peg_fwd < 1.0,
    defaultSort: (a, b) => (a.peg_fwd ?? Infinity) - (b.peg_fwd ?? Infinity),
  },
  {
    id: "low_fwd_pe",
    category: "Valuation & GARP",
    title: "Cheapest Forward P/E (< 15x)",
    description: "Profitable large-caps trading at deep value forward earnings multiples.",
    match: (s) => s.pe_fwd != null && s.pe_fwd > 0 && s.pe_fwd < 15,
    defaultSort: (a, b) => (a.pe_fwd ?? Infinity) - (b.pe_fwd ?? Infinity),
  },
  {
    id: "low_price_fcf",
    category: "Valuation & GARP",
    title: "Cash Flow Bargains (P/CF < 15x)",
    description: "Strong free-cash-flow generators priced below 15x cash flow.",
    match: (s) => s.price_to_cf != null && s.price_to_cf > 0 && s.price_to_cf < 15,
    defaultSort: (a, b) => (a.price_to_cf ?? Infinity) - (b.price_to_cf ?? Infinity),
  },

  // Growth & Balance Sheet
  {
    id: "fast_rev_growth",
    category: "Growth & Balance Sheet",
    title: "Fastest Revenue Growth (≥ 15%)",
    description: "Companies expanding forward top-line revenue at 15%+ annually.",
    match: (s) => s.revenue_fwd != null && s.revenue_fwd >= 0.15,
    defaultSort: (a, b) => (b.revenue_fwd ?? -1) - (a.revenue_fwd ?? -1),
  },
  {
    id: "fast_eps_growth",
    category: "Growth & Balance Sheet",
    title: "High EPS Growth Compounders (≥ 20%)",
    description: "Bottom-line earnings momentum leaders growing forward EPS ≥ 20%.",
    match: (s) => s.eps_growth_fwd != null && s.eps_growth_fwd >= 0.20,
    defaultSort: (a, b) => (b.eps_growth_fwd ?? -1) - (a.eps_growth_fwd ?? -1),
  },
  {
    id: "fortress_balance",
    category: "Growth & Balance Sheet",
    title: "Fortress Balance Sheets (Cash Rich / Low Debt)",
    description: "Low Debt/FCF (< 1.5x) backed by strong cash-to-market-cap liquidity.",
    match: (s) =>
      s.debt_to_fcf != null &&
      s.debt_to_fcf >= 0 &&
      s.debt_to_fcf < 1.5 &&
      s.total_cash != null &&
      s.market_cap != null &&
      s.market_cap > 0 &&
      s.total_cash / s.market_cap >= 0.08,
    defaultSort: (a, b) =>
      (b.total_cash ?? 0) / Math.max(1, b.market_cap ?? 1) -
      (a.total_cash ?? 0) / Math.max(1, a.market_cap ?? 1),
  },

  // Dividends & Income
  {
    id: "div_compounders",
    category: "Dividends & Income",
    title: "Quality Dividend Compounders",
    description: "Forward yield ≥ 2.5% paired with composite Buy Score ≥ 65.",
    match: (s) => (s.yield_fwd ?? 0) >= 0.025 && (s.composite_score ?? 0) >= 65,
    defaultSort: byScoreDesc,
  },
  {
    id: "highest_yield",
    category: "Dividends & Income",
    title: "Safe High Dividend Yields (Top 25)",
    description: "Yield ≥ 3% filtered by sustainable payout ratio (≤ 75%) and Buy Score ≥ 55.",
    match: (s) =>
      (s.yield_fwd ?? 0) >= 0.03 &&
      (s.payout_ratio == null || (s.payout_ratio > 0 && s.payout_ratio <= 0.75)) &&
      (s.composite_score ?? 0) >= 55,
    defaultSort: (a, b) => (b.yield_fwd ?? 0) - (a.yield_fwd ?? 0),
    limit: 25,
  },
  {
    id: "tech_dividends",
    category: "Dividends & Income",
    title: "Tech Stocks That Pay Dividends",
    description: "Information Technology & Comm Services names returning cash via dividends.",
    match: (s) =>
      ["Information Technology", "Technology", "Communication Services"].includes(s.sector ?? "") &&
      (s.yield_fwd ?? 0) >= 0.005,
    defaultSort: (a, b) => (b.yield_fwd ?? 0) - (a.yield_fwd ?? 0),
  },

  // Super-Investor
  {
    id: "buffett_portfolio",
    category: "Super-Investor",
    title: "Warren Buffett / Berkshire Portfolio",
    description: "Core publicly disclosed US equity holdings of Berkshire Hathaway.",
    match: (s) => BUFFETT_BERKSHIRE_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "wide_moat_compounders",
    category: "Super-Investor",
    title: "Wide-Moat Quality Compounders",
    description: "High-ROIC franchises favored by quality compounder investors (Terry Smith style).",
    match: (s) => WIDE_MOAT_COMPOUNDERS_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },
  {
    id: "skin_in_the_game",
    category: "Super-Investor",
    title: "Skin in the Game (Insider ≥ 5%)",
    description: "Founder and management-aligned companies with ≥ 5% insider ownership and Score ≥ 60.",
    match: (s) => (s.insider_pct ?? 0) >= 0.05 && (s.composite_score ?? 0) >= 60,
    defaultSort: (a, b) => (b.insider_pct ?? 0) - (a.insider_pct ?? 0),
  },
  {
    id: "pershing_activist",
    category: "Super-Investor",
    title: "Pershing Square & Concentrated Compounders",
    description: "Concentrated quality turnarounds and durable consumer/platform compounders.",
    match: (s) => PERSHING_ACTIVIST_SYMS.has(s.symbol),
    defaultSort: byScoreDesc,
  },

  // Daily Movers & Technicals
  {
    id: "rs_leaders",
    category: "Daily Movers & Technicals",
    title: "3M Relative Strength Leaders (vs SPY)",
    description: "Institutional leaders outperforming SPY by ≥ 5% over 3M with Buy Score ≥ 70.",
    match: (s) => (s.rs_vs_spy_3m ?? -1) >= 0.05 && (s.composite_score ?? 0) >= 70,
    defaultSort: (a, b) => (b.rs_vs_spy_3m ?? -1) - (a.rs_vs_spy_3m ?? -1),
    limit: 30,
  },
  {
    id: "score_risers_7d",
    category: "Daily Movers & Technicals",
    title: "7-Day Score Risers (Fastest Improving)",
    description: "Stocks with the largest 7-day upward inflection in quantitative Buy Score.",
    match: (s) => s.score_delta_7d != null && s.score_delta_7d >= 1.5,
    defaultSort: (a, b) => (b.score_delta_7d ?? -99) - (a.score_delta_7d ?? -99),
    limit: 25,
  },
  {
    id: "uptrend_pullbacks",
    category: "Daily Movers & Technicals",
    title: "Uptrend Pullbacks (Above 200-DMA, RSI ≤ 45)",
    description: "Pullbacks inside primary uptrends (Price > 200-SMA, RSI ≤ 45, Score ≥ 65).",
    match: (s) =>
      s.price != null &&
      s.sma_200 != null &&
      s.price > s.sma_200 &&
      s.rsi_14 != null &&
      s.rsi_14 <= 45 &&
      (s.composite_score ?? 0) >= 65,
    defaultSort: byScoreDesc,
  },
  {
    id: "short_squeeze_watch",
    category: "Daily Movers & Technicals",
    title: "Short Squeeze Watch (Short ≥ 5% + Setup)",
    description: "Heavily shorted names (≥ 5% short interest) pairing with BB Squeeze, volume surge, or RS.",
    match: (s) =>
      (s.short_interest ?? 0) >= 0.05 &&
      (s.bb_squeeze === 1 || (s.rel_volume ?? 0) >= 1.4 || (s.rs_vs_spy_3m ?? -1) >= 0.05),
    defaultSort: (a, b) => (b.short_interest ?? 0) - (a.short_interest ?? 0),
    limit: 25,
  },
  {
    id: "biggest_gainers",
    category: "Daily Movers & Technicals",
    title: "Today's Biggest Gainers (Top 20)",
    description: "Strongest positive daily percentage movers in the watchlist.",
    match: (s) => (s.change_pct ?? 0) > 0,
    defaultSort: (a, b) => (b.change_pct ?? -1) - (a.change_pct ?? -1),
    limit: 20,
  },
  {
    id: "biggest_losers",
    category: "Daily Movers & Technicals",
    title: "Today's Biggest Pullbacks (Top 20)",
    description: "Steepest single-day decliners — scan for overreactions vs. broken trends.",
    match: (s) => (s.change_pct ?? 0) < 0,
    defaultSort: (a, b) => (a.change_pct ?? 1) - (b.change_pct ?? 1),
    limit: 20,
  },
  {
    id: "unusual_volume",
    category: "Daily Movers & Technicals",
    title: "Unusual Volume (≥ 1.5x Avg)",
    description: "Stocks trading at 1.5x or more their 20-day average daily share volume.",
    match: (s) => (s.rel_volume ?? 0) >= 1.5,
    defaultSort: (a, b) => (b.rel_volume ?? 0) - (a.rel_volume ?? 0),
  },
  {
    id: "bb_squeezes",
    category: "Daily Movers & Technicals",
    title: "Bollinger Band Squeezes",
    description: "Volatility coils in the bottom 20th percentile of 6-month band width.",
    match: (s) => s.bb_squeeze === 1,
    defaultSort: byScoreDesc,
  },
  {
    id: "near_52w_high",
    category: "Daily Movers & Technicals",
    title: "Near 52-Week High (Within 5%)",
    description: "Relative-strength leaders pressing within 5% of 52-week highs.",
    match: (s) =>
      s.price != null &&
      s.week52_high != null &&
      s.week52_high > 0 &&
      s.price >= s.week52_high * 0.95,
    defaultSort: byScoreDesc,
  },
  {
    id: "oversold_rsi",
    category: "Daily Movers & Technicals",
    title: "Oversold Pullbacks (RSI < 35)",
    description: "Technically stretched pullbacks with RSI-14 below 35.",
    match: (s) => s.rsi_14 != null && s.rsi_14 < 35,
    defaultSort: (a, b) => (a.rsi_14 ?? 99) - (b.rsi_14 ?? 99),
  },
  {
    id: "upcoming_earnings",
    category: "Daily Movers & Technicals",
    title: "Upcoming Earnings (Next 14D)",
    description: "Companies scheduled to report quarterly earnings within 14 days.",
    match: (s) => {
      const d = daysUntil(s.next_earnings_date);
      return d !== null && d >= 0 && d <= 14;
    },
    defaultSort: (a, b) =>
      (daysUntil(a.next_earnings_date) ?? 999) - (daysUntil(b.next_earnings_date) ?? 999),
  },
];

export const StockListsPage: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
  onCompareSymbols,
}) => {
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<"ALL" | ListCategory>("ALL");
  const [activeListId, setActiveListId] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey | null>(null);
  const [sortAsc, setSortAsc] = useState(false);
  const [selectedCompare, setSelectedCompare] = useState<string[]>([]);

  const toggleComparePick = (sym: string) => {
    setSelectedCompare((prev) =>
      prev.includes(sym)
        ? prev.filter((x) => x !== sym)
        : prev.length >= 4
        ? prev
        : [...prev, sym]
    );
  };

  const computedLists = useMemo(() => {
    return STOCK_LISTS.map((def) => {
      const matched = stocks.filter(def.match).sort(def.defaultSort);
      const items = def.limit ? matched.slice(0, def.limit) : matched;
      const valid1d = items.filter((s) => s.change_pct != null);
      const avg1d =
        valid1d.length > 0
          ? valid1d.reduce((acc, s) => acc + (s.change_pct ?? 0), 0) / valid1d.length
          : null;
      const scored = items.filter((s) => s.composite_score != null);
      const avgScore =
        scored.length > 0
          ? scored.reduce((acc, s) => acc + (s.composite_score ?? 0), 0) / scored.length
          : null;
      return {
        ...def,
        items,
        count: items.length,
        avg1d,
        avgScore,
        preview: items.slice(0, 3),
      };
    });
  }, [stocks]);

  const activeList = useMemo(
    () => computedLists.find((l) => l.id === activeListId) ?? null,
    [computedLists, activeListId]
  );

  const displayItems = useMemo(() => {
    if (!activeList) return [];
    if (!sortKey) return activeList.items;
    return [...activeList.items].sort((a, b) => {
      if (sortKey === "symbol") {
        return sortAsc ? a.symbol.localeCompare(b.symbol) : b.symbol.localeCompare(a.symbol);
      }
      const va = (a[sortKey] as number | null | undefined) ?? -Infinity;
      const vb = (b[sortKey] as number | null | undefined) ?? -Infinity;
      return sortAsc ? va - vb : vb - va;
    });
  }, [activeList, sortKey, sortAsc]);

  const filteredDirectory = useMemo(() => {
    const q = search.trim().toLowerCase();
    return computedLists.filter((l) => {
      if (categoryFilter !== "ALL" && l.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        l.title.toLowerCase().includes(q) ||
        l.description.toLowerCase().includes(q) ||
        l.category.toLowerCase().includes(q)
      );
    });
  }, [computedLists, search, categoryFilter]);

  const groupedSections = useMemo(() => {
    return CATEGORIES.map((cat) => ({
      category: cat,
      lists: filteredDirectory.filter((l) => l.category === cat),
    })).filter((g) => g.lists.length > 0);
  }, [filteredDirectory]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortAsc(!sortAsc);
    } else {
      setSortKey(key);
      setSortAsc(key === "symbol" || key === "pe_fwd" || key === "peg_fwd");
    }
  };

  const SortIcon: React.FC<{ col: SortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-3 h-3 opacity-40" />;
    return sortAsc ? (
      <ArrowUp className="w-3 h-3 text-cyan-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-cyan-400" />
    );
  };

  if (activeList) {
    const top4 = displayItems.slice(0, 4).map((s) => s.symbol);
    return (
      <div className="space-y-4">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <button
              type="button"
              onClick={() => {
                setActiveListId(null);
                setSortKey(null);
                setSelectedCompare([]);
              }}
              className="inline-flex items-center gap-1.5 text-xs text-cyan-400 hover:text-cyan-300 font-medium"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back to Curated Themes
            </button>
            <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
              <h1 className="text-lg font-bold text-slate-100">{activeList.title}</h1>
              <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-semibold text-slate-300">
                {activeList.category}
              </span>
            </div>
            <p className="text-xs text-slate-400">{activeList.description}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <span className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-xs text-slate-300 tabular-nums">
              <strong className="text-slate-100">{activeList.count}</strong> stocks
            </span>
            {activeList.avg1d != null && (
              <span
                className={`px-2.5 py-1 rounded-lg border text-xs font-semibold tabular-nums ${
                  activeList.avg1d >= 0
                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    : "bg-rose-500/15 border-rose-500/35 text-rose-300"
                }`}
              >
                Avg 1D: {fmtPct(activeList.avg1d, true)}
              </span>
            )}
            {activeList.avgScore != null && (
              <span className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-xs tabular-nums">
                Avg Score:{" "}
                <strong className={scoreTextColor(activeList.avgScore)}>
                  {activeList.avgScore.toFixed(1)}
                </strong>
              </span>
            )}
            {selectedCompare.length >= 2 ? (
              <div className="inline-flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onCompareSymbols(selectedCompare)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/50 text-cyan-200 text-xs font-semibold transition"
                >
                  <GitCompare className="w-3.5 h-3.5" />
                  Compare Selected ({selectedCompare.length})
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedCompare([])}
                  className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-800 text-[11px] text-slate-400 hover:text-slate-200"
                >
                  Clear
                </button>
              </div>
            ) : (
              top4.length >= 2 && (
                <button
                  type="button"
                  onClick={() => onCompareSymbols(top4)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold transition"
                >
                  <GitCompare className="w-3.5 h-3.5" />
                  Compare Top {top4.length}
                </button>
              )
            )}
          </div>
        </div>

        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="py-3 pl-3 pr-1 w-7" title="Select 2-4 tickers to compare" />
                  <th className="py-3 px-4">
                    <button onClick={() => toggleSort("symbol")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Ticker <SortIcon col="symbol" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("composite_score")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      <InfoTooltip term="composite_score">Score</InfoTooltip> <SortIcon col="composite_score" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-left">
                    <div className="flex items-center gap-2">
                      <InfoTooltip term="lists_conviction">Signals</InfoTooltip>
                      <button
                        type="button"
                        onClick={() => toggleSort("bargain_score")}
                        className="inline-flex items-center gap-1 text-[10px] text-emerald-300/90 hover:text-emerald-200"
                        title="Sort by Bargain Radar Score"
                      >
                        Bargain <SortIcon col="bargain_score" />
                      </button>
                    </div>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("price")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Price <SortIcon col="price" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("change_pct")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      1D % <SortIcon col="change_pct" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("pe_fwd")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Fwd P/E <SortIcon col="pe_fwd" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("peg_fwd")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      PEG <SortIcon col="peg_fwd" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("eps_growth_fwd")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      EPS Gr <SortIcon col="eps_growth_fwd" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("rsi_14")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      RSI <SortIcon col="rsi_14" />
                    </button>
                  </th>
                  <th className="py-3 px-3 text-right">
                    <button onClick={() => toggleSort("yield_fwd")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Yield <SortIcon col="yield_fwd" />
                    </button>
                  </th>
                  <th className="py-3 px-4 text-right">
                    <button onClick={() => toggleSort("market_cap")} className="inline-flex items-center gap-1 hover:text-slate-200">
                      Mkt Cap <SortIcon col="market_cap" />
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {displayItems.map((s) => {
                  const up = (s.change_pct ?? 0) >= 0;
                  const bubbles = computeStockBubbles(s).slice(0, 3);
                  return (
                    <tr
                      key={s.symbol}
                      onClick={() => onSelectStock(s.symbol)}
                      className="hover:bg-slate-800/45 cursor-pointer transition"
                    >
                      <td
                        className="py-2.5 pl-3 pr-1 w-7"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <input
                          type="checkbox"
                          checked={selectedCompare.includes(s.symbol)}
                          disabled={!selectedCompare.includes(s.symbol) && selectedCompare.length >= 4}
                          onChange={() => toggleComparePick(s.symbol)}
                          title="Compare up to 4 tickers"
                          className="rounded border-slate-600 bg-slate-900 text-cyan-400 focus:ring-0 cursor-pointer disabled:opacity-35"
                        />
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="font-bold text-cyan-300">{s.symbol}</span>
                          {ownedSymbols?.has(s.symbol) && (
                            <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold">
                              OWNED
                            </span>
                          )}
                          {onStagePreBuy && onRemovePreBuy && (
                            <PreBuyPillButton
                              compact
                              symbol={s.symbol}
                              item={prebuyMap?.[s.symbol]}
                              onStage={onStagePreBuy}
                              onRemove={onRemovePreBuy}
                            />
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 truncate max-w-[190px]">
                          {s.name ?? s.symbol}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums">
                        <div className={`font-bold ${scoreTextColor(s.composite_score)}`}>
                          {fmtNum(s.composite_score, 1)}
                        </div>
                        {s.signal_tier && (
                          <span
                            className={`inline-block mt-0.5 px-1.5 py-0.5 rounded border text-[9px] font-semibold ${tierStyle(
                              s.signal_tier
                            )}`}
                          >
                            {s.signal_tier}
                          </span>
                        )}
                        {s.ai_verdict && (
                          <div className="mt-0.5 flex justify-end">
                            <AiRatingBadge
                              compact
                              verdict={s.ai_verdict}
                              conviction={s.ai_conviction}
                              generatedAt={s.ai_memo_at}
                            />
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3">
                        <div className="flex flex-wrap gap-1">
                          {s.bargain_score != null && (s.bargain_score > 0 || s.knife_status === "falling_knife" || s.knife_status === "stretched_high") && (
                            <span
                              title={[s.tactical_top_trigger || s.knife_label, s.recommended_tranche_label].filter(Boolean).join(" · ")}
                              className={`px-1.5 py-0.5 rounded border text-[9px] font-bold whitespace-nowrap ${
                                s.knife_status === "stabilized"
                                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                  : s.knife_status === "falling_knife"
                                  ? "bg-rose-500/15 border-rose-500/40 text-rose-300"
                                  : "bg-amber-500/15 border-amber-500/40 text-amber-300"
                              }`}
                            >
                              {s.bargain_score > 0 ? `B:${s.bargain_score} ` : ""}
                              {s.knife_status === "stabilized"
                                ? "Stabilized"
                                : s.knife_status === "falling_knife"
                                ? "Knife"
                                : s.knife_status === "stretched_high"
                                ? "Extended"
                                : "Pullback"}
                            </span>
                          )}
                          {bubbles.map((b) => (
                            <span
                              key={b.id}
                              title={b.title}
                              className={`px-1.5 py-0.5 rounded border text-[9px] font-bold whitespace-nowrap ${b.cls}`}
                            >
                              {b.label}
                            </span>
                          ))}
                          {bubbles.length === 0 && !(s.bargain_score && s.bargain_score > 0) && (
                            <span className="text-slate-600">—</span>
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums font-semibold text-slate-100">
                        {fmtPrice(s.price)}
                      </td>
                      <td
                        className={`py-2.5 px-3 text-right tabular-nums font-medium ${
                          up ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {fmtPct(s.change_pct, true)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                        {fmtNum(s.pe_fwd, 1, "x")}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                        {fmtNum(s.peg_fwd, 2)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                        {fmtPct(s.eps_growth_fwd)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                        {fmtNum(s.rsi_14, 1)}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums text-slate-200">
                        {fmtPct(s.yield_fwd)}
                      </td>
                      <td className="py-2.5 px-4 text-right tabular-nums text-slate-300">
                        {fmtCompact(s.market_cap, true)}
                      </td>
                    </tr>
                  );
                })}
                {displayItems.length === 0 && (
                  <tr>
                    <td colSpan={11} className="py-10 text-center text-slate-500">
                      No equities currently match this list&apos;s criteria.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Search */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <LayoutGrid className="w-5 h-5 text-cyan-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Curated Themes</h1>
            <p className="text-xs text-slate-400">
              {computedLists.length} live-scored themes across sectors, valuation, growth, dividends, super-investors, and daily movers
            </p>
          </div>
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter themes..."
            className="w-56 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
          />
        </div>
      </div>

      {/* Category Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          onClick={() => setCategoryFilter("ALL")}
          className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
            categoryFilter === "ALL"
              ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
              : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
          }`}
        >
          All Categories ({computedLists.length})
        </button>
        {CATEGORIES.map((cat) => {
          const active = categoryFilter === cat;
          return (
            <button
              key={cat}
              type="button"
              onClick={() => setCategoryFilter(cat)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition ${
                active
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
              }`}
            >
              {cat}
            </button>
          );
        })}
      </div>

      {/* Category Sections */}
      {groupedSections.map((group) => (
        <section key={group.category} className="space-y-3">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <h2 className="text-sm font-bold text-slate-100">{group.category}</h2>
            <span className="text-[11px] text-slate-500 tabular-nums">
              {group.lists.length} lists
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
            {group.lists.map((list) => {
              const up = (list.avg1d ?? 0) >= 0;
              return (
                <button
                  key={list.id}
                  type="button"
                  onClick={() => {
                    setActiveListId(list.id);
                    setSortKey(null);
                  }}
                  className="text-left bg-[#0d1424] hover:bg-slate-900/90 border border-slate-800 hover:border-cyan-500/40 rounded-xl p-4 flex flex-col justify-between gap-3 transition group"
                >
                  <div className="space-y-1.5">
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-sm font-bold text-slate-100 group-hover:text-cyan-300 transition">
                        {list.title}
                      </h3>
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-semibold text-slate-300 tabular-nums shrink-0">
                        {list.count} stocks
                      </span>
                    </div>
                    <p className="text-xs text-slate-400 leading-snug line-clamp-2">
                      {list.description}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-slate-800/80 text-[11px]">
                    <div className="flex items-center gap-1">
                      {list.preview.map((p) => (
                        <span
                          key={p.symbol}
                          className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] font-semibold text-slate-200"
                        >
                          {p.symbol}
                        </span>
                      ))}
                    </div>

                    <div className="flex items-center gap-2.5 tabular-nums">
                      {list.avgScore != null && (
                        <span className="text-slate-400">
                          Avg{" "}
                          <strong className={scoreTextColor(list.avgScore)}>
                            {list.avgScore.toFixed(0)}
                          </strong>
                        </span>
                      )}
                      {list.avg1d != null && (
                        <span
                          className={`font-bold ${
                            up ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {fmtPct(list.avg1d, true)} 1D
                        </span>
                      )}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      ))}

      {groupedSections.length === 0 && (
        <div className="py-12 text-center text-xs text-slate-500">
          No curated lists match &ldquo;{search}&rdquo;.
        </div>
      )}
    </div>
  );
};
