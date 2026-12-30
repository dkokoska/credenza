"""Metis Portfolio — nightly 6:00 PM ET Long/Short paper-trading game for Alpha.

Manages a $100,000 Long/Short paper book across seasons:
- Max 10 open slots (5 Long Rising Stars / 5 Short Floundering picks)
- Max 20% gross exposure per ticker, no duplicate ticker on opposite sides
- Conviction tranches ($5k low / $7.5k medium / $10k high) + active 6 PM PM review
- Intraday OHLC stop-loss / take-profit execution (with gap-open fills)
- Hybrid quant shortlist (~540 equities + cached Quiver/Fed/10-Q/YT signals)
- Primary Cloud LLM PM call once per trading day (with deterministic quant fallback)
- Normalized equity curve vs. SPY and the user's real Alpha portfolio
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import html
import json
import logging
import math
import os
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ...core.llm import call_gemini_cloud_only_json

logger = logging.getLogger(__name__)

DEFAULT_STARTING_CAPITAL = 100_000.0
DEFAULT_MAX_LONGS = 5
DEFAULT_MAX_SHORTS = 5
DEFAULT_MAX_GROSS_PCT = 0.20
DEFAULT_RUN_HOUR_ET = 18

CONVICTION_TRANCHES = {
    "high": 10_000.0,
    "medium": 7_500.0,
    "low": 5_000.0,
}
SCALE_TRANCHE_SIZE = 5_000.0


def _et_zone():
    try:
        return ZoneInfo("America/New_York")
    except Exception:
        return timezone(timedelta(hours=-5))


def now_et(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(_et_zone())


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm for Easter Sunday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _observed_date(d: date) -> date:
    if d.weekday() == 5:  # Saturday -> Friday
        return d - timedelta(days=1)
    if d.weekday() == 6:  # Sunday -> Monday
        return d + timedelta(days=1)
    return d


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        nxt = date(year + 1, 1, 1)
    else:
        nxt = date(year, month + 1, 1)
    last = nxt - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def nyse_holidays(year: int) -> set[date]:
    holidays = {
        _observed_date(date(year, 1, 1)),   # New Year's Day
        _nth_weekday(year, 1, 0, 3),        # MLK Day
        _nth_weekday(year, 2, 0, 3),        # Presidents' Day
        _easter_sunday(year) - timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),          # Memorial Day
        _observed_date(date(year, 6, 19)),  # Juneteenth
        _observed_date(date(year, 7, 4)),   # Independence Day
        _nth_weekday(year, 9, 0, 1),        # Labor Day
        _nth_weekday(year, 11, 3, 4),       # Thanksgiving Day
        _observed_date(date(year, 12, 25)), # Christmas Day
    }
    # If Jan 1 of next year falls on Saturday, NYSE observes it on Dec 31 of this year
    next_ny = date(year + 1, 1, 1)
    if next_ny.weekday() == 5:
        holidays.add(date(year, 12, 31))
    return holidays


def is_us_market_day(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    return d not in nyse_holidays(d.year)


def _trading_days_between(start_iso: str, end_iso: str) -> int:
    try:
        s = date.fromisoformat(str(start_iso)[:10])
        e = date.fromisoformat(str(end_iso)[:10])
    except Exception:
        return 0
    if e <= s:
        return 0
    days = 0
    cur = s + timedelta(days=1)
    while cur <= e:
        if is_us_market_day(cur):
            days += 1
        cur += timedelta(days=1)
    return days


def _next_run_et_iso(now_utc: Optional[datetime] = None, ran_today: bool = False) -> str:
    et = now_et(now_utc)
    cand = et.date()
    if not is_us_market_day(cand) or et.hour >= DEFAULT_RUN_HOUR_ET or ran_today:
        cand += timedelta(days=1)
        while not is_us_market_day(cand):
            cand += timedelta(days=1)
    target = datetime(cand.year, cand.month, cand.day, DEFAULT_RUN_HOUR_ET, 0, tzinfo=_et_zone())
    return target.isoformat()


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None or val == "":
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _load_json(raw: Any, fallback: Any) -> Any:
    if raw is None or raw == "":
        return fallback
    if isinstance(raw, (dict, list)):
        return raw
    try:
        parsed = json.loads(str(raw))
        return parsed
    except Exception:
        return fallback


def ensure_metis_portfolio_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS metis_portfolio_seasons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            starting_capital REAL NOT NULL DEFAULT 100000.0,
            cash REAL NOT NULL DEFAULT 100000.0,
            realized_pnl REAL NOT NULL DEFAULT 0.0,
            spy_start_price REAL,
            user_start_equity REAL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            config_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS metis_portfolio_positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            season_id INTEGER NOT NULL,
            symbol TEXT NOT NULL,
            company_name TEXT,
            sector TEXT,
            side TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            shares REAL NOT NULL,
            avg_entry_price REAL NOT NULL,
            entry_notional REAL NOT NULL,
            tranches_count INTEGER NOT NULL DEFAULT 1,
            tranches_json TEXT NOT NULL DEFAULT '[]',
            stop_loss REAL,
            take_profit REAL,
            initial_stop_loss REAL,
            trailing_stop_active INTEGER NOT NULL DEFAULT 0,
            conviction TEXT NOT NULL DEFAULT 'medium',
            entry_score REAL,
            thesis TEXT,
            catalysts_json TEXT NOT NULL DEFAULT '[]',
            opened_date TEXT NOT NULL,
            opened_at TEXT NOT NULL,
            closed_date TEXT,
            closed_at TEXT,
            exit_price REAL,
            exit_reason TEXT,
            realized_pnl REAL,
            realized_pnl_pct REAL,
            last_reviewed_date TEXT,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_mp_pos_season_status
            ON metis_portfolio_positions(season_id, status);

        CREATE TABLE IF NOT EXISTS metis_portfolio_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            season_id INTEGER NOT NULL,
            trade_date TEXT NOT NULL,
            run_at TEXT NOT NULL,
            engine_mode TEXT NOT NULL,
            model_used TEXT,
            rising_star_symbol TEXT,
            rising_star_thesis TEXT,
            rising_star_action TEXT,
            floundering_symbol TEXT,
            floundering_thesis TEXT,
            floundering_action TEXT,
            journal_entry TEXT NOT NULL,
            market_note TEXT,
            actions_json TEXT NOT NULL DEFAULT '[]',
            shortlist_json TEXT NOT NULL DEFAULT '{}',
            UNIQUE(season_id, trade_date)
        );

        CREATE TABLE IF NOT EXISTS metis_portfolio_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            season_id INTEGER NOT NULL,
            position_id INTEGER,
            trade_date TEXT NOT NULL,
            event_type TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            shares REAL,
            price REAL,
            notional REAL,
            realized_pnl REAL,
            note TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_mp_events_season_date
            ON metis_portfolio_events(season_id, trade_date DESC, id DESC);

        CREATE TABLE IF NOT EXISTS metis_portfolio_snapshots (
            season_id INTEGER NOT NULL,
            trade_date TEXT NOT NULL,
            equity REAL NOT NULL,
            cash REAL NOT NULL,
            gross_exposure REAL NOT NULL,
            net_exposure REAL NOT NULL,
            realized_pnl REAL NOT NULL,
            unrealized_pnl REAL NOT NULL,
            open_longs INTEGER NOT NULL,
            open_shorts INTEGER NOT NULL,
            spy_price REAL,
            spy_normalized REAL,
            user_portfolio_value REAL,
            user_normalized REAL,
            recorded_at TEXT NOT NULL,
            PRIMARY KEY (season_id, trade_date)
        );
        """
    )


def _default_season_config() -> Dict[str, Any]:
    return {
        "telegram_enabled": False,
        "max_longs": DEFAULT_MAX_LONGS,
        "max_shorts": DEFAULT_MAX_SHORTS,
        "max_gross_pct": DEFAULT_MAX_GROSS_PCT,
        "run_hour_et": DEFAULT_RUN_HOUR_ET,
    }


def _get_spy_price(conn: sqlite3.Connection) -> Optional[float]:
    for sym in ("SPY", "^GSPC"):
        try:
            row = conn.execute(
                "SELECT price FROM stocks WHERE UPPER(symbol) = ? LIMIT 1",
                (sym,),
            ).fetchone()
            if row and row[0] and float(row[0]) > 0:
                return float(row[0])
        except Exception:
            continue
    return None


def _get_user_portfolio_equity(conn: sqlite3.Connection) -> Optional[float]:
    try:
        snap = conn.execute(
            "SELECT total_value FROM portfolio_snapshots ORDER BY date DESC LIMIT 1"
        ).fetchone()
        if snap and snap[0] and float(snap[0]) > 0:
            return float(snap[0])
    except Exception:
        pass
    try:
        cash = 0.0
        srow = conn.execute("SELECT value FROM settings WHERE key = 'portfolio_cash'").fetchone()
        if srow and srow[0]:
            try:
                cash = max(0.0, float(json.loads(str(srow[0]))))
            except Exception:
                cash = max(0.0, float(srow[0]))
        rows = conn.execute(
            """
            SELECT h.shares, COALESCE(s.price, h.avg_cost, 0)
            FROM portfolio_holdings h
            LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
            WHERE h.shares > 0
            """
        ).fetchall()
        eq = sum(float(r[0] or 0) * float(r[1] or 0) for r in rows)
        total = cash + eq
        return round(total, 2) if total > 0 else None
    except Exception:
        return None


