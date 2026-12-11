from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import zipfile
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .db import (
    get_photos_connection,
    init_photos_db,
    photos_thumbs_dir,
    resolve_photos_root,
    row_to_photo_item,
    sync_photo_fts,
)
from .geocoder import reverse_geocode_offline
from .imaging import classify_media_type, extract_exif_metadata, generate_thumbnails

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


def scan_photos_library(root: Optional[Path] = None, force_rehash: bool = False) -> Dict[str, int]:
    """Incrementally walk the active photos vault, skipping .credenza and hidden folders."""
    active_root = root if root is not None else init_photos_db()
    conn = get_photos_connection(active_root)
    thumbs_dir = photos_thumbs_dir(active_root)
    is_nt = os.name == "nt"
    scanned = 0
    added = 0
    updated = 0
    unchanged = 0
    removed = 0
    orphan_thumbs_removed = 0
    seen_ids: set[int] = set()

    try:
        pre_rows = conn.execute(
            "SELECT id, rel_path, file_size, file_mtime, trashed FROM photos"
        ).fetchall()
        existing_by_norm: Dict[str, sqlite3.Row] = {
            (str(r["rel_path"]).lower() if is_nt else str(r["rel_path"])): r
            for r in pre_rows
        }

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
                if classify_media_type(fpath.suffix.lower()) is None:
                    continue
                rel = fpath.relative_to(active_root).as_posix()
                norm_rel = rel.lower() if is_nt else rel
                scanned += 1

                if not force_rehash and norm_rel in existing_by_norm:
                    ex = existing_by_norm[norm_rel]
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

                try:
                    pid, st = _index_single_file(conn, active_root, fpath, rel_path=rel, force_rehash=force_rehash)
                    seen_ids.add(pid)
                    if st == "added":
                        added += 1
                    elif st == "updated":
                        updated += 1
                    else:
                        unchanged += 1
                    if (added + updated) > 0 and (added + updated) % 150 == 0:
                        conn.commit()
                except Exception:
                    continue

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

        conn.commit()
        total = int(conn.execute("SELECT COUNT(*) FROM photos WHERE trashed = 0").fetchone()[0])
        return {
            "scanned": scanned,
            "added": added,
            "updated": updated,
            "unchanged": unchanged,
            "removed": removed,
            "orphan_thumbs_removed": orphan_thumbs_removed,
            "total": total,
        }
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


def import_takeout_archive_or_dir(
    root: Path,
    *,
    zip_bytes: Optional[bytes] = None,
    source_dir: Optional[Path] = None,
) -> Dict[str, int]:
    """Import Google Photos Takeout / Apple export ZIP or folder, pairing sidecar JSON metadata."""
    imported = 0
    duplicates = 0
    skipped = 0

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

            for low, info in media_entries:
                meta = _match_sidecar_key(low, sidecars)
                try:
                    res = ingest_uploaded_file(
                        root,
                        Path(info.filename).name,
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
        return {"imported": imported, "duplicates": duplicates, "skipped": skipped}

    if source_dir is not None:
        if not source_dir.exists() or not source_dir.is_dir():
            raise ValueError("Source directory does not exist.")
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

        for mp in media_paths:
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
        return {"imported": imported, "duplicates": duplicates, "skipped": skipped}

    raise ValueError("Provide either a Takeout .zip upload or a source_dir path.")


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
