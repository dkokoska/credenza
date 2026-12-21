from __future__ import annotations

import json
import re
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

VALID_ENTRY_PACING_STYLES = (
    "opportunistic_conviction",
    "staggered_earnings_aware",
    "defensive_strict",
)

ENTRY_PACING_DESCRIPTIONS = {
    "opportunistic_conviction": (
        "Opportunistic Full-Conviction: allow full starter size when a stock clears the upside & R/R hurdle "
        "(even near earnings for Core); only stagger tranches when Macro Horizon or knife_status warns of caution; "
        "let Core compounders run up to their single-stock weight cap."
    ),
    "staggered_earnings_aware": (
        "Staggered & Earnings-Aware: enter in 1/2 starter tranches (scale up only after stabilization, never "
        "average down into a falling knife), avoid opening Swing trades within 7d of earnings, and let Core "
        "winners run up to cap while harvesting Swing trades near Base PT."
    ),
    "defensive_strict": (
        "Strict Defensive: use 1/3 starter tranches, observe a 14-day pre-earnings blackout on all new buys, "
        "and trim extended positions (>10% above Base PT or RSI > 75)."
    ),
}


def normalize_sleeve(val: Optional[str], default: str = "core") -> str:
    clean = str(val or "").strip().lower()
    if clean in VALID_SLEEVES:
        return clean
    return default


def _default_profile() -> Dict[str, Any]:
    base = dict(DEFAULT_SETTINGS["investor_profile"])
    base["playbook_rules"] = list(DEFAULT_SETTINGS["investor_profile"].get("playbook_rules") or [])
    base["no_fly_exclusions"] = list(DEFAULT_SETTINGS["investor_profile"].get("no_fly_exclusions") or [])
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

    def _int_val(key: str, lo: int, hi: int) -> int:
        try:
            val = int(round(float(raw.get(key, base[key]))))
        except (TypeError, ValueError):
            val = int(base[key])
        return max(lo, min(hi, val))

    beta_min = _flt("target_beta_min", 0.1, 3.0)
    beta_max = max(beta_min + 0.05, _flt("target_beta_max", 0.2, 3.5))
    max_core_w = _flt("max_core_weight_pct", 2.0, 50.0)
    max_swing_w = min(max_core_w, _flt("max_swing_weight_pct", 1.0, 35.0))
    min_floor_w = min(max_swing_w, _flt("min_position_weight_pct", 0.0, 15.0))
    pacing_raw = str(raw.get("entry_pacing_style", base["entry_pacing_style"]) or "").strip().lower()
    pacing = pacing_raw if pacing_raw in VALID_ENTRY_PACING_STYLES else str(base["entry_pacing_style"])
    raw_exclusions = raw.get("no_fly_exclusions", base["no_fly_exclusions"])
    raw_buf_flex = raw.get("cash_buffer_flexible", base["cash_buffer_flexible"])

    return {
        "permanent_cash_buffer_usd": _flt("permanent_cash_buffer_usd", 0.0, 50_000_000.0),
        "max_sector_weight_pct": _flt("max_sector_weight_pct", 5.0, 100.0),
        "target_beta_min": round(beta_min, 2),
        "target_beta_max": round(beta_max, 2),
        "min_upside_to_base_pct": _flt("min_upside_to_base_pct", 0.0, 200.0),
        "min_asymmetry_rr": _flt("min_asymmetry_rr", 0.5, 15.0),
        "max_holdings": _int_val("max_holdings", 3, 100),
        "max_core_weight_pct": max_core_w,
        "max_swing_weight_pct": max_swing_w,
        "min_position_weight_pct": min_floor_w,
        "cash_buffer_flexible": bool(raw_buf_flex),
        "entry_pacing_style": pacing,
        "no_fly_exclusions": _clean_rules(raw_exclusions),
        "playbook_rules": _clean_rules(raw.get("playbook_rules")),
    }


_NO_FLY_PREFIX_RE = re.compile(
    r"^\s*(?:no|avoid|never(?:\s+buy)?|exclude|ban|skip|do\s+not\s+(?:buy|own|hold))\s+",
    re.IGNORECASE,
)

