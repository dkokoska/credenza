from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

_ET_TZ = ZoneInfo("America/New_York")
_BACKTEST_CACHE_KEY = "signal_backtest_summary_v1"
_BACKTEST_TTL_HOURS = 4

_LONG_ACTIONS = {"strong buy", "buy", "buy / stage", "top pick", "stage", "add"}
_SHORT_ACTIONS = {"avoid", "trim / watch stop", "sell", "trim", "reduce"}


def _today_et_str() -> str:
    return datetime.now(_ET_TZ).strftime("%Y-%m-%d")


def _action_to_direction(action: str) -> str:
    norm = str(action or "").strip().lower()
    if norm in _LONG_ACTIONS or norm.startswith("strong buy") or norm.startswith("buy"):
        return "long"
    if norm in _SHORT_ACTIONS or norm.startswith("avoid") or norm.startswith("sell") or norm.startswith("trim"):
        return "short"
    return "neutral"


def _round_opt(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f:  # NaN check
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def _ensure_ledger_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS signal_ledger (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            symbol TEXT NOT NULL,
            signal_date TEXT NOT NULL,
            action TEXT NOT NULL,
            direction TEXT NOT NULL DEFAULT 'long',
            conviction TEXT NOT NULL DEFAULT 'Medium',
            lens TEXT NOT NULL DEFAULT 'balanced',
            entry_price REAL,
            stop_loss REAL,
            target_price REAL,
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(source, symbol, signal_date, lens)
        )
        """
    )


def _lookup_price_on_or_before(conn: sqlite3.Connection, symbol: str, date_str: str) -> Optional[float]:
    row = conn.execute(
        "SELECT price FROM score_history WHERE symbol = ? AND date <= ? AND price IS NOT NULL AND price > 0 "
        "ORDER BY date DESC LIMIT 1",
        (symbol, date_str),
    ).fetchone()
    if row and row["price"]:
        return float(row["price"])
    srow = conn.execute(
        "SELECT price FROM stocks WHERE symbol = ? AND price IS NOT NULL AND price > 0",
        (symbol,),
    ).fetchone()
    if srow and srow["price"]:
        return float(srow["price"])
    return None


def _lookup_target_price(conn: sqlite3.Connection, symbol: str, date_str: str) -> Optional[float]:
    pt_row = conn.execute(
        "SELECT base_target FROM price_target_history WHERE symbol = ? AND date <= ? "
        "AND base_target IS NOT NULL AND base_target > 0 ORDER BY date DESC LIMIT 1",
        (symbol, date_str),
    ).fetchone()
    if pt_row and pt_row["base_target"]:
        return float(pt_row["base_target"])
    srow = conn.execute(
        "SELECT model_base_target FROM stocks WHERE symbol = ? "
        "AND model_base_target IS NOT NULL AND model_base_target > 0",
        (symbol,),
    ).fetchone()
    if srow and srow["model_base_target"]:
        return float(srow["model_base_target"])
    return None


def _lookup_prebuy_stop(conn: sqlite3.Connection, symbol: str) -> Optional[float]:
    try:
        row = conn.execute(
            "SELECT stop_loss FROM prebuy_items WHERE symbol = ? AND stop_loss IS NOT NULL AND stop_loss > 0",
            (symbol,),
        ).fetchone()
        if row and row["stop_loss"]:
            return float(row["stop_loss"])
    except Exception:
        pass
    return None


def record_signal_call(
    conn: sqlite3.Connection,
    *,
    source: str,
    symbol: str,
    action: str,
    conviction: str = "Medium",
    lens: str = "balanced",
    entry_price: Optional[float] = None,
    stop_loss: Optional[float] = None,
    target_price: Optional[float] = None,
    rationale: str = "",
    signal_date: Optional[str] = None,
    commit: bool = True,
) -> Optional[int]:
    """Record or upsert a structured Alpha AI/Quant signal into signal_ledger."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    clean_source = str(source or "stock_memo").strip().lower()
    clean_action = str(action or "Hold / Watch").strip()
    clean_lens = str(lens or "balanced").strip().lower() or "balanced"
    s_date = str(signal_date or _today_et_str())[:10]
    direction = _action_to_direction(clean_action)

    _ensure_ledger_table(conn)

    ep = _round_opt(entry_price, 4)
    if ep is None or ep <= 0:
        ep = _lookup_price_on_or_before(conn, sym, s_date)

    tp = _round_opt(target_price, 4)
    if tp is None or tp <= 0:
        tp = _lookup_target_price(conn, sym, s_date)

    sl = _round_opt(stop_loss, 4)
    if (sl is None or sl <= 0) and ep and ep > 0:
        pb_stop = _lookup_prebuy_stop(conn, sym)
        if pb_stop and direction == "long" and pb_stop < ep:
            sl = round(pb_stop, 2)
        elif direction == "long":
            sl = round(ep * 0.92, 2)
        elif direction == "short":
            sl = round(ep * 1.08, 2)

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO signal_ledger (
            source, symbol, signal_date, action, direction, conviction, lens,
            entry_price, stop_loss, target_price, rationale, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(source, symbol, signal_date, lens) DO UPDATE SET
            action = excluded.action,
            direction = excluded.direction,
            conviction = excluded.conviction,
            entry_price = COALESCE(excluded.entry_price, signal_ledger.entry_price),
            stop_loss = COALESCE(excluded.stop_loss, signal_ledger.stop_loss),
            target_price = COALESCE(excluded.target_price, signal_ledger.target_price),
            rationale = CASE WHEN excluded.rationale != '' THEN excluded.rationale ELSE signal_ledger.rationale END
        """,
        (
            clean_source,
            sym,
            s_date,
            clean_action,
            direction,
            str(conviction or "Medium").strip().title(),
            clean_lens,
            ep,
            sl,
            tp,
            str(rationale or "").strip()[:280],
            now_iso,
        ),
    )
    if commit:
        conn.commit()
    row = conn.execute(
        "SELECT id FROM signal_ledger WHERE source = ? AND symbol = ? AND signal_date = ? AND lens = ?",
        (clean_source, sym, s_date, clean_lens),
    ).fetchone()
    return int(row["id"]) if row else None


def backfill_signal_ledger(conn: sqlite3.Connection) -> int:
    """Idempotently backfill signal_ledger from cached memos, morning briefs, and score_history."""
    _ensure_ledger_table(conn)
    count = 0

    # 1. Existing cached Stock Memos
    try:
        memo_rows = conn.execute(
            "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'memo:%'"
        ).fetchall()
        for r in memo_rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except Exception:
                continue
            sym = str(payload.get("symbol") or "").strip().upper()
            if not sym:
                continue
            verdict = str(payload.get("verdict") or "Hold / Watch")
            conv = str(payload.get("conviction") or "Medium")
            lens = str(payload.get("lens") or "balanced")
            gen_at = str(payload.get("generated_at") or "")[:10] or _today_et_str()
            summary = str(payload.get("executive_summary") or "")[:240]
            if record_signal_call(
                conn,
                source="stock_memo",
                symbol=sym,
                action=verdict,
                conviction=conv,
                lens=lens,
                rationale=summary,
                signal_date=gen_at,
                commit=False,
            ):
                count += 1
    except Exception:
        pass

    # 2. Existing cached Morning Brief action calls
    try:
        brief_rows = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key LIKE 'brief:%'"
        ).fetchall()
        for r in brief_rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except Exception:
                continue
            b_date = str(payload.get("market_date_et") or payload.get("generated_at") or "")[:10] or _today_et_str()
            for call in payload.get("action_calls") or []:
                if not isinstance(call, dict):
                    continue
                sym = str(call.get("symbol") or "").strip().upper()
                if not sym:
                    continue
                if record_signal_call(
                    conn,
                    source="morning_brief",
                    symbol=sym,
                    action=str(call.get("action") or "Watch"),
                    conviction="Medium",
                    lens="balanced",
                    rationale=str(call.get("rationale") or "")[:240],
                    signal_date=b_date,
                    commit=False,
                ):
                    count += 1
    except Exception:
        pass

    # 3. Historical quant Strong Buy / Avoid transitions sampled at most once per 14d per (symbol, tier)
    try:
        sh_rows = conn.execute(
            "SELECT symbol, date, composite_score, price, signal_tier, model_base_target "
            "FROM score_history "
            "WHERE signal_tier IN ('Strong Buy', 'Avoid') AND price IS NOT NULL AND price > 0 "
            "ORDER BY symbol ASC, date ASC"
        ).fetchall()
        last_sampled: Dict[Tuple[str, str], datetime] = {}
        for r in sh_rows:
            sym = str(r["symbol"] or "").strip().upper()
            tier = str(r["signal_tier"] or "").strip()
            d_str = str(r["date"] or "")[:10]
            if not sym or not tier or len(d_str) != 10:
                continue
            try:
                dt = datetime.strptime(d_str, "%Y-%m-%d")
            except ValueError:
                continue
            key = (sym, tier)
            prev_dt = last_sampled.get(key)
            if prev_dt is not None and (dt - prev_dt).days < 14:
                continue
            last_sampled[key] = dt
            score_val = _round_opt(r["composite_score"], 1)
            rat = f"Quant {tier} signal (score {score_val})" if score_val is not None else f"Quant {tier} signal"
            if record_signal_call(
                conn,
                source="quant_history",
                symbol=sym,
                action=tier,
                conviction="High" if (score_val is not None and (score_val >= 80 or score_val <= 30)) else "Medium",
                lens="balanced",
                entry_price=r["price"],
                target_price=r["model_base_target"],
                rationale=rat,
                signal_date=d_str,
                commit=False,
            ):
                count += 1
    except Exception:
        pass

    conn.commit()
    return count


def _fetch_forward_ohlc_map(symbols: List[str], min_date: str) -> Dict[str, List[Dict[str, Any]]]:
    """Batch-download OHLC forward bars (+ SPY) via yfinance. Disabled in offline test mode."""
    if os.environ.get("CREDENZA_TESTING") == "1" or not symbols:
        return {}
    try:
        import yfinance as yf
    except Exception:
        return {}

    tickers = sorted({s.strip().upper() for s in symbols if s and s.strip()} | {"SPY"})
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
                close_v = row.get("Close")
                if close_v is None or close_v != close_v:
                    continue
                open_v = row.get("Open", close_v)
                high_v = row.get("High", close_v)
                low_v = row.get("Low", close_v)
                bars.append(
                    {
                        "date": str(idx)[:10],
                        "open": float(open_v if open_v == open_v else close_v),
                        "high": float(high_v if high_v == high_v else close_v),
                        "low": float(low_v if low_v == low_v else close_v),
                        "close": float(close_v),
                    }
                )
            if bars:
                out[sym] = sorted(bars, key=lambda b: b["date"])
        except Exception:
            continue
    return out


def evaluate_signal_path(
    entry_price: float,
    direction: str,
    stop_loss: Optional[float],
    target_price: Optional[float],
    forward_bars: List[Dict[str, Any]],
    spy_bars: List[Dict[str, Any]],
    signal_date: str,
) -> Dict[str, Any]:
    """Deterministically evaluate a signal's 5d/14d/30d returns vs SPY and stop/target path."""
    empty: Dict[str, Any] = {
        "ret_5d_pct": None,
        "ret_14d_pct": None,
        "ret_30d_pct": None,
        "alpha_5d_pct": None,
        "alpha_14d_pct": None,
        "alpha_30d_pct": None,
        "latest_return_pct": None,
        "days_elapsed": 0,
        "path_outcome": "open",
        "exit_price": None,
        "exit_date": None,
        "path_return_pct": None,
    }
    if not entry_price or entry_price <= 0:
        return empty

    bars = [b for b in sorted(forward_bars, key=lambda x: x["date"]) if str(b["date"])[:10] > signal_date[:10]]
    if not bars:
        return empty

    spy_after = [b for b in sorted(spy_bars, key=lambda x: x["date"]) if str(b["date"])[:10] > signal_date[:10]]
    spy_before = [b for b in sorted(spy_bars, key=lambda x: x["date"]) if str(b["date"])[:10] <= signal_date[:10]]
    spy_base = spy_before[-1]["close"] if spy_before else (spy_after[0]["open"] if spy_after else None)
    spy_by_date = {str(b["date"])[:10]: b["close"] for b in spy_after}

    sign = -1.0 if direction == "short" else 1.0

    def _horizon_metrics(n: int) -> Tuple[Optional[float], Optional[float]]:
        if len(bars) < n:
            return None, None
        b = bars[n - 1]
        raw_ret = (b["close"] - entry_price) / entry_price * 100.0
        dir_ret = raw_ret * sign if direction in ("long", "short") else raw_ret
        alpha = None
        if spy_base and spy_base > 0:
            spy_close = spy_by_date.get(str(b["date"])[:10])
            if spy_close is not None:
                spy_ret = (spy_close - spy_base) / spy_base * 100.0
                if direction == "long":
                    alpha = dir_ret - spy_ret
                elif direction == "short":
                    alpha = spy_ret - raw_ret
                else:
                    alpha = raw_ret - spy_ret
        return round(dir_ret, 2), round(alpha, 2) if alpha is not None else None

    r5, a5 = _horizon_metrics(5)
    r14, a14 = _horizon_metrics(14)
    r30, a30 = _horizon_metrics(30)

    latest_raw = (bars[-1]["close"] - entry_price) / entry_price * 100.0
    latest_dir = latest_raw * sign if direction in ("long", "short") else latest_raw

    path_outcome = "open"
    exit_price: Optional[float] = None
    exit_date: Optional[str] = None
    path_return_pct: Optional[float] = None

    sim_bars = bars[:30]
    if direction == "long":
        for b in sim_bars:
            if stop_loss is not None and stop_loss > 0 and b["open"] < stop_loss:
                exit_price = min(stop_loss, b["open"])
                exit_date = str(b["date"])[:10]
                path_outcome = "stop_hit"
                break
            if stop_loss is not None and stop_loss > 0 and b["low"] <= stop_loss:
                exit_price = stop_loss
                exit_date = str(b["date"])[:10]
                path_outcome = "stop_hit"
                break
            if target_price is not None and target_price > entry_price and b["high"] >= target_price:
                exit_price = target_price
                exit_date = str(b["date"])[:10]
                path_outcome = "target_hit"
                break
    elif direction == "short":
        for b in sim_bars:
            if stop_loss is not None and stop_loss > 0 and b["open"] > stop_loss:
                exit_price = max(stop_loss, b["open"])
                exit_date = str(b["date"])[:10]
                path_outcome = "stop_hit"
                break
            if stop_loss is not None and stop_loss > 0 and b["high"] >= stop_loss:
                exit_price = stop_loss
                exit_date = str(b["date"])[:10]
                path_outcome = "stop_hit"
                break
            if target_price is not None and 0 < target_price < entry_price and b["low"] <= target_price:
                exit_price = target_price
                exit_date = str(b["date"])[:10]
                path_outcome = "target_hit"
                break

    if exit_price is not None:
        raw_exit = (exit_price - entry_price) / entry_price * 100.0
        path_return_pct = round(raw_exit * sign, 2)
    else:
        exit_price = round(bars[-1]["close"], 2)
        exit_date = str(bars[-1]["date"])[:10]
        path_outcome = "expired" if len(bars) >= 30 else "open"
        path_return_pct = round(latest_dir, 2)

    return {
        "ret_5d_pct": r5,
        "ret_14d_pct": r14,
        "ret_30d_pct": r30,
        "alpha_5d_pct": a5,
        "alpha_14d_pct": a14,
        "alpha_30d_pct": a30,
        "latest_return_pct": round(latest_dir, 2),
        "days_elapsed": len(bars),
        "path_outcome": path_outcome,
        "exit_price": round(exit_price, 2) if exit_price is not None else None,
        "exit_date": exit_date,
        "path_return_pct": path_return_pct,
    }


def _avg(vals: List[float]) -> Optional[float]:
    return round(sum(vals) / len(vals), 2) if vals else None


def _win_rate(vals: List[float]) -> Optional[float]:
    if not vals:
        return None
    wins = sum(1 for v in vals if v > 0)
    return round(wins / len(vals) * 100.0, 1)


def _compute_attribution(rows: List[Dict[str, Any]], key: str) -> List[Dict[str, Any]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        gk = str(r.get(key) or "unknown")
        groups.setdefault(gk, []).append(r)

    out: List[Dict[str, Any]] = []
    for gk, items in groups.items():
        directional = [i for i in items if i["direction"] in ("long", "short")]
        r14 = [i["ret_14d_pct"] for i in directional if i["ret_14d_pct"] is not None]
        a14 = [i["alpha_14d_pct"] for i in directional if i["alpha_14d_pct"] is not None]
        tgt = sum(1 for i in directional if i["path_outcome"] == "target_hit")
        stp = sum(1 for i in directional if i["path_outcome"] == "stop_hit")
        out.append(
            {
                "label": gk,
                "count": len(items),
                "directional_count": len(directional),
                "evaluated_14d": len(r14),
                "win_rate_14d_pct": _win_rate(r14),
                "avg_return_14d_pct": _avg(r14),
                "avg_alpha_14d_pct": _avg(a14),
                "target_hits": tgt,
                "stop_hits": stp,
            }
        )
    out.sort(key=lambda x: (x["count"], x["win_rate_14d_pct"] or -1), reverse=True)
    return out


def _compute_streaks(returns: List[float]) -> Tuple[int, int]:
    max_w = max_l = cur_w = cur_l = 0
    for v in returns:
        if v > 0:
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        elif v < 0:
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)
    return max_w, max_l


def _summarize_rows(rows: List[Dict[str, Any]], generated_at: str) -> Dict[str, Any]:
    directional = [r for r in rows if r["direction"] in ("long", "short")]
    r5 = [r["ret_5d_pct"] for r in directional if r["ret_5d_pct"] is not None]
    r14 = [r["ret_14d_pct"] for r in directional if r["ret_14d_pct"] is not None]
    r30 = [r["ret_30d_pct"] for r in directional if r["ret_30d_pct"] is not None]
    a14 = [r["alpha_14d_pct"] for r in directional if r["alpha_14d_pct"] is not None]

    # Profit factor on resolved path returns or 14d returns
    pf_basis = [
        r["path_return_pct"]
        for r in directional
        if r["path_outcome"] in ("target_hit", "stop_hit", "expired") and r["path_return_pct"] is not None
    ] or r14
    gross_gain = sum(v for v in pf_basis if v > 0)
    gross_loss = abs(sum(v for v in pf_basis if v < 0))
    profit_factor = round(gross_gain / gross_loss, 2) if gross_loss > 0 else (None if not gross_gain else 99.0)

    resolved_directional = [r for r in directional if r["path_outcome"] in ("target_hit", "stop_hit")]
    tgt_hits = sum(1 for r in directional if r["path_outcome"] == "target_hit")
    stp_hits = sum(1 for r in directional if r["path_outcome"] == "stop_hit")
    denom = len(directional) if directional else 0
    tgt_rate = round(tgt_hits / denom * 100.0, 1) if denom else None
    stp_rate = round(stp_hits / denom * 100.0, 1) if denom else None

    chron_returns = [
        r["ret_14d_pct"]
        for r in sorted(directional, key=lambda x: x["signal_date"])
        if r["ret_14d_pct"] is not None
    ]
    max_w, max_l = _compute_streaks(chron_returns)

    return {
        "generated_at": generated_at,
        "total_signals": len(rows),
        "directional_signals": len(directional),
        "evaluated_14d": len(r14),
        "resolved_paths": len(resolved_directional),
        "win_rate_5d_pct": _win_rate(r5),
        "win_rate_14d_pct": _win_rate(r14),
        "win_rate_30d_pct": _win_rate(r30),
        "avg_return_14d_pct": _avg(r14),
        "avg_alpha_14d_pct": _avg(a14),
        "target_hit_rate_pct": tgt_rate,
        "stop_hit_rate_pct": stp_rate,
        "profit_factor": profit_factor,
        "max_win_streak": max_w,
        "max_loss_streak": max_l,
        "by_source": _compute_attribution(rows, "source"),
        "by_verdict": _compute_attribution(rows, "action"),
        "signals": rows,
    }


def run_signal_backtest(
    conn: sqlite3.Connection,
    *,
    force_refresh: bool = False,
    source_filter: str = "all",
) -> Dict[str, Any]:
    """Backfill and grade all recorded Alpha signals against forward OHLC bars and SPY."""
    _ensure_ledger_table(conn)
    clean_filter = str(source_filter or "all").strip().lower() or "all"

    cached_rows: Optional[List[Dict[str, Any]]] = None
    cached_gen_at = ""
    if not force_refresh:
        try:
            crow = conn.execute(
                "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
                (_BACKTEST_CACHE_KEY,),
            ).fetchone()
            if crow and crow["payload_json"]:
                payload = json.loads(crow["payload_json"])
                gen_str = str(payload.get("generated_at") or "")
                if gen_str:
                    dt = datetime.fromisoformat(gen_str.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if datetime.now(timezone.utc) - dt < timedelta(hours=_BACKTEST_TTL_HOURS):
                        cached_rows = payload.get("signals")
                        cached_gen_at = gen_str
        except Exception:
            cached_rows = None

    if cached_rows is None:
        backfill_signal_ledger(conn)
        raw_rows = conn.execute(
            "SELECT * FROM signal_ledger ORDER BY signal_date DESC, id DESC LIMIT 400"
        ).fetchall()
        symbols = sorted({str(r["symbol"]).upper() for r in raw_rows})
        min_date = min((str(r["signal_date"])[:10] for r in raw_rows), default=_today_et_str())
        ohlc_map = _fetch_forward_ohlc_map(symbols, min_date)
        spy_bars = ohlc_map.get("SPY") or []

        # Fallback current price map for offline / same-day mark-to-market
        live_price_map: Dict[str, float] = {}
        if symbols:
            placeholders = ",".join("?" for _ in symbols)
            for srow in conn.execute(
                f"SELECT symbol, price FROM stocks WHERE symbol IN ({placeholders}) AND price IS NOT NULL",
                symbols,
            ).fetchall():
                live_price_map[str(srow["symbol"]).upper()] = float(srow["price"])

        evaluated: List[Dict[str, Any]] = []
        for r in raw_rows:
            sym = str(r["symbol"]).upper()
            ep = _round_opt(r["entry_price"], 2)
            sl = _round_opt(r["stop_loss"], 2)
            tp = _round_opt(r["target_price"], 2)
            direction = str(r["direction"] or "neutral")
            s_date = str(r["signal_date"])[:10]
            bars = ohlc_map.get(sym) or []

            if bars and ep and ep > 0:
                metrics = evaluate_signal_path(ep, direction, sl, tp, bars, spy_bars, s_date)
            else:
                cur_p = live_price_map.get(sym)
                latest_ret = None
                if cur_p and ep and ep > 0:
                    raw_ret = (cur_p - ep) / ep * 100.0
                    latest_ret = round(raw_ret * (-1.0 if direction == "short" else 1.0), 2)
                metrics = {
                    "ret_5d_pct": None,
                    "ret_14d_pct": None,
                    "ret_30d_pct": None,
                    "alpha_5d_pct": None,
                    "alpha_14d_pct": None,
                    "alpha_30d_pct": None,
                    "latest_return_pct": latest_ret,
                    "days_elapsed": 0,
                    "path_outcome": "open",
                    "exit_price": round(cur_p, 2) if cur_p else None,
                    "exit_date": None,
                    "path_return_pct": latest_ret,
                }

            evaluated.append(
                {
                    "id": int(r["id"]),
                    "source": str(r["source"]),
                    "symbol": sym,
                    "signal_date": s_date,
                    "action": str(r["action"]),
                    "direction": direction,
                    "conviction": str(r["conviction"] or "Medium"),
                    "lens": str(r["lens"] or "balanced"),
                    "entry_price": ep,
                    "stop_loss": sl,
                    "target_price": tp,
                    "rationale": str(r["rationale"] or ""),
                    **metrics,
                }
            )

        cached_gen_at = datetime.now(timezone.utc).isoformat()
        cached_rows = evaluated
        try:
            full_summary = _summarize_rows(cached_rows, cached_gen_at)
            conn.execute(
                "INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(cache_key) DO UPDATE SET payload_json = excluded.payload_json, "
                "model_used = excluded.model_used, created_at = excluded.created_at",
                (_BACKTEST_CACHE_KEY, json.dumps(full_summary), "deterministic", cached_gen_at),
            )
            conn.commit()
        except Exception:
            pass

    filtered = (
        cached_rows
        if clean_filter == "all"
        else [r for r in cached_rows if str(r.get("source") or "").lower() == clean_filter]
    )
    return _summarize_rows(filtered, cached_gen_at or datetime.now(timezone.utc).isoformat())
