export interface ScoreBreakdownItem {
  pillar: string;
  metric: string;
  label: string;
  raw_value: number | string | null;
  display_value: string;
  sub_score: number;
  weight_in_pillar: number;
  contribution: number;
}

export interface StockSummary {
  symbol: string;
  yahoo_symbol?: string | null;
  name?: string | null;
  sector?: string | null;
  industry?: string | null;
  is_benchmark: number;
  in_watchlist: number;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  volume?: number | null;
  avg_vol?: number | null;
  prev_close?: number | null;
  open_price?: number | null;
  day_low?: number | null;
  day_high?: number | null;
  week52_low?: number | null;
  week52_high?: number | null;
  market_cap?: number | null;
  pe_fwd?: number | null;
  peg_fwd?: number | null;
  price_to_cf?: number | null;
  eps_growth_fwd?: number | null;
  revenue_fwd?: number | null;
  ebitda_fwd?: number | null;
  eps_estimate?: number | null;
  eps_actual?: number | null;
  perf_3m?: number | null;
  perf_3y?: number | null;
  debt_to_fcf?: number | null;
  total_cash?: number | null;
  lt_debt_to_cap?: number | null;
  beta_24m?: number | null;
  insider_pct?: number | null;
  short_interest?: number | null;
  yield_ttm?: number | null;
  yield_fwd?: number | null;
  yield_4y_avg?: number | null;
  div_rate_ttm?: number | null;
  div_rate_fwd?: number | null;
  payout_ratio?: number | null;
  payout_4y_avg?: number | null;
  div_growth_3y?: number | null;
  div_growth_5y?: number | null;
  div_years_growth?: number | null;
  div_consecutive_years?: number | null;
  ex_div_date?: string | null;
  payout_date?: string | null;
  div_frequency?: string | null;
  rsi_14?: number | null;
  sma_20?: number | null;
  sma_50?: number | null;
  sma_200?: number | null;
  ema_12?: number | null;
  ema_26?: number | null;
  macd?: number | null;
  macd_signal?: number | null;
  macd_hist?: number | null;
  composite_score?: number | null;
  valuation_score?: number | null;
  growth_score?: number | null;
  health_score?: number | null;
  technical_score?: number | null;
  signal_tier?: string | null;
  score_breakdown: ScoreBreakdownItem[];
  top_reasons: string[];
  notes: string;
  data_source: string;
  universe_pack?: string | null;
  next_earnings_date?: string | null;
  score_delta_7d?: number | null;
  rs_vs_spy_3m?: number | null;
  bb_squeeze?: number | null;
  rel_volume?: number | null;
  has_recent_form4?: boolean;
  last_updated?: string | null;
  ai_verdict?: string | null;
  ai_conviction?: string | null;
  ai_memo_at?: string | null;
  model_bear_target?: number | null;
  model_base_target?: number | null;
  model_bull_target?: number | null;
  model_upside_pct?: number | null;
  model_asymmetry_rr?: number | null;
  cycle_risk_level?: string | null;
  durability_score?: number | null;
  model_updated_at?: string | null;
}

export interface UniversePackInfo {
  id: string;
  label: string;
  description: string;
  total_symbols: number;
  seeded_count: number;
  hydrated_count: number;
  is_etf: boolean;
}

