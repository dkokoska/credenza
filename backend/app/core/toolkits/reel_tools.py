from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from ...apps.reel.db import (
    add_to_queue,
    clear_queue,
    get_public_status,
    get_reel_connection,
    list_channels,
    list_folders,
    list_queue,
    list_saved_briefs,
    query_feed_videos,
    remove_from_queue,
)
from ...apps.reel.extras import generate_video_ai_brief, get_transcript_and_chapters
from ...apps.reel.youtube_client import get_video_detail, search_youtube
from ..agent_runtime import SamplePromptSpec, add_action_card

REEL_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_reel_inbox",
        "description": "Read the user's chronological Reel YouTube subscription inbox with folder, unwatched, and Shorts filters.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "folder": {"type": "STRING", "description": "Optional folder name, 'credenza', or 'unfiled'."},
                "unwatched_only": {"type": "BOOLEAN", "description": "Default true."},
                "hide_shorts": {"type": "BOOLEAN", "description": "Default true."},
                "query": {"type": "STRING", "description": "Optional keyword filter across video title/channel/description."},
                "limit": {"type": "INTEGER", "description": "Max videos to return (default 15)."},
            },
        },
    },
    {
        "name": "search_reel_youtube",
        "description": "Search YouTube live using the user's configured YouTube Data API v3 key or OAuth token.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Search query."},
                "search_type": {"type": "STRING", "description": "'video' (default), 'channel', or 'playlist'."},
                "order": {"type": "STRING", "description": "'relevance', 'date', or 'viewCount'."},
                "duration": {"type": "STRING", "description": "'any', 'short', 'medium', or 'long'."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_reel_video_transcript_or_brief",
        "description": "Fetch a video's cached AI Brief, generate a new on-demand AI Brief, or pull transcript excerpts for a YouTube video ID.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "video_id": {"type": "STRING", "description": "11-character YouTube video ID."},
                "mode": {"type": "STRING", "description": "'brief' (default), 'transcript', or 'saved_briefs'."},
            },
        },
    },
    {
        "name": "manage_reel_queue",
        "description": "Inspect, add to, remove from, or clear the user's Reel Up Next queue.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "'list', 'add', 'remove', or 'clear'."},
                "video_id": {"type": "STRING", "description": "YouTube video ID (required for add/remove)."},
                "title": {"type": "STRING", "description": "Optional title when adding."},
                "channel_title": {"type": "STRING", "description": "Optional channel name when adding."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "list_reel_channels_and_folders",
        "description": "List subscribed Reel YouTube channels, custom folders, quota status, and OAuth sync status.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

REEL_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="reel_inbox_digest",
        tag="Inbox",
        level="Beginner",
        title="Digest My Unwatched Videos",
        what_you_learn="Scans your latest unwatched YouTube uploads across custom folders (Shorts hidden).",
        prompt="Look at my unwatched Reel inbox right now (skip Shorts) and pick the top 3 videos most worth watching tonight, with a one-sentence reason for each.",
    ),
    SamplePromptSpec(
        id="reel_build_queue",
        tag="Queue",
        level="Intermediate",
        title="Build a 60-Minute Evening Queue",
        what_you_learn="Combines runtime metadata with your Reel queue tool to curate a watch session.",
        prompt="Find unwatched videos from my Reel inbox that total around 45 to 75 minutes, explain the lineup, and add the best 2 or 3 to my Up Next queue.",
    ),
    SamplePromptSpec(
        id="reel_search_deep_dive",
        tag="Search",
        level="Beginner",
        title="Search Long-Form Deep Dives",
        what_you_learn="Runs a filtered YouTube Data API search for high-signal long-form explainers.",
        prompt="Search YouTube for recent long-form videos about local LLM inference optimization and recommend the best 3 to queue.",
    ),
    SamplePromptSpec(
        id="reel_brief_triage",
        tag="AI Brief",
        level="Intermediate",
        title="Summarize Saved Briefs & Library",
        what_you_learn="Reads cached Reel AI Briefs so you can review insights without re-watching.",
        prompt="List my saved Reel AI Briefs and summarize the most useful takeaways across them.",
    ),
    SamplePromptSpec(
        id="reel_channel_audit",
        tag="Channels",
        level="Beginner",
        title="Audit My Folders & Quota",
        what_you_learn="Inspects synced YouTube subscriptions, unfiled channels, and daily API quota.",
        prompt="Show me my Reel channel folders, how many channels are unfiled, and how much YouTube API quota I have left today.",
    ),
]


