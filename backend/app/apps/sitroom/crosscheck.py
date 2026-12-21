from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import logging
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

import defusedxml.ElementTree as DET
import requests

from .intel import (
    _classify_holding_exposure,
    _load_snapshot,
    _save_snapshot,
    get_market_impact,
    get_theater_summaries,
)
from .polymarket import get_polymarket_payload
from .theaters import get_theater_map

logger = logging.getLogger(__name__)

CROSSCHECK_TTL_SECONDS = 3600
CROSSCHECK_DEGRADED_TTL_SECONDS = 300
_REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

STATE_DEPT_RSS_URL = "https://travel.state.gov/_res/rss/TAsTWs.xml"
RELIEFWEB_RSS_URL = "https://reliefweb.int/updates/rss.xml"
RELIEFWEB_API_URL = RELIEFWEB_RSS_URL
GDACS_RSS_URL = "https://www.gdacs.org/xml/rss.xml"
CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

_CC_LOCK = threading.Lock()
_EXTERNAL_CACHE: Dict[str, Any] = {
    "ts": None,
    "data": None,
    "degraded": False,
}

_THEATER_GEO_SCOPE: Dict[str, Dict[str, set[str]]] = {
    "iran_me": {
        "countries": {
            "iran", "israel", "lebanon", "syria", "iraq", "yemen",
            "palestinian territories", "gaza", "jordan", "oman", "saudi arabia",
        },
        "iso3": {"IRN", "ISR", "LBN", "SYR", "IRQ", "YEM", "PSE", "JOR", "OMN", "SAU"},
    },
    "ukraine": {
        "countries": {"ukraine", "russia", "russian federation", "belarus", "moldova"},
        "iso3": {"UKR", "RUS", "BLR", "MDA"},
    },
    "korea": {
        "countries": {
            "north korea",
            "democratic people's republic of korea",
            "korea, democratic people's republic of",
            "south korea",
            "republic of korea",
        },
        "iso3": {"PRK", "KOR"},
    },
    "indo_pacific": {
        "countries": {"taiwan", "china", "philippines", "japan", "vietnam", "myanmar"},
        "iso3": {"TWN", "CHN", "PHL", "JPN", "VNM", "MMR"},
    },
    "africa_other": {
        "countries": {
            "sudan", "south sudan", "yemen", "somalia", "ethiopia",
            "mali", "niger", "burkina faso", "congo",
            "democratic republic of the congo", "chad",
        },
        "iso3": {"SDN", "SSD", "YEM", "SOM", "ETH", "MLI", "NER", "BFA", "COD", "TCD"},
    },
    "americas_latam": {
        "countries": {
            "venezuela", "guyana", "colombia", "ecuador", "haiti",
            "mexico", "peru", "bolivia", "panama", "brazil",
        },
        "iso3": {"VEN", "GUY", "COL", "ECU", "HTI", "MEX", "PER", "BOL", "PAN", "BRA"},
    },
    "us_domestic": {
        "countries": {"united states", "united states of america", "usa"},
        "iso3": {"USA"},
    },
}

_LEVEL_WEIGHTS = {1: 18, 2: 38, 3: 64, 4: 84}
_ADVERSE_DOWN_SYMBOLS = {"SMH", "TSM"}


def invalidate_crosscheck_caches() -> None:
    with _CC_LOCK:
        _EXTERNAL_CACHE.update({"ts": None, "data": None, "degraded": False})


def _score_to_level(score: int) -> str:
    if score >= 78:
        return "CRITICAL"
    if score >= 58:
        return "HIGH"
    if score >= 38:
        return "ELEVATED"
    return "WATCH"


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1].lower() if "}" in tag else str(tag).lower()


def _child_text(node: Any, name: str) -> str:
    target = name.lower()
    for ch in node:
        if _local_tag(ch.tag) == target:
            return str(ch.text or "").strip()
    return ""


