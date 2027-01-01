from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import requests

from .url_safety import validate_outbound_url

_CLIP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_RECIPE_DOMAINS = (
    "seriouseats.com",
    "bonappetit.com",
    "cooking.nytimes.com",
    "allrecipes.com",
    "budgetbytes.com",
    "foodnetwork.com",
    "simplyrecipes.com",
    "smittenkitchen.com",
    "skinnytaste.com",
    "halfbakedharvest.com",
    "recipetineats.com",
    "loveandlemons.com",
    "americastestkitchen.com",
    "epicurious.com",
    "bbcgoodfood.com",
    "food52.com",
)
_MEDIA_DOMAINS = (
    "imdb.com",
    "themoviedb.org",
    "rottentomatoes.com",
    "letterboxd.com",
    "netflix.com",
    "max.com",
    "justwatch.com",
)
_GAME_DOMAINS = (
    "store.steampowered.com",
    "steampowered.com",
    "steamcommunity.com",
    "ign.com",
    "pcgamer.com",
    "nexusmods.com",
    "gog.com",
    "epicgames.com",
)
_OSINT_DOMAINS = (
    "reuters.com",
    "apnews.com",
    "bellingcat.com",
    "understandingwar.org",
    "csis.org",
    "reliefweb.int",
    "cisa.gov",
    "foreignaffairs.com",
    "thewarzone.com",
    "janes.com",
    "defensenews.com",
    "maritime-executive.com",
)
_TRAVEL_DOMAINS = (
    "tripadvisor.com",
    "lonelyplanet.com",
    "nps.gov",
    "atlasobscura.com",
    "wikivoyage.org",
)
_MARKET_KEYWORDS_RE = re.compile(
    r"\b(stock|stocks|earnings|ticker|equity|fed|fomc|valuation|dividend|etf|s&p|nasdaq|wall street|sec filing)\b",
    re.IGNORECASE,
)
_RECIPE_KEYWORDS_RE = re.compile(
    r"\b(recipe|cooking|bake|baking|skillet|pasta|soup|roast|marinade|sauce|dinner|chicken|garlic|sourdough)\b",
    re.IGNORECASE,
)
_OSINT_KEYWORDS_RE = re.compile(
    r"\b(osint|missile|strike|sanction|ofac|geopolit|deployment|airspace|strait|hormuz|cyber|advisory|cve-|ceasefire)\b",
    re.IGNORECASE,
)
_TRAVEL_KEYWORDS_RE = re.compile(
    r"\b(itinerary|national park|museum|hotel|flight|things to do|ballpark|travel guide)\b",
    re.IGNORECASE,
)
_RECIPE_JSONLD_RE = re.compile(r'"@type"\s*:\s*(?:\[[^\]]*)?"Recipe"', re.IGNORECASE)

VALID_ROUTE_TARGETS = frozenset({"metis", "chef", "stocks", "sitroom", "watchroom", "sidequest", "trips"})


def _normalize_domain(url: str) -> str:
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _host_matches(domain: str, candidates: Tuple[str, ...]) -> bool:
    if not domain:
        return False
    return any(domain == c or domain.endswith(f".{c}") for c in candidates)


def detect_clip_destination(
    url: str = "",
    title: str = "",
    html_text: str = "",
    note: str = "",
) -> Tuple[str, str, List[str]]:
    clean_url = (url or "").strip()
    domain = _normalize_domain(clean_url)
    path_lower = (urlparse(clean_url).path or "").lower() if clean_url else ""
    combined_text = f"{title} {note}".strip()

    if html_text and _RECIPE_JSONLD_RE.search(html_text[:250_000]):
        return "recipe", "chef", ["recipe"]
    if _host_matches(domain, _RECIPE_DOMAINS) or (domain == "nytimes.com" and "/cooking" in path_lower):
        return "recipe", "chef", ["recipe"]

    if domain in ("youtube.com", "m.youtube.com", "youtu.be"):
        if _MARKET_KEYWORDS_RE.search(combined_text):
            return "video", "stocks", ["video", "markets"]
        if _RECIPE_KEYWORDS_RE.search(combined_text):
            return "video", "chef", ["video", "recipe"]
        return "video", "stocks", ["video"]

    if _host_matches(domain, _MEDIA_DOMAINS):
        return "media", "watchroom", ["watch"]

    if _host_matches(domain, _GAME_DOMAINS):
        return "game", "sidequest", ["gaming"]

    if _host_matches(domain, _OSINT_DOMAINS) or _OSINT_KEYWORDS_RE.search(combined_text):
        return "osint", "sitroom", ["osint"]

    if _host_matches(domain, _TRAVEL_DOMAINS) or _TRAVEL_KEYWORDS_RE.search(combined_text):
        return "travel", "trips", ["travel"]

    if _MARKET_KEYWORDS_RE.search(combined_text):
        return "article", "stocks", ["markets"]

    if clean_url:
        return "article", "metis", ["read"]
    return "note", "metis", ["note"]


