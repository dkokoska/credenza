"""IPO & Lockup Expiration Radar.

Fetches public StockAnalysis IPO HTML tables (lockups, recent IPOs, upcoming calendar,
S-1 filings) with browser-style headers, UTF-8 decoding, URL validation, and a 6-hour
SQLite cache (``alpha_ipo_cache``). Falls back to SEC EDGAR EFTS ``S-1,F-1`` search
JSON for filings when needed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import requests

from ...core.url_safety import validate_outbound_url
from .insider import SEC_HEADERS

logger = logging.getLogger(__name__)

_CACHE_KEY = "ipo_radar_v1"
_CACHE_TTL_SECONDS = 6 * 3600

_SA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_NUMBER_RE = re.compile(r"^\$?\s*([+-]?[0-9][0-9,]*(?:\.[0-9]+)?)\s*([KMBTkmbt]?)$")
_MULT_MAP = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}


def ensure_ipo_cache_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alpha_ipo_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _parse_abbrev_number(text: str) -> Optional[float]:
    s = (text or "").strip().replace("$", "").replace(",", "")
    if not s or s in ("-", "—", "N/A"):
        return None
    m = _NUMBER_RE.match(s)
    if not m:
        return None
    num = float(m.group(1))
    mult = _MULT_MAP.get(m.group(2).upper(), 1.0)
    return num * mult


def _parse_pct(text: str) -> Optional[float]:
    s = (text or "").strip().replace("%", "").replace(",", "").replace("+", "")
    if not s or s in ("-", "—", "N/A"):
        return None
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def _parse_price(text: str) -> Optional[float]:
    s = (text or "").strip().replace("$", "").replace(",", "")
    if not s or s in ("-", "—", "N/A"):
        return None
    try:
        return round(float(s), 2)
    except ValueError:
        return None


def _parse_display_date(text: str) -> Optional[datetime]:
    s = re.sub(r"\s+", " ", (text or "").strip())
    if not s or s in ("-", "—", "N/A", "TBD"):
        return None
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _safe_sec_href(href: str) -> Optional[str]:
    h = (href or "").strip()
    if not h:
        return None
    try:
        parsed = urlparse(h)
        host = (parsed.hostname or "").lower()
        if parsed.scheme in ("http", "https") and (host == "sec.gov" or host.endswith(".sec.gov")):
            return h
    except Exception:
        return None
    return None


def _clean_text(node: Any) -> str:
    if node is None:
        return ""
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def _table_headers_and_rows(table: Any) -> Tuple[List[str], List[Any]]:
    headers: List[str] = []
    thead = table.find("thead")
    if thead:
        headers = [_clean_text(th).lower() for th in thead.find_all(["th", "td"])]
    tbody = table.find("tbody")
    trs = tbody.find_all("tr") if tbody else table.find_all("tr")
    if not headers and trs:
        first_ths = trs[0].find_all("th")
        if first_ths:
            headers = [_clean_text(th).lower() for th in first_ths]
            trs = trs[1:]
    return headers, trs


def _col_idx(headers: List[str], *candidates: str) -> Optional[int]:
    for cand in candidates:
        c = cand.lower()
        for i, h in enumerate(headers):
            if c == h or c in h:
                return i
    return None


def _bucket_from_heading(heading_text: str) -> str:
    h = (heading_text or "").strip().lower()
    if "after next week" in h:
        return "after_next_week"
    if "this week" in h:
        return "this_week"
    if "next week" in h:
        return "next_week"
    if "conditional" in h:
        return "conditional"
    if "expired" in h or "past" in h or "recent" in h:
        return "expired"
    return "upcoming"


def parse_lockups_html(html: str, today_utc: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Parse StockAnalysis ``/ipos/lockups/`` HTML tables into normalized lockup dicts."""
    if not html:
        return []
    now = today_utc or datetime.now(timezone.utc)
    today_date = now.date()
    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []

    for table in soup.find_all("table"):
        heading_tag = table.find_previous(["h2", "h3", "h4"])
        heading_text = _clean_text(heading_tag)
        bucket = _bucket_from_heading(heading_text)
        headers, trs = _table_headers_and_rows(table)
        if not headers or not trs:
            continue

        i_sym = _col_idx(headers, "symbol", "ticker")
        i_name = _col_idx(headers, "company name", "company", "name")
        i_date = _col_idx(headers, "lockup date", "date")
        i_days = _col_idx(headers, "days left", "days")
        i_shares = _col_idx(headers, "shares unlocking", "shares")
        i_val = _col_idx(headers, "unlock value", "value")
        i_trig = _col_idx(headers, "lockup trigger", "trigger")
        i_file = _col_idx(headers, "filing", "sec")

        if i_sym is None:
            continue

        for tr in trs:
            tds = tr.find_all("td")
            if not tds or len(tds) <= i_sym:
                continue
            sym = _clean_text(tds[i_sym]).upper()
            if not sym or sym in ("-", "SYMBOL"):
                continue

            company_name = _clean_text(tds[i_name]) if (i_name is not None and i_name < len(tds)) else sym
            lockup_date_s = _clean_text(tds[i_date]) if (i_date is not None and i_date < len(tds)) else ""
            if lockup_date_s in ("-", "—"):
                lockup_date_s = ""
            parsed_dt = _parse_display_date(lockup_date_s)
            lockup_date_iso = parsed_dt.date().isoformat() if parsed_dt else None

            days_left: Optional[int] = None
            if i_days is not None and i_days < len(tds):
                ds = _clean_text(tds[i_days]).replace(",", "")
                try:
                    days_left = int(ds)
                except ValueError:
                    days_left = None
            if days_left is None and parsed_dt is not None:
                days_left = (parsed_dt.date() - today_date).days

            shares_s = _clean_text(tds[i_shares]) if (i_shares is not None and i_shares < len(tds)) else ""
            val_s = _clean_text(tds[i_val]) if (i_val is not None and i_val < len(tds)) else ""
            trig_s = _clean_text(tds[i_trig]) if (i_trig is not None and i_trig < len(tds)) else ""

            filing_url: Optional[str] = None
            if i_file is not None and i_file < len(tds):
                a = tds[i_file].find("a", href=True)
                if a:
                    filing_url = _safe_sec_href(str(a["href"]))

            items.append({
                "symbol": sym,
                "company_name": company_name,
                "bucket": bucket,
                "lockup_date": lockup_date_s or None,
                "lockup_date_iso": lockup_date_iso,
                "days_left": days_left,
                "shares_unlocking": shares_s if shares_s not in ("-", "") else None,
                "shares_num": _parse_abbrev_number(shares_s),
                "unlock_value": val_s if val_s not in ("-", "") else None,
                "unlock_value_usd": _parse_abbrev_number(val_s),
                "lockup_trigger": trig_s if trig_s not in ("-", "") else None,
                "filing_url": filing_url,
            })

    return items


