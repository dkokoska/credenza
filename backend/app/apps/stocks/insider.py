from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import requests
import yfinance as yf

SEC_HEADERS = {
    "User-Agent": "StockScavenger/1.0 (research@stockscavenger.local)",
    "Accept-Encoding": "gzip, deflate",
}

SEC_FORM4_ATOM_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&CIK=&type=4&company=&dateb=&owner=only&start=0&count=100&output=atom"
)

# Insider feed is intentionally on-demand with persistent SQLite caching (forced via ?force_refresh=true).
INSIDER_FEED_CACHE_KEY = "insider_form4_feed"
_INSIDER_LOCK = threading.Lock()
_INSIDER_CACHE: Dict[str, Any] = {"ts": None, "data": None}

_HREF_RE = re.compile(r'href=["\']([^"\']+\.xml)["\']', re.IGNORECASE)
_ACCESSION_RE = re.compile(r"/(\d{10}-\d{2}-\d{6})-index\.htm", re.IGNORECASE)


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[1] if "}" in tag else tag


def _find_text(root: ET.Element, *path_tags: str) -> str:
    cur: Optional[ET.Element] = root
    for t in path_tags:
        if cur is None:
            return ""
        nxt = None
        for child in cur:
            if _local_tag(child.tag) == t:
                nxt = child
                break
        cur = nxt
    return (cur.text or "").strip() if cur is not None and cur.text else ""


def _to_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    try:
        val = float(str(raw).replace(",", "").strip())
        if val != val:  # NaN
            return None
        return val
    except (ValueError, TypeError):
        return None


def _map_transaction_code(code: str) -> str:
    c = (code or "").strip().upper()
    if c == "P":
        return "Buy"
    if c == "S":
        return "Sell"
    if c in ("A", "M", "F", "C"):
        return "Option / Award"
    return "Other"


def _classify_yahoo_action(text: str) -> Tuple[str, str]:
    low = (text or "").lower()
    if any(k in low for k in ("sale", "sell", "sold", "disposition")):
        return "Sell", "S"
    if any(k in low for k in ("purchase", "buy", "bought", "acquisition")):
        return "Buy", "P"
    if any(k in low for k in ("option", "award", "grant", "exercise", "gift", "conversion")):
        return "Option / Award", "M"
    return "Other", ""


def _parse_atom_entries(atom_xml: str) -> List[Dict[str, str]]:
    if not atom_xml or not atom_xml.strip():
        return []
    try:
        root = ET.fromstring(atom_xml)
    except ET.ParseError:
        return []

    entries: List[Dict[str, str]] = []
    seen_acc: set[str] = set()
    for elem in root.iter():
        if _local_tag(elem.tag) != "entry":
            continue
        title = ""
        link = ""
        updated = ""
        entry_id = ""
        for child in elem:
            t = _local_tag(child.tag)
            text = (child.text or "").strip()
            if t == "title" and not title:
                title = text
            elif t == "link" and not link:
                href = (child.attrib.get("href") or "").strip()
                if href:
                    link = href
            elif t == "updated" and not updated:
                updated = text
            elif t == "id" and not entry_id:
                entry_id = text

        if not link:
            continue

        acc_match = _ACCESSION_RE.search(link)
        acc = acc_match.group(1) if acc_match else (entry_id or link)
        if acc in seen_acc:
            continue
        seen_acc.add(acc)
        entries.append({"title": title, "index_url": link, "filed_at": updated})
    return entries


def _parse_form4_xml(
    xml_text: str,
    filing_url: str,
    filed_at: Optional[str],
) -> List[Dict[str, Any]]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    symbol = _find_text(root, "issuer", "issuerTradingSymbol").upper()
    if not symbol or symbol in ("NONE", "N/A", "NA"):
        return []
    company_name = _find_text(root, "issuer", "issuerName") or symbol

    owner_name = ""
    owner_title = ""
    for child in root:
        if _local_tag(child.tag) == "reportingOwner":
            if not owner_name:
                owner_name = _find_text(child, "reportingOwnerId", "rptOwnerName")
            rel_title = _find_text(child, "reportingOwnerRelationship", "officerTitle")
            is_dir = _find_text(child, "reportingOwnerRelationship", "isDirector").lower() in ("1", "true")
            is_ten = _find_text(child, "reportingOwnerRelationship", "isTenPercentOwner").lower() in ("1", "true")
            if rel_title:
                owner_title = rel_title
            elif is_dir:
                owner_title = "Director"
            elif is_ten:
                owner_title = "10% Owner"
            if owner_name and owner_title:
                break

    insider_name = owner_name or "Reporting Insider"

    txs: List[Dict[str, Any]] = []
    for elem in root.iter():
        if _local_tag(elem.tag) != "nonDerivativeTransaction":
            continue
        tx_date = _find_text(elem, "transactionDate", "value")
        tx_code = _find_text(elem, "transactionCoding", "transactionCode").upper()
        shares = _to_float(_find_text(elem, "transactionAmounts", "transactionShares", "value"))
        price = _to_float(_find_text(elem, "transactionAmounts", "transactionPricePerShare", "value"))
        shares_after = _to_float(_find_text(elem, "postTransactionAmounts", "sharesOwnedFollowingTransaction", "value"))

        action = _map_transaction_code(tx_code)
        value = round(shares * price, 2) if (shares is not None and price is not None) else None

        txs.append({
            "symbol": symbol,
            "company_name": company_name,
            "insider_name": insider_name,
            "insider_title": owner_title,
            "action": action,
            "transaction_code": tx_code,
            "transaction_date": tx_date or (filed_at[:10] if filed_at else None),
            "filed_at": filed_at or None,
            "shares": shares,
            "price": price,
            "value": value,
            "shares_after": shares_after,
            "filing_url": filing_url,
            "in_watchlist": False,
            "is_owned": False,
            "source": "SEC EDGAR",
        })
    return txs