_NO_FLY_SYNONYMS: List[tuple[re.Pattern[str], re.Pattern[str]]] = [
    (
        re.compile(r"\b(?:chin(?:a|ese)\s*adrs?|china|chinese)\b", re.IGNORECASE),
        re.compile(r"\b(?:china|chinese|adr|cayman|beijing|shanghai|hong\s+kong)\b", re.IGNORECASE),
    ),
    (
        re.compile(r"\btobacco\b", re.IGNORECASE),
        re.compile(r"\b(?:tobacco|cigarette|nicotine|vape|smokeless)\b", re.IGNORECASE),
    ),
    (
        re.compile(r"\bcrypto(?:currency)?\b", re.IGNORECASE),
        re.compile(r"\b(?:crypto|cryptocurrency|bitcoin|blockchain|digital\s+asset)\b", re.IGNORECASE),
    ),
    (
        re.compile(r"\bfossil\s*fuels?\b", re.IGNORECASE),
        re.compile(r"\b(?:fossil|oil|gas|coal|petroleum|drilling|refining)\b", re.IGNORECASE),
    ),
    (
        re.compile(r"\bbiotech(?:nology)?\b", re.IGNORECASE),
        re.compile(r"\b(?:biotech|biotechnology)\b", re.IGNORECASE),
    ),
    (
        re.compile(r"\bcannabis\b", re.IGNORECASE),
        re.compile(r"\b(?:cannabis|marijuana|hemp)\b", re.IGNORECASE),
    ),
]


def match_no_fly_exclusions(
    exclusions: List[str],
    *,
    symbol: str,
    name: str = "",
    sector: str = "",
    industry: str = "",
    notes: str = "",
) -> List[str]:
    """Return any Playbook No-Fly exclusion rules triggered by a stock's ticker/metadata."""
    if not exclusions:
        return []
    sym_clean = str(symbol or "").strip().upper()
    haystack = " ".join(
        part.strip()
        for part in (symbol or "", name or "", sector or "", industry or "", notes or "")
        if part and str(part).strip()
    )
    matches: List[str] = []
    seen: set[str] = set()

    for raw_rule in exclusions:
        rule_orig = str(raw_rule or "").strip()
        if not rule_orig or rule_orig in seen:
            continue

        # Strip optional explanatory clauses after `/` or `-` when scanning primary tokens
        cleaned = _NO_FLY_PREFIX_RE.sub("", rule_orig).strip()
        primary_clause = re.split(r"\s*/\s*|\s+-\s+|\(", cleaned, maxsplit=1)[0].strip() or cleaned

        hit = False
        # 1. Exact ticker token match (uppercase 1-5 char ticker tokens in the original rule)
        if sym_clean:
            for tok in re.findall(r"\b[A-Z]{1,5}\b", rule_orig):
                if tok == sym_clean:
                    hit = True
                    break

        # 2. Synonym cluster match on full rule text vs metadata haystack
        if not hit and haystack:
            for trigger_re, hay_re in _NO_FLY_SYNONYMS:
                if trigger_re.search(rule_orig) and hay_re.search(haystack):
                    hit = True
                    break

        # 3. General word-boundary phrase / keyword match
        if not hit and haystack:
            phrase = primary_clause.strip().rstrip(".,;:")
            if len(phrase) >= 3:
                phrase_pat = re.compile(rf"\b{re.escape(phrase)}\b", re.IGNORECASE)
                if phrase_pat.search(haystack):
                    hit = True
            if not hit:
                stop_words = {
                    "stocks", "stock", "companies", "company", "foreign", "high", "risk",
                    "sector", "sectors", "names", "trades", "positions", "with", "from",
                    "into", "that", "only", "more", "than", "less", "over", "under",
                }
                keywords = [
                    w for w in re.findall(r"[A-Za-z0-9]{4,}", primary_clause)
                    if w.lower() not in stop_words
                ]
                for kw in keywords:
                    if re.search(rf"\b{re.escape(kw)}\b", haystack, re.IGNORECASE):
                        hit = True
                        break

        if hit:
            seen.add(rule_orig)
            matches.append(rule_orig)

    return matches


