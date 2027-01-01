import type {
  AcademyGuideItem,
  AcademyReferenceData,
  AcademyTickerLabResponse,
  BargainCandidateItem,
  CatalystsResponse,
  ChartSeries,
  ClosedTradesScorecardResponse,
  CopilotResponse,
  EndgameAiReviewResponse,
  EndgamePlan,
  EndgameProjectionResponse,
  EndgameScenarioItem,
  EndgameWorkspaceResponse,
  FinnhubPulseResponse,
  FinraShortFlowResponse,
  GuardrailStatusResponse,
  GuardrailVerifyResponse,
  InsiderFeedResponse,
  InvestorProfileSettings,
  LocalWatchlistDigestResponse,
  MacroAiForecastResponse,
  MacroHorizonResponse,
  MarketsOverviewResponse,
  MorningBriefResponse,
  NewsDigestResponse,
  NewsFeedResponse,
  PeerCompareAiResponse,
  PortfolioAiReviewResponse,
  PortfolioCorrelationResponse,
  PortfolioHoldingItem,
  PortfolioHistoryResponse,
  PortfolioSummaryResponse,
  PortfolioSwapExecuteRequest,
  PortfolioSwapExecuteResponse,
  PortfolioSwapSimulateRequest,
  PortfolioSwapSimulateResponse,
  PortfolioTransactionItem,
  PreBuyAiRankResponse,
  PreBuyItem,
  PreBuyScorecardResponse,
  PreBuySummaryResponse,
  PreBuyTradeImpactResponse,
  PtBuilderContextResponse,
  PtBuilderInputs,
  PtCalibrationAuditItem,
  PtCustomSummaryItem,
  PtPeerGroupOption,
  RetailBuzzFeedResponse,
  ScoringCalibrationPreviewResponse,
  ScoringMoverItem,
  ScoringOverviewResponse,
  ScoringPreviewRequest,
  SecFilingsResponse,
  SecQuarterlyFilingsFeedResponse,
  SettingsModel,
  StockAlertsResponse,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
  StockSummary,
  SwapFundingLegPreview,
  SwapSuggestedCandidate,
  SwapWarningItem,
  SymbolRetailBuzzResponse,
  TacticalSignalsResponse,
  UniversePackInfo,
  YouTubeFeedResponse,
} from "../../apps/stocks/types";
import { calculatePtPreviewLocal } from "../../apps/stocks/utils/ptBuilderMath";
import { getDemoCardSvg } from "../demoMedia";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
  todayIsoDate,
} from "../demoStore";

interface StockSeedSpec {
  symbol: string;
  name: string;
  sector: string;
  industry: string;
  price: number;
  change_pct: number;
  pe_fwd: number;
  peg_fwd: number;
  price_to_cf: number;
  eps_growth_fwd: number;
  perf_3m: number;
  perf_3y: number;
  beta_24m: number;
  yield_fwd: number;
  rsi_14: number;
  composite_score: number;
  durability_score: number;
  cycle_risk: "Low" | "Moderate" | "Elevated";
  fcf_ps: number;
  ntm_eps: number;
  ebitda_ps: number;
  net_debt_ps: number;
  street_pt: number;
  bear_mult: number;
  base_mult: number;
  bull_mult: number;
  knife_status: "stabilized" | "falling_knife" | "pullback_watch";
  bargain_score: number;
  in_watchlist: number;
  summary: string;
}

const STOCK_SEEDS: StockSeedSpec[] = [
  { symbol: "NVDA", name: "NVIDIA Corporation", sector: "Technology", industry: "Semiconductors", price: 162.4, change_pct: 1.85, pe_fwd: 31.2, peg_fwd: 1.05, price_to_cf: 34.5, eps_growth_fwd: 0.34, perf_3m: 0.14, perf_3y: 3.1, beta_24m: 1.48, yield_fwd: 0.0003, rsi_14: 58, composite_score: 86.4, durability_score: 82, cycle_risk: "Moderate", fcf_ps: 4.85, ntm_eps: 5.2, ebitda_ps: 6.1, net_debt_ps: -1.4, street_pt: 192, bear_mult: 0.8, base_mult: 1.21, bull_mult: 1.45, knife_status: "stabilized", bargain_score: 64, in_watchlist: 1, summary: "Rack-scale Blackwell ramp keeps data-center demand supply-constrained with high FCF conversion." },
  { symbol: "MSFT", name: "Microsoft Corporation", sector: "Technology", industry: "Software—Infrastructure", price: 438.2, change_pct: 0.92, pe_fwd: 28.4, peg_fwd: 1.55, price_to_cf: 25.2, eps_growth_fwd: 0.17, perf_3m: 0.06, perf_3y: 0.72, beta_24m: 0.94, yield_fwd: 0.0076, rsi_14: 44, composite_score: 83.2, durability_score: 91, cycle_risk: "Low", fcf_ps: 13.8, ntm_eps: 15.4, ebitda_ps: 21.4, net_debt_ps: -2.1, street_pt: 515, bear_mult: 0.84, base_mult: 1.2, bull_mult: 1.42, knife_status: "stabilized", bargain_score: 82, in_watchlist: 1, summary: "Azure cloud backlog & M365 Copilot seat expansion offset elevated AI capex depreciation." },
  { symbol: "GOOG", name: "Alphabet Inc.", sector: "Communication Services", industry: "Internet Content & Information", price: 212.6, change_pct: -0.65, pe_fwd: 21.8, peg_fwd: 1.18, price_to_cf: 18.4, eps_growth_fwd: 0.19, perf_3m: 0.09, perf_3y: 0.88, beta_24m: 1.06, yield_fwd: 0.0038, rsi_14: 46, composite_score: 81.9, durability_score: 86, cycle_risk: "Low", fcf_ps: 8.9, ntm_eps: 9.75, ebitda_ps: 13.4, net_debt_ps: -6.8, street_pt: 248, bear_mult: 0.82, base_mult: 1.19, bull_mult: 1.4, knife_status: "pullback_watch", bargain_score: 79, in_watchlist: 1, summary: "Search monetization stability + Google Cloud operating leverage provide attractive GARP multiple support." },
  { symbol: "AVGO", name: "Broadcom Inc.", sector: "Technology", industry: "Semiconductors", price: 224.8, change_pct: 1.42, pe_fwd: 29.5, peg_fwd: 1.22, price_to_cf: 28.0, eps_growth_fwd: 0.24, perf_3m: 0.18, perf_3y: 2.15, beta_24m: 1.28, yield_fwd: 0.0108, rsi_14: 61, composite_score: 84.1, durability_score: 84, cycle_risk: "Moderate", fcf_ps: 7.4, ntm_eps: 7.62, ebitda_ps: 10.6, net_debt_ps: 11.2, street_pt: 262, bear_mult: 0.81, base_mult: 1.18, bull_mult: 1.42, knife_status: "stabilized", bargain_score: 68, in_watchlist: 1, summary: "Custom AI XPU silicon programs and VMware recurring software margin expansion drive FCF growth." },
  { symbol: "LLY", name: "Eli Lilly and Company", sector: "Healthcare", industry: "Drug Manufacturers", price: 842.5, change_pct: -0.45, pe_fwd: 36.8, peg_fwd: 1.12, price_to_cf: 41.2, eps_growth_fwd: 0.36, perf_3m: -0.05, perf_3y: 1.45, beta_24m: 0.72, yield_fwd: 0.0068, rsi_14: 39, composite_score: 80.5, durability_score: 85, cycle_risk: "Low", fcf_ps: 19.2, ntm_eps: 22.9, ebitda_ps: 29.5, net_debt_ps: 28.4, street_pt: 1010, bear_mult: 0.83, base_mult: 1.22, bull_mult: 1.46, knife_status: "stabilized", bargain_score: 85, in_watchlist: 1, summary: "Incretin manufacturing capacity ramp unlocks higher 2027 volume; oral GLP-1 catalysts ahead." },
  { symbol: "JPM", name: "JPMorgan Chase & Co.", sector: "Financial Services", industry: "Banks—Diversified", price: 248.3, change_pct: 0.64, pe_fwd: 13.8, peg_fwd: 1.65, price_to_cf: 12.1, eps_growth_fwd: 0.09, perf_3m: 0.08, perf_3y: 0.64, beta_24m: 0.92, yield_fwd: 0.0218, rsi_14: 55, composite_score: 76.2, durability_score: 88, cycle_risk: "Moderate", fcf_ps: 17.5, ntm_eps: 18.0, ebitda_ps: 24.0, net_debt_ps: 0, street_pt: 274, bear_mult: 0.85, base_mult: 1.12, bull_mult: 1.28, knife_status: "stabilized", bargain_score: 58, in_watchlist: 1, summary: "Fortress CET1 capital ratio, wealth management inflows, and steady NII discipline." },
  { symbol: "COST", name: "Costco Wholesale Corp.", sector: "Consumer Defensive", industry: "Discount Stores", price: 912.5, change_pct: -0.32, pe_fwd: 46.2, peg_fwd: 3.1, price_to_cf: 38.4, eps_growth_fwd: 0.11, perf_3m: 0.03, perf_3y: 0.82, beta_24m: 0.78, yield_fwd: 0.0052, rsi_14: 43, composite_score: 74.8, durability_score: 94, cycle_risk: "Low", fcf_ps: 21.4, ntm_eps: 19.75, ebitda_ps: 28.2, net_debt_ps: -9.5, street_pt: 1025, bear_mult: 0.86, base_mult: 1.15, bull_mult: 1.32, knife_status: "stabilized", bargain_score: 76, in_watchlist: 1, summary: "Membership fee renewal rates above 92% with ancillary warehouse expansion." },
  { symbol: "ASML", name: "ASML Holding N.V.", sector: "Technology", industry: "Semiconductor Equipment", price: 748.0, change_pct: 1.15, pe_fwd: 26.4, peg_fwd: 1.28, price_to_cf: 27.1, eps_growth_fwd: 0.21, perf_3m: -0.08, perf_3y: 0.45, beta_24m: 1.18, yield_fwd: 0.0094, rsi_14: 41, composite_score: 82.6, durability_score: 87, cycle_risk: "Elevated", fcf_ps: 25.4, ntm_eps: 28.3, ebitda_ps: 34.8, net_debt_ps: -10.2, street_pt: 915, bear_mult: 0.8, base_mult: 1.24, bull_mult: 1.48, knife_status: "pullback_watch", bargain_score: 88, in_watchlist: 1, summary: "EUV monopoly backlog recovering as High-NA deliveries accelerate into 2027 foundry nodes." },
  { symbol: "AMZN", name: "Amazon.com, Inc.", sector: "Consumer Cyclical", industry: "Internet Retail", price: 228.4, change_pct: 0.78, pe_fwd: 32.1, peg_fwd: 1.34, price_to_cf: 19.8, eps_growth_fwd: 0.23, perf_3m: 0.11, perf_3y: 0.92, beta_24m: 1.14, yield_fwd: 0, rsi_14: 54, composite_score: 80.1, durability_score: 86, cycle_risk: "Low", fcf_ps: 8.6, ntm_eps: 7.12, ebitda_ps: 14.5, net_debt_ps: 3.1, street_pt: 268, bear_mult: 0.82, base_mult: 1.19, bull_mult: 1.41, knife_status: "stabilized", bargain_score: 71, in_watchlist: 1, summary: "AWS operating margins and regional retail fulfillment unit economics continue scaling." },
  { symbol: "V", name: "Visa Inc.", sector: "Financial Services", industry: "Credit Services", price: 328.9, change_pct: 0.28, pe_fwd: 26.8, peg_fwd: 1.75, price_to_cf: 25.1, eps_growth_fwd: 0.14, perf_3m: 0.07, perf_3y: 0.56, beta_24m: 0.84, yield_fwd: 0.0074, rsi_14: 51, composite_score: 78.4, durability_score: 95, cycle_risk: "Low", fcf_ps: 12.1, ntm_eps: 12.27, ebitda_ps: 16.2, net_debt_ps: 1.8, street_pt: 372, bear_mult: 0.88, base_mult: 1.15, bull_mult: 1.3, knife_status: "stabilized", bargain_score: 62, in_watchlist: 1, summary: "Cross-border payment volume and value-added security services deliver 67% operating margins." },
  { symbol: "XOM", name: "Exxon Mobil Corporation", sector: "Energy", industry: "Oil & Gas Integrated", price: 114.6, change_pct: -0.95, pe_fwd: 13.1, peg_fwd: 1.85, price_to_cf: 8.4, eps_growth_fwd: 0.07, perf_3m: -0.04, perf_3y: 0.42, beta_24m: 0.86, yield_fwd: 0.0345, rsi_14: 37, composite_score: 72.5, durability_score: 79, cycle_risk: "Elevated", fcf_ps: 9.2, ntm_eps: 8.75, ebitda_ps: 16.8, net_debt_ps: 5.4, street_pt: 132, bear_mult: 0.82, base_mult: 1.14, bull_mult: 1.34, knife_status: "falling_knife", bargain_score: 74, in_watchlist: 1, summary: "Permian + Guyana low-breakeven barrels fund buybacks even at $65–70 crude." },
  { symbol: "NEE", name: "NextEra Energy, Inc.", sector: "Utilities", industry: "Utilities—Regulated Electric", price: 78.4, change_pct: 0.45, pe_fwd: 19.6, peg_fwd: 2.1, price_to_cf: 14.2, eps_growth_fwd: 0.09, perf_3m: 0.05, perf_3y: 0.14, beta_24m: 0.68, yield_fwd: 0.0285, rsi_14: 49, composite_score: 73.9, durability_score: 83, cycle_risk: "Low", fcf_ps: 3.1, ntm_eps: 4.0, ebitda_ps: 7.4, net_debt_ps: 34.2, street_pt: 91, bear_mult: 0.85, base_mult: 1.16, bull_mult: 1.32, knife_status: "stabilized", bargain_score: 69, in_watchlist: 1, summary: "Hyperscaler baseload power PPA backlog supports 8% annual dividend growth visibility." },
];

const PEER_GROUPS: PtPeerGroupOption[] = [
  { key: "semiconductors", label: "Semiconductors & Compute", scope: "industry", count: 14, median_pe: 28.5, median_pcf: 29.0, median_ev_ebitda: 22.0, median_ev_sales: 9.5, median_p_tbv: 5.2 },
  { key: "software_cloud", label: "Cloud & Platform Software", scope: "industry", count: 18, median_pe: 29.0, median_pcf: 25.5, median_ev_ebitda: 21.0, median_ev_sales: 8.2, median_p_tbv: 4.8 },
  { key: "healthcare_leaders", label: "Biopharma & MedTech", scope: "sector", count: 16, median_pe: 27.5, median_pcf: 28.0, median_ev_ebitda: 20.5, median_ev_sales: 5.8, median_p_tbv: 3.4 },
  { key: "quality_compounders", label: "Quality Compounders", scope: "universe", count: 25, median_pe: 26.0, median_pcf: 24.0, median_ev_ebitda: 18.5, median_ev_sales: 4.5, median_p_tbv: 2.2 },
];

interface CustomPtRecord {
  symbol: string;
  inputs: PtBuilderInputs;
  bear_pt: number;
  final_base_pt: number;
  bull_pt: number;
  upside_pct: number | null;
  asymmetry_rr: number | null;
  updated_at: string;
}

interface AlphaDemoState {
  stocks: StockSummary[];
  notes: Record<string, string>;
  dismissedAlerts: string[];
  settings: SettingsModel;
  scoringHistory: ScoringOverviewResponse["history"];
  holdings: Array<{
    symbol: string;
    shares: number;
    avg_cost: number;
    stop_loss: number | null;
    price_target: number | null;
    target_weight_pct: number | null;
    sleeve: string;
    notes: string;
    updated_at: string;
  }>;
  cash: number;
  cash_apy_pct: number;
  transactions: PortfolioTransactionItem[];
  prebuy: Array<{
    symbol: string;
    stage: string;
    sleeve: string;
    target_entry: number | null;
    stop_loss: number | null;
    price_target: number | null;
    planned_amount: number | null;
    notes: string;
    tranches_filled: number;
    initial_planned_amount: number | null;
    added_at: string;
    updated_at: string;
  }>;
  customPts: Record<string, CustomPtRecord>;
  endgamePlan: EndgamePlan;
  endgameScenarios: EndgameScenarioItem[];
  guides: AcademyGuideItem[];
  copilotCount: number;
}

const DEMO_MARKET_CAPS: Record<string, number> = {
  NVDA: 3.42e12,
  MSFT: 3.25e12,
  GOOG: 2.58e12,
  AVGO: 1.05e12,
  LLY: 7.95e11,
  JPM: 6.95e11,
  COST: 4.05e11,
  ASML: 2.95e11,
  AMZN: 2.38e12,
  V: 6.45e11,
  XOM: 5.05e11,
  NEE: 1.62e11,
};

function seedToStock(s: StockSeedSpec): StockSummary {
  const bear = Math.round(s.price * s.bear_mult * 100) / 100;
  const base = Math.round(s.price * s.base_mult * 100) / 100;
  const bull = Math.round(s.price * s.bull_mult * 100) / 100;
  const upsideRatio = Math.round(((base - s.price) / s.price) * 10000) / 10000;
  const upsidePctDisplay = Math.round(upsideRatio * 1000) / 10;
  const rr = s.price > bear ? Math.round(((base - s.price) / (s.price - bear)) * 100) / 100 : 1.8;
  const tier = s.composite_score >= 80 ? "Strong Buy" : s.composite_score >= 65 ? "Buy" : "Hold";
  return {
    symbol: s.symbol,
    yahoo_symbol: s.symbol,
    name: s.name,
    sector: s.sector,
    industry: s.industry,
    is_benchmark: 0,
    in_watchlist: s.in_watchlist,
    price: s.price,
    change: Math.round(s.price * (s.change_pct / 100) * 100) / 100,
    change_pct: Math.round((s.change_pct / 100) * 10000) / 10000,
    volume: 14_200_000,
    avg_vol: 12_800_000,
    prev_close: Math.round((s.price / (1 + s.change_pct / 100)) * 100) / 100,
    open_price: Math.round(s.price * 0.996 * 100) / 100,
    day_low: Math.round(s.price * 0.985 * 100) / 100,
    day_high: Math.round(s.price * 1.012 * 100) / 100,
    week52_low: Math.round(s.price * 0.72 * 100) / 100,
    week52_high: Math.round(s.price * 1.11 * 100) / 100,
    market_cap: DEMO_MARKET_CAPS[s.symbol] ?? 4.5e11,
    pe_fwd: s.pe_fwd,
    peg_fwd: s.peg_fwd,
    price_to_cf: s.price_to_cf,
    eps_growth_fwd: s.eps_growth_fwd,
    revenue_fwd: 82_000_000_000,
    ebitda_fwd: 36_000_000_000,
    eps_estimate: s.ntm_eps,
    eps_actual: Math.round(s.ntm_eps * 0.92 * 100) / 100,
    perf_3m: s.perf_3m,
    perf_3y: s.perf_3y,
    debt_to_fcf: 0.9,
    total_cash: 28_000_000_000,
    lt_debt_to_cap: 0.18,
    beta_24m: s.beta_24m,
    insider_pct: 0.014,
    short_interest: 0.018,
    yield_ttm: s.yield_fwd,
    yield_fwd: s.yield_fwd,
    yield_4y_avg: Math.max(0, s.yield_fwd * 0.95),
    div_rate_ttm: Math.round(s.price * s.yield_fwd * 100) / 100,
    div_rate_fwd: Math.round(s.price * s.yield_fwd * 100) / 100,
    payout_ratio: 0.22,
    payout_4y_avg: 0.21,
    div_growth_3y: 0.08,
    div_growth_5y: 0.09,
    div_years_growth: 8,
    div_consecutive_years: 8,
    ex_div_date: "2027-01-15",
    payout_date: "2027-02-01",
    div_frequency: "Quarterly",
    rsi_14: s.rsi_14,
    sma_20: Math.round(s.price * 0.988 * 100) / 100,
    sma_50: Math.round(s.price * 0.962 * 100) / 100,
    sma_200: Math.round(s.price * 0.895 * 100) / 100,
    ema_12: Math.round(s.price * 0.992 * 100) / 100,
    ema_26: Math.round(s.price * 0.978 * 100) / 100,
    macd: 1.42,
    macd_signal: 1.05,
    macd_hist: 0.37,
    composite_score: s.composite_score,
    valuation_score: Math.round((s.composite_score - 3) * 10) / 10,
    growth_score: Math.round((s.composite_score + 4) * 10) / 10,
    health_score: s.durability_score,
    technical_score: Math.round((100 - Math.abs(50 - s.rsi_14)) * 0.85 * 10) / 10,
    signal_tier: tier,
    score_breakdown: [
      { pillar: "Valuation", metric: "peg_fwd", label: "Forward PEG", raw_value: s.peg_fwd, display_value: `${s.peg_fwd.toFixed(2)}x`, sub_score: 78, weight_in_pillar: 0.35, contribution: 6.8 },
      { pillar: "Growth", metric: "eps_growth_fwd", label: "Fwd EPS Growth", raw_value: s.eps_growth_fwd, display_value: `${Math.round(s.eps_growth_fwd * 100)}%`, sub_score: 86, weight_in_pillar: 0.4, contribution: 12.2 },
      { pillar: "Health", metric: "debt_to_fcf", label: "Debt / FCF", raw_value: 0.9, display_value: "0.9x", sub_score: 84, weight_in_pillar: 0.35, contribution: 5.5 },
      { pillar: "Technical", metric: "rsi_14", label: "RSI-14", raw_value: s.rsi_14, display_value: String(s.rsi_14), sub_score: 74, weight_in_pillar: 0.3, contribution: 6.2 },
    ],
    top_reasons: [s.summary, `Model base upside +${upsidePctDisplay}% with ${rr}x bear/base asymmetry.`],
    notes: "",
    data_source: "Credenza Demo Fixture",
    universe_pack: "sp500_core",
    next_earnings_date: "2027-01-28",
    score_delta_7d: 1.8,
    rs_vs_spy_3m: Math.round((s.perf_3m - 0.04) * 1000) / 1000,
    bb_squeeze: 0.42,
    rel_volume: 1.12,
    has_recent_form4: s.symbol === "MSFT" || s.symbol === "JPM",
    last_updated: nowIso(),
    ai_verdict: tier === "Strong Buy" ? "Accumulate" : "Hold",
    ai_conviction: "High",
    model_bear_target: bear,
    model_base_target: base,
    model_bull_target: bull,
    model_upside_pct: upsideRatio,
    model_asymmetry_rr: rr,
    cycle_risk_level: s.cycle_risk,
    durability_score: s.durability_score,
    model_updated_at: nowIso(),
    model_pt_is_custom: false,
    bargain_score: s.bargain_score,
    knife_status: s.knife_status,
    knife_label: s.knife_status === "stabilized" ? "Stabilized" : s.knife_status === "falling_knife" ? "Falling Knife" : "Pullback Watch",
    recommended_tranche_label: s.knife_status === "falling_knife" ? "1/3 Starter Only" : "1/2 Tranche",
    tactical_top_trigger: s.bargain_score >= 78 ? "Quality Pullback" : "Trend Leader",
    tactical_triggers: s.bargain_score >= 78 ? ["Quality Pullback", "Support Shelf"] : ["Trend Leader"],
  };
}

function defaultEndgamePlan(alphaValue: number, cash: number): EndgamePlan {
  return {
    primary_name: "Alex",
    primary_age: 44,
    primary_retire_age: 58,
    primary_life_expectancy: 92,
    spouse_name: "Taylor",
    spouse_age: 42,
    spouse_retire_age: 58,
    spouse_life_expectancy: 94,
    filing_status: "mfj",
    state_tax_rate_pct: 5.0,
    accounts: [
      { id: "acc-tax", name: "Sample Alpha Brokerage", account_type: "taxable", owner: "joint", balance: Math.round(alphaValue), cost_basis_pct: 72, annual_contribution: 36000, employer_match: 0, expected_return_pct: 7.5, dividend_yield_pct: 1.4, sync_with_alpha: true },
      { id: "acc-401k", name: "401(k) Traditional", account_type: "traditional", owner: "primary", balance: 420_000, cost_basis_pct: 0, annual_contribution: 23500, employer_match: 9500, expected_return_pct: 7.2, dividend_yield_pct: 1.6, sync_with_alpha: false },
      { id: "acc-roth", name: "Roth IRA Pair", account_type: "roth", owner: "spouse", balance: 185_000, cost_basis_pct: 100, annual_contribution: 14000, employer_match: 0, expected_return_pct: 7.8, dividend_yield_pct: 1.2, sync_with_alpha: false },
      { id: "acc-cash", name: "Barbell T-Bill Cash", account_type: "cash", owner: "joint", balance: Math.round(cash), cost_basis_pct: 100, annual_contribution: 0, employer_match: 0, expected_return_pct: 4.1, dividend_yield_pct: 4.1, sync_with_alpha: true },
    ],
    income_streams: [{ id: "inc-1", name: "Consulting / Side Projects", annual_amount: 18000, start_age: 58, end_age: 63, inflation_adjusted: true, taxable: true }],
    milestones: [{ id: "ms-1", name: "Family Sabbatical Trip", primary_age: 58, amount: 25000, inflation_adjusted: true }],
    primary_ss_fra_monthly: 3250,
    primary_ss_claim_age: 67,
    spouse_ss_fra_monthly: 2650,
    spouse_ss_claim_age: 67,
    ss_cola_pct: 2.3,
    primary_pension_monthly: 0,
    primary_pension_start_age: 65,
    primary_pension_cola_pct: 0,
    primary_pension_survivor_pct: 50,
    spouse_pension_monthly: 0,
    spouse_pension_start_age: 65,
    spouse_pension_cola_pct: 0,
    spouse_pension_survivor_pct: 50,
    home_current_value: 680_000,
    home_cost_basis: 440_000,
    home_mortgage_balance: 210_000,
    home_mortgage_rate_pct: 3.5,
    home_mortgage_years_left: 14,
    home_appreciation_pct: 3.0,
    home_downsize_enabled: false,
    home_downsize_age: 70,
    home_replacement_price_today: 500_000,
    home_selling_cost_pct: 6,
    home_buy_closing_cost_pct: 2.5,
    home_annual_expense_delta_today: -4000,
    base_annual_spending: 108_000,
    go_go_multiplier: 1.05,
    slow_go_age: 75,
    slow_go_multiplier: 0.9,
    no_go_age: 85,
    no_go_multiplier: 0.8,
    pre65_healthcare_per_person: 9000,
    medicare_per_person: 5200,
    inflation_pct: 2.5,
    pre_retire_return_pct: 7.4,
    post_retire_return_pct: 6.2,
    return_volatility_pct: 12.5,
    swr_pct: 4.0,
    withdrawal_strategy: "tax_smart",
    mc_trials: 400,
    stress_year1_crash_pct: 0,
    roth_conversion_bracket_pct: 22,
    roth_conversion_end_age: 72,
    guardrails_enabled: true,
    guardrails_cut_pct: 10,
    guardrails_raise_pct: 10,
    stress_regime: "none",
  };
}

function buildInitialAlphaState(): AlphaDemoState {
  const now = nowIso();
  const stocks = STOCK_SEEDS.map(seedToStock);
  const holdings = [
    { symbol: "NVDA", shares: 540, avg_cost: 124.5, stop_loss: 138.0, price_target: 205.0, target_weight_pct: 17, sleeve: "core", notes: "Core AI compute compounder", updated_at: now },
    { symbol: "MSFT", shares: 185, avg_cost: 396.0, stop_loss: 398.0, price_target: 520.0, target_weight_pct: 16, sleeve: "core", notes: "Cloud & enterprise software anchor", updated_at: now },
    { symbol: "GOOG", shares: 290, avg_cost: 184.0, stop_loss: 185.0, price_target: 255.0, target_weight_pct: 12, sleeve: "core", notes: "Search + GCP re-rating", updated_at: now },
    { symbol: "LLY", shares: 72, avg_cost: 765.0, stop_loss: 760.0, price_target: 1020.0, target_weight_pct: 12, sleeve: "core", notes: "Metabolic pipeline durability", updated_at: now },
    { symbol: "JPM", shares: 195, avg_cost: 214.0, stop_loss: 218.0, price_target: 278.0, target_weight_pct: 10, sleeve: "core", notes: "Financial ballast & dividend", updated_at: now },
    { symbol: "AVGO", shares: 190, avg_cost: 188.0, stop_loss: 192.0, price_target: 265.0, target_weight_pct: 9, sleeve: "swing", notes: "Custom silicon ramp", updated_at: now },
    { symbol: "XOM", shares: 260, avg_cost: 118.5, stop_loss: 102.0, price_target: 132.0, target_weight_pct: 6, sleeve: "turnaround", notes: "Energy inflation hedge", updated_at: now },
  ];
  const cash = 162_450;
  const eqVal = holdings.reduce((s, h) => s + h.shares * (STOCK_SEEDS.find((x) => x.symbol === h.symbol)?.price || 100), 0);

  const settings: SettingsModel = {
    weights: { valuation: 0.25, growth: 0.35, health: 0.2, technical: 0.2 },
    thresholds: { strong_buy: 80, buy: 65, hold: 45 },
    scoring_rules: {
      sector_relative_valuation: true,
      sector_relative_blend: 0.5,
      pt_alignment_enabled: true,
      pt_alignment_max_pts: 5,
      macro_tilt_enabled: true,
      macro_tilt_max_pts: 3,
      falling_knife_guard_enabled: true,
      falling_knife_penalty_pts: 4,
    },
    refresh_interval_minutes: 15,
    guardrails: {
      max_position_pct: 20,
      min_cash_buffer_usd: 150_000,
      min_rr: 1.75,
      endgame_cash_months: 18,
      endgame_irmaa_cliff_usd: 212_000,
    },
    investor_profile: {
      permanent_cash_buffer_usd: 150_000,
      cash_buffer_flexible: true,
      max_holdings: 19,
      max_core_weight_pct: 10,
      max_swing_weight_pct: 5,
      min_position_weight_pct: 2,
      max_sector_weight_pct: 35,
      target_beta_min: 0.85,
      target_beta_max: 1.15,
      min_upside_to_base_pct: 18,
      min_asymmetry_rr: 1.75,
      no_fly_exclusions: ["Chinese ADR", "Tobacco", "Cannabis"],
      playbook_rules: [
        "Preserve $150K permanent barbell safety cash reserve outside staged equity tranches.",
        "Cap portfolio at 19 holdings with core positions <= 10% and swing trades <= 5%.",
        "Require >= 18% upside to Model Base PT and >= 1.75x Bear/Base R/R on new Pre-Buy entries.",
      ],
    },
  };

  const plan = defaultEndgamePlan(eqVal, cash);

  const guides: AcademyGuideItem[] = [
    {
      id: 1,
      slug: "garp-peg-multiple",
      title: "Why Forward PEG Matters for Compounders",
      track: "Valuation",
      level: "Foundations",
      difficulty: "Beginner",
      read_minutes: 4,
      summary: "How dividing Forward P/E by multi-year EPS growth separates fairly valued compounders from growth traps.",
      formula: "Forward PEG = Forward P/E ÷ Forward EPS Growth (%)",
      healthy_range: "1.0x – 1.75x",
      metric_keys: ["peg_fwd", "pe_fwd", "eps_growth_fwd"],
      steps: [
        { title: "Check Growth Durability", detail: "Verify forward EPS growth is backed by revenue & margin expansion, not one-off buybacks." },
        { title: "Pair With Asymmetry R/R", detail: "Combine a sub-1.6x PEG with at least 1.75x bear/base reward-to-risk." },
      ],
      red_flags: [{ mistake: "Chasing peak-cycle low P/E", fix: "Always check normalized 5Y operating margins before buying cyclical lows." }],
      keywords: ["peg", "valuation", "garp"],
      favorite: true,
      is_builtin: true,
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      slug: "barbell-cash-sizing",
      title: "The Barbell Cash & Tranche Playbook",
      track: "Portfolio Risk",
      level: "Alpha Mastery",
      difficulty: "Intermediate",
      read_minutes: 5,
      summary: "Separating your permanent dry-powder buffer from active deployable equity capital.",
      formula: "Deployable Cash = Total Cash − Permanent Safety Buffer",
      healthy_range: ">= 0 before full tranche buys",
      metric_keys: ["model_asymmetry_rr", "beta_24m"],
      steps: [
        { title: "Lock Safety Cash First", detail: "Set your permanent T-Bill/cash buffer in Settings → Investor Playbook." },
        { title: "Respect Knife Guards", detail: "Use 1/3 Starter tranches when price is below falling 20/50-DMAs." },
      ],
      red_flags: [{ mistake: "Averaging down with full size into earnings risk", fix: "Wait for RSI stabilization and positive close-location volume." }],
      keywords: ["cash", "barbell", "tranche", "playbook"],
      favorite: true,
      is_builtin: true,
      created_at: now,
      updated_at: now,
    },
  ];

  return {
    stocks,
    notes: {
      NVDA: "Tracking Blackwell rack margin cadence through Q2FY27.",
      MSFT: "Staged near 50-DMA support; FCF yield improves as capex flattens.",
    },
    dismissedAlerts: [],
    settings,
    scoringHistory: [
      {
        id: 1,
        changed_at: now,
        preset_label: "Growth & GARP (Demo Default)",
        weights: settings.weights,
        thresholds: settings.thresholds,
        refresh_interval_minutes: 15,
        summary: "Initial demo scoring configuration across 12 curated equities.",
        rescored_count: stocks.length,
        tier_counts: { "Strong Buy": 7, Buy: 5, Hold: 0 },
        avg_score: 79.4,
      },
    ],
    holdings,
    cash,
    cash_apy_pct: 4.15,
    transactions: [
      { id: 1, symbol: "NVDA", action: "BUY", shares_delta: 240, price: 118.2, cash_delta: -28368, realized_pnl: null, notes: "Initial core tranche", created_at: "2026-08-12T14:30:00Z" },
      { id: 2, symbol: "META", action: "SELL", shares_delta: -60, price: 612.0, cash_delta: 36720, realized_pnl: 9840, exit_tag: "Target Hit", notes: "Trimmed into strength above bull target", created_at: "2026-10-18T15:10:00Z" },
      { id: 3, symbol: "AMZN", action: "SELL", shares_delta: -85, price: 204.0, cash_delta: 17340, realized_pnl: 3120, exit_tag: "Rebalance", notes: "Rotated into healthcare", created_at: "2026-11-05T14:45:00Z" },
    ],
    prebuy: [
      { symbol: "COST", stage: "ready", sleeve: "core", target_entry: 915, stop_loss: 855, price_target: 1060, planned_amount: 12000, notes: "In buy zone near 50-DMA shelf", tranches_filled: 0, initial_planned_amount: 12000, added_at: "2026-11-28T12:00:00Z", updated_at: now },
      { symbol: "ASML", stage: "pullback", sleeve: "swing", target_entry: 735, stop_loss: 660, price_target: 930, planned_amount: 15000, notes: "Watching EUV order recovery pullback", tranches_filled: 0, initial_planned_amount: 15000, added_at: "2026-12-01T12:00:00Z", updated_at: now },
      { symbol: "AMZN", stage: "researching", sleeve: "core", target_entry: 215, stop_loss: 192, price_target: 272, planned_amount: 10000, notes: "Await 10% AWS margin beat consolidation", tranches_filled: 0, initial_planned_amount: 10000, added_at: "2026-12-04T12:00:00Z", updated_at: now },
      { symbol: "NEE", stage: "ready", sleeve: "core", target_entry: 79, stop_loss: 71, price_target: 92, planned_amount: 8000, notes: "Defensive utility income stabilizer", tranches_filled: 0, initial_planned_amount: 8000, added_at: "2026-12-06T12:00:00Z", updated_at: now },
    ],
    customPts: {},
    endgamePlan: plan,
    endgameScenarios: [
      {
        id: 1,
        name: "Baseline Age-58 Retirement",
        description: "4% SWR, MFJ claiming SS at 67, $108K spending",
        plan,
        created_at: now,
        updated_at: now,
      },
      {
        id: 2,
        name: "Early Bridge Age-55",
        description: "Retire 3 years earlier with higher healthcare bridge",
        plan: { ...plan, primary_retire_age: 55, spouse_retire_age: 55 },
        created_at: now,
        updated_at: now,
      },
    ],
    guides,
    copilotCount: 0,
  };
}

function getAlphaState(): AlphaDemoState {
  return loadSlice("alpha", buildInitialAlphaState);
}

function saveAlphaState(st: AlphaDemoState): void {
  saveSlice("alpha", st);
}

function seedFor(sym: string): StockSeedSpec {
  return STOCK_SEEDS.find((s) => s.symbol === sym.toUpperCase()) ?? STOCK_SEEDS[0];
}

function applyCustomOverlays(st: AlphaDemoState, stock: StockSummary): StockSummary {
  const custom = st.customPts[stock.symbol];
  const note = st.notes[stock.symbol];
  const next = { ...stock, ...(note !== undefined ? { notes: note } : {}) };
  if (custom && stock.price && stock.price > 0) {
    next.model_bear_target = custom.bear_pt;
    next.model_base_target = custom.final_base_pt;
    next.model_bull_target = custom.bull_pt;
    next.model_upside_pct =
      custom.final_base_pt != null
        ? Math.round(((custom.final_base_pt - stock.price) / stock.price) * 10000) / 10000
        : next.model_upside_pct;
    next.model_asymmetry_rr = custom.asymmetry_rr ?? next.model_asymmetry_rr;
    next.model_pt_is_custom = true;
    next.model_updated_at = custom.updated_at;
  }
  return next;
}