def parse_recent_ipos_html(html: str) -> List[Dict[str, Any]]:
    """Parse StockAnalysis ``/ipos/{year}/`` HTML table into recent IPO records."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []
    table = soup.find("table")
    if not table:
        return []
    headers, trs = _table_headers_and_rows(table)
    i_date = _col_idx(headers, "ipo date", "date")
    i_sym = _col_idx(headers, "symbol", "ticker")
    i_name = _col_idx(headers, "company name", "company", "name")
    i_ipo_p = _col_idx(headers, "ipo price", "offer price")
    i_cur = _col_idx(headers, "current", "price")
    i_ret = _col_idx(headers, "return", "change")
    if i_sym is None:
        return []

    for tr in trs:
        tds = tr.find_all("td")
        if not tds or len(tds) <= i_sym:
            continue
        sym = _clean_text(tds[i_sym]).upper()
        if not sym or sym in ("-", "SYMBOL"):
            continue
        date_s = _clean_text(tds[i_date]) if (i_date is not None and i_date < len(tds)) else ""
        parsed_dt = _parse_display_date(date_s)
        items.append({
            "ipo_date": date_s or None,
            "ipo_date_iso": parsed_dt.date().isoformat() if parsed_dt else None,
            "symbol": sym,
            "company_name": _clean_text(tds[i_name]) if (i_name is not None and i_name < len(tds)) else sym,
            "ipo_price": _parse_price(_clean_text(tds[i_ipo_p])) if (i_ipo_p is not None and i_ipo_p < len(tds)) else None,
            "current_price": _parse_price(_clean_text(tds[i_cur])) if (i_cur is not None and i_cur < len(tds)) else None,
            "return_pct": _parse_pct(_clean_text(tds[i_ret])) if (i_ret is not None and i_ret < len(tds)) else None,
        })
    return items


def parse_upcoming_html(html: str) -> List[Dict[str, Any]]:
    """Parse StockAnalysis ``/ipos/calendar/`` HTML table if upcoming IPOs are listed."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    items: List[Dict[str, Any]] = []
    for table in soup.find_all("table"):
        headers, trs = _table_headers_and_rows(table)
        i_date = _col_idx(headers, "ipo date", "date")
        i_sym = _col_idx(headers, "symbol", "ticker")
        i_name = _col_idx(headers, "company name", "company", "name")
        i_range = _col_idx(headers, "price range", "range")
        i_shares = _col_idx(headers, "shares", "offered")
        i_exch = _col_idx(headers, "exchange")
        if i_sym is None:
            continue
        for tr in trs:
            tds = tr.find_all("td")
            if not tds or len(tds) <= i_sym:
                continue
            sym = _clean_text(tds[i_sym]).upper()
            if not sym or sym in ("-", "SYMBOL"):
                continue
            date_s = _clean_text(tds[i_date]) if (i_date is not None and i_date < len(tds)) else ""
            items.append({
                "ipo_date": date_s or "TBD",
                "symbol": sym,
                "company_name": _clean_text(tds[i_name]) if (i_name is not None and i_name < len(tds)) else sym,
                "price_range": _clean_text(tds[i_range]) if (i_range is not None and i_range < len(tds)) else None,
                "shares_offered": _clean_text(tds[i_shares]) if (i_shares is not None and i_shares < len(tds)) else None,
                "exchange": _clean_text(tds[i_exch]) if (i_exch is not None and i_exch < len(tds)) else None,
            })
    return items


