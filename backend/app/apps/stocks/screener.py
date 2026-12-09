from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from typing import Any, Dict, List

from .schema import get_settings
from .market_data import fetch_yahoo_ticker_data
from .models import ScreenerFilters
from .scoring import score_stock

UNIVERSE_PRESETS: Dict[str, Dict[str, Any]] = {
    "watchlist": {
        "label": "My Watchlist",
        "description": "Screen and filter stocks currently in your personal watchlist.",
        "symbols": [],
    },
    "nasdaq100": {
        "label": "Nasdaq 100 Leaders",
        "description": "Top liquid Nasdaq 100 growth, semiconductor, cloud, and consumer tech leaders.",
        "symbols": [
            "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOG", "AVGO", "TSLA", "COST", "NFLX",
            "AMD", "ADBE", "CRM", "QCOM", "CSCO", "PEP", "INTU", "AMAT", "TXN", "ISRG",
            "BKNG", "AMGN", "HON", "LRCX", "PANW", "SNPS", "CDNS", "KLAC", "MELI", "CRWD",
            "MRVL", "FTNT", "WDAY", "NXPI", "ORLY", "REGN", "VRTX", "ASML", "ABNB", "PLTR",
            "SNOW", "DDOG", "ZS", "TEAM", "PYPL",
        ],
    },
    "sp500_leaders": {
        "label": "S&P 500 Leaders",
        "description": "Diversified blue-chip S&P 500 leaders across Tech, Healthcare, Financials, Consumer & Energy.",
        "symbols": [
            "AAPL", "MSFT", "NVDA", "AMZN", "GOOG", "META", "BRK-B", "LLY", "AVGO", "JPM",
            "V", "MA", "UNH", "XOM", "COST", "WMT", "HD", "PG", "JNJ", "ABBV",
            "CRM", "BAC", "ORCL", "CVX", "MRK", "KO", "PEP", "NFLX", "AMD", "TMO",
            "ACN", "LIN", "MCD", "DIS", "CSCO", "ABT", "WFC", "GE", "CAT", "IBM",
            "GS", "AXP", "MS", "RTX", "LOW", "SPGI", "BLK", "ISRG", "UBER", "NOW",
            "PFE", "TGT", "NEE", "UNP", "DE",
        ],
    },
}

CACHE_TTL_MINUTES = 30


