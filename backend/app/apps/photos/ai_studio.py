from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

from PIL import Image
import requests

from ...core.database import get_core_settings
from ...core.llm import (
    INTERACTIONS_API_REVISION,
    _parse_gemini_json_text,
    call_gemini_multimodal_json,
    get_loaded_local_model,
    require_gemini_key,
)
from ...core.url_safety import validate_local_llm_url
from .db import get_photos_connection, photos_thumbs_dir, resolve_photos_root, row_to_photo_item, sync_photo_fts
from .imaging import generate_thumbnails
from .indexer import ingest_uploaded_file

VALID_AI_LAB_MODELS = {
    "gemini-nano-banana-2.1",
    "gemini-3-pro-image",
    "gemini-3.1-flash-lite-image",
}

_VISION_PROMPT = (
    "Analyze this personal photo or video frame for an offline search catalog.\n"
    "Return JSON with exact shape:\n"
    '{\n'
    '  "caption": "One concise descriptive sentence of what is in the photo",\n'
    '  "scene": "Short category like Landscape, Portrait, Architecture, Food, Pets, Gaming, Document, Travel",\n'
    '  "tags": ["lowercase", "searchable", "keywords", "up to 8"],\n'
    '  "ocr_text": "Any legible signs, text, receipts, or screen text verbatim, or empty string"\n'
    "}"
)


def _get_preview_jpeg_bytes(root: Path, row: sqlite3.Row, max_dim: int = 1280) -> bytes:
    pid = int(row["id"])
    thumbs_dir = photos_thumbs_dir(root)
    lg_thumb = thumbs_dir / "lg" / f"{pid}.webp"
    if not lg_thumb.exists():
        src = root / str(row["rel_path"])
        if src.exists():
            generate_thumbnails(src, str(row["media_type"] or "photo"), thumbs_dir, pid)

    if lg_thumb.exists():
        with Image.open(lg_thumb) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88)
            return buf.getvalue()

    src = root / str(row["rel_path"])
    if src.exists():
        with Image.open(src) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88)
            return buf.getvalue()
    raise FileNotFoundError(f"Preview unavailable for photo #{pid}.")


def _call_local_vision_json(core_conn: sqlite3.Connection, jpeg_bytes: bytes) -> tuple[Dict[str, Any], str]:
    cfg = get_core_settings(core_conn)
    if not cfg.get("local_llm_enabled"):
        raise ValueError("Local LLM is disabled. Enable it in System Settings -> Local LLM.")
    raw_url = str(cfg.get("local_llm_url") or "").strip()
    if not raw_url:
        raise ValueError("Local LLM URL is not configured.")
    clean_url = validate_local_llm_url(raw_url)
    model_id, modalities = get_loaded_local_model(clean_url)
    if modalities and "vision" not in [m.lower() for m in modalities]:
        raise ValueError(f"Loaded local model '{model_id}' does not report vision support.")

    b64 = base64.b64encode(jpeg_bytes).decode("ascii")
    req_body = {
        "model": model_id,
        "temperature": 0.15,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _VISION_PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            }
        ],
    }
    resp = requests.post(f"{clean_url}/v1/chat/completions", json=req_body, timeout=75)
    if resp.status_code != 200:
        raise ValueError(f"Local Vision error ({resp.status_code}): {resp.text[:240]}")
    body = resp.json()
    choices = body.get("choices") or []
    raw_text = str(((choices[0] or {}).get("message") or {}).get("content") or "")
    return _parse_gemini_json_text(raw_text), f"local:{model_id}"


