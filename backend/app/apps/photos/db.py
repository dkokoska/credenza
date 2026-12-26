from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

from ...core.database import get_connection as get_core_connection, get_core_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent.parent
FALLBACK_PHOTOS_ROOT = BACKEND_DIR / "photos_vault"
DEFAULT_WINDOWS_PHOTOS_ROOT = r"D:\credpic"

PHOTOS_ROOT_OVERRIDE: Optional[Path] = None

_PHOTOS_SCHEMA_LOCK = threading.Lock()
_PHOTOS_INITIALIZED_PATHS: set[str] = set()


def _ensure_vault_dirs(candidate: Path) -> Path:
    meta = candidate / ".credenza"
    (meta / "thumbs" / "sm").mkdir(parents=True, exist_ok=True)
    (meta / "thumbs" / "lg").mkdir(parents=True, exist_ok=True)
    (meta / "thumbs" / "faces").mkdir(parents=True, exist_ok=True)
    (meta / ".trash").mkdir(parents=True, exist_ok=True)
    return candidate


def get_configured_photos_root(core_conn: Optional[sqlite3.Connection] = None) -> str:
    env_override = os.environ.get("CREDENZA_PHOTOS_ROOT", "").strip()
    if PHOTOS_ROOT_OVERRIDE is not None:
        return str(PHOTOS_ROOT_OVERRIDE)
    if env_override:
        return env_override

    own_conn = core_conn is None
    conn = core_conn if core_conn is not None else get_core_connection()
    try:
        cfg = get_core_settings(conn)
        raw = str(cfg.get("photos_library_root") or "").strip()
        if raw:
            return raw
    except Exception:
        pass
    finally:
        if own_conn:
            conn.close()

    return DEFAULT_WINDOWS_PHOTOS_ROOT if os.name == "nt" else str(FALLBACK_PHOTOS_ROOT)


def get_photos_auto_trash_on_scan(core_conn: Optional[sqlite3.Connection] = None) -> bool:
    """Return whether newly scanned blank/severely-blurred photos are automatically moved to Trash."""
    own_conn = core_conn is None
    conn = core_conn if core_conn is not None else get_core_connection()
    try:
        cfg = get_core_settings(conn)
        return bool(cfg.get("photos_auto_trash_on_scan", False))
    except Exception:
        return False
    finally:
        if own_conn:
            conn.close()


def resolve_photos_root(core_conn: Optional[sqlite3.Connection] = None) -> Tuple[Path, bool]:
    """Return (active_root_path, using_fallback_flag)."""
    configured_str = get_configured_photos_root(core_conn)
    candidate = Path(configured_str).expanduser()
    try:
        _ensure_vault_dirs(candidate)
        return candidate, False
    except OSError:
        _ensure_vault_dirs(FALLBACK_PHOTOS_ROOT)
        return FALLBACK_PHOTOS_ROOT, True


def photos_meta_dir(root: Path) -> Path:
    return root / ".credenza"


def photos_db_path(root: Path) -> Path:
    return photos_meta_dir(root) / "photos.db"


def photos_thumbs_dir(root: Path) -> Path:
    return photos_meta_dir(root) / "thumbs"


def photos_faces_thumbs_dir(root: Path) -> Path:
    return photos_thumbs_dir(root) / "faces"


def photos_trash_dir(root: Path) -> Path:
    return photos_meta_dir(root) / ".trash"


