from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)
from ...core.database import get_core_settings


def _sh():
    mod = sys.modules.get("app.apps.sidequest.steam_hub")
    if mod is None:
        from . import steam_hub as mod  # type: ignore[no-redef]
    return mod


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
    items = _sh().list_library_games(sq_conn, include_hidden=False)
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

    curated_ctx = _sh().build_curated_advice_context(core_conn, "sidequest") if include_curated_lists else ""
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

    parsed, model_used = _sh()._call_sidequest_llm_json(core_conn, prompt, local_only=local_only, temperature=0.35, timeout=90)
    by_id = {int(it["id"]): it for it in sample}
    by_norm = {_sh().norm_title(it["title"]): it for it in sample}

    picks_out: List[Dict[str, Any]] = []
    for raw_p in (parsed.get("picks") or [])[:5]:
        if not isinstance(raw_p, dict):
            continue
        lid = raw_p.get("library_id")
        matched = by_id.get(int(lid)) if isinstance(lid, (int, float)) else None
        if matched is None:
            matched = by_norm.get(_sh().norm_title(str(raw_p.get("title") or "")))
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
    items = _sh().list_library_games(sq_conn, include_hidden=False)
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

    parsed, model_used = _sh()._call_sidequest_llm_json(core_conn, prompt, local_only=local_only, temperature=0.2, timeout=90)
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
        if sug not in _sh().VALID_LIBRARY_STATUSES:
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
    resp = _sh().requests.get(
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
                "date_iso": _sh()._epoch_to_iso(it.get("date")),
                "excerpt": _sh()._clean_excerpt(str(it.get("contents") or ""), 220),
            }
        )
    return out


