from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import hashlib
import html
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import requests

_GREAT_READS_CACHE_KEY = "front_page_great_reads_cache"
_GREAT_READS_TTL_SEC = 4 * 3600  # 4 hours
_ET_TZ = ZoneInfo("America/New_York")

_RSS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, application/atom+xml, application/json, text/xml;q=0.9, */*;q=0.8",
}
_WIKI_HEADERS = {
    "User-Agent": "CredenzaChronicle/1.0 (local personal reader)",
    "Accept": "application/json",
}

_FREE_RSS_SOURCES: Tuple[Dict[str, Any], ...] = (
    {
        "source": "Quanta Magazine",
        "url": "https://api.quantamagazine.org/feed/",
        "kicker": "Science & Math",
        "default_minutes": 7,
    },
    {
        "source": "Atlas Obscura",
        "url": "https://www.atlasobscura.com/feeds/latest",
        "kicker": "Curiosities & Places",
        "default_minutes": 4,
    },
    {
        "source": "Aeon",
        "url": "https://aeon.co/feed.rss",
        "kicker": "Ideas & Philosophy",
        "default_minutes": 9,
    },
    {
        "source": "Smithsonian",
        "url": "https://www.smithsonianmag.com/rss/latest_articles/",
        "kicker": "History & Culture",
        "default_minutes": 5,
    },
    {
        "source": "Public Domain Review",
        "url": "https://publicdomainreview.org/rss.xml",
        "kicker": "Archives & Art",
        "default_minutes": 8,
    },
    {
        "source": "Ars Technica",
        "url": "https://feeds.arstechnica.com/arstechnica/features",
        "kicker": "Deep Tech",
        "default_minutes": 7,
    },
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_IMG_SRC_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.IGNORECASE)
_READ_MORE_RE = re.compile(
    r"(?:\s*(?:The post\s+.*?\s+appeared first on.*|Read more(?:\.{3}|…)?|Continue reading(?:\.{3}|…)?|\[(?:\.{3}|…)\]|\s+-\s+by\s+[A-Z][\w .'-]{1,40}))\s*$",
    re.IGNORECASE,
)


def _safe_http_url(raw: Optional[str]) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    try:
        parsed = urlparse(val)
    except Exception:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return val


def _clean_text(raw: Optional[str]) -> str:
    if not raw:
        return ""
    no_tags = _HTML_TAG_RE.sub(" ", raw)
    unescaped = html.unescape(no_tags)
    return " ".join(unescaped.split()).strip()


def _clean_deck(raw: Optional[str], max_len: int = 240) -> str:
    txt = _clean_text(raw)
    if not txt:
        return ""
    txt = _READ_MORE_RE.sub("", txt).strip()
    if len(txt) <= max_len:
        return txt
    cut = txt[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{cut}…"


def _article_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _find_child_text(el: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in el:
        if _local_tag(child.tag) in wanted:
            val = "".join(child.itertext()).strip()
            if val:
                return val
    return ""


def _extract_link(el: ET.Element) -> str:
    for child in el:
        if _local_tag(child.tag) == "link":
            href = _safe_http_url(child.attrib.get("href"))
            if href and child.attrib.get("rel", "alternate") in {"", "alternate"}:
                return href
            txt = _safe_http_url("".join(child.itertext()))
            if txt:
                return txt
    return ""


def _extract_image_url(el: ET.Element, *html_blobs: str) -> str:
    for node in el.iter():
        tag = _local_tag(node.tag)
        if tag in {"content", "thumbnail", "enclosure"}:
            candidate = _safe_http_url(node.attrib.get("url"))
            if not candidate:
                continue
            mime = str(node.attrib.get("type") or "").lower()
            medium = str(node.attrib.get("medium") or "").lower()
            low = candidate.lower()
            if (
                mime.startswith("image/")
                or medium == "image"
                or any(tok in low for tok in (".jpg", ".jpeg", ".png", ".webp", ".avif", "img", "image", "wp-content", "cloudfront", "wikimedia"))
            ):
                return candidate
    for blob in html_blobs:
        if not blob:
            continue
        for m in _IMG_SRC_RE.finditer(blob):
            candidate = _safe_http_url(html.unescape(m.group(1)))
            if candidate and not candidate.lower().endswith(".svg") and "pixel" not in candidate.lower():
                return candidate
    return ""


def _estimate_read_minutes(encoded_html: str, default_minutes: int) -> int:
    if encoded_html:
        plain = _clean_text(encoded_html)
        words = len(plain.split())
        if words >= 250:
            return max(3, min(18, round(words / 220)))
    return default_minutes


def _fetch_rss_source(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    resp = requests.get(cfg["url"], headers=_RSS_HEADERS, timeout=8)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    root = ET.fromstring(resp.text.encode("utf-8"))

    raw_items = root.findall(".//item")
    if not raw_items:
        raw_items = [el for el in root.iter() if _local_tag(el.tag) == "entry"]

    candidates: List[Dict[str, Any]] = []
    for item in raw_items[:12]:
        title = _clean_text(_find_child_text(item, "title"))
        url = _extract_link(item)
        if not title or not url:
            continue
        desc_raw = _find_child_text(item, "description", "summary")
        encoded_raw = _find_child_text(item, "encoded", "content")
        deck = _clean_deck(desc_raw or encoded_raw)
        author = _clean_text(_find_child_text(item, "creator", "author"))
        published_at = _clean_text(_find_child_text(item, "pubDate", "published", "updated"))
        image_url = _extract_image_url(item, desc_raw, encoded_raw)
        read_minutes = _estimate_read_minutes(encoded_raw, int(cfg["default_minutes"]))
        candidates.append(
            {
                "id": _article_id(url),
                "title": title,
                "deck": deck,
                "url": url,
                "source": cfg["source"],
                "kicker": cfg["kicker"],
                "author": author,
                "published_at": published_at,
                "image_url": image_url,
                "read_minutes": read_minutes,
            }
        )

    candidates.sort(key=lambda a: (1 if a["image_url"] else 0, 1 if a["deck"] else 0), reverse=True)
    return candidates[:2]


def _fetch_wikipedia_featured(now_et: datetime) -> List[Dict[str, Any]]:
    url = (
        f"https://api.wikimedia.org/feed/v1/wikipedia/en/featured/"
        f"{now_et.year}/{now_et.month:02d}/{now_et.day:02d}"
    )
    resp = requests.get(url, headers=_WIKI_HEADERS, timeout=8)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    data = resp.json()
    tfa = data.get("tfa") if isinstance(data, dict) else None
    if not isinstance(tfa, dict):
        return []

    title = _clean_text(str(tfa.get("normalizedtitle") or tfa.get("title") or ""))
    page_url = _safe_http_url(((tfa.get("content_urls") or {}).get("desktop") or {}).get("page"))
    if not title or not page_url:
        return []

    deck = _clean_deck(str(tfa.get("extract") or tfa.get("description") or ""))
    orig_img = _safe_http_url((tfa.get("originalimage") or {}).get("source"))
    thumb_img = _safe_http_url((tfa.get("thumbnail") or {}).get("source"))
    return [
        {
            "id": _article_id(page_url),
            "title": title,
            "deck": deck,
            "url": page_url,
            "source": "Wikipedia",
            "kicker": "Featured Essay",
            "author": "",
            "published_at": now_et.strftime("%Y-%m-%d"),
            "image_url": orig_img or thumb_img,
            "read_minutes": 5,
        }
    ]


def _fetch_great_reads_pool(now_et: datetime) -> List[Dict[str, Any]]:
    source_buckets: Dict[str, List[Dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=7) as pool:
        futures = {
            pool.submit(_fetch_rss_source, cfg): cfg["source"]
            for cfg in _FREE_RSS_SOURCES
        }
        futures[pool.submit(_fetch_wikipedia_featured, now_et)] = "Wikipedia"

        for fut in as_completed(futures):
            src = futures[fut]
            try:
                items = fut.result()
                if items:
                    source_buckets[src] = items
            except Exception:
                continue

    ordered_sources = [cfg["source"] for cfg in _FREE_RSS_SOURCES] + ["Wikipedia"]
    interleaved: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    for idx in range(2):
        for src in ordered_sources:
            bucket = source_buckets.get(src) or []
            if idx < len(bucket):
                art = bucket[idx]
                if art["url"] not in seen_urls:
                    seen_urls.add(art["url"])
                    interleaved.append(art)
    return interleaved[:14]


def _load_cache_record(core_conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    try:
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (_GREAT_READS_CACHE_KEY,),
        ).fetchone()
        if not row or not row["value"]:
            return None
        parsed = json.loads(row["value"])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _save_cache_record(core_conn: sqlite3.Connection, record: Dict[str, Any]) -> None:
    core_conn.execute(
        "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
        (_GREAT_READS_CACHE_KEY, json.dumps(record)),
    )
    core_conn.commit()


def _is_cache_stale(record: Optional[Dict[str, Any]], today_et: str, now_dt: datetime) -> bool:
    if not record:
        return True
    articles = record.get("articles")
    if not isinstance(articles, list) or len(articles) == 0:
        return True
    if str(record.get("date_et") or "") != today_et:
        return True
    fetched_raw = str(record.get("fetched_at") or "").strip()
    if not fetched_raw:
        return True
    try:
        fetched_dt = datetime.fromisoformat(fetched_raw.replace("Z", "+00:00"))
        if fetched_dt.tzinfo is None:
            fetched_dt = fetched_dt.replace(tzinfo=timezone.utc)
        return (now_dt - fetched_dt) > timedelta(seconds=_GREAT_READS_TTL_SEC)
    except Exception:
        return True


def _format_payload(record: Optional[Dict[str, Any]], stale: bool) -> Dict[str, Any]:
    articles = [
        a
        for a in (record.get("articles") if isinstance(record, dict) else None) or []
        if isinstance(a, dict) and a.get("title") and a.get("url")
    ]
    pool_count = len(articles)
    if pool_count == 0:
        return {
            "featured": None,
            "more_reads": [],
            "pool_count": 0,
            "cursor": 0,
            "fetched_at": record.get("fetched_at") if isinstance(record, dict) else None,
            "stale": True,
        }

    cursor = int((record or {}).get("cursor") or 0) % pool_count
    featured = articles[cursor]
    more_reads: List[Dict[str, Any]] = []
    seen_sources = {str(featured.get("source") or "")}
    # First prefer articles from distinct publications for editorial variety
    for offset in range(1, pool_count):
        cand = articles[(cursor + offset) % pool_count]
        src = str(cand.get("source") or "")
        if src not in seen_sources:
            more_reads.append(cand)
            seen_sources.add(src)
            if len(more_reads) >= 3:
                break
    # Top up to 3 if fewer than 4 unique publications succeeded
    if len(more_reads) < 3:
        used_ids = {featured.get("id")} | {m.get("id") for m in more_reads}
        for offset in range(1, pool_count):
            cand = articles[(cursor + offset) % pool_count]
            if cand.get("id") not in used_ids:
                more_reads.append(cand)
                used_ids.add(cand.get("id"))
                if len(more_reads) >= 3:
                    break

    return {
        "featured": featured,
        "more_reads": more_reads,
        "pool_count": pool_count,
        "cursor": cursor,
        "fetched_at": record.get("fetched_at") if isinstance(record, dict) else None,
        "stale": stale,
    }


def get_cached_great_reads(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Return cached Great Reads without making any network requests."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    record = _load_cache_record(core_conn)
    stale = _is_cache_stale(record, today_et, now_dt)
    return _format_payload(record, stale=stale)


def refresh_great_reads(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Return fresh cached Great Reads or fetch from free non-paywalled feeds."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_et = now_dt.astimezone(_ET_TZ)

    existing = _load_cache_record(core_conn)
    if not force and not _is_cache_stale(existing, today_et, now_dt):
        return _format_payload(existing, stale=False)

    fresh_articles = _fetch_great_reads_pool(now_et)
    if fresh_articles:
        record = {
            "date_et": today_et,
            "fetched_at": now_dt.isoformat(),
            "cursor": 0,
            "articles": fresh_articles,
        }
        _save_cache_record(core_conn, record)
        return _format_payload(record, stale=False)

    # Preserve existing cached pool on transient offline/upstream failures
    return _format_payload(existing, stale=True)


def cycle_great_read(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    step: int = 1,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Advance to the next curated article in the cached pool (0 network calls)."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    record = _load_cache_record(core_conn)
    if not record or not isinstance(record.get("articles"), list) or not record["articles"]:
        return _format_payload(record, stale=True)

    pool_count = len(record["articles"])
    next_cursor = (int(record.get("cursor") or 0) + step) % pool_count
    updated = {**record, "cursor": next_cursor}
    _save_cache_record(core_conn, updated)
    stale = _is_cache_stale(updated, today_et, now_dt)
    return _format_payload(updated, stale=stale)
