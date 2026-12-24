import base64
import hashlib
import html
import json
import math
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from urllib.parse import urlencode

import requests
from fastapi import HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import database

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8080/api/system/spotify/callback"


def _default_redirect_uri() -> str:
    port = (os.environ.get("PORT") or "8080").strip() or "8080"
    return f"http://127.0.0.1:{port}/api/system/spotify/callback"
SPOTIFY_SCOPES = " ".join(
    [
        "user-read-playback-state",
        "user-modify-playback-state",
        "user-read-currently-playing",
        "playlist-read-private",
        "playlist-read-collaborative",
        "user-library-read",
        "user-library-modify",
        "user-read-recently-played",
        "user-read-private",
    ]
)
SPOTIFY_AUTH_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_BASE = "https://api.spotify.com/v1"

_PKCE_STATES: Dict[str, Dict[str, Any]] = {}
_PKCE_LOCK = threading.Lock()
_TOKEN_REFRESH_LOCK = threading.Lock()
_PKCE_TTL_SECONDS = 900

_MADE_FOR_YOU_CACHE_TTL_SEC = 600
_PLAYER_CACHE_TTL_SEC = 2.0
_DEVICES_CACHE_TTL_SEC = 15.0
_MADE_FOR_YOU_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_PLAYER_CACHE: Optional[Tuple[float, Dict[str, Any]]] = None
_DEVICES_CACHE: Optional[Tuple[float, List[Dict[str, Any]]]] = None
_MEDIA_CACHE_LOCK = threading.Lock()

_SPOTIFY_COOLDOWN_DEFAULT_SEC = 30.0
_SPOTIFY_COOLDOWN_MIN_SEC = 5.0
_SPOTIFY_COOLDOWN_MAX_SEC = 300.0
_SPOTIFY_COOLDOWN_LOCK = threading.Lock()
_SPOTIFY_COOLDOWN_BY_DB: Dict[str, float] = {}


def _db_cooldown_key() -> str:
    return str(Path(database.DB_PATH).resolve())


def clear_spotify_cooldown() -> None:
    """Clear any active 429 rate-limit cooldown for the active SQLite database."""
    key = _db_cooldown_key()
    with _SPOTIFY_COOLDOWN_LOCK:
        _SPOTIFY_COOLDOWN_BY_DB.pop(key, None)


def _check_spotify_cooldown() -> None:
    key = _db_cooldown_key()
    now = time.time()
    with _SPOTIFY_COOLDOWN_LOCK:
        until = _SPOTIFY_COOLDOWN_BY_DB.get(key, 0.0)
        if until <= now:
            if key in _SPOTIFY_COOLDOWN_BY_DB:
                _SPOTIFY_COOLDOWN_BY_DB.pop(key, None)
            return
        remaining = max(1, int(math.ceil(until - now)))
    raise HTTPException(
        status_code=429,
        detail=f"Spotify rate limit active; backing off for {remaining}s.",
    )


def _record_spotify_cooldown(resp: Any) -> int:
    headers = getattr(resp, "headers", None) or {}
    raw_retry = None
    if isinstance(headers, dict) or hasattr(headers, "get"):
        raw_retry = headers.get("Retry-After")
        if raw_retry is None:
            raw_retry = headers.get("retry-after")
    wait_sec = _SPOTIFY_COOLDOWN_DEFAULT_SEC
    if raw_retry is not None:
        try:
            wait_sec = float(str(raw_retry).strip())
        except (TypeError, ValueError):
            wait_sec = _SPOTIFY_COOLDOWN_DEFAULT_SEC
    wait_sec = max(_SPOTIFY_COOLDOWN_MIN_SEC, min(_SPOTIFY_COOLDOWN_MAX_SEC, wait_sec))
    key = _db_cooldown_key()
    with _SPOTIFY_COOLDOWN_LOCK:
        _SPOTIFY_COOLDOWN_BY_DB[key] = time.time() + wait_sec
    return max(1, int(math.ceil(wait_sec)))


def _clear_playback_caches(include_devices: bool = True) -> None:
    """Reset short-lived player/devices caches and, when full, 429 cooldown state."""
    global _PLAYER_CACHE, _DEVICES_CACHE
    with _MEDIA_CACHE_LOCK:
        _PLAYER_CACHE = None
        if include_devices:
            _DEVICES_CACHE = None
    if include_devices:
        clear_spotify_cooldown()


class SpotifyConfigRequest(BaseModel):
    client_id: str
    client_secret: Optional[str] = None
    clear_client_secret: bool = False
    redirect_uri: Optional[str] = None


class SpotifyDisconnectRequest(BaseModel):
    clear_config: bool = False


class SpotifyControlRequest(BaseModel):
    action: Literal[
        "play",
        "pause",
        "next",
        "previous",
        "seek",
        "volume",
        "shuffle",
        "repeat",
        "transfer",
    ]
    device_id: Optional[str] = None
    position_ms: Optional[int] = None
    volume_percent: Optional[int] = None
    shuffle: Optional[bool] = None
    repeat: Optional[Literal["off", "context", "track"]] = None
    context_uri: Optional[str] = None
    uris: Optional[List[str]] = None
    offset_position: Optional[int] = None
    play_on_transfer: bool = True


class SpotifyPinMixRequest(BaseModel):
    url_or_uri: str
    label: Optional[str] = None


