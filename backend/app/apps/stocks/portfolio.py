from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from .ai import (
    DEFAULT_GEMINI_MODEL,
    _clean_tickers,
    _get_cached_ai,
    _require_gemini_key,
    _save_cached_ai,
    _str_list,
    call_gemini_json,
)
from .schema import (
    compute_live_model_metrics,
    get_cached_memo_ratings,
    get_score_deltas_7d,
    get_settings,
    record_score_snapshot,
    save_settings,
)
from .market_data import fetch_yahoo_ticker_data
from .markets import get_markets_overview
from .scoring import score_stock

PORTFOLIO_REVIEW_CACHE_KEY = "portfolio_review"


def _invalidate_portfolio_review(conn: sqlite3.Connection) -> None:
    conn.execute(
        "DELETE FROM ai_cache WHERE cache_key IN (?, ?)",
        (PORTFOLIO_REVIEW_CACHE_KEY, "prebuy_ai_ranker"),
    )


def _ensure_stock_row(conn: sqlite3.Connection, sym: str) -> None:
    existing = conn.execute("SELECT symbol FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if existing:
        return

    try:
        fetched = fetch_yahoo_ticker_data(sym)
    except Exception:
        fetched = {"ok": False}

    now = datetime.now(timezone.utc).isoformat()
    if not fetched.get("ok"):
        conn.execute(
            """
            INSERT OR IGNORE INTO stocks (
                symbol, yahoo_symbol, name, is_benchmark, in_watchlist, notes, data_source, last_updated
            ) VALUES (?, ?, ?, 0, 0, '', 'pending_refresh', ?)
            """,
            (sym, sym, sym, now),
        )
        return

    settings = get_settings(conn)
    data: Dict[str, Any] = {
        "symbol": sym,
        "yahoo_symbol": sym,
        "is_benchmark": 0,
        "in_watchlist": 0,
        "notes": "",
        "data_source": "yahoo_live",
        "last_updated": now,
        **fetched.get("fields", {}),
    }
    if not data.get("name"):
        data["name"] = sym
    scored = score_stock(data, settings)
    data["composite_score"] = scored["composite_score"]
    data["valuation_score"] = scored["valuation_score"]
    data["growth_score"] = scored["growth_score"]
    data["health_score"] = scored["health_score"]
    data["technical_score"] = scored["technical_score"]
    data["signal_tier"] = scored["signal_tier"]
    data["score_breakdown_json"] = json.dumps({
        "breakdown": scored["score_breakdown"],
        "top_reasons": scored["top_reasons"],
    })

    cols = list(data.keys())
    placeholders = ", ".join(["?"] * len(cols))
    conn.execute(
        f"INSERT OR IGNORE INTO stocks ({', '.join(cols)}) VALUES ({placeholders})",
        [data[c] for c in cols],
    )
    record_score_snapshot(
        conn,
        sym,
        data.get("composite_score"),
        data.get("price"),
        data.get("signal_tier"),
    )


def get_portfolio_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
    settings = get_settings(conn)
    try:
        cash = max(0.0, float(settings.get("portfolio_cash") or 0.0))
    except Exception:
        cash = 0.0

    rows = conn.execute(
        """
        SELECT h.symbol, h.shares, h.avg_cost, h.notes, h.updated_at,
               s.name, s.sector, s.price, s.change, s.change_pct,
               s.yield_fwd, s.div_rate_fwd, s.beta_24m,
               s.composite_score, s.signal_tier, s.rsi_14, s.next_earnings_date,
               s.model_bear_target, s.model_base_target, s.model_bull_target,
               s.model_asymmetry_rr, s.cycle_risk_level, s.durability_score, s.model_updated_at
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON s.symbol = h.symbol
        ORDER BY h.symbol ASC
        """
    ).fetchall()

    deltas = get_score_deltas_7d(conn)
    memo_map = get_cached_memo_ratings(conn)

    raw_items: List[Dict[str, Any]] = []
    equities_value = 0.0
    total_cost = 0.0
    total_day_pnl = 0.0
    prev_equities_value = 0.0
    total_annual_div = 0.0
    score_num = 0.0
    score_den = 0.0
    beta_num = 0.0
    beta_den = 0.0

    for r in rows:
        shares = float(r["shares"])
        avg_cost = float(r["avg_cost"])
        cost_basis = shares * avg_cost
        price = float(r["price"]) if r["price"] is not None else avg_cost
        market_value = shares * price
        total_pnl = market_value - cost_basis
        total_pnl_pct = (total_pnl / cost_basis) if cost_basis > 0 else None

        chg = float(r["change"]) if r["change"] is not None else None
        chg_pct = float(r["change_pct"]) if r["change_pct"] is not None else None
        if chg is not None:
            day_pnl = shares * chg
        elif chg_pct is not None and (1.0 + chg_pct) > 0:
            prev_px = price / (1.0 + chg_pct)
            day_pnl = shares * (price - prev_px)
        else:
            day_pnl = 0.0

        yield_fwd = float(r["yield_fwd"]) if r["yield_fwd"] is not None else None
        div_rate_fwd = float(r["div_rate_fwd"]) if r["div_rate_fwd"] is not None else None
        if div_rate_fwd is not None and div_rate_fwd > 0:
            annual_div = shares * div_rate_fwd
        elif yield_fwd is not None and yield_fwd > 0:
            annual_div = market_value * yield_fwd
        else:
            annual_div = 0.0

        beta = float(r["beta_24m"]) if r["beta_24m"] is not None else None
        comp_score = float(r["composite_score"]) if r["composite_score"] is not None else None

        live_up, live_rr = compute_live_model_metrics(
            r["price"], r["model_bear_target"], r["model_base_target"]
        )
        stored_rr = float(r["model_asymmetry_rr"]) if r["model_asymmetry_rr"] is not None else None

        equities_value += market_value
        total_cost += cost_basis
        total_day_pnl += day_pnl
        prev_equities_value += market_value - day_pnl
        total_annual_div += annual_div

        if comp_score is not None and market_value > 0:
            score_num += comp_score * market_value
            score_den += market_value
        if beta is not None and market_value > 0:
            beta_num += beta * market_value
            beta_den += market_value

        raw_items.append({
            "symbol": r["symbol"],
            "name": r["name"],
            "sector": r["sector"],
            "shares": round(shares, 6),
            "avg_cost": round(avg_cost, 4),
            "notes": r["notes"] or "",
            "price": round(float(r["price"]), 4) if r["price"] is not None else None,
            "change": round(chg, 4) if chg is not None else None,
            "change_pct": round(chg_pct, 6) if chg_pct is not None else None,
            "market_value": round(market_value, 2),
            "cost_basis": round(cost_basis, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round(total_pnl_pct, 6) if total_pnl_pct is not None else None,
            "day_pnl": round(day_pnl, 2),
            "weight_pct": 0.0,
            "annual_dividend": round(annual_div, 2),
            "yield_fwd": yield_fwd,
            "beta_24m": beta,
            "composite_score": comp_score,
            "signal_tier": r["signal_tier"],
            "score_delta_7d": deltas.get(r["symbol"]),
            "rsi_14": float(r["rsi_14"]) if r["rsi_14"] is not None else None,
            "next_earnings_date": r["next_earnings_date"],
            "ai_verdict": (memo_map.get(r["symbol"]) or {}).get("ai_verdict"),
            "ai_conviction": (memo_map.get(r["symbol"]) or {}).get("ai_conviction"),
            "ai_memo_at": (memo_map.get(r["symbol"]) or {}).get("ai_memo_at"),
            "model_bear_target": float(r["model_bear_target"]) if r["model_bear_target"] is not None else None,
            "model_base_target": float(r["model_base_target"]) if r["model_base_target"] is not None else None,
            "model_bull_target": float(r["model_bull_target"]) if r["model_bull_target"] is not None else None,
            "model_upside_pct": live_up,
            "model_asymmetry_rr": live_rr if live_rr is not None else stored_rr,
            "cycle_risk_level": r["cycle_risk_level"],
            "durability_score": int(r["durability_score"]) if r["durability_score"] is not None else None,
            "model_updated_at": r["model_updated_at"],
            "updated_at": r["updated_at"],
        })

    total_value = equities_value + cash
    for item in raw_items:
        item["weight_pct"] = round((item["market_value"] / total_value) * 100.0, 2) if total_value > 0 else 0.0

    raw_items.sort(key=lambda x: x["market_value"], reverse=True)

    total_pnl = equities_value - total_cost
    total_pnl_pct = (total_pnl / total_cost) if total_cost > 0 else None
    day_pnl_pct = (total_day_pnl / (prev_equities_value + cash)) if (prev_equities_value + cash) > 0 and equities_value > 0 else None
    portfolio_yield = (total_annual_div / total_value) if total_value > 0 else None

    return {
        "holdings": raw_items,
        "cash": round(cash, 2),
        "equities_value": round(equities_value, 2),
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "day_pnl": round(total_day_pnl, 2),
        "day_pnl_pct": round(day_pnl_pct, 6) if day_pnl_pct is not None else None,
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl_pct, 6) if total_pnl_pct is not None else None,
        "annual_dividend": round(total_annual_div, 2),
        "portfolio_yield": round(portfolio_yield, 6) if portfolio_yield is not None else None,
        "weighted_score": round(score_num / score_den, 1) if score_den > 0 else None,
        "weighted_beta": round(beta_num / beta_den, 2) if beta_den > 0 else None,
    }


def upsert_holding(
    conn: sqlite3.Connection,
    symbol: str,
    shares: float,
    avg_cost: float,
    notes: str = "",
    commit: bool = True,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")

    _ensure_stock_row(conn, sym)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            shares = excluded.shares,
            avg_cost = excluded.avg_cost,
            notes = excluded.notes,
            updated_at = excluded.updated_at
        """,
        (sym, float(shares), float(avg_cost), (notes or "").strip(), now_iso),
    )
    _invalidate_portfolio_review(conn)
    if commit:
        conn.commit()
    return get_portfolio_summary(conn)


def update_holding(
    conn: sqlite3.Connection,
    symbol: str,
    shares: float,
    avg_cost: float,
    notes: str = "",
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")
    now_iso = datetime.now(timezone.utc).isoformat()
    res = conn.execute(
        """
        UPDATE portfolio_holdings
        SET shares = ?, avg_cost = ?, notes = ?, updated_at = ?
        WHERE symbol = ?
        """,
        (float(shares), float(avg_cost), (notes or "").strip(), now_iso, sym),
    )
    if res.rowcount == 0:
        raise ValueError(f"Holding {sym} not found in portfolio.")
    _invalidate_portfolio_review(conn)
    conn.commit()
    return get_portfolio_summary(conn)


def delete_holding(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    res = conn.execute("DELETE FROM portfolio_holdings WHERE symbol = ?", (sym,))
    if res.rowcount == 0:
        raise ValueError(f"Holding {sym} not found in portfolio.")
    _invalidate_portfolio_review(conn)
    conn.commit()
    return get_portfolio_summary(conn)


def update_portfolio_cash(conn: sqlite3.Connection, cash: float) -> Dict[str, Any]:
    if cash < 0:
        raise ValueError("Cash balance cannot be negative.")
    save_settings(conn, {"portfolio_cash": float(cash)})
    _invalidate_portfolio_review(conn)
    conn.commit()
    return get_portfolio_summary(conn)


def get_cached_portfolio_review(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    return _get_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY)


def generate_portfolio_review(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = _get_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY)
        if cached:
            return cached

    summary = get_portfolio_summary(conn)
    if not summary["holdings"]:
        raise ValueError("Add at least one holding to run an AI Portfolio Review.")

    api_key = _require_gemini_key(conn)

    # Sector exposure summary
    sector_weights: Dict[str, float] = {}
    for h in summary["holdings"]:
        sec = h.get("sector") or "Other / ETF"
        sector_weights[sec] = round(sector_weights.get(sec, 0.0) + h["weight_pct"], 2)

    owned_syms = {h["symbol"] for h in summary["holdings"]}
    top_candidates_rows = conn.execute(
        """
        SELECT symbol, name, sector, price, composite_score, signal_tier, pe_fwd, peg_fwd, yield_fwd, rsi_14,
               model_base_target, cycle_risk_level, durability_score
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1 AND composite_score IS NOT NULL
        ORDER BY composite_score DESC
        LIMIT 15
        """
    ).fetchall()
    add_candidates = []
    for r in top_candidates_rows:
        if r["symbol"] in owned_syms:
            continue
        d = dict(r)
        up, _ = compute_live_model_metrics(d.get("price"), None, d.get("model_base_target"))
        d["model_upside_pct"] = up
        add_candidates.append(d)
    add_candidates = add_candidates[:8]

    sentiment_ctx: Dict[str, Any] = {}
    try:
        ov = get_markets_overview(force_refresh=False)
        s = ov.get("sentiment") or {}
        sentiment_ctx = {"score": s.get("score"), "label": s.get("sentiment")}
    except Exception:
        pass

    memo_map = get_cached_memo_ratings(conn)
    cached_ai_memos = {
        h["symbol"]: {
            "verdict": m["ai_verdict"],
            "conviction": m["ai_conviction"],
            "executive_summary": m["executive_summary"],
            "bear_case": m["bear_case"][:2],
        }
        for h in summary["holdings"]
        if (m := memo_map.get(h["symbol"]))
    }

    prompt = (
        "You are an institutional equity portfolio manager performing a risk, concentration, and quality audit on a live portfolio.\n"
        "Use ONLY the holdings, sector weights, quant scores, technicals, cycle-adjusted Model Price Targets (model_upside_pct, model_asymmetry_rr, cycle_risk_level, durability_score), cached_ai_memos, and watchlist candidates below. "
        "Explicitly flag any holding whose cached AI memo verdict is Avoid or Hold / Watch, OR whose price trades meaningfully above model_base_target (negative model_upside_pct) with Elevated/High cycle_risk_level, when assessing risks and trim_candidates. Favor positive model_upside_pct with Low/Moderate cycle risk for add_ideas.\n\n"
        f"Portfolio Context:\n{json.dumps({'summary': {k: v for k, v in summary.items() if k != 'holdings'}, 'holdings': summary['holdings'], 'sector_weights_pct': sector_weights, 'market_sentiment': sentiment_ctx, 'cached_ai_memos': cached_ai_memos, 'top_unowned_watchlist_candidates': add_candidates}, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "grade": portfolio health letter grade ("A", "A-", "B+", "B", "B-", "C+", "C", or "D")\n'
        '- "summary": concise 2-3 sentence assessment of quality, valuation/growth balance, beta, cash buffer, and diversification\n'
        '- "risks": array of 3-4 crisp bullet strings highlighting sector/single-stock concentration, high RSI, low scores, high beta, or upcoming earnings risks\n'
        '- "trim_candidates": array of 1-3 bullet strings naming over-concentrated, overbought (RSI>70), or weak-score holdings to watch/trim (or state none)\n'
        '- "add_ideas": array of 2-3 bullet strings suggesting diversification or Strong Buy watchlist candidates that complement current sector gaps\n'
        '- "action_tickers": array of 2-8 uppercase ticker symbols mentioned\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.25)
    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "grade": str(parsed.get("grade") or "B").strip()[:4] or "B",
        "summary": str(parsed.get("summary") or "").strip(),
        "risks": _str_list(parsed.get("risks"), 4),
        "trim_candidates": _str_list(parsed.get("trim_candidates"), 4),
        "add_ideas": _str_list(parsed.get("add_ideas"), 4),
        "action_tickers": _clean_tickers(parsed.get("action_tickers"), 8),
        "model_used": DEFAULT_GEMINI_MODEL,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY, result, DEFAULT_GEMINI_MODEL)
    return result
