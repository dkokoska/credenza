from __future__ import annotations

from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Tuple

from ...apps.watchroom.catalog import discover_catalog, search_catalog
from ...apps.watchroom.sports import get_league_scoreboard, get_my_teams_slate, list_favorite_teams
from ..agent_runtime import SamplePromptSpec, add_action_card

WATCHROOM_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_streaming_titles",
        "description": "Search movies and TV shows by title across TMDB / TVMaze.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Movie or TV series name."},
                "media_type": {"type": "STRING", "description": "'all', 'movie', or 'tv'."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "discover_on_my_services",
        "description": "Discover trending/top-rated movies or shows available on the user's enabled US streaming subscriptions.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "media_type": {"type": "STRING", "description": "'all', 'movie', or 'tv'."},
                "service": {"type": "STRING", "description": "'all' or service id e.g. 'netflix', 'max', 'hulu', 'prime', 'appletv', 'disney', 'peacock', 'paramount'."},
                "genre": {"type": "STRING", "description": "Optional genre name e.g. 'Thriller', 'Comedy', 'Sci-Fi', 'Drama'."},
            },
        },
    },
    {
        "name": "get_watch_queue",
        "description": "Read the user's current Tube queue (Up Next, Want to Watch, Completed ratings & notes).",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "add_title_to_queue",
        "description": "Add a movie or TV series into the user's Tube queue.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "title": {"type": "STRING"},
                "media_type": {"type": "STRING", "description": "'movie' or 'tv'."},
                "status": {"type": "STRING", "description": "'want' or 'watching'."},
                "notes": {"type": "STRING"},
            },
            "required": ["title", "media_type"],
        },
    },
    {
        "name": "get_live_sports_and_favorites",
        "description": "Check tonight's live/upcoming ESPN games for the user's favorite teams or a specific league scoreboard (MLB, NHL, NFL, NCAA, IndyCar) with streaming service tags.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "league": {"type": "STRING", "description": "'my_teams' (default), 'all', 'nhl', 'mlb', 'nfl', 'ncaafb', 'ncaabb', 'indycar'."},
            },
        },
    },
    {
        "name": "list_living_room_tv_devices",
        "description": "List paired Fire TV & Google TV Streamer devices saved in Tube.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

WATCHROOM_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="movie_tonight",
        tag="Movie Night",
        level="Beginner",
        title="Pick & Queue a Movie for Tonight",
        what_you_learn="Checks your enabled streaming services + queue history and adds a top match.",
        prompt="Discover top-rated thriller or mystery movies currently streaming on my enabled services, compare them against my Tube queue so we don't repeat anything, and recommend the best 3 picks.",
    ),
    SamplePromptSpec(
        id="sports_tonight",
        tag="Live Sports",
        level="Beginner",
        title="What Games Are On Tonight & Where to Stream?",
        what_you_learn="Pulls live ESPN schedules for your favorite teams mapped to your subscriptions.",
        prompt="Check live and upcoming games for my favorite sports teams plus today's top national matchups, and tell me exact start times and which streaming apps carry them.",
    ),
    SamplePromptSpec(
        id="binge_series",
        tag="TV Series",
        level="Intermediate",
        title="Recommend a Weekend Sci-Fi / Drama Binge",
        what_you_learn="Searches streaming catalogs and ranks acclaimed series on your active subscriptions.",
        prompt="Find top sci-fi or prestige drama series on my subscribed streaming platforms that pair well with Severance or Andor, and summarize episode counts and ratings.",
    ),
    SamplePromptSpec(
        id="queue_triage",
        tag="Backlog",
        level="Beginner",
        title="Triage My Watchlist Queue",
        what_you_learn="Organizes your saved movies/shows by mood and runtime so choosing takes 10 seconds.",
        prompt="Inspect everything sitting in my Tube queue right now and group it into: (1) Quick Tonight Watches, (2) Weekend Binges, and (3) Hidden Gems I haven't started yet.",
    ),
    SamplePromptSpec(
        id="search_and_queue",
        tag="Action",
        level="Intermediate",
        title="Find a Title & Add It to My Queue",
        what_you_learn="Searches TMDB/TVMaze metadata and saves a title directly to Tube.",
        prompt="Search for 'Severance' and 'Fallout', summarize where each streams and how they're rated, and add the one not yet in my queue as 'want' to watch.",
    ),
    SamplePromptSpec(
        id="tv_setup_check",
        tag="Living Room",
        level="Beginner",
        title="Check Paired Living Room TVs & Active Apps",
        what_you_learn="Audits saved Fire TV / Google TV Streamer devices alongside your active services.",
        prompt="List my paired living room TV devices and suggest the best live sports or new releases to launch tonight.",
    ),
]