def parse_filings_html(html: str) -> List[Dict[str, Any]]:
    """Parse StockAnalysis ``/ipos/filings/`` HTML table into S-1/F-1 filings."""
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table")
    if not table:
        return []
    headers, trs = _table_headers_and_rows(table)
    i_date = _col_idx(headers, "filing date", "date")
    i_sym = _col_idx(headers, "symbol", "ticker")
    i_name = _col_idx(headers, "company name", "company", "name")
    i_range = _col_idx(headers, "price range", "range")
    i_shares = _col_idx(headers, "shares offered", "shares")
    if i_name is None and i_sym is None:
        return []

    items: List[Dict[str, Any]] = []
    for tr in trs:
        tds = tr.find_all("td")
        if not tds:
            continue
        sym = _clean_text(tds[i_sym]).upper() if (i_sym is not None and i_sym < len(tds)) else ""
        company = _clean_text(tds[i_name]) if (i_name is not None and i_name < len(tds)) else sym
        if not company or company.lower() in ("company name", "company"):
            continue
        date_s = _clean_text(tds[i_date]) if (i_date is not None and i_date < len(tds)) else ""
        price_range = _clean_text(tds[i_range]) if (i_range is not None and i_range < len(tds)) else ""
        shares_s = _clean_text(tds[i_shares]) if (i_shares is not None and i_shares < len(tds)) else ""
        items.append({
            "filing_date": date_s or None,
            "symbol": sym if sym not in ("-", "") else "TBD",
            "company_name": company,
            "price_range": price_range if price_range not in ("-", "") else None,
            "shares_offered": shares_s if shares_s not in ("-", "") else None,
            "form": "S-1",
            "filing_url": None,
            "source": "stockanalysis",
        })
    return items


