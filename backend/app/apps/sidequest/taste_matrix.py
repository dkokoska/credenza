from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote_plus

import requests

from . import steam_hub

MECHANIC_BUCKETS: List[Dict[str, str]] = [
    {"id": "core_loops", "label": "Core Loops"},
    {"id": "combat_gameplay", "label": "Combat & Gameplay"},
    {"id": "progression", "label": "Progression & Builds"},
    {"id": "world_pacing", "label": "World & Pacing"},
    {"id": "mode_camera", "label": "Mode & Camera"},
]

MECHANICS_CATALOG: List[Dict[str, Any]] = [
    # Core Loops
    {
        "id": "open_world",
        "label": "Open World",
        "bucket": "core_loops",
        "short_desc": "Large seamless maps with free exploration and side activities.",
        "tokens": ["open world", "open-world", "sandbox", "exploration", "nonlinear"],
        "igdb_themes": [38],  # Open world
        "igdb_keywords": ["open world", "sandbox"],
    },
    {
        "id": "survival_crafting",
        "label": "Survival Crafting",
        "bucket": "core_loops",
        "short_desc": "Gather resources, survive hazards, and craft better gear.",
        "tokens": ["survival", "crafting", "gathering", "open world survival craft", "foraging", "hunger"],
        "igdb_themes": [21],  # Survival
        "igdb_keywords": ["survival", "crafting"],
    },
    {
        "id": "base_building",
        "label": "Base Building",
        "bucket": "core_loops",
        "short_desc": "Design, construct, and upgrade a home base or settlement.",
        "tokens": ["base building", "base-building", "building", "settlement", "housing", "fortification", "voxel"],
        "igdb_keywords": ["base building", "building", "settlement"],
    },
    {
        "id": "loot_chase",
        "label": "Loot Chase",
        "bucket": "core_loops",
        "short_desc": "Item rarity tiers, farming bosses, and chasing god-roll gear.",
        "tokens": ["loot", "looter", "arpg", "hack and slash", "hack & slash", "diablo", "itemization", "dungeon crawler"],
        "igdb_genres": [25],  # Hack and slash/Beat 'em up
        "igdb_keywords": ["loot", "hack and slash", "dungeon crawler"],
    },
    {
        "id": "exploration_discovery",
        "label": "Exploration & Secrets",
        "bucket": "core_loops",
        "short_desc": "Hidden shrines, environmental puzzles, and rewarding curiosity.",
        "tokens": ["exploration", "metroidvania", "secrets", "treasure", "ruins", "puzzle platformer", "mystery", "adventure"],
        "igdb_genres": [31],  # Adventure
        "igdb_keywords": ["exploration", "metroidvania", "secrets"],
    },
    {
        "id": "colony_management",
        "label": "Colony & City Sim",
        "bucket": "core_loops",
        "short_desc": "Manage villagers, supply chains, automation, or growing cities.",
        "tokens": ["colony sim", "city builder", "management", "automation", "resource management", "economy", "simulation"],
        "igdb_genres": [13],  # Simulator
        "igdb_keywords": ["city builder", "colony", "management", "automation"],
    },
    {
        "id": "extraction_risk",
        "label": "Extraction / High Stakes",
        "bucket": "core_loops",
        "short_desc": "Raid-and-extract tension where keeping your haul matters.",
        "tokens": ["extraction", "looter shooter", "pvpve", "permadeath", "hardcore", "high stakes"],
        "igdb_keywords": ["extraction", "pvpve", "permadeath"],
    },
    # Combat & Gameplay
    {
        "id": "action_combat",
        "label": "Real-Time Action",
        "bucket": "combat_gameplay",
        "short_desc": "Responsive dodging, parrying, combos, and real-time fights.",
        "tokens": ["action rpg", "action", "melee", "combat", "sword", "dodge", "parry", "third-person action"],
        "igdb_genres": [12],  # RPG
        "igdb_themes": [1],  # Action
    },
    {
        "id": "soulslike_combat",
        "label": "Soulslike / Bosses",
        "bucket": "combat_gameplay",
        "short_desc": "Deliberate stamina combat, tough boss patterns, and bonfires.",
        "tokens": ["souls-like", "soulslike", "difficult", "boss rush", "stamina", "fromsoftware", "challenging"],
        "igdb_keywords": ["soulslike", "souls-like", "boss fight"],
    },
    {
        "id": "tactical_turn_based",
        "label": "Tactical Turn-Based",
        "bucket": "combat_gameplay",
        "short_desc": "Grid positioning, party combos, and thoughtful turn order.",
        "tokens": ["turn-based", "turn based", "tactical", "tactics", "strategy", "crpg", "grid", "4x"],
        "igdb_genres": [15, 16, 24],  # Strategy, TBS, Tactical
        "igdb_keywords": ["turn-based", "tactical rpg", "crpg"],
    },
    {
        "id": "deckbuilder",
        "label": "Deckbuilder / Cards",
        "bucket": "combat_gameplay",
        "short_desc": "Draft synergies, manage hand combos, and optimize decks.",
        "tokens": ["deckbuilder", "deck building", "card battler", "card game", "ccg", "tcg"],
        "igdb_genres": [35],  # Card & Board Game
        "igdb_keywords": ["deckbuilding", "deck builder", "card game"],
    },
    {
        "id": "shooter_looter",
        "label": "Shooter / Gunplay",
        "bucket": "combat_gameplay",
        "short_desc": "First- or third-person gunplay, tactical cover, and weapon mods.",
        "tokens": ["shooter", "fps", "tps", "gunplay", "cover shooter", "looter shooter", "third-person shooter"],
        "igdb_genres": [5],  # Shooter
        "igdb_keywords": ["looter shooter", "cover shooter", "shooter"],
    },
    {
        "id": "stealth",
        "label": "Stealth & Assassination",
        "bucket": "combat_gameplay",
        "short_desc": "Sneak through camps, use disguises, and strike from shadow.",
        "tokens": ["stealth", "assassin", "assassination", "sneak", "espionage", "infiltration"],
        "igdb_themes": [23],  # Stealth
        "igdb_keywords": ["stealth", "assassination"],
    },
    {
        "id": "roguelite_runs",
        "label": "Roguelite / Replay Runs",
        "bucket": "combat_gameplay",
        "short_desc": "Tight repeatable runs with random upgrades and meta-progress.",
        "tokens": ["roguelike", "roguelite", "rogue-lite", "rogue-like", "procedural", "replayability"],
        "igdb_keywords": ["roguelike", "roguelite"],
    },
    # Progression & Builds
    {
        "id": "deep_builds",
        "label": "Deep Buildcrafting",
        "bucket": "progression",
        "short_desc": "Theorycraft synergies across stats, passive trees, and gear.",
        "tokens": ["rpg", "character customization", "build", "talent tree", "skill tree", "role-playing", "stats", "theorycraft"],
        "igdb_genres": [12],  # RPG
        "igdb_keywords": ["character customization", "skill tree", "rpg"],
    },
    {
        "id": "crafting_economy",
        "label": "Crafting & Trading",
        "bucket": "progression",
        "short_desc": "Deep professions, alchemy, smithing, and player-driven markets.",
        "tokens": ["alchemy", "blacksmith", "smithing", "trading", "economy", "crafting", "professions", "cooking", "farming"],
        "igdb_keywords": ["crafting", "economy", "trading", "alchemy"],
    },
    {
        "id": "companion_party",
        "label": "Companions & Party",
        "bucket": "progression",
        "short_desc": "Recruit memorable allies, manage party roles, and bond stories.",
        "tokens": ["party-based", "party based", "companions", "allies", "romance", "squad", "npcs", "follower"],
        "igdb_keywords": ["companions", "party-based rpg", "romance"],
    },
    {
        "id": "creature_taming",
        "label": "Creature Taming",
        "bucket": "progression",
        "short_desc": "Capture, breed, train, and fight alongside creatures or pets.",
        "tokens": ["creature collector", "monster taming", "pokemon", "taming", "breeding", "mounts", "pets", "palworld"],
        "igdb_keywords": ["monster taming", "creature collector", "pets"],
    },
    {
        "id": "story_choices",
        "label": "Choices & Narrative",
        "bucket": "progression",
        "short_desc": "Branching dialogue, faction decisions, and rich world lore.",
        "tokens": ["story rich", "choices matter", "multiple endings", "narrative", "dialogue", "lore", "visual novel", "interactive fiction"],
        "igdb_keywords": ["choices matter", "story rich", "multiple endings"],
    },
    {
        "id": "quest_driven",
        "label": "Rich Questing",
        "bucket": "progression",
        "short_desc": "Structured main campaigns and memorable handcrafted side quests.",
        "tokens": ["quest", "side quests", "campaign", "storyline", "adventure rpg"],
        "igdb_keywords": ["side quests", "questing"],
    },
    # World & Pacing
    {
        "id": "dark_fantasy",
        "label": "Dark / High Fantasy",
        "bucket": "world_pacing",
        "short_desc": "Magic, swords, monsters, medieval ruins, and mythic realms.",
        "tokens": ["fantasy", "dark fantasy", "medieval", "magic", "dragons", "sword and sorcery", "mythology"],
        "igdb_themes": [17],  # Fantasy
        "igdb_keywords": ["dark fantasy", "high fantasy", "medieval"],
    },
    {
        "id": "sci_fi",
        "label": "Sci-Fi & Cyberpunk",
        "bucket": "world_pacing",
        "short_desc": "Space exploration, futuristic tech, neon cities, and robotics.",
        "tokens": ["sci-fi", "science fiction", "cyberpunk", "space", "futuristic", "mecha", "alien"],
        "igdb_themes": [18],  # Science fiction
        "igdb_keywords": ["sci-fi", "cyberpunk", "space"],
    },
    {
        "id": "post_apocalyptic",
        "label": "Post-Apocalyptic",
        "bucket": "world_pacing",
        "short_desc": "Collapsed civilizations, wasteland scavenging, and bleak survival.",
        "tokens": ["post-apocalyptic", "post apocalyptic", "wasteland", "dystopian", "zombies", "horror", "anomaly"],
        "igdb_themes": [19, 32],  # Horror, Non-fiction? Wait: 32 is Non-fiction, use 19 only + keyword
        "igdb_keywords": ["post-apocalyptic", "dystopian"],
    },
    {
        "id": "historical_myth",
        "label": "Historical / Samurai",
        "bucket": "world_pacing",
        "short_desc": "Grounded historical eras, feudal Japan, Vikings, or ancient worlds.",
        "tokens": ["historical", "samurai", "viking", "ancient", "feudal", "martial arts", "wuxia", "western"],
        "igdb_themes": [22],  # Historical
        "igdb_keywords": ["historical", "samurai", "wuxia", "viking"],
    },
    {
        "id": "cozy_chill",
        "label": "Cozy / Relaxing",
        "bucket": "world_pacing",
        "short_desc": "Low-stress vibes, gentle farming, lifecare, and cozy aesthetics.",
        "tokens": ["cozy", "relaxing", "wholesome", "farming sim", "life sim", "casual", "atmospheric", "cute"],
        "igdb_keywords": ["cozy", "relaxing", "farming"],
    },
    {
        "id": "short_sessions",
        "label": "Short Sessions (<15h)",
        "bucket": "world_pacing",
        "short_desc": "Easy to finish in a weekend or enjoy in tight 30-45 min bursts.",
        "tokens": ["short", "arcade", "quick", "indie", "roguelite", "deckbuilder"],
        "igdb_keywords": [],
    },
    {
        "id": "epic_campaign",
        "label": "Epic 50h+ Journey",
        "bucket": "world_pacing",
        "short_desc": "Massive worlds built to sink dozens or hundreds of hours into.",
        "tokens": ["massive", "epic", "mmorpg", "mmo", "grand strategy", "sandbox", "hundreds of hours"],
        "igdb_keywords": ["epic", "mmorpg"],
    },
    # Mode & Camera
    {
        "id": "solo_friendly",
        "label": "Solo-Friendly",
        "bucket": "mode_camera",
        "short_desc": "Great standalone single-player experience with zero group required.",
        "tokens": ["single player", "single-player", "singleplayer", "solo"],
        "igdb_modes": [1],  # Single player
    },
    {
        "id": "coop_multiplayer",
        "label": "Co-op & Friends",
        "bucket": "mode_camera",
        "short_desc": "Build, fight, or progress together with friends online.",
        "tokens": ["co-op", "co-operative", "cooperative", "online co-op", "multiplayer", "pve"],
        "igdb_modes": [3],  # Co-operative
    },
    {
        "id": "mmo_shared_world",
        "label": "MMO / Shared World",
        "bucket": "mode_camera",
        "short_desc": "Persistent online realms, guilds, raids, and live economies.",
        "tokens": ["mmo", "mmorpg", "massively multiplayer", "shared world", "live service", "guilds"],
        "igdb_modes": [5],  # MMO
    },
    {
        "id": "first_person",
        "label": "First-Person",
        "bucket": "mode_camera",
        "short_desc": "Immersive through-the-eyes camera.",
        "tokens": ["first person", "first-person", "fps", "immersive sim"],
        "igdb_perspectives": [1],
    },
    {
        "id": "third_person",
        "label": "Third-Person",
        "bucket": "mode_camera",
        "short_desc": "Over-the-shoulder or trailing character view.",
        "tokens": ["third person", "third-person", "over the shoulder"],
        "igdb_perspectives": [2],
    },
    {
        "id": "isometric_top_down",
        "label": "Isometric / Top-Down",
        "bucket": "mode_camera",
        "short_desc": "Bird's-eye or angled tactical camera ideal for ARPGs & tactics.",
        "tokens": ["bird view", "isometric", "top-down", "top down", "angled", "bird-view"],
        "igdb_perspectives": [3],
    },
]

