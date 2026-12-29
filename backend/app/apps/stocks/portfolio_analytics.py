from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import json
import math
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

from ...core.llm import call_local_loaded_json, get_last_llm_model_used
from .ai import (
    DEFAULT_GEMINI_MODEL,
    _clean_tickers,
    _get_cached_ai,
    _require_gemini_key,
    _save_cached_ai,
    _str_list,
)
from .markets import get_markets_overview, summarize_opening_tape_for_ai
from .playbook import (
    format_investor_profile_for_ai,
    format_investor_profile_prompt_block,
)
from .schema import (
    compute_live_model_metrics,
    get_cached_memo_ratings,
)

PORTFOLIO_REVIEW_CACHE_KEY = "portfolio_review"


def _pf():
    mod = sys.modules.get("app.apps.stocks.portfolio")
    if mod is None:
        from . import portfolio as mod  # type: ignore[no-redef]
    return mod


def _parse_iso_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def get_closed_trades_scorecard(
    conn: sqlite3.Connection,
    timeframe: str = "all",
) -> Dict[str, Any]:
    tf = (timeframe or "all").strip().lower()
    if tf not in ("all", "ytd", "1y", "90d"):
        tf = "all"

    now_utc = datetime.now(timezone.utc)
    cutoff_iso: Optional[str] = None
    if tf == "ytd":
        cutoff_iso = datetime(now_utc.year, 1, 1, tzinfo=timezone.utc).isoformat()
    elif tf == "1y":
        cutoff_iso = (now_utc - timedelta(days=365)).isoformat()
    elif tf == "90d":
        cutoff_iso = (now_utc - timedelta(days=90)).isoformat()

    # Reconstruct holding tenure start dates per transaction id across symbol round-trips
    all_tx = conn.execute(
        """
        SELECT id, symbol, action, shares_delta, price, created_at
        FROM portfolio_transactions
        WHERE symbol IS NOT NULL
        ORDER BY created_at ASC, id ASC
        """
    ).fetchall()

    lot_open_dt: Dict[str, Optional[datetime]] = {}
    lot_last_entry_px: Dict[str, Optional[float]] = {}
    days_held_by_tx: Dict[int, Optional[int]] = {}
    fallback_entry_by_tx: Dict[int, Optional[float]] = {}

    for r in all_tx:
        tx_id = int(r["id"])
        sym = str(r["symbol"]).upper()
        act = str(r["action"] or "").upper()
        sh_d = float(r["shares_delta"] or 0.0)
        px = float(r["price"]) if r["price"] is not None else None
        dt = _parse_iso_dt(r["created_at"])

        if act in ("BUY", "ADD", "PROMOTE") and sh_d > 0:
            if lot_open_dt.get(sym) is None and dt is not None:
                lot_open_dt[sym] = dt
            if px is not None and px > 0:
                lot_last_entry_px[sym] = px
        elif act in ("SELL", "TRIM", "REMOVE") and sh_d < 0:
            open_dt = lot_open_dt.get(sym)
            if open_dt is not None and dt is not None:
                days_held_by_tx[tx_id] = max(0, (dt.date() - open_dt.date()).days)
            fallback_entry_by_tx[tx_id] = lot_last_entry_px.get(sym)
            if act in ("SELL", "REMOVE"):
                lot_open_dt[sym] = None

    where_cutoff = "AND t.created_at >= ?" if cutoff_iso else ""
    params: Tuple[Any, ...] = (cutoff_iso,) if cutoff_iso else ()
    exit_rows = conn.execute(
        f"""
        SELECT t.id, t.symbol, t.action, t.shares_delta, t.price AS exit_price,
               t.realized_pnl, t.notes, COALESCE(t.exit_tag, '') AS exit_tag, t.created_at,
               s.name, s.sector, s.price AS current_price, s.composite_score,
               s.rsi_14, s.model_bear_target, s.model_base_target,
               CASE WHEN ph.symbol IS NOT NULL THEN 1 ELSE 0 END AS still_held
        FROM portfolio_transactions t
        LEFT JOIN stocks s ON s.symbol = t.symbol
        LEFT JOIN portfolio_holdings ph ON ph.symbol = t.symbol
        WHERE t.symbol IS NOT NULL
          AND t.action IN ('SELL', 'TRIM', 'REMOVE')
          AND t.shares_delta < 0
          {where_cutoff}
        ORDER BY t.created_at DESC, t.id DESC
        """,
        params,
    ).fetchall()

    trades: List[Dict[str, Any]] = []
    winners_count = 0
    losers_count = 0
    breakeven_count = 0
    total_realized_pnl = 0.0
    gross_wins = 0.0
    gross_losses = 0.0
    win_pcts: List[float] = []
    loss_pcts: List[float] = []
    held_days_list: List[int] = []
    good_exits_count = 0
    left_on_table_count = 0
    net_exit_timing_dollars = 0.0
    reentry_count = 0
    tag_buckets: Dict[str, List[Dict[str, Any]]] = {}

    for r in exit_rows:
        tx_id = int(r["id"])
        sym = str(r["symbol"]).upper()
        shares_sold = round(abs(float(r["shares_delta"] or 0.0)), 6)
        exit_px = round(float(r["exit_price"]), 4) if r["exit_price"] is not None else None
        realized = round(float(r["realized_pnl"]), 2) if r["realized_pnl"] is not None else None
        cur_px = round(float(r["current_price"]), 4) if r["current_price"] is not None else None
        still_held = bool(r["still_held"])
        proceeds = round(exit_px * shares_sold, 2) if (exit_px is not None and shares_sold > 0) else None

        if exit_px is not None and realized is not None and shares_sold > 0:
            entry_px: Optional[float] = round(exit_px - (realized / shares_sold), 4)
            if entry_px <= 0:
                entry_px = fallback_entry_by_tx.get(tx_id)
        else:
            entry_px = fallback_entry_by_tx.get(tx_id)

        cost_basis = round(entry_px * shares_sold, 2) if (entry_px is not None and entry_px > 0 and shares_sold > 0) else None
        ret_pct: Optional[float] = None
        if realized is not None and cost_basis is not None and cost_basis > 0:
            ret_pct = round(realized / cost_basis, 4)

        if realized is not None:
            total_realized_pnl += realized
            if realized > 0.005:
                winners_count += 1
                gross_wins += realized
                if ret_pct is not None:
                    win_pcts.append(ret_pct)
            elif realized < -0.005:
                losers_count += 1
                gross_losses += abs(realized)
                if ret_pct is not None:
                    loss_pcts.append(ret_pct)
            else:
                breakeven_count += 1

        days_held = days_held_by_tx.get(tx_id)
        if days_held is not None:
            held_days_list.append(days_held)

        since_sold_pct: Optional[float] = None
        since_sold_impact: Optional[float] = None
        exit_verdict: Optional[str] = None
        if cur_px is not None and cur_px > 0 and exit_px is not None and exit_px > 0:
            since_sold_pct = round((cur_px - exit_px) / exit_px, 4)
            since_sold_impact = round((cur_px - exit_px) * shares_sold, 2)
            # Positive net_exit_timing_dollars means selling higher saved vs holding until now
            net_exit_timing_dollars += round((exit_px - cur_px) * shares_sold, 2)
            if since_sold_pct <= -0.02:
                exit_verdict = "Good Exit"
                good_exits_count += 1
            elif since_sold_pct >= 0.05:
                exit_verdict = "Left on Table"
                left_on_table_count += 1
            else:
                exit_verdict = "Flat Since Exit"

        m_bear = float(r["model_bear_target"]) if r["model_bear_target"] is not None else None
        m_base = float(r["model_base_target"]) if r["model_base_target"] is not None else None
        comp_score = float(r["composite_score"]) if r["composite_score"] is not None else None
        rsi = float(r["rsi_14"]) if r["rsi_14"] is not None else None

        reentry_badge: Optional[str] = None
        if not still_held and cur_px is not None and cur_px > 0:
            if m_bear is not None and m_bear > 0 and cur_px <= m_bear * 1.03:
                reentry_badge = "At Model Bear"
            elif since_sold_pct is not None and since_sold_pct <= -0.10 and (comp_score or 0) >= 65:
                reentry_badge = "Pullback Re-Entry"
            elif rsi is not None and rsi <= 35 and (comp_score or 0) >= 60:
                reentry_badge = "Oversold Watch"
        if reentry_badge:
            reentry_count += 1

        tag_str = str(r["exit_tag"] or "").strip()
        trade_obj = {
            "tx_id": tx_id,
            "symbol": sym,
            "name": r["name"],
            "sector": r["sector"],
            "action": str(r["action"]).upper(),
            "closed_at": str(r["created_at"]),
            "shares_sold": shares_sold,
            "entry_price": entry_px,
            "exit_price": exit_px,
            "cost_basis": cost_basis,
            "proceeds": proceeds,
            "realized_pnl": realized,
            "realized_return_pct": ret_pct,
            "days_held": days_held,
            "still_held": still_held,
            "current_price": cur_px,
            "since_sold_pct": since_sold_pct,
            "since_sold_dollar_impact": since_sold_impact,
            "exit_verdict": exit_verdict,
            "reentry_badge": reentry_badge,
            "composite_score": comp_score,
            "model_base_target": m_base,
            "model_bear_target": m_bear,
            "exit_tag": tag_str,
            "notes": r["notes"] or "",
        }
        trades.append(trade_obj)

        bucket_tag = tag_str or "Untagged"
        tag_buckets.setdefault(bucket_tag, []).append(trade_obj)

    decided = winners_count + losers_count
    win_rate_pct = round(winners_count / decided, 4) if decided > 0 else None
    profit_factor = round(gross_wins / gross_losses, 2) if gross_losses > 0 else (99.99 if gross_wins > 0 else None)
    avg_winner_pct = round(sum(win_pcts) / len(win_pcts), 4) if win_pcts else None
    avg_loser_pct = round(sum(loss_pcts) / len(loss_pcts), 4) if loss_pcts else None
    avg_days_held = round(sum(held_days_list) / len(held_days_list), 1) if held_days_list else None

    by_exit_tag: List[Dict[str, Any]] = []
    for t_name, items in tag_buckets.items():
        w = sum(1 for x in items if (x["realized_pnl"] or 0) > 0.005)
        l = sum(1 for x in items if (x["realized_pnl"] or 0) < -0.005)
        d = w + l
        since_vals = [x["since_sold_pct"] for x in items if x["since_sold_pct"] is not None]
        by_exit_tag.append({
            "tag": t_name,
            "count": len(items),
            "winners": w,
            "losers": l,
            "win_rate_pct": round(w / d, 4) if d > 0 else None,
            "total_realized_pnl": round(sum((x["realized_pnl"] or 0.0) for x in items), 2),
            "avg_since_sold_pct": round(sum(since_vals) / len(since_vals), 4) if since_vals else None,
        })
    by_exit_tag.sort(key=lambda x: (-x["count"], -abs(x["total_realized_pnl"])))

    return {
        "timeframe": tf,
        "trade_count": len(trades),
        "winners_count": winners_count,
        "losers_count": losers_count,
        "breakeven_count": breakeven_count,
        "win_rate_pct": win_rate_pct,
        "total_realized_pnl": round(total_realized_pnl, 2),
        "gross_wins": round(gross_wins, 2),
        "gross_losses": round(gross_losses, 2),
        "profit_factor": profit_factor,
        "avg_winner_pct": avg_winner_pct,
        "avg_loser_pct": avg_loser_pct,
        "avg_days_held": avg_days_held,
        "good_exits_count": good_exits_count,
        "left_on_table_count": left_on_table_count,
        "net_exit_timing_dollars": round(net_exit_timing_dollars, 2),
        "reentry_count": reentry_count,
        "by_exit_tag": by_exit_tag,
        "trades": trades,
    }

