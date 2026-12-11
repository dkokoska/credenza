from __future__ import annotations

from datetime import datetime, timezone
import gc
import importlib.util
import io
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
import uuid

from PIL import Image, ImageOps

from ...core.llm import is_interactive_local_llm_busy
from .db import (
    CHEF_MEDIA_DIR,
    get_chef_connection,
    get_recipe,
    update_recipe,
)
from .nutrition_engine import EDITORIAL_DOMAINS, PERSONAL_SOURCE_TYPES

FLUX_MODEL_ID = "black-forest-labs/FLUX.1-schnell"


def get_flux_model_id() -> str:
    return (os.environ.get("CHEF_FLUX_MODEL_ID") or FLUX_MODEL_ID).strip() or FLUX_MODEL_ID


_FLUX_LOCK = threading.Lock()
_FLUX_PIPE: Any = None

_BATCH_LOCK = threading.Lock()
_BATCH_THREAD: Optional[threading.Thread] = None
_BATCH_STATE: Dict[str, Any] = {
    "running": False,
    "tier": "priority",
    "total_target": 0,
    "completed": 0,
    "failed": 0,
    "current_title": "",
    "last_image_url": "",
    "started_at": "",
    "finished_at": "",
    "avg_sec_per_image": 0.0,
    "error": "",
    "stop_requested": False,
}


def is_local_flux_available() -> Dict[str, Any]:
    diffusers_ok = (
        bool(importlib.util.find_spec("diffusers"))
        and bool(importlib.util.find_spec("google.protobuf"))
        and bool(importlib.util.find_spec("sentencepiece"))
    )
    cuda_ok = False
    gpu_name = ""
    vram_total_gb = 0.0
    vram_free_gb = 0.0
    model_id = get_flux_model_id()

    try:
        import torch

        cuda_ok = bool(torch.cuda.is_available())
        if cuda_ok:
            gpu_name = str(torch.cuda.get_device_name(0) or "")
            free_b, total_b = torch.cuda.mem_get_info(0)
            vram_free_gb = round(free_b / (1024 ** 3), 2)
            vram_total_gb = round(total_b / (1024 ** 3), 2)
    except Exception:
        cuda_ok = False

    model_cached = False
    try:
        from huggingface_hub import try_to_load_from_cache

        hit = try_to_load_from_cache(model_id, "model_index.json")
        model_cached = bool(hit and isinstance(hit, str))
    except Exception:
        model_cached = False

    return {
        "ready": bool(diffusers_ok and cuda_ok),
        "diffusers_installed": diffusers_ok,
        "cuda_available": cuda_ok,
        "gpu_name": gpu_name,
        "vram_total_gb": vram_total_gb,
        "vram_free_gb": vram_free_gb,
        "model_id": model_id,
        "model_cached": model_cached,
        "pipeline_loaded": _FLUX_PIPE is not None,
    }


def _load_flux_pipeline() -> Any:
    global _FLUX_PIPE
    if _FLUX_PIPE is not None:
        return _FLUX_PIPE
    import torch
    from diffusers import FluxPipeline

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is not available for local FLUX.1-schnell inference.")

    pipe = FluxPipeline.from_pretrained(get_flux_model_id(), torch_dtype=torch.bfloat16)
    pipe.enable_model_cpu_offload()
    _FLUX_PIPE = pipe
    return _FLUX_PIPE


def unload_flux_pipeline() -> None:
    global _FLUX_PIPE
    with _FLUX_LOCK:
        _FLUX_PIPE = None
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass


def build_food_photo_prompt(rec: Dict[str, Any]) -> str:
    cuisine_or_cat = rec.get("cuisine") or rec.get("category") or "artisan home-cooked"
    top_ings = ", ".join(
        str(ing.get("item") or "").strip()
        for ing in (rec.get("ingredients") or [])[:6]
        if isinstance(ing, dict) and ing.get("item")
    )
    ing_clause = f"featuring {top_ings}, " if top_ings else ""
    return (
        f"Overhead 45-degree editorial food photography of {rec['title']} ({cuisine_or_cat}), "
        f"freshly cooked and beautifully plated on rustic ceramic dishwork in warm natural restaurant lighting, "
        f"{ing_clause}appetizing golden texture, shallow depth of field, magazine culinary styling, "
        "no text, no labels, no watermark."
    )


def _render_flux_pil_image(prompt: str) -> Image.Image:
    import torch

    with _FLUX_LOCK:
        pipe = _load_flux_pipeline()
        out = pipe(
            prompt=prompt,
            width=960,
            height=544,
            num_inference_steps=4,
            guidance_scale=0.0,
            max_sequence_length=256,
        )
        img = out.images[0]
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return img


def _encode_dish_webp(img: Image.Image) -> bytes:
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    rgb = ImageOps.fit(rgb, (960, 544), method=Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="WEBP", quality=84, method=4)
    return buf.getvalue()


