from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.curated_lists import build_curated_advice_context
from ...core.llm import DEFAULT_GEMINI_MODEL, _str_list, call_gemini_json, require_gemini_key
from .catalog import discover_catalog, get_title_detail, list_queue, list_subscriptions
from .services import SERVICE_BY_ID


def generate_title_brief(
    conn: sqlite3.Connection,
    source: str,
    media_type: str,
    item_id: str,
    force: bool = False,
) -> Dict[str, Any]:
    cache_key = f"title:{source}:{media_type}:{item_id}"
    if not force:
        row = conn.execute(
            "SELECT payload_json, model, generated_at FROM watchroom_ai_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if row:
            try:
                payload = json.loads(row["payload_json"])
                payload["model"] = row["model"]
                payload["generated_at"] = row["generated_at"]
                payload["cached"] = True
                return payload
            except Exception:
                pass

    api_key = require_gemini_key(conn)
    detail = get_title_detail(conn, source, media_type, item_id)
    cast_names = ", ".join(c["name"] for c in detail.get("cast", [])[:6])
    services_str = ", ".join(
        SERVICE_BY_ID[s]["name"] for s in detail.get("included_services", []) if s in SERVICE_BY_ID
    ) or ", ".join(detail.get("other_providers", [])) or "Unknown"

    prompt = (
        "You are a sharp TV & Film curator helping decide whether to watch a title.\n"
        f"Title: {detail['title']} ({detail.get('year') or 'n/a'}, {detail['media_type'].upper()})\n"
        f"Genres: {', '.join(detail.get('genres') or []) or 'General'}\n"
        f"Rating: {detail.get('rating')}/10 | Runtime: {detail.get('runtime') or 'n/a'} min\n"
        f"Available on user's subs: {services_str}\n"
        f"Cast: {cast_names or 'n/a'}\n"
        f"Overview: {detail.get('overview') or 'No overview available.'}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "one_line_hook": punchy 8-14 word spoiler-free hook\n'
        '- "spoiler_free_pitch": crisp 2-3 sentence pitch covering tone, premise, and why it works (zero spoilers)\n'
        '- "vibe_tags": array of 3-5 short mood/style tags (e.g. "Slow-burn thriller", "Dark humor")\n'
        '- "watch_if": array of 2-3 concise bullet points on who will love this\n'
        '- "skip_if": array of 1-2 concise caveats or dealbreakers\n'
        '- "binge_profile": short commitment note (e.g. "Tight 8-episode weekend binge" or "2h10m standalone watch")\n'
        '- "similar_vibes": array of 2-3 comparable well-known shows or films\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.35, timeout=45)
    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "cache_key": cache_key,
        "title": detail["title"],
        "one_line_hook": str(parsed.get("one_line_hook") or detail["title"]).strip(),
        "spoiler_free_pitch": str(parsed.get("spoiler_free_pitch") or "").strip(),
        "vibe_tags": _str_list(parsed.get("vibe_tags"), 5),
        "watch_if": _str_list(parsed.get("watch_if"), 3),
        "skip_if": _str_list(parsed.get("skip_if"), 2),
        "binge_profile": str(parsed.get("binge_profile") or "").strip(),
        "similar_vibes": _str_list(parsed.get("similar_vibes"), 3),
    }

    conn.execute(
        """
        INSERT INTO watchroom_ai_cache (cache_key, payload_json, model, generated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model = excluded.model,
            generated_at = excluded.generated_at
        """,
        (cache_key, json.dumps(payload), DEFAULT_GEMINI_MODEL, now),
    )
    conn.commit()
    return {
        **payload,
        "model": DEFAULT_GEMINI_MODEL,
        "generated_at": now,
        "cached": False,
    }


def recommend_tonight(
    conn: sqlite3.Connection,
    mood: str = "",
    max_runtime_min: Optional[int] = None,
    media_type: str = "all",
    service: str = "all",
    include_curated_lists: bool = True,
) -> Dict[str, Any]:
    api_key = require_gemini_key(conn)
    subs = [s["name"] for s in list_subscriptions(conn) if s["enabled"]]
    if service != "all" and service in SERVICE_BY_ID:
        sub_scope = SERVICE_BY_ID[service]["name"]
    else:
        sub_scope = ", ".join(subs) or "Any major streaming service"

    queue = list_queue(conn)
    queue_lines = [
        f"- {q['title']} ({q['media_type']}, status={q['status']}, subs={','.join(q['services']) or 'any'})"
        for q in queue[:15]
    ]
    disc_items: List[Dict[str, Any]] = []
    try:
        disc_items = discover_catalog(
            conn,
            media_type=media_type,
            service=service,
            sort_by="popularity",
            page=1,
            force=False,
        ).get("items") or []
    except Exception:
        disc_items = []

    catalog_lines = [
        f"- {it['title']} ({it['media_type']}, {it.get('year') or ''}, subs={','.join(it.get('services') or []) or 'sub'}, rating={it.get('rating')})"
        for it in disc_items[:18]
    ]

    runtime_note = f"Under {max_runtime_min} minutes per episode/film" if max_runtime_min else "Any runtime"
    curated_block = (
        build_curated_advice_context(conn, "watchroom", max_done=6, max_next=10)
        if include_curated_lists
        else ""
    )
    prompt = (
        "You are the user's personal streaming concierge recommending what to watch tonight.\n"
        f"Active Streaming Subscriptions Scope: {sub_scope}\n"
        f"Requested Format: {media_type} | Runtime Preference: {runtime_note}\n"
        f"Mood / Request: {mood.strip() or 'Great critically acclaimed pick for tonight'}\n\n"
        "User's Current Watchlist / Queue (prioritize matching queue items if appropriate):\n"
        + ("\n".join(queue_lines) if queue_lines else "- Queue is empty.")
        + "\n\nTrending Titles Available on User's Subscriptions:\n"
        + ("\n".join(catalog_lines) if catalog_lines else "- Use well-known titles verified on the active subscriptions above.")
        + (f"\n\n{curated_block}" if curated_block else "")
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "mood_summary": crisp 1-sentence summary of the viewing vibe\n'
        '- "picks": array of 4 objects, each with:\n'
        '  - "title": exact title\n'
        '  - "media_type": "tv" or "movie"\n'
        '  - "service": primary service from the active subscriptions scope\n'
        '  - "pitch": 1-2 sentence spoiler-free hook\n'
        '  - "why_it_fits": short reason tying to mood/runtime/queue\n'
        '  - "time_commitment": e.g. "45m episodes · 2 seasons" or "1h 52m film"\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.45, timeout=45)
    clean_picks: List[Dict[str, str]] = []
    for p in (parsed.get("picks") or [])[:5]:
        if not isinstance(p, dict) or not p.get("title"):
            continue
        mt = str(p.get("media_type") or "tv").strip().lower()
        if mt not in ("tv", "movie"):
            mt = "tv"
        clean_picks.append({
            "title": str(p.get("title") or "").strip(),
            "media_type": mt,
            "service": str(p.get("service") or sub_scope).strip(),
            "pitch": str(p.get("pitch") or "").strip(),
            "why_it_fits": str(p.get("why_it_fits") or "").strip(),
            "time_commitment": str(p.get("time_commitment") or "").strip(),
        })

    return {
        "mood_summary": str(parsed.get("mood_summary") or "Curated picks across your active subscriptions.").strip(),
        "picks": clean_picks,
        "model": DEFAULT_GEMINI_MODEL,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
