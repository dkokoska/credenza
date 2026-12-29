from datetime import datetime, timezone
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

from .playbook import (
    get_investor_profile,
    match_no_fly_exclusions,
    normalize_sleeve,
)
from .schema import compute_live_model_metrics


def _pf():
    mod = sys.modules.get("app.apps.stocks.portfolio")
    if mod is None:
        from . import portfolio as mod  # type: ignore[no-redef]
    return mod


def _rank_swap_candidates(
    summary: Dict[str, Any],
    profile: Dict[str, Any],
    exclude_symbol: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return sorted (full_exit_candidates, overweight_trim_candidates) from live holdings."""
    holdings = list(summary.get("holdings") or [])
    total_val = float(summary.get("total_value") or 0.0)
    max_core_w = float(profile.get("max_core_weight_pct") or 15.0)
    max_swing_w = float(profile.get("max_swing_weight_pct") or 6.0)
    min_floor_w = float(profile.get("min_position_weight_pct") or 2.0)
    max_sector_w = float(profile.get("max_sector_weight_pct") or 35.0)
    sector_breaches = set(summary.get("sector_cap_breaches") or [])

    full_exits: List[Tuple[tuple, Dict[str, Any]]] = []
    trims: List[Tuple[tuple, Dict[str, Any]]] = []

    for h in holdings:
        sym = str(h.get("symbol") or "").upper()
        if not sym or sym == exclude_symbol:
            continue
        sleeve = normalize_sleeve(h.get("sleeve"))
        cap_w = max_core_w if sleeve == "core" else max_swing_w
        wt = float(h.get("weight_pct") or 0.0)
        mv = float(h.get("market_value") or 0.0)
        sh = float(h.get("shares") or 0.0)
        px = float(h.get("price") or h.get("avg_cost") or 0.0)
        score = h.get("composite_score")
        upside = h.get("model_upside_pct")
        stance = h.get("macro_sector_stance")
        no_fly = list(h.get("no_fly_matches") or [])
        sec_name = (h.get("sector") or "Other").strip() or "Other"

        reasons: List[str] = []
        if no_fly:
            reasons.append("No-Fly rule")
        if 0 < wt < min_floor_w:
            reasons.append(f"Dust ({wt:.1f}% < {min_floor_w:.1f}%)")
        if stance == "headwind":
            reasons.append("Macro Headwind")
        if upside is not None and float(upside) <= 0.05:
            reasons.append(f"Low PT ({float(upside) * 100:+.0f}%)")
        if score is not None and float(score) < 60:
            reasons.append(f"Weak Score ({float(score):.0f})")
        if not reasons:
            reasons.append(
                f"Score {float(score):.0f}" if score is not None else "Active Holding"
            )

        base_cand = {
            "symbol": sym,
            "name": h.get("name"),
            "sector": sec_name,
            "sleeve": sleeve,
            "shares": round(sh, 6),
            "price": round(px, 4),
            "market_value": round(mv, 2),
            "weight_pct": round(wt, 2),
            "cap_pct": round(cap_w, 2),
            "composite_score": score,
            "model_upside_pct": upside,
            "macro_sector_stance": stance,
            "no_fly_matches": no_fly,
            "recommended_mode": "full_exit",
            "recommended_trim_shares": None,
            "recommended_trim_usd": None,
            "reason": " · ".join(reasons[:2]),
        }
        sort_key = (
            0 if no_fly else 1,
            0 if (0 < wt < min_floor_w) else 1,
            0 if stance == "headwind" else 1,
            0 if (upside is not None and float(upside) <= 0.05) else 1,
            float(score) if score is not None else 50.0,
            float(upside) if upside is not None else 0.0,
            sym,
        )
        full_exits.append((sort_key, base_cand))

        sec_breached = sec_name in sector_breaches
        over_cap = wt > cap_w
        if (over_cap or sec_breached) and total_val > 0 and px > 0:
            target_pct = max(0.5, cap_w - 0.5) if over_cap else max(0.5, wt - max(1.0, (wt * 0.25)))
            excess_usd = max(0.0, mv - (target_pct / 100.0) * total_val)
            trim_sh = min(sh, round(excess_usd / px, 4))
            trim_usd = round(trim_sh * px, 2)
            trim_reasons: List[str] = []
            if over_cap:
                trim_reasons.append(f"{wt:.1f}% > {cap_w:.0f}% {sleeve} cap")
            if sec_breached:
                trim_reasons.append(f"{sec_name} > {max_sector_w:.0f}% sector cap")
            trims.append((
                (-(wt - cap_w) if over_cap else 0.0, -excess_usd, sym),
                {
                    **base_cand,
                    "recommended_mode": "trim",
                    "recommended_trim_shares": trim_sh,
                    "recommended_trim_usd": trim_usd,
                    "reason": " · ".join(trim_reasons),
                },
            ))

    full_exits.sort(key=lambda x: x[0])
    trims.sort(key=lambda x: x[0])
    return [c for _, c in full_exits], [c for _, c in trims]


def simulate_portfolio_swap(conn: sqlite3.Connection, payload: Any) -> Dict[str, Any]:
    """Preview a What-If buy funded by full exits, partial trims, and/or cash."""
    buy_sym = str(getattr(payload, "buy_symbol", "") or "").strip().upper()
    if not buy_sym:
        raise ValueError("Buy symbol is required.")

    summary = _pf().get_portfolio_summary(conn)
    profile = get_investor_profile(conn)
    holdings = list(summary.get("holdings") or [])
    by_sym: Dict[str, Dict[str, Any]] = {
        str(h["symbol"]).upper(): h for h in holdings
    }

    stock_row = conn.execute(
        """
        SELECT symbol, name, sector, industry, price, beta_24m, composite_score,
               model_bear_target, model_base_target
        FROM stocks
        WHERE symbol = ?
        """,
        (buy_sym,),
    ).fetchone()
    if not stock_row and buy_sym not in by_sym:
        raise ValueError(f"Ticker '{buy_sym}' not found in watchlist or portfolio.")

    existing_buy = by_sym.get(buy_sym)
    prebuy_row = conn.execute(
        "SELECT sleeve, target_entry, planned_amount, notes FROM prebuy_items WHERE symbol = ?",
        (buy_sym,),
    ).fetchone()

    raw_sleeve = getattr(payload, "buy_sleeve", None)
    if not raw_sleeve or raw_sleeve == "core":
        if existing_buy:
            buy_sleeve = normalize_sleeve(existing_buy.get("sleeve"))
        elif prebuy_row:
            buy_sleeve = normalize_sleeve(prebuy_row["sleeve"])
        else:
            buy_sleeve = normalize_sleeve(raw_sleeve)
    else:
        buy_sleeve = normalize_sleeve(raw_sleeve)

    req_px = getattr(payload, "buy_price", None)
    live_px = float(stock_row["price"]) if (stock_row and stock_row["price"] is not None) else None
    hold_px = float(existing_buy.get("price") or existing_buy.get("avg_cost") or 0.0) if existing_buy else None
    buy_price = float(req_px if req_px is not None else (live_px or hold_px or (float(prebuy_row["target_entry"]) if (prebuy_row and prebuy_row["target_entry"]) else 0.0)))
    if buy_price <= 0:
        raise ValueError(f"No valid price available for {buy_sym}.")

    total_val_before = float(summary.get("total_value") or 0.0)
    cash_before = float(summary.get("cash") or 0.0)
    perm_buf = float(profile.get("permanent_cash_buffer_usd") or 0.0)
    cash_buf_flex = bool(profile.get("cash_buffer_flexible", True))
    deployable_before = round(max(0.0, cash_before - perm_buf), 2)
    max_holdings = int(profile.get("max_holdings") or 19)
    max_core_w = float(profile.get("max_core_weight_pct") or 15.0)
    max_swing_w = float(profile.get("max_swing_weight_pct") or 6.0)
    min_floor_w = float(profile.get("min_position_weight_pct") or 2.0)
    max_sector_w = float(profile.get("max_sector_weight_pct") or 35.0)
    t_beta_min = float(profile.get("target_beta_min") or 0.85)
    t_beta_max = float(profile.get("target_beta_max") or 1.15)
    buy_cap_pct = max_core_w if buy_sleeve == "core" else max_swing_w

    req_shares = getattr(payload, "buy_shares", None)
    req_amt = getattr(payload, "buy_amount_usd", None)
    if req_shares is not None and req_shares > 0:
        buy_shares = round(float(req_shares), 4)
        buy_cost_usd = round(buy_shares * buy_price, 2)
    elif req_amt is not None and req_amt >= 0:
        buy_cost_usd = round(float(req_amt), 2)
        buy_shares = round(buy_cost_usd / buy_price, 4) if buy_cost_usd > 0 else 0.0
    else:
        default_amt = (
            float(prebuy_row["planned_amount"])
            if (prebuy_row and prebuy_row["planned_amount"] and float(prebuy_row["planned_amount"]) > 0)
            else round(max(1000.0, (total_val_before or 100_000.0) * 0.05), 2)
        )
        buy_cost_usd = default_amt
        buy_shares = round(buy_cost_usd / buy_price, 4)

    leg_previews: List[Dict[str, Any]] = []
    leg_sell_shares: Dict[str, float] = {}
    leg_proceeds_map: Dict[str, float] = {}
    total_proceeds = 0.0
    est_realized_pnl = 0.0

    for leg in (getattr(payload, "funding_legs", None) or []):
        lsym = str(leg.symbol or "").strip().upper()
        if not lsym:
            continue
        h = by_sym.get(lsym)
        if not h:
            raise ValueError(f"Funding holding '{lsym}' not found in portfolio.")
        held_sh = float(h.get("shares") or 0.0)
        avg_cost = float(h.get("avg_cost") or 0.0)
        h_px = float(leg.price if leg.price is not None else (h.get("price") or avg_cost or 0.0))
        if h_px <= 0:
            raise ValueError(f"No valid price available for {lsym}.")
        mode = str(leg.mode or "full_exit")
        already_planned = leg_sell_shares.get(lsym, 0.0)
        avail_sh = max(0.0, held_sh - already_planned)

        if mode == "full_exit" and leg.shares is None and leg.trim_usd is None:
            sell_sh = avail_sh
        elif leg.shares is not None:
            sell_sh = min(avail_sh, max(0.0, float(leg.shares)))
        elif leg.trim_usd is not None:
            sell_sh = min(avail_sh, max(0.0, float(leg.trim_usd) / h_px))
        else:
            sell_sh = avail_sh

        sell_sh = round(sell_sh, 6)
        rem_sh = round(max(0.0, avail_sh - sell_sh), 6)
        if rem_sh <= 1e-6:
            rem_sh = 0.0
        proc = round(sell_sh * h_px, 2)
        rpnl = round((h_px - avg_cost) * sell_sh, 2)
        leg_sell_shares[lsym] = round(already_planned + sell_sh, 6)
        leg_proceeds_map[lsym] = round(leg_proceeds_map.get(lsym, 0.0) + proc, 2)
        total_proceeds += proc
        est_realized_pnl += rpnl
        leg_previews.append({
            "symbol": lsym,
            "mode": "full_exit" if rem_sh <= 1e-6 else "trim",
            "held_shares": round(held_sh, 6),
            "sell_shares": sell_sh,
            "remaining_shares": rem_sh,
            "price": round(h_px, 4),
            "proceeds_usd": proc,
            "realized_pnl_usd": rpnl,
            "weight_before_pct": float(h.get("weight_pct") or 0.0),
            "weight_after_pct": 0.0,
            "sector": (h.get("sector") or "Other").strip() or "Other",
        })

    buy_name = str((stock_row["name"] if stock_row else None) or (existing_buy.get("name") if existing_buy else None) or buy_sym)
    buy_sector = str((stock_row["sector"] if stock_row else None) or (existing_buy.get("sector") if existing_buy else None) or "Other").strip() or "Other"
    buy_industry = str(stock_row["industry"] if (stock_row and stock_row["industry"]) else "")
    buy_beta = float(stock_row["beta_24m"]) if (stock_row and stock_row["beta_24m"] is not None) else (float(existing_buy["beta_24m"]) if (existing_buy and existing_buy.get("beta_24m") is not None) else None)
    buy_score = float(stock_row["composite_score"]) if (stock_row and stock_row["composite_score"] is not None) else (float(existing_buy["composite_score"]) if (existing_buy and existing_buy.get("composite_score") is not None) else None)
    live_up, _ = compute_live_model_metrics(
        buy_price,
        stock_row["model_bear_target"] if stock_row else None,
        stock_row["model_base_target"] if stock_row else None,
    )
    buy_no_fly = match_no_fly_exclusions(
        list(profile.get("no_fly_exclusions") or []),
        symbol=buy_sym,
        name=buy_name,
        sector=buy_sector,
        industry=buy_industry,
        notes=str(prebuy_row["notes"] if prebuy_row else ""),
    )

    buy_macro_stance: Optional[str] = existing_buy.get("macro_sector_stance") if existing_buy else None
    if buy_macro_stance is None:
        try:
            from .macro_engine import get_cached_macro_horizon, get_macro_sector_stance

            macro_snap = get_cached_macro_horizon(conn)
            if macro_snap:
                buy_macro_stance = get_macro_sector_stance(buy_sector, macro_snap)
        except Exception:
            buy_macro_stance = None

    post_positions: List[Dict[str, Any]] = []
    for h in holdings:
        hsym = str(h["symbol"]).upper()
        old_sh = float(h.get("shares") or 0.0)
        sold_sh = leg_sell_shares.get(hsym, 0.0)
        rem_sh = max(0.0, old_sh - sold_sh)
        h_px = float(h.get("price") or h.get("avg_cost") or 0.0)
        if hsym == buy_sym:
            rem_sh += buy_shares
            h_px = buy_price
        if rem_sh <= 1e-6:
            continue
        post_positions.append({
            "symbol": hsym,
            "sector": (h.get("sector") or "Other").strip() or "Other",
            "market_value": rem_sh * h_px,
            "beta": h.get("beta_24m"),
            "score": h.get("composite_score"),
            "stance": h.get("macro_sector_stance"),
        })

    if not existing_buy and buy_shares > 0:
        post_positions.append({
            "symbol": buy_sym,
            "sector": buy_sector,
            "market_value": buy_cost_usd,
            "beta": buy_beta,
            "score": buy_score,
            "stance": buy_macro_stance,
        })

    net_cash_delta = round(total_proceeds - buy_cost_usd, 2)
    cash_after = round(cash_before + net_cash_delta, 2)
    deployable_after = round(max(0.0, cash_after - perm_buf), 2)
    equities_after = sum(p["market_value"] for p in post_positions)
    total_val_after = equities_after + cash_after

    for lp in leg_previews:
        post_match = next((p for p in post_positions if p["symbol"] == lp["symbol"]), None)
        lp["weight_after_pct"] = round((post_match["market_value"] / total_val_after) * 100.0, 2) if (post_match and total_val_after > 0) else 0.0

    buy_weight_before = float(existing_buy.get("weight_pct") or 0.0) if existing_buy else 0.0
    buy_post = next((p for p in post_positions if p["symbol"] == buy_sym), None)
    buy_weight_after = round((buy_post["market_value"] / total_val_after) * 100.0, 2) if (buy_post and total_val_after > 0) else 0.0

    sec_before_map = {str(sw["sector"]).strip() or "Other": float(sw.get("weight_pct") or 0.0) for sw in (summary.get("sector_weights") or [])}
    buy_sector_before = round(sec_before_map.get(buy_sector, 0.0), 1)
    sec_after_val = sum(p["market_value"] for p in post_positions if p["sector"] == buy_sector)
    buy_sector_after = round((sec_after_val / total_val_after) * 100.0, 1) if total_val_after > 0 else 0.0

    beta_num_a = sum(float(p["beta"]) * p["market_value"] for p in post_positions if p.get("beta") is not None and p["market_value"] > 0)
    beta_den_a = sum(p["market_value"] for p in post_positions if p.get("beta") is not None and p["market_value"] > 0)
    weighted_beta_after = round(beta_num_a / beta_den_a, 2) if beta_den_a > 0 else None

    score_num_a = sum(float(p["score"]) * p["market_value"] for p in post_positions if p.get("score") is not None and p["market_value"] > 0)
    score_den_a = sum(p["market_value"] for p in post_positions if p.get("score") is not None and p["market_value"] > 0)
    weighted_score_after = round(score_num_a / score_den_a, 1) if score_den_a > 0 else None

    macro_align = summary.get("macro_alignment") or {}
    tw_before = float(macro_align.get("tailwind_weight_pct") or 0.0)
    hw_before = float(macro_align.get("headwind_weight_pct") or 0.0)
    tw_after = round((sum(p["market_value"] for p in post_positions if p.get("stance") == "tailwind") / total_val_after) * 100.0, 1) if total_val_after > 0 else 0.0
    hw_after = round((sum(p["market_value"] for p in post_positions if p.get("stance") == "headwind") / total_val_after) * 100.0, 1) if total_val_after > 0 else 0.0

    holdings_before = len(holdings)
    holdings_after = len(post_positions)

    warnings: List[Dict[str, Any]] = []
    if buy_no_fly:
        warnings.append({
            "code": "no_fly",
            "severity": "critical",
            "title": f"{buy_sym} triggers No-Fly Exclusion",
            "detail": "; ".join(buy_no_fly),
        })
    if cash_after < 0:
        warnings.append({
            "code": "cash_negative",
            "severity": "critical",
            "title": "Trade Exceeds Available Cash",
            "detail": f"Post-swap cash is -${abs(cash_after):,.0f}; add funding shares or trim buy size.",
        })
    elif perm_buf > 0 and cash_after < perm_buf:
        warnings.append({
            "code": "cash_buffer",
            "severity": "warning",
            "title": "Dips Into Soft Safety Reserve",
            "detail": f"Cash ${cash_after:,.0f} is below your ${perm_buf:,.0f} target buffer ({'flexible' if cash_buf_flex else 'strict'}).",
        })
    if holdings_after > max_holdings:
        warnings.append({
            "code": "holdings_cap",
            "severity": "warning",
            "title": f"Exceeds {max_holdings}-Stock Cap ({holdings_after}/{max_holdings})",
            "detail": "Select a Full-Exit holding to stay within your One-In / One-Out discipline.",
        })
    if buy_weight_after > buy_cap_pct:
        warnings.append({
            "code": "position_cap",
            "severity": "warning",
            "title": f"Exceeds {buy_cap_pct:.0f}% {buy_sleeve.title()} Cap",
            "detail": f"Projected {buy_sym} weight is {buy_weight_after:.1f}% vs {buy_cap_pct:.0f}% max.",
        })
    elif 0 < buy_weight_after < min_floor_w:
        warnings.append({
            "code": "sub_floor",
            "severity": "info",
            "title": f"Below {min_floor_w:.1f}% Position Floor",
            "detail": f"Projected {buy_sym} weight is {buy_weight_after:.2f}% (starter tranche).",
        })
    if buy_sector_after > max_sector_w:
        warnings.append({
            "code": "sector_cap",
            "severity": "warning",
            "title": f"{buy_sector} Above {max_sector_w:.0f}% Cap",
            "detail": f"Projected {buy_sector} weight rises from {buy_sector_before:.1f}% to {buy_sector_after:.1f}%.",
        })
    if weighted_beta_after is not None and (weighted_beta_after < t_beta_min or weighted_beta_after > t_beta_max):
        warnings.append({
            "code": "beta_band",
            "severity": "info",
            "title": "Portfolio Beta Outside Target Band",
            "detail": f"Projected beta {weighted_beta_after:.2f} vs {t_beta_min:.2f}–{t_beta_max:.2f} band.",
        })

    full_exits, trims = _rank_swap_candidates(summary, profile, buy_sym)

    return {
        "buy_symbol": buy_sym,
        "buy_name": buy_name,
        "buy_sector": buy_sector,
        "buy_sleeve": buy_sleeve,
        "buy_price": round(buy_price, 4),
        "buy_shares": buy_shares,
        "buy_cost_usd": buy_cost_usd,
        "buy_already_held": bool(existing_buy),
        "buy_composite_score": buy_score,
        "buy_model_upside_pct": live_up,
        "buy_macro_sector_stance": buy_macro_stance,
        "buy_no_fly_matches": buy_no_fly,
        "funding_legs": leg_previews,
        "total_proceeds_usd": round(total_proceeds, 2),
        "net_cash_delta_usd": net_cash_delta,
        "estimated_realized_pnl_usd": round(est_realized_pnl, 2),
        "holdings_count_before": holdings_before,
        "holdings_count_after": holdings_after,
        "max_holdings": max_holdings,
        "cash_before": round(cash_before, 2),
        "cash_after": cash_after,
        "cash_buffer_usd": round(perm_buf, 2),
        "cash_buffer_flexible": cash_buf_flex,
        "deployable_cash_before": deployable_before,
        "deployable_cash_after": deployable_after,
        "buy_weight_before_pct": buy_weight_before,
        "buy_weight_after_pct": buy_weight_after,
        "buy_cap_pct": round(buy_cap_pct, 2),
        "min_position_weight_pct": round(min_floor_w, 2),
        "buy_sector_weight_before_pct": buy_sector_before,
        "buy_sector_weight_after_pct": buy_sector_after,
        "max_sector_weight_pct": round(max_sector_w, 1),
        "weighted_beta_before": summary.get("weighted_beta"),
        "weighted_beta_after": weighted_beta_after,
        "target_beta_min": round(t_beta_min, 2),
        "target_beta_max": round(t_beta_max, 2),
        "weighted_score_before": summary.get("weighted_score"),
        "weighted_score_after": weighted_score_after,
        "tailwind_weight_before_pct": tw_before,
        "tailwind_weight_after_pct": tw_after,
        "headwind_weight_before_pct": hw_before,
        "headwind_weight_after_pct": hw_after,
        "warnings": warnings,
        "suggested_full_exits": full_exits,
        "suggested_trims": trims,
    }


def execute_portfolio_swap(conn: sqlite3.Connection, payload: Any) -> Dict[str, Any]:
    """Execute funding exits/trims and the new buy atomically in a single SQLite transaction."""
    from .prebuy import get_prebuy_summary

    buy_sym = str(getattr(payload, "buy_symbol", "") or "").strip().upper()
    if not buy_sym:
        raise ValueError("Buy symbol is required.")
    buy_shares = float(getattr(payload, "buy_shares", 0.0) or 0.0)
    buy_price = float(getattr(payload, "buy_price", 0.0) or 0.0)
    if buy_shares <= 0:
        raise ValueError("Buy shares must be greater than 0.")
    if buy_price < 0:
        raise ValueError("Buy price cannot be negative.")
    buy_sleeve = normalize_sleeve(getattr(payload, "buy_sleeve", "core"))
    s_loss = _pf()._validate_opt_nonneg(getattr(payload, "stop_loss", None), "Stop loss")
    p_target = _pf()._validate_opt_nonneg(getattr(payload, "price_target", None), "Price target")
    adjust_cash = bool(getattr(payload, "adjust_cash", True))
    remove_from_prebuy = bool(getattr(payload, "remove_from_prebuy", True))
    notes = str(getattr(payload, "notes", "") or "").strip()

    sold_symbols: List[str] = []
    trimmed_symbols: List[str] = []
    total_proceeds = 0.0
    total_realized_pnl = 0.0
    now_iso = datetime.now(timezone.utc).isoformat()
    legs = list(getattr(payload, "funding_legs", None) or [])

    try:
        running_cash = _pf()._get_cash(conn)

        for leg in legs:
            lsym = str(leg.symbol or "").strip().upper()
            if not lsym:
                continue
            row = conn.execute(
                """
                SELECT h.shares, h.avg_cost, s.price AS live_price
                FROM portfolio_holdings h
                LEFT JOIN stocks s ON s.symbol = h.symbol
                WHERE h.symbol = ?
                """,
                (lsym,),
            ).fetchone()
            if not row:
                raise ValueError(f"Funding holding '{lsym}' not found in portfolio.")
            held_sh = float(row["shares"] or 0.0)
            avg_cost = float(row["avg_cost"] or 0.0)
            sell_px = float(leg.price if leg.price is not None else (row["live_price"] or avg_cost or 0.0))
            if sell_px < 0:
                raise ValueError(f"Sell price for {lsym} cannot be negative.")
            mode = str(leg.mode or "full_exit")

            if mode == "full_exit" and leg.shares is None and leg.trim_usd is None:
                sell_sh = held_sh
            elif leg.shares is not None:
                sell_sh = float(leg.shares)
            elif leg.trim_usd is not None:
                if sell_px <= 0:
                    raise ValueError(f"Price must be > 0 to trim {lsym} by dollar amount.")
                sell_sh = float(leg.trim_usd) / sell_px
            else:
                sell_sh = held_sh

            if sell_sh <= 0:
                continue
            if sell_sh > held_sh + 1e-6:
                raise ValueError(f"Cannot sell {sell_sh} shares of {lsym} (only {held_sh} held).")
            sell_sh = min(sell_sh, held_sh)
            rpnl = round((sell_px - avg_cost) * sell_sh, 2)
            proc = round(sell_sh * sell_px, 2)
            cash_d = proc if adjust_cash else 0.0
            if adjust_cash:
                running_cash += proc
            total_proceeds += proc
            total_realized_pnl += rpnl

            rem_sh = round(held_sh - sell_sh, 6)
            if rem_sh <= 1e-6:
                conn.execute("DELETE FROM portfolio_holdings WHERE symbol = ?", (lsym,))
                tx_act = "SELL"
                exit_tag = "swap_displacement"
                sold_symbols.append(lsym)
            else:
                conn.execute(
                    "UPDATE portfolio_holdings SET shares = ?, updated_at = ? WHERE symbol = ?",
                    (rem_sh, now_iso, lsym),
                )
                tx_act = "TRIM"
                exit_tag = "rebalance_trim"
                trimmed_symbols.append(lsym)

            _pf()._log_tx(
                conn,
                lsym,
                tx_act,
                -sell_sh,
                sell_px,
                cash_d,
                realized_pnl=rpnl,
                notes=f"Swap fund for {buy_sym}" + (f" · {notes}" if notes else ""),
                exit_tag=exit_tag,
            )

        buy_cost = round(buy_shares * buy_price, 2)
        buy_cash_delta = -buy_cost if adjust_cash else 0.0
        if adjust_cash:
            running_cash -= buy_cost
            _pf()._set_cash(conn, running_cash, commit=False)

        _pf()._ensure_stock_row(conn, buy_sym)
        existing_buy = conn.execute(
            "SELECT shares, avg_cost, stop_loss, price_target, target_weight_pct, notes FROM portfolio_holdings WHERE symbol = ?",
            (buy_sym,),
        ).fetchone()
        if existing_buy:
            old_sh = float(existing_buy["shares"] or 0.0)
            old_cost = float(existing_buy["avg_cost"] or 0.0)
            new_sh = round(old_sh + buy_shares, 6)
            new_cost = ((old_sh * old_cost) + (buy_shares * buy_price)) / new_sh
            eff_stop = s_loss if s_loss is not None else existing_buy["stop_loss"]
            eff_target = p_target if p_target is not None else existing_buy["price_target"]
            eff_notes = notes or (existing_buy["notes"] or "")
            conn.execute(
                """
                UPDATE portfolio_holdings
                SET shares = ?, avg_cost = ?, stop_loss = ?, price_target = ?, sleeve = ?, notes = ?, updated_at = ?
                WHERE symbol = ?
                """,
                (new_sh, new_cost, eff_stop, eff_target, buy_sleeve, eff_notes, now_iso, buy_sym),
            )
            _pf()._log_tx(conn, buy_sym, "ADD", buy_shares, buy_price, buy_cash_delta, notes=notes or "Swap buy")
        else:
            _pf().upsert_holding(
                conn,
                buy_sym,
                buy_shares,
                buy_price,
                notes=notes,
                commit=False,
                stop_loss=s_loss,
                price_target=p_target,
                sleeve=buy_sleeve,
                adjust_cash=False,
                log_tx=False,
            )
            _pf()._log_tx(conn, buy_sym, "BUY", buy_shares, buy_price, buy_cash_delta, notes=notes or "Swap buy")

        if remove_from_prebuy:
            conn.execute("DELETE FROM prebuy_items WHERE symbol = ?", (buy_sym,))

        _pf()._invalidate_portfolio_review(conn)
        _pf().record_portfolio_snapshot(conn, commit=False)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    net_cash_delta = round(total_proceeds - buy_cost, 2) if adjust_cash else 0.0
    parts: List[str] = []
    if sold_symbols:
        parts.append(f"Exited {', '.join(sold_symbols)}")
    if trimmed_symbols:
        parts.append(f"Trimmed {', '.join(trimmed_symbols)}")
    parts.append(f"Bought {buy_shares:g} {buy_sym} @ ${buy_price:,.2f}")
    summary_text = " · ".join(parts)

    return {
        "portfolio": _pf().get_portfolio_summary(conn),
        "prebuy": get_prebuy_summary(conn),
        "summary": summary_text,
        "sold_symbols": sold_symbols,
        "trimmed_symbols": trimmed_symbols,
        "buy_symbol": buy_sym,
        "net_cash_delta_usd": net_cash_delta,
        "realized_pnl_usd": round(total_realized_pnl, 2),
    }