export interface CandlePoint {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface IndicatorPoint {
  time: string;
  value: number | null;
}

export interface MacdPoint {
  time: string;
  macd: number | null;
  signal: number | null;
  hist: number | null;
}

export interface ChartSeries {
  period: string;
  candles: CandlePoint[];
  sma_20: IndicatorPoint[];
  sma_50: IndicatorPoint[];
  sma_200: IndicatorPoint[];
  ema_12: IndicatorPoint[];
  ema_26: IndicatorPoint[];
  rsi_14: IndicatorPoint[];
  macd: MacdPoint[];
  bb_upper?: IndicatorPoint[];
  bb_lower?: IndicatorPoint[];
}

export interface PerformanceMetrics {
  d1?: number | null;
  w1?: number | null;
  m1?: number | null;
  m3?: number | null;
  m6?: number | null;
  y1?: number | null;
  ytd?: number | null;
  y3?: number | null;
}

export interface MovingAverageRow {
  indicator: string;
  value?: number | null;
  distance_pct?: number | null;
  slope?: string | null;
  signal: string;
}

export interface PriceLevelRow {
  type: string;
  level: number;
  distance_pct?: number | null;
  touches?: number;
  strength?: string;
  confluence?: string[];
}

export interface TechnicalOverview {
  overall_signal: string;
  buy_signals_pct?: number | null;
  rsi_14?: number | null;
  rsi_label: string;
  macd?: number | null;
  macd_label: string;
  stoch_k?: number | null;
  stoch_label: string;
  atr_14?: number | null;
  atr_pct?: number | null;
  bb_pct?: number | null;
  bb_lower?: number | null;
  bb_upper?: number | null;
  bb_squeeze?: number | null;
  moving_averages?: MovingAverageRow[];
  ma_trend?: string;
  ma_stack?: string;
  ext_from_sma50_pct?: number | null;
  ext_from_sma50_atr?: number | null;
  room_to_run_rr?: number | null;
  support_resistance?: PriceLevelRow[];
}

export interface ScoreHistoryPoint {
  date: string;
  composite_score: number;
  price?: number | null;
  signal_tier?: string | null;
}

export interface StockDetailResponse {
  stock: StockSummary;
  chart: ChartSeries;
  performance?: PerformanceMetrics;
  technical_overview?: TechnicalOverview;
  score_history?: ScoreHistoryPoint[];
}

export interface PillarWeights {
  valuation: number;
  growth: number;
  health: number;
  technical: number;
}

export interface SignalThresholds {
  strong_buy: number;
  buy: number;
  hold: number;
}

export interface SettingsModel {
  weights: PillarWeights;
  thresholds: SignalThresholds;
  refresh_interval_minutes: number;
  gemini_api_key?: string;
}

export interface EarningsQuarter {
  quarter: string;
  eps_estimate?: number | null;
  eps_actual?: number | null;
  surprise_pct?: number | null;
}

export interface NewsItem {
  title: string;
  publisher: string;
  link: string;
  published_at?: string | null;
  summary?: string | null;
}

export interface AnalystTargets {
  target_low?: number | null;
  target_mean?: number | null;
  target_median?: number | null;
  target_high?: number | null;
  analyst_count?: number | null;
  recommendation?: string | null;
  upside_pct?: number | null;
}

export interface CompanyOfficer {
  name: string;
  title: string;
}

export interface CompanyProfile {
  company_name?: string | null;
  description?: string | null;
  sector?: string | null;
  industry?: string | null;
  website?: string | null;
  headquarters?: string | null;
  country?: string | null;
  employees?: number | null;
  exchange?: string | null;
  quote_type?: string | null;
  ceo?: string | null;
  officers: CompanyOfficer[];
  gross_margin?: number | null;
  operating_margin?: number | null;
  profit_margin?: number | null;
  roe?: number | null;
  roa?: number | null;
  total_revenue?: number | null;
  free_cashflow?: number | null;
  ev_to_ebitda?: number | null;
  price_to_book?: number | null;
  institutional_pct?: number | null;
}

export interface FinancialPeriodPoint {
  period: string;
  revenue?: number | null;
  net_income?: number | null;
  free_cashflow?: number | null;
}

export interface DividendEvent {
  date: string;
  amount: number;
}

export interface CatalystsResponse {
  symbol: string;
  next_earnings_date?: string | null;
  earnings_history: EarningsQuarter[];
  news: NewsItem[];
  analyst_targets?: AnalystTargets | null;
  company_profile?: CompanyProfile | null;
  financials_annual?: FinancialPeriodPoint[];
  financials_quarterly?: FinancialPeriodPoint[];
  dividend_events?: DividendEvent[];
}

export interface MarketAssetItem {
  symbol: string;
  display_symbol: string;
  name: string;
  category: string;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  perf_1w?: number | null;
  perf_1m?: number | null;
  trend: string;
  sparkline: number[];
}

export interface SentimentIndicator {
  key: string;
  name: string;
  weight: number;
  score: number;
  sentiment: string;
  description: string;
}

export interface SentimentHistoryRow {
  date: string;
  score: number;
  sentiment: string;
  breadth: number;
  highs_lows: number;
  momentum: number;
  volatility: number;
}

export interface MarketSentiment {
  score: number;
  sentiment: string;
  indicators: SentimentIndicator[];
  history: SentimentHistoryRow[];
}

export interface MacroSignalItem {
  key: string;
  name: string;
  value?: number | null;
  display_value: string;
  chg_1m?: string | null;
  status: string;
  tone: string;
  description: string;
  sparkline?: number[];
}

export interface MarketsOverviewResponse {
  indices: MarketAssetItem[];
  europe?: MarketAssetItem[];
  asia?: MarketAssetItem[];
  fx_rates?: MarketAssetItem[];
  crypto: MarketAssetItem[];
  commodities: MarketAssetItem[];
  sectors?: MarketAssetItem[];
  macro_signals?: MacroSignalItem[];
  sentiment: MarketSentiment;
  updated_at: string;
}

export interface MarketChartResponse {
  symbol: string;
  chart: ChartSeries;
  performance?: PerformanceMetrics;
  technical_overview?: TechnicalOverview;
}

export interface HydrationStatus {
  running: boolean;
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  current_symbol?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  missing_count: number;
}

export interface WsjArticle {
  title: string;
  link: string;
  summary?: string | null;
  published_at?: string | null;
  category: string;
  publisher: string;
  tickers: string[];
}

export interface NewsFeedResponse {
  articles: WsjArticle[];
  categories: string[];
  sources?: string[];
  updated_at: string;
}

export interface YouTubeChannel {
  channel_id: string;
  name: string;
  handle?: string | null;
  category: string;
  added_at: string;
}

export interface YouTubeAnalysis {
  video_id: string;
  title: string;
  channel_name?: string | null;
  published_at?: string | null;
  thumbnail_url?: string | null;
  video_url: string;
  stance: string;
  summary: string;
  thesis: string[];
  risks: string[];
  valuation_notes: string[];
  tickers: string[];
  transcript_excerpt?: string | null;
  model_used?: string | null;
  analyzed_at: string;
}

export interface YouTubeVideoItem {
  video_id: string;
  title: string;
  channel_id: string;
  channel_name: string;
  category: string;
  published_at?: string | null;
  thumbnail_url?: string | null;
  video_url: string;
  description?: string | null;
  tickers: string[];
  analysis?: YouTubeAnalysis | null;
}

export interface YouTubeFeedResponse {
  channels: YouTubeChannel[];
  videos: YouTubeVideoItem[];
  updated_at: string;
  has_gemini_key: boolean;
}

export interface MorningBriefResponse {
  headline: string;
  regime: string;
  macro_summary: string;
  key_themes: string[];
  watchlist_highlights: string[];
  risks_to_watch: string[];
  featured_tickers: string[];
  model_used: string;
  generated_at: string;
}

export interface StockMemoResponse {
  symbol: string;
  verdict: string;
  conviction: string;
  executive_summary: string;
  bull_case: string[];
  bear_case: string[];
  catalyst_watch: string[];
  entry_timing: string;
  model_used: string;
  generated_at: string;
}

export interface CopilotMessage {
  role: "user" | "assistant";
  content: string;
  tickers?: string[];
  follow_ups?: string[];
}

export interface CopilotResponse {
  answer: string;
  tickers: string[];
  follow_ups: string[];
  model_used: string;
}

export interface PortfolioHoldingItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  shares: number;
  avg_cost: number;
  notes: string;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  market_value: number;
  cost_basis: number;
  total_pnl: number;
  total_pnl_pct?: number | null;
  day_pnl: number;
  weight_pct: number;
  annual_dividend: number;
  yield_fwd?: number | null;
  beta_24m?: number | null;
  composite_score?: number | null;
  signal_tier?: string | null;
  score_delta_7d?: number | null;
  rsi_14?: number | null;
  next_earnings_date?: string | null;
  ai_verdict?: string | null;
  ai_conviction?: string | null;
  ai_memo_at?: string | null;
  model_bear_target?: number | null;
  model_base_target?: number | null;
  model_bull_target?: number | null;
  model_upside_pct?: number | null;
  model_asymmetry_rr?: number | null;
  cycle_risk_level?: string | null;
  durability_score?: number | null;
  model_updated_at?: string | null;
  updated_at: string;
}