def _populate_meta_from_html(out: Dict[str, Any], raw_html: str) -> None:
    out["html_snippet"] = raw_html
    soup = BeautifulSoup(raw_html, "html.parser")

    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        out["title"] = str(og_title["content"]).strip()[:240]
    elif soup.title and soup.title.string:
        out["title"] = str(soup.title.string).strip()[:240]

    desc_tag = (
        soup.find("meta", attrs={"property": "og:description"})
        or soup.find("meta", attrs={"name": "description"})
    )
    if desc_tag and desc_tag.get("content"):
        out["excerpt"] = str(desc_tag["content"]).strip()[:500]

    img_tag = soup.find("meta", attrs={"property": "og:image"})
    if img_tag and img_tag.get("content"):
        img_url = str(img_tag["content"]).strip()
        if img_url.startswith(("http://", "https://")):
            out["image_url"] = img_url[:600]


def fetch_url_metadata(url: str) -> Dict[str, Any]:
    clean_url = (url or "").strip()
    domain = _normalize_domain(clean_url)
    out: Dict[str, Any] = {
        "domain": domain,
        "title": "",
        "excerpt": "",
        "image_url": "",
        "html_snippet": "",
    }
    if not clean_url:
        return out
    try:
        validate_outbound_url(clean_url)
    except Exception:
        return out

    try:
        resp = requests.get(clean_url, headers=_CLIP_HEADERS, timeout=8, allow_redirects=True)
        resp.encoding = "utf-8"
        if resp.status_code < 400 and resp.text:
            raw_html = resp.text[:300_000]
            ctype = str(resp.headers.get("Content-Type") or "").lower()
            if "html" in ctype or "<title" in raw_html.lower():
                _populate_meta_from_html(out, raw_html)
    except Exception:
        pass

    # Fallback to local Atlas Scraper gateway when direct fetch hit bot wall / error / no title
    if not out["title"]:
        from .atlas_scraper import fetch_via_atlas_scraper

        as_res = fetch_via_atlas_scraper(clean_url, include_html=True, only_main_content=False)
        if as_res:
            as_html = str(as_res.get("html") or "")[:300_000]
            if as_html:
                _populate_meta_from_html(out, as_html)
            if not out["title"] and as_res.get("title"):
                out["title"] = str(as_res["title"]).strip()[:240]
            if not out["excerpt"] and as_res.get("description"):
                out["excerpt"] = str(as_res["description"]).strip()[:500]
    return out


