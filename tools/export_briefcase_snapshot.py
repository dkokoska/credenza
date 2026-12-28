#!/usr/bin/env python3
"""Export a strictly sanitized, read-only public OSINT snapshot from briefcase.db.

Designed for Tier 3 hybrid hosting on intelbriefs.com:
- Reads ONLY allowlisted public cache entries from `sitroom_snapshot_cache`.
- Never reads settings, watch rules, dossiers, local watch config, Metis, Gmail, or user tables.
- Strips HTML, validates http(s) URLs, truncates prose fields, redacts accidental emails/LAN IPs
  in upstream RSS text, and runs a final secret/PII audit before emitting JSON.
- Optionally uploads the resulting JSON to Vercel Blob (`--upload-blob`) using
  `BRIEFCASE_BLOB_READ_WRITE_TOKEN` from the environment or `.env`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import html
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.apps.sitroom.theaters import STRATEGIC_SITES, THEATERS

DEFAULT_DB_PATH = BACKEND_DIR / "briefcase.db"

ALLOWLISTED_CACHE_KEYS: Tuple[str, ...] = (
    "rss_articles",
    "telemetry:hazards",
    "market_proxies",
    "polymarket_markets",
    "telemetry:federal_register",
    "telemetry:ioda_outages",
    "crosscheck_external_v1",
    "domestic_ground_truth_v1",
    "domestic_directives_v1",
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PRIVATE_IP_RE = re.compile(
    r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b"
)
_HOME_PATH_RE = re.compile(r"(?:/home/[A-Za-z0-9._-]+|C:\\Users\\[A-Za-z0-9._-]+)", re.IGNORECASE)
_SECRET_RE = re.compile(
    r"AIza[0-9A-Za-z_-]{20,}|"
    r"sk-[0-9A-Za-z]{20,}|"
    r"ghp_[0-9A-Za-z]{20,}|"
    r"github_pat_[0-9A-Za-z_]{20,}|"
    r"vercel_blob_rw_[0-9A-Za-z_-]{16,}|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
)


def _clean_text(value: Any, max_len: int = 240) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = _HTML_TAG_RE.sub(" ", text)
    text = _EMAIL_RE.sub("[redacted]", text)
    text = _PRIVATE_IP_RE.sub("[redacted]", text)
    text = _HOME_PATH_RE.sub("[redacted]", text)
    text = _SECRET_RE.sub("[redacted]", text)
    text = _WS_RE.sub(" ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def _safe_url(value: Any) -> str:
    if not value:
        return ""
    raw = str(value).strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    if _PRIVATE_IP_RE.search(parsed.netloc):
        return ""
    return raw


def _safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_iso(ts: Any) -> Optional[datetime]:
    if not ts:
        return None
    raw = str(ts).strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _score_to_alert_level(score: int) -> str:
    if score >= 80:
        return "CRITICAL"
    if score >= 62:
        return "HIGH"
    if score >= 45:
        return "ELEVATED"
    if score >= 28:
        return "WATCH"
    return "CALM"


def _load_allowlisted_cache(db_path: Path) -> Dict[str, Tuple[Any, str]]:
    if not db_path.exists():
        raise FileNotFoundError(f"Briefcase database not found: {db_path}")
    uri = f"file:{urllib.parse.quote(str(db_path.resolve()))}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        placeholders = ",".join("?" for _ in ALLOWLISTED_CACHE_KEYS)
        rows = conn.execute(
            f"SELECT cache_key, payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key IN ({placeholders})",
            ALLOWLISTED_CACHE_KEYS,
        ).fetchall()
    finally:
        conn.close()

    out: Dict[str, Tuple[Any, str]] = {}
    for cache_key, payload_json, updated_at in rows:
        try:
            out[str(cache_key)] = (json.loads(payload_json), str(updated_at or ""))
        except (TypeError, ValueError):
            continue
    return out


def _sanitize_articles(raw_entry: Any, limit: int = 60) -> List[Dict[str, Any]]:
    raw_list: List[Any] = []
    if isinstance(raw_entry, dict) and isinstance(raw_entry.get("articles"), list):
        raw_list = raw_entry["articles"]
    elif isinstance(raw_entry, list):
        raw_list = raw_entry

    cleaned: List[Dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title"), 200)
        if not title:
            continue
        link = _safe_url(item.get("link") or item.get("url"))
        cleaned.append(
            {
                "id": _clean_text(item.get("id") or f"art_{len(cleaned) + 1}", 64),
                "title": title,
                "link": link,
                "summary": _clean_text(item.get("summary"), 240),
                "published_at": _clean_text(item.get("published_at"), 64),
                "publisher": _clean_text(item.get("publisher") or item.get("source") or "Public Wire", 80),
                "theater": _clean_text(item.get("theater") or "global", 40).lower(),
                "category": _clean_text(item.get("category") or "general", 40).lower(),
                "severity": _clean_text(item.get("severity") or "moderate", 24).lower(),
                "severity_score": max(0, min(100, _safe_int(item.get("severity_score"), 40))),
                "location_name": _clean_text(item.get("location_name") or "", 80),
                "lat": _safe_float(item.get("lat")),
                "lng": _safe_float(item.get("lng") if item.get("lng") is not None else item.get("lon")),
            }
        )

    cleaned.sort(
        key=lambda a: (
            _parse_iso(a.get("published_at")) or datetime(1970, 1, 1, tzinfo=timezone.utc),
            a.get("severity_score", 0),
        ),
        reverse=True,
    )
    return cleaned[:limit]


def _sanitize_hazards_and_sw(raw_entry: Any, limit: int = 40) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    hazards_out: List[Dict[str, Any]] = []
    sw_raw: Dict[str, Any] = {}
    if isinstance(raw_entry, dict):
        if isinstance(raw_entry.get("hazards"), list):
            for h in raw_entry["hazards"][:limit]:
                if not isinstance(h, dict):
                    continue
                hazards_out.append(
                    {
                        "id": _clean_text(h.get("id") or f"hz_{len(hazards_out) + 1}", 64),
                        "kind": _clean_text(h.get("kind") or "hazard", 32),
                        "title": _clean_text(h.get("title"), 180),
                        "category": _clean_text(h.get("category") or "Hazard", 48),
                        "severity": _clean_text(h.get("severity") or "moderate", 24).lower(),
                        "magnitude": _safe_float(h.get("magnitude")),
                        "depth_km": _safe_float(h.get("depth_km")),
                        "lat": _safe_float(h.get("lat")),
                        "lon": _safe_float(h.get("lon") if h.get("lon") is not None else h.get("lng")),
                        "tsunami": bool(h.get("tsunami", False)),
                        "fab_zone_risk": bool(h.get("fab_zone_risk", False)),
                        "fab_zone_name": _clean_text(h.get("fab_zone_name") or "", 80) or None,
                        "theater": _clean_text(h.get("theater") or "global", 40).lower(),
                        "occurred_at": _clean_text(h.get("occurred_at"), 64),
                        "url": _safe_url(h.get("url")),
                    }
                )
        if isinstance(raw_entry.get("space_weather"), dict):
            sw_raw = raw_entry["space_weather"]

    alerts_out: List[Dict[str, Any]] = []
    for al in (sw_raw.get("alerts") or [])[:3]:
        if not isinstance(al, dict):
            continue
        alerts_out.append(
            {
                "product_id": _clean_text(al.get("product_id"), 48),
                "issue_datetime": _clean_text(al.get("issue_datetime"), 64),
                "message": _clean_text(al.get("message"), 200),
            }
        )

    space_weather = {
        "kp_index": _safe_float(sw_raw.get("kp_index")),
        "kp_max_24h": _safe_float(sw_raw.get("kp_max_24h")),
        "kp_time": _clean_text(sw_raw.get("kp_time"), 64),
        "storm_scale": _clean_text(sw_raw.get("storm_scale") or "G0", 16),
        "storm_label": _clean_text(sw_raw.get("storm_label") or "Quiet", 64),
        "alerts": alerts_out,
    }
    return hazards_out, space_weather


def _sanitize_market_proxies(raw_entry: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_entry, list):
        return []
    out: List[Dict[str, Any]] = []
    for m in raw_entry[:24]:
        if not isinstance(m, dict):
            continue
        symbol = _clean_text(m.get("symbol"), 24)
        if not symbol:
            continue
        theaters = [
            _clean_text(t, 40).lower()
            for t in (m.get("theaters") or [])
            if isinstance(t, str) and t.strip()
        ][:8]
        out.append(
            {
                "symbol": symbol,
                "name": _clean_text(m.get("name") or symbol, 80),
                "group": _clean_text(m.get("group") or "Market", 40),
                "theaters": theaters,
                "price": _safe_float(m.get("price")),
                "change_pct": _safe_float(m.get("change_pct")),
            }
        )
    return out


def _sanitize_prediction_markets(raw_entry: Any, limit: int = 24) -> List[Dict[str, Any]]:
    if not isinstance(raw_entry, list):
        return []
    out: List[Dict[str, Any]] = []
    for m in raw_entry:
        if not isinstance(m, dict):
            continue
        title = _clean_text(m.get("title") or m.get("question"), 180)
        if not title:
            continue
        out.append(
            {
                "id": _clean_text(m.get("id") or f"pm_{len(out) + 1}", 64),
                "event_id": _clean_text(m.get("event_id"), 64),
                "slug": _clean_text(m.get("slug"), 120),
                "title": title,
                "question": _clean_text(m.get("question") or title, 200),
                "outcome_label": _clean_text(m.get("outcome_label") or "", 80),
                "theater": _clean_text(m.get("theater") or "global", 40).lower(),
                "yes_prob": _safe_float(m.get("yes_prob"), 0.0),
                "change_24h_pts": _safe_float(m.get("change_24h_pts"), 0.0),
                "volume_24h": _safe_float(m.get("volume_24h"), 0.0),
                "total_volume": _safe_float(m.get("total_volume"), 0.0),
                "liquidity": _safe_float(m.get("liquidity"), 0.0),
                "url": _safe_url(m.get("url")),
                "source": _clean_text(m.get("source") or "Polymarket", 48),
            }
        )
    out.sort(key=lambda x: (abs(x.get("change_24h_pts") or 0.0), x.get("volume_24h") or 0.0), reverse=True)
    return out[:limit]


def _sanitize_federal_register(raw_entry: Any, limit: int = 15) -> List[Dict[str, Any]]:
    docs: List[Any] = []
    if isinstance(raw_entry, dict) and isinstance(raw_entry.get("documents"), list):
        docs = raw_entry["documents"]
    elif isinstance(raw_entry, list):
        docs = raw_entry

    out: List[Dict[str, Any]] = []
    for d in docs[:limit]:
        if not isinstance(d, dict):
            continue
        title = _clean_text(d.get("title"), 200)
        if not title:
            continue
        agencies = [_clean_text(a, 80) for a in (d.get("agencies") or [])[:4] if a]
        out.append(
            {
                "document_number": _clean_text(d.get("document_number"), 48),
                "title": title,
                "doc_type": _clean_text(d.get("doc_type") or "Notice", 40),
                "category": _clean_text(d.get("category") or "policy", 48),
                "agencies": agencies,
                "abstract": _clean_text(d.get("abstract"), 240),
                "publication_date": _clean_text(d.get("publication_date"), 32),
                "url": _safe_url(d.get("url") or d.get("html_url")),
            }
        )
    return out


def _sanitize_outages(raw_entry: Any, limit: int = 12) -> List[Dict[str, Any]]:
    alerts = raw_entry.get("alerts", []) if isinstance(raw_entry, dict) else (raw_entry if isinstance(raw_entry, list) else [])
    out: List[Dict[str, Any]] = []
    for a in alerts[:limit]:
        if not isinstance(a, dict):
            continue
        out.append(
            {
                "id": _clean_text(a.get("id") or f"out_{len(out) + 1}", 64),
                "country_code": _clean_text(a.get("country_code"), 8).upper(),
                "country_name": _clean_text(a.get("country_name"), 64),
                "theater": _clean_text(a.get("theater") or "global", 40).lower(),
                "datasource": _clean_text(a.get("datasource"), 40),
                "level": _clean_text(a.get("level") or "warning", 24).lower(),
                "condition": _clean_text(a.get("condition"), 40),
                "value": _safe_float(a.get("value")),
                "history_value": _safe_float(a.get("history_value")),
                "detected_at": _clean_text(a.get("detected_at"), 64),
            }
        )
    return out


def _sanitize_crosscheck_summary(raw_entry: Any) -> Dict[str, Any]:
    if not isinstance(raw_entry, dict):
        return {
            "cisa_kev": {"recent_14d_count": 0, "ransomware_14d_count": 0, "total_count": 0, "recent_items": []},
            "state_dept_level4_count": 0,
            "gdacs_count": 0,
            "reliefweb_count": 0,
        }
    kev_raw = raw_entry.get("cisa_kev") if isinstance(raw_entry.get("cisa_kev"), dict) else {}
    recent_items: List[Dict[str, Any]] = []
    for it in (kev_raw.get("recent_items") or [])[:8]:
        if not isinstance(it, dict):
            continue
        recent_items.append(
            {
                "cve_id": _clean_text(it.get("cve_id"), 40),
                "vendor": _clean_text(it.get("vendor"), 64),
                "product": _clean_text(it.get("product"), 80),
                "date_added": _clean_text(it.get("date_added"), 32),
            }
        )
    state_dept = raw_entry.get("state_dept") if isinstance(raw_entry.get("state_dept"), list) else []
    lvl4 = sum(1 for row in state_dept if isinstance(row, dict) and _safe_int(row.get("level"), 0) >= 4)
    gdacs = raw_entry.get("gdacs") if isinstance(raw_entry.get("gdacs"), list) else []
    reliefweb = raw_entry.get("reliefweb") if isinstance(raw_entry.get("reliefweb"), list) else []
    return {
        "cisa_kev": {
            "recent_14d_count": _safe_int(kev_raw.get("recent_14d_count"), 0),
            "ransomware_14d_count": _safe_int(kev_raw.get("ransomware_14d_count"), 0),
            "total_count": _safe_int(kev_raw.get("total_count"), 0),
            "recent_items": recent_items,
        },
        "state_dept_level4_count": lvl4,
        "gdacs_count": len(gdacs),
        "reliefweb_count": len(reliefweb),
    }


def _sanitize_domestic_ground_truth(raw_entry: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw_entry, dict):
        return None
    events_out: List[Dict[str, Any]] = []
    for ev in (raw_entry.get("events") or [])[:25]:
        if not isinstance(ev, dict):
            continue
        events_out.append(
            {
                "id": _clean_text(ev.get("id") or f"us_{len(events_out) + 1}", 64),
                "title": _clean_text(ev.get("title"), 180),
                "category": _clean_text(ev.get("category") or "general", 48),
                "severity": _clean_text(ev.get("severity") or "moderate", 24).lower(),
                "severity_score": max(0, min(100, _safe_int(ev.get("severity_score"), 30))),
                "lat": _safe_float(ev.get("lat")),
                "lng": _safe_float(ev.get("lng") if ev.get("lng") is not None else ev.get("lon")),
                "city": _clean_text(ev.get("city"), 64),
                "state": _clean_text(ev.get("state"), 32),
                "actors": [_clean_text(a, 64) for a in (ev.get("actors") or [])[:4] if a],
                "source": _clean_text(ev.get("source"), 64),
                "url": _safe_url(ev.get("url")),
                "published_at": _clean_text(ev.get("published_at"), 64),
                "summary": _clean_text(ev.get("summary"), 220),
                "peaceful": ev.get("peaceful") if isinstance(ev.get("peaceful"), bool) else None,
            }
        )
    top_cities = [
        {
            "city": _clean_text(c.get("city"), 64),
            "state": _clean_text(c.get("state"), 32),
            "total": _safe_int(c.get("total"), 0),
            "peaceful": _safe_int(c.get("peaceful"), 0),
            "intervention": _safe_int(c.get("intervention"), 0),
            "violent": _safe_int(c.get("violent"), 0),
            "lat": _safe_float(c.get("lat")),
            "lng": _safe_float(c.get("lng")),
        }
        for c in (raw_entry.get("top_cities") or [])[:10]
        if isinstance(c, dict)
    ]
    top_actors = [
        {
            "actor": _clean_text(a.get("actor"), 80),
            "count": _safe_int(a.get("count"), 0),
            "violent_count": _safe_int(a.get("violent_count"), 0),
            "sources": [_clean_text(s, 48) for s in (a.get("sources") or [])[:3] if s],
        }
        for a in (raw_entry.get("top_actors") or [])[:8]
        if isinstance(a, dict)
    ]
    daily_series = [
        {
            "date": _clean_text(d.get("date"), 24),
            "verified_events": _safe_int(d.get("verified_events"), 0),
            "violent_events": _safe_int(d.get("violent_events"), 0),
            "baseline_avg": _safe_float(d.get("baseline_avg"), 0.0),
            "chatter_volume": _safe_int(d.get("chatter_volume"), 0),
        }
        for d in (raw_entry.get("daily_series") or [])[-14:]
        if isinstance(d, dict)
    ]
    fema_raw = raw_entry.get("fema_summary") if isinstance(raw_entry.get("fema_summary"), dict) else {}
    ntas_raw = raw_entry.get("ntas_status") if isinstance(raw_entry.get("ntas_status"), dict) else {}
    cisa_raw = raw_entry.get("cisa_ics_summary") if isinstance(raw_entry.get("cisa_ics_summary"), dict) else {}
    return {
        "ground_truth_index": max(0, min(100, _safe_int(raw_entry.get("ground_truth_index"), 0))),
        "events_7d": _safe_int(raw_entry.get("events_7d"), 0),
        "events_30d": _safe_int(raw_entry.get("events_30d"), 0),
        "baseline_weekly_avg_90d": _safe_float(raw_entry.get("baseline_weekly_avg_90d"), 0.0),
        "vs_baseline_pct": _safe_float(raw_entry.get("vs_baseline_pct"), 0.0),
        "peaceful_count": _safe_int(raw_entry.get("peaceful_count"), 0),
        "intervention_count": _safe_int(raw_entry.get("intervention_count"), 0),
        "violent_count": _safe_int(raw_entry.get("violent_count"), 0),
        "peaceful_pct": _safe_float(raw_entry.get("peaceful_pct"), 0.0),
        "top_cities": top_cities,
        "top_actors": top_actors,
        "daily_series": daily_series,
        "fema_summary": {
            "count_30d": _safe_int(fema_raw.get("count_30d"), 0),
            "count_90d": _safe_int(fema_raw.get("count_90d"), 0),
            "monthly_avg_90d": _safe_float(fema_raw.get("monthly_avg_90d"), 0.0),
            "recent": [],
        },
        "ntas_status": {
            "status": _clean_text(ntas_raw.get("status") or "quiet", 32),
            "active_count": _safe_int(ntas_raw.get("active_count"), 0),
            "level": _clean_text(ntas_raw.get("level") or "Baseline", 48),
            "headline": _clean_text(ntas_raw.get("headline") or "No active elevated NTAS bulletins", 160),
        },
        "cisa_ics_summary": {
            "count_14d": _safe_int(cisa_raw.get("count_14d"), 0),
            "grid_energy_14d": _safe_int(cisa_raw.get("grid_energy_14d"), 0),
            "recent": [
                {
                    "title": _clean_text(it.get("title"), 160),
                    "url": _safe_url(it.get("url")),
                    "published_at": _clean_text(it.get("published_at"), 64),
                    "is_infra": bool(it.get("is_infra", False)),
                    "summary": _clean_text(it.get("summary"), 180),
                }
                for it in (cisa_raw.get("recent") or [])[:5]
                if isinstance(it, dict)
            ],
        },
        "acled_configured": False,
        "sources_status": {"public_snapshot": "ok"},
        "events": events_out,
        "updated_at": _clean_text(raw_entry.get("updated_at"), 64),
    }


def _sanitize_domestic_directives(raw_entry: Any, limit: int = 15) -> List[Dict[str, Any]]:
    raw_list = raw_entry if isinstance(raw_entry, list) else (raw_entry.get("directives", []) if isinstance(raw_entry, dict) else [])
    out: List[Dict[str, Any]] = []
    for d in raw_list[:limit]:
        if not isinstance(d, dict):
            continue
        title = _clean_text(d.get("title"), 180)
        if not title:
            continue
        out.append(
            {
                "id": _clean_text(d.get("id") or f"dir_{len(out) + 1}", 64),
                "title": title,
                "agency_or_source": _clean_text(d.get("agency_or_source"), 80),
                "source_tier": _clean_text(d.get("source_tier") or "primary_agency", 40),
                "tier": _clean_text(d.get("tier") or "standing_policy", 40),
                "threat_vector": _clean_text(d.get("threat_vector"), 80),
                "published_at": _clean_text(d.get("published_at"), 64),
                "url": _safe_url(d.get("url")),
                "summary": _clean_text(d.get("summary"), 220),
                "is_recycled_guidance": bool(d.get("is_recycled_guidance", False)),
                "provenance_note": _clean_text(d.get("provenance_note"), 120),
            }
        )
    return out


def _build_theaters(articles: List[Dict[str, Any]], now: datetime) -> List[Dict[str, Any]]:
    cutoff_24h = now - timedelta(hours=24)
    out: List[Dict[str, Any]] = []
    for t in THEATERS:
        tid = str(t["id"])
        if tid == "global":
            continue
        matching = [a for a in articles if a.get("theater") == tid]
        recent_24h = [
            a
            for a in matching
            if (_parse_iso(a.get("published_at")) or datetime(1970, 1, 1, tzinfo=timezone.utc)) >= cutoff_24h
        ]
        if matching:
            avg_sev = sum(a.get("severity_score", 40) for a in matching[:12]) / min(len(matching), 12)
            peak_sev = max(a.get("severity_score", 40) for a in matching[:12])
            volume_boost = min(20, len(recent_24h) * 2)
            score = max(18, min(95, int(round(avg_sev * 0.55 + peak_sev * 0.3 + volume_boost))))
        else:
            score = 22
        out.append(
            {
                "id": tid,
                "name": _clean_text(t.get("name"), 80),
                "short_name": _clean_text(t.get("short_name"), 32),
                "description": _clean_text(t.get("description"), 220),
                "center_lat": _safe_float(t.get("center_lat"), 24.0),
                "center_lng": _safe_float(t.get("center_lng"), 34.0),
                "zoom": _safe_int(t.get("zoom"), 4),
                "escalation_score": score,
                "alert_level": _score_to_alert_level(score),
                "events_24h": len(recent_24h),
                "events_total": len(matching),
                "surge_pct_24h": 0,
                "market_channels": [_clean_text(c, 48) for c in (t.get("market_channels") or [])[:5]],
                "is_custom": False,
            }
        )
    out.sort(key=lambda x: (x["escalation_score"], x["events_24h"], x["events_total"]), reverse=True)
    return out


def _build_sites(limit: int = 18) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for s in STRATEGIC_SITES[:limit]:
        out.append(
            {
                "id": _clean_text(s.get("id"), 48),
                "name": _clean_text(s.get("name"), 80),
                "theater": _clean_text(s.get("theater"), 40).lower(),
                "lat": _safe_float(s.get("lat")),
                "lng": _safe_float(s.get("lng")),
                "site_type": _clean_text(s.get("site_type") or "site", 32),
                "summary": _clean_text(s.get("summary"), 180),
                "market_channels": [_clean_text(c, 40) for c in (s.get("market_channels") or [])[:4]],
            }
        )
    return out


def _build_deterministic_global_brief(
    theaters: List[Dict[str, Any]],
    articles: List[Dict[str, Any]],
    hazards: List[Dict[str, Any]],
    space_weather: Dict[str, Any],
    generated_at: str,
) -> Dict[str, Any]:
    top_theaters = theaters[:4]
    max_score = top_theaters[0]["escalation_score"] if top_theaters else 30
    overall_posture = _score_to_alert_level(max_score)
    top_names = ", ".join(t["short_name"] for t in top_theaters[:2]) or "Global Monitoring"
    top_headline = articles[0]["title"] if articles else "Public OSINT Feeds Synchronized"
    kp_str = f"{space_weather.get('storm_scale', 'G0')} (Kp {space_weather.get('kp_index')})" if space_weather.get("kp_index") is not None else "Quiet"
    summary = (
        f"Public snapshot aggregating {len(articles)} recent OSINT dispatches across {len(theaters)} active theaters "
        f"and {len(hazards)} physical hazards. Elevated attention on {top_names}. "
        f"NOAA Space Weather: {kp_str}. Self-host Briefcase for AI briefings, custom watchlists, and local dossiers."
    )
    risks = [a["title"] for a in articles if a.get("severity") in {"critical", "high"}][:3]
    if not risks:
        risks = [a["title"] for a in articles[:2]]
    return {
        "headline": _clean_text(f"{top_names} Lead Public Brief — {top_headline}", 140),
        "overall_posture": overall_posture,
        "executive_summary": _clean_text(summary, 420),
        "theater_bullets": [
            {
                "theater": t["name"],
                "status": t["alert_level"],
                "summary": f"{t['events_total']} recent public dispatches · Score {t['escalation_score']}/100.",
            }
            for t in top_theaters
        ],
        "top_escalation_risks": risks,
        "portfolio_action_notes": [],
        "watch_next_24h": [
            "Track verified agency advisories and seismic/EONET hazard updates.",
            "Self-host Briefcase to enable custom keyword watches and local AI synthesis.",
        ],
        "confidence_note": f"Deterministic public telemetry summary · {len(articles)} dispatches · zero private data",
        "model": "public-snapshot-deterministic",
        "generated_at": generated_at,
        "cached": True,
        "updates": [],
    }


def _audit_serialized_json(payload_text: str) -> None:
    checks = [
        ("API key / secret", _SECRET_RE),
        ("Email address", _EMAIL_RE),
        ("Private IP address", _PRIVATE_IP_RE),
        ("Local home directory path", _HOME_PATH_RE),
    ]
    for label, pattern in checks:
        match = pattern.search(payload_text)
        if match:
            raise ValueError(f"Public snapshot audit failed — detected {label}: {match.group(0)[:24]}…")


def export_briefcase_snapshot(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    cache = _load_allowlisted_cache(db_path)
    now = datetime.now(timezone.utc)
    generated_at = now.isoformat()

    raw_articles = cache.get("rss_articles", ({}, ""))[0]
    raw_hazards = cache.get("telemetry:hazards", ({}, ""))[0]
    raw_proxies = cache.get("market_proxies", ([], ""))[0]
    raw_polymarket = cache.get("polymarket_markets", ([], ""))[0]
    raw_fedreg = cache.get("telemetry:federal_register", ({}, ""))[0]
    raw_outages = cache.get("telemetry:ioda_outages", ({}, ""))[0]
    raw_crosscheck = cache.get("crosscheck_external_v1", ({}, ""))[0]
    raw_dom_gt = cache.get("domestic_ground_truth_v1", (None, ""))[0]
    raw_dom_dir = cache.get("domestic_directives_v1", ([], ""))[0]

    articles = _sanitize_articles(raw_articles, limit=60)
    hazards, space_weather = _sanitize_hazards_and_sw(raw_hazards, limit=40)
    market_proxies = _sanitize_market_proxies(raw_proxies)
    prediction_markets = _sanitize_prediction_markets(raw_polymarket, limit=24)
    federal_register = _sanitize_federal_register(raw_fedreg, limit=15)
    outages = _sanitize_outages(raw_outages, limit=12)
    crosscheck_summary = _sanitize_crosscheck_summary(raw_crosscheck)
    domestic_ground_truth = _sanitize_domestic_ground_truth(raw_dom_gt)
    domestic_directives = _sanitize_domestic_directives(raw_dom_dir, limit=15)

    theaters = _build_theaters(articles, now)
    sites = _build_sites(limit=18)
    global_brief = _build_deterministic_global_brief(theaters, articles, hazards, space_weather, generated_at)

    snapshot: Dict[str, Any] = {
        "schema_version": 1,
        "source": "intelbriefs_public_snapshot",
        "generated_at": generated_at,
        "theaters": theaters,
        "sites": sites,
        "global_brief": global_brief,
        "articles": articles,
        "hazards": hazards,
        "space_weather": space_weather,
        "market_proxies": market_proxies,
        "prediction_markets": prediction_markets,
        "federal_register": federal_register,
        "outages": outages,
        "crosscheck_summary": crosscheck_summary,
        "domestic_ground_truth": domestic_ground_truth,
        "domestic_directives": domestic_directives,
    }

    serialized = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    _audit_serialized_json(serialized)
    return snapshot


def _read_token_from_dotenv(env_path: Path, key: str) -> str:
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        if k.strip() == key:
            return v.strip().strip('"').strip("'")
    return ""


def _upload_to_vercel_blob(payload_bytes: bytes, token: str, pathname: str = "public-snapshot.json") -> str:
    url = f"https://blob.vercel-storage.com/{pathname.lstrip('/')}"
    req = urllib.request.Request(
        url,
        data=payload_bytes,
        method="PUT",
        headers={
            "Authorization": f"Bearer {token}",
            "x-api-version": "7",
            "x-content-type": "application/json; charset=utf-8",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1",
            "x-cache-control-max-age": "300",
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return str(body.get("url") or "")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Vercel Blob upload failed ({exc.code}): {err_body}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description="Export sanitized public OSINT snapshot for intelbriefs.com.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Path to briefcase.db")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON file path")
    parser.add_argument(
        "--upload-blob",
        action="store_true",
        help="Upload snapshot to Vercel Blob using BRIEFCASE_BLOB_READ_WRITE_TOKEN",
    )
    args = parser.parse_args()

    snapshot = export_briefcase_snapshot(args.db)
    serialized = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    _audit_serialized_json(serialized)
    payload_bytes = serialized.encode("utf-8")

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(payload_bytes)
        print(
            f"Exported sanitized public snapshot: {args.out} "
            f"({len(payload_bytes):,} bytes, {len(snapshot['articles'])} articles, "
            f"{len(snapshot['hazards'])} hazards, {len(snapshot['theaters'])} theaters)"
        )

    if args.upload_blob:
        token = os.environ.get("BRIEFCASE_BLOB_READ_WRITE_TOKEN", "").strip()
        if not token:
            token = _read_token_from_dotenv(REPO_ROOT / ".env", "BRIEFCASE_BLOB_READ_WRITE_TOKEN")
        if not token:
            raise RuntimeError("BRIEFCASE_BLOB_READ_WRITE_TOKEN is not set in environment or .env")
        blob_url = _upload_to_vercel_blob(payload_bytes, token)
        print(f"Uploaded public snapshot to Vercel Blob: {blob_url}")

    if args.out is None and not args.upload_blob:
        print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
