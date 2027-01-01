"""Mnemosyne v2.5: Zettelkasten Graph, Typed Link Classifier, Suite Seeder & Zettel Interview Engine."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import requests

from .alpha_lock import ALPHA_LOCKED_MEMORY_CATEGORIES, is_alpha_unlocked_in_context
from .llm_local import call_local_loaded_json
from .metis_db import _row_to_memory, create_memory, list_memories
from .metis_semantic import rebuild_memory_links
from .metis_sleep_v2 import sync_mnemosyne_vault
from .runtime_scope import is_briefcase_standalone

logger = logging.getLogger(__name__)

VALID_RELATIONS = ("supports", "tensions_with", "applies_to", "analogy_to", "evolved_from", "semantic")
VALID_SEED_SOURCES = ("alpha", "clips", "debates", "cogworks")
VALID_DECKS = ("holdings", "projects", "mental_models", "bridge")
VALID_CATEGORIES = ("investing_rule", "analysis_rule", "retirement", "project", "note", "gaming", "preference")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1", (name,)).fetchone()
        is not None
    )


def _safe_json(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        v = json.loads(raw)
        return v if isinstance(v, type(fallback)) else fallback
    except Exception:
        return fallback


def _norm_title(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (raw or "").strip().lower()).strip()


def _norm_relation(raw: Any) -> str:
    rel = re.sub(r"[\s-]+", "_", str(raw or "semantic").strip().lower())
    return rel if rel in VALID_RELATIONS else "semantic"


def _norm_category(raw: Any) -> str:
    cat = re.sub(r"[\s-]+", "_", str(raw or "note").strip().lower())
    return cat if cat in VALID_CATEGORIES else "note"


# ---------------------------------------------------------------------------
# 1. Zettelkasten Graph, Clusters (MOCs) & Structural-Hole Bridges
# ---------------------------------------------------------------------------

def build_zettel_graph(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return active memory nodes, typed edges, auto-MOC clusters & structural-hole bridge pairs."""
    alpha_ok = is_alpha_unlocked_in_context()
    mems = [
        m
        for m in list_memories(conn, status="active", limit=300)
        if alpha_ok or str(m.get("category") or "") not in ALPHA_LOCKED_MEMORY_CATEGORIES
    ]
    by_id: Dict[int, Dict[str, Any]] = {int(m["id"]): m for m in mems}
    edges: List[Dict[str, Any]] = []
    adj: Dict[int, List[Tuple[int, float]]] = {mid: [] for mid in by_id}
    link_counts: Dict[int, int] = {mid: 0 for mid in by_id}
    existing_pairs: set[Tuple[int, int]] = set()

    if _table_exists(conn, "metis_memory_links"):
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
        sel_rat = "rationale" if "rationale" in cols else "'' AS rationale"
        rows = conn.execute(
            f"SELECT src_id, dst_id, score, relation, {sel_rat} FROM metis_memory_links ORDER BY score DESC"
        ).fetchall()
        for r in rows:
            s_id, d_id = int(r["src_id"]), int(r["dst_id"])
            if s_id not in by_id or d_id not in by_id:
                continue
            a, b = (s_id, d_id) if s_id < d_id else (d_id, s_id)
            if (a, b) in existing_pairs:
                continue
            existing_pairs.add((a, b))
            score = round(float(r["score"] or 0.0), 4)
            edges.append(
                {
                    "src_id": a,
                    "dst_id": b,
                    "score": score,
                    "relation": str(r["relation"] or "semantic"),
                    "rationale": str(r["rationale"] or ""),
                }
            )
            link_counts[a] = link_counts.get(a, 0) + 1
            link_counts[b] = link_counts.get(b, 0) + 1
            adj[a].append((b, score))
            adj[b].append((a, score))

    # Connected components for MOC clustering (score >= 0.62)
    cluster_of: Dict[int, int] = {}
    mocs: List[Dict[str, Any]] = []
    visited: set[int] = set()
    cluster_idx = 0
    for mid in sorted(by_id.keys()):
        if mid in visited:
            continue
        comp: List[int] = []
        stack = [mid]
        visited.add(mid)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nbr, sc in adj.get(cur, []):
                if sc >= 0.62 and nbr not in visited:
                    visited.add(nbr)
                    stack.append(nbr)
        cid = 0
        if len(comp) >= 4:
            cluster_idx += 1
            cid = cluster_idx
            cat_counts: Dict[str, int] = {}
            for member_id in comp:
                cat = str(by_id[member_id].get("category") or "note")
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
            top_cats = sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)
            label = " & ".join(c.replace("_", " ").title() for c, _ in top_cats[:2])
            mocs.append(
                {
                    "id": cid,
                    "label": label,
                    "size": len(comp),
                    "node_ids": sorted(comp),
                    "top_category": top_cats[0][0],
                }
            )
        for member_id in comp:
            cluster_of[member_id] = cid

    nodes: List[Dict[str, Any]] = []
    for mid in sorted(by_id.keys()):
        m = by_id[mid]
        nodes.append(
            {
                "id": mid,
                "title": str(m["title"]),
                "category": str(m["category"]),
                "content": str(m["content"]),
                "importance": int(m.get("importance") or 3),
                "entity_tags": str(m.get("entity_tags") or ""),
                "valid_from": str(m.get("valid_from") or m.get("created_at") or ""),
                "link_count": link_counts.get(mid, 0),
                "cluster_id": cluster_of.get(mid, 0),
            }
        )

    # Structural-hole bridge candidates: cross-category pairs with zero direct link
    bridge_candidates: List[Dict[str, Any]] = []
    sorted_mems = sorted(mems, key=lambda x: (int(x.get("importance") or 3), link_counts.get(int(x["id"]), 0)), reverse=True)
    seen_bridge_cats: set[Tuple[str, str]] = set()
    for i, a_mem in enumerate(sorted_mems):
        aid = int(a_mem["id"])
        acat = str(a_mem.get("category") or "note")
        for b_mem in sorted_mems[i + 1 :]:
            bid = int(b_mem["id"])
            bcat = str(b_mem.get("category") or "note")
            if acat == bcat:
                continue
            pair_key = (aid, bid) if aid < bid else (bid, aid)
            if pair_key in existing_pairs:
                continue
            cat_pair = (acat, bcat) if acat < bcat else (bcat, acat)
            if cat_pair in seen_bridge_cats and len(bridge_candidates) >= 2:
                continue
            seen_bridge_cats.add(cat_pair)
            bridge_candidates.append(
                {
                    "a_id": aid,
                    "a_title": str(a_mem["title"]),
                    "a_category": acat,
                    "b_id": bid,
                    "b_title": str(b_mem["title"]),
                    "b_category": bcat,
                }
            )
            if len(bridge_candidates) >= 4:
                break
        if len(bridge_candidates) >= 4:
            break

    typed_count = sum(1 for e in edges if e["relation"] != "semantic")
    return {
        "nodes": nodes,
        "edges": edges,
        "mocs": mocs,
        "bridge_candidates": bridge_candidates,
        "stats": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "typed_edge_count": typed_count,
            "moc_count": len(mocs),
        },
    }