# Remove invalid IGDB theme id 32 from post_apocalyptic cleanly
for _m in MECHANICS_CATALOG:
    if _m["id"] == "post_apocalyptic":
        _m["igdb_themes"] = [19]

MECHANIC_BY_ID: Dict[str, Dict[str, Any]] = {m["id"]: m for m in MECHANICS_CATALOG}
PUBLIC_MECHANICS: List[Dict[str, str]] = [
    {
        "id": m["id"],
        "label": m["label"],
        "bucket": m["bucket"],
        "short_desc": m["short_desc"],
    }
    for m in MECHANICS_CATALOG
]

from ...core.cache_utils import BoundedTTLCache

_TOKEN_RX_CACHE: BoundedTTLCache[str, re.Pattern[str]] = BoundedTTLCache(maxsize=2048)


def _token_pattern(token: str) -> re.Pattern[str]:
    pat = _TOKEN_RX_CACHE.get(token)
    if pat is None:
        pat = re.compile(rf"(?<![a-z0-9]){re.escape(token.lower())}(?![a-z0-9])")
        _TOKEN_RX_CACHE[token] = pat
    return pat


def _safe_json_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    if not raw or not isinstance(raw, str):
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        pass
    return []


def _safe_json_int_list(raw: Any) -> List[int]:
    if isinstance(raw, list):
        out: List[int] = []
        for x in raw:
            try:
                out.append(int(x))
            except (TypeError, ValueError):
                continue
        return out
    if not raw or not isinstance(raw, str):
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            out = []
            for x in parsed:
                try:
                    out.append(int(x))
                except (TypeError, ValueError):
                    continue
            return out
    except Exception:
        pass
    return []


