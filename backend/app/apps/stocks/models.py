from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field


class ScoreBreakdownItem(BaseModel):
    pillar: str
    metric: str
    label: str
    raw_value: Optional[Any] = None
    display_value: str
    sub_score: float
    weight_in_pillar: float
    contribution: float


class StockSummary(BaseModel):
    symbol: str
    yahoo_symbol: Optional[str] = None
    name: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    is_benchmark: int = 0
    in_watchlist: int = 1
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    volume: Optional[float] = None
    avg_vol: Optional[float] = None
    prev_close: Optional[float] = None
    open_price: Optional[float] = None
    day_low: Optional[float] = None
    day_high: Optional[float] = None
    week52_low: Optional[float] = None
    week52_high: Optional[float] = None
    market_cap: Optional[float] = None
    pe_fwd: Optional[float] = None
    peg_fwd: Optional[float] = None
    price_to_cf: Optional[float] = None
    eps_growth_fwd: Optional[float] = None
    revenue_fwd: Optional[float] = None
    ebitda_fwd: Optional[float] = None
    eps_estimate: Optional[float] = None
    eps_actual: Optional[float] = None
    perf_3m: Optional[float] = None
    perf_3y: Optional[float] = None
    debt_to_fcf: Optional[float] = None
    total_cash: Optional[float] = None
    lt_debt_to_cap: Optional[float] = None
    beta_24m: Optional[float] = None
    insider_pct: Optional[float] = None
    short_interest: Optional[float] = None
    yield_ttm: Optional[float] = None
    yield_fwd: Optional[float] = None
    yield_4y_avg: Optional[float] = None
    div_rate_ttm: Optional[float] = None
    div_rate_fwd: Optional[float] = None
    payout_ratio: Optional[float] = None
    payout_4y_avg: Optional[float] = None
    div_growth_3y: Optional[float] = None
    div_growth_5y: Optional[float] = None
    div_years_growth: Optional[int] = None
    div_consecutive_years: Optional[int] = None
    ex_div_date: Optional[str] = None
    payout_date: Optional[str] = None
    div_frequency: Optional[str] = None
    rsi_14: Optional[float] = None
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    ema_12: Optional[float] = None
    ema_26: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_hist: Optional[float] = None
    composite_score: Optional[float] = None
    valuation_score: Optional[float] = None
    growth_score: Optional[float] = None
    health_score: Optional[float] = None
    technical_score: Optional[float] = None
    signal_tier: Optional[str] = None
    score_breakdown: List[ScoreBreakdownItem] = Field(default_factory=list)
    top_reasons: List[str] = Field(default_factory=list)
    notes: str = ""
    data_source: str = "snapshot"
    universe_pack: Optional[str] = "sp500"
    next_earnings_date: Optional[str] = None
    score_delta_7d: Optional[float] = None
    rs_vs_spy_3m: Optional[float] = None
    bb_squeeze: Optional[int] = None
    rel_volume: Optional[float] = None
    has_recent_form4: bool = False
    last_updated: Optional[str] = None
    ai_verdict: Optional[str] = None
    ai_conviction: Optional[str] = None
    ai_memo_at: Optional[str] = None
    model_bear_target: Optional[float] = None
    model_base_target: Optional[float] = None
    model_bull_target: Optional[float] = None
    model_upside_pct: Optional[float] = None
    model_asymmetry_rr: Optional[float] = None
    cycle_risk_level: Optional[str] = None
    durability_score: Optional[int] = None
    model_updated_at: Optional[str] = None
    model_pt_is_custom: bool = False
    bargain_score: Optional[int] = None
    knife_status: Optional[str] = None
    knife_label: Optional[str] = None
    recommended_tranche_label: Optional[str] = None
    tactical_top_trigger: Optional[str] = None
    tactical_triggers: List[str] = Field(default_factory=list)


class CandlePoint(BaseModel):
    time: Union[str, int]
    open: float
    high: float
    low: float
    close: float
    volume: float


class IndicatorPoint(BaseModel):
    time: Union[str, int]
    value: Optional[float] = None


class MacdPoint(BaseModel):
    time: Union[str, int]
    macd: Optional[float] = None
    signal: Optional[float] = None
    hist: Optional[float] = None


class ChartSeries(BaseModel):
    period: str
    candles: List[CandlePoint] = Field(default_factory=list)
    sma_20: List[IndicatorPoint] = Field(default_factory=list)
    sma_50: List[IndicatorPoint] = Field(default_factory=list)
    sma_200: List[IndicatorPoint] = Field(default_factory=list)
    ema_12: List[IndicatorPoint] = Field(default_factory=list)
    ema_26: List[IndicatorPoint] = Field(default_factory=list)
    rsi_14: List[IndicatorPoint] = Field(default_factory=list)
    macd: List[MacdPoint] = Field(default_factory=list)
    bb_upper: List[IndicatorPoint] = Field(default_factory=list)
    bb_lower: List[IndicatorPoint] = Field(default_factory=list)


class PerformanceMetrics(BaseModel):
    d1: Optional[float] = None
    w1: Optional[float] = None
    m1: Optional[float] = None
    m3: Optional[float] = None
    m6: Optional[float] = None
    y1: Optional[float] = None
    ytd: Optional[float] = None
    y3: Optional[float] = None


class MovingAverageRow(BaseModel):
    indicator: str
    value: Optional[float] = None
    distance_pct: Optional[float] = None
    slope: Optional[str] = None
    signal: str = "Neutral"


class PriceLevelRow(BaseModel):
    type: str
    level: float
    distance_pct: Optional[float] = None
    touches: int = 1
    strength: str = "Minor"
    confluence: List[str] = Field(default_factory=list)


class TechnicalOverview(BaseModel):
    overall_signal: str = "Neutral"
    buy_signals_pct: Optional[int] = None
    rsi_14: Optional[float] = None
    rsi_label: str = "Neutral"
    macd: Optional[float] = None
    macd_label: str = "Neutral"
    stoch_k: Optional[float] = None
    stoch_label: str = "Neutral"
    atr_14: Optional[float] = None
    atr_pct: Optional[float] = None
    bb_pct: Optional[float] = None
    bb_lower: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_squeeze: Optional[int] = None
    moving_averages: List[MovingAverageRow] = Field(default_factory=list)
    ma_trend: str = "Neutral"
    ma_stack: str = "Mixed"
    ext_from_sma50_pct: Optional[float] = None
    ext_from_sma50_atr: Optional[float] = None
    room_to_run_rr: Optional[float] = None
    support_resistance: List[PriceLevelRow] = Field(default_factory=list)


class ScoreHistoryPoint(BaseModel):
    date: str
    composite_score: float
    price: Optional[float] = None
    signal_tier: Optional[str] = None
    model_base_target: Optional[float] = None


class CompanyOfficer(BaseModel):
    name: str
    title: str = ""


class CompanyProfile(BaseModel):
    company_name: Optional[str] = None
    description: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    website: Optional[str] = None
    headquarters: Optional[str] = None
    country: Optional[str] = None
    employees: Optional[int] = None
    exchange: Optional[str] = None
    quote_type: Optional[str] = None
    ceo: Optional[str] = None
    officers: List[CompanyOfficer] = Field(default_factory=list)
    gross_margin: Optional[float] = None
    operating_margin: Optional[float] = None
    profit_margin: Optional[float] = None
    roe: Optional[float] = None
    roa: Optional[float] = None
    total_revenue: Optional[float] = None
    free_cashflow: Optional[float] = None
    ev_to_ebitda: Optional[float] = None
    price_to_book: Optional[float] = None
    institutional_pct: Optional[float] = None


class StockDetailResponse(BaseModel):
    stock: StockSummary
    chart: ChartSeries
    performance: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    technical_overview: TechnicalOverview = Field(default_factory=TechnicalOverview)
    score_history: List[ScoreHistoryPoint] = Field(default_factory=list)
    company_profile: Optional[CompanyProfile] = None


class NotesUpdate(BaseModel):
    notes: str


class PillarWeights(BaseModel):
    valuation: float = 30
    growth: float = 25
    health: float = 20
    technical: float = 25


class SignalThresholds(BaseModel):
    strong_buy: float = 80
    buy: float = 65
    hold: float = 45


class ScoringRulesSettings(BaseModel):
    sector_relative_valuation: bool = True
    sector_relative_blend: float = Field(default=0.50, ge=0.0, le=1.0)
    pt_alignment_enabled: bool = True
    pt_alignment_max_pts: float = Field(default=5.0, ge=0.0, le=12.0)
    macro_tilt_enabled: bool = True
    macro_tilt_max_pts: float = Field(default=3.0, ge=0.0, le=8.0)
    falling_knife_guard_enabled: bool = True
    falling_knife_penalty_pts: float = Field(default=4.0, ge=0.0, le=10.0)


class GuardrailSettings(BaseModel):
    max_position_pct: float = Field(default=15.0, ge=1.0, le=100.0)
    min_cash_buffer_usd: float = Field(default=0.0, ge=0.0)
    min_rr: float = Field(default=1.5, ge=0.5, le=20.0)
    endgame_cash_months: int = Field(default=24, ge=0, le=120)
    endgame_irmaa_cliff_usd: float = Field(default=212000.0, ge=0.0)


class InvestorProfileSettings(BaseModel):
    permanent_cash_buffer_usd: float = Field(default=250000.0, ge=0.0)
    max_sector_weight_pct: float = Field(default=35.0, ge=5.0, le=100.0)
    target_beta_min: float = Field(default=0.85, ge=0.1, le=3.0)
    target_beta_max: float = Field(default=1.15, ge=0.2, le=3.5)
    min_upside_to_base_pct: float = Field(default=18.0, ge=0.0, le=200.0)
    min_asymmetry_rr: float = Field(default=1.75, ge=0.5, le=15.0)
    max_holdings: int = Field(default=19, ge=3, le=100)
    max_core_weight_pct: float = Field(default=15.0, ge=2.0, le=50.0)
    max_swing_weight_pct: float = Field(default=6.0, ge=1.0, le=35.0)
    min_position_weight_pct: float = Field(default=2.0, ge=0.0, le=15.0)
    cash_buffer_flexible: bool = True
    entry_pacing_style: str = "opportunistic_conviction"
    no_fly_exclusions: List[str] = Field(
        default_factory=lambda: ["No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks"]
    )
    playbook_rules: List[str] = Field(default_factory=list)


