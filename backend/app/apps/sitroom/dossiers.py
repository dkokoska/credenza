from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.llm import (
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)

VALID_CASE_STATUSES = {"active", "monitoring", "closed"}


def _row_to_case_summary(row: sqlite3.Row) -> Dict[str, Any]:
    ai_raw = str(row["ai_brief_json"] or "").strip()
    return {
        "id": int(row["id"]),
        "title": str(row["title"] or ""),
        "theater": str(row["theater"] or "global"),
        "status": str(row["status"] or "active"),
        "summary": str(row["summary"] or ""),
        "notes": str(row["notes"] or ""),
        "item_count": int(row["item_count"] or 0),
        "has_ai_brief": bool(ai_raw),
        "ai_model": str(row["ai_model"] or ""),
        "ai_generated_at": str(row["ai_generated_at"] or ""),
        "latest_item_at": str(row["latest_item_at"] or ""),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def _row_to_case_item(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        meta = json.loads(row["metadata_json"] or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    return {
        "id": int(row["id"]),
        "case_id": int(row["case_id"]),
        "item_type": str(row["item_type"] or "article"),
        "title": str(row["title"] or ""),
        "subtitle": str(row["subtitle"] or ""),
        "url": str(row["url"] or ""),
        "source": str(row["source"] or ""),
        "theater": str(row["theater"] or "global"),
        "severity": str(row["severity"] or "moderate"),
        "occurred_at": str(row["occurred_at"] or ""),
        "metadata": meta,
        "analyst_note": str(row["analyst_note"] or ""),
        "created_at": str(row["created_at"] or ""),
    }


def list_cases(conn: sqlite3.Connection, status: Optional[str] = None) -> List[Dict[str, Any]]:
    params: List[Any] = []
    where = ""
    if status and status.lower() in VALID_CASE_STATUSES:
        where = "WHERE c.status = ?"
        params.append(status.lower())
    rows = conn.execute(
        f"""
        SELECT c.*,
               COUNT(ci.id) AS item_count,
               COALESCE(MAX(ci.created_at), '') AS latest_item_at
        FROM sitroom_cases c
        LEFT JOIN sitroom_case_items ci ON ci.case_id = c.id
        {where}
        GROUP BY c.id
        ORDER BY c.updated_at DESC, c.id DESC
        """,
        params,
    ).fetchall()
    return [_row_to_case_summary(r) for r in rows]


def create_case(
    conn: sqlite3.Connection,
    *,
    title: str,
    theater: str = "global",
    summary: str = "",
    notes: str = "",
) -> Dict[str, Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        raise ValueError("Case title is required")
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO sitroom_cases (title, theater, status, summary, notes, created_at, updated_at)
        VALUES (?, ?, 'active', ?, ?, ?, ?)
        """,
        (clean_title[:160], (theater or "global").strip() or "global", (summary or "").strip(), (notes or "").strip(), now, now),
    )
    conn.commit()
    detail = get_case_detail(conn, int(cur.lastrowid))
    assert detail is not None
    return detail["case"]


def get_case_detail(conn: sqlite3.Connection, case_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        """
        SELECT c.*,
               COUNT(ci.id) AS item_count,
               COALESCE(MAX(ci.created_at), '') AS latest_item_at
        FROM sitroom_cases c
        LEFT JOIN sitroom_case_items ci ON ci.case_id = c.id
        WHERE c.id = ?
        GROUP BY c.id
        """,
        (int(case_id),),
    ).fetchone()
    if row is None:
        return None
    item_rows = conn.execute(
        """
        SELECT * FROM sitroom_case_items
        WHERE case_id = ?
        ORDER BY COALESCE(NULLIF(occurred_at, ''), created_at) DESC, id DESC
        """,
        (int(case_id),),
    ).fetchall()
    ai_brief: Optional[Dict[str, Any]] = None
    ai_raw = str(row["ai_brief_json"] or "").strip()
    if ai_raw:
        try:
            parsed = json.loads(ai_raw)
            if isinstance(parsed, dict):
                parsed["model_used"] = str(row["ai_model"] or parsed.get("model_used") or "")
                parsed["generated_at"] = str(row["ai_generated_at"] or parsed.get("generated_at") or "")
                parsed["cached"] = True
                ai_brief = parsed
        except Exception:
            ai_brief = None
    return {
        "case": _row_to_case_summary(row),
        "items": [_row_to_case_item(r) for r in item_rows],
        "ai_brief": ai_brief,
    }


def update_case(conn: sqlite3.Connection, case_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = conn.execute("SELECT id FROM sitroom_cases WHERE id = ?", (int(case_id),)).fetchone()
    if existing is None:
        return None
    sets: List[str] = []
    params: List[Any] = []
    if updates.get("title") is not None:
        clean_title = str(updates["title"]).strip()
        if not clean_title:
            raise ValueError("Case title cannot be empty")
        sets.append("title = ?")
        params.append(clean_title[:160])
    if updates.get("theater") is not None:
        sets.append("theater = ?")
        params.append(str(updates["theater"]).strip() or "global")
    if updates.get("status") is not None:
        st = str(updates["status"]).strip().lower()
        if st not in VALID_CASE_STATUSES:
            raise ValueError(f"Invalid status '{st}'")
        sets.append("status = ?")
        params.append(st)
    if updates.get("summary") is not None:
        sets.append("summary = ?")
        params.append(str(updates["summary"]).strip())
    if updates.get("notes") is not None:
        sets.append("notes = ?")
        params.append(str(updates["notes"]))
    if sets:
        now = datetime.now(timezone.utc).isoformat()
        sets.append("updated_at = ?")
        params.append(now)
        params.append(int(case_id))
        conn.execute(f"UPDATE sitroom_cases SET {', '.join(sets)} WHERE id = ?", params)
        conn.commit()
    detail = get_case_detail(conn, case_id)
    return detail["case"] if detail else None


def delete_case(conn: sqlite3.Connection, case_id: int) -> bool:
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("DELETE FROM sitroom_case_items WHERE case_id = ?", (int(case_id),))
    cur = conn.execute("DELETE FROM sitroom_cases WHERE id = ?", (int(case_id),))
    conn.commit()
    return cur.rowcount > 0


def add_case_item(conn: sqlite3.Connection, case_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    parent = conn.execute("SELECT id FROM sitroom_cases WHERE id = ?", (int(case_id),)).fetchone()
    if parent is None:
        raise ValueError(f"Case #{case_id} not found")
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Item title is required")
    item_type = str(payload.get("item_type") or "article").strip().lower() or "article"
    url = str(payload.get("url") or "").strip()

    if url:
        dup = conn.execute(
            "SELECT * FROM sitroom_case_items WHERE case_id = ? AND item_type = ? AND url = ? LIMIT 1",
            (int(case_id), item_type, url),
        ).fetchone()
    else:
        dup = conn.execute(
            "SELECT * FROM sitroom_case_items WHERE case_id = ? AND item_type = ? AND LOWER(title) = LOWER(?) LIMIT 1",
            (int(case_id), item_type, title),
        ).fetchone()
    if dup is not None:
        return _row_to_case_item(dup)

    now = datetime.now(timezone.utc).isoformat()
    meta_json = json.dumps(payload.get("metadata") or {})
    cur = conn.execute(
        """
        INSERT INTO sitroom_case_items (
            case_id, item_type, title, subtitle, url, source, theater,
            severity, occurred_at, metadata_json, analyst_note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(case_id),
            item_type,
            title[:280],
            str(payload.get("subtitle") or "").strip()[:500],
            url,
            str(payload.get("source") or "").strip()[:120],
            str(payload.get("theater") or "global").strip()[:60],
            str(payload.get("severity") or "moderate").strip().lower()[:32],
            str(payload.get("occurred_at") or "").strip()[:64],
            meta_json,
            str(payload.get("analyst_note") or "").strip(),
            now,
        ),
    )
    conn.execute("UPDATE sitroom_cases SET updated_at = ? WHERE id = ?", (now, int(case_id)))
    conn.commit()
    row = conn.execute("SELECT * FROM sitroom_case_items WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _row_to_case_item(row)


def update_case_item(
    conn: sqlite3.Connection,
    case_id: int,
    item_id: int,
    analyst_note: str,
) -> Optional[Dict[str, Any]]:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        "UPDATE sitroom_case_items SET analyst_note = ? WHERE id = ? AND case_id = ?",
        (str(analyst_note or "").strip(), int(item_id), int(case_id)),
    )
    if cur.rowcount == 0:
        return None
    conn.execute("UPDATE sitroom_cases SET updated_at = ? WHERE id = ?", (now, int(case_id)))
    conn.commit()
    row = conn.execute("SELECT * FROM sitroom_case_items WHERE id = ?", (int(item_id),)).fetchone()
    return _row_to_case_item(row) if row else None


def delete_case_item(conn: sqlite3.Connection, case_id: int, item_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM sitroom_case_items WHERE id = ? AND case_id = ?",
        (int(item_id), int(case_id)),
    )
    if cur.rowcount > 0:
        conn.execute(
            "UPDATE sitroom_cases SET updated_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), int(case_id)),
        )
    conn.commit()
    return cur.rowcount > 0


def _deterministic_case_brief(case_obj: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    sources = sorted({it["source"] for it in items if it.get("source")})
    types_count: Dict[str, int] = {}
    for it in items:
        t = it.get("item_type") or "evidence"
        types_count[t] = types_count.get(t, 0) + 1
    type_summary = ", ".join(f"{v} {k}" for k, v in sorted(types_count.items())) or "no pinned items"
    high_items = [it for it in items if it.get("severity") in ("critical", "high")]
    findings = [
        f"[{it['severity'].upper()} · {it['source'] or it['item_type']}] {it['title']}"
        for it in (high_items or items)[:5]
    ]
    timeline = [
        f"{(it['occurred_at'] or it['created_at'])[:10]} — {it['title']} ({it['source'] or it['item_type']})"
        for it in items[:8]
    ]
    gaps: List[str] = []
    if len(sources) < 2 and items:
        gaps.append(f"Limited source diversity ({len(sources)} source); pin corroborating reports from independent outlets.")
    if not any(it.get("item_type") in ("map_event", "acled", "site") for it in items):
        gaps.append("No geolocated map event or physical telemetry pinned yet.")
    if not any(it.get("item_type") == "polymarket" for it in items):
        gaps.append("No prediction-market odds pinned for probability benchmarking.")
    return {
        "executive_assessment": (
            f"Case '{case_obj['title']}' ({case_obj['theater']}) tracks {len(items)} pinned evidence item(s) "
            f"({type_summary}) across {len(sources)} distinct source(s). "
            + (f"{len(high_items)} item(s) are flagged High or Critical." if high_items else "No items are currently flagged High or Critical.")
        ),
        "key_findings": findings or ["Pin articles, map events, alerts, or notes to generate findings."],
        "corroboration_gaps": gaps or ["Evidence spans multiple source types."],
        "timeline": timeline,
        "market_implications": ["Re-run synthesis with a configured LLM for tailored energy, shipping, and defense exposure analysis."],
        "next_questions": [
            f"Are independent feeds corroborating the top claim in '{case_obj['title']}'?",
            "Which critical chokepoints or holdings share exposure to this theater?",
        ],
    }


def synthesize_case_dossier(
    conn: sqlite3.Connection,
    case_id: int,
    *,
    force: bool = False,
) -> Optional[Dict[str, Any]]:
    detail = get_case_detail(conn, case_id)
    if detail is None:
        return None
    if not force and detail.get("ai_brief") is not None:
        return detail["ai_brief"]

    case_obj = detail["case"]
    items = detail["items"]
    now = datetime.now(timezone.utc).isoformat()
    evidence_lines = [
        f"- [{(it.get('occurred_at') or it.get('created_at'))[:16]} | {it['item_type'].upper()} | "
        f"{it['severity'].upper()} | {it['source'] or 'n/a'}] {it['title']}"
        + (f" — {it['subtitle']}" if it.get("subtitle") else "")
        + (f" [Analyst note: {it['analyst_note']}]" if it.get("analyst_note") else "")
        for it in items[:25]
    ]
    prompt = (
        "You are a senior intelligence analyst synthesizing an investigation dossier STRICTLY from the pinned evidence below.\n"
        "Do not invent facts not supported by the pinned items. Flag missing corroboration clearly.\n\n"
        f"Case Title: {case_obj['title']}\n"
        f"Theater: {case_obj['theater']}\n"
        f"Status: {case_obj['status']}\n"
        + (f"Analyst Case Notes: {case_obj['notes']}\n" if case_obj.get("notes") else "")
        + "\nPinned Evidence:\n"
        + ("\n".join(evidence_lines) if evidence_lines else "- No items pinned yet.")
        + "\n\nReturn strict JSON with keys:\n"
        '- "executive_assessment": 2-3 concise sentences summarizing what the pinned evidence establishes\n'
        '- "key_findings": array of 3-5 concrete evidence-backed bullets\n'
        '- "corroboration_gaps": array of 1-4 uncertainties or missing evidence types\n'
        '- "timeline": array of chronological strings "YYYY-MM-DD — event"\n'
        '- "market_implications": array of 1-3 energy/shipping/semiconductor/macro implications\n'
        '- "next_questions": array of 2-3 crisp follow-up intelligence questions\n'
    )

    parsed: Optional[Dict[str, Any]] = None
    model_used = "deterministic-fallback"
    if items:
        try:
            local_res, local_model = call_local_loaded_json(conn, prompt, timeout=60)
            if isinstance(local_res, dict) and local_res.get("executive_assessment"):
                parsed = local_res
                model_used = local_model or get_last_llm_model_used() or "local-llm"
        except Exception:
            parsed = None
        if parsed is None:
            try:
                api_key = require_gemini_key(conn)
                if api_key:
                    gem_res = call_gemini_json(api_key, prompt, timeout=45)
                    if isinstance(gem_res, dict) and gem_res.get("executive_assessment"):
                        parsed = gem_res
                        model_used = get_last_llm_model_used() or "gemini"
            except Exception:
                parsed = None

    if parsed is None:
        brief_payload = _deterministic_case_brief(case_obj, items)
    else:
        brief_payload = {
            "executive_assessment": str(parsed.get("executive_assessment") or "").strip(),
            "key_findings": _str_list(parsed.get("key_findings"), 6),
            "corroboration_gaps": _str_list(parsed.get("corroboration_gaps"), 5),
            "timeline": _str_list(parsed.get("timeline"), 10),
            "market_implications": _str_list(parsed.get("market_implications"), 4),
            "next_questions": _str_list(parsed.get("next_questions"), 4),
        }

    conn.execute(
        """
        UPDATE sitroom_cases
        SET ai_brief_json = ?, ai_model = ?, ai_generated_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (json.dumps(brief_payload), model_used, now, now, int(case_id)),
    )
    conn.commit()
    return {
        **brief_payload,
        "model_used": model_used,
        "generated_at": now,
        "cached": False,
    }
