from __future__ import annotations

import random
import re
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse, Response
import requests

router = APIRouter(prefix="/api/media/twitch", tags=["media-twitch"])

TWITCH_GQL_URL = "https://gql.twitch.tv/gql"
TWITCH_WEB_CLIENT_ID = "kimne78kx3ncx6brgo4mv6wki5h1ko"
TWITCH_USHER_LIVE_URL = "https://usher.ttvnw.net/api/channel/hls/{channel}.m3u8"
TWITCH_USHER_VOD_URL = "https://usher.ttvnw.net/vod/{vod_id}.m3u8"

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_CHANNEL_RE = re.compile(r"^[a-zA-Z0-9_]{1,40}$")
_VOD_RE = re.compile(r"^\d{1,20}$")
_CLIP_RE = re.compile(r"^[a-zA-Z0-9_-]{3,140}$")

_STREAM_TOKEN_QUERY = """
query PlaybackAccessToken_Live($login: String!) {
  streamPlaybackAccessToken(
    channelName: $login,
    params: { platform: "web", playerBackend: "mediaplayer", playerType: "site" }
  ) {
    value
    signature
  }
}
"""

_VOD_TOKEN_QUERY = """
query PlaybackAccessToken_Vod($vodID: ID!) {
  videoPlaybackAccessToken(
    id: $vodID,
    params: { platform: "web", playerBackend: "mediaplayer", playerType: "site" }
  ) {
    value
    signature
  }
}
"""

_CLIP_QUERY = """
query ClipPlaybackAccess($slug: ID!) {
  clip(slug: $slug) {
    title
    playbackAccessToken(
      params: { platform: "web", playerBackend: "mediaplayer", playerType: "site" }
    ) {
      signature
      value
    }
    videoQualities {
      quality
      frameRate
      sourceURL
    }
  }
}
"""


def _gql_headers() -> Dict[str, str]:
    return {
        "Client-ID": TWITCH_WEB_CLIENT_ID,
        "User-Agent": _USER_AGENT,
        "Accept": "application/json",
    }


def _fetch_gql(query: str, variables: Dict[str, Any]) -> Dict[str, Any]:
    resp = requests.post(
        TWITCH_GQL_URL,
        headers=_gql_headers(),
        json={"query": query, "variables": variables},
        timeout=10,
    )
    resp.encoding = "utf-8"
    if resp.status_code >= 400:
        raise RuntimeError(f"Twitch GQL returned HTTP {resp.status_code}")
    payload = resp.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Invalid Twitch GQL response payload")
    return payload


def _fetch_usher_playlist(url: str, *, token: str, sig: str) -> str:
    params = {
        "client_id": TWITCH_WEB_CLIENT_ID,
        "token": token,
        "sig": sig,
        "allow_source": "true",
        "allow_audio_only": "true",
        "fast_bread": "true",
        "player_backend": "mediaplayer",
        "p": str(random.randint(100000, 9999999)),
    }
    resp = requests.get(
        url,
        params=params,
        headers={"User-Agent": _USER_AGENT, "Accept": "application/vnd.apple.mpegurl,*/*"},
        timeout=10,
    )
    resp.encoding = "utf-8"
    if resp.status_code == 404:
        raise LookupError("Twitch stream is offline or unavailable")
    if resp.status_code >= 400:
        raise RuntimeError(f"Twitch Usher returned HTTP {resp.status_code}")
    body = resp.text or ""
    if "#EXTM3U" not in body:
        raise RuntimeError("Twitch Usher response did not contain an HLS playlist")
    return body


def fetch_twitch_live_m3u8(channel: str) -> str:
    """Resolve a live Twitch channel's master HLS playlist for LAN playback."""
    clean = (channel or "").strip().lower()
    if not _CHANNEL_RE.match(clean):
        raise ValueError("Invalid Twitch channel login.")
    data = _fetch_gql(_STREAM_TOKEN_QUERY, {"login": clean})
    tok = (data.get("data") or {}).get("streamPlaybackAccessToken")
    if not isinstance(tok, dict) or not tok.get("value") or not tok.get("signature"):
        raise LookupError(f"No playback token for Twitch channel '{clean}'.")
    usher_url = TWITCH_USHER_LIVE_URL.format(channel=clean)
    return _fetch_usher_playlist(usher_url, token=str(tok["value"]), sig=str(tok["signature"]))


