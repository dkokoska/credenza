from __future__ import annotations

import json
import logging
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any, Dict, List, Optional

from .portfolio import get_portfolio_summary
from .schema import get_settings, save_settings

logger = logging.getLogger(__name__)

DEFAULT_MAX_POSITION_BPS = 1500
DEFAULT_MIN_RR_BPS = 15000
DEFAULT_MIN_CASH_MONTHS = 24
DEFAULT_MFJ_IRMAA_CLIFF_USD = 212000.0

PROVED_THEOREMS: List[Dict[str, str]] = [
    {
        "name": "cashSafe_respects_buffer",
        "domain": "Portfolio Trade",
        "summary": "Passing cashSafe guarantees post-trade cash remains >= minCashBufferCents >= 0.",
    },
    {
        "name": "positionWeightOk_respects_cap",
        "domain": "Portfolio Trade",
        "summary": "Passing positionWeightOk guarantees post-trade position <= portfolioTotal * maxPositionBps / 10000.",
    },
    {
        "name": "planGeometryOk_implies_stop_lt_target",
        "domain": "Trade Plan",
        "summary": "Passing planGeometryOk proves 0 < stop < entry < target in exact cents.",
    },
    {
        "name": "planRrOk_2x_implies_double_reward",
        "domain": "Trade Plan",
        "summary": "At minRrBps = 20000 (2.0x), reward (target - entry) is proved >= 2 * risk (entry - stop).",
    },
    {
        "name": "checkTrade_sound",
        "domain": "Portfolio Trade",
        "summary": "Composite soundness: passing checkTrade guarantees both cash buffer and max weight constraints.",
    },
    {
        "name": "checkTradePlan_passed_implies_stop_lt_target",
        "domain": "Trade Plan",
        "summary": "Passing checkTradePlan implies valid strictly positive stop < target geometry.",
    },
    {
        "name": "endgameCashBufferOk_24m_implies_two_years",
        "domain": "Endgame Retirement",
        "summary": "A 24-month cash buffer check guarantees cash reserve >= 2x annual retirement spend.",
    },
    {
        "name": "checkEndgame_sound",
        "domain": "Endgame Retirement",
        "summary": "Composite soundness: passing checkEndgame proves non-negative cash reserve and MAGI + Roth <= IRMAA cliff.",
    },
]


def get_guardrail_binary_path() -> Optional[Path]:
    """Locate the compiled Lean 4 guardrail_check executable if built locally."""
    bin_dir = Path(__file__).resolve().parents[3] / "lean_guardrails" / ".lake" / "build" / "bin"
    exe_name = "guardrail_check.exe" if sys.platform == "win32" else "guardrail_check"
    candidate = bin_dir / exe_name
    if candidate.is_file():
        return candidate
    alt = bin_dir / "guardrail_check"
    if alt.is_file():
        return alt
    return None


def get_guardrail_engine_status() -> Dict[str, Any]:
    """Return active Lean 4 engine availability and formally proved theorems."""
    bin_path = get_guardrail_binary_path()
    return {
        "engine": "lean4_verified" if bin_path else "python_fallback",
        "binary_available": bool(bin_path),
        "binary_path": str(bin_path) if bin_path else None,
        "proved_theorems": list(PROVED_THEOREMS),
    }


def dollars_to_cents(value: float) -> int:
    """Convert USD float to exact signed integer cents."""
    return int(round(float(value) * 100))


def dollars_to_nat_cents(value: float) -> int:
    """Convert USD float to exact non-negative integer cents."""
    return max(0, int(round(float(value) * 100)))


def _as_nat(value: Any, default: int = 0) -> int:
    try:
        iv = int(value)
        return iv if iv >= 0 else default
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _fmt_cents(cents: int) -> str:
    """Format exact integer cents cleanly in USD (omits .00 for whole dollars)."""
    c = int(cents)
    sign = "-" if c < 0 else ""
    whole, rem = divmod(abs(c), 100)
    if rem == 0:
        return f"{sign}${whole:,}"
    return f"{sign}${whole:,}.{rem:02d}"


