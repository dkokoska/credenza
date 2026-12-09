import asyncio
from pathlib import Path
import re
import sqlite3
from typing import Any, Callable, Dict, Optional, Tuple

from androidtvremote2 import AndroidTVRemote
from androidtvremote2.exceptions import CannotConnect, ConnectionClosed, InvalidAuth

from .firetv import get_device_or_raise, mark_device_connected
from .services import SERVICE_BY_ID

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent.parent
GOOGLETV_CERT_PATH = BACKEND_ROOT / ".watchroom_googletv_cert.pem"
GOOGLETV_KEY_PATH = BACKEND_ROOT / ".watchroom_googletv_key.pem"
CLIENT_NAME = "WatchRoom"

_PAIRING_SESSIONS: Dict[int, AndroidTVRemote] = {}
_CONNECTED_REMOTES: Dict[int, Dict[str, Any]] = {}
_DEVICE_LOCKS: Dict[int, Tuple[asyncio.AbstractEventLoop, asyncio.Lock]] = {}
_YT_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")

GTV_KEY_MAP: Dict[str, str] = {
    "up": "DPAD_UP",
    "down": "DPAD_DOWN",
    "left": "DPAD_LEFT",
    "right": "DPAD_RIGHT",
    "select": "DPAD_CENTER",
    "center": "DPAD_CENTER",
    "back": "BACK",
    "home": "HOME",
    "menu": "MENU",
    "play_pause": "MEDIA_PLAY_PAUSE",
    "play": "MEDIA_PLAY",
    "pause": "MEDIA_PAUSE",
    "stop": "MEDIA_STOP",
    "rewind": "MEDIA_REWIND",
    "fast_forward": "MEDIA_FAST_FORWARD",
    "volume_up": "VOLUME_UP",
    "volume_down": "VOLUME_DOWN",
    "mute": "VOLUME_MUTE",
    "sleep": "POWER",
    "wakeup": "WAKEUP",
}


def _get_device_lock(device_id: int) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    cached = _DEVICE_LOCKS.get(device_id)
    if cached is not None and cached[0] is loop:
        return cached[1]
    lock = asyncio.Lock()
    _DEVICE_LOCKS[device_id] = (loop, lock)
    return lock


def _safe_disconnect(remote: Optional[AndroidTVRemote]) -> None:
    if remote is None:
        return
    try:
        remote.disconnect()
    except Exception:
        pass


def _is_remote_alive(
    entry: Optional[Dict[str, Any]],
    host: str,
    port: int,
    loop: asyncio.AbstractEventLoop,
) -> bool:
    if not entry:
        return False
    if entry.get("host") != host or entry.get("port") != port or entry.get("loop") is not loop:
        return False
    remote = entry.get("remote")
    if remote is None:
        return False
    if hasattr(remote, "_remote_message_protocol"):
        proto = getattr(remote, "_remote_message_protocol", None)
        if proto is None:
            return False
        on_con_lost = getattr(proto, "on_con_lost", None)
        if on_con_lost is not None and on_con_lost.done():
            return False
        transport = getattr(proto, "transport", None)
        if transport is not None and transport.is_closing():
            return False
    return True


def disconnect_googletv(device_id: int) -> None:
    entry = _CONNECTED_REMOTES.pop(device_id, None)
    if entry is not None:
        _safe_disconnect(entry.get("remote"))
    pair_remote = _PAIRING_SESSIONS.pop(device_id, None)
    _safe_disconnect(pair_remote)


def clear_googletv_sessions() -> None:
    for entry in list(_CONNECTED_REMOTES.values()):
        _safe_disconnect(entry.get("remote"))
    _CONNECTED_REMOTES.clear()
    for pair_remote in list(_PAIRING_SESSIONS.values()):
        _safe_disconnect(pair_remote)
    _PAIRING_SESSIONS.clear()
    _DEVICE_LOCKS.clear()


