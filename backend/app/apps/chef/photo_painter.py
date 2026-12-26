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
from . import db as chef_db
from .db import (
    get_chef_connection,
    get_recipe,
    update_recipe,
)
from .nutrition_engine import EDITORIAL_DOMAINS, PERSONAL_SOURCE_TYPES

FLUX_MODEL_ID = "black-forest-labs/FLUX.1-schnell"
FLUX_IMAGE_WIDTH = 896
FLUX_IMAGE_HEIGHT = 512
GPU_PIN_MIN_FREE_VRAM_GB = 26.5
FLUX_4BIT_MAX_VRAM_GB = 28.0


def _get_total_vram_gb() -> float:
    try:
        import torch

        if torch.cuda.is_available():
            _, total_b = torch.cuda.mem_get_info(0)
            return float(total_b) / (1024 ** 3)
    except Exception:
        pass
    return 0.0


def _should_use_flux_4bit() -> bool:
    override = (os.environ.get("CHEF_FLUX_QUANT") or "").strip().lower()
    if override in ("bf16", "off", "0", "false", "none"):
        return False
    if override in ("4bit", "nf4", "1", "true"):
        return importlib.util.find_spec("bitsandbytes") is not None
    if importlib.util.find_spec("bitsandbytes") is None:
        return False
    total_gb = _get_total_vram_gb()
    return 0.0 < total_gb < FLUX_4BIT_MAX_VRAM_GB


def get_flux_model_id() -> str:
    return (os.environ.get("CHEF_FLUX_MODEL_ID") or FLUX_MODEL_ID).strip() or FLUX_MODEL_ID


_FLUX_LOCK = threading.Lock()
_FLUX_PIPE: Any = None

