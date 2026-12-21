from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)
from .db import _seed_game_pack, get_workspace


def generate_game_companion_pack(
    core_conn: sqlite3.Connection,
    sq_conn: sqlite3.Connection,
    game_name: str,
    genre: str = "",
    focus_notes: str = "",
    guide_url: str = "",
    local_only: bool = False,
) -> Dict[str, Any]:
    clean_name = (game_name or "").strip()
    if not clean_name:
        raise ValueError("Game name is required.")

    api_key = "" if local_only else require_gemini_key(core_conn, app_id="sidequest")
    genre_hint = (genre or "").strip() or "Open-World Survival / RPG"
    notes_hint = (focus_notes or "").strip()
    guide_context = ""
    guide_source_label = ""
    clean_guide_url = (guide_url or "").strip()
    if clean_guide_url:
        from ...core.firecrawl_client import deep_read_url

        try:
            scraped = deep_read_url(core_conn, clean_guide_url, max_chars=6500)
            guide_title = str(scraped.get("title") or "").strip()
            guide_md = str(scraped.get("markdown") or "").strip()
            if guide_md:
                guide_source_label = f"{guide_title or clean_guide_url} ({scraped.get('source', 'web')})"
                guide_context = (
                    f"Reference Guide / Wiki Excerpt (ground pins, recipes, tech nodes, and quests in this when relevant):\n"
                    f"Title: {guide_title}\n"
                    f"URL: {scraped['url']}\n"
                    f"{guide_md}\n\n"
                )
        except Exception as exc:
            raise ValueError(f"Could not scrape guide URL: {exc}") from exc

    prompt = (
        f"Build a structured game companion dataset for '{clean_name}' (Genre: {genre_hint}).\n"
        + (f"Player Focus Notes: {notes_hint}\n" if notes_hint else "")
        + guide_context
        + "Use a top-down 0..1000 x 0..1000 map coordinate space (500,500 center; lower y = North).\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "world_name": world or map name (string)\n'
        '- "genre": concise genre label (string)\n'
        '- "base_x": number 200..800 for recommended starter base\n'
        '- "base_y": number 200..800\n'
        '- "base_label": name of starter base area\n'
        '- "regions": array of 4 to 6 major region names\n'
        '- "stages": array of 4 objects [{"step": 1, "title": "...", "summary": "...", "focus_categories": ["..."]}]\n'
        '- "pins": array of 14 to 18 map markers, each {"title", "group_name" (e.g. "Settlements & POIs", "Ore & Mining", "Farming & Herbs", "Enemy Camps", "Traders & NPCs"), "category", "region", "x" (100..900), "y" (100..900), "description", "difficulty"}\n'
        '- "recipes": array of 8 to 10 crafting/upgrade recipes, each {"name", "category", "station", "skill_req", "output_qty": 1, "craft_time_sec": 15, "ingredients": [{"item_name": "...", "qty": 2}], "gather_sources": ["..."]}\n'
        '- "tech_nodes": array of 10 to 12 progression/building/gear unlock nodes, each {"name", "tier" (e.g. "Tier 1", "Tier 2", "Tier 3"), "category" (e.g. "Buildings", "Weapons", "Armor", "Tools", "Materials"), "prereq", "materials_required": true, "material_summary", "description"}\n'
        '- "quests": array of 8 to 10 key main & side quests, each {"title", "quest_type": "main" or "side", "act_or_group", "region", "giver", "prereq", "rewards", "steps": ["step 1", "step 2"]}\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(core_conn, prompt, temperature=0.3, timeout=150)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.3, timeout=120)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    pack = {
        "name": clean_name,
        "world_name": str(parsed.get("world_name") or f"{clean_name} World").strip()[:100],
        "genre": str(parsed.get("genre") or genre_hint).strip()[:80],
        "accent": "amber",
        "map_mode": "grid",
        "map_image_url": "",
        "base_x": float(parsed.get("base_x") if parsed.get("base_x") is not None else 500.0),
        "base_y": float(parsed.get("base_y") if parsed.get("base_y") is not None else 500.0),
        "base_label": str(parsed.get("base_label") or "Starter Base").strip()[:80],
        "regions": _str_list(parsed.get("regions"), 8) or ["Starter Valley", "Frontier", "Highlands"],
        "stages": parsed.get("stages") if isinstance(parsed.get("stages"), list) else [],
        "pins": parsed.get("pins") if isinstance(parsed.get("pins"), list) else [],
        "recipes": parsed.get("recipes") if isinstance(parsed.get("recipes"), list) else [],
        "tech_nodes": parsed.get("tech_nodes") if isinstance(parsed.get("tech_nodes"), list) else [],
        "quests": parsed.get("quests") if isinstance(parsed.get("quests"), list) else [],
        "journal": [
            {
                "title": f"{clean_name} Companion Initialized",
                "body": (
                    f"Auto-generated map pins, crafting recipes, tech nodes, and quests via {actual_model}."
                    + (f" Grounded in guide: {guide_source_label}." if guide_source_label else "")
                ),
                "tags": ["ai-pack"],
            }
        ],
    }

    game_id = _seed_game_pack(sq_conn, pack, commit=True)
    ws = get_workspace(sq_conn, game_id)
    return {
        "game_id": game_id,
        "model_used": actual_model,
        "workspace": ws,
    }


