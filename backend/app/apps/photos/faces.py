from __future__ import annotations

import concurrent.futures
from datetime import datetime, timezone
import gc
import importlib.util
import json
import os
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
    "photos_per_sec": 0.0,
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
        mtcnn = MTCNN(
            keep_all=True,
            device=device,
            thresholds=[0.7, 0.8, 0.85],
            min_face_size=36,
            factor=0.709,
        ).eval()
        resnet = InceptionResnetV1(pretrained="vggface2").eval().to(device)
        _FACE_MODELS = (mtcnn, resnet, device)
        return _FACE_MODELS


def unload_face_models() -> None:
    """Release cached MTCNN + InceptionResnetV1 models and free CUDA VRAM."""
    global _FACE_MODELS
    with _FACE_MODEL_LOCK:
        if _FACE_MODELS is None:
            return
        _FACE_MODELS = None
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _is_gpu_contended() -> bool:
    try:
        from ..chef.photo_painter import is_flux_painter_busy

        return bool(is_flux_painter_busy())
    except Exception:
        return False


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
        return img.resize((size, size), Image.Resampling.BILINEAR)
    cropped = img.crop((left, top, right, bottom))
    return cropped.resize((size, size), Image.Resampling.BILINEAR)


def _fast_detect_boxes(det_img: Image.Image, mtcnn: Any, device: str) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Vectorized GPU MTCNN detector using torchvision roi_align & Stage-1 proposal capping."""
    import torch
    from torchvision.ops import batched_nms, roi_align
    from facenet_pytorch.models.utils.detect_face import (
        bbreg,
        fixed_batch_process,
        generateBoundingBox,
        imresample,
        rerec,
    )

    try:
        arr = np.asarray(det_img, dtype=np.uint8)
        imgs_raw = torch.as_tensor(arr.copy(), device=device).permute(2, 0, 1).unsqueeze(0).float()
        imgs_norm = (imgs_raw - 127.5) * 0.0078125
        _, _, h, w = imgs_raw.shape

        minsize = float(mtcnn.min_face_size)
        factor = float(mtcnn.factor)
        thresh = mtcnn.thresholds
        m = 12.0 / minsize
        minl = min(h, w) * m
        scales: List[float] = []
        scale_i = m
        while minl >= 12:
            scales.append(scale_i)
            scale_i *= factor
            minl *= factor
        if not scales:
            return None, None

        stage1_boxes: List[torch.Tensor] = []
        stage1_inds: List[torch.Tensor] = []
        for sc in scales:
            nh = max(12, int(h * sc + 1))
            nw = max(12, int(w * sc + 1))
            im_data = (imresample(imgs_raw, (nh, nw)) - 127.5) * 0.0078125
            reg, probs = mtcnn.pnet(im_data)
            b_sc, i_sc = generateBoundingBox(reg, probs[:, 1], sc, thresh[0])
            if b_sc.numel() == 0:
                continue
            keep = batched_nms(b_sc[:, :4], b_sc[:, 4], i_sc, 0.5)
            stage1_boxes.append(b_sc[keep])
            stage1_inds.append(i_sc[keep])

        if not stage1_boxes:
            return None, None

        boxes = torch.cat(stage1_boxes, dim=0)
        image_inds = torch.cat(stage1_inds, dim=0)
        keep = batched_nms(boxes[:, :4], boxes[:, 4], image_inds, 0.7)
        boxes = boxes[keep]
        image_inds = image_inds[keep]
        if boxes.numel() == 0:
            return None, None

        # Cap P-Net proposals so dense textures never cause GPU/Python stalls
        if boxes.shape[0] > 256:
            top_idx = torch.topk(boxes[:, 4], 256).indices
            boxes = boxes[top_idx]
            image_inds = image_inds[top_idx]

        regw = boxes[:, 2] - boxes[:, 0]
        regh = boxes[:, 3] - boxes[:, 1]
        qq1 = boxes[:, 0] + boxes[:, 5] * regw
        qq2 = boxes[:, 1] + boxes[:, 6] * regh
        qq3 = boxes[:, 2] + boxes[:, 7] * regw
        qq4 = boxes[:, 3] + boxes[:, 8] * regh
        boxes = rerec(torch.stack([qq1, qq2, qq3, qq4, boxes[:, 4]], dim=1))

        # Clamp Stage-1 boxes and batch Stage-2 R-Net via roi_align
        rois = boxes[:, :4].clone()
        rois[:, 0].clamp_(0, max(1, w - 1))
        rois[:, 1].clamp_(0, max(1, h - 1))
        rois[:, 2].clamp_(0, max(1, w))
        rois[:, 3].clamp_(0, max(1, h))
        valid = (rois[:, 2] > rois[:, 0] + 1) & (rois[:, 3] > rois[:, 1] + 1)
        boxes = boxes[valid]
        rois = rois[valid]
        image_inds = image_inds[valid]
        if boxes.numel() == 0:
            return None, None

        crops24 = roi_align(imgs_norm, [rois], output_size=(24, 24), spatial_scale=1.0, sampling_ratio=2, aligned=True)
        out2 = fixed_batch_process(crops24, mtcnn.rnet)
        out0 = out2[0].permute(1, 0)
        out1 = out2[1].permute(1, 0)
        score = out1[1, :]
        ipass = score > thresh[1]
        if not bool(ipass.any()):
            return None, None
        boxes = torch.cat((boxes[ipass, :4], score[ipass].unsqueeze(1)), dim=1)
        image_inds = image_inds[ipass]
        mv = out0[:, ipass].permute(1, 0)

        keep = batched_nms(boxes[:, :4], boxes[:, 4], image_inds, 0.7)
        boxes = rerec(bbreg(boxes[keep], mv[keep]))

        # Stage-3 O-Net via roi_align
        rois3 = boxes[:, :4].clone()
        rois3[:, 0].clamp_(0, max(1, w - 1))
        rois3[:, 1].clamp_(0, max(1, h - 1))
        rois3[:, 2].clamp_(0, max(1, w))
        rois3[:, 3].clamp_(0, max(1, h))
        valid3 = (rois3[:, 2] > rois3[:, 0] + 1) & (rois3[:, 3] > rois3[:, 1] + 1)
        boxes = boxes[valid3]
        rois3 = rois3[valid3]
        if boxes.numel() == 0:
            return None, None

        crops48 = roi_align(imgs_norm, [rois3], output_size=(48, 48), spatial_scale=1.0, sampling_ratio=2, aligned=True)
        out3 = fixed_batch_process(crops48, mtcnn.onet)
        out3_0 = out3[0].permute(1, 0)
        out3_2 = out3[2].permute(1, 0)
        score3 = out3_2[1, :]
        ipass3 = score3 > thresh[2]
        if not bool(ipass3.any()):
            return None, None
        boxes3 = torch.cat((boxes[ipass3, :4], score3[ipass3].unsqueeze(1)), dim=1)
        mv3 = out3_0[:, ipass3].permute(1, 0)
        boxes3 = bbreg(boxes3, mv3)
        inds3 = torch.zeros(boxes3.shape[0], dtype=torch.int64, device=device)
        keep3 = batched_nms(boxes3[:, :4], boxes3[:, 4], inds3, 0.65)
        boxes3 = boxes3[keep3]
        if boxes3.numel() == 0:
            return None, None
        return (
            boxes3[:, :4].detach().cpu().numpy(),
            boxes3[:, 4].detach().cpu().numpy(),
        )
    except Exception:
        return mtcnn.detect(det_img)


def _load_detection_image(image_path: Path, max_side: int = 960) -> Optional[Image.Image]:
    if not image_path.exists():
        return None
    try:
        with Image.open(image_path) as raw_im:
            img = ImageOps.exif_transpose(raw_im).convert("RGB")
            ow, oh = img.size
            if ow < 32 or oh < 32:
                return None
            if max(ow, oh) > max_side:
                scale = max_side / float(max(ow, oh))
                return img.resize(
                    (max(1, int(round(ow * scale))), max(1, int(round(oh * scale)))),
                    Image.Resampling.BILINEAR,
                )
            return img
    except Exception:
        return None


def _detect_and_embed_loaded(det_img: Image.Image) -> List[Dict[str, Any]]:
    import torch

    mtcnn, resnet, device = _get_face_models()
    dw, dh = det_img.size
    with torch.inference_mode():
        boxes, probs = _fast_detect_boxes(det_img, mtcnn, device)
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
    with torch.inference_mode():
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


def detect_and_embed_faces(image_path: Path) -> List[Dict[str, Any]]:
    """Run offline vectorized MTCNN face detection + InceptionResnetV1 512-d embeddings on one image."""
    det_img = _load_detection_image(image_path, max_side=960)
    if det_img is None:
        return []
    return _detect_and_embed_loaded(det_img)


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
    """Assign unassigned face embeddings to existing people or new clusters via vectorized cosine similarity."""
    now_iso = datetime.now(timezone.utc).isoformat()
    named_pids = {
        int(r["id"])
        for r in pconn.execute(
            "SELECT id FROM photo_people WHERE hidden = 0 AND TRIM(name) != ''"
        ).fetchall()
    }
    rows = pconn.execute(
        "SELECT id, photo_id, person_id, embedding_blob, confidence FROM photo_faces ORDER BY id ASC"
    ).fetchall()

    # Build running unit centroids per existing person_id
    person_sums: Dict[int, np.ndarray] = {}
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

    existing_pids: List[int] = []
    centroid_vecs: List[np.ndarray] = []
    for pid, svec in person_sums.items():
        nrm = float(np.linalg.norm(svec))
        if nrm > 1e-8 and svec.shape == (512,):
            existing_pids.append(pid)
            centroid_vecs.append((svec / nrm).astype(np.float32))

    assigned = 0
    new_people = 0
    touched_named_photos: set[int] = set()

    # Vectorized Pass 1: match all unassigned faces against existing centroids via single matrix multiply
    still_unassigned: List[Tuple[int, int, np.ndarray, float]] = []
    if unassigned and centroid_vecs:
        centroid_mat = np.stack(centroid_vecs, axis=0)
        valid_u = [u for u in unassigned if u[2].shape == (512,)]
        other_u = [u for u in unassigned if u[2].shape != (512,)]
        if valid_u:
            u_mat = np.stack([u[2] for u in valid_u], axis=0)
            sims = u_mat @ centroid_mat.T
            best_cols = np.argmax(sims, axis=1)
            best_vals = sims[np.arange(len(valid_u)), best_cols]
            updates_p1: List[Tuple[int, int]] = []
            for idx_u, (fid, photo_id, vec, conf) in enumerate(valid_u):
                sim_val = float(best_vals[idx_u])
                if sim_val >= threshold:
                    best_pid = existing_pids[int(best_cols[idx_u])]
                    updates_p1.append((best_pid, int(fid)))
                    assigned += 1
                    if best_pid in named_pids:
                        touched_named_photos.add(int(photo_id))
                else:
                    still_unassigned.append((fid, photo_id, vec, conf))
            if updates_p1:
                pconn.executemany("UPDATE photo_faces SET person_id = ? WHERE id = ?", updates_p1)
        still_unassigned.extend(other_u)
    else:
        still_unassigned = unassigned

    # Vectorized Pass 2: greedily form new clusters with vector dot products
    clusters: List[Dict[str, Any]] = []
    cluster_centroids: List[np.ndarray] = []
    for fid, photo_id, vec, conf in still_unassigned:
        best_idx: Optional[int] = None
        best_sim = -1.0
        if cluster_centroids and vec.shape == (512,):
            c_mat = np.stack(cluster_centroids, axis=0)
            sims = c_mat @ vec
            best_idx = int(np.argmax(sims))
            best_sim = float(sims[best_idx])
        if best_idx is not None and best_sim >= threshold:
            cl = clusters[best_idx]
            cl["members"].append((fid, photo_id, conf))
            cl["sum"] = cl["sum"] + vec
            nrm = float(np.linalg.norm(cl["sum"]))
            if nrm > 1e-8:
                cluster_centroids[best_idx] = (cl["sum"] / nrm).astype(np.float32)
        else:
            clusters.append({"sum": vec.copy(), "members": [(fid, photo_id, conf)]})
            cluster_centroids.append(vec.copy())

    updates_p2: List[Tuple[int, int]] = []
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
        for fid, _photo_id, _ in members:
            updates_p2.append((new_pid, int(fid)))
            assigned += 1

    if updates_p2:
        pconn.executemany("UPDATE photo_faces SET person_id = ? WHERE id = ?", updates_p2)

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

    for photo_id in touched_named_photos:
        sync_photo_fts(pconn, int(photo_id))

    pconn.commit()
    return {"assigned": assigned, "new_people": new_people}


def _store_face_detections(
    pconn: sqlite3.Connection,
    faces_dir: Path,
    pid: int,
    detections: List[Dict[str, Any]],
    now_iso: str,
    *,
    delete_existing: bool,
) -> int:
    if delete_existing:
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

    found = 0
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
        found += 1
        avatar = d.get("avatar")
        if avatar is not None:
            try:
                avatar.save(faces_dir / f"{fid}.webp", format="WEBP", quality=82, method=0)
            except Exception:
                pass

    pconn.execute("UPDATE photos SET faces_scanned_at = ? WHERE id = ?", (now_iso, pid))
    return found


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
                photos_per_sec=0.0,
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

            if detector is not None:
                # Deterministic custom-detector path (unit tests & custom hooks)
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
                    faces_found += _store_face_detections(
                        pconn, faces_dir, pid, detections, now_iso, delete_existing=True
                    )
                    scanned += 1
                    if scanned % 25 == 0:
                        pconn.commit()
                    elapsed = max(0.05, time.monotonic() - t0)
                    rate = idx / elapsed
                    eta = round((total_cand - idx) / rate, 1) if rate > 0 and idx < total_cand else 0.0
                    _update_face_scan_progress(
                        processed=idx,
                        scanned=scanned,
                        faces_found=faces_found,
                        photos_per_sec=round(rate, 1),
                        eta_sec=eta,
                    )
            else:
                # Production pipelined path: multi-threaded CPU decode + GPU vectorized detection + FLUX contention yield
                decode_workers = min(6, max(2, os.cpu_count() or 4))

                def _prefetch_item(row_item: sqlite3.Row) -> Tuple[int, Optional[Image.Image]]:
                    r_pid = int(row_item["id"])
                    lg_thumb = thumbs_dir / "lg" / f"{r_pid}.webp"
                    src = lg_thumb if lg_thumb.exists() else (active_root / str(row_item["rel_path"]))
                    return r_pid, _load_detection_image(src, max_side=960)

                processed_idx = 0
                with concurrent.futures.ThreadPoolExecutor(max_workers=decode_workers) as pool:
                    for chunk_start in range(0, total_cand, 32):
                        # Yield briefly if Chef's FLUX.1-schnell painter holds GPU VRAM
                        wait_ticks = 0
                        while _is_gpu_contended() and wait_ticks < 30:
                            _update_face_scan_progress(phase="waiting_gpu")
                            time.sleep(1.0)
                            wait_ticks += 1
                        _update_face_scan_progress(phase="scanning")

                        chunk = candidates[chunk_start : chunk_start + 32]
                        decoded_pairs = list(pool.map(_prefetch_item, chunk))
                        for pid, det_img in decoded_pairs:
                            processed_idx += 1
                            now_iso = datetime.now(timezone.utc).isoformat()
                            detections = []
                            if det_img is not None:
                                try:
                                    detections = _detect_and_embed_loaded(det_img)
                                except Exception:
                                    detections = []
                            faces_found += _store_face_detections(
                                pconn, faces_dir, pid, detections, now_iso, delete_existing=rescan
                            )
                            scanned += 1
                            if scanned % 50 == 0:
                                pconn.commit()
                            elapsed = max(0.05, time.monotonic() - t0)
                            rate = processed_idx / elapsed
                            eta = round((total_cand - processed_idx) / rate, 1) if rate > 0 and processed_idx < total_cand else 0.0
                            _update_face_scan_progress(
                                processed=processed_idx,
                                scanned=scanned,
                                faces_found=faces_found,
                                photos_per_sec=round(rate, 1),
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
            final_elapsed = max(0.05, time.monotonic() - t0)
            _update_face_scan_progress(
                running=False,
                phase="done",
                processed=total_cand,
                scanned=scanned,
                faces_found=faces_found,
                new_people=new_people,
                remaining=remaining,
                photos_per_sec=round(scanned / final_elapsed, 1),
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
            if detector is None:
                unload_face_models()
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
                "photos_per_sec": 0.0,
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
