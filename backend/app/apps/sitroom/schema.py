from datetime import datetime, timezone
import sqlite3
from typing import List, Tuple

from ...core.database import register_schema_initializer

V2_EXTRA_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    ("Ukrainska Pravda", "https://www.pravda.com.ua/eng/rss/view_news/", "ukraine", "osint"),
    ("Ukrinform", "https://www.ukrinform.net/rss/block-lastnews", "ukraine", "wire"),
    ("Times of Israel", "https://www.timesofisrael.com/feed/", "iran_me", "regional"),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "iran_me", "regional"),
    (
        "Google News: Iran & ME",
        "https://news.google.com/rss/search?q=Iran+OR+Hormuz+OR+Hezbollah+OR+Houthi+strike+OR+missile+when:3d&hl=en-US&gl=US&ceid=US:en",
        "iran_me",
        "wire",
    ),
    (
        "Google News: Ukraine War",
        "https://news.google.com/rss/search?q=Ukraine+OR+Kyiv+OR+Donbas+OR+Crimea+strike+OR+frontline+when:3d&hl=en-US&gl=US&ceid=US:en",
        "ukraine",
        "wire",
    ),
    (
        "Google News: Korea",
        "https://news.google.com/rss/search?q=%22North+Korea%22+OR+Pyongyang+OR+DMZ+missile+OR+nuclear+when:7d&hl=en-US&gl=US&ceid=US:en",
        "korea",
        "korea",
    ),
    (
        "Google News: Indo-Pacific",
        "https://news.google.com/rss/search?q=%22Taiwan+Strait%22+OR+%22South+China+Sea%22+military+OR+warship+when:7d&hl=en-US&gl=US&ceid=US:en",
        "indo_pacific",
        "naval",
    ),
]

V3_EXTRA_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    ("BBC Latin America", "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml", "americas_latam", "regional"),
    (
        "Google News: Americas & Caribbean",
        "https://news.google.com/rss/search?q=Cuba+OR+Caribbean+OR+Haiti+OR+Mexico+OR+Venezuela+OR+Guyana+OR+Colombia+OR+Ecuador+OR+%22Panama+Canal%22+OR+Brazil+crisis+OR+military+OR+cartel+when:5d&hl=en-US&gl=US&ceid=US:en",
        "americas_latam",
        "wire",
    ),
    ("BBC US & Canada", "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml", "us_domestic", "regional"),
    (
        "Google News: US Security & Infrastructure",
        "https://news.google.com/rss/search?q=%22United+States%22+cyberattack+OR+%22power+grid%22+OR+%22National+Guard%22+OR+%22port+strike%22+OR+CISA+OR+DHS+when:3d&hl=en-US&gl=US&ceid=US:en",
        "us_domestic",
        "domestic",
    ),
]

V4_EXTRA_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    ("CISA Cybersecurity Advisories", "https://www.cisa.gov/cybersecurity-advisories/all.xml", "us_domestic", "Cyber / Infrastructure"),
    ("gCaptain Maritime", "https://gcaptain.com/feed/", "global", "Maritime / Shipping"),
]

V5_EXTRA_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    ("International Crisis Group", "https://www.crisisgroup.org/rss.xml", "global", "analysis"),
    ("Bellingcat", "https://www.bellingcat.com/feed/", "global", "osint"),
    ("Foreign Policy", "https://foreignpolicy.com/feed/", "global", "analysis"),
]

V6_FAST_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    (
        "Google News: Breaking Strikes (1h)",
        "https://news.google.com/rss/search?q=(airstrike+OR+%22missile+strike%22+OR+%22military+strike%22+OR+invasion+OR+blockade)+when:1h&hl=en-US&gl=US&ceid=US:en",
        "global",
        "breaking",
    ),
    ("Reuters World (RSSHub)", "rsshub://reuters/world", "global", "wire"),
    ("AP World News (RSSHub)", "rsshub://apnews/topics/world-news", "global", "wire"),
    ("Faytuks OSINT (Telegram)", "rsshub://telegram/channel/Faytuks", "global", "osint"),
    ("Aurora Intel (Telegram)", "rsshub://telegram/channel/auroraintel", "global", "osint"),
    ("OSINTdefender (Telegram)", "rsshub://telegram/channel/OSINTdefender", "global", "osint"),
    ("Clash Report (Telegram)", "rsshub://telegram/channel/clashreport", "global", "osint"),
]

