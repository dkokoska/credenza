from __future__ import annotations

import ctypes
import logging
import math
import os
import struct
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Bellwright Karvenia_08 world-to-map bounds (matches ingest_bellwright.py AreaBounds)
BELLWRIGHT_AREA_CENTER_X = 500.0
BELLWRIGHT_AREA_CENTER_Y = 0.0
BELLWRIGHT_AREA_EXTENT = 257000.0

_UE_PACKAGE_FILE_TAG = b"\xc1\x83*\x9e"
_UE_CHUNK_MARKER = 0x22222222

_OODLE_LOCK = threading.Lock()
_OODLE_DLL: Any = None
_OODLE_SEARCHED = False

_BELLWRIGHT_POS_CACHE: Dict[str, Tuple[int, Optional[Dict[str, Any]]]] = {}
_MAX_BELLWRIGHT_POS_ENTRIES = 16


def _store_bellwright_pos_cache(
    cache_key: str,
    mtime_ns: int,
    value: Optional[Dict[str, Any]],
) -> None:
    while len(_BELLWRIGHT_POS_CACHE) >= _MAX_BELLWRIGHT_POS_ENTRIES and cache_key not in _BELLWRIGHT_POS_CACHE:
        oldest_key = next(iter(_BELLWRIGHT_POS_CACHE))
        _BELLWRIGHT_POS_CACHE.pop(oldest_key, None)
    _BELLWRIGHT_POS_CACHE[cache_key] = (mtime_ns, value)

_PUSH_LOCK = threading.Lock()
_PUSHED_POSITIONS: Dict[str, Dict[str, Any]] = {}


def apply_coord_calibration(
    wx: float,
    wy: float,
    cal: Optional[Dict[str, Any]],
) -> Optional[Tuple[float, float]]:
    """Transform world (wx, wy) to normalized [0..1000] map coordinates via two_point calibration."""
    if not isinstance(cal, dict) or not cal.get("enabled"):
        return None
    try:
        p1_wx = float(cal["p1_world_x"])
        p1_wy = float(cal["p1_world_y"])
        p1_mx = float(cal["p1_map_x"])
        p1_my = float(cal["p1_map_y"])
        p2_wx = float(cal["p2_world_x"])
        p2_wy = float(cal["p2_world_y"])
        p2_mx = float(cal["p2_map_x"])
        p2_my = float(cal["p2_map_y"])
    except (KeyError, TypeError, ValueError):
        return None

    dw_x = p2_wx - p1_wx
    dw_y = p2_wy - p1_wy
    if abs(dw_x) < 1e-6 or abs(dw_y) < 1e-6:
        return None

    mx = p1_mx + ((wx - p1_wx) / dw_x) * (p2_mx - p1_mx)
    my = p1_my + ((wy - p1_wy) / dw_y) * (p2_my - p1_my)
    return (
        round(max(0.0, min(1000.0, mx)), 2),
        round(max(0.0, min(1000.0, my)), 2),
    )


def quat_to_map_heading_deg(qx: float, qy: float, qz: float, qw: float) -> float:
    """Convert UE quaternion (qx, qy, qz, qw) into clockwise map heading degrees [0, 360)."""
    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw_rad = math.atan2(siny_cosp, cosy_cosp)
    return round((math.degrees(yaw_rad) + 90.0) % 360.0, 1)


def get_bellwright_save_root() -> Path:
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "Bellwright" / "Saved" / "SaveGames"


