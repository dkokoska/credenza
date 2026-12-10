from datetime import datetime, timezone
import hashlib
import io
import json
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET
import zipfile
import zlib

MAX_DOCX_XML_BYTES = 10 * 1024 * 1024

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    call_gemini_cloud_only_json,
    call_gemini_json,
    call_gemini_multimodal_json,
    call_local_loaded_json,
    get_last_llm_model_used,
)
from .models import (
    EssayAssignmentCreate,
    EssayGradeRequest,
    EssayLessonPlanRequest,
    EssayRubricCreate,
    EssayScoreOverrideRequest,
    EssaySubmissionMetaUpdate,
)

RUBRIC_TYPES = {
    "Expository",
    "Argumentative",
    "Narrative",
    "Literary Analysis",
    "Research",
    "Persuasive",
    "Journalism",
    "Custom",
}

MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def _slugify(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return slug[:40] or "custom_rubric"


def _letter_from_score(score: float) -> str:
    if score >= 97:
        return "A+"
    if score >= 93:
        return "A"
    if score >= 90:
        return "A-"
    if score >= 87:
        return "B+"
    if score >= 83:
        return "B"
    if score >= 80:
        return "B-"
    if score >= 77:
        return "C+"
    if score >= 73:
        return "C"
    if score >= 70:
        return "C-"
    if score >= 67:
        return "D+"
    if score >= 60:
        return "D"
    return "F"


def _closest_level_label(score: float, levels: List[Dict[str, Any]]) -> str:
    if not levels:
        return ""
    best = min(levels, key=lambda lv: abs(float(lv.get("points", 0)) - score))
    return str(best.get("label") or "")


def _normalize_criteria(
    criteria_in: List[Dict[str, Any]],
    scoring_mode: str,
) -> Tuple[List[Dict[str, Any]], float]:
    mode = "percentage" if scoring_mode == "percentage" else "points"
    cleaned: List[Dict[str, Any]] = []
    for c in criteria_in:
        cname = str(c.get("name") or "").strip()
        if not cname:
            continue
        raw_levels = c.get("levels") or []
        levels: List[Dict[str, Any]] = []
        for lv in raw_levels:
            if not isinstance(lv, dict):
                continue
            lbl = str(lv.get("label") or "").strip()
            if not lbl:
                continue
            try:
                pts = float(lv.get("points", 0))
            except (TypeError, ValueError):
                pts = 0.0
            levels.append({
                "label": lbl,
                "points": round(pts, 2),
                "description": str(lv.get("description") or "").strip(),
            })
        levels.sort(key=lambda x: x["points"])

        if mode == "points":
            max_pts = float(c.get("max_points") or 0.0)
            if max_pts <= 0 and levels:
                max_pts = max(lv["points"] for lv in levels)
            if max_pts <= 0:
                max_pts = float(c.get("weight") or 20.0)
            cleaned.append({
                "name": cname,
                "max_points": round(max_pts, 2),
                "weight": 0.0,
                "description": str(c.get("description") or "").strip(),
                "levels": levels,
            })
        else:
            w = max(1.0, float(c.get("weight") or c.get("max_points") or 20.0))
            cleaned.append({
                "name": cname,
                "max_points": 100.0,
                "weight": w,
                "description": str(c.get("description") or "").strip(),
                "levels": levels,
            })

    if not cleaned:
        raise ValueError("Provide at least one named criterion.")

    if mode == "points":
        total_points = round(sum(c["max_points"] for c in cleaned), 2)
        if total_points <= 0:
            total_points = 100.0
        for c in cleaned:
            c["weight"] = round((c["max_points"] / total_points) * 100.0, 1)
        return cleaned, total_points

    total_w = sum(c["weight"] for c in cleaned)
    running = 0.0
    for idx, c in enumerate(cleaned):
        if idx < len(cleaned) - 1:
            norm = round((c["weight"] / total_w) * 100.0, 1)
            c["weight"] = norm
            running += norm
        else:
            c["weight"] = round(max(1.0, 100.0 - running), 1)
    return cleaned, 100.0


def _rubric_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        criteria = json.loads(row["criteria_json"] or "[]")
    except Exception:
        criteria = []
    scoring_mode = row["scoring_mode"] or "points"
    total_points = float(row["total_points"] or 100.0)
    return {
        "id": row["id"],
        "name": row["name"],
        "rubric_type": row["rubric_type"] or "Expository",
        "scoring_mode": scoring_mode,
        "total_points": total_points,
        "grade_level": row["grade_level"] or "High School",
        "description": row["description"] or "",
        "criteria": criteria,
        "is_builtin": bool(row["is_builtin"]),
        "created_at": row["created_at"],
    }


def list_rubrics(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM essay_rubrics ORDER BY is_builtin DESC, created_at ASC, name ASC"
    ).fetchall()
    return [_rubric_row_to_dict(r) for r in rows]


def create_rubric(conn: sqlite3.Connection, payload: EssayRubricCreate) -> Dict[str, Any]:
    name = (payload.name or "").strip()
    if not name:
        raise ValueError("Rubric name is required.")
    if not payload.criteria:
        raise ValueError("Add at least one rubric criterion.")

    scoring_mode = "percentage" if payload.scoring_mode == "percentage" else "points"
    rubric_type = (payload.rubric_type or "Custom").strip()
    if rubric_type not in RUBRIC_TYPES:
        rubric_type = "Custom"

    cleaned_criteria, total_points = _normalize_criteria(
        [c.model_dump() for c in payload.criteria],
        scoring_mode,
    )

    base_id = _slugify(name)
    rid = base_id
    suffix = 2
    while conn.execute("SELECT 1 FROM essay_rubrics WHERE id = ?", (rid,)).fetchone():
        rid = f"{base_id}_{suffix}"
        suffix += 1

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO essay_rubrics (
            id, name, rubric_type, scoring_mode, total_points, grade_level, description, criteria_json, is_builtin, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """,
        (
            rid,
            name,
            rubric_type,
            scoring_mode,
            total_points,
            (payload.grade_level or "High School").strip(),
            (payload.description or "").strip(),
            json.dumps(cleaned_criteria),
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM essay_rubrics WHERE id = ?", (rid,)).fetchone()
    return _rubric_row_to_dict(row)


def update_rubric(
    conn: sqlite3.Connection,
    rubric_id: str,
    payload: EssayRubricCreate,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM essay_rubrics WHERE id = ?", (rubric_id,)).fetchone()
    if not existing:
        raise ValueError(f"Rubric '{rubric_id}' not found.")

    name = (payload.name or "").strip()
    if not name:
        raise ValueError("Rubric name is required.")

    scoring_mode = "percentage" if payload.scoring_mode == "percentage" else "points"
    rubric_type = (payload.rubric_type or "Custom").strip()
    if rubric_type not in RUBRIC_TYPES:
        rubric_type = "Custom"

    cleaned_criteria, total_points = _normalize_criteria(
        [c.model_dump() for c in payload.criteria],
        scoring_mode,
    )

    conn.execute(
        """
        UPDATE essay_rubrics
        SET name = ?, rubric_type = ?, scoring_mode = ?, total_points = ?,
            grade_level = ?, description = ?, criteria_json = ?
        WHERE id = ?
        """,
        (
            name,
            rubric_type,
            scoring_mode,
            total_points,
            (payload.grade_level or "High School").strip(),
            (payload.description or "").strip(),
            json.dumps(cleaned_criteria),
            rubric_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM essay_rubrics WHERE id = ?", (rubric_id,)).fetchone()
    return _rubric_row_to_dict(row)


def delete_rubric(conn: sqlite3.Connection, rubric_id: str) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM essay_rubrics WHERE id = ?", (rubric_id,)).fetchone()
    if not row:
        raise ValueError(f"Rubric '{rubric_id}' not found.")
    if row["is_builtin"]:
        raise ValueError("Built-in rubrics cannot be deleted.")
    in_use = conn.execute(
        "SELECT COUNT(*) AS cnt FROM essay_assignments WHERE rubric_id = ?",
        (rubric_id,),
    ).fetchone()["cnt"]
    if in_use > 0:
        raise ValueError(
            "Cannot delete a rubric that is linked to one or more assignments. Reassign or delete those assignments first."
        )
    conn.execute("DELETE FROM essay_rubrics WHERE id = ?", (rubric_id,))
    conn.commit()
    return {"deleted": rubric_id}


def _assignment_row_to_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
    rubric_row = conn.execute(
        "SELECT name, rubric_type, scoring_mode, total_points FROM essay_rubrics WHERE id = ?",
        (row["rubric_id"],),
    ).fetchone()
    subs = conn.execute(
        """
        SELECT overall_score, earned_points, max_points, class_period, ai_risk_level, criteria_scores_json
        FROM essay_submissions
        WHERE assignment_id = ?
        """,
        (row["id"],),
    ).fetchall()

    sub_count = len(subs)
    scores: List[float] = []
    earned_list: List[float] = []
    ai_flagged = 0
    dist = {"a": 0, "b": 0, "c": 0, "df": 0}
    period_buckets: Dict[str, List[float]] = {}
    crit_pcts: Dict[str, List[float]] = {}

    for s in subs:
        sc = float(s["overall_score"])
        scores.append(sc)
        earned_list.append(float(s["earned_points"] or 0.0))
        if s["ai_risk_level"] in {"Elevated", "High"}:
            ai_flagged += 1
        if sc >= 90.0:
            dist["a"] += 1
        elif sc >= 80.0:
            dist["b"] += 1
        elif sc >= 70.0:
            dist["c"] += 1
        else:
            dist["df"] += 1

        per = (s["class_period"] or "").strip()
        if per:
            period_buckets.setdefault(per, []).append(sc)

        try:
            cs_list = json.loads(s["criteria_scores_json"] or "[]")
            if isinstance(cs_list, list):
                for cs in cs_list:
                    if not isinstance(cs, dict) or not cs.get("name"):
                        continue
                    cname = str(cs["name"])
                    max_p = float(cs.get("max_points") or 100.0)
                    c_sc = float(cs.get("score") or 0.0)
                    pct = (c_sc / max_p) * 100.0 if max_p > 0 else 0.0
                    crit_pcts.setdefault(cname, []).append(pct)
        except Exception:
            pass

    period_breakdown = [
        {
            "period": p,
            "count": len(vals),
            "avg_score": round(sum(vals) / len(vals), 1),
        }
        for p, vals in sorted(period_buckets.items())
    ]

    weakest_criterion = ""
    weakest_pct: Optional[float] = None
    if crit_pcts:
        avg_crits = [
            (cname, sum(vals) / len(vals)) for cname, vals in crit_pcts.items() if vals
        ]
        if avg_crits:
            weak_name, weak_val = min(avg_crits, key=lambda x: x[1])
            weakest_criterion = weak_name
            weakest_pct = round(weak_val, 1)

    keys = row.keys()
    return {
        "id": row["id"],
        "name": row["name"],
        "rubric_id": row["rubric_id"],
        "rubric_name": rubric_row["name"] if rubric_row else row["rubric_id"],
        "rubric_type": rubric_row["rubric_type"] if rubric_row else "",
        "rubric_scoring_mode": rubric_row["scoring_mode"] if rubric_row else "points",
        "rubric_total_points": float(rubric_row["total_points"]) if rubric_row else 100.0,
        "grade_level": row["grade_level"] or "Middle School",
        "class_period": row["class_period"] or "",
        "due_date": row["due_date"] or "",
        "prompt_text": row["prompt_text"] or "",
        "is_archived": bool(row["is_archived"]) if "is_archived" in keys else False,
        "submission_count": sub_count,
        "avg_score": round(sum(scores) / sub_count, 1) if sub_count else None,
        "avg_earned_points": round(sum(earned_list) / sub_count, 1) if sub_count else None,
        "min_score": round(min(scores), 1) if sub_count else None,
        "max_score": round(max(scores), 1) if sub_count else None,
        "ai_flagged_count": ai_flagged,
        "weakest_criterion": weakest_criterion,
        "weakest_criterion_pct": weakest_pct,
        "grade_distribution": dist,
        "period_breakdown": period_breakdown,
        "created_at": row["created_at"],
    }


def list_assignments(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM essay_assignments ORDER BY created_at DESC, id DESC"
    ).fetchall()
    return [_assignment_row_to_dict(conn, r) for r in rows]


def create_assignment(conn: sqlite3.Connection, payload: EssayAssignmentCreate) -> Dict[str, Any]:
    name = (payload.name or "").strip()
    if not name:
        raise ValueError("Assignment name is required.")
    rubric = conn.execute(
        "SELECT id FROM essay_rubrics WHERE id = ?",
        (payload.rubric_id,),
    ).fetchone()
    if not rubric:
        raise ValueError(f"Rubric '{payload.rubric_id}' not found.")

    now_iso = datetime.now(timezone.utc).isoformat()
    is_arch = 1 if payload.is_archived else 0
    cur = conn.execute(
        """
        INSERT INTO essay_assignments (
            name, rubric_id, grade_level, class_period, due_date, prompt_text, is_archived, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            name,
            payload.rubric_id,
            (payload.grade_level or "Middle School").strip(),
            (payload.class_period or "").strip(),
            (payload.due_date or "").strip(),
            (payload.prompt_text or "").strip(),
            is_arch,
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM essay_assignments WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _assignment_row_to_dict(conn, row)


def update_assignment(
    conn: sqlite3.Connection,
    assignment_id: int,
    payload: EssayAssignmentCreate,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not existing:
        raise ValueError(f"Assignment #{assignment_id} not found.")
    name = (payload.name or "").strip()
    if not name:
        raise ValueError("Assignment name is required.")
    rubric = conn.execute(
        "SELECT id FROM essay_rubrics WHERE id = ?",
        (payload.rubric_id,),
    ).fetchone()
    if not rubric:
        raise ValueError(f"Rubric '{payload.rubric_id}' not found.")

    is_arch = (
        (1 if payload.is_archived else 0)
        if payload.is_archived is not None
        else (int(existing["is_archived"]) if "is_archived" in existing.keys() else 0)
    )
    conn.execute(
        """
        UPDATE essay_assignments
        SET name = ?, rubric_id = ?, grade_level = ?, class_period = ?, due_date = ?, prompt_text = ?, is_archived = ?
        WHERE id = ?
        """,
        (
            name,
            payload.rubric_id,
            (payload.grade_level or "Middle School").strip(),
            (payload.class_period or "").strip(),
            (payload.due_date or "").strip(),
            (payload.prompt_text or "").strip(),
            is_arch,
            assignment_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    return _assignment_row_to_dict(conn, row)


def set_assignment_archived(
    conn: sqlite3.Connection,
    assignment_id: int,
    archived: bool,
) -> Dict[str, Any]:
    existing = conn.execute("SELECT * FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not existing:
        raise ValueError(f"Assignment #{assignment_id} not found.")
    conn.execute(
        "UPDATE essay_assignments SET is_archived = ? WHERE id = ?",
        (1 if archived else 0, assignment_id),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    return _assignment_row_to_dict(conn, row)


def delete_assignment(conn: sqlite3.Connection, assignment_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT id FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    if not row:
        raise ValueError(f"Assignment #{assignment_id} not found.")
    conn.execute("UPDATE essay_submissions SET assignment_id = NULL WHERE assignment_id = ?", (assignment_id,))
    conn.execute("DELETE FROM essay_assignments WHERE id = ?", (assignment_id,))
    conn.commit()
    return {"deleted": assignment_id}


def _extract_docx_paragraph_text(elem: ET.Element) -> str:
    parts: List[str] = []
    for sub in elem.iter():
        sub_tag = sub.tag.split("}", 1)[-1]
        if sub_tag == "t" and sub.text:
            parts.append(sub.text)
        elif sub_tag == "tab":
            parts.append(" ")
    return "".join(parts).strip()


def _extract_docx_structured_text(content: bytes) -> str:
    """Extract paragraphs and pipe-delimited table rows from a .docx rubric document."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError("Invalid .docx file: missing word/document.xml")
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise ValueError("Uploaded .docx document.xml exceeds size limit.")
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
    except (zipfile.BadZipFile, RuntimeError, zlib.error, ET.ParseError) as exc:
        raise ValueError("Uploaded .docx file is corrupted, encrypted, or contains invalid XML.") from exc

    body = None
    for elem in root:
        if elem.tag.split("}", 1)[-1] == "body":
            body = elem
            break
    if body is None:
        return extract_text_from_upload("rubric.docx", content)

    blocks: List[str] = []
    for child in body:
        tag = child.tag.split("}", 1)[-1]
        if tag == "p":
            line = _extract_docx_paragraph_text(child)
            if line:
                blocks.append(line)
        elif tag == "tbl":
            row_lines: List[str] = []
            for tr in child:
                if tr.tag.split("}", 1)[-1] != "tr":
                    continue
                cells: List[str] = []
                for tc in tr:
                    if tc.tag.split("}", 1)[-1] != "tc":
                        continue
                    cell_parts = [
                        _extract_docx_paragraph_text(p)
                        for p in tc
                        if p.tag.split("}", 1)[-1] == "p"
                    ]
                    cell_text = " ".join(part for part in cell_parts if part).strip()
                    cells.append(cell_text)
                if any(cells):
                    row_lines.append(" | ".join(cells))
            if row_lines:
                blocks.append("\n".join(row_lines))

    cleaned = "\n\n".join(blocks).strip()
    if not cleaned:
        return extract_text_from_upload("rubric.docx", content)
    return cleaned


def extract_rubric_from_upload(
    conn: sqlite3.Connection,
    filename: str,
    content: bytes,
) -> Dict[str, Any]:
    if not content:
        raise ValueError("Uploaded file is empty.")

    lower = (filename or "").lower().strip()
    is_docx = lower.endswith(".docx")
    is_text = lower.endswith(".txt") or lower.endswith(".md")

    mime_type = None
    if not is_docx and not is_text:
        for ext, mt in MIME_BY_EXT.items():
            if lower.endswith(ext):
                mime_type = mt
                break

    if not is_docx and not is_text and not mime_type:
        raise ValueError(
            "Unsupported rubric file. Upload a Word doc (.docx), PDF, image (PNG, JPG, WebP), or text file."
        )

    api_key = _require_gemini_key(conn)
    prompt = (
        "You are an expert curriculum parser. Extract the complete essay grading rubric from this document, image, or PDF.\n"
        "Preserve exact criterion names, descriptions, performance level labels (e.g. Not Yet, Emerging, Developing, Effective, Strong), exact point numbers, and cell descriptors.\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "name": rubric title (e.g. "Expository Rubric")\n'
        '- "rubric_type": one of "Expository", "Argumentative", "Narrative", "Literary Analysis", "Research", "Persuasive", "Journalism", or "Custom"\n'
        '- "scoring_mode": "points" if criteria have explicit point totals/scales (e.g. 30 pts, 15 pts), otherwise "percentage"\n'
        '- "grade_level": inferred grade level (e.g. "Middle School", "High School", "AP / Honors", "College")\n'
        '- "description": concise 1-sentence summary of what this rubric evaluates\n'
        '- "criteria": array of criterion objects:\n'
        '  {"name": "...", "max_points": <number>, "weight": <number>, "description": "...", "levels": [{"label": "...", "points": <number>, "description": "..."}]}\n'
    )

    if is_docx or is_text:
        doc_text = (
            _extract_docx_structured_text(content)
            if is_docx
            else extract_text_from_upload(filename or "rubric.txt", content)
        )
        parsed = call_gemini_json(
            api_key,
            f'{prompt}\nRubric Document Content:\n"""\n{doc_text[:25000]}\n"""',
            temperature=0.1,
        )
    else:
        parsed = call_gemini_multimodal_json(api_key, prompt, mime_type, content, temperature=0.1)

    name = str(parsed.get("name") or "").strip() or re.sub(r"\.[^.]+$", "", filename or "Imported Rubric")
    rubric_type = str(parsed.get("rubric_type") or "Custom").strip()
    if rubric_type not in RUBRIC_TYPES:
        rubric_type = "Custom"
    scoring_mode = "percentage" if str(parsed.get("scoring_mode") or "").lower() == "percentage" else "points"
    grade_level = str(parsed.get("grade_level") or "High School").strip()
    description = str(parsed.get("description") or "").strip()

    raw_criteria = parsed.get("criteria")
    if not isinstance(raw_criteria, list) or not raw_criteria:
        raise ValueError("Could not detect rubric criteria in the uploaded file.")

    cleaned_criteria, total_points = _normalize_criteria(raw_criteria, scoring_mode)
    return {
        "name": name,
        "rubric_type": rubric_type,
        "scoring_mode": scoring_mode,
        "total_points": total_points,
        "grade_level": grade_level,
        "description": description,
        "criteria": cleaned_criteria,
    }


def extract_text_from_upload(filename: str, content: bytes) -> str:
    lower = (filename or "").lower().strip()
    if lower.endswith(".txt") or lower.endswith(".md"):
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="ignore")
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Uploaded text file is empty.")
        return cleaned

    if lower.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ValueError("Invalid .docx file: missing word/document.xml")
                info = zf.getinfo("word/document.xml")
                if info.file_size > MAX_DOCX_XML_BYTES:
                    raise ValueError("Uploaded .docx document.xml exceeds size limit.")
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
        except (zipfile.BadZipFile, RuntimeError, zlib.error, ET.ParseError) as exc:
            raise ValueError("Uploaded .docx file is corrupted, encrypted, or contains invalid XML.") from exc

        paragraphs: List[str] = []
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1]
            if tag == "p":
                parts: List[str] = []
                for sub in elem.iter():
                    sub_tag = sub.tag.split("}", 1)[-1]
                    if sub_tag == "t" and sub.text:
                        parts.append(sub.text)
                    elif sub_tag == "tab":
                        parts.append(" ")
                line = "".join(parts).strip()
                if line:
                    paragraphs.append(line)
        cleaned = "\n\n".join(paragraphs).strip()
        if not cleaned:
            raise ValueError("No readable text found inside .docx file.")
        return cleaned

    raise ValueError("Unsupported file type. Upload .docx, .txt, .md, .pdf, or an image (.png, .jpg, .jpeg, .webp).")


def _normalize_period_match(label: str, value: str) -> str:
    low = label.lower().rstrip(".")
    val = re.sub(r"\s+", " ", (value or "").strip())
    if not val:
        return ""
    if low in {"per", "pd", "period"}:
        return f"Period {val}"
    if low in {"hr", "hour"}:
        return f"Hour {val}"
    if low == "block":
        return f"Block {val}"
    if low == "mod":
        return f"Mod {val}"
    if low == "section":
        return f"Section {val}"
    return f"{label.title()} {val}"


def _detect_essay_header_meta(text: str) -> Dict[str, str]:
    """Scan the top lines of an essay for Student Name and Class Period (labeled or MLA header)."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()][:8]
    if not lines:
        return {"detected_student": "", "detected_class_period": ""}

    header_block = "\n".join(lines[:6])
    detected_student = ""
    detected_period = ""

    # 1. Explicit Name / Student label
    for ln in lines[:5]:
        m_name = re.match(
            r"^(?:student(?:\s+name)?|name)\s*[:\-]\s*(.+)$",
            ln,
            flags=re.IGNORECASE,
        )
        if m_name:
            cand = m_name.group(1).strip()
            # Trim trailing inline Date / Period / Class fields on the same line
            cand = re.split(
                r"\s{2,}|\s+(?:period|per\.?|pd\.?|hour|hr\.?|block|class|date|grade)\s*[:#\-]?",
                cand,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip(" ,;-|")
            if 2 <= len(cand) <= 60:
                detected_student = cand
                break

    # 2. Class Period / Hour / Block / Section patterns (require separator + valid number 1-12 or block letter A-H)
    m_per = re.search(
        r"(?:^|[\s,;|(\-])(Period|Per\.?|Pd\.?|Hour|Hr\.?|Block|Mod|Section)(?:\s*[:#\-]\s*|\s+)(\d{1,2}(?:st|nd|rd|th)?|[A-H])\b",
        header_block,
        flags=re.IGNORECASE,
    )
    if m_per:
        detected_period = _normalize_period_match(m_per.group(1), m_per.group(2))
    else:
        m_cls = re.search(
            r"^(?:class(?:\s*period)?)\s*[:\-]\s*([^\n,|;]{1,40})",
            header_block,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        if m_cls:
            detected_period = m_cls.group(1).strip()
        else:
            m_compact = re.search(
                r"\b(?:ELA|English|Writing|Humanities|History|Social\s+Studies)\s*[-/]?\s*P(\d{1,2})\b",
                header_block,
                flags=re.IGNORECASE,
            )
            if m_compact:
                detected_period = f"Period {m_compact.group(1)}"

    # 3. Fallback MLA-style header: line 1 is student's name when followed by class/period/teacher/date
    if not detected_student and len(lines) >= 2:
        first = lines[0]
        words = first.split()
        has_header_context = bool(detected_period) or any(
            re.search(
                r"\b(?:mr\.?|mrs\.?|ms\.?|dr\.?|teacher|ela|english|history|period|block|hour|\d{4})\b",
                ln,
                flags=re.IGNORECASE,
            )
            for ln in lines[1:4]
        )
        if (
            has_header_context
            and 2 <= len(words) <= 4
            and len(first) <= 45
            and not re.search(r"[:.!?0-9]", first)
            and all(re.match(r"^[A-Z][a-zA-Z'’-]+$", w) for w in words)
        ):
            detected_student = first

    return {
        "detected_student": detected_student,
        "detected_class_period": detected_period,
    }


def extract_essay_from_upload(
    conn: Optional[sqlite3.Connection],
    filename: str,
    content: bytes,
) -> Dict[str, Any]:
    """Extract essay text from .txt/.md/.docx directly or transcribe .pdf/image scans via Gemini."""
    lower = (filename or "").lower().strip()
    if lower.endswith(".txt") or lower.endswith(".md") or lower.endswith(".docx"):
        text = extract_text_from_upload(filename, content)
        header_meta = _detect_essay_header_meta(text)
        return {
            "filename": filename or "essay.txt",
            "text": text,
            "detected_title": "",
            "detected_student": header_meta["detected_student"],
            "detected_class_period": header_meta["detected_class_period"],
            "source_type": "document",
        }

    mime_type = None
    for ext, mt in MIME_BY_EXT.items():
        if lower.endswith(ext):
            mime_type = mt
            break
    if not mime_type:
        raise ValueError(
            "Unsupported file type. Upload .docx, .txt, .md, .pdf, or an image (.png, .jpg, .jpeg, .webp)."
        )
    if not content:
        raise ValueError("Uploaded file is empty.")
    if conn is None:
        raise ValueError("Database connection required to OCR uploaded image or PDF essays.")

    api_key = _require_gemini_key(conn)
    prompt = (
        "You are an accurate document OCR & transcription assistant for a teacher grading student essays.\n"
        "1. Carefully inspect the TOP-LEFT, TOP-RIGHT, and TOP-CENTER header areas of the page (handwritten or typed), "
        "including MLA headers and lined-paper margins (Name, Student, Date, Period, Class, Block, Hour, Section).\n"
        "2. Transcribe the complete student essay verbatim.\n"
        "CRITICAL RULES:\n"
        "- Preserve paragraph breaks using blank lines (\\n\\n).\n"
        "- Transcribe spelling, punctuation, grammar, and capitalization FAITHFULLY as written by the student — do NOT silently fix or rewrite errors.\n"
        "- Exclude scanner artifacts, page numbers, or margin watermarks.\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "text": the full transcribed essay text\n'
        '- "detected_student": student full name if visible anywhere in the page header/top/bottom, otherwise ""\n'
        '- "detected_class_period": normalized class period / block / hour if visible (e.g. "Period 3", "Block B", "Hour 2", "ELA Period 4"), otherwise ""\n'
        '- "detected_title": essay title if clearly present at the top, otherwise ""\n'
    )
    parsed = call_gemini_multimodal_json(
        api_key,
        prompt,
        mime_type,
        content,
        temperature=0.05,
        timeout=90,
    )
    text = str(parsed.get("text") or "").strip()
    if not text:
        raise ValueError("Could not read essay text from the uploaded image or PDF.")

    fallback_meta = _detect_essay_header_meta(text)
    detected_student = str(parsed.get("detected_student") or "").strip() or fallback_meta["detected_student"]
    detected_period = (
        str(parsed.get("detected_class_period") or "").strip()
        or fallback_meta["detected_class_period"]
    )

    return {
        "filename": filename or "essay",
        "text": text,
        "detected_title": str(parsed.get("detected_title") or "").strip(),
        "detected_student": detected_student,
        "detected_class_period": detected_period,
        "source_type": "pdf" if lower.endswith(".pdf") else "image",
    }


_AI_PHRASE_MARKERS = [
    "delve",
    "tapestry",
    "testament to",
    "multifaceted",
    "pivotal role",
    "crucial role",
    "in conclusion, it is evident",
    "it is worth noting",
    "it is important to note",
    "furthermore,",
    "moreover,",
    "underscores the",
    "fosters a sense",
    "a myriad of",
    "intricate web",
    "ever-evolving",
    "landscape of",
    "navigating the",
    "serves as a reminder",
    "profound impact",
]

_EXPECTED_GRADE_CEILING = {
    "Middle School": 9.5,
    "High School": 12.5,
    "AP / Honors": 14.0,
    "College / University": 16.0,
    "College Admissions": 15.0,
}


def _count_syllables(word: str) -> int:
    clean = re.sub(r"[^a-z]", "", (word or "").lower())
    if not clean:
        return 0
    if len(clean) <= 3:
        return 1
    clean = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", clean)
    clean = re.sub(r"^y", "", clean)
    groups = re.findall(r"[aeiouy]{1,2}", clean)
    return max(1, len(groups))


def _risk_level_from_ai_score(score: float) -> str:
    if score >= 75:
        return "High"
    if score >= 50:
        return "Elevated"
    if score >= 25:
        return "Moderate"
    return "Low"


def compute_stylometrics(essay_text: str, grade_level: str = "Middle School") -> Dict[str, Any]:
    """Compute objective readability, sentence burstiness, vocabulary diversity, and LLM marker hits."""
    words = re.findall(r"[A-Za-z']+", essay_text or "")
    total_words = max(1, len(words))
    raw_sentences = [s.strip() for s in re.split(r"[.!?]+", essay_text or "") if re.search(r"[A-Za-z]", s)]
    sent_lengths = [len(re.findall(r"[A-Za-z']+", s)) for s in raw_sentences if re.findall(r"[A-Za-z']+", s)]

    num_sentences = max(1, len(sent_lengths))
    avg_len = round(sum(sent_lengths) / num_sentences, 1) if sent_lengths else 0.0
    if len(sent_lengths) >= 2:
        mean_l = sum(sent_lengths) / len(sent_lengths)
        variance = sum((x - mean_l) ** 2 for x in sent_lengths) / len(sent_lengths)
        std_len = round(math.sqrt(variance), 1)
    else:
        std_len = 0.0

    if len(sent_lengths) < 4:
        burstiness = "Too Short"
    elif std_len < 4.5:
        burstiness = "Low (Uniform)"
    elif std_len < 8.5:
        burstiness = "Moderate"
    else:
        burstiness = "Natural Variation"

    syllables = sum(_count_syllables(w) for w in words)
    fk_grade = 0.39 * (total_words / num_sentences) + 11.8 * (syllables / total_words) - 15.59
    fk_grade = round(max(1.0, min(18.0, fk_grade)), 1)

    unique_words = len({w.lower() for w in words})
    vocab_diversity = round(unique_words / total_words, 3)

    lower_text = (essay_text or "").lower()
    hits: List[str] = []
    for phrase in _AI_PHRASE_MARKERS:
        if " " in phrase or "," in phrase:
            if phrase in lower_text:
                hits.append(phrase.rstrip(","))
        else:
            if re.search(rf"\b{re.escape(phrase)}\b", lower_text):
                hits.append(phrase)

    ceiling = _EXPECTED_GRADE_CEILING.get(grade_level, 12.5)
    mismatch_note = ""
    if total_words >= 40 and fk_grade >= ceiling + 1.5:
        mismatch_note = (
            f"Reading level (Grade {fk_grade}) is noticeably above typical {grade_level} writing "
            f"(typical ceiling ~Grade {ceiling})."
        )

    return {
        "reading_grade_level": fk_grade,
        "avg_sentence_length": avg_len,
        "sentence_length_std": std_len,
        "burstiness_label": burstiness,
        "ai_phrase_hits": hits[:10],
        "ai_phrase_count": len(hits),
        "vocab_diversity": vocab_diversity,
        "grade_mismatch_note": mismatch_note,
    }


def _parse_dual_judge_row(row: sqlite3.Row) -> Optional[Dict[str, Any]]:
    keys = row.keys()
    if "dual_judge_json" not in keys or not row["dual_judge_json"]:
        return None
    try:
        parsed = json.loads(row["dual_judge_json"] or "{}")
        if isinstance(parsed, dict) and parsed.get("criteria_diffs") is not None:
            return parsed
    except Exception:
        pass
    return None


def _submission_summary_dict(row: sqlite3.Row) -> Dict[str, Any]:
    keys = row.keys()
    dual_judge = _parse_dual_judge_row(row)
    return {
        "id": row["id"],
        "title": row["title"],
        "student_name": row["student_name"] or "",
        "class_period": (row["class_period"] if "class_period" in keys else "") or "",
        "assignment_id": row["assignment_id"] if "assignment_id" in keys else None,
        "assignment_name": (row["assignment_name"] if "assignment_name" in keys else "") or "",
        "grade_level": row["grade_level"] or "Middle School",
        "rubric_id": row["rubric_id"],
        "rubric_name": row["rubric_name"],
        "word_count": row["word_count"],
        "earned_points": float(row["earned_points"] or 0.0),
        "max_points": float(row["max_points"] or 100.0),
        "scoring_mode": row["scoring_mode"] or "points",
        "overall_score": float(row["overall_score"]),
        "letter_grade": row["letter_grade"],
        "summary": row["summary"] or "",
        "ai_risk_level": (row["ai_risk_level"] if "ai_risk_level" in keys else "") or "",
        "ai_risk_score": float(row["ai_risk_score"]) if ("ai_risk_score" in keys and row["ai_risk_score"] is not None) else None,
        "teacher_notes": (row["teacher_notes"] if "teacher_notes" in keys else "") or "",
        "is_reviewed": bool(row["is_reviewed"]) if "is_reviewed" in keys else False,
        "canvas_student_id": (row["canvas_student_id"] if "canvas_student_id" in keys else "") or "",
        "parent_submission_id": row["parent_submission_id"] if "parent_submission_id" in keys else None,
        "model_used": (row["model_used"] if "model_used" in keys else None) or None,
        "dual_judge_flagged": bool(dual_judge and dual_judge.get("needs_review")),
        "created_at": row["created_at"],
    }


def _submission_detail_dict(row: sqlite3.Row) -> Dict[str, Any]:
    def _loads(raw: Any) -> List[Any]:
        try:
            parsed = json.loads(raw or "[]")
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []

    keys = row.keys()
    ai_check = None
    if "ai_check_json" in keys and row["ai_check_json"]:
        try:
            parsed_ai = json.loads(row["ai_check_json"] or "{}")
            if isinstance(parsed_ai, dict) and parsed_ai:
                ai_check = parsed_ai
        except Exception:
            ai_check = None

    base = _submission_summary_dict(row)
    base.update({
        "prompt_text": row["prompt_text"] or "",
        "essay_text": row["essay_text"] or "",
        "criteria_scores": _loads(row["criteria_scores_json"]),
        "strengths": _loads(row["strengths_json"]),
        "improvements": _loads(row["improvements_json"]),
        "line_edits": _loads(row["line_edits_json"]),
        "sample_rewrite": row["sample_rewrite"] or "",
        "ai_check": ai_check,
        "dual_judge": _parse_dual_judge_row(row),
        "model_used": row["model_used"],
    })
    return base


def _compute_totals(
    criteria_scores: List[Dict[str, Any]],
    scoring_mode: str,
) -> Tuple[float, float, float, str]:
    if scoring_mode == "points":
        earned = round(sum(float(c.get("score") or 0.0) for c in criteria_scores), 2)
        max_pts = round(sum(float(c.get("max_points") or 0.0) for c in criteria_scores), 2)
        if max_pts <= 0:
            max_pts = 100.0
        pct = round(max(0.0, min(100.0, (earned / max_pts) * 100.0)), 1)
        return earned, max_pts, pct, _letter_from_score(pct)

    total_w = sum(float(c.get("weight") or 0.0) for c in criteria_scores)
    if total_w > 0:
        pct = round(
            sum(float(c.get("score") or 0.0) * float(c.get("weight") or 0.0) for c in criteria_scores) / total_w,
            1,
        )
    else:
        pct = round(
            sum(float(c.get("score") or 0.0) for c in criteria_scores) / max(1, len(criteria_scores)),
            1,
        )
    pct = max(0.0, min(100.0, pct))
    return pct, 100.0, pct, _letter_from_score(pct)


def grade_essay(conn: sqlite3.Connection, payload: EssayGradeRequest) -> Dict[str, Any]:
    essay_text = (payload.essay_text or "").strip()
    if len(essay_text) < 30:
        raise ValueError("Please enter at least 30 characters of essay text to grade.")

    assignment_id = payload.assignment_id
    target_rubric_id = payload.rubric_id
    assignment_name = (payload.assignment_name or "").strip()
    class_period = (payload.class_period or "").strip()
    grade_level = (payload.grade_level or "Middle School").strip()
    prompt_text = (payload.prompt_text or "").strip()

    if assignment_id is not None:
        assign_row = conn.execute(
            "SELECT * FROM essay_assignments WHERE id = ?",
            (assignment_id,),
        ).fetchone()
        if not assign_row:
            raise ValueError(f"Assignment #{assignment_id} not found.")
        target_rubric_id = assign_row["rubric_id"]
        assignment_name = assign_row["name"]
        if not class_period:
            class_period = (assign_row["class_period"] or "").strip()
        grade_level = assign_row["grade_level"] or "Middle School"
        prompt_text = assign_row["prompt_text"] or ""

    rubric_row = conn.execute(
        "SELECT * FROM essay_rubrics WHERE id = ?",
        (target_rubric_id,),
    ).fetchone()
    if not rubric_row:
        raise ValueError(f"Rubric '{target_rubric_id}' not found.")
    rubric = _rubric_row_to_dict(rubric_row)

    word_count = len(re.findall(r"\b\S+\b", essay_text))
    title = (payload.title or "").strip() or "Untitled Essay"
    student_name = (payload.student_name or "").strip()
    scoring_mode = rubric["scoring_mode"]
    stylometrics = compute_stylometrics(essay_text, grade_level)

    scale_instruction = (
        f"This is a POINT-BASED rubric totaling {rubric['total_points']} points. "
        "For each criterion, award a numeric score between 0 and that criterion's max_points. "
        "You MAY award in-between scores (e.g. 27 out of 30) when the essay sits between two rubric levels. "
        "Also set level_label to the closest matching level name from the rubric."
        if scoring_mode == "points"
        else "This is a PERCENTAGE-WEIGHTED rubric. Score each criterion on a 0–100 scale."
    )

    prompt = (
        f"You are an experienced {grade_level} writing instructor grading an essay carefully and constructively.\n"
        f"{scale_instruction}\n"
        "If a criterion checks visual layout elements that cannot be verified from plain text (such as font type, font size, or line spacing), grade all text-verifiable aspects (such as word count, title, parenthetical citations, paragraphing) and briefly note in that criterion's feedback that visual formatting should be verified manually.\n\n"
        f"Rubric: {rubric['name']} ({rubric['rubric_type']} · {rubric['grade_level']})\n"
        f"Rubric Description: {rubric['description']}\n"
        f"Full Rubric Matrix:\n{json.dumps(rubric['criteria'])}\n\n"
        f"Local Stylometric Signals (for authorship awareness): {json.dumps(stylometrics)}\n\n"
        + (f"Assignment Prompt: {prompt_text}\n\n" if prompt_text else "")
        + f"Essay Title: {title}\n"
        + f"Exact Word Count: {word_count}\n"
        + f"Essay Text:\n\"\"\"\n{essay_text[:20000]}\n\"\"\"\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "summary": concise 2-3 sentence holistic evaluation summarizing what works and the #1 lever to raise the grade\n'
        '- "criteria_scores": array matching every rubric criterion in order: {"name": "<criterion name>", "score": <number>, "level_label": "<closest level label>", "feedback": "1-2 concise sentences referencing specifics from the essay"}\n'
        '- "strengths": array of 3-4 specific strengths quoting or referencing moments from the essay\n'
        '- "improvements": array of 3-4 actionable revision priorities\n'
        '- "line_edits": array of 3-5 concrete sentence improvements: {"original": "exact weak sentence/phrase from the essay", "suggestion": "revised stronger version", "reason": "brief why (clarity, evidence, verb strength, transitions)"}\n'
        '- "sample_rewrite": 1 polished model paragraph demonstrating how the weakest paragraph or thesis could be elevated while keeping the student\'s voice\n'
        '- "ai_check": object evaluating likelihood of AI generation fairly against the target grade level (never accuse without textual indicators): '
        '{"score": <0-100 integer estimated AI likelihood>, "risk_level": "Low" | "Moderate" | "Elevated" | "High", '
        '"summary": "1-2 sentence objective authorship note", '
        '"signals": ["2-4 specific observations about style, burstiness, tone consistency, or grade-level fit"], '
        '"flagged_excerpts": ["0-3 short exact quotes from the essay that sound most AI-generated, or empty array if Low risk"], '
        '"verification_questions": ["2-3 quick verbal questions the teacher can ask the student to confirm authorship"]}\n'
    )

    if payload.force_local:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    else:
        api_key = _require_gemini_key(conn)
        parsed = call_gemini_json(api_key, prompt, temperature=0.2)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    raw_cs = parsed.get("criteria_scores")
    cs_by_name: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_cs, list):
        for item in raw_cs:
            if isinstance(item, dict) and item.get("name"):
                cs_by_name[str(item["name"]).strip().lower()] = item

    criteria_scores: List[Dict[str, Any]] = []
    for idx, crit in enumerate(rubric["criteria"]):
        cname = str(crit["name"])
        weight = float(crit.get("weight") or 0.0)
        max_pts = float(crit.get("max_points") or (100.0 if scoring_mode == "percentage" else 20.0))
        levels = crit.get("levels") or []

        matched = cs_by_name.get(cname.lower())
        if matched is None and isinstance(raw_cs, list) and idx < len(raw_cs) and isinstance(raw_cs[idx], dict):
            matched = raw_cs[idx]

        raw_sc = matched.get("score") if matched else None
        try:
            sc = float(raw_sc)
        except (TypeError, ValueError):
            sc = round(max_pts * 0.75, 1)

        # Guard if model returned 0-100 on a smaller point scale
        if scoring_mode == "points" and sc > max_pts and max_pts < 100:
            sc = round((sc / 100.0) * max_pts, 1)
        sc = round(max(0.0, min(max_pts, sc)), 1)

        lvl_label = str((matched or {}).get("level_label") or "").strip()
        if not lvl_label and levels:
            lvl_label = _closest_level_label(sc, levels)

        fb = str((matched or {}).get("feedback") or "").strip()
        criteria_scores.append({
            "name": cname,
            "weight": round(weight, 1),
            "max_points": round(max_pts, 2),
            "score": sc,
            "level_label": lvl_label,
            "feedback": fb,
        })

    earned_points, max_points, overall_score, letter_grade = _compute_totals(
        criteria_scores,
        scoring_mode,
    )

    summary = str(parsed.get("summary") or "").strip()
    strengths = _str_list(parsed.get("strengths"), 5)
    improvements = _str_list(parsed.get("improvements"), 5)

    line_edits: List[Dict[str, str]] = []
    raw_edits = parsed.get("line_edits")
    if isinstance(raw_edits, list):
        for item in raw_edits[:6]:
            if not isinstance(item, dict):
                continue
            orig = str(item.get("original") or "").strip()
            sugg = str(item.get("suggestion") or "").strip()
            if orig and sugg:
                line_edits.append({
                    "original": orig,
                    "suggestion": sugg,
                    "reason": str(item.get("reason") or "").strip(),
                })

    sample_rewrite = str(parsed.get("sample_rewrite") or "").strip()

    raw_ai = parsed.get("ai_check") if isinstance(parsed.get("ai_check"), dict) else {}
    try:
        ai_score = round(max(0.0, min(100.0, float(raw_ai.get("score") or 0.0))), 1)
    except (TypeError, ValueError):
        ai_score = 0.0
    raw_risk = str(raw_ai.get("risk_level") or "").strip().title()
    ai_risk_level = (
        raw_risk
        if raw_risk in {"Low", "Moderate", "Elevated", "High"}
        else _risk_level_from_ai_score(ai_score)
    )
    ai_check_payload = {
        "risk_level": ai_risk_level,
        "score": ai_score,
        "summary": str(raw_ai.get("summary") or "").strip(),
        "signals": _str_list(raw_ai.get("signals"), 5),
        "flagged_excerpts": _str_list(raw_ai.get("flagged_excerpts"), 4),
        "verification_questions": _str_list(raw_ai.get("verification_questions"), 4),
        "stylometrics": stylometrics,
    }

    now_iso = datetime.now(timezone.utc).isoformat()
    canvas_student_id = (payload.canvas_student_id or "").strip()
    parent_submission_id = payload.parent_submission_id

    cur = conn.execute(
        """
        INSERT INTO essay_submissions (
            title, student_name, class_period, assignment_id, assignment_name, grade_level, rubric_id, rubric_name, prompt_text,
            essay_text, word_count, earned_points, max_points, scoring_mode,
            overall_score, letter_grade, summary,
            criteria_scores_json, strengths_json, improvements_json, line_edits_json,
            sample_rewrite, ai_risk_level, ai_risk_score, ai_check_json,
            teacher_notes, is_reviewed, canvas_student_id, parent_submission_id,
            model_used, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            title,
            student_name,
            class_period,
            assignment_id,
            assignment_name,
            grade_level,
            rubric["id"],
            rubric["name"],
            prompt_text,
            essay_text,
            word_count,
            earned_points,
            max_points,
            scoring_mode,
            overall_score,
            letter_grade,
            summary,
            json.dumps(criteria_scores),
            json.dumps(strengths),
            json.dumps(improvements),
            json.dumps(line_edits),
            sample_rewrite,
            ai_risk_level,
            ai_score,
            json.dumps(ai_check_payload),
            "",
            0,
            canvas_student_id,
            parent_submission_id,
            actual_model,
            now_iso,
        ),
    )
    conn.commit()
    new_id = cur.lastrowid
    row = conn.execute("SELECT * FROM essay_submissions WHERE id = ?", (new_id,)).fetchone()
    return _submission_detail_dict(row)


def override_submission_scores(
    conn: sqlite3.Connection,
    submission_id: int,
    payload: EssayScoreOverrideRequest,
) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Essay submission #{submission_id} not found.")

    scoring_mode = row["scoring_mode"] or "points"
    rubric_row = conn.execute(
        "SELECT criteria_json FROM essay_rubrics WHERE id = ?",
        (row["rubric_id"],),
    ).fetchone()
    rubric_levels_map: Dict[str, List[Dict[str, Any]]] = {}
    if rubric_row:
        try:
            for c in json.loads(rubric_row["criteria_json"] or "[]"):
                rubric_levels_map[str(c.get("name") or "").lower()] = c.get("levels") or []
        except Exception:
            pass

    updated_scores: List[Dict[str, Any]] = []
    for cs in payload.criteria_scores:
        max_pts = float(cs.max_points or (100.0 if scoring_mode == "percentage" else 20.0))
        clamped = round(max(0.0, min(max_pts, float(cs.score))), 1)
        levels = rubric_levels_map.get(cs.name.lower(), [])
        lvl_label = _closest_level_label(clamped, levels) if levels else cs.level_label
        updated_scores.append({
            "name": cs.name,
            "weight": round(float(cs.weight), 1),
            "max_points": round(max_pts, 2),
            "score": clamped,
            "level_label": lvl_label,
            "feedback": cs.feedback,
        })

    earned_points, max_points, overall_score, letter_grade = _compute_totals(
        updated_scores,
        scoring_mode,
    )

    conn.execute(
        """
        UPDATE essay_submissions
        SET earned_points = ?, max_points = ?, overall_score = ?, letter_grade = ?,
            criteria_scores_json = ?
        WHERE id = ?
        """,
        (
            earned_points,
            max_points,
            overall_score,
            letter_grade,
            json.dumps(updated_scores),
            submission_id,
        ),
    )
    conn.commit()
    refreshed = conn.execute(
        "SELECT * FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    return _submission_detail_dict(refreshed)


def update_submission_meta(
    conn: sqlite3.Connection,
    submission_id: int,
    payload: EssaySubmissionMetaUpdate,
) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Essay submission #{submission_id} not found.")

    title = row["title"] if payload.title is None else (payload.title.strip() or row["title"])
    student_name = (
        row["student_name"] if payload.student_name is None else payload.student_name.strip()
    )
    existing_period = row["class_period"] if "class_period" in row.keys() else ""
    class_period = (
        existing_period if payload.class_period is None else payload.class_period.strip()
    )
    existing_notes = row["teacher_notes"] if "teacher_notes" in row.keys() else ""
    teacher_notes = (
        existing_notes if payload.teacher_notes is None else payload.teacher_notes.strip()
    )
    existing_reviewed = int(row["is_reviewed"]) if "is_reviewed" in row.keys() else 0
    is_reviewed = (
        existing_reviewed if payload.is_reviewed is None else (1 if payload.is_reviewed else 0)
    )

    conn.execute(
        """
        UPDATE essay_submissions
        SET title = ?, student_name = ?, class_period = ?, teacher_notes = ?, is_reviewed = ?
        WHERE id = ?
        """,
        (title, student_name, class_period, teacher_notes, is_reviewed, submission_id),
    )
    conn.commit()
    refreshed = conn.execute(
        "SELECT * FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    return _submission_detail_dict(refreshed)


_SUBMISSION_SUMMARY_COLS = (
    "id, title, student_name, class_period, assignment_id, assignment_name, "
    "grade_level, rubric_id, rubric_name, word_count, earned_points, max_points, "
    "scoring_mode, overall_score, letter_grade, summary, ai_risk_level, "
    "ai_risk_score, teacher_notes, is_reviewed, canvas_student_id, "
    "parent_submission_id, model_used, dual_judge_json, created_at"
)

_SUBMISSION_INSIGHT_COLS = (
    "id, title, student_name, class_period, assignment_id, assignment_name, "
    "rubric_name, earned_points, max_points, scoring_mode, overall_score, "
    "letter_grade, criteria_scores_json, improvements_json, line_edits_json, "
    "ai_risk_level, dual_judge_json, created_at"
)


def list_submissions(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        f"SELECT {_SUBMISSION_SUMMARY_COLS} FROM essay_submissions ORDER BY created_at DESC, id DESC"
    ).fetchall()
    return [_submission_summary_dict(r) for r in rows]


def get_submission(conn: sqlite3.Connection, submission_id: int) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Essay submission #{submission_id} not found.")
    return _submission_detail_dict(row)


def delete_submission(conn: sqlite3.Connection, submission_id: int) -> Dict[str, Any]:
    row = conn.execute(
        "SELECT id FROM essay_submissions WHERE id = ?",
        (submission_id,),
    ).fetchone()
    if not row:
        raise ValueError(f"Essay submission #{submission_id} not found.")
    conn.execute("DELETE FROM essay_submissions WHERE id = ?", (submission_id,))
    conn.commit()
    return {"deleted": submission_id}


def _normalize_judge_scores(
    raw_parsed: Dict[str, Any],
    rubric: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], float]:
    scoring_mode = rubric.get("scoring_mode") or "points"
    raw_cs = raw_parsed.get("criteria_scores")
    cs_by_name: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_cs, list):
        for item in raw_cs:
            if isinstance(item, dict) and item.get("name"):
                cs_by_name[str(item["name"]).strip().lower()] = item

    scores_out: List[Dict[str, Any]] = []
    for idx, crit in enumerate(rubric.get("criteria") or []):
        cname = str(crit["name"])
        weight = float(crit.get("weight") or 0.0)
        max_pts = float(crit.get("max_points") or (100.0 if scoring_mode == "percentage" else 20.0))
        levels = crit.get("levels") or []

        matched = cs_by_name.get(cname.lower())
        if matched is None and isinstance(raw_cs, list) and idx < len(raw_cs) and isinstance(raw_cs[idx], dict):
            matched = raw_cs[idx]

        raw_sc = matched.get("score") if matched else None
        try:
            sc = float(raw_sc)
        except (TypeError, ValueError):
            sc = round(max_pts * 0.75, 1)

        if scoring_mode == "points" and sc > max_pts and max_pts < 100:
            sc = round((sc / 100.0) * max_pts, 1)
        sc = round(max(0.0, min(max_pts, sc)), 1)

        lvl_label = str((matched or {}).get("level_label") or "").strip()
        if not lvl_label and levels:
            lvl_label = _closest_level_label(sc, levels)

        scores_out.append(
            {
                "name": cname,
                "weight": round(weight, 1),
                "max_points": round(max_pts, 2),
                "score": sc,
                "level_label": lvl_label,
                "feedback": str((matched or {}).get("feedback") or "").strip(),
            }
        )

    _, _, overall_pct, _ = _compute_totals(scores_out, scoring_mode)
    return scores_out, overall_pct


def run_dual_judge_calibration(conn: sqlite3.Connection, submission_id: int) -> Dict[str, Any]:
    """Compare loaded Local LLM vs Gemini Cloud rubric scoring and flag >10% criterion divergence."""
    row = conn.execute("SELECT * FROM essay_submissions WHERE id = ?", (submission_id,)).fetchone()
    if not row:
        raise ValueError(f"Essay submission #{submission_id} not found.")

    rubric_row = conn.execute(
        "SELECT * FROM essay_rubrics WHERE id = ?",
        (row["rubric_id"],),
    ).fetchone()
    if not rubric_row:
        raise ValueError(f"Rubric '{row['rubric_id']}' not found.")
    rubric = _rubric_row_to_dict(rubric_row)
    scoring_mode = rubric["scoring_mode"]
    grade_level = row["grade_level"] or "Middle School"
    essay_text = row["essay_text"] or ""
    prompt_text = row["prompt_text"] or ""

    scale_instruction = (
        f"This is a POINT-BASED rubric totaling {rubric['total_points']} points. "
        "Score each criterion between 0 and that criterion's max_points."
        if scoring_mode == "points"
        else "This is a PERCENTAGE-WEIGHTED rubric. Score each criterion on a 0-100 scale."
    )
    prompt = (
        f"You are an experienced {grade_level} writing instructor calibrating a rubric grade.\n"
        f"{scale_instruction}\n\n"
        f"Rubric: {rubric['name']} ({rubric['rubric_type']})\n"
        f"Rubric Matrix:\n{json.dumps(rubric['criteria'])}\n\n"
        + (f"Assignment Prompt: {prompt_text}\n\n" if prompt_text else "")
        + f"Essay Title: {row['title']}\n"
        + f"Essay Text:\n\"\"\"\n{essay_text[:20000]}\n\"\"\"\n\n"
        "Return a valid JSON object with this exact key:\n"
        '- "criteria_scores": array matching every rubric criterion in order: '
        '{"name": "<criterion name>", "score": <number>, "feedback": "1 concise calibration note"}'
    )

    try:
        existing_cs = json.loads(row["criteria_scores_json"] or "[]")
        if not isinstance(existing_cs, list):
            existing_cs = []
    except Exception:
        existing_cs = []

    existing_model = str(row["model_used"] or "").strip()
    local_scores: List[Dict[str, Any]]
    cloud_scores: List[Dict[str, Any]]
    local_model: str
    cloud_model: str

    if existing_cs and existing_model.startswith("local:"):
        local_scores, local_overall_pct = _normalize_judge_scores({"criteria_scores": existing_cs}, rubric)
        local_model = existing_model
        cloud_parsed, cloud_model = call_gemini_cloud_only_json(conn, prompt, temperature=0.15, timeout=50)
        cloud_scores, cloud_overall_pct = _normalize_judge_scores(cloud_parsed, rubric)
    elif existing_cs and existing_model and existing_model != "gemini-test":
        cloud_scores, cloud_overall_pct = _normalize_judge_scores({"criteria_scores": existing_cs}, rubric)
        cloud_model = existing_model
        local_parsed, local_model = call_local_loaded_json(conn, prompt, temperature=0.15, timeout=90)
        local_scores, local_overall_pct = _normalize_judge_scores(local_parsed, rubric)
    else:
        local_parsed, local_model = call_local_loaded_json(conn, prompt, temperature=0.15, timeout=90)
        local_scores, local_overall_pct = _normalize_judge_scores(local_parsed, rubric)
        cloud_parsed, cloud_model = call_gemini_cloud_only_json(conn, prompt, temperature=0.15, timeout=50)
        cloud_scores, cloud_overall_pct = _normalize_judge_scores(cloud_parsed, rubric)

    local_map = {str(c["name"]).lower(): c for c in local_scores}
    cloud_map = {str(c["name"]).lower(): c for c in cloud_scores}

    criteria_diffs: List[Dict[str, Any]] = []
    for crit in rubric.get("criteria") or []:
        cname = str(crit["name"])
        key = cname.lower()
        lc = local_map.get(key) or {"score": 0.0, "max_points": crit.get("max_points", 100.0), "feedback": ""}
        cc = cloud_map.get(key) or {"score": 0.0, "max_points": crit.get("max_points", 100.0), "feedback": ""}
        max_pts = float(crit.get("max_points") or lc.get("max_points") or 100.0)
        l_sc = float(lc.get("score") or 0.0)
        c_sc = float(cc.get("score") or 0.0)
        l_pct = (l_sc / max_pts) * 100.0 if max_pts > 0 else 0.0
        c_pct = (c_sc / max_pts) * 100.0 if max_pts > 0 else 0.0
        diff_pct = round(abs(l_pct - c_pct), 1)
        criteria_diffs.append(
            {
                "name": cname,
                "max_points": round(max_pts, 2),
                "local_score": round(l_sc, 1),
                "cloud_score": round(c_sc, 1),
                "diff_pct": diff_pct,
                "flagged": diff_pct > 10.0,
                "local_feedback": str(lc.get("feedback") or "").strip(),
                "cloud_feedback": str(cc.get("feedback") or "").strip(),
            }
        )

    overall_diff_pct = round(abs(local_overall_pct - cloud_overall_pct), 1)
    flagged_count = sum(1 for c in criteria_diffs if c["flagged"])
    needs_review = flagged_count > 0 or overall_diff_pct > 10.0
    now_iso = datetime.now(timezone.utc).isoformat()

    report = {
        "local_model": local_model,
        "cloud_model": cloud_model,
        "local_overall_pct": local_overall_pct,
        "cloud_overall_pct": cloud_overall_pct,
        "overall_diff_pct": overall_diff_pct,
        "needs_review": needs_review,
        "flagged_count": flagged_count,
        "criteria_diffs": criteria_diffs,
        "generated_at": now_iso,
    }
    conn.execute(
        "UPDATE essay_submissions SET dual_judge_json = ? WHERE id = ?",
        (json.dumps(report), submission_id),
    )
    conn.commit()
    refreshed = conn.execute("SELECT * FROM essay_submissions WHERE id = ?", (submission_id,)).fetchone()
    return _submission_detail_dict(refreshed)


_ERROR_CATEGORY_META: List[Tuple[str, str, str, Tuple[str, ...]]] = [
    (
        "Spelling & Mechanics",
        "#38bdf8",
        "Review commonly confused words, capitalization, and punctuation conventions with quick editing warm-ups.",
        ("spell", "typo", "capitaliz", "punctuation", "comma", "apostrophe", "quotation", "period", "semicolon", "hyphen", "format", "citation format"),
    ),
    (
        "Grammar & Usage",
        "#f59e0b",
        "Conduct mini-lessons on verb tense consistency, subject-verb agreement, pronoun clarity, and eliminating fragments/run-ons.",
        ("grammar", "tense", "verb", "agreement", "pronoun", "fragment", "run-on", "comma splice", "usage", "plural", "possessive"),
    ),
    (
        "Sentence Fluency",
        "#06b6d4",
        "Practice sentence combining and varied sentence openings so paragraphs flow naturally rather than sounding choppy or repetitive.",
        ("fluency", "syntax", "sentence structure", "choppy", "awkward", "flow", "pacing", "wordy", "concise", "rambling", "phrasing", "varied"),
    ),
    (
        "Transitions & Organization",
        "#a855f7",
        "Model clear topic sentences and logical transition phrases linking each body paragraph back to the thesis.",
        ("transition", "cohesion", "organization", "paragraph", "thesis", "topic sentence", "conclusion", "intro", "structure", "order"),
    ),
    (
        "Evidence & Citations",
        "#10b981",
        "Coach students to anchor claims with concrete examples, parenthetical citations, and analytical commentary explaining why the evidence matters.",
        ("evidence", "citation", "quote", "support", "analysis", "depth", "detail", "source", "claim", "specific"),
    ),
    (
        "Word Choice & Clarity",
        "#f43f5e",
        "Replace vague generalizations with precise nouns and strong action verbs to sharpen meaning and tone.",
        ("word choice", "vocab", "clarity", "vague", "precise", "diction", "tone", "repetit", "passive", "stronger verb", "word"),
    ),
]


def _categorize_line_edit(reason: str, original: str = "", suggestion: str = "") -> str:
    hay = f"{reason} {original} {suggestion}".lower()
    for cat, _color, _sugg, keywords in _ERROR_CATEGORY_META:
        if any(kw in hay for kw in keywords):
            return cat
    return "Word Choice & Clarity"


def _query_scoped_submissions(
    conn: sqlite3.Connection,
    scope: str,
    assignment_id: Optional[int],
    class_period: Optional[str],
    student_name: Optional[str],
) -> Tuple[List[sqlite3.Row], str, List[str], List[str]]:
    periods = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT TRIM(class_period) FROM essay_submissions "
            "WHERE TRIM(COALESCE(class_period, '')) != '' ORDER BY 1"
        ).fetchall()
    ]
    students = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT TRIM(student_name) FROM essay_submissions "
            "WHERE TRIM(COALESCE(student_name, '')) != '' ORDER BY 1"
        ).fetchall()
    ]

    clean_scope = scope if scope in {"assignment", "class", "student"} else "assignment"
    clean_period = (class_period or "").strip()
    clean_student = (student_name or "").strip()

    if clean_scope == "student":
        if not clean_student:
            return [], "No Student Selected", periods, students
        rows = conn.execute(
            f"SELECT {_SUBMISSION_INSIGHT_COLS} FROM essay_submissions "
            "WHERE LOWER(TRIM(COALESCE(student_name, ''))) = LOWER(?) "
            "ORDER BY created_at ASC, id ASC",
            (clean_student,),
        ).fetchall()
        return rows, clean_student, periods, students

    if clean_scope == "class":
        if clean_period:
            rows = conn.execute(
                f"SELECT {_SUBMISSION_INSIGHT_COLS} FROM essay_submissions "
                "WHERE LOWER(TRIM(COALESCE(class_period, ''))) = LOWER(?) "
                "ORDER BY created_at ASC, id ASC",
                (clean_period,),
            ).fetchall()
            label = clean_period
        else:
            rows = conn.execute(
                f"SELECT {_SUBMISSION_INSIGHT_COLS} FROM essay_submissions "
                "ORDER BY created_at ASC, id ASC"
            ).fetchall()
            label = "All Classes & Periods"
        return rows, label, periods, students

    # scope == "assignment"
    if assignment_id is None:
        return [], "Select an Assignment", periods, students

    a_row = conn.execute("SELECT name FROM essay_assignments WHERE id = ?", (assignment_id,)).fetchone()
    assign_label = a_row["name"] if a_row else f"Assignment #{assignment_id}"
    if clean_period:
        rows = conn.execute(
            f"SELECT {_SUBMISSION_INSIGHT_COLS} FROM essay_submissions "
            "WHERE assignment_id = ? AND LOWER(TRIM(COALESCE(class_period, ''))) = LOWER(?) "
            "ORDER BY created_at ASC, id ASC",
            (assignment_id, clean_period),
        ).fetchall()
        assign_label = f"{assign_label} · {clean_period}"
    else:
        rows = conn.execute(
            f"SELECT {_SUBMISSION_INSIGHT_COLS} FROM essay_submissions "
            "WHERE assignment_id = ? ORDER BY created_at ASC, id ASC",
            (assignment_id,),
        ).fetchall()
    return rows, assign_label, periods, students


def get_essay_insights(
    conn: sqlite3.Connection,
    scope: str = "assignment",
    assignment_id: Optional[int] = None,
    class_period: Optional[str] = None,
    student_name: Optional[str] = None,
) -> Dict[str, Any]:
    rows, scope_label, available_periods, available_students = _query_scoped_submissions(
        conn, scope, assignment_id, class_period, student_name
    )

    n = len(rows)
    if n == 0:
        return {
            "scope": scope if scope in {"assignment", "class", "student"} else "assignment",
            "scope_label": scope_label,
            "rubric_name": "",
            "scoring_mode": "points",
            "max_points": 100.0,
            "submission_count": 0,
            "avg_score": None,
            "avg_earned_points": None,
            "bottom25_avg": None,
            "top25_avg": None,
            "ai_flagged_count": 0,
            "distribution": [
                {"label": f"{b*10}-{b*10+10}%", "min_pct": b * 10.0, "max_pct": (b + 1) * 10.0, "count": 0, "zone": "middle"}
                for b in range(10)
            ],
            "rubric_breakdown": [],
            "error_breakdown": [],
            "timeline": [],
            "dual_judge_rollup": None,
            "available_periods": available_periods,
            "available_students": available_students,
        }

    scores = sorted(float(r["overall_score"]) for r in rows)
    k = max(1, math.ceil(n * 0.25))
    bottom25_slice = scores[:k]
    top25_slice = scores[-k:]
    bottom25_avg = round(sum(bottom25_slice) / len(bottom25_slice), 1)
    top25_avg = round(sum(top25_slice) / len(top25_slice), 1)
    bottom_cutoff = bottom25_slice[-1]
    top_cutoff = top25_slice[0]

    avg_score = round(sum(scores) / n, 1)
    earned_vals = [float(r["earned_points"] or 0.0) for r in rows]
    avg_earned = round(sum(earned_vals) / n, 1)
    max_pts = float(rows[0]["max_points"] or 100.0)
    scoring_mode = rows[0]["scoring_mode"] or "points"
    rubric_names = {r["rubric_name"] for r in rows if r["rubric_name"]}
    rubric_name = next(iter(rubric_names)) if len(rubric_names) == 1 else f"{len(rubric_names)} Rubrics"
    ai_flagged_count = sum(
        1 for r in rows if ("ai_risk_level" in r.keys() and r["ai_risk_level"] in {"Elevated", "High"})
    )

    # 10-bucket score distribution (0-10% .. 90-100%)
    bucket_counts = [0] * 10
    for sc in scores:
        idx = min(9, max(0, int(sc // 10)))
        bucket_counts[idx] += 1
    distribution: List[Dict[str, Any]] = []
    for b in range(10):
        low = b * 10.0
        high = (b + 1) * 10.0
        mid = low + 5.0
        zone = "middle"
        if n >= 2:
            if mid <= bottom_cutoff:
                zone = "bottom25"
            elif mid >= top_cutoff:
                zone = "top25"
        distribution.append({
            "label": f"{int(low)}-{int(high)}%",
            "min_pct": low,
            "max_pct": high,
            "count": bucket_counts[b],
            "zone": zone,
        })

    # Rubric breakdown aggregation
    crit_acc: Dict[str, Dict[str, Any]] = {}
    err_acc: Dict[str, List[Dict[str, str]]] = {}
    dj_records: List[Dict[str, Any]] = []

    timeline: List[Dict[str, Any]] = []
    for r in rows:
        dj_parsed = _parse_dual_judge_row(r)
        if dj_parsed:
            dj_records.append(dj_parsed)
        timeline.append({
            "id": r["id"],
            "date": r["created_at"],
            "title": r["title"],
            "assignment_name": (r["assignment_name"] if "assignment_name" in r.keys() else "") or "",
            "overall_score": float(r["overall_score"]),
            "letter_grade": r["letter_grade"],
        })

        try:
            cs_list = json.loads(r["criteria_scores_json"] or "[]")
        except Exception:
            cs_list = []
        if isinstance(cs_list, list):
            for cs in cs_list:
                if not isinstance(cs, dict) or not cs.get("name"):
                    continue
                cname = str(cs["name"])
                c_score = float(cs.get("score") or 0.0)
                c_max = float(cs.get("max_points") or 100.0)
                c_fb = str(cs.get("feedback") or "").strip()
                bucket = crit_acc.setdefault(
                    cname,
                    {"scores": [], "max_points": [], "feedbacks": []},
                )
                bucket["scores"].append(c_score)
                bucket["max_points"].append(c_max)
                if c_fb and len(bucket["feedbacks"]) < 3:
                    bucket["feedbacks"].append(c_fb)

        try:
            edits = json.loads(r["line_edits_json"] or "[]")
        except Exception:
            edits = []
        student_label = (r["student_name"] or "").strip() or r["title"]
        if isinstance(edits, list):
            for ed in edits:
                if not isinstance(ed, dict):
                    continue
                orig = str(ed.get("original") or "").strip()
                sugg = str(ed.get("suggestion") or "").strip()
                reason = str(ed.get("reason") or "").strip()
                if not orig or not sugg:
                    continue
                cat = _categorize_line_edit(reason, orig, sugg)
                err_acc.setdefault(cat, []).append({
                    "original": orig,
                    "suggestion": sugg,
                    "reason": reason,
                    "student_name": student_label,
                })

    rubric_breakdown: List[Dict[str, Any]] = []
    for cname, data in crit_acc.items():
        cnt = len(data["scores"])
        avg_c = round(sum(data["scores"]) / cnt, 1)
        avg_m = round(sum(data["max_points"]) / cnt, 1)
        avg_p = round((avg_c / avg_m) * 100.0, 1) if avg_m > 0 else 0.0
        rubric_breakdown.append({
            "name": cname,
            "avg_score": avg_c,
            "max_points": avg_m,
            "avg_pct": avg_p,
            "submission_count": cnt,
            "top_feedback": data["feedbacks"][0] if data["feedbacks"] else "",
        })
    rubric_breakdown.sort(key=lambda x: x["avg_pct"])

    total_edits = sum(len(v) for v in err_acc.values())
    meta_lookup = {cat: (col, sugg) for cat, col, sugg, _ in _ERROR_CATEGORY_META}
    error_breakdown: List[Dict[str, Any]] = []
    for cat, items in err_acc.items():
        col, default_sugg = meta_lookup.get(cat, ("#6366f1", "Review common revision patterns with the class."))
        error_breakdown.append({
            "category": cat,
            "count": len(items),
            "pct": round((len(items) / max(1, total_edits)) * 100.0, 1),
            "color": col,
            "suggestion": default_sugg,
            "examples": items[:3],
        })
    error_breakdown.sort(key=lambda x: x["count"], reverse=True)

    dual_judge_rollup: Optional[Dict[str, Any]] = None
    if dj_records:
        dj_count = len(dj_records)
        dj_flagged = sum(1 for d in dj_records if d.get("needs_review"))
        local_vals = [float(d.get("local_overall_pct") or 0.0) for d in dj_records]
        cloud_vals = [float(d.get("cloud_overall_pct") or 0.0) for d in dj_records]
        signed_vals = [l - c for l, c in zip(local_vals, cloud_vals)]
        abs_vals = [float(d.get("overall_diff_pct") or abs(l - c)) for d, l, c in zip(dj_records, local_vals, cloud_vals)]
        local_models = sorted({str(d.get("local_model") or "").strip() for d in dj_records if str(d.get("local_model") or "").strip()})
        cloud_models = sorted({str(d.get("cloud_model") or "").strip() for d in dj_records if str(d.get("cloud_model") or "").strip()})

        crit_dj_acc: Dict[str, Dict[str, Any]] = {}
        for d in dj_records:
            for cd in d.get("criteria_diffs") or []:
                if not isinstance(cd, dict) or not cd.get("name"):
                    continue
                cname = str(cd["name"])
                max_pts = float(cd.get("max_points") or 100.0)
                l_pct = (float(cd.get("local_score") or 0.0) / max_pts) * 100.0 if max_pts > 0 else 0.0
                c_pct = (float(cd.get("cloud_score") or 0.0) / max_pts) * 100.0 if max_pts > 0 else 0.0
                abs_d = float(cd.get("diff_pct") if cd.get("diff_pct") is not None else abs(l_pct - c_pct))
                entry = crit_dj_acc.setdefault(
                    cname,
                    {"local": [], "cloud": [], "signed": [], "abs": [], "flagged": 0},
                )
                entry["local"].append(l_pct)
                entry["cloud"].append(c_pct)
                entry["signed"].append(l_pct - c_pct)
                entry["abs"].append(abs_d)
                if cd.get("flagged"):
                    entry["flagged"] += 1

        criteria_bias: List[Dict[str, Any]] = []
        for cname, stats in crit_dj_acc.items():
            cnt = len(stats["local"])
            criteria_bias.append({
                "name": cname,
                "calibrated_count": cnt,
                "avg_local_pct": round(sum(stats["local"]) / cnt, 1),
                "avg_cloud_pct": round(sum(stats["cloud"]) / cnt, 1),
                "avg_signed_bias_pct": round(sum(stats["signed"]) / cnt, 1),
                "avg_abs_diff_pct": round(sum(stats["abs"]) / cnt, 1),
                "flagged_count": int(stats["flagged"]),
            })
        criteria_bias.sort(key=lambda item: item["avg_abs_diff_pct"], reverse=True)

        dual_judge_rollup = {
            "calibrated_count": dj_count,
            "total_submissions": n,
            "flagged_count": dj_flagged,
            "agreement_rate_pct": round(((dj_count - dj_flagged) / dj_count) * 100.0, 1),
            "avg_local_pct": round(sum(local_vals) / dj_count, 1),
            "avg_cloud_pct": round(sum(cloud_vals) / dj_count, 1),
            "avg_signed_bias_pct": round(sum(signed_vals) / dj_count, 1),
            "avg_abs_diff_pct": round(sum(abs_vals) / dj_count, 1),
            "local_models": local_models,
            "cloud_models": cloud_models,
            "criteria_bias": criteria_bias,
        }

    return {
        "scope": scope if scope in {"assignment", "class", "student"} else "assignment",
        "scope_label": scope_label,
        "rubric_name": rubric_name,
        "scoring_mode": scoring_mode,
        "max_points": max_pts,
        "submission_count": n,
        "avg_score": avg_score,
        "avg_earned_points": avg_earned,
        "bottom25_avg": bottom25_avg,
        "top25_avg": top25_avg,
        "ai_flagged_count": ai_flagged_count,
        "distribution": distribution,
        "rubric_breakdown": rubric_breakdown,
        "error_breakdown": error_breakdown,
        "timeline": timeline,
        "dual_judge_rollup": dual_judge_rollup,
        "available_periods": available_periods,
        "available_students": available_students,
    }


def generate_lesson_plan(
    conn: sqlite3.Connection,
    payload: EssayLessonPlanRequest,
) -> Dict[str, Any]:
    insights = get_essay_insights(
        conn,
        scope=payload.scope,
        assignment_id=payload.assignment_id,
        class_period=payload.class_period,
        student_name=payload.student_name,
    )
    if insights["submission_count"] == 0:
        raise ValueError("No graded essays found in this scope to generate recommendations.")

    rows, _, _, _ = _query_scoped_submissions(
        conn,
        payload.scope,
        payload.assignment_id,
        payload.class_period,
        payload.student_name,
    )
    fingerprint_raw = "|".join(f"{r['id']}:{r['overall_score']}" for r in rows)
    fp_hash = hashlib.sha256(
        f"{payload.scope}:{payload.assignment_id}:{payload.class_period}:{payload.student_name}:{fingerprint_raw}".encode("utf-8")
    ).hexdigest()[:24]
    cache_key = f"essay_lesson_plan:{fp_hash}"

    if not payload.force:
        cached_row = conn.execute(
            "SELECT payload_json, model_used, created_at FROM ai_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if cached_row:
            try:
                cached_data = json.loads(cached_row["payload_json"])
                return {
                    "scope_label": insights["scope_label"],
                    "focus_on": cached_data.get("focus_on") or [],
                    "spend_less_time_on": cached_data.get("spend_less_time_on") or [],
                    "model_used": cached_row["model_used"] or DEFAULT_GEMINI_MODEL,
                    "cached": True,
                    "generated_at": cached_row["created_at"],
                }
            except Exception:
                pass

    api_key = _require_gemini_key(conn)
    recurring_improvements: List[str] = []
    for r in rows[:25]:
        try:
            imps = json.loads(r["improvements_json"] or "[]")
            if isinstance(imps, list):
                recurring_improvements.extend(str(x) for x in imps[:2])
        except Exception:
            pass

    prompt = (
        f"You are an experienced instructional coach advising a teacher on lesson-plan adjustments based on {insights['submission_count']} graded essays.\n"
        f"Scope: {insights['scope_label']} ({insights['rubric_name']})\n"
        f"Class Average: {insights['avg_score']}% (Bottom 25%: {insights['bottom25_avg']}%, Top 25%: {insights['top25_avg']}%)\n\n"
        f"Rubric Breakdown (sorted weakest to strongest):\n{json.dumps(insights['rubric_breakdown'])}\n\n"
        f"Error Categories & Real Student Examples:\n{json.dumps(insights['error_breakdown'])}\n\n"
        f"Sample Recurring Revision Notes:\n{json.dumps(recurring_improvements[:20])}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "focus_on": array of 2-3 highest-priority instructional areas (lowest-scoring criteria + top error categories). Each item:\n'
        '  {"topic": "<Criterion or Error Skill>", "summary": "2 concise sentences giving an actionable mini-lesson or classroom activity", "bullets": ["2-3 specific recurring patterns or concrete student examples from the data"]}\n'
        '- "spend_less_time_on": array of 1-2 strengths/mastered rubric areas where students already perform strongly. Each item:\n'
        '  {"topic": "<Mastered Criterion>", "summary": "1-2 sentences explaining why instruction can shift away from this area", "bullets": ["1-2 supporting class performance observations"]}\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.25)

    def _clean_items(raw: Any, limit: int) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if not isinstance(raw, list):
            return out
        for it in raw[:limit]:
            if not isinstance(it, dict):
                continue
            topic = str(it.get("topic") or "").strip()
            summary = str(it.get("summary") or "").strip()
            if topic and summary:
                out.append({
                    "topic": topic,
                    "summary": summary,
                    "bullets": _str_list(it.get("bullets"), 4),
                })
        return out

    focus_on = _clean_items(parsed.get("focus_on"), 3)
    spend_less = _clean_items(parsed.get("spend_less_time_on"), 2)
    now_iso = datetime.now(timezone.utc).isoformat()

    payload_obj = {"focus_on": focus_on, "spend_less_time_on": spend_less}
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(payload_obj), DEFAULT_GEMINI_MODEL, now_iso),
    )
    conn.commit()

    return {
        "scope_label": insights["scope_label"],
        "focus_on": focus_on,
        "spend_less_time_on": spend_less,
        "model_used": DEFAULT_GEMINI_MODEL,
        "cached": False,
        "generated_at": now_iso,
    }