def _max_drawdown_pct(values: List[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    peak = values[0]
    worst_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (v - peak) / peak
            if dd < worst_dd:
                worst_dd = dd
    return round(worst_dd * 100.0, 2)


def get_portfolio_history(
    conn: sqlite3.Connection,
    period: str = "3M",
    mode: str = "auto",
) -> Dict[str, Any]:
    p_upper = (period or "3M").strip().upper()
    if p_upper not in ("1M", "3M", "6M", "1Y", "3Y", "ALL"):
        p_upper = "3M"
    m_clean = (mode or "auto").strip().lower()
    if m_clean not in ("auto", "snapshots", "backfill"):
        m_clean = "auto"

    days_map = {"1M": 32, "3M": 95, "6M": 185, "1Y": 366, "3Y": 1100, "ALL": 3650}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days_map[p_upper])).strftime("%Y-%m-%d")
    now_iso = datetime.now(timezone.utc).isoformat()

    summary = _pf().get_portfolio_summary(conn)
    if summary["holdings"] or summary["cash"] > 0:
        _pf().record_portfolio_snapshot(conn, summary=summary, commit=True)

    snap_rows = conn.execute(
        """
        SELECT date, total_value, equities_value, cash, spy_close
        FROM portfolio_snapshots
        WHERE date >= ?
        ORDER BY date ASC
        """,
        (cutoff,),
    ).fetchall()
    total_snap_count = conn.execute("SELECT COUNT(*) AS cnt FROM portfolio_snapshots").fetchone()["cnt"]

    use_snapshots = (m_clean == "snapshots") or (m_clean == "auto" and len(snap_rows) >= 5)
    if use_snapshots and snap_rows:
        base_val = float(snap_rows[0]["total_value"] or 0.0)
        base_spy = next((float(r["spy_close"]) for r in snap_rows if r["spy_close"]), None)
        points: List[Dict[str, Any]] = []
        vals: List[float] = []
        for r in snap_rows:
            tv = round(float(r["total_value"] or 0.0), 2)
            eq = round(float(r["equities_value"] or 0.0), 2)
            ca = round(float(r["cash"] or 0.0), 2)
            vals.append(tv)
            p_ret = round(((tv - base_val) / base_val) * 100.0, 2) if base_val > 0 else 0.0
            spy_ret = (
                round(((float(r["spy_close"]) - base_spy) / base_spy) * 100.0, 2)
                if (base_spy and base_spy > 0 and r["spy_close"])
                else None
            )
            points.append(
                {
                    "date": r["date"],
                    "total_value": tv,
                    "equities_value": eq,
                    "cash": ca,
                    "portfolio_return_pct": p_ret,
                    "spy_return_pct": spy_ret,
                    "source": "snapshots",
                }
            )
        p_total_ret = points[-1]["portfolio_return_pct"] if points else None
        s_total_ret = points[-1]["spy_return_pct"] if points else None
        alpha = round(p_total_ret - s_total_ret, 2) if (p_total_ret is not None and s_total_ret is not None) else None
        return {
            "period": p_upper,
            "mode": "snapshots",
            "points": points,
            "portfolio_return_pct": p_total_ret,
            "spy_return_pct": s_total_ret,
            "alpha_vs_spy_pct": alpha,
            "max_drawdown_pct": _max_drawdown_pct(vals),
            "twr_pct": _compute_twr_for_history(conn, points)[0],
            "mwr_irr_pct": _compute_twr_for_history(conn, points)[1],
            "net_external_cash_flow": _compute_twr_for_history(conn, points)[2],
            "snapshot_count": int(total_snap_count or 0),
            "updated_at": now_iso,
        }

    # Backfill mode using current holdings & cash against cached daily closes + SPY benchmark
    from .charts import fetch_chart_series

    h_rows = conn.execute(
        """
        SELECT h.symbol, h.shares, COALESCE(s.yahoo_symbol, h.symbol) AS yahoo_symbol
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON s.symbol = h.symbol
        ORDER BY h.shares * COALESCE(s.price, h.avg_cost) DESC
        LIMIT 15
        """
    ).fetchall()
    cash = float(summary["cash"])

    if not h_rows:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pts = (
            [
                {
                    "date": today,
                    "total_value": round(cash, 2),
                    "equities_value": 0.0,
                    "cash": round(cash, 2),
                    "portfolio_return_pct": 0.0,
                    "spy_return_pct": 0.0,
                    "source": "backfill",
                }
            ]
            if cash > 0
            else []
        )
        return {
            "period": p_upper,
            "mode": "backfill",
            "points": pts,
            "portfolio_return_pct": 0.0 if pts else None,
            "spy_return_pct": 0.0 if pts else None,
            "alpha_vs_spy_pct": 0.0 if pts else None,
            "max_drawdown_pct": 0.0 if pts else None,
            "snapshot_count": int(total_snap_count or 0),
            "updated_at": now_iso,
        }

    fetch_targets: List[Tuple[str, str]] = [("__SPY__", "SPY")] + [
        (str(r["symbol"]).upper(), str(r["yahoo_symbol"] or r["symbol"]).upper()) for r in h_rows
    ]
    closes_by_sym: Dict[str, Dict[str, float]] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(fetch_chart_series, ysym, p_upper): sym for sym, ysym in fetch_targets}
        for fut, sym in futs.items():
            try:
                res = fut.result()
                closes_by_sym[sym] = {
                    str(c["time"])[:10]: float(c["close"])
                    for c in (res.get("candles") or [])
                    if c.get("time") and c.get("close") is not None and float(c["close"]) > 0
                }
            except Exception:
                closes_by_sym[sym] = {}

    spy_dates = sorted(closes_by_sym.get("__SPY__", {}).keys())
    if not spy_dates:
        all_dts = sorted({dt for dmap in closes_by_sym.values() for dt in dmap.keys()})
        spy_dates = all_dts

    if not spy_dates:
        return {
            "period": p_upper,
            "mode": "backfill",
            "points": [],
            "portfolio_return_pct": None,
            "spy_return_pct": None,
            "alpha_vs_spy_pct": None,
            "max_drawdown_pct": None,
            "snapshot_count": int(total_snap_count or 0),
            "updated_at": now_iso,
        }

    # Precompute earliest known close & forward-filled daily closes per holding
    shares_map = {str(r["symbol"]).upper(): float(r["shares"]) for r in h_rows}
    last_known: Dict[str, float] = {}
    first_known: Dict[str, float] = {}
    for sym in shares_map:
        dmap = closes_by_sym.get(sym, {})
        if dmap:
            first_known[sym] = dmap[min(dmap.keys())]

    raw_pts: List[Dict[str, Any]] = []
    spy_map = closes_by_sym.get("__SPY__", {})
    last_spy: Optional[float] = None
    first_spy: Optional[float] = None
    if spy_map:
        first_spy = spy_map[min(spy_map.keys())]

    for dt in spy_dates:
        eq_val = 0.0
        for sym, sh in shares_map.items():
            dmap = closes_by_sym.get(sym, {})
            if dt in dmap:
                last_known[sym] = dmap[dt]
            px = last_known.get(sym) or first_known.get(sym)
            if px is not None:
                eq_val += sh * px
        if dt in spy_map:
            last_spy = spy_map[dt]
        tv = round(eq_val + cash, 2)
        raw_pts.append(
            {
                "date": dt,
                "total_value": tv,
                "equities_value": round(eq_val, 2),
                "cash": round(cash, 2),
                "spy_close": last_spy or first_spy,
            }
        )

    base_val = raw_pts[0]["total_value"] if raw_pts else 0.0
    base_spy = raw_pts[0].get("spy_close") if raw_pts else None
    points = []
    vals = []
    for rp in raw_pts:
        tv = rp["total_value"]
        vals.append(tv)
        p_ret = round(((tv - base_val) / base_val) * 100.0, 2) if base_val > 0 else 0.0
        sc = rp.get("spy_close")
        s_ret = round(((sc - base_spy) / base_spy) * 100.0, 2) if (base_spy and base_spy > 0 and sc) else None
        points.append(
            {
                "date": rp["date"],
                "total_value": tv,
                "equities_value": rp["equities_value"],
                "cash": rp["cash"],
                "portfolio_return_pct": p_ret,
                "spy_return_pct": s_ret,
                "source": "backfill",
            }
        )

    p_total_ret = points[-1]["portfolio_return_pct"] if points else None
    s_total_ret = points[-1]["spy_return_pct"] if points else None
    alpha = round(p_total_ret - s_total_ret, 2) if (p_total_ret is not None and s_total_ret is not None) else None
    twr_pct, mwr_pct, net_cf = _compute_twr_for_history(conn, points)
    return {
        "period": p_upper,
        "mode": "backfill",
        "points": points,
        "portfolio_return_pct": p_total_ret,
        "spy_return_pct": s_total_ret,
        "alpha_vs_spy_pct": alpha,
        "max_drawdown_pct": _max_drawdown_pct(vals),
        "twr_pct": twr_pct,
        "mwr_irr_pct": mwr_pct,
        "net_external_cash_flow": net_cf,
        "snapshot_count": int(total_snap_count or 0),
        "updated_at": now_iso,
    }