_BATCH_LOCK = threading.Lock()
_BATCH_THREAD: Optional[threading.Thread] = None
_BATCH_STATE: Dict[str, Any] = {
    "running": False,
    "tier": "priority",
    "execution_mode": "",
    "gpu_batch_size": 2,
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


def is_flux_painter_busy() -> bool:
    """Return True while the local FLUX batch painter holds GPU VRAM."""
    with _BATCH_LOCK:
        return bool(_BATCH_STATE.get("running"))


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


def _configure_cuda_perf() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.benchmark = True
    except Exception:
        pass


def _get_free_vram_gb() -> float:
    try:
        import torch

        if torch.cuda.is_available():
            free_b, _ = torch.cuda.mem_get_info(0)
            return float(free_b) / (1024 ** 3)
    except Exception:
        pass
    return 0.0


def _load_raw_flux_pipeline(*, local_only_if_cached: bool = True) -> Any:
    import torch
    from diffusers import FluxPipeline

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is not available for local FLUX.1-schnell inference.")

    model_id = get_flux_model_id()
    use_4bit = _should_use_flux_4bit()
    kwargs: Dict[str, Any] = {"torch_dtype": torch.bfloat16}
    if use_4bit:
        from diffusers import PipelineQuantizationConfig

        kwargs["quantization_config"] = PipelineQuantizationConfig(
            quant_backend="bitsandbytes_4bit",
            quant_kwargs={
                "load_in_4bit": True,
                "bnb_4bit_quant_type": "nf4",
                "bnb_4bit_compute_dtype": torch.bfloat16,
            },
            components_to_quantize=["transformer", "text_encoder_2"],
        )

    pipe = None
    if local_only_if_cached:
        cached = False
        try:
            from huggingface_hub import try_to_load_from_cache

            hit = try_to_load_from_cache(model_id, "model_index.json")
            cached = bool(hit and isinstance(hit, str))
        except Exception:
            cached = False
        if cached:
            try:
                pipe = FluxPipeline.from_pretrained(model_id, local_files_only=True, **kwargs)
            except Exception:
                pipe = None
    if pipe is None:
        pipe = FluxPipeline.from_pretrained(model_id, **kwargs)

    if use_4bit:
        # Place only tiny unquantized components on CUDA; bitsandbytes manages quantized modules.
        if getattr(pipe, "text_encoder", None) is not None:
            pipe.text_encoder.to("cuda")
        if getattr(pipe, "vae", None) is not None:
            pipe.vae.to("cuda")
        setattr(pipe, "_credenza_4bit", True)
    return pipe


def _load_flux_pipeline() -> Any:
    global _FLUX_PIPE
    if _FLUX_PIPE is not None:
        return _FLUX_PIPE

    _configure_cuda_perf()
    pipe = _load_raw_flux_pipeline()
    if hasattr(pipe, "set_progress_bar_config"):
        pipe.set_progress_bar_config(disable=True)
    if not bool(getattr(pipe, "_credenza_4bit", False)):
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
        _configure_cuda_perf()
        pipe = _load_flux_pipeline()
        with torch.inference_mode():
            out = pipe(
                prompt=prompt,
                width=FLUX_IMAGE_WIDTH,
                height=FLUX_IMAGE_HEIGHT,
                num_inference_steps=4,
                guidance_scale=0.0,
                max_sequence_length=256,
            )
            return out.images[0]


_DEFAULT_RENDER_FLUX_PIL_IMAGE = _render_flux_pil_image


def _encode_dish_webp(img: Image.Image) -> bytes:
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    rgb = ImageOps.fit(rgb, (FLUX_IMAGE_WIDTH, FLUX_IMAGE_HEIGHT), method=Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    rgb.save(buf, format="WEBP", quality=84, method=4)
    return buf.getvalue()


def _save_generated_dish_webp(
    chef_conn: sqlite3.Connection, recipe_id: int, img: Image.Image
) -> str:
    webp_bytes = _encode_dish_webp(img)
    media_dir = chef_db.CHEF_MEDIA_DIR
    media_dir.mkdir(parents=True, exist_ok=True)
    fname = f"recipe_{recipe_id}_flux_{uuid.uuid4().hex[:8]}.webp"
    (media_dir / fname).write_bytes(webp_bytes)
    image_url = f"/api/chef/media/{fname}"
    updated = update_recipe(chef_conn, recipe_id, {"image_url": image_url})
    if updated is None:
        raise ValueError(f"Recipe #{recipe_id} not found after saving photo.")
    return updated.get("image_url") or image_url


def generate_dish_photo_local_flux(
    chef_conn: sqlite3.Connection,
    recipe_id: int,
    *,
    unload_after: bool = True,
) -> Dict[str, Any]:
    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")

    prompt = build_food_photo_prompt(rec)
    try:
        if os.environ.get("CREDENZA_TESTING") != "1" and not is_interactive_local_llm_busy():
            _release_ollama_vram_if_needed()
        img = _render_flux_pil_image(prompt)
        _save_generated_dish_webp(chef_conn, recipe_id, img)

        updated = get_recipe(chef_conn, recipe_id)
        if updated is None:
            raise ValueError(f"Recipe #{recipe_id} not found after saving photo.")
        return updated
    finally:
        if unload_after:
            unload_flux_pipeline()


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


def _is_oom_error(exc: Exception) -> bool:
    low = str(exc).lower()
    return "out of memory" in low or exc.__class__.__name__ == "OutOfMemoryError"


def _clear_cuda_cache() -> None:
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def _release_ollama_vram_if_needed(min_free_gb: float = 16.0) -> bool:
    """Ask local Ollama to release loaded models when free VRAM is below FLUX needs."""
    if os.environ.get("CREDENZA_TESTING") == "1":
        return False
    if _get_free_vram_gb() >= min_free_gb:
        return False
    try:
        import requests

        ps_resp = requests.get("http://127.0.0.1:11434/api/ps", timeout=2)
        if ps_resp.status_code != 200:
            return False
        models = (ps_resp.json() or {}).get("models") or []
        unloaded_any = False
        for m in models:
            name = str(m.get("name") or m.get("model") or "").strip()
            if not name:
                continue
            requests.post(
                "http://127.0.0.1:11434/api/generate",
                json={"model": name, "keep_alive": 0},
                timeout=5,
            )
            unloaded_any = True
        if unloaded_any:
            for _ in range(8):
                time.sleep(0.5)
                if _get_free_vram_gb() >= min_free_gb:
                    break
            _clear_cuda_cache()
        return unloaded_any
    except Exception:
        return False


def _run_two_phase_flux_batch(
    chef_conn: sqlite3.Connection,
    items: List[tuple[int, str, str]],
    *,
    gpu_batch_size: int = 2,
    respect_contention: bool = True,
) -> Dict[str, Any]:
    global _FLUX_PIPE
    import torch

    completed = 0
    failed = 0
    deferred = False
    last_error = ""
    render_sec_total = 0.0
    eff_batch = max(1, min(4, int(gpu_batch_size)))
    execution_mode = "gpu_pinned"

    with _FLUX_LOCK:
        _FLUX_PIPE = None
        gc.collect()
        _clear_cuda_cache()
        _configure_cuda_perf()

        pipe = None
        try:
            if respect_contention and is_interactive_local_llm_busy():
                return {
                    "completed": 0,
                    "failed": 0,
                    "total_target": len(items),
                    "deferred": True,
                    "error": "",
                    "avg_sec_per_image": 0.0,
                    "execution_mode": execution_mode,
                    "gpu_batch_size": eff_batch,
                }
            _release_ollama_vram_if_needed()
            pipe = _load_raw_flux_pipeline()
            is_4bit = bool(getattr(pipe, "_credenza_4bit", False))
            free_vram_gb = _get_free_vram_gb()
            use_gpu_pinned = is_4bit or (free_vram_gb >= GPU_PIN_MIN_FREE_VRAM_GB)
            eff_batch = max(1, min(4, int(gpu_batch_size))) if use_gpu_pinned else 1
            execution_mode = "gpu_pinned_4bit" if is_4bit else ("gpu_pinned" if use_gpu_pinned else "cpu_offload")

            with _BATCH_LOCK:
                _BATCH_STATE["execution_mode"] = execution_mode
                _BATCH_STATE["gpu_batch_size"] = eff_batch

            encoded_pairs: List[Optional[tuple[Any, Any]]] = [None] * len(items)
            if use_gpu_pinned:
                t_enc = time.perf_counter()
                enc_dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                if not is_4bit:
                    if getattr(pipe, "text_encoder", None) is not None:
                        pipe.text_encoder.to("cuda")
                    if getattr(pipe, "text_encoder_2", None) is not None:
                        pipe.text_encoder_2.to("cuda")

                prompts_all = [it[2] for it in items]
                with torch.inference_mode():
                    for start_i in range(0, len(prompts_all), 16):
                        chunk_p = prompts_all[start_i : start_i + 16]
                        pe, ppe, _ = pipe.encode_prompt(
                            prompt=chunk_p,
                            prompt_2=chunk_p,
                            device=enc_dev,
                            max_sequence_length=256,
                        )
                        for j in range(len(chunk_p)):
                            encoded_pairs[start_i + j] = (
                                pe[j : j + 1].to("cpu"),
                                ppe[j : j + 1].to("cpu"),
                            )

                if getattr(pipe, "text_encoder", None) is not None:
                    pipe.text_encoder.to("cpu")
                if not is_4bit and getattr(pipe, "text_encoder_2", None) is not None:
                    pipe.text_encoder_2.to("cpu")
                pipe.text_encoder = None
                pipe.text_encoder_2 = None
                gc.collect()
                _clear_cuda_cache()

                if not is_4bit:
                    if getattr(pipe, "transformer", None) is not None:
                        pipe.transformer.to("cuda")
                    if getattr(pipe, "vae", None) is not None:
                        pipe.vae.to("cuda")
                render_sec_total += max(0.0, time.perf_counter() - t_enc)
            else:
                pipe.enable_model_cpu_offload()

            def _infer_chunk(sub_items: List[tuple[int, str, str]], sub_embeds: List[Optional[tuple[Any, Any]]]) -> List[Image.Image]:
                with torch.inference_mode():
                    if use_gpu_pinned:
                        exec_dev = (
                            getattr(getattr(pipe, "transformer", None), "device", None)
                            or getattr(pipe, "device", None)
                            or torch.device("cpu")
                        )
                        pe_b = torch.cat([e[0] for e in sub_embeds if e is not None], dim=0).to(exec_dev)
                        ppe_b = torch.cat([e[1] for e in sub_embeds if e is not None], dim=0).to(exec_dev)
                        out = pipe(
                            prompt_embeds=pe_b,
                            pooled_prompt_embeds=ppe_b,
                            width=FLUX_IMAGE_WIDTH,
                            height=FLUX_IMAGE_HEIGHT,
                            num_inference_steps=4,
                            guidance_scale=0.0,
                            max_sequence_length=256,
                        )
                    else:
                        sub_prompts = [it[2] for it in sub_items]
                        out = pipe(
                            prompt=sub_prompts,
                            width=FLUX_IMAGE_WIDTH,
                            height=FLUX_IMAGE_HEIGHT,
                            num_inference_steps=4,
                            guidance_scale=0.0,
                            max_sequence_length=256,
                        )
                    return list(out.images)

            idx = 0
            while idx < len(items):
                with _BATCH_LOCK:
                    if _BATCH_STATE["stop_requested"]:
                        break
                if respect_contention and is_interactive_local_llm_busy():
                    deferred = True
                    break

                chunk = items[idx : idx + eff_batch]
                chunk_embeds = encoded_pairs[idx : idx + eff_batch]
                idx += len(chunk)

                with _BATCH_LOCK:
                    _BATCH_STATE["current_title"] = (
                        chunk[0][1] if len(chunk) == 1 else f"{chunk[0][1]} (+{len(chunk) - 1} more)"
                    )

                t_chunk = time.perf_counter()
                try:
                    imgs = _infer_chunk(chunk, chunk_embeds)
                    render_sec_total += max(0.01, time.perf_counter() - t_chunk)
                    for (rid, _title, _prompt), img in zip(chunk, imgs):
                        url = _save_generated_dish_webp(chef_conn, rid, img)
                        completed += 1
                        with _BATCH_LOCK:
                            _BATCH_STATE["completed"] = completed
                            _BATCH_STATE["last_image_url"] = url
                            _BATCH_STATE["avg_sec_per_image"] = round(render_sec_total / completed, 2)
                except Exception as chunk_exc:
                    if _is_oom_error(chunk_exc) and len(chunk) > 1:
                        _clear_cuda_cache()
                        eff_batch = 1
                        with _BATCH_LOCK:
                            _BATCH_STATE["gpu_batch_size"] = 1
                        abort_fatal = False
                        for sub_item, sub_emb in zip(chunk, chunk_embeds):
                            with _BATCH_LOCK:
                                if _BATCH_STATE["stop_requested"]:
                                    break
                            t_sub = time.perf_counter()
                            try:
                                sub_imgs = _infer_chunk([sub_item], [sub_emb])
                                render_sec_total += max(0.01, time.perf_counter() - t_sub)
                                url = _save_generated_dish_webp(chef_conn, sub_item[0], sub_imgs[0])
                                completed += 1
                                with _BATCH_LOCK:
                                    _BATCH_STATE["completed"] = completed
                                    _BATCH_STATE["last_image_url"] = url
                                    _BATCH_STATE["avg_sec_per_image"] = round(render_sec_total / completed, 2)
                            except Exception as sub_exc:
                                failed += 1
                                msg = _format_flux_error(sub_exc)
                                last_error = msg
                                with _BATCH_LOCK:
                                    _BATCH_STATE["failed"] = failed
                                    _BATCH_STATE["error"] = msg
                                if _is_fatal_batch_error(sub_exc):
                                    abort_fatal = True
                                    break
                        if abort_fatal:
                            break
                    else:
                        failed += len(chunk) if _is_fatal_batch_error(chunk_exc) else 1
                        if _is_fatal_batch_error(chunk_exc):
                            failed = max(1, failed - len(chunk) + 1)
                        msg = _format_flux_error(chunk_exc)
                        last_error = msg
                        with _BATCH_LOCK:
                            _BATCH_STATE["failed"] = failed
                            _BATCH_STATE["error"] = msg
                        if _is_fatal_batch_error(chunk_exc):
                            break
        except Exception as exc:
            failed += 1
            msg = _format_flux_error(exc)
            last_error = msg
            with _BATCH_LOCK:
                _BATCH_STATE["failed"] = failed
                _BATCH_STATE["error"] = msg
        finally:
            pipe = None
            gc.collect()
            _clear_cuda_cache()

    return {
        "completed": completed,
        "failed": failed,
        "total_target": len(items),
        "deferred": deferred,
        "error": last_error,
        "avg_sec_per_image": round(render_sec_total / completed, 2) if completed > 0 else 0.0,
        "execution_mode": execution_mode,
        "gpu_batch_size": eff_batch,
    }


def run_local_flux_photo_batch(
    chef_conn: sqlite3.Connection,
    *,
    limit: int = 24,
    tier: str = "priority",
    gpu_batch_size: int = 2,
    respect_contention: bool = True,
) -> Dict[str, Any]:
    candidate_ids = select_priority_photo_candidates(chef_conn, tier=tier, limit=limit)
    eff_gpu_bs = max(1, min(4, int(gpu_batch_size)))
    now_iso = datetime.now(timezone.utc).isoformat()
    with _BATCH_LOCK:
        _BATCH_STATE.update(
            {
                "running": True,
                "tier": tier,
                "execution_mode": "",
                "gpu_batch_size": eff_gpu_bs,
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

    completed = 0
    failed = 0
    deferred = False
    last_error = ""
    render_sec_total = 0.0
    execution_mode = "cpu_offload"

    try:
        items: List[tuple[int, str, str]] = []
        for rid in candidate_ids:
            rec = get_recipe(chef_conn, rid)
            if rec is not None:
                items.append((rid, rec["title"], build_food_photo_prompt(rec)))

        if items and _render_flux_pil_image is _DEFAULT_RENDER_FLUX_PIL_IMAGE:
            res = _run_two_phase_flux_batch(
                chef_conn,
                items,
                gpu_batch_size=eff_gpu_bs,
                respect_contention=respect_contention,
            )
            completed = int(res["completed"])
            failed = int(res["failed"])
            deferred = bool(res["deferred"])
            last_error = str(res["error"] or "")
            render_sec_total = float(res["avg_sec_per_image"] or 0.0) * completed
            execution_mode = str(res.get("execution_mode") or execution_mode)
            eff_gpu_bs = int(res.get("gpu_batch_size") or eff_gpu_bs)
        else:
            execution_mode = "cpu_offload"
            with _BATCH_LOCK:
                _BATCH_STATE["execution_mode"] = execution_mode
                _BATCH_STATE["gpu_batch_size"] = 1
            for rid, title_v, _prompt in items:
                with _BATCH_LOCK:
                    if _BATCH_STATE["stop_requested"]:
                        break
                if respect_contention and is_interactive_local_llm_busy():
                    deferred = True
                    break
                with _BATCH_LOCK:
                    _BATCH_STATE["current_title"] = title_v

                t_img = time.perf_counter()
                try:
                    updated = generate_dish_photo_local_flux(chef_conn, rid, unload_after=False)
                    render_sec_total += max(0.01, time.perf_counter() - t_img)
                    completed += 1
                    with _BATCH_LOCK:
                        _BATCH_STATE["completed"] = completed
                        _BATCH_STATE["last_image_url"] = updated.get("image_url") or ""
                        _BATCH_STATE["avg_sec_per_image"] = round(render_sec_total / completed, 2)
                except Exception as exc:
                    failed += 1
                    msg = _format_flux_error(exc)
                    last_error = msg
                    with _BATCH_LOCK:
                        _BATCH_STATE["failed"] = failed
                        _BATCH_STATE["error"] = msg
                    if _is_fatal_batch_error(exc):
                        break
            eff_gpu_bs = 1
    finally:
        unload_flux_pipeline()
        with _BATCH_LOCK:
            _BATCH_STATE["running"] = False
            _BATCH_STATE["current_title"] = ""
            _BATCH_STATE["finished_at"] = datetime.now(timezone.utc).isoformat()

    avg_sec = round(render_sec_total / completed, 2) if completed > 0 else 0.0
    return {
        "completed": completed,
        "failed": failed,
        "total_target": len(candidate_ids),
        "deferred": deferred,
        "error": last_error,
        "avg_sec_per_image": avg_sec,
        "execution_mode": execution_mode,
        "gpu_batch_size": eff_gpu_bs,
    }


def start_background_photo_batch(
    *,
    limit: int = 24,
    tier: str = "priority",
    gpu_batch_size: int = 2,
) -> Dict[str, Any]:
    global _BATCH_THREAD
    with _BATCH_LOCK:
        if _BATCH_STATE["running"]:
            return dict(_BATCH_STATE)

    flux_info = is_local_flux_available()
    if not flux_info["ready"]:
        raise ValueError(
            "Local FLUX.1-schnell requires diffusers + protobuf + CUDA GPU in backend venv."
        )

    eff_gpu_bs = max(1, min(4, int(gpu_batch_size)))

    def _worker() -> None:
        conn = get_chef_connection()
        try:
            run_local_flux_photo_batch(
                conn,
                limit=limit,
                tier=tier,
                gpu_batch_size=eff_gpu_bs,
                respect_contention=True,
            )
        finally:
            conn.close()

    with _BATCH_LOCK:
        _BATCH_STATE.update(
            {
                "running": True,
                "tier": tier,
                "execution_mode": "",
                "gpu_batch_size": eff_gpu_bs,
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


def get_photo_batch_status(
    chef_conn: sqlite3.Connection,
    *,
    scheduled_batch_size: int = 24,
    default_gpu_batch_size: int = 2,
) -> Dict[str, Any]:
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
        if not batch_snap["running"]:
            batch_snap["gpu_batch_size"] = max(1, min(4, int(default_gpu_batch_size)))

    return {
        **is_local_flux_available(),
        **batch_snap,
        "scheduled_batch_size": int(scheduled_batch_size),
        "missing_cookbook_count": missing_cookbook,
        "missing_editorial_count": missing_editorial,
        "total_with_photos_count": total_with_photos,
    }