# ---------------------------------------------------------------------------
# 2. Typed Link Classifier (Overnight / On-Demand on Local 4090)
# ---------------------------------------------------------------------------

def classify_memory_links(conn: sqlite3.Connection, *, limit: int = 15) -> Dict[str, Any]:
    """Label untyped semantic edges with a Zettelkasten relation & 1-line rationale."""
    if not _table_exists(conn, "metis_memory_links"):
        return {"ok": False, "classified": 0, "reason": "Links table missing"}
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
    has_rat = "rationale" in cols

    where_clause = "l.relation = 'semantic' OR l.rationale = ''" if has_rat else "l.relation = 'semantic'"
    rows = conn.execute(
        f"""
        SELECT l.id, l.src_id, l.dst_id, l.score,
               m1.title AS t1, m1.category AS c1, m1.content AS b1,
               m2.title AS t2, m2.category AS c2, m2.content AS b2
        FROM metis_memory_links l
        JOIN metis_memories m1 ON m1.id = l.src_id AND m1.status = 'active'
        JOIN metis_memories m2 ON m2.id = l.dst_id AND m2.status = 'active'
        WHERE {where_clause}
        ORDER BY l.score DESC
        LIMIT ?
        """,
        (max(1, min(30, int(limit))),),
    ).fetchall()
    if not rows:
        return {"ok": True, "classified": 0, "skipped": True, "reason": "All active links are already typed"}

    pair_lines = "\n".join(
        f"  [{i+1}] link_id={r['id']} (#{r['src_id']} [{r['c1']}] {r['t1']}: {str(r['b1'])[:140]}) <-> (#{r['dst_id']} [{r['c2']}] {r['t2']}: {str(r['b2'])[:140]}) [cos={float(r['score']):.2f}]"
        for i, r in enumerate(rows)
    )
    valid_ids = {int(r["id"]) for r in rows}
    prompt = (
        "You are Metis labeling Zettelkasten knowledge graph edges between active memory slips.\n"
        "For EACH pair, assign EXACTLY ONE relation:\n"
        "- supports: one reinforces or gives evidence for the other\n"
        "- tensions_with: one creates friction, trade-off, or guardrail tension with the other\n"
        "- applies_to: a general rule/framework applied to a specific ticker, project, or context\n"
        "- analogy_to: structurally similar concept across different domains\n"
        "- evolved_from: one extends, narrows, or refines the other\n"
        "Write a razor-sharp 1-line rationale (<=120 chars) explaining WHY.\n\n"
        f"PAIRS:\n{pair_lines}\n\n"
        "Return strict JSON:\n"
        '{"labels": [{"link_id": 123, "relation": "supports", "rationale": "..."}]}'
    )

    classified = 0
    model_used = "deterministic"
    try:
        parsed, used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
        model_used = used
        labels = parsed.get("labels") if isinstance(parsed, dict) else []
        for item in labels or []:
            if not isinstance(item, dict):
                continue
            lid = item.get("link_id")
            if not isinstance(lid, int) or lid not in valid_ids:
                continue
            rel = _norm_relation(item.get("relation"))
            if rel == "semantic":
                continue
            rat = str(item.get("rationale") or "").strip()[:140]
            if has_rat:
                conn.execute(
                    "UPDATE metis_memory_links SET relation = ?, rationale = ? WHERE id = ?",
                    (rel, rat, lid),
                )
            else:
                conn.execute("UPDATE metis_memory_links SET relation = ? WHERE id = ?", (rel, lid))
            classified += 1
        conn.commit()
    except Exception as exc:
        logger.debug("Typed link classifier fallback: %s", exc)
        return {"ok": True, "classified": 0, "model_used": "deterministic", "note": "LLM unavailable; links kept semantic"}

    return {"ok": True, "classified": classified, "examined": len(rows), "model_used": model_used}


