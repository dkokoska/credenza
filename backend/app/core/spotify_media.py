import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus

import requests

from .spotify_client import _MEDIA_CACHE_LOCK

_MEDIA_META_CACHE_TTL_SEC = 6 * 3600
_MEDIA_META_CACHE_MAX = 200
_LYRICS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_VIDEO_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

_LRC_LINE_RE = re.compile(r"((?:\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\])+)(.*)")
_LRC_TS_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_CLEAN_TRACK_RE = re.compile(
    r"\s*(?:\([^)]*(?:feat\.?|ft\.?|remaster(?:ed)?|radio edit|live|deluxe|version|mono|stereo|acoustic|explicit)[^)]*\)|-\s*(?:\d{4}\s+)?(?:remaster(?:ed)?|live|radio edit|acoustic|single version).*$)",
    re.IGNORECASE,
)
_YT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _primary_artist(artist: str) -> str:
    clean = (artist or "").split(",")[0].strip()
    return clean or (artist or "").strip()


def _clean_track_title(title: str) -> str:
    cleaned = _CLEAN_TRACK_RE.sub("", (title or "").strip()).strip()
    return cleaned or (title or "").strip()


def _parse_lrc(lrc_text: str) -> List[Dict[str, Any]]:
    lines: List[Dict[str, Any]] = []
    for raw_line in (lrc_text or "").splitlines():
        m = _LRC_LINE_RE.match(raw_line.strip())
        if not m:
            continue
        ts_block, lyric_text = m.group(1), m.group(2).strip()
        for tm in _LRC_TS_RE.finditer(ts_block):
            mins = int(tm.group(1))
            secs = int(tm.group(2))
            frac = tm.group(3) or "0"
            if len(frac) == 1:
                ms = int(frac) * 100
            elif len(frac) == 2:
                ms = int(frac) * 10
            else:
                ms = int(frac[:3])
            time_ms = mins * 60_000 + secs * 1000 + ms
            lines.append({"time_ms": time_ms, "text": lyric_text})
    lines.sort(key=lambda x: x["time_ms"])
    return lines


def _extract_yt_runs_text(node: Any) -> str:
    if isinstance(node, dict):
        if isinstance(node.get("simpleText"), str):
            return node["simpleText"].strip()
        runs = node.get("runs")
        if isinstance(runs, list):
            return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()
    return ""


def _extract_yt_initial_data(html_text: str) -> Optional[Dict[str, Any]]:
    m = re.search(r"(?:var\s+ytInitialData|window\[\"ytInitialData\"\])\s*=\s*", html_text or "")
    if not m:
        return None
    start = m.end()
    decoder = json.JSONDecoder()
    try:
        parsed, _ = decoder.raw_decode(html_text[start:])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _collect_yt_video_renderers(node: Any, out: List[Dict[str, Any]]) -> None:
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            vid = str(vr.get("videoId") or "").strip()
            if re.match(r"^[A-Za-z0-9_-]{11}$", vid):
                title = _extract_yt_runs_text(vr.get("title"))
                channel = _extract_yt_runs_text(vr.get("ownerText")) or _extract_yt_runs_text(vr.get("longBylineText"))
                length_text = _extract_yt_runs_text(vr.get("lengthText"))
                out.append(
                    {
                        "video_id": vid,
                        "title": title,
                        "channel_name": channel,
                        "length_text": length_text,
                    }
                )
        for val in node.values():
            if isinstance(val, (dict, list)):
                _collect_yt_video_renderers(val, out)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                _collect_yt_video_renderers(item, out)


def _prune_cache_locked(cache: Dict[str, Tuple[float, Dict[str, Any]]], now: float) -> None:
    expired = [k for k, (ts, _) in cache.items() if now - ts > _MEDIA_META_CACHE_TTL_SEC]
    for k in expired:
        cache.pop(k, None)
    if len(cache) > _MEDIA_META_CACHE_MAX:
        oldest = sorted(cache.items(), key=lambda kv: kv[1][0])[: len(cache) - _MEDIA_META_CACHE_MAX]
        for k, _ in oldest:
            cache.pop(k, None)


