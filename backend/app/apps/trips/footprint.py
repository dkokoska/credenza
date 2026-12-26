from __future__ import annotations

from datetime import datetime, timezone
import math
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

# (code, name, lat, lon, min_lat, max_lat, min_lon, max_lon)
US_STATES_META: List[Tuple[str, str, float, float, float, float, float, float]] = [
    ("AL", "Alabama", 32.80, -86.79, 30.20, 35.01, -88.47, -84.89),
    ("AK", "Alaska", 61.37, -152.40, 51.20, 71.40, -179.15, -129.97),
    ("AZ", "Arizona", 33.73, -111.43, 31.33, 37.00, -114.81, -109.04),
    ("AR", "Arkansas", 34.97, -92.37, 33.00, 36.50, -94.62, -89.64),
    ("CA", "California", 36.12, -119.68, 32.53, 42.01, -124.41, -114.13),
    ("CO", "Colorado", 39.06, -105.31, 36.99, 41.00, -109.05, -102.04),
    ("CT", "Connecticut", 41.60, -72.76, 40.98, 42.05, -73.73, -71.79),
    ("DE", "Delaware", 39.32, -75.51, 38.45, 39.84, -75.79, -75.05),
    ("DC", "District of Columbia", 38.91, -77.04, 38.79, 39.00, -77.12, -76.91),
    ("FL", "Florida", 27.77, -81.69, 24.40, 31.00, -87.63, -80.03),
    ("GA", "Georgia", 33.04, -83.64, 30.36, 35.00, -85.61, -80.84),
    ("HI", "Hawaii", 21.09, -157.50, 18.91, 22.24, -160.25, -154.81),
    ("ID", "Idaho", 44.24, -114.48, 41.99, 49.00, -117.24, -111.04),
    ("IL", "Illinois", 40.35, -88.99, 36.97, 42.51, -91.51, -87.50),
    ("IN", "Indiana", 39.85, -86.26, 37.77, 41.76, -88.10, -84.78),
    ("IA", "Iowa", 42.01, -93.21, 40.38, 43.50, -96.64, -90.14),
    ("KS", "Kansas", 38.53, -96.73, 36.99, 40.00, -102.05, -94.59),
    ("KY", "Kentucky", 37.67, -84.67, 36.50, 39.15, -89.57, -81.96),
    ("LA", "Louisiana", 31.17, -91.87, 28.93, 33.02, -94.04, -88.82),
    ("ME", "Maine", 44.69, -69.38, 43.06, 47.46, -71.08, -66.95),
    ("MD", "Maryland", 39.06, -76.80, 37.91, 39.72, -79.49, -75.05),
    ("MA", "Massachusetts", 42.23, -71.53, 41.24, 42.89, -73.51, -69.93),
    ("MI", "Michigan", 43.33, -84.54, 41.70, 48.24, -90.42, -82.41),
    ("MN", "Minnesota", 45.69, -93.90, 43.50, 49.38, -97.24, -89.49),
    ("MS", "Mississippi", 32.74, -89.68, 30.17, 35.00, -91.66, -88.10),
    ("MO", "Missouri", 38.46, -92.29, 35.99, 40.61, -95.77, -89.10),
    ("MT", "Montana", 46.92, -110.45, 44.36, 49.00, -116.05, -104.04),
    ("NE", "Nebraska", 41.13, -98.27, 40.00, 43.00, -104.05, -95.31),
    ("NV", "Nevada", 38.31, -117.06, 35.00, 42.00, -120.01, -114.04),
    ("NH", "New Hampshire", 43.45, -71.56, 42.70, 45.31, -72.56, -70.61),
    ("NJ", "New Jersey", 40.30, -74.52, 38.93, 41.36, -75.56, -73.89),
    ("NM", "New Mexico", 34.84, -106.25, 31.33, 37.00, -109.05, -103.00),
    ("NY", "New York", 42.17, -74.95, 40.50, 45.02, -79.76, -71.86),
    ("NC", "North Carolina", 35.63, -79.81, 33.84, 36.59, -84.32, -75.46),
    ("ND", "North Dakota", 47.53, -99.78, 45.94, 49.00, -104.05, -96.55),
    ("OH", "Ohio", 40.39, -82.76, 38.40, 42.33, -84.82, -80.52),
    ("OK", "Oklahoma", 35.57, -96.93, 33.62, 37.00, -103.00, -94.43),
    ("OR", "Oregon", 44.57, -122.07, 41.99, 46.29, -124.57, -116.46),
    ("PA", "Pennsylvania", 40.59, -77.21, 39.72, 42.27, -80.52, -74.69),
    ("RI", "Rhode Island", 41.68, -71.51, 41.15, 42.02, -71.86, -71.12),
    ("SC", "South Carolina", 33.86, -80.95, 32.03, 35.22, -83.35, -78.54),
    ("SD", "South Dakota", 44.30, -99.44, 42.48, 45.95, -104.06, -96.44),
    ("TN", "Tennessee", 35.75, -86.69, 34.98, 36.68, -90.31, -81.65),
    ("TX", "Texas", 31.05, -97.56, 25.84, 36.50, -106.65, -93.51),
    ("UT", "Utah", 40.15, -111.86, 36.99, 42.00, -114.05, -109.04),
    ("VT", "Vermont", 44.05, -72.71, 42.73, 45.02, -73.44, -71.46),
    ("VA", "Virginia", 37.77, -78.17, 36.54, 39.47, -83.68, -75.24),
    ("WA", "Washington", 47.40, -121.49, 45.54, 49.00, -124.79, -116.92),
    ("WV", "West Virginia", 38.49, -80.95, 37.20, 40.64, -82.64, -77.72),
    ("WI", "Wisconsin", 44.27, -89.62, 42.49, 47.08, -92.89, -86.25),
    ("WY", "Wyoming", 42.76, -107.30, 40.99, 45.01, -111.06, -104.05),
]