def _load_oodle_dll() -> Any:
    global _OODLE_DLL, _OODLE_SEARCHED
    with _OODLE_LOCK:
        if _OODLE_SEARCHED:
            return _OODLE_DLL
        _OODLE_SEARCHED = True

        repo_root = Path(__file__).resolve().parents[4]
        candidates: List[Path] = [
            repo_root / "tools" / "sidequest-ue-extract" / "bin" / "Release" / "net10.0" / "oo2core_9_win64.dll",
            repo_root / "tools" / "sidequest-ue-extract" / "oo2core_9_win64.dll",
        ]
        steam_roots = (
            [
                Path("D:/SteamLibrary/steamapps/common/Bellwright"),
                Path("C:/Program Files (x86)/Steam/steamapps/common/Bellwright"),
                Path("E:/SteamLibrary/steamapps/common/Bellwright"),
            ]
            if sys.platform == "win32"
            else [
                Path.home() / ".local/share/Steam/steamapps/common/Bellwright",
                Path.home() / ".steam/steam/steamapps/common/Bellwright",
            ]
        )
        for sroot in steam_roots:
            if sroot.is_dir():
                candidates.extend(sorted(sroot.rglob("oo2core_9_win64.dll")))

        for cand in candidates:
            if cand.is_file():
                try:
                    dll = ctypes.CDLL(str(cand))
                    dll.OodleLZ_Decompress.argtypes = [
                        ctypes.c_void_p,
                        ctypes.c_int64,
                        ctypes.c_void_p,
                        ctypes.c_int64,
                        ctypes.c_int,
                        ctypes.c_int,
                        ctypes.c_int,
                        ctypes.c_void_p,
                        ctypes.c_int64,
                        ctypes.c_void_p,
                        ctypes.c_void_p,
                        ctypes.c_void_p,
                        ctypes.c_int64,
                        ctypes.c_int,
                    ]
                    dll.OodleLZ_Decompress.restype = ctypes.c_int64
                    _OODLE_DLL = dll
                    return _OODLE_DLL
                except Exception as exc:
                    logger.warning("Failed loading Oodle DLL %s: %s", cand, exc)
        return None


def _decompress_ue_chunk0(data: bytes) -> Optional[bytes]:
    """Decompress only UE chunk 0 from a Bellwright VSWB/Oodle save file."""
    off = data.find(_UE_PACKAGE_FILE_TAG)
    if off < 0 or off + 49 > len(data):
        return None
    marker = struct.unpack_from("<I", data, off + 4)[0]
    if marker != _UE_CHUNK_MARKER:
        return None
    chunk_size = struct.unpack_from("<Q", data, off + 8)[0] or 131072
    total_c, total_u = struct.unpack_from("<QQ", data, off + 17)
    if total_c <= 0 or total_u <= 0:
        return None
    nchunks = (total_u + chunk_size - 1) // chunk_size
    if nchunks <= 0 or off + 33 + nchunks * 16 > len(data):
        return None
    c0, u0 = struct.unpack_from("<QQ", data, off + 33)
    payload_start = off + 33 + nchunks * 16
    if c0 <= 0 or u0 <= 0 or payload_start + c0 > len(data):
        return None

    dll = _load_oodle_dll()
    if dll is None:
        return None

    out_buf = ctypes.create_string_buffer(u0)
    comp_slice = data[payload_start : payload_start + c0]
    decompressed_len = dll.OodleLZ_Decompress(
        comp_slice,
        c0,
        out_buf,
        u0,
        1,
        0,
        0,
        None,
        0,
        None,
        None,
        None,
        0,
        3,
    )
    if decompressed_len <= 0:
        return None
    return out_buf.raw[:decompressed_len]


def _read_varint(buf: bytes, idx: int) -> Tuple[int, int]:
    result = 0
    shift = 0
    length = len(buf)
    while idx < length:
        byte = buf[idx]
        idx += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, idx
        shift += 7
        if shift > 63:
            raise ValueError("Malformed protobuf varint")
    raise ValueError("Truncated protobuf varint")