def _format_violation_message(
    rule: str,
    wire_payload: Dict[str, Any],
    raw_message: str,
) -> str:
    """Render Lean guardrail violation messages in readable USD without changing integer-cent logic."""
    if rule == "cash_buffer":
        cash_after = _as_int(wire_payload.get("cash_cents"), 0) - _as_nat(
            wire_payload.get("trade_amount_cents"), 0
        )
        min_buf = _as_int(wire_payload.get("min_cash_buffer_cents"), 0)
        return (
            f"Post-trade cash ({_fmt_cents(cash_after)}) breaches minimum cash buffer "
            f"({_fmt_cents(min_buf)})."
        )

    if rule == "max_position_weight":
        sym = str(wire_payload.get("symbol") or "UNKNOWN")
        post_pos = _as_nat(wire_payload.get("existing_position_cents"), 0) + _as_nat(
            wire_payload.get("trade_amount_cents"), 0
        )
        total_cents = _as_nat(wire_payload.get("portfolio_total_cents"), 0)
        max_bps = _as_nat(wire_payload.get("max_position_bps"), DEFAULT_MAX_POSITION_BPS)
        cap_cents = (total_cents * max_bps) // 10000
        pct_str = f"{max_bps / 100:g}%"
        return (
            f"{sym} post-trade size ({_fmt_cents(post_pos)}) exceeds {pct_str} cap "
            f"({_fmt_cents(cap_cents)} of {_fmt_cents(total_cents)})."
        )

    plan_obj = wire_payload.get("plan")
    if isinstance(plan_obj, dict):
        entry = _as_nat(plan_obj.get("entry_cents"), 0)
        stop = _as_nat(plan_obj.get("stop_cents"), 0)
        target = _as_nat(plan_obj.get("target_cents"), 0)
        min_rr_bps = _as_nat(plan_obj.get("min_rr_bps"), DEFAULT_MIN_RR_BPS)
        if rule == "plan_geometry":
            return (
                f"Trade plan must satisfy $0 < stop ({_fmt_cents(stop)}) < "
                f"entry ({_fmt_cents(entry)}) < target ({_fmt_cents(target)})."
            )
        if rule == "min_reward_risk":
            min_rr_str = f"{min_rr_bps / 10000:g}x"
            if entry > stop:
                actual_rr = (target - entry) / (entry - stop)
                return f"Trade plan reward/risk ({actual_rr:.2f}x) falls below {min_rr_str} minimum."
            return f"Trade plan reward/risk falls below {min_rr_str} minimum (stop must be below entry)."

    eg_obj = wire_payload.get("endgame")
    if isinstance(eg_obj, dict):
        cash_res = _as_int(eg_obj.get("cash_reserve_cents"), 0)
        annual_spend = _as_nat(eg_obj.get("annual_spend_cents"), 0)
        min_months = _as_nat(eg_obj.get("min_cash_months"), DEFAULT_MIN_CASH_MONTHS)
        magi = max(0, _as_int(eg_obj.get("projected_magi_cents"), 0))
        roth = _as_nat(eg_obj.get("roth_conversion_cents"), 0)
        cliff = _as_nat(eg_obj.get("irmaa_cliff_cents"), 0)
        if rule == "endgame_cash_buffer":
            needed = (annual_spend * min_months) // 12
            return (
                f"Cash reserve ({_fmt_cents(cash_res)}) falls below {min_months} months of spend "
                f"({_fmt_cents(needed)} needed at {_fmt_cents(annual_spend)}/yr)."
            )
        if rule == "irmaa_cliff":
            return (
                f"Projected MAGI + Roth conversion ({_fmt_cents(magi + roth)}) exceeds "
                f"{_fmt_cents(cliff)} MFJ IRMAA cliff."
            )

    return raw_message