def _fetch_single_form4(entry: Dict[str, str]) -> List[Dict[str, Any]]:
    index_url = entry["index_url"]
    if index_url.startswith("/"):
        index_url = urljoin("https://www.sec.gov", index_url)
    try:
        idx_resp = requests.get(index_url, headers=SEC_HEADERS, timeout=8)
        if idx_resp.status_code != 200:
            return []
        xml_links = _HREF_RE.findall(idx_resp.text)
        raw_xml_rel = None
        for href in xml_links:
            low = href.lower()
            if "xsl" in low:
                continue
            raw_xml_rel = href
            break
        if not raw_xml_rel:
            return []
        xml_url = urljoin(index_url, raw_xml_rel)
        xml_resp = requests.get(xml_url, headers=SEC_HEADERS, timeout=8)
        if xml_resp.status_code != 200:
            return []
        return _parse_form4_xml(xml_resp.text, index_url, entry.get("filed_at"))
    except Exception:
        return []
    finally:
        time.sleep(0.12)


def _load_tracked_sets(conn: sqlite3.Connection) -> Tuple[set[str], set[str]]:
    wl_rows = conn.execute(
        "SELECT symbol FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1"
    ).fetchall()
    wl_syms = {str(r["symbol"]).upper() for r in wl_rows}

    own_rows = conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    own_syms = {str(r["symbol"]).upper() for r in own_rows}
    return wl_syms, own_syms


def _apply_tracking_tags(
    transactions: List[Dict[str, Any]],
    wl_syms: set[str],
    own_syms: set[str],
) -> None:
    for tx in transactions:
        sym = str(tx.get("symbol") or "").upper()
        tx["in_watchlist"] = sym in wl_syms
        tx["is_owned"] = sym in own_syms


def invalidate_insider_cache() -> None:
    with _INSIDER_LOCK:
        _INSIDER_CACHE["ts"] = None
        _INSIDER_CACHE["data"] = None


