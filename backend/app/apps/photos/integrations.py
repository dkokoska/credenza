from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import socket
import sqlite3
from typing import Any, Dict, List, Optional

from PIL import Image
import segno

from ...apps.games.db import get_games_connection
from ...apps.trips.db import get_trips_connection
from ...apps.watchroom.firetv import _run_adb_shell, get_device_or_raise
from ...apps.watchroom.googletv import _run_connected_remote
from ...core.llm import call_gemini_multimodal_json, require_gemini_key
from .db import get_photos_connection, photos_thumbs_dir, resolve_photos_root, row_to_photo_item
from .geocoder import haversine_km
from .imaging import generate_thumbnails


def detect_lan_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.3)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname()) or "127.0.0.1"
        except Exception:
            return "127.0.0.1"


def make_qr_svg(url: str) -> str:
    qr = segno.make(url, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", xmldecl=False, scale=5, border=2, dark="#e2e8f0", light="#0f172a")
    return buf.getvalue().decode("utf-8")


def build_phone_drop_qr(port: int = 8080) -> Dict[str, Any]:
    lan_ip = detect_lan_ip()
    upload_url = f"http://{lan_ip}:{port}/#/photos/upload"
    tv_url = f"http://{lan_ip}:{port}/#/photos/tv?source=favorites"
    return {
        "lan_ip": lan_ip,
        "port": int(port),
        "upload_url": upload_url,
        "tv_url": tv_url,
        "upload_qr_svg": make_qr_svg(upload_url),
        "tv_qr_svg": make_qr_svg(tv_url),
    }


def match_photos_for_trip(trip_id: int, root: Optional[Path] = None) -> Dict[str, Any]:
    """Match Darkroom photos to a Wayfinder trip by date window or GPS proximity (<= 65km)."""
    tconn = get_trips_connection()
    try:
        trip = tconn.execute("SELECT * FROM trips WHERE id = ?", (int(trip_id),)).fetchone()
        if trip is None:
            raise LookupError(f"Trip #{trip_id} not found.")
        trip_name = str(trip["name"])
        dest_city = str(trip["destination_city"])
        start_date = str(trip["start_date"])
        end_date = str(trip["end_date"])
        dest_lat = float(trip["dest_lat"])
        dest_lon = float(trip["dest_lon"])
    finally:
        tconn.close()

    active_root = root if root is not None else resolve_photos_root()[0]
    pconn = get_photos_connection(active_root)
    try:
        rows = pconn.execute(
            "SELECT * FROM photos WHERE trashed = 0 ORDER BY captured_at ASC, id ASC"
        ).fetchall()
    finally:
        pconn.close()

    matched: List[Dict[str, Any]] = []
    by_day: Dict[str, List[Dict[str, Any]]] = {}
    start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()

    for r in rows:
        item = row_to_photo_item(r)
        cdate = item["captured_date"]
        in_dates = bool(start_date and end_date and start_date <= cdate <= end_date)
        near_dest = False
        if item["gps_lat"] is not None and item["gps_lon"] is not None:
            if haversine_km(float(item["gps_lat"]), float(item["gps_lon"]), dest_lat, dest_lon) <= 65.0:
                near_dest = True

        # Match if dates align (with GPS check only rejecting if far elsewhere) OR if explicitly shot at destination
        if in_dates or near_dest:
            matched.append(item)
            try:
                cur_d = datetime.strptime(cdate, "%Y-%m-%d").date()
                day_num = (cur_d - start_dt).days + 1
                day_key = f"Day {day_num} ({cdate})" if 1 <= day_num <= 21 else cdate
            except Exception:
                day_key = cdate or "Unassigned"
            by_day.setdefault(day_key, []).append(item)

    return {
        "trip_id": int(trip_id),
        "trip_name": trip_name,
        "destination_city": dest_city,
        "start_date": start_date,
        "end_date": end_date,
        "total_matches": len(matched),
        "items": matched,
        "by_day": by_day,
    }


def create_album_from_trip(trip_id: int, root: Optional[Path] = None) -> Dict[str, Any]:
    matches = match_photos_for_trip(trip_id, root=root)
    active_root = root if root is not None else resolve_photos_root()[0]
    pconn = get_photos_connection(active_root)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        alb_name = f"Trip: {matches['trip_name']} ({matches['start_date']})"
        existing = pconn.execute("SELECT id FROM photo_albums WHERE name = ?", (alb_name,)).fetchone()
        if existing is None:
            cur = pconn.execute(
                "INSERT INTO photo_albums (name, description, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (alb_name, f"Wayfinder scrapbook for {matches['destination_city']}", now_iso, now_iso),
            )
            album_id = int(cur.lastrowid)
        else:
            album_id = int(existing["id"])
        for idx, it in enumerate(matches["items"]):
            pconn.execute(
                "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, ?, ?)",
                (album_id, int(it["id"]), idx, now_iso),
            )
        pconn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, album_id))
        pconn.commit()
        return {"album_id": album_id, "name": alb_name, "matched": len(matches["items"])}
    finally:
        pconn.close()