# ---------------------------------------------------------------------------
# 3. Multi-Source Suite Seeder (Auto-Saves Directly as Active)
# ---------------------------------------------------------------------------

def _existing_titles_and_tags(conn: sqlite3.Connection) -> Tuple[set[str], set[str]]:
    titles: set[str] = set()
    tags_set: set[str] = set()
    for m in list_memories(conn, status="active", limit=300):
        titles.add(_norm_title(m["title"]))
        for t in str(m.get("entity_tags") or "").split(","):
            ct = t.strip().lower()
            if ct:
                tags_set.add(ct)
    return titles, tags_set


def _gather_seed_material(conn: sqlite3.Connection, source: str) -> Tuple[str, List[Dict[str, str]]]:
    _, existing_tags = _existing_titles_and_tags(conn)
    fallback_slips: List[Dict[str, str]] = []
    chunks: List[str] = []

    if source == "alpha" and not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "portfolio_holdings") and _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT h.symbol, h.sleeve, h.notes AS hnotes, s.name, s.sector, s.price,
                               s.composite_score, s.model_base_target, s.notes AS snotes
                        FROM portfolio_holdings h
                        LEFT JOIN stocks s ON s.symbol = h.symbol
                        WHERE h.shares > 0
                        ORDER BY s.composite_score DESC LIMIT 20
                        """
                    ).fetchall()
                    for r in rows:
                        sym = str(r["symbol"]).upper()
                        if f"ticker:{sym.lower()}" in existing_tags:
                            continue
                        note_txt = str(r["snotes"] or r["hnotes"] or "").strip()
                        chunks.append(
                            f"HOLDING {sym} ({r['name'] or ''}, {r['sector'] or 'n/a'}, sleeve={r['sleeve']}): "
                            f"spot={r['price']}, score={r['composite_score']}, model_pt={r['model_base_target']}"
                            + (f", notes={note_txt[:220]}" if note_txt else "")
                        )
                        if len(fallback_slips) < 4:
                            fallback_slips.append(
                                {
                                    "title": f"{sym} Holding Thesis & Risk Frame",
                                    "category": "investing_rule",
                                    "content": (
                                        f"Core/sleeve holding ({r['sleeve']}) in {r['sector'] or 'equity'} "
                                        f"(score={r['composite_score']}, model PT={r['model_base_target']}). "
                                        + (f"Notes: {note_txt[:200]}" if note_txt else "Capture explicit moat, catalyst & invalidation trigger.")
                                    ),
                                    "entity_tags": f"ticker:{sym.lower()}",
                                    "importance": 3,
                                }
                            )
                if _table_exists(aconn, "prebuy_items"):
                    prows = aconn.execute(
                        "SELECT symbol, stage, target_entry, stop_loss, notes FROM prebuy_items LIMIT 12"
                    ).fetchall()
                    for r in prows:
                        sym = str(r["symbol"]).upper()
                        if f"ticker:{sym.lower()}" in existing_tags:
                            continue
                        chunks.append(
                            f"ANTECHAMBER {sym}: stage={r['stage']}, target_entry={r['target_entry']}, stop={r['stop_loss']}, notes={str(r['notes'] or '')[:160]}"
                        )
        except Exception as exc:
            logger.debug("Alpha seed gather error: %s", exc)

    elif source == "clips":
        if _table_exists(conn, "core_clips"):
            for r in conn.execute(
                "SELECT title, domain, excerpt, note, suggested_app FROM core_clips WHERE archived = 0 ORDER BY id DESC LIMIT 12"
            ).fetchall():
                chunks.append(
                    f"CLIP [{r['suggested_app'] or r['domain']}] {r['title']}: {str(r['excerpt'] or '')[:220]} {str(r['note'] or '')[:140]}"
                )
                if len(fallback_slips) < 3:
                    fallback_slips.append(
                        {
                            "title": f"Clip: {str(r['title'])[:70]}",
                            "category": "note",
                            "content": (str(r["excerpt"] or r["note"] or r["title"]))[:400],
                            "entity_tags": f"source:{str(r['domain'] or 'clip').split('.')[0].lower()}",
                            "importance": 2,
                        }
                    )
        if _table_exists(conn, "sitroom_directive_dossiers"):
            for r in conn.execute(
                "SELECT directive_key, title, payload_json FROM sitroom_directive_dossiers ORDER BY generated_at DESC LIMIT 5"
            ).fetchall():
                pl = _safe_json(r["payload_json"], {})
                summary = str(pl.get("summary") or pl.get("headline") or "")[:240]
                chunks.append(f"BRIEFCASE DOSSIER {r['title']}: {summary}")
                if len(fallback_slips) < 4 and summary:
                    fallback_slips.append(
                        {
                            "title": f"Dossier: {str(r['title'])[:70]}",
                            "category": "note",
                            "content": summary,
                            "entity_tags": "app:briefcase",
                            "importance": 3,
                        }
                    )

    elif source == "debates":
        if _table_exists(conn, "metis_debates"):
            for r in conn.execute(
                "SELECT topic, foil_id, verdict_json, context_summary, updated_at FROM metis_debates ORDER BY id DESC LIMIT 8"
            ).fetchall():
                verdict = _safe_json(r["verdict_json"], {})
                v_txt = str(
                    verdict.get("summary")
                    or verdict.get("verdict")
                    or verdict.get("synthesis")
                    or r["context_summary"]
                    or ""
                ).strip()
                chunks.append(f"DEBATE ({r['foil_id']}) {r['topic']}: {v_txt[:240]}")
        if _table_exists(conn, "metis_handoffs"):
            for r in conn.execute(
                "SELECT title, summary, memo_markdown FROM metis_handoffs WHERE status = 'done' ORDER BY id DESC LIMIT 6"
            ).fetchall():
                chunks.append(f"HANDOFF MEMO {r['title']}: {str(r['summary'] or r['memo_markdown'] or '')[:240]}")
                if len(fallback_slips) < 4:
                    fallback_slips.append(
                        {
                            "title": f"Memo: {str(r['title'])[:70]}",
                            "category": "note",
                            "content": str(r["summary"] or r["memo_markdown"] or "")[:400],
                            "entity_tags": "source:handoff",
                            "importance": 3,
                        }
                    )
        if _table_exists(conn, "metis_episodes"):
            for r in conn.execute(
                "SELECT episode_date, title, narrative FROM metis_episodes ORDER BY episode_date DESC LIMIT 5"
            ).fetchall():
                chunks.append(f"EPISODE {r['episode_date']} {r['title']}: {str(r['narrative'] or '')[:220]}")
                if len(fallback_slips) < 4:
                    fallback_slips.append(
                        {
                            "title": f"Takeaway: {str(r['title'])[:68]}",
                            "category": "note",
                            "content": str(r["narrative"] or "")[:400],
                            "entity_tags": "source:episode",
                            "importance": 2,
                        }
                    )

    elif source == "cogworks":
        try:
            resp = requests.get("http://127.0.0.1:8001/api/study/due", timeout=2.5)
            if resp.status_code == 200:
                data = resp.json()
                by_f = data.get("by_factory") or {}
                items = (
                    [(k, v) for k, v in by_f.items()]
                    if isinstance(by_f, dict)
                    else [(str(x.get("factory") or x.get("name") or ""), x) for x in by_f if isinstance(x, dict)]
                )
                for fname, meta in items[:15]:
                    if not fname:
                        continue
                    due = meta.get("due", 0) if isinstance(meta, dict) else meta
                    mastered = meta.get("mastered", 0) if isinstance(meta, dict) else 0
                    chunks.append(f"COGWORKS STUDIO {fname}: due={due}, mastered={mastered}")
                    if len(fallback_slips) < 3:
                        fallback_slips.append(
                            {
                                "title": f"Mental Model Track: {str(fname).replace('_', ' ').title()}",
                                "category": "note",
                                "content": f"Active CogWorks study domain ({fname}) with {mastered} mastered cards and {due} due. Bridge core concepts into investing or engineering notes.",
                                "entity_tags": f"app:cogworks,topic:{str(fname).lower()[:24]}",
                                "importance": 2,
                            }
                        )
        except Exception as exc:
            logger.debug("CogWorks seed fetch failed: %s", exc)

    return "\n".join(chunks[:20]), fallback_slips


def seed_zettels_from_source(conn: sqlite3.Connection, source: str) -> Dict[str, Any]:
    """Distill 3-5 atomic Zettel slips from a Credenza/suite source and auto-save as active."""
    clean_src = str(source or "").strip().lower()
    if clean_src not in VALID_SEED_SOURCES:
        raise ValueError(f"Unsupported seed source '{source}'. Expected one of {VALID_SEED_SOURCES}.")

    raw_text, fallback_slips = _gather_seed_material(conn, clean_src)
    if not raw_text.strip() and not fallback_slips:
        return {
            "ok": True,
            "source": clean_src,
            "created": 0,
            "skipped_duplicates": 0,
            "memories": [],
            "note": f"No unseeded material found for '{clean_src}'.",
        }

    existing_titles, _ = _existing_titles_and_tags(conn)
    candidates: List[Dict[str, Any]] = []
    model_used = "deterministic"

    prompt = (
        f"You are Metis seeding David's Zettelkasten knowledge graph from source '{clean_src}'.\n"
        "Distill 3 to 5 sharp, ATOMIC, durable Zettel slips (one crisp idea per slip, <= 2-3 sentences).\n"
        "Skip transient noise or anything generic.\n\n"
        f"SOURCE MATERIAL:\n{raw_text[:3500]}\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "slips": [\n'
        "    {\n"
        '      "title": "Concise atomic title (<=75 chars)",\n'
        '      "category": "investing_rule | analysis_rule | retirement | project | note | gaming | preference",\n'
        '      "content": "2-3 crisp sentences capturing the durable principle/thesis/fact.",\n'
        '      "entity_tags": "ticker:nvda,topic:ai",\n'
        '      "importance": 3\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    try:
        parsed, used = call_local_loaded_json(conn, prompt, temperature=0.3, timeout=90)
        raw_slips = parsed.get("slips") if isinstance(parsed, dict) else None
        if isinstance(raw_slips, list) and raw_slips:
            candidates = [s for s in raw_slips if isinstance(s, dict)][:5]
            model_used = used
    except Exception as exc:
        logger.debug("Seeder LLM fallback used for %s: %s", clean_src, exc)

    if not candidates:
        candidates = fallback_slips[:4]

    saved: List[Dict[str, Any]] = []
    skipped_dups = 0
    for s in candidates:
        title = str(s.get("title") or "").strip()[:120]
        content = str(s.get("content") or "").strip()[:2000]
        if not title or not content:
            continue
        nt = _norm_title(title)
        if nt in existing_titles:
            skipped_dups += 1
            continue
        existing_titles.add(nt)
        mem = create_memory(
            conn,
            category=_norm_category(s.get("category")),
            title=title,
            content=content,
            importance=max(1, min(5, int(s.get("importance") or 3))),
            pinned=False,
            source=f"seeder:{clean_src}",
            status="active",
            entity_tags=str(s.get("entity_tags") or "").strip(),
        )
        saved.append(mem)

    if saved:
        try:
            rebuild_memory_links(conn)
        except Exception:
            pass
        try:
            sync_mnemosyne_vault(conn)
        except Exception:
            pass

    return {
        "ok": True,
        "source": clean_src,
        "created": len(saved),
        "skipped_duplicates": skipped_dups,
        "model_used": model_used,
        "memories": saved,
    }


# ---------------------------------------------------------------------------
# 4. Zettel Interview Engine (3-Round Quick Stage)
# ---------------------------------------------------------------------------

def _row_to_interview(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "deck": str(r["deck"]),
        "topic": str(r["topic"]),
        "seed_context": _safe_json(r["seed_context_json"], {}),
        "turns": _safe_json(r["turns_json"], []),
        "round_num": int(r["round_num"] or 1),
        "max_rounds": int(r["max_rounds"] or 3),
        "status": str(r["status"] or "active"),
        "drafts": _safe_json(r["drafts_json"], []),
        "saved_ids": _safe_json(r["saved_ids_json"], []),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def get_interview_decks(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Return the 4 Zettel Interview topic decks populated with live suggestions."""
    _, existing_tags = _existing_titles_and_tags(conn)
    holding_suggestions: List[Dict[str, Any]] = []
    if not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "portfolio_holdings"):
                    for r in aconn.execute(
                        "SELECT symbol, sleeve FROM portfolio_holdings WHERE shares > 0 ORDER BY symbol ASC"
                    ).fetchall():
                        sym = str(r["symbol"]).upper()
                        if f"ticker:{sym.lower()}" not in existing_tags:
                            holding_suggestions.append({"label": sym, "topic": sym})
                        if len(holding_suggestions) >= 5:
                            break
                if len(holding_suggestions) < 5 and _table_exists(aconn, "prebuy_items"):
                    for r in aconn.execute("SELECT symbol FROM prebuy_items ORDER BY symbol ASC LIMIT 8").fetchall():
                        sym = str(r["symbol"]).upper()
                        if f"ticker:{sym.lower()}" not in existing_tags and all(s["topic"] != sym for s in holding_suggestions):
                            holding_suggestions.append({"label": f"{sym} (staged)", "topic": sym})
                        if len(holding_suggestions) >= 5:
                            break
        except Exception:
            pass

    if not holding_suggestions:
        holding_suggestions = [
            {"label": "Core Thesis", "topic": "Core Position Thesis"},
            {"label": "Invalidation Rule", "topic": "When I Sell a Winner"},
        ]

    graph = build_zettel_graph(conn)
    bridge_suggestions = [
        {
            "label": f"{b['a_title'][:22]} × {b['b_title'][:22]}",
            "topic": f"Bridge: {b['a_title']} × {b['b_title']}",
            "bridge_ids": [b["a_id"], b["b_id"]],
        }
        for b in (graph.get("bridge_candidates") or [])[:4]
    ]

    return [
        {
            "id": "holdings",
            "name": "Undocumented Holdings",
            "tagline": "Lock down your thesis, moat & invalidation trigger before earnings hit.",
            "accent": "amber",
            "suggestions": holding_suggestions,
        },
        {
            "id": "projects",
            "name": "Projects & Homelab",
            "tagline": "Capture architectural trade-offs across Atlas, Credenza, d5090 & CogWorks.",
            "accent": "cyan",
            "suggestions": [
                {"label": "RTX 4090 Budget", "topic": "RTX 4090 VRAM & Model Allocation"},
                {"label": "d5090 Offload", "topic": "Windows d5090 Worker Strategy"},
                {"label": "Atlas vs Metis", "topic": "Atlas Engine Room vs Metis Boundary"},
                {"label": "AdGuard & Router", "topic": "Home Network DNS & Router Watch"},
            ],
        },
        {
            "id": "mental_models",
            "name": "Mental Models & Life Rules",
            "tagline": "Surface decision principles, heuristics & blind spots you actually live by.",
            "accent": "emerald",
            "suggestions": [
                {"label": "Sizing & Risk", "topic": "Position Sizing & Cash Buffer Rules"},
                {"label": "AI Hype vs Value", "topic": "Separating AI Optionality from Hype"},
                {"label": "Decision Regret", "topic": "Lessons from Missed or Early Exits"},
                {"label": "Focus Habits", "topic": "Deep Work & Daily Routine Principles"},
            ],
        },
        {
            "id": "bridge",
            "name": "Wild Card / Bridge",
            "tagline": "Synthesize a fresh bridge slip linking two unlinked corners of your graph.",
            "accent": "violet",
            "suggestions": bridge_suggestions
            or [{"label": "Surprise Bridge", "topic": "Connect two unlinked ideas"}],
        },
    ]


