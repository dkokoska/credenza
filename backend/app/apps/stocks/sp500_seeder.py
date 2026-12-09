import csv
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, Dict, List

CSV_PATH = Path(__file__).resolve().parent / "sp500_constituents.csv"


def _normalize_symbol(raw_sym: str) -> str:
    return raw_sym.strip().upper().replace(".", "-")


def load_sp500_constituents(csv_path: Path | None = None) -> List[Dict[str, str]]:
    path = csv_path or CSV_PATH
    if not path.exists():
        return []
    items: List[Dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_sym = row.get("Symbol") or ""
            sym = _normalize_symbol(raw_sym)
            if not sym:
                continue
            items.append({
                "symbol": sym,
                "name": (row.get("Security") or sym).strip(),
                "sector": (row.get("GICS Sector") or "").strip(),
                "industry": (row.get("GICS Sub-Industry") or "").strip(),
            })
    return items


def seed_sp500_into_db(conn: sqlite3.Connection, csv_path: Path | None = None) -> Dict[str, Any]:
    constituents = load_sp500_constituents(csv_path)
    now = datetime.now(timezone.utc).isoformat()
    added = 0
    updated_meta = 0

    for item in constituents:
        sym = item["symbol"]
        existing = conn.execute(
            "SELECT symbol, name, sector, industry FROM stocks WHERE symbol = ?",
            (sym,),
        ).fetchone()

        if existing:
            new_name = existing["name"] if (existing["name"] and existing["name"] != sym) else item["name"]
            new_sector = existing["sector"] or item["sector"]
            new_industry = existing["industry"] or item["industry"]
            if (
                new_name != existing["name"]
                or new_sector != existing["sector"]
                or new_industry != existing["industry"]
            ):
                conn.execute(
                    """
                    UPDATE stocks SET
                        name = ?,
                        sector = ?,
                        industry = ?,
                        in_watchlist = 1
                    WHERE symbol = ? AND is_benchmark = 0
                    """,
                    (new_name, new_sector, new_industry, sym),
                )
                updated_meta += 1
            else:
                conn.execute(
                    "UPDATE stocks SET in_watchlist = 1 WHERE symbol = ? AND is_benchmark = 0",
                    (sym,),
                )
        else:
            conn.execute(
                """
                INSERT INTO stocks (
                    symbol, yahoo_symbol, name, sector, industry,
                    is_benchmark, in_watchlist, notes, data_source, last_updated
                ) VALUES (?, ?, ?, ?, ?, 0, 1, '', 'sp500_seed', ?)
                """,
                (sym, sym, item["name"], item["sector"], item["industry"], now),
            )
            added += 1

    conn.commit()
    total_watchlist = conn.execute(
        "SELECT COUNT(*) AS cnt FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1"
    ).fetchone()["cnt"]

    return {
        "added": added,
        "updated_metadata": updated_meta,
        "total_watchlist": total_watchlist,
    }
