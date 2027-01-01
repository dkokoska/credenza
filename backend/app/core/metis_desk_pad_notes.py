"""Persistent named snapshots (Saved Notes) for the Metis Desk Pad."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

_LEADING_MD_RE = re.compile(r"^(?:#{1,6}\s+|[-*•]\s+\[[ xX]\]\s+|[-*•]\s+|>\s+|\d+[.)]\s+)+")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_desk_pad_notes_schema(conn: sqlite3.Connection) -> None:
    """Create the metis_desk_pad_notes table and index if missing."""
    from .database import table_exists

    if table_exists(conn, "metis_desk_pad_notes"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_desk_pad_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_desk_pad_notes_updated "
        "ON metis_desk_pad_notes(updated_at DESC, id DESC)"
    )


def _derive_title(title: str, content: str) -> str:
    clean = (title or "").strip()
    if clean:
        return clean[:120]
    for raw_line in (content or "").splitlines():
        line = _LEADING_MD_RE.sub("", raw_line.strip()).strip()
        if line:
            return line[:72]
    return "Desk Pad Note"


def _row_to_note(row: sqlite3.Row) -> Dict[str, Any]:
    content = str(row["content"] or "")
    return {
        "id": int(row["id"]),
        "title": str(row["title"] or "Desk Pad Note"),
        "content": content,
        "char_count": len(content),
        "line_count": len(content.splitlines()) if content else 0,
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }


def save_desk_pad_note(
    conn: sqlite3.Connection,
    *,
    title: str = "",
    content: str = "",
    note_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Create a new Desk Pad note snapshot or update an existing one."""
    init_desk_pad_notes_schema(conn)
    text = str(content or "")
    if not text.strip():
        raise ValueError("Note content cannot be empty.")
    final_title = _derive_title(title, text)
    now = _utc_now_iso()

    if note_id is not None:
        existing = conn.execute(
            "SELECT id FROM metis_desk_pad_notes WHERE id = ?",
            (int(note_id),),
        ).fetchone()
        if existing is not None:
            conn.execute(
                """
                UPDATE metis_desk_pad_notes
                SET title = ?, content = ?, updated_at = ?
                WHERE id = ?
                """,
                (final_title, text, now, int(note_id)),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM metis_desk_pad_notes WHERE id = ?",
                (int(note_id),),
            ).fetchone()
            return _row_to_note(row)

    cur = conn.execute(
        """
        INSERT INTO metis_desk_pad_notes (title, content, created_at, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        (final_title, text, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM metis_desk_pad_notes WHERE id = ?",
        (int(cur.lastrowid),),
    ).fetchone()
    return _row_to_note(row)


def list_desk_pad_notes(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    limit: int = 40,
) -> List[Dict[str, Any]]:
    """List saved Desk Pad notes, optionally filtered by substring query."""
    init_desk_pad_notes_schema(conn)
    lim = max(1, min(200, int(limit or 40)))
    q = (query or "").strip()
    if q:
        like = f"%{q}%"
        rows = conn.execute(
            """
            SELECT * FROM metis_desk_pad_notes
            WHERE title LIKE ? COLLATE NOCASE OR content LIKE ? COLLATE NOCASE
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (like, like, lim),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM metis_desk_pad_notes
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (lim,),
        ).fetchall()
    return [_row_to_note(r) for r in rows]


def get_desk_pad_note(
    conn: sqlite3.Connection,
    note_id: int,
) -> Optional[Dict[str, Any]]:
    """Return a single saved Desk Pad note by ID, or None if missing."""
    init_desk_pad_notes_schema(conn)
    row = conn.execute(
        "SELECT * FROM metis_desk_pad_notes WHERE id = ?",
        (int(note_id),),
    ).fetchone()
    return _row_to_note(row) if row is not None else None


def delete_desk_pad_note(conn: sqlite3.Connection, note_id: int) -> bool:
    """Delete a saved Desk Pad note by ID. Returns True if a row was deleted."""
    init_desk_pad_notes_schema(conn)
    cur = conn.execute(
        "DELETE FROM metis_desk_pad_notes WHERE id = ?",
        (int(note_id),),
    )
    conn.commit()
    return cur.rowcount > 0
