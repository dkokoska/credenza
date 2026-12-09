from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import sqlite3
import threading
from typing import Any, Dict, List, Optional

from ...core.database import get_connection

GAMES_DB_PATH = Path(__file__).resolve().parent.parent.parent.parent / "games.db"

_GAMES_SCHEMA_LOCK = threading.Lock()
_GAMES_INITIALIZED_PATHS: set[str] = set()


def get_games_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target = db_path or GAMES_DB_PATH
    resolved = str(Path(target).resolve())
    if resolved not in _GAMES_INITIALIZED_PATHS:
        init_games_db(target)
    return get_connection(target)


def init_games_db(db_path: Optional[Path] = None) -> None:
    target = db_path or GAMES_DB_PATH
    resolved = str(Path(target).resolve())
    with _GAMES_SCHEMA_LOCK:
        conn = get_connection(target)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS game_rooms (
                    room_code TEXT PRIMARY KEY,
                    game_type TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'coop',
                    title TEXT NOT NULL DEFAULT '',
                    difficulty TEXT NOT NULL DEFAULT 'medium',
                    status TEXT NOT NULL DEFAULT 'active',
                    players_json TEXT NOT NULL DEFAULT '[]',
                    puzzle_json TEXT NOT NULL DEFAULT '{}',
                    state_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS game_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_code TEXT NOT NULL DEFAULT '',
                    game_type TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'coop',
                    title TEXT NOT NULL DEFAULT '',
                    difficulty TEXT NOT NULL DEFAULT 'medium',
                    outcome TEXT NOT NULL DEFAULT '',
                    winner_name TEXT NOT NULL DEFAULT '',
                    scores_json TEXT NOT NULL DEFAULT '{}',
                    duration_seconds INTEGER NOT NULL DEFAULT 0,
                    completed_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS custom_puzzles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_type TEXT NOT NULL,
                    theme TEXT NOT NULL,
                    title TEXT NOT NULL,
                    puzzle_json TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'gemini',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_game_rooms_updated ON game_rooms(updated_at DESC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_game_history_completed ON game_history(completed_at DESC)"
            )
            conn.commit()
            _GAMES_INITIALIZED_PATHS.add(resolved)
        finally:
            conn.close()


def detect_lan_ip() -> str:
    """Best-effort local Wi-Fi/LAN IPv4 address for sharing join URLs with phones."""
    sock: Optional[socket.socket] = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.4)
        sock.connect(("8.8.8.8", 80))
        ip = str(sock.getsockname()[0] or "").strip()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            candidate = str(info[4][0] or "").strip()
            if candidate and not candidate.startswith("127.") and not candidate.startswith("169.254."):
                return candidate
    except Exception:
        pass
    return "127.0.0.1"


