"""CPU-only local semantic embeddings & Zettelkasten memory links for Metis Mnemosyne v2.

Uses fastembed (BAAI/bge-small-en-v1.5, ~130 MB RAM, zero GPU VRAM) and stores
normalized float32 vectors directly in SQLite. Gracefully degrades when
METIS_DISABLE_EMBEDDINGS=1 or fastembed is unavailable.
"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from .alpha_lock import ALPHA_LOCKED_MEMORY_CATEGORIES
from .metis_db import _row_to_memory

logger = logging.getLogger(__name__)

EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_MODEL_LOCK = threading.Lock()
_MODEL_INSTANCE: Any = None
_MODEL_FAILED = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _embeddings_disabled() -> bool:
    return os.environ.get("METIS_DISABLE_EMBEDDINGS", "").strip().lower() in ("1", "true", "yes")


def _get_model():
    global _MODEL_INSTANCE, _MODEL_FAILED
    if _embeddings_disabled() or _MODEL_FAILED:
        return None
    if _MODEL_INSTANCE is not None:
        return _MODEL_INSTANCE
    with _MODEL_LOCK:
        if _MODEL_INSTANCE is not None:
            return _MODEL_INSTANCE
        if _embeddings_disabled() or _MODEL_FAILED:
            return None
        try:
            from fastembed import TextEmbedding

            _MODEL_INSTANCE = TextEmbedding(
                model_name=EMBEDDING_MODEL_NAME,
                providers=["CPUExecutionProvider"],
            )
            return _MODEL_INSTANCE
        except Exception as exc:
            logger.warning("fastembed CPU model unavailable: %s", exc)
            _MODEL_FAILED = True
            return None


def embed_texts(texts: List[str]) -> Optional[List[np.ndarray]]:
    """Return L2-normalized float32 vectors for each text, or None if unavailable."""
    clean = [str(t or "").strip()[:1800] for t in texts]
    if not clean:
        return []
    model = _get_model()
    if model is None:
        return None
    try:
        out: List[np.ndarray] = []
        for raw_vec in model.embed(clean):
            arr = np.asarray(raw_vec, dtype=np.float32)
            norm = float(np.linalg.norm(arr))
            if norm > 0:
                arr = arr / norm
            out.append(arr)
        return out
    except Exception as exc:
        logger.warning("Embedding computation failed: %s", exc)
        return None


def get_semantic_status(conn: sqlite3.Connection) -> Dict[str, Any]:
    active_count = 0
    indexed_count = 0
    links_count = 0
    if _table_exists(conn, "metis_memories"):
        active_count = int(
            conn.execute("SELECT COUNT(*) FROM metis_memories WHERE status = 'active'").fetchone()[0]
        )
    if _table_exists(conn, "metis_memory_vectors"):
        indexed_count = int(conn.execute("SELECT COUNT(*) FROM metis_memory_vectors").fetchone()[0])
    if _table_exists(conn, "metis_memory_links"):
        links_count = int(conn.execute("SELECT COUNT(*) FROM metis_memory_links").fetchone()[0])
    return {
        "available": not _embeddings_disabled() and not _MODEL_FAILED,
        "model": EMBEDDING_MODEL_NAME,
        "indexed_count": indexed_count,
        "active_count": active_count,
        "links_count": links_count,
    }


def _memory_text_for_embedding(row: sqlite3.Row) -> str:
    cat = str(row["category"] or "")
    title = str(row["title"] or "")
    content = str(row["content"] or "")
    tags = str(row["entity_tags"] or "") if "entity_tags" in set(row.keys()) else ""
    parts = [f"[{cat}] {title}", content]
    if tags:
        parts.append(f"Tags: {tags}")
    return "\n".join(p for p in parts if p.strip())


def index_memory_embedding(conn: sqlite3.Connection, memory_id: int) -> bool:
    if not _table_exists(conn, "metis_memory_vectors"):
        return False
    row = conn.execute("SELECT * FROM metis_memories WHERE id = ? LIMIT 1", (int(memory_id),)).fetchone()
    if not row or str(row["status"] or "active") != "active":
        conn.execute("DELETE FROM metis_memory_vectors WHERE memory_id = ?", (int(memory_id),))
        conn.commit()
        return False
    vecs = embed_texts([_memory_text_for_embedding(row)])
    if not vecs:
        return False
    arr = vecs[0]
    conn.execute(
        """
        INSERT INTO metis_memory_vectors (memory_id, model, dim, vector_blob, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(memory_id) DO UPDATE SET
            model = excluded.model,
            dim = excluded.dim,
            vector_blob = excluded.vector_blob,
            updated_at = excluded.updated_at
        """,
        (int(memory_id), EMBEDDING_MODEL_NAME, int(arr.size), arr.astype(np.float32).tobytes(), _utc_now_iso()),
    )
    conn.commit()
    return True


def rebuild_memory_links(
    conn: sqlite3.Connection,
    *,
    threshold: float = 0.55,
    max_links_per_node: int = 4,
) -> int:
    """Compute pairwise cosine similarity across stored vectors and upsert Zettelkasten links."""
    if not _table_exists(conn, "metis_memory_vectors") or not _table_exists(conn, "metis_memory_links"):
        return 0
    # Always prune links referencing non-active/deleted memories first (even if <2 vectors exist)
    conn.execute(
        """
        DELETE FROM metis_memory_links
        WHERE src_id NOT IN (SELECT id FROM metis_memories WHERE status = 'active')
           OR dst_id NOT IN (SELECT id FROM metis_memories WHERE status = 'active')
        """
    )
    conn.commit()
    rows = conn.execute(
        """
        SELECT v.memory_id, v.dim, v.vector_blob
        FROM metis_memory_vectors v
        JOIN metis_memories m ON m.id = v.memory_id
        WHERE m.status = 'active'
        ORDER BY v.memory_id ASC
        """
    ).fetchall()
    if len(rows) < 2:
        # Never wipe manually/interview-typed edges between active memories
        return 0

    dim0 = int(rows[0]["dim"])
    ids: List[int] = []
    mat_list: List[np.ndarray] = []
    for r in rows:
        if int(r["dim"]) != dim0:
            continue
        arr = np.frombuffer(r["vector_blob"], dtype=np.float32)
        if arr.size != dim0:
            continue
        norm = float(np.linalg.norm(arr))
        if norm > 0:
            arr = arr / norm
        ids.append(int(r["memory_id"]))
        mat_list.append(arr)

    if len(ids) < 2:
        return 0

    mat = np.vstack(mat_list)
    sim = mat @ mat.T
    now_iso = _utc_now_iso()

    # Preserve existing typed relations & rationales for surviving pairs
    existing_links: Dict[tuple[int, int], tuple[str, str]] = {}
    link_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
    has_rationale = "rationale" in link_cols
    if has_rationale:
        for er in conn.execute("SELECT src_id, dst_id, relation, rationale FROM metis_memory_links").fetchall():
            a, b = int(er["src_id"]), int(er["dst_id"])
            if a > b:
                a, b = b, a
            existing_links[(a, b)] = (str(er["relation"] or "semantic"), str(er["rationale"] or ""))
    else:
        for er in conn.execute("SELECT src_id, dst_id, relation FROM metis_memory_links").fetchall():
            a, b = int(er["src_id"]), int(er["dst_id"])
            if a > b:
                a, b = b, a
            existing_links[(a, b)] = (str(er["relation"] or "semantic"), "")

    # Prune links referencing non-active memories
    active_set = set(ids)
    conn.execute(
        """
        DELETE FROM metis_memory_links
        WHERE src_id NOT IN (SELECT id FROM metis_memories WHERE status = 'active')
           OR dst_id NOT IN (SELECT id FROM metis_memories WHERE status = 'active')
        """
    )

    inserted = 0
    seen_pairs: set[tuple[int, int]] = set()
    for i, src_id in enumerate(ids):
        scores = [(float(sim[i, j]), ids[j]) for j in range(len(ids)) if j != i and float(sim[i, j]) >= threshold]
        scores.sort(key=lambda pair: pair[0], reverse=True)
        for score, dst_id in scores[:max_links_per_node]:
            a, b = (src_id, dst_id) if src_id < dst_id else (dst_id, src_id)
            if (a, b) in seen_pairs:
                continue
            seen_pairs.add((a, b))
            prev_rel, prev_rat = existing_links.get((a, b), ("semantic", ""))
            if has_rationale:
                conn.execute(
                    """
                    INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(src_id, dst_id) DO UPDATE SET
                        score = excluded.score,
                        relation = CASE WHEN metis_memory_links.relation != 'semantic' THEN metis_memory_links.relation ELSE excluded.relation END,
                        rationale = CASE WHEN metis_memory_links.rationale != '' THEN metis_memory_links.rationale ELSE excluded.rationale END
                    """,
                    (a, b, round(score, 4), prev_rel, prev_rat, now_iso),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO metis_memory_links (src_id, dst_id, score, relation, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(src_id, dst_id) DO UPDATE SET
                        score = excluded.score,
                        relation = CASE WHEN metis_memory_links.relation != 'semantic' THEN metis_memory_links.relation ELSE excluded.relation END
                    """,
                    (a, b, round(score, 4), prev_rel, now_iso),
                )
            inserted += 1

    # Remove untyped semantic edges that fell below threshold (keep typed manual/interview edges between active nodes)
    for er in conn.execute("SELECT id, src_id, dst_id, relation FROM metis_memory_links").fetchall():
        a, b = int(er["src_id"]), int(er["dst_id"])
        if a > b:
            a, b = b, a
        if (a, b) not in seen_pairs and (a not in active_set or b not in active_set or str(er["relation"] or "semantic") == "semantic"):
            conn.execute("DELETE FROM metis_memory_links WHERE id = ?", (int(er["id"]),))

    conn.commit()
    return inserted