def derive_game_mechanics(
    *,
    genres: Sequence[str] = (),
    tags: Sequence[str] = (),
    keywords: Sequence[str] = (),
    themes: Sequence[str] = (),
    perspectives: Sequence[str] = (),
    game_modes: Sequence[str] = (),
    summary: str = "",
    ttb_normally_hr: Optional[float] = None,
) -> List[str]:
    """Deterministically map metadata lists + summary into curated mechanic IDs."""
    structured = [
        *[str(x).strip().lower() for x in genres if x],
        *[str(x).strip().lower() for x in tags if x],
        *[str(x).strip().lower() for x in keywords if x],
        *[str(x).strip().lower() for x in themes if x],
        *[str(x).strip().lower() for x in perspectives if x],
        *[str(x).strip().lower() for x in game_modes if x],
    ]
    structured_blob = " | ".join(structured)
    summary_low = (summary or "").strip().lower()

    matched: set[str] = set()
    for mech in MECHANICS_CATALOG:
        mid = mech["id"]
        hit = False
        for tok in mech.get("tokens") or ():
            t = tok.lower()
            if len(t) <= 4:
                rx = _token_pattern(t)
                if rx.search(structured_blob) or (summary_low and rx.search(summary_low)):
                    hit = True
                    break
            else:
                if t in structured_blob:
                    hit = True
                    break
                if summary_low and t in summary_low and len(t) >= 7:
                    hit = True
                    break
        if hit:
            matched.add(mid)

    # Disambiguate camera / duration hints
    if ttb_normally_hr is not None:
        try:
            hr = float(ttb_normally_hr)
            if 0 < hr <= 15:
                matched.add("short_sessions")
            elif hr >= 50:
                matched.add("epic_campaign")
        except (TypeError, ValueError):
            pass

    return sorted(matched)


def _igdb_post_games(conn: sqlite3.Connection, apicalypse: str) -> List[Dict[str, Any]]:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return []
    cid, tok = steam_hub.get_igdb_access_token(conn)
    return steam_hub._igdb_post(cid, tok, "games", apicalypse)


def _fetch_steamspy_tags(appid: int) -> List[str]:
    if os.environ.get("CREDENZA_TESTING") == "1":
        return []
    url = f"https://steamspy.com/api.php?request=appdetails&appid={int(appid)}"
    resp = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Credenza/1.0"},
        timeout=10,
    )
    resp.encoding = "utf-8"
    if resp.status_code != 200:
        return []
    data = resp.json() or {}
    tags_obj = data.get("tags")
    if isinstance(tags_obj, dict):
        ordered = sorted(
            ((str(k).strip(), int(v or 0)) for k, v in tags_obj.items() if str(k).strip()),
            key=lambda kv: kv[1],
            reverse=True,
        )
        return [k for k, _ in ordered[:15]]
    return []