def _exec_watchroom_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    if fn == "search_streaming_titles":
        q = str(args.get("query") or "").strip()
        mt = str(args.get("media_type") or "all").strip()
        res = search_catalog(conn, q=q, media_type=mt)
        items = (res.get("items") or [])[:12]
        for it in items[:4]:
            add_action_card(
                cards,
                {
                    "id": f"wr-{it.get('external_id') or it.get('title')}",
                    "title": str(it.get("title") or "Title"),
                    "subtitle": f"{str(it.get('media_type') or '').upper()} · {it.get('year') or ''} · ★{it.get('rating') or '—'}",
                    "badge": str(it.get("source") or "Catalog"),
                    "action_hash": "#/watchroom/discover",
                },
            )
        return {"count": len(items), "items": items}, f"Found {len(items)} title(s) matching '{q}'"

    if fn == "discover_on_my_services":
        mt = str(args.get("media_type") or "all").strip()
        svc = str(args.get("service") or "all").strip()
        genre = str(args.get("genre") or "").strip()
        res = discover_catalog(conn, media_type=mt, service=svc, genre=genre, page=1, force=False)
        items = (res.get("items") or [])[:15]
        for it in items[:4]:
            add_action_card(
                cards,
                {
                    "id": f"disc-{it.get('external_id') or it.get('title')}",
                    "title": str(it.get("title") or "Title"),
                    "subtitle": f"{', '.join((it.get('services') or [])[:3]) or 'Streaming'} · ★{it.get('rating') or '—'}",
                    "badge": str(it.get("media_type") or "tv").upper(),
                    "action_hash": "#/watchroom/discover",
                },
            )
        return {"mode": res.get("catalog_mode"), "count": len(items), "items": items}, f"Discovered {len(items)} streaming titles"

    if fn == "get_watch_queue":
        rows = conn.execute("SELECT * FROM watchroom_queue ORDER BY updated_at DESC LIMIT 40").fetchall()
        items = [dict(r) for r in rows]
        return {"count": len(items), "queue": items}, f"Loaded {len(items)} queued title(s)"

    if fn == "add_title_to_queue":
        title = str(args.get("title") or "").strip()
        mt = str(args.get("media_type") or "tv").strip().lower()
        status = str(args.get("status") or "want").strip().lower()
        notes = str(args.get("notes") or "").strip()
        if not title:
            raise ValueError("title is required.")
        ext_id = f"agent-{abs(hash(title.lower() + mt)) % 10000000}"
        try:
            hit = search_catalog(conn, q=title, media_type=mt).get("items") or []
            if hit:
                best = hit[0]
                ext_id = str(best.get("external_id") or ext_id)
                mt = str(best.get("media_type") or mt)
                title = str(best.get("title") or title)
        except Exception:
            pass
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO watchroom_queue (source, media_type, external_id, title, status, notes, updated_at)
            VALUES ('agent', ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source, media_type, external_id) DO UPDATE SET
              status = excluded.status,
              notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE watchroom_queue.notes END,
              updated_at = excluded.updated_at
            """,
            (mt, ext_id, title, status, notes, now),
        )
        conn.commit()
        add_action_card(
            cards,
            {
                "id": f"q-{ext_id}",
                "title": title,
                "subtitle": f"Added to Tube Queue ({status})",
                "badge": "Queued",
                "action_hash": "#/watchroom/queue",
            },
        )
        return {"title": title, "media_type": mt, "status": status}, f"Queued '{title}' ({mt})"

    if fn == "get_live_sports_and_favorites":
        lg = str(args.get("league") or "my_teams").strip().lower()
        favs = list_favorite_teams(conn)
        if lg == "my_teams":
            slate = get_my_teams_slate(conn, force=False)
            return {"favorites": favs, "slate": slate}, f"Loaded slate for {len(favs)} favorite team(s)"
        sb = get_league_scoreboard(conn, league=lg, force=False)
        return {"favorites": favs, "scoreboard": sb}, f"Loaded ESPN {lg.upper()} scoreboard"

    if fn == "list_living_room_tv_devices":
        devs = conn.execute("SELECT id, name, device_type, host, port, is_default, last_connected_at FROM watchroom_tv_devices").fetchall()
        subs = conn.execute("SELECT service_id, display_name, enabled FROM watchroom_subscriptions WHERE enabled = 1").fetchall()
        return {
            "devices": [dict(d) for d in devs],
            "enabled_subscriptions": [dict(s) for s in subs],
        }, f"Listed {len(devs)} TV device(s) & {len(subs)} active service(s)"

    raise ValueError(f"Unknown Tube Agent tool '{fn}'.")
