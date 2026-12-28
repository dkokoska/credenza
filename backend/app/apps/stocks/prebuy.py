from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from ...core.llm import call_local_loaded_json, get_last_llm_model_used
from .ai import (
    DEFAULT_GEMINI_MODEL,
    _get_cached_ai,
    _require_gemini_key,
    _save_cached_ai,
    _str_list,
    call_gemini_json,
)
from .market_data import fetch_extended_quotes
from .markets import get_cached_markets_state, get_markets_overview, summarize_opening_tape_for_ai
from .playbook import (
    format_investor_profile_for_ai,
    format_investor_profile_prompt_block,
    get_investor_profile,
    match_no_fly_exclusions,
    normalize_sleeve,
)
from .portfolio import (
    PORTFOLIO_REVIEW_CACHE_KEY,
    _ensure_stock_row,
    _log_tx,
    _pearson_corr,
    get_portfolio_summary,
    record_portfolio_snapshot,
    upsert_holding,
)
from .schema import (
    compute_live_model_metrics,
    format_model_pt_summary,
    get_1w_price_trajectories,
    get_cached_memo_ratings,
    get_score_deltas_7d,
    get_settings,
    save_settings,
)
from .tactical import (
    _evaluate_row,
    _get_benchmark_change_pct,
    _load_cached_insider_buy_symbols,
    _load_escalating_filing_symbols,
    compute_tactical_horizon,
    scan_bargain_radar,
)

VALID_PREBUY_STAGES = {"ready", "pullback", "researching"}
PREBUY_RANKER_CACHE_KEY = "prebuy_ai_ranker"
PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY = "prebuy_ai_ranker_with_portfolio"
STAGE_PRIORITY = {"ready": 0, "pullback": 1, "researching": 2}
VALID_RANKER_ACTIONS = {
    "Buy Now",
    "Add to Position",
    "Starter Position",
    "Wait for Pullback",
    "Hold Off / Risk",
}


def _ranker_cache_key(include_portfolio: bool) -> str:
    return PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY if include_portfolio else PREBUY_RANKER_CACHE_KEY


def _ranker_prev_cache_key(include_portfolio: bool) -> str:
    return f"{_ranker_cache_key(include_portfolio)}:prev"


def is_local_model_name(model_used: Optional[str]) -> bool:
    """Return True if model_used represents a local GPU/Ollama model rather than Cloud Gemini."""
    m = str(model_used or "").strip().lower()
    return m.startswith("local") or "gemma" in m


def _invalidate_prebuy_ranker(conn: sqlite3.Connection) -> None:
    """Preserve prior Ranker snapshot under :prev before clearing active Ranker caches."""
    for key in (PREBUY_RANKER_CACHE_KEY, PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY):
        existing = _get_cached_ai(conn, key)
        if existing:
            _save_cached_ai(
                conn,
                f"{key}:prev",
                existing,
                str(existing.get("model_used") or ""),
            )
    conn.execute(
        "DELETE FROM ai_cache WHERE cache_key IN (?, ?)",
        (PREBUY_RANKER_CACHE_KEY, PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY),
    )


