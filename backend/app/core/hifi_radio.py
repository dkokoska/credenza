"""Cached live Now Playing metadata proxy for Companion Dock Hi-Fi Radio.

Fetches public now-playing metadata from Radio Paradise (channels 0..3) and
SomaFM (channels.json) concurrently with a short thread-safe in-memory cache.
Offline-safe under ``CREDENZA_TESTING=1`` unless ``_fetch_json`` is mocked.
"""

from __future__ import annotations

import concurrent.futures
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

_USER_AGENT = "Credenza/1.0 (+https://github.com/dkokoska/credenza)"
_REQUEST_TIMEOUT_SEC = 4.5
_CACHE_TTL_SEC = 25.0
_EMPTY_CACHE_TTL_SEC = 5.0

RP_CHANNELS: List[Tuple[str, int]] = [
    ("rp-main", 0),
    ("rp-mellow", 1),
    ("rp-rock", 2),
    ("rp-global", 3),
]

SOMAFM_MAP: Dict[str, str] = {
    "groovesalad": "somafm-groovesalad",
    "dronezone": "somafm-dronezone",
    "lush": "somafm-lush",
    "secretagent": "somafm-secretagent",
    "defcon": "somafm-defcon",
}

_CACHE_LOCK = threading.Lock()
_CACHE_DATA: Dict[str, Dict[str, Any]] = {}
_CACHE_AT: float = 0.0
_CACHE_VALID: bool = False


def clear_hifi_radio_cache() -> None:
    """Reset the in-memory metadata cache (used by tests)."""
    global _CACHE_DATA, _CACHE_AT, _CACHE_VALID
    with _CACHE_LOCK:
        _CACHE_DATA = {}
        _CACHE_AT = 0.0
        _CACHE_VALID = False


def _fetch_json(url: str) -> Optional[Any]:
    """Fetch JSON over HTTP with UTF-8 decoding. Guarded during pytest runs."""
    if os.getenv("CREDENZA_TESTING") == "1":
        return None
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "application/json",
            },
            timeout=_REQUEST_TIMEOUT_SEC,
        )
        resp.encoding = "utf-8"
        if resp.status_code != 200:
            return None
        return resp.json()
    except Exception as exc:  # pragma: no cover - network resilience
        logger.debug("Hi-Fi Radio metadata fetch failed for %s: %s", url, exc)
        return None


def _fetch_rp_channel(station_id: str, chan: int) -> Tuple[str, Optional[Dict[str, Any]]]:
    url = f"https://api.radioparadise.com/api/now_playing?chan={chan}"
    payload = _fetch_json(url)
    if not isinstance(payload, dict):
        return station_id, None
    artist = str(payload.get("artist") or "").strip()
    title = str(payload.get("title") or "").strip()
    if not artist and not title:
        return station_id, None
    entry: Dict[str, Any] = {
        "artist": artist or "Radio Paradise",
        "title": title or "Live Mix",
    }
    album = str(payload.get("album") or "").strip()
    if album:
        entry["album"] = album
    return station_id, entry


def _fetch_somafm_channels() -> Dict[str, Dict[str, Any]]:
    payload = _fetch_json("https://somafm.com/channels.json")
    if not isinstance(payload, dict):
        return {}
    channels = payload.get("channels")
    if not isinstance(channels, list):
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for ch in channels:
        if not isinstance(ch, dict):
            continue
        raw_id = ch.get("id")
        station_id = SOMAFM_MAP.get(str(raw_id)) if raw_id else None
        if not station_id:
            continue
        last_playing = str(ch.get("lastPlaying") or "").strip()
        if not last_playing:
            continue
        parts = last_playing.split(" - ")
        if len(parts) > 1:
            artist = parts[0].strip() or "SomaFM"
            title = " - ".join(parts[1:]).strip() or last_playing
        else:
            artist = "SomaFM"
            title = last_playing
        entry: Dict[str, Any] = {
            "artist": artist,
            "title": title,
        }
        raw_listeners = ch.get("listeners")
        if raw_listeners is not None and raw_listeners != "":
            try:
                listeners = int(raw_listeners)
                if listeners >= 0:
                    entry["listeners"] = listeners
            except (TypeError, ValueError):
                pass
        out[station_id] = entry
    return out


def get_hifi_radio_now_playing(force: bool = False) -> Dict[str, Dict[str, Any]]:
    """Return cached `{station_id: {artist, title, album?, listeners?}}` metadata."""
    global _CACHE_DATA, _CACHE_AT, _CACHE_VALID
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            if _CACHE_VALID:
                ttl = _CACHE_TTL_SEC if _CACHE_DATA else _EMPTY_CACHE_TTL_SEC
                if (now - _CACHE_AT) < ttl:
                    return {k: dict(v) for k, v in _CACHE_DATA.items()}

    out: Dict[str, Dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        rp_futures = [pool.submit(_fetch_rp_channel, sid, chan) for sid, chan in RP_CHANNELS]
        soma_future = pool.submit(_fetch_somafm_channels)

        for fut in rp_futures:
            try:
                sid, entry = fut.result()
                if entry:
                    out[sid] = entry
            except Exception:
                continue

        try:
            soma_data = soma_future.result()
            if soma_data:
                out.update(soma_data)
        except Exception:
            pass

    with _CACHE_LOCK:
        _CACHE_DATA = {k: dict(v) for k, v in out.items()}
        _CACHE_AT = time.monotonic()
        _CACHE_VALID = True
    return out