class SettingsModel(BaseModel):
    weights: PillarWeights = Field(default_factory=PillarWeights)
    thresholds: SignalThresholds = Field(default_factory=SignalThresholds)
    scoring_rules: ScoringRulesSettings = Field(default_factory=ScoringRulesSettings)
    refresh_interval_minutes: int = 15
    gemini_api_key: Optional[str] = None
    guardrails: GuardrailSettings = Field(default_factory=GuardrailSettings)
    investor_profile: InvestorProfileSettings = Field(default_factory=InvestorProfileSettings)


class ScoredStockBrief(BaseModel):
    symbol: str
    name: Optional[str] = None
    composite_score: float
    signal_tier: str
    price: Optional[float] = None


class CurrentScoringSnapshot(BaseModel):
    preset_label: str = "Custom"
    weights: PillarWeights
    thresholds: SignalThresholds
    scoring_rules: ScoringRulesSettings = Field(default_factory=ScoringRulesSettings)
    refresh_interval_minutes: int = 15
    total_tracked: int = 0
    scored_count: int = 0
    avg_score: Optional[float] = None
    tier_counts: Dict[str, int] = Field(default_factory=dict)
    top_stocks: List[ScoredStockBrief] = Field(default_factory=list)
    last_scored_at: Optional[str] = None
    last_changed_at: Optional[str] = None


class ScoringChangeHistoryItem(BaseModel):
    id: int
    changed_at: str
    preset_label: str
    weights: PillarWeights
    thresholds: SignalThresholds
    scoring_rules: ScoringRulesSettings = Field(default_factory=ScoringRulesSettings)
    refresh_interval_minutes: int = 15
    summary: str = ""
    rescored_count: int = 0
    tier_counts: Dict[str, int] = Field(default_factory=dict)
    avg_score: Optional[float] = None


class ScoringOverviewResponse(BaseModel):
    current: CurrentScoringSnapshot
    history: List[ScoringChangeHistoryItem] = Field(default_factory=list)


class ScoringPreviewRequest(BaseModel):
    weights: PillarWeights = Field(default_factory=PillarWeights)
    thresholds: SignalThresholds = Field(default_factory=SignalThresholds)
    scoring_rules: ScoringRulesSettings = Field(default_factory=ScoringRulesSettings)