def ensure_active_season(conn: sqlite3.Connection, *, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    ensure_metis_portfolio_tables(conn)
    row = conn.execute(
        "SELECT * FROM metis_portfolio_seasons WHERE status = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if row is not None:
        return _row_to_season(row)

    ts = (now_utc or datetime.now(timezone.utc)).isoformat()
    spy_px = _get_spy_price(conn)
    user_eq = _get_user_portfolio_equity(conn)
    cfg = _default_season_config()
    cur = conn.execute(
        """
        INSERT INTO metis_portfolio_seasons
            (name, status, starting_capital, cash, realized_pnl, spy_start_price, user_start_equity, started_at, config_json)
        VALUES (?, 'active', ?, ?, 0.0, ?, ?, ?, ?)
        """,
        ("Season 1", DEFAULT_STARTING_CAPITAL, DEFAULT_STARTING_CAPITAL, spy_px, user_eq, ts, json.dumps(cfg)),
    )
    conn.commit()
    created = conn.execute(
        "SELECT * FROM metis_portfolio_seasons WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return _row_to_season(created)


def _row_to_season(row: sqlite3.Row) -> Dict[str, Any]:
    cfg = _default_season_config()
    raw_cfg = _load_json(row["config_json"], {})
    if isinstance(raw_cfg, dict):
        cfg.update(raw_cfg)
    return {
        "id": int(row["id"]),
        "name": str(row["name"]),
        "status": str(row["status"]),
        "starting_capital": round(float(row["starting_capital"] or DEFAULT_STARTING_CAPITAL), 2),
        "cash": round(float(row["cash"] or 0.0), 2),
        "realized_pnl": round(float(row["realized_pnl"] or 0.0), 2),
        "spy_start_price": _safe_float(row["spy_start_price"]),
        "user_start_equity": _safe_float(row["user_start_equity"]),
        "started_at": str(row["started_at"]),
        "ended_at": str(row["ended_at"]) if row["ended_at"] else None,
        "config": cfg,
    }


def _row_to_position(row: sqlite3.Row, *, live_price: Optional[float] = None, day_change_pct: Optional[float] = None, today_et: Optional[str] = None) -> Dict[str, Any]:
    side = str(row["side"]).lower()
    status = str(row["status"]).lower()
    shares = float(row["shares"] or 0.0)
    avg_entry = float(row["avg_entry_price"] or 0.0)
    entry_notional = float(row["entry_notional"] or (shares * avg_entry))
    stop_loss = _safe_float(row["stop_loss"])
    take_profit = _safe_float(row["take_profit"])
    cur_px = live_price if (live_price is not None and live_price > 0) else (float(row["exit_price"]) if row["exit_price"] else avg_entry)

    unrealized_pnl = 0.0
    unrealized_pnl_pct = 0.0
    sl_progress_pct: Optional[float] = None
    if status == "open" and avg_entry > 0 and shares > 0:
        if side == "short":
            unrealized_pnl = (avg_entry - cur_px) * shares
            unrealized_pnl_pct = (avg_entry - cur_px) / avg_entry
        else:
            unrealized_pnl = (cur_px - avg_entry) * shares
            unrealized_pnl_pct = (cur_px - avg_entry) / avg_entry
        if stop_loss is not None and take_profit is not None and abs(take_profit - stop_loss) > 1e-6:
            if side == "long":
                sl_progress_pct = round(_clamp((cur_px - stop_loss) / (take_profit - stop_loss) * 100.0, 0.0, 100.0), 1)
            else:
                sl_progress_pct = round(_clamp((stop_loss - cur_px) / (stop_loss - take_profit) * 100.0, 0.0, 100.0), 1)

    end_ref = str(row["closed_date"]) if (status == "closed" and row["closed_date"]) else (today_et or now_et().date().isoformat())
    days_held = _trading_days_between(str(row["opened_date"]), end_ref)

    return {
        "id": int(row["id"]),
        "season_id": int(row["season_id"]),
        "symbol": str(row["symbol"]).upper(),
        "company_name": str(row["company_name"] or row["symbol"]),
        "sector": str(row["sector"] or ""),
        "side": side,
        "status": status,
        "shares": round(shares, 4),
        "avg_entry_price": round(avg_entry, 4),
        "entry_notional": round(entry_notional, 2),
        "current_price": round(cur_px, 4),
        "current_value": round(entry_notional + unrealized_pnl, 2) if status == "open" else 0.0,
        "day_change_pct": _safe_float(day_change_pct),
        "unrealized_pnl": round(unrealized_pnl, 2),
        "unrealized_pnl_pct": round(unrealized_pnl_pct, 5),
        "tranches_count": int(row["tranches_count"] or 1),
        "tranches": _load_json(row["tranches_json"], []),
        "stop_loss": round(stop_loss, 4) if stop_loss is not None else None,
        "take_profit": round(take_profit, 4) if take_profit is not None else None,
        "initial_stop_loss": _safe_float(row["initial_stop_loss"]),
        "trailing_stop_active": bool(row["trailing_stop_active"]),
        "sl_progress_pct": sl_progress_pct,
        "conviction": str(row["conviction"] or "medium"),
        "entry_score": _safe_float(row["entry_score"]),
        "thesis": str(row["thesis"] or ""),
        "catalysts": _load_json(row["catalysts_json"], []),
        "opened_date": str(row["opened_date"]),
        "opened_at": str(row["opened_at"]),
        "closed_date": str(row["closed_date"]) if row["closed_date"] else None,
        "closed_at": str(row["closed_at"]) if row["closed_at"] else None,
        "exit_price": round(float(row["exit_price"]), 4) if row["exit_price"] is not None else None,
        "exit_reason": str(row["exit_reason"]) if row["exit_reason"] else None,
        "realized_pnl": round(float(row["realized_pnl"]), 2) if row["realized_pnl"] is not None else None,
        "realized_pnl_pct": round(float(row["realized_pnl_pct"]), 5) if row["realized_pnl_pct"] is not None else None,
        "days_held": days_held,
        "last_reviewed_date": str(row["last_reviewed_date"]) if row["last_reviewed_date"] else None,
    }


def _record_event(
    conn: sqlite3.Connection,
    *,
    season_id: int,
    position_id: Optional[int],
    trade_date: str,
    event_type: str,
    symbol: str,
    side: str,
    shares: Optional[float] = None,
    price: Optional[float] = None,
    notional: Optional[float] = None,
    realized_pnl: Optional[float] = None,
    note: str = "",
    created_at: Optional[str] = None,
) -> None:
    ts = created_at or datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_portfolio_events
            (season_id, position_id, trade_date, event_type, symbol, side, shares, price, notional, realized_pnl, note, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (season_id, position_id, trade_date, event_type, symbol.upper(), side, shares, price, notional, realized_pnl, note[:500], ts),
    )


def _fetch_live_prices_map(conn: sqlite3.Connection, symbols: List[str]) -> Dict[str, Tuple[float, Optional[float]]]:
    if not symbols:
        return {}
    syms = sorted({s.upper() for s in symbols if s})
    placeholders = ",".join("?" for _ in syms)
    out: Dict[str, Tuple[float, Optional[float]]] = {}
    try:
        rows = conn.execute(
            f"SELECT UPPER(symbol), price, change_pct FROM stocks WHERE UPPER(symbol) IN ({placeholders})",
            tuple(syms),
        ).fetchall()
        for r in rows:
            px = _safe_float(r[1])
            if px is not None and px > 0:
                out[str(r[0])] = (px, _safe_float(r[2]))
    except Exception:
        pass
    return out


def _fetch_daily_ohlc_map(conn: sqlite3.Connection, symbols: List[str], trade_date: str) -> Dict[str, Dict[str, float]]:
    """Fetch daily OHLC bars for stop/target execution.

    In test mode (`CREDENZA_TESTING == '1'`), reads strictly from the local `stocks` table
    with zero network calls. In production, tries yfinance 5d daily history with fallback
    to the local `stocks` table.
    """
    out: Dict[str, Dict[str, float]] = {}
    syms = sorted({s.upper() for s in symbols if s})
    if not syms:
        return out

    # Seed fallback from local stocks table
    placeholders = ",".join("?" for _ in syms)
    try:
        rows = conn.execute(
            f"""
            SELECT UPPER(symbol), open_price, day_high, day_low, price
            FROM stocks
            WHERE UPPER(symbol) IN ({placeholders})
            """,
            tuple(syms),
        ).fetchall()
        for r in rows:
            sym = str(r[0])
            close_px = _safe_float(r[4])
            if close_px is None or close_px <= 0:
                continue
            op = _safe_float(r[1], close_px) or close_px
            hi = _safe_float(r[2], max(op, close_px)) or max(op, close_px)
            lo = _safe_float(r[3], min(op, close_px)) or min(op, close_px)
            out[sym] = {"open": op, "high": max(hi, op, close_px), "low": min(lo, op, close_px), "close": close_px}
    except Exception:
        pass

    if os.environ.get("CREDENZA_TESTING") == "1":
        return out

    # Try yfinance daily bars for official OHLC on trade_date
    try:
        import yfinance as yf  # type: ignore

        data = yf.download(
            tickers=syms,
            period="5d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=True,
        )
        if data is not None and not data.empty:
            single = len(syms) == 1
            for sym in syms:
                try:
                    df = data if single else data[sym]
                    if df is None or df.empty:
                        continue
                    df = df.dropna(subset=["Close"])
                    if df.empty:
                        continue
                    # Prefer exact trade_date row if present, else latest bar
                    picked = None
                    for idx_ts in reversed(df.index):
                        if str(idx_ts)[:10] == trade_date:
                            picked = df.loc[idx_ts]
                            break
                    if picked is None:
                        picked = df.iloc[-1]
                    op = _safe_float(picked.get("Open"))
                    hi = _safe_float(picked.get("High"))
                    lo = _safe_float(picked.get("Low"))
                    cl = _safe_float(picked.get("Close"))
                    if cl is not None and cl > 0:
                        out[sym] = {
                            "open": op if (op and op > 0) else cl,
                            "high": max(hi or cl, op or cl, cl),
                            "low": min(lo or cl, op or cl, cl),
                            "close": cl,
                        }
                except Exception:
                    continue
    except Exception as exc:
        logger.debug("Metis Portfolio yfinance OHLC fallback used: %s", exc)

    return out


def _close_position_qty(
    conn: sqlite3.Connection,
    season: Dict[str, Any],
    pos_row: sqlite3.Row,
    *,
    qty: float,
    exit_price: float,
    exit_reason: str,
    trade_date: str,
    note: str = "",
    now_iso: Optional[str] = None,
) -> Dict[str, Any]:
    """Close `qty` shares (partial trim or full close) using collateral accounting."""
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    sid = int(season["id"])
    pos_id = int(pos_row["id"])
    sym = str(pos_row["symbol"]).upper()
    side = str(pos_row["side"]).lower()
    cur_shares = float(pos_row["shares"] or 0.0)
    avg_entry = float(pos_row["avg_entry_price"] or 0.0)

    qty_exec = min(cur_shares, max(0.0, float(qty)))
    if qty_exec <= 0 or exit_price <= 0:
        return {"symbol": sym, "side": side, "pnl": 0.0, "executed": False}

    cost_released = qty_exec * avg_entry
    if side == "short":
        pnl = (avg_entry - exit_price) * qty_exec
    else:
        pnl = (exit_price - avg_entry) * qty_exec
    pnl_pct = pnl / cost_released if cost_released > 0 else 0.0

    new_cash = float(season["cash"]) + cost_released + pnl
    new_realized = float(season["realized_pnl"]) + pnl
    season["cash"] = round(new_cash, 2)
    season["realized_pnl"] = round(new_realized, 2)
    conn.execute(
        "UPDATE metis_portfolio_seasons SET cash = ?, realized_pnl = ? WHERE id = ?",
        (season["cash"], season["realized_pnl"], sid),
    )

    is_full = qty_exec >= (cur_shares - 1e-6)
    if is_full:
        prev_realized = float(pos_row["realized_pnl"] or 0.0)
        tot_realized = round(prev_realized + pnl, 2)
        conn.execute(
            """
            UPDATE metis_portfolio_positions
            SET status = 'closed',
                shares = 0.0,
                entry_notional = 0.0,
                closed_date = ?,
                closed_at = ?,
                exit_price = ?,
                exit_reason = ?,
                realized_pnl = ?,
                realized_pnl_pct = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (trade_date, ts, round(exit_price, 4), exit_reason, tot_realized, round(pnl_pct, 5), ts, pos_id),
        )
    else:
        rem_shares = cur_shares - qty_exec
        rem_notional = rem_shares * avg_entry
        prev_realized = float(pos_row["realized_pnl"] or 0.0)
        conn.execute(
            """
            UPDATE metis_portfolio_positions
            SET shares = ?,
                entry_notional = ?,
                realized_pnl = ?,
                last_reviewed_date = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (round(rem_shares, 6), round(rem_notional, 2), round(prev_realized + pnl, 2), trade_date, ts, pos_id),
        )

    evt_type = exit_reason if exit_reason in ("stop_loss", "take_profit") else ("trim" if not is_full else "pm_close")
    if exit_reason == "trailing_stop":
        evt_type = "stop_loss"
    _record_event(
        conn,
        season_id=sid,
        position_id=pos_id,
        trade_date=trade_date,
        event_type=evt_type,
        symbol=sym,
        side=side,
        shares=round(qty_exec, 4),
        price=round(exit_price, 4),
        notional=round(qty_exec * exit_price, 2),
        realized_pnl=round(pnl, 2),
        note=note or f"{exit_reason.replace('_', ' ').title()} @ ${exit_price:.2f}",
        created_at=ts,
    )
    return {
        "executed": True,
        "symbol": sym,
        "side": side,
        "action": exit_reason if is_full else "trim",
        "shares": round(qty_exec, 4),
        "price": round(exit_price, 4),
        "pnl": round(pnl, 2),
        "pnl_pct": round(pnl_pct, 5),
        "full": is_full,
        "note": note,
    }


def _open_position(
    conn: sqlite3.Connection,
    season: Dict[str, Any],
    *,
    symbol: str,
    company_name: str,
    sector: str,
    side: str,
    price: float,
    notional: float,
    stop_loss: float,
    take_profit: float,
    conviction: str,
    entry_score: Optional[float],
    thesis: str,
    catalysts: List[str],
    trade_date: str,
    now_iso: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    sid = int(season["id"])
    sym = symbol.upper()
    if price <= 0 or notional <= 0 or notional > float(season["cash"]) + 1e-6:
        return None
    notional_exec = round(min(float(notional), float(season["cash"])), 2)
    shares = round(notional_exec / price, 6)
    if shares <= 0:
        return None

    season["cash"] = round(float(season["cash"]) - notional_exec, 2)
    conn.execute("UPDATE metis_portfolio_seasons SET cash = ? WHERE id = ?", (season["cash"], sid))

    tranches = [{"date": trade_date, "price": round(price, 4), "shares": round(shares, 4), "notional": notional_exec, "reason": f"Starter ({conviction})"}]
    cur = conn.execute(
        """
        INSERT INTO metis_portfolio_positions
            (season_id, symbol, company_name, sector, side, status, shares, avg_entry_price, entry_notional,
             tranches_count, tranches_json, stop_loss, take_profit, initial_stop_loss, trailing_stop_active,
             conviction, entry_score, thesis, catalysts_json, opened_date, opened_at, last_reviewed_date, updated_at)
        VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, 1, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
            sym,
            company_name or sym,
            sector or "",
            side,
            shares,
            round(price, 4),
            notional_exec,
            json.dumps(tranches),
            round(stop_loss, 4),
            round(take_profit, 4),
            round(stop_loss, 4),
            conviction,
            entry_score,
            thesis[:600],
            json.dumps(catalysts[:5]),
            trade_date,
            ts,
            trade_date,
            ts,
        ),
    )
    pos_id = int(cur.lastrowid)
    _record_event(
        conn,
        season_id=sid,
        position_id=pos_id,
        trade_date=trade_date,
        event_type="open_long" if side == "long" else "open_short",
        symbol=sym,
        side=side,
        shares=round(shares, 4),
        price=round(price, 4),
        notional=notional_exec,
        note=f"Opened {side.upper()} ({conviction}) ${notional_exec:,.0f} @ ${price:.2f} | SL ${stop_loss:.2f} / TP ${take_profit:.2f}",
        created_at=ts,
    )
    return {
        "action": "open_long" if side == "long" else "open_short",
        "symbol": sym,
        "side": side,
        "shares": round(shares, 4),
        "price": round(price, 4),
        "notional": notional_exec,
        "stop_loss": round(stop_loss, 4),
        "take_profit": round(take_profit, 4),
        "conviction": conviction,
    }


def _add_tranche(
    conn: sqlite3.Connection,
    season: Dict[str, Any],
    pos_row: sqlite3.Row,
    *,
    price: float,
    notional: float,
    trade_date: str,
    note: str = "",
    now_iso: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    ts = now_iso or datetime.now(timezone.utc).isoformat()
    sid = int(season["id"])
    pos_id = int(pos_row["id"])
    sym = str(pos_row["symbol"]).upper()
    side = str(pos_row["side"]).lower()
    if price <= 0 or notional <= 0 or float(season["cash"]) < notional - 1e-6:
        return None
    if int(pos_row["tranches_count"] or 1) >= 2:
        return None

    exec_notional = round(min(float(notional), float(season["cash"])), 2)
    add_shares = exec_notional / price
    cur_shares = float(pos_row["shares"] or 0.0)
    cur_notional = float(pos_row["entry_notional"] or 0.0)
    new_shares = cur_shares + add_shares
    new_notional = cur_notional + exec_notional
    new_avg = new_notional / new_shares

    tranches = _load_json(pos_row["tranches_json"], [])
    if not isinstance(tranches, list):
        tranches = []
    tranches.append({"date": trade_date, "price": round(price, 4), "shares": round(add_shares, 4), "notional": exec_notional, "reason": note or "Scale-in Tranche #2"})

    season["cash"] = round(float(season["cash"]) - exec_notional, 2)
    conn.execute("UPDATE metis_portfolio_seasons SET cash = ? WHERE id = ?", (season["cash"], sid))
    conn.execute(
        """
        UPDATE metis_portfolio_positions
        SET shares = ?,
            avg_entry_price = ?,
            entry_notional = ?,
            tranches_count = ?,
            tranches_json = ?,
            last_reviewed_date = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (round(new_shares, 6), round(new_avg, 4), round(new_notional, 2), len(tranches), json.dumps(tranches), trade_date, ts, pos_id),
    )
    _record_event(
        conn,
        season_id=sid,
        position_id=pos_id,
        trade_date=trade_date,
        event_type="add_tranche",
        symbol=sym,
        side=side,
        shares=round(add_shares, 4),
        price=round(price, 4),
        notional=exec_notional,
        note=note or f"Added Tranche #2 (${exec_notional:,.0f}) @ ${price:.2f}; new avg ${new_avg:.2f}",
        created_at=ts,
    )
    return {
        "action": "add_tranche",
        "symbol": sym,
        "side": side,
        "shares": round(add_shares, 4),
        "price": round(price, 4),
        "notional": exec_notional,
        "new_avg": round(new_avg, 4),
        "note": note,
    }


def _compute_book_totals(conn: sqlite3.Connection, season: Dict[str, Any], live_map: Dict[str, Tuple[float, Optional[float]]]) -> Dict[str, float]:
    rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open'",
        (int(season["id"]),),
    ).fetchall()
    long_gross = 0.0
    short_gross = 0.0
    unrealized = 0.0
    open_equity = 0.0
    open_longs = 0
    open_shorts = 0
    for r in rows:
        sym = str(r["symbol"]).upper()
        side = str(r["side"]).lower()
        shares = float(r["shares"] or 0.0)
        avg_e = float(r["avg_entry_price"] or 0.0)
        ent_not = float(r["entry_notional"] or (shares * avg_e))
        cur_px = live_map.get(sym, (avg_e, None))[0]
        if side == "short":
            upnl = (avg_e - cur_px) * shares
            short_gross += shares * cur_px
            open_shorts += 1
        else:
            upnl = (cur_px - avg_e) * shares
            long_gross += shares * cur_px
            open_longs += 1
        unrealized += upnl
        open_equity += ent_not + upnl
    cash = float(season["cash"])
    equity = cash + open_equity
    return {
        "equity": round(equity, 2),
        "cash": round(cash, 2),
        "long_gross": round(long_gross, 2),
        "short_gross": round(short_gross, 2),
        "gross_exposure": round(long_gross + short_gross, 2),
        "net_exposure": round(long_gross - short_gross, 2),
        "unrealized_pnl": round(unrealized, 2),
        "realized_pnl": round(float(season["realized_pnl"]), 2),
        "open_longs": open_longs,
        "open_shorts": open_shorts,
    }


def check_and_execute_stops_targets(
    conn: sqlite3.Connection,
    season: Dict[str, Any],
    *,
    trade_date: str,
    ohlc_map: Dict[str, Dict[str, float]],
    now_iso: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Evaluate intraday High/Low + gap-open Stop-Loss and Take-Profit fills."""
    rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open' ORDER BY id ASC",
        (int(season["id"]),),
    ).fetchall()
    fills: List[Dict[str, Any]] = []
    for r in rows:
        sym = str(r["symbol"]).upper()
        bar = ohlc_map.get(sym)
        if not bar:
            continue
        side = str(r["side"]).lower()
        op = float(bar.get("open") or bar["close"])
        hi = float(bar.get("high") or bar["close"])
        lo = float(bar.get("low") or bar["close"])
        sl = _safe_float(r["stop_loss"])
        tp = _safe_float(r["take_profit"])
        trailing = bool(r["trailing_stop_active"])

        exit_px: Optional[float] = None
        exit_reason: Optional[str] = None

        if side == "long":
            if sl is not None and op <= sl:
                exit_px, exit_reason = op, ("trailing_stop" if trailing else "stop_loss")
            elif sl is not None and lo <= sl:
                exit_px, exit_reason = sl, ("trailing_stop" if trailing else "stop_loss")
            elif tp is not None and op >= tp:
                exit_px, exit_reason = op, "take_profit"
            elif tp is not None and hi >= tp:
                exit_px, exit_reason = tp, "take_profit"
        else:
            if sl is not None and op >= sl:
                exit_px, exit_reason = op, ("trailing_stop" if trailing else "stop_loss")
            elif sl is not None and hi >= sl:
                exit_px, exit_reason = sl, ("trailing_stop" if trailing else "stop_loss")
            elif tp is not None and op <= tp:
                exit_px, exit_reason = op, "take_profit"
            elif tp is not None and lo <= tp:
                exit_px, exit_reason = tp, "take_profit"

        if exit_px is not None and exit_reason is not None:
            res = _close_position_qty(
                conn,
                season,
                r,
                qty=float(r["shares"]),
                exit_price=exit_px,
                exit_reason=exit_reason,
                trade_date=trade_date,
                note=f"Auto {exit_reason.replace('_', ' ')} fill @ ${exit_px:.2f} (O:{op:.2f} H:{hi:.2f} L:{lo:.2f})",
                now_iso=now_iso,
            )
            if res.get("executed"):
                fills.append(res)
    return fills


def _estimate_atr(price: float, open_px: Optional[float], day_hi: Optional[float], day_lo: Optional[float], beta: Optional[float]) -> float:
    base = price * 0.025
    if beta is not None and beta > 0:
        base = price * _clamp(0.018 * beta, 0.012, 0.055)
    if day_hi is not None and day_lo is not None and day_hi > day_lo > 0:
        intraday = day_hi - day_lo
        if intraday > 0:
            # Blend intraday range with beta baseline to avoid single quiet-day distortion
            base = 0.45 * intraday + 0.55 * base
    return round(_clamp(base, price * 0.012, price * 0.075), 4)


def _default_levels(price: float, atr: float, side: str) -> Tuple[float, float]:
    if side == "short":
        sl_dist = _clamp(2.0 * atr, price * 0.04, price * 0.12)
        tp_dist = _clamp(3.5 * atr, price * 0.08, price * 0.25)
        return round(price + sl_dist, 2), round(max(0.5, price - tp_dist), 2)
    sl_dist = _clamp(2.0 * atr, price * 0.04, price * 0.12)
    tp_dist = _clamp(3.5 * atr, price * 0.08, price * 0.25)
    return round(max(0.5, price - sl_dist), 2), round(price + tp_dist, 2)


def _days_until_earnings(next_earnings_date: Optional[str], today_d: date) -> Optional[int]:
    if not next_earnings_date:
        return None
    try:
        ed = date.fromisoformat(str(next_earnings_date)[:10])
        return (ed - today_d).days
    except Exception:
        return None


def _load_cached_signal_maps(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Load zero-credit cached signals from optional Alpha tables."""
    yt_sentiment: Dict[str, int] = {}
    fed_contracts: Dict[str, float] = {}
    filing_risk_escalating: set[str] = set()
    quiver_flags: Dict[str, str] = {}

    cutoff_30d = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    try:
        rows = conn.execute(
            "SELECT stance, tickers_json FROM youtube_analyses WHERE analyzed_at >= ?",
            (cutoff_30d,),
        ).fetchall()
        for r in rows:
            stance = str(r[0] or "").lower()
            delta = 1 if "bull" in stance else (-1 if "bear" in stance else 0)
            if delta == 0:
                continue
            for t in _load_json(r[1], []):
                sym = str(t or "").strip().upper()
                if sym:
                    yt_sentiment[sym] = yt_sentiment.get(sym, 0) + delta
    except Exception:
        pass

    try:
        rows = conn.execute("SELECT symbol, payload_json FROM alpha_federal_contracts_cache").fetchall()
        for r in rows:
            sym = str(r[0] or "").upper()
            payload = _load_json(r[1], {})
            yoy = _safe_float((payload.get("summary") or {}).get("yoy_growth_pct"))
            if sym and yoy is not None:
                fed_contracts[sym] = yoy
    except Exception:
        pass

    try:
        rows = conn.execute(
            "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'filing_diff:%'"
        ).fetchall()
        for r in rows:
            parts = str(r[0] or "").split(":")
            sym = parts[1].upper() if len(parts) > 1 else ""
            payload = _load_json(r[1], {})
            if sym and str(payload.get("risk_drift") or "").lower() in ("escalating", "high", "worsening"):
                filing_risk_escalating.add(sym)
    except Exception:
        pass

    try:
        rows = conn.execute(
            "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'quiver:%'"
        ).fetchall()
        for r in rows:
            parts = str(r[0] or "").split(":")
            if len(parts) >= 3 and parts[1] == "congress":
                sym = parts[2].upper()
                data = _load_json(r[1], {})
                if isinstance(data, dict):
                    net = _safe_float(data.get("net_buys"))
                    if net and net > 0:
                        quiver_flags[sym] = "Congress buying"
                    elif net and net < 0:
                        quiver_flags[sym] = "Congress selling"
    except Exception:
        pass

    return {
        "yt_sentiment": yt_sentiment,
        "fed_contracts": fed_contracts,
        "filing_risk_escalating": filing_risk_escalating,
        "quiver_flags": quiver_flags,
    }


def build_quant_shortlists(
    conn: sqlite3.Connection,
    *,
    exclude_symbols: Optional[set[str]] = None,
    today_d: Optional[date] = None,
    limit: int = 8,
) -> Dict[str, List[Dict[str, Any]]]:
    """Score the Alpha equity universe into Top N Rising Stars (Long) and Floundering (Short)."""
    excl = {s.upper() for s in (exclude_symbols or set())}
    ref_d = today_d or now_et().date()
    sig_maps = _load_cached_signal_maps(conn)

    try:
        rows = conn.execute(
            """
            SELECT symbol, name, sector, industry, price, change_pct, volume, avg_vol,
                   open_price, day_high, day_low, beta_24m, perf_3m, short_interest,
                   rsi_14, sma_20, sma_50, sma_200, macd_hist,
                   composite_score, valuation_score, growth_score, health_score, technical_score,
                   signal_tier, model_base_target, next_earnings_date
            FROM stocks
            WHERE is_benchmark = 0
              AND COALESCE(universe_pack, '') != 'etfs'
              AND price IS NOT NULL AND price > 2.0
            """
        ).fetchall()
    except Exception as exc:
        logger.warning("Metis Portfolio shortlist query error: %s", exc)
        return {"rising_stars": [], "floundering": []}

    rising: List[Dict[str, Any]] = []
    floundering: List[Dict[str, Any]] = []

    for r in rows:
        sym = str(r["symbol"] or "").upper()
        if not sym or sym in excl:
            continue
        px = _safe_float(r["price"])
        if px is None or px <= 2.0:
            continue

        comp = _safe_float(r["composite_score"], 50.0) or 50.0
        tech = _safe_float(r["technical_score"], 50.0) or 50.0
        health = _safe_float(r["health_score"], 50.0) or 50.0
        growth = _safe_float(r["growth_score"], 50.0) or 50.0
        rsi = _safe_float(r["rsi_14"], 50.0) or 50.0
        sma20 = _safe_float(r["sma_20"])
        sma50 = _safe_float(r["sma_50"])
        macd_h = _safe_float(r["macd_hist"], 0.0) or 0.0
        perf3m = _safe_float(r["perf_3m"], 0.0) or 0.0
        vol = _safe_float(r["volume"], 0.0) or 0.0
        avg_vol = _safe_float(r["avg_vol"], 0.0) or 0.0
        short_int = _safe_float(r["short_interest"], 0.0) or 0.0
        model_pt = _safe_float(r["model_base_target"])
        pt_upside = ((model_pt - px) / px) if (model_pt and model_pt > 0) else 0.0
        edays = _days_until_earnings(r["next_earnings_date"], ref_d)
        rel_vol = (vol / avg_vol) if (avg_vol and avg_vol > 0) else 1.0
        atr = _estimate_atr(px, _safe_float(r["open_price"]), _safe_float(r["day_high"]), _safe_float(r["day_low"]), _safe_float(r["beta_24m"]))

        bull_notes: List[str] = []
        bear_notes: List[str] = []

        # --- Rising Star (Short-Term Bullish) ---
        rs = 0.0
        rs += _clamp((tech - 30.0) * 0.45, 0.0, 26.0)
        rs += _clamp((comp - 35.0) * 0.35, 0.0, 20.0)
        if 48.0 <= rsi <= 72.0:
            rs += 14.0
            bull_notes.append(f"RSI {rsi:.0f} sweet spot")
        elif 40.0 <= rsi < 48.0:
            rs += 6.0
        elif rsi > 78.0:
            rs -= 8.0
        if sma20 and px > sma20:
            rs += 7.0
        if sma50 and px > sma50:
            rs += 7.0
            bull_notes.append("> SMA50")
        if macd_h > 0:
            rs += 8.0
            bull_notes.append("MACD+")
        if perf3m > 0.05:
            rs += _clamp(perf3m * 60.0, 0.0, 12.0)
            bull_notes.append(f"3M +{perf3m * 100:.0f}%")
        if rel_vol >= 1.25:
            rs += 5.0
            bull_notes.append(f"Vol {rel_vol:.1f}x")
        if pt_upside > 0.05:
            rs += _clamp(pt_upside * 30.0, 0.0, 12.0)
            bull_notes.append(f"PT +{pt_upside * 100:.0f}%")
        if growth >= 65.0:
            rs += 4.0
        yt = sig_maps["yt_sentiment"].get(sym, 0)
        if yt > 0:
            rs += min(5.0, yt * 2.5)
            bull_notes.append(f"YT +{yt}")
        fed = sig_maps["fed_contracts"].get(sym)
        if fed is not None and fed > 15.0:
            rs += 4.0
            bull_notes.append(f"Fed +{fed:.0f}% YoY")
        qf = sig_maps["quiver_flags"].get(sym)
        if qf == "Congress buying":
            rs += 5.0
            bull_notes.append("Congress buy")
        if sym in sig_maps["filing_risk_escalating"]:
            rs -= 6.0
        if edays is not None and 0 <= edays <= 2:
            rs -= 10.0
            bull_notes.append(f"E in {edays}d (risk)")
        rs = round(_clamp(rs, 0.0, 100.0), 1)

        # --- Floundering (Short-Term Bearish) ---
        fl = 0.0
        fl += _clamp((70.0 - tech) * 0.45, 0.0, 26.0)
        fl += _clamp((65.0 - comp) * 0.30, 0.0, 18.0)
        fl += _clamp((60.0 - health) * 0.20, 0.0, 10.0)
        if sma20 and px < sma20:
            fl += 7.0
        if sma50 and px < sma50:
            fl += 7.0
            bear_notes.append("< SMA50")
        if macd_h < 0:
            fl += 8.0
            bear_notes.append("MACD-")
        if perf3m < -0.05:
            fl += _clamp(abs(perf3m) * 60.0, 0.0, 12.0)
            bear_notes.append(f"3M {perf3m * 100:.0f}%")
        if 25.0 <= rsi <= 48.0:
            fl += 8.0
            bear_notes.append(f"Weak RSI {rsi:.0f}")
        elif rsi < 22.0:
            fl -= 10.0  # avoid oversold bounce trap
        if pt_upside < -0.05:
            fl += _clamp(abs(pt_upside) * 35.0, 0.0, 12.0)
            bear_notes.append(f"PT {pt_upside * 100:.0f}%")
        if short_int >= 0.06:
            fl += _clamp(short_int * 40.0, 0.0, 7.0)
            bear_notes.append(f"SI {short_int * 100:.1f}%")
        if yt < 0:
            fl += min(5.0, abs(yt) * 2.5)
            bear_notes.append(f"YT {yt}")
        if sym in sig_maps["filing_risk_escalating"]:
            fl += 8.0
            bear_notes.append("10-Q risk rising")
        if qf == "Congress selling":
            fl += 4.0
            bear_notes.append("Congress sell")
        if edays is not None and 0 <= edays <= 2:
            fl -= 8.0
            bear_notes.append(f"E in {edays}d (risk)")
        fl = round(_clamp(fl, 0.0, 100.0), 1)

        sl_l, tp_l = _default_levels(px, atr, "long")
        sl_s, tp_s = _default_levels(px, atr, "short")

        common = {
            "symbol": sym,
            "name": str(r["name"] or sym),
            "sector": str(r["sector"] or ""),
            "price": round(px, 2),
            "change_pct": round(_safe_float(r["change_pct"], 0.0) or 0.0, 4),
            "composite_score": round(comp, 1),
            "technical_score": round(tech, 1),
            "rsi_14": round(rsi, 1),
            "perf_3m_pct": round(perf3m * 100.0, 1),
            "pt_upside_pct": round(pt_upside * 100.0, 1),
            "atr": atr,
            "earnings_days": edays,
            "signal_tier": str(r["signal_tier"] or ""),
        }
        rising.append({**common, "score": rs, "default_sl": sl_l, "default_tp": tp_l, "catalysts": bull_notes[:4]})
        floundering.append({**common, "score": fl, "default_sl": sl_s, "default_tp": tp_s, "catalysts": bear_notes[:4]})

    rising.sort(key=lambda x: (-x["score"], -x["technical_score"], x["symbol"]))
    floundering.sort(key=lambda x: (-x["score"], x["technical_score"], x["symbol"]))
    # Ensure top shortlist has distinct leaders where possible
    return {
        "rising_stars": rising[:limit],
        "floundering": floundering[:limit],
    }


def _build_quant_fallback_decision(
    open_positions: List[Dict[str, Any]],
    shortlists: Dict[str, List[Dict[str, Any]]],
    totals: Dict[str, float],
    cfg: Dict[str, Any],
) -> Dict[str, Any]:
    max_longs = int(cfg.get("max_longs") or DEFAULT_MAX_LONGS)
    max_shorts = int(cfg.get("max_shorts") or DEFAULT_MAX_SHORTS)
    equity = max(1.0, float(totals["equity"]))
    cash = float(totals["cash"])
    manage_actions: List[Dict[str, Any]] = []

    # Trail stops on winners up >= +5%
    for p in open_positions:
        upnl_pct = float(p["unrealized_pnl_pct"])
        px = float(p["current_price"])
        side = p["side"]
        cur_sl = _safe_float(p["stop_loss"])
        if upnl_pct >= 0.05:
            if side == "long":
                new_sl = round(max(float(p["avg_entry_price"]) * 1.01, px * 0.95), 2)
                if cur_sl is None or new_sl > cur_sl:
                    manage_actions.append({
                        "symbol": p["symbol"],
                        "action": "trail_stop",
                        "new_stop_loss": new_sl,
                        "reason": f"Locking profit after +{upnl_pct * 100:.1f}% gain.",
                    })
            else:
                new_sl = round(min(float(p["avg_entry_price"]) * 0.99, px * 1.05), 2)
                if cur_sl is None or new_sl < cur_sl:
                    manage_actions.append({
                        "symbol": p["symbol"],
                        "action": "trail_stop",
                        "new_stop_loss": new_sl,
                        "reason": f"Locking short profit after +{upnl_pct * 100:.1f}% gain.",
                    })

    # Scale into 1 working winner if cash comfortable
    if cash >= 20_000.0:
        for p in sorted(open_positions, key=lambda x: -float(x["unrealized_pnl_pct"])):
            if (
                int(p["tranches_count"]) == 1
                and 0.04 <= float(p["unrealized_pnl_pct"]) <= 0.12
                and (float(p["current_value"]) + SCALE_TRANCHE_SIZE) <= equity * float(cfg.get("max_gross_pct") or DEFAULT_MAX_GROSS_PCT)
            ):
                manage_actions.append({
                    "symbol": p["symbol"],
                    "action": "add_tranche",
                    "notional": SCALE_TRANCHE_SIZE,
                    "reason": f"Scaling winner up +{float(p['unrealized_pnl_pct']) * 100:.1f}% with Tranche #2.",
                })
                break

    # Rotate stalest laggard if slot cap hit or cash low
    def _maybe_rotate(side: str):
        side_open = [p for p in open_positions if p["side"] == side]
        cap = max_longs if side == "long" else max_shorts
        if len(side_open) >= cap:
            stale = [p for p in side_open if int(p["days_held"]) >= 5 and float(p["unrealized_pnl_pct"]) <= 0.01]
            if stale:
                worst = sorted(stale, key=lambda x: (float(x["unrealized_pnl_pct"]), -int(x["days_held"])))[0]
                manage_actions.append({
                    "symbol": worst["symbol"],
                    "action": "close_rotate",
                    "reason": f"Rotating stale {side} ({int(worst['days_held'])}d, {float(worst['unrealized_pnl_pct']) * 100:+.1f}%) to fund fresh conviction.",
                })

    _maybe_rotate("long")
    _maybe_rotate("short")

    rs_list = shortlists.get("rising_stars") or []
    fl_list = shortlists.get("floundering") or []
    rs_pick = rs_list[0] if rs_list else None
    fl_pick = next((c for c in fl_list if not rs_pick or c["symbol"] != rs_pick["symbol"]), None)

    def _conv(score: float) -> str:
        if score >= 75.0:
            return "high"
        if score >= 55.0:
            return "medium"
        return "low"

    rising_obj = None
    if rs_pick:
        rising_obj = {
            "symbol": rs_pick["symbol"],
            "conviction": _conv(rs_pick["score"]),
            "stop_loss": rs_pick["default_sl"],
            "take_profit": rs_pick["default_tp"],
            "thesis": f"Top quant Rising Star ({rs_pick['score']:.0f}/100): {', '.join(rs_pick['catalysts'][:3]) or 'strong short-term momentum'}.",
            "catalysts": rs_pick["catalysts"][:4],
        }
    floundering_obj = None
    if fl_pick:
        floundering_obj = {
            "symbol": fl_pick["symbol"],
            "conviction": _conv(fl_pick["score"]),
            "stop_loss": fl_pick["default_sl"],
            "take_profit": fl_pick["default_tp"],
            "thesis": f"Top quant Floundering short ({fl_pick['score']:.0f}/100): {', '.join(fl_pick['catalysts'][:3]) or 'weak technical structure'}.",
            "catalysts": fl_pick["catalysts"][:4],
        }

    rs_sym = rising_obj["symbol"] if rising_obj else "none"
    fl_sym = floundering_obj["symbol"] if floundering_obj else "none"
    journal = (
        f"Quant PM session ran with equity at ${totals['equity']:,.0f} and ${totals['cash']:,.0f} cash. "
        f"Selected {rs_sym} as tonight's Rising Star (Long) and {fl_sym} as the Floundering short, "
        f"with {len(manage_actions)} active risk/rotation adjustment(s)."
    )
    return {
        "rising_star": rising_obj,
        "floundering": floundering_obj,
        "manage_actions": manage_actions,
        "journal_entry": journal,
        "market_note": "Deterministic quant engine fallback used.",
        "engine_mode": "quant_fallback",
        "model_used": "quant-rules-v1",
    }


def _run_pm_decision(
    core_conn: Optional[sqlite3.Connection],
    open_positions: List[Dict[str, Any]],
    shortlists: Dict[str, List[Dict[str, Any]]],
    totals: Dict[str, float],
    cfg: Dict[str, Any],
    trade_date: str,
) -> Dict[str, Any]:
    """Ask primary Cloud LLM to act as Metis PM; fall back cleanly to quant rules."""
    fallback = _build_quant_fallback_decision(open_positions, shortlists, totals, cfg)
    if core_conn is None:
        return fallback
    if not shortlists.get("rising_stars") and not shortlists.get("floundering"):
        return fallback

    prompt = (
        "You are Metis, an autonomous short-term Long/Short equity portfolio manager running a $100,000 paper book.\n"
        f"Date: {trade_date} (6:00 PM ET review). Book state:\n"
        f"- Equity: ${totals['equity']:,.2f} | Cash: ${totals['cash']:,.2f}\n"
        f"- Open slots: {totals['open_longs']}/{cfg.get('max_longs', 5)} Long, {totals['open_shorts']}/{cfg.get('max_shorts', 5)} Short\n"
        f"- Max gross exposure per ticker: {int(float(cfg.get('max_gross_pct', 0.20)) * 100)}%\n\n"
        f"CURRENT OPEN POSITIONS:\n{json.dumps([{k: p[k] for k in ('symbol', 'side', 'avg_entry_price', 'current_price', 'unrealized_pnl_pct', 'days_held', 'stop_loss', 'take_profit', 'tranches_count', 'trailing_stop_active')} for p in open_positions], indent=2)}\n\n"
        f"TOP 8 RISING STAR CANDIDATES (LONG):\n{json.dumps(shortlists.get('rising_stars', []), indent=2)}\n\n"
        f"TOP 8 FLOUNDERING CANDIDATES (SHORT):\n{json.dumps(shortlists.get('floundering', []), indent=2)}\n\n"
        "Respond strictly with JSON matching this schema:\n"
        "{\n"
        '  "rising_star": {"symbol": "TICKER", "conviction": "high|medium|low", "stop_loss": 0.0, "take_profit": 0.0, "thesis": "1-2 crisp sentences", "catalysts": ["..."]} | null,\n'
        '  "floundering": {"symbol": "TICKER", "conviction": "high|medium|low", "stop_loss": 0.0, "take_profit": 0.0, "thesis": "1-2 crisp sentences", "catalysts": ["..."]} | null,\n'
        '  "manage_actions": [{"symbol": "TICKER", "action": "trail_stop|add_tranche|trim|close_rotate", "new_stop_loss": null, "notional": null, "reason": "..."}],\n'
        '  "journal_entry": "2-3 punchy sentences in first-person Metis PM voice explaining tonight\'s bets and risk posture.",\n'
        '  "market_note": "1 short line on tape/regime"\n'
        "}\n"
        "Rules:\n"
        "- Only pick symbols from the provided shortlists (different tickers for Long and Short).\n"
        "- Respect earnings_days <= 2 risk flags carefully.\n"
        "- Use conviction 'high' ($10k), 'medium' ($7.5k), or 'low' ($5k).\n"
        "- Keep stop_loss and take_profit realistic near the candidate's default_sl / default_tp.\n"
        "- Rotate out stale laggards (days_held >= 5, negative/flat) if slots or cash are tight.\n"
    )
    try:
        parsed, model_used = call_gemini_cloud_only_json(
            core_conn,
            prompt,
            temperature=0.25,
            timeout=60,
        )
        if not isinstance(parsed, dict):
            return fallback
        if not parsed.get("journal_entry"):
            parsed["journal_entry"] = fallback["journal_entry"]
        parsed["engine_mode"] = "cloud_llm"
        parsed["model_used"] = str(model_used or "gemini-cloud")
        return parsed
    except Exception as exc:
        logger.info("Metis Portfolio Cloud LLM unavailable (%s); using quant fallback.", exc)
        return fallback


def _emit_notifications(
    core_conn: Optional[sqlite3.Connection],
    season: Dict[str, Any],
    session: Dict[str, Any],
) -> None:
    if core_conn is None:
        return
    rs_sym = session.get("rising_star_symbol") or "—"
    fl_sym = session.get("floundering_symbol") or "—"
    trade_date = session["trade_date"]
    title = f"Metis Portfolio ({trade_date}): +{rs_sym} / -{fl_sym}"
    body = str(session.get("journal_entry") or f"Rising Star Long: {rs_sym} · Floundering Short: {fl_sym}")
    try:
        from ...core.metis_db import add_nudge_if_new

        add_nudge_if_new(
            core_conn,
            dedup_key=f"metis_portfolio:{season['id']}:{trade_date}",
            category="metis_portfolio",
            severity="info",
            title=title[:155],
            body=body[:800],
            action_hash="#/metis-portfolio",
            delivered_channels="ui",
        )
    except Exception as exc:
        logger.debug("Metis Portfolio nudge skipped: %s", exc)

    if bool((season.get("config") or {}).get("telegram_enabled")):
        try:
            from ...core.metis_telegram import send_telegram_push

            msg = (
                f"<b>Metis Portfolio — {html.escape(trade_date)}</b>\n"
                f"Rising Star (LONG): <b>{html.escape(str(rs_sym))}</b>\n"
                f"Floundering (SHORT): <b>{html.escape(str(fl_sym))}</b>\n\n"
                f"{html.escape(body[:600])}"
            )
            send_telegram_push(core_conn, msg, parse_mode="HTML", preformatted_html=True)
        except Exception as exc:
            logger.debug("Metis Portfolio Telegram push skipped: %s", exc)


def should_run_scheduled_session(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Tuple[bool, str]:
    ensure_metis_portfolio_tables(conn)
    et = now_et(now_utc)
    if not is_us_market_day(et.date()):
        return False, f"Market closed ({et.strftime('%a %Y-%m-%d')})"
    if et.hour < DEFAULT_RUN_HOUR_ET:
        return False, f"Waiting for 6:00 PM ET (now {et.strftime('%H:%M')} ET)"
    season = ensure_active_season(conn, now_utc=now_utc)
    trade_date = et.date().isoformat()
    exists = conn.execute(
        "SELECT 1 FROM metis_portfolio_sessions WHERE season_id = ? AND trade_date = ?",
        (season["id"], trade_date),
    ).fetchone()
    if exists is not None:
        return False, f"Already ran for {trade_date}"
    return True, f"Due for {trade_date}"


def run_metis_portfolio_session(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    now_utc: Optional[datetime] = None,
    core_conn: Optional[sqlite3.Connection] = None,
    ohlc_override: Optional[Dict[str, Dict[str, float]]] = None,
) -> Dict[str, Any]:
    """Run tonight's 6:00 PM ET Metis Portfolio PM session."""
    ensure_metis_portfolio_tables(conn)
    utc_now = now_utc or datetime.now(timezone.utc)
    now_iso = utc_now.isoformat()
    et = now_et(utc_now)
    trade_date = et.date().isoformat()

    season = ensure_active_season(conn, now_utc=utc_now)
    sid = int(season["id"])
    cfg = dict(season.get("config") or _default_season_config())

    existing = conn.execute(
        "SELECT * FROM metis_portfolio_sessions WHERE season_id = ? AND trade_date = ?",
        (sid, trade_date),
    ).fetchone()
    if existing is not None and not force:
        return {
            "status": "skipped_already_ran",
            "trade_date": trade_date,
            "session": _row_to_session(existing),
            "workspace": get_metis_portfolio_workspace(conn, season_id=sid, now_utc=utc_now),
        }

    # Phase 1: Intraday OHLC stop-loss & take-profit execution
    open_rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open'",
        (sid,),
    ).fetchall()
    open_syms = [str(r["symbol"]).upper() for r in open_rows]
    ohlc_map = ohlc_override if ohlc_override is not None else _fetch_daily_ohlc_map(conn, open_syms, trade_date)
    actions_log: List[Dict[str, Any]] = []
    auto_fills = check_and_execute_stops_targets(conn, season, trade_date=trade_date, ohlc_map=ohlc_map, now_iso=now_iso)
    actions_log.extend(auto_fills)

    # Refresh open positions after auto fills
    open_rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open' ORDER BY id ASC",
        (sid,),
    ).fetchall()
    live_map = _fetch_live_prices_map(conn, [str(r["symbol"]).upper() for r in open_rows])
    for sym, bar in ohlc_map.items():
        if bar.get("close"):
            prev_chg = live_map.get(sym, (0.0, None))[1]
            live_map[sym] = (float(bar["close"]), prev_chg)

    open_positions = [
        _row_to_position(r, live_price=live_map.get(str(r["symbol"]).upper(), (None, None))[0], today_et=trade_date)
        for r in open_rows
    ]
    open_syms_set = {p["symbol"] for p in open_positions}
    totals = _compute_book_totals(conn, season, live_map)

    # Phase 2: Short-term quant shortlist
    shortlists = build_quant_shortlists(conn, exclude_symbols=open_syms_set, today_d=et.date(), limit=8)

    # Phase 3: Cloud LLM PM decision (with deterministic quant fallback)
    decision = _run_pm_decision(core_conn, open_positions, shortlists, totals, cfg, trade_date)
    engine_mode = str(decision.get("engine_mode") or "quant_fallback")
    model_used = str(decision.get("model_used") or "")

    # Phase 4a: Execute management actions first (rotations free slots/cash)
    open_by_sym = {str(r["symbol"]).upper(): r for r in open_rows}
    for act in (decision.get("manage_actions") or []):
        if not isinstance(act, dict):
            continue
        sym = str(act.get("symbol") or "").upper()
        kind = str(act.get("action") or "").lower()
        reason = str(act.get("reason") or "")[:300]
        pos_row = open_by_sym.get(sym)
        if pos_row is None:
            continue
        cur_px = live_map.get(sym, (float(pos_row["avg_entry_price"]), None))[0]
        side = str(pos_row["side"]).lower()

        if kind == "close_rotate":
            res = _close_position_qty(
                conn, season, pos_row,
                qty=float(pos_row["shares"]),
                exit_price=cur_px,
                exit_reason="pm_rotate",
                trade_date=trade_date,
                note=reason or "PM rotation exit",
                now_iso=now_iso,
            )
            if res.get("executed"):
                actions_log.append(res)
                open_by_sym.pop(sym, None)
                open_syms_set.discard(sym)
        elif kind == "trim":
            res = _close_position_qty(
                conn, season, pos_row,
                qty=float(pos_row["shares"]) * 0.5,
                exit_price=cur_px,
                exit_reason="pm_trim_close",
                trade_date=trade_date,
                note=reason or "PM 50% trim",
                now_iso=now_iso,
            )
            if res.get("executed"):
                actions_log.append(res)
        elif kind == "trail_stop":
            new_sl = _safe_float(act.get("new_stop_loss"))
            cur_sl = _safe_float(pos_row["stop_loss"])
            valid = False
            if new_sl is not None and new_sl > 0:
                if side == "long" and new_sl < cur_px and (cur_sl is None or new_sl > cur_sl):
                    valid = True
                elif side == "short" and new_sl > cur_px and (cur_sl is None or new_sl < cur_sl):
                    valid = True
            if valid:
                conn.execute(
                    "UPDATE metis_portfolio_positions SET stop_loss = ?, trailing_stop_active = 1, last_reviewed_date = ?, updated_at = ? WHERE id = ?",
                    (round(new_sl, 4), trade_date, now_iso, int(pos_row["id"])),
                )
                _record_event(
                    conn, season_id=sid, position_id=int(pos_row["id"]), trade_date=trade_date,
                    event_type="trail_stop", symbol=sym, side=side, price=round(new_sl, 4),
                    note=reason or f"Trailed stop to ${new_sl:.2f}", created_at=now_iso,
                )
                actions_log.append({"action": "trail_stop", "symbol": sym, "side": side, "new_stop_loss": round(new_sl, 2), "note": reason})
        elif kind == "add_tranche":
            totals_now = _compute_book_totals(conn, season, live_map)
            max_not = totals_now["equity"] * float(cfg.get("max_gross_pct") or DEFAULT_MAX_GROSS_PCT)
            cur_not = float(pos_row["shares"]) * cur_px
            add_not = min(SCALE_TRANCHE_SIZE, max(0.0, _safe_float(act.get("notional"), SCALE_TRANCHE_SIZE) or SCALE_TRANCHE_SIZE))
            if (cur_not + add_not) <= max_not + 1e-6:
                res = _add_tranche(
                    conn, season, pos_row, price=cur_px, notional=add_not,
                    trade_date=trade_date, note=reason, now_iso=now_iso,
                )
                if res:
                    actions_log.append(res)

    # Phase 4b: Open tonight's Rising Star (Long) and Floundering (Short)
    rs_cands = {c["symbol"]: c for c in (shortlists.get("rising_stars") or [])}
    fl_cands = {c["symbol"]: c for c in (shortlists.get("floundering") or [])}

    def _try_open(pick_obj: Any, side: str, cand_map: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], str, str]:
        if not isinstance(pick_obj, dict):
            return None, "", "skipped"
        sym = str(pick_obj.get("symbol") or "").upper()
        cand = cand_map.get(sym)
        if cand is None or sym in open_syms_set:
            return sym or None, str(pick_obj.get("thesis") or ""), "skipped"
        totals_now = _compute_book_totals(conn, season, live_map)
        cap = int(cfg.get("max_longs") or DEFAULT_MAX_LONGS) if side == "long" else int(cfg.get("max_shorts") or DEFAULT_MAX_SHORTS)
        cur_cnt = totals_now["open_longs"] if side == "long" else totals_now["open_shorts"]
        if cur_cnt >= cap:
            return sym, str(pick_obj.get("thesis") or ""), "skipped"

        conv = str(pick_obj.get("conviction") or "medium").lower()
        if conv not in CONVICTION_TRANCHES:
            conv = "medium"
        max_not = totals_now["equity"] * float(cfg.get("max_gross_pct") or DEFAULT_MAX_GROSS_PCT)
        tranche = min(CONVICTION_TRANCHES[conv], max_not, float(season["cash"]))
        if tranche < 1_000.0:
            return sym, str(pick_obj.get("thesis") or ""), "skipped"

        px = float(cand["price"])
        sl = _safe_float(pick_obj.get("stop_loss"), cand["default_sl"]) or cand["default_sl"]
        tp = _safe_float(pick_obj.get("take_profit"), cand["default_tp"]) or cand["default_tp"]
        # Validate SL/TP bounds relative to price
        if side == "long":
            if sl >= px or sl < px * 0.80:
                sl = cand["default_sl"]
            if tp <= px or tp > px * 1.45:
                tp = cand["default_tp"]
        else:
            if sl <= px or sl > px * 1.20:
                sl = cand["default_sl"]
            if tp >= px or tp < px * 0.55:
                tp = cand["default_tp"]

        thesis = str(pick_obj.get("thesis") or "")
        cats = [str(x)[:80] for x in (pick_obj.get("catalysts") or cand.get("catalysts") or [])[:5]]
        res = _open_position(
            conn,
            season,
            symbol=sym,
            company_name=cand["name"],
            sector=cand["sector"],
            side=side,
            price=px,
            notional=tranche,
            stop_loss=sl,
            take_profit=tp,
            conviction=conv,
            entry_score=cand["score"],
            thesis=thesis,
            catalysts=cats,
            trade_date=trade_date,
            now_iso=now_iso,
        )
        if res:
            open_syms_set.add(sym)
            live_map[sym] = (px, cand.get("change_pct"))
            actions_log.append(res)
            return sym, thesis, "opened"
        return sym, thesis, "skipped"

    rs_sym, rs_thesis, rs_action = _try_open(decision.get("rising_star"), "long", rs_cands)
    fl_sym, fl_thesis, fl_action = _try_open(decision.get("floundering"), "short", fl_cands)

    # Phase 4c: Save snapshot & session journal
    totals_end = _compute_book_totals(conn, season, live_map)
    spy_px = _get_spy_price(conn)
    user_eq = _get_user_portfolio_equity(conn)
    spy_start = season.get("spy_start_price") or spy_px
    user_start = season.get("user_start_equity") or user_eq
    if not season.get("spy_start_price") and spy_px:
        season["spy_start_price"] = spy_px
        conn.execute("UPDATE metis_portfolio_seasons SET spy_start_price = ? WHERE id = ?", (spy_px, sid))
    if not season.get("user_start_equity") and user_eq:
        season["user_start_equity"] = user_eq
        conn.execute("UPDATE metis_portfolio_seasons SET user_start_equity = ? WHERE id = ?", (user_eq, sid))

    start_cap = float(season["starting_capital"])
    spy_norm = round(start_cap * (spy_px / spy_start), 2) if (spy_px and spy_start and spy_start > 0) else None
    user_norm = round(start_cap * (user_eq / user_start), 2) if (user_eq and user_start and user_start > 0) else None

    conn.execute(
        """
        INSERT INTO metis_portfolio_snapshots
            (season_id, trade_date, equity, cash, gross_exposure, net_exposure,
             realized_pnl, unrealized_pnl, open_longs, open_shorts,
             spy_price, spy_normalized, user_portfolio_value, user_normalized, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(season_id, trade_date) DO UPDATE SET
            equity = excluded.equity,
            cash = excluded.cash,
            gross_exposure = excluded.gross_exposure,
            net_exposure = excluded.net_exposure,
            realized_pnl = excluded.realized_pnl,
            unrealized_pnl = excluded.unrealized_pnl,
            open_longs = excluded.open_longs,
            open_shorts = excluded.open_shorts,
            spy_price = excluded.spy_price,
            spy_normalized = excluded.spy_normalized,
            user_portfolio_value = excluded.user_portfolio_value,
            user_normalized = excluded.user_normalized,
            recorded_at = excluded.recorded_at
        """,
        (
            sid, trade_date, totals_end["equity"], totals_end["cash"],
            totals_end["gross_exposure"], totals_end["net_exposure"],
            totals_end["realized_pnl"], totals_end["unrealized_pnl"],
            totals_end["open_longs"], totals_end["open_shorts"],
            spy_px, spy_norm, user_eq, user_norm, now_iso,
        ),
    )

    journal_entry = str(decision.get("journal_entry") or "").strip()[:1600]
    market_note = str(decision.get("market_note") or "").strip()[:240]
    conn.execute(
        """
        INSERT INTO metis_portfolio_sessions
            (season_id, trade_date, run_at, engine_mode, model_used,
             rising_star_symbol, rising_star_thesis, rising_star_action,
             floundering_symbol, floundering_thesis, floundering_action,
             journal_entry, market_note, actions_json, shortlist_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(season_id, trade_date) DO UPDATE SET
            run_at = excluded.run_at,
            engine_mode = excluded.engine_mode,
            model_used = excluded.model_used,
            rising_star_symbol = excluded.rising_star_symbol,
            rising_star_thesis = excluded.rising_star_thesis,
            rising_star_action = excluded.rising_star_action,
            floundering_symbol = excluded.floundering_symbol,
            floundering_thesis = excluded.floundering_thesis,
            floundering_action = excluded.floundering_action,
            journal_entry = excluded.journal_entry,
            market_note = excluded.market_note,
            actions_json = excluded.actions_json,
            shortlist_json = excluded.shortlist_json
        """,
        (
            sid, trade_date, now_iso, engine_mode, model_used,
            rs_sym, rs_thesis[:600], rs_action,
            fl_sym, fl_thesis[:600], fl_action,
            journal_entry, market_note,
            json.dumps(actions_log),
            json.dumps({"rising_stars": shortlists.get("rising_stars", [])[:5], "floundering": shortlists.get("floundering", [])[:5]}),
        ),
    )
    conn.commit()

    sess_row = conn.execute(
        "SELECT * FROM metis_portfolio_sessions WHERE season_id = ? AND trade_date = ?",
        (sid, trade_date),
    ).fetchone()
    sess_dict = _row_to_session(sess_row)
    _emit_notifications(core_conn, season, sess_dict)

    return {
        "status": "completed",
        "trade_date": trade_date,
        "engine_mode": engine_mode,
        "session": sess_dict,
        "actions_count": len(actions_log),
        "summary": f"Metis Portfolio {trade_date}: +{rs_sym or '—'} / -{fl_sym or '—'} · Equity ${totals_end['equity']:,.0f}",
        "workspace": get_metis_portfolio_workspace(conn, season_id=sid, now_utc=utc_now),
    }


def _row_to_session(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "season_id": int(row["season_id"]),
        "trade_date": str(row["trade_date"]),
        "run_at": str(row["run_at"]),
        "engine_mode": str(row["engine_mode"]),
        "model_used": str(row["model_used"] or ""),
        "rising_star_symbol": row["rising_star_symbol"],
        "rising_star_thesis": str(row["rising_star_thesis"] or ""),
        "rising_star_action": str(row["rising_star_action"] or "skipped"),
        "floundering_symbol": row["floundering_symbol"],
        "floundering_thesis": str(row["floundering_thesis"] or ""),
        "floundering_action": str(row["floundering_action"] or "skipped"),
        "journal_entry": str(row["journal_entry"] or ""),
        "market_note": str(row["market_note"] or ""),
        "actions": _load_json(row["actions_json"], []),
        "shortlist": _load_json(row["shortlist_json"], {}),
    }


def _compute_stats(
    closed_positions: List[Dict[str, Any]],
    equity_curve: List[Dict[str, Any]],
    totals: Dict[str, float],
    season: Dict[str, Any],
    spy_cur: Optional[float],
    user_cur: Optional[float],
) -> Dict[str, Any]:
    start_cap = float(season["starting_capital"] or DEFAULT_STARTING_CAPITAL)
    equity = float(totals["equity"])
    total_pnl = equity - start_cap
    total_pnl_pct = total_pnl / start_cap if start_cap > 0 else 0.0

    spy_start = _safe_float(season.get("spy_start_price"))
    spy_ret_pct = ((spy_cur - spy_start) / spy_start) if (spy_cur and spy_start and spy_start > 0) else None
    vs_spy_pct = (total_pnl_pct - spy_ret_pct) if spy_ret_pct is not None else None

    user_start = _safe_float(season.get("user_start_equity"))
    user_ret_pct = ((user_cur - user_start) / user_start) if (user_cur and user_start and user_start > 0) else None
    vs_user_pct = (total_pnl_pct - user_ret_pct) if user_ret_pct is not None else None

    longs = [p for p in closed_positions if p["side"] == "long"]
    shorts = [p for p in closed_positions if p["side"] == "short"]

    def _side_stats(items: List[Dict[str, Any]]) -> Tuple[Optional[float], Optional[float], float, int]:
        if not items:
            return None, None, 0.0, 0
        wins = sum(1 for p in items if float(p.get("realized_pnl") or 0) > 0)
        avg_pct = sum(float(p.get("realized_pnl_pct") or 0) for p in items) / len(items)
        tot_pnl = sum(float(p.get("realized_pnl") or 0) for p in items)
        return round(wins / len(items), 4), round(avg_pct, 5), round(tot_pnl, 2), wins

    long_wr, long_avg, long_pnl, long_wins = _side_stats(longs)
    short_wr, short_avg, short_pnl, short_wins = _side_stats(shorts)
    total_closed = len(closed_positions)
    win_rate = round((long_wins + short_wins) / total_closed, 4) if total_closed > 0 else None
    ls_spread = round((long_avg or 0.0) + (short_avg or 0.0), 5) if (longs and shorts) else None

    # Current streak (positive = consecutive wins, negative = consecutive losses)
    streak = 0
    for p in closed_positions:  # newest first
        pnl = float(p.get("realized_pnl") or 0)
        if streak == 0:
            streak = 1 if pnl > 0 else (-1 if pnl < 0 else 0)
        elif streak > 0 and pnl > 0:
            streak += 1
        elif streak < 0 and pnl < 0:
            streak -= 1
        else:
            break

    # Approximate annualized Sharpe from snapshot daily returns
    sharpe: Optional[float] = None
    if len(equity_curve) >= 5:
        rets: List[float] = []
        for i in range(1, len(equity_curve)):
            prev_eq = float(equity_curve[i - 1]["equity"])
            cur_eq = float(equity_curve[i]["equity"])
            if prev_eq > 0:
                rets.append((cur_eq - prev_eq) / prev_eq)
        if len(rets) >= 4:
            mean_r = sum(rets) / len(rets)
            var = sum((r - mean_r) ** 2 for r in rets) / len(rets)
            std_r = math.sqrt(var)
            if std_r > 1e-8:
                sharpe = round((mean_r / std_r) * math.sqrt(252), 2)

    return {
        "equity": round(equity, 2),
        "cash": round(float(totals["cash"]), 2),
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl_pct, 5),
        "realized_pnl": round(float(totals["realized_pnl"]), 2),
        "unrealized_pnl": round(float(totals["unrealized_pnl"]), 2),
        "gross_exposure": round(float(totals["gross_exposure"]), 2),
        "gross_exposure_pct": round(totals["gross_exposure"] / equity, 4) if equity > 0 else 0.0,
        "net_exposure": round(float(totals["net_exposure"]), 2),
        "net_exposure_pct": round(totals["net_exposure"] / equity, 4) if equity > 0 else 0.0,
        "open_longs": int(totals["open_longs"]),
        "open_shorts": int(totals["open_shorts"]),
        "spy_return_pct": round(spy_ret_pct, 5) if spy_ret_pct is not None else None,
        "vs_spy_pct": round(vs_spy_pct, 5) if vs_spy_pct is not None else None,
        "user_return_pct": round(user_ret_pct, 5) if user_ret_pct is not None else None,
        "vs_user_pct": round(vs_user_pct, 5) if vs_user_pct is not None else None,
        "total_closed": total_closed,
        "win_rate": win_rate,
        "long_closed": len(longs),
        "long_win_rate": long_wr,
        "long_avg_pct": long_avg,
        "long_realized_pnl": long_pnl,
        "short_closed": len(shorts),
        "short_win_rate": short_wr,
        "short_avg_pct": short_avg,
        "short_realized_pnl": short_pnl,
        "long_short_spread_pct": ls_spread,
        "current_streak": streak,
        "sharpe_approx": sharpe,
    }


def get_metis_portfolio_workspace(
    conn: sqlite3.Connection,
    *,
    season_id: Optional[int] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    ensure_metis_portfolio_tables(conn)
    active = ensure_active_season(conn, now_utc=now_utc)
    if season_id is not None:
        srow = conn.execute("SELECT * FROM metis_portfolio_seasons WHERE id = ?", (int(season_id),)).fetchone()
        season = _row_to_season(srow) if srow else active
    else:
        season = active

    sid = int(season["id"])
    et = now_et(now_utc)
    today_et = et.date().isoformat()

    seasons_rows = conn.execute("SELECT * FROM metis_portfolio_seasons ORDER BY id DESC").fetchall()
    seasons = [_row_to_season(r) for r in seasons_rows]

    open_rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open' ORDER BY side ASC, opened_date DESC, id DESC",
        (sid,),
    ).fetchall()
    closed_rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'closed' ORDER BY closed_date DESC, id DESC LIMIT 120",
        (sid,),
    ).fetchall()

    live_map = _fetch_live_prices_map(conn, [str(r["symbol"]).upper() for r in open_rows])
    open_positions = [
        _row_to_position(
            r,
            live_price=live_map.get(str(r["symbol"]).upper(), (None, None))[0],
            day_change_pct=live_map.get(str(r["symbol"]).upper(), (None, None))[1],
            today_et=today_et,
        )
        for r in open_rows
    ]
    closed_positions = [_row_to_position(r, today_et=today_et) for r in closed_rows]

    sess_rows = conn.execute(
        "SELECT * FROM metis_portfolio_sessions WHERE season_id = ? ORDER BY trade_date DESC LIMIT 30",
        (sid,),
    ).fetchall()
    sessions = [_row_to_session(r) for r in sess_rows]

    evt_rows = conn.execute(
        "SELECT * FROM metis_portfolio_events WHERE season_id = ? ORDER BY id DESC LIMIT 60",
        (sid,),
    ).fetchall()
    events = [
        {
            "id": int(r["id"]),
            "position_id": r["position_id"],
            "trade_date": str(r["trade_date"]),
            "event_type": str(r["event_type"]),
            "symbol": str(r["symbol"]),
            "side": str(r["side"]),
            "shares": _safe_float(r["shares"]),
            "price": _safe_float(r["price"]),
            "notional": _safe_float(r["notional"]),
            "realized_pnl": _safe_float(r["realized_pnl"]),
            "note": str(r["note"] or ""),
            "created_at": str(r["created_at"]),
        }
        for r in evt_rows
    ]

    snap_rows = conn.execute(
        "SELECT * FROM metis_portfolio_snapshots WHERE season_id = ? ORDER BY trade_date ASC",
        (sid,),
    ).fetchall()
    equity_curve = [
        {
            "trade_date": str(r["trade_date"]),
            "equity": round(float(r["equity"]), 2),
            "cash": round(float(r["cash"]), 2),
            "gross_exposure": round(float(r["gross_exposure"]), 2),
            "net_exposure": round(float(r["net_exposure"]), 2),
            "spy_normalized": _safe_float(r["spy_normalized"]),
            "user_normalized": _safe_float(r["user_normalized"]),
        }
        for r in snap_rows
    ]

    totals = _compute_book_totals(conn, season, live_map)
    spy_cur = _get_spy_price(conn)
    user_cur = _get_user_portfolio_equity(conn)
    stats = _compute_stats(closed_positions, equity_curve, totals, season, spy_cur, user_cur)
    ran_today = any(s["trade_date"] == today_et for s in sessions)

    return {
        "season": season,
        "seasons": seasons,
        "stats": stats,
        "open_positions": open_positions,
        "closed_positions": closed_positions,
        "sessions": sessions,
        "events": events,
        "equity_curve": equity_curve,
        "schedule": {
            "run_hour_et": DEFAULT_RUN_HOUR_ET,
            "is_market_day": is_us_market_day(et.date()),
            "today_et": today_et,
            "ran_today": ran_today,
            "next_run_et": _next_run_et_iso(now_utc, ran_today=ran_today),
            "telegram_enabled": bool((season.get("config") or {}).get("telegram_enabled")),
            "max_longs": int((season.get("config") or {}).get("max_longs") or DEFAULT_MAX_LONGS),
            "max_shorts": int((season.get("config") or {}).get("max_shorts") or DEFAULT_MAX_SHORTS),
        },
    }


