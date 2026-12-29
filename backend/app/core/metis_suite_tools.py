"""Cross-suite all-arounder tool executors for Metis.

Connects Metis cleanly to:
  - Atlas Scraper & Intel Gateway (:8004): Deep Research, /llms.txt Discovery, RSSHub feeds
  - Atlas Homelab & 4090 Ops (:3000): GPU/VRAM, services, backups, LLM monitor
  - CogWorks (:8001): SRS flashcards, due cards, notes, dossiers
  - Dude Page (:8002): BGG board games, gaming/gear lists, news/sports/feeds (with local JSON fallback)
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

ATLAS_BASE_URL = "http://127.0.0.1:3000"
SCRAPER_BASE_URL = "http://127.0.0.1:8004"
COGWORKS_BASE_URL = "http://127.0.0.1:8001"
DUDE_BASE_URL = "http://127.0.0.1:8002"
_DUDE_HOME = Path.home() / "dude-page"


def _get_json(url: str, *, timeout: float = 5.0, params: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Any], Optional[str]]:
    try:
        resp = requests.get(url, params=params, timeout=timeout)
        if resp.status_code >= 400:
            return None, f"HTTP {resp.status_code} from {url}"
        return resp.json(), None
    except Exception as exc:
        return None, str(exc)[:180]


def _post_json(url: str, payload: Dict[str, Any], *, timeout: float = 120.0) -> Tuple[Optional[Any], Optional[str]]:
    try:
        resp = requests.post(url, json=payload, timeout=timeout)
        if resp.status_code >= 400:
            return None, f"HTTP {resp.status_code}: {resp.text[:220]}"
        return resp.json(), None
    except Exception as exc:
        return None, str(exc)[:180]


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _parse_feed_xml(xml_text: str, limit: int = 10) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    if not xml_text or "<" not in xml_text:
        return items
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items

    for elem in root.iter():
        tag = _strip_ns(elem.tag)
        if tag not in ("item", "entry"):
            continue
        title = ""
        link = ""
        pub = ""
        desc = ""
        for child in elem:
            ctag = _strip_ns(child.tag)
            text = (child.text or "").strip()
            if ctag == "title" and not title:
                title = text
            elif ctag == "link" and not link:
                link = text or str(child.attrib.get("href") or "").strip()
            elif ctag in ("pubdate", "published", "updated") and not pub:
                pub = text
            elif ctag in ("description", "summary", "content") and not desc:
                desc = text[:320]
        if title or link:
            items.append({"title": title[:180], "link": link, "published": pub[:64], "summary": desc})
        if len(items) >= limit:
            break
    return items


def exec_deep_research_web(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    query = str(args.get("query") or "").strip()
    if not query:
        return {"error": "query is required."}, "Missing query"
    depth = str(args.get("depth") or "standard").strip().lower()
    if depth not in ("quick", "standard", "deep"):
        depth = "standard"
    focus = str(args.get("focus") or "general").strip().lower()
    domains_raw = args.get("domains")
    domains: Optional[List[str]] = None
    if isinstance(domains_raw, list):
        domains = [str(d).strip() for d in domains_raw if str(d).strip()]
    elif isinstance(domains_raw, str) and domains_raw.strip():
        domains = [d.strip() for d in domains_raw.split(",") if d.strip()]

    payload: Dict[str, Any] = {
        "query": query,
        "depth": depth,
        "focus": focus,
        "appName": "metis",
    }
    if domains:
        payload["domains"] = domains

    data, err = _post_json(f"{SCRAPER_BASE_URL}/v2/research", payload, timeout=180.0)
    if err or not isinstance(data, dict):
        return {"error": f"Atlas Deep Research (:8004) unavailable: {err}"}, "Deep Research unavailable"
    sources = data.get("sources") or []
    return data, f"Deep research ({depth}): {len(sources)} source(s) synthesized"


def exec_discover_website(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    url = str(args.get("url") or args.get("domain") or "").strip()
    if not url:
        return {"error": "url or domain is required."}, "Missing URL"
    max_urls = max(1, min(120, int(args.get("max_urls") or 40)))
    data, err = _post_json(
        f"{SCRAPER_BASE_URL}/v1/discover",
        {"url": url, "max_urls": max_urls, "app_name": "metis"},
        timeout=30.0,
    )
    if err or not isinstance(data, dict):
        return {"error": f"Site discovery (:8004) failed: {err}"}, "Site discovery failed"
    summary_bits = []
    if data.get("has_llms_txt"):
        summary_bits.append("llms.txt")
    if data.get("has_sitemap"):
        summary_bits.append("sitemap")
    tag = "+".join(summary_bits) if summary_bits else "no manifests"
    return {
        "origin": data.get("origin"),
        "has_llms_txt": data.get("has_llms_txt"),
        "llms_title": data.get("llms_title"),
        "llms_summary": data.get("llms_summary"),
        "has_llms_full_txt": data.get("has_llms_full_txt"),
        "has_sitemap": data.get("has_sitemap"),
        "links": (data.get("links") or [])[:40],
        "llms_preview": str(data.get("llms_preview") or "")[:3500],
    }, f"Discovered {data.get('origin') or url} ({tag}, {len(data.get('links') or [])} links)"


def exec_read_rsshub_feed(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    import re as _re

    feed_path = str(args.get("feed_path") or "").strip().lstrip("/")
    if not feed_path:
        return {"error": "feed_path is required (e.g. 'hackernews/best' or 'bbc/world')."}, "Missing feed_path"
    if (
        ".." in feed_path
        or "?" in feed_path
        or "#" in feed_path
        or "\\" in feed_path
        or not _re.fullmatch(r"[A-Za-z0-9/_.-]+", feed_path)
    ):
        return {"error": "Invalid feed_path characters."}, "Invalid feed_path"
    limit = max(1, min(20, int(args.get("limit") or 10)))
    try:
        resp = requests.get(
            f"{SCRAPER_BASE_URL}/v1/feeds/{feed_path}",
            params={"app_name": "metis"},
            timeout=20.0,
        )
        resp.encoding = "utf-8"
        if resp.status_code >= 400:
            return {"error": f"RSSHub feed returned HTTP {resp.status_code}: {resp.text[:180]}"}, "Feed error"
        items = _parse_feed_xml(resp.text, limit=limit)
        cache_hdr = resp.headers.get("X-Atlas-Cache", "")
        return {
            "feed_path": feed_path,
            "cached": cache_hdr.upper() == "HIT",
            "item_count": len(items),
            "items": items,
        }, f"Read feed '{feed_path}' ({len(items)} items)"
    except Exception as exc:
        return {"error": f"RSSHub proxy (:8004) unreachable: {exc}"}, "RSSHub unreachable"


def exec_query_atlas_homelab(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    section = str(args.get("section") or "overview").strip().lower()
    out: Dict[str, Any] = {"section": section}
    errors: List[str] = []

    if section in ("overview", "gpu"):
        gpu, err = _get_json(f"{ATLAS_BASE_URL}/api/gpu/status", timeout=3.0)
        if gpu:
            out["gpu"] = gpu
        elif err:
            errors.append(f"gpu: {err}")

    if section in ("overview", "services", "backups"):
        svc, err = _get_json(f"{ATLAS_BASE_URL}/api/suite/services", timeout=4.0)
        if svc:
            if section == "backups":
                out["backups"] = svc.get("backups")
            else:
                out["services"] = svc.get("services")
                out["backups"] = svc.get("backups")
        elif err:
            errors.append(f"services: {err}")

    if section in ("overview", "monitor"):
        mon, err = _get_json(f"{ATLAS_BASE_URL}/api/monitor/summary", timeout=3.0)
        if mon:
            out["monitor"] = mon
        elif err:
            errors.append(f"monitor: {err}")

    if section in ("overview", "scraper"):
        scr, err = _get_json(f"{ATLAS_BASE_URL}/api/suite/scraper?hours=24", timeout=3.0)
        if scr:
            out["scraper"] = scr
        elif err:
            errors.append(f"scraper: {err}")

    if errors:
        out["warnings"] = errors
    if len(out) <= 2 and errors:
        return out, "Atlas homelab unreachable"
    return out, f"Checked Atlas homelab ({section})"


def exec_query_cogworks(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    section = str(args.get("section") or "overview").strip().lower()
    out: Dict[str, Any] = {"section": section}
    errors: List[str] = []

    if section in ("overview", "srs", "due_cards"):
        srs, err = _get_json(f"{COGWORKS_BASE_URL}/api/srs/summary", timeout=3.5)
        if srs:
            out["srs_summary"] = srs
        elif err:
            errors.append(f"srs_summary: {err}")

    if section in ("overview", "due_cards"):
        due, err = _get_json(f"{COGWORKS_BASE_URL}/api/study/due", timeout=3.5)
        if due:
            if isinstance(due, dict) and isinstance(due.get("cards"), list):
                out["due_cards"] = due["cards"][:10]
            elif isinstance(due, list):
                out["due_cards"] = due[:10]
            else:
                out["due"] = due
        elif err:
            errors.append(f"study_due: {err}")

    if section in ("overview", "notes"):
        notes, err = _get_json(f"{COGWORKS_BASE_URL}/api/codex/notes", timeout=3.5)
        if notes:
            arr = notes.get("notes") if isinstance(notes, dict) else notes
            out["notes"] = arr[:12] if isinstance(arr, list) else notes
        elif err:
            errors.append(f"notes: {err}")

    if section in ("overview", "dossiers"):
        dos, err = _get_json(f"{COGWORKS_BASE_URL}/api/factories/deepdive/dossiers", timeout=3.5)
        if dos:
            arr = dos.get("dossiers") if isinstance(dos, dict) else dos
            out["dossiers"] = arr[:12] if isinstance(arr, list) else dos
        elif err:
            errors.append(f"dossiers: {err}")

    if errors:
        out["warnings"] = errors
    if len(out) <= 2 and errors:
        return out, "CogWorks (:8001) unreachable"
    return out, f"Checked CogWorks ({section})"


def _read_local_dude_json(filename: str) -> Optional[Any]:
    path = _DUDE_HOME / filename
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def exec_query_dude_page(args: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    section = str(args.get("section") or "boardgames").strip().lower()
    endpoint_map = {
        "boardgames": "/api/boardgames",
        "bgg": "/api/boardgames",
        "gaming": "/api/gaming",
        "gear": "/api/gear",
        "news": "/api/news",
        "sports": "/api/sports",
        "feeds": "/api/feeds",
    }
    ep = endpoint_map.get(section, "/api/boardgames")
    data, err = _get_json(f"{DUDE_BASE_URL}{ep}", timeout=3.5)
    if data is not None:
        return {"section": section, "source": "api", "data": _trim_payload(data)}, f"Checked Dude Page ({section})"

    # Fallback to local JSON files for BGG / gaming / gear if :8002 is unreachable
    fallback_file = {
        "boardgames": ".dude-bgg.json",
        "bgg": ".dude-bgg.json",
        "gaming": ".dude-gaming.json",
        "gear": ".dude-gear.json",
    }.get(section)
    if fallback_file:
        local = _read_local_dude_json(fallback_file)
        if local is not None:
            return {"section": section, "source": "local_json", "data": _trim_payload(local)}, f"Read Dude Page {fallback_file}"
    return {"error": f"Dude Page (:8002) unavailable: {err}"}, "Dude Page unreachable"


def _trim_payload(val: Any) -> Any:
    if isinstance(val, list):
        return val[:20]
    if isinstance(val, dict):
        out: Dict[str, Any] = {}
        for k, v in list(val.items())[:20]:
            out[k] = v[:20] if isinstance(v, list) else v
        return out
    return val


def collect_cross_suite_brief_signals() -> Dict[str, Any]:
    """Quick, non-fatal cross-suite pulse for Morning / Day Wrap briefings."""
    summary: Dict[str, Any] = {}
    gpu, _ = _get_json(f"{ATLAS_BASE_URL}/api/gpu/status", timeout=1.5)
    if isinstance(gpu, dict):
        temp = gpu.get("temperature_c") or gpu.get("gpu_temp_c")
        if temp is None and isinstance(gpu.get("gpu"), dict):
            temp = gpu["gpu"].get("temperature_c")
        summary["gpu_temp_c"] = temp

    svc, _ = _get_json(f"{ATLAS_BASE_URL}/api/suite/services", timeout=1.5)
    if isinstance(svc, dict) and isinstance(svc.get("services"), list):
        offline = [s.get("label") or s.get("id") for s in svc["services"] if not s.get("reachable")]
        summary["offline_services"] = offline[:6]
        summary["online_count"] = sum(1 for s in svc["services"] if s.get("reachable"))

    srs, _ = _get_json(f"{COGWORKS_BASE_URL}/api/srs/summary", timeout=1.5)
    if isinstance(srs, dict):
        due = srs.get("due_today") or srs.get("due_count") or srs.get("due")
        if due is not None:
            summary["cogworks_due_cards"] = int(due)
    return summary
