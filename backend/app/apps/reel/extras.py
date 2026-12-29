from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from typing import Any, Dict, List

import requests
from youtube_transcript_api import YouTubeTranscriptApi

from ...core.database import get_connection as get_core_connection
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_effective_input_char_budget,
    require_gemini_key,
)
from .db import (
    create_folder,
    get_credenza_folder_map,
    get_sponsorblock_categories,
    list_channels,
    list_folders,
    load_credenza_suite_channels,
    set_credenza_channel_folder,
    utc_now_iso,
)
from .youtube_client import format_time_label, get_video_detail, parse_description_chapters

_SPONSORBLOCK_BASE = "https://sponsor.ajay.app/api/skipSegments"
_SB_TTL_SECONDS = 86400
_HEADERS = {"User-Agent": "Credenza-Reel/1.0 (+https://github.com/dkokoska/credenza)"}


def _fetch_transcript_segments(video_id: str) -> List[Dict[str, Any]]:
    if hasattr(YouTubeTranscriptApi, "fetch"):
        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        raw_items = list(fetched)
    else:
        raw_items = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"])

    segments: List[Dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            start = float(item.get("start") or 0.0)
            dur = float(item.get("duration") or 0.0)
        else:
            text = str(getattr(item, "text", "") or "").strip()
            start = float(getattr(item, "start", 0.0) or 0.0)
            dur = float(getattr(item, "duration", 0.0) or 0.0)
        if text:
            segments.append({"start": round(start, 2), "duration": round(dur, 2), "text": text})
    return segments


def get_transcript_and_chapters(conn: sqlite3.Connection, video_id: str) -> Dict[str, Any]:
    vid = video_id.strip()
    vrow = conn.execute("SELECT description FROM reel_videos WHERE video_id = ?", (vid,)).fetchone()
    chapters = parse_description_chapters(vrow["description"] if vrow else None)

    crow = conn.execute(
        "SELECT segments_json, language, fetched_at FROM reel_transcript_cache WHERE video_id = ?",
        (vid,),
    ).fetchone()
    if crow:
        try:
            segs = json.loads(crow["segments_json"])
            return {
                "video_id": vid,
                "language": crow["language"] or "en",
                "segments": segs if isinstance(segs, list) else [],
                "chapters": chapters,
                "available": True,
                "cached": True,
            }
        except Exception:
            pass

    try:
        segs = _fetch_transcript_segments(vid)
    except Exception as exc:
        return {
            "video_id": vid,
            "language": None,
            "segments": [],
            "chapters": chapters,
            "available": False,
            "error": str(exc)[:240],
            "cached": False,
        }

    if not segs:
        return {
            "video_id": vid,
            "language": None,
            "segments": [],
            "chapters": chapters,
            "available": False,
            "error": "No English captions available for this video.",
            "cached": False,
        }

    conn.execute(
        """
        INSERT INTO reel_transcript_cache (video_id, segments_json, language, fetched_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            segments_json = excluded.segments_json,
            language = excluded.language,
            fetched_at = excluded.fetched_at
        """,
        (vid, json.dumps(segs), "en", utc_now_iso()),
    )
    conn.commit()
    return {
        "video_id": vid,
        "language": "en",
        "segments": segs,
        "chapters": chapters,
        "available": True,
        "cached": False,
    }


def get_sponsorblock_segments(conn: sqlite3.Connection, video_id: str, force: bool = False) -> Dict[str, Any]:
    vid = video_id.strip()
    if not force:
        row = conn.execute(
            "SELECT segments_json, fetched_at FROM reel_sponsorblock_cache WHERE video_id = ?",
            (vid,),
        ).fetchone()
        if row:
            try:
                dt = datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - dt).total_seconds() < _SB_TTL_SECONDS:
                    segs = json.loads(row["segments_json"])
                    return {"video_id": vid, "segments": segs if isinstance(segs, list) else [], "cached": True}
            except Exception:
                pass

    categories = get_sponsorblock_categories(conn)
    prefix = hashlib.sha256(vid.encode("utf-8")).hexdigest()[:4]
    url = f"{_SPONSORBLOCK_BASE}/{prefix}"
    segments: List[Dict[str, Any]] = []
    try:
        resp = requests.get(
            url,
            params={
                "categories": json.dumps(categories),
                "actionTypes": json.dumps(["skip"]),
            },
            headers=_HEADERS,
            timeout=6,
        )
        resp.encoding = "utf-8"
        if resp.status_code == 200:
            payload = resp.json()
            if isinstance(payload, list):
                for entry in payload:
                    if str(entry.get("videoID") or "") != vid:
                        continue
                    for seg in entry.get("segments") or []:
                        pair = seg.get("segment") or []
                        if len(pair) == 2:
                            segments.append(
                                {
                                    "uuid": str(seg.get("UUID") or ""),
                                    "category": str(seg.get("category") or "sponsor"),
                                    "action_type": str(seg.get("actionType") or "skip"),
                                    "start_sec": float(pair[0]),
                                    "end_sec": float(pair[1]),
                                    "video_duration": float(seg["videoDuration"]) if seg.get("videoDuration") else None,
                                }
                            )
    except Exception:
        # Never fail playback on SponsorBlock network hiccups
        return {"video_id": vid, "segments": [], "cached": False}

    segments.sort(key=lambda s: s["start_sec"])
    conn.execute(
        """
        INSERT INTO reel_sponsorblock_cache (video_id, segments_json, fetched_at)
        VALUES (?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            segments_json = excluded.segments_json,
            fetched_at = excluded.fetched_at
        """,
        (vid, json.dumps(segments), utc_now_iso()),
    )
    conn.commit()
    return {"video_id": vid, "segments": segments, "cached": False}


