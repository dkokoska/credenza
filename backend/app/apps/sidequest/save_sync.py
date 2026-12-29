"""Read-only Palworld save-file parser and Sidequest synchronization."""
from __future__ import annotations

import ctypes
import logging
import os
import re
import sqlite3
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .db import _touch_game, get_game_data, set_game_data, update_game

logger = logging.getLogger(__name__)

# Same UE -> normalized [0..1000] map transforms used by ingest_palworld.py
MAIN_MIN_X = -1099400.0
MAIN_MAX_X = 349400.0
MAIN_MIN_Y = -724400.0
MAIN_MAX_Y = 724400.0

TREE_MIN_X = 347351.5
TREE_MAX_X = 689148.5
TREE_MIN_Y = -818197.0
TREE_MAX_Y = -476400.0

_OODLE_DLL_CANDIDATES = (
    Path(__file__).resolve().parent.parent.parent.parent.parent
    / "tools"
    / "sidequest-ue-extract"
    / "bin"
    / "Release"
    / "net10.0"
    / "oo2core_9_win64.dll",
    Path(r"E:\SteamLibrary\steamapps\common\Palworld\Pal\Binaries\Win64\oo2core_9_win64.dll"),
    Path(r"C:\Program Files (x86)\Steam\steamapps\common\Palworld\Pal\Binaries\Win64\oo2core_9_win64.dll"),
    Path(r"D:\SteamLibrary\steamapps\common\Palworld\Pal\Binaries\Win64\oo2core_9_win64.dll"),
)

_cached_oodle_lib: Optional[ctypes.CDLL] = None
_SAVE_BASECamp_COLORS = ["#f59e0b", "#38bdf8", "#34d399", "#a78bfa", "#fb7185"]


def get_palworld_save_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "Pal" / "Saved" / "SaveGames"
    return Path.home() / "AppData" / "Local" / "Pal" / "Saved" / "SaveGames"


def _load_oodle_lib() -> Optional[ctypes.CDLL]:
    global _cached_oodle_lib
    if _cached_oodle_lib is not None:
        return _cached_oodle_lib
    for candidate in _OODLE_DLL_CANDIDATES:
        if candidate.is_file():
            try:
                lib = ctypes.CDLL(str(candidate))
                lib.OodleLZ_Decompress.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_ssize_t,
                    ctypes.c_void_p,
                    ctypes.c_ssize_t,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_void_p,
                    ctypes.c_ssize_t,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    ctypes.c_ssize_t,
                    ctypes.c_int,
                ]
                lib.OodleLZ_Decompress.restype = ctypes.c_ssize_t
                _cached_oodle_lib = lib
                return lib
            except Exception as exc:
                logger.warning("Failed to load Oodle DLL %s: %s", candidate, exc)
    return None


def _detect_sav_compression(raw: bytes) -> str:
    if len(raw) >= 4 and raw[:4] == b"GVAS":
        return "GVAS"
    if len(raw) >= 12 and raw[8:11] in (b"PlZ", b"PlM"):
        ctype = chr(raw[11]) if 32 <= raw[11] < 127 else "?"
        return f"{raw[8:11].decode('ascii')}{ctype}"
    return "unknown"


def decompress_palworld_sav(raw: bytes) -> bytes:
    """Decompress a Palworld PlZ1/PlZ2 (zlib) or PlM1 (Oodle) .sav buffer to GVAS bytes."""
    if len(raw) >= 4 and raw[:4] == b"GVAS":
        return raw
    if len(raw) < 12:
        raise ValueError("Save file is too small to be a valid Palworld .sav")

    uncompressed_len, _compressed_len = struct.unpack_from("<II", raw, 0)
    magic = raw[8:11]
    ctype = raw[11]
    payload = raw[12:]

    if magic == b"PlZ":
        if ctype == 0x31:
            data = zlib.decompress(payload)
        elif ctype == 0x32:
            data = zlib.decompress(zlib.decompress(payload))
        else:
            raise ValueError(f"Unsupported Palworld zlib compression flag: {hex(ctype)}")
        if len(data) != uncompressed_len and uncompressed_len > 0:
            logger.debug("Decompressed length %s != header %s", len(data), uncompressed_len)
        return data

    if magic == b"PlM":
        if uncompressed_len <= 0 or uncompressed_len > 256 * 1024 * 1024:
            raise ValueError(f"Invalid Oodle uncompressed size: {uncompressed_len}")
        lib = _load_oodle_lib()
        if lib is None:
            raise RuntimeError(
                "Palworld save uses Oodle compression (PlM1) but oo2core_9_win64.dll was not found."
            )
        src_buf = (ctypes.c_char * len(payload)).from_buffer_copy(payload)
        dst_buf = ctypes.create_string_buffer(uncompressed_len)
        res = lib.OodleLZ_Decompress(
            ctypes.cast(src_buf, ctypes.c_void_p),
            len(payload),
            ctypes.cast(dst_buf, ctypes.c_void_p),
            uncompressed_len,
            1,
            1,
            0,
            None,
            0,
            None,
            None,
            None,
            0,
            3,
        )
        if res < 0 or res == 0:
            raise RuntimeError(f"OodleLZ_Decompress failed with status {res}")
        return dst_buf.raw[:res]

    raise ValueError(f"Unsupported save header magic: {raw[:12]!r}")


