from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
from urllib.parse import urlparse
import uuid
from typing import Any, Dict, List, Optional, Tuple

from ...core.database import get_connection
from .models import (
    SidequestBaseCamp,
    SidequestCoordCalibration,
    SidequestCraftCalcResponse,
    SidequestCraftStep,
    SidequestGameSummary,
    SidequestIngredient,
    SidequestJournalItem,
    SidequestNearestNode,
    SidequestPinItem,
    SidequestQuestItem,
    SidequestQuestStep,
    SidequestRawNeed,
    SidequestRecipeItem,
    SidequestResourceFinderGroup,
    SidequestResourceFinderResponse,
    SidequestSearchHit,
    SidequestShoppingBomRaw,
    SidequestShoppingBomResponse,
    SidequestShoppingItem,
    SidequestStageItem,
    SidequestSubMap,
    SidequestTechItem,
    SidequestWorkspaceResponse,
)
from .seed_bellwright import BELLWRIGHT_SEED

SIDEQUEST_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "sidequest.db"

_SQ_SCHEMA_LOCK = threading.Lock()
_SQ_INITIALIZED_PATHS: set[str] = set()

_DEFAULT_STAGES = [
    {
        "step": 1,
        "title": "Just Starting",
        "summary": "Explore starting zone, gather basic wood/fiber, and mark key NPCs & camps.",
        "focus_categories": ["Village", "Point of Interest", "Trader"],
    },
    {
        "step": 2,
        "title": "Gathering & Crafting",
        "summary": "Locate primary ore, herbs, and farming spots near your base.",
        "focus_categories": ["Copper Ore", "Herb", "Point of Interest"],
    },
    {
        "step": 3,
        "title": "Mid-Game Scaling",
        "summary": "Expand into mid-tier metals, specialized stations, and advanced tech unlocks.",
        "focus_categories": ["Iron Ore", "Bandit Camp"],
    },
    {
        "step": 4,
        "title": "Endgame & Bosses",
        "summary": "Complete final fortifications, high-tier gear, and major boss or stronghold objectives.",
        "focus_categories": ["Bandit Camp", "Boss"],
    },
]


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return s or f"game-{uuid.uuid4().hex[:6]}"


def _validate_map_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean:
        return ""
    low = clean.lower()
    if low.startswith(("https://", "http://", "data:image/", "/api/sidequest/maps/")):
        return clean
    raise ValueError(
        "Custom map image URL must start with https://, http://, /api/sidequest/maps/, or be an uploaded PNG/JPG/WebP image."
    )


def _normalize_embed_url(raw: str) -> str:
    clean = (raw or "").strip()
    if not clean:
        return ""
    if "<iframe" in clean.lower():
        m = re.search(r"""src\s*=\s*["']([^"']+)["']""", clean, flags=re.IGNORECASE)
        if m:
            clean = m.group(1).strip()
        else:
            raise ValueError("Could not find a src='...' URL inside the iframe snippet.")
    parsed = urlparse(clean)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Live map embed URL must be an https:// or http:// URL.")
    host = parsed.netloc.lower()
    if "mapgenie.io" in host and "/maps/" in parsed.path.lower() and "embed=" not in parsed.query.lower():
        sep = "&" if parsed.query else "?"
        clean = f"{clean}{sep}embed=light"
    return clean


def _looks_like_image_url(url: str) -> bool:
    clean = (url or "").strip()
    if not clean:
        return True
    low = clean.lower()
    if low.startswith(("data:image/", "/api/sidequest/maps/")):
        return True
    path = urlparse(clean).path.lower()
    return path.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif"))


def compute_two_point_calibration(cal: SidequestCoordCalibration) -> SidequestCoordCalibration:
    """Compute affine scale/offset constants from two calibrated world-to-map landmark pairs."""
    if not cal.enabled or cal.mode != "two_point":
        return cal
    sx1, sy1 = (cal.p1_world_y, cal.p1_world_x) if cal.swap_xy else (cal.p1_world_x, cal.p1_world_y)
    sx2, sy2 = (cal.p2_world_y, cal.p2_world_x) if cal.swap_xy else (cal.p2_world_x, cal.p2_world_y)
    dx = sx2 - sx1
    dy = sy2 - sy1
    if abs(dx) <= 1e-6 or abs(dy) <= 1e-6:
        raise ValueError("Calibration landmarks must have distinct X and Y world coordinates.")
    scale_x = (cal.p2_map_x - cal.p1_map_x) / dx
    offset_x = cal.p1_map_x - scale_x * sx1
    scale_y = (cal.p2_map_y - cal.p1_map_y) / dy
    offset_y = cal.p1_map_y - scale_y * sy1
    return cal.model_copy(
        update={
            "scale_x": scale_x,
            "offset_x": offset_x,
            "scale_y": scale_y,
            "offset_y": offset_y,
        }
    )


