from __future__ import annotations

from datetime import datetime, timezone
import gc
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

from .db import (
    _loads_list,
    get_photos_connection,
    init_photos_db,
    photos_thumbs_dir,
    row_to_photo_item,
)

VISUAL_MODEL_NAME = "siglip_base_patch16_224"
HF_SIGLIP_MODEL_ID = "google/siglip-base-patch16-224"
_RESNET_FALLBACK_MODEL_NAME = "resnet50_imagenet"

_VISUAL_MODEL_LOCK = threading.Lock()
_VISUAL_MODEL_BUNDLE: Optional[Tuple[Any, Any, str, str]] = None

_TEXT_MODEL_LOCK = threading.Lock()
_TEXT_MODEL_BUNDLE: Optional[Tuple[Any, Any]] = None

_VIS_STATE_LOCK = threading.Lock()
_VIS_EXEC_LOCK = threading.Lock()
_VIS_PROGRESS: Dict[str, Any] = {
    "running": False,
    "phase": "idle",
    "total_candidates": 0,
    "processed": 0,
    "indexed": 0,
    "remaining": 0,
    "photos_per_sec": 0.0,
    "eta_sec": None,
    "started_at": None,
    "finished_at": None,
    "last_error": "",
}

_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = {
    "the", "and", "with", "for", "that", "this", "from", "into", "near", "over",
    "under", "photo", "image", "picture", "shot", "view", "standing", "sitting",
    "looking", "wearing", "front", "side", "background", "foreground",
}


def is_visual_engine_available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("torchvision") is not None
    )


def _update_vis_progress(**kwargs: Any) -> None:
    with _VIS_STATE_LOCK:
        _VIS_PROGRESS.update(kwargs)