_STATE_BY_CODE = {m[0]: m for m in US_STATES_META}
_STATE_BY_NAME = {m[1].lower(): m[0] for m in US_STATES_META}

# Non-state regions/territories/countries (code, name, min_lat, max_lat, min_lon, max_lon)
_INTL_BOXES: List[Tuple[str, str, float, float, float, float]] = [
    ("VI", "U.S. Virgin Islands", 17.65, 18.45, -65.15, -64.50),
    ("PR", "Puerto Rico", 17.85, 18.55, -67.30, -65.20),
    ("BS", "Bahamas", 20.80, 27.30, -79.50, -72.50),
    ("MX", "Mexico", 14.50, 32.72, -117.13, -86.70),
    ("CA-COUNTRY", "Canada", 49.01, 72.00, -141.00, -52.60),
    ("GB", "United Kingdom", 49.85, 60.90, -8.70, 1.80),
    ("IE", "Ireland", 51.35, 55.45, -10.70, -5.95),
    ("FR", "France", 41.30, 51.15, -5.20, 9.60),
    ("IT", "Italy", 36.60, 47.10, 6.60, 18.60),
    ("ES", "Spain", 35.90, 43.80, -9.40, 4.40),
    ("DE", "Germany", 47.25, 55.10, 5.85, 15.05),
    ("CH", "Switzerland", 45.80, 47.85, 5.95, 10.50),
    ("JP", "Japan", 24.00, 45.60, 122.90, 145.90),
    ("IS", "Iceland", 63.30, 66.60, -24.60, -13.40),
    ("CR", "Costa Rica", 8.00, 11.25, -85.95, -82.55),
]