def _compass_direction(dx: float, dy: float) -> str:
    """Return 8-point compass direction from base to target on a top-down Y-down map."""
    if abs(dx) < 1e-6 and abs(dy) < 1e-6:
        return "HERE"
    # Map Y grows downward, so north is -dy
    deg = (math.degrees(math.atan2(dx, -dy)) + 360.0) % 360.0
    dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return dirs[int((deg + 22.5) // 45) % 8]


def get_sidequest_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or SIDEQUEST_DB_PATH
    resolved = str(Path(target).resolve())
    if resolved not in _SQ_INITIALIZED_PATHS:
        init_sidequest_db(target)
    return get_connection(target)


def init_sidequest_db(db_path: Optional[Path] = None) -> None:
    target = db_path or SIDEQUEST_DB_PATH
    resolved = str(Path(target).resolve())
    with _SQ_SCHEMA_LOCK:
        conn = get_connection(target)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sq_games (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    world_name TEXT NOT NULL DEFAULT 'Overworld',
                    genre TEXT NOT NULL DEFAULT 'Survival RPG',
                    accent TEXT NOT NULL DEFAULT 'amber',
                    map_mode TEXT NOT NULL DEFAULT 'grid',
                    map_image_url TEXT NOT NULL DEFAULT '',
                    map_embed_url TEXT NOT NULL DEFAULT '',
                    regions_json TEXT NOT NULL DEFAULT '[]',
                    stages_json TEXT NOT NULL DEFAULT '[]',
                    coord_calibration_json TEXT NOT NULL DEFAULT '{}',
                    base_x REAL NOT NULL DEFAULT 500.0,
                    base_y REAL NOT NULL DEFAULT 500.0,
                    base_label TEXT NOT NULL DEFAULT 'Main Base',
                    active_stage INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sq_pins (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    group_name TEXT NOT NULL DEFAULT 'Settlements & POIs',
                    category TEXT NOT NULL DEFAULT 'Point of Interest',
                    region TEXT NOT NULL DEFAULT '',
                    x REAL NOT NULL,
                    y REAL NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    difficulty TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    found INTEGER NOT NULL DEFAULT 0,
                    is_custom INTEGER NOT NULL DEFAULT 0,
                    color TEXT NOT NULL DEFAULT '',
                    source_key TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_recipes (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Materials',
                    station TEXT NOT NULL DEFAULT 'Workbench',
                    skill_req TEXT NOT NULL DEFAULT '',
                    output_qty REAL NOT NULL DEFAULT 1.0,
                    craft_time_sec INTEGER NOT NULL DEFAULT 10,
                    ingredients_json TEXT NOT NULL DEFAULT '[]',
                    gather_sources_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    source_key TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_tech_nodes (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    tier TEXT NOT NULL DEFAULT 'Age 1',
                    category TEXT NOT NULL DEFAULT 'Buildings',
                    prereq TEXT NOT NULL DEFAULT '',
                    materials_required INTEGER NOT NULL DEFAULT 1,
                    material_summary TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    unlocked INTEGER NOT NULL DEFAULT 0,
                    source_key TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_quests (
                    id TEXT PRIMARY KEY,
                    game_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    quest_type TEXT NOT NULL DEFAULT 'side',
                    act_or_group TEXT NOT NULL DEFAULT 'Side Quest',
                    region TEXT NOT NULL DEFAULT '',
                    giver TEXT NOT NULL DEFAULT '',
                    prereq TEXT NOT NULL DEFAULT '',
                    rewards TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'not_started',
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    source_key TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_journal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_shopping_list (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id TEXT NOT NULL,
                    recipe_id TEXT NOT NULL DEFAULT '',
                    item_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL DEFAULT 1,
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_game_data (
                    game_id TEXT NOT NULL,
                    data_key TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (game_id, data_key),
                    FOREIGN KEY (game_id) REFERENCES sq_games(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS sq_steam_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sq_library_games (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    steam_appid INTEGER UNIQUE,
                    title TEXT NOT NULL,
                    title_norm TEXT NOT NULL,
                    platform TEXT NOT NULL DEFAULT 'steam',
                    playtime_forever_min INTEGER NOT NULL DEFAULT 0,
                    playtime_2weeks_min INTEGER NOT NULL DEFAULT 0,
                    last_played_at TEXT NOT NULL DEFAULT '',
                    installed INTEGER NOT NULL DEFAULT 0,
                    install_path TEXT NOT NULL DEFAULT '',
                    engine TEXT NOT NULL DEFAULT '',
                    ue_pak_count INTEGER NOT NULL DEFAULT 0,
                    header_image_url TEXT NOT NULL DEFAULT '',
                    cover_image_url TEXT NOT NULL DEFAULT '',
                    genres_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    collections_json TEXT NOT NULL DEFAULT '[]',
                    release_date TEXT NOT NULL DEFAULT '',
                    review_summary TEXT NOT NULL DEFAULT '',
                    review_pct INTEGER,
                    status TEXT NOT NULL DEFAULT 'backlog',
                    priority INTEGER NOT NULL DEFAULT 0,
                    user_rating INTEGER,
                    notes TEXT NOT NULL DEFAULT '',
                    hidden INTEGER NOT NULL DEFAULT 0,
                    companion_game_id TEXT NOT NULL DEFAULT '',
                    enriched_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sq_wishlist_items (
                    steam_appid INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    title_norm TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 0,
                    date_added TEXT NOT NULL DEFAULT '',
                    release_date TEXT NOT NULL DEFAULT '',
                    is_coming_soon INTEGER NOT NULL DEFAULT 0,
                    price_formatted TEXT NOT NULL DEFAULT '',
                    discount_pct INTEGER NOT NULL DEFAULT 0,
                    review_summary TEXT NOT NULL DEFAULT '',
                    review_pct INTEGER,
                    genres_json TEXT NOT NULL DEFAULT '[]',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    header_image_url TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sq_game_intel_cache (
                    steam_appid INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    fetched_at TEXT NOT NULL,
                    PRIMARY KEY (steam_appid, kind)
                );
                CREATE TABLE IF NOT EXISTS sq_video_channels (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    handle TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'Reviews',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sq_video_watch_later (
                    video_key TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    channel_name TEXT NOT NULL DEFAULT '',
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    watch_url TEXT NOT NULL DEFAULT '',
                    embed_kind TEXT NOT NULL DEFAULT '',
                    embed_target TEXT NOT NULL DEFAULT '',
                    fallback_mp4_url TEXT NOT NULL DEFAULT '',
                    published_at TEXT NOT NULL DEFAULT '',
                    matched_game_title TEXT NOT NULL DEFAULT '',
                    matched_library_id INTEGER,
                    matched_steam_appid INTEGER,
                    matched_companion_game_id TEXT NOT NULL DEFAULT '',
                    matched_status TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sq_pins_game ON sq_pins(game_id, group_name, category);
                CREATE INDEX IF NOT EXISTS idx_sq_recipes_game ON sq_recipes(game_id, name);
                CREATE INDEX IF NOT EXISTS idx_sq_tech_game ON sq_tech_nodes(game_id, tier, category);
                CREATE INDEX IF NOT EXISTS idx_sq_quests_game ON sq_quests(game_id, sort_order);
                CREATE INDEX IF NOT EXISTS idx_sq_journal_game ON sq_journal(game_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_sq_library_norm ON sq_library_games(title_norm);
                CREATE INDEX IF NOT EXISTS idx_sq_library_status ON sq_library_games(status, installed);
                """
            )
            # Additive schema migrations for existing sidequest.db files
            gcols = {r["name"] for r in conn.execute("PRAGMA table_info(sq_games)").fetchall()}
            if "map_embed_url" not in gcols:
                conn.execute("ALTER TABLE sq_games ADD COLUMN map_embed_url TEXT NOT NULL DEFAULT ''")
            if "coord_calibration_json" not in gcols:
                conn.execute("ALTER TABLE sq_games ADD COLUMN coord_calibration_json TEXT NOT NULL DEFAULT '{}'")
            if "bases_json" not in gcols:
                conn.execute("ALTER TABLE sq_games ADD COLUMN bases_json TEXT NOT NULL DEFAULT '[]'")
            if "sub_maps_json" not in gcols:
                conn.execute("ALTER TABLE sq_games ADD COLUMN sub_maps_json TEXT NOT NULL DEFAULT '[]'")
            for tbl in ("sq_pins", "sq_recipes", "sq_tech_nodes", "sq_quests"):
                tcols = {r["name"] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if tbl == "sq_pins" and "color" not in tcols:
                    conn.execute("ALTER TABLE sq_pins ADD COLUMN color TEXT NOT NULL DEFAULT ''")
                if tbl == "sq_pins" and "map_layer" not in tcols:
                    conn.execute("ALTER TABLE sq_pins ADD COLUMN map_layer TEXT NOT NULL DEFAULT 'main'")
                if tbl in ("sq_pins", "sq_recipes", "sq_tech_nodes") and "icon_url" not in tcols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN icon_url TEXT NOT NULL DEFAULT ''")
                if tbl == "sq_recipes" and "stats_json" not in tcols:
                    conn.execute("ALTER TABLE sq_recipes ADD COLUMN stats_json TEXT NOT NULL DEFAULT '{}'")
                if tbl == "sq_quests":
                    for qcol, qdef in (
                        ("video_url", "TEXT NOT NULL DEFAULT ''"),
                        ("video_id", "TEXT NOT NULL DEFAULT ''"),
                        ("video_title", "TEXT NOT NULL DEFAULT ''"),
                    ):
                        if qcol not in tcols:
                            conn.execute(f"ALTER TABLE sq_quests ADD COLUMN {qcol} {qdef}")
                if "source_key" not in tcols:
                    conn.execute(f"ALTER TABLE {tbl} ADD COLUMN source_key TEXT NOT NULL DEFAULT ''")
            # Additive schema migrations for sq_library_games
            lcols = {r["name"] for r in conn.execute("PRAGMA table_info(sq_library_games)").fetchall()}
            lib_migrations = [
                ("disk_size_bytes", "INTEGER NOT NULL DEFAULT 0"),
                ("short_description", "TEXT NOT NULL DEFAULT ''"),
                ("developers_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("game_modes_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("steam_deck_compat", "TEXT NOT NULL DEFAULT ''"),
                ("achievements_unlocked", "INTEGER"),
                ("achievements_total", "INTEGER"),
                ("achievements_pct", "REAL"),
                ("igdb_id", "INTEGER"),
                ("critic_score", "INTEGER"),
                ("franchise", "TEXT NOT NULL DEFAULT ''"),
                ("ttb_hastily_hr", "REAL"),
                ("ttb_normally_hr", "REAL"),
                ("ttb_completely_hr", "REAL"),
                ("igdb_enriched_at", "TEXT NOT NULL DEFAULT ''"),
                ("hero_image_url", "TEXT NOT NULL DEFAULT ''"),
                ("mapgenie_url", "TEXT NOT NULL DEFAULT ''"),
                ("igdb_keywords_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("igdb_themes_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("igdb_perspectives_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("igdb_similar_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("mechanics_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("taste_stance", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in lib_migrations:
                if col_name not in lcols:
                    conn.execute(f"ALTER TABLE sq_library_games ADD COLUMN {col_name} {col_def}")
            # Auto-repair legacy bare Steam CDN URLs (missing /store_item_assets/) & backfill hero URLs
            for col in ("header_image_url", "cover_image_url", "hero_image_url"):
                conn.execute(
                    f"""
                    UPDATE sq_library_games
                    SET {col} = REPLACE({col}, 'https://shared.fastly.steamstatic.com/steam/apps/', 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/')
                    WHERE {col} LIKE 'https://shared.fastly.steamstatic.com/steam/apps/%'
                    """
                )
            conn.execute(
                """
                UPDATE sq_library_games
                SET hero_image_url = 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/' || steam_appid || '/library_hero.jpg'
                WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND hero_image_url = ''
                """
            )
            conn.execute(
                """
                UPDATE sq_wishlist_items
                SET header_image_url = REPLACE(header_image_url, 'https://shared.fastly.steamstatic.com/steam/apps/', 'https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/')
                WHERE header_image_url LIKE 'https://shared.fastly.steamstatic.com/steam/apps/%'
                """
            )
            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_sq_pins_source ON sq_pins(game_id, source_key);
                CREATE INDEX IF NOT EXISTS idx_sq_recipes_source ON sq_recipes(game_id, source_key);
                CREATE INDEX IF NOT EXISTS idx_sq_tech_source ON sq_tech_nodes(game_id, source_key);
                CREATE INDEX IF NOT EXISTS idx_sq_quests_source ON sq_quests(game_id, source_key);
                """
            )

            # Heal any game row where an interactive web map URL was pasted into map_image_url
            for grow in conn.execute("SELECT id, map_mode, map_image_url, map_embed_url FROM sq_games").fetchall():
                img_u = str(grow["map_image_url"] or "").strip()
                if img_u and not _looks_like_image_url(img_u):
                    try:
                        norm_embed = _normalize_embed_url(img_u)
                        conn.execute(
                            "UPDATE sq_games SET map_embed_url = ?, map_image_url = '', map_mode = 'embed_url' WHERE id = ?",
                            (norm_embed, grow["id"]),
                        )
                    except ValueError:
                        pass
                elif grow["id"] == "bellwright" and "pindrop.gg" in str(grow["map_embed_url"] or "").lower():
                    conn.execute(
                        "UPDATE sq_games SET map_embed_url = '' WHERE id = 'bellwright'"
                    )

            cnt = conn.execute("SELECT COUNT(*) AS cnt FROM sq_games").fetchone()["cnt"]
            if cnt == 0:
                _seed_game_pack(conn, BELLWRIGHT_SEED, commit=False)
            from .video_zone import seed_starter_video_channels

            seed_starter_video_channels(conn)
            conn.commit()
            _SQ_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()


def _seed_game_pack(conn: sqlite3.Connection, pack: Dict[str, Any], commit: bool = True) -> str:
    now_iso = datetime.now(timezone.utc).isoformat()
    base_id = _slugify(str(pack.get("id") or pack.get("name") or "game"))
    game_id = base_id
    suffix = 2
    while conn.execute("SELECT 1 FROM sq_games WHERE id = ?", (game_id,)).fetchone():
        game_id = f"{base_id}-{suffix}"
        suffix += 1

    regions = [str(r).strip() for r in (pack.get("regions") or []) if str(r).strip()]
    raw_stages = pack.get("stages") or _DEFAULT_STAGES
    stages = []
    for i, st in enumerate(raw_stages[:6], start=1):
        if isinstance(st, dict):
            stages.append(
                {
                    "step": int(st.get("step") or i),
                    "title": str(st.get("title") or f"Stage {i}"),
                    "summary": str(st.get("summary") or ""),
                    "focus_categories": [str(c) for c in (st.get("focus_categories") or []) if str(c).strip()],
                }
            )

    conn.execute(
        """
        INSERT INTO sq_games (
            id, name, world_name, genre, accent, map_mode, map_image_url, map_embed_url,
            regions_json, stages_json, base_x, base_y, base_label, active_stage,
            created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            game_id,
            str(pack.get("name") or "New Game")[:100],
            str(pack.get("world_name") or "Overworld")[:100],
            str(pack.get("genre") or "Survival RPG")[:80],
            str(pack.get("accent") or "amber")[:24],
            str(pack.get("map_mode") or "grid")[:32],
            str(pack.get("map_image_url") or ""),
            str(pack.get("map_embed_url") or ""),
            json.dumps(regions),
            json.dumps(stages),
            float(pack.get("base_x") if pack.get("base_x") is not None else 500.0),
            float(pack.get("base_y") if pack.get("base_y") is not None else 500.0),
            str(pack.get("base_label") or "Main Base")[:80],
            int(pack.get("active_stage") or 1),
            now_iso,
            now_iso,
        ),
    )

    for idx, p in enumerate(pack.get("pins") or []):
        pid = str(p.get("id") or f"{game_id}-pin-{idx + 1}-{uuid.uuid4().hex[:5]}")
        conn.execute(
            """
            INSERT INTO sq_pins (
                id, game_id, title, group_name, category, region, x, y,
                description, difficulty, notes, found, is_custom, color, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pid,
                game_id,
                str(p.get("title") or "Marker")[:120],
                str(p.get("group_name") or "Settlements & POIs")[:80],
                str(p.get("category") or "Point of Interest")[:80],
                str(p.get("region") or "")[:80],
                max(0.0, min(1000.0, float(p.get("x") if p.get("x") is not None else 500.0))),
                max(0.0, min(1000.0, float(p.get("y") if p.get("y") is not None else 500.0))),
                str(p.get("description") or "")[:500],
                str(p.get("difficulty") or "")[:40],
                str(p.get("notes") or "")[:500],
                1 if p.get("found") else 0,
                1 if p.get("is_custom") else 0,
                str(p.get("color") or "")[:24],
                now_iso,
            ),
        )

    for idx, rec in enumerate(pack.get("recipes") or []):
        rid = str(rec.get("id") or f"{game_id}-rec-{idx + 1}-{uuid.uuid4().hex[:5]}")
        ings = rec.get("ingredients") or []
        clean_ings = [
            {"item_name": str(it.get("item_name") or "").strip(), "qty": float(it.get("qty") or 1.0)}
            for it in ings
            if isinstance(it, dict) and str(it.get("item_name") or "").strip()
        ]
        sources = [str(s).strip() for s in (rec.get("gather_sources") or []) if str(s).strip()]
        conn.execute(
            """
            INSERT INTO sq_recipes (
                id, game_id, name, category, station, skill_req,
                output_qty, craft_time_sec, ingredients_json, gather_sources_json, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rid,
                game_id,
                str(rec.get("name") or "Item")[:120],
                str(rec.get("category") or "Materials")[:80],
                str(rec.get("station") or "Workbench")[:80],
                str(rec.get("skill_req") or "")[:80],
                max(0.1, float(rec.get("output_qty") or 1.0)),
                max(0, int(rec.get("craft_time_sec") or 10)),
                json.dumps(clean_ings),
                json.dumps(sources),
                str(rec.get("notes") or "")[:400],
            ),
        )

    for idx, tn in enumerate(pack.get("tech_nodes") or []):
        tid = str(tn.get("id") or f"{game_id}-tech-{idx + 1}-{uuid.uuid4().hex[:5]}")
        conn.execute(
            """
            INSERT INTO sq_tech_nodes (
                id, game_id, name, tier, category, prereq,
                materials_required, material_summary, description, unlocked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tid,
                game_id,
                str(tn.get("name") or "Tech Node")[:120],
                str(tn.get("tier") or "Age 1")[:40],
                str(tn.get("category") or "Buildings")[:60],
                str(tn.get("prereq") or "")[:120],
                1 if tn.get("materials_required", True) else 0,
                str(tn.get("material_summary") or "")[:200],
                str(tn.get("description") or "")[:400],
                1 if tn.get("unlocked") else 0,
            ),
        )

    for idx, q in enumerate(pack.get("quests") or []):
        qid = str(q.get("id") or f"{game_id}-q-{idx + 1}-{uuid.uuid4().hex[:5]}")
        raw_steps = q.get("steps") or []
        steps_list = []
        for st in raw_steps:
            if isinstance(st, dict) and str(st.get("text") or "").strip():
                steps_list.append({"text": str(st["text"]).strip(), "done": bool(st.get("done"))})
            elif isinstance(st, str) and st.strip():
                steps_list.append({"text": st.strip(), "done": False})
        conn.execute(
            """
            INSERT INTO sq_quests (
                id, game_id, title, quest_type, act_or_group, region,
                giver, prereq, rewards, status, steps_json, notes, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                qid,
                game_id,
                str(q.get("title") or "Quest")[:140],
                str(q.get("quest_type") or "side")[:32],
                str(q.get("act_or_group") or "Side Quest")[:80],
                str(q.get("region") or "")[:80],
                str(q.get("giver") or "")[:80],
                str(q.get("prereq") or "")[:140],
                str(q.get("rewards") or "")[:200],
                str(q.get("status") or "not_started")[:32],
                json.dumps(steps_list),
                str(q.get("notes") or "")[:500],
                int(q.get("sort_order") or idx + 1),
            ),
        )

    for j in pack.get("journal") or []:
        conn.execute(
            """
            INSERT INTO sq_journal (game_id, title, body, tags_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                game_id,
                str(j.get("title") or "Session Note")[:140],
                str(j.get("body") or "")[:4000],
                json.dumps([str(t) for t in (j.get("tags") or []) if str(t).strip()]),
                now_iso,
            ),
        )

    if commit:
        conn.commit()
    return game_id


def _touch_game(conn: sqlite3.Connection, game_id: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute("UPDATE sq_games SET updated_at = ? WHERE id = ?", (now_iso, game_id))


def _row_to_game_summary(conn: sqlite3.Connection, r: sqlite3.Row) -> SidequestGameSummary:
    gid = str(r["id"])
    pin_row = conn.execute(
        "SELECT COUNT(*) AS tot, COALESCE(SUM(found), 0) AS fnd FROM sq_pins WHERE game_id = ?",
        (gid,),
    ).fetchone()
    rec_cnt = conn.execute("SELECT COUNT(*) AS c FROM sq_recipes WHERE game_id = ?", (gid,)).fetchone()["c"]
    tech_row = conn.execute(
        "SELECT COUNT(*) AS tot, COALESCE(SUM(unlocked), 0) AS unl FROM sq_tech_nodes WHERE game_id = ?",
        (gid,),
    ).fetchone()
    q_row = conn.execute(
        "SELECT COUNT(*) AS tot, COALESCE(SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END), 0) AS dn FROM sq_quests WHERE game_id = ?",
        (gid,),
    ).fetchone()

    try:
        regions = json.loads(r["regions_json"] or "[]")
    except Exception:
        regions = []
    try:
        stages_raw = json.loads(r["stages_json"] or "[]")
        stages = [SidequestStageItem(**s) for s in stages_raw if isinstance(s, dict)]
    except Exception:
        stages = [SidequestStageItem(**s) for s in _DEFAULT_STAGES]

    try:
        raw_cal = json.loads((r["coord_calibration_json"] if "coord_calibration_json" in r.keys() else "{}") or "{}")
        coord_cal = SidequestCoordCalibration(**raw_cal) if isinstance(raw_cal, dict) and raw_cal else None
    except Exception:
        coord_cal = None

    default_base = SidequestBaseCamp(
        id="primary",
        label=str(r["base_label"] or "Main Base"),
        x=float(r["base_x"]),
        y=float(r["base_y"]),
        map_layer="main",
        is_primary=True,
        color="amber",
    )
    bases: List[SidequestBaseCamp] = []
    try:
        raw_bases = json.loads((r["bases_json"] if "bases_json" in r.keys() else "[]") or "[]")
        if isinstance(raw_bases, list):
            for b in raw_bases:
                if isinstance(b, dict) and b.get("id"):
                    bases.append(SidequestBaseCamp(**b))
    except Exception:
        bases = []
    if not bases:
        bases = [default_base]

    sub_maps: List[SidequestSubMap] = []
    try:
        raw_subs = json.loads((r["sub_maps_json"] if "sub_maps_json" in r.keys() else "[]") or "[]")
        if isinstance(raw_subs, list):
            for sm in raw_subs:
                if isinstance(sm, dict) and sm.get("id") and sm.get("name"):
                    sub_maps.append(SidequestSubMap(**sm))
    except Exception:
        sub_maps = []

    has_compendium = False
    has_creatures = False
    has_lab_research = False
    stored_caps: Dict[str, bool] = {}
    saved_inv_cnt = 0
    last_sync = None
    try:
        gd_rows = conn.execute(
            "SELECT data_key, payload_json FROM sq_game_data WHERE game_id = ? AND data_key IN ('compendium', 'capabilities', 'saved_inventory', 'last_save_sync', 'save_sync_meta')",
            (gid,),
        ).fetchall()
        for gdr in gd_rows:
            dk = str(gdr["data_key"])
            if dk == "compendium":
                raw_comp = gdr["payload_json"] or "{}"
                has_compendium = bool(len(str(raw_comp)) > 10)
                try:
                    comp_d = json.loads(raw_comp)
                    if isinstance(comp_d, dict):
                        has_creatures = bool(comp_d.get("pals"))
                        has_lab_research = bool(comp_d.get("lab_research"))
                except Exception:
                    pass
            elif dk == "capabilities":
                try:
                    caps_d = json.loads(gdr["payload_json"] or "{}")
                    if isinstance(caps_d, dict):
                        for k, v in caps_d.items():
                            stored_caps[str(k)] = bool(v)
                except Exception:
                    pass
            elif dk == "saved_inventory":
                inv_d = json.loads(gdr["payload_json"] or "{}")
                if isinstance(inv_d, dict):
                    by_name = inv_d.get("by_name")
                    saved_inv_cnt = len(by_name) if isinstance(by_name, dict) else len(inv_d)
            elif dk in ("last_save_sync", "save_sync_meta"):
                meta_d = json.loads(gdr["payload_json"] or "{}")
                if isinstance(meta_d, dict) and meta_d:
                    last_sync = meta_d
    except Exception:
        pass

    try:
        from .save_sync import get_save_sync_provider

        provider = get_save_sync_provider(gid)
        save_sync_provider = str(provider["id"]) if provider else ""
    except Exception:
        save_sync_provider = ""

    try:
        from .live_position import get_live_position_provider

        lp = get_live_position_provider(gid)
        live_position_provider = str(lp["id"]) if lp else ""
    except Exception:
        live_position_provider = ""

    capabilities: Dict[str, bool] = {
        "map": True,
        "crafting": True,
        "tech_tree": int(tech_row["tot"] or 0) > 0,
        "quests": True,
        "compendium": True,
        "creatures": has_creatures,
        "breeding": has_creatures,
        "lab_research": has_lab_research,
        "save_sync": bool(save_sync_provider),
        "live_position": True,
    }
    capabilities.update(stored_caps)

    return SidequestGameSummary(
        id=gid,
        name=r["name"],
        world_name=r["world_name"],
        genre=r["genre"],
        accent=r["accent"],
        map_mode=r["map_mode"],
        map_image_url=r["map_image_url"] or "",
        map_embed_url=(r["map_embed_url"] if "map_embed_url" in r.keys() else "") or "",
        regions=[str(x) for x in regions],
        stages=stages,
        coord_calibration=coord_cal,
        bases=bases,
        sub_maps=sub_maps,
        base_x=float(r["base_x"]),
        base_y=float(r["base_y"]),
        base_label=r["base_label"] or "Main Base",
        active_stage=int(r["active_stage"] or 1),
        pin_count=int(pin_row["tot"] or 0),
        found_count=int(pin_row["fnd"] or 0),
        recipe_count=int(rec_cnt or 0),
        tech_total=int(tech_row["tot"] or 0),
        tech_unlocked=int(tech_row["unl"] or 0),
        quest_total=int(q_row["tot"] or 0),
        quest_done=int(q_row["dn"] or 0),
        has_compendium=has_compendium,
        capabilities=capabilities,
        save_sync_provider=save_sync_provider,
        live_position_provider=live_position_provider,
        saved_inventory_count=saved_inv_cnt,
        last_save_sync=last_sync,
        updated_at=r["updated_at"],
    )


def list_games(conn: sqlite3.Connection) -> List[SidequestGameSummary]:
    rows = conn.execute(
        "SELECT * FROM sq_games ORDER BY CASE WHEN id = 'bellwright' THEN 0 ELSE 1 END, updated_at DESC"
    ).fetchall()
    return [_row_to_game_summary(conn, r) for r in rows]


def _resolve_game_id(conn: sqlite3.Connection, game_id: Optional[str] = None) -> str:
    if game_id:
        row = conn.execute("SELECT id FROM sq_games WHERE id = ?", (game_id.strip(),)).fetchone()
        if row:
            return str(row["id"])
        raise ValueError(f"Game '{game_id}' not found.")
    row = conn.execute(
        "SELECT id FROM sq_games ORDER BY CASE WHEN id = 'bellwright' THEN 0 ELSE 1 END, updated_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        return _seed_game_pack(conn, BELLWRIGHT_SEED, commit=True)
    return str(row["id"])


def get_workspace(conn: sqlite3.Connection, game_id: Optional[str] = None) -> SidequestWorkspaceResponse:
    gid = _resolve_game_id(conn, game_id)
    games = list_games(conn)
    game_row = conn.execute("SELECT * FROM sq_games WHERE id = ?", (gid,)).fetchone()
    assert game_row is not None
    game_summary = _row_to_game_summary(conn, game_row)

    pins = [
        SidequestPinItem(
            id=r["id"],
            game_id=r["game_id"],
            title=r["title"],
            group_name=r["group_name"],
            category=r["category"],
            region=r["region"] or "",
            x=float(r["x"]),
            y=float(r["y"]),
            description=r["description"] or "",
            difficulty=r["difficulty"] or "",
            notes=r["notes"] or "",
            found=bool(r["found"]),
            is_custom=bool(r["is_custom"]),
            color=(r["color"] if "color" in r.keys() else "") or "",
            map_layer=(r["map_layer"] if "map_layer" in r.keys() else "main") or "main",
            icon_url=(r["icon_url"] if "icon_url" in r.keys() else "") or "",
            created_at=r["created_at"],
        )
        for r in conn.execute("SELECT * FROM sq_pins WHERE game_id = ? ORDER BY group_name, category, title", (gid,)).fetchall()
    ]

    recipes = []
    for r in conn.execute("SELECT * FROM sq_recipes WHERE game_id = ? ORDER BY category, name", (gid,)).fetchall():
        ings = [SidequestIngredient(**it) for it in json.loads(r["ingredients_json"] or "[]")]
        srcs = [str(s) for s in json.loads(r["gather_sources_json"] or "[]")]
        try:
            stats_d = json.loads((r["stats_json"] if "stats_json" in r.keys() else "{}") or "{}")
            if not isinstance(stats_d, dict):
                stats_d = {}
        except Exception:
            stats_d = {}
        recipes.append(
            SidequestRecipeItem(
                id=r["id"],
                game_id=r["game_id"],
                name=r["name"],
                category=r["category"],
                station=r["station"],
                skill_req=r["skill_req"] or "",
                output_qty=float(r["output_qty"]),
                craft_time_sec=int(r["craft_time_sec"]),
                ingredients=ings,
                gather_sources=srcs,
                notes=r["notes"] or "",
                icon_url=(r["icon_url"] if "icon_url" in r.keys() else "") or "",
                stats=stats_d,
            )
        )

    tech_nodes = [
        SidequestTechItem(
            id=r["id"],
            game_id=r["game_id"],
            name=r["name"],
            tier=r["tier"],
            category=r["category"],
            prereq=r["prereq"] or "",
            materials_required=bool(r["materials_required"]),
            material_summary=r["material_summary"] or "",
            description=r["description"] or "",
            unlocked=bool(r["unlocked"]),
            icon_url=(r["icon_url"] if "icon_url" in r.keys() else "") or "",
        )
        for r in conn.execute("SELECT * FROM sq_tech_nodes WHERE game_id = ? ORDER BY tier, category, name", (gid,)).fetchall()
    ]

    quests = []
    for r in conn.execute("SELECT * FROM sq_quests WHERE game_id = ? ORDER BY sort_order, title", (gid,)).fetchall():
        steps = [SidequestQuestStep(**st) for st in json.loads(r["steps_json"] or "[]")]
        quests.append(
            SidequestQuestItem(
                id=r["id"],
                game_id=r["game_id"],
                title=r["title"],
                quest_type=r["quest_type"],
                act_or_group=r["act_or_group"],
                region=r["region"] or "",
                giver=r["giver"] or "",
                prereq=r["prereq"] or "",
                rewards=r["rewards"] or "",
                status=r["status"] or "not_started",
                steps=steps,
                notes=r["notes"] or "",
                sort_order=int(r["sort_order"] or 0),
                video_url=(r["video_url"] or "") if "video_url" in r.keys() else "",
                video_id=(r["video_id"] or "") if "video_id" in r.keys() else "",
                video_title=(r["video_title"] or "") if "video_title" in r.keys() else "",
            )
        )

    journal = [
        SidequestJournalItem(
            id=int(r["id"]),
            game_id=r["game_id"],
            title=r["title"],
            body=r["body"],
            tags=json.loads(r["tags_json"] or "[]"),
            created_at=r["created_at"],
        )
        for r in conn.execute("SELECT * FROM sq_journal WHERE game_id = ? ORDER BY id DESC", (gid,)).fetchall()
    ]

    shopping_list = [
        SidequestShoppingItem(
            id=int(r["id"]),
            game_id=r["game_id"],
            recipe_id=r["recipe_id"] or "",
            item_name=r["item_name"],
            quantity=int(r["quantity"] or 1),
            completed=bool(r["completed"]),
            created_at=r["created_at"] or "",
        )
        for r in conn.execute("SELECT * FROM sq_shopping_list WHERE game_id = ? ORDER BY completed ASC, id DESC", (gid,)).fetchall()
    ]

    return SidequestWorkspaceResponse(
        game=game_summary,
        games=games,
        pins=pins,
        recipes=recipes,
        tech_nodes=tech_nodes,
        quests=quests,
        journal=journal,
        shopping_list=shopping_list,
    )


_KNOWN_MAPGENIE_EMBEDS: Dict[str, str] = {
    "crimson-desert": "https://mapgenie.io/crimson-desert/maps/pywel?embed=light",
    "palworld": "https://mapgenie.io/palworld/maps/palpagos-islands?embed=light",
    "enshrouded": "https://mapgenie.io/enshrouded/maps/embervale?embed=light",
    "elden-ring": "https://mapgenie.io/elden-ring/maps/the-lands-between?embed=light",
    "valheim": "https://mapgenie.io/valheim/maps/valheim?embed=light",
    "cyberpunk-2077": "https://mapgenie.io/cyberpunk-2077/maps/night-city?embed=light",
    "baldurs-gate-3": "https://mapgenie.io/baldurs-gate-3/maps/baldurs-gate?embed=light",
}


def create_game(
    conn: sqlite3.Connection,
    name: str,
    world_name: str = "Overworld",
    genre: str = "Open-World Survival",
    accent: str = "amber",
    map_mode: str = "grid",
    map_image_url: str = "",
    map_embed_url: str = "",
    regions: Optional[List[str]] = None,
) -> SidequestGameSummary:
    clean_img = _validate_map_url(map_image_url)
    clean_embed = _normalize_embed_url(map_embed_url)
    if clean_img and not _looks_like_image_url(clean_img) and not clean_embed:
        clean_embed = _normalize_embed_url(clean_img)
        clean_img = ""
    if not clean_embed:
        clean_embed = _KNOWN_MAPGENIE_EMBEDS.get(_slugify(name), "")
    eff_mode = (
        "embed_url"
        if (clean_embed and (map_mode == "embed_url" or not clean_img))
        else ("custom_image" if clean_img else (map_mode or "grid"))
    )
    gid = _seed_game_pack(
        conn,
        {
            "name": name.strip(),
            "world_name": world_name.strip() or "Overworld",
            "genre": genre.strip() or "Open-World Survival",
            "accent": accent.strip() or "amber",
            "map_mode": eff_mode,
            "map_image_url": clean_img,
            "map_embed_url": clean_embed,
            "regions": regions or ["Central Valley", "Northern Frontier", "Eastern Wilds"],
            "stages": _DEFAULT_STAGES,
            "pins": [],
            "recipes": [],
            "tech_nodes": [],
            "quests": [],
            "journal": [],
        },
        commit=True,
    )
    row = conn.execute("SELECT * FROM sq_games WHERE id = ?", (gid,)).fetchone()
    return _row_to_game_summary(conn, row)


def update_game(conn: sqlite3.Connection, game_id: str, patch: Dict[str, Any]) -> SidequestGameSummary:
    row = conn.execute("SELECT * FROM sq_games WHERE id = ?", (game_id,)).fetchone()
    if not row:
        raise ValueError(f"Game '{game_id}' not found.")

    updates: Dict[str, Any] = {}
    if patch.get("name") is not None and str(patch["name"]).strip():
        updates["name"] = str(patch["name"]).strip()[:100]
    if patch.get("world_name") is not None:
        updates["world_name"] = str(patch["world_name"]).strip()[:100]
    if patch.get("genre") is not None:
        updates["genre"] = str(patch["genre"]).strip()[:80]
    if patch.get("map_embed_url") is not None:
        norm_embed = _normalize_embed_url(str(patch["map_embed_url"]))
        updates["map_embed_url"] = norm_embed
        if norm_embed and patch.get("map_mode") is None:
            updates["map_mode"] = "embed_url"
        elif not norm_embed and row["map_mode"] == "embed_url" and patch.get("map_mode") is None:
            updates["map_mode"] = "bellwright_svg" if game_id == "bellwright" else "grid"
    if patch.get("map_image_url") is not None:
        clean_url = _validate_map_url(str(patch["map_image_url"]))
        if clean_url and not _looks_like_image_url(clean_url):
            updates["map_embed_url"] = _normalize_embed_url(clean_url)
            updates["map_image_url"] = ""
            updates["map_mode"] = "embed_url"
        else:
            updates["map_image_url"] = clean_url
            if clean_url:
                updates["map_mode"] = "custom_image"
            elif row["map_mode"] == "custom_image":
                updates["map_mode"] = "bellwright_svg" if game_id == "bellwright" else "grid"
    if patch.get("map_mode") is not None and "map_mode" not in updates:
        mode = str(patch["map_mode"]).strip()
        if mode in ("bellwright_svg", "custom_image", "grid", "embed_url"):
            updates["map_mode"] = mode
    if patch.get("base_x") is not None:
        updates["base_x"] = max(0.0, min(1000.0, float(patch["base_x"])))
    if patch.get("base_y") is not None:
        updates["base_y"] = max(0.0, min(1000.0, float(patch["base_y"])))
    if patch.get("base_label") is not None:
        updates["base_label"] = str(patch["base_label"]).strip()[:80] or "Main Base"
    if patch.get("active_stage") is not None:
        updates["active_stage"] = max(1, min(6, int(patch["active_stage"])))
    if patch.get("regions") is not None:
        clean_regs = [str(x).strip()[:80] for x in patch["regions"] if str(x).strip()]
        updates["regions_json"] = json.dumps(clean_regs[:40])
    if patch.get("coord_calibration") is not None:
        raw_cal = patch["coord_calibration"]
        cal_obj = raw_cal if isinstance(raw_cal, SidequestCoordCalibration) else SidequestCoordCalibration(**raw_cal)
        cal_obj = compute_two_point_calibration(cal_obj)
        updates["coord_calibration_json"] = json.dumps(cal_obj.model_dump())
    if patch.get("bases") is not None:
        norm_bases: List[SidequestBaseCamp] = []
        for raw_b in list(patch["bases"])[:20]:
            b_obj = raw_b if isinstance(raw_b, SidequestBaseCamp) else SidequestBaseCamp(**raw_b)
            norm_bases.append(
                SidequestBaseCamp(
                    id=str(b_obj.id).strip()[:40] or f"base-{len(norm_bases) + 1}",
                    label=str(b_obj.label).strip()[:80] or "Base",
                    x=max(0.0, min(1000.0, float(b_obj.x))),
                    y=max(0.0, min(1000.0, float(b_obj.y))),
                    map_layer=str(b_obj.map_layer or "main").strip()[:40] or "main",
                    is_primary=bool(b_obj.is_primary),
                    color=str(b_obj.color or "amber").strip()[:24] or "amber",
                    notes=str(b_obj.notes or "").strip()[:250],
                )
            )
        if not norm_bases:
            norm_bases = [
                SidequestBaseCamp(
                    id="primary",
                    label=str(row["base_label"] or "Main Base"),
                    x=float(row["base_x"]),
                    y=float(row["base_y"]),
                    is_primary=True,
                )
            ]
        prim = next((b for b in norm_bases if b.is_primary), norm_bases[0])
        for b in norm_bases:
            b.is_primary = b.id == prim.id
        updates["bases_json"] = json.dumps([b.model_dump() for b in norm_bases])
        if "base_x" not in updates:
            updates["base_x"] = prim.x
        if "base_y" not in updates:
            updates["base_y"] = prim.y
        if "base_label" not in updates:
            updates["base_label"] = prim.label
    elif any(k in updates for k in ("base_x", "base_y", "base_label")):
        try:
            cur_raw = json.loads((row["bases_json"] if "bases_json" in row.keys() else "[]") or "[]")
        except Exception:
            cur_raw = []
        cur_bases = [SidequestBaseCamp(**b) for b in cur_raw if isinstance(b, dict) and b.get("id")]
        if not cur_bases:
            cur_bases = [
                SidequestBaseCamp(
                    id="primary",
                    label=str(row["base_label"] or "Main Base"),
                    x=float(row["base_x"]),
                    y=float(row["base_y"]),
                    is_primary=True,
                )
            ]
        prim = next((b for b in cur_bases if b.is_primary), cur_bases[0])
        if "base_x" in updates:
            prim.x = float(updates["base_x"])
        if "base_y" in updates:
            prim.y = float(updates["base_y"])
        if "base_label" in updates:
            prim.label = str(updates["base_label"])
        updates["bases_json"] = json.dumps([b.model_dump() for b in cur_bases])
    if patch.get("sub_maps") is not None:
        norm_subs: List[SidequestSubMap] = []
        for raw_sm in list(patch["sub_maps"])[:12]:
            sm_obj = raw_sm if isinstance(raw_sm, SidequestSubMap) else SidequestSubMap(**raw_sm)
            norm_subs.append(
                SidequestSubMap(
                    id=str(sm_obj.id).strip()[:40] or f"layer-{len(norm_subs) + 1}",
                    name=str(sm_obj.name).strip()[:80] or "Layer",
                    image_url=_validate_map_url(str(sm_obj.image_url or "")),
                    base_x=max(0.0, min(1000.0, float(sm_obj.base_x))),
                    base_y=max(0.0, min(1000.0, float(sm_obj.base_y))),
                )
            )
        updates["sub_maps_json"] = json.dumps([sm.model_dump() for sm in norm_subs])

    if updates:
        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        cols = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(
            f"UPDATE sq_games SET {cols} WHERE id = ?",
            list(updates.values()) + [game_id],
        )
        conn.commit()
    if isinstance(patch.get("capabilities"), dict):
        cur_caps = get_game_data(conn, game_id, "capabilities")
        merged_caps: Dict[str, bool] = (
            {str(k): bool(v) for k, v in cur_caps.items()} if isinstance(cur_caps, dict) else {}
        )
        for k, v in patch["capabilities"].items():
            merged_caps[str(k)] = bool(v)
        set_game_data(conn, game_id, "capabilities", merged_caps, commit=True)

    updated_row = conn.execute("SELECT * FROM sq_games WHERE id = ?", (game_id,)).fetchone()
    return _row_to_game_summary(conn, updated_row)


def delete_game(conn: sqlite3.Connection, game_id: str) -> None:
    cnt = conn.execute("SELECT COUNT(*) AS cnt FROM sq_games").fetchone()["cnt"]
    if cnt <= 1:
        raise ValueError("Cannot delete the only remaining game.")
    cur = conn.execute("DELETE FROM sq_games WHERE id = ?", (game_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError(f"Game '{game_id}' not found.")


def create_pin(conn: sqlite3.Connection, game_id: str, payload: Dict[str, Any]) -> SidequestPinItem:
    _resolve_game_id(conn, game_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    pid = f"{game_id}-pin-{uuid.uuid4().hex[:8]}"
    map_layer = str(payload.get("map_layer") or "main").strip()[:40] or "main"
    conn.execute(
        """
        INSERT INTO sq_pins (
            id, game_id, title, group_name, category, region, x, y,
            description, difficulty, notes, found, is_custom, color, map_layer, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?, ?)
        """,
        (
            pid,
            game_id,
            str(payload["title"]).strip()[:120],
            str(payload.get("group_name") or "Settlements & POIs").strip()[:80],
            str(payload.get("category") or "Point of Interest").strip()[:80],
            str(payload.get("region") or "").strip()[:80],
            max(0.0, min(1000.0, float(payload["x"]))),
            max(0.0, min(1000.0, float(payload["y"]))),
            str(payload.get("description") or "").strip()[:500],
            str(payload.get("difficulty") or "").strip()[:40],
            str(payload.get("notes") or "").strip()[:500],
            str(payload.get("color") or "").strip()[:24],
            map_layer,
            now_iso,
        ),
    )
    _touch_game(conn, game_id)
    conn.commit()
    r = conn.execute("SELECT * FROM sq_pins WHERE id = ?", (pid,)).fetchone()
    return SidequestPinItem(
        id=r["id"],
        game_id=r["game_id"],
        title=r["title"],
        group_name=r["group_name"],
        category=r["category"],
        region=r["region"] or "",
        x=float(r["x"]),
        y=float(r["y"]),
        description=r["description"] or "",
        difficulty=r["difficulty"] or "",
        notes=r["notes"] or "",
        found=bool(r["found"]),
        is_custom=bool(r["is_custom"]),
        color=(r["color"] if "color" in r.keys() else "") or "",
        map_layer=(r["map_layer"] if "map_layer" in r.keys() else "main") or "main",
        created_at=r["created_at"],
    )


def update_pin(conn: sqlite3.Connection, pin_id: str, patch: Dict[str, Any]) -> SidequestPinItem:
    row = conn.execute("SELECT * FROM sq_pins WHERE id = ?", (pin_id,)).fetchone()
    if not row:
        raise ValueError(f"Pin '{pin_id}' not found.")
    updates: Dict[str, Any] = {}
    for field in ("title", "group_name", "category", "region", "description", "difficulty", "notes", "color", "map_layer"):
        if patch.get(field) is not None:
            updates[field] = str(patch[field]).strip()
    if "map_layer" in updates:
        updates["map_layer"] = updates["map_layer"][:40] or "main"
    if patch.get("x") is not None:
        updates["x"] = max(0.0, min(1000.0, float(patch["x"])))
    if patch.get("y") is not None:
        updates["y"] = max(0.0, min(1000.0, float(patch["y"])))
    if patch.get("found") is not None:
        updates["found"] = 1 if patch["found"] else 0

    if updates:
        cols = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE sq_pins SET {cols} WHERE id = ?", list(updates.values()) + [pin_id])
        _touch_game(conn, row["game_id"])
        conn.commit()
    r = conn.execute("SELECT * FROM sq_pins WHERE id = ?", (pin_id,)).fetchone()
    return SidequestPinItem(
        id=r["id"],
        game_id=r["game_id"],
        title=r["title"],
        group_name=r["group_name"],
        category=r["category"],
        region=r["region"] or "",
        x=float(r["x"]),
        y=float(r["y"]),
        description=r["description"] or "",
        difficulty=r["difficulty"] or "",
        notes=r["notes"] or "",
        found=bool(r["found"]),
        is_custom=bool(r["is_custom"]),
        color=(r["color"] if "color" in r.keys() else "") or "",
        map_layer=(r["map_layer"] if "map_layer" in r.keys() else "main") or "main",
        created_at=r["created_at"],
    )


def delete_pin(conn: sqlite3.Connection, pin_id: str) -> None:
    row = conn.execute("SELECT game_id FROM sq_pins WHERE id = ?", (pin_id,)).fetchone()
    if not row:
        raise ValueError(f"Pin '{pin_id}' not found.")
    conn.execute("DELETE FROM sq_pins WHERE id = ?", (pin_id,))
    _touch_game(conn, row["game_id"])
    conn.commit()


def find_nearest_resources(
    conn: sqlite3.Connection,
    game_id: str,
    base_x: float,
    base_y: float,
    categories: List[str],
    radius: float = 250.0,
    include_found: bool = True,
    map_layer: str = "",
) -> SidequestResourceFinderResponse:
    _resolve_game_id(conn, game_id)
    rows = conn.execute("SELECT * FROM sq_pins WHERE game_id = ?", (game_id,)).fetchall()
    clean_layer = (map_layer or "").strip()
    if clean_layer:
        rows = [
            r for r in rows
            if ((r["map_layer"] if "map_layer" in r.keys() else "main") or "main") == clean_layer
        ]
    selected = [c.strip() for c in categories if c.strip()]
    if not selected:
        selected = sorted({str(r["category"]) for r in rows if r["group_name"] in ("Ore & Mining", "Farming & Herbs")})
        if not selected:
            selected = sorted({str(r["category"]) for r in rows})[:4]

    groups: List[SidequestResourceFinderGroup] = []
    for cat in selected:
        cat_rows = [
            r for r in rows
            if str(r["category"]).lower() == cat.lower() and (include_found or not r["found"])
        ]
        scored: List[SidequestNearestNode] = []
        within_cnt = 0
        for r in cat_rows:
            dx = float(r["x"]) - float(base_x)
            dy = float(r["y"]) - float(base_y)
            dist = round(math.hypot(dx, dy), 1)
            in_rad = dist <= float(radius)
            if in_rad:
                within_cnt += 1
            scored.append(
                SidequestNearestNode(
                    pin_id=r["id"],
                    title=r["title"],
                    category=r["category"],
                    region=r["region"] or "",
                    x=float(r["x"]),
                    y=float(r["y"]),
                    distance=dist,
                    direction=_compass_direction(dx, dy),
                    within_radius=in_rad,
                    found=bool(r["found"]),
                )
            )
        scored.sort(key=lambda n: n.distance)
        groups.append(
            SidequestResourceFinderGroup(
                category=cat,
                total_count=len(cat_rows),
                within_radius_count=within_cnt,
                nearest=scored[:5],
            )
        )

    return SidequestResourceFinderResponse(
        base_x=float(base_x),
        base_y=float(base_y),
        radius=float(radius),
        groups=groups,
    )


def create_recipe(conn: sqlite3.Connection, game_id: str, payload: Dict[str, Any]) -> SidequestRecipeItem:
    _resolve_game_id(conn, game_id)
    rid = f"{game_id}-rec-{uuid.uuid4().hex[:8]}"
    ings = [
        {"item_name": str(it["item_name"]).strip(), "qty": float(it["qty"])}
        for it in (payload.get("ingredients") or [])
        if str(it.get("item_name") or "").strip()
    ]
    srcs = [str(s).strip() for s in (payload.get("gather_sources") or []) if str(s).strip()]
    conn.execute(
        """
        INSERT INTO sq_recipes (
            id, game_id, name, category, station, skill_req,
            output_qty, craft_time_sec, ingredients_json, gather_sources_json, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rid,
            game_id,
            str(payload["name"]).strip()[:120],
            str(payload.get("category") or "Materials").strip()[:80],
            str(payload.get("station") or "Workbench").strip()[:80],
            str(payload.get("skill_req") or "").strip()[:80],
            max(0.1, float(payload.get("output_qty") or 1.0)),
            max(0, int(payload.get("craft_time_sec") or 10)),
            json.dumps(ings),
            json.dumps(srcs),
            str(payload.get("notes") or "").strip()[:400],
        ),
    )
    _touch_game(conn, game_id)
    conn.commit()
    return SidequestRecipeItem(
        id=rid,
        game_id=game_id,
        name=str(payload["name"]).strip(),
        category=str(payload.get("category") or "Materials").strip(),
        station=str(payload.get("station") or "Workbench").strip(),
        skill_req=str(payload.get("skill_req") or "").strip(),
        output_qty=max(0.1, float(payload.get("output_qty") or 1.0)),
        craft_time_sec=max(0, int(payload.get("craft_time_sec") or 10)),
        ingredients=[SidequestIngredient(**i) for i in ings],
        gather_sources=srcs,
        notes=str(payload.get("notes") or "").strip(),
    )


_RESOURCE_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "hide": ("boars", "deer", "wolves", "bears", "wild goats"),
    "rawhide": ("boars", "deer", "wolves", "bears", "wild goats"),
    "leather": ("boars", "deer", "wolves", "bears", "wild goats", "alpha boss"),
    "pelt": ("wolves", "boars", "deer", "bears"),
    "fur": ("wolves", "bears", "deer"),
    "flax": ("hemp", "flax plants"),
    "linen": ("hemp", "flax plants"),
    "fiber": ("hemp", "river reeds"),
    "reed": ("river reeds", "reeds"),
    "reeds": ("river reeds", "reeds"),
    "stone": ("granite", "stone", "ore deposit"),
    "rock": ("granite", "stone", "ore deposit"),
    "herb": ("sage", "garlic", "hemp"),
    "meat": ("boars", "deer", "wolves"),
    "copper": ("copper ore", "ore deposit"),
    "tin": ("tin ore",),
    "iron": ("iron ore", "ore deposit"),
    "ore": ("ore deposit", "copper ore", "tin ore", "iron ore"),
    "coal": ("coal deposit", "coal"),
    "sulfur": ("sulfur deposit", "sulfur"),
    "quartz": ("pure quartz deposit", "quartz"),
    "paldium": ("paldium", "dungeon", "ore deposit"),
    "ancient": ("alpha boss", "dungeon", "faction tower"),
    "civilization": ("alpha boss", "dungeon"),
    "oil": ("crude oil", "alpha boss"),
    "fluid": ("alpha boss", "dungeon"),
    "organ": ("alpha boss", "dungeon"),
}


def _match_pin_categories(item_name: str, pin_cats: List[str]) -> List[str]:
    key = (item_name or "").strip().lower()
    if not key:
        return []
    key_stem = re.sub(r"(?:es|s)$", "", key) if len(key) > 3 else key
    matched: List[str] = []
    seen_lower: set[str] = set()
    for pc in sorted(pin_cats):
        pcl = pc.lower()
        pc_stem = re.sub(r"(?:es|s)$", "", pcl) if len(pcl) > 3 else pcl
        if (
            key == pcl
            or key in pcl
            or pcl in key
            or (len(key_stem) >= 3 and (key_stem in pcl or pcl in key_stem or key_stem == pc_stem))
        ):
            if pcl not in seen_lower:
                seen_lower.add(pcl)
                matched.append(pc)
    if not matched:
        for tok in re.split(r"[^a-z0-9]+", key):
            for syn in _RESOURCE_SYNONYMS.get(tok, ()):
                for pc in sorted(pin_cats):
                    pcl = pc.lower()
                    if syn == pcl or syn in pcl or pcl in syn:
                        if pcl not in seen_lower:
                            seen_lower.add(pcl)
                            matched.append(pc)
    return matched


def compute_crafting_plan(
    conn: sqlite3.Connection,
    game_id: str,
    recipe_id: str,
    quantity: int = 1,
    owned_raw: Optional[Dict[str, float]] = None,
    owned_intermediate: Optional[Dict[str, float]] = None,
) -> SidequestCraftCalcResponse:
    _resolve_game_id(conn, game_id)
    rows = conn.execute("SELECT * FROM sq_recipes WHERE game_id = ?", (game_id,)).fetchall()
    by_id: Dict[str, SidequestRecipeItem] = {}
    by_name: Dict[str, SidequestRecipeItem] = {}
    for r in rows:
        try:
            stats_d = json.loads((r["stats_json"] if "stats_json" in r.keys() else "{}") or "{}")
            if not isinstance(stats_d, dict):
                stats_d = {}
        except Exception:
            stats_d = {}
        item = SidequestRecipeItem(
            id=r["id"],
            game_id=r["game_id"],
            name=r["name"],
            category=r["category"],
            station=r["station"],
            skill_req=r["skill_req"] or "",
            output_qty=float(r["output_qty"]),
            craft_time_sec=int(r["craft_time_sec"]),
            ingredients=[SidequestIngredient(**i) for i in json.loads(r["ingredients_json"] or "[]")],
            gather_sources=[str(s) for s in json.loads(r["gather_sources_json"] or "[]")],
            notes=r["notes"] or "",
            icon_url=(r["icon_url"] if "icon_url" in r.keys() else "") or "",
            stats=stats_d,
        )
        by_id[item.id] = item
        by_name[item.name.strip().lower()] = item

    target = by_id.get(recipe_id)
    if target is None:
        target = by_name.get(recipe_id.strip().lower())
    if target is None:
        raise ValueError(f"Recipe '{recipe_id}' not found in game '{game_id}'.")

    raw_stock = {k.strip().lower(): max(0.0, float(v)) for k, v in (owned_raw or {}).items()}
    inter_stock = {k.strip().lower(): max(0.0, float(v)) for k, v in (owned_intermediate or {}).items()}

    # Aggregate raw materials & intermediate crafting steps top-down
    step_needs: Dict[str, Dict[str, Any]] = {}
    raw_totals: Dict[str, Dict[str, Any]] = {}

    def _expand(item_name: str, qty_needed: float, depth: int, ancestry: set[str]) -> None:
        key = item_name.strip().lower()
        sub = by_name.get(key)
        if sub is None or sub.id in ancestry:
            entry = raw_totals.setdefault(key, {"item_name": item_name, "total_needed": 0.0, "sources": []})
            entry["total_needed"] += qty_needed
            return

        if sub.id not in step_needs:
            step_needs[sub.id] = {
                "recipe": sub,
                "needed_qty": 0.0,
                "depth": depth,
            }
        step_needs[sub.id]["depth"] = max(step_needs[sub.id]["depth"], depth)
        step_needs[sub.id]["needed_qty"] += qty_needed

    # Iterative BFS-like expansion by resolving root then children until convergence,
    # keeping owned_intermediate deductions clean at each distinct recipe node.
    def _walk(rec: SidequestRecipeItem, qty_needed: float, depth: int, seen: set[str]) -> None:
        if depth == 0:
            net = float(qty_needed)
        else:
            avail = inter_stock.get(rec.name.strip().lower(), 0.0)
            net = max(0.0, float(qty_needed) - avail)

        batches = math.ceil(net / max(0.01, rec.output_qty)) if net > 0 else 0
        produced = batches * rec.output_qty
        leftover = max(0.0, round(produced - net, 2))
        entry = step_needs.get(rec.id)
        if entry is None:
            step_needs[rec.id] = {
                "recipe": rec,
                "needed_qty": float(qty_needed),
                "owned": 0.0 if depth == 0 else inter_stock.get(rec.name.strip().lower(), 0.0),
                "net_needed": net,
                "batches": batches,
                "produced": produced,
                "leftover": leftover,
                "depth": depth,
            }
        else:
            entry["needed_qty"] += float(qty_needed)
            avail = 0.0 if depth == 0 else inter_stock.get(rec.name.strip().lower(), 0.0)
            tot_net = max(0.0, entry["needed_qty"] - avail)
            # Only need incremental batches above what's already scheduled
            new_batches = math.ceil(tot_net / max(0.01, rec.output_qty)) if tot_net > 0 else 0
            delta_batches = max(0, new_batches - entry["batches"])
            entry["net_needed"] = tot_net
            entry["batches"] = new_batches
            entry["produced"] = new_batches * rec.output_qty
            entry["leftover"] = max(0.0, round(entry["produced"] - tot_net, 2))
            entry["depth"] = max(entry["depth"], depth)
            batches = delta_batches

        if batches <= 0:
            return
        next_seen = seen | {rec.id}
        for ing in rec.ingredients:
            child_qty = ing.qty * batches
            ckey = ing.item_name.strip().lower()
            child_rec = by_name.get(ckey)
            if child_rec is not None and child_rec.id not in next_seen:
                _walk(child_rec, child_qty, depth + 1, next_seen)
            else:
                r_ent = raw_totals.setdefault(
                    ckey,
                    {
                        "item_name": ing.item_name,
                        "total_needed": 0.0,
                        "sources": list(child_rec.gather_sources) if child_rec else [],
                    },
                )
                r_ent["total_needed"] += child_qty
                if child_rec and child_rec.gather_sources:
                    r_ent["sources"] = list(child_rec.gather_sources)

    _walk(target, float(quantity), 0, set())

    # Enrich raw material gather sources from pins if category/title matches
    pin_cats = {
        str(r["category"])
        for r in conn.execute("SELECT DISTINCT category FROM sq_pins WHERE game_id = ?", (game_id,)).fetchall()
    }
    raw_list: List[SidequestRawNeed] = []
    for key, info in sorted(raw_totals.items(), key=lambda kv: -kv[1]["total_needed"]):
        tot = round(info["total_needed"], 2)
        own = round(raw_stock.get(key, 0.0), 2)
        rem = round(max(0.0, tot - own), 2)
        srcs = list(info["sources"])
        if not srcs:
            srcs = _match_pin_categories(info["item_name"], list(pin_cats))
        raw_list.append(
            SidequestRawNeed(
                item_name=info["item_name"],
                total_needed=tot,
                owned=own,
                remaining=rem,
                gather_sources=srcs,
            )
        )

    steps_list: List[SidequestCraftStep] = []
    total_time = 0
    stations: List[str] = []
    for info in sorted(step_needs.values(), key=lambda x: (x["depth"], x["recipe"].name)):
        rec: SidequestRecipeItem = info["recipe"]
        step_time = int(info["batches"] * rec.craft_time_sec)
        total_time += step_time
        if info["batches"] > 0 and rec.station and rec.station not in stations:
            stations.append(rec.station)
        steps_list.append(
            SidequestCraftStep(
                recipe_id=rec.id,
                item_name=rec.name,
                station=rec.station,
                skill_req=rec.skill_req,
                depth=info["depth"],
                needed_qty=round(info["needed_qty"], 2),
                owned=round(info["owned"], 2),
                net_needed=round(info["net_needed"], 2),
                batches=int(info["batches"]),
                produced_qty=round(info["produced"], 2),
                leftover_qty=round(info["leftover"], 2),
                step_time_sec=step_time,
            )
        )

    return SidequestCraftCalcResponse(
        recipe=target,
        quantity=int(quantity),
        total_time_sec=total_time,
        stations_needed=stations,
        raw_materials=raw_list,
        steps=steps_list,
    )


def add_shopping_item(
    conn: sqlite3.Connection,
    game_id: str,
    item_name: str,
    quantity: int = 1,
    recipe_id: str = "",
) -> SidequestShoppingItem:
    _resolve_game_id(conn, game_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = conn.execute(
        "SELECT id, quantity FROM sq_shopping_list WHERE game_id = ? AND LOWER(item_name) = ? AND completed = 0",
        (game_id, item_name.strip().lower()),
    ).fetchone()
    if existing:
        new_qty = int(existing["quantity"]) + int(quantity)
        conn.execute("UPDATE sq_shopping_list SET quantity = ? WHERE id = ?", (new_qty, existing["id"]))
        sid = int(existing["id"])
    else:
        cur = conn.execute(
            """
            INSERT INTO sq_shopping_list (game_id, recipe_id, item_name, quantity, completed, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (game_id, recipe_id.strip(), item_name.strip()[:120], max(1, int(quantity)), now_iso),
        )
        sid = int(cur.lastrowid)
    conn.commit()
    r = conn.execute("SELECT * FROM sq_shopping_list WHERE id = ?", (sid,)).fetchone()
    return SidequestShoppingItem(
        id=int(r["id"]),
        game_id=r["game_id"],
        recipe_id=r["recipe_id"] or "",
        item_name=r["item_name"],
        quantity=int(r["quantity"]),
        completed=bool(r["completed"]),
        created_at=r["created_at"],
    )


def update_shopping_item(conn: sqlite3.Connection, item_id: int, patch: Dict[str, Any]) -> SidequestShoppingItem:
    r = conn.execute("SELECT * FROM sq_shopping_list WHERE id = ?", (item_id,)).fetchone()
    if not r:
        raise ValueError(f"Shopping item {item_id} not found.")
    updates: Dict[str, Any] = {}
    if patch.get("quantity") is not None:
        updates["quantity"] = max(1, int(patch["quantity"]))
    if patch.get("completed") is not None:
        updates["completed"] = 1 if patch["completed"] else 0
    if updates:
        cols = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE sq_shopping_list SET {cols} WHERE id = ?", list(updates.values()) + [item_id])
        conn.commit()
    r2 = conn.execute("SELECT * FROM sq_shopping_list WHERE id = ?", (item_id,)).fetchone()
    return SidequestShoppingItem(
        id=int(r2["id"]),
        game_id=r2["game_id"],
        recipe_id=r2["recipe_id"] or "",
        item_name=r2["item_name"],
        quantity=int(r2["quantity"]),
        completed=bool(r2["completed"]),
        created_at=r2["created_at"],
    )


def delete_shopping_item(conn: sqlite3.Connection, item_id: int) -> None:
    cur = conn.execute("DELETE FROM sq_shopping_list WHERE id = ?", (item_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError(f"Shopping item {item_id} not found.")


def compute_shopping_list_bom(conn: sqlite3.Connection, game_id: str) -> SidequestShoppingBomResponse:
    _resolve_game_id(conn, game_id)
    game_row = conn.execute("SELECT base_x, base_y FROM sq_games WHERE id = ?", (game_id,)).fetchone()
    base_x = float(game_row["base_x"] if game_row else 500.0)
    base_y = float(game_row["base_y"] if game_row else 500.0)

    open_rows = conn.execute(
        "SELECT * FROM sq_shopping_list WHERE game_id = ? AND completed = 0 ORDER BY id DESC",
        (game_id,),
    ).fetchall()
    if not open_rows:
        return SidequestShoppingBomResponse()

    recipe_rows = conn.execute("SELECT id, name FROM sq_recipes WHERE game_id = ?", (game_id,)).fetchall()
    rec_by_id = {str(r["id"]) for r in recipe_rows}
    rec_by_name = {str(r["name"]).strip().lower(): str(r["id"]) for r in recipe_rows}

    pin_rows = conn.execute("SELECT * FROM sq_pins WHERE game_id = ?", (game_id,)).fetchall()
    pin_cats = sorted({str(r["category"]) for r in pin_rows if str(r["category"]).strip()})

    raw_totals: Dict[str, Dict[str, Any]] = {}
    stations: List[str] = []
    total_time = 0

    for item in open_rows:
        qty = max(1, int(item["quantity"] or 1))
        rid = str(item["recipe_id"] or "").strip()
        if rid not in rec_by_id:
            rid = rec_by_name.get(str(item["item_name"] or "").strip().lower(), "")
        if rid:
            plan = compute_crafting_plan(conn, game_id, rid, qty)
            total_time += int(plan.total_time_sec)
            for st in plan.stations_needed:
                if st and st not in stations:
                    stations.append(st)
            for rm in plan.raw_materials:
                key = rm.item_name.strip().lower()
                ent = raw_totals.setdefault(
                    key,
                    {"item_name": rm.item_name, "total_needed": 0.0, "sources": set()},
                )
                ent["total_needed"] += float(rm.total_needed)
                for src in rm.gather_sources:
                    ent["sources"].add(src)
        else:
            nm = str(item["item_name"] or "").strip()
            key = nm.lower()
            ent = raw_totals.setdefault(
                key,
                {"item_name": nm, "total_needed": 0.0, "sources": set()},
            )
            ent["total_needed"] += float(qty)
            for src in _match_pin_categories(nm, pin_cats):
                ent["sources"].add(src)

    raw_items: List[SidequestShoppingBomRaw] = []
    map_cats: List[str] = []
    for key, info in sorted(raw_totals.items(), key=lambda kv: -kv[1]["total_needed"]):
        srcs = sorted(info["sources"]) or _match_pin_categories(info["item_name"], pin_cats)
        for s in srcs:
            if s not in map_cats:
                map_cats.append(s)

        nearest_pin: Optional[SidequestNearestNode] = None
        if srcs:
            src_lows = {s.lower() for s in srcs}
            cand_pins = [r for r in pin_rows if str(r["category"]).lower() in src_lows]
            unfound_pins = [r for r in cand_pins if not r["found"]]
            pool = unfound_pins or cand_pins
            if pool:
                best_r = min(
                    pool,
                    key=lambda r: math.hypot(float(r["x"]) - base_x, float(r["y"]) - base_y),
                )
                dx = float(best_r["x"]) - base_x
                dy = float(best_r["y"]) - base_y
                dist = round(math.hypot(dx, dy), 1)
                nearest_pin = SidequestNearestNode(
                    pin_id=str(best_r["id"]),
                    title=str(best_r["title"]),
                    category=str(best_r["category"]),
                    region=str(best_r["region"] or ""),
                    x=float(best_r["x"]),
                    y=float(best_r["y"]),
                    distance=dist,
                    direction=_compass_direction(dx, dy),
                    within_radius=dist <= 250.0,
                    found=bool(best_r["found"]),
                )

        raw_items.append(
            SidequestShoppingBomRaw(
                item_name=info["item_name"],
                total_needed=round(info["total_needed"], 2),
                gather_sources=srcs,
                nearest_pin=nearest_pin,
            )
        )

    return SidequestShoppingBomResponse(
        open_items_count=len(open_rows),
        total_time_sec=total_time,
        stations_needed=stations,
        raw_materials=raw_items,
        map_categories=map_cats,
    )


def create_tech_node(conn: sqlite3.Connection, game_id: str, payload: Dict[str, Any]) -> SidequestTechItem:
    _resolve_game_id(conn, game_id)
    tid = f"{game_id}-tech-{uuid.uuid4().hex[:8]}"
    conn.execute(
        """
        INSERT INTO sq_tech_nodes (
            id, game_id, name, tier, category, prereq,
            materials_required, material_summary, description, unlocked
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """,
        (
            tid,
            game_id,
            str(payload["name"]).strip()[:120],
            str(payload.get("tier") or "Age 1").strip()[:40],
            str(payload.get("category") or "Buildings").strip()[:60],
            str(payload.get("prereq") or "").strip()[:120],
            1 if payload.get("materials_required", True) else 0,
            str(payload.get("material_summary") or "").strip()[:200],
            str(payload.get("description") or "").strip()[:400],
        ),
    )
    _touch_game(conn, game_id)
    conn.commit()
    r = conn.execute("SELECT * FROM sq_tech_nodes WHERE id = ?", (tid,)).fetchone()
    return SidequestTechItem(
        id=r["id"],
        game_id=r["game_id"],
        name=r["name"],
        tier=r["tier"],
        category=r["category"],
        prereq=r["prereq"] or "",
        materials_required=bool(r["materials_required"]),
        material_summary=r["material_summary"] or "",
        description=r["description"] or "",
        unlocked=bool(r["unlocked"]),
    )


def update_tech_node(conn: sqlite3.Connection, tech_id: str, unlocked: bool) -> SidequestTechItem:
    r = conn.execute("SELECT * FROM sq_tech_nodes WHERE id = ?", (tech_id,)).fetchone()
    if not r:
        raise ValueError(f"Tech node '{tech_id}' not found.")
    conn.execute("UPDATE sq_tech_nodes SET unlocked = ? WHERE id = ?", (1 if unlocked else 0, tech_id))
    _touch_game(conn, r["game_id"])
    conn.commit()
    r2 = conn.execute("SELECT * FROM sq_tech_nodes WHERE id = ?", (tech_id,)).fetchone()
    return SidequestTechItem(
        id=r2["id"],
        game_id=r2["game_id"],
        name=r2["name"],
        tier=r2["tier"],
        category=r2["category"],
        prereq=r2["prereq"] or "",
        materials_required=bool(r2["materials_required"]),
        material_summary=r2["material_summary"] or "",
        description=r2["description"] or "",
        unlocked=bool(r2["unlocked"]),
    )


def create_quest(conn: sqlite3.Connection, game_id: str, payload: Dict[str, Any]) -> SidequestQuestItem:
    _resolve_game_id(conn, game_id)
    qid = f"{game_id}-q-{uuid.uuid4().hex[:8]}"
    max_ord = conn.execute("SELECT COALESCE(MAX(sort_order), 0) AS m FROM sq_quests WHERE game_id = ?", (game_id,)).fetchone()["m"]
    steps = [
        {"text": str(s.get("text") or "").strip(), "done": bool(s.get("done"))}
        for s in (payload.get("steps") or [])
        if isinstance(s, dict) and str(s.get("text") or "").strip()
    ]
    conn.execute(
        """
        INSERT INTO sq_quests (
            id, game_id, title, quest_type, act_or_group, region,
            giver, prereq, rewards, status, steps_json, notes, sort_order
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_started', ?, ?, ?)
        """,
        (
            qid,
            game_id,
            str(payload["title"]).strip()[:140],
            str(payload.get("quest_type") or "side").strip()[:32],
            str(payload.get("act_or_group") or "Side Quest").strip()[:80],
            str(payload.get("region") or "").strip()[:80],
            str(payload.get("giver") or "").strip()[:80],
            str(payload.get("prereq") or "").strip()[:140],
            str(payload.get("rewards") or "").strip()[:200],
            json.dumps(steps),
            str(payload.get("notes") or "").strip()[:500],
            int(max_ord) + 1,
        ),
    )
    _touch_game(conn, game_id)
    conn.commit()
    r = conn.execute("SELECT * FROM sq_quests WHERE id = ?", (qid,)).fetchone()
    return SidequestQuestItem(
        id=r["id"],
        game_id=r["game_id"],
        title=r["title"],
        quest_type=r["quest_type"],
        act_or_group=r["act_or_group"],
        region=r["region"] or "",
        giver=r["giver"] or "",
        prereq=r["prereq"] or "",
        rewards=r["rewards"] or "",
        status=r["status"],
        steps=[SidequestQuestStep(**s) for s in json.loads(r["steps_json"] or "[]")],
        notes=r["notes"] or "",
        sort_order=int(r["sort_order"]),
        video_url=(r["video_url"] or "") if "video_url" in r.keys() else "",
        video_id=(r["video_id"] or "") if "video_id" in r.keys() else "",
        video_title=(r["video_title"] or "") if "video_title" in r.keys() else "",
    )


def update_quest(conn: sqlite3.Connection, quest_id: str, patch: Dict[str, Any]) -> SidequestQuestItem:
    r = conn.execute("SELECT * FROM sq_quests WHERE id = ?", (quest_id,)).fetchone()
    if not r:
        raise ValueError(f"Quest '{quest_id}' not found.")
    updates: Dict[str, Any] = {}
    if patch.get("status") is not None:
        st = str(patch["status"]).strip().lower()
        if st not in ("not_started", "active", "completed"):
            raise ValueError("Quest status must be not_started, active, or completed.")
        updates["status"] = st
    if patch.get("steps") is not None:
        steps = [
            {"text": str(s["text"]).strip(), "done": bool(s.get("done"))}
            for s in patch["steps"]
            if str(s.get("text") or "").strip()
        ]
        updates["steps_json"] = json.dumps(steps)
        if "status" not in updates and steps:
            if all(s["done"] for s in steps):
                updates["status"] = "completed"
            elif any(s["done"] for s in steps):
                updates["status"] = "active"
    if patch.get("notes") is not None:
        updates["notes"] = str(patch["notes"]).strip()[:500]
    if patch.get("video_url") is not None:
        vurl = str(patch["video_url"]).strip()
        if vurl and not vurl.lower().startswith(("https://", "http://")):
            raise ValueError("Quest video_url must start with https:// or http://.")
        updates["video_url"] = vurl[:400]
    if patch.get("video_id") is not None:
        vid = str(patch["video_id"]).strip()
        if vid and not re.match(r"^[A-Za-z0-9_-]{6,20}$", vid):
            raise ValueError("Invalid YouTube video_id format.")
        updates["video_id"] = vid
    if patch.get("video_title") is not None:
        updates["video_title"] = str(patch["video_title"]).strip()[:200]
    if updates:
        cols = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE sq_quests SET {cols} WHERE id = ?", list(updates.values()) + [quest_id])
        _touch_game(conn, r["game_id"])
        conn.commit()
    r2 = conn.execute("SELECT * FROM sq_quests WHERE id = ?", (quest_id,)).fetchone()
    return SidequestQuestItem(
        id=r2["id"],
        game_id=r2["game_id"],
        title=r2["title"],
        quest_type=r2["quest_type"],
        act_or_group=r2["act_or_group"],
        region=r2["region"] or "",
        giver=r2["giver"] or "",
        prereq=r2["prereq"] or "",
        rewards=r2["rewards"] or "",
        status=r2["status"],
        steps=[SidequestQuestStep(**s) for s in json.loads(r2["steps_json"] or "[]")],
        notes=r2["notes"] or "",
        sort_order=int(r2["sort_order"]),
        video_url=(r2["video_url"] or "") if "video_url" in r2.keys() else "",
        video_id=(r2["video_id"] or "") if "video_id" in r2.keys() else "",
        video_title=(r2["video_title"] or "") if "video_title" in r2.keys() else "",
    )


def add_journal_entry(
    conn: sqlite3.Connection,
    game_id: str,
    title: str,
    body: str,
    tags: Optional[List[str]] = None,
) -> SidequestJournalItem:
    _resolve_game_id(conn, game_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_tags = [str(t).strip() for t in (tags or []) if str(t).strip()][:8]
    cur = conn.execute(
        "INSERT INTO sq_journal (game_id, title, body, tags_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (game_id, title.strip()[:140], body.strip()[:4000], json.dumps(clean_tags), now_iso),
    )
    _touch_game(conn, game_id)
    conn.commit()
    jid = int(cur.lastrowid)
    r = conn.execute("SELECT * FROM sq_journal WHERE id = ?", (jid,)).fetchone()
    return SidequestJournalItem(
        id=int(r["id"]),
        game_id=r["game_id"],
        title=r["title"],
        body=r["body"],
        tags=json.loads(r["tags_json"] or "[]"),
        created_at=r["created_at"],
    )


def delete_journal_entry(conn: sqlite3.Connection, entry_id: int) -> None:
    cur = conn.execute("DELETE FROM sq_journal WHERE id = ?", (entry_id,))
    conn.commit()
    if cur.rowcount == 0:
        raise ValueError(f"Journal entry {entry_id} not found.")


def search_game_content(
    conn: sqlite3.Connection,
    game_id: str,
    query: str,
    limit: int = 24,
) -> List[SidequestSearchHit]:
    _resolve_game_id(conn, game_id)
    q = (query or "").strip().lower()
    hits: List[SidequestSearchHit] = []
    if not q:
        return hits

    for r in conn.execute("SELECT id, title, category, region, group_name FROM sq_pins WHERE game_id = ?", (game_id,)).fetchall():
        if q in r["title"].lower() or q in r["category"].lower() or q in (r["region"] or "").lower():
            hits.append(
                SidequestSearchHit(
                    kind="pin",
                    id=r["id"],
                    title=r["title"],
                    subtitle=f"{r['category']} · {r['region'] or r['group_name']}",
                    category=r["category"],
                )
            )
    for r in conn.execute("SELECT id, name, category, station FROM sq_recipes WHERE game_id = ?", (game_id,)).fetchall():
        if q in r["name"].lower() or q in r["category"].lower() or q in r["station"].lower():
            hits.append(
                SidequestSearchHit(
                    kind="recipe",
                    id=r["id"],
                    title=r["name"],
                    subtitle=f"Craft at {r['station']} · {r['category']}",
                    category=r["category"],
                )
            )
    for r in conn.execute("SELECT id, name, tier, category FROM sq_tech_nodes WHERE game_id = ?", (game_id,)).fetchall():
        if q in r["name"].lower() or q in r["category"].lower() or q in r["tier"].lower():
            hits.append(
                SidequestSearchHit(
                    kind="tech",
                    id=r["id"],
                    title=r["name"],
                    subtitle=f"{r['tier']} · {r['category']}",
                    category=r["category"],
                )
            )
    for r in conn.execute("SELECT id, title, act_or_group, region, giver FROM sq_quests WHERE game_id = ?", (game_id,)).fetchall():
        if q in r["title"].lower() or q in r["act_or_group"].lower() or q in (r["giver"] or "").lower():
            hits.append(
                SidequestSearchHit(
                    kind="quest",
                    id=r["id"],
                    title=r["title"],
                    subtitle=f"{r['act_or_group']} · {r['region'] or r['giver'] or 'Quest'}",
                    category=r["act_or_group"],
                )
            )
    for r in conn.execute("SELECT id, title, created_at FROM sq_journal WHERE game_id = ?", (game_id,)).fetchall():
        if q in r["title"].lower():
            hits.append(
                SidequestSearchHit(
                    kind="journal",
                    id=str(r["id"]),
                    title=r["title"],
                    subtitle=f"Session Note · {r['created_at'][:10]}",
                    category="Journal",
                )
            )

    return hits[:limit]


def get_game_data(conn: sqlite3.Connection, game_id: str, data_key: str) -> Any:
    row = conn.execute(
        "SELECT payload_json FROM sq_game_data WHERE game_id = ? AND data_key = ?",
        (game_id, data_key),
    ).fetchone()
    if not row:
        return {}
    try:
        return json.loads(row["payload_json"] or "{}")
    except Exception:
        return {}


def set_game_data(
    conn: sqlite3.Connection,
    game_id: str,
    data_key: str,
    payload: Any,
    commit: bool = True,
) -> None:
    _resolve_game_id(conn, game_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sq_game_data (game_id, data_key, payload_json, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(game_id, data_key) DO UPDATE SET payload_json = excluded.payload_json, updated_at = excluded.updated_at
        """,
        (game_id, data_key, json.dumps(payload), now_iso),
    )
    if commit:
        conn.commit()


def build_generic_compendium_entries(conn: sqlite3.Connection, game_id: str) -> List[Dict[str, Any]]:
    """Build unified encyclopedia entries (explicit compendium + auto-synthesized recipes, tech, bosses/settlements)."""
    _resolve_game_id(conn, game_id)
    entries: List[Dict[str, Any]] = []
    seen_keys: set[Tuple[str, str]] = set()

    def _add_entry(item: Dict[str, Any]) -> None:
        cat = str(item.get("category") or "General").strip()
        name = str(item.get("name") or "").strip()
        if not name:
            return
        dedupe_key = (cat.lower(), name.lower())
        if dedupe_key in seen_keys:
            return
        seen_keys.add(dedupe_key)
        entries.append(item)

    comp = get_game_data(conn, game_id, "compendium") or {}
    if isinstance(comp, dict) and isinstance(comp.get("entries"), list):
        for idx_e, raw_e in enumerate(comp["entries"][:1000]):
            if not isinstance(raw_e, dict) or not raw_e.get("name"):
                continue
            _add_entry(
                {
                    "id": str(raw_e.get("id") or f"custom-entry-{idx_e}"),
                    "name": str(raw_e["name"]),
                    "category": str(raw_e.get("category") or "Encyclopedia"),
                    "sub_category": str(raw_e.get("sub_category") or ""),
                    "tier": str(raw_e.get("tier") or ""),
                    "region": str(raw_e.get("region") or ""),
                    "description": str(raw_e.get("description") or ""),
                    "station": str(raw_e.get("station") or ""),
                    "ingredients": list(raw_e.get("ingredients") or []),
                    "gather_sources": list(raw_e.get("gather_sources") or []),
                    "pin_id": raw_e.get("pin_id"),
                    "recipe_id": raw_e.get("recipe_id"),
                    "icon_url": str(raw_e.get("icon_url") or ""),
                    "tags": list(raw_e.get("tags") or []),
                }
            )

    # 1. Recipes -> Gear & Crafting
    rec_rows = conn.execute(
        "SELECT id, name, category, station, skill_req, output_qty, ingredients_json, gather_sources_json, notes, icon_url "
        "FROM sq_recipes WHERE game_id = ? ORDER BY category, name",
        (game_id,),
    ).fetchall()
    for r in rec_rows:
        try:
            ings = json.loads(r["ingredients_json"] or "[]")
        except Exception:
            ings = []
        try:
            gs = json.loads(r["gather_sources_json"] or "[]")
        except Exception:
            gs = []
        _add_entry(
            {
                "id": f"rec-{r['id']}",
                "name": str(r["name"]),
                "category": "Gear & Crafting",
                "sub_category": str(r["category"] or "Item"),
                "tier": str(r["skill_req"] or ""),
                "region": "",
                "description": str(r["notes"] or ""),
                "station": str(r["station"] or ""),
                "ingredients": [i for i in ings if isinstance(i, dict)][:10],
                "gather_sources": [str(x) for x in gs if x][:8],
                "pin_id": None,
                "recipe_id": str(r["id"]),
                "icon_url": str(r["icon_url"] or "") if "icon_url" in r.keys() else "",
                "tags": [str(r["station"] or ""), str(r["category"] or "")],
            }
        )

    # 2. Tech Tree -> Tech & Unlocks
    tech_rows = conn.execute(
        "SELECT id, name, tier, category, prereq, material_summary, description "
        "FROM sq_tech_nodes WHERE game_id = ? ORDER BY tier, name",
        (game_id,),
    ).fetchall()
    for t in tech_rows:
        mat_sum = str(t["material_summary"] or "").strip()
        _add_entry(
            {
                "id": f"tech-{t['id']}",
                "name": str(t["name"]),
                "category": "Tech & Unlocks",
                "sub_category": str(t["category"] or "Research"),
                "tier": f"Tier {t['tier']}",
                "region": "",
                "description": str(t["description"] or mat_sum or ""),
                "station": str(t["prereq"] or ""),
                "ingredients": [],
                "gather_sources": [mat_sum] if mat_sum else [],
                "pin_id": None,
                "recipe_id": None,
                "icon_url": "",
                "tags": [f"Tier {t['tier']}", str(t["category"] or "")],
            }
        )

    # 3. Notable POIs (Settlements, Traders, Bosses, Dungeons, Fast Travel)
    pin_rows = conn.execute(
        "SELECT id, title, group_name, category, region, description, difficulty, icon_url "
        "FROM sq_pins WHERE game_id = ? ORDER BY title",
        (game_id,),
    ).fetchall()
    notable_count = 0
    for p in pin_rows:
        if notable_count >= 300:
            break
        grp = str(p["group_name"] or "").lower()
        cat = str(p["category"] or "").lower()
        title_low = str(p["title"] or "").lower()
        if any(k in grp or k in cat or k in title_low for k in ("boss", "alpha", "bandit", "enemy", "stronghold", "tower", "raid")):
            ent_cat = "Enemies & Bosses"
        elif any(k in grp or k in cat for k in ("settlement", "village", "trader", "vendor", "npc", "fast travel", "waypoint", "dungeon", "point of interest")):
            ent_cat = "Locations & NPCs"
        else:
            continue
        notable_count += 1
        _add_entry(
            {
                "id": f"pin-{p['id']}",
                "name": str(p["title"]),
                "category": ent_cat,
                "sub_category": str(p["category"] or p["group_name"] or "POI"),
                "tier": str(p["difficulty"] or ""),
                "region": str(p["region"] or ""),
                "description": str(p["description"] or ""),
                "station": "",
                "ingredients": [],
                "gather_sources": [],
                "pin_id": str(p["id"]),
                "recipe_id": None,
                "icon_url": str(p["icon_url"] or "") if "icon_url" in p.keys() else "",
                "tags": [str(p["region"] or ""), str(p["category"] or "")],
            }
        )

    return entries


def export_game_pack(conn: sqlite3.Connection, game_id: str) -> Dict[str, Any]:
    """Export a portable JSON backup of the entire Sidequest workspace for a game."""
    ws = get_workspace(conn, game_id)
    comp = get_game_data(conn, game_id, "compendium") or {}
    pal_cnt = len(comp.get("pals") or []) if isinstance(comp, dict) else 0
    entries = build_generic_compendium_entries(conn, game_id)
    return {
        "schema_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "game": ws.game.model_dump(),
        "pins": [p.model_dump() for p in ws.pins],
        "recipes": [r.model_dump() for r in ws.recipes],
        "tech_nodes": [t.model_dump() for t in ws.tech_nodes],
        "quests": [q.model_dump() for q in ws.quests],
        "journal": [j.model_dump() for j in ws.journal],
        "shopping_list": [s.model_dump() for s in ws.shopping_list],
        "capabilities": ws.game.capabilities,
        "compendium_summary": {
            "pal_count": pal_cnt,
            "entry_count": len(entries),
        },
    }