def analyze_photos_vision(
    core_conn: sqlite3.Connection,
    photos_conn: sqlite3.Connection,
    root: Path,
    photo_ids: List[int],
    provider: str = "auto",
) -> Dict[str, Any]:
    """Analyze selected photos via Local Vision LLM or explicit opt-in Gemini Vision."""
    prov = (provider or "auto").strip().lower()
    if prov == "auto":
        cfg = get_core_settings(core_conn)
        prov = "local" if cfg.get("local_llm_enabled") else "gemini"

    if prov not in ("local", "gemini"):
        raise ValueError("Vision provider must be 'auto', 'local', or 'gemini'.")

    api_key = ""
    if prov == "gemini":
        api_key = require_gemini_key(core_conn)

    updated_items: List[Dict[str, Any]] = []
    errors: List[str] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for pid in photo_ids[:25]:
        row = photos_conn.execute(
            "SELECT * FROM photos WHERE id = ? AND trashed = 0", (int(pid),)
        ).fetchone()
        if row is None:
            continue
        try:
            jpeg_bytes = _get_preview_jpeg_bytes(root, row, max_dim=1024)
            if prov == "local":
                parsed, model_used = _call_local_vision_json(core_conn, jpeg_bytes)
            else:
                parsed = call_gemini_multimodal_json(
                    api_key, _VISION_PROMPT, "image/jpeg", jpeg_bytes, temperature=0.15, timeout=60
                )
                model_used = str(get_core_settings(core_conn).get("gemini_model") or "gemini")

            caption = str(parsed.get("caption") or "").strip()[:400]
            scene = str(parsed.get("scene") or "").strip()[:64]
            raw_tags = parsed.get("tags") or []
            tags = [str(t).strip().lower()[:40] for t in raw_tags if str(t).strip()][:12] if isinstance(raw_tags, list) else []
            ocr = str(parsed.get("ocr_text") or "").strip()[:1000]

            photos_conn.execute(
                """
                UPDATE photos
                SET ai_caption = ?, ai_tags_json = ?, ocr_text = ?, ai_scene = ?,
                    ai_model = ?, ai_analyzed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (caption, json.dumps(tags), ocr, scene, model_used, now_iso, now_iso, int(pid)),
            )
            sync_photo_fts(photos_conn, int(pid))
            photos_conn.commit()
            fresh = photos_conn.execute("SELECT * FROM photos WHERE id = ?", (int(pid),)).fetchone()
            if fresh is not None:
                updated_items.append(row_to_photo_item(fresh))
        except Exception as exc:
            errors.append(f"#{pid}: {exc}")

    return {"analyzed": len(updated_items), "items": updated_items, "errors": errors}


def run_background_local_vision_sweep(core_conn: sqlite3.Connection, limit: int = 8) -> str:
    """Strictly uses the currently loaded Local Vision LLM — never sends photos to cloud automatically."""
    cfg = get_core_settings(core_conn)
    if not cfg.get("local_llm_enabled"):
        return "Local LLM disabled"
    root, _ = resolve_photos_root(core_conn)
    pconn = get_photos_connection(root)
    try:
        rows = pconn.execute(
            """
            SELECT id FROM photos
            WHERE trashed = 0 AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '')
            ORDER BY captured_at DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(20, int(limit))),),
        ).fetchall()
        ids = [int(r["id"]) for r in rows]
        if not ids:
            return "All photos already analyzed"
        res = analyze_photos_vision(core_conn, pconn, root, ids, provider="local")
        return f"Tagged {res['analyzed']}/{len(ids)} photos locally"
    finally:
        pconn.close()


_AI_LAB_PRESET_PROMPTS: Dict[str, str] = {
    "cleanup_distractions": "Cleanly remove distracting background objects, cords, or photobombers while preserving every subject, facial expression, and natural lighting authentically.",
    "golden_hour": "Enhance the scene with warm golden-hour sunlight, gentle atmospheric depth, and natural skin tones while preserving every detail and composition.",
    "sky_rescue": "Replace only the blown-out/overcast sky with crisp, realistic scattered clouds matching the existing horizon color and lighting.",
    "portrait_bokeh": "Add realistic 85mm f/1.4 optical background bokeh separation while keeping the main foreground subject razor sharp.",
    "vintage_film": "Render as an authentic 35mm Kodak Portra 400 film photograph with subtle organic grain, creamy highlights, and true-to-life color.",
    "watercolor_print": "Reimagine this photograph as a refined fine-art ink and watercolor travel illustration while keeping the composition recognizable.",
}