def generate_video_ai_brief(conn: sqlite3.Connection, video_id: str, force: bool = False) -> Dict[str, Any]:
    vid = video_id.strip()
    if not force:
        row = conn.execute("SELECT * FROM reel_ai_briefs WHERE video_id = ?", (vid,)).fetchone()
        if row:
            vrow = conn.execute(
                "SELECT thumbnail_url, duration_sec FROM reel_videos WHERE video_id = ?",
                (vid,),
            ).fetchone()
            try:
                takeaways = json.loads(row["takeaways_json"])
            except Exception:
                takeaways = []
            try:
                chapters = json.loads(row["chapters_json"])
            except Exception:
                chapters = []
            return {
                "video_id": row["video_id"],
                "title": row["title"],
                "channel_title": row["channel_title"] or "YouTube",
                "thumbnail_url": vrow["thumbnail_url"] if vrow else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "duration_sec": vrow["duration_sec"] if vrow else None,
                "summary": row["summary"],
                "takeaways": takeaways if isinstance(takeaways, list) else [],
                "chapters": chapters if isinstance(chapters, list) else [],
                "model_used": row["model_used"] or "",
                "created_at": row["created_at"],
                "cached": True,
            }

    detail = get_video_detail(conn, vid)
    transcript = get_transcript_and_chapters(conn, vid)
    segs = transcript.get("segments") or []

    if segs:
        lines = [f"[{format_time_label(int(s['start']))}] {s['text']}" for s in segs]
        source_text = "\n".join(lines)
        source_label = "Timestamped transcript"
    elif detail.get("description"):
        source_text = str(detail["description"])
        source_label = "Video description (no captions available)"
    else:
        raise ValueError("No transcript or description available to summarize this video.")

    core_conn = get_core_connection()
    try:
        char_budget = 24000
        try:
            char_budget = min(32000, max(6000, int(get_effective_input_char_budget(core_conn))))
        except Exception:
            pass
        clipped = source_text[:char_budget]

        prompt = (
            "You are Reel's sharp, concise video briefing assistant.\n"
            f"Title: {detail['title']}\n"
            f"Channel: {detail.get('channel_title') or 'YouTube'}\n"
            f"Source: {source_label}\n\n"
            f"Content:\n{clipped}\n\n"
            "Return ONLY a valid JSON object with these exact keys:\n"
            '- "summary": crisp 2-4 sentence executive summary of the video.\n'
            '- "takeaways": array of 4-6 concise, concrete bullet points with key facts/insights.\n'
            '- "chapters": array of 3-7 objects {"time": "MM:SS", "title": "short label", "note": "1-sentence highlight"}. Use timestamps from the source when present.\n'
        )

        parsed: Dict[str, Any]
        model_used: str
        try:
            parsed, model_used = call_local_loaded_json(
                core_conn,
                prompt,
                temperature=0.25,
                timeout=120,
                disable_thinking=True,
            )
        except Exception:
            api_key = require_gemini_key(core_conn, app_id="reel")
            parsed = call_gemini_json(api_key, prompt, temperature=0.25, timeout=60)
            model_used = DEFAULT_GEMINI_MODEL
    finally:
        core_conn.close()

    summary = str(parsed.get("summary") or "").strip()
    if not summary:
        raise ValueError("Model returned an empty summary.")
    takeaways = _str_list(parsed.get("takeaways"), 8)
    raw_ch = parsed.get("chapters") or []
    chapters: List[Dict[str, str]] = []
    if isinstance(raw_ch, list):
        for c in raw_ch[:10]:
            if isinstance(c, dict) and c.get("title"):
                chapters.append(
                    {
                        "time": str(c.get("time") or "0:00").strip(),
                        "title": str(c.get("title") or "").strip(),
                        "note": str(c.get("note") or "").strip(),
                    }
                )

    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO reel_ai_briefs (
            video_id, title, channel_title, summary, takeaways_json, chapters_json, model_used, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            title = excluded.title,
            channel_title = excluded.channel_title,
            summary = excluded.summary,
            takeaways_json = excluded.takeaways_json,
            chapters_json = excluded.chapters_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (
            vid,
            detail["title"],
            detail.get("channel_title") or "YouTube",
            summary,
            json.dumps(takeaways),
            json.dumps(chapters),
            model_used,
            now,
        ),
    )
    conn.commit()
    return {
        "video_id": vid,
        "title": detail["title"],
        "channel_title": detail.get("channel_title") or "YouTube",
        "thumbnail_url": detail.get("thumbnail_url"),
        "duration_sec": detail.get("duration_sec"),
        "summary": summary,
        "takeaways": takeaways,
        "chapters": chapters,
        "model_used": model_used,
        "created_at": now,
        "cached": False,
    }


