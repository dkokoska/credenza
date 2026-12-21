from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Tuple

from .db import get_alpha_connection as get_connection
from .durability import backfill_baseline_price_targets
from .market_data import refresh_single_stock

UNIVERSE_PACKS: List[Dict[str, Any]] = [
    {
        "id": "global_adrs",
        "label": "Global ADRs",
        "description": "24 dominant non-US leaders (TSM, ASML, ARM, NVO, SAP, MELI, SHOP, SPOT, NU, etc.)",
        "is_etf": False,
        "items": [
            ("TSM", "Taiwan Semiconductor Manufacturing", "Technology", "Semiconductors"),
            ("ASML", "ASML Holding", "Technology", "Semiconductor Equipment"),
            ("ARM", "Arm Holdings", "Technology", "Semiconductors"),
            ("NVO", "Novo Nordisk", "Health Care", "Pharmaceuticals"),
            ("SAP", "SAP SE", "Technology", "Application Software"),
            ("MELI", "MercadoLibre", "Consumer Discretionary", "Broadline Retail"),
            ("SHOP", "Shopify", "Technology", "Internet Services & Infrastructure"),
            ("SPOT", "Spotify Technology", "Communication Services", "Movies & Entertainment"),
            ("NU", "Nu Holdings", "Financials", "Consumer Finance"),
            ("SE", "Sea Limited", "Communication Services", "Interactive Home Entertainment"),
            ("PDD", "PDD Holdings", "Consumer Discretionary", "Broadline Retail"),
            ("BABA", "Alibaba Group", "Consumer Discretionary", "Broadline Retail"),
            ("SONY", "Sony Group", "Consumer Discretionary", "Consumer Electronics"),
            ("RACE", "Ferrari", "Consumer Discretionary", "Automobile Manufacturers"),
            ("AZN", "AstraZeneca", "Health Care", "Pharmaceuticals"),
            ("CP", "Canadian Pacific Kansas City", "Industrials", "Rail Transportation"),
            ("CNI", "Canadian National Railway", "Industrials", "Rail Transportation"),
            ("RY", "Royal Bank of Canada", "Financials", "Diversified Banks"),
            ("TD", "Toronto-Dominion Bank", "Financials", "Diversified Banks"),
            ("SNY", "Sanofi", "Health Care", "Pharmaceuticals"),
            ("UL", "Unilever", "Consumer Staples", "Personal Care Products"),
            ("BTI", "British American Tobacco", "Consumer Staples", "Tobacco"),
            ("TM", "Toyota Motor", "Consumer Discretionary", "Automobile Manufacturers"),
            ("BP", "BP p.l.c.", "Energy", "Integrated Oil & Gas"),
        ],
    },
    {
        "id": "hard_assets",
        "label": "Hard Assets & Metals",
        "description": "20 gold/silver royalties, copper miners, uranium nuclear fuel, and industrial metals",
        "is_etf": False,
        "items": [
            ("WPM", "Wheaton Precious Metals", "Materials", "Gold"),
            ("FNV", "Franco-Nevada", "Materials", "Gold"),
            ("RGLD", "Royal Gold", "Materials", "Gold"),
            ("AEM", "Agnico Eagle Mines", "Materials", "Gold"),
            ("AGI", "Alamos Gold", "Materials", "Gold"),
            ("KGC", "Kinross Gold", "Materials", "Gold"),
            ("PAAS", "Pan American Silver", "Materials", "Silver"),
            ("SCCO", "Southern Copper", "Materials", "Copper"),
            ("HBM", "Hudbay Minerals", "Materials", "Copper"),
            ("CCJ", "Cameco", "Energy", "Coal & Consumable Fuels"),
            ("NXE", "NexGen Energy", "Energy", "Coal & Consumable Fuels"),
            ("DNN", "Denison Mines", "Energy", "Coal & Consumable Fuels"),
            ("UEC", "Uranium Energy Corp.", "Energy", "Coal & Consumable Fuels"),
            ("BHP", "BHP Group", "Materials", "Diversified Metals & Mining"),
            ("RIO", "Rio Tinto", "Materials", "Diversified Metals & Mining"),
            ("VALE", "Vale S.A.", "Materials", "Steel"),
            ("TECK", "Teck Resources", "Materials", "Diversified Metals & Mining"),
            ("MP", "MP Materials", "Materials", "Diversified Metals & Mining"),
            ("CLF", "Cleveland-Cliffs", "Materials", "Steel"),
            ("AA", "Alcoa", "Materials", "Aluminum"),
        ],
    },
    {
        "id": "etfs",
        "label": "Core & Sector ETFs",
        "description": "25 index, dividend, SPDR sector, semiconductor, biotech, gold, and treasury ETFs",
        "is_etf": True,
        "items": [
            ("SPY", "SPDR S&P 500 ETF Trust", "ETF", "Broad Market ETF"),
            ("QQQ", "Invesco QQQ Trust", "ETF", "Large Growth ETF"),
            ("IWM", "iShares Russell 2000 ETF", "ETF", "Small Cap ETF"),
            ("VTI", "Vanguard Total Stock Market ETF", "ETF", "Broad Market ETF"),
            ("VXUS", "Vanguard Total International Stock ETF", "ETF", "International Equity ETF"),
            ("SCHD", "Schwab U.S. Dividend Equity ETF", "ETF", "Dividend ETF"),
            ("XLK", "Technology Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLF", "Financial Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLV", "Health Care Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLI", "Industrial Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLE", "Energy Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLP", "Consumer Staples Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLY", "Consumer Discretionary Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLU", "Utilities Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLB", "Materials Select Sector SPDR", "ETF", "Sector ETF"),
            ("XLRE", "Real Estate Select Sector SPDR", "ETF", "Sector ETF"),
            ("SMH", "VanEck Semiconductor ETF", "ETF", "Thematic ETF"),
            ("IGV", "iShares Expanded Tech-Software Sector ETF", "ETF", "Thematic ETF"),
            ("IBB", "iShares Biotechnology ETF", "ETF", "Thematic ETF"),
            ("XBI", "SPDR S&P Biotech ETF", "ETF", "Thematic ETF"),
            ("GLD", "SPDR Gold Shares", "ETF", "Commodity ETF"),
            ("SLV", "iShares Silver Trust", "ETF", "Commodity ETF"),
            ("TLT", "iShares 20+ Year Treasury Bond ETF", "ETF", "Fixed Income ETF"),
            ("HYG", "iShares iBoxx High Yield Corporate Bond ETF", "ETF", "Fixed Income ETF"),
            ("ARKK", "ARK Innovation ETF", "ETF", "Thematic ETF"),
        ],
    },
]

