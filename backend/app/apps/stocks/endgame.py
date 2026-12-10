from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from ...core.llm import call_local_loaded_json, get_last_llm_model_used
from .ai import (
    DEFAULT_GEMINI_MODEL,
    _get_cached_ai,
    _require_gemini_key,
    _save_cached_ai,
    _str_list,
    call_gemini_json,
)
from .endgame_models import (
    EndgameAccount,
    EndgameAiReviewResponse,
    EndgameAlphaLiveInfo,
    EndgameIncomeStream,
    EndgameMilestone,
    EndgameMonteCarloPoint,
    EndgameMonteCarloSummary,
    EndgamePlan,
    EndgameProjectionResponse,
    EndgameScenarioCompareItem,
    EndgameScenarioCompareResponse,
    EndgameScenarioItem,
    EndgameSsMatrixRow,
    EndgameSummaryMetrics,
    EndgameYearRow,
)
from .markets import summarize_opening_tape_for_ai
from .portfolio import get_portfolio_summary

ENDGAME_REVIEW_CACHE_KEY = "endgame_review"

# Historical Regime Sequences: list of (nominal_equity_return, cpi_inflation) from Retirement Year 1
_HISTORICAL_REGIMES: Dict[str, List[Tuple[float, float]]] = {
    "stagflation_1966": [
        (-0.100, 0.030), (0.238, 0.031), (0.108, 0.047), (-0.082, 0.062),
        (0.036, 0.056), (0.142, 0.033), (0.188, 0.034), (-0.143, 0.087),
        (-0.259, 0.123), (0.370, 0.069), (0.238, 0.049), (-0.070, 0.067),
        (0.065, 0.090), (0.185, 0.133), (0.317, 0.125),
    ],
    "dotcom_2000": [
        (-0.091, 0.034), (-0.119, 0.016), (-0.221, 0.024), (0.287, 0.019),
        (0.109, 0.033), (0.049, 0.034), (0.158, 0.025), (0.055, 0.041),
        (-0.370, 0.001), (0.265, 0.027),
    ],
    "gfc_2008": [
        (-0.370, 0.001), (0.265, 0.027), (0.151, 0.015), (0.021, 0.030),
        (0.160, 0.017),
    ],
}

# MFJ 2025/2026 Top Ordinary Income Ceilings (Standard Deduction $30k + Bracket Cap)
_MFJ_ORDINARY_CEILINGS: List[Tuple[float, float]] = [
    (10.0, 30000.0 + 23850.0),
    (12.0, 30000.0 + 96950.0),
    (22.0, 30000.0 + 206700.0),
    (24.0, 30000.0 + 394600.0),
    (32.0, 30000.0 + 501050.0),
    (35.0, 30000.0 + 751600.0),
]


def _estimate_mfj_irmaa_per_person(magi_nom: float, inf_factor: float) -> Tuple[int, float]:
    """Return (irmaa_tier, annual_surcharge_per_enrolled_spouse) for MFJ MAGI."""
    inf = max(1.0, float(inf_factor))
    if magi_nom <= 212000.0 * inf:
        return 0, 0.0
    if magi_nom <= 266000.0 * inf:
        return 1, 1050.0 * inf
    if magi_nom <= 334000.0 * inf:
        return 2, 2650.0 * inf
    if magi_nom <= 400000.0 * inf:
        return 3, 4250.0 * inf
    if magi_nom <= 750000.0 * inf:
        return 4, 5850.0 * inf
    return 5, 6400.0 * inf


def _mfj_bracket_ceiling(target_bracket_pct: float, inf_factor: float) -> float:
    inf = max(1.0, float(inf_factor))
    for rate, base_ceil in _MFJ_ORDINARY_CEILINGS:
        if target_bracket_pct <= rate + 0.01:
            return base_ceil * inf
    return (30000.0 + 751600.0) * inf


def compute_ss_claiming_matrix(plan: EndgamePlan) -> List[EndgameSsMatrixRow]:
    """Compare dual Social Security claiming age pairs with survivor-floor protection."""
    combos: List[Tuple[int, int]] = [(62, 62), (62, 67), (62, 70), (67, 67), (67, 70), (70, 70)]
    active_pair = (int(plan.primary_ss_claim_age), int(plan.spouse_ss_claim_age))
    if active_pair not in combos:
        combos.append(active_pair)

    horizon_p = max(1, plan.primary_life_expectancy - plan.primary_age)
    horizon_s = max(1, plan.spouse_life_expectancy - plan.spouse_age)
    horizon = max(5, min(70, max(horizon_p, horizon_s)))

    inf_rate = float(plan.inflation_pct) / 100.0
    cola_rate = float(plan.ss_cola_pct) / 100.0

    def _sim_cum_series(p_claim: int, s_claim: int) -> Tuple[List[float], float, float]:
        p_ann = compute_ss_annual_benefit(plan.primary_ss_fra_monthly, p_claim)
        s_ann = compute_ss_annual_benefit(plan.spouse_ss_fra_monthly, s_claim)
        cum_vals: List[float] = []
        running = 0.0
        for t in range(horizon + 1):
            p_age = plan.primary_age + t
            s_age = plan.spouse_age + t
            p_alive = p_age <= plan.primary_life_expectancy
            s_alive = s_age <= plan.spouse_life_expectancy
            scale_t = 0.25 if t == 0 else 1.0
            factor = ((1.0 + cola_rate) ** t) / ((1.0 + inf_rate) ** t)

            p_draw = p_ann if (p_alive and p_age >= p_claim) else 0.0
            s_draw = s_ann if (s_alive and s_age >= s_claim) else 0.0
            if p_alive and s_alive:
                yr_real = (p_draw + s_draw) * factor * scale_t
            elif p_alive and not s_alive:
                # Surviving primary gets max of own or deceased spouse's benefit once claimed/eligible
                yr_real = max(p_draw, s_ann if p_age >= min(67, s_claim) else 0.0) * factor * scale_t
            elif s_alive and not p_alive:
                yr_real = max(s_draw, p_ann if s_age >= min(67, p_claim) else 0.0) * factor * scale_t
            else:
                yr_real = 0.0
            running += yr_real
            cum_vals.append(running)
        return cum_vals, p_ann, s_ann

    base_cum, _, _ = _sim_cum_series(62, 62)
    rows: List[EndgameSsMatrixRow] = []
    for p_c, s_c in combos:
        cum, p_ann, s_ann = _sim_cum_series(p_c, s_c)
        breakeven_age: Optional[int] = None
        if (p_c, s_c) != (62, 62):
            for t in range(1, len(cum)):
                p_age_t = plan.primary_age + t
                if p_age_t >= max(p_c, s_c) and cum[t] > base_cum[t] + 100.0:
                    breakeven_age = p_age_t
                    break
        rows.append(
            EndgameSsMatrixRow(
                label=f"{p_c} / {s_c}",
                primary_claim_age=p_c,
                spouse_claim_age=s_c,
                combined_monthly=round((p_ann + s_ann) / 12.0, 2),
                survivor_monthly_floor=round(max(p_ann, s_ann) / 12.0, 2),
                lifetime_real_total=round(cum[-1], 2),
                breakeven_age_vs_62=breakeven_age,
                is_active=(p_c, s_c) == active_pair,
            )
        )
    return rows

# IRS Uniform Lifetime Table divisors (starting at age 73)
_IRS_RMD_TABLE: Dict[int, float] = {
    73: 26.5, 74: 25.5, 75: 24.6, 76: 23.7, 77: 22.9, 78: 22.0, 79: 21.1,
    80: 20.2, 81: 19.4, 82: 18.5, 83: 17.7, 84: 16.8, 85: 16.0, 86: 15.2,
    87: 14.4, 88: 13.7, 89: 12.9, 90: 12.2, 91: 11.5, 92: 10.8, 93: 10.1,
    94: 9.5, 95: 8.9, 96: 8.4, 97: 7.8, 98: 7.3, 99: 6.8, 100: 6.4,
    101: 6.0, 102: 5.6, 103: 5.2, 104: 4.9, 105: 4.6, 106: 4.3, 107: 4.1,
    108: 3.9, 109: 3.7, 110: 3.5,
}


def rmd_divisor(age: int) -> Optional[float]:
    if age < 73:
        return None
    if age >= 110:
        return 3.5
    return _IRS_RMD_TABLE.get(age, 26.5)


def compute_ss_annual_benefit(fra_monthly: float, claim_age: int) -> float:
    """Compute annual Social Security benefit using SSA actuarial adjustments from FRA 67."""
    if fra_monthly <= 0:
        return 0.0
    age = max(62, min(70, int(claim_age)))
    months_diff = (age - 67) * 12
    if months_diff < 0:
        early = abs(months_diff)
        first_36 = min(36, early)
        beyond_36 = max(0, early - 36)
        reduction = first_36 * (5.0 / 900.0) + beyond_36 * (5.0 / 1200.0)
        factor = max(0.5, 1.0 - reduction)
    elif months_diff > 0:
        factor = 1.0 + months_diff * (0.08 / 12.0)
    else:
        factor = 1.0
    return round(fra_monthly * factor * 12.0, 2)


