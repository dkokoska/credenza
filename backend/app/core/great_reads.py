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

from bs4 import BeautifulSoup
import requests

_GREAT_READS_CACHE_KEY = "front_page_great_reads_cache"
_GREAT_READS_READER_CACHE_KEY = "front_page_great_reads_reader_cache"
_GREAT_READS_STATE_KEY = "front_page_great_reads_state"
_GREAT_READS_TTL_SEC = 4 * 3600  # 4 hours
_READER_TTL_SEC = 7 * 24 * 3600  # 7 days
_MAX_READER_CACHE_ENTRIES = 20
_MAX_BOOKMARKS = 80
_MAX_TRACKED_IDS = 200
_ET_TZ = ZoneInfo("America/New_York")

_READER_ALLOWED_DOMAINS: Tuple[str, ...] = (
    "quantamagazine.org",
    "atlasobscura.com",
    "aeon.co",
    "smithsonianmag.com",
    "publicdomainreview.org",
    "arstechnica.com",
    "en.wikipedia.org",
    "worksinprogress.news",
    "worksinprogress.co",
    "worksinprogress.substack.com",
    "nautil.us",
    "noemamag.com",
)

_SOURCE_TOPICS: Dict[str, str] = {
    "Quanta Magazine": "Science",
    "Nautilus": "Science",
    "Ars Technica": "Tech",
    "Aeon": "Ideas",
    "Works in Progress": "Ideas",
    "Noema Magazine": "Ideas",
    "Smithsonian": "History & Art",
    "Public Domain Review": "History & Art",
    "Wikipedia": "History & Art",
    "Atlas Obscura": "Curiosities",
}

_ARTICLE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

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
        "topic": "Science",
        "default_minutes": 7,
    },
    {
        "source": "Atlas Obscura",
        "url": "https://www.atlasobscura.com/feeds/latest",
        "kicker": "Curiosities & Places",
        "topic": "Curiosities",
        "default_minutes": 4,
    },
    {
        "source": "Aeon",
        "url": "https://aeon.co/feed.rss",
        "kicker": "Ideas & Philosophy",
        "topic": "Ideas",
        "default_minutes": 9,
    },
    {
        "source": "Smithsonian",
        "url": "https://www.smithsonianmag.com/rss/latest_articles/",
        "kicker": "History & Culture",
        "topic": "History & Art",
        "default_minutes": 5,
    },
    {
        "source": "Public Domain Review",
        "url": "https://publicdomainreview.org/rss.xml",
        "kicker": "Archives & Art",
        "topic": "History & Art",
        "default_minutes": 8,
    },
    {
        "source": "Ars Technica",
        "url": "https://feeds.arstechnica.com/arstechnica/features",
        "kicker": "Deep Tech",
        "topic": "Tech",
        "default_minutes": 7,
    },
    {
        "source": "Works in Progress",
        "url": "https://worksinprogress.substack.com/feed",
        "kicker": "Progress & Design",
        "topic": "Ideas",
        "default_minutes": 10,
    },
    {
        "source": "Nautilus",
        "url": "https://nautil.us/feed/",
        "kicker": "Science & Culture",
        "topic": "Science",
        "default_minutes": 8,
    },
    {
        "source": "Noema Magazine",
        "url": "https://www.noemamag.com/feed/",
        "kicker": "Global Ideas",
        "topic": "Ideas",
        "default_minutes": 10,
    },
)


def _topic_for_source(source: str, kicker: str = "") -> str:
    if source in _SOURCE_TOPICS:
        return _SOURCE_TOPICS[source]
    low = f"{source} {kicker}".lower()
    if any(tok in low for tok in ("science", "math", "physics", "bio")):
        return "Science"
    if any(tok in low for tok in ("tech", "compute", "software", "ai")):
        return "Tech"
    if any(tok in low for tok in ("idea", "philosophy", "essay")):
        return "Ideas"
    if any(tok in low for tok in ("curios", "place", "travel", "wonder")):
        return "Curiosities"
    return "History & Art"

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
                "topic": cfg.get("topic") or _topic_for_source(str(cfg["source"]), str(cfg["kicker"])),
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
            "topic": "History & Art",
            "author": "",
            "published_at": now_et.strftime("%Y-%m-%d"),
            "image_url": orig_img or thumb_img,
            "read_minutes": 5,
        }
    ]


