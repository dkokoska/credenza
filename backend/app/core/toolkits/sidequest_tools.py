from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from ...apps.sidequest.db import (
    add_journal_entry as sq_add_journal_entry,
    compute_crafting_plan as sq_compute_crafting_plan,
    create_pin as sq_create_pin,
    find_nearest_resources as sq_find_nearest_resources,
    get_sidequest_connection,
    get_workspace as sq_get_workspace,
    list_games as sq_list_games,
)
from ..agent_runtime import SamplePromptSpec, add_action_card

SIDEQUEST_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_sidequest_games",
        "description": "List all game companions saved in Sidequest (including Bellwright) with pin, recipe, tech, and quest counts.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "inspect_game_workspace",
        "description": "Inspect the active game's base coordinates, progression stage, active/completed quests, shopping list, and recent journal entries.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (e.g. 'bellwright'). Defaults to active/first game."},
            },
        },
    },
    {
        "name": "find_nearest_game_resources",
        "description": "Compute nearest map nodes, distances, and 8-point compass directions from a base location for requested resource categories.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "categories": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Resource categories to search, e.g. ['Copper Ore', 'Tin Ore', 'Flax Plants'].",
                },
                "base_x": {"type": "NUMBER", "description": "Optional base X coordinate (0-1000). Uses saved base if omitted."},
                "base_y": {"type": "NUMBER", "description": "Optional base Y coordinate (0-1000). Uses saved base if omitted."},
                "radius": {"type": "NUMBER", "description": "Map-unit radius (default 250)."},
            },
        },
    },
    {
        "name": "calculate_crafting_tree",
        "description": "Compute recursive raw materials, crafting steps, stations required, and craft time for any recipe.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "recipe_name_or_id": {"type": "STRING", "description": "Recipe name or ID, e.g. 'Brigandine Armor' or 'Bronze Pickaxe'."},
                "quantity": {"type": "INTEGER", "description": "Quantity to craft (default 1)."},
            },
            "required": ["recipe_name_or_id"],
        },
    },
    {
        "name": "add_sidequest_pin",
        "description": "Add a custom map pin/marker to a game world map.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "title": {"type": "STRING", "description": "Marker title."},
                "category": {"type": "STRING", "description": "Category e.g. 'Copper Ore', 'Bandit Camp', 'Village', 'Shrine'."},
                "group_name": {"type": "STRING", "description": "Group name e.g. 'Ore & Mining', 'Settlements & POIs'."},
                "region": {"type": "STRING", "description": "Optional region name."},
                "x": {"type": "NUMBER", "description": "X coordinate 0-1000."},
                "y": {"type": "NUMBER", "description": "Y coordinate 0-1000."},
                "description": {"type": "STRING", "description": "Notes or details."},
            },
            "required": ["title", "x", "y"],
        },
    },
    {
        "name": "log_sidequest_journal_note",
        "description": "Save a timestamped 'Where I Left Off' playthrough note into the game's journal.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "game_id": {"type": "STRING", "description": "Game slug/id (default 'bellwright')."},
                "title": {"type": "STRING", "description": "Short session headline."},
                "body": {"type": "STRING", "description": "Progress notes and next goals."},
            },
            "required": ["title", "body"],
        },
    },
]

SIDEQUEST_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="sq_base_scouting",
        tag="Resource Finder",
        level="Beginner",
        title="Best Copper, Tin & Flax Near My Base",
        what_you_learn="Calculates exact map distances and compass headings from your current base.",
        prompt="Inspect my active Bellwright workspace and find the nearest Copper Ore, Tin Ore, and Flax Plants within 300 units of my base.",
    ),
    SamplePromptSpec(
        id="sq_craft_bom",
        tag="Crafting BOM",
        level="Intermediate",
        title="Full Materials Tree for Brigandine Armor",
        what_you_learn="Expands multi-tier ingots, leather, cloth, rivets, and craft stations.",
        prompt="Calculate the full recursive crafting plan and raw materials needed for 2x Brigandine Armor in Bellwright.",
    ),
    SamplePromptSpec(
        id="sq_quest_next",
        tag="Progression",
        level="Beginner",
        title="What Should I Tackle Next?",
        what_you_learn="Reviews your stage, incomplete quests, and latest journal note without spoilers.",
        prompt="Review my current quests, tech unlocks, and latest journal note in my active game and suggest my top 3 spoiler-free next objectives.",
    ),
    SamplePromptSpec(
        id="sq_log_session",
        tag="Journal",
        level="Fast Action",
        title="Log Where I Left Off Tonight",
        what_you_learn="Persists a clean playthrough bookmark into your SQLite journal.",
        prompt="Check my active game and save a concise journal entry titled 'End of Session Wrap-Up' summarizing my current base and open quests.",
    ),
    SamplePromptSpec(
        id="sq_pin_mark",
        tag="Cartography",
        level="Mutating",
        title="Pin a Newly Discovered Outpost",
        what_you_learn="Adds a persistent custom marker directly onto the interactive world map.",
        prompt="Add a custom Point of Interest pin on the Bellwright map at (490, 560) titled 'Forward Lumber Stash' in Lowlands.",
    ),
    SamplePromptSpec(
        id="sq_liberation_prep",
        tag="Strategy",
        level="Advanced",
        title="Village Liberation Readiness Audit",
        what_you_learn="Cross-checks Age 2/3 tech unlocks against equipment recipes and camp threats.",
        prompt="Check my tech unlocks and crafting recipes for Bellwright and tell me what gear & stations I still need before liberating a village.",
    ),
]