def _read_fstring(buf: bytes, pos: int) -> Tuple[str, int]:
    """Read an Unreal Engine length-prefixed FString at buf[pos]."""
    if pos + 4 > len(buf):
        raise ValueError("Unexpected EOF reading FString length")
    (length,) = struct.unpack_from("<i", buf, pos)
    pos += 4
    if length == 0:
        return "", pos
    if length > 0:
        if length > 10_000_000 or pos + length > len(buf):
            raise ValueError(f"Invalid positive FString length {length}")
        raw = buf[pos : pos + length]
        if raw.endswith(b"\x00"):
            raw = raw[:-1]
        return raw.decode("utf-8", errors="replace"), pos + length
    byte_len = (-length) * 2
    if byte_len > 10_000_000 or pos + byte_len > len(buf):
        raise ValueError(f"Invalid UTF-16 FString length {length}")
    raw = buf[pos : pos + byte_len]
    if raw.endswith(b"\x00\x00"):
        raw = raw[:-2]
    return raw.decode("utf-16-le", errors="replace"), pos + byte_len


def _skip_fstring(buf: bytes, pos: int) -> int:
    _, next_pos = _read_fstring(buf, pos)
    return next_pos


def _find_property_headers(buf: bytes, prop_name: bytes, type_name: bytes) -> List[int]:
    """Find byte offsets immediately after '<prop_name>\\0' followed by '<type_name>\\0'."""
    needle = prop_name + b"\x00"
    results: List[int] = []
    start = 0
    while True:
        idx = buf.find(needle, start)
        if idx < 0:
            break
        start = idx + 1
        # Verify preceding length prefix matches len(prop_name) + 1
        if idx >= 4:
            (declared_len,) = struct.unpack_from("<i", buf, idx - 4)
            if declared_len != len(prop_name) + 1:
                continue
        type_len_pos = idx + len(needle)
        if type_len_pos + 4 > len(buf):
            continue
        try:
            parsed_type, after_type = _read_fstring(buf, type_len_pos)
        except ValueError:
            continue
        if parsed_type.encode("ascii", errors="ignore") == type_name:
            results.append(after_type)
    return results


def _parse_str_property(buf: bytes, prop_name: str) -> Optional[str]:
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"StrProperty"):
        if pos + 9 > len(buf):
            continue
        # GVAS StrProperty: <u64 size><u8 array_index_or_guid_flag=0><FString>
        try:
            val, _ = _read_fstring(buf, pos + 9)
            return val
        except ValueError:
            continue
    return None


def _parse_int_property(buf: bytes, prop_name: str) -> Optional[int]:
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"IntProperty"):
        if pos + 13 > len(buf):
            continue
        (val,) = struct.unpack_from("<i", buf, pos + 9)
        return val
    return None


def _parse_name_array(buf: bytes, prop_name: str) -> List[str]:
    """Parse all entries of a GVAS ArrayProperty containing NameProperty FStrings."""
    out: List[str] = []
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"ArrayProperty"):
        try:
            if pos + 9 > len(buf):
                continue
            _total_bytes = struct.unpack_from("<Q", buf, pos)[0]
            inner_type, cur = _read_fstring(buf, pos + 8)
            if inner_type != "NameProperty":
                continue
            cur += 1  # guid/separator byte (0x00)
            (count,) = struct.unpack_from("<I", buf, cur)
            cur += 4
            if count > 100_000:
                continue
            for _ in range(count):
                s, cur = _read_fstring(buf, cur)
                if s:
                    out.append(s)
        except ValueError:
            continue
    return out


def _parse_name_bool_map(buf: bytes, prop_name: str) -> Dict[str, bool]:
    """Parse a GVAS MapProperty<NameProperty, BoolProperty>."""
    out: Dict[str, bool] = {}
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"MapProperty"):
        try:
            if pos + 8 > len(buf):
                continue
            cur = pos + 8  # u64 payload size
            key_type, cur = _read_fstring(buf, cur)
            val_type, cur = _read_fstring(buf, cur)
            if key_type != "NameProperty" or val_type != "BoolProperty":
                continue
            cur += 1  # guid byte
            cur += 4  # u32 keys_to_remove count (usually 0)
            (count,) = struct.unpack_from("<I", buf, cur)
            cur += 4
            if count > 100_000:
                continue
            for _ in range(count):
                key, cur = _read_fstring(buf, cur)
                val = bool(buf[cur])
                cur += 1
                if key:
                    out[key] = val
        except (ValueError, IndexError):
            continue
    return out


