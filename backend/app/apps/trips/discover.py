import calendar
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, quote_plus

from bs4 import BeautifulSoup
import requests

from ...core.database import get_connection, get_core_settings
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _LAST_LLM_MODEL_USED,
    call_gemini_grounded_json,
    call_gemini_json,
    get_last_llm_model_used,
)
from .catalog import (
    BUCKET_STARTER_PACKS,
    CITY_DISCOVERY_META,
    SEASONAL_RADAR_DECKS,
    STARTER_NATIONAL_PARKS,
    US_CITIES,
    build_place_review_links,
    build_travel_links,
    get_bucket_starter_pack,
    lookup_us_city,
)
from .db import load_cache, save_cache
from .importer import generate_smart_packing_suggestions
from .providers import (
    _get_gemini_api_key,
    _get_nps_api_key,
    _get_trip_api_keys,
    fetch_city_guide_summary,
    fetch_trip_weather,
    geocode_place,
    haversine_miles,
    search_places,
)

_HEADERS = {
    "User-Agent": "CredenzaWayfinder/1.12 (https://github.com/dkokoska/credenza; local personal planner)",
    "Accept": "application/json,text/html;q=0.9,*/*;q=0.8",
}
_PHOTO_REF_RE = re.compile(r"^places/[A-Za-z0-9_-]+/photos/[A-Za-z0-9_-]+$")
_PRICE_MAP = {
    "PRICE_LEVEL_FREE": "Free",
    "PRICE_LEVEL_INEXPENSIVE": "$",
    "PRICE_LEVEL_MODERATE": "$$",
    "PRICE_LEVEL_EXPENSIVE": "$$$",
    "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
}


def _extract_attributes(payload: Dict[str, Any]) -> List[str]:
    attrs: List[str] = []
    checks = (
        ("reservable", "Reservations"),
        ("outdoorSeating", "Patio"),
        ("goodForGroups", "Good for Groups"),
        ("servesCocktails", "Cocktails"),
        ("servesBeer", "Craft Beer"),
        ("dineIn", "Dine-In"),
        ("takeout", "Takeout"),
    )
    for field, label in checks:
        if payload.get(field) is True:
            attrs.append(label)
    return attrs


def get_place_detail(
    conn: sqlite3.Connection,
    place_id: str,
    *,
    name: str = "",
    city: str = "",
    state: str = "",
    category: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    clean_id = (place_id or "").strip()
    if not clean_id:
        raise ValueError("place_id is required.")

    links = build_place_review_links(name or clean_id, city, state, category)
    if clean_id.startswith("osm-"):
        return {
            "place_id": clean_id,
            "source": "OpenStreetMap",
            "name": name or "Place",
            "address": f"{city}, {state}".strip(", "),
            "phone": "",
            "rating": None,
            "review_count": None,
            "price_tier": "",
            "hours": [],
            "editorial_summary": "",
            "review_summary_text": "",
            "review_summary_uri": "",
            "reviews": [],
            "photo_refs": [],
            "attributes": [],
            "website": "",
            "maps_url": links.get("google_maps", ""),
            "review_links": links,
            "cached": False,
        }

    gplaces_key, _ = _get_trip_api_keys()
    cache_key = f"place_detail:v1:{clean_id}"
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=86400 * 7)
        if isinstance(cached, dict) and cached.get("name"):
            cached_out = dict(cached)
            cached_out["cached"] = True
            return cached_out

    if not gplaces_key:
        return {
            "place_id": clean_id,
            "source": "Links Only (No Google Places Key)",
            "name": name or clean_id,
            "address": f"{city}, {state}".strip(", "),
            "phone": "",
            "rating": None,
            "review_count": None,
            "price_tier": "",
            "hours": [],
            "editorial_summary": "",
            "review_summary_text": "",
            "review_summary_uri": "",
            "reviews": [],
            "photo_refs": [],
            "attributes": [],
            "website": "",
            "maps_url": links.get("google_maps", ""),
            "review_links": links,
            "cached": False,
        }

    field_mask = (
        "id,displayName,formattedAddress,rating,userRatingCount,priceLevel,"
        "nationalPhoneNumber,websiteUri,googleMapsUri,"
        "regularOpeningHours.weekdayDescriptions,editorialSummary,"
        "reviews,reviewSummary,reservable,outdoorSeating,goodForGroups,"
        "servesCocktails,servesBeer,dineIn,takeout,photos"
    )
    resp = requests.get(
        f"https://places.googleapis.com/v1/places/{quote(clean_id, safe='')}",
        headers={"X-Goog-Api-Key": gplaces_key, "X-Goog-FieldMask": field_mask},
        timeout=12,
    )
    if resp.status_code != 200:
        raise ValueError(f"Google Places detail returned HTTP {resp.status_code}")

    p = resp.json() or {}
    resolved_name = str((p.get("displayName") or {}).get("text") or name or "Place")
    addr = str(p.get("formattedAddress") or f"{city}, {state}".strip(", "))
    links = build_place_review_links(resolved_name, city or addr, state, category)
    hrs = list(((p.get("regularOpeningHours") or {}).get("weekdayDescriptions") or []))
    rev_sum = p.get("reviewSummary") or {}
    rev_sum_text = str(((rev_sum.get("text") or {}).get("text")) or "").strip()
    rev_sum_uri = str(rev_sum.get("reviewsUri") or p.get("googleMapsUri") or "").strip()

    reviews_out: List[Dict[str, Any]] = []
    for rv in (p.get("reviews") or [])[:5]:
        if not isinstance(rv, dict):
            continue
        txt_obj = rv.get("text") or rv.get("originalText") or {}
        txt = str(txt_obj.get("text") or "").strip()
        if not txt:
            continue
        author_obj = rv.get("authorAttribution") or {}
        reviews_out.append(
            {
                "author": str(author_obj.get("displayName") or "Visitor"),
                "author_url": str(author_obj.get("uri") or ""),
                "rating": float(rv["rating"]) if rv.get("rating") is not None else None,
                "relative_time": str(rv.get("relativePublishTimeDescription") or ""),
                "text": txt,
            }
        )

    photo_refs: List[str] = []
    for ph in (p.get("photos") or [])[:4]:
        if isinstance(ph, dict):
            nm = str(ph.get("name") or "").strip()
            if nm and _PHOTO_REF_RE.match(nm):
                photo_refs.append(nm)

    detail = {
        "place_id": clean_id,
        "source": "Google Places API",
        "name": resolved_name,
        "address": addr,
        "phone": str(p.get("nationalPhoneNumber") or ""),
        "rating": float(p["rating"]) if p.get("rating") is not None else None,
        "review_count": int(p["userRatingCount"]) if p.get("userRatingCount") is not None else None,
        "price_tier": _PRICE_MAP.get(str(p.get("priceLevel") or ""), ""),
        "hours": hrs,
        "editorial_summary": str(((p.get("editorialSummary") or {}).get("text")) or "").strip(),
        "review_summary_text": rev_sum_text,
        "review_summary_uri": rev_sum_uri,
        "reviews": reviews_out,
        "photo_refs": photo_refs,
        "attributes": _extract_attributes(p),
        "website": str(p.get("websiteUri") or ""),
        "maps_url": str(p.get("googleMapsUri") or links.get("google_maps", "")),
        "review_links": links,
        "cached": False,
    }
    save_cache(conn, cache_key, detail)
    return detail


