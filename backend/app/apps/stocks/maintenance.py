"""Automated maintenance sweep for Alpha (stocks domain).

Runs gently in the background (default 6h interval) via ``stocks_maintenance``:
1. Refreshes stale (>7d) Model Price Targets — Portfolio & Pre-Buy first, plus the oldest
   ``max_universe_pts`` remaining equities (custom Target Lock PTs strictly protected).
2. Warms the IPO & Lockup Expiration cache (``alpha_ipo_cache``) for ``L Xd`` badges.
3. Pre-warms SEC EDGAR XBRL fundamental chart datasets for active Portfolio & Pre-Buy tickers.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import os
import sqlite3
import time
from typing import Any, Dict, List

from .durability import refresh_valuations_batch
from .fundamental_charts import _fetch_symbol_fundamentals, ensure_fundamental_chart_tables
from .ipo_radar import get_ipo_radar_data
from .youtube import prune_old_youtube_analyses

logger = logging.getLogger(__name__)

_XBRL_FRESH_SECONDS = 12 * 3600


def _load_active_book_symbols(conn: sqlite3.Connection) -> List[str]:
    seen = set()
    ordered: List[str] = []
    for query in (
        "SELECT DISTINCT UPPER(symbol) FROM portfolio_holdings WHERE shares > 0 ORDER BY symbol",
        "SELECT DISTINCT UPPER(symbol) FROM prebuy_items ORDER BY symbol",
    ):
        try:
            for row in conn.execute(query).fetchall():
                sym = str(row[0] or "").strip().upper()
                if sym and sym not in seen:
                    seen.add(sym)
                    ordered.append(sym)
        except Exception:
            continue
    return ordered


def _select_stale_pt_targets(
    conn: sqlite3.Connection,
    book_syms: List[str],
    *,
    max_universe_pts: int,
    stale_days: int,
) -> List[str]:
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=max(1, stale_days))).isoformat()
    book_set = set(book_syms)

    # 1) Stale Portfolio & Pre-Buy equities (custom PTs strictly protected)
    book_targets: List[str] = []
    rest_targets: List[str] = []
    try:
        rows = conn.execute(
            """
            SELECT UPPER(symbol) AS sym, model_updated_at
            FROM stocks
            WHERE is_benchmark = 0
              AND COALESCE(model_pt_is_custom, 0) = 0
              AND COALESCE(universe_pack, '') != 'etfs'
              AND (model_updated_at IS NULL OR model_updated_at = '' OR model_updated_at < ?)
            ORDER BY COALESCE(model_updated_at, '') ASC, symbol ASC
            """,
            (cutoff_iso,),
        ).fetchall()
    except Exception:
        return []

    for row in rows:
        sym = str(row[0] or "").strip().upper()
        if not sym:
            continue
        if sym in book_set:
            book_targets.append(sym)
        elif len(rest_targets) < max(0, max_universe_pts):
            rest_targets.append(sym)

    return book_targets + rest_targets


def _prewarm_xbrl_cache(
    conn: sqlite3.Connection,
    book_syms: List[str],
    *,
    max_symbols: int = 40,
    pause_sec: float = 0.2,
) -> int:
    ensure_fundamental_chart_tables(conn)
    fresh_cutoff = datetime.now(timezone.utc) - timedelta(seconds=_XBRL_FRESH_SECONDS)
    warmed = 0
    targets = book_syms[: max(0, max_symbols)]
    for idx, sym in enumerate(targets):
        try:
            row = conn.execute(
                "SELECT updated_at FROM alpha_fundamental_chart_cache WHERE symbol = ?",
                (sym,),
            ).fetchone()
            if row and row[0]:
                try:
                    updated_dt = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
                    if updated_dt >= fresh_cutoff:
                        continue
                except ValueError:
                    pass
            ds = _fetch_symbol_fundamentals(conn, sym, force_refresh=False)
            if ds and ds.get("source") in ("sec_xbrl", "yfinance"):
                warmed += 1
            if pause_sec > 0 and idx + 1 < len(targets):
                time.sleep(pause_sec)
        except Exception as exc:
            logger.debug("XBRL pre-warm skipped for %s: %s", sym, exc)
    return warmed


def run_alpha_maintenance_sweep(
    conn: sqlite3.Connection,
    *,
    max_universe_pts: int = 20,
    stale_days: int = 7,
    force_ipo: bool = False,
) -> Dict[str, Any]:
    """Run Alpha background maintenance: stale Model PTs, IPO/Lockup cache, and XBRL pre-warm."""
    testing = os.environ.get("CREDENZA_TESTING") == "1"
    book_syms = _load_active_book_symbols(conn)

    # 1. Stale Model PTs (custom Target Lock PTs protected)
    pt_targets = _select_stale_pt_targets(
        conn,
        book_syms,
        max_universe_pts=max_universe_pts,
        stale_days=stale_days,
    )
    pts_refreshed = 0
    pts_failed = 0
    if pt_targets:
        try:
            res = refresh_valuations_batch(pt_targets, force_refresh=True)
            pts_refreshed = int(res.get("refreshed") or 0)
            pts_failed = int(res.get("failed") or 0)
        except Exception as exc:
            logger.warning("Alpha maintenance PT refresh error: %s", exc)
            pts_failed = len(pt_targets)

    # 2. Warm IPO & Lockup cache
    ipo_lockups = 0
    try:
        ipo_data = get_ipo_radar_data(conn, force_refresh=force_ipo)
        ipo_lockups = int((ipo_data.get("summary") or {}).get("upcoming_lockups_count") or 0)
    except Exception as exc:
        logger.warning("Alpha maintenance IPO cache warm error: %s", exc)

    # 3. Pre-warm SEC EDGAR XBRL cache for Portfolio & Pre-Buy
    xbrl_warmed = 0
    if book_syms:
        xbrl_warmed = _prewarm_xbrl_cache(
            conn,
            book_syms,
            max_symbols=40,
            pause_sec=0.0 if testing else 0.2,
        )

    # 4. Prune YouTube commentary older than 90 days
    yt_pruned = 0
    try:
        yt_pruned = prune_old_youtube_analyses(conn, max_age_days=90)
    except Exception as exc:
        logger.warning("Alpha maintenance YouTube prune error: %s", exc)

    parts = [f"{pts_refreshed} Model PT(s)"]
    if pts_failed:
        parts.append(f"{pts_failed} PT fail(s)")
    parts.append(f"{ipo_lockups} lockups")
    parts.append(f"{xbrl_warmed} XBRL warmed")
    if yt_pruned > 0:
        parts.append(f"{yt_pruned} old video(s) pruned")
    summary = " · ".join(parts)

    return {
        "pts_targeted": len(pt_targets),
        "pts_refreshed": pts_refreshed,
        "pts_failed": pts_failed,
        "ipo_lockups": ipo_lockups,
        "xbrl_warmed": xbrl_warmed,
        "yt_pruned": yt_pruned,
        "summary": summary,
    }
