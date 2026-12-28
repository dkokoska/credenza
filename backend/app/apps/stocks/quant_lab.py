from __future__ import annotations

from datetime import datetime, timezone
import math
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

SECTOR_ETF_MAP: Dict[str, Tuple[str, float]] = {
    "Technology": ("XLK", 31.0),
    "Financial Services": ("XLF", 13.5),
    "Healthcare": ("XLV", 11.5),
    "Consumer Cyclical": ("XLY", 10.5),
    "Communication Services": ("XLC", 9.0),
    "Industrials": ("XLI", 8.5),
    "Consumer Defensive": ("XLP", 6.0),
    "Energy": ("XLE", 3.5),
    "Utilities": ("XLU", 2.5),
    "Real Estate": ("XLRE", 2.0),
    "Basic Materials": ("XLB", 2.0),
}

_SECTOR_ALIASES = {
    "information technology": "Technology",
    "tech": "Technology",
    "financials": "Financial Services",
    "financial": "Financial Services",
    "health care": "Healthcare",
    "consumer discretionary": "Consumer Cyclical",
    "consumer staples": "Consumer Defensive",
    "materials": "Basic Materials",
    "communication": "Communication Services",
    "telecom": "Communication Services",
}

_PERIOD_TO_YF = {
    "3M": "3mo",
    "6M": "6mo",
    "1Y": "1y",
}


def _normalize_period(period: Optional[str]) -> str:
    p = str(period or "1Y").strip().upper()
    return p if p in _PERIOD_TO_YF else "1Y"


def _normalize_sector(raw: Optional[str]) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return "Technology"
    if cleaned in SECTOR_ETF_MAP:
        return cleaned
    return _SECTOR_ALIASES.get(cleaned.lower(), cleaned if cleaned in SECTOR_ETF_MAP else "Technology")


def _fetch_daily_close_series(symbols: List[str], period: str = "1Y") -> Dict[str, List[Tuple[str, float]]]:
    if os.environ.get("CREDENZA_TESTING") == "1" or not symbols:
        return {}
    try:
        import yfinance as yf
    except Exception:
        return {}

    yf_period = _PERIOD_TO_YF.get(_normalize_period(period), "1y")
    tickers = sorted({str(s).strip().upper() for s in symbols if s and str(s).strip()})
    if not tickers:
        return {}

    try:
        from .market_data import safe_yf_download

        df = safe_yf_download(
            tickers,
            period=yf_period,
            progress=False,
            auto_adjust=True,
            group_by="ticker",
        )
    except Exception:
        return {}

    if df is None or df.empty:
        return {}

    out: Dict[str, List[Tuple[str, float]]] = {}
    is_multi = hasattr(df.columns, "levels") and len(df.columns.levels) > 1
    for sym in tickers:
        try:
            sub = df[sym] if is_multi else df
            if sub is None or sub.empty:
                continue
            pts: List[Tuple[str, float]] = []
            for idx, row in sub.iterrows():
                cv = row.get("Close")
                if cv is None or cv != cv:
                    continue
                cf = float(cv)
                if cf > 0:
                    pts.append((str(idx)[:10], cf))
            if pts:
                out[sym] = sorted(pts, key=lambda x: x[0])
        except Exception:
            continue
    return out