_PACK_BY_ID: Dict[str, Dict[str, Any]] = {p["id"]: p for p in UNIVERSE_PACKS}


def list_universe_packs(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    sp_row = conn.execute(
        """
        SELECT COUNT(*) AS seeded_count,
               SUM(CASE WHEN price IS NOT NULL AND data_source NOT IN ('sp500_seed', 'pack_seed') THEN 1 ELSE 0 END) AS hydrated_count
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1
          AND COALESCE(NULLIF(universe_pack, ''), 'sp500') = 'sp500'
        """
    ).fetchone()
    sp_seeded = int(sp_row["seeded_count"] or 0) if sp_row else 0
    sp_hydrated = int(sp_row["hydrated_count"] or 0) if sp_row else 0

    packs: List[Dict[str, Any]] = [
        {
            "id": "sp500",
            "label": "S&P 500",
            "description": "Core S&P 500 large-cap US benchmark constituents.",
            "total_symbols": max(sp_seeded, 500),
            "seeded_count": sp_seeded,
            "hydrated_count": sp_hydrated,
            "is_etf": False,
        }
    ]

    for pack in UNIVERSE_PACKS:
        syms = [item[0] for item in pack["items"]]
        row = conn.execute(
            """
            SELECT COUNT(*) AS seeded_count,
                   SUM(CASE WHEN price IS NOT NULL AND data_source != 'pack_seed' THEN 1 ELSE 0 END) AS hydrated_count
            FROM stocks
            WHERE is_benchmark = 0 AND in_watchlist = 1
              AND universe_pack = ?
            """,
            (pack["id"],),
        ).fetchone()
        packs.append(
            {
                "id": pack["id"],
                "label": pack["label"],
                "description": pack["description"],
                "total_symbols": len(syms),
                "seeded_count": int(row["seeded_count"] or 0) if row else 0,
                "hydrated_count": int(row["hydrated_count"] or 0) if row else 0,
                "is_etf": bool(pack["is_etf"]),
            }
        )
    return packs


def seed_universe_pack(
    conn: sqlite3.Connection,
    pack_id: str,
    fetch_live: bool = True,
) -> Dict[str, Any]:
    pid = (pack_id or "").strip().lower()
    pack = _PACK_BY_ID.get(pid)
    if not pack:
        raise ValueError(f"Unknown universe pack: {pack_id}")

    now = datetime.now(timezone.utc).isoformat()
    added = 0
    to_refresh: List[str] = []

    for sym, name, sector, industry in pack["items"]:
        existing = conn.execute(
            "SELECT symbol, name, sector, industry, price, data_source, universe_pack FROM stocks WHERE symbol = ?",
            (sym,),
        ).fetchone()
        if existing:
            new_name = existing["name"] if (existing["name"] and existing["name"] != sym) else name
            new_sector = existing["sector"] or sector
            new_industry = existing["industry"] or industry
            new_pack = existing["universe_pack"] if existing["universe_pack"] else pid
            conn.execute(
                """
                UPDATE stocks
                SET name = ?,
                    sector = ?,
                    industry = ?,
                    in_watchlist = 1,
                    universe_pack = ?
                WHERE symbol = ? AND is_benchmark = 0
                """,
                (new_name, new_sector, new_industry, new_pack, sym),
            )
            if existing["price"] is None or existing["data_source"] in ("pack_seed", "sp500_seed"):
                to_refresh.append(sym)
        else:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, sector, industry,
                    is_benchmark, in_watchlist, notes, data_source, universe_pack, last_updated
                ) VALUES (?, ?, ?, ?, ?, 0, 1, '', 'pack_seed', ?, ?)
                """,
                (sym, sym, name, sector, industry, pid, now),
            )
            added += 1
            to_refresh.append(sym)

    conn.commit()

    ok_count = 0
    fail_count = 0
    if fetch_live and to_refresh:
        def _refresh_one(s: str) -> bool:
            c = get_connection()
            try:
                ok, _ = refresh_single_stock(c, s)
                return bool(ok)
            except Exception:
                return False
            finally:
                c.close()

        with ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(_refresh_one, sym) for sym in to_refresh]
            for fut in as_completed(futs):
                try:
                    if fut.result():
                        ok_count += 1
                    else:
                        fail_count += 1
                except Exception:
                    fail_count += 1

        try:
            backfill_baseline_price_targets(conn)
        except Exception:
            pass

    return {
        "pack_id": pid,
        "label": pack["label"],
        "added": added,
        "refreshed": ok_count,
        "failed": fail_count,
        "total_symbols": len(pack["items"]),
        "packs": list_universe_packs(conn),
    }