def _normalize_tags(raw_tags: Optional[List[str]]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for t in raw_tags or []:
        clean = str(t or "").strip().lower()[:40]
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out[:12]


def _row_to_clip(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        tags = json.loads(row["tags_json"] or "[]")
        if not isinstance(tags, list):
            tags = []
    except Exception:
        tags = []
    return {
        "id": int(row["id"]),
        "url": str(row["url"] or ""),
        "domain": str(row["domain"] or ""),
        "title": str(row["title"] or ""),
        "excerpt": str(row["excerpt"] or ""),
        "image_url": str(row["image_url"] or ""),
        "note": str(row["note"] or ""),
        "clip_type": str(row["clip_type"] or "note"),
        "suggested_app": str(row["suggested_app"] or "metis"),
        "tags": [str(t) for t in tags],
        "routed_to": str(row["routed_to"] or ""),
        "routed_ref": str(row["routed_ref"] or ""),
        "archived": bool(row["archived"]),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def create_clip(
    conn: sqlite3.Connection,
    *,
    url: str = "",
    note: str = "",
    title: str = "",
    tags: Optional[List[str]] = None,
    skip_fetch: bool = False,
) -> Dict[str, Any]:
    clean_url = (url or "").strip()
    clean_note = (note or "").strip()[:4000]
    clean_title = (title or "").strip()[:240]
    if not clean_url and not clean_note and not clean_title:
        raise ValueError("Provide a URL, note, or title to save a clip.")

    domain = _normalize_domain(clean_url)
    excerpt = ""
    image_url = ""
    html_snippet = ""
    if clean_url and not skip_fetch:
        meta = fetch_url_metadata(clean_url)
        domain = meta["domain"] or domain
        if not clean_title:
            clean_title = meta["title"]
        excerpt = meta["excerpt"]
        image_url = meta["image_url"]
        html_snippet = meta["html_snippet"]

    if not clean_title:
        if clean_note:
            clean_title = clean_note.splitlines()[0][:120]
        elif domain:
            clean_title = domain
        else:
            clean_title = clean_url[:120]

    clip_type, suggested_app, auto_tags = detect_clip_destination(
        url=clean_url,
        title=clean_title,
        html_text=html_snippet,
        note=clean_note,
    )
    merged_tags = _normalize_tags([*auto_tags, *(tags or [])])
    now_iso = datetime.now(timezone.utc).isoformat()

    cur = conn.execute(
        """
        INSERT INTO core_clips (
            url, domain, title, excerpt, image_url, note,
            clip_type, suggested_app, tags_json, routed_to, routed_ref,
            archived, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', '', 0, ?, ?)
        """,
        (
            clean_url,
            domain,
            clean_title,
            excerpt,
            image_url,
            clean_note,
            clip_type,
            suggested_app,
            json.dumps(merged_tags),
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM core_clips WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    assert row is not None
    try:
        from .metis_mnemosyne import record_activity

        record_activity(
            conn,
            app_id=suggested_app or "clips",
            kind="clip",
            title=f"Clipped: {clean_title[:90]}",
            detail=domain,
            action_hash="#/reel/inbox" if suggested_app == "reel" else "",
            dedupe_minutes=2,
        )
    except Exception:
        pass
    return _row_to_clip(row)


def get_clip(conn: sqlite3.Connection, clip_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM core_clips WHERE id = ?", (int(clip_id),)).fetchone()
    return _row_to_clip(row) if row is not None else None


def list_clips(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    app: str = "",
    archived: bool = False,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    clauses = ["archived = ?"]
    params: List[Any] = [1 if archived else 0]
    clean_app = (app or "").strip().lower()
    if clean_app and clean_app != "all":
        clauses.append("suggested_app = ?")
        params.append(clean_app)
    clean_q = (query or "").strip().lower()
    if clean_q:
        like_q = f"%{clean_q}%"
        clauses.append(
            "(LOWER(title) LIKE ? OR LOWER(url) LIKE ? OR LOWER(note) LIKE ? OR LOWER(excerpt) LIKE ? OR LOWER(tags_json) LIKE ?)"
        )
        params.extend([like_q, like_q, like_q, like_q, like_q])
    safe_limit = max(1, min(200, int(limit)))
    params.append(safe_limit)
    rows = conn.execute(
        f"""
        SELECT * FROM core_clips
        WHERE {' AND '.join(clauses)}
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [_row_to_clip(r) for r in rows]


def update_clip(
    conn: sqlite3.Connection,
    clip_id: int,
    *,
    note: Optional[str] = None,
    tags: Optional[List[str]] = None,
    archived: Optional[bool] = None,
    title: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    existing = conn.execute("SELECT id FROM core_clips WHERE id = ?", (int(clip_id),)).fetchone()
    if existing is None:
        return None
    sets: List[str] = []
    params: List[Any] = []
    if note is not None:
        sets.append("note = ?")
        params.append(str(note).strip()[:4000])
    if title is not None:
        clean_title = str(title).strip()[:240]
        if clean_title:
            sets.append("title = ?")
            params.append(clean_title)
    if tags is not None:
        sets.append("tags_json = ?")
        params.append(json.dumps(_normalize_tags(tags)))
    if archived is not None:
        sets.append("archived = ?")
        params.append(1 if archived else 0)
    if not sets:
        return get_clip(conn, clip_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    sets.append("updated_at = ?")
    params.append(now_iso)
    params.append(int(clip_id))
    conn.execute(f"UPDATE core_clips SET {', '.join(sets)} WHERE id = ?", params)
    conn.commit()
    return get_clip(conn, clip_id)


def delete_clip(conn: sqlite3.Connection, clip_id: int) -> bool:
    cur = conn.execute("DELETE FROM core_clips WHERE id = ?", (int(clip_id),))
    conn.commit()
    return cur.rowcount > 0


def route_clip_to_app(
    conn: sqlite3.Connection,
    clip_id: int,
    target_app: str,
    *,
    dossier_id: Optional[int] = None,
) -> Dict[str, Any]:
    clip = get_clip(conn, clip_id)
    if clip is None:
        raise ValueError(f"Clip #{clip_id} not found.")

    dest = (target_app or "").strip().lower()
    if dest not in VALID_ROUTE_TARGETS:
        raise ValueError(f"Unsupported route target '{target_app}'.")

    routed_ref = ""
    navigate_hash = "#/"
    prefill_url = ""
    prefill_query = ""
    message = ""

    if dest == "metis":
        from . import metis_db

        parts = [p for p in (clip["url"], clip["excerpt"], clip["note"]) if p]
        content = "\n\n".join(parts) or clip["title"]
        mem = metis_db.create_memory(
            conn,
            category="reference",
            title=clip["title"][:120],
            content=content[:2000],
            importance=3,
            pinned=False,
            source="clip_stash",
        )
        routed_ref = f"memory:{mem['id']}"
        message = f"Saved to Metis memory #{mem['id']}."
    elif dest == "sitroom":
        from ..apps.sitroom import dossiers as sitroom_dossiers

        target_case_id = int(dossier_id) if dossier_id else 0
        if target_case_id <= 0:
            case_obj = sitroom_dossiers.create_case(
                conn,
                title=clip["title"][:120],
                theater="global",
                summary=clip["excerpt"][:400] or clip["note"][:400],
            )
            target_case_id = int(case_obj["id"])
        item = sitroom_dossiers.add_case_item(
            conn,
            target_case_id,
            {
                "item_type": "article" if clip["url"] else "note",
                "title": clip["title"],
                "subtitle": clip["excerpt"][:400],
                "url": clip["url"],
                "source": clip["domain"] or "clip_stash",
                "analyst_note": clip["note"],
            },
        )
        routed_ref = f"case:{target_case_id}:item:{item['id']}"
        navigate_hash = "#/sitroom/desk"
        message = f"Added to Briefcase dossier #{target_case_id}."
    elif dest == "chef":
        routed_ref = clip["url"] or "chef_import"
        navigate_hash = "#/chef/import"
        prefill_url = clip["url"]
        message = "Opened Chef Import with URL ready." if prefill_url else "Opened Chef Import."
    elif dest == "stocks":
        routed_ref = clip["url"] or "stocks_news"
        navigate_hash = "#/news"
        prefill_url = clip["url"]
        message = "Sent to Alpha Media Coverage."
    elif dest == "watchroom":
        routed_ref = clip["title"]
        navigate_hash = "#/watchroom/discover"
        prefill_query = clip["title"]
        message = "Sent to Tube Discover."
    elif dest == "sidequest":
        routed_ref = clip["title"]
        navigate_hash = "#/sidequest/hub"
        prefill_query = clip["title"]
        message = "Sent to Sidequest Hub."
    elif dest == "trips":
        routed_ref = clip["title"]
        navigate_hash = "#/trips/discover"
        prefill_query = clip["title"]
        message = "Sent to Wayfinder Discover."

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE core_clips SET routed_to = ?, routed_ref = ?, updated_at = ? WHERE id = ?",
        (dest, routed_ref, now_iso, int(clip_id)),
    )
    conn.commit()
    updated = get_clip(conn, clip_id)
    assert updated is not None
    return {
        "clip": updated,
        "navigate_hash": navigate_hash,
        "prefill_url": prefill_url,
        "prefill_query": prefill_query,
        "message": message,
    }