def _fetch_state_dept_advisories() -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(STATE_DEPT_RSS_URL, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200 or not resp.text:
            return [], True
        root = DET.fromstring(resp.text)
        items: List[Dict[str, Any]] = []
        for item in root.iter():
            if _local_tag(item.tag) != "item":
                continue
            title = _child_text(item, "title")
            if not title:
                continue
            link = _child_text(item, "link") or "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html"
            pub_date = _child_text(item, "pubdate")
            lvl_m = re.search(r"Level\s*([1-4])", title, re.IGNORECASE)
            if not lvl_m:
                continue
            level = int(lvl_m.group(1))
            country = title.split(" - ", 1)[0].strip() if " - " in title else title
            items.append(
                {
                    "country": country,
                    "country_lower": country.lower(),
                    "level": level,
                    "title": title,
                    "url": link,
                    "published_at": pub_date,
                }
            )
        return items, len(items) == 0
    except Exception as exc:
        logger.debug("State Dept RSS fetch failed: %s", exc)
        return [], True


_RW_REPORT_COUNTRY_RE = re.compile(r"/report/([^/]+)/", re.IGNORECASE)


def _fetch_reliefweb_reports() -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(RELIEFWEB_RSS_URL, headers=_REQUEST_HEADERS, timeout=10)
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return [], True

        raw_text = getattr(resp, "text", None)
        body = raw_text if isinstance(raw_text, str) else ""
        if body.lstrip().startswith("<"):
            root = DET.fromstring(body)
            known_countries: set[str] = {
                c
                for scope in _THEATER_GEO_SCOPE.values()
                for c in (scope.get("countries") or set())
                if len(c) >= 4
            }
            out_rss: List[Dict[str, Any]] = []
            for item in root.iter():
                if _local_tag(item.tag) != "item":
                    continue
                title = _child_text(item, "title")
                if not title:
                    continue
                link = _child_text(item, "link") or "https://reliefweb.int/updates"
                pub_raw = _child_text(item, "pubDate")
                created = pub_raw
                if pub_raw:
                    try:
                        dt = parsedate_to_datetime(pub_raw)
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        created = dt.astimezone(timezone.utc).isoformat()
                    except Exception:
                        pass
                countries: List[str] = []
                m_slug = _RW_REPORT_COUNTRY_RE.search(link)
                if m_slug:
                    c_slug = m_slug.group(1).replace("-", " ").strip().lower()
                    if c_slug and c_slug != "world":
                        countries.append(c_slug)
                title_low = title.lower()
                for kc in known_countries:
                    if kc in title_low and kc not in countries:
                        countries.append(kc)
                out_rss.append(
                    {
                        "title": title,
                        "url": link,
                        "created_at": created,
                        "countries": countries,
                        "iso3s": [],
                    }
                )
            return out_rss[:40], len(out_rss) == 0

        payload = resp.json() if hasattr(resp, "json") else {}
        raw_items = payload.get("data") or []
        out: List[Dict[str, Any]] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            fields = entry.get("fields") or {}
            title = str(fields.get("title") or "").strip()
            if not title:
                continue
            url = str(fields.get("url") or "https://reliefweb.int").strip()
            created = str(((fields.get("date") or {}).get("created")) or "").strip()
            countries = []
            iso3s: List[str] = []
            for c in fields.get("country") or []:
                if not isinstance(c, dict):
                    continue
                cname = str(c.get("name") or "").strip()
                ciso = str(c.get("iso3") or "").strip().upper()
                if cname:
                    countries.append(cname.lower())
                if ciso:
                    iso3s.append(ciso)
            out.append(
                {
                    "title": title,
                    "url": url,
                    "created_at": created,
                    "countries": countries,
                    "iso3s": iso3s,
                }
            )
        return out, len(out) == 0
    except Exception as exc:
        logger.debug("ReliefWeb fetch failed: %s", exc)
        return [], True


def _fetch_gdacs_alerts() -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(GDACS_RSS_URL, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200 or not resp.text:
            return [], True
        root = DET.fromstring(resp.text)
        alerts: List[Dict[str, Any]] = []
        for item in root.iter():
            if _local_tag(item.tag) != "item":
                continue
            title = _child_text(item, "title")
            if not title:
                continue
            link = _child_text(item, "link") or "https://www.gdacs.org/"
            country = _child_text(item, "country")
            alert_level = _child_text(item, "alertlevel").strip().title()
            if alert_level not in ("Red", "Orange", "Green"):
                low_t = title.lower()
                if "red" in low_t:
                    alert_level = "Red"
                elif "orange" in low_t:
                    alert_level = "Orange"
                else:
                    alert_level = "Green"
            alerts.append(
                {
                    "title": title,
                    "url": link,
                    "country": country,
                    "country_lower": country.lower(),
                    "alert_level": alert_level,
                    "published_at": _child_text(item, "pubdate"),
                }
            )
        return alerts, False
    except Exception as exc:
        logger.debug("GDACS RSS fetch failed: %s", exc)
        return [], True


def _fetch_cisa_kev() -> Tuple[Dict[str, Any], bool]:
    empty: Dict[str, Any] = {"recent_14d_count": 0, "ransomware_14d_count": 0, "total_count": 0, "recent_items": []}
    try:
        resp = requests.get(CISA_KEV_URL, headers=_REQUEST_HEADERS, timeout=8)
        if resp.status_code != 200:
            return empty, True
        payload = resp.json() if hasattr(resp, "json") else {}
        vulns = payload.get("vulnerabilities") or []
        cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).date()
        recent_items: List[Dict[str, str]] = []
        ransomware_14d = 0
        for v in vulns:
            if not isinstance(v, dict):
                continue
            raw_date = str(v.get("dateAdded") or "").strip()[:10]
            try:
                added_dt = datetime.fromisoformat(raw_date).date()
            except Exception:
                continue
            if added_dt >= cutoff:
                is_rw = str(v.get("knownRansomwareCampaignUse") or "").strip().lower() == "known"
                if is_rw:
                    ransomware_14d += 1
                recent_items.append(
                    {
                        "cve_id": str(v.get("cveID") or ""),
                        "vendor": str(v.get("vendorProject") or ""),
                        "product": str(v.get("product") or ""),
                        "date_added": raw_date,
                    }
                )
        recent_items.sort(key=lambda x: x["date_added"], reverse=True)
        return (
            {
                "recent_14d_count": len(recent_items),
                "ransomware_14d_count": ransomware_14d,
                "total_count": len(vulns),
                "recent_items": recent_items[:5],
            },
            False,
        )
    except Exception as exc:
        logger.debug("CISA KEV fetch failed: %s", exc)
        return empty, True


def warm_crosscheck_feeds(conn: sqlite3.Connection, force: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    with _CC_LOCK:
        cached_ts = _EXTERNAL_CACHE.get("ts")
        cached_data = _EXTERNAL_CACHE.get("data")
        cached_deg = bool(_EXTERNAL_CACHE.get("degraded", False))
        ttl = CROSSCHECK_DEGRADED_TTL_SECONDS if cached_deg else CROSSCHECK_TTL_SECONDS
        if not force and cached_data is not None and cached_ts is not None:
            if (now - cached_ts).total_seconds() < ttl:
                return dict(cached_data)

    if not force:
        snap = _load_snapshot(conn, "crosscheck_external_v1")
        if snap is not None:
            snap_ts, snap_data = snap
            if isinstance(snap_data, dict) and (now - snap_ts).total_seconds() < CROSSCHECK_TTL_SECONDS:
                with _CC_LOCK:
                    _EXTERNAL_CACHE.update(
                        {"ts": snap_ts, "data": snap_data, "degraded": bool(snap_data.get("degraded_sources"))}
                    )
                return dict(snap_data)

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_state = pool.submit(_fetch_state_dept_advisories)
        f_rw = pool.submit(_fetch_reliefweb_reports)
        f_gdacs = pool.submit(_fetch_gdacs_alerts)
        f_cisa = pool.submit(_fetch_cisa_kev)

        state_items, state_deg = f_state.result()
        rw_items, rw_deg = f_rw.result()
        gdacs_items, gdacs_deg = f_gdacs.result()
        cisa_data, cisa_deg = f_cisa.result()

    degraded_sources: List[str] = []
    if state_deg:
        degraded_sources.append("state_dept")
    if rw_deg:
        degraded_sources.append("reliefweb")
    if gdacs_deg:
        degraded_sources.append("gdacs")
    if cisa_deg:
        degraded_sources.append("cisa_kev")

    bundle: Dict[str, Any] = {
        "state_dept": state_items,
        "reliefweb": rw_items,
        "gdacs": gdacs_items,
        "cisa_kev": cisa_data,
        "degraded_sources": degraded_sources,
        "updated_at": now.isoformat(),
    }
    _save_snapshot(conn, "crosscheck_external_v1", bundle, now)
    with _CC_LOCK:
        _EXTERNAL_CACHE.update({"ts": now, "data": bundle, "degraded": bool(degraded_sources)})
    return dict(bundle)


def _theater_match_tokens(theater_id: str, th_obj: Dict[str, Any]) -> Tuple[set[str], set[str]]:
    if theater_id in _THEATER_GEO_SCOPE:
        scope = _THEATER_GEO_SCOPE[theater_id]
        return set(scope["countries"]), set(scope["iso3"])
    tokens: set[str] = set()
    for raw in [th_obj.get("name") or "", th_obj.get("short_name") or "", *(th_obj.get("keywords") or [])]:
        for part in re.split(r"[,/&()]+", str(raw)):
            clean = part.strip().lower()
            if len(clean) >= 3:
                tokens.add(clean)
    return tokens, set()


def _matches_tokens(text_values: List[str], tokens: set[str]) -> bool:
    if not tokens:
        return False
    for tv in text_values:
        low = str(tv or "").strip().lower()
        if not low:
            continue
        if low in tokens or any(tok in low for tok in tokens):
            return True
    return False


def _score_polymarket_pillar(conn: sqlite3.Connection, theater_id: str) -> Dict[str, Any]:
    try:
        pm = get_polymarket_payload(conn, theater=theater_id, limit=12, force=False)
        markets = pm.get("markets") or []
    except Exception:
        markets = []

    if not markets:
        return {
            "key": "polymarket",
            "label": "Crowd Odds",
            "score": None,
            "available": False,
            "level": "N/A",
            "detail": "No active Polymarket contracts matched this theater.",
        }

    probs = sorted([float(m.get("yes_prob") or 0.0) for m in markets], reverse=True)
    top_prob = probs[0]
    top3_avg = sum(probs[:3]) / min(3, len(probs))
    max_jump = max([max(0.0, float(m.get("change_24h_pts") or 0.0)) for m in markets] + [0.0])

    # Blend peak odds, cluster breadth, and 24h probability acceleration into 0-100
    raw = (top_prob * 0.50) + (top3_avg * 0.35) + min(20.0, max_jump * 1.4)
    score = max(5, min(100, int(round(raw))))
    top_title = str(markets[0].get("title") or markets[0].get("question") or "Top contract")[:48]
    return {
        "key": "polymarket",
        "label": "Crowd Odds",
        "score": score,
        "available": True,
        "level": _score_to_level(score),
        "detail": f"Top {top_prob:.0f}% ({top_title}) · {len(markets)} contracts",
    }


def _score_market_stress_pillar(conn: sqlite3.Connection, theater_id: str) -> Dict[str, Any]:
    try:
        mkt = get_market_impact(conn, force=False)
        proxies = mkt.get("proxies") or []
    except Exception:
        proxies = []

    valid = [p for p in proxies if p.get("price") is not None or p.get("change_pct") is not None]
    if not valid:
        return {
            "key": "markets",
            "label": "Market Stress",
            "score": None,
            "available": False,
            "level": "N/A",
            "detail": "Market proxy quotes unavailable.",
        }

    scoped = [
        p for p in valid
        if theater_id == "global" or theater_id in (p.get("theaters") or [])
    ] or valid

    vix_obj = next((p for p in valid if p.get("symbol") == "^VIX"), None)
    vix_px = float(vix_obj["price"]) if (vix_obj and vix_obj.get("price") is not None) else None
    if vix_px is not None:
        vix_base = max(10.0, min(68.0, 12.0 + max(0.0, vix_px - 13.0) * 3.1))
    else:
        vix_base = 22.0

    stress_deltas: List[Tuple[str, float, float]] = []
    for p in scoped:
        sym = str(p.get("symbol") or "")
        chg = p.get("change_pct")
        if chg is None:
            continue
        pct = float(chg) * 100.0
        adverse = (-pct) if sym in _ADVERSE_DOWN_SYMBOLS else pct
        if adverse > 0:
            stress_deltas.append((sym, pct, adverse))

    avg_adverse = (sum(d[2] for d in stress_deltas) / len(stress_deltas)) if stress_deltas else 0.0
    peak_adverse = max((d[2] for d in stress_deltas), default=0.0)
    move_bonus = min(35.0, avg_adverse * 6.5 + peak_adverse * 3.5)
    score = max(10, min(100, int(round(vix_base + move_bonus))))

    top_movers = sorted(stress_deltas, key=lambda x: x[2], reverse=True)[:2]
    mover_txt = ", ".join(f"{sym} {pct:+.1f}%" for sym, pct, _ in top_movers)
    vix_txt = f"VIX {vix_px:.1f}" if vix_px is not None else "Proxies flat"
    detail = f"{vix_txt} · {mover_txt}" if mover_txt else f"{vix_txt} · Calm tape"

    return {
        "key": "markets",
        "label": "Market Stress",
        "score": score,
        "available": True,
        "level": _score_to_level(score),
        "detail": detail,
    }


def _score_external_benchmarks(
    theater_id: str,
    th_obj: Dict[str, Any],
    ext_bundle: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    tokens, iso3s = _theater_match_tokens(theater_id, th_obj)
    degraded = set(ext_bundle.get("degraded_sources") or [])
    ext_sources: List[Dict[str, Any]] = []
    sub_scores: List[Tuple[float, float]] = []

    # 1. U.S. State Dept Travel Advisories
    state_items = ext_bundle.get("state_dept") or []
    if "state_dept" in degraded and not state_items:
        ext_sources.append(
            {
                "id": "state_dept",
                "name": "U.S. State Dept",
                "available": False,
                "score": None,
                "badge": "Unavailable",
                "summary": "Advisories feed temporarily unreachable.",
                "url": "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html",
            }
        )
    else:
        if theater_id == "global":
            lvl4 = [it for it in state_items if int(it.get("level") or 0) == 4]
            lvl3 = [it for it in state_items if int(it.get("level") or 0) == 3]
            sd_score = max(20, min(88, 20 + len(lvl4) * 3 + len(lvl3)))
            badge = f"{len(lvl4)} Level 4"
            summary = f"{len(lvl4)} countries at Level 4 (Do Not Travel), {len(lvl3)} at Level 3."
            url = "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html"
        else:
            matched = [it for it in state_items if _matches_tokens([it.get("country", "")], tokens)]
            if matched:
                top_it = max(matched, key=lambda x: int(x.get("level") or 1))
                top_lvl = int(top_it.get("level") or 1)
                sd_score = _LEVEL_WEIGHTS.get(top_lvl, 30)
                badge = f"Level {top_lvl}"
                summary = f"{top_it['country']}: Level {top_lvl} ({len(matched)} matching advisories)."
                url = str(top_it.get("url") or "https://travel.state.gov/")
            else:
                sd_score = 18 if theater_id == "us_domestic" else 22
                badge = "Baseline"
                summary = (
                    "Domestic posture (State Dept tracks foreign countries)."
                    if theater_id == "us_domestic"
                    else "No elevated Level 3-4 advisory matched."
                )
                url = "https://travel.state.gov/content/travel/en/traveladvisories/traveladvisories.html"
        sub_scores.append((float(sd_score), 0.38))
        ext_sources.append(
            {
                "id": "state_dept",
                "name": "U.S. State Dept",
                "available": True,
                "score": int(sd_score),
                "badge": badge,
                "summary": summary,
                "url": url,
            }
        )

    # 2. UN OCHA ReliefWeb
    rw_items = ext_bundle.get("reliefweb") or []
    if "reliefweb" in degraded and not rw_items:
        ext_sources.append(
            {
                "id": "reliefweb",
                "name": "UN ReliefWeb",
                "available": False,
                "score": None,
                "badge": "Unavailable",
                "summary": "UN ReliefWeb feed temporarily unreachable.",
                "url": "https://reliefweb.int/",
            }
        )
    else:
        if theater_id == "global":
            rw_hits = rw_items
        else:
            rw_hits = [
                r for r in rw_items
                if (iso3s & set(r.get("iso3s") or []))
                or _matches_tokens([r.get("title", ""), *(r.get("countries") or [])], tokens)
            ]
        cnt = len(rw_hits)
        if cnt == 0:
            rw_score = 15
        elif cnt <= 2:
            rw_score = 40
        elif cnt <= 5:
            rw_score = 64
        else:
            rw_score = min(86, 68 + cnt * 2)
        if theater_id == "global":
            rw_score = min(84, 24 + cnt * 2)
        badge = f"{cnt} reports"
        summary = (
            f"{rw_hits[0]['title'][:90]} ({cnt} total)"
            if rw_hits
            else "No recent UN OCHA crisis reports matched."
        )
        url = str(rw_hits[0].get("url") if rw_hits else "https://reliefweb.int/")
        sub_scores.append((float(rw_score), 0.34))
        ext_sources.append(
            {
                "id": "reliefweb",
                "name": "UN ReliefWeb",
                "available": True,
                "score": int(rw_score),
                "badge": badge,
                "summary": summary,
                "url": url,
            }
        )

    # 3. GDACS Alert Feed
    gdacs_items = ext_bundle.get("gdacs") or []
    if "gdacs" in degraded and not gdacs_items:
        ext_sources.append(
            {
                "id": "gdacs",
                "name": "GDACS",
                "available": False,
                "score": None,
                "badge": "Unavailable",
                "summary": "GDACS disaster alert feed unreachable.",
                "url": "https://www.gdacs.org/",
            }
        )
    else:
        if theater_id == "global":
            g_hits = gdacs_items
        else:
            g_hits = [
                g for g in gdacs_items
                if _matches_tokens([g.get("country", ""), g.get("title", "")], tokens)
            ]
        lvl_rank = {"Red": 3, "Orange": 2, "Green": 1}
        lvl_score = {"Red": 86, "Orange": 62, "Green": 28}
        if g_hits:
            top_g = max(g_hits, key=lambda g: lvl_rank.get(g.get("alert_level", "Green"), 1))
            g_lvl = str(top_g.get("alert_level") or "Green")
            gd_score = lvl_score.get(g_lvl, 28)
            badge = f"{g_lvl} ({len(g_hits)})"
            summary = str(top_g.get("title") or "")[:95]
            url = str(top_g.get("url") or "https://www.gdacs.org/")
        else:
            gd_score = 16
            badge = "Quiet"
            summary = "No active Red/Orange disaster alerts matched."
            url = "https://www.gdacs.org/"
        sub_scores.append((float(gd_score), 0.28))
        ext_sources.append(
            {
                "id": "gdacs",
                "name": "GDACS",
                "available": True,
                "score": int(gd_score),
                "badge": badge,
                "summary": summary,
                "url": url,
            }
        )

    # 4. CISA KEV (for US Domestic & Global cyber/infrastructure baseline)
    if theater_id in ("us_domestic", "global"):
        cisa = ext_bundle.get("cisa_kev") or {}
        if "cisa_kev" in degraded and not cisa.get("total_count"):
            ext_sources.append(
                {
                    "id": "cisa_kev",
                    "name": "CISA KEV",
                    "available": False,
                    "score": None,
                    "badge": "Unavailable",
                    "summary": "CISA KEV catalog unreachable.",
                    "url": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                }
            )
        else:
            rec14 = int(cisa.get("recent_14d_count") or 0)
            rw14 = int(cisa.get("ransomware_14d_count") or 0)
            if rec14 == 0:
                cisa_score = 20
            elif rec14 <= 2:
                cisa_score = 42
            elif rec14 <= 5:
                cisa_score = 64
            else:
                cisa_score = min(85, 68 + rec14 * 2)
            cisa_score = min(90, cisa_score + min(12, rw14 * 4))
            sub_scores.append((float(cisa_score), 0.40 if theater_id == "us_domestic" else 0.20))
            ext_sources.append(
                {
                    "id": "cisa_kev",
                    "name": "CISA KEV",
                    "available": True,
                    "score": int(cisa_score),
                    "badge": f"{rec14} in 14d",
                    "summary": f"{rec14} new actively exploited CVEs added in 14d ({rw14} ransomware-linked).",
                    "url": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
                }
            )

    # 5. Cached US Domestic Hard Ground-Truth Benchmarks (OpenFEMA, DHS NTAS, US Unrest)
    if theater_id == "us_domestic" and conn is not None:
        try:
            from .domestic_intel import get_domestic_crosscheck_benchmarks

            for dom_src in get_domestic_crosscheck_benchmarks(conn):
                ext_sources.append(dom_src)
                if dom_src.get("available") and dom_src.get("score") is not None:
                    sub_scores.append((float(dom_src["score"]), 0.24))
        except Exception:
            pass

    # 6. ACLED Weekly Aggregated Admin-1 Conflict & Protest Baseline
    if conn is not None:
        try:
            from .acled import get_acled_crosscheck_source

            acled_src = get_acled_crosscheck_source(conn, theater_id)
            if acled_src:
                ext_sources.append(acled_src)
                if acled_src.get("available") and acled_src.get("score") is not None:
                    sub_scores.append((float(acled_src["score"]), 0.30))
        except Exception:
            pass

    # 7. IODA Global Internet Outages (physical BGP / active-probing signal)
    if conn is not None:
        try:
            from .telemetry import get_internet_outages

            ioda_res = get_internet_outages(conn, theater="global", force=False, http_get=requests.get)
            ioda_alerts = ioda_res.get("alerts") or []
            matched = (
                ioda_alerts
                if theater_id == "global"
                else [a for a in ioda_alerts if a.get("theater") == theater_id]
            )
            if ioda_res.get("degraded") and not matched:
                ext_sources.append(
                    {
                        "id": "ioda_outages",
                        "name": "IODA Blackouts",
                        "available": False,
                        "score": None,
                        "badge": "Unavailable",
                        "summary": "IODA internet outage monitor unreachable.",
                        "url": "https://ioda.inetintel.cc.gatech.edu/",
                    }
                )
            else:
                crit_cnt = sum(1 for a in matched if a.get("level") == "critical")
                warn_cnt = sum(1 for a in matched if a.get("level") == "warning")
                if crit_cnt > 0:
                    ioda_score = min(90, 72 + crit_cnt * 6)
                    badge = f"{crit_cnt} critical"
                    countries = ", ".join(dict.fromkeys(str(a.get("country_name") or "") for a in matched[:3]))
                    summary = f"Active critical connectivity outage in {countries}."
                    top_url = str(matched[0].get("url") or "https://ioda.inetintel.cc.gatech.edu/")
                elif warn_cnt > 0:
                    ioda_score = min(70, 48 + warn_cnt * 5)
                    badge = f"{warn_cnt} warning"
                    countries = ", ".join(dict.fromkeys(str(a.get("country_name") or "") for a in matched[:3]))
                    summary = f"Connectivity anomaly detected in {countries}."
                    top_url = str(matched[0].get("url") or "https://ioda.inetintel.cc.gatech.edu/")
                else:
                    ioda_score = 12
                    badge = "Normal"
                    summary = "No active country-level BGP/probing blackouts detected."
                    top_url = "https://ioda.inetintel.cc.gatech.edu/"
                sub_scores.append((float(ioda_score), 0.16))
                ext_sources.append(
                    {
                        "id": "ioda_outages",
                        "name": "IODA Blackouts",
                        "available": True,
                        "score": int(ioda_score),
                        "badge": badge,
                        "summary": summary,
                        "url": top_url,
                    }
                )
        except Exception:
            pass

    if not sub_scores:
        pillar = {
            "key": "external",
            "label": "External Benchmarks",
            "score": None,
            "available": False,
            "level": "N/A",
            "detail": "External benchmark feeds unavailable.",
        }
        return pillar, ext_sources

    tot_w = sum(w for _, w in sub_scores)
    ext_score = int(round(sum(s * w for s, w in sub_scores) / max(1e-6, tot_w)))
    active_names = ", ".join(f"{s['name']} ({s['badge']})" for s in ext_sources if s["available"])
    pillar = {
        "key": "external",
        "label": "External Benchmarks",
        "score": ext_score,
        "available": True,
        "level": _score_to_level(ext_score),
        "detail": active_names[:140],
    }
    return pillar, ext_sources


def _classify_verdict(
    media_score: int,
    ext_consensus: Optional[int],
    calibrated_score: int,
    theater_name: str,
) -> Tuple[str, str, str]:
    if ext_consensus is None:
        return (
            "UNVERIFIED",
            "Unverified",
            f"No external cross-check pillars returned data for {theater_name}; showing media pulse only.",
        )

    spread = media_score - ext_consensus
    if spread >= 18:
        return (
            "MEDIA_NOISE",
            "Media Running Hot",
            f"News velocity ({media_score}/100) is {spread:+d} pts above external benchmarks & markets ({ext_consensus}/100) — possible headline noise.",
        )
    if spread <= -18:
        return (
            "SILENT_BUILDUP",
            "Silent Build-Up",
            f"Markets, odds & external benchmarks ({ext_consensus}/100) sit {-spread} pts above news coverage ({media_score}/100) — watch for an under-reported escalation.",
        )
    if calibrated_score >= 60:
        return (
            "CONFIRMED_HIGH",
            "Confirmed Escalation",
            f"Media pulse ({media_score}/100) and external signals ({ext_consensus}/100) both confirm elevated risk across {theater_name}.",
        )
    return (
        "ALIGNED",
        "Aligned",
        f"Media pulse ({media_score}/100) tracks closely with markets, prediction odds, and external benchmarks ({ext_consensus}/100).",
    )


def build_theater_crosscheck(
    conn: sqlite3.Connection,
    theater_id: str,
    summary_obj: Dict[str, Any],
    th_obj: Dict[str, Any],
    ext_bundle: Dict[str, Any],
) -> Dict[str, Any]:
    media_score = int(summary_obj.get("escalation_score") or 0)
    media_level = str(summary_obj.get("alert_level") or _score_to_level(media_score))
    media_pillar = {
        "key": "media",
        "label": "Media Pulse",
        "score": media_score,
        "available": True,
        "level": media_level,
        "detail": (
            f"GDELT + OSINT RSS · {summary_obj.get('events_24h', 0)} reports / 24h "
            f"({float(summary_obj.get('surge_pct_24h') or 0):+.1f}%)"
        ),
    }

    pm_pillar = _score_polymarket_pillar(conn, theater_id)
    mkt_pillar = _score_market_stress_pillar(conn, theater_id)
    ext_pillar, ext_sources = _score_external_benchmarks(theater_id, th_obj, ext_bundle, conn=conn)

    pillar_weights = [("polymarket", 0.35), ("markets", 0.30), ("external", 0.35)]
    by_key = {
        "polymarket": pm_pillar,
        "markets": mkt_pillar,
        "external": ext_pillar,
    }
    weighted_vals: List[Tuple[float, float]] = []
    for k, w in pillar_weights:
        p = by_key[k]
        if p["available"] and p["score"] is not None:
            weighted_vals.append((float(p["score"]), w))

    if weighted_vals:
        w_sum = sum(w for _, w in weighted_vals)
        ext_consensus = int(round(sum(s * w for s, w in weighted_vals) / w_sum))
        calibrated = int(round(0.45 * media_score + 0.55 * ext_consensus))
        spread: Optional[int] = media_score - ext_consensus
    else:
        ext_consensus = None
        calibrated = media_score
        spread = None

    verdict, verdict_label, verdict_summary = _classify_verdict(
        media_score,
        ext_consensus,
        calibrated,
        str(summary_obj.get("name") or theater_id),
    )

    return {
        "theater": theater_id,
        "theater_name": str(summary_obj.get("name") or theater_id),
        "media_score": media_score,
        "media_level": media_level,
        "external_consensus_score": ext_consensus,
        "calibrated_score": calibrated,
        "calibrated_level": _score_to_level(calibrated),
        "spread": spread,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "verdict_summary": verdict_summary,
        "pillars": [media_pillar, pm_pillar, mkt_pillar, ext_pillar],
        "external_sources": ext_sources,
        "degraded_sources": list(ext_bundle.get("degraded_sources") or []),
        "updated_at": str(ext_bundle.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }


def get_threat_crosscheck(
    conn: sqlite3.Connection,
    theater: str = "global",
    force: bool = False,
) -> Dict[str, Any]:
    tmap = get_theater_map(conn)
    tid = theater if theater in tmap else "global"
    summaries = get_theater_summaries(conn, force=False)
    sum_by_id = {s["id"]: s for s in summaries}
    summary_obj = sum_by_id.get(tid) or {
        "id": tid,
        "name": tmap[tid].get("name", tid),
        "escalation_score": 25,
        "alert_level": "WATCH",
        "events_24h": 0,
        "surge_pct_24h": 0.0,
    }
    ext_bundle = warm_crosscheck_feeds(conn, force=force)
    return build_theater_crosscheck(conn, tid, summary_obj, tmap[tid], ext_bundle)


def get_all_theaters_crosscheck(
    conn: sqlite3.Connection,
    force: bool = False,
) -> Dict[str, Any]:
    tmap = get_theater_map(conn)
    summaries = get_theater_summaries(conn, force=False)
    ext_bundle = warm_crosscheck_feeds(conn, force=force)

    global_cc: Optional[Dict[str, Any]] = None
    compact_rows: List[Dict[str, Any]] = []
    for s in summaries:
        tid = s["id"]
        th_obj = tmap.get(tid, {"name": s["name"], "keywords": []})
        cc = build_theater_crosscheck(conn, tid, s, th_obj, ext_bundle)
        if tid == "global":
            global_cc = cc
        else:
            compact_rows.append(
                {
                    "theater": tid,
                    "media_score": cc["media_score"],
                    "external_consensus_score": cc["external_consensus_score"],
                    "calibrated_score": cc["calibrated_score"],
                    "calibrated_level": cc["calibrated_level"],
                    "spread": cc["spread"],
                    "verdict": cc["verdict"],
                    "verdict_label": cc["verdict_label"],
                }
            )

    if global_cc is None:
        global_cc = get_threat_crosscheck(conn, theater="global", force=False)

    return {
        "global_check": global_cc,
        "theaters": compact_rows,
        "updated_at": global_cc["updated_at"],
    }


def load_cached_crosscheck_bundle(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    """Return cached external crosscheck bundle from snapshot/memory without network calls."""
    snap = _load_snapshot(conn, "crosscheck_external_v1")
    if snap is not None and isinstance(snap[1], dict):
        return dict(snap[1])
    with _CC_LOCK:
        cached = _EXTERNAL_CACHE.get("data")
        if isinstance(cached, dict):
            return dict(cached)
    return None


def load_cached_rss_articles(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Return cached RSS articles list from snapshot without network calls."""
    snap = _load_snapshot(conn, "rss_articles")
    if snap is not None and isinstance(snap[1], dict):
        arts = snap[1].get("articles")
        if isinstance(arts, list):
            return arts
    return []


def _get_cached_theater_summaries_map(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    tmap = get_theater_map(conn)
    if load_cached_rss_articles(conn):
        try:
            return {s["id"]: s for s in get_theater_summaries(conn, force=False)}
        except Exception:
            pass
    return {
        tid: {
            "id": tid,
            "name": th.get("name", tid),
            "escalation_score": 0,
            "alert_level": "calm",
            "article_count": 0,
            "critical_count": 0,
            "high_count": 0,
        }
        for tid, th in tmap.items()
    }


def get_symbol_geopolitical_exposure(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    """Classify a ticker's geopolitical channel & linked theaters using cached snapshots only."""
    sym = (symbol or "").strip().upper()
    name = sym
    sector = ""
    industry = ""
    try:
        from ..stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            row = aconn.execute(
                "SELECT name, sector, industry FROM stocks WHERE UPPER(symbol) = ?",
                (sym,),
            ).fetchone()
            if row is not None:
                name = str(row["name"] or sym)
                sector = str(row["sector"] or "")
                industry = str(row["industry"] or "")
    except Exception:
        pass

    match = _classify_holding_exposure(sym, sector, industry)
    if not match:
        return {
            "symbol": sym,
            "exposed": False,
            "channel": None,
            "sensitivity": None,
            "theaters": [],
            "highest_theater": None,
            "highest_score": 0,
            "highest_level": "calm",
            "verdict": None,
            "verdict_label": None,
            "summary": None,
        }

    channel, sensitivity, theater_ids = match
    tmap = get_theater_map(conn)
    summaries_map = _get_cached_theater_summaries_map(conn)
    ext_bundle = load_cached_crosscheck_bundle(conn)

    theaters_out: List[Dict[str, Any]] = []
    for tid in theater_ids:
        th_obj = tmap.get(tid)
        if not th_obj:
            continue
        summary_obj = summaries_map.get(tid) or {
            "id": tid,
            "name": th_obj.get("name", tid),
            "escalation_score": 0,
            "alert_level": "calm",
        }
        esc_score = int(summary_obj.get("escalation_score") or 0)
        alert_lvl = str(summary_obj.get("alert_level") or "calm")
        cal_score: Optional[int] = None
        verdict: Optional[str] = None
        verdict_label: Optional[str] = None
        if ext_bundle is not None:
            cc = build_theater_crosscheck(conn, tid, summary_obj, th_obj, ext_bundle)
            cal_score = int(cc.get("calibrated_score") or 0)
            verdict = cc.get("verdict")
            verdict_label = cc.get("verdict_label")
        theaters_out.append(
            {
                "id": tid,
                "name": th_obj.get("name", tid),
                "escalation_score": esc_score,
                "alert_level": alert_lvl,
                "calibrated_score": cal_score,
                "verdict": verdict,
                "verdict_label": verdict_label,
            }
        )

    theaters_out.sort(
        key=lambda t: max(int(t["escalation_score"] or 0), int(t["calibrated_score"] or 0)),
        reverse=True,
    )
    top = theaters_out[0] if theaters_out else None
    highest_score = (
        max(int(top["escalation_score"] or 0), int(top["calibrated_score"] or 0))
        if top
        else 0
    )
    highest_level = (
        _score_to_level(highest_score) if top else "calm"
    )
    highest_theater = top["id"] if top else None
    verdict = top["verdict"] if top else None
    verdict_label = top["verdict_label"] if top else None
    summary_text = (
        f"{sym} ({name}) carries {sensitivity.lower()} via {channel}; "
        f"lead theater {top['name']} ({highest_level.title()}, {highest_score}/100)."
        if top
        else f"{sym} ({name}) carries {sensitivity.lower()} via {channel}."
    )

    return {
        "symbol": sym,
        "exposed": True,
        "channel": channel,
        "sensitivity": sensitivity,
        "theaters": theaters_out,
        "highest_theater": highest_theater,
        "highest_score": highest_score,
        "highest_level": highest_level,
        "verdict": verdict,
        "verdict_label": verdict_label,
        "summary": summary_text,
    }


def _match_country_to_destination(country_lower: str, dest_lower: str, raw_parts: List[str]) -> bool:
    c = (country_lower or "").strip().lower()
    if not c:
        return False
    if c in raw_parts:
        return True
    if len(c) >= 4 and re.search(rf"\b{re.escape(c)}\b", dest_lower):
        return True
    return False


def get_destination_travel_advisory(conn: sqlite3.Connection, destination: str) -> Dict[str, Any]:
    """Match a Wayfinder trip destination against cached State Dept advisories and GDACS alerts."""
    dest = (destination or "").strip()
    empty = {
        "destination": dest,
        "matched": False,
        "country": None,
        "advisory_level": None,
        "advisory_title": None,
        "advisory_url": None,
        "gdacs_alerts": [],
        "theater_id": None,
        "severity": "normal",
    }
    if not dest:
        return empty

    ext_bundle = load_cached_crosscheck_bundle(conn)
    if ext_bundle is None:
        return empty

    dest_lower = dest.lower()
    raw_parts = [p.strip() for p in re.split(r"[,/\-]+", dest_lower) if p.strip()]
    words = [w.strip() for w in dest_lower.split() if len(w.strip()) >= 4]
    all_parts = list(dict.fromkeys(raw_parts + words))

    matched_state: List[Dict[str, Any]] = []
    for item in ext_bundle.get("state_dept") or []:
        c_low = str(item.get("country_lower") or item.get("country") or "").strip().lower()
        if _match_country_to_destination(c_low, dest_lower, all_parts):
            matched_state.append(item)

    best_state = max(matched_state, key=lambda x: int(x.get("level") or 0), default=None)

    gdacs_hits: List[Dict[str, Any]] = []
    for alert in ext_bundle.get("gdacs") or []:
        lvl = str(alert.get("alert_level") or "").strip().title()
        if lvl not in ("Red", "Orange"):
            continue
        c_low = str(alert.get("country_lower") or alert.get("country") or "").strip().lower()
        if _match_country_to_destination(c_low, dest_lower, all_parts):
            gdacs_hits.append(
                {
                    "title": str(alert.get("title") or ""),
                    "url": str(alert.get("url") or "https://www.gdacs.org/"),
                    "country": str(alert.get("country") or ""),
                    "alert_level": lvl,
                    "published_at": str(alert.get("published_at") or ""),
                }
            )

    if not best_state and not gdacs_hits:
        return empty

    country = (
        str(best_state.get("country") or "")
        if best_state and best_state.get("country")
        else (gdacs_hits[0]["country"] if gdacs_hits else None)
    )
    advisory_level = int(best_state.get("level")) if best_state and best_state.get("level") is not None else None
    advisory_title = str(best_state.get("title")) if best_state and best_state.get("title") else None
    advisory_url = str(best_state.get("url")) if best_state and best_state.get("url") else None

    theater_id: Optional[str] = None
    country_low = (country or "").strip().lower()
    if country_low:
        for tid, scope in _THEATER_GEO_SCOPE.items():
            if tid == "global":
                continue
            if country_low in scope.get("countries", set()):
                theater_id = tid
                break

    has_red = any(g["alert_level"] == "Red" for g in gdacs_hits)
    has_orange = any(g["alert_level"] == "Orange" for g in gdacs_hits)
    if advisory_level == 4 or has_red:
        severity = "critical"
    elif advisory_level == 3 or has_orange:
        severity = "high"
    elif advisory_level == 2:
        severity = "elevated"
    else:
        severity = "normal"

    return {
        "destination": dest,
        "matched": True,
        "country": country,
        "advisory_level": advisory_level,
        "advisory_title": advisory_title,
        "advisory_url": advisory_url,
        "gdacs_alerts": gdacs_hits[:5],
        "theater_id": theater_id,
        "severity": severity,
    }