def compute_twr_pct(
    points: List[Dict[str, Any]],
    cash_flows_by_date: Dict[str, float],
) -> Optional[float]:
    """Chain-link sub-period returns adjusted for external cash flows (deposits/withdrawals)."""
    if len(points) < 2:
        return None
    growth = 1.0
    used_steps = 0
    for idx in range(1, len(points)):
        prev_v = float(points[idx - 1].get("total_value") or 0.0)
        cur_v = float(points[idx].get("total_value") or 0.0)
        dt = str(points[idx].get("date") or "")[:10]
        cf = float(cash_flows_by_date.get(dt) or 0.0)
        if prev_v <= 0:
            continue
        sub_ret = (cur_v - cf) / prev_v
        if sub_ret <= -0.99 or sub_ret > 10.0:
            continue
        growth *= sub_ret
        used_steps += 1
    if used_steps == 0:
        return None
    return round((growth - 1.0) * 100.0, 2)


def compute_mwr_irr_pct(
    points: List[Dict[str, Any]],
    cash_flows_by_date: Dict[str, float],
) -> Optional[float]:
    """Compute money-weighted return (XIRR, annualized when span >= 14 days)."""
    if len(points) < 2:
        return None
    try:
        d0 = date.fromisoformat(str(points[0]["date"])[:10])
        d_end = date.fromisoformat(str(points[-1]["date"])[:10])
    except Exception:
        return None
    span_days = (d_end - d0).days
    start_val = float(points[0].get("total_value") or 0.0)
    end_val = float(points[-1].get("total_value") or 0.0)
    if start_val <= 0 or span_days <= 0:
        return None

    flows: List[Tuple[float, float]] = [(0.0, -start_val)]
    for dt_s, cf in sorted(cash_flows_by_date.items()):
        try:
            d_cf = date.fromisoformat(dt_s[:10])
        except Exception:
            continue
        if d0 < d_cf <= d_end and abs(cf) > 1e-6:
            flows.append(((d_cf - d0).days / 365.25, -float(cf)))
    flows.append((span_days / 365.25, end_val))

    if span_days < 14:
        # Short window: return simple modified Dietz period % instead of wild annualized XIRR
        net_cf = sum(-cf for t, cf in flows[1:-1])
        denom = start_val + 0.5 * net_cf
        if denom <= 0:
            return None
        return round(((end_val - start_val - net_cf) / denom) * 100.0, 2)

    def _npv(rate: float) -> float:
        total = 0.0
        for t, cf in flows:
            total += cf / ((1.0 + rate) ** t)
        return total

    lo, hi = -0.95, 10.0
    f_lo, f_hi = _npv(lo), _npv(hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        f_mid = _npv(mid)
        if abs(f_mid) < 1e-6 or abs(hi - lo) < 1e-7:
            return round(mid * 100.0, 2)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return round(0.5 * (lo + hi) * 100.0, 2)


def _compute_twr_for_history(
    conn: sqlite3.Connection,
    points: List[Dict[str, Any]],
) -> Tuple[Optional[float], Optional[float], float]:
    if not points:
        return None, None, 0.0
    d_start = str(points[0]["date"])[:10]
    d_end = str(points[-1]["date"])[:10]
    cf_by_date: Dict[str, float] = {}
    net_cf = 0.0
    try:
        rows = conn.execute(
            """
            SELECT SUBSTR(created_at, 1, 10) AS dt, action, cash_delta
            FROM portfolio_transactions
            WHERE UPPER(action) IN ('DEPOSIT', 'WITHDRAW', 'WITHDRAWAL', 'CASH_IN', 'CASH_OUT')
              AND SUBSTR(created_at, 1, 10) > ?
              AND SUBSTR(created_at, 1, 10) <= ?
            """,
            (d_start, d_end),
        ).fetchall()
        for r in rows:
            dt = str(r["dt"] or "")[:10]
            delta = float(r["cash_delta"] or 0.0)
            cf_by_date[dt] = cf_by_date.get(dt, 0.0) + delta
            net_cf += delta
    except Exception:
        pass
    return compute_twr_pct(points, cf_by_date), compute_mwr_irr_pct(points, cf_by_date), round(net_cf, 2)

# Built-in approximate look-through weights (%) for major US ETFs
_ETF_LOOKTHROUGH_MAP: Dict[str, Dict[str, Any]] = {
    "SPY": {"name": "SPDR S&P 500 ETF", "holdings": {"AAPL": ("Apple", 7.0, "Technology"), "MSFT": ("Microsoft", 6.5, "Technology"), "NVDA": ("NVIDIA", 6.2, "Technology"), "AMZN": ("Amazon", 3.8, "Consumer Cyclical"), "META": ("Meta", 2.5, "Communication Services"), "GOOGL": ("Alphabet", 2.1, "Communication Services"), "AVGO": ("Broadcom", 1.8, "Technology"), "BRK.B": ("Berkshire Hathaway", 1.7, "Financial Services"), "TSLA": ("Tesla", 1.6, "Consumer Cyclical"), "JPM": ("JPMorgan Chase", 1.5, "Financial Services")}},
    "VOO": {"name": "Vanguard S&P 500 ETF", "holdings": {"AAPL": ("Apple", 7.0, "Technology"), "MSFT": ("Microsoft", 6.5, "Technology"), "NVDA": ("NVIDIA", 6.2, "Technology"), "AMZN": ("Amazon", 3.8, "Consumer Cyclical"), "META": ("Meta", 2.5, "Communication Services"), "GOOGL": ("Alphabet", 2.1, "Communication Services"), "AVGO": ("Broadcom", 1.8, "Technology"), "BRK.B": ("Berkshire Hathaway", 1.7, "Financial Services"), "TSLA": ("Tesla", 1.6, "Consumer Cyclical"), "JPM": ("JPMorgan Chase", 1.5, "Financial Services")}},
    "IVV": {"name": "iShares Core S&P 500 ETF", "holdings": {"AAPL": ("Apple", 7.0, "Technology"), "MSFT": ("Microsoft", 6.5, "Technology"), "NVDA": ("NVIDIA", 6.2, "Technology"), "AMZN": ("Amazon", 3.8, "Consumer Cyclical"), "META": ("Meta", 2.5, "Communication Services"), "GOOGL": ("Alphabet", 2.1, "Communication Services"), "AVGO": ("Broadcom", 1.8, "Technology"), "BRK.B": ("Berkshire Hathaway", 1.7, "Financial Services"), "TSLA": ("Tesla", 1.6, "Consumer Cyclical"), "JPM": ("JPMorgan Chase", 1.5, "Financial Services")}},
    "VTI": {"name": "Vanguard Total Stock Market ETF", "holdings": {"AAPL": ("Apple", 6.2, "Technology"), "MSFT": ("Microsoft", 5.8, "Technology"), "NVDA": ("NVIDIA", 5.5, "Technology"), "AMZN": ("Amazon", 3.4, "Consumer Cyclical"), "META": ("Meta", 2.2, "Communication Services"), "GOOGL": ("Alphabet", 1.9, "Communication Services"), "AVGO": ("Broadcom", 1.6, "Technology"), "BRK.B": ("Berkshire Hathaway", 1.5, "Financial Services"), "TSLA": ("Tesla", 1.4, "Consumer Cyclical"), "JPM": ("JPMorgan Chase", 1.3, "Financial Services")}},
    "QQQ": {"name": "Invesco QQQ Trust", "holdings": {"AAPL": ("Apple", 9.0, "Technology"), "MSFT": ("Microsoft", 8.2, "Technology"), "NVDA": ("NVIDIA", 8.1, "Technology"), "AVGO": ("Broadcom", 5.0, "Technology"), "AMZN": ("Amazon", 5.4, "Consumer Cyclical"), "META": ("Meta", 4.6, "Communication Services"), "COST": ("Costco", 2.8, "Consumer Defensive"), "TSLA": ("Tesla", 3.2, "Consumer Cyclical"), "NFLX": ("Netflix", 2.4, "Communication Services"), "GOOGL": ("Alphabet", 2.6, "Communication Services")}},
    "QQQM": {"name": "Invesco Nasdaq 100 ETF", "holdings": {"AAPL": ("Apple", 9.0, "Technology"), "MSFT": ("Microsoft", 8.2, "Technology"), "NVDA": ("NVIDIA", 8.1, "Technology"), "AVGO": ("Broadcom", 5.0, "Technology"), "AMZN": ("Amazon", 5.4, "Consumer Cyclical"), "META": ("Meta", 4.6, "Communication Services"), "COST": ("Costco", 2.8, "Consumer Defensive"), "TSLA": ("Tesla", 3.2, "Consumer Cyclical"), "NFLX": ("Netflix", 2.4, "Communication Services"), "GOOGL": ("Alphabet", 2.6, "Communication Services")}},
    "XLK": {"name": "Technology Select Sector SPDR", "holdings": {"MSFT": ("Microsoft", 21.0, "Technology"), "AAPL": ("Apple", 20.5, "Technology"), "NVDA": ("NVIDIA", 19.5, "Technology"), "AVGO": ("Broadcom", 4.8, "Technology"), "CRM": ("Salesforce", 2.8, "Technology"), "ORCL": ("Oracle", 2.7, "Technology"), "AMD": ("AMD", 2.5, "Technology"), "ADBE": ("Adobe", 2.2, "Technology")}},
    "VGT": {"name": "Vanguard Info Tech ETF", "holdings": {"AAPL": ("Apple", 16.5, "Technology"), "MSFT": ("Microsoft", 15.0, "Technology"), "NVDA": ("NVIDIA", 14.2, "Technology"), "AVGO": ("Broadcom", 4.6, "Technology"), "CRM": ("Salesforce", 2.2, "Technology"), "ORCL": ("Oracle", 2.1, "Technology"), "AMD": ("AMD", 2.0, "Technology")}},
    "SOXX": {"name": "iShares Semiconductor ETF", "holdings": {"AVGO": ("Broadcom", 8.8, "Technology"), "NVDA": ("NVIDIA", 8.5, "Technology"), "AMD": ("AMD", 7.8, "Technology"), "QCOM": ("Qualcomm", 7.2, "Technology"), "TXN": ("Texas Instruments", 6.5, "Technology"), "MU": ("Micron", 5.5, "Technology"), "INTC": ("Intel", 4.2, "Technology"), "AMAT": ("Applied Materials", 4.1, "Technology")}},
    "SMH": {"name": "VanEck Semiconductor ETF", "holdings": {"NVDA": ("NVIDIA", 20.0, "Technology"), "TSM": ("TSMC", 12.5, "Technology"), "AVGO": ("Broadcom", 8.5, "Technology"), "AMD": ("AMD", 5.2, "Technology"), "ASML": ("ASML", 4.8, "Technology"), "QCOM": ("Qualcomm", 4.6, "Technology"), "MU": ("Micron", 4.5, "Technology")}},
    "SCHD": {"name": "Schwab U.S. Dividend Equity ETF", "holdings": {"ABBV": ("AbbVie", 4.5, "Healthcare"), "HD": ("Home Depot", 4.3, "Consumer Cyclical"), "BLK": ("BlackRock", 4.2, "Financial Services"), "KO": ("Coca-Cola", 4.1, "Consumer Defensive"), "TXN": ("Texas Instruments", 4.0, "Technology"), "CSCO": ("Cisco", 3.9, "Technology"), "PEP": ("PepsiCo", 3.8, "Consumer Defensive"), "CVX": ("Chevron", 3.7, "Energy")}},
    "DIA": {"name": "SPDR Dow Jones Industrial ETF", "holdings": {"GS": ("Goldman Sachs", 8.5, "Financial Services"), "UNH": ("UnitedHealth", 7.5, "Healthcare"), "MSFT": ("Microsoft", 6.8, "Technology"), "HD": ("Home Depot", 6.0, "Consumer Cyclical"), "CAT": ("Caterpillar", 5.6, "Industrials"), "SHW": ("Sherwin-Williams", 5.2, "Basic Materials"), "V": ("Visa", 4.8, "Financial Services")}},
    "XLF": {"name": "Financial Select Sector SPDR", "holdings": {"BRK.B": ("Berkshire Hathaway", 13.5, "Financial Services"), "JPM": ("JPMorgan Chase", 10.5, "Financial Services"), "V": ("Visa", 8.0, "Financial Services"), "MA": ("Mastercard", 6.5, "Financial Services"), "BAC": ("Bank of America", 4.5, "Financial Services"), "WFC": ("Wells Fargo", 3.8, "Financial Services")}},
    "XLV": {"name": "Health Care Select Sector SPDR", "holdings": {"LLY": ("Eli Lilly", 12.5, "Healthcare"), "UNH": ("UnitedHealth", 9.5, "Healthcare"), "JNJ": ("Johnson & Johnson", 7.2, "Healthcare"), "ABBV": ("AbbVie", 6.2, "Healthcare"), "MRK": ("Merck", 5.2, "Healthcare"), "TMO": ("Thermo Fisher", 4.5, "Healthcare")}},
    "XLE": {"name": "Energy Select Sector SPDR", "holdings": {"XOM": ("Exxon Mobil", 23.0, "Energy"), "CVX": ("Chevron", 15.5, "Energy"), "COP": ("ConocoPhillips", 7.5, "Energy"), "EOG": ("EOG Resources", 5.0, "Energy"), "SLB": ("Schlumberger", 4.5, "Energy")}},
}


def get_portfolio_xray(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Compute ETF look-through combined stock/sector exposure and overlap warnings."""
    summary = _pf().get_portfolio_summary(conn)
    total_val = float(summary.get("total_value") or 0.0)
    holdings = summary.get("holdings") or []

    combined_stocks: Dict[str, Dict[str, Any]] = {}
    combined_sectors: Dict[str, Dict[str, Any]] = {}
    etfs_analyzed: List[Dict[str, Any]] = []

    def _touch_stock(sym: str, name: str, sector: str, direct_pct: float, indirect_pct: float, src: str) -> None:
        entry = combined_stocks.setdefault(
            sym,
            {
                "symbol": sym,
                "name": name or sym,
                "sector": sector or "Other",
                "direct_pct": 0.0,
                "etf_indirect_pct": 0.0,
                "sources": set(),
            },
        )
        entry["direct_pct"] += direct_pct
        entry["etf_indirect_pct"] += indirect_pct
        if name and entry["name"] == sym:
            entry["name"] = name
        if sector and entry["sector"] == "Other":
            entry["sector"] = sector
        entry["sources"].add(src)

    def _touch_sector(sector: str, direct_pct: float, indirect_pct: float) -> None:
        key = sector or "Other"
        se = combined_sectors.setdefault(
            key, {"sector": key, "direct_pct": 0.0, "etf_indirect_pct": 0.0}
        )
        se["direct_pct"] += direct_pct
        se["etf_indirect_pct"] += indirect_pct

    for h in holdings:
        sym = str(h.get("symbol") or "").upper()
        val = float(h.get("market_value") or 0.0)
        w_pct = (val / total_val * 100.0) if total_val > 0 else 0.0
        name = str(h.get("name") or sym)
        sector = str(h.get("sector") or "Other")

        etf_info = _ETF_LOOKTHROUGH_MAP.get(sym)
        if etf_info:
            covered = 0.0
            for c_sym, (c_name, c_wt, c_sec) in etf_info["holdings"].items():
                covered += float(c_wt)
                ind_pct = w_pct * (float(c_wt) / 100.0)
                _touch_stock(c_sym, c_name, c_sec, 0.0, ind_pct, f"via {sym}")
                _touch_sector(c_sec, 0.0, ind_pct)
            rem = max(0.0, 100.0 - covered)
            if rem > 0.1:
                _touch_sector("ETF Other / Unmapped", 0.0, w_pct * (rem / 100.0))
            etfs_analyzed.append(
                {
                    "symbol": sym,
                    "name": etf_info["name"],
                    "portfolio_weight_pct": round(w_pct, 2),
                    "value_usd": round(val, 2),
                    "lookthrough_coverage_pct": round(min(100.0, covered), 1),
                    "top_holdings_count": len(etf_info["holdings"]),
                }
            )
        else:
            _touch_stock(sym, name, sector, w_pct, 0.0, "Direct")
            _touch_sector(sector, w_pct, 0.0)

    stocks_list = []
    overlap_warnings: List[Dict[str, Any]] = []
    for entry in combined_stocks.values():
        d_pct = round(entry["direct_pct"], 2)
        i_pct = round(entry["etf_indirect_pct"], 2)
        t_pct = round(d_pct + i_pct, 2)
        row = {
            "symbol": entry["symbol"],
            "name": entry["name"],
            "sector": entry["sector"],
            "direct_pct": d_pct,
            "etf_indirect_pct": i_pct,
            "total_pct": t_pct,
            "total_usd": round(total_val * (t_pct / 100.0), 2),
            "sources": sorted(entry["sources"]),
        }
        stocks_list.append(row)
        if t_pct >= 10.0:
            overlap_warnings.append(
                {
                    "symbol": row["symbol"],
                    "severity": "high" if t_pct >= 15.0 else "medium",
                    "message": f"{row['symbol']} true combined exposure is {t_pct:.1f}% ({d_pct:.1f}% direct + {i_pct:.1f}% via ETFs).",
                }
            )
        elif d_pct >= 1.0 and i_pct >= 0.5:
            overlap_warnings.append(
                {
                    "symbol": row["symbol"],
                    "severity": "low",
                    "message": f"{row['symbol']} overlaps direct ({d_pct:.1f}%) and ETF ({i_pct:.1f}%) holdings.",
                }
            )

    stocks_list.sort(key=lambda x: -x["total_pct"])
    sectors_list = sorted(
        [
            {
                "sector": se["sector"],
                "direct_pct": round(se["direct_pct"], 2),
                "etf_indirect_pct": round(se["etf_indirect_pct"], 2),
                "total_pct": round(se["direct_pct"] + se["etf_indirect_pct"], 2),
            }
            for se in combined_sectors.values()
        ],
        key=lambda x: -x["total_pct"],
    )
    return {
        "total_value": round(total_val, 2),
        "etfs_analyzed": etfs_analyzed,
        "combined_top_stocks": stocks_list[:15],
        "combined_sectors": sectors_list,
        "overlap_warnings": overlap_warnings,
    }


def _pearson_corr(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    if n < 10 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    if dx <= 1e-12 or dy <= 1e-12:
        return None
    return round(max(-1.0, min(1.0, num / math.sqrt(dx * dy))), 2)


def get_portfolio_correlation(
    conn: sqlite3.Connection,
    lookback_days: int = 90,
) -> Dict[str, Any]:
    from .charts import fetch_chart_series

    lb = max(20, min(int(lookback_days or 90), 252))
    now_iso = datetime.now(timezone.utc).isoformat()
    h_rows = conn.execute(
        """
        SELECT h.symbol, COALESCE(s.yahoo_symbol, h.symbol) AS yahoo_symbol
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON s.symbol = h.symbol
        ORDER BY h.shares * COALESCE(s.price, h.avg_cost) DESC
        LIMIT 12
        """
    ).fetchall()
    symbols = [str(r["symbol"]).upper() for r in h_rows]
    if len(symbols) < 2:
        return {
            "symbols": symbols,
            "matrix": [[1.0]] if symbols else [],
            "pairs": [],
            "high_overlap_pairs": [],
            "lookback_days": lb,
            "updated_at": now_iso,
        }

    ret_by_sym: Dict[str, Dict[str, float]] = {}
    targets = [(str(r["symbol"]).upper(), str(r["yahoo_symbol"] or r["symbol"]).upper()) for r in h_rows]
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(fetch_chart_series, ysym, "6M"): sym for sym, ysym in targets}
        for fut, sym in futs.items():
            try:
                res = fut.result()
                candles = [
                    (str(c["time"])[:10], float(c["close"]))
                    for c in (res.get("candles") or [])
                    if c.get("time") and c.get("close") is not None and float(c["close"]) > 0
                ]
                candles.sort(key=lambda x: x[0])
                rets: Dict[str, float] = {}
                for idx in range(1, len(candles)):
                    prev_c = candles[idx - 1][1]
                    cur_dt, cur_c = candles[idx]
                    if prev_c > 0:
                        rets[cur_dt] = (cur_c - prev_c) / prev_c
                ret_by_sym[sym] = rets
            except Exception:
                ret_by_sym[sym] = {}

    n = len(symbols)
    matrix: List[List[Optional[float]]] = [[1.0 if i == j else None for j in range(n)] for i in range(n)]
    pairs: List[Dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            sa, sb = symbols[i], symbols[j]
            ra = ret_by_sym.get(sa, {})
            rb = ret_by_sym.get(sb, {})
            common_dts = sorted(set(ra.keys()) & set(rb.keys()))[-lb:]
            corr = _pearson_corr([ra[d] for d in common_dts], [rb[d] for d in common_dts])
            matrix[i][j] = corr
            matrix[j][i] = corr
            if corr is not None:
                pairs.append({"symbol_a": sa, "symbol_b": sb, "correlation": corr})

    pairs.sort(key=lambda p: abs(p["correlation"]), reverse=True)
    high_overlap = [p for p in pairs if abs(p["correlation"]) >= 0.70]
    return {
        "symbols": symbols,
        "matrix": matrix,
        "pairs": pairs,
        "high_overlap_pairs": high_overlap,
        "lookback_days": lb,
        "updated_at": now_iso,
    }


def get_cached_portfolio_review(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    return _get_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY)


def generate_portfolio_review(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = _get_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY)
        if cached:
            return cached

    try:
        summary = _pf().get_portfolio_summary(conn, include_extended=True)
    except Exception:
        summary = _pf().get_portfolio_summary(conn, include_extended=False)
    if not summary["holdings"]:
        raise ValueError("Add at least one holding to run an AI Portfolio Review.")

    if not local_only:
        api_key = _require_gemini_key(conn)
    else:
        api_key = ""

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
    opening_tape_ctx: Dict[str, Any] = {}
    try:
        ov = _pf().get_markets_overview(force_refresh=False)
        s = ov.get("sentiment") or {}
        sentiment_ctx = {"score": s.get("score"), "label": s.get("sentiment")}
        opening_tape_ctx = summarize_opening_tape_for_ai(ov)
    except Exception:
        pass

    ext_movers = sorted(
        [h for h in summary["holdings"] if h.get("ext_price") is not None],
        key=lambda h: abs(float(h.get("ext_change_pct") or 0.0)),
        reverse=True,
    )[:8]
    ext_pnl_pct = summary.get("extended_pnl_pct")
    extended_hours_ctx: Dict[str, Any] = {
        "session": summary.get("extended_session"),
        "estimated_pnl_usd": summary.get("extended_pnl"),
        "estimated_pnl_pct_pts": round(float(ext_pnl_pct) * 100.0, 2) if ext_pnl_pct is not None else None,
        "quote_count": summary.get("extended_quote_count", 0),
        "movers": [
            {
                "symbol": h["symbol"],
                "ext_session": h.get("ext_session"),
                "ext_price": h.get("ext_price"),
                "ext_chg_pct_pts": (
                    round(float(h["ext_change_pct"]) * 100.0, 2)
                    if h.get("ext_change_pct") is not None
                    else None
                ),
                "ext_pnl": h.get("ext_pnl"),
            }
            for h in ext_movers
        ],
    }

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

    investor_block = format_investor_profile_prompt_block(conn, cash=summary.get("cash"))
    investor_ctx = format_investor_profile_for_ai(conn, cash=summary.get("cash"))

    macro_horizon_ctx: Dict[str, Any] = {}
    try:
        from .macro_engine import get_cached_macro_horizon

        mh = get_cached_macro_horizon(conn)
        if mh:
            macro_horizon_ctx = {
                "quadrant": mh.get("quadrant"),
                "composite_score": mh.get("composite_score"),
                "drift_label": mh.get("drift_label"),
                "action_posture": mh.get("action_posture"),
                "divergences": mh.get("divergences") or [],
                "portfolio_macro_alignment": summary.get("macro_alignment"),
            }
    except Exception:
        macro_horizon_ctx = {}

    prompt = (
        "You are an institutional equity portfolio manager performing a risk, concentration, and quality audit on a live portfolio.\n"
        "Use ONLY the holdings, sector weights, quant scores, technicals, cycle-adjusted Model Price Targets (model_upside_pct, model_asymmetry_rr, cycle_risk_level, durability_score), cached_ai_memos, watchlist candidates, opening_tape (23x5 US futures regime & drivers), extended_hours_snapshot, macro_horizon, and investor_playbook below. "
        "Respect holding sleeves ('core' = long-term compounders tolerating normal dips unless thesis/cap breaks; 'turnaround' = wider stop tolerance; 'swing' = strict stop/target discipline). "
        "Respect the Opportunistic Barbell Cash Reserve (treat the target reserve as soft/flexible for high-conviction dislocations only when cash_buffer_flexible is true, rather than forcing cash to work or chasing yield), Position Count Cap (max_holdings, naming weakest holdings to displace when near/at cap), Single-Stock Sleeve Caps (max_core_weight_pct / max_swing_weight_pct) & min floor (sub_floor_positions to scale up or consolidate), Hard No-Fly Exclusions (no_fly_exclusions), Sector Cap %, Target Beta range, and pre-tax / investment-merit scope. "
        "Explicitly flag any holding whose cached AI memo verdict is Avoid or Hold / Watch, OR whose price trades meaningfully above model_base_target (negative model_upside_pct) with Elevated/High cycle_risk_level, when assessing risks and trim_candidates. Favor positive model_upside_pct with Low/Moderate cycle risk meeting the user's buy hurdles for add_ideas. "
        "Factor macro_horizon (active quadrant, active divergences including geopolitical/energy stress, portfolio Tailwind vs. Headwind weight balance, and equity invested % vs. target band) into risks, trim_candidates, and add_ideas. "
        "Incorporate opening_tape and extended_hours_snapshot into near-term tactical risk framing, trim/add timing, and cash-buffer commentary, while treating thin extended-hours liquidity as tactical context rather than overriding fundamental quality or Model Price Target discipline.\n\n"
        f"{investor_block}\n\n"
        f"Portfolio Context:\n{json.dumps({'summary': {k: v for k, v in summary.items() if k != 'holdings'}, 'holdings': summary['holdings'], 'sector_weights_pct': sector_weights, 'investor_playbook': investor_ctx, 'macro_horizon': macro_horizon_ctx, 'market_sentiment': sentiment_ctx, 'opening_tape': opening_tape_ctx, 'extended_hours_snapshot': extended_hours_ctx, 'cached_ai_memos': cached_ai_memos, 'top_unowned_watchlist_candidates': add_candidates}, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "grade": portfolio health letter grade ("A", "A-", "B+", "B", "B-", "C+", "C", or "D")\n'
        '- "summary": concise 2-3 sentence assessment of quality, valuation/growth balance, beta, cash buffer, and diversification\n'
        '- "risks": array of 3-4 crisp bullet strings highlighting sector/single-stock concentration, high RSI, low scores, high beta, or upcoming earnings risks\n'
        '- "trim_candidates": array of 1-3 bullet strings naming over-concentrated, overbought (RSI>70), or weak-score holdings to watch/trim (or state none)\n'
        '- "add_ideas": array of 2-3 bullet strings suggesting diversification or Strong Buy watchlist candidates that complement current sector gaps\n'
        '- "action_tickers": array of 2-8 uppercase ticker symbols mentioned\n'
    )

    if local_only:
        parsed, actual_model = _pf().call_local_loaded_json(conn, prompt, temperature=0.25, timeout=90)
    else:
        parsed = _pf().call_gemini_json(api_key, prompt, temperature=0.25)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "grade": str(parsed.get("grade") or "B").strip()[:4] or "B",
        "summary": str(parsed.get("summary") or "").strip(),
        "risks": _str_list(parsed.get("risks"), 4),
        "trim_candidates": _str_list(parsed.get("trim_candidates"), 4),
        "add_ideas": _str_list(parsed.get("add_ideas"), 4),
        "action_tickers": _clean_tickers(parsed.get("action_tickers"), 8),
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai(conn, PORTFOLIO_REVIEW_CACHE_KEY, result, actual_model)
    return result