def _create_remote(host: str, port: int = 6466) -> AndroidTVRemote:
    api_port = int(port) if port and int(port) != 5555 else 6466
    return AndroidTVRemote(
        client_name=CLIENT_NAME,
        certfile=str(GOOGLETV_CERT_PATH),
        keyfile=str(GOOGLETV_KEY_PATH),
        host=host,
        api_port=api_port,
        pair_port=6467,
        enable_ime=True,
    )


def _format_current_app(raw_app: Optional[str]) -> Optional[str]:
    if not raw_app:
        return None
    for svc in SERVICE_BY_ID.values():
        pkg = svc.get("firetv_package") or ""
        if pkg and pkg in raw_app:
            return svc["name"]
    if "youtube" in raw_app.lower():
        return "YouTube"
    return raw_app


async def start_googletv_pairing(conn: sqlite3.Connection, device_id: int) -> Dict[str, Any]:
    dev = get_device_or_raise(conn, device_id)
    disconnect_googletv(device_id)

    remote = _create_remote(dev["host"], dev["port"])
    await remote.async_generate_cert_if_missing()
    try:
        await asyncio.wait_for(remote.async_start_pairing(), timeout=10.0)
    except CannotConnect as exc:
        raise ConnectionError(f"Could not reach Google TV Streamer at {dev['host']}:6467 ({exc})") from exc

    _PAIRING_SESSIONS[device_id] = remote
    return {
        "ok": True,
        "message": f"Pairing code displayed on {dev['name']}. Enter the 6-character code shown on screen.",
    }


async def finish_googletv_pairing(conn: sqlite3.Connection, device_id: int, code: str) -> Dict[str, Any]:
    clean_code = (code or "").strip().upper()
    if not clean_code:
        raise ValueError("Enter the pairing code displayed on your TV screen.")

    dev = get_device_or_raise(conn, device_id)
    remote = _PAIRING_SESSIONS.pop(device_id, None)
    if remote is None:
        raise ValueError("No active pairing session found. Click 'Pair PIN' first.")

    try:
        await asyncio.wait_for(remote.async_finish_pairing(clean_code), timeout=10.0)
    except InvalidAuth as exc:
        raise ValueError("Incorrect or expired pairing code. Click 'Pair PIN' and try again.") from exc
    except CannotConnect as exc:
        raise ConnectionError(f"Lost pairing connection to {dev['host']}: {exc}") from exc
    finally:
        _safe_disconnect(remote)

    return await test_googletv_connection(conn, device_id)


async def _run_connected_remote(
    conn: sqlite3.Connection,
    device_id: int,
    fn: Callable[[AndroidTVRemote], Any],
) -> Any:
    dev = get_device_or_raise(conn, device_id)
    host = dev["host"]
    port = int(dev["port"])
    loop = asyncio.get_running_loop()

    async with _get_device_lock(device_id):
        async def _ensure_connected() -> AndroidTVRemote:
            cached = _CONNECTED_REMOTES.get(device_id)
            if _is_remote_alive(cached, host, port, loop):
                return cached["remote"]

            stale = _CONNECTED_REMOTES.pop(device_id, None)
            if stale is not None:
                _safe_disconnect(stale.get("remote"))

            remote = _create_remote(host, port)
            await remote.async_generate_cert_if_missing()
            await asyncio.wait_for(remote.async_connect(), timeout=8.0)
            _CONNECTED_REMOTES[device_id] = {
                "remote": remote,
                "host": host,
                "port": port,
                "loop": loop,
            }
            return remote

        try:
            remote = await _ensure_connected()
            try:
                result = fn(remote)
            except ConnectionClosed:
                stale = _CONNECTED_REMOTES.pop(device_id, None)
                if stale is not None:
                    _safe_disconnect(stale.get("remote"))
                remote = await _ensure_connected()
                result = fn(remote)

            # Yield briefly so buffered protobuf frames flush cleanly on the event loop
            # without tearing down the TLS session.
            await asyncio.sleep(0.03)
            mark_device_connected(conn, device_id)
            return result
        except InvalidAuth as exc:
            stale = _CONNECTED_REMOTES.pop(device_id, None)
            if stale is not None:
                _safe_disconnect(stale.get("remote"))
            raise ConnectionError(
                f"{dev['name']} is not paired yet — click 'Pair PIN' and enter the code on your TV screen."
            ) from exc
        except (CannotConnect, ConnectionClosed, asyncio.TimeoutError) as exc:
            stale = _CONNECTED_REMOTES.pop(device_id, None)
            if stale is not None:
                _safe_disconnect(stale.get("remote"))
            raise ConnectionError(f"Could not connect to {dev['name']} at {host}:{port}: {exc}") from exc


