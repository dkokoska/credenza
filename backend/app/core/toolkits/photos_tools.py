from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Tuple

from ..agent_runtime import SamplePromptSpec, add_action_card

PHOTOS_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_darkroom_library_overview",
        "description": "Get Darkroom photo/video vault stats (total items, RAWs, videos, favorites, edits, creations, geotagged count, On This Day count) and album list.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "search_photos_archive",
        "description": "Search Darkroom photos/videos by keyword (FTS across filename, location, tags, AI caption, OCR text), year_month ('2026-12'), favorites_only, or min_rating.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Optional search text e.g. 'Chicago', 'receipt', 'sunset', 'golden retriever'."},
                "year_month": {"type": "STRING", "description": "Optional YYYY-MM filter."},
                "favorites_only": {"type": "BOOLEAN", "description": "Filter starred favorites."},
                "min_rating": {"type": "INTEGER", "description": "Minimum 1-5 star rating."},
                "limit": {"type": "INTEGER", "description": "Max items (default 15)."},
            },
        },
    },
    {
        "name": "get_on_this_day_memories",
        "description": "Return historical Darkroom photos captured on today's calendar month & day across past years.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "list_duplicate_and_burst_stacks",
        "description": "Inspect exact SHA-256 duplicates and perceptual dHash burst stacks with sharpness-based recommended keepers.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "create_or_populate_photo_album",
        "description": "Create a Darkroom album (or add matching photo_ids to an existing album).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "name": {"type": "STRING", "description": "Album title."},
                "description": {"type": "STRING", "description": "Optional description."},
                "photo_ids": {"type": "ARRAY", "items": {"type": "INTEGER"}, "description": "Photo IDs to add."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "build_parlor_game_from_photos",
        "description": "Turn Darkroom photos or an album into a playable 2-device Parlor Trivia or Picture Crossword pack.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_type": {"type": "STRING", "description": "'trivia' or 'crossword'."},
                "title": {"type": "STRING", "description": "Pack title e.g. '2026 Family Memories'."},
                "album_id": {"type": "INTEGER", "description": "Optional Darkroom album ID."},
            },
            "required": ["game_type", "title"],
        },
    },
]

PHOTOS_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="photos_overview",
        tag="VAULT",
        level="Quick",
        title="Vault Overview",
        what_you_learn="Summarizes vault stats and albums.",
        prompt="Give me a breakdown of my Darkroom library, albums, RAW/video counts, and storage usage.",
    ),
    SamplePromptSpec(
        id="photos_otd",
        tag="MEMORY",
        level="Quick",
        title="On This Day",
        what_you_learn="Surfaces historical memories for today's date.",
        prompt="Show me 'On This Day' photo memories captured on this calendar date in past years.",
    ),
    SamplePromptSpec(
        id="photos_dups",
        tag="CULL",
        level="Quick",
        title="Burst & Dupes Audit",
        what_you_learn="Reports exact SHA-256 & perceptual burst stacks.",
        prompt="How many exact duplicates or blurry burst stacks can I clean up in Darkroom right now?",
    ),
    SamplePromptSpec(
        id="photos_search",
        tag="SEARCH",
        level="Tool",
        title="Search Archive & OCR",
        what_you_learn="Queries FTS5 captions, OCR text, and EXIF location.",
        prompt="Search my archive for photos with 'Chicago' or tagged favorites with 4+ stars.",
    ),
    SamplePromptSpec(
        id="photos_parlor",
        tag="PARLOR",
        level="Action",
        title="Create Family Trivia",
        what_you_learn="Mutating tool: builds a playable Parlor pack.",
        prompt="Turn my top favorite Darkroom photos into a Parlor Trivia couch game pack called 'Favorite Moments'.",
    ),
    SamplePromptSpec(
        id="photos_curate",
        tag="ALBUM",
        level="Action",
        title="Curate Best Shots",
        what_you_learn="Mutating tool: creates a curated album.",
        prompt="Find my 5-star or favorite photos and group them into an album named 'Best of Archive'.",
    ),
]


