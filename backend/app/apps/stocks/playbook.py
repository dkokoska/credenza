from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional

from .schema import DEFAULT_SETTINGS, get_settings, save_settings

VALID_SLEEVES = ("core", "swing", "turnaround")
SLEEVE_LABELS = {
    "core": "Core Compounder",
    "swing": "Tactical Swing",
    "turnaround": "Turnaround / Income",
}
_SEEDED_KEY = "investor_playbook_seeded"


def normalize_sleeve(val: Optional[str], default: str = "core") -> str:
    clean = str(val or "").strip().lower()
    if clean in VALID_SLEEVES:
        return clean
    return default


def _default_profile() -> Dict[str, Any]:
    base = dict(DEFAULT_SETTINGS["investor_profile"])
    base["playbook_rules"] = []
    return base


def _clean_rules(rules: Any) -> List[str]:
    if not isinstance(rules, list):
        return []
    out: List[str] = []
    seen: set[str] = set()
    for item in rules:
        text = str(item or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text[:400])
        if len(out) >= 20:
            break
    return out


def _sanitize_profile(raw: Dict[str, Any]) -> Dict[str, Any]:
    base = _default_profile()

    def _flt(key: str, lo: float, hi: float) -> float:
        try:
            val = float(raw.get(key, base[key]))
        except (TypeError, ValueError):
            val = float(base[key])
        return round(max(lo, min(hi, val)), 2)

    beta_min = _flt("target_beta_min", 0.1, 3.0)
    beta_max = max(beta_min + 0.05, _flt("target_beta_max", 0.2, 3.5))
    return {
        "permanent_cash_buffer_usd": _flt("permanent_cash_buffer_usd", 0.0, 50_000_000.0),
        "max_sector_weight_pct": _flt("max_sector_weight_pct", 5.0, 100.0),
        "target_beta_min": round(beta_min, 2),
        "target_beta_max": round(beta_max, 2),
        "min_upside_to_base_pct": _flt("min_upside_to_base_pct", 0.0, 200.0),
        "min_asymmetry_rr": _flt("min_asymmetry_rr", 0.5, 15.0),
        "playbook_rules": _clean_rules(raw.get("playbook_rules")),
    }


