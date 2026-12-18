from __future__ import annotations

import base64
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional, Union

from PIL import Image
import requests

from ...core.database import get_core_settings, normalize_photos_vision_batch_size
from ...core.llm import (
    INTERACTIONS_API_REVISION,
    call_gemini_multimodal_json,
    call_local_vision_json,
    get_loaded_local_model,
    require_gemini_key,
)
from .db import get_photos_connection, photos_thumbs_dir, resolve_photos_root, row_to_photo_item, sync_photo_fts
from .imaging import extract_video_sample_frames, generate_thumbnails, has_ffmpeg_video_support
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

_VIDEO_VISION_PROMPT = (
    "Analyze these chronological sample frames from a personal video clip for an offline search catalog.\n"
    "Describe the overall activity, setting, people/pets/objects, and any visible signs or screen text across the clip.\n"
    "Return JSON with exact shape:\n"
    '{\n'
    '  "caption": "One concise descriptive sentence summarizing the video clip action and setting",\n'
    '  "scene": "Short category like Video, Family, Travel, Sports, Pets, Gaming, Event, Document",\n'
    '  "tags": ["lowercase", "searchable", "keywords", "up to 8"],\n'
    '  "ocr_text": "Any legible signs, captions, or screen text visible across frames verbatim, or empty string"\n'
    "}"
)