def _exec_photos_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    from ...apps.photos.db import (
        get_photos_connection,
        list_albums as sq_list_albums,
        resolve_photos_root,
        row_to_photo_item,
    )
    from ...apps.photos.indexer import find_duplicate_and_burst_groups
    from ...apps.photos.integrations import build_parlor_pack_from_photos

    active_root, _ = resolve_photos_root(conn)
    pconn = get_photos_connection(active_root)
    try:
        if fn == "get_darkroom_library_overview":
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            row = pconn.execute(
                """
                SELECT
                    COUNT(CASE WHEN trashed = 0 THEN 1 END) AS total,
                    COUNT(CASE WHEN trashed = 0 AND media_type = 'raw' THEN 1 END) AS raws,
                    COUNT(CASE WHEN trashed = 0 AND media_type = 'video' THEN 1 END) AS videos,
                    COUNT(CASE WHEN trashed = 0 AND favorite = 1 THEN 1 END) AS favs,
                    COUNT(CASE WHEN trashed = 0 AND has_edits = 1 THEN 1 END) AS edits,
                    COUNT(CASE WHEN trashed = 0 AND month_day = ? THEN 1 END) AS otd,
                    COALESCE(SUM(CASE WHEN trashed = 0 THEN file_size ELSE 0 END), 0) AS bytes
                FROM photos
                """,
                (today_md,),
            ).fetchone()
            albs = sq_list_albums(pconn)
            add_action_card(
                cards,
                {
                    "id": "darkroom-timeline",
                    "title": f"Darkroom Vault · {int(row['total'] or 0)} items",
                    "subtitle": f"{active_root} · {int(row['favs'] or 0)} favorites · {len(albs)} albums",
                    "badge": "Darkroom",
                    "action_hash": "#/photos/timeline",
                },
            )
            return {
                "active_root": str(active_root),
                "total": int(row["total"] or 0),
                "raws": int(row["raws"] or 0),
                "videos": int(row["videos"] or 0),
                "favorites": int(row["favs"] or 0),
                "edited": int(row["edits"] or 0),
                "on_this_day": int(row["otd"] or 0),
                "total_mb": round(float(row["bytes"] or 0) / (1024.0 * 1024.0), 2),
                "albums": albs[:15],
            }, f"Loaded Darkroom overview ({int(row['total'] or 0)} items)"

        if fn == "search_photos_archive":
            q = str(args.get("query") or "").strip()
            ym = str(args.get("year_month") or "").strip()
            fav = bool(args.get("favorites_only", False))
            min_r = int(args.get("min_rating") or 0)
            lim = max(1, min(30, int(args.get("limit") or 15)))
            joins: List[str] = []
            where = ["p.trashed = 0"]
            params: List[Any] = []
            if q:
                joins.append("JOIN photos_fts fts ON fts.rowid = p.id")
                where.append("photos_fts MATCH ?")
                params.append(" ".join(f"{tok}*" for tok in q.split()[:6] if tok.isalnum()))
            if ym:
                where.append("p.year_month = ?")
                params.append(ym)
            if fav:
                where.append("p.favorite = 1")
            if min_r > 0:
                where.append("p.rating >= ?")
                params.append(min_r)
            rows = pconn.execute(
                f"SELECT p.* FROM photos p {' '.join(joins)} WHERE {' AND '.join(where)} ORDER BY p.captured_at DESC LIMIT ?",
                [*params, lim],
            ).fetchall()
            items = [row_to_photo_item(r) for r in rows]
            if items:
                add_action_card(
                    cards,
                    {
                        "id": "darkroom-search",
                        "title": f"Darkroom Search ({len(items)} matches)",
                        "subtitle": q or ym or "Archive filter",
                        "badge": "Timeline",
                        "action_hash": "#/photos/timeline",
                    },
                )
            return {
                "count": len(items),
                "items": [
                    {
                        "id": it["id"],
                        "filename": it["filename"],
                        "captured_date": it["captured_date"],
                        "location_label": it["location_label"],
                        "rating": it["rating"],
                        "favorite": it["favorite"],
                        "ai_caption": it["ai_caption"],
                    }
                    for it in items
                ],
            }, f"Found {len(items)} Darkroom item(s)"

        if fn == "get_on_this_day_memories":
            today_md = datetime.now(timezone.utc).strftime("%m-%d")
            rows = pconn.execute(
                "SELECT * FROM photos WHERE trashed = 0 AND month_day = ? ORDER BY captured_at DESC LIMIT 20",
                (today_md,),
            ).fetchall()
            items = [row_to_photo_item(r) for r in rows]
            if items:
                add_action_card(
                    cards,
                    {
                        "id": "darkroom-otd",
                        "title": f"On This Day ({len(items)} memories)",
                        "subtitle": f"Calendar date {today_md}",
                        "badge": "Memory",
                        "action_hash": "#/photos/timeline?on_this_day=1",
                    },
                )
            return {
                "month_day": today_md,
                "count": len(items),
                "items": [
                    {
                        "id": it["id"],
                        "filename": it["filename"],
                        "captured_date": it["captured_date"],
                        "location_label": it["location_label"],
                    }
                    for it in items
                ],
            }, f"Loaded {len(items)} On This Day photo(s)"

        if fn == "list_duplicate_and_burst_stacks":
            dups = find_duplicate_and_burst_groups(pconn)
            add_action_card(
                cards,
                {
                    "id": "darkroom-cull",
                    "title": f"Duplicate & Burst Stacks ({dups['total_reclaimable_items']} reclaimable)",
                    "subtitle": f"{len(dups['exact_groups'])} exact · {len(dups['burst_groups'])} perceptual bursts",
                    "badge": "Cull",
                    "action_hash": "#/photos/cull",
                },
            )
            return {
                "exact_group_count": len(dups["exact_groups"]),
                "burst_group_count": len(dups["burst_groups"]),
                "total_reclaimable_items": dups["total_reclaimable_items"],
            }, f"{dups['total_reclaimable_items']} reclaimable duplicate/burst shots"

        if fn == "create_or_populate_photo_album":
            name = str(args.get("name") or "").strip()
            if not name:
                raise ValueError("Album name is required.")
            desc = str(args.get("description") or "").strip()
            pids = [int(x) for x in (args.get("photo_ids") or []) if int(x) > 0]
            now_iso = datetime.now(timezone.utc).isoformat()
            ex = pconn.execute("SELECT id FROM photo_albums WHERE name = ?", (name,)).fetchone()
            if ex is None:
                cur = pconn.execute(
                    "INSERT INTO photo_albums (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (name, desc, now_iso, now_iso),
                )
                aid = int(cur.lastrowid)
            else:
                aid = int(ex["id"])
            for idx, pid in enumerate(pids):
                pconn.execute(
                    "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, ?, ?)",
                    (aid, pid, idx, now_iso),
                )
            pconn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, aid))
            pconn.commit()
            add_action_card(
                cards,
                {
                    "id": f"darkroom-album-{aid}",
                    "title": f"Album Ready: {name}",
                    "subtitle": f"Added {len(pids)} item(s)",
                    "badge": "Album",
                    "action_hash": "#/photos/albums",
                },
            )
            return {"album_id": aid, "name": name, "added": len(pids)}, f"Updated album '{name}'"

        if fn == "build_parlor_game_from_photos":
            res = build_parlor_pack_from_photos(
                conn,
                active_root,
                game_type=str(args.get("game_type") or "trivia"),
                title=str(args.get("title") or "Family Photo Pack"),
                album_id=int(args["album_id"]) if args.get("album_id") is not None else None,
            )
            add_action_card(
                cards,
                {
                    "id": f"darkroom-parlor-{res['puzzle_id']}",
                    "title": f"Parlor Pack: {res['title']}",
                    "subtitle": f"{res['item_count']} items · Launch 2-device play",
                    "badge": "Play",
                    "action_hash": res["launch_hash"],
                },
            )
            return res, f"Created Parlor pack '{res['title']}'"

        raise ValueError(f"Unknown Darkroom tool '{fn}'")
    finally:
        pconn.close()