def generate_dish_photo_local_flux(
    chef_conn: sqlite3.Connection,
    recipe_id: int,
    *,
    unload_after: bool = False,
) -> Dict[str, Any]:
    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")

    prompt = build_food_photo_prompt(rec)
    img = _render_flux_pil_image(prompt)
    webp_bytes = _encode_dish_webp(img)

    CHEF_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"recipe_{recipe_id}_flux_{uuid.uuid4().hex[:8]}.webp"
    (CHEF_MEDIA_DIR / fname).write_bytes(webp_bytes)

    updated = update_recipe(chef_conn, recipe_id, {"image_url": f"/api/chef/media/{fname}"})
    if updated is None:
        raise ValueError(f"Recipe #{recipe_id} not found after saving photo.")
    if unload_after:
        unload_flux_pipeline()
    return updated


def select_priority_photo_candidates(
    chef_conn: sqlite3.Connection,
    *,
    tier: str = "priority",
    limit: int = 25,
) -> List[int]:
    safe_limit = max(1, min(1000, int(limit)))
    missing_cond = "(r.image_url = '' OR LOWER(r.image_url) LIKE '%og-default%')"
    p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)

    chosen: List[int] = []
    seen: set[int] = set()

    def _pull(where_sql: str, params: List[Any], order_sql: str, cap: int) -> None:
        if len(chosen) >= safe_limit or cap <= 0:
            return
        rows = chef_conn.execute(
            f"SELECT r.id FROM chef_recipes r WHERE {missing_cond} AND ({where_sql}) ORDER BY {order_sql} LIMIT ?",
            [*params, cap],
        ).fetchall()
        for row in rows:
            rid = int(row[0])
            if rid not in seen:
                seen.add(rid)
                chosen.append(rid)
                if len(chosen) >= safe_limit:
                    break

    clean_tier = (tier or "priority").strip().lower()
    if clean_tier in ("cookbook", "priority"):
        _pull(
            f"r.favorite = 1 OR r.cook_count > 0 OR r.source_type IN ({p_ph}) "
            "OR r.id IN (SELECT recipe_id FROM chef_collection_items) "
            "OR r.id IN (SELECT recipe_id FROM chef_meal_plan WHERE recipe_id IS NOT NULL)",
            sorted(PERSONAL_SOURCE_TYPES),
            "r.favorite DESC, r.cook_count DESC, r.id ASC",
            safe_limit,
        )

    if clean_tier in ("editorial", "priority") and len(chosen) < safe_limit:
        _pull(
            f"LOWER(r.source_domain) IN ({ed_ph})",
            sorted(EDITORIAL_DOMAINS),
            "r.favorite DESC, r.cook_count DESC, r.id ASC",
            safe_limit - len(chosen) + 25,
        )

    if clean_tier == "priority" and len(chosen) < safe_limit:
        _pull(
            "r.category = 'Dinner'",
            [],
            "r.favorite DESC, r.cook_count DESC, r.id ASC",
            safe_limit - len(chosen) + 25,
        )

    if clean_tier == "priority" and len(chosen) < safe_limit:
        _pull(
            "1 = 1",
            [],
            "r.favorite DESC, r.id ASC",
            safe_limit - len(chosen) + 25,
        )

    return chosen[:safe_limit]


def _is_fatal_batch_error(exc: Exception) -> bool:
    low = str(exc).lower()
    fatal_tokens = (
        "401",
        "403",
        "gated",
        "unauthorized",
        "cannot access",
        "not available",
        "no module named",
        "cuda out of memory",
        "localentrynotfounderror",
    )
    return any(tok in low for tok in fatal_tokens)


def _format_flux_error(exc: Exception) -> str:
    raw = str(exc).strip()
    low = raw.lower()
    model_id = get_flux_model_id()
    if any(tok in low for tok in ("401", "403", "gated", "cannot access")):
        return (
            f"Hugging Face gated-repo access required for {model_id}: accept the Apache-2.0 license at "
            f"https://huggingface.co/{model_id} and ensure your HF token (HF_TOKEN or huggingface-cli login) "
            "allows reading public gated repos."
        )
    return raw[:280]