class SpotifyLikeRequest(BaseModel):
    uri: str
    liked: bool


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mask_secret(value: str) -> str:
    clean = (value or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "****"
    return f"{clean[:4]}...{clean[-4:]}"


def _normalize_redirect_uri(uri: Optional[str]) -> str:
    clean = (uri or "").strip() or _default_redirect_uri()
    if clean.startswith("http://localhost:"):
        clean = "http://127.0.0.1:" + clean[len("http://localhost:") :]
    elif clean == "http://localhost":
        clean = "http://127.0.0.1"
    return clean


def _ensure_spotify_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS spotify_auth (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            client_id TEXT NOT NULL DEFAULT '',
            client_secret TEXT NOT NULL DEFAULT '',
            redirect_uri TEXT NOT NULL DEFAULT 'http://127.0.0.1:8080/api/system/spotify/callback',
            access_token TEXT NOT NULL DEFAULT '',
            refresh_token TEXT NOT NULL DEFAULT '',
            expires_at INTEGER NOT NULL DEFAULT 0,
            scope TEXT NOT NULL DEFAULT '',
            user_id TEXT NOT NULL DEFAULT '',
            user_display_name TEXT NOT NULL DEFAULT '',
            user_product TEXT NOT NULL DEFAULT '',
            user_image_url TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO spotify_auth (id, redirect_uri)
        VALUES (1, ?)
        """,
        (_default_redirect_uri(),),
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS spotify_pinned_mixes (
            id TEXT PRIMARY KEY,
            uri TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            owner TEXT NOT NULL DEFAULT 'Spotify',
            image_url TEXT NOT NULL DEFAULT '',
            external_url TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.commit()


def _load_auth_row(conn) -> Dict[str, Any]:
    _ensure_spotify_table(conn)
    row = conn.execute("SELECT * FROM spotify_auth WHERE id = 1").fetchone()
    if row is None:
        return {
            "client_id": "",
            "client_secret": "",
            "redirect_uri": _default_redirect_uri(),
            "access_token": "",
            "refresh_token": "",
            "expires_at": 0,
            "scope": "",
            "user_id": "",
            "user_display_name": "",
            "user_product": "",
            "user_image_url": "",
            "updated_at": "",
        }
    return dict(row)


def _status_from_row(row: Dict[str, Any]) -> Dict[str, Any]:
    client_id = str(row.get("client_id") or "").strip()
    client_secret = str(row.get("client_secret") or "").strip()
    access_token = str(row.get("access_token") or "").strip()
    refresh_token = str(row.get("refresh_token") or "").strip()
    user_product = str(row.get("user_product") or "").strip().lower()
    connected = bool(client_id and (access_token or refresh_token))
    return {
        "configured": bool(client_id),
        "connected": connected,
        "client_id_masked": _mask_secret(client_id),
        "has_client_secret": bool(client_secret),
        "redirect_uri": _normalize_redirect_uri(row.get("redirect_uri")),
        "user_id": str(row.get("user_id") or ""),
        "user_display_name": str(row.get("user_display_name") or ""),
        "user_product": user_product,
        "is_premium": user_product == "premium",
        "user_image_url": str(row.get("user_image_url") or ""),
        "scopes": str(row.get("scope") or ""),
        "can_modify_library": "user-library-modify" in str(row.get("scope") or "").split(),
        "updated_at": str(row.get("updated_at") or ""),
    }


def _make_pkce_pair() -> Tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _prune_pkce_states_locked(now: float) -> None:
    expired = [k for k, v in _PKCE_STATES.items() if now - float(v.get("created_at", 0)) > _PKCE_TTL_SECONDS]
    for k in expired:
        _PKCE_STATES.pop(k, None)


def _extract_spotify_error(resp: requests.Response) -> Tuple[str, str]:
    reason = ""
    msg = ""
    try:
        data = resp.json()
        err = data.get("error")
        if isinstance(err, dict):
            msg = str(err.get("message") or "")
            reason = str(err.get("reason") or "")
        elif isinstance(err, str):
            msg = str(data.get("error_description") or err)
            reason = err
    except Exception:
        msg = (resp.text or "").strip()[:300]
    return reason, msg


def _refresh_access_token(conn, row: Dict[str, Any]) -> str:
    client_id = str(row.get("client_id") or "").strip()
    client_secret = str(row.get("client_secret") or "").strip()
    refresh_token = str(row.get("refresh_token") or "").strip()
    if not client_id or not refresh_token:
        raise HTTPException(status_code=401, detail="Spotify refresh token is missing. Please reconnect Spotify.")

    payload: Dict[str, str] = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
    }
    if client_secret:
        payload["client_secret"] = client_secret

    try:
        resp = requests.post(SPOTIFY_TOKEN_URL, data=payload, timeout=12)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Spotify token server: {exc}") from exc

    if resp.status_code >= 400:
        _, msg = _extract_spotify_error(resp)
        if resp.status_code in (400, 401):
            conn.execute(
                "UPDATE spotify_auth SET access_token = '', refresh_token = '', expires_at = 0, updated_at = ? WHERE id = 1",
                (_utc_now_iso(),),
            )
            conn.commit()
            raise HTTPException(
                status_code=401,
                detail=f"Spotify session expired ({msg or 're-authentication required'}). Please reconnect Spotify.",
            )
        raise HTTPException(status_code=resp.status_code, detail=msg or "Failed to refresh Spotify token.")

    data = resp.json()
    new_access = str(data.get("access_token") or "").strip()
    if not new_access:
        raise HTTPException(status_code=502, detail="Spotify token refresh returned no access_token.")
    new_refresh = str(data.get("refresh_token") or "").strip() or refresh_token
    expires_in = int(data.get("expires_in") or 3600)
    expires_at = int(time.time()) + max(60, expires_in)
    scope = str(data.get("scope") or row.get("scope") or "")

    conn.execute(
        """
        UPDATE spotify_auth
        SET access_token = ?, refresh_token = ?, expires_at = ?, scope = ?, updated_at = ?
        WHERE id = 1
        """,
        (new_access, new_refresh, expires_at, scope, _utc_now_iso()),
    )
    conn.commit()
    return new_access


def _spotify_request(
    method: str,
    path: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    timeout: int = 12,
) -> Tuple[int, Any]:
    """Execute an authenticated Spotify Web API request with token refresh and 429 cooldown protection."""
    _check_spotify_cooldown()

    conn = database.get_connection()
    try:
        row = _load_auth_row(conn)
        access_token = str(row.get("access_token") or "").strip()
        refresh_token = str(row.get("refresh_token") or "").strip()
        expires_at = int(row.get("expires_at") or 0)
        if not str(row.get("client_id") or "").strip() or (not access_token and not refresh_token):
            raise HTTPException(status_code=401, detail="Spotify is not connected.")

        if (not access_token or time.time() >= expires_at - 60) and refresh_token:
            with _TOKEN_REFRESH_LOCK:
                fresh_row = _load_auth_row(conn)
                fresh_exp = int(fresh_row.get("expires_at") or 0)
                fresh_tok = str(fresh_row.get("access_token") or "").strip()
                if not fresh_tok or time.time() >= fresh_exp - 60:
                    access_token = _refresh_access_token(conn, fresh_row)
                else:
                    access_token = fresh_tok
    finally:
        conn.close()

    url = f"{SPOTIFY_API_BASE}{path}"

    def _do_call(token: str) -> requests.Response:
        return requests.request(
            method,
            url,
            headers={"Authorization": f"Bearer {token}"},
            params=params,
            json=json_body,
            timeout=timeout,
        )

    try:
        resp = _do_call(access_token)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Spotify API request failed: {exc}") from exc

    if resp.status_code == 401:
        with _TOKEN_REFRESH_LOCK:
            conn = database.get_connection()
            try:
                latest_row = _load_auth_row(conn)
                if str(latest_row.get("refresh_token") or "").strip():
                    access_token = _refresh_access_token(conn, latest_row)
                else:
                    raise HTTPException(status_code=401, detail="Spotify session expired. Please reconnect.")
            finally:
                conn.close()
        try:
            resp = _do_call(access_token)
        except requests.RequestException as exc:
            raise HTTPException(status_code=502, detail=f"Spotify API request failed: {exc}") from exc

    if resp.status_code == 429:
        wait_sec = _record_spotify_cooldown(resp)
        raise HTTPException(
            status_code=429,
            detail=f"Spotify rate limit reached. Backing off for {wait_sec}s.",
        )

    if resp.status_code == 204 or not (resp.content or b"").strip():
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=f"Spotify error ({resp.status_code}).")
        return resp.status_code, None

    if resp.status_code >= 400:
        reason, msg = _extract_spotify_error(resp)
        if reason == "NO_ACTIVE_DEVICE" or (resp.status_code == 404 and "no active device" in msg.lower()):
            raise HTTPException(
                status_code=404,
                detail="NO_ACTIVE_DEVICE: Open Spotify on your PC or pick an available device above.",
            )
        if reason == "PREMIUM_REQUIRED" or (resp.status_code == 403 and "premium" in msg.lower()):
            raise HTTPException(
                status_code=403,
                detail="PREMIUM_REQUIRED: Spotify Web API playback control requires Spotify Premium.",
            )
        raise HTTPException(status_code=resp.status_code, detail=msg or f"Spotify API error ({resp.status_code}).")

    try:
        return resp.status_code, resp.json()
    except Exception:
        return resp.status_code, None


def _pick_image(images: Any) -> str:
    if not isinstance(images, list) or not images:
        return ""
    first = images[0]
    if isinstance(first, dict):
        return str(first.get("url") or "")
    return ""


def _normalize_track(track_obj: Any, played_at: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not isinstance(track_obj, dict):
        return None
    uri = str(track_obj.get("uri") or "").strip()
    if not uri or track_obj.get("is_local"):
        return None

    item_type = str(track_obj.get("type") or "track")
    album = track_obj.get("album") if isinstance(track_obj.get("album"), dict) else {}
    show = track_obj.get("show") if isinstance(track_obj.get("show"), dict) else {}
    artists_list = track_obj.get("artists") if isinstance(track_obj.get("artists"), list) else []
    artists = ", ".join(str(a.get("name") or "").strip() for a in artists_list if isinstance(a, dict) and a.get("name"))
    if not artists and show:
        artists = str(show.get("publisher") or show.get("name") or "")

    album_name = str(album.get("name") or show.get("name") or "")
    album_art = _pick_image(album.get("images")) or _pick_image(track_obj.get("images")) or _pick_image(show.get("images"))
    external_urls = track_obj.get("external_urls") if isinstance(track_obj.get("external_urls"), dict) else {}

    out: Dict[str, Any] = {
        "id": str(track_obj.get("id") or uri),
        "uri": uri,
        "name": str(track_obj.get("name") or "Untitled Track"),
        "artists": artists or "Unknown Artist",
        "album_name": album_name,
        "album_art_url": album_art,
        "duration_ms": int(track_obj.get("duration_ms") or 0),
        "external_url": str(external_urls.get("spotify") or ""),
        "item_type": item_type,
    }
    if played_at:
        out["played_at"] = played_at
    return out


def _normalize_playlist(pl_obj: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(pl_obj, dict):
        return None
    pid = str(pl_obj.get("id") or "").strip()
    uri = str(pl_obj.get("uri") or "").strip()
    if not pid or not uri:
        return None
    owner = pl_obj.get("owner") if isinstance(pl_obj.get("owner"), dict) else {}
    tracks = pl_obj.get("tracks") if isinstance(pl_obj.get("tracks"), dict) else {}
    ext = pl_obj.get("external_urls") if isinstance(pl_obj.get("external_urls"), dict) else {}
    return {
        "id": pid,
        "uri": uri,
        "name": str(pl_obj.get("name") or "Untitled Playlist"),
        "description": str(pl_obj.get("description") or ""),
        "owner": str(owner.get("display_name") or owner.get("id") or ""),
        "track_count": int(tracks.get("total") or 0),
        "image_url": _pick_image(pl_obj.get("images")),
        "external_url": str(ext.get("spotify") or ""),
    }


def _normalize_album(al_obj: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(al_obj, dict):
        return None
    aid = str(al_obj.get("id") or "").strip()
    uri = str(al_obj.get("uri") or "").strip()
    if not aid or not uri:
        return None
    artists_list = al_obj.get("artists") if isinstance(al_obj.get("artists"), list) else []
    artists = ", ".join(str(a.get("name") or "").strip() for a in artists_list if isinstance(a, dict) and a.get("name"))
    ext = al_obj.get("external_urls") if isinstance(al_obj.get("external_urls"), dict) else {}
    return {
        "id": aid,
        "uri": uri,
        "name": str(al_obj.get("name") or "Untitled Album"),
        "artists": artists or "Unknown Artist",
        "release_date": str(al_obj.get("release_date") or ""),
        "total_tracks": int(al_obj.get("total_tracks") or 0),
        "image_url": _pick_image(al_obj.get("images")),
        "external_url": str(ext.get("spotify") or ""),
    }


def _normalize_artist(ar_obj: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(ar_obj, dict):
        return None
    aid = str(ar_obj.get("id") or "").strip()
    uri = str(ar_obj.get("uri") or "").strip()
    if not aid or not uri:
        return None
    followers = ar_obj.get("followers") if isinstance(ar_obj.get("followers"), dict) else {}
    ext = ar_obj.get("external_urls") if isinstance(ar_obj.get("external_urls"), dict) else {}
    genres = [str(g) for g in (ar_obj.get("genres") or []) if isinstance(g, str)][:4]
    return {
        "id": aid,
        "uri": uri,
        "name": str(ar_obj.get("name") or "Unknown Artist"),
        "image_url": _pick_image(ar_obj.get("images")),
        "genres": genres,
        "followers": int(followers.get("total") or 0),
        "external_url": str(ext.get("spotify") or ""),
    }


def _callback_html(ok: bool, message: str, user_display_name: str = "") -> HTMLResponse:
    safe_msg = html.escape(message)
    payload = json.dumps(
        {
            "type": "credenza_spotify_auth",
            "ok": ok,
            "error": "" if ok else message,
            "user_display_name": user_display_name,
        }
    )
    accent = "#10b981" if ok else "#f43f5e"
    title = "Spotify Connected" if ok else "Spotify Connection Failed"
    auto_close_script = "setTimeout(function() { window.close(); }, 900);" if ok else ""
    body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{title} · Credenza</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #090d16;
      color: #f1f5f9;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    .card {{
      max-width: 440px;
      padding: 28px 32px;
      border-radius: 16px;
      background: #111827;
      border: 1px solid rgba(148, 163, 184, 0.25);
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
      text-align: center;
    }}
    .badge {{
      display: inline-block;
      padding: 4px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: {accent};
      border: 1px solid {accent};
      margin-bottom: 12px;
    }}
    h1 {{ margin: 0 0 10px; font-size: 20px; }}
    p {{ margin: 0 0 18px; color: #cbd5e1; font-size: 14px; line-height: 1.5; }}
    button {{
      padding: 9px 18px;
      border-radius: 10px;
      border: 1px solid rgba(148, 163, 184, 0.35);
      background: #1e293b;
      color: #f8fafc;
      font-weight: 600;
      cursor: pointer;
    }}
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">Credenza Desk · Spotify</div>
    <h1>{title}</h1>
    <p>{safe_msg}</p>
    <button onclick="window.close()">Close Window</button>
  </div>
  <script>
    (function() {{
      var data = {payload};
      try {{
        if (window.opener && !window.opener.closed) {{
          window.opener.postMessage(data, "*");
        }}
      }} catch (e) {{}}
      try {{
        if (typeof BroadcastChannel !== "undefined") {{
          var ch = new BroadcastChannel("credenza-spotify");
          ch.postMessage(data);
          ch.close();
        }}
      }} catch (e) {{}}
      {auto_close_script}
    }})();
  </script>
</body>
</html>"""
    return HTMLResponse(content=body, status_code=200 if ok else 400)


def _parse_spotify_track_uri(raw: str) -> Tuple[str, str]:
    text = (raw or "").strip()
    if not text:
        return "", ""
    m_uri = re.match(r"^spotify:track:([A-Za-z0-9]+)$", text)
    if m_uri:
        tid = m_uri.group(1)
        return f"spotify:track:{tid}", tid
    m_url = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?track/([A-Za-z0-9]+)", text)
    if m_url:
        tid = m_url.group(1)
        return f"spotify:track:{tid}", tid
    if re.match(r"^[A-Za-z0-9]{16,32}$", text):
        return f"spotify:track:{text}", text
    return "", ""


def _is_made_for_you_playlist(pl: Dict[str, Any]) -> bool:
    name = str(pl.get("name") or "").strip().lower()
    owner = str(pl.get("owner") or "").strip().lower()
    if owner == "spotify":
        return True
    keywords = (
        "daily mix",
        "discover weekly",
        "release radar",
        "daylist",
        "on repeat",
        "repeat rewind",
        "time capsule",
        "made for",
        "your top songs",
        "blend",
    )
    if any(kw in name for kw in keywords):
        return True
    if name.endswith(" mix") or " mix " in name:
        return True
    return False


def _made_for_you_rank(pl: Dict[str, Any]) -> Tuple[int, str]:
    name = str(pl.get("name") or "").strip().lower()
    if "discover weekly" in name:
        return (0, name)
    if "release radar" in name:
        return (1, name)
    if "daylist" in name:
        return (2, name)
    m_daily = re.search(r"daily mix\s*(\d+)", name)
    if m_daily:
        return (3, f"{int(m_daily.group(1)):02d}-{name}")
    if "on repeat" in name or "repeat rewind" in name:
        return (4, name)
    if "time capsule" in name or "your top songs" in name:
        return (5, name)
    return (6, name)


def _parse_spotify_playlist_id(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    m_uri = re.match(r"^spotify:playlist:([A-Za-z0-9]+)$", text)
    if m_uri:
        return m_uri.group(1)
    m_url = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?playlist/([A-Za-z0-9]+)", text)
    if m_url:
        return m_url.group(1)
    if re.match(r"^[A-Za-z0-9]{16,32}$", text):
        return text
    return ""


def get_status() -> Dict[str, Any]:
    conn = database.get_connection()
    try:
        return _status_from_row(_load_auth_row(conn))
    finally:
        conn.close()


def save_config(payload: SpotifyConfigRequest) -> Dict[str, Any]:
    client_id = (payload.client_id or "").strip()
    if not client_id:
        raise HTTPException(status_code=400, detail="Spotify Client ID cannot be empty.")

    redirect_uri = _normalize_redirect_uri(payload.redirect_uri)
    conn = database.get_connection()
    try:
        existing = _load_auth_row(conn)
        prev_client_id = str(existing.get("client_id") or "").strip()
        next_secret = str(existing.get("client_secret") or "").strip()
        if payload.clear_client_secret:
            next_secret = ""
        elif payload.client_secret is not None and payload.client_secret.strip():
            next_secret = payload.client_secret.strip()

        if prev_client_id and prev_client_id != client_id:
            conn.execute(
                """
                UPDATE spotify_auth
                SET client_id = ?, client_secret = ?, redirect_uri = ?,
                    access_token = '', refresh_token = '', expires_at = 0,
                    scope = '', user_id = '', user_display_name = '',
                    user_product = '', user_image_url = '', updated_at = ?
                WHERE id = 1
                """,
                (client_id, next_secret, redirect_uri, _utc_now_iso()),
            )
        else:
            conn.execute(
                """
                UPDATE spotify_auth
                SET client_id = ?, client_secret = ?, redirect_uri = ?, updated_at = ?
                WHERE id = 1
                """,
                (client_id, next_secret, redirect_uri, _utc_now_iso()),
            )
        conn.commit()
        with _MEDIA_CACHE_LOCK:
            _MADE_FOR_YOU_CACHE.clear()
        _clear_playback_caches(include_devices=True)
        return _status_from_row(_load_auth_row(conn))
    finally:
        conn.close()


def build_auth_url(show_dialog: bool = False) -> Dict[str, Any]:
    conn = database.get_connection()
    try:
        row = _load_auth_row(conn)
        client_id = str(row.get("client_id") or "").strip()
        redirect_uri = _normalize_redirect_uri(row.get("redirect_uri"))
    finally:
        conn.close()

    if not client_id:
        raise HTTPException(status_code=400, detail="Save your Spotify Client ID first before connecting.")

    state = secrets.token_urlsafe(24)
    verifier, challenge = _make_pkce_pair()
    now = time.time()
    with _PKCE_LOCK:
        _prune_pkce_states_locked(now)
        _PKCE_STATES[state] = {
            "verifier": verifier,
            "redirect_uri": redirect_uri,
            "created_at": now,
        }

    params: Dict[str, str] = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
        "state": state,
        "scope": SPOTIFY_SCOPES,
    }
    if show_dialog:
        params["show_dialog"] = "true"

    return {
        "auth_url": f"{SPOTIFY_AUTH_URL}?{urlencode(params)}",
        "redirect_uri": redirect_uri,
        "state": state,
    }


def complete_oauth_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
) -> HTMLResponse:
    if error:
        return _callback_html(False, f"Spotify authorization was denied or cancelled ({error}).")
    if not code or not state:
        return _callback_html(False, "Missing authorization code or state parameter from Spotify.")

    with _PKCE_LOCK:
        _prune_pkce_states_locked(time.time())
        pkce_entry = _PKCE_STATES.pop(state, None)

    if not pkce_entry:
        return _callback_html(False, "OAuth state expired or already used. Close this tab and click Connect again.")

    conn = database.get_connection()
    try:
        row = _load_auth_row(conn)
        client_id = str(row.get("client_id") or "").strip()
        client_secret = str(row.get("client_secret") or "").strip()
        redirect_uri = str(pkce_entry.get("redirect_uri") or _normalize_redirect_uri(row.get("redirect_uri")))
    finally:
        conn.close()

    if not client_id:
        return _callback_html(False, "Spotify Client ID is not configured in Credenza.")

    token_payload: Dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": str(pkce_entry["verifier"]),
    }
    if client_secret:
        token_payload["client_secret"] = client_secret

    try:
        token_resp = requests.post(SPOTIFY_TOKEN_URL, data=token_payload, timeout=12)
    except requests.RequestException as exc:
        return _callback_html(False, f"Could not reach Spotify token server: {exc}")

    if token_resp.status_code >= 400:
        _, msg = _extract_spotify_error(token_resp)
        return _callback_html(
            False,
            f"Token exchange failed: {msg or f'HTTP {token_resp.status_code}'}. Verify Redirect URI matches {redirect_uri}.",
        )

    token_data = token_resp.json()
    access_token = str(token_data.get("access_token") or "").strip()
    refresh_token = str(token_data.get("refresh_token") or "").strip()
    if not access_token:
        return _callback_html(False, "Spotify returned an empty access token.")

    expires_in = int(token_data.get("expires_in") or 3600)
    expires_at = int(time.time()) + max(60, expires_in)
    scope = str(token_data.get("scope") or SPOTIFY_SCOPES)

    user_id = ""
    user_display_name = ""
    user_product = ""
    user_image_url = ""
    try:
        me_resp = requests.get(
            f"{SPOTIFY_API_BASE}/me",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        if me_resp.status_code < 400:
            me = me_resp.json()
            user_id = str(me.get("id") or "")
            user_display_name = str(me.get("display_name") or user_id or "Spotify Listener")
            user_product = str(me.get("product") or "")
            user_image_url = _pick_image(me.get("images"))
    except Exception:
        pass

    conn = database.get_connection()
    try:
        _ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET access_token = ?, refresh_token = ?, expires_at = ?, scope = ?,
                user_id = ?, user_display_name = ?, user_product = ?, user_image_url = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                access_token,
                refresh_token,
                expires_at,
                scope,
                user_id,
                user_display_name,
                user_product,
                user_image_url,
                _utc_now_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    with _MEDIA_CACHE_LOCK:
        _MADE_FOR_YOU_CACHE.clear()
    _clear_playback_caches(include_devices=True)

    greeting = (
        f"Connected as {user_display_name}. You can return to Credenza Desk."
        if user_display_name
        else "Connected to Spotify."
    )
    return _callback_html(True, greeting, user_display_name=user_display_name)


def disconnect(payload: Optional[SpotifyDisconnectRequest] = None) -> Dict[str, Any]:
    clear_cfg = bool(payload and payload.clear_config)
    conn = database.get_connection()
    try:
        _ensure_spotify_table(conn)
        if clear_cfg:
            conn.execute(
                """
                UPDATE spotify_auth
                SET client_id = '', client_secret = '', access_token = '', refresh_token = '',
                    expires_at = 0, scope = '', user_id = '', user_display_name = '',
                    user_product = '', user_image_url = '', updated_at = ?
                WHERE id = 1
                """,
                (_utc_now_iso(),),
            )
        else:
            conn.execute(
                """
                UPDATE spotify_auth
                SET access_token = '', refresh_token = '', expires_at = 0, scope = '',
                    user_id = '', user_display_name = '', user_product = '',
                    user_image_url = '', updated_at = ?
                WHERE id = 1
                """,
                (_utc_now_iso(),),
            )
        conn.commit()
        with _MEDIA_CACHE_LOCK:
            _MADE_FOR_YOU_CACHE.clear()
        _clear_playback_caches(include_devices=True)
        return _status_from_row(_load_auth_row(conn))
    finally:
        conn.close()


def fetch_player_state(force: bool = False) -> Dict[str, Any]:
    global _PLAYER_CACHE
    if not force:
        now = time.time()
        with _MEDIA_CACHE_LOCK:
            if _PLAYER_CACHE is not None and (now - _PLAYER_CACHE[0]) < _PLAYER_CACHE_TTL_SEC:
                return _PLAYER_CACHE[1]

    status_code, data = _spotify_request("GET", "/me/player", params={"additional_types": "track,episode"})
    if status_code == 204 or not isinstance(data, dict):
        result: Dict[str, Any] = {
            "active": False,
            "is_playing": False,
            "progress_ms": 0,
            "duration_ms": 0,
            "shuffle_state": False,
            "repeat_state": "off",
            "timestamp_ms": int(time.time() * 1000),
            "device": None,
            "item": None,
        }
    else:
        dev = data.get("device") if isinstance(data.get("device"), dict) else None
        item = _normalize_track(data.get("item"))
        result = {
            "active": bool(dev or item),
            "is_playing": bool(data.get("is_playing")),
            "progress_ms": int(data.get("progress_ms") or 0),
            "duration_ms": int((item or {}).get("duration_ms") or 0),
            "shuffle_state": bool(data.get("shuffle_state")),
            "repeat_state": str(data.get("repeat_state") or "off"),
            "timestamp_ms": int(data.get("timestamp") or time.time() * 1000),
            "device": (
                {
                    "id": str(dev.get("id") or ""),
                    "name": str(dev.get("name") or "Spotify Device"),
                    "type": str(dev.get("type") or "Computer"),
                    "is_active": bool(dev.get("is_active")),
                    "is_restricted": bool(dev.get("is_restricted")),
                    "volume_percent": dev.get("volume_percent"),
                }
                if dev
                else None
            ),
            "item": item,
        }

    with _MEDIA_CACHE_LOCK:
        _PLAYER_CACHE = (time.time(), result)
    return result


def fetch_devices(force: bool = False) -> Dict[str, Any]:
    global _DEVICES_CACHE
    if not force:
        now = time.time()
        with _MEDIA_CACHE_LOCK:
            if _DEVICES_CACHE is not None and (now - _DEVICES_CACHE[0]) < _DEVICES_CACHE_TTL_SEC:
                return {"devices": _DEVICES_CACHE[1]}

    _, data = _spotify_request("GET", "/me/player/devices")
    raw_devices = data.get("devices") if isinstance(data, dict) else []
    devices = []
    if isinstance(raw_devices, list):
        for d in raw_devices:
            if not isinstance(d, dict):
                continue
            devices.append(
                {
                    "id": str(d.get("id") or ""),
                    "name": str(d.get("name") or "Unknown Device"),
                    "type": str(d.get("type") or "Computer"),
                    "is_active": bool(d.get("is_active")),
                    "is_restricted": bool(d.get("is_restricted")),
                    "volume_percent": d.get("volume_percent"),
                }
            )
    with _MEDIA_CACHE_LOCK:
        _DEVICES_CACHE = (time.time(), devices)
    return {"devices": devices}


def control_player(payload: SpotifyControlRequest) -> Dict[str, Any]:
    action = payload.action
    params: Dict[str, Any] = {}
    if payload.device_id:
        params["device_id"] = payload.device_id

    if action == "play":
        body: Optional[Dict[str, Any]] = None
        if payload.context_uri:
            body = {"context_uri": payload.context_uri}
            if payload.offset_position is not None and payload.offset_position >= 0:
                body["offset"] = {"position": int(payload.offset_position)}
        elif payload.uris:
            body = {"uris": payload.uris}
            if payload.offset_position is not None and payload.offset_position >= 0:
                body["offset"] = {"position": int(payload.offset_position)}
        _spotify_request("PUT", "/me/player/play", params=params or None, json_body=body)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "pause":
        _spotify_request("PUT", "/me/player/pause", params=params or None)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "next":
        _spotify_request("POST", "/me/player/next", params=params or None)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "previous":
        _spotify_request("POST", "/me/player/previous", params=params or None)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "seek":
        if payload.position_ms is None:
            raise HTTPException(status_code=400, detail="position_ms is required for seek.")
        params["position_ms"] = max(0, int(payload.position_ms))
        _spotify_request("PUT", "/me/player/seek", params=params)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "volume":
        if payload.volume_percent is None:
            raise HTTPException(status_code=400, detail="volume_percent is required for volume.")
        params["volume_percent"] = max(0, min(100, int(payload.volume_percent)))
        _spotify_request("PUT", "/me/player/volume", params=params)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "shuffle":
        if payload.shuffle is None:
            raise HTTPException(status_code=400, detail="shuffle boolean is required.")
        params["state"] = "true" if payload.shuffle else "false"
        _spotify_request("PUT", "/me/player/shuffle", params=params)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "repeat":
        if payload.repeat is None:
            raise HTTPException(status_code=400, detail="repeat mode is required.")
        params["state"] = payload.repeat
        _spotify_request("PUT", "/me/player/repeat", params=params)
        _clear_playback_caches(include_devices=False)
        return {"ok": True, "action": action}

    if action == "transfer":
        if not payload.device_id:
            raise HTTPException(status_code=400, detail="device_id is required to transfer playback.")
        _spotify_request(
            "PUT",
            "/me/player",
            json_body={"device_ids": [payload.device_id], "play": bool(payload.play_on_transfer)},
        )
        _clear_playback_caches(include_devices=True)
        return {"ok": True, "action": action}

    raise HTTPException(status_code=400, detail=f"Unsupported playback action: {action}")


def fetch_playlists(limit: int = 40) -> Dict[str, Any]:
    _, data = _spotify_request("GET", "/me/playlists", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for pl in raw:
            norm = _normalize_playlist(pl)
            if norm:
                items.append(norm)
    return {"items": items}


def fetch_playlist_tracks(playlist_id: str, limit: int = 50) -> Dict[str, Any]:
    clean_id = (playlist_id or "").strip()
    if not clean_id:
        raise HTTPException(status_code=400, detail="playlist_id is required.")
    _, data = _spotify_request("GET", f"/playlists/{clean_id}/tracks", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            norm = _normalize_track(entry.get("track"))
            if norm:
                items.append(norm)
    return {"items": items}


def fetch_liked_tracks(limit: int = 50) -> Dict[str, Any]:
    _, data = _spotify_request("GET", "/me/tracks", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            norm = _normalize_track(entry.get("track"))
            if norm:
                items.append(norm)
    return {"items": items}


def check_liked_tracks(uris: str) -> Dict[str, Any]:
    parsed: List[Tuple[str, str]] = []
    seen = set()
    for part in uris.split(","):
        uri, tid = _parse_spotify_track_uri(part)
        if uri and uri not in seen:
            seen.add(uri)
            parsed.append((uri, tid))
        if len(parsed) >= 40:
            break

    if not parsed:
        return {"liked": {}}

    uri_list = [u for u, _ in parsed]
    id_list = [t for _, t in parsed]
    flags: Any = None

    try:
        _, flags = _spotify_request("GET", "/me/library/contains", params={"uris": ",".join(uri_list)})
    except HTTPException as exc:
        if exc.status_code not in (400, 404, 410):
            raise
        _, flags = _spotify_request("GET", "/me/tracks/contains", params={"ids": ",".join(id_list)})

    liked_map: Dict[str, bool] = {}
    if isinstance(flags, list):
        for idx, uri in enumerate(uri_list):
            if idx < len(flags):
                liked_map[uri] = bool(flags[idx])
    return {"liked": liked_map}


def toggle_liked_track(payload: SpotifyLikeRequest) -> Dict[str, Any]:
    uri, tid = _parse_spotify_track_uri(payload.uri)
    if not uri or not tid:
        raise HTTPException(status_code=400, detail="A valid Spotify track URI is required.")

    method = "PUT" if payload.liked else "DELETE"
    try:
        _spotify_request(method, "/me/library", params={"uris": uri})
    except HTTPException as exc:
        if exc.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="INSUFFICIENT_SCOPE: Click Reconnect in the Music tab to grant Spotify Like permissions.",
            ) from exc
        if exc.status_code not in (400, 404, 410):
            raise
        try:
            _spotify_request(method, "/me/tracks", json_body={"ids": [tid]})
        except HTTPException as fallback_exc:
            if fallback_exc.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="INSUFFICIENT_SCOPE: Click Reconnect in the Music tab to grant Spotify Like permissions.",
                ) from fallback_exc
            raise

    return {"ok": True, "uri": uri, "liked": payload.liked}


def fetch_recent_tracks(limit: int = 30) -> Dict[str, Any]:
    _, data = _spotify_request("GET", "/me/player/recently-played", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            norm = _normalize_track(entry.get("track"), played_at=str(entry.get("played_at") or ""))
            if norm:
                items.append(norm)
    return {"items": items}


def search_catalog(q: str, limit: int = 10) -> Dict[str, Any]:
    query = q.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Search query cannot be empty.")
    safe_limit = max(1, min(10, int(limit)))
    _, data = _spotify_request(
        "GET",
        "/search",
        params={"q": query, "type": "track,album,artist,playlist", "limit": safe_limit},
    )
    data = data if isinstance(data, dict) else {}

    artists: List[Dict[str, Any]] = []
    for ar in (data.get("artists") or {}).get("items") or []:
        norm = _normalize_artist(ar)
        if norm:
            artists.append(norm)

    tracks: List[Dict[str, Any]] = []
    for t in (data.get("tracks") or {}).get("items") or []:
        norm = _normalize_track(t)
        if norm:
            tracks.append(norm)

    playlists: List[Dict[str, Any]] = []
    for pl in (data.get("playlists") or {}).get("items") or []:
        norm = _normalize_playlist(pl)
        if norm:
            playlists.append(norm)

    albums: List[Dict[str, Any]] = []
    for al in (data.get("albums") or {}).get("items") or []:
        norm = _normalize_album(al)
        if norm:
            albums.append(norm)

    return {"artists": artists, "tracks": tracks, "playlists": playlists, "albums": albums}


def fetch_queue() -> Dict[str, Any]:
    _, data = _spotify_request("GET", "/me/player/queue")
    data = data if isinstance(data, dict) else {}
    current = _normalize_track(data.get("currently_playing"))
    queue: List[Dict[str, Any]] = []
    for entry in data.get("queue") or []:
        norm = _normalize_track(entry)
        if norm:
            queue.append(norm)
    return {"currently_playing": current, "queue": queue}


def fetch_saved_albums(limit: int = 40) -> Dict[str, Any]:
    _, data = _spotify_request("GET", "/me/albums", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            norm = _normalize_album(entry.get("album"))
            if norm:
                items.append(norm)
    return {"items": items}


def fetch_album_tracks(album_id: str, limit: int = 50) -> Dict[str, Any]:
    clean_id = (album_id or "").strip()
    if not clean_id:
        raise HTTPException(status_code=400, detail="album_id is required.")
    _, data = _spotify_request("GET", f"/albums/{clean_id}", params={"limit": limit})
    if not isinstance(data, dict):
        return {"album": None, "items": []}

    album_meta = _normalize_album(data)
    parent_album_stub = {
        "name": str(data.get("name") or ""),
        "images": data.get("images") or [],
    }
    raw_tracks = (data.get("tracks") or {}).get("items") or []
    items: List[Dict[str, Any]] = []
    if isinstance(raw_tracks, list):
        for tr in raw_tracks:
            if not isinstance(tr, dict):
                continue
            enriched = dict(tr)
            if not isinstance(enriched.get("album"), dict):
                enriched["album"] = parent_album_stub
            norm = _normalize_track(enriched)
            if norm:
                items.append(norm)
    return {"album": album_meta, "items": items}


def fetch_made_for_you(force: bool = False) -> Dict[str, Any]:
    conn = database.get_connection()
    try:
        row = _load_auth_row(conn)
        user_key = str(row.get("user_id") or row.get("client_id") or "default").strip() or "default"
        pinned_rows = conn.execute(
            "SELECT * FROM spotify_pinned_mixes ORDER BY created_at DESC"
        ).fetchall()
    finally:
        conn.close()

    now = time.time()
    if not force:
        with _MEDIA_CACHE_LOCK:
            cached = _MADE_FOR_YOU_CACHE.get(user_key)
            if cached and (now - cached[0]) < _MADE_FOR_YOU_CACHE_TTL_SEC:
                return {"items": cached[1]}

    by_id: Dict[str, Dict[str, Any]] = {}

    for pr in pinned_rows:
        pid = str(pr["id"])
        by_id[pid] = {
            "id": pid,
            "uri": str(pr["uri"]),
            "name": str(pr["name"]),
            "description": str(pr["description"] or "Pinned personal Spotify mix"),
            "owner": str(pr["owner"] or "Spotify"),
            "track_count": 0,
            "image_url": str(pr["image_url"] or ""),
            "external_url": str(pr["external_url"] or f"https://open.spotify.com/playlist/{pid}"),
            "pinned": True,
        }

    try:
        _, pl_data = _spotify_request("GET", "/me/playlists", params={"limit": 50})
        raw_items = pl_data.get("items") if isinstance(pl_data, dict) else []
        if isinstance(raw_items, list):
            for pl_obj in raw_items:
                norm = _normalize_playlist(pl_obj)
                if norm and _is_made_for_you_playlist(norm):
                    norm["pinned"] = norm["id"] in by_id
                    if norm["id"] not in by_id:
                        by_id[norm["id"]] = norm
                    else:
                        by_id[norm["id"]]["track_count"] = norm.get("track_count", 0)
                        if not by_id[norm["id"]].get("image_url") and norm.get("image_url"):
                            by_id[norm["id"]]["image_url"] = norm["image_url"]
    except HTTPException as exc:
        if exc.status_code == 401 and not by_id:
            raise
    except Exception:
        pass

    items = sorted(by_id.values(), key=_made_for_you_rank)
    with _MEDIA_CACHE_LOCK:
        _MADE_FOR_YOU_CACHE[user_key] = (time.time(), items)
    return {"items": items}


def pin_made_for_you_mix(payload: SpotifyPinMixRequest) -> Dict[str, Any]:
    pid = _parse_spotify_playlist_id(payload.url_or_uri)
    if not pid:
        raise HTTPException(
            status_code=400,
            detail="Paste a valid Spotify playlist link (https://open.spotify.com/playlist/...) or URI (spotify:playlist:...).",
        )

    uri = f"spotify:playlist:{pid}"
    external_url = f"https://open.spotify.com/playlist/{pid}"
    name = (payload.label or "").strip()
    image_url = ""
    owner = "Spotify"
    description = "Pinned personal Spotify mix"

    try:
        oembed_resp = requests.get(
            "https://open.spotify.com/oembed",
            params={"url": external_url},
            timeout=6,
        )
        if oembed_resp.status_code == 200:
            oe = oembed_resp.json()
            if isinstance(oe, dict):
                if not name and oe.get("title"):
                    name = str(oe["title"]).strip()
                if oe.get("thumbnail_url"):
                    image_url = str(oe["thumbnail_url"]).strip()
    except Exception:
        pass

    if not name:
        name = f"Spotify Mix ({pid[:6]})"

    now_iso = _utc_now_iso()
    conn = database.get_connection()
    try:
        _ensure_spotify_table(conn)
        conn.execute(
            """
            INSERT INTO spotify_pinned_mixes (id, uri, name, description, owner, image_url, external_url, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                image_url = CASE WHEN excluded.image_url != '' THEN excluded.image_url ELSE spotify_pinned_mixes.image_url END,
                description = excluded.description
            """,
            (pid, uri, name, description, owner, image_url, external_url, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    with _MEDIA_CACHE_LOCK:
        _MADE_FOR_YOU_CACHE.clear()

    return {
        "id": pid,
        "uri": uri,
        "name": name,
        "description": description,
        "owner": owner,
        "track_count": 0,
        "image_url": image_url,
        "external_url": external_url,
        "pinned": True,
    }


def unpin_made_for_you_mix(mix_id: str) -> Dict[str, Any]:
    clean_id = (mix_id or "").strip()
    if not clean_id:
        raise HTTPException(status_code=400, detail="mix_id is required.")
    conn = database.get_connection()
    try:
        _ensure_spotify_table(conn)
        conn.execute("DELETE FROM spotify_pinned_mixes WHERE id = ?", (clean_id,))
        conn.commit()
    finally:
        conn.close()
    with _MEDIA_CACHE_LOCK:
        _MADE_FOR_YOU_CACHE.clear()
    return {"ok": True}
