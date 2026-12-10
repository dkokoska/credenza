import base64
import hashlib
import html
import json
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple
from urllib.parse import quote_plus, urlencode

import requests
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from . import database

router = APIRouter(prefix="/api/system/spotify", tags=["spotify"])

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8080/api/system/spotify/callback"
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

_MEDIA_META_CACHE_TTL_SEC = 6 * 3600
_MADE_FOR_YOU_CACHE_TTL_SEC = 600
_PLAYER_CACHE_TTL_SEC = 2.0
_DEVICES_CACHE_TTL_SEC = 15.0
_MEDIA_META_CACHE_MAX = 200
_LYRICS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_VIDEO_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_MADE_FOR_YOU_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_PLAYER_CACHE: Optional[Tuple[float, Dict[str, Any]]] = None
_DEVICES_CACHE: Optional[Tuple[float, List[Dict[str, Any]]]] = None
_MEDIA_CACHE_LOCK = threading.Lock()


def _clear_playback_caches(include_devices: bool = True) -> None:
    global _PLAYER_CACHE, _DEVICES_CACHE
    with _MEDIA_CACHE_LOCK:
        _PLAYER_CACHE = None
        if include_devices:
            _DEVICES_CACHE = None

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
    clean = (uri or "").strip() or DEFAULT_REDIRECT_URI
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
        (DEFAULT_REDIRECT_URI,),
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
            "redirect_uri": DEFAULT_REDIRECT_URI,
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


@router.get("/status")
def get_spotify_status():
    conn = database.get_connection()
    try:
        row = _load_auth_row(conn)
        return _status_from_row(row)
    finally:
        conn.close()


@router.post("/config")
def save_spotify_config(payload: SpotifyConfigRequest):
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


@router.get("/auth-url")
def get_spotify_auth_url(show_dialog: bool = Query(default=False)):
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


@router.get("/callback", response_class=HTMLResponse)
def spotify_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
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

    greeting = f"Connected as {user_display_name}. You can return to Credenza Desk." if user_display_name else "Connected to Spotify."
    return _callback_html(True, greeting, user_display_name=user_display_name)


@router.post("/disconnect")
def disconnect_spotify(payload: Optional[SpotifyDisconnectRequest] = None):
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


@router.get("/player")
def get_spotify_player(force: bool = Query(default=False)):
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


@router.get("/devices")
def get_spotify_devices(force: bool = Query(default=False)):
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


@router.post("/player/control")
def spotify_player_control(payload: SpotifyControlRequest):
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


@router.get("/playlists")
def get_spotify_playlists(limit: int = Query(default=40, ge=1, le=50)):
    _, data = _spotify_request("GET", "/me/playlists", params={"limit": limit})
    raw = data.get("items") if isinstance(data, dict) else []
    items: List[Dict[str, Any]] = []
    if isinstance(raw, list):
        for pl in raw:
            norm = _normalize_playlist(pl)
            if norm:
                items.append(norm)
    return {"items": items}


@router.get("/playlists/{playlist_id}/tracks")
def get_spotify_playlist_tracks(playlist_id: str, limit: int = Query(default=50, ge=1, le=100)):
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


@router.get("/liked")
def get_spotify_liked_tracks(limit: int = Query(default=50, ge=1, le=50)):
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


@router.get("/liked/contains")
def check_spotify_liked_tracks(uris: str = Query(..., min_length=1)):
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


@router.post("/liked/toggle")
def toggle_spotify_liked_track(payload: SpotifyLikeRequest):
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


@router.get("/recent")
def get_spotify_recent_tracks(limit: int = Query(default=30, ge=1, le=50)):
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


@router.get("/search")
def search_spotify(q: str = Query(..., min_length=1), limit: int = Query(default=10, ge=1, le=10)):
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


@router.get("/queue")
def get_spotify_queue():
    _, data = _spotify_request("GET", "/me/player/queue")
    data = data if isinstance(data, dict) else {}
    current = _normalize_track(data.get("currently_playing"))
    queue: List[Dict[str, Any]] = []
    for entry in data.get("queue") or []:
        norm = _normalize_track(entry)
        if norm:
            queue.append(norm)
    return {"currently_playing": current, "queue": queue}


@router.get("/albums")
def get_spotify_saved_albums(limit: int = Query(default=40, ge=1, le=50)):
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


@router.get("/albums/{album_id}/tracks")
def get_spotify_album_tracks(album_id: str, limit: int = Query(default=50, ge=1, le=50)):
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


@router.get("/lyrics")
def get_spotify_lyrics(
    artist: str = Query(..., min_length=1),
    track: str = Query(..., min_length=1),
    album: str = Query(default=""),
    duration_sec: Optional[int] = Query(default=None),
):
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


@router.get("/made-for-you")
def get_spotify_made_for_you(force: bool = Query(default=False)):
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


@router.post("/made-for-you/pin")
def pin_spotify_made_for_you_mix(payload: SpotifyPinMixRequest):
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


@router.delete("/made-for-you/pin/{mix_id}")
def unpin_spotify_made_for_you_mix(mix_id: str):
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


@router.get("/music-video")
def get_spotify_music_video(
    artist: str = Query(..., min_length=1),
    track: str = Query(..., min_length=1),
):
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