def _fetch_great_reads_pool(now_et: datetime) -> List[Dict[str, Any]]:
    source_buckets: Dict[str, List[Dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=10) as pool:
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
    return interleaved[:18]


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


def _load_reading_state(core_conn: sqlite3.Connection) -> Dict[str, Any]:
    default_state: Dict[str, Any] = {"bookmarks": {}, "read_ids": [], "hidden_ids": []}
    try:
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (_GREAT_READS_STATE_KEY,),
        ).fetchone()
        if not row or not row["value"]:
            return default_state
        parsed = json.loads(row["value"])
        if not isinstance(parsed, dict):
            return default_state
        bms = parsed.get("bookmarks")
        reads = parsed.get("read_ids")
        hids = parsed.get("hidden_ids")
        return {
            "bookmarks": bms if isinstance(bms, dict) else {},
            "read_ids": [str(x) for x in reads if x] if isinstance(reads, list) else [],
            "hidden_ids": [str(x) for x in hids if x] if isinstance(hids, list) else [],
        }
    except Exception:
        return default_state


def _save_reading_state(core_conn: sqlite3.Connection, state: Dict[str, Any]) -> None:
    bms_raw = state.get("bookmarks") if isinstance(state.get("bookmarks"), dict) else {}
    ordered_bms = sorted(
        ((str(k), v) for k, v in bms_raw.items() if isinstance(v, dict)),
        key=lambda item: str(item[1].get("saved_at") or ""),
        reverse=True,
    )[:_MAX_BOOKMARKS]
    read_ids = [str(x) for x in (state.get("read_ids") or []) if x][-_MAX_TRACKED_IDS:]
    hidden_ids = [str(x) for x in (state.get("hidden_ids") or []) if x][-_MAX_TRACKED_IDS:]
    payload = {
        "bookmarks": dict(ordered_bms),
        "read_ids": read_ids,
        "hidden_ids": hidden_ids,
    }
    core_conn.execute(
        "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
        (_GREAT_READS_STATE_KEY, json.dumps(payload)),
    )
    core_conn.commit()