def fetch_steam_current_players(appid: int) -> Optional[int]:
    resp = _sh().requests.get(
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
    resp = _sh().requests.get(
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
        g_resp = _sh().requests.get(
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
                    "unlock_time": _sh()._epoch_to_iso(a.get("unlocktime")),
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
        resp = _sh().requests.get(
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
        resp = _sh().requests.get(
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
                    urls.append(_sh()._format_store_asset_rel(fn))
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
    item = _sh()._row_to_library_item(row)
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

    cfg = _sh().get_steam_hub_settings(conn, include_secret=True)
    api_key = cfg.get("steam_api_key", "")
    steam_id = cfg.get("steam_id", "")

    players = None if force else _get_cached_intel(conn, aid, "players", 3600)
    if players is None:
        val = _sh().fetch_steam_current_players(aid)
        if val is not None:
            players = {"count": val}
            _set_cached_intel(conn, aid, "players", players)

    news = None if force else _get_cached_intel(conn, aid, "news", 6 * 3600)
    if news is None:
        news = _sh().fetch_steam_news(aid, count=5)
        _set_cached_intel(conn, aid, "news", news)

    ach = None if force else _get_cached_intel(conn, aid, "achievements", 12 * 3600)
    if ach is None and api_key and steam_id:
        ach = _sh().fetch_steam_player_achievements(api_key, steam_id, aid)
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
        pcgw = _sh().fetch_pcgamingwiki_info(aid)
        _set_cached_intel(conn, aid, "pcgw", pcgw)

    screenshots = None if force else _get_cached_intel(conn, aid, "screenshots", 7 * 86400)
    if screenshots is None:
        screenshots = _sh().fetch_steam_screenshots(api_key, aid, limit=8)
        _set_cached_intel(conn, aid, "screenshots", screenshots)

    conn.commit()
    refreshed_row = conn.execute("SELECT * FROM sq_library_games WHERE id = ?", (int(item_id),)).fetchone()
    return {
        "library_item": _sh()._row_to_library_item(refreshed_row),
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
    cfg = _sh().get_steam_hub_settings(conn, include_secret=True)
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
        ach = _sh().fetch_steam_player_achievements(api_key, steam_id, aid)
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
            _sh()._rate_pause(0.15)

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
            cached = _sh().fetch_steam_news(aid, count=2)
            _set_cached_intel(conn, aid, "news", cached)
        for post in (cached or [])[:2]:
            feed.append(
                {
                    "library_id": int(r["id"]),
                    "steam_appid": aid,
                    "game_title": str(r["title"]),
                    "header_image_url": str(r["header_image_url"] or "") or _sh()._steam_header_url(aid),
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
        _sh().save_steam_hub_settings(conn, igdb_client_id=client_id, igdb_client_secret=client_secret)

    cfg = _sh().get_steam_hub_settings(conn, include_secret=True)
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

    resp = _sh().requests.post(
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
    _sh()._set_setting(conn, "igdb_access_token", access_token)
    _sh()._set_setting(conn, "igdb_token_expires_at", expires_at)
    conn.commit()
    return cid, access_token


def _igdb_post(client_id: str, access_token: str, endpoint: str, apicalypse: str) -> List[Dict[str, Any]]:
    resp = _sh().requests.post(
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
        _sh()._rate_pause(1.0)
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
        _sh()._rate_pause(0.28)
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
        _sh()._rate_pause(0.28)
        ttb_rows = _igdb_post(
            client_id,
            access_token,
            "game_time_to_beats",
            f"fields game, hastily, normally, completely, count; where game = ({gid_clause}); limit 100;",
        )
        if idx + 40 < len(clean_ids):
            _sh()._rate_pause(0.28)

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
    cid, tok = _sh().get_igdb_access_token(conn, client_id=client_id, client_secret=client_secret)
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
        igdb_by_appid = _sh().fetch_igdb_metadata_batch(cid, tok, target_ids)
        for r in rows:
            aid = int(r["steam_appid"])
            meta = igdb_by_appid.get(aid)
            if meta:
                merged_genres = _sh()._safe_json_list(_sh()._safe_json_list(r["genres_json"]) + list(meta.get("genres") or []))
                merged_modes = _sh()._safe_json_list(_sh()._safe_json_list(r["game_modes_json"]) + list(meta.get("game_modes") or []))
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

    _sh()._set_setting(conn, "last_igdb_sync_at", now)
    conn.commit()
    rem_row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM sq_library_games WHERE steam_appid IS NOT NULL AND steam_appid > 0 AND igdb_enriched_at = ''"
    ).fetchone()
    return {
        "checked_count": len(rows),
        "matched_count": matched_cnt,
        "remaining_unenriched": int(rem_row["cnt"]) if rem_row else 0,
        "settings": _sh().get_steam_hub_settings(conn, include_secret=False),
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

    # shared via _sh()
    with _JOB_LOCK:
        if _JOB_STATE["running"] and _sh()._JOB_THREAD is not None and _sh()._JOB_THREAD.is_alive():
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
                cfg = _sh().get_steam_hub_settings(wconn, include_secret=False)
                if include_steam and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "steam_store"
                        _JOB_STATE["last_message"] = "Syncing Steam Store genres, tags, Deck & reviews..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = _sh().enrich_library_metadata(wconn, limit=40)
                        rem = int(res.get("remaining_unenriched") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"Steam Store: {rem} games remaining"
                        if rem <= 0:
                            break
                        _sh()._rate_pause(0.4)

                if include_igdb and cfg.get("has_igdb_credentials") and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "igdb"
                        _JOB_STATE["last_message"] = "Syncing IGDB Time-to-Beat, critic scores & franchises..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = _sh().enrich_library_igdb(wconn, limit=40)
                        rem = int(res.get("remaining_unenriched") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"IGDB: {rem} games remaining"
                        if rem <= 0 or int(res.get("checked_count") or 0) == 0:
                            break
                        _sh()._rate_pause(0.35)

                if include_achievements and cfg.get("has_steam_api_key") and cfg.get("steam_id") and not _JOB_STOP_EVENT.is_set():
                    with _JOB_LOCK:
                        _JOB_STATE["phase"] = "achievements"
                        _JOB_STATE["last_message"] = "Syncing Steam achievements across played games..."
                    while not _JOB_STOP_EVENT.is_set():
                        res = _sh().sync_library_achievements_batch(wconn, limit=20)
                        rem = int(res.get("remaining_unchecked") or 0)
                        with _JOB_LOCK:
                            _JOB_STATE["last_message"] = f"Achievements: {rem} played games remaining"
                        if rem <= 0 or int(res.get("checked_count") or 0) == 0:
                            break
                        _sh()._rate_pause(0.25)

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

        _sh()._JOB_THREAD = threading.Thread(target=_worker, name="sidequest-enrich-job", daemon=True)
        _sh()._JOB_THREAD.start()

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