def _build_interview_seed_context(
    conn: sqlite3.Connection,
    deck: str,
    topic: str,
    bridge_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    ctx: Dict[str, Any] = {"deck": deck, "topic": topic, "snippets": []}
    if bridge_ids and len(bridge_ids) >= 2:
        pairs = []
        for bid in bridge_ids[:2]:
            r = conn.execute("SELECT * FROM metis_memories WHERE id = ? AND status = 'active' LIMIT 1", (int(bid),)).fetchone()
            if r:
                m = _row_to_memory(r)
                pairs.append({"id": m["id"], "title": m["title"], "category": m["category"], "content": m["content"][:280]})
                ctx["snippets"].append(f"#{m['id']} [{m['category']}] {m['title']}: {m['content'][:220]}")
        ctx["bridge_memories"] = pairs

    sym_m = re.match(r"^\s*\$?([A-Z]{1,5})\b", topic.strip().upper())
    if sym_m and deck == "holdings" and not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        sym = sym_m.group(1)
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "stocks"):
                    srow = aconn.execute(
                        "SELECT symbol, name, sector, price, composite_score, model_base_target FROM stocks WHERE symbol = ? LIMIT 1",
                        (sym,),
                    ).fetchone()
                    if srow:
                        ctx["symbol"] = sym
                        ctx["snippets"].append(
                            f"{sym} ({srow['name']}, {srow['sector']}): spot=${srow['price']}, score={srow['composite_score']}, model_pt=${srow['model_base_target']}"
                        )
        except Exception:
            pass
    return ctx