def _get_coverage(conn: sqlite3.Connection) -> Dict[str, int]:
    rows = conn.execute(
        """
        SELECT mechanics_json, igdb_keywords_json, tags_json, user_rating, taste_stance
        FROM sq_library_games
        WHERE hidden = 0
        """
    ).fetchall()
    total = len(rows)
    with_mechanics = 0
    with_igdb_kw = 0
    with_tags = 0
    rated = 0
    loved = 0
    bounced = 0
    for r in rows:
        if len(_safe_json_list(r["mechanics_json"])) > 0:
            with_mechanics += 1
        if len(_safe_json_list(r["igdb_keywords_json"])) > 0:
            with_igdb_kw += 1
        if len(_safe_json_list(r["tags_json"])) > 0:
            with_tags += 1
        if r["user_rating"] is not None:
            rated += 1
        stance = str(r["taste_stance"] or "").strip().lower()
        if stance == "loved":
            loved += 1
        elif stance == "bounced":
            bounced += 1
    return {
        "total": total,
        "with_mechanics": with_mechanics,
        "with_igdb_keywords": with_igdb_kw,
        "with_steam_tags": with_tags,
        "rated_count": rated,
        "loved_count": loved,
        "bounced_count": bounced,
    }


def hydrate_library_mechanics(
    conn: sqlite3.Connection,
    *,
    include_igdb: bool = True,
    include_steamspy: bool = False,
    steamspy_limit: int = 25,
    force: bool = False,
) -> Dict[str, Any]:
    hydrated_igdb = 0
    hydrated_steamspy = 0
    igdb_error = ""

    if include_igdb:
        if force:
            igdb_rows = conn.execute(
                "SELECT id, igdb_id FROM sq_library_games WHERE hidden = 0 AND igdb_id IS NOT NULL AND igdb_id > 0"
            ).fetchall()
        else:
            igdb_rows = conn.execute(
                """
                SELECT id, igdb_id FROM sq_library_games
                WHERE hidden = 0 AND igdb_id IS NOT NULL AND igdb_id > 0
                  AND (igdb_keywords_json IS NULL OR igdb_keywords_json = '' OR igdb_keywords_json = '[]')
                """
            ).fetchall()
        id_to_lib_ids: Dict[int, List[int]] = {}
        for r in igdb_rows:
            iid = int(r["igdb_id"])
            id_to_lib_ids.setdefault(iid, []).append(int(r["id"]))
        all_igdb_ids = sorted(id_to_lib_ids.keys())

        if all_igdb_ids:
            try:
                for start in range(0, len(all_igdb_ids), 200):
                    chunk = all_igdb_ids[start : start + 200]
                    id_list = ",".join(str(x) for x in chunk)
                    query = (
                        "fields id,genres.name,themes.name,keywords.name,"
                        "player_perspectives.name,game_modes.name,similar_games,summary; "
                        f"where id = ({id_list}); limit 200;"
                    )
                    games_data = _igdb_post_games(conn, query)
                    for g in games_data:
                        gid = int(g.get("id") or 0)
                        if gid not in id_to_lib_ids:
                            continue
                        kws = [str(x.get("name")).strip() for x in (g.get("keywords") or []) if isinstance(x, dict) and x.get("name")]
                        themes = [str(x.get("name")).strip() for x in (g.get("themes") or []) if isinstance(x, dict) and x.get("name")]
                        persp = [str(x.get("name")).strip() for x in (g.get("player_perspectives") or []) if isinstance(x, dict) and x.get("name")]
                        genres = [str(x.get("name")).strip() for x in (g.get("genres") or []) if isinstance(x, dict) and x.get("name")]
                        modes = [str(x.get("name")).strip() for x in (g.get("game_modes") or []) if isinstance(x, dict) and x.get("name")]
                        similar = [int(x) for x in (g.get("similar_games") or []) if str(x).isdigit()][:25]
                        summary = str(g.get("summary") or "").strip()[:600]
                        for lib_id in id_to_lib_ids[gid]:
                            conn.execute(
                                """
                                UPDATE sq_library_games
                                SET igdb_keywords_json = ?,
                                    igdb_themes_json = ?,
                                    igdb_perspectives_json = ?,
                                    igdb_similar_json = ?,
                                    genres_json = CASE WHEN genres_json IS NULL OR genres_json IN ('', '[]') THEN ? ELSE genres_json END,
                                    game_modes_json = CASE WHEN game_modes_json IS NULL OR game_modes_json IN ('', '[]') THEN ? ELSE game_modes_json END,
                                    short_description = CASE WHEN short_description IS NULL OR short_description = '' THEN ? ELSE short_description END
                                WHERE id = ?
                                """,
                                (
                                    json.dumps(kws),
                                    json.dumps(themes),
                                    json.dumps(persp),
                                    json.dumps(similar),
                                    json.dumps(genres),
                                    json.dumps(modes),
                                    summary,
                                    lib_id,
                                ),
                            )
                            hydrated_igdb += 1
                    if len(all_igdb_ids) > 200 and start + 200 < len(all_igdb_ids):
                        time.sleep(0.35)
                conn.commit()
            except Exception as exc:
                igdb_error = str(exc)[:200]

    if include_steamspy and steamspy_limit > 0:
        cap = max(1, min(100, int(steamspy_limit)))
        sp_rows = conn.execute(
            """
            SELECT id, steam_appid FROM sq_library_games
            WHERE hidden = 0 AND steam_appid IS NOT NULL AND steam_appid > 0
              AND (tags_json IS NULL OR tags_json = '' OR tags_json = '[]')
            ORDER BY playtime_forever_min DESC, installed DESC
            LIMIT ?
            """,
            (cap,),
        ).fetchall()
        for idx, r in enumerate(sp_rows):
            try:
                tags = _fetch_steamspy_tags(int(r["steam_appid"]))
            except Exception:
                tags = []
            if tags:
                conn.execute(
                    "UPDATE sq_library_games SET tags_json = ? WHERE id = ?",
                    (json.dumps(tags), int(r["id"])),
                )
                hydrated_steamspy += 1
            if idx + 1 < len(sp_rows) and os.environ.get("CREDENZA_TESTING") != "1":
                time.sleep(0.35)
        conn.commit()

    # Recompute deterministic mechanics across all non-hidden rows
    all_rows = conn.execute(
        """
        SELECT id, genres_json, tags_json, igdb_keywords_json, igdb_themes_json,
               igdb_perspectives_json, game_modes_json, short_description, ttb_normally_hr
        FROM sq_library_games
        WHERE hidden = 0
        """
    ).fetchall()
    mechanics_updated = 0
    for r in all_rows:
        mechs = derive_game_mechanics(
            genres=_safe_json_list(r["genres_json"]),
            tags=_safe_json_list(r["tags_json"]),
            keywords=_safe_json_list(r["igdb_keywords_json"]),
            themes=_safe_json_list(r["igdb_themes_json"]),
            perspectives=_safe_json_list(r["igdb_perspectives_json"]),
            game_modes=_safe_json_list(r["game_modes_json"]),
            summary=str(r["short_description"] or ""),
            ttb_normally_hr=r["ttb_normally_hr"],
        )
        conn.execute(
            "UPDATE sq_library_games SET mechanics_json = ? WHERE id = ?",
            (json.dumps(mechs), int(r["id"])),
        )
        if mechs:
            mechanics_updated += 1
    conn.commit()

    return {
        "igdb_updated": hydrated_igdb,
        "steamspy_updated": hydrated_steamspy,
        "mechanics_recomputed": mechanics_updated,
        "errors": [igdb_error] if igdb_error else [],
        "coverage": _get_coverage(conn),
    }