_FOLDER_PALETTE = ["rose", "cyan", "amber", "emerald", "violet", "orange", "sky", "indigo"]


def propose_channel_categories(
    conn: sqlite3.Connection,
    *,
    only_unfiled: bool = True,
    include_credenza: bool = False,
) -> Dict[str, Any]:
    all_channels = list_channels(conn)
    if include_credenza:
        existing_cids = {c["channel_id"] for c in all_channels}
        cf_map = get_credenza_folder_map(conn)
        for cch in load_credenza_suite_channels():
            cid = cch["channel_id"]
            if cid in existing_cids:
                continue
            ov = cf_map.get(cid)
            cch = dict(cch)
            cch["folder_id"] = ov["folder_id"] if ov else None
            cch["folder_name"] = ov["folder_name"] if ov else None
            cch["folder_color"] = ov["folder_color"] if ov else None
            all_channels.append(cch)
    targets = [c for c in all_channels if (c.get("folder_id") is None if only_unfiled else True)]
    if not targets:
        return {"folders": [], "assignments": [], "model_used": "", "total_channels": 0}

    existing_folders = [f["name"] for f in list_folders(conn)]
    suggested_base = existing_folders or [
        "AI & Tech",
        "Markets & Finance",
        "Science & History",
        "News & Geopolitics",
        "Gaming",
        "Sports",
        "Deep Dives",
        "Entertainment & Comedy",
        "Music & Audio",
        "Lifestyle & Food",
    ]

    core_conn = get_core_connection()
    assignments_map: Dict[str, str] = {}
    folder_names_seen: List[str] = list(existing_folders)
    model_used = ""
    try:
        chunk_size = 65
        for start in range(0, len(targets), chunk_size):
            batch = targets[start : start + chunk_size]
            lines = []
            for ch in batch:
                desc = (ch.get("description") or "").replace("\n", " ").strip()[:100]
                lines.append(f"- {ch['channel_id']} | {ch['title']} | {desc}")
            allowed_str = ", ".join(dict.fromkeys(folder_names_seen + suggested_base))
            prompt = (
                "You are organizing a user's YouTube subscriptions into clean Topic Folders.\n"
                f"Existing/preferred folder names (reuse whenever fitting; keep total folders around 8-12 concise names): {allowed_str}\n\n"
                "Assign EVERY channel below to EXACTLY ONE folder.\n"
                "Channels (channel_id | title | short description):\n"
                + "\n".join(lines)
                + '\n\nReturn ONLY valid JSON with key "assignments": an array of {"channel_id": "...", "folder": "..."}.'
            )
            try:
                parsed, m_used = call_local_loaded_json(
                    core_conn,
                    prompt,
                    temperature=0.15,
                    timeout=120,
                    disable_thinking=True,
                )
            except Exception:
                api_key = require_gemini_key(core_conn, app_id="reel")
                parsed = call_gemini_json(api_key, prompt, temperature=0.15, timeout=60)
                m_used = DEFAULT_GEMINI_MODEL
            model_used = m_used
            raw_list = parsed.get("assignments") or []
            if isinstance(raw_list, list):
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    cid = str(item.get("channel_id") or "").strip()
                    fname = str(item.get("folder") or "").strip()[:40]
                    if cid and fname:
                        assignments_map[cid] = fname
                        if fname not in folder_names_seen:
                            folder_names_seen.append(fname)
    finally:
        core_conn.close()

    assignments: List[Dict[str, str]] = []
    counts: Dict[str, int] = {}
    for ch in targets:
        cid = ch["channel_id"]
        fname = assignments_map.get(cid) or "Deep Dives"
        assignments.append(
            {
                "channel_id": cid,
                "channel_title": ch["title"],
                "folder": fname,
            }
        )
        counts[fname] = counts.get(fname, 0) + 1

    folders_summary = [
        {"name": name, "color": _FOLDER_PALETTE[idx % len(_FOLDER_PALETTE)], "count": cnt}
        for idx, (name, cnt) in enumerate(sorted(counts.items(), key=lambda x: (-x[1], x[0].lower())))
    ]
    return {
        "folders": folders_summary,
        "assignments": assignments,
        "model_used": model_used,
        "total_channels": len(assignments),
    }


