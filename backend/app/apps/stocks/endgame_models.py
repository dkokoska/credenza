from typing import List, Literal, Optional
from pydantic import BaseModel, Field


AccountType = Literal["taxable", "traditional", "roth", "hsa", "cash"]
AccountOwner = Literal["primary", "spouse", "joint"]
WithdrawalStrategy = Literal["tax_smart", "traditional_first", "proportional"]
StressRegime = Literal["none", "year1_crash", "stagflation_1966", "dotcom_2000", "gfc_2008"]


class EndgameAccount(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    account_type: AccountType = "taxable"
    owner: AccountOwner = "joint"
    balance: float = Field(default=0.0, ge=0)
    cost_basis_pct: float = Field(default=70.0, ge=0, le=100)
    annual_contribution: float = Field(default=0.0, ge=0)
    employer_match: float = Field(default=0.0, ge=0)
    expected_return_pct: Optional[float] = Field(default=None, ge=-20, le=30)
    dividend_yield_pct: float = Field(default=1.8, ge=0, le=20)
    sync_with_alpha: bool = False


class EndgameIncomeStream(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    annual_amount: float = Field(default=0.0, ge=0)
    start_age: int = Field(default=62, ge=18, le=105)
    end_age: int = Field(default=95, ge=18, le=110)
    inflation_adjusted: bool = True
    taxable: bool = True


class EndgameMilestone(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    primary_age: int = Field(default=65, ge=18, le=110)
    amount: float = Field(default=0.0)  # positive = expense, negative = windfall
    inflation_adjusted: bool = True


class EndgamePlan(BaseModel):
    # Household (Married Filing Jointly)
    primary_name: str = Field(default="Partner A", min_length=1, max_length=60)
    primary_age: int = Field(default=45, ge=18, le=100)
    primary_retire_age: int = Field(default=60, ge=25, le=100)
    primary_life_expectancy: int = Field(default=92, ge=50, le=110)

    spouse_name: str = Field(default="Partner B", min_length=1, max_length=60)
    spouse_age: int = Field(default=44, ge=18, le=100)
    spouse_retire_age: int = Field(default=60, ge=25, le=100)
    spouse_life_expectancy: int = Field(default=94, ge=50, le=110)

    filing_status: Literal["mfj"] = "mfj"
    state_tax_rate_pct: float = Field(default=4.5, ge=0, le=15)

    # Accounts, Additional Income & One-Time Milestones
    accounts: List[EndgameAccount] = Field(default_factory=list)
    income_streams: List[EndgameIncomeStream] = Field(default_factory=list)
    milestones: List[EndgameMilestone] = Field(default_factory=list)

    # Dual Social Security
    primary_ss_fra_monthly: float = Field(default=3200.0, ge=0, le=10000)
    primary_ss_claim_age: int = Field(default=67, ge=62, le=70)
    spouse_ss_fra_monthly: float = Field(default=2600.0, ge=0, le=10000)
    spouse_ss_claim_age: int = Field(default=67, ge=62, le=70)
    ss_cola_pct: float = Field(default=2.4, ge=0, le=10)

    # Dual Fixed-Benefit Pensions (default start at age 62, 0% fixed COLA)
    primary_pension_monthly: float = Field(default=0.0, ge=0, le=50000)
    primary_pension_start_age: int = Field(default=62, ge=40, le=80)
    primary_pension_cola_pct: float = Field(default=0.0, ge=0, le=10)
    primary_pension_survivor_pct: float = Field(default=50.0, ge=0, le=100)
    spouse_pension_monthly: float = Field(default=0.0, ge=0, le=50000)
    spouse_pension_start_age: int = Field(default=62, ge=40, le=80)
    spouse_pension_cola_pct: float = Field(default=0.0, ge=0, le=10)
    spouse_pension_survivor_pct: float = Field(default=50.0, ge=0, le=100)

    # Primary Home & Downsizing / Buy-Sell
    home_current_value: float = Field(default=0.0, ge=0, le=50000000)
    home_cost_basis: float = Field(default=0.0, ge=0, le=50000000)
    home_mortgage_balance: float = Field(default=0.0, ge=0, le=50000000)
    home_mortgage_rate_pct: float = Field(default=4.5, ge=0, le=15)
    home_mortgage_years_left: int = Field(default=15, ge=0, le=40)
    home_appreciation_pct: float = Field(default=3.0, ge=-5, le=15)
    home_downsize_enabled: bool = False
    home_downsize_age: int = Field(default=65, ge=25, le=105)
    home_replacement_price_today: float = Field(default=0.0, ge=0, le=50000000)
    home_selling_cost_pct: float = Field(default=6.0, ge=0, le=15)
    home_buy_closing_cost_pct: float = Field(default=2.0, ge=0, le=10)
    home_annual_expense_delta_today: float = Field(default=0.0, ge=-100000, le=200000)

    # Spending & Healthcare Phases (in Today's $)
    base_annual_spending: float = Field(default=110000.0, ge=0)
    go_go_multiplier: float = Field(default=1.08, ge=0.3, le=2.0)
    slow_go_age: int = Field(default=75, ge=55, le=100)
    slow_go_multiplier: float = Field(default=0.90, ge=0.3, le=2.0)
    no_go_age: int = Field(default=85, ge=60, le=105)
    no_go_multiplier: float = Field(default=0.80, ge=0.3, le=2.0)
    pre65_healthcare_per_person: float = Field(default=9500.0, ge=0, le=60000)
    medicare_per_person: float = Field(default=4200.0, ge=0, le=40000)

    # Return, Withdrawal & Monte Carlo Assumptions
    inflation_pct: float = Field(default=2.6, ge=0, le=12)
    pre_retire_return_pct: float = Field(default=8.0, ge=-5, le=20)
    post_retire_return_pct: float = Field(default=6.4, ge=-5, le=20)
    return_volatility_pct: float = Field(default=12.5, ge=0, le=40)
    swr_pct: float = Field(default=4.0, ge=1.0, le=10.0)
    withdrawal_strategy: WithdrawalStrategy = "tax_smart"
    mc_trials: int = Field(default=1000, ge=200, le=2500)
    stress_year1_crash_pct: float = Field(default=0.0, ge=-70, le=0)

    # Roth Conversion Optimizer, Spending Guardrails & Historical Stress Regimes
    roth_conversion_bracket_pct: float = Field(default=0.0, ge=0, le=37)
    roth_conversion_end_age: int = Field(default=72, ge=55, le=80)
    guardrails_enabled: bool = False
    guardrails_cut_pct: float = Field(default=10.0, ge=0, le=35)
    guardrails_raise_pct: float = Field(default=5.0, ge=0, le=20)
    stress_regime: StressRegime = "none"


class EndgameYearRow(BaseModel):
    year: int
    primary_age: int
    spouse_age: int
    phase: str

    # Real (Today's $)
    contributions_real: float
    dividend_income_real: float
    ss_income_real: float
    pension_income_real: float = 0.0
    other_income_real: float
    spending_real: float
    healthcare_real: float
    milestones_real: float
    rmd_real: float
    taxes_real: float
    portfolio_withdrawal_real: float
    roth_conversion_real: float = 0.0
    magi_real: float = 0.0
    irmaa_tier: int = 0
    irmaa_surcharge_real: float = 0.0
    taxable_end_real: float
    traditional_end_real: float
    roth_end_real: float
    hsa_end_real: float
    cash_end_real: float
    total_end_real: float
    home_equity_real: float = 0.0
    home_cash_event_real: float = 0.0

    # Nominal (Future $)
    contributions_nominal: float
    dividend_income_nominal: float
    ss_income_nominal: float
    pension_income_nominal: float = 0.0
    other_income_nominal: float
    spending_nominal: float
    healthcare_nominal: float
    milestones_nominal: float
    rmd_nominal: float
    taxes_nominal: float
    portfolio_withdrawal_nominal: float
    roth_conversion_nominal: float = 0.0
    irmaa_surcharge_nominal: float = 0.0
    taxable_end_nominal: float
    traditional_end_nominal: float
    roth_end_nominal: float
    hsa_end_nominal: float
    cash_end_nominal: float
    total_end_nominal: float
    home_equity_nominal: float = 0.0
    home_cash_event_nominal: float = 0.0

    effective_tax_rate_pct: float
    depleted: bool = False


class EndgameMonteCarloPoint(BaseModel):
    year: int
    primary_age: int
    p10_real: float
    p25_real: float
    p50_real: float
    p75_real: float
    p90_real: float
    p10_nominal: float
    p25_nominal: float
    p50_nominal: float
    p75_nominal: float
    p90_nominal: float


class EndgameMonteCarloSummary(BaseModel):
    trials: int
    success_rate_pct: float
    median_ending_real: float
    p10_ending_real: float
    p90_ending_real: float
    median_ending_nominal: float
    worst_depletion_age: Optional[int] = None
    bands: List[EndgameMonteCarloPoint] = Field(default_factory=list)


class EndgameSummaryMetrics(BaseModel):
    current_net_worth: float
    taxable_total: float
    traditional_total: float
    roth_total: float
    hsa_total: float
    cash_total: float
    fi_number: float
    fi_number_net_of_ss: float
    fi_progress_pct: float
    coast_fi_number: float
    coast_fi_reached: bool
    projected_retire_nest_egg_real: float
    projected_retire_nest_egg_nominal: float
    safe_annual_withdrawal: float
    current_dividend_annual: float
    current_dividend_coverage_pct: float
    retire_dividend_annual_real: float
    retire_dividend_coverage_pct: float
    primary_ss_annual: float
    spouse_ss_annual: float
    combined_ss_monthly: float
    combined_ss_annual: float
    primary_pension_annual: float = 0.0
    spouse_pension_annual: float = 0.0
    combined_pension_monthly: float = 0.0
    combined_pension_annual: float = 0.0
    lifetime_taxes_real: float
    ending_legacy_real: float
    funded_through_age: int
    current_home_equity: float = 0.0
    downsize_net_proceeds_real: float = 0.0
    downsize_taxable_gain_real: float = 0.0
    ending_home_equity_real: float = 0.0
    lifetime_roth_converted_real: float = 0.0
    irmaa_breach_years: int = 0
    lifetime_irmaa_real: float = 0.0


class EndgameSsMatrixRow(BaseModel):
    label: str
    primary_claim_age: int
    spouse_claim_age: int
    combined_monthly: float
    survivor_monthly_floor: float
    lifetime_real_total: float
    breakeven_age_vs_62: Optional[int] = None
    is_active: bool = False


class EndgameAlphaLiveInfo(BaseModel):
    total_value: float
    annual_dividend: float
    portfolio_yield_pct: float
    cash: float = 0.0
    cash_apy_pct: float = 0.0
    annual_cash_interest: float = 0.0
    weighted_beta: Optional[float] = None
    holding_count: int = 0
    synced_account_ids: List[str] = Field(default_factory=list)


class EndgameProjectionResponse(BaseModel):
    summary: EndgameSummaryMetrics
    alpha_live: EndgameAlphaLiveInfo
    monte_carlo: EndgameMonteCarloSummary
    yearly: List[EndgameYearRow]
    ss_matrix: List[EndgameSsMatrixRow] = Field(default_factory=list)


class EndgameScenarioItem(BaseModel):
    id: int
    name: str
    description: str
    plan: EndgamePlan
    created_at: str
    updated_at: str


class EndgameScenarioCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    plan: Optional[EndgamePlan] = None


class EndgameScenarioCompareRequest(BaseModel):
    scenario_ids: List[int] = Field(default_factory=list)
    include_active: bool = True
    active_plan: Optional[EndgamePlan] = None


class EndgameScenarioCompareItem(BaseModel):
    key: str
    name: str
    description: str
    retire_ages_label: str
    success_rate_pct: float
    retire_nest_egg_real: float
    fi_progress_pct: float
    ending_legacy_real: float
    lifetime_taxes_real: float
    funded_through_age: int
    retire_dividend_coverage_pct: float
    combined_ss_monthly: float
    combined_pension_monthly: float = 0.0
    trajectory: List[EndgameMonteCarloPoint]


class EndgameScenarioCompareResponse(BaseModel):
    items: List[EndgameScenarioCompareItem]


class EndgameAiReviewRequest(BaseModel):
    force_refresh: bool = False
    local_only: bool = False


class EndgameAiReviewResponse(BaseModel):
    grade: str
    readiness_verdict: str
    summary: str
    strengths: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    action_plan: List[str] = Field(default_factory=list)
    model_used: str
    generated_at: str
    cached: bool = False
    is_stale: bool = False
    plan_fingerprint: Optional[str] = None


class EndgamePlanSaveResponse(BaseModel):
    plan: EndgamePlan
    projection: EndgameProjectionResponse


class EndgameWorkspaceResponse(BaseModel):
    plan: EndgamePlan
    projection: EndgameProjectionResponse
    scenarios: List[EndgameScenarioItem]
    cached_review: Optional[EndgameAiReviewResponse] = None