def _row_to_room(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "room_code": str(row["room_code"]),
        "game_type": str(row["game_type"]),
        "mode": str(row["mode"]),
        "title": str(row["title"] or ""),
        "difficulty": str(row["difficulty"] or "medium"),
        "status": str(row["status"] or "active"),
        "players": json.loads(row["players_json"] or "[]"),
        "puzzle": json.loads(row["puzzle_json"] or "{}"),
        "state": json.loads(row["state_json"] or "{}"),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def save_room(conn: sqlite3.Connection, room: Dict[str, Any]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    created_at = room.get("created_at") or now
    updated_at = room.get("updated_at") or now
    conn.execute(
        """
        INSERT INTO game_rooms (
            room_code, game_type, mode, title, difficulty, status,
            players_json, puzzle_json, state_json, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(room_code) DO UPDATE SET
            game_type = excluded.game_type,
            mode = excluded.mode,
            title = excluded.title,
            difficulty = excluded.difficulty,
            status = excluded.status,
            players_json = excluded.players_json,
            puzzle_json = excluded.puzzle_json,
            state_json = excluded.state_json,
            updated_at = excluded.updated_at
        """,
        (
            str(room["room_code"]).upper(),
            str(room["game_type"]),
            str(room.get("mode") or "coop"),
            str(room.get("title") or ""),
            str(room.get("difficulty") or "medium"),
            str(room.get("status") or "active"),
            json.dumps(room.get("players") or []),
            json.dumps(room.get("puzzle") or {}),
            json.dumps(room.get("state") or {}),
            str(created_at),
            str(updated_at),
        ),
    )
    conn.commit()


def load_room(conn: sqlite3.Connection, room_code: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM game_rooms WHERE room_code = ?",
        (str(room_code or "").strip().upper(),),
    ).fetchone()
    if row is None:
        return None
    return _row_to_room(row)


def list_active_rooms(
    conn: sqlite3.Connection,
    limit: int = 30,
    include_completed: bool = False,
) -> List[Dict[str, Any]]:
    if include_completed:
        rows = conn.execute(
            "SELECT * FROM game_rooms ORDER BY updated_at DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM game_rooms WHERE status = 'active' ORDER BY updated_at DESC LIMIT ?",
            (max(1, min(100, int(limit))),),
        ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        players = json.loads(r["players_json"] or "[]")
        out.append(
            {
                "room_code": str(r["room_code"]),
                "game_type": str(r["game_type"]),
                "mode": str(r["mode"]),
                "title": str(r["title"] or ""),
                "difficulty": str(r["difficulty"] or "medium"),
                "status": str(r["status"] or "active"),
                "player_count": len(players),
                "players": [
                    {
                        "id": str(p.get("id") or ""),
                        "name": str(p.get("name") or "Player"),
                        "color": str(p.get("color") or "emerald"),
                        "connected": bool(p.get("connected", False)),
                    }
                    for p in players
                ],
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
            }
        )
    return out


def delete_room(conn: sqlite3.Connection, room_code: str) -> bool:
    cur = conn.execute(
        "DELETE FROM game_rooms WHERE room_code = ?",
        (str(room_code or "").strip().upper(),),
    )
    conn.commit()
    return cur.rowcount > 0


def delete_game_history_entry(conn: sqlite3.Connection, history_id: int) -> bool:
    cur = conn.execute(
        "DELETE FROM game_history WHERE id = ?",
        (int(history_id),),
    )
    conn.commit()
    return cur.rowcount > 0


def record_game_history(
    conn: sqlite3.Connection,
    room_code: str,
    game_type: str,
    mode: str,
    title: str,
    difficulty: str,
    outcome: str,
    winner_name: str,
    scores: Dict[str, Any],
    duration_seconds: int = 0,
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO game_history (
            room_code, game_type, mode, title, difficulty, outcome,
            winner_name, scores_json, duration_seconds, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(room_code or "").upper(),
            str(game_type),
            str(mode or "coop"),
            str(title or ""),
            str(difficulty or "medium"),
            str(outcome or "completed"),
            str(winner_name or ""),
            json.dumps(scores or {}),
            max(0, int(duration_seconds or 0)),
            now,
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def list_game_history(conn: sqlite3.Connection, limit: int = 40) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM game_history ORDER BY id DESC LIMIT ?",
        (max(1, min(100, int(limit))),),
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "room_code": str(r["room_code"]),
            "game_type": str(r["game_type"]),
            "mode": str(r["mode"]),
            "title": str(r["title"]),
            "difficulty": str(r["difficulty"]),
            "outcome": str(r["outcome"]),
            "winner_name": str(r["winner_name"]),
            "scores": json.loads(r["scores_json"] or "{}"),
            "duration_seconds": int(r["duration_seconds"] or 0),
            "completed_at": str(r["completed_at"]),
        }
        for r in rows
    ]


def get_scoreboard_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
    rows = conn.execute("SELECT * FROM game_history ORDER BY id DESC").fetchall()
    wins_by_player: Dict[str, int] = {}
    games_by_type: Dict[str, int] = {}
    coop_wins = 0
    ties = 0
    for r in rows:
        gt = str(r["game_type"])
        games_by_type[gt] = games_by_type.get(gt, 0) + 1
        outcome = str(r["outcome"] or "").strip()
        winner = str(r["winner_name"] or "").strip()
        if outcome in ("won", "coop_win") and str(r["mode"]) == "coop":
            coop_wins += 1
        elif outcome == "tie" or winner.lower() == "tie":
            ties += 1
        elif winner:
            wins_by_player[winner] = wins_by_player.get(winner, 0) + 1
    return {
        "total_games": len(rows),
        "coop_wins": coop_wins,
        "ties": ties,
        "wins_by_player": wins_by_player,
        "games_by_type": games_by_type,
    }


def save_custom_puzzle(
    conn: sqlite3.Connection,
    game_type: str,
    theme: str,
    title: str,
    puzzle: Dict[str, Any],
    source: str = "gemini",
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO custom_puzzles (game_type, theme, title, puzzle_json, source, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (str(game_type), str(theme), str(title), json.dumps(puzzle), str(source), now),
    )
    conn.commit()
    pid = int(cur.lastrowid or 0)
    return {
        "id": pid,
        "game_type": str(game_type),
        "theme": str(theme),
        "title": str(title),
        "puzzle": puzzle,
        "source": str(source),
        "created_at": now,
    }


def list_custom_puzzles(conn: sqlite3.Connection, game_type: Optional[str] = None) -> List[Dict[str, Any]]:
    if game_type:
        rows = conn.execute(
            "SELECT * FROM custom_puzzles WHERE game_type = ? ORDER BY id DESC LIMIT 50",
            (str(game_type),),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM custom_puzzles ORDER BY id DESC LIMIT 50"
        ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "game_type": str(r["game_type"]),
            "theme": str(r["theme"]),
            "title": str(r["title"]),
            "source": str(r["source"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def get_custom_puzzle(conn: sqlite3.Connection, puzzle_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM custom_puzzles WHERE id = ?",
        (int(puzzle_id),),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": int(row["id"]),
        "game_type": str(row["game_type"]),
        "theme": str(row["theme"]),
        "title": str(row["title"]),
        "puzzle": json.loads(row["puzzle_json"] or "{}"),
        "source": str(row["source"]),
        "created_at": str(row["created_at"]),
    }


def delete_custom_puzzle(conn: sqlite3.Connection, puzzle_id: int) -> bool:
    cur = conn.execute("DELETE FROM custom_puzzles WHERE id = ?", (int(puzzle_id),))
    conn.commit()
    return cur.rowcount > 0