def apply_channel_categories(
    conn: sqlite3.Connection,
    assignments: List[Dict[str, str]],
) -> Dict[str, Any]:
    existing = {f["name"].strip().lower(): f for f in list_folders(conn)}
    credenza_cids = {c["channel_id"] for c in load_credenza_suite_channels()}
    created = 0
    updated = 0
    for idx_seed, item in enumerate(assignments):
        cid = str(item.get("channel_id") or "").strip()
        fname = str(item.get("folder") or "").strip()[:40]
        if not cid or not fname:
            continue
        key = fname.lower()
        if key not in existing:
            color = _FOLDER_PALETTE[(len(existing) + idx_seed) % len(_FOLDER_PALETTE)]
            new_f = create_folder(conn, fname, color=color)
            existing[key] = new_f
            created += 1
        fid = int(existing[key]["id"])
        cur = conn.execute(
            "UPDATE reel_channels SET folder_id = ? WHERE channel_id = ?",
            (fid, cid),
        )
        if cur.rowcount > 0:
            updated += 1
        elif cid in credenza_cids:
            set_credenza_channel_folder(conn, cid, fid, commit=False)
            updated += 1
    conn.commit()
    return {
        "created_folders": created,
        "updated_channels": updated,
        "folders": list_folders(conn),
    }
