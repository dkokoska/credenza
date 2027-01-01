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
  model_pt_is_custom?: boolean;
  bargain_score?: number | null;
  knife_status?: string | null;
  knife_label?: string | null;
  recommended_tranche_label?: string | null;
  tactical_top_trigger?: string | null;
  tactical_triggers?: string[];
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

export type ChartTime = string | number;

export interface CandlePoint {
  time: ChartTime;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface IndicatorPoint {
  time: ChartTime;
  value: number | null;
}

export interface MacdPoint {
  time: ChartTime;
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
  model_base_target?: number | null;
}

export interface StockDetailResponse {
  stock: StockSummary;
  chart: ChartSeries;
  performance?: PerformanceMetrics;
  technical_overview?: TechnicalOverview;
  score_history?: ScoreHistoryPoint[];
  company_profile?: CompanyProfile | null;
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

export interface ScoringRulesSettings {
  sector_relative_valuation: boolean;
  sector_relative_blend: number;
  pt_alignment_enabled: boolean;
  pt_alignment_max_pts: number;
  macro_tilt_enabled: boolean;
  macro_tilt_max_pts: number;
  falling_knife_guard_enabled: boolean;
  falling_knife_penalty_pts: number;
}

export interface GuardrailSettings {
  max_position_pct: number;
  min_cash_buffer_usd: number;
  min_rr: number;
  endgame_cash_months: number;
  endgame_irmaa_cliff_usd: number;
}

export type PositionSleeve = "core" | "swing" | "turnaround";

export interface InvestorProfileSettings {
  permanent_cash_buffer_usd: number;
  max_sector_weight_pct: number;
  target_beta_min: number;
  target_beta_max: number;
  min_upside_to_base_pct: number;
  min_asymmetry_rr: number;
  max_holdings?: number;
  max_core_weight_pct?: number;
  max_swing_weight_pct?: number;
  min_position_weight_pct?: number;
  cash_buffer_flexible?: boolean;
  entry_pacing_style?: "opportunistic_conviction" | "staggered_earnings_aware" | "defensive_strict" | string;
  no_fly_exclusions?: string[];
  playbook_rules: string[];
}

export interface SettingsModel {
  weights: PillarWeights;
  thresholds: SignalThresholds;
  scoring_rules?: ScoringRulesSettings;
  refresh_interval_minutes: number;
  gemini_api_key?: string;
  guardrails?: GuardrailSettings;
  investor_profile?: InvestorProfileSettings;
}

export interface ScoredStockBrief {
  symbol: string;
  name?: string | null;
  composite_score: number;
  signal_tier: string;
  price?: number | null;
}

export interface CurrentScoringSnapshot {
  preset_label: string;
  weights: PillarWeights;
  thresholds: SignalThresholds;
  scoring_rules?: ScoringRulesSettings;
  refresh_interval_minutes: number;
  total_tracked: number;
  scored_count: number;
  avg_score?: number | null;
  tier_counts: Record<string, number>;
  top_stocks: ScoredStockBrief[];
  last_scored_at?: string | null;
  last_changed_at?: string | null;
}

export interface ScoringChangeHistoryItem {
  id: number;
  changed_at: string;
  preset_label: string;
  weights: PillarWeights;
  thresholds: SignalThresholds;
  scoring_rules?: ScoringRulesSettings;
  refresh_interval_minutes: number;
  summary: string;
  rescored_count: number;
  tier_counts: Record<string, number>;
  avg_score?: number | null;
}

export interface ScoringOverviewResponse {
  current: CurrentScoringSnapshot;
  history: ScoringChangeHistoryItem[];
}

export interface ScoringPreviewRequest {
  weights: PillarWeights;
  thresholds: SignalThresholds;
  scoring_rules: ScoringRulesSettings;
}

export interface ScoringMoverItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  in_portfolio: boolean;
  in_prebuy: boolean;
  old_score: number;
  new_score: number;
  delta: number;
  old_tier: string;
  new_tier: string;
  tier_changed: boolean;
  calibration_delta: number;
}

export interface ScoringCalibrationPreviewResponse {
  total_scored: number;
  avg_score_before?: number | null;
  avg_score_after?: number | null;
  tier_counts_before: Record<string, number>;
  tier_counts_after: Record<string, number>;
  strong_buy_pct_after: number;
  calibration_health_status: "healthy" | "loose" | "tight" | "moderate" | string;
  calibration_health_note: string;
  portfolio_movers: ScoringMoverItem[];
  prebuy_movers: ScoringMoverItem[];
  top_upgrades: ScoringMoverItem[];
  top_downgrades: ScoringMoverItem[];
  top_after: ScoredStockBrief[];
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

export interface MacroIndicatorItem {
  key: string;
  name: string;
  value?: number | null;
  display_value: string;
  delta_label?: string | null;
  status: string;
  tone: "bullish" | "bearish" | "neutral" | string;
  source: string;
  as_of?: string | null;
  sparkline?: number[];
  why_it_matters: string;
  bullish_rule: string;
  bearish_rule: string;
  lead_time: string;
}

export interface MacroPillarItem {
  key: string;
  name: string;
  weight: number;
  score: number;
  tone: "bullish" | "bearish" | "neutral" | string;
  status: string;
  summary: string;
  indicators: MacroIndicatorItem[];
}

export interface MacroPredictionMarketItem {
  source: string;
  title: string;
  category: string;
  probability_pct?: number | null;
  volume_usd?: number | null;
  ticker?: string | null;
  volume_24h_usd?: number | null;
  open_interest_usd?: number | null;
  close_time?: string | null;
  subtitle?: string | null;
}

export interface MacroCftcPositionItem {
  key: string;
  label: string;
  report_date?: string | null;
  open_interest: number;
  lev_net_pct: number;
  am_net_pct: number;
  lev_chg_4w: number;
  am_chg_4w: number;
}

export interface MacroDivergenceItem {
  id: string;
  severity: string;
  title: string;
  detail: string;
  action_hash?: string | null;
  action_label?: string | null;
}

export interface MacroHistoryPoint {
  market_date_et: string;
  captured_at: string;
  composite_score: number;
  quadrant: string;
  drift_target?: string | null;
  regime_label: string;
  liquidity_score?: number | null;
  credit_score?: number | null;
  growth_score?: number | null;
  positioning_score?: number | null;
  cross_asset_score?: number | null;
}

export interface MacroActionPosture {
  quadrant: string;
  regime_label: string;
  tone: string;
  equity_exposure_band: string;
  cash_posture: string;
  entry_rule: string;
  exit_rule: string;
  tranche_modifier: number;
  buy_hurdle_delta_pct: number;
  favored_sectors: string[];
  headwind_sectors: string[];
  historical_examples: string;
  education_summary: string;
}

export interface AlexandriaBudgetStatus {
  configured: boolean;
  usage_date_et: string;
  daily_used: number;
  daily_cap: number;
  daily_remaining: number;
  call_count: number;
  team_remaining_credits?: number | null;
  team_plan_credits?: number | null;
}

export interface CmeFedWatchData {
  data_as_of: string;
  data_as_of_iso: string;
  source_url: string;
  note: string;
  meetings: Array<{
    index: number;
    label: string;
    meeting_date: string;
    selected: boolean;
  }>;
  selected_meeting: {
    meeting_date: string;
    contract: string;
    current_target_range_bps: string;
    mid_price?: number | null;
    prior_volume?: number | null;
    prior_open_interest?: number | null;
    comparison_dates?: Record<string, string>;
    probabilities_pct: {
      ease: number;
      no_change: number;
      hike: number;
    };
    target_rates: Array<{
      range_bps: string;
      current: boolean;
      now_pct?: number | null;
      one_day_pct?: number | null;
      one_week_pct?: number | null;
      one_month_pct?: number | null;
    }>;
  };
  fetched_at?: string;
  cached?: boolean;
  credits_cost?: number;
}

export interface CmeFedWatchResponse {
  ok: boolean;
  error?: string | null;
  cap_reached?: boolean;
  fedwatch: CmeFedWatchData | null;
  cached?: boolean;
  stale?: boolean;
  credits_cost?: number;
  budget: AlexandriaBudgetStatus;
}

export interface EcbFxPairItem {
  pair: string;
  base: string;
  quote: string;
  currency: string;
  inverted: boolean;
  decimals: number;
  yfinance_symbol: string;
  name: string;
  rate: number;
  prev_rate?: number | null;
  chg_1d_pct?: number | null;
  chg_1w_pct?: number | null;
  chg_1m_pct?: number | null;
  sparkline: number[];
  usd_1m_direction: "stronger" | "weakened" | "flat";
}

export interface EcbFxUsdPulse {
  usd_stronger_count: number;
  usd_weaker_count: number;
  total_pairs: number;
  summary: string;
}

export interface EcbFxData {
  as_of_date: string;
  window_start?: string;
  window_days?: number;
  base: string;
  pairs: EcbFxPairItem[];
  usd_rates: Record<string, number>;
  usd_pulse: EcbFxUsdPulse;
  source: string;
  source_url: string;
  fetched_at: string;
  cached?: boolean;
}

export interface EcbFxResponse {
  ok: boolean;
  cached?: boolean;
  stale?: boolean;
  error?: string | null;
  fx: EcbFxData | null;
}

export interface TickerAltDataResponse {
  symbol: string;
  congress: {
    matched: number;
    window: string;
    source_url: string;
    trades: Array<{
      trade_id: string;
      ticker: string;
      politician: string;
      party: string;
      chamber: string;
      transaction: string;
      amount_range: string;
      traded_date: string;
      filed_date: string;
      excess_return_pct?: number | null;
      trade_url: string;
    }>;
    fetched_at?: string;
    cached?: boolean;
    stale?: boolean;
  } | null;
  institutions: {
    holders: Array<{
      fund: string;
      shares?: number | null;
      change_shares?: number | null;
      pct_change?: number | null;
      value_usd?: number | null;
      report_period: string;
      filed_at: string;
      new_position: boolean;
      url: string;
      top_fund_rank?: number | null;
      top_fund_est_return_pct?: number | null;
    }>;
    option_holders?: Array<{
      fund: string;
      option_type: string;
      shares?: number | null;
      change_shares?: number | null;
      pct_change?: number | null;
      report_period: string;
      filed_at: string;
      new_position: boolean;
      url: string;
    }>;
    call_shares?: number;
    put_shares?: number;
    call_put_ratio?: number | null;
    options_sentiment?: "Bullish" | "Bearish" | "Balanced" | string | null;
    fetched_at?: string;
    cached?: boolean;
    stale?: boolean;
  } | null;
  targets: {
    analyst_count: number;
    median_target?: number | null;
    low_target?: number | null;
    high_target?: number | null;
    analysts: Array<{
      analyst_name: string;
      firm: string;
      new_grade: string;
      previous_grade: string;
      price_target?: number | null;
      prior_price_target?: number | null;
      published_date: string;
    }>;
    fetched_at?: string;
    cached?: boolean;
    stale?: boolean;
  } | null;
  benzinga_wiims: {
    items: Array<{
      id: string;
      title: string;
      teaser: string;
      author: string;
      created: string;
      url: string;
    }>;
    fetched_at?: string;
    cached?: boolean;
    stale?: boolean;
  } | null;
  benzinga_ratings: {
    items: Array<{
      id: string;
      date: string;
      analyst: string;
      firm: string;
      action_company: string;
      rating_prior: string;
      rating_current: string;
      pt_prior?: number | null;
      pt_current?: number | null;
      url: string;
    }>;
    fetched_at?: string;
    cached?: boolean;
    stale?: boolean;
  } | null;
  errors: Record<string, string>;
  credits_spent_now: number;
  budget: AlexandriaBudgetStatus;
}

export interface MacroHorizonResponse {
  generated_at: string;
  market_date_et: string;
  composite_score: number;
  tone: "bullish" | "bearish" | "neutral" | string;
  quadrant: string;
  regime_label: string;
  growth_axis: number;
  inflation_axis: number;
  growth_momentum: number;
  inflation_momentum: number;
  drift_target: string;
  drift_label: string;
  pillars: MacroPillarItem[];
  divergences: MacroDivergenceItem[];
  briefcase_geo_pulse?: Record<string, unknown> | null;
  prediction_markets: MacroPredictionMarketItem[];
  cftc_positioning: MacroCftcPositionItem[];
  oecd_cli: Record<string, { period: string; value: number; delta_3m: number; sparkline?: number[] }>;
  fedwatch?: CmeFedWatchData | null;
  fx_ecb?: EcbFxData | null;
  internal_pulse: Record<string, number | null>;
  labor_pulse?: {
    score: number;
    tone: string;
    status: string;
    claims_k?: number | null;
    continued_claims_m?: number | null;
    unemp_pct?: number | null;
    sahm?: number | null;
    temp_help_yoy_pct?: number | null;
    jolts_quits_pct?: number | null;
    jolts_openings_m?: number | null;
    wage_yoy_pct?: number | null;
  } | null;
  action_posture: MacroActionPosture;
  playbooks: MacroActionPosture[];
  history: MacroHistoryPoint[];
}

export interface MacroAiForecastResponse {
  headline: string;
  regime_conviction: string;
  outlook_30_90d: string;
  bull_case: string;
  base_case: string;
  bear_case: string;
  key_triggers_to_watch: string[];
  entry_exit_playbook: string;
  favored_themes: string[];
  market_date_et: string;
  quadrant: string;
  composite_score: number;
  model_used: string;
  generated_at: string;
}

export interface OpeningTapeSignal {
  session: string;
  session_label: string;
  regime: string;
  tone: "bullish" | "bearish" | "neutral" | string;
  headline: string;
  avg_futures_pct?: number | null;
  es_change_pct?: number | null;
  nq_change_pct?: number | null;
  ym_change_pct?: number | null;
  rty_change_pct?: number | null;
  lead_index?: string | null;
  drivers: string[];
  updated_at: string;
}

export interface TacticalSubSignal {
  key: string;
  name: string;
  weight: number;
  score: number;
  tone: "bullish" | "bearish" | "neutral" | string;
  display_value: string;
  status: string;
  detail: string;
}

export interface TacticalHorizonSignal {
  composite_score: number;
  regime: string;
  tone: "bullish" | "bearish" | "neutral" | string;
  horizon_bias: string;
  probability_up_pct: number;
  tranche_guidance: "full_or_add" | "half_tranche" | "starter_third" | string;
  tranche_label: string;
  headline: string;
  action_posture: string;
  sub_signals: TacticalSubSignal[];
  updated_at: string;
}

export interface BargainTriggerBadge {
  key: string;
  label: string;
  tone: "bullish" | "bearish" | "warning" | "neutral" | string;
  detail: string;
}

export interface BargainCandidateItem {
  symbol: string;
  name: string;
  sector?: string | null;
  price: number;
  change_pct?: number | null;
  bargain_score: number;
  knife_status: "stabilized" | "falling_knife" | "pullback_watch" | string;
  knife_label: string;
  recommended_tranche_fraction: number;
  recommended_tranche_label: string;
  composite_score?: number | null;
  valuation_score?: number | null;
  health_score?: number | null;
  durability_score?: number | null;
  rsi_14?: number | null;
  pct_vs_sma20?: number | null;
  pct_vs_sma50?: number | null;
  pct_vs_sma200?: number | null;
  drawdown_52w?: number | null;
  clv?: number | null;
  rel_volume?: number | null;
  model_upside_pct?: number | null;
  model_asymmetry_rr?: number | null;
  earnings_days?: number | null;
  is_owned: boolean;
  in_prebuy: boolean;
  in_watchlist: boolean;
  prebuy_target_entry?: number | null;
  triggers: BargainTriggerBadge[];
  summary: string;
}

export interface SymbolEntryGuard {
  symbol: string;
  price?: number | null;
  knife_status: string;
  knife_label: string;
  should_warn_full_size: boolean;
  recommended_tranche_fraction: number;
  recommended_tranche_label: string;
  tactical_regime: string;
  tactical_score: number;
  rsi_14?: number | null;
  pct_vs_sma20?: number | null;
  pct_vs_sma50?: number | null;
  pct_vs_sma200?: number | null;
  clv?: number | null;
  earnings_days?: number | null;
  guard_headline: string;
  guard_reasons: string[];
  bargain_score?: number;
  triggers?: BargainTriggerBadge[];
  summary?: string;
}

export interface TacticalSignalsResponse {
  tactical_outlook: TacticalHorizonSignal;
  bargains: BargainCandidateItem[];
  summary: Record<string, number>;
  symbol_guard?: SymbolEntryGuard | null;
  updated_at: string;
}

export interface MarketsOverviewResponse {
  futures?: MarketAssetItem[];
  indices: MarketAssetItem[];
  europe?: MarketAssetItem[];
  asia?: MarketAssetItem[];
  fx_rates?: MarketAssetItem[];
  crypto: MarketAssetItem[];
  commodities: MarketAssetItem[];
  sectors?: MarketAssetItem[];
  macro_signals?: MacroSignalItem[];
  sentiment: MarketSentiment;
  opening_tape?: OpeningTapeSignal | null;
  tactical_outlook?: TacticalHorizonSignal | null;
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

export interface ValuationUpgradeStatus {
  running: boolean;
  total: number;
  completed: number;
  succeeded: number;
  failed: number;
  current_symbol?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  cancelled: boolean;
  remaining_baseline_count: number;
  stale_cycle_count: number;
}

export interface WsjArticle {
  title: string;
  link: string;
  summary?: string | null;
  published_at?: string | null;
  category: string;
  publisher: string;
  tickers: string[];
  relevance_tier?: "direct" | "sector" | "macro" | string | null;
  relevance_score?: number | null;
  relevance_reason?: string | null;
  matched_sectors?: string[];
  date_unknown?: boolean;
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

export interface BriefActionCall {
  action: string;
  symbol?: string | null;
  rationale: string;
}

export interface BriefSnapshot {
  captured_at?: string;
  session_label?: string;
  spx_chg_pct?: number | null;
  ixic_chg_pct?: number | null;
  vix_price?: number | null;
  us10y_price?: number | null;
  sentiment_score?: number | null;
  tactical_score?: number | null;
  tactical_regime?: string | null;
  portfolio_day_pnl?: number | null;
  portfolio_day_pnl_pct?: number | null;
  cash_pct?: number | null;
  in_buy_zone_count?: number | null;
}

export interface BriefIntradayUpdate {
  id: string;
  session_label: string;
  generated_at: string;
  headline: string;
  regime: string;
  regime_shifted: boolean;
  previous_regime?: string | null;
  what_changed: string[];
  action_calls: BriefActionCall[];
  featured_tickers: string[];
  snapshot?: BriefSnapshot | null;
  deltas_vs_baseline?: Record<string, number | null> | null;
  model_used: string;
}

export interface MorningBriefResponse {
  headline: string;
  regime: string;
  macro_summary: string;
  key_themes: string[];
  watchlist_highlights: string[];
  risks_to_watch: string[];
  featured_tickers: string[];
  bargain_highlights?: string[];
  model_used: string;
  generated_at: string;
  market_date_et?: string | null;
  session_label?: string | null;
  action_calls?: BriefActionCall[];
  portfolio_pulse?: string | null;
  baseline_snapshot?: BriefSnapshot | null;
  updates?: BriefIntradayUpdate[];
  current_headline?: string | null;
  current_regime?: string | null;
  last_updated_at?: string | null;
}

export type MemoLens = "balanced" | "core_compounder" | "tactical_swing" | "event_catalyst" | "committee";

export interface SignalConflictPillar {
  pillar: string;
  stance: "bullish" | "bearish" | "neutral" | string;
  detail: string;
}

export interface SignalConflictItem {
  pair: string;
  severity: "high" | "medium" | string;
  summary: string;
}

export interface StockSignalConflictsResponse {
  symbol: string;
  alignment: "Aligned" | "Mixed" | "Conflicted" | string;
  agreement_score: number;
  bullish_count: number;
  bearish_count: number;
  neutral_count: number;
  pillars: SignalConflictPillar[];
  conflicts: SignalConflictItem[];
}

export interface StockMemoResponse {
  symbol: string;
  verdict: string;
  conviction: string;
  lens?: MemoLens | string;
  executive_summary: string;
  bull_case: string[];
  bear_case: string[];
  catalyst_watch: string[];
  entry_timing: string;
  conflict_reconciliation?: string;
  signal_conflicts?: StockSignalConflictsResponse | null;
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

export interface PortfolioSectorWeight {
  sector: string;
  value: number;
  weight_pct: number;
  count: number;
}

export interface StockAlertItem {
  id: string;
  symbol: string;
  category: string;
  severity: "critical" | "warning" | "opportunity" | string;
  title: string;
  detail: string;
  metric_label?: string | null;
  action_tab: string;
}

export interface StockAlertsResponse {
  alerts: StockAlertItem[];
  critical_count: number;
  warning_count: number;
  opportunity_count: number;
  total_count: number;
  updated_at: string;
}

export interface PortfolioTransactionItem {
  id: number;
  symbol?: string | null;
  action: string;
  shares_delta: number;
  price?: number | null;
  cash_delta: number;
  realized_pnl?: number | null;
  notes: string;
  exit_tag?: string;
  created_at: string;
}

export interface ClosedTradeItem {
  tx_id: number;
  symbol: string;
  name?: string | null;
  sector?: string | null;
  action: string;
  closed_at: string;
  shares_sold: number;
  entry_price?: number | null;
  exit_price?: number | null;
  cost_basis?: number | null;
  proceeds?: number | null;
  realized_pnl?: number | null;
  realized_return_pct?: number | null;
  days_held?: number | null;
  still_held: boolean;
  current_price?: number | null;
  since_sold_pct?: number | null;
  since_sold_dollar_impact?: number | null;
  exit_verdict?: "Good Exit" | "Left on Table" | "Flat Since Exit" | string | null;
  reentry_badge?: "At Model Bear" | "Pullback Re-Entry" | "Oversold Watch" | string | null;
  composite_score?: number | null;
  model_base_target?: number | null;
  model_bear_target?: number | null;
  exit_tag: string;
  notes: string;
}

export interface ClosedTradeTagSummary {
  tag: string;
  count: number;
  winners: number;
  losers: number;
  win_rate_pct?: number | null;
  total_realized_pnl: number;
  avg_since_sold_pct?: number | null;
}

export interface ClosedTradesScorecardResponse {
  timeframe: string;
  trade_count: number;
  winners_count: number;
  losers_count: number;
  breakeven_count: number;
  win_rate_pct?: number | null;
  total_realized_pnl: number;
  gross_wins: number;
  gross_losses: number;
  profit_factor?: number | null;
  avg_winner_pct?: number | null;
  avg_loser_pct?: number | null;
  avg_days_held?: number | null;
  good_exits_count: number;
  left_on_table_count: number;
  net_exit_timing_dollars: number;
  reentry_count: number;
  by_exit_tag: ClosedTradeTagSummary[];
  trades: ClosedTradeItem[];
}

export interface PortfolioDividendEvent {
  symbol: string;
  name?: string | null;
  shares: number;
  ex_div_date?: string | null;
  payout_date?: string | null;
  div_frequency?: string | null;
  div_rate_fwd?: number | null;
  yield_fwd?: number | null;
  annual_dividend: number;
  est_next_payout: number;
  days_until_ex?: number | null;
}

export interface PortfolioHistoryPoint {
  date: string;
  total_value: number;
  equities_value: number;
  cash: number;
  portfolio_return_pct: number;
  spy_return_pct?: number | null;
  source: string;
}

export interface PortfolioHistoryResponse {
  period: string;
  mode: string;
  points: PortfolioHistoryPoint[];
  portfolio_return_pct?: number | null;
  spy_return_pct?: number | null;
  alpha_vs_spy_pct?: number | null;
  max_drawdown_pct?: number | null;
  twr_pct?: number | null;
  mwr_irr_pct?: number | null;
  net_external_cash_flow?: number | null;
  snapshot_count: number;
  updated_at: string;
}

export interface PortfolioXrayResponse {
  total_value: number;
  etfs_analyzed: Array<{
    symbol: string;
    name: string;
    portfolio_weight_pct: number;
    value_usd: number;
    lookthrough_coverage_pct: number;
    top_holdings_count: number;
  }>;
  combined_top_stocks: Array<{
    symbol: string;
    name: string;
    sector: string;
    direct_pct: number;
    etf_indirect_pct: number;
    total_pct: number;
    total_usd: number;
    sources: string[];
  }>;
  combined_sectors: Array<{
    sector: string;
    direct_pct: number;
    etf_indirect_pct: number;
    total_pct: number;
  }>;
  overlap_warnings: Array<{ symbol: string; severity: string; message: string }>;
}

export interface PortfolioCorrelationPair {
  symbol_a: string;
  symbol_b: string;
  correlation: number;
}

export interface PortfolioCorrelationResponse {
  symbols: string[];
  matrix: (number | null)[][];
  pairs: PortfolioCorrelationPair[];
  high_overlap_pairs: PortfolioCorrelationPair[];
  lookback_days: number;
  updated_at: string;
}

export interface PortfolioHoldingItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  shares: number;
  avg_cost: number;
  stop_loss?: number | null;
  price_target?: number | null;
  target_weight_pct?: number | null;
  sleeve?: PositionSleeve | string;
  weight_drift_pct?: number | null;
  rebalance_delta_usd?: number | null;
  stop_distance_pct?: number | null;
  target_distance_pct?: number | null;
  risk_flags?: string[];
  no_fly_matches?: string[];
  notes: string;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  change_1w_pct?: number | null;
  sparkline_1w?: number[];
  market_value: number;
  cost_basis: number;
  total_pnl: number;
  total_pnl_pct?: number | null;
  day_pnl: number;
  day_pnl_pct?: number | null;
  intraday_basis?: boolean;
  weight_pct: number;
  annual_dividend: number;
  yield_fwd?: number | null;
  ex_div_date?: string | null;
  payout_date?: string | null;
  div_frequency?: string | null;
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
  model_pt_is_custom?: boolean;
  model_pt_summary?: string | null;
  meets_buy_hurdle?: boolean | null;
  hurdle_note?: string | null;
  macro_sector_stance?: "tailwind" | "headwind" | "neutral" | string | null;
  market_state?: string | null;
  ext_session?: "pre" | "post" | string | null;
  ext_price?: number | null;
  ext_change?: number | null;
  ext_change_pct?: number | null;
  ext_pnl?: number | null;
  bargain_score?: number | null;
  knife_status?: string | null;
  knife_label?: string | null;
  recommended_tranche_label?: string | null;
  tactical_top_trigger?: string | null;
  tactical_triggers?: string[];
  updated_at: string;
}

export interface PortfolioMacroAlignment {
  quadrant: string;
  composite_score?: number | null;
  regime_label?: string | null;
  drift_label?: string | null;
  equity_exposure_band: string;
  cash_posture?: string | null;
  tranche_modifier?: number | null;
  buy_hurdle_delta_pct?: number | null;
  target_min_pct: number;
  target_max_pct: number;
  invested_pct: number;
  cash_weight_pct: number;
  exposure_status: "above_band" | "below_band" | "in_band" | string;
  tailwind_weight_pct: number;
  headwind_weight_pct: number;
  neutral_weight_pct: number;
  tailwind_count: number;
  headwind_count: number;
  neutral_count: number;
}

export interface PortfolioSummaryResponse {
  holdings: PortfolioHoldingItem[];
  cash: number;
  cash_apy_pct?: number;
  annual_cash_interest?: number;
  total_annual_income?: number;
  equities_value: number;
  total_value: number;
  total_cost: number;
  day_pnl: number;
  day_pnl_pct?: number | null;
  equities_day_pnl_pct?: number | null;
  total_pnl: number;
  total_pnl_pct?: number | null;
  realized_pnl_total?: number;
  total_return_with_realized?: number;
  annual_dividend: number;
  portfolio_yield?: number | null;
  weighted_score?: number | null;
  weighted_beta?: number | null;
  sector_weights?: PortfolioSectorWeight[];
  concentration_hhi?: number;
  max_position_weight_pct?: number;
  bear_case_value?: number;
  bear_case_drawdown_pct?: number | null;
  base_case_value?: number;
  base_case_upside_pct?: number | null;
  stress_spy_down_15_pnl?: number;
  upcoming_dividends?: PortfolioDividendEvent[];
  recent_transactions?: PortfolioTransactionItem[];
  extended_session?: "pre" | "post" | string | null;
  extended_pnl?: number | null;
  extended_pnl_pct?: number | null;
  extended_quote_count?: number;
  extended_updated_at?: string | null;
  quote_date?: string | null;
  market_state?: string | null;
  prepre_rollover?: boolean;
  day_pnl_label?: string;
  permanent_cash_buffer_usd?: number;
  deployable_cash_usd?: number;
  max_sector_weight_pct?: number;
  sector_cap_breaches?: string[];
  target_beta_min?: number;
  target_beta_max?: number;
  beta_band_status?: "below" | "in_band" | "above" | string | null;
  max_holdings?: number;
  holdings_cap_status?: "ok" | "near_cap" | "at_or_over_cap" | string | null;
  max_core_weight_pct?: number;
  max_swing_weight_pct?: number;
  min_position_weight_pct?: number;
  cash_buffer_flexible?: boolean;
  position_cap_breaches?: string[];
  sub_floor_positions?: string[];
  no_fly_breaches?: string[];
  macro_alignment?: PortfolioMacroAlignment | null;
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

export interface PortfolioCsvImportResponse {
  imported_count: number;
  skipped_count: number;
  warnings: string[];
  summary: PortfolioSummaryResponse;
}

export interface LocalTickerSignal {
  symbol: string;
  stance: string;
  catalyst: string;
  risk_flag: string;
  summary: string;
}

export interface LocalWatchlistDigestResponse {
  headline: string;
  ticker_signals: LocalTickerSignal[];
  top_action_items: string[];
  tickers_scanned: number;
  model_used: string;
  generated_at: string;
  cached?: boolean;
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
  sleeve?: PositionSleeve | string;
  target_entry?: number | null;
  stop_loss?: number | null;
  price_target?: number | null;
  planned_amount?: number | null;
  notes: string;
  tranches_filled?: number;
  initial_planned_amount?: number | null;
  price?: number | null;
  change?: number | null;
  change_pct?: number | null;
  change_1w_pct?: number | null;
  sparkline_1w?: number[];
  sma_20?: number | null;
  sma_50?: number | null;
  sma_200?: number | null;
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
  near_buy_zone?: boolean;
  reward_risk?: number | null;
  est_shares?: number | null;
  earnings_days?: number | null;
  earnings_soon: boolean;
  days_staged?: number;
  is_stale?: boolean;
  stale_reason?: string | null;
  knife_status?: string | null;
  knife_label?: string | null;
  bargain_score?: number | null;
  recommended_tranche_fraction?: number | null;
  recommended_tranche_label?: string | null;
  should_warn_full_size?: boolean;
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
  model_pt_is_custom?: boolean;
  model_pt_summary?: string | null;
  meets_buy_hurdle?: boolean | null;
  hurdle_note?: string | null;
  no_fly_matches?: string[];
  market_state?: string | null;
  ext_session?: "pre" | "post" | string | null;
  ext_price?: number | null;
  ext_change?: number | null;
  ext_change_pct?: number | null;
  ext_in_buy_zone?: boolean;
  ext_near_buy_zone?: boolean;
  ext_pct_to_entry?: number | null;
  macro_sector_stance?: "tailwind" | "headwind" | "neutral" | string | null;
  added_at: string;
  updated_at: string;
}

export interface PreBuyDiscoveryCandidate {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  price?: number | null;
  change_pct?: number | null;
  composite_score?: number | null;
  signal_tier?: string | null;
  bargain_score: number;
  knife_status: string;
  knife_label: string;
  recommended_tranche_label?: string | null;
  model_upside_pct?: number | null;
  model_asymmetry_rr?: number | null;
  headline_reason: string;
}

export interface PreBuySummaryResponse {
  items: PreBuyItem[];
  total_count: number;
  ready_count: number;
  pullback_count: number;
  researching_count: number;
  in_buy_zone_count: number;
  near_buy_zone_count?: number;
  stale_count?: number;
  earnings_warning_count: number;
  portfolio_cash: number;
  permanent_cash_buffer_usd?: number;
  deployable_cash_usd?: number;
  min_upside_to_base_pct?: number;
  min_asymmetry_rr?: number;
  total_planned_amount: number;
  cash_remaining_after_plan: number;
  extended_session?: "pre" | "post" | string | null;
  extended_in_buy_zone_count?: number;
  extended_near_buy_zone_count?: number;
  extended_updated_at?: string | null;
  tactical_regime?: string | null;
  tactical_score?: number | null;
  macro_regime?: string | null;
  macro_quadrant?: string | null;
  macro_score?: number | null;
  macro_entry_posture?: string | null;
  no_fly_count?: number;
  holdings_count?: number;
  max_holdings?: number;
  holdings_cap_status?: "ok" | "near_cap" | "at_or_over_cap" | string;
  max_core_weight_pct?: number;
  max_swing_weight_pct?: number;
  min_position_weight_pct?: number;
  max_sector_weight_pct?: number;
  cash_buffer_flexible?: boolean;
  discovery_candidates?: PreBuyDiscoveryCandidate[];
}

export interface SwapFundingLegInput {
  symbol: string;
  mode: "full_exit" | "trim";
  shares?: number | null;
  trim_usd?: number | null;
  price?: number | null;
}

export interface PortfolioSwapSimulateRequest {
  buy_symbol: string;
  buy_amount_usd?: number | null;
  buy_shares?: number | null;
  buy_price?: number | null;
  buy_sleeve?: PositionSleeve | string;
  funding_legs: SwapFundingLegInput[];
}

export interface SwapWarningItem {
  code: string;
  severity: "critical" | "warning" | "info" | string;
  title: string;
  detail: string;
}

export interface SwapSuggestedCandidate {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  sleeve: PositionSleeve | string;
  shares: number;
  price: number;
  market_value: number;
  weight_pct: number;
  cap_pct: number;
  composite_score?: number | null;
  model_upside_pct?: number | null;
  macro_sector_stance?: string | null;
  no_fly_matches: string[];
  recommended_mode: "full_exit" | "trim";
  recommended_trim_shares?: number | null;
  recommended_trim_usd?: number | null;
  reason: string;
}

export interface SwapFundingLegPreview {
  symbol: string;
  mode: string;
  held_shares: number;
  sell_shares: number;
  remaining_shares: number;
  price: number;
  proceeds_usd: number;
  realized_pnl_usd: number;
  weight_before_pct: number;
  weight_after_pct: number;
  sector: string;
}

export interface PortfolioSwapSimulateResponse {
  buy_symbol: string;
  buy_name?: string | null;
  buy_sector?: string | null;
  buy_sleeve: string;
  buy_price: number;
  buy_shares: number;
  buy_cost_usd: number;
  buy_already_held: boolean;
  buy_composite_score?: number | null;
  buy_model_upside_pct?: number | null;
  buy_macro_sector_stance?: string | null;
  buy_no_fly_matches: string[];
  funding_legs: SwapFundingLegPreview[];
  total_proceeds_usd: number;
  net_cash_delta_usd: number;
  estimated_realized_pnl_usd: number;
  holdings_count_before: number;
  holdings_count_after: number;
  max_holdings: number;
  cash_before: number;
  cash_after: number;
  cash_buffer_usd: number;
  cash_buffer_flexible: boolean;
  deployable_cash_before: number;
  deployable_cash_after: number;
  buy_weight_before_pct: number;
  buy_weight_after_pct: number;
  buy_cap_pct: number;
  min_position_weight_pct: number;
  buy_sector_weight_before_pct: number;
  buy_sector_weight_after_pct: number;
  max_sector_weight_pct: number;
  weighted_beta_before?: number | null;
  weighted_beta_after?: number | null;
  target_beta_min: number;
  target_beta_max: number;
  weighted_score_before?: number | null;
  weighted_score_after?: number | null;
  tailwind_weight_before_pct: number;
  tailwind_weight_after_pct: number;
  headwind_weight_before_pct: number;
  headwind_weight_after_pct: number;
  warnings: SwapWarningItem[];
  suggested_full_exits: SwapSuggestedCandidate[];
  suggested_trims: SwapSuggestedCandidate[];
}

export interface PortfolioSwapExecuteRequest {
  buy_symbol: string;
  buy_shares: number;
  buy_price: number;
  buy_sleeve?: PositionSleeve | string;
  stop_loss?: number | null;
  price_target?: number | null;
  notes?: string;
  adjust_cash?: boolean;
  remove_from_prebuy?: boolean;
  funding_legs: SwapFundingLegInput[];
}

export interface PortfolioSwapExecuteResponse {
  portfolio: PortfolioSummaryResponse;
  prebuy: PreBuySummaryResponse;
  summary: string;
  sold_symbols: string[];
  trimmed_symbols: string[];
  buy_symbol: string;
  net_cash_delta_usd: number;
  realized_pnl_usd: number;
}

export interface PreBuyPromoteOutcome {
  symbol: string;
  stage: string;
  staged_target_entry?: number | null;
  exec_price: number;
  current_price?: number | null;
  shares: number;
  deployed_amount: number;
  tranche_num: number;
  kept_in_prebuy: boolean;
  slippage_pct?: number | null;
  return_pct?: number | null;
  promoted_at: string;
}

export interface PreBuyScorecardResponse {
  total_promotions: number;
  win_rate_pct?: number | null;
  avg_return_pct?: number | null;
  avg_slippage_pct?: number | null;
  best_symbol?: string | null;
  outcomes: PreBuyPromoteOutcome[];
}

export interface SignalBacktestRow {
  id: number;
  source: string;
  symbol: string;
  signal_date: string;
  action: string;
  direction: "long" | "short" | "neutral" | string;
  conviction: string;
  lens: string;
  entry_price?: number | null;
  stop_loss?: number | null;
  target_price?: number | null;
  rationale: string;
  ret_5d_pct?: number | null;
  ret_14d_pct?: number | null;
  ret_30d_pct?: number | null;
  alpha_5d_pct?: number | null;
  alpha_14d_pct?: number | null;
  alpha_30d_pct?: number | null;
  latest_return_pct?: number | null;
  days_elapsed: number;
  path_outcome: "target_hit" | "stop_hit" | "expired" | "open" | string;
  exit_price?: number | null;
  exit_date?: string | null;
  path_return_pct?: number | null;
}

export interface SignalBacktestAttribution {
  label: string;
  count: number;
  directional_count: number;
  evaluated_14d: number;
  win_rate_14d_pct?: number | null;
  avg_return_14d_pct?: number | null;
  avg_alpha_14d_pct?: number | null;
  target_hits: number;
  stop_hits: number;
}

export interface SignalBacktestResponse {
  generated_at: string;
  total_signals: number;
  directional_signals: number;
  evaluated_14d: number;
  resolved_paths: number;
  win_rate_5d_pct?: number | null;
  win_rate_14d_pct?: number | null;
  win_rate_30d_pct?: number | null;
  avg_return_14d_pct?: number | null;
  avg_alpha_14d_pct?: number | null;
  target_hit_rate_pct?: number | null;
  stop_hit_rate_pct?: number | null;
  profit_factor?: number | null;
  max_win_streak: number;
  max_loss_streak: number;
  by_source: SignalBacktestAttribution[];
  by_verdict: SignalBacktestAttribution[];
  signals: SignalBacktestRow[];
}

export interface PreBuyTradeImpactResponse {
  symbol: string;
  sector?: string | null;
  trade_amount: number;
  current_portfolio_value: number;
  current_cash: number;
  projected_cash: number;
  projected_cash_pct: number;
  current_sector_weight_pct: number;
  projected_sector_weight_pct: number;
  projected_position_weight_pct: number;
  same_sector_holdings: string[];
  current_beta?: number | null;
  projected_beta?: number | null;
  top_correlated_symbol?: string | null;
  top_correlation?: number | null;
  warnings: string[];
}

export interface PreBuyPromoteResponse {
  prebuy: PreBuySummaryResponse;
  portfolio: PortfolioSummaryResponse;
}

export interface PreBuyAiRankItem {
  rank: number;
  symbol: string;
  action: "Buy Now" | "Add to Position" | "Starter Position" | "Wait for Pullback" | "Hold Off / Risk" | string;
  suggested_allocation?: number | null;
  rationale: string;
  risk_flag: string;
  source?: "prebuy" | "portfolio" | "both" | string;
  in_portfolio?: boolean;
  in_prebuy?: boolean;
  current_weight_pct?: number | null;
  prev_rank?: number | null;
  prev_action?: string | null;
  rank_delta?: number | null;
  is_new_pick?: boolean;
  action_changed?: boolean;
}

export interface PreBuyAiRankResponse {
  headline: string;
  summary: string;
  ranked_picks: PreBuyAiRankItem[];
  portfolio_fit_notes: string[];
  cash_plan: string;
  model_used: string;
  generated_at: string;
  include_portfolio?: boolean;
  previous_generated_at?: string | null;
  brief_regime?: string | null;
  tactical_regime?: string | null;
  tactical_score?: number | null;
}

export interface RiskXRayAsset {
  symbol: string;
  name: string;
  weight_pct: number;
  annualized_vol_pct: number;
  risk_contribution_pct: number;
  risk_share_pct: number;
  is_hedge: boolean;
}

export interface DrawdownEpisode {
  peak_date: string;
  trough_date: string;
  recovery_date?: string | null;
  drawdown_pct: number;
  duration_days: number;
}

export interface PortfolioRiskXRayResponse {
  period: string;
  sample_days: number;
  annualized_vol_pct?: number | null;
  var_95_daily_pct?: number | null;
  cvar_95_daily_pct?: number | null;
  sharpe_ratio?: number | null;
  max_drawdown_pct?: number | null;
  assets: RiskXRayAsset[];
  drawdown_episodes: DrawdownEpisode[];
  risk_warnings: string[];
  updated_at: string;
}

export interface BrinsonSectorRow {
  sector: string;
  etf: string;
  portfolio_weight_pct: number;
  benchmark_weight_pct: number;
  portfolio_return_pct: number;
  benchmark_return_pct: number;
  allocation_pct: number;
  selection_pct: number;
  interaction_pct: number;
  total_effect_pct: number;
}

export interface PortfolioBrinsonResponse {
  period: string;
  portfolio_return_pct: number;
  benchmark_return_pct: number;
  active_return_pct: number;
  total_allocation_pct: number;
  total_selection_pct: number;
  total_interaction_pct: number;
  sectors: BrinsonSectorRow[];
  updated_at: string;
}

export interface RebalanceRow {
  symbol: string;
  name: string;
  price: number;
  market_value: number;
  current_weight_pct: number;
  target_weight_pct: number;
  drift_pct: number;
  target_value: number;
  delta_dollars: number;
  delta_shares: number;
  action: "Buy" | "Trim" | "Hold" | string;
}

export interface RebalancePreviewResponse {
  total_value: number;
  current_cash: number;
  target_weight_sum_pct: number;
  total_buys_usd: number;
  total_trims_usd: number;
  projected_cash_usd: number;
  projected_cash_pct: number;
  cash_sufficient: boolean;
  rows: RebalanceRow[];
}

export interface RebalanceApplyResponse {
  preview: RebalancePreviewResponse;
  saved_count: number;
  staged_count: number;
}

export interface ShadowAccountTrade {
  symbol: string;
  action: string;
  closed_at: string;
  shares: number;
  entry_price: number;
  actual_exit_price: number;
  actual_pnl: number;
  twin_stop: number;
  twin_target: number;
  twin_exit_price: number;
  twin_exit_date?: string | null;
  twin_exit_reason: string;
  twin_pnl: number;
  behavioral_delta: number;
  leak_category: string;
}

export interface ShadowAccountResponse {
  timeframe: string;
  trade_count: number;
  actual_total_pnl: number;
  twin_total_pnl: number;
  net_behavioral_delta: number;
  cut_winners_early_usd: number;
  held_past_stop_usd: number;
  actual_win_rate_pct?: number | null;
  twin_win_rate_pct?: number | null;
  trades: ShadowAccountTrade[];
}

export interface ThesisCheckpoint {
  id: number;
  symbol: string;
  horizon: string;
  review_date: string;
  price_at_review?: number | null;
  return_since_entry_pct?: number | null;
  verdict: string;
  notes: string;
  created_at: string;
}

export interface InvestmentThesisResponse {
  symbol: string;
  has_thesis: boolean;
  is_held: boolean;
  is_skeleton: boolean;
  entry_price?: number | null;
  current_price?: number | null;
  return_since_entry_pct?: number | null;
  opened_at: string;
  thesis_summary: string;
  assumptions: string[];
  invalidation_rule: string;
  status: "active" | "watch" | "broken" | string;
  last_reviewed_at?: string | null;
  updated_at?: string | null;
  days_open: number;
  days_since_review?: number | null;
  review_due: boolean;
  next_due_checkpoint?: string | null;
  checkpoints: ThesisCheckpoint[];
}

export interface HoldingThesisStatus {
  symbol: string;
  has_thesis: boolean;
  is_skeleton: boolean;
  status: string;
  review_due: boolean;
  next_due_checkpoint?: string | null;
  days_open: number;
  checkpoints_count: number;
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

export interface SecQuarterlyFilingFeedItem {
  symbol: string;
  company_name: string;
  cik?: string | null;
  accession_number: string;
  form: string;
  form_group: string;
  filing_date: string;
  filed_at?: string | null;
  report_date?: string | null;
  primary_document: string;
  description: string;
  filing_url: string;
  index_url: string;
  source: string;
  is_owned: boolean;
  in_prebuy: boolean;
  in_watchlist: boolean;
  has_summary: boolean;
  summary_tone?: string | null;
  summary_headline?: string | null;
  has_diff: boolean;
  risk_drift?: string | null;
}

export interface SecQuarterlyFilingsFeedResponse {
  filings: SecQuarterlyFilingFeedItem[];
  total_filings: number;
  count_10q: number;
  count_10k: number;
  portfolio_matches: number;
  prebuy_matches: number;
  watchlist_matches: number;
  analyzed_count: number;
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

export interface EarningsCallSearchResult {
  video_id: string;
  title: string;
  channel_name: string;
  published_text: string;
  duration_text: string;
  duration_seconds?: number | null;
  view_count_text: string;
  thumbnail_url: string;
  video_url: string;
  inferred_quarter?: string | null;
  is_likely_call: boolean;
  match_score: number;
}

export interface EarningsCallSearchResponse {
  symbol: string;
  query: string;
  search_url: string;
  results: EarningsCallSearchResult[];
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

export interface PriceTargetHistoryPoint {
  date: string;
  price?: number | null;
  bear_target?: number | null;
  base_target?: number | null;
  bull_target?: number | null;
  weighting_regime?: string | null;
  confidence?: string | null;
  discount_rate?: number | null;
  signal_alignment?: string | null;
}

export interface PriceTargetEvidenceItem {
  id: string;
  source: string;
  sentiment: "positive" | "negative" | string;
  delta_usd: number;
  lever_summary: string;
  detail: string;
  age_days?: number | null;
  decay?: number;
}

export interface PriceTargetReverseDcf {
  implied_5y_growth_pct?: number | null;
  implied_exit_multiple?: number | null;
  assumed_exit_multiple?: number | null;
  consensus_5y_growth_pct?: number | null;
  metric_label?: string;
  exit_unit?: string;
  market_bar_label: "Underpriced Bar" | "Fair Bar" | "Rich Bar" | "Optionality Bet" | string;
  summary: string;
}

export interface PriceTargetCrossChecks {
  peer_implied_pt?: number | null;
  peer_median_pe?: number | null;
  peer_group_scope?: string;
  wall_street_target?: number | null;
  wall_street_low?: number | null;
  wall_street_high?: number | null;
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
  wall_street_low?: number | null;
  wall_street_high?: number | null;
  ws_dispersion_pct?: number | null;
  peer_median_pe: number;
  peer_median_pcf?: number | null;
  peer_group_scope?: string;
  discount_rate: number;
  risk_free_rate?: number | null;
  macro_rate_source?: string | null;
  volatility_band_scale?: number | null;
  technical_bear_note?: string | null;
  signal_alignment?: "Supportive" | "Mixed" | "Cautious" | "Neutral" | string;
  conviction_score?: number;
  signal_notes?: string[];
  confidence: "High" | "Medium" | "Low" | string;
  weighting_regime: "Growth-Led" | "Balanced" | "Mid-Cycle Heavy" | string;
  methodology_summary: string;
  anchors: PriceTargetAnchor[];
  is_custom?: boolean;
  algo_base_target?: number | null;
  custom_updated_at?: string | null;
  custom_note?: string | null;
  override_group?: string | null;
  accounting_lens?: string | null;
  moat_score?: number | null;
  pure_quant_target?: number | null;
  evidence_delta_usd?: number | null;
  evidence_delta_pct?: number | null;
  evidence_adjustments?: PriceTargetEvidenceItem[];
  reverse_dcf?: PriceTargetReverseDcf | null;
  cross_checks?: PriceTargetCrossChecks | null;
  valuation_regime_flag?: string | null;
  peak_cycle_haircut_applied?: boolean | null;
  cyclical_adjustment_note?: string | null;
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
  target_history?: PriceTargetHistoryPoint[];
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

export type EndgameAccountType = "taxable" | "traditional" | "roth" | "hsa" | "cash";
export type EndgameAccountOwner = "primary" | "spouse" | "joint";
export type EndgameWithdrawalStrategy = "tax_smart" | "traditional_first" | "proportional";
export type EndgameStressRegime = "none" | "year1_crash" | "stagflation_1966" | "dotcom_2000" | "gfc_2008";

export interface EndgameAccount {
  id: string;
  name: string;
  account_type: EndgameAccountType;
  owner: EndgameAccountOwner;
  balance: number;
  cost_basis_pct: number;
  annual_contribution: number;
  employer_match: number;
  expected_return_pct?: number | null;
  dividend_yield_pct: number;
  sync_with_alpha: boolean;
}

export interface EndgameIncomeStream {
  id: string;
  name: string;
  annual_amount: number;
  start_age: number;
  end_age: number;
  inflation_adjusted: boolean;
  taxable: boolean;
}

export interface EndgameMilestone {
  id: string;
  name: string;
  primary_age: number;
  amount: number;
  inflation_adjusted: boolean;
}

export interface EndgamePlan {
  primary_name: string;
  primary_age: number;
  primary_retire_age: number;
  primary_life_expectancy: number;
  spouse_name: string;
  spouse_age: number;
  spouse_retire_age: number;
  spouse_life_expectancy: number;
  filing_status: "mfj";
  state_tax_rate_pct: number;
  accounts: EndgameAccount[];
  income_streams: EndgameIncomeStream[];
  milestones: EndgameMilestone[];
  primary_ss_fra_monthly: number;
  primary_ss_claim_age: number;
  spouse_ss_fra_monthly: number;
  spouse_ss_claim_age: number;
  ss_cola_pct: number;
  primary_pension_monthly: number;
  primary_pension_start_age: number;
  primary_pension_cola_pct: number;
  primary_pension_survivor_pct: number;
  spouse_pension_monthly: number;
  spouse_pension_start_age: number;
  spouse_pension_cola_pct: number;
  spouse_pension_survivor_pct: number;
  home_current_value: number;
  home_cost_basis: number;
  home_mortgage_balance: number;
  home_mortgage_rate_pct: number;
  home_mortgage_years_left: number;
  home_appreciation_pct: number;
  home_downsize_enabled: boolean;
  home_downsize_age: number;
  home_replacement_price_today: number;
  home_selling_cost_pct: number;
  home_buy_closing_cost_pct: number;
  home_annual_expense_delta_today: number;
  base_annual_spending: number;
  go_go_multiplier: number;
  slow_go_age: number;
  slow_go_multiplier: number;
  no_go_age: number;
  no_go_multiplier: number;
  pre65_healthcare_per_person: number;
  medicare_per_person: number;
  inflation_pct: number;
  pre_retire_return_pct: number;
  post_retire_return_pct: number;
  return_volatility_pct: number;
  swr_pct: number;
  withdrawal_strategy: EndgameWithdrawalStrategy;
  mc_trials: number;
  stress_year1_crash_pct: number;
  roth_conversion_bracket_pct: number;
  roth_conversion_end_age: number;
  guardrails_enabled: boolean;
  guardrails_cut_pct: number;
  guardrails_raise_pct: number;
  stress_regime: EndgameStressRegime;
}

export interface EndgameYearRow {
  year: number;
  primary_age: number;
  spouse_age: number;
  phase: string;
  contributions_real: number;
  dividend_income_real: number;
  ss_income_real: number;
  pension_income_real: number;
  other_income_real: number;
  spending_real: number;
  healthcare_real: number;
  milestones_real: number;
  rmd_real: number;
  taxes_real: number;
  portfolio_withdrawal_real: number;
  roth_conversion_real: number;
  magi_real: number;
  irmaa_tier: number;
  irmaa_surcharge_real: number;
  taxable_end_real: number;
  traditional_end_real: number;
  roth_end_real: number;
  hsa_end_real: number;
  cash_end_real: number;
  total_end_real: number;
  home_equity_real: number;
  home_cash_event_real: number;
  contributions_nominal: number;
  dividend_income_nominal: number;
  ss_income_nominal: number;
  pension_income_nominal: number;
  other_income_nominal: number;
  spending_nominal: number;
  healthcare_nominal: number;
  milestones_nominal: number;
  rmd_nominal: number;
  taxes_nominal: number;
  portfolio_withdrawal_nominal: number;
  roth_conversion_nominal: number;
  irmaa_surcharge_nominal: number;
  taxable_end_nominal: number;
  traditional_end_nominal: number;
  roth_end_nominal: number;
  hsa_end_nominal: number;
  cash_end_nominal: number;
  total_end_nominal: number;
  home_equity_nominal: number;
  home_cash_event_nominal: number;
  effective_tax_rate_pct: number;
  depleted: boolean;
}

export interface EndgameMonteCarloPoint {
  year: number;
  primary_age: number;
  p10_real: number;
  p25_real: number;
  p50_real: number;
  p75_real: number;
  p90_real: number;
  p10_nominal: number;
  p25_nominal: number;
  p50_nominal: number;
  p75_nominal: number;
  p90_nominal: number;
}

export interface EndgameMonteCarloSummary {
  trials: number;
  success_rate_pct: number;
  median_ending_real: number;
  p10_ending_real: number;
  p90_ending_real: number;
  median_ending_nominal: number;
  worst_depletion_age?: number | null;
  bands: EndgameMonteCarloPoint[];
}

export interface EndgameSummaryMetrics {
  current_net_worth: number;
  taxable_total: number;
  traditional_total: number;
  roth_total: number;
  hsa_total: number;
  cash_total: number;
  fi_number: number;
  fi_number_net_of_ss: number;
  fi_progress_pct: number;
  coast_fi_number: number;
  coast_fi_reached: boolean;
  projected_retire_nest_egg_real: number;
  projected_retire_nest_egg_nominal: number;
  safe_annual_withdrawal: number;
  current_dividend_annual: number;
  current_dividend_coverage_pct: number;
  retire_dividend_annual_real: number;
  retire_dividend_coverage_pct: number;
  primary_ss_annual: number;
  spouse_ss_annual: number;
  combined_ss_monthly: number;
  combined_ss_annual: number;
  primary_pension_annual: number;
  spouse_pension_annual: number;
  combined_pension_monthly: number;
  combined_pension_annual: number;
  lifetime_taxes_real: number;
  ending_legacy_real: number;
  funded_through_age: number;
  current_home_equity: number;
  downsize_net_proceeds_real: number;
  downsize_taxable_gain_real: number;
  ending_home_equity_real: number;
  lifetime_roth_converted_real: number;
  irmaa_breach_years: number;
  lifetime_irmaa_real: number;
}

export interface EndgameSsMatrixRow {
  label: string;
  primary_claim_age: number;
  spouse_claim_age: number;
  combined_monthly: number;
  survivor_monthly_floor: number;
  lifetime_real_total: number;
  breakeven_age_vs_62?: number | null;
  is_active: boolean;
}

export interface EndgameAlphaLiveInfo {
  total_value: number;
  annual_dividend: number;
  portfolio_yield_pct: number;
  cash?: number;
  cash_apy_pct?: number;
  annual_cash_interest?: number;
  weighted_beta?: number | null;
  holding_count: number;
  synced_account_ids: string[];
}

export interface EndgameProjectionResponse {
  summary: EndgameSummaryMetrics;
  alpha_live: EndgameAlphaLiveInfo;
  monte_carlo: EndgameMonteCarloSummary;
  yearly: EndgameYearRow[];
  ss_matrix: EndgameSsMatrixRow[];
}

export interface EndgameScenarioItem {
  id: number;
  name: string;
  description: string;
  plan: EndgamePlan;
  created_at: string;
  updated_at: string;
}

export interface EndgameScenarioCompareItem {
  key: string;
  name: string;
  description: string;
  retire_ages_label: string;
  success_rate_pct: number;
  retire_nest_egg_real: number;
  fi_progress_pct: number;
  ending_legacy_real: number;
  lifetime_taxes_real: number;
  funded_through_age: number;
  retire_dividend_coverage_pct: number;
  combined_ss_monthly: number;
  combined_pension_monthly: number;
  trajectory: EndgameMonteCarloPoint[];
}

export interface EndgameScenarioCompareResponse {
  items: EndgameScenarioCompareItem[];
}

export interface EndgameAiReviewResponse {
  grade: string;
  readiness_verdict: string;
  summary: string;
  strengths: string[];
  risks: string[];
  action_plan: string[];
  model_used: string;
  generated_at: string;
  cached?: boolean;
  is_stale?: boolean;
  plan_fingerprint?: string | null;
}

export interface EndgameWorkspaceResponse {
  plan: EndgamePlan;
  projection: EndgameProjectionResponse;
  scenarios: EndgameScenarioItem[];
  cached_review?: EndgameAiReviewResponse | null;
}

export interface AcademyGuideStep {
  title: string;
  detail: string;
}

export interface AcademyGuideRedFlag {
  mistake: string;
  fix: string;
}

export interface AcademyGuideItem {
  id: number;
  slug: string;
  title: string;
  track: string;
  level: "Foundations" | "Alpha Mastery" | string;
  difficulty: string;
  read_minutes: number;
  summary: string;
  formula: string;
  healthy_range: string;
  metric_keys: string[];
  steps: AcademyGuideStep[];
  red_flags: AcademyGuideRedFlag[];
  keywords: string[];
  favorite: boolean;
  is_builtin: boolean;
  created_at: string;
  updated_at: string;
}

export interface AcademyReferenceData {
  tracks: string[];
  levels: string[];
  ratio_benchmarks: Array<{
    metric: string;
    formula: string;
    healthy: string;
    caution: string;
    guide_slug: string;
  }>;
  sec_forms: Array<{
    form: string;
    cadence: string;
    what_it_is: string;
    where_to_look: string;
    guide_slug: string;
  }>;
  alpha_signals: Array<{
    name: string;
    meaning: string;
    how_to_use: string;
    guide_slug: string;
  }>;
}

export interface AcademyTickerLabMetric {
  key: string;
  label: string;
  display_value: string;
  verdict: "strong" | "neutral" | "caution" | "missing" | string;
  explanation: string;
  guide_slug: string;
}

export interface AcademyTickerLabSection {
  id: string;
  title: string;
  items: AcademyTickerLabMetric[];
}

export interface AcademyTickerWalkthrough {
  headline: string;
  plain_english_thesis: string;
  valuation_take: string;
  balance_sheet_take: string;
  technical_take: string;
  key_questions: string[];
  model?: string;
  generated_at?: string;
  cached?: boolean;
}

export interface AcademyTickerLabResponse {
  symbol: string;
  name: string;
  sector: string;
  price?: number | null;
  change_pct?: number | null;
  market_cap: string;
  composite_score?: number | null;
  signal_tier: string;
  pillars: {
    valuation?: number | null;
    growth?: number | null;
    health?: number | null;
    technical?: number | null;
  };
  held_shares: number;
  prebuy_stage?: string | null;
  sections: AcademyTickerLabSection[];
  green_lights: string[];
  watch_outs: string[];
  walkthrough?: AcademyTickerWalkthrough | null;
}

export interface GuardrailPlanInput {
  entry_usd: number;
  stop_usd: number;
  target_usd: number;
  min_rr_bps?: number;
}

export interface GuardrailEndgameInput {
  cash_reserve_usd: number;
  annual_spend_usd: number;
  min_cash_months?: number;
  projected_magi_usd?: number;
  roth_conversion_usd?: number;
  irmaa_cliff_usd?: number;
}

export interface GuardrailVerifyRequest {
  symbol?: string;
  use_live_portfolio?: boolean;
  cash_usd?: number;
  portfolio_total_usd?: number;
  existing_position_usd?: number;
  trade_amount_usd?: number;
  max_position_bps?: number;
  min_cash_buffer_usd?: number;
  plan?: GuardrailPlanInput;
  endgame?: GuardrailEndgameInput;
  use_live_endgame?: boolean;
  min_cash_months?: number;
  irmaa_cliff_usd?: number;
}

export interface GuardrailViolationItem {
  rule: string;
  message: string;
  theorem_ref: string;
}

export interface GuardrailVerifyResponse {
  passed: boolean;
  engine: "lean4_verified" | "python_fallback" | string;
  violations: GuardrailViolationItem[];
  checked_sections: string[];
  inputs_cents: Record<string, unknown>;
  audited_year?: number | null;
  audited_primary_age?: number | null;
}

export interface GuardrailTheoremInfo {
  name: string;
  domain: string;
  summary: string;
}

export interface GuardrailStatusResponse {
  engine: string;
  binary_available: boolean;
  binary_path?: string | null;
  proved_theorems: GuardrailTheoremInfo[];
}

export interface PtMetricCandidate {
  label: string;
  value: number;
  source: string;
  note: string;
}

export interface PtMetricField {
  value?: number | null;
  source: string;
  note: string;
  candidates: PtMetricCandidate[];
}

export interface PtPeerGroupOption {
  key: string;
  label: string;
  scope: string;
  count: number;
  median_pe: number;
  median_pcf: number;
  median_ev_ebitda: number;
  median_ev_sales?: number;
  median_p_tbv?: number;
}

export interface PtMethodInput {
  id: string;
  label: string;
  enabled: boolean;
  weight: number;
  target_multiple?: number | null;
}

export type PtValuationMode = "dcf_evidence" | "sotp" | "multiples";

export interface PtDcfInputs {
  accounting_lens: string;
  metric_label: string;
  metric0: number;
  g0_pct: number;
  g_term_pct: number;
  decay: number;
  hurdle_pct: number;
  oe_conv: number;
  exit_reinv_keep: number;
  bv0?: number | null;
  roe0_pct?: number | null;
  payout_ratio?: number | null;
  cur_opm_pct?: number | null;
  target_opm_pct?: number | null;
  disabled_evidence_ids: string[];
  evidence_items: PriceTargetEvidenceItem[];
}

export interface PtSotpSegment {
  id: string;
  name: string;
  metric_type: "revenue" | "ebit" | "ebitda" | "fcf";
  value_b: number;
  multiple: number;
  enabled: boolean;
  note?: string;
}

export interface PtSynthesisResponse {
  symbol: string;
  synthesis?: Record<string, unknown>;
  cached?: boolean;
  cleared?: boolean;
  price_target?: PriceTargetModel | null;
}

export interface PtSotpDraftResponse {
  symbol: string;
  source: string;
  shares_out_m: number;
  segments: PtSotpSegment[];
  rationale: string;
}

export interface PtBuilderInputs {
  valuation_mode?: PtValuationMode;
  dcf_inputs?: PtDcfInputs | null;
  sotp_segments?: PtSotpSegment[];
  shares_out_m?: number | null;
  override_group?: string | null;
  cyclical_haircut_pct: number;
  mos_discount_pct: number;
  haircut_note: string;
  thesis_note: string;
  fcf_per_share?: number | null;
  fcf_source: string;
  ntm_eps?: number | null;
  eps_source: string;
  ebitda_per_share?: number | null;
  ebitda_source: string;
  revenue_per_share?: number | null;
  revenue_source?: string;
  tbv_per_share?: number | null;
  tbv_source?: string;
  subtract_sbc_from_fcf?: boolean;
  sbc_per_share?: number | null;
  net_debt_per_share: number;
  street_target?: number | null;
  methods: PtMethodInput[];
  bear_spread_pct: number;
  bull_spread_pct: number;
  manual_bear_pt?: number | null;
  manual_bull_pt?: number | null;
}

export interface PtMethodResult {
  id: string;
  label: string;
  enabled: boolean;
  available: boolean;
  input_value?: number | null;
  input_source: string;
  target_multiple?: number | null;
  implied_price?: number | null;
  raw_weight: number;
  effective_weight_pct: number;
  formula_text: string;
  unavailable_reason?: string | null;
}

export interface PtWaterfallStep {
  id: string;
  label: string;
  value?: number | null;
  delta?: number | null;
  delta_pct?: number | null;
  note: string;
}

export interface PtExceptionFlag {
  code: string;
  severity: "info" | "warning" | "error" | string;
  title: string;
  detail: string;
  action_hint?: string | null;
  action_meta?: Record<string, unknown> | null;
}

export interface PtImpliedExpectations {
  implied_exit_multiple?: number | null;
  primary_lens_label: string;
  implied_1y_delta_for_spot_pct?: number | null;
  implied_3y_cagr_for_hurdle_pct?: number | null;
  consensus_fwd_growth_pct?: number | null;
  verdict: "Underpriced Bar" | "Fairly Priced" | "Rich Expectations" | "Unavailable" | string;
  summary: string;
}

export interface PtSensitivityCell {
  growth_delta_pct: number;
  multiple_delta: number;
  pt?: number | null;
  upside_pct?: number | null;
  zone: "below_price" | "near_price" | "entry_zone" | "strong_upside" | "na" | string;
}

export interface PtSensitivityMatrix {
  growth_deltas: number[];
  multiple_deltas: number[];
  cells: PtSensitivityCell[][];
}

export interface PtArchetypePreset {
  key: string;
  label: string;
  description: string;
  methods: PtMethodInput[];
  recommended_bear_spread_pct: number;
  recommended_bull_spread_pct: number;
}

export interface PtBuilderOutput {
  current_price: number;
  raw_blended_pt?: number | null;
  after_haircut_pt?: number | null;
  final_base_pt?: number | null;
  bear_pt?: number | null;
  bull_pt?: number | null;
  upside_to_base_pct?: number | null;
  downside_to_bear_pct?: number | null;
  upside_to_bull_pct?: number | null;
  asymmetry_rr?: number | null;
  suggested_entry_low?: number | null;
  suggested_entry_high?: number | null;
  valuation_mode?: string;
  dcf_pure_quant_pt?: number | null;
  dcf_evidence_delta_usd?: number | null;
  sotp_total_ev_b?: number | null;
  sotp_equity_b?: number | null;
  reverse_dcf?: PriceTargetReverseDcf | null;
  hurdle_max_buy_price?: number | null;
  hurdle_min_upside_pct?: number;
  hurdle_min_rr?: number;
  hurdle_limiting_factor?: "upside" | "rr" | "both" | string | null;
  hurdle_gap_pct?: number | null;
  hurdle_clears_now?: boolean;
  vs_algo_pct?: number | null;
  vs_street_pct?: number | null;
  expectations?: PtImpliedExpectations | null;
  methods: PtMethodResult[];
  waterfall: PtWaterfallStep[];
  exceptions: PtExceptionFlag[];
  sensitivity: PtSensitivityMatrix;
}

export interface PtBuilderContextResponse {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  industry?: string | null;
  current_price: number;
  market_cap?: number | null;
  pe_fwd?: number | null;
  price_to_cf?: number | null;
  eps_growth_fwd?: number | null;
  ebitda_growth_fwd?: number | null;
  beta_24m?: number | null;
  durability_score?: number | null;
  cycle_risk_level?: string | null;
  is_custom_published: boolean;
  custom_updated_at?: string | null;
  fundamentals_fetched_at?: string | null;
  auto_hydrated?: boolean;
  live_refresh_warning?: string | null;
  algo_pt?: PriceTargetModel | null;
  algo_haircut_pct: number;
  detected_archetype_key?: string;
  detected_archetype_label?: string;
  detected_archetype_reason?: string;
  archetype_presets?: PtArchetypePreset[];
  macro_quadrant?: string | null;
  macro_sector_stance?: string | null;
  macro_mos_suggested_pct?: number;
  macro_mos_reason?: string;
  street_low?: number | null;
  street_high?: number | null;
  street_analyst_count?: number | null;
  sbc_per_share?: number | null;
  sbc_pct_of_fcf?: number | null;
  multiple_anchors?: Record<string, { current?: number | null; peer?: number | null; hist_5y?: number | null }>;
  raw_peer_group: PtPeerGroupOption;
  peer_groups: PtPeerGroupOption[];
  metrics: Record<string, PtMetricField>;
  net_debt_per_share: number;
  net_debt_source: string;
  inputs: PtBuilderInputs;
  preview: PtBuilderOutput;
}

export interface PtCalibrationAuditItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  price?: number | null;
  in_portfolio: boolean;
  in_prebuy: boolean;
  is_custom: boolean;
  model_base_target?: number | null;
  street_target?: number | null;
  vs_street_pct?: number | null;
  days_since_update?: number | null;
  flags: string[];
  severity: "critical" | "warning" | string;
  summary: string;
}

export interface PtCustomSummaryItem {
  symbol: string;
  name?: string | null;
  sector?: string | null;
  price?: number | null;
  bear_pt: number;
  final_base_pt: number;
  bull_pt: number;
  upside_pct?: number | null;
  asymmetry_rr?: number | null;
  override_group?: string | null;
  cyclical_haircut_pct: number;
  mos_discount_pct: number;
  haircut_note: string;
  thesis_note: string;
  updated_at: string;
}

export interface FinraShortDayItem {
  date: string;
  short_volume: number;
  short_exempt_volume: number;
  total_volume: number;
  short_ratio_pct: number;
  short_exempt_pct: number;
}

export interface FinraShortFlowResponse {
  symbol: string;
  available: boolean;
  status: string;
  source: string;
  fetched_at?: string | null;
  cached: boolean;
  latest_date?: string | null;
  latest_short_ratio_pct?: number | null;
  latest_short_volume?: number | null;
  latest_short_exempt_volume?: number | null;
  latest_total_volume?: number | null;
  avg_5d_pct?: number | null;
  avg_20d_pct?: number | null;
  trend_delta_pct?: number | null;
  elevated_days_5d: number;
  yahoo_short_interest_pct?: number | null;
  regime: string;
  tone: "bullish" | "bearish" | "warning" | "neutral" | string;
  summary: string;
  days: FinraShortDayItem[];
  error?: string | null;
}

export interface RetailBuzzItem {
  rank: number;
  ticker: string;
  name: string;
  mentions: number;
  upvotes: number;
  rank_24h_ago?: number | null;
  mentions_24h_ago: number;
  mention_ratio_24h?: number | null;
  mention_delta_pct?: number | null;
  rank_change: number;
  crowding_level: string;
  tone: "warning" | "info" | "neutral" | string;
  in_watchlist: boolean;
  in_portfolio: boolean;
}

export interface RetailBuzzFeedResponse {
  available: boolean;
  status: string;
  source: string;
  fetched_at?: string | null;
  cached: boolean;
  total_ranked: number;
  items: RetailBuzzItem[];
  error?: string | null;
}

export interface SymbolRetailBuzzResponse {
  symbol: string;
  available: boolean;
  trending: boolean;
  cached: boolean;
  fetched_at?: string | null;
  item?: RetailBuzzItem | null;
  summary: string;
}

export interface FinnhubRecommendationMonth {
  period: string;
  strong_buy: number;
  buy: number;
  hold: number;
  sell: number;
  strong_sell: number;
  total: number;
  buy_pct: number;
}

export interface FinnhubInsiderMonth {
  period: string;
  year: number;
  month: number;
  change: number;
  mspr: number;
}

export interface FinnhubPulseResponse {
  symbol: string;
  configured: boolean;
  available: boolean;
  status: string;
  source: string;
  fetched_at?: string | null;
  cached: boolean;
  latest_buy_pct?: number | null;
  prior_buy_pct?: number | null;
  buy_pct_drift?: number | null;
  total_analysts: number;
  revision_trend: string;
  recommendations: FinnhubRecommendationMonth[];
  latest_mspr?: number | null;
  avg_3m_mspr?: number | null;
  net_share_change_3m?: number | null;
  insider_stance: string;
  insider_sentiment: FinnhubInsiderMonth[];
  summary: string;
  error?: string | null;
}

export interface FundamentalCatalogItem {
  key: string;
  label: string;
  category: string;
  unit: "usd" | "per_share" | "pct" | "shares" | string;
  kind: "flow" | "instant" | "ratio" | "growth" | string;
  default_chart: "bar" | "line" | string;
}

export interface FundamentalSeriesPoint {
  period: string;
  label: string;
  end_date: string;
  value: number;
}

export interface FundamentalSymbolDataset {
  symbol: string;
  name: string;
  source: "sec_xbrl" | "yfinance" | "unavailable" | string;
  updated_at: string;
  annual: Record<string, FundamentalSeriesPoint[]>;
  quarterly: Record<string, FundamentalSeriesPoint[]>;
  ttm: Record<string, FundamentalSeriesPoint[]>;
}

export interface FundamentalChartResponse {
  symbols: string[];
  catalog: FundamentalCatalogItem[];
  datasets: Record<string, FundamentalSymbolDataset>;
  updated_at: string;
}

export interface FundamentalSeriesConfig {
  id: string;
  symbol: string;
  indicator: string;
  periodMode: "annual" | "quarterly" | "ttm";
  valueMode: "value" | "growth";
  chartType: "bar" | "line" | "area";
  visible: boolean;
  color: string;
}

export interface SavedFundamentalChartConfig {
  symbols: string[];
  range: "5Y" | "10Y" | "20Y" | "MAX";
  globalPeriod: "annual" | "quarterly" | "ttm";
  displayMode: "abs" | "pct_chg";
  showDataLabels: boolean;
  series: FundamentalSeriesConfig[];
}

export interface SavedFundamentalChartItem {
  id: string;
  name: string;
  config: SavedFundamentalChartConfig;
  created_at: string;
}

export interface IpoLockupItem {
  symbol: string;
  company_name: string;
  bucket: "this_week" | "next_week" | "after_next_week" | "conditional" | "expired" | string;
  lockup_date?: string | null;
  lockup_date_iso?: string | null;
  days_left?: number | null;
  shares_unlocking?: string | null;
  shares_num?: number | null;
  unlock_value?: string | null;
  unlock_value_usd?: number | null;
  lockup_trigger?: string | null;
  filing_url?: string | null;
  is_held?: boolean;
  is_staged?: boolean;
}

export interface IpoRecentItem {
  ipo_date?: string | null;
  ipo_date_iso?: string | null;
  symbol: string;
  company_name: string;
  ipo_price?: number | null;
  current_price?: number | null;
  return_pct?: number | null;
  is_held?: boolean;
  is_staged?: boolean;
}

export interface IpoUpcomingItem {
  ipo_date?: string | null;
  symbol: string;
  company_name: string;
  price_range?: string | null;
  shares_offered?: string | null;
  exchange?: string | null;
}

export interface IpoFilingItem {
  filing_date?: string | null;
  symbol: string;
  company_name: string;
  price_range?: string | null;
  shares_offered?: string | null;
  form?: string | null;
  filing_url?: string | null;
  source?: string | null;
}

export interface IpoRadarSummary {
  upcoming_lockups_count: number;
  lockups_7d_count: number;
  lockups_7d_value_usd: number;
  recent_ipos_count: number;
  recent_pullbacks_count: number;
  recent_winners_count: number;
  upcoming_ipos_count: number;
  filings_count: number;
  held_or_staged_lockups: number;
}

export interface IpoRadarResponse {
  year: number;
  lockups: IpoLockupItem[];
  recent_ipos: IpoRecentItem[];
  upcoming_ipos: IpoUpcomingItem[];
  filings: IpoFilingItem[];
  sources: Record<string, string>;
  summary: IpoRadarSummary;
  updated_at: string;
}

export interface IpoLockupBadgeInfo {
  symbol: string;
  company_name?: string | null;
  lockup_date?: string | null;
  days_left: number;
  shares_unlocking?: string | null;
  unlock_value?: string | null;
  lockup_trigger?: string | null;
  filing_url?: string | null;
  bucket?: string | null;
}

export interface IpoLockupsBySymbolResponse {
  lockups: Record<string, IpoLockupBadgeInfo>;
  updated_at: string;
}

export interface CongressTapeTrade {
  trade_id: string;
  ticker: string;
  asset_name: string;
  politician: string;
  bioguide_id: string;
  party: string;
  chamber: string;
  transaction: string;
  amount_range: string;
  traded_date: string;
  filed_date: string;
  excess_return_pct?: number | null;
  trade_url: string;
  politician_url: string;
  is_held: boolean;
  is_staged: boolean;
  in_universe: boolean;
}

export interface CongressClusterBuy {
  symbol: string;
  politicians: string[];
  count: number;
  parties: string[];
  bipartisan: boolean;
  latest_date: string;
  is_held: boolean;
  is_staged: boolean;
  in_universe: boolean;
}

export interface CongressTapeResponse {
  ok: boolean;
  trades: CongressTapeTrade[];
  cluster_buys: CongressClusterBuy[];
  summary: {
    total: number;
    buys: number;
    sells: number;
    held_hits: number;
    staged_hits: number;
    cluster_count: number;
  };
  cached: boolean;
  stale: boolean;
  credits_cost: number;
  fetched_at: string;
  error?: string | null;
  budget: AlexandriaBudgetStatus;
}

export interface PoliticianTradesResponse {
  ok: boolean;
  politician: string;
  bioguide_id: string;
  party?: string;
  chamber?: string;
  net_worth?: string | number | null;
  yearly_volume: unknown[];
  sectors: unknown[];
  trades: Array<{
    ticker: string;
    transaction: string;
    amount_range: string;
    traded_date: string;
    filed_date: string;
    excess_return_pct?: number | null;
  }>;
  fetched_at?: string;
  cached?: boolean;
  credits_cost?: number;
  error?: string | null;
  budget: AlexandriaBudgetStatus;
}

export interface InstitutionLeaderboardResponse {
  ok: boolean;
  funds: Array<{
    rank: number;
    fund: string;
    estimated_return_pct?: number | null;
    holdings_count?: number | null;
    aum_usd?: number | null;
    report_period?: string;
  }>;
  cached: boolean;
  stale: boolean;
  credits_cost: number;
  fetched_at: string;
  error?: string | null;
  budget: AlexandriaBudgetStatus;
}

export interface QuiverBadgeInfo {
  congress_buys: number;
  congress_sells: number;
  options_sentiment?: "Bullish" | "Bearish" | "Balanced" | string | null;
  call_put_ratio?: number | null;
  top_fund_count: number;
  median_target?: number | null;
  tooltip: string;
}

export interface QuiverBookPreviewResponse {
  symbols_count: number;
  calls_needed: number;
  estimated_credits: number;
  by_section: Record<string, number>;
  stale_symbols: string[];
  leaderboard_stale: boolean;
  budget: AlexandriaBudgetStatus;
}

export interface QuiverBookRefreshResponse {
  refreshed_calls: number;
  credits_spent: number;
  symbols_updated: string[];
  cap_reached: boolean;
  budget: AlexandriaBudgetStatus;
}

export interface FederalContractQuarter {
  period: string;
  fiscal_year: number;
  quarter: number;
  amount_usd: number;
}

export interface FederalContractAward {
  award_id: string;
  recipient_name: string;
  amount_usd: number;
  agency: string;
  start_date: string;
  description: string;
  award_url?: string | null;
}

export interface FederalContractsResponse {
  symbol: string;
  recipient_terms: string[];
  ttm_obligations_usd: number;
  prior_ttm_obligations_usd?: number | null;
  yoy_growth_pct?: number | null;
  contracts_to_revenue_pct?: number | null;
  top_agency?: string | null;
  signal_label: "Surging" | "Growing" | "Declining" | "Material" | "Minimal" | "None" | string;
  quarterly_series: FederalContractQuarter[];
  agency_breakdown: Array<{ agency: string; amount_usd: number; count: number }>;
  awards: FederalContractAward[];
  updated_at: string;
  cached?: boolean;
  stale?: boolean;
}

export interface CongressContractConvergenceItem {
  symbol: string;
  politicians: string[];
  congress_buys: number;
  bipartisan: boolean;
  latest_trade_date: string;
  ttm_obligations_usd?: number | null;
  yoy_growth_pct?: number | null;
  contracts_to_revenue_pct?: number | null;
  top_agency?: string | null;
  signal_label?: string | null;
}

export interface CongressContractConvergencesResponse {
  convergences: CongressContractConvergenceItem[];
  updated_at: string;
}

export interface YouTubeConsensusResponse {
  symbol: string;
  days: number;
  headline: string;
  sentiment_trend: "Improving" | "Cooling" | "Stable" | "Diverging" | string;
  trend_summary: string;
  bull_themes: string[];
  bear_themes: string[];
  emerging_catalysts: string[];
  stats: {
    total_videos: number;
    bullish: number;
    bearish: number;
    neutral: number;
    bullish_pct: number;
    bearish_pct: number;
    neutral_pct: number;
    channels: number;
    recent_bullish_pct?: number | null;
    earlier_bullish_pct?: number | null;
    quantitative_trend: string;
  };
  model_used: string;
  generated_at: string;
  cached?: boolean;
}

export interface MetisPortfolioConfig {
  telegram_enabled: boolean;
  max_longs: number;
  max_shorts: number;
  max_gross_pct: number;
  run_hour_et: number;
}

export interface MetisPortfolioSeason {
  id: number;
  name: string;
  status: "active" | "archived" | string;
  starting_capital: number;
  cash: number;
  realized_pnl: number;
  spy_start_price?: number | null;
  user_start_equity?: number | null;
  started_at: string;
  ended_at?: string | null;
  config: MetisPortfolioConfig;
}

export interface MetisPortfolioTranche {
  date: string;
  price: number;
  shares: number;
  notional: number;
  reason?: string;
}

export interface MetisPortfolioPosition {
  id: number;
  season_id: number;
  symbol: string;
  company_name: string;
  sector: string;
  side: "long" | "short";
  status: "open" | "closed";
  shares: number;
  avg_entry_price: number;
  entry_notional: number;
  current_price: number;
  current_value: number;
  day_change_pct?: number | null;
  unrealized_pnl: number;
  unrealized_pnl_pct: number;
  tranches_count: number;
  tranches: MetisPortfolioTranche[];
  stop_loss?: number | null;
  take_profit?: number | null;
  initial_stop_loss?: number | null;
  trailing_stop_active: boolean;
  sl_progress_pct?: number | null;
  conviction: "high" | "medium" | "low" | string;
  entry_score?: number | null;
  thesis: string;
  catalysts: string[];
  opened_date: string;
  opened_at: string;
  closed_date?: string | null;
  closed_at?: string | null;
  exit_price?: number | null;
  exit_reason?: string | null;
  realized_pnl?: number | null;
  realized_pnl_pct?: number | null;
  days_held: number;
  last_reviewed_date?: string | null;
}

export interface MetisPortfolioActionItem {
  action?: string;
  symbol?: string;
  side?: string;
  shares?: number;
  price?: number;
  notional?: number;
  pnl?: number;
  pnl_pct?: number;
  new_stop_loss?: number;
  new_avg?: number;
  conviction?: string;
  note?: string;
}

export interface MetisPortfolioSession {
  id: number;
  season_id: number;
  trade_date: string;
  run_at: string;
  engine_mode: "cloud_llm" | "quant_fallback" | string;
  model_used: string;
  rising_star_symbol?: string | null;
  rising_star_thesis: string;
  rising_star_action: string;
  floundering_symbol?: string | null;
  floundering_thesis: string;
  floundering_action: string;
  journal_entry: string;
  market_note: string;
  actions: MetisPortfolioActionItem[];
  shortlist?: {
    rising_stars?: Array<{ symbol: string; score: number; price: number; catalysts?: string[] }>;
    floundering?: Array<{ symbol: string; score: number; price: number; catalysts?: string[] }>;
  };
}

export interface MetisPortfolioEvent {
  id: number;
  position_id?: number | null;
  trade_date: string;
  event_type: string;
  symbol: string;
  side: string;
  shares?: number | null;
  price?: number | null;
  notional?: number | null;
  realized_pnl?: number | null;
  note: string;
  created_at: string;
}

export interface MetisPortfolioSnapshot {
  trade_date: string;
  equity: number;
  cash: number;
  gross_exposure: number;
  net_exposure: number;
  spy_normalized?: number | null;
  user_normalized?: number | null;
}

export interface MetisPortfolioStats {
  equity: number;
  cash: number;
  total_pnl: number;
  total_pnl_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
  gross_exposure: number;
  gross_exposure_pct: number;
  net_exposure: number;
  net_exposure_pct: number;
  open_longs: number;
  open_shorts: number;
  spy_return_pct?: number | null;
  vs_spy_pct?: number | null;
  user_return_pct?: number | null;
  vs_user_pct?: number | null;
  total_closed: number;
  win_rate?: number | null;
  long_closed: number;
  long_win_rate?: number | null;
  long_avg_pct?: number | null;
  long_realized_pnl: number;
  short_closed: number;
  short_win_rate?: number | null;
  short_avg_pct?: number | null;
  short_realized_pnl: number;
  long_short_spread_pct?: number | null;
  current_streak: number;
  sharpe_approx?: number | null;
}

export interface MetisPortfolioWorkspaceResponse {
  season: MetisPortfolioSeason;
  seasons: MetisPortfolioSeason[];
  stats: MetisPortfolioStats;
  open_positions: MetisPortfolioPosition[];
  closed_positions: MetisPortfolioPosition[];
  sessions: MetisPortfolioSession[];
  events: MetisPortfolioEvent[];
  equity_curve: MetisPortfolioSnapshot[];
  schedule: {
    run_hour_et: number;
    is_market_day: boolean;
    today_et: string;
    ran_today: boolean;
    next_run_et: string;
    telegram_enabled: boolean;
    max_longs: number;
    max_shorts: number;
  };
}

export interface MetisPortfolioHomeSummary {
  season_name: string;
  equity: number;
  total_pnl: number;
  total_pnl_pct: number;
  vs_spy_pct?: number | null;
  open_longs: number;
  open_shorts: number;
  latest_trade_date?: string | null;
  latest_rising_star?: string | null;
  latest_floundering?: string | null;
  ran_today: boolean;
}

export interface AiDiffusionSeriesPoint {
  date: string;
  value: number;
}

export interface AiDiffusionBtosHistoryPoint {
  period: string;
  pct: number;
}

export interface AiDiffusionBtosSeries {
  question_id: string;
  latest_period: string;
  latest_pct: number;
  delta_6p_pp?: number | null;
  history: AiDiffusionBtosHistoryPoint[];
}

export interface AiDiffusionSector {
  code: string;
  name: string;
  pct: number;
  period: string;
  delta_3p_pp?: number | null;
  is_tech: boolean;
}

export interface AiDiffusionFredSeries {
  id: string;
  label: string;
  unit: string;
  freq: string;
  latest_date: string;
  latest_value: number;
  yoy_pct?: number | null;
  yoy_pp?: number | null;
  delta_6m_pct?: number | null;
  history: AiDiffusionSeriesPoint[];
}

export interface AiDiffusionLayerTicker {
  symbol: string;
  price: number;
  ret_1m_pct?: number | null;
  ret_3m_pct?: number | null;
}

export interface AiDiffusionLayer {
  id: string;
  label: string;
  layer_tag: string;
  ret_1m_pct?: number | null;
  ret_3m_pct?: number | null;
  tickers: AiDiffusionLayerTicker[];
}

export interface AiDiffusionBasketTicker {
  symbol: string;
  latest_quarter?: string | null;
  revenue_q_b?: number | null;
  revenue_yoy_pct?: number | null;
  gross_margin_pct?: number | null;
  capex_q_b?: number | null;
  capex_ttm_b?: number | null;
  capex_yoy_pct?: number | null;
}

export interface AiDiffusionPillar {
  id: string;
  label: string;
  subtitle: string;
  score: number;
  weight_pct: number;
  metrics: Array<{ label: string; value: string; delta?: string | null }>;
}

export interface AiDiffusionDivergence {
  id: string;
  kind: "bullish" | "bearish" | "watch" | string;
  title: string;
  detail: string;
  metric_badge: string;
}

export interface AiDiffusionResponse {
  generated_at: string;
  composite_score: number;
  regime: "Diffusing" | "Buildout" | "CapEx Air Pocket" | string;
  tone: "bullish" | "neutral" | "bearish" | string;
  verdict: string;
  capex_monetization_spread_pp?: number | null;
  white_collar_labor?: {
    status: string;
    tone: string;
    summary: string;
    info_payrolls_k?: number | null;
    info_payrolls_yoy_pct?: number | null;
    info_payrolls_6m_pct?: number | null;
    info_date?: string | null;
    prof_services_k?: number | null;
    prof_services_yoy_pct?: number | null;
    prof_services_date?: string | null;
    bachelors_unemp_pct?: number | null;
    bachelors_unemp_yoy_pp?: number | null;
    headline_unemp_pct?: number | null;
    headline_unemp_yoy_pp?: number | null;
    bachelors_vs_headline_pp?: number | null;
    unemp_date?: string | null;
    productivity_yoy_pct?: number | null;
  } | null;
  pillars: AiDiffusionPillar[];
  divergences: AiDiffusionDivergence[];
  btos: {
    latest_period: string;
    business_ai?: AiDiffusionBtosSeries | null;
    employee_genai?: AiDiffusionBtosSeries | null;
    intent_6m?: AiDiffusionBtosSeries | null;
    sectors: AiDiffusionSector[];
    non_tech_median_pct?: number | null;
    non_tech_breadth_20_pct?: number | null;
  };
  fred: Record<string, AiDiffusionFredSeries>;
  hn: {
    ai_launches_30d?: number;
    ai_launches_prior_30d?: number;
    mom_pct?: number | null;
    total_show_hn_30d?: number;
    ai_share_pct?: number | null;
  };
  value_chain: {
    layers: AiDiffusionLayer[];
    diffusion_rotation_spread_3m?: number | null;
  };
  baskets: {
    hyperscalers: {
      tickers: AiDiffusionBasketTicker[];
      capex_ttm_total_b?: number | null;
      capex_q_total_b?: number | null;
      capex_yoy_median_pct?: number | null;
      revenue_yoy_median_pct?: number | null;
    };
    enterprise_saas: {
      tickers: AiDiffusionBasketTicker[];
      revenue_yoy_median_pct?: number | null;
    };
    smb_gig: {
      tickers: AiDiffusionBasketTicker[];
      smb_revenue_yoy_median_pct?: number | null;
      gig_revenue_yoy_median_pct?: number | null;
      combined_revenue_yoy_median_pct?: number | null;
    };
    edge_hardware: {
      tickers: AiDiffusionBasketTicker[];
      revenue_yoy_median_pct?: number | null;
      gross_margin_median_pct?: number | null;
    };
  };
}

export interface AiCreditFredSeries {
  id: string;
  label: string;
  unit: string;
  freq: string;
  latest_date: string;
  latest_value: number;
  delta_1m?: number | null;
  delta_3m?: number | null;
  yoy_pct?: number | null;
  history: Array<{ date: string; value: number }>;
}

export interface AiCreditMarketTicker {
  symbol: string;
  name: string;
  price?: number | null;
  ret_1m_pct?: number | null;
  ret_3m_pct?: number | null;
  drawdown_52w_pct?: number | null;
  price_to_nav?: number | null;
  div_yield_pct?: number | null;
}

export interface AiCreditBasketGroup {
  tickers: AiCreditMarketTicker[];
  ret_1m_median_pct?: number | null;
  ret_3m_median_pct?: number | null;
  drawdown_52w_median_pct?: number | null;
  vs_spy_3m_pp?: number | null;
  median_price_to_nav?: number | null;
  median_div_yield_pct?: number | null;
}

export interface AiCreditDeal {
  id: string;
  borrower: string;
  borrower_slug?: string | null;
  ticker?: string | null;
  is_custom?: boolean;
  bucket: "arr_software" | "gpu_neocloud" | "dc_infra_jv" | string;
  bucket_label: string;
  structure: string;
  size_b: number;
  date: string;
  lead_lenders: string[];
  pricing_label: string;
  spread_bps?: number | null;
  est_all_in_yield_pct?: number | null;
  maturity: string;
  collateral: string;
  purpose: string;
  status: "Performing" | "Bifurcated" | "Watch / Stress" | string;
  how_it_works: string;
  risk_note: string;
  source_label: string;
  source_url: string;
}

export interface AiCreditBucketStat {
  id: string;
  label: string;
  short_label: string;
  volume_b: number;
  share_pct: number;
  deal_count: number;
  typical_spread: string;
  collateral_summary: string;
  key_risk: string;
  anchor_example: string;
}

export interface AiCreditStructureStat {
  structure: string;
  volume_b: number;
  share_pct: number;
  deal_count: number;
}

export interface AiCreditLenderRow {
  name: string;
  ticker?: string | null;
  ret_3m_pct?: number | null;
  deal_count: number;
  participated_volume_b: number;
  primary_bucket: string;
  role_note: string;
}

export interface AiCreditEdgarFiling {
  fund_name: string;
  cik: string;
  form: string;
  file_date: string;
  accession: string;
  url: string;
}

export interface AiCreditEdgarBorrower {
  borrower: string;
  bucket: string;
  total_filings: number;
  distinct_funds: number;
  latest_file_date?: string | null;
  recent_filings: AiCreditEdgarFiling[];
}

export interface AiCreditPillar {
  id: string;
  title: string;
  subtitle: string;
  score: number;
  weight_pct: number;
  metrics: Array<{ label: string; value: string; delta?: string | null }>;
}

export interface AiCreditSignal {
  id: string;
  kind: "bullish" | "watch" | "bearish" | string;
  title: string;
  detail: string;
  metric_badge: string;
}

export interface AiCreditGlossaryItem {
  term: string;
  category: string;
  definition: string;
}

export interface AiCreditBdcMark {
  borrower: string;
  borrower_slug?: string | null;
  bucket: string;
  fund_name: string;
  form: string;
  file_date: string;
  filing_url: string;
  instrument: string;
  spread_label?: string | null;
  interest_rate_pct?: number | null;
  maturity?: string | null;
  par_k: number;
  cost_k: number;
  fair_value_k: number;
  mark_to_par_cents: number;
  mark_vs_cost_cents: number;
  mark_status: "Healthy" | "Watch" | "Distressed" | string;
  pik: boolean;
}

export interface AiCreditBdcMarksSummary {
  count: number;
  median_mark_to_par_cents?: number | null;
  pik_count: number;
  below_97_count: number;
  total_fair_value_m: number;
}

export interface AiCreditWireItem {
  id: string;
  title: string;
  source: string;
  published_date: string;
  url: string;
  amount_badge?: string | null;
  bucket: string;
  tag: "Deal / Facility" | "Stress / Risk" | "CMBS / ABS" | "Market Pulse" | string;
}

export interface AiCreditBorrowerSummary {
  slug: string;
  name: string;
  ticker?: string | null;
  bucket: string;
  status_badge: string;
  latest_valuation_b?: number | null;
  arr_or_rev_b?: number | null;
  tracked_debt_b: number;
  fcf_status: string;
  is_custom?: boolean;
}

export interface AiCreditValuationPoint {
  date: string;
  label: string;
  valuation_b: number;
  arr_b?: number | null;
}

export interface AiCreditXbrlQuarter {
  period_end: string;
  form: string;
  revenue_m?: number | null;
  operating_income_m?: number | null;
  operating_margin_pct?: number | null;
  net_income_m?: number | null;
}

export interface AiCreditFormDFiling {
  entity_name: string;
  form: string;
  file_date: string;
  cik: string;
  url: string;
}

export interface AiCreditGateEvaluation {
  passes_gate: boolean;
  stage: "Active Eligible" | "Pipeline / Rumored" | "Below Gate" | string;
  size_floor_b: number;
  checks: {
    size_ok: boolean;
    lender_ok: boolean;
    closed_ok: boolean;
  };
  reasons: string[];
}

export interface AiCreditEmergingEntrant {
  slug: string;
  name: string;
  ticker?: string | null;
  bucket: string;
  detected_amount_b?: number | null;
  detected_lenders: string[];
  is_rumor_only: boolean;
  headline: string;
  source: string;
  published_date: string;
  url: string;
  gate: AiCreditGateEvaluation;
}

export interface AiCreditBorrowerProbeResponse {
  slug: string;
  name: string;
  sec_title?: string | null;
  ticker?: string | null;
  cik?: string | null;
  bucket: string;
  already_tracked: boolean;
  sec_10q_count: number;
  form_d_count: number;
  form_d_filings: AiCreditFormDFiling[];
  xbrl: {
    quarters: AiCreditXbrlQuarter[];
    cash_m?: number | null;
    long_term_debt_m?: number | null;
    bs_period_end?: string | null;
  };
  headlines: AiCreditWireItem[];
  detected_amount_b?: number | null;
  detected_lenders: string[];
  is_rumor_only: boolean;
  gate: AiCreditGateEvaluation;
}

export interface AiCreditPromotePayload {
  name: string;
  slug?: string;
  ticker?: string | null;
  cik?: string | null;
  bucket?: string;
  facility_size_b?: number | null;
  structure?: string;
  pricing_label?: string;
  lenders?: string[];
  is_rumor_only?: boolean;
  valuation_b?: number | null;
  arr_b?: number | null;
  summary?: string;
  source_url?: string;
  headline?: string;
}

export interface AiCreditBorrowerDetailResponse {
  generated_at: string;
  slug: string;
  name: string;
  is_custom?: boolean;
  ticker?: string | null;
  cik?: string | null;
  bucket: string;
  status_badge: string;
  hq: string;
  founded: string;
  ceo: string;
  summary: string;
  latest_valuation_b?: number | null;
  valuation_note: string;
  arr_or_rev_b?: number | null;
  arr_label: string;
  gross_margin_note: string;
  fcf_status: string;
  ndr_note: string;
  valuation_history: AiCreditValuationPoint[];
  ownership_note: string;
  lead_investors: string[];
  strategic_backers: string[];
  why_credit_cares: string;
  credit_metrics: {
    tracked_debt_b: number;
    debt_to_valuation_pct?: number | null;
    debt_to_arr_x?: number | null;
    ev_to_arr_x?: number | null;
    audited_marks_count: number;
    median_mark_cents?: number | null;
    live_price?: number | null;
    live_ret_3m_pct?: number | null;
  };
  xbrl_quarters: AiCreditXbrlQuarter[];
  cash_m?: number | null;
  long_term_debt_m?: number | null;
  bs_period_end?: string | null;
  form_d_filings: AiCreditFormDFiling[];
  deals: AiCreditDeal[];
  bdc_marks: AiCreditBdcMark[];
  edgar_summary?: AiCreditEdgarBorrower | null;
  related_wire: AiCreditWireItem[];
}

export interface AiCreditResponse {
  generated_at: string;
  composite_score: number;
  regime: "Abundant Fuel" | "Selective / Bifurcated" | "Credit Treadmill Stress" | string;
  tone: "bullish" | "neutral" | "bearish" | string;
  verdict: string;
  pillars: AiCreditPillar[];
  signals: AiCreditSignal[];
  volume_summary: {
    total_tracked_b: number;
    deal_count: number;
    stress_deal_count: number;
    bifurcated_deal_count: number;
    buckets: AiCreditBucketStat[];
    structures: AiCreditStructureStat[];
  };
  fred: Record<string, AiCreditFredSeries>;
  baskets: {
    benchmarks: {
      spy_ret_3m_pct?: number | null;
      hyg_ret_3m_pct?: number | null;
      jpm_ret_3m_pct?: number | null;
      ms_ret_3m_pct?: number | null;
    };
    lenders: AiCreditBasketGroup;
    bdcs: AiCreditBasketGroup;
    borrowers: AiCreditBasketGroup;
  };
  lender_matrix: AiCreditLenderRow[];
  deals: AiCreditDeal[];
  deal_wire?: AiCreditWireItem[];
  edgar_filings: AiCreditEdgarBorrower[];
  bdc_marks?: AiCreditBdcMark[];
  bdc_marks_summary?: AiCreditBdcMarksSummary;
  borrower_directory?: AiCreditBorrowerSummary[];
  emerging_entrants?: AiCreditEmergingEntrant[];
  gate_policy?: {
    min_arr_software_b: number;
    min_gpu_or_infra_b: number;
    rule_summary: string;
  };
  glossary: AiCreditGlossaryItem[];
}