def _annual_mortgage_payment(principal: float, annual_rate_pct: float, years_left: int) -> float:
    if principal <= 0 or years_left <= 0:
        return 0.0
    r = float(annual_rate_pct) / 100.0
    if r <= 1e-6:
        return principal / float(years_left)
    return principal * (r * (1.0 + r) ** years_left) / (((1.0 + r) ** years_left) - 1.0)


def _taxable_ss_amount(ordinary_other: float, ltcg_income: float, ss_income: float) -> float:
    """IRS provisional-income formula for Married Filing Jointly (nominal statutory thresholds)."""
    if ss_income <= 0:
        return 0.0
    provisional = ordinary_other + ltcg_income + 0.5 * ss_income
    if provisional <= 32000.0:
        return 0.0
    if provisional <= 44000.0:
        return min(0.50 * ss_income, 0.50 * (provisional - 32000.0))
    tier1 = min(6000.0, 0.50 * ss_income)
    taxable = tier1 + 0.85 * (provisional - 44000.0)
    return min(0.85 * ss_income, taxable)


def _progressive_tax(taxable_inc: float, brackets: List[Tuple[float, float]]) -> float:
    if taxable_inc <= 0:
        return 0.0
    tax = 0.0
    prev_cap = 0.0
    for cap, rate in brackets:
        if taxable_inc <= prev_cap:
            break
        slice_amt = min(taxable_inc, cap) - prev_cap
        if slice_amt > 0:
            tax += slice_amt * rate
        prev_cap = cap
    return tax


def estimate_mfj_tax(
    ordinary_income: float,
    ltcg_income: float,
    ss_income: float,
    state_tax_rate_pct: float,
    inflation_factor: float = 1.0,
) -> float:
    """Estimate combined Federal (2025/2026 MFJ brackets indexed) + State tax."""
    inf = max(1.0, float(inflation_factor))
    taxable_ss = _taxable_ss_amount(ordinary_income, ltcg_income, ss_income)
    gross_ordinary = max(0.0, ordinary_income) + taxable_ss
    std_deduction = 30000.0 * inf

    taxable_ord = max(0.0, gross_ordinary - std_deduction)
    unused_ded = max(0.0, std_deduction - gross_ordinary)
    taxable_ltcg = max(0.0, max(0.0, ltcg_income) - unused_ded)

    ord_brackets: List[Tuple[float, float]] = [
        (23850.0 * inf, 0.10),
        (96950.0 * inf, 0.12),
        (206700.0 * inf, 0.22),
        (394600.0 * inf, 0.24),
        (501050.0 * inf, 0.32),
        (751600.0 * inf, 0.35),
        (float("inf"), 0.37),
    ]
    fed_ord = _progressive_tax(taxable_ord, ord_brackets)

    # Qualified dividends & LTCG stack above taxable ordinary income
    ltcg_0_top = 96700.0 * inf
    ltcg_15_top = 600050.0 * inf
    fed_ltcg = 0.0
    if taxable_ltcg > 0:
        pos = taxable_ord
        rem = taxable_ltcg
        room_0 = max(0.0, ltcg_0_top - pos)
        take_0 = min(rem, room_0)
        rem -= take_0
        pos += take_0

        if rem > 0:
            room_15 = max(0.0, ltcg_15_top - pos)
            take_15 = min(rem, room_15)
            fed_ltcg += take_15 * 0.15
            rem -= take_15

        if rem > 0:
            fed_ltcg += rem * 0.20

    # Simple state income tax (Social Security excluded in most states)
    state_base = max(0.0, ordinary_income + ltcg_income - 10000.0 * inf)
    state_tax = state_base * (max(0.0, state_tax_rate_pct) / 100.0)
    return round(fed_ord + fed_ltcg + state_tax, 2)


def resolve_live_alpha(conn: sqlite3.Connection) -> EndgameAlphaLiveInfo:
    """Read Alpha Portfolio totals safely without mutating portfolio tables."""
    try:
        summary = get_portfolio_summary(conn)
    except Exception:
        return EndgameAlphaLiveInfo(
            total_value=0.0,
            annual_dividend=0.0,
            portfolio_yield_pct=0.0,
            weighted_beta=None,
            holding_count=0,
            synced_account_ids=[],
        )

    total_val = float(summary.get("total_value") or 0.0)
    cash_val = float(summary.get("cash") or 0.0)
    cash_apy = float(summary.get("cash_apy_pct") or 0.0)
    ann_cash_int = float(summary.get("annual_cash_interest") or 0.0)
    ann_income = (
        float(summary["total_annual_income"])
        if summary.get("total_annual_income") is not None
        else (float(summary.get("annual_dividend") or 0.0) + ann_cash_int)
    )
    raw_yield = summary.get("portfolio_yield")
    if raw_yield is not None:
        yield_pct = round(float(raw_yield) * 100.0, 3)
    elif total_val > 0 and ann_income > 0:
        yield_pct = round((ann_income / total_val) * 100.0, 3)
    else:
        yield_pct = 0.0

    return EndgameAlphaLiveInfo(
        total_value=round(total_val, 2),
        annual_dividend=round(ann_income, 2),
        portfolio_yield_pct=yield_pct,
        cash=round(cash_val, 2),
        cash_apy_pct=round(cash_apy, 3),
        annual_cash_interest=round(ann_cash_int, 2),
        weighted_beta=summary.get("weighted_beta"),
        holding_count=len(summary.get("holdings") or []),
        synced_account_ids=[],
    )


def default_endgame_plan(alpha_live: Optional[EndgameAlphaLiveInfo] = None) -> EndgamePlan:
    alpha_val = alpha_live.total_value if (alpha_live and alpha_live.total_value > 0) else 240000.0
    alpha_yield = (
        alpha_live.portfolio_yield_pct
        if (alpha_live and alpha_live.total_value > 0 and alpha_live.portfolio_yield_pct > 0)
        else 1.9
    )
    return EndgamePlan(
        primary_name="Partner A",
        primary_age=45,
        primary_retire_age=60,
        primary_life_expectancy=92,
        spouse_name="Partner B",
        spouse_age=44,
        spouse_retire_age=60,
        spouse_life_expectancy=94,
        filing_status="mfj",
        state_tax_rate_pct=4.5,
        accounts=[
            EndgameAccount(
                id="acc_taxable_alpha",
                name="Taxable Brokerage (Alpha Sync)",
                account_type="taxable",
                owner="joint",
                balance=round(alpha_val, 2),
                cost_basis_pct=68.0,
                annual_contribution=18000.0,
                employer_match=0.0,
                expected_return_pct=None,
                dividend_yield_pct=round(alpha_yield, 2),
                sync_with_alpha=True,
            ),
            EndgameAccount(
                id="acc_trad_primary",
                name="Partner A 401(k) / Trad IRA",
                account_type="traditional",
                owner="primary",
                balance=410000.0,
                cost_basis_pct=0.0,
                annual_contribution=23000.0,
                employer_match=7500.0,
                expected_return_pct=None,
                dividend_yield_pct=1.7,
                sync_with_alpha=False,
            ),
            EndgameAccount(
                id="acc_trad_spouse",
                name="Partner B 401(k) / 403(b)",
                account_type="traditional",
                owner="spouse",
                balance=320000.0,
                cost_basis_pct=0.0,
                annual_contribution=19500.0,
                employer_match=6000.0,
                expected_return_pct=None,
                dividend_yield_pct=1.7,
                sync_with_alpha=False,
            ),
            EndgameAccount(
                id="acc_roth_joint",
                name="Combined Roth IRAs",
                account_type="roth",
                owner="joint",
                balance=165000.0,
                cost_basis_pct=100.0,
                annual_contribution=14000.0,
                employer_match=0.0,
                expected_return_pct=None,
                dividend_yield_pct=1.5,
                sync_with_alpha=False,
            ),
            EndgameAccount(
                id="acc_hsa",
                name="Family HSA",
                account_type="hsa",
                owner="joint",
                balance=38000.0,
                cost_basis_pct=100.0,
                annual_contribution=8300.0,
                employer_match=1000.0,
                expected_return_pct=None,
                dividend_yield_pct=1.4,
                sync_with_alpha=False,
            ),
            EndgameAccount(
                id="acc_cash_hysa",
                name="Cash / HYSA Reserve",
                account_type="cash",
                owner="joint",
                balance=65000.0,
                cost_basis_pct=100.0,
                annual_contribution=0.0,
                employer_match=0.0,
                expected_return_pct=4.0,
                dividend_yield_pct=4.0,
                sync_with_alpha=False,
            ),
        ],
        income_streams=[],
        milestones=[
            EndgameMilestone(
                id="ms_college_remodel",
                name="Home Remodel / Major Goal",
                primary_age=58,
                amount=45000.0,
                inflation_adjusted=True,
            )
        ],
        primary_ss_fra_monthly=3350.0,
        primary_ss_claim_age=67,
        spouse_ss_fra_monthly=2750.0,
        spouse_ss_claim_age=67,
        ss_cola_pct=2.4,
        base_annual_spending=112000.0,
        go_go_multiplier=1.08,
        slow_go_age=75,
        slow_go_multiplier=0.90,
        no_go_age=85,
        no_go_multiplier=0.80,
        pre65_healthcare_per_person=9500.0,
        medicare_per_person=4200.0,
        inflation_pct=2.6,
        pre_retire_return_pct=8.0,
        post_retire_return_pct=6.3,
        return_volatility_pct=12.5,
        swr_pct=4.0,
        withdrawal_strategy="tax_smart",
        mc_trials=1000,
        stress_year1_crash_pct=0.0,
    )


