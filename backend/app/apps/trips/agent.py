from datetime import date, datetime, timedelta, timezone
import json
import sqlite3
import time
from typing import Any, Dict, List, Optional

from ...core.database import get_connection, get_core_settings
from ...core.llm import DEFAULT_GEMINI_MODEL, call_gemini_json, call_gemini_tool_turn, get_active_gemini_model, require_gemini_key
from .catalog import lookup_us_city
from .discover import (
    compute_trip_is_completed,
    fetch_wikivoyage_guide,
    get_place_detail,
    list_bucket,
    search_national_parks,
    synthesize_place_reviews,
)
from .providers import (
    compute_route,
    fetch_trip_weather,
    geocode_place,
    optimize_stop_sequence,
    search_places,
    search_sports_and_events,
)

MAX_AGENT_STEPS = 8
MAX_SUGGESTED_STOPS = 12


TRIP_AGENT_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "lookup_city_and_travel_time",
        "description": "Resolve a U.S. or Canadian destination city (lat/lon, state/province, airport, MLB teams) and optionally calculate driving distance/duration from a home city.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "destination_query": {"type": "STRING", "description": "Destination city e.g. 'Chicago, IL', 'Asheville, NC', 'Montreal, QC'."},
                "home_city": {"type": "STRING", "description": "Optional home origin city for drive-time estimate."},
            },
            "required": ["destination_query"],
        },
    },
    {
        "name": "get_weather_forecast",
        "description": "Fetch daily temperature highs/lows, precipitation chance, and smart packing hints for a U.S. city and date range (live 16-day forecast or seasonal climate estimate).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "U.S. city e.g. 'Chicago, IL'."},
                "start_date": {"type": "STRING", "description": "YYYY-MM-DD."},
                "end_date": {"type": "STRING", "description": "YYYY-MM-DD."},
            },
            "required": ["city", "start_date", "end_date"],
        },
    },
    {
        "name": "find_sports_and_events",
        "description": "Search MLB & Minor League Baseball (MiLB) home games, ESPN Pro/College/Racing/Golf (NBA, WNBA, NHL, NFL, MLS, NWSL, NCAA, IndyCar, NASCAR, PGA), and Gemini live-web concerts/comedy/theater/exhibits in a U.S. city (or pass city='ALL' for MLB road-trip schedule across all 30 parks).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name or 'ALL' for all MLB ballparks."},
                "start_date": {"type": "STRING", "description": "YYYY-MM-DD."},
                "end_date": {"type": "STRING", "description": "YYYY-MM-DD."},
                "categories": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Optional filters e.g. ['MLB'], ['MiLB'], ['WNBA'], ['NCAA'], ['IndyCar'], ['Music'], ['Comedy'].",
                },
            },
            "required": ["city", "start_date", "end_date"],
        },
    },
    {
        "name": "search_places_and_museums",
        "description": "Find top museums, attractions, restaurants, breweries, parks, coffee spots, or hotels in a U.S. city (uses Google Places API if configured, else OpenStreetMap).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "U.S. city e.g. 'Boston, MA'."},
                "category": {"type": "STRING", "description": "'museum', 'attraction', 'dining', 'nightlife', 'park', 'coffee', or 'hotel'."},
                "query": {"type": "STRING", "description": "Optional search refinement e.g. 'deep dish pizza' or 'art museum'."},
            },
            "required": ["city", "category"],
        },
    },
    {
        "name": "compute_route_between_stops",
        "description": "Compute real driving or walking distance and duration between 2+ coordinates via OSRM.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "stops": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "name": {"type": "STRING"},
                            "lat": {"type": "NUMBER"},
                            "lon": {"type": "NUMBER"},
                        },
                        "required": ["lat", "lon"],
                    },
                },
                "mode": {"type": "STRING", "description": "'driving' or 'walking'."},
            },
            "required": ["stops"],
        },
    },
    {
        "name": "get_active_trip",
        "description": "Read the user's active trip details, day-by-day stops, budget expenses, and packing checklist from trips.db.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "trip_id": {"type": "INTEGER", "description": "Active trip ID."},
            },
            "required": ["trip_id"],
        },
    },
    {
        "name": "add_itinerary_stop",
        "description": "Add a confirmed or suggested stop (ballgame, museum, restaurant, hotel, flight, attraction) directly into a trip day in trips.db.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "trip_id": {"type": "INTEGER"},
                "day_number": {"type": "INTEGER", "description": "1-based day index."},
                "title": {"type": "STRING"},
                "category": {"type": "STRING", "description": "'sports', 'museum', 'dining', 'attraction', 'hotel', 'flight', 'event'."},
                "start_time": {"type": "STRING", "description": "Optional HH:MM 24-hour time."},
                "venue_name": {"type": "STRING"},
                "address": {"type": "STRING"},
                "lat": {"type": "NUMBER"},
                "lon": {"type": "NUMBER"},
                "cost_usd": {"type": "NUMBER"},
                "notes": {"type": "STRING"},
            },
            "required": ["trip_id", "day_number", "title", "category"],
        },
    },
    {
        "name": "add_expense_or_packing_item",
        "description": "Add a budget expense or packing item to a trip.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "trip_id": {"type": "INTEGER"},
                "item_type": {"type": "STRING", "description": "'expense' or 'packing'."},
                "category": {"type": "STRING", "description": "e.g. 'tickets', 'dining', 'lodging', or 'Game Day', 'Weather'."},
                "label": {"type": "STRING"},
                "amount_usd": {"type": "NUMBER"},
            },
            "required": ["trip_id", "item_type", "category", "label"],
        },
    },
    {
        "name": "optimize_itinerary_day",
        "description": "Reorder geo-tagged stops inside a specific day using 2-opt TSP routing to minimize backtracking.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "trip_id": {"type": "INTEGER"},
                "day_number": {"type": "INTEGER"},
            },
            "required": ["trip_id", "day_number"],
        },
    },
    {
        "name": "create_trip_with_itinerary",
        "description": "Create and save a brand-new trip in trips.db with its day-by-day stops, estimated expenses, and packing items.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Short trip title e.g. 'Boston Fenway Weekend'."},
                "destination_city": {"type": "STRING", "description": "Destination U.S./Canada city e.g. 'Boston' or 'Montreal'."},
                "destination_state": {"type": "STRING", "description": "2-letter U.S. state or Canadian province code e.g. 'MA' or 'QC'."},
                "start_date": {"type": "STRING", "description": "Optional YYYY-MM-DD."},
                "end_date": {"type": "STRING", "description": "Optional YYYY-MM-DD."},
                "budget_usd": {"type": "NUMBER"},
                "notes": {"type": "STRING"},
                "items": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "day_number": {"type": "INTEGER"},
                            "category": {"type": "STRING"},
                            "title": {"type": "STRING"},
                            "start_time": {"type": "STRING"},
                            "venue_name": {"type": "STRING"},
                            "address": {"type": "STRING"},
                            "lat": {"type": "NUMBER"},
                            "lon": {"type": "NUMBER"},
                            "cost_usd": {"type": "NUMBER"},
                            "notes": {"type": "STRING"},
                        },
                        "required": ["day_number", "title"],
                    },
                },
            },
            "required": ["name", "destination_city", "items"],
        },
    },
    {
        "name": "get_place_reviews_and_verdict",
        "description": "Fetch Google user reviews (if place_id is known) and synthesize public consensus across Yelp, TripAdvisor, Eater, Michelin/James Beard guides, and Reddit for a restaurant, bar, museum, or attraction (Must-Order items, best timing, reservation tips, tourist-trap watch-outs).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Venue or restaurant name e.g. 'Curate Bar de Tapas'."},
                "city": {"type": "STRING", "description": "City e.g. 'Asheville'."},
                "state": {"type": "STRING", "description": "Optional 2-letter state/province e.g. 'NC'."},
                "category": {"type": "STRING", "description": "Optional category e.g. 'dining', 'museum', 'attraction'."},
                "place_id": {"type": "STRING", "description": "Optional Google Places ID from search_places_and_museums."},
            },
            "required": ["name", "city"],
        },
    },
    {
        "name": "get_wikivoyage_city_guide",
        "description": "Fetch structured Wikivoyage travel guide sections (Overview, Get around, See, Do, Eat, Drink, Sleep) for any U.S. or Canadian city (falls back to Wikipedia).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "city": {"type": "STRING", "description": "City name e.g. 'Asheville' or 'Montreal'."},
                "state": {"type": "STRING", "description": "Optional 2-letter state/province code."},
            },
            "required": ["city"],
        },
    },
    {
        "name": "search_national_parks",
        "description": "Search U.S. and Canadian National Parks (uses live National Park Service API with alerts and fees when configured, else curated U.S. + Canada parks directory).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "state_code": {"type": "STRING", "description": "Optional 2-letter state/province code e.g. 'UT', 'NC', 'AB'."},
                "query": {"type": "STRING", "description": "Optional park name or keyword e.g. 'Smoky', 'Dunes', 'Banff'."},
            },
        },
    },
    {
        "name": "get_trip_bucket_list",
        "description": "Read the user's saved Bucket List destination ideas (trip_ideas) and bookmarked restaurants/attractions (trip_saved_places) from trips.db.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
    {
        "name": "get_trip_scrapbook",
        "description": "Read the user's completed Prior Trips Scrapbook (visited cities, states/provinces, star ratings, favorite meals, favorite memories, and trip notes) so you avoid repeating already-visited cities and tailor new suggestions to what they loved.",
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        },
    },
]