export interface PortfolioSummaryResponse {
  holdings: PortfolioHoldingItem[];
  cash: number;
  equities_value: number;
  total_value: number;
  total_cost: number;
  day_pnl: number;
  day_pnl_pct?: number | null;
  total_pnl: number;
  total_pnl_pct?: number | null;
  annual_dividend: number;
  portfolio_yield?: number | null;
  weighted_score?: number | null;
  weighted_beta?: number | null;
}

export interface PortfolioAiReviewResponse {
  grade: string;
  summary: string;
  risks: string[];
  trim_candidates: string[];
  add_ideas: string[];
  action_tickers: string[];
  model_used: string;
  generated_at: string;
}

export interface NewsDigestResponse {
  tone: string;
  summary: string;
  top_stories: string[];
  catalyst_highlights: string[];
  tickers: string[];
  model_used: string;
  generated_at: string;
}

export interface PeerVerdictItem {
  symbol: string;
  role: string;
  takeaway: string;
}

export interface PeerCompareAiResponse {
  symbols: string[];
  top_pick: string;
  headline: string;
  executive_summary: string;
  peer_verdicts: PeerVerdictItem[];
  key_differentiators: string[];
  risks_and_tradeoffs: string[];
  model_used: string;
  generated_at: string;
}

export interface InsiderTransactionItem {
  symbol: string;
  company_name: string;
  insider_name: string;
  insider_title: string;
  action: "Buy" | "Sell" | "Option / Award" | "Other" | string;
  transaction_code: string;
  transaction_date?: string | null;
  filed_at?: string | null;
  shares?: number | null;
  price?: number | null;
  value?: number | null;
  shares_after?: number | null;
  filing_url?: string | null;
  in_watchlist: boolean;
  is_owned: boolean;
  source: string;
}