def _invalidate_endgame_review(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM ai_cache WHERE cache_key = ?", (ENDGAME_REVIEW_CACHE_KEY,))


def get_or_create_plan(conn: sqlite3.Connection) -> EndgamePlan:
    row = conn.execute("SELECT plan_json FROM endgame_plan WHERE id = 1").fetchone()
    if row and row["plan_json"]:
        try:
            return EndgamePlan.model_validate_json(row["plan_json"])
        except Exception:
            pass
    alpha_live = resolve_live_alpha(conn)
    plan = default_endgame_plan(alpha_live)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT OR REPLACE INTO endgame_plan (id, plan_json, updated_at) VALUES (1, ?, ?)",
        (plan.model_dump_json(), now_iso),
    )
    conn.commit()
    return plan


def _plan_fingerprint(plan: EndgamePlan) -> str:
    return hashlib.sha256(plan.model_dump_json().encode("utf-8")).hexdigest()[:16]


def save_plan(conn: sqlite3.Connection, plan: EndgamePlan) -> EndgamePlan:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT OR REPLACE INTO endgame_plan (id, plan_json, updated_at) VALUES (1, ?, ?)",
        (plan.model_dump_json(), now_iso),
    )
    conn.commit()
    return plan


def _apply_live_alpha_accounts(
    plan: EndgamePlan,
    alpha_live: EndgameAlphaLiveInfo,
) -> Tuple[List[EndgameAccount], List[str]]:
    synced_ids: List[str] = []
    out: List[EndgameAccount] = []
    has_live_alpha = alpha_live.holding_count > 0 or alpha_live.total_value > 0
    for acc in plan.accounts:
        copy_acc = acc.model_copy()
        if copy_acc.sync_with_alpha:
            synced_ids.append(copy_acc.id)
            if has_live_alpha:
                copy_acc.balance = alpha_live.total_value
                if alpha_live.portfolio_yield_pct > 0:
                    copy_acc.dividend_yield_pct = alpha_live.portfolio_yield_pct
        out.append(copy_acc)
    return out, synced_ids


def _deduct_buckets(
    buckets: Dict[str, float],
    amount: float,
    strategy: str,
) -> Tuple[float, Dict[str, float]]:
    """Withdraw `amount` from buckets according to strategy; return (shortfall, withdrawn_by_bucket)."""
    withdrawn = {k: 0.0 for k in ("cash", "taxable", "traditional", "roth", "hsa")}
    rem = max(0.0, amount)
    if rem <= 1e-6:
        return 0.0, withdrawn

    if strategy == "traditional_first":
        order = ("traditional", "cash", "taxable", "roth", "hsa")
    elif strategy == "proportional":
        total_avail = sum(max(0.0, buckets[k]) for k in withdrawn)
        if total_avail <= 1e-6:
            return rem, withdrawn
        take = min(rem, total_avail)
        ratio = take / total_avail
        for k in withdrawn:
            amt = max(0.0, buckets[k]) * ratio
            buckets[k] -= amt
            withdrawn[k] += amt
        return max(0.0, rem - take), withdrawn
    else:  # tax_smart
        order = ("cash", "taxable", "traditional", "roth", "hsa")

    for k in order:
        if rem <= 1e-6:
            break
        avail = max(0.0, buckets[k])
        if avail <= 0:
            continue
        take = min(avail, rem)
        buckets[k] -= take
        withdrawn[k] += take
        rem -= take
    return max(0.0, rem), withdrawn


def _run_monte_carlo_vectorized(
    plan: EndgamePlan,
    initial_wealth: float,
    net_cashflows_nominal: List[float],
    yearly_mu: List[float],
    yearly_inf_step: List[float],
    yearly_inf_cum: List[float],
    first_retire_idx: Optional[int],
    years: List[int],
    primary_ages: List[int],
) -> EndgameMonteCarloSummary:
    trials = max(200, min(2500, int(plan.mc_trials)))
    n_years = len(years)
    vol = max(0.0, float(plan.return_volatility_pct) / 100.0)
    infl_mean = float(plan.inflation_pct) / 100.0
    infl_std = 0.009 if vol > 0 else 0.0

    regime_key = plan.stress_regime or "none"
    if regime_key == "none" and plan.stress_year1_crash_pct < 0:
        regime_key = "year1_crash"
    regime_seq = _HISTORICAL_REGIMES.get(regime_key)

    rng = np.random.default_rng(42)
    paths_nom = np.zeros((trials, n_years), dtype=np.float64)
    paths_real = np.zeros((trials, n_years), dtype=np.float64)

    wealth = np.full(trials, float(initial_wealth), dtype=np.float64)
    peak_wealth = np.full(trials, max(1.0, float(initial_wealth)), dtype=np.float64)
    cum_infl = np.ones(trials, dtype=np.float64)
    first_depletion_idx = np.full(trials, -1, dtype=np.int32)
    prev_r_draw = np.zeros(trials, dtype=np.float64)

    for idx in range(n_years):
        reg_offset = (idx - first_retire_idx) if (first_retire_idx is not None and idx >= first_retire_idx) else -1
        reg_step = regime_seq[reg_offset] if (regime_seq is not None and 0 <= reg_offset < len(regime_seq)) else None

        if idx > 0:
            if reg_step is not None:
                cum_infl = cum_infl * (1.0 + reg_step[1])
            else:
                step_inf_mean = yearly_inf_step[idx] if idx < len(yearly_inf_step) else infl_mean
                inf_draw = (
                    rng.normal(step_inf_mean, infl_std, size=trials)
                    if infl_std > 0
                    else np.full(trials, step_inf_mean, dtype=np.float64)
                )
                inf_draw = np.clip(inf_draw, -0.02, 0.14)
                cum_infl = cum_infl * (1.0 + inf_draw)

        mu = yearly_mu[idx]
        if reg_step is not None:
            r_draw = np.full(trials, reg_step[0], dtype=np.float64)
        elif regime_key == "year1_crash" and first_retire_idx is not None and idx == first_retire_idx:
            crash_pct = float(plan.stress_year1_crash_pct) if plan.stress_year1_crash_pct < 0 else -30.0
            r_draw = np.full(trials, crash_pct / 100.0, dtype=np.float64)
        elif vol > 0:
            r_draw = rng.normal(mu, vol, size=trials)
            r_draw = np.clip(r_draw, -0.65, 0.70)
        else:
            r_draw = np.full(trials, mu, dtype=np.float64)

        cf = float(net_cashflows_nominal[idx])
        det_inf = yearly_inf_cum[idx] if idx < len(yearly_inf_cum) else ((1.0 + infl_mean) ** idx)
        scale = (cum_infl / det_inf) if det_inf > 0 else 1.0

        if plan.guardrails_enabled and cf < 0 and idx > 0:
            cut_mask = (wealth < 0.85 * peak_wealth) | (prev_r_draw < -0.10)
            raise_mask = (~cut_mask) & (wealth > 1.25 * peak_wealth)
            cut_mult = 1.0 - float(plan.guardrails_cut_pct) / 100.0
            raise_mult = 1.0 + float(plan.guardrails_raise_pct) / 100.0
            gr_mult = np.where(cut_mask, cut_mult, np.where(raise_mask, raise_mult, 1.0))
        else:
            gr_mult = 1.0

        scaled_cf = cf * np.where(cf < 0, scale * gr_mult, 1.0)

        if idx == 0:
            wealth = np.maximum(0.0, wealth * (1.0 + 0.25 * r_draw) + 0.25 * scaled_cf)
        else:
            alive_mask = wealth > 0
            new_wealth = wealth * (1.0 + r_draw) + scaled_cf
            wealth = np.where(alive_mask, np.maximum(0.0, new_wealth), 0.0)

        peak_wealth = np.maximum(peak_wealth, wealth)
        prev_r_draw = r_draw

        depleted_now = (wealth <= 0.0) & (first_depletion_idx < 0)
        first_depletion_idx = np.where(depleted_now, idx, first_depletion_idx)

        paths_nom[:, idx] = wealth
        paths_real[:, idx] = wealth / cum_infl

    survived_mask = paths_real[:, -1] > 0.0
    success_rate = float(np.mean(survived_mask) * 100.0)

    bad_indices = first_depletion_idx[first_depletion_idx >= 0]
    worst_depletion_age: Optional[int] = None
    if bad_indices.size > 0:
        earliest_idx = int(np.min(bad_indices))
        worst_depletion_age = int(primary_ages[earliest_idx])

    bands: List[EndgameMonteCarloPoint] = []
    for idx in range(n_years):
        p10r, p25r, p50r, p75r, p90r = np.percentile(paths_real[:, idx], [10, 25, 50, 75, 90])
        p10n, p25n, p50n, p75n, p90n = np.percentile(paths_nom[:, idx], [10, 25, 50, 75, 90])
        bands.append(
            EndgameMonteCarloPoint(
                year=int(years[idx]),
                primary_age=int(primary_ages[idx]),
                p10_real=round(float(p10r), 2),
                p25_real=round(float(p25r), 2),
                p50_real=round(float(p50r), 2),
                p75_real=round(float(p75r), 2),
                p90_real=round(float(p90r), 2),
                p10_nominal=round(float(p10n), 2),
                p25_nominal=round(float(p25n), 2),
                p50_nominal=round(float(p50n), 2),
                p75_nominal=round(float(p75n), 2),
                p90_nominal=round(float(p90n), 2),
            )
        )

    return EndgameMonteCarloSummary(
        trials=trials,
        success_rate_pct=round(success_rate, 1),
        median_ending_real=round(float(np.percentile(paths_real[:, -1], 50)), 2),
        p10_ending_real=round(float(np.percentile(paths_real[:, -1], 10)), 2),
        p90_ending_real=round(float(np.percentile(paths_real[:, -1], 90)), 2),
        median_ending_nominal=round(float(np.percentile(paths_nom[:, -1], 50)), 2),
        worst_depletion_age=worst_depletion_age,
        bands=bands,
    )