def fetch_spotify_lyrics(
    artist: str,
    track: str,
    album: str = "",
    duration_sec: Optional[int] = None,
) -> Dict[str, Any]:
    """Fetch synced or plain track lyrics from LRCLIB with in-memory TTL caching."""
    primary_artist = _primary_artist(artist)
    clean_track = _clean_track_title(track)
    cache_key = f"{primary_artist.lower()}|{clean_track.lower()}|{album.strip().lower()}|{duration_sec or 0}"
    now = time.time()

    with _MEDIA_CACHE_LOCK:
        _prune_cache_locked(_LYRICS_CACHE, now)
        cached = _LYRICS_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _MEDIA_META_CACHE_TTL_SEC:
            return cached[1]

    empty_result: Dict[str, Any] = {
        "found": False,
        "instrumental": False,
        "synced": False,
        "synced_lines": [],
        "plain_lyrics": "",
        "track_name": track,
        "artist_name": artist,
        "source": "lrclib",
    }

    lrclib_headers = {"User-Agent": "CredenzaDesk/1.0"}
    candidate: Optional[Dict[str, Any]] = None

    try:
        get_params: Dict[str, Any] = {
            "artist_name": primary_artist,
            "track_name": track.strip(),
        }
        if album.strip():
            get_params["album_name"] = album.strip()
        if duration_sec and duration_sec > 0:
            get_params["duration"] = duration_sec

        resp = requests.get("https://lrclib.net/api/get", params=get_params, headers=lrclib_headers, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, dict) and (data.get("syncedLyrics") or data.get("plainLyrics") or data.get("instrumental")):
                candidate = data
    except Exception:
        candidate = None

    if candidate is None:
        try:
            resp = requests.get(
                "https://lrclib.net/api/search",
                params={"q": f"{primary_artist} {clean_track}"},
                headers=lrclib_headers,
                timeout=8,
            )
            if resp.status_code == 200:
                results = resp.json()
                if isinstance(results, list) and results:
                    artist_tok = primary_artist.lower()
                    track_tok = clean_track.lower()

                    def _score_lrc(item: Dict[str, Any]) -> Tuple[int, int]:
                        score = 0
                        if item.get("syncedLyrics"):
                            score += 10
                        elif item.get("plainLyrics"):
                            score += 4
                        i_art = str(item.get("artistName") or "").lower()
                        i_trk = str(item.get("trackName") or "").lower()
                        if artist_tok and artist_tok in i_art:
                            score += 5
                        if track_tok and track_tok in i_trk:
                            score += 5
                        dur_diff = 0
                        if duration_sec and item.get("duration"):
                            try:
                                dur_diff = -abs(int(float(item["duration"]) - duration_sec))
                            except Exception:
                                dur_diff = 0
                        return (score, dur_diff)

                    best = max((r for r in results if isinstance(r, dict)), key=_score_lrc, default=None)
                    if best and (best.get("syncedLyrics") or best.get("plainLyrics") or best.get("instrumental")):
                        candidate = best
        except Exception:
            candidate = None

    if not candidate:
        return empty_result

    synced_raw = str(candidate.get("syncedLyrics") or "")
    plain_raw = str(candidate.get("plainLyrics") or "")
    synced_lines = _parse_lrc(synced_raw) if synced_raw else []
    instrumental = bool(candidate.get("instrumental")) and not synced_lines and not plain_raw
    result = {
        "found": bool(synced_lines or plain_raw or instrumental),
        "instrumental": instrumental,
        "synced": bool(synced_lines),
        "synced_lines": synced_lines,
        "plain_lyrics": plain_raw.strip(),
        "track_name": str(candidate.get("trackName") or track),
        "artist_name": str(candidate.get("artistName") or artist),
        "source": "lrclib",
    }

    with _MEDIA_CACHE_LOCK:
        _LYRICS_CACHE[cache_key] = (time.time(), result)
    return result


def _is_youtube_embeddable(video_id: str) -> bool:
    if not re.match(r"^[A-Za-z0-9_-]{11}$", video_id or ""):
        return False
    try:
        resp = requests.get(
            f"https://www.youtube.com/watch?v={video_id}",
            headers=_YT_HEADERS,
            timeout=6,
        )
        if resp.status_code >= 400:
            return False
        body = resp.text or ""
        blocked_markers = (
            '"playableInEmbed":false',
            '"playableInEmbed": false',
            '"status":"UNPLAYABLE"',
            '"status": "UNPLAYABLE"',
            '"status":"LOGIN_REQUIRED"',
            '"status":"ERROR"',
            "Playback on other websites has been disabled",
        )
        for marker in blocked_markers:
            if marker in body:
                return False
        return True
    except Exception:
        return True


def _search_youtube_candidates(query: str) -> List[Dict[str, Any]]:
    query_str = quote_plus(query)
    url = f"https://www.youtube.com/results?search_query={query_str}"
    try:
        resp = requests.get(url, headers=_YT_HEADERS, timeout=10)
        if resp.status_code != 200 or not resp.text:
            return []
        html_text = resp.text
    except Exception:
        return []

    raw_candidates: List[Dict[str, Any]] = []
    yt_data = _extract_yt_initial_data(html_text)
    if yt_data:
        _collect_yt_video_renderers(yt_data, raw_candidates)

    if not raw_candidates:
        for m_vid in re.finditer(r'"videoId":"([A-Za-z0-9_-]{11})"', html_text):
            raw_candidates.append(
                {
                    "video_id": m_vid.group(1),
                    "title": "",
                    "channel_name": "YouTube",
                }
            )
    return raw_candidates


