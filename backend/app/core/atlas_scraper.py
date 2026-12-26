from __future__ import annotations

import os
from typing import Any, Dict, Optional

import requests


def get_atlas_scraper_url() -> str:
    """Return configured local Atlas Scraper gateway URL (e.g. http://127.0.0.1:8004), or ''."""
    return os.environ.get("ATLAS_SCRAPER_URL", "").strip().rstrip("/")


def fetch_via_atlas_scraper(
    url: str,
    *,
    include_html: bool = True,
    only_main_content: bool = False,
    timeout: int = 20,
) -> Optional[Dict[str, Any]]:
    """Fetch a URL through the local Atlas Scraper gateway (curl_cffi + Chrome fallback).

    Returns None silently when unconfigured, in CREDENZA_TESTING mode, or unreachable.
    """
    base = get_atlas_scraper_url()
    if not base or os.environ.get("CREDENZA_TESTING") == "1":
        return None
    clean_url = (url or "").strip()
    if not clean_url:
        return None
    formats = ["markdown", "html"] if include_html else ["markdown"]
    try:
        resp = requests.post(
            f"{base}/v2/scrape",
            json={
                "url": clean_url,
                "formats": formats,
                "onlyMainContent": bool(only_main_content),
                "appName": "credenza",
            },
            timeout=timeout,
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
    if not markdown and not html_out:
        return None
    return {
        "url": str(meta.get("sourceURL") or clean_url),
        "title": str(meta.get("title") or "").strip(),
        "description": str(meta.get("description") or "").strip(),
        "markdown": markdown,
        "html": html_out,
        "json_ld": data.get("jsonLd"),
        "status_code": int(meta.get("statusCode") or 200),
        "source": "atlas-scraper",
    }


def get_atlas_scraper_health() -> Dict[str, Any]:
    """Probe the local Atlas Scraper gateway health endpoint."""
    base = get_atlas_scraper_url()
    if not base:
        return {
            "configured": False,
            "url": "",
            "reachable": False,
            "chrome_available": False,
            "searxng_reachable": False,
            "rsshub_reachable": False,
        }
    try:
        resp = requests.get(f"{base}/api/health", timeout=2.0)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return {
                "configured": True,
                "url": base,
                "reachable": False,
                "chrome_available": False,
                "searxng_reachable": False,
                "rsshub_reachable": False,
            }
        data = resp.json() if isinstance(resp.json(), dict) else {}
        return {
            "configured": True,
            "url": base,
            "reachable": str(data.get("status") or "").lower() == "ok",
            "chrome_available": bool(data.get("chrome_available", False)),
            "searxng_reachable": bool(data.get("searxng_reachable", False)),
            "rsshub_reachable": bool(data.get("rsshub_reachable", False)),
        }
    except Exception:
        return {
            "configured": True,
            "url": base,
            "reachable": False,
            "chrome_available": False,
            "searxng_reachable": False,
            "rsshub_reachable": False,
        }