export interface InsiderFeedResponse {
  transactions: InsiderTransactionItem[];
  total_filings: number;
  buy_count: number;
  sell_count: number;
  buy_value: number;
  sell_value: number;
  watchlist_matches: number;
  portfolio_matches: number;
  updated_at: string;
}

export type PreBuyStage = "ready" | "pullback" | "researching";

export interface PreBuyItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  stage: PreBuyStage | string;
  target_entry?: number | null;
  stop_loss?: number | null;
  price_target?: number | null;
  planned_amount?: number | null;
  notes: string;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  composite_score?: number | null;
  signal_tier?: string | null;
  score_delta_7d?: number | null;
  rsi_14?: number | null;
  pe_fwd?: number | null;
  peg_fwd?: number | null;
  yield_fwd?: number | null;
  beta_24m?: number | null;
  next_earnings_date?: string | null;
  in_portfolio: boolean;
  pct_to_entry?: number | null;
  in_buy_zone: boolean;
  reward_risk?: number | null;
  est_shares?: number | null;
  earnings_days?: number | null;
  earnings_soon: boolean;
  ai_verdict?: string | null;
  ai_conviction?: string | null;
  ai_memo_at?: string | null;
  model_bear_target?: number | null;
  model_base_target?: number | null;
  model_bull_target?: number | null;
  model_upside_pct?: number | null;
  model_asymmetry_rr?: number | null;
  cycle_risk_level?: string | null;
  durability_score?: number | null;
  model_updated_at?: string | null;
  added_at: string;
  updated_at: string;
}

export interface PreBuySummaryResponse {
  items: PreBuyItem[];
  total_count: number;
  ready_count: number;
  pullback_count: number;
  researching_count: number;
  in_buy_zone_count: number;
  earnings_warning_count: number;
  portfolio_cash: number;
  total_planned_amount: number;
  cash_remaining_after_plan: number;
}

export interface PreBuyPromoteResponse {
  prebuy: PreBuySummaryResponse;
  portfolio: PortfolioSummaryResponse;
}

export interface PreBuyAiRankItem {
  rank: number;
  symbol: string;
  action: "Buy Now" | "Starter Position" | "Wait for Pullback" | "Hold Off / Risk" | string;
  suggested_allocation?: number | null;
  rationale: string;
  risk_flag: string;
}

export interface PreBuyAiRankResponse {
  headline: string;
  summary: string;
  ranked_picks: PreBuyAiRankItem[];
  portfolio_fit_notes: string[];
  cash_plan: string;
  model_used: string;
  generated_at: string;
}

export interface SecFilingItem {
  accession_number: string;
  form: string;
  filing_date: string;
  report_date?: string | null;
  primary_document: string;
  description: string;
  is_earnings_release: boolean;
  filing_url: string;
  index_url: string;
  has_summary: boolean;
}

export interface FilingBriefResponse {
  symbol: string;
  accession_number: string;
  form: string;
  filing_date?: string | null;
  headline: string;
  tone: "Bullish" | "Neutral" | "Cautious" | string;
  executive_summary: string;
  key_metrics: string[];
  guidance_updates: string[];
  segment_highlights: string[];
  risk_flags: string[];
  model_used: string;
  generated_at: string;
}

export interface SecFilingsResponse {
  symbol: string;
  cik?: string | null;
  filings: SecFilingItem[];
  latest_brief?: FilingBriefResponse | null;
  updated_at: string;
}

export interface EarningsCallAnalysisResponse {
  symbol: string;
  quarter_label: string;
  source_type: "transcript" | "youtube" | string;
  source_url?: string | null;
  management_tone: "Confident" | "Constructive" | "Cautious" | "Defensive" | string;
  headline: string;
  executive_summary: string;
  guidance_highlights: string[];
  qa_pushback: string[];
  key_quotes: string[];
  bullish_signals: string[];
  red_flags: string[];
  model_used: string;
  generated_at: string;
}

export interface OfficialYouTubeChannelResponse {
  symbol: string;
  channel_url?: string | null;
  channel_handle?: string | null;
  channel_id?: string | null;
  channel_name?: string | null;
  is_followed: boolean;
  source: string;
  search_url: string;
}