def _read_f32_tuple(buf: bytes) -> Dict[int, float]:
    out: Dict[int, float] = {}
    i = 0
    end = len(buf)
    while i < end:
        tag, i = _read_varint(buf, i)
        fn, wt = tag >> 3, tag & 7
        if wt == 5 and i + 4 <= end:
            out[fn] = struct.unpack_from("<f", buf, i)[0]
            i += 4
        elif wt == 1 and i + 8 <= end:
            out[fn] = struct.unpack_from("<d", buf, i)[0]
            i += 8
        elif wt == 0:
            _, i = _read_varint(buf, i)
        elif wt == 2:
            ln, i = _read_varint(buf, i)
            i += ln
        else:
            break
    return out


def _bellwright_world_to_map(wx: float, wy: float) -> Tuple[float, float]:
    mx = ((wx - (BELLWRIGHT_AREA_CENTER_X - BELLWRIGHT_AREA_EXTENT)) / (2.0 * BELLWRIGHT_AREA_EXTENT)) * 1000.0
    my = ((wy - (BELLWRIGHT_AREA_CENTER_Y - BELLWRIGHT_AREA_EXTENT)) / (2.0 * BELLWRIGHT_AREA_EXTENT)) * 1000.0
    return (
        round(max(0.0, min(1000.0, mx)), 2),
        round(max(0.0, min(1000.0, my)), 2),
    )


def parse_bellwright_chunk0_protobuf(buf: bytes) -> Optional[Dict[str, Any]]:
    """Parse save name, map name, and Field 7 player transform from decompressed chunk 0."""
    save_name = ""
    map_name = ""
    transform_bytes: Optional[bytes] = None

    i = 0
    end = len(buf)
    while i < end:
        try:
            tag, i = _read_varint(buf, i)
        except ValueError:
            break
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            try:
                _, i = _read_varint(buf, i)
            except ValueError:
                break
        elif wt == 1:
            i += 8
        elif wt == 5:
            i += 4
        elif wt == 2:
            try:
                ln, i = _read_varint(buf, i)
            except ValueError:
                break
            if i + ln > end:
                break
            sl = buf[i : i + ln]
            i += ln
            if fn == 1 and ln < 128:
                save_name = sl.decode("utf-8", errors="replace").strip("\x00 ")
            elif fn == 2 and ln < 128:
                map_name = sl.decode("utf-8", errors="replace").strip("\x00 ")
            elif fn == 7 and 20 <= ln <= 128:
                transform_bytes = sl
                break
        else:
            break

    if not transform_bytes:
        return None

    rot_bytes: Optional[bytes] = None
    trans_bytes: Optional[bytes] = None
    j = 0
    tend = len(transform_bytes)
    while j < tend:
        try:
            tag, j = _read_varint(transform_bytes, j)
        except ValueError:
            break
        fn, wt = tag >> 3, tag & 7
        if wt == 2:
            try:
                ln, j = _read_varint(transform_bytes, j)
            except ValueError:
                break
            if j + ln > tend:
                break
            sl = transform_bytes[j : j + ln]
            j += ln
            if fn == 1:
                rot_bytes = sl
            elif fn == 2:
                trans_bytes = sl
        elif wt == 0:
            try:
                _, j = _read_varint(transform_bytes, j)
            except ValueError:
                break
        elif wt == 1:
            j += 8
        elif wt == 5:
            j += 4
        else:
            break

    if not trans_bytes:
        return None

    trans = _read_f32_tuple(trans_bytes)
    if 1 not in trans or 2 not in trans:
        return None

    wx = float(trans[1])
    wy = float(trans[2])
    wz = float(trans.get(3, 0.0))
    if not (math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz)):
        return None
    if abs(wx) < 1.0 and abs(wy) < 1.0:
        return None

    mx, my = _bellwright_world_to_map(wx, wy)
    heading: Optional[float] = None
    if rot_bytes:
        rot = _read_f32_tuple(rot_bytes)
        qx = float(rot.get(1, 0.0))
        qy = float(rot.get(2, 0.0))
        qz = float(rot.get(3, 0.0))
        qw = float(rot.get(4, 1.0))
        if all(math.isfinite(v) for v in (qx, qy, qz, qw)):
            heading = quat_to_map_heading_deg(qx, qy, qz, qw)

    return {
        "x": mx,
        "y": my,
        "map_layer": "main",
        "world_x": round(wx, 1),
        "world_y": round(wy, 1),
        "world_z": round(wz, 1),
        "heading": heading,
        "save_name": save_name,
        "map_name": map_name,
    }


