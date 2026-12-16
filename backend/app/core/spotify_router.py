from typing import Optional

import requests
from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from . import database
from .spotify_client import (
    DEFAULT_REDIRECT_URI,
    SPOTIFY_API_BASE,
    SPOTIFY_AUTH_URL,
    SPOTIFY_SCOPES,
    SPOTIFY_TOKEN_URL,
    SpotifyConfigRequest,
    SpotifyControlRequest,
    SpotifyDisconnectRequest,
    SpotifyLikeRequest,
    SpotifyPinMixRequest,
    _MADE_FOR_YOU_CACHE,
    _MEDIA_CACHE_LOCK,
    _PKCE_STATES,
    _clear_playback_caches,
    _ensure_spotify_table,
    _spotify_request,
    build_auth_url,
    check_liked_tracks,
    clear_spotify_cooldown,
    complete_oauth_callback,
    control_player,
    disconnect,
    fetch_album_tracks,
    fetch_devices,
    fetch_liked_tracks,
    fetch_made_for_you,
    fetch_player_state,
    fetch_playlist_tracks,
    fetch_playlists,
    fetch_queue,
    fetch_recent_tracks,
    fetch_saved_albums,
    get_status,
    pin_made_for_you_mix,
    save_config,
    search_catalog,
    toggle_liked_track,
    unpin_made_for_you_mix,
)
from .spotify_media import (
    _LYRICS_CACHE,
    _VIDEO_CACHE,
    fetch_spotify_lyrics,
    fetch_spotify_music_video,
)

__all__ = [
    "router",
    "requests",
    "database",
    "DEFAULT_REDIRECT_URI",
    "SPOTIFY_SCOPES",
    "SPOTIFY_AUTH_URL",
    "SPOTIFY_TOKEN_URL",
    "SPOTIFY_API_BASE",
    "_PKCE_STATES",
    "_MEDIA_CACHE_LOCK",
    "_MADE_FOR_YOU_CACHE",
    "_LYRICS_CACHE",
    "_VIDEO_CACHE",
    "_clear_playback_caches",
    "clear_spotify_cooldown",
    "_ensure_spotify_table",
    "_spotify_request",
    "SpotifyConfigRequest",
    "SpotifyDisconnectRequest",
    "SpotifyControlRequest",
    "SpotifyPinMixRequest",
    "SpotifyLikeRequest",
    "spotify_player_control",
]

router = APIRouter(prefix="/api/system/spotify", tags=["spotify"])


@router.get("/status")
def get_spotify_status():
    return get_status()


@router.post("/config")
def save_spotify_config(payload: SpotifyConfigRequest):
    return save_config(payload)


@router.get("/auth-url")
def get_spotify_auth_url(show_dialog: bool = Query(default=False)):
    return build_auth_url(show_dialog=show_dialog)


@router.get("/callback", response_class=HTMLResponse)
def spotify_oauth_callback(
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
):
    return complete_oauth_callback(code=code, state=state, error=error)


@router.post("/disconnect")
def disconnect_spotify(payload: Optional[SpotifyDisconnectRequest] = None):
    return disconnect(payload)


@router.get("/player")
def get_spotify_player(force: bool = Query(default=False)):
    return fetch_player_state(force=force)


@router.get("/devices")
def get_spotify_devices(force: bool = Query(default=False)):
    return fetch_devices(force=force)


@router.post("/player/control")
def spotify_player_control(payload: SpotifyControlRequest):
    return control_player(payload)


@router.get("/playlists")
def get_spotify_playlists(limit: int = Query(default=40, ge=1, le=50)):
    return fetch_playlists(limit=limit)


@router.get("/playlists/{playlist_id}/tracks")
def get_spotify_playlist_tracks(playlist_id: str, limit: int = Query(default=50, ge=1, le=100)):
    return fetch_playlist_tracks(playlist_id=playlist_id, limit=limit)


@router.get("/liked")
def get_spotify_liked_tracks(limit: int = Query(default=50, ge=1, le=50)):
    return fetch_liked_tracks(limit=limit)


@router.get("/liked/contains")
def check_spotify_liked_tracks(uris: str = Query(..., min_length=1)):
    return check_liked_tracks(uris=uris)


@router.post("/liked/toggle")
def toggle_spotify_liked_track(payload: SpotifyLikeRequest):
    return toggle_liked_track(payload)


@router.get("/recent")
def get_spotify_recent_tracks(limit: int = Query(default=30, ge=1, le=50)):
    return fetch_recent_tracks(limit=limit)


@router.get("/search")
def search_spotify(q: str = Query(..., min_length=1), limit: int = Query(default=10, ge=1, le=10)):
    return search_catalog(q=q, limit=limit)


@router.get("/queue")
def get_spotify_queue():
    return fetch_queue()


@router.get("/albums")
def get_spotify_saved_albums(limit: int = Query(default=40, ge=1, le=50)):
    return fetch_saved_albums(limit=limit)


@router.get("/albums/{album_id}/tracks")
def get_spotify_album_tracks(album_id: str, limit: int = Query(default=50, ge=1, le=50)):
    return fetch_album_tracks(album_id=album_id, limit=limit)


@router.get("/lyrics")
def get_spotify_lyrics(
    artist: str = Query(..., min_length=1),
    track: str = Query(..., min_length=1),
    album: str = Query(default=""),
    duration_sec: Optional[int] = Query(default=None),
):
    return fetch_spotify_lyrics(artist=artist, track=track, album=album, duration_sec=duration_sec)


@router.get("/made-for-you")
def get_spotify_made_for_you(force: bool = Query(default=False)):
    return fetch_made_for_you(force=force)


@router.post("/made-for-you/pin")
def pin_spotify_made_for_you_mix(payload: SpotifyPinMixRequest):
    return pin_made_for_you_mix(payload)


@router.delete("/made-for-you/pin/{mix_id}")
def unpin_spotify_made_for_you_mix(mix_id: str):
    return unpin_made_for_you_mix(mix_id=mix_id)


@router.get("/music-video")
def get_spotify_music_video(
    artist: str = Query(..., min_length=1),
    track: str = Query(..., min_length=1),
):
    return fetch_spotify_music_video(artist=artist, track=track)
