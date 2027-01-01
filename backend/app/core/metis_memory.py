"""Metis Auto-Memory v2: Tiered Semantic/FTS5 Recall & Hybrid Consolidation."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set

import requests

from .alpha_lock import ALPHA_LOCKED_MEMORY_CATEGORIES
from .metis_db import (
    _row_to_memory,
    create_memory,
    get_desk_pad,
    get_metis_config,
    list_due_decision_memories,
    list_memories,
)

# Categories requiring user 1-click approval during automatic sleep consolidation
HIGH_STAKES_CATEGORIES: Set[str] = {
    "investing_rule",
    "retirement",
    "decision",
    "analysis_rule",
    "watch_focus",
}

_STOPWORDS: Set[str] = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "what", "when", "where", "who", "why",
    "how", "can", "will", "just", "about", "into", "your", "you", "our", "metis",
    "please", "tell", "show", "give", "let", "like", "know", "want", "need",
}

_ATLAS_PROXY_URL = "http://127.0.0.1:3000/proxy/credenza/v1/chat/completions"


def _tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-z0-9]{3,}", (text or "").lower())
    return [w for w in words if w not in _STOPWORDS]


def _extract_context_tags(active_context: Optional[Dict[str, Any]]) -> Set[str]:
    tags: Set[str] = set()
    if not isinstance(active_context, dict):
        return tags
    for k in ("active_app", "app", "active_tab", "symbol", "game_id"):
        v = str(active_context.get(k) or "").strip().lower()
        if v:
            tags.add(v)
            if k == "symbol":
                tags.add(f"ticker:{v}")
            elif k in ("active_app", "app"):
                tags.add(f"app:{v}")
    return tags


def _bump_recall_stats(conn: sqlite3.Connection, memory_ids: List[int]) -> None:
    if not memory_ids:
        return
    now = datetime.now(timezone.utc).isoformat()
    placeholders = ",".join("?" for _ in memory_ids)
    try:
        conn.execute(
            f"""
            UPDATE metis_memories
            SET recall_count = COALESCE(recall_count, 0) + 1,
                last_recalled_at = ?
            WHERE id IN ({placeholders})
            """,
            [now, *memory_ids],
        )
        conn.commit()
    except Exception:
        pass


def retrieve_relevant_memories(
    conn: sqlite3.Connection,
    *,
    query_text: str = "",
    active_context: Optional[Dict[str, Any]] = None,
    alpha_unlocked: bool = True,
    pinned_limit: int = 10,
    dynamic_limit: int = 8,
    bump_stats: bool = True,
) -> Dict[str, Any]:
    """Tiered recall: Pinned Core Rules + FTS5/Entity-ranked Unpinned + Due Decisions."""
    all_active = list_memories(conn, status="active", limit=200)
    if not alpha_unlocked:
        all_active = [m for m in all_active if m.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]

    pinned = [m for m in all_active if m.get("pinned")][:pinned_limit]
    pinned_ids = {int(m["id"]) for m in pinned}
    candidates = [m for m in all_active if int(m["id"]) not in pinned_ids]

    q_tokens = set(_tokenize(query_text))
    ctx_tags = _extract_context_tags(active_context)

    # Optional FTS5 boost scores (best-effort; degrades cleanly if empty or syntax error)
    fts_bonus: Dict[int, float] = {}
    if q_tokens:
        fts_query = " OR ".join(sorted(q_tokens)[:10])
        try:
            rows = conn.execute(
                "SELECT rowid, bm25(metis_memories_fts) AS rank FROM metis_memories_fts WHERE metis_memories_fts MATCH ? LIMIT 25",
                (fts_query,),
            ).fetchall()
            for r in rows:
                # SQLite bm25 returns lower/more-negative for stronger matches
                fts_bonus[int(r["rowid"])] = max(0.5, 4.0 - min(4.0, abs(float(r["rank"] or 0))))
        except Exception:
            pass

    # Optional CPU semantic vector boost (hybrid FTS5 + BGE-small cosine recall)
    sem_bonus: Dict[int, float] = {}
    if query_text.strip():
        try:
            from .metis_semantic import semantic_search_memories

            for sm in semantic_search_memories(
                conn, query_text, alpha_unlocked=alpha_unlocked, limit=12, min_score=0.35
            ):
                sem_bonus[int(sm["id"])] = float(sm.get("semantic_score") or 0.0) * 5.0
        except Exception:
            pass

    scored: List[tuple[float, Dict[str, Any]]] = []
    for m in candidates:
        mid = int(m["id"])
        score = float(m.get("importance") or 3) * 0.45
        score += fts_bonus.get(mid, 0.0) * 1.4
        score += sem_bonus.get(mid, 0.0)

        haystack_tokens = set(_tokenize(f"{m.get('title', '')} {m.get('content', '')} {m.get('category', '')}"))
        overlap = len(q_tokens & haystack_tokens)
        if overlap:
            score += overlap * 1.8

        raw_tags = {t.strip().lower() for t in str(m.get("entity_tags") or "").split(",") if t.strip()}
        if raw_tags and ctx_tags:
            score += len(raw_tags & ctx_tags) * 3.2
        if str(m.get("category") or "").lower() in ctx_tags:
            score += 2.0

        # Light recency bump for recently updated notes
        if m.get("updated_at"):
            try:
                age_days = (
                    datetime.now(timezone.utc)
                    - datetime.fromisoformat(str(m["updated_at"]).replace("Z", "+00:00"))
                ).days
                if age_days <= 7:
                    score += 0.8
                elif age_days <= 30:
                    score += 0.3
            except Exception:
                pass

        if q_tokens or ctx_tags:
            if score >= 1.8 or overlap > 0 or mid in fts_bonus:
                scored.append((score, m))
        else:
            scored.append((score, m))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    recalled = [m for _s, m in scored[:dynamic_limit]]

    # 1-hop associative Zettelkasten recall: surface up to 2 strongly linked neighbors
    if query_text.strip() and recalled:
        try:
            has_links = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metis_memory_links' LIMIT 1"
            ).fetchone()
            if has_links is not None:
                seen_ids = {int(m["id"]) for m in pinned} | {int(m["id"]) for m in recalled}
                anchor_ids = [int(m["id"]) for m in recalled[:5]]
                placeholders = ",".join("?" for _ in anchor_ids)
                link_rows = conn.execute(
                    f"""
                    SELECT src_id, dst_id, score, relation
                    FROM metis_memory_links
                    WHERE score >= 0.62 AND (src_id IN ({placeholders}) OR dst_id IN ({placeholders}))
                    ORDER BY CASE WHEN relation != 'semantic' THEN 0 ELSE 1 END, score DESC
                    LIMIT 12
                    """,
                    anchor_ids + anchor_ids,
                ).fetchall()
                added_hops = 0
                for lr in link_rows:
                    if added_hops >= 2:
                        break
                    s_id, d_id = int(lr["src_id"]), int(lr["dst_id"])
                    if s_id in anchor_ids and d_id not in seen_ids:
                        nbr_id, via_id = d_id, s_id
                    elif d_id in anchor_ids and s_id not in seen_ids:
                        nbr_id, via_id = s_id, d_id
                    else:
                        continue
                    nbr_row = conn.execute(
                        "SELECT * FROM metis_memories WHERE id = ? AND status = 'active' LIMIT 1",
                        (nbr_id,),
                    ).fetchone()
                    if not nbr_row:
                        continue
                    nbr_mem = _row_to_memory(nbr_row)
                    if not alpha_unlocked and nbr_mem.get("category") in ALPHA_LOCKED_MEMORY_CATEGORIES:
                        continue
                    nbr_mem["recalled_via"] = f"{lr['relation']} #{via_id}"
                    recalled.append(nbr_mem)
                    seen_ids.add(nbr_id)
                    added_hops += 1
        except Exception:
            pass

    if bump_stats and recalled:
        _bump_recall_stats(conn, [int(m["id"]) for m in recalled])

    due_decisions = list_due_decision_memories(conn, limit=5)
    if not alpha_unlocked:
        due_decisions = [d for d in due_decisions if d.get("category") not in ALPHA_LOCKED_MEMORY_CATEGORIES]

    return {
        "pinned": pinned,
        "recalled": recalled,
        "due_decisions": due_decisions,
    }


def _strip_fences(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        lines = txt.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        txt = "\n".join(lines).strip()
    return txt


def _call_local_consolidator_llm(prompt: str, model: str = "gemma4:26b") -> Dict[str, Any]:
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You extract durable long-term memories about the user from recent conversations. "
                    "Only capture genuinely useful, lasting facts, preferences, projects, relationships, "
                    "investing/analysis rules, or explicit decisions with follow-up dates. "
                    "Skip greetings, small talk, transient prices, and facts already saved. "
                    "Return ONLY valid JSON."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
        "max_tokens": 2048,
        "reasoning_effort": "none",
        "response_format": {"type": "json_object"},
        "stream": False,
    }
    resp = requests.post(_ATLAS_PROXY_URL, json=payload, timeout=90.0)
    if resp.status_code >= 400:
        raise RuntimeError(f"Atlas LLM proxy HTTP {resp.status_code}: {resp.text[:220]}")
    body = resp.json()
    raw_content = (
        body.get("choices", [{}])[0].get("message", {}).get("content", "")
        if isinstance(body, dict)
        else ""
    )
    parsed = json.loads(_strip_fences(str(raw_content)))
    return parsed if isinstance(parsed, dict) else {"memories": []}


def consolidate_metis_memories(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    max_messages: int = 40,
) -> Dict[str, Any]:
    """Run hybrid Auto-Memory consolidation over recent Metis conversations & Desk Pad.

    Policy:
      - High-stakes categories (investing_rule, retirement, decision, analysis_rule, watch_focus)
        OR entries flagged with contradicts_id -> staged as status='pending' for 1-click review.
      - Everyday durable facts/preferences/projects/episodes -> auto-saved as status='active', source='auto'.
    """
    cfg = get_metis_config(conn)
    if not cfg.get("auto_memory_enabled", True) and not force:
        return {"ok": True, "skipped": "Auto-memory disabled", "auto_saved": 0, "staged": 0, "examined_messages": 0}

    last_row = conn.execute(
        "SELECT last_message_id FROM metis_memory_consolidation_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    last_msg_id = 0 if force else int(last_row["last_message_id"] if last_row else 0)

    msg_rows = conn.execute(
        """
        SELECT m.id, m.role, m.content, m.created_at
        FROM core_agent_messages m
        JOIN core_agent_threads t ON t.id = m.thread_id
        WHERE t.app_id = 'metis' AND m.id > ?
        ORDER BY m.id DESC
        LIMIT ?
        """,
        (last_msg_id, max(5, min(80, int(max_messages)))),
    ).fetchall()
    msg_rows = list(reversed(msg_rows))

    if not msg_rows:
        return {
            "ok": True,
            "examined_messages": 0,
            "auto_saved": 0,
            "staged": 0,
            "summary": "No new Metis messages to consolidate.",
        }

    max_seen_id = max(int(r["id"]) for r in msg_rows)
    existing_active = list_memories(conn, status="active", limit=100)
    existing_pending = list_memories(conn, status="pending", limit=50)
    existing_titles = {str(m["title"]).strip().lower() for m in [*existing_active, *existing_pending]}

    existing_summary = "\n".join(
        f"  #{m['id']} [{m['category']}] {m['title']}: {m['content'][:140]}"
        for m in existing_active[:35]
    ) or "  (none yet)"

    transcript = "\n".join(
        f"[{r['role'].upper()}] {str(r['content'] or '')[:700]}"
        for r in msg_rows
    )
    pad_txt = ""
    try:
        pad = get_desk_pad(conn)
        raw_pad = str(pad.get("content") or "").strip()
        if raw_pad:
            pad_txt = f"\n\nDESK PAD SNAPSHOT:\n{raw_pad[:800]}"
    except Exception:
        pass

    prompt = (
        f"EXISTING MEMORIES (do NOT duplicate these):\n{existing_summary}\n\n"
        f"RECENT METIS CONVERSATIONS:\n{transcript}{pad_txt}\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "memories": [\n'
        "    {\n"
        '      "category": "preference | project | person | gaming | cooking | episodic | investing_rule | retirement | decision | analysis_rule | watch_focus | note",\n'
        '      "title": "Short unique title (<=80 chars)",\n'
        '      "content": "Concise durable fact or rule",\n'
        '      "importance": 3,\n'
        '      "entity_tags": "optional comma-separated tags like ticker:pfe,app:chef,game:bellwright",\n'
        '      "review_at": "YYYY-MM-DD or null (only for category=decision)",\n'
        '      "contradicts_id": null\n'
        "    }\n"
        "  ],\n"
        '  "summary": "One short sentence summarizing what was learned (or nothing new)."\n'
        "}\n"
        "Return an empty array if there are no truly durable new facts."
    )

    try:
        extracted = _call_local_consolidator_llm(prompt)
    except Exception as exc:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO metis_memory_consolidation_runs
            (last_message_id, examined_messages, auto_saved_count, staged_count, status, summary, created_at)
            VALUES (?, ?, 0, 0, 'error', ?, ?)
            """,
            (last_msg_id, len(msg_rows), str(exc)[:240], now),
        )
        conn.commit()
        return {
            "ok": False,
            "error": str(exc),
            "examined_messages": len(msg_rows),
            "auto_saved": 0,
            "staged": 0,
        }

    candidates = extracted.get("memories") or []
    auto_saved: List[Dict[str, Any]] = []
    staged: List[Dict[str, Any]] = []
    if isinstance(candidates, list):
        for item in candidates[:8]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()[:120]
            content = str(item.get("content") or "").strip()[:1200]
            cat = str(item.get("category") or "note").strip().lower()[:40] or "note"
            if not title or not content:
                continue
            if title.lower() in existing_titles:
                continue
            contradicts_id_raw = item.get("contradicts_id")
            contradicts_id = int(contradicts_id_raw) if isinstance(contradicts_id_raw, int) else None
            importance = max(1, min(5, int(item.get("importance") or 3)))
            review_at = str(item.get("review_at") or "").strip()[:10] or None
            if review_at and not re.match(r"^\d{4}-\d{2}-\d{2}$", review_at):
                review_at = None

            needs_review = (cat in HIGH_STAKES_CATEGORIES) or (contradicts_id is not None)
            mem_status = "pending" if needs_review else "active"
            saved = create_memory(
                conn,
                category=cat,
                title=title,
                content=content,
                importance=importance,
                pinned=False,
                source="auto",
                status=mem_status,
                entity_tags=item.get("entity_tags") or "",
                review_at=review_at,
                contradicts_id=contradicts_id,
            )
            existing_titles.add(title.lower())
            if needs_review:
                staged.append(saved)
            else:
                auto_saved.append(saved)

    summary = str(extracted.get("summary") or "").strip()
    if not summary:
        summary = f"Examined {len(msg_rows)} messages: {len(auto_saved)} auto-saved, {len(staged)} staged for review."
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_memory_consolidation_runs
        (last_message_id, examined_messages, auto_saved_count, staged_count, status, summary, created_at)
        VALUES (?, ?, ?, ?, 'ok', ?, ?)
        """,
        (max_seen_id, len(msg_rows), len(auto_saved), len(staged), summary[:300], now),
    )
    conn.commit()
    return {
        "ok": True,
        "examined_messages": len(msg_rows),
        "auto_saved": len(auto_saved),
        "staged": len(staged),
        "auto_saved_memories": auto_saved,
        "staged_memories": staged,
        "summary": summary,
    }
