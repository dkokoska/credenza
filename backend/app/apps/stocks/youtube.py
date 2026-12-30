from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import html
import inspect
import json
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse
import xml.etree.ElementTree as ET

import requests
from youtube_transcript_api import YouTubeTranscriptApi

from ...core.llm import (
    call_local_loaded_json,
    get_effective_input_char_budget,
    get_last_llm_model_used,
    require_gemini_key,
)
from ...core.url_safety import validate_outbound_url
from .ai import DEFAULT_GEMINI_MODEL, call_gemini_json
from .schema import get_settings
from .news import _load_watchlist_pairs, _parse_pubdate, tag_articles_with_watchlist

CACHE_TTL_SECONDS = 600
_STOCKS_YT_DB_CACHE_KEY = "stocks_youtube_feed_cache_json"
_YT_CACHE: Dict[str, Any] = {"ts": None, "data": None}

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{20,}$")
_HTML_CHANNEL_ID_RE = re.compile(r'"(?:externalId|channelId|browseId)"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"')
_OG_TITLE_RE = re.compile(r'<meta\s+property="og:title"\s+content="([^"]+)"', re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


def invalidate_youtube_cache(conn: Optional[sqlite3.Connection] = None) -> None:
    _YT_CACHE["ts"] = None
    _YT_CACHE["data"] = None
    if conn is not None:
        try:
            conn.execute("DELETE FROM ai_cache WHERE cache_key = ?", (_STOCKS_YT_DB_CACHE_KEY,))
            conn.commit()
        except Exception:
            pass


def _load_persisted_stocks_yt_cache(
    conn: sqlite3.Connection,
) -> Tuple[Optional[datetime], Optional[Dict[str, Any]]]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (_STOCKS_YT_DB_CACHE_KEY,),
        ).fetchone()
    except Exception:
        return None, None
    if not row or not row["payload_json"]:
        return None, None
    try:
        payload = json.loads(row["payload_json"])
        ts_raw = str(payload.get("updated_at") or "")
        vids = payload.get("videos")
        if not ts_raw or not isinstance(vids, list):
            return None, None
        dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, {
            "videos": [dict(v) for v in vids if isinstance(v, dict)],
            "updated_at": ts_raw,
        }
    except Exception:
        return None, None


