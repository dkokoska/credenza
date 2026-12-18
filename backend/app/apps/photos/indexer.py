from __future__ import annotations

import concurrent.futures
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .db import (
    get_photos_auto_trash_on_scan,
    get_photos_connection,
    init_photos_db,
    photos_thumbs_dir,
    resolve_photos_root,
    row_to_photo_item,
    sync_photo_fts,
    trash_photo_by_id,
)
from .geocoder import reverse_geocode_offline
from .imaging import classify_media_type, extract_exif_metadata, generate_thumbnails, render_thumbnails_to_bytes
from .quality import classify_auto_trash_candidate

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_filename(name: str) -> str:
    base = Path(name or "photo.jpg").name
    stem = _SAFE_NAME_RE.sub("_", Path(base).stem).strip("._-") or "photo"
    ext = Path(base).suffix.lower() or ".jpg"
    return f"{stem[:80]}{ext}"


def compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_iso_dt_fields(iso_str: str) -> Tuple[str, str, str, str]:
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        dt = datetime.now(timezone.utc)
    iso = dt.isoformat()
    return iso, dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m"), dt.strftime("%m-%d")


_DT_FULL_RE = re.compile(
    r"(?<!\d)(19[7-9]\d|20[0-4]\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])[-_ T.]?([01]\d|2[0-3])[-_.]?([0-5]\d)[-_.]?([0-5]\d)"
)
_DT_DATE_SEP_RE = re.compile(
    r"(?<!\d)(19[7-9]\d|20[0-4]\d)[-_./](0[1-9]|1[0-2])[-_./](0[1-9]|[12]\d|3[01])(?!\d)"
)
_DT_DATE_COMPACT_RE = re.compile(
    r"(?<!\d)(19[7-9]\d|20[0-4]\d)(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)"
)
_DT_YM_RE = re.compile(r"(?<!\d)(19[7-9]\d|20[0-4]\d)[-_/](0[1-9]|1[0-2])(?!\d)")


def infer_datetime_from_path(rel_path: str, filename: str = "") -> Optional[str]:
    """Infer an ISO UTC timestamp from camera filename or parent folder names."""
    for target in (filename or "", rel_path or ""):
        if not target:
            continue
        m = _DT_FULL_RE.search(target)
        if m:
            try:
                y, mo, d, h, mi, s = (int(g) for g in m.groups())
                return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).isoformat()
            except ValueError:
                pass
        m = _DT_DATE_SEP_RE.search(target)
        if m:
            try:
                y, mo, d = (int(g) for g in m.groups())
                return datetime(y, mo, d, 12, 0, 0, tzinfo=timezone.utc).isoformat()
            except ValueError:
                pass
        m = _DT_DATE_COMPACT_RE.search(target)
        if m:
            try:
                y, mo, d = (int(g) for g in m.groups())
                return datetime(y, mo, d, 12, 0, 0, tzinfo=timezone.utc).isoformat()
            except ValueError:
                pass
        m = _DT_YM_RE.search(target)
        if m:
            try:
                y, mo = (int(g) for g in m.groups())
                return datetime(y, mo, 1, 12, 0, 0, tzinfo=timezone.utc).isoformat()
            except ValueError:
                pass
    return None


