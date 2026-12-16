from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.database import register_schema_initializer

DEFAULT_ROSTER_SLOTS: Dict[str, int] = {
    "C": 2,
    "1B": 1,
    "2B": 1,
    "3B": 1,
    "SS": 1,
    "MI": 1,
    "CI": 1,
    "OF": 5,
    "UTIL": 1,
    "SP": 0,
    "RP": 0,
    "P": 9,
}

DEFAULT_HITTING_CATEGORIES: List[str] = ["R", "HR", "RBI", "SB", "AVG"]
DEFAULT_PITCHING_CATEGORIES: List[str] = ["W", "SV", "SO", "ERA", "WHIP"]
DEFAULT_CONSENSUS_WEIGHTS: Dict[str, float] = {"Statcast-Marcel": 1.0}

DEFAULT_BASEBALL_NEWS_FEEDS = [
    ("MLB Trade Rumors", "Transactions", "https://www.mlbtraderumors.com/feed"),
    ("MLBTR Transactions", "Transactions", "https://feeds.feedburner.com/MLBTRTransactions"),
    ("RotoGraphs (FanGraphs)", "Strategy", "https://fantasy.fangraphs.com/feed/"),
    ("FanGraphs Blogs", "Analytics", "https://blogs.fangraphs.com/feed/"),
    ("Pitcher List", "Pitching & Roles", "https://www.pitcherlist.com/feed/"),
    ("RotoBaller MLB", "News & Sleepers", "https://www.rotoballer.com/category/fantasy-baseball/feed"),
    ("Razzball", "Strategy", "https://razzball.com/feed/"),
    ("Just Baseball", "Prospects", "https://www.justbaseball.com/feed/"),
    ("MLB.com News", "Official MLB", "https://www.mlb.com/feeds/news/rss.xml"),
]

DEFAULT_BASEBALL_YT_CHANNELS = [
    ("pending:@RatesBarrels", "Rates & Barrels (The Athletic)", "@RatesBarrels", "Analytics & NFBC"),
    ("pending:@PitcherList", "Pitcher List", "@PitcherList", "Pitching & Roles"),
    ("pending:@FantasyBaseballToday", "Fantasy Baseball Today (CBS)", "@FantasyBaseballToday", "Daily Rankings & Mock Drafts"),
    ("pending:@fantasyprosmlb", "FantasyPros MLB", "@fantasyprosmlb", "Draft Strategy & ADP"),
    ("pending:@JustBaseballMedia", "Just Baseball Media", "@JustBaseballMedia", "Prospects & Analytics"),
    ("pending:@RazzballFantasy", "Razzball Fantasy", "@RazzballFantasy", "NFBC & Roto Strategy"),
]

LEAGUE_PRESETS: Dict[str, Dict[str, Any]] = {
    "nfbc_dc": {
        "name": "NFBC Draft Champions (15-Team, 50-Rd)",
        "num_teams": 15,
        "draft_type": "snake",
        "draft_rounds": 50,
        "draft_slot": 8,
        "current_pick": 1,
        "min_ip": 950,
        "bench_slots": 27,
        "budget": 260,
        "hitter_budget_pct": 68.0,
        "roster_slots": dict(DEFAULT_ROSTER_SLOTS),
        "hitting_categories": ["R", "HR", "RBI", "SB", "AVG"],
        "pitching_categories": ["W", "SV", "SO", "ERA", "WHIP"],
    },
    "15_5x5": {
        "name": "15-Team 5x5 NFBC Main Event (30-Rd)",
        "num_teams": 15,
        "draft_type": "snake",
        "draft_rounds": 30,
        "draft_slot": 8,
        "current_pick": 1,
        "min_ip": 950,
        "bench_slots": 7,
        "budget": 260,
        "hitter_budget_pct": 68.0,
        "roster_slots": dict(DEFAULT_ROSTER_SLOTS),
        "hitting_categories": ["R", "HR", "RBI", "SB", "AVG"],
        "pitching_categories": ["W", "SV", "SO", "ERA", "WHIP"],
    },
    "12_5x5": {
        "name": "12-Team 5x5 Auction",
        "num_teams": 12,
        "draft_type": "auction",
        "draft_rounds": 23,
        "draft_slot": 6,
        "current_pick": 1,
        "min_ip": 0,
        "bench_slots": 0,
        "budget": 260,
        "hitter_budget_pct": 68.0,
        "roster_slots": {
            "C": 2,
            "1B": 1,
            "2B": 1,
            "3B": 1,
            "SS": 1,
            "MI": 1,
            "CI": 1,
            "OF": 5,
            "UTIL": 1,
            "SP": 6,
            "RP": 3,
            "P": 0,
        },
        "hitting_categories": ["R", "HR", "RBI", "SB", "AVG"],
        "pitching_categories": ["W", "SV", "SO", "ERA", "WHIP"],
    },
    "12_6x6": {
        "name": "12-Team 6x6 OBP + QS/SV+HLD",
        "num_teams": 12,
        "draft_type": "auction",
        "draft_rounds": 23,
        "draft_slot": 6,
        "current_pick": 1,
        "min_ip": 0,
        "bench_slots": 0,
        "budget": 260,
        "hitter_budget_pct": 67.0,
        "roster_slots": {
            "C": 2,
            "1B": 1,
            "2B": 1,
            "3B": 1,
            "SS": 1,
            "MI": 1,
            "CI": 1,
            "OF": 5,
            "UTIL": 1,
            "SP": 6,
            "RP": 3,
            "P": 0,
        },
        "hitting_categories": ["R", "HR", "RBI", "SB", "AVG", "OBP"],
        "pitching_categories": ["QS", "SV+HLD", "SO", "ERA", "WHIP", "W"],
    },
    "10_5x5": {
        "name": "10-Team 5x5 Standard",
        "num_teams": 10,
        "draft_type": "snake",
        "draft_rounds": 23,
        "draft_slot": 5,
        "current_pick": 1,
        "min_ip": 0,
        "bench_slots": 4,
        "budget": 260,
        "hitter_budget_pct": 68.0,
        "roster_slots": {
            "C": 1,
            "1B": 1,
            "2B": 1,
            "3B": 1,
            "SS": 1,
            "MI": 1,
            "CI": 1,
            "OF": 5,
            "UTIL": 2,
            "SP": 6,
            "RP": 3,
            "P": 0,
        },
        "hitting_categories": ["R", "HR", "RBI", "SB", "AVG"],
        "pitching_categories": ["W", "SV", "SO", "ERA", "WHIP"],
    },
}