def _fetch_metis_investing_rules(conn: sqlite3.Connection, limit: int = 12) -> List[str]:
    try:
        rows = conn.execute(
            """
            SELECT content FROM metis_memories
            WHERE category = 'investing_rule'
            ORDER BY pinned DESC, id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return _clean_rules([r["content"] for r in rows])
    except Exception:
        return []


def _mark_seeded(conn: sqlite3.Connection, commit: bool = True) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, 'true') "
        "ON CONFLICT(key) DO UPDATE SET value = 'true'",
        (_SEEDED_KEY,),
    )
    if commit:
        conn.commit()


def get_investor_profile(conn: sqlite3.Connection) -> Dict[str, Any]:
    cfg = get_settings(conn)
    prof = _sanitize_profile(cfg.get("investor_profile") or {})

    seeded_row = conn.execute(
        "SELECT value FROM settings WHERE key = ?",
        (_SEEDED_KEY,),
    ).fetchone()
    already_seeded = seeded_row is not None and str(seeded_row["value"]).lower() in ("true", "1")

    if not already_seeded:
        if not prof["playbook_rules"]:
            metis_rules = _fetch_metis_investing_rules(conn)
            if metis_rules:
                prof["playbook_rules"] = metis_rules
                save_settings(conn, {"investor_profile": prof}, commit=False)
        _mark_seeded(conn, commit=True)

    return prof


def _invalidate_playbook_ai_caches(conn: sqlite3.Connection) -> None:
    try:
        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key IN "
            "('portfolio_review', 'prebuy_ai_ranker', 'prebuy_ai_ranker_with_portfolio') "
            "OR cache_key LIKE 'memo:%' OR cache_key LIKE 'compare:%' OR cache_key LIKE 'brief:%'"
        )
    except Exception:
        pass


def save_investor_profile(
    conn: sqlite3.Connection,
    payload: Dict[str, Any],
    commit: bool = True,
) -> Dict[str, Any]:
    clean = _sanitize_profile(payload)
    save_settings(conn, {"investor_profile": clean}, commit=False)
    _mark_seeded(conn, commit=False)
    _invalidate_playbook_ai_caches(conn)
    if commit:
        conn.commit()
    return clean


def import_metis_rules_into_playbook(conn: sqlite3.Connection) -> Dict[str, Any]:
    prof = get_investor_profile(conn)
    existing = list(prof.get("playbook_rules") or [])
    metis_rules = _fetch_metis_investing_rules(conn, limit=15)
    merged = _clean_rules(existing + metis_rules)
    prof["playbook_rules"] = merged
    return save_investor_profile(conn, prof)


def format_investor_profile_for_ai(
    conn: sqlite3.Connection,
    cash: Optional[float] = None,
) -> Dict[str, Any]:
    prof = get_investor_profile(conn)
    buf = float(prof["permanent_cash_buffer_usd"])
    eff_cash = float(cash) if cash is not None else None
    deployable = round(max(0.0, eff_cash - buf), 2) if eff_cash is not None else None
    return {
        "cash_strategy": "opportunistic_barbell",
        "permanent_cash_buffer_usd": buf,
        "deployable_equity_cash_usd": deployable,
        "max_sector_weight_pct": prof["max_sector_weight_pct"],
        "target_beta_range": [prof["target_beta_min"], prof["target_beta_max"]],
        "min_upside_to_base_pct": prof["min_upside_to_base_pct"],
        "min_asymmetry_rr": prof["min_asymmetry_rr"],
        "tax_mode": "pre_tax_merit_only",
        "sleeve_policy": {
            "core": "Long-term Core Compounder: tolerate normal pullbacks unless thesis breaks or weight cap breached.",
            "swing": "Tactical Swing: enforce tight stop-loss discipline and take profits near targets.",
            "turnaround": "Turnaround / Income: wider stop tolerance while thesis resets; monitor thesis checkpoints.",
        },
        "playbook_rules": prof["playbook_rules"],
    }


def format_investor_profile_prompt_block(
    conn: sqlite3.Connection,
    cash: Optional[float] = None,
) -> str:
    ctx = format_investor_profile_for_ai(conn, cash=cash)
    dep_txt = (
        f" | Deployable Equity Cash above reserve: ${ctx['deployable_equity_cash_usd']:,.0f}"
        if ctx["deployable_equity_cash_usd"] is not None
        else ""
    )
    lines = [
        "Personal Investor Playbook & Constraints:",
        (
            f"- Opportunistic Barbell Cash: keep ${ctx['permanent_cash_buffer_usd']:,.0f} permanent safety buffer "
            f"untouched{dep_txt}."
        ),
        (
            f"- Concentration & Beta: max {ctx['max_sector_weight_pct']:.0f}% in any single sector; "
            f"target portfolio beta {ctx['target_beta_range'][0]:.2f}-{ctx['target_beta_range'][1]:.2f}."
        ),
        (
            f"- Buy Hurdles: require >= {ctx['min_upside_to_base_pct']:.0f}% upside to Base PT "
            f"and >= {ctx['min_asymmetry_rr']:.2f}x R/R to rate Buy Now."
        ),
        "- Position Sleeves: treat 'core' as long-term compounders (do not advise knee-jerk trims on normal dips unless thesis/cap breaks), 'turnaround' with wider stop tolerance, and 'swing' with strict stop/target discipline.",
        "- Keep analysis purely pre-tax / investment-merit focused.",
    ]
    if ctx["playbook_rules"]:
        lines.append("- Explicit Personal Rules ('Keep Me Honest'):")
        for idx, rule in enumerate(ctx["playbook_rules"], start=1):
            lines.append(f"  {idx}. {rule}")
    return "\n".join(lines)
