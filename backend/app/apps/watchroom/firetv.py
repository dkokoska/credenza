from datetime import datetime, timezone
import ipaddress
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Dict, List, Optional

from adb_shell.adb_device import AdbDeviceTcp
from adb_shell.auth.keygen import keygen
from adb_shell.auth.sign_pythonrsa import PythonRSASigner

from .services import FIRETV_EXTRA_APPS, SERVICE_BY_ID

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent.parent
ADB_PRIVKEY_PATH = BACKEND_ROOT / ".watchroom_adbkey"

KEY_CODE_MAP: Dict[str, int] = {
    "up": 19,
    "down": 20,
    "left": 21,
    "right": 22,
    "select": 23,
    "center": 23,
    "back": 4,
    "home": 3,
    "menu": 82,
    "play_pause": 85,
    "play": 126,
    "pause": 127,
    "stop": 86,
    "rewind": 89,
    "fast_forward": 90,
    "volume_up": 24,
    "volume_down": 25,
    "mute": 164,
    "sleep": 223,
    "wakeup": 224,
}

_LOCAL_HOST_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9-]*(?:\.local)?$")
_YT_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_SAFE_TEXT_RE = re.compile(r"[^A-Za-z0-9 .,'?!:_-]+")

_ADB_POOL_LOCK = threading.Lock()
_ADB_DEVICE_LOCKS: Dict[int, threading.Lock] = {}
_CONNECTED_ADB: Dict[int, Dict[str, Any]] = {}


def _get_adb_lock(device_id: int) -> threading.Lock:
    with _ADB_POOL_LOCK:
        lock = _ADB_DEVICE_LOCKS.get(device_id)
        if lock is None:
            lock = threading.Lock()
            _ADB_DEVICE_LOCKS[device_id] = lock
        return lock


def _safe_close_adb(device: Any) -> None:
    if device is None:
        return
    try:
        device.close()
    except Exception:
        pass


def disconnect_firetv(device_id: int) -> None:
    with _ADB_POOL_LOCK:
        entry = _CONNECTED_ADB.pop(device_id, None)
    if entry is not None:
        _safe_close_adb(entry.get("device"))


def clear_firetv_sessions() -> None:
    with _ADB_POOL_LOCK:
        entries = list(_CONNECTED_ADB.values())
        _CONNECTED_ADB.clear()
        _ADB_DEVICE_LOCKS.clear()
    for entry in entries:
        _safe_close_adb(entry.get("device"))


def validate_lan_host(host: str) -> str:
    raw = (host or "").strip()
    if not raw or "://" in raw or "/" in raw or " " in raw:
        raise ValueError("Enter a valid LAN IP address (e.g. 192.168.1.50) or .local hostname.")

    try:
        ip = ipaddress.ip_address(raw)
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise ValueError("Address is not a valid local network device IP.")
        if ip.is_private or ip.is_loopback:
            return raw
        raise ValueError("Only private local network (LAN) IP addresses are allowed for TV control.")
    except ValueError as exc:
        if "Only private local network" in str(exc) or "not a valid local network" in str(exc):
            raise
        if _LOCAL_HOST_RE.match(raw):
            return raw
        raise ValueError("Enter a valid LAN IP address (e.g. 192.168.1.50) or .local hostname.") from exc


def _get_adb_signer() -> PythonRSASigner:
    ADB_PRIVKEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    pub_path = Path(f"{ADB_PRIVKEY_PATH}.pub")
    if not ADB_PRIVKEY_PATH.exists() or not pub_path.exists():
        keygen(str(ADB_PRIVKEY_PATH))
    return PythonRSASigner.FromRSAKeyPath(str(ADB_PRIVKEY_PATH))


def _row_to_device(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "device_type": row["device_type"],
        "host": row["host"],
        "port": int(row["port"]),
        "is_default": bool(row["is_default"]),
        "last_connected_at": row["last_connected_at"],
        "created_at": row["created_at"],
    }