def get_saved_guardrail_defaults(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Read saved Lean 4 guardrail defaults from SQLite settings with safe fallbacks."""
    cfg = get_settings(conn)
    raw = cfg.get("guardrails") if isinstance(cfg, dict) else None
    g = dict(raw) if isinstance(raw, dict) else {}
    return {
        "max_position_pct": float(g.get("max_position_pct", 15.0)),
        "min_cash_buffer_usd": max(0.0, float(g.get("min_cash_buffer_usd", 0.0))),
        "min_rr": max(0.5, float(g.get("min_rr", 1.5))),
        "endgame_cash_months": max(0, int(g.get("endgame_cash_months", DEFAULT_MIN_CASH_MONTHS))),
        "endgame_irmaa_cliff_usd": max(0.0, float(g.get("endgame_irmaa_cliff_usd", DEFAULT_MFJ_IRMAA_CLIFF_USD))),
    }


def save_guardrail_defaults(conn: sqlite3.Connection, updates: Dict[str, Any]) -> Dict[str, Any]:
    """Persist Lean 4 guardrail defaults in SQLite settings without triggering a watchlist rescore."""
    cur = get_saved_guardrail_defaults(conn)
    merged = {
        "max_position_pct": min(100.0, max(1.0, float(updates.get("max_position_pct", cur["max_position_pct"])))),
        "min_cash_buffer_usd": max(0.0, float(updates.get("min_cash_buffer_usd", cur["min_cash_buffer_usd"]))),
        "min_rr": min(20.0, max(0.5, float(updates.get("min_rr", cur["min_rr"])))),
        "endgame_cash_months": min(120, max(0, int(updates.get("endgame_cash_months", cur["endgame_cash_months"])))),
        "endgame_irmaa_cliff_usd": max(0.0, float(updates.get("endgame_irmaa_cliff_usd", cur["endgame_irmaa_cliff_usd"]))),
    }
    save_settings(conn, {"guardrails": merged}, commit=True)
    return merged


def _evaluate_python_fallback(wire_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Exact-integer fallback mirror of Guardrails/Rules.lean and Main.lean for Linux CI / unbuilt hosts."""
    violations: List[Dict[str, str]] = []

    symbol = str(wire_payload.get("symbol") or "UNKNOWN")
    cash_cents = _as_int(wire_payload.get("cash_cents"), 0)
    portfolio_total_cents = _as_nat(wire_payload.get("portfolio_total_cents"), 0)
    existing_position_cents = _as_nat(wire_payload.get("existing_position_cents"), 0)
    trade_amount_cents = _as_nat(wire_payload.get("trade_amount_cents"), 0)
    max_position_bps = _as_nat(wire_payload.get("max_position_bps"), DEFAULT_MAX_POSITION_BPS)
    min_cash_buffer_cents = _as_int(wire_payload.get("min_cash_buffer_cents"), 0)

    cash_after = cash_cents - trade_amount_cents
    if not (cash_after >= min_cash_buffer_cents and min_cash_buffer_cents >= 0):
        violations.append(
            {
                "rule": "cash_buffer",
                "message": (
                    f"Post-trade cash ({cash_after}c) breaches minimum cash buffer "
                    f"({min_cash_buffer_cents}c)."
                ),
                "theorem_ref": "cashSafe_respects_buffer",
            }
        )

    post_pos = existing_position_cents + trade_amount_cents
    if not (post_pos * 10000 <= portfolio_total_cents * max_position_bps):
        violations.append(
            {
                "rule": "max_position_weight",
                "message": (
                    f"{symbol} post-trade size ({post_pos}c) exceeds {max_position_bps} bps "
                    f"cap of {portfolio_total_cents}c."
                ),
                "theorem_ref": "positionWeightOk_respects_cap",
            }
        )

    plan_obj = wire_payload.get("plan")
    if isinstance(plan_obj, dict):
        entry_cents = _as_nat(plan_obj.get("entry_cents"), 0)
        stop_cents = _as_nat(plan_obj.get("stop_cents"), 0)
        target_cents = _as_nat(plan_obj.get("target_cents"), 0)
        min_rr_bps = _as_nat(plan_obj.get("min_rr_bps"), DEFAULT_MIN_RR_BPS)

        if not (0 < stop_cents < entry_cents < target_cents):
            violations.append(
                {
                    "rule": "plan_geometry",
                    "message": (
                        f"Trade plan must satisfy 0 < stop ({stop_cents}c) < "
                        f"entry ({entry_cents}c) < target ({target_cents}c)."
                    ),
                    "theorem_ref": "planGeometryOk_implies_stop_lt_target",
                }
            )

        if not (
            entry_cents > stop_cents
            and (target_cents - entry_cents) * 10000 >= (entry_cents - stop_cents) * min_rr_bps
        ):
            violations.append(
                {
                    "rule": "min_reward_risk",
                    "message": f"Trade plan reward/risk falls below {min_rr_bps} bps minimum.",
                    "theorem_ref": "planRrOk_2x_implies_double_reward",
                }
            )

    eg_obj = wire_payload.get("endgame")
    if isinstance(eg_obj, dict):
        cash_reserve_cents = _as_int(eg_obj.get("cash_reserve_cents"), 0)
        annual_spend_cents = _as_nat(eg_obj.get("annual_spend_cents"), 0)
        min_cash_months = _as_nat(eg_obj.get("min_cash_months"), DEFAULT_MIN_CASH_MONTHS)
        projected_magi_cents = max(0, _as_int(eg_obj.get("projected_magi_cents"), 0))
        roth_conversion_cents = _as_nat(eg_obj.get("roth_conversion_cents"), 0)
        irmaa_cliff_cents = _as_nat(eg_obj.get("irmaa_cliff_cents"), 0)

        if not (cash_reserve_cents * 12 >= annual_spend_cents * min_cash_months and cash_reserve_cents >= 0):
            violations.append(
                {
                    "rule": "endgame_cash_buffer",
                    "message": (
                        f"Cash reserve ({cash_reserve_cents}c) falls below {min_cash_months} months "
                        f"of spend ({annual_spend_cents}c/yr)."
                    ),
                    "theorem_ref": "endgameCashBufferOk_24m_implies_two_years",
                }
            )

        if not (projected_magi_cents + roth_conversion_cents <= irmaa_cliff_cents):
            violations.append(
                {
                    "rule": "irmaa_cliff",
                    "message": (
                        f"MAGI + Roth conversion ({projected_magi_cents + roth_conversion_cents}c) "
                        f"exceeds IRMAA cliff ({irmaa_cliff_cents}c)."
                    ),
                    "theorem_ref": "checkEndgame_sound",
                }
            )

    return {
        "passed": len(violations) == 0,
        "violations": violations,
    }


def verify_guardrails(
    *,
    symbol: str = "PORTFOLIO",
    cash_usd: float = 0.0,
    portfolio_total_usd: float = 0.0,
    existing_position_usd: float = 0.0,
    trade_amount_usd: float = 0.0,
    max_position_bps: int = DEFAULT_MAX_POSITION_BPS,
    min_cash_buffer_usd: float = 0.0,
    plan: Optional[Dict[str, Any]] = None,
    endgame: Optional[Dict[str, Any]] = None,
    force_fallback: bool = False,
) -> Dict[str, Any]:
    """Evaluate portfolio trade, trade-plan, and/or Endgame rules via compiled Lean 4 binary."""
    sym_clean = (symbol or "PORTFOLIO").strip().upper() or "PORTFOLIO"
    wire_payload: Dict[str, Any] = {
        "symbol": sym_clean,
        "cash_cents": dollars_to_cents(cash_usd),
        "portfolio_total_cents": dollars_to_nat_cents(portfolio_total_usd),
        "existing_position_cents": dollars_to_nat_cents(existing_position_usd),
        "trade_amount_cents": dollars_to_nat_cents(trade_amount_usd),
        "max_position_bps": max(0, int(max_position_bps)),
        "min_cash_buffer_cents": dollars_to_cents(min_cash_buffer_usd),
    }

    checked_sections: List[str] = []
    if (
        trade_amount_usd > 0
        or existing_position_usd > 0
        or portfolio_total_usd > 0
        or min_cash_buffer_usd > 0
        or (plan is None and endgame is None)
    ):
        checked_sections.append("trade")

    if plan is not None:
        checked_sections.append("plan")
        wire_payload["plan"] = {
            "entry_cents": dollars_to_nat_cents(float(plan.get("entry_usd") or 0.0)),
            "stop_cents": dollars_to_nat_cents(float(plan.get("stop_usd") or 0.0)),
            "target_cents": dollars_to_nat_cents(float(plan.get("target_usd") or 0.0)),
            "min_rr_bps": max(0, int(plan.get("min_rr_bps", DEFAULT_MIN_RR_BPS))),
        }

    if endgame is not None:
        checked_sections.append("endgame")
        wire_payload["endgame"] = {
            "cash_reserve_cents": dollars_to_cents(float(endgame.get("cash_reserve_usd") or 0.0)),
            "annual_spend_cents": dollars_to_nat_cents(float(endgame.get("annual_spend_usd") or 0.0)),
            "min_cash_months": max(0, int(endgame.get("min_cash_months", DEFAULT_MIN_CASH_MONTHS))),
            "projected_magi_cents": dollars_to_nat_cents(float(endgame.get("projected_magi_usd") or 0.0)),
            "roth_conversion_cents": dollars_to_nat_cents(float(endgame.get("roth_conversion_usd") or 0.0)),
            "irmaa_cliff_cents": dollars_to_nat_cents(
                float(endgame.get("irmaa_cliff_usd", DEFAULT_MFJ_IRMAA_CLIFF_USD))
            ),
        }

    bin_path = None if force_fallback else get_guardrail_binary_path()
    parsed: Optional[Dict[str, Any]] = None
    engine = "python_fallback"

    if bin_path is not None:
        try:
            proc = subprocess.run(
                [str(bin_path)],
                input=json.dumps(wire_payload),
                text=True,
                capture_output=True,
                encoding="utf-8",
                timeout=5.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                candidate = json.loads(proc.stdout.strip())
                if isinstance(candidate, dict) and "passed" in candidate and isinstance(candidate.get("violations"), list):
                    parsed = candidate
                    engine = "lean4_verified"
            if parsed is None:
                logger.warning(
                    "Lean guardrail binary returned code=%s stderr=%s; using Python fallback",
                    proc.returncode,
                    (proc.stderr or "").strip(),
                )
        except Exception as exc:
            logger.warning("Lean guardrail binary execution failed (%s); using Python fallback", exc)

    if parsed is None:
        parsed = _evaluate_python_fallback(wire_payload)
        engine = "python_fallback"

    formatted_violations = [
        {
            "rule": str(v.get("rule") or ""),
            "message": _format_violation_message(
                str(v.get("rule") or ""),
                wire_payload,
                str(v.get("message") or ""),
            ),
            "theorem_ref": str(v.get("theorem_ref") or ""),
        }
        for v in (parsed.get("violations") or [])
    ]

    return {
        "passed": bool(parsed["passed"]),
        "engine": engine,
        "violations": formatted_violations,
        "checked_sections": checked_sections,
        "inputs_cents": wire_payload,
    }


def resolve_live_trade_inputs(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    max_position_bps: Optional[int] = None,
) -> Dict[str, Any]:
    """Read current portfolio cash, total equity, and holding exposure for a symbol."""
    saved = get_saved_guardrail_defaults(conn)
    sym_clean = (symbol or "PORTFOLIO").strip().upper() or "PORTFOLIO"
    summary = get_portfolio_summary(conn)
    cash_usd = float(summary.get("cash") or 0.0)
    total_usd = float(summary.get("total_value") or cash_usd)
    existing_usd = 0.0
    resolved_bps = max_position_bps
    for holding in summary.get("holdings") or []:
        if str(holding.get("symbol") or "").upper() == sym_clean:
            existing_usd = float(holding.get("market_value") or 0.0)
            if resolved_bps is None and holding.get("target_weight_pct") is not None:
                tw = float(holding["target_weight_pct"])
                if tw > 0:
                    resolved_bps = int(round(tw * 100))
            break
    if resolved_bps is None:
        resolved_bps = int(round(saved["max_position_pct"] * 100))
    return {
        "symbol": sym_clean,
        "cash_usd": cash_usd,
        "portfolio_total_usd": total_usd,
        "existing_position_usd": existing_usd,
        "max_position_bps": resolved_bps,
        "min_cash_buffer_usd": saved["min_cash_buffer_usd"],
        "min_rr_bps": int(round(saved["min_rr"] * 10000)),
    }


def resolve_live_endgame_inputs(
    conn: sqlite3.Connection,
    *,
    plan: Any = None,
    projection: Any = None,
    min_cash_months: Optional[int] = None,
    irmaa_cliff_usd: Optional[float] = None,
    extra_roth_conversion_usd: float = 0.0,
) -> Dict[str, Any]:
    """Extract exact Endgame cash reserve and peak Medicare-age MAGI + Roth inputs without double-counting."""
    saved = get_saved_guardrail_defaults(conn)
    resolved_months = (
        int(min_cash_months) if min_cash_months is not None else saved["endgame_cash_months"]
    )
    resolved_cliff = (
        float(irmaa_cliff_usd)
        if irmaa_cliff_usd is not None
        else saved["endgame_irmaa_cliff_usd"]
    )
    if plan is None or projection is None:
        from .endgame import get_or_create_plan, run_endgame_projection

        if plan is None:
            plan = get_or_create_plan(conn)
        if projection is None:
            projection = run_endgame_projection(conn, plan)

    cash_reserve_usd = float(getattr(projection.summary, "cash_total", 0.0) or 0.0)
    annual_spend_usd = float(getattr(plan, "base_annual_spending", 0.0) or 0.0)

    years = list(getattr(projection, "yearly", None) or getattr(projection, "years", None) or [])
    medicare_rows = [y for y in years if int(getattr(y, "primary_age", 0) or 0) >= 63]
    target_row = None
    if medicare_rows:
        target_row = max(medicare_rows, key=lambda y: float(getattr(y, "magi_real", 0.0) or 0.0))
    else:
        retire_rows = [y for y in years if str(getattr(y, "phase", "")).lower() == "retirement"]
        if retire_rows:
            target_row = retire_rows[0]
        elif years:
            target_row = years[0]

    base_magi_usd = 0.0
    roth_usd = max(0.0, float(extra_roth_conversion_usd))
    audited_year: Optional[int] = None
    audited_primary_age: Optional[int] = None

    if target_row is not None:
        audited_year = int(target_row.year)
        audited_primary_age = int(target_row.primary_age)
        row_roth = float(getattr(target_row, "roth_conversion_real", 0.0) or 0.0)
        row_magi = float(getattr(target_row, "magi_real", 0.0) or 0.0)
        # row.magi_real already includes row.roth_conversion_real (see endgame.py); separate them cleanly.
        base_magi_usd = max(0.0, row_magi - row_roth)
        roth_usd = max(0.0, row_roth + float(extra_roth_conversion_usd))

    return {
        "endgame": {
            "cash_reserve_usd": cash_reserve_usd,
            "annual_spend_usd": annual_spend_usd,
            "min_cash_months": max(0, resolved_months),
            "projected_magi_usd": base_magi_usd,
            "roth_conversion_usd": roth_usd,
            "irmaa_cliff_usd": max(0.0, resolved_cliff),
        },
        "audited_year": audited_year,
        "audited_primary_age": audited_primary_age,
    }


def verify_trade_against_portfolio(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    trade_amount_usd: float,
    max_position_bps: Optional[int] = None,
    min_cash_buffer_usd: Optional[float] = None,
    plan: Optional[Dict[str, Any]] = None,
    force_fallback: bool = False,
) -> Dict[str, Any]:
    """Verify a proposed stock purchase against live portfolio cash, weight cap, and optional trade plan."""
    live = resolve_live_trade_inputs(conn, symbol=symbol, max_position_bps=max_position_bps)
    plan_payload = dict(plan) if plan is not None else None
    if plan_payload is not None and "min_rr_bps" not in plan_payload:
        plan_payload["min_rr_bps"] = live["min_rr_bps"]
    resolved_buf = (
        float(min_cash_buffer_usd)
        if min_cash_buffer_usd is not None
        else live["min_cash_buffer_usd"]
    )
    return verify_guardrails(
        symbol=live["symbol"],
        cash_usd=live["cash_usd"],
        portfolio_total_usd=live["portfolio_total_usd"],
        existing_position_usd=live["existing_position_usd"],
        trade_amount_usd=trade_amount_usd,
        max_position_bps=live["max_position_bps"],
        min_cash_buffer_usd=resolved_buf,
        plan=plan_payload,
        force_fallback=force_fallback,
    )


def verify_endgame_snapshot(
    conn: sqlite3.Connection,
    *,
    plan: Any = None,
    projection: Any = None,
    min_cash_months: Optional[int] = None,
    irmaa_cliff_usd: Optional[float] = None,
    extra_roth_conversion_usd: float = 0.0,
    force_fallback: bool = False,
) -> Dict[str, Any]:
    """Verify Endgame retirement cash reserve and Medicare-age MAGI + Roth against the IRMAA cliff."""
    resolved = resolve_live_endgame_inputs(
        conn,
        plan=plan,
        projection=projection,
        min_cash_months=min_cash_months,
        irmaa_cliff_usd=irmaa_cliff_usd,
        extra_roth_conversion_usd=extra_roth_conversion_usd,
    )
    res = verify_guardrails(
        endgame=resolved["endgame"],
        force_fallback=force_fallback,
    )
    res["audited_year"] = resolved["audited_year"]
    res["audited_primary_age"] = resolved["audited_primary_age"]
    return res