def _fetch_shadow_ohlc_map(symbols: List[str], min_date: str) -> Dict[str, List[Dict[str, Any]]]:
    if os.environ.get("CREDENZA_TESTING") == "1" or not symbols:
        return {}
    try:
        import yfinance as yf
    except Exception:
        return {}

    tickers = sorted({str(s).strip().upper() for s in symbols if s and str(s).strip()})
    if not tickers:
        return {}

    try:
        from .market_data import safe_yf_download

        df = safe_yf_download(
            tickers,
            start=min_date,
            progress=False,
            auto_adjust=True,
            group_by="ticker",
        )
    except Exception:
        return {}

    if df is None or df.empty:
        return {}

    out: Dict[str, List[Dict[str, Any]]] = {}
    is_multi = hasattr(df.columns, "levels") and len(df.columns.levels) > 1
    for sym in tickers:
        try:
            sub = df[sym] if is_multi else df
            if sub is None or sub.empty:
                continue
            bars: List[Dict[str, Any]] = []
            for idx, row in sub.iterrows():
                cv = row.get("Close")
                if cv is None or cv != cv:
                    continue
                ov = row.get("Open", cv)
                hv = row.get("High", cv)
                lv = row.get("Low", cv)
                bars.append(
                    {
                        "date": str(idx)[:10],
                        "open": float(ov if ov == ov else cv),
                        "high": float(hv if hv == hv else cv),
                        "low": float(lv if lv == lv else cv),
                        "close": float(cv),
                    }
                )
            if bars:
                out[sym] = sorted(bars, key=lambda b: b["date"])
        except Exception:
            continue
    return out


def _series_to_returns(pts: List[Tuple[str, float]]) -> Dict[str, float]:
    rets: Dict[str, float] = {}
    ordered = sorted(pts, key=lambda x: x[0])
    for i in range(1, len(ordered)):
        prev_c = ordered[i - 1][1]
        dt, cur_c = ordered[i]
        if prev_c > 0:
            rets[dt] = (cur_c - prev_c) / prev_c
    return rets


def _extract_drawdown_episodes(dates: List[str], port_rets: List[float], top_n: int = 3) -> Tuple[Optional[float], List[Dict[str, Any]]]:
    if not port_rets:
        return None, []
    eq = 1.0
    peak_eq = 1.0
    peak_date = dates[0]
    in_dd = False
    episodes: List[Dict[str, Any]] = []
    cur_trough_eq = 1.0
    cur_trough_date = dates[0]

    for dt, r in zip(dates, port_rets):
        eq *= 1.0 + r
        if eq >= peak_eq:
            if in_dd:
                dd_pct = (cur_trough_eq - peak_eq) / peak_eq * 100.0
                if dd_pct < -0.5:
                    try:
                        dur = (datetime.strptime(dt, "%Y-%m-%d") - datetime.strptime(peak_date, "%Y-%m-%d")).days
                    except ValueError:
                        dur = 0
                    episodes.append(
                        {
                            "peak_date": peak_date,
                            "trough_date": cur_trough_date,
                            "recovery_date": dt,
                            "drawdown_pct": round(dd_pct, 2),
                            "duration_days": max(0, dur),
                        }
                    )
                in_dd = False
            peak_eq = eq
            peak_date = dt
            cur_trough_eq = eq
            cur_trough_date = dt
        else:
            in_dd = True
            if eq < cur_trough_eq:
                cur_trough_eq = eq
                cur_trough_date = dt

    if in_dd:
        dd_pct = (cur_trough_eq - peak_eq) / peak_eq * 100.0
        if dd_pct < -0.5:
            try:
                dur = (datetime.strptime(dates[-1], "%Y-%m-%d") - datetime.strptime(peak_date, "%Y-%m-%d")).days
            except ValueError:
                dur = 0
            episodes.append(
                {
                    "peak_date": peak_date,
                    "trough_date": cur_trough_date,
                    "recovery_date": None,
                    "drawdown_pct": round(dd_pct, 2),
                    "duration_days": max(0, dur),
                }
            )

    episodes.sort(key=lambda e: e["drawdown_pct"])
    max_dd = episodes[0]["drawdown_pct"] if episodes else 0.0
    return round(max_dd, 2), episodes[:top_n]


