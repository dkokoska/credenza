from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import html
import json
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Tuple
import xml.etree.ElementTree as ET

import requests

# (publisher, category, url)
NEWS_FEEDS: List[Tuple[str, str, str]] = [
    ("WSJ", "Markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("WSJ", "Business", "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness"),
    ("WSJ", "Tech", "https://feeds.content.dowjones.io/public/rss/RSSWSJD"),
    ("WSJ", "World", "https://feeds.content.dowjones.io/public/rss/RSSWorldNews"),
    ("Seeking Alpha", "Catalysts", "https://seekingalpha.com/market_currents.xml"),
    ("CNBC", "Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"),
    ("CNBC", "Economy", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("CNBC", "Tech", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=19854910"),
    ("CNBC", "Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=15839069"),
    ("MarketWatch", "Markets", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("MarketWatch", "Catalysts", "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines"),
    ("FT", "Markets", "https://www.ft.com/markets?format=rss"),
    ("FT", "Business", "https://www.ft.com/companies?format=rss"),
    ("FT", "World", "https://www.ft.com/world?format=rss"),
    ("Fed", "Economy", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("SEC EDGAR", "Filings", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=&type=10-Q&company=&dateb=&owner=include&start=0&count=40&output=atom"),
    ("SEC EDGAR", "Filings", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=&type=8-K&company=&dateb=&owner=include&start=0&count=40&output=atom"),
    ("SEC EDGAR", "Filings", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&CIK=&type=4&company=&dateb=&owner=only&start=0&count=40&output=atom"),
]

WSJ_FEEDS: List[Tuple[str, str]] = [
    (cat, url) for pub, cat, url in NEWS_FEEDS if pub == "WSJ"
]

CACHE_TTL_SECONDS = 600
_NEWS_CACHE: Dict[str, Any] = {"ts": None, "data": None}

# Watchlist symbols that are also everyday English words or short acronyms;
# only match these via explicit ticker syntax ($NOW, (ALL)) or company name.
COMMON_WORD_TICKERS = {
    "ALL", "ARE", "AVY", "BALL", "BEN", "BIO", "BRO", "CAR", "CAT", "COO",
    "COR", "COST", "CPB", "DAY", "DE", "DOV", "DOW", "DTE", "EAT", "EMR",
    "ESS", "FAST", "FE", "FITB", "FIX", "FOXA", "FOX", "GE", "GEN", "GIS",
    "GL", "GM", "HAS", "HD", "HES", "HIG", "HUB", "HUM", "ICE", "IDXX",
    "IFF", "INT", "INTU", "IRM", "IT", "KEY", "KMB", "LOW", "LUV", "MA",
    "MAS", "MET", "MMM", "MO", "MOH", "MS", "MSI", "NEE", "NET", "NI",
    "NOW", "NWS", "NWSA", "O", "ODFL", "ON", "ONE", "OR", "OUT", "PAY",
    "PEG", "POOL", "POST", "PPG", "PPL", "PRU", "PTC", "REAL", "REG",
    "RF", "ROK", "ROL", "ROP", "SAFE", "SEE", "SO", "SOL", "STE", "TAP",
    "TECH", "TEL", "TER", "TIME", "TPR", "TRV", "TXT", "UDR", "UHS",
    "UNIT", "URI", "USB", "V", "VTR", "WAT", "WBD", "WELL", "WEC", "WM",
    "WORK", "WST", "WY", "ZION",
}

SHORT_BRAND_NAMES = {"meta", "ford", "nike", "visa", "uber", "dell", "sony", "ebay", "etsy", "zoom", "lyft"}

_CORP_SUFFIX_RE = re.compile(
    r"(?:,?\s+(?:inc\.?|incorporated|corp\.?|corporation|company|co\.?|ltd\.?|limited|plc|holdings?|group|class\s+[a-c]|& co\.?|s\.a\.?|n\.v\.?))+$",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _strip_html(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    cleaned = html.unescape(_HTML_TAG_RE.sub(" ", raw))
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned or None


def _parse_pubdate(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        return dt.isoformat()
    except Exception:
        return None


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def parse_feed_xml(xml_text: str, publisher: str, category: str) -> List[Dict[str, Any]]:
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    articles: List[Dict[str, Any]] = []
    for elem in root.iter():
        tag_name = _local_tag(elem.tag)
        if tag_name not in ("item", "entry"):
            continue

        title_raw: Optional[str] = None
        link_url: str = ""
        fallback_href: str = ""
        summary_raw: Optional[str] = None
        pubdate_raw: Optional[str] = None

        for child in elem:
            t = _local_tag(child.tag)
            text = (child.text or "").strip()

            if t == "title" and not title_raw and text:
                title_raw = text
            elif t == "link":
                href = (child.attrib.get("href") or "").strip()
                rel = (child.attrib.get("rel") or "").strip().lower()
                if href:
                    if not fallback_href:
                        fallback_href = href
                    if rel in ("", "alternate") and not link_url:
                        link_url = href
                elif text and not link_url:
                    link_url = text
            elif t in ("description", "summary", "content") and not summary_raw and text:
                summary_raw = text
            elif t in ("pubDate", "published", "updated") and not pubdate_raw and text:
                pubdate_raw = text

        title = _strip_html(title_raw)
        link = link_url or fallback_href
        if not title or not link:
            continue

        articles.append({
            "title": title,
            "link": link,
            "summary": _strip_html(summary_raw),
            "published_at": _parse_pubdate(pubdate_raw),
            "category": category,
            "publisher": publisher,
            "tickers": [],
        })
    return articles


def parse_wsj_rss(xml_text: str, category: str) -> List[Dict[str, Any]]:
    return parse_feed_xml(xml_text, "WSJ", category)


def _clean_company_name(name: Optional[str], symbol: str) -> Optional[str]:
    if not name:
        return None
    clean = name.strip()
    if clean.upper() == symbol.upper():
        return None
    for _ in range(3):
        stripped = _CORP_SUFFIX_RE.sub("", clean).strip(" ,.-")
        if stripped == clean or not stripped:
            break
        clean = stripped
    if len(clean) >= 5:
        return clean
    if clean.lower() in SHORT_BRAND_NAMES:
        return clean
    return None


def _compile_stock_matcher(symbol: str, name: Optional[str]) -> re.Pattern[str]:
    sym = symbol.strip().upper()
    esc_sym = re.escape(sym)
    parts = [
        rf"(?:\${esc_sym}\b|\({esc_sym}\)|\[{esc_sym}\])",
    ]
    if len(sym) >= 3 and sym not in COMMON_WORD_TICKERS and "-" not in sym:
        parts.append(rf"\b{esc_sym}\b")

    brand = _clean_company_name(name, sym)
    if brand:
        esc_brand = re.escape(brand)
        if len(brand) <= 4:
            parts.append(rf"\b{re.escape(brand.capitalize())}\b")
        else:
            parts.append(rf"(?i:\b{esc_brand}\b)")

    return re.compile("|".join(parts))


def tag_articles_with_watchlist(
    articles: List[Dict[str, Any]],
    watchlist_rows: Iterable[Tuple[str, Optional[str]]],
    max_tickers: int = 5,
) -> List[Dict[str, Any]]:
    matchers: List[Tuple[str, re.Pattern[str]]] = []
    for sym, name in watchlist_rows:
        s = (sym or "").strip().upper()
        if not s:
            continue
        matchers.append((s, _compile_stock_matcher(s, name)))

    for art in articles:
        haystack = f"{art.get('title') or ''} {art.get('summary') or ''}"
        matched: List[str] = []
        for sym, pattern in matchers:
            if pattern.search(haystack):
                matched.append(sym)
                if len(matched) >= max_tickers:
                    break
        art["tickers"] = sorted(matched)
    return articles


def _fetch_single_feed(publisher: str, category: str, url: str) -> List[Dict[str, Any]]:
    ua = (
        "StockPicker/1.0 (local-equity-research; contact@localhost)"
        if "sec.gov" in url
        else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
    )
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": ua},
            timeout=10,
        )
        if resp.status_code != 200 or not resp.text:
            return []
        return parse_feed_xml(resp.text, publisher, category)
    except Exception:
        return []


def _load_watchlist_pairs(conn: Optional[sqlite3.Connection]) -> List[Tuple[str, Optional[str]]]:
    owns_conn = False
    if conn is None:
        from ...core.database import get_connection
        conn = get_connection()
        owns_conn = True
    try:
        rows = conn.execute(
            "SELECT symbol, name FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1"
        ).fetchall()
        return [(r["symbol"], r["name"]) for r in rows]
    except Exception:
        return []
    finally:
        if owns_conn:
            conn.close()


def get_wsj_news(
    conn: Optional[sqlite3.Connection] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if (
        not force_refresh
        and _NEWS_CACHE["data"] is not None
        and _NEWS_CACHE["ts"] is not None
        and (now - _NEWS_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
    ):
        return _NEWS_CACHE["data"]

    raw_articles: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(_fetch_single_feed, pub, cat, url)
            for pub, cat, url in NEWS_FEEDS
        ]
        for fut in as_completed(futures):
            try:
                raw_articles.extend(fut.result())
            except Exception:
                pass

    seen_links: set[str] = set()
    seen_titles: set[str] = set()
    unique_articles: List[Dict[str, Any]] = []
    for art in raw_articles:
        link_key = art["link"].split("?", 1)[0].strip().lower()
        title_key = art["title"].strip().lower()
        if link_key in seen_links or title_key in seen_titles:
            continue
        seen_links.add(link_key)
        seen_titles.add(title_key)
        unique_articles.append(art)

    unique_articles.sort(
        key=lambda a: a.get("published_at") or "",
        reverse=True,
    )

    watchlist_pairs = _load_watchlist_pairs(conn)
    if watchlist_pairs:
        tag_articles_with_watchlist(unique_articles, watchlist_pairs)

    categories = list(dict.fromkeys(cat for _, cat, _ in NEWS_FEEDS))
    sources = list(dict.fromkeys(pub for pub, _, _ in NEWS_FEEDS))

    payload = {
        "articles": unique_articles,
        "categories": categories,
        "sources": sources,
        "updated_at": now.isoformat(),
    }
    if unique_articles:
        _NEWS_CACHE["ts"] = now
        _NEWS_CACHE["data"] = payload
    return payload


def get_wsj_news_for_stock(
    symbol: str,
    name: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    sym = symbol.strip().upper()
    if not sym:
        return []
    feed = get_wsj_news(conn=conn, force_refresh=False)
    pattern = _compile_stock_matcher(sym, name)
    results: List[Dict[str, Any]] = []
    for art in feed.get("articles", []):
        tickers = art.get("tickers") or []
        haystack = f"{art.get('title') or ''} {art.get('summary') or ''}"
        if sym in tickers or pattern.search(haystack):
            results.append({
                "title": art["title"],
                "publisher": art.get("publisher") or "WSJ",
                "link": art["link"],
                "published_at": art.get("published_at"),
                "summary": art.get("summary"),
            })
            if len(results) >= limit:
                break
    return results


def get_recent_form4_symbols(conn: Optional[sqlite3.Connection] = None) -> set[str]:
    """Return ticker symbols mentioned in cached SEC EDGAR Form 4 filings without blocking on network."""
    syms: set[str] = set()
    cached = _NEWS_CACHE.get("data")
    if cached:
        for art in cached.get("articles", []):
            if art.get("publisher") != "SEC EDGAR":
                continue
            title_upper = (art.get("title") or "").strip().upper()
            if title_upper.startswith(("4 ", "4-", "4/")):
                for s in art.get("tickers") or []:
                    syms.add(str(s).upper())
    if syms:
        return syms

    # Fallback to persisted insider Form 4 snapshot when RSS cache hasn't been warmed yet
    owns_conn = False
    try:
        if conn is None:
            from ...core.database import get_connection
            conn = get_connection()
            owns_conn = True
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = 'insider_form4_feed'"
        ).fetchone()
        if row and row["payload_json"]:
            parsed = json.loads(row["payload_json"])
            for tx in parsed.get("transactions", []):
                sym = str(tx.get("symbol") or "").strip().upper()
                if sym:
                    syms.add(sym)
    except Exception:
        pass
    finally:
        if owns_conn and conn is not None:
            conn.close()
    return syms