async def test_googletv_connection(conn: sqlite3.Connection, device_id: int) -> Dict[str, Any]:
    dev = get_device_or_raise(conn, device_id)

    def _inspect(remote: AndroidTVRemote) -> Dict[str, Any]:
        info = getattr(remote, "device_info", None) or {}
        model = info.get("model") or info.get("manufacturer") or "Google TV Streamer"
        curr = _format_current_app(getattr(remote, "current_app", None))
        return {"model": str(model), "current_app": curr}

    res = await _run_connected_remote(conn, device_id, _inspect)
    return {
        "ok": True,
        "message": f"Connected to {res['model']} ({dev['host']})",
        "model": res["model"],
        "current_app": res["current_app"],
        "output": res["current_app"] or res["model"],
    }


async def send_googletv_key(conn: sqlite3.Connection, device_id: int, key: str) -> Dict[str, Any]:
    key_clean = (key or "").strip().lower()
    if key_clean not in GTV_KEY_MAP:
        raise ValueError(f"Unsupported remote key '{key}'.")
    code = GTV_KEY_MAP[key_clean]

    def _send(remote: AndroidTVRemote) -> Optional[str]:
        remote.send_key_command(code)
        return _format_current_app(getattr(remote, "current_app", None))

    curr = await _run_connected_remote(conn, device_id, _send)
    return {
        "ok": True,
        "message": f"Sent key '{key_clean}' to Google TV",
        "current_app": curr,
        "output": code,
    }


async def send_googletv_text(conn: sqlite3.Connection, device_id: int, text: str) -> Dict[str, Any]:
    clean = (text or "").strip()
    if not clean:
        raise ValueError("Enter text to send to Google TV.")

    def _send(remote: AndroidTVRemote) -> Optional[str]:
        remote.send_text(clean)
        return _format_current_app(getattr(remote, "current_app", None))

    curr = await _run_connected_remote(conn, device_id, _send)
    return {
        "ok": True,
        "message": f"Sent text '{clean}' to Google TV Streamer",
        "current_app": curr,
        "output": clean,
    }


async def launch_googletv_app(conn: sqlite3.Connection, device_id: int, service_id: str) -> Dict[str, Any]:
    svc = SERVICE_BY_ID.get(service_id)
    if not svc:
        raise ValueError(f"Unknown streaming service '{service_id}'.")
    app_link = svc.get("googletv_app_link") or svc.get("web_url") or ""
    if not app_link:
        raise ValueError(f"No launch link configured for {svc['name']}.")
    await _run_connected_remote(conn, device_id, lambda r: r.send_launch_app_command(app_link))
    return {
        "ok": True,
        "message": f"Launched {svc['name']} on Google TV Streamer",
        "output": app_link,
    }


async def play_trailer_on_googletv(conn: sqlite3.Connection, device_id: int, video_id: str) -> Dict[str, Any]:
    vid = (video_id or "").strip()
    if not _YT_VIDEO_ID_RE.match(vid):
        raise ValueError("Invalid YouTube video ID.")
    yt_url = f"https://www.youtube.com/watch?v={vid}"
    await _run_connected_remote(conn, device_id, lambda r: r.send_launch_app_command(yt_url))
    return {
        "ok": True,
        "message": f"Opened trailer ({vid}) on Google TV Streamer",
        "output": yt_url,
    }
