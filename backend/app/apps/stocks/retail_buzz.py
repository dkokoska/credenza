"""ApeWisdom Reddit Retail Crowding / Hype Velocity service (zero auth).

Single lightweight JSON call returns the top 100 tickers discussed across
r/wallstreetbets, r/stocks, and r/investing. Best used strictly as an
orthogonal contrarian crowding / squeeze-watch signal without altering
Alpha's 4-pillar Composite Score.

Endpoint (zero auth, verified live HTTP 200):
  GET https://apewisdom.io/api/v1.0/filter/all-stocks/page/1
"""

from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

import requests

APEWISDOM_URL = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/1"
APEWISDOM_HEADERS = {
    "User-Agent": "Credenza/1.0",
    "Accept": "application/json",
}
CACHE_KEY = "apewisdom_retail_buzz"
CACHE_TTL_SECONDS = 30 * 60  # 30 minutes
MODEL_TAG = "apewisdom"


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _to_int(val: Any) -> int:
    try:
        return int(val or 0)
    except Exception:
        return 0


def normalize_apewisdom_results(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize ApeWisdom JSON results with HTML unescaping and 24h velocity ratios."""
    items: List[Dict[str, Any]] = []
    for row in results or []:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get("ticker") or "").strip().upper()
        if not ticker:
            continue
        rank = _to_int(row.get("rank"))
        name = html.unescape(str(row.get("name") or ticker)).strip()
        mentions = max(0, _to_int(row.get("mentions")))
        upvotes = max(0, _to_int(row.get("upvotes")))
        rank_24h = max(0, _to_int(row.get("rank_24h_ago")))
        mentions_24h = max(0, _to_int(row.get("mentions_24h_ago")))

        mention_ratio = round(mentions / mentions_24h, 2) if mentions_24h > 0 else None
        mention_delta_pct = round(((mentions - mentions_24h) / mentions_24h) * 100.0, 1) if mentions_24h > 0 else None
        rank_change = (rank_24h - rank) if (rank_24h > 0 and rank > 0) else 0

        if mentions >= 25 and ((mention_ratio is not None and mention_ratio >= 2.0) or (0 < rank <= 15 and mentions >= 60)):
            crowding_level = "Surging Buzz"
            tone = "warning"
        elif 0 < rank <= 30 and mentions >= 15:
            crowding_level = "High Buzz"
            tone = "info"
        else:
            crowding_level = "Active Buzz"
            tone = "neutral"

        items.append(
            {
                "rank": rank,
                "ticker": ticker,
                "name": name,
                "mentions": mentions,
                "upvotes": upvotes,
                "rank_24h_ago": rank_24h or None,
                "mentions_24h_ago": mentions_24h,
                "mention_ratio_24h": mention_ratio,
                "mention_delta_pct": mention_delta_pct,
                "rank_change": rank_change,
                "crowding_level": crowding_level,
                "tone": tone,
                "in_watchlist": False,
                "in_portfolio": False,
            }
        )
    items.sort(key=lambda x: (x["rank"] if x["rank"] > 0 else 9999, -x["mentions"]))
    return items


def fetch_apewisdom_top() -> List[Dict[str, Any]]:
    """Fetch top 100 Reddit-discussed stocks from ApeWisdom."""
    resp = requests.get(APEWISDOM_URL, headers=APEWISDOM_HEADERS, timeout=10)
    resp.encoding = "utf-8"
    if resp.status_code != 200:
        raise RuntimeError(f"ApeWisdom returned HTTP {resp.status_code}")
    data = resp.json()
    raw = data.get("results") if isinstance(data, dict) else []
    if not isinstance(raw, list):
        return []
    return normalize_apewisdom_results(raw)


def _read_cache(conn: sqlite3.Connection) -> Optional[tuple[Dict[str, Any], Optional[datetime]]]:
    try:
        row = conn.execute(
            "SELECT payload_json, created_at FROM ai_cache WHERE cache_key = ?",
            (CACHE_KEY,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return None
        data = json.loads(row["payload_json"])
        if not isinstance(data, dict):
            return None
        return data, _parse_iso_utc(row["created_at"])
    except Exception:
        return None


def _save_cache(conn: sqlite3.Connection, payload: Dict[str, Any]) -> None:
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (CACHE_KEY, json.dumps(payload), MODEL_TAG, now_iso),
        )
        conn.commit()
    except Exception:
        pass


def _enrich_membership(conn: sqlite3.Connection, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    wl: set[str] = set()
    held: set[str] = set()
    try:
        wl = {
            str(r["symbol"]).upper()
            for r in conn.execute("SELECT symbol FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1").fetchall()
        }
    except Exception:
        pass
    try:
        held = {
            str(r["symbol"]).upper()
            for r in conn.execute("SELECT symbol FROM portfolio_holdings WHERE shares > 0").fetchall()
        }
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for item in items:
        d = dict(item)
        tk = str(d.get("ticker") or "").upper()
        d["in_watchlist"] = tk in wl
        d["in_portfolio"] = tk in held
        out.append(d)
    return out


def _load_or_fetch_buzz(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Any]:
    cached_entry = _read_cache(conn)
    now = datetime.now(timezone.utc)
    if cached_entry and not force_refresh:
        data, created_at = cached_entry
        if created_at is not None and (now - created_at).total_seconds() < CACHE_TTL_SECONDS:
            return {**data, "cached": True}

    if os.environ.get("CREDENZA_TESTING") == "1" and getattr(fetch_apewisdom_top, "__module__", "") == __name__:
        return {
            "available": False,
            "status": "skipped_testing",
            "source": "ApeWisdom (Reddit)",
            "fetched_at": now.isoformat(),
            "cached": False,
            "items": [],
            "error": None,
        }

    try:
        items = fetch_apewisdom_top()
        payload = {
            "available": len(items) > 0,
            "status": "ok" if items else "empty",
            "source": "ApeWisdom (Reddit)",
            "fetched_at": now.isoformat(),
            "cached": False,
            "items": items,
            "error": None,
        }
        _save_cache(conn, payload)
        return payload
    except Exception as exc:
        err = str(exc)
        if cached_entry:
            return {
                **cached_entry[0],
                "cached": True,
                "error": f"Refresh failed (showing cached data): {err}",
            }
        return {
            "available": False,
            "status": "error",
            "source": "ApeWisdom (Reddit)",
            "fetched_at": now.isoformat(),
            "cached": False,
            "items": [],
            "error": err,
        }


def get_retail_buzz_feed(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
    limit: int = 25,
) -> Dict[str, Any]:
    raw = _load_or_fetch_buzz(conn, force_refresh=force_refresh)
    all_items = raw.get("items") or []
    enriched = _enrich_membership(conn, all_items[: max(1, min(100, int(limit)))])
    return {
        "available": bool(raw.get("available")),
        "status": str(raw.get("status") or "empty"),
        "source": str(raw.get("source") or "ApeWisdom (Reddit)"),
        "fetched_at": raw.get("fetched_at"),
        "cached": bool(raw.get("cached")),
        "total_ranked": len(all_items),
        "items": enriched,
        "error": raw.get("error"),
    }


def _symbol_buzz_response(sym: str, raw: Dict[str, Any], conn: sqlite3.Connection) -> Dict[str, Any]:
    items = raw.get("items") or []
    match = next((x for x in items if str(x.get("ticker") or "").upper() == sym), None)
    if match:
        enriched = _enrich_membership(conn, [match])[0]
        ratio = enriched.get("mention_ratio_24h")
        ratio_txt = f" ({ratio:.1f}x vs 24h ago)" if ratio is not None else ""
        summary = (
            f"Ranked #{enriched['rank']} on Reddit via ApeWisdom with {enriched['mentions']} mentions"
            f"{ratio_txt} — {enriched['crowding_level']} (contrarian crowding context)."
        )
        return {
            "symbol": sym,
            "available": bool(raw.get("available")),
            "trending": True,
            "cached": bool(raw.get("cached")),
            "fetched_at": raw.get("fetched_at"),
            "item": enriched,
            "summary": summary,
        }
    return {
        "symbol": sym,
        "available": bool(raw.get("available")),
        "trending": False,
        "cached": bool(raw.get("cached")),
        "fetched_at": raw.get("fetched_at"),
        "item": None,
        "summary": "",
    }


def get_retail_buzz_for_symbol(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    raw = _load_or_fetch_buzz(conn, force_refresh=force_refresh)
    return _symbol_buzz_response(sym, raw, conn)


def get_cached_retail_buzz_for_symbol(conn: sqlite3.Connection, symbol: str) -> Optional[Dict[str, Any]]:
    """Pure SQLite read of cached retail buzz for one ticker (zero network)."""
    sym = symbol.strip().upper()
    entry = _read_cache(conn)
    if not entry:
        return None
    data, _ = entry
    return _symbol_buzz_response(sym, {**data, "cached": True}, conn)