def parse_bellwright_player_position(
    save_root: Optional[Path] = None,
    save_file: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Fast strictly read-only read of the newest Bellwright save's player transform."""
    target = save_file
    if target is None:
        root = save_root or get_bellwright_save_root()
        if not root.is_dir():
            return None
        candidates = [
            p
            for p in root.rglob("*.sav")
            if p.is_file()
            and "enhancedinput" not in p.name.lower()
            and "_backup" not in p.name.lower()
        ]
        if not candidates:
            return None
        target = max(candidates, key=lambda p: p.stat().st_mtime_ns)

    if target is None or not target.is_file():
        return None

    stat = target.stat()
    cache_key = str(target.resolve())
    cached = _BELLWRIGHT_POS_CACHE.get(cache_key)
    if cached and cached[0] == stat.st_mtime_ns:
        return cached[1]

    raw_bytes = target.read_bytes()
    chunk0 = _decompress_ue_chunk0(raw_bytes)
    if not chunk0:
        _store_bellwright_pos_cache(cache_key, stat.st_mtime_ns, None)
        return None

    parsed = parse_bellwright_chunk0_protobuf(chunk0)
    if not parsed:
        _store_bellwright_pos_cache(cache_key, stat.st_mtime_ns, None)
        return None

    save_name = parsed.pop("save_name", "") or target.stem
    parsed.pop("map_name", None)
    result = {
        **parsed,
        "player_file": target.name,
        "world_name": f"{save_name} ({target.stem})",
        "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "source": "save_file",
    }
    _store_bellwright_pos_cache(cache_key, stat.st_mtime_ns, result)
    return result


def _poll_bellwright_position(
    last_sync: Optional[Dict[str, Any]] = None,
    world_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    save_file = Path(world_path) if world_path and Path(world_path).is_file() else None
    return parse_bellwright_player_position(save_file=save_file)


def _poll_palworld_position(
    last_sync: Optional[Dict[str, Any]] = None,
    world_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    from .save_sync import get_save_sync_provider, parse_palworld_player_position

    save_provider = get_save_sync_provider("palworld")
    if not save_provider:
        return None

    sync_meta = last_sync or {}
    target_path = (world_path or "").strip() or str(sync_meta.get("world_path") or "").strip()
    world_name = str(sync_meta.get("world_name") or "")
    if not target_path:
        worlds = save_provider["discover"]()
        if worlds:
            target_path = worlds[0]["world_path"]
            world_name = worlds[0].get("world_name") or worlds[0]["world_id"]
    if not target_path:
        return None

    world_dir = save_provider["validate_dir"](target_path)
    pos = parse_palworld_player_position(world_dir)
    if not pos:
        return None
    return {
        **pos,
        "world_name": world_name or world_dir.name,
        "source": "save_file",
    }


LIVE_POSITION_PROVIDERS: Dict[str, Dict[str, Any]] = {
    "palworld": {
        "id": "palworld",
        "label": "Palworld (.sav)",
        "mode": "save_file",
        "poll": _poll_palworld_position,
    },
    "bellwright": {
        "id": "bellwright",
        "label": "Bellwright (.sav)",
        "mode": "save_file",
        "poll": _poll_bellwright_position,
    },
}


def get_live_position_provider(game_id: str) -> Optional[Dict[str, Any]]:
    return LIVE_POSITION_PROVIDERS.get((game_id or "").strip().lower())


def push_live_position(
    game_id: str,
    payload: Dict[str, Any],
    coord_calibration: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Store an externally pushed local telemetry position for any Sidequest game."""
    raw_x = payload.get("x")
    raw_y = payload.get("y")
    raw_wx = payload.get("world_x")
    raw_wy = payload.get("world_y")

    mx: float
    my: float
    if raw_x is not None and raw_y is not None:
        mx = round(max(0.0, min(1000.0, float(raw_x))), 2)
        my = round(max(0.0, min(1000.0, float(raw_y))), 2)
    elif raw_wx is not None and raw_wy is not None:
        converted = apply_coord_calibration(float(raw_wx), float(raw_wy), coord_calibration)
        if not converted:
            raise ValueError(
                "Provide normalized (x, y) or (world_x, world_y) with map coord_calibration enabled."
            )
        mx, my = converted
    else:
        raise ValueError(
            "Provide normalized (x, y) or (world_x, world_y) with map coord_calibration enabled."
        )

    heading_val: Optional[float] = None
    if payload.get("heading") is not None:
        heading_val = round(float(payload["heading"]) % 360.0, 1)

    record: Dict[str, Any] = {
        "x": mx,
        "y": my,
        "map_layer": str(payload.get("map_layer") or "main").strip() or "main",
        "world_x": round(float(raw_wx), 1) if raw_wx is not None else None,
        "world_y": round(float(raw_wy), 1) if raw_wy is not None else None,
        "world_z": round(float(payload["world_z"]), 1) if payload.get("world_z") is not None else None,
        "heading": heading_val,
        "world_name": str(payload.get("world_name") or "").strip() or "Live Telemetry",
        "source": str(payload.get("source") or "telemetry_push").strip() or "telemetry_push",
        "modified_at": datetime.now(timezone.utc).isoformat(),
    }
    with _PUSH_LOCK:
        _PUSHED_POSITIONS[game_id] = record
    return dict(record)


def clear_pushed_position(game_id: str) -> bool:
    with _PUSH_LOCK:
        return _PUSHED_POSITIONS.pop(game_id, None) is not None


def _parse_iso_ts(value: Any) -> float:
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def resolve_live_position(
    game_id: str,
    last_sync: Optional[Dict[str, Any]] = None,
    world_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve current live player position from save-file provider and/or pushed telemetry."""
    provider = get_live_position_provider(game_id)
    default_mode = str(provider["mode"]) if provider else "telemetry_push"
    provider_label = str(provider["label"]) if provider else "Local Telemetry Push"

    with _PUSH_LOCK:
        pushed = dict(_PUSHED_POSITIONS[game_id]) if game_id in _PUSHED_POSITIONS else None

    save_pos: Optional[Dict[str, Any]] = None
    poll_error: Optional[str] = None
    if provider and callable(provider.get("poll")):
        try:
            save_pos = provider["poll"](last_sync=last_sync, world_path=world_path)
        except ValueError:
            raise
        except Exception as exc:
            poll_error = str(exc)

    chosen: Optional[Dict[str, Any]] = None
    chosen_mode = default_mode
    if pushed and save_pos:
        if _parse_iso_ts(pushed.get("modified_at")) >= _parse_iso_ts(save_pos.get("modified_at")):
            chosen = pushed
            chosen_mode = "telemetry_push"
        else:
            chosen = save_pos
            chosen_mode = "save_file"
    elif pushed:
        chosen = pushed
        chosen_mode = "telemetry_push"
    elif save_pos:
        chosen = save_pos
        chosen_mode = "save_file"

    if not chosen:
        out: Dict[str, Any] = {
            "game_id": game_id,
            "supported": True,
            "active": False,
            "mode": default_mode,
            "provider_label": provider_label,
        }
        if poll_error:
            out["error"] = poll_error
        return out

    return {
        "game_id": game_id,
        "supported": True,
        "active": True,
        "mode": chosen_mode,
        "provider_label": provider_label,
        **chosen,
    }