DEFAULT_RSS_FEEDS: List[Tuple[str, str, str, str]] = [
    ("BBC World News", "https://feeds.bbci.co.uk/news/world/rss.xml", "global", "wire"),
    ("BBC Middle East", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "iran_me", "regional"),
    ("BBC Europe", "https://feeds.bbci.co.uk/news/world/europe/rss.xml", "global", "regional"),
    ("BBC Asia", "https://feeds.bbci.co.uk/news/world/asia/rss.xml", "global", "regional"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "global", "wire"),
    ("Kyiv Independent", "https://news.google.com/rss/search?q=site:kyivindependent.com+when:3d&hl=en-US&gl=US&ceid=US:en", "ukraine", "osint"),
    ("War on the Rocks", "https://warontherocks.com/feed/", "global", "defense"),
    ("USNI News", "https://news.usni.org/feed", "global", "naval"),
    ("38 North", "https://www.38north.org/feed/", "korea", "korea"),
    ("The War Zone", "https://www.twz.com/feed", "global", "defense"),
    ("Defense One", "https://www.defenseone.com/rss/all/", "global", "defense"),
    ("ReliefWeb Crises", "https://reliefweb.int/updates/rss.xml", "global", "humanitarian"),
] + V2_EXTRA_RSS_FEEDS + V3_EXTRA_RSS_FEEDS + V4_EXTRA_RSS_FEEDS + V5_EXTRA_RSS_FEEDS + V6_FAST_RSS_FEEDS

V2_EXTRA_YOUTUBE_CHANNELS: List[Tuple[str, str, str, str]] = [
    ("UCT_yBgKSiwb3WP4ACPnF5nA", "What's Going on With Shipping?", "@wgowshipping", "red_sea"),
    ("UCiUteckG37fXz0g5h8iZ_0g", "Ward Carroll", "@WardCarroll", "global"),
    ("UCPPfK7Nq_yQR84rn1wcTXBg", "Anders Puck Nielsen", "@anderspuck", "ukraine"),
    ("UC8URMa1fI4rlaLc-Lhev2fQ", "Ryan McBeth", "@RyanMcBethProgramming", "global"),
    ("UCzMV_BNHRP71kMA7ZZ95MaA", "Covert Cabal", "@CovertCabal", "global"),
    ("UC9bMgCQyFNaMPsK9GtzM5dQ", "Sub Brief", "@SubBrief", "indo_pacific"),
    ("UCL_A4jkwvKuMyToAPy3FQKQ", "Council on Foreign Relations", "@cfr", "global"),
    ("UCXW9oUSOwt7mcTT5d_5hQcA", "Good Times Bad Times", "@GoodTimesBadTimes", "global"),
]

DEFAULT_YOUTUBE_CHANNELS: List[Tuple[str, str, str, str]] = [
    ("UCC3ehuUksTyQ7bbjGntmx3Q", "Perun", "@PerunAU", "global"),
    ("UCwnKziETDbHJtx78nIkfYug", "CaspianReport", "@CaspianReport", "global"),
    ("UC75suCpChvMVC_9ij7rUpxw", "Preston Stewart", "@PrestonStewart", "ukraine"),
    ("UCr5jq6MC_VCe1c5ciIZtk_w", "CSIS", "@CSIS", "global"),
    ("UCSq3p5NKEtyp5Rjd4ctiEbg", "Task & Purpose", "@TaskandPurpose", "global"),
    ("UC9h8BDcXwkhZtnqoQJ7PggA", "WarFronts", "@WarFronts", "global"),
] + V2_EXTRA_YOUTUBE_CHANNELS