_PLACEHOLDER_VIDEO_CAPTION_TOKENS: tuple[str, ...] = (
    "video reel",
    "no visual content",
    "video file metadata",
    "video file information",
    "video file details",
    "video file listing",
    "video file interface",
    "details of a video file",
    "displaying a video file",
    "dark or black screen",
    "entirely black and contains no visible",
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


def _call_local_vision_json(
    core_conn: sqlite3.Connection,
    jpeg_input: Union[bytes, List[bytes]],
    *,
    prompt: str = _VISION_PROMPT,
    image_labels: Optional[List[str]] = None,
) -> tuple[Dict[str, Any], str]:
    images = [jpeg_input] if isinstance(jpeg_input, (bytes, bytearray)) else list(jpeg_input)
    return call_local_vision_json(
        core_conn,
        prompt,
        images,
        image_labels=image_labels,
        temperature=0.15,
        timeout=90,
        _get_loaded_fn=get_loaded_local_model,
        _post_fn=requests.post,
    )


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
    skipped_videos = 0
    now_iso = datetime.now(timezone.utc).isoformat()

    for pid in photo_ids[:100]:
        row = photos_conn.execute(
            "SELECT * FROM photos WHERE id = ? AND trashed = 0", (int(pid),)
        ).fetchone()
        if row is None:
            continue
        try:
            is_video = str(row["media_type"] or "").strip().lower() == "video"
            if is_video:
                src_video = root / str(row["rel_path"])
                frames = extract_video_sample_frames(
                    src_video,
                    duration_sec=row["duration_sec"],
                    count=3,
                    max_dim=768,
                )
                if not frames:
                    skipped_videos += 1
                    errors.append(f"#{pid}: Skipped video (install ffmpeg to extract real frames)")
                    continue
                if prov == "local":
                    labels = [f"Frame {idx + 1} of {len(frames)}" for idx in range(len(frames))]
                    parsed, model_used = _call_local_vision_json(
                        core_conn,
                        frames,
                        prompt=_VIDEO_VISION_PROMPT,
                        image_labels=labels,
                    )
                else:
                    parsed = call_gemini_multimodal_json(
                        api_key, _VISION_PROMPT, "image/jpeg", frames[0], temperature=0.15, timeout=60
                    )
                    model_used = str(get_core_settings(core_conn).get("gemini_model") or "gemini")
            elif prov == "local":
                jpeg_bytes = _get_preview_jpeg_bytes(root, row, max_dim=1024)
                parsed, model_used = _call_local_vision_json(core_conn, [jpeg_bytes])
            else:
                jpeg_bytes = _get_preview_jpeg_bytes(root, row, max_dim=1024)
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

    return {
        "analyzed": len(updated_items),
        "items": updated_items,
        "errors": errors,
        "skipped_videos": skipped_videos,
    }


_DOC_VERIFY_PROMPT = (
    "Strictly classify this private photo for clutter cleanup (local-only, never uploaded).\n"
    "Is this a financial/bank statement, a store receipt/invoice, another paper document/screenshot, OR a normal personal photo to keep?\n"
    "Return JSON with exact shape:\n"
    "{\n"
    '  "category": "receipt" | "financial_statement" | "paper_doc_screenshot" | "keep_photo",\n'
    '  "reason": "Brief 1-sentence reason (e.g. Grocery store itemized receipt or Monthly checking statement)",\n'
    '  "caption": "Short objective caption",\n'
    '  "tags": ["up", "to", "6", "lowercase", "tags"],\n'
    '  "ocr_summary": "Main header/merchant/institution name visible, or empty string"\n'
    "}"
)


def verify_document_candidates_local(
    core_conn: sqlite3.Connection,
    photos_conn: sqlite3.Connection,
    root: Path,
    photo_ids: List[int],
) -> Dict[str, Any]:
    """Verify suspected receipt/statement/paper photos strictly using Local Vision LLM (zero cloud upload)."""
    loaded_local = get_loaded_local_model(core_conn)
    if not loaded_local:
        raise ValueError(
            "Local Vision LLM is not currently active. Start a local vision model in System Settings first—financial documents are never sent to cloud APIs."
        )

    verified = 0
    results: List[Dict[str, Any]] = []
    errors: List[str] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for pid in photo_ids[:40]:
        row = photos_conn.execute(
            "SELECT * FROM photos WHERE id = ? AND trashed = 0 AND media_type = 'photo'",
            (int(pid),),
        ).fetchone()
        if row is None:
            continue
        try:
            jpeg_bytes = _get_preview_jpeg_bytes(root, row, max_dim=1024)
            parsed, model_used = _call_local_vision_json(
                core_conn,
                [jpeg_bytes],
                prompt=_DOC_VERIFY_PROMPT,
            )
            raw_cat = str(parsed.get("category") or "paper_doc_screenshot").strip().lower()
            if raw_cat not in ("receipt", "financial_statement", "paper_doc_screenshot", "keep_photo"):
                raw_cat = "paper_doc_screenshot"
            reason = str(parsed.get("reason") or "").strip()[:240]
            caption = str(parsed.get("caption") or reason).strip()[:400]
            raw_tags = parsed.get("tags") or []
            tags = [str(t).strip().lower()[:40] for t in raw_tags if str(t).strip()][:10] if isinstance(raw_tags, list) else []
            if raw_cat == "receipt" and "receipt" not in tags:
                tags.insert(0, "receipt")
            elif raw_cat == "financial_statement" and "bank statement" not in tags:
                tags.insert(0, "bank statement")
            ocr = str(parsed.get("ocr_summary") or "").strip()[:500]
            scene_map = {
                "receipt": "Document",
                "financial_statement": "Document",
                "paper_doc_screenshot": "Document",
                "keep_photo": str(row["ai_scene"] or "Photo"),
            }
            exempt_val = 1 if raw_cat == "keep_photo" else int(row["auto_cull_exempt"] or 0)
            photos_conn.execute(
                """
                UPDATE photos
                SET ai_caption = ?, ai_tags_json = ?, ocr_text = CASE WHEN ? != '' THEN ? ELSE ocr_text END,
                    ai_scene = ?, ai_model = ?, ai_analyzed_at = ?, auto_cull_exempt = ?, updated_at = ?
                WHERE id = ?
                """,
                (caption, json.dumps(tags), ocr, ocr, scene_map[raw_cat], model_used, now_iso, exempt_val, now_iso, int(pid)),
            )
            sync_photo_fts(photos_conn, int(pid))
            photos_conn.commit()
            verified += 1
            results.append(
                {
                    "photo_id": int(pid),
                    "category": raw_cat,
                    "reason": reason or f"Local AI: {raw_cat}",
                    "model": model_used,
                }
            )
        except Exception as exc:
            errors.append(f"#{pid}: {exc}")

    return {"verified": verified, "results": results, "errors": errors}


def clear_placeholder_video_vision_tags(photos_conn: sqlite3.Connection) -> Dict[str, Any]:
    """Reset synthetic 'VIDEO REEL' placeholder vision tags on videos while keeping genuine frame captions."""
    rows = photos_conn.execute(
        """
        SELECT id, ai_caption, ocr_text
        FROM photos
        WHERE media_type = 'video' AND ai_analyzed_at IS NOT NULL AND ai_analyzed_at != ''
        """
    ).fetchall()
    now_iso = datetime.now(timezone.utc).isoformat()
    cleared_ids: List[int] = []
    for row in rows:
        ocr_low = str(row["ocr_text"] or "").lower()
        cap_low = str(row["ai_caption"] or "").lower()
        if "video reel" in ocr_low or any(tok in cap_low for tok in _PLACEHOLDER_VIDEO_CAPTION_TOKENS):
            pid = int(row["id"])
            photos_conn.execute(
                """
                UPDATE photos
                SET ai_caption = '', ai_tags_json = '[]', ocr_text = '', ai_scene = '',
                    ai_model = '', ai_analyzed_at = '', updated_at = ?
                WHERE id = ?
                """,
                (now_iso, pid),
            )
            sync_photo_fts(photos_conn, pid)
            cleared_ids.append(pid)
    if cleared_ids:
        photos_conn.commit()
    return {"cleared_count": len(cleared_ids), "cleared_ids": cleared_ids}


def run_background_local_vision_sweep(
    core_conn: sqlite3.Connection,
    limit: Optional[int] = None,
) -> str:
    """Strictly uses the currently loaded Local Vision LLM — never sends photos to cloud automatically."""
    cfg = get_core_settings(core_conn)
    if not cfg.get("local_llm_enabled"):
        return "Local LLM disabled"
    eff_limit = normalize_photos_vision_batch_size(
        limit if limit is not None else cfg.get("photos_vision_batch_size")
    )
    ffmpeg_ok = has_ffmpeg_video_support()
    root, _ = resolve_photos_root(core_conn)
    pconn = get_photos_connection(root)
    try:
        if ffmpeg_ok:
            sql = """
                SELECT id FROM photos
                WHERE trashed = 0 AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '')
                ORDER BY captured_at DESC, id DESC
                LIMIT ?
            """
        else:
            sql = """
                SELECT id FROM photos
                WHERE trashed = 0 AND media_type != 'video'
                  AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '')
                ORDER BY captured_at DESC, id DESC
                LIMIT ?
            """
        rows = pconn.execute(sql, (eff_limit,)).fetchall()
        ids = [int(r["id"]) for r in rows]
        if not ids:
            if not ffmpeg_ok:
                vid_pending = pconn.execute(
                    """
                    SELECT 1 FROM photos
                    WHERE trashed = 0 AND media_type = 'video'
                      AND (ai_analyzed_at IS NULL OR ai_analyzed_at = '')
                    LIMIT 1
                    """
                ).fetchone()
                if vid_pending is not None:
                    return "All photos already analyzed (videos skipped — install ffmpeg for video frames)"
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


def pick_burst_winner_with_vision(
    core_conn: sqlite3.Connection,
    photos_conn: sqlite3.Connection,
    root: Path,
    photo_ids: List[int],
) -> Dict[str, Any]:
    """Compare up to 5 burst shots side-by-side via Local Vision LLM and pick the sharpest/best keeper."""
    clean_ids: List[int] = []
    seen: set[int] = set()
    for pid in photo_ids:
        ival = int(pid)
        if ival not in seen:
            seen.add(ival)
            clean_ids.append(ival)

    if len(clean_ids) < 2:
        raise ValueError("Select at least 2 photos in a burst group for AI comparison.")

    placeholders = ",".join("?" for _ in clean_ids)
    rows = photos_conn.execute(
        f"SELECT * FROM photos WHERE id IN ({placeholders}) AND trashed = 0",
        clean_ids,
    ).fetchall()
    if len(rows) < 2:
        raise ValueError("At least 2 active photos are required for burst comparison.")

    # Cap at 5 candidates so 5x 512px images comfortably fit inside -c 16384.
    ranked_rows = sorted(
        rows,
        key=lambda r: (
            float(r["sharpness"] or 0.0),
            int(r["width"] or 0) * int(r["height"] or 0),
        ),
        reverse=True,
    )[:5]

    images_jpeg: List[bytes] = []
    labels: List[str] = []
    candidate_ids: List[int] = []
    for r in ranked_rows:
        pid = int(r["id"])
        images_jpeg.append(_get_preview_jpeg_bytes(root, r, max_dim=512))
        labels.append(
            f"Candidate photo_id={pid} ({r['filename']}, {int(r['width'] or 0)}x{int(r['height'] or 0)}, "
            f"sharpness={float(r['sharpness'] or 0.0):.1f})"
        )
        candidate_ids.append(pid)

    prompt = (
        "You are a photo editor picking the single best keeper from a burst sequence of similar photos.\n"
        f"Compare ONLY these candidate photo IDs: {candidate_ids}.\n"
        "Evaluate facial expressions (eyes open, natural smile, no blinking), subject sharpness (crisp focus vs motion blur), "
        "lighting, and framing/composition.\n"
        "Return strict JSON with this exact shape:\n"
        "{\n"
        f'  "winner_id": <one integer from {candidate_ids}>,\n'
        '  "reason": "1-2 concise sentences explaining why this shot wins (e.g., eyes open, sharpest focus, best smile/framing)",\n'
        '  "notes": {"<photo_id>": "short 4-8 word note for each candidate"}\n'
        "}"
    )

    parsed, model_used = call_local_vision_json(
        core_conn,
        prompt,
        images_jpeg,
        image_labels=labels,
        temperature=0.15,
        timeout=90,
        _get_loaded_fn=get_loaded_local_model,
        _post_fn=requests.post,
    )

    raw_winner = parsed.get("winner_id")
    winner_id = candidate_ids[0]
    try:
        cand = int(raw_winner)
        if cand in candidate_ids:
            winner_id = cand
    except (TypeError, ValueError):
        pass

    reason = str(parsed.get("reason") or "").strip()[:320]
    if not reason:
        reason = f"Selected #{winner_id} as the cleanest, sharpest frame in this burst."

    notes: Dict[str, str] = {}
    raw_notes = parsed.get("notes")
    if isinstance(raw_notes, dict):
        for k, v in raw_notes.items():
            sk = str(k).strip()
            sv = str(v or "").strip()[:120]
            if sk and sv:
                notes[sk] = sv

    return {
        "winner_id": winner_id,
        "reason": reason,
        "model": model_used,
        "notes": notes,
    }
