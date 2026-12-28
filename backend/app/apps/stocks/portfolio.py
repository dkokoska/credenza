from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, datetime, timedelta, timezone
import io
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from ...core.llm import call_local_loaded_json, get_last_llm_model_used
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
    format_model_pt_summary,
    get_1w_price_trajectories,
    get_cached_memo_ratings,
    get_score_deltas_7d,
    get_settings,
    record_score_snapshot,
    save_settings,
)
from .market_data import fetch_extended_quotes, fetch_yahoo_ticker_data
from .markets import get_markets_overview, summarize_opening_tape_for_ai
from .playbook import (
    format_investor_profile_for_ai,
    format_investor_profile_prompt_block,
    get_investor_profile,
    match_no_fly_exclusions,
    normalize_sleeve,
)
from .scoring import score_stock

PORTFOLIO_REVIEW_CACHE_KEY = "portfolio_review"

_QUADRANT_EXPOSURE_BANDS: Dict[str, Tuple[float, float]] = {
    "Goldilocks": (75.0, 95.0),
    "Reflation": (65.0, 85.0),
    "Stagflation": (40.0, 65.0),
    "Deflationary Slowdown": (45.0, 70.0),
}


def _us_eastern_tz(utc_dt: Optional[datetime] = None) -> timezone:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("America/New_York")  # type: ignore[return-value]
    except Exception:
        ref = utc_dt or datetime.now(timezone.utc)
        yr = ref.year
        # Second Sunday in March (DST start) to First Sunday in November (DST end)
        mar_first_wday = datetime(yr, 3, 1, tzinfo=timezone.utc).weekday()  # Mon=0..Sun=6
        dst_start_day = 1 + (6 - mar_first_wday) % 7 + 7
        nov_first_wday = datetime(yr, 11, 1, tzinfo=timezone.utc).weekday()
        dst_end_day = 1 + (6 - nov_first_wday) % 7
        dst_start = datetime(yr, 3, dst_start_day, 7, 0, tzinfo=timezone.utc)
        dst_end = datetime(yr, 11, dst_end_day, 6, 0, tzinfo=timezone.utc)
        return timezone(timedelta(hours=-4 if dst_start <= ref < dst_end else -5))


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _infer_active_quote_date_et(
    now_et: datetime,
    ext_map: Optional[Dict[str, Dict[str, Any]]] = None,
) -> date:
    if ext_map:
        reg_dates: List[date] = []
        for q in ext_map.values():
            raw_dt = q.get("regular_market_date") if isinstance(q, dict) else None
            if raw_dt:
                try:
                    reg_dates.append(date.fromisoformat(str(raw_dt)[:10]))
                except Exception:
                    pass
        if reg_dates:
            return max(reg_dates)

    d = now_et.date()
    wday = d.weekday()  # Mon=0 .. Sun=6
    if wday == 5:
        return d - timedelta(days=1)
    if wday == 6:
        return d - timedelta(days=2)
    if (now_et.hour, now_et.minute) < (9, 30):
        return d - timedelta(days=3 if wday == 0 else 1)
    return d


def _to_et_date(iso_str: Optional[str]) -> Optional[date]:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(_us_eastern_tz(dt)).date()
    except Exception:
        return None