def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def resolve_coord_region(lat: float, lon: float) -> Tuple[Optional[str], Optional[str], str]:
    """Resolve (lat, lon) to (code, name, kind='us_state'|'country')."""
    # Check Caribbean / territory boxes first (outside mainland US boxes)
    for code, name, lo_lat, hi_lat, lo_lon, hi_lon in _INTL_BOXES[:3]:
        if lo_lat <= lat <= hi_lat and lo_lon <= lon <= hi_lon:
            return code, name, "country"

    # Match nearest US state center among bounding boxes containing point
    candidates: List[Tuple[float, str, str]] = []
    for code, name, c_lat, c_lon, lo_lat, hi_lat, lo_lon, hi_lon in US_STATES_META:
        if lo_lat <= lat <= hi_lat and lo_lon <= lon <= hi_lon:
            d = _haversine_miles(lat, lon, c_lat, c_lon)
            candidates.append((d, code, name))
    if candidates:
        candidates.sort(key=lambda t: t[0])
        return candidates[0][1], candidates[0][2], "us_state"

    for code, name, lo_lat, hi_lat, lo_lon, hi_lon in _INTL_BOXES[3:]:
        if lo_lat <= lat <= hi_lat and lo_lon <= lon <= hi_lon:
            return code, name, "country"

    return None, None, "other"


def _normalize_state_code(raw: str) -> Optional[str]:
    clean = (raw or "").strip()
    if not clean:
        return None
    up = clean.upper()
    if up in _STATE_BY_CODE:
        return up
    return _STATE_BY_NAME.get(clean.lower())