def list_tv_devices(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM watchroom_tv_devices ORDER BY is_default DESC, id ASC"
    ).fetchall()
    return [_row_to_device(r) for r in rows]


def add_tv_device(
    conn: sqlite3.Connection,
    name: str,
    host: str,
    port: Optional[int] = None,
    device_type: str = "firetv",
    is_default: bool = True,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Device name is required.")
    clean_host = validate_lan_host(host)
    clean_type = (device_type or "firetv").strip().lower()
    if clean_type not in ("firetv", "googletv", "androidtv", "appletv", "chromecast"):
        clean_type = "firetv"
    default_port = (
        7000
        if clean_type == "appletv"
        else 8009
        if clean_type == "chromecast"
        else 6466
        if clean_type in ("googletv", "androidtv")
        else 5555
    )
    resolved_port = int(port) if (port is not None and int(port) > 0) else default_port
    if not (1 <= resolved_port <= 65535):
        raise ValueError("Port must be between 1 and 65535.")

    now = datetime.now(timezone.utc).isoformat()
    if is_default:
        conn.execute("UPDATE watchroom_tv_devices SET is_default = 0")
    try:
        cur = conn.execute(
            """
            INSERT INTO watchroom_tv_devices (name, device_type, host, port, is_default, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (clean_name, clean_type, clean_host, resolved_port, 1 if is_default else 0, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Device {clean_host}:{resolved_port} is already saved.") from exc

    row = conn.execute("SELECT * FROM watchroom_tv_devices WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_device(row)


def delete_tv_device(conn: sqlite3.Connection, device_id: int) -> bool:
    cur = conn.execute("DELETE FROM watchroom_tv_devices WHERE id = ?", (device_id,))
    conn.commit()
    return cur.rowcount > 0


def get_device_or_raise(conn: sqlite3.Connection, device_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM watchroom_tv_devices WHERE id = ?", (device_id,)).fetchone()
    if not row:
        raise LookupError(f"TV device {device_id} not found.")
    return _row_to_device(row)


def mark_device_connected(conn: sqlite3.Connection, device_id: int) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE watchroom_tv_devices SET last_connected_at = ? WHERE id = ?",
        (now, device_id),
    )
    conn.commit()


def _run_adb_shell(
    conn: sqlite3.Connection,
    device_id: int,
    commands: List[str],
) -> List[str]:
    dev_meta = get_device_or_raise(conn, device_id)
    signer = _get_adb_signer()
    host = dev_meta["host"]
    port = int(dev_meta["port"])

    def _ensure_connected() -> Any:
        stale = None
        with _ADB_POOL_LOCK:
            entry = _CONNECTED_ADB.get(device_id)
            if (
                entry is not None
                and entry.get("host") == host
                and entry.get("port") == port
                and getattr(entry.get("device"), "available", True)
            ):
                return entry["device"]
            stale = _CONNECTED_ADB.pop(device_id, None)
        if stale is not None:
            _safe_close_adb(stale.get("device"))

        device = AdbDeviceTcp(host, port, default_transport_timeout_s=5.0)
        connected = device.connect(rsa_keys=[signer], auth_timeout_s=10.0)
        if not connected:
            _safe_close_adb(device)
            raise ConnectionError(
                "Fire TV rejected or timed out waiting for ADB authorization. "
                "Check your TV screen and allow USB/Network Debugging from this PC."
            )
        with _ADB_POOL_LOCK:
            _CONNECTED_ADB[device_id] = {"device": device, "host": host, "port": port}
        return device

    outputs: List[str] = []
    with _get_adb_lock(device_id):
        device = _ensure_connected()
        try:
            for cmd in commands:
                out = device.shell(cmd, read_timeout_s=6.0)
                outputs.append(str(out or "").strip())
        except Exception:
            disconnect_firetv(device_id)
            outputs = []
            try:
                device = _ensure_connected()
                for cmd in commands:
                    out = device.shell(cmd, read_timeout_s=6.0)
                    outputs.append(str(out or "").strip())
            except Exception:
                disconnect_firetv(device_id)
                raise

    mark_device_connected(conn, device_id)
    return outputs


def test_firetv_connection(conn: sqlite3.Connection, device_id: int) -> Dict[str, Any]:
    outputs = _run_adb_shell(
        conn,
        device_id,
        [
            "getprop ro.product.model",
            "dumpsys window displays | grep -E 'mCurrentFocus|mFocusedApp' | head -n 1",
        ],
    )
    model = outputs[0] if len(outputs) > 0 and outputs[0] else "Amazon Fire TV"
    focus_line = outputs[1] if len(outputs) > 1 else ""
    current_app: Optional[str] = None
    for sid, svc in {**SERVICE_BY_ID, **FIRETV_EXTRA_APPS}.items():
        if svc["firetv_package"] in focus_line:
            current_app = svc["name"]
            break
    if current_app is None and focus_line:
        current_app = focus_line[:80]
    return {
        "ok": True,
        "message": f"Connected to {model}",
        "model": model,
        "current_app": current_app,
        "output": focus_line or model,
    }


def send_firetv_key(conn: sqlite3.Connection, device_id: int, key: str) -> Dict[str, Any]:
    key_clean = (key or "").strip().lower()
    if key_clean not in KEY_CODE_MAP:
        raise ValueError(f"Unsupported remote key '{key}'.")
    code = KEY_CODE_MAP[key_clean]
    outputs = _run_adb_shell(conn, device_id, [f"input keyevent {code}"])
    return {
        "ok": True,
        "message": f"Sent key '{key_clean}'",
        "output": outputs[0] if outputs else "",
    }


def launch_firetv_app(conn: sqlite3.Connection, device_id: int, service_id: str) -> Dict[str, Any]:
    app_info = SERVICE_BY_ID.get(service_id) or FIRETV_EXTRA_APPS.get(service_id)
    if not app_info:
        raise ValueError(f"Unknown app/service '{service_id}'.")

    pkg = app_info["firetv_package"]
    act = app_info["firetv_activity"]
    out_list = _run_adb_shell(conn, device_id, [f"am start -n {pkg}/{act}"])
    out = out_list[0] if out_list else ""
    if "Error" in out or "does not exist" in out:
        fallback = _run_adb_shell(
            conn,
            device_id,
            [f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1"],
        )
        out = fallback[0] if fallback else out
    return {
        "ok": True,
        "message": f"Launched {app_info['name']} on Fire TV",
        "output": out,
    }


def play_trailer_on_firetv(conn: sqlite3.Connection, device_id: int, video_id: str) -> Dict[str, Any]:
    vid = (video_id or "").strip()
    if not _YT_VIDEO_ID_RE.match(vid):
        raise ValueError("Invalid YouTube video ID.")
    cmd = f'am start -a android.intent.action.VIEW -d "https://www.youtube.com/watch?v={vid}"'
    outputs = _run_adb_shell(conn, device_id, [cmd])
    return {
        "ok": True,
        "message": f"Opened trailer ({vid}) on Fire TV",
        "output": outputs[0] if outputs else "",
    }


def send_firetv_text(conn: sqlite3.Connection, device_id: int, text: str) -> Dict[str, Any]:
    cleaned = _SAFE_TEXT_RE.sub("", (text or "").strip())[:120]
    if not cleaned:
        raise ValueError("Enter printable search text to send to Fire TV.")
    escaped = cleaned.replace(" ", "%s")
    outputs = _run_adb_shell(conn, device_id, [f'input text "{escaped}"'])
    return {
        "ok": True,
        "message": f"Sent text '{cleaned}' to Fire TV",
        "output": outputs[0] if outputs else "",
    }
