from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .db import _loads_dict, _loads_list, row_to_photo_item

_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * (math.sin(dl * 0.5) ** 2)
    return 2.0 * r * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def _parse_date(val: str) -> Optional[date]:
    try:
        return date.fromisoformat((val or "")[:10])
    except Exception:
        return None


def _parse_location_parts(label: str) -> Tuple[str, str, str]:
    parts = [p.strip() for p in (label or "").split(",") if p.strip()]
    if not parts:
        return ("", "", "")
    if len(parts) == 1:
        return (parts[0], "", parts[0])
    if len(parts) == 2:
        return (parts[0], parts[1], parts[1])
    return (parts[0], ", ".join(parts[1:-1]), parts[-1])


def _escape_like_json_tag(tag: str) -> str:
    clean = (tag or "").strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f'%"{clean}"%'


def _build_fts_expr(raw_q: str) -> str:
    tokens = _FTS_TOKEN_RE.findall(raw_q or "")
    if not tokens:
        return ""
    return " ".join(f"{t}*" for t in tokens[:8])


def _query_topic_stats(pconn: sqlite3.Connection, query: Dict[str, Any]) -> Tuple[int, Optional[int], int]:
    joins: List[str] = []
    where: List[str] = ["p.trashed = 0"]
    params: List[Any] = []

    raw_q = str(query.get("q") or "").strip()
    if raw_q:
        expr = _build_fts_expr(raw_q)
        if expr:
            joins.append("JOIN photos_fts fts ON fts.rowid = p.id")
            where.append("photos_fts MATCH ?")
            params.append(expr)

    if query.get("person_id") is not None:
        joins.append("JOIN photo_faces pf_t ON pf_t.photo_id = p.id")
        where.append("pf_t.person_id = ?")
        params.append(int(query["person_id"]))

    if query.get("scene"):
        where.append("LOWER(TRIM(p.ai_scene)) = LOWER(?)")
        params.append(str(query["scene"]).strip())

    if query.get("tag"):
        pat = _escape_like_json_tag(str(query["tag"]))
        where.append("(LOWER(p.ai_tags_json) LIKE ? ESCAPE '\\' OR LOWER(p.user_tags_json) LIKE ? ESCAPE '\\')")
        params.extend([pat, pat])

    if query.get("location_label"):
        where.append("p.location_label = ?")
        params.append(str(query["location_label"]).strip())

    if query.get("favorites_only"):
        where.append("p.favorite = 1")

    if query.get("date_from"):
        where.append("p.captured_date >= ?")
        params.append(str(query["date_from"]).strip())

    if query.get("date_to"):
        where.append("p.captured_date <= ?")
        params.append(str(query["date_to"]).strip())

    join_sql = " ".join(joins)
    where_sql = " AND ".join(where)
    cnt = int(
        pconn.execute(
            f"SELECT COUNT(DISTINCT p.id) FROM photos p {join_sql} WHERE {where_sql}",
            params,
        ).fetchone()[0]
    )
    cover = pconn.execute(
        f"""
        SELECT p.id, p.thumb_version
        FROM photos p {join_sql}
        WHERE {where_sql}
        ORDER BY p.favorite DESC, p.rating DESC, p.captured_at DESC, p.id DESC
        LIMIT 1
        """,
        params,
    ).fetchone()
    return (
        cnt,
        int(cover["id"]) if cover is not None else None,
        int(cover["thumb_version"] or 1) if cover is not None else 1,
    )