def _exec_sidequest_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    sq_conn = get_sidequest_connection()
    try:
        if fn == "list_sidequest_games":
            games = sq_list_games(sq_conn)
            for g in games[:4]:
                add_action_card(
                    cards,
                    {
                        "id": f"sq-game-{g.id}",
                        "title": g.name,
                        "subtitle": f"{g.world_name} · {g.pin_count} pins · {g.recipe_count} recipes",
                        "badge": f"Stage {g.active_stage}",
                        "meta": f"{g.quest_done}/{g.quest_total} quests",
                        "action_hash": "#/sidequest/hub",
                    },
                )
            return {"count": len(games), "games": [g.model_dump() for g in games]}, f"Listed {len(games)} Sidequest games"

        gid = str(args.get("game_id") or "bellwright").strip() or "bellwright"

        if fn == "inspect_game_workspace":
            ws = sq_get_workspace(sq_conn, game_id=gid)
            g = ws.game
            active_q = [q.title for q in ws.quests if q.status == "active"][:6]
            open_q = [q.title for q in ws.quests if q.status == "not_started"][:6]
            add_action_card(
                cards,
                {
                    "id": f"sq-ws-{g.id}",
                    "title": f"{g.name} ({g.world_name})",
                    "subtitle": f"Base: {g.base_label} ({round(g.base_x)}, {round(g.base_y)})",
                    "badge": f"Stage {g.active_stage}",
                    "meta": f"{g.found_count}/{g.pin_count} pins · {g.tech_unlocked}/{g.tech_total} tech",
                    "action_hash": "#/sidequest/map",
                },
            )
            return {
                "game": g.model_dump(),
                "active_quests": active_q,
                "next_not_started_quests": open_q,
                "unlocked_tech": [t.name for t in ws.tech_nodes if t.unlocked],
                "shopping_list": [s.model_dump() for s in ws.shopping_list if not s.completed],
                "latest_journal": [j.model_dump() for j in ws.journal[:3]],
            }, f"Inspected {g.name}"

        if fn == "find_nearest_game_resources":
            ws = sq_get_workspace(sq_conn, game_id=gid)
            bx = float(args["base_x"]) if args.get("base_x") is not None else ws.game.base_x
            by = float(args["base_y"]) if args.get("base_y") is not None else ws.game.base_y
            cats = [str(c) for c in (args.get("categories") or []) if str(c).strip()]
            radius = float(args.get("radius") or 250.0)
            res = sq_find_nearest_resources(sq_conn, gid, bx, by, cats, radius=radius)
            for grp in res.groups[:4]:
                if grp.nearest:
                    top = grp.nearest[0]
                    add_action_card(
                        cards,
                        {
                            "id": f"sq-res-{grp.category}",
                            "title": f"{grp.category}: {top.title}",
                            "subtitle": f"{top.distance} units {top.direction} · {top.region}",
                            "badge": f"{grp.within_radius_count} in radius",
                            "meta": f"Total nodes: {grp.total_count}",
                            "action_hash": "#/sidequest/map",
                        },
                    )
            return res.model_dump(), f"Found nearest nodes across {len(res.groups)} categories"

        if fn == "calculate_crafting_tree":
            target = str(args.get("recipe_name_or_id") or "").strip()
            qty = max(1, min(999, int(args.get("quantity") or 1)))
            plan = sq_compute_crafting_plan(sq_conn, gid, target, quantity=qty)
            add_action_card(
                cards,
                {
                    "id": f"sq-craft-{plan.recipe.id}",
                    "title": f"{plan.recipe.name} x{qty}",
                    "subtitle": f"{len(plan.raw_materials)} raw mats · {len(plan.steps)} steps",
                    "badge": f"{plan.total_time_sec}s",
                    "meta": ", ".join(plan.stations_needed) or plan.recipe.station,
                    "action_hash": "#/sidequest/crafting",
                },
            )
            return plan.model_dump(), f"Computed crafting BOM for {plan.recipe.name} x{qty}"

        if fn == "add_sidequest_pin":
            pin = sq_create_pin(
                sq_conn,
                gid,
                {
                    "title": args.get("title"),
                    "category": args.get("category") or "Point of Interest",
                    "group_name": args.get("group_name") or "Settlements & POIs",
                    "region": args.get("region") or "",
                    "x": float(args.get("x") or 500.0),
                    "y": float(args.get("y") or 500.0),
                    "description": args.get("description") or "",
                },
            )
            add_action_card(
                cards,
                {
                    "id": f"sq-pin-{pin.id}",
                    "title": f"Pinned: {pin.title}",
                    "subtitle": f"{pin.category} at ({round(pin.x)}, {round(pin.y)})",
                    "badge": "Saved Pin",
                    "meta": pin.region or pin.group_name,
                    "action_hash": "#/sidequest/map",
                },
            )
            return pin.model_dump(), f"Added map pin '{pin.title}'"

        if fn == "log_sidequest_journal_note":
            entry = sq_add_journal_entry(
                sq_conn,
                gid,
                title=str(args.get("title") or "Session Note"),
                body=str(args.get("body") or ""),
                tags=["agent-log"],
            )
            add_action_card(
                cards,
                {
                    "id": f"sq-j-{entry.id}",
                    "title": f"Saved Journal: {entry.title}",
                    "subtitle": entry.body[:120],
                    "badge": "Journal",
                    "action_hash": "#/sidequest/quests",
                },
            )
            return entry.model_dump(), f"Logged journal note '{entry.title}'"

        raise ValueError(f"Unknown Sidequest tool '{fn}'")
    finally:
        sq_conn.close()