def _exec_reel_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    del conn  # Reel uses its own dedicated reel.db
    rconn = get_reel_connection()
    try:
        if fn == "get_reel_inbox":
            folder_name = str(args.get("folder") or "").strip().lower()
            folder_id = None
            if folder_name in ("credenza", "unfiled"):
                folder_id = folder_name
            elif folder_name:
                for f in list_folders(rconn):
                    if f["name"].lower() == folder_name:
                        folder_id = str(f["id"])
                        break
            unwatched_only = bool(args.get("unwatched_only", True))
            hide_shorts = bool(args.get("hide_shorts", True))
            q = str(args.get("query") or "").strip()
            limit = max(1, min(int(args.get("limit") or 15), 30))
            items, total = query_feed_videos(
                rconn,
                folder_id=folder_id,
                unwatched_only=unwatched_only,
                hide_shorts=hide_shorts,
                search_q=q,
                limit=limit,
            )
            for it in items[:4]:
                add_action_card(
                    cards,
                    {
                        "id": f"reel:{it['video_id']}",
                        "title": it["title"],
                        "subtitle": it.get("channel_title") or "YouTube",
                        "badge": it.get("folder_name") or ("unwatched" if not it.get("watched") else "watched"),
                        "action_hash": f"#/reel/watch/{it['video_id']}",
                    },
                )
            summary = f"Found {len(items)} of {total} inbox videos."
            return {"total": total, "videos": items}, summary

        if fn == "search_reel_youtube":
            q = str(args.get("query") or "").strip()
            if not q:
                return {"error": "query is required"}, "Missing search query."
            res = search_youtube(
                rconn,
                q,
                search_type=str(args.get("search_type") or "video"),
                order=str(args.get("order") or "relevance"),
                duration=str(args.get("duration") or "any"),
                max_results=10,
            )
            for it in res.get("items", [])[:4]:
                if it["kind"] == "video":
                    add_action_card(
                        cards,
                        {
                            "id": f"reel:{it['id']}",
                            "title": it["title"],
                            "subtitle": it.get("channel_title") or "YouTube",
                            "badge": "search",
                            "action_hash": f"#/reel/watch/{it['id']}",
                        },
                    )
            return res, f"YouTube search returned {len(res.get('items', []))} results for '{q}'."

        if fn == "get_reel_video_transcript_or_brief":
            mode = str(args.get("mode") or "brief").strip().lower()
            vid = str(args.get("video_id") or "").strip()
            if mode == "saved_briefs" or (not vid and mode == "brief"):
                briefs = list_saved_briefs(rconn, limit=12)
                return {"briefs": briefs}, f"Loaded {len(briefs)} saved AI briefs."
            if not vid:
                return {"error": "video_id is required"}, "video_id is required."
            if mode == "transcript":
                tr = get_transcript_and_chapters(rconn, vid)
                segs = tr.get("segments") or []
                excerpt = " ".join(s.get("text", "") for s in segs[:120])
                return (
                    {
                        "video_id": vid,
                        "available": tr.get("available"),
                        "chapters": tr.get("chapters", []),
                        "excerpt": excerpt[:6000],
                    },
                    f"Transcript loaded ({len(segs)} segments)." if tr.get("available") else "Transcript unavailable.",
                )
            brief = generate_video_ai_brief(rconn, vid, force=False)
            add_action_card(
                cards,
                {
                    "id": f"reel-brief:{vid}",
                    "title": brief["title"],
                    "subtitle": brief.get("channel_title") or "YouTube",
                    "badge": "AI Brief",
                    "action_hash": f"#/reel/watch/{vid}",
                },
            )
            return brief, f"Prepared AI Brief for '{brief['title']}'."

        if fn == "manage_reel_queue":
            action = str(args.get("action") or "list").strip().lower()
            if action == "add":
                vid = str(args.get("video_id") or "").strip()
                if not vid:
                    return {"error": "video_id is required"}, "Missing video_id."
                title = str(args.get("title") or "").strip()
                ch_title = str(args.get("channel_title") or "").strip()
                dur = None
                thumb = None
                ch_id = None
                if not title:
                    detail = get_video_detail(rconn, vid)
                    title = detail["title"]
                    ch_title = ch_title or detail.get("channel_title") or "YouTube"
                    ch_id = detail.get("channel_id")
                    dur = detail.get("duration_sec")
                    thumb = detail.get("thumbnail_url")
                item = add_to_queue(
                    rconn,
                    video_id=vid,
                    title=title,
                    channel_id=ch_id,
                    channel_title=ch_title or "YouTube",
                    thumbnail_url=thumb,
                    duration_sec=dur,
                )
                add_action_card(
                    cards,
                    {
                        "id": f"reel-q:{vid}",
                        "title": item["title"],
                        "subtitle": item.get("channel_title") or "YouTube",
                        "badge": "Queued",
                        "action_hash": f"#/reel/watch/{vid}",
                    },
                )
                return {"item": item, "queue": list_queue(rconn)}, f"Added '{item['title']}' to Reel queue."
            if action == "remove":
                vid = str(args.get("video_id") or "").strip()
                ok = remove_from_queue(rconn, vid)
                return {"removed": ok, "queue": list_queue(rconn)}, ("Removed from queue." if ok else "Video not in queue.")
            if action == "clear":
                cnt = clear_queue(rconn)
                return {"cleared": cnt}, f"Cleared {cnt} videos from Reel queue."
            q_items = list_queue(rconn)
            return {"queue": q_items}, f"Reel queue has {len(q_items)} videos."

        if fn == "list_reel_channels_and_folders":
            status = get_public_status(rconn)
            folders = list_folders(rconn)
            channels = list_channels(rconn)
            unfiled = sum(1 for c in channels if not c.get("folder_id"))
            return (
                {"status": status, "folders": folders, "channels": channels, "unfiled_count": unfiled},
                f"{len(channels)} channels, {len(folders)} folders ({unfiled} unfiled). Quota {status['quota_used_today']}/{status['quota_daily_limit']}.",
            )

        return {"error": f"Unknown tool {fn}"}, f"Unknown Reel tool: {fn}"
    except Exception as exc:
        return {"error": str(exc)}, f"Reel tool error: {exc}"
    finally:
        rconn.close()