def get_subjects_summary(pconn: sqlite3.Connection) -> Dict[str, Any]:
    counts = pconn.execute(
        """
        SELECT
            COUNT(CASE WHEN trashed = 0 THEN 1 END) AS total_photos,
            COUNT(CASE WHEN trashed = 0 AND ai_analyzed_at IS NOT NULL THEN 1 END) AS analyzed_count
        FROM photos
        """
    ).fetchone()
    total_photos = int(counts["total_photos"] or 0)
    analyzed_count = int(counts["analyzed_count"] or 0)

    scene_rows = pconn.execute(
        """
        SELECT LOWER(TRIM(ai_scene)) AS scene_key, COUNT(*) AS cnt
        FROM photos
        WHERE trashed = 0 AND TRIM(ai_scene) != ''
        GROUP BY scene_key
        ORDER BY cnt DESC, scene_key ASC
        LIMIT 40
        """
    ).fetchall()

    scenes: List[Dict[str, Any]] = []
    for r in scene_rows:
        sk = str(r["scene_key"])
        samples = pconn.execute(
            """
            SELECT id, thumb_version
            FROM photos
            WHERE trashed = 0 AND LOWER(TRIM(ai_scene)) = ?
            ORDER BY favorite DESC, rating DESC, captured_at DESC, id DESC
            LIMIT 4
            """,
            (sk,),
        ).fetchall()
        cover_id = int(samples[0]["id"]) if samples else None
        cover_ver = int(samples[0]["thumb_version"] or 1) if samples else 1
        scenes.append(
            {
                "scene": sk,
                "label": sk.replace("_", " ").title(),
                "count": int(r["cnt"]),
                "cover_photo_id": cover_id,
                "cover_thumb_version": cover_ver,
                "sample_photo_ids": [int(s["id"]) for s in samples],
            }
        )

    tag_map: Dict[str, Dict[str, Any]] = {}
    tag_rows = pconn.execute(
        """
        SELECT id, thumb_version, ai_tags_json, user_tags_json
        FROM photos
        WHERE trashed = 0 AND (ai_tags_json != '[]' OR user_tags_json != '[]')
        ORDER BY favorite DESC, rating DESC, captured_at DESC, id DESC
        """
    ).fetchall()
    for r in tag_rows:
        pid = int(r["id"])
        tver = int(r["thumb_version"] or 1)
        ai_list = _loads_list(r["ai_tags_json"])
        user_list = _loads_list(r["user_tags_json"])
        seen_in_photo: Dict[str, str] = {}
        for t in ai_list:
            k = t.lower()
            if k not in seen_in_photo:
                seen_in_photo[k] = "ai"
        for t in user_list:
            k = t.lower()
            seen_in_photo[k] = "both" if k in seen_in_photo else "user"

        raw_lookup = {t.lower(): t for t in [*ai_list, *user_list]}
        for k, src_kind in seen_in_photo.items():
            entry = tag_map.get(k)
            if entry is None:
                tag_map[k] = {
                    "tag": k,
                    "label": raw_lookup.get(k, k),
                    "count": 1,
                    "source": src_kind,
                    "cover_photo_id": pid,
                    "cover_thumb_version": tver,
                }
            else:
                entry["count"] += 1
                if entry["source"] != src_kind:
                    entry["source"] = "both"

    tags = sorted(tag_map.values(), key=lambda x: (-x["count"], x["label"]))[:60]

    topic_rows = pconn.execute(
        "SELECT id, name, query_json, created_at FROM photo_smart_topics ORDER BY created_at DESC, id DESC"
    ).fetchall()
    topics: List[Dict[str, Any]] = []
    for tr in topic_rows:
        qdict = _loads_dict(tr["query_json"])
        cnt, cid, cver = _query_topic_stats(pconn, qdict)
        topics.append(
            {
                "id": int(tr["id"]),
                "name": str(tr["name"]),
                "query": qdict,
                "count": cnt,
                "cover_photo_id": cid,
                "cover_thumb_version": cver,
                "created_at": str(tr["created_at"]),
            }
        )

    return {
        "scenes": scenes,
        "tags": tags,
        "topics": topics,
        "total_photos": total_photos,
        "analyzed_count": analyzed_count,
        "unanalyzed_count": max(0, total_photos - analyzed_count),
    }


def create_smart_topic(pconn: sqlite3.Connection, name: str, query: Dict[str, Any]) -> Dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Smart topic name is required.")
    clean_query = {
        k: v
        for k, v in (query or {}).items()
        if v is not None and v != "" and v is not False
    }
    if not clean_query:
        raise ValueError("Choose at least one filter for the smart topic.")
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        cur = pconn.execute(
            "INSERT INTO photo_smart_topics (name, query_json, created_at) VALUES (?, ?, ?)",
            (clean_name, json.dumps(clean_query), now_iso),
        )
        pconn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Smart topic '{clean_name}' already exists.") from exc
    tid = int(cur.lastrowid)
    cnt, cid, cver = _query_topic_stats(pconn, clean_query)
    return {
        "id": tid,
        "name": clean_name,
        "query": clean_query,
        "count": cnt,
        "cover_photo_id": cid,
        "cover_thumb_version": cver,
        "created_at": now_iso,
    }