def _encode_photo_data_url(root: Path, row: sqlite3.Row, max_dim: int = 720) -> tuple[str, bytes]:
    pid = int(row["id"])
    thumbs = photos_thumbs_dir(root)
    lg = thumbs / "lg" / f"{pid}.webp"
    if not lg.exists():
        src = root / str(row["rel_path"])
        if src.exists():
            generate_thumbnails(src, str(row["media_type"] or "photo"), thumbs, pid)
    with Image.open(lg) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=82)
        jpg = buf.getvalue()
    return f"data:image/jpeg;base64,{base64.b64encode(jpg).decode('ascii')}", jpg


def build_parlor_pack_from_photos(
    core_conn: sqlite3.Connection,
    root: Path,
    *,
    game_type: str = "trivia",
    title: str = "Family Photo Pack",
    album_id: Optional[int] = None,
    photo_ids: Optional[List[int]] = None,
    use_gemini: bool = False,
) -> Dict[str, Any]:
    """Create a playable 2-device Parlor Trivia or Picture Crossword pack from Darkroom photos."""
    gt = (game_type or "trivia").strip().lower()
    if gt not in ("trivia", "crossword"):
        raise ValueError("Darkroom Parlor packs support 'trivia' or 'crossword'.")

    pconn = get_photos_connection(root)
    try:
        if photo_ids:
            q_marks = ",".join("?" for _ in photo_ids[:16])
            rows = pconn.execute(
                f"SELECT * FROM photos WHERE trashed = 0 AND id IN ({q_marks}) ORDER BY captured_at DESC",
                [int(x) for x in photo_ids[:16]],
            ).fetchall()
        elif album_id is not None:
            rows = pconn.execute(
                """
                SELECT p.* FROM photos p
                JOIN photo_album_items ai ON ai.photo_id = p.id
                WHERE p.trashed = 0 AND ai.album_id = ?
                ORDER BY p.captured_at DESC
                LIMIT 12
                """,
                (int(album_id),),
            ).fetchall()
        else:
            rows = pconn.execute(
                """
                SELECT * FROM photos WHERE trashed = 0
                ORDER BY favorite DESC, rating DESC, captured_at DESC
                LIMIT 12
                """
            ).fetchall()

        if not rows:
            raise ValueError("Select at least one photo or album to generate a Parlor game pack.")

        clean_title = (title or "Family Photo Pack").strip()
        if gt == "trivia":
            questions: List[Dict[str, Any]] = []
            distinct_locs = list({str(r["location_label"] or "Home Studio") for r in rows})
            fallback_locs = ["New York, NY", "Chicago, IL", "Paris, France", "San Francisco, CA", "Tokyo, Japan"]
            for loc in fallback_locs:
                if loc not in distinct_locs:
                    distinct_locs.append(loc)

            for r in rows[:8]:
                loc = str(r["location_label"] or "").strip() or "Studio Archive"
                year = str(r["year_month"] or "2026")[:4]
                caption = str(r["ai_caption"] or r["notes"] or r["filename"]).strip()
                data_url, jpg = _encode_photo_data_url(root, r, max_dim=720)

                if use_gemini:
                    try:
                        api_key = require_gemini_key(core_conn)
                        g_res = call_gemini_multimodal_json(
                            api_key,
                            f"Look at this photo (location={loc}, year={year}). Return JSON with 1 fun trivia question, 4 plausible options, correct_index (0-3), and a 1-sentence fun_fact.",
                            "image/jpeg",
                            jpg,
                            temperature=0.35,
                        )
                        if g_res.get("question") and isinstance(g_res.get("options"), list) and len(g_res["options"]) == 4:
                            questions.append(
                                {
                                    "category": "family_photos",
                                    "question": str(g_res["question"]),
                                    "options": [str(o) for o in g_res["options"]],
                                    "correct_index": int(g_res.get("correct_index") or 0) % 4,
                                    "fun_fact": str(g_res.get("fun_fact") or caption),
                                    "image_data_url": data_url,
                                }
                            )
                            continue
                    except Exception:
                        pass

                distractors = [d for d in distinct_locs if d != loc][:3]
                while len(distractors) < 3:
                    distractors.append(f"Trip #{len(distractors) + 2}")
                opts = [loc] + distractors[:3]
                questions.append(
                    {
                        "category": "family_photos",
                        "question": f"Where was '{caption[:52]}' captured ({r['captured_date']})?",
                        "options": opts,
                        "correct_index": 0,
                        "fun_fact": f"Shot in {year} ({r['camera_model'] or 'Darkroom Archive'}).",
                        "image_data_url": data_url,
                    }
                )

            puzzle = {
                "title": f"📷 {clean_title}",
                "category": clean_title,
                "questions": questions,
                "image_data_url": questions[0]["image_data_url"] if questions else "",
            }
            launch_hash = "#/games/trivia"
            item_cnt = len(questions)
        else:
            # Picture Crossword: derive visual words + image banner from hero photo
            from ...apps.games.puzzles import build_crossword_from_clue_list

            hero_url, _ = _encode_photo_data_url(root, rows[0], max_dim=720)
            clues_in = [
                ("CAMERA", "Captures every light-filled moment in Darkroom"),
                ("MEMORY", "Preserved snapshot from the archive"),
                ("ALBUM", "Curated collection of favorite shots"),
                ("LENS", "Glass optics that frame the scene"),
                ("FRAME", "Companion screen showcase border"),
                ("COLOR", "Extracted visual palette swatch"),
            ]
            # Mix in photo tags/scenes when clean A-Z words exist
            for r in rows[:6]:
                for raw_w in [r["ai_scene"]] + json.loads(str(r["ai_tags_json"] or "[]")):
                    clean_w = "".join(ch for ch in str(raw_w).upper() if "A" <= ch <= "Z")
                    if 4 <= len(clean_w) <= 8 and all(w[0] != clean_w for w in clues_in):
                        clues_in.insert(0, (clean_w, f"Seen in photo {r['filename']} ({r['captured_date']})"))
                        break

            puzzle = build_crossword_from_clue_list(f"📷 {clean_title}", clean_title, clues_in[:10], grid_size=9, size_label="mini")
            puzzle["image_data_url"] = hero_url
            launch_hash = "#/games/crossword"
            item_cnt = len(rows)

        gconn = get_games_connection()
        try:
            now_iso = datetime.now(timezone.utc).isoformat()
            cur = gconn.execute(
                """
                INSERT INTO custom_puzzles (game_type, theme, title, puzzle_json, source, created_at)
                VALUES (?, ?, ?, ?, 'darkroom', ?)
                """,
                (gt, clean_title, puzzle["title"], json.dumps(puzzle), now_iso),
            )
            gconn.commit()
            pid = int(cur.lastrowid)
        finally:
            gconn.close()

        return {
            "puzzle_id": pid,
            "game_type": gt,
            "title": str(puzzle["title"]),
            "item_count": item_cnt,
            "launch_hash": launch_hash,
        }
    finally:
        pconn.close()


async def cast_slideshow_to_tv(
    core_conn: sqlite3.Connection,
    *,
    device_id: int,
    source: str = "favorites",
    port: int = 8080,
) -> Dict[str, Any]:
    dev = get_device_or_raise(core_conn, int(device_id))
    lan_ip = detect_lan_ip()
    clean_src = (source or "favorites").strip()
    tv_url = f"http://{lan_ip}:{int(port)}/#/photos/tv?source={clean_src}"
    if dev["device_type"] == "googletv":
        await _run_connected_remote(core_conn, int(device_id), lambda r: r.send_launch_app_command(tv_url))
        return {
            "ok": True,
            "message": f"Cast Darkroom ambient gallery ({clean_src}) to Google TV Streamer.",
            "tv_url": tv_url,
        }

    cmd = f'am start -a android.intent.action.VIEW -d "{tv_url}"'
    _run_adb_shell(core_conn, int(device_id), [cmd])
    return {
        "ok": True,
        "message": f"Cast Darkroom ambient gallery ({clean_src}) to Fire TV ({dev['name']}).",
        "tv_url": tv_url,
    }