def _row_mechanics(r: sqlite3.Row) -> List[str]:
    stored = _safe_json_list(r["mechanics_json"])
    if stored:
        return stored
    return derive_game_mechanics(
        genres=_safe_json_list(r["genres_json"]),
        tags=_safe_json_list(r["tags_json"]),
        keywords=_safe_json_list(r["igdb_keywords_json"]),
        themes=_safe_json_list(r["igdb_themes_json"]),
        perspectives=_safe_json_list(r["igdb_perspectives_json"]),
        game_modes=_safe_json_list(r["game_modes_json"]),
        summary=str(r["short_description"] or ""),
        ttb_normally_hr=r["ttb_normally_hr"],
    )


def _compute_game_taste_weight(hours: float, stance: str, rating: Optional[int]) -> float:
    base = math.log1p(max(0.0, hours))
    st = (stance or "").strip().lower()
    if st == "loved":
        w = max(2.0, base * 2.0)
    elif st == "bounced":
        w = -max(1.5, min(4.0, max(1.0, base)))
    else:
        w = base

    if rating is not None:
        try:
            rv = int(rating)
            if rv >= 4 and st != "bounced":
                w = max(1.2, w * 1.6)
            elif rv <= 2 and st != "loved":
                w = -max(1.0, abs(w) * 0.8)
        except (TypeError, ValueError):
            pass
    return w


