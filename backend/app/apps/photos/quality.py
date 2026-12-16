from __future__ import annotations

import json
import re
import sqlite3
from typing import List, Optional, Tuple

_SCREENSHOT_NAME_RE = re.compile(
    r"(?:^|[\s_\-/])(screenshot|screen[\s_]?shot|screen[\s_]?recording|snip|clipboard)(?:$|[\s_\-./0-9])",
    re.I,
)

_BLANK_CAPTION_RE = re.compile(
    r"\b(completely (?:black|dark|blank|white)|blank (?:white|black|image|screen|frame)|black screen|pitch black|solid (?:black|white)|lens cap|pocket shot|no (?:visible|discernible) content)\b",
    re.I,
)

_BLUR_CAPTION_RE = re.compile(
    r"\b((?:heavily|highly|extremely|very|severely) blurr(?:y|ed)|out[- ]of[- ]focus|motion blur|unfocused|blurry (?:image|photo|shot|view|close-up|interior|portrait))\b",
    re.I,
)

_JUNK_PHOTO_PHRASES = (
    "screenshot",
    "receipt",
    "invoice",
    "document scan",
    "whiteboard",
    "qr code",
    "barcode",
    "blurry",
    "out of focus",
    "accidental",
    "pocket shot",
    "lens cap",
    "black screen",
    "blank image",
    "text screenshot",
    "meme",
)


def _palette_looks_blank_or_pocket(palette_json: str) -> bool:
    try:
        colors = json.loads(palette_json or "[]")
    except Exception:
        return False
    if not isinstance(colors, list) or not colors:
        return False
    lumas: List[float] = []
    for raw in colors:
        hx = str(raw or "").strip().lstrip("#")
        if len(hx) != 6:
            continue
        try:
            r = int(hx[0:2], 16)
            g = int(hx[2:4], 16)
            b = int(hx[4:6], 16)
        except ValueError:
            continue
        lumas.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
    if not lumas:
        return False
    if max(lumas) < 24.0:
        return True
    if (max(lumas) - min(lumas)) < 14.0 and (max(lumas) < 32.0 or min(lumas) > 236.0):
        return True
    return False


def evaluate_photo_showcase_quality(row: sqlite3.Row) -> Tuple[bool, float]:
    """Return (is_eligible, quality_score) for Front Page & Companion Frame showcase views."""
    favorite = bool(row["favorite"])
    flag = str(row["flag"] or "unflagged").strip().lower()
    if flag == "reject":
        return False, -1.0

    keys = row.keys() if hasattr(row, "keys") else ()
    rating = int(row["rating"] or 0)
    sharpness = float(row["sharpness"] or 0.0)
    width = int(row["width"] or 0)
    height = int(row["height"] or 0)
    filename = str(row["filename"] or "")
    ext = str(row["ext"] or "").strip().lower()
    folder_rel = str(row["folder_rel"] or "")
    camera_make = str(row["camera_make"] or "").strip()
    camera_model = str(row["camera_model"] or "").strip()
    location_label = str(row["location_label"] or "").strip()
    ai_caption = str(row["ai_caption"] or "").strip()
    ai_scene = str(row["ai_scene"] or "").strip()
    ai_tags_json = str(row["ai_tags_json"] or "")
    ocr_text = str(row["ocr_text"] or "").strip()
    palette_json = str(row["palette_json"] or "")
    face_count = int((row["face_count"] if "face_count" in keys else 0) or 0)

    is_curated = favorite or flag == "pick" or rating >= 3
    if not is_curated:
        if _SCREENSHOT_NAME_RE.search(f"{folder_rel}/{filename}"):
            return False, -1.0
        if ext == ".png" and not camera_make and not camera_model:
            return False, -1.0
        if len(ocr_text) >= 80:
            return False, -1.0
        text_blob = f"{ai_scene} {ai_tags_json} {ai_caption}".lower()
        if any(phrase in text_blob for phrase in _JUNK_PHOTO_PHRASES):
            return False, -1.0
        if sharpness > 0.0 and sharpness < 45.0:
            return False, -1.0
        if _palette_looks_blank_or_pocket(palette_json):
            return False, -1.0
        if width > 0 and height > 0:
            short_side = min(width, height)
            aspect = max(width, height) / max(1, short_side)
            if short_side < 400 or aspect > 3.2:
                return False, -1.0

    score = 0.0
    if favorite:
        score += 100.0
    if flag == "pick":
        score += 60.0
    score += 15.0 * max(0, min(5, rating))
    if face_count > 0:
        score += 35.0
        if face_count >= 2:
            score += 10.0
    if camera_make or camera_model:
        score += 25.0
    if location_label:
        score += 15.0
    if ai_caption:
        score += 15.0
    if sharpness > 0.0:
        score += min(30.0, sharpness / 40.0)
    return True, score


def classify_auto_trash_candidate(
    row: sqlite3.Row,
    *,
    include_ai_blur: bool = True,
    severe_blur_threshold: float = 25.0,
    ai_blur_max_sharpness: float = 180.0,
) -> Optional[Tuple[str, str]]:
    """Return (reason_key, description) when a photo is blank, dark/pocket, or severely blurred."""
    if str(row["media_type"] or "photo").strip().lower() != "photo":
        return None
    if int(row["trashed"] or 0) == 1:
        return None

    keys = row.keys() if hasattr(row, "keys") else ()
    flag = str(row["flag"] or "").strip().lower()
    if bool(row["favorite"]) or flag == "pick" or int(row["rating"] or 0) >= 3:
        return None
    if "auto_cull_exempt" in keys and int(row["auto_cull_exempt"] or 0) == 1:
        return None

    sharpness = float(row["sharpness"] or 0.0)
    palette_json = str(row["palette_json"] or "")
    text_blob = f"{row['ai_caption'] or ''} {row['ai_scene'] or ''} {row['ai_tags_json'] or ''}"

    if sharpness < 5.0 or _palette_looks_blank_or_pocket(palette_json) or _BLANK_CAPTION_RE.search(text_blob):
        return ("blank_dark", "Blank / black / pocket frame")
    if sharpness < severe_blur_threshold:
        return ("severe_blur", f"Severe blur (sharpness {sharpness:.1f})")
    if include_ai_blur and sharpness < ai_blur_max_sharpness and _BLUR_CAPTION_RE.search(text_blob):
        return ("ai_blur", "AI Vision flagged blurry / out of focus")
    return None