def _parse_name_int_map(buf: bytes, prop_name: str) -> Dict[str, int]:
    """Parse a GVAS MapProperty<NameProperty, IntProperty>."""
    out: Dict[str, int] = {}
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"MapProperty"):
        try:
            if pos + 8 > len(buf):
                continue
            cur = pos + 8
            key_type, cur = _read_fstring(buf, cur)
            val_type, cur = _read_fstring(buf, cur)
            if key_type != "NameProperty" or val_type != "IntProperty":
                continue
            cur += 1
            cur += 4
            (count,) = struct.unpack_from("<I", buf, cur)
            cur += 4
            if count > 100_000:
                continue
            for _ in range(count):
                key, cur = _read_fstring(buf, cur)
                (val,) = struct.unpack_from("<i", buf, cur)
                cur += 4
                if key:
                    out[key] = max(out.get(key, 0), val)
        except (ValueError, IndexError, struct.error):
            continue
    return out


def _parse_byte_property(buf: bytes, prop_name: str) -> Optional[int]:
    """Parse a GVAS ByteProperty integer value (e.g. Level, Rank, Talent_HP)."""
    for pos in _find_property_headers(buf, prop_name.encode("ascii"), b"ByteProperty"):
        try:
            if pos + 8 > len(buf):
                continue
            cur = pos + 8  # u64 size (usually 1)
            _enum_name, cur = _read_fstring(buf, cur)
            cur += 1  # separator byte
            if cur < len(buf):
                return int(buf[cur])
        except Exception:
            continue
    return None


def _ue_to_map_coords(wx: float, wy: float) -> Optional[Tuple[str, float, float]]:
    """Map UE (wx, wy) coordinates onto (map_layer, x_norm, y_norm) within [0..1000]."""
    if TREE_MIN_X <= wx <= TREE_MAX_X and TREE_MIN_Y <= wy <= TREE_MAX_Y:
        u = (wy - TREE_MIN_Y) / (TREE_MAX_Y - TREE_MIN_Y)
        v = 1.0 - (wx - TREE_MIN_X) / (TREE_MAX_X - TREE_MIN_X)
        return ("world_tree", round(u * 1000.0, 2), round(v * 1000.0, 2))
    if MAIN_MIN_X <= wx <= MAIN_MAX_X and MAIN_MIN_Y <= wy <= MAIN_MAX_Y:
        u = (wy - MAIN_MIN_Y) / (MAIN_MAX_Y - MAIN_MIN_Y)
        v = 1.0 - (wx - MAIN_MIN_X) / (MAIN_MAX_X - MAIN_MIN_X)
        return ("main", round(u * 1000.0, 2), round(v * 1000.0, 2))
    return None


def _parse_base_camps(buf: bytes) -> List[Dict[str, Any]]:
    """Extract active Palbox base coordinates and optional names from Level.sav GVAS bytes."""
    bases: List[Dict[str, Any]] = []
    seen_coords: List[Tuple[str, float, float]] = []

    for pos in _find_property_headers(buf, b"BaseCampSaveData", b"MapProperty"):
        try:
            payload_size = struct.unpack_from("<Q", buf, pos)[0]
            end_limit = min(len(buf), pos + 8 + payload_size + 256)
            section = buf[pos : end_limit]

            # Look for top-level BaseCamp RawData ByteProperty blocks inside BaseCampSaveData.
            # Notice WorkerDirector/WorkCollection also contain RawData ByteProperties, so we
            # locate ByteProperty arrays after "RawData\0" whose length is >= 80 bytes and
            # whose offset 48..72 decodes to valid UE world coordinates.
            needle = b"RawData\x00"
            cursor = 0
            while True:
                idx = section.find(needle, cursor)
                if idx < 0:
                    break
                cursor = idx + 1
                if idx >= 4:
                    (dlen,) = struct.unpack_from("<i", section, idx - 4)
                    if dlen != len(needle):
                        continue
                type_pos = idx + len(needle)
                try:
                    tname, after_t = _read_fstring(section, type_pos)
                except ValueError:
                    continue
                if tname != "ArrayProperty":
                    continue
                if after_t + 16 > len(section):
                    continue
                inner_type, after_inner = _read_fstring(section, after_t + 8)
                if inner_type != "ByteProperty":
                    continue
                if after_inner + 5 > len(section):
                    continue
                (byte_count,) = struct.unpack_from("<I", section, after_inner + 1)
                raw_start = after_inner + 5
                if byte_count < 76 or byte_count > 4096 or raw_start + byte_count > len(section):
                    continue
                raw_bytes = section[raw_start : raw_start + byte_count]
                wx, wy, _wz = struct.unpack_from("<ddd", raw_bytes, 48)
                if abs(wx) < 1.0 and abs(wy) < 1.0:
                    continue
                mapped = _ue_to_map_coords(wx, wy)
                if not mapped:
                    continue
                layer, x_norm, y_norm = mapped
                if any(
                    l == layer and abs(x - x_norm) < 2.0 and abs(y - y_norm) < 2.0
                    for l, x, y in seen_coords
                ):
                    continue
                seen_coords.append((layer, x_norm, y_norm))

                # Try finding a base name after offset 16 inside raw_bytes or nearby UTF-16 FString
                name = ""
                if len(raw_bytes) >= 24:
                    # Palworld BaseCampSaveData often stores FString name at offset 16 or tail
                    for probe_off in (16, 20, 72, 76, 80, 84, 88, 92):
                        if probe_off + 4 <= len(raw_bytes):
                            (slen,) = struct.unpack_from("<i", raw_bytes, probe_off)
                            if -48 <= slen <= -2 or 2 <= slen <= 64:
                                try:
                                    cand, _ = _read_fstring(raw_bytes, probe_off)
                                    cleaned = cand.strip("\x00 ").strip()
                                    if len(cleaned) >= 2 and all(ch.isprintable() for ch in cleaned):
                                        name = cleaned
                                        break
                                except ValueError:
                                    pass
                bases.append(
                    {
                        "name": name or f"Palbox Base #{len(bases) + 1}",
                        "map_layer": layer,
                        "x": x_norm,
                        "y": y_norm,
                        "world_x": round(wx, 1),
                        "world_y": round(wy, 1),
                    }
                )
        except Exception:
            continue
    return bases


