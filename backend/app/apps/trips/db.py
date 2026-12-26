from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Optional

from ...core.database import get_connection

TRIPS_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "trips.db"

_TRIPS_SCHEMA_LOCK = threading.Lock()
_TRIPS_INITIALIZED_PATHS: set[str] = set()


def get_trips_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or TRIPS_DB_PATH
    resolved = str(Path(target).resolve())
    if resolved not in _TRIPS_INITIALIZED_PATHS:
        init_trips_db(target)
    return get_connection(target)


def init_trips_db(db_path: Optional[Path] = None) -> None:
    target = db_path or TRIPS_DB_PATH
    resolved = str(Path(target).resolve())
    with _TRIPS_SCHEMA_LOCK:
        conn = get_connection(target)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    destination_city TEXT NOT NULL,
                    destination_state TEXT NOT NULL DEFAULT '',
                    dest_lat REAL NOT NULL,
                    dest_lon REAL NOT NULL,
                    dest_airport TEXT NOT NULL DEFAULT '',
                    home_city TEXT NOT NULL DEFAULT '',
                    home_airport TEXT NOT NULL DEFAULT '',
                    travel_mode TEXT NOT NULL DEFAULT 'both',
                    travelers_group TEXT NOT NULL DEFAULT 'couple',
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    budget_usd REAL NOT NULL DEFAULT 1500.0,
                    notes TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'auto',
                    trip_rating INTEGER,
                    favorite_meal TEXT NOT NULL DEFAULT '',
                    favorite_memory TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    day_number INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    category TEXT NOT NULL DEFAULT 'attraction',
                    title TEXT NOT NULL,
                    start_time TEXT NOT NULL DEFAULT '',
                    end_time TEXT NOT NULL DEFAULT '',
                    venue_name TEXT NOT NULL DEFAULT '',
                    address TEXT NOT NULL DEFAULT '',
                    lat REAL,
                    lon REAL,
                    cost_usd REAL NOT NULL DEFAULT 0.0,
                    booking_status TEXT NOT NULL DEFAULT 'planned',
                    confirmation_code TEXT NOT NULL DEFAULT '',
                    external_url TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    category TEXT NOT NULL DEFAULT 'other',
                    label TEXT NOT NULL,
                    amount_usd REAL NOT NULL DEFAULT 0.0,
                    is_booked INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_packing (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Essentials',
                    item_name TEXT NOT NULL,
                    is_packed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_cache (
                    cache_key TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_agent_threads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trip_id INTEGER,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE SET NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_agent_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    thread_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tool_steps_json TEXT NOT NULL DEFAULT '[]',
                    suggested_stops_json TEXT NOT NULL DEFAULT '[]',
                    model TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (thread_id) REFERENCES trip_agent_threads(id) ON DELETE CASCADE
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_ideas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    destination_city TEXT NOT NULL,
                    destination_state TEXT NOT NULL DEFAULT '',
                    country TEXT NOT NULL DEFAULT 'US',
                    lat REAL,
                    lon REAL,
                    airport TEXT NOT NULL DEFAULT '',
                    target_season TEXT NOT NULL DEFAULT '',
                    vibes_json TEXT NOT NULL DEFAULT '[]',
                    est_days INTEGER NOT NULL DEFAULT 3,
                    est_budget_usd REAL NOT NULL DEFAULT 1500.0,
                    drive_hours REAL,
                    flight_note TEXT NOT NULL DEFAULT '',
                    hook TEXT NOT NULL DEFAULT '',
                    highlights_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'discover',
                    priority TEXT NOT NULL DEFAULT 'someday',
                    pack_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_saved_places (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    place_id TEXT NOT NULL DEFAULT '',
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'attraction',
                    destination_city TEXT NOT NULL DEFAULT '',
                    destination_state TEXT NOT NULL DEFAULT '',
                    address TEXT NOT NULL DEFAULT '',
                    lat REAL,
                    lon REAL,
                    rating REAL,
                    review_count INTEGER,
                    price_tier TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    website TEXT NOT NULL DEFAULT '',
                    maps_url TEXT NOT NULL DEFAULT '',
                    review_links_json TEXT NOT NULL DEFAULT '{}',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS trip_visited_places (
                    code TEXT PRIMARY KEY,
                    kind TEXT NOT NULL DEFAULT 'us_state',
                    name TEXT NOT NULL,
                    visited_year INTEGER,
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )

            _ensure_column_migrations(conn)

            cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM trips").fetchone()
            if cnt_row and int(cnt_row["cnt"]) == 0:
                _seed_sample_trip(conn)

            _seed_default_bucket_list(conn)

            conn.commit()
            _TRIPS_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()


def _ensure_column_migrations(conn: sqlite3.Connection) -> None:
    trip_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(trips)").fetchall()}
    if "status" not in trip_cols:
        conn.execute("ALTER TABLE trips ADD COLUMN status TEXT NOT NULL DEFAULT 'auto'")
    if "trip_rating" not in trip_cols:
        conn.execute("ALTER TABLE trips ADD COLUMN trip_rating INTEGER")
    if "favorite_meal" not in trip_cols:
        conn.execute("ALTER TABLE trips ADD COLUMN favorite_meal TEXT NOT NULL DEFAULT ''")
    if "favorite_memory" not in trip_cols:
        conn.execute("ALTER TABLE trips ADD COLUMN favorite_memory TEXT NOT NULL DEFAULT ''")

    idea_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(trip_ideas)").fetchall()}
    if "priority" not in idea_cols:
        conn.execute("ALTER TABLE trip_ideas ADD COLUMN priority TEXT NOT NULL DEFAULT 'someday'")
    if "pack_id" not in idea_cols:
        conn.execute("ALTER TABLE trip_ideas ADD COLUMN pack_id TEXT NOT NULL DEFAULT ''")


def _seed_default_bucket_list(conn: sqlite3.Connection) -> None:
    flag = conn.execute(
        "SELECT cache_key FROM trip_cache WHERE cache_key = 'meta:bucket_starter_v1_seeded'"
    ).fetchone()
    if flag is not None:
        return

    from .catalog import DEFAULT_BUCKET_STARTER_SEED, build_place_review_links, lookup_us_city

    now = datetime.now(timezone.utc).isoformat()
    for idea in DEFAULT_BUCKET_STARTER_SEED.get("ideas", []):
        city = str(idea.get("destination_city") or "").strip()
        state = str(idea.get("destination_state") or "").strip()
        if not city:
            continue
        existing = conn.execute(
            "SELECT id FROM trip_ideas WHERE lower(destination_city) = lower(?) AND lower(destination_state) = lower(?)",
            (city, state),
        ).fetchone()
        if existing:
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
                str(idea.get("priority") or "someday"),
                str(idea.get("pack_id") or "starter_default"),
                now,
            ),
        )

    for pl in DEFAULT_BUCKET_STARTER_SEED.get("places", []):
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

    conn.execute(
        """
        INSERT INTO trip_cache (cache_key, payload_json, updated_at)
        VALUES ('meta:bucket_starter_v1_seeded', ?, ?)
        ON CONFLICT(cache_key) DO NOTHING
        """,
        (json.dumps({"seeded": True, "version": 1}), now),
    )


def _seed_sample_trip(conn: sqlite3.Connection) -> None:
    today = datetime.now(timezone.utc).date()
    start_d = (today + timedelta(days=5)).isoformat()
    end_d = (today + timedelta(days=7)).isoformat()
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
            "Chicago Ballpark & Museums Weekend",
            "Chicago",
            "IL",
            41.8781,
            -87.6298,
            "ORD",
            "",
            "",
            "both",
            "couple",
            start_d,
            end_d,
            1650.0,
            "3-day classic Wrigleyville baseball, Loop museums, and riverfront food itinerary.",
            now,
            now,
        ),
    )
    trip_id = int(cur.lastrowid)

    seed_items = [
        (1, 0, "hotel", "Check-in: Palmer House Hilton (Loop)", "15:00", "", "Palmer House", "17 E Monroe St, Chicago, IL", 41.8805, -87.6269, 260.0, "booked", "PH-88241", "", "Historic downtown Loop base near transit"),
        (1, 1, "museum", "Art Institute of Chicago", "10:30", "13:00", "Art Institute of Chicago", "111 S Michigan Ave, Chicago, IL", 41.8796, -87.6237, 64.0, "planned", "", "", "Impressionist wing + Modern Wing rooftop bridge"),
        (1, 2, "attraction", "Millennium Park & Cloud Gate", "13:30", "14:45", "Millennium Park", "201 E Randolph St, Chicago, IL", 41.8826, -87.6226, 0.0, "planned", "", "", "Short walk north from the Art Institute"),
        (1, 3, "dining", "Lou Malnati's Deep-Dish Dinner", "18:30", "20:00", "Lou Malnati's River North", "439 N Wells St, Chicago, IL", 41.8904, -87.6340, 68.0, "planned", "", "", "Reserve buttercrust classic sausage deep dish"),
        (2, 0, "attraction", "Chicago Architecture Foundation River Cruise", "10:00", "11:30", "Michigan Ave Bridge Dock", "112 E Wacker Dr, Chicago, IL", 41.8879, -87.6239, 108.0, "planned", "", "", "90-min open-air boat tour along all three river branches"),
        (2, 1, "sports", "Cubs Game at Wrigley Field", "13:20", "16:30", "Wrigley Field", "1060 W Addison St, Chicago, IL", 41.9484, -87.6553, 195.0, "planned", "", "", "Take CTA Red Line to Addison; arrive 45m early for batting practice"),
        (2, 2, "dining", "West Loop Dinner on Randolph St", "19:30", "21:15", "Girl & the Goat / Au Cheval", "809 W Randolph St, Chicago, IL", 41.8843, -87.6480, 140.0, "planned", "", "", "Fulton Market / Restaurant Row"),
        (3, 0, "museum", "Museum of Science and Industry or Field Museum", "09:30", "12:30", "Field Museum", "1400 S Lake Shore Dr, Chicago, IL", 41.8663, -87.6170, 76.0, "planned", "", "", "Sue the T. rex + Museum Campus skyline walk"),
    ]
    for row in seed_items:
        conn.execute(
            """
            INSERT INTO trip_items (
                trip_id, day_number, sort_order, category, title, start_time, end_time,
                venue_name, address, lat, lon, cost_usd, booking_status, confirmation_code,
                external_url, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (trip_id, *row, now),
        )

    seed_expenses = [
        ("lodging", "Downtown Loop Hotel (2 nights)", 520.0, 1, "Booked flexible rate"),
        ("tickets", "Wrigley Field Infield Box Seats (2x)", 195.0, 0, "Target game-day tickets"),
        ("attractions", "Art Institute + Architecture Cruise", 172.0, 0, "Advance timed entry"),
        ("dining", "Deep-Dish, West Loop & Ballpark Food", 320.0, 0, "Estimated 3-day dining"),
        ("transport", "CTA Weekend Pass / Rideshares", 65.0, 0, "Ventra 3-day transit pass"),
    ]
    for cat, lbl, amt, booked, note in seed_expenses:
        conn.execute(
            "INSERT INTO trip_expenses (trip_id, category, label, amount_usd, is_booked, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (trip_id, cat, lbl, amt, booked, note, now),
        )

    seed_packing = [
        ("Game Day", "Team cap, sunglasses & clear stadium bag", 0),
        ("Weather", "Light windproof layer (lakefront breeze)", 0),
        ("Footwear", "Comfortable walking shoes (5+ mi/day)", 0),
        ("Tech", "Portable phone battery pack + USB cable", 0),
        ("Docs", "ID, credit card & digital ticket QR backups", 0),
    ]
    for cat, item_name, packed in seed_packing:
        conn.execute(
            "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, ?, ?)",
            (trip_id, cat, item_name, packed, now),
        )


def load_cache(conn: sqlite3.Connection, cache_key: str, ttl_seconds: int = 86400) -> Optional[Any]:
    row = conn.execute(
        "SELECT payload_json, updated_at FROM trip_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    try:
        updated = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if ttl_seconds > 0 and datetime.now(timezone.utc) - updated > timedelta(seconds=ttl_seconds):
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None


def save_cache(conn: sqlite3.Connection, cache_key: str, data: Any) -> None:
    now = datetime.now(timezone.utc).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO trip_cache (cache_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (cache_key, json.dumps(data), now),
        )
        conn.commit()
    except Exception:
        pass
