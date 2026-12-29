from __future__ import annotations

import sqlite3
from typing import Any, Dict, List

from . import backup_vault, clips as clips_mod, metis_db


def _add_count(counts: Dict[str, int], key: str, delta: int = 1) -> None:
    counts[key] = counts.get(key, 0) + delta


def search_suite(
    core_conn: sqlite3.Connection,
    query: str,
    *,
    alpha_unlocked: bool = True,
    limit: int = 24,
) -> Dict[str, Any]:
    q = (query or "").strip()
    q_lower = q.lower()
    like_q = f"%{q_lower}%"
    safe_limit = max(1, min(60, int(limit)))
    results: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    if not q:
        # Return recent clips + open reminders for zero-query palette
        try:
            recent_clips = clips_mod.list_clips(core_conn, archived=False, limit=4)
            for clip in recent_clips:
                results.append(
                    {
                        "id": f"clip:{clip['id']}",
                        "kind": "clip",
                        "app_id": "metis",
                        "title": clip["title"],
                        "subtitle": clip["domain"] or clip["note"][:80] or "Clipped note",
                        "badge": clip["suggested_app"],
                        "action": "open_clip",
                        "hash": "",
                        "meta": {"clip_id": clip["id"]},
                    }
                )
                _add_count(counts, "clip")
        except Exception:
            pass
        try:
            tasks = metis_db.list_tasks(core_conn, status="open", limit=4)
            for t in tasks:
                results.append(
                    {
                        "id": f"task:{t['id']}",
                        "kind": "task",
                        "app_id": "metis",
                        "title": t["title"],
                        "subtitle": t.get("due_at") or "Open reminder",
                        "badge": "Reminder",
                        "action": "open_tasks",
                        "hash": "",
                        "meta": {"task_id": t["id"]},
                    }
                )
                _add_count(counts, "task")
        except Exception:
            pass
        return {
            "query": q,
            "alpha_unlocked": alpha_unlocked,
            "results": results[:safe_limit],
            "counts": counts,
        }

    # 1. Alpha stocks (public ticker jump always; Held / Antechamber badge ONLY when unlocked)
    try:
        from ..apps.stocks import db as stocks_db

        sconn = stocks_db.get_alpha_connection()
        try:
            held_syms: set[str] = set()
            prebuy_syms: set[str] = set()
            if alpha_unlocked:
                try:
                    for r in sconn.execute(
                        "SELECT DISTINCT UPPER(symbol) AS sym FROM portfolio_holdings WHERE shares > 0"
                    ).fetchall():
                        held_syms.add(str(r["sym"] or ""))
                except Exception:
                    pass
                try:
                    for r in sconn.execute(
                        "SELECT DISTINCT UPPER(symbol) AS sym FROM prebuy_items"
                    ).fetchall():
                        prebuy_syms.add(str(r["sym"] or ""))
                except Exception:
                    pass

            prefix_q = f"{q_lower}%"
            rows = sconn.execute(
                """
                SELECT symbol, name, sector, signal_tier
                FROM stocks
                WHERE LOWER(symbol) LIKE ? OR LOWER(name) LIKE ?
                ORDER BY
                    CASE
                        WHEN LOWER(symbol) = ? THEN 0
                        WHEN LOWER(symbol) LIKE ? THEN 1
                        ELSE 2
                    END,
                    composite_score DESC
                LIMIT 6
                """,
                (like_q, like_q, q_lower, prefix_q),
            ).fetchall()
            for r in rows:
                sym = str(r["symbol"] or "").upper()
                if not sym:
                    continue
                badge = str(r["signal_tier"] or "")
                meta: Dict[str, Any] = {"symbol": sym}
                if alpha_unlocked:
                    if sym in held_syms:
                        badge = "Held"
                        meta["held"] = True
                    elif sym in prebuy_syms:
                        badge = "Antechamber"
                        meta["prebuy"] = True
                results.append(
                    {
                        "id": f"stock:{sym}",
                        "kind": "stock",
                        "app_id": "stocks",
                        "title": sym,
                        "subtitle": str(r["name"] or r["sector"] or ""),
                        "badge": badge,
                        "hash": f"#/stock/{sym}",
                        "meta": meta,
                    }
                )
                _add_count(counts, "stock")
        finally:
            sconn.close()
    except Exception:
        pass

    # 2. Chef recipes
    try:
        from ..apps.chef import db as chef_db

        cconn = chef_db.get_chef_connection()
        try:
            rows = cconn.execute(
                """
                SELECT id, title, cuisine, category
                FROM chef_recipes
                WHERE LOWER(title) LIKE ? OR LOWER(cuisine) LIKE ?
                ORDER BY favorite DESC, cook_count DESC, id DESC
                LIMIT 5
                """,
                (like_q, like_q),
            ).fetchall()
            for r in rows:
                rid = int(r["id"])
                results.append(
                    {
                        "id": f"recipe:{rid}",
                        "kind": "recipe",
                        "app_id": "chef",
                        "title": str(r["title"] or ""),
                        "subtitle": " · ".join(p for p in (str(r["cuisine"] or ""), str(r["category"] or "")) if p) or "Recipe Vault",
                        "badge": "Chef",
                        "hash": f"#/chef/vault?recipe={rid}",
                        "meta": {"recipe_id": rid},
                    }
                )
                _add_count(counts, "recipe")
        finally:
            cconn.close()
    except Exception:
        pass

    # 3. Darkroom people & albums
    try:
        from ..apps.photos import db as photos_db

        pconn = photos_db.get_photos_connection()
        try:
            prows = pconn.execute(
                """
                SELECT id, name
                FROM photo_people
                WHERE hidden = 0 AND name != '' AND LOWER(name) LIKE ?
                ORDER BY name ASC
                LIMIT 4
                """,
                (like_q,),
            ).fetchall()
            for r in prows:
                pid = int(r["id"])
                results.append(
                    {
                        "id": f"person:{pid}",
                        "kind": "person",
                        "app_id": "photos",
                        "title": str(r["name"] or ""),
                        "subtitle": "Darkroom Person",
                        "badge": "Person",
                        "hash": "#/photos/explore",
                        "meta": {"person_id": pid},
                    }
                )
                _add_count(counts, "photo")

            arows = pconn.execute(
                """
                SELECT id, name, description
                FROM photo_albums
                WHERE LOWER(name) LIKE ? OR LOWER(description) LIKE ?
                ORDER BY updated_at DESC
                LIMIT 3
                """,
                (like_q, like_q),
            ).fetchall()
            for r in arows:
                aid = int(r["id"])
                results.append(
                    {
                        "id": f"album:{aid}",
                        "kind": "album",
                        "app_id": "photos",
                        "title": str(r["name"] or ""),
                        "subtitle": str(r["description"] or "Darkroom Album")[:80],
                        "badge": "Album",
                        "hash": "#/photos/explore",
                        "meta": {"album_id": aid},
                    }
                )
                _add_count(counts, "photo")
        finally:
            pconn.close()
    except Exception:
        pass

    # 4. Briefcase dossiers (sitroom_cases)
    try:
        rows = core_conn.execute(
            """
            SELECT id, title, theater, status
            FROM sitroom_cases
            WHERE LOWER(title) LIKE ? OR LOWER(summary) LIKE ? OR LOWER(theater) LIKE ?
            ORDER BY updated_at DESC
            LIMIT 5
            """,
            (like_q, like_q, like_q),
        ).fetchall()
        for r in rows:
            cid = int(r["id"])
            results.append(
                {
                    "id": f"dossier:{cid}",
                    "kind": "dossier",
                    "app_id": "sitroom",
                    "title": str(r["title"] or ""),
                    "subtitle": f"Briefcase Dossier · {r['theater'] or 'global'}",
                    "badge": str(r["status"] or "active"),
                    "hash": "#/sitroom/desk",
                    "meta": {"dossier_id": cid},
                }
            )
            _add_count(counts, "dossier")
    except Exception:
        pass

    # 5. Sidequest games (companion atlases + library)
    try:
        from ..apps.sidequest import db as sq_db

        qconn = sq_db.get_sidequest_connection()
        try:
            grows = qconn.execute(
                """
                SELECT id, name, world_name
                FROM sq_games
                WHERE LOWER(name) LIKE ? OR LOWER(world_name) LIKE ?
                LIMIT 3
                """,
                (like_q, like_q),
            ).fetchall()
            for r in grows:
                gid = str(r["id"] or "")
                results.append(
                    {
                        "id": f"sq_atlas:{gid}",
                        "kind": "game",
                        "app_id": "sidequest",
                        "title": str(r["name"] or ""),
                        "subtitle": str(r["world_name"] or "Interactive Atlas"),
                        "badge": "Atlas",
                        "hash": f"#/sidequest/game?game={gid}" if gid else "#/sidequest/map",
                        "meta": {"game_id": gid},
                    }
                )
                _add_count(counts, "game")

            lrows = qconn.execute(
                """
                SELECT id, title, status, playtime_forever_min
                FROM sq_library_games
                WHERE hidden = 0 AND LOWER(title) LIKE ?
                ORDER BY playtime_forever_min DESC
                LIMIT 4
                """,
                (like_q,),
            ).fetchall()
            for r in lrows:
                lid = int(r["id"])
                hrs = round(float(r["playtime_forever_min"] or 0) / 60.0, 1)
                results.append(
                    {
                        "id": f"sq_lib:{lid}",
                        "kind": "game",
                        "app_id": "sidequest",
                        "title": str(r["title"] or ""),
                        "subtitle": f"Steam Library · {hrs}h" if hrs > 0 else "Steam Library",
                        "badge": str(r["status"] or "owned"),
                        "hash": "#/sidequest/hub",
                        "meta": {"library_game_id": lid},
                    }
                )
                _add_count(counts, "game")
        finally:
            qconn.close()
    except Exception:
        pass

    # 6. Tube queue
    try:
        rows = core_conn.execute(
            """
            SELECT id, title, media_type, status, year
            FROM watchroom_queue
            WHERE LOWER(title) LIKE ?
            ORDER BY updated_at DESC
            LIMIT 4
            """,
            (like_q,),
        ).fetchall()
        for r in rows:
            wid = int(r["id"])
            yr = f" ({r['year']})" if r["year"] else ""
            results.append(
                {
                    "id": f"watch:{wid}",
                    "kind": "media",
                    "app_id": "watchroom",
                    "title": f"{r['title']}{yr}",
                    "subtitle": f"Tube · {str(r['media_type'] or 'title').title()}",
                    "badge": str(r["status"] or "queue"),
                    "hash": "#/watchroom/queue",
                    "meta": {"queue_id": wid},
                }
            )
            _add_count(counts, "media")
    except Exception:
        pass

    # 7. Wayfinder trips
    try:
        from ..apps.trips import db as trips_db

        tconn = trips_db.get_trips_connection()
        try:
            rows = tconn.execute(
                """
                SELECT id, name, destination_city, destination_state, status
                FROM trips
                WHERE LOWER(name) LIKE ? OR LOWER(destination_city) LIKE ? OR LOWER(destination_state) LIKE ?
                ORDER BY updated_at DESC
                LIMIT 4
                """,
                (like_q, like_q, like_q),
            ).fetchall()
            for r in rows:
                tid = int(r["id"])
                loc = ", ".join(p for p in (str(r["destination_city"] or ""), str(r["destination_state"] or "")) if p)
                results.append(
                    {
                        "id": f"trip:{tid}",
                        "kind": "trip",
                        "app_id": "trips",
                        "title": str(r["name"] or ""),
                        "subtitle": loc or "Wayfinder Trip",
                        "badge": str(r["status"] or "planned"),
                        "hash": "#/trips/itinerary",
                        "meta": {"trip_id": tid},
                    }
                )
                _add_count(counts, "trip")
        finally:
            tconn.close()
    except Exception:
        pass

    # 8. Clip Stash & Metis reminders
    try:
        for clip in clips_mod.list_clips(core_conn, query=q, archived=False, limit=4):
            results.append(
                {
                    "id": f"clip:{clip['id']}",
                    "kind": "clip",
                    "app_id": "metis",
                    "title": clip["title"],
                    "subtitle": clip["domain"] or clip["note"][:80] or "Clip Stash",
                    "badge": clip["suggested_app"],
                    "action": "open_clip",
                    "hash": "",
                    "meta": {"clip_id": clip["id"]},
                }
            )
            _add_count(counts, "clip")
    except Exception:
        pass

    try:
        rows = core_conn.execute(
            """
            SELECT id, title, due_at
            FROM metis_tasks
            WHERE status = 'open' AND (LOWER(title) LIKE ? OR LOWER(notes) LIKE ?)
            ORDER BY id DESC
            LIMIT 4
            """,
            (like_q, like_q),
        ).fetchall()
        for r in rows:
            tid = int(r["id"])
            results.append(
                {
                    "id": f"task:{tid}",
                    "kind": "task",
                    "app_id": "metis",
                    "title": str(r["title"] or ""),
                    "subtitle": str(r["due_at"] or "Open reminder"),
                    "badge": "Reminder",
                    "action": "open_tasks",
                    "hash": "",
                    "meta": {"task_id": tid},
                }
            )
            _add_count(counts, "task")
    except Exception:
        pass

    return {
        "query": q,
        "alpha_unlocked": alpha_unlocked,
        "results": results[:safe_limit],
        "counts": counts,
    }