def _build_taste_context(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute(
        """
        SELECT id, steam_appid, title, title_norm, header_image_url, cover_image_url,
               installed, playtime_forever_min, status, companion_game_id,
               critic_score, review_pct, ttb_normally_hr, release_date,
               genres_json, tags_json, igdb_id, igdb_keywords_json, igdb_themes_json,
               igdb_perspectives_json, igdb_similar_json, game_modes_json,
               short_description, mechanics_json, user_rating, taste_stance
        FROM sq_library_games
        WHERE hidden = 0
        """
    ).fetchall()

    scores: Dict[str, float] = {}
    counts: Dict[str, int] = {}
    hours_by_mech: Dict[str, float] = {}
    owned_igdb_ids: set[int] = set()
    owned_norms: set[str] = set()
    similar_sources: Dict[int, List[Tuple[float, str]]] = {}

    parsed_rows: List[Tuple[sqlite3.Row, List[str], float, float]] = []
    for r in rows:
        hours = float(r["playtime_forever_min"] or 0) / 60.0
        stance = str(r["taste_stance"] or "").strip().lower()
        rating = int(r["user_rating"]) if r["user_rating"] is not None else None
        mechs = _row_mechanics(r)
        weight = _compute_game_taste_weight(hours, stance, rating)
        parsed_rows.append((r, mechs, hours, weight))

        if r["igdb_id"]:
            owned_igdb_ids.add(int(r["igdb_id"]))
        tn = str(r["title_norm"] or steam_hub.norm_title(str(r["title"] or "")))
        if tn:
            owned_norms.add(tn)

        if weight > 0 and (stance == "loved" or (rating is not None and rating >= 4) or hours >= 15.0):
            title = str(r["title"] or "").strip()
            for sid in _safe_json_int_list(r["igdb_similar_json"]):
                similar_sources.setdefault(sid, []).append((weight, title))

        if abs(weight) > 0.01:
            for mid in mechs:
                scores[mid] = scores.get(mid, 0.0) + weight
                if weight > 0:
                    counts[mid] = counts.get(mid, 0) + 1
                    hours_by_mech[mid] = hours_by_mech.get(mid, 0.0) + hours

    # Sort & normalize DNA scores into positive affinity map
    dna_ranking: List[Dict[str, Any]] = []
    for mid, raw_score in sorted(scores.items(), key=lambda kv: kv[1], reverse=True):
        meta = MECHANIC_BY_ID.get(mid)
        if not meta:
            continue
        dna_ranking.append(
            {
                "id": mid,
                "label": meta["label"],
                "bucket": meta["bucket"],
                "score": round(raw_score, 2),
                "game_count": counts.get(mid, 0),
                "total_hours": round(hours_by_mech.get(mid, 0.0), 1),
            }
        )

    max_pos = max((d["score"] for d in dna_ranking if d["score"] > 0), default=1.0)
    dna_norm: Dict[str, float] = {}
    for d in dna_ranking:
        if d["score"] > 0:
            dna_norm[d["id"]] = d["score"] / max_pos
        else:
            dna_norm[d["id"]] = max(-0.5, d["score"] / max_pos)

    return {
        "parsed_rows": parsed_rows,
        "dna_ranking": dna_ranking,
        "dna_norm": dna_norm,
        "owned_igdb_ids": owned_igdb_ids,
        "owned_norms": owned_norms,
        "similar_sources": similar_sources,
    }


def _score_candidate(
    *,
    mechs: List[str],
    want_set: set[str],
    exclude_set: set[str],
    dna_norm: Dict[str, float],
    use_dna_boost: bool,
    similar_hits: List[str],
    critic_score: Optional[float] = None,
) -> Tuple[int, float, List[str], List[str]]:
    mech_set = set(mechs)
    matched = sorted(want_set & mech_set) if want_set else []
    excluded_hits = sorted(exclude_set & mech_set) if exclude_set else []

    if want_set:
        want_ratio = len(matched) / float(len(want_set))
        raw = want_ratio * 70.0
    else:
        raw = 35.0

    dna_val = 0.0
    if use_dna_boost and mechs:
        top_vals = sorted((dna_norm.get(m, 0.0) for m in mechs), reverse=True)[:5]
        avg_dna = sum(top_vals) / float(len(top_vals))
        dna_val = max(-10.0, min(22.0, avg_dna * 22.0))
        raw += dna_val

    if similar_hits:
        raw += min(16.0, len(similar_hits) * 6.0)

    if critic_score is not None:
        try:
            cs = float(critic_score)
            if cs > 0:
                raw += min(8.0, (cs / 100.0) * 8.0)
        except (TypeError, ValueError):
            pass

    if excluded_hits:
        raw -= len(excluded_hits) * 35.0

    match_pct = int(max(0, min(99, round(raw))))
    return match_pct, round(raw, 2), matched, excluded_hits


def _similar_titles_for_igdb_id(igdb_id: Optional[int], similar_sources: Dict[int, List[Tuple[float, str]]]) -> List[str]:
    if not igdb_id:
        return []
    hits = similar_sources.get(int(igdb_id)) or []
    ordered = sorted(hits, key=lambda kv: kv[0], reverse=True)
    seen: set[str] = set()
    out: List[str] = []
    for _, title in ordered:
        if title and title not in seen:
            seen.add(title)
            out.append(title)
        if len(out) >= 3:
            break
    return out


def compute_taste_profile(conn: sqlite3.Connection) -> Dict[str, Any]:
    ctx = _build_taste_context(conn)
    dna_ranking = ctx["dna_ranking"]
    dna_norm = ctx["dna_norm"]
    similar_sources = ctx["similar_sources"]

    # Top backlog gems: unplayed or < 2h played, not bounced
    gems: List[Dict[str, Any]] = []
    for r, mechs, hours, _weight in ctx["parsed_rows"]:
        stance = str(r["taste_stance"] or "").strip().lower()
        status = str(r["status"] or "backlog").strip().lower()
        if stance == "bounced" or status in ("completed", "shelved"):
            continue
        if hours >= 2.0:
            continue
        iid = int(r["igdb_id"]) if r["igdb_id"] else None
        sim_to = _similar_titles_for_igdb_id(iid, similar_sources)
        cscore = r["critic_score"] if r["critic_score"] is not None else r["review_pct"]
        match_pct, raw_score, _, _ = _score_candidate(
            mechs=mechs,
            want_set=set(),
            exclude_set=set(),
            dna_norm=dna_norm,
            use_dna_boost=True,
            similar_hits=sim_to,
            critic_score=cscore,
        )
        if match_pct <= 25 and not sim_to:
            continue
        cover = str(r["cover_image_url"] or r["header_image_url"] or "")
        gems.append(
            {
                "source": "backlog",
                "id": int(r["id"]),
                "igdb_id": iid,
                "steam_appid": int(r["steam_appid"]) if r["steam_appid"] else None,
                "title": str(r["title"] or ""),
                "cover_image_url": cover,
                "header_image_url": str(r["header_image_url"] or ""),
                "status": status,
                "installed": bool(r["installed"]),
                "playtime_hours": round(hours, 1),
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "taste_stance": stance,
                "critic_score": int(cscore) if cscore is not None else None,
                "ttb_normally_hr": r["ttb_normally_hr"],
                "release_year": str(r["release_date"] or "")[:4],
                "match_pct": match_pct,
                "score": raw_score,
                "mechanics": mechs,
                "matched_mechanics": [d["id"] for d in dna_ranking[:8] if d["score"] > 0 and d["id"] in mechs],
                "excluded_hits": [],
                "similar_to": sim_to,
                "summary": str(r["short_description"] or "")[:200],
                "steam_search_url": "",
                "companion_game_id": str(r["companion_game_id"] or ""),
            }
        )
    gems.sort(key=lambda x: (x["score"], x["match_pct"]), reverse=True)

    return {
        "buckets": MECHANIC_BUCKETS,
        "mechanics": PUBLIC_MECHANICS,
        "coverage": _get_coverage(conn),
        "dna_ranking": dna_ranking[:16],
        "top_backlog_gems": gems[:6],
    }


def _igdb_cover_url(cover_obj: Any) -> str:
    if isinstance(cover_obj, dict):
        img_id = str(cover_obj.get("image_id") or "").strip()
        if img_id:
            return f"https://images.igdb.com/igdb/image/upload/t_cover_big/{img_id}.jpg"
    return ""


def _build_igdb_discovery_candidates(
    conn: sqlite3.Connection,
    want_mechanics: List[str],
    similar_sources: Dict[int, List[Tuple[float, str]]],
    owned_igdb_ids: set[int],
    owned_norms: set[str],
) -> Tuple[List[Dict[str, Any]], bool, str]:
    candidates_by_id: Dict[int, Dict[str, Any]] = {}
    used_live = False
    err_msg = ""

    # 1. Seed from top similar_games IDs attached to loved/top-played owned titles
    ranked_similar = sorted(
        (
            (sum(w for w, _ in srcs), sid)
            for sid, srcs in similar_sources.items()
            if sid not in owned_igdb_ids
        ),
        key=lambda kv: kv[0],
        reverse=True,
    )[:60]
    sim_ids = [sid for _, sid in ranked_similar]

    try:
        if sim_ids:
            id_clause = ",".join(str(x) for x in sim_ids)
            q_sim = (
                "fields id,name,cover.image_id,genres.name,themes.name,keywords.name,"
                "player_perspectives.name,game_modes.name,total_rating,first_release_date,summary; "
                f"where id = ({id_clause}) & category = 0; limit 60;"
            )
            res_sim = _igdb_post_games(conn, q_sim)
            if res_sim:
                used_live = True
            for g in res_sim:
                gid = int(g.get("id") or 0)
                if gid > 0:
                    candidates_by_id[gid] = g

        # 2. Reverse-map wanted mechanics to IGDB genre/theme/mode filters
        want_genres: set[int] = set()
        want_themes: set[int] = set()
        want_modes: set[int] = set()
        want_persp: set[int] = set()
        for mid in want_mechanics:
            meta = MECHANIC_BY_ID.get(mid)
            if not meta:
                continue
            want_genres.update(meta.get("igdb_genres") or ())
            want_themes.update(meta.get("igdb_themes") or ())
            want_modes.update(meta.get("igdb_modes") or ())
            want_persp.update(meta.get("igdb_perspectives") or ())

        clauses = ["category = 0", "total_rating >= 70", "total_rating_count >= 15"]
        if want_genres:
            clauses.append(f"genres = ({','.join(str(x) for x in sorted(want_genres))})")
        if want_themes:
            clauses.append(f"themes = ({','.join(str(x) for x in sorted(want_themes))})")
        if want_modes:
            clauses.append(f"game_modes = ({','.join(str(x) for x in sorted(want_modes))})")
        if want_persp:
            clauses.append(f"player_perspectives = ({','.join(str(x) for x in sorted(want_persp))})")

        if want_genres or want_themes or want_modes or want_persp or not sim_ids:
            where_expr = " & ".join(clauses)
            q_filter = (
                "fields id,name,cover.image_id,genres.name,themes.name,keywords.name,"
                "player_perspectives.name,game_modes.name,total_rating,first_release_date,summary; "
                f"where {where_expr}; sort total_rating_count desc; limit 60;"
            )
            res_filter = _igdb_post_games(conn, q_filter)
            if res_filter:
                used_live = True
            for g in res_filter:
                gid = int(g.get("id") or 0)
                if gid > 0:
                    candidates_by_id[gid] = g
    except Exception as exc:
        err_msg = str(exc)[:200]

    filtered: List[Dict[str, Any]] = []
    for gid, g in candidates_by_id.items():
        if gid in owned_igdb_ids:
            continue
        name = str(g.get("name") or "").strip()
        if not name:
            continue
        if steam_hub.norm_title(name) in owned_norms:
            continue
        filtered.append(g)

    return filtered, used_live, err_msg


def discover_by_mechanics(
    conn: sqlite3.Connection,
    *,
    want_mechanics: Sequence[str] = (),
    exclude_mechanics: Sequence[str] = (),
    scope: str = "all",
    unplayed_only: bool = False,
    installed_only: bool = False,
    max_ttb_hr: Optional[float] = None,
    min_rating: int = 0,
    use_dna_boost: bool = True,
    limit: int = 30,
) -> Dict[str, Any]:
    clean_scope = (scope or "all").strip().lower()
    if clean_scope not in ("all", "backlog", "wishlist", "igdb"):
        clean_scope = "all"
    want_list = [m for m in want_mechanics if m in MECHANIC_BY_ID]
    excl_list = [m for m in exclude_mechanics if m in MECHANIC_BY_ID and m not in want_list]
    want_set = set(want_list)
    excl_set = set(excl_list)
    max_limit = max(1, min(100, int(limit or 30)))

    ctx = _build_taste_context(conn)
    dna_norm = ctx["dna_norm"]
    similar_sources = ctx["similar_sources"]

    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {"backlog": 0, "wishlist": 0, "igdb": 0}
    igdb_live_used = False
    igdb_error = ""

    # 1. Local Backlog
    if clean_scope in ("all", "backlog"):
        for r, mechs, hours, _weight in ctx["parsed_rows"]:
            if unplayed_only and hours >= 2.0:
                continue
            if installed_only and not bool(r["installed"]):
                continue
            if max_ttb_hr is not None and r["ttb_normally_hr"] is not None:
                try:
                    if float(r["ttb_normally_hr"]) > float(max_ttb_hr):
                        continue
                except (TypeError, ValueError):
                    pass
            cscore = r["critic_score"] if r["critic_score"] is not None else r["review_pct"]
            if min_rating > 0 and (cscore is None or float(cscore) < float(min_rating)):
                continue

            iid = int(r["igdb_id"]) if r["igdb_id"] else None
            sim_to = _similar_titles_for_igdb_id(iid, similar_sources)
            match_pct, raw_score, matched, excluded_hits = _score_candidate(
                mechs=mechs,
                want_set=want_set,
                exclude_set=excl_set,
                dna_norm=dna_norm,
                use_dna_boost=use_dna_boost,
                similar_hits=sim_to,
                critic_score=cscore,
            )
            if excl_set and excluded_hits:
                continue
            if want_set and not matched:
                continue
            stance = str(r["taste_stance"] or "").strip().lower()
            cover = str(r["cover_image_url"] or r["header_image_url"] or "")
            counts["backlog"] += 1
            results.append(
                {
                    "source": "backlog",
                    "id": int(r["id"]),
                    "igdb_id": iid,
                    "steam_appid": int(r["steam_appid"]) if r["steam_appid"] else None,
                    "title": str(r["title"] or ""),
                    "cover_image_url": cover,
                    "header_image_url": str(r["header_image_url"] or ""),
                    "status": str(r["status"] or "backlog"),
                    "installed": bool(r["installed"]),
                    "playtime_hours": round(hours, 1),
                    "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                    "taste_stance": stance,
                    "critic_score": int(cscore) if cscore is not None else None,
                    "ttb_normally_hr": r["ttb_normally_hr"],
                    "release_year": str(r["release_date"] or "")[:4],
                    "match_pct": match_pct,
                    "score": raw_score,
                    "mechanics": mechs,
                    "matched_mechanics": matched,
                    "excluded_hits": excluded_hits,
                    "similar_to": sim_to,
                    "summary": str(r["short_description"] or "")[:200],
                    "steam_search_url": "",
                    "companion_game_id": str(r["companion_game_id"] or ""),
                }
            )

    # 2. Local Wishlist
    if clean_scope in ("all", "wishlist"):
        wl_rows = conn.execute(
            """
            SELECT steam_appid, title, release_date, review_pct, genres_json, tags_json, header_image_url, notes
            FROM sq_wishlist_items
            """
        ).fetchall()
        for w in wl_rows:
            if installed_only:
                continue
            mechs = derive_game_mechanics(
                genres=_safe_json_list(w["genres_json"]),
                tags=_safe_json_list(w["tags_json"]),
                summary=str(w["notes"] or ""),
            )
            cscore = w["review_pct"]
            if min_rating > 0 and (cscore is None or float(cscore) < float(min_rating)):
                continue
            match_pct, raw_score, matched, excluded_hits = _score_candidate(
                mechs=mechs,
                want_set=want_set,
                exclude_set=excl_set,
                dna_norm=dna_norm,
                use_dna_boost=use_dna_boost,
                similar_hits=[],
                critic_score=cscore,
            )
            if excl_set and excluded_hits:
                continue
            if want_set and not matched:
                continue
            counts["wishlist"] += 1
            results.append(
                {
                    "source": "wishlist",
                    "igdb_id": None,
                    "steam_appid": int(w["steam_appid"]) if w["steam_appid"] else None,
                    "title": str(w["title"] or ""),
                    "cover_image_url": str(w["header_image_url"] or ""),
                    "header_image_url": str(w["header_image_url"] or ""),
                    "status": "wishlist",
                    "installed": False,
                    "playtime_hours": 0.0,
                    "user_rating": None,
                    "taste_stance": "",
                    "critic_score": int(cscore) if cscore is not None else None,
                    "ttb_normally_hr": None,
                    "release_year": str(w["release_date"] or "")[:4],
                    "match_pct": match_pct,
                    "score": raw_score,
                    "mechanics": mechs,
                    "matched_mechanics": matched,
                    "excluded_hits": excluded_hits,
                    "similar_to": [],
                    "summary": str(w["notes"] or "")[:200],
                    "steam_search_url": f"https://store.steampowered.com/app/{int(w['steam_appid'])}/" if w["steam_appid"] else "",
                    "companion_game_id": "",
                }
            )

    # 3. Live IGDB Unowned Discovery
    if clean_scope in ("all", "igdb") and not installed_only:
        igdb_candidates, igdb_live_used, igdb_error = _build_igdb_discovery_candidates(
            conn,
            want_list,
            similar_sources,
            ctx["owned_igdb_ids"],
            ctx["owned_norms"],
        )
        for g in igdb_candidates:
            gid = int(g.get("id") or 0)
            name = str(g.get("name") or "").strip()
            genres = [str(x.get("name")).strip() for x in (g.get("genres") or []) if isinstance(x, dict) and x.get("name")]
            themes = [str(x.get("name")).strip() for x in (g.get("themes") or []) if isinstance(x, dict) and x.get("name")]
            kws = [str(x.get("name")).strip() for x in (g.get("keywords") or []) if isinstance(x, dict) and x.get("name")]
            persp = [str(x.get("name")).strip() for x in (g.get("player_perspectives") or []) if isinstance(x, dict) and x.get("name")]
            modes = [str(x.get("name")).strip() for x in (g.get("game_modes") or []) if isinstance(x, dict) and x.get("name")]
            summary = str(g.get("summary") or "").strip()
            mechs = derive_game_mechanics(
                genres=genres,
                keywords=kws,
                themes=themes,
                perspectives=persp,
                game_modes=modes,
                summary=summary,
            )
            cscore = g.get("total_rating")
            if min_rating > 0 and (cscore is None or float(cscore) < float(min_rating)):
                continue
            sim_to = _similar_titles_for_igdb_id(gid, similar_sources)
            match_pct, raw_score, matched, excluded_hits = _score_candidate(
                mechs=mechs,
                want_set=want_set,
                exclude_set=excl_set,
                dna_norm=dna_norm,
                use_dna_boost=use_dna_boost,
                similar_hits=sim_to,
                critic_score=cscore,
            )
            if excl_set and excluded_hits:
                continue
            if want_set and not matched:
                continue
            rel_year = ""
            frd = g.get("first_release_date")
            if isinstance(frd, (int, float)) and frd > 0:
                try:
                    rel_year = str(time.gmtime(int(frd)).tm_year)
                except Exception:
                    rel_year = ""
            counts["igdb"] += 1
            results.append(
                {
                    "source": "igdb",
                    "igdb_id": gid,
                    "steam_appid": None,
                    "title": name,
                    "cover_image_url": _igdb_cover_url(g.get("cover")),
                    "header_image_url": "",
                    "status": "",
                    "installed": False,
                    "playtime_hours": 0.0,
                    "user_rating": None,
                    "taste_stance": "",
                    "critic_score": int(round(float(cscore))) if cscore is not None else None,
                    "ttb_normally_hr": None,
                    "release_year": rel_year,
                    "match_pct": match_pct,
                    "score": raw_score,
                    "mechanics": mechs,
                    "matched_mechanics": matched,
                    "excluded_hits": excluded_hits,
                    "similar_to": sim_to,
                    "summary": summary[:200],
                    "steam_search_url": f"https://store.steampowered.com/search/?term={quote_plus(name)}",
                    "companion_game_id": "",
                }
            )

    results.sort(key=lambda x: (x["score"], x["match_pct"], x.get("critic_score") or 0), reverse=True)
    return {
        "results": results[:max_limit],
        "counts": counts,
        "igdb_live_used": igdb_live_used,
        "igdb_error": igdb_error,
    }
