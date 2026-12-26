from datetime import datetime, timezone
import sqlite3

from ...core.database import register_schema_initializer
from .services import STREAMING_SERVICES

DEFAULT_NEWS_FEEDS = [
    ("Variety", "https://variety.com/feed/", "variety"),
    ("Deadline", "https://deadline.com/feed/", "deadline"),
    ("The Hollywood Reporter", "https://www.hollywoodreporter.com/feed/", "thr"),
    ("TVLine", "https://tvline.com/feed/", "tvline"),
    ("IndieWire", "https://www.indiewire.com/feed/", "indiewire"),
    ("Collider", "https://collider.com/feed/", "collider"),
    ("IGN Movies & TV", "https://feeds.feedburner.com/ign/movies-articles", "ign"),
]

DEFAULT_TRAILER_CHANNELS = [
    # Pre-resolved high-volume official channels + lazy handle resolution on first fetch
    ("UCWOA1ZGywLbqmigxE4Qlvuw", "Netflix", "@Netflix", "netflix"),
    ("UCQJWtTnAHhEG5w4uN0udnUQ", "Prime Video", "@PrimeVideo", "prime"),
    ("", "Disney Plus", "@disneyplus", "disney"),
    ("", "Hulu", "@hulu", "hulu"),
    ("", "Paramount Plus", "@paramountplus", "paramount"),
    ("", "Peacock", "@peacock", "peacock"),
    ("", "Max", "@StreamOnMax", "max"),
    ("", "Apple TV", "@AppleTV", "appletv"),
    ("", "ESPN", "@espn", "espn"),
    ("", "FOX", "@FOXTV", "foxone"),
    ("", "Discovery", "@discovery", "discovery"),
    ("", "Rotten Tomatoes Trailers", "@RottenTomatoesTRAILERS", "all"),
]

DEFAULT_SPORTS_FAVORITES = [
    ("ncaabb", "84", "Indiana Hoosiers", "IND", "https://a.espncdn.com/i/teamlogos/ncaa/500/84.png"),
    ("ncaafb", "84", "Indiana Hoosiers", "IND", "https://a.espncdn.com/i/teamlogos/ncaa/500/84.png"),
    ("nfl", "11", "Indianapolis Colts", "IND", "https://a.espncdn.com/i/teamlogos/nfl/500/ind.png"),
    ("nfl", "2", "Buffalo Bills", "BUF", "https://a.espncdn.com/i/teamlogos/nfl/500/buf.png"),
    ("nfl", "6", "Dallas Cowboys", "DAL", "https://a.espncdn.com/i/teamlogos/nfl/500/dal.png"),
    ("mlb", "1", "Baltimore Orioles", "BAL", "https://a.espncdn.com/i/teamlogos/mlb/500/bal.png"),
    ("mlb", "18", "Houston Astros", "HOU", "https://a.espncdn.com/i/teamlogos/mlb/500/hou.png"),
    ("mlb", "8", "Milwaukee Brewers", "MIL", "https://a.espncdn.com/i/teamlogos/mlb/500/mil.png"),
    ("nhl", "7", "Carolina Hurricanes", "CAR", "https://a.espncdn.com/i/teamlogos/nhl/500/car.png"),
    ("nhl", "4", "Chicago Blackhawks", "CHI", "https://a.espncdn.com/i/teamlogos/nhl/500/chi.png"),
    ("nhl", "30", "Minnesota Wild", "MIN", "https://a.espncdn.com/i/teamlogos/nhl/500/min.png"),
    ("usmnt", "660", "USMNT (United States)", "USA", "https://a.espncdn.com/i/teamlogos/countries/500/usa.png"),
    ("uswnt", "2765", "USWNT (United States)", "USA", "https://a.espncdn.com/i/teamlogos/countries/500/usa.png"),
    ("indycar", "indycar", "NTT INDYCAR SERIES", "INDY", None),
]


@register_schema_initializer
def init_watchroom_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_subscriptions (
            service_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            monthly_cost REAL NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    sub_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(watchroom_subscriptions)").fetchall()}
    if "monthly_cost" not in sub_cols:
        conn.execute("ALTER TABLE watchroom_subscriptions ADD COLUMN monthly_cost REAL NOT NULL DEFAULT 0")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            media_type TEXT NOT NULL,
            external_id TEXT NOT NULL,
            title TEXT NOT NULL,
            poster_url TEXT,
            backdrop_url TEXT,
            overview TEXT,
            year TEXT,
            rating REAL,
            services_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'want',
            user_rating INTEGER,
            watched_episodes_json TEXT NOT NULL DEFAULT '[]',
            total_episodes INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            UNIQUE(source, media_type, external_id)
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_news_feeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL DEFAULT 'entertainment',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_trailer_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT NOT NULL DEFAULT '',
            name TEXT NOT NULL,
            handle TEXT NOT NULL UNIQUE,
            service TEXT NOT NULL DEFAULT 'all',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_tv_devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            device_type TEXT NOT NULL DEFAULT 'firetv',
            host TEXT NOT NULL,
            port INTEGER NOT NULL DEFAULT 5555,
            is_default INTEGER NOT NULL DEFAULT 0,
            last_connected_at TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(host, port)
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_snapshot_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_ai_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            model TEXT NOT NULL,
            generated_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS watchroom_sports_favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            league TEXT NOT NULL,
            team_id TEXT NOT NULL,
            team_name TEXT NOT NULL,
            team_abbr TEXT NOT NULL DEFAULT '',
            logo_url TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(league, team_id)
        )
        """
    )

    now = datetime.now(timezone.utc).isoformat()
    for svc in STREAMING_SERVICES:
        conn.execute(
            """
            INSERT OR IGNORE INTO watchroom_subscriptions (service_id, name, enabled, updated_at)
            VALUES (?, ?, 1, ?)
            """,
            (svc["id"], svc["name"], now),
        )

    for name, url, cat in DEFAULT_NEWS_FEEDS:
        conn.execute(
            """
            INSERT OR IGNORE INTO watchroom_news_feeds (name, url, category, enabled, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (name, url, cat, now),
        )

    for cid, name, handle, svc_id in DEFAULT_TRAILER_CHANNELS:
        conn.execute(
            """
            INSERT OR IGNORE INTO watchroom_trailer_channels (channel_id, name, handle, service, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (cid, name, handle, svc_id, now),
        )

    seeded_row = conn.execute(
        "SELECT 1 FROM watchroom_snapshot_cache WHERE cache_key = 'sports_favorites_seeded'"
    ).fetchone()
    if seeded_row is None:
        for league, team_id, team_name, team_abbr, logo_url in DEFAULT_SPORTS_FAVORITES:
            conn.execute(
                """
                INSERT OR IGNORE INTO watchroom_sports_favorites
                    (league, team_id, team_name, team_abbr, logo_url, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (league, team_id, team_name, team_abbr, logo_url, now),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO watchroom_snapshot_cache (cache_key, payload_json, updated_at)
            VALUES ('sports_favorites_seeded', '1', ?)
            """,
            (now,),
        )

    conn.commit()