def _days_until_date(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    raw = str(date_str).strip()[:10]
    if len(raw) < 10:
        return None
    try:
        target = date.fromisoformat(raw)
    except ValueError:
        return None
    today = datetime.now(timezone.utc).date()
    return (target - today).days


def _validate_non_negative_opt(val: Optional[float], label: str) -> Optional[float]:
    if val is None:
        return None
    num = float(val)
    if num < 0:
        raise ValueError(f"{label} cannot be negative.")
    return num


def _to_float_opt(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


_get_1w_price_trajectories = get_1w_price_trajectories


def get_prebuy_summary(
    conn: sqlite3.Connection,
    include_extended: bool = False,
    force_extended: bool = False,
) -> Dict[str, Any]:
    settings = get_settings(conn)
    try:
        cash = max(0.0, float(settings.get("portfolio_cash") or 0.0))
    except Exception:
        cash = 0.0

    owned_rows = conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    owned_syms = {str(r["symbol"]).upper() for r in owned_rows}

    profile = get_investor_profile(conn)
    perm_buf = float(profile.get("permanent_cash_buffer_usd") or 0.0)
    deployable_cash = round(max(0.0, cash - perm_buf), 2)
    min_upside_pct = float(profile.get("min_upside_to_base_pct") or 18.0)
    min_rr_val = float(profile.get("min_asymmetry_rr") or 1.75)
    no_fly_rules = list(profile.get("no_fly_exclusions") or [])
    max_holdings = int(profile.get("max_holdings") or 19)
    max_core_w = float(profile.get("max_core_weight_pct") or 15.0)
    max_swing_w = float(profile.get("max_swing_weight_pct") or 6.0)
    min_pos_floor_w = float(profile.get("min_position_weight_pct") or 2.0)
    max_sector_w = float(profile.get("max_sector_weight_pct") or 35.0)
    cash_buf_flex = bool(profile.get("cash_buffer_flexible", True))
    holdings_count = len(owned_syms)
    if holdings_count >= max_holdings:
        holdings_cap_status = "at_or_over_cap"
    elif holdings_count >= max(1, max_holdings - 2):
        holdings_cap_status = "near_cap"
    else:
        holdings_cap_status = "ok"

    rows = conn.execute(
        """
        SELECT p.symbol, p.stage, COALESCE(p.sleeve, 'core') AS sleeve,
               p.target_entry, p.stop_loss, p.price_target,
               p.planned_amount, p.notes, p.tranches_filled, p.initial_planned_amount,
               p.added_at, p.updated_at,
               s.name, s.sector, s.industry, s.price, s.change, s.change_pct, s.day_low, s.day_high,
               s.sma_20, s.sma_50, s.sma_200, s.macd_hist,
               s.composite_score, s.valuation_score, s.health_score, s.signal_tier,
               s.rsi_14, s.pe_fwd, s.peg_fwd, s.yield_fwd, s.beta_24m,
               s.volume, s.avg_vol, s.week52_high, s.next_earnings_date,
               s.model_bear_target, s.model_base_target, s.model_bull_target,
               s.model_asymmetry_rr, s.cycle_risk_level, s.durability_score, s.model_updated_at,
               COALESCE(s.model_pt_is_custom, 0) AS model_pt_is_custom,
               s.in_watchlist
        FROM prebuy_items p
        LEFT JOIN stocks s ON s.symbol = p.symbol
        ORDER BY p.symbol ASC
        """
    ).fetchall()

    deltas = get_score_deltas_7d(conn)
    memo_map = get_cached_memo_ratings(conn)

    try:
        _, cached_frames = get_cached_markets_state()
    except Exception:
        cached_frames = {}
    tactical_outlook = compute_tactical_horizon(conn, frames=cached_frames)
    tactical_score = int(tactical_outlook.get("composite_score") or 0)
    tactical_regime = str(tactical_outlook.get("regime") or "Neutral / Two-Way Chop")
    bench_chg = _get_benchmark_change_pct(conn)
    insider_buys = _load_cached_insider_buy_symbols(conn)
    escalating_filings = _load_escalating_filing_symbols(conn)
    prebuy_raw_map: Dict[str, Dict[str, Any]] = {
        str(r["symbol"]).upper(): dict(r) for r in rows
    }
    trajectories = _get_1w_price_trajectories(
        conn,
        list(prebuy_raw_map.keys()),
        {sym: _to_float_opt(raw.get("price")) for sym, raw in prebuy_raw_map.items()},
    )
    today_utc = datetime.now(timezone.utc).date()

    items: List[Dict[str, Any]] = []
    ready_count = 0
    pullback_count = 0
    researching_count = 0
    in_buy_zone_count = 0
    near_buy_zone_count = 0
    stale_count = 0
    earnings_warning_count = 0
    no_fly_count = 0
    total_planned_amount = 0.0

    for r in rows:
        sym = str(r["symbol"]).upper()
        stage = str(r["stage"] or "ready").lower()
        if stage not in VALID_PREBUY_STAGES:
            stage = "researching"

        if stage == "ready":
            ready_count += 1
        elif stage == "pullback":
            pullback_count += 1
        else:
            researching_count += 1

        price = _to_float_opt(r["price"])
        target_entry = _to_float_opt(r["target_entry"])
        stop_loss = _to_float_opt(r["stop_loss"])
        price_target = _to_float_opt(r["price_target"])
        planned_amount = _to_float_opt(r["planned_amount"])

        in_buy_zone = bool(
            price is not None and target_entry is not None and target_entry > 0 and price <= target_entry
        )
        if in_buy_zone:
            in_buy_zone_count += 1

        pct_to_entry: Optional[float] = None
        if price is not None and target_entry is not None and target_entry > 0:
            pct_to_entry = round(((price - target_entry) / target_entry) * 100.0, 2)

        near_buy_zone = bool(
            not in_buy_zone and pct_to_entry is not None and 0.0 < pct_to_entry <= 2.5
        )
        if near_buy_zone:
            near_buy_zone_count += 1

        ref_entry = target_entry if (target_entry is not None and target_entry > 0) else price
        reward_risk: Optional[float] = None
        if (
            ref_entry is not None
            and price_target is not None
            and stop_loss is not None
            and price_target > ref_entry > stop_loss
        ):
            reward_risk = round((price_target - ref_entry) / (ref_entry - stop_loss), 2)

        est_shares: Optional[float] = None
        if planned_amount is not None and planned_amount > 0:
            total_planned_amount += planned_amount
            if ref_entry is not None and ref_entry > 0:
                est_shares = round(planned_amount / ref_entry, 4)

        earnings_days = _days_until_date(r["next_earnings_date"])
        earnings_soon = earnings_days is not None and 0 <= earnings_days <= 7
        if earnings_soon:
            earnings_warning_count += 1

        days_staged = 0
        raw_added = str(r["added_at"] or "").strip()[:10]
        if len(raw_added) == 10:
            try:
                days_staged = max(0, (today_utc - date.fromisoformat(raw_added)).days)
            except ValueError:
                days_staged = 0

        delta_7d = deltas.get(sym)
        is_stale = False
        stale_reason: Optional[str] = None
        if days_staged >= 14:
            if delta_7d is not None and float(delta_7d) <= -5.0:
                is_stale = True
                stale_reason = f"Staged {days_staged}d · Score {float(delta_7d):+.1f} (7d)"
            elif stage == "researching" and target_entry is None:
                is_stale = True
                stale_reason = f"Staged {days_staged}d with no entry plan"
            elif pct_to_entry is not None and pct_to_entry > 25.0:
                is_stale = True
                stale_reason = f"Staged {days_staged}d · {pct_to_entry:.0f}% above entry"
        if is_stale:
            stale_count += 1

        knife_status: Optional[str] = None
        knife_label: Optional[str] = None
        bargain_score: Optional[int] = None
        rec_frac: Optional[float] = None
        rec_label: Optional[str] = None
        warn_full = False
        if price is not None and price > 0:
            ev = _evaluate_row(
                dict(r),
                bench_chg=bench_chg,
                tactical_score=tactical_score,
                owned_set=owned_syms,
                prebuy_map=prebuy_raw_map,
                insider_buys=insider_buys,
                escalating_filings=escalating_filings,
            )
            knife_status = ev["knife_status"]
            knife_label = ev["knife_label"]
            bargain_score = int(ev["bargain_score"])
            rec_frac = float(ev["recommended_tranche_fraction"])
            rec_label = str(ev["recommended_tranche_label"])
            warn_full = bool(
                knife_status in ("falling_knife", "stretched_high")
                or tactical_score <= -25
                or earnings_soon
                or (knife_status == "pullback_watch" and tactical_score <= -15)
            )

        live_up, live_rr = compute_live_model_metrics(
            price, r["model_bear_target"], r["model_base_target"]
        )
        stored_rr = _to_float_opt(r["model_asymmetry_rr"])
        eff_rr = live_rr if live_up is not None else (live_rr if live_rr is not None else stored_rr)

        meets_hurdle: Optional[bool] = None
        hurdle_note: Optional[str] = None
        if live_up is not None:
            up_pct = live_up * 100.0
            up_ok = up_pct >= min_upside_pct
            rr_ok = eff_rr is None or eff_rr >= min_rr_val
            meets_hurdle = up_ok and rr_ok
            if meets_hurdle:
                rr_txt = f" & {eff_rr:.2f}R" if eff_rr is not None else ""
                hurdle_note = f"Meets >={min_upside_pct:.0f}% PT{rr_txt}"
            elif not up_ok:
                hurdle_note = f"+{up_pct:.1f}% PT (<{min_upside_pct:.0f}% min)"
            elif eff_rr is not None:
                hurdle_note = f"{eff_rr:.2f}R (<{min_rr_val:.2f}R min)"

        no_fly_hits = match_no_fly_exclusions(
            no_fly_rules,
            symbol=sym,
            name=str(r["name"] or ""),
            sector=str(r["sector"] or ""),
            industry=str(r["industry"] or ""),
            notes=str(r["notes"] or ""),
        )
        if no_fly_hits:
            no_fly_count += 1

        items.append(
            {
                "symbol": sym,
                "name": r["name"],
                "sector": r["sector"],
                "stage": stage,
                "sleeve": normalize_sleeve(r["sleeve"]),
                "target_entry": target_entry,
                "stop_loss": stop_loss,
                "price_target": price_target,
                "planned_amount": planned_amount,
                "notes": r["notes"] or "",
                "tranches_filled": int(r["tranches_filled"] or 0),
                "initial_planned_amount": _to_float_opt(r["initial_planned_amount"]),
                "price": round(price, 4) if price is not None else None,
                "change": _to_float_opt(r["change"]),
                "change_pct": _to_float_opt(r["change_pct"]),
                "change_1w_pct": trajectories.get(sym, ([], None))[1],
                "sparkline_1w": trajectories.get(sym, ([], None))[0],
                "sma_20": _to_float_opt(r["sma_20"]),
                "sma_50": _to_float_opt(r["sma_50"]),
                "sma_200": _to_float_opt(r["sma_200"]),
                "composite_score": _to_float_opt(r["composite_score"]),
                "signal_tier": r["signal_tier"],
                "score_delta_7d": delta_7d,
                "rsi_14": _to_float_opt(r["rsi_14"]),
                "pe_fwd": _to_float_opt(r["pe_fwd"]),
                "peg_fwd": _to_float_opt(r["peg_fwd"]),
                "yield_fwd": _to_float_opt(r["yield_fwd"]),
                "beta_24m": _to_float_opt(r["beta_24m"]),
                "next_earnings_date": r["next_earnings_date"],
                "in_portfolio": sym in owned_syms,
                "pct_to_entry": pct_to_entry,
                "in_buy_zone": in_buy_zone,
                "near_buy_zone": near_buy_zone,
                "reward_risk": reward_risk,
                "est_shares": est_shares,
                "earnings_days": earnings_days,
                "earnings_soon": earnings_soon,
                "days_staged": days_staged,
                "is_stale": is_stale,
                "stale_reason": stale_reason,
                "knife_status": knife_status,
                "knife_label": knife_label,
                "bargain_score": bargain_score,
                "recommended_tranche_fraction": rec_frac,
                "recommended_tranche_label": rec_label,
                "should_warn_full_size": warn_full,
                "ai_verdict": (memo_map.get(sym) or {}).get("ai_verdict"),
                "ai_conviction": (memo_map.get(sym) or {}).get("ai_conviction"),
                "ai_memo_at": (memo_map.get(sym) or {}).get("ai_memo_at"),
                "model_bear_target": _to_float_opt(r["model_bear_target"]),
                "model_base_target": _to_float_opt(r["model_base_target"]),
                "model_bull_target": _to_float_opt(r["model_bull_target"]),
                "model_upside_pct": live_up,
                "model_asymmetry_rr": live_rr if live_up is not None else (live_rr if live_rr is not None else stored_rr),
                "cycle_risk_level": r["cycle_risk_level"],
                "durability_score": int(r["durability_score"]) if r["durability_score"] is not None else None,
                "model_updated_at": r["model_updated_at"],
                "model_pt_is_custom": bool(r["model_pt_is_custom"]),
                "meets_buy_hurdle": meets_hurdle,
                "hurdle_note": hurdle_note,
                "no_fly_matches": no_fly_hits,
                "model_pt_summary": format_model_pt_summary(
                    r["cycle_risk_level"],
                    r["model_bear_target"],
                    r["model_base_target"],
                    r["model_bull_target"],
                ),
                "market_state": None,
                "ext_session": None,
                "ext_price": None,
                "ext_change": None,
                "ext_change_pct": None,
                "ext_in_buy_zone": False,
                "ext_near_buy_zone": False,
                "ext_pct_to_entry": None,
                "added_at": r["added_at"],
                "updated_at": r["updated_at"],
            }
        )

    extended_session: Optional[str] = None
    extended_in_buy_zone_count = 0
    extended_near_buy_zone_count = 0
    extended_updated_at: Optional[str] = None
    if include_extended and items:
        ext_map = fetch_extended_quotes(
            [str(it["symbol"]) for it in items],
            force_refresh=force_extended,
        )
        session_counts: Dict[str, int] = {}
        ext_ts_list: List[str] = []
        for it in items:
            q = ext_map.get(str(it["symbol"]).upper())
            if not q:
                continue
            it["market_state"] = q.get("market_state")
            ext_sess = q.get("ext_session")
            ext_px = q.get("ext_price")
            if ext_sess and ext_px is not None:
                ext_val = float(ext_px)
                it["ext_session"] = ext_sess
                it["ext_price"] = round(ext_val, 4)
                it["ext_change"] = q.get("ext_change")
                it["ext_change_pct"] = q.get("ext_change_pct")
                te = it.get("target_entry")
                if te is not None and float(te) > 0:
                    te_f = float(te)
                    ext_pct = round(((ext_val - te_f) / te_f) * 100.0, 2)
                    it["ext_pct_to_entry"] = ext_pct
                    in_ext_bz = ext_val <= te_f
                    in_ext_near = (not in_ext_bz) and 0.0 < ext_pct <= 2.5
                    it["ext_in_buy_zone"] = in_ext_bz
                    it["ext_near_buy_zone"] = in_ext_near
                    if in_ext_bz:
                        extended_in_buy_zone_count += 1
                    elif in_ext_near:
                        extended_near_buy_zone_count += 1
                session_counts[ext_sess] = session_counts.get(ext_sess, 0) + 1
                if q.get("updated_at"):
                    ext_ts_list.append(str(q["updated_at"]))
        if session_counts:
            extended_session = max(session_counts.items(), key=lambda kv: kv[1])[0]
            extended_updated_at = max(ext_ts_list) if ext_ts_list else None

    items.sort(
        key=lambda x: (
            0 if (x["in_buy_zone"] or x.get("ext_in_buy_zone")) else (1 if (x.get("near_buy_zone") or x.get("ext_near_buy_zone")) else 2),
            STAGE_PRIORITY.get(x["stage"], 9),
            -(x["composite_score"] if x["composite_score"] is not None else -1.0),
            x["symbol"],
        )
    )

    discovery_candidates: List[Dict[str, Any]] = []
    seen_disc = owned_syms | set(prebuy_raw_map.keys())
    try:
        radar = scan_bargain_radar(conn, tactical_outlook=tactical_outlook, limit=25)
        for b in radar.get("bargains") or []:
            bsym = str(b.get("symbol") or "").upper()
            if not bsym or bsym in seen_disc or b.get("knife_status") == "falling_knife":
                continue
            seen_disc.add(bsym)
            discovery_candidates.append(
                {
                    "symbol": bsym,
                    "name": b.get("name"),
                    "sector": b.get("sector"),
                    "price": b.get("price"),
                    "change_pct": b.get("change_pct"),
                    "composite_score": b.get("composite_score"),
                    "signal_tier": b.get("signal_tier"),
                    "bargain_score": int(b.get("bargain_score") or 0),
                    "knife_status": str(b.get("knife_status") or "pullback_watch"),
                    "knife_label": str(b.get("knife_label") or "Pullback Watch"),
                    "recommended_tranche_label": b.get("recommended_tranche_label"),
                    "model_upside_pct": b.get("model_upside_pct"),
                    "model_asymmetry_rr": b.get("model_asymmetry_rr"),
                    "headline_reason": str(b.get("summary") or "Quality setup"),
                }
            )
            if len(discovery_candidates) >= 5:
                break
    except Exception:
        pass

    if len(discovery_candidates) < 5:
        top_rows = conn.execute(
            """
            SELECT symbol, name, sector, price, change_pct, composite_score, signal_tier,
                   model_bear_target, model_base_target
            FROM stocks
            WHERE is_benchmark = 0 AND price IS NOT NULL AND price > 0
            ORDER BY COALESCE(composite_score, 0) DESC, symbol ASC
            LIMIT 25
            """
        ).fetchall()
        for tr in top_rows:
            tsym = str(tr["symbol"]).upper()
            if tsym in seen_disc:
                continue
            seen_disc.add(tsym)
            tpx = _to_float_opt(tr["price"])
            up, rr = compute_live_model_metrics(tpx, tr["model_bear_target"], tr["model_base_target"])
            discovery_candidates.append(
                {
                    "symbol": tsym,
                    "name": tr["name"],
                    "sector": tr["sector"],
                    "price": round(tpx, 2) if tpx is not None else None,
                    "change_pct": _to_float_opt(tr["change_pct"]),
                    "composite_score": _to_float_opt(tr["composite_score"]),
                    "signal_tier": tr["signal_tier"],
                    "bargain_score": 0,
                    "knife_status": "constructive_trend",
                    "knife_label": "Top Quant Rank",
                    "recommended_tranche_label": "Full / Deploy",
                    "model_upside_pct": up,
                    "model_asymmetry_rr": rr,
                    "headline_reason": f"Score {tr['composite_score']:.0f}" if tr["composite_score"] is not None else "Quant watchlist candidate",
                }
            )
            if len(discovery_candidates) >= 5:
                break

    total_planned_rounded = round(total_planned_amount, 2)
    macro_snap = None
    try:
        from .macro_engine import get_cached_macro_horizon, get_macro_sector_stance

        macro_snap = get_cached_macro_horizon(conn)
        if macro_snap:
            for it in items:
                it["macro_sector_stance"] = get_macro_sector_stance(it.get("sector"), macro_snap)
    except Exception:
        macro_snap = None

    macro_posture = (macro_snap or {}).get("action_posture") or {}
    return {
        "items": items,
        "total_count": len(items),
        "ready_count": ready_count,
        "pullback_count": pullback_count,
        "researching_count": researching_count,
        "in_buy_zone_count": in_buy_zone_count,
        "near_buy_zone_count": near_buy_zone_count,
        "stale_count": stale_count,
        "earnings_warning_count": earnings_warning_count,
        "portfolio_cash": round(cash, 2),
        "permanent_cash_buffer_usd": round(perm_buf, 2),
        "deployable_cash_usd": deployable_cash,
        "min_upside_to_base_pct": round(min_upside_pct, 1),
        "min_asymmetry_rr": round(min_rr_val, 2),
        "total_planned_amount": total_planned_rounded,
        "cash_remaining_after_plan": round(cash - total_planned_rounded, 2),
        "extended_session": extended_session,
        "extended_in_buy_zone_count": extended_in_buy_zone_count,
        "extended_near_buy_zone_count": extended_near_buy_zone_count,
        "extended_updated_at": extended_updated_at,
        "tactical_regime": tactical_regime,
        "tactical_score": tactical_score,
        "macro_regime": (macro_snap or {}).get("regime_label"),
        "macro_quadrant": (macro_snap or {}).get("quadrant"),
        "macro_score": (macro_snap or {}).get("composite_score"),
        "macro_entry_posture": macro_posture.get("entry_rule"),
        "no_fly_count": no_fly_count,
        "holdings_count": holdings_count,
        "max_holdings": max_holdings,
        "holdings_cap_status": holdings_cap_status,
        "max_core_weight_pct": round(max_core_w, 2),
        "max_swing_weight_pct": round(max_swing_w, 2),
        "min_position_weight_pct": round(min_pos_floor_w, 2),
        "max_sector_weight_pct": round(max_sector_w, 1),
        "cash_buffer_flexible": cash_buf_flex,
        "discovery_candidates": discovery_candidates,
    }


def upsert_prebuy_item(
    conn: sqlite3.Connection,
    symbol: str,
    stage: str = "ready",
    sleeve: str = "core",
    target_entry: Optional[float] = None,
    stop_loss: Optional[float] = None,
    price_target: Optional[float] = None,
    planned_amount: Optional[float] = None,
    notes: str = "",
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    norm_stage = (stage or "ready").strip().lower()
    if norm_stage not in VALID_PREBUY_STAGES:
        raise ValueError(f"Invalid Pre-Buy stage '{stage}'. Must be ready, pullback, or researching.")
    norm_sleeve = normalize_sleeve(sleeve)

    t_entry = _validate_non_negative_opt(target_entry, "Target entry")
    s_loss = _validate_non_negative_opt(stop_loss, "Stop loss")
    p_target = _validate_non_negative_opt(price_target, "Price target")
    p_amt = _validate_non_negative_opt(planned_amount, "Planned amount")

    _ensure_stock_row(conn, sym)
    clean_notes = (notes or "").strip()
    if not clean_notes:
        existing_pb = conn.execute(
            "SELECT notes FROM prebuy_items WHERE symbol = ?",
            (sym,),
        ).fetchone()
        existing_notes = str(existing_pb["notes"] or "").strip() if existing_pb else ""
        if existing_notes:
            clean_notes = existing_notes
        else:
            st_row = conn.execute(
                """
                SELECT cycle_risk_level, model_bear_target, model_base_target, model_bull_target
                FROM stocks WHERE symbol = ?
                """,
                (sym,),
            ).fetchone()
            if st_row:
                clean_notes = (
                    format_model_pt_summary(
                        st_row["cycle_risk_level"],
                        st_row["model_bear_target"],
                        st_row["model_base_target"],
                        st_row["model_bull_target"],
                    )
                    or ""
                )
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO prebuy_items (
            symbol, stage, sleeve, target_entry, stop_loss, price_target, planned_amount, notes,
            tranches_filled, initial_planned_amount, added_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            stage = excluded.stage,
            sleeve = excluded.sleeve,
            target_entry = excluded.target_entry,
            stop_loss = excluded.stop_loss,
            price_target = excluded.price_target,
            planned_amount = excluded.planned_amount,
            initial_planned_amount = COALESCE(excluded.planned_amount, prebuy_items.initial_planned_amount),
            notes = excluded.notes,
            updated_at = excluded.updated_at
        """,
        (sym, norm_stage, norm_sleeve, t_entry, s_loss, p_target, p_amt, clean_notes, p_amt, now_iso, now_iso),
    )
    _invalidate_prebuy_ranker(conn)
    conn.commit()
    return get_prebuy_summary(conn)


def update_prebuy_item(
    conn: sqlite3.Connection,
    symbol: str,
    fields: Dict[str, Any],
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    existing = conn.execute("SELECT * FROM prebuy_items WHERE symbol = ?", (sym,)).fetchone()
    if not existing:
        raise ValueError(f"{sym} is not in your Pre-Buy Pad.")

    updates: Dict[str, Any] = {}
    if "stage" in fields and fields["stage"] is not None:
        norm_stage = str(fields["stage"]).strip().lower()
        if norm_stage not in VALID_PREBUY_STAGES:
            raise ValueError(f"Invalid Pre-Buy stage '{norm_stage}'.")
        updates["stage"] = norm_stage
    if "sleeve" in fields and fields["sleeve"] is not None:
        updates["sleeve"] = normalize_sleeve(fields["sleeve"])
    if "target_entry" in fields:
        updates["target_entry"] = _validate_non_negative_opt(fields["target_entry"], "Target entry")
    if "stop_loss" in fields:
        updates["stop_loss"] = _validate_non_negative_opt(fields["stop_loss"], "Stop loss")
    if "price_target" in fields:
        updates["price_target"] = _validate_non_negative_opt(fields["price_target"], "Price target")
    if "planned_amount" in fields:
        p_upd = _validate_non_negative_opt(fields["planned_amount"], "Planned amount")
        updates["planned_amount"] = p_upd
        if p_upd is not None and _to_float_opt(existing["initial_planned_amount"]) is None:
            updates["initial_planned_amount"] = p_upd
    if "notes" in fields and fields["notes"] is not None:
        updates["notes"] = str(fields["notes"]).strip()

    updates["updated_at"] = datetime.now(timezone.utc).isoformat()

    assignments = ", ".join(f"{k} = ?" for k in updates.keys())
    params = list(updates.values()) + [sym]
    conn.execute(f"UPDATE prebuy_items SET {assignments} WHERE symbol = ?", params)
    _invalidate_prebuy_ranker(conn)
    conn.commit()
    return get_prebuy_summary(conn)


def auto_plan_prebuy_items(
    conn: sqlite3.Connection,
    *,
    symbol: Optional[str] = None,
    sizing_mode: str = "portfolio_pct",
    portfolio_pct: float = 2.0,
    risk_pct: float = 0.75,
    fixed_usd: float = 15000.0,
    overwrite: bool = False,
) -> Dict[str, Any]:
    clean_sym = (symbol or "").strip().upper() or None
    mode = (sizing_mode or "portfolio_pct").strip().lower()
    if mode not in {"portfolio_pct", "risk_pct", "fixed_usd"}:
        raise ValueError(f"Unsupported sizing_mode '{sizing_mode}'.")

    portfolio_snap = get_portfolio_summary(conn, include_extended=False)
    ref_capital = float(portfolio_snap.get("total_value") or 0.0)
    if ref_capital <= 0:
        ref_capital = max(float(portfolio_snap.get("cash") or 0.0), float(fixed_usd) * 4.0)

    sql = """
        SELECT p.symbol, p.stage, p.target_entry, p.stop_loss, p.price_target,
               p.planned_amount, p.initial_planned_amount, p.notes,
               s.price, s.sma_50, s.sma_200,
               s.model_bear_target, s.model_base_target, s.model_bull_target, s.cycle_risk_level
        FROM prebuy_items p
        LEFT JOIN stocks s ON s.symbol = p.symbol
    """
    params: List[Any] = []
    if clean_sym:
        sql += " WHERE p.symbol = ?"
        params.append(clean_sym)

    target_rows = conn.execute(sql, params).fetchall()
    if clean_sym and not target_rows:
        raise ValueError(f"{clean_sym} is not in your Pre-Buy Pad.")

    now_iso = datetime.now(timezone.utc).isoformat()
    for row in target_rows:
        sym = str(row["symbol"]).upper()
        cur_stage = str(row["stage"] or "ready").lower()
        px = _to_float_opt(row["price"])
        sma50 = _to_float_opt(row["sma_50"])
        sma200 = _to_float_opt(row["sma_200"])
        m_bear = _to_float_opt(row["model_bear_target"])
        m_base = _to_float_opt(row["model_base_target"])

        cur_entry = _to_float_opt(row["target_entry"])
        cur_stop = _to_float_opt(row["stop_loss"])
        cur_target = _to_float_opt(row["price_target"])
        cur_planned = _to_float_opt(row["planned_amount"])

        eff_entry = cur_entry
        if eff_entry is None or overwrite:
            anchors_below = [
                a
                for a in (sma50, sma200, m_bear)
                if a is not None and a > 0 and (px is None or a <= px * 0.995)
            ]
            if cur_stage in ("pullback", "researching"):
                if anchors_below:
                    eff_entry = round(max(anchors_below), 2)
                elif px is not None and px > 0:
                    eff_entry = round(px * 0.97, 2)
            else:
                if px is not None and px > 0:
                    eff_entry = round(px, 2)
                elif sma50 is not None and sma50 > 0:
                    eff_entry = round(sma50, 2)

        eff_stop = cur_stop
        if (eff_stop is None or overwrite) and eff_entry is not None and eff_entry > 0:
            bear_stop = (m_bear * 0.98) if (m_bear is not None and 0 < m_bear < eff_entry * 0.96) else None
            base_stop = eff_entry * 0.92
            chosen_stop = max(base_stop * 0.85, bear_stop) if bear_stop is not None else base_stop
            eff_stop = round(max(0.01, min(eff_entry * 0.95, chosen_stop)), 2)

        eff_target = cur_target
        if (eff_target is None or overwrite) and eff_entry is not None and eff_entry > 0:
            if m_base is not None and m_base > eff_entry * 1.05:
                eff_target = round(m_base, 2)
            elif eff_stop is not None and eff_entry > eff_stop:
                eff_target = round(eff_entry + 2.5 * (eff_entry - eff_stop), 2)
            else:
                eff_target = round(eff_entry * 1.20, 2)

        eff_planned = cur_planned
        if eff_planned is None or overwrite:
            if mode == "risk_pct" and eff_entry is not None and eff_stop is not None and eff_entry > eff_stop:
                risk_usd = ref_capital * (float(risk_pct) / 100.0)
                est_sh = risk_usd / (eff_entry - eff_stop)
                eff_planned = round(min(ref_capital * 0.15, est_sh * eff_entry), 2)
            elif mode == "fixed_usd":
                eff_planned = round(float(fixed_usd), 2)
            else:
                eff_planned = round(ref_capital * (float(portfolio_pct) / 100.0), 2)

        next_stage = cur_stage
        if cur_stage == "researching" and eff_entry is not None and eff_entry > 0:
            next_stage = "pullback" if (px is not None and px > eff_entry) else "ready"

        init_plan = _to_float_opt(row["initial_planned_amount"]) or eff_planned
        default_notes = (
            format_model_pt_summary(
                row["cycle_risk_level"],
                m_bear,
                m_base,
                _to_float_opt(row["model_bull_target"]),
            )
            or ""
        )
        conn.execute(
            """
            UPDATE prebuy_items
            SET stage = ?, target_entry = ?, stop_loss = ?, price_target = ?,
                planned_amount = ?, initial_planned_amount = COALESCE(initial_planned_amount, ?),
                notes = CASE WHEN TRIM(COALESCE(notes, '')) = '' THEN ? ELSE notes END,
                updated_at = ?
            WHERE symbol = ?
            """,
            (next_stage, eff_entry, eff_stop, eff_target, eff_planned, init_plan, default_notes, now_iso, sym),
        )

    _invalidate_prebuy_ranker(conn)
    conn.commit()
    return get_prebuy_summary(conn)


def delete_prebuy_item(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    res = conn.execute("DELETE FROM prebuy_items WHERE symbol = ?", (sym,))
    if res.rowcount == 0:
        raise ValueError(f"{sym} is not in your Pre-Buy Pad.")
    _invalidate_prebuy_ranker(conn)
    conn.commit()
    return get_prebuy_summary(conn)


def promote_prebuy_to_portfolio(
    conn: sqlite3.Connection,
    symbol: str,
    shares: float,
    avg_cost: float,
    notes: str = "",
    deduct_cash: bool = True,
    stop_loss: Optional[float] = None,
    price_target: Optional[float] = None,
    keep_in_prebuy: bool = False,
    next_entry_step_pct: Optional[float] = None,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")
    s_loss = _validate_non_negative_opt(stop_loss, "Stop loss")
    p_target = _validate_non_negative_opt(price_target, "Price target")

    prebuy_row = conn.execute(
        """
        SELECT stage, COALESCE(sleeve, 'core') AS sleeve, target_entry, stop_loss, price_target, planned_amount, notes,
               tranches_filled, initial_planned_amount
        FROM prebuy_items WHERE symbol = ?
        """,
        (sym,),
    ).fetchone()
    if not prebuy_row:
        raise ValueError(f"{sym} is not staged in the Pre-Buy Pad.")
    prebuy_notes = str(prebuy_row["notes"] or "").strip()
    chosen_notes = (notes or "").strip() or prebuy_notes
    if not chosen_notes:
        st_row = conn.execute(
            """
            SELECT cycle_risk_level, model_bear_target, model_base_target, model_bull_target
            FROM stocks WHERE symbol = ?
            """,
            (sym,),
        ).fetchone()
        if st_row:
            chosen_notes = (
                format_model_pt_summary(
                    st_row["cycle_risk_level"],
                    st_row["model_bear_target"],
                    st_row["model_base_target"],
                    st_row["model_bull_target"],
                )
                or ""
            )
    prebuy_stop = _to_float_opt(prebuy_row["stop_loss"])
    prebuy_target = _to_float_opt(prebuy_row["price_target"])
    staged_entry = _to_float_opt(prebuy_row["target_entry"])
    staged_stage = str(prebuy_row["stage"] or "ready").lower()
    staged_sleeve = normalize_sleeve(prebuy_row["sleeve"])
    tranche_num = int(prebuy_row["tranches_filled"] or 0) + 1

    existing_holding = conn.execute(
        "SELECT shares, avg_cost, stop_loss, price_target, notes, COALESCE(sleeve, 'core') AS sleeve FROM portfolio_holdings WHERE symbol = ?",
        (sym,),
    ).fetchone()

    try:
        if existing_holding:
            old_shares = float(existing_holding["shares"])
            old_cost = float(existing_holding["avg_cost"])
            total_shares = old_shares + float(shares)
            weighted_cost = (
                ((old_shares * old_cost) + (float(shares) * float(avg_cost))) / total_shares
                if total_shares > 0
                else float(avg_cost)
            )
            old_notes = str(existing_holding["notes"] or "").strip()
            merged_notes = chosen_notes or old_notes
            eff_stop = s_loss if s_loss is not None else (
                prebuy_stop if prebuy_stop is not None else _to_float_opt(existing_holding["stop_loss"])
            )
            eff_target = p_target if p_target is not None else (
                prebuy_target if prebuy_target is not None else _to_float_opt(existing_holding["price_target"])
            )
            upsert_holding(
                conn,
                sym,
                total_shares,
                weighted_cost,
                notes=merged_notes,
                commit=False,
                stop_loss=eff_stop,
                price_target=eff_target,
                sleeve=normalize_sleeve(existing_holding["sleeve"], default=staged_sleeve),
                log_tx=False,
            )
        else:
            eff_stop = s_loss if s_loss is not None else prebuy_stop
            eff_target = p_target if p_target is not None else prebuy_target
            upsert_holding(
                conn,
                sym,
                float(shares),
                float(avg_cost),
                notes=chosen_notes,
                commit=False,
                stop_loss=eff_stop,
                price_target=eff_target,
                sleeve=staged_sleeve,
                log_tx=False,
            )

        deployed_amount = round(float(shares) * float(avg_cost), 2)
        cash_delta = 0.0
        if deduct_cash:
            settings = get_settings(conn)
            try:
                cur_cash = max(0.0, float(settings.get("portfolio_cash") or 0.0))
            except Exception:
                cur_cash = 0.0
            cash_delta = -deployed_amount
            new_cash = round(max(0.0, cur_cash + cash_delta), 2)
            save_settings(conn, {"portfolio_cash": new_cash}, commit=False)

        _log_tx(
            conn,
            sym,
            "PROMOTE",
            float(shares),
            float(avg_cost),
            cash_delta,
            notes=chosen_notes or f"Promoted tranche #{tranche_num} from Pre-Buy Pad",
        )

        slippage_pct: Optional[float] = None
        if staged_entry is not None and staged_entry > 0:
            slippage_pct = round(((float(avg_cost) - staged_entry) / staged_entry) * 100.0, 2)
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO prebuy_promote_history (
                symbol, stage, staged_target_entry, exec_price, shares, deployed_amount,
                tranche_num, kept_in_prebuy, slippage_pct, promoted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sym,
                staged_stage,
                staged_entry,
                float(avg_cost),
                float(shares),
                deployed_amount,
                tranche_num,
                1 if keep_in_prebuy else 0,
                slippage_pct,
                now_iso,
            ),
        )

        if keep_in_prebuy:
            old_planned = _to_float_opt(prebuy_row["planned_amount"])
            init_planned = _to_float_opt(prebuy_row["initial_planned_amount"]) or old_planned
            remaining_planned = (
                round(max(0.0, old_planned - deployed_amount), 2)
                if old_planned is not None
                else None
            )
            next_entry = staged_entry
            if next_entry_step_pct is not None and float(next_entry_step_pct) > 0:
                ref_px = staged_entry if (staged_entry is not None and staged_entry > 0) else float(avg_cost)
                if ref_px > 0:
                    next_entry = round(ref_px * (1.0 - float(next_entry_step_pct) / 100.0), 2)
            conn.execute(
                """
                UPDATE prebuy_items
                SET stage = 'pullback',
                    target_entry = ?,
                    stop_loss = COALESCE(?, stop_loss),
                    price_target = COALESCE(?, price_target),
                    planned_amount = ?,
                    initial_planned_amount = COALESCE(initial_planned_amount, ?),
                    tranches_filled = ?,
                    notes = ?,
                    updated_at = ?
                WHERE symbol = ?
                """,
                (
                    next_entry,
                    s_loss,
                    p_target,
                    remaining_planned,
                    init_planned,
                    tranche_num,
                    chosen_notes,
                    now_iso,
                    sym,
                ),
            )
        else:
            conn.execute("DELETE FROM prebuy_items WHERE symbol = ?", (sym,))

        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key IN (?, ?, ?)",
            (
                PREBUY_RANKER_CACHE_KEY,
                PREBUY_RANKER_WITH_PORTFOLIO_CACHE_KEY,
                PORTFOLIO_REVIEW_CACHE_KEY,
            ),
        )
        record_portfolio_snapshot(conn, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "prebuy": get_prebuy_summary(conn),
        "portfolio": get_portfolio_summary(conn),
    }


def get_prebuy_trade_impact(
    conn: sqlite3.Connection,
    symbol: str,
    amount: float,
    *,
    include_correlation: bool = True,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    trade_amt = max(0.0, float(amount or 0.0))
    portfolio = get_portfolio_summary(conn, include_extended=False)
    cur_cash = float(portfolio.get("cash") or 0.0)
    cur_total = float(portfolio.get("total_value") or 0.0)
    cur_eq = float(portfolio.get("equities_value") or 0.0)
    cur_beta = _to_float_opt(portfolio.get("weighted_beta"))

    row = conn.execute(
        "SELECT sector, beta_24m, yahoo_symbol FROM stocks WHERE UPPER(symbol) = ?",
        (sym,),
    ).fetchone()
    cand_sector = (str(row["sector"]).strip() if row and row["sector"] else "") or "Other"
    cand_beta = _to_float_opt(row["beta_24m"]) if row else None
    cand_yahoo = (str(row["yahoo_symbol"]).strip().upper() if row and row["yahoo_symbol"] else sym)

    holdings = list(portfolio.get("holdings") or [])
    cur_sec_val = 0.0
    same_sector_holdings: List[str] = []
    cur_pos_val = 0.0
    for h in holdings:
        h_sym = str(h["symbol"]).upper()
        mv = float(h.get("market_value") or 0.0)
        h_sec = (str(h.get("sector") or "").strip() or "Other")
        if h_sec == cand_sector:
            cur_sec_val += mv
            if h_sym != sym:
                same_sector_holdings.append(h_sym)
        if h_sym == sym:
            cur_pos_val = mv

    # Buying adds equities while deducting cash up to cur_cash (extra capital assumed new cash if exceeds)
    cash_used = min(cur_cash, trade_amt)
    proj_cash = round(cur_cash - cash_used, 2)
    proj_eq = cur_eq + trade_amt
    proj_total = proj_eq + proj_cash
    proj_cash_pct = round((proj_cash / proj_total) * 100.0, 2) if proj_total > 0 else 0.0
    cur_sec_wt = round((cur_sec_val / cur_total) * 100.0, 2) if cur_total > 0 else 0.0
    proj_sec_wt = round(((cur_sec_val + trade_amt) / proj_total) * 100.0, 2) if proj_total > 0 else 0.0
    proj_pos_wt = round(((cur_pos_val + trade_amt) / proj_total) * 100.0, 2) if proj_total > 0 else 0.0

    proj_beta = cur_beta
    if cur_beta is not None and proj_eq > 0:
        eff_cand_beta = cand_beta if cand_beta is not None else 1.0
        proj_beta = round(((cur_beta * cur_eq) + (eff_cand_beta * trade_amt)) / proj_eq, 2)
    elif cur_beta is None and cand_beta is not None and trade_amt > 0:
        proj_beta = round(cand_beta, 2)

    top_corr_sym: Optional[str] = None
    top_corr_val: Optional[float] = None
    if include_correlation and holdings:
        try:
            from .charts import fetch_chart_series

            top_h = sorted(holdings, key=lambda x: float(x.get("market_value") or 0.0), reverse=True)[:6]
            yahoo_rows = conn.execute(
                f"SELECT symbol, yahoo_symbol FROM stocks WHERE symbol IN ({','.join('?' for _ in top_h)})",
                [str(h["symbol"]).upper() for h in top_h],
            ).fetchall()
            ymap = {str(r["symbol"]).upper(): str(r["yahoo_symbol"] or r["symbol"]).upper() for r in yahoo_rows}
            targets = [(sym, cand_yahoo)] + [
                (str(h["symbol"]).upper(), ymap.get(str(h["symbol"]).upper(), str(h["symbol"]).upper()))
                for h in top_h
                if str(h["symbol"]).upper() != sym
            ]
            rets_by_sym: Dict[str, Dict[str, float]] = {}
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = {pool.submit(fetch_chart_series, ysym, "6M"): s for s, ysym in targets}
                for fut, s in futs.items():
                    try:
                        ch_res = fut.result()
                        candles = [
                            (str(c["time"])[:10], float(c["close"]))
                            for c in (ch_res.get("candles") or [])
                            if c.get("time") and c.get("close") is not None and float(c["close"]) > 0
                        ]
                        candles.sort(key=lambda x: x[0])
                        r_map: Dict[str, float] = {}
                        for i in range(1, len(candles)):
                            p_c = candles[i - 1][1]
                            if p_c > 0:
                                r_map[candles[i][0]] = (candles[i][1] - p_c) / p_c
                        rets_by_sym[s] = r_map
                    except Exception:
                        rets_by_sym[s] = {}
            cand_r = rets_by_sym.get(sym, {})
            for h_s, _ in targets[1:]:
                hr = rets_by_sym.get(h_s, {})
                common = sorted(set(cand_r.keys()) & set(hr.keys()))[-90:]
                corr = _pearson_corr([cand_r[d] for d in common], [hr[d] for d in common])
                if corr is not None and (top_corr_val is None or abs(corr) > abs(top_corr_val)):
                    top_corr_val = corr
                    top_corr_sym = h_s
        except Exception:
            pass

    warnings: List[str] = []
    if trade_amt > cur_cash and cur_cash > 0:
        warnings.append(f"Trade (${trade_amt:,.0f}) exceeds available cash (${cur_cash:,.0f}).")
    if proj_cash_pct < 5.0 and proj_total > 0:
        warnings.append(f"Cash reserve drops to {proj_cash_pct:.1f}% (<5% buffer).")
    if proj_sec_wt >= 25.0:
        warnings.append(f"{cand_sector} exposure rises to {proj_sec_wt:.1f}% (same sector: {', '.join(same_sector_holdings) or 'new'}).")
    if proj_pos_wt >= 15.0:
        warnings.append(f"Single-name weight in {sym} reaches {proj_pos_wt:.1f}%.")
    if top_corr_sym and top_corr_val is not None and top_corr_val >= 0.70:
        warnings.append(f"High 90d return correlation ({top_corr_val:.2f}) with existing {top_corr_sym}.")

    return {
        "symbol": sym,
        "sector": cand_sector,
        "trade_amount": round(trade_amt, 2),
        "current_portfolio_value": round(cur_total, 2),
        "current_cash": round(cur_cash, 2),
        "projected_cash": proj_cash,
        "projected_cash_pct": proj_cash_pct,
        "current_sector_weight_pct": cur_sec_wt,
        "projected_sector_weight_pct": proj_sec_wt,
        "projected_position_weight_pct": proj_pos_wt,
        "same_sector_holdings": same_sector_holdings,
        "current_beta": cur_beta,
        "projected_beta": proj_beta,
        "top_correlated_symbol": top_corr_sym,
        "top_correlation": top_corr_val,
        "warnings": warnings,
    }


def get_prebuy_scorecard(conn: sqlite3.Connection) -> Dict[str, Any]:
    hist_rows = conn.execute(
        """
        SELECT h.symbol, h.stage, h.staged_target_entry, h.exec_price, h.shares,
               h.deployed_amount, h.tranche_num, h.kept_in_prebuy, h.slippage_pct,
               h.promoted_at, s.price AS current_price
        FROM prebuy_promote_history h
        LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
        ORDER BY h.id DESC
        LIMIT 50
        """
    ).fetchall()

    seen_keys = set()
    outcomes: List[Dict[str, Any]] = []
    for r in hist_rows:
        sym = str(r["symbol"]).upper()
        promoted_at = str(r["promoted_at"] or "")
        seen_keys.add((sym, promoted_at[:16]))
        exec_px = float(r["exec_price"])
        cur_px = _to_float_opt(r["current_price"])
        ret_pct = (
            round(((cur_px - exec_px) / exec_px) * 100.0, 2)
            if (cur_px is not None and cur_px > 0 and exec_px > 0)
            else None
        )
        outcomes.append(
            {
                "symbol": sym,
                "stage": str(r["stage"] or "ready"),
                "staged_target_entry": _to_float_opt(r["staged_target_entry"]),
                "exec_price": round(exec_px, 4),
                "current_price": round(cur_px, 4) if cur_px is not None else None,
                "shares": float(r["shares"]),
                "deployed_amount": round(float(r["deployed_amount"]), 2),
                "tranche_num": int(r["tranche_num"] or 1),
                "kept_in_prebuy": bool(r["kept_in_prebuy"]),
                "slippage_pct": _to_float_opt(r["slippage_pct"]),
                "return_pct": ret_pct,
                "promoted_at": promoted_at,
            }
        )

    # Backfill legacy PROMOTE transactions from before prebuy_promote_history existed
    legacy_rows = conn.execute(
        """
        SELECT t.symbol, t.shares_delta, t.price, t.created_at, s.price AS current_price
        FROM portfolio_transactions t
        LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(t.symbol)
        WHERE UPPER(t.action) = 'PROMOTE' AND t.symbol IS NOT NULL AND t.price IS NOT NULL
        ORDER BY t.id DESC
        LIMIT 50
        """
    ).fetchall()
    for lr in legacy_rows:
        sym = str(lr["symbol"]).upper()
        created_at = str(lr["created_at"] or "")
        if (sym, created_at[:16]) in seen_keys:
            continue
        seen_keys.add((sym, created_at[:16]))
        exec_px = float(lr["price"])
        sh = float(lr["shares_delta"] or 0.0)
        cur_px = _to_float_opt(lr["current_price"])
        ret_pct = (
            round(((cur_px - exec_px) / exec_px) * 100.0, 2)
            if (cur_px is not None and cur_px > 0 and exec_px > 0)
            else None
        )
        outcomes.append(
            {
                "symbol": sym,
                "stage": "ready",
                "staged_target_entry": None,
                "exec_price": round(exec_px, 4),
                "current_price": round(cur_px, 4) if cur_px is not None else None,
                "shares": sh,
                "deployed_amount": round(sh * exec_px, 2),
                "tranche_num": 1,
                "kept_in_prebuy": False,
                "slippage_pct": None,
                "return_pct": ret_pct,
                "promoted_at": created_at,
            }
        )

    outcomes.sort(key=lambda o: o["promoted_at"], reverse=True)
    rets = [o["return_pct"] for o in outcomes if o["return_pct"] is not None]
    slips = [o["slippage_pct"] for o in outcomes if o["slippage_pct"] is not None]
    win_rate = round((sum(1 for r in rets if r > 0) / len(rets)) * 100.0, 1) if rets else None
    avg_ret = round(sum(rets) / len(rets), 2) if rets else None
    avg_slip = round(sum(slips) / len(slips), 2) if slips else None
    best_sym = None
    with_ret = [o for o in outcomes if o["return_pct"] is not None]
    if with_ret:
        best_sym = max(with_ret, key=lambda o: float(o["return_pct"]))["symbol"]

    return {
        "total_promotions": len(outcomes),
        "win_rate_pct": win_rate,
        "avg_return_pct": avg_ret,
        "avg_slippage_pct": avg_slip,
        "best_symbol": best_sym,
        "outcomes": outcomes[:25],
    }


def get_cached_prebuy_ranker(
    conn: sqlite3.Connection,
    include_portfolio: bool = False,
) -> Optional[Dict[str, Any]]:
    return _get_cached_ai(conn, _ranker_cache_key(include_portfolio))


def generate_prebuy_ranker(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
    include_portfolio: bool = False,
) -> Dict[str, Any]:
    cache_key = _ranker_cache_key(include_portfolio)
    prev_cache_key = _ranker_prev_cache_key(include_portfolio)
    if not force_refresh:
        cached = _get_cached_ai(conn, cache_key)
        if cached:
            return cached

    try:
        prebuy = get_prebuy_summary(conn, include_extended=True)
    except Exception:
        prebuy = get_prebuy_summary(conn, include_extended=False)

    if include_portfolio:
        try:
            portfolio = get_portfolio_summary(conn, include_extended=True)
        except Exception:
            portfolio = get_portfolio_summary(conn)
    else:
        portfolio = get_portfolio_summary(conn)

    if not prebuy["items"] and not (include_portfolio and portfolio["holdings"]):
        raise ValueError(
            "Add at least one stock to your Pre-Buy Pad or Portfolio before running the AI Ranker."
        )

    api_key = "" if local_only else _require_gemini_key(conn)

    # Snapshot prior run (from active cache or preserved :prev baseline) for intraday shift deltas
    active_cached = _get_cached_ai(conn, cache_key)
    prev_payload = active_cached or _get_cached_ai(conn, prev_cache_key)
    prev_by_sym: Dict[str, Dict[str, Any]] = {}
    prev_generated_at: Optional[str] = None
    if isinstance(prev_payload, dict):
        prev_generated_at = prev_payload.get("generated_at")
        for p in prev_payload.get("ranked_picks") or []:
            if isinstance(p, dict) and p.get("symbol"):
                prev_by_sym[str(p["symbol"]).strip().upper()] = p

    sector_weights: Dict[str, float] = {}
    holding_by_sym: Dict[str, Dict[str, Any]] = {}
    for h in portfolio["holdings"]:
        sym_h = str(h["symbol"]).upper()
        holding_by_sym[sym_h] = h
        sec = h.get("sector") or "Other / ETF"
        sector_weights[sec] = round(sector_weights.get(sec, 0.0) + h["weight_pct"], 2)

    sentiment_ctx: Dict[str, Any] = {}
    opening_tape_ctx: Dict[str, Any] = {}
    ov: Dict[str, Any] = {}
    try:
        ov = get_markets_overview(force_refresh=False) or {}
        s = ov.get("sentiment") or {}
        sentiment_ctx = {"score": s.get("score"), "label": s.get("sentiment")}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov)
    except Exception:
        ov = {}

    tactical_ctx: Optional[Dict[str, Any]] = None
    try:
        ov_b, frames_b = get_cached_markets_state()
        outlook_b = compute_tactical_horizon(conn, frames=frames_b, overview=ov_b or ov or None)
        if outlook_b:
            raw_tac_score = outlook_b.get("composite_score")
            tactical_ctx = {
                "composite_score": int(round(float(raw_tac_score))) if raw_tac_score is not None else None,
                "regime": outlook_b.get("regime"),
                "horizon_bias": outlook_b.get("horizon_bias"),
                "probability_up_pct": outlook_b.get("probability_up_pct"),
                "tranche_label": outlook_b.get("tranche_label"),
                "action_posture": outlook_b.get("action_posture"),
            }
    except Exception:
        tactical_ctx = None

    desk_brief_ctx: Optional[Dict[str, Any]] = None
    try:
        from .ai import get_cached_morning_brief

        brief = get_cached_morning_brief(conn)
        if brief:
            updates = brief.get("updates") or []
            latest_upd = updates[-1] if updates else None
            desk_brief_ctx = {
                "current_regime": brief.get("current_regime") or brief.get("regime"),
                "current_headline": brief.get("current_headline") or brief.get("headline"),
                "session_label": (latest_upd or {}).get("session_label") or brief.get("session_label"),
                "last_updated_at": brief.get("last_updated_at") or brief.get("generated_at"),
                "portfolio_pulse": brief.get("portfolio_pulse"),
                "latest_what_changed": (latest_upd or {}).get("what_changed") or [],
                "action_calls": (latest_upd or {}).get("action_calls") or brief.get("action_calls") or [],
            }
    except Exception:
        desk_brief_ctx = None

    macro_horizon_ctx: Optional[Dict[str, Any]] = None
    try:
        from .macro_engine import get_cached_macro_horizon

        mh = get_cached_macro_horizon(conn)
        if mh:
            posture_mh = mh.get("action_posture") or {}
            macro_horizon_ctx = {
                "quadrant": mh.get("quadrant"),
                "regime_label": mh.get("regime_label"),
                "composite_score": mh.get("composite_score"),
                "drift_label": mh.get("drift_label"),
                "pillar_scores": {p["key"]: p["score"] for p in (mh.get("pillars") or [])},
                "divergences": [d.get("title") for d in (mh.get("divergences") or [])],
                "favored_sectors": posture_mh.get("favored_sectors") or [],
                "headwind_sectors": posture_mh.get("headwind_sectors") or [],
                "entry_rule": posture_mh.get("entry_rule"),
                "exit_rule": posture_mh.get("exit_rule"),
            }
    except Exception:
        macro_horizon_ctx = None

    memo_map = get_cached_memo_ratings(conn)
    prebuy_syms = {str(it["symbol"]).upper() for it in prebuy["items"]}

    staged_ctx: List[Dict[str, Any]] = []
    for it in prebuy["items"]:
        sym_pb = str(it["symbol"]).upper()
        held_h = holding_by_sym.get(sym_pb)
        entry_ctx: Dict[str, Any] = {
            "symbol": sym_pb,
            "name": it["name"],
            "sector": it["sector"],
            "candidate_source": "both" if held_h else "prebuy",
            "stage": it["stage"],
            "sleeve": it.get("sleeve") or "core",
            "meets_buy_hurdle": it.get("meets_buy_hurdle"),
            "hurdle_note": it.get("hurdle_note"),
            "price": it["price"],
            "target_entry": it["target_entry"],
            "pct_to_entry": it["pct_to_entry"],
            "in_buy_zone": it["in_buy_zone"],
            "ext_session": it.get("ext_session"),
            "ext_price": it.get("ext_price"),
            "ext_chg_pct_pts": (
                round(float(it["ext_change_pct"]) * 100.0, 2)
                if it.get("ext_change_pct") is not None
                else None
            ),
            "ext_in_buy_zone": it.get("ext_in_buy_zone"),
            "ext_pct_to_entry": it.get("ext_pct_to_entry"),
            "stop_loss": it["stop_loss"],
            "price_target": it["price_target"],
            "reward_risk": it["reward_risk"],
            "planned_amount": it["planned_amount"],
            "composite_score": it["composite_score"],
            "signal_tier": it["signal_tier"],
            "rsi_14": it["rsi_14"],
            "pe_fwd": it["pe_fwd"],
            "peg_fwd": it["peg_fwd"],
            "earnings_days": it["earnings_days"],
            "earnings_soon": it["earnings_soon"],
            "in_portfolio": it["in_portfolio"],
            "model_bear_target": it.get("model_bear_target"),
            "model_base_target": it.get("model_base_target"),
            "model_upside_pct": it.get("model_upside_pct"),
            "model_asymmetry_rr": it.get("model_asymmetry_rr"),
            "cycle_risk_level": it.get("cycle_risk_level"),
            "durability_score": it.get("durability_score"),
            "notes": it["notes"],
        }
        if held_h:
            entry_ctx["current_weight_pct"] = held_h.get("weight_pct")
            entry_ctx["target_weight_pct"] = held_h.get("target_weight_pct")
            entry_ctx["avg_cost"] = held_h.get("avg_cost")
            entry_ctx["total_pnl_pct"] = (
                round(float(held_h["total_pnl_pct"]) * 100.0, 2)
                if held_h.get("total_pnl_pct") is not None
                else None
            )
        if m := memo_map.get(sym_pb):
            entry_ctx["cached_ai_memo"] = {
                "verdict": m["ai_verdict"],
                "conviction": m["ai_conviction"],
                "executive_summary": m["executive_summary"],
                "bull_case": m["bull_case"][:2],
                "bear_case": m["bear_case"][:2],
            }
        staged_ctx.append(entry_ctx)

    if include_portfolio:
        for h in portfolio["holdings"]:
            sym_h = str(h["symbol"]).upper()
            if sym_h in prebuy_syms:
                continue
            earnings_days = _days_until_date(h.get("next_earnings_date"))
            earnings_soon = bool(earnings_days is not None and 0 <= earnings_days <= 7)
            held_ctx: Dict[str, Any] = {
                "symbol": sym_h,
                "name": h.get("name"),
                "sector": h.get("sector"),
                "candidate_source": "portfolio",
                "stage": "portfolio_holding",
                "sleeve": h.get("sleeve") or "core",
                "in_portfolio": True,
                "current_weight_pct": h.get("weight_pct"),
                "target_weight_pct": h.get("target_weight_pct"),
                "weight_drift_pct": h.get("weight_drift_pct"),
                "avg_cost": h.get("avg_cost"),
                "market_value": h.get("market_value"),
                "total_pnl_pct": (
                    round(float(h["total_pnl_pct"]) * 100.0, 2)
                    if h.get("total_pnl_pct") is not None
                    else None
                ),
                "price": h.get("price"),
                "target_entry": None,
                "pct_to_entry": None,
                "in_buy_zone": False,
                "ext_session": h.get("ext_session"),
                "ext_price": h.get("ext_price"),
                "ext_chg_pct_pts": (
                    round(float(h["ext_change_pct"]) * 100.0, 2)
                    if h.get("ext_change_pct") is not None
                    else None
                ),
                "ext_in_buy_zone": False,
                "ext_pct_to_entry": None,
                "stop_loss": h.get("stop_loss"),
                "price_target": h.get("price_target"),
                "reward_risk": None,
                "planned_amount": None,
                "composite_score": h.get("composite_score"),
                "signal_tier": h.get("signal_tier"),
                "rsi_14": h.get("rsi_14"),
                "earnings_days": earnings_days,
                "earnings_soon": earnings_soon,
                "knife_status": h.get("knife_status"),
                "bargain_score": h.get("bargain_score"),
                "model_bear_target": h.get("model_bear_target"),
                "model_base_target": h.get("model_base_target"),
                "model_upside_pct": h.get("model_upside_pct"),
                "model_asymmetry_rr": h.get("model_asymmetry_rr"),
                "cycle_risk_level": h.get("cycle_risk_level"),
                "durability_score": h.get("durability_score"),
                "notes": h.get("notes") or "",
            }
            if m := memo_map.get(sym_h):
                held_ctx["cached_ai_memo"] = {
                    "verdict": m["ai_verdict"],
                    "conviction": m["ai_conviction"],
                    "executive_summary": m["executive_summary"],
                    "bull_case": m["bull_case"][:2],
                    "bear_case": m["bear_case"][:2],
                }
            staged_ctx.append(held_ctx)

    portfolio_ctx = {
        "cash": portfolio["cash"],
        "permanent_cash_buffer_usd": portfolio.get("permanent_cash_buffer_usd", 0.0),
        "cash_buffer_flexible": portfolio.get("cash_buffer_flexible", True),
        "deployable_cash_usd": portfolio.get("deployable_cash_usd", portfolio["cash"]),
        "holdings_count": len(portfolio["holdings"]),
        "max_holdings": portfolio.get("max_holdings", 19),
        "holdings_cap_status": portfolio.get("holdings_cap_status", "ok"),
        "max_core_weight_pct": portfolio.get("max_core_weight_pct", 15.0),
        "max_swing_weight_pct": portfolio.get("max_swing_weight_pct", 6.0),
        "min_position_weight_pct": portfolio.get("min_position_weight_pct", 2.0),
        "sub_floor_positions": portfolio.get("sub_floor_positions", []),
        "max_sector_weight_pct": portfolio.get("max_sector_weight_pct", 35.0),
        "sector_cap_breaches": portfolio.get("sector_cap_breaches", []),
        "equities_value": portfolio["equities_value"],
        "total_value": portfolio["total_value"],
        "weighted_score": portfolio["weighted_score"],
        "weighted_beta": portfolio["weighted_beta"],
        "target_beta_band": [
            portfolio.get("target_beta_min", 0.85),
            portfolio.get("target_beta_max", 1.15),
        ],
        "sector_weights_pct": sector_weights,
        "holdings": [
            {
                "symbol": h["symbol"],
                "sector": h["sector"],
                "sleeve": h.get("sleeve") or "core",
                "weight_pct": h["weight_pct"],
                "composite_score": h["composite_score"],
            }
            for h in portfolio["holdings"]
        ],
    }

    investor_block = format_investor_profile_prompt_block(conn, cash=portfolio.get("cash"))
    investor_ctx = format_investor_profile_for_ai(conn, cash=portfolio.get("cash"))

    portfolio_scope_note = (
        "This is a COMPREHENSIVE opportunity-cost ranking: prebuy_candidates includes BOTH staged Pre-Buy ideas (candidate_source: 'prebuy' or 'both') AND current portfolio holdings (candidate_source: 'portfolio'). "
        "Compare adding to high-conviction existing holdings vs. initiating new staged positions. "
        "Use action 'Add to Position' when an existing holding offers attractive risk-reward to scale up. "
        "Respect single-name concentration (current_weight_pct vs target_weight_pct): avoid adding to full or overweight positions (use 'Wait for Pullback' or 'Hold Off / Risk' with suggested_allocation 0 or null and note the weight in risk_flag).\n"
        if include_portfolio
        else ""
    )

    prompt = (
        "You are an institutional equity portfolio manager ranking a trader's Pre-Buy Watch Queue.\n"
        "Compare the staged Pre-Buy candidates against the trader's current portfolio holdings, sector concentration, deployable cash (respecting the permanent safety cash buffer), valuations, cycle-adjusted Model Price Targets (model_upside_pct, model_asymmetry_rr, cycle_risk_level, durability_score), buy-hurdle compliance (meets_buy_hurdle), holding sleeves (core vs swing vs turnaround), technical setup, buy-zone status, reward-to-risk, upcoming earnings risk, any cached_ai_memo deep-dive verdicts, the 23x5 opening_tape regime, live extended-hours triggers (ext_in_buy_zone / ext_pct_to_entry), today's desk_brief regime/intraday shifts, and the 2-5D tactical_outlook. "
        "Respect the Opportunistic Barbell Cash Reserve (size suggested_allocation primarily from deployable_cash_usd; only dip into the soft target reserve for rare generational dislocations when cash_buffer_flexible is true). "
        "Enforce the Position Count Cap (max_holdings): when holdings_count is within 2 slots of max_holdings (or at/over cap), any unowned new ticker must include an explicit One-In / One-Out displacement note naming which weaker holding to trim or exit. "
        "Never recommend or rank any candidate violating Hard No-Fly Exclusions (mark such tickers 'Hold Off / Risk' and note the exclusion in risk_flag). "
        "Align action selection, tranche sizing, and cash_plan pacing with today's desk_brief (if present) and tactical_outlook (tranche_label / action_posture): scale down starters or use 'Wait for Pullback' when Desk Brief is Risk-Off or Tactical Outlook warns of Bearish Drift. "
        "Respect sector_cap_breaches and do NOT mark stocks with meets_buy_hurdle == false as 'Buy Now' unless explicitly justified as a strategic core override. "
        "Factor opening_tape (e.g., Risk-Off Open / Soft Open vs Risk-On Open) and any ext_in_buy_zone triggers into action selection and cash_plan pacing (such as staging tranches into opening volatility rather than deploying 100% at the bell or chasing gap-ups).\n"
        f"{portfolio_scope_note}\n"
        f"{investor_block}\n\n"
        f"Context:\n{json.dumps({'prebuy_candidates': staged_ctx, 'total_planned_amount': prebuy['total_planned_amount'], 'extended_in_buy_zone_count': prebuy.get('extended_in_buy_zone_count', 0), 'include_portfolio': include_portfolio, 'portfolio': portfolio_ctx, 'investor_playbook': investor_ctx, 'market_sentiment': sentiment_ctx, 'opening_tape': opening_tape_ctx, 'tactical_outlook': tactical_ctx, 'desk_brief': desk_brief_ctx, 'macro_horizon': macro_horizon_ctx}, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence actionable takeaway summarizing top priority buy(s)\n'
        '- "summary": 2-3 sentences evaluating queue quality, buy-zone readiness, sector overlap vs existing holdings, and cash pacing\n'
        '- "ranked_picks": array ordering ALL prebuy_candidates from best immediate buy (rank 1) to lowest priority, each item an object:\n'
        '  {"rank": 1, "symbol": "TICKER", "action": "Buy Now" | "Add to Position" | "Starter Position" | "Wait for Pullback" | "Hold Off / Risk", "suggested_allocation": number or null (USD dollar allocation fitting cash), "rationale": "1-2 sentences citing score, entry distance, R:R, weight, or sector fit", "risk_flag": "short warning e.g. Earnings in 3d or Already 8.5% weight, or empty string"}\n'
        '- "portfolio_fit_notes": array of 2-4 crisp bullet strings on how these buys reshape sector weights, beta, or cash buffer\n'
        '- "cash_plan": 1-2 sentences recommending capital deployment pacing given portfolio_cash vs total_planned_amount\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(
            conn, prompt, temperature=0.25, timeout=120 if include_portfolio else 90
        )
    else:
        parsed = call_gemini_json(
            api_key,
            prompt,
            temperature=0.25,
            timeout=150,
            thinking_level="MEDIUM",
        )
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    valid_syms = {str(c["symbol"]).upper() for c in staged_ctx}
    raw_picks = parsed.get("ranked_picks") if isinstance(parsed.get("ranked_picks"), list) else []
    ranked_picks: List[Dict[str, Any]] = []
    seen_syms = set()
    for idx, entry in enumerate(raw_picks, start=1):
        if not isinstance(entry, dict):
            continue
        sym = str(entry.get("symbol") or "").strip().upper()
        if not sym or sym not in valid_syms or sym in seen_syms:
            continue
        seen_syms.add(sym)
        action = str(entry.get("action") or "Buy Now").strip()
        if action not in VALID_RANKER_ACTIONS:
            action = "Starter Position"
        try:
            rank_num = int(entry.get("rank") or idx)
        except (TypeError, ValueError):
            rank_num = idx
        alloc = _to_float_opt(entry.get("suggested_allocation"))
        if alloc is not None and alloc < 0:
            alloc = 0.0
        in_pb = sym in prebuy_syms
        in_pf = sym in holding_by_sym
        held_row = holding_by_sym.get(sym)
        ranked_picks.append(
            {
                "rank": rank_num,
                "symbol": sym,
                "action": action,
                "suggested_allocation": round(alloc, 2) if alloc is not None else None,
                "rationale": str(entry.get("rationale") or "").strip(),
                "risk_flag": str(entry.get("risk_flag") or "").strip(),
                "source": "both" if (in_pb and in_pf) else ("portfolio" if in_pf else "prebuy"),
                "in_portfolio": in_pf,
                "in_prebuy": in_pb,
                "current_weight_pct": held_row.get("weight_pct") if held_row else None,
            }
        )

    ranked_picks.sort(key=lambda x: x["rank"])
    has_prev = len(prev_by_sym) > 0
    for i, item in enumerate(ranked_picks, start=1):
        item["rank"] = i
        if has_prev:
            prev_entry = prev_by_sym.get(item["symbol"])
            if prev_entry:
                try:
                    prev_rank = int(prev_entry.get("rank") or 0) or None
                except (TypeError, ValueError):
                    prev_rank = None
                prev_action = str(prev_entry.get("action") or "").strip() or None
                item["prev_rank"] = prev_rank
                item["prev_action"] = prev_action
                item["rank_delta"] = (prev_rank - i) if prev_rank is not None else None
                item["action_changed"] = bool(prev_action and prev_action != item["action"])
                item["is_new_pick"] = False
            else:
                item["prev_rank"] = None
                item["prev_action"] = None
                item["rank_delta"] = None
                item["action_changed"] = False
                item["is_new_pick"] = True

    if active_cached:
        _save_cached_ai(
            conn,
            prev_cache_key,
            active_cached,
            str(active_cached.get("model_used") or ""),
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "headline": str(parsed.get("headline") or "Pre-Buy Deployment Plan").strip(),
        "summary": str(parsed.get("summary") or "").strip(),
        "ranked_picks": ranked_picks,
        "portfolio_fit_notes": _str_list(parsed.get("portfolio_fit_notes"), 4),
        "cash_plan": str(parsed.get("cash_plan") or "").strip(),
        "model_used": actual_model,
        "generated_at": now_iso,
        "include_portfolio": bool(include_portfolio),
        "previous_generated_at": prev_generated_at,
        "brief_regime": (desk_brief_ctx or {}).get("current_regime"),
        "tactical_regime": (tactical_ctx or {}).get("regime"),
        "tactical_score": (tactical_ctx or {}).get("composite_score"),
    }
    _save_cached_ai(conn, cache_key, result, actual_model)
    try:
        from .signal_backtest import record_signal_call

        for pick in ranked_picks[:3]:
            if not isinstance(pick, dict) or not pick.get("symbol"):
                continue
            record_signal_call(
                conn,
                source="ai_ranker",
                symbol=str(pick["symbol"]),
                action=str(pick.get("action") or "Buy"),
                conviction="High" if int(pick.get("rank") or 9) <= 2 else "Medium",
                lens="balanced",
                entry_price=pick.get("entry_target") or pick.get("current_price"),
                stop_loss=pick.get("stop_loss"),
                target_price=pick.get("model_base_target"),
                rationale=str(pick.get("reason") or pick.get("rationale") or "")[:240],
            )
    except Exception:
        pass
    return result