class ScoringMoverItem(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    in_portfolio: bool = False
    in_prebuy: bool = False
    old_score: float
    new_score: float
    delta: float
    old_tier: str
    new_tier: str
    tier_changed: bool = False
    calibration_delta: float = 0.0


class ScoringCalibrationPreviewResponse(BaseModel):
    total_scored: int = 0
    avg_score_before: Optional[float] = None
    avg_score_after: Optional[float] = None
    tier_counts_before: Dict[str, int] = Field(default_factory=dict)
    tier_counts_after: Dict[str, int] = Field(default_factory=dict)
    strong_buy_pct_after: float = 0.0
    calibration_health_status: str = "healthy"
    calibration_health_note: str = ""
    portfolio_movers: List[ScoringMoverItem] = Field(default_factory=list)
    prebuy_movers: List[ScoringMoverItem] = Field(default_factory=list)
    top_upgrades: List[ScoringMoverItem] = Field(default_factory=list)
    top_downgrades: List[ScoringMoverItem] = Field(default_factory=list)
    top_after: List[ScoredStockBrief] = Field(default_factory=list)


class ScreenerFilters(BaseModel):
    universe: str = "watchlist"
    min_score: Optional[float] = None
    signal_tier: Optional[str] = None
    max_pe: Optional[float] = None
    max_peg: Optional[float] = None
    min_eps_growth: Optional[float] = None
    max_rsi: Optional[float] = None
    min_pullback_pct: Optional[float] = None
    min_yield: Optional[float] = None
    force_refresh: bool = False


class EarningsQuarter(BaseModel):
    quarter: str
    eps_estimate: Optional[float] = None
    eps_actual: Optional[float] = None
    surprise_pct: Optional[float] = None


class NewsItem(BaseModel):
    title: str
    publisher: str
    link: str
    published_at: Optional[str] = None
    summary: Optional[str] = None


class AnalystTargets(BaseModel):
    target_low: Optional[float] = None
    target_mean: Optional[float] = None
    target_median: Optional[float] = None
    target_high: Optional[float] = None
    analyst_count: Optional[int] = None
    recommendation: Optional[str] = None
    upside_pct: Optional[float] = None


class FinancialPeriodPoint(BaseModel):
    period: str
    revenue: Optional[float] = None
    net_income: Optional[float] = None
    free_cashflow: Optional[float] = None


class DividendEvent(BaseModel):
    date: str
    amount: float


class CatalystsResponse(BaseModel):
    symbol: str
    next_earnings_date: Optional[str] = None
    earnings_history: List[EarningsQuarter] = Field(default_factory=list)
    news: List[NewsItem] = Field(default_factory=list)
    analyst_targets: Optional[AnalystTargets] = None
    company_profile: Optional[CompanyProfile] = None
    financials_annual: List[FinancialPeriodPoint] = Field(default_factory=list)
    financials_quarterly: List[FinancialPeriodPoint] = Field(default_factory=list)
    dividend_events: List[DividendEvent] = Field(default_factory=list)


class CompareRequest(BaseModel):
    symbols: List[str]


class MarketAssetItem(BaseModel):
    symbol: str
    display_symbol: str
    name: str
    category: str
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    perf_1w: Optional[float] = None
    perf_1m: Optional[float] = None
    trend: str = "Neutral"
    sparkline: List[float] = Field(default_factory=list)


class SentimentIndicator(BaseModel):
    key: str
    name: str
    weight: int
    score: int
    sentiment: str
    description: str


class SentimentHistoryRow(BaseModel):
    date: str
    score: int
    sentiment: str
    breadth: int
    highs_lows: int
    momentum: int
    volatility: int


class MarketSentiment(BaseModel):
    score: int
    sentiment: str
    indicators: List[SentimentIndicator] = Field(default_factory=list)
    history: List[SentimentHistoryRow] = Field(default_factory=list)


class MacroSignalItem(BaseModel):
    key: str
    name: str
    value: Optional[float] = None
    display_value: str
    chg_1m: Optional[str] = None
    status: str = "Neutral"
    tone: str = "neutral"
    description: str
    sparkline: List[float] = Field(default_factory=list)


class OpeningTapeSignal(BaseModel):
    session: str = "regular"
    session_label: str = "Regular Session"
    regime: str = "Flat / Mixed"
    tone: str = "neutral"
    headline: str = ""
    avg_futures_pct: Optional[float] = None
    es_change_pct: Optional[float] = None
    nq_change_pct: Optional[float] = None
    ym_change_pct: Optional[float] = None
    rty_change_pct: Optional[float] = None
    lead_index: Optional[str] = None
    drivers: List[str] = Field(default_factory=list)
    updated_at: str = ""


class TacticalSubSignal(BaseModel):
    key: str
    name: str
    weight: int
    score: int
    tone: str = "neutral"
    display_value: str
    status: str
    detail: str


class TacticalHorizonSignal(BaseModel):
    composite_score: int
    regime: str
    tone: str = "neutral"
    horizon_bias: str
    probability_up_pct: int = 50
    tranche_guidance: str = "half_tranche"
    tranche_label: str = "1/2 Tranche"
    headline: str = ""
    action_posture: str = ""
    sub_signals: List[TacticalSubSignal] = Field(default_factory=list)
    updated_at: str = ""


class BargainTriggerBadge(BaseModel):
    key: str
    label: str
    tone: str = "bullish"
    detail: str = ""


class BargainCandidateItem(BaseModel):
    symbol: str
    name: str
    sector: Optional[str] = None
    price: float
    change_pct: Optional[float] = None
    bargain_score: int
    knife_status: str = "pullback_watch"
    knife_label: str = "Pullback Watch"
    recommended_tranche_fraction: float = 0.5
    recommended_tranche_label: str = "1/2 Tranche"
    composite_score: Optional[float] = None
    valuation_score: Optional[float] = None
    health_score: Optional[float] = None
    durability_score: Optional[int] = None
    rsi_14: Optional[float] = None
    pct_vs_sma20: Optional[float] = None
    pct_vs_sma50: Optional[float] = None
    pct_vs_sma200: Optional[float] = None
    drawdown_52w: Optional[float] = None
    clv: Optional[float] = None
    rel_volume: Optional[float] = None
    model_upside_pct: Optional[float] = None
    model_asymmetry_rr: Optional[float] = None
    earnings_days: Optional[int] = None
    is_owned: bool = False
    in_prebuy: bool = False
    in_watchlist: bool = True
    prebuy_target_entry: Optional[float] = None
    triggers: List[BargainTriggerBadge] = Field(default_factory=list)
    summary: str = ""


class SymbolEntryGuard(BaseModel):
    symbol: str
    price: Optional[float] = None
    bargain_score: int = 0
    knife_status: str = "constructive_trend"
    knife_label: str = "Constructive Trend"
    should_warn_full_size: bool = False
    recommended_tranche_fraction: float = 1.0
    recommended_tranche_label: str = "Full Planned Size"
    tactical_regime: str = "Neutral / Two-Way Chop"
    tactical_score: int = 0
    rsi_14: Optional[float] = None
    pct_vs_sma20: Optional[float] = None
    pct_vs_sma50: Optional[float] = None
    pct_vs_sma200: Optional[float] = None
    clv: Optional[float] = None
    earnings_days: Optional[int] = None
    guard_headline: str = ""
    guard_reasons: List[str] = Field(default_factory=list)
    triggers: List[BargainTriggerBadge] = Field(default_factory=list)
    summary: str = ""


class TacticalSignalsResponse(BaseModel):
    tactical_outlook: TacticalHorizonSignal
    bargains: List[BargainCandidateItem] = Field(default_factory=list)
    summary: Dict[str, int] = Field(default_factory=dict)
    symbol_guard: Optional[SymbolEntryGuard] = None
    updated_at: str


class ExtendedQuoteItem(BaseModel):
    symbol: str
    market_state: Optional[str] = None
    regular_price: Optional[float] = None
    regular_prev_close: Optional[float] = None
    regular_change: Optional[float] = None
    regular_change_pct: Optional[float] = None
    ext_session: Optional[str] = None
    ext_price: Optional[float] = None
    ext_change: Optional[float] = None
    ext_change_pct: Optional[float] = None
    updated_at: Optional[str] = None


class ExtendedQuotesResponse(BaseModel):
    quotes: Dict[str, ExtendedQuoteItem] = Field(default_factory=dict)
    updated_at: str


class MacroIndicatorItem(BaseModel):
    key: str
    name: str
    value: Optional[float] = None
    display_value: str
    delta_label: Optional[str] = None
    status: str
    tone: str = "neutral"
    source: str
    as_of: Optional[str] = None
    sparkline: List[float] = Field(default_factory=list)
    why_it_matters: str = ""
    bullish_rule: str = ""
    bearish_rule: str = ""
    lead_time: str = ""


class MacroPillarItem(BaseModel):
    key: str
    name: str
    weight: float
    score: int
    tone: str = "neutral"
    status: str
    summary: str = ""
    indicators: List[MacroIndicatorItem] = Field(default_factory=list)


class MacroPredictionMarketItem(BaseModel):
    source: str
    title: str
    category: str = "Macro"
    probability_pct: Optional[float] = None
    volume_usd: Optional[float] = None
    ticker: Optional[str] = None
    volume_24h_usd: Optional[float] = None
    open_interest_usd: Optional[float] = None
    close_time: Optional[str] = None
    subtitle: Optional[str] = None


class MacroCftcPositionItem(BaseModel):
    key: str
    label: str
    report_date: Optional[str] = None
    open_interest: int = 0
    lev_net_pct: float = 0.0
    am_net_pct: float = 0.0
    lev_chg_4w: float = 0.0
    am_chg_4w: float = 0.0


class MacroDivergenceItem(BaseModel):
    id: str
    severity: str = "warning"
    title: str
    detail: str
    action_hash: Optional[str] = None
    action_label: Optional[str] = None


class MacroHistoryPoint(BaseModel):
    market_date_et: str
    captured_at: str
    composite_score: int
    quadrant: str
    drift_target: Optional[str] = None
    regime_label: str
    liquidity_score: Optional[int] = None
    credit_score: Optional[int] = None
    growth_score: Optional[int] = None
    positioning_score: Optional[int] = None
    cross_asset_score: Optional[int] = None


class MacroActionPosture(BaseModel):
    quadrant: str
    regime_label: str
    tone: str = "neutral"
    equity_exposure_band: str = ""
    cash_posture: str = ""
    entry_rule: str = ""
    exit_rule: str = ""
    tranche_modifier: float = 1.0
    buy_hurdle_delta_pct: float = 0.0
    favored_sectors: List[str] = Field(default_factory=list)
    headwind_sectors: List[str] = Field(default_factory=list)
    historical_examples: str = ""
    education_summary: str = ""


class MacroHorizonResponse(BaseModel):
    generated_at: str
    market_date_et: str
    composite_score: int
    tone: str = "neutral"
    quadrant: str
    regime_label: str
    growth_axis: int = 0
    inflation_axis: int = 0
    growth_momentum: int = 0
    inflation_momentum: int = 0
    drift_target: str = "Goldilocks"
    drift_label: str = ""
    pillars: List[MacroPillarItem] = Field(default_factory=list)
    divergences: List[MacroDivergenceItem] = Field(default_factory=list)
    briefcase_geo_pulse: Dict[str, Any] = Field(default_factory=dict)
    prediction_markets: List[MacroPredictionMarketItem] = Field(default_factory=list)
    cftc_positioning: List[MacroCftcPositionItem] = Field(default_factory=list)
    oecd_cli: Dict[str, Any] = Field(default_factory=dict)
    fedwatch: Optional[Dict[str, Any]] = None
    fx_ecb: Optional[Dict[str, Any]] = None
    internal_pulse: Dict[str, Any] = Field(default_factory=dict)
    labor_pulse: Optional[Dict[str, Any]] = None
    action_posture: MacroActionPosture
    playbooks: List[MacroActionPosture] = Field(default_factory=list)
    history: List[MacroHistoryPoint] = Field(default_factory=list)


class MacroAiForecastResponse(BaseModel):
    headline: str
    regime_conviction: str = "Moderate"
    outlook_30_90d: str
    bull_case: str
    base_case: str
    bear_case: str
    key_triggers_to_watch: List[str] = Field(default_factory=list)
    entry_exit_playbook: str = ""
    favored_themes: List[str] = Field(default_factory=list)
    market_date_et: str = ""
    quadrant: str = ""
    composite_score: int = 0
    model_used: str = ""
    generated_at: str = ""


class MarketsOverviewResponse(BaseModel):
    futures: List[MarketAssetItem] = Field(default_factory=list)
    indices: List[MarketAssetItem] = Field(default_factory=list)
    europe: List[MarketAssetItem] = Field(default_factory=list)
    asia: List[MarketAssetItem] = Field(default_factory=list)
    fx_rates: List[MarketAssetItem] = Field(default_factory=list)
    crypto: List[MarketAssetItem] = Field(default_factory=list)
    commodities: List[MarketAssetItem] = Field(default_factory=list)
    sectors: List[MarketAssetItem] = Field(default_factory=list)
    macro_signals: List[MacroSignalItem] = Field(default_factory=list)
    sentiment: MarketSentiment
    opening_tape: Optional[OpeningTapeSignal] = None
    tactical_outlook: Optional[TacticalHorizonSignal] = None
    updated_at: str


class MarketChartResponse(BaseModel):
    symbol: str
    chart: ChartSeries
    performance: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    technical_overview: TechnicalOverview = Field(default_factory=TechnicalOverview)


class WsjArticle(BaseModel):
    title: str
    link: str
    summary: Optional[str] = None
    published_at: Optional[str] = None
    category: str
    publisher: str = "WSJ"
    tickers: List[str] = Field(default_factory=list)
    relevance_tier: Optional[str] = None
    relevance_score: Optional[int] = None
    relevance_reason: Optional[str] = None
    matched_sectors: List[str] = Field(default_factory=list)
    date_unknown: bool = False


class NewsFeedResponse(BaseModel):
    articles: List[WsjArticle] = Field(default_factory=list)
    categories: List[str] = Field(default_factory=list)
    sources: List[str] = Field(default_factory=list)
    updated_at: str


class YouTubeChannel(BaseModel):
    channel_id: str
    name: str
    handle: Optional[str] = None
    category: str = "Macro & Markets"
    added_at: str


class YouTubeChannelCreate(BaseModel):
    channel_input: str
    category: str = "Macro & Markets"


class YouTubeAnalysis(BaseModel):
    video_id: str
    title: str
    channel_name: Optional[str] = None
    published_at: Optional[str] = None
    thumbnail_url: Optional[str] = None
    video_url: str
    stance: str = "Neutral"
    summary: str = ""
    thesis: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    valuation_notes: List[str] = Field(default_factory=list)
    tickers: List[str] = Field(default_factory=list)
    transcript_excerpt: Optional[str] = None
    model_used: Optional[str] = None
    analyzed_at: str


class YouTubeVideoItem(BaseModel):
    video_id: str
    title: str
    channel_id: str
    channel_name: str
    category: str = "Macro & Markets"
    published_at: Optional[str] = None
    thumbnail_url: Optional[str] = None
    video_url: str
    description: Optional[str] = None
    tickers: List[str] = Field(default_factory=list)
    analysis: Optional[YouTubeAnalysis] = None


class YouTubeFeedResponse(BaseModel):
    channels: List[YouTubeChannel] = Field(default_factory=list)
    videos: List[YouTubeVideoItem] = Field(default_factory=list)
    updated_at: str
    has_gemini_key: bool = False


class YouTubeAnalyzeRequest(BaseModel):
    url: str
    force_refresh: bool = False
    local_only: bool = False


class AiBriefRequest(BaseModel):
    force_refresh: bool = False
    local_only: bool = False
    lens: str = "balanced"


class PreBuyAiRankRequest(AiBriefRequest):
    include_portfolio: bool = True


class LocalTickerSignal(BaseModel):
    symbol: str
    stance: str = "Neutral"
    catalyst: str = ""
    risk_flag: str = ""
    summary: str = ""


class LocalWatchlistDigestResponse(BaseModel):
    headline: str
    ticker_signals: List[LocalTickerSignal] = Field(default_factory=list)
    top_action_items: List[str] = Field(default_factory=list)
    tickers_scanned: int = 0
    model_used: str = ""
    generated_at: str
    cached: bool = False


class BriefActionCall(BaseModel):
    action: str = "Watch"
    symbol: Optional[str] = None
    rationale: str


class BriefIntradayUpdate(BaseModel):
    id: str
    session_label: str
    generated_at: str
    headline: str
    regime: str = "Neutral"
    regime_shifted: bool = False
    previous_regime: Optional[str] = None
    what_changed: List[str] = Field(default_factory=list)
    action_calls: List[BriefActionCall] = Field(default_factory=list)
    featured_tickers: List[str] = Field(default_factory=list)
    snapshot: Optional[Dict[str, Any]] = None
    deltas_vs_baseline: Optional[Dict[str, Any]] = None
    model_used: str = ""


class MorningBriefResponse(BaseModel):
    headline: str
    regime: str = "Neutral"
    macro_summary: str
    key_themes: List[str] = Field(default_factory=list)
    watchlist_highlights: List[str] = Field(default_factory=list)
    risks_to_watch: List[str] = Field(default_factory=list)
    featured_tickers: List[str] = Field(default_factory=list)
    bargain_highlights: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str
    market_date_et: Optional[str] = None
    session_label: Optional[str] = None
    action_calls: List[BriefActionCall] = Field(default_factory=list)
    portfolio_pulse: Optional[str] = None
    baseline_snapshot: Optional[Dict[str, Any]] = None
    updates: List[BriefIntradayUpdate] = Field(default_factory=list)
    current_headline: Optional[str] = None
    current_regime: Optional[str] = None
    last_updated_at: Optional[str] = None


class StockMemoResponse(BaseModel):
    symbol: str
    verdict: str = "Hold / Watch"
    conviction: str = "Medium"
    lens: str = "balanced"
    executive_summary: str
    bull_case: List[str] = Field(default_factory=list)
    bear_case: List[str] = Field(default_factory=list)
    catalyst_watch: List[str] = Field(default_factory=list)
    entry_timing: str = ""
    conflict_reconciliation: str = ""
    signal_conflicts: Optional[Dict[str, Any]] = None
    model_used: str
    generated_at: str


class CopilotMessage(BaseModel):
    role: str
    content: str


class CopilotRequest(BaseModel):
    question: str
    history: List[CopilotMessage] = Field(default_factory=list)
    active_symbol: Optional[str] = None


class CopilotResponse(BaseModel):
    answer: str
    tickers: List[str] = Field(default_factory=list)
    follow_ups: List[str] = Field(default_factory=list)
    model_used: str


class PortfolioHoldingCreate(BaseModel):
    symbol: str
    shares: float
    avg_cost: float
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    target_weight_pct: Optional[float] = None
    sleeve: str = "core"
    adjust_cash: bool = False
    notes: str = ""


class PortfolioHoldingUpdate(BaseModel):
    shares: float
    avg_cost: float
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    target_weight_pct: Optional[float] = None
    sleeve: Optional[str] = None
    adjust_cash: bool = False
    execution_price: Optional[float] = None
    notes: str = ""


class HoldingSleeveUpdate(BaseModel):
    sleeve: str = "core"


class PortfolioTradeRequest(BaseModel):
    action: str  # "buy" | "sell"
    shares: float
    price: float
    adjust_cash: bool = True
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    target_weight_pct: Optional[float] = None
    notes: str = ""
    exit_tag: str = ""


class PortfolioAutoPlanLevelsRequest(BaseModel):
    symbol: Optional[str] = None
    atr_multiplier: float = Field(default=2.0, ge=1.0, le=4.0)
    overwrite: bool = False


class PortfolioCashUpdate(BaseModel):
    cash: float
    cash_apy_pct: Optional[float] = None


class PortfolioCashFlowRequest(BaseModel):
    action: str  # "deposit" | "withdraw" | "set"
    amount: float
    notes: str = ""


class PortfolioTransactionItem(BaseModel):
    id: int
    symbol: Optional[str] = None
    action: str
    shares_delta: float = 0.0
    price: Optional[float] = None
    cash_delta: float = 0.0
    realized_pnl: Optional[float] = None
    notes: str = ""
    exit_tag: str = ""
    created_at: str


class PortfolioTransactionMetaUpdate(BaseModel):
    exit_tag: Optional[str] = None
    notes: Optional[str] = None


class ClosedTradeItem(BaseModel):
    tx_id: int
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    action: str
    closed_at: str
    shares_sold: float
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    cost_basis: Optional[float] = None
    proceeds: Optional[float] = None
    realized_pnl: Optional[float] = None
    realized_return_pct: Optional[float] = None
    days_held: Optional[int] = None
    still_held: bool = False
    current_price: Optional[float] = None
    since_sold_pct: Optional[float] = None
    since_sold_dollar_impact: Optional[float] = None
    exit_verdict: Optional[str] = None
    reentry_badge: Optional[str] = None
    composite_score: Optional[float] = None
    model_base_target: Optional[float] = None
    model_bear_target: Optional[float] = None
    exit_tag: str = ""
    notes: str = ""


class ClosedTradeTagSummary(BaseModel):
    tag: str
    count: int
    winners: int
    losers: int
    win_rate_pct: Optional[float] = None
    total_realized_pnl: float = 0.0
    avg_since_sold_pct: Optional[float] = None


class ClosedTradesScorecardResponse(BaseModel):
    timeframe: str = "all"
    trade_count: int = 0
    winners_count: int = 0
    losers_count: int = 0
    breakeven_count: int = 0
    win_rate_pct: Optional[float] = None
    total_realized_pnl: float = 0.0
    gross_wins: float = 0.0
    gross_losses: float = 0.0
    profit_factor: Optional[float] = None
    avg_winner_pct: Optional[float] = None
    avg_loser_pct: Optional[float] = None
    avg_days_held: Optional[float] = None
    good_exits_count: int = 0
    left_on_table_count: int = 0
    net_exit_timing_dollars: float = 0.0
    reentry_count: int = 0
    by_exit_tag: List[ClosedTradeTagSummary] = Field(default_factory=list)
    trades: List[ClosedTradeItem] = Field(default_factory=list)


class PortfolioDividendEvent(BaseModel):
    symbol: str
    name: Optional[str] = None
    shares: float
    ex_div_date: Optional[str] = None
    payout_date: Optional[str] = None
    div_frequency: Optional[str] = None
    div_rate_fwd: Optional[float] = None
    yield_fwd: Optional[float] = None
    annual_dividend: float = 0.0
    est_next_payout: float = 0.0
    days_until_ex: Optional[int] = None


class PortfolioHoldingItem(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    shares: float
    avg_cost: float
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    target_weight_pct: Optional[float] = None
    sleeve: str = "core"
    weight_drift_pct: Optional[float] = None
    rebalance_delta_usd: Optional[float] = None
    stop_distance_pct: Optional[float] = None
    target_distance_pct: Optional[float] = None
    risk_flags: List[str] = Field(default_factory=list)
    no_fly_matches: List[str] = Field(default_factory=list)
    notes: str = ""
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    change_1w_pct: Optional[float] = None
    sparkline_1w: List[float] = Field(default_factory=list)
    market_value: float
    bargain_score: Optional[int] = None
    knife_status: Optional[str] = None
    knife_label: Optional[str] = None
    recommended_tranche_label: Optional[str] = None
    tactical_top_trigger: Optional[str] = None
    tactical_triggers: List[str] = Field(default_factory=list)
    model_pt_summary: Optional[str] = None
    cost_basis: float
    total_pnl: float
    total_pnl_pct: Optional[float] = None
    day_pnl: float
    day_pnl_pct: Optional[float] = None
    intraday_basis: bool = False
    weight_pct: float
    annual_dividend: float
    yield_fwd: Optional[float] = None
    ex_div_date: Optional[str] = None
    payout_date: Optional[str] = None
    div_frequency: Optional[str] = None
    beta_24m: Optional[float] = None
    composite_score: Optional[float] = None
    signal_tier: Optional[str] = None
    score_delta_7d: Optional[float] = None
    rsi_14: Optional[float] = None
    next_earnings_date: Optional[str] = None
    ai_verdict: Optional[str] = None
    ai_conviction: Optional[str] = None
    ai_memo_at: Optional[str] = None
    model_bear_target: Optional[float] = None
    model_base_target: Optional[float] = None
    model_bull_target: Optional[float] = None
    model_upside_pct: Optional[float] = None
    model_asymmetry_rr: Optional[float] = None
    cycle_risk_level: Optional[str] = None
    durability_score: Optional[int] = None
    model_updated_at: Optional[str] = None
    model_pt_is_custom: bool = False
    model_pt_summary: Optional[str] = None
    meets_buy_hurdle: Optional[bool] = None
    hurdle_note: Optional[str] = None
    macro_sector_stance: Optional[str] = None
    market_state: Optional[str] = None
    ext_session: Optional[str] = None
    ext_price: Optional[float] = None
    ext_change: Optional[float] = None
    ext_change_pct: Optional[float] = None
    ext_pnl: Optional[float] = None
    updated_at: str


class PortfolioMacroAlignment(BaseModel):
    quadrant: str
    composite_score: Optional[int] = None
    regime_label: Optional[str] = None
    drift_label: Optional[str] = None
    equity_exposure_band: str = ""
    cash_posture: Optional[str] = None
    tranche_modifier: Optional[float] = None
    buy_hurdle_delta_pct: Optional[float] = None
    target_min_pct: float = 60.0
    target_max_pct: float = 85.0
    invested_pct: float = 0.0
    cash_weight_pct: float = 0.0
    exposure_status: str = "in_band"
    tailwind_weight_pct: float = 0.0
    headwind_weight_pct: float = 0.0
    neutral_weight_pct: float = 0.0
    tailwind_count: int = 0
    headwind_count: int = 0
    neutral_count: int = 0


class PortfolioSummaryResponse(BaseModel):
    holdings: List[PortfolioHoldingItem] = Field(default_factory=list)
    cash: float = 0.0
    cash_apy_pct: float = 3.25
    annual_cash_interest: float = 0.0
    total_annual_income: float = 0.0
    equities_value: float = 0.0
    total_value: float = 0.0
    total_cost: float = 0.0
    day_pnl: float = 0.0
    day_pnl_pct: Optional[float] = None
    equities_day_pnl_pct: Optional[float] = None
    total_pnl: float = 0.0
    total_pnl_pct: Optional[float] = None
    realized_pnl_total: float = 0.0
    total_return_with_realized: float = 0.0
    annual_dividend: float = 0.0
    portfolio_yield: Optional[float] = None
    weighted_score: Optional[float] = None
    weighted_beta: Optional[float] = None
    sector_weights: List[Dict[str, Any]] = Field(default_factory=list)
    concentration_hhi: float = 0.0
    max_position_weight_pct: float = 0.0
    bear_case_value: float = 0.0
    bear_case_drawdown_pct: Optional[float] = None
    base_case_value: float = 0.0
    base_case_upside_pct: Optional[float] = None
    stress_spy_down_15_pnl: float = 0.0
    upcoming_dividends: List[PortfolioDividendEvent] = Field(default_factory=list)
    recent_transactions: List[PortfolioTransactionItem] = Field(default_factory=list)
    extended_session: Optional[str] = None
    extended_pnl: Optional[float] = None
    extended_pnl_pct: Optional[float] = None
    extended_quote_count: int = 0
    extended_updated_at: Optional[str] = None
    quote_date: Optional[str] = None
    market_state: Optional[str] = None
    prepre_rollover: bool = False
    day_pnl_label: str = "Day's Change"
    permanent_cash_buffer_usd: float = 0.0
    deployable_cash_usd: float = 0.0
    max_sector_weight_pct: float = 35.0
    sector_cap_breaches: List[str] = Field(default_factory=list)
    target_beta_min: float = 0.85
    target_beta_max: float = 1.15
    beta_band_status: Optional[str] = None
    max_holdings: int = 19
    holdings_cap_status: Optional[str] = None
    max_core_weight_pct: float = 15.0
    max_swing_weight_pct: float = 6.0
    min_position_weight_pct: float = 2.0
    cash_buffer_flexible: bool = True
    position_cap_breaches: List[str] = Field(default_factory=list)
    sub_floor_positions: List[str] = Field(default_factory=list)
    no_fly_breaches: List[str] = Field(default_factory=list)
    macro_alignment: Optional[PortfolioMacroAlignment] = None


class PortfolioHistoryPoint(BaseModel):
    date: str
    total_value: float
    equities_value: float
    cash: float
    portfolio_return_pct: float = 0.0
    spy_return_pct: Optional[float] = None
    source: str = "backfill"


class PortfolioHistoryResponse(BaseModel):
    period: str = "3M"
    mode: str = "auto"
    points: List[PortfolioHistoryPoint] = Field(default_factory=list)
    portfolio_return_pct: Optional[float] = None
    spy_return_pct: Optional[float] = None
    alpha_vs_spy_pct: Optional[float] = None
    max_drawdown_pct: Optional[float] = None
    twr_pct: Optional[float] = None
    mwr_irr_pct: Optional[float] = None
    net_external_cash_flow: Optional[float] = None
    snapshot_count: int = 0
    updated_at: str


class PortfolioCorrelationPair(BaseModel):
    symbol_a: str
    symbol_b: str
    correlation: float


class PortfolioCorrelationResponse(BaseModel):
    symbols: List[str] = Field(default_factory=list)
    matrix: List[List[Optional[float]]] = Field(default_factory=list)
    pairs: List[PortfolioCorrelationPair] = Field(default_factory=list)
    high_overlap_pairs: List[PortfolioCorrelationPair] = Field(default_factory=list)
    lookback_days: int = 90
    updated_at: str


class PortfolioAiReviewResponse(BaseModel):
    grade: str = "B"
    summary: str
    risks: List[str] = Field(default_factory=list)
    trim_candidates: List[str] = Field(default_factory=list)
    add_ideas: List[str] = Field(default_factory=list)
    action_tickers: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class NewsDigestResponse(BaseModel):
    tone: str = "Mixed"
    previous_tone: Optional[str] = None
    summary: str
    top_stories: List[str] = Field(default_factory=list)
    catalyst_highlights: List[str] = Field(default_factory=list)
    tickers: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class PeerCompareAiRequest(BaseModel):
    symbols: List[str]
    force_refresh: bool = False


class PeerVerdictItem(BaseModel):
    symbol: str
    role: str
    takeaway: str


class PeerCompareAiResponse(BaseModel):
    symbols: List[str]
    top_pick: str
    headline: str
    executive_summary: str
    peer_verdicts: List[PeerVerdictItem] = Field(default_factory=list)
    key_differentiators: List[str] = Field(default_factory=list)
    risks_and_tradeoffs: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class InsiderTransactionItem(BaseModel):
    symbol: str
    company_name: str
    insider_name: str
    insider_title: str = ""
    action: str = "Other"
    transaction_code: str = ""
    transaction_date: Optional[str] = None
    filed_at: Optional[str] = None
    shares: Optional[float] = None
    price: Optional[float] = None
    value: Optional[float] = None
    shares_after: Optional[float] = None
    filing_url: Optional[str] = None
    in_watchlist: bool = False
    is_owned: bool = False
    source: str = "SEC EDGAR"


class InsiderFeedResponse(BaseModel):
    transactions: List[InsiderTransactionItem] = Field(default_factory=list)
    total_filings: int = 0
    buy_count: int = 0
    sell_count: int = 0
    buy_value: float = 0.0
    sell_value: float = 0.0
    watchlist_matches: int = 0
    portfolio_matches: int = 0
    updated_at: str = ""


class PreBuyItemUpsert(BaseModel):
    symbol: str
    stage: str = "ready"
    sleeve: str = "core"
    target_entry: Optional[float] = None
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    planned_amount: Optional[float] = None
    notes: str = ""


class PreBuyItemUpdate(BaseModel):
    stage: Optional[str] = None
    sleeve: Optional[str] = None
    target_entry: Optional[float] = None
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    planned_amount: Optional[float] = None
    notes: Optional[str] = None


class PreBuyPromoteRequest(BaseModel):
    shares: float
    avg_cost: float
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    notes: str = ""
    deduct_cash: bool = True
    keep_in_prebuy: bool = False
    next_entry_step_pct: Optional[float] = Field(default=None, ge=0.0, le=25.0)


class PreBuyAutoPlanRequest(BaseModel):
    symbol: Optional[str] = None
    sizing_mode: str = "portfolio_pct"
    portfolio_pct: float = Field(default=2.0, ge=0.1, le=25.0)
    risk_pct: float = Field(default=0.75, ge=0.1, le=10.0)
    fixed_usd: float = Field(default=15000.0, ge=100.0, le=1000000.0)
    overwrite: bool = False


class StockAlertItem(BaseModel):
    id: str
    symbol: str
    category: str
    severity: str = "opportunity"
    title: str
    detail: str
    metric_label: Optional[str] = None
    action_tab: str = "detail"


class StockAlertsResponse(BaseModel):
    alerts: List[StockAlertItem] = Field(default_factory=list)
    critical_count: int = 0
    warning_count: int = 0
    opportunity_count: int = 0
    total_count: int = 0
    updated_at: str


class PreBuyItemView(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    stage: str = "ready"
    sleeve: str = "core"
    target_entry: Optional[float] = None
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    planned_amount: Optional[float] = None
    notes: str = ""
    tranches_filled: int = 0
    initial_planned_amount: Optional[float] = None
    price: Optional[float] = None
    change: Optional[float] = None
    change_pct: Optional[float] = None
    change_1w_pct: Optional[float] = None
    sparkline_1w: List[float] = Field(default_factory=list)
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    composite_score: Optional[float] = None
    signal_tier: Optional[str] = None
    score_delta_7d: Optional[float] = None
    rsi_14: Optional[float] = None
    pe_fwd: Optional[float] = None
    peg_fwd: Optional[float] = None
    yield_fwd: Optional[float] = None
    beta_24m: Optional[float] = None
    next_earnings_date: Optional[str] = None
    in_portfolio: bool = False
    pct_to_entry: Optional[float] = None
    in_buy_zone: bool = False
    near_buy_zone: bool = False
    reward_risk: Optional[float] = None
    est_shares: Optional[float] = None
    earnings_days: Optional[int] = None
    earnings_soon: bool = False
    days_staged: int = 0
    is_stale: bool = False
    stale_reason: Optional[str] = None
    knife_status: Optional[str] = None
    knife_label: Optional[str] = None
    bargain_score: Optional[int] = None
    recommended_tranche_fraction: Optional[float] = None
    recommended_tranche_label: Optional[str] = None
    should_warn_full_size: bool = False
    ai_verdict: Optional[str] = None
    ai_conviction: Optional[str] = None
    ai_memo_at: Optional[str] = None
    model_bear_target: Optional[float] = None
    model_base_target: Optional[float] = None
    model_bull_target: Optional[float] = None
    model_upside_pct: Optional[float] = None
    model_asymmetry_rr: Optional[float] = None
    cycle_risk_level: Optional[str] = None
    durability_score: Optional[int] = None
    model_updated_at: Optional[str] = None
    model_pt_is_custom: bool = False
    model_pt_summary: Optional[str] = None
    meets_buy_hurdle: Optional[bool] = None
    hurdle_note: Optional[str] = None
    no_fly_matches: List[str] = Field(default_factory=list)
    market_state: Optional[str] = None
    ext_session: Optional[str] = None
    ext_price: Optional[float] = None
    ext_change: Optional[float] = None
    ext_change_pct: Optional[float] = None
    ext_in_buy_zone: bool = False
    ext_near_buy_zone: bool = False
    ext_pct_to_entry: Optional[float] = None
    macro_sector_stance: Optional[str] = None
    added_at: str
    updated_at: str


class PreBuyDiscoveryCandidate(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    price: Optional[float] = None
    change_pct: Optional[float] = None
    composite_score: Optional[float] = None
    signal_tier: Optional[str] = None
    bargain_score: int = 0
    knife_status: str = "pullback_watch"
    knife_label: str = "Pullback Watch"
    recommended_tranche_label: Optional[str] = None
    model_upside_pct: Optional[float] = None
    model_asymmetry_rr: Optional[float] = None
    headline_reason: str = ""


class PreBuySummaryResponse(BaseModel):
    items: List[PreBuyItemView] = Field(default_factory=list)
    total_count: int = 0
    ready_count: int = 0
    pullback_count: int = 0
    researching_count: int = 0
    in_buy_zone_count: int = 0
    near_buy_zone_count: int = 0
    stale_count: int = 0
    earnings_warning_count: int = 0
    portfolio_cash: float = 0.0
    permanent_cash_buffer_usd: float = 0.0
    deployable_cash_usd: float = 0.0
    min_upside_to_base_pct: float = 18.0
    min_asymmetry_rr: float = 1.75
    total_planned_amount: float = 0.0
    cash_remaining_after_plan: float = 0.0
    extended_session: Optional[str] = None
    extended_in_buy_zone_count: int = 0
    extended_near_buy_zone_count: int = 0
    extended_updated_at: Optional[str] = None
    tactical_regime: Optional[str] = None
    tactical_score: Optional[int] = None
    macro_regime: Optional[str] = None
    macro_quadrant: Optional[str] = None
    macro_score: Optional[int] = None
    macro_entry_posture: Optional[str] = None
    no_fly_count: int = 0
    holdings_count: int = 0
    max_holdings: int = 19
    holdings_cap_status: str = "ok"
    max_core_weight_pct: float = 15.0
    max_swing_weight_pct: float = 6.0
    min_position_weight_pct: float = 2.0
    max_sector_weight_pct: float = 35.0
    cash_buffer_flexible: bool = True
    discovery_candidates: List[PreBuyDiscoveryCandidate] = Field(default_factory=list)


class SwapFundingLegInput(BaseModel):
    symbol: str
    mode: Literal["full_exit", "trim"] = "full_exit"
    shares: Optional[float] = Field(default=None, ge=0.0)
    trim_usd: Optional[float] = Field(default=None, ge=0.0)
    price: Optional[float] = Field(default=None, gt=0.0)


class PortfolioSwapSimulateRequest(BaseModel):
    buy_symbol: str
    buy_amount_usd: Optional[float] = Field(default=None, ge=0.0)
    buy_shares: Optional[float] = Field(default=None, ge=0.0)
    buy_price: Optional[float] = Field(default=None, gt=0.0)
    buy_sleeve: str = "core"
    funding_legs: List[SwapFundingLegInput] = Field(default_factory=list)


class SwapWarningItem(BaseModel):
    code: str
    severity: Literal["critical", "warning", "info"] = "warning"
    title: str
    detail: str


class SwapSuggestedCandidate(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    sleeve: str = "core"
    shares: float
    price: float
    market_value: float
    weight_pct: float
    cap_pct: float
    composite_score: Optional[float] = None
    model_upside_pct: Optional[float] = None
    macro_sector_stance: Optional[str] = None
    no_fly_matches: List[str] = Field(default_factory=list)
    recommended_mode: Literal["full_exit", "trim"] = "full_exit"
    recommended_trim_shares: Optional[float] = None
    recommended_trim_usd: Optional[float] = None
    reason: str


class SwapFundingLegPreview(BaseModel):
    symbol: str
    mode: str
    held_shares: float
    sell_shares: float
    remaining_shares: float
    price: float
    proceeds_usd: float
    realized_pnl_usd: float
    weight_before_pct: float
    weight_after_pct: float
    sector: str = "Other"


class PortfolioSwapSimulateResponse(BaseModel):
    buy_symbol: str
    buy_name: Optional[str] = None
    buy_sector: Optional[str] = None
    buy_sleeve: str = "core"
    buy_price: float = 0.0
    buy_shares: float = 0.0
    buy_cost_usd: float = 0.0
    buy_already_held: bool = False
    buy_composite_score: Optional[float] = None
    buy_model_upside_pct: Optional[float] = None
    buy_macro_sector_stance: Optional[str] = None
    buy_no_fly_matches: List[str] = Field(default_factory=list)
    funding_legs: List[SwapFundingLegPreview] = Field(default_factory=list)
    total_proceeds_usd: float = 0.0
    net_cash_delta_usd: float = 0.0
    estimated_realized_pnl_usd: float = 0.0
    holdings_count_before: int = 0
    holdings_count_after: int = 0
    max_holdings: int = 19
    cash_before: float = 0.0
    cash_after: float = 0.0
    cash_buffer_usd: float = 250000.0
    cash_buffer_flexible: bool = True
    deployable_cash_before: float = 0.0
    deployable_cash_after: float = 0.0
    buy_weight_before_pct: float = 0.0
    buy_weight_after_pct: float = 0.0
    buy_cap_pct: float = 15.0
    min_position_weight_pct: float = 2.0
    buy_sector_weight_before_pct: float = 0.0
    buy_sector_weight_after_pct: float = 0.0
    max_sector_weight_pct: float = 35.0
    weighted_beta_before: Optional[float] = None
    weighted_beta_after: Optional[float] = None
    target_beta_min: float = 0.85
    target_beta_max: float = 1.15
    weighted_score_before: Optional[float] = None
    weighted_score_after: Optional[float] = None
    tailwind_weight_before_pct: float = 0.0
    tailwind_weight_after_pct: float = 0.0
    headwind_weight_before_pct: float = 0.0
    headwind_weight_after_pct: float = 0.0
    warnings: List[SwapWarningItem] = Field(default_factory=list)
    suggested_full_exits: List[SwapSuggestedCandidate] = Field(default_factory=list)
    suggested_trims: List[SwapSuggestedCandidate] = Field(default_factory=list)


class PortfolioSwapExecuteRequest(BaseModel):
    buy_symbol: str
    buy_shares: float = Field(gt=0.0)
    buy_price: float = Field(ge=0.0)
    buy_sleeve: str = "core"
    stop_loss: Optional[float] = None
    price_target: Optional[float] = None
    notes: str = ""
    adjust_cash: bool = True
    remove_from_prebuy: bool = True
    funding_legs: List[SwapFundingLegInput] = Field(default_factory=list)


class PortfolioSwapExecuteResponse(BaseModel):
    portfolio: PortfolioSummaryResponse
    prebuy: PreBuySummaryResponse
    summary: str
    sold_symbols: List[str] = Field(default_factory=list)
    trimmed_symbols: List[str] = Field(default_factory=list)
    buy_symbol: str
    net_cash_delta_usd: float = 0.0
    realized_pnl_usd: float = 0.0


class PreBuyPromoteResponse(BaseModel):
    prebuy: PreBuySummaryResponse
    portfolio: PortfolioSummaryResponse


class PreBuyPromoteOutcome(BaseModel):
    symbol: str
    stage: str = "ready"
    staged_target_entry: Optional[float] = None
    exec_price: float
    current_price: Optional[float] = None
    shares: float
    deployed_amount: float
    tranche_num: int = 1
    kept_in_prebuy: bool = False
    slippage_pct: Optional[float] = None
    return_pct: Optional[float] = None
    promoted_at: str


class PreBuyScorecardResponse(BaseModel):
    total_promotions: int = 0
    win_rate_pct: Optional[float] = None
    avg_return_pct: Optional[float] = None
    avg_slippage_pct: Optional[float] = None
    best_symbol: Optional[str] = None
    outcomes: List[PreBuyPromoteOutcome] = Field(default_factory=list)


class PreBuyTradeImpactResponse(BaseModel):
    symbol: str
    sector: Optional[str] = None
    trade_amount: float
    current_portfolio_value: float = 0.0
    current_cash: float = 0.0
    projected_cash: float = 0.0
    projected_cash_pct: float = 0.0
    current_sector_weight_pct: float = 0.0
    projected_sector_weight_pct: float = 0.0
    projected_position_weight_pct: float = 0.0
    same_sector_holdings: List[str] = Field(default_factory=list)
    current_beta: Optional[float] = None
    projected_beta: Optional[float] = None
    top_correlated_symbol: Optional[str] = None
    top_correlation: Optional[float] = None
    warnings: List[str] = Field(default_factory=list)


class PreBuyAiRankItem(BaseModel):
    rank: int
    symbol: str
    action: str = "Buy Now"
    suggested_allocation: Optional[float] = None
    rationale: str = ""
    risk_flag: str = ""
    source: str = "prebuy"
    in_portfolio: bool = False
    in_prebuy: bool = True
    current_weight_pct: Optional[float] = None
    prev_rank: Optional[int] = None
    prev_action: Optional[str] = None
    rank_delta: Optional[int] = None
    is_new_pick: bool = False
    action_changed: bool = False


class PreBuyAiRankResponse(BaseModel):
    headline: str
    summary: str
    ranked_picks: List[PreBuyAiRankItem] = Field(default_factory=list)
    portfolio_fit_notes: List[str] = Field(default_factory=list)
    cash_plan: str = ""
    model_used: str
    generated_at: str
    include_portfolio: bool = False
    previous_generated_at: Optional[str] = None
    brief_regime: Optional[str] = None
    tactical_regime: Optional[str] = None
    tactical_score: Optional[int] = None


class SecFilingItem(BaseModel):
    accession_number: str
    form: str
    filing_date: str
    report_date: Optional[str] = None
    primary_document: str = ""
    description: str = ""
    is_earnings_release: bool = False
    filing_url: str
    index_url: str
    has_summary: bool = False


class FilingBriefResponse(BaseModel):
    symbol: str
    accession_number: str
    form: str
    filing_date: Optional[str] = None
    headline: str
    tone: str = "Neutral"
    executive_summary: str
    key_metrics: List[str] = Field(default_factory=list)
    guidance_updates: List[str] = Field(default_factory=list)
    segment_highlights: List[str] = Field(default_factory=list)
    risk_flags: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class SecFilingsResponse(BaseModel):
    symbol: str
    cik: Optional[str] = None
    filings: List[SecFilingItem] = Field(default_factory=list)
    latest_brief: Optional[FilingBriefResponse] = None
    updated_at: str


class SecFilingSummarizeRequest(BaseModel):
    accession_number: str
    form: str
    primary_document: str = ""
    filing_url: str
    filing_date: Optional[str] = None
    force_refresh: bool = False
    local_only: bool = False


class SecQuarterlyFilingFeedItem(BaseModel):
    symbol: str
    company_name: str = ""
    cik: Optional[str] = None
    accession_number: str
    form: str
    form_group: str = "10-Q"
    filing_date: str
    filed_at: Optional[str] = None
    report_date: Optional[str] = None
    primary_document: str = ""
    description: str = ""
    filing_url: str
    index_url: str
    source: str = "book"
    is_owned: bool = False
    in_prebuy: bool = False
    in_watchlist: bool = False
    has_summary: bool = False
    summary_tone: Optional[str] = None
    summary_headline: Optional[str] = None
    has_diff: bool = False
    risk_drift: Optional[str] = None


class SecQuarterlyFilingsFeedResponse(BaseModel):
    filings: List[SecQuarterlyFilingFeedItem] = Field(default_factory=list)
    total_filings: int = 0
    count_10q: int = 0
    count_10k: int = 0
    portfolio_matches: int = 0
    prebuy_matches: int = 0
    watchlist_matches: int = 0
    analyzed_count: int = 0
    updated_at: str = ""


class EarningsCallAnalyzeRequest(BaseModel):
    transcript_text: Optional[str] = None
    youtube_url: Optional[str] = None
    quarter_label: Optional[str] = None
    force_refresh: bool = False


class EarningsCallAnalysisResponse(BaseModel):
    symbol: str
    quarter_label: str = ""
    source_type: str = "transcript"
    source_url: Optional[str] = None
    management_tone: str = "Constructive"
    headline: str
    executive_summary: str
    guidance_highlights: List[str] = Field(default_factory=list)
    qa_pushback: List[str] = Field(default_factory=list)
    key_quotes: List[str] = Field(default_factory=list)
    bullish_signals: List[str] = Field(default_factory=list)
    red_flags: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class EarningsCallSearchResult(BaseModel):
    video_id: str
    title: str
    channel_name: str = ""
    published_text: str = ""
    duration_text: str = ""
    duration_seconds: Optional[int] = None
    view_count_text: str = ""
    thumbnail_url: str
    video_url: str
    inferred_quarter: Optional[str] = None
    is_likely_call: bool = False
    match_score: int = 0


class EarningsCallSearchResponse(BaseModel):
    symbol: str
    query: str
    search_url: str
    results: List[EarningsCallSearchResult] = Field(default_factory=list)


class OfficialYouTubeChannelResponse(BaseModel):
    symbol: str
    channel_url: Optional[str] = None
    channel_handle: Optional[str] = None
    channel_id: Optional[str] = None
    channel_name: Optional[str] = None
    is_followed: bool = False
    source: str = "none"
    search_url: str


class ConsensusTrajectory(BaseModel):
    cur_year_eps: Optional[float] = None
    next_year_eps: Optional[float] = None
    cur_year_eps_growth: Optional[float] = None
    next_year_eps_growth: Optional[float] = None
    cur_year_rev_growth: Optional[float] = None
    next_year_rev_growth: Optional[float] = None
    eps_deceleration_pp: Optional[float] = None
    rev_deceleration_pp: Optional[float] = None
    eps_rev_30d_pct: Optional[float] = None
    eps_rev_90d_pct: Optional[float] = None
    next_year_rev_90d_pct: Optional[float] = None
    up_30d: Optional[int] = None
    down_30d: Optional[int] = None
    analyst_count: Optional[int] = None
    revision_trend: str = "Unavailable"


class CycleHistoryPoint(BaseModel):
    year: str
    revenue: Optional[float] = None
    gross_margin: Optional[float] = None
    operating_margin: Optional[float] = None
    fcf: Optional[float] = None
    fcf_margin: Optional[float] = None
    rev_yoy: Optional[float] = None


class CycleValuationMetrics(BaseModel):
    source: str = "none"
    years_analyzed: int = 0
    current_op_margin: Optional[float] = None
    median_op_margin: Optional[float] = None
    op_margin_vs_median_bps: Optional[float] = None
    current_gross_margin: Optional[float] = None
    peak_gross_margin: Optional[float] = None
    gross_margin_off_peak_bps: Optional[float] = None
    forward_pe: Optional[float] = None
    normalized_pe: Optional[float] = None
    cycle_pe_premium_pct: Optional[float] = None
    history: List[CycleHistoryPoint] = Field(default_factory=list)


class BalanceSheetSignals(BaseModel):
    rev_yoy_trajectory: List[Dict[str, Any]] = Field(default_factory=list)
    rev_accel_delta: Optional[float] = None
    inventory_yoy: Optional[float] = None
    receivables_yoy: Optional[float] = None
    latest_rev_yoy: Optional[float] = None
    inv_vs_rev_spread: Optional[float] = None
    rec_vs_rev_spread: Optional[float] = None
    fcf_to_net_income: Optional[float] = None
    capex_to_revenue: Optional[float] = None


class EcosystemProxyItem(BaseModel):
    symbol: str
    name: str
    latest_capex: Optional[float] = None
    capex_yoy: Optional[float] = None
    capex_to_revenue: Optional[float] = None
    fcf_margin: Optional[float] = None


class EcosystemCapexContext(BaseModel):
    ecosystem_id: str
    ecosystem_name: str
    role_description: str
    signal: str
    summary: str
    aggregate_capex: Optional[float] = None
    aggregate_capex_yoy: Optional[float] = None
    avg_capex_intensity: Optional[float] = None
    proxies: List[EcosystemProxyItem] = Field(default_factory=list)


class DurabilityFlag(BaseModel):
    id: str
    label: str
    tone: str = "amber"
    title: str


class PriceTargetAnchor(BaseModel):
    id: str
    name: str
    implied_price: float
    weight_pct: float
    summary: str


class PriceTargetHistoryPoint(BaseModel):
    date: str
    price: Optional[float] = None
    bear_target: Optional[float] = None
    base_target: Optional[float] = None
    bull_target: Optional[float] = None
    weighting_regime: Optional[str] = None
    confidence: Optional[str] = None
    discount_rate: Optional[float] = None
    signal_alignment: Optional[str] = None


class PriceTargetModel(BaseModel):
    current_price: float
    bear_target: float
    base_target: float
    bull_target: float
    upside_to_base_pct: float
    downside_to_bear_pct: float
    upside_to_bull_pct: float
    asymmetry_rr: Optional[float] = None
    wall_street_target: Optional[float] = None
    vs_wall_street_pct: Optional[float] = None
    wall_street_low: Optional[float] = None
    wall_street_high: Optional[float] = None
    ws_dispersion_pct: Optional[float] = None
    peer_median_pe: float
    peer_median_pcf: Optional[float] = None
    peer_group_scope: str = "Sector"
    discount_rate: float
    risk_free_rate: Optional[float] = None
    macro_rate_source: Optional[str] = None
    volatility_band_scale: Optional[float] = None
    technical_bear_note: Optional[str] = None
    signal_alignment: str = "Neutral"
    conviction_score: int = 50
    signal_notes: List[str] = Field(default_factory=list)
    confidence: str = "Medium"
    weighting_regime: str = "Balanced"
    methodology_summary: str = ""
    anchors: List[PriceTargetAnchor] = Field(default_factory=list)
    is_custom: bool = False
    algo_base_target: Optional[float] = None
    custom_updated_at: Optional[str] = None
    custom_note: Optional[str] = None
    override_group: Optional[str] = None
    accounting_lens: Optional[str] = None
    moat_score: Optional[float] = None
    pure_quant_target: Optional[float] = None
    evidence_delta_usd: Optional[float] = None
    evidence_delta_pct: Optional[float] = None
    evidence_adjustments: List[Dict[str, Any]] = Field(default_factory=list)
    reverse_dcf: Optional[Dict[str, Any]] = None
    cross_checks: Optional[Dict[str, Any]] = None
    valuation_regime_flag: Optional[str] = None
    peak_cycle_haircut_applied: Optional[bool] = None
    cyclical_adjustment_note: Optional[str] = None


class ValuationBatchRequest(BaseModel):
    symbols: Optional[List[str]] = None
    limit: Optional[int] = None
    force_refresh: bool = False
    stale_days: Optional[int] = None


class ValuationUpgradeStatusResponse(BaseModel):
    running: bool
    total: int
    completed: int
    succeeded: int
    failed: int
    current_symbol: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    cancelled: bool = False
    remaining_baseline_count: int = 0
    stale_cycle_count: int = 0


class UniversePackInfo(BaseModel):
    id: str
    label: str
    description: str
    total_symbols: int
    seeded_count: int
    hydrated_count: int
    is_etf: bool = False


class StockDurabilityResponse(BaseModel):
    symbol: str
    durability_score: int
    cycle_risk_level: str
    summary_notes: List[str] = Field(default_factory=list)
    watchout_flags: List[DurabilityFlag] = Field(default_factory=list)
    consensus: ConsensusTrajectory
    cycle_valuation: CycleValuationMetrics
    balance_sheet: BalanceSheetSignals
    ecosystem_capex: Optional[EcosystemCapexContext] = None
    price_target: Optional[PriceTargetModel] = None
    target_history: List[PriceTargetHistoryPoint] = Field(default_factory=list)
    updated_at: str


class SecFilingDiffRequest(BaseModel):
    form: str = "10-Q"
    force_refresh: bool = False
    local_only: bool = False


class SecFilingDiffResponse(BaseModel):
    symbol: str
    form: str
    current_filing_date: str
    prior_filing_date: str
    current_accession: str
    prior_accession: str
    current_url: str
    prior_url: str
    headline: str
    risk_drift: str = "Stable"
    executive_summary: str
    demand_and_backlog_shifts: List[str] = Field(default_factory=list)
    margin_and_pricing_shifts: List[str] = Field(default_factory=list)
    customer_concentration_changes: List[str] = Field(default_factory=list)
    new_risk_factors: List[str] = Field(default_factory=list)
    removed_or_eased_risks: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str


class GuardrailPlanInput(BaseModel):
    entry_usd: float
    stop_usd: float
    target_usd: float
    min_rr_bps: int = Field(default=15000, ge=0)


class GuardrailEndgameInput(BaseModel):
    cash_reserve_usd: float
    annual_spend_usd: float = Field(ge=0)
    min_cash_months: int = Field(default=24, ge=0)
    projected_magi_usd: float = Field(default=0.0, ge=0)
    roth_conversion_usd: float = Field(default=0.0, ge=0)
    irmaa_cliff_usd: float = Field(default=212000.0, ge=0)


class GuardrailVerifyRequest(BaseModel):
    symbol: str = "PORTFOLIO"
    use_live_portfolio: bool = False
    cash_usd: Optional[float] = None
    portfolio_total_usd: Optional[float] = None
    existing_position_usd: Optional[float] = None
    trade_amount_usd: float = Field(default=0.0, ge=0)
    max_position_bps: Optional[int] = Field(default=None, ge=0, le=10000)
    min_cash_buffer_usd: Optional[float] = Field(default=None, ge=0)
    plan: Optional[GuardrailPlanInput] = None
    endgame: Optional[GuardrailEndgameInput] = None
    use_live_endgame: bool = False
    min_cash_months: Optional[int] = Field(default=None, ge=0)
    irmaa_cliff_usd: Optional[float] = Field(default=None, ge=0)


class GuardrailViolationItem(BaseModel):
    rule: str
    message: str
    theorem_ref: str


class GuardrailVerifyResponse(BaseModel):
    passed: bool
    engine: str
    violations: List[GuardrailViolationItem] = Field(default_factory=list)
    checked_sections: List[str] = Field(default_factory=list)
    inputs_cents: Dict[str, Any] = Field(default_factory=dict)
    audited_year: Optional[int] = None
    audited_primary_age: Optional[int] = None


class GuardrailTheoremInfo(BaseModel):
    name: str
    domain: str
    summary: str


class GuardrailStatusResponse(BaseModel):
    engine: str
    binary_available: bool
    binary_path: Optional[str] = None
    proved_theorems: List[GuardrailTheoremInfo] = Field(default_factory=list)


class PtMetricCandidate(BaseModel):
    label: str
    value: float
    source: str
    note: str = ""


class PtMetricField(BaseModel):
    value: Optional[float] = None
    source: str = "Unavailable"
    note: str = ""
    candidates: List[PtMetricCandidate] = Field(default_factory=list)


class PtPeerGroupOption(BaseModel):
    key: str
    label: str
    scope: str
    count: int = 0
    median_pe: float = 20.0
    median_pcf: float = 15.0
    median_ev_ebitda: float = 14.0
    median_ev_sales: float = 4.0
    median_p_tbv: float = 1.8


class PtMethodInput(BaseModel):
    id: str
    label: str
    enabled: bool = True
    weight: float = Field(default=25.0, ge=0.0, le=100.0)
    target_multiple: Optional[float] = Field(default=None, ge=0.0, le=200.0)


class PtDcfInputs(BaseModel):
    accounting_lens: str = "operating_owner_dcf"
    metric_label: str = "EPS"
    metric0: float = 0.0
    g0_pct: float = 8.0
    g_term_pct: float = 3.0
    decay: float = 0.72
    hurdle_pct: float = 9.5
    oe_conv: float = 0.85
    exit_reinv_keep: float = 0.80
    bv0: Optional[float] = None
    roe0_pct: Optional[float] = None
    payout_ratio: Optional[float] = None
    cur_opm_pct: Optional[float] = None
    target_opm_pct: Optional[float] = None
    disabled_evidence_ids: List[str] = Field(default_factory=list)
    evidence_items: List[Dict[str, Any]] = Field(default_factory=list)


class PtSotpSegment(BaseModel):
    id: str
    name: str
    metric_type: Literal["revenue", "ebit", "ebitda", "fcf"] = "revenue"
    value_b: float = Field(default=0.0, ge=0.0)
    multiple: float = Field(default=5.0, ge=0.0, le=200.0)
    enabled: bool = True
    note: str = ""


class PtBuilderInputs(BaseModel):
    valuation_mode: Literal["dcf_evidence", "sotp", "multiples"] = "multiples"
    dcf_inputs: Optional[PtDcfInputs] = None
    sotp_segments: List[PtSotpSegment] = Field(default_factory=list)
    shares_out_m: Optional[float] = None
    override_group: Optional[str] = None
    cyclical_haircut_pct: float = Field(default=0.0, ge=0.0, le=60.0)
    mos_discount_pct: float = Field(default=0.0, ge=0.0, le=50.0)
    haircut_note: str = ""
    thesis_note: str = ""
    fcf_per_share: Optional[float] = None
    fcf_source: str = "Unavailable"
    ntm_eps: Optional[float] = None
    eps_source: str = "Unavailable"
    ebitda_per_share: Optional[float] = None
    ebitda_source: str = "Unavailable"
    revenue_per_share: Optional[float] = None
    revenue_source: str = "Unavailable"
    tbv_per_share: Optional[float] = None
    tbv_source: str = "Unavailable"
    subtract_sbc_from_fcf: bool = False
    sbc_per_share: Optional[float] = None
    net_debt_per_share: float = 0.0
    street_target: Optional[float] = None
    methods: List[PtMethodInput] = Field(default_factory=list)
    bear_spread_pct: float = Field(default=20.0, ge=5.0, le=60.0)
    bull_spread_pct: float = Field(default=22.0, ge=5.0, le=80.0)
    manual_bear_pt: Optional[float] = None
    manual_bull_pt: Optional[float] = None


class PtMethodResult(BaseModel):
    id: str
    label: str
    enabled: bool = True
    available: bool = False
    input_value: Optional[float] = None
    input_source: str = "Unavailable"
    target_multiple: Optional[float] = None
    implied_price: Optional[float] = None
    raw_weight: float = 0.0
    effective_weight_pct: float = 0.0
    formula_text: str = ""
    unavailable_reason: Optional[str] = None


class PtWaterfallStep(BaseModel):
    id: str
    label: str
    value: Optional[float] = None
    delta: Optional[float] = None
    delta_pct: Optional[float] = None
    note: str = ""


class PtExceptionFlag(BaseModel):
    code: str
    severity: str = "info"
    title: str
    detail: str
    action_hint: Optional[str] = None
    action_meta: Optional[Dict[str, Any]] = None


class PtImpliedExpectations(BaseModel):
    implied_exit_multiple: Optional[float] = None
    primary_lens_label: str = ""
    implied_1y_delta_for_spot_pct: Optional[float] = None
    implied_3y_cagr_for_hurdle_pct: Optional[float] = None
    consensus_fwd_growth_pct: Optional[float] = None
    verdict: str = "Unavailable"
    summary: str = ""


class PtSensitivityCell(BaseModel):
    growth_delta_pct: float
    multiple_delta: float
    pt: Optional[float] = None
    upside_pct: Optional[float] = None
    zone: str = "na"


class PtSensitivityMatrix(BaseModel):
    growth_deltas: List[float] = Field(default_factory=list)
    multiple_deltas: List[float] = Field(default_factory=list)
    cells: List[List[PtSensitivityCell]] = Field(default_factory=list)


class PtArchetypePreset(BaseModel):
    key: str
    label: str
    description: str
    methods: List[PtMethodInput] = Field(default_factory=list)
    recommended_bear_spread_pct: float = 20.0
    recommended_bull_spread_pct: float = 22.0


class PtBuilderOutput(BaseModel):
    current_price: float
    raw_blended_pt: Optional[float] = None
    after_haircut_pt: Optional[float] = None
    final_base_pt: Optional[float] = None
    bear_pt: Optional[float] = None
    bull_pt: Optional[float] = None
    upside_to_base_pct: Optional[float] = None
    downside_to_bear_pct: Optional[float] = None
    upside_to_bull_pct: Optional[float] = None
    asymmetry_rr: Optional[float] = None
    suggested_entry_low: Optional[float] = None
    suggested_entry_high: Optional[float] = None
    hurdle_max_buy_price: Optional[float] = None
    hurdle_min_upside_pct: float = 18.0
    hurdle_min_rr: float = 1.75
    hurdle_limiting_factor: Optional[str] = None
    hurdle_gap_pct: Optional[float] = None
    hurdle_clears_now: bool = False
    vs_algo_pct: Optional[float] = None
    vs_street_pct: Optional[float] = None
    expectations: Optional[PtImpliedExpectations] = None
    methods: List[PtMethodResult] = Field(default_factory=list)
    waterfall: List[PtWaterfallStep] = Field(default_factory=list)
    exceptions: List[PtExceptionFlag] = Field(default_factory=list)
    sensitivity: PtSensitivityMatrix = Field(default_factory=PtSensitivityMatrix)
    valuation_mode: str = "multiples"
    dcf_pure_quant_pt: Optional[float] = None
    dcf_evidence_delta_usd: Optional[float] = None
    sotp_total_ev_b: Optional[float] = None
    sotp_equity_b: Optional[float] = None
    reverse_dcf: Optional[Dict[str, Any]] = None


class PtBuilderContextResponse(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    current_price: float
    market_cap: Optional[float] = None
    pe_fwd: Optional[float] = None
    price_to_cf: Optional[float] = None
    eps_growth_fwd: Optional[float] = None
    ebitda_growth_fwd: Optional[float] = None
    beta_24m: Optional[float] = None
    durability_score: Optional[int] = None
    cycle_risk_level: Optional[str] = None
    is_custom_published: bool = False
    custom_updated_at: Optional[str] = None
    fundamentals_fetched_at: Optional[str] = None
    auto_hydrated: bool = False
    live_refresh_warning: Optional[str] = None
    algo_pt: Optional[Dict[str, Any]] = None
    algo_haircut_pct: float = 0.0
    detected_archetype_key: str = "compounder_garp"
    detected_archetype_label: str = "Compounder / GARP"
    detected_archetype_reason: str = ""
    archetype_presets: List[PtArchetypePreset] = Field(default_factory=list)
    macro_quadrant: Optional[str] = None
    macro_sector_stance: Optional[str] = None
    macro_mos_suggested_pct: float = 0.0
    macro_mos_reason: str = ""
    street_low: Optional[float] = None
    street_high: Optional[float] = None
    street_analyst_count: Optional[int] = None
    sbc_per_share: Optional[float] = None
    sbc_pct_of_fcf: Optional[float] = None
    multiple_anchors: Dict[str, Dict[str, Optional[float]]] = Field(default_factory=dict)
    raw_peer_group: PtPeerGroupOption
    peer_groups: List[PtPeerGroupOption] = Field(default_factory=list)
    metrics: Dict[str, PtMetricField] = Field(default_factory=dict)
    net_debt_per_share: float = 0.0
    net_debt_source: str = "Neutral (0)"
    inputs: PtBuilderInputs
    preview: PtBuilderOutput


class PtCalibrationAuditItem(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    price: Optional[float] = None
    in_portfolio: bool = False
    in_prebuy: bool = False
    is_custom: bool = False
    model_base_target: Optional[float] = None
    street_target: Optional[float] = None
    vs_street_pct: Optional[float] = None
    days_since_update: Optional[int] = None
    flags: List[str] = Field(default_factory=list)
    severity: str = "warning"
    summary: str = ""


class PtCustomSummaryItem(BaseModel):
    symbol: str
    name: Optional[str] = None
    sector: Optional[str] = None
    price: Optional[float] = None
    bear_pt: float
    final_base_pt: float
    bull_pt: float
    upside_pct: Optional[float] = None
    asymmetry_rr: Optional[float] = None
    override_group: Optional[str] = None
    cyclical_haircut_pct: float = 0.0
    mos_discount_pct: float = 0.0
    haircut_note: str = ""
    thesis_note: str = ""
    updated_at: str


class PtPublishRequest(BaseModel):
    inputs: PtBuilderInputs


class PtPreviewRequest(BaseModel):
    symbol: str
    inputs: PtBuilderInputs


class FinraShortDayItem(BaseModel):
    date: str
    short_volume: int
    short_exempt_volume: int = 0
    total_volume: int
    short_ratio_pct: float
    short_exempt_pct: float = 0.0


class FinraShortFlowResponse(BaseModel):
    symbol: str
    available: bool = False
    status: str = "no_data"
    source: str = "FINRA RegSHO Daily"
    fetched_at: Optional[str] = None
    cached: bool = False
    latest_date: Optional[str] = None
    latest_short_ratio_pct: Optional[float] = None
    latest_short_volume: Optional[int] = None
    latest_short_exempt_volume: Optional[int] = None
    latest_total_volume: Optional[int] = None
    avg_5d_pct: Optional[float] = None
    avg_20d_pct: Optional[float] = None
    trend_delta_pct: Optional[float] = None
    elevated_days_5d: int = 0
    yahoo_short_interest_pct: Optional[float] = None
    regime: str = "No RegSHO Data"
    tone: str = "neutral"
    summary: str = ""
    days: List[FinraShortDayItem] = Field(default_factory=list)
    error: Optional[str] = None


class PortfolioCsvImportRequest(BaseModel):
    csv_text: str
    mode: Literal["upsert", "replace"] = "upsert"
    adjust_cash: bool = False


class PortfolioCsvImportResponse(BaseModel):
    imported_count: int
    skipped_count: int
    warnings: List[str] = Field(default_factory=list)
    summary: PortfolioSummaryResponse


class RetailBuzzItem(BaseModel):
    rank: int
    ticker: str
    name: str
    mentions: int = 0
    upvotes: int = 0
    rank_24h_ago: Optional[int] = None
    mentions_24h_ago: int = 0
    mention_ratio_24h: Optional[float] = None
    mention_delta_pct: Optional[float] = None
    rank_change: int = 0
    crowding_level: str = "Active Buzz"
    tone: str = "neutral"
    in_watchlist: bool = False
    in_portfolio: bool = False


class RetailBuzzFeedResponse(BaseModel):
    available: bool = False
    status: str = "empty"
    source: str = "ApeWisdom (Reddit)"
    fetched_at: Optional[str] = None
    cached: bool = False
    total_ranked: int = 0
    items: List[RetailBuzzItem] = Field(default_factory=list)
    error: Optional[str] = None


class SymbolRetailBuzzResponse(BaseModel):
    symbol: str
    available: bool = False
    trending: bool = False
    cached: bool = False
    fetched_at: Optional[str] = None
    item: Optional[RetailBuzzItem] = None
    summary: str = ""


class FinnhubRecommendationMonth(BaseModel):
    period: str
    strong_buy: int = 0
    buy: int = 0
    hold: int = 0
    sell: int = 0
    strong_sell: int = 0
    total: int = 0
    buy_pct: float = 0.0


class FinnhubInsiderMonth(BaseModel):
    period: str
    year: int
    month: int
    change: int = 0
    mspr: float = 0.0


class FinnhubPulseResponse(BaseModel):
    symbol: str
    configured: bool = False
    available: bool = False
    status: str = "unconfigured"
    source: str = "Finnhub"
    fetched_at: Optional[str] = None
    cached: bool = False
    latest_buy_pct: Optional[float] = None
    prior_buy_pct: Optional[float] = None
    buy_pct_drift: Optional[float] = None
    total_analysts: int = 0
    revision_trend: str = "Stable"
    recommendations: List[FinnhubRecommendationMonth] = Field(default_factory=list)
    latest_mspr: Optional[float] = None
    avg_3m_mspr: Optional[float] = None
    net_share_change_3m: Optional[int] = None
    insider_stance: str = "Neutral"
    insider_sentiment: List[FinnhubInsiderMonth] = Field(default_factory=list)
    summary: str = ""
    error: Optional[str] = None