def get_visual_index_status(pconn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    with _VIS_STATE_LOCK:
        prog = dict(_VIS_PROGRESS)
    indexed_count = 0
    total_photos = 0
    if pconn is not None:
        row = pconn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM photos WHERE trashed = 0) AS total_photos,
                (SELECT COUNT(*) FROM photo_visual_embeddings ve JOIN photos p ON p.id = ve.photo_id WHERE p.trashed = 0) AS indexed_count
            """
        ).fetchone()
        if row is not None:
            total_photos = int(row["total_photos"] or 0)
            indexed_count = int(row["indexed_count"] or 0)
    return {
        "available": is_visual_engine_available(),
        "model": VISUAL_MODEL_NAME,
        "indexed": indexed_count,
        "total": total_photos,
        "progress": prog,
    }


def _is_gpu_contended() -> bool:
    try:
        from ..chef.photo_painter import is_flux_painter_busy

        return bool(is_flux_painter_busy())
    except Exception:
        return False


def is_semantic_text_available() -> bool:
    return (
        importlib.util.find_spec("torch") is not None
        and importlib.util.find_spec("transformers") is not None
    )


def _get_visual_model() -> Tuple[Any, Any, str, str]:
    global _VISUAL_MODEL_BUNDLE
    with _VISUAL_MODEL_LOCK:
        if _VISUAL_MODEL_BUNDLE is not None:
            return _VISUAL_MODEL_BUNDLE
        from ...core.mem_guard import cap_torch_threads

        cap_torch_threads()
        import torch

        device = "cuda" if torch.cuda.is_available() else "cpu"
        if is_semantic_text_available():
            try:
                from transformers import AutoModel, AutoProcessor

                processor = AutoProcessor.from_pretrained(HF_SIGLIP_MODEL_ID)
                model = AutoModel.from_pretrained(HF_SIGLIP_MODEL_ID).eval().to(device)
                _VISUAL_MODEL_BUNDLE = (model, processor, device, "siglip")
                return _VISUAL_MODEL_BUNDLE
            except Exception:
                pass

        from torchvision import models, transforms

        try:
            weights = models.ResNet50_Weights.DEFAULT
            model = models.resnet50(weights=weights)
            transform = weights.transforms()
        except Exception:
            model = models.resnet50(pretrained=True)
            transform = transforms.Compose(
                [
                    transforms.Resize(256),
                    transforms.CenterCrop(224),
                    transforms.ToTensor(),
                    transforms.Normalize(
                        mean=[0.485, 0.456, 0.406],
                        std=[0.229, 0.224, 0.225],
                    ),
                ]
            )
        model.fc = torch.nn.Identity()
        model = model.eval().to(device)
        _VISUAL_MODEL_BUNDLE = (model, transform, device, "resnet")
        return _VISUAL_MODEL_BUNDLE


def _get_text_model() -> Tuple[Any, Any]:
    global _TEXT_MODEL_BUNDLE
    with _TEXT_MODEL_LOCK:
        if _TEXT_MODEL_BUNDLE is not None:
            return _TEXT_MODEL_BUNDLE
        from ...core.mem_guard import cap_torch_threads

        cap_torch_threads()
        from transformers import AutoModel, AutoProcessor

        processor = AutoProcessor.from_pretrained(HF_SIGLIP_MODEL_ID)
        model = AutoModel.from_pretrained(HF_SIGLIP_MODEL_ID).eval().to("cpu")
        _TEXT_MODEL_BUNDLE = (model, processor)
        return _TEXT_MODEL_BUNDLE


def unload_text_model() -> None:
    global _TEXT_MODEL_BUNDLE
    from ...core.mem_guard import trim_process_memory

    with _TEXT_MODEL_LOCK:
        if _TEXT_MODEL_BUNDLE is None:
            return
        _TEXT_MODEL_BUNDLE = None
    trim_process_memory()


def encode_text_query(query: str) -> np.ndarray:
    """Encode a natural-language query on CPU (0 VRAM) into a normalized SigLIP vector."""
    clean = (query or "").strip()
    if not clean:
        raise ValueError("Search query cannot be empty.")
    import torch

    model, processor = _get_text_model()
    inputs = processor(text=[clean], padding="max_length", truncation=True, return_tensors="pt")
    with torch.inference_mode():
        out = model.get_text_features(**inputs)
        if hasattr(out, "pooler_output"):
            out = out.pooler_output
        vec = out.detach().cpu().numpy().astype(np.float32)[0]
    norm = float(np.linalg.norm(vec))
    return (vec / max(norm, 1e-8)).astype(np.float32)


def _encode_image_pil_batch(model: Any, processor: Any, device: str, kind: str, imgs: List[Image.Image]) -> np.ndarray:
    import torch

    if kind == "siglip":
        inputs = processor(images=imgs, return_tensors="pt")
        pixel_values = inputs["pixel_values"].to(device)
        with torch.inference_mode():
            out = model.get_image_features(pixel_values=pixel_values)
            if hasattr(out, "pooler_output"):
                out = out.pooler_output
            feats = out.detach().cpu().numpy().astype(np.float32)
    else:
        tensors = [processor(im) for im in imgs]
        batch_t = torch.stack(tensors, dim=0).to(device)
        with torch.inference_mode():
            feats = model(batch_t).detach().cpu().numpy().astype(np.float32)
    norms = np.maximum(np.linalg.norm(feats, axis=1, keepdims=True), 1e-8)
    return (feats / norms).astype(np.float32)


def unload_visual_model() -> None:
    global _VISUAL_MODEL_BUNDLE
    from ...core.mem_guard import trim_process_memory

    with _VISUAL_MODEL_LOCK:
        if _VISUAL_MODEL_BUNDLE is None:
            return
        _VISUAL_MODEL_BUNDLE = None
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass
    trim_process_memory()


def _load_preview_rgb(root: Path, row: sqlite3.Row) -> Optional[Image.Image]:
    pid = int(row["id"])
    thumbs_dir = photos_thumbs_dir(root)
    candidates = [
        thumbs_dir / "sm" / f"{pid}.webp",
        thumbs_dir / "lg" / f"{pid}.webp",
        root / str(row["rel_path"] or ""),
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            with Image.open(path) as im:
                rgb = ImageOps.exif_transpose(im).convert("RGB")
                rgb.load()
                return rgb
        except Exception:
            continue
    return None


def index_visual_embeddings_batch(
    root: Path,
    *,
    limit: int = 2000,
    recompute: bool = False,
) -> Dict[str, Any]:
    """Compute and store L2-normalized ResNet50 thumbnail embeddings for unindexed active photos."""
    if not is_visual_engine_available():
        raise RuntimeError("PyTorch/torchvision visual embedding engine is not installed.")
    if not _VIS_EXEC_LOCK.acquire(blocking=False):
        raise RuntimeError("Visual similarity indexing is already running.")

    try:
        started_iso = datetime.now(timezone.utc).isoformat()
        t_start = time.monotonic()
        init_photos_db(root)
        pconn = get_photos_connection(root)
        try:
            where = "trashed = 0" if recompute else (
                "trashed = 0 AND id NOT IN (SELECT photo_id FROM photo_visual_embeddings WHERE model = ?)"
            )
            params: Tuple[Any, ...] = (int(limit),) if recompute else (VISUAL_MODEL_NAME, int(limit))
            rows = pconn.execute(
                f"SELECT id, rel_path, media_type FROM photos WHERE {where} ORDER BY captured_at DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
        finally:
            pconn.close()

        total = len(rows)
        _update_vis_progress(
            running=True,
            phase="loading_model" if total > 0 else "done",
            total_candidates=total,
            processed=0,
            indexed=0,
            remaining=total,
            photos_per_sec=0.0,
            eta_sec=None,
            started_at=started_iso,
            finished_at=None,
            last_error="",
        )
        if total == 0:
            _update_vis_progress(
                running=False,
                phase="done",
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            return {"processed": 0, "indexed": 0}

        if _is_gpu_contended():
            _update_vis_progress(
                running=False,
                phase="error",
                last_error="GPU is busy with Flux Painter; try again in a moment.",
                finished_at=datetime.now(timezone.utc).isoformat(),
            )
            return {"processed": 0, "indexed": 0}

        import torch

        model, transform, device, kind = _get_visual_model()
        stored_model = VISUAL_MODEL_NAME if kind == "siglip" else _RESNET_FALLBACK_MODEL_NAME
        batch_size = 64 if device == "cuda" else 16
        processed = 0
        indexed = 0

        _update_vis_progress(phase="indexing")
        pconn_w = get_photos_connection(root)
        try:
            for offset in range(0, total, batch_size):
                chunk = rows[offset : offset + batch_size]
                imgs: List[Image.Image] = []
                chunk_ids: List[int] = []
                for r in chunk:
                    img = _load_preview_rgb(root, r)
                    processed += 1
                    if img is None:
                        continue
                    imgs.append(img)
                    chunk_ids.append(int(r["id"]))

                if imgs:
                    unit = _encode_image_pil_batch(model, transform, device, kind, imgs)
                    now_iso = datetime.now(timezone.utc).isoformat()
                    up_rows = [
                        (
                            pid,
                            stored_model,
                            int(unit.shape[1]),
                            unit[idx].astype(np.float16).tobytes(),
                            now_iso,
                        )
                        for idx, pid in enumerate(chunk_ids)
                    ]
                    pconn_w.executemany(
                        """
                        INSERT INTO photo_visual_embeddings (photo_id, model, dim, embedding_blob, updated_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(photo_id) DO UPDATE SET
                            model = excluded.model,
                            dim = excluded.dim,
                            embedding_blob = excluded.embedding_blob,
                            updated_at = excluded.updated_at
                        """,
                        up_rows,
                    )
                    pconn_w.commit()
                    indexed += len(up_rows)

                elapsed = max(0.05, time.monotonic() - t_start)
                pps = processed / elapsed
                rem = max(0, total - processed)
                eta = int(round(rem / pps)) if pps > 0.01 else None
                _update_vis_progress(
                    processed=processed,
                    indexed=indexed,
                    remaining=rem,
                    photos_per_sec=round(pps, 2),
                    eta_sec=eta,
                )
        finally:
            pconn_w.close()
            unload_visual_model()

        _update_vis_progress(
            running=False,
            phase="done",
            remaining=0,
            eta_sec=0,
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        return {"processed": processed, "indexed": indexed}
    except Exception as exc:
        _update_vis_progress(
            running=False,
            phase="error",
            last_error=str(exc),
            finished_at=datetime.now(timezone.utc).isoformat(),
        )
        raise
    finally:
        _VIS_EXEC_LOCK.release()


def index_visual_embeddings_for_ids(
    root: Path,
    photo_ids: List[int],
) -> Dict[str, Any]:
    """Incrementally compute ResNet50 thumbnail embeddings for specific newly added photo IDs."""
    clean_ids = sorted({int(pid) for pid in photo_ids if int(pid) > 0})
    if not clean_ids or not is_visual_engine_available() or _is_gpu_contended():
        return {"indexed": 0, "skipped": True}
    if not _VIS_EXEC_LOCK.acquire(blocking=False):
        return {"indexed": 0, "skipped": True}

    try:
        init_photos_db(root)
        pconn = get_photos_connection(root)
        try:
            ph = ",".join("?" for _ in clean_ids)
            rows = pconn.execute(
                f"""
                SELECT id, rel_path, media_type FROM photos
                WHERE trashed = 0 AND id IN ({ph})
                  AND id NOT IN (SELECT photo_id FROM photo_visual_embeddings WHERE model = ?)
                """,
                [*clean_ids, VISUAL_MODEL_NAME],
            ).fetchall()
        finally:
            pconn.close()

        if not rows or _is_gpu_contended():
            return {"indexed": 0, "skipped": bool(_is_gpu_contended())}

        import torch

        model, transform, device, kind = _get_visual_model()
        stored_model = VISUAL_MODEL_NAME if kind == "siglip" else _RESNET_FALLBACK_MODEL_NAME
        batch_size = 64 if device == "cuda" else 16
        indexed = 0
        pconn_w = get_photos_connection(root)
        try:
            for offset in range(0, len(rows), batch_size):
                chunk = rows[offset : offset + batch_size]
                imgs: List[Image.Image] = []
                chunk_ids: List[int] = []
                for r in chunk:
                    img = _load_preview_rgb(root, r)
                    if img is None:
                        continue
                    imgs.append(img)
                    chunk_ids.append(int(r["id"]))
                if not imgs:
                    continue
                unit = _encode_image_pil_batch(model, transform, device, kind, imgs)
                now_iso = datetime.now(timezone.utc).isoformat()
                up_rows = [
                    (
                        pid,
                        stored_model,
                        int(unit.shape[1]),
                        unit[idx].astype(np.float16).tobytes(),
                        now_iso,
                    )
                    for idx, pid in enumerate(chunk_ids)
                ]
                pconn_w.executemany(
                    """
                    INSERT INTO photo_visual_embeddings (photo_id, model, dim, embedding_blob, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(photo_id) DO UPDATE SET
                        model = excluded.model,
                        dim = excluded.dim,
                        embedding_blob = excluded.embedding_blob,
                        updated_at = excluded.updated_at
                    """,
                    up_rows,
                )
                pconn_w.commit()
                indexed += len(up_rows)
        finally:
            pconn_w.close()
            unload_visual_model()

        return {"indexed": indexed, "skipped": False}
    finally:
        _VIS_EXEC_LOCK.release()


def start_background_visual_index(root: Path, *, limit: int = 2000, recompute: bool = False) -> Dict[str, Any]:
    with _VIS_STATE_LOCK:
        if _VIS_PROGRESS["running"]:
            return dict(_VIS_PROGRESS)

    def _runner() -> None:
        try:
            index_visual_embeddings_batch(root, limit=limit, recompute=recompute)
        except Exception:
            pass

    t = threading.Thread(target=_runner, name="darkroom-visual-index", daemon=True)
    t.start()
    time.sleep(0.05)
    return get_visual_index_status()


def _parse_palette_rgb(palette_json: str) -> List[Tuple[float, float, float]]:
    try:
        raw = json.loads(palette_json or "[]")
    except Exception:
        return []
    out: List[Tuple[float, float, float]] = []
    if not isinstance(raw, list):
        return out
    for hx in raw[:5]:
        s = str(hx or "").strip().lstrip("#")
        if len(s) != 6:
            continue
        try:
            out.append((int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0))
        except ValueError:
            continue
    return out


def _palette_similarity(p1: List[Tuple[float, float, float]], p2: List[Tuple[float, float, float]]) -> float:
    if not p1 or not p2:
        return 0.0
    sims: List[float] = []
    max_dist = 1.7320508  # sqrt(3)
    for r1, g1, b1 in p1:
        best_d = max_dist
        for r2, g2, b2 in p2:
            d = ((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2) ** 0.5
            if d < best_d:
                best_d = d
        sims.append(max(0.0, 1.0 - (best_d / max_dist)))
    return sum(sims) / len(sims)


def _dhash_similarity(h1: str, h2: str) -> float:
    if len(h1) != 16 or len(h2) != 16:
        return 0.0
    try:
        dist = (int(h1, 16) ^ int(h2, 16)).bit_count()
        return max(0.0, 1.0 - (dist / 64.0))
    except ValueError:
        return 0.0


def _token_set(ai_tags_json: str, user_tags_json: str, ai_caption: str) -> set[str]:
    tokens: set[str] = set()
    for t in (*_loads_list(ai_tags_json), *_loads_list(user_tags_json)):
        for w in _WORD_RE.findall(t.lower()):
            if w not in _STOPWORDS:
                tokens.add(w)
    for w in _WORD_RE.findall((ai_caption or "").lower()):
        if w not in _STOPWORDS:
            tokens.add(w)
    return tokens


def _parse_ts(captured_at: str) -> Optional[float]:
    if not captured_at:
        return None
    try:
        dt = datetime.fromisoformat(captured_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def find_similar_photos(
    pconn: sqlite3.Connection,
    photo_id: int,
    *,
    mode: str = "hybrid",
    limit: int = 36,
    min_score: float = 0.22,
) -> Dict[str, Any]:
    clean_mode = (mode or "hybrid").strip().lower()
    if clean_mode not in ("hybrid", "visual", "people"):
        clean_mode = "hybrid"
    cap = max(1, min(100, int(limit)))

    anchor_row = pconn.execute(
        "SELECT * FROM photos WHERE id = ? AND trashed = 0",
        (int(photo_id),),
    ).fetchone()
    if anchor_row is None:
        raise LookupError(f"Photo #{photo_id} not found.")

    anchor_item = row_to_photo_item(anchor_row)
    vis_status = get_visual_index_status(pconn)

    # Load named/cluster person IDs per photo
    face_rows = pconn.execute(
        "SELECT photo_id, person_id FROM photo_faces WHERE person_id IS NOT NULL"
    ).fetchall()
    people_by_photo: Dict[int, set[int]] = {}
    for fr in face_rows:
        people_by_photo.setdefault(int(fr["photo_id"]), set()).add(int(fr["person_id"]))

    anchor_people = people_by_photo.get(int(photo_id), set())
    anchor_dhash = str(anchor_row["dhash"] or "")
    anchor_palette = _parse_palette_rgb(str(anchor_row["palette_json"] or ""))
    anchor_scene = str(anchor_row["ai_scene"] or "").strip().lower()
    anchor_tokens = _token_set(
        str(anchor_row["ai_tags_json"] or "[]"),
        str(anchor_row["user_tags_json"] or "[]"),
        str(anchor_row["ai_caption"] or ""),
    )
    anchor_loc = str(anchor_row["location_label"] or "").strip().lower()
    anchor_ts = _parse_ts(str(anchor_row["captured_at"] or ""))

    # Load visual embeddings if available
    ve_rows = pconn.execute("SELECT photo_id, dim, embedding_blob FROM photo_visual_embeddings").fetchall()
    anchor_vec: Optional[np.ndarray] = None
    vec_by_id: Dict[int, np.ndarray] = {}
    for vr in ve_rows:
        blob = vr["embedding_blob"]
        if not blob:
            continue
        arr = np.frombuffer(blob, dtype=np.float16).astype(np.float32)
        if arr.size == int(vr["dim"] or arr.size) and arr.size > 0:
            nrm = float(np.linalg.norm(arr))
            if nrm > 1e-8:
                uvec = (arr / nrm).astype(np.float32)
                pid_v = int(vr["photo_id"])
                if pid_v == int(photo_id):
                    anchor_vec = uvec
                else:
                    vec_by_id[pid_v] = uvec

    cand_rows = pconn.execute(
        "SELECT * FROM photos WHERE trashed = 0 AND id != ?",
        (int(photo_id),),
    ).fetchall()

    # Batch-compute visual similarities when anchor embedding is present
    visual_sims: Dict[int, float] = {}
    if anchor_vec is not None and vec_by_id:
        matching_ids = [pid_k for pid_k, v in vec_by_id.items() if v.shape == anchor_vec.shape]
        if matching_ids:
            mat = np.stack([vec_by_id[pid_k] for pid_k in matching_ids], axis=0)
            dots = mat @ anchor_vec
            for idx_m, pid_k in enumerate(matching_ids):
                # Map cosine [-1..1] -> [0..1] clamped, ResNet ReLU features are mostly [0.2..1.0]
                visual_sims[pid_k] = max(0.0, min(1.0, float(dots[idx_m])))

    scored_hits: List[Tuple[float, sqlite3.Row, List[str]]] = []
    for row in cand_rows:
        cid = int(row["id"])
        c_people = people_by_photo.get(cid, set())
        if clean_mode == "people" and anchor_people and not (anchor_people & c_people):
            continue

        vis_sim = visual_sims.get(cid)
        dh_sim = _dhash_similarity(anchor_dhash, str(row["dhash"] or ""))
        pal_sim = _palette_similarity(anchor_palette, _parse_palette_rgb(str(row["palette_json"] or "")))

        c_scene = str(row["ai_scene"] or "").strip().lower()
        scene_match = 1.0 if (anchor_scene and c_scene and anchor_scene == c_scene) else 0.0
        c_tokens = _token_set(
            str(row["ai_tags_json"] or "[]"),
            str(row["user_tags_json"] or "[]"),
            str(row["ai_caption"] or ""),
        )
        tok_jac = (len(anchor_tokens & c_tokens) / max(1, len(anchor_tokens | c_tokens))) if (anchor_tokens and c_tokens) else 0.0
        sem_sim = min(1.0, 0.45 * scene_match + 0.55 * min(1.0, tok_jac * 1.6))

        ppl_sim = (len(anchor_people & c_people) / max(1, len(anchor_people | c_people))) if (anchor_people and c_people) else 0.0

        c_loc = str(row["location_label"] or "").strip().lower()
        c_ts = _parse_ts(str(row["captured_at"] or ""))
        loc_match = 1.0 if (anchor_loc and c_loc and anchor_loc == c_loc) else 0.0
        time_close = 1.0 if (anchor_ts is not None and c_ts is not None and abs(anchor_ts - c_ts) <= 86400.0) else 0.0
        ctx_sim = min(1.0, 0.65 * loc_match + 0.35 * time_close)

        if clean_mode == "visual":
            if vis_sim is not None:
                score = 0.72 * vis_sim + 0.18 * dh_sim + 0.10 * pal_sim
            else:
                score = 0.62 * dh_sim + 0.38 * pal_sim
        elif clean_mode == "people":
            base_vis = vis_sim if vis_sim is not None else dh_sim
            score = 0.65 * ppl_sim + 0.20 * base_vis + 0.15 * max(sem_sim, ctx_sim)
        else:
            # Hybrid weights dynamically adapt to which signals exist
            if vis_sim is not None:
                score = 0.48 * vis_sim + 0.14 * dh_sim + 0.10 * pal_sim + 0.14 * sem_sim + 0.10 * ppl_sim + 0.04 * ctx_sim
            else:
                score = 0.28 * dh_sim + 0.20 * pal_sim + 0.28 * sem_sim + 0.16 * ppl_sim + 0.08 * ctx_sim

        if score < min_score and dh_sim < 0.84 and (vis_sim or 0.0) < 0.76:
            continue

        reasons: List[str] = []
        if vis_sim is not None and vis_sim >= 0.70:
            reasons.append(f"Visual {int(round(vis_sim * 100))}%")
        if dh_sim >= 0.84:
            reasons.append("Near-Duplicate")
        elif dh_sim >= 0.72:
            reasons.append("Similar Framing")
        if scene_match > 0:
            reasons.append(f"Scene: {str(row['ai_scene']).strip()}")
        if ppl_sim > 0:
            shared = len(anchor_people & c_people)
            reasons.append(f"{shared} Shared Person" if shared == 1 else f"{shared} Shared People")
        if tok_jac >= 0.18:
            reasons.append("Matching Tags")
        if pal_sim >= 0.82 and len(reasons) < 3:
            reasons.append("Similar Palette")
        if loc_match > 0 and len(reasons) < 4:
            reasons.append("Same Place")
        elif time_close > 0 and len(reasons) < 4:
            reasons.append("Same Day")
        if not reasons:
            reasons.append("Visual Tone Match")

        scored_hits.append((min(0.99, float(score)), row, reasons[:4]))

    scored_hits.sort(key=lambda t: (-t[0], -int(t[1]["favorite"] or 0), -int(t[1]["rating"] or 0), -int(t[1]["id"])))

    results: List[Dict[str, Any]] = []
    for score, row, reasons in scored_hits[:cap]:
        results.append(
            {
                "item": row_to_photo_item(row),
                "score": round(score, 4),
                "match_pct": int(round(score * 100)),
                "reasons": reasons,
            }
        )

    return {
        "anchor": anchor_item,
        "mode": clean_mode,
        "visual_index": vis_status,
        "results": results,
    }


def semantic_text_search(
    pconn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 48,
    min_score: float = 0.05,
) -> Dict[str, Any]:
    """Natural-language photo search using CPU SigLIP text embeddings (0 VRAM) + caption/tag boost."""
    clean_q = (query or "").strip()
    cap = max(1, min(120, int(limit)))
    total_row = pconn.execute("SELECT COUNT(*) FROM photos WHERE trashed = 0").fetchone()
    total_photos = int(total_row[0] if total_row else 0)
    ve_rows = pconn.execute(
        """
        SELECT ve.photo_id, ve.dim, ve.embedding_blob
        FROM photo_visual_embeddings ve
        JOIN photos p ON p.id = ve.photo_id
        WHERE p.trashed = 0 AND ve.model = ?
        """,
        (VISUAL_MODEL_NAME,),
    ).fetchall()
    indexed = len(ve_rows)

    if not clean_q:
        return {
            "query": clean_q,
            "model": VISUAL_MODEL_NAME,
            "visual_ready": indexed > 0,
            "indexed": indexed,
            "total": total_photos,
            "results": [],
        }

    q_tokens = _token_set("[]", "[]", clean_q)
    q_lower = clean_q.lower()
    visual_ready = False
    vis_scores: Dict[int, float] = {}

    if indexed > 0:
        try:
            q_vec = encode_text_query(clean_q)
            mat_ids: List[int] = []
            mat_rows: List[np.ndarray] = []
            for vr in ve_rows:
                blob = vr["embedding_blob"]
                if not blob:
                    continue
                arr = np.frombuffer(blob, dtype=np.float16).astype(np.float32)
                if arr.shape == q_vec.shape and arr.size > 0:
                    mat_ids.append(int(vr["photo_id"]))
                    mat_rows.append(arr)
            if mat_rows:
                mat = np.stack(mat_rows, axis=0)
                dots = mat @ q_vec
                # SigLIP cosine similarities typically fall in [-0.05..0.28]; stretch gently for intuitive display
                for idx_m, pid_k in enumerate(mat_ids):
                    raw_d = float(dots[idx_m])
                    vis_scores[pid_k] = max(0.0, min(1.0, (raw_d + 0.02) / 0.24))
                visual_ready = True
        except Exception:
            visual_ready = False

    cand_rows = pconn.execute("SELECT * FROM photos WHERE trashed = 0").fetchall()
    scored: List[Tuple[float, sqlite3.Row, List[str]]] = []
    for row in cand_rows:
        pid = int(row["id"])
        caption = str(row["ai_caption"] or "")
        scene = str(row["ai_scene"] or "")
        loc = str(row["location_label"] or "")
        tags_raw = f"{row['ai_tags_json'] or ''} {row['user_tags_json'] or ''} {caption} {scene} {loc}"
        haystack = tags_raw.lower()
        p_tokens = _token_set(str(row["ai_tags_json"] or "[]"), str(row["user_tags_json"] or "[]"), f"{caption} {scene} {loc}")
        tok_overlap = (len(q_tokens & p_tokens) / max(1, len(q_tokens))) if q_tokens else 0.0
        exact_hit = 1.0 if q_lower in haystack else 0.0
        kw_score = min(1.0, 0.55 * exact_hit + 0.65 * tok_overlap)

        v_sim = vis_scores.get(pid) if visual_ready else None
        if v_sim is not None:
            score = min(0.99, 0.80 * v_sim + 0.20 * kw_score)
        else:
            score = kw_score

        if score < min_score:
            continue

        reasons: List[str] = []
        if v_sim is not None and v_sim >= 0.25:
            reasons.append(f"Visual {int(round(v_sim * 100))}%")
        if exact_hit > 0:
            reasons.append("Exact text match")
        elif tok_overlap > 0:
            reasons.append("Matching tags/caption")
        if not reasons:
            reasons.append("Semantic match")
        scored.append((float(score), row, reasons[:3]))

    scored.sort(key=lambda t: (-t[0], -int(t[1]["favorite"] or 0), -int(t[1]["id"])))
    results = [
        {
            "item": row_to_photo_item(row),
            "score": round(sc, 4),
            "match_pct": int(round(sc * 100)),
            "reasons": reasons,
        }
        for sc, row, reasons in scored[:cap]
    ]
    return {
        "query": clean_q,
        "model": VISUAL_MODEL_NAME,
        "visual_ready": visual_ready,
        "indexed": indexed,
        "total": total_photos,
        "results": results,
    }
