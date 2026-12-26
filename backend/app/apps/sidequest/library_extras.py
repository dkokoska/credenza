from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

VALID_EXTERNAL_PLATFORMS = ("gog", "epic", "xbox", "playstation", "itch", "nintendo", "other")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_game_title(title: str) -> str:
    clean = (title or "").strip().lower()
    for suffix in ("™", "®", "©", ": game of the year edition", " game of the year", " goty edition", " definitive edition"):
        clean = clean.replace(suffix, "")
    return _NON_ALNUM_RE.sub("", clean)


def _parse_external_entries(fmt: str, content: str, items: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    parsed: List[Dict[str, Any]] = []
    if items:
        for it in items:
            if not isinstance(it, dict):
                continue
            title = str(it.get("title") or it.get("name") or "").strip()
            if not title:
                continue
            parsed.append(
                {
                    "title": title,
                    "playtime_min": int(round(float(it.get("playtime_hours") or 0) * 60)) if it.get("playtime_hours") is not None else int(it.get("playtime_min") or 0),
                    "status": str(it.get("status") or "backlog").strip().lower(),
                    "notes": str(it.get("notes") or "").strip(),
                }
            )
        return parsed

    raw = (content or "").strip()
    if not raw:
        return []
    clean_fmt = (fmt or "auto").strip().lower()
    if clean_fmt == "json" or (clean_fmt == "auto" and raw.startswith(("[", "{"))):
        obj = json.loads(raw)
        rows = obj if isinstance(obj, list) else (obj.get("games") or obj.get("items") or [])
        for r in rows:
            if isinstance(r, str) and r.strip():
                parsed.append({"title": r.strip(), "playtime_min": 0, "status": "backlog", "notes": ""})
            elif isinstance(r, dict):
                t = str(r.get("title") or r.get("name") or r.get("game") or "").strip()
                if t:
                    hrs = r.get("playtime_hours") or r.get("hours")
                    mins = r.get("playtime_min") or r.get("minutes") or (float(hrs) * 60 if hrs else 0)
                    parsed.append(
                        {
                            "title": t,
                            "playtime_min": max(0, int(round(float(mins or 0)))),
                            "status": str(r.get("status") or "backlog").strip().lower(),
                            "notes": str(r.get("notes") or "").strip(),
                        }
                    )
        return parsed

    if clean_fmt == "csv" or (clean_fmt == "auto" and "," in raw.splitlines()[0]):
        reader = csv.DictReader(io.StringIO(raw))
        for r in reader:
            t = str(r.get("title") or r.get("Title") or r.get("name") or r.get("Name") or r.get("game") or "").strip()
            if not t:
                continue
            hrs = r.get("hours") or r.get("playtime_hours") or r.get("Hours")
            try:
                mins = int(round(float(hrs) * 60)) if hrs else 0
            except (TypeError, ValueError):
                mins = 0
            st = str(r.get("status") or r.get("Status") or "backlog").strip().lower()
            parsed.append({"title": t, "playtime_min": max(0, mins), "status": st, "notes": str(r.get("notes") or "").strip()})
        return parsed

    for line in raw.splitlines():
        t = line.strip().lstrip("-*•").strip()
        if t:
            parsed.append({"title": t, "playtime_min": 0, "status": "backlog", "notes": ""})
    return parsed


def import_external_library(
    sq_conn: sqlite3.Connection,
    *,
    platform: str,
    fmt: str = "auto",
    content: str = "",
    items: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    plat = (platform or "other").strip().lower()
    if plat not in VALID_EXTERNAL_PLATFORMS:
        plat = "other"

    entries = _parse_external_entries(fmt, content, items)
    if not entries:
        raise ValueError("No valid game titles found to import.")

    now_iso = datetime.now(timezone.utc).isoformat()
    existing_rows = sq_conn.execute(
        "SELECT id, title, title_norm, platform FROM sq_library_games"
    ).fetchall()
    by_norm_plat: Dict[Tuple[str, str], int] = {}
    platforms_by_norm: Dict[str, set[str]] = {}
    for r in existing_rows:
        tn = str(r["title_norm"] or "")
        pl = str(r["platform"] or "steam").lower()
        by_norm_plat[(tn, pl)] = int(r["id"])
        platforms_by_norm.setdefault(tn, set()).add(pl)

    wishlist_norms: Dict[str, Dict[str, Any]] = {}
    try:
        for w in sq_conn.execute("SELECT steam_appid, title, title_norm, price_formatted FROM sq_wishlist_items").fetchall():
            wishlist_norms[str(w["title_norm"] or "")] = {
                "steam_appid": int(w["steam_appid"]),
                "title": str(w["title"] or ""),
                "price_formatted": str(w["price_formatted"] or ""),
            }
    except Exception:
        pass

    imported = 0
    updated = 0
    duplicates_found: List[Dict[str, Any]] = []
    wishlist_overlaps: List[Dict[str, Any]] = []

    for e in entries:
        title = e["title"][:200]
        tn = normalize_game_title(title)
        if not tn:
            continue
        other_plats = sorted(p for p in platforms_by_norm.get(tn, set()) if p != plat)
        if other_plats:
            duplicates_found.append({"title": title, "imported_on": plat, "also_on": other_plats})
        if tn in wishlist_norms:
            wishlist_overlaps.append({
                "title": title,
                "owned_on": plat,
                "wishlist_title": wishlist_norms[tn]["title"],
                "price_formatted": wishlist_norms[tn]["price_formatted"],
            })

        key = (tn, plat)
        if key in by_norm_plat:
            sq_conn.execute(
                """
                UPDATE sq_library_games
                SET title = ?, playtime_forever_min = MAX(playtime_forever_min, ?),
                    notes = CASE WHEN ? != '' THEN ? ELSE notes END,
                    updated_at = ?
                WHERE id = ?
                """,
                (title, int(e["playtime_min"]), e["notes"], e["notes"], now_iso, by_norm_plat[key]),
            )
            updated += 1
        else:
            valid_status = e["status"] if e["status"] in ("playing", "completed", "backlog", "next_up", "dropped", "paused", "owned") else "backlog"
            sq_conn.execute(
                """
                INSERT INTO sq_library_games (
                    steam_appid, title, title_norm, platform, playtime_forever_min,
                    status, notes, hidden, created_at, updated_at
                ) VALUES (NULL, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (title, tn, plat, int(e["playtime_min"]), valid_status, e["notes"], now_iso, now_iso),
            )
            platforms_by_norm.setdefault(tn, set()).add(plat)
            imported += 1

    sq_conn.commit()
    return {
        "platform": plat,
        "imported": imported,
        "updated": updated,
        "duplicates_found": duplicates_found,
        "wishlist_overlaps": wishlist_overlaps,
    }


def compute_sidequest_wrapped(sq_conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = sq_conn.execute(
        """
        SELECT id, title, title_norm, platform, playtime_forever_min, status, genres_json,
               achievements_pct, achievements_unlocked, achievements_total, user_rating, critic_score
        FROM sq_library_games
        WHERE hidden = 0
        """
    ).fetchall()

    total_games = len(rows)
    total_min = 0
    played_hours_list: List[float] = []
    by_platform: Dict[str, int] = {}
    by_status: Dict[str, int] = {}
    genre_hours: Dict[str, float] = {}
    platforms_by_norm: Dict[str, List[str]] = {}
    titles_by_norm: Dict[str, str] = {}

    games_parsed: List[Dict[str, Any]] = []
    for r in rows:
        mins = int(r["playtime_forever_min"] or 0)
        hrs = round(mins / 60.0, 1)
        total_min += mins
        if hrs > 0:
            played_hours_list.append(hrs)
        plat = str(r["platform"] or "steam").lower()
        st = str(r["status"] or "backlog").lower()
        by_platform[plat] = by_platform.get(plat, 0) + 1
        by_status[st] = by_status.get(st, 0) + 1

        tn = str(r["title_norm"] or "")
        if tn:
            platforms_by_norm.setdefault(tn, []).append(plat)
            titles_by_norm.setdefault(tn, str(r["title"] or ""))

        try:
            genres = json.loads(r["genres_json"] or "[]")
            if isinstance(genres, list):
                for g in genres:
                    gs = str(g or "").strip()
                    if gs:
                        genre_hours[gs] = round(genre_hours.get(gs, 0.0) + hrs, 1)
        except Exception:
            pass

        games_parsed.append(
            {
                "id": int(r["id"]),
                "title": str(r["title"] or ""),
                "platform": plat,
                "hours": hrs,
                "status": st,
                "achievements_pct": float(r["achievements_pct"]) if r["achievements_pct"] is not None else None,
                "user_rating": int(r["user_rating"]) if r["user_rating"] is not None else None,
                "critic_score": float(r["critic_score"]) if r["critic_score"] is not None else None,
            }
        )

    played_hours_list.sort()
    median_hrs = 0.0
    if played_hours_list:
        mid = len(played_hours_list) // 2
        median_hrs = (
            played_hours_list[mid]
            if len(played_hours_list) % 2 == 1
            else round((played_hours_list[mid - 1] + played_hours_list[mid]) / 2.0, 1)
        )

    completed_cnt = by_status.get("completed", 0) + by_status.get("mastered", 0)
    completion_pct = round((completed_cnt / total_games) * 100.0, 1) if total_games > 0 else 0.0

    cross_store_duplicates = [
        {"title": titles_by_norm[tn], "platforms": sorted(set(plats))}
        for tn, plats in platforms_by_norm.items()
        if len(set(plats)) > 1
    ]

    wishlist_overlaps: List[Dict[str, Any]] = []
    try:
        for w in sq_conn.execute("SELECT title, title_norm, price_formatted FROM sq_wishlist_items").fetchall():
            tn = str(w["title_norm"] or "")
            if tn in platforms_by_norm:
                wishlist_overlaps.append(
                    {
                        "title": str(w["title"] or ""),
                        "owned_on": sorted(set(platforms_by_norm[tn])),
                        "price_formatted": str(w["price_formatted"] or ""),
                    }
                )
    except Exception:
        pass

    top_played = sorted([g for g in games_parsed if g["hours"] > 0], key=lambda x: -x["hours"])[:10]
    achievement_leaders = sorted(
        [g for g in games_parsed if g["achievements_pct"] is not None and g["achievements_pct"] > 0],
        key=lambda x: (-x["achievements_pct"], -x["hours"]),
    )[:8]
    hidden_gems = sorted(
        [g for g in games_parsed if g["hours"] == 0 and (g["critic_score"] or 0) >= 82],
        key=lambda x: -(x["critic_score"] or 0),
    )[:8]
    top_genres = [
        {"genre": g, "hours": h}
        for g, h in sorted(genre_hours.items(), key=lambda kv: -kv[1])[:8]
    ]

    return {
        "total_games": total_games,
        "total_hours": round(total_min / 60.0, 1),
        "played_games_count": len(played_hours_list),
        "median_played_hours": median_hrs,
        "completion_rate_pct": completion_pct,
        "by_platform": by_platform,
        "by_status": by_status,
        "top_genres": top_genres,
        "top_played": top_played,
        "achievement_leaders": achievement_leaders,
        "hidden_gems": hidden_gems,
        "cross_store_duplicates": cross_store_duplicates,
        "wishlist_overlaps": wishlist_overlaps,
    }
