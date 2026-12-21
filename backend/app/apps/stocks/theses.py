from __future__ import annotations

from datetime import date, datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

_ET_TZ = ZoneInfo("America/New_York")
_VALID_HORIZONS = ("1M", "3M", "6M", "Ad-hoc")
_VALID_VERDICTS = ("Intact", "Watch", "Broken")
_VALID_STATUSES = ("active", "watch", "broken")


def _today_et() -> date:
    return datetime.now(_ET_TZ).date()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_date(raw: Optional[str]) -> Optional[date]:
    s = str(raw or "").strip()[:10]
    if len(s) != 10:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS investment_theses (
            symbol TEXT PRIMARY KEY,
            entry_price REAL,
            opened_at TEXT NOT NULL,
            thesis_summary TEXT NOT NULL DEFAULT '',
            assumptions_json TEXT NOT NULL DEFAULT '[]',
            invalidation_rule TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            last_reviewed_at TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS thesis_checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT NOT NULL,
            horizon TEXT NOT NULL,
            review_date TEXT NOT NULL,
            price_at_review REAL,
            return_since_entry_pct REAL,
            verdict TEXT NOT NULL DEFAULT 'Intact',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )


def ensure_holding_theses(conn: sqlite3.Connection) -> int:
    """Auto-create skeleton theses for every Portfolio holding that does not yet have one."""
    _ensure_tables(conn)
    existing = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM investment_theses").fetchall()
    }
    holdings = conn.execute(
        "SELECT symbol, avg_cost, notes, updated_at FROM portfolio_holdings"
    ).fetchall()
    if not holdings:
        return 0

    now_iso = _now_iso()
    today_str = _today_et().isoformat()
    inserted = 0
    for h in holdings:
        sym = str(h["symbol"]).upper()
        if sym in existing:
            continue
        tx_row = conn.execute(
            "SELECT MIN(created_at) AS first_at FROM portfolio_transactions "
            "WHERE symbol = ? AND action IN ('BUY', 'ADD', 'PROMOTE')",
            (sym,),
        ).fetchone()
        opened_raw = (tx_row["first_at"] if tx_row and tx_row["first_at"] else None) or h["updated_at"] or today_str
        opened_at = str(opened_raw)[:10] if len(str(opened_raw)) >= 10 else today_str
        entry_px = float(h["avg_cost"]) if h["avg_cost"] and float(h["avg_cost"]) > 0 else None
        summary = str(h["notes"] or "").strip()
        conn.execute(
            """
            INSERT OR IGNORE INTO investment_theses (
                symbol, entry_price, opened_at, thesis_summary, assumptions_json,
                invalidation_rule, status, last_reviewed_at, updated_at
            ) VALUES (?, ?, ?, ?, '[]', '', 'active', NULL, ?)
            """,
            (sym, entry_px, opened_at, summary, now_iso),
        )
        inserted += 1

    if inserted > 0:
        conn.commit()
    return inserted


def _compute_due_state(
    opened_at: str,
    last_reviewed_at: Optional[str],
    completed_horizons: set[str],
    today: date,
) -> Tuple[bool, Optional[str], int, Optional[int]]:
    open_dt = _parse_date(opened_at) or today
    days_open = max(0, (today - open_dt).days)
    rev_dt = _parse_date(last_reviewed_at)
    days_since_review = max(0, (today - rev_dt).days) if rev_dt is not None else None

    if days_open >= 30 and "1M" not in completed_horizons:
        return True, "1M", days_open, days_since_review
    if days_open >= 90 and "3M" not in completed_horizons:
        return True, "3M", days_open, days_since_review
    if days_open >= 180 and "6M" not in completed_horizons:
        return True, "6M", days_open, days_since_review
    if days_since_review is not None and days_since_review >= 90:
        return True, "90D Stale", days_open, days_since_review
    return False, None, days_open, days_since_review


def _parse_assumptions(raw: Optional[str]) -> List[str]:
    try:
        data = json.loads(raw or "[]")
        if isinstance(data, list):
            return [str(x).strip() for x in data if str(x).strip()][:8]
    except Exception:
        pass
    return []