def _generate_interview_question(
    conn: sqlite3.Connection,
    *,
    deck: str,
    topic: str,
    seed_context: Dict[str, Any],
    turns: List[Dict[str, str]],
    round_num: int,
    max_rounds: int,
) -> str:
    ctx_txt = "\n".join(f"- {s}" for s in (seed_context.get("snippets") or [])) or "- (no extra DB snippets)"
    hist_txt = "\n".join(f"{t['role'].upper()}: {t['text']}" for t in turns[-6:]) or "(Opening question)"
    prompt = (
        "You are Metis hosting a fun, sharp, crisp Zettel Interview (a 3-round Socratic card game to crystallize atomic knowledge slips).\n"
        f"DECK: {deck} | TOPIC: {topic} | ROUND: {round_num} of {max_rounds}\n"
        f"GROUNDING CONTEXT:\n{ctx_txt}\n\n"
        f"SO FAR:\n{hist_txt}\n\n"
        "Ask ONE vivid, pointed, conversational question (1-2 sentences max) that draws out a durable conviction, trade-off, mental model, or invalidation trigger worth turning into a permanent Zettel.\n"
        "Return strict JSON: {\"question\": \"...\"}"
    )
    try:
        parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.55, timeout=45)
        q = str((parsed or {}).get("question") or "").strip()
        if q:
            return q[:420]
    except Exception:
        pass

    # Deterministic fallback questions per round
    if deck == "bridge":
        return (
            f"What hidden structural pattern connects {topic}—and where does that analogy break down?"
            if round_num == 1
            else "If you turned that connection into one crisp operating rule you'd remember six months from now, how would you phrase it?"
        )
    if round_num == 1:
        return f"In one or two sentences, what's the core conviction or rule behind {topic} that isn't obvious to someone skimming from the outside?"
    if round_num == 2:
        return f"What would cleanly falsify your current stance on {topic}—the exact red flag that forces a rethink?"
    return f"Before we lock this into your Zettelkasten, what subtle nuance or counter-argument should stay paired with {topic}?"