export interface ConsensusTrajectory {
  cur_year_eps?: number | null;
  next_year_eps?: number | null;
  cur_year_eps_growth?: number | null;
  next_year_eps_growth?: number | null;
  cur_year_rev_growth?: number | null;
  next_year_rev_growth?: number | null;
  eps_deceleration_pp?: number | null;
  rev_deceleration_pp?: number | null;
  eps_rev_30d_pct?: number | null;
  eps_rev_90d_pct?: number | null;
  next_year_rev_90d_pct?: number | null;
  up_30d?: number | null;
  down_30d?: number | null;
  analyst_count?: number | null;
  revision_trend: "Upgrading" | "Cutting" | "Stable" | "Unavailable" | string;
}

export interface CycleHistoryPoint {
  year: string;
  revenue?: number | null;
  gross_margin?: number | null;
  operating_margin?: number | null;
  fcf?: number | null;
  fcf_margin?: number | null;
  rev_yoy?: number | null;
}

export interface CycleValuationMetrics {
  source: string;
  years_analyzed: number;
  current_op_margin?: number | null;
  median_op_margin?: number | null;
  op_margin_vs_median_bps?: number | null;
  current_gross_margin?: number | null;
  peak_gross_margin?: number | null;
  gross_margin_off_peak_bps?: number | null;
  forward_pe?: number | null;
  normalized_pe?: number | null;
  cycle_pe_premium_pct?: number | null;
  history: CycleHistoryPoint[];
}

export interface BalanceSheetSignals {
  rev_yoy_trajectory: Array<{ quarter: string; rev_yoy: number }>;
  rev_accel_delta?: number | null;
  inventory_yoy?: number | null;
  receivables_yoy?: number | null;
  latest_rev_yoy?: number | null;
  inv_vs_rev_spread?: number | null;
  rec_vs_rev_spread?: number | null;
  fcf_to_net_income?: number | null;
  capex_to_revenue?: number | null;
}

export interface EcosystemProxyItem {
  symbol: string;
  name: string;
  latest_capex?: number | null;
  capex_yoy?: number | null;
  capex_to_revenue?: number | null;
  fcf_margin?: number | null;
}

export interface EcosystemCapexContext {
  ecosystem_id: string;
  ecosystem_name: string;
  role_description: string;
  signal: string;
  summary: string;
  aggregate_capex?: number | null;
  aggregate_capex_yoy?: number | null;
  avg_capex_intensity?: number | null;
  proxies: EcosystemProxyItem[];
}

export interface DurabilityFlag {
  id: string;
  label: string;
  tone: "rose" | "amber" | string;
  title: string;
}

export interface PriceTargetAnchor {
  id: string;
  name: string;
  implied_price: number;
  weight_pct: number;
  summary: string;
}

export interface PriceTargetModel {
  current_price: number;
  bear_target: number;
  base_target: number;
  bull_target: number;
  upside_to_base_pct: number;
  downside_to_bear_pct: number;
  upside_to_bull_pct: number;
  asymmetry_rr?: number | null;
  wall_street_target?: number | null;
  vs_wall_street_pct?: number | null;
  peer_median_pe: number;
  discount_rate: number;
  confidence: "High" | "Medium" | "Low" | string;
  weighting_regime: "Growth-Led" | "Balanced" | "Mid-Cycle Heavy" | string;
  methodology_summary: string;
  anchors: PriceTargetAnchor[];
}

export interface StockDurabilityResponse {
  symbol: string;
  durability_score: number;
  cycle_risk_level: "Low" | "Moderate" | "Elevated" | "High" | string;
  summary_notes: string[];
  watchout_flags: DurabilityFlag[];
  consensus: ConsensusTrajectory;
  cycle_valuation: CycleValuationMetrics;
  balance_sheet: BalanceSheetSignals;
  ecosystem_capex?: EcosystemCapexContext | null;
  price_target?: PriceTargetModel | null;
  updated_at: string;
}

export interface SecFilingDiffResponse {
  symbol: string;
  form: "10-Q" | "10-K" | string;
  current_filing_date: string;
  prior_filing_date: string;
  current_accession: string;
  prior_accession: string;
  current_url: string;
  prior_url: string;
  headline: string;
  risk_drift: "Escalating" | "Stable" | "Improving" | string;
  executive_summary: string;
  demand_and_backlog_shifts: string[];
  margin_and_pricing_shifts: string[];
  customer_concentration_changes: string[];
  new_risk_factors: string[];
  removed_or_eased_risks: string[];
  model_used: string;
  generated_at: string;
}


