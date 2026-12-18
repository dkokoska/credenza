from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .db import photos_thumbs_dir, row_to_photo_item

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


_FINANCIAL_STATEMENT_RE = re.compile(
    r"\b(bank statement|account statement|credit card statement|monthly statement|billing statement|"
    r"checking account|savings account|statement period|beginning balance|ending balance|"
    r"routing number|account summary|minimum payment|pay to the order of|void check|"
    r"wire transfer|direct deposit|tax return|form w-2|w2 form|form 1099|1040|mortgage statement|brokerage statement)\b",
    re.I,
)

_RECEIPT_RE = re.compile(
    r"\b(receipt|invoice|subtotal|sales tax|order total|grand total|balance due|change due|"
    r"amount tendered|merchant copy|customer copy|thank you for shopping|pos terminal|itemized bill)\b",
    re.I,
)

_PAPER_DOC_RE = re.compile(
    r"\b(document scan|scanned document|paper document|whiteboard|shipping label|tracking number|"
    r"qr code|barcode|wifi password|text screenshot|boarding pass|insurance card)\b",
    re.I,
)


def visual_thumbnail_looks_like_document(root: Path, photo_id: int) -> Tuple[bool, float, str]:
    """100% local Pillow + NumPy visual heuristic to spot paper pages/receipts/statements by neutral bright stock + dark text strokes."""
    thumbs_dir = photos_thumbs_dir(root)
    target: Optional[Path] = None
    for sub in ("sm", "lg"):
        cand = thumbs_dir / sub / f"{int(photo_id)}.webp"
        if cand.is_file():
            target = cand
            break
    if target is None:
        return False, 0.0, ""

    try:
        with Image.open(target) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((160, 160), Image.Resampling.BILINEAR)
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
    except Exception:
        return False, 0.0, ""

    if arr.ndim != 3 or arr.shape[0] < 32 or arr.shape[1] < 32:
        return False, 0.0, ""

    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)
    sat = (max_c - min_c) / np.maximum(max_c, 1e-4)

    paper_frac = float(np.mean((luma >= 0.62) & (sat <= 0.18)))
    ink_frac = float(np.mean((luma <= 0.46) & (sat <= 0.25)))

    dx = np.abs(luma[:, 1:] - luma[:, :-1])
    dy = np.abs(luma[1:, :] - luma[:-1, :])
    edge_x = dx[:-1, :]
    edge_y = dy[:, :-1]
    grad = edge_x + edge_y
    text_edge_mask = grad >= 0.14
    edge_frac = float(np.mean(text_edge_mask))
    row_activity = np.mean(text_edge_mask, axis=1)
    text_row_frac = float(np.mean(row_activity >= 0.05))

    if (
        paper_frac >= 0.46
        and 0.02 <= ink_frac <= 0.45
        and 0.045 <= edge_frac <= 0.60
        and text_row_frac >= 0.18
    ):
        conf = min(0.88, 0.56 + 0.25 * paper_frac + 0.25 * min(1.0, text_row_frac))
        return (
            True,
            round(float(conf), 2),
            f"Visual paper/text layout ({int(round(paper_frac * 100))}% bright page, multi-line text contrast)",
        )
    return False, 0.0, ""