def get_metis_portfolio_home_summary(conn: sqlite3.Connection, *, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    ensure_metis_portfolio_tables(conn)
    season = ensure_active_season(conn, now_utc=now_utc)
    sid = int(season["id"])
    et = now_et(now_utc)
    today_et = et.date().isoformat()
    open_rows = conn.execute(
        "SELECT symbol, side, shares, avg_entry_price, entry_notional FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open'",
        (sid,),
    ).fetchall()
    live_map = _fetch_live_prices_map(conn, [str(r["symbol"]).upper() for r in open_rows])
    totals = _compute_book_totals(conn, season, live_map)
    start_cap = float(season["starting_capital"] or DEFAULT_STARTING_CAPITAL)
    pnl_pct = (totals["equity"] - start_cap) / start_cap if start_cap > 0 else 0.0
    spy_cur = _get_spy_price(conn)
    spy_start = _safe_float(season.get("spy_start_price"))
    vs_spy = (pnl_pct - ((spy_cur - spy_start) / spy_start)) if (spy_cur and spy_start and spy_start > 0) else None
    latest = conn.execute(
        "SELECT trade_date, rising_star_symbol, floundering_symbol, engine_mode FROM metis_portfolio_sessions WHERE season_id = ? ORDER BY trade_date DESC LIMIT 1",
        (sid,),
    ).fetchone()
    return {
        "season_name": season["name"],
        "equity": totals["equity"],
        "total_pnl": round(totals["equity"] - start_cap, 2),
        "total_pnl_pct": round(pnl_pct, 5),
        "vs_spy_pct": round(vs_spy, 5) if vs_spy is not None else None,
        "open_longs": int(totals["open_longs"]),
        "open_shorts": int(totals["open_shorts"]),
        "latest_trade_date": str(latest["trade_date"]) if latest else None,
        "latest_rising_star": latest["rising_star_symbol"] if latest else None,
        "latest_floundering": latest["floundering_symbol"] if latest else None,
        "ran_today": bool(latest and str(latest["trade_date"]) == today_et),
    }


def start_new_season(
    conn: sqlite3.Connection,
    *,
    name: Optional[str] = None,
    starting_capital: float = DEFAULT_STARTING_CAPITAL,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    ensure_metis_portfolio_tables(conn)
    utc_now = now_utc or datetime.now(timezone.utc)
    now_iso = utc_now.isoformat()
    trade_date = now_et(utc_now).date().isoformat()
    active = ensure_active_season(conn, now_utc=utc_now)
    sid = int(active["id"])
    prev_cfg = dict(active.get("config") or _default_season_config())

    open_rows = conn.execute(
        "SELECT * FROM metis_portfolio_positions WHERE season_id = ? AND status = 'open'",
        (sid,),
    ).fetchall()
    live_map = _fetch_live_prices_map(conn, [str(r["symbol"]).upper() for r in open_rows])
    for r in open_rows:
        sym = str(r["symbol"]).upper()
        cur_px = live_map.get(sym, (float(r["avg_entry_price"]), None))[0]
        _close_position_qty(
            conn, active, r, qty=float(r["shares"]), exit_price=cur_px,
            exit_reason="season_reset", trade_date=trade_date,
            note="Season archived (mark-to-market close)", now_iso=now_iso,
        )

    conn.execute(
        "UPDATE metis_portfolio_seasons SET status = 'archived', ended_at = ? WHERE id = ?",
        (now_iso, sid),
    )
    cnt_row = conn.execute("SELECT COUNT(*) FROM metis_portfolio_seasons").fetchone()
    next_num = int(cnt_row[0] or 1) + 1
    season_name = (name or "").strip()[:60] or f"Season {next_num}"
    cap = _clamp(float(starting_capital or DEFAULT_STARTING_CAPITAL), 10_000.0, 10_000_000.0)
    spy_px = _get_spy_price(conn)
    user_eq = _get_user_portfolio_equity(conn)
    conn.execute(
        """
        INSERT INTO metis_portfolio_seasons
            (name, status, starting_capital, cash, realized_pnl, spy_start_price, user_start_equity, started_at, config_json)
        VALUES (?, 'active', ?, ?, 0.0, ?, ?, ?, ?)
        """,
        (season_name, cap, cap, spy_px, user_eq, now_iso, json.dumps(prev_cfg)),
    )
    conn.commit()
    return get_metis_portfolio_workspace(conn, now_utc=utc_now)


def update_metis_portfolio_settings(
    conn: sqlite3.Connection,
    *,
    telegram_enabled: Optional[bool] = None,
) -> Dict[str, Any]:
    season = ensure_active_season(conn)
    cfg = dict(season.get("config") or _default_season_config())
    if telegram_enabled is not None:
        cfg["telegram_enabled"] = bool(telegram_enabled)
    conn.execute(
        "UPDATE metis_portfolio_seasons SET config_json = ? WHERE id = ?",
        (json.dumps(cfg), int(season["id"])),
    )
    conn.commit()
    return get_metis_portfolio_workspace(conn)