@register_schema_initializer
def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS baseball_league_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            name TEXT NOT NULL DEFAULT 'NFBC Draft Champions (15-Team, 50-Rd)',
            num_teams INTEGER NOT NULL DEFAULT 15,
            draft_type TEXT NOT NULL DEFAULT 'snake',
            draft_rounds INTEGER NOT NULL DEFAULT 50,
            draft_slot INTEGER NOT NULL DEFAULT 8,
            current_pick INTEGER NOT NULL DEFAULT 1,
            min_ip INTEGER NOT NULL DEFAULT 950,
            bench_slots INTEGER NOT NULL DEFAULT 27,
            budget INTEGER NOT NULL DEFAULT 260,
            hitter_budget_pct REAL NOT NULL DEFAULT 68.0,
            roster_slots_json TEXT NOT NULL,
            hitting_categories_json TEXT NOT NULL,
            pitching_categories_json TEXT NOT NULL,
            consensus_weights_json TEXT NOT NULL,
            active_season INTEGER NOT NULL DEFAULT 2026,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_players (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mlbam_id INTEGER UNIQUE,
            fangraphs_id TEXT UNIQUE,
            name TEXT NOT NULL,
            name_norm TEXT NOT NULL,
            team TEXT NOT NULL DEFAULT '',
            positions TEXT NOT NULL DEFAULT '',
            primary_pos TEXT NOT NULL DEFAULT '',
            player_type TEXT NOT NULL,
            age INTEGER,
            bats TEXT NOT NULL DEFAULT '',
            throws TEXT NOT NULL DEFAULT '',
            adp REAL,
            adp_min REAL,
            adp_max REAL,
            roster_status TEXT NOT NULL DEFAULT '',
            roster_status_desc TEXT NOT NULL DEFAULT '',
            on_40_man INTEGER,
            depth_pos TEXT NOT NULL DEFAULT '',
            depth_order INTEGER,
            lineup_slot INTEGER,
            role_tag TEXT NOT NULL DEFAULT '',
            platoon_note TEXT NOT NULL DEFAULT '',
            roster_source TEXT NOT NULL DEFAULT '',
            roster_updated_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_season_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL REFERENCES baseball_players(id) ON DELETE CASCADE,
            season INTEGER NOT NULL,
            player_type TEXT NOT NULL,
            g INTEGER DEFAULT 0,
            pa INTEGER DEFAULT 0,
            ab INTEGER DEFAULT 0,
            r REAL DEFAULT 0,
            h REAL DEFAULT 0,
            hr REAL DEFAULT 0,
            rbi REAL DEFAULT 0,
            sb REAL DEFAULT 0,
            bb REAL DEFAULT 0,
            so REAL DEFAULT 0,
            avg REAL,
            obp REAL,
            slg REAL,
            ops REAL,
            babip REAL,
            iso REAL,
            woba REAL,
            wrc_plus REAL,
            war REAL,
            gs INTEGER DEFAULT 0,
            ip REAL DEFAULT 0,
            w REAL DEFAULT 0,
            l REAL DEFAULT 0,
            qs REAL DEFAULT 0,
            sv REAL DEFAULT 0,
            hld REAL DEFAULT 0,
            er REAL DEFAULT 0,
            hits_allowed REAL DEFAULT 0,
            bb_allowed REAL DEFAULT 0,
            k REAL DEFAULT 0,
            era REAL,
            whip REAL,
            k9 REAL,
            bb9 REAL,
            fip REAL,
            xfip REAL,
            siera REAL,
            k_bb_pct REAL,
            xba REAL,
            xslg REAL,
            xwoba REAL,
            xera REAL,
            barrel_pct REAL,
            hard_hit_pct REAL,
            avg_ev REAL,
            sweet_spot_pct REAL,
            whiff_pct REAL,
            csw_pct REAL,
            stuff_plus REAL,
            sprint_speed REAL,
            bat_speed REAL,
            fast_swing_pct REAL,
            squared_up_pct REAL,
            blast_pct REAL,
            max_ev REAL,
            chase_pct REAL,
            z_contact_pct REAL,
            pull_pct REAL,
            k_pct REAL,
            bb_pct REAL,
            fb_velo REAL,
            gb_pct REAL,
            f_strike_pct REAL,
            h2_pa INTEGER,
            h2_ops REAL,
            h2_hr REAL,
            h2_sb REAL,
            h2_k_pct REAL,
            h2_ip REAL,
            h2_era REAL,
            h2_k_bb_pct REAL,
            updated_at TEXT NOT NULL,
            UNIQUE(player_id, season, player_type)
        );

        CREATE TABLE IF NOT EXISTS baseball_projections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL REFERENCES baseball_players(id) ON DELETE CASCADE,
            system_name TEXT NOT NULL,
            season INTEGER NOT NULL,
            player_type TEXT NOT NULL,
            g REAL DEFAULT 0,
            pa REAL DEFAULT 0,
            ab REAL DEFAULT 0,
            r REAL DEFAULT 0,
            h REAL DEFAULT 0,
            hr REAL DEFAULT 0,
            rbi REAL DEFAULT 0,
            sb REAL DEFAULT 0,
            avg REAL,
            obp REAL,
            slg REAL,
            ops REAL,
            woba REAL,
            wrc_plus REAL,
            war REAL,
            gs REAL DEFAULT 0,
            ip REAL DEFAULT 0,
            w REAL DEFAULT 0,
            qs REAL DEFAULT 0,
            sv REAL DEFAULT 0,
            hld REAL DEFAULT 0,
            er REAL DEFAULT 0,
            hits_allowed REAL DEFAULT 0,
            bb_allowed REAL DEFAULT 0,
            k REAL DEFAULT 0,
            era REAL,
            whip REAL,
            k9 REAL,
            fip REAL,
            xfip REAL,
            k_bb_pct REAL,
            adp REAL,
            updated_at TEXT NOT NULL,
            UNIQUE(player_id, system_name, season, player_type)
        );

        CREATE TABLE IF NOT EXISTS baseball_draft_state (
            player_id INTEGER PRIMARY KEY REFERENCES baseball_players(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'available',
            drafted_price REAL,
            drafted_round INTEGER,
            drafted_pick INTEGER,
            draft_seq INTEGER,
            queue_order INTEGER,
            roster_slot TEXT NOT NULL DEFAULT '',
            tag TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL DEFAULT 'NFBC DC #1',
            num_teams INTEGER NOT NULL DEFAULT 15,
            draft_type TEXT NOT NULL DEFAULT 'snake',
            draft_rounds INTEGER NOT NULL DEFAULT 50,
            draft_slot INTEGER NOT NULL DEFAULT 8,
            current_pick INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'active',
            entry_fee REAL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_draft_picks (
            draft_id INTEGER NOT NULL REFERENCES baseball_drafts(id) ON DELETE CASCADE,
            player_id INTEGER NOT NULL REFERENCES baseball_players(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'available',
            drafted_price REAL,
            drafted_round INTEGER,
            drafted_pick INTEGER,
            draft_seq INTEGER,
            roster_slot TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (draft_id, player_id)
        );

        CREATE TABLE IF NOT EXISTS baseball_imports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_type TEXT NOT NULL,
            system_name TEXT NOT NULL,
            season INTEGER NOT NULL,
            player_type TEXT NOT NULL DEFAULT 'all',
            row_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ok',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_ai_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            model_used TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_news_feeds (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            publisher TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Fantasy',
            url TEXT NOT NULL UNIQUE,
            enabled INTEGER NOT NULL DEFAULT 1,
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_youtube_channels (
            channel_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            handle TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'Strategy & Analysis',
            added_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_youtube_analyses (
            video_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            channel_name TEXT NOT NULL DEFAULT '',
            published_at TEXT,
            thumbnail_url TEXT NOT NULL DEFAULT '',
            video_url TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            takeaways_json TEXT NOT NULL DEFAULT '[]',
            player_mentions_json TEXT NOT NULL DEFAULT '[]',
            injury_role_alerts_json TEXT NOT NULL DEFAULT '[]',
            transcript_excerpt TEXT,
            model_used TEXT,
            analyzed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS baseball_adp_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL REFERENCES baseball_players(id) ON DELETE CASCADE,
            snapshot_date TEXT NOT NULL,
            source_name TEXT NOT NULL,
            adp REAL NOT NULL,
            adp_min REAL,
            adp_max REAL,
            UNIQUE(player_id, snapshot_date, source_name)
        );

        CREATE TABLE IF NOT EXISTS baseball_spring_stats (
            player_id INTEGER NOT NULL REFERENCES baseball_players(id) ON DELETE CASCADE,
            season INTEGER NOT NULL,
            player_type TEXT NOT NULL,
            g INTEGER DEFAULT 0,
            pa INTEGER DEFAULT 0,
            ab INTEGER DEFAULT 0,
            hr REAL DEFAULT 0,
            r REAL DEFAULT 0,
            rbi REAL DEFAULT 0,
            sb REAL DEFAULT 0,
            avg REAL,
            ops REAL,
            ip REAL DEFAULT 0,
            k REAL DEFAULT 0,
            bb REAL DEFAULT 0,
            era REAL,
            whip REAL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(player_id, season, player_type)
        );

        CREATE INDEX IF NOT EXISTS idx_baseball_players_norm ON baseball_players(name_norm, player_type);
        CREATE INDEX IF NOT EXISTS idx_baseball_stats_season ON baseball_season_stats(season, player_type);
        CREATE INDEX IF NOT EXISTS idx_baseball_proj_sys ON baseball_projections(system_name, season, player_type);
        CREATE INDEX IF NOT EXISTS idx_baseball_draft_picks_draft ON baseball_draft_picks(draft_id, status);
        CREATE INDEX IF NOT EXISTS idx_baseball_draft_picks_player ON baseball_draft_picks(player_id, status);
        CREATE INDEX IF NOT EXISTS idx_baseball_adp_hist_player ON baseball_adp_history(player_id, snapshot_date);
        """
    )

    # Idempotent cleanup of FanGraphs placeholder ADP values (>= 900)
    conn.execute("UPDATE baseball_players SET adp = NULL, adp_min = NULL, adp_max = NULL WHERE adp >= 900")
    conn.execute("UPDATE baseball_projections SET adp = NULL WHERE adp >= 900")

    # Idempotent migrations for databases created prior to NFBC DC support
    ls_cols = {r["name"] for r in conn.execute("PRAGMA table_info(baseball_league_settings)").fetchall()}
    if "draft_type" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN draft_type TEXT NOT NULL DEFAULT 'snake'")
    if "draft_rounds" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN draft_rounds INTEGER NOT NULL DEFAULT 50")
    if "draft_slot" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN draft_slot INTEGER NOT NULL DEFAULT 8")
    if "current_pick" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN current_pick INTEGER NOT NULL DEFAULT 1")
    if "min_ip" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN min_ip INTEGER NOT NULL DEFAULT 950")
    if "bench_slots" not in ls_cols:
        conn.execute("ALTER TABLE baseball_league_settings ADD COLUMN bench_slots INTEGER NOT NULL DEFAULT 27")

    p_cols = {r["name"] for r in conn.execute("PRAGMA table_info(baseball_players)").fetchall()}
    if "adp_min" not in p_cols:
        conn.execute("ALTER TABLE baseball_players ADD COLUMN adp_min REAL")
    if "adp_max" not in p_cols:
        conn.execute("ALTER TABLE baseball_players ADD COLUMN adp_max REAL")
    for col_name, col_def in (
        ("roster_status", "TEXT NOT NULL DEFAULT ''"),
        ("roster_status_desc", "TEXT NOT NULL DEFAULT ''"),
        ("on_40_man", "INTEGER"),
        ("depth_pos", "TEXT NOT NULL DEFAULT ''"),
        ("depth_order", "INTEGER"),
        ("lineup_slot", "INTEGER"),
        ("role_tag", "TEXT NOT NULL DEFAULT ''"),
        ("platoon_note", "TEXT NOT NULL DEFAULT ''"),
        ("roster_source", "TEXT NOT NULL DEFAULT ''"),
        ("roster_updated_at", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col_name not in p_cols:
            conn.execute(f"ALTER TABLE baseball_players ADD COLUMN {col_name} {col_def}")

    ds_cols = {r["name"] for r in conn.execute("PRAGMA table_info(baseball_draft_state)").fetchall()}
    if "drafted_pick" not in ds_cols:
        conn.execute("ALTER TABLE baseball_draft_state ADD COLUMN drafted_pick INTEGER")
    if "draft_seq" not in ds_cols:
        conn.execute("ALTER TABLE baseball_draft_state ADD COLUMN draft_seq INTEGER")
    if "queue_order" not in ds_cols:
        conn.execute("ALTER TABLE baseball_draft_state ADD COLUMN queue_order INTEGER")

    ss_cols = {r["name"] for r in conn.execute("PRAGMA table_info(baseball_season_stats)").fetchall()}
    for col_name, col_type in (
        ("bat_speed", "REAL"),
        ("fast_swing_pct", "REAL"),
        ("squared_up_pct", "REAL"),
        ("blast_pct", "REAL"),
        ("max_ev", "REAL"),
        ("chase_pct", "REAL"),
        ("z_contact_pct", "REAL"),
        ("pull_pct", "REAL"),
        ("k_pct", "REAL"),
        ("bb_pct", "REAL"),
        ("fb_velo", "REAL"),
        ("gb_pct", "REAL"),
        ("f_strike_pct", "REAL"),
        ("h2_pa", "INTEGER"),
        ("h2_ops", "REAL"),
        ("h2_hr", "REAL"),
        ("h2_sb", "REAL"),
        ("h2_k_pct", "REAL"),
        ("h2_ip", "REAL"),
        ("h2_era", "REAL"),
        ("h2_k_bb_pct", "REAL"),
    ):
        if col_name not in ss_cols:
            conn.execute(f"ALTER TABLE baseball_season_stats ADD COLUMN {col_name} {col_type}")

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT OR IGNORE INTO baseball_league_settings (
            id, name, num_teams, draft_type, draft_rounds, draft_slot, current_pick,
            min_ip, bench_slots, budget, hitter_budget_pct,
            roster_slots_json, hitting_categories_json, pitching_categories_json,
            consensus_weights_json, active_season, updated_at
        ) VALUES (1, ?, 15, 'snake', 50, 8, 1, 950, 27, 260, 68.0, ?, ?, ?, ?, 2026, ?)
        """,
        (
            "NFBC Draft Champions (15-Team, 50-Rd)",
            json.dumps(DEFAULT_ROSTER_SLOTS),
            json.dumps(DEFAULT_HITTING_CATEGORIES),
            json.dumps(DEFAULT_PITCHING_CATEGORIES),
            json.dumps(DEFAULT_CONSENSUS_WEIGHTS),
            now_iso,
        ),
    )

    # Idempotent migration: seed Draft #1 from legacy singleton settings + picks
    draft_count_row = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_drafts").fetchone()
    if int(draft_count_row["cnt"]) == 0:
        ls_row = conn.execute("SELECT * FROM baseball_league_settings WHERE id = 1").fetchone()
        num_teams = int(ls_row["num_teams"]) if ls_row else 15
        draft_type = str(ls_row["draft_type"] or "snake") if ls_row else "snake"
        draft_rounds = int(ls_row["draft_rounds"] or 50) if ls_row else 50
        draft_slot = int(ls_row["draft_slot"] or 8) if ls_row else 8
        current_pick = int(ls_row["current_pick"] or 1) if ls_row else 1
        cur = conn.execute(
            """
            INSERT INTO baseball_drafts (
                name, num_teams, draft_type, draft_rounds, draft_slot, current_pick,
                status, entry_fee, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'active', NULL, '', ?, ?)
            """,
            ("NFBC DC #1", num_teams, draft_type, draft_rounds, draft_slot, current_pick, now_iso, now_iso),
        )
        first_draft_id = int(cur.lastrowid)
        legacy_picks = conn.execute(
            "SELECT * FROM baseball_draft_state WHERE status IN ('my_team', 'drafted')"
        ).fetchall()
        for lp in legacy_picks:
            conn.execute(
                """
                INSERT OR IGNORE INTO baseball_draft_picks (
                    draft_id, player_id, status, drafted_price, drafted_round,
                    drafted_pick, draft_seq, roster_slot, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    first_draft_id,
                    int(lp["player_id"]),
                    lp["status"],
                    lp["drafted_price"],
                    lp["drafted_round"],
                    lp["drafted_pick"],
                    lp["draft_seq"],
                    lp["roster_slot"] or "",
                    lp["updated_at"] or now_iso,
                ),
            )

    feed_count_row = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_news_feeds").fetchone()
    if int(feed_count_row["cnt"]) == 0:
        for pub, cat, url in DEFAULT_BASEBALL_NEWS_FEEDS:
            conn.execute(
                """
                INSERT OR IGNORE INTO baseball_news_feeds (publisher, category, url, enabled, added_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (pub, cat, url, now_iso),
            )

    yt_count_row = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_youtube_channels").fetchone()
    if int(yt_count_row["cnt"]) == 0:
        for cid, name, handle, cat in DEFAULT_BASEBALL_YT_CHANNELS:
            conn.execute(
                """
                INSERT OR IGNORE INTO baseball_youtube_channels (channel_id, name, handle, category, added_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, name, handle, cat, now_iso),
            )

    # Idempotent backfill: seed a baseline ADP snapshot if players already have ADP but history is empty
    adp_hist_cnt = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_adp_history").fetchone()
    if int(adp_hist_cnt["cnt"]) == 0:
        conn.execute(
            """
            INSERT OR IGNORE INTO baseball_adp_history (
                player_id, snapshot_date, source_name, adp, adp_min, adp_max
            )
            SELECT id, date('now'), 'NFBC ADP (baseline)', adp, adp_min, adp_max
            FROM baseball_players
            WHERE adp IS NOT NULL AND adp > 0 AND adp < 900
            """
        )


def get_league_settings(conn: sqlite3.Connection) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM baseball_league_settings WHERE id = 1").fetchone()
    if not row:
        return {
            "name": "NFBC Draft Champions (15-Team, 50-Rd)",
            "num_teams": 15,
            "draft_type": "snake",
            "draft_rounds": 50,
            "draft_slot": 8,
            "current_pick": 1,
            "min_ip": 950,
            "bench_slots": 27,
            "budget": 260,
            "hitter_budget_pct": 68.0,
            "roster_slots": dict(DEFAULT_ROSTER_SLOTS),
            "hitting_categories": list(DEFAULT_HITTING_CATEGORIES),
            "pitching_categories": list(DEFAULT_PITCHING_CATEGORIES),
            "consensus_weights": dict(DEFAULT_CONSENSUS_WEIGHTS),
            "active_season": 2026,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    d = dict(row)
    return {
        "name": d["name"],
        "num_teams": int(d["num_teams"]),
        "draft_type": str(d.get("draft_type") or "snake"),
        "draft_rounds": int(d.get("draft_rounds") or 50),
        "draft_slot": int(d.get("draft_slot") or 8),
        "current_pick": int(d.get("current_pick") or 1),
        "min_ip": int(d.get("min_ip") if d.get("min_ip") is not None else 950),
        "bench_slots": int(d.get("bench_slots") if d.get("bench_slots") is not None else 27),
        "budget": int(d["budget"]),
        "hitter_budget_pct": float(d["hitter_budget_pct"]),
        "roster_slots": json.loads(d["roster_slots_json"]),
        "hitting_categories": json.loads(d["hitting_categories_json"]),
        "pitching_categories": json.loads(d["pitching_categories_json"]),
        "consensus_weights": json.loads(d["consensus_weights_json"]),
        "active_season": int(d["active_season"]),
        "updated_at": d["updated_at"],
    }


def save_league_settings(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    current = get_league_settings(conn)
    num_teams = max(
        4,
        min(30, int(payload.get("num_teams") if payload.get("num_teams") is not None else current["num_teams"])),
    )
    draft_type_raw = str(payload.get("draft_type") or current.get("draft_type") or "snake").lower().strip()
    draft_type = "auction" if draft_type_raw == "auction" else "snake"
    draft_rounds = max(
        10,
        min(60, int(payload.get("draft_rounds") if payload.get("draft_rounds") is not None else current.get("draft_rounds", 50))),
    )
    draft_slot = max(
        1,
        min(num_teams, int(payload.get("draft_slot") if payload.get("draft_slot") is not None else current.get("draft_slot", 8))),
    )
    max_picks = num_teams * draft_rounds
    current_pick = max(
        1,
        min(max_picks, int(payload.get("current_pick") if payload.get("current_pick") is not None else current.get("current_pick", 1))),
    )
    min_ip = max(
        0,
        min(2000, int(payload.get("min_ip") if payload.get("min_ip") is not None else current.get("min_ip", 950))),
    )
    bench_slots = max(
        0,
        min(40, int(payload.get("bench_slots") if payload.get("bench_slots") is not None else current.get("bench_slots", 27))),
    )

    merged = {
        "name": str(payload.get("name") or current["name"]),
        "num_teams": num_teams,
        "draft_type": draft_type,
        "draft_rounds": draft_rounds,
        "draft_slot": draft_slot,
        "current_pick": current_pick,
        "min_ip": min_ip,
        "bench_slots": bench_slots,
        "budget": max(50, min(2000, int(payload.get("budget") if payload.get("budget") is not None else current["budget"]))),
        "hitter_budget_pct": max(30.0, min(85.0, float(payload.get("hitter_budget_pct") if payload.get("hitter_budget_pct") is not None else current["hitter_budget_pct"]))),
        "roster_slots": payload.get("roster_slots") if payload.get("roster_slots") is not None else current["roster_slots"],
        "hitting_categories": payload.get("hitting_categories") if payload.get("hitting_categories") is not None else current["hitting_categories"],
        "pitching_categories": payload.get("pitching_categories") if payload.get("pitching_categories") is not None else current["pitching_categories"],
        "consensus_weights": payload.get("consensus_weights") if payload.get("consensus_weights") is not None else current["consensus_weights"],
        "active_season": int(payload.get("active_season") if payload.get("active_season") is not None else current["active_season"]),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    conn.execute(
        """
        INSERT INTO baseball_league_settings (
            id, name, num_teams, draft_type, draft_rounds, draft_slot, current_pick,
            min_ip, bench_slots, budget, hitter_budget_pct,
            roster_slots_json, hitting_categories_json, pitching_categories_json,
            consensus_weights_json, active_season, updated_at
        ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            name = excluded.name,
            num_teams = excluded.num_teams,
            draft_type = excluded.draft_type,
            draft_rounds = excluded.draft_rounds,
            draft_slot = excluded.draft_slot,
            current_pick = excluded.current_pick,
            min_ip = excluded.min_ip,
            bench_slots = excluded.bench_slots,
            budget = excluded.budget,
            hitter_budget_pct = excluded.hitter_budget_pct,
            roster_slots_json = excluded.roster_slots_json,
            hitting_categories_json = excluded.hitting_categories_json,
            pitching_categories_json = excluded.pitching_categories_json,
            consensus_weights_json = excluded.consensus_weights_json,
            active_season = excluded.active_season,
            updated_at = excluded.updated_at
        """,
        (
            merged["name"],
            merged["num_teams"],
            merged["draft_type"],
            merged["draft_rounds"],
            merged["draft_slot"],
            merged["current_pick"],
            merged["min_ip"],
            merged["bench_slots"],
            merged["budget"],
            merged["hitter_budget_pct"],
            json.dumps(merged["roster_slots"]),
            json.dumps(merged["hitting_categories"]),
            json.dumps(merged["pitching_categories"]),
            json.dumps(merged["consensus_weights"]),
            merged["active_season"],
            merged["updated_at"],
        ),
    )
    conn.commit()
    return get_league_settings(conn)


def _format_draft_row(row: sqlite3.Row | Dict[str, Any]) -> Dict[str, Any]:
    d = dict(row)
    num_teams = max(4, min(30, int(d.get("num_teams") or 15)))
    draft_rounds = max(10, min(60, int(d.get("draft_rounds") or 50)))
    total_picks = num_teams * draft_rounds
    draft_slot = max(1, min(num_teams, int(d.get("draft_slot") or 8)))
    current_pick = max(1, min(total_picks, int(d.get("current_pick") or 1)))
    current_round = ((current_pick - 1) // num_teams) + 1
    return {
        "id": int(d["id"]),
        "name": str(d.get("name") or f"NFBC DC #{d['id']}"),
        "num_teams": num_teams,
        "draft_type": str(d.get("draft_type") or "snake"),
        "draft_rounds": draft_rounds,
        "draft_slot": draft_slot,
        "current_pick": current_pick,
        "current_round": current_round,
        "total_picks": total_picks,
        "status": str(d.get("status") or "active"),
        "entry_fee": float(d["entry_fee"]) if d.get("entry_fee") is not None else None,
        "notes": str(d.get("notes") or ""),
        "my_team_count": int(d.get("my_team_count") or 0),
        "total_drafted_count": int(d.get("total_drafted_count") or 0),
        "created_at": str(d.get("created_at") or ""),
        "updated_at": str(d.get("updated_at") or ""),
    }


def list_drafts(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT d.*,
               COALESCE(SUM(CASE WHEN p.status = 'my_team' THEN 1 ELSE 0 END), 0) AS my_team_count,
               COALESCE(SUM(CASE WHEN p.status IN ('my_team', 'drafted') THEN 1 ELSE 0 END), 0) AS total_drafted_count
        FROM baseball_drafts d
        LEFT JOIN baseball_draft_picks p ON p.draft_id = d.id
        GROUP BY d.id
        ORDER BY CASE d.status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END, d.id ASC
        """
    ).fetchall()
    return [_format_draft_row(r) for r in rows]


def resolve_draft(conn: sqlite3.Connection, draft_id: Optional[int] = None) -> Dict[str, Any]:
    base_sql = """
        SELECT d.*,
               COALESCE(SUM(CASE WHEN p.status = 'my_team' THEN 1 ELSE 0 END), 0) AS my_team_count,
               COALESCE(SUM(CASE WHEN p.status IN ('my_team', 'drafted') THEN 1 ELSE 0 END), 0) AS total_drafted_count
        FROM baseball_drafts d
        LEFT JOIN baseball_draft_picks p ON p.draft_id = d.id
    """
    if draft_id is not None:
        row = conn.execute(f"{base_sql} WHERE d.id = ? GROUP BY d.id", (draft_id,)).fetchone()
        if not row:
            raise ValueError(f"Draft {draft_id} not found.")
        return _format_draft_row(row)

    row = conn.execute(
        f"{base_sql} GROUP BY d.id ORDER BY CASE d.status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END, d.id ASC LIMIT 1"
    ).fetchone()
    if row:
        return _format_draft_row(row)

    # Fallback: auto-create Draft #1 if table is somehow empty
    return create_draft(conn, {"name": "NFBC DC #1"})


def create_draft(conn: sqlite3.Connection, payload: Dict[str, Any]) -> Dict[str, Any]:
    cfg = get_league_settings(conn)
    cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_drafts").fetchone()
    existing_count = int(cnt_row["cnt"]) if cnt_row else 0

    raw_name = str(payload.get("name") or "").strip()
    name = raw_name if raw_name else f"NFBC DC #{existing_count + 1}"
    num_teams = max(
        4,
        min(30, int(payload.get("num_teams") if payload.get("num_teams") is not None else cfg["num_teams"])),
    )
    draft_type_raw = str(payload.get("draft_type") or cfg.get("draft_type") or "snake").lower().strip()
    draft_type = "auction" if draft_type_raw == "auction" else "snake"
    draft_rounds = max(
        10,
        min(60, int(payload.get("draft_rounds") if payload.get("draft_rounds") is not None else cfg.get("draft_rounds", 50))),
    )
    draft_slot = max(
        1,
        min(num_teams, int(payload.get("draft_slot") if payload.get("draft_slot") is not None else cfg.get("draft_slot", 8))),
    )
    max_picks = num_teams * draft_rounds
    current_pick = max(
        1,
        min(max_picks, int(payload.get("current_pick") if payload.get("current_pick") is not None else 1)),
    )
    status_raw = str(payload.get("status") or "active").lower().strip()
    status = status_raw if status_raw in ("active", "completed", "archived") else "active"
    entry_fee = float(payload["entry_fee"]) if payload.get("entry_fee") is not None else None
    notes = str(payload.get("notes") or "")
    now_iso = datetime.now(timezone.utc).isoformat()

    cur = conn.execute(
        """
        INSERT INTO baseball_drafts (
            name, num_teams, draft_type, draft_rounds, draft_slot, current_pick,
            status, entry_fee, notes, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            num_teams,
            draft_type,
            draft_rounds,
            draft_slot,
            current_pick,
            status,
            entry_fee,
            notes,
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    return resolve_draft(conn, int(cur.lastrowid))


def update_draft(conn: sqlite3.Connection, draft_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    current = resolve_draft(conn, draft_id)
    name_raw = payload.get("name")
    name = str(name_raw).strip() if name_raw is not None and str(name_raw).strip() else current["name"]
    num_teams = max(
        4,
        min(30, int(payload.get("num_teams") if payload.get("num_teams") is not None else current["num_teams"])),
    )
    draft_type_raw = str(payload.get("draft_type") or current["draft_type"] or "snake").lower().strip()
    draft_type = "auction" if draft_type_raw == "auction" else "snake"
    draft_rounds = max(
        10,
        min(60, int(payload.get("draft_rounds") if payload.get("draft_rounds") is not None else current["draft_rounds"])),
    )
    draft_slot = max(
        1,
        min(num_teams, int(payload.get("draft_slot") if payload.get("draft_slot") is not None else current["draft_slot"])),
    )
    max_picks = num_teams * draft_rounds
    current_pick = max(
        1,
        min(max_picks, int(payload.get("current_pick") if payload.get("current_pick") is not None else current["current_pick"])),
    )
    status_raw = str(payload.get("status") or current["status"] or "active").lower().strip()
    if status_raw not in ("active", "completed", "archived"):
        status_raw = current["status"]
    entry_fee = payload["entry_fee"] if "entry_fee" in payload else current.get("entry_fee")
    if entry_fee is not None:
        entry_fee = float(entry_fee)
    notes = str(payload["notes"]) if payload.get("notes") is not None else current["notes"]
    now_iso = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        UPDATE baseball_drafts
        SET name = ?, num_teams = ?, draft_type = ?, draft_rounds = ?, draft_slot = ?,
            current_pick = ?, status = ?, entry_fee = ?, notes = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            name,
            num_teams,
            draft_type,
            draft_rounds,
            draft_slot,
            current_pick,
            status_raw,
            entry_fee,
            notes,
            now_iso,
            draft_id,
        ),
    )
    conn.commit()
    return resolve_draft(conn, draft_id)


def delete_draft(conn: sqlite3.Connection, draft_id: int) -> None:
    row = conn.execute("SELECT id FROM baseball_drafts WHERE id = ?", (draft_id,)).fetchone()
    if not row:
        raise LookupError(f"Draft {draft_id} not found.")
    total_row = conn.execute("SELECT COUNT(*) AS cnt FROM baseball_drafts").fetchone()
    if int(total_row["cnt"]) <= 1:
        raise ValueError("Cannot delete the last remaining draft.")
    conn.execute("DELETE FROM baseball_draft_picks WHERE draft_id = ?", (draft_id,))
    conn.execute("DELETE FROM baseball_drafts WHERE id = ?", (draft_id,))
    conn.commit()