function buildChartSeries(symbol: string, lastPrice: number, period: string): ChartSeries {
  const days = period === "1W" ? 7 : period === "1M" ? 22 : period === "3M" ? 63 : period === "6M" ? 126 : period === "5Y" ? 260 : 252;
  const seedHash = symbol.split("").reduce((a, c) => a + c.charCodeAt(0), 0);
  const candles = [];
  const sma20 = [];
  const sma50 = [];
  const sma200 = [];
  const ema12 = [];
  const ema26 = [];
  const rsi14 = [];
  const macd = [];
  const bbUpper = [];
  const bbLower = [];

  // Work backward deterministically so final candle lands near lastPrice
  const closes: number[] = [];
  let p = lastPrice;
  for (let i = 0; i < days; i += 1) {
    closes.unshift(Number(p.toFixed(2)));
    const wave = Math.sin((i + seedHash) * 0.27) * 0.011 + Math.cos((i + seedHash) * 0.11) * 0.007;
    p = Math.max(5, p / (1 + 0.0008 + wave));
  }

  const now = new Date();
  for (let i = 0; i < days; i += 1) {
    const dt = new Date(now.getTime() - (days - 1 - i) * 86_400_000);
    const time = dt.toISOString().slice(0, 10);
    const close = closes[i];
    const open = Number((i > 0 ? closes[i - 1] * (1 + Math.sin(i + seedHash) * 0.003) : close * 0.995).toFixed(2));
    const hi = Number((Math.max(open, close) * 1.011).toFixed(2));
    const lo = Number((Math.min(open, close) * 0.989).toFixed(2));
    candles.push({ time, open, high: hi, low: lo, close, volume: Math.round(9_000_000 + Math.abs(Math.sin(i * 0.7)) * 8_000_000) });

    const avgWindow = (w: number) => {
      const start = Math.max(0, i - w + 1);
      const slice = closes.slice(start, i + 1);
      return Number((slice.reduce((a, b) => a + b, 0) / slice.length).toFixed(2));
    };
    const s20 = avgWindow(20);
    sma20.push({ time, value: s20 });
    sma50.push({ time, value: avgWindow(50) });
    sma200.push({ time, value: avgWindow(200) });
    ema12.push({ time, value: avgWindow(12) });
    ema26.push({ time, value: avgWindow(26) });
    rsi14.push({ time, value: Number((52 + Math.sin((i + seedHash) * 0.35) * 16).toFixed(1)) });
    const mVal = Number(((avgWindow(12) - avgWindow(26)) * 0.85).toFixed(2));
    const sigVal = Number((mVal * 0.78).toFixed(2));
    macd.push({ time, macd: mVal, signal: sigVal, hist: Number((mVal - sigVal).toFixed(2)) });
    bbUpper.push({ time, value: Number((s20 * 1.045).toFixed(2)) });
    bbLower.push({ time, value: Number((s20 * 0.955).toFixed(2)) });
  }

  return { period, candles, sma_20: sma20, sma_50: sma50, sma_200: sma200, ema_12: ema12, ema_26: ema26, rsi_14: rsi14, macd, bb_upper: bbUpper, bb_lower: bbLower };
}

function buildDemoSparkline1W(
  symbol: string,
  price: number,
  dayPct: number
): { sparkline_1w: number[]; change_1w_pct: number | null } {
  const symHash = symbol.split("").reduce((acc, ch) => acc * 31 + ch.charCodeAt(0), 7);
  const drift = ((symHash % 11) - 5) * 0.004 + dayPct * 1.4;
  const sparkline_1w: number[] = [];
  for (let i = 5; i >= 1; i -= 1) {
    const wiggle = Math.sin((symHash + i * 17) * 0.7) * 0.011;
    const factor = 1 - drift * (i / 5) + wiggle;
    sparkline_1w.push(Math.round(Math.max(0.01, price * factor) * 10000) / 10000);
  }
  sparkline_1w.push(Math.round(price * 10000) / 10000);
  const change_1w_pct =
    sparkline_1w[0] > 0
      ? Math.round(((sparkline_1w[sparkline_1w.length - 1] - sparkline_1w[0]) / sparkline_1w[0]) * 1e6) / 1e6
      : null;
  return { sparkline_1w, change_1w_pct };
}

function buildPortfolioSummary(st: AlphaDemoState): PortfolioSummaryResponse {
  const profile = st.settings.investor_profile!;
  const items: PortfolioHoldingItem[] = st.holdings.map((h) => {
    const baseStock = st.stocks.find((s) => s.symbol === h.symbol) ?? seedToStock(seedFor(h.symbol));
    const stock = applyCustomOverlays(st, baseStock);
    const price = stock.price ?? h.avg_cost;
    const market_value = Math.round(h.shares * price * 100) / 100;
    const cost_basis = Math.round(h.shares * h.avg_cost * 100) / 100;
    const total_pnl = Math.round((market_value - cost_basis) * 100) / 100;
    const total_pnl_pct = cost_basis > 0 ? Math.round((total_pnl / cost_basis) * 10000) / 10000 : 0;
    const day_pnl = Math.round(market_value * (stock.change_pct ?? 0) * 100) / 100;
    const annual_dividend = Math.round(h.shares * (stock.div_rate_fwd ?? 0) * 100) / 100;
    const stop_dist = h.stop_loss && price > 0 ? Math.round(((h.stop_loss - price) / price) * 10000) / 10000 : null;
    const meetsHurdle =
      (stock.model_upside_pct ?? 0) * 100 >= profile.min_upside_to_base_pct &&
      (stock.model_asymmetry_rr ?? 0) >= profile.min_asymmetry_rr;
    const { sparkline_1w, change_1w_pct } = buildDemoSparkline1W(
      h.symbol,
      price,
      stock.change_pct ?? 0
    );

    return {
      symbol: h.symbol,
      name: stock.name,
      sector: stock.sector,
      shares: h.shares,
      avg_cost: h.avg_cost,
      stop_loss: h.stop_loss,
      price_target: h.price_target,
      target_weight_pct: h.target_weight_pct,
      sleeve: h.sleeve || "core",
      weight_drift_pct: 0,
      rebalance_delta_usd: 0,
      stop_distance_pct: stop_dist,
      target_distance_pct: h.price_target && price > 0 ? Math.round(((h.price_target - price) / price) * 10000) / 10000 : null,
      risk_flags: [],
      no_fly_matches: [],
      notes: h.notes,
      price,
      change: stock.change,
      change_pct: stock.change_pct,
      change_1w_pct,
      sparkline_1w,
      market_value,
      cost_basis,
      total_pnl,
      total_pnl_pct,
      day_pnl,
      day_pnl_pct: stock.change_pct,
      weight_pct: 0,
      annual_dividend,
      yield_fwd: stock.yield_fwd,
      ex_div_date: stock.ex_div_date,
      payout_date: stock.payout_date,
      div_frequency: "Quarterly",
      beta_24m: stock.beta_24m,
      composite_score: stock.composite_score,
      signal_tier: stock.signal_tier,
      score_delta_7d: stock.score_delta_7d,
      rsi_14: stock.rsi_14,
      next_earnings_date: stock.next_earnings_date,
      ai_verdict: stock.ai_verdict,
      ai_conviction: stock.ai_conviction,
      model_bear_target: stock.model_bear_target,
      model_base_target: stock.model_base_target,
      model_bull_target: stock.model_bull_target,
      model_upside_pct: stock.model_upside_pct,
      model_asymmetry_rr: stock.model_asymmetry_rr,
      cycle_risk_level: stock.cycle_risk_level,
      durability_score: stock.durability_score,
      model_pt_is_custom: stock.model_pt_is_custom,
      meets_buy_hurdle: meetsHurdle,
      hurdle_note: meetsHurdle ? "Clears upside & R/R hurdle" : `Below ${profile.min_upside_to_base_pct}% upside or ${profile.min_asymmetry_rr}x R/R`,
      market_state: "REGULAR",
      bargain_score: stock.bargain_score,
      knife_status: stock.knife_status,
      knife_label: stock.knife_label,
      recommended_tranche_label: stock.recommended_tranche_label,
      tactical_top_trigger: stock.tactical_top_trigger,
      tactical_triggers: stock.tactical_triggers,
      updated_at: h.updated_at,
    };
  });

  const equities_value = items.reduce((s, x) => s + x.market_value, 0);
  const total_value = equities_value + st.cash;
  const total_cost = items.reduce((s, x) => s + x.cost_basis, 0);
  const day_pnl = items.reduce((s, x) => s + x.day_pnl, 0);
  const total_pnl = equities_value - total_cost;
  const annual_dividend = items.reduce((s, x) => s + x.annual_dividend, 0);
  const annual_cash_interest = Math.round(st.cash * (st.cash_apy_pct / 100) * 100) / 100;

  const sectorMap = new Map<string, { value: number; count: number }>();
  for (const it of items) {
    it.weight_pct = total_value > 0 ? Math.round((it.market_value / total_value) * 10000) / 100 : 0;
    if (it.target_weight_pct != null) {
      it.weight_drift_pct = Math.round((it.weight_pct - it.target_weight_pct) * 100) / 100;
      it.rebalance_delta_usd = Math.round((it.target_weight_pct / 100) * total_value - it.market_value);
    }
    const sec = it.sector || "Other";
    const prev = sectorMap.get(sec) || { value: 0, count: 0 };
    sectorMap.set(sec, { value: prev.value + it.market_value, count: prev.count + 1 });
  }

  const sector_weights = Array.from(sectorMap.entries())
    .map(([sector, v]) => ({
      sector,
      value: Math.round(v.value * 100) / 100,
      weight_pct: total_value > 0 ? Math.round((v.value / total_value) * 10000) / 100 : 0,
      count: v.count,
    }))
    .sort((a, b) => b.value - a.value);

  const maxHoldings = profile.max_holdings ?? 19;
  const maxCoreWeight = profile.max_core_weight_pct ?? 10;
  const maxSwingWeight = profile.max_swing_weight_pct ?? 5;
  const minPosWeight = profile.min_position_weight_pct ?? 2;
  const cashBufferFlexible = profile.cash_buffer_flexible ?? true;
  const holdingsCapStatus =
    items.length >= maxHoldings ? "at_or_over_cap" : items.length >= Math.max(1, maxHoldings - 2) ? "near_cap" : "ok";
  const position_cap_breaches = items
    .filter((it) => it.weight_pct > (it.sleeve === "swing" ? maxSwingWeight : maxCoreWeight))
    .map((it) => it.symbol);
  const sub_floor_positions = items
    .filter((it) => it.weight_pct > 0 && it.weight_pct < minPosWeight)
    .map((it) => it.symbol);

  const sector_cap_breaches = sector_weights
    .filter((sw) => sw.weight_pct > profile.max_sector_weight_pct)
    .map((sw) => `${sw.sector} (${sw.weight_pct.toFixed(1)}% > ${profile.max_sector_weight_pct}%)`);

  const weighted_beta =
    equities_value > 0
      ? Math.round(items.reduce((s, it) => s + (it.beta_24m ?? 1) * (it.market_value / total_value), 0) * 100) / 100
      : 0;
  const weighted_score =
    equities_value > 0
      ? Math.round(items.reduce((s, it) => s + (it.composite_score ?? 75) * (it.market_value / equities_value), 0) * 10) / 10
      : 0;

  const deployable_cash_usd = Math.max(0, Math.round(st.cash - profile.permanent_cash_buffer_usd));
  const beta_band_status =
    weighted_beta < profile.target_beta_min ? "below" : weighted_beta > profile.target_beta_max ? "above" : "in_band";

  const bear_case_value = Math.round(st.cash + items.reduce((s, it) => s + it.shares * (it.model_bear_target ?? it.price ?? 0), 0));
  const base_case_value = Math.round(st.cash + items.reduce((s, it) => s + it.shares * (it.model_base_target ?? it.price ?? 0), 0));

  return {
    holdings: items,
    cash: st.cash,
    cash_apy_pct: st.cash_apy_pct,
    annual_cash_interest,
    total_annual_income: Math.round((annual_dividend + annual_cash_interest) * 100) / 100,
    equities_value: Math.round(equities_value * 100) / 100,
    total_value: Math.round(total_value * 100) / 100,
    total_cost: Math.round(total_cost * 100) / 100,
    day_pnl: Math.round(day_pnl * 100) / 100,
    day_pnl_pct: total_value > 0 ? Math.round((day_pnl / total_value) * 10000) / 10000 : 0,
    equities_day_pnl_pct: equities_value > 0 ? Math.round((day_pnl / equities_value) * 10000) / 10000 : 0,
    total_pnl: Math.round(total_pnl * 100) / 100,
    total_pnl_pct: total_cost > 0 ? Math.round((total_pnl / total_cost) * 10000) / 10000 : 0,
    realized_pnl_total: st.transactions.reduce((s, t) => s + (t.realized_pnl ?? 0), 0),
    total_return_with_realized: Math.round((total_pnl + st.transactions.reduce((s, t) => s + (t.realized_pnl ?? 0), 0)) * 100) / 100,
    annual_dividend: Math.round(annual_dividend * 100) / 100,
    portfolio_yield: total_value > 0 ? Math.round((annual_dividend / total_value) * 10000) / 10000 : 0,
    weighted_score,
    weighted_beta,
    sector_weights,
    concentration_hhi: 1450,
    max_position_weight_pct: items.reduce((m, it) => Math.max(m, it.weight_pct), 0),
    bear_case_value,
    bear_case_drawdown_pct: total_value > 0 ? Math.round(((bear_case_value - total_value) / total_value) * 10000) / 100 : 0,
    base_case_value,
    base_case_upside_pct: total_value > 0 ? Math.round(((base_case_value - total_value) / total_value) * 10000) / 100 : 0,
    stress_spy_down_15_pnl: Math.round(-equities_value * 0.15 * Math.max(0.5, weighted_beta)),
    upcoming_dividends: items.filter((i) => i.annual_dividend > 50).map((i) => ({
      symbol: i.symbol,
      name: i.name,
      shares: i.shares,
      ex_div_date: i.ex_div_date,
      payout_date: i.payout_date,
      div_frequency: "Quarterly",
      div_rate_fwd: i.annual_dividend / Math.max(1, i.shares),
      yield_fwd: i.yield_fwd,
      annual_dividend: i.annual_dividend,
      est_next_payout: Math.round((i.annual_dividend / 4) * 100) / 100,
      days_until_ex: 28,
    })),
    recent_transactions: st.transactions,
    day_pnl_label: "Day P&L",
    permanent_cash_buffer_usd: profile.permanent_cash_buffer_usd,
    cash_buffer_flexible: cashBufferFlexible,
    deployable_cash_usd,
    max_holdings: maxHoldings,
    holdings_cap_status: holdingsCapStatus,
    max_core_weight_pct: maxCoreWeight,
    max_swing_weight_pct: maxSwingWeight,
    min_position_weight_pct: minPosWeight,
    position_cap_breaches,
    sub_floor_positions,
    no_fly_breaches: [],
    max_sector_weight_pct: profile.max_sector_weight_pct,
    sector_cap_breaches,
    target_beta_min: profile.target_beta_min,
    target_beta_max: profile.target_beta_max,
    beta_band_status,
  };
}

function buildPreBuySummary(st: AlphaDemoState): PreBuySummaryResponse {
  const profile = st.settings.investor_profile!;
  const heldSet = new Set(st.holdings.map((h) => h.symbol));
  const items: PreBuyItem[] = st.prebuy.map((pb) => {
    const baseStock = st.stocks.find((s) => s.symbol === pb.symbol) ?? seedToStock(seedFor(pb.symbol));
    const stock = applyCustomOverlays(st, baseStock);
    const price = stock.price ?? pb.target_entry ?? 100;
    const target = pb.target_entry ?? price;
    const pctToEntry = target > 0 ? Math.round(((price - target) / target) * 10000) / 100 : null;
    const inZone = pb.target_entry != null && price <= pb.target_entry * 1.005;
    const nearZone = !inZone && pb.target_entry != null && price <= pb.target_entry * 1.03;
    const upside = stock.model_upside_pct ?? 0;
    const rr = stock.model_asymmetry_rr ?? 0;
    const meetsHurdle = upside >= profile.min_upside_to_base_pct && rr >= profile.min_asymmetry_rr;
    const { sparkline_1w: sparkline1w, change_1w_pct: change1wPct } = buildDemoSparkline1W(
      pb.symbol,
      price,
      stock.change_pct ?? 0
    );
    return {
      symbol: pb.symbol,
      name: stock.name,
      sector: stock.sector,
      stage: pb.stage,
      sleeve: pb.sleeve || "core",
      target_entry: pb.target_entry,
      stop_loss: pb.stop_loss,
      price_target: pb.price_target ?? stock.model_base_target ?? null,
      planned_amount: pb.planned_amount,
      notes: pb.notes,
      tranches_filled: pb.tranches_filled,
      initial_planned_amount: pb.initial_planned_amount,
      price,
      change: stock.change,
      change_pct: stock.change_pct,
      change_1w_pct: change1wPct,
      sparkline_1w: sparkline1w,
      sma_20: stock.sma_20,
      sma_50: stock.sma_50,
      sma_200: stock.sma_200,
      composite_score: stock.composite_score,
      signal_tier: stock.signal_tier,
      score_delta_7d: stock.score_delta_7d,
      rsi_14: stock.rsi_14,
      pe_fwd: stock.pe_fwd,
      peg_fwd: stock.peg_fwd,
      yield_fwd: stock.yield_fwd,
      beta_24m: stock.beta_24m,
      next_earnings_date: stock.next_earnings_date,
      in_portfolio: heldSet.has(pb.symbol),
      pct_to_entry: pctToEntry,
      in_buy_zone: inZone,
      near_buy_zone: nearZone,
      reward_risk: rr,
      est_shares: pb.planned_amount && price > 0 ? Math.floor(pb.planned_amount / price) : null,
      earnings_days: 34,
      earnings_soon: false,
      days_staged: 10,
      is_stale: false,
      knife_status: stock.knife_status,
      knife_label: stock.knife_label,
      bargain_score: stock.bargain_score,
      recommended_tranche_fraction: stock.knife_status === "falling_knife" ? 0.33 : 0.5,
      recommended_tranche_label: stock.recommended_tranche_label,
      should_warn_full_size: stock.knife_status === "falling_knife",
      ai_verdict: stock.ai_verdict,
      ai_conviction: stock.ai_conviction,
      model_bear_target: stock.model_bear_target,
      model_base_target: stock.model_base_target,
      model_bull_target: stock.model_bull_target,
      model_upside_pct: upside,
      model_asymmetry_rr: rr,
      cycle_risk_level: stock.cycle_risk_level,
      durability_score: stock.durability_score,
      model_pt_is_custom: stock.model_pt_is_custom,
      meets_buy_hurdle: meetsHurdle,
      hurdle_note: meetsHurdle ? `Meets >=${profile.min_upside_to_base_pct}% upside & ${profile.min_asymmetry_rr}x R/R` : `Needs ${profile.min_upside_to_base_pct}%+ upside / ${profile.min_asymmetry_rr}x+ R/R`,
      no_fly_matches: [],
      added_at: pb.added_at,
      updated_at: pb.updated_at,
    };
  });

  const deployable = Math.max(0, st.cash - profile.permanent_cash_buffer_usd);
  const total_planned_amount = items.reduce((s, it) => s + (it.planned_amount || 0), 0);
  const maxHoldings = profile.max_holdings ?? 19;
  const holdingsCount = st.holdings.length;
  const holdingsCapStatus =
    holdingsCount >= maxHoldings ? "at_or_over_cap" : holdingsCount >= Math.max(1, maxHoldings - 2) ? "near_cap" : "ok";

  return {
    items,
    total_count: items.length,
    ready_count: items.filter((i) => i.stage === "ready").length,
    pullback_count: items.filter((i) => i.stage === "pullback").length,
    researching_count: items.filter((i) => i.stage === "researching").length,
    in_buy_zone_count: items.filter((i) => i.in_buy_zone).length,
    near_buy_zone_count: items.filter((i) => i.near_buy_zone).length,
    stale_count: 0,
    earnings_warning_count: 0,
    portfolio_cash: st.cash,
    permanent_cash_buffer_usd: profile.permanent_cash_buffer_usd,
    deployable_cash_usd: deployable,
    min_upside_to_base_pct: profile.min_upside_to_base_pct,
    min_asymmetry_rr: profile.min_asymmetry_rr,
    total_planned_amount,
    cash_remaining_after_plan: deployable - total_planned_amount,
    no_fly_count: 0,
    holdings_count: holdingsCount,
    max_holdings: maxHoldings,
    holdings_cap_status: holdingsCapStatus,
    max_core_weight_pct: profile.max_core_weight_pct ?? 10,
    max_swing_weight_pct: profile.max_swing_weight_pct ?? 5,
    min_position_weight_pct: profile.min_position_weight_pct ?? 2,
    max_sector_weight_pct: profile.max_sector_weight_pct ?? 35,
    cash_buffer_flexible: profile.cash_buffer_flexible ?? true,
    tactical_regime: "Constructive / Selective",
    tactical_score: 28,
    discovery_candidates: [
      {
        symbol: "GOOG",
        name: "Alphabet Inc.",
        sector: "Communication Services",
        price: 212.6,
        change_pct: -0.0065,
        composite_score: 81.9,
        signal_tier: "Strong Buy",
        bargain_score: 79,
        knife_status: "pullback_watch",
        knife_label: "Pullback Watch",
        recommended_tranche_label: "1/2 Tranche",
        model_upside_pct: 0.19,
        model_asymmetry_rr: 1.9,
        headline_reason: "High GARP score on minor pullback to 20-DMA.",
      },
    ],
  };
}

function simulateDemoSwap(st: AlphaDemoState, req: PortfolioSwapSimulateRequest): PortfolioSwapSimulateResponse {
  const summary = buildPortfolioSummary(st);
  const profile = st.settings.investor_profile!;
  const maxHoldings = profile.max_holdings ?? 19;
  const maxCore = profile.max_core_weight_pct ?? 10;
  const maxSwing = profile.max_swing_weight_pct ?? 5;
  const minPos = profile.min_position_weight_pct ?? 2;
  const maxSector = profile.max_sector_weight_pct ?? 35;
  const cashBuffer = profile.permanent_cash_buffer_usd ?? 0;
  const cashFlexible = profile.cash_buffer_flexible ?? true;

  const buySym = (req.buy_symbol || "NVDA").trim().toUpperCase();
  const baseStock = st.stocks.find((s) => s.symbol === buySym) ?? seedToStock(seedFor(buySym));
  const buyStock = applyCustomOverlays(st, baseStock);
  const buyPrice = Math.max(0.01, req.buy_price && req.buy_price > 0 ? req.buy_price : buyStock.price ?? 100);
  const prebuyItem = st.prebuy.find((p) => p.symbol === buySym);
  const buySleeve = String(req.buy_sleeve || prebuyItem?.sleeve || "core").toLowerCase();

  let buyShares = req.buy_shares && req.buy_shares > 0 ? Math.round(req.buy_shares * 10000) / 10000 : 0;
  if (buyShares <= 0) {
    const targetAmt = req.buy_amount_usd && req.buy_amount_usd > 0 ? req.buy_amount_usd : prebuyItem?.planned_amount ?? 10_000;
    buyShares = Math.round((targetAmt / buyPrice) * 10000) / 10000;
  }
  const buyCostUsd = Math.round(buyShares * buyPrice * 100) / 100;

  const holdingMap = new Map(summary.holdings.map((h) => [h.symbol, h]));
  const totalBefore = Math.max(1, summary.total_value);
  const legBySym = new Map(req.funding_legs.map((l) => [l.symbol.toUpperCase(), l]));
  const funding_legs: SwapFundingLegPreview[] = [];

  for (const leg of req.funding_legs) {
    const h = holdingMap.get(leg.symbol.toUpperCase());
    if (!h) continue;
    const sellPrice = leg.price && leg.price > 0 ? leg.price : h.price ?? h.avg_cost;
    let sellShares = 0;
    if (leg.mode === "full_exit") {
      sellShares = h.shares;
    } else if (leg.shares && leg.shares > 0) {
      sellShares = Math.min(h.shares, leg.shares);
    } else if (leg.trim_usd && leg.trim_usd > 0 && sellPrice > 0) {
      sellShares = Math.min(h.shares, Math.round((leg.trim_usd / sellPrice) * 10000) / 10000);
    } else {
      sellShares = Math.round(h.shares * 0.5 * 10000) / 10000;
    }
    const proceeds = Math.round(sellShares * sellPrice * 100) / 100;
    const realized = Math.round((sellPrice - h.avg_cost) * sellShares * 100) / 100;
    const remShares = Math.max(0, Math.round((h.shares - sellShares) * 10000) / 10000);
    funding_legs.push({
      symbol: h.symbol,
      mode: remShares <= 0.0001 ? "full_exit" : leg.mode,
      held_shares: h.shares,
      sell_shares: sellShares,
      remaining_shares: remShares,
      price: sellPrice,
      proceeds_usd: proceeds,
      realized_pnl_usd: realized,
      weight_before_pct: h.weight_pct,
      weight_after_pct: Math.round(((remShares * sellPrice) / totalBefore) * 10000) / 100,
      sector: h.sector || "Other",
    });
  }

  const totalProceeds = Math.round(funding_legs.reduce((s, l) => s + l.proceeds_usd, 0) * 100) / 100;
  const estRealized = Math.round(funding_legs.reduce((s, l) => s + l.realized_pnl_usd, 0) * 100) / 100;
  const netCashDelta = Math.round((totalProceeds - buyCostUsd) * 100) / 100;
  const cashAfter = Math.round((summary.cash + netCashDelta) * 100) / 100;
  const totalAfter = Math.max(1, summary.total_value + totalProceeds - totalProceeds); // MV neutral except cash delta offsets equity change

  const existingBuy = holdingMap.get(buySym);
  const fullExitSet = new Set(funding_legs.filter((l) => l.remaining_shares <= 0.0001).map((l) => l.symbol));
  const holdingsCountBefore = summary.holdings.length;
  const holdingsCountAfter = holdingsCountBefore - fullExitSet.size + (existingBuy ? 0 : 1);

  const buyValBefore = existingBuy?.market_value ?? 0;
  const buyValAfter = buyValBefore + buyCostUsd;
  const buyWeightBefore = Math.round((buyValBefore / totalBefore) * 10000) / 100;
  const buyWeightAfter = Math.round((buyValAfter / totalAfter) * 10000) / 100;
  const buyCapPct = buySleeve === "swing" ? maxSwing : maxCore;

  const buySec = buyStock.sector || "Other";
  const secValBefore = summary.holdings.filter((h) => (h.sector || "Other") === buySec).reduce((s, h) => s + h.market_value, 0);
  const secSellUsd = funding_legs.filter((l) => l.sector === buySec).reduce((s, l) => s + l.proceeds_usd, 0);
  const buySecWeightBefore = Math.round((secValBefore / totalBefore) * 10000) / 100;
  const buySecWeightAfter = Math.round(((secValBefore - secSellUsd + buyCostUsd) / totalAfter) * 10000) / 100;

  const warnings: SwapWarningItem[] = [];
  if (holdingsCountAfter > maxHoldings) {
    warnings.push({
      code: "holdings_cap",
      severity: "warning",
      title: `Exceeds ${maxHoldings}-stock cap (${holdingsCountAfter}/${maxHoldings})`,
      detail: "Pair this entry with a Full Exit to stay one-in / one-out under your Playbook cap.",
    });
  }
  if (buyWeightAfter > buyCapPct) {
    warnings.push({
      code: "position_cap",
      severity: "warning",
      title: `${buySym} ${buyWeightAfter.toFixed(1)}% exceeds ${buyCapPct}% ${buySleeve} cap`,
      detail: `Trim buy size slightly or classify sleeve accordingly.`,
    });
  }
  if (buySecWeightAfter > maxSector) {
    warnings.push({
      code: "sector_cap",
      severity: "warning",
      title: `${buySec} sector reaches ${buySecWeightAfter.toFixed(1)}% (> ${maxSector}%)`,
      detail: `Consider funding from an overweight ${buySec} holding.`,
    });
  }
  if (cashAfter < cashBuffer) {
    warnings.push({
      code: "cash_buffer",
      severity: cashAfter < 0 ? "critical" : "warning",
      title: `Cash reserve dips below $${Math.round(cashBuffer).toLocaleString("en-US")}`,
      detail: cashFlexible ? "Soft buffer dip allowed under flexible reserve mode." : "Fund more from existing holdings to keep reserve intact.",
    });
  }

  const candidates: SwapSuggestedCandidate[] = summary.holdings
    .filter((h) => h.symbol !== buySym && !legBySym.has(h.symbol))
    .map((h) => {
      const cap = h.sleeve === "swing" ? maxSwing : maxCore;
      const trimTargetVal = (cap / 100) * summary.total_value;
      const excessUsd = Math.max(0, h.market_value - trimTargetVal);
      const trimShares = h.price && h.price > 0 && excessUsd > 0 ? Math.min(h.shares, Math.round((excessUsd / h.price) * 100) / 100) : null;
      return {
        symbol: h.symbol,
        name: h.name,
        sector: h.sector,
        sleeve: h.sleeve || "core",
        shares: h.shares,
        price: h.price ?? h.avg_cost,
        market_value: h.market_value,
        weight_pct: h.weight_pct,
        cap_pct: cap,
        composite_score: h.composite_score,
        model_upside_pct: h.model_upside_pct,
        macro_sector_stance: h.macro_sector_stance,
        no_fly_matches: h.no_fly_matches ?? [],
        recommended_mode: h.weight_pct > cap ? "trim" : "full_exit",
        recommended_trim_shares: trimShares,
        recommended_trim_usd: excessUsd > 0 ? Math.round(excessUsd) : null,
        reason: h.weight_pct > cap ? `Overweight (${h.weight_pct.toFixed(1)}% vs ${cap}% cap)` : h.weight_pct < minPos ? `Small weight (${h.weight_pct.toFixed(1)}% < ${minPos}%)` : `Score ${h.composite_score ?? "--"} · Upside ${h.model_upside_pct ?? "--"}%`,
      };
    });

  const suggested_trims = candidates
    .filter((c) => c.weight_pct > c.cap_pct)
    .sort((a, b) => (b.weight_pct - b.cap_pct) - (a.weight_pct - a.cap_pct));
  const suggested_full_exits = candidates
    .map((c) => ({ ...c, recommended_mode: "full_exit" as const }))
    .sort((a, b) => (a.composite_score ?? 999) - (b.composite_score ?? 999));

  return {
    buy_symbol: buySym,
    buy_name: buyStock.name,
    buy_sector: buyStock.sector,
    buy_sleeve: buySleeve,
    buy_price: buyPrice,
    buy_shares: buyShares,
    buy_cost_usd: buyCostUsd,
    buy_already_held: Boolean(existingBuy),
    buy_composite_score: buyStock.composite_score,
    buy_model_upside_pct: buyStock.model_upside_pct,
    buy_macro_sector_stance: "neutral",
    buy_no_fly_matches: [],
    funding_legs,
    total_proceeds_usd: totalProceeds,
    net_cash_delta_usd: netCashDelta,
    estimated_realized_pnl_usd: estRealized,
    holdings_count_before: holdingsCountBefore,
    holdings_count_after: holdingsCountAfter,
    max_holdings: maxHoldings,
    cash_before: summary.cash,
    cash_after: cashAfter,
    cash_buffer_usd: cashBuffer,
    cash_buffer_flexible: cashFlexible,
    deployable_cash_before: Math.round((summary.cash - cashBuffer) * 100) / 100,
    deployable_cash_after: Math.round((cashAfter - cashBuffer) * 100) / 100,
    buy_weight_before_pct: buyWeightBefore,
    buy_weight_after_pct: buyWeightAfter,
    buy_cap_pct: buyCapPct,
    min_position_weight_pct: minPos,
    buy_sector_weight_before_pct: buySecWeightBefore,
    buy_sector_weight_after_pct: buySecWeightAfter,
    max_sector_weight_pct: maxSector,
    weighted_beta_before: summary.weighted_beta,
    weighted_beta_after: summary.weighted_beta,
    target_beta_min: profile.target_beta_min ?? 0.85,
    target_beta_max: profile.target_beta_max ?? 1.15,
    weighted_score_before: summary.weighted_score,
    weighted_score_after: summary.weighted_score,
    tailwind_weight_before_pct: 0,
    tailwind_weight_after_pct: 0,
    headwind_weight_before_pct: 0,
    headwind_weight_after_pct: 0,
    warnings,
    suggested_full_exits,
    suggested_trims,
  };
}

function demoArchetypeForSeed(seed: StockSeedSpec): {
  key: string;
  label: string;
  reason: string;
} {
  const sec = seed.sector.toLowerCase();
  if (sec.includes("financial") && !seed.industry.toLowerCase().includes("credit services")) {
    return {
      key: "financials",
      label: "Financials / Banks",
      reason: "Financial institution: weighted 80% Forward P/E + 20% Street Consensus.",
    };
  }
  if (seed.cycle_risk === "Elevated" || sec === "energy" || seed.industry.toLowerCase().includes("semiconductor")) {
    return {
      key: "cyclical",
      label: "Cyclical / Industrial",
      reason: "Cyclical profile: emphasizes mid-cycle EV/EBITDA (35%) and Forward P/E (30%).",
    };
  }
  if (sec === "utilities" || sec === "consumer defensive") {
    return {
      key: "defensive_income",
      label: "Defensive / Income",
      reason: "Defensive income profile: tighter bear/bull spreads around cash flows.",
    };
  }
  return {
    key: "compounder_garp",
    label: "Compounder / GARP",
    reason: "Balanced GARP blend across FCF Multiple, Forward P/E, EV/EBITDA, and Street.",
  };
}