_VALID_STOP_CATS = {"sports", "museum", "dining", "attraction", "hotel", "flight", "event"}


def _normalize_stop_category(raw: Any) -> str:
    c = str(raw or "attraction").strip().lower()
    if c in _VALID_STOP_CATS:
        return c
    if any(k in c for k in ("sport", "mlb", "milb", "nba", "nhl", "nfl", "game", "ballpark")):
        return "sports"
    if any(k in c for k in ("museum", "gallery", "art", "exhibit")):
        return "museum"
    if any(k in c for k in ("dining", "restaurant", "food", "pizza", "dinner", "lunch", "breakfast", "coffee", "bar")):
        return "dining"
    if any(k in c for k in ("hotel", "lodging", "stay")):
        return "hotel"
    if "flight" in c:
        return "flight"
    if any(k in c for k in ("concert", "music", "show", "comedy", "theater", "event")):
        return "event"
    return "attraction"


def _persist_new_trip_bundle(
    conn: sqlite3.Connection,
    *,
    name: str,
    destination_city: str,
    destination_state: str = "",
    start_date: str = "",
    end_date: str = "",
    budget_usd: float = 1800.0,
    notes: str = "",
    items: Optional[List[Dict[str, Any]]] = None,
    expenses: Optional[List[Dict[str, Any]]] = None,
    packing: Optional[List[Dict[str, Any]]] = None,
    suggested_stops: Optional[List[Dict[str, Any]]] = None,
) -> int:
    clean_dest = (destination_city or "").strip() or "Chicago"
    q = f"{clean_dest}, {destination_state}".strip(", ") if destination_state else clean_dest
    try:
        geo = geocode_place(conn, q)
    except ValueError:
        cat_hit = lookup_us_city(clean_dest)
        if not cat_hit:
            raise
        geo = {
            "city": cat_hit["city"],
            "state": cat_hit["state"],
            "lat": float(cat_hit["lat"]),
            "lon": float(cat_hit["lon"]),
            "airport": cat_hit["airport"],
        }

    raw_items = [it for it in (items or []) if isinstance(it, dict) and str(it.get("title") or "").strip()]
    max_day = max((max(1, int(it.get("day_number") or 1)) for it in raw_items), default=3)

    today = date.today()
    days_ahead = (4 - today.weekday()) % 7 or 7
    default_sd = today + timedelta(days=days_ahead)
    try:
        sd_obj = date.fromisoformat((start_date or "").strip())
    except ValueError:
        sd_obj = default_sd
    try:
        ed_obj = date.fromisoformat((end_date or "").strip())
    except ValueError:
        ed_obj = sd_obj + timedelta(days=max(2, max_day - 1))
    if ed_obj < sd_obj:
        ed_obj = sd_obj + timedelta(days=max(2, max_day - 1))

    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
    finally:
        core_conn.close()
    home_city = str(cfg.get("home_city") or "").strip()
    home_airport = str(cfg.get("home_airport") or "").strip().upper()

    clean_name = (name or "").strip() or f"{geo['city']} Trip"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO trips (
            name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
            home_city, home_airport, travel_mode, travelers_group,
            start_date, end_date, budget_usd, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'both', 'couple', ?, ?, ?, ?, ?, ?)
        """,
        (
            clean_name[:120],
            geo["city"],
            (destination_state or geo.get("state") or "").strip().upper()[:8],
            float(geo["lat"]),
            float(geo["lon"]),
            str(geo.get("airport") or ""),
            home_city,
            home_airport,
            sd_obj.isoformat(),
            ed_obj.isoformat(),
            max(0.0, float(budget_usd or 1800.0)),
            (notes or "").strip(),
            now,
            now,
        ),
    )
    new_tid = int(cur.lastrowid)

    sug_by_key: Dict[str, Dict[str, Any]] = {}
    for st in suggested_stops or []:
        if not isinstance(st, dict):
            continue
        for k in (st.get("title"), st.get("venue_name")):
            low = str(k or "").strip().lower()
            if low and low not in sug_by_key:
                sug_by_key[low] = st

    day_orders: Dict[int, int] = {}
    geo_lookups = 0
    for it in raw_items:
        day_num = max(1, min(30, int(it.get("day_number") or 1)))
        sort_ord = day_orders.get(day_num, 0)
        day_orders[day_num] = sort_ord + 1

        title = str(it.get("title") or "").strip()
        venue = str(it.get("venue_name") or "").strip()
        matched_sug = sug_by_key.get(title.lower()) or sug_by_key.get(venue.lower())

        address = str(it.get("address") or (matched_sug.get("address") if matched_sug else "") or "").strip()
        ext_url = str(it.get("external_url") or (matched_sug.get("external_url") if matched_sug else "") or "").strip()
        lat = it.get("lat") if it.get("lat") is not None else (matched_sug.get("lat") if matched_sug else None)
        lon = it.get("lon") if it.get("lon") is not None else (matched_sug.get("lon") if matched_sug else None)

        if (lat is None or lon is None) and (venue or title) and geo_lookups < 6:
            geo_lookups += 1
            try:
                g = geocode_place(conn, f"{venue or title}, {geo['city']} {geo.get('state') or ''}".strip())
                lat, lon = g["lat"], g["lon"]
            except Exception:
                pass

        conn.execute(
            """
            INSERT INTO trip_items (
                trip_id, day_number, sort_order, category, title, start_time, end_time,
                venue_name, address, lat, lon, cost_usd, booking_status, confirmation_code, external_url, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', '', ?, ?, ?)
            """,
            (
                new_tid,
                day_num,
                sort_ord,
                _normalize_stop_category(it.get("category")),
                title[:140],
                str(it.get("start_time") or "").strip()[:16],
                str(it.get("end_time") or "").strip()[:16],
                venue[:120],
                address[:180],
                float(lat) if lat is not None else None,
                float(lon) if lon is not None else None,
                max(0.0, float(it.get("cost_usd") or 0.0)),
                ext_url[:300],
                str(it.get("notes") or "").strip()[:300],
                now,
            ),
        )

    for ex in expenses or []:
        if not isinstance(ex, dict):
            continue
        lbl = str(ex.get("label") or "").strip()
        if not lbl:
            continue
        conn.execute(
            "INSERT INTO trip_expenses (trip_id, category, label, amount_usd, is_booked, notes, created_at) VALUES (?, ?, ?, ?, 0, 'Generated from Travel Agent', ?)",
            (new_tid, str(ex.get("category") or "other").strip().lower(), lbl[:120], max(0.0, float(ex.get("amount_usd") or 0.0)), now),
        )

    for pk in packing or []:
        if not isinstance(pk, dict):
            continue
        iname = str(pk.get("item_name") or "").strip()
        if not iname:
            continue
        conn.execute(
            "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, 0, ?)",
            (new_tid, str(pk.get("category") or "Essentials").strip() or "Essentials", iname[:120], now),
        )

    conn.commit()
    return new_tid


def _add_suggestion(
    suggestions: Dict[str, Dict[str, Any]],
    item: Dict[str, Any],
) -> None:
    key = f"{item.get('title', '').lower()}:{item.get('category', '')}"
    if key and key not in suggestions:
        suggestions[key] = item


def _execute_trip_tool(
    conn: sqlite3.Connection,
    tool_name: str,
    args: Dict[str, Any],
    suggestions: Dict[str, Dict[str, Any]],
) -> tuple[Dict[str, Any], str]:
    if tool_name == "lookup_city_and_travel_time":
        dest_q = str(args.get("destination_query") or "").strip()
        home_q = str(args.get("home_city") or "").strip()
        geo = geocode_place(conn, dest_q)
        city_meta = lookup_us_city(geo["city"])
        drive_info = None
        if home_q:
            try:
                h_geo = geocode_place(conn, home_q)
                rt = compute_route(conn, [(h_geo["lat"], h_geo["lon"]), (geo["lat"], geo["lon"])], profile="driving")
                drive_info = {
                    "from": h_geo["name"],
                    "distance_miles": rt["distance_miles"],
                    "duration_hours": round(rt["duration_min"] / 60.0, 1),
                    "source": rt["source"],
                }
            except Exception:
                drive_info = None
        return {
            **geo,
            "mlb_teams": city_meta["mlb_teams"] if city_meta else [],
            "drive_from_home": drive_info,
        }, f"Located {geo['name']}" + (f" ({drive_info['distance_miles']} mi, {drive_info['duration_hours']}h drive)" if drive_info else "")

    if tool_name == "get_weather_forecast":
        city_q = str(args.get("city") or "").strip()
        sd = str(args.get("start_date") or "").strip()
        ed = str(args.get("end_date") or "").strip()
        geo = geocode_place(conn, city_q)
        wx = fetch_trip_weather(conn, geo["lat"], geo["lon"], sd, ed)
        return wx, f"Weather for {geo['city']} ({wx['source']}, {len(wx['days'])} days)"

    if tool_name == "find_sports_and_events":
        city_q = str(args.get("city") or "").strip()
        sd = str(args.get("start_date") or "").strip()
        ed = str(args.get("end_date") or "").strip()
        cats = args.get("categories") if isinstance(args.get("categories"), list) else None
        st_code = ""
        if city_q.upper() != "ALL":
            try:
                geo = geocode_place(conn, city_q)
                city_clean = geo["city"]
                st_code = geo.get("state") or ""
            except Exception:
                city_clean = city_q
        else:
            city_clean = "ALL"
        res = search_sports_and_events(conn, city_clean, st_code, sd, ed, categories=cats)
        evs = res["events"]
        for ev in evs[:5]:
            _add_suggestion(
                suggestions,
                {
                    "title": ev["title"],
                    "category": "sports" if "sport" in ev["category"].lower() or ev["league"] == "MLB" else "event",
                    "venue_name": ev["venue"],
                    "address": f"{ev['city']}, {ev['state']}".strip(", "),
                    "lat": ev.get("lat"),
                    "lon": ev.get("lon"),
                    "date": ev.get("date") or "",
                    "rating": None,
                    "price_tier": f"${ev['price_min']:.0f}+" if ev.get("price_min") is not None else "",
                    "external_url": ev.get("url") or "",
                    "source": ev["source"],
                },
            )
        return {
            "sources_used": res["sources_used"],
            "ticketmaster_configured": res["ticketmaster_configured"],
            "events": evs[:16],
        }, f"Found {len(evs)} event(s) via {', '.join(res['sources_used'])}"

    if tool_name == "search_places_and_museums":
        city_q = str(args.get("city") or "").strip()
        cat = str(args.get("category") or "museum").strip().lower()
        q = str(args.get("query") or "").strip()
        geo = geocode_place(conn, city_q)
        res = search_places(conn, geo["city"], geo.get("state") or "", geo["lat"], geo["lon"], category=cat, query=q)
        for p in res["places"][:5]:
            _add_suggestion(
                suggestions,
                {
                    "title": p["name"],
                    "category": cat if cat in ("museum", "dining", "hotel", "park") else "attraction",
                    "venue_name": p["name"],
                    "address": p["address"],
                    "lat": p["lat"],
                    "lon": p["lon"],
                    "date": "",
                    "rating": p.get("rating"),
                    "price_tier": p.get("price_tier") or "",
                    "external_url": p.get("maps_url") or p.get("website") or "",
                    "source": res["source_used"],
                },
            )
        return {
            "source_used": res["source_used"],
            "google_places_configured": res["google_places_configured"],
            "places": res["places"][:12],
        }, f"Found {len(res['places'])} {cat} spots via {res['source_used']}"

    if tool_name == "compute_route_between_stops":
        raw_stops = args.get("stops") or []
        mode = str(args.get("mode") or "driving")
        pts = [(float(s["lat"]), float(s["lon"])) for s in raw_stops if isinstance(s, dict) and s.get("lat") is not None and s.get("lon") is not None]
        rt = compute_route(conn, pts, profile=mode)
        return {
            "distance_miles": rt["distance_miles"],
            "duration_min": rt["duration_min"],
            "legs": rt["legs"],
            "source": rt["source"],
        }, f"Routed {len(pts)} stops: {rt['distance_miles']} mi, {rt['duration_min']} min ({rt['source']})"

    if tool_name == "get_active_trip":
        tid = int(args["trip_id"])
        trip = conn.execute("SELECT * FROM trips WHERE id = ?", (tid,)).fetchone()
        if not trip:
            raise ValueError(f"Trip #{tid} not found.")
        items = conn.execute(
            "SELECT * FROM trip_items WHERE trip_id = ? ORDER BY day_number ASC, sort_order ASC, id ASC",
            (tid,),
        ).fetchall()
        exps = conn.execute("SELECT * FROM trip_expenses WHERE trip_id = ?", (tid,)).fetchall()
        packs = conn.execute("SELECT * FROM trip_packing WHERE trip_id = ?", (tid,)).fetchall()
        spent = sum(float(e["amount_usd"]) for e in exps)
        return {
            "trip": dict(trip),
            "items": [dict(i) for i in items],
            "expenses": [dict(e) for e in exps],
            "total_expenses_usd": round(spent, 2),
            "packing": [dict(p) for p in packs],
        }, f"Loaded trip '{trip['name']}' ({len(items)} stops, ${spent:.0f} budgeted/spent)"

    if tool_name == "add_itinerary_stop":
        tid = int(args["trip_id"])
        trip = conn.execute("SELECT id, destination_city, destination_state FROM trips WHERE id = ?", (tid,)).fetchone()
        if not trip:
            raise ValueError(f"Trip #{tid} not found.")
        day_num = max(1, int(args.get("day_number") or 1))
        max_ord = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) AS m FROM trip_items WHERE trip_id = ? AND day_number = ?",
            (tid, day_num),
        ).fetchone()["m"]
        lat = args.get("lat")
        lon = args.get("lon")
        venue = str(args.get("venue_name") or "").strip()
        title = str(args.get("title") or "Stop").strip()
        if (lat is None or lon is None) and (venue or title):
            try:
                g = geocode_place(conn, f"{venue or title}, {trip['destination_city']} {trip['destination_state']}")
                lat, lon = g["lat"], g["lon"]
            except Exception:
                pass
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO trip_items (
                trip_id, day_number, sort_order, category, title, start_time, end_time,
                venue_name, address, lat, lon, cost_usd, booking_status, confirmation_code,
                external_url, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, 'planned', '', '', ?, ?)
            """,
            (
                tid,
                day_num,
                int(max_ord) + 1,
                str(args.get("category") or "attraction"),
                title,
                str(args.get("start_time") or ""),
                venue,
                str(args.get("address") or ""),
                float(lat) if lat is not None else None,
                float(lon) if lon is not None else None,
                float(args.get("cost_usd") or 0.0),
                str(args.get("notes") or ""),
                now,
            ),
        )
        conn.commit()
        return {"added_item_id": int(cur.lastrowid), "day_number": day_num, "title": title}, f"Added '{title}' to Day {day_num}"

    if tool_name == "add_expense_or_packing_item":
        tid = int(args["trip_id"])
        trip = conn.execute("SELECT id FROM trips WHERE id = ?", (tid,)).fetchone()
        if not trip:
            raise ValueError(f"Trip #{tid} not found.")
        itype = str(args.get("item_type") or "").strip().lower()
        cat = str(args.get("category") or "General").strip()
        lbl = str(args.get("label") or "").strip()
        now = datetime.now(timezone.utc).isoformat()
        if itype == "expense":
            amt = float(args.get("amount_usd") or 0.0)
            cur = conn.execute(
                "INSERT INTO trip_expenses (trip_id, category, label, amount_usd, is_booked, notes, created_at) VALUES (?, ?, ?, ?, 0, 'Added by Travel Agent', ?)",
                (tid, cat.lower(), lbl, amt, now),
            )
            conn.commit()
            return {"expense_id": int(cur.lastrowid), "amount_usd": amt}, f"Added expense '{lbl}' (${amt:.0f})"
        cur = conn.execute(
            "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, 0, ?)",
            (tid, cat, lbl, now),
        )
        conn.commit()
        return {"packing_id": int(cur.lastrowid), "item_name": lbl}, f"Added packing item '{lbl}'"

    if tool_name == "optimize_itinerary_day":
        tid = int(args["trip_id"])
        day_num = max(1, int(args["day_number"]))
        rows = conn.execute(
            "SELECT * FROM trip_items WHERE trip_id = ? AND day_number = ? ORDER BY sort_order ASC, id ASC",
            (tid, day_num),
        ).fetchall()
        stops = [dict(r) for r in rows]
        opt = optimize_stop_sequence(stops)
        for new_idx, item_id in enumerate(opt["ordered_ids"]):
            conn.execute("UPDATE trip_items SET sort_order = ? WHERE id = ?", (new_idx, item_id))
        conn.commit()
        return opt, f"Optimized Day {day_num} ({len(stops)} stops, saved {opt['miles_saved']} mi)"

    if tool_name == "create_trip_with_itinerary":
        raw_items = args.get("items") if isinstance(args.get("items"), list) else []
        new_tid = _persist_new_trip_bundle(
            conn,
            name=str(args.get("name") or "").strip(),
            destination_city=str(args.get("destination_city") or "").strip(),
            destination_state=str(args.get("destination_state") or "").strip(),
            start_date=str(args.get("start_date") or "").strip(),
            end_date=str(args.get("end_date") or "").strip(),
            budget_usd=float(args.get("budget_usd") or 1800.0),
            notes=str(args.get("notes") or "").strip(),
            items=raw_items,
            suggested_stops=list(suggestions.values()),
        )
        return {
            "trip_id": new_tid,
            "name": str(args.get("name") or args.get("destination_city") or ""),
            "item_count": len(raw_items),
        }, f"Created trip #{new_tid} with {len(raw_items)} stop(s)"

    if tool_name == "get_place_reviews_and_verdict":
        nm = str(args.get("name") or "").strip()
        cty = str(args.get("city") or "").strip()
        st = str(args.get("state") or "").strip()
        cat = str(args.get("category") or "dining").strip()
        pid = str(args.get("place_id") or "").strip()
        detail_data: Optional[Dict[str, Any]] = None
        if pid:
            try:
                detail_data = get_place_detail(conn, pid, name=nm, city=cty, state=st, category=cat)
            except Exception:
                detail_data = None
        verdict = synthesize_place_reviews(conn, name=nm, city=cty, state=st, category=cat, place_id=pid)
        out = {
            **verdict,
            "google_review_summary": (detail_data or {}).get("review_summary_text") or "",
            "google_reviews": ((detail_data or {}).get("reviews") or [])[:3],
        }
        return out, f"Synthesized reviews for '{nm}' ({verdict['worth_it_rating']})"

    if tool_name == "get_wikivoyage_city_guide":
        cty = str(args.get("city") or "").strip()
        st = str(args.get("state") or "").strip()
        guide = fetch_wikivoyage_guide(conn, cty, st)
        return guide, f"Loaded {guide['source']} guide for {guide['title']} ({len(guide.get('sections') or [])} section(s))"

    if tool_name == "search_national_parks":
        st = str(args.get("state_code") or "").strip()
        q = str(args.get("query") or "").strip()
        pk = search_national_parks(conn, state_code=st, query=q)
        return {
            "source": pk["source"],
            "nps_configured": pk["nps_configured"],
            "parks": pk["parks"][:12],
        }, f"Found {len(pk['parks'])} park(s) via {pk['source']}"

    if tool_name == "get_trip_bucket_list":
        bkt = list_bucket(conn)
        return bkt, f"Loaded {len(bkt['ideas'])} saved trip idea(s) & {len(bkt['places'])} bookmarked spot(s)"

    if tool_name == "get_trip_scrapbook":
        rows = conn.execute(
            "SELECT * FROM trips ORDER BY start_date DESC, id DESC"
        ).fetchall()
        completed_list: List[Dict[str, Any]] = []
        visited_states: set[str] = set()
        for r in rows:
            st_val = str(r["status"] or "auto")
            end_val = str(r["end_date"] or "")
            if not compute_trip_is_completed(st_val, end_val):
                continue
            dstate = str(r["destination_state"] or "").strip()
            if dstate:
                visited_states.add(dstate)
            completed_list.append(
                {
                    "id": int(r["id"]),
                    "name": str(r["name"]),
                    "destination_city": str(r["destination_city"]),
                    "destination_state": dstate,
                    "start_date": str(r["start_date"]),
                    "end_date": end_val,
                    "trip_rating": int(r["trip_rating"]) if r["trip_rating"] is not None else None,
                    "favorite_meal": str(r["favorite_meal"] or ""),
                    "favorite_memory": str(r["favorite_memory"] or ""),
                    "notes": str(r["notes"] or ""),
                }
            )
        return {
            "completed_trips": completed_list,
            "total_completed": len(completed_list),
            "visited_states_provinces": sorted(visited_states),
        }, f"Loaded {len(completed_list)} completed trip(s) across {len(visited_states)} state(s)/province(s)"

    raise ValueError(f"Unknown travel agent tool '{tool_name}'.")


