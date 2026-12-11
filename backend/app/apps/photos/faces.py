from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

from .db import (
    get_photos_connection,
    init_photos_db,
    photos_faces_thumbs_dir,
    photos_thumbs_dir,
    sync_photo_fts,
)

_FACE_MODEL_LOCK = threading.Lock()
_FACE_MODELS: Optional[Tuple[Any, Any, str]] = None

_FACE_SCAN_STATE_LOCK = threading.Lock()
_FACE_SCAN_EXEC_LOCK = threading.Lock()
_FACE_SCAN_PROGRESS: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "total_candidates": 0,
    "processed": 0,
    "scanned": 0,
    "faces_found": 0,
    "new_people": 0,
    "remaining": 0,
    "eta_sec": None,
    "started_at": None,
    "finished_at": None,
    "last_error": "",
}


def is_face_engine_available() -> bool:
    return (
        importlib.util.find_spec("facenet_pytorch") is not None
        and importlib.util.find_spec("torch") is not None
    )


def _update_face_scan_progress(**kwargs: Any) -> None:
    with _FACE_SCAN_STATE_LOCK:
        _FACE_SCAN_PROGRESS.update(kwargs)


def get_face_scan_progress() -> Dict[str, Any]:
    with _FACE_SCAN_STATE_LOCK:
        return dict(_FACE_SCAN_PROGRESS)


def _get_face_models() -> Tuple[Any, Any, str]:
    global _FACE_MODELS
    with _FACE_MODEL_LOCK:
        if _FACE_MODELS is not None:
            return _FACE_MODELS
        import torch
        from facenet_pytorch import InceptionResnetV1, MTCNN

        device = "cuda" if torch.cuda.is_available() else "cpu"
        mtcnn = MTCNN(keep_all=True, device=device, thresholds=[0.6, 0.7, 0.75], min_face_size=28)
        resnet = InceptionResnetV1(pretrained="vggface2").eval().to(device)
        _FACE_MODELS = (mtcnn, resnet, device)
        return _FACE_MODELS


def _crop_face_square(
    img: Image.Image,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    pad_ratio: float,
    size: int = 160,
) -> Image.Image:
    w, h = img.size
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    side = max(bw, bh) * (1.0 + 2.0 * pad_ratio)
    cx = (x1 + x2) * 0.5
    cy = (y1 + y2) * 0.5
    half = side * 0.5
    left = max(0, int(round(cx - half)))
    top = max(0, int(round(cy - half)))
    right = min(w, int(round(cx + half)))
    bottom = min(h, int(round(cy + half)))
    if right <= left + 4 or bottom <= top + 4:
        return img.resize((size, size), Image.Resampling.LANCZOS)
    cropped = img.crop((left, top, right, bottom))
    return cropped.resize((size, size), Image.Resampling.LANCZOS)


def detect_and_embed_faces(image_path: Path) -> List[Dict[str, Any]]:
    """Run offline MTCNN face detection + InceptionResnetV1 512-d embeddings on one image."""
    if not image_path.exists():
        return []

    import torch

    mtcnn, resnet, device = _get_face_models()
    with Image.open(image_path) as raw_im:
        img = ImageOps.exif_transpose(raw_im).convert("RGB")
        ow, oh = img.size
        if ow < 32 or oh < 32:
            return []
        max_side = 1600
        if max(ow, oh) > max_side:
            scale = max_side / float(max(ow, oh))
            det_img = img.resize(
                (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))),
                Image.Resampling.LANCZOS,
            )
        else:
            det_img = img

    dw, dh = det_img.size
    boxes, probs = mtcnn.detect(det_img)
    if boxes is None or probs is None:
        return []

    results: List[Dict[str, Any]] = []
    face_tensors: List[np.ndarray] = []
    pending_meta: List[Tuple[List[float], float, Image.Image]] = []

    for box, prob in zip(boxes, probs):
        if prob is None or float(prob) < 0.90:
            continue
        x1, y1, x2, y2 = [float(v) for v in box]
        if (x2 - x1) < 28.0 or (y2 - y1) < 28.0:
            continue

        nx1 = max(0.0, min(1.0, x1 / float(dw)))
        ny1 = max(0.0, min(1.0, y1 / float(dh)))
        nx2 = max(nx1, min(1.0, x2 / float(dw)))
        ny2 = max(ny1, min(1.0, y2 / float(dh)))

        embed_crop = _crop_face_square(det_img, x1, y1, x2, y2, pad_ratio=0.10, size=160)
        avatar_crop = _crop_face_square(det_img, x1, y1, x2, y2, pad_ratio=0.30, size=160)

        arr = np.asarray(embed_crop, dtype=np.float32)
        arr = (arr - 127.5) / 128.0
        chw = np.transpose(arr, (2, 0, 1))
        face_tensors.append(chw)
        pending_meta.append(([round(nx1, 4), round(ny1, 4), round(nx2, 4), round(ny2, 4)], float(prob), avatar_crop))

    if not face_tensors:
        return []

    batch = torch.from_numpy(np.stack(face_tensors, axis=0)).to(device)
    with torch.no_grad():
        embs = resnet(batch).detach().cpu().numpy().astype(np.float32)

    for (bbox, conf, avatar), emb in zip(pending_meta, embs):
        norm = float(np.linalg.norm(emb))
        if norm <= 1e-8 or not np.isfinite(norm):
            continue
        unit = (emb / norm).astype(np.float32)
        results.append(
            {
                "bbox": bbox,
                "confidence": conf,
                "embedding": unit,
                "avatar": avatar,
            }
        )
    return results