function buildPtBuilderContext(st: AlphaDemoState, symbol: string): PtBuilderContextResponse {
  const sym = symbol.toUpperCase();
  const seed = seedFor(sym);
  const stock = applyCustomOverlays(st, st.stocks.find((s) => s.symbol === sym) ?? seedToStock(seed));
  const price = stock.price ?? seed.price;
  const rawGroup = seed.sector === "Technology" ? PEER_GROUPS[0] : seed.sector === "Healthcare" ? PEER_GROUPS[2] : PEER_GROUPS[3];
  const arch = demoArchetypeForSeed(seed);
  const fcfMult = Math.round((price / Math.max(0.5, seed.fcf_ps)) * 1.18 * 10) / 10;
  const peMult = Math.round(seed.pe_fwd * 1.15 * 10) / 10;
  const evMult = Math.round(((price + seed.net_debt_ps) / Math.max(0.5, seed.ebitda_ps)) * 1.16 * 10) / 10;
  const revPs = Math.round(Math.max(1.5, seed.ebitda_ps * 2.8) * 100) / 100;
  const tbvPs = Math.round(Math.max(2.0, price / Math.max(1.2, rawGroup.median_p_tbv ?? 2.2)) * 100) / 100;
  const sbcPs = seed.sector === "Technology" ? Math.round(seed.fcf_ps * 0.22 * 100) / 100 : Math.round(seed.fcf_ps * 0.06 * 100) / 100;
  const sbcPct = Math.round((sbcPs / Math.max(0.1, seed.fcf_ps)) * 1000) / 10;
  const evsMult = rawGroup.median_ev_sales ?? 5.0;
  const ptbvMult = rawGroup.median_p_tbv ?? 2.2;
  const archPresets = [
    {
      key: "compounder_garp",
      label: "Compounder / GARP",
      description: "Balanced 40% FCF / 35% P/E / 15% EV-EBITDA / 10% Street.",
      methods: [
        { id: "fcf_multiple", label: "FCF Multiple", enabled: true, weight: 40, target_multiple: fcfMult },
        { id: "forward_pe", label: "Forward P/E", enabled: true, weight: 35, target_multiple: peMult },
        { id: "ev_ebitda", label: "EV / EBITDA", enabled: true, weight: 15, target_multiple: evMult },
        { id: "ev_sales", label: "EV / Sales", enabled: false, weight: 0, target_multiple: evsMult },
        { id: "p_tbv", label: "P / TBV", enabled: false, weight: 0, target_multiple: ptbvMult },
        { id: "street_anchor", label: "Street Consensus", enabled: true, weight: 10, target_multiple: null },
      ],
      recommended_bear_spread_pct: 20,
      recommended_bull_spread_pct: 22,
    },
    {
      key: "cyclical",
      label: "Cyclical",
      description: "35% EV/EBITDA / 30% P/E / 25% FCF / 10% Street for cyclical cash flows.",
      methods: [
        { id: "fcf_multiple", label: "FCF Multiple", enabled: true, weight: 25, target_multiple: Math.round(fcfMult * 0.9 * 10) / 10 },
        { id: "forward_pe", label: "Forward P/E", enabled: true, weight: 30, target_multiple: Math.round(peMult * 0.9 * 10) / 10 },
        { id: "ev_ebitda", label: "EV / EBITDA", enabled: true, weight: 35, target_multiple: evMult },
        { id: "ev_sales", label: "EV / Sales", enabled: false, weight: 0, target_multiple: evsMult },
        { id: "p_tbv", label: "P / TBV", enabled: false, weight: 0, target_multiple: ptbvMult },
        { id: "street_anchor", label: "Street Consensus", enabled: true, weight: 10, target_multiple: null },
      ],
      recommended_bear_spread_pct: 24,
      recommended_bull_spread_pct: 22,
    },
    {
      key: "financials",
      label: "Financials / Banks",
      description: "Disables EV/EBITDA & FCF; weights 55% Forward P/E + 30% P/TBV + 15% Street.",
      methods: [
        { id: "fcf_multiple", label: "FCF Multiple", enabled: false, weight: 0, target_multiple: fcfMult },
        { id: "forward_pe", label: "Forward P/E", enabled: true, weight: 55, target_multiple: peMult },
        { id: "ev_ebitda", label: "EV / EBITDA", enabled: false, weight: 0, target_multiple: evMult },
        { id: "ev_sales", label: "EV / Sales", enabled: false, weight: 0, target_multiple: evsMult },
        { id: "p_tbv", label: "P / TBV", enabled: true, weight: 30, target_multiple: ptbvMult },
        { id: "street_anchor", label: "Street Consensus", enabled: true, weight: 15, target_multiple: null },
      ],
      recommended_bear_spread_pct: 18,
      recommended_bull_spread_pct: 20,
    },
    {
      key: "defensive_income",
      label: "Defensive / Income",
      description: "Balanced defensive blend with tighter 16% / 18% volatility bands.",
      methods: [
        { id: "fcf_multiple", label: "FCF Multiple", enabled: true, weight: 35, target_multiple: fcfMult },
        { id: "forward_pe", label: "Forward P/E", enabled: true, weight: 35, target_multiple: peMult },
        { id: "ev_ebitda", label: "EV / EBITDA", enabled: true, weight: 20, target_multiple: evMult },
        { id: "ev_sales", label: "EV / Sales", enabled: false, weight: 0, target_multiple: evsMult },
        { id: "p_tbv", label: "P / TBV", enabled: false, weight: 0, target_multiple: ptbvMult },
        { id: "street_anchor", label: "Street Consensus", enabled: true, weight: 10, target_multiple: null },
      ],
      recommended_bear_spread_pct: 16,
      recommended_bull_spread_pct: 18,
    },
  ];
  const matchedPreset = archPresets.find((p) => p.key === arch.key) ?? archPresets[0];

  const defaultInputs: PtBuilderInputs = {
    override_group: null,
    cyclical_haircut_pct: seed.cycle_risk === "Elevated" ? 10 : seed.cycle_risk === "Moderate" ? 5 : 0,
    mos_discount_pct: 5,
    haircut_note: seed.cycle_risk === "Elevated" ? "Cycle normalization buffer" : "",
    thesis_note: seed.summary,
    valuation_mode: "dcf_evidence",
    dcf_inputs: {
      accounting_lens: "operating_owner_dcf",
      metric_label: "EPS",
      metric0: seed.ntm_eps,
      g0_pct: Math.round((stock.eps_growth_fwd ?? 0.14) * 1000) / 10,
      g_term_pct: 3.0,
      decay: 0.74,
      hurdle_pct: 9.2,
      oe_conv: 0.88,
      exit_reinv_keep: 0.80,
      disabled_evidence_ids: [],
      evidence_items: [
        {
          id: "filing_brief",
          source: "10-Q Brief",
          sentiment: "positive",
          delta_usd: Math.round(seed.price * 0.04 * 100) / 100,
          lever_summary: "g +1.5pp · fade +0.05 · r -25bps",
          detail: "Backlog acceleration and expanding recurring gross margin in latest 10-Q.",
          age_days: 18,
          decay: 1.0,
        },
        {
          id: "call_brief",
          source: "Earnings Call",
          sentiment: "positive",
          delta_usd: Math.round(seed.price * 0.025 * 100) / 100,
          lever_summary: "g +1.2pp · fade +0.02 · r -20bps",
          detail: "Management raised full-year operating margin and FCF conversion guidance.",
          age_days: 22,
          decay: 1.0,
        },
      ],
    },
    sotp_segments: [
      { id: "seg_1", name: "Core Business", metric_type: "revenue", value_b: 58, multiple: 4.5, enabled: true, note: "72% starter split" },
      { id: "seg_2", name: "Growth / Cloud Segment", metric_type: "revenue", value_b: 22, multiple: 9.5, enabled: true, note: "28% starter split" },
    ],
    shares_out_m: 1500,
    fcf_per_share: seed.fcf_ps,
    fcf_source: "NTM",
    ntm_eps: seed.ntm_eps,
    eps_source: "NTM",
    ebitda_per_share: seed.ebitda_ps,
    ebitda_source: "NTM",
    revenue_per_share: revPs,
    revenue_source: "NTM",
    tbv_per_share: tbvPs,
    tbv_source: "TTM Fallback",
    subtract_sbc_from_fcf: false,
    sbc_per_share: sbcPs,
    net_debt_per_share: seed.net_debt_ps,
    street_target: seed.street_pt,
    methods: matchedPreset.methods,
    bear_spread_pct: matchedPreset.recommended_bear_spread_pct,
    bull_spread_pct: matchedPreset.recommended_bull_spread_pct,
    manual_bear_pt: null,
    manual_bull_pt: null,
  };

  const saved = st.customPts[sym];
  const inputs = saved ? saved.inputs : defaultInputs;
  const algoPt = seed.price * seed.base_mult;
  const prof = st.settings.investor_profile!;
  const preview = calculatePtPreviewLocal(
    price,
    inputs,
    algoPt,
    defaultInputs.cyclical_haircut_pct,
    prof.min_upside_to_base_pct ?? 18,
    prof.min_asymmetry_rr ?? 1.75,
    stock.eps_growth_fwd ?? null
  );

  return {
    symbol: sym,
    name: stock.name,
    sector: stock.sector,
    industry: stock.industry,
    current_price: price,
    market_cap: stock.market_cap,
    pe_fwd: stock.pe_fwd,
    price_to_cf: stock.price_to_cf,
    eps_growth_fwd: stock.eps_growth_fwd,
    ebitda_growth_fwd: 0.16,
    beta_24m: stock.beta_24m,
    durability_score: stock.durability_score,
    cycle_risk_level: stock.cycle_risk_level,
    is_custom_published: Boolean(saved),
    custom_updated_at: saved?.updated_at ?? null,
    fundamentals_fetched_at: nowIso(),
    algo_pt: {
      current_price: price,
      bear_target: Math.round(seed.price * seed.bear_mult * 100) / 100,
      base_target: Math.round(algoPt * 100) / 100,
      bull_target: Math.round(seed.price * seed.bull_mult * 100) / 100,
      upside_to_base_pct: Math.round((seed.base_mult - 1) * 10000) / 10000,
      downside_to_bear_pct: Math.round((seed.bear_mult - 1) * 1000) / 10,
      upside_to_bull_pct: Math.round((seed.bull_mult - 1) * 1000) / 10,
      asymmetry_rr: 1.85,
      wall_street_target: seed.street_pt,
      peer_median_pe: rawGroup.median_pe,
      peer_median_pcf: rawGroup.median_pcf,
      discount_rate: 9.2,
      confidence: "High",
      weighting_regime: "Operating DCF",
      accounting_lens: "operating_owner_dcf",
      moat_score: 84,
      pure_quant_target: Math.round(algoPt * 0.92 * 100) / 100,
      evidence_delta_usd: Math.round((algoPt - algoPt * 0.92) * 100) / 100,
      evidence_delta_pct: 0.087,
      evidence_adjustments: [
        {
          id: "filing_brief",
          source: "10-Q Brief",
          sentiment: "positive",
          delta_usd: Math.round((algoPt * 0.055) * 100) / 100,
          lever_summary: "g +1.5pp · fade +0.05 · r -25bps",
          detail: "Backlog acceleration and expanding recurring gross margin in latest 10-Q.",
          age_days: 18,
          decay: 1.0,
        },
        {
          id: "call_brief",
          source: "Earnings Call",
          sentiment: "positive",
          delta_usd: Math.round((algoPt - algoPt * 0.92 - algoPt * 0.055) * 100) / 100,
          lever_summary: "g +1.2pp · fade +0.02 · r -20bps",
          detail: "Management raised full-year operating margin and FCF conversion guidance.",
          age_days: 22,
          decay: 1.0,
        },
      ],
      reverse_dcf: {
        implied_5y_growth_pct: 12.4,
        implied_exit_multiple: 21.8,
        assumed_exit_multiple: 18.5,
        consensus_5y_growth_pct: 14.0,
        metric_label: "EPS",
        exit_unit: "x",
        market_bar_label: "Underpriced Bar",
        summary: "Market prices in +12.4%/yr 5Y EPS growth (18.5x exit), or 21.8x exit at +14.0%/yr consensus.",
      },
      cross_checks: {
        peer_implied_pt: Math.round(seed.street_pt * 0.96 * 100) / 100,
        peer_median_pe: rawGroup.median_pe,
        peer_group_scope: "Industry",
        wall_street_target: seed.street_pt,
      },
      methodology_summary: "Operating DCF 10Y Economic DCF (moat 84, 9.2% hurdle) + cached 10-Q & call evidence adjustments.",
      anchors: [],
    },
    algo_haircut_pct: defaultInputs.cyclical_haircut_pct,
    detected_archetype_key: arch.key,
    detected_archetype_label: arch.label,
    detected_archetype_reason: arch.reason,
    archetype_presets: archPresets,
    macro_quadrant: "Reflation",
    macro_sector_stance: seed.sector === "Technology" || seed.sector === "Healthcare" ? "tailwind" : "neutral",
    macro_mos_suggested_pct: 2,
    macro_mos_reason: "Reflation (+2%)",
    street_low: Math.round(seed.street_pt * 0.84 * 100) / 100,
    street_high: Math.round(seed.street_pt * 1.18 * 100) / 100,
    street_analyst_count: 28,
    sbc_per_share: sbcPs,
    sbc_pct_of_fcf: sbcPct,
    auto_hydrated: true,
    multiple_anchors: {
      fcf_multiple: {
        current: Math.round((price / Math.max(0.5, seed.fcf_ps)) * 10) / 10,
        peer: Math.round(rawGroup.median_pcf * 1.15 * 10) / 10,
        hist_5y: Math.round((price / Math.max(0.5, seed.fcf_ps)) * 0.94 * 10) / 10,
      },
      forward_pe: {
        current: Math.round(seed.pe_fwd * 10) / 10,
        peer: rawGroup.median_pe,
        hist_5y: Math.round(seed.pe_fwd * 0.92 * 10) / 10,
      },
      ev_ebitda: {
        current: Math.round(((price + seed.net_debt_ps) / Math.max(0.5, seed.ebitda_ps)) * 10) / 10,
        peer: rawGroup.median_ev_ebitda,
        hist_5y: Math.round(((price + seed.net_debt_ps) / Math.max(0.5, seed.ebitda_ps)) * 0.95 * 10) / 10,
      },
      ev_sales: {
        current: Math.round(((price + seed.net_debt_ps) / Math.max(0.5, revPs)) * 100) / 100,
        peer: evsMult,
        hist_5y: Math.round(((price + seed.net_debt_ps) / Math.max(0.5, revPs)) * 0.9 * 100) / 100,
      },
      p_tbv: {
        current: Math.round((price / Math.max(0.5, tbvPs)) * 100) / 100,
        peer: ptbvMult,
        hist_5y: Math.round((price / Math.max(0.5, tbvPs)) * 0.93 * 100) / 100,
      },
    },
    raw_peer_group: rawGroup,
    peer_groups: PEER_GROUPS,
    metrics: {
      fcf_per_share: {
        value: seed.fcf_ps,
        source: "NTM",
        note: "Demo institutional consensus FCF",
        candidates: [
          { label: `Forward FCF/sh ($${seed.fcf_ps.toFixed(2)})`, value: seed.fcf_ps, source: "NTM", note: "Forward 12M" },
          { label: `3Y Avg Norm FCF/sh ($${(seed.fcf_ps * 0.85).toFixed(2)})`, value: Math.round(seed.fcf_ps * 0.85 * 100) / 100, source: "Normalized", note: "3Y Normalized" },
        ],
      },
      ntm_eps: {
        value: seed.ntm_eps,
        source: "NTM",
        note: "Blend of next-4-quarters analyst estimates",
        candidates: [{ label: `Forward NTM EPS ($${seed.ntm_eps.toFixed(2)})`, value: seed.ntm_eps, source: "NTM", note: "Consensus" }],
      },
      ebitda_per_share: {
        value: seed.ebitda_ps,
        source: "NTM",
        note: "Operating cash-generation baseline",
        candidates: [{ label: `Forward NTM EBITDA ($${seed.ebitda_ps.toFixed(2)})`, value: seed.ebitda_ps, source: "NTM", note: "Consensus" }],
      },
      revenue_per_share: {
        value: revPs,
        source: "NTM",
        note: "Trailing/Forward revenue per share",
        candidates: [{ label: `Forward Rev/sh ($${revPs.toFixed(2)})`, value: revPs, source: "NTM", note: "Consensus" }],
      },
      tbv_per_share: {
        value: tbvPs,
        source: "TTM Fallback",
        note: "Tangible book / book value per share",
        candidates: [{ label: `Book/TBV/sh ($${tbvPs.toFixed(2)})`, value: tbvPs, source: "TTM Fallback", note: "Latest balance sheet" }],
      },
      street_target: {
        value: seed.street_pt,
        source: "Street Consensus",
        note: `Mean of 28 analysts ($${(seed.street_pt * 0.84).toFixed(0)}–$${(seed.street_pt * 1.18).toFixed(0)})`,
        candidates: [{ label: `Wall Street Mean ($${seed.street_pt.toFixed(2)})`, value: seed.street_pt, source: "Street Consensus", note: "Consensus" }],
      },
    },
    net_debt_per_share: seed.net_debt_ps,
    net_debt_source: "Latest Balance Sheet",
    inputs,
    preview,
  };
}

function buildEndgameProjection(plan: EndgamePlan, st: AlphaDemoState): EndgameProjectionResponse {
  const pf = buildPortfolioSummary(st);
  const startAge = plan.primary_age;
  const endAge = Math.max(plan.primary_life_expectancy, 90);
  const years = Math.max(10, endAge - startAge);
  const nowYear = new Date().getFullYear();

  const syncedBalance = pf.equities_value;
  let taxable = plan.accounts.filter((a) => a.account_type === "taxable").reduce((s, a) => s + (a.sync_with_alpha ? syncedBalance : a.balance), 0);
  let trad = plan.accounts.filter((a) => a.account_type === "traditional").reduce((s, a) => s + a.balance, 0);
  let roth = plan.accounts.filter((a) => a.account_type === "roth").reduce((s, a) => s + a.balance, 0);
  let hsa = plan.accounts.filter((a) => a.account_type === "hsa").reduce((s, a) => s + a.balance, 0);
  let cash = plan.accounts.filter((a) => a.account_type === "cash").reduce((s, a) => s + (a.sync_with_alpha ? st.cash : a.balance), 0);

  const initialNetWorth = Math.round(taxable + trad + roth + hsa + cash);
  const inf = plan.inflation_pct / 100;
  const yearly = [];
  const bands = [];

  let retireNestEggReal = initialNetWorth;
  let lifetimeTaxes = 0;
  let fundedThrough = endAge;

  for (let i = 0; i <= years; i += 1) {
    const pAge = startAge + i;
    const sAge = plan.spouse_age + i;
    const retired = pAge >= plan.primary_retire_age;
    const rate = (retired ? plan.post_retire_return_pct : plan.pre_retire_return_pct) / 100;
    const realRate = Math.max(0.01, (1 + rate) / (1 + inf) - 1);

    const contrib = retired ? 0 : plan.accounts.reduce((s, a) => s + a.annual_contribution + a.employer_match, 0);
    const ss = (pAge >= plan.primary_ss_claim_age ? plan.primary_ss_fra_monthly * 12 : 0) + (sAge >= plan.spouse_ss_claim_age ? plan.spouse_ss_fra_monthly * 12 : 0);
    const mult = pAge >= plan.no_go_age ? plan.no_go_multiplier : pAge >= plan.slow_go_age ? plan.slow_go_multiplier : plan.go_go_multiplier;
    const spend = retired ? plan.base_annual_spending * mult : 0;
    const hc = retired ? (pAge >= 65 ? plan.medicare_per_person * 2 : plan.pre65_healthcare_per_person * 2) : 0;
    const divInc = Math.round((taxable + trad + roth) * 0.015 + cash * 0.038);
    const draw = retired ? Math.max(0, spend + hc - ss) : 0;
    const taxes = Math.round(draw * 0.14);
    lifetimeTaxes += taxes;

    taxable = Math.max(0, taxable * (1 + realRate) + contrib * 0.45 - draw * 0.5);
    trad = Math.max(0, trad * (1 + realRate) + contrib * 0.35 - draw * 0.4);
    roth = Math.max(0, roth * (1 + realRate) + contrib * 0.2 - draw * 0.1);
    cash = Math.max(0, cash * 1.012);

    const totalReal = Math.round(taxable + trad + roth + hsa + cash);
    if (totalReal <= 0 && fundedThrough === endAge) fundedThrough = pAge;
    if (pAge === plan.primary_retire_age) retireNestEggReal = totalReal;

    const infMult = Math.pow(1 + inf, i);
    yearly.push({
      year: nowYear + i,
      primary_age: pAge,
      spouse_age: sAge,
      phase: retired ? (pAge >= plan.no_go_age ? "No-Go" : pAge >= plan.slow_go_age ? "Slow-Go" : "Go-Go") : "Accumulate",
      contributions_real: contrib,
      dividend_income_real: divInc,
      ss_income_real: ss,
      pension_income_real: 0,
      other_income_real: 0,
      spending_real: Math.round(spend),
      healthcare_real: Math.round(hc),
      milestones_real: 0,
      rmd_real: pAge >= 75 ? Math.round(trad * 0.04) : 0,
      taxes_real: taxes,
      portfolio_withdrawal_real: Math.round(draw),
      roth_conversion_real: 0,
      magi_real: Math.round(ss * 0.85 + draw * 0.6),
      irmaa_tier: 0,
      irmaa_surcharge_real: 0,
      taxable_end_real: Math.round(taxable),
      traditional_end_real: Math.round(trad),
      roth_end_real: Math.round(roth),
      hsa_end_real: Math.round(hsa),
      cash_end_real: Math.round(cash),
      total_end_real: totalReal,
      home_equity_real: Math.round(plan.home_current_value - plan.home_mortgage_balance),
      home_cash_event_real: 0,
      contributions_nominal: Math.round(contrib * infMult),
      dividend_income_nominal: Math.round(divInc * infMult),
      ss_income_nominal: Math.round(ss * infMult),
      pension_income_nominal: 0,
      other_income_nominal: 0,
      spending_nominal: Math.round(spend * infMult),
      healthcare_nominal: Math.round(hc * infMult),
      milestones_nominal: 0,
      rmd_nominal: 0,
      taxes_nominal: Math.round(taxes * infMult),
      portfolio_withdrawal_nominal: Math.round(draw * infMult),
      roth_conversion_nominal: 0,
      irmaa_surcharge_nominal: 0,
      taxable_end_nominal: Math.round(taxable * infMult),
      traditional_end_nominal: Math.round(trad * infMult),
      roth_end_nominal: Math.round(roth * infMult),
      hsa_end_nominal: Math.round(hsa * infMult),
      cash_end_nominal: Math.round(cash * infMult),
      total_end_nominal: Math.round(totalReal * infMult),
      home_equity_nominal: Math.round(plan.home_current_value - plan.home_mortgage_balance),
      home_cash_event_nominal: 0,
      effective_tax_rate_pct: 14.0,
      depleted: totalReal <= 0,
    });

    const spread = 0.04 * Math.sqrt(Math.max(1, i));
    bands.push({
      year: nowYear + i,
      primary_age: pAge,
      p10_real: Math.max(0, Math.round(totalReal * Math.max(0.35, 1 - 1.5 * spread))),
      p25_real: Math.max(0, Math.round(totalReal * Math.max(0.55, 1 - 0.8 * spread))),
      p50_real: totalReal,
      p75_real: Math.round(totalReal * (1 + 0.9 * spread)),
      p90_real: Math.round(totalReal * (1 + 1.8 * spread)),
      p10_nominal: Math.max(0, Math.round(totalReal * Math.max(0.35, 1 - 1.5 * spread) * infMult)),
      p25_nominal: Math.max(0, Math.round(totalReal * Math.max(0.55, 1 - 0.8 * spread) * infMult)),
      p50_nominal: Math.round(totalReal * infMult),
      p75_nominal: Math.round(totalReal * (1 + 0.9 * spread) * infMult),
      p90_nominal: Math.round(totalReal * (1 + 1.8 * spread) * infMult),
    });
  }

  const lastRow = yearly[yearly.length - 1];
  const fiNum = Math.round(plan.base_annual_spending / (plan.swr_pct / 100));
  const successRate = lastRow.total_end_real > 0 ? Math.min(98, Math.max(72, Math.round(84 + (lastRow.total_end_real / Math.max(1, fiNum)) * 6))) : 54;

  return {
    summary: {
      current_net_worth: initialNetWorth,
      taxable_total: Math.round(pf.equities_value),
      traditional_total: 420_000,
      roth_total: 185_000,
      hsa_total: 0,
      cash_total: Math.round(st.cash),
      fi_number: fiNum,
      fi_number_net_of_ss: Math.round(fiNum * 0.65),
      fi_progress_pct: Math.round((initialNetWorth / fiNum) * 1000) / 10,
      coast_fi_number: Math.round(fiNum * 0.42),
      coast_fi_reached: initialNetWorth >= fiNum * 0.42,
      projected_retire_nest_egg_real: retireNestEggReal,
      projected_retire_nest_egg_nominal: Math.round(retireNestEggReal * Math.pow(1 + inf, Math.max(0, plan.primary_retire_age - plan.primary_age))),
      safe_annual_withdrawal: Math.round(retireNestEggReal * (plan.swr_pct / 100)),
      current_dividend_annual: Math.round(pf.total_annual_income ?? 10_500),
      current_dividend_coverage_pct: Math.round(((pf.total_annual_income ?? 10_500) / plan.base_annual_spending) * 1000) / 10,
      retire_dividend_annual_real: Math.round(retireNestEggReal * 0.019),
      retire_dividend_coverage_pct: Math.round(((retireNestEggReal * 0.019) / plan.base_annual_spending) * 1000) / 10,
      primary_ss_annual: plan.primary_ss_fra_monthly * 12,
      spouse_ss_annual: plan.spouse_ss_fra_monthly * 12,
      combined_ss_monthly: plan.primary_ss_fra_monthly + plan.spouse_ss_fra_monthly,
      combined_ss_annual: (plan.primary_ss_fra_monthly + plan.spouse_ss_fra_monthly) * 12,
      primary_pension_annual: 0,
      spouse_pension_annual: 0,
      combined_pension_monthly: 0,
      combined_pension_annual: 0,
      lifetime_taxes_real: lifetimeTaxes,
      ending_legacy_real: lastRow.total_end_real,
      funded_through_age: fundedThrough,
      current_home_equity: plan.home_current_value - plan.home_mortgage_balance,
      downsize_net_proceeds_real: 0,
      downsize_taxable_gain_real: 0,
      ending_home_equity_real: Math.round(plan.home_current_value * 1.35),
      lifetime_roth_converted_real: 0,
      irmaa_breach_years: 0,
      lifetime_irmaa_real: 0,
    },
    alpha_live: {
      total_value: pf.total_value,
      annual_dividend: pf.annual_dividend,
      portfolio_yield_pct: pf.portfolio_yield != null ? Math.round(pf.portfolio_yield * 10000) / 100 : 1.4,
      cash: st.cash,
      cash_apy_pct: st.cash_apy_pct,
      annual_cash_interest: pf.annual_cash_interest,
      weighted_beta: pf.weighted_beta,
      holding_count: pf.holdings.length,
      synced_account_ids: ["acc-tax", "acc-cash"],
    },
    monte_carlo: {
      trials: plan.mc_trials,
      success_rate_pct: successRate,
      median_ending_real: lastRow.total_end_real,
      p10_ending_real: bands[bands.length - 1].p10_real,
      p90_ending_real: bands[bands.length - 1].p90_real,
      median_ending_nominal: bands[bands.length - 1].p50_nominal,
      worst_depletion_age: null,
      bands,
    },
    yearly,
    ss_matrix: [
      { label: "62 / 62", primary_claim_age: 62, spouse_claim_age: 62, combined_monthly: 4130, survivor_monthly_floor: 2275, lifetime_real_total: 1_240_000, breakeven_age_vs_62: null, is_active: false },
      { label: "67 / 67", primary_claim_age: 67, spouse_claim_age: 67, combined_monthly: 5900, survivor_monthly_floor: 3250, lifetime_real_total: 1_480_000, breakeven_age_vs_62: 78, is_active: true },
      { label: "70 / 67", primary_claim_age: 70, spouse_claim_age: 67, combined_monthly: 6680, survivor_monthly_floor: 4030, lifetime_real_total: 1_565_000, breakeven_age_vs_62: 81, is_active: false },
    ],
  };
}