def _save_persisted_stocks_yt_cache(
    conn: sqlite3.Connection,
    ts_dt: datetime,
    videos: List[Dict[str, Any]],
) -> None:
    try:
        payload = {
            "videos": [dict(v) for v in videos[:200]],
            "updated_at": ts_dt.isoformat(),
        }
        conn.execute(
            """
            INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
            VALUES (?, ?, 'system', ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                created_at = excluded.created_at
            """,
            (_STOCKS_YT_DB_CACHE_KEY, json.dumps(payload), ts_dt.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


from ...core.media_feeds import (
    _fetch_transcript_text,
    _fetch_video_oembed,
    _local_tag,
    extract_video_id,
    parse_youtube_atom,
    resolve_youtube_channel,
)


def _fetch_channel_videos(channel: Dict[str, Any]) -> List[Dict[str, Any]]:
    cid = channel["channel_id"]
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=10)
        if resp.status_code != 200 or not resp.text:
            return []
        return parse_youtube_atom(
            resp.text,
            channel_id=cid,
            channel_name=channel["name"],
            category=channel.get("category") or "Macro & Markets",
        )
    except Exception:
        return []


def _row_to_analysis(row: sqlite3.Row) -> Dict[str, Any]:
    def _loads(raw: Optional[str]) -> List[str]:
        if not raw:
            return []
        try:
            val = json.loads(raw)
            return [str(x) for x in val] if isinstance(val, list) else []
        except Exception:
            return []

    return {
        "video_id": row["video_id"],
        "title": row["title"],
        "channel_name": row["channel_name"],
        "published_at": row["published_at"],
        "thumbnail_url": row["thumbnail_url"],
        "video_url": row["video_url"],
        "stance": row["stance"] or "Neutral",
        "summary": row["summary"] or "",
        "thesis": _loads(row["thesis_json"]),
        "risks": _loads(row["risks_json"]),
        "valuation_notes": _loads(row["valuation_notes_json"]),
        "tickers": _loads(row["tickers_json"]),
        "transcript_excerpt": row["transcript_excerpt"],
        "model_used": row["model_used"],
        "analyzed_at": row["analyzed_at"],
    }


def list_youtube_channels(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT channel_id, name, handle, category, added_at FROM youtube_channels ORDER BY added_at ASC, name ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def list_youtube_analyses(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM youtube_analyses ORDER BY analyzed_at DESC"
    ).fetchall()
    return [_row_to_analysis(r) for r in rows]


def get_youtube_analyses_for_stock(conn: sqlite3.Connection, symbol: str) -> List[Dict[str, Any]]:
    sym = (symbol or "").strip().upper()
    if not sym:
        return []
    matched: List[Dict[str, Any]] = []
    for item in list_youtube_analyses(conn):
        if sym in (item.get("tickers") or []):
            matched.append(item)
    return matched


def _get_gemini_api_key(conn: sqlite3.Connection) -> str:
    try:
        return require_gemini_key(conn, app_id="stocks")
    except ValueError:
        return ""


def get_youtube_feed(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    channels = list_youtube_channels(conn)
    has_gemini_key = bool(_get_gemini_api_key(conn))
    analyses_rows = conn.execute("SELECT * FROM youtube_analyses").fetchall()
    analyses_map = {r["video_id"]: _row_to_analysis(r) for r in analyses_rows}

    now = datetime.now(timezone.utc)
    if (
        not force_refresh
        and _YT_CACHE["data"] is not None
        and _YT_CACHE["ts"] is not None
        and (now - _YT_CACHE["ts"]).total_seconds() < CACHE_TTL_SECONDS
    ):
        cached = _YT_CACHE["data"]
        # Attach latest analysis statuses + gemini key presence
        updated_videos = []
        for v in cached["videos"]:
            v_copy = dict(v)
            v_copy["analysis"] = analyses_map.get(v["video_id"])
            updated_videos.append(v_copy)
        return {
            "channels": channels,
            "videos": updated_videos,
            "updated_at": cached["updated_at"],
            "has_gemini_key": has_gemini_key,
        }

    stale_fallback: Optional[Dict[str, Any]] = None
    if not force_refresh:
        p_ts, p_data = _load_persisted_stocks_yt_cache(conn)
        if p_ts is not None and p_data is not None:
            if (now - p_ts).total_seconds() < CACHE_TTL_SECONDS:
                _YT_CACHE["ts"] = p_ts
                _YT_CACHE["data"] = p_data
                updated_videos = []
                for v in p_data["videos"]:
                    v_copy = dict(v)
                    v_copy["analysis"] = analyses_map.get(v["video_id"])
                    updated_videos.append(v_copy)
                return {
                    "channels": channels,
                    "videos": updated_videos,
                    "updated_at": p_data["updated_at"],
                    "has_gemini_key": has_gemini_key,
                }
            if p_data.get("videos"):
                stale_fallback = p_data

    raw_videos: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(_fetch_channel_videos, ch) for ch in channels]
        for fut in as_completed(futures):
            try:
                raw_videos.extend(fut.result())
            except Exception:
                pass

    seen: set[str] = set()
    unique_videos: List[Dict[str, Any]] = []
    for vid in raw_videos:
        if vid["video_id"] in seen:
            continue
        seen.add(vid["video_id"])
        unique_videos.append(vid)

    unique_videos.sort(key=lambda v: v.get("published_at") or "", reverse=True)

    watchlist_pairs = _load_watchlist_pairs(conn)
    if watchlist_pairs and unique_videos:
        # tag_articles_with_watchlist reads title & summary keys
        temp_items = [
            {"title": v["title"], "summary": v.get("description") or ""}
            for v in unique_videos
        ]
        tag_articles_with_watchlist(temp_items, watchlist_pairs)
        for v, t in zip(unique_videos, temp_items):
            v["tickers"] = t.get("tickers", [])

    if unique_videos:
        _YT_CACHE["ts"] = now
        _YT_CACHE["data"] = {
            "videos": unique_videos,
            "updated_at": now.isoformat(),
        }
        _save_persisted_stocks_yt_cache(conn, now, unique_videos)
    elif stale_fallback and not force_refresh:
        unique_videos = stale_fallback["videos"]
    elif not channels:
        _YT_CACHE["ts"] = now
        _YT_CACHE["data"] = {
            "videos": [],
            "updated_at": now.isoformat(),
        }

    enriched = []
    for v in unique_videos:
        v_copy = dict(v)
        v_copy["analysis"] = analyses_map.get(v["video_id"])
        enriched.append(v_copy)

    return {
        "channels": channels,
        "videos": enriched,
        "updated_at": now.isoformat(),
        "has_gemini_key": has_gemini_key,
    }


YOUTUBE_AUTO_SKIP_CACHE_KEY = "youtube_auto_skip_map"
_YT_AUTO_SKIP_TTL_SECONDS = 86400


def _build_youtube_analysis_prompt(
    title: str,
    channel_name: str,
    transcript: str,
    max_chars: int = 28000,
) -> str:
    clipped = transcript[:max_chars]
    return (
        "You are an institutional equity and macro research analyst.\n"
        "Analyze the following YouTube video transcript.\n"
        f"Title: {title}\n"
        f"Channel: {channel_name}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "stance": one of "Bullish", "Neutral", or "Bearish" reflecting the speaker\'s overall market/equity view\n'
        '- "summary": concise 2-3 sentence executive summary of the thesis and key takeaways\n'
        '- "thesis": array of 3-5 crisp bullet strings covering main arguments, macro drivers, or catalysts\n'
        '- "risks": array of 2-4 crisp bullet strings covering key risks or bear arguments mentioned\n'
        '- "valuation_notes": array of 0-4 strings noting any price targets, multiples, rates/yield levels, or macro forecasts\n'
        '- "tickers": array of uppercase US stock ticker symbols explicitly discussed or relevant (max 8)\n\n'
        f"Transcript:\n{clipped}"
    )


def _normalize_youtube_analysis_payload(parsed: Dict[str, Any]) -> Dict[str, Any]:
    stance = str(parsed.get("stance") or "Neutral").strip().title()
    if stance not in ("Bullish", "Neutral", "Bearish"):
        stance = "Neutral"

    def _str_list(val: Any) -> List[str]:
        if not isinstance(val, list):
            return []
        return [str(x).strip() for x in val if str(x).strip()]

    raw_tickers = _str_list(parsed.get("tickers"))
    clean_tickers = sorted({re.sub(r"[^A-Z0-9.-]", "", t.upper()) for t in raw_tickers if t.strip()})[:8]

    return {
        "stance": stance,
        "summary": str(parsed.get("summary") or "").strip(),
        "thesis": _str_list(parsed.get("thesis")),
        "risks": _str_list(parsed.get("risks")),
        "valuation_notes": _str_list(parsed.get("valuation_notes")),
        "tickers": clean_tickers,
    }


def _call_gemini_analysis(
    api_key: str,
    title: str,
    channel_name: str,
    transcript: str,
    max_chars: int = 28000,
) -> Dict[str, Any]:
    prompt = _build_youtube_analysis_prompt(title, channel_name, transcript, max_chars=max_chars)
    parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
    return _normalize_youtube_analysis_payload(parsed)


def _call_local_analysis(
    conn: sqlite3.Connection,
    title: str,
    channel_name: str,
    transcript: str,
    max_chars: int = 28000,
) -> Tuple[Dict[str, Any], str]:
    prompt = _build_youtube_analysis_prompt(title, channel_name, transcript, max_chars=max_chars)
    parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    return _normalize_youtube_analysis_payload(parsed), actual_model


def _invoke_gemini_analysis_compat(
    api_key: str,
    title: str,
    channel_name: str,
    transcript: str,
    yt_budget: int,
) -> Dict[str, Any]:
    try:
        sig = inspect.signature(_call_gemini_analysis)
        accepts_max_chars = "max_chars" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        accepts_max_chars = True
    if accepts_max_chars:
        return _call_gemini_analysis(api_key, title, channel_name, transcript, max_chars=yt_budget)
    return _call_gemini_analysis(api_key, title, channel_name, transcript)


def analyze_youtube_video(
    conn: sqlite3.Connection,
    url_or_id: str,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    video_id = extract_video_id(url_or_id)
    if not video_id:
        raise ValueError(f"Invalid YouTube URL or video ID: '{url_or_id}'")

    if not force_refresh:
        existing = conn.execute(
            "SELECT * FROM youtube_analyses WHERE video_id = ?",
            (video_id,),
        ).fetchone()
        if existing:
            return _row_to_analysis(existing)

    # Pull metadata from cached feed if available, else oEmbed
    meta: Dict[str, Any] = {}
    cached_data = _YT_CACHE.get("data")
    if cached_data:
        for v in cached_data.get("videos", []):
            if v.get("video_id") == video_id:
                meta = v
                break
    if not meta:
        meta = _fetch_video_oembed(video_id)

    title = meta.get("title") or f"YouTube Video {video_id}"
    channel_name = meta.get("channel_name") or "YouTube"
    published_at = meta.get("published_at")
    thumbnail_url = meta.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    video_url = meta.get("video_url") or f"https://www.youtube.com/watch?v={video_id}"

    try:
        transcript = _fetch_transcript_text(video_id)
    except Exception as exc:
        raise ValueError(f"Could not fetch captions/transcript for {video_id}: {exc}")

    excerpt = transcript[:1200] + ("..." if len(transcript) > 1200 else "")
    watchlist_pairs = _load_watchlist_pairs(conn)
    matched_stub = [{"title": title, "summary": transcript[:8000]}]
    if watchlist_pairs:
        tag_articles_with_watchlist(matched_stub, watchlist_pairs)
    fallback_tickers = matched_stub[0].get("tickers", [])

    now_iso = datetime.now(timezone.utc).isoformat()
    yt_budget = get_effective_input_char_budget(
        conn, "stocks", cloud_chars=32000, local_min_chars=18000, local_max_chars=96000
    )

    if local_only:
        ai_result, actual_model = _call_local_analysis(
            conn, title, channel_name, transcript, max_chars=yt_budget
        )
    else:
        api_key = _get_gemini_api_key(conn)
        if not api_key:
            # Return transcript-only preview without caching so adding a key later runs Gemini
            return {
                "video_id": video_id,
                "title": title,
                "channel_name": channel_name,
                "published_at": published_at,
                "thumbnail_url": thumbnail_url,
                "video_url": video_url,
                "stance": "Neutral",
                "summary": "Add your Gemini API key in Scoring Settings to generate an AI thesis, risk breakdown, and valuation summary from this transcript.",
                "thesis": [],
                "risks": [],
                "valuation_notes": [],
                "tickers": fallback_tickers,
                "transcript_excerpt": excerpt,
                "model_used": "transcript-only",
                "analyzed_at": now_iso,
            }

        ai_result = _invoke_gemini_analysis_compat(api_key, title, channel_name, transcript, yt_budget)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    merged_tickers = sorted(set(ai_result["tickers"]) | set(fallback_tickers))[:8]

    conn.execute(
        """
        INSERT INTO youtube_analyses (
            video_id, title, channel_name, published_at, thumbnail_url, video_url,
            stance, summary, thesis_json, risks_json, valuation_notes_json, tickers_json,
            transcript_excerpt, model_used, analyzed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            title = excluded.title,
            channel_name = excluded.channel_name,
            published_at = COALESCE(excluded.published_at, youtube_analyses.published_at),
            thumbnail_url = excluded.thumbnail_url,
            video_url = excluded.video_url,
            stance = excluded.stance,
            summary = excluded.summary,
            thesis_json = excluded.thesis_json,
            risks_json = excluded.risks_json,
            valuation_notes_json = excluded.valuation_notes_json,
            tickers_json = excluded.tickers_json,
            transcript_excerpt = excluded.transcript_excerpt,
            model_used = excluded.model_used,
            analyzed_at = excluded.analyzed_at
        """,
        (
            video_id,
            title,
            channel_name,
            published_at,
            thumbnail_url,
            video_url,
            ai_result["stance"],
            ai_result["summary"],
            json.dumps(ai_result["thesis"]),
            json.dumps(ai_result["risks"]),
            json.dumps(ai_result["valuation_notes"]),
            json.dumps(merged_tickers),
            excerpt,
            actual_model,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM youtube_analyses WHERE video_id = ?", (video_id,)).fetchone()
    return _row_to_analysis(row)


def _load_youtube_skip_map(conn: sqlite3.Connection) -> Dict[str, str]:
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (YOUTUBE_AUTO_SKIP_CACHE_KEY,),
    ).fetchone()
    if not row or not row["payload_json"]:
        return {}
    try:
        raw = json.loads(row["payload_json"])
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_YT_AUTO_SKIP_TTL_SECONDS)
    active: Dict[str, str] = {}
    for vid, ts_str in raw.items():
        try:
            dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff:
                active[str(vid)] = dt.isoformat()
        except Exception:
            continue
    return active


def _save_youtube_skip_map(conn: sqlite3.Connection, skip_map: Dict[str, str]) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, 'system', ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            created_at = excluded.created_at
        """,
        (YOUTUBE_AUTO_SKIP_CACHE_KEY, json.dumps(skip_map), now_iso),
    )
    conn.commit()


def auto_analyze_new_youtube_videos(
    conn: sqlite3.Connection,
    *,
    max_videos: int = 3,
    max_age_hours: int = 72,
    force_feed_refresh: bool = True,
) -> Dict[str, Any]:
    """Locally analyze newly published YouTube videos using Gemma/loaded local LLM with guardrails."""
    feed = get_youtube_feed(conn, force_refresh=force_feed_refresh)
    analyzed_ids = {
        str(r["video_id"])
        for r in conn.execute("SELECT video_id FROM youtube_analyses").fetchall()
    }
    held_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings WHERE shares > 0").fetchall()
    }
    watchlist_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute(
            "SELECT symbol FROM stocks WHERE is_benchmark = 0 AND in_watchlist = 1"
        ).fetchall()
    }

    skip_map = _load_youtube_skip_map(conn)
    skip_modified = False
    now_utc = datetime.now(timezone.utc)
    cutoff_dt = now_utc - timedelta(hours=max(1, int(max_age_hours)))

    candidates: List[Dict[str, Any]] = []
    for vid_item in feed.get("videos", []):
        vid = str(vid_item.get("video_id") or "").strip()
        if not vid or vid in analyzed_ids or vid in skip_map:
            continue
        pub_raw = vid_item.get("published_at")
        if not pub_raw:
            continue
        try:
            pub_dt = datetime.fromisoformat(str(pub_raw).replace("Z", "+00:00"))
            if pub_dt.tzinfo is None:
                pub_dt = pub_dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if pub_dt < cutoff_dt:
            continue
        candidates.append(vid_item)

    def _priority_key(item: Dict[str, Any]) -> Tuple[int, int, str]:
        tickers = {str(t).upper() for t in (item.get("tickers") or [])}
        return (
            1 if (tickers & held_syms) else 0,
            1 if (tickers & watchlist_syms) else 0,
            str(item.get("published_at") or ""),
        )

    candidates.sort(key=_priority_key, reverse=True)

    cap = max(1, int(max_videos))
    max_attempts = max(cap * 3, cap)
    analyzed: List[Dict[str, Any]] = []
    skipped_no_transcript = 0
    errors: List[str] = []

    for item in candidates[:max_attempts]:
        if len(analyzed) >= cap:
            break
        vid = str(item["video_id"])
        try:
            res = analyze_youtube_video(conn, vid, force_refresh=False, local_only=True)
            analyzed.append(res)
        except ValueError as exc:
            msg = str(exc)
            if "captions" in msg.lower() or "transcript" in msg.lower():
                skip_map[vid] = now_utc.isoformat()
                skip_modified = True
                skipped_no_transcript += 1
                continue
            errors.append(msg)
            break
        except Exception as exc:
            errors.append(str(exc))
            break

    if skip_modified:
        _save_youtube_skip_map(conn, skip_map)

    return {
        "analyzed": analyzed,
        "skipped_no_transcript": skipped_no_transcript,
        "candidates_found": len(candidates),
        "errors": errors,
    }


def prune_old_youtube_analyses(conn: sqlite3.Connection, max_age_days: int = 90) -> int:
    """Delete analyzed YouTube commentary older than ``max_age_days`` (default 90d)."""
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=max(7, int(max_age_days)))).isoformat()
    cur = conn.execute(
        """
        DELETE FROM youtube_analyses
        WHERE COALESCE(NULLIF(published_at, ''), analyzed_at) < ?
        """,
        (cutoff_iso,),
    )
    conn.commit()
    return int(cur.rowcount or 0)


def _parse_yt_dt(raw: Any) -> Optional[datetime]:
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def get_cached_youtube_consensus(
    conn: sqlite3.Connection,
    symbol: str,
    days: int = 30,
) -> Optional[Dict[str, Any]]:
    """Read cached YouTube sentiment/trend synthesis from ai_cache (0 LLM cost)."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        return None
    key = f"yt_consensus:{sym}:{int(days)}d"
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (key,),
    ).fetchone()
    if not row or not row[0]:
        return None
    try:
        payload = json.loads(row[0])
        if isinstance(payload, dict):
            payload["cached"] = True
            return payload
    except Exception:
        pass
    return None


def synthesize_youtube_consensus(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    days: int = 30,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    """Synthesize recent (default 30d) YouTube commentary into consensus, bull/bear themes, and trend shift."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    win_days = max(7, min(90, int(days or 30)))
    now_utc = datetime.now(timezone.utc)
    cutoff_dt = now_utc - timedelta(days=win_days)
    recent_split_dt = now_utc - timedelta(days=max(7, win_days // 3))

    all_videos = get_youtube_analyses_for_stock(conn, sym)
    window_videos: List[Tuple[datetime, Dict[str, Any]]] = []
    for v in all_videos:
        dt = _parse_yt_dt(v.get("published_at") or v.get("analyzed_at"))
        if dt is not None and dt >= cutoff_dt:
            window_videos.append((dt, v))

    if not window_videos:
        raise ValueError(f"No analyzed YouTube videos for {sym} in the last {win_days} days.")

    window_videos.sort(key=lambda x: x[0], reverse=True)
    total = len(window_videos)
    bullish = sum(1 for _, v in window_videos if v.get("stance") == "Bullish")
    bearish = sum(1 for _, v in window_videos if v.get("stance") == "Bearish")
    neutral = total - bullish - bearish
    channels = len({str(v.get("channel_name") or "").strip() for _, v in window_videos if v.get("channel_name")})

    rec_vids = [v for dt, v in window_videos if dt >= recent_split_dt]
    ear_vids = [v for dt, v in window_videos if dt < recent_split_dt]
    rec_bull_pct = round((sum(1 for v in rec_vids if v.get("stance") == "Bullish") / len(rec_vids)) * 100.0, 1) if rec_vids else None
    ear_bull_pct = round((sum(1 for v in ear_vids if v.get("stance") == "Bullish") / len(ear_vids)) * 100.0, 1) if ear_vids else None
    q_trend = "Stable"
    if rec_bull_pct is not None and ear_bull_pct is not None:
        delta = rec_bull_pct - ear_bull_pct
        if delta >= 12.0:
            q_trend = "Improving"
        elif delta <= -12.0:
            q_trend = "Cooling"

    stats: Dict[str, Any] = {
        "total_videos": total,
        "bullish": bullish,
        "bearish": bearish,
        "neutral": neutral,
        "bullish_pct": round((bullish / total) * 100.0, 1),
        "bearish_pct": round((bearish / total) * 100.0, 1),
        "neutral_pct": round((neutral / total) * 100.0, 1),
        "channels": channels,
        "recent_bullish_pct": rec_bull_pct,
        "earlier_bullish_pct": ear_bull_pct,
        "quantitative_trend": q_trend,
    }

    if not force_refresh:
        cached = get_cached_youtube_consensus(conn, sym, win_days)
        if cached and (cached.get("stats") or {}).get("total_videos") == total:
            return cached

    lines = []
    for dt, v in window_videos[:25]:
        d_str = dt.strftime("%Y-%m-%d")
        ch = str(v.get("channel_name") or "Channel")
        st = str(v.get("stance") or "Neutral")
        title = str(v.get("title") or "")[:90]
        summ = str(v.get("summary") or "").replace("\n", " ")[:220]
        lines.append(f"- {d_str} | {ch} | {st} | {title} — {summ}")

    prompt = (
        f"You are an equity research editor synthesizing {len(lines)} analyst YouTube videos mentioning {sym} "
        f"from the last {win_days} days (objective bullish split: {stats['bullish_pct']}% overall; "
        f"recent window {rec_bull_pct if rec_bull_pct is not None else 'n/a'}% vs earlier "
        f"{ear_bull_pct if ear_bull_pct is not None else 'n/a'}%).\n"
        "Identify the consensus, dominant bull/bear themes, and how the narrative is shifting.\n\n"
        + "\n".join(lines)
        + "\n\nReturn ONLY a valid JSON object with these exact keys:\n"
        '- "headline": string (1 punchy sentence capturing the dominant narrative & shift)\n'
        '- "sentiment_trend": "Improving" | "Cooling" | "Stable" | "Diverging"\n'
        '- "trend_summary": string (1-2 sentences explaining how creator sentiment or focus evolved over the window)\n'
        '- "bull_themes": array of 2-3 short bullet strings\n'
        '- "bear_themes": array of 2-3 short bullet strings\n'
        '- "emerging_catalysts": array of 1-3 newer themes/catalysts appearing in the most recent videos\n'
    )

    parsed: Optional[Dict[str, Any]] = None
    actual_model = ""
    try:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    except Exception:
        parsed = None

    if parsed is None:
        if local_only:
            raise ValueError("Local LLM unavailable for YouTube consensus synthesis.")
        settings = get_settings(conn)
        api_key = require_gemini_key(settings)
        parsed = call_gemini_json(api_key, prompt, temperature=0.2)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    trend_raw = str(parsed.get("sentiment_trend") or q_trend).strip().title()
    if trend_raw not in ("Improving", "Cooling", "Stable", "Diverging"):
        trend_raw = q_trend

    def _clean_list(val: Any, limit: int = 3) -> List[str]:
        if not isinstance(val, list):
            return []
        return [str(x).strip()[:180] for x in val if str(x).strip()][:limit]

    now_iso = now_utc.isoformat()
    result = {
        "symbol": sym,
        "days": win_days,
        "headline": str(parsed.get("headline") or "").strip()[:240],
        "sentiment_trend": trend_raw,
        "trend_summary": str(parsed.get("trend_summary") or "").strip()[:480],
        "bull_themes": _clean_list(parsed.get("bull_themes"), 3),
        "bear_themes": _clean_list(parsed.get("bear_themes"), 3),
        "emerging_catalysts": _clean_list(parsed.get("emerging_catalysts"), 3),
        "stats": stats,
        "model_used": str(actual_model or "local"),
        "generated_at": now_iso,
        "cached": False,
    }
    cache_key = f"yt_consensus:{sym}:{win_days}d"
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(result), result["model_used"], now_iso),
    )
    conn.commit()
    return result