def fetch_place_photo_bytes(photo_ref: str, max_width: int = 640) -> Tuple[bytes, str]:
    clean_ref = (photo_ref or "").strip()
    if not _PHOTO_REF_RE.match(clean_ref):
        raise ValueError("Invalid Google Places photo reference.")
    gplaces_key, _ = _get_trip_api_keys()
    if not gplaces_key:
        raise ValueError("Google Places API key is not configured.")
    clamped = max(120, min(1600, int(max_width)))
    resp = requests.get(
        f"https://places.googleapis.com/v1/{clean_ref}/media",
        params={"maxWidthPx": clamped},
        headers={"X-Goog-Api-Key": gplaces_key},
        timeout=12,
    )
    if resp.status_code != 200 or not resp.content:
        raise ValueError(f"Place photo unavailable (HTTP {resp.status_code}).")
    ctype = str(resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
    return resp.content, ctype


def synthesize_place_reviews(
    conn: sqlite3.Connection,
    *,
    name: str,
    city: str,
    state: str = "",
    category: str = "",
    place_id: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    clean_city = (city or "").strip()
    if not clean_name or not clean_city:
        raise ValueError("Place name and city are required for review synthesis.")

    loc_label = f"{clean_city}, {state}".strip(", ")
    links = build_place_review_links(clean_name, clean_city, state, category)
    cache_key = f"place_verdict:v1:{clean_name.lower()}:{loc_label.lower()}"
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=86400 * 7)
        if isinstance(cached, dict) and cached.get("verdict_headline"):
            out = dict(cached)
            out["cached"] = True
            return out

    gemini_key = _get_gemini_api_key()
    if not gemini_key:
        raise ValueError("Gemini API key is required for cross-site review synthesis.")

    prompt = (
        f"Research public visitor sentiment and dining/travel reviews for '{clean_name}' in {loc_label} "
        f"(category: {category or 'place of interest'}) across Yelp, TripAdvisor, Google Reviews, Eater, Michelin/James Beard guides, and Reddit.\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "verdict_headline": crisp 6-12 word takeaway\n'
        '- "worth_it_rating": one of "Must-Go", "Solid Pick", "Mixed / Situational", or "Tourist Trap"\n'
        '- "consensus_summary": 2-3 sentences summarizing consistent praise and recurring complaints across review sites\n'
        '- "must_order_or_do": array of 3-4 specific standout dishes, exhibits, viewpoints, or experiences\n'
        '- "best_time_to_visit": concise timing advice (avoid crowds, sunset, lunch vs dinner)\n'
        '- "reservation_tip": concise reservation/ticket booking advice (how far ahead, walk-in bar strategy)\n'
        '- "watch_outs": array of 1-3 honest caveats (noise, lines, price, parking, overrated items)\n'
        '- "sources_cited": array of review platforms or guides referenced (e.g. ["Yelp", "TripAdvisor", "Eater", "Reddit"])\n'
    )
    tok = _LAST_LLM_MODEL_USED.set("")
    try:
        parsed = call_gemini_grounded_json(gemini_key, prompt, temperature=0.15, timeout=55)
        model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    finally:
        _LAST_LLM_MODEL_USED.reset(tok)

    def _str_list(val: Any, cap: int = 5) -> List[str]:
        if not isinstance(val, list):
            return []
        return [str(x).strip() for x in val if str(x).strip()][:cap]

    rating = str(parsed.get("worth_it_rating") or "Solid Pick").strip()
    if rating not in ("Must-Go", "Solid Pick", "Mixed / Situational", "Tourist Trap"):
        rating = "Solid Pick"

    out = {
        "name": clean_name,
        "city": loc_label,
        "verdict_headline": str(parsed.get("verdict_headline") or f"{clean_name} — Visitor Consensus").strip(),
        "worth_it_rating": rating,
        "consensus_summary": str(parsed.get("consensus_summary") or "").strip(),
        "must_order_or_do": _str_list(parsed.get("must_order_or_do"), 4),
        "best_time_to_visit": str(parsed.get("best_time_to_visit") or "").strip(),
        "reservation_tip": str(parsed.get("reservation_tip") or "").strip(),
        "watch_outs": _str_list(parsed.get("watch_outs"), 3),
        "sources_cited": _str_list(parsed.get("sources_cited"), 6) or ["Yelp", "TripAdvisor", "Google Reviews"],
        "review_links": links,
        "model": str(model_used),
        "cached": False,
    }
    save_cache(conn, cache_key, out)
    return out


_WIKIVOYAGE_TARGET_SECTIONS = ("Understand", "Get around", "See", "Do", "Eat", "Drink", "Sleep")


def fetch_wikivoyage_guide(
    conn: sqlite3.Connection,
    city: str,
    state: str = "",
    *,
    force: bool = False,
) -> Dict[str, Any]:
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    if not clean_city:
        raise ValueError("City is required.")

    loc_label = f"{clean_city}, {clean_state}".strip(", ")
    cache_key = f"wikivoyage:v1:{loc_label.lower()}"
    if not force:
        cached = load_cache(conn, cache_key, ttl_seconds=86400 * 14)
        if isinstance(cached, dict) and cached.get("sections"):
            c_out = dict(cached)
            c_out["cached"] = True
            return c_out

    candidates = [clean_city]
    if clean_state:
        candidates.insert(0, f"{clean_city}, {clean_state}")
    if clean_city == "Washington":
        candidates = ["Washington, D.C.", "Washington"]

    for page_name in candidates:
        try:
            resp = requests.get(
                "https://en.wikivoyage.org/w/api.php",
                params={"action": "parse", "page": page_name, "prop": "text", "format": "json", "redirects": 1},
                headers=_HEADERS,
                timeout=10,
            )
            resp.encoding = "utf-8"
            if resp.status_code != 200:
                continue
            body = resp.json() or {}
            parse = body.get("parse") or {}
            html_raw = ((parse.get("text") or {}).get("*")) or ""
            if not html_raw:
                continue

            soup = BeautifulSoup(html_raw, "html.parser")
            for tag in soup.select(".mw-editsection, table, .infobox, .noprint, style, script"):
                tag.decompose()

            sections: List[Dict[str, str]] = []
            current_heading = "Overview"
            buckets: Dict[str, List[str]] = {"Overview": []}

            for el in soup.find_all(["h2", "h3", "p", "li"]):
                if el.name in ("h2", "h3"):
                    h_txt = " ".join(el.get_text(" ", strip=True).split())
                    if h_txt:
                        current_heading = h_txt
                        buckets.setdefault(current_heading, [])
                else:
                    txt = " ".join(el.get_text(" ", strip=True).split())
                    if txt and len(txt) > 18:
                        buckets.setdefault(current_heading, []).append(txt)

            # Prioritize clean Wikivoyage travel sections
            for sec_name in ("Overview", *_WIKIVOYAGE_TARGET_SECTIONS):
                matched_key = next((k for k in buckets if sec_name.lower() in k.lower()), None)
                if not matched_key or not buckets[matched_key]:
                    continue
                joined = "\n\n".join(buckets[matched_key][:10])[:1800]
                if joined:
                    sections.append({"heading": sec_name if sec_name == "Overview" else matched_key, "content": joined})

            # Fallback if Wikivoyage had custom headings
            if not sections:
                for k, lines in list(buckets.items())[:6]:
                    if lines:
                        sections.append({"heading": k, "content": "\n\n".join(lines[:8])[:1400]})

            if sections:
                resolved_title = str(parse.get("title") or clean_city)
                wiki_slug = quote(resolved_title.replace(" ", "_"))
                out = {
                    "title": resolved_title,
                    "city": clean_city,
                    "state": clean_state,
                    "source": "Wikivoyage",
                    "url": f"https://en.wikivoyage.org/wiki/{wiki_slug}",
                    "thumbnail_url": "",
                    "summary": sections[0]["content"][:480],
                    "sections": sections,
                    "cached": False,
                }
                save_cache(conn, cache_key, out)
                return out
        except Exception:
            continue

    wp = fetch_city_guide_summary(conn, clean_city, clean_state)
    return {
        "title": wp.get("title") or loc_label,
        "city": clean_city,
        "state": clean_state,
        "source": "Wikipedia",
        "url": wp.get("url") or "",
        "thumbnail_url": wp.get("thumbnail_url") or "",
        "summary": wp.get("extract") or f"No Wikivoyage guide extract found yet for {loc_label}.",
        "sections": [{"heading": "Overview", "content": wp.get("extract")}] if wp.get("extract") else [],
        "cached": False,
    }


def search_national_parks(
    conn: sqlite3.Connection,
    *,
    state_code: str = "",
    query: str = "",
    force: bool = False,
) -> Dict[str, Any]:
    clean_st = (state_code or "").strip().upper()
    clean_q = (query or "").strip()
    nps_key = _get_nps_api_key()
    warnings: List[str] = []

    if nps_key:
        cache_key = f"nps_parks:v1:{clean_st}:{clean_q.lower()}"
        if not force:
            cached = load_cache(conn, cache_key, ttl_seconds=86400)
            if isinstance(cached, dict) and cached.get("parks") is not None:
                return cached
        try:
            params: Dict[str, Any] = {"limit": 25}
            if clean_st:
                params["stateCode"] = clean_st
            if clean_q:
                params["q"] = clean_q
            r = requests.get(
                "https://developer.nps.gov/api/v1/parks",
                params=params,
                headers={**_HEADERS, "X-Api-Key": nps_key},
                timeout=12,
            )
            r.encoding = "utf-8"
            if r.status_code == 200:
                alerts_by_code: Dict[str, List[Dict[str, str]]] = {}
                try:
                    al_params: Dict[str, Any] = {"limit": 50}
                    if clean_st:
                        al_params["stateCode"] = clean_st
                    r_al = requests.get(
                        "https://developer.nps.gov/api/v1/alerts",
                        params=al_params,
                        headers={**_HEADERS, "X-Api-Key": nps_key},
                        timeout=10,
                    )
                    r_al.encoding = "utf-8"
                    if r_al.status_code == 200:
                        for al in (r_al.json() or {}).get("data") or []:
                            pc = str(al.get("parkCode") or "").lower()
                            if pc:
                                alerts_by_code.setdefault(pc, []).append(
                                    {
                                        "title": str(al.get("title") or "Park Alert"),
                                        "category": str(al.get("category") or ""),
                                        "description": str(al.get("description") or "")[:240],
                                    }
                                )
                except requests.RequestException:
                    pass

                parks_out: List[Dict[str, Any]] = []
                for pk in (r.json() or {}).get("data") or []:
                    pc = str(pk.get("parkCode") or "").lower()
                    full_name = str(pk.get("fullName") or pk.get("name") or "National Park")
                    fees = pk.get("entranceFees") or []
                    fee_txt = f"${fees[0].get('cost')} ({fees[0].get('title')})" if fees and isinstance(fees[0], dict) else ""
                    acts = [str(a.get("name") or "") for a in (pk.get("activities") or [])[:5] if isinstance(a, dict) and a.get("name")]
                    parks_out.append(
                        {
                            "park_code": pc,
                            "full_name": full_name,
                            "states": str(pk.get("states") or clean_st),
                            "country": "US",
                            "lat": float(pk["latitude"]) if pk.get("latitude") else None,
                            "lon": float(pk["longitude"]) if pk.get("longitude") else None,
                            "designation": str(pk.get("designation") or "National Park"),
                            "best_months": "",
                            "description": str(pk.get("description") or ""),
                            "highlights": acts,
                            "alerts": alerts_by_code.get(pc, [])[:3],
                            "entrance_fee": fee_txt,
                            "url": str(pk.get("url") or f"https://www.nps.gov/{pc}/index.htm"),
                            "alltrails_url": f"https://www.alltrails.com/search?q={quote_plus(full_name)}",
                        }
                    )
                out = {
                    "source": "National Park Service API",
                    "nps_configured": True,
                    "state_code": clean_st,
                    "query": clean_q,
                    "warnings": warnings,
                    "parks": parks_out,
                }
                save_cache(conn, cache_key, out)
                return out
            warnings.append(f"NPS API returned HTTP {r.status_code}; showing curated Parks directory.")
        except requests.RequestException as exc:
            warnings.append(f"NPS API unavailable ({exc}); showing curated Parks directory.")

    filtered = []
    q_low = clean_q.lower()
    for pk in STARTER_NATIONAL_PARKS:
        if clean_st and clean_st not in [s.strip().upper() for s in str(pk.get("states") or "").split(",")]:
            continue
        blob = f"{pk['full_name']} {pk['states']} {pk['description']} {' '.join(pk['highlights'])}".lower()
        if q_low and q_low not in blob:
            continue
        filtered.append(
            {
                **pk,
                "designation": "Parks Canada" if pk.get("country") == "CA" else "National Park",
                "alerts": [],
                "entrance_fee": "",
                "alltrails_url": f"https://www.alltrails.com/search?q={quote_plus(pk['full_name'])}",
            }
        )
    return {
        "source": "Curated U.S. & Canada Parks Directory",
        "nps_configured": bool(nps_key),
        "state_code": clean_st,
        "query": clean_q,
        "warnings": warnings,
        "parks": filtered,
    }


def _estimate_drive_hours(miles: Optional[float]) -> Optional[float]:
    if miles is None:
        return None
    road_miles = miles * 1.18
    return round(road_miles / 58.0, 1)


def _season_for_month(month_num: Optional[int]) -> str:
    if not month_num:
        return "Flexible"
    if month_num in (3, 4, 5):
        return "Spring"
    if month_num in (6, 7, 8):
        return "Summer"
    if month_num in (9, 10, 11):
        return "Fall"
    return "Winter"


def _month_number(raw: str) -> Optional[int]:
    val = (raw or "").strip().lower()
    if not val:
        return None
    if val.isdigit():
        num = int(val)
        return num if 1 <= num <= 12 else None
    months = {
        "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
        "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
        "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
        "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    }
    return months.get(val)


def suggest_trips(
    conn: sqlite3.Connection,
    *,
    home_city: str = "",
    home_airport: str = "",
    travel_radius: str = "anywhere_na",
    vibes: Optional[List[str]] = None,
    month: str = "",
    days: int = 3,
    budget_usd: float = 1800.0,
    custom_prompt: str = "",
    mode: str = "instant",
    force: bool = False,
) -> Dict[str, Any]:
    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
        default_hc = str(cfg.get("home_city") or "").strip()
        default_ha = str(cfg.get("home_airport") or "").strip().upper()
    finally:
        core_conn.close()

    eff_home_city = (home_city or default_hc or "Indianapolis, IN").strip()
    eff_home_air = (home_airport or default_ha or "IND").strip().upper()
    gemini_key = _get_gemini_api_key()
    clean_vibes = [v.strip().lower() for v in (vibes or []) if v and v.strip()]
    m_num = _month_number(month)
    warnings: List[str] = []

    home_lat, home_lon = 39.7684, -86.1581
    try:
        hgeo = geocode_place(conn, eff_home_city)
        home_lat, home_lon = float(hgeo["lat"]), float(hgeo["lon"])
    except Exception:
        pass

    radar = list(SEASONAL_RADAR_DECKS)
    if m_num:
        radar.sort(key=lambda d: (0 if m_num in d.get("months", []) else 1))

    if mode == "ai":
        if not gemini_key:
            warnings.append("Gemini API key not configured; showing instant curated matches instead.")
        else:
            cache_sig = json.dumps(
                {
                    "hc": eff_home_city.lower(),
                    "rad": travel_radius,
                    "v": sorted(clean_vibes),
                    "m": month.lower(),
                    "d": days,
                    "b": round(budget_usd, -2),
                    "q": custom_prompt.strip().lower(),
                },
                sort_keys=True,
            )
            cache_key = f"discover_ai:v1:{abs(hash(cache_sig))}"
            if not force:
                cached = load_cache(conn, cache_key, ttl_seconds=86400)
                if isinstance(cached, dict) and cached.get("suggestions"):
                    c_out = dict(cached)
                    c_out["cached"] = True
                    return c_out

            radius_desc = {
                "drive_4h": f"strictly within a 4-hour drive (~250 miles) of {eff_home_city}",
                "drive_8h": f"within an 8-hour drive (~520 miles) of {eff_home_city}",
                "flight_short": f"easy short nonstop/1-stop flight or road trip from {eff_home_city} ({eff_home_air})",
                "anywhere_na": f"anywhere across the U.S. or Canada departing from {eff_home_city} ({eff_home_air})",
            }.get(travel_radius, "across the U.S. and Canada")

            prompt = (
                f"You are an expert North American trip curator designing personalized U.S. and Canada trips from {eff_home_city} ({eff_home_air}).\n"
                f"Preferences: {days} days, approx ${budget_usd:.0f} total budget, travel window: {month or 'flexible'}, "
                f"distance constraint: {radius_desc}, vibes: {', '.join(clean_vibes) or 'balanced food, culture & sights'}.\n"
                + (f"Specific user request: {custom_prompt.strip()}\n\n" if custom_prompt.strip() else "\n")
                + "Return a valid JSON object with a single key \"suggestions\" containing 6 diverse, high-conviction U.S. or Canadian trip pitches:\n"
                "Each item must have:\n"
                '- "title": evocative trip title (e.g. "Asheville Blue Ridge & Tapas Escape")\n'
                '- "destination_city": city or park gateway name\n'
                '- "destination_state": 2-letter US state or Canadian province code\n'
                '- "country": "US" or "CA"\n'
                '- "airport": nearest 3-letter airport code\n'
                '- "target_season": best season or month\n'
                '- "vibes": array of 2-4 vibe tags\n'
                '- "est_days": integer\n'
                '- "est_budget_usd": number\n'
                '- "flight_note": concise drive vs flight note from home base\n'
                '- "hook": 2 sentences explaining why this trip fits right now\n'
                '- "signature_eat": 1 standout local restaurant or food experience to book\n'
                '- "highlights": array of 3-4 specific must-see attractions/parks/ballparks\n'
            )
            try:
                parsed = call_gemini_grounded_json(gemini_key, prompt, temperature=0.25, timeout=60)
                raw_sugs = parsed.get("suggestions") or []
                ai_items: List[Dict[str, Any]] = []
                for idx, item in enumerate(raw_sugs[:6]):
                    if not isinstance(item, dict) or not item.get("destination_city"):
                        continue
                    dc = str(item.get("destination_city") or "").strip()
                    ds = str(item.get("destination_state") or "").strip()
                    dlat, dlon = None, None
                    dist_mi = None
                    drv_hrs = None
                    try:
                        g = geocode_place(conn, f"{dc} {ds}".strip())
                        dlat, dlon = float(g["lat"]), float(g["lon"])
                        dist_mi = int(round(haversine_miles(home_lat, home_lon, dlat, dlon)))
                        drv_hrs = _estimate_drive_hours(dist_mi)
                    except Exception:
                        pass
                    t_links = build_travel_links(eff_home_city, eff_home_air, dc, ds, str(item.get("airport") or ""), "", "")
                    r_links = build_place_review_links(dc, dc, ds, "dining")
                    ai_items.append(
                        {
                            "id": f"ai-{idx}-{abs(hash(dc + ds)) % 99999}",
                            "title": str(item.get("title") or f"{dc} Getaway"),
                            "destination_city": dc,
                            "destination_state": ds,
                            "country": str(item.get("country") or ("CA" if ds in {"ON", "QC", "BC", "AB", "NS", "MB", "SK"} else "US")),
                            "lat": dlat,
                            "lon": dlon,
                            "airport": str(item.get("airport") or ""),
                            "target_season": str(item.get("target_season") or _season_for_month(m_num)),
                            "vibes": [str(v).strip() for v in (item.get("vibes") or clean_vibes)][:4],
                            "est_days": int(item.get("est_days") or days),
                            "est_budget_usd": float(item.get("est_budget_usd") or budget_usd),
                            "distance_miles": dist_mi,
                            "drive_hours": drv_hrs,
                            "flight_note": str(item.get("flight_note") or ""),
                            "hook": str(item.get("hook") or ""),
                            "signature_eat": str(item.get("signature_eat") or ""),
                            "highlights": [str(h).strip() for h in (item.get("highlights") or []) if str(h).strip()][:4],
                            "travel_links": t_links,
                            "review_links": r_links,
                            "source": "Gemini Trip Finder",
                        }
                    )
                if ai_items:
                    out = {
                        "home_city": eff_home_city,
                        "home_airport": eff_home_air,
                        "mode_used": "ai",
                        "gemini_configured": True,
                        "suggestions": ai_items,
                        "seasonal_radar": radar,
                        "warnings": warnings,
                        "cached": False,
                    }
                    save_cache(conn, cache_key, out)
                    return out
            except Exception as exc:
                warnings.append(f"AI Trip Finder unavailable ({exc}); showing instant catalog matches.")

    # Fast instant U.S. + Canada catalog ranking
    scored: List[Tuple[float, Dict[str, Any]]] = []
    q_low = custom_prompt.strip().lower()
    for c in US_CITIES:
        key = f"{c['city']}, {c['state']}"
        if key == f"{eff_home_city}":
            continue
        meta = CITY_DISCOVERY_META.get(key) or {}
        dist_mi = int(round(haversine_miles(home_lat, home_lon, float(c["lat"]), float(c["lon"]))))
        if dist_mi < 25:
            continue
        drv_hrs = _estimate_drive_hours(dist_mi)
        if travel_radius == "drive_4h" and dist_mi > 265:
            continue
        if travel_radius == "drive_8h" and dist_mi > 540:
            continue

        c_vibes = list(meta.get("vibes") or (["sports", "food"] if c.get("mlb_teams") else ["food", "city"]))
        best_months = list(meta.get("best_months") or [4, 5, 6, 9, 10])
        daily = float(meta.get("avg_daily_usd") or 300)
        est_cost = round(daily * days, -1)

        score = 50.0
        for v in clean_vibes:
            if any(v in cv or cv in v for cv in c_vibes):
                score += 18.0
        if m_num and m_num in best_months:
            score += 14.0
        if est_cost <= budget_usd * 1.15:
            score += 8.0
        else:
            score -= min(18.0, (est_cost - budget_usd) / 80.0)
        if q_low and (q_low in key.lower() or q_low in str(meta.get("highlight") or "").lower()):
            score += 25.0
        if meta:
            score += 6.0

        team_bits = [t["stadium"] for t in c.get("mlb_teams") or []]
        hl_text = str(meta.get("highlight") or f"Explore {c['city']}, {c['state']} neighborhoods, local dining, and landmarks.")
        highlights = [p.strip() for p in re.split(r",|&", hl_text) if p.strip()][:4]
        if team_bits and team_bits[0] not in highlights:
            highlights = [team_bits[0], *highlights][:4]

        t_links = build_travel_links(eff_home_city, eff_home_air, c["city"], c["state"], c["airport"], "", "")
        r_links = build_place_review_links(c["city"], c["city"], c["state"], "dining")
        flight_note = (
            f"~{drv_hrs}h drive ({dist_mi} mi)"
            if (drv_hrs is not None and drv_hrs <= 7.5)
            else f"{dist_mi} mi · Fly {eff_home_air} → {c['airport']}"
        )
        scored.append(
            (
                score,
                {
                    "id": f"cat-{c['city'].lower().replace(' ', '-')}-{c['state'].lower()}",
                    "title": f"{c['city']} {'& ' + team_bits[0] if team_bits else 'Discovery'} Escape",
                    "destination_city": c["city"],
                    "destination_state": c["state"],
                    "country": str(c.get("country") or "US"),
                    "lat": float(c["lat"]),
                    "lon": float(c["lon"]),
                    "airport": c["airport"],
                    "target_season": _season_for_month(best_months[0]) if best_months else "Spring / Fall",
                    "vibes": c_vibes[:4],
                    "est_days": days,
                    "est_budget_usd": est_cost,
                    "distance_miles": dist_mi,
                    "drive_hours": drv_hrs,
                    "flight_note": flight_note,
                    "hook": hl_text,
                    "signature_eat": f"Top-rated {c['city']} local restaurants & dining districts",
                    "highlights": highlights,
                    "travel_links": t_links,
                    "review_links": r_links,
                    "source": "Wayfinder Catalog",
                },
            )
        )

    scored.sort(key=lambda pair: (-pair[0], pair[1].get("distance_miles") or 9999))
    return {
        "home_city": eff_home_city,
        "home_airport": eff_home_air,
        "mode_used": "instant",
        "gemini_configured": bool(gemini_key),
        "suggestions": [item for _, item in scored[:12]],
        "seasonal_radar": radar,
        "warnings": warnings,
        "cached": False,
    }


def draft_trip_from_idea(conn: sqlite3.Connection, payload: Dict[str, Any]) -> int:
    """Create a complete starter trip + Day 1..N stops, budget estimates, and packing list; returns trip_id."""
    dest_city = str(payload.get("destination_city") or "").strip()
    dest_state = str(payload.get("destination_state") or "").strip()
    if not dest_city:
        raise ValueError("destination_city is required.")

    start_date = str(payload.get("start_date") or "").strip()
    end_date = str(payload.get("end_date") or "").strip()
    if not start_date or not end_date:
        raise ValueError("start_date and end_date are required.")

    lat = payload.get("lat")
    lon = payload.get("lon")
    airport = str(payload.get("airport") or "").strip().upper()
    if lat is None or lon is None:
        geo = geocode_place(conn, f"{dest_city} {dest_state}".strip())
        lat, lon = float(geo["lat"]), float(geo["lon"])
        dest_city = geo["city"]
        dest_state = dest_state or geo.get("state") or ""
        airport = airport or str(geo.get("airport") or "")

    try:
        d1 = datetime.strptime(start_date[:10], "%Y-%m-%d").date()
        d2 = datetime.strptime(end_date[:10], "%Y-%m-%d").date()
        num_days = max(1, min(14, (d2 - d1).days + 1))
    except Exception:
        num_days = 3

    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
        home_city = str(cfg.get("home_city") or "").strip()
        home_air = str(cfg.get("home_airport") or "").strip().upper()
    finally:
        core_conn.close()

    trip_name = str(payload.get("name") or f"{dest_city} Discovery Trip").strip()
    budget = float(payload.get("budget_usd") or 1600.0)
    highlights = [str(h).strip() for h in (payload.get("highlights") or []) if str(h).strip()]
    vibes = [str(v).strip() for v in (payload.get("vibes") or []) if str(v).strip()]
    hook = str(payload.get("hook") or "").strip()
    now = datetime.now(timezone.utc).isoformat()

    cur = conn.execute(
        """
        INSERT INTO trips (
            name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
            home_city, home_airport, travel_mode, travelers_group,
            start_date, end_date, budget_usd, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            trip_name,
            dest_city,
            dest_state,
            float(lat),
            float(lon),
            airport,
            home_city,
            home_air,
            "both",
            "couple",
            start_date[:10],
            end_date[:10],
            budget,
            hook or f"Auto-drafted {num_days}-day itinerary for {dest_city}, {dest_state}.",
            now,
            now,
        ),
    )
    trip_id = int(cur.lastrowid)

    drafted_stops: List[Dict[str, Any]] = []
    drafted_expenses: List[Dict[str, Any]] = []
    gemini_key = _get_gemini_api_key()
    use_ai = bool(payload.get("use_ai", True) and gemini_key)

    if use_ai:
        prompt = (
            f"Draft a realistic, well-paced {num_days}-day trip itinerary for {dest_city}, {dest_state} ({start_date} to {end_date}), "
            f"budget ~${budget:.0f}, vibes: {', '.join(vibes) or 'top food, sights & outdoors'}.\n"
            + (f"Incorporate these highlights if appropriate: {', '.join(highlights)}\n\n" if highlights else "\n")
            + "Return a valid JSON object:\n"
            '- "items": 2-4 stops per day across days 1..' + str(num_days) + ', each with {"day_number": int, "category": one of "hotel"|"dining"|"museum"|"attraction"|"sports"|"transport", "title": str, "start_time": "HH:MM", "end_time": "HH:MM", "venue_name": str, "address": str, "cost_usd": number, "notes": str}\n'
            '- "expenses": 3-4 budget estimate rows, each with {"category": "lodging"|"dining"|"attractions"|"transport", "label": str, "amount_usd": number}\n'
        )
        try:
            parsed = call_gemini_json(gemini_key, prompt, temperature=0.25, timeout=45)
            for idx, it in enumerate(parsed.get("items") or []):
                if not isinstance(it, dict) or not it.get("title"):
                    continue
                dnum = max(1, min(num_days, int(it.get("day_number") or 1)))
                drafted_stops.append(
                    {
                        "day_number": dnum,
                        "sort_order": idx,
                        "category": str(it.get("category") or "attraction").lower(),
                        "title": str(it.get("title") or "Stop").strip(),
                        "start_time": str(it.get("start_time") or "")[:10],
                        "end_time": str(it.get("end_time") or "")[:10],
                        "venue_name": str(it.get("venue_name") or it.get("title") or "").strip(),
                        "address": str(it.get("address") or f"{dest_city}, {dest_state}").strip(),
                        "lat": float(lat),
                        "lon": float(lon),
                        "cost_usd": max(0.0, float(it.get("cost_usd") or 0.0)),
                        "notes": str(it.get("notes") or "").strip(),
                    }
                )
            for ex in parsed.get("expenses") or []:
                if isinstance(ex, dict) and ex.get("label"):
                    drafted_expenses.append(
                        {
                            "category": str(ex.get("category") or "other").lower(),
                            "label": str(ex.get("label") or "").strip(),
                            "amount_usd": max(0.0, float(ex.get("amount_usd") or 0.0)),
                        }
                    )
        except Exception:
            drafted_stops = []

    if not drafted_stops:
        # Deterministic fallback using places search or highlights
        for idx, hl in enumerate(highlights[: max(3, num_days * 2)]):
            dnum = (idx % num_days) + 1
            drafted_stops.append(
                {
                    "day_number": dnum,
                    "sort_order": idx,
                    "category": "attraction",
                    "title": hl,
                    "start_time": "10:00" if idx % 2 == 0 else "14:00",
                    "end_time": "12:00" if idx % 2 == 0 else "16:30",
                    "venue_name": hl,
                    "address": f"{dest_city}, {dest_state}",
                    "lat": float(lat),
                    "lon": float(lon),
                    "cost_usd": 35.0,
                    "notes": "Starter stop from Wayfinder Discover",
                }
            )
        try:
            dining_res = search_places(conn, dest_city, dest_state, float(lat), float(lon), category="dining", force=False)
            for d_idx, dp in enumerate((dining_res.get("places") or [])[:num_days]):
                drafted_stops.append(
                    {
                        "day_number": d_idx + 1,
                        "sort_order": 50 + d_idx,
                        "category": "dining",
                        "title": f"Dinner: {dp['name']}",
                        "start_time": "19:00",
                        "end_time": "20:30",
                        "venue_name": dp["name"],
                        "address": dp.get("address") or f"{dest_city}, {dest_state}",
                        "lat": float(dp.get("lat") or lat),
                        "lon": float(dp.get("lon") or lon),
                        "cost_usd": 85.0,
                        "notes": f"Rated {dp['rating']}★" if dp.get("rating") else "Local dining pick",
                    }
                )
        except Exception:
            pass

    for st in drafted_stops:
        conn.execute(
            """
            INSERT INTO trip_items (
                trip_id, day_number, sort_order, category, title, start_time, end_time,
                venue_name, address, lat, lon, cost_usd, booking_status, confirmation_code,
                external_url, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', '', '', ?, ?)
            """,
            (
                trip_id,
                st["day_number"],
                st["sort_order"],
                st["category"],
                st["title"],
                st["start_time"],
                st["end_time"],
                st["venue_name"],
                st["address"],
                st["lat"],
                st["lon"],
                st["cost_usd"],
                st["notes"],
                now,
            ),
        )

    if not drafted_expenses:
        nights = max(1, num_days - 1)
        drafted_expenses = [
            {"category": "lodging", "label": f"Hotel / Stay ({nights} nights est.)", "amount_usd": round(budget * 0.45, 0)},
            {"category": "dining", "label": f"Dining & Coffee ({num_days} days est.)", "amount_usd": round(budget * 0.25, 0)},
            {"category": "attractions", "label": "Tickets, Parks & Museums est.", "amount_usd": round(budget * 0.15, 0)},
        ]
    for ex in drafted_expenses:
        conn.execute(
            "INSERT INTO trip_expenses (trip_id, category, label, amount_usd, is_booked, notes, created_at) VALUES (?, ?, ?, ?, 0, 'Starter estimate', ?)",
            (trip_id, ex["category"], ex["label"], ex["amount_usd"], now),
        )

    try:
        wx = fetch_trip_weather(conn, float(lat), float(lon), start_date[:10], end_date[:10])
    except Exception:
        wx = {"days": [], "packing_hints": []}
    for pk in generate_smart_packing_suggestions(
        {"destination_city": dest_city, "destination_state": dest_state, "start_date": start_date[:10], "end_date": end_date[:10]},
        wx,
        drafted_stops,
    ):
        conn.execute(
            "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, 0, ?)",
            (trip_id, pk["category"], pk["item_name"], now),
        )

    conn.commit()
    return trip_id


def _normalize_priority(raw: str) -> str:
    p = (raw or "someday").strip().lower()
    if p in ("next_up", "someday", "visited"):
        return p
    return "someday"


def compute_trip_is_completed(status: str, end_date: str) -> bool:
    clean_status = (status or "auto").strip().lower()
    if clean_status == "completed":
        return True
    if clean_status == "active":
        return False
    clean_end = (end_date or "").strip()[:10]
    if not clean_end:
        return False
    return clean_end < datetime.now(timezone.utc).date().isoformat()


def list_bucket(conn: sqlite3.Connection) -> Dict[str, Any]:
    idea_rows = conn.execute(
        """
        SELECT * FROM trip_ideas
        ORDER BY
            CASE priority WHEN 'next_up' THEN 0 WHEN 'someday' THEN 1 ELSE 2 END ASC,
            id DESC
        """
    ).fetchall()
    ideas = []
    for r in idea_rows:
        ideas.append(
            {
                "id": int(r["id"]),
                "title": str(r["title"]),
                "destination_city": str(r["destination_city"]),
                "destination_state": str(r["destination_state"] or ""),
                "country": str(r["country"] or "US"),
                "lat": float(r["lat"]) if r["lat"] is not None else None,
                "lon": float(r["lon"]) if r["lon"] is not None else None,
                "airport": str(r["airport"] or ""),
                "target_season": str(r["target_season"] or ""),
                "vibes": json.loads(r["vibes_json"] or "[]"),
                "est_days": int(r["est_days"] or 3),
                "est_budget_usd": float(r["est_budget_usd"] or 1500.0),
                "drive_hours": float(r["drive_hours"]) if r["drive_hours"] is not None else None,
                "flight_note": str(r["flight_note"] or ""),
                "hook": str(r["hook"] or ""),
                "highlights": json.loads(r["highlights_json"] or "[]"),
                "notes": str(r["notes"] or ""),
                "source": str(r["source"] or "discover"),
                "priority": _normalize_priority(str(r["priority"] or "someday")),
                "pack_id": str(r["pack_id"] or ""),
                "created_at": str(r["created_at"]),
            }
        )

    place_rows = conn.execute("SELECT * FROM trip_saved_places ORDER BY id DESC").fetchall()
    places = []
    for r in place_rows:
        places.append(
            {
                "id": int(r["id"]),
                "place_id": str(r["place_id"] or ""),
                "name": str(r["name"]),
                "category": str(r["category"] or "attraction"),
                "destination_city": str(r["destination_city"] or ""),
                "destination_state": str(r["destination_state"] or ""),
                "address": str(r["address"] or ""),
                "lat": float(r["lat"]) if r["lat"] is not None else None,
                "lon": float(r["lon"]) if r["lon"] is not None else None,
                "rating": float(r["rating"]) if r["rating"] is not None else None,
                "review_count": int(r["review_count"]) if r["review_count"] is not None else None,
                "price_tier": str(r["price_tier"] or ""),
                "summary": str(r["summary"] or ""),
                "website": str(r["website"] or ""),
                "maps_url": str(r["maps_url"] or ""),
                "review_links": json.loads(r["review_links_json"] or "{}"),
                "notes": str(r["notes"] or ""),
                "created_at": str(r["created_at"]),
            }
        )
    return {"ideas": ideas, "places": places}


def list_bucket_packs(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    existing_cities = {
        (str(r["destination_city"] or "").strip().lower(), str(r["destination_state"] or "").strip().lower())
        for r in conn.execute("SELECT destination_city, destination_state FROM trip_ideas").fetchall()
    }
    packs_out: List[Dict[str, Any]] = []
    for p in BUCKET_STARTER_PACKS:
        ideas = p.get("ideas") or []
        places = p.get("places") or []
        already = sum(
            1
            for it in ideas
            if (str(it.get("destination_city") or "").strip().lower(), str(it.get("destination_state") or "").strip().lower())
            in existing_cities
        )
        packs_out.append(
            {
                "id": str(p["id"]),
                "name": str(p["name"]),
                "description": str(p["description"]),
                "idea_count": len(ideas),
                "place_count": len(places),
                "already_added_ideas": already,
                "preview_cities": [
                    f"{it['destination_city']}, {it['destination_state']}".strip(", ")
                    for it in ideas[:4]
                ],
            }
        )
    return packs_out


def apply_bucket_pack(conn: sqlite3.Connection, pack_id: str) -> Dict[str, Any]:
    pack = get_bucket_starter_pack(pack_id)
    if not pack:
        raise ValueError(f"Unknown Bucket List starter pack: {pack_id}")

    now = datetime.now(timezone.utc).isoformat()
    ideas_added = 0
    places_added = 0
    skipped = 0

    for idea in pack.get("ideas") or []:
        city = str(idea.get("destination_city") or "").strip()
        state = str(idea.get("destination_state") or "").strip()
        if not city:
            continue
        existing = conn.execute(
            "SELECT id FROM trip_ideas WHERE lower(destination_city) = lower(?) AND lower(destination_state) = lower(?)",
            (city, state),
        ).fetchone()
        if existing:
            skipped += 1
            continue
        city_meta = lookup_us_city(f"{city}, {state}" if state else city)
        lat = float(city_meta["lat"]) if city_meta else None
        lon = float(city_meta["lon"]) if city_meta else None
        airport = str(city_meta.get("airport") or "") if city_meta else ""
        conn.execute(
            """
            INSERT INTO trip_ideas (
                title, destination_city, destination_state, country, lat, lon, airport,
                target_season, vibes_json, est_days, est_budget_usd, drive_hours, flight_note,
                hook, highlights_json, notes, source, priority, pack_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '', ?, ?, '', 'starter_pack', ?, ?, ?)
            """,
            (
                str(idea.get("title") or f"{city} Getaway"),
                city,
                state,
                str(idea.get("country") or "US"),
                lat,
                lon,
                airport,
                str(idea.get("target_season") or ""),
                json.dumps(idea.get("vibes") or []),
                int(idea.get("est_days") or 3),
                float(idea.get("est_budget_usd") or 1500.0),
                str(idea.get("hook") or ""),
                json.dumps(idea.get("highlights") or []),
                _normalize_priority(str(idea.get("priority") or "someday")),
                str(pack["id"]),
                now,
            ),
        )
        ideas_added += 1

    for pl in pack.get("places") or []:
        name = str(pl.get("name") or "").strip()
        city = str(pl.get("destination_city") or "").strip()
        state = str(pl.get("destination_state") or "").strip()
        if not name:
            continue
        existing = conn.execute(
            "SELECT id FROM trip_saved_places WHERE lower(name) = lower(?) AND lower(destination_city) = lower(?)",
            (name, city),
        ).fetchone()
        if existing:
            skipped += 1
            continue
        city_meta = lookup_us_city(f"{city}, {state}" if state else city)
        lat = float(city_meta["lat"]) if city_meta else None
        lon = float(city_meta["lon"]) if city_meta else None
        category = str(pl.get("category") or "dining")
        links = build_place_review_links(name, city, state, category)
        conn.execute(
            """
            INSERT INTO trip_saved_places (
                place_id, name, category, destination_city, destination_state, address,
                lat, lon, rating, review_count, price_tier, summary, website, maps_url,
                review_links_json, notes, created_at
            ) VALUES ('', ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, '', ?, ?, '', ?)
            """,
            (
                name,
                category,
                city,
                state,
                f"{city}, {state}".strip(", "),
                lat,
                lon,
                float(pl["rating"]) if pl.get("rating") is not None else None,
                str(pl.get("price_tier") or ""),
                str(pl.get("summary") or ""),
                links.get("google_maps", ""),
                json.dumps(links),
                now,
            ),
        )
        places_added += 1

    conn.commit()
    return {
        "pack_id": str(pack["id"]),
        "pack_name": str(pack["name"]),
        "ideas_added": ideas_added,
        "places_added": places_added,
        "skipped": skipped,
    }


def mark_matching_ideas_visited(conn: sqlite3.Connection, city: str, state: str = "") -> int:
    clean_city = (city or "").strip()
    clean_state = (state or "").strip()
    if not clean_city:
        return 0
    if clean_state:
        cur = conn.execute(
            """
            UPDATE trip_ideas
            SET priority = 'visited'
            WHERE lower(destination_city) = lower(?)
              AND (destination_state = '' OR lower(destination_state) = lower(?))
              AND priority != 'visited'
            """,
            (clean_city, clean_state),
        )
    else:
        cur = conn.execute(
            """
            UPDATE trip_ideas
            SET priority = 'visited'
            WHERE lower(destination_city) = lower(?)
              AND priority != 'visited'
            """,
            (clean_city,),
        )
    conn.commit()
    return int(cur.rowcount or 0)


def generate_bucket_ideas(conn: sqlite3.Connection, *, prompt: str = "", count: int = 5) -> Dict[str, Any]:
    api_key = _get_gemini_api_key()
    if not api_key:
        raise ValueError("Gemini API key is required for the AI Bucket List Builder. Add it in System Settings.")

    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
        home_city = str(cfg.get("home_city") or "Indianapolis, IN").strip() or "Indianapolis, IN"
        home_airport = str(cfg.get("home_airport") or "IND").strip() or "IND"
    finally:
        core_conn.close()

    trip_rows = conn.execute("SELECT destination_city, destination_state, status, end_date, trip_rating FROM trips").fetchall()
    excluded: List[str] = []
    excluded_low: set[str] = set()
    loved_refs: List[str] = []
    for r in trip_rows:
        c = str(r["destination_city"] or "").strip()
        s = str(r["destination_state"] or "").strip()
        if c:
            lbl = f"{c}, {s}".strip(", ")
            if c.lower() not in excluded_low:
                excluded.append(lbl)
                excluded_low.add(c.lower())
            if compute_trip_is_completed(str(r["status"] or "auto"), str(r["end_date"] or "")) and (r["trip_rating"] or 0) >= 4:
                loved_refs.append(lbl)

    idea_rows = conn.execute("SELECT destination_city, destination_state FROM trip_ideas").fetchall()
    for r in idea_rows:
        c = str(r["destination_city"] or "").strip()
        s = str(r["destination_state"] or "").strip()
        if c and c.lower() not in excluded_low:
            excluded.append(f"{c}, {s}".strip(", "))
            excluded_low.add(c.lower())

    clean_prompt = (prompt or "").strip() or "Balanced mix of driveable weekenders, iconic food cities, baseball towns, and scenic national parks"
    req_count = max(2, min(8, int(count)))

    ai_prompt = f"""You are a North American travel curator helping build a Bucket List from {home_city} (airport {home_airport}).
User request: "{clean_prompt}"
Past favorites they rated 4-5 stars: {', '.join(loved_refs) if loved_refs else 'None logged yet'}.
STRICT EXCLUSION LIST — DO NOT suggest any of these cities (already visited or already on their Bucket List):
{', '.join(excluded) if excluded else 'None'}

Return strictly JSON with:
{{
  "ideas": [
    {{
      "title": "Short evocative trip title",
      "destination_city": "City",
      "destination_state": "2-letter US state or Canadian province",
      "country": "US or CA",
      "target_season": "Best window e.g. Sep–Oct",
      "vibes": ["food", "outdoors"],
      "est_days": 3,
      "est_budget_usd": 1600,
      "hook": "1-2 sentence pitch of why it fits",
      "highlights": ["Top spot 1", "Top spot 2", "Top spot 3"],
      "priority": "next_up or someday"
    }}
  ],
  "places": [
    {{
      "name": "Specific iconic restaurant or landmark in one of the suggested cities",
      "category": "dining or attraction",
      "destination_city": "Matching City",
      "destination_state": "2-letter state/province",
      "price_tier": "$$ or $$$",
      "summary": "Why it is a must-visit spot and what to order/see"
    }}
  ]
}}
Generate exactly {req_count} US/Canada ideas and {min(6, req_count + 1)} iconic restaurants/spots."""

    raw = call_gemini_json(api_key, ai_prompt, timeout=60, temperature=0.45)
    ideas_in = raw.get("ideas") if isinstance(raw, dict) else []
    places_in = raw.get("places") if isinstance(raw, dict) else []

    home_meta = lookup_us_city(home_city)
    ideas_out: List[Dict[str, Any]] = []
    for item in (ideas_in or []):
        if not isinstance(item, dict):
            continue
        city = str(item.get("destination_city") or "").strip()
        state = str(item.get("destination_state") or "").strip()
        if not city or city.lower() in excluded_low:
            continue
        city_meta = lookup_us_city(f"{city}, {state}" if state else city)
        lat = float(city_meta["lat"]) if city_meta else None
        lon = float(city_meta["lon"]) if city_meta else None
        airport = str(city_meta.get("airport") or "") if city_meta else ""
        if lat is None or lon is None:
            try:
                geo = geocode_place(conn, f"{city}, {state}".strip(", "))
                lat = float(geo["lat"])
                lon = float(geo["lon"])
                airport = str(geo.get("airport") or airport)
            except Exception:
                pass
        drive_hours: Optional[float] = None
        flight_note = ""
        if home_meta and lat is not None and lon is not None:
            miles = haversine_miles(float(home_meta["lat"]), float(home_meta["lon"]), float(lat), float(lon))
            est_drive_mi = miles * 1.18
            drive_hours = round(est_drive_mi / 60.0, 1)
            flight_note = f"~{drive_hours}h drive" if drive_hours <= 8.5 else f"Fly {home_airport} → {airport or city} (~{round(est_drive_mi)} mi)"

        ideas_out.append(
            {
                "title": str(item.get("title") or f"{city} Getaway"),
                "destination_city": city,
                "destination_state": state,
                "country": str(item.get("country") or (city_meta.get("country") if city_meta else "US") or "US"),
                "lat": lat,
                "lon": lon,
                "airport": airport,
                "target_season": str(item.get("target_season") or ""),
                "vibes": [str(v) for v in (item.get("vibes") or [])[:4]],
                "est_days": max(1, min(21, int(item.get("est_days") or 3))),
                "est_budget_usd": max(0.0, float(item.get("est_budget_usd") or 1600.0)),
                "drive_hours": drive_hours,
                "flight_note": flight_note,
                "hook": str(item.get("hook") or ""),
                "highlights": [str(h) for h in (item.get("highlights") or [])[:4]],
                "priority": _normalize_priority(str(item.get("priority") or "someday")),
            }
        )

    places_out: List[Dict[str, Any]] = []
    for pl in (places_in or []):
        if not isinstance(pl, dict):
            continue
        pname = str(pl.get("name") or "").strip()
        pcity = str(pl.get("destination_city") or "").strip()
        pstate = str(pl.get("destination_state") or "").strip()
        pcat = str(pl.get("category") or "dining").strip() or "dining"
        if not pname or not pcity:
            continue
        places_out.append(
            {
                "name": pname,
                "category": pcat,
                "destination_city": pcity,
                "destination_state": pstate,
                "price_tier": str(pl.get("price_tier") or ""),
                "summary": str(pl.get("summary") or ""),
                "review_links": build_place_review_links(pname, pcity, pstate, pcat),
            }
        )

    return {
        "prompt_used": clean_prompt,
        "excluded_cities": excluded,
        "ideas": ideas_out,
        "places": places_out,
        "model": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
    }


_MONTH_NAMES = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def normalize_prior_trip_dates(
    start_date: str = "",
    end_date: str = "",
    month_year: str = "",
) -> Tuple[str, str]:
    """Normalize exact dates or Month/Year expressions into valid YYYY-MM-DD pairs for Darkroom matching."""
    s_raw = (start_date or "").strip()[:10]
    e_raw = (end_date or "").strip()[:10]
    if s_raw and re.match(r"^\d{4}-\d{2}-\d{2}$", s_raw):
        try:
            s_dt = datetime.strptime(s_raw, "%Y-%m-%d").date()
            if e_raw and re.match(r"^\d{4}-\d{2}-\d{2}$", e_raw):
                e_dt = datetime.strptime(e_raw, "%Y-%m-%d").date()
                if e_dt < s_dt:
                    e_dt = s_dt
            else:
                e_dt = s_dt + timedelta(days=3)
            return s_dt.isoformat(), e_dt.isoformat()
        except ValueError:
            pass

    my = (month_year or start_date or "").strip()
    m_ym = re.match(r"^(\d{4})-(\d{1,2})$", my)
    if m_ym:
        yr, mo = int(m_ym.group(1)), max(1, min(12, int(m_ym.group(2))))
        s_dt = datetime(yr, mo, 1, tzinfo=timezone.utc).date()
        return s_dt.isoformat(), (s_dt + timedelta(days=3)).isoformat()

    m_word = re.search(r"\b([A-Za-z]+)\s+(\d{4})\b", my)
    if m_word:
        mo = _MONTH_NAMES.get(m_word.group(1).lower())
        yr = int(m_word.group(2))
        if mo:
            s_dt = datetime(yr, mo, 1, tzinfo=timezone.utc).date()
            last_day = min(4, calendar.monthrange(yr, mo)[1])
            e_dt = datetime(yr, mo, last_day, tzinfo=timezone.utc).date()
            return s_dt.isoformat(), e_dt.isoformat()

    m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", my)
    if m_yr:
        yr = int(m_yr.group(1))
        return f"{yr}-06-15", f"{yr}-06-18"

    fallback_end = datetime.now(timezone.utc).date() - timedelta(days=30)
    fallback_start = fallback_end - timedelta(days=3)
    return fallback_start.isoformat(), fallback_end.isoformat()


def _resolve_city_fast(conn: sqlite3.Connection, city_q: str, state_hint: str = "") -> Dict[str, Any]:
    q = f"{city_q}, {state_hint}".strip(", ") if state_hint else city_q.strip()
    hit = lookup_us_city(q)
    if hit:
        return {
            "city": str(hit["city"]),
            "state": str(state_hint or hit.get("state") or ""),
            "lat": float(hit["lat"]),
            "lon": float(hit["lon"]),
            "airport": str(hit.get("airport") or ""),
        }
    return geocode_place(conn, q)


def parse_and_import_prior_trips(conn: sqlite3.Connection, raw_text: str) -> Tuple[List[int], List[str]]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Paste at least one prior trip to import.")

    lines = [ln.strip() for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    if len(lines) == 1 and ";" in lines[0]:
        lines = [ln.strip() for ln in lines[0].split(";") if ln.strip()]

    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
        h_city = str(cfg.get("home_city") or "").strip()
        h_air = str(cfg.get("home_airport") or "").strip().upper()
    finally:
        core_conn.close()

    created_ids: List[int] = []
    skipped: List[str] = []
    now = datetime.now(timezone.utc).isoformat()

    for line in lines:
        parts = [p.strip() for p in line.split("|") if p.strip()]
        head = parts[0] if parts else line

        rating: Optional[int] = None
        fav_meal = ""
        fav_mem = ""
        month_hint = ""
        exact_start = ""
        exact_end = ""

        # Extract rating anywhere like "5*", "5★", "4/5"
        m_rat = re.search(r"\b([1-5])\s*(?:\*|★|/5\b|stars?\b)", line, re.IGNORECASE)
        if m_rat:
            rating = int(m_rat.group(1))

        # Extract exact date range if present
        dates_found = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", line)
        if dates_found:
            exact_start = dates_found[0]
            exact_end = dates_found[1] if len(dates_found) > 1 else ""
        else:
            m_month_yr = re.search(r"\b(?:[A-Za-z]+\s+)?(19\d{2}|20\d{2})\b", head)
            if m_month_yr:
                # Capture optional preceding month name
                m_full_my = re.search(r"\b([A-Za-z]{3,9}\s+(?:19\d{2}|20\d{2})|\d{4}-\d{1,2}|(?:19\d{2}|20\d{2}))\b", head)
                if m_full_my:
                    month_hint = m_full_my.group(1)

        # Strip date/rating markers out of head to isolate "City, ST"
        loc_part = re.sub(r"\([^)]*\)", "", head)
        if month_hint:
            loc_part = loc_part.replace(month_hint, "")
        for d in dates_found:
            loc_part = loc_part.replace(d, "")
        loc_part = re.sub(r"\b[1-5]\s*(?:\*|★|/5\b|stars?\b)", "", loc_part, flags=re.IGNORECASE)
        loc_part = re.split(r"\s[-–—]\s", loc_part)[0].strip(" ,-|–—")

        # Remaining pipe segments become meal/memory notes (ignoring bare rating segments)
        extra_notes: List[str] = []
        for seg in parts[1:]:
            if re.fullmatch(r"[1-5]\s*(?:\*|★|/5|stars?)", seg, re.IGNORECASE):
                continue
            if not month_hint and not exact_start and re.fullmatch(r"(?:[A-Za-z]{3,9}\s+)?(?:19\d{2}|20\d{2})|\d{4}-\d{1,2}", seg.strip()):
                month_hint = seg.strip()
                continue
            extra_notes.append(seg)
        if extra_notes:
            fav_meal = extra_notes[0]
        if len(extra_notes) > 1:
            fav_mem = " · ".join(extra_notes[1:])

        city_guess = loc_part
        state_guess = ""
        if "," in loc_part:
            c_part, s_part = loc_part.split(",", 1)
            city_guess = c_part.strip()
            s_tok = s_part.strip().split()
            state_guess = s_tok[0].upper() if s_tok else ""

        if not city_guess:
            skipped.append(f"{line} (could not detect city)")
            continue

        try:
            geo = _resolve_city_fast(conn, city_guess, state_guess)
        except Exception:
            skipped.append(f"{line} (location not found)")
            continue

        start_d, end_d = normalize_prior_trip_dates(exact_start, exact_end, month_hint)
        yr_lbl = start_d[:4]
        title = f"{geo['city']} ({yr_lbl})"
        cur = conn.execute(
            """
            INSERT INTO trips (
                name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
                home_city, home_airport, travel_mode, travelers_group,
                start_date, end_date, budget_usd, notes,
                status, trip_rating, favorite_meal, favorite_memory,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'both', 'couple', ?, ?, 0.0, '', 'completed', ?, ?, ?, ?, ?)
            """,
            (
                title,
                geo["city"],
                geo.get("state") or state_guess,
                geo["lat"],
                geo["lon"],
                geo.get("airport") or "",
                h_city,
                h_air,
                start_d,
                end_d,
                rating,
                fav_meal,
                fav_mem,
                now,
                now,
            ),
        )
        new_id = int(cur.lastrowid)
        created_ids.append(new_id)
        mark_matching_ideas_visited(conn, geo["city"], geo.get("state") or state_guess)

    conn.commit()
    return created_ids, skipped