def lookup_ticker(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    settings = get_settings(conn)

    # Check if already in DB first
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row:
        existing = dict(row)
        yahoo_sym = existing.get("yahoo_symbol") or sym
        fetched = fetch_yahoo_ticker_data(yahoo_sym)
        if fetched.get("ok"):
            merged = dict(existing)
            merged.update(fetched.get("fields", {}))
        else:
            merged = existing
        scored = score_stock(merged, settings)
        merged.update({
            "composite_score": scored["composite_score"],
            "valuation_score": scored["valuation_score"],
            "growth_score": scored["growth_score"],
            "health_score": scored["health_score"],
            "technical_score": scored["technical_score"],
            "signal_tier": scored["signal_tier"],
            "score_breakdown": scored["score_breakdown"],
            "top_reasons": scored["top_reasons"],
        })
        return merged

    fetched = fetch_yahoo_ticker_data(sym)
    if not fetched.get("ok"):
        return {}

    stock_data: Dict[str, Any] = {
        "symbol": sym,
        "yahoo_symbol": sym,
        "is_benchmark": 0,
        "in_watchlist": 0,
        "notes": "",
        "data_source": "yahoo_live",
        "last_updated": datetime.now(timezone.utc).isoformat(),
        **fetched.get("fields", {}),
    }
    if not stock_data.get("name"):
        stock_data["name"] = sym
    scored = score_stock(stock_data, settings)
    stock_data.update({
        "composite_score": scored["composite_score"],
        "valuation_score": scored["valuation_score"],
        "growth_score": scored["growth_score"],
        "health_score": scored["health_score"],
        "technical_score": scored["technical_score"],
        "signal_tier": scored["signal_tier"],
        "score_breakdown": scored["score_breakdown"],
        "top_reasons": scored["top_reasons"],
    })
    return stock_data


def _load_or_fetch_universe(
    conn: sqlite3.Connection,
    universe: str,
    force_refresh: bool = False,
) -> List[Dict[str, Any]]:
    settings = get_settings(conn)
    if universe == "watchlist":
        rows = conn.execute(
            "SELECT * FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1"
        ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            scored = score_stock(d, settings)
            d.update({
                "composite_score": scored["composite_score"],
                "valuation_score": scored["valuation_score"],
                "growth_score": scored["growth_score"],
                "health_score": scored["health_score"],
                "technical_score": scored["technical_score"],
                "signal_tier": scored["signal_tier"],
                "score_breakdown": scored["score_breakdown"],
                "top_reasons": scored["top_reasons"],
            })
            results.append(d)
        return results

    preset = UNIVERSE_PRESETS.get(universe, UNIVERSE_PRESETS["nasdaq100"])
    symbols: List[str] = preset["symbols"]
    watchlist_syms = {
        r["symbol"]
        for r in conn.execute("SELECT symbol FROM stocks WHERE in_watchlist = 1").fetchall()
    }

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=CACHE_TTL_MINUTES)

    placeholders = ",".join("?" for _ in symbols)
    cached_rows = conn.execute(
        f"SELECT symbol, data_json, updated_at FROM screener_cache WHERE symbol IN ({placeholders})",
        symbols,
    ).fetchall()
    cached_map: Dict[str, Dict[str, Any]] = {}
    for cr in cached_rows:
        if force_refresh:
            continue
        try:
            dt = datetime.fromisoformat(cr["updated_at"])
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt > cutoff:
                cached_map[cr["symbol"]] = json.loads(cr["data_json"])
        except Exception:
            continue

    to_fetch = [s for s in symbols if s not in cached_map]
    if to_fetch:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(fetch_yahoo_ticker_data, s): s for s in to_fetch}
            for fut in as_completed(futs):
                sym = futs[fut]
                try:
                    fetched = fut.result()
                    if fetched.get("ok"):
                        fields = fetched.get("fields", {})
                        item = {
                            "symbol": sym,
                            "yahoo_symbol": sym,
                            "is_benchmark": 0,
                            "data_source": "yahoo_live",
                            "last_updated": now.isoformat(),
                            **fields,
                        }
                        if not item.get("name"):
                            item["name"] = sym
                        cached_map[sym] = item
                        conn.execute(
                            """
                            INSERT INTO screener_cache (symbol, universe, data_json, updated_at)
                            VALUES (?, ?, ?, ?)
                            ON CONFLICT(symbol) DO UPDATE SET
                                universe = excluded.universe,
                                data_json = excluded.data_json,
                                updated_at = excluded.updated_at
                            """,
                            (sym, universe, json.dumps(item), now.isoformat()),
                        )
                except Exception:
                    continue
        conn.commit()

    results = []
    for sym in symbols:
        item = cached_map.get(sym)
        if not item:
            continue
        rec = dict(item)
        rec["in_watchlist"] = 1 if sym in watchlist_syms else 0
        scored = score_stock(rec, settings)
        rec.update({
            "composite_score": scored["composite_score"],
            "valuation_score": scored["valuation_score"],
            "growth_score": scored["growth_score"],
            "health_score": scored["health_score"],
            "technical_score": scored["technical_score"],
            "signal_tier": scored["signal_tier"],
            "score_breakdown": scored["score_breakdown"],
            "top_reasons": scored["top_reasons"],
        })
        results.append(rec)

    return results


def scan_universe(conn: sqlite3.Connection, filters: ScreenerFilters) -> List[Dict[str, Any]]:
    items = _load_or_fetch_universe(conn, filters.universe, force_refresh=filters.force_refresh)
    filtered: List[Dict[str, Any]] = []

    for s in items:
        if filters.min_score is not None and (s.get("composite_score") or 0) < filters.min_score:
            continue
        if filters.signal_tier and filters.signal_tier != "ALL" and s.get("signal_tier") != filters.signal_tier:
            continue
        if filters.max_pe is not None:
            pe = s.get("pe_fwd")
            if pe is None or pe <= 0 or pe > filters.max_pe:
                continue
        if filters.max_peg is not None:
            peg = s.get("peg_fwd")
            if peg is None or peg <= 0 or peg > filters.max_peg:
                continue
        if filters.min_eps_growth is not None:
            eg = s.get("eps_growth_fwd")
            if eg is None or (eg * 100) < filters.min_eps_growth:
                continue
        if filters.max_rsi is not None:
            rsi = s.get("rsi_14")
            if rsi is None or rsi > filters.max_rsi:
                continue
        if filters.min_pullback_pct is not None:
            p = s.get("price")
            h = s.get("week52_high")
            if not p or not h or h <= 0:
                continue
            pullback = ((h - p) / h) * 100
            if pullback < filters.min_pullback_pct:
                continue
        if filters.min_yield is not None:
            y = s.get("yield_fwd") or s.get("yield_ttm") or 0.0
            if (y * 100) < filters.min_yield:
                continue
        filtered.append(s)

    filtered.sort(key=lambda x: x.get("composite_score") or 0.0, reverse=True)
    return filtered