def start_zettel_interview(
    conn: sqlite3.Connection,
    *,
    deck: str,
    topic: str = "",
    bridge_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    clean_deck = str(deck or "mental_models").strip().lower()
    if clean_deck not in VALID_DECKS:
        clean_deck = "mental_models"
    clean_topic = (topic or "").strip()[:140]
    if not clean_topic:
        decks = get_interview_decks(conn)
        found = next((d for d in decks if d["id"] == clean_deck), None)
        sugg = (found or {}).get("suggestions") or []
        if sugg:
            clean_topic = str(sugg[0]["topic"])
            if bridge_ids is None and sugg[0].get("bridge_ids"):
                bridge_ids = [int(x) for x in sugg[0]["bridge_ids"]]
        else:
            clean_topic = "Core Mental Model"

    seed_ctx = _build_interview_seed_context(conn, clean_deck, clean_topic, bridge_ids=bridge_ids)
    q1 = _generate_interview_question(
        conn,
        deck=clean_deck,
        topic=clean_topic,
        seed_context=seed_ctx,
        turns=[],
        round_num=1,
        max_rounds=3,
    )
    now_iso = _utc_now_iso()
    turns = [{"role": "metis", "text": q1, "round": 1, "at": now_iso}]
    cur = conn.execute(
        """
        INSERT INTO metis_zettel_interviews (
            deck, topic, seed_context_json, turns_json, round_num, max_rounds, status, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, 1, 3, 'active', ?, ?)
        """,
        (clean_deck, clean_topic, json.dumps(seed_ctx), json.dumps(turns), now_iso, now_iso),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _row_to_interview(row) if row else {}


def extract_zettel_interview(conn: sqlite3.Connection, interview_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ? LIMIT 1", (int(interview_id),)).fetchone()
    if not row:
        raise KeyError("Interview not found.")
    iv = _row_to_interview(row)
    active = list_memories(conn, status="active", limit=40)
    active_by_id = {int(m["id"]): m for m in active}
    mem_catalog = "\n".join(f"  #{m['id']} [{m['category']}] {m['title']}" for m in active[:30])
    transcript = "\n".join(f"{t['role'].upper()}: {t['text']}" for t in iv["turns"])

    default_cat = "investing_rule" if iv["deck"] == "holdings" else ("project" if iv["deck"] == "projects" else "note")
    drafts: List[Dict[str, Any]] = []
    prompt = (
        "You are Metis distilling a completed Zettel Interview into 1 to 3 crisp, ATOMIC Zettelkasten slips.\n"
        f"DECK: {iv['deck']} | TOPIC: {iv['topic']}\n\n"
        f"INTERVIEW TRANSCRIPT:\n{transcript}\n\n"
        f"EXISTING ACTIVE MEMORIES (for typed suggested_links — use ONLY real IDs from this list):\n{mem_catalog}\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "drafts": [\n'
        "    {\n"
        '      "title": "Sharp atomic slip title (<=75 chars)",\n'
        f'      "category": "{default_cat}",\n'
        '      "content": "2-3 crisp sentences capturing David\'s actual insight in his voice.",\n'
        '      "entity_tags": "ticker:nvda",\n'
        '      "importance": 4,\n'
        '      "suggested_links": [\n'
        '        {"target_id": 1, "relation": "supports | tensions_with | applies_to | analogy_to | evolved_from", "rationale": "<=100 chars"}\n'
        "      ]\n"
        "    }\n"
        "  ]\n"
        "}"
    )
    try:
        parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=75)
        raw_drafts = parsed.get("drafts") if isinstance(parsed, dict) else []
        for idx, d in enumerate((raw_drafts or [])[:3]):
            if not isinstance(d, dict):
                continue
            title = str(d.get("title") or "").strip()[:120]
            content = str(d.get("content") or "").strip()[:2000]
            if not title or not content:
                continue
            clean_links = []
            for ln in (d.get("suggested_links") or [])[:3]:
                if not isinstance(ln, dict):
                    continue
                tid = ln.get("target_id")
                if not isinstance(tid, int) or tid not in active_by_id:
                    continue
                clean_links.append(
                    {
                        "target_id": tid,
                        "target_title": str(active_by_id[tid]["title"]),
                        "relation": _norm_relation(ln.get("relation")),
                        "rationale": str(ln.get("rationale") or "").strip()[:140],
                    }
                )
            drafts.append(
                {
                    "temp_id": f"draft-{idx+1}",
                    "include": True,
                    "title": title,
                    "category": _norm_category(d.get("category") or default_cat),
                    "content": content,
                    "entity_tags": str(d.get("entity_tags") or "").strip(),
                    "importance": max(1, min(5, int(d.get("importance") or 4))),
                    "suggested_links": clean_links,
                }
            )
    except Exception as exc:
        logger.debug("Interview extraction fallback: %s", exc)

    if not drafts:
        user_lines = [t["text"].strip() for t in iv["turns"] if t.get("role") == "user" and t.get("text", "").strip()]
        bridge_links = [
            {
                "target_id": int(bm["id"]),
                "target_title": str(bm["title"]),
                "relation": "analogy_to",
                "rationale": f"Bridged via Zettel Interview on {iv['topic'][:60]}",
            }
            for bm in (iv.get("seed_context", {}).get("bridge_memories") or [])
            if int(bm.get("id", 0)) in active_by_id
        ]
        drafts = [
            {
                "temp_id": "draft-1",
                "include": True,
                "title": iv["topic"][:100],
                "category": default_cat,
                "content": " ".join(user_lines)[:1200] or f"Atomic note captured on {iv['topic']}.",
                "entity_tags": f"deck:{iv['deck']}",
                "importance": 4,
                "suggested_links": bridge_links,
            }
        ]

    now_iso = _utc_now_iso()
    conn.execute(
        "UPDATE metis_zettel_interviews SET status = 'review', drafts_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(drafts), now_iso, int(interview_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ?", (int(interview_id),)).fetchone()
    return _row_to_interview(updated) if updated else {}


def reply_zettel_interview(
    conn: sqlite3.Connection,
    interview_id: int,
    *,
    answer: str,
    add_round: bool = False,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ? LIMIT 1", (int(interview_id),)).fetchone()
    if not row:
        raise KeyError("Interview not found.")
    iv = _row_to_interview(row)
    if iv["status"] != "active":
        return iv

    max_rounds = min(6, iv["max_rounds"] + (1 if add_round else 0))
    turns = list(iv["turns"])
    now_iso = _utc_now_iso()
    clean_ans = (answer or "").strip()[:1500]
    if clean_ans:
        turns.append({"role": "user", "text": clean_ans, "round": iv["round_num"], "at": now_iso})

    if clean_ans and iv["round_num"] >= max_rounds and not add_round:
        conn.execute(
            "UPDATE metis_zettel_interviews SET turns_json = ?, max_rounds = ?, updated_at = ? WHERE id = ?",
            (json.dumps(turns), max_rounds, now_iso, int(interview_id)),
        )
        conn.commit()
        return extract_zettel_interview(conn, interview_id)

    next_round = iv["round_num"] + (1 if clean_ans else 0)
    if clean_ans:
        q_next = _generate_interview_question(
            conn,
            deck=iv["deck"],
            topic=iv["topic"],
            seed_context=iv["seed_context"],
            turns=turns,
            round_num=next_round,
            max_rounds=max_rounds,
        )
        turns.append({"role": "metis", "text": q_next, "round": next_round, "at": _utc_now_iso()})

    conn.execute(
        "UPDATE metis_zettel_interviews SET turns_json = ?, round_num = ?, max_rounds = ?, updated_at = ? WHERE id = ?",
        (json.dumps(turns), max(1, next_round), max_rounds, _utc_now_iso(), int(interview_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ?", (int(interview_id),)).fetchone()
    return _row_to_interview(updated) if updated else {}


def commit_zettel_drafts(
    conn: sqlite3.Connection,
    interview_id: int,
    drafts: List[Dict[str, Any]],
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ? LIMIT 1", (int(interview_id),)).fetchone()
    if not row:
        raise KeyError("Interview not found.")

    saved_memories: List[Dict[str, Any]] = []
    links_created = 0
    now_iso = _utc_now_iso()
    link_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
    has_rat = "rationale" in link_cols

    for d in drafts or []:
        if not isinstance(d, dict) or d.get("include") is False:
            continue
        title = str(d.get("title") or "").strip()[:120]
        content = str(d.get("content") or "").strip()[:2000]
        if not title or not content:
            continue
        mem = create_memory(
            conn,
            category=_norm_category(d.get("category")),
            title=title,
            content=content,
            importance=max(1, min(5, int(d.get("importance") or 4))),
            pinned=False,
            source="zettel_interview",
            status="active",
            entity_tags=str(d.get("entity_tags") or "").strip(),
        )
        saved_memories.append(mem)
        mid = int(mem["id"])

        for ln in (d.get("suggested_links") or [])[:5]:
            if not isinstance(ln, dict):
                continue
            try:
                tid = int(ln.get("target_id"))
            except (TypeError, ValueError):
                continue
            if tid == mid:
                continue
            exists = conn.execute(
                "SELECT 1 FROM metis_memories WHERE id = ? AND status = 'active' LIMIT 1", (tid,)
            ).fetchone()
            if not exists:
                continue
            a, b = (mid, tid) if mid < tid else (tid, mid)
            rel = _norm_relation(ln.get("relation"))
            rat = str(ln.get("rationale") or "").strip()[:140]
            if has_rat:
                conn.execute(
                    """
                    INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at)
                    VALUES (?, ?, 0.78, ?, ?, ?)
                    ON CONFLICT(src_id, dst_id) DO UPDATE SET
                        relation = excluded.relation,
                        rationale = excluded.rationale,
                        score = MAX(metis_memory_links.score, excluded.score)
                    """,
                    (a, b, rel, rat, now_iso),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO metis_memory_links (src_id, dst_id, score, relation, created_at)
                    VALUES (?, ?, 0.78, ?, ?)
                    ON CONFLICT(src_id, dst_id) DO UPDATE SET
                        relation = excluded.relation,
                        score = MAX(metis_memory_links.score, excluded.score)
                    """,
                    (a, b, rel, now_iso),
                )
            links_created += 1

    saved_ids = [int(m["id"]) for m in saved_memories]
    conn.execute(
        "UPDATE metis_zettel_interviews SET status = 'completed', drafts_json = ?, saved_ids_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(drafts or []), json.dumps(saved_ids), now_iso, int(interview_id)),
    )
    conn.commit()

    if saved_memories:
        try:
            rebuild_memory_links(conn)
        except Exception:
            pass
        try:
            sync_mnemosyne_vault(conn)
        except Exception:
            pass

    updated = conn.execute("SELECT * FROM metis_zettel_interviews WHERE id = ?", (int(interview_id),)).fetchone()
    return {
        "ok": True,
        "saved_memories": saved_memories,
        "links_created": links_created,
        "interview": _row_to_interview(updated) if updated else {},
    }


def list_recent_interviews(conn: sqlite3.Connection, limit: int = 10) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_zettel_interviews"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_zettel_interviews ORDER BY id DESC LIMIT ?", (max(1, min(30, int(limit))),)
    ).fetchall()
    return [_row_to_interview(r) for r in rows]