def parse_sec_efts_filings(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Parse SEC EDGAR EFTS ``search-index`` JSON response into filing records."""
    hits = ((payload or {}).get("hits") or {}).get("hits") or []
    items: List[Dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        src = hit.get("_source") or {}
        names = src.get("display_names") or []
        company = str(names[0]) if names else str(src.get("entity_name") or "Unknown")
        # Strip trailing "(CIK ...)" from SEC display name
        company = re.sub(r"\s*\(CIK\s*\d+\)\s*$", "", company).strip()
        form = str(src.get("form") or "S-1").strip()
        filing_date = str(src.get("file_date") or "").strip() or None
        ciks = src.get("ciks") or []
        adsh = str(src.get("adsh") or "").replace("-", "")
        filing_url = None
        if ciks and adsh:
            cik_num = str(ciks[0]).lstrip("0") or "0"
            filing_url = _safe_sec_href(
                f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{adsh}/"
            )
        items.append({
            "filing_date": filing_date,
            "symbol": "TBD",
            "company_name": company,
            "price_range": None,
            "shares_offered": None,
            "form": form,
            "filing_url": filing_url,
            "source": "sec_efts",
        })
    return items


def _fetch_html(url: str, timeout: int = 12) -> Optional[str]:
    safe_url = validate_outbound_url(
        url,
        allowed_hosts={"stockanalysis.com", "sec.gov"},
        allow_subdomains=True,
    )
    try:
        resp = requests.get(safe_url, headers=_SA_HEADERS, timeout=timeout)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            logger.debug("IPO Radar fetch %s -> HTTP %s", url, resp.status_code)
            return None
        return resp.text
    except Exception as exc:
        logger.debug("IPO Radar fetch error %s: %s", url, exc)
        return None


def _fetch_sec_efts_filings() -> List[Dict[str, Any]]:
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=90)
    url = validate_outbound_url(
        f"https://efts.sec.gov/LATEST/search-index?forms=S-1,F-1&dateRange=custom&startdt={start.isoformat()}&enddt={today.isoformat()}",
        allowed_hosts={"sec.gov"},
        allow_subdomains=True,
    )
    try:
        resp = requests.get(url, headers=SEC_HEADERS, timeout=12)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return []
        return parse_sec_efts_filings(resp.json())[:120]
    except Exception as exc:
        logger.debug("SEC EFTS S-1 fallback failed: %s", exc)
        return []


def _load_cache(conn: sqlite3.Connection, allow_stale: bool = False) -> Optional[Dict[str, Any]]:
    ensure_ipo_cache_table(conn)
    row = conn.execute(
        "SELECT payload_json, updated_at FROM alpha_ipo_cache WHERE cache_key = ?",
        (_CACHE_KEY,),
    ).fetchone()
    if not row:
        return None
    try:
        payload_s = str(row["payload_json"] if isinstance(row, sqlite3.Row) else row[0])
        updated_s = str(row["updated_at"] if isinstance(row, sqlite3.Row) else row[1])
        if not allow_stale:
            updated_dt = datetime.fromisoformat(updated_s.replace("Z", "+00:00"))
            if (datetime.now(timezone.utc) - updated_dt).total_seconds() >= _CACHE_TTL_SECONDS:
                return None
        return json.loads(payload_s)
    except Exception:
        return None


def _save_cache(conn: sqlite3.Connection, payload: Dict[str, Any]) -> None:
    ensure_ipo_cache_table(conn)
    conn.execute(
        """
        INSERT INTO alpha_ipo_cache (cache_key, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (_CACHE_KEY, json.dumps(payload), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()


def _load_user_symbol_sets(conn: sqlite3.Connection) -> Tuple[set[str], set[str]]:
    held: set[str] = set()
    staged: set[str] = set()
    try:
        for row in conn.execute("SELECT DISTINCT UPPER(symbol) FROM portfolio_holdings WHERE shares > 0").fetchall():
            if row[0]:
                held.add(str(row[0]))
    except Exception:
        pass
    try:
        for row in conn.execute("SELECT DISTINCT UPPER(symbol) FROM prebuy_items WHERE status != 'archived'").fetchall():
            if row[0]:
                staged.add(str(row[0]))
    except Exception:
        pass
    return held, staged


def _annotate_and_summarize(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    held, staged = _load_user_symbol_sets(conn)
    lockups = payload.get("lockups") or []
    recent = payload.get("recent_ipos") or []
    for item in lockups:
        sym = str(item.get("symbol") or "").upper()
        item["is_held"] = sym in held
        item["is_staged"] = sym in staged
    for item in recent:
        sym = str(item.get("symbol") or "").upper()
        item["is_held"] = sym in held
        item["is_staged"] = sym in staged

    upcoming_lockups = [
        x for x in lockups
        if x.get("bucket") in ("this_week", "next_week", "after_next_week")
        and (x.get("days_left") is None or x["days_left"] >= 0)
    ]
    next_7d = [x for x in upcoming_lockups if x.get("days_left") is not None and 0 <= x["days_left"] <= 7]
    total_unlock_val_7d = sum(float(x.get("unlock_value_usd") or 0.0) for x in next_7d)
    pullbacks = [x for x in recent if x.get("return_pct") is not None and x["return_pct"] < 0]
    winners = [x for x in recent if x.get("return_pct") is not None and x["return_pct"] > 0]

    out = dict(payload)
    out["lockups"] = lockups
    out["recent_ipos"] = recent
    out["summary"] = {
        "upcoming_lockups_count": len(upcoming_lockups),
        "lockups_7d_count": len(next_7d),
        "lockups_7d_value_usd": round(total_unlock_val_7d, 2),
        "recent_ipos_count": len(recent),
        "recent_pullbacks_count": len(pullbacks),
        "recent_winners_count": len(winners),
        "upcoming_ipos_count": len(payload.get("upcoming_ipos") or []),
        "filings_count": len(payload.get("filings") or []),
        "held_or_staged_lockups": sum(1 for x in upcoming_lockups if x.get("is_held") or x.get("is_staged")),
    }
    return out


def get_ipo_radar_data(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Any]:
    """Return cached or freshly fetched IPO & Lockup Radar dataset."""
    if not force_refresh:
        cached = _load_cache(conn, allow_stale=False)
        if cached is not None:
            return _annotate_and_summarize(conn, cached)

    if os.environ.get("CREDENZA_TESTING") == "1":
        stale = _load_cache(conn, allow_stale=True)
        if stale is not None:
            return _annotate_and_summarize(conn, stale)
        return _annotate_and_summarize(
            conn,
            {
                "year": datetime.now(timezone.utc).year,
                "lockups": [],
                "recent_ipos": [],
                "upcoming_ipos": [],
                "filings": [],
                "sources": {},
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    year = datetime.now(timezone.utc).year
    lockups_html = _fetch_html("https://stockanalysis.com/ipos/lockups/")
    recent_html = _fetch_html(f"https://stockanalysis.com/ipos/{year}/")
    upcoming_html = _fetch_html("https://stockanalysis.com/ipos/calendar/")
    filings_html = _fetch_html("https://stockanalysis.com/ipos/filings/")

    lockups = parse_lockups_html(lockups_html or "")
    recent_ipos = parse_recent_ipos_html(recent_html or "")
    if len(recent_ipos) < 15:
        prev_html = _fetch_html(f"https://stockanalysis.com/ipos/{year - 1}/")
        prev_recent = parse_recent_ipos_html(prev_html or "")
        if prev_recent:
            recent_ipos = recent_ipos + prev_recent[: max(0, 80 - len(recent_ipos))]

    upcoming_ipos = parse_upcoming_html(upcoming_html or "")
    filings = parse_filings_html(filings_html or "")
    filings_source = "stockanalysis"
    if not filings:
        filings = _fetch_sec_efts_filings()
        filings_source = "sec_efts" if filings else "none"

    if not lockups and not recent_ipos and not filings:
        # Preserve stale cache if upstream temporarily failed
        stale = _load_cache(conn, allow_stale=True)
        if stale is not None:
            return _annotate_and_summarize(conn, stale)

    payload: Dict[str, Any] = {
        "year": year,
        "lockups": lockups,
        "recent_ipos": recent_ipos,
        "upcoming_ipos": upcoming_ipos,
        "filings": filings,
        "sources": {
            "lockups": "stockanalysis" if lockups else "empty",
            "recent_ipos": "stockanalysis" if recent_ipos else "empty",
            "upcoming_ipos": "stockanalysis" if upcoming_ipos else "empty",
            "filings": filings_source,
        },
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    _save_cache(conn, payload)
    return _annotate_and_summarize(conn, payload)


def get_lockup_map(conn: sqlite3.Connection, force_refresh: bool = False) -> Dict[str, Dict[str, Any]]:
    """Return ``{SYMBOL: nearest_upcoming_lockup}`` for badge pills on Pre-Buy & Portfolio."""
    data = get_ipo_radar_data(conn, force_refresh=force_refresh)
    by_sym: Dict[str, Dict[str, Any]] = {}
    for item in data.get("lockups") or []:
        sym = str(item.get("symbol") or "").upper()
        days = item.get("days_left")
        if not sym or days is None or days < 0:
            continue
        prev = by_sym.get(sym)
        if prev is None or days < prev["days_left"]:
            by_sym[sym] = {
                "symbol": sym,
                "company_name": item.get("company_name"),
                "lockup_date": item.get("lockup_date"),
                "days_left": int(days),
                "shares_unlocking": item.get("shares_unlocking"),
                "unlock_value": item.get("unlock_value"),
                "lockup_trigger": item.get("lockup_trigger"),
                "filing_url": item.get("filing_url"),
                "bucket": item.get("bucket"),
            }
    return by_sym