def run_endgame_projection(
    conn: sqlite3.Connection,
    plan: EndgamePlan,
) -> EndgameProjectionResponse:
    alpha_live = resolve_live_alpha(conn)
    accounts, synced_ids = _apply_live_alpha_accounts(plan, alpha_live)
    alpha_live.synced_account_ids = synced_ids

    horizon_p = max(1, plan.primary_life_expectancy - plan.primary_age)
    horizon_s = max(1, plan.spouse_life_expectancy - plan.spouse_age)
    horizon = max(5, min(70, max(horizon_p, horizon_s)))

    base_year = datetime.now(timezone.utc).year
    inf_rate = float(plan.inflation_pct) / 100.0
    cola_rate = float(plan.ss_cola_pct) / 100.0
    pre_ret_r = float(plan.pre_retire_return_pct) / 100.0
    post_ret_r = float(plan.post_retire_return_pct) / 100.0

    # Track per-account balances cleanly so owner-level retirement & RMD rules work accurately
    acc_balances: List[float] = [float(a.balance) for a in accounts]
    initial_bucket_totals = {k: 0.0 for k in ("cash", "taxable", "traditional", "roth", "hsa")}
    initial_div_annual = 0.0
    for a in accounts:
        initial_bucket_totals[a.account_type] += float(a.balance)
        initial_div_annual += float(a.balance) * (float(a.dividend_yield_pct) / 100.0)

    current_net_worth = sum(initial_bucket_totals.values())
    yearly_rows: List[EndgameYearRow] = []

    net_cashflows_nom: List[float] = []
    yearly_mu: List[float] = []
    yearly_inf_step: List[float] = []
    yearly_inf_cum: List[float] = []
    years_list: List[int] = []
    primary_ages_list: List[int] = []
    first_retire_idx: Optional[int] = None

    lifetime_taxes_real = 0.0
    lifetime_roth_converted_real = 0.0
    irmaa_breach_years = 0
    lifetime_irmaa_real = 0.0
    funded_through_age = plan.primary_age
    cum_inf_factor = 1.0
    magi_history_nom: List[float] = []

    regime_key = plan.stress_regime or "none"
    if regime_key == "none" and plan.stress_year1_crash_pct < 0:
        regime_key = "year1_crash"
    regime_seq = _HISTORICAL_REGIMES.get(regime_key)

    primary_ss_base_annual = compute_ss_annual_benefit(plan.primary_ss_fra_monthly, plan.primary_ss_claim_age)
    spouse_ss_base_annual = compute_ss_annual_benefit(plan.spouse_ss_fra_monthly, plan.spouse_ss_claim_age)
    primary_pension_base_annual = float(plan.primary_pension_monthly) * 12.0
    spouse_pension_base_annual = float(plan.spouse_pension_monthly) * 12.0
    p_pen_cola = float(plan.primary_pension_cola_pct) / 100.0
    s_pen_cola = float(plan.spouse_pension_cola_pct) / 100.0

    retire_nest_egg_real: Optional[float] = None
    retire_nest_egg_nominal: Optional[float] = None
    retire_dividend_real: Optional[float] = None
    retire_spending_plus_hc_real: Optional[float] = None

    # Primary Home & Downsizing state
    home_val = max(0.0, float(plan.home_current_value))
    mort_bal = max(0.0, float(plan.home_mortgage_balance))
    home_apprec = float(plan.home_appreciation_pct) / 100.0
    mort_rate = float(plan.home_mortgage_rate_pct) / 100.0
    annual_pi = _annual_mortgage_payment(mort_bal, plan.home_mortgage_rate_pct, plan.home_mortgage_years_left)
    downsized_done = False
    downsize_net_proceeds_real = 0.0
    downsize_taxable_gain_real = 0.0

    for t in range(horizon + 1):
        year = base_year + t
        p_age = plan.primary_age + t
        s_age = plan.spouse_age + t
        years_list.append(year)
        primary_ages_list.append(p_age)

        p_alive = p_age <= plan.primary_life_expectancy
        s_alive = s_age <= plan.spouse_life_expectancy
        p_retired = (not p_alive) or (p_age >= plan.primary_retire_age)
        s_retired = (not s_alive) or (s_age >= plan.spouse_retire_age)

        alive_count = int(p_alive) + int(s_alive)
        retired_alive = int(p_alive and p_retired) + int(s_alive and s_retired)
        retired_fraction = (retired_alive / alive_count) if alive_count > 0 else 1.0
        all_retired = retired_fraction >= 0.999

        if retired_fraction == 0.0:
            phase = "Accumulation"
        elif retired_fraction < 0.999:
            phase = "Transition"
        elif p_age >= plan.no_go_age:
            phase = "No-Go"
        elif p_age >= plan.slow_go_age:
            phase = "Slow-Go"
        else:
            phase = "Go-Go"

        if retired_fraction > 0 and first_retire_idx is None:
            first_retire_idx = t

        reg_offset = (t - first_retire_idx) if (first_retire_idx is not None and t >= first_retire_idx) else -1
        reg_step = regime_seq[reg_offset] if (regime_seq is not None and 0 <= reg_offset < len(regime_seq)) else None

        step_inf = reg_step[1] if reg_step is not None else inf_rate
        if t > 0:
            cum_inf_factor *= 1.0 + step_inf
        inf_factor = cum_inf_factor
        yearly_inf_step.append(step_inf)
        yearly_inf_cum.append(inf_factor)

        cola_factor = (1.0 + cola_rate) ** t
        scale_t = 0.25 if t == 0 else 1.0

        # 1. Contributions (indexed to inflation while owner is alive & not retired)
        contrib_nom = 0.0
        for i, a in enumerate(accounts):
            owner_working = (
                (a.owner == "primary" and p_alive and not p_retired)
                or (a.owner == "spouse" and s_alive and not s_retired)
                or (a.owner == "joint" and ((p_alive and not p_retired) or (s_alive and not s_retired)))
            )
            if owner_working and (a.annual_contribution + a.employer_match) > 0:
                c_amt = (a.annual_contribution + a.employer_match) * inf_factor * scale_t
                acc_balances[i] += c_amt
                contrib_nom += c_amt

        # 2. Investment Growth & Dividends
        default_r = pre_ret_r if not all_retired else post_ret_r
        if reg_step is not None:
            year_r_override: Optional[float] = reg_step[0]
        elif regime_key == "year1_crash" and first_retire_idx is not None and t == first_retire_idx:
            crash_pct = float(plan.stress_year1_crash_pct) if plan.stress_year1_crash_pct < 0 else -30.0
            year_r_override = crash_pct / 100.0
        else:
            year_r_override = None

        total_div_nom = 0.0
        taxable_div_nom = 0.0
        weighted_mu_num = 0.0
        total_bal_for_mu = sum(max(0.0, b) for b in acc_balances)

        for i, a in enumerate(accounts):
            bal = max(0.0, acc_balances[i])
            if bal <= 0:
                continue
            r_acct = (
                year_r_override
                if year_r_override is not None
                else ((a.expected_return_pct / 100.0) if a.expected_return_pct is not None else default_r)
            )
            weighted_mu_num += bal * ((a.expected_return_pct / 100.0) if a.expected_return_pct is not None else default_r)
            div_y = float(a.dividend_yield_pct) / 100.0
            div_amt = bal * div_y * scale_t
            total_div_nom += div_amt
            if a.account_type in ("taxable", "cash"):
                taxable_div_nom += div_amt
            acc_balances[i] = max(0.0, bal * (1.0 + r_acct * scale_t))

        yearly_mu.append((weighted_mu_num / total_bal_for_mu) if total_bal_for_mu > 0 else default_r)

        # 3. Social Security (2 independent claiming streams)
        p_ss_nom = (
            primary_ss_base_annual * cola_factor * scale_t
            if (p_alive and p_age >= plan.primary_ss_claim_age)
            else 0.0
        )
        s_ss_nom = (
            spouse_ss_base_annual * cola_factor * scale_t
            if (s_alive and s_age >= plan.spouse_ss_claim_age)
            else 0.0
        )
        ss_nom = p_ss_nom + s_ss_nom

        # 3b. Dual Fixed-Benefit Pensions (with COLA after start_age + survivor continuation)
        p_pen_nom = 0.0
        if primary_pension_base_annual > 0 and p_age >= plan.primary_pension_start_age:
            p_cola_fac = (1.0 + p_pen_cola) ** max(0, p_age - plan.primary_pension_start_age)
            if p_alive:
                p_pen_nom = primary_pension_base_annual * p_cola_fac * scale_t
            elif s_alive:
                p_pen_nom = (
                    primary_pension_base_annual
                    * p_cola_fac
                    * (float(plan.primary_pension_survivor_pct) / 100.0)
                    * scale_t
                )

        s_pen_nom = 0.0
        if spouse_pension_base_annual > 0 and s_age >= plan.spouse_pension_start_age:
            s_cola_fac = (1.0 + s_pen_cola) ** max(0, s_age - plan.spouse_pension_start_age)
            if s_alive:
                s_pen_nom = spouse_pension_base_annual * s_cola_fac * scale_t
            elif p_alive:
                s_pen_nom = (
                    spouse_pension_base_annual
                    * s_cola_fac
                    * (float(plan.spouse_pension_survivor_pct) / 100.0)
                    * scale_t
                )

        pension_nom = p_pen_nom + s_pen_nom

        # 4. Additional Income Streams
        other_taxable_nom = 0.0
        other_nontax_nom = 0.0
        for st in plan.income_streams:
            if st.start_age <= p_age <= st.end_age and st.annual_amount > 0:
                amt = st.annual_amount * (inf_factor if st.inflation_adjusted else 1.0) * scale_t
                if st.taxable:
                    other_taxable_nom += amt
                else:
                    other_nontax_nom += amt
        other_income_nom = other_taxable_nom + other_nontax_nom

        # 5. Spending, Healthcare & Milestones
        if retired_fraction > 0:
            if p_age >= plan.no_go_age:
                phase_mult = plan.no_go_multiplier
            elif p_age >= plan.slow_go_age:
                phase_mult = plan.slow_go_multiplier
            else:
                phase_mult = plan.go_go_multiplier
            spending_nom = plan.base_annual_spending * phase_mult * retired_fraction * inf_factor * scale_t
        else:
            spending_nom = 0.0

        healthcare_nom = 0.0
        medicare_enrolled = 0
        if p_alive and p_retired:
            if p_age >= 65:
                medicare_enrolled += 1
                healthcare_nom += plan.medicare_per_person * inf_factor * scale_t
            else:
                healthcare_nom += plan.pre65_healthcare_per_person * inf_factor * scale_t
        if s_alive and s_retired:
            if s_age >= 65:
                medicare_enrolled += 1
                healthcare_nom += plan.medicare_per_person * inf_factor * scale_t
            else:
                healthcare_nom += plan.pre65_healthcare_per_person * inf_factor * scale_t

        # Medicare IRMAA Surcharge (2-year MAGI lookback)
        irmaa_tier = 0
        irmaa_surcharge_nom = 0.0
        if medicare_enrolled > 0 and magi_history_nom:
            lookback_magi = magi_history_nom[t - 2] if t >= 2 else magi_history_nom[-1]
            irmaa_tier, per_person_surcharge = _estimate_mfj_irmaa_per_person(lookback_magi, inf_factor)
            if irmaa_tier > 0 and per_person_surcharge > 0:
                irmaa_surcharge_nom = per_person_surcharge * medicare_enrolled * scale_t
                healthcare_nom += irmaa_surcharge_nom
                irmaa_breach_years += 1
                lifetime_irmaa_real += irmaa_surcharge_nom / inf_factor

        milestones_nom = 0.0
        if t > 0:
            for ms in plan.milestones:
                if ms.primary_age == p_age:
                    milestones_nom += ms.amount * (inf_factor if ms.inflation_adjusted else 1.0)

        # 5b. Primary Home Appreciation, Amortization & Buy/Sell Downsizing Event
        if t > 0:
            if home_val > 0:
                home_val = max(0.0, home_val * (1.0 + home_apprec))
            if mort_bal > 0 and annual_pi > 0:
                mort_interest = mort_bal * mort_rate
                principal_pay = max(0.0, annual_pi - mort_interest)
                mort_bal = max(0.0, mort_bal - principal_pay)
                if mort_bal <= 1.0:
                    mort_bal = 0.0

        home_cash_event_nom = 0.0
        home_taxable_ltcg_nom = 0.0
        if (
            plan.home_downsize_enabled
            and not downsized_done
            and p_age == plan.home_downsize_age
            and (home_val > 0 or plan.home_replacement_price_today > 0)
        ):
            sale_price = home_val
            sell_costs = sale_price * (float(plan.home_selling_cost_pct) / 100.0)
            net_sale = max(0.0, sale_price - sell_costs)
            if plan.home_cost_basis > 0 and net_sale > float(plan.home_cost_basis):
                raw_gain = net_sale - float(plan.home_cost_basis)
                # IRS Section 121 MFJ $500,000 primary residence gain exclusion
                home_taxable_ltcg_nom = max(0.0, raw_gain - 500000.0)
            repl_price_nom = float(plan.home_replacement_price_today) * ((1.0 + home_apprec) ** t)
            buy_costs = repl_price_nom * (float(plan.home_buy_closing_cost_pct) / 100.0)
            home_cash_event_nom = (net_sale - mort_bal) - (repl_price_nom + buy_costs)
            home_val = repl_price_nom
            mort_bal = 0.0
            annual_pi = 0.0
            downsized_done = True
            downsize_net_proceeds_real = round(home_cash_event_nom / inf_factor, 2)
            downsize_taxable_gain_real = round(home_taxable_ltcg_nom / inf_factor, 2)

        if downsized_done and retired_fraction > 0 and plan.home_annual_expense_delta_today != 0:
            spending_nom = max(
                0.0,
                spending_nom + float(plan.home_annual_expense_delta_today) * inf_factor * scale_t,
            )

        home_equity_nom = max(0.0, home_val - mort_bal)

        # 6. Aggregate balances into 5 buckets for RMD + tax-aware withdrawal
        buckets = {k: 0.0 for k in ("cash", "taxable", "traditional", "roth", "hsa")}
        trad_primary = 0.0
        trad_spouse = 0.0
        trad_joint = 0.0
        weighted_taxable_basis_sum = 0.0
        taxable_bal_sum = 0.0

        for i, a in enumerate(accounts):
            b = max(0.0, acc_balances[i])
            buckets[a.account_type] += b
            if a.account_type == "traditional":
                if a.owner == "primary":
                    trad_primary += b
                elif a.owner == "spouse":
                    trad_spouse += b
                else:
                    trad_joint += b
            elif a.account_type == "taxable":
                weighted_taxable_basis_sum += b * (float(a.cost_basis_pct) / 100.0)
                taxable_bal_sum += b

        gain_fraction = (
            max(0.0, 1.0 - (weighted_taxable_basis_sum / taxable_bal_sum))
            if taxable_bal_sum > 0
            else 0.30
        )

        # Calculate RMDs starting at age 73
        rmd_nom = 0.0
        if t > 0:
            if p_alive and p_age >= 73 and trad_primary > 0:
                div = rmd_divisor(p_age)
                if div:
                    rmd_nom += trad_primary / div
            if s_alive and s_age >= 73 and trad_spouse > 0:
                div = rmd_divisor(s_age)
                if div:
                    rmd_nom += trad_spouse / div
            joint_rmd_age = max(p_age if p_alive else 0, s_age if s_alive else 0)
            if joint_rmd_age >= 73 and trad_joint > 0:
                div = rmd_divisor(joint_rmd_age)
                if div:
                    rmd_nom += trad_joint / div
        rmd_nom = min(buckets["traditional"], rmd_nom)

        # Deduct RMD from Traditional upfront
        buckets_after_rmd = dict(buckets)
        buckets_after_rmd["traditional"] = max(0.0, buckets_after_rmd["traditional"] - rmd_nom)

        # 6b. Roth Conversion Fill-the-Bracket Optimizer (Retire -> roth_conversion_end_age)
        roth_conv_nom = 0.0
        if (
            t > 0
            and plan.roth_conversion_bracket_pct > 0
            and retired_fraction > 0
            and p_age <= plan.roth_conversion_end_age
            and buckets_after_rmd["traditional"] > 0
        ):
            ceiling = _mfj_bracket_ceiling(plan.roth_conversion_bracket_pct, inf_factor)
            base_ord = rmd_nom + pension_nom + other_taxable_nom
            base_ltcg = taxable_div_nom + home_taxable_ltcg_nom
            base_ss_tax = _taxable_ss_amount(base_ord, base_ltcg, ss_nom)
            headroom = max(0.0, ceiling - (base_ord + base_ss_tax))
            if headroom > 100.0:
                roth_conv_nom = min(buckets_after_rmd["traditional"], headroom)
                buckets_after_rmd["traditional"] -= roth_conv_nom
                buckets_after_rmd["roth"] += roth_conv_nom

        # 7. Solve withdrawal & MFJ taxes via 3-pass fixed-point convergence
        est_tax = estimate_mfj_tax(
            ordinary_income=rmd_nom + roth_conv_nom + pension_nom + other_taxable_nom,
            ltcg_income=taxable_div_nom + home_taxable_ltcg_nom,
            ss_income=ss_nom,
            state_tax_rate_pct=plan.state_tax_rate_pct,
            inflation_factor=inf_factor,
        )

        # Portfolio cash inflow from taxable/cash dividends (only spent during retired years;
        # during accumulation only tax drag on taxable dividends occurs).
        home_in_nom = max(0.0, home_cash_event_nom)
        home_out_nom = max(0.0, -home_cash_event_nom)
        gross_outflow = spending_nom + healthcare_nom + milestones_nom + home_out_nom + est_tax
        non_portfolio_in = ss_nom + pension_nom + other_income_nom + rmd_nom + home_in_nom

        final_withdrawn = {k: 0.0 for k in buckets}
        final_shortfall = 0.0
        extra_draw = 0.0

        for _ in range(3):
            working_buckets = dict(buckets_after_rmd)
            gross_outflow = spending_nom + healthcare_nom + milestones_nom + home_out_nom + est_tax
            net_needed = gross_outflow - non_portfolio_in
            if net_needed > 0:
                shortfall, w_map = _deduct_buckets(working_buckets, net_needed, plan.withdrawal_strategy)
                extra_draw = net_needed - shortfall
                final_withdrawn = w_map
                final_shortfall = shortfall
            else:
                # Surplus (e.g., windfall milestone, home downsizing, or excess RMD) reinvested into taxable
                extra_draw = 0.0
                final_withdrawn = {k: 0.0 for k in buckets}
                final_shortfall = 0.0
                if (retired_fraction > 0 or milestones_nom < 0 or home_in_nom > 0) and (-net_needed) > 0:
                    working_buckets["taxable"] += -net_needed

            # Recompute taxes using actual Traditional + Roth Conversion + Taxable capital gain draws
            ord_inc = rmd_nom + roth_conv_nom + pension_nom + final_withdrawn["traditional"] + other_taxable_nom
            ltcg_inc = taxable_div_nom + home_taxable_ltcg_nom + final_withdrawn["taxable"] * gain_fraction
            est_tax = estimate_mfj_tax(
                ordinary_income=ord_inc,
                ltcg_income=ltcg_inc,
                ss_income=ss_nom,
                state_tax_rate_pct=plan.state_tax_rate_pct,
                inflation_factor=inf_factor,
            )

        # Persist updated bucket ratios back to per-account balances
        final_buckets = dict(buckets_after_rmd)
        net_needed_final = (spending_nom + healthcare_nom + milestones_nom + home_out_nom + est_tax) - non_portfolio_in
        surplus_reinvest_nom = 0.0
        if net_needed_final > 0:
            _deduct_buckets(final_buckets, net_needed_final, plan.withdrawal_strategy)
        elif (retired_fraction > 0 or milestones_nom < 0 or home_in_nom > 0) and (-net_needed_final) > 0:
            surplus_reinvest_nom = -net_needed_final
            final_buckets["taxable"] += surplus_reinvest_nom

        for b_key in buckets:
            orig_b = buckets[b_key]
            new_b = max(0.0, final_buckets[b_key])
            if orig_b > 0:
                ratio = new_b / orig_b
                for i, a in enumerate(accounts):
                    if a.account_type == b_key:
                        acc_balances[i] = max(0.0, acc_balances[i] * ratio)
            elif new_b > 0:
                # Reinvest surplus into first matching bucket account (or first account overall)
                placed = False
                for i, a in enumerate(accounts):
                    if a.account_type == b_key:
                        acc_balances[i] += new_b
                        placed = True
                        break
                if not placed and acc_balances:
                    acc_balances[0] += new_b

        total_end_nom = sum(final_buckets.values())
        total_end_real = total_end_nom / inf_factor
        portfolio_wd_nom = rmd_nom + extra_draw

        if total_end_nom > 0 and final_shortfall <= 1.0:
            funded_through_age = p_age

        if first_retire_idx is not None and t == first_retire_idx:
            retire_nest_egg_real = total_end_real
            retire_nest_egg_nominal = total_end_nom
            retire_dividend_real = total_div_nom / inf_factor
            retire_spending_plus_hc_real = max(1.0, (spending_nom + healthcare_nom) / inf_factor)

        final_ord_nom = rmd_nom + roth_conv_nom + pension_nom + final_withdrawn["traditional"] + other_taxable_nom
        final_ltcg_nom = taxable_div_nom + home_taxable_ltcg_nom + final_withdrawn["taxable"] * gain_fraction
        final_taxable_ss_nom = _taxable_ss_amount(final_ord_nom, final_ltcg_nom, ss_nom)
        magi_nom = final_ord_nom + final_ltcg_nom + final_taxable_ss_nom
        magi_history_nom.append(magi_nom / scale_t if scale_t > 0 else magi_nom)

        total_gross_inc_nom = ss_nom + roth_conv_nom + pension_nom + other_income_nom + taxable_div_nom + home_taxable_ltcg_nom + rmd_nom + final_withdrawn["traditional"] + final_withdrawn["taxable"] * gain_fraction
        eff_tax_pct = min(60.0, (est_tax / total_gross_inc_nom) * 100.0) if total_gross_inc_nom > 1.0 else 0.0

        taxes_real = est_tax / inf_factor
        lifetime_taxes_real += taxes_real
        roth_conv_real = roth_conv_nom / inf_factor
        lifetime_roth_converted_real += roth_conv_real

        net_cashflows_nom.append(contrib_nom + surplus_reinvest_nom - portfolio_wd_nom)

        yearly_rows.append(
            EndgameYearRow(
                year=year,
                primary_age=p_age,
                spouse_age=s_age,
                phase=phase,
                contributions_real=round(contrib_nom / inf_factor, 2),
                dividend_income_real=round(total_div_nom / inf_factor, 2),
                ss_income_real=round(ss_nom / inf_factor, 2),
                pension_income_real=round(pension_nom / inf_factor, 2),
                other_income_real=round(other_income_nom / inf_factor, 2),
                spending_real=round(spending_nom / inf_factor, 2),
                healthcare_real=round(healthcare_nom / inf_factor, 2),
                milestones_real=round(milestones_nom / inf_factor, 2),
                rmd_real=round(rmd_nom / inf_factor, 2),
                taxes_real=round(taxes_real, 2),
                portfolio_withdrawal_real=round(portfolio_wd_nom / inf_factor, 2),
                roth_conversion_real=round(roth_conv_real, 2),
                magi_real=round((magi_nom / scale_t) / inf_factor if scale_t > 0 else 0.0, 2),
                irmaa_tier=irmaa_tier,
                irmaa_surcharge_real=round(irmaa_surcharge_nom / inf_factor, 2),
                taxable_end_real=round(final_buckets["taxable"] / inf_factor, 2),
                traditional_end_real=round(final_buckets["traditional"] / inf_factor, 2),
                roth_end_real=round(final_buckets["roth"] / inf_factor, 2),
                hsa_end_real=round(final_buckets["hsa"] / inf_factor, 2),
                cash_end_real=round(final_buckets["cash"] / inf_factor, 2),
                total_end_real=round(total_end_real, 2),
                home_equity_real=round(home_equity_nom / inf_factor, 2),
                home_cash_event_real=round(home_cash_event_nom / inf_factor, 2),
                contributions_nominal=round(contrib_nom, 2),
                dividend_income_nominal=round(total_div_nom, 2),
                ss_income_nominal=round(ss_nom, 2),
                pension_income_nominal=round(pension_nom, 2),
                other_income_nominal=round(other_income_nom, 2),
                spending_nominal=round(spending_nom, 2),
                healthcare_nominal=round(healthcare_nom, 2),
                milestones_nominal=round(milestones_nom, 2),
                rmd_nominal=round(rmd_nom, 2),
                taxes_nominal=round(est_tax, 2),
                portfolio_withdrawal_nominal=round(portfolio_wd_nom, 2),
                roth_conversion_nominal=round(roth_conv_nom, 2),
                irmaa_surcharge_nominal=round(irmaa_surcharge_nom, 2),
                taxable_end_nominal=round(final_buckets["taxable"], 2),
                traditional_end_nominal=round(final_buckets["traditional"], 2),
                roth_end_nominal=round(final_buckets["roth"], 2),
                hsa_end_nominal=round(final_buckets["hsa"], 2),
                cash_end_nominal=round(final_buckets["cash"], 2),
                total_end_nominal=round(total_end_nom, 2),
                home_equity_nominal=round(home_equity_nom, 2),
                home_cash_event_nominal=round(home_cash_event_nom, 2),
                effective_tax_rate_pct=round(eff_tax_pct, 1),
                depleted=bool(total_end_nom <= 0.0 and final_shortfall > 1.0),
            )
        )

    # Monte Carlo simulation
    mc_summary = _run_monte_carlo_vectorized(
        plan=plan,
        initial_wealth=current_net_worth,
        net_cashflows_nominal=net_cashflows_nom,
        yearly_mu=yearly_mu,
        yearly_inf_step=yearly_inf_step,
        yearly_inf_cum=yearly_inf_cum,
        first_retire_idx=first_retire_idx,
        years=years_list,
        primary_ages=primary_ages_list,
    )

    # FI, Coast-FI, Dividend Coverage, SS & Pension summary metrics
    swr = max(0.01, float(plan.swr_pct) / 100.0)
    combined_ss_annual = primary_ss_base_annual + spouse_ss_base_annual
    combined_pension_annual = primary_pension_base_annual + spouse_pension_base_annual
    p_pen_real_at_start = (
        primary_pension_base_annual / ((1.0 + inf_rate) ** max(0, plan.primary_pension_start_age - plan.primary_age))
        if primary_pension_base_annual > 0
        else 0.0
    )
    s_pen_real_at_start = (
        spouse_pension_base_annual / ((1.0 + inf_rate) ** max(0, plan.spouse_pension_start_age - plan.spouse_age))
        if spouse_pension_base_annual > 0
        else 0.0
    )
    total_target_spend = float(plan.base_annual_spending) + (2.0 * float(plan.medicare_per_person))
    fi_number = total_target_spend / swr
    fi_net_spend = max(0.0, total_target_spend - combined_ss_annual - (p_pen_real_at_start + s_pen_real_at_start))
    fi_number_net_of_ss = fi_net_spend / swr

    fi_progress_pct = round(min(250.0, (current_net_worth / fi_number) * 100.0), 1) if fi_number > 0 else 100.0

    yrs_to_retire = max(0, plan.primary_retire_age - plan.primary_age)
    real_pre_r = max(0.005, (1.0 + pre_ret_r) / (1.0 + inf_rate) - 1.0)
    coast_fi_number = fi_number_net_of_ss / ((1.0 + real_pre_r) ** yrs_to_retire) if yrs_to_retire > 0 else fi_number_net_of_ss
    coast_fi_reached = current_net_worth >= coast_fi_number

    current_div_coverage_pct = (
        round((initial_div_annual / max(1.0, plan.base_annual_spending)) * 100.0, 1)
        if plan.base_annual_spending > 0
        else 0.0
    )

    retire_nest_real_val = (
        retire_nest_egg_real
        if retire_nest_egg_real is not None
        else yearly_rows[-1].total_end_real
    )
    retire_nest_nom_val = (
        retire_nest_egg_nominal
        if retire_nest_egg_nominal is not None
        else yearly_rows[-1].total_end_nominal
    )
    retire_div_val = (
        retire_dividend_real
        if retire_dividend_real is not None
        else yearly_rows[-1].dividend_income_real
    )
    retire_spend_hc_val = (
        retire_spending_plus_hc_real
        if retire_spending_plus_hc_real is not None
        else max(1.0, plan.base_annual_spending)
    )

    summary = EndgameSummaryMetrics(
        current_net_worth=round(current_net_worth, 2),
        taxable_total=round(initial_bucket_totals["taxable"], 2),
        traditional_total=round(initial_bucket_totals["traditional"], 2),
        roth_total=round(initial_bucket_totals["roth"], 2),
        hsa_total=round(initial_bucket_totals["hsa"], 2),
        cash_total=round(initial_bucket_totals["cash"], 2),
        fi_number=round(fi_number, 2),
        fi_number_net_of_ss=round(fi_number_net_of_ss, 2),
        fi_progress_pct=fi_progress_pct,
        coast_fi_number=round(coast_fi_number, 2),
        coast_fi_reached=bool(coast_fi_reached),
        projected_retire_nest_egg_real=round(retire_nest_real_val, 2),
        projected_retire_nest_egg_nominal=round(retire_nest_nom_val, 2),
        safe_annual_withdrawal=round(retire_nest_real_val * swr, 2),
        current_dividend_annual=round(initial_div_annual, 2),
        current_dividend_coverage_pct=current_div_coverage_pct,
        retire_dividend_annual_real=round(retire_div_val, 2),
        retire_dividend_coverage_pct=round((retire_div_val / retire_spend_hc_val) * 100.0, 1),
        primary_ss_annual=round(primary_ss_base_annual, 2),
        spouse_ss_annual=round(spouse_ss_base_annual, 2),
        combined_ss_monthly=round(combined_ss_annual / 12.0, 2),
        combined_ss_annual=round(combined_ss_annual, 2),
        primary_pension_annual=round(primary_pension_base_annual, 2),
        spouse_pension_annual=round(spouse_pension_base_annual, 2),
        combined_pension_monthly=round(combined_pension_annual / 12.0, 2),
        combined_pension_annual=round(combined_pension_annual, 2),
        lifetime_taxes_real=round(lifetime_taxes_real, 2),
        ending_legacy_real=round(yearly_rows[-1].total_end_real, 2),
        funded_through_age=int(funded_through_age),
        current_home_equity=round(max(0.0, float(plan.home_current_value) - float(plan.home_mortgage_balance)), 2),
        downsize_net_proceeds_real=downsize_net_proceeds_real,
        downsize_taxable_gain_real=downsize_taxable_gain_real,
        ending_home_equity_real=round(yearly_rows[-1].home_equity_real, 2),
        lifetime_roth_converted_real=round(lifetime_roth_converted_real, 2),
        irmaa_breach_years=int(irmaa_breach_years),
        lifetime_irmaa_real=round(lifetime_irmaa_real, 2),
    )

    return EndgameProjectionResponse(
        summary=summary,
        alpha_live=alpha_live,
        monte_carlo=mc_summary,
        yearly=yearly_rows,
        ss_matrix=compute_ss_claiming_matrix(plan),
    )


