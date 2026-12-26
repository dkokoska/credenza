from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import os
import re
import sqlite3
from typing import Any, Dict, Optional, Sequence

import requests

from .database import get_core_settings
from .url_safety import validate_outbound_url

FIRECRAWL_API_BASE = "https://api.firecrawl.dev/v2"
DEFAULT_TIMEOUT_SEC = 30
MAX_CACHED_MARKDOWN_CHARS = 120_000
MAX_CACHED_HTML_CHARS = 250_000

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_HTML_NOISE_RE = re.compile(
    r"<(script|style|noscript|svg|iframe|nav|footer|header|aside)[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)
_BLOCK_TAG_RE = re.compile(
    r"</?(?:p|div|br|li|tr|h[1-6]|article|section|blockquote|pre|hr)[^>]*>",
    re.IGNORECASE,
)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")
_LINE_WS_RE = re.compile(r"[ \t]+")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().replace(microsecond=0).isoformat()


def _parse_iso(raw: str) -> Optional[datetime]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ensure_cache_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS firecrawl_scrape_cache (
            url TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            markdown TEXT NOT NULL DEFAULT '',
            html TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT 'firecrawl',
            credits_used INTEGER NOT NULL DEFAULT 1,
            fetched_at TEXT NOT NULL
        )
        """
    )


def resolve_firecrawl_api_key(conn: sqlite3.Connection) -> str:
    """Resolve Firecrawl API key from core_settings first, then FIRECRAWL_API_KEY env var."""
    try:
        cfg = get_core_settings(conn)
        stored = str(cfg.get("firecrawl_api_key") or "").strip()
        if stored:
            return stored
    except Exception:
        pass
    return os.environ.get("FIRECRAWL_API_KEY", "").strip()


def resolve_atlas_scraper_url() -> str:
    """Resolve optional local Atlas Scraper gateway URL (e.g. http://127.0.0.1:8004)."""
    return os.environ.get("ATLAS_SCRAPER_URL", "").strip().rstrip("/")


def _scrape_via_atlas_scraper(
    url: str,
    *,
    formats: Sequence[str] = ("markdown",),
    only_main_content: bool = True,
    force: bool = False,
    ttl_hours: int = 24,
) -> Optional[Dict[str, Any]]:
    scraper_url = resolve_atlas_scraper_url()
    if not scraper_url:
        return None
    fmt_list = [str(f).strip().lower() for f in formats if str(f).strip()] or ["markdown"]
    require_html = "html" in fmt_list
    try:
        resp = requests.post(
            f"{scraper_url}/v2/scrape",
            json={
                "url": url,
                "formats": fmt_list,
                "onlyMainContent": bool(only_main_content),
                "force": bool(force),
                "ttlHours": max(1, int(ttl_hours)),
                "appName": "credenza",
            },
            timeout=25,
        )
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return None
        payload = resp.json()
    except Exception:
        return None

    if not isinstance(payload, dict) or not payload.get("success"):
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        return None
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    markdown = str(data.get("markdown") or "").strip()
    html_out = str(data.get("html") or "")
    if require_html and not html_out:
        return None
    if not markdown and not html_out:
        return None
    return {
        "url": url,
        "title": str(meta.get("title") or "").strip(),
        "description": str(meta.get("description") or "").strip(),
        "markdown": markdown,
        "html": html_out,
        "source": "atlas-scraper",
        "cached": bool(meta.get("cached")),
        "credits_used": 0,
        "fetched_at": str(meta.get("fetchedAt") or _utc_now_iso()),
    }


def get_firecrawl_cache_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    if not _table_exists(conn, "firecrawl_scrape_cache"):
        return {"cached_urls": 0}
    row = conn.execute("SELECT COUNT(*) AS cnt FROM firecrawl_scrape_cache").fetchone()
    return {"cached_urls": int(row["cnt"] if row is not None else 0)}


def _extract_error_message(resp: requests.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            err = payload.get("error") or payload.get("message") or ""
            if err:
                return str(err).strip()[:300]
    except Exception:
        pass
    if resp.status_code == 401:
        return "Invalid Firecrawl API key (HTTP 401)."
    if resp.status_code == 402:
        return "Firecrawl credit limit reached (HTTP 402)."
    if resp.status_code == 429:
        return "Firecrawl rate limit reached (HTTP 429). Try again shortly."
    return f"Firecrawl returned HTTP {resp.status_code}."


def get_firecrawl_credit_usage(
    conn: sqlite3.Connection,
    api_key_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Check Firecrawl v2 team credit usage (0 credits consumed)."""
    cache_stats = get_firecrawl_cache_stats(conn)
    override = (api_key_override or "").strip()
    api_key = override if override else resolve_firecrawl_api_key(conn)
    if not api_key:
        return {
            "configured": False,
            "ok": False,
            "remaining_credits": None,
            "plan_credits": None,
            "billing_period_start": None,
            "billing_period_end": None,
            "cached_urls": cache_stats["cached_urls"],
            "error": "Firecrawl API key is not configured.",
        }

    try:
        resp = requests.get(
            f"{FIRECRAWL_API_BASE}/team/credit-usage",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
            },
            timeout=15,
        )
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        return {
            "configured": True,
            "ok": False,
            "remaining_credits": None,
            "plan_credits": None,
            "billing_period_start": None,
            "billing_period_end": None,
            "cached_urls": cache_stats["cached_urls"],
            "error": f"Could not reach Firecrawl API: {exc}",
        }

    if resp.status_code != 200:
        return {
            "configured": True,
            "ok": False,
            "remaining_credits": None,
            "plan_credits": None,
            "billing_period_start": None,
            "billing_period_end": None,
            "cached_urls": cache_stats["cached_urls"],
            "error": _extract_error_message(resp),
        }

    try:
        payload = resp.json()
    except ValueError:
        return {
            "configured": True,
            "ok": False,
            "remaining_credits": None,
            "plan_credits": None,
            "billing_period_start": None,
            "billing_period_end": None,
            "cached_urls": cache_stats["cached_urls"],
            "error": "Firecrawl returned an invalid JSON response.",
        }

    data = payload.get("data") if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        data = {}

    return {
        "configured": True,
        "ok": True,
        "remaining_credits": data.get("remainingCredits"),
        "plan_credits": data.get("planCredits"),
        "billing_period_start": data.get("billingPeriodStart"),
        "billing_period_end": data.get("billingPeriodEnd"),
        "cached_urls": cache_stats["cached_urls"],
        "error": "",
    }


def _read_cached_scrape(
    conn: sqlite3.Connection,
    url: str,
    *,
    require_html: bool,
    ttl_hours: int,
) -> Optional[Dict[str, Any]]:
    if not _table_exists(conn, "firecrawl_scrape_cache"):
        return None
    row = conn.execute(
        "SELECT url, title, description, markdown, html, source, credits_used, fetched_at "
        "FROM firecrawl_scrape_cache WHERE url = ?",
        (url,),
    ).fetchone()
    if row is None:
        return None
    if str(row["source"] or "") != "firecrawl":
        return None
    fetched_dt = _parse_iso(str(row["fetched_at"] or ""))
    if fetched_dt is None:
        return None
    if _utc_now() - fetched_dt > timedelta(hours=max(1, ttl_hours)):
        return None
    html_val = str(row["html"] or "")
    if require_html and not html_val:
        return None
    return {
        "url": str(row["url"]),
        "title": str(row["title"] or ""),
        "description": str(row["description"] or ""),
        "markdown": str(row["markdown"] or ""),
        "html": html_val,
        "source": "firecrawl",
        "cached": True,
        "credits_used": 0,
        "fetched_at": str(row["fetched_at"] or ""),
    }


def _write_cached_scrape(
    conn: sqlite3.Connection,
    *,
    url: str,
    title: str,
    description: str,
    markdown: str,
    html_out: str,
    source: str,
    credits_used: int,
    fetched_at: str,
) -> None:
    _ensure_cache_table(conn)
    conn.execute(
        """
        INSERT INTO firecrawl_scrape_cache (
            url, title, description, markdown, html, source, credits_used, fetched_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            title = excluded.title,
            description = excluded.description,
            markdown = excluded.markdown,
            html = CASE
                WHEN excluded.html != '' THEN excluded.html
                ELSE firecrawl_scrape_cache.html
            END,
            source = excluded.source,
            credits_used = excluded.credits_used,
            fetched_at = excluded.fetched_at
        """,
        (
            url,
            title[:500],
            description[:1000],
            markdown[:MAX_CACHED_MARKDOWN_CHARS],
            html_out[:MAX_CACHED_HTML_CHARS],
            source,
            max(0, int(credits_used)),
            fetched_at,
        ),
    )
    conn.commit()


def scrape_url_with_firecrawl(
    conn: sqlite3.Connection,
    url: str,
    *,
    formats: Sequence[str] = ("markdown",),
    only_main_content: bool = True,
    force: bool = False,
    ttl_hours: int = 24,
) -> Dict[str, Any]:
    """Scrape a public URL via Firecrawl v2 API with SSRF check and 24h SQLite cache."""
    safe_url = validate_outbound_url(url)
    fmt_list = [str(f).strip().lower() for f in formats if str(f).strip()] or ["markdown"]
    require_html = "html" in fmt_list

    if not force:
        cached = _read_cached_scrape(
            conn,
            safe_url,
            require_html=require_html,
            ttl_hours=ttl_hours,
        )
        if cached is not None:
            return cached

    local_res = _scrape_via_atlas_scraper(
        safe_url,
        formats=fmt_list,
        only_main_content=only_main_content,
        force=force,
        ttl_hours=ttl_hours,
    )
    if local_res is not None:
        _write_cached_scrape(
            conn,
            url=safe_url,
            title=local_res["title"],
            description=local_res["description"],
            markdown=local_res["markdown"],
            html_out=local_res["html"],
            source="atlas-scraper",
            credits_used=0,
            fetched_at=local_res["fetched_at"],
        )
        return local_res

    api_key = resolve_firecrawl_api_key(conn)
    if not api_key:
        raise ValueError("Firecrawl API key is not configured.")

    try:
        resp = requests.post(
            f"{FIRECRAWL_API_BASE}/scrape",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "url": safe_url,
                "formats": fmt_list,
                "onlyMainContent": bool(only_main_content),
            },
            timeout=DEFAULT_TIMEOUT_SEC,
        )
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        raise RuntimeError(f"Firecrawl request failed: {exc}") from exc

    if resp.status_code != 200:
        raise RuntimeError(_extract_error_message(resp))

    try:
        payload = resp.json()
    except ValueError as exc:
        raise RuntimeError("Firecrawl returned an invalid JSON payload.") from exc

    if isinstance(payload, dict) and payload.get("success") is False:
        err = str(payload.get("error") or "Firecrawl scrape failed.").strip()
        raise RuntimeError(err)

    data = payload.get("data") if isinstance(payload, dict) else {}
    if not isinstance(data, dict):
        data = {}
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}

    markdown = str(data.get("markdown") or "").strip()
    html_out = str(data.get("html") or "")
    title = str(meta.get("title") or meta.get("ogTitle") or "").strip()
    description = str(meta.get("description") or meta.get("ogDescription") or "").strip()
    try:
        credits_used = int(meta.get("creditsUsed") if meta.get("creditsUsed") is not None else 1)
    except (TypeError, ValueError):
        credits_used = 1
    fetched_at = _utc_now_iso()

    _write_cached_scrape(
        conn,
        url=safe_url,
        title=title,
        description=description,
        markdown=markdown,
        html_out=html_out,
        source="firecrawl",
        credits_used=credits_used,
        fetched_at=fetched_at,
    )

    return {
        "url": safe_url,
        "title": title,
        "description": description,
        "markdown": markdown,
        "html": html_out,
        "source": "firecrawl",
        "cached": False,
        "credits_used": credits_used,
        "fetched_at": fetched_at,
    }


def _html_to_clean_text(raw_html: str) -> tuple[str, str]:
    title_match = _TITLE_RE.search(raw_html[:40_000])
    title = html.unescape(_TAG_RE.sub("", title_match.group(1))).strip() if title_match else ""
    title = _LINE_WS_RE.sub(" ", title)

    cleaned = _HTML_NOISE_RE.sub("\n", raw_html)
    cleaned = _BLOCK_TAG_RE.sub("\n", cleaned)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)

    lines = [_LINE_WS_RE.sub(" ", line).strip() for line in cleaned.splitlines()]
    non_empty = [line for line in lines if line]
    text = _MULTI_BLANK_RE.sub("\n\n", "\n".join(non_empty)).strip()
    return title, text


def deep_read_url(
    conn: sqlite3.Connection,
    url: str,
    *,
    force: bool = False,
    max_chars: int = 24_000,
) -> Dict[str, Any]:
    """Read a public URL cleanly using local Atlas Scraper, Firecrawl, or plain HTTP fallback."""
    safe_url = validate_outbound_url(url)
    fc_warning = ""

    local_res = _scrape_via_atlas_scraper(
        safe_url,
        formats=("markdown",),
        only_main_content=True,
        force=force,
    )
    if local_res is not None and local_res.get("markdown"):
        return {
            "url": safe_url,
            "title": str(local_res.get("title") or ""),
            "description": str(local_res.get("description") or ""),
            "markdown": str(local_res.get("markdown") or "")[:max_chars],
            "html": "",
            "source": "atlas-scraper",
            "cached": bool(local_res.get("cached")),
            "credits_used": 0,
            "fetched_at": str(local_res.get("fetched_at") or _utc_now_iso()),
            "warning": "",
        }

    if resolve_firecrawl_api_key(conn):
        try:
            res = scrape_url_with_firecrawl(
                conn,
                safe_url,
                formats=("markdown",),
                only_main_content=True,
                force=force,
            )
            trimmed = str(res.get("markdown") or "")[:max_chars]
            return {
                "url": safe_url,
                "title": str(res.get("title") or ""),
                "description": str(res.get("description") or ""),
                "markdown": trimmed,
                "html": "",
                "source": "firecrawl",
                "cached": bool(res.get("cached")),
                "credits_used": int(res.get("credits_used") or 0),
                "fetched_at": str(res.get("fetched_at") or _utc_now_iso()),
                "warning": "",
            }
        except Exception as exc:
            fc_warning = str(exc)

    try:
        resp = requests.get(safe_url, headers=_BROWSER_HEADERS, timeout=15)
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        if fc_warning:
            raise RuntimeError(f"Firecrawl failed ({fc_warning}); HTTP fallback failed ({exc}).") from exc
        raise RuntimeError(f"Could not fetch URL: {exc}") from exc

    if resp.status_code != 200 or not resp.text:
        if fc_warning:
            raise RuntimeError(f"Firecrawl failed ({fc_warning}); HTTP fallback returned HTTP {resp.status_code}.")
        raise RuntimeError(f"Webpage returned HTTP {resp.status_code}.")

    title, plain = _html_to_clean_text(resp.text)
    if len(plain) < 40:
        if fc_warning:
            raise RuntimeError(f"Firecrawl failed ({fc_warning}); webpage returned sparse content.")
        raise RuntimeError(
            "Webpage returned minimal readable text (likely JS-rendered). "
            "Add a Firecrawl API key in System Settings for full extraction."
        )

    return {
        "url": safe_url,
        "title": title,
        "description": "",
        "markdown": plain[:max_chars],
        "html": "",
        "source": "http_fallback",
        "cached": False,
        "credits_used": 0,
        "fetched_at": _utc_now_iso(),
        "warning": fc_warning,
    }
