import json
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from fastapi import HTTPException
from pydantic import BaseModel
import requests

from .url_safety import validate_outbound_url


class DeskLiveStreamPreset(BaseModel):
    id: str
    title: str
    channel_name: str
    category: str
    handle: str
    url: str
    fallback_channel_id: Optional[str] = None


class DeskLiveStreamResolveRequest(BaseModel):
    preset_id: Optional[str] = None
    url: Optional[str] = None
    force: bool = False


class DeskLiveStreamResolveResponse(BaseModel):
    title: str
    channel_name: str
    embed_url: str
    watch_url: str
    video_id: Optional[str] = None
    channel_id: Optional[str] = None
    is_live: bool = False
    source: str


_DESK_STREAM_CACHE: Dict[str, Tuple[float, DeskLiveStreamResolveResponse]] = {}
_DESK_STREAM_CACHE_TTL_SEC = 900
_MAX_DESK_STREAM_ENTRIES = 64


def _store_desk_stream_cache(
    cache_key: str,
    now: float,
    result: DeskLiveStreamResolveResponse,
) -> None:
    expired = [
        k for k, (ts, _) in _DESK_STREAM_CACHE.items()
        if (now - ts) >= _DESK_STREAM_CACHE_TTL_SEC
    ]
    for k in expired:
        _DESK_STREAM_CACHE.pop(k, None)
    while len(_DESK_STREAM_CACHE) >= _MAX_DESK_STREAM_ENTRIES and cache_key not in _DESK_STREAM_CACHE:
        oldest_key = min(_DESK_STREAM_CACHE, key=lambda k: _DESK_STREAM_CACHE[k][0])
        _DESK_STREAM_CACHE.pop(oldest_key, None)
    _DESK_STREAM_CACHE[cache_key] = (now, result)