export function handleStocksDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, query, body } = req;
  if (
    !path.startsWith("/api/stocks") &&
    !path.startsWith("/api/benchmarks") &&
    !path.startsWith("/api/portfolio") &&
    !path.startsWith("/api/prebuy") &&
    !path.startsWith("/api/endgame") &&
    !path.startsWith("/api/settings") &&
    !path.startsWith("/api/markets") &&
    !path.startsWith("/api/news") &&
    !path.startsWith("/api/youtube") &&
    !path.startsWith("/api/insider") &&
    !path.startsWith("/api/ai")
  ) {
    return undefined;
  }

  const st = getAlphaState();

  // Stocks list & benchmarks
  if (path === "/api/stocks") {
    return st.stocks.map((s) => applyCustomOverlays(st, s));
  }
  if (path === "/api/benchmarks") {
    return [
      { ...seedToStock(seedFor("MSFT")), symbol: "SPX:IND", name: "S&P 500", sector: "Index", industry: "Large Blend", is_benchmark: 1, in_watchlist: 0, price: 6024.5, change_pct: 0.0048, composite_score: 72 },
      { ...seedToStock(seedFor("NVDA")), symbol: "COMP:IND", name: "Nasdaq Composite", sector: "Index", industry: "Large Growth", is_benchmark: 1, in_watchlist: 0, price: 19482.15, change_pct: 0.0082, composite_score: 75 },
      { ...seedToStock(seedFor("MSFT")), symbol: "DJI", name: "Dow Jones Industrial Average", sector: "Index", industry: "Large Value", is_benchmark: 1, in_watchlist: 0, price: 43820.4, change_pct: 0.0036, composite_score: 70 },
      { ...seedToStock(seedFor("MSFT")), symbol: "BTC-USD", name: "Bitcoin", sector: "Crypto", industry: "Digital Asset", is_benchmark: 1, in_watchlist: 0, price: 94250, change_pct: 0.0135, composite_score: null },
      { ...seedToStock(seedFor("XOM")), symbol: "GC=F", name: "Gold", sector: "Commodity", industry: "Precious Metals", is_benchmark: 1, in_watchlist: 0, price: 2684.3, change_pct: 0.0031, composite_score: null },
      { ...seedToStock(seedFor("XOM")), symbol: "CL=F", name: "WTI Crude Oil", sector: "Commodity", industry: "Energy Futures", is_benchmark: 1, in_watchlist: 0, price: 70.15, change_pct: -0.0064, composite_score: null },
    ];
  }

  if (path === "/api/stocks/alerts/dismiss-all" && method === "POST") {
    st.dismissedAlerts = ["al-1", "al-2", "al-3"];
    saveAlphaState(st);
    return { alerts: [], critical_count: 0, warning_count: 0, opportunity_count: 0, total_count: 0, updated_at: nowIso() } as StockAlertsResponse;
  }

  const dismissAlertMatch = path.match(/^\/api\/stocks\/alerts\/([^/]+)\/dismiss$/);
  if (dismissAlertMatch && method === "POST") {
    const id = decodeURIComponent(dismissAlertMatch[1]);
    if (!st.dismissedAlerts.includes(id)) st.dismissedAlerts.push(id);
    saveAlphaState(st);
  }

  if (path === "/api/stocks/alerts" || dismissAlertMatch) {
    const allAlerts = [
      { id: "al-1", symbol: "COST", category: "prebuy", severity: "opportunity", title: "COST inside Pre-Buy strike zone", detail: "Current $912.50 vs staged $915.00 entry target.", metric_label: "-0.3% to strike", action_tab: "prebuy" },
      { id: "al-2", symbol: "XOM", category: "technical", severity: "warning", title: "XOM trading below 50-DMA", detail: "Use 1/3 starter sizing until RSI recovers above 45.", metric_label: "RSI 37", action_tab: "portfolio" },
    ].filter((a) => !st.dismissedAlerts.includes(a.id));
    return {
      alerts: allAlerts,
      critical_count: 0,
      warning_count: allAlerts.filter((a) => a.severity === "warning").length,
      opportunity_count: allAlerts.filter((a) => a.severity === "opportunity").length,
      total_count: allAlerts.length,
      updated_at: nowIso(),
    } as StockAlertsResponse;
  }

  if (path === "/api/stocks/compare" && method === "POST") {
    const syms = ((body as { symbols?: string[] })?.symbols || ["NVDA", "MSFT", "GOOG"]).map((x) => x.toUpperCase());
    return syms.map((sym) => applyCustomOverlays(st, st.stocks.find((s) => s.symbol === sym) ?? seedToStock(seedFor(sym))));
  }

  if (path === "/api/stocks/hydrate-status" || path === "/api/stocks/hydrate-fundamentals") {
    return { running: false, total: st.stocks.length, completed: st.stocks.length, succeeded: st.stocks.length, failed: 0, missing_count: 0, finished_at: nowIso() };
  }
  if (path.startsWith("/api/stocks/upgrade-cycle-pts")) {
    return { running: false, total: st.stocks.length, completed: st.stocks.length, succeeded: st.stocks.length, failed: 0, cancelled: false, remaining_baseline_count: 0, stale_cycle_count: 0, finished_at: nowIso() };
  }
  if (path === "/api/stocks/universe-packs") {
    const packs: UniversePackInfo[] = [
      { id: "sp500_core", label: "Core Quality & Compounders", description: "Demo curated large-cap leaders", total_symbols: st.stocks.length, seeded_count: st.stocks.length, hydrated_count: st.stocks.length, is_etf: false },
    ];
    return packs;
  }
  if (path.match(/^\/api\/stocks\/universe-packs\/[^/]+\/seed$/) && method === "POST") {
    return { pack_id: "sp500_core", label: "Core Quality & Compounders", added: 0, refreshed: st.stocks.length, failed: 0, total_symbols: st.stocks.length, packs: [] };
  }
  if (path === "/api/stocks/refresh" || path === "/api/stocks/refresh-prices" || path === "/api/stocks/refresh-valuations") {
    return { refreshed: st.stocks.length, failed: 0, symbols: st.stocks.map((s) => s.symbol), mode: "demo_snapshot" };
  }
  if (path === "/api/stocks/recalc-baseline-pts" && method === "POST") {
    return { recalculated: st.stocks.filter((s) => !s.is_benchmark && !s.model_pt_is_custom).length };
  }

  // Tactical signals
  if (path === "/api/stocks/tactical-signals") {
    const heldSet = new Set(st.holdings.map((h) => h.symbol));
    const pbSet = new Set(st.prebuy.map((p) => p.symbol));
    const sym = query.get("symbol")?.toUpperCase();
    const bargains: BargainCandidateItem[] = st.stocks
      .map((s) => applyCustomOverlays(st, s))
      .sort((a, b) => (b.bargain_score ?? 0) - (a.bargain_score ?? 0))
      .slice(0, Number(query.get("limit") || 10))
      .map((s) => ({
        symbol: s.symbol,
        name: s.name || s.symbol,
        sector: s.sector,
        price: s.price || 100,
        change_pct: s.change_pct,
        bargain_score: s.bargain_score ?? 70,
        knife_status: s.knife_status || "stabilized",
        knife_label: s.knife_label || "Stabilized",
        recommended_tranche_fraction: s.knife_status === "falling_knife" ? 0.33 : 0.5,
        recommended_tranche_label: s.recommended_tranche_label || "1/2 Tranche",
        composite_score: s.composite_score,
        valuation_score: s.valuation_score,
        health_score: s.health_score,
        durability_score: s.durability_score,
        rsi_14: s.rsi_14,
        pct_vs_sma20: 1.2,
        pct_vs_sma50: 3.8,
        pct_vs_sma200: 10.5,
        drawdown_52w: -7.2,
        clv: 0.62,
        rel_volume: 1.12,
        model_upside_pct: s.model_upside_pct,
        model_asymmetry_rr: s.model_asymmetry_rr,
        earnings_days: 34,
        is_owned: heldSet.has(s.symbol),
        in_prebuy: pbSet.has(s.symbol),
        in_watchlist: true,
        triggers: (s.tactical_triggers || []).map((lbl) => ({ key: lbl.toLowerCase().replace(/\s+/g, "_"), label: lbl, tone: "bullish", detail: "Demo tactical setup" })),
        summary: s.top_reasons[0] || "",
      }));

    const symStock = sym ? applyCustomOverlays(st, st.stocks.find((x) => x.symbol === sym) ?? seedToStock(seedFor(sym))) : null;
    const res: TacticalSignalsResponse = {
      tactical_outlook: {
        composite_score: 28,
        regime: "Constructive / Selective",
        tone: "bullish",
        horizon_bias: "2–5D Constructive Drift",
        probability_up_pct: 61,
        tranche_guidance: "half_tranche",
        tranche_label: "1/2 Tranche · Selective",
        headline: "Breadth stays supportive near 20-DMA; scale into quality pullbacks.",
        action_posture: "Deploy staged 1/2 tranches on A-tier names inside strike zones.",
        sub_signals: [
          { key: "breadth", name: "Universe Breadth", weight: 25, score: 34, tone: "bullish", display_value: "64% > 50D", status: "Healthy", detail: "Broad participation above intermediate averages" },
          { key: "vix", name: "VIX Term Structure", weight: 20, score: 22, tone: "bullish", display_value: "14.8 contango", status: "Calm", detail: "Vol curve in steady contango" },
          { key: "rsi2", name: "SPY RSI-2 Stretch", weight: 20, score: 18, tone: "neutral", display_value: "RSI-2 54", status: "Neutral", detail: "Neither overbought nor washed out" },
        ],
        updated_at: nowIso(),
      },
      bargains,
      summary: { total: bargains.length, stabilized: bargains.filter((b) => b.knife_status === "stabilized").length },
      symbol_guard: symStock
        ? {
            symbol: symStock.symbol,
            price: symStock.price,
            knife_status: symStock.knife_status || "stabilized",
            knife_label: symStock.knife_label || "Stabilized",
            should_warn_full_size: symStock.knife_status === "falling_knife",
            recommended_tranche_fraction: symStock.knife_status === "falling_knife" ? 0.33 : 0.5,
            recommended_tranche_label: symStock.recommended_tranche_label || "1/2 Tranche",
            tactical_regime: "Constructive / Selective",
            tactical_score: 28,
            rsi_14: symStock.rsi_14,
            guard_headline: symStock.knife_status === "falling_knife" ? "Stage carefully — below 50-DMA" : "Constructive entry posture",
            guard_reasons: [symStock.top_reasons[0] || "Demo entry telemetry"],
          }
        : null,
      updated_at: nowIso(),
    };
    return res;
  }

  // PT Builder
  if (path === "/api/stocks/pt-builder/custom") {
    const list: PtCustomSummaryItem[] = Object.values(st.customPts).map((c) => {
      const s = st.stocks.find((x) => x.symbol === c.symbol);
      return {
        symbol: c.symbol,
        name: s?.name ?? c.symbol,
        sector: s?.sector ?? "",
        price: s?.price ?? 100,
        bear_pt: c.bear_pt,
        final_base_pt: c.final_base_pt,
        bull_pt: c.bull_pt,
        upside_pct: c.upside_pct,
        asymmetry_rr: c.asymmetry_rr,
        override_group: c.inputs.override_group,
        cyclical_haircut_pct: c.inputs.cyclical_haircut_pct,
        mos_discount_pct: c.inputs.mos_discount_pct,
        haircut_note: c.inputs.haircut_note,
        thesis_note: c.inputs.thesis_note,
        updated_at: c.updated_at,
      };
    });
    return list;
  }
  if (path === "/api/stocks/pt-builder/audit") {
    const heldSet = new Set(st.holdings.map((h) => h.symbol));
    const pbSet = new Set(st.prebuy.map((p) => p.symbol));
    const audit: PtCalibrationAuditItem[] = [];
    for (const s of st.stocks) {
      if (!heldSet.has(s.symbol) && !pbSet.has(s.symbol) && !st.customPts[s.symbol]) continue;
      const seed = seedFor(s.symbol);
      const basePt = st.customPts[s.symbol]?.final_base_pt ?? s.model_base_target ?? null;
      const streetPt = seed.street_pt;
      const vsStreet = basePt && streetPt ? Math.round(((basePt - streetPt) / streetPt) * 1000) / 1000 : null;
      if (vsStreet != null && Math.abs(vsStreet) >= 0.12) {
        audit.push({
          symbol: s.symbol,
          name: s.name,
          sector: s.sector,
          price: s.price,
          in_portfolio: heldSet.has(s.symbol),
          in_prebuy: pbSet.has(s.symbol),
          is_custom: Boolean(st.customPts[s.symbol]),
          model_base_target: basePt,
          street_target: streetPt,
          vs_street_pct: vsStreet,
          days_since_update: 5,
          flags: ["wide_street_divergence"],
          severity: "warning",
          summary: `${vsStreet >= 0 ? "+" : ""}${Math.round(vsStreet * 100)}% vs Street`,
        });
      }
    }
    return audit;
  }
  if (path === "/api/stocks/pt-builder/preview" && method === "POST") {
    const p = body as { symbol: string; inputs: PtBuilderInputs };
    const ctx = buildPtBuilderContext(st, p.symbol || "NVDA");
    const prof = st.settings.investor_profile!;
    return calculatePtPreviewLocal(
      ctx.current_price,
      p.inputs,
      ctx.algo_pt?.base_target ?? null,
      ctx.algo_haircut_pct,
      prof.min_upside_to_base_pct ?? 18,
      prof.min_asymmetry_rr ?? 1.75
    );
  }
  const ptPublishMatch = path.match(/^\/api\/stocks\/pt-builder\/([^/]+)\/publish$/);
  if (ptPublishMatch && method === "POST") {
    const sym = decodeURIComponent(ptPublishMatch[1]).toUpperCase();
    const p = body as { inputs: PtBuilderInputs };
    const ctx = buildPtBuilderContext(st, sym);
    const prof = st.settings.investor_profile!;
    const out = calculatePtPreviewLocal(
      ctx.current_price,
      p.inputs,
      ctx.algo_pt?.base_target ?? null,
      ctx.algo_haircut_pct,
      prof.min_upside_to_base_pct ?? 18,
      prof.min_asymmetry_rr ?? 1.75
    );
    st.customPts[sym] = {
      symbol: sym,
      inputs: p.inputs,
      bear_pt: out.bear_pt ?? ctx.current_price * 0.8,
      final_base_pt: out.final_base_pt ?? ctx.current_price * 1.2,
      bull_pt: out.bull_pt ?? ctx.current_price * 1.4,
      upside_pct: out.upside_to_base_pct ?? null,
      asymmetry_rr: out.asymmetry_rr ?? null,
      updated_at: nowIso(),
    };
    saveAlphaState(st);
    return buildPtBuilderContext(st, sym);
  }
  const ptItemMatch = path.match(/^\/api\/stocks\/pt-builder\/([^/]+)$/);
  if (ptItemMatch) {
    const sym = decodeURIComponent(ptItemMatch[1]).toUpperCase();
    if (method === "DELETE") {
      delete st.customPts[sym];
      saveAlphaState(st);
    }
    return buildPtBuilderContext(st, sym);
  }

  // Academy & Guardrails
  if (path === "/api/stocks/academy/reference") {
    const res: AcademyReferenceData = {
      tracks: ["Valuation", "Portfolio Risk", "Technicals", "SEC Filings"],
      levels: ["Foundations", "Alpha Mastery"],
      ratio_benchmarks: [
        { metric: "Forward PEG", formula: "Fwd P/E ÷ EPS Growth %", healthy: "1.0x – 1.75x", caution: "> 2.5x", guide_slug: "garp-peg-multiple" },
        { metric: "Asymmetry R/R", formula: "(Base − Price) ÷ (Price − Bear)", healthy: ">= 1.75x", caution: "< 1.0x", guide_slug: "barbell-cash-sizing" },
      ],
      sec_forms: [
        { form: "10-Q / 10-K", cadence: "Quarterly / Annual", what_it_is: "Audited statements, MD&A margin shifts & Risk Factors", where_to_look: "Item 1A & Note on Segment Revenue", guide_slug: "garp-peg-multiple" },
        { form: "Form 4", cadence: "Within 2 business days", what_it_is: "Open-market insider buys/sells", where_to_look: "Code P = Open-market purchase", guide_slug: "garp-peg-multiple" },
      ],
      alpha_signals: [
        { name: "Bargain Radar", meaning: "Composite quality + pullback dislocation", how_to_use: "Stage 1/2 or 1/3 tranches when Knife Guard clears", guide_slug: "barbell-cash-sizing" },
      ],
    };
    return res;
  }
  if (path === "/api/stocks/academy/guides") {
    return st.guides;
  }
  if (path === "/api/stocks/academy/guides/generate" && method === "POST") {
    const p = body as { topic: string; track?: string; level?: string };
    const created: AcademyGuideItem = {
      id: nextNumericId(st.guides, 10),
      slug: `guide-${Date.now()}`,
      title: `${p.topic} (Demo Study Guide)`,
      track: p.track || "Valuation",
      level: p.level || "Foundations",
      difficulty: "Intermediate",
      read_minutes: 4,
      summary: `Structured Credenza Academy breakdown for ${p.topic} using synthetic reference benchmarks.`,
      formula: "Composite Quality = Valuation (25%) + Growth (35%) + Health (20%) + Tech (20%)",
      healthy_range: "Composite >= 75, Asymmetry R/R >= 1.75x",
      metric_keys: ["composite_score", "model_asymmetry_rr"],
      steps: [{ title: "Inspect Fundamentals", detail: "Start in Alpha Stock Detail → Overview and Durability tabs." }],
      red_flags: [{ mistake: "Ignoring cyclical peak margins", fix: "Test a 10% cycle compression haircut in PT Builder." }],
      keywords: [p.topic.toLowerCase()],
      favorite: false,
      is_builtin: false,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.guides.unshift(created);
    saveAlphaState(st);
    return created;
  }
  const guideMatch = path.match(/^\/api\/stocks\/academy\/guides\/(\d+)$/);
  if (guideMatch) {
    const gid = Number(guideMatch[1]);
    if (method === "DELETE") {
      st.guides = st.guides.filter((g) => g.id !== gid);
      saveAlphaState(st);
      return { deleted: gid };
    }
    const g = st.guides.find((x) => x.id === gid);
    if (g && method === "PUT") {
      Object.assign(g, body as Partial<AcademyGuideItem>, { updated_at: nowIso() });
      saveAlphaState(st);
      return g;
    }
  }
  const tickerLabMatch = path.match(/^\/api\/stocks\/academy\/ticker-lab\/([^/]+)(\/walkthrough)?$/);
  if (tickerLabMatch) {
    const sym = decodeURIComponent(tickerLabMatch[1]).toUpperCase();
    const s = applyCustomOverlays(st, st.stocks.find((x) => x.symbol === sym) ?? seedToStock(seedFor(sym)));
    if (tickerLabMatch[2]) {
      return {
        headline: `${sym}: High-durability GARP profile with ${Math.round((s.model_upside_pct ?? 0) * 1000) / 10}% model upside`,
        plain_english_thesis: s.top_reasons[0] || "",
        valuation_take: `Forward P/E ${s.pe_fwd}x against ${Math.round((s.eps_growth_fwd || 0.15) * 100)}% EPS growth (PEG ${s.peg_fwd}x).`,
        balance_sheet_take: `Durability ${s.durability_score}/100 with low leverage.`,
        technical_take: `RSI-14 at ${s.rsi_14}, sitting constructively above 200-DMA.`,
        key_questions: ["Does custom Target Lock margin-of-safety still leave 18%+ upside?"],
        model: "credenza-demo",
        generated_at: nowIso(),
        cached: true,
      };
    }
    const lab: AcademyTickerLabResponse = {
      symbol: sym,
      name: s.name || sym,
      sector: s.sector || "",
      price: s.price,
      change_pct: s.change_pct,
      market_cap: "$850B",
      composite_score: s.composite_score,
      signal_tier: s.signal_tier || "Buy",
      pillars: { valuation: s.valuation_score, growth: s.growth_score, health: s.health_score, technical: s.technical_score },
      held_shares: st.holdings.find((h) => h.symbol === sym)?.shares ?? 0,
      prebuy_stage: st.prebuy.find((p) => p.symbol === sym)?.stage ?? null,
      sections: [
        {
          id: "val",
          title: "Valuation & Growth",
          items: [
            { key: "peg_fwd", label: "Forward PEG", display_value: `${s.peg_fwd}x`, verdict: (s.peg_fwd ?? 2) < 1.7 ? "strong" : "neutral", explanation: "Lower PEG indicates cheaper growth.", guide_slug: "garp-peg-multiple" },
            { key: "model_asymmetry_rr", label: "Model Asymmetry R/R", display_value: `${s.model_asymmetry_rr}x`, verdict: (s.model_asymmetry_rr ?? 0) >= 1.75 ? "strong" : "neutral", explanation: "Upside-to-base divided by downside-to-bear.", guide_slug: "barbell-cash-sizing" },
          ],
        },
      ],
      green_lights: s.top_reasons,
      watch_outs: [s.cycle_risk_level === "Elevated" ? "Elevated cycle sensitivity — verify haircuts in PT Builder." : "Monitor next quarterly guidance for capex cadence."],
    };
    return lab;
  }

  if (path === "/api/stocks/guardrails/status") {
    return {
      engine: "demo_arithmetic_verifier",
      binary_available: false,
      proved_theorems: [
        { name: "cash_buffer_invariant", domain: "Portfolio", summary: "Projected post-trade cash remains >= permanent safety buffer." },
        { name: "sector_cap_bound", domain: "Portfolio", summary: "No GICS sector breaches the configured 35% cap." },
      ],
    } as GuardrailStatusResponse;
  }
  if (path === "/api/stocks/guardrails/defaults") {
    if (method === "PUT") {
      st.settings.guardrails = { ...st.settings.guardrails!, ...(body as Partial<NonNullable<SettingsModel["guardrails"]>>) };
      saveAlphaState(st);
    }
    return st.settings.guardrails;
  }
  if (path === "/api/stocks/guardrails/verify") {
    return { passed: true, engine: "demo_arithmetic_verifier", violations: [], checked_sections: ["cash_buffer", "position_cap", "rr_ratio"], inputs_cents: {} } as GuardrailVerifyResponse;
  }

  // Settings & Investor Playbook
  if (path === "/api/settings/playbook/import-metis" && method === "POST") {
    return st.settings.investor_profile!;
  }
  if (path === "/api/settings/playbook") {
    if (method === "PUT") {
      st.settings.investor_profile = body as InvestorProfileSettings;
      saveAlphaState(st);
    }
    return st.settings.investor_profile!;
  }
  if (path === "/api/settings/scoring-preview" && method === "POST") {
    const req = body as ScoringPreviewRequest;
    const heldSet = new Set(st.holdings.map((h) => h.symbol));
    const pbSet = new Set(st.prebuy.map((p) => p.symbol));
    const w = req.weights || st.settings.weights;
    const t = req.thresholds || st.settings.thresholds;
    const rules = req.scoring_rules;
    const wSum = Math.max(1, w.valuation + w.growth + w.health + w.technical);
    const tierCountsBefore: Record<string, number> = { "Strong Buy": 0, Buy: 0, "Hold / Watch": 0, Caution: 0 };
    const tierCountsAfter: Record<string, number> = { "Strong Buy": 0, Buy: 0, "Hold / Watch": 0, Caution: 0 };
    const tierFor = (sc: number) =>
      sc >= t.strong_buy ? "Strong Buy" : sc >= t.buy ? "Buy" : sc >= t.hold ? "Hold / Watch" : "Caution";

    const movers: ScoringMoverItem[] = st.stocks.map((base) => {
      const s = applyCustomOverlays(st, base);
      const oldScore = s.composite_score ?? 75;
      const oldTier = s.signal_tier ?? tierFor(oldScore);
      tierCountsBefore[oldTier] = (tierCountsBefore[oldTier] || 0) + 1;

      const baseBlend =
        ((s.valuation_score ?? 72) * w.valuation +
          (s.growth_score ?? 76) * w.growth +
          (s.health_score ?? 78) * w.health +
          (s.technical_score ?? 70) * w.technical) /
        wSum;
      let calDelta = 0;
      if (rules?.pt_alignment_enabled && (s.model_upside_pct ?? 0) * 100 >= 18) calDelta += Math.min(rules.pt_alignment_max_pts, 2.5);
      if (rules?.macro_tilt_enabled && (s.sector === "Technology" || s.sector === "Healthcare")) calDelta += rules.macro_tilt_max_pts * 0.5;
      if (rules?.falling_knife_guard_enabled && s.knife_status === "falling_knife") calDelta -= rules.falling_knife_penalty_pts;

      const newScore = Math.max(0, Math.min(100, Math.round((baseBlend + calDelta) * 10) / 10));
      const newTier = tierFor(newScore);
      tierCountsAfter[newTier] = (tierCountsAfter[newTier] || 0) + 1;
      return {
        symbol: s.symbol,
        name: s.name,
        sector: s.sector,
        in_portfolio: heldSet.has(s.symbol),
        in_prebuy: pbSet.has(s.symbol),
        old_score: oldScore,
        new_score: newScore,
        delta: Math.round((newScore - oldScore) * 10) / 10,
        old_tier: oldTier,
        new_tier: newTier,
        tier_changed: oldTier !== newTier,
        calibration_delta: Math.round(calDelta * 10) / 10,
      };
    });

    const total = movers.length;
    const sbPct = total > 0 ? Math.round(((tierCountsAfter["Strong Buy"] || 0) / total) * 1000) / 10 : 0;
    const res: ScoringCalibrationPreviewResponse = {
      total_scored: total,
      avg_score_before: total > 0 ? Math.round((movers.reduce((a, m) => a + m.old_score, 0) / total) * 10) / 10 : null,
      avg_score_after: total > 0 ? Math.round((movers.reduce((a, m) => a + m.new_score, 0) / total) * 10) / 10 : null,
      tier_counts_before: tierCountsBefore,
      tier_counts_after: tierCountsAfter,
      strong_buy_pct_after: sbPct,
      calibration_health_status: sbPct > 20 ? "loose" : sbPct < 3 ? "tight" : "healthy",
      calibration_health_note: `${sbPct.toFixed(1)}% Strong Buy across demo universe.`,
      portfolio_movers: movers.filter((m) => m.in_portfolio),
      prebuy_movers: movers.filter((m) => m.in_prebuy),
      top_upgrades: [...movers].filter((m) => m.delta > 0).sort((a, b) => b.delta - a.delta).slice(0, 6),
      top_downgrades: [...movers].filter((m) => m.delta < 0).sort((a, b) => a.delta - b.delta).slice(0, 6),
      top_after: [...movers]
        .sort((a, b) => b.new_score - a.new_score)
        .slice(0, 8)
        .map((m) => ({ symbol: m.symbol, name: m.name, composite_score: m.new_score, signal_tier: m.new_tier })),
    };
    return res;
  }
  if (path === "/api/settings/scoring-overview") {
    return {
      current: {
        preset_label: "Growth & GARP (Demo)",
        weights: st.settings.weights,
        thresholds: st.settings.thresholds,
        scoring_rules: st.settings.scoring_rules,
        refresh_interval_minutes: st.settings.refresh_interval_minutes,
        total_tracked: st.stocks.length,
        scored_count: st.stocks.length,
        avg_score: 79.4,
        tier_counts: { "Strong Buy": 7, Buy: 5, Hold: 0 },
        top_stocks: st.stocks.slice(0, 6).map((s) => ({ symbol: s.symbol, name: s.name, composite_score: s.composite_score ?? 80, signal_tier: s.signal_tier ?? "Buy", price: s.price })),
        last_scored_at: nowIso(),
        last_changed_at: st.scoringHistory[0]?.changed_at ?? nowIso(),
      },
      history: st.scoringHistory,
    } as ScoringOverviewResponse;
  }
  if (path === "/api/settings") {
    if (method === "PUT") {
      const next = body as SettingsModel;
      st.settings = { ...st.settings, ...next };
      st.scoringHistory.unshift({
        id: nextNumericId(st.scoringHistory, 1),
        changed_at: nowIso(),
        preset_label: "Custom Demo Weights",
        weights: st.settings.weights,
        thresholds: st.settings.thresholds,
        scoring_rules: st.settings.scoring_rules,
        refresh_interval_minutes: st.settings.refresh_interval_minutes,
        summary: "Updated pillar weights / thresholds / rules in Demo Mode.",
        rescored_count: st.stocks.length,
        tier_counts: { "Strong Buy": 7, Buy: 5, Hold: 0 },
        avg_score: 79.4,
      });
      saveAlphaState(st);
    }
    return st.settings;
  }

  // Portfolio
  if (path === "/api/portfolio") {
    return buildPortfolioSummary(st);
  }
  if (path === "/api/portfolio/cash" && method === "PUT") {
    const p = body as { cash: number; cash_apy_pct?: number };
    st.cash = Number(p.cash || 0);
    if (p.cash_apy_pct !== undefined) st.cash_apy_pct = p.cash_apy_pct;
    saveAlphaState(st);
    return buildPortfolioSummary(st);
  }
  if (path === "/api/portfolio/cash-flow" && method === "POST") {
    const p = body as { action: "deposit" | "withdraw" | "set"; amount: number; notes?: string };
    const amt = Number(p.amount || 0);
    if (p.action === "deposit") st.cash += amt;
    else if (p.action === "withdraw") st.cash = Math.max(0, st.cash - amt);
    else st.cash = Math.max(0, amt);
    st.transactions.unshift({
      id: nextNumericId(st.transactions, 1),
      symbol: null,
      action: p.action.toUpperCase(),
      shares_delta: 0,
      price: null,
      cash_delta: p.action === "withdraw" ? -amt : amt,
      realized_pnl: null,
      notes: p.notes || "Demo cash update",
      created_at: nowIso(),
    });
    saveAlphaState(st);
    return buildPortfolioSummary(st);
  }
  if (path === "/api/portfolio/export.csv" && method === "GET") {
    const header = "symbol,shares,avg_cost,sleeve,stop_loss,price_target,target_weight_pct,notes";
    const lines = [...st.holdings]
      .sort((a, b) => a.symbol.localeCompare(b.symbol))
      .map((h) => [
        h.symbol,
        h.shares,
        h.avg_cost,
        h.sleeve || "core",
        h.stop_loss ?? "",
        h.price_target ?? "",
        h.target_weight_pct ?? "",
        `"${String(h.notes || "").replace(/"/g, '""')}"`,
      ].join(","));
    return [header, ...lines].join("\n") + "\n";
  }
  if (path === "/api/portfolio/import-csv" && method === "POST") {
    const p = body as { csv_text?: string; mode?: "upsert" | "replace"; adjust_cash?: boolean };
    const rawLines = String(p.csv_text || "").replace(/^\uFEFF/, "").split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const norm = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
    const splitCsv = (line: string) => line.split(",").map((c) => c.trim().replace(/^"|"$/g, ""));
    let hdrIdx = -1;
    let headers: string[] = [];
    for (let i = 0; i < Math.min(rawLines.length, 10); i += 1) {
      const cols = splitCsv(rawLines[i]).map(norm);
      if (cols.some((c) => ["symbol", "ticker", "stock", "security"].includes(c))) {
        hdrIdx = i;
        headers = cols;
        break;
      }
    }
    const warnings: string[] = [];
    let skipped = 0;
    const parsed: Array<{ symbol: string; shares: number; avg_cost: number; sleeve: string; stop_loss: number | null; price_target: number | null; target_weight_pct: number | null; notes: string }> = [];
    if (hdrIdx >= 0) {
      const idx = (names: string[]) => headers.findIndex((h) => names.includes(h));
      const si = idx(["symbol", "ticker", "stock", "security"]);
      const qi = idx(["shares", "quantity", "qty", "units", "position"]);
      const ci = idx(["avg_cost", "average_cost", "average_cost_basis", "cost_basis_per_share", "cost_per_share", "avg_price", "unit_cost", "price", "last_price"]);
      const sli = idx(["sleeve", "bucket", "strategy"]);
      const stpi = idx(["stop_loss", "stop"]);
      const pti = idx(["price_target", "target", "pt"]);
      const twi = idx(["target_weight_pct", "target_weight"]);
      const ni = idx(["notes", "note", "comment"]);
      const parseNum = (v?: string) => {
        if (!v) return NaN;
        return Number(v.replace(/[$,%\s]/g, ""));
      };
      for (let i = hdrIdx + 1; i < rawLines.length; i += 1) {
        const cols = splitCsv(rawLines[i]);
        const sym = (cols[si] || "").toUpperCase().replace(/\*/g, "").trim();
        const sh = parseNum(cols[qi]);
        const ac = parseNum(cols[ci]);
        if (!sym || ["CASH", "SPAXX", "FDRXX", "VMFXX", "SWVXX", "TOTAL"].includes(sym) || !Number.isFinite(sh) || sh <= 0 || !Number.isFinite(ac) || ac <= 0) {
          skipped += 1;
          if (sym) warnings.push(`Row ${i + 1} (${sym}): skipped invalid or non-equity row.`);
          continue;
        }
        const sl = parseNum(cols[stpi]);
        const pt = parseNum(cols[pti]);
        const tw = parseNum(cols[twi]);
        const slv = (cols[sli] || "core").toLowerCase();
        parsed.push({
          symbol: sym,
          shares: sh,
          avg_cost: ac,
          sleeve: ["core", "turnaround", "swing"].includes(slv) ? slv : "core",
          stop_loss: Number.isFinite(sl) && sl > 0 ? sl : null,
          price_target: Number.isFinite(pt) && pt > 0 ? pt : null,
          target_weight_pct: Number.isFinite(tw) && tw > 0 && tw <= 100 ? tw : null,
          notes: cols[ni] || "",
        });
      }
    }
    if (p.mode === "replace" && parsed.length > 0) st.holdings = [];
    for (const item of parsed) {
      const existing = st.holdings.find((h) => h.symbol === item.symbol);
      if (existing) {
        existing.shares = item.shares;
        existing.avg_cost = item.avg_cost;
        existing.sleeve = item.sleeve;
        existing.stop_loss = item.stop_loss;
        existing.price_target = item.price_target;
        existing.target_weight_pct = item.target_weight_pct;
        existing.notes = item.notes;
        existing.updated_at = nowIso();
      } else {
        st.holdings.push({ ...item, updated_at: nowIso() });
      }
      if (p.adjust_cash) st.cash = Math.max(0, st.cash - item.shares * item.avg_cost);
    }
    saveAlphaState(st);
    return {
      imported_count: parsed.length,
      skipped_count: skipped,
      warnings,
      summary: buildPortfolioSummary(st),
    };
  }
  if (path === "/api/portfolio/holdings" && method === "POST") {
    const p = body as { symbol: string; shares: number; avg_cost: number; stop_loss?: number | null; price_target?: number | null; target_weight_pct?: number | null; sleeve?: string; adjust_cash?: boolean; notes: string };
    const sym = p.symbol.toUpperCase();
    const existing = st.holdings.find((h) => h.symbol === sym);
    if (existing) {
      const totalShares = existing.shares + p.shares;
      existing.avg_cost = totalShares > 0 ? Math.round(((existing.shares * existing.avg_cost + p.shares * p.avg_cost) / totalShares) * 100) / 100 : p.avg_cost;
      existing.shares = totalShares;
      existing.updated_at = nowIso();
    } else {
      st.holdings.push({ symbol: sym, shares: p.shares, avg_cost: p.avg_cost, stop_loss: p.stop_loss ?? null, price_target: p.price_target ?? null, target_weight_pct: p.target_weight_pct ?? null, sleeve: p.sleeve || "core", notes: p.notes || "", updated_at: nowIso() });
    }
    if (p.adjust_cash) st.cash = Math.max(0, st.cash - p.shares * p.avg_cost);
    st.transactions.unshift({ id: nextNumericId(st.transactions, 1), symbol: sym, action: "BUY", shares_delta: p.shares, price: p.avg_cost, cash_delta: -(p.shares * p.avg_cost), realized_pnl: null, notes: p.notes || "Added holding", created_at: nowIso() });
    saveAlphaState(st);
    return buildPortfolioSummary(st);
  }
  if (path === "/api/portfolio/holdings/auto-plan" && method === "POST") {
    for (const h of st.holdings) {
      const price = st.stocks.find((s) => s.symbol === h.symbol)?.price ?? h.avg_cost;
      if (!h.stop_loss) h.stop_loss = Math.round(price * 0.9 * 100) / 100;
      if (!h.price_target) h.price_target = Math.round(price * 1.22 * 100) / 100;
    }
    saveAlphaState(st);
    return buildPortfolioSummary(st);
  }
  const holdingSleeveMatch = path.match(/^\/api\/portfolio\/holdings\/([^/]+)\/sleeve$/);
  if (holdingSleeveMatch && method === "PATCH") {
    const sym = decodeURIComponent(holdingSleeveMatch[1]).toUpperCase();
    const h = st.holdings.find((x) => x.symbol === sym);
    if (h) {
      h.sleeve = String((body as { sleeve?: string })?.sleeve || "core");
      h.updated_at = nowIso();
      saveAlphaState(st);
    }
    return buildPortfolioSummary(st);
  }
  const holdingTradeMatch = path.match(/^\/api\/portfolio\/holdings\/([^/]+)\/trade$/);
  if (holdingTradeMatch && method === "POST") {
    const sym = decodeURIComponent(holdingTradeMatch[1]).toUpperCase();
    const p = body as { action: "buy" | "sell"; shares: number; price: number; adjust_cash?: boolean; notes?: string; exit_tag?: string };
    const h = st.holdings.find((x) => x.symbol === sym);
    if (h) {
      let realized: number | null = null;
      if (p.action === "buy") {
        const nextShares = h.shares + p.shares;
        h.avg_cost = Math.round(((h.shares * h.avg_cost + p.shares * p.price) / nextShares) * 100) / 100;
        h.shares = nextShares;
        if (p.adjust_cash) st.cash = Math.max(0, st.cash - p.shares * p.price);
      } else {
        realized = Math.round((p.price - h.avg_cost) * p.shares * 100) / 100;
        h.shares = Math.max(0, h.shares - p.shares);
        if (p.adjust_cash) st.cash += p.shares * p.price;
        if (h.shares <= 0) st.holdings = st.holdings.filter((x) => x.symbol !== sym);
      }
      st.transactions.unshift({ id: nextNumericId(st.transactions, 1), symbol: sym, action: p.action.toUpperCase(), shares_delta: p.action === "buy" ? p.shares : -p.shares, price: p.price, cash_delta: p.action === "buy" ? -(p.shares * p.price) : p.shares * p.price, realized_pnl: realized, notes: p.notes || "", exit_tag: p.exit_tag || "", created_at: nowIso() });
      saveAlphaState(st);
    }
    return buildPortfolioSummary(st);
  }
  const holdingMatch = path.match(/^\/api\/portfolio\/holdings\/([^/]+)$/);
  if (holdingMatch) {
    const sym = decodeURIComponent(holdingMatch[1]).toUpperCase();
    if (method === "PUT") {
      const h = st.holdings.find((x) => x.symbol === sym);
      if (h) {
        Object.assign(h, body as Partial<typeof h>, { updated_at: nowIso() });
        saveAlphaState(st);
      }
    } else if (method === "DELETE") {
      st.holdings = st.holdings.filter((x) => x.symbol !== sym);
      saveAlphaState(st);
    }
    return buildPortfolioSummary(st);
  }
  if (path === "/api/portfolio/closed-trades") {
    const sells = st.transactions.filter((t) => t.action === "SELL" && t.symbol);
    const totalRealized = sells.reduce((s, t) => s + (t.realized_pnl ?? 0), 0);
    return {
      timeframe: query.get("timeframe") || "all",
      trade_count: sells.length,
      winners_count: sells.filter((t) => (t.realized_pnl ?? 0) > 0).length,
      losers_count: sells.filter((t) => (t.realized_pnl ?? 0) < 0).length,
      breakeven_count: 0,
      win_rate_pct: 100,
      total_realized_pnl: totalRealized,
      gross_wins: totalRealized,
      gross_losses: 0,
      profit_factor: 9.9,
      avg_winner_pct: 18.4,
      avg_loser_pct: 0,
      avg_days_held: 92,
      good_exits_count: sells.length,
      left_on_table_count: 0,
      net_exit_timing_dollars: 1850,
      reentry_count: 0,
      by_exit_tag: [{ tag: "Target Hit", count: 1, winners: 1, losers: 0, win_rate_pct: 100, total_realized_pnl: 9840 }],
      trades: sells.map((t) => ({
        tx_id: t.id,
        symbol: t.symbol!,
        name: seedFor(t.symbol!).name,
        sector: seedFor(t.symbol!).sector,
        action: t.action,
        closed_at: t.created_at,
        shares_sold: Math.abs(t.shares_delta),
        entry_price: (t.price ?? 100) * 0.84,
        exit_price: t.price,
        cost_basis: (t.price ?? 100) * 0.84 * Math.abs(t.shares_delta),
        proceeds: Math.abs(t.cash_delta),
        realized_pnl: t.realized_pnl,
        realized_return_pct: 19.0,
        days_held: 92,
        still_held: false,
        current_price: seedFor(t.symbol!).price,
        since_sold_pct: -2.4,
        since_sold_dollar_impact: 880,
        exit_verdict: "Good Exit",
        exit_tag: t.exit_tag || "Target Hit",
        notes: t.notes,
      })),
    } as ClosedTradesScorecardResponse;
  }
  if (path === "/api/portfolio/risk-xray") {
    const pf = buildPortfolioSummary(st);
    const period = query.get("period") || "1Y";
    return {
      period,
      sample_days: period === "3M" ? 63 : period === "6M" ? 126 : 252,
      annualized_vol_pct: 17.4,
      var_95_daily_pct: -1.82,
      cvar_95_daily_pct: -2.65,
      sharpe_ratio: 1.38,
      max_drawdown_pct: -11.4,
      assets: pf.holdings.slice(0, 6).map((h, i) => ({
        symbol: h.symbol,
        name: h.name,
        weight_pct: h.weight_pct ?? 12,
        annualized_vol_pct: 22 + i * 3.5,
        risk_contribution_pct: i === 5 ? -0.4 : 3.2 - i * 0.3,
        risk_share_pct: i === 5 ? -2.3 : 24.5 - i * 2.5,
        is_hedge: i === 5,
      })),
      drawdown_episodes: [
        { peak_date: "2026-07-14", trough_date: "2026-08-05", recovery_date: "2026-09-02", drawdown_pct: -11.4, duration_days: 50 },
        { peak_date: "2026-10-12", trough_date: "2026-10-28", recovery_date: "2026-11-18", drawdown_pct: -6.2, duration_days: 37 },
      ],
      risk_warnings: [],
      updated_at: nowIso(),
    };
  }
  if (path === "/api/portfolio/brinson") {
    const period = query.get("period") || "1Y";
    return {
      period,
      portfolio_return_pct: 21.8,
      benchmark_return_pct: 16.2,
      active_return_pct: 5.6,
      total_allocation_pct: 1.4,
      total_selection_pct: 3.7,
      total_interaction_pct: 0.5,
      sectors: [
        { sector: "Technology", etf: "XLK", portfolio_weight_pct: 38.0, benchmark_weight_pct: 31.0, portfolio_return_pct: 29.4, benchmark_return_pct: 22.1, allocation_pct: 0.41, selection_pct: 2.26, interaction_pct: 0.51, total_effect_pct: 3.18 },
        { sector: "Healthcare", etf: "XLV", portfolio_weight_pct: 18.0, benchmark_weight_pct: 11.5, portfolio_return_pct: 19.2, benchmark_return_pct: 11.8, allocation_pct: -0.29, selection_pct: 0.85, interaction_pct: 0.48, total_effect_pct: 1.04 },
        { sector: "Financial Services", etf: "XLF", portfolio_weight_pct: 14.0, benchmark_weight_pct: 13.5, portfolio_return_pct: 18.5, benchmark_return_pct: 15.1, allocation_pct: -0.01, selection_pct: 0.46, interaction_pct: 0.02, total_effect_pct: 0.47 },
        { sector: "Consumer Defensive", etf: "XLP", portfolio_weight_pct: 12.0, benchmark_weight_pct: 6.0, portfolio_return_pct: 14.8, benchmark_return_pct: 12.2, allocation_pct: -0.24, selection_pct: 0.16, interaction_pct: 0.16, total_effect_pct: 0.08 },
      ],
      updated_at: nowIso(),
    };
  }
  if (path === "/api/portfolio/rebalance/preview" || path === "/api/portfolio/rebalance/apply") {
    const pf = buildPortfolioSummary(st);
    const reqWeights = ((body as { target_weights?: Record<string, number> } | null)?.target_weights) || {};
    let buys = 0;
    let trims = 0;
    const rows = pf.holdings.map((h) => {
      const curW = h.weight_pct ?? 0;
      const tgtW = Number(reqWeights[h.symbol] ?? h.target_weight_pct ?? curW);
      const tgtVal = (pf.total_value * tgtW) / 100;
      const mv = h.market_value ?? 0;
      const deltaUsd = tgtVal - mv;
      const px = h.price ?? h.avg_cost;
      const action = deltaUsd >= 50 ? "Buy" : deltaUsd <= -50 ? "Trim" : "Hold";
      if (action === "Buy") buys += deltaUsd;
      if (action === "Trim") trims += Math.abs(deltaUsd);
      return {
        symbol: h.symbol,
        name: h.name,
        price: px,
        market_value: mv,
        current_weight_pct: curW,
        target_weight_pct: tgtW,
        drift_pct: curW - tgtW,
        target_value: tgtVal,
        delta_dollars: deltaUsd,
        delta_shares: px > 0 ? deltaUsd / px : 0,
        action,
      };
    });
    const projCash = pf.cash + trims - buys;
    const preview = {
      total_value: pf.total_value,
      current_cash: pf.cash,
      target_weight_sum_pct: rows.reduce((acc, r) => acc + r.target_weight_pct, 0),
      total_buys_usd: buys,
      total_trims_usd: trims,
      projected_cash_usd: projCash,
      projected_cash_pct: pf.total_value > 0 ? (projCash / pf.total_value) * 100 : 0,
      cash_sufficient: projCash >= -1,
      rows,
    };
    if (path.endsWith("/apply")) {
      return { preview, saved_count: rows.length, staged_count: rows.filter((r) => r.action === "Buy").length };
    }
    return preview;
  }
  if (path === "/api/portfolio/shadow-account") {
    return {
      timeframe: query.get("timeframe") || "all",
      trade_count: 2,
      actual_total_pnl: 2150,
      twin_total_pnl: 2980,
      net_behavioral_delta: -830,
      cut_winners_early_usd: 1120,
      held_past_stop_usd: 0,
      actual_win_rate_pct: 50.0,
      twin_win_rate_pct: 50.0,
      trades: [
        { symbol: "NVDA", action: "SELL", closed_at: "2026-10-18", shares: 20, entry_price: 112, actual_exit_price: 132, actual_pnl: 400, twin_stop: 103.04, twin_target: 145, twin_exit_price: 145, twin_exit_date: "2026-11-05", twin_exit_reason: "target_hit", twin_pnl: 660, behavioral_delta: -260, leak_category: "Cut Winner Early" },
        { symbol: "META", action: "TRIM", closed_at: "2026-11-12", shares: 10, entry_price: 495, actual_exit_price: 670, actual_pnl: 1750, twin_stop: 455.4, twin_target: 727, twin_exit_price: 727, twin_exit_date: "2026-12-03", twin_exit_reason: "target_hit", twin_pnl: 2320, behavioral_delta: -570, leak_category: "Cut Winner Early" },
      ],
    };
  }
  if (path === "/api/portfolio/theses") {
    const pf = buildPortfolioSummary(st);
    const out: Record<string, unknown> = {};
    pf.holdings.forEach((h, i) => {
      out[h.symbol] = {
        symbol: h.symbol,
        has_thesis: true,
        is_skeleton: i > 1,
        status: "active",
        review_due: i === 0,
        next_due_checkpoint: i === 0 ? "1M" : null,
        days_open: i === 0 ? 42 : 14,
        checkpoints_count: i === 0 ? 0 : 1,
      };
    });
    return out;
  }
  const thesisMatch = path.match(/^\/api\/portfolio\/theses\/([^/]+)(\/seed-memo|\/checkpoints)?$/);
  if (thesisMatch) {
    const sym = decodeURIComponent(thesisMatch[1]).toUpperCase();
    const s = seedFor(sym);
    return {
      symbol: sym,
      has_thesis: true,
      is_held: st.holdings.some((h) => h.symbol === sym),
      is_skeleton: false,
      entry_price: Number((s.price * 0.91).toFixed(2)),
      current_price: s.price,
      return_since_entry_pct: 9.9,
      opened_at: "2026-11-08",
      thesis_summary: s.summary,
      assumptions: [`Durability score holds above ${Math.max(60, s.durability_score - 10)}`, "Multi-year EPS compounding stays intact"],
      invalidation_rule: `${s.cycle_risk} margin contraction or break below 200-DMA on volume`,
      status: "active",
      last_reviewed_at: "2026-12-08",
      updated_at: nowIso(),
      days_open: 43,
      days_since_review: 13,
      review_due: sym === "NVDA",
      next_due_checkpoint: sym === "NVDA" ? "1M" : null,
      checkpoints: [
        { id: 1, symbol: sym, horizon: "1M", review_date: "2026-12-08", price_at_review: s.price, return_since_entry_pct: 9.9, verdict: "Intact", notes: "Demo checkpoint verified.", created_at: nowIso() },
      ],
    };
  }
  if (path === "/api/portfolio/history") {
    const pf = buildPortfolioSummary(st);
    const pts = [];
    for (let i = 30; i >= 0; i -= 1) {
      const dt = new Date(Date.now() - i * 86_400_000).toISOString().slice(0, 10);
      const drift = (30 - i) * 0.0028 + Math.sin(i * 0.45) * 0.007;
      const tot = Math.round(pf.total_value * (0.92 + drift));
      pts.push({
        date: dt,
        total_value: tot,
        equities_value: tot - st.cash,
        cash: st.cash,
        portfolio_return_pct: Math.round(drift * 1000) / 10,
        spy_return_pct: Math.round((drift * 0.82) * 1000) / 10,
        source: "demo",
      });
    }
    return {
      period: query.get("period") || "3M",
      mode: "auto",
      points: pts,
      portfolio_return_pct: 8.4,
      spy_return_pct: 6.1,
      alpha_vs_spy_pct: 2.3,
      max_drawdown_pct: -3.2,
      snapshot_count: pts.length,
      updated_at: nowIso(),
    } as PortfolioHistoryResponse;
  }
  if (path === "/api/portfolio/correlation") {
    const syms = st.holdings.map((h) => h.symbol);
    const matrix = syms.map((a, i) => syms.map((b, j) => (i === j ? 1 : a === "XOM" || b === "XOM" ? 0.18 : 0.62)));
    return {
      symbols: syms,
      matrix,
      pairs: [{ symbol_a: syms[0] || "NVDA", symbol_b: syms[1] || "MSFT", correlation: 0.62 }],
      high_overlap_pairs: [],
      lookback_days: 90,
      updated_at: nowIso(),
    } as PortfolioCorrelationResponse;
  }
  if (path === "/api/portfolio/ai-review") {
    return {
      grade: "A-",
      summary: "Well-balanced barbell structure: $162.4K cash protects the $150K safety buffer while core Tech & Healthcare compounders carry 79+ composite durability.",
      risks: ["Technology sits close to your 35% sector cap — avoid adding semis without trimming or waiting for pullbacks.", "Portfolio beta at ~1.04 sits comfortably inside your 0.85–1.15 target band."],
      trim_candidates: ["AVGO (swing sleeve up strongly — trail stop higher)"],
      add_ideas: ["COST or LLY on minor pullback inside Buy Zone"],
      action_tickers: ["NVDA", "MSFT", "COST"],
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
    } as PortfolioAiReviewResponse;
  }
  const txMatch = path.match(/^\/api\/portfolio\/transactions\/(\d+)$/);
  if (txMatch) {
    const tid = Number(txMatch[1]);
    if (method === "DELETE") {
      st.transactions = st.transactions.filter((t) => t.id !== tid);
      saveAlphaState(st);
      return buildPortfolioSummary(st);
    }
    const tx = st.transactions.find((t) => t.id === tid);
    if (tx && method === "PATCH") {
      Object.assign(tx, body as Partial<PortfolioTransactionItem>);
      saveAlphaState(st);
      return tx;
    }
  }

  if (path === "/api/portfolio/swap/simulate" && method === "POST") {
    return simulateDemoSwap(st, body as PortfolioSwapSimulateRequest);
  }
  if (path === "/api/portfolio/swap/execute" && method === "POST") {
    const req = body as PortfolioSwapExecuteRequest;
    const sim = simulateDemoSwap(st, {
      buy_symbol: req.buy_symbol,
      buy_shares: req.buy_shares,
      buy_price: req.buy_price,
      buy_sleeve: req.buy_sleeve,
      funding_legs: req.funding_legs,
    });
    const sold_symbols: string[] = [];
    const trimmed_symbols: string[] = [];
    const adjustCash = req.adjust_cash !== false;

    for (const leg of sim.funding_legs) {
      const idx = st.holdings.findIndex((h) => h.symbol === leg.symbol);
      if (idx < 0) continue;
      if (leg.remaining_shares <= 0.0001) {
        st.holdings.splice(idx, 1);
        sold_symbols.push(leg.symbol);
      } else {
        st.holdings[idx].shares = leg.remaining_shares;
        st.holdings[idx].updated_at = nowIso();
        trimmed_symbols.push(leg.symbol);
      }
      st.transactions.unshift({
        id: nextNumericId(st.transactions, 1),
        symbol: leg.symbol,
        action: leg.remaining_shares <= 0.0001 ? "SELL" : "TRIM",
        shares_delta: -leg.sell_shares,
        price: leg.price,
        cash_delta: leg.proceeds_usd,
        realized_pnl: leg.realized_pnl_usd,
        exit_tag: leg.remaining_shares <= 0.0001 ? "Swap Exit" : "Swap Trim",
        notes: `Funded swap into ${sim.buy_symbol}`,
        created_at: nowIso(),
      });
    }

    const buyIdx = st.holdings.findIndex((h) => h.symbol === sim.buy_symbol);
    if (buyIdx >= 0) {
      const existing = st.holdings[buyIdx];
      const nextShares = existing.shares + sim.buy_shares;
      existing.avg_cost =
        nextShares > 0
          ? Math.round(((existing.shares * existing.avg_cost + sim.buy_shares * sim.buy_price) / nextShares) * 100) / 100
          : sim.buy_price;
      existing.shares = nextShares;
      if (req.stop_loss != null) existing.stop_loss = req.stop_loss;
      if (req.price_target != null) existing.price_target = req.price_target;
      existing.updated_at = nowIso();
    } else {
      st.holdings.push({
        symbol: sim.buy_symbol,
        shares: sim.buy_shares,
        avg_cost: sim.buy_price,
        stop_loss: req.stop_loss ?? Math.round(sim.buy_price * 0.88 * 100) / 100,
        price_target: req.price_target ?? Math.round(sim.buy_price * 1.2 * 100) / 100,
        target_weight_pct: null,
        sleeve: sim.buy_sleeve,
        notes: req.notes || "Opened via Playbook Swap Simulator",
        updated_at: nowIso(),
      });
    }
    st.transactions.unshift({
      id: nextNumericId(st.transactions, 1),
      symbol: sim.buy_symbol,
      action: buyIdx >= 0 ? "ADD" : "BUY",
      shares_delta: sim.buy_shares,
      price: sim.buy_price,
      cash_delta: -sim.buy_cost_usd,
      realized_pnl: null,
      notes: req.notes || "Playbook Swap Simulator execution",
      created_at: nowIso(),
    });

    if (adjustCash) {
      st.cash = Math.max(0, Math.round((st.cash + sim.net_cash_delta_usd) * 100) / 100);
    }
    if (req.remove_from_prebuy !== false) {
      st.prebuy = st.prebuy.filter((p) => p.symbol !== sim.buy_symbol);
    }
    saveAlphaState(st);

    const legsLabel = [...sold_symbols.map((s) => `Sold ${s}`), ...trimmed_symbols.map((s) => `Trimmed ${s}`)].join(", ");
    const res: PortfolioSwapExecuteResponse = {
      portfolio: buildPortfolioSummary(st),
      prebuy: buildPreBuySummary(st),
      summary: legsLabel ? `${legsLabel} -> Bought ${sim.buy_shares} ${sim.buy_symbol}` : `Bought ${sim.buy_shares} ${sim.buy_symbol}`,
      sold_symbols,
      trimmed_symbols,
      buy_symbol: sim.buy_symbol,
      net_cash_delta_usd: sim.net_cash_delta_usd,
      realized_pnl_usd: sim.estimated_realized_pnl_usd,
    };
    return res;
  }

  // Pre-Buy
  if (path === "/api/prebuy") {
    if (method === "POST") {
      const p = body as { symbol: string; stage?: string; sleeve?: string; target_entry?: number | null; stop_loss?: number | null; price_target?: number | null; planned_amount?: number | null; notes?: string };
      const sym = p.symbol.toUpperCase();
      const idx = st.prebuy.findIndex((x) => x.symbol === sym);
      const item = {
        symbol: sym,
        stage: p.stage || "researching",
        sleeve: p.sleeve || "core",
        target_entry: p.target_entry ?? seedFor(sym).price * 0.96,
        stop_loss: p.stop_loss ?? seedFor(sym).price * 0.85,
        price_target: p.price_target ?? seedFor(sym).price * seedFor(sym).base_mult,
        planned_amount: p.planned_amount ?? 10000,
        notes: p.notes || "",
        tranches_filled: 0,
        initial_planned_amount: p.planned_amount ?? 10000,
        added_at: nowIso(),
        updated_at: nowIso(),
      };
      if (idx >= 0) st.prebuy[idx] = { ...st.prebuy[idx], ...item };
      else st.prebuy.unshift(item);
      saveAlphaState(st);
    }
    return buildPreBuySummary(st);
  }
  if (path === "/api/prebuy/auto-plan" && method === "POST") {
    for (const item of st.prebuy) {
      const price = st.stocks.find((s) => s.symbol === item.symbol)?.price ?? seedFor(item.symbol).price;
      item.target_entry = Math.round(price * 0.97 * 100) / 100;
      item.stop_loss = Math.round(price * 0.88 * 100) / 100;
      item.planned_amount = item.planned_amount || 10000;
    }
    saveAlphaState(st);
    return buildPreBuySummary(st);
  }
  if (path === "/api/prebuy/impact") {
    const sym = (query.get("symbol") || "COST").toUpperCase();
    const amt = Number(query.get("amount") || 10000);
    const pf = buildPortfolioSummary(st);
    return {
      symbol: sym,
      sector: seedFor(sym).sector,
      trade_amount: amt,
      current_portfolio_value: pf.total_value,
      current_cash: st.cash,
      projected_cash: Math.max(0, st.cash - amt),
      projected_cash_pct: Math.round(((Math.max(0, st.cash - amt)) / pf.total_value) * 1000) / 10,
      current_sector_weight_pct: 12,
      projected_sector_weight_pct: 14,
      projected_position_weight_pct: Math.round((amt / pf.total_value) * 1000) / 10,
      same_sector_holdings: [],
      current_beta: pf.weighted_beta,
      projected_beta: pf.weighted_beta,
      warnings: st.cash - amt < (st.settings.investor_profile?.permanent_cash_buffer_usd ?? 150_000) ? ["Dips below permanent $150K cash buffer"] : [],
    } as PreBuyTradeImpactResponse;
  }
  if (path === "/api/prebuy/scorecard") {
    return { total_promotions: 3, win_rate_pct: 66.7, avg_return_pct: 11.4, avg_slippage_pct: -0.4, best_symbol: "NVDA", outcomes: [] } as PreBuyScorecardResponse;
  }
  if (path === "/api/prebuy/signal-backtest" || path === "/api/prebuy/signal-backtest/run") {
    const src = query.get("source") || "all";
    const rows = [
      { id: 1, source: "stock_memo", symbol: "NVDA", signal_date: "2026-11-18", action: "Strong Buy", direction: "long", conviction: "High", lens: "core_compounder", entry_price: 132.5, stop_loss: 121.9, target_price: 162.0, rationale: "Hyperscaler capex momentum intact.", ret_5d_pct: 3.1, ret_14d_pct: 8.4, ret_30d_pct: 14.2, alpha_5d_pct: 2.0, alpha_14d_pct: 6.1, alpha_30d_pct: 10.5, latest_return_pct: 14.2, days_elapsed: 30, path_outcome: "target_hit", exit_price: 162.0, exit_date: "2026-12-12", path_return_pct: 22.3 },
      { id: 2, source: "morning_brief", symbol: "COST", signal_date: "2026-11-25", action: "Buy / Stage", direction: "long", conviction: "Medium", lens: "balanced", entry_price: 902.0, stop_loss: 830.0, target_price: 980.0, rationale: "Defensive compounder near support.", ret_5d_pct: 1.8, ret_14d_pct: 4.2, ret_30d_pct: null, alpha_5d_pct: 0.9, alpha_14d_pct: 2.6, alpha_30d_pct: null, latest_return_pct: 4.8, days_elapsed: 18, path_outcome: "open", exit_price: 945.0, exit_date: "2026-12-20", path_return_pct: 4.8 },
      { id: 3, source: "quant_history", symbol: "AVGO", signal_date: "2026-11-10", action: "Strong Buy", direction: "long", conviction: "High", lens: "balanced", entry_price: 171.0, stop_loss: 157.3, target_price: 205.0, rationale: "Quant Strong Buy (84.2)", ret_5d_pct: -2.1, ret_14d_pct: -5.4, ret_30d_pct: -3.2, alpha_5d_pct: -1.5, alpha_14d_pct: -6.1, alpha_30d_pct: -4.8, latest_return_pct: -3.2, days_elapsed: 30, path_outcome: "stop_hit", exit_price: 155.8, exit_date: "2026-11-26", path_return_pct: -8.9 },
    ];
    const filtered = src === "all" ? rows : rows.filter((r) => r.source === src);
    return {
      generated_at: nowIso(),
      total_signals: filtered.length,
      directional_signals: filtered.length,
      evaluated_14d: filtered.length,
      resolved_paths: filtered.filter((r) => r.path_outcome === "target_hit" || r.path_outcome === "stop_hit").length,
      win_rate_5d_pct: 66.7,
      win_rate_14d_pct: 66.7,
      win_rate_30d_pct: 50.0,
      avg_return_14d_pct: 2.4,
      avg_alpha_14d_pct: 0.9,
      target_hit_rate_pct: 33.3,
      stop_hit_rate_pct: 33.3,
      profit_factor: 2.51,
      max_win_streak: 2,
      max_loss_streak: 1,
      by_source: [
        { label: "stock_memo", count: 1, directional_count: 1, evaluated_14d: 1, win_rate_14d_pct: 100, avg_return_14d_pct: 8.4, avg_alpha_14d_pct: 6.1, target_hits: 1, stop_hits: 0 },
        { label: "morning_brief", count: 1, directional_count: 1, evaluated_14d: 1, win_rate_14d_pct: 100, avg_return_14d_pct: 4.2, avg_alpha_14d_pct: 2.6, target_hits: 0, stop_hits: 0 },
        { label: "quant_history", count: 1, directional_count: 1, evaluated_14d: 1, win_rate_14d_pct: 0, avg_return_14d_pct: -5.4, avg_alpha_14d_pct: -6.1, target_hits: 0, stop_hits: 1 },
      ],
      by_verdict: [
        { label: "Strong Buy", count: 2, directional_count: 2, evaluated_14d: 2, win_rate_14d_pct: 50, avg_return_14d_pct: 1.5, avg_alpha_14d_pct: 0, target_hits: 1, stop_hits: 1 },
        { label: "Buy / Stage", count: 1, directional_count: 1, evaluated_14d: 1, win_rate_14d_pct: 100, avg_return_14d_pct: 4.2, avg_alpha_14d_pct: 2.6, target_hits: 0, stop_hits: 0 },
      ],
      signals: filtered,
    };
  }
  if (path === "/api/prebuy/ai-rank") {
    return {
      headline: "Prioritize COST & ASML staged pullbacks while keeping $150K cash floor intact",
      summary: "Deploy only from the $12.4K above-floor deployable bucket unless rotating out of mature swings.",
      ranked_picks: [
        { rank: 1, symbol: "COST", action: "Starter Position", suggested_allocation: 10000, rationale: "High durability consumer compounder right on strike price.", risk_flag: "Elevated P/E multiple" },
        { rank: 2, symbol: "ASML", action: "Wait for Pullback", suggested_allocation: 8000, rationale: "Wait for $735 support touch before opening 1/2 tranche.", risk_flag: "Elevated semi capex cycle" },
      ],
      portfolio_fit_notes: ["Respects 35% sector cap by focusing outside U.S. mega-cap software."],
      cash_plan: "Keep $150,000 permanent safety cash untouched.",
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
      include_portfolio: true,
    } as PreBuyAiRankResponse;
  }
  const pbPromoteMatch = path.match(/^\/api\/prebuy\/([^/]+)\/promote$/);
  if (pbPromoteMatch && method === "POST") {
    const sym = decodeURIComponent(pbPromoteMatch[1]).toUpperCase();
    const p = body as { shares: number; avg_cost: number; stop_loss?: number | null; price_target?: number | null; notes?: string; deduct_cash?: boolean; keep_in_prebuy?: boolean };
    st.holdings.push({ symbol: sym, shares: p.shares, avg_cost: p.avg_cost, stop_loss: p.stop_loss ?? null, price_target: p.price_target ?? null, target_weight_pct: null, sleeve: "core", notes: p.notes || "Promoted from Pre-Buy", updated_at: nowIso() });
    if (p.deduct_cash) st.cash = Math.max(0, st.cash - p.shares * p.avg_cost);
    if (!p.keep_in_prebuy) st.prebuy = st.prebuy.filter((x) => x.symbol !== sym);
    saveAlphaState(st);
    return { prebuy: buildPreBuySummary(st), portfolio: buildPortfolioSummary(st) };
  }
  const pbSymMatch = path.match(/^\/api\/prebuy\/([^/]+)$/);
  if (pbSymMatch) {
    const sym = decodeURIComponent(pbSymMatch[1]).toUpperCase();
    if (method === "DELETE") {
      st.prebuy = st.prebuy.filter((x) => x.symbol !== sym);
      saveAlphaState(st);
    } else if (method === "PATCH") {
      const found = st.prebuy.find((x) => x.symbol === sym);
      if (found) {
        Object.assign(found, body as Partial<typeof found>, { updated_at: nowIso() });
        saveAlphaState(st);
      }
    }
    return buildPreBuySummary(st);
  }

  // Endgame
  if (path === "/api/endgame") {
    return {
      plan: st.endgamePlan,
      projection: buildEndgameProjection(st.endgamePlan, st),
      scenarios: st.endgameScenarios,
      cached_review: {
        grade: "A",
        readiness_verdict: "On Track — Coast FI Achieved",
        summary: "Your sample $500K Alpha book + retirement accounts compound past FI age 58 with strong Monte Carlo resilience.",
        strengths: ["Barbell cash reserve covers 18+ months of baseline spending.", "Zero single-account tax concentration."],
        risks: ["Early healthcare bridge (age 58–64) requires taxable liquidity planning."],
        action_plan: ["Continue maxing tax-advantaged buckets while maintaining $150K safety reserve."],
        model_used: "credenza-demo",
        generated_at: nowIso(),
        cached: true,
      },
    } as EndgameWorkspaceResponse;
  }
  if (path === "/api/endgame/plan" && method === "PUT") {
    st.endgamePlan = body as EndgamePlan;
    saveAlphaState(st);
    return { plan: st.endgamePlan, projection: buildEndgameProjection(st.endgamePlan, st) };
  }
  if (path === "/api/endgame/simulate" && method === "POST") {
    return buildEndgameProjection(body as EndgamePlan, st);
  }
  if (path === "/api/endgame/scenarios") {
    if (method === "POST") {
      const p = body as { name: string; description?: string; plan?: EndgamePlan };
      const item: EndgameScenarioItem = {
        id: nextNumericId(st.endgameScenarios, 1),
        name: p.name,
        description: p.description || "",
        plan: p.plan || st.endgamePlan,
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.endgameScenarios.push(item);
      saveAlphaState(st);
      return item;
    }
    return st.endgameScenarios;
  }
  if (path === "/api/endgame/scenarios/compare" && method === "POST") {
    const items = st.endgameScenarios.map((sc) => {
      const proj = buildEndgameProjection(sc.plan, st);
      return {
        key: `sc-${sc.id}`,
        name: sc.name,
        description: sc.description,
        retire_ages_label: `${sc.plan.primary_retire_age} / ${sc.plan.spouse_retire_age}`,
        success_rate_pct: proj.monte_carlo.success_rate_pct,
        retire_nest_egg_real: proj.summary.projected_retire_nest_egg_real,
        fi_progress_pct: proj.summary.fi_progress_pct,
        ending_legacy_real: proj.summary.ending_legacy_real,
        lifetime_taxes_real: proj.summary.lifetime_taxes_real,
        funded_through_age: proj.summary.funded_through_age,
        retire_dividend_coverage_pct: proj.summary.retire_dividend_coverage_pct,
        combined_ss_monthly: proj.summary.combined_ss_monthly,
        combined_pension_monthly: 0,
        trajectory: proj.monte_carlo.bands,
      };
    });
    return { items };
  }
  const scDelMatch = path.match(/^\/api\/endgame\/scenarios\/(\d+)$/);
  if (scDelMatch && method === "DELETE") {
    const sid = Number(scDelMatch[1]);
    st.endgameScenarios = st.endgameScenarios.filter((x) => x.id !== sid);
    saveAlphaState(st);
    return { deleted: true };
  }
  if (path === "/api/endgame/ai-review") {
    return {
      grade: "A",
      readiness_verdict: "On Track — Demo Stress Test Clear",
      summary: "Even with a 2.5% inflation drag, diversified taxable/Roth buckets fund full spending through age 92.",
      strengths: ["Strong Social Security deferral bridge at age 67.", "Barbell cash covers sequence-of-returns shocks."],
      risks: ["Monitor healthcare premium inflation between ages 58 and 65."],
      action_plan: ["Use Roth conversion headroom during low-bracket transition years."],
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
    } as EndgameAiReviewResponse;
  }

  // Markets, News, Insider, YouTube, AI Brief/Copilot
  if (path === "/api/markets/retail-buzz") {
    const heldSet = new Set(st.holdings.map((h) => h.symbol));
    const wlSet = new Set(st.stocks.filter((s) => s.in_watchlist === 1).map((s) => s.symbol));
    const base = [
      { rank: 1, ticker: "SPY", name: "SPDR S&P 500 ETF Trust", mentions: 275, upvotes: 712, rank_24h_ago: 1, mentions_24h_ago: 112 },
      { rank: 2, ticker: "NVDA", name: "NVIDIA Corporation", mentions: 257, upvotes: 631, rank_24h_ago: 2, mentions_24h_ago: 98 },
      { rank: 3, ticker: "MSFT", name: "Microsoft Corporation", mentions: 118, upvotes: 294, rank_24h_ago: 5, mentions_24h_ago: 71 },
      { rank: 4, ticker: "ASML", name: "ASML Holding N.V.", mentions: 96, upvotes: 221, rank_24h_ago: 11, mentions_24h_ago: 36 },
      { rank: 5, ticker: "AMZN", name: "Amazon.com, Inc.", mentions: 82, upvotes: 184, rank_24h_ago: 6, mentions_24h_ago: 55 },
      { rank: 6, ticker: "GOOG", name: "Alphabet Inc.", mentions: 74, upvotes: 162, rank_24h_ago: 7, mentions_24h_ago: 48 },
      { rank: 7, ticker: "XOM", name: "Exxon Mobil Corporation", mentions: 58, upvotes: 132, rank_24h_ago: 18, mentions_24h_ago: 21 },
      { rank: 8, ticker: "AVGO", name: "Broadcom Inc.", mentions: 44, upvotes: 109, rank_24h_ago: 10, mentions_24h_ago: 31 },
    ];
    const items = base.map((x) => {
      const ratio = Math.round((x.mentions / x.mentions_24h_ago) * 100) / 100;
      const surging = x.mentions >= 25 && (ratio >= 2.0 || (x.rank <= 15 && x.mentions >= 60));
      return {
        ...x,
        mention_ratio_24h: ratio,
        mention_delta_pct: Math.round(((x.mentions - x.mentions_24h_ago) / x.mentions_24h_ago) * 1000) / 10,
        rank_change: x.rank_24h_ago - x.rank,
        crowding_level: surging ? "Surging Buzz" : x.rank <= 30 ? "High Buzz" : "Active Buzz",
        tone: surging ? "warning" : x.rank <= 30 ? "info" : "neutral",
        in_watchlist: wlSet.has(x.ticker),
        in_portfolio: heldSet.has(x.ticker),
      };
    });
    return {
      available: true,
      status: "ok",
      source: "ApeWisdom (Reddit)",
      fetched_at: nowIso(),
      cached: false,
      total_ranked: 100,
      items,
      error: null,
    } as RetailBuzzFeedResponse;
  }

  if (path === "/api/markets/macro-horizon") {
    return {
      generated_at: nowIso(),
      market_date_et: todayIsoDate(),
      composite_score: 26,
      tone: "bullish",
      quadrant: "Goldilocks",
      regime_label: "Expansion / Disinflation",
      growth_axis: 32,
      inflation_axis: -18,
      growth_momentum: 12,
      inflation_momentum: -8,
      drift_target: "Goldilocks",
      drift_label: "Anchored in Goldilocks",
      pillars: [
        {
          key: "liquidity",
          name: "Liquidity Plumbing",
          weight: 0.2,
          score: 24,
          tone: "bullish",
          status: "Expanding",
          summary: "Fed/TGA/RRP net reserves, SOFR repo spread, bank credit, M2 money supply YoY, and Broad US Dollar.",
          indicators: [
            {
              key: "net_liquidity",
              name: "US Net Liquidity",
              value: 5810.0,
              display_value: "$5.81T",
              delta_label: "+95B (4W) · TGA $850B · RRP $25B",
              status: "Expanding",
              tone: "bullish",
              source: "FRED + Treasury",
              as_of: todayIsoDate(),
              sparkline: [5690, 5710, 5740, 5765, 5810],
              why_it_matters: "Tracks actual reserve dollars in US financial plumbing.",
              bullish_rule: "Rising 4W net liquidity supports multiples.",
              bearish_rule: "Sharp TGA builds drain reserves.",
              lead_time: "1–3 weeks",
            },
            {
              key: "m2_supply",
              name: "M2 Money Supply YoY",
              value: 5.2,
              display_value: "+5.2% YoY",
              delta_label: "$23.62T",
              status: "Expanding",
              tone: "bullish",
              source: "FRED M2SL",
              as_of: todayIsoDate(),
              sparkline: [22.4, 22.8, 23.1, 23.4, 23.62],
              why_it_matters: "Broad liquidity in checking, savings, and money-market funds.",
              bullish_rule: "Steady +3% to +7% YoY supports nominal growth.",
              bearish_rule: "Contraction <0% YoY or surge >10% YoY.",
              lead_time: "3–6 months",
            },
          ],
        },
        {
          key: "credit",
          name: "Credit & Lending",
          weight: 0.2,
          score: 30,
          tone: "bullish",
          status: "Benign",
          summary: "HY/CCC/IG corporate spreads (bifurcation watch), Chicago Fed NFCI, and Fed SLOOS bank lending standards.",
          indicators: [
            {
              key: "ig_oas",
              name: "IG Corporate Spread (OAS)",
              value: 92,
              display_value: "92 bps",
              delta_label: "-3 bps (4W)",
              status: "Tight / Benign",
              tone: "bullish",
              source: "FRED BAMLC0A0CM",
              as_of: todayIsoDate(),
              sparkline: [98, 96, 95, 93, 92],
              why_it_matters: "Blue-chip credit risk paired against CCC distress to detect bifurcation.",
              bullish_rule: "Tight spreads (<105 bps).",
              bearish_rule: "Spreads >=140 bps or +20 bps 4W.",
              lead_time: "2–6 weeks",
            },
          ],
        },
        {
          key: "growth_inflation",
          name: "Growth & Inflation",
          weight: 0.15,
          score: 28,
          tone: "bullish",
          status: "Constructive",
          summary: "GDPNow, WEI, OECD CLI, 10Y–2Y/3M curve, Freight vs. Core PCE YoY, 10Y real yields, 5Y5Y, and WTI crude.",
          indicators: [
            {
              key: "core_pce",
              name: "Core PCE Inflation YoY",
              value: 2.3,
              display_value: "+2.3% YoY",
              delta_label: "Fed target 2.0%",
              status: "On Target",
              tone: "bullish",
              source: "FRED PCEPILFE",
              as_of: todayIsoDate(),
              sparkline: [2.7, 2.6, 2.5, 2.4, 2.3],
              why_it_matters: "Fed's official inflation gauge.",
              bullish_rule: "<=2.4% YoY supports easing.",
              bearish_rule: ">=2.9% YoY keeps Fed hawkish.",
              lead_time: "1–3 months for FOMC pricing",
            },
          ],
        },
        {
          key: "labor_wages",
          name: "Labor & Wages",
          weight: 0.15,
          score: 32,
          tone: "bullish",
          status: "Healthy",
          summary: "Initial & continued claims, Sahm Rule/U-3, Temp Help 6–9M canary, JOLTS quits/openings, and hourly wage inflation.",
          indicators: [
            {
              key: "claims",
              name: "Initial Jobless Claims",
              value: 188,
              display_value: "188k",
              delta_label: "-6k (4W)",
              status: "Tight Labor",
              tone: "bullish",
              source: "FRED ICSA",
              as_of: todayIsoDate(),
              sparkline: [204, 199, 195, 192, 188],
              why_it_matters: "Timeliest read on weekly layoffs.",
              bullish_rule: "Sub-235k or falling 4W.",
              bearish_rule: "Breakouts above 260k–300k.",
              lead_time: "2–4 weeks",
            },
            {
              key: "continued_claims",
              name: "Continued Claims",
              value: 1.64,
              display_value: "1.64M",
              delta_label: "-42k (4W)",
              status: "Fast Rehiring",
              tone: "bullish",
              source: "FRED CCSA",
              as_of: todayIsoDate(),
              sparkline: [1.74, 1.71, 1.68, 1.66, 1.64],
              why_it_matters: "Catches rehiring freezes ('low fire, low hire').",
              bullish_rule: "Sub-1.75M and falling 4W.",
              bearish_rule: "Above 1.95M or rising >=8% 13W.",
              lead_time: "4–8 weeks ahead of U-3",
            },
            {
              key: "wage_growth",
              name: "Avg Hourly Earnings YoY",
              value: 3.0,
              display_value: "+3.0% YoY",
              delta_label: "$38.10/hr",
              status: "Goldilocks",
              tone: "bullish",
              source: "FRED CES0500000003",
              as_of: todayIsoDate(),
              sparkline: [3.4, 3.3, 3.2, 3.1, 3.0],
              why_it_matters: "Balances consumer income vs. Fed inflation pressure.",
              bullish_rule: "Goldilocks band 2.5%–3.7% YoY.",
              bearish_rule: ">=4.2% YoY hawkish risk or <=1.8% stall.",
              lead_time: "1–3 months for Fed pricing",
            },
          ],
        },
        {
          key: "positioning_odds",
          name: "Positioning & Forward Odds",
          weight: 0.15,
          score: 18,
          tone: "bullish",
          status: "Supportive",
          summary: "CFTC E-mini (HF+AM), 10Y/VIX futures positioning, active Recession odds, and live Kalshi Fed Rate Path.",
          indicators: [],
        },
        {
          key: "cross_asset_internal",
          name: "Cross-Asset & Alpha Internals",
          weight: 0.15,
          score: 24,
          tone: "bullish",
          status: "Risk-On",
          summary: "SKEW/VVIX hedging, cyclical canaries, RSP/SPY & HYG/LQD confirmers, Copper/Gold, and Street-calibrated Alpha internals.",
          indicators: [],
        },
      ],
      divergences: [],
      prediction_markets: [
        {
          source: "Kalshi",
          title: "Will there be a recession in 2027?",
          category: "Recession",
          probability_pct: 22.0,
          volume_usd: 1366765,
          volume_24h_usd: 8401,
          open_interest_usd: 527557,
          ticker: "KXRECSSNBER-27",
          close_time: "2027-12-31T23:59:00Z",
          subtitle: "Yes",
        },
        {
          source: "Kalshi",
          title: "Will the Federal Reserve maintain rates at its next meeting?",
          category: "FOMC Next",
          probability_pct: 63.0,
          volume_usd: 270132,
          volume_24h_usd: 19400,
          open_interest_usd: 123695,
          ticker: "KXFEDDECISION-27JAN-H0",
          close_time: "2027-01-27T19:00:00Z",
          subtitle: "Fed maintains rate",
        },
        {
          source: "Kalshi",
          title: "Will the unemployment rate (U-3) be above 4.0%?",
          category: "Jobs (U-3)",
          probability_pct: 45.0,
          volume_usd: 183565,
          volume_24h_usd: 6200,
          open_interest_usd: 122380,
          ticker: "KXU3-27JAN-T4.0",
          close_time: "2027-01-08T13:30:00Z",
          subtitle: "Above 4.0%",
        },
        {
          source: "Polymarket",
          title: "US recession by end of 2026?",
          category: "Recession",
          probability_pct: 2.5,
          volume_usd: 2600000,
        },
      ],
      cftc_positioning: [
        { key: "spx", label: "E-mini S&P 500", report_date: todayIsoDate(), open_interest: 2520000, lev_net_pct: -6.3, am_net_pct: 35.7, lev_chg_4w: 1.4, am_chg_4w: 0.8 },
      ],
      oecd_cli: { USA: { period: "2026-11", value: 100.6, delta_3m: 0.25, sparkline: [100.2, 100.4, 100.6] } },
      internal_pulse: { pct_above_50dma: 62.0, pct_above_200dma: 66.0, breadth_net_7d: 18 },
      labor_pulse: {
        score: 32,
        tone: "bullish",
        status: "Healthy",
        claims_k: 188,
        continued_claims_m: 1.64,
        unemp_pct: 4.0,
        sahm: -0.03,
        temp_help_yoy_pct: 1.8,
        jolts_quits_pct: 2.1,
        jolts_openings_m: 7.74,
        wage_yoy_pct: 3.0,
      },
      action_posture: {
        quadrant: "Goldilocks",
        regime_label: "Expansion / Disinflation",
        tone: "bullish",
        equity_exposure_band: "75%–95% Invested",
        cash_posture: "Minimal reserve above Barbell safety buffer",
        entry_rule: "Standard tranche sizing on pullbacks above 20D/50D SMAs.",
        exit_rule: "Give core compounders room; trail stops below 50D SMA.",
        tranche_modifier: 1.0,
        buy_hurdle_delta_pct: 0.0,
        favored_sectors: ["Technology", "Communication Services", "Consumer Cyclical", "Industrials"],
        headwind_sectors: ["Utilities", "Consumer Defensive", "Energy"],
        historical_examples: "2017 Global Sync Expansion, 2023–2024 AI Disinflation Run",
        education_summary: "Rising growth with contained inflation supports duration compounders.",
      },
      playbooks: [],
      history: [],
    } as MacroHorizonResponse;
  }
  if (path === "/api/markets/ai-diffusion") {
    return {
      generated_at: nowIso(),
      composite_score: 64.2,
      regime: "Diffusing",
      tone: "bullish",
      verdict: "Real-economy adoption, SaaS monetization, and physical buildout are confirming each other — broadening AI from Big Tech CapEx into an economic engine.",
      capex_monetization_spread_pp: -14.5,
      white_collar_labor: {
        status: "AI Compression",
        tone: "watch",
        summary: "Info & Tech payrolls are down -3.8% YoY while labor productivity climbs +3.10% YoY and broad U-3 holds at 4.0% — consistent with white-collar efficiency gains (margin tailwind / per-seat SaaS watch).",
        info_payrolls_k: 2739,
        info_payrolls_yoy_pct: -3.8,
        info_payrolls_6m_pct: -2.1,
        info_date: "2026-11-01",
        prof_services_k: 22588,
        prof_services_yoy_pct: 0.9,
        prof_services_date: "2026-11-01",
        bachelors_unemp_pct: 2.4,
        bachelors_unemp_yoy_pp: -0.5,
        headline_unemp_pct: 4.0,
        headline_unemp_yoy_pp: -0.5,
        bachelors_vs_headline_pp: -1.6,
        unemp_date: "2026-11-01",
        productivity_yoy_pct: 3.1,
      },
      pillars: [
        {
          id: "micro",
          label: "Micro-Economy",
          subtitle: "Census BTOS, Business Apps, Indie Launches & SMB/Gig",
          score: 66.4,
          weight_pct: 35,
          metrics: [
            { label: "Census BTOS AI Use", value: "24.7%", delta: "+2.4 pp (6p)" },
            { label: "6M Forward Intent", value: "29.0%", delta: "56% non-tech ≥20%" },
            { label: "High-Propensity Apps", value: "143,993", delta: "+12.0% YoY" },
            { label: "HN 'Show HN' AI Share", value: "23.0%", delta: "1,171 / 30d (+3% MoM)" },
            { label: "SMB Tooling Rev YoY", value: "+18.4%", delta: "Gig: +4.1%" },
          ],
        },
        {
          id: "enterprise",
          label: "Enterprise Monetization",
          subtitle: "Hyperscaler CapEx vs. SaaS Revenue & Productivity",
          score: 61.5,
          weight_pct: 40,
          metrics: [
            { label: "Hyperscaler CapEx YoY", value: "+36.2%", delta: "TTM $340B" },
            { label: "SaaS Basket Rev YoY", value: "+21.7%", delta: "Spread -14.5 pp" },
            { label: "Labor Productivity YoY", value: "+3.10%", delta: "2026-07-01" },
          ],
        },
        {
          id: "physical",
          label: "Physical Backbone",
          subtitle: "Power Load, Electronics Orders & Edge Hardware",
          score: 65.5,
          weight_pct: 25,
          metrics: [
            { label: "Electronics Orders YoY", value: "+14.8%", delta: "$31.3B" },
            { label: "Core CapEx Orders YoY", value: "+9.4%", delta: "$280.8B" },
            { label: "Electric Power IP YoY", value: "+2.1%", delta: "2026-11-01" },
            { label: "Edge Hardware Rev YoY", value: "+8.9%", delta: "GM 46.2%" },
          ],
        },
      ],
      divergences: [
        { id: "real_economy_broadening", kind: "bullish", title: "Real-Economy Adoption Broadening", detail: "Census BTOS shows 24.7% of U.S. businesses using AI alongside +12.0% YoY high-propensity applications.", metric_badge: "BTOS 24.7%" },
        { id: "productivity_inflection", kind: "bullish", title: "Labor Productivity Inflecting", detail: "Nonfarm labor productivity (OPHNFB) is up +3.10% YoY.", metric_badge: "OPHNFB +3.1%" },
        { id: "white_collar_ai_compression", kind: "watch", title: "White-Collar AI Compression", detail: "Info & Tech payrolls are down -3.8% YoY while labor productivity climbs +3.10% YoY.", metric_badge: "USINFO -3.8% · Prod +3.1%" },
      ],
      btos: {
        latest_period: "202625",
        business_ai: {
          question_id: "7",
          latest_period: "202625",
          latest_pct: 24.7,
          delta_6p_pp: 2.4,
          history: [
            { period: "202618", pct: 21.8 },
            { period: "202620", pct: 22.9 },
            { period: "202622", pct: 23.6 },
            { period: "202624", pct: 24.6 },
            { period: "202625", pct: 24.7 },
          ],
        },
        sectors: [
          { code: "51", name: "Information & Software", pct: 48.7, period: "202625", delta_3p_pp: 3.1, is_tech: true },
          { code: "54", name: "Professional & Tech Services", pct: 43.2, period: "202625", delta_3p_pp: 2.4, is_tech: true },
          { code: "52", name: "Finance & Insurance", pct: 36.5, period: "202625", delta_3p_pp: 1.9, is_tech: false },
          { code: "61", name: "Educational Services", pct: 35.4, period: "202625", delta_3p_pp: 2.8, is_tech: false },
          { code: "31", name: "Manufacturing", pct: 24.8, period: "202625", delta_3p_pp: 2.2, is_tech: false },
        ],
        non_tech_median_pct: 22.5,
        non_tech_breadth_20_pct: 56.0,
      },
      fred: {
        BAHBATOTALSAUS: {
          id: "BAHBATOTALSAUS",
          label: "High-Propensity Biz Apps",
          unit: "apps",
          freq: "monthly",
          latest_date: "2026-11-01",
          latest_value: 143993,
          yoy_pct: 12.0,
          delta_6m_pct: 5.4,
          history: [
            { date: "2026-07-01", value: 136000 },
            { date: "2026-09-01", value: 140500 },
            { date: "2026-11-01", value: 143993 },
          ],
        },
        USINFO: {
          id: "USINFO",
          label: "Info & Tech Payrolls",
          unit: "k",
          freq: "monthly",
          latest_date: "2026-11-01",
          latest_value: 2739,
          yoy_pct: -3.8,
          delta_6m_pct: -2.1,
          history: [{ date: "2026-05-01", value: 2798 }, { date: "2026-11-01", value: 2739 }],
        },
        USPBS: {
          id: "USPBS",
          label: "Prof & Biz Services Payrolls",
          unit: "k",
          freq: "monthly",
          latest_date: "2026-11-01",
          latest_value: 22588,
          yoy_pct: 0.9,
          delta_6m_pct: 0.4,
          history: [{ date: "2026-05-01", value: 22498 }, { date: "2026-11-01", value: 22588 }],
        },
        LNS14027662: {
          id: "LNS14027662",
          label: "Bachelor's+ Unemployment",
          unit: "%",
          freq: "monthly",
          latest_date: "2026-11-01",
          latest_value: 2.4,
          yoy_pp: -0.5,
          history: [{ date: "2025-11-01", value: 2.9 }, { date: "2026-11-01", value: 2.4 }],
        },
        UNRATE: {
          id: "UNRATE",
          label: "Headline Unemployment (U-3)",
          unit: "%",
          freq: "monthly",
          latest_date: "2026-11-01",
          latest_value: 4.0,
          yoy_pp: -0.5,
          history: [{ date: "2025-11-01", value: 4.5 }, { date: "2026-11-01", value: 4.0 }],
        },
      },
      hn: { ai_launches_30d: 1171, ai_launches_prior_30d: 1134, mom_pct: 3.3, total_show_hn_30d: 5100, ai_share_pct: 23.0 },
      value_chain: {
        diffusion_rotation_spread_3m: 4.2,
        layers: [
          { id: "power_grid", label: "Power & Grid", layer_tag: "Layer 0", ret_1m_pct: 2.4, ret_3m_pct: 8.6, tickers: [{ symbol: "CEG", price: 242, ret_1m_pct: 3.1, ret_3m_pct: 9.2 }] },
          { id: "silicon", label: "Silicon", layer_tag: "Layer 1", ret_1m_pct: 1.8, ret_3m_pct: 7.4, tickers: [{ symbol: "NVDA", price: 145, ret_1m_pct: 2.0, ret_3m_pct: 8.1 }] },
          { id: "cloud", label: "Cloud", layer_tag: "Layer 2", ret_1m_pct: 3.2, ret_3m_pct: 10.4, tickers: [{ symbol: "MSFT", price: 440, ret_1m_pct: 3.0, ret_3m_pct: 9.5 }] },
          { id: "apps_smb", label: "Apps & SMB", layer_tag: "Layer 3", ret_1m_pct: 4.5, ret_3m_pct: 12.2, tickers: [{ symbol: "SHOP", price: 118, ret_1m_pct: 5.1, ret_3m_pct: 14.3 }] },
        ],
      },
      baskets: {
        hyperscalers: { tickers: [{ symbol: "MSFT", capex_yoy_pct: 31.8, capex_ttm_b: 135.9 }], capex_ttm_total_b: 340, capex_q_total_b: 92, capex_yoy_median_pct: 36.2, revenue_yoy_median_pct: 16.4 },
        enterprise_saas: { tickers: [{ symbol: "NOW", revenue_yoy_pct: 21.7 }], revenue_yoy_median_pct: 21.7 },
        smb_gig: { tickers: [{ symbol: "SHOP", revenue_yoy_pct: 25.1 }, { symbol: "UPWK", revenue_yoy_pct: 4.1 }], smb_revenue_yoy_median_pct: 18.4, gig_revenue_yoy_median_pct: 4.1, combined_revenue_yoy_median_pct: 14.2 },
        edge_hardware: { tickers: [{ symbol: "AAPL", revenue_yoy_pct: 7.2, gross_margin_pct: 46.8 }], revenue_yoy_median_pct: 8.9, gross_margin_median_pct: 46.2 },
      },
    };
  }
  if (path === "/api/markets/ai-credit") {
    return {
      generated_at: nowIso(),
      composite_score: 56.4,
      regime: "Selective / Bifurcated",
      tone: "neutral",
      verdict: "Capital remains open for contracted ARR software (Databricks) and hyperscaler-backed JVs, while unsecured neocloud debt faces sharper scrutiny.",
      pillars: [
        {
          id: "macro_fuel",
          title: "Macro Credit Fuel",
          subtitle: "Spreads, SOFR & Bank Standards",
          score: 64.2,
          weight_pct: 35,
          metrics: [
            { label: "SOFR Overnight", value: "4.20%", delta: "2026-12-30" },
            { label: "US High Yield OAS", value: "3.56%", delta: "+0.14pp 3M" },
            { label: "BBB Corporate OAS", value: "1.21%", delta: "2026-12-30" },
            { label: "SLOOS Tightening", value: "+1.7%", delta: "2026-10-01" },
          ],
        },
        {
          id: "lender_health",
          title: "Lender & BDC Health",
          subtitle: "Alt Managers, BDC Returns & P/NAV",
          score: 54.0,
          weight_pct: 35,
          metrics: [
            { label: "Alt-Manager 3M Med", value: "+4.2%", delta: "+0.6pp vs SPY" },
            { label: "BDC Basket 3M Med", value: "-1.1%", delta: "-4.7pp vs SPY" },
            { label: "BDC Median P/NAV", value: "0.94x", delta: "≥0.95x healthy" },
            { label: "BDC Median Yield", value: "9.8%", delta: "Trailing income" },
          ],
        },
        {
          id: "borrower_stress",
          title: "Borrower & Structure Health",
          subtitle: "Neocloud Equity, Drawdowns & Filings",
          score: 49.8,
          weight_pct: 30,
          metrics: [
            { label: "AI Infra 3M Med", value: "-3.4%", delta: "-7.0pp vs SPY" },
            { label: "52W Drawdown Med", value: "-24.5%", delta: "7 public names" },
            { label: "SEC 10-Q/10-K Hits", value: "330", delta: "Since Jul 2025" },
            { label: "Watch/Stress Deals", value: "1/16", delta: "Tracked ledger" },
          ],
        },
      ],
      signals: [
        { id: "hy_oas_tight", kind: "bullish", title: "Public Credit Spreads Wide Open", detail: "US High Yield OAS at 3.56% keeps refinancing windows open for private credit and infra ABS.", metric_badge: "HY OAS 3.56%" },
        { id: "gpu_treadmill_bifurcation", kind: "watch", title: "Secured SPV vs. Unsecured Parent Split", detail: "Ring-fenced GPU loans hold par while parent-level unsecured neocloud notes trade wider.", metric_badge: "3-yr chip vs 5-yr debt" },
        { id: "databricks_arr_benchmark", kind: "bullish", title: "Databricks ARR Benchmark Pricing", detail: "At SOFR 4.20%, first-lien ARR loans at +450 bps imply ~8.70% all-in floating cost.", metric_badge: "Est. 8.70%" },
      ],
      volume_summary: {
        total_tracked_b: 109.55,
        deal_count: 16,
        stress_deal_count: 1,
        bifurcated_deal_count: 4,
        buckets: [
          { id: "arr_software", label: "ARR Software Credit", short_label: "ARR Software", volume_b: 14.55, share_pct: 13.3, deal_count: 5, typical_spread: "SOFR + 100–450 bps", collateral_summary: "Contracted enterprise SaaS & data platform ARR.", key_risk: "Churn or valuation compression before IPO.", anchor_example: "Databricks ($7.05B total), OpenAI ($4B)" },
          { id: "gpu_neocloud", label: "GPU Neocloud Debt", short_label: "GPU Neocloud", volume_b: 30.80, share_pct: 28.1, deal_count: 7, typical_spread: "SOFR + 550–850 bps", collateral_summary: "Nvidia GPU clusters + compute off-take contracts.", key_risk: "3-year chip depreciation vs. 5–7-year debt.", anchor_example: "CoreWeave, xAI ($5B), Crusoe ($3.4B)" },
          { id: "dc_infra_jv", label: "Data Center & Power JVs", short_label: "Data Center JV", volume_b: 64.20, share_pct: 58.6, deal_count: 4, typical_spread: "SOFR + 175–350 bps / IG ABS", collateral_summary: "Land, powered shells, 15–20 yr hyperscaler leases.", key_risk: "Grid-interconnect delays & rate duration.", anchor_example: "Meta–Blue Owl Hyperion ($27B), Oracle ($18B)" },
        ],
        structures: [
          { structure: "Infra JV / ABS", volume_b: 67.60, share_pct: 61.7, deal_count: 5 },
          { structure: "GPU-Backed / DDTL", volume_b: 27.40, share_pct: 25.0, deal_count: 6 },
          { structure: "ARR Term Loan", volume_b: 8.05, share_pct: 7.3, deal_count: 3 },
          { structure: "Bank Revolver", volume_b: 6.50, share_pct: 5.9, deal_count: 2 },
        ],
      },
      fred: {
        SOFR: { id: "SOFR", label: "SOFR Overnight Rate", unit: "%", freq: "daily", latest_date: "2026-12-30", latest_value: 4.2, delta_1m: -0.05, delta_3m: -0.25, yoy_pct: -8.2, history: [{ date: "2026-06-01", value: 4.45 }, { date: "2026-09-01", value: 4.32 }, { date: "2026-12-30", value: 4.2 }] },
        BAMLH0A0HYM2: { id: "BAMLH0A0HYM2", label: "US High Yield OAS", unit: "%", freq: "daily", latest_date: "2026-12-30", latest_value: 3.56, delta_1m: 0.08, delta_3m: 0.14, yoy_pct: 4.1, history: [{ date: "2026-06-01", value: 3.31 }, { date: "2026-09-01", value: 3.42 }, { date: "2026-12-30", value: 3.56 }] },
        BAMLC0A4CBBB: { id: "BAMLC0A4CBBB", label: "BBB Corporate OAS", unit: "%", freq: "daily", latest_date: "2026-12-30", latest_value: 1.21, delta_1m: 0.02, delta_3m: 0.04, yoy_pct: 2.0, history: [{ date: "2026-06-01", value: 1.15 }, { date: "2026-09-01", value: 1.17 }, { date: "2026-12-30", value: 1.21 }] },
        DRTSCILM: { id: "DRTSCILM", label: "Banks Tightening C&I (SLOOS)", unit: "%", freq: "quarterly", latest_date: "2026-10-01", latest_value: 1.7, delta_1m: -1.2, delta_3m: -2.0, yoy_pct: null, history: [{ date: "2026-01-01", value: 6.2 }, { date: "2026-07-01", value: 3.7 }, { date: "2026-10-01", value: 1.7 }] },
      },
      baskets: {
        benchmarks: { spy_ret_3m_pct: 3.6, hyg_ret_3m_pct: 1.2, jpm_ret_3m_pct: 5.1, ms_ret_3m_pct: 6.0 },
        lenders: {
          ret_1m_median_pct: 1.2, ret_3m_median_pct: 4.2, drawdown_52w_median_pct: -12.4, vs_spy_3m_pp: 0.6,
          tickers: [
            { symbol: "BX", name: "Blackstone", price: 111.44, ret_1m_pct: 1.8, ret_3m_pct: 4.9, drawdown_52w_pct: -11.2 },
            { symbol: "OWL", name: "Blue Owl Capital", price: 9.14, ret_1m_pct: -0.9, ret_3m_pct: -2.1, drawdown_52w_pct: -21.0 },
            { symbol: "APO", name: "Apollo Global", price: 112.75, ret_1m_pct: 2.1, ret_3m_pct: 5.6, drawdown_52w_pct: -9.8 },
            { symbol: "ARES", name: "Ares Management", price: 126.26, ret_1m_pct: 1.4, ret_3m_pct: 4.2, drawdown_52w_pct: -12.4 },
          ],
        },
        bdcs: {
          ret_1m_median_pct: -0.4, ret_3m_median_pct: -1.1, drawdown_52w_median_pct: -10.5, vs_spy_3m_pp: -4.7, median_price_to_nav: 0.94, median_div_yield_pct: 9.8,
          tickers: [
            { symbol: "BXSL", name: "Blackstone Secured Lending", price: 21.11, ret_1m_pct: 0.3, ret_3m_pct: 0.5, drawdown_52w_pct: -7.5, price_to_nav: 1.01, div_yield_pct: 9.6 },
            { symbol: "OBDC", name: "Blue Owl Capital Corp", price: 10.28, ret_1m_pct: -1.2, ret_3m_pct: -2.4, drawdown_52w_pct: -13.1, price_to_nav: 0.89, div_yield_pct: 10.4 },
            { symbol: "ARCC", name: "Ares Capital Corp", price: 17.98, ret_1m_pct: 0.6, ret_3m_pct: 1.2, drawdown_52w_pct: -6.8, price_to_nav: 1.02, div_yield_pct: 9.4 },
          ],
        },
        borrowers: {
          ret_1m_median_pct: -1.8, ret_3m_median_pct: -3.4, drawdown_52w_median_pct: -24.5, vs_spy_3m_pp: -7.0,
          tickers: [
            { symbol: "CRWV", name: "CoreWeave", price: 51.57, ret_1m_pct: -4.2, ret_3m_pct: -9.8, drawdown_52w_pct: -36.1 },
            { symbol: "ORCL", name: "Oracle Corp", price: 111.04, ret_1m_pct: 1.1, ret_3m_pct: 2.3, drawdown_52w_pct: -14.2 },
            { symbol: "APLD", name: "Applied Digital", price: 10.71, ret_1m_pct: -2.5, ret_3m_pct: -5.4, drawdown_52w_pct: -28.0 },
          ],
        },
      },
      lender_matrix: [
        { name: "Blue Owl", ticker: "OWL", ret_3m_pct: -2.1, deal_count: 3, participated_volume_b: 48.4, primary_bucket: "Data Center JV", role_note: "Co-anchors Mega-Campus JVs (Meta Hyperion, Crusoe, Oracle) plus ARR software loans." },
        { name: "Blackstone", ticker: "BX", ret_3m_pct: 4.9, deal_count: 6, participated_volume_b: 37.35, primary_bucket: "GPU Neocloud", role_note: "Dominant anchor across GPU DDTLs (CoreWeave), data centers (QTS), and software direct lending." },
        { name: "JPMorgan", ticker: "JPM", ret_3m_pct: 5.1, deal_count: 6, participated_volume_b: 35.95, primary_bucket: "Data Center JV", role_note: "Lead bank arranger bridging Wall Street revolvers with private credit syndicates." },
      ],
      deals: [
        {
          id: "databricks-2025-package", borrower: "Databricks", borrower_slug: "databricks", ticker: null, bucket: "arr_software", bucket_label: "ARR Software", structure: "ARR Term Loan", size_b: 5.25, date: "Jan 2025", lead_lenders: ["JPMorgan", "Blackstone", "Apollo", "Blue Owl"], pricing_label: "SOFR + 450 bps", spread_bps: 450, est_all_in_yield_pct: 8.7, maturity: "2030–2031", collateral: "First-lien claim on enterprise ARR contracts & IP", purpose: "Non-dilutive growth capital and employee tax liquidity.", status: "Performing", how_it_works: "Lenders size the $2.25B term loan + $500M DDTL against contracted Annual Recurring Revenue alongside a $2.5B revolver.", risk_note: "Minimal chip-depreciation exposure; relies on keeping net retention high.", source_label: "Private Equity Wire", source_url: "https://www.privateequitywire.co.uk/",
        },
        {
          id: "coreweave-2026-late-ddtl", borrower: "CoreWeave (Late 2026 DDTL)", borrower_slug: "coreweave", ticker: "CRWV", bucket: "gpu_neocloud", bucket_label: "GPU Neocloud", structure: "GPU-Backed / DDTL", size_b: 4.3, date: "Late 2026", lead_lenders: ["Blackstone", "Apollo", "Carlyle"], pricing_label: "SOFR + 650–800 bps", spread_bps: 725, est_all_in_yield_pct: 11.45, maturity: "2031", collateral: "Ring-fenced backlog contracts vs. unsecured parent notes", purpose: "Bridge backlog capex alongside prepayments and equity.", status: "Watch / Stress", how_it_works: "Secured SPV loans traded near par while unsecured parent-level notes widened toward 15%–16% yields.", risk_note: "Primary canary for the GPU Treadmill.", source_label: "NYLIM / CoreWeave", source_url: "https://www.coreweave.com/",
        },
        {
          id: "meta-blue-owl-hyperion", borrower: "Meta–Blue Owl (Hyperion JV)", borrower_slug: null, ticker: null, bucket: "dc_infra_jv", bucket_label: "Data Center JV", structure: "Infra JV / ABS", size_b: 27.0, date: "2025–2026", lead_lenders: ["Blue Owl"], pricing_label: "IG-Grade ~5.5–6.5% Fixed", spread_bps: 210, est_all_in_yield_pct: 6.3, maturity: "2035+", collateral: "Louisiana Hyperion campus + Meta lease", purpose: "Finance multi-gigawatt AI campus buildout off balance sheet.", status: "Performing", how_it_works: "Private credit and institutional bondholders supply capital backed by long-term Meta lease payments.", risk_note: "Grid-interconnect delays and rate duration.", source_label: "AMCompute", source_url: "https://www.blueowl.com/",
        },
      ],
      edgar_filings: [
        { borrower: "Databricks", bucket: "arr_software", total_filings: 143, distinct_funds: 4, latest_file_date: "2026-11-10", recent_filings: [{ fund_name: "Apollo Origination II (UL) Capital Trust", cik: "0002052153", form: "10-Q", file_date: "2026-11-10", accession: "0001193125-26-455668", url: "https://www.sec.gov/edgar/search/" }] },
        { borrower: "CoreWeave", bucket: "gpu_neocloud", total_filings: 146, distinct_funds: 4, latest_file_date: "2026-11-02", recent_filings: [{ fund_name: "Great Elm Capital Corp.", cik: "0001675033", form: "10-Q", file_date: "2026-11-02", accession: "0001193125-26-000001", url: "https://www.sec.gov/edgar/search/" }] },
      ],
      bdc_marks: [
        { borrower: "Databricks", bucket: "arr_software", fund_name: "HPS Corporate Lending Fund", form: "10-Q", file_date: "2026-11-13", filing_url: "https://www.sec.gov/edgar/search/", instrument: "Term Loan", spread_label: "SOFR + 4.50%", interest_rate_pct: 8.19, maturity: "1/5/2032", par_k: 137478, cost_k: 136897, fair_value_k: 136995, mark_to_par_cents: 99.6, mark_vs_cost_cents: 100.1, mark_status: "Healthy", pik: false },
        { borrower: "CoreWeave", bucket: "gpu_neocloud", fund_name: "MSD Investment Corp.", form: "10-Q", file_date: "2026-11-16", filing_url: "https://www.sec.gov/edgar/search/", instrument: "DDTL", spread_label: "SOFR + 6.00%", interest_rate_pct: 9.87, maturity: "8/26/2030", par_k: 34994, cost_k: 34587, fair_value_k: 34994, mark_to_par_cents: 100.0, mark_vs_cost_cents: 101.2, mark_status: "Healthy", pik: false },
        { borrower: "xAI", bucket: "gpu_neocloud", fund_name: "Diameter Credit Co", form: "10-Q", file_date: "2026-11-13", filing_url: "https://www.sec.gov/edgar/search/", instrument: "Term Loan", spread_label: "SOFR + 7.25%", interest_rate_pct: 11.12, maturity: "6/30/2030", par_k: 49750, cost_k: 48002, fair_value_k: 49257, mark_to_par_cents: 99.0, mark_vs_cost_cents: 102.6, mark_status: "Healthy", pik: false },
        { borrower: "Vantage Data Centers", bucket: "dc_infra_jv", fund_name: "Blackstone Private Credit Fund", form: "10-Q", file_date: "2026-11-12", filing_url: "https://www.sec.gov/edgar/search/", instrument: "Senior Debt", spread_label: "SOFR + 2.50%", interest_rate_pct: 6.37, maturity: "4/30/2030", par_k: 38323, cost_k: 36456, fair_value_k: 38273, mark_to_par_cents: 99.9, mark_vs_cost_cents: 105.0, mark_status: "Healthy", pik: false },
      ],
      bdc_marks_summary: { count: 4, median_mark_to_par_cents: 99.8, pik_count: 0, below_97_count: 0, total_fair_value_m: 259.52 },
      deal_wire: [
        { id: "w1", title: "CoreWeave secures further $4.3 billion credit facility for GPU purchases", source: "Data Center Dynamics", published_date: "2026-12-15", url: "https://news.google.com/", amount_badge: "$4.3B", bucket: "gpu_neocloud", tag: "Deal / Facility" },
        { id: "w2", title: "Blue Owl Sells $400 Million CMBS on Amazon-Leased Data Center", source: "Bloomberg", published_date: "2026-12-03", url: "https://news.google.com/", amount_badge: "$400M", bucket: "dc_infra_jv", tag: "CMBS / ABS" },
        { id: "w3", title: "AI debt selloff exposes growing divide in financing its growth", source: "Yahoo Finance", published_date: "2026-12-01", url: "https://news.google.com/", amount_badge: null, bucket: "dc_infra_jv", tag: "Stress / Risk" },
      ],
      borrower_directory: [
        { slug: "databricks", name: "Databricks", ticker: null, bucket: "arr_software", status_badge: "Private", latest_valuation_b: 236, arr_or_rev_b: 8.0, tracked_debt_b: 7.05, fcf_status: "Positive FCF" },
        { slug: "coreweave", name: "CoreWeave", ticker: "CRWV", bucket: "gpu_neocloud", status_badge: "Public · CRWV", latest_valuation_b: null, arr_or_rev_b: 14.6, tracked_debt_b: 20.3, fcf_status: "Heavy CapEx Burn" },
        { slug: "openai", name: "OpenAI", ticker: null, bucket: "arr_software", status_badge: "Private PBC", latest_valuation_b: 1250, arr_or_rev_b: 42.0, tracked_debt_b: 4.0, fcf_status: "Heavy Burn" },
        { slug: "anthropic", name: "Anthropic", ticker: "ANT", bucket: "arr_software", status_badge: "Public / PBC · ANT", latest_valuation_b: 965, arr_or_rev_b: 47.0, tracked_debt_b: 2.5, fcf_status: "Reinvesting" },
        { slug: "vantage", name: "Vantage Data Centers", ticker: null, bucket: "dc_infra_jv", status_badge: "Private · PE-Owned", latest_valuation_b: 9.2, arr_or_rev_b: null, tracked_debt_b: 9.2, fcf_status: "Project-Financed" },
      ],
      gate_policy: {
        min_arr_software_b: 0.25,
        min_gpu_or_infra_b: 0.5,
        rule_summary: "≥$500M GPU/Infra or ≥$250M ARR software · Tier-1 lender or SEC 10-Q/10-K holding · Closed vs. Pipeline/Rumored separation.",
      },
      emerging_entrants: [
        {
          slug: "nscale",
          name: "Nscale",
          ticker: null,
          bucket: "gpu_neocloud",
          detected_amount_b: 1.4,
          detected_lenders: ["Goldman Sachs"],
          is_rumor_only: false,
          headline: "Nscale closes $1.4B GPU infrastructure facility backed by Goldman Sachs",
          source: "Data Center Dynamics",
          published_date: "2026-12-28",
          url: "https://news.google.com/",
          gate: {
            passes_gate: true,
            stage: "Active Eligible",
            size_floor_b: 0.5,
            checks: { size_ok: true, lender_ok: true, closed_ok: true },
            reasons: ["Size $1.40B meets ≥$0.50B floor", "Tier-1 lender signal: Goldman Sachs", "No rumor-only language detected"],
          },
        },
        {
          slug: "nebius",
          name: "Nebius",
          ticker: "NBIS",
          bucket: "gpu_neocloud",
          detected_amount_b: 1.0,
          detected_lenders: ["JPMorgan"],
          is_rumor_only: true,
          headline: "Nebius in talks for $1B GPU credit line with JPMorgan",
          source: "Bloomberg",
          published_date: "2026-12-20",
          url: "https://news.google.com/",
          gate: {
            passes_gate: false,
            stage: "Pipeline / Rumored",
            size_floor_b: 0.5,
            checks: { size_ok: true, lender_ok: true, closed_ok: false },
            reasons: ["Size $1.00B meets ≥$0.50B floor", "Tier-1 lender signal: JPMorgan", "Tagged Pipeline / Rumored"],
          },
        },
      ],
      glossary: [
        { term: "ARR-Backed Term Loan (Databricks Model)", category: "Structures", definition: "A loan sized off contracted Annual Recurring Revenue rather than EBITDA profit." },
        { term: "Mark-to-Par (¢ on the $)", category: "Filings", definition: "Ratio of Fair Value to Principal Cost in a BDC filing — healthy loans sit near 99¢–100¢." },
      ],
    };
  }
  if (path === "/api/markets/ai-credit/borrower/probe" && method === "POST") {
    const payload = (body && typeof body === "object" ? body : {}) as { query?: string; ticker?: string; bucket?: string };
    const name = payload.query || "Nebius";
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    return {
      slug,
      name,
      sec_title: name,
      ticker: payload.ticker || null,
      cik: payload.ticker ? "0001513845" : null,
      bucket: payload.bucket || "gpu_neocloud",
      already_tracked: false,
      sec_10q_count: 2,
      form_d_count: 1,
      form_d_filings: [{ entity_name: `${name} SPV LLC`, form: "D/A", file_date: "2026-11-12", cik: "0002100001", url: "https://www.sec.gov/edgar/search/" }],
      xbrl: { quarters: [], cash_m: null, long_term_debt_m: null, bs_period_end: null },
      headlines: [{ id: "pr-1", title: `${name} explores $750M credit facility with Tier-1 lenders`, source: "Bloomberg", published_date: "2026-12-18", url: "https://news.google.com/", amount_badge: "$750M", bucket: payload.bucket || "gpu_neocloud", tag: "Deal / Facility" }],
      detected_amount_b: 0.75,
      detected_lenders: ["JPMorgan"],
      is_rumor_only: false,
      gate: {
        passes_gate: true,
        stage: "Active Eligible",
        size_floor_b: 0.5,
        checks: { size_ok: true, lender_ok: true, closed_ok: true },
        reasons: ["Size $0.75B meets ≥$0.50B floor", "Tier-1 lender signal: JPMorgan", "No rumor-only language detected"],
      },
    };
  }
  if (path === "/api/markets/ai-credit/entrants/promote" && method === "POST") {
    const payload = (body && typeof body === "object" ? body : {}) as { name?: string; slug?: string };
    return { slug: payload.slug || "custom", name: payload.name || "Custom", status: "promoted" };
  }
  if (path === "/api/markets/ai-credit/entrants/dismiss" && method === "POST") {
    return { dismissed: [] };
  }
  if (path.startsWith("/api/markets/ai-credit/borrower/") && method === "DELETE") {
    const slug = decodeURIComponent(path.split("/").pop() || "");
    return { slug, status: "deleted" };
  }
  if (path.startsWith("/api/markets/ai-credit/borrower/")) {
    const slug = decodeURIComponent(path.split("/").pop() || "databricks").toLowerCase();
    if (slug === "coreweave") {
      return {
        generated_at: nowIso(),
        slug: "coreweave",
        name: "CoreWeave",
        ticker: "CRWV",
        cik: "0001769628",
        bucket: "gpu_neocloud",
        status_badge: "Public · CRWV",
        hq: "Livingston, NJ",
        founded: "2017",
        ceo: "Michael Intrator",
        summary: "Specialized AI hyperscaler renting large-scale Nvidia GPU clusters to Microsoft, Meta, and frontier labs.",
        latest_valuation_b: null,
        valuation_note: "Publicly traded (CRWV) — live SEC XBRL quarterly financials",
        arr_or_rev_b: 14.6,
        arr_label: "~$14.6B Run-Rate (Q3 2026 $3.66B)",
        gross_margin_note: "Heavy GPU depreciation weighs on GAAP operating & net income.",
        fcf_status: "Heavy CapEx Burn",
        ndr_note: "Multi-year contracted backlog",
        valuation_history: [
          { date: "May 2024", label: "Series C", valuation_b: 19, arr_b: 1.8 },
          { date: "Q3 2026", label: "10-Q Pace", valuation_b: 28, arr_b: 14.6 },
        ],
        ownership_note: "Public equity with major historical blocks held by Nvidia, Magnetar, Coatue, and Jane Street.",
        lead_investors: ["Magnetar", "Coatue", "Jane Street", "Blackstone (Credit)"],
        strategic_backers: ["Nvidia", "Meta (Customer)", "Microsoft (Customer)"],
        why_credit_cares: "Ring-fenced SPV loans hold par while unsecured parent debt absorbs GPU-treadmill volatility.",
        credit_metrics: { tracked_debt_b: 20.3, debt_to_valuation_pct: null, debt_to_arr_x: 1.39, ev_to_arr_x: null, audited_marks_count: 1, median_mark_cents: 100.0, live_price: 51.57, live_ret_3m_pct: -9.8 },
        xbrl_quarters: [
          { period_end: "2026-09-30", form: "10-Q", revenue_m: 3661.0, operating_income_m: 207.0, operating_margin_pct: 5.7, net_income_m: -709.0 },
        ],
        cash_m: 4122.0,
        long_term_debt_m: 24859.0,
        bs_period_end: "2026-09-30",
        form_d_filings: [],
        deals: [
          { id: "coreweave-2026-late-ddtl", borrower: "CoreWeave (Late 2026 DDTL)", borrower_slug: "coreweave", ticker: "CRWV", bucket: "gpu_neocloud", bucket_label: "GPU Neocloud", structure: "GPU-Backed / DDTL", size_b: 4.3, date: "Late 2026", lead_lenders: ["Blackstone", "Apollo", "Carlyle"], pricing_label: "SOFR + 650–800 bps", spread_bps: 725, est_all_in_yield_pct: 11.45, maturity: "2031", collateral: "Ring-fenced backlog contracts", purpose: "Bridge backlog capex.", status: "Watch / Stress", how_it_works: "Secured SPV loans hold par while parent bonds widened.", risk_note: "GPU treadmill.", source_label: "CoreWeave", source_url: "https://www.coreweave.com/" },
        ],
        bdc_marks: [
          { borrower: "CoreWeave", borrower_slug: "coreweave", bucket: "gpu_neocloud", fund_name: "MSD Investment Corp.", form: "10-Q", file_date: "2026-11-16", filing_url: "https://www.sec.gov/edgar/search/", instrument: "DDTL", spread_label: "SOFR + 6.00%", interest_rate_pct: 9.87, maturity: "8/26/2030", par_k: 34994, cost_k: 34587, fair_value_k: 34994, mark_to_par_cents: 100.0, mark_vs_cost_cents: 101.2, mark_status: "Healthy", pik: false },
        ],
        edgar_summary: null,
        related_wire: [],
      };
    }
    return {
      generated_at: nowIso(),
      slug: "databricks",
      name: "Databricks",
      ticker: null,
      cik: null,
      bucket: "arr_software",
      status_badge: "Private",
      hq: "San Francisco, CA",
      founded: "2013",
      ceo: "Ali Ghodsi",
      summary: "Unified data lakehouse and enterprise AI platform powering analytics and autonomous enterprise agents.",
      latest_valuation_b: 236.0,
      valuation_note: "$236B post-money (Dec 2026 strategic round)",
      arr_or_rev_b: 8.0,
      arr_label: "$8.0B+ Run-Rate (>70% YoY)",
      gross_margin_note: "~75–80% software GM (modest AI compute compression).",
      fcf_status: "Positive FCF",
      ndr_note: ">140% Net Dollar Retention",
      valuation_history: [
        { date: "2021", label: "Series H", valuation_b: 38, arr_b: 0.6 },
        { date: "Jan 2025", label: "Series J", valuation_b: 62, arr_b: 3.0 },
        { date: "Late 2025", label: "Series L", valuation_b: 134, arr_b: 5.4 },
        { date: "Aug 2026", label: "Growth", valuation_b: 190, arr_b: 7.0 },
        { date: "Dec 2026", label: "Strategic", valuation_b: 236, arr_b: 8.0 },
      ],
      ownership_note: "Privately held by founders, employees, and mega-cap institutional/strategic investors.",
      lead_investors: ["TPG", "Clearlake Capital", "Thrive Capital", "Andreessen Horowitz", "Coatue", "T. Rowe Price"],
      strategic_backers: ["Microsoft", "Google", "Nvidia", "BlackRock", "Fidelity"],
      why_credit_cares: "Positive FCF + >140% NDR allows lenders to underwrite $7B+ at SOFR + 400–450 bps.",
      credit_metrics: { tracked_debt_b: 7.05, debt_to_valuation_pct: 3.0, debt_to_arr_x: 0.88, ev_to_arr_x: 29.5, audited_marks_count: 1, median_mark_cents: 99.6, live_price: null, live_ret_3m_pct: null },
      xbrl_quarters: [],
      cash_m: null,
      long_term_debt_m: null,
      bs_period_end: null,
      form_d_filings: [
        { entity_name: "OKEANOS DATABRICKS 191 LLC", form: "D/A", file_date: "2026-09-08", cik: "0002150911", url: "https://www.sec.gov/edgar/search/" },
      ],
      deals: [
        { id: "databricks-2025-package", borrower: "Databricks", borrower_slug: "databricks", ticker: null, bucket: "arr_software", bucket_label: "ARR Software", structure: "ARR Term Loan", size_b: 5.25, date: "Jan 2025", lead_lenders: ["JPMorgan", "Blackstone", "Apollo", "Blue Owl"], pricing_label: "SOFR + 450 bps", spread_bps: 450, est_all_in_yield_pct: 8.7, maturity: "2030–2031", collateral: "First-lien ARR contracts & IP", purpose: "Growth capital & employee tax liquidity.", status: "Performing", how_it_works: "Sized off recurring revenue.", risk_note: "Relies on high NDR.", source_label: "Private Equity Wire", source_url: "https://www.privateequitywire.co.uk/" },
      ],
      bdc_marks: [
        { borrower: "Databricks", borrower_slug: "databricks", bucket: "arr_software", fund_name: "HPS Corporate Lending Fund", form: "10-Q", file_date: "2026-11-13", filing_url: "https://www.sec.gov/edgar/search/", instrument: "Term Loan", spread_label: "SOFR + 4.50%", interest_rate_pct: 8.19, maturity: "1/5/2032", par_k: 137478, cost_k: 136897, fair_value_k: 136995, mark_to_par_cents: 99.6, mark_vs_cost_cents: 100.1, mark_status: "Healthy", pik: false },
      ],
      edgar_summary: null,
      related_wire: [],
    };
  }
  if (path === "/api/markets/macro-horizon/forecast") {
    return {
      headline: "Goldilocks liquidity expansion supports selective compounder entries",
      regime_conviction: "High",
      outlook_30_90d: "Positive Net Liquidity, tight HY spreads, and anchored 5Y5Y inflation keep the 1–3M backdrop constructive.",
      bull_case: "Steady real yields unlock broader industrial and tech earnings breadth.",
      base_case: "Controlled stair-step higher favoring Tech, Comms, and Industrials.",
      bear_case: "Rapid TGA rebuild or unexpected credit widening above 425 bps.",
      key_triggers_to_watch: ["US Net Liquidity > $5.75T", "HY OAS < 400 bps", "10Y Real Yield < 2.25%"],
      entry_exit_playbook: "Deploy standard tranches into stabilized pullbacks; keep trailing stops below 50D support.",
      favored_themes: ["Semiconductors", "Cloud Compounders", "Industrials"],
      market_date_et: todayIsoDate(),
      quadrant: "Goldilocks",
      composite_score: 26,
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
    } as MacroAiForecastResponse;
  }
  if (path === "/api/markets/overview") {
    const mk = (symbol: string, display: string, name: string, category: string, price: number, chg: number, trend: string) => ({
      symbol,
      display_symbol: display,
      name,
      category,
      price,
      change: Math.round(price * (chg / 100) * 100) / 100,
      change_pct: Math.round((chg / 100) * 10000) / 10000,
      perf_1w: Math.round(((chg * 1.4) / 100) * 10000) / 10000,
      perf_1m: Math.round(((chg * 2.8) / 100) * 10000) / 10000,
      trend,
      sparkline: [price * 0.985, price * 0.992, price * 0.99, price * 0.997, price],
    });
    return {
      futures: [mk("ES=F", "ES", "S&P 500 E-Mini", "futures", 6052.5, 0.44, "up"), mk("NQ=F", "NQ", "Nasdaq 100 E-Mini", "futures", 21410.0, 0.78, "up")],
      indices: [
        mk("^GSPC", "SPX", "S&P 500", "indices", 6024.5, 0.48, "up"),
        mk("^IXIC", "IXIC", "Nasdaq Composite", "indices", 19412.8, 0.82, "up"),
        mk("^VIX", "VIX", "CBOE VIX", "indices", 14.82, -3.1, "down"),
        mk("^TNX", "US10Y", "US 10Y Treasury", "indices", 4.24, -0.42, "down"),
        mk("SPY", "SPY", "S&P 500", "indices", 602.45, 0.48, "up"),
        mk("QQQ", "QQQ", "Nasdaq 100", "indices", 524.18, 0.82, "up"),
        mk("IWM", "IWM", "Russell 2000", "indices", 228.9, -0.19, "down"),
      ],
      crypto: [mk("BTC-USD", "BTC", "Bitcoin", "crypto", 94250, 1.35, "up")],
      commodities: [mk("GC=F", "GOLD", "Gold", "commodities", 2684.3, 0.31, "up"), mk("CL=F", "WTI", "Crude Oil", "commodities", 70.15, -0.64, "down")],
      sectors: [mk("XLK", "XLK", "Technology", "sectors", 238.4, 1.05, "up"), mk("XLV", "XLV", "Healthcare", "sectors", 146.2, -0.22, "down")],
      macro_signals: [{ key: "us10y", name: "US 10Y Yield", value: 4.24, display_value: "4.24%", chg_1m: "-6 bps", status: "Contained", tone: "neutral", description: "Stable rates support growth multiples" }],
      sentiment: {
        score: 64,
        sentiment: "Greed / Constructive",
        indicators: [
          { key: "breadth", name: "Market Breadth", weight: 30, score: 68, sentiment: "Greed", description: "Advancers lead decliners" },
          { key: "vix", name: "Volatility (VIX)", weight: 25, score: 62, sentiment: "Calm", description: "VIX near 14.8" },
        ],
        history: [{ date: todayIsoDate(), score: 64, sentiment: "Constructive", breadth: 68, highs_lows: 60, momentum: 66, volatility: 62 }],
      },
      opening_tape: { session: "regular", session_label: "Demo Session", regime: "Tech & Quality Lead", tone: "bullish", headline: "Semiconductors & Cloud software pull futures higher ahead of afternoon volume.", avg_futures_pct: 0.0061, es_change_pct: 0.0044, nq_change_pct: 0.0078, ym_change_pct: 0.0022, rty_change_pct: -0.0015, lead_index: "NQ", drivers: ["AI infrastructure spend", "Contained US10Y yields"], updated_at: nowIso() },
      updated_at: nowIso(),
    } as MarketsOverviewResponse;
  }

  const mktChartMatch = path.match(/^\/api\/markets\/chart\/([^/]+)$/);
  if (mktChartMatch) {
    const sym = decodeURIComponent(mktChartMatch[1]);
    return { symbol: sym, chart: buildChartSeries(sym, 602.45, query.get("period") || "1Y"), performance: { d1: 0.48, w1: 1.2, m1: 3.4, m3: 7.8, m6: 12.1, y1: 21.5, ytd: 19.2 } };
  }

  if (path === "/api/news") {
    return {
      articles: [
        { title: "Data Center Grid Interconnect Backlogs Point to Multi-Year Equipment Cycle", link: "https://example.com/news/1", summary: "Utility and semiconductor demand remain tightly coupled heading into next year.", published_at: nowIso(), category: "Tech", publisher: "Demo Market Wire", tickers: ["NVDA", "NEE", "AVGO"], relevance_tier: "direct", relevance_score: 95, relevance_reason: "Direct · Mentions NVDA, NEE, AVGO", matched_sectors: ["Technology", "Utilities"], date_unknown: false },
        { title: "GLP-1 Supply Expansion Accelerates Across Domestic Fill-Finish Lines", link: "https://example.com/news/2", summary: "Healthcare compounders expand margins as sterile capacity scales.", published_at: nowIso(), category: "Healthcare", publisher: "Bio & Markets", tickers: ["LLY"], relevance_tier: "direct", relevance_score: 88, relevance_reason: "Direct · Mentions LLY", matched_sectors: ["Healthcare"], date_unknown: false },
      ],
      categories: ["All", "Tech", "Healthcare", "Energy"],
      sources: ["Demo Market Wire", "Bio & Markets"],
      updated_at: nowIso(),
    } as NewsFeedResponse;
  }
  if (path === "/api/news/digest") {
    return { tone: "Constructive", summary: "Tech and grid infrastructure lead flows while healthcare pullbacks draw bargain buyers.", top_stories: ["Hyperscaler capex remains resilient."], catalyst_highlights: ["COST & ASML near technical shelves."], tickers: ["NVDA", "MSFT", "COST"], model_used: "credenza-demo", generated_at: nowIso() } as NewsDigestResponse;
  }
  if (path === "/api/news/filings/feed") {
    return {
      filings: [
        { symbol: "MSFT", company_name: "Microsoft Corporation", accession_number: "0000789019-26-000102", form: "10-Q", form_group: "10-Q", filing_date: "2026-10-30", primary_document: "msft10q.htm", description: "Quarterly Report", filing_url: "https://www.sec.gov", index_url: "https://www.sec.gov", source: "SEC EDGAR (Demo)", is_owned: true, in_prebuy: false, in_watchlist: true, has_summary: true, summary_tone: "Bullish", summary_headline: "Azure constant-currency growth held steady with rising operating income.", has_diff: true, risk_drift: "Stable" },
      ],
      total_filings: 1, count_10q: 1, count_10k: 0, portfolio_matches: 1, prebuy_matches: 0, watchlist_matches: 1, analyzed_count: 1, updated_at: nowIso(),
    } as SecQuarterlyFilingsFeedResponse;
  }
  if (path === "/api/insider/feed") {
    return {
      transactions: [
        { symbol: "MSFT", company_name: "Microsoft Corp.", insider_name: "Sample Director", insider_title: "Director", action: "Buy", transaction_code: "P", transaction_date: "2026-12-08", shares: 1500, price: 432.5, value: 648750, in_watchlist: true, is_owned: true, source: "SEC Form 4 (Demo)" },
      ],
      total_filings: 1, buy_count: 1, sell_count: 0, buy_value: 648750, sell_value: 0, watchlist_matches: 1, portfolio_matches: 1, updated_at: nowIso(),
    } as InsiderFeedResponse;
  }
  if (path.startsWith("/api/insider/stock/")) {
    return [];
  }
  if (path.startsWith("/api/youtube/feed")) {
    return {
      channels: [{ channel_id: "ch1", name: "Compounder Deep Dives", handle: "@compounders", category: "Equities", added_at: nowIso() }],
      videos: [{ video_id: "v1", title: "Semiconductor Capex & Custom ASIC Margins 2027", channel_id: "ch1", channel_name: "Compounder Deep Dives", category: "Equities", published_at: nowIso(), thumbnail_url: getDemoCardSvg("Semis & Cloud", "DEMO VIDEO"), video_url: "https://youtube.com", tickers: ["NVDA", "AVGO"], analysis: { video_id: "v1", title: "Semiconductor Capex", stance: "Bullish", summary: "Custom silicon complements merchant GPUs rather than cannibalizing total rack spend.", thesis: ["Inference workloads diversify silicon demand"], risks: ["Power interconnect bottlenecks"], valuation_notes: ["Maintain 15% cycle margin of safety"], tickers: ["NVDA", "AVGO"], analyzed_at: nowIso() } }],
      updated_at: nowIso(),
      has_gemini_key: true,
    } as YouTubeFeedResponse;
  }
  if (path.startsWith("/api/youtube/")) {
    return [];
  }
  if (path === "/api/ai/brief" || path === "/api/ai/brief/update") {
    const isUpdate = path.endsWith("/update");
    return {
      headline: "Growth & Grid Infrastructure Lead Constructive Demo Session",
      regime: "Constructive / Selective",
      macro_summary: "Rates stay contained around 4.24%, giving high-ROIC compounders breathing room while two staged Pre-Buy names hover at strike.",
      key_themes: ["AI compute & power infrastructure remain sticky leadership", "Healthcare GLP-1 leaders trade at pullback support"],
      watchlist_highlights: ["COST ($912.50) and ASML ($748) stand out on Bargain Radar"],
      risks_to_watch: ["Tech sector weight approaching 35% portfolio cap"],
      featured_tickers: ["NVDA", "MSFT", "COST", "LLY"],
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
      updates: isUpdate ? [{ id: "u1", session_label: "Intraday Check-In", generated_at: nowIso(), headline: "Pre-Buy strike alert refreshed", regime: "Constructive", regime_shifted: false, what_changed: ["COST slipped inside staged $915 entry zone"], action_calls: [{ action: "Stage 1/2 Tranche", symbol: "COST", rationale: "Quality pullback on 50-DMA shelf" }], featured_tickers: ["COST"], model_used: "credenza-demo-ai" }] : [],
    } as MorningBriefResponse;
  }
  if (path === "/api/ai/local-watchlist-digest") {
    return {
      headline: "7 Core Holdings Green on Durability; COST & ASML Top Watchlist Setups",
      ticker_signals: st.stocks.slice(0, 5).map((s) => ({ symbol: s.symbol, stance: s.signal_tier || "Buy", catalyst: `RSI ${s.rsi_14} · Score ${s.composite_score}`, risk_flag: s.cycle_risk_level === "Elevated" ? "Cycle Watch" : "Low", summary: s.top_reasons[0] || "" })),
      top_action_items: ["Review COST strike in Antechamber", "Stress-test NVDA multiple in Target Lock"],
      tickers_scanned: st.stocks.length,
      model_used: "credenza-demo-local",
      generated_at: nowIso(),
    } as LocalWatchlistDigestResponse;
  }
  const conflictsMatch = path.match(/^\/api\/ai\/conflicts\/([^/]+)$/);
  if (conflictsMatch) {
    const sym = decodeURIComponent(conflictsMatch[1]).toUpperCase();
    const s = seedFor(sym);
    const isKnife = s.knife_status === "falling_knife";
    return {
      symbol: sym,
      alignment: isKnife ? "Conflicted" : "Aligned",
      agreement_score: isKnife ? 50 : 88,
      bullish_count: isKnife ? 2 : 3,
      bearish_count: isKnife ? 2 : 0,
      neutral_count: 1,
      pillars: [
        { pillar: "Quant Signal", stance: s.composite_score >= 70 ? "bullish" : "neutral", detail: `${s.composite_score >= 80 ? "Strong Buy" : s.composite_score >= 60 ? "Buy" : "Hold / Watch"} (${s.composite_score})` },
        { pillar: "Valuation / PT", stance: "bullish", detail: "+18.4% vs Base PT" },
        { pillar: "Technicals", stance: isKnife ? "bearish" : "bullish", detail: isKnife ? "Below 50D SMA" : "Above 50D & 200D SMA" },
        { pillar: "Insiders & Filings", stance: "neutral", detail: "No recent flags" },
      ],
      conflicts: isKnife
        ? [{ pair: "Valuation vs. Technicals", severity: "high", summary: "Model sees upside, but price sits below key moving averages." }]
        : [],
    };
  }
  const memoStatusMatch = path.match(/^\/api\/ai\/memo\/([^/]+)\/status$/);
  if (memoStatusMatch) {
    const sym = decodeURIComponent(memoStatusMatch[1]).toUpperCase();
    const lens = String(query.get("lens") || "balanced");
    return {
      symbol: sym,
      lens,
      running: false,
      started_at: null,
      elapsed_sec: null,
    };
  }
  const memoMatch = path.match(/^\/api\/ai\/memo\/([^/]+)$/);
  if (memoMatch) {
    const sym = decodeURIComponent(memoMatch[1]).toUpperCase();
    const lens = String(query.get("lens") || (body as { lens?: string } | null)?.lens || "balanced");
    const s = seedFor(sym);
    return {
      symbol: sym,
      verdict: s.composite_score >= 80 ? "Strong Buy" : "Hold / Watch",
      conviction: "High",
      lens,
      executive_summary: `${s.name} (${sym}) [${lens}]: ${s.summary}`,
      bull_case: [`Strong durability (${s.durability_score}/100) and ${Math.round(s.eps_growth_fwd * 100)}% expected EPS growth.`],
      bear_case: [`${s.cycle_risk} cycle exposure if enterprise budgets pause.`],
      catalyst_watch: ["Upcoming quarterly earnings & capital allocation update"],
      entry_timing: s.knife_status === "falling_knife" ? "1/3 Starter only below 50-DMA" : "Constructive 1/2 tranche",
      conflict_reconciliation: s.knife_status === "falling_knife"
        ? "Valuation upside conflicts with near-term trend weakness; stagger into 1/3 starter tranche."
        : "Signals are broadly aligned across quant, valuation, and technical pillars.",
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
    } as StockMemoResponse;
  }
  if (path === "/api/ai/copilot" && method === "POST") {
    const q = String((body as { question?: string; active_symbol?: string })?.question || "");
    const sym = String((body as { active_symbol?: string })?.active_symbol || "NVDA").toUpperCase();
    return {
      answer: `**Alpha Demo Copilot (${sym}):** Evaluated *"${q}"* against the live synthetic Alpha database. ${seedFor(sym).summary} Try opening **PT Builder** to tweak FCF/PE multiples or check **Investor Playbook** hurdles in Settings.`,
      tickers: [sym, "MSFT", "COST"],
      follow_ups: [`What happens to ${sym} Base PT under a 15% cyclical haircut?`, "Check sector cap compliance in Portfolio"],
      model_used: "credenza-demo-copilot",
    } as CopilotResponse;
  }
  if (path === "/api/ai/compare") {
    return {
      symbols: ["NVDA", "MSFT", "GOOG"],
      top_pick: "MSFT",
      headline: "MSFT Offers Highest Risk-Adjusted Durability While NVDA Leads Growth",
      executive_summary: "Comparing FCF durability, valuation PEG, and cyclicality across your selected leaders.",
      peer_verdicts: [
        { symbol: "NVDA", role: "Torque Leader", takeaway: "Highest EPS growth with moderate cyclicality" },
        { symbol: "MSFT", role: "Core Anchor", takeaway: "Highest durability (91/100) near buy zone" },
      ],
      key_differentiators: ["MSFT recurring seat SaaS cushions capex cycles"],
      risks_and_tradeoffs: ["All three share mega-cap AI infrastructure correlation"],
      model_used: "credenza-demo-ai",
      generated_at: nowIso(),
    } as PeerCompareAiResponse;
  }

  // Stock sub-routes & individual stock
  const rbMatch = path.match(/^\/api\/stocks\/([^/]+)\/retail-buzz$/);
  if (rbMatch) {
    const sym = decodeURIComponent(rbMatch[1]).toUpperCase();
    const demoMap: Record<string, { rank: number; mentions: number; prev: number; upvotes: number }> = {
      NVDA: { rank: 2, mentions: 257, prev: 98, upvotes: 631 },
      MSFT: { rank: 3, mentions: 118, prev: 71, upvotes: 294 },
      ASML: { rank: 4, mentions: 96, prev: 36, upvotes: 221 },
      XOM: { rank: 7, mentions: 58, prev: 21, upvotes: 132 },
    };
    const hit = demoMap[sym];
    if (!hit) {
      return { symbol: sym, available: true, trending: false, cached: true, fetched_at: nowIso(), item: null, summary: "" } as SymbolRetailBuzzResponse;
    }
    const ratio = Math.round((hit.mentions / hit.prev) * 100) / 100;
    const surging = ratio >= 2.0 || (hit.rank <= 15 && hit.mentions >= 60);
    return {
      symbol: sym,
      available: true,
      trending: true,
      cached: true,
      fetched_at: nowIso(),
      item: {
        rank: hit.rank,
        ticker: sym,
        name: st.stocks.find((s) => s.symbol === sym)?.name || sym,
        mentions: hit.mentions,
        upvotes: hit.upvotes,
        rank_24h_ago: hit.rank + 3,
        mentions_24h_ago: hit.prev,
        mention_ratio_24h: ratio,
        mention_delta_pct: Math.round(((hit.mentions - hit.prev) / hit.prev) * 1000) / 10,
        rank_change: 3,
        crowding_level: surging ? "Surging Buzz" : "High Buzz",
        tone: surging ? "warning" : "info",
        in_watchlist: true,
        in_portfolio: st.holdings.some((h) => h.symbol === sym),
      },
      summary: `Ranked #${hit.rank} on Reddit via ApeWisdom with ${hit.mentions} mentions (${ratio.toFixed(1)}x vs 24h ago) — ${surging ? "Surging Buzz" : "High Buzz"} (contrarian crowding context).`,
    } as SymbolRetailBuzzResponse;
  }

  const fhMatch = path.match(/^\/api\/stocks\/([^/]+)\/finnhub-pulse$/);
  if (fhMatch) {
    const sym = decodeURIComponent(fhMatch[1]).toUpperCase();
    const isDown = sym === "XOM";
    const isUp = sym === "NVDA" || sym === "MSFT";
    const recs = isDown
      ? [
          { period: "2026-09-01", strong_buy: 5, buy: 10, hold: 8, sell: 1, strong_sell: 0, total: 24, buy_pct: 62.5 },
          { period: "2026-10-01", strong_buy: 5, buy: 9, hold: 9, sell: 1, strong_sell: 0, total: 24, buy_pct: 58.3 },
          { period: "2026-11-01", strong_buy: 4, buy: 9, hold: 10, sell: 1, strong_sell: 0, total: 24, buy_pct: 54.2 },
          { period: "2026-12-01", strong_buy: 4, buy: 8, hold: 10, sell: 2, strong_sell: 0, total: 24, buy_pct: 50.0 },
        ]
      : isUp
      ? [
          { period: "2026-09-01", strong_buy: 16, buy: 22, hold: 10, sell: 1, strong_sell: 0, total: 49, buy_pct: 77.6 },
          { period: "2026-10-01", strong_buy: 18, buy: 22, hold: 9, sell: 0, strong_sell: 0, total: 49, buy_pct: 81.6 },
          { period: "2026-11-01", strong_buy: 19, buy: 23, hold: 7, sell: 0, strong_sell: 0, total: 49, buy_pct: 85.7 },
          { period: "2026-12-01", strong_buy: 21, buy: 23, hold: 6, sell: 0, strong_sell: 0, total: 50, buy_pct: 88.0 },
        ]
      : [
          { period: "2026-09-01", strong_buy: 8, buy: 12, hold: 9, sell: 1, strong_sell: 0, total: 30, buy_pct: 66.7 },
          { period: "2026-10-01", strong_buy: 8, buy: 12, hold: 9, sell: 1, strong_sell: 0, total: 30, buy_pct: 66.7 },
          { period: "2026-11-01", strong_buy: 9, buy: 11, hold: 9, sell: 1, strong_sell: 0, total: 30, buy_pct: 66.7 },
          { period: "2026-12-01", strong_buy: 9, buy: 12, hold: 8, sell: 1, strong_sell: 0, total: 30, buy_pct: 70.0 },
        ];
    const drift = Math.round((recs[3].buy_pct - recs[0].buy_pct) * 10) / 10;
    const trend = drift >= 4 ? "Upgrading" : drift <= -4 ? "Downgrading" : "Stable";
    const avgMspr = isDown ? -24.5 : isUp ? 19.2 : 3.4;
    const stance = avgMspr >= 15 ? "Accumulating" : avgMspr <= -15 ? "Distributing" : "Neutral";
    return {
      symbol: sym,
      configured: true,
      available: true,
      status: "ok",
      source: "Finnhub",
      fetched_at: nowIso(),
      cached: false,
      latest_buy_pct: recs[3].buy_pct,
      prior_buy_pct: recs[0].buy_pct,
      buy_pct_drift: drift,
      total_analysts: recs[3].total,
      revision_trend: trend,
      recommendations: recs,
      latest_mspr: avgMspr,
      avg_3m_mspr: avgMspr,
      net_share_change_3m: isDown ? -48200 : isUp ? 12450 : 1200,
      insider_stance: stance,
      insider_sentiment: [
        { period: "2026-10", year: 2026, month: 10, change: isDown ? -16000 : 4100, mspr: avgMspr - 2 },
        { period: "2026-11", year: 2026, month: 11, change: isDown ? -14200 : 3800, mspr: avgMspr + 1 },
        { period: "2026-12", year: 2026, month: 12, change: isDown ? -18000 : 4550, mspr: avgMspr + 1 },
      ],
      summary: `Street consensus is ${recs[3].buy_pct.toFixed(1)}% Buy across ${recs[3].total} analysts — ${trend} (${drift >= 0 ? "+" : ""}${drift.toFixed(1)}pp vs 2026-09). 3M insider MSPR averages ${avgMspr >= 0 ? "+" : ""}${avgMspr.toFixed(1)} (${stance}).`,
      error: null,
    } as FinnhubPulseResponse;
  }

  const finraMatch = path.match(/^\/api\/stocks\/([^/]+)\/finra-short$/);
  if (finraMatch) {
    const sym = decodeURIComponent(finraMatch[1]).toUpperCase();
    const seed = st.stocks.find((x) => x.symbol === sym);
    const baseBySymbol: Record<string, number> = { XOM: 56.8, ASML: 50.4, MSFT: 35.6, NVDA: 44.2 };
    const base = baseBySymbol[sym] ?? 42 + ((sym.charCodeAt(0) + sym.charCodeAt(sym.length - 1)) % 14);
    const days = Array.from({ length: 20 }, (_, idx) => {
      const d = new Date();
      d.setDate(d.getDate() - (27 - Math.floor((idx * 27) / 19)));
      const wave = Math.sin((idx + sym.charCodeAt(0)) * 0.7) * 3.4 + (idx >= 15 ? 1.1 : -0.4);
      const ratio = Math.round(Math.max(24, Math.min(72, base + wave)) * 100) / 100;
      const total = Math.round((8_000_000 + ((idx * 913_000) % 4_500_000)) * (sym === "NVDA" ? 2.4 : 1));
      const shortVol = Math.round((total * ratio) / 100);
      return {
        date: d.toISOString().slice(0, 10),
        short_volume: shortVol,
        short_exempt_volume: Math.round(shortVol * 0.012),
        total_volume: total,
        short_ratio_pct: ratio,
        short_exempt_pct: 0.55,
      };
    });
    const last5 = days.slice(-5);
    const avg5 = Math.round((last5.reduce((acc, x) => acc + x.short_ratio_pct, 0) / last5.length) * 100) / 100;
    const avg20 = Math.round((days.reduce((acc, x) => acc + x.short_ratio_pct, 0) / days.length) * 100) / 100;
    const delta = Math.round((avg5 - avg20) * 100) / 100;
    const latest = days[days.length - 1];
    const elevated5 = last5.filter((x) => x.short_ratio_pct >= 50).length;
    const regime =
      avg5 >= 55 ? "Heavy Short Flow" : avg5 >= 48 || delta >= 6 ? "Elevated Short Flow" : avg5 <= 38 ? "Light / Covering" : "Balanced Flow";
    const tone =
      regime === "Heavy Short Flow" ? "bearish" : regime === "Elevated Short Flow" ? "warning" : regime === "Light / Covering" ? "bullish" : "neutral";
    return {
      symbol: sym,
      available: true,
      status: "ok",
      source: "FINRA RegSHO Daily",
      fetched_at: nowIso(),
      cached: false,
      latest_date: latest.date,
      latest_short_ratio_pct: latest.short_ratio_pct,
      latest_short_volume: latest.short_volume,
      latest_short_exempt_volume: latest.short_exempt_volume,
      latest_total_volume: latest.total_volume,
      avg_5d_pct: avg5,
      avg_20d_pct: avg20,
      trend_delta_pct: delta,
      elevated_days_5d: elevated5,
      yahoo_short_interest_pct: seed?.short_interest != null ? Math.round(seed.short_interest * 10000) / 100 : 1.8,
      regime,
      tone,
      summary: `Latest FINRA off-exchange short ratio is ${latest.short_ratio_pct.toFixed(1)}% (${latest.date}). 5D avg ${avg5.toFixed(1)}% sits ${Math.abs(delta).toFixed(1)}pp ${delta >= 0 ? "above" : "below"} the 20D baseline (${avg20.toFixed(1)}%), with ${elevated5}/5 recent sessions >=50%.`,
      days,
      error: null,
    } as FinraShortFlowResponse;
  }

  const notesMatch = path.match(/^\/api\/stocks\/([^/]+)\/notes$/);
  if (notesMatch && method === "PUT") {
    const sym = decodeURIComponent(notesMatch[1]).toUpperCase();
    const notes = String((body as { notes?: string })?.notes || "");
    st.notes[sym] = notes;
    saveAlphaState(st);
    return { symbol: sym, notes };
  }
  const catMatch = path.match(/^\/api\/stocks\/([^/]+)\/catalysts$/);
  if (catMatch) {
    const sym = decodeURIComponent(catMatch[1]).toUpperCase();
    const s = seedFor(sym);
    return {
      symbol: sym,
      next_earnings_date: "2027-01-28",
      earnings_history: [
        { quarter: "Q3 2026", eps_estimate: s.ntm_eps * 0.23, eps_actual: s.ntm_eps * 0.25, surprise_pct: 8.7 },
        { quarter: "Q2 2026", eps_estimate: s.ntm_eps * 0.21, eps_actual: s.ntm_eps * 0.225, surprise_pct: 7.1 },
      ],
      news: [{ title: `${s.name} expands next-generation roadmap ahead of Q4 report`, publisher: "Demo Wire", link: "https://example.com", published_at: nowIso(), summary: s.summary }],
      analyst_targets: { target_low: Math.round(s.price * 0.92), target_mean: s.street_pt, target_median: s.street_pt, target_high: Math.round(s.street_pt * 1.18), analyst_count: 34, recommendation: "buy", upside_pct: Math.round(((s.street_pt - s.price) / s.price) * 1000) / 10 },
      company_profile: { company_name: s.name, description: s.summary, sector: s.sector, industry: s.industry, website: "https://example.com", headquarters: "United States", country: "US", exchange: "NASDAQ", officers: [], gross_margin: 0.62, operating_margin: 0.36, profit_margin: 0.29, roe: 0.34 },
      financials_annual: [
        { period: "2024", revenue: 68_000_000_000, net_income: 21_000_000_000, free_cashflow: 19_000_000_000 },
        { period: "2025", revenue: 82_000_000_000, net_income: 26_500_000_000, free_cashflow: 24_200_000_000 },
      ],
      financials_quarterly: [],
      dividend_events: [],
    } as CatalystsResponse;
  }
  const synthMatch = path.match(/^\/api\/stocks\/pt-builder\/([^/]+)\/synthesize-evidence$/);
  if (synthMatch) {
    const sym = decodeURIComponent(synthMatch[1]).toUpperCase();
    const ctx = buildPtBuilderContext(st, sym);
    if (method === "DELETE") {
      return { symbol: sym, cleared: true, price_target: ctx.algo_pt };
    }
    return {
      symbol: sym,
      cached: false,
      synthesis: {
        symbol: sym,
        g0_delta_pct: 1.8,
        decay_delta: 0.04,
        hurdle_delta_bps: -25,
        margin_delta_pct: 1.5,
        summary: `Demo AI synthesis combines 10-Q backlog acceleration and constructive call commentary for ${sym}.`,
      },
      price_target: ctx.algo_pt,
    };
  }

  const sotpMatch = path.match(/^\/api\/stocks\/pt-builder\/([^/]+)\/draft-sotp$/);
  if (sotpMatch && method === "POST") {
    const sym = decodeURIComponent(sotpMatch[1]).toUpperCase();
    return {
      symbol: sym,
      source: "ai_10q",
      shares_out_m: 1500,
      segments: [
        { id: "seg_1", name: "Core Operating Business", metric_type: "revenue", value_b: 60, multiple: 4.2, enabled: true, note: "" },
        { id: "seg_2", name: "High-Margin Platform / Cloud", metric_type: "revenue", value_b: 24, multiple: 10.5, enabled: true, note: "" },
      ],
      rationale: `Demo 10-Q segment draft for ${sym}.`,
    };
  }

  const durMatch = path.match(/^\/api\/stocks\/([^/]+)\/durability$/);
  if (durMatch) {
    const sym = decodeURIComponent(durMatch[1]).toUpperCase();
    const s = seedFor(sym);
    const ctx = buildPtBuilderContext(st, sym);
    return {
      symbol: sym,
      durability_score: s.durability_score,
      cycle_risk_level: s.cycle_risk,
      summary_notes: [s.summary],
      watchout_flags: s.cycle_risk === "Elevated" ? [{ id: "cyc", label: "Cycle Sensitive", tone: "amber", title: "Verify cyclical haircut in PT Builder" }] : [],
      consensus: { cur_year_eps: s.ntm_eps * 0.92, next_year_eps: s.ntm_eps * 1.12, cur_year_eps_growth: s.eps_growth_fwd, next_year_eps_growth: s.eps_growth_fwd * 0.85, revision_trend: "Upgrading" },
      cycle_valuation: { source: "Demo Historicals", years_analyzed: 5, current_op_margin: 0.34, median_op_margin: 0.31, forward_pe: s.pe_fwd, normalized_pe: s.pe_fwd * 1.05, history: [{ year: "2023", revenue: 58e9, gross_margin: 0.59, operating_margin: 0.31, fcf: 16e9 }, { year: "2024", revenue: 69e9, gross_margin: 0.61, operating_margin: 0.33, fcf: 20e9 }, { year: "2025", revenue: 82e9, gross_margin: 0.63, operating_margin: 0.35, fcf: 24e9 }] },
      balance_sheet: { rev_yoy_trajectory: [{ quarter: "Q1", rev_yoy: 0.16 }, { quarter: "Q2", rev_yoy: 0.18 }], fcf_to_net_income: 0.94, capex_to_revenue: 0.08 },
      price_target: ctx.algo_pt,
      updated_at: nowIso(),
    } as StockDurabilityResponse;
  }
  const filingsDiffMatch = path.match(/^\/api\/stocks\/([^/]+)\/filings\/diff$/);
  if (filingsDiffMatch) {
    const sym = decodeURIComponent(filingsDiffMatch[1]).toUpperCase();
    return method === "POST"
      ? { symbol: sym, form: "10-Q", current_filing_date: "2026-10-30", prior_filing_date: "2026-07-30", current_accession: "001", prior_accession: "000", current_url: "https://www.sec.gov", prior_url: "https://www.sec.gov", headline: `${sym} Risk Language Stable Q/Q`, risk_drift: "Stable", executive_summary: "Minor wording updates around capital expenditure pacing; no material new litigation or concentration warnings.", demand_and_backlog_shifts: ["Enterprise backlog grew double digits YoY."], margin_and_pricing_shifts: ["Gross margin steady inside guidance range."], customer_concentration_changes: ["No single customer >12%"], new_risk_factors: [], removed_or_eased_risks: [], model_used: "credenza-demo", generated_at: nowIso() }
      : null;
  }
  const filingsSumMatch = path.match(/^\/api\/stocks\/([^/]+)\/filings\/summarize$/);
  if (filingsSumMatch) {
    const sym = decodeURIComponent(filingsSumMatch[1]).toUpperCase();
    return { symbol: sym, accession_number: "001", form: "10-Q", filing_date: "2026-10-30", headline: `${sym} Q3 10-Q Demo Brief`, tone: "Bullish", executive_summary: seedFor(sym).summary, key_metrics: ["Operating margin +140 bps YoY"], guidance_updates: ["Reaffirmed full-year FCF outlook"], segment_highlights: ["Core platform revenue accelerated"], risk_flags: ["Monitor capex payback cadence"], model_used: "credenza-demo", generated_at: nowIso() };
  }
  const filingsMatch = path.match(/^\/api\/stocks\/([^/]+)\/filings$/);
  if (filingsMatch) {
    const sym = decodeURIComponent(filingsMatch[1]).toUpperCase();
    return {
      symbol: sym,
      cik: "0000000000",
      filings: [
        { accession_number: "001", form: "10-Q", filing_date: "2026-10-30", primary_document: "q3.htm", description: "Form 10-Q Quarterly Report (Demo)", is_earnings_release: false, filing_url: "https://www.sec.gov", index_url: "https://www.sec.gov", has_summary: true },
        { accession_number: "000", form: "10-K", filing_date: "2026-02-20", primary_document: "fy.htm", description: "Form 10-K Annual Report (Demo)", is_earnings_release: false, filing_url: "https://www.sec.gov", index_url: "https://www.sec.gov", has_summary: false },
      ],
      updated_at: nowIso(),
    } as SecFilingsResponse;
  }
  const ecSearchMatch = path.match(/^\/api\/stocks\/([^/]+)\/earnings-call\/search$/);
  if (ecSearchMatch) {
    const sym = decodeURIComponent(ecSearchMatch[1]).toUpperCase();
    const q = query.get("q")?.trim() || `${sym} earnings call`;
    return {
      symbol: sym,
      query: q,
      search_url: `https://www.youtube.com/results?search_query=${encodeURIComponent(q)}`,
      results: [
        {
          video_id: "demoCall001",
          title: `${sym} Q3 2026 Earnings Conference Call`,
          channel_name: `${sym} Investor Relations`,
          published_text: "2 weeks ago",
          duration_text: "58:42",
          duration_seconds: 3522,
          view_count_text: "18K views",
          thumbnail_url: "https://i.ytimg.com/vi/demoCall001/hqdefault.jpg",
          video_url: "https://www.youtube.com/watch?v=demoCall001",
          inferred_quarter: "Q3 2026",
          is_likely_call: true,
          match_score: 115,
        },
        {
          video_id: "demoCall002",
          title: `${sym} Q2 2026 Earnings Call & Q&A Replay`,
          channel_name: "Earnings Replay",
          published_text: "3 months ago",
          duration_text: "51:15",
          duration_seconds: 3075,
          view_count_text: "11K views",
          thumbnail_url: "https://i.ytimg.com/vi/demoCall002/hqdefault.jpg",
          video_url: "https://www.youtube.com/watch?v=demoCall002",
          inferred_quarter: "Q2 2026",
          is_likely_call: true,
          match_score: 105,
        },
      ],
    };
  }
  const ecMatch = path.match(/^\/api\/stocks\/([^/]+)\/earnings-call$/);
  if (ecMatch) {
    const sym = decodeURIComponent(ecMatch[1]).toUpperCase();
    return method === "POST"
      ? { symbol: sym, quarter_label: "Q3 2026", source_type: "transcript", management_tone: "Constructive", headline: `${sym} Management Confident on 2027 Demand`, executive_summary: seedFor(sym).summary, guidance_highlights: ["Full-year capex remains disciplined against ROIC thresholds."], qa_pushback: ["Analysts probed gross margin trajectory next two quarters."], key_quotes: ["Pipeline visibility extends well into next fiscal year."], bullish_signals: ["Enterprise adoption beating internal plans"], red_flags: [], model_used: "credenza-demo", generated_at: nowIso() }
      : null;
  }
  const ytOffMatch = path.match(/^\/api\/stocks\/([^/]+)\/official-youtube$/);
  if (ytOffMatch) {
    const sym = decodeURIComponent(ytOffMatch[1]).toUpperCase();
    return { symbol: sym, is_followed: false, source: "demo", search_url: `https://www.youtube.com/results?search_query=${sym}+earnings+call` };
  }
  const singleMatch = path.match(/^\/api\/stocks\/([^/]+)(?:\/refresh)?$/);
  if (singleMatch) {
    const sym = decodeURIComponent(singleMatch[1]).toUpperCase();
    const base = st.stocks.find((s) => s.symbol === sym) ?? seedToStock(seedFor(sym));
    const stock = applyCustomOverlays(st, base);
    if (path.endsWith("/refresh") || method === "POST") {
      if (!st.stocks.some((s) => s.symbol === sym)) {
        st.stocks.push(stock);
        saveAlphaState(st);
      }
      return stock;
    }
    if (method === "DELETE") {
      st.stocks = st.stocks.filter((s) => s.symbol !== sym);
      saveAlphaState(st);
      return { removed: sym };
    }
    const price = stock.price ?? 100;
    const detail: StockDetailResponse = {
      stock,
      chart: buildChartSeries(sym, price, query.get("period") || "1Y"),
      performance: { d1: stock.change_pct, w1: 1.9, m1: 4.5, m3: (stock.perf_3m ?? 0.08) * 100, m6: 12.4, y1: 24.8, ytd: 21.3, y3: (stock.perf_3y ?? 0.8) * 100 },
      technical_overview: {
        overall_signal: (stock.rsi_14 ?? 50) > 65 ? "Buy" : "Constructive",
        buy_signals_pct: 72,
        rsi_14: stock.rsi_14,
        rsi_label: (stock.rsi_14 ?? 50) > 70 ? "Overbought" : (stock.rsi_14 ?? 50) < 35 ? "Oversold" : "Neutral",
        macd: stock.macd,
        macd_label: "Bullish Cross",
        stoch_k: 64,
        stoch_label: "Constructive",
        atr_14: Number((price * 0.022).toFixed(2)),
        atr_pct: 2.2,
        bb_pct: 0.62,
        bb_lower: Number((price * 0.94).toFixed(2)),
        bb_upper: Number((price * 1.06).toFixed(2)),
        ma_trend: "Uptrend",
        ma_stack: "20 > 50 > 200",
        ext_from_sma50_pct: 0.038,
        moving_averages: [
          { indicator: "SMA 20", value: stock.sma_20, distance_pct: 1.2, slope: "Rising", signal: "Buy" },
          { indicator: "SMA 50", value: stock.sma_50, distance_pct: 3.8, slope: "Rising", signal: "Buy" },
          { indicator: "SMA 200", value: stock.sma_200, distance_pct: 10.5, slope: "Rising", signal: "Buy" },
        ],
        support_resistance: [
          { type: "Support 1", level: Number((price * 0.95).toFixed(2)), distance_pct: -5.0, touches: 3, strength: "Strong", confluence: ["50-DMA Shelf"] },
          { type: "Resistance 1", level: Number((price * 1.08).toFixed(2)), distance_pct: 8.0, touches: 2, strength: "Moderate", confluence: ["52W High"] },
        ],
      },
      score_history: [
        { date: "2026-10-01", composite_score: (stock.composite_score ?? 80) - 3, price: price * 0.93, signal_tier: stock.signal_tier, model_base_target: stock.model_base_target },
        { date: "2026-11-01", composite_score: (stock.composite_score ?? 80) - 1.5, price: price * 0.97, signal_tier: stock.signal_tier, model_base_target: stock.model_base_target },
        { date: todayIsoDate(), composite_score: stock.composite_score ?? 80, price, signal_tier: stock.signal_tier, model_base_target: stock.model_base_target },
      ],
      company_profile: { company_name: stock.name, description: stock.top_reasons[0], sector: stock.sector, industry: stock.industry, website: "https://example.com", headquarters: "United States", exchange: "NASDAQ", officers: [], gross_margin: 0.62, operating_margin: 0.35, roe: 0.32 },
    };
    return detail;
  }

  if (path === "/api/markets/alexandria/budget" && method === "GET") {
    return {
      configured: false,
      usage_date_et: todayIsoDate(),
      daily_used: 0,
      daily_cap: 100,
      daily_remaining: 100,
      call_count: 0,
      team_remaining_credits: null,
      team_plan_credits: null,
    };
  }

  if (path === "/api/markets/fedwatch" && method === "GET") {
    return {
      ok: true,
      cached: true,
      stale: false,
      credits_cost: 0,
      fedwatch: null,
      budget: {
        configured: false,
        usage_date_et: todayIsoDate(),
        daily_used: 0,
        daily_cap: 100,
        daily_remaining: 100,
        call_count: 0,
      },
    };
  }

  if (path === "/api/markets/fx-ecb" && method === "GET") {
    return {
      ok: true,
      cached: true,
      stale: false,
      fx: null,
    };
  }

  const altDataMatch = path.match(/^\/api\/stocks\/([^/]+)\/alt-data(?:\/fetch)?$/);
  if (altDataMatch && (method === "GET" || method === "POST")) {
    return {
      symbol: decodeURIComponent(altDataMatch[1]).toUpperCase(),
      congress: null,
      institutions: null,
      targets: null,
      benzinga_wiims: null,
      budget: {
        configured: false,
        usage_date_et: todayIsoDate(),
        daily_used: 0,
        daily_cap: 100,
        daily_remaining: 100,
        call_count: 0,
      },
    };
  }

  if (path === "/api/portfolio/xray" && method === "GET") {
    return {
      total_value: 500_000,
      etfs_analyzed: [{ symbol: "QQQ", name: "Invesco QQQ Trust", portfolio_weight_pct: 20.0, value_usd: 100_000, lookthrough_coverage_pct: 53.0, top_holdings_count: 10 }],
      combined_top_stocks: [
        { symbol: "NVDA", name: "NVIDIA", sector: "Technology", direct_pct: 10.2, etf_indirect_pct: 1.6, total_pct: 11.8, total_usd: 59_000, sources: ["Direct", "via QQQ"] },
        { symbol: "MSFT", name: "Microsoft", sector: "Technology", direct_pct: 7.4, etf_indirect_pct: 1.6, total_pct: 9.0, total_usd: 45_000, sources: ["Direct", "via QQQ"] },
        { symbol: "AAPL", name: "Apple", sector: "Technology", direct_pct: 0.0, etf_indirect_pct: 1.8, total_pct: 1.8, total_usd: 9_000, sources: ["via QQQ"] },
      ],
      combined_sectors: [
        { sector: "Technology", direct_pct: 32.0, etf_indirect_pct: 5.5, total_pct: 37.5 },
        { sector: "Healthcare", direct_pct: 12.0, etf_indirect_pct: 0.0, total_pct: 12.0 },
      ],
      overlap_warnings: [{ symbol: "NVDA", severity: "medium", message: "NVDA true combined exposure is 11.8% (10.2% direct + 1.6% via ETFs)." }],
    };
  }

  if (path === "/api/stocks/fundamentals/chart" && method === "GET") {
    const rawSyms = (query.get("symbols") || "NVDA").split(",").map((s: string) => s.trim().toUpperCase()).filter(Boolean).slice(0, 5);
    const catalog = [
      { key: "revenue", label: "Revenue", category: "Income", unit: "usd", kind: "flow", default_chart: "bar" },
      { key: "gross_profit", label: "Gross Profit", category: "Income", unit: "usd", kind: "flow", default_chart: "bar" },
      { key: "operating_income", label: "Operating Income", category: "Income", unit: "usd", kind: "flow", default_chart: "bar" },
      { key: "net_income", label: "Net Income", category: "Income", unit: "usd", kind: "flow", default_chart: "bar" },
      { key: "free_cashflow", label: "Free Cash Flow", category: "Cash Flow", unit: "usd", kind: "flow", default_chart: "bar" },
      { key: "gross_margin", label: "Gross Margin", category: "Margins & Returns", unit: "pct", kind: "ratio", default_chart: "line" },
      { key: "operating_margin", label: "Operating Margin", category: "Margins & Returns", unit: "pct", kind: "ratio", default_chart: "line" },
      { key: "revenue_growth", label: "Revenue Growth", category: "Growth", unit: "pct", kind: "growth", default_chart: "line" },
    ];
    const mkPts = (sym: string, base: number, growth: number, count: number, mode: "annual" | "quarterly") => {
      const pts = [];
      let val = base;
      for (let i = 0; i < count; i++) {
        const y = mode === "annual" ? 2019 + i : 2023 + Math.floor(i / 4);
        const q = (i % 4) + 1;
        const yy = String(y).slice(2);
        const jitter = sym === "AAPL" ? 0.94 : sym === "MSFT" ? 1.03 : 1 + (i % 3 === 1 ? 0.14 : 0.05);
        val = val * (1 + growth) * (jitter / 1.05);
        pts.push({
          period: mode === "annual" ? String(y) : `${y}-Q${q}`,
          label: mode === "annual" ? `FY '${yy}` : `Q${q} '${yy}`,
          end_date: mode === "annual" ? `${y}-12-31` : `${y}-${String(q * 3).padStart(2, "0")}-28`,
          value: Math.round(val),
        });
      }
      return pts;
    };
    const mkGrowth = (pts: { period: string; label: string; end_date: string; value: number }[], step: number) =>
      pts.slice(step).map((p, idx) => ({
        period: p.period,
        label: p.label,
        end_date: p.end_date,
        value: Number((((p.value - pts[idx].value) / Math.max(1, pts[idx].value)) * 100).toFixed(2)),
      }));
    const datasets: Record<string, unknown> = {};
    for (const sym of rawSyms) {
      const scale = sym === "AAPL" ? 90e9 : sym === "MSFT" ? 60e9 : 7e9;
      const gq = sym === "NVDA" ? 0.16 : 0.03;
      const ga = sym === "NVDA" ? 0.48 : 0.11;
      const revQ = mkPts(sym, scale, gq, 16, "quarterly");
      const revA = mkPts(sym, scale * 3.8, ga, 8, "annual");
      datasets[sym] = {
        symbol: sym,
        name: sym,
        source: "sec_xbrl",
        updated_at: nowIso(),
        annual: {
          revenue: revA,
          gross_profit: revA.map((p) => ({ ...p, value: Math.round(p.value * 0.68) })),
          operating_income: revA.map((p) => ({ ...p, value: Math.round(p.value * 0.42) })),
          net_income: revA.map((p) => ({ ...p, value: Math.round(p.value * 0.36) })),
          free_cashflow: revA.map((p) => ({ ...p, value: Math.round(p.value * 0.31) })),
          gross_margin: revA.map((p, i) => ({ ...p, value: Number((62 + i * 1.4).toFixed(2)) })),
          operating_margin: revA.map((p, i) => ({ ...p, value: Number((31 + i * 2.1).toFixed(2)) })),
          revenue_growth: mkGrowth(revA, 1),
        },
        quarterly: {
          revenue: revQ,
          gross_profit: revQ.map((p) => ({ ...p, value: Math.round(p.value * 0.7) })),
          operating_income: revQ.map((p) => ({ ...p, value: Math.round(p.value * 0.46) })),
          net_income: revQ.map((p) => ({ ...p, value: Math.round(p.value * 0.39) })),
          free_cashflow: revQ.map((p) => ({ ...p, value: Math.round(p.value * 0.33) })),
          gross_margin: revQ.map((p, i) => ({ ...p, value: Number((64 + i * 0.6).toFixed(2)) })),
          operating_margin: revQ.map((p, i) => ({ ...p, value: Number((34 + i * 1.1).toFixed(2)) })),
          revenue_growth: mkGrowth(revQ, 4),
        },
        ttm: {
          revenue: revQ.slice(3).map((p, i) => ({ ...p, value: revQ.slice(i, i + 4).reduce((s, x) => s + x.value, 0) })),
          revenue_growth: mkGrowth(revQ, 4),
        },
      };
    }
    return { symbols: rawSyms, catalog, datasets, updated_at: nowIso() };
  }

  if (path === "/api/stocks/fundamentals/saved" && method === "GET") {
    return { items: [] };
  }

  if (path === "/api/stocks/fundamentals/saved" && method === "POST") {
    const b = (body ?? {}) as { name?: string; config?: Record<string, unknown> };
    return { id: "demo-chart-1", name: b.name || "Saved Chart", config: b.config || {}, created_at: nowIso() };
  }

  const delSavedMatch = path.match(/^\/api\/stocks\/fundamentals\/saved\/([^/]+)$/);
  if (delSavedMatch && method === "DELETE") {
    return { ok: true, id: decodeURIComponent(delSavedMatch[1]) };
  }

  if (path === "/api/markets/ipos" && method === "GET") {
    const lockups = [
      { symbol: "ANT", company_name: "Anthropic, PBC", bucket: "next_week", lockup_date: "Jan 5, 2027", lockup_date_iso: "2027-01-05", days_left: 6, shares_unlocking: "303.00M", shares_num: 303e6, unlock_value: "45.90B", unlock_value_usd: 45.9e9, lockup_trigger: "Free from Jan 5, 2027", filing_url: "https://www.sec.gov/Archives/edgar/", is_held: false, is_staged: false },
      { symbol: "CSQR", company_name: "Csquare, Inc.", bucket: "after_next_week", lockup_date: "Jan 12, 2027", lockup_date_iso: "2027-01-12", days_left: 13, shares_unlocking: "106.89M", shares_num: 106.89e6, unlock_value: "1.79B", unlock_value_usd: 1.79e9, lockup_trigger: "180 days after prospectus", filing_url: "https://www.sec.gov/Archives/edgar/", is_held: false, is_staged: false },
      { symbol: "JMKE", company_name: "Jersey Mike's Subs Inc.", bucket: "after_next_week", lockup_date: "Jan 26, 2027", lockup_date_iso: "2027-01-26", days_left: 27, shares_unlocking: "274.16M", shares_num: 274.16e6, unlock_value: "5.02B", unlock_value_usd: 5.02e9, lockup_trigger: "180 days after prospectus", filing_url: "https://www.sec.gov/Archives/edgar/", is_held: false, is_staged: false },
    ];
    const recent_ipos = [
      { ipo_date: "Nov 18, 2026", ipo_date_iso: "2026-11-18", symbol: "CSQR", company_name: "Csquare, Inc.", ipo_price: 22.0, current_price: 16.75, return_pct: -23.86, is_held: false, is_staged: false },
      { ipo_date: "Oct 09, 2026", ipo_date_iso: "2026-10-09", symbol: "JMKE", company_name: "Jersey Mike's Subs Inc.", ipo_price: 18.0, current_price: 24.15, return_pct: 34.17, is_held: false, is_staged: false },
    ];
    return {
      year: 2026,
      lockups,
      recent_ipos,
      upcoming_ipos: [],
      filings: [
        { filing_date: "Dec 19, 2026", symbol: "TBD", company_name: "Demo Cloud Systems, Inc.", price_range: "$14.00 - $16.00", shares_offered: "12.50M", form: "S-1", filing_url: "https://www.sec.gov/Archives/edgar/", source: "stockanalysis" },
      ],
      sources: { lockups: "demo", recent_ipos: "demo", upcoming_ipos: "demo", filings: "demo" },
      summary: {
        upcoming_lockups_count: 3,
        lockups_7d_count: 1,
        lockups_7d_value_usd: 45.9e9,
        recent_ipos_count: 2,
        recent_pullbacks_count: 1,
        recent_winners_count: 1,
        upcoming_ipos_count: 0,
        filings_count: 1,
        held_or_staged_lockups: 0,
      },
      updated_at: nowIso(),
    };
  }

  if (path === "/api/markets/ipos/lockups-by-symbol" && method === "GET") {
    return {
      lockups: {
        ANT: { symbol: "ANT", company_name: "Anthropic, PBC", lockup_date: "Jan 5, 2027", days_left: 6, shares_unlocking: "303.00M", unlock_value: "45.90B", lockup_trigger: "Free from Jan 5, 2027", filing_url: "https://www.sec.gov/Archives/edgar/", bucket: "next_week" },
      },
      updated_at: nowIso(),
    };
  }

  if (path === "/api/markets/congress-tape" && method === "GET") {
    return {
      ok: true,
      trades: [
        { trade_id: "demo-1", ticker: "NVDA", asset_name: "NVIDIA CORP", politician: "Rep. Jane Doe", bioguide_id: "D000001", party: "D", chamber: "House", transaction: "Purchase", amount_range: "$50,001 - $100,000", traded_date: "2026-12-18", filed_date: "2026-12-28", excess_return_pct: 4.2, trade_url: "https://www.quiverquant.com/congresstrading/", politician_url: "https://www.quiverquant.com/congresstrading/", is_held: false, is_staged: true, in_universe: true },
        { trade_id: "demo-2", ticker: "NVDA", asset_name: "NVIDIA CORP", politician: "Sen. John Smith", bioguide_id: "S000002", party: "R", chamber: "Senate", transaction: "Purchase", amount_range: "$15,001 - $50,000", traded_date: "2026-12-19", filed_date: "2026-12-27", excess_return_pct: 3.1, trade_url: "https://www.quiverquant.com/congresstrading/", politician_url: "https://www.quiverquant.com/congresstrading/", is_held: false, is_staged: true, in_universe: true },
      ],
      cluster_buys: [
        { symbol: "NVDA", politicians: ["Rep. Jane Doe", "Sen. John Smith"], count: 2, parties: ["D", "R"], bipartisan: true, latest_date: "2026-12-28", is_held: false, is_staged: true, in_universe: true },
      ],
      summary: { total: 2, buys: 2, sells: 0, held_hits: 0, staged_hits: 2, cluster_count: 1 },
      cached: true,
      stale: false,
      credits_cost: 0,
      fetched_at: nowIso(),
      budget: { configured: false, usage_date_et: todayIsoDate(), daily_used: 0, daily_cap: 150, daily_remaining: 150, call_count: 0 },
    };
  }

  if (path === "/api/markets/congress-politician" && method === "GET") {
    return {
      ok: true,
      politician: query.get("name") || "Demo Representative",
      bioguide_id: query.get("bioguide_id") || "D000001",
      party: "D",
      chamber: "House",
      net_worth: "$12.4M",
      yearly_volume: [],
      sectors: [],
      trades: [
        { ticker: "NVDA", transaction: "Purchase", amount_range: "$50,001 - $100,000", traded_date: "2026-12-18", filed_date: "2026-12-28", excess_return_pct: 4.2 },
      ],
      cached: true,
      credits_cost: 0,
      budget: { configured: false, usage_date_et: todayIsoDate(), daily_used: 0, daily_cap: 150, daily_remaining: 150, call_count: 0 },
    };
  }

  if (path === "/api/markets/institution-leaderboard" && method === "GET") {
    return {
      ok: true,
      funds: [{ rank: 1, fund: "Demo Alpha Capital", estimated_return_pct: 28.4, holdings_count: 42, aum_usd: 4.2e9, report_period: "2026-09-30" }],
      cached: true,
      stale: false,
      credits_cost: 0,
      fetched_at: nowIso(),
      budget: { configured: false, usage_date_et: todayIsoDate(), daily_used: 0, daily_cap: 150, daily_remaining: 150, call_count: 0 },
    };
  }

  if (path === "/api/stocks/alt-data/badges" && method === "GET") {
    return {
      badges: {
        NVDA: { congress_buys: 2, congress_sells: 0, options_sentiment: "Bullish", call_put_ratio: 1.85, top_fund_count: 2, median_target: 185, tooltip: "Congress: 2B / 0S · 13F Options: Bullish (1.85 C/P) · 2 Top-100 Fund(s) · Quiver PT $185" },
      },
      updated_at: nowIso(),
    };
  }

  if (path === "/api/stocks/alt-data/book-preview" && method === "GET") {
    return {
      symbols_count: 8,
      calls_needed: 12,
      estimated_credits: 60,
      by_section: { targets: 5, institutions: 2, congress: 5 },
      stale_symbols: ["NVDA", "MSFT", "GOOG"],
      leaderboard_stale: true,
      budget: { configured: false, usage_date_et: todayIsoDate(), daily_used: 0, daily_cap: 150, daily_remaining: 150, call_count: 0 },
    };
  }

  if (path === "/api/stocks/alt-data/book-refresh" && method === "POST") {
    return {
      refreshed_calls: 0,
      credits_spent: 0,
      symbols_updated: [],
      cap_reached: false,
      budget: { configured: false, usage_date_et: todayIsoDate(), daily_used: 0, daily_cap: 150, daily_remaining: 150, call_count: 0 },
    };
  }

  const fedMatch = path.match(/^\/api\/stocks\/([^/]+)\/federal-contracts$/);
  if (fedMatch && method === "GET") {
    const sym = decodeURIComponent(fedMatch[1]).toUpperCase();
    return {
      symbol: sym,
      recipient_terms: [sym],
      ttm_obligations_usd: 1_434_174_440,
      prior_ttm_obligations_usd: 940_000_000,
      yoy_growth_pct: 52.6,
      contracts_to_revenue_pct: 31.2,
      top_agency: "Department of Defense",
      signal_label: "Surging",
      quarterly_series: [
        { period: "FY25 Q1", fiscal_year: 2025, quarter: 1, amount_usd: 185e6 },
        { period: "FY25 Q2", fiscal_year: 2025, quarter: 2, amount_usd: 220e6 },
        { period: "FY25 Q3", fiscal_year: 2025, quarter: 3, amount_usd: 245e6 },
        { period: "FY25 Q4", fiscal_year: 2025, quarter: 4, amount_usd: 290e6 },
        { period: "FY26 Q1", fiscal_year: 2026, quarter: 1, amount_usd: 310e6 },
        { period: "FY26 Q2", fiscal_year: 2026, quarter: 2, amount_usd: 342e6 },
        { period: "FY26 Q3", fiscal_year: 2026, quarter: 3, amount_usd: 380e6 },
        { period: "FY26 Q4", fiscal_year: 2026, quarter: 4, amount_usd: 402e6 },
      ],
      agency_breakdown: [
        { agency: "Department of Defense", amount_usd: 1_263_409_118, count: 2 },
        { agency: "Department of Homeland Security", amount_usd: 170_765_322, count: 1 },
      ],
      awards: [
        { award_id: "W9128Z26FA001", recipient_name: `${sym} USG INC`, amount_usd: 1_118_376_027, agency: "Department of Defense", start_date: "2025-10-15", description: "CDAO Maven Smart System Expansion", award_url: "https://www.usaspending.gov/" },
        { award_id: "70CTD022FR0000170", recipient_name: `${sym} TECHNOLOGIES INC.`, amount_usd: 170_765_322, agency: "Department of Homeland Security", start_date: "2022-09-26", description: "Investigative Case Management Platform", award_url: "https://www.usaspending.gov/" },
      ],
      updated_at: nowIso(),
      cached: true,
      stale: false,
    };
  }

  if (path === "/api/markets/congress-contract-convergences" && method === "GET") {
    return {
      convergences: [
        { symbol: "PLTR", politicians: ["Rep. Demo A", "Sen. Demo B"], congress_buys: 2, bipartisan: true, latest_trade_date: "2026-12-28", ttm_obligations_usd: 1_434_174_440, yoy_growth_pct: 52.6, contracts_to_revenue_pct: 31.2, top_agency: "Department of Defense", signal_label: "Surging" },
      ],
      updated_at: nowIso(),
    };
  }

  const ytConsMatch = path.match(/^\/api\/youtube\/consensus\/([^/]+)$/);
  if (ytConsMatch && method === "GET") {
    return null;
  }
  if (ytConsMatch && method === "POST") {
    const sym = decodeURIComponent(ytConsMatch[1]).toUpperCase();
    return {
      symbol: sym,
      days: 30,
      headline: `Creator sentiment on ${sym} turned more constructive over the past 10 days on cloud/margin acceleration.`,
      sentiment_trend: "Improving",
      trend_summary: `Recent analyst videos emphasize operating leverage and recurring backlog, shifting from earlier valuation caution.`,
      bull_themes: ["Cloud margin expansion", "Resilient enterprise backlog"],
      bear_themes: ["Elevated CapEx run-rate", "Multiple sensitivity to rates"],
      emerging_catalysts: ["Custom silicon efficiency gains"],
      stats: {
        total_videos: 14,
        bullish: 9,
        bearish: 2,
        neutral: 3,
        bullish_pct: 64.3,
        bearish_pct: 14.3,
        neutral_pct: 21.4,
        channels: 6,
        recent_bullish_pct: 75.0,
        earlier_bullish_pct: 50.0,
        quantitative_trend: "Improving",
      },
      model_used: "demo-synthesis",
      generated_at: nowIso(),
      cached: false,
    };
  }

  // Metis Portfolio (6:00 PM ET Long/Short paper game) demo handlers
  if (path.startsWith("/api/stocks/metis-portfolio")) {
    const buildDemoMp = () => {
      const today = new Date().toISOString().slice(0, 10);
      const season = {
        id: 1,
        name: "Season 1",
        status: "active",
        starting_capital: 100000,
        cash: 52500,
        realized_pnl: 2480,
        spy_start_price: 582.4,
        user_start_equity: 485000,
        started_at: nowIso(),
        ended_at: null,
        config: {
          telegram_enabled: false,
          max_longs: 5,
          max_shorts: 5,
          max_gross_pct: 0.2,
          run_hour_et: 18,
        },
      };
      const open_positions = [
        {
          id: 101,
          season_id: 1,
          symbol: "NVDA",
          company_name: "NVIDIA Corporation",
          sector: "Technology",
          side: "long" as const,
          status: "open" as const,
          shares: 72.4638,
          avg_entry_price: 138.0,
          entry_notional: 10000,
          current_price: 147.2,
          current_value: 10666.67,
          day_change_pct: 0.018,
          unrealized_pnl: 666.67,
          unrealized_pnl_pct: 0.06667,
          tranches_count: 1,
          tranches: [{ date: "2026-12-23", price: 138.0, shares: 72.4638, notional: 10000, reason: "Starter (high)" }],
          stop_loss: 139.38,
          take_profit: 162.0,
          initial_stop_loss: 129.0,
          trailing_stop_active: true,
          sl_progress_pct: 34.6,
          conviction: "high",
          entry_score: 88.4,
          thesis: "Breakout above 20-day pivot on expanding volume with accelerating data-center momentum.",
          catalysts: ["MACD+", "RSI 61", "PT +22%"],
          opened_date: "2026-12-23",
          opened_at: nowIso(),
          closed_date: null,
          closed_at: null,
          exit_price: null,
          exit_reason: null,
          realized_pnl: null,
          realized_pnl_pct: null,
          days_held: 4,
          last_reviewed_date: today,
        },
        {
          id: 102,
          season_id: 1,
          symbol: "MSFT",
          company_name: "Microsoft Corporation",
          sector: "Technology",
          side: "long" as const,
          status: "open" as const,
          shares: 17.4419,
          avg_entry_price: 430.0,
          entry_notional: 7500,
          current_price: 438.9,
          current_value: 7655.23,
          day_change_pct: 0.009,
          unrealized_pnl: 155.23,
          unrealized_pnl_pct: 0.0207,
          tranches_count: 1,
          tranches: [{ date: "2026-12-29", price: 430.0, shares: 17.4419, notional: 7500, reason: "Starter (medium)" }],
          stop_loss: 412.0,
          take_profit: 468.0,
          initial_stop_loss: 412.0,
          trailing_stop_active: false,
          sl_progress_pct: 48.0,
          conviction: "medium",
          entry_score: 79.1,
          thesis: "Constructive pullback reclaim above SMA50 with resilient enterprise cloud checks.",
          catalysts: ["> SMA50", "Congress buy"],
          opened_date: "2026-12-29",
          opened_at: nowIso(),
          closed_date: null,
          closed_at: null,
          exit_price: null,
          exit_reason: null,
          realized_pnl: null,
          realized_pnl_pct: null,
          days_held: 1,
          last_reviewed_date: today,
        },
        {
          id: 103,
          season_id: 1,
          symbol: "INTC",
          company_name: "Intel Corporation",
          sector: "Technology",
          side: "short" as const,
          status: "open" as const,
          shares: 416.6667,
          avg_entry_price: 24.0,
          entry_notional: 10000,
          current_price: 22.15,
          current_value: 10770.83,
          day_change_pct: -0.024,
          unrealized_pnl: 770.83,
          unrealized_pnl_pct: 0.07708,
          tranches_count: 1,
          tranches: [{ date: "2026-12-22", price: 24.0, shares: 416.6667, notional: 10000, reason: "Starter (high)" }],
          stop_loss: 23.76,
          take_profit: 19.5,
          initial_stop_loss: 26.2,
          trailing_stop_active: true,
          sl_progress_pct: 37.8,
          conviction: "high",
          entry_score: 82.0,
          thesis: "Relative strength breakdown below SMA50 with foundry margin headwinds and rising short flow.",
          catalysts: ["< SMA50", "MACD-", "10-Q risk rising"],
          opened_date: "2026-12-22",
          opened_at: nowIso(),
          closed_date: null,
          closed_at: null,
          exit_price: null,
          exit_reason: null,
          realized_pnl: null,
          realized_pnl_pct: null,
          days_held: 5,
          last_reviewed_date: today,
        },
        {
          id: 104,
          season_id: 1,
          symbol: "WBA",
          company_name: "Walgreens Boots Alliance",
          sector: "Healthcare",
          side: "short" as const,
          status: "open" as const,
          shares: 750.0,
          avg_entry_price: 10.0,
          entry_notional: 7500,
          current_price: 10.22,
          current_value: 7335.0,
          day_change_pct: 0.011,
          unrealized_pnl: -165.0,
          unrealized_pnl_pct: -0.022,
          tranches_count: 1,
          tranches: [{ date: "2026-12-29", price: 10.0, shares: 750.0, notional: 7500, reason: "Starter (medium)" }],
          stop_loss: 11.1,
          take_profit: 8.2,
          initial_stop_loss: 11.1,
          trailing_stop_active: false,
          sl_progress_pct: 30.3,
          conviction: "medium",
          entry_score: 74.5,
          thesis: "Weak free cash flow coverage and downward trend channel despite minor bounce.",
          catalysts: ["< SMA50", "PT -18%"],
          opened_date: "2026-12-29",
          opened_at: nowIso(),
          closed_date: null,
          closed_at: null,
          exit_price: null,
          exit_reason: null,
          realized_pnl: null,
          realized_pnl_pct: null,
          days_held: 1,
          last_reviewed_date: today,
        },
      ];
      const closed_positions = [
        {
          id: 91,
          season_id: 1,
          symbol: "AVGO",
          company_name: "Broadcom Inc.",
          sector: "Technology",
          side: "long" as const,
          status: "closed" as const,
          shares: 50,
          avg_entry_price: 200,
          entry_notional: 0,
          current_price: 226,
          current_value: 0,
          unrealized_pnl: 0,
          unrealized_pnl_pct: 0,
          tranches_count: 1,
          tranches: [],
          stop_loss: 188,
          take_profit: 226,
          initial_stop_loss: 188,
          trailing_stop_active: false,
          conviction: "high",
          entry_score: 85.0,
          thesis: "Momentum breakout into AI networking ramp.",
          catalysts: ["MACD+"],
          opened_date: "2026-12-16",
          opened_at: nowIso(),
          closed_date: "2026-12-24",
          closed_at: nowIso(),
          exit_price: 226,
          exit_reason: "take_profit",
          realized_pnl: 1300,
          realized_pnl_pct: 0.13,
          days_held: 6,
          last_reviewed_date: "2026-12-24",
        },
        {
          id: 92,
          season_id: 1,
          symbol: "KSS",
          company_name: "Kohl's Corporation",
          sector: "Consumer",
          side: "short" as const,
          status: "closed" as const,
          shares: 600,
          avg_entry_price: 15,
          entry_notional: 0,
          current_price: 13.03,
          current_value: 0,
          unrealized_pnl: 0,
          unrealized_pnl_pct: 0,
          tranches_count: 1,
          tranches: [],
          stop_loss: 16.4,
          take_profit: 13.03,
          initial_stop_loss: 16.4,
          trailing_stop_active: true,
          conviction: "medium",
          entry_score: 77.0,
          thesis: "Holiday traffic softness and elevated short interest.",
          catalysts: ["< SMA50"],
          opened_date: "2026-12-17",
          opened_at: nowIso(),
          closed_date: "2026-12-26",
          closed_at: nowIso(),
          exit_price: 13.03,
          exit_reason: "take_profit",
          realized_pnl: 1180,
          realized_pnl_pct: 0.1311,
          days_held: 6,
          last_reviewed_date: "2026-12-26",
        },
      ];
      const equity_curve = [
        { trade_date: "2026-12-18", equity: 100250, cash: 80000, gross_exposure: 20250, net_exposure: 500, spy_normalized: 100100, user_normalized: 100180 },
        { trade_date: "2026-12-21", equity: 101120, cash: 65000, gross_exposure: 35800, net_exposure: 1200, spy_normalized: 100420, user_normalized: 100650 },
        { trade_date: "2026-12-22", equity: 100890, cash: 60000, gross_exposure: 40200, net_exposure: -800, spy_normalized: 100210, user_normalized: 100400 },
        { trade_date: "2026-12-23", equity: 101940, cash: 55000, gross_exposure: 45800, net_exposure: 900, spy_normalized: 100750, user_normalized: 101100 },
        { trade_date: "2026-12-24", equity: 102650, cash: 62500, gross_exposure: 38200, net_exposure: 600, spy_normalized: 100980, user_normalized: 101420 },
        { trade_date: "2026-12-29", equity: 103480, cash: 52500, gross_exposure: 36400, net_exposure: 400, spy_normalized: 101180, user_normalized: 101640 },
        { trade_date: today, equity: 103908, cash: 52500, gross_exposure: 36428, net_exposure: 217, spy_normalized: 101320, user_normalized: 101900 },
      ];
      return {
        season,
        seasons: [season],
        stats: {
          equity: 103907.73,
          cash: 52500,
          total_pnl: 3907.73,
          total_pnl_pct: 0.03908,
          realized_pnl: 2480,
          unrealized_pnl: 1427.73,
          gross_exposure: 36427.73,
          gross_exposure_pct: 0.3506,
          net_exposure: 216.9,
          net_exposure_pct: 0.0021,
          open_longs: 2,
          open_shorts: 2,
          spy_return_pct: 0.0132,
          vs_spy_pct: 0.02588,
          user_return_pct: 0.019,
          vs_user_pct: 0.02008,
          total_closed: 2,
          win_rate: 1.0,
          long_closed: 1,
          long_win_rate: 1.0,
          long_avg_pct: 0.13,
          long_realized_pnl: 1300,
          short_closed: 1,
          short_win_rate: 1.0,
          short_avg_pct: 0.1311,
          short_realized_pnl: 1180,
          long_short_spread_pct: 0.2611,
          current_streak: 2,
          sharpe_approx: 3.12,
        },
        open_positions,
        closed_positions,
        sessions: [
          {
            id: 1,
            season_id: 1,
            trade_date: today,
            run_at: nowIso(),
            engine_mode: "cloud_llm",
            model_used: "gemini-demo",
            rising_star_symbol: "MSFT",
            rising_star_thesis: "Reclaiming SMA50 with improving institutional flow and steady cloud margin outlook.",
            rising_star_action: "opened",
            floundering_symbol: "WBA",
            floundering_thesis: "Weak cash-flow coverage and persistent downward trend below key moving averages.",
            floundering_action: "opened",
            journal_entry: "Kept net exposure near flat after locking trailing stops on NVDA (+6.7%) and INTC short (+7.7%). Added MSFT on pullback strength paired against WBA fragility.",
            market_note: "Constructive mega-cap tape with selective dispersion.",
            actions: [
              { action: "trail_stop", symbol: "NVDA", side: "long", new_stop_loss: 139.38 },
              { action: "trail_stop", symbol: "INTC", side: "short", new_stop_loss: 23.76 },
              { action: "open_long", symbol: "MSFT", side: "long", price: 430.0, notional: 7500 },
              { action: "open_short", symbol: "WBA", side: "short", price: 10.0, notional: 7500 },
            ],
          },
        ],
        events: [
          { id: 1, position_id: 102, trade_date: today, event_type: "open_long", symbol: "MSFT", side: "long", shares: 17.44, price: 430, notional: 7500, realized_pnl: null, note: "Opened LONG (medium) $7,500 @ $430.00", created_at: nowIso() },
          { id: 2, position_id: 104, trade_date: today, event_type: "open_short", symbol: "WBA", side: "short", shares: 750, price: 10, notional: 7500, realized_pnl: null, note: "Opened SHORT (medium) $7,500 @ $10.00", created_at: nowIso() },
          { id: 3, position_id: 91, trade_date: "2026-12-24", event_type: "take_profit", symbol: "AVGO", side: "long", shares: 50, price: 226, notional: 11300, realized_pnl: 1300, note: "Auto take profit fill @ $226.00", created_at: nowIso() },
        ],
        equity_curve,
        schedule: {
          run_hour_et: 18,
          is_market_day: true,
          today_et: today,
          ran_today: true,
          next_run_et: nowIso(),
          telegram_enabled: false,
          max_longs: 5,
          max_shorts: 5,
        },
      };
    };

    const ws = buildDemoMp();
    if (path === "/api/stocks/metis-portfolio/summary") {
      return {
        season_name: ws.season.name,
        equity: ws.stats.equity,
        total_pnl: ws.stats.total_pnl,
        total_pnl_pct: ws.stats.total_pnl_pct,
        vs_spy_pct: ws.stats.vs_spy_pct,
        open_longs: ws.stats.open_longs,
        open_shorts: ws.stats.open_shorts,
        latest_trade_date: ws.sessions[0]?.trade_date ?? null,
        latest_rising_star: ws.sessions[0]?.rising_star_symbol ?? null,
        latest_floundering: ws.sessions[0]?.floundering_symbol ?? null,
        ran_today: true,
      };
    }
    if (path === "/api/stocks/metis-portfolio/run" && method === "POST") {
      return {
        status: "completed",
        trade_date: ws.schedule.today_et,
        engine_mode: "cloud_llm",
        actions_count: 4,
        summary: `Demo session complete: +MSFT / -WBA · Equity $103,908`,
        session: ws.sessions[0],
        workspace: ws,
      };
    }
    return ws;
  }

  return undefined;
}