def delete_smart_topic(pconn: sqlite3.Connection, topic_id: int) -> bool:
    cur = pconn.execute("DELETE FROM photo_smart_topics WHERE id = ?", (int(topic_id),))
    pconn.commit()
    return cur.rowcount > 0


def get_places_and_trips(pconn: sqlite3.Connection) -> Dict[str, Any]:
    place_rows = pconn.execute(
        """
        SELECT location_label,
               COUNT(*) AS cnt,
               AVG(gps_lat) AS avg_lat,
               AVG(gps_lon) AS avg_lon,
               MIN(captured_date) AS date_min,
               MAX(captured_date) AS date_max
        FROM photos
        WHERE trashed = 0 AND TRIM(location_label) != ''
        GROUP BY location_label
        ORDER BY cnt DESC, date_max DESC
        LIMIT 80
        """
    ).fetchall()

    places: List[Dict[str, Any]] = []
    region_counts: Dict[str, int] = {}
    for pr in place_rows:
        loc = str(pr["location_label"])
        cnt = int(pr["cnt"])
        city, region, country = _parse_location_parts(loc)
        reg_key = country or region or city
        if reg_key:
            region_counts[reg_key] = region_counts.get(reg_key, 0) + cnt
        cover = pconn.execute(
            """
            SELECT id, thumb_version
            FROM photos
            WHERE trashed = 0 AND location_label = ?
            ORDER BY favorite DESC, rating DESC, captured_at DESC, id DESC
            LIMIT 1
            """,
            (loc,),
        ).fetchone()
        places.append(
            {
                "location_label": loc,
                "city": city,
                "region": region,
                "country": country,
                "count": cnt,
                "avg_lat": float(pr["avg_lat"]) if pr["avg_lat"] is not None else None,
                "avg_lon": float(pr["avg_lon"]) if pr["avg_lon"] is not None else None,
                "date_min": str(pr["date_min"] or ""),
                "date_max": str(pr["date_max"] or ""),
                "cover_photo_id": int(cover["id"]) if cover is not None else None,
                "cover_thumb_version": int(cover["thumb_version"] or 1) if cover is not None else 1,
            }
        )

    regions = [
        {"label": k, "count": v}
        for k, v in sorted(region_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
    ]

    # Auto-detect Trips & Events by temporal + geographic clustering
    seq_rows = pconn.execute(
        """
        SELECT id, captured_date, gps_lat, gps_lon, location_label,
               favorite, rating, sharpness, thumb_version
        FROM photos
        WHERE trashed = 0 AND captured_date != ''
        ORDER BY captured_at ASC, id ASC
        """
    ).fetchall()

    clusters: List[List[sqlite3.Row]] = []
    current: List[sqlite3.Row] = []
    prev_dt: Optional[date] = None
    prev_gps: Optional[Tuple[float, float]] = None

    for r in seq_rows:
        dt = _parse_date(str(r["captured_date"] or ""))
        if dt is None:
            continue
        cur_gps = (
            (float(r["gps_lat"]), float(r["gps_lon"]))
            if r["gps_lat"] is not None and r["gps_lon"] is not None
            else None
        )
        start_new = False
        if not current:
            start_new = False
        else:
            gap_days = (dt - prev_dt).days if prev_dt is not None else 0
            if gap_days > 3:
                start_new = True
            elif prev_gps is not None and cur_gps is not None and gap_days >= 1:
                if _haversine_km(prev_gps[0], prev_gps[1], cur_gps[0], cur_gps[1]) > 150.0:
                    start_new = True

        if start_new:
            clusters.append(current)
            current = [r]
        else:
            current.append(r)

        prev_dt = dt
        if cur_gps is not None:
            prev_gps = cur_gps

    if current:
        clusters.append(current)

    trips: List[Dict[str, Any]] = []
    for cl in clusters:
        loc_freq: Dict[str, int] = {}
        for r in cl:
            lbl = str(r["location_label"] or "").strip()
            if lbl:
                loc_freq[lbl] = loc_freq.get(lbl, 0) + 1
        top_locs = [k for k, _ in sorted(loc_freq.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
        primary_loc = top_locs[0] if top_locs else ""

        if len(cl) < 3 or (not primary_loc and len(cl) < 5):
            continue

        start_d = str(cl[0]["captured_date"])
        end_d = str(cl[-1]["captured_date"])
        d0 = _parse_date(start_d)
        d1 = _parse_date(end_d)
        day_span = ((d1 - d0).days + 1) if (d0 and d1) else 1

        try:
            ym_label = datetime.fromisoformat(f"{start_d}T00:00:00").strftime("%b %Y")
        except Exception:
            ym_label = start_d[:7]

        short_place = primary_loc.split(",")[0].strip() if primary_loc else "Photo Event"
        title = f"{short_place} · {ym_label}"

        best_row = max(
            cl,
            key=lambda r: (
                int(r["favorite"] or 0),
                int(r["rating"] or 0),
                float(r["sharpness"] or 0.0),
                int(r["id"]),
            ),
        )
        trips.append(
            {
                "trip_key": f"{start_d}_{end_d}_{short_place}".lower().replace(" ", "_"),
                "title": title,
                "primary_location": primary_loc,
                "locations": top_locs,
                "start_date": start_d,
                "end_date": end_d,
                "day_span": day_span,
                "count": len(cl),
                "cover_photo_id": int(best_row["id"]),
                "cover_thumb_version": int(best_row["thumb_version"] or 1),
                "photo_ids": [int(r["id"]) for r in cl[:500]],
            }
        )

    trips.sort(key=lambda t: (t["start_date"], t["count"]), reverse=True)
    return {
        "places": places,
        "regions": regions,
        "trips": trips[:40],
        "geotagged_count": int(
            pconn.execute(
                "SELECT COUNT(*) FROM photos WHERE trashed = 0 AND gps_lat IS NOT NULL AND gps_lon IS NOT NULL"
            ).fetchone()[0]
        ),
    }


def get_curated_memories(
    pconn: sqlite3.Connection,
    max_memories: int = 6,
    max_items_per_memory: int = 30,
) -> List[Dict[str, Any]]:
    """Build local curated memory reels from On This Day, top years, detected trips, people, and favorites."""
    memories: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    today = date.today()
    cur_year_str = f"{today.year:04d}"

    def _pick_cover(rows: List[sqlite3.Row]) -> Tuple[Optional[int], int]:
        if not rows:
            return None, 1
        best = max(
            rows,
            key=lambda r: (
                int(r["favorite"] or 0),
                int(r["rating"] or 0),
                float(r["sharpness"] or 0.0),
                int(r["id"]),
            ),
        )
        return int(best["id"]), int(best["thumb_version"] or 1)

    def _append_memory(
        mem_id: str,
        kind: str,
        title: str,
        subtitle: str,
        badge: str,
        rows: List[sqlite3.Row],
        flt: Dict[str, Any],
        total_count: Optional[int] = None,
    ) -> None:
        if mem_id in seen_ids or not rows or len(memories) >= max_memories:
            return
        seen_ids.add(mem_id)
        cov_id, cov_tv = _pick_cover(rows)
        memories.append(
            {
                "id": mem_id,
                "kind": kind,
                "title": title,
                "subtitle": subtitle,
                "badge": badge,
                "count": int(total_count if total_count is not None else len(rows)),
                "cover_photo_id": cov_id,
                "cover_thumb_version": cov_tv,
                "filter": flt,
                "items": [row_to_photo_item(r) for r in rows[:max_items_per_memory]],
            }
        )

    # 1. On This Day (±2 calendar days, preferring prior years)
    md_window = [(today + timedelta(days=delta)).strftime("%m-%d") for delta in range(-2, 3)]
    md_ph = ",".join("?" for _ in md_window)
    otd_rows = pconn.execute(
        f"""
        SELECT * FROM photos
        WHERE trashed = 0 AND media_type IN ('photo', 'raw')
          AND month_day IN ({md_ph})
          AND captured_date != ''
          AND SUBSTR(captured_date, 1, 4) < ?
        ORDER BY favorite DESC, rating DESC, captured_at DESC, id DESC
        LIMIT ?
        """,
        [*md_window, cur_year_str, max_items_per_memory],
    ).fetchall()
    if not otd_rows:
        otd_rows = pconn.execute(
            f"""
            SELECT * FROM photos
            WHERE trashed = 0 AND media_type IN ('photo', 'raw')
              AND month_day IN ({md_ph})
              AND captured_date != ''
            ORDER BY favorite DESC, rating DESC, captured_at DESC, id DESC
            LIMIT ?
            """,
            [*md_window, max_items_per_memory],
        ).fetchall()
    if otd_rows:
        yrs = sorted({str(r["captured_date"])[:4] for r in otd_rows if len(str(r["captured_date"] or "")) >= 4})
        sub = f"{yrs[0]} – {yrs[-1]}" if len(yrs) > 1 else (yrs[0] if yrs else today.strftime("%b %d"))
        _append_memory(
            "on_this_day",
            "on_this_day",
            "On This Day",
            sub,
            "ON THIS DAY",
            otd_rows,
            {"on_this_day": True},
        )

    # 2. Best of [Year] (up to 2 recent years with >= 8 active photos)
    year_rows = pconn.execute(
        """
        SELECT SUBSTR(captured_date, 1, 4) AS yr, COUNT(*) AS cnt
        FROM photos
        WHERE trashed = 0 AND media_type IN ('photo', 'raw')
          AND LENGTH(captured_date) >= 4
        GROUP BY yr
        HAVING cnt >= 8
        ORDER BY yr DESC
        LIMIT 2
        """
    ).fetchall()
    for yr_row in year_rows:
        if len(memories) >= max_memories:
            break
        yr = str(yr_row["yr"])
        cnt = int(yr_row["cnt"])
        best_rows = pconn.execute(
            """
            SELECT * FROM photos
            WHERE trashed = 0 AND media_type IN ('photo', 'raw')
              AND captured_date >= ? AND captured_date <= ?
            ORDER BY favorite DESC, rating DESC, sharpness DESC, captured_at DESC, id DESC
            LIMIT ?
            """,
            (f"{yr}-01-01", f"{yr}-12-31", max_items_per_memory),
        ).fetchall()
        _append_memory(
            f"year_{yr}",
            "year_best",
            f"Best of {yr}",
            f"{cnt} photos curated",
            f"BEST OF {yr}",
            best_rows,
            {"date_from": f"{yr}-01-01", "date_to": f"{yr}-12-31"},
            total_count=cnt,
        )

    # 3. Trip / Event Highlights (up to 2 top trips with >= 5 photos)
    trips_data = get_places_and_trips(pconn).get("trips") or []
    trips_added = 0
    for tr in trips_data:
        if trips_added >= 2 or len(memories) >= max_memories:
            break
        if int(tr.get("count") or 0) < 5:
            continue
        p_ids = [int(x) for x in (tr.get("photo_ids") or [])[: max_items_per_memory * 2]]
        if not p_ids:
            continue
        ph = ",".join("?" for _ in p_ids)
        t_rows = pconn.execute(
            f"""
            SELECT * FROM photos
            WHERE id IN ({ph}) AND trashed = 0
            ORDER BY favorite DESC, rating DESC, sharpness DESC, captured_at ASC
            LIMIT ?
            """,
            [*p_ids, max_items_per_memory],
        ).fetchall()
        if not t_rows:
            continue
        flt: Dict[str, Any] = {
            "date_from": tr.get("start_date"),
            "date_to": tr.get("end_date"),
        }
        if tr.get("primary_location"):
            flt["location_label"] = tr["primary_location"]
        _append_memory(
            f"trip_{tr.get('trip_key')}",
            "trip",
            str(tr.get("title") or "Trip Highlights"),
            f"{tr.get('start_date')} – {tr.get('end_date')}",
            "TRIP",
            t_rows,
            flt,
            total_count=int(tr.get("count") or len(t_rows)),
        )
        trips_added += 1

    # 4. Person Through the Years (up to 2 named people with >= 6 photos, rotated daily)
    ppl_rows = pconn.execute(
        """
        SELECT pp.id, pp.name, COUNT(DISTINCT pf.photo_id) AS cnt
        FROM photo_people pp
        JOIN photo_faces pf ON pf.person_id = pp.id
        JOIN photos p ON p.id = pf.photo_id
        WHERE p.trashed = 0 AND pp.hidden = 0 AND TRIM(pp.name) != ''
        GROUP BY pp.id
        HAVING cnt >= 6
        ORDER BY cnt DESC, pp.id ASC
        LIMIT 12
        """
    ).fetchall()
    if ppl_rows and len(memories) < max_memories:
        start_idx = today.toordinal() % len(ppl_rows)
        rotated = list(ppl_rows[start_idx:]) + list(ppl_rows[:start_idx])
        ppl_added = 0
        for pr in rotated:
            if ppl_added >= 2 or len(memories) >= max_memories:
                break
            pid = int(pr["id"])
            pname = str(pr["name"]).strip()
            pcnt = int(pr["cnt"])
            p_rows = pconn.execute(
                """
                SELECT DISTINCT p.*
                FROM photos p
                JOIN photo_faces pf ON pf.photo_id = p.id
                WHERE p.trashed = 0 AND pf.person_id = ?
                ORDER BY p.favorite DESC, p.rating DESC, p.sharpness DESC, p.captured_at DESC
                LIMIT ?
                """,
                (pid, max_items_per_memory),
            ).fetchall()
            if p_rows:
                _append_memory(
                    f"person_{pid}",
                    "person",
                    f"{pname} Through the Years",
                    f"{pcnt} photos",
                    "PEOPLE",
                    p_rows,
                    {"person_id": pid, "person_name": pname},
                    total_count=pcnt,
                )
                ppl_added += 1

    # 5. Fallbacks: Favorites Reel & Top Geotagged Place if fewer than 4 memories
    if len(memories) < min(4, max_memories):
        fav_rows = pconn.execute(
            """
            SELECT * FROM photos
            WHERE trashed = 0 AND favorite = 1
            ORDER BY rating DESC, sharpness DESC, captured_at DESC, id DESC
            LIMIT ?
            """,
            (max_items_per_memory,),
        ).fetchall()
        if fav_rows:
            fav_total = int(
                pconn.execute("SELECT COUNT(*) FROM photos WHERE trashed = 0 AND favorite = 1").fetchone()[0]
            )
            _append_memory(
                "favorites_reel",
                "favorites",
                "Favorites Reel",
                f"{fav_total} starred moments",
                "FAVORITES",
                fav_rows,
                {"favorites_only": True},
                total_count=fav_total,
            )

    if len(memories) < min(4, max_memories):
        top_places = pconn.execute(
            """
            SELECT location_label, COUNT(*) AS cnt
            FROM photos
            WHERE trashed = 0 AND TRIM(location_label) != ''
            GROUP BY location_label
            HAVING cnt >= 3
            ORDER BY cnt DESC
            LIMIT 2
            """
        ).fetchall()
        for pl in top_places:
            if len(memories) >= max_memories:
                break
            loc = str(pl["location_label"])
            lcnt = int(pl["cnt"])
            l_rows = pconn.execute(
                """
                SELECT * FROM photos
                WHERE trashed = 0 AND location_label = ?
                ORDER BY favorite DESC, rating DESC, sharpness DESC, captured_at DESC
                LIMIT ?
                """,
                (loc, max_items_per_memory),
            ).fetchall()
            short_loc = loc.split(",")[0].strip() or loc
            _append_memory(
                f"place_{short_loc.lower().replace(' ', '_')}",
                "place",
                f"Highlights in {short_loc}",
                f"{lcnt} photos",
                "PLACE",
                l_rows,
                {"location_label": loc},
                total_count=lcnt,
            )

    return memories[:max_memories]