def upsert_manual_visited_place(
    conn: sqlite3.Connection,
    *,
    code: str,
    kind: str = "us_state",
    name: str = "",
    visited_year: Optional[int] = None,
    notes: str = "",
) -> Dict[str, Any]:
    clean_code = (code or "").strip().upper()[:24]
    if not clean_code:
        raise ValueError("Place code is required.")
    clean_kind = "country" if kind == "country" else "us_state"
    clean_name = (name or "").strip()[:100]
    if not clean_name and clean_code in _STATE_BY_CODE:
        clean_name = _STATE_BY_CODE[clean_code][1]
    if not clean_name:
        clean_name = clean_code
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO trip_visited_places (code, kind, name, visited_year, notes, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(code) DO UPDATE SET
            kind = excluded.kind,
            name = excluded.name,
            visited_year = excluded.visited_year,
            notes = excluded.notes,
            updated_at = excluded.updated_at
        """,
        (clean_code, clean_kind, clean_name, int(visited_year) if visited_year else None, (notes or "").strip()[:300], now),
    )
    conn.commit()
    return {
        "code": clean_code,
        "kind": clean_kind,
        "name": clean_name,
        "visited_year": int(visited_year) if visited_year else None,
        "notes": (notes or "").strip()[:300],
        "updated_at": now,
    }


def delete_manual_visited_place(conn: sqlite3.Connection, code: str) -> bool:
    cur = conn.execute(
        "DELETE FROM trip_visited_places WHERE UPPER(code) = UPPER(?)",
        ((code or "").strip(),),
    )
    conn.commit()
    return cur.rowcount > 0


def build_travel_footprint(
    trips_conn: sqlite3.Connection,
    *,
    photos_conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    state_sources: Dict[str, set[str]] = {}
    state_years: Dict[str, set[int]] = {}
    country_map: Dict[str, Dict[str, Any]] = {}
    places_map: Dict[str, Dict[str, Any]] = {}
    year_counts: Dict[int, Dict[str, Any]] = {}
    total_gps_photos = 0

    def _touch_year(yr: Optional[int], *, photos: int = 0, trips: int = 0, state_code: Optional[str] = None) -> None:
        if not yr or yr < 1990 or yr > 2100:
            return
        entry = year_counts.setdefault(yr, {"year": yr, "photos": 0, "trips": 0, "states": set()})
        entry["photos"] += photos
        entry["trips"] += trips
        if state_code:
            entry["states"].add(state_code)

    # 1. Manual overrides
    manual_codes: set[str] = set()
    try:
        mrows = trips_conn.execute("SELECT * FROM trip_visited_places").fetchall()
        for r in mrows:
            code = str(r["code"] or "").upper()
            kind = str(r["kind"] or "us_state")
            yr = int(r["visited_year"]) if r["visited_year"] else None
            manual_codes.add(code)
            if kind == "us_state" and code in _STATE_BY_CODE:
                state_sources.setdefault(code, set()).add("manual")
                if yr:
                    state_years.setdefault(code, set()).add(yr)
            else:
                ce = country_map.setdefault(code, {"code": code, "name": str(r["name"] or code), "sources": set(), "photo_count": 0, "trip_count": 0})
                ce["sources"].add("manual")
    except Exception:
        pass

    # 2. Completed Wayfinder trips
    completed_trip_coords: List[Tuple[str, float, float]] = []
    try:
        trows = trips_conn.execute(
            """
            SELECT id, name, destination_city, destination_state, dest_lat, dest_lon, start_date, end_date, status
            FROM trips
            ORDER BY start_date ASC
            """
        ).fetchall()
        today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for r in trows:
            st = str(r["status"] or "").lower()
            end_d = str(r["end_date"] or "")[:10]
            if st != "completed" and (not end_d or end_d >= today_iso):
                continue
            yr_str = str(r["start_date"] or end_d or "")[:4]
            yr = int(yr_str) if yr_str.isdigit() else None
            st_code = _normalize_state_code(str(r["destination_state"] or ""))
            if st_code:
                state_sources.setdefault(st_code, set()).add("trip")
                if yr:
                    state_years.setdefault(st_code, set()).add(yr)
            _touch_year(yr, trips=1, state_code=st_code)

            lat = r["dest_lat"]
            lon = r["dest_lon"]
            if lat is not None and lon is not None:
                flat, flon = float(lat), float(lon)
                completed_trip_coords.append((str(r["start_date"] or ""), flat, flon))
                pkey = f"trip:{round(flat, 1)}:{round(flon, 1)}"
                p_entry = places_map.setdefault(
                    pkey,
                    {
                        "id": pkey,
                        "label": f"{r['destination_city']}{', ' + r['destination_state'] if r['destination_state'] else ''}".strip() or str(r["name"]),
                        "lat": flat,
                        "lon": flon,
                        "region_code": st_code or "",
                        "photo_count": 0,
                        "trip_ids": [],
                        "trip_titles": [],
                        "years": set(),
                        "sample_thumbs": [],
                        "sources": set(),
                    },
                )
                p_entry["trip_ids"].append(int(r["id"]))
                p_entry["trip_titles"].append(str(r["name"] or ""))
                p_entry["sources"].add("trip")
                if yr:
                    p_entry["years"].add(yr)
    except Exception:
        pass

    # 3. Darkroom GPS-tagged photos (graceful if vault unavailable)
    own_pconn = False
    pconn = photos_conn
    if pconn is None:
        try:
            from ..photos import db as photos_db

            pconn = photos_db.get_photos_connection()
            own_pconn = True
        except Exception:
            pconn = None

    if pconn is not None:
        try:
            prows = pconn.execute(
                """
                SELECT id, gps_lat, gps_lon, location_label, captured_date
                FROM photos
                WHERE trashed = 0 AND gps_lat IS NOT NULL AND gps_lon IS NOT NULL
                ORDER BY captured_date DESC, id DESC
                """
            ).fetchall()
            for r in prows:
                total_gps_photos += 1
                flat = float(r["gps_lat"])
                flon = float(r["gps_lon"])
                pid = int(r["id"])
                cap_yr_str = str(r["captured_date"] or "")[:4]
                yr = int(cap_yr_str) if cap_yr_str.isdigit() else None
                reg_code, reg_name, reg_kind = resolve_coord_region(flat, flon)

                if reg_kind == "us_state" and reg_code:
                    state_sources.setdefault(reg_code, set()).add("photo")
                    if yr:
                        state_years.setdefault(reg_code, set()).add(yr)
                elif reg_kind == "country" and reg_code:
                    ce = country_map.setdefault(
                        reg_code,
                        {"code": reg_code, "name": reg_name or reg_code, "sources": set(), "photo_count": 0, "trip_count": 0},
                    )
                    ce["sources"].add("photo")
                    ce["photo_count"] += 1

                _touch_year(yr, photos=1, state_code=reg_code if reg_kind == "us_state" else None)

                # Cluster into ~0.25 deg grid (~25km)
                grid_lat = round(flat * 4.0) / 4.0
                grid_lon = round(flon * 4.0) / 4.0
                pkey = f"geo:{grid_lat:.2f}:{grid_lon:.2f}"
                raw_label = str(r["location_label"] or "").strip()
                is_coord_fallback = "°" in raw_label
                clean_label = (reg_name or raw_label) if (is_coord_fallback or not raw_label) else raw_label
                p_entry = places_map.setdefault(
                    pkey,
                    {
                        "id": pkey,
                        "label": clean_label or f"{flat:.2f}, {flon:.2f}",
                        "lat": flat,
                        "lon": flon,
                        "region_code": reg_code or "",
                        "photo_count": 0,
                        "trip_ids": [],
                        "trip_titles": [],
                        "years": set(),
                        "sample_thumbs": [],
                        "sources": set(),
                    },
                )
                p_entry["photo_count"] += 1
                p_entry["sources"].add("photo")
                if yr:
                    p_entry["years"].add(yr)
                if len(p_entry["sample_thumbs"]) < 4:
                    p_entry["sample_thumbs"].append(f"/api/photos/{pid}/thumb?size=sm")
        except Exception:
            pass
        finally:
            if own_pconn:
                pconn.close()

    # Estimate miles traveled across completed trips + major distinct photo regions
    est_miles = 0.0
    if len(completed_trip_coords) >= 2:
        for i in range(1, len(completed_trip_coords)):
            est_miles += _haversine_miles(
                completed_trip_coords[i - 1][1],
                completed_trip_coords[i - 1][2],
                completed_trip_coords[i][1],
                completed_trip_coords[i][2],
            )
    else:
        pts = sorted(places_map.values(), key=lambda p: -p["photo_count"])[:12]
        for i in range(1, len(pts)):
            est_miles += _haversine_miles(pts[i - 1]["lat"], pts[i - 1]["lon"], pts[i]["lat"], pts[i]["lon"])

    us_states_out = []
    visited_50_count = 0
    for code, name, c_lat, c_lon, *_ in US_STATES_META:
        srcs = sorted(state_sources.get(code, set()))
        visited = len(srcs) > 0
        if visited and code != "DC":
            visited_50_count += 1
        us_states_out.append(
            {
                "code": code,
                "name": name,
                "lat": c_lat,
                "lon": c_lon,
                "visited": visited,
                "sources": srcs,
                "is_manual": code in manual_codes,
                "years": sorted(state_years.get(code, set())),
            }
        )

    countries_out = sorted(
        [
            {
                "code": ce["code"],
                "name": ce["name"],
                "sources": sorted(ce["sources"]),
                "photo_count": ce["photo_count"],
                "trip_count": ce["trip_count"],
                "is_manual": ce["code"] in manual_codes,
            }
            for ce in country_map.values()
        ],
        key=lambda x: (-x["photo_count"], x["name"]),
    )

    places_out = sorted(
        [
            {
                **p,
                "years": sorted(p["years"]),
                "sources": sorted(p["sources"]),
            }
            for p in places_map.values()
        ],
        key=lambda x: (-x["photo_count"], -len(x["trip_ids"]), x["label"]),
    )

    by_year = [
        {
            "year": y,
            "photos": d["photos"],
            "trips": d["trips"],
            "states_count": len(d["states"]),
            "states": sorted(d["states"]),
        }
        for y, d in sorted(year_counts.items(), reverse=True)
    ]

    return {
        "stats": {
            "us_states_visited": visited_50_count,
            "us_states_total": 50,
            "countries_visited": len(countries_out),
            "total_places": len(places_out),
            "total_gps_photos": total_gps_photos,
            "est_miles_traveled": int(round(est_miles)),
        },
        "us_states": us_states_out,
        "countries": countries_out,
        "places": places_out,
        "by_year": by_year,
    }