def run_generative_photo_edit(
    core_conn: sqlite3.Connection,
    photos_conn: sqlite3.Connection,
    root: Path,
    photo_id: int,
    prompt: str,
    *,
    preset: str = "custom",
    model: str = "gemini-nano-banana-2.1",
    aspect_ratio: Optional[str] = None,
    use_previous_interaction: bool = False,
) -> Dict[str, Any]:
    """Generate a new derivative Creation via Gemini Nano Banana Interactions API (v1beta/interactions)."""
    clean_model = (model or "gemini-nano-banana-2.1").strip()
    if clean_model not in VALID_AI_LAB_MODELS:
        raise ValueError(f"Unsupported AI Lab model '{clean_model}'. Choose one of {sorted(VALID_AI_LAB_MODELS)}.")

    api_key = require_gemini_key(core_conn)
    row = photos_conn.execute(
        "SELECT * FROM photos WHERE id = ? AND trashed = 0", (int(photo_id),)
    ).fetchone()
    if row is None:
        raise ValueError(f"Photo #{photo_id} not found.")

    base_instruction = (prompt or "").strip()
    preset_text = _AI_LAB_PRESET_PROMPTS.get((preset or "").strip().lower(), "")
    full_prompt = (
        f"{preset_text} {base_instruction}".strip()
        if preset_text
        else base_instruction
    )
    if not full_prompt:
        raise ValueError("Provide an edit prompt or select an AI Lab preset.")

    jpeg_bytes = _get_preview_jpeg_bytes(root, row, max_dim=1600)
    b64_in = base64.b64encode(jpeg_bytes).decode("ascii")

    resp_format: Dict[str, Any] = {"type": "image", "mime_type": "image/jpeg", "image_size": "2K"}
    if aspect_ratio and aspect_ratio.strip():
        resp_format["aspect_ratio"] = aspect_ratio.strip()

    prev_id = str(row["ai_interaction_id"] or "").strip() if use_previous_interaction else ""
    req_body: Dict[str, Any] = {
        "model": clean_model,
        "input": full_prompt if prev_id else [
            {"type": "text", "text": full_prompt},
            {"type": "image", "mime_type": "image/jpeg", "data": b64_in},
        ],
        "response_format": resp_format,
    }
    if prev_id:
        req_body["previous_interaction_id"] = prev_id

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Api-Revision": INTERACTIONS_API_REVISION,
    }

    resp = requests.post(url, headers=headers, json=req_body, timeout=90)
    if resp.status_code != 200:
        detail = resp.text[:300]
        try:
            err_j = resp.json()
            if isinstance(err_j, dict) and isinstance(err_j.get("error"), dict):
                detail = str(err_j["error"].get("message") or detail)
        except Exception:
            pass
        raise ValueError(f"Gemini Image API error ({resp.status_code}): {detail}")

    body = resp.json()
    img_b64 = ""
    out_img = body.get("output_image")
    if isinstance(out_img, dict) and out_img.get("data"):
        img_b64 = str(out_img["data"])
    if not img_b64:
        for blk in reversed(body.get("outputs") or []):
            if isinstance(blk, dict) and blk.get("type") == "image" and blk.get("data"):
                img_b64 = str(blk["data"])
                break
    if not img_b64:
        for step in reversed(body.get("steps") or []):
            if not isinstance(step, dict) or step.get("type") != "model_output":
                continue
            for blk in step.get("content") or []:
                if isinstance(blk, dict) and blk.get("type") == "image" and blk.get("data"):
                    img_b64 = str(blk["data"])
                    break
            if img_b64:
                break

    if not img_b64:
        raise ValueError("Gemini Image API did not return generated image bytes.")

    out_bytes = base64.b64decode(img_b64)
    interaction_id = str(body.get("id") or "")
    ym = datetime.now(timezone.utc).strftime("%Y-%m")
    src_stem = Path(str(row["filename"])).stem
    out_filename = f"{src_stem}_ai.jpg"
    ingested = ingest_uploaded_file(
        root,
        out_filename,
        out_bytes,
        captured_override=str(row["captured_at"]),
        gps_override=(float(row["gps_lat"]), float(row["gps_lon"]))
        if row["gps_lat"] is not None and row["gps_lon"] is not None
        else None,
        notes=f"AI Lab ({clean_model}): {full_prompt[:220]}",
        parent_id=int(row["id"]),
        ai_interaction_id=interaction_id,
        target_subdir=f"Creations/{ym}",
    )
    return {
        "interaction_id": interaction_id,
        "model": clean_model,
        "item": ingested["item"],
    }