def ask_sidequest_copilot(
    core_conn: sqlite3.Connection,
    sq_conn: sqlite3.Connection,
    game_id: str,
    question: str,
    spoiler_free: bool = True,
    local_only: bool = False,
) -> Dict[str, Any]:
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Question is required.")

    ws = get_workspace(sq_conn, game_id)
    api_key = "" if local_only else require_gemini_key(core_conn, app_id="sidequest")

    words = [w.strip("?,!.()[]{}\"'").lower() for w in clean_q.split() if len(w.strip("?,!.")) >= 3]
    matched_pins = [
        {
            "title": p.title,
            "category": p.category,
            "region": p.region,
            "coords": [round(p.x, 1), round(p.y, 1)],
            "difficulty": p.difficulty,
            "found": p.found,
        }
        for p in ws.pins
        if any(w in p.title.lower() or w in p.category.lower() or w in p.region.lower() for w in words)
    ][:10]

    matched_recipes = [
        {
            "name": r.name,
            "station": r.station,
            "skill_req": r.skill_req,
            "ingredients": [{"item": i.item_name, "qty": i.qty} for i in r.ingredients],
            "sources": r.gather_sources,
        }
        for r in ws.recipes
        if any(w in r.name.lower() or w in r.station.lower() for w in words)
    ][:8]

    active_quests = [q.title for q in ws.quests if q.status == "active"][:8]
    unlocked_tech = [t.name for t in ws.tech_nodes if t.unlocked][:10]
    latest_journal = (
        {"title": ws.journal[0].title, "body": ws.journal[0].body[:300]}
        if ws.journal
        else None
    )

    context = {
        "game": ws.game.name,
        "world": ws.game.world_name,
        "base": {"label": ws.game.base_label, "x": ws.game.base_x, "y": ws.game.base_y},
        "stage": ws.game.active_stage,
        "active_quests": active_quests,
        "unlocked_tech_sample": unlocked_tech,
        "shopping_list": [f"{s.item_name} x{s.quantity}" for s in ws.shopping_list if not s.completed][:8],
        "latest_journal": latest_journal,
        "matching_pins": matched_pins,
        "matching_recipes": matched_recipes,
    }

    spoiler_rule = (
        "STRICT SPOILER-FREE MODE: Give progressive, spoiler-safe hints (regions, preparation tips, prerequisite hints, "
        "and next gentle steps) WITHOUT spoiling late-game story twists, final bosses, or hidden endings.\n"
        if spoiler_free
        else "FULL WALKTHROUGH MODE: Provide direct, concrete step-by-step instructions, coordinates, and combat/build specifics.\n"
    )

    prompt = (
        f"You are Sidequest's expert co-op companion for {ws.game.name} ({ws.game.world_name}).\n"
        + spoiler_rule
        + f"Player Context:\n{json.dumps(context, default=str)}\n\n"
        f"Player Question: {clean_q}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "answer": concise, clear 2-4 sentence answer\n'
        '- "hints": array of 2-4 actionable bullet tips\n'
        '- "related_pins": array of exact map pin titles relevant to this answer (0-5 items)\n'
        '- "related_recipes": array of exact craftable item names relevant to this answer (0-5 items)\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(core_conn, prompt, temperature=0.25, timeout=120)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.25, timeout=90)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL

    return {
        "answer": str(parsed.get("answer") or "").strip(),
        "hints": _str_list(parsed.get("hints"), 5),
        "related_pins": _str_list(parsed.get("related_pins"), 6),
        "related_recipes": _str_list(parsed.get("related_recipes"), 6),
        "spoiler_free": bool(spoiler_free),
        "model_used": actual_model,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