def _row_to_thread(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "trip_id": int(r["trip_id"]) if r["trip_id"] is not None else None,
        "title": str(r["title"]),
        "message_count": int(r["message_count"]) if "message_count" in r.keys() else 0,
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def _row_to_message(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "thread_id": int(r["thread_id"]),
        "role": str(r["role"]),
        "content": str(r["content"]),
        "tool_steps": json.loads(r["tool_steps_json"] or "[]"),
        "suggested_stops": json.loads(r["suggested_stops_json"] or "[]"),
        "model": str(r["model"] or ""),
        "created_at": str(r["created_at"]),
    }


def list_trip_agent_threads(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT t.*, COUNT(m.id) AS message_count
        FROM trip_agent_threads t
        LEFT JOIN trip_agent_messages m ON m.thread_id = t.id
        GROUP BY t.id
        ORDER BY t.updated_at DESC, t.id DESC
        LIMIT 40
        """
    ).fetchall()
    return [_row_to_thread(r) for r in rows]


def get_trip_agent_thread(conn: sqlite3.Connection, thread_id: int) -> Dict[str, Any]:
    row = conn.execute(
        """
        SELECT t.*, COUNT(m.id) AS message_count
        FROM trip_agent_threads t
        LEFT JOIN trip_agent_messages m ON m.thread_id = t.id
        WHERE t.id = ?
        GROUP BY t.id
        """,
        (thread_id,),
    ).fetchone()
    if not row:
        raise ValueError("Travel agent thread not found.")
    msgs = conn.execute(
        "SELECT * FROM trip_agent_messages WHERE thread_id = ? ORDER BY id ASC",
        (thread_id,),
    ).fetchall()
    return {"thread": _row_to_thread(row), "messages": [_row_to_message(m) for m in msgs]}


def delete_trip_agent_thread(conn: sqlite3.Connection, thread_id: int) -> bool:
    cur = conn.execute("DELETE FROM trip_agent_threads WHERE id = ?", (thread_id,))
    conn.commit()
    return cur.rowcount > 0


def run_trip_agent_chat(
    conn: sqlite3.Connection,
    message: str,
    thread_id: Optional[int] = None,
    trip_id: Optional[int] = None,
) -> Dict[str, Any]:
    clean_msg = (message or "").strip()
    if not clean_msg:
        raise ValueError("Message cannot be empty.")

    core_conn = get_connection()
    try:
        api_key = require_gemini_key(core_conn)
    finally:
        core_conn.close()

    now = datetime.now(timezone.utc).isoformat()
    if thread_id is None:
        title = clean_msg[:64] + ("..." if len(clean_msg) > 64 else "")
        cur = conn.execute(
            "INSERT INTO trip_agent_threads (trip_id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (trip_id, title, now, now),
        )
        conn.commit()
        tid = int(cur.lastrowid)
        history_rows: List[sqlite3.Row] = []
    else:
        row = conn.execute("SELECT id, trip_id FROM trip_agent_threads WHERE id = ?", (thread_id,)).fetchone()
        if not row:
            raise ValueError("Travel agent thread not found.")
        tid = int(thread_id)
        if trip_id is None and row["trip_id"] is not None:
            trip_id = int(row["trip_id"])
        history_rows = conn.execute(
            "SELECT * FROM trip_agent_messages WHERE thread_id = ? ORDER BY id DESC LIMIT 10",
            (tid,),
        ).fetchall()
        history_rows.reverse()

    trip_ctx = ""
    if trip_id is not None:
        trow = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if trow:
            trip_ctx = (
                f"[Active Trip #{trow['id']}: {trow['name']} | Destination: {trow['destination_city']}, {trow['destination_state']} | "
                f"Dates: {trow['start_date']} to {trow['end_date']} | Home: {trow['home_city'] or 'Not set'} ({trow['home_airport'] or '—'}) | "
                f"Budget: ${trow['budget_usd']:.0f}]\n\n"
            )

    contents: List[Dict[str, Any]] = []
    for hr in history_rows:
        contents.append(
            {
                "role": "user" if hr["role"] == "user" else "model",
                "parts": [{"text": str(hr["content"] or "")}],
            }
        )
    contents.append({"role": "user", "parts": [{"text": trip_ctx + clean_msg}]})

    system_instruction = (
        "You are Wayfinder's expert U.S. & Canada Travel, Dining & Sports Concierge Agent.\n"
        "You have live tool access to MLB & MiLB StatsAPI, ESPN Pro/College/Racing/Golf, Gemini Live Web Shows, Google Places / OpenStreetMap, cross-site dining & review synthesis (Yelp/TripAdvisor/Eater/Reddit), Wikivoyage travel guides, National Park Service (NPS) parks & alerts, the user's saved Bucket List, their Prior Trips Scrapbook, OSRM routing, Open-Meteo weather/climate, and `trips.db`.\n"
        "Rules:\n"
        "1. NEVER invent game schedules, stadium locations, restaurant ratings, driving times, park alerts, or weather forecasts — always call your tools and report exact tool data.\n"
        "2. Group nearby stops by neighborhood to minimize backtracking, cross-check dining/attraction recommendations with `get_place_reviews_and_verdict` when reviewing options, and pair outdoor ballgames/parks with indoor museums on rain-risk days.\n"
        "3. When recommending new destinations or asking about past trips, check `get_trip_scrapbook` and `get_trip_bucket_list` so you avoid suggesting places already visited (unless asked) and build from saved ideas; when adding stops, optimizing a day, adding expenses/packing items, or saving a brand-new trip, invoke `add_itinerary_stop`, `optimize_itinerary_day`, `add_expense_or_packing_item`, or `create_trip_with_itinerary`.\n"
        "4. Present clear day-by-day recommendations with realistic timing and transit advice."
    )

    tool_steps: List[Dict[str, Any]] = []
    suggestions: Dict[str, Dict[str, Any]] = {}
    final_text = ""

    for _ in range(MAX_AGENT_STEPS):
        turn = call_gemini_tool_turn(
            api_key,
            contents=contents,
            function_declarations=TRIP_AGENT_TOOLS,
            system_instruction=system_instruction,
            temperature=0.25,
            timeout=65,
        )
        fcalls = turn["function_calls"]
        if not fcalls:
            final_text = turn["text"] or "Completed trip planning."
            break

        contents.append(turn["content"])
        resp_parts: List[Dict[str, Any]] = []
        for fc in fcalls:
            fn = fc["name"]
            fargs = fc.get("args") or {}
            t0 = time.perf_counter()
            try:
                out_obj, sum_txt = _execute_trip_tool(conn, fn, fargs, suggestions)
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                tool_steps.append({"tool": fn, "status": "ok", "summary": sum_txt, "duration_ms": elapsed})
                resp_parts.append({"functionResponse": {"name": fn, "response": out_obj}})
            except Exception as exc:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                tool_steps.append({"tool": fn, "status": "error", "summary": f"Error: {exc}", "duration_ms": elapsed})
                resp_parts.append({"functionResponse": {"name": fn, "response": {"error": str(exc)}}})
        contents.append({"role": "user", "parts": resp_parts})

    if not final_text:
        synth = call_gemini_tool_turn(
            api_key,
            contents=contents + [{"role": "user", "parts": [{"text": "Summarize your recommendations clearly using the tool outputs above."}]}],
            function_declarations=[],
            system_instruction=system_instruction,
            temperature=0.2,
            timeout=45,
        )
        final_text = synth["text"] or "Completed itinerary analysis."

    sug_list = list(suggestions.values())[:MAX_SUGGESTED_STOPS]
    ts = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO trip_agent_messages (thread_id, role, content, tool_steps_json, suggested_stops_json, model, created_at) VALUES (?, 'user', ?, '[]', '[]', '', ?)",
        (tid, clean_msg, ts),
    )
    used_model = get_active_gemini_model()
    cur_asst = conn.execute(
        "INSERT INTO trip_agent_messages (thread_id, role, content, tool_steps_json, suggested_stops_json, model, created_at) VALUES (?, 'assistant', ?, ?, ?, ?, ?)",
        (tid, final_text, json.dumps(tool_steps), json.dumps(sug_list), used_model, ts),
    )
    asst_id = int(cur_asst.lastrowid)
    conn.execute("UPDATE trip_agent_threads SET updated_at = ? WHERE id = ?", (ts, tid))
    conn.commit()

    detail = get_trip_agent_thread(conn, tid)
    asst_msg = next((m for m in detail["messages"] if m["id"] == asst_id), detail["messages"][-1])
    return {"thread": detail["thread"], "message": asst_msg}


def create_trip_from_agent_message(
    conn: sqlite3.Connection,
    message_id: int,
    overrides: Optional[Dict[str, Any]] = None,
) -> int:
    msg_row = conn.execute(
        "SELECT * FROM trip_agent_messages WHERE id = ?",
        (message_id,),
    ).fetchone()
    if not msg_row:
        raise ValueError("Travel agent message not found.")
    if str(msg_row["role"]) != "assistant":
        raise ValueError("Only an assistant trip recommendation message can be converted into a trip.")

    tid = int(msg_row["thread_id"])
    prev_user = conn.execute(
        "SELECT content FROM trip_agent_messages WHERE thread_id = ? AND role = 'user' AND id < ? ORDER BY id DESC LIMIT 1",
        (tid, message_id),
    ).fetchone()
    user_ctx = str(prev_user["content"]) if prev_user else ""
    asst_text = str(msg_row["content"] or "")
    try:
        suggested_stops = json.loads(msg_row["suggested_stops_json"] or "[]")
    except Exception:
        suggested_stops = []

    core_conn = get_connection()
    try:
        api_key = require_gemini_key(core_conn)
    finally:
        core_conn.close()

    today_str = date.today().isoformat()
    sug_snippet = json.dumps(suggested_stops[:12], ensure_ascii=False)
    prompt = (
        f"Convert this Travel Agent itinerary into a structured TripDesk trip JSON.\n"
        f"Today's date is {today_str}.\n"
        f"User prompt:\n{user_ctx[:1500]}\n\n"
        f"Travel Agent recommendation:\n{asst_text[:7000]}\n\n"
        f"Verified suggested stops metadata (use matching lat/lon/address/url when available):\n{sug_snippet[:4000]}\n\n"
        "Return STRICT JSON ONLY matching this exact schema:\n"
        "{\n"
        '  "name": "Short descriptive trip title",\n'
        '  "destination_city": "Primary U.S. City",\n'
        '  "destination_state": "2-letter US state code",\n'
        '  "start_date": "YYYY-MM-DD",\n'
        '  "end_date": "YYYY-MM-DD",\n'
        '  "budget_usd": 1800,\n'
        '  "notes": "Brief summary of the trip focus",\n'
        '  "items": [\n'
        '    {"day_number": 1, "category": "sports|museum|dining|attraction|hotel|flight|event", "title": "...", "start_time": "HH:MM", "end_time": "", "venue_name": "...", "address": "...", "lat": null, "lon": null, "cost_usd": 0, "external_url": "", "notes": ""}\n'
        "  ],\n"
        '  "expenses": [{"category": "lodging|tickets|dining|transit|other", "label": "...", "amount_usd": 0}],\n'
        '  "packing": [{"category": "Essentials|Game Day|Weather", "item_name": "..."}]\n'
        "}\n"
        "Rules: Include every concrete stop/game/museum/restaurant organized sequentially across day_number 1..N. Use valid YYYY-MM-DD dates (default to upcoming weekend if unspecified)."
    )
    parsed = call_gemini_json(api_key, prompt, temperature=0.1, timeout=50)

    ov = overrides or {}
    trip_name = str(ov.get("name") or parsed.get("name") or "").strip()
    start_date = str(ov.get("start_date") or parsed.get("start_date") or "").strip()
    end_date = str(ov.get("end_date") or parsed.get("end_date") or "").strip()
    budget_val = ov.get("budget_usd") if ov.get("budget_usd") is not None else (parsed.get("budget_usd") or 1800.0)

    new_trip_id = _persist_new_trip_bundle(
        conn,
        name=trip_name,
        destination_city=str(parsed.get("destination_city") or "Chicago"),
        destination_state=str(parsed.get("destination_state") or ""),
        start_date=start_date,
        end_date=end_date,
        budget_usd=float(budget_val),
        notes=str(parsed.get("notes") or ""),
        items=parsed.get("items") if isinstance(parsed.get("items"), list) else [],
        expenses=parsed.get("expenses") if isinstance(parsed.get("expenses"), list) else [],
        packing=parsed.get("packing") if isinstance(parsed.get("packing"), list) else [],
        suggested_stops=suggested_stops if isinstance(suggested_stops, list) else [],
    )

    conn.execute("UPDATE trip_agent_threads SET trip_id = ? WHERE id = ? AND trip_id IS NULL", (new_trip_id, tid))
    conn.commit()
    return new_trip_id