def reindex_all_memories(conn: sqlite3.Connection) -> Dict[str, Any]:
    if not _table_exists(conn, "metis_memory_vectors"):
        return {"ok": False, "indexed": 0, "links": 0, "reason": "Vector table missing"}
    # Prune orphan vectors for non-active memories
    conn.execute(
        "DELETE FROM metis_memory_vectors WHERE memory_id NOT IN (SELECT id FROM metis_memories WHERE status = 'active')"
    )
    rows = conn.execute("SELECT * FROM metis_memories WHERE status = 'active' ORDER BY id ASC").fetchall()
    if not rows:
        conn.execute("DELETE FROM metis_memory_links")
        conn.commit()
        return {"ok": True, "indexed": 0, "links": 0, "status": get_semantic_status(conn)}

    texts = [_memory_text_for_embedding(r) for r in rows]
    vecs = embed_texts(texts)
    if vecs is None:
        return {
            "ok": False,
            "indexed": 0,
            "links": 0,
            "reason": "Embeddings disabled or fastembed unavailable",
            "status": get_semantic_status(conn),
        }

    now_iso = _utc_now_iso()
    pairs = list(zip(rows, vecs))
    for r, arr in pairs:
        conn.execute(
            """
            INSERT INTO metis_memory_vectors (memory_id, model, dim, vector_blob, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(memory_id) DO UPDATE SET
                model = excluded.model,
                dim = excluded.dim,
                vector_blob = excluded.vector_blob,
                updated_at = excluded.updated_at
            """,
            (int(r["id"]), EMBEDDING_MODEL_NAME, int(arr.size), arr.astype(np.float32).tobytes(), now_iso),
        )
    conn.commit()
    links = rebuild_memory_links(conn)
    return {
        "ok": True,
        "indexed": len(pairs),
        "links": links,
        "model": EMBEDDING_MODEL_NAME,
        "status": get_semantic_status(conn),
    }