def execute_quick_action(
    core_conn: sqlite3.Connection,
    action: str,
    payload: Dict[str, Any],
    *,
    alpha_unlocked: bool = True,
) -> Dict[str, Any]:
    act = (action or "").strip().lower()
    if act == "add_reminder":
        title = str(payload.get("title") or payload.get("text") or "").strip()
        if not title:
            raise ValueError("Reminder text is required.")
        due_at = payload.get("due_at")
        task = metis_db.create_task(
            core_conn,
            title=title,
            due_at=str(due_at) if due_at else None,
            source="command_palette",
        )
        return {"ok": True, "action": act, "message": f"Reminder saved: {task['title']}", "task": task}

    if act == "start_timer":
        try:
            minutes = float(payload.get("minutes") or 15)
        except (TypeError, ValueError):
            raise ValueError("Timer minutes must be a number.")
        minutes = max(0.5, min(240.0, minutes))
        label = str(payload.get("label") or "").strip()[:60]
        timer = metis_db.control_desk_timer(
            core_conn,
            action="start",
            minutes=minutes,
            label=label or f"{int(minutes) if minutes.is_integer() else minutes}m Timer",
            emit_ui_command=True,
        )
        return {
            "ok": True,
            "action": act,
            "message": f"Started timer ({timer.get('remaining_formatted', '')}).",
            "timer": timer,
        }

    if act == "quick_prices":
        if not alpha_unlocked:
            raise PermissionError("Alpha is locked. Unlock Alpha with your PIN first.")
        from .scheduler import execute_job_sync

        res = execute_job_sync("stocks_ticker_pulse", manual=True)
        status = str(res.get("status") or "ok")
        summary = str((res.get("telemetry") or {}).get("last_summary") or res.get("error") or status)
        return {"ok": status in ("ok", "deferred", "already_running"), "action": act, "message": summary}

    if act == "run_backup":
        include_catalogs = bool(payload.get("include_catalogs", False))
        snap = backup_vault.run_backup_snapshot(core_conn, include_catalogs=include_catalogs)
        return {
            "ok": True,
            "action": act,
            "message": f"Backup {snap['snapshot_id']} saved ({len(snap['files'])} DBs verified).",
            "snapshot": snap,
        }

    raise ValueError(f"Unsupported quick action '{action}'.")