def _normalize_vec(raw: Any) -> Optional[np.ndarray]:
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        vec = np.frombuffer(raw, dtype=np.float32).copy()
    elif isinstance(raw, np.ndarray):
        vec = raw.astype(np.float32, copy=True).ravel()
    else:
        try:
            vec = np.asarray(raw, dtype=np.float32).ravel()
        except Exception:
            return None
    if vec.size == 0:
        return None
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-8 or not np.isfinite(norm):
        return None
    return (vec / norm).astype(np.float32)


def cluster_unassigned_faces(
    pconn: sqlite3.Connection,
    *,
    threshold: float = 0.62,
) -> Dict[str, int]:
    """Assign unassigned face embeddings to existing people or new clusters via cosine similarity."""
    now_iso = datetime.now(timezone.utc).isoformat()
    rows = pconn.execute(
        "SELECT id, photo_id, person_id, embedding_blob, confidence FROM photo_faces ORDER BY id ASC"
    ).fetchall()

    # Build running unit centroids per existing person_id
    person_sums: Dict[int, np.ndarray] = {}
    person_centroids: Dict[int, np.ndarray] = {}
    unassigned: List[Tuple[int, int, np.ndarray, float]] = []

    for r in rows:
        fid = int(r["id"])
        pid = int(r["person_id"]) if r["person_id"] is not None else None
        vec = _normalize_vec(r["embedding_blob"])
        if vec is None:
            continue
        conf = float(r["confidence"] or 0.0)
        if pid is not None:
            if pid not in person_sums:
                person_sums[pid] = vec.copy()
            else:
                person_sums[pid] = person_sums[pid] + vec
        else:
            unassigned.append((fid, int(r["photo_id"]), vec, conf))

    for pid, svec in person_sums.items():
        nrm = float(np.linalg.norm(svec))
        if nrm > 1e-8:
            person_centroids[pid] = (svec / nrm).astype(np.float32)

    assigned = 0
    new_people = 0
    touched_photos: set[int] = set()

    # Pass 1: match against existing people centroids
    still_unassigned: List[Tuple[int, int, np.ndarray, float]] = []
    for fid, photo_id, vec, conf in unassigned:
        best_pid: Optional[int] = None
        best_sim = -1.0
        for pid, centroid in person_centroids.items():
            if centroid.shape != vec.shape:
                continue
            sim = float(np.dot(vec, centroid))
            if sim > best_sim:
                best_sim = sim
                best_pid = pid
        if best_pid is not None and best_sim >= threshold:
            pconn.execute("UPDATE photo_faces SET person_id = ? WHERE id = ?", (best_pid, fid))
            person_sums[best_pid] = person_sums[best_pid] + vec
            nrm = float(np.linalg.norm(person_sums[best_pid]))
            if nrm > 1e-8:
                person_centroids[best_pid] = (person_sums[best_pid] / nrm).astype(np.float32)
            assigned += 1
            touched_photos.add(photo_id)
        else:
            still_unassigned.append((fid, photo_id, vec, conf))

    # Pass 2: greedily form new clusters for remaining faces
    clusters: List[Dict[str, Any]] = []
    for fid, photo_id, vec, conf in still_unassigned:
        best_idx: Optional[int] = None
        best_sim = -1.0
        for idx, cl in enumerate(clusters):
            centroid = cl["centroid"]
            if centroid.shape != vec.shape:
                continue
            sim = float(np.dot(vec, centroid))
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx is not None and best_sim >= threshold:
            cl = clusters[best_idx]
            cl["members"].append((fid, photo_id, conf))
            cl["sum"] = cl["sum"] + vec
            nrm = float(np.linalg.norm(cl["sum"]))
            if nrm > 1e-8:
                cl["centroid"] = (cl["sum"] / nrm).astype(np.float32)
        else:
            clusters.append(
                {
                    "sum": vec.copy(),
                    "centroid": vec.copy(),
                    "members": [(fid, photo_id, conf)],
                }
            )

    for cl in clusters:
        members = cl["members"]
        cover_fid = max(members, key=lambda m: (m[2], -m[0]))[0]
        cur = pconn.execute(
            """
            INSERT INTO photo_people (name, cover_face_id, hidden, created_at, updated_at)
            VALUES ('', ?, 0, ?, ?)
            """,
            (int(cover_fid), now_iso, now_iso),
        )
        new_pid = int(cur.lastrowid)
        new_people += 1
        for fid, photo_id, _ in members:
            pconn.execute("UPDATE photo_faces SET person_id = ? WHERE id = ?", (new_pid, int(fid)))
            assigned += 1
            touched_photos.add(int(photo_id))

    # Cleanup orphaned empty unnamed people & backfill missing cover_face_id
    pconn.execute(
        """
        DELETE FROM photo_people
        WHERE TRIM(name) = ''
          AND id NOT IN (SELECT DISTINCT person_id FROM photo_faces WHERE person_id IS NOT NULL)
        """
    )
    missing_covers = pconn.execute(
        """
        SELECT pp.id,
               (SELECT pf.id FROM photo_faces pf WHERE pf.person_id = pp.id ORDER BY pf.confidence DESC, pf.id ASC LIMIT 1) AS best_face_id
        FROM photo_people pp
        WHERE pp.cover_face_id IS NULL
           OR pp.cover_face_id NOT IN (SELECT id FROM photo_faces WHERE person_id = pp.id)
        """
    ).fetchall()
    for mc in missing_covers:
        best_fid = mc["best_face_id"]
        pconn.execute(
            "UPDATE photo_people SET cover_face_id = ?, updated_at = ? WHERE id = ?",
            (int(best_fid) if best_fid is not None else None, now_iso, int(mc["id"])),
        )

    for photo_id in touched_photos:
        sync_photo_fts(pconn, int(photo_id))

    pconn.commit()
    return {"assigned": assigned, "new_people": new_people}