def fetch_twitch_vod_m3u8(vod_id: str) -> str:
    """Resolve a Twitch VOD master HLS playlist for LAN playback."""
    clean = (vod_id or "").strip()
    if not _VOD_RE.match(clean):
        raise ValueError("Invalid Twitch VOD ID.")
    data = _fetch_gql(_VOD_TOKEN_QUERY, {"vodID": clean})
    tok = (data.get("data") or {}).get("videoPlaybackAccessToken")
    if not isinstance(tok, dict) or not tok.get("value") or not tok.get("signature"):
        raise LookupError(f"No playback token for Twitch VOD '{clean}'.")
    usher_url = TWITCH_USHER_VOD_URL.format(vod_id=clean)
    return _fetch_usher_playlist(usher_url, token=str(tok["value"]), sig=str(tok["signature"]))


def _pick_best_clip_quality(qualities: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(qualities, list) or not qualities:
        return None
    best_item: Optional[Dict[str, Any]] = None
    best_score = -1
    for item in qualities:
        if not isinstance(item, dict) or not item.get("sourceURL"):
            continue
        q_raw = str(item.get("quality") or "0")
        try:
            q_num = int(re.sub(r"\D+", "", q_raw) or "0")
        except ValueError:
            q_num = 0
        if q_num > best_score:
            best_score = q_num
            best_item = item
    return best_item


def resolve_twitch_clip_mp4(slug: str) -> Dict[str, Any]:
    """Resolve a signed Twitch clip MP4 URL from its slug."""
    clean = (slug or "").strip()
    if not _CLIP_RE.match(clean):
        raise ValueError("Invalid Twitch clip slug.")
    data = _fetch_gql(_CLIP_QUERY, {"slug": clean})
    clip = (data.get("data") or {}).get("clip")
    if not isinstance(clip, dict):
        raise LookupError(f"Twitch clip '{clean}' not found.")
    tok = clip.get("playbackAccessToken") or {}
    sig = str(tok.get("signature") or "").strip()
    val = str(tok.get("value") or "").strip()
    best = _pick_best_clip_quality(clip.get("videoQualities"))
    if not sig or not val or best is None:
        raise LookupError(f"Playable MP4 stream unavailable for clip '{clean}'.")
    source_url = str(best["sourceURL"]).strip()
    sep = "&" if "?" in source_url else "?"
    signed_url = f"{source_url}{sep}{urlencode({'sig': sig, 'token': val})}"
    return {
        "slug": clean,
        "title": str(clip.get("title") or clean),
        "quality": str(best.get("quality") or ""),
        "mp4_url": signed_url,
    }


def _map_relay_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    return HTTPException(status_code=502, detail=f"Twitch relay error: {exc}")


@router.get("/live/{channel}.m3u8")
def get_twitch_live_m3u8(channel: str):
    try:
        m3u8 = fetch_twitch_live_m3u8(channel)
    except (ValueError, LookupError, RuntimeError, requests.RequestException) as exc:
        raise _map_relay_error(exc) from exc
    return Response(
        content=m3u8,
        media_type="application/vnd.apple.mpegurl; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/vod/{vod_id}.m3u8")
def get_twitch_vod_m3u8(vod_id: str):
    try:
        m3u8 = fetch_twitch_vod_m3u8(vod_id)
    except (ValueError, LookupError, RuntimeError, requests.RequestException) as exc:
        raise _map_relay_error(exc) from exc
    return Response(
        content=m3u8,
        media_type="application/vnd.apple.mpegurl; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/clip/{slug}.mp4")
def redirect_twitch_clip_mp4(slug: str):
    try:
        resolved = resolve_twitch_clip_mp4(slug)
    except (ValueError, LookupError, RuntimeError, requests.RequestException) as exc:
        raise _map_relay_error(exc) from exc
    return RedirectResponse(
        url=resolved["mp4_url"],
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/clip/{slug}")
def get_twitch_clip_info(slug: str):
    try:
        return resolve_twitch_clip_mp4(slug)
    except (ValueError, LookupError, RuntimeError, requests.RequestException) as exc:
        raise _map_relay_error(exc) from exc