_VALID_STATIC_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,78}$")


def _parse_item_containers(buf: bytes) -> Dict[str, int]:
    """Scan PalItemSlotSaveData RawData byte arrays for item StaticId & stack counts."""
    counts: Dict[str, int] = {}
    needle = b"RawData\x00"

    # Restrict scanning around ItemContainerSaveData / InventoryInfo if present so we
    # never accidentally match unrelated ByteProperties, while still catching player & base chests.
    search_windows: List[Tuple[int, int]] = []
    for anchor in (b"ItemContainerSaveData\x00", b"InventoryInfo\x00"):
        pos = 0
        while True:
            idx = buf.find(anchor, pos)
            if idx < 0:
                break
            pos = idx + 1
            # Check declared length prefix
            if idx >= 4:
                (dlen,) = struct.unpack_from("<i", buf, idx - 4)
                if dlen != len(anchor):
                    continue
            prop_end = idx + len(anchor)
            try:
                tname, after_t = _read_fstring(buf, prop_end)
                if tname in ("MapProperty", "StructProperty", "ArrayProperty") and after_t + 8 <= len(buf):
                    (psize,) = struct.unpack_from("<Q", buf, after_t)
                    if 0 < psize < len(buf):
                        search_windows.append((after_t, min(len(buf), after_t + 8 + psize + 64)))
                        continue
            except ValueError:
                pass
            search_windows.append((idx, min(len(buf), idx + 512 * 1024)))

    if not search_windows:
        return counts

    # Merge overlapping search windows so each slot is counted strictly once
    search_windows.sort()
    merged: List[Tuple[int, int]] = []
    for ws, we in search_windows:
        if merged and ws <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], we))
        else:
            merged.append((ws, we))

    seen_offsets = set()
    for ws, we in merged:
        cur = ws
        while cur < we:
            idx = buf.find(needle, cur, we)
            if idx < 0:
                break
            cur = idx + 1
            if idx >= 4:
                (dlen,) = struct.unpack_from("<i", buf, idx - 4)
                if dlen != len(needle):
                    continue
            try:
                tname, after_t = _read_fstring(buf, idx + len(needle))
                if tname != "ArrayProperty" or after_t + 16 > len(buf):
                    continue
                inner_type, after_inner = _read_fstring(buf, after_t + 8)
                if inner_type != "ByteProperty" or after_inner + 5 > len(buf):
                    continue
                (byte_count,) = struct.unpack_from("<I", buf, after_inner + 1)
                raw_start = after_inner + 5
                if raw_start in seen_offsets:
                    continue
                if byte_count < 16 or byte_count > 128 or raw_start + byte_count > len(buf):
                    continue
                slot_idx, item_count, str_len = struct.unpack_from("<iii", buf, raw_start)
                if slot_idx < 0 or slot_idx > 2000:
                    continue
                if item_count <= 0 or item_count > 99_999_999:
                    continue
                if str_len < 3 or str_len > 80 or raw_start + 12 + str_len > raw_start + byte_count:
                    continue
                raw_id = buf[raw_start + 12 : raw_start + 12 + str_len]
                if not raw_id.endswith(b"\x00"):
                    continue
                static_id = raw_id[:-1].decode("ascii", errors="strict")
                if not _VALID_STATIC_ID_RE.match(static_id):
                    continue
                seen_offsets.add(raw_start)
                counts[static_id] = counts.get(static_id, 0) + item_count
            except Exception:
                continue

    return counts