def scan_faces_batch(
    root: Optional[Path] = None,
    *,
    limit: int = 150,
    rescan: bool = False,
    threshold: float = 0.62,
    detector: Optional[Callable[[Path], List[Dict[str, Any]]]] = None,
    _from_bg_launcher: bool = False,
) -> Dict[str, Any]:
    """Detect faces on unscanned photos, store embeddings + avatars, and cluster into people."""
    active_root = root if root is not None else init_photos_db()
    with _FACE_SCAN_EXEC_LOCK:
        t0 = time.monotonic()
        if not _from_bg_launcher:
            _update_face_scan_progress(
                running=True,
                phase="scanning",
                total_candidates=0,
                processed=0,
                scanned=0,
                faces_found=0,
                new_people=0,
                remaining=0,
                eta_sec=None,
                started_at=datetime.now(timezone.utc).isoformat(),
                finished_at=None,
                last_error="",
            )

        pconn = get_photos_connection(active_root)
        thumbs_dir = photos_thumbs_dir(active_root)
        faces_dir = photos_faces_thumbs_dir(active_root)
        faces_dir.mkdir(parents=True, exist_ok=True)
        det_fn = detector or detect_and_embed_faces

        scanned = 0
        faces_found = 0
        new_people = 0
        remaining = 0

        try:
            if det_fn is detect_and_embed_faces and not is_face_engine_available():
                raise RuntimeError("Offline face engine (facenet-pytorch / torch) is not installed.")

            where_clause = "trashed = 0 AND media_type IN ('photo', 'raw')"
            if not rescan:
                where_clause += " AND (faces_scanned_at IS NULL OR faces_scanned_at = '')"

            sql = f"""
                SELECT id, rel_path
                FROM photos
                WHERE {where_clause}
                ORDER BY captured_at DESC, id DESC
            """
            params: List[Any] = []
            if int(limit) > 0:
                sql += " LIMIT ?"
                params.append(int(limit))

            candidates = pconn.execute(sql, params).fetchall()
            total_cand = len(candidates)
            _update_face_scan_progress(total_candidates=total_cand, phase="scanning")

            for idx, row in enumerate(candidates, start=1):
                pid = int(row["id"])
                lg_thumb = thumbs_dir / "lg" / f"{pid}.webp"
                src_path = lg_thumb if lg_thumb.exists() else (active_root / str(row["rel_path"]))
                now_iso = datetime.now(timezone.utc).isoformat()

                detections: List[Dict[str, Any]] = []
                if src_path.exists():
                    try:
                        detections = det_fn(src_path) or []
                    except Exception:
                        detections = []

                # Remove old faces + avatar files for this photo before writing fresh ones
                old_fids = [
                    int(r["id"])
                    for r in pconn.execute("SELECT id FROM photo_faces WHERE photo_id = ?", (pid,)).fetchall()
                ]
                for ofid in old_fids:
                    try:
                        (faces_dir / f"{ofid}.webp").unlink(missing_ok=True)
                    except OSError:
                        pass
                pconn.execute("DELETE FROM photo_faces WHERE photo_id = ?", (pid,))

                for d in detections:
                    bbox = d.get("bbox") or []
                    conf = float(d.get("confidence") or 0.0)
                    vec = _normalize_vec(d.get("embedding"))
                    emb_blob = vec.tobytes() if vec is not None else None
                    cur = pconn.execute(
                        """
                        INSERT INTO photo_faces (photo_id, person_id, bbox_json, embedding_blob, confidence, created_at)
                        VALUES (?, NULL, ?, ?, ?, ?)
                        """,
                        (pid, json.dumps(bbox), emb_blob, conf, now_iso),
                    )
                    fid = int(cur.lastrowid)
                    faces_found += 1
                    avatar = d.get("avatar")
                    if avatar is not None:
                        try:
                            avatar.save(faces_dir / f"{fid}.webp", format="WEBP", quality=86, method=4)
                        except Exception:
                            pass

                pconn.execute("UPDATE photos SET faces_scanned_at = ? WHERE id = ?", (now_iso, pid))
                scanned += 1
                if scanned % 20 == 0:
                    pconn.commit()

                elapsed = max(0.05, time.monotonic() - t0)
                rate = idx / elapsed
                eta = round((total_cand - idx) / rate, 1) if rate > 0 and idx < total_cand else 0.0
                _update_face_scan_progress(
                    processed=idx,
                    scanned=scanned,
                    faces_found=faces_found,
                    eta_sec=eta,
                )

            pconn.commit()
            _update_face_scan_progress(phase="clustering", eta_sec=0.0)
            cl_res = cluster_unassigned_faces(pconn, threshold=threshold)
            new_people = int(cl_res.get("new_people") or 0)

            remaining = int(
                pconn.execute(
                    """
                    SELECT COUNT(*) FROM photos
                    WHERE trashed = 0 AND media_type IN ('photo', 'raw')
                      AND (faces_scanned_at IS NULL OR faces_scanned_at = '')
                    """
                ).fetchone()[0]
            )
            _update_face_scan_progress(
                running=False,
                phase="done",
                processed=total_cand,
                scanned=scanned,
                faces_found=faces_found,
                new_people=new_people,
                remaining=remaining,
                eta_sec=0.0,
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            return {
                "scanned": scanned,
                "faces_found": faces_found,
                "new_people": new_people,
                "remaining": remaining,
            }
        except Exception as exc:
            _update_face_scan_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            raise
        finally:
            pconn.close()


def start_background_face_scan(
    root: Optional[Path] = None,
    *,
    limit: int = 250,
    rescan: bool = False,
) -> Dict[str, Any]:
    target_root = root if root is not None else init_photos_db()
    with _FACE_SCAN_STATE_LOCK:
        if _FACE_SCAN_PROGRESS.get("running"):
            return {"ok": True, "already_running": True, **_FACE_SCAN_PROGRESS}
        _FACE_SCAN_PROGRESS.update(
            {
                "running": True,
                "phase": "scanning",
                "total_candidates": 0,
                "processed": 0,
                "scanned": 0,
                "faces_found": 0,
                "new_people": 0,
                "remaining": 0,
                "eta_sec": None,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": None,
                "last_error": "",
            }
        )
        snapshot = dict(_FACE_SCAN_PROGRESS)

    def _runner() -> None:
        try:
            scan_faces_batch(target_root, limit=limit, rescan=rescan, _from_bg_launcher=True)
        except Exception as exc:
            _update_face_scan_progress(
                running=False,
                phase="error",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
            )

    t = threading.Thread(target=_runner, name="darkroom-face-scan", daemon=True)
    t.start()
    return {"ok": True, "started": True, **snapshot}


def _serialize_person_row(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": str(row["name"] or ""),
        "cover_face_id": int(row["cover_face_id"]) if row["cover_face_id"] is not None else None,
        "hidden": bool(row["hidden"]),
        "photo_count": int(row["photo_count"] or 0),
        "face_count": int(row["face_count"] or 0),
        "cover_photo_id": int(row["cover_photo_id"]) if row["cover_photo_id"] is not None else None,
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def list_people(pconn: sqlite3.Connection, *, include_hidden: bool = False) -> Dict[str, Any]:
    where = "" if include_hidden else "WHERE pp.hidden = 0"
    rows = pconn.execute(
        f"""
        SELECT pp.*,
               COUNT(DISTINCT CASE WHEN p.trashed = 0 THEN pf.photo_id END) AS photo_count,
               COUNT(CASE WHEN p.trashed = 0 THEN pf.id END) AS face_count,
               (SELECT pf2.photo_id FROM photo_faces pf2 WHERE pf2.id = pp.cover_face_id) AS cover_photo_id
        FROM photo_people pp
        LEFT JOIN photo_faces pf ON pf.person_id = pp.id
        LEFT JOIN photos p ON p.id = pf.photo_id
        {where}
        GROUP BY pp.id
        HAVING face_count > 0 OR TRIM(pp.name) != ''
        ORDER BY (CASE WHEN TRIM(pp.name) != '' THEN 0 ELSE 1 END) ASC,
                 photo_count DESC,
                 pp.id ASC
        """
    ).fetchall()

    people = [_serialize_person_row(r) for r in rows]
    stats_row = pconn.execute(
        """
        SELECT
            COUNT(CASE WHEN trashed = 0 AND media_type IN ('photo', 'raw') AND faces_scanned_at IS NOT NULL AND faces_scanned_at != '' THEN 1 END) AS scanned_photos,
            COUNT(CASE WHEN trashed = 0 AND media_type IN ('photo', 'raw') AND (faces_scanned_at IS NULL OR faces_scanned_at = '') THEN 1 END) AS unscanned_photos
        FROM photos
        """
    ).fetchone()
    total_faces = int(
        pconn.execute(
            """
            SELECT COUNT(*)
            FROM photo_faces pf
            JOIN photos p ON p.id = pf.photo_id
            WHERE p.trashed = 0
            """
        ).fetchone()[0]
    )
    return {
        "people": people,
        "scanned_photos": int(stats_row["scanned_photos"] or 0),
        "unscanned_photos": int(stats_row["unscanned_photos"] or 0),
        "total_faces": total_faces,
        "named_people": sum(1 for p in people if p["name"]),
        "unnamed_clusters": sum(1 for p in people if not p["name"]),
        "engine_available": is_face_engine_available(),
    }


def _fetch_single_person(pconn: sqlite3.Connection, person_id: int) -> Dict[str, Any]:
    row = pconn.execute(
        """
        SELECT pp.*,
               COUNT(DISTINCT CASE WHEN p.trashed = 0 THEN pf.photo_id END) AS photo_count,
               COUNT(CASE WHEN p.trashed = 0 THEN pf.id END) AS face_count,
               (SELECT pf2.photo_id FROM photo_faces pf2 WHERE pf2.id = pp.cover_face_id) AS cover_photo_id
        FROM photo_people pp
        LEFT JOIN photo_faces pf ON pf.person_id = pp.id
        LEFT JOIN photos p ON p.id = pf.photo_id
        WHERE pp.id = ?
        GROUP BY pp.id
        """,
        (int(person_id),),
    ).fetchone()
    if row is None:
        raise LookupError("Person cluster not found.")
    return _serialize_person_row(row)


def update_person(
    pconn: sqlite3.Connection,
    person_id: int,
    *,
    name: Optional[str] = None,
    hidden: Optional[bool] = None,
    cover_face_id: Optional[int] = None,
) -> Dict[str, Any]:
    existing = pconn.execute("SELECT * FROM photo_people WHERE id = ?", (int(person_id),)).fetchone()
    if existing is None:
        raise LookupError("Person cluster not found.")

    updates: List[str] = []
    params: List[Any] = []
    fts_dirty = False
    if name is not None:
        updates.append("name = ?")
        params.append(name.strip())
        fts_dirty = True
    if hidden is not None:
        updates.append("hidden = ?")
        params.append(1 if hidden else 0)
        fts_dirty = True
    if cover_face_id is not None:
        updates.append("cover_face_id = ?")
        params.append(int(cover_face_id))

    if updates:
        updates.append("updated_at = ?")
        params.append(datetime.now(timezone.utc).isoformat())
        params.append(int(person_id))
        pconn.execute(f"UPDATE photo_people SET {', '.join(updates)} WHERE id = ?", params)

        if fts_dirty:
            pids = [
                int(r["photo_id"])
                for r in pconn.execute(
                    "SELECT DISTINCT photo_id FROM photo_faces WHERE person_id = ?",
                    (int(person_id),),
                ).fetchall()
            ]
            for pid in pids:
                sync_photo_fts(pconn, pid)
        pconn.commit()

    return _fetch_single_person(pconn, int(person_id))


def merge_people(
    pconn: sqlite3.Connection,
    source_ids: List[int],
    target_id: int,
) -> Dict[str, Any]:
    target = pconn.execute("SELECT * FROM photo_people WHERE id = ?", (int(target_id),)).fetchone()
    if target is None:
        raise LookupError("Target person not found.")

    clean_sources = [int(s) for s in source_ids if int(s) > 0 and int(s) != int(target_id)]
    if not clean_sources:
        return _fetch_single_person(pconn, int(target_id))

    ph = ",".join("?" for _ in clean_sources)
    affected_photos = [
        int(r["photo_id"])
        for r in pconn.execute(
            f"SELECT DISTINCT photo_id FROM photo_faces WHERE person_id IN ({ph})",
            clean_sources,
        ).fetchall()
    ]

    pconn.execute(
        f"UPDATE photo_faces SET person_id = ? WHERE person_id IN ({ph})",
        [int(target_id), *clean_sources],
    )
    pconn.execute(f"DELETE FROM photo_people WHERE id IN ({ph})", clean_sources)
    pconn.execute(
        "UPDATE photo_people SET updated_at = ? WHERE id = ?",
        (datetime.now(timezone.utc).isoformat(), int(target_id)),
    )
    for pid in affected_photos:
        sync_photo_fts(pconn, pid)
    pconn.commit()
    return _fetch_single_person(pconn, int(target_id))


def get_photo_faces(pconn: sqlite3.Connection, photo_id: int) -> List[Dict[str, Any]]:
    rows = pconn.execute(
        """
        SELECT pf.id AS face_id, pf.photo_id, pf.person_id, pf.bbox_json, pf.confidence,
               COALESCE(pp.name, '') AS person_name,
               COALESCE(pp.hidden, 0) AS person_hidden
        FROM photo_faces pf
        LEFT JOIN photo_people pp ON pp.id = pf.person_id
        WHERE pf.photo_id = ?
        ORDER BY pf.confidence DESC, pf.id ASC
        """,
        (int(photo_id),),
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        try:
            bbox = json.loads(str(r["bbox_json"] or "[]"))
            if not isinstance(bbox, list):
                bbox = []
        except Exception:
            bbox = []
        out.append(
            {
                "face_id": int(r["face_id"]),
                "photo_id": int(r["photo_id"]),
                "person_id": int(r["person_id"]) if r["person_id"] is not None else None,
                "person_name": str(r["person_name"] or ""),
                "person_hidden": bool(r["person_hidden"]),
                "bbox": bbox,
                "confidence": float(r["confidence"] or 0.0),
            }
        )
    return out
