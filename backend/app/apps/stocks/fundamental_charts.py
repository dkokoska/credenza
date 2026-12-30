"""Multi-stock, multi-indicator fundamental chart workbench powered by SEC EDGAR XBRL.

Reuses ``_get_cik_map`` (``filings.py``) and ``_fetch_xbrl_companyfacts`` (``durability.py``)
for keyless 10-20Y Annual (10-K/20-F), Quarterly (10-Q + YTD/Q4 derivations), and TTM
time series, with a graceful ``yfinance`` fallback for tickers without usable XBRL data.
Caches per-symbol extracted datasets in SQLite (``alpha_fundamental_chart_cache``, 12h TTL)
and stores user-saved chart configurations in ``alpha_saved_fundamental_charts``.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import uuid

from .durability import _fetch_xbrl_companyfacts, _safe_float
from .filings import _get_cik_map

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 12 * 3600
_MAX_SYMBOLS = 5

INDICATOR_CATALOG: List[Dict[str, str]] = [
    # Income Statement
    {"key": "revenue", "label": "Revenue", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "gross_profit", "label": "Gross Profit", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "operating_income", "label": "Operating Income", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "net_income", "label": "Net Income", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "rd_expense", "label": "R&D Expense", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "sga_expense", "label": "SG&A Expense", "category": "Income", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "eps_diluted", "label": "EPS (Diluted)", "category": "Income", "unit": "per_share", "kind": "flow", "default_chart": "bar"},
    # Cash Flow
    {"key": "operating_cashflow", "label": "Operating Cash Flow", "category": "Cash Flow", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "capex", "label": "CapEx", "category": "Cash Flow", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "free_cashflow", "label": "Free Cash Flow", "category": "Cash Flow", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    {"key": "fcf_per_share", "label": "FCF / Share", "category": "Cash Flow", "unit": "per_share", "kind": "ratio", "default_chart": "line"},
    {"key": "sbc", "label": "Stock-Based Comp", "category": "Cash Flow", "unit": "usd", "kind": "flow", "default_chart": "bar"},
    # Margins & Returns
    {"key": "gross_margin", "label": "Gross Margin", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    {"key": "operating_margin", "label": "Operating Margin", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    {"key": "net_margin", "label": "Net Margin", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    {"key": "fcf_margin", "label": "FCF Margin", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    {"key": "roe", "label": "ROE", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    {"key": "roic", "label": "ROIC", "category": "Margins & Returns", "unit": "pct", "kind": "ratio", "default_chart": "line"},
    # Growth (YoY %)
    {"key": "revenue_growth", "label": "Revenue Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    {"key": "gross_profit_growth", "label": "Gross Profit Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    {"key": "operating_income_growth", "label": "Operating Income Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    {"key": "net_income_growth", "label": "Net Income Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    {"key": "fcf_growth", "label": "FCF Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    {"key": "eps_growth", "label": "EPS Growth", "category": "Growth", "unit": "pct", "kind": "growth", "default_chart": "line"},
    # Balance Sheet & Shares
    {"key": "cash", "label": "Cash & Short-Term Inv.", "category": "Balance Sheet & Shares", "unit": "usd", "kind": "instant", "default_chart": "bar"},
    {"key": "total_debt", "label": "Total Debt", "category": "Balance Sheet & Shares", "unit": "usd", "kind": "instant", "default_chart": "bar"},
    {"key": "net_cash", "label": "Net Cash", "category": "Balance Sheet & Shares", "unit": "usd", "kind": "instant", "default_chart": "bar"},
    {"key": "equity", "label": "Stockholders' Equity", "category": "Balance Sheet & Shares", "unit": "usd", "kind": "instant", "default_chart": "bar"},
    {"key": "shares_diluted", "label": "Shares Outstanding", "category": "Balance Sheet & Shares", "unit": "shares", "kind": "instant", "default_chart": "line"},
]

INDICATOR_META: Dict[str, Dict[str, str]] = {item["key"]: item for item in INDICATOR_CATALOG}

# SEC EDGAR XBRL concept tag priority lists: (tags, unit_keys, kind)
_XBRL_TAG_SPECS: Dict[str, Tuple[Tuple[str, ...], Tuple[str, ...], str]] = {
    "revenue": (
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "SalesRevenueGoodsNet",
            "TotalRevenuesAndOtherIncome",
            "Revenue",
        ),
        ("USD",),
        "flow",
    ),
    "gross_profit": (
        ("GrossProfit",),
        ("USD",),
        "flow",
    ),
    "operating_income": (
        ("OperatingIncomeLoss", "IncomeLossFromOperations"),
        ("USD",),
        "flow",
    ),
    "net_income": (
        ("NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"),
        ("USD",),
        "flow",
    ),
    "rd_expense": (
        ("ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
        ("USD",),
        "flow",
    ),
    "sga_expense": (
        ("SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"),
        ("USD",),
        "flow",
    ),
    "eps_diluted": (
        ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
        ("USD/shares",),
        "flow",
    ),
    "operating_cashflow": (
        (
            "NetCashProvidedByUsedInOperatingActivities",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        ),
        ("USD",),
        "flow",
    ),
    "capex": (
        (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
            "CapitalExpendituresIncurredButNotYetPaid",
        ),
        ("USD",),
        "flow",
    ),
    "sbc": (
        ("ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"),
        ("USD",),
        "flow",
    ),
    "cash": (
        (
            "CashCashEquivalentsAndShortTermInvestments",
            "CashAndCashEquivalentsAtCarryingValue",
            "CashAndCashEquivalents",
        ),
        ("USD",),
        "instant",
    ),
    "long_term_debt": (
        ("LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"),
        ("USD",),
        "instant",
    ),
    "short_term_debt": (
        ("ShortTermBorrowings", "LongTermDebtCurrent", "DebtCurrent", "CommercialPaper"),
        ("USD",),
        "instant",
    ),
    "equity": (
        (
            "StockholdersEquity",
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
            "Equity",
        ),
        ("USD",),
        "instant",
    ),
    "shares_diluted": (
        (
            "CommonStockSharesOutstanding",
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "EntityCommonStockSharesOutstanding",
        ),
        ("shares",),
        "instant",
    ),
}

_ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"}
_QUARTER_FORMS = {"10-Q", "10-Q/A", "10-K", "10-K/A", "20-F", "20-F/A"}


def ensure_fundamental_chart_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alpha_fundamental_chart_cache (
            symbol TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alpha_saved_fundamental_charts (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            config_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _parse_date(val: Any) -> Optional[datetime]:
    s = str(val or "")[:10]
    if len(s) != 10:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        return None


def _quarter_label(dt: datetime) -> Tuple[str, str]:
    """Return canonical calendar quarter key ('YYYY-Q#') and display label ('Q# \'YY')."""
    q = (dt.month - 1) // 3 + 1
    yy = f"{dt.year % 100:02d}"
    return f"{dt.year}-Q{q}", f"Q{q} '{yy}"


def _annual_label(dt: datetime) -> Tuple[str, str]:
    yr = str(dt.year)
    return yr, f"FY '{dt.year % 100:02d}"


def _collect_unit_items(facts_root: Dict[str, Any], tags: Tuple[str, ...], unit_keys: Tuple[str, ...]) -> List[Tuple[int, Dict[str, Any]]]:
    """Collect XBRL items across taxonomies, retaining tag priority index."""
    facts = facts_root.get("facts") or {}
    collected: List[Tuple[int, Dict[str, Any]]] = []
    for taxonomy in ("us-gaap", "ifrs-full", "dei"):
        tax_map = facts.get(taxonomy)
        if not isinstance(tax_map, dict):
            continue
        for priority, tag in enumerate(tags):
            concept = tax_map.get(tag)
            if not isinstance(concept, dict):
                continue
            units_dict = concept.get("units") or {}
            for uk in unit_keys:
                items = units_dict.get(uk)
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            collected.append((priority, item))
    return collected


def _better_candidate(
    prev: Optional[Tuple[int, str, float, str]],
    priority: int,
    filed: str,
    val: float,
    end_s: str,
) -> Tuple[int, str, float, str]:
    """Pick the most recently filed value, breaking ties by tag priority (lower is better)."""
    if prev is None:
        return (priority, filed, val, end_s)
    prev_prio, prev_filed, _, _ = prev
    # Prefer newer filing unless it's much older tag replacement with identical date
    if filed > prev_filed:
        return (priority, filed, val, end_s)
    if filed == prev_filed and priority < prev_prio:
        return (priority, filed, val, end_s)
    return prev


def _extract_xbrl_series(
    facts_root: Dict[str, Any],
    tags: Tuple[str, ...],
    unit_keys: Tuple[str, ...],
    kind: str,
) -> Tuple[Dict[str, Tuple[str, float]], Dict[str, Tuple[str, float]]]:
    """Return (annual_map, quarterly_map) keyed by period_key -> (end_date, value).

    Handles standalone 10-Q quarters, YTD 6M/9M differencing (common for cash flow / CapEx),
    and Q4 derivation from FY - (Q1 + Q2 + Q3).
    """
    items = _collect_unit_items(facts_root, tags, unit_keys)
    if not items:
        return {}, {}

    # Annual best candidates keyed by year ('YYYY')
    annual_best: Dict[str, Tuple[int, str, float, str]] = {}
    # Standalone quarters keyed by exact end_date string
    q_direct_by_end: Dict[str, Tuple[int, str, float, str]] = {}
    # YTD duration items keyed by (start_date, end_date)
    ytd_6m: Dict[str, Tuple[int, str, float, str, str]] = {}  # end_s -> (prio, filed, val, start_s, end_s)
    ytd_9m: Dict[str, Tuple[int, str, float, str, str]] = {}
    fy_by_end: Dict[str, Tuple[int, str, float, str, str]] = {}
    # Instant items keyed by period key
    q_instant_best: Dict[str, Tuple[int, str, float, str]] = {}

    for prio, item in items:
        form = str(item.get("form") or "").upper()
        val = _safe_float(item.get("val"))
        if val is None:
            continue
        end_s = str(item.get("end") or "")[:10]
        dt_end = _parse_date(end_s)
        if dt_end is None:
            continue
        filed = str(item.get("filed") or "")

        if kind == "instant":
            if form in _ANNUAL_FORMS:
                yr_key, _ = _annual_label(dt_end)
                annual_best[yr_key] = _better_candidate(annual_best.get(yr_key), prio, filed, val, end_s)
            if form in _QUARTER_FORMS:
                qk, _ = _quarter_label(dt_end)
                prev = q_instant_best.get(qk)
                if prev is None or end_s > prev[3] or (end_s == prev[3] and (filed > prev[1] or (filed == prev[1] and prio < prev[0]))):
                    q_instant_best[qk] = (prio, filed, val, end_s)
            continue

        # Flow / EPS requires start and end date
        start_s = str(item.get("start") or "")[:10]
        dt_start = _parse_date(start_s)
        if dt_start is None:
            continue
        days = (dt_end - dt_start).days

        if form in _ANNUAL_FORMS and 300 <= days <= 400:
            yr_key, _ = _annual_label(dt_end)
            annual_best[yr_key] = _better_candidate(annual_best.get(yr_key), prio, filed, val, end_s)
            prev_fy = fy_by_end.get(end_s)
            if prev_fy is None or filed > prev_fy[1] or (filed == prev_fy[1] and prio < prev_fy[0]):
                fy_by_end[end_s] = (prio, filed, val, start_s, end_s)
        elif form in _QUARTER_FORMS:
            if 70 <= days <= 115:
                q_direct_by_end[end_s] = _better_candidate(q_direct_by_end.get(end_s), prio, filed, val, end_s)
            elif 160 <= days <= 205:
                prev_6 = ytd_6m.get(end_s)
                if prev_6 is None or filed > prev_6[1] or (filed == prev_6[1] and prio < prev_6[0]):
                    ytd_6m[end_s] = (prio, filed, val, start_s, end_s)
            elif 250 <= days <= 295:
                prev_9 = ytd_9m.get(end_s)
                if prev_9 is None or filed > prev_9[1] or (filed == prev_9[1] and prio < prev_9[0]):
                    ytd_9m[end_s] = (prio, filed, val, start_s, end_s)

    annual_out: Dict[str, Tuple[str, float]] = {
        yr: (end_s, val) for yr, (_, _, val, end_s) in annual_best.items()
    }

    if kind == "instant":
        q_out = {qk: (end_s, val) for qk, (_, _, val, end_s) in q_instant_best.items()}
        return annual_out, q_out

    # Build direct quarter dict keyed by exact end_date
    q_values_by_end: Dict[str, float] = {end_s: entry[2] for end_s, entry in q_direct_by_end.items()}

    # Helper to look up a value near a target end_date within tolerance days
    def _find_near(mapping: Dict[str, Any], target: datetime, tol_days: int = 20) -> Optional[Tuple[str, float]]:
        best: Optional[Tuple[int, str, float]] = None
        for es, entry in mapping.items():
            dt = _parse_date(es)
            if dt is None:
                continue
            diff = abs((dt - target).days)
            if diff <= tol_days:
                val = entry[2] if isinstance(entry, tuple) else float(entry)
                if best is None or diff < best[0]:
                    best = (diff, es, val)
        return (best[1], best[2]) if best else None

    # Derive standalone Q2 from 6M - Q1 when missing
    for end_s, (_, _, val_6m, start_s, _) in sorted(ytd_6m.items()):
        if end_s in q_values_by_end:
            continue
        dt_start = _parse_date(start_s)
        dt_end = _parse_date(end_s)
        if not dt_start or not dt_end:
            continue
        q1_target = dt_start + timedelta(days=91)
        q1_hit = _find_near(q_direct_by_end, q1_target, tol_days=22)
        if q1_hit:
            q_values_by_end[end_s] = val_6m - q1_hit[1]

    # Derive standalone Q3 from 9M - 6M when missing
    for end_s, (_, _, val_9m, start_s, _) in sorted(ytd_9m.items()):
        if end_s in q_values_by_end:
            continue
        dt_start = _parse_date(start_s)
        if not dt_start:
            continue
        m6_target = dt_start + timedelta(days=182)
        m6_hit = _find_near(ytd_6m, m6_target, tol_days=22)
        if m6_hit:
            q_values_by_end[end_s] = val_9m - m6_hit[1]

    # Derive standalone Q4 = FY - (Q1 + Q2 + Q3) when missing
    for end_s, (_, _, val_fy, start_s, _) in sorted(fy_by_end.items()):
        if end_s in q_values_by_end:
            continue
        dt_start = _parse_date(start_s)
        dt_end = _parse_date(end_s)
        if not dt_start or not dt_end:
            continue
        # First try FY - 9M (most direct & accurate)
        m9_target = dt_end - timedelta(days=91)
        m9_hit = _find_near(ytd_9m, m9_target, tol_days=22)
        if m9_hit and m9_hit[0] > start_s:
            q_values_by_end[end_s] = val_fy - m9_hit[1]
            continue
        # Otherwise try FY - (Q1 + Q2 + Q3)
        q_in_fy = []
        for qs, qv in q_values_by_end.items():
            qdt = _parse_date(qs)
            if qdt and dt_start < qdt < dt_end - timedelta(days=30):
                q_in_fy.append((qs, qv))
        if len(q_in_fy) == 3:
            q_values_by_end[end_s] = val_fy - sum(qv for _, qv in q_in_fy)

    # Map exact end_dates into canonical calendar quarter keys (keep latest end_date on collision)
    q_by_key: Dict[str, Tuple[str, float]] = {}
    for end_s, val in sorted(q_values_by_end.items()):
        dt_end = _parse_date(end_s)
        if dt_end is None:
            continue
        qk, _ = _quarter_label(dt_end)
        prev = q_by_key.get(qk)
        if prev is None or end_s >= prev[0]:
            q_by_key[qk] = (end_s, val)

    return annual_out, q_by_key


def _round_metric(val: Optional[float], unit: str) -> Optional[float]:
    if val is None:
        return None
    if unit == "pct":
        return round(val, 2)
    if unit == "per_share":
        return round(val, 4)
    return round(val, 2)


def _compute_ttm_flows(q_series: Dict[str, Tuple[str, float]]) -> Dict[str, Tuple[str, float]]:
    """Compute rolling 4-quarter sum for flow metrics across sorted quarter keys."""
    ordered = sorted(q_series.items(), key=lambda kv: kv[1][0])
    out: Dict[str, Tuple[str, float]] = {}
    for i in range(3, len(ordered)):
        window = ordered[i - 3 : i + 1]
        d0 = _parse_date(window[0][1][0])
        d3 = _parse_date(window[3][1][0])
        if not d0 or not d3:
            continue
        span = (d3 - d0).days
        # 4 consecutive quarters span ~270 days (end-to-end)
        if 220 <= span <= 320:
            qk = window[3][0]
            end_s = window[3][1][0]
            total = sum(item[1][1] for item in window)
            out[qk] = (end_s, total)
    return out


def _quarter_prev_year_key(qk: str) -> Optional[str]:
    try:
        yr_s, q_s = qk.split("-Q")
        return f"{int(yr_s) - 1}-Q{q_s}"
    except Exception:
        return None


def _compute_yoy_growth(
    series: Dict[str, Tuple[str, float]],
    mode: str,
) -> Dict[str, Tuple[str, float]]:
    """Compute YoY % growth series."""
    out: Dict[str, Tuple[str, float]] = {}
    for key, (end_s, val) in sorted(series.items()):
        if mode == "annual":
            try:
                prev_key = str(int(key) - 1)
            except ValueError:
                continue
        else:
            prev_key = _quarter_prev_year_key(key)
            if not prev_key:
                continue
        prev = series.get(prev_key)
        if not prev:
            continue
        prev_val = prev[1]
        if prev_val is None or abs(prev_val) < 1e-9:
            continue
        pct = ((val - prev_val) / abs(prev_val)) * 100.0
        # Guard against extreme outliers when denominator is tiny for ratios/EPS
        if abs(pct) > 50000:
            continue
        out[key] = (end_s, pct)
    return out


def _safe_ratio_pct(
    num: Dict[str, Tuple[str, float]],
    den: Dict[str, Tuple[str, float]],
) -> Dict[str, Tuple[str, float]]:
    out: Dict[str, Tuple[str, float]] = {}
    for key, (end_s, n_val) in num.items():
        d_item = den.get(key)
        if not d_item or d_item[1] is None or abs(d_item[1]) < 1e-9:
            continue
        if d_item[1] < 0:
            continue
        out[key] = (end_s, (n_val / d_item[1]) * 100.0)
    return out


def _build_derived_and_pack(
    raw_annual: Dict[str, Dict[str, Tuple[str, float]]],
    raw_quarterly: Dict[str, Dict[str, Tuple[str, float]]],
    symbol: str,
    entity_name: str,
    source: str,
) -> Dict[str, Any]:
    """Build annual, quarterly, and ttm indicator dicts with derived metrics & YoY growth."""
    # CapEx is reported as positive payment in XBRL; keep positive for display
    for bucket in (raw_annual, raw_quarterly):
        cap = bucket.get("capex") or {}
        if cap:
            bucket["capex"] = {k: (es, abs(v)) for k, (es, v) in cap.items()}

    # Combine total_debt = long_term_debt + short_term_debt (if either present)
    def _build_debt_and_cash(bucket: Dict[str, Dict[str, Tuple[str, float]]]) -> None:
        ltd = bucket.get("long_term_debt") or {}
        std = bucket.get("short_term_debt") or {}
        all_keys = sorted(set(ltd.keys()) | set(std.keys()))
        total_debt: Dict[str, Tuple[str, float]] = {}
        for k in all_keys:
            l_item = ltd.get(k)
            s_item = std.get(k)
            es = (l_item or s_item)[0]  # type: ignore[index]
            total_debt[k] = (es, (l_item[1] if l_item else 0.0) + (s_item[1] if s_item else 0.0))
        if total_debt:
            bucket["total_debt"] = total_debt
        cash = bucket.get("cash") or {}
        if cash:
            net_cash: Dict[str, Tuple[str, float]] = {}
            for k, (es, c_val) in cash.items():
                d_val = total_debt[k][1] if k in total_debt else 0.0
                net_cash[k] = (es, c_val - d_val)
            bucket["net_cash"] = net_cash

    _build_debt_and_cash(raw_annual)
    _build_debt_and_cash(raw_quarterly)

    # Free Cash Flow = operating_cashflow - abs(capex)
    def _build_fcf(bucket: Dict[str, Dict[str, Tuple[str, float]]]) -> None:
        ocf = bucket.get("operating_cashflow") or {}
        cap = bucket.get("capex") or {}
        if ocf:
            fcf: Dict[str, Tuple[str, float]] = {}
            for k, (es, o_val) in ocf.items():
                c_val = abs(cap[k][1]) if k in cap else 0.0
                if k in cap or o_val != 0:
                    fcf[k] = (es, o_val - c_val)
            if fcf:
                bucket["free_cashflow"] = fcf

    _build_fcf(raw_annual)
    _build_fcf(raw_quarterly)

    # Build TTM bucket
    ttm_bucket: Dict[str, Dict[str, Tuple[str, float]]] = {}
    for key, series in raw_quarterly.items():
        if key in ("long_term_debt", "short_term_debt"):
            continue
        meta = INDICATOR_META.get(key)
        if meta and meta["kind"] == "instant":
            ttm_bucket[key] = dict(series)
        elif key in ("revenue", "gross_profit", "operating_income", "net_income", "rd_expense", "sga_expense", "eps_diluted", "operating_cashflow", "capex", "free_cashflow", "sbc"):
            ttm_bucket[key] = _compute_ttm_flows(series)

    # Compute margins, returns, per-share, and YoY growth per mode
    modes_raw: Dict[str, Dict[str, Dict[str, Tuple[str, float]]]] = {
        "annual": raw_annual,
        "quarterly": raw_quarterly,
        "ttm": ttm_bucket,
    }

    for mode, bucket in modes_raw.items():
        rev = bucket.get("revenue") or {}
        gp = bucket.get("gross_profit") or {}
        op = bucket.get("operating_income") or {}
        ni = bucket.get("net_income") or {}
        fcf = bucket.get("free_cashflow") or {}
        eps = bucket.get("eps_diluted") or {}
        eq = bucket.get("equity") or {}
        debt = bucket.get("total_debt") or {}
        cash = bucket.get("cash") or {}
        shares = bucket.get("shares_diluted") or {}

        # Margins
        if gp and rev:
            bucket["gross_margin"] = _safe_ratio_pct(gp, rev)
        if op and rev:
            bucket["operating_margin"] = _safe_ratio_pct(op, rev)
        if ni and rev:
            bucket["net_margin"] = _safe_ratio_pct(ni, rev)
        if fcf and rev:
            bucket["fcf_margin"] = _safe_ratio_pct(fcf, rev)

        # FCF per share
        if fcf and shares:
            fps: Dict[str, Tuple[str, float]] = {}
            for k, (es, f_val) in fcf.items():
                sh = shares.get(k)
                if sh and sh[1] and sh[1] > 0:
                    fps[k] = (es, f_val / sh[1])
            if fps:
                bucket["fcf_per_share"] = fps

        # ROE / ROIC (use TTM numerator on quarterly so returns stay annualized)
        ret_ni = ni if mode in ("annual", "ttm") else (ttm_bucket.get("net_income") or {})
        ret_op = op if mode in ("annual", "ttm") else (ttm_bucket.get("operating_income") or {})
        if ret_ni and eq:
            bucket["roe"] = _safe_ratio_pct(ret_ni, eq)
        if ret_op and eq:
            inv_cap: Dict[str, Tuple[str, float]] = {}
            for k, (es, e_val) in eq.items():
                d_val = debt[k][1] if k in debt else 0.0
                c_val = cash[k][1] if k in cash else 0.0
                ic = e_val + d_val - c_val
                if ic > 0:
                    inv_cap[k] = (es, ic)
            if inv_cap:
                nopat = {k: (es, v * 0.79) for k, (es, v) in ret_op.items()}
                bucket["roic"] = _safe_ratio_pct(nopat, inv_cap)

        # YoY Growth
        growth_mode = "annual" if mode == "annual" else "quarterly"
        for base_key, g_key in (
            ("revenue", "revenue_growth"),
            ("gross_profit", "gross_profit_growth"),
            ("operating_income", "operating_income_growth"),
            ("net_income", "net_income_growth"),
            ("free_cashflow", "fcf_growth"),
            ("eps_diluted", "eps_growth"),
        ):
            base_s = bucket.get(base_key)
            if base_s:
                g_s = _compute_yoy_growth(base_s, growth_mode)
                if g_s:
                    bucket[g_key] = g_s

    # Format into serializable points lists sorted by end_date
    def _serialize_bucket(bucket: Dict[str, Dict[str, Tuple[str, float]]], mode: str) -> Dict[str, List[Dict[str, Any]]]:
        out: Dict[str, List[Dict[str, Any]]] = {}
        for ind_key in INDICATOR_META:
            series = bucket.get(ind_key)
            if not series:
                continue
            unit = INDICATOR_META[ind_key]["unit"]
            pts: List[Dict[str, Any]] = []
            for pk, (end_s, val) in sorted(series.items(), key=lambda kv: kv[1][0]):
                dt = _parse_date(end_s)
                if dt is None:
                    continue
                if mode == "annual":
                    _, label = _annual_label(dt)
                else:
                    _, label = _quarter_label(dt)
                rval = _round_metric(val, unit)
                if rval is None:
                    continue
                pts.append({
                    "period": pk,
                    "label": label,
                    "end_date": end_s,
                    "value": rval,
                })
            if pts:
                out[ind_key] = pts
        return out

    return {
        "symbol": symbol,
        "name": entity_name,
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "annual": _serialize_bucket(raw_annual, "annual"),
        "quarterly": _serialize_bucket(raw_quarterly, "quarterly"),
        "ttm": _serialize_bucket(ttm_bucket, "ttm"),
    }


def _extract_from_yfinance(symbol: str) -> Optional[Dict[str, Any]]:
    """Graceful fallback for ETFs/ADRs/foreign stocks missing SEC XBRL companyfacts."""
    try:
        import yfinance as yf
    except Exception:
        return None
    try:
        t = yf.Ticker(symbol)
        name = symbol
        try:
            info = t.info or {}
            name = str(info.get("shortName") or info.get("longName") or symbol)
        except Exception:
            pass

        def _pull_df(df: Any, candidates: Tuple[str, ...], is_annual: bool) -> Dict[str, Tuple[str, float]]:
            out: Dict[str, Tuple[str, float]] = {}
            if df is None or not hasattr(df, "empty") or df.empty:
                return out
            idx_map = {str(r).strip().lower(): r for r in df.index}
            row_key = None
            for cand in candidates:
                if cand.lower() in idx_map:
                    row_key = idx_map[cand.lower()]
                    break
            if row_key is None:
                return out
            for col in df.columns:
                dt = col if hasattr(col, "year") else _parse_date(str(col)[:10])
                if not dt:
                    continue
                val = _safe_float(df.loc[row_key, col])
                if val is None:
                    continue
                end_s = dt.strftime("%Y-%m-%d")
                pk, _ = _annual_label(dt) if is_annual else _quarter_label(dt)
                out[pk] = (end_s, val)
            return out

        fin_a = getattr(t, "financials", None)
        cf_a = getattr(t, "cashflow", None)
        bs_a = getattr(t, "balance_sheet", None)
        fin_q = getattr(t, "quarterly_financials", None)
        cf_q = getattr(t, "quarterly_cashflow", None)
        bs_q = getattr(t, "quarterly_balance_sheet", None)

        spec = [
            ("revenue", fin_a, fin_q, ("Total Revenue", "Operating Revenue")),
            ("gross_profit", fin_a, fin_q, ("Gross Profit",)),
            ("operating_income", fin_a, fin_q, ("Operating Income", "EBIT")),
            ("net_income", fin_a, fin_q, ("Net Income", "Net Income Common Stockholders")),
            ("rd_expense", fin_a, fin_q, ("Research And Development",)),
            ("sga_expense", fin_a, fin_q, ("Selling General And Administration",)),
            ("eps_diluted", fin_a, fin_q, ("Diluted EPS", "Basic EPS")),
            ("operating_cashflow", cf_a, cf_q, ("Operating Cash Flow", "Total Cash From Operating Activities")),
            ("capex", cf_a, cf_q, ("Capital Expenditure", "Capital Expenditures")),
            ("sbc", cf_a, cf_q, ("Stock Based Compensation",)),
            ("cash", bs_a, bs_q, ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")),
            ("long_term_debt", bs_a, bs_q, ("Long Term Debt", "Total Debt")),
            ("equity", bs_a, bs_q, ("Stockholders Equity", "Common Stock Equity")),
            ("shares_diluted", bs_a, bs_q, ("Ordinary Shares Number", "Share Issued")),
        ]
        raw_a: Dict[str, Dict[str, Tuple[str, float]]] = {}
        raw_q: Dict[str, Dict[str, Tuple[str, float]]] = {}
        for key, dfa, dfq, cands in spec:
            sa = _pull_df(dfa, cands, True)
            sq = _pull_df(dfq, cands, False)
            if sa:
                raw_a[key] = sa
            if sq:
                raw_q[key] = sq

        if not raw_a and not raw_q:
            return None
        return _build_derived_and_pack(raw_a, raw_q, symbol, name, "yfinance")
    except Exception as exc:
        logger.debug("yfinance fundamental fallback failed for %s: %s", symbol, exc)
        return None


def extract_symbol_fundamentals_from_xbrl(symbol: str, facts_root: Dict[str, Any]) -> Dict[str, Any]:
    """Pure parser converting SEC EDGAR companyfacts JSON into chart-ready series."""
    entity_name = str(facts_root.get("entityName") or symbol)
    raw_annual: Dict[str, Dict[str, Tuple[str, float]]] = {}
    raw_quarterly: Dict[str, Dict[str, Tuple[str, float]]] = {}
    for key, (tags, unit_keys, kind) in _XBRL_TAG_SPECS.items():
        ann, qtr = _extract_xbrl_series(facts_root, tags, unit_keys, kind)
        if ann:
            raw_annual[key] = ann
        if qtr:
            raw_quarterly[key] = qtr
    return _build_derived_and_pack(raw_annual, raw_quarterly, symbol, entity_name, "sec_xbrl")


def _load_cached_symbol(conn: sqlite3.Connection, symbol: str, force_refresh: bool) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json, updated_at FROM alpha_fundamental_chart_cache WHERE symbol = ?",
        (symbol,),
    ).fetchone()
    if not row:
        return None
    try:
        updated_s = str(row["updated_at"] if isinstance(row, sqlite3.Row) else row[1])
        payload_s = str(row["payload_json"] if isinstance(row, sqlite3.Row) else row[0])
        if not force_refresh:
            updated_dt = datetime.fromisoformat(updated_s.replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - updated_dt).total_seconds() < _CACHE_TTL_SECONDS:
                return json.loads(payload_s)
        return json.loads(payload_s) if os.environ.get("CREDENZA_TESTING") == "1" else None
    except Exception:
        return None


def _save_cached_symbol(conn: sqlite3.Connection, symbol: str, payload: Dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO alpha_fundamental_chart_cache (symbol, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (symbol, json.dumps(payload), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()


def _fetch_symbol_fundamentals(conn: sqlite3.Connection, symbol: str, force_refresh: bool = False) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    cached = _load_cached_symbol(conn, sym, force_refresh=force_refresh)
    if cached is not None:
        return cached

    if os.environ.get("CREDENZA_TESTING") == "1":
        return {
            "symbol": sym,
            "name": sym,
            "source": "unavailable",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "annual": {},
            "quarterly": {},
            "ttm": {},
        }

    cik_map = _get_cik_map()
    cik = cik_map.get(sym) or cik_map.get(sym.replace("-", ".")) or cik_map.get(sym.replace(".", "-"))
    if cik:
        facts = _fetch_xbrl_companyfacts(cik, force_refresh=force_refresh)
        if facts:
            dataset = extract_symbol_fundamentals_from_xbrl(sym, facts)
            if dataset.get("annual") or dataset.get("quarterly"):
                _save_cached_symbol(conn, sym, dataset)
                return dataset

    yf_data = _extract_from_yfinance(sym)
    if yf_data is not None:
        _save_cached_symbol(conn, sym, yf_data)
        return yf_data

    return {
        "symbol": sym,
        "name": sym,
        "source": "unavailable",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "annual": {},
        "quarterly": {},
        "ttm": {},
    }


def get_fundamental_chart_data(
    conn: sqlite3.Connection,
    symbols: List[str],
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Return catalog metadata and chart-ready fundamental datasets for up to 5 symbols."""
    ensure_fundamental_chart_tables(conn)
    clean_syms: List[str] = []
    seen = set()
    for raw in symbols:
        sym = raw.strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        clean_syms.append(sym)
        if len(clean_syms) >= _MAX_SYMBOLS:
            break

    datasets: Dict[str, Any] = {}
    for sym in clean_syms:
        datasets[sym] = _fetch_symbol_fundamentals(conn, sym, force_refresh=force_refresh)

    return {
        "symbols": clean_syms,
        "catalog": INDICATOR_CATALOG,
        "datasets": datasets,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def list_saved_fundamental_charts(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    ensure_fundamental_chart_tables(conn)
    rows = conn.execute(
        "SELECT id, name, config_json, created_at FROM alpha_saved_fundamental_charts ORDER BY created_at DESC"
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for row in rows:
        try:
            cfg = json.loads(row["config_json"] if isinstance(row, sqlite3.Row) else row[2])
        except Exception:
            cfg = {}
        out.append({
            "id": row["id"] if isinstance(row, sqlite3.Row) else row[0],
            "name": row["name"] if isinstance(row, sqlite3.Row) else row[1],
            "config": cfg,
            "created_at": row["created_at"] if isinstance(row, sqlite3.Row) else row[3],
        })
    return out


def save_fundamental_chart(
    conn: sqlite3.Connection,
    name: str,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    ensure_fundamental_chart_tables(conn)
    clean_name = (name or "").strip()[:80]
    if not clean_name:
        raise ValueError("Chart name is required")
    chart_id = uuid.uuid4().hex[:12]
    created_at = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO alpha_saved_fundamental_charts (id, name, config_json, created_at) VALUES (?, ?, ?, ?)",
        (chart_id, clean_name, json.dumps(config or {}), created_at),
    )
    conn.commit()
    return {
        "id": chart_id,
        "name": clean_name,
        "config": config or {},
        "created_at": created_at,
    }


def delete_saved_fundamental_chart(conn: sqlite3.Connection, chart_id: str) -> bool:
    ensure_fundamental_chart_tables(conn)
    cur = conn.execute("DELETE FROM alpha_saved_fundamental_charts WHERE id = ?", (chart_id,))
    conn.commit()
    return cur.rowcount > 0