def _invalidate_portfolio_review(conn: sqlite3.Connection) -> None:
    conn.execute(
        "DELETE FROM ai_cache WHERE cache_key IN (?, ?, ?)",
        (PORTFOLIO_REVIEW_CACHE_KEY, "prebuy_ai_ranker", "prebuy_ai_ranker_with_portfolio"),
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


def _days_until_str(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    raw = str(date_str).strip()[:10]
    if len(raw) < 10:
        return None
    try:
        target = date.fromisoformat(raw)
    except ValueError:
        return None
    return (target - datetime.now(timezone.utc).date()).days


def _validate_opt_nonneg(val: Optional[float], label: str) -> Optional[float]:
    if val is None:
        return None
    num = float(val)
    if num < 0:
        raise ValueError(f"{label} cannot be negative.")
    return num


def _validate_target_weight(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    num = float(val)
    if num < 0 or num > 100:
        raise ValueError("Target weight % must be between 0 and 100.")
    return round(num, 2)


def _get_cash(conn: sqlite3.Connection) -> float:
    settings = get_settings(conn)
    try:
        return max(0.0, float(settings.get("portfolio_cash") or 0.0))
    except Exception:
        return 0.0


def _set_cash(conn: sqlite3.Connection, value: float, commit: bool = False) -> float:
    clamped = round(max(0.0, float(value)), 2)
    save_settings(conn, {"portfolio_cash": clamped}, commit=commit)
    return clamped


def _get_cash_apy(conn: sqlite3.Connection) -> float:
    settings = get_settings(conn)
    try:
        raw = settings.get("portfolio_cash_apy_pct")
        val = 3.25 if raw is None else float(raw)
        return round(max(0.0, min(25.0, val)), 3)
    except Exception:
        return 3.25


def _set_cash_apy(conn: sqlite3.Connection, value: float, commit: bool = False) -> float:
    clamped = round(max(0.0, min(25.0, float(value))), 3)
    save_settings(conn, {"portfolio_cash_apy_pct": clamped}, commit=commit)
    return clamped


def _log_tx(
    conn: sqlite3.Connection,
    symbol: Optional[str],
    action: str,
    shares_delta: float = 0.0,
    price: Optional[float] = None,
    cash_delta: float = 0.0,
    realized_pnl: Optional[float] = None,
    notes: str = "",
    exit_tag: str = "",
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO portfolio_transactions (
            symbol, action, shares_delta, price, cash_delta, realized_pnl, notes, exit_tag, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            symbol.strip().upper() if symbol else None,
            action.strip().upper(),
            round(float(shares_delta), 6),
            round(float(price), 4) if price is not None else None,
            round(float(cash_delta), 2),
            round(float(realized_pnl), 2) if realized_pnl is not None else None,
            (notes or "").strip(),
            (exit_tag or "").strip()[:48],
            now_iso,
        ),
    )


def _div_periods_per_year(freq: Optional[str]) -> float:
    f = (freq or "").strip().lower()
    if "month" in f:
        return 12.0
    if "semi" in f or "biannual" in f:
        return 2.0
    if "annual" in f or "year" in f:
        return 1.0
    return 4.0


def record_portfolio_snapshot(
    conn: sqlite3.Connection,
    summary: Optional[Dict[str, Any]] = None,
    commit: bool = True,
) -> Optional[Dict[str, Any]]:
    snap_sum = summary if summary is not None else get_portfolio_summary(conn)
    if not snap_sum["holdings"] and snap_sum["cash"] <= 0:
        return None
    now_utc = _now_utc()
    now_et = now_utc.astimezone(_us_eastern_tz(now_utc))
    today = str(snap_sum.get("quote_date") or _infer_active_quote_date_et(now_et).isoformat())
    now_iso = now_utc.isoformat()
    spy_row = conn.execute("SELECT price FROM stocks WHERE symbol IN ('SPY', '^GSPC') ORDER BY symbol DESC LIMIT 1").fetchone()
    spy_close = float(spy_row["price"]) if (spy_row and spy_row["price"] is not None) else None
    conn.execute(
        """
        INSERT INTO portfolio_snapshots (
            date, total_value, equities_value, cash, total_cost, realized_pnl_cum, weighted_score, spy_close, recorded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(date) DO UPDATE SET
            total_value = excluded.total_value,
            equities_value = excluded.equities_value,
            cash = excluded.cash,
            total_cost = excluded.total_cost,
            realized_pnl_cum = excluded.realized_pnl_cum,
            weighted_score = excluded.weighted_score,
            spy_close = COALESCE(excluded.spy_close, portfolio_snapshots.spy_close),
            recorded_at = excluded.recorded_at
        """,
        (
            today,
            float(snap_sum["total_value"]),
            float(snap_sum["equities_value"]),
            float(snap_sum["cash"]),
            float(snap_sum["total_cost"]),
            float(snap_sum.get("realized_pnl_total") or 0.0),
            snap_sum.get("weighted_score"),
            spy_close,
            now_iso,
        ),
    )
    if commit:
        conn.commit()
    return {"date": today, "total_value": float(snap_sum["total_value"])}


def get_portfolio_summary(
    conn: sqlite3.Connection,
    include_extended: bool = False,
    force_extended: bool = False,
) -> Dict[str, Any]:
    cash = _get_cash(conn)
    cash_apy_pct = _get_cash_apy(conn)

    rows = conn.execute(
        """
        SELECT h.symbol, h.shares, h.avg_cost, h.stop_loss, h.price_target, h.target_weight_pct,
               COALESCE(h.sleeve, 'core') AS sleeve, h.notes,
               h.created_at, h.updated_at,
               s.yahoo_symbol, s.name, s.sector, s.industry, s.price, s.change, s.change_pct, s.day_low, s.day_high,
               s.yield_fwd, s.div_rate_fwd, s.ex_div_date, s.payout_date, s.div_frequency,
               s.beta_24m, s.composite_score, s.signal_tier, s.rsi_14, s.next_earnings_date,
               s.model_bear_target, s.model_base_target, s.model_bull_target,
               s.model_asymmetry_rr, s.cycle_risk_level, s.durability_score, s.model_updated_at,
               COALESCE(s.model_pt_is_custom, 0) AS model_pt_is_custom
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON s.symbol = h.symbol
        ORDER BY h.symbol ASC
        """
    ).fetchall()

    ext_map: Dict[str, Dict[str, Any]] = {}
    if include_extended and rows:
        fetch_syms = [str(r["yahoo_symbol"] or r["symbol"]) for r in rows]
        raw_ext: Dict[str, Dict[str, Any]] = {}
        for idx in range(0, len(fetch_syms), 60):
            chunk = fetch_syms[idx : idx + 60]
            raw_ext.update(fetch_extended_quotes(chunk, force_refresh=force_extended))
        for r in rows:
            sym_up = str(r["symbol"]).upper()
            ysym_up = str(r["yahoo_symbol"] or r["symbol"]).upper()
            q_hit = raw_ext.get(ysym_up) or raw_ext.get(sym_up)
            if q_hit:
                ext_map[sym_up] = q_hit

    now_utc = _now_utc()
    now_et = now_utc.astimezone(_us_eastern_tz(now_utc))
    today_et = now_et.date()
    quote_date = _infer_active_quote_date_et(now_et, ext_map)

    intraday_buys: Dict[str, Dict[str, float]] = {}
    symbols_with_prior_tx = set()
    buy_tx_rows = conn.execute(
        """
        SELECT symbol, action, shares_delta, price, cash_delta, created_at
        FROM portfolio_transactions
        WHERE symbol IS NOT NULL AND shares_delta > 0
          AND action IN ('BUY', 'ADD', 'PROMOTE')
        """
    ).fetchall()
    for tx in buy_tx_rows:
        tx_sym = tx["symbol"]
        tx_dt = _to_et_date(tx["created_at"])
        if tx_dt is None:
            continue
        if tx_dt < quote_date:
            symbols_with_prior_tx.add(tx_sym)
        elif tx_dt >= quote_date and tx["price"] is not None:
            tx_action = str(tx["action"] or "").strip().upper()
            if tx_action == "PROMOTE" or float(tx["cash_delta"] or 0.0) < 0:
                lot = intraday_buys.setdefault(tx_sym, {"shares": 0.0, "cost": 0.0})
                sh_d = float(tx["shares_delta"])
                px_d = float(tx["price"])
                lot["shares"] += sh_d
                lot["cost"] += sh_d * px_d

    deltas = get_score_deltas_7d(conn)
    memo_map = get_cached_memo_ratings(conn)
    try:
        from .tactical import compute_universe_tactical_map

        tactical_map = compute_universe_tactical_map(
            conn,
            symbols=[str(r["symbol"]).upper() for r in rows],
        )
    except Exception:
        tactical_map = {}

    profile = get_investor_profile(conn)
    no_fly_rules = list(profile.get("no_fly_exclusions") or [])
    no_fly_breaches: List[str] = []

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
    bear_equities_val = 0.0
    base_equities_val = 0.0
    spy_down_15_pnl = 0.0
    sector_buckets: Dict[str, Dict[str, Any]] = {}

    cached_macro: Optional[Dict[str, Any]] = None
    get_macro_stance_fn = None
    try:
        from .macro_engine import get_cached_macro_horizon, get_macro_sector_stance

        cached_macro = get_cached_macro_horizon(conn)
        get_macro_stance_fn = get_macro_sector_stance
    except Exception:
        cached_macro = None
        get_macro_stance_fn = None

    for r in rows:
        shares = float(r["shares"])
        avg_cost = float(r["avg_cost"])
        stop_loss = float(r["stop_loss"]) if r["stop_loss"] is not None else None
        price_target = float(r["price_target"]) if r["price_target"] is not None else None
        target_wt = float(r["target_weight_pct"]) if r["target_weight_pct"] is not None else None
        cost_basis = shares * avg_cost
        q_live = ext_map.get(str(r["symbol"]).upper()) if include_extended else None
        live_price = float(r["price"]) if r["price"] is not None else None
        chg = float(r["change"]) if r["change"] is not None else None
        chg_pct = float(r["change_pct"]) if r["change_pct"] is not None else None
        day_low = float(r["day_low"]) if r["day_low"] is not None else None
        day_high = float(r["day_high"]) if r["day_high"] is not None else None
        if q_live:
            q_reg_px = q_live.get("regular_price")
            if q_reg_px is not None and float(q_reg_px) > 0:
                live_price = float(q_reg_px)
            if q_live.get("regular_change") is not None:
                chg = float(q_live["regular_change"])
            elif (
                q_live.get("regular_prev_close") is not None
                and float(q_live["regular_prev_close"]) > 0
                and live_price is not None
            ):
                chg = live_price - float(q_live["regular_prev_close"])
            if q_live.get("regular_change_pct") is not None:
                chg_pct = float(q_live["regular_change_pct"])
            elif chg is not None and q_live.get("regular_prev_close") is not None and float(q_live["regular_prev_close"]) > 0:
                chg_pct = chg / float(q_live["regular_prev_close"])
            if q_live.get("regular_day_low") is not None:
                day_low = float(q_live["regular_day_low"])
            if q_live.get("regular_day_high") is not None:
                day_high = float(q_live["regular_day_high"])

        price = live_price if live_price is not None else avg_cost
        market_value = shares * price
        total_pnl = market_value - cost_basis
        total_pnl_pct = (total_pnl / cost_basis) if cost_basis > 0 else None

        if chg is not None:
            per_share_chg = chg
        elif chg_pct is not None and (1.0 + chg_pct) > 0:
            prev_px_est = price / (1.0 + chg_pct)
            per_share_chg = price - prev_px_est
        else:
            per_share_chg = 0.0
        prev_px = price - per_share_chg

        lot_today = intraday_buys.get(r["symbol"])
        created_et = _to_et_date(r["created_at"] or r["updated_at"])

        if lot_today and lot_today["shares"] > 0:
            intraday_sh = min(shares, lot_today["shares"])
            overnight_sh = max(0.0, shares - intraday_sh)
            avg_intraday_px = lot_today["cost"] / lot_today["shares"]
            day_pnl = overnight_sh * per_share_chg + intraday_sh * (price - avg_intraday_px)
            day_basis = overnight_sh * prev_px + intraday_sh * avg_intraday_px
            holding_day_pnl_pct = (day_pnl / day_basis) if day_basis > 0 else chg_pct
            intraday_basis = True
        elif (
            created_et is not None
            and created_et >= quote_date
            and r["symbol"] not in symbols_with_prior_tx
            and live_price is not None
            and day_low is not None
            and day_high is not None
            and day_low > 0
            and day_high >= day_low
            and (day_low * 0.995) <= avg_cost <= (day_high * 1.005)
        ):
            day_pnl = shares * (price - avg_cost)
            day_basis = shares * avg_cost
            holding_day_pnl_pct = (day_pnl / day_basis) if day_basis > 0 else chg_pct
            intraday_basis = True
        else:
            day_pnl = shares * per_share_chg
            holding_day_pnl_pct = chg_pct
            intraday_basis = False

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
        rsi = float(r["rsi_14"]) if r["rsi_14"] is not None else None
        delta_7d = deltas.get(r["symbol"])
        m_bear = float(r["model_bear_target"]) if r["model_bear_target"] is not None else None
        m_base = float(r["model_base_target"]) if r["model_base_target"] is not None else None
        m_bull = float(r["model_bull_target"]) if r["model_bull_target"] is not None else None
        dur_score = int(r["durability_score"]) if r["durability_score"] is not None else None

        live_up, live_rr = compute_live_model_metrics(live_price, r["model_bear_target"], r["model_base_target"])
        stored_rr = float(r["model_asymmetry_rr"]) if r["model_asymmetry_rr"] is not None else None

        stop_dist_pct: Optional[float] = None
        if stop_loss is not None and stop_loss > 0 and live_price is not None and live_price > 0:
            stop_dist_pct = round((live_price - stop_loss) / live_price, 4)

        target_dist_pct: Optional[float] = None
        if price_target is not None and price_target > 0 and live_price is not None and live_price > 0:
            target_dist_pct = round((price_target - live_price) / live_price, 4)

        risk_flags: List[str] = []
        if stop_dist_pct is not None:
            sleeve_norm = normalize_sleeve(r["sleeve"])
            if stop_dist_pct <= 0:
                risk_flags.append("Stop Hit")
            elif stop_dist_pct <= 0.03:
                if sleeve_norm == "core":
                    risk_flags.append("Core Pullback (Near Stop)")
                elif sleeve_norm == "turnaround":
                    risk_flags.append("Turnaround Watch (Near Stop)")
                else:
                    risk_flags.append("Near Stop")
        if target_dist_pct is not None and target_dist_pct <= 0:
            risk_flags.append("Target Hit")
        if dur_score is not None and m_base is not None and live_price is not None and live_price >= m_base:
            if normalize_sleeve(r["sleeve"]) == "core":
                risk_flags.append("Core at Base PT")
            else:
                risk_flags.append("Model Base Hit")
        if rsi is not None and rsi >= 75.0:
            risk_flags.append("RSI Overbought")
        if delta_7d is not None and delta_7d <= -8.0:
            risk_flags.append("Score Drop")
        edays = _days_until_str(r["next_earnings_date"])
        if edays is not None and 0 <= edays <= 5:
            risk_flags.append(f"Earnings {edays}d")
        if r["cycle_risk_level"] == "High":
            risk_flags.append("High Cycle Risk")
        no_fly_hits = match_no_fly_exclusions(
            no_fly_rules,
            symbol=str(r["symbol"]).upper(),
            name=str(r["name"] or ""),
            sector=str(r["sector"] or ""),
            industry=str(r["industry"] or ""),
            notes=str(r["notes"] or ""),
        )
        if no_fly_hits:
            risk_flags.append("No-Fly")
            no_fly_breaches.append(str(r["symbol"]).upper())

        bear_px = (
            m_bear
            if (m_bear is not None and m_bear > 0)
            else (stop_loss if (stop_loss is not None and stop_loss > 0) else price * 0.85)
        )
        base_px = (
            m_base
            if (m_base is not None and m_base > 0)
            else (price_target if (price_target is not None and price_target > 0) else price)
        )
        bear_equities_val += shares * bear_px
        base_equities_val += shares * base_px
        spy_down_15_pnl += -0.15 * (beta if (beta is not None and beta > 0) else 1.0) * market_value

        sec_name = (r["sector"] or "Other").strip() or "Other"
        bucket = sector_buckets.setdefault(sec_name, {"sector": sec_name, "value": 0.0, "count": 0})
        bucket["value"] += market_value
        bucket["count"] += 1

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

        tac = tactical_map.get(str(r["symbol"]).upper()) or {}
        raw_items.append({
            "symbol": r["symbol"],
            "name": r["name"],
            "sector": r["sector"],
            "shares": round(shares, 6),
            "avg_cost": round(avg_cost, 4),
            "stop_loss": round(stop_loss, 4) if stop_loss is not None else None,
            "price_target": round(price_target, 4) if price_target is not None else None,
            "target_weight_pct": round(target_wt, 2) if target_wt is not None else None,
            "sleeve": normalize_sleeve(r["sleeve"]),
            "weight_drift_pct": None,
            "rebalance_delta_usd": None,
            "stop_distance_pct": stop_dist_pct,
            "target_distance_pct": target_dist_pct,
            "risk_flags": risk_flags,
            "no_fly_matches": no_fly_hits,
            "notes": r["notes"] or "",
            "price": round(live_price, 4) if live_price is not None else None,
            "bargain_score": tac.get("bargain_score"),
            "knife_status": tac.get("knife_status"),
            "knife_label": tac.get("knife_label"),
            "recommended_tranche_label": tac.get("recommended_tranche_label"),
            "tactical_top_trigger": tac.get("tactical_top_trigger"),
            "tactical_triggers": list(tac.get("tactical_triggers") or []),
            "model_pt_summary": format_model_pt_summary(r["cycle_risk_level"], m_bear, m_base, m_bull),
            "change": round(chg, 4) if chg is not None else None,
            "change_pct": round(chg_pct, 6) if chg_pct is not None else None,
            "market_value": round(market_value, 2),
            "cost_basis": round(cost_basis, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round(total_pnl_pct, 6) if total_pnl_pct is not None else None,
            "day_pnl": round(day_pnl, 2),
            "day_pnl_pct": round(holding_day_pnl_pct, 6) if holding_day_pnl_pct is not None else None,
            "intraday_basis": intraday_basis,
            "weight_pct": 0.0,
            "annual_dividend": round(annual_div, 2),
            "yield_fwd": yield_fwd,
            "div_rate_fwd": div_rate_fwd,
            "ex_div_date": r["ex_div_date"],
            "payout_date": r["payout_date"],
            "div_frequency": r["div_frequency"],
            "beta_24m": beta,
            "composite_score": comp_score,
            "signal_tier": r["signal_tier"],
            "score_delta_7d": delta_7d,
            "rsi_14": rsi,
            "next_earnings_date": r["next_earnings_date"],
            "ai_verdict": (memo_map.get(r["symbol"]) or {}).get("ai_verdict"),
            "ai_conviction": (memo_map.get(r["symbol"]) or {}).get("ai_conviction"),
            "ai_memo_at": (memo_map.get(r["symbol"]) or {}).get("ai_memo_at"),
            "model_bear_target": m_bear,
            "model_base_target": m_base,
            "model_bull_target": m_bull,
            "model_upside_pct": live_up,
            "model_asymmetry_rr": live_rr if live_up is not None else (live_rr if live_rr is not None else stored_rr),
            "cycle_risk_level": r["cycle_risk_level"],
            "durability_score": dur_score,
            "model_updated_at": r["model_updated_at"],
            "model_pt_is_custom": bool(r["model_pt_is_custom"]),
            "macro_sector_stance": (
                get_macro_stance_fn(r["sector"], cached_macro)
                if (cached_macro and get_macro_stance_fn)
                else None
            ),
            "market_state": None,
            "ext_session": None,
            "ext_price": None,
            "ext_change": None,
            "ext_change_pct": None,
            "ext_pnl": None,
            "updated_at": r["updated_at"],
        })

    trajectories = get_1w_price_trajectories(
        conn,
        [str(it["symbol"]).upper() for it in raw_items],
        {str(it["symbol"]).upper(): it["price"] for it in raw_items},
    )
    for it in raw_items:
        pts, chg_1w = trajectories.get(str(it["symbol"]).upper(), ([], None))
        it["sparkline_1w"] = pts
        it["change_1w_pct"] = chg_1w

    extended_session: Optional[str] = None
    extended_pnl: Optional[float] = None
    extended_pnl_pct: Optional[float] = None
    extended_quote_count = 0
    extended_updated_at: Optional[str] = None
    if include_extended and raw_items:
        session_counts: Dict[str, int] = {}
        ext_pnl_sum = 0.0
        ext_ts_list: List[str] = []
        for it in raw_items:
            q = ext_map.get(str(it["symbol"]).upper())
            if not q:
                continue
            it["market_state"] = q.get("market_state")
            ext_sess = q.get("ext_session")
            ext_px = q.get("ext_price")
            if ext_sess and ext_px is not None:
                ext_chg = q.get("ext_change")
                ext_pct = q.get("ext_change_pct")
                sh = float(it.get("shares") or 0.0)
                reg_px = it.get("price")
                if ext_chg is None and reg_px is not None and reg_px > 0:
                    ext_chg = float(ext_px) - float(reg_px)
                    ext_pct = ext_chg / float(reg_px)
                item_ext_pnl = round(sh * float(ext_chg), 2) if ext_chg is not None else None
                it["ext_session"] = ext_sess
                it["ext_price"] = round(float(ext_px), 4)
                it["ext_change"] = round(float(ext_chg), 4) if ext_chg is not None else None
                it["ext_change_pct"] = round(float(ext_pct), 6) if ext_pct is not None else None
                it["ext_pnl"] = item_ext_pnl
                if item_ext_pnl is not None:
                    ext_pnl_sum += item_ext_pnl
                extended_quote_count += 1
                session_counts[ext_sess] = session_counts.get(ext_sess, 0) + 1
                if q.get("updated_at"):
                    ext_ts_list.append(str(q["updated_at"]))
        if extended_quote_count > 0:
            extended_session = max(session_counts.items(), key=lambda kv: kv[1])[0]
            extended_pnl = round(ext_pnl_sum, 2)
            if equities_value > 0:
                extended_pnl_pct = round(ext_pnl_sum / equities_value, 6)
            extended_updated_at = max(ext_ts_list) if ext_ts_list else None

    total_value = equities_value + cash
    hhi = 0.0
    max_pos_w = 0.0
    for item in raw_items:
        w_pct = round((item["market_value"] / total_value) * 100.0, 2) if total_value > 0 else 0.0
        item["weight_pct"] = w_pct
        if item.get("target_weight_pct") is not None and total_value > 0:
            tw = float(item["target_weight_pct"])
            item["weight_drift_pct"] = round(w_pct - tw, 2)
            target_val = (tw / 100.0) * total_value
            item["rebalance_delta_usd"] = round(target_val - item["market_value"], 2)
        hhi += w_pct * w_pct
        if w_pct > max_pos_w:
            max_pos_w = w_pct
    if cash > 0 and total_value > 0:
        cash_w = round((cash / total_value) * 100.0, 2)
        hhi += cash_w * cash_w
        sector_buckets["Cash"] = {"sector": "Cash", "value": cash, "count": 0}

    sector_weights: List[Dict[str, Any]] = [
        {
            "sector": b["sector"],
            "value": round(b["value"], 2),
            "weight_pct": round((b["value"] / total_value) * 100.0, 1) if total_value > 0 else 0.0,
            "count": b["count"],
        }
        for b in sector_buckets.values()
    ]
    sector_weights.sort(key=lambda x: x["weight_pct"], reverse=True)

    perm_buf = float(profile.get("permanent_cash_buffer_usd") or 0.0)
    deployable_cash = round(max(0.0, cash - perm_buf), 2)
    max_sec_pct = float(profile.get("max_sector_weight_pct") or 35.0)
    t_beta_min = float(profile.get("target_beta_min") or 0.85)
    t_beta_max = float(profile.get("target_beta_max") or 1.15)
    max_holdings = int(profile.get("max_holdings") or 19)
    max_core_w = float(profile.get("max_core_weight_pct") or 15.0)
    max_swing_w = float(profile.get("max_swing_weight_pct") or 6.0)
    min_pos_floor_w = float(profile.get("min_position_weight_pct") or 2.0)
    cash_buf_flex = bool(profile.get("cash_buffer_flexible", True))

    holdings_count = len(raw_items)
    if holdings_count >= max_holdings:
        holdings_cap_status = "at_or_over_cap"
    elif holdings_count >= max(1, max_holdings - 2):
        holdings_cap_status = "near_cap"
    else:
        holdings_cap_status = "ok"

    breached_sectors = [
        sw["sector"]
        for sw in sector_weights
        if sw["sector"] != "Cash" and float(sw["weight_pct"] or 0.0) > max_sec_pct
    ]
    breached_set = set(breached_sectors)
    position_cap_breaches: List[str] = []
    sub_floor_positions: List[str] = []
    for item in raw_items:
        sec_i = (item.get("sector") or "Other").strip() or "Other"
        if breached_set and sec_i in breached_set:
            item["risk_flags"].append("Sector Cap")
        sleeve_i = str(item.get("sleeve") or "core").lower()
        cap_w = max_core_w if sleeve_i == "core" else max_swing_w
        wt_i = float(item.get("weight_pct") or 0.0)
        if wt_i > cap_w:
            item["risk_flags"].append(f"Position Cap (>{cap_w:.0f}%)")
            position_cap_breaches.append(item["symbol"])
        if total_value > 0 and min_pos_floor_w > 0 and 0 < wt_i < min_pos_floor_w:
            sub_floor_positions.append(item["symbol"])

    w_beta_val = round(beta_num / beta_den, 2) if beta_den > 0 else None
    beta_band_status: Optional[str] = None
    if w_beta_val is not None:
        if w_beta_val < t_beta_min:
            beta_band_status = "below"
        elif w_beta_val > t_beta_max:
            beta_band_status = "above"
        else:
            beta_band_status = "in_band"

    raw_items.sort(key=lambda x: x["market_value"], reverse=True)

    total_pnl = equities_value - total_cost
    total_pnl_pct = (total_pnl / total_cost) if total_cost > 0 else None
    day_pnl_pct = (total_day_pnl / (prev_equities_value + cash)) if (prev_equities_value + cash) > 0 and equities_value > 0 else None
    equities_day_pnl_pct = (total_day_pnl / prev_equities_value) if prev_equities_value > 0 and equities_value > 0 else None
    annual_cash_interest = round(cash * (cash_apy_pct / 100.0), 2)
    total_annual_income = round(total_annual_div + annual_cash_interest, 2)
    portfolio_yield = (total_annual_income / total_value) if total_value > 0 else None

    bear_case_value = round(bear_equities_val + cash, 2)
    base_case_value = round(base_equities_val + cash, 2)
    bear_dd_pct = round((bear_case_value - total_value) / total_value, 4) if total_value > 0 and raw_items else None
    base_up_pct = round((base_case_value - total_value) / total_value, 4) if total_value > 0 and raw_items else None

    realized_row = conn.execute(
        "SELECT COALESCE(SUM(realized_pnl), 0) AS total_r FROM portfolio_transactions WHERE realized_pnl IS NOT NULL"
    ).fetchone()
    realized_pnl_total = round(float(realized_row["total_r"] or 0.0), 2) if realized_row else 0.0

    tx_rows = conn.execute(
        """
        SELECT id, symbol, action, shares_delta, price, cash_delta, realized_pnl, notes,
               COALESCE(exit_tag, '') AS exit_tag, created_at
        FROM portfolio_transactions
        ORDER BY id DESC
        LIMIT 30
        """
    ).fetchall()
    recent_transactions = [
        {
            "id": int(t["id"]),
            "symbol": t["symbol"],
            "action": t["action"],
            "shares_delta": float(t["shares_delta"] or 0.0),
            "price": float(t["price"]) if t["price"] is not None else None,
            "cash_delta": float(t["cash_delta"] or 0.0),
            "realized_pnl": float(t["realized_pnl"]) if t["realized_pnl"] is not None else None,
            "notes": t["notes"] or "",
            "exit_tag": t["exit_tag"] or "",
            "created_at": t["created_at"],
        }
        for t in tx_rows
    ]

    upcoming_dividends: List[Dict[str, Any]] = []
    for item in raw_items:
        div_rate = item.pop("div_rate_fwd", None)
        ann_div = float(item.get("annual_dividend") or 0.0)
        ex_dt = item.get("ex_div_date")
        if ann_div > 0 or ex_dt:
            d_ex = _days_until_str(ex_dt)
            periods = _div_periods_per_year(item.get("div_frequency"))
            est_next = round(ann_div / periods, 2) if ann_div > 0 else 0.0
            upcoming_dividends.append(
                {
                    "symbol": item["symbol"],
                    "name": item.get("name"),
                    "shares": item["shares"],
                    "ex_div_date": ex_dt,
                    "payout_date": item.get("payout_date"),
                    "div_frequency": item.get("div_frequency"),
                    "div_rate_fwd": div_rate,
                    "yield_fwd": item.get("yield_fwd"),
                    "annual_dividend": round(ann_div, 2),
                    "est_next_payout": est_next,
                    "days_until_ex": d_ex,
                }
            )
    upcoming_dividends.sort(
        key=lambda d: (
            0 if (d["days_until_ex"] is not None and d["days_until_ex"] >= 0) else 1,
            d["days_until_ex"] if (d["days_until_ex"] is not None and d["days_until_ex"] >= 0) else 9999,
            -d["annual_dividend"],
        )
    )

    reported_states = [str(it["market_state"]).upper() for it in raw_items if it.get("market_state")]
    dominant_market_state = max(set(reported_states), key=reported_states.count) if reported_states else None
    is_new_trading_date = today_et > quote_date and today_et.weekday() < 5
    if dominant_market_state is not None:
        prepre_rollover = (
            dominant_market_state == "PREPRE"
            and is_new_trading_date
            and extended_quote_count == 0
        )
    else:
        prepre_rollover = (
            is_new_trading_date
            and now_et.hour < 4
            and extended_quote_count == 0
        )
    day_pnl_label = "Prior Close Day P&L" if prepre_rollover else "Day's Change"

    macro_alignment: Optional[Dict[str, Any]] = None
    if cached_macro:
        tw_val = hw_val = neu_val = 0.0
        tw_cnt = hw_cnt = neu_cnt = 0
        for item in raw_items:
            st_key = item.get("macro_sector_stance") or "neutral"
            mv = float(item.get("market_value") or 0.0)
            if st_key == "tailwind":
                tw_val += mv
                tw_cnt += 1
            elif st_key == "headwind":
                hw_val += mv
                hw_cnt += 1
            else:
                neu_val += mv
                neu_cnt += 1
        quad = str(cached_macro.get("quadrant") or "")
        posture = cached_macro.get("action_posture") or {}
        band_min, band_max = _QUADRANT_EXPOSURE_BANDS.get(quad, (60.0, 85.0))
        invested_pct = round((equities_value / total_value) * 100.0, 1) if total_value > 0 else 0.0
        cash_weight_pct = round((cash / total_value) * 100.0, 1) if total_value > 0 else 0.0
        if invested_pct > band_max:
            exp_status = "above_band"
        elif invested_pct < band_min:
            exp_status = "below_band"
        else:
            exp_status = "in_band"
        macro_alignment = {
            "quadrant": quad,
            "composite_score": cached_macro.get("composite_score"),
            "regime_label": cached_macro.get("regime_label"),
            "drift_label": cached_macro.get("drift_label"),
            "equity_exposure_band": posture.get("equity_exposure_band") or f"{band_min:.0f}%–{band_max:.0f}% Invested",
            "cash_posture": posture.get("cash_posture"),
            "tranche_modifier": posture.get("tranche_modifier"),
            "buy_hurdle_delta_pct": posture.get("buy_hurdle_delta_pct"),
            "target_min_pct": band_min,
            "target_max_pct": band_max,
            "invested_pct": invested_pct,
            "cash_weight_pct": cash_weight_pct,
            "exposure_status": exp_status,
            "tailwind_weight_pct": round((tw_val / total_value) * 100.0, 1) if total_value > 0 else 0.0,
            "headwind_weight_pct": round((hw_val / total_value) * 100.0, 1) if total_value > 0 else 0.0,
            "neutral_weight_pct": round((neu_val / total_value) * 100.0, 1) if total_value > 0 else 0.0,
            "tailwind_count": tw_cnt,
            "headwind_count": hw_cnt,
            "neutral_count": neu_cnt,
        }

    return {
        "holdings": raw_items,
        "cash": round(cash, 2),
        "cash_apy_pct": cash_apy_pct,
        "annual_cash_interest": annual_cash_interest,
        "total_annual_income": total_annual_income,
        "equities_value": round(equities_value, 2),
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "day_pnl": round(total_day_pnl, 2),
        "day_pnl_pct": round(day_pnl_pct, 6) if day_pnl_pct is not None else None,
        "equities_day_pnl_pct": round(equities_day_pnl_pct, 6) if equities_day_pnl_pct is not None else None,
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl_pct, 6) if total_pnl_pct is not None else None,
        "realized_pnl_total": realized_pnl_total,
        "total_return_with_realized": round(total_pnl + realized_pnl_total, 2),
        "annual_dividend": round(total_annual_div, 2),
        "portfolio_yield": round(portfolio_yield, 6) if portfolio_yield is not None else None,
        "weighted_score": round(score_num / score_den, 1) if score_den > 0 else None,
        "weighted_beta": w_beta_val,
        "sector_weights": sector_weights,
        "concentration_hhi": round(hhi, 0),
        "max_position_weight_pct": round(max_pos_w, 2),
        "permanent_cash_buffer_usd": round(perm_buf, 2),
        "deployable_cash_usd": deployable_cash,
        "max_sector_weight_pct": round(max_sec_pct, 1),
        "sector_cap_breaches": breached_sectors,
        "target_beta_min": round(t_beta_min, 2),
        "target_beta_max": round(t_beta_max, 2),
        "beta_band_status": beta_band_status,
        "max_holdings": max_holdings,
        "holdings_cap_status": holdings_cap_status,
        "max_core_weight_pct": round(max_core_w, 2),
        "max_swing_weight_pct": round(max_swing_w, 2),
        "min_position_weight_pct": round(min_pos_floor_w, 2),
        "cash_buffer_flexible": cash_buf_flex,
        "position_cap_breaches": position_cap_breaches,
        "sub_floor_positions": sub_floor_positions,
        "no_fly_breaches": no_fly_breaches,
        "bear_case_value": bear_case_value,
        "bear_case_drawdown_pct": bear_dd_pct,
        "base_case_value": base_case_value,
        "base_case_upside_pct": base_up_pct,
        "stress_spy_down_15_pnl": round(spy_down_15_pnl, 2),
        "upcoming_dividends": upcoming_dividends,
        "recent_transactions": recent_transactions,
        "extended_session": extended_session,
        "extended_pnl": extended_pnl,
        "extended_pnl_pct": extended_pnl_pct,
        "extended_quote_count": extended_quote_count,
        "extended_updated_at": extended_updated_at,
        "quote_date": quote_date.isoformat(),
        "market_state": dominant_market_state,
        "prepre_rollover": prepre_rollover,
        "day_pnl_label": day_pnl_label,
        "macro_alignment": macro_alignment,
    }


def upsert_holding(
    conn: sqlite3.Connection,
    symbol: str,
    shares: float,
    avg_cost: float,
    notes: str = "",
    commit: bool = True,
    stop_loss: Optional[float] = None,
    price_target: Optional[float] = None,
    target_weight_pct: Optional[float] = None,
    sleeve: str = "core",
    adjust_cash: bool = False,
    log_tx: bool = True,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")
    s_loss = _validate_opt_nonneg(stop_loss, "Stop loss")
    p_target = _validate_opt_nonneg(price_target, "Price target")
    t_wt = _validate_target_weight(target_weight_pct)
    norm_sleeve = normalize_sleeve(sleeve)

    prev = conn.execute(
        "SELECT shares, avg_cost FROM portfolio_holdings WHERE symbol = ?",
        (sym,),
    ).fetchone()
    old_shares = float(prev["shares"]) if prev else 0.0
    delta_shares = float(shares) - old_shares
    cash_delta = 0.0
    if adjust_cash and abs(delta_shares) > 1e-9:
        cur_cash = _get_cash(conn)
        cash_delta = round(-delta_shares * float(avg_cost), 2)
        _set_cash(conn, cur_cash + cash_delta, commit=False)

    _ensure_stock_row(conn, sym)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO portfolio_holdings (symbol, shares, avg_cost, stop_loss, price_target, target_weight_pct, sleeve, notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            shares = excluded.shares,
            avg_cost = excluded.avg_cost,
            stop_loss = excluded.stop_loss,
            price_target = excluded.price_target,
            target_weight_pct = excluded.target_weight_pct,
            sleeve = excluded.sleeve,
            notes = excluded.notes,
            created_at = COALESCE(portfolio_holdings.created_at, excluded.created_at),
            updated_at = excluded.updated_at
        """,
        (sym, float(shares), float(avg_cost), s_loss, p_target, t_wt, norm_sleeve, (notes or "").strip(), now_iso, now_iso),
    )
    if log_tx:
        _log_tx(
            conn,
            sym,
            "BUY" if prev is None else "EDIT",
            delta_shares,
            float(avg_cost),
            cash_delta,
            notes=notes,
        )
    _invalidate_portfolio_review(conn)
    if commit:
        record_portfolio_snapshot(conn, commit=False)
        conn.commit()
        try:
            from .theses import ensure_holding_theses

            ensure_holding_theses(conn)
        except Exception:
            pass
    return get_portfolio_summary(conn)


def update_holding(
    conn: sqlite3.Connection,
    symbol: str,
    shares: float,
    avg_cost: float,
    notes: str = "",
    stop_loss: Optional[float] = None,
    price_target: Optional[float] = None,
    target_weight_pct: Optional[float] = None,
    sleeve: Optional[str] = None,
    adjust_cash: bool = False,
    execution_price: Optional[float] = None,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    if shares <= 0:
        raise ValueError("Shares must be greater than 0.")
    if avg_cost < 0:
        raise ValueError("Average cost basis cannot be negative.")
    s_loss = _validate_opt_nonneg(stop_loss, "Stop loss")
    p_target = _validate_opt_nonneg(price_target, "Price target")
    t_wt = _validate_target_weight(target_weight_pct)

    prev = conn.execute(
        "SELECT shares, avg_cost, COALESCE(sleeve, 'core') AS sleeve FROM portfolio_holdings WHERE symbol = ?",
        (sym,),
    ).fetchone()
    if not prev:
        raise ValueError(f"Holding {sym} not found in portfolio.")
    old_shares = float(prev["shares"])
    old_cost = float(prev["avg_cost"])
    eff_sleeve = normalize_sleeve(sleeve, default=normalize_sleeve(prev["sleeve"]))
    delta_shares = float(shares) - old_shares
    cash_delta = 0.0
    realized_pnl: Optional[float] = None
    exec_px = float(execution_price) if execution_price is not None else float(avg_cost)

    if adjust_cash and abs(delta_shares) > 1e-9:
        cur_cash = _get_cash(conn)
        cash_delta = round(-delta_shares * exec_px, 2)
        _set_cash(conn, cur_cash + cash_delta, commit=False)
        if delta_shares < 0:
            realized_pnl = round(abs(delta_shares) * (exec_px - old_cost), 2)

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE portfolio_holdings
        SET shares = ?, avg_cost = ?, stop_loss = ?, price_target = ?, target_weight_pct = ?, sleeve = ?, notes = ?, updated_at = ?
        WHERE symbol = ?
        """,
        (float(shares), float(avg_cost), s_loss, p_target, t_wt, eff_sleeve, (notes or "").strip(), now_iso, sym),
    )
    tx_action = "ADD" if (adjust_cash and delta_shares > 1e-9) else ("TRIM" if (adjust_cash and delta_shares < -1e-9) else "EDIT")
    _log_tx(
        conn,
        sym,
        tx_action,
        delta_shares,
        exec_px,
        cash_delta,
        realized_pnl=realized_pnl,
        notes=notes,
    )
    _invalidate_portfolio_review(conn)
    record_portfolio_snapshot(conn, commit=False)
    conn.commit()
    try:
        from .theses import ensure_holding_theses

        ensure_holding_theses(conn)
    except Exception:
        pass
    return get_portfolio_summary(conn)


def update_holding_sleeve(
    conn: sqlite3.Connection,
    symbol: str,
    sleeve: str,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    row = conn.execute(
        "SELECT symbol FROM portfolio_holdings WHERE symbol = ?",
        (sym,),
    ).fetchone()
    if not row:
        raise ValueError(f"Holding {sym} not found in portfolio.")
    norm_sleeve = normalize_sleeve(sleeve)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE portfolio_holdings SET sleeve = ?, updated_at = ? WHERE symbol = ?",
        (norm_sleeve, now_iso, sym),
    )
    _invalidate_portfolio_review(conn)
    conn.commit()
    return get_portfolio_summary(conn)


def _fetch_atr_14(yahoo_symbol: str) -> Optional[float]:
    try:
        from .charts import fetch_chart_series

        res = fetch_chart_series(yahoo_symbol, "3M")
        atr = (res.get("technical_overview") or {}).get("atr_14")
        if atr is None:
            return None
        val = float(atr)
        if not math.isfinite(val) or val <= 0:
            return None
        return val
    except Exception:
        return None


def auto_plan_portfolio_levels(
    conn: sqlite3.Connection,
    *,
    symbol: Optional[str] = None,
    atr_multiplier: float = 2.0,
    overwrite: bool = False,
) -> Dict[str, Any]:
    clean_sym = (symbol or "").strip().upper() or None
    mult = float(atr_multiplier)
    if not math.isfinite(mult) or mult < 1.0 or mult > 4.0:
        raise ValueError("atr_multiplier must be between 1.0 and 4.0.")

    sql = """
        SELECT h.symbol, h.avg_cost, h.stop_loss, h.price_target,
               s.yahoo_symbol, s.price, s.beta_24m, s.sma_50, s.sma_200,
               s.model_bear_target, s.model_base_target, s.model_bull_target
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
    """
    params: List[Any] = []
    if clean_sym:
        sql += " WHERE UPPER(h.symbol) = ?"
        params.append(clean_sym)

    rows = conn.execute(sql, params).fetchall()
    if clean_sym and not rows:
        raise ValueError(f"{clean_sym} is not in your Portfolio.")

    atr_targets: List[Tuple[str, str]] = []
    for row in rows:
        if row["stop_loss"] is None or overwrite:
            sym = str(row["symbol"]).upper()
            ysym = str(row["yahoo_symbol"] or sym).strip().upper()
            atr_targets.append((sym, ysym))

    atr_map: Dict[str, Optional[float]] = {}
    if atr_targets:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {pool.submit(_fetch_atr_14, ysym): sym for sym, ysym in atr_targets}
            for fut, sym in futs.items():
                try:
                    atr_map[sym] = fut.result()
                except Exception:
                    atr_map[sym] = None

    now_iso = datetime.now(timezone.utc).isoformat()
    updated_any = False
    for row in rows:
        sym = str(row["symbol"]).upper()
        live_price = float(row["price"]) if row["price"] is not None else None
        avg_cost = float(row["avg_cost"])
        px = live_price if (live_price is not None and live_price > 0) else avg_cost
        if px is None or px <= 0:
            continue

        cur_stop = float(row["stop_loss"]) if row["stop_loss"] is not None else None
        cur_target = float(row["price_target"]) if row["price_target"] is not None else None
        if not overwrite and cur_stop is not None and cur_target is not None:
            continue

        sma_50 = float(row["sma_50"]) if row["sma_50"] is not None else None
        sma_200 = float(row["sma_200"]) if row["sma_200"] is not None else None
        m_bear = float(row["model_bear_target"]) if row["model_bear_target"] is not None else None
        m_base = float(row["model_base_target"]) if row["model_base_target"] is not None else None
        m_bull = float(row["model_bull_target"]) if row["model_bull_target"] is not None else None
        beta_val = float(row["beta_24m"]) if row["beta_24m"] is not None else None

        eff_stop = cur_stop
        if eff_stop is None or overwrite:
            min_stop = px * 0.85
            max_stop = px * 0.95
            atr_val = atr_map.get(sym)
            if atr_val is not None and atr_val > 0:
                raw_stop = px - mult * atr_val
            else:
                eff_beta = min(1.8, max(0.7, beta_val)) if (beta_val is not None and beta_val > 0) else 1.0
                cushion_pct = min(0.15, max(0.05, 0.08 * eff_beta))
                raw_stop = px * (1.0 - cushion_pct)
            clamped_stop = min(max_stop, max(min_stop, raw_stop))
            supports_in_band = [
                a for a in (sma_50, sma_200, m_bear) if a is not None and min_stop <= a <= clamped_stop
            ]
            if supports_in_band:
                chosen_stop = max(min_stop, min(max_stop, max(supports_in_band) * 0.99))
            else:
                chosen_stop = clamped_stop
            eff_stop = round(max(0.01, chosen_stop), 2)

        eff_target = cur_target
        if eff_target is None or overwrite:
            if m_base is not None and m_base >= px * 1.08:
                eff_target = round(m_base, 2)
            elif m_bull is not None and m_bull >= px * 1.08:
                eff_target = round(m_bull, 2)
            elif eff_stop is not None and px > eff_stop:
                eff_target = round(px + 2.5 * (px - eff_stop), 2)
            else:
                eff_target = round(px * 1.20, 2)

        conn.execute(
            """
            UPDATE portfolio_holdings
            SET stop_loss = ?, price_target = ?, updated_at = ?
            WHERE UPPER(symbol) = ?
            """,
            (eff_stop, eff_target, now_iso, sym),
        )
        updated_any = True

    if updated_any:
        _invalidate_portfolio_review(conn)
        conn.commit()
    return get_portfolio_summary(conn, include_extended=False)


def execute_trade(
    conn: sqlite3.Connection,
    symbol: str,
    action: str,
    shares: float,
    price: float,
    adjust_cash: bool = True,
    stop_loss: Optional[float] = None,
    price_target: Optional[float] = None,
    target_weight_pct: Optional[float] = None,
    notes: str = "",
    exit_tag: str = "",
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    act = (action or "").strip().lower()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    if act not in ("buy", "sell"):
        raise ValueError("Trade action must be 'buy' or 'sell'.")
    if shares <= 0:
        raise ValueError("Trade shares must be greater than 0.")
    if price < 0:
        raise ValueError("Trade price cannot be negative.")
    s_loss = _validate_opt_nonneg(stop_loss, "Stop loss")
    p_target = _validate_opt_nonneg(price_target, "Price target")
    t_wt = _validate_target_weight(target_weight_pct)

    existing = conn.execute(
        "SELECT shares, avg_cost, stop_loss, price_target, target_weight_pct, notes FROM portfolio_holdings WHERE symbol = ?",
        (sym,),
    ).fetchone()

    now_iso = datetime.now(timezone.utc).isoformat()
    if act == "buy":
        cash_delta = round(-float(shares) * float(price), 2) if adjust_cash else 0.0
        if adjust_cash:
            _set_cash(conn, _get_cash(conn) + cash_delta, commit=False)

        if existing:
            old_sh = float(existing["shares"])
            old_cost = float(existing["avg_cost"])
            new_sh = round(old_sh + float(shares), 6)
            new_cost = ((old_sh * old_cost) + (float(shares) * float(price))) / new_sh
            eff_stop = s_loss if s_loss is not None else existing["stop_loss"]
            eff_target = p_target if p_target is not None else existing["price_target"]
            eff_wt = t_wt if t_wt is not None else existing["target_weight_pct"]
            eff_notes = (notes or "").strip() or (existing["notes"] or "")
            conn.execute(
                """
                UPDATE portfolio_holdings
                SET shares = ?, avg_cost = ?, stop_loss = ?, price_target = ?, target_weight_pct = ?, notes = ?, updated_at = ?
                WHERE symbol = ?
                """,
                (new_sh, new_cost, eff_stop, eff_target, eff_wt, eff_notes, now_iso, sym),
            )
            _log_tx(conn, sym, "ADD", float(shares), float(price), cash_delta, notes=notes)
        else:
            upsert_holding(
                conn,
                sym,
                float(shares),
                float(price),
                notes=notes,
                commit=False,
                stop_loss=s_loss,
                price_target=p_target,
                target_weight_pct=t_wt,
                adjust_cash=False,
                log_tx=False,
            )
            _log_tx(conn, sym, "BUY", float(shares), float(price), cash_delta, notes=notes)
    else:
        if not existing:
            raise ValueError(f"Holding {sym} not found in portfolio.")
        old_sh = float(existing["shares"])
        old_cost = float(existing["avg_cost"])
        if float(shares) > old_sh + 1e-6:
            raise ValueError(f"Cannot sell {shares} shares of {sym} (only {old_sh} held).")
        sell_sh = min(float(shares), old_sh)
        realized_pnl = round((float(price) - old_cost) * sell_sh, 2)
        cash_delta = round(sell_sh * float(price), 2) if adjust_cash else 0.0
        if adjust_cash:
            _set_cash(conn, _get_cash(conn) + cash_delta, commit=False)

        rem_sh = round(old_sh - sell_sh, 6)
        if rem_sh <= 1e-6:
            conn.execute("DELETE FROM portfolio_holdings WHERE symbol = ?", (sym,))
            tx_action = "SELL"
        else:
            conn.execute(
                "UPDATE portfolio_holdings SET shares = ?, updated_at = ? WHERE symbol = ?",
                (rem_sh, now_iso, sym),
            )
            tx_action = "TRIM"
        _log_tx(
            conn,
            sym,
            tx_action,
            -sell_sh,
            float(price),
            cash_delta,
            realized_pnl=realized_pnl,
            notes=notes,
            exit_tag=exit_tag,
        )

    _invalidate_portfolio_review(conn)
    record_portfolio_snapshot(conn, commit=False)
    conn.commit()
    try:
        from .theses import ensure_holding_theses

        ensure_holding_theses(conn)
    except Exception:
        pass
    return get_portfolio_summary(conn)


def delete_holding(
    conn: sqlite3.Connection,
    symbol: str,
    adjust_cash: bool = False,
    sale_price: Optional[float] = None,
) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    row = conn.execute(
        """
        SELECT h.shares, h.avg_cost, s.price AS live_price
        FROM portfolio_holdings h
        LEFT JOIN stocks s ON s.symbol = h.symbol
        WHERE h.symbol = ?
        """,
        (sym,),
    ).fetchone()
    if not row:
        raise ValueError(f"Holding {sym} not found in portfolio.")

    shares = float(row["shares"])
    avg_cost = float(row["avg_cost"])
    live_px = float(row["live_price"]) if row["live_price"] is not None else None
    cash_delta = 0.0
    realized_pnl: Optional[float] = None
    used_px: Optional[float] = None
    if adjust_cash:
        used_px = float(sale_price) if sale_price is not None else (live_px if live_px is not None else avg_cost)
        if used_px < 0:
            raise ValueError("Sale price cannot be negative.")
        cash_delta = round(shares * used_px, 2)
        realized_pnl = round((used_px - avg_cost) * shares, 2)
        _set_cash(conn, _get_cash(conn) + cash_delta, commit=False)

    conn.execute("DELETE FROM portfolio_holdings WHERE symbol = ?", (sym,))
    _log_tx(
        conn,
        sym,
        "SELL" if adjust_cash else "REMOVE",
        -shares,
        used_px,
        cash_delta,
        realized_pnl=realized_pnl,
        notes="Closed position" if adjust_cash else "Removed position",
    )
    _invalidate_portfolio_review(conn)
    record_portfolio_snapshot(conn, commit=False)
    conn.commit()
    try:
        from .theses import ensure_holding_theses

        ensure_holding_theses(conn)
    except Exception:
        pass
    return get_portfolio_summary(conn)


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

    summary = get_portfolio_summary(conn)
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
    s_loss = _validate_opt_nonneg(getattr(payload, "stop_loss", None), "Stop loss")
    p_target = _validate_opt_nonneg(getattr(payload, "price_target", None), "Price target")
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
        running_cash = _get_cash(conn)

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

            _log_tx(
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
            _set_cash(conn, running_cash, commit=False)

        _ensure_stock_row(conn, buy_sym)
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
            _log_tx(conn, buy_sym, "ADD", buy_shares, buy_price, buy_cash_delta, notes=notes or "Swap buy")
        else:
            upsert_holding(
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
            _log_tx(conn, buy_sym, "BUY", buy_shares, buy_price, buy_cash_delta, notes=notes or "Swap buy")

        if remove_from_prebuy:
            conn.execute("DELETE FROM prebuy_items WHERE symbol = ?", (buy_sym,))

        _invalidate_portfolio_review(conn)
        record_portfolio_snapshot(conn, commit=False)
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
        "portfolio": get_portfolio_summary(conn),
        "prebuy": get_prebuy_summary(conn),
        "summary": summary_text,
        "sold_symbols": sold_symbols,
        "trimmed_symbols": trimmed_symbols,
        "buy_symbol": buy_sym,
        "net_cash_delta_usd": net_cash_delta,
        "realized_pnl_usd": round(total_realized_pnl, 2),
    }


def update_portfolio_cash(
    conn: sqlite3.Connection,
    cash: float,
    cash_apy_pct: Optional[float] = None,
) -> Dict[str, Any]:
    if cash < 0:
        raise ValueError("Cash balance cannot be negative.")
    if cash_apy_pct is not None and (cash_apy_pct < 0 or cash_apy_pct > 25):
        raise ValueError("Cash APY % must be between 0 and 25.")
    old_cash = _get_cash(conn)
    new_cash = _set_cash(conn, float(cash), commit=False)
    if cash_apy_pct is not None:
        _set_cash_apy(conn, float(cash_apy_pct), commit=False)
    delta = round(new_cash - old_cash, 2)
    if abs(delta) >= 0.01:
        _log_tx(conn, None, "CASH_SET", 0.0, None, delta, notes=f"Cash balance set to ${new_cash:,.2f}")
    _invalidate_portfolio_review(conn)
    record_portfolio_snapshot(conn, commit=False)
    conn.commit()
    try:
        from .theses import ensure_holding_theses

        ensure_holding_theses(conn)
    except Exception:
        pass
    return get_portfolio_summary(conn)


def apply_cash_flow(
    conn: sqlite3.Connection,
    action: str,
    amount: float,
    notes: str = "",
) -> Dict[str, Any]:
    act = (action or "").strip().lower()
    if act not in ("deposit", "withdraw", "set"):
        raise ValueError("Cash action must be 'deposit', 'withdraw', or 'set'.")
    old_cash = _get_cash(conn)
    if act == "set":
        if amount < 0:
            raise ValueError("Cash balance cannot be negative.")
        new_cash = _set_cash(conn, float(amount), commit=False)
        delta = round(new_cash - old_cash, 2)
        tx_act = "CASH_SET"
    elif act == "deposit":
        if amount <= 0:
            raise ValueError("Deposit amount must be greater than 0.")
        new_cash = _set_cash(conn, old_cash + float(amount), commit=False)
        delta = round(float(amount), 2)
        tx_act = "CASH_DEPOSIT"
    else:
        if amount <= 0:
            raise ValueError("Withdrawal amount must be greater than 0.")
        new_cash = _set_cash(conn, old_cash - float(amount), commit=False)
        delta = round(new_cash - old_cash, 2)
        tx_act = "CASH_WITHDRAW"

    _log_tx(conn, None, tx_act, 0.0, None, delta, notes=notes)
    _invalidate_portfolio_review(conn)
    record_portfolio_snapshot(conn, commit=False)
    conn.commit()
    try:
        from .theses import ensure_holding_theses

        ensure_holding_theses(conn)
    except Exception:
        pass
    return get_portfolio_summary(conn)


def list_transactions(conn: sqlite3.Connection, limit: int = 50) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, symbol, action, shares_delta, price, cash_delta, realized_pnl, notes,
               COALESCE(exit_tag, '') AS exit_tag, created_at
        FROM portfolio_transactions
        ORDER BY id DESC
        LIMIT ?
        """,
        (max(1, min(limit, 200)),),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "symbol": r["symbol"],
            "action": r["action"],
            "shares_delta": float(r["shares_delta"] or 0.0),
            "price": float(r["price"]) if r["price"] is not None else None,
            "cash_delta": float(r["cash_delta"] or 0.0),
            "realized_pnl": float(r["realized_pnl"]) if r["realized_pnl"] is not None else None,
            "notes": r["notes"] or "",
            "exit_tag": r["exit_tag"] or "",
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def update_transaction_meta(
    conn: sqlite3.Connection,
    tx_id: int,
    exit_tag: Optional[str] = None,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT id FROM portfolio_transactions WHERE id = ?",
        (int(tx_id),),
    ).fetchone()
    if not row:
        raise ValueError(f"Transaction #{tx_id} not found.")
    if exit_tag is not None:
        conn.execute(
            "UPDATE portfolio_transactions SET exit_tag = ? WHERE id = ?",
            (str(exit_tag).strip()[:48], int(tx_id)),
        )
    if notes is not None:
        conn.execute(
            "UPDATE portfolio_transactions SET notes = ? WHERE id = ?",
            (str(notes).strip(), int(tx_id)),
        )
    conn.commit()
    updated = conn.execute(
        """
        SELECT id, symbol, action, shares_delta, price, cash_delta, realized_pnl, notes,
               COALESCE(exit_tag, '') AS exit_tag, created_at
        FROM portfolio_transactions
        WHERE id = ?
        """,
        (int(tx_id),),
    ).fetchone()
    return {
        "id": int(updated["id"]),
        "symbol": updated["symbol"],
        "action": updated["action"],
        "shares_delta": float(updated["shares_delta"] or 0.0),
        "price": float(updated["price"]) if updated["price"] is not None else None,
        "cash_delta": float(updated["cash_delta"] or 0.0),
        "realized_pnl": float(updated["realized_pnl"]) if updated["realized_pnl"] is not None else None,
        "notes": updated["notes"] or "",
        "exit_tag": updated["exit_tag"] or "",
        "created_at": updated["created_at"],
    }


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


def delete_transaction(conn: sqlite3.Connection, tx_id: int) -> Dict[str, Any]:
    res = conn.execute("DELETE FROM portfolio_transactions WHERE id = ?", (int(tx_id),))
    if res.rowcount == 0:
        raise ValueError(f"Transaction #{tx_id} not found.")
    conn.commit()
    return get_portfolio_summary(conn)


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

    summary = get_portfolio_summary(conn)
    if summary["holdings"] or summary["cash"] > 0:
        record_portfolio_snapshot(conn, summary=summary, commit=True)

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
    summary = get_portfolio_summary(conn)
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
        summary = get_portfolio_summary(conn, include_extended=True)
    except Exception:
        summary = get_portfolio_summary(conn, include_extended=False)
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
        ov = get_markets_overview(force_refresh=False)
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
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=90)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25)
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


_CSV_SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,11}$")
_CSV_SKIP_SYMBOLS = {
    "CASH",
    "SPAXX",
    "FDRXX",
    "VMFXX",
    "SWVXX",
    "FCASH",
    "TOTAL",
    "ACCOUNTTOTAL",
    "PENDING",
    "PENDINGACTIVITY",
    "SUBTOTAL",
}
_CSV_VALID_SLEEVES = {"core", "turnaround", "swing"}


def _norm_csv_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")


def _parse_csv_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.lower() in {"n/a", "na", "none", "null", "-", "--"}:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1].strip()
    s = s.replace("$", "").replace(",", "").replace("%", "").strip()
    if not s:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    return -val if neg else val


def _pick_csv_value(row_norm: Dict[str, str], aliases: Tuple[str, ...]) -> Optional[str]:
    for alias in aliases:
        if alias in row_norm and row_norm[alias] is not None and str(row_norm[alias]).strip() != "":
            return str(row_norm[alias]).strip()
    return None


def export_portfolio_csv(conn: sqlite3.Connection) -> str:
    """Export current portfolio holdings as UTF-8 CSV."""
    rows = conn.execute(
        """
        SELECT symbol, shares, avg_cost, sleeve, stop_loss, price_target, target_weight_pct, notes
        FROM portfolio_holdings
        ORDER BY symbol ASC
        """
    ).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        ["symbol", "shares", "avg_cost", "sleeve", "stop_loss", "price_target", "target_weight_pct", "notes"]
    )
    for r in rows:
        writer.writerow(
            [
                r["symbol"],
                "" if r["shares"] is None else r["shares"],
                "" if r["avg_cost"] is None else r["avg_cost"],
                r["sleeve"] or "core",
                "" if r["stop_loss"] is None else r["stop_loss"],
                "" if r["price_target"] is None else r["price_target"],
                "" if r["target_weight_pct"] is None else r["target_weight_pct"],
                r["notes"] or "",
            ]
        )
    return buf.getvalue()


def import_portfolio_csv(
    conn: sqlite3.Connection,
    csv_text: str,
    *,
    mode: str = "upsert",
    adjust_cash: bool = False,
) -> Dict[str, Any]:
    """Import holdings from generic or broker-exported CSV (Fidelity, Schwab, Robinhood, etc.)."""
    clean_mode = (mode or "upsert").strip().lower()
    if clean_mode not in ("upsert", "replace"):
        raise ValueError("Import mode must be 'upsert' or 'replace'.")

    text = (csv_text or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("CSV text is empty.")

    lines = text.splitlines()
    symbol_aliases = ("symbol", "ticker", "stock", "security")
    header_idx: Optional[int] = None
    for idx, line in enumerate(lines[:10]):
        if not line.strip():
            continue
        parsed_cols = next(csv.reader([line]), [])
        norm_cols = {_norm_csv_col(c) for c in parsed_cols}
        if norm_cols & set(symbol_aliases):
            header_idx = idx
            break
    if header_idx is None:
        raise ValueError(
            "Could not find a symbol header column (expected one of: symbol, ticker, stock, security)."
        )

    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    parsed_rows: List[Dict[str, Any]] = []
    warnings: List[str] = []
    skipped_count = 0

    for row_num, raw_row in enumerate(reader, start=header_idx + 2):
        if not raw_row:
            continue
        row_norm: Dict[str, str] = {}
        for k, v in raw_row.items():
            if k is None:
                continue
            nk = _norm_csv_col(k)
            if nk and nk not in row_norm:
                row_norm[nk] = "" if v is None else str(v).strip()
        if not any(v for v in row_norm.values()):
            continue

        raw_sym = _pick_csv_value(row_norm, symbol_aliases) or ""
        sym = raw_sym.upper().strip().replace("*", "")
        sym_compact = re.sub(r"[^A-Z0-9]", "", sym)
        if not sym or sym_compact in _CSV_SKIP_SYMBOLS or "TOTAL" in sym_compact or not _CSV_SYMBOL_RE.match(sym):
            skipped_count += 1
            if raw_sym:
                warnings.append(f"Row {row_num}: skipped non-equity/summary symbol '{raw_sym}'.")
            continue

        shares_raw = _pick_csv_value(row_norm, ("shares", "quantity", "qty", "units", "position"))
        shares = _parse_csv_float(shares_raw)
        if shares is None or shares <= 0:
            skipped_count += 1
            warnings.append(f"Row {row_num} ({sym}): skipped missing/invalid shares '{shares_raw or ''}'.")
            continue

        avg_cost_raw = _pick_csv_value(
            row_norm,
            (
                "avg_cost",
                "average_cost",
                "average_cost_basis",
                "cost_basis_per_share",
                "cost_per_share",
                "avg_price",
                "unit_cost",
                "price",
                "last_price",
            ),
        )
        avg_cost = _parse_csv_float(avg_cost_raw)
        if avg_cost is None or avg_cost <= 0:
            total_basis_raw = _pick_csv_value(row_norm, ("cost_basis", "cost_basis_total", "total_cost"))
            total_basis = _parse_csv_float(total_basis_raw)
            if total_basis is not None and total_basis > 0:
                avg_cost = round(total_basis / shares, 6)
        if avg_cost is None or avg_cost <= 0:
            skipped_count += 1
            warnings.append(f"Row {row_num} ({sym}): skipped missing/invalid avg_cost.")
            continue

        raw_sleeve = (_pick_csv_value(row_norm, ("sleeve", "bucket", "strategy")) or "core").lower()
        sleeve = raw_sleeve if raw_sleeve in _CSV_VALID_SLEEVES else "core"

        stop_loss = _parse_csv_float(_pick_csv_value(row_norm, ("stop_loss", "stop")))
        price_target = _parse_csv_float(_pick_csv_value(row_norm, ("price_target", "target", "pt")))
        target_weight = _parse_csv_float(_pick_csv_value(row_norm, ("target_weight_pct", "target_weight")))
        notes = (_pick_csv_value(row_norm, ("notes", "note", "comment")) or "")[:500]

        parsed_rows.append(
            {
                "symbol": sym,
                "shares": shares,
                "avg_cost": avg_cost,
                "sleeve": sleeve,
                "stop_loss": stop_loss if (stop_loss is not None and stop_loss > 0) else None,
                "price_target": price_target if (price_target is not None and price_target > 0) else None,
                "target_weight_pct": (
                    target_weight if (target_weight is not None and 0 < target_weight <= 100) else None
                ),
                "notes": notes,
            }
        )

    if not parsed_rows:
        raise ValueError("No valid equity holdings found in CSV.")

    if clean_mode == "replace":
        conn.execute("DELETE FROM portfolio_holdings")
        conn.commit()

    imported_count = 0
    for item in parsed_rows:
        try:
            upsert_holding(
                conn,
                symbol=item["symbol"],
                shares=item["shares"],
                avg_cost=item["avg_cost"],
                stop_loss=item["stop_loss"],
                price_target=item["price_target"],
                target_weight_pct=item["target_weight_pct"],
                sleeve=item["sleeve"],
                adjust_cash=adjust_cash,
                notes=item["notes"],
            )
            imported_count += 1
        except ValueError as exc:
            skipped_count += 1
            warnings.append(f"{item['symbol']}: {exc}")

    return {
        "imported_count": imported_count,
        "skipped_count": skipped_count,
        "warnings": warnings[:25],
        "summary": get_portfolio_summary(conn),
    }