def semantic_search_memories(
    conn: sqlite3.Connection,
    query_text: str,
    *,
    alpha_unlocked: bool = True,
    limit: int = 8,
    min_score: float = 0.35,
) -> List[Dict[str, Any]]:
    if not query_text.strip() or not _table_exists(conn, "metis_memory_vectors"):
        return []
    vec_rows = conn.execute(
        """
        SELECT v.memory_id, v.dim, v.vector_blob, m.*
        FROM metis_memory_vectors v
        JOIN metis_memories m ON m.id = v.memory_id
        WHERE m.status = 'active'
        """
    ).fetchall()
    if not vec_rows:
        return []
    q_vecs = embed_texts([query_text])
    if not q_vecs:
        return []
    q_vec = q_vecs[0]

    scored: List[Tuple[float, sqlite3.Row]] = []
    for r in vec_rows:
        if not alpha_unlocked and str(r["category"] or "") in ALPHA_LOCKED_MEMORY_CATEGORIES:
            continue
        arr = np.frombuffer(r["vector_blob"], dtype=np.float32)
        if arr.size != q_vec.size:
            continue
        score = float(np.dot(q_vec, arr))
        if score >= min_score:
            scored.append((score, r))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    results: List[Dict[str, Any]] = []
    for score, r in scored[: max(1, int(limit))]:
        item = _row_to_memory(r)
        item["semantic_score"] = round(score, 4)
        results.append(item)
    return results


def find_distant_memory_pairs(
    conn: sqlite3.Connection,
    *,
    limit: int = 3,
) -> List[Tuple[Dict[str, Any], Dict[str, Any], float]]:
    """Find cross-category or temporally distant semantic memory pairs for REM dreaming."""
    if not _table_exists(conn, "metis_memory_links"):
        return []
    rows = conn.execute(
        "SELECT src_id, dst_id, score FROM metis_memory_links ORDER BY score DESC LIMIT 40"
    ).fetchall()
    if not rows:
        return []
    pairs: List[Tuple[Dict[str, Any], Dict[str, Any], float]] = []
    for r in rows:
        a_row = conn.execute("SELECT * FROM metis_memories WHERE id = ? AND status = 'active'", (int(r["src_id"]),)).fetchone()
        b_row = conn.execute("SELECT * FROM metis_memories WHERE id = ? AND status = 'active'", (int(r["dst_id"]),)).fetchone()
        if not a_row or not b_row:
            continue
        a = _row_to_memory(a_row)
        b = _row_to_memory(b_row)
        if a["category"] != b["category"] or abs(a["id"] - b["id"]) >= 3:
            pairs.append((a, b, float(r["score"])))
        if len(pairs) >= limit:
            break
    return pairs