def run_local_flux_photo_batch(
    chef_conn: sqlite3.Connection,
    *,
    limit: int = 12,
    tier: str = "priority",
    respect_contention: bool = True,
) -> Dict[str, Any]:
    candidate_ids = select_priority_photo_candidates(chef_conn, tier=tier, limit=limit)
    now_iso = datetime.now(timezone.utc).isoformat()
    with _BATCH_LOCK:
        _BATCH_STATE.update(
            {
                "running": True,
                "tier": tier,
                "total_target": len(candidate_ids),
                "completed": 0,
                "failed": 0,
                "current_title": "",
                "last_image_url": "",
                "started_at": now_iso,
                "finished_at": "",
                "avg_sec_per_image": 0.0,
                "error": "",
                "stop_requested": False,
            }
        )

    t_start = time.perf_counter()
    completed = 0
    failed = 0
    deferred = False
    last_error = ""

    try:
        for rid in candidate_ids:
            with _BATCH_LOCK:
                if _BATCH_STATE["stop_requested"]:
                    break
            if respect_contention and is_interactive_local_llm_busy():
                deferred = True
                break

            rec = get_recipe(chef_conn, rid)
            if rec is None:
                continue
            with _BATCH_LOCK:
                _BATCH_STATE["current_title"] = rec["title"]

            try:
                updated = generate_dish_photo_local_flux(chef_conn, rid, unload_after=False)
                completed += 1
                elapsed = max(0.01, time.perf_counter() - t_start)
                with _BATCH_LOCK:
                    _BATCH_STATE["completed"] = completed
                    _BATCH_STATE["last_image_url"] = updated.get("image_url") or ""
                    _BATCH_STATE["avg_sec_per_image"] = round(elapsed / completed, 2)
            except Exception as exc:
                failed += 1
                msg = _format_flux_error(exc)
                last_error = msg
                with _BATCH_LOCK:
                    _BATCH_STATE["failed"] = failed
                    _BATCH_STATE["error"] = msg
                if _is_fatal_batch_error(exc):
                    break
    finally:
        unload_flux_pipeline()
        with _BATCH_LOCK:
            _BATCH_STATE["running"] = False
            _BATCH_STATE["current_title"] = ""
            _BATCH_STATE["finished_at"] = datetime.now(timezone.utc).isoformat()

    return {
        "completed": completed,
        "failed": failed,
        "total_target": len(candidate_ids),
        "deferred": deferred,
        "error": last_error,
    }


def start_background_photo_batch(*, limit: int = 25, tier: str = "priority") -> Dict[str, Any]:
    global _BATCH_THREAD
    with _BATCH_LOCK:
        if _BATCH_STATE["running"]:
            return dict(_BATCH_STATE)

    flux_info = is_local_flux_available()
    if not flux_info["ready"]:
        raise ValueError(
            "Local FLUX.1-schnell requires diffusers + protobuf + CUDA GPU in backend venv."
        )

    def _worker() -> None:
        conn = get_chef_connection()
        try:
            run_local_flux_photo_batch(conn, limit=limit, tier=tier, respect_contention=True)
        finally:
            conn.close()

    with _BATCH_LOCK:
        _BATCH_STATE.update(
            {
                "running": True,
                "tier": tier,
                "total_target": int(limit),
                "completed": 0,
                "failed": 0,
                "current_title": "Initializing FLUX.1-schnell...",
                "last_image_url": "",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "finished_at": "",
                "error": "",
                "stop_requested": False,
            }
        )
        _BATCH_THREAD = threading.Thread(target=_worker, name="chef-flux-batch", daemon=True)
        _BATCH_THREAD.start()
        return dict(_BATCH_STATE)


def stop_background_photo_batch() -> Dict[str, Any]:
    with _BATCH_LOCK:
        _BATCH_STATE["stop_requested"] = True
        return dict(_BATCH_STATE)


def get_photo_batch_status(chef_conn: sqlite3.Connection) -> Dict[str, Any]:
    missing_cond = "(image_url = '' OR LOWER(image_url) LIKE '%og-default%')"
    p_ph = ",".join("?" for _ in PERSONAL_SOURCE_TYPES)
    ed_ph = ",".join("?" for _ in EDITORIAL_DOMAINS)

    missing_cookbook = int(
        chef_conn.execute(
            f"""
            SELECT COUNT(*) FROM chef_recipes
            WHERE {missing_cond}
              AND (favorite = 1 OR cook_count > 0 OR source_type IN ({p_ph})
                   OR id IN (SELECT recipe_id FROM chef_collection_items)
                   OR id IN (SELECT recipe_id FROM chef_meal_plan WHERE recipe_id IS NOT NULL))
            """,
            sorted(PERSONAL_SOURCE_TYPES),
        ).fetchone()[0]
    )
    missing_editorial = int(
        chef_conn.execute(
            f"""
            SELECT COUNT(*) FROM chef_recipes
            WHERE {missing_cond}
              AND LOWER(source_domain) IN ({ed_ph})
            """,
            sorted(EDITORIAL_DOMAINS),
        ).fetchone()[0]
    )
    total_with_photos = int(
        chef_conn.execute(
            "SELECT COUNT(*) FROM chef_recipes WHERE LENGTH(image_url) > 0 AND LOWER(image_url) NOT LIKE '%og-default%'"
        ).fetchone()[0]
    )

    with _BATCH_LOCK:
        batch_snap = dict(_BATCH_STATE)

    return {
        **is_local_flux_available(),
        **batch_snap,
        "missing_cookbook_count": missing_cookbook,
        "missing_editorial_count": missing_editorial,
        "total_with_photos_count": total_with_photos,
    }
