from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, Optional

from ...core.llm import DEFAULT_GEMINI_MODEL, _str_list, call_gemini_json, require_gemini_key
from .schema import get_league_settings
from .valuation import compute_roto_valuations


def get_cached_player_scout(conn: sqlite3.Connection, player_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json FROM baseball_ai_cache WHERE cache_key = ?",
        (f"scout:{player_id}",),
    ).fetchone()
    if not row:
        return None
    try:
        data = json.loads(row["payload_json"])
        data["cached"] = True
        return data
    except Exception:
        return None


def generate_player_scout(
    conn: sqlite3.Connection,
    player_id: int,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    if not force_refresh:
        cached = get_cached_player_scout(conn, player_id)
        if cached:
            return cached

    api_key = require_gemini_key(conn)
    settings = get_league_settings(conn)
    valuations = compute_roto_valuations(conn, source="consensus")
    player_row = next((p for p in valuations["players"] if p["player_id"] == player_id), None)

    p_db = conn.execute("SELECT * FROM baseball_players WHERE id = ?", (player_id,)).fetchone()
    if not p_db:
        raise ValueError(f"Player {player_id} not found.")

    stats_rows = conn.execute(
        "SELECT * FROM baseball_season_stats WHERE player_id = ? ORDER BY season DESC LIMIT 1",
        (player_id,),
    ).fetchall()
    proj_rows = conn.execute(
        "SELECT * FROM baseball_projections WHERE player_id = ? ORDER BY season DESC, system_name ASC",
        (player_id,),
    ).fetchall()

    context = {
        "league": {
            "name": settings["name"],
            "num_teams": settings["num_teams"],
            "budget": settings["budget"],
            "hitting_categories": settings["hitting_categories"],
            "pitching_categories": settings["pitching_categories"],
        },
        "player": {
            "name": p_db["name"],
            "team": p_db["team"],
            "positions": p_db["positions"],
            "player_type": p_db["player_type"],
            "age": p_db["age"],
            "adp": p_db["adp"],
        },
        "consensus_valuation": player_row,
        "latest_season_stats": dict(stats_rows[0]) if stats_rows else None,
        "projections": [dict(r) for r in proj_rows],
    }

    prompt = (
        "You are an expert Fantasy Baseball Rotisserie (Roto) draft analyst.\n"
        "Analyze the player's consensus projections, Roto category dollar values, ADP surplus, and Statcast expected metrics below.\n"
        "Respond strictly with valid JSON matching this schema:\n"
        "{\n"
        '  "headline": "Concise 8-12 word scouting takeaway",\n'
        '  "draft_verdict": "Target" | "Fair Value" | "Fade" | "Sleeper",\n'
        '  "fair_auction_range": "$X - $Y",\n'
        '  "summary": "2-3 sentence Roto draft evaluation referencing concrete categories and Statcast context.",\n'
        '  "strengths": ["2-3 bullet points"],\n'
        '  "risks": ["2-3 bullet points"],\n'
        '  "statcast_takeaway": "1-2 sentences comparing actual vs expected Statcast profile (or projection consensus if Statcast absent).",\n'
        '  "draft_strategy": "Concrete draft/auction action plan (round/price discipline & roster construction fit)."\n'
        "}\n\n"
        f"DATA:\n{json.dumps(context, default=str)[:9000]}"
    )

    raw = call_gemini_json(api_key, prompt, temperature=0.25, timeout=45)
    verdict = str(raw.get("draft_verdict") or "Fair Value").strip()
    if verdict not in ("Target", "Fair Value", "Fade", "Sleeper"):
        verdict = "Fair Value"

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "player_id": player_id,
        "name": p_db["name"],
        "headline": str(raw.get("headline") or f"{p_db['name']} Preseason Roto Outlook"),
        "draft_verdict": verdict,
        "fair_auction_range": str(raw.get("fair_auction_range") or (f"${max(1, round((player_row['dollars'] if player_row else 5) - 3))} - ${max(2, round((player_row['dollars'] if player_row else 5) + 3))}")),
        "summary": str(raw.get("summary") or ""),
        "strengths": _str_list(raw.get("strengths"), limit=4),
        "risks": _str_list(raw.get("risks"), limit=4),
        "statcast_takeaway": str(raw.get("statcast_takeaway") or ""),
        "draft_strategy": str(raw.get("draft_strategy") or ""),
        "model_used": DEFAULT_GEMINI_MODEL,
        "cached": False,
        "generated_at": now_iso,
    }

    conn.execute(
        """
        INSERT INTO baseball_ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (f"scout:{player_id}", json.dumps(payload), DEFAULT_GEMINI_MODEL, now_iso),
    )
    conn.commit()
    return payload