def discover_palworld_saves(save_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Discover local Palworld save worlds strictly read-only."""
    root = save_root or get_palworld_save_root()
    if not root.is_dir():
        return []

    worlds: List[Dict[str, Any]] = []
    for steam_dir in sorted(root.iterdir()):
        if not steam_dir.is_dir() or steam_dir.name.startswith("."):
            continue
        for world_dir in sorted(steam_dir.iterdir()):
            if not world_dir.is_dir():
                continue
            level_sav = world_dir / "Level.sav"
            if not level_sav.is_file():
                continue

            world_name = world_dir.name
            host_name = ""
            host_level = None
            in_game_day = None
            compression = "unknown"

            try:
                with open(level_sav, "rb") as f:
                    header = f.read(16)
                compression = _detect_sav_compression(header)
            except OSError:
                pass

            level_meta = world_dir / "LevelMeta.sav"
            if level_meta.is_file():
                try:
                    raw_meta = level_meta.read_bytes()
                    gvas_meta = decompress_palworld_sav(raw_meta)
                    wname = _parse_str_property(gvas_meta, "WorldName")
                    if wname:
                        world_name = wname
                    hname = _parse_str_property(gvas_meta, "HostPlayerName")
                    if hname:
                        host_name = hname
                    host_level = _parse_int_property(gvas_meta, "HostPlayerLevel")
                    in_game_day = _parse_int_property(gvas_meta, "InGameDay")
                except Exception as exc:
                    logger.debug("Could not parse LevelMeta for %s: %s", world_dir, exc)

            players_dir = world_dir / "Players"
            player_files = (
                [p for p in players_dir.glob("*.sav") if "_dps" not in p.name.lower()]
                if players_dir.is_dir()
                else []
            )
            stat = level_sav.stat()
            worlds.append(
                {
                    "world_id": world_dir.name,
                    "steam_id": steam_dir.name,
                    "world_path": str(world_dir.resolve()),
                    "world_name": world_name,
                    "host_name": host_name,
                    "host_level": host_level,
                    "in_game_day": in_game_day,
                    "compression": compression,
                    "player_count": len(player_files),
                    "level_size_mb": round(stat.st_size / (1024 * 1024), 2),
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                }
            )

    worlds.sort(key=lambda w: w["modified_at"], reverse=True)
    return worlds


def validate_palworld_world_dir(world_path: str, save_root: Optional[Path] = None) -> Path:
    root = (save_root or get_palworld_save_root()).resolve()
    target = Path(world_path).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError("Selected save folder is outside Palworld's SaveGames directory.")
    if not (target / "Level.sav").is_file():
        raise ValueError("Selected folder does not contain Level.sav.")
    return target


def parse_palworld_world_save(world_dir: Path, player_id: Optional[str] = None) -> Dict[str, Any]:
    """Read and parse Palworld Level.sav + Players/*.sav into normalized progression data."""
    level_sav = world_dir / "Level.sav"
    level_gvas = decompress_palworld_sav(level_sav.read_bytes())

    players_dir = world_dir / "Players"
    player_files: List[Path] = []
    if players_dir.is_dir():
        for p in sorted(players_dir.glob("*.sav")):
            if "_dps" in p.name.lower():
                continue
            if player_id and p.stem != player_id:
                continue
            player_files.append(p)
        if not player_files and player_id:
            player_files = [
                p for p in sorted(players_dir.glob("*.sav")) if "_dps" not in p.name.lower()
            ]

    unlocked_techs: set[str] = set()
    pal_captures: Dict[str, int] = _parse_name_int_map(level_gvas, "PalCaptureCount")
    inventory_counts: Dict[str, int] = _parse_item_containers(level_gvas)
    fast_travel_flags: Dict[str, bool] = _parse_name_bool_map(level_gvas, "FastTravelPointUnlockFlag")
    tower_boss_flags: Dict[str, bool] = _parse_name_bool_map(level_gvas, "TowerBossDefeatFlag")
    normal_boss_flags: Dict[str, bool] = _parse_name_bool_map(level_gvas, "NormalBossDefeatFlag")

    for pfile in player_files:
        try:
            pgvas = decompress_palworld_sav(pfile.read_bytes())
        except Exception as exc:
            logger.warning("Skipping unreadable player save %s: %s", pfile.name, exc)
            continue
        for tech in _parse_name_array(pgvas, "UnlockedRecipeTechnologyNames"):
            unlocked_techs.add(tech)
        for pal_id, cnt in _parse_name_int_map(pgvas, "PalCaptureCount").items():
            pal_captures[pal_id] = max(pal_captures.get(pal_id, 0), cnt)
        for item_id, cnt in _parse_item_containers(pgvas).items():
            inventory_counts[item_id] = inventory_counts.get(item_id, 0) + cnt
        for guid, unlocked in _parse_name_bool_map(pgvas, "FastTravelPointUnlockFlag").items():
            if unlocked:
                fast_travel_flags[guid] = True
        for bkey, defeated in _parse_name_bool_map(pgvas, "TowerBossDefeatFlag").items():
            if defeated:
                tower_boss_flags[bkey] = True
        for nkey, defeated in _parse_name_bool_map(pgvas, "NormalBossDefeatFlag").items():
            if defeated:
                normal_boss_flags[nkey] = True

    fast_travel_guids = {guid.upper(): unlocked for guid, unlocked in fast_travel_flags.items() if unlocked}

    defeated_tower_bosses = {
        key.replace("BOSS_BATTLE_NAME_", "", 1)
        for key, defeated in tower_boss_flags.items()
        if defeated
    }

    defeated_normal_bosses = {
        key for key, defeated in normal_boss_flags.items() if defeated
    }

    bases = _parse_base_camps(level_gvas)

    world_name = world_dir.name
    level_meta = world_dir / "LevelMeta.sav"
    if level_meta.is_file():
        try:
            gmeta = decompress_palworld_sav(level_meta.read_bytes())
            wname = _parse_str_property(gmeta, "WorldName")
            if wname:
                world_name = wname
        except Exception:
            pass

    owned_pals = _parse_owned_pals(level_gvas)

    return {
        "world_id": world_dir.name,
        "world_name": world_name,
        "player_files": [p.name for p in player_files],
        "unlocked_techs": sorted(unlocked_techs),
        "fast_travel_guids": sorted(fast_travel_guids.keys()),
        "defeated_tower_bosses": sorted(defeated_tower_bosses),
        "defeated_normal_bosses": sorted(defeated_normal_bosses),
        "pal_captures": pal_captures,
        "owned_pals": owned_pals,
        "bases": bases,
        "inventory_static_counts": inventory_counts,
    }


_PLAYER_POS_CACHE: Dict[str, Tuple[int, Optional[Dict[str, Any]]]] = {}
_MAX_PLAYER_POS_CACHE_ENTRIES = 64


def _cache_player_pos(cache_key: str, mtime_ns: int, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    _PLAYER_POS_CACHE.pop(cache_key, None)
    if len(_PLAYER_POS_CACHE) >= _MAX_PLAYER_POS_CACHE_ENTRIES:
        _PLAYER_POS_CACHE.pop(next(iter(_PLAYER_POS_CACHE)), None)
    _PLAYER_POS_CACHE[cache_key] = (mtime_ns, value)
    return value


def parse_palworld_player_position(
    world_dir: Path,
    player_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Fast strictly read-only read of player LastTransform position from Players/*.sav."""
    players_dir = world_dir / "Players"
    if not players_dir.is_dir():
        return None
    candidates = [
        p for p in sorted(players_dir.glob("*.sav")) if "_dps" not in p.name.lower()
    ]
    if not candidates:
        return None
    pfile = (
        next((p for p in candidates if p.stem == player_id), None)
        if player_id
        else max(candidates, key=lambda p: p.stat().st_mtime)
    )
    if pfile is None or not pfile.is_file():
        return None

    stat = pfile.stat()
    cache_key = str(pfile.resolve())
    cached = _PLAYER_POS_CACHE.get(cache_key)
    if cached and cached[0] == stat.st_mtime_ns:
        return cached[1]

    pgvas = decompress_palworld_sav(pfile.read_bytes())
    lt_pos = pgvas.find(b"LastTransform\x00")
    t_pos = pgvas.find(b"Translation\x00", lt_pos if lt_pos >= 0 else 0)
    if t_pos < 0:
        return _cache_player_pos(cache_key, stat.st_mtime_ns, None)
    v_pos = pgvas.find(b"Vector\x00", t_pos)
    vec_offset = v_pos + 7 + 17
    if v_pos < 0 or vec_offset + 24 > len(pgvas):
        return _cache_player_pos(cache_key, stat.st_mtime_ns, None)

    wx, wy, wz = struct.unpack_from("<ddd", pgvas, vec_offset)
    if abs(wx) < 1.0 and abs(wy) < 1.0:
        return _cache_player_pos(cache_key, stat.st_mtime_ns, None)
    mapped = _ue_to_map_coords(wx, wy)
    if not mapped:
        return _cache_player_pos(cache_key, stat.st_mtime_ns, None)

    layer, x_norm, y_norm = mapped
    result = {
        "x": x_norm,
        "y": y_norm,
        "map_layer": layer,
        "world_x": round(wx, 1),
        "world_y": round(wy, 1),
        "world_z": round(wz, 1),
        "player_file": pfile.name,
        "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
    }
    return _cache_player_pos(cache_key, stat.st_mtime_ns, result)


def _parse_owned_pals(level_gvas: bytes) -> List[Dict[str, Any]]:
    """Extract captured/owned Pal instances with levels, IVs, and passive traits from Level.sav."""
    cids = _find_property_headers(level_gvas, b"CharacterID", b"NameProperty")
    if not cids:
        return []

    out: List[Dict[str, Any]] = []
    for idx, cpos in enumerate(cids):
        next_pos = cids[idx + 1] if idx + 1 < len(cids) else len(level_gvas)
        chunk_end = min(next_pos, cpos + 2200)
        try:
            raw_cid, _ = _read_fstring(level_gvas, cpos + 9)
        except Exception:
            continue
        if not raw_cid or raw_cid == "None":
            continue
        chunk = level_gvas[cpos:chunk_end]
        # Skip wild/unowned entries and human players
        if b"OwnerPlayerUId\x00" not in chunk:
            continue
        is_player_pos = chunk.find(b"IsPlayer\x00")
        if is_player_pos >= 0:
            # Check BoolProperty byte (~22..24 bytes after IsPlayer\0)
            pchunk = chunk[is_player_pos : is_player_pos + 40]
            if b"BoolProperty\x00" in pchunk:
                continue

        is_alpha = raw_cid.startswith("BOSS_")
        pal_id = raw_cid.removeprefix("BOSS_")
        level = _parse_byte_property(chunk, "Level") or 1
        rank = _parse_byte_property(chunk, "Rank") or 1
        hp_iv = _parse_byte_property(chunk, "Talent_HP")
        atk_iv = _parse_byte_property(chunk, "Talent_Shot") or _parse_byte_property(chunk, "Talent_Melee")
        def_iv = _parse_byte_property(chunk, "Talent_Defense")
        passives = _parse_name_array(chunk, "PassiveSkillList")

        out.append(
            {
                "pal_id": pal_id,
                "is_alpha": is_alpha,
                "level": level,
                "rank": rank,
                "hp_iv": hp_iv,
                "atk_iv": atk_iv,
                "def_iv": def_iv,
                "passives": passives,
            }
        )

    out.sort(
        key=lambda p: (
            -int(p["level"]),
            -len(p["passives"]),
            -int(p["rank"]),
            str(p["pal_id"]),
        )
    )
    return out[:1000]


def sync_palworld_save_to_db(
    conn: sqlite3.Connection,
    game_id: str,
    world_path: str,
    options: Optional[Dict[str, Any]] = None,
    save_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Parse a local Palworld world folder and merge progress into Sidequest's SQLite DB."""
    opts = options or {}
    sync_tech = bool(opts.get("sync_tech", True))
    sync_fast_travels = bool(opts.get("sync_fast_travels", True))
    sync_bosses = bool(opts.get("sync_bosses", True))
    sync_bases = bool(opts.get("sync_bases", True))
    sync_inventory = bool(opts.get("sync_inventory", True))
    sync_paldex = bool(opts.get("sync_paldex", True))

    world_dir = validate_palworld_world_dir(world_path, save_root=save_root)
    parsed = parse_palworld_world_save(world_dir, player_id=opts.get("player_id"))

    compendium = get_game_data(conn, game_id, "compendium") or {}
    ft_guid_map: Dict[str, str] = {
        str(k).upper(): str(v) for k, v in (compendium.get("ft_guid_map") or {}).items()
    }
    item_id_map: Dict[str, str] = get_game_data(conn, game_id, "item_id_map") or {}

    summary: Dict[str, Any] = {
        "world_id": parsed["world_id"],
        "world_name": parsed["world_name"],
        "world_path": str(world_dir.resolve()),
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "tech_unlocked": 0,
        "fast_travels_completed": 0,
        "bosses_completed": 0,
        "bases_synced": 0,
        "pals_captured": 0,
        "inventory_items_synced": 0,
        "inventory_total_units": 0,
    }

    now = summary["synced_at"]

    if sync_tech and parsed["unlocked_techs"]:
        unlocked_lower = {t.lower() for t in parsed["unlocked_techs"]}
        rows = conn.execute(
            "SELECT id, source_key, name, unlocked FROM sq_tech_nodes WHERE game_id = ?",
            (game_id,),
        ).fetchall()
        to_unlock: List[str] = []
        for row in rows:
            skey = str(row["source_key"] or "")
            raw_tech_key = skey.split(":", 1)[1] if ":" in skey else skey
            if raw_tech_key.lower() in unlocked_lower or str(row["name"] or "").lower() in unlocked_lower:
                if not int(row["unlocked"] or 0):
                    summary["tech_unlocked"] += 1
                to_unlock.append(row["id"])
        for node_id in to_unlock:
            conn.execute(
                "UPDATE sq_tech_nodes SET unlocked = 1 WHERE id = ?",
                (node_id,),
            )

    if sync_fast_travels and parsed["fast_travel_guids"]:
        matched_source_keys = [
            ft_guid_map[g] for g in parsed["fast_travel_guids"] if g in ft_guid_map
        ]
        if matched_source_keys:
            rows = conn.execute(
                "SELECT id, source_key, found FROM sq_pins WHERE game_id = ? AND source_key LIKE 'pw-ft:%'",
                (game_id,),
            ).fetchall()
            key_set = set(matched_source_keys)
            for row in rows:
                if row["source_key"] in key_set:
                    if not int(row["found"] or 0):
                        summary["fast_travels_completed"] += 1
                    conn.execute(
                        "UPDATE sq_pins SET found = 1 WHERE id = ?",
                        (row["id"],),
                    )

    if sync_bosses:
        boss_source_keys: set[str] = set()
        for tkey in parsed["defeated_tower_bosses"]:
            boss_source_keys.add(f"pw-tower:{tkey}".lower())
        for nkey in parsed["defeated_normal_bosses"]:
            boss_source_keys.add(f"pw-boss:{nkey}".lower())

        if boss_source_keys:
            rows = conn.execute(
                "SELECT id, source_key, found FROM sq_pins WHERE game_id = ? AND (source_key LIKE 'pw-tower:%' OR source_key LIKE 'pw-boss:%')",
                (game_id,),
            ).fetchall()
            for row in rows:
                skey = str(row["source_key"] or "").lower()
                if skey in boss_source_keys:
                    if not int(row["found"] or 0):
                        summary["bosses_completed"] += 1
                    conn.execute(
                        "UPDATE sq_pins SET found = 1 WHERE id = ?",
                        (row["id"],),
                    )

    if sync_bases and parsed["bases"]:
        import json

        grow = conn.execute(
            "SELECT bases_json FROM sq_games WHERE id = ?",
            (game_id,),
        ).fetchone()
        existing_bases: List[Dict[str, Any]] = []
        if grow:
            try:
                raw_b = json.loads(grow["bases_json"] or "[]")
                existing_bases = [
                    b
                    for b in raw_b
                    if isinstance(b, dict) and not str(b.get("notes") or "").startswith("[save-sync]")
                ]
            except Exception:
                existing_bases = []

        has_primary = any(bool(b.get("is_primary")) for b in existing_bases)
        synced_bases: List[Dict[str, Any]] = []
        for idx, base in enumerate(parsed["bases"]):
            synced_bases.append(
                {
                    "id": f"{game_id}-sync-base-{idx + 1}",
                    "label": base["name"],
                    "x": base["x"],
                    "y": base["y"],
                    "map_layer": base["map_layer"],
                    "is_primary": (not has_primary and idx == 0),
                    "color": _SAVE_BASECamp_COLORS[idx % len(_SAVE_BASECamp_COLORS)],
                    "notes": f"[save-sync] {parsed['world_name']}",
                }
            )
            summary["bases_synced"] += 1

        update_game(conn, game_id, {"bases": synced_bases + existing_bases})

    if sync_paldex:
        captured_map = {
            k: int(v) for k, v in parsed["pal_captures"].items() if int(v) > 0
        }
        set_game_data(conn, game_id, "pal_captures", captured_map, commit=False)
        set_game_data(conn, game_id, "owned_pals", parsed.get("owned_pals") or [], commit=False)
        summary["pals_captured"] = len(captured_map)

    if sync_inventory:
        import json

        # Map raw StaticIds to canonical recipe/localized item names where possible
        recipes = conn.execute(
            "SELECT name, stats_json FROM sq_recipes WHERE game_id = ?",
            (game_id,),
        ).fetchall()
        static_to_item: Dict[str, str] = {}
        for k, v in item_id_map.items():
            static_to_item[k.lower()] = v
        # Prefer exact recipe name mapping when stats_json carries static_id
        for row in recipes:
            try:
                stats = json.loads(row["stats_json"] or "{}")
                sid = str(stats.get("static_id") or "")
                if sid:
                    static_to_item[sid.lower()] = row["name"]
            except Exception:
                pass

        aggregated_items: Dict[str, int] = {}
        for static_id, cnt in parsed["inventory_static_counts"].items():
            display_name = static_to_item.get(static_id.lower()) or static_id
            aggregated_items[display_name] = aggregated_items.get(display_name, 0) + int(cnt)

        set_game_data(
            conn,
            game_id,
            "saved_inventory",
            {
                "by_name": aggregated_items,
                "by_static_id": parsed["inventory_static_counts"],
                "updated_at": now,
            },
            commit=False,
        )
        summary["inventory_items_synced"] = len(aggregated_items)
        summary["inventory_total_units"] = sum(aggregated_items.values())

    set_game_data(conn, game_id, "last_save_sync", summary, commit=False)
    _touch_game(conn, game_id)
    conn.commit()
    return summary


SAVE_SYNC_PROVIDERS: Dict[str, Dict[str, Any]] = {
    "palworld": {
        "id": "palworld",
        "label": "Palworld (.sav)",
        "get_root": get_palworld_save_root,
        "discover": discover_palworld_saves,
        "sync": sync_palworld_save_to_db,
        "validate_dir": validate_palworld_world_dir,
        "live_position": parse_palworld_player_position,
    }
}


def get_save_sync_provider(game_id: str) -> Optional[Dict[str, Any]]:
    return SAVE_SYNC_PROVIDERS.get((game_id or "").strip().lower())