def compute_risk_xray_from_series(
    holdings_weights: List[Dict[str, Any]],
    close_series: Dict[str, List[Tuple[str, float]]],
    period: str = "1Y",
) -> Dict[str, Any]:
    """Compute signed component volatility contributions, 95% VaR/CVaR, and drawdown episodes."""
    eff_period = _normalize_period(period)
    active = [
        h for h in holdings_weights
        if float(h.get("weight_pct") or 0.0) > 0 and str(h.get("symbol") or "").upper() in close_series
    ]
    if not active:
        return {
            "period": eff_period,
            "sample_days": 0,
            "annualized_vol_pct": None,
            "var_95_daily_pct": None,
            "cvar_95_daily_pct": None,
            "sharpe_ratio": None,
            "max_drawdown_pct": None,
            "assets": [],
            "drawdown_episodes": [],
            "risk_warnings": [],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    ret_maps = {
        str(h["symbol"]).upper(): _series_to_returns(close_series[str(h["symbol"]).upper()])
        for h in active
    }
    common_dates = sorted(set.intersection(*(set(m.keys()) for m in ret_maps.values())))
    if len(common_dates) < 15:
        return {
            "period": eff_period,
            "sample_days": len(common_dates),
            "annualized_vol_pct": None,
            "var_95_daily_pct": None,
            "cvar_95_daily_pct": None,
            "sharpe_ratio": None,
            "max_drawdown_pct": None,
            "assets": [],
            "drawdown_episodes": [],
            "risk_warnings": ["Need at least 15 overlapping trading days for Risk X-Ray."],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    symbols = [str(h["symbol"]).upper() for h in active]
    weights = [float(h["weight_pct"]) / 100.0 for h in active]
    w_sum = sum(weights)
    norm_w = [w / w_sum for w in weights] if w_sum > 0 else weights

    n = len(common_dates)
    port_rets: List[float] = []
    for dt in common_dates:
        port_rets.append(sum(w * ret_maps[sym][dt] for w, sym in zip(norm_w, symbols)))

    mean_p = sum(port_rets) / n
    var_p_daily = sum((r - mean_p) ** 2 for r in port_rets) / max(1, n - 1)
    std_p_daily = math.sqrt(max(0.0, var_p_daily))
    ann_vol = std_p_daily * math.sqrt(252.0)

    ann_ret = mean_p * 252.0
    sharpe = round((ann_ret - 0.04) / ann_vol, 2) if ann_vol > 1e-8 else None

    sorted_rets = sorted(port_rets)
    cutoff_idx = max(0, int(math.floor(0.05 * len(sorted_rets))))
    var_95_daily = sorted_rets[cutoff_idx] * 100.0
    tail = [r for r in sorted_rets if r <= sorted_rets[cutoff_idx]]
    cvar_95_daily = (sum(tail) / len(tail)) * 100.0 if tail else var_95_daily

    assets: List[Dict[str, Any]] = []
    warnings: List[str] = []
    for h, sym, w in zip(active, symbols, norm_w):
        rs = [ret_maps[sym][dt] for dt in common_dates]
        mean_i = sum(rs) / n
        cov_ip_daily = sum((ri - mean_i) * (rp - mean_p) for ri, rp in zip(rs, port_rets)) / max(1, n - 1)
        std_i_ann = math.sqrt(max(0.0, sum((ri - mean_i) ** 2 for ri in rs) / max(1, n - 1))) * math.sqrt(252.0)
        rc_ann = (w * cov_ip_daily * 252.0 / ann_vol) if ann_vol > 1e-8 else 0.0
        share_pct = (rc_ann / ann_vol * 100.0) if ann_vol > 1e-8 else 0.0
        raw_wt_pct = round(w * 100.0, 2)
        if share_pct >= 25.0:
            warnings.append(f"{sym} drives {share_pct:.1f}% of portfolio volatility ({raw_wt_pct:.1f}% weight).")
        elif raw_wt_pct >= 3.0 and share_pct >= raw_wt_pct * 1.8:
            warnings.append(f"{sym} punches above its weight in risk ({share_pct:.1f}% risk vs {raw_wt_pct:.1f}% $).")
        assets.append(
            {
                "symbol": sym,
                "name": str(h.get("name") or sym),
                "weight_pct": raw_wt_pct,
                "annualized_vol_pct": round(std_i_ann * 100.0, 2),
                "risk_contribution_pct": round(rc_ann * 100.0, 2),
                "risk_share_pct": round(share_pct, 2),
                "is_hedge": share_pct < 0,
            }
        )

    assets.sort(key=lambda a: a["risk_share_pct"], reverse=True)
    max_dd, episodes = _extract_drawdown_episodes(common_dates, port_rets, top_n=3)

    return {
        "period": eff_period,
        "sample_days": n,
        "annualized_vol_pct": round(ann_vol * 100.0, 2),
        "var_95_daily_pct": round(var_95_daily, 2),
        "cvar_95_daily_pct": round(cvar_95_daily, 2),
        "sharpe_ratio": sharpe,
        "max_drawdown_pct": max_dd,
        "assets": assets,
        "drawdown_episodes": episodes,
        "risk_warnings": warnings,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def compute_portfolio_risk_xray(conn: sqlite3.Connection, period: str = "1Y") -> Dict[str, Any]:
    from .portfolio import get_portfolio_summary

    eff_period = _normalize_period(period)
    summary = get_portfolio_summary(conn)
    holdings = summary.get("holdings") or []
    symbols = [str(h["symbol"]).upper() for h in holdings if float(h.get("weight_pct") or 0.0) > 0]
    series = _fetch_daily_close_series(symbols, period=eff_period)
    return compute_risk_xray_from_series(holdings, series, period=eff_period)


def _period_total_return(pts: List[Tuple[str, float]]) -> Optional[float]:
    if not pts or len(pts) < 2:
        return None
    ordered = sorted(pts, key=lambda x: x[0])
    start_c, end_c = ordered[0][1], ordered[-1][1]
    if start_c <= 0:
        return None
    return (end_c - start_c) / start_c


def compute_brinson_from_series(
    holdings_meta: List[Dict[str, Any]],
    close_series: Dict[str, List[Tuple[str, float]]],
    period: str = "1Y",
) -> Dict[str, Any]:
    """Compute exact Brinson-Fachler attribution vs S&P 500 sector ETFs."""
    eff_period = _normalize_period(period)
    sector_etf_ret: Dict[str, float] = {}
    for sector, (etf, _) in SECTOR_ETF_MAP.items():
        r = _period_total_return(close_series.get(etf) or [])
        sector_etf_ret[sector] = r if r is not None else 0.0

    # Portfolio equity weights by sector
    eq_total = sum(float(h.get("market_value") or 0.0) for h in holdings_meta if float(h.get("market_value") or 0.0) > 0)
    if eq_total <= 0:
        return {
            "period": eff_period,
            "portfolio_return_pct": 0.0,
            "benchmark_return_pct": 0.0,
            "active_return_pct": 0.0,
            "total_allocation_pct": 0.0,
            "total_selection_pct": 0.0,
            "total_interaction_pct": 0.0,
            "sectors": [],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

    port_by_sector: Dict[str, List[Tuple[float, float]]] = {}
    for h in holdings_meta:
        mv = float(h.get("market_value") or 0.0)
        if mv <= 0:
            continue
        sym = str(h.get("symbol") or "").upper()
        sec = _normalize_sector(h.get("sector"))
        r_i = _period_total_return(close_series.get(sym) or [])
        if r_i is None:
            r_i = sector_etf_ret.get(sec, 0.0)
        port_by_sector.setdefault(sec, []).append((mv, r_i))

    bm_weights = {sec: w / 100.0 for sec, (_, w) in SECTOR_ETF_MAP.items()}
    r_bm_total = sum(bm_weights[sec] * sector_etf_ret[sec] for sec in SECTOR_ETF_MAP)

    sectors_out: List[Dict[str, Any]] = []
    tot_alloc = tot_sel = tot_inter = 0.0
    r_port_total = 0.0

    for sec, (etf, bm_w_pct) in SECTOR_ETF_MAP.items():
        w_b = bm_w_pct / 100.0
        r_b_s = sector_etf_ret[sec]
        held = port_by_sector.get(sec) or []
        sec_mv = sum(mv for mv, _ in held)
        w_p = sec_mv / eq_total
        r_p_s = (sum(mv * ri for mv, ri in held) / sec_mv) if sec_mv > 0 else r_b_s

        r_port_total += w_p * r_p_s
        alloc = (w_p - w_b) * (r_b_s - r_bm_total) * 100.0
        sel = w_b * (r_p_s - r_b_s) * 100.0
        inter = (w_p - w_b) * (r_p_s - r_b_s) * 100.0
        total_eff = alloc + sel + inter

        tot_alloc += alloc
        tot_sel += sel
        tot_inter += inter

        if w_p > 0 or w_b >= 0.02:
            sectors_out.append(
                {
                    "sector": sec,
                    "etf": etf,
                    "portfolio_weight_pct": round(w_p * 100.0, 2),
                    "benchmark_weight_pct": round(bm_w_pct, 2),
                    "portfolio_return_pct": round(r_p_s * 100.0, 2),
                    "benchmark_return_pct": round(r_b_s * 100.0, 2),
                    "allocation_pct": round(alloc, 2),
                    "selection_pct": round(sel, 2),
                    "interaction_pct": round(inter, 2),
                    "total_effect_pct": round(total_eff, 2),
                }
            )

    sectors_out.sort(key=lambda s: abs(s["total_effect_pct"]), reverse=True)
    port_pct = round(r_port_total * 100.0, 2)
    bm_pct = round(r_bm_total * 100.0, 2)
    active_pct = round(port_pct - bm_pct, 2)

    return {
        "period": eff_period,
        "portfolio_return_pct": port_pct,
        "benchmark_return_pct": bm_pct,
        "active_return_pct": active_pct,
        "total_allocation_pct": round(tot_alloc, 2),
        "total_selection_pct": round(tot_sel, 2),
        "total_interaction_pct": round(tot_inter, 2),
        "sectors": sectors_out,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def compute_brinson_attribution(conn: sqlite3.Connection, period: str = "1Y") -> Dict[str, Any]:
    from .portfolio import get_portfolio_summary

    eff_period = _normalize_period(period)
    summary = get_portfolio_summary(conn)
    holdings = summary.get("holdings") or []
    symbols = [str(h["symbol"]).upper() for h in holdings] + [etf for etf, _ in SECTOR_ETF_MAP.values()]
    series = _fetch_daily_close_series(symbols, period=eff_period)
    return compute_brinson_from_series(holdings, series, period=eff_period)


def preview_portfolio_rebalance(
    conn: sqlite3.Connection,
    target_weights: Dict[str, float],
) -> Dict[str, Any]:
    from .portfolio import get_portfolio_summary

    summary = get_portfolio_summary(conn)
    holdings = summary.get("holdings") or []
    total_val = float(summary.get("total_value") or 0.0)
    cash = float(summary.get("cash") or 0.0)

    clean_targets: Dict[str, float] = {}
    for k, v in (target_weights or {}).items():
        sym = str(k).strip().upper()
        try:
            wf = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"Invalid target weight for {sym}.")
        if wf < 0 or wf > 100:
            raise ValueError(f"Target weight for {sym} must be between 0% and 100%.")
        clean_targets[sym] = wf

    target_sum = sum(
        clean_targets.get(str(h["symbol"]).upper(), float(h.get("target_weight_pct") or h.get("weight_pct") or 0.0))
        for h in holdings
    )
    if target_sum > 100.05:
        raise ValueError(f"Target weights sum to {target_sum:.1f}%, which exceeds 100%.")

    rows: List[Dict[str, Any]] = []
    total_buys = 0.0
    total_trims = 0.0

    for h in holdings:
        sym = str(h["symbol"]).upper()
        mv = float(h.get("market_value") or 0.0)
        px = float(h.get("price") or h.get("avg_cost") or 0.0)
        cur_w = float(h.get("weight_pct") or 0.0)
        tgt_w = clean_targets.get(sym, float(h.get("target_weight_pct") if h.get("target_weight_pct") is not None else cur_w))
        drift = cur_w - tgt_w
        tgt_val = total_val * tgt_w / 100.0
        delta_usd = tgt_val - mv
        delta_shares = round(delta_usd / px, 3) if px > 0 else 0.0

        if delta_usd >= 50.0:
            action = "Buy"
            total_buys += delta_usd
        elif delta_usd <= -50.0:
            action = "Trim"
            total_trims += abs(delta_usd)
        else:
            action = "Hold"

        rows.append(
            {
                "symbol": sym,
                "name": str(h.get("name") or sym),
                "price": round(px, 2),
                "market_value": round(mv, 2),
                "current_weight_pct": round(cur_w, 2),
                "target_weight_pct": round(tgt_w, 2),
                "drift_pct": round(drift, 2),
                "target_value": round(tgt_val, 2),
                "delta_dollars": round(delta_usd, 2),
                "delta_shares": delta_shares,
                "action": action,
            }
        )

    rows.sort(key=lambda r: abs(r["delta_dollars"]), reverse=True)
    proj_cash = cash + total_trims - total_buys
    proj_cash_pct = (proj_cash / total_val * 100.0) if total_val > 0 else 0.0

    return {
        "total_value": round(total_val, 2),
        "current_cash": round(cash, 2),
        "target_weight_sum_pct": round(target_sum, 2),
        "total_buys_usd": round(total_buys, 2),
        "total_trims_usd": round(total_trims, 2),
        "projected_cash_usd": round(proj_cash, 2),
        "projected_cash_pct": round(proj_cash_pct, 2),
        "cash_sufficient": proj_cash >= -1.0,
        "rows": rows,
    }


def apply_rebalance_targets(
    conn: sqlite3.Connection,
    target_weights: Dict[str, float],
    stage_buys_to_prebuy: bool = False,
) -> Dict[str, Any]:
    preview = preview_portfolio_rebalance(conn, target_weights)
    now_iso = datetime.now(timezone.utc).isoformat()
    saved_count = 0
    staged_count = 0

    for row in preview["rows"]:
        sym = row["symbol"]
        tgt_w = round(float(row["target_weight_pct"]), 2)
        cur = conn.execute(
            "UPDATE portfolio_holdings SET target_weight_pct = ?, updated_at = ? WHERE symbol = ?",
            (tgt_w, now_iso, sym),
        )
        if cur.rowcount:
            saved_count += 1

        if stage_buys_to_prebuy and row["action"] == "Buy" and row["delta_dollars"] >= 50.0:
            planned = round(float(row["delta_dollars"]), 2)
            conn.execute(
                """
                INSERT INTO prebuy_items (
                    symbol, stage, sleeve, target_entry, planned_amount, notes, updated_at, added_at
                ) VALUES (?, 'ready', 'core', ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    stage = 'ready',
                    planned_amount = excluded.planned_amount,
                    notes = CASE
                        WHEN prebuy_items.notes = '' THEN excluded.notes
                        ELSE prebuy_items.notes
                    END,
                    updated_at = excluded.updated_at
                """,
                (
                    sym,
                    row["price"] if row["price"] > 0 else None,
                    planned,
                    f"Rebalance buy delta (+${planned:,.0f} to hit {tgt_w:.1f}% target)",
                    now_iso,
                    now_iso,
                ),
            )
            staged_count += 1

    conn.commit()
    return {
        "preview": preview,
        "saved_count": saved_count,
        "staged_count": staged_count,
    }


def simulate_playbook_twin_trade(
    *,
    entry_price: float,
    shares: float,
    stop_loss: Optional[float],
    target_price: Optional[float],
    forward_bars: List[Dict[str, Any]],
    entry_date: str,
    actual_exit_price: float,
    actual_pnl: float,
) -> Dict[str, Any]:
    """Replay a closed long trade under mechanical Playbook rules with 10% trailing stop after +15%."""
    init_stop = stop_loss if (stop_loss and 0 < stop_loss < entry_price) else round(entry_price * 0.92, 4)
    init_target = target_price if (target_price and target_price > entry_price) else round(entry_price * 1.20, 4)
    bars = [b for b in sorted(forward_bars, key=lambda x: x["date"]) if str(b["date"])[:10] > entry_date[:10]][:90]

    if not bars or entry_price <= 0 or shares <= 0:
        return {
            "twin_stop": round(init_stop, 2),
            "twin_target": round(init_target, 2),
            "twin_exit_price": round(actual_exit_price, 2),
            "twin_exit_date": None,
            "twin_exit_reason": "no_bars",
            "twin_pnl": round(actual_pnl, 2),
            "behavioral_delta": 0.0,
            "leak_category": "No Replay Data",
        }

    active_stop = init_stop
    peak_high = entry_price
    trailing_active = False
    twin_exit_px: Optional[float] = None
    twin_exit_dt: Optional[str] = None
    twin_reason = "window_close"

    for b in bars:
        o, h, l = float(b["open"]), float(b["high"]), float(b["low"])
        dt = str(b["date"])[:10]

        if o < active_stop:
            twin_exit_px = min(active_stop, o)
            twin_exit_dt = dt
            twin_reason = "trailing_stop" if trailing_active else "stop_hit"
            break
        if l <= active_stop:
            twin_exit_px = active_stop
            twin_exit_dt = dt
            twin_reason = "trailing_stop" if trailing_active else "stop_hit"
            break
        if h >= init_target:
            twin_exit_px = init_target
            twin_exit_dt = dt
            twin_reason = "target_hit"
            break

        if h > peak_high:
            peak_high = h
        if peak_high >= entry_price * 1.15:
            trailing_active = True
            active_stop = max(active_stop, round(peak_high * 0.90, 4))

    if twin_exit_px is None:
        twin_exit_px = float(bars[-1]["close"])
        twin_exit_dt = str(bars[-1]["date"])[:10]
        twin_reason = "window_close"

    twin_pnl = round((twin_exit_px - entry_price) * shares, 2)
    delta = round(actual_pnl - twin_pnl, 2)

    if actual_pnl > 0 and twin_pnl > actual_pnl + 1.0:
        leak = "Cut Winner Early"
    elif actual_pnl < 0 and twin_pnl > actual_pnl + 1.0:
        leak = "Held Past Stop"
    elif actual_pnl >= twin_pnl - 1.0:
        leak = "Outperformed Rules"
    else:
        leak = "Rule Drag"

    return {
        "twin_stop": round(init_stop, 2),
        "twin_target": round(init_target, 2),
        "twin_exit_price": round(twin_exit_px, 2),
        "twin_exit_date": twin_exit_dt,
        "twin_exit_reason": twin_reason,
        "twin_pnl": twin_pnl,
        "behavioral_delta": delta,
        "leak_category": leak,
    }


def compute_shadow_account(conn: sqlite3.Connection, timeframe: str = "all") -> Dict[str, Any]:
    from .portfolio import get_closed_trades_scorecard

    sc = get_closed_trades_scorecard(conn, timeframe=timeframe)
    raw_trades = sc.get("trades") or []

    def _trade_shares(t: Dict[str, Any]) -> Optional[float]:
        val = t.get("shares_sold") if t.get("shares_sold") is not None else t.get("shares")
        try:
            return float(val) if val is not None else None
        except (TypeError, ValueError):
            return None

    valid_trades = [
        t for t in raw_trades
        if t.get("entry_price") and float(t["entry_price"]) > 0 and ((_trade_shares(t) or 0.0) > 0)
    ]
    if not valid_trades:
        return {
            "timeframe": timeframe,
            "trade_count": 0,
            "actual_total_pnl": 0.0,
            "twin_total_pnl": 0.0,
            "net_behavioral_delta": 0.0,
            "cut_winners_early_usd": 0.0,
            "held_past_stop_usd": 0.0,
            "actual_win_rate_pct": None,
            "twin_win_rate_pct": None,
            "trades": [],
        }

    symbols = sorted({str(t["symbol"]).upper() for t in valid_trades})
    min_date = min(str(t.get("closed_at") or "2026-01-01")[:10] for t in valid_trades)
    ohlc_map = _fetch_shadow_ohlc_map(symbols, min_date)

    # Pull any saved stop/target references from stocks & prebuy_items
    target_map: Dict[str, Optional[float]] = {}
    placeholders = ",".join("?" for _ in symbols)
    for r in conn.execute(
        f"SELECT symbol, model_base_target FROM stocks WHERE symbol IN ({placeholders})",
        symbols,
    ).fetchall():
        target_map[str(r["symbol"]).upper()] = float(r["model_base_target"]) if r["model_base_target"] else None

    stop_map: Dict[str, Optional[float]] = {}
    try:
        for r in conn.execute(
            f"SELECT symbol, stop_loss FROM prebuy_items WHERE symbol IN ({placeholders})",
            symbols,
        ).fetchall():
            stop_map[str(r["symbol"]).upper()] = float(r["stop_loss"]) if r["stop_loss"] else None
    except Exception:
        pass

    replayed: List[Dict[str, Any]] = []
    act_total = twin_total = cut_early = held_past = 0.0
    act_wins = twin_wins = 0

    for t in valid_trades:
        sym = str(t["symbol"]).upper()
        ep = float(t["entry_price"])
        ex_p = float(t.get("exit_price") or ep)
        sh = float(_trade_shares(t) or 0.0)
        act_pnl = float(t.get("realized_pnl") if t.get("realized_pnl") is not None else (ex_p - ep) * sh)
        closed_dt = str(t.get("closed_at") or "")[:10]
        # Approximate open date using days_held when available
        entry_dt = closed_dt
        dh = t.get("days_held")
        if isinstance(dh, (int, float)) and dh > 0 and len(closed_dt) == 10:
            try:
                from datetime import timedelta

                entry_dt = (datetime.strptime(closed_dt, "%Y-%m-%d") - timedelta(days=int(dh))).strftime("%Y-%m-%d")
            except ValueError:
                entry_dt = closed_dt

        sim = simulate_playbook_twin_trade(
            entry_price=ep,
            shares=sh,
            stop_loss=stop_map.get(sym),
            target_price=target_map.get(sym) or t.get("model_base_target"),
            forward_bars=ohlc_map.get(sym) or [],
            entry_date=entry_dt,
            actual_exit_price=ex_p,
            actual_pnl=act_pnl,
        )

        act_total += act_pnl
        twin_total += sim["twin_pnl"]
        if act_pnl > 0:
            act_wins += 1
        if sim["twin_pnl"] > 0:
            twin_wins += 1
        if sim["leak_category"] == "Cut Winner Early":
            cut_early += abs(sim["behavioral_delta"])
        elif sim["leak_category"] == "Held Past Stop":
            held_past += abs(sim["behavioral_delta"])

        replayed.append(
            {
                "symbol": sym,
                "action": str(t.get("action") or "SELL"),
                "closed_at": closed_dt,
                "shares": round(sh, 3),
                "entry_price": round(ep, 2),
                "actual_exit_price": round(ex_p, 2),
                "actual_pnl": round(act_pnl, 2),
                **sim,
            }
        )

    n = len(replayed)
    return {
        "timeframe": timeframe,
        "trade_count": n,
        "actual_total_pnl": round(act_total, 2),
        "twin_total_pnl": round(twin_total, 2),
        "net_behavioral_delta": round(act_total - twin_total, 2),
        "cut_winners_early_usd": round(cut_early, 2),
        "held_past_stop_usd": round(held_past, 2),
        "actual_win_rate_pct": round(act_wins / n * 100.0, 1) if n else None,
        "twin_win_rate_pct": round(twin_wins / n * 100.0, 1) if n else None,
        "trades": replayed,
    }
