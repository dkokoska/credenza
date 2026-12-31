"""Isolated short-lived subprocess worker for local FLUX.1-schnell dish photo generation.

Running PyTorch / diffusers / bitsandbytes / CUDA in a child process guarantees the OS
reclaims 100% of host RAM, glibc malloc arenas, and the CUDA VRAM context as soon as the
batch finishes. Parent owns all SQLite writes to avoid cross-process lock contention.
"""

from __future__ import annotations

import gc
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

from ...core.mem_guard import cap_torch_threads

EVENT_PREFIX = "FLUX_EVENT:"


def _emit(payload: Dict[str, Any]) -> None:
    sys.stdout.write(f"{EVENT_PREFIX}{json.dumps(payload, ensure_ascii=False)}\n")
    sys.stdout.flush()


def _save_webp_file(media_dir: Path, recipe_id: int, img: Any) -> str:
    from .photo_painter import _encode_dish_webp

    webp_bytes = _encode_dish_webp(img)
    media_dir.mkdir(parents=True, exist_ok=True)
    fname = f"recipe_{recipe_id}_flux_{uuid.uuid4().hex[:8]}.webp"
    (media_dir / fname).write_bytes(webp_bytes)
    return fname


def _run_worker(payload: Dict[str, Any]) -> int:
    cap_torch_threads()
    import torch

    from .photo_painter import (
        FLUX_IMAGE_HEIGHT,
        FLUX_IMAGE_WIDTH,
        GPU_PIN_MIN_FREE_VRAM_GB,
        _clear_cuda_cache,
        _configure_cuda_perf,
        _format_flux_error,
        _get_free_vram_gb,
        _is_fatal_batch_error,
        _is_oom_error,
        _load_raw_flux_pipeline,
    )

    raw_items = payload.get("items") or []
    items: List[Tuple[int, str, str]] = [
        (int(it[0]), str(it[1]), str(it[2])) for it in raw_items if isinstance(it, (list, tuple)) and len(it) >= 3
    ]
    media_dir = Path(str(payload.get("media_dir") or ""))
    req_batch = max(1, min(4, int(payload.get("gpu_batch_size") or 2)))
    single_shot = bool(payload.get("single_shot", False))

    if not items:
        _emit(
            {
                "event": "done",
                "completed": 0,
                "failed": 0,
                "execution_mode": "cpu_offload",
                "gpu_batch_size": 1,
                "avg_sec_per_image": 0.0,
                "error": "",
            }
        )
        return 0

    completed = 0
    failed = 0
    last_error = ""
    render_sec_total = 0.0
    eff_batch = 1 if single_shot else req_batch
    execution_mode = "gpu_pinned"

    pipe: Any = None
    try:
        gc.collect()
        _clear_cuda_cache()
        _configure_cuda_perf()

        pipe = _load_raw_flux_pipeline()
        if hasattr(pipe, "set_progress_bar_config"):
            pipe.set_progress_bar_config(disable=True)

        is_4bit = bool(getattr(pipe, "_credenza_4bit", False))
        free_vram_gb = _get_free_vram_gb()
        use_gpu_pinned = is_4bit or (free_vram_gb >= GPU_PIN_MIN_FREE_VRAM_GB)
        eff_batch = (
            1
            if single_shot or not use_gpu_pinned
            else max(1, min(4, req_batch))
        )
        execution_mode = (
            "gpu_pinned_4bit"
            if is_4bit
            else ("gpu_pinned" if use_gpu_pinned else "cpu_offload")
        )
        _emit({"event": "mode", "execution_mode": execution_mode, "gpu_batch_size": eff_batch})

        encoded_pairs: List[Optional[Tuple[Any, Any]]] = [None] * len(items)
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

        def _infer_chunk(
            sub_items: List[Tuple[int, str, str]],
            sub_embeds: List[Optional[Tuple[Any, Any]]],
        ) -> List[Any]:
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
            chunk = items[idx : idx + eff_batch]
            chunk_embeds = encoded_pairs[idx : idx + eff_batch]
            idx += len(chunk)

            cur_title = (
                chunk[0][1] if len(chunk) == 1 else f"{chunk[0][1]} (+{len(chunk) - 1} more)"
            )
            _emit({"event": "current", "title": cur_title})

            t_chunk = time.perf_counter()
            try:
                imgs = _infer_chunk(chunk, chunk_embeds)
                elapsed_chunk = max(0.01, time.perf_counter() - t_chunk)
                render_sec_total += elapsed_chunk
                per_item_elapsed = round(elapsed_chunk / max(1, len(chunk)), 2)
                for (rid, _title, _prompt), img in zip(chunk, imgs):
                    fname = _save_webp_file(media_dir, rid, img)
                    completed += 1
                    _emit(
                        {
                            "event": "saved",
                            "recipe_id": rid,
                            "fname": fname,
                            "elapsed_sec": per_item_elapsed,
                            "avg_sec_per_image": round(render_sec_total / completed, 2),
                        }
                    )
            except Exception as chunk_exc:
                if _is_oom_error(chunk_exc) and len(chunk) > 1:
                    _clear_cuda_cache()
                    eff_batch = 1
                    _emit({"event": "mode", "execution_mode": execution_mode, "gpu_batch_size": 1})
                    abort_fatal = False
                    for sub_item, sub_emb in zip(chunk, chunk_embeds):
                        t_sub = time.perf_counter()
                        try:
                            sub_imgs = _infer_chunk([sub_item], [sub_emb])
                            elapsed_sub = max(0.01, time.perf_counter() - t_sub)
                            render_sec_total += elapsed_sub
                            fname = _save_webp_file(media_dir, sub_item[0], sub_imgs[0])
                            completed += 1
                            _emit(
                                {
                                    "event": "saved",
                                    "recipe_id": sub_item[0],
                                    "fname": fname,
                                    "elapsed_sec": round(elapsed_sub, 2),
                                    "avg_sec_per_image": round(render_sec_total / completed, 2),
                                }
                            )
                        except Exception as sub_exc:
                            failed += 1
                            msg = _format_flux_error(sub_exc)
                            last_error = msg
                            fatal = _is_fatal_batch_error(sub_exc)
                            _emit({"event": "item_error", "recipe_id": sub_item[0], "error": msg, "fatal": fatal})
                            if fatal:
                                abort_fatal = True
                                break
                    if abort_fatal:
                        break
                else:
                    failed += 1
                    msg = _format_flux_error(chunk_exc)
                    last_error = msg
                    fatal = _is_fatal_batch_error(chunk_exc)
                    _emit({"event": "item_error", "recipe_id": chunk[0][0], "error": msg, "fatal": fatal})
                    if fatal:
                        break
    except Exception as exc:
        failed += 1
        msg = _format_flux_error(exc)
        last_error = msg
        _emit({"event": "item_error", "recipe_id": items[0][0], "error": msg, "fatal": True})
    finally:
        pipe = None
        gc.collect()
        _clear_cuda_cache()

    avg_sec = round(render_sec_total / completed, 2) if completed > 0 else 0.0
    _emit(
        {
            "event": "done",
            "completed": completed,
            "failed": failed,
            "execution_mode": execution_mode,
            "gpu_batch_size": eff_batch,
            "avg_sec_per_image": avg_sec,
            "error": last_error,
        }
    )
    return 0


def main() -> int:
    raw = sys.stdin.read()
    payload = json.loads(raw) if raw.strip() else {}
    return _run_worker(payload)


if __name__ == "__main__":
    raise SystemExit(main())