def _format_payload(
    record: Optional[Dict[str, Any]],
    stale: bool,
    state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    st = state if isinstance(state, dict) else {"bookmarks": {}, "read_ids": [], "hidden_ids": []}
    bookmarks = st.get("bookmarks") if isinstance(st.get("bookmarks"), dict) else {}
    read_set = {str(x) for x in (st.get("read_ids") or []) if x}
    hidden_set = {str(x) for x in (st.get("hidden_ids") or []) if x}

    articles: List[Dict[str, Any]] = []
    for raw in (record.get("articles") if isinstance(record, dict) else None) or []:
        if not isinstance(raw, dict) or not raw.get("title") or not raw.get("url"):
            continue
        aid = str(raw.get("id") or _article_id(str(raw["url"])))
        if aid in hidden_set:
            continue
        topic = str(raw.get("topic") or "").strip() or _topic_for_source(
            str(raw.get("source") or ""),
            str(raw.get("kicker") or ""),
        )
        articles.append(
            {
                **raw,
                "id": aid,
                "topic": topic,
                "saved": aid in bookmarks,
                "read": aid in read_set,
            }
        )

    saved_articles: List[Dict[str, Any]] = []
    ordered_saved = sorted(
        (v for v in bookmarks.values() if isinstance(v, dict) and v.get("title") and v.get("url")),
        key=lambda item: str(item.get("saved_at") or ""),
        reverse=True,
    )
    for raw_bm in ordered_saved:
        aid = str(raw_bm.get("id") or _article_id(str(raw_bm["url"])))
        topic = str(raw_bm.get("topic") or "").strip() or _topic_for_source(
            str(raw_bm.get("source") or ""),
            str(raw_bm.get("kicker") or ""),
        )
        saved_articles.append(
            {
                **raw_bm,
                "id": aid,
                "topic": topic,
                "saved": True,
                "read": aid in read_set,
            }
        )

    pool_count = len(articles)
    read_count = sum(1 for a in articles if a.get("read"))
    if pool_count == 0:
        return {
            "featured": None,
            "more_reads": [],
            "articles": [],
            "saved_articles": saved_articles,
            "saved_count": len(saved_articles),
            "read_count": 0,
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
        "articles": articles,
        "saved_articles": saved_articles,
        "saved_count": len(saved_articles),
        "read_count": read_count,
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
    state = _load_reading_state(core_conn)
    stale = _is_cache_stale(record, today_et, now_dt)
    return _format_payload(record, stale=stale, state=state)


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
    state = _load_reading_state(core_conn)
    if not force and not _is_cache_stale(existing, today_et, now_dt):
        return _format_payload(existing, stale=False, state=state)

    fresh_articles = _fetch_great_reads_pool(now_et)
    if fresh_articles:
        record = {
            "date_et": today_et,
            "fetched_at": now_dt.isoformat(),
            "cursor": 0,
            "articles": fresh_articles,
        }
        _save_cache_record(core_conn, record)
        return _format_payload(record, stale=False, state=state)

    # Preserve existing cached pool on transient offline/upstream failures
    return _format_payload(existing, stale=True, state=state)


def cycle_great_read(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    step: int = 1,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Advance to the next curated article in the cached pool (0 network calls, prefers unread)."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    record = _load_cache_record(core_conn)
    state = _load_reading_state(core_conn)
    if not record or not isinstance(record.get("articles"), list) or not record["articles"]:
        return _format_payload(record, stale=True, state=state)

    hidden_set = {str(x) for x in (state.get("hidden_ids") or []) if x}
    read_set = {str(x) for x in (state.get("read_ids") or []) if x}
    visible = [
        raw
        for raw in record["articles"]
        if isinstance(raw, dict)
        and raw.get("title")
        and raw.get("url")
        and str(raw.get("id") or _article_id(str(raw["url"]))) not in hidden_set
    ]
    if not visible:
        return _format_payload(record, stale=_is_cache_stale(record, today_et, now_dt), state=state)

    pool_count = len(visible)
    cur_idx = int(record.get("cursor") or 0) % pool_count
    next_cursor = (cur_idx + step) % pool_count
    # Prefer next unread item if any unread article remains in visible pool
    for offset in range(1, pool_count + 1):
        cand_idx = (cur_idx + offset) % pool_count
        cand_id = str(visible[cand_idx].get("id") or _article_id(str(visible[cand_idx]["url"])))
        if cand_id not in read_set:
            next_cursor = cand_idx
            break

    updated = {**record, "cursor": next_cursor}
    _save_cache_record(core_conn, updated)
    stale = _is_cache_stale(updated, today_et, now_dt)
    return _format_payload(updated, stale=stale, state=state)


def _record_article_read(core_conn: sqlite3.Connection, *article_ids: str) -> None:
    ids = [str(aid).strip() for aid in article_ids if str(aid or "").strip()]
    if not ids:
        return
    state = _load_reading_state(core_conn)
    reads = [x for x in state.get("read_ids") or [] if x not in ids]
    reads.extend(ids)
    state["read_ids"] = reads
    _save_reading_state(core_conn, state)


def toggle_great_read_bookmark(
    core_conn: sqlite3.Connection,
    *,
    article: Dict[str, Any],
    saved: Optional[bool] = None,
    today_et: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Save or remove a Great Read bookmark in SQLite and return the updated payload."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    raw_url = str(article.get("url") or "").strip()
    raw_id = str(article.get("id") or "").strip()
    if not raw_url and not raw_id:
        raise ValueError("Article id or URL is required.")

    aid = raw_id or _article_id(raw_url)
    state = _load_reading_state(core_conn)
    bookmarks = dict(state.get("bookmarks") or {})
    currently_saved = aid in bookmarks
    target_saved = (not currently_saved) if saved is None else bool(saved)

    if target_saved:
        clean_url = _is_allowed_reader_url(raw_url)
        pooled = _find_pooled_article_meta(core_conn, clean_url)
        aid = raw_id or str(pooled.get("id") or _article_id(clean_url))
        source = str(article.get("source") or pooled.get("source") or _infer_source_from_url(clean_url)).strip()
        kicker = str(article.get("kicker") or pooled.get("kicker") or "The Great Read").strip()
        topic = (
            str(article.get("topic") or pooled.get("topic") or "").strip()
            or _topic_for_source(source, kicker)
        )
        bookmarks[aid] = {
            "id": aid,
            "title": str(article.get("title") or pooled.get("title") or clean_url).strip(),
            "deck": str(article.get("deck") or pooled.get("deck") or "").strip(),
            "url": clean_url,
            "source": source,
            "kicker": kicker,
            "topic": topic,
            "author": str(article.get("author") or pooled.get("author") or "").strip(),
            "published_at": str(article.get("published_at") or pooled.get("published_at") or "").strip(),
            "image_url": _safe_http_url(str(article.get("image_url") or pooled.get("image_url") or "")),
            "read_minutes": int(article.get("read_minutes") or pooled.get("read_minutes") or 6),
            "saved_at": now_dt.isoformat(),
        }
    else:
        bookmarks.pop(aid, None)
        if raw_url:
            alt_id = _article_id(raw_url)
            bookmarks.pop(alt_id, None)

    state["bookmarks"] = bookmarks
    _save_reading_state(core_conn, state)
    record = _load_cache_record(core_conn)
    return _format_payload(record, stale=_is_cache_stale(record, today_et, now_dt), state=state)


def mark_great_read_state(
    core_conn: sqlite3.Connection,
    *,
    article_id: str,
    action: str,
    today_et: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Update read/unread or hide/unhide state for a Great Read article and return updated payload."""
    clean_id = str(article_id or "").strip()
    clean_action = str(action or "").strip().lower()
    if not clean_id:
        raise ValueError("article_id is required.")
    if clean_action not in {"read", "unread", "hide", "unhide"}:
        raise ValueError("action must be 'read', 'unread', 'hide', or 'unhide'.")

    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    state = _load_reading_state(core_conn)
    reads = [x for x in (state.get("read_ids") or []) if x != clean_id]
    hids = [x for x in (state.get("hidden_ids") or []) if x != clean_id]
    if clean_action == "read":
        reads.append(clean_id)
    elif clean_action == "hide":
        hids.append(clean_id)

    state["read_ids"] = reads
    state["hidden_ids"] = hids
    _save_reading_state(core_conn, state)

    record = _load_cache_record(core_conn)
    return _format_payload(record, stale=_is_cache_stale(record, today_et, now_dt), state=state)


def _is_allowed_reader_url(raw_url: Optional[str]) -> str:
    """Validate an article URL against the curated non-paywalled domain allowlist."""
    val = (raw_url or "").strip()
    if not val:
        raise ValueError("Article URL is required.")
    parsed = urlparse(val)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Only http/https article URLs are supported.")
    if parsed.username or parsed.password:
        raise ValueError("URLs with embedded credentials are not allowed.")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError("Invalid article host.")
    if not any(host == dom or host.endswith(f".{dom}") for dom in _READER_ALLOWED_DOMAINS):
        raise ValueError(f"Domain '{host}' is not in the curated Great Reads allowlist.")
    return val


def _load_reader_cache(core_conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    try:
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (_GREAT_READS_READER_CACHE_KEY,),
        ).fetchone()
        if not row or not row["value"]:
            return {}
        parsed = json.loads(row["value"])
        entries = parsed.get("entries") if isinstance(parsed, dict) else None
        return entries if isinstance(entries, dict) else {}
    except Exception:
        return {}


def _save_reader_cache(core_conn: sqlite3.Connection, entries: Dict[str, Dict[str, Any]]) -> None:
    # Retain only the newest N entries by cached timestamp to keep core_settings compact
    ordered = sorted(
        entries.items(),
        key=lambda item: str((item[1] or {}).get("cached_at") or ""),
        reverse=True,
    )[:_MAX_READER_CACHE_ENTRIES]
    payload = {"entries": dict(ordered)}
    core_conn.execute(
        "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
        (_GREAT_READS_READER_CACHE_KEY, json.dumps(payload)),
    )
    core_conn.commit()


def _find_pooled_article_meta(core_conn: sqlite3.Connection, url: str) -> Dict[str, Any]:
    record = _load_cache_record(core_conn)
    if not record or not isinstance(record.get("articles"), list):
        return {}
    aid = _article_id(url)
    for item in record["articles"]:
        if isinstance(item, dict) and (item.get("url") == url or item.get("id") == aid):
            return item
    return {}


def _reader_entry_fresh(entry: Optional[Dict[str, Any]], now_dt: datetime) -> bool:
    if not isinstance(entry, dict):
        return False
    article = entry.get("article")
    if not isinstance(article, dict) or not article.get("blocks"):
        return False
    cached_raw = str(entry.get("cached_at") or "").strip()
    if not cached_raw:
        return False
    try:
        cached_dt = datetime.fromisoformat(cached_raw.replace("Z", "+00:00"))
        if cached_dt.tzinfo is None:
            cached_dt = cached_dt.replace(tzinfo=timezone.utc)
        return (now_dt - cached_dt) <= timedelta(seconds=_READER_TTL_SEC)
    except Exception:
        return False


def _meta_content(soup: BeautifulSoup, *selectors: Tuple[str, str]) -> str:
    for attr_name, attr_val in selectors:
        tag = soup.find("meta", attrs={attr_name: attr_val})
        if tag and tag.get("content"):
            txt = " ".join(str(tag["content"]).split()).strip()
            if txt:
                return txt
    return ""


def _infer_source_from_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    mapping = (
        ("quantamagazine.org", "Quanta Magazine"),
        ("atlasobscura.com", "Atlas Obscura"),
        ("aeon.co", "Aeon"),
        ("smithsonianmag.com", "Smithsonian"),
        ("publicdomainreview.org", "Public Domain Review"),
        ("arstechnica.com", "Ars Technica"),
        ("en.wikipedia.org", "Wikipedia"),
        ("worksinprogress.news", "Works in Progress"),
        ("worksinprogress.co", "Works in Progress"),
        ("worksinprogress.substack.com", "Works in Progress"),
        ("nautil.us", "Nautilus"),
        ("noemamag.com", "Noema Magazine"),
    )
    for dom, label in mapping:
        if host == dom or host.endswith(f".{dom}"):
            return label
    return host or "Great Reads"


def _extract_reader_from_html(html_text: str, final_url: str, pooled_meta: Dict[str, Any]) -> Dict[str, Any]:
    soup = BeautifulSoup(html_text, "html.parser")
    host = (urlparse(final_url).hostname or "").lower()

    title = (
        _meta_content(soup, ("property", "og:title"), ("name", "twitter:title"))
        or (soup.find("h1").get_text(" ", strip=True) if soup.find("h1") else "")
        or str(pooled_meta.get("title") or "")
        or (soup.title.get_text(" ", strip=True) if soup.title else "")
    )
    title = " ".join(title.split()).strip()

    author = (
        _meta_content(soup, ("name", "author"), ("property", "article:author"))
        or str(pooled_meta.get("author") or "")
    )
    if not author:
        byline_el = soup.select_one('[rel="author"], .byline, .author-name')
        if byline_el:
            author = " ".join(byline_el.get_text(" ", strip=True).split()).strip()[:120]

    source = (
        str(pooled_meta.get("source") or "").strip()
        or _meta_content(soup, ("property", "og:site_name"))
        or _infer_source_from_url(final_url)
    )
    published_at = (
        _meta_content(soup, ("property", "article:published_time"), ("name", "pubdate"), ("name", "date"))
        or str(pooled_meta.get("published_at") or "")
    )
    lead_image = _safe_http_url(
        _meta_content(soup, ("property", "og:image"), ("name", "twitter:image"))
    ) or _safe_http_url(str(pooled_meta.get("image_url") or ""))
    deck = (
        _meta_content(soup, ("property", "og:description"), ("name", "description"))
        or str(pooled_meta.get("deck") or "")
    )
    deck = _clean_deck(deck) if deck else ""

    # Choose main editorial container
    root = None
    if "wikipedia.org" in host:
        root = soup.select_one("#mw-content-text .mw-parser-output") or soup.select_one("#mw-content-text")
    if root is None:
        root = (
            soup.select_one("article")
            or soup.select_one('[role="main"]')
            or soup.select_one("main")
            or soup.body
            or soup
        )

    for bad in root.select(
        "script, style, noscript, svg, nav, aside, footer, header, form, button, iframe, "
        "[aria-hidden='true'], .newsletter, .subscribe, .related, .advertisement, .ad, "
        ".mw-editsection, .navbox, .reflist, .reference, .toc, #toc, .hatnote"
    ):
        bad.decompose()

    blocks: List[Dict[str, str]] = []
    seen_texts: set[str] = set()
    total_chars = 0
    total_words = 0
    skip_phrases = (
        "sign up for our newsletter",
        "subscribe to ",
        "all rights reserved",
        "accept cookies",
        "cookie policy",
        "support our journalism",
    )

    for el in root.find_all(["h2", "h3", "p", "blockquote"]):
        tag = el.name.lower()
        txt = " ".join(el.get_text(" ", strip=True).split()).strip()
        if not txt:
            continue
        low = txt.lower()
        if any(phrase in low for phrase in skip_phrases):
            continue
        if tag == "p" and len(txt) < 30 and not txt.endswith((".", "!", "?", '"', "”")):
            continue
        if tag in {"h2", "h3"} and low in {"see also", "references", "external links", "notes", "further reading", "related stories"}:
            if "wikipedia.org" in host:
                break
            continue
        if txt in seen_texts:
            continue
        seen_texts.add(txt)
        blocks.append({"type": tag, "text": txt})
        total_chars += len(txt)
        total_words += len(txt.split())
        if len(blocks) >= 120 or total_chars >= 26000:
            break

    if not blocks:
        raise ValueError("Could not extract readable body text from this article.")

    read_minutes = (
        int(pooled_meta.get("read_minutes") or 0)
        if total_words < 150
        else max(2, min(25, round(total_words / 220)))
    ) or 5
    topic = str(pooled_meta.get("topic") or "").strip() or _topic_for_source(source, str(pooled_meta.get("kicker") or ""))

    return {
        "id": _article_id(final_url),
        "title": title or source,
        "deck": deck,
        "url": final_url,
        "source": source,
        "kicker": str(pooled_meta.get("kicker") or topic),
        "topic": topic,
        "author": author,
        "published_at": published_at,
        "lead_image": lead_image,
        "read_minutes": read_minutes,
        "word_count": total_words,
        "blocks": blocks,
    }


def fetch_great_read_reader_view(
    core_conn: sqlite3.Connection,
    *,
    url: str,
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Fetch, sanitize, and SQLite-cache clean reader blocks for a Great Reads article."""
    clean_url = _is_allowed_reader_url(url)
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    cache_id = _article_id(clean_url)
    entries = _load_reader_cache(core_conn)
    existing = entries.get(cache_id)

    if not force and _reader_entry_fresh(existing, now_dt):
        article = dict(existing["article"])
        pooled_meta = _find_pooled_article_meta(core_conn, clean_url) or _find_pooled_article_meta(
            core_conn, str(article.get("url") or "")
        )
        _record_article_read(
            core_conn,
            cache_id,
            str(article.get("id") or ""),
            str(pooled_meta.get("id") or ""),
        )
        return {
            **article,
            "tldr": existing.get("tldr"),
            "cached": True,
        }

    resp = requests.get(clean_url, headers=_ARTICLE_HEADERS, timeout=12, allow_redirects=True)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    final_url = _is_allowed_reader_url(getattr(resp, "url", None) or clean_url)

    pooled_meta = _find_pooled_article_meta(core_conn, clean_url) or _find_pooled_article_meta(core_conn, final_url)
    article = _extract_reader_from_html(resp.text, final_url, pooled_meta)

    prev_tldr = existing.get("tldr") if isinstance(existing, dict) else None
    new_entry = {
        "url": clean_url,
        "cached_at": now_dt.isoformat(),
        "article": article,
        "tldr": prev_tldr,
    }
    entries[cache_id] = new_entry
    _save_reader_cache(core_conn, entries)
    _record_article_read(
        core_conn,
        cache_id,
        str(article.get("id") or ""),
        str(pooled_meta.get("id") or ""),
    )

    return {
        **article,
        "tldr": prev_tldr,
        "cached": False,
    }


def summarize_great_read_tldr(
    core_conn: sqlite3.Connection,
    *,
    url: str,
    title: str = "",
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate and SQLite-cache an on-demand 3-bullet TL;DR for a Great Reads article."""
    clean_url = _is_allowed_reader_url(url)
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    cache_id = _article_id(clean_url)
    entries = _load_reader_cache(core_conn)
    existing = entries.get(cache_id)

    if (
        not force
        and isinstance(existing, dict)
        and isinstance(existing.get("tldr"), dict)
        and isinstance(existing["tldr"].get("bullets"), list)
        and len(existing["tldr"]["bullets"]) > 0
    ):
        return {**existing["tldr"], "cached": True}

    reader_doc = fetch_great_read_reader_view(core_conn, url=clean_url, force=False, now_utc=now_dt)
    body_excerpt = "\n\n".join(str(b.get("text") or "") for b in (reader_doc.get("blocks") or [])[:45])[:8000]
    if not body_excerpt.strip():
        raise ValueError("No article text available to summarize.")

    art_title = title.strip() or str(reader_doc.get("title") or "")
    art_source = str(reader_doc.get("source") or "")
    prompt = (
        "You are an erudite magazine editor writing a crisp TL;DR card for a personal daily reader.\n"
        "Summarize ONLY what is directly stated in the article excerpt below.\n"
        "Respond strictly with JSON matching this schema:\n"
        '{"headline_takeaway": "<1 concise sentence capturing the core thesis>", '
        '"bullets": ["<sharp bullet 1>", "<sharp bullet 2>", "<sharp bullet 3>"], '
        '"why_it_matters": "<1 short closing sentence on the broader significance>"}\n\n'
        f"Title: {art_title}\nSource: {art_source}\n\nExcerpt:\n{body_excerpt}"
    )

    from . import llm as core_llm
    from .database import get_core_settings

    cfg = get_core_settings(core_conn)
    local_enabled = bool(cfg.get("local_llm_enabled"))
    if local_enabled:
        try:
            parsed, model_used = core_llm.call_local_loaded_json(core_conn, prompt, temperature=0.25, timeout=60)
            provider_used = "local"
        except Exception:
            parsed, model_used = core_llm.call_gemini_cloud_only_json(core_conn, prompt, temperature=0.25, timeout=45)
            provider_used = "cloud"
    else:
        parsed, model_used = core_llm.call_gemini_cloud_only_json(core_conn, prompt, temperature=0.25, timeout=45)
        provider_used = "cloud"

    if not isinstance(parsed, dict):
        raise ValueError("AI response did not contain valid JSON.")

    bullets = [
        str(item).strip()
        for item in (parsed.get("bullets") or [])
        if str(item).strip()
    ][:3]
    if not bullets:
        raise ValueError("AI summary did not produce any bullet points.")

    tldr_payload = {
        "headline_takeaway": str(parsed.get("headline_takeaway") or "").strip(),
        "bullets": bullets,
        "why_it_matters": str(parsed.get("why_it_matters") or "").strip(),
        "model": str(model_used or ""),
        "provider": provider_used,
        "generated_at": now_dt.isoformat(),
    }

    refreshed_entries = _load_reader_cache(core_conn)
    entry = refreshed_entries.get(cache_id) or {
        "url": clean_url,
        "cached_at": now_dt.isoformat(),
        "article": reader_doc,
    }
    entry["tldr"] = tldr_payload
    refreshed_entries[cache_id] = entry
    _save_reader_cache(core_conn, refreshed_entries)

    return {**tldr_payload, "cached": False}
