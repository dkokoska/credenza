import csv
import io
import math
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple


def _pf():
    mod = sys.modules.get("app.apps.stocks.portfolio")
    if mod is None:
        from . import portfolio as mod  # type: ignore[no-redef]
    return mod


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
            _pf().upsert_holding(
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
        "summary": _pf().get_portfolio_summary(conn),
    }