def _format_video_candidate(cand: Dict[str, Any], fallback_title: str, embeddable: bool) -> Dict[str, Any]:
    vid = str(cand["video_id"])
    return {
        "video_id": vid,
        "title": str(cand.get("title") or fallback_title),
        "channel_name": str(cand.get("channel_name") or ""),
        "embed_url": f"https://www.youtube.com/embed/{vid}",
        "watch_url": f"https://www.youtube.com/watch?v={vid}",
        "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        "embeddable": embeddable,
    }


def fetch_spotify_music_video(artist: str, track: str) -> Dict[str, Any]:
    """Find embeddable YouTube music-video candidates matching the playing Spotify track."""
    primary_artist = _primary_artist(artist)
    clean_track = _clean_track_title(track)
    cache_key = f"{primary_artist.lower()}|{clean_track.lower()}"
    now = time.time()

    with _MEDIA_CACHE_LOCK:
        _prune_cache_locked(_VIDEO_CACHE, now)
        cached = _VIDEO_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _MEDIA_META_CACHE_TTL_SEC:
            return cached[1]

    empty_result = {
        "found": False,
        "video_id": "",
        "title": "",
        "channel_name": "",
        "embed_url": "",
        "watch_url": "",
        "thumbnail_url": "",
        "embeddable": False,
        "candidates": [],
    }

    art_tok = primary_artist.lower()
    trk_tok = clean_track.lower()
    track_words = [w for w in re.findall(r"[a-z0-9]+", trk_tok) if len(w) >= 3]
    if not track_words:
        track_words = re.findall(r"[a-z0-9]+", trk_tok)

    def _score_video(c: Dict[str, Any]) -> int:
        t_low = (c.get("title") or "").lower()
        ch_low = (c.get("channel_name") or "").lower()
        score = 0

        if trk_tok and trk_tok in t_low:
            score += 4
        elif track_words:
            hits = sum(1 for w in track_words if w in t_low)
            if hits == 0 and t_low:
                score -= 15
            else:
                score += min(3, hits * 2)

        if "official music video" in t_low or "official video" in t_low:
            score += 5
        elif "music video" in t_low:
            score += 3
        if "vevo" in ch_low or "official" in ch_low or (art_tok and art_tok in ch_low):
            score += 2
        if art_tok and art_tok in t_low:
            score += 2
        for bad in ("#shorts", "reaction", "cover", "karaoke", "tutorial", "1 hour", "slowed", "nightcore", "sped up"):
            if bad in t_low:
                score -= 6
        if "lyric video" in t_low or "lyrics" in t_low:
            score -= 2
        return score

    def _collect_ranked(raw_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        deduped: List[Dict[str, Any]] = []
        seen = set()
        for c in raw_list:
            vid = str(c.get("video_id") or "").strip()
            if not vid or vid in seen:
                continue
            seen.add(vid)
            deduped.append(c)
        return sorted(deduped[:15], key=_score_video, reverse=True)[:10]

    ranked = _collect_ranked(_search_youtube_candidates(f"{primary_artist} {clean_track} official music video"))
    if not ranked:
        return empty_result

    embeddable_list: List[Dict[str, Any]] = []
    fallback_list: List[Dict[str, Any]] = []
    fallback_title = f"{track} · {primary_artist}"
    checked_ids = set()

    def _probe_batch(batch: List[Dict[str, Any]]) -> None:
        for idx, cand in enumerate(batch):
            vid = str(cand["video_id"])
            if vid in checked_ids:
                continue
            checked_ids.add(vid)
            if idx < 6:
                ok = _is_youtube_embeddable(vid)
                formatted = _format_video_candidate(cand, fallback_title, ok)
                if ok:
                    embeddable_list.append(formatted)
                    if len(embeddable_list) >= 3:
                        break
                else:
                    fallback_list.append(formatted)
            else:
                fallback_list.append(_format_video_candidate(cand, fallback_title, True))

    _probe_batch(ranked)

    # Secondary fallback query if all primary candidates blocked embeds (e.g. VEVO restrictions)
    if not embeddable_list:
        alt_ranked = _collect_ranked(
            _search_youtube_candidates(f"{primary_artist} {clean_track} live OR visualizer OR lyric video")
        )
        _probe_batch(alt_ranked)

    ordered_candidates = (embeddable_list + fallback_list)[:5]
    if not ordered_candidates:
        return empty_result

    primary = ordered_candidates[0]
    result = {
        "found": True,
        "video_id": primary["video_id"],
        "title": primary["title"],
        "channel_name": primary["channel_name"],
        "embed_url": primary["embed_url"],
        "watch_url": primary["watch_url"],
        "thumbnail_url": primary["thumbnail_url"],
        "embeddable": bool(primary.get("embeddable", True)),
        "candidates": ordered_candidates,
    }

    with _MEDIA_CACHE_LOCK:
        _VIDEO_CACHE[cache_key] = (time.time(), result)
    return result
