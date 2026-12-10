from datetime import date, datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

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
from .markets import get_markets_overview, summarize_opening_tape_for_ai
from .portfolio import (
    PORTFOLIO_REVIEW_CACHE_KEY,
    _ensure_stock_row,
    _log_tx,
    get_portfolio_summary,
    record_portfolio_snapshot,
    upsert_holding,
)
from .schema import (
    compute_live_model_metrics,
    get_cached_memo_ratings,
    get_score_deltas_7d,
    get_settings,
    save_settings,
)

VALID_PREBUY_STAGES = {"ready", "pullback", "researching"}
PREBUY_RANKER_CACHE_KEY = "prebuy_ai_ranker"
STAGE_PRIORITY = {"ready": 0, "pullback": 1, "researching": 2}
VALID_RANKER_ACTIONS = {
    "Buy Now",
    "Starter Position",
    "Wait for Pullback",
    "Hold Off / Risk",
}


def _invalidate_prebuy_ranker(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM ai_cache WHERE cache_key = ?", (PREBUY_RANKER_CACHE_KEY,))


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

    rows = conn.execute(
        """
        SELECT p.symbol, p.stage, p.target_entry, p.stop_loss, p.price_target,
               p.planned_amount, p.notes, p.added_at, p.updated_at,
               s.name, s.sector, s.price, s.change, s.change_pct,
               s.composite_score, s.signal_tier, s.rsi_14,
               s.pe_fwd, s.peg_fwd, s.yield_fwd, s.beta_24m, s.next_earnings_date,
               s.model_bear_target, s.model_base_target, s.model_bull_target,
               s.model_asymmetry_rr, s.cycle_risk_level, s.durability_score, s.model_updated_at
        FROM prebuy_items p
        LEFT JOIN stocks s ON s.symbol = p.symbol
        ORDER BY p.symbol ASC
        """
    ).fetchall()

    deltas = get_score_deltas_7d(conn)
    memo_map = get_cached_memo_ratings(conn)

    items: List[Dict[str, Any]] = []
    ready_count = 0
    pullback_count = 0
    researching_count = 0
    in_buy_zone_count = 0
    earnings_warning_count = 0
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

        live_up, live_rr = compute_live_model_metrics(
            price, r["model_bear_target"], r["model_base_target"]
        )
        stored_rr = _to_float_opt(r["model_asymmetry_rr"])

        items.append(
            {
                "symbol": sym,
                "name": r["name"],
                "sector": r["sector"],
                "stage": stage,
                "target_entry": target_entry,
                "stop_loss": stop_loss,
                "price_target": price_target,
                "planned_amount": planned_amount,
                "notes": r["notes"] or "",
                "price": round(price, 4) if price is not None else None,
                "change": _to_float_opt(r["change"]),
                "change_pct": _to_float_opt(r["change_pct"]),
                "composite_score": _to_float_opt(r["composite_score"]),
                "signal_tier": r["signal_tier"],
                "score_delta_7d": deltas.get(sym),
                "rsi_14": _to_float_opt(r["rsi_14"]),
                "pe_fwd": _to_float_opt(r["pe_fwd"]),
                "peg_fwd": _to_float_opt(r["peg_fwd"]),
                "yield_fwd": _to_float_opt(r["yield_fwd"]),
                "beta_24m": _to_float_opt(r["beta_24m"]),
                "next_earnings_date": r["next_earnings_date"],
                "in_portfolio": sym in owned_syms,
                "pct_to_entry": pct_to_entry,
                "in_buy_zone": in_buy_zone,
                "reward_risk": reward_risk,
                "est_shares": est_shares,
                "earnings_days": earnings_days,
                "earnings_soon": earnings_soon,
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
                "market_state": None,
                "ext_session": None,
                "ext_price": None,
                "ext_change": None,
                "ext_change_pct": None,
                "ext_in_buy_zone": False,
                "ext_pct_to_entry": None,
                "added_at": r["added_at"],
                "updated_at": r["updated_at"],
            }
        )

    extended_session: Optional[str] = None
    extended_in_buy_zone_count = 0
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
                    it["ext_pct_to_entry"] = round(((ext_val - te_f) / te_f) * 100.0, 2)
                    in_ext_bz = ext_val <= te_f
                    it["ext_in_buy_zone"] = in_ext_bz
                    if in_ext_bz:
                        extended_in_buy_zone_count += 1
                session_counts[ext_sess] = session_counts.get(ext_sess, 0) + 1
                if q.get("updated_at"):
                    ext_ts_list.append(str(q["updated_at"]))
        if session_counts:
            extended_session = max(session_counts.items(), key=lambda kv: kv[1])[0]
            extended_updated_at = max(ext_ts_list) if ext_ts_list else None

    items.sort(
        key=lambda x: (
            0 if (x["in_buy_zone"] or x.get("ext_in_buy_zone")) else 1,
            STAGE_PRIORITY.get(x["stage"], 9),
            -(x["composite_score"] if x["composite_score"] is not None else -1.0),
            x["symbol"],
        )
    )

    total_planned_rounded = round(total_planned_amount, 2)
    return {
        "items": items,
        "total_count": len(items),
        "ready_count": ready_count,
        "pullback_count": pullback_count,
        "researching_count": researching_count,
        "in_buy_zone_count": in_buy_zone_count,
        "earnings_warning_count": earnings_warning_count,
        "portfolio_cash": round(cash, 2),
        "total_planned_amount": total_planned_rounded,
        "cash_remaining_after_plan": round(cash - total_planned_rounded, 2),
        "extended_session": extended_session,
        "extended_in_buy_zone_count": extended_in_buy_zone_count,
        "extended_updated_at": extended_updated_at,
    }


def upsert_prebuy_item(
    conn: sqlite3.Connection,
    symbol: str,
    stage: str = "ready",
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

    t_entry = _validate_non_negative_opt(target_entry, "Target entry")
    s_loss = _validate_non_negative_opt(stop_loss, "Stop loss")
    p_target = _validate_non_negative_opt(price_target, "Price target")
    p_amt = _validate_non_negative_opt(planned_amount, "Planned amount")

    _ensure_stock_row(conn, sym)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO prebuy_items (
            symbol, stage, target_entry, stop_loss, price_target, planned_amount, notes, added_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            stage = excluded.stage,
            target_entry = excluded.target_entry,
            stop_loss = excluded.stop_loss,
            price_target = excluded.price_target,
            planned_amount = excluded.planned_amount,
            notes = excluded.notes,
            updated_at = excluded.updated_at
        """,
        (sym, norm_stage, t_entry, s_loss, p_target, p_amt, (notes or "").strip(), now_iso, now_iso),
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
    if "target_entry" in fields:
        updates["target_entry"] = _validate_non_negative_opt(fields["target_entry"], "Target entry")
    if "stop_loss" in fields:
        updates["stop_loss"] = _validate_non_negative_opt(fields["stop_loss"], "Stop loss")
    if "price_target" in fields:
        updates["price_target"] = _validate_non_negative_opt(fields["price_target"], "Price target")
    if "planned_amount" in fields:
        updates["planned_amount"] = _validate_non_negative_opt(fields["planned_amount"], "Planned amount")
    if "notes" in fields and fields["notes"] is not None:
        updates["notes"] = str(fields["notes"]).strip()

    updates["updated_at"] = datetime.now(timezone.utc).isoformat()

    assignments = ", ".join(f"{k} = ?" for k in updates.keys())
    params = list(updates.values()) + [sym]
    conn.execute(f"UPDATE prebuy_items SET {assignments} WHERE symbol = ?", params)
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
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")
    s_loss = _validate_non_negative_opt(stop_loss, "Stop loss")
    p_target = _validate_non_negative_opt(price_target, "Price target")

    prebuy_row = conn.execute(
        "SELECT notes, stop_loss, price_target FROM prebuy_items WHERE symbol = ?",
        (sym,),
    ).fetchone()
    if not prebuy_row:
        raise ValueError(f"{sym} is not staged in the Pre-Buy Pad.")
    prebuy_notes = str(prebuy_row["notes"] or "").strip()
    chosen_notes = (notes or "").strip() or prebuy_notes
    prebuy_stop = _to_float_opt(prebuy_row["stop_loss"])
    prebuy_target = _to_float_opt(prebuy_row["price_target"])

    existing_holding = conn.execute(
        "SELECT shares, avg_cost, stop_loss, price_target, notes FROM portfolio_holdings WHERE symbol = ?",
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
                log_tx=False,
            )

        cash_delta = 0.0
        if deduct_cash:
            settings = get_settings(conn)
            try:
                cur_cash = max(0.0, float(settings.get("portfolio_cash") or 0.0))
            except Exception:
                cur_cash = 0.0
            cash_delta = round(-float(shares) * float(avg_cost), 2)
            new_cash = round(max(0.0, cur_cash + cash_delta), 2)
            save_settings(conn, {"portfolio_cash": new_cash}, commit=False)

        _log_tx(
            conn,
            sym,
            "PROMOTE",
            float(shares),
            float(avg_cost),
            cash_delta,
            notes=chosen_notes or "Promoted from Pre-Buy Pad",
        )
        conn.execute("DELETE FROM prebuy_items WHERE symbol = ?", (sym,))
        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key IN (?, ?)",
            (PREBUY_RANKER_CACHE_KEY, PORTFOLIO_REVIEW_CACHE_KEY),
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


def get_cached_prebuy_ranker(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    return _get_cached_ai(conn, PREBUY_RANKER_CACHE_KEY)


def generate_prebuy_ranker(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = _get_cached_ai(conn, PREBUY_RANKER_CACHE_KEY)
        if cached:
            return cached

    try:
        prebuy = get_prebuy_summary(conn, include_extended=True)
    except Exception:
        prebuy = get_prebuy_summary(conn, include_extended=False)
    if not prebuy["items"]:
        raise ValueError("Add at least one stock to your Pre-Buy Pad before running the AI Ranker.")

    api_key = "" if local_only else _require_gemini_key(conn)
    portfolio = get_portfolio_summary(conn)

    sector_weights: Dict[str, float] = {}
    for h in portfolio["holdings"]:
        sec = h.get("sector") or "Other / ETF"
        sector_weights[sec] = round(sector_weights.get(sec, 0.0) + h["weight_pct"], 2)

    sentiment_ctx: Dict[str, Any] = {}
    opening_tape_ctx: Dict[str, Any] = {}
    try:
        ov = get_markets_overview(force_refresh=False)
        s = ov.get("sentiment") or {}
        sentiment_ctx = {"score": s.get("score"), "label": s.get("sentiment")}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov)
    except Exception:
        pass

    memo_map = get_cached_memo_ratings(conn)
    staged_ctx = [
        {
            "symbol": it["symbol"],
            "name": it["name"],
            "sector": it["sector"],
            "stage": it["stage"],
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
            **(
                {
                    "cached_ai_memo": {
                        "verdict": m["ai_verdict"],
                        "conviction": m["ai_conviction"],
                        "executive_summary": m["executive_summary"],
                        "bull_case": m["bull_case"][:2],
                        "bear_case": m["bear_case"][:2],
                    }
                }
                if (m := memo_map.get(it["symbol"]))
                else {}
            ),
        }
        for it in prebuy["items"]
    ]

    portfolio_ctx = {
        "cash": portfolio["cash"],
        "equities_value": portfolio["equities_value"],
        "total_value": portfolio["total_value"],
        "weighted_score": portfolio["weighted_score"],
        "weighted_beta": portfolio["weighted_beta"],
        "sector_weights_pct": sector_weights,
        "holdings": [
            {
                "symbol": h["symbol"],
                "sector": h["sector"],
                "weight_pct": h["weight_pct"],
                "composite_score": h["composite_score"],
            }
            for h in portfolio["holdings"]
        ],
    }

    prompt = (
        "You are an institutional equity portfolio manager ranking a trader's Pre-Buy Watch Queue.\n"
        "Compare the staged Pre-Buy candidates against the trader's current portfolio holdings, sector concentration, available cash, valuations, cycle-adjusted Model Price Targets (model_upside_pct, model_asymmetry_rr, cycle_risk_level, durability_score), technical setup, buy-zone status, reward-to-risk, upcoming earnings risk, any cached_ai_memo deep-dive verdicts, the 23x5 opening_tape regime, and live extended-hours triggers (ext_in_buy_zone / ext_pct_to_entry). "
        "Favor high-asymmetry positive-upside setups with manageable cycle risk. Factor opening_tape (e.g., Risk-Off Open / Soft Open vs Risk-On Open) and any ext_in_buy_zone triggers into action selection and cash_plan pacing (such as staging tranches into opening volatility rather than deploying 100% at the bell or chasing gap-ups).\n\n"
        f"Context:\n{json.dumps({'prebuy_candidates': staged_ctx, 'total_planned_amount': prebuy['total_planned_amount'], 'extended_in_buy_zone_count': prebuy.get('extended_in_buy_zone_count', 0), 'portfolio': portfolio_ctx, 'market_sentiment': sentiment_ctx, 'opening_tape': opening_tape_ctx}, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence actionable takeaway summarizing top priority buy(s)\n'
        '- "summary": 2-3 sentences evaluating queue quality, buy-zone readiness, sector overlap vs existing holdings, and cash pacing\n'
        '- "ranked_picks": array ordering ALL prebuy_candidates from best immediate buy (rank 1) to lowest priority, each item an object:\n'
        '  {"rank": 1, "symbol": "TICKER", "action": "Buy Now" | "Starter Position" | "Wait for Pullback" | "Hold Off / Risk", "suggested_allocation": number or null (USD dollar allocation fitting cash), "rationale": "1-2 sentences citing score, entry distance, R:R, or sector fit", "risk_flag": "short warning e.g. Earnings in 3d or Tech overlap, or empty string"}\n'
        '- "portfolio_fit_notes": array of 2-4 crisp bullet strings on how these buys reshape sector weights, beta, or cash buffer\n'
        '- "cash_plan": 1-2 sentences recommending capital deployment pacing given portfolio_cash vs total_planned_amount\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=90)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    valid_syms = {it["symbol"] for it in prebuy["items"]}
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
        ranked_picks.append(
            {
                "rank": rank_num,
                "symbol": sym,
                "action": action,
                "suggested_allocation": round(alloc, 2) if alloc is not None else None,
                "rationale": str(entry.get("rationale") or "").strip(),
                "risk_flag": str(entry.get("risk_flag") or "").strip(),
            }
        )

    ranked_picks.sort(key=lambda x: x["rank"])
    for i, item in enumerate(ranked_picks, start=1):
        item["rank"] = i

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "headline": str(parsed.get("headline") or "Pre-Buy Deployment Plan").strip(),
        "summary": str(parsed.get("summary") or "").strip(),
        "ranked_picks": ranked_picks,
        "portfolio_fit_notes": _str_list(parsed.get("portfolio_fit_notes"), 4),
        "cash_plan": str(parsed.get("cash_plan") or "").strip(),
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, PREBUY_RANKER_CACHE_KEY, result, actual_model)
    return result