def classify_document_clutter(
    row: sqlite3.Row,
    *,
    root: Optional[Path] = None,
    face_count: int = 0,
    include_visual_heuristic: bool = True,
) -> Optional[Tuple[str, float, str, bool]]:
    """Return (category, confidence, reason, needs_local_verify) for receipts, statements, or paper clutter."""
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

    filename = str(row["filename"] or "")
    folder_rel = str(row["folder_rel"] or "")
    ext = str(row["ext"] or "").strip().lower()
    camera_make = str(row["camera_make"] or "").strip()
    camera_model = str(row["camera_model"] or "").strip()
    ai_scene = str(row["ai_scene"] or "").strip()
    ai_caption = str(row["ai_caption"] or "").strip()
    ai_tags_json = str(row["ai_tags_json"] or "")
    ocr_text = str(row["ocr_text"] or "").strip()

    full_blob = f"{filename} {folder_rel} {ai_scene} {ai_tags_json} {ai_caption} {ocr_text}"

    fin_hit = _FINANCIAL_STATEMENT_RE.search(full_blob)
    if fin_hit:
        return ("financial_statement", 0.94, f"Statement keyword: '{fin_hit.group(0)}'", False)

    rec_hit = _RECEIPT_RE.search(full_blob)
    if rec_hit:
        return ("receipt", 0.91, f"Receipt keyword: '{rec_hit.group(0)}'", False)

    doc_hit = _PAPER_DOC_RE.search(full_blob)
    if doc_hit:
        return ("paper_doc_screenshot", 0.84, f"Doc keyword: '{doc_hit.group(0)}'", False)

    if ai_scene.lower() in ("document", "documents", "receipt", "screenshot", "whiteboard"):
        return ("paper_doc_screenshot", 0.82, f"AI Scene: {ai_scene}", False)

    if len(ocr_text) >= 85:
        return ("paper_doc_screenshot", 0.78, f"Dense printed text detected ({len(ocr_text)} chars)", False)

    if _SCREENSHOT_NAME_RE.search(f"{folder_rel}/{filename}") or (ext == ".png" and not camera_make and not camera_model):
        return ("paper_doc_screenshot", 0.75, "Screenshot / non-camera PNG capture", False)

    if include_visual_heuristic and not row["ai_analyzed_at"] and int(face_count) == 0 and root is not None:
        matched, conf, vis_reason = visual_thumbnail_looks_like_document(root, int(row["id"]))
        if matched:
            return ("paper_doc_screenshot", conf, vis_reason, True)

    return None


def scan_document_clutter(
    pconn: sqlite3.Connection,
    *,
    root: Optional[Path] = None,
    categories: Optional[List[str]] = None,
    include_visual_heuristic: bool = True,
    limit: int = 200,
) -> Dict[str, Any]:
    """Scan active vault photos 100% locally for receipts, bank statements, and paper/screenshot clutter."""
    allowed_cats = {c.strip().lower() for c in (categories or []) if c.strip()}
    rows = pconn.execute(
        """
        SELECT p.*,
               (SELECT COUNT(*) FROM photo_faces pf WHERE pf.photo_id = p.id) AS face_count
        FROM photos p
        WHERE p.trashed = 0 AND p.media_type = 'photo'
        ORDER BY p.captured_at DESC, p.id DESC
        """
    ).fetchall()

    counts_by_cat: Dict[str, int] = {
        "receipt": 0,
        "financial_statement": 0,
        "paper_doc_screenshot": 0,
    }
    unanalyzed_photo_count = 0
    candidates: List[Dict[str, Any]] = []
    cap = max(1, min(500, int(limit)))

    for r in rows:
        if not r["ai_analyzed_at"]:
            unanalyzed_photo_count += 1
        fc = int(r["face_count"] or 0)
        hit = classify_document_clutter(
            r,
            root=root,
            face_count=fc,
            include_visual_heuristic=include_visual_heuristic,
        )
        if hit is None:
            continue
        cat, conf, reason, needs_local_verify = hit
        counts_by_cat[cat] = counts_by_cat.get(cat, 0) + 1
        if allowed_cats and cat not in allowed_cats:
            continue
        if len(candidates) < cap:
            candidates.append(
                {
                    "item": row_to_photo_item(r),
                    "category": cat,
                    "confidence": float(conf),
                    "reason": reason,
                    "needs_local_verify": bool(needs_local_verify),
                }
            )

    candidates.sort(key=lambda c: (-float(c["confidence"]), -int(c["item"]["id"])))
    return {
        "total_scanned": len(rows),
        "unanalyzed_photo_count": unanalyzed_photo_count,
        "counts_by_category": counts_by_cat,
        "candidates": candidates,
    }