def list_scenarios(conn: sqlite3.Connection) -> List[EndgameScenarioItem]:
    rows = conn.execute(
        "SELECT id, name, description, plan_json, created_at, updated_at FROM endgame_scenarios ORDER BY id DESC"
    ).fetchall()
    items: List[EndgameScenarioItem] = []
    for r in rows:
        try:
            plan_obj = EndgamePlan.model_validate_json(r["plan_json"])
        except Exception:
            continue
        items.append(
            EndgameScenarioItem(
                id=int(r["id"]),
                name=r["name"],
                description=r["description"] or "",
                plan=plan_obj,
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        )
    return items


def save_scenario(
    conn: sqlite3.Connection,
    name: str,
    description: str = "",
    plan: Optional[EndgamePlan] = None,
) -> EndgameScenarioItem:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Scenario name is required.")
    plan_to_save = plan if plan is not None else get_or_create_plan(conn)
    now_iso = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO endgame_scenarios (name, description, plan_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (clean_name, (description or "").strip(), plan_to_save.model_dump_json(), now_iso, now_iso),
    )
    conn.commit()
    return EndgameScenarioItem(
        id=int(cur.lastrowid),
        name=clean_name,
        description=(description or "").strip(),
        plan=plan_to_save,
        created_at=now_iso,
        updated_at=now_iso,
    )


def delete_scenario(conn: sqlite3.Connection, scenario_id: int) -> None:
    cur = conn.execute("DELETE FROM endgame_scenarios WHERE id = ?", (int(scenario_id),))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError(f"Scenario {scenario_id} not found.")


def compare_scenarios(
    conn: sqlite3.Connection,
    scenario_ids: List[int],
    include_active: bool = True,
    active_plan: Optional[EndgamePlan] = None,
) -> EndgameScenarioCompareResponse:
    items: List[EndgameScenarioCompareItem] = []

    def _to_compare_item(key: str, name: str, description: str, p: EndgamePlan) -> EndgameScenarioCompareItem:
        proj = run_endgame_projection(conn, p)
        s = proj.summary
        mc = proj.monte_carlo
        return EndgameScenarioCompareItem(
            key=key,
            name=name,
            description=description,
            retire_ages_label=f"{p.primary_retire_age} / {p.spouse_retire_age}",
            success_rate_pct=mc.success_rate_pct,
            retire_nest_egg_real=s.projected_retire_nest_egg_real,
            fi_progress_pct=s.fi_progress_pct,
            ending_legacy_real=s.ending_legacy_real,
            lifetime_taxes_real=s.lifetime_taxes_real,
            funded_through_age=s.funded_through_age,
            retire_dividend_coverage_pct=s.retire_dividend_coverage_pct,
            combined_ss_monthly=s.combined_ss_monthly,
            combined_pension_monthly=s.combined_pension_monthly,
            trajectory=mc.bands,
        )

    if include_active:
        act = active_plan if active_plan is not None else get_or_create_plan(conn)
        items.append(_to_compare_item("active", "Active Plan", "Current working retirement plan", act))

    if scenario_ids:
        placeholders = ",".join("?" for _ in scenario_ids)
        rows = conn.execute(
            f"SELECT id, name, description, plan_json FROM endgame_scenarios WHERE id IN ({placeholders}) ORDER BY id DESC",
            [int(sid) for sid in scenario_ids],
        ).fetchall()
        for r in rows:
            try:
                sc_plan = EndgamePlan.model_validate_json(r["plan_json"])
            except Exception:
                continue
            items.append(
                _to_compare_item(
                    f"scenario_{r['id']}",
                    r["name"],
                    r["description"] or "",
                    sc_plan,
                )
            )

    return EndgameScenarioCompareResponse(items=items)


def get_cached_endgame_review(
    conn: sqlite3.Connection,
    plan: Optional[EndgamePlan] = None,
) -> Optional[EndgameAiReviewResponse]:
    cached = _get_cached_ai(conn, ENDGAME_REVIEW_CACHE_KEY)
    if not cached:
        return None
    try:
        current_plan = plan if plan is not None else get_or_create_plan(conn)
        current_fp = _plan_fingerprint(current_plan)
        cached_fp = cached.get("plan_fingerprint")
        if cached_fp:
            is_stale = str(cached_fp) != current_fp
        else:
            row = conn.execute("SELECT updated_at FROM endgame_plan WHERE id = 1").fetchone()
            is_stale = bool(
                row
                and row["updated_at"]
                and cached.get("generated_at")
                and str(row["updated_at"]) > str(cached["generated_at"])
            )
        data = dict(cached)
        data["cached"] = True
        data["is_stale"] = is_stale
        data.setdefault("plan_fingerprint", cached_fp)
        return EndgameAiReviewResponse(**data)
    except Exception:
        return None


def generate_endgame_review(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
) -> EndgameAiReviewResponse:
    plan = get_or_create_plan(conn)
    current_fp = _plan_fingerprint(plan)

    if not force_refresh:
        cached = get_cached_endgame_review(conn, plan=plan)
        if (
            cached is not None
            and not cached.is_stale
            and cached.model_used.startswith("local:") == bool(local_only)
        ):
            return cached

    proj = run_endgame_projection(conn, plan)

    api_key = "" if local_only else _require_gemini_key(conn)

    context = {
        "household": {
            "primary_age": plan.primary_age,
            "primary_retire_age": plan.primary_retire_age,
            "primary_life_expectancy": plan.primary_life_expectancy,
            "spouse_age": plan.spouse_age,
            "spouse_retire_age": plan.spouse_retire_age,
            "spouse_life_expectancy": plan.spouse_life_expectancy,
            "filing_status": "Married Filing Jointly",
            "state_tax_rate_pct": plan.state_tax_rate_pct,
            "withdrawal_strategy": plan.withdrawal_strategy,
        },
        "social_security": {
            "primary_claim_age": plan.primary_ss_claim_age,
            "primary_annual_at_claim": proj.summary.primary_ss_annual,
            "spouse_claim_age": plan.spouse_ss_claim_age,
            "spouse_annual_at_claim": proj.summary.spouse_ss_annual,
            "combined_monthly": proj.summary.combined_ss_monthly,
        },
        "pensions": {
            "primary_monthly": plan.primary_pension_monthly,
            "primary_start_age": plan.primary_pension_start_age,
            "primary_cola_pct": plan.primary_pension_cola_pct,
            "primary_survivor_pct": plan.primary_pension_survivor_pct,
            "spouse_monthly": plan.spouse_pension_monthly,
            "spouse_start_age": plan.spouse_pension_start_age,
            "spouse_cola_pct": plan.spouse_pension_cola_pct,
            "spouse_survivor_pct": plan.spouse_pension_survivor_pct,
            "combined_monthly": proj.summary.combined_pension_monthly,
        },
        "primary_home": {
            "current_value": plan.home_current_value,
            "current_equity": proj.summary.current_home_equity,
            "downsize_enabled": plan.home_downsize_enabled,
            "downsize_age": plan.home_downsize_age,
            "replacement_price_today": plan.home_replacement_price_today,
            "downsize_net_proceeds_real": proj.summary.downsize_net_proceeds_real,
            "downsize_taxable_gain_real": proj.summary.downsize_taxable_gain_real,
            "ending_home_equity_real": proj.summary.ending_home_equity_real,
        },
        "spending_and_healthcare": {
            "base_annual_spending": plan.base_annual_spending,
            "go_go_mult": plan.go_go_multiplier,
            "slow_go_age": plan.slow_go_age,
            "slow_go_mult": plan.slow_go_multiplier,
            "no_go_age": plan.no_go_age,
            "no_go_mult": plan.no_go_multiplier,
            "pre65_healthcare_per_person": plan.pre65_healthcare_per_person,
            "medicare_per_person": plan.medicare_per_person,
            "milestones_count": len(plan.milestones),
        },
        "summary_metrics": proj.summary.model_dump(),
        "monte_carlo": {
            "trials": proj.monte_carlo.trials,
            "success_rate_pct": proj.monte_carlo.success_rate_pct,
            "median_ending_real": proj.monte_carlo.median_ending_real,
            "p10_ending_real": proj.monte_carlo.p10_ending_real,
            "worst_depletion_age": proj.monte_carlo.worst_depletion_age,
            "year1_crash_stress_pct": plan.stress_year1_crash_pct,
            "stress_regime": plan.stress_regime,
            "guardrails_enabled": plan.guardrails_enabled,
            "roth_conversion_bracket_pct": plan.roth_conversion_bracket_pct,
            "lifetime_roth_converted_real": proj.summary.lifetime_roth_converted_real,
            "irmaa_breach_years": proj.summary.irmaa_breach_years,
            "lifetime_irmaa_real": proj.summary.lifetime_irmaa_real,
        },
        "alpha_live_sync": proj.alpha_live.model_dump(),
    }

    opening_tape_ctx: Dict[str, Any] = {}
    try:
        opening_tape_ctx = summarize_opening_tape_for_ai()
    except Exception:
        opening_tape_ctx = {}
    if opening_tape_ctx:
        context["market_opening_tape"] = opening_tape_ctx

    prompt = (
        "You are a fee-only Certified Financial Planner (CFP) reviewing a Married Filing Jointly retirement plan.\n"
        "Use ONLY the structured numbers below. Evaluate Monte Carlo probability, tax-bucket diversification "
        "(Taxable vs Traditional vs Roth vs HSA), sequence-of-returns risk around retirement age & pre-65 healthcare bridge, "
        "dual Social Security claiming timing, fixed-benefit pension inflation drag & survivor coverage, RMD tax drag, and dividend coverage. "
        "Treat any market_opening_tape strictly as short-term macro backdrop for near-term cash-buffer or sequence-of-returns pacing, never letting a single session's futures move override multi-decade retirement fundamentals.\n\n"
        f"Plan Snapshot:\n{json.dumps(context, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "grade": readiness letter grade ("A", "A-", "B+", "B", "B-", "C+", "C", or "D")\n'
        '- "readiness_verdict": short 2-5 word status ("On Track", "Strong Position", "Tight Margin", or "Needs Adjustment")\n'
        '- "summary": concise 2-3 sentence overall assessment referencing exact Monte Carlo % and net worth/spending balance\n'
        '- "strengths": array of 2-3 concise bullet strings\n'
        '- "risks": array of 2-4 concise bullet strings (sequence risk, healthcare bridge, RMD tax spike, SS timing, etc.)\n'
        '- "action_plan": array of 3 concrete, quantified optimization levers to consider next\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=150)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25, timeout=150)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    now_iso = datetime.now(timezone.utc).isoformat()
    result_dict = {
        "grade": str(parsed.get("grade") or "B").strip()[:4] or "B",
        "readiness_verdict": str(parsed.get("readiness_verdict") or "On Track").strip()[:40],
        "summary": str(parsed.get("summary") or "").strip(),
        "strengths": _str_list(parsed.get("strengths"), 4),
        "risks": _str_list(parsed.get("risks"), 4),
        "action_plan": _str_list(parsed.get("action_plan"), 4),
        "model_used": actual_model,
        "generated_at": now_iso,
        "cached": False,
        "is_stale": False,
        "plan_fingerprint": current_fp,
    }
    _save_cached_ai(conn, ENDGAME_REVIEW_CACHE_KEY, result_dict, actual_model)
    return EndgameAiReviewResponse(**result_dict)