def _load_persisted_feed(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (INSIDER_FEED_CACHE_KEY,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return None
        parsed = json.loads(row["payload_json"])
        if isinstance(parsed, dict) and isinstance(parsed.get("transactions"), list):
            return parsed
    except Exception:
        pass
    return None


def _save_persisted_feed(conn: sqlite3.Connection, payload: Dict[str, Any]) -> None:
    try:
        conn.execute(
            """
            INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, 'sec_edgar', ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                created_at = excluded.created_at
            """,
            (
                INSIDER_FEED_CACHE_KEY,
                json.dumps(payload),
                payload.get("updated_at") or datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
    except Exception:
        pass


def get_insider_feed(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    wl_syms, own_syms = _load_tracked_sets(conn)

    if not force_refresh:
        with _INSIDER_LOCK:
            cached_raw = _INSIDER_CACHE["data"]
        if cached_raw is None:
            cached_raw = _load_persisted_feed(conn)
            if cached_raw is not None:
                with _INSIDER_LOCK:
                    _INSIDER_CACHE["data"] = cached_raw
                    _INSIDER_CACHE["ts"] = now

        if cached_raw is not None:
            cached = dict(cached_raw)
            txs = [dict(t) for t in cached.get("transactions", [])]
            _apply_tracking_tags(txs, wl_syms, own_syms)
            cached["transactions"] = txs
            cached["watchlist_matches"] = sum(1 for t in txs if t["in_watchlist"])
            cached["portfolio_matches"] = sum(1 for t in txs if t["is_owned"])
            return cached

        return {
            "transactions": [],
            "total_filings": 0,
            "buy_count": 0,
            "sell_count": 0,
            "buy_value": 0.0,
            "sell_value": 0.0,
            "watchlist_matches": 0,
            "portfolio_matches": 0,
            "updated_at": "",
        }

    entries: List[Dict[str, str]] = []
    try:
        resp = requests.get(SEC_FORM4_ATOM_URL, headers=SEC_HEADERS, timeout=10)
        if resp.status_code == 200:
            entries = _parse_atom_entries(resp.text)[:35]
    except Exception:
        entries = []

    transactions: List[Dict[str, Any]] = []
    if entries:
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(_fetch_single_form4, e) for e in entries]
            for fut in as_completed(futures):
                try:
                    transactions.extend(fut.result())
                except Exception:
                    pass

    transactions.sort(
        key=lambda t: (t.get("filed_at") or "", t.get("transaction_date") or ""),
        reverse=True,
    )
    _apply_tracking_tags(transactions, wl_syms, own_syms)

    buy_txs = [t for t in transactions if t["action"] == "Buy"]
    sell_txs = [t for t in transactions if t["action"] == "Sell"]

    payload = {
        "transactions": transactions,
        "total_filings": len(entries),
        "buy_count": len(buy_txs),
        "sell_count": len(sell_txs),
        "buy_value": round(sum(t.get("value") or 0.0 for t in buy_txs), 2),
        "sell_value": round(sum(t.get("value") or 0.0 for t in sell_txs), 2),
        "watchlist_matches": sum(1 for t in transactions if t["in_watchlist"]),
        "portfolio_matches": sum(1 for t in transactions if t["is_owned"]),
        "updated_at": now.isoformat(),
    }
    with _INSIDER_LOCK:
        _INSIDER_CACHE["ts"] = now
        _INSIDER_CACHE["data"] = payload
    _save_persisted_feed(conn, payload)
    return payload


def get_insider_for_stock(conn: sqlite3.Connection, symbol: str) -> List[Dict[str, Any]]:
    sym = symbol.strip().upper()
    if not sym:
        return []

    wl_syms, own_syms = _load_tracked_sets(conn)
    row = conn.execute("SELECT name, yahoo_symbol FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    company_name = (row["name"] if row and row["name"] else sym)
    yahoo_sym = (row["yahoo_symbol"] if row and row["yahoo_symbol"] else sym)

    results: List[Dict[str, Any]] = []
    try:
        df = yf.Ticker(yahoo_sym).insider_transactions
        if df is not None and not df.empty:
            for _, rec in df.iterrows():
                insider_name = str(rec.get("Insider") or "Reporting Insider").strip()
                insider_title = str(rec.get("Position") or "").strip()
                raw_text = str(rec.get("Text") or rec.get("Transaction") or "").strip()
                action, tx_code = _classify_yahoo_action(raw_text)

                raw_date = rec.get("Start Date")
                tx_date: Optional[str] = None
                if raw_date is not None and str(raw_date) != "NaT":
                    tx_date = str(raw_date)[:10]

                shares = _to_float(rec.get("Shares"))
                value = _to_float(rec.get("Value"))
                price = round(value / shares, 2) if (value and shares and shares > 0) else None
                url = str(rec.get("URL") or "").strip() or None

                results.append({
                    "symbol": sym,
                    "company_name": company_name,
                    "insider_name": insider_name,
                    "insider_title": insider_title,
                    "action": action,
                    "transaction_code": tx_code,
                    "transaction_date": tx_date,
                    "filed_at": None,
                    "shares": shares,
                    "price": price,
                    "value": value,
                    "shares_after": None,
                    "filing_url": url,
                    "in_watchlist": sym in wl_syms,
                    "is_owned": sym in own_syms,
                    "source": "Yahoo Finance",
                })
    except Exception:
        pass

    # Fallback / supplement from SEC EDGAR ticker Form 4 query if Yahoo Finance returns empty
    if not results:
        try:
            url = (
                "https://www.sec.gov/cgi-bin/browse-edgar"
                f"?action=getcompany&CIK={sym}&type=4&dateb=&owner=only&count=15&output=atom"
            )
            resp = requests.get(url, headers=SEC_HEADERS, timeout=10)
            if resp.status_code == 200:
                entries = _parse_atom_entries(resp.text)[:15]
                if entries:
                    with ThreadPoolExecutor(max_workers=3) as executor:
                        futures = [executor.submit(_fetch_single_form4, e) for e in entries]
                        for fut in as_completed(futures):
                            try:
                                results.extend(fut.result())
                            except Exception:
                                pass
                    results = [r for r in results if r.get("symbol", "").upper() == sym]
                    results.sort(
                        key=lambda t: (t.get("filed_at") or "", t.get("transaction_date") or ""),
                        reverse=True,
                    )
                    _apply_tracking_tags(results, wl_syms, own_syms)
        except Exception:
            pass

    return results