_YT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}
_YT_CANONICAL_VID_RE = re.compile(
    r'<link\s+rel="canonical"\s+href="https?://(?:www\.)?youtube\.com/watch\?v=([A-Za-z0-9_-]{11})"',
    re.IGNORECASE,
)
_YT_WATCH_VID_RE = re.compile(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"')
_YT_EXT_CID_RE = re.compile(r'"(?:externalId|channelId|browseId)"\s*:\s*"(UC[A-Za-z0-9_-]{20,})"')
_YT_TITLE_RE = re.compile(r'<meta\s+property="og:title"\s+content="([^"]+)"', re.IGNORECASE)

DESK_LIVE_STREAM_PRESETS: List[Dict[str, Any]] = [
    # Markets
    {
        "id": "bloomberg",
        "title": "Bloomberg Live",
        "channel_name": "Bloomberg Television",
        "category": "Markets",
        "handle": "@Bloomberg",
        "url": "https://www.youtube.com/channel/UCIALMKvObZNtJ6AmdCLP7Lg",
        "fallback_channel_id": "UCIALMKvObZNtJ6AmdCLP7Lg",
        "keywords": ["live", "bloomberg"],
    },
    {
        "id": "yahoo_finance",
        "title": "Yahoo Finance Live",
        "channel_name": "Yahoo Finance",
        "category": "Markets",
        "handle": "@YahooFinance",
        "url": "https://www.youtube.com/@YahooFinance/live",
        "fallback_channel_id": None,
        "keywords": ["live", "yahoo finance", "market"],
    },
    {
        "id": "cnbc",
        "title": "CNBC Television",
        "channel_name": "CNBC",
        "category": "Markets",
        "handle": "@CNBCtelevision",
        "url": "https://www.youtube.com/channel/UCrp_UI8XtuYfpiqluWLD7Lw",
        "fallback_channel_id": "UCrp_UI8XtuYfpiqluWLD7Lw",
        "keywords": ["live", "cnbc"],
    },
    {
        "id": "schwab",
        "title": "Schwab Network",
        "channel_name": "Schwab Network",
        "category": "Markets",
        "handle": "@SchwabNetwork",
        "url": "https://www.youtube.com/channel/UCqoSrYgusd8ZddtMoWhjHYA",
        "fallback_channel_id": "UCqoSrYgusd8ZddtMoWhjHYA",
        "keywords": ["live", "schwab"],
    },
    # News
    {
        "id": "al_jazeera",
        "title": "Al Jazeera English",
        "channel_name": "Al Jazeera English",
        "category": "News",
        "handle": "@aljazeeraenglish",
        "url": "https://www.youtube.com/channel/UCNye-wNBqNL5ZzHSJj3l8Bg",
        "fallback_channel_id": "UCNye-wNBqNL5ZzHSJj3l8Bg",
        "keywords": ["live", "al jazeera"],
    },
    {
        "id": "dw_news",
        "title": "DW News",
        "channel_name": "DW News",
        "category": "News",
        "handle": "@dwnews",
        "url": "https://www.youtube.com/channel/UCknLrEdhRCp1aegoMqRaCZg",
        "fallback_channel_id": "UCknLrEdhRCp1aegoMqRaCZg",
        "keywords": ["live", "dw news"],
    },
    {
        "id": "abc_news",
        "title": "ABC News Live",
        "channel_name": "ABC News",
        "category": "News",
        "handle": "@ABCNews",
        "url": "https://www.youtube.com/channel/UCBi2mrWuNuyYy4gbM6fU18Q",
        "fallback_channel_id": "UCBi2mrWuNuyYy4gbM6fU18Q",
        "keywords": ["live", "abc news"],
    },
    {
        "id": "sky_news",
        "title": "Sky News Live",
        "channel_name": "Sky News",
        "category": "News",
        "handle": "@SkyNews",
        "url": "https://www.youtube.com/channel/UCoMdktPbSTixAyNGwb-UYkQ",
        "fallback_channel_id": "UCoMdktPbSTixAyNGwb-UYkQ",
        "keywords": ["live", "sky news"],
    },
    # Cams
    {
        "id": "aquarium",
        "title": "Monterey Bay Aquarium",
        "channel_name": "Monterey Bay Aquarium",
        "category": "Cams",
        "handle": "@montereybayaquarium",
        "url": "https://www.youtube.com/@montereybayaquarium/streams",
        "fallback_channel_id": None,
        "keywords": ["jelly", "open sea", "kelp", "otter", "bay", "live cam"],
    },
    {
        "id": "shibuya",
        "title": "Shibuya Crossing Live",
        "channel_name": "Tokyo Shibuya 24/7 Cam",
        "category": "Cams",
        "handle": "@ANNnewsCH",
        "url": "https://www.youtube.com/@ANNnewsCH/streams",
        "fallback_channel_id": None,
        "keywords": ["shibuya", "渋谷", "scramble", "スクランブル"],
    },
    {
        "id": "times_square",
        "title": "Times Square NYC 4K",
        "channel_name": "EarthCam Live",
        "category": "Cams",
        "handle": "@earthcam",
        "url": "https://www.youtube.com/@earthcam/streams",
        "fallback_channel_id": None,
        "keywords": ["times square"],
    },
    # Music
    {
        "id": "jazz_cafe",
        "title": "Jazz & Coffee Shop BGM",
        "channel_name": "Cafe Music BGM",
        "category": "Music",
        "handle": "@cafemusicbgmchannel",
        "url": "https://www.youtube.com/@cafemusicbgmchannel/streams",
        "fallback_channel_id": None,
        "keywords": ["jazz", "coffee", "cafe", "bossa", "live"],
    },
    {
        "id": "lofi_girl",
        "title": "Lofi Girl Radio",
        "channel_name": "Lofi Girl",
        "category": "Music",
        "handle": "@LofiGirl",
        "url": "https://www.youtube.com/channel/UCSJ4gkVC6NrvII8umztf0Ow",
        "fallback_channel_id": "UCSJ4gkVC6NrvII8umztf0Ow",
        "keywords": ["lofi", "relax", "study"],
    },
]


def _extract_yt_initial_data(html_text: str) -> Optional[Dict[str, Any]]:
    for marker in ("var ytInitialData = ", 'window["ytInitialData"] = ', "ytInitialData = "):
        idx = html_text.find(marker)
        if idx < 0:
            continue
        start = html_text.find("{", idx + len(marker))
        if start < 0:
            continue
        depth = 0
        in_str = False
        esc = False
        for pos in range(start, min(len(html_text), start + 3_500_000)):
            ch = html_text[pos]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(html_text[start : pos + 1])
                        except json.JSONDecodeError:
                            break
    return None


def _collect_yt_stream_candidates(node: Any, out: List[Dict[str, Any]]) -> None:
    if isinstance(node, dict):
        for key in ("videoRenderer", "gridVideoRenderer"):
            vr = node.get(key)
            if isinstance(vr, dict) and vr.get("videoId"):
                vid = str(vr["videoId"])
                if not re.match(r"^[A-Za-z0-9_-]{11}$", vid):
                    continue
                title_obj = vr.get("title") or {}
                title_text = ""
                if isinstance(title_obj, dict):
                    if isinstance(title_obj.get("simpleText"), str):
                        title_text = title_obj["simpleText"]
                    elif isinstance(title_obj.get("runs"), list):
                        title_text = "".join(
                            str(r.get("text", "")) for r in title_obj["runs"] if isinstance(r, dict)
                        )
                blob = json.dumps(vr).lower()
                is_live = (
                    "badge_style_type_live_now" in blob
                    or '"style": "live"' in blob
                    or '"style":"live"' in blob
                    or "watching" in blob
                )
                out.append({"video_id": vid, "title": title_text.strip(), "is_live": is_live})
        for val in node.values():
            if isinstance(val, (dict, list)):
                _collect_yt_stream_candidates(val, out)
    elif isinstance(node, list):
        for item in node:
            if isinstance(item, (dict, list)):
                _collect_yt_stream_candidates(item, out)


def _extract_yt_base_url(raw_url_or_handle: str) -> Tuple[str, Optional[str]]:
    raw = (raw_url_or_handle or "").strip()
    if raw.startswith("@"):
        return f"https://www.youtube.com/{raw}", None
    safe = validate_outbound_url(raw, allowed_hosts={"youtube.com", "youtu.be"}, allow_subdomains=True)
    parsed = urlparse(safe)
    path = parsed.path or ""
    cid_match = re.search(r"/channel/(UC[A-Za-z0-9_-]{20,})", path)
    if cid_match:
        cid = cid_match.group(1)
        return f"https://www.youtube.com/channel/{cid}", cid
    handle_match = re.search(r"/@([A-Za-z0-9._-]+)", path)
    if handle_match:
        return f"https://www.youtube.com/@{handle_match.group(1)}", None
    c_match = re.search(r"^/(?:c|user)/([^/]+)", path)
    if c_match:
        return f"https://www.youtube.com/{c_match.group(1)}", None
    base_seg = path.strip("/").split("/")[0]
    if base_seg and base_seg not in ("watch", "embed", "live", "shorts", "playlist"):
        return f"https://www.youtube.com/{base_seg}", None
    return f"https://www.youtube.com{path.rstrip('/')}", None


def resolve_youtube_live_stream(
    handle_or_url: str,
    *,
    keywords: Optional[List[str]] = None,
    fallback_channel_id: Optional[str] = None,
    fallback_title: str = "YouTube Live Stream",
    fallback_channel: str = "YouTube",
    source_tag: str = "resolved",
    force: bool = False,
) -> DeskLiveStreamResolveResponse:
    kw_list = [k.strip().lower() for k in (keywords or []) if k and k.strip()]
    cache_key = f"{handle_or_url.strip().lower()}|{'|'.join(kw_list)}"
    now = time.time()
    if not force:
        cached = _DESK_STREAM_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _DESK_STREAM_CACHE_TTL_SEC:
            return cached[1]

    base_url, extracted_cid = _extract_yt_base_url(handle_or_url)
    channel_id = extracted_cid or fallback_channel_id
    video_id: Optional[str] = None
    resolved_title = fallback_title
    is_live = False

    def _safe_get(target: str) -> Optional[str]:
        validated = validate_outbound_url(target, allowed_hosts={"youtube.com", "youtu.be"}, allow_subdomains=True)
        try:
            resp = requests.get(validated, headers=_YT_HEADERS, timeout=10)
            if resp.status_code == 200 and resp.text:
                return resp.text
        except requests.RequestException:
            return None
        return None

    if kw_list:
        streams_html = _safe_get(f"{base_url}/streams")
        if streams_html:
            if not channel_id:
                m_cid = _YT_EXT_CID_RE.search(streams_html)
                if m_cid:
                    channel_id = m_cid.group(1)
            yt_data = _extract_yt_initial_data(streams_html)
            candidates: List[Dict[str, Any]] = []
            if yt_data:
                _collect_yt_stream_candidates(yt_data, candidates)
            if candidates:
                best: Optional[Dict[str, Any]] = None
                best_score = -1
                for idx_c, cand in enumerate(candidates):
                    t_low = cand["title"].lower()
                    kw_hit = any(k in t_low for k in kw_list)
                    score = (4 if cand["is_live"] else 0) + (2 if kw_hit else 0)
                    if score > best_score:
                        best_score = score
                        best = cand
                    elif score == best_score and best is None:
                        best = cand
                    if idx_c == 0 and best is None:
                        best = cand
                if best and (best["is_live"] or any(k in best["title"].lower() for k in kw_list)):
                    video_id = best["video_id"]
                    if best["title"]:
                        resolved_title = best["title"]
                    is_live = bool(best["is_live"])

    if not video_id:
        live_html = _safe_get(f"{base_url}/live")
        if live_html:
            if not channel_id:
                m_cid = _YT_EXT_CID_RE.search(live_html)
                if m_cid:
                    channel_id = m_cid.group(1)
            m_canon = _YT_CANONICAL_VID_RE.search(live_html)
            if m_canon:
                video_id = m_canon.group(1)
                is_live = True
            else:
                m_vid = _YT_WATCH_VID_RE.search(live_html)
                if m_vid and '"islivenow":true' in live_html.lower():
                    video_id = m_vid.group(1)
                    is_live = True
            m_title = _YT_TITLE_RE.search(live_html)
            if m_title and fallback_title == "YouTube Live Stream":
                resolved_title = m_title.group(1).strip()

    if video_id:
        result = DeskLiveStreamResolveResponse(
            title=resolved_title,
            channel_name=fallback_channel,
            embed_url=f"https://www.youtube.com/embed/{video_id}?autoplay=1&rel=0&modestbranding=1",
            watch_url=f"https://www.youtube.com/watch?v={video_id}",
            video_id=video_id,
            channel_id=channel_id,
            is_live=is_live,
            source=source_tag,
        )
        _store_desk_stream_cache(cache_key, now, result)
        return result

    if channel_id:
        result = DeskLiveStreamResolveResponse(
            title=resolved_title,
            channel_name=fallback_channel,
            embed_url=f"https://www.youtube.com/embed/live_stream?channel={channel_id}&autoplay=1",
            watch_url=f"https://www.youtube.com/channel/{channel_id}/live",
            video_id=None,
            channel_id=channel_id,
            is_live=True,
            source=source_tag,
        )
        _store_desk_stream_cache(cache_key, now, result)
        return result

    raise HTTPException(
        status_code=502,
        detail=f"Could not find an active YouTube live stream for '{fallback_title}'.",
    )


def list_desk_stream_presets() -> List[DeskLiveStreamPreset]:
    return [
        DeskLiveStreamPreset(
            id=p["id"],
            title=p["title"],
            channel_name=p["channel_name"],
            category=p["category"],
            handle=p["handle"],
            url=p["url"],
            fallback_channel_id=p.get("fallback_channel_id"),
        )
        for p in DESK_LIVE_STREAM_PRESETS
    ]


def resolve_desk_stream(payload: DeskLiveStreamResolveRequest) -> DeskLiveStreamResolveResponse:
    preset_id = (payload.preset_id or "").strip().lower()
    raw_url = (payload.url or "").strip()

    if preset_id:
        preset = next((p for p in DESK_LIVE_STREAM_PRESETS if p["id"] == preset_id), None)
        if not preset:
            raise HTTPException(status_code=404, detail=f"Unknown live stream preset '{preset_id}'.")
        return resolve_youtube_live_stream(
            preset["handle"],
            keywords=preset.get("keywords"),
            fallback_channel_id=preset.get("fallback_channel_id"),
            fallback_title=preset["title"],
            fallback_channel=preset["channel_name"],
            source_tag=preset["category"],
            force=payload.force,
        )

    if not raw_url:
        raise HTTPException(status_code=400, detail="Either preset_id or url is required.")

    try:
        return resolve_youtube_live_stream(
            raw_url,
            fallback_title=raw_url,
            fallback_channel="YouTube Live",
            source_tag="Live URL",
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