def init_photos_db(root: Optional[Path] = None) -> Path:
    target_root = root if root is not None else resolve_photos_root()[0]
    _ensure_vault_dirs(target_root)
    db_file = photos_db_path(target_root)
    resolved = str(db_file.resolve())

    with _PHOTOS_SCHEMA_LOCK:
        conn = get_core_connection(db_file)
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS photos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rel_path TEXT NOT NULL UNIQUE,
                    filename TEXT NOT NULL,
                    ext TEXT NOT NULL,
                    media_type TEXT NOT NULL DEFAULT 'photo',
                    folder_rel TEXT NOT NULL DEFAULT '',
                    sha256 TEXT NOT NULL,
                    dhash TEXT NOT NULL DEFAULT '',
                    sharpness REAL NOT NULL DEFAULT 0.0,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    file_mtime REAL NOT NULL DEFAULT 0.0,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    duration_sec REAL,
                    captured_at TEXT NOT NULL,
                    captured_date TEXT NOT NULL,
                    year_month TEXT NOT NULL,
                    month_day TEXT NOT NULL,
                    camera_make TEXT NOT NULL DEFAULT '',
                    camera_model TEXT NOT NULL DEFAULT '',
                    lens_model TEXT NOT NULL DEFAULT '',
                    focal_length_mm REAL,
                    aperture REAL,
                    shutter_speed TEXT NOT NULL DEFAULT '',
                    iso INTEGER,
                    gps_lat REAL,
                    gps_lon REAL,
                    location_label TEXT NOT NULL DEFAULT '',
                    palette_json TEXT NOT NULL DEFAULT '[]',
                    rating INTEGER NOT NULL DEFAULT 0,
                    flag TEXT NOT NULL DEFAULT 'unflagged',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    user_tags_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    ai_caption TEXT NOT NULL DEFAULT '',
                    ai_tags_json TEXT NOT NULL DEFAULT '[]',
                    ocr_text TEXT NOT NULL DEFAULT '',
                    ai_scene TEXT NOT NULL DEFAULT '',
                    ai_model TEXT NOT NULL DEFAULT '',
                    ai_analyzed_at TEXT,
                    has_edits INTEGER NOT NULL DEFAULT 0,
                    edit_recipe_json TEXT NOT NULL DEFAULT '{}',
                    parent_id INTEGER,
                    ai_interaction_id TEXT NOT NULL DEFAULT '',
                    trashed INTEGER NOT NULL DEFAULT 0,
                    trashed_at TEXT,
                    original_rel_path TEXT NOT NULL DEFAULT '',
                    thumb_version INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_photos_timeline
                    ON photos(trashed, captured_at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_ym
                    ON photos(trashed, year_month, captured_at DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_md
                    ON photos(trashed, month_day);
                CREATE INDEX IF NOT EXISTS idx_photos_sha256
                    ON photos(trashed, sha256);
                CREATE INDEX IF NOT EXISTS idx_photos_dhash
                    ON photos(trashed, dhash);
                CREATE INDEX IF NOT EXISTS idx_photos_fav
                    ON photos(trashed, favorite, rating DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_folder
                    ON photos(trashed, folder_rel);
                CREATE INDEX IF NOT EXISTS idx_photos_gps
                    ON photos(trashed, gps_lat, gps_lon);
                CREATE INDEX IF NOT EXISTS idx_photos_sharpness
                    ON photos(trashed, sharpness DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_size
                    ON photos(trashed, file_size DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_mtime
                    ON photos(trashed, file_mtime DESC);
                CREATE INDEX IF NOT EXISTS idx_photos_camera
                    ON photos(trashed, camera_model);
                CREATE INDEX IF NOT EXISTS idx_photos_loc
                    ON photos(trashed, location_label);

                CREATE VIRTUAL TABLE IF NOT EXISTS photos_fts USING fts5(
                    filename,
                    folder_rel,
                    location_label,
                    camera_model,
                    user_tags,
                    notes,
                    ai_caption,
                    ai_tags,
                    ocr_text,
                    ai_scene
                );

                CREATE TABLE IF NOT EXISTS photo_albums (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    cover_photo_id INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photo_album_items (
                    album_id INTEGER NOT NULL,
                    photo_id INTEGER NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    added_at TEXT NOT NULL,
                    PRIMARY KEY (album_id, photo_id),
                    FOREIGN KEY (album_id) REFERENCES photo_albums(id) ON DELETE CASCADE,
                    FOREIGN KEY (photo_id) REFERENCES photos(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS photo_people (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL DEFAULT '',
                    cover_face_id INTEGER,
                    hidden INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photo_faces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    photo_id INTEGER NOT NULL,
                    person_id INTEGER,
                    bbox_json TEXT NOT NULL DEFAULT '[]',
                    embedding_blob BLOB,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (photo_id) REFERENCES photos(id) ON DELETE CASCADE,
                    FOREIGN KEY (person_id) REFERENCES photo_people(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS photo_smart_topics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    query_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photo_face_autotag_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    threshold REAL NOT NULL,
                    changes_json TEXT NOT NULL DEFAULT '[]',
                    removed_people_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS photo_visual_embeddings (
                    photo_id INTEGER PRIMARY KEY,
                    model TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    embedding_blob BLOB NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (photo_id) REFERENCES photos(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS photo_album_shares (
                    token TEXT PRIMARY KEY,
                    album_id INTEGER NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    expires_at TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (album_id) REFERENCES photo_albums(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_photo_faces_photo
                    ON photo_faces(photo_id);
                CREATE INDEX IF NOT EXISTS idx_photo_faces_person
                    ON photo_faces(person_id);
                CREATE INDEX IF NOT EXISTS idx_photos_scene
                    ON photos(trashed, ai_scene);
                """
            )
            cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(photos)").fetchall()
            }
            if "faces_scanned_at" not in cols:
                conn.execute("ALTER TABLE photos ADD COLUMN faces_scanned_at TEXT")
            if "auto_cull_exempt" not in cols:
                conn.execute("ALTER TABLE photos ADD COLUMN auto_cull_exempt INTEGER NOT NULL DEFAULT 0")
            if "trash_reason" not in cols:
                conn.execute("ALTER TABLE photos ADD COLUMN trash_reason TEXT NOT NULL DEFAULT ''")
            conn.commit()
            _PHOTOS_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()
    return target_root


def get_photos_connection(root: Optional[Path] = None) -> sqlite3.Connection:
    target_root = root if root is not None else resolve_photos_root()[0]
    db_file = photos_db_path(target_root)
    resolved = str(db_file.resolve())
    if resolved not in _PHOTOS_INITIALIZED_PATHS or not db_file.exists():
        init_photos_db(target_root)
    return get_core_connection(db_file)


def _loads_list(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    try:
        parsed = json.loads(str(raw or "[]"))
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except Exception:
        pass
    return []


def _loads_dict(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(str(raw or "{}"))
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return {}


def sync_photo_fts(conn: sqlite3.Connection, photo_id: int) -> None:
    row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    conn.execute("DELETE FROM photos_fts WHERE rowid = ?", (photo_id,))
    if row is None or int(row["trashed"] or 0) == 1:
        return
    user_tags = " ".join(_loads_list(row["user_tags_json"]))
    try:
        people_rows = conn.execute(
            """
            SELECT DISTINCT pp.name
            FROM photo_faces pf
            JOIN photo_people pp ON pp.id = pf.person_id
            WHERE pf.photo_id = ? AND pp.hidden = 0 AND TRIM(pp.name) != ''
            """,
            (int(photo_id),),
        ).fetchall()
        people_names = " ".join(str(r["name"]).strip() for r in people_rows if str(r["name"] or "").strip())
        if people_names:
            user_tags = f"{user_tags} {people_names}".strip()
    except sqlite3.OperationalError:
        pass
    ai_tags = " ".join(_loads_list(row["ai_tags_json"]))
    conn.execute(
        """
        INSERT INTO photos_fts (
            rowid, filename, folder_rel, location_label, camera_model,
            user_tags, notes, ai_caption, ai_tags, ocr_text, ai_scene
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(row["id"]),
            str(row["filename"] or ""),
            str(row["folder_rel"] or ""),
            str(row["location_label"] or ""),
            str(row["camera_model"] or ""),
            user_tags,
            str(row["notes"] or ""),
            str(row["ai_caption"] or ""),
            ai_tags,
            str(row["ocr_text"] or ""),
            str(row["ai_scene"] or ""),
        ),
    )


def row_to_photo_item(row: sqlite3.Row) -> Dict[str, Any]:
    keys = row.keys() if hasattr(row, "keys") else ()
    return {
        "id": int(row["id"]),
        "rel_path": str(row["rel_path"]),
        "filename": str(row["filename"]),
        "ext": str(row["ext"]),
        "media_type": str(row["media_type"] or "photo"),
        "folder_rel": str(row["folder_rel"] or ""),
        "sha256": str(row["sha256"] or ""),
        "dhash": str(row["dhash"] or ""),
        "sharpness": float(row["sharpness"] or 0.0),
        "file_size": int(row["file_size"] or 0),
        "width": int(row["width"] or 0),
        "height": int(row["height"] or 0),
        "duration_sec": float(row["duration_sec"]) if row["duration_sec"] is not None else None,
        "captured_at": str(row["captured_at"]),
        "captured_date": str(row["captured_date"]),
        "year_month": str(row["year_month"]),
        "month_day": str(row["month_day"]),
        "camera_make": str(row["camera_make"] or ""),
        "camera_model": str(row["camera_model"] or ""),
        "lens_model": str(row["lens_model"] or ""),
        "focal_length_mm": float(row["focal_length_mm"]) if row["focal_length_mm"] is not None else None,
        "aperture": float(row["aperture"]) if row["aperture"] is not None else None,
        "shutter_speed": str(row["shutter_speed"] or ""),
        "iso": int(row["iso"]) if row["iso"] is not None else None,
        "gps_lat": float(row["gps_lat"]) if row["gps_lat"] is not None else None,
        "gps_lon": float(row["gps_lon"]) if row["gps_lon"] is not None else None,
        "location_label": str(row["location_label"] or ""),
        "palette": _loads_list(row["palette_json"]),
        "rating": int(row["rating"] or 0),
        "flag": str(row["flag"] or "unflagged"),
        "favorite": bool(row["favorite"]),
        "user_tags": _loads_list(row["user_tags_json"]),
        "notes": str(row["notes"] or ""),
        "ai_caption": str(row["ai_caption"] or ""),
        "ai_tags": _loads_list(row["ai_tags_json"]),
        "ocr_text": str(row["ocr_text"] or ""),
        "ai_scene": str(row["ai_scene"] or ""),
        "ai_model": str(row["ai_model"] or ""),
        "ai_analyzed_at": row["ai_analyzed_at"],
        "has_edits": bool(row["has_edits"]),
        "edit_recipe": _loads_dict(row["edit_recipe_json"]),
        "parent_id": int(row["parent_id"]) if row["parent_id"] is not None else None,
        "ai_interaction_id": str(row["ai_interaction_id"] or ""),
        "trashed": bool(row["trashed"]),
        "trash_reason": str(row["trash_reason"] or "") if "trash_reason" in keys else "",
        "auto_cull_exempt": bool(row["auto_cull_exempt"]) if "auto_cull_exempt" in keys else False,
        "thumb_version": int(row["thumb_version"] or 1),
        "people_names": [],
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def attach_people_names(conn: sqlite3.Connection, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Populate deduplicated visible named people onto serialized PhotoItem dicts in one query."""
    if not items:
        return items
    pids = [int(it["id"]) for it in items if it.get("id") is not None]
    if not pids:
        return items
    by_photo: Dict[int, List[str]] = {}
    seen_lower: Dict[int, set[str]] = {}
    for start in range(0, len(pids), 500):
        chunk = pids[start : start + 500]
        ph = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"""
            SELECT pf.photo_id, TRIM(pp.name) AS pname
            FROM photo_faces pf
            JOIN photo_people pp ON pp.id = pf.person_id
            WHERE pf.photo_id IN ({ph})
              AND pp.hidden = 0
              AND TRIM(pp.name) != ''
            ORDER BY pf.confidence DESC, pf.id ASC
            """,
            chunk,
        ).fetchall()
        for r in rows:
            pid = int(r["photo_id"])
            nm = str(r["pname"] or "").strip()
            if not nm:
                continue
            low = nm.lower()
            s = seen_lower.setdefault(pid, set())
            if low not in s:
                s.add(low)
                by_photo.setdefault(pid, []).append(nm)
    for it in items:
        pid = int(it["id"]) if it.get("id") is not None else -1
        it["people_names"] = by_photo.get(pid, [])
    return items


def list_albums(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT a.*,
               COUNT(CASE WHEN COALESCE(p.trashed, 0) = 0 AND p.id IS NOT NULL THEN 1 END) AS item_count,
               COALESCE(
                   a.cover_photo_id,
                   MIN(CASE WHEN COALESCE(p.trashed, 0) = 0 THEN p.id END)
               ) AS effective_cover_id
        FROM photo_albums a
        LEFT JOIN photo_album_items ai ON ai.album_id = a.id
        LEFT JOIN photos p ON p.id = ai.photo_id
        GROUP BY a.id
        ORDER BY a.updated_at DESC, a.id DESC
        """
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "name": str(r["name"]),
            "description": str(r["description"] or ""),
            "cover_photo_id": int(r["effective_cover_id"]) if r["effective_cover_id"] is not None else None,
            "item_count": int(r["item_count"] or 0),
            "created_at": str(r["created_at"]),
            "updated_at": str(r["updated_at"]),
        }
        for r in rows
    ]


def trash_photo_by_id(conn: sqlite3.Connection, root: Path, photo_id: int, reason: str = "") -> bool:
    row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        return False
    if int(row["trashed"] or 0) == 1:
        return True

    rel_path = str(row["rel_path"])
    src = (root / rel_path).resolve()
    trash_dir = photos_trash_dir(root)
    trash_dir.mkdir(parents=True, exist_ok=True)
    trash_name = f"{photo_id}__{Path(rel_path).name}"
    dest = trash_dir / trash_name

    if src.exists() and src.is_file():
        shutil.move(str(src), str(dest))

    now_iso = datetime.now(timezone.utc).isoformat()
    clean_reason = (reason or "").strip()[:64]
    conn.execute(
        """
        UPDATE photos
        SET trashed = 1,
            trashed_at = ?,
            original_rel_path = ?,
            rel_path = ?,
            trash_reason = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (now_iso, rel_path, f".credenza/.trash/{trash_name}", clean_reason, now_iso, photo_id),
    )
    sync_photo_fts(conn, photo_id)
    conn.commit()
    return True


def restore_photo_by_id(conn: sqlite3.Connection, root: Path, photo_id: int) -> bool:
    row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        return False
    if int(row["trashed"] or 0) == 0:
        return True

    orig_rel = str(row["original_rel_path"] or row["filename"])
    cur_rel = str(row["rel_path"])
    src = (root / cur_rel).resolve()
    dest = (root / orig_rel).resolve()
    # Guard against path escape
    if root.resolve() not in dest.parents:
        dest = root / Path(orig_rel).name
        orig_rel = dest.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        stem = dest.stem
        suf = dest.suffix
        dest = dest.with_name(f"{stem}_restored_{photo_id}{suf}")
        orig_rel = dest.relative_to(root).as_posix()

    if src.exists() and src.is_file():
        shutil.move(str(src), str(dest))

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE photos
        SET trashed = 0,
            trashed_at = NULL,
            rel_path = ?,
            original_rel_path = '',
            trash_reason = '',
            auto_cull_exempt = 1,
            flag = CASE WHEN flag = 'reject' THEN 'unflagged' ELSE flag END,
            updated_at = ?
        WHERE id = ?
        """,
        (orig_rel, now_iso, photo_id),
    )
    sync_photo_fts(conn, photo_id)
    conn.commit()
    return True


def permanent_delete_photo_by_id(conn: sqlite3.Connection, root: Path, photo_id: int) -> bool:
    row = conn.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        return False
    target = (root / str(row["rel_path"])).resolve()
    if root.resolve() in target.parents and target.exists() and target.is_file():
        try:
            target.unlink()
        except Exception:
            pass
    thumbs = photos_thumbs_dir(root)
    for sub in ("sm", "lg"):
        tp = thumbs / sub / f"{photo_id}.webp"
        if tp.exists():
            try:
                tp.unlink()
            except Exception:
                pass
    conn.execute("DELETE FROM photos_fts WHERE rowid = ?", (photo_id,))
    conn.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
    conn.commit()
    return True