def _index_single_file(
    conn: sqlite3.Connection,
    root: Path,
    file_path: Path,
    *,
    rel_path: Optional[str] = None,
    captured_override: Optional[str] = None,
    gps_override: Optional[Tuple[float, float]] = None,
    notes_override: Optional[str] = None,
    favorite_override: Optional[bool] = None,
    parent_id: Optional[int] = None,
    ai_interaction_id: str = "",
    force_rehash: bool = False,
) -> Tuple[int, str]:
    """Insert or update a media file in photos.db. Returns (photo_id, status: 'added'|'updated'|'unchanged')."""
    ext = file_path.suffix.lower()
    media_type = classify_media_type(ext)
    if not media_type:
        raise ValueError(f"Unsupported media extension: {ext}")

    rel = rel_path or file_path.relative_to(root).as_posix()
    stat = file_path.stat()
    file_size = int(stat.st_size)
    file_mtime = round(float(stat.st_mtime), 2)

    existing = conn.execute(
        "SELECT * FROM photos WHERE rel_path = ? COLLATE NOCASE" if os.name == "nt" else "SELECT * FROM photos WHERE rel_path = ?",
        (rel,),
    ).fetchone()
    if (
        existing is not None
        and not force_rehash
        and int(existing["trashed"] or 0) == 0
        and int(existing["file_size"] or 0) == file_size
        and abs(float(existing["file_mtime"] or 0.0) - file_mtime) < 0.05
    ):
        return int(existing["id"]), "unchanged"

    sha = compute_file_sha256(file_path)
    exif = extract_exif_metadata(file_path, media_type)

    raw_captured = captured_override or exif.get("captured_at")
    if not raw_captured:
        raw_captured = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    captured_at, captured_date, year_month, month_day = _parse_iso_dt_fields(raw_captured)

    gps_lat = exif.get("gps_lat")
    gps_lon = exif.get("gps_lon")
    location_label = exif.get("location_label") or ""
    if gps_override is not None:
        glat, glon = gps_override
        if abs(glat) > 1e-5 or abs(glon) > 1e-5:
            gps_lat = round(float(glat), 6)
            gps_lon = round(float(glon), 6)
            location_label = reverse_geocode_offline(gps_lat, gps_lon)

    parent_rel = Path(rel).parent.as_posix()
    folder_rel = "" if parent_rel in (".", "") else parent_rel
    now_iso = datetime.now(timezone.utc).isoformat()
    thumbs_dir = photos_thumbs_dir(root)

    if existing is None:
        cur = conn.execute(
            """
            INSERT INTO photos (
                rel_path, filename, ext, media_type, folder_rel, sha256,
                file_size, file_mtime, captured_at, captured_date, year_month, month_day,
                camera_make, camera_model, lens_model, focal_length_mm, aperture, shutter_speed, iso,
                gps_lat, gps_lon, location_label, notes, favorite, parent_id, ai_interaction_id,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rel,
                file_path.name,
                ext,
                media_type,
                folder_rel,
                sha,
                file_size,
                file_mtime,
                captured_at,
                captured_date,
                year_month,
                month_day,
                exif.get("camera_make", ""),
                exif.get("camera_model", ""),
                exif.get("lens_model", ""),
                exif.get("focal_length_mm"),
                exif.get("aperture"),
                exif.get("shutter_speed", ""),
                exif.get("iso"),
                gps_lat,
                gps_lon,
                location_label,
                notes_override or "",
                1 if favorite_override else 0,
                parent_id,
                ai_interaction_id or "",
                now_iso,
                now_iso,
            ),
        )
        photo_id = int(cur.lastrowid)
        recipe = None
        status = "added"
    else:
        photo_id = int(existing["id"])
        try:
            recipe = json.loads(str(existing["edit_recipe_json"] or "{}"))
        except Exception:
            recipe = None
        conn.execute(
            """
            UPDATE photos SET
                rel_path = ?, filename = ?, ext = ?, media_type = ?, folder_rel = ?, sha256 = ?,
                file_size = ?, file_mtime = ?, captured_at = ?, captured_date = ?, year_month = ?, month_day = ?,
                camera_make = COALESCE(NULLIF(?, ''), camera_make),
                camera_model = COALESCE(NULLIF(?, ''), camera_model),
                lens_model = COALESCE(NULLIF(?, ''), lens_model),
                focal_length_mm = COALESCE(?, focal_length_mm),
                aperture = COALESCE(?, aperture),
                shutter_speed = COALESCE(NULLIF(?, ''), shutter_speed),
                iso = COALESCE(?, iso),
                gps_lat = COALESCE(?, gps_lat),
                gps_lon = COALESCE(?, gps_lon),
                location_label = COALESCE(NULLIF(?, ''), location_label),
                trashed = 0,
                updated_at = ?
            WHERE id = ?
            """,
            (
                rel,
                file_path.name,
                ext,
                media_type,
                folder_rel,
                sha,
                file_size,
                file_mtime,
                captured_at,
                captured_date,
                year_month,
                month_day,
                exif.get("camera_make", ""),
                exif.get("camera_model", ""),
                exif.get("lens_model", ""),
                exif.get("focal_length_mm"),
                exif.get("aperture"),
                exif.get("shutter_speed", ""),
                exif.get("iso"),
                gps_lat,
                gps_lon,
                location_label,
                now_iso,
                photo_id,
            ),
        )
        status = "updated"

    w, h, dur_sec, dhash, sharpness, palette = generate_thumbnails(
        file_path,
        media_type,
        thumbs_dir,
        photo_id,
        recipe=recipe if recipe else None,
    )
    conn.execute(
        """
        UPDATE photos
        SET width = ?, height = ?, duration_sec = ?, dhash = ?, sharpness = ?, palette_json = ?, updated_at = ?
        WHERE id = ?
        """,
        (w, h, dur_sec, dhash, sharpness, json.dumps(palette), now_iso, photo_id),
    )
    sync_photo_fts(conn, photo_id)
    return photo_id, status


def _purge_photo_index_and_thumbs(
    conn: sqlite3.Connection,
    thumbs_dir: Path,
    photo_id: int,
) -> None:
    """Remove DB index, FTS entry, album references, and cached WebP thumbnails for a deleted source file."""
    for sub in ("sm", "lg"):
        tp = thumbs_dir / sub / f"{photo_id}.webp"
        try:
            tp.unlink(missing_ok=True)
        except OSError:
            pass
    conn.execute("DELETE FROM photo_album_items WHERE photo_id = ?", (photo_id,))
    conn.execute("UPDATE photo_albums SET cover_photo_id = NULL WHERE cover_photo_id = ?", (photo_id,))
    conn.execute("UPDATE photos SET parent_id = NULL WHERE parent_id = ?", (photo_id,))
    conn.execute("DELETE FROM photos_fts WHERE rowid = ?", (photo_id,))
    conn.execute("DELETE FROM photos WHERE id = ?", (photo_id,))


_SCAN_EXEC_LOCK = threading.Lock()
_SCAN_STATE_LOCK = threading.Lock()
_SCAN_PROGRESS: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "total_candidates": 0,
    "processed": 0,
    "scanned": 0,
    "added": 0,
    "updated": 0,
    "moved": 0,
    "unchanged": 0,
    "removed": 0,
    "auto_trashed": 0,
    "orphan_thumbs_removed": 0,
    "total": 0,
    "eta_sec": None,
    "started_at": None,
    "finished_at": None,
    "last_error": "",
}


def get_scan_progress() -> Dict[str, Any]:
    with _SCAN_STATE_LOCK:
        return dict(_SCAN_PROGRESS)


def _update_scan_progress(**kwargs: Any) -> None:
    with _SCAN_STATE_LOCK:
        _SCAN_PROGRESS.update(kwargs)


def _prepare_media_worker(
    item: Tuple[Path, str, str, Optional[Dict[str, Any]]],
) -> Dict[str, Any]:
    """Thread-safe decode/hash/thumbnail worker with zero SQLite access."""
    fpath, rel, media_type, existing_info = item
    stat = fpath.stat()
    file_size = int(stat.st_size)
    file_mtime = round(float(stat.st_mtime), 2)
    sha = compute_file_sha256(fpath)
    exif = extract_exif_metadata(fpath, media_type)

    raw_captured = exif.get("captured_at")
    if not raw_captured:
        raw_captured = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
    captured_at, captured_date, year_month, month_day = _parse_iso_dt_fields(raw_captured)

    recipe = None
    if existing_info and existing_info.get("edit_recipe_json"):
        try:
            parsed = json.loads(str(existing_info["edit_recipe_json"] or "{}"))
            if isinstance(parsed, dict) and parsed:
                recipe = parsed
        except Exception:
            recipe = None

    w, h, dur_sec, dhash, sharpness, palette, sm_bytes, lg_bytes = render_thumbnails_to_bytes(
        fpath,
        media_type,
        recipe=recipe,
    )
    parent_rel = Path(rel).parent.as_posix()
    folder_rel = "" if parent_rel in (".", "") else parent_rel

    return {
        "fpath": fpath,
        "rel": rel,
        "filename": fpath.name,
        "ext": fpath.suffix.lower(),
        "media_type": media_type,
        "folder_rel": folder_rel,
        "sha": sha,
        "file_size": file_size,
        "file_mtime": file_mtime,
        "captured_at": captured_at,
        "captured_date": captured_date,
        "year_month": year_month,
        "month_day": month_day,
        "exif": exif,
        "w": w,
        "h": h,
        "dur_sec": dur_sec,
        "dhash": dhash,
        "sharpness": sharpness,
        "palette": palette,
        "sm_bytes": sm_bytes,
        "lg_bytes": lg_bytes,
        "existing_info": existing_info,
    }


def _write_thumb_pair(thumbs_dir: Path, photo_id: int, sm_bytes: bytes, lg_bytes: bytes) -> None:
    sm_dir = thumbs_dir / "sm"
    lg_dir = thumbs_dir / "lg"
    sm_dir.mkdir(parents=True, exist_ok=True)
    lg_dir.mkdir(parents=True, exist_ok=True)
    (lg_dir / f"{photo_id}.webp").write_bytes(lg_bytes)
    (sm_dir / f"{photo_id}.webp").write_bytes(sm_bytes)


def start_background_scan(root: Optional[Path] = None, force_rehash: bool = False) -> Dict[str, Any]:
    """Launch scan_photos_library asynchronously if not already running."""
    with _SCAN_STATE_LOCK:
        if _SCAN_PROGRESS.get("running"):
            return {"ok": True, "already_running": True, **dict(_SCAN_PROGRESS)}
        target_root = root if root is not None else init_photos_db()
        _SCAN_PROGRESS.update(
            {
                "running": True,
                "phase": "walking",
                "total_candidates": 0,
                "processed": 0,
                "scanned": 0,
                "added": 0,
                "updated": 0,
                "moved": 0,
                "unchanged": 0,
                "removed": 0,
                "auto_trashed": 0,
                "orphan_thumbs_removed": 0,
                "total": int(_SCAN_PROGRESS.get("total") or 0),
                "eta_sec": None,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None,
                "last_error": "",
            }
        )
        snapshot = dict(_SCAN_PROGRESS)

    def _runner() -> None:
        try:
            scan_photos_library(target_root, force_rehash=force_rehash, _from_bg_launcher=True)
        except Exception as exc:
            _update_scan_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )

    t = threading.Thread(target=_runner, name="darkroom-vault-scan", daemon=True)
    t.start()
    return {"ok": True, "started": True, **snapshot}


def scan_photos_library(
    root: Optional[Path] = None,
    force_rehash: bool = False,
    *,
    _from_bg_launcher: bool = False,
) -> Dict[str, Any]:
    """Incrementally walk the active photos vault with multi-core thumbnailing, SHA-256 move-tracking, and pruning."""
    active_root = root if root is not None else init_photos_db()
    with _SCAN_EXEC_LOCK:
        t0 = time.monotonic()
        if not _from_bg_launcher:
            _update_scan_progress(
                running=True,
                phase="walking",
                total_candidates=0,
                processed=0,
                scanned=0,
                added=0,
                updated=0,
                moved=0,
                unchanged=0,
                removed=0,
                auto_trashed=0,
                orphan_thumbs_removed=0,
                eta_sec=None,
                started_at=datetime.now(timezone.utc).isoformat(),
                finished_at=None,
                last_error="",
            )

        conn = get_photos_connection(active_root)
        thumbs_dir = photos_thumbs_dir(active_root)
        is_nt = os.name == "nt"
        scanned = 0
        added = 0
        updated = 0
        moved = 0
        unchanged = 0
        removed = 0
        auto_trashed = 0
        orphan_thumbs_removed = 0
        seen_ids: set[int] = set()
        newly_added_photo_ids: List[int] = []

        try:
            pre_rows = conn.execute(
                "SELECT id, rel_path, sha256, file_size, file_mtime, trashed, has_edits, edit_recipe_json FROM photos"
            ).fetchall()
            existing_by_norm: Dict[str, sqlite3.Row] = {
                (str(r["rel_path"]).lower() if is_nt else str(r["rel_path"])): r
                for r in pre_rows
            }

            work_items: List[Tuple[Path, str, str, Optional[Dict[str, Any]]]] = []
            work_norm_rels: set[str] = set()

            for dirpath, dirnames, filenames in os.walk(active_root):
                # Prune .credenza and hidden directories cleanly
                dirnames[:] = [
                    d
                    for d in sorted(dirnames)
                    if d != ".credenza" and not d.startswith(".")
                ]
                for fname in sorted(filenames):
                    if fname.startswith("."):
                        continue
                    fpath = Path(dirpath) / fname
                    media_type = classify_media_type(fpath.suffix.lower())
                    if media_type is None:
                        continue
                    rel = fpath.relative_to(active_root).as_posix()
                    norm_rel = rel.lower() if is_nt else rel
                    scanned += 1

                    ex = existing_by_norm.get(norm_rel)
                    if not force_rehash and ex is not None:
                        eid = int(ex["id"])
                        try:
                            st_stat = fpath.stat()
                            if (
                                int(ex["trashed"] or 0) == 0
                                and int(ex["file_size"] or 0) == int(st_stat.st_size)
                                and abs(float(ex["file_mtime"] or 0.0) - round(float(st_stat.st_mtime), 2)) < 0.05
                                and (thumbs_dir / "sm" / f"{eid}.webp").exists()
                            ):
                                seen_ids.add(eid)
                                unchanged += 1
                                if str(ex["rel_path"]) != rel:
                                    parent_rel = Path(rel).parent.as_posix()
                                    folder_rel = "" if parent_rel in (".", "") else parent_rel
                                    conn.execute(
                                        "UPDATE photos SET rel_path = ?, filename = ?, folder_rel = ? WHERE id = ?",
                                        (rel, fpath.name, folder_rel, eid),
                                    )
                                    sync_photo_fts(conn, eid)
                                continue
                        except OSError:
                            continue

                    ex_dict = (
                        {
                            "id": int(ex["id"]),
                            "edit_recipe_json": str(ex["edit_recipe_json"] or "{}"),
                        }
                        if ex is not None
                        else None
                    )
                    work_items.append((fpath, rel, media_type, ex_dict))
                    work_norm_rels.add(norm_rel)

            # Build SHA-256 move-tracking pool from active DB rows whose path disappeared
            missing_by_sha: Dict[str, List[sqlite3.Row]] = {}
            for r in pre_rows:
                if int(r["trashed"] or 0) != 0:
                    continue
                rid = int(r["id"])
                if rid in seen_ids:
                    continue
                r_norm = str(r["rel_path"]).lower() if is_nt else str(r["rel_path"])
                if r_norm in work_norm_rels:
                    continue
                sha_val = str(r["sha256"] or "").strip()
                if sha_val:
                    missing_by_sha.setdefault(sha_val, []).append(r)

            total_candidates = len(work_items)
            _update_scan_progress(
                phase="indexing" if total_candidates > 0 else "pruning",
                scanned=scanned,
                unchanged=unchanged,
                total_candidates=total_candidates,
                processed=0,
            )

            processed = 0
            idx_t0 = time.monotonic()

            def _apply_worker_result(res: Dict[str, Any]) -> None:
                nonlocal added, updated, moved, processed
                now_iso = datetime.now(timezone.utc).isoformat()
                ex_info = res["existing_info"]
                exif = res["exif"]
                sha = res["sha"]

                if ex_info is not None:
                    photo_id = int(ex_info["id"])
                    conn.execute(
                        """
                        UPDATE photos SET
                            rel_path = ?, filename = ?, ext = ?, media_type = ?, folder_rel = ?, sha256 = ?,
                            file_size = ?, file_mtime = ?, captured_at = ?, captured_date = ?, year_month = ?, month_day = ?,
                            camera_make = COALESCE(NULLIF(?, ''), camera_make),
                            camera_model = COALESCE(NULLIF(?, ''), camera_model),
                            lens_model = COALESCE(NULLIF(?, ''), lens_model),
                            focal_length_mm = COALESCE(?, focal_length_mm),
                            aperture = COALESCE(?, aperture),
                            shutter_speed = COALESCE(NULLIF(?, ''), shutter_speed),
                            iso = COALESCE(?, iso),
                            gps_lat = COALESCE(?, gps_lat),
                            gps_lon = COALESCE(?, gps_lon),
                            location_label = COALESCE(NULLIF(?, ''), location_label),
                            width = ?, height = ?, duration_sec = ?, dhash = ?, sharpness = ?, palette_json = ?,
                            trashed = 0, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            res["rel"],
                            res["filename"],
                            res["ext"],
                            res["media_type"],
                            res["folder_rel"],
                            sha,
                            res["file_size"],
                            res["file_mtime"],
                            res["captured_at"],
                            res["captured_date"],
                            res["year_month"],
                            res["month_day"],
                            exif.get("camera_make", ""),
                            exif.get("camera_model", ""),
                            exif.get("lens_model", ""),
                            exif.get("focal_length_mm"),
                            exif.get("aperture"),
                            exif.get("shutter_speed", ""),
                            exif.get("iso"),
                            exif.get("gps_lat"),
                            exif.get("gps_lon"),
                            exif.get("location_label") or "",
                            res["w"],
                            res["h"],
                            res["dur_sec"],
                            res["dhash"],
                            res["sharpness"],
                            json.dumps(res["palette"]),
                            now_iso,
                            photo_id,
                        ),
                    )
                    _write_thumb_pair(thumbs_dir, photo_id, res["sm_bytes"], res["lg_bytes"])
                    sync_photo_fts(conn, photo_id)
                    seen_ids.add(photo_id)
                    updated += 1
                elif sha in missing_by_sha and missing_by_sha[sha]:
                    moved_row = missing_by_sha[sha].pop(0)
                    photo_id = int(moved_row["id"])
                    conn.execute(
                        """
                        UPDATE photos SET
                            rel_path = ?, filename = ?, folder_rel = ?, file_size = ?, file_mtime = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            res["rel"],
                            res["filename"],
                            res["folder_rel"],
                            res["file_size"],
                            res["file_mtime"],
                            now_iso,
                            photo_id,
                        ),
                    )
                    has_edits = int(moved_row["has_edits"] or 0) == 1
                    sm_exists = (thumbs_dir / "sm" / f"{photo_id}.webp").exists()
                    if not has_edits or not sm_exists:
                        _write_thumb_pair(thumbs_dir, photo_id, res["sm_bytes"], res["lg_bytes"])
                    sync_photo_fts(conn, photo_id)
                    seen_ids.add(photo_id)
                    moved += 1
                else:
                    cur = conn.execute(
                        """
                        INSERT INTO photos (
                            rel_path, filename, ext, media_type, folder_rel, sha256,
                            file_size, file_mtime, captured_at, captured_date, year_month, month_day,
                            camera_make, camera_model, lens_model, focal_length_mm, aperture, shutter_speed, iso,
                            gps_lat, gps_lon, location_label, width, height, duration_sec, dhash, sharpness, palette_json,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            res["rel"],
                            res["filename"],
                            res["ext"],
                            res["media_type"],
                            res["folder_rel"],
                            sha,
                            res["file_size"],
                            res["file_mtime"],
                            res["captured_at"],
                            res["captured_date"],
                            res["year_month"],
                            res["month_day"],
                            exif.get("camera_make", ""),
                            exif.get("camera_model", ""),
                            exif.get("lens_model", ""),
                            exif.get("focal_length_mm"),
                            exif.get("aperture"),
                            exif.get("shutter_speed", ""),
                            exif.get("iso"),
                            exif.get("gps_lat"),
                            exif.get("gps_lon"),
                            exif.get("location_label") or "",
                            res["w"],
                            res["h"],
                            res["dur_sec"],
                            res["dhash"],
                            res["sharpness"],
                            json.dumps(res["palette"]),
                            now_iso,
                            now_iso,
                        ),
                    )
                    photo_id = int(cur.lastrowid)
                    _write_thumb_pair(thumbs_dir, photo_id, res["sm_bytes"], res["lg_bytes"])
                    sync_photo_fts(conn, photo_id)
                    seen_ids.add(photo_id)
                    if res["media_type"] == "photo":
                        newly_added_photo_ids.append(photo_id)
                    added += 1

                processed += 1
                elapsed = max(0.05, time.monotonic() - idx_t0)
                rate = processed / elapsed
                eta = round((total_candidates - processed) / rate, 1) if rate > 0 and processed < total_candidates else 0.0
                _update_scan_progress(
                    processed=processed,
                    added=added,
                    updated=updated,
                    moved=moved,
                    eta_sec=eta,
                )
                if processed % 100 == 0:
                    conn.commit()

            if total_candidates == 1:
                try:
                    _apply_worker_result(_prepare_media_worker(work_items[0]))
                except Exception:
                    processed += 1
            elif total_candidates > 1:
                workers = min(8, total_candidates, max(2, os.cpu_count() or 4))
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                    for idx_start in range(0, total_candidates, 64):
                        chunk = work_items[idx_start : idx_start + 64]
                        futures = [pool.submit(_prepare_media_worker, it) for it in chunk]
                        for fut in futures:
                            try:
                                res = fut.result()
                                _apply_worker_result(res)
                            except Exception:
                                processed += 1

            _update_scan_progress(phase="pruning", eta_sec=0.0)

            # Purge rows whose on-disk source (or .trash archive file) no longer exists
            for r in pre_rows:
                pid = int(r["id"])
                is_trashed = int(r["trashed"] or 0) == 1
                if not is_trashed:
                    if pid not in seen_ids:
                        _purge_photo_index_and_thumbs(conn, thumbs_dir, pid)
                        removed += 1
                else:
                    trash_path = active_root / str(r["rel_path"])
                    if not trash_path.exists():
                        _purge_photo_index_and_thumbs(conn, thumbs_dir, pid)
                        removed += 1

            # Sweep orphan .webp thumbnails that no longer map to any DB row
            valid_ids = {int(r[0]) for r in conn.execute("SELECT id FROM photos").fetchall()}
            for sub in ("sm", "lg"):
                sub_dir = thumbs_dir / sub
                if sub_dir.exists():
                    for wp in sub_dir.glob("*.webp"):
                        if wp.stem.isdigit() and int(wp.stem) not in valid_ids:
                            try:
                                wp.unlink(missing_ok=True)
                                orphan_thumbs_removed += 1
                            except OSError:
                                pass

            # Optional opt-in auto-trash for newly added blank / severely blurred photos
            if newly_added_photo_ids and get_photos_auto_trash_on_scan():
                for chunk_start in range(0, len(newly_added_photo_ids), 200):
                    id_chunk = newly_added_photo_ids[chunk_start : chunk_start + 200]
                    ph = ",".join("?" for _ in id_chunk)
                    added_rows = conn.execute(
                        f"SELECT * FROM photos WHERE id IN ({ph})",
                        id_chunk,
                    ).fetchall()
                    for ar in added_rows:
                        cand = classify_auto_trash_candidate(ar, include_ai_blur=False)
                        if cand is not None:
                            if trash_photo_by_id(conn, active_root, int(ar["id"]), reason=cand[0]):
                                auto_trashed += 1

            conn.commit()
            total = int(conn.execute("SELECT COUNT(*) FROM photos WHERE trashed = 0").fetchone()[0])
            result = {
                "scanned": scanned,
                "added": added,
                "updated": updated,
                "moved": moved,
                "unchanged": unchanged,
                "removed": removed,
                "auto_trashed": auto_trashed,
                "orphan_thumbs_removed": orphan_thumbs_removed,
                "total": total,
                "newly_added_photo_ids": list(newly_added_photo_ids),
            }
            _update_scan_progress(
                running=False,
                phase="done",
                processed=total_candidates,
                removed=removed,
                auto_trashed=auto_trashed,
                orphan_thumbs_removed=orphan_thumbs_removed,
                total=total,
                eta_sec=0.0,
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            return result
        except Exception as exc:
            _update_scan_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            raise
        finally:
            conn.close()


def _link_to_album(conn: sqlite3.Connection, album_id: Optional[int], photo_id: int) -> None:
    if album_id is None:
        return
    now_iso = datetime.now(timezone.utc).isoformat()
    exists = conn.execute("SELECT id FROM photo_albums WHERE id = ?", (album_id,)).fetchone()
    if exists is None:
        return
    conn.execute(
        "INSERT OR IGNORE INTO photo_album_items (album_id, photo_id, sort_order, added_at) VALUES (?, ?, 0, ?)",
        (album_id, photo_id, now_iso),
    )
    conn.execute("UPDATE photo_albums SET updated_at = ? WHERE id = ?", (now_iso, album_id))


def ingest_uploaded_file(
    root: Path,
    filename: str,
    data: bytes,
    *,
    captured_override: Optional[str] = None,
    gps_override: Optional[Tuple[float, float]] = None,
    notes: str = "",
    favorite: bool = False,
    album_id: Optional[int] = None,
    parent_id: Optional[int] = None,
    ai_interaction_id: str = "",
    target_subdir: Optional[str] = None,
) -> Dict[str, Any]:
    """Ingest uploaded bytes into YYYY/YYYY-MM (or target_subdir), skipping exact SHA-256 duplicates."""
    ext = Path(filename or "upload.jpg").suffix.lower()
    if classify_media_type(ext) is None:
        raise ValueError(f"Unsupported file format: {ext}")
    if not data:
        raise ValueError("Uploaded file is empty.")

    sha = compute_bytes_sha256(data)
    conn = get_photos_connection(root)
    try:
        dup = conn.execute(
            "SELECT * FROM photos WHERE sha256 = ? AND trashed = 0 LIMIT 1",
            (sha,),
        ).fetchone()
        if dup is not None and parent_id is None:
            _link_to_album(conn, album_id, int(dup["id"]))
            conn.commit()
            return {"status": "duplicate", "item": row_to_photo_item(dup)}

        # Determine capture month via temp probe if no override supplied
        safe_name = _sanitize_filename(filename)
        ym_folder = datetime.now(timezone.utc).strftime("%Y/%Y-%m")
        if captured_override:
            _, _, ym, _ = _parse_iso_dt_fields(captured_override)
            ym_folder = f"{ym[:4]}/{ym}"
        elif classify_media_type(ext) in ("photo", "raw"):
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                tf.write(data)
                tmp_path = Path(tf.name)
            try:
                exif = extract_exif_metadata(tmp_path, classify_media_type(ext) or "photo")
                if exif.get("captured_at"):
                    _, _, ym, _ = _parse_iso_dt_fields(str(exif["captured_at"]))
                    ym_folder = f"{ym[:4]}/{ym}"
            finally:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass

        rel_dir = Path(target_subdir) if target_subdir else Path(ym_folder)
        dest_dir = (root / rel_dir).resolve()
        if root.resolve() not in dest_dir.parents and dest_dir != root.resolve():
            raise ValueError("Invalid target folder.")
        dest_dir.mkdir(parents=True, exist_ok=True)

        dest_path = dest_dir / safe_name
        if dest_path.exists():
            stem = dest_path.stem
            suf = dest_path.suffix
            dest_path = dest_dir / f"{stem}_{sha[:6]}{suf}"
        dest_path.write_bytes(data)

        photo_id, _ = _index_single_file(
            conn,
            root,
            dest_path,
            rel_path=dest_path.relative_to(root).as_posix(),
            captured_override=captured_override,
            gps_override=gps_override,
            notes_override=notes,
            favorite_override=favorite,
            parent_id=parent_id,
            ai_interaction_id=ai_interaction_id,
        )
        _link_to_album(conn, album_id, photo_id)
        conn.commit()
        row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
        return {"status": "imported", "item": row_to_photo_item(row)}
    finally:
        conn.close()


def _parse_takeout_sidecar(raw_json_bytes: bytes) -> Dict[str, Any]:
    try:
        meta = json.loads(raw_json_bytes.decode("utf-8"))
    except Exception:
        return {}
    if not isinstance(meta, dict):
        return {}

    captured_iso: Optional[str] = None
    ptt = meta.get("photoTakenTime") or meta.get("creationTime")
    if isinstance(ptt, dict) and ptt.get("timestamp"):
        try:
            ts = int(ptt["timestamp"])
            if ts > 0:
                captured_iso = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        except Exception:
            pass

    gps: Optional[Tuple[float, float]] = None
    geo = meta.get("geoDataExif") or meta.get("geoData")
    if isinstance(geo, dict):
        try:
            lat = float(geo.get("latitude") or 0.0)
            lon = float(geo.get("longitude") or 0.0)
            if abs(lat) > 1e-5 or abs(lon) > 1e-5:
                gps = (lat, lon)
        except Exception:
            pass

    notes = str(meta.get("description") or "").strip()
    favorite = bool(meta.get("favorited"))
    return {
        "captured_override": captured_iso,
        "gps_override": gps,
        "notes": notes,
        "favorite": favorite,
    }


def _match_sidecar_key(media_key: str, sidecar_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    for cand in (
        f"{media_key}.json",
        f"{media_key}.supplemental-metadata.json",
        f"{media_key}.supplemental-metad.json",
    ):
        if cand in sidecar_map:
            return sidecar_map[cand]
    stem_prefix = media_key.rsplit(".", 1)[0]
    if f"{stem_prefix}.json" in sidecar_map:
        return sidecar_map[f"{stem_prefix}.json"]
    return {}


_IMPORT_EXEC_LOCK = threading.Lock()
_IMPORT_STATE_LOCK = threading.Lock()
_IMPORT_PROGRESS: Dict[str, Any] = {
    "running": False,
    "kind": "idle",
    "source_label": "",
    "phase": "idle",
    "total_files": 0,
    "processed": 0,
    "imported": 0,
    "duplicates": 0,
    "skipped": 0,
    "current_file": "",
    "eta_sec": None,
    "started_at": None,
    "finished_at": None,
    "last_error": "",
}


def get_import_progress() -> Dict[str, Any]:
    with _IMPORT_STATE_LOCK:
        return dict(_IMPORT_PROGRESS)


def _update_import_progress(**kwargs: Any) -> None:
    with _IMPORT_STATE_LOCK:
        _IMPORT_PROGRESS.update(kwargs)


def start_background_takeout_import(
    root: Optional[Path] = None,
    *,
    zip_bytes: Optional[bytes] = None,
    source_dir: Optional[Path] = None,
    source_label: str = "",
) -> Dict[str, Any]:
    """Validate and launch Takeout ZIP or folder import in a background thread with live progress."""
    if source_dir is not None and (not source_dir.exists() or not source_dir.is_dir()):
        raise ValueError("Source directory does not exist.")
    if zip_bytes is None and source_dir is None:
        raise ValueError("Provide either a Takeout .zip upload or a source_dir path.")

    kind = "takeout_zip" if zip_bytes is not None else "takeout_dir"
    label = source_label or ("Takeout ZIP" if zip_bytes is not None else str(source_dir))

    with _IMPORT_STATE_LOCK:
        if _IMPORT_PROGRESS.get("running"):
            return {"ok": True, "already_running": True, **dict(_IMPORT_PROGRESS)}
        target_root = root if root is not None else init_photos_db()
        _IMPORT_PROGRESS.update(
            {
                "running": True,
                "kind": kind,
                "source_label": label,
                "phase": "scanning",
                "total_files": 0,
                "processed": 0,
                "imported": 0,
                "duplicates": 0,
                "skipped": 0,
                "current_file": "",
                "eta_sec": None,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None,
                "last_error": "",
            }
        )
        snapshot = dict(_IMPORT_PROGRESS)

    def _runner() -> None:
        try:
            import_takeout_archive_or_dir(
                target_root,
                zip_bytes=zip_bytes,
                source_dir=source_dir,
                source_label=label,
                _from_bg_launcher=True,
            )
        except Exception as exc:
            _update_import_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )

    t = threading.Thread(target=_runner, name="darkroom-takeout-import", daemon=True)
    t.start()
    return {"ok": True, "started": True, **snapshot}


def import_takeout_archive_or_dir(
    root: Path,
    *,
    zip_bytes: Optional[bytes] = None,
    source_dir: Optional[Path] = None,
    source_label: str = "",
    _from_bg_launcher: bool = False,
) -> Dict[str, int]:
    """Import Google Photos Takeout / Apple export ZIP or folder, pairing sidecar JSON metadata."""
    if zip_bytes is None and source_dir is None:
        raise ValueError("Provide either a Takeout .zip upload or a source_dir path.")
    if source_dir is not None and (not source_dir.exists() or not source_dir.is_dir()):
        raise ValueError("Source directory does not exist.")

    kind = "takeout_zip" if zip_bytes is not None else "takeout_dir"
    label = source_label or ("Takeout ZIP" if zip_bytes is not None else str(source_dir))

    with _IMPORT_EXEC_LOCK:
        if not _from_bg_launcher:
            _update_import_progress(
                running=True,
                kind=kind,
                source_label=label,
                phase="scanning",
                total_files=0,
                processed=0,
                imported=0,
                duplicates=0,
                skipped=0,
                current_file="",
                eta_sec=None,
                started_at=datetime.now(timezone.utc).isoformat(),
                finished_at=None,
                last_error="",
            )

        imported = 0
        duplicates = 0
        skipped = 0
        processed = 0

        try:
            if zip_bytes is not None:
                sidecars: Dict[str, Dict[str, Any]] = {}
                media_entries: List[Tuple[str, zipfile.ZipInfo]] = []
                with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        norm = info.filename.replace("\\", "/").lstrip("/")
                        if ".." in Path(norm).parts:
                            skipped += 1
                            continue
                        low = norm.lower()
                        if low.endswith(".json"):
                            sidecars[low] = _parse_takeout_sidecar(zf.read(info))
                        elif classify_media_type(Path(low).suffix) is not None:
                            media_entries.append((low, info))

                    total_files = len(media_entries)
                    _update_import_progress(
                        phase="importing",
                        total_files=total_files,
                        processed=0,
                        skipped=skipped,
                    )
                    t_imp = time.monotonic()

                    for low, info in media_entries:
                        fname = Path(info.filename).name
                        _update_import_progress(current_file=fname)
                        meta = _match_sidecar_key(low, sidecars)
                        try:
                            res = ingest_uploaded_file(
                                root,
                                fname,
                                zf.read(info),
                                captured_override=meta.get("captured_override"),
                                gps_override=meta.get("gps_override"),
                                notes=str(meta.get("notes") or ""),
                                favorite=bool(meta.get("favorite")),
                            )
                            if res["status"] == "imported":
                                imported += 1
                            else:
                                duplicates += 1
                        except Exception:
                            skipped += 1
                        processed += 1
                        elapsed = max(0.05, time.monotonic() - t_imp)
                        rate = processed / elapsed
                        eta = round((total_files - processed) / rate, 1) if rate > 0 and processed < total_files else 0.0
                        _update_import_progress(
                            processed=processed,
                            imported=imported,
                            duplicates=duplicates,
                            skipped=skipped,
                            eta_sec=eta,
                        )
            else:
                assert source_dir is not None
                sidecars = {}
                media_paths: List[Path] = []
                for p in source_dir.rglob("*"):
                    if not p.is_file():
                        continue
                    rel_low = p.relative_to(source_dir).as_posix().lower()
                    if rel_low.endswith(".json"):
                        sidecars[rel_low] = _parse_takeout_sidecar(p.read_bytes())
                    elif classify_media_type(p.suffix.lower()) is not None:
                        media_paths.append(p)

                total_files = len(media_paths)
                _update_import_progress(
                    phase="importing",
                    total_files=total_files,
                    processed=0,
                )
                t_imp = time.monotonic()

                for mp in media_paths:
                    _update_import_progress(current_file=mp.name)
                    rel_low = mp.relative_to(source_dir).as_posix().lower()
                    meta = _match_sidecar_key(rel_low, sidecars)
                    try:
                        res = ingest_uploaded_file(
                            root,
                            mp.name,
                            mp.read_bytes(),
                            captured_override=meta.get("captured_override"),
                            gps_override=meta.get("gps_override"),
                            notes=str(meta.get("notes") or ""),
                            favorite=bool(meta.get("favorite")),
                        )
                        if res["status"] == "imported":
                            imported += 1
                        else:
                            duplicates += 1
                    except Exception:
                        skipped += 1
                    processed += 1
                    elapsed = max(0.05, time.monotonic() - t_imp)
                    rate = processed / elapsed
                    eta = round((total_files - processed) / rate, 1) if rate > 0 and processed < total_files else 0.0
                    _update_import_progress(
                        processed=processed,
                        imported=imported,
                        duplicates=duplicates,
                        skipped=skipped,
                        eta_sec=eta,
                    )

            _update_import_progress(
                running=False,
                phase="done",
                processed=total_files,
                imported=imported,
                duplicates=duplicates,
                skipped=skipped,
                current_file="",
                eta_sec=0.0,
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            return {
                "imported": imported,
                "duplicates": duplicates,
                "skipped": skipped,
                "total_files": total_files,
            }
        except Exception as exc:
            _update_import_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            raise


def _hamming_hex(a: str, b: str) -> int:
    try:
        return (int(a, 16) ^ int(b, 16)).bit_count()
    except Exception:
        return 64


def _pick_keeper_id(items: Iterable[Dict[str, Any]]) -> int:
    best_id = 0
    best_score = -1.0
    for it in items:
        res_factor = max(1.0, float(it.get("width", 1) * it.get("height", 1)) / 1_000_000.0)
        sharp = float(it.get("sharpness") or 0.0) + 1.0
        fav_bonus = 1.5 if it.get("favorite") else 1.0
        rating_bonus = 1.0 + (float(it.get("rating") or 0) * 0.25)
        score = sharp * res_factor * fav_bonus * rating_bonus
        if score > best_score:
            best_score = score
            best_id = int(it["id"])
    return best_id


def find_duplicate_and_burst_groups(conn: sqlite3.Connection, max_hamming: int = 8) -> Dict[str, Any]:
    """Identify exact SHA-256 duplicates and perceptual dHash near-duplicate burst stacks."""
    rows = conn.execute(
        "SELECT * FROM photos WHERE trashed = 0 ORDER BY captured_at DESC, id DESC LIMIT 15000"
    ).fetchall()
    items = [row_to_photo_item(r) for r in rows]

    # 1. Exact SHA-256 groups
    by_sha: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        by_sha.setdefault(it["sha256"], []).append(it)

    exact_groups: List[Dict[str, Any]] = []
    used_in_exact: set[int] = set()
    for sha, grp in by_sha.items():
        if len(grp) > 1:
            keeper = _pick_keeper_id(grp)
            exact_groups.append(
                {
                    "group_id": f"sha-{sha[:10]}",
                    "match_type": "exact_sha256",
                    "recommended_keep_id": keeper,
                    "items": grp,
                }
            )
            for it in grp:
                used_in_exact.add(int(it["id"]))

    # 2. Perceptual dHash near-duplicates / bursts (sliding chronological window + 16-bit prefix bucketing)
    rem = [it for it in items if int(it["id"]) not in used_in_exact and len(it.get("dhash") or "") == 16]
    parent: Dict[int, int] = {int(it["id"]): int(it["id"]) for it in rem}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    # Compare neighbors in chronological order + 4-band LSH index for scale
    buckets: Dict[Tuple[int, str], List[Dict[str, Any]]] = {}
    for idx, it in enumerate(rem):
        dh = it["dhash"]
        id_a = int(it["id"])
        # Chronological burst neighbor window (next 12 shots)
        for nxt in rem[idx + 1 : idx + 13]:
            if _hamming_hex(dh, nxt["dhash"]) <= max_hamming:
                union(id_a, int(nxt["id"]))
        # 4-chunk pigeonhole buckets (guarantee catches any <=3 bit difference even if far apart in time)
        for band in range(4):
            key = (band, dh[band * 4 : band * 4 + 4])
            for peer in buckets.get(key, []):
                if _hamming_hex(dh, peer["dhash"]) <= max_hamming:
                    union(id_a, int(peer["id"]))
            buckets.setdefault(key, []).append(it)

    clusters: Dict[int, List[Dict[str, Any]]] = {}
    for it in rem:
        clusters.setdefault(find(int(it["id"])), []).append(it)

    burst_groups: List[Dict[str, Any]] = []
    for root_id, grp in clusters.items():
        if len(grp) > 1:
            keeper = _pick_keeper_id(grp)
            burst_groups.append(
                {
                    "group_id": f"burst-{root_id}",
                    "match_type": "perceptual_burst",
                    "recommended_keep_id": keeper,
                    "items": grp[:24],
                }
            )

    reclaimable = sum(len(g["items"]) - 1 for g in exact_groups) + sum(len(g["items"]) - 1 for g in burst_groups)
    return {
        "exact_groups": exact_groups[:100],
        "burst_groups": burst_groups[:100],
        "total_reclaimable_items": reclaimable,
    }
