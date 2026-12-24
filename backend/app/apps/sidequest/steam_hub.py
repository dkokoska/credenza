from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import json
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests

from ...core.curated_lists import build_curated_advice_context
from ...core.database import get_core_settings
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)

VALID_LIBRARY_STATUSES = {
    "playing",
    "next_up",
    "backlog",
    "completed",
    "endless",
    "shelved",
}

DEFAULT_STEAM_COMMON_DIRS = (
    [
        r"D:\SteamLibrary\steamapps\common",
        r"C:\Program Files (x86)\Steam\steamapps\common",
        r"E:\SteamLibrary\steamapps\common",
    ]
    if sys.platform == "win32"
    else [
        str(Path.home() / ".local/share/Steam/steamapps/common"),
        str(Path.home() / ".steam/steam/steamapps/common"),
        str(Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common"),
    ]
)
STEAM_VDF_PATH = (
    Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    if sys.platform == "win32"
    else Path.home() / ".local/share/Steam/steamapps/libraryfolders.vdf"
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_WS_RE = re.compile(r"\s+")
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+", re.I)
_TRADEMARK_RE = re.compile(r"[™®©]")
_PAREN_RE = re.compile(r"\([^)]*\)")
_VANITY_URL_RE = re.compile(r"steamcommunity\.com/(id|profiles)/([^/?#]+)", re.I)


def norm_title(raw: str) -> str:
    txt = _TRADEMARK_RE.sub("", str(raw or "")).lower()
    txt = _PAREN_RE.sub(" ", txt)
    txt = _NON_ALNUM_RE.sub(" ", txt)
    txt = _WS_RE.sub(" ", txt).strip()
    txt = _LEADING_ARTICLE_RE.sub("", txt).strip()
    return txt


def _safe_json_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        out: List[str] = []
        seen: set[str] = set()
        for item in raw:
            clean = str(item or "").strip()
            if clean and clean.lower() not in seen:
                seen.add(clean.lower())
                out.append(clean[:64])
        return out
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return _safe_json_list(parsed)
        except Exception:
            pass
    return []


def _epoch_to_iso(ts: Any) -> str:
    try:
        val = int(ts or 0)
    except (TypeError, ValueError):
        return ""
    if val <= 0:
        return ""
    try:
        return datetime.fromtimestamp(val, tz=timezone.utc).isoformat()
    except Exception:
        return ""


def _steam_header_url(appid: Optional[int]) -> str:
    if not appid or int(appid) <= 0:
        return ""
    return f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{int(appid)}/header.jpg"


def _steam_cover_url(appid: Optional[int]) -> str:
    if not appid or int(appid) <= 0:
        return ""
    return f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{int(appid)}/library_600x900_2x.jpg"


def _steam_hero_url(appid: Optional[int]) -> str:
    if not appid or int(appid) <= 0:
        return ""
    return f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{int(appid)}/library_hero.jpg"


def _format_store_asset_rel(raw: str) -> str:
    clean = str(raw or "").strip()
    if not clean:
        return ""
    if clean.startswith("http"):
        return clean.replace(
            "https://shared.fastly.steamstatic.com/steam/apps/",
            "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/",
        )
    rel = clean.lstrip("/")
    if not rel.startswith("store_item_assets/"):
        rel = f"store_item_assets/{rel}"
    return f"https://shared.fastly.steamstatic.com/{rel}"


_TAG_STRIP_RE = re.compile(r"<[^>]+>|\[/?[a-z0-9=*#_/]+\]", re.I)

_STEAM_CATEGORY_MAP: Dict[int, str] = {
    1: "Multiplayer",
    2: "Single-player",
    9: "Co-op",
    18: "Partial Controller",
    28: "Full Controller",
    36: "Online PvP",
    38: "Online Co-op",
    49: "PvP",
}
_DECK_COMPAT_MAP: Dict[int, str] = {
    3: "verified",
    2: "playable",
    1: "unsupported",
}


def _rate_pause(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def _clean_excerpt(raw: str, max_len: int = 240) -> str:
    txt = html.unescape(_TAG_STRIP_RE.sub(" ", str(raw or "")))
    txt = _WS_RE.sub(" ", txt).strip()
    if len(txt) > max_len:
        return txt[: max_len - 1].rstrip() + "…"
    return txt


def get_steam_hub_settings(
    conn: sqlite3.Connection,
    *,
    include_secret: bool = False,
) -> Dict[str, Any]:
    rows = conn.execute("SELECT key, value FROM sq_steam_settings").fetchall()
    raw_map: Dict[str, str] = {str(r["key"]): str(r["value"]) for r in rows}
    api_key = raw_map.get("steam_api_key", "").strip()
    igdb_id = raw_map.get("igdb_client_id", "").strip()
    igdb_secret = raw_map.get("igdb_client_secret", "").strip()
    result: Dict[str, Any] = {
        "has_steam_api_key": bool(api_key),
        "steam_id": raw_map.get("steam_id", "").strip(),
        "extra_steam_paths": raw_map.get("extra_steam_paths", "").strip(),
        "last_library_sync_at": raw_map.get("last_library_sync_at", "").strip(),
        "last_wishlist_sync_at": raw_map.get("last_wishlist_sync_at", "").strip(),
        "has_igdb_credentials": bool(igdb_id and igdb_secret),
        "last_igdb_sync_at": raw_map.get("last_igdb_sync_at", "").strip(),
    }
    if include_secret:
        result["steam_api_key"] = api_key
        result["igdb_client_id"] = igdb_id
        result["igdb_client_secret"] = igdb_secret
        result["igdb_access_token"] = raw_map.get("igdb_access_token", "").strip()
        result["igdb_token_expires_at"] = raw_map.get("igdb_token_expires_at", "").strip()
    return result


def _set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO sq_steam_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def save_steam_hub_settings(
    conn: sqlite3.Connection,
    *,
    steam_api_key: Optional[str] = None,
    steam_id: Optional[str] = None,
    extra_steam_paths: Optional[str] = None,
    igdb_client_id: Optional[str] = None,
    igdb_client_secret: Optional[str] = None,
) -> Dict[str, Any]:
    if steam_api_key is not None and steam_api_key.strip():
        _set_setting(conn, "steam_api_key", steam_api_key.strip())
    if steam_id is not None:
        _set_setting(conn, "steam_id", steam_id.strip())
    if extra_steam_paths is not None:
        _set_setting(conn, "extra_steam_paths", extra_steam_paths.strip())
    if igdb_client_id is not None and igdb_client_id.strip():
        _set_setting(conn, "igdb_client_id", igdb_client_id.strip())
        # Invalidate cached token if client_id changes
        conn.execute("DELETE FROM sq_steam_settings WHERE key IN ('igdb_access_token', 'igdb_token_expires_at')")
    if igdb_client_secret is not None and igdb_client_secret.strip():
        _set_setting(conn, "igdb_client_secret", igdb_client_secret.strip())
        conn.execute("DELETE FROM sq_steam_settings WHERE key IN ('igdb_access_token', 'igdb_token_expires_at')")
    conn.commit()
    return get_steam_hub_settings(conn, include_secret=False)


def clear_steam_api_key(conn: sqlite3.Connection) -> Dict[str, Any]:
    conn.execute("DELETE FROM sq_steam_settings WHERE key = 'steam_api_key'")
    conn.commit()
    return get_steam_hub_settings(conn, include_secret=False)


def clear_igdb_credentials(conn: sqlite3.Connection) -> Dict[str, Any]:
    conn.execute(
        "DELETE FROM sq_steam_settings WHERE key IN "
        "('igdb_client_id', 'igdb_client_secret', 'igdb_access_token', 'igdb_token_expires_at')"
    )
    conn.commit()
    return get_steam_hub_settings(conn, include_secret=False)


def _detect_folder_engine(folder: Path) -> Tuple[str, int]:
    engine = "Other"
    ue_pak_count = 0
    if not folder.is_dir():
        return engine, ue_pak_count
    try:
        paks_matches = list(folder.glob("*/Content/Paks/*.pak")) + list(folder.glob("Content/Paks/*.pak"))
        if paks_matches:
            return "Unreal Engine", len(paks_matches)
        if (folder / "UnityPlayer.dll").is_file() or any(folder.glob("*_Data")):
            return "Unity", 0
        if any(folder.glob("*.pck")):
            return "Godot", 0
    except Exception:
        pass
    return engine, ue_pak_count


def _parse_acf_kv(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for m in re.finditer(r'"([^"]+)"\s+"([^"]*)"', text):
        k = m.group(1).strip().lower()
        if k not in out:
            out[k] = m.group(2).strip()
    return out


def scan_local_steam_manifests(
    extra_paths: str = "",
    *,
    common_dirs: Optional[List[str]] = None,
    vdf_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Scan local steamapps/appmanifest_*.acf files for installed Steam titles and engine metadata."""
    candidate_common_dirs: List[Path] = [Path(p) for p in (common_dirs if common_dirs is not None else DEFAULT_STEAM_COMMON_DIRS)]
    for raw_extra in (extra_paths or "").split(";"):
        cleaned = raw_extra.strip()
        if cleaned:
            candidate_common_dirs.append(Path(cleaned))

    active_vdf = vdf_path if vdf_path is not None else STEAM_VDF_PATH
    if isinstance(active_vdf, Path) and active_vdf.is_file():
        try:
            vdf_text = active_vdf.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf_text):
                lib_path = Path(m.group(1).replace("\\\\", "\\")) / "steamapps" / "common"
                candidate_common_dirs.append(lib_path)
        except Exception:
            pass

    seen_steamapps: set[str] = set()
    by_appid: Dict[int, Dict[str, Any]] = {}

    for common_dir in candidate_common_dirs:
        steamapps_dir = common_dir.parent if common_dir.name.lower() == "common" else common_dir
        norm_dir = str(steamapps_dir).rstrip("\\/").lower()
        if not norm_dir or norm_dir in seen_steamapps:
            continue
        seen_steamapps.add(norm_dir)
        if not steamapps_dir.is_dir():
            continue

        try:
            acf_files = sorted(steamapps_dir.glob("appmanifest_*.acf"))
        except Exception:
            continue

        for acf in acf_files:
            try:
                kv = _parse_acf_kv(acf.read_text(encoding="utf-8", errors="ignore"))
                appid = int(kv.get("appid") or 0)
                title = kv.get("name", "").strip()
                installdir = kv.get("installdir", "").strip()
                if appid <= 0 or not title:
                    continue
                if "steamworks common" in title.lower() or "proton " in title.lower() or "steam linux runtime" in title.lower():
                    continue
                folder = (steamapps_dir / "common" / installdir) if installdir else (steamapps_dir / "common" / title)
                engine, pak_cnt = _detect_folder_engine(folder)
                try:
                    disk_bytes = max(0, int(kv.get("sizeondisk") or 0))
                except (TypeError, ValueError):
                    disk_bytes = 0
                by_appid[appid] = {
                    "steam_appid": appid,
                    "title": title,
                    "install_path": str(folder) if folder.exists() else "",
                    "engine": engine,
                    "ue_pak_count": pak_cnt,
                    "disk_size_bytes": disk_bytes,
                }
            except Exception:
                continue

    return sorted(by_appid.values(), key=lambda x: x["title"].lower())


def resolve_steam_id64(api_key: str, raw_id: str) -> str:
    clean = (raw_id or "").strip()
    if not clean:
        raise ValueError("SteamID64 or Steam vanity profile URL is required.")
    m = _VANITY_URL_RE.search(clean)
    if m:
        kind = m.group(1).lower()
        ident = m.group(2).strip()
        if kind == "profiles" and ident.isdigit() and len(ident) >= 16:
            return ident
        clean = ident

    if clean.isdigit() and len(clean) >= 16:
        return clean

    if not api_key.strip():
        raise ValueError("Steam Web API key is required to resolve a Steam vanity username to SteamID64.")

    resp = requests.get(
        "https://api.steampowered.com/ISteamUser/ResolveVanityURL/v1/",
        params={"key": api_key.strip(), "vanityurl": clean},
        timeout=(6.0, 15.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code >= 400:
        raise ValueError(f"Steam ResolveVanityURL failed (HTTP {resp.status_code}).")
    payload = resp.json().get("response") or {}
    if int(payload.get("success") or 0) != 1 or not payload.get("steamid"):
        raise ValueError(f"Could not resolve Steam vanity ID '{clean}'. Use your 17-digit SteamID64.")
    return str(payload["steamid"]).strip()


def fetch_steam_owned_games(api_key: str, steam_id64: str) -> List[Dict[str, Any]]:
    resp = requests.get(
        "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/",
        params={
            "key": api_key.strip(),
            "steamid": steam_id64.strip(),
            "include_appinfo": 1,
            "include_played_free_games": 1,
            "include_free_sub": 1,
        },
        timeout=(6.0, 25.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code == 401 or resp.status_code == 403:
        raise ValueError("Steam rejected the API key (HTTP 401/403). Double-check your Steam Web API key.")
    if resp.status_code >= 400:
        raise ValueError(f"Steam GetOwnedGames failed (HTTP {resp.status_code}).")
    data = resp.json().get("response") or {}
    games = data.get("games")
    if not isinstance(games, list):
        raise ValueError(
            "Steam returned an empty library response. Make sure Steam Profile -> Privacy Settings -> 'Game details' is set to Public."
        )
    return games


def fetch_steam_wishlist_raw(api_key: str, steam_id64: str) -> List[Dict[str, Any]]:
    resp = requests.get(
        "https://api.steampowered.com/IWishlistService/GetWishlist/v1/",
        params={"key": api_key.strip(), "steamid": steam_id64.strip()},
        timeout=(6.0, 25.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code in (401, 403):
        raise ValueError("Steam rejected wishlist access (HTTP 401/403). Ensure your Steam Game details are Public.")
    if resp.status_code >= 400:
        raise ValueError(f"Steam GetWishlist failed (HTTP {resp.status_code}).")
    payload = resp.json().get("response") or {}
    items = payload.get("items") or []
    return items if isinstance(items, list) else []


def _extract_store_asset_url(assets: Dict[str, Any], keys: Any, fallback: str) -> str:
    if not isinstance(assets, dict):
        return fallback
    key_list = [keys] if isinstance(keys, str) else list(keys)
    fmt = str(assets.get("asset_url_format") or "").strip()
    for key in key_list:
        filename = str(assets.get(key) or "").strip()
        if not filename:
            continue
        if filename.startswith("http"):
            return _format_store_asset_rel(filename)
        if fmt and "${FILENAME}" in fmt:
            rel = fmt.replace("${FILENAME}", filename).lstrip("/")
            return _format_store_asset_rel(rel)
    return fallback


def fetch_steam_store_items_batch(api_key: str, appids: List[int]) -> Dict[int, Dict[str, Any]]:
    """Fetch store metadata (tags, release, reviews, pricing, artwork) via IStoreBrowseService/GetItems/v1."""
    clean_ids = sorted({int(x) for x in appids if int(x) > 0})
    results: Dict[int, Dict[str, Any]] = {}
    if not clean_ids:
        return results

    for idx in range(0, len(clean_ids), 40):
        chunk = clean_ids[idx : idx + 40]
        payload = {
            "ids": [{"appid": aid} for aid in chunk],
            "context": {"language": "english", "country_code": "US", "steam_realm": 1},
            "data_request": {
                "include_basic_info": True,
                "include_release": True,
                "include_tag_count": 6,
                "include_reviews": True,
                "include_assets": True,
                "include_platforms": True,
                "include_all_purchase_options": False,
            },
        }
        url = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
        params: Dict[str, str] = {"input_json": json.dumps(payload, separators=(",", ":"))}
        if api_key.strip():
            params["key"] = api_key.strip()
        resp = requests.get(url, params=params, timeout=(6.0, 20.0))
        resp.encoding = "utf-8"
        if resp.status_code == 429:
            _rate_pause(2.5)
            continue
        if resp.status_code >= 400:
            continue
        if idx + 40 < len(clean_ids):
            _rate_pause(0.35)
        store_items = (resp.json().get("response") or {}).get("store_items") or []
        for item in store_items:
            if not isinstance(item, dict):
                continue
            try:
                aid = int(item.get("appid") or item.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if aid <= 0:
                continue

            basic = item.get("basic_info") or {}
            release = item.get("release") or {}
            reviews_blk = (item.get("reviews") or {}).get("summary_filtered") or (item.get("reviews") or {}).get("summary_unfiltered") or {}
            assets = item.get("assets") or {}
            purchase = item.get("best_purchase_option") or {}

            genres: List[str] = []
            for raw_g in (item.get("genres") or basic.get("genres") or []):
                if isinstance(raw_g, dict):
                    nm = str(raw_g.get("name") or raw_g.get("description") or "").strip()
                else:
                    nm = str(raw_g or "").strip()
                if nm and nm not in genres:
                    genres.append(nm)

            tags: List[str] = []
            for raw_t in (item.get("tags") or []):
                if isinstance(raw_t, dict):
                    nm = str(raw_t.get("name") or "").strip()
                else:
                    nm = str(raw_t or "").strip()
                if nm and nm not in tags:
                    tags.append(nm)

            rel_ts = release.get("steam_release_date") or release.get("original_release_date")
            rel_display = str(release.get("custom_release_date_message") or "").strip()
            rel_iso = _epoch_to_iso(rel_ts)
            release_date = (rel_iso[:10] if rel_iso else rel_display)[:48]
            is_coming_soon = bool(release.get("is_coming_soon") or item.get("is_coming_soon"))

            rev_pct = reviews_blk.get("percent_positive")
            rev_summary = str(reviews_blk.get("review_score_label") or reviews_blk.get("review_score_desc") or "").strip()

            discount_pct = int(purchase.get("discount_pct") or 0)
            price_fmt = str(purchase.get("formatted_final_price") or ("Free" if item.get("is_free") else "")).strip()

            header_url = _extract_store_asset_url(assets, ("header", "header_2x", "main_capsule"), _steam_header_url(aid))
            cover_url = _extract_store_asset_url(assets, ("library_capsule_2x", "library_capsule"), _steam_cover_url(aid))
            hero_url = _extract_store_asset_url(assets, ("library_hero_2x", "library_hero", "page_background"), _steam_hero_url(aid))

            short_desc = str(basic.get("short_description") or "").strip()[:420]
            devs: List[str] = []
            for raw_d in (basic.get("developers") or []):
                nm = str(raw_d.get("name") or "").strip() if isinstance(raw_d, dict) else str(raw_d or "").strip()
                if nm and nm not in devs:
                    devs.append(nm)

            game_modes: List[str] = []
            cats_blk = item.get("categories") or {}
            if isinstance(cats_blk, dict):
                for cid in (cats_blk.get("supported_player_categoryids") or []) + (cats_blk.get("feature_categoryids") or []) + (cats_blk.get("controller_categoryids") or []):
                    try:
                        lbl = _STEAM_CATEGORY_MAP.get(int(cid))
                        if lbl and lbl not in game_modes:
                            game_modes.append(lbl)
                    except (TypeError, ValueError):
                        pass

            platforms_blk = item.get("platforms") or {}
            deck_raw = platforms_blk.get("steam_deck_compat_category") if isinstance(platforms_blk, dict) else None
            if deck_raw is None:
                deck_raw = item.get("steam_deck_compat_category")
            try:
                deck_compat = _DECK_COMPAT_MAP.get(int(deck_raw), "") if deck_raw is not None else ""
            except (TypeError, ValueError):
                deck_compat = ""

            results[aid] = {
                "steam_appid": aid,
                "name": str(item.get("name") or "").strip(),
                "genres": genres[:6],
                "tags": tags[:8],
                "release_date": release_date,
                "is_coming_soon": is_coming_soon,
                "review_summary": rev_summary,
                "review_pct": int(rev_pct) if rev_pct is not None else None,
                "price_formatted": price_fmt,
                "discount_pct": discount_pct,
                "header_image_url": header_url,
                "cover_image_url": cover_url,
                "hero_image_url": hero_url,
                "short_description": short_desc,
                "developers": devs[:4],
                "game_modes": game_modes[:6],
                "steam_deck_compat": deck_compat,
            }
    return results


def _companion_lookup_by_norm(conn: sqlite3.Connection) -> Dict[str, str]:
    rows = conn.execute("SELECT id, name FROM sq_games").fetchall()
    return {norm_title(str(r["name"])): str(r["id"]) for r in rows if norm_title(str(r["name"]))}


def _match_companion_id(title: str, lookup: Dict[str, str]) -> str:
    tn = norm_title(title)
    if not tn:
        return ""
    if tn in lookup:
        return lookup[tn]
    for k, gid in lookup.items():
        if len(k) >= 5 and len(tn) >= 5 and (k == tn or k in tn or tn in k):
            return gid
    return ""


def _row_to_library_item(r: sqlite3.Row) -> Dict[str, Any]:
    play_min = int(r["playtime_forever_min"] or 0)
    keys = set(r.keys())
    disk_bytes = int(r["disk_size_bytes"] or 0) if "disk_size_bytes" in keys else 0
    return {
        "id": int(r["id"]),
        "steam_appid": int(r["steam_appid"]) if r["steam_appid"] is not None else None,
        "title": str(r["title"]),
        "platform": str(r["platform"] or "steam"),
        "playtime_forever_min": play_min,
        "playtime_hours": round(play_min / 60.0, 1),
        "playtime_2weeks_min": int(r["playtime_2weeks_min"] or 0),
        "last_played_at": str(r["last_played_at"] or ""),
        "installed": bool(r["installed"]),
        "install_path": str(r["install_path"] or ""),
        "engine": str(r["engine"] or ""),
        "ue_pak_count": int(r["ue_pak_count"] or 0),
        "disk_size_bytes": disk_bytes,
        "disk_size_gb": round(disk_bytes / (1024 ** 3), 2) if disk_bytes > 0 else 0.0,
        "header_image_url": str(r["header_image_url"] or ""),
        "cover_image_url": str(r["cover_image_url"] or ""),
        "hero_image_url": (str(r["hero_image_url"] or "") if "hero_image_url" in keys else "") or _steam_hero_url(int(r["steam_appid"]) if r["steam_appid"] is not None else None),
        "genres": _safe_json_list(r["genres_json"]),
        "tags": _safe_json_list(r["tags_json"]),
        "collections": _safe_json_list(r["collections_json"]),
        "release_date": str(r["release_date"] or ""),
        "review_summary": str(r["review_summary"] or ""),
        "review_pct": int(r["review_pct"]) if r["review_pct"] is not None else None,
        "short_description": str(r["short_description"] or "") if "short_description" in keys else "",
        "developers": _safe_json_list(r["developers_json"]) if "developers_json" in keys else [],
        "game_modes": _safe_json_list(r["game_modes_json"]) if "game_modes_json" in keys else [],
        "steam_deck_compat": str(r["steam_deck_compat"] or "") if "steam_deck_compat" in keys else "",
        "achievements_unlocked": int(r["achievements_unlocked"]) if ("achievements_unlocked" in keys and r["achievements_unlocked"] is not None) else None,
        "achievements_total": int(r["achievements_total"]) if ("achievements_total" in keys and r["achievements_total"] is not None) else None,
        "achievements_pct": round(float(r["achievements_pct"]), 1) if ("achievements_pct" in keys and r["achievements_pct"] is not None) else None,
        "igdb_id": int(r["igdb_id"]) if ("igdb_id" in keys and r["igdb_id"] is not None) else None,
        "critic_score": int(r["critic_score"]) if ("critic_score" in keys and r["critic_score"] is not None) else None,
        "franchise": str(r["franchise"] or "") if "franchise" in keys else "",
        "ttb_hastily_hr": round(float(r["ttb_hastily_hr"]), 1) if ("ttb_hastily_hr" in keys and r["ttb_hastily_hr"] is not None) else None,
        "ttb_normally_hr": round(float(r["ttb_normally_hr"]), 1) if ("ttb_normally_hr" in keys and r["ttb_normally_hr"] is not None) else None,
        "ttb_completely_hr": round(float(r["ttb_completely_hr"]), 1) if ("ttb_completely_hr" in keys and r["ttb_completely_hr"] is not None) else None,
        "igdb_enriched_at": str(r["igdb_enriched_at"] or "") if "igdb_enriched_at" in keys else "",
        "mapgenie_url": str(r["mapgenie_url"] or "") if "mapgenie_url" in keys else "",
        "mechanics": _safe_json_list(r["mechanics_json"]) if "mechanics_json" in keys else [],
        "taste_stance": str(r["taste_stance"] or "") if "taste_stance" in keys else "",
        "status": str(r["status"] or "backlog"),
        "priority": int(r["priority"] or 0),
        "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
        "notes": str(r["notes"] or ""),
        "hidden": bool(r["hidden"]),
        "companion_game_id": str(r["companion_game_id"] or ""),
        "enriched_at": str(r["enriched_at"] or ""),
        "created_at": str(r["created_at"] or ""),
        "updated_at": str(r["updated_at"] or ""),
    }


def list_library_games(
    conn: sqlite3.Connection,
    *,
    include_hidden: bool = False,
) -> List[Dict[str, Any]]:
    where = "" if include_hidden else "WHERE hidden = 0"
    rows = conn.execute(
        f"""
        SELECT * FROM sq_library_games
        {where}
        ORDER BY
            CASE status
                WHEN 'playing' THEN 0
                WHEN 'next_up' THEN 1
                WHEN 'endless' THEN 2
                WHEN 'backlog' THEN 3
                WHEN 'completed' THEN 4
                ELSE 5
            END,
            installed DESC,
            playtime_forever_min DESC,
            LOWER(title) ASC
        """
    ).fetchall()
    return [_row_to_library_item(r) for r in rows]


def _collect_facets(items: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    cols: set[str] = set()
    genres: set[str] = set()
    for it in items:
        for c in it.get("collections") or []:
            cols.add(c)
        for g in it.get("genres") or []:
            genres.add(g)
    return sorted(cols, key=str.lower), sorted(genres, key=str.lower)


def sync_steam_library(
    conn: sqlite3.Connection,
    *,
    steam_api_key: Optional[str] = None,
    steam_id: Optional[str] = None,
    extra_steam_paths: Optional[str] = None,
    include_web_api: bool = True,
) -> Dict[str, Any]:
    if steam_api_key is not None or steam_id is not None or extra_steam_paths is not None:
        save_steam_hub_settings(
            conn,
            steam_api_key=steam_api_key,
            steam_id=steam_id,
            extra_steam_paths=extra_steam_paths,
        )

    cfg = get_steam_hub_settings(conn, include_secret=True)
    extra_paths = cfg["extra_steam_paths"]
    local_manifests = scan_local_steam_manifests(extra_paths=extra_paths)
    local_by_appid = {int(m["steam_appid"]): m for m in local_manifests}

    owned_games: List[Dict[str, Any]] = []
    web_synced = False
    resolved_id = cfg["steam_id"]

    if include_web_api:
        key_val = cfg.get("steam_api_key", "")
        raw_sid = cfg.get("steam_id", "")
        if not key_val or not raw_sid:
            raise ValueError("Enter your Steam Web API Key and SteamID64 (or vanity ID) before syncing your full Steam catalog.")
        resolved_id = resolve_steam_id64(key_val, raw_sid)
        if resolved_id != raw_sid:
            _set_setting(conn, "steam_id", resolved_id)
        owned_games = fetch_steam_owned_games(key_val, resolved_id)
        web_synced = True

    now = datetime.now(timezone.utc).isoformat()
    comp_lookup = _companion_lookup_by_norm(conn)

    # First reset all steam installed flags; installed manifests will re-set them to 1 cleanly
    conn.execute("UPDATE sq_library_games SET installed = 0 WHERE platform = 'steam'")

    added = 0
    updated = 0
    installed_cnt = len(local_by_appid)

    # Merge Web API + local manifests
    combined_by_appid: Dict[int, Dict[str, Any]] = {}
    for g in owned_games:
        aid = int(g.get("appid") or 0)
        if aid <= 0:
            continue
        title = str(g.get("name") or f"Steam App {aid}").strip()
        loc = local_by_appid.get(aid)
        combined_by_appid[aid] = {
            "steam_appid": aid,
            "title": title,
            "playtime_forever_min": int(g.get("playtime_forever") or 0),
            "playtime_2weeks_min": int(g.get("playtime_2weeks") or 0),
            "last_played_at": _epoch_to_iso(g.get("rtime_last_played")),
            "installed": 1 if loc else 0,
            "install_path": loc["install_path"] if loc else "",
            "engine": loc["engine"] if loc else "",
            "ue_pak_count": int(loc["ue_pak_count"]) if loc else 0,
            "disk_size_bytes": int(loc.get("disk_size_bytes") or 0) if loc else 0,
        }

    for aid, loc in local_by_appid.items():
        if aid not in combined_by_appid:
            combined_by_appid[aid] = {
                "steam_appid": aid,
                "title": loc["title"],
                "playtime_forever_min": None,
                "playtime_2weeks_min": None,
                "last_played_at": None,
                "installed": 1,
                "install_path": loc["install_path"],
                "engine": loc["engine"],
                "ue_pak_count": int(loc["ue_pak_count"]),
                "disk_size_bytes": int(loc.get("disk_size_bytes") or 0),
            }

    for aid, item in combined_by_appid.items():
        title = item["title"]
        tn = norm_title(title)
        comp_id = _match_companion_id(title, comp_lookup)
        existing = conn.execute(
            "SELECT * FROM sq_library_games WHERE steam_appid = ?",
            (aid,),
        ).fetchone()

        header_url = _steam_header_url(aid)
        cover_url = _steam_cover_url(aid)
        hero_url = _steam_hero_url(aid)

        if existing is None:
            p_2w = int(item["playtime_2weeks_min"] or 0)
            init_status = "playing" if (p_2w > 0 or comp_id) else "backlog"
            conn.execute(
                """
                INSERT INTO sq_library_games (
                    steam_appid, title, title_norm, platform,
                    playtime_forever_min, playtime_2weeks_min, last_played_at,
                    installed, install_path, engine, ue_pak_count, disk_size_bytes,
                    header_image_url, cover_image_url, hero_image_url,
                    status, companion_game_id, created_at, updated_at
                ) VALUES (?, ?, ?, 'steam', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    aid,
                    title,
                    tn,
                    int(item["playtime_forever_min"] or 0),
                    p_2w,
                    str(item["last_played_at"] or ""),
                    int(item["installed"]),
                    str(item["install_path"]),
                    str(item["engine"]),
                    int(item["ue_pak_count"]),
                    int(item.get("disk_size_bytes") or 0),
                    header_url,
                    cover_url,
                    hero_url,
                    init_status,
                    comp_id,
                    now,
                    now,
                ),
            )
            added += 1
        else:
            p_forever = item["playtime_forever_min"] if item["playtime_forever_min"] is not None else int(existing["playtime_forever_min"] or 0)
            p_2w = item["playtime_2weeks_min"] if item["playtime_2weeks_min"] is not None else int(existing["playtime_2weeks_min"] or 0)
            last_p = item["last_played_at"] if item["last_played_at"] is not None else str(existing["last_played_at"] or "")
            new_comp = str(existing["companion_game_id"] or "") or comp_id
            conn.execute(
                """
                UPDATE sq_library_games
                SET title = ?, title_norm = ?,
                    playtime_forever_min = ?, playtime_2weeks_min = ?, last_played_at = ?,
                    installed = ?, install_path = ?, engine = ?, ue_pak_count = ?, disk_size_bytes = ?,
                    header_image_url = CASE WHEN header_image_url = '' THEN ? ELSE header_image_url END,
                    cover_image_url = CASE WHEN cover_image_url = '' THEN ? ELSE cover_image_url END,
                    hero_image_url = CASE WHEN COALESCE(hero_image_url, '') = '' THEN ? ELSE hero_image_url END,
                    companion_game_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    title,
                    tn,
                    p_forever,
                    p_2w,
                    last_p,
                    int(item["installed"]),
                    str(item["install_path"]),
                    str(item["engine"]),
                    int(item["ue_pak_count"]),
                    int(item.get("disk_size_bytes") or 0),
                    header_url,
                    cover_url,
                    hero_url,
                    new_comp,
                    now,
                    int(existing["id"]),
                ),
            )
            updated += 1

    # Also ensure every sq_games companion title has a linked library entry if absent
    for k_norm, gid in comp_lookup.items():
        grow = conn.execute("SELECT name, genre FROM sq_games WHERE id = ?", (gid,)).fetchone()
        if not grow:
            continue
        linked = conn.execute(
            "SELECT id FROM sq_library_games WHERE companion_game_id = ? OR title_norm = ? LIMIT 1",
            (gid, k_norm),
        ).fetchone()
        if linked is not None:
            conn.execute(
                "UPDATE sq_library_games SET companion_game_id = ? WHERE id = ? AND companion_game_id = ''",
                (gid, int(linked["id"])),
            )

    _set_setting(conn, "last_library_sync_at", now)
    conn.commit()
    all_items = list_library_games(conn, include_hidden=False)
    cols, genres = _collect_facets(all_items)
    return {
        "added": added,
        "updated": updated,
        "installed_detected": installed_cnt,
        "total_owned": len(all_items),
        "web_api_synced": web_synced,
        "steam_id": resolved_id,
        "settings": get_steam_hub_settings(conn, include_secret=False),
        "collections": cols,
        "genres": genres,
        "games": all_items,
    }


def enrich_library_metadata(
    conn: sqlite3.Connection,
    *,
    limit: int = 40,
    appids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    cfg = get_steam_hub_settings(conn, include_secret=True)
    api_key = cfg.get("steam_api_key", "")
    safe_limit = max(1, min(120, int(limit)))

    if appids:
        placeholders = ",".join("?" for _ in appids)
        rows = conn.execute(
            f"SELECT id, steam_appid, tags_json FROM sq_library_games WHERE steam_appid IN ({placeholders})",
            [int(a) for a in appids],
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, steam_appid, tags_json FROM sq_library_games
            WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND enriched_at = ''
            ORDER BY
                CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END,
                installed DESC,
                playtime_forever_min DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()

    target_ids = [int(r["steam_appid"]) for r in rows]
    if not target_ids:
        return {"enriched_count": 0, "remaining_unenriched": 0}

    meta_by_id = fetch_steam_store_items_batch(api_key, target_ids)
    now = datetime.now(timezone.utc).isoformat()
    enriched_cnt = 0

    for r in rows:
        aid = int(r["steam_appid"])
        meta = meta_by_id.get(aid)
        if not meta:
            # Stamp checked timestamp so delisted/unavailable appids do not loop forever
            conn.execute(
                "UPDATE sq_library_games SET enriched_at = ?, updated_at = ? WHERE id = ?",
                (now, now, int(r["id"])),
            )
            continue
        existing_tags = _safe_json_list(r["tags_json"])
        merged_tags = _safe_json_list(existing_tags + list(meta.get("tags") or []))
        conn.execute(
            """
            UPDATE sq_library_games
            SET genres_json = ?,
                tags_json = ?,
                release_date = ?,
                review_summary = ?,
                review_pct = ?,
                short_description = ?,
                developers_json = ?,
                game_modes_json = ?,
                steam_deck_compat = ?,
                header_image_url = CASE WHEN ? != '' THEN ? ELSE header_image_url END,
                cover_image_url = CASE WHEN ? != '' THEN ? ELSE cover_image_url END,
                hero_image_url = CASE WHEN ? != '' THEN ? ELSE hero_image_url END,
                enriched_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                json.dumps(meta.get("genres") or []),
                json.dumps(merged_tags[:10]),
                str(meta.get("release_date") or ""),
                str(meta.get("review_summary") or ""),
                meta.get("review_pct"),
                str(meta.get("short_description") or ""),
                json.dumps(meta.get("developers") or []),
                json.dumps(meta.get("game_modes") or []),
                str(meta.get("steam_deck_compat") or ""),
                str(meta.get("header_image_url") or ""),
                str(meta.get("header_image_url") or ""),
                str(meta.get("cover_image_url") or ""),
                str(meta.get("cover_image_url") or ""),
                str(meta.get("hero_image_url") or ""),
                str(meta.get("hero_image_url") or ""),
                now,
                now,
                int(r["id"]),
            ),
        )
        enriched_cnt += 1

    conn.commit()
    rem_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM sq_library_games WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND enriched_at = ''"
    ).fetchone()
    return {
        "enriched_count": enriched_cnt,
        "remaining_unenriched": int(rem_row["cnt"]) if rem_row else 0,
    }


def _row_to_wishlist_item(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "steam_appid": int(r["steam_appid"]),
        "title": str(r["title"]),
        "priority": int(r["priority"] or 0),
        "date_added": str(r["date_added"] or ""),
        "release_date": str(r["release_date"] or ""),
        "is_coming_soon": bool(r["is_coming_soon"]),
        "price_formatted": str(r["price_formatted"] or ""),
        "discount_pct": int(r["discount_pct"] or 0),
        "review_summary": str(r["review_summary"] or ""),
        "review_pct": int(r["review_pct"]) if r["review_pct"] is not None else None,
        "genres": _safe_json_list(r["genres_json"]),
        "tags": _safe_json_list(r["tags_json"]),
        "header_image_url": str(r["header_image_url"] or ""),
        "notes": str(r["notes"] or ""),
        "updated_at": str(r["updated_at"] or ""),
    }


def list_wishlist_items(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM sq_wishlist_items ORDER BY discount_pct DESC, priority DESC, LOWER(title) ASC"
    ).fetchall()
    return [_row_to_wishlist_item(r) for r in rows]


def sync_steam_wishlist(
    conn: sqlite3.Connection,
    *,
    steam_api_key: Optional[str] = None,
    steam_id: Optional[str] = None,
) -> Dict[str, Any]:
    if steam_api_key is not None or steam_id is not None:
        save_steam_hub_settings(conn, steam_api_key=steam_api_key, steam_id=steam_id)
    cfg = get_steam_hub_settings(conn, include_secret=True)
    key_val = cfg.get("steam_api_key", "")
    raw_sid = cfg.get("steam_id", "")
    if not key_val or not raw_sid:
        raise ValueError("Configure your Steam Web API key and SteamID64 to sync your Steam Wishlist.")
    resolved_id = resolve_steam_id64(key_val, raw_sid)
    raw_items = fetch_steam_wishlist_raw(key_val, resolved_id)

    appids = [int(it.get("appid") or 0) for it in raw_items if int(it.get("appid") or 0) > 0]
    meta_by_id = fetch_steam_store_items_batch(key_val, appids) if appids else {}
    now = datetime.now(timezone.utc).isoformat()

    existing_notes = {
        int(r["steam_appid"]): str(r["notes"] or "")
        for r in conn.execute("SELECT steam_appid, notes FROM sq_wishlist_items").fetchall()
    }

    present_ids: set[int] = set()
    for it in raw_items:
        aid = int(it.get("appid") or 0)
        if aid <= 0:
            continue
        present_ids.add(aid)
        meta = meta_by_id.get(aid) or {}
        title = meta.get("name") or f"Steam App {aid}"
        conn.execute(
            """
            INSERT INTO sq_wishlist_items (
                steam_appid, title, title_norm, priority, date_added,
                release_date, is_coming_soon, price_formatted, discount_pct,
                review_summary, review_pct, genres_json, tags_json,
                header_image_url, notes, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(steam_appid) DO UPDATE SET
                title = excluded.title,
                title_norm = excluded.title_norm,
                priority = excluded.priority,
                release_date = excluded.release_date,
                is_coming_soon = excluded.is_coming_soon,
                price_formatted = excluded.price_formatted,
                discount_pct = excluded.discount_pct,
                review_summary = excluded.review_summary,
                review_pct = excluded.review_pct,
                genres_json = excluded.genres_json,
                tags_json = excluded.tags_json,
                header_image_url = excluded.header_image_url,
                updated_at = excluded.updated_at
            """,
            (
                aid,
                title,
                norm_title(title),
                int(it.get("priority") or 0),
                _epoch_to_iso(it.get("date_added")),
                str(meta.get("release_date") or ""),
                1 if meta.get("is_coming_soon") else 0,
                str(meta.get("price_formatted") or ""),
                int(meta.get("discount_pct") or 0),
                str(meta.get("review_summary") or ""),
                meta.get("review_pct"),
                json.dumps(meta.get("genres") or []),
                json.dumps(meta.get("tags") or []),
                str(meta.get("header_image_url") or _steam_header_url(aid)),
                existing_notes.get(aid, ""),
                now,
            ),
        )

    if present_ids:
        placeholders = ",".join("?" for _ in present_ids)
        conn.execute(
            f"DELETE FROM sq_wishlist_items WHERE steam_appid NOT IN ({placeholders})",
            sorted(present_ids),
        )
    else:
        conn.execute("DELETE FROM sq_wishlist_items")

    _set_setting(conn, "last_wishlist_sync_at", now)
    conn.commit()
    items = list_wishlist_items(conn)
    return {
        "synced_count": len(items),
        "items": items,
        "settings": get_steam_hub_settings(conn, include_secret=False),
    }


def add_manual_wishlist_item(
    conn: sqlite3.Connection,
    *,
    title: str,
    steam_appid: Optional[int] = None,
    release_date: str = "",
    is_coming_soon: bool = False,
    price_formatted: str = "",
    discount_pct: int = 0,
    notes: str = "",
    priority: int = 1,
) -> Dict[str, Any]:
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Title is required.")
    aid = int(steam_appid) if steam_appid and int(steam_appid) > 0 else -int(datetime.now(timezone.utc).timestamp() * 1000) % 2_000_000_000
    if aid == 0:
        aid = -1
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sq_wishlist_items (
            steam_appid, title, title_norm, priority, date_added,
            release_date, is_coming_soon, price_formatted, discount_pct,
            header_image_url, notes, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(steam_appid) DO UPDATE SET
            title = excluded.title,
            title_norm = excluded.title_norm,
            priority = excluded.priority,
            release_date = excluded.release_date,
            is_coming_soon = excluded.is_coming_soon,
            price_formatted = excluded.price_formatted,
            discount_pct = excluded.discount_pct,
            notes = excluded.notes,
            updated_at = excluded.updated_at
        """,
        (
            aid,
            clean_title,
            norm_title(clean_title),
            int(priority),
            now,
            release_date.strip(),
            1 if is_coming_soon else 0,
            price_formatted.strip(),
            int(discount_pct),
            _steam_header_url(aid) if aid > 0 else "",
            notes.strip(),
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM sq_wishlist_items WHERE steam_appid = ?", (aid,)).fetchone()
    return _row_to_wishlist_item(row)


def update_wishlist_item(
    conn: sqlite3.Connection,
    steam_appid: int,
    *,
    notes: Optional[str] = None,
    priority: Optional[int] = None,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM sq_wishlist_items WHERE steam_appid = ?", (int(steam_appid),)).fetchone()
    if row is None:
        raise LookupError("Wishlist item not found.")
    now = datetime.now(timezone.utc).isoformat()
    updates = ["updated_at = ?"]
    params: List[Any] = [now]
    if notes is not None:
        updates.append("notes = ?")
        params.append(notes.strip())
    if priority is not None:
        updates.append("priority = ?")
        params.append(int(priority))
    params.append(int(steam_appid))
    conn.execute(f"UPDATE sq_wishlist_items SET {', '.join(updates)} WHERE steam_appid = ?", params)
    conn.commit()
    refreshed = conn.execute("SELECT * FROM sq_wishlist_items WHERE steam_appid = ?", (int(steam_appid),)).fetchone()
    return _row_to_wishlist_item(refreshed)


def delete_wishlist_item(conn: sqlite3.Connection, steam_appid: int) -> None:
    cur = conn.execute("DELETE FROM sq_wishlist_items WHERE steam_appid = ?", (int(steam_appid),))
    conn.commit()
    if cur.rowcount == 0:
        raise LookupError("Wishlist item not found.")


def create_manual_library_game(
    conn: sqlite3.Connection,
    *,
    title: str,
    platform: str = "pc",
    steam_appid: Optional[int] = None,
    status: str = "backlog",
    genres: Optional[List[str]] = None,
    tags: Optional[List[str]] = None,
    collections: Optional[List[str]] = None,
    installed: bool = False,
    notes: str = "",
) -> Dict[str, Any]:
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("Game title is required.")
    st = status.strip().lower() or "backlog"
    if st not in VALID_LIBRARY_STATUSES:
        raise ValueError(f"Invalid status '{st}'.")
    now = datetime.now(timezone.utc).isoformat()
    comp_id = _match_companion_id(clean_title, _companion_lookup_by_norm(conn))
    aid = int(steam_appid) if steam_appid and int(steam_appid) > 0 else None
    cur = conn.execute(
        """
        INSERT INTO sq_library_games (
            steam_appid, title, title_norm, platform,
            installed, header_image_url, cover_image_url,
            genres_json, tags_json, collections_json,
            status, notes, companion_game_id, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            aid,
            clean_title[:160],
            norm_title(clean_title),
            (platform or "pc").strip().lower()[:32],
            1 if installed else 0,
            _steam_header_url(aid),
            _steam_cover_url(aid),
            json.dumps(_safe_json_list(genres or [])),
            json.dumps(_safe_json_list(tags or [])),
            json.dumps(_safe_json_list(collections or [])),
            st,
            notes.strip(),
            comp_id,
            now,
            now,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _row_to_library_item(row)


def update_library_game(
    conn: sqlite3.Connection,
    item_id: int,
    *,
    status: Optional[str] = None,
    priority: Optional[int] = None,
    user_rating: Optional[int] = None,
    tags: Optional[List[str]] = None,
    collections: Optional[List[str]] = None,
    notes: Optional[str] = None,
    hidden: Optional[bool] = None,
    mapgenie_url: Optional[str] = None,
    taste_stance: Optional[str] = None,
) -> Dict[str, Any]:
    from .db import _normalize_embed_url

    row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    if row is None:
        raise LookupError("Library game not found.")
    now = datetime.now(timezone.utc).isoformat()
    updates = ["updated_at = ?"]
    params: List[Any] = [now]
    if status is not None:
        st = status.strip().lower()
        if st not in VALID_LIBRARY_STATUSES:
            raise ValueError(f"Invalid status '{st}'.")
        updates.append("status = ?")
        params.append(st)
    if priority is not None:
        updates.append("priority = ?")
        params.append(int(priority))
    if user_rating is not None:
        rv = max(1, min(5, int(user_rating))) if int(user_rating) > 0 else None
        updates.append("user_rating = ?")
        params.append(rv)
    if tags is not None:
        updates.append("tags_json = ?")
        params.append(json.dumps(_safe_json_list(tags)))
    if collections is not None:
        updates.append("collections_json = ?")
        params.append(json.dumps(_safe_json_list(collections)))
    if notes is not None:
        updates.append("notes = ?")
        params.append(notes.strip())
    if hidden is not None:
        updates.append("hidden = ?")
        params.append(1 if hidden else 0)
    if mapgenie_url is not None:
        clean_mg = _normalize_embed_url(mapgenie_url) if mapgenie_url.strip() else ""
        updates.append("mapgenie_url = ?")
        params.append(clean_mg)
    if taste_stance is not None:
        stance = taste_stance.strip().lower()
        if stance not in ("", "loved", "bounced"):
            raise ValueError("taste_stance must be '', 'loved', or 'bounced'.")
        updates.append("taste_stance = ?")
        params.append(stance)
    params.append(int(item_id))
    conn.execute(f"UPDATE sq_library_games SET {', '.join(updates)} WHERE id = ?", params)
    conn.commit()
    refreshed = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    return _row_to_library_item(refreshed)


def bulk_update_library_games(
    conn: sqlite3.Connection,
    *,
    item_ids: List[int],
    status: Optional[str] = None,
    add_collection: str = "",
    remove_collection: str = "",
    add_tag: str = "",
    hidden: Optional[bool] = None,
) -> int:
    clean_ids = [int(x) for x in item_ids if int(x) > 0]
    if not clean_ids:
        return 0
    if status is not None:
        st = status.strip().lower()
        if st not in VALID_LIBRARY_STATUSES:
            raise ValueError(f"Invalid status '{st}'.")
    else:
        st = None

    now = datetime.now(timezone.utc).isoformat()
    add_c = add_collection.strip()
    rem_c = remove_collection.strip().lower()
    add_t = add_tag.strip()

    updated_cnt = 0
    for gid in clean_ids:
        row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (gid,)).fetchone()
        if row is None:
            continue
        cols = _safe_json_list(row["collections_json"])
        tags = _safe_json_list(row["tags_json"])
        if add_c and add_c.lower() not in {c.lower() for c in cols}:
            cols.append(add_c)
        if rem_c:
            cols = [c for c in cols if c.lower() != rem_c]
        if add_t and add_t.lower() not in {t.lower() for t in tags}:
            tags.append(add_t)

        new_st = st if st is not None else str(row["status"])
        new_hid = (1 if hidden else 0) if hidden is not None else int(row["hidden"] or 0)
        conn.execute(
            """
            UPDATE sq_library_games
            SET status = ?, collections_json = ?, tags_json = ?, hidden = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_st, json.dumps(cols), json.dumps(tags), new_hid, now, gid),
        )
        updated_cnt += 1
    conn.commit()
    return updated_cnt


def delete_library_game(conn: sqlite3.Connection, item_id: int) -> None:
    cur = conn.execute("DELETE FROM sq_library_games WHERE id = ?", (int(item_id),))
    conn.commit()
    if cur.rowcount == 0:
        raise LookupError("Library game not found.")


def promote_library_game_to_companion(
    core_conn: sqlite3.Connection,
    sq_conn: sqlite3.Connection,
    item_id: int,
    *,
    mode: str = "manual",
    focus_notes: str = "",
    guide_url: str = "",
    local_only: bool = False,
) -> Dict[str, Any]:
    from .ai_builder import generate_game_companion_pack
    from .db import create_game, get_workspace
    from .mapgenie_catalog import match_mapgenie_for_title

    row = sq_conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    if row is None:
        raise LookupError("Library game not found.")

    item = _row_to_library_item(row)
    existing_comp = item["companion_game_id"]
    if existing_comp:
        exists_row = sq_conn.execute("SELECT id FROM sq_games WHERE id = ?", (existing_comp,)).fetchone()
        if exists_row is not None:
            ws = get_workspace(sq_conn, existing_comp)
            return {"game_id": existing_comp, "library_item": item, "workspace": ws}

    genres = item.get("genres") or []
    genre_label = ", ".join(genres[:2]) if genres else (f"PC / {item.get('engine')}" if item.get("engine") else "PC Game")
    mg_url = str(item.get("mapgenie_url") or "").strip()
    if not mg_url:
        mg_match = match_mapgenie_for_title(item["title"])
        if mg_match:
            mg_url = mg_match["embed_url"]

    if mode == "ai":
        res = generate_game_companion_pack(
            core_conn,
            sq_conn,
            game_name=item["title"],
            genre=genre_label,
            focus_notes=focus_notes,
            guide_url=guide_url,
            local_only=local_only,
        )
        new_game_id = str(res["game_id"])
        if mg_url:
            sq_conn.execute(
                "UPDATE sq_games SET map_embed_url = ? WHERE id = ? AND map_embed_url = ''",
                (mg_url, new_game_id),
            )
            sq_conn.commit()
        ws = get_workspace(sq_conn, new_game_id)
    else:
        created_game = create_game(
            sq_conn,
            name=item["title"],
            world_name="Overworld",
            genre=genre_label,
            map_mode="embed_url" if mg_url else "grid",
            map_image_url="" if mg_url else (item.get("header_image_url") or ""),
            map_embed_url=mg_url,
        )
        new_game_id = str(created_game.id)
        ws = get_workspace(sq_conn, new_game_id)

    now = datetime.now(timezone.utc).isoformat()
    if mg_url and not item.get("mapgenie_url"):
        sq_conn.execute(
            "UPDATE sq_library_games SET companion_game_id = ?, mapgenie_url = ?, updated_at = ? WHERE id = ?",
            (new_game_id, mg_url, now, int(item_id)),
        )
    else:
        sq_conn.execute(
            "UPDATE sq_library_games SET companion_game_id = ?, updated_at = ? WHERE id = ?",
            (new_game_id, now, int(item_id)),
        )
    sq_conn.commit()
    refreshed = sq_conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    return {
        "game_id": new_game_id,
        "library_item": _row_to_library_item(refreshed),
        "workspace": ws,
    }


def get_library_overview(conn: sqlite3.Connection) -> Dict[str, Any]:
    from .db import list_games

    items = list_library_games(conn, include_hidden=False)
    companion_games = list_games(conn)
    wishlist = list_wishlist_items(conn)
    cols, genres = _collect_facets(items)

    total_min = sum(int(it["playtime_forever_min"] or 0) for it in items)
    now_playing = [
        it
        for it in items
        if it["status"] in ("playing", "next_up") or it["playtime_2weeks_min"] > 0 or bool(it["companion_game_id"])
    ][:10]

    lib_by_comp: Dict[str, Dict[str, Any]] = {}
    lib_by_norm: Dict[str, Dict[str, Any]] = {}
    for it in items:
        cid = str(it.get("companion_game_id") or "").strip()
        if cid and cid not in lib_by_comp:
            lib_by_comp[cid] = it
        tn = norm_title(str(it.get("title") or ""))
        if tn and tn not in lib_by_norm:
            lib_by_norm[tn] = it

    companion_cards: List[Dict[str, Any]] = []
    for g in companion_games:
        gd = g.model_dump()
        matched_lib = lib_by_comp.get(g.id) or lib_by_norm.get(norm_title(g.name))
        if matched_lib:
            gd["header_image_url"] = matched_lib.get("header_image_url") or gd.get("map_image_url") or ""
            gd["cover_image_url"] = matched_lib.get("cover_image_url") or ""
            gd["hero_image_url"] = matched_lib.get("hero_image_url") or ""
        else:
            gd["header_image_url"] = gd.get("map_image_url") or ""
            gd["cover_image_url"] = ""
            gd["hero_image_url"] = ""
        companion_cards.append(gd)

    return {
        "owned_count": len(items),
        "installed_count": sum(1 for it in items if it["installed"]),
        "playing_count": sum(1 for it in items if it["status"] == "playing"),
        "next_up_count": sum(1 for it in items if it["status"] == "next_up"),
        "unplayed_count": sum(1 for it in items if it["playtime_forever_min"] == 0 and it["status"] in ("backlog", "next_up")),
        "completed_count": sum(1 for it in items if it["status"] == "completed"),
        "shelved_count": sum(1 for it in items if it["status"] == "shelved"),
        "companion_count": len(companion_games),
        "total_hours": round(total_min / 60.0, 1),
        "wishlist_count": len(wishlist),
        "wishlist_on_sale_count": sum(1 for w in wishlist if int(w.get("discount_pct") or 0) > 0),
        "now_playing": now_playing,
        "companion_games": companion_cards,
        "collections": cols,
        "genres": genres,
        "franchises": sorted({str(it.get("franchise") or "").strip() for it in items if str(it.get("franchise") or "").strip()}, key=str.lower),
        "settings": get_steam_hub_settings(conn, include_secret=False),
    }


def _call_sidequest_llm_json(
    core_conn: sqlite3.Connection,
    prompt: str,
    *,
    local_only: bool = False,
    temperature: float = 0.25,
    timeout: int = 90,
) -> Tuple[Dict[str, Any], str]:
    core_cfg = get_core_settings(core_conn)
    local_enabled = bool(core_cfg.get("local_llm_enabled", False))
    local_mode = str(core_cfg.get("local_llm_routing") or "hybrid").strip().lower()
    api_key = ""
    if not local_only:
        try:
            api_key = require_gemini_key(core_conn, app_id="sidequest")
        except ValueError:
            api_key = ""

    if local_only or (local_enabled and (local_mode == "local_only" or not api_key)):
        parsed, model_used = call_local_loaded_json(core_conn, prompt, temperature=temperature, timeout=timeout)
        return parsed, model_used
    if api_key:
        parsed = call_gemini_json(api_key, prompt, temperature=temperature, timeout=timeout, model=DEFAULT_GEMINI_MODEL)
        return parsed, get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    raise ValueError("Configure a Gemini API key or Local LLM in System Settings to run Sidequest AI advisors.")


def recommend_play_tonight(
    core_conn: sqlite3.Connection,
    sq_conn: sqlite3.Connection,
    *,
    mood: str = "",
    installed_only: bool = False,
    unplayed_only: bool = False,
    include_curated_lists: bool = True,
    local_only: bool = False,
) -> Dict[str, Any]:
    items = list_library_games(sq_conn, include_hidden=False)
    candidates = [it for it in items if it["status"] != "shelved"]
    if installed_only:
        candidates = [it for it in candidates if it["installed"]]
    if unplayed_only:
        candidates = [it for it in candidates if it["playtime_forever_min"] < 60]

    # Prioritize actively tracked + installed + next_up + backlog sample so prompt stays compact
    candidates.sort(
        key=lambda it: (
            0 if it["status"] == "playing" else 1 if it["status"] == "next_up" else 2 if it["installed"] else 3,
            -int(it["playtime_2weeks_min"] or 0),
            -int(it["review_pct"] or 0),
        )
    )
    sample = candidates[:45]
    if not sample:
        # Fall back to companion games if library hasn't been synced yet
        from .db import list_games

        sample = [
            {
                "id": 0,
                "steam_appid": None,
                "title": g.name,
                "status": "playing",
                "installed": True,
                "playtime_hours": 0.0,
                "genres": [g.genre],
                "tags": ["Companion Atlas"],
                "collections": [],
                "review_summary": "",
                "companion_game_id": g.id,
            }
            for g in list_games(sq_conn)
        ]

    curated_ctx = build_curated_advice_context(core_conn, "sidequest") if include_curated_lists else ""
    compact_rows = [
        {
            "library_id": it["id"],
            "steam_appid": it["steam_appid"],
            "title": it["title"],
            "status": it["status"],
            "installed": it["installed"],
            "playtime_hours": it["playtime_hours"],
            "ttb_normally_hr": it.get("ttb_normally_hr"),
            "critic_score": it.get("critic_score"),
            "franchise": it.get("franchise", ""),
            "achievements_pct": it.get("achievements_pct"),
            "genres": it.get("genres", [])[:3],
            "collections": it.get("collections", [])[:3],
            "review_summary": it.get("review_summary", ""),
            "has_atlas": bool(it.get("companion_game_id")),
        }
        for it in sample
    ]

    prompt = (
        "You are Sidequest's Gaming Concierge helping the player pick 3-4 great games to play tonight from their owned library.\n"
        + (f"Player mood / session request: {mood.strip()}\n" if mood.strip() else "Player mood: open to top fit.\n")
        + (f"Filters active: installed_only={installed_only}, unplayed_only={unplayed_only}\n")
        + (f"\n{curated_ctx}\n" if curated_ctx else "\n")
        + f"\nOwned Library Candidates:\n{json.dumps(compact_rows, ensure_ascii=False)}\n\n"
        "Return strict JSON with keys:\n"
        '- "mood_summary": concise 1-sentence read on tonight\'s vibe\n'
        '- "picks": array of 3-4 objects: {"library_id": int, "title": string, "reason": string (concise 1-2 sentences referencing status/playtime/canon fit), "session_fit": string (e.g. "Quick 45m run" or "Deep 3h session")}\n'
    )

    parsed, model_used = _call_sidequest_llm_json(core_conn, prompt, local_only=local_only, temperature=0.35, timeout=90)
    by_id = {int(it["id"]): it for it in sample}
    by_norm = {norm_title(it["title"]): it for it in sample}

    picks_out: List[Dict[str, Any]] = []
    for raw_p in (parsed.get("picks") or [])[:5]:
        if not isinstance(raw_p, dict):
            continue
        lid = raw_p.get("library_id")
        matched = by_id.get(int(lid)) if isinstance(lid, (int, float)) else None
        if matched is None:
            matched = by_norm.get(norm_title(str(raw_p.get("title") or "")))
        picks_out.append(
            {
                "library_id": matched["id"] if matched else 0,
                "steam_appid": matched.get("steam_appid") if matched else None,
                "title": matched["title"] if matched else str(raw_p.get("title") or ""),
                "installed": bool(matched.get("installed")) if matched else False,
                "playtime_hours": float(matched.get("playtime_hours") or 0.0) if matched else 0.0,
                "status": str(matched.get("status") or "backlog") if matched else "backlog",
                "companion_game_id": str(matched.get("companion_game_id") or "") if matched else "",
                "header_image_url": str(matched.get("header_image_url") or "") if matched else "",
                "reason": str(raw_p.get("reason") or "").strip(),
                "session_fit": str(raw_p.get("session_fit") or "").strip(),
            }
        )

    return {
        "mood_summary": str(parsed.get("mood_summary") or "Top picks tailored from your library.").strip(),
        "model_used": model_used,
        "picks": picks_out,
    }


def suggest_backlog_organization(
    core_conn: sqlite3.Connection,
    sq_conn: sqlite3.Connection,
    *,
    scope: str = "unorganized",
    limit: int = 60,
    local_only: bool = False,
) -> Dict[str, Any]:
    items = list_library_games(sq_conn, include_hidden=False)
    if scope == "unorganized":
        candidates = [it for it in items if not it.get("collections") and it["status"] in ("backlog", "next_up", "playing")]
    elif scope == "unplayed":
        candidates = [it for it in items if it["playtime_forever_min"] == 0]
    else:
        candidates = [it for it in items if it["status"] != "shelved"]

    candidates = candidates[: max(5, min(90, int(limit)))]
    if not candidates:
        return {
            "summary": "Your library shelves look well organized already (no unorganized backlog items found).",
            "model_used": "none",
            "shelves": [],
            "status_suggestions": [],
        }

    compact = [
        {
            "id": it["id"],
            "title": it["title"],
            "hours": it["playtime_hours"],
            "ttb_normally_hr": it.get("ttb_normally_hr"),
            "critic_score": it.get("critic_score"),
            "franchise": it.get("franchise", ""),
            "achievements_pct": it.get("achievements_pct"),
            "disk_size_gb": it.get("disk_size_gb", 0.0),
            "status": it["status"],
            "installed": it["installed"],
            "genres": it.get("genres", [])[:3],
            "review_pct": it.get("review_pct"),
        }
        for it in candidates
    ]

    prompt = (
        "Organize this PC gamer's Steam backlog into clean, practical shelves/collections and optional triage status updates.\n"
        f"Games ({len(compact)}):\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        "Return strict JSON:\n"
        '- "summary": concise 1-2 sentence overview of the library organization plan\n'
        '- "shelves": array of 3-6 collection groups, each {"name": string (short shelf name like "Story RPGs", "Short Weekend Picks", "Co-op & Strategy", "Cozy & Indie"), "description": string, "game_ids": [int, ...]}\n'
        '- "status_suggestions": optional array of up to 8 standout picks to promote to "next_up" or archive to "shelved": '
        '{"library_id": int, "title": string, "suggested_status": "next_up"|"shelved"|"endless", "reason": string}\n'
    )

    parsed, model_used = _call_sidequest_llm_json(core_conn, prompt, local_only=local_only, temperature=0.2, timeout=90)
    by_id = {int(it["id"]): it for it in candidates}

    shelves_out: List[Dict[str, Any]] = []
    for raw_s in (parsed.get("shelves") or [])[:8]:
        if not isinstance(raw_s, dict):
            continue
        name = str(raw_s.get("name") or "").strip()[:48]
        if not name:
            continue
        valid_ids = [int(gid) for gid in (raw_s.get("game_ids") or []) if int(gid) in by_id]
        if not valid_ids:
            continue
        shelves_out.append(
            {
                "name": name,
                "description": str(raw_s.get("description") or "").strip()[:180],
                "game_ids": valid_ids,
                "titles": [by_id[gid]["title"] for gid in valid_ids],
            }
        )

    status_out: List[Dict[str, Any]] = []
    for raw_st in (parsed.get("status_suggestions") or [])[:10]:
        if not isinstance(raw_st, dict):
            continue
        try:
            lid = int(raw_st.get("library_id") or 0)
        except (TypeError, ValueError):
            continue
        if lid not in by_id:
            continue
        sug = str(raw_st.get("suggested_status") or "").strip().lower()
        if sug not in VALID_LIBRARY_STATUSES:
            continue
        status_out.append(
            {
                "library_id": lid,
                "title": by_id[lid]["title"],
                "suggested_status": sug,
                "reason": str(raw_st.get("reason") or "").strip()[:160],
            }
        )

    return {
        "summary": str(parsed.get("summary") or "Organized your games into curated shelves.").strip(),
        "model_used": model_used,
        "shelves": shelves_out,
        "status_suggestions": status_out,
    }


# ---------------------------------------------------------------------------
# Wave 1: Live Steam Intel (News, Players, Achievements) & PCGamingWiki Cargo
# ---------------------------------------------------------------------------


def _get_cached_intel(
    conn: sqlite3.Connection,
    steam_appid: int,
    kind: str,
    ttl_seconds: int,
) -> Optional[Any]:
    row = conn.execute(
        "SELECT payload_json, fetched_at FROM sq_game_intel_cache WHERE steam_appid = ? AND kind = ?",
        (int(steam_appid), kind),
    ).fetchone()
    if row is None:
        return None
    try:
        fetched = datetime.fromisoformat(str(row["fetched_at"]))
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - fetched).total_seconds()
        if age > ttl_seconds:
            return None
        return json.loads(str(row["payload_json"] or "{}"))
    except Exception:
        return None


def _set_cached_intel(
    conn: sqlite3.Connection,
    steam_appid: int,
    kind: str,
    payload: Any,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sq_game_intel_cache (steam_appid, kind, payload_json, fetched_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(steam_appid, kind) DO UPDATE SET
            payload_json = excluded.payload_json,
            fetched_at = excluded.fetched_at
        """,
        (int(steam_appid), kind, json.dumps(payload, ensure_ascii=False), now),
    )


def fetch_steam_news(appid: int, count: int = 5) -> List[Dict[str, Any]]:
    resp = requests.get(
        "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/",
        params={"appid": int(appid), "count": max(1, min(15, int(count))), "maxlength": 450},
        timeout=(5.0, 12.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code >= 400:
        return []
    raw_items = ((resp.json().get("appnews") or {}).get("newsitems")) or []
    out: List[Dict[str, Any]] = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue
        out.append(
            {
                "gid": str(it.get("gid") or ""),
                "title": str(it.get("title") or "").strip(),
                "url": str(it.get("url") or "").strip(),
                "feedlabel": str(it.get("feedlabel") or "Steam News").strip(),
                "date_iso": _epoch_to_iso(it.get("date")),
                "excerpt": _clean_excerpt(str(it.get("contents") or ""), 220),
            }
        )
    return out


def fetch_steam_current_players(appid: int) -> Optional[int]:
    resp = requests.get(
        "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/",
        params={"appid": int(appid)},
        timeout=(5.0, 10.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code >= 400:
        return None
    payload = resp.json().get("response") or {}
    if int(payload.get("result") or 0) != 1 or payload.get("player_count") is None:
        return None
    return int(payload["player_count"])


def fetch_steam_player_achievements(
    api_key: str,
    steam_id64: str,
    appid: int,
) -> Optional[Dict[str, Any]]:
    if not api_key.strip() or not steam_id64.strip():
        return None
    resp = requests.get(
        "https://api.steampowered.com/ISteamUserStats/GetPlayerAchievements/v1/",
        params={
            "key": api_key.strip(),
            "steamid": steam_id64.strip(),
            "appid": int(appid),
            "l": "english",
        },
        timeout=(5.0, 12.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code >= 400:
        return None
    stats = resp.json().get("playerstats") or {}
    if not stats.get("success"):
        return None
    achs = stats.get("achievements") or []
    if not isinstance(achs, list) or not achs:
        return {"unlocked": 0, "total": 0, "pct": 0.0, "rarest_unlocked": []}

    global_pcts: Dict[str, float] = {}
    try:
        g_resp = requests.get(
            "https://api.steampowered.com/ISteamUserStats/GetGlobalAchievementPercentagesForApp/v2/",
            params={"gameid": int(appid)},
            timeout=(5.0, 10.0),
        )
        g_resp.encoding = "utf-8"
        if g_resp.status_code == 200:
            for ga in ((g_resp.json().get("achievementpercentages") or {}).get("achievements")) or []:
                nm = str(ga.get("name") or "").strip()
                if nm and ga.get("percent") is not None:
                    global_pcts[nm] = round(float(ga["percent"]), 1)
    except Exception:
        pass

    unlocked_list: List[Dict[str, Any]] = []
    for a in achs:
        if int(a.get("achieved") or 0) == 1:
            api_nm = str(a.get("apiname") or "").strip()
            unlocked_list.append(
                {
                    "apiname": api_nm,
                    "name": str(a.get("name") or api_nm).strip(),
                    "description": str(a.get("description") or "").strip()[:140],
                    "unlock_time": _epoch_to_iso(a.get("unlocktime")),
                    "global_pct": global_pcts.get(api_nm),
                }
            )

    total = len(achs)
    unlocked_cnt = len(unlocked_list)
    pct = round((unlocked_cnt / total) * 100.0, 1) if total > 0 else 0.0
    unlocked_list.sort(
        key=lambda x: (x["global_pct"] if x["global_pct"] is not None else 999.0, -(len(x["unlock_time"]))),
    )
    return {
        "unlocked": unlocked_cnt,
        "total": total,
        "pct": pct,
        "rarest_unlocked": unlocked_list[:4],
    }


def fetch_pcgamingwiki_info(appid: int) -> Dict[str, Any]:
    fallback_url = f"https://www.pcgamingwiki.com/api/appid.php?appid={int(appid)}"
    try:
        resp = requests.get(
            "https://www.pcgamingwiki.com/w/api.php",
            params={
                "action": "cargoquery",
                "format": "json",
                "tables": "Infobox_game",
                "fields": "_pageName,Engines,Developers,Released",
                "where": f"Steam_AppID HOLDS '{int(appid)}'",
                "limit": 1,
            },
            headers={"User-Agent": "CredenzaSidequest/1.8"},
            timeout=(5.0, 12.0),
        )
        resp.encoding = "utf-8"
        if resp.status_code >= 400:
            return {"wiki_url": fallback_url}
        rows = resp.json().get("cargoquery") or []
        if not rows:
            return {"wiki_url": fallback_url}
        title_blk = (rows[0] or {}).get("title") or {}
        page_name = str(title_blk.get("_pageName") or title_blk.get("pageName") or "").strip()
        engines_raw = str(title_blk.get("Engines") or "").strip()
        devs_raw = str(title_blk.get("Developers") or "").strip()
        wiki_url = (
            f"https://www.pcgamingwiki.com/wiki/{quote(page_name.replace(' ', '_'))}"
            if page_name
            else fallback_url
        )
        return {
            "page_name": page_name,
            "wiki_url": wiki_url,
            "engines": [e.strip() for e in engines_raw.split(",") if e.strip()][:3],
            "developers": [d.strip() for d in devs_raw.split(",") if d.strip()][:3],
        }
    except Exception:
        return {"wiki_url": fallback_url}


def _external_links_for_game(title: str, steam_appid: Optional[int], pcgw_url: str = "") -> Dict[str, str]:
    q_title = quote(title or "")
    links: Dict[str, str] = {
        "hltb_search_url": f"https://howlongtobeat.com/?q={q_title}",
    }
    if steam_appid and int(steam_appid) > 0:
        aid = int(steam_appid)
        links["steam_store_url"] = f"https://store.steampowered.com/app/{aid}/"
        links["steamdb_url"] = f"https://steamdb.info/app/{aid}/"
        links["pcgw_url"] = pcgw_url or f"https://www.pcgamingwiki.com/api/appid.php?appid={aid}"
    return links


def fetch_steam_screenshots(api_key: str, appid: int, limit: int = 8) -> List[str]:
    if not appid or int(appid) <= 0:
        return []
    payload = {
        "ids": [{"appid": int(appid)}],
        "context": {"language": "english", "country_code": "US", "steam_realm": 1},
        "data_request": {"include_screenshots": True},
    }
    params: Dict[str, str] = {"input_json": json.dumps(payload, separators=(",", ":"))}
    if api_key.strip():
        params["key"] = api_key.strip()
    try:
        resp = requests.get(
            "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/",
            params=params,
            timeout=(6.0, 15.0),
        )
        resp.encoding = "utf-8"
        if resp.status_code >= 400:
            return []
        store_items = (resp.json().get("response") or {}).get("store_items") or []
        if not store_items or not isinstance(store_items[0], dict):
            return []
        shots_blk = store_items[0].get("screenshots") or {}
        raw_shots = shots_blk.get("all_ages_screenshots") or shots_blk.get("mature_content_screenshots") or []
        urls: List[str] = []
        for s in raw_shots[: max(1, min(12, int(limit)))]:
            if isinstance(s, dict):
                fn = str(s.get("filename") or "").strip()
                if fn:
                    urls.append(_format_store_asset_rel(fn))
        return urls
    except Exception:
        return []


def get_game_intel(
    conn: sqlite3.Connection,
    item_id: int,
    *,
    force: bool = False,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    if row is None:
        raise LookupError("Library game not found.")
    item = _row_to_library_item(row)
    aid = item["steam_appid"]
    if not aid or aid <= 0:
        return {
            "library_item": item,
            "current_players": None,
            "news": [],
            "achievements": None,
            "pcgw": None,
            "screenshots": [],
            "links": _external_links_for_game(item["title"], None),
        }

    cfg = get_steam_hub_settings(conn, include_secret=True)
    api_key = cfg.get("steam_api_key", "")
    steam_id = cfg.get("steam_id", "")

    players = None if force else _get_cached_intel(conn, aid, "players", 3600)
    if players is None:
        val = fetch_steam_current_players(aid)
        if val is not None:
            players = {"count": val}
            _set_cached_intel(conn, aid, "players", players)

    news = None if force else _get_cached_intel(conn, aid, "news", 6 * 3600)
    if news is None:
        news = fetch_steam_news(aid, count=5)
        _set_cached_intel(conn, aid, "news", news)

    ach = None if force else _get_cached_intel(conn, aid, "achievements", 12 * 3600)
    if ach is None and api_key and steam_id:
        ach = fetch_steam_player_achievements(api_key, steam_id, aid)
        if ach is not None:
            _set_cached_intel(conn, aid, "achievements", ach)
            if int(ach.get("total") or 0) > 0:
                conn.execute(
                    """
                    UPDATE sq_library_games
                    SET achievements_unlocked = ?, achievements_total = ?, achievements_pct = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (ach["unlocked"], ach["total"], ach["pct"], datetime.now(timezone.utc).isoformat(), int(item_id)),
                )
            else:
                conn.execute(
                    "UPDATE sq_library_games SET achievements_total = 0, achievements_unlocked = NULL, achievements_pct = NULL, updated_at = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), int(item_id)),
                )

    pcgw = None if force else _get_cached_intel(conn, aid, "pcgw", 7 * 86400)
    if pcgw is None:
        pcgw = fetch_pcgamingwiki_info(aid)
        _set_cached_intel(conn, aid, "pcgw", pcgw)

    screenshots = None if force else _get_cached_intel(conn, aid, "screenshots", 7 * 86400)
    if screenshots is None:
        screenshots = fetch_steam_screenshots(api_key, aid, limit=8)
        _set_cached_intel(conn, aid, "screenshots", screenshots)

    conn.commit()
    refreshed_row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    return {
        "library_item": _row_to_library_item(refreshed_row),
        "current_players": players.get("count") if isinstance(players, dict) else None,
        "news": news if isinstance(news, list) else [],
        "achievements": ach if isinstance(ach, dict) else None,
        "pcgw": pcgw if isinstance(pcgw, dict) else None,
        "screenshots": screenshots if isinstance(screenshots, list) else [],
        "links": _external_links_for_game(
            item["title"],
            aid,
            pcgw.get("wiki_url", "") if isinstance(pcgw, dict) else "",
        ),
    }


def sync_library_achievements_batch(
    conn: sqlite3.Connection,
    *,
    limit: int = 20,
) -> Dict[str, Any]:
    cfg = get_steam_hub_settings(conn, include_secret=True)
    api_key = cfg.get("steam_api_key", "")
    steam_id = cfg.get("steam_id", "")
    if not api_key or not steam_id:
        raise ValueError("Configure Steam Web API Key and SteamID64 first to sync player achievements.")

    safe_limit = max(1, min(50, int(limit)))
    rows = conn.execute(
        """
        SELECT id, steam_appid FROM sq_library_games
        WHERE steam_appid IS NOT NULL
          AND steam_appid > 0
          AND playtime_forever_min > 0
          AND achievements_total IS NULL
        ORDER BY
            CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END,
            playtime_forever_min DESC
        LIMIT ?
        """,
        (safe_limit,),
    ).fetchall()

    synced = 0
    now = datetime.now(timezone.utc).isoformat()
    for idx, r in enumerate(rows):
        aid = int(r["steam_appid"])
        ach = fetch_steam_player_achievements(api_key, steam_id, aid)
        if ach is not None and int(ach.get("total") or 0) > 0:
            _set_cached_intel(conn, aid, "achievements", ach)
            conn.execute(
                """
                UPDATE sq_library_games
                SET achievements_unlocked = ?, achievements_total = ?, achievements_pct = ?, updated_at = ?
                WHERE id = ?
                """,
                (ach["unlocked"], ach["total"], ach["pct"], now, int(r["id"])),
            )
            synced += 1
        else:
            # Stamp checked (0 achievements / private stats) so we do not re-poll in loops
            conn.execute(
                "UPDATE sq_library_games SET achievements_total = 0, achievements_unlocked = NULL, achievements_pct = NULL, updated_at = ? WHERE id = ?",
                (now, int(r["id"])),
            )
        if idx < len(rows) - 1:
            _rate_pause(0.15)

    conn.commit()
    rem_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM sq_library_games
        WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND playtime_forever_min > 0 AND achievements_total IS NULL
        """
    ).fetchone()
    return {
        "synced_count": synced,
        "checked_count": len(rows),
        "remaining_unchecked": int(rem_row["cnt"]) if rem_row else 0,
    }


def get_hub_recent_news(
    conn: sqlite3.Connection,
    *,
    limit_games: int = 6,
    force: bool = False,
) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, steam_appid, title, header_image_url, companion_game_id
        FROM sq_library_games
        WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND hidden = 0
        ORDER BY
            CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END,
            installed DESC,
            playtime_2weeks_min DESC,
            playtime_forever_min DESC
        LIMIT ?
        """,
        (max(1, min(12, int(limit_games))),),
    ).fetchall()

    feed: List[Dict[str, Any]] = []
    for r in rows:
        aid = int(r["steam_appid"])
        cached = None if force else _get_cached_intel(conn, aid, "news", 6 * 3600)
        if cached is None:
            cached = fetch_steam_news(aid, count=2)
            _set_cached_intel(conn, aid, "news", cached)
        for post in (cached or [])[:2]:
            feed.append(
                {
                    "library_id": int(r["id"]),
                    "steam_appid": aid,
                    "game_title": str(r["title"]),
                    "header_image_url": str(r["header_image_url"] or "") or _steam_header_url(aid),
                    "companion_game_id": str(r["companion_game_id"] or ""),
                    **post,
                }
            )
    conn.commit()
    feed.sort(key=lambda x: str(x.get("date_iso") or ""), reverse=True)
    return feed[:12]


# ---------------------------------------------------------------------------
# Wave 2: IGDB via Twitch OAuth2 (Time-to-Beat, Critic Scores, Franchises)
# ---------------------------------------------------------------------------


def get_igdb_access_token(
    conn: sqlite3.Connection,
    *,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    force_refresh: bool = False,
) -> Tuple[str, str]:
    if client_id is not None or client_secret is not None:
        save_steam_hub_settings(conn, igdb_client_id=client_id, igdb_client_secret=client_secret)

    cfg = get_steam_hub_settings(conn, include_secret=True)
    cid = cfg.get("igdb_client_id", "")
    csec = cfg.get("igdb_client_secret", "")
    if not cid or not csec:
        raise ValueError("Enter your Twitch Client ID & Client Secret to sync IGDB metadata.")

    cached_tok = cfg.get("igdb_access_token", "")
    exp_iso = cfg.get("igdb_token_expires_at", "")
    if not force_refresh and cached_tok and exp_iso:
        try:
            exp_dt = datetime.fromisoformat(exp_iso)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if (exp_dt - datetime.now(timezone.utc)).total_seconds() > 3600:
                return cid, cached_tok
        except Exception:
            pass

    resp = requests.post(
        "https://id.twitch.tv/oauth2/token",
        data={
            "client_id": cid,
            "client_secret": csec,
            "grant_type": "client_credentials",
        },
        timeout=(6.0, 15.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code in (400, 401, 403):
        raise ValueError("Twitch rejected the Client ID / Client Secret for IGDB OAuth.")
    if resp.status_code >= 400:
        raise ValueError(f"Twitch OAuth token request failed (HTTP {resp.status_code}).")
    tok_data = resp.json() or {}
    access_token = str(tok_data.get("access_token") or "").strip()
    expires_in = int(tok_data.get("expires_in") or 3600)
    if not access_token:
        raise ValueError("Twitch OAuth response did not contain an access_token.")

    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
    _set_setting(conn, "igdb_access_token", access_token)
    _set_setting(conn, "igdb_token_expires_at", expires_at)
    conn.commit()
    return cid, access_token


def _igdb_post(client_id: str, access_token: str, endpoint: str, apicalypse: str) -> List[Dict[str, Any]]:
    resp = requests.post(
        f"https://api.igdb.com/v4/{endpoint}",
        headers={
            "Client-ID": client_id,
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        },
        data=apicalypse.encode("utf-8"),
        timeout=(6.0, 20.0),
    )
    resp.encoding = "utf-8"
    if resp.status_code in (401, 403):
        raise ValueError("IGDB rejected Twitch bearer token (HTTP 401/403).")
    if resp.status_code == 429:
        _rate_pause(1.0)
        return []
    if resp.status_code >= 400:
        return []
    data = resp.json()
    return data if isinstance(data, list) else []


def fetch_igdb_metadata_batch(
    client_id: str,
    access_token: str,
    appids: List[int],
) -> Dict[int, Dict[str, Any]]:
    clean_ids = sorted({int(x) for x in appids if int(x) > 0})
    out: Dict[int, Dict[str, Any]] = {}
    if not clean_ids:
        return out

    for idx in range(0, len(clean_ids), 40):
        chunk = clean_ids[idx : idx + 40]
        uid_clause = ",".join(f'"{aid}"' for aid in chunk)
        ext_rows = _igdb_post(
            client_id,
            access_token,
            "external_games",
            f"fields uid, game, external_game_source, category; where (external_game_source = 1 | category = 1) & uid = ({uid_clause}); limit 100;",
        )
        _rate_pause(0.28)
        appid_by_igdb: Dict[int, int] = {}
        for er in ext_rows:
            try:
                aid = int(str(er.get("uid") or "").strip())
                gid = int(er.get("game") or 0)
            except (TypeError, ValueError):
                continue
            if aid in chunk and gid > 0:
                appid_by_igdb[gid] = aid

        if not appid_by_igdb:
            continue

        gid_clause = ",".join(str(gid) for gid in sorted(appid_by_igdb.keys()))
        games_rows = _igdb_post(
            client_id,
            access_token,
            "games",
            f"fields id, name, summary, aggregated_rating, total_rating, franchises.name, collections.name, genres.name, game_modes.name; where id = ({gid_clause}); limit 100;",
        )
        _rate_pause(0.28)
        ttb_rows = _igdb_post(
            client_id,
            access_token,
            "game_time_to_beats",
            f"fields game, hastily, normally, completely, count; where game = ({gid_clause}); limit 100;",
        )
        if idx + 40 < len(clean_ids):
            _rate_pause(0.28)

        ttb_by_gid: Dict[int, Dict[str, Any]] = {}
        for tr in ttb_rows:
            try:
                gid = int(tr.get("game") or 0)
            except (TypeError, ValueError):
                continue
            if gid > 0:
                ttb_by_gid[gid] = tr

        for gr in games_rows:
            try:
                gid = int(gr.get("id") or 0)
            except (TypeError, ValueError):
                continue
            aid = appid_by_igdb.get(gid)
            if not aid:
                continue

            agg = gr.get("aggregated_rating")
            tot = gr.get("total_rating")
            score_val = agg if agg is not None else tot
            critic_score = int(round(float(score_val))) if score_val is not None else None

            franchises = [str(f.get("name") or "").strip() for f in (gr.get("franchises") or []) if isinstance(f, dict) and f.get("name")]
            collections = [str(c.get("name") or "").strip() for c in (gr.get("collections") or []) if isinstance(c, dict) and c.get("name")]
            franchise = franchises[0] if franchises else (collections[0] if collections else "")

            genres = [str(gn.get("name") or "").strip() for gn in (gr.get("genres") or []) if isinstance(gn, dict) and gn.get("name")]
            modes = [str(m.get("name") or "").strip() for m in (gr.get("game_modes") or []) if isinstance(m, dict) and m.get("name")]

            tr = ttb_by_gid.get(gid) or {}
            def _sec_to_hr(sec_val: Any) -> Optional[float]:
                try:
                    s = float(sec_val or 0)
                    return round(s / 3600.0, 1) if s > 0 else None
                except (TypeError, ValueError):
                    return None

            out[aid] = {
                "igdb_id": gid,
                "critic_score": critic_score,
                "franchise": franchise[:120],
                "summary": str(gr.get("summary") or "").strip()[:420],
                "genres": genres[:6],
                "game_modes": modes[:6],
                "ttb_hastily_hr": _sec_to_hr(tr.get("hastily")),
                "ttb_normally_hr": _sec_to_hr(tr.get("normally")),
                "ttb_completely_hr": _sec_to_hr(tr.get("completely")),
            }
    return out


def enrich_library_igdb(
    conn: sqlite3.Connection,
    *,
    limit: int = 40,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    appids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    cid, tok = get_igdb_access_token(conn, client_id=client_id, client_secret=client_secret)
    safe_limit = max(1, min(120, int(limit)))

    if appids:
        placeholders = ",".join("?" for _ in appids)
        rows = conn.execute(
            f"SELECT id, steam_appid, genres_json, game_modes_json, short_description FROM sq_library_games WHERE steam_appid IN ({placeholders})",
            [int(a) for a in appids],
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, steam_appid, genres_json, game_modes_json, short_description
            FROM sq_library_games
            WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND igdb_enriched_at = ''
            ORDER BY
                CASE status WHEN 'playing' THEN 0 WHEN 'next_up' THEN 1 ELSE 2 END,
                installed DESC,
                playtime_forever_min DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()

    target_ids = [int(r["steam_appid"]) for r in rows]
    now = datetime.now(timezone.utc).isoformat()
    matched_cnt = 0

    if target_ids:
        igdb_by_appid = fetch_igdb_metadata_batch(cid, tok, target_ids)
        for r in rows:
            aid = int(r["steam_appid"])
            meta = igdb_by_appid.get(aid)
            if meta:
                merged_genres = _safe_json_list(_safe_json_list(r["genres_json"]) + list(meta.get("genres") or []))
                merged_modes = _safe_json_list(_safe_json_list(r["game_modes_json"]) + list(meta.get("game_modes") or []))
                desc = str(r["short_description"] or "").strip() or str(meta.get("summary") or "")
                conn.execute(
                    """
                    UPDATE sq_library_games
                    SET igdb_id = ?,
                        critic_score = ?,
                        franchise = ?,
                        ttb_hastily_hr = ?,
                        ttb_normally_hr = ?,
                        ttb_completely_hr = ?,
                        genres_json = ?,
                        game_modes_json = ?,
                        short_description = ?,
                        igdb_enriched_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        meta["igdb_id"],
                        meta["critic_score"],
                        meta["franchise"],
                        meta["ttb_hastily_hr"],
                        meta["ttb_normally_hr"],
                        meta["ttb_completely_hr"],
                        json.dumps(merged_genres[:8]),
                        json.dumps(merged_modes[:8]),
                        desc,
                        now,
                        now,
                        int(r["id"]),
                    ),
                )
                matched_cnt += 1
            else:
                conn.execute(
                    "UPDATE sq_library_games SET igdb_enriched_at = ?, updated_at = ? WHERE id = ?",
                    (now, now, int(r["id"])),
                )

    _set_setting(conn, "last_igdb_sync_at", now)
    conn.commit()
    rem_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM sq_library_games WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND igdb_enriched_at = ''"
    ).fetchone()
    return {
        "checked_count": len(rows),
        "matched_count": matched_cnt,
        "remaining_unenriched": int(rem_row["cnt"]) if rem_row else 0,
        "settings": get_steam_hub_settings(conn, include_secret=False),
    }


# ---------------------------------------------------------------------------
# Background Full-Library Enrichment Runner
# ---------------------------------------------------------------------------

_JOB_LOCK = threading.Lock()
_JOB_STOP_EVENT = threading.Event()
_JOB_THREAD: Optional[threading.Thread] = None
_JOB_STATE: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "stop_requested": False,
    "last_message": "",
    "error": "",
    "started_at": "",
    "finished_at": "",
}


def get_enrichment_job_status(conn: sqlite3.Connection) -> Dict[str, Any]:
    steam_total = int(
        conn.execute("SELECT COUNT(*) AS n FROM sq_library_games WHERE steam_appid IS NOT NULL AND steam_appid > 0").fetchone()["n"]
    )
    steam_done = int(
        conn.execute("SELECT COUNT(*) AS n FROM sq_library_games WHERE steam_appid > 0 AND enriched_at != ''").fetchone()["n"]
    )
    igdb_done = int(
        conn.execute("SELECT COUNT(*) AS n FROM sq_library_games WHERE steam_appid > 0 AND igdb_enriched_at != ''").fetchone()["n"]
    )
    ach_total = int(
        conn.execute("SELECT COUNT(*) AS n FROM sq_library_games WHERE steam_appid > 0 AND playtime_forever_min > 0").fetchone()["n"]
    )
    ach_done = int(
        conn.execute("SELECT COUNT(*) AS n FROM sq_library_games WHERE steam_appid > 0 AND playtime_forever_min > 0 AND achievements_total IS NOT NULL").fetchone()["n"]
    )
    with _JOB_LOCK:
        state_copy = dict(_JOB_STATE)
    return {
        **state_copy,
        "steam_done": steam_done,
        "steam_total": steam_total,
        "igdb_done": igdb_done,
        "igdb_total": steam_total,
        "ach_done": ach_done,
        "ach_total": ach_total,
    }


def start_enrichment_job(
    *,
    include_steam: bool = True,
    include_igdb: bool = True,
    include_achievements: bool = True,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    from .db import get_sidequest_connection

    global _JOB_THREAD
    with _JOB_LOCK:
        if _JOB_STATE["running"] and _JOB_THREAD is not None and _JOB_THREAD.is_alive():
            conn = get_sidequest_connection(db_path)
            try:
                return get_enrichment_job_status(conn)
            finally:
                conn.close()

        _JOB_STOP_EVENT.clear()
        _JOB_STATE.update(
            {
                "running": True,
                "phase": "starting",
                "stop_requested": False,
                "last_message": "Starting full-library enrichment...",
                "error": "",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": "",
            }
        )

        def _worker() -> None:
            wconn = get_sidequest_connection(db_path)
            try:
                cfg = get_steam_hub_settings(wconn, include_secret=False)
                if include_steam and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "steam_store"
                        _JOB_STATE["last_message"] = "Syncing Steam Store genres, tags, Deck & reviews..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = enrich_library_metadata(wconn, limit=40)
                        rem = int(res.get("remaining_unenriched") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"Steam Store: {rem} games remaining"
                        if rem <= 0:
                            break
                        _rate_pause(0.4)

                if include_igdb and cfg.get("has_igdb_credentials") and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "igdb"
                        _JOB_STATE["last_message"] = "Syncing IGDB Time-to-Beat, critic scores & franchises..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = enrich_library_igdb(wconn, limit=40)
                        rem = int(res.get("remaining_unenriched") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"IGDB: {rem} games remaining"
                        if rem <= 0 or int(res.get("checked_count") or 0) == 0:
                            break
                        _rate_pause(0.35)

                if include_achievements and cfg.get("has_steam_api_key") and cfg.get("steam_id") and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "achievements"
                        _JOB_STATE["last_message"] = "Syncing Steam achievements across played games..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = sync_library_achievements_batch(wconn, limit=20)
                        rem = int(res.get("remaining_unchecked") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"Achievements: {rem} played games remaining"
                        if rem <= 0 or int(res.get("checked_count") or 0) == 0:
                            break
                        _rate_pause(0.25)

                with _JOB_LOCK:
                    _JOB_STATE["phase"] = "stopped" if _JOB_STOP_EVENT.is_set() else "complete"
                    _JOB_STATE["last_message"] = (
                        "Enrichment paused by user." if _JOB_STOP_EVENT.is_set() else "Full library enrichment complete!"
                    )
            except Exception as exc:
                with _JOB_LOCK:
                    _JOB_STATE["phase"] = "error"
                    _JOB_STATE["error"] = str(exc)
                    _JOB_STATE["last_message"] = f"Stopped with error: {exc}"
            finally:
                wconn.close()
                with _JOB_LOCK:
                    _JOB_STATE["running"] = False
                    _JOB_STATE["finished_at"] = datetime.now(timezone.utc).isoformat()

        _JOB_THREAD = threading.Thread(target=_worker, name="sidequest-enrich-job", daemon=True)
        _JOB_THREAD.start()

    conn = get_sidequest_connection(db_path)
    try:
        return get_enrichment_job_status(conn)
    finally:
        conn.close()


def stop_enrichment_job(*, db_path: Optional[Path] = None) -> Dict[str, Any]:
    from .db import get_sidequest_connection

    _JOB_STOP_EVENT.set()
    with _JOB_LOCK:
        _JOB_STATE["stop_requested"] = True
        if _JOB_STATE["running"]:
            _JOB_STATE["last_message"] = "Stopping after current batch..."
    conn = get_sidequest_connection(db_path)
    try:
        return get_enrichment_job_status(conn)
    finally:
        conn.close()