def get_thesis_for_symbol(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("Symbol is required.")

    _ensure_tables(conn)
    ensure_holding_theses(conn)

    srow = conn.execute("SELECT price FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    current_px = float(srow["price"]) if srow and srow["price"] and float(srow["price"]) > 0 else None
    hrow = conn.execute("SELECT avg_cost FROM portfolio_holdings WHERE symbol = ?", (sym,)).fetchone()
    is_held = hrow is not None

    row = conn.execute("SELECT * FROM investment_theses WHERE symbol = ?", (sym,)).fetchone()
    cp_rows = conn.execute(
        "SELECT id, symbol, horizon, review_date, price_at_review, return_since_entry_pct, "
        "verdict, notes, created_at FROM thesis_checkpoints WHERE symbol = ? ORDER BY review_date DESC, id DESC",
        (sym,),
    ).fetchall()
    checkpoints = [dict(r) for r in cp_rows]
    completed_horizons = {str(c["horizon"]) for c in checkpoints}

    today = _today_et()
    if row is None:
        return {
            "symbol": sym,
            "has_thesis": False,
            "is_held": is_held,
            "is_skeleton": False,
            "entry_price": float(hrow["avg_cost"]) if hrow and hrow["avg_cost"] else current_px,
            "current_price": current_px,
            "return_since_entry_pct": None,
            "opened_at": today.isoformat(),
            "thesis_summary": "",
            "assumptions": [],
            "invalidation_rule": "",
            "status": "active",
            "last_reviewed_at": None,
            "updated_at": None,
            "days_open": 0,
            "days_since_review": None,
            "review_due": False,
            "next_due_checkpoint": None,
            "checkpoints": [],
        }

    assumptions = _parse_assumptions(row["assumptions_json"])
    summary = str(row["thesis_summary"] or "").strip()
    invalidation = str(row["invalidation_rule"] or "").strip()
    is_skeleton = not summary and not assumptions and not invalidation
    entry_px = float(row["entry_price"]) if row["entry_price"] and float(row["entry_price"]) > 0 else None
    ret_pct = (
        round((current_px - entry_px) / entry_px * 100.0, 2)
        if (current_px is not None and entry_px is not None and entry_px > 0)
        else None
    )
    due, next_cp, days_open, days_since_rev = _compute_due_state(
        str(row["opened_at"] or today.isoformat()),
        row["last_reviewed_at"],
        completed_horizons,
        today,
    )

    return {
        "symbol": sym,
        "has_thesis": True,
        "is_held": is_held,
        "is_skeleton": is_skeleton,
        "entry_price": entry_px,
        "current_price": current_px,
        "return_since_entry_pct": ret_pct,
        "opened_at": str(row["opened_at"] or today.isoformat()),
        "thesis_summary": summary,
        "assumptions": assumptions,
        "invalidation_rule": invalidation,
        "status": str(row["status"] or "active"),
        "last_reviewed_at": row["last_reviewed_at"],
        "updated_at": row["updated_at"],
        "days_open": days_open,
        "days_since_review": days_since_rev,
        "review_due": due,
        "next_due_checkpoint": next_cp,
        "checkpoints": checkpoints,
    }


def upsert_thesis(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    thesis_summary: str,
    assumptions: List[str],
    invalidation_rule: str,
    entry_price: Optional[float] = None,
    status: str = "active",
    opened_at: Optional[str] = None,
) -> Dict[str, Any]:
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("Symbol is required.")
    _ensure_tables(conn)

    clean_status = str(status or "active").strip().lower()
    if clean_status not in _VALID_STATUSES:
        clean_status = "active"
    clean_assumptions = [str(a).strip() for a in (assumptions or []) if str(a).strip()][:8]
    clean_summary = str(thesis_summary or "").strip()[:1500]
    clean_inval = str(invalidation_rule or "").strip()[:600]
    now_iso = _now_iso()
    today_str = _today_et().isoformat()

    existing = conn.execute("SELECT entry_price, opened_at FROM investment_theses WHERE symbol = ?", (sym,)).fetchone()
    eff_opened = (opened_at or (existing["opened_at"] if existing else None) or today_str)[:10]
    eff_entry = entry_price
    if eff_entry is None or eff_entry <= 0:
        if existing and existing["entry_price"]:
            eff_entry = float(existing["entry_price"])
        else:
            hrow = conn.execute("SELECT avg_cost FROM portfolio_holdings WHERE symbol = ?", (sym,)).fetchone()
            srow = conn.execute("SELECT price FROM stocks WHERE symbol = ?", (sym,)).fetchone()
            eff_entry = (
                float(hrow["avg_cost"])
                if hrow and hrow["avg_cost"]
                else (float(srow["price"]) if srow and srow["price"] else None)
            )

    conn.execute(
        """
        INSERT INTO investment_theses (
            symbol, entry_price, opened_at, thesis_summary, assumptions_json,
            invalidation_rule, status, last_reviewed_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            entry_price = COALESCE(excluded.entry_price, investment_theses.entry_price),
            opened_at = excluded.opened_at,
            thesis_summary = excluded.thesis_summary,
            assumptions_json = excluded.assumptions_json,
            invalidation_rule = excluded.invalidation_rule,
            status = excluded.status,
            updated_at = excluded.updated_at
        """,
        (
            sym,
            eff_entry,
            eff_opened,
            clean_summary,
            json.dumps(clean_assumptions),
            clean_inval,
            clean_status,
            now_iso[:10],
            now_iso,
        ),
    )
    conn.commit()
    return get_thesis_for_symbol(conn, sym)


def seed_thesis_from_cached_memo(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    """Populate a thesis from the cached balanced AI Investment Memo (0 LLM cost)."""
    from .ai import get_cached_stock_memo

    sym = str(symbol or "").strip().upper()
    memo = get_cached_stock_memo(conn, sym, lens="balanced")
    if not memo:
        raise ValueError(f"No cached AI Investment Memo found for {sym}. Generate a memo first.")

    summary = str(memo.get("executive_summary") or "").strip()
    assumptions = [str(b).strip() for b in (memo.get("bull_case") or []) if str(b).strip()][:4]
    bears = [str(b).strip() for b in (memo.get("bear_case") or []) if str(b).strip()]
    invalidation = bears[0] if bears else ""

    return upsert_thesis(
        conn,
        sym,
        thesis_summary=summary,
        assumptions=assumptions,
        invalidation_rule=invalidation,
        status="active",
    )


def add_thesis_checkpoint(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    horizon: str,
    verdict: str,
    notes: str = "",
) -> Dict[str, Any]:
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("Symbol is required.")

    clean_horizon = str(horizon or "Ad-hoc").strip()
    if clean_horizon not in _VALID_HORIZONS:
        raise ValueError(f"Unsupported checkpoint horizon '{clean_horizon}'.")
    clean_verdict = str(verdict or "Intact").strip().title()
    if clean_verdict not in _VALID_VERDICTS:
        raise ValueError(f"Unsupported checkpoint verdict '{clean_verdict}'.")

    _ensure_tables(conn)
    ensure_holding_theses(conn)

    # Ensure thesis record exists even for non-held watchlist names
    existing = conn.execute("SELECT entry_price FROM investment_theses WHERE symbol = ?", (sym,)).fetchone()
    srow = conn.execute("SELECT price FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    hrow = conn.execute("SELECT avg_cost FROM portfolio_holdings WHERE symbol = ?", (sym,)).fetchone()
    price_now = (
        float(srow["price"])
        if srow and srow["price"] and float(srow["price"]) > 0
        else (float(hrow["avg_cost"]) if hrow and hrow["avg_cost"] else None)
    )

    today_str = _today_et().isoformat()
    now_iso = _now_iso()
    if existing is None:
        conn.execute(
            """
            INSERT INTO investment_theses (
                symbol, entry_price, opened_at, thesis_summary, assumptions_json,
                invalidation_rule, status, last_reviewed_at, updated_at
            ) VALUES (?, ?, ?, '', '[]', '', 'active', ?, ?)
            """,
            (sym, price_now, today_str, today_str, now_iso),
        )
        entry_px = price_now
    else:
        entry_px = float(existing["entry_price"]) if existing["entry_price"] and float(existing["entry_price"]) > 0 else None

    ret_pct = (
        round((price_now - entry_px) / entry_px * 100.0, 2)
        if (price_now is not None and entry_px is not None and entry_px > 0)
        else None
    )

    conn.execute(
        """
        INSERT INTO thesis_checkpoints (
            symbol, horizon, review_date, price_at_review, return_since_entry_pct,
            verdict, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (sym, clean_horizon, today_str, price_now, ret_pct, clean_verdict, str(notes or "").strip()[:800], now_iso),
    )

    new_status = "broken" if clean_verdict == "Broken" else ("watch" if clean_verdict == "Watch" else "active")
    conn.execute(
        "UPDATE investment_theses SET status = ?, last_reviewed_at = ?, updated_at = ? WHERE symbol = ?",
        (new_status, today_str, now_iso, sym),
    )
    conn.commit()
    return get_thesis_for_symbol(conn, sym)


def list_holding_thesis_statuses(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """Return compact thesis status map keyed by symbol for all held positions."""
    _ensure_tables(conn)
    ensure_holding_theses(conn)

    held_syms = [
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    ]
    if not held_syms:
        return {}

    placeholders = ",".join("?" for _ in held_syms)
    rows = conn.execute(
        f"SELECT symbol, opened_at, thesis_summary, assumptions_json, invalidation_rule, status, last_reviewed_at "
        f"FROM investment_theses WHERE symbol IN ({placeholders})",
        held_syms,
    ).fetchall()

    cp_map: Dict[str, set[str]] = {sym: set() for sym in held_syms}
    cp_counts: Dict[str, int] = {sym: 0 for sym in held_syms}
    for cr in conn.execute(
        f"SELECT symbol, horizon FROM thesis_checkpoints WHERE symbol IN ({placeholders})",
        held_syms,
    ).fetchall():
        s = str(cr["symbol"]).upper()
        cp_map.setdefault(s, set()).add(str(cr["horizon"]))
        cp_counts[s] = cp_counts.get(s, 0) + 1

    today = _today_et()
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        sym = str(r["symbol"]).upper()
        summary = str(r["thesis_summary"] or "").strip()
        assumptions = _parse_assumptions(r["assumptions_json"])
        inval = str(r["invalidation_rule"] or "").strip()
        is_skeleton = not summary and not assumptions and not inval
        due, next_cp, days_open, _ = _compute_due_state(
            str(r["opened_at"] or today.isoformat()),
            r["last_reviewed_at"],
            cp_map.get(sym, set()),
            today,
        )
        out[sym] = {
            "symbol": sym,
            "has_thesis": True,
            "is_skeleton": is_skeleton,
            "status": str(r["status"] or "active"),
            "review_due": due,
            "next_due_checkpoint": next_cp,
            "days_open": days_open,
            "checkpoints_count": cp_counts.get(sym, 0),
        }
    return out