def _fetch_metis_investing_rules(conn: sqlite3.Connection, limit: int = 12) -> List[str]:
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'metis_memories'"
    ).fetchone()
    if has_table is not None:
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
    try:
        from ...core.database import get_connection

        core_conn = get_connection()
        try:
            rows = core_conn.execute(
                """
                SELECT content FROM metis_memories
                WHERE category = 'investing_rule'
                ORDER BY pinned DESC, id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return _clean_rules([r["content"] for r in rows])
        finally:
            core_conn.close()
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
    holdings_count = 0
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM portfolio_holdings").fetchone()
        if row is not None:
            holdings_count = int(row["cnt"] or 0)
    except Exception:
        holdings_count = 0

    pacing_style = str(prof.get("entry_pacing_style") or "opportunistic_conviction")
    pacing_summary = ENTRY_PACING_DESCRIPTIONS.get(
        pacing_style,
        ENTRY_PACING_DESCRIPTIONS["opportunistic_conviction"],
    )
    return {
        "cash_strategy": "opportunistic_barbell_soft" if prof["cash_buffer_flexible"] else "opportunistic_barbell",
        "permanent_cash_buffer_usd": buf,
        "cash_buffer_flexible": prof["cash_buffer_flexible"],
        "deployable_equity_cash_usd": deployable,
        "max_sector_weight_pct": prof["max_sector_weight_pct"],
        "target_beta_range": [prof["target_beta_min"], prof["target_beta_max"]],
        "min_upside_to_base_pct": prof["min_upside_to_base_pct"],
        "min_asymmetry_rr": prof["min_asymmetry_rr"],
        "max_holdings": prof["max_holdings"],
        "holdings_count": holdings_count,
        "max_core_weight_pct": prof["max_core_weight_pct"],
        "max_swing_weight_pct": prof["max_swing_weight_pct"],
        "min_position_weight_pct": prof["min_position_weight_pct"],
        "entry_pacing_style": pacing_style,
        "entry_pacing_summary": pacing_summary,
        "no_fly_exclusions": prof["no_fly_exclusions"],
        "tax_mode": "pre_tax_merit_only",
        "sleeve_policy": {
            "core": f"Long-term Core Compounder (up to {prof['max_core_weight_pct']:.0f}% weight): tolerate normal pullbacks unless thesis breaks or cap breached.",
            "swing": f"Tactical Swing (up to {prof['max_swing_weight_pct']:.0f}% weight): enforce tight stop-loss discipline and take profits near targets.",
            "turnaround": f"Turnaround / Income (up to {prof['max_swing_weight_pct']:.0f}% weight): wider stop tolerance while thesis resets; monitor thesis checkpoints.",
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
    if ctx["cash_buffer_flexible"]:
        cash_line = (
            f"- Opportunistic Barbell Cash (Soft Reserve): target ~${ctx['permanent_cash_buffer_usd']:,.0f} "
            f"safety reserve (flexible for generational or high-conviction dislocations; patient total-return "
            f"deployment over 1-3Y without forcing cash to work or chasing yield){dep_txt}."
        )
    else:
        cash_line = (
            f"- Opportunistic Barbell Cash: keep ${ctx['permanent_cash_buffer_usd']:,.0f} permanent safety buffer "
            f"untouched{dep_txt}."
        )

    max_h = int(ctx["max_holdings"])
    cur_h = int(ctx["holdings_count"])
    lines = [
        "Personal Investor Playbook & Constraints:",
        cash_line,
        (
            f"- Position Count Cap: hold at most {max_h} stocks (currently {cur_h}/{max_h}). Once at "
            f"{max(1, max_h - 1)}-{max_h} positions, enforce a strict One-In / One-Out displacement test: "
            f"any new buy idea must beat and replace (or trim) the weakest existing holding."
        ),
        (
            f"- Single-Stock & Sector Caps: max {ctx['max_core_weight_pct']:.0f}% per Core winner, max "
            f"{ctx['max_swing_weight_pct']:.0f}% per Swing/Turnaround position, and >= "
            f"{ctx['min_position_weight_pct']:.1f}% minimum meaningful position floor (flag smaller stakes to "
            f"scale up or consolidate); no fixed portfolio-wide sleeve % targets. Max "
            f"{ctx['max_sector_weight_pct']:.0f}% in any single sector; target portfolio beta "
            f"{ctx['target_beta_range'][0]:.2f}-{ctx['target_beta_range'][1]:.2f}."
        ),
        (
            f"- Buy Hurdles: require >= {ctx['min_upside_to_base_pct']:.0f}% upside to Base PT "
            f"and >= {ctx['min_asymmetry_rr']:.2f}x R/R to rate Buy Now."
        ),
        f"- Entry & Profit Discipline: {ctx['entry_pacing_summary']}",
        "- Position Sleeves: treat 'core' as long-term compounders (do not advise knee-jerk trims on normal dips unless thesis/cap breaks), 'turnaround' with wider stop tolerance, and 'swing' with strict stop/target discipline.",
        "- Keep analysis purely pre-tax / investment-merit focused.",
    ]
    if ctx["no_fly_exclusions"]:
        lines.append("- Hard No-Fly Exclusions (NEVER recommend or rank as Buy): " + "; ".join(ctx["no_fly_exclusions"]))
    if ctx["playbook_rules"]:
        lines.append("- Explicit Personal Rules ('Keep Me Honest'):")
        for idx, rule in enumerate(ctx["playbook_rules"], start=1):
            lines.append(f"  {idx}. {rule}")
    return "\n".join(lines)