@register_schema_initializer
def init_sitroom_schema(conn: sqlite3.Connection) -> None:
    """Create Situation Room SQLite tables and seed default OSINT feeds/channels on first boot."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_rss_feeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            theater TEXT NOT NULL DEFAULT 'global',
            category TEXT NOT NULL DEFAULT 'wire',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_youtube_channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            handle TEXT NOT NULL DEFAULT '',
            focus TEXT NOT NULL DEFAULT 'global',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_sitrep_cache (
            theater TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            model TEXT NOT NULL,
            generated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_video_cache (
            video_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            channel_name TEXT NOT NULL,
            video_url TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            model TEXT NOT NULL,
            analyzed_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_snapshot_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_watch_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL UNIQUE,
            theater TEXT NOT NULL DEFAULT 'all',
            min_severity TEXT NOT NULL DEFAULT 'high',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_daily_metrics (
            metric_date TEXT NOT NULL,
            theater TEXT NOT NULL,
            article_count INTEGER NOT NULL DEFAULT 0,
            high_crit_count INTEGER NOT NULL DEFAULT 0,
            avg_severity REAL NOT NULL DEFAULT 0,
            escalation_score INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (metric_date, theater)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_custom_theaters (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            short_name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            center_lat REAL NOT NULL DEFAULT 20.0,
            center_lng REAL NOT NULL DEFAULT 0.0,
            zoom INTEGER NOT NULL DEFAULT 5,
            gdelt_query TEXT NOT NULL DEFAULT '',
            keywords_json TEXT NOT NULL DEFAULT '[]',
            market_channels_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_provider_config (
            provider TEXT PRIMARY KEY,
            config_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_directive_dossiers (
            directive_key TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            model TEXT NOT NULL,
            generated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_acled_weekly (
            week TEXT NOT NULL,
            region TEXT NOT NULL DEFAULT '',
            country TEXT NOT NULL,
            admin1 TEXT NOT NULL DEFAULT '',
            disorder_type TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL DEFAULT '',
            sub_event_type TEXT NOT NULL DEFAULT '',
            events INTEGER NOT NULL DEFAULT 0,
            fatalities INTEGER NOT NULL DEFAULT 0,
            population_exposure INTEGER NOT NULL DEFAULT 0,
            centroid_lat REAL,
            centroid_lng REAL,
            theater TEXT NOT NULL DEFAULT 'global',
            dataset_slug TEXT NOT NULL DEFAULT '',
            imported_at TEXT NOT NULL,
            PRIMARY KEY (week, country, admin1, sub_event_type)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sitroom_acled_theater_week ON sitroom_acled_weekly(theater, week DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sitroom_acled_country_week ON sitroom_acled_weekly(country, week DESC)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_signal_baselines (
            theater TEXT NOT NULL,
            stream_key TEXT NOT NULL,
            sample_count INTEGER NOT NULL DEFAULT 0,
            mean REAL NOT NULL DEFAULT 0.0,
            m2 REAL NOT NULL DEFAULT 0.0,
            last_value REAL NOT NULL DEFAULT 0.0,
            last_updated_at TEXT NOT NULL,
            PRIMARY KEY (theater, stream_key)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            theater TEXT NOT NULL DEFAULT 'global',
            status TEXT NOT NULL DEFAULT 'active',
            summary TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            ai_brief_json TEXT NOT NULL DEFAULT '',
            ai_model TEXT NOT NULL DEFAULT '',
            ai_generated_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sitroom_case_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id INTEGER NOT NULL REFERENCES sitroom_cases(id) ON DELETE CASCADE,
            item_type TEXT NOT NULL DEFAULT 'article',
            title TEXT NOT NULL,
            subtitle TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            theater TEXT NOT NULL DEFAULT 'global',
            severity TEXT NOT NULL DEFAULT 'moderate',
            occurred_at TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            analyst_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_sitroom_case_items_case ON sitroom_case_items(case_id, created_at DESC)"
    )

    now = datetime.now(timezone.utc).isoformat()
    feed_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM sitroom_rss_feeds").fetchone()["cnt"]
    if feed_cnt == 0:
        conn.executemany(
            """
            INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            [(name, url, theater, cat, now) for name, url, theater, cat in DEFAULT_RSS_FEEDS],
        )
        conn.execute(
            "INSERT OR IGNORE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("meta:feeds_v2_seeded", "true", now),
        )
        conn.execute(
            "INSERT OR IGNORE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("meta:feeds_v3_seeded", "true", now),
        )
        conn.execute(
            "INSERT OR IGNORE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("meta:feeds_kyiv_ind_v1_migrated", "true", now),
        )
    else:
        v2_seeded = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_v2_seeded'"
        ).fetchone()
        if not v2_seeded:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(name, url, theater, cat, now) for name, url, theater, cat in V2_EXTRA_RSS_FEEDS],
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_v2_seeded", "true", now),
            )
        v3_seeded = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_v3_seeded'"
        ).fetchone()
        if not v3_seeded:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(name, url, theater, cat, now) for name, url, theater, cat in V3_EXTRA_RSS_FEEDS],
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_v3_seeded", "true", now),
            )
        v4_seeded = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_v4_seeded'"
        ).fetchone()
        if not v4_seeded:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(name, url, theater, cat, now) for name, url, theater, cat in V4_EXTRA_RSS_FEEDS],
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_v4_seeded", "true", now),
            )
        v5_seeded = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_v5_seeded'"
        ).fetchone()
        if not v5_seeded:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(name, url, theater, cat, now) for name, url, theater, cat in V5_EXTRA_RSS_FEEDS],
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_v5_seeded", "true", now),
            )
        ki_migrated = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_kyiv_ind_v1_migrated'"
        ).fetchone()
        if not ki_migrated:
            conn.execute(
                """
                UPDATE sitroom_rss_feeds
                SET url = 'https://news.google.com/rss/search?q=site:kyivindependent.com+when:3d&hl=en-US&gl=US&ceid=US:en'
                WHERE url = 'https://kyivindependent.com/feed/'
                """
            )
            conn.execute(
                """
                DELETE FROM sitroom_snapshot_cache
                WHERE cache_key IN ('rss_articles', 'crosscheck_external_v1', 'domestic_ground_truth_v1', 'domestic_directives_v1')
                """
            )
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_kyiv_ind_v1_migrated", "true", now),
            )
        global_defaults_v6 = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_global_defaults_v6_migrated'"
        ).fetchone()
        if not global_defaults_v6:
            conn.execute(
                """
                UPDATE sitroom_rss_feeds
                SET theater = 'global'
                WHERE url IN (
                    'https://news.usni.org/feed',
                    'https://www.aljazeera.com/xml/rss/all.xml',
                    'https://reliefweb.int/updates/rss.xml',
                    'https://feeds.bbci.co.uk/news/world/europe/rss.xml',
                    'https://feeds.bbci.co.uk/news/world/asia/rss.xml',
                    'https://gcaptain.com/feed/'
                )
                """
            )
            conn.execute(
                """
                UPDATE sitroom_rss_feeds
                SET theater = 'us_domestic'
                WHERE url = 'https://www.cisa.gov/cybersecurity-advisories/all.xml'
                """
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_global_defaults_v6_migrated", "true", now),
            )
        fast_osint_v6 = conn.execute(
            "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:feeds_v6_fast_osint_seeded'"
        ).fetchone()
        if not fast_osint_v6:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_rss_feeds (name, url, theater, category, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(name, url, theater, cat, now) for name, url, theater, cat in V6_FAST_RSS_FEEDS],
            )
            conn.execute(
                """
                UPDATE sitroom_rss_feeds
                SET name = 'Google News: Americas & Caribbean',
                    url = 'https://news.google.com/rss/search?q=Cuba+OR+Caribbean+OR+Haiti+OR+Mexico+OR+Venezuela+OR+Guyana+OR+Colombia+OR+Ecuador+OR+%22Panama+Canal%22+OR+Brazil+crisis+OR+military+OR+cartel+when:5d&hl=en-US&gl=US&ceid=US:en'
                WHERE name = 'Google News: South America & LatAm'
                """
            )
            conn.execute("DELETE FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles'")
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:feeds_v6_fast_osint_seeded", "true", now),
            )

    yt_v1_seeded = conn.execute(
        "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:yt_channels_v1_seeded'"
    ).fetchone()
    if not yt_v1_seeded:
        yt_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM sitroom_youtube_channels").fetchone()["cnt"]
        if yt_cnt == 0:
            conn.executemany(
                """
                INSERT OR IGNORE INTO sitroom_youtube_channels (channel_id, name, handle, focus, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                [(cid, name, handle, focus, now) for cid, name, handle, focus in DEFAULT_YOUTUBE_CHANNELS],
            )
            conn.execute(
                "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
                ("meta:yt_channels_v2_seeded", "true", now),
            )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("meta:yt_channels_v1_seeded", "true", now),
        )

    yt_v2_seeded = conn.execute(
        "SELECT 1 FROM sitroom_snapshot_cache WHERE cache_key = 'meta:yt_channels_v2_seeded'"
    ).fetchone()
    if not yt_v2_seeded:
        conn.executemany(
            """
            INSERT OR IGNORE INTO sitroom_youtube_channels (channel_id, name, handle, focus, enabled, created_at)
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            [(cid, name, handle, focus, now) for cid, name, handle, focus in V2_EXTRA_YOUTUBE_CHANNELS],
        )
        conn.execute(
            "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("meta:yt_channels_v2_seeded", "true", now),
        )

    watch_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM sitroom_watch_rules").fetchone()["cnt"]
    if watch_cnt == 0:
        default_watches = [
            ("Strait of Hormuz", "iran_me", "high"),
            ("Natanz", "iran_me", "elevated"),
            ("ICBM", "korea", "high"),
            ("Taiwan Strait", "indo_pacific", "high"),
            ("Pokrovsk", "ukraine", "high"),
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO sitroom_watch_rules (keyword, theater, min_severity, enabled, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            [(kw, th, sev, now) for kw, th, sev in default_watches],
        )

    conn.commit()
