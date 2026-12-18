from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Tuple

from ..agent_runtime import SamplePromptSpec, add_action_card

CHEF_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_chef_recipes",
        "description": "Search all 83,000+ indexed Chef recipes by keyword, on-hand ingredients (using Pantry Staples), cuisine, source domain, max minutes, max calories, or min protein.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {"type": "STRING", "description": "Optional search keyword, title, or dish."},
                "ingredients": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Optional on-hand ingredients to rank recipes across the full library.",
                },
                "cuisine": {"type": "STRING", "description": "Optional cuisine filter e.g. Italian, French, Asian."},
                "source_domain": {"type": "STRING", "description": "Optional source domain e.g. seriouseats.com, bbcgoodfood.com."},
                "scope": {"type": "STRING", "description": "'all', 'cookbook', or 'library'."},
                "max_minutes": {"type": "INTEGER", "description": "Optional max total minutes."},
                "max_calories": {"type": "INTEGER", "description": "Optional max calories per serving."},
                "min_protein": {"type": "INTEGER", "description": "Optional minimum protein grams per serving."},
                "favorite_only": {"type": "BOOLEAN", "description": "Only return favorite recipes."},
            },
        },
    },
    {
        "name": "build_zero_waste_meal_plan",
        "description": "Build a zero-waste multi-day dinner plan that shares perishable ingredients across days to reduce food waste, optionally saving it to the Meal Plan.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "start_date": {"type": "STRING", "description": "YYYY-MM-DD start date (defaults to next Monday or today)."},
                "days": {"type": "INTEGER", "description": "Number of dinners to plan (default 5, 1-14)."},
                "max_minutes": {"type": "INTEGER", "description": "Optional max total minutes per dinner."},
                "max_calories": {"type": "INTEGER", "description": "Optional max calories per serving."},
                "save_to_plan": {"type": "BOOLEAN", "description": "Set true to save the generated meals onto Chef's calendar."},
            },
        },
    },
    {
        "name": "get_chef_meal_plan",
        "description": "List Dinner Hopper candidates, pinned meals/prep reminders, and expiring Fridge & Pantry items in Chef.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "start_date": {"type": "STRING", "description": "Optional YYYY-MM-DD start date."},
                "end_date": {"type": "STRING", "description": "Optional YYYY-MM-DD end date."},
            },
        },
    },
    {
        "name": "manage_chef_groceries",
        "description": "Read or add items to Chef's aisle-grouped grocery list (with automatic unit & aisle normalization).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {"type": "STRING", "description": "'list' or 'add'."},
                "items": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Grocery item names to add when action='add'.",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "send_grocery_list_telegram",
        "description": "Send the current unchecked aisle-grouped Chef grocery list directly to Telegram via Metis.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
]

CHEF_PROMPTS: List[SamplePromptSpec] = [
    SamplePromptSpec(
        id="chef_weeknight",
        tag="What's For Dinner",
        level="4 Servings",
        title="Fast 30-Minute High-Protein Dinners",
        what_you_learn="Searches Vault recipes under 30 min using your high-end kitchen gear.",
        prompt="Find dinner recipes under 35 minutes and list any missing groceries I should add.",
    ),
    SamplePromptSpec(
        id="chef_grocery_sync",
        tag="Groceries",
        level="Telegram",
        title="Audit Week's Meal Plan & Grocery List",
        what_you_learn="Reviews planned dinners and formats unchecked items by grocery aisle.",
        prompt="Show what's on this week's meal plan and summarize what's still unchecked on my grocery list.",
    ),
]


def _exec_chef_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], str]:
    from ...apps.chef.db import (
        add_or_merge_grocery_item,
        create_meal_plan_entry,
        format_grocery_list_for_telegram,
        get_chef_connection,
        get_dinner_hopper,
        init_chef_db,
        list_grocery_items,
        list_meal_plan,
        list_pantry_items,
    )
    from ...apps.chef.search_engine import (
        build_zero_waste_week_plan,
        match_vault_recipes_indexed,
        search_recipes_indexed,
    )
    from ..metis_telegram import send_telegram_push

    init_chef_db()
    cconn = get_chef_connection()
    try:
        if fn == "search_chef_recipes":
            ings = [str(x).strip() for x in (args.get("ingredients") or []) if str(x).strip()]
            max_min = int(args["max_minutes"]) if args.get("max_minutes") is not None else None
            max_cal = int(args["max_calories"]) if args.get("max_calories") is not None else None
            min_prot = int(args["min_protein"]) if args.get("min_protein") is not None else None
            cuis = str(args.get("cuisine") or "")
            dom = str(args.get("source_domain") or "")
            scope = str(args.get("scope") or "all")

            if ings:
                res = match_vault_recipes_indexed(
                    cconn,
                    ingredients=ings,
                    mood=str(args.get("query") or ""),
                    max_minutes=max_min,
                    max_calories=max_cal,
                    min_protein=min_prot,
                    cuisine=cuis,
                    scope=scope,
                    use_pantry=True,
                    limit=12,
                )
                matches = res["matches"]
                for m in matches[:3]:
                    r = m["recipe"]
                    add_action_card(
                        cards,
                        {
                            "id": f"chef-recipe-{r['id']}",
                            "title": r["title"],
                            "subtitle": f"{m['match_pct']}% match · {r['total_minutes']} min · {r['calories'] or '—'} kcal/srv",
                            "badge": "Cook Mode",
                            "action_hash": f"#/chef/cook/{r['id']}",
                        },
                    )
                compact = [
                    {
                        "id": m["recipe"]["id"],
                        "title": m["recipe"]["title"],
                        "cuisine": m["recipe"]["cuisine"],
                        "source_domain": m["recipe"].get("source_domain") or "",
                        "total_minutes": m["recipe"]["total_minutes"],
                        "calories": m["recipe"]["calories"],
                        "protein_g": m["recipe"]["protein_g"],
                        "match_pct": m["match_pct"],
                        "matched_ingredients": m["matched_ingredients"],
                        "missing_ingredients": m["missing_ingredients"],
                    }
                    for m in matches
                ]
                return {
                    "count": len(compact),
                    "searched_count": res["searched_count"],
                    "recipes": compact,
                }, f"Matched {len(compact)} recipe(s) across {res['searched_count']:,}"

            recs = search_recipes_indexed(
                cconn,
                q=str(args.get("query") or ""),
                scope=scope,
                cuisine=cuis,
                source_domain=dom,
                favorite_only=bool(args.get("favorite_only", False)),
                max_minutes=max_min,
                max_calories=max_cal,
                min_protein=min_prot,
                limit=15,
            )
            for r in recs[:3]:
                add_action_card(
                    cards,
                    {
                        "id": f"chef-recipe-{r['id']}",
                        "title": r["title"],
                        "subtitle": f"{r['total_minutes']} min · {r['calories'] or '—'} kcal/srv · {r['cuisine'] or r['category']}",
                        "badge": "Cook Mode",
                        "action_hash": f"#/chef/cook/{r['id']}",
                    },
                )
            compact = [
                {
                    "id": r["id"],
                    "title": r["title"],
                    "cuisine": r["cuisine"],
                    "source_domain": r.get("source_domain") or "",
                    "total_minutes": r["total_minutes"],
                    "calories": r["calories"],
                    "protein_g": r["protein_g"],
                    "servings": r["servings"],
                    "ingredients": [ing["item"] for ing in r["ingredients"][:12]],
                }
                for r in recs
            ]
            return {"count": len(compact), "recipes": compact}, f"Found {len(compact)} recipe(s)"

        if fn == "build_zero_waste_meal_plan":
            start_dt = str(args.get("start_date") or "").strip()
            days_n = int(args.get("days") or 5)
            plan = build_zero_waste_week_plan(
                cconn,
                start_date=start_dt,
                days=days_n,
                max_minutes=int(args["max_minutes"]) if args.get("max_minutes") is not None else None,
                max_calories=int(args["max_calories"]) if args.get("max_calories") is not None else None,
            )
            saved_cnt = 0
            if args.get("save_to_plan"):
                for ent in plan["entries"]:
                    create_meal_plan_entry(cconn, ent)
                    saved_cnt += 1
            add_action_card(
                cards,
                {
                    "id": "chef-zero-waste-plan",
                    "title": f"Zero-Waste Menu ({len(plan['entries'])} dinners)",
                    "subtitle": plan["savings_summary"][:120],
                    "badge": "Meal Plan",
                    "action_hash": "#/chef/plan",
                },
            )
            return {
                "saved": saved_cnt,
                "savings_summary": plan["savings_summary"],
                "shared_perishables": plan["shared_perishables"],
                "entries": [
                    {
                        "plan_date": e["plan_date"],
                        "recipe_id": e["recipe_id"],
                        "title": e["recipe"]["title"] if e.get("recipe") else e["custom_title"],
                        "total_minutes": e["recipe"]["total_minutes"] if e.get("recipe") else None,
                        "notes": e["notes"],
                    }
                    for e in plan["entries"]
                ],
            }, plan["savings_summary"]

        if fn == "get_chef_meal_plan":
            plan = list_meal_plan(
                cconn,
                start_date=args.get("start_date"),
                end_date=args.get("end_date"),
            )
            hopper = get_dinner_hopper(cconn)
            hopper_active = [
                {
                    "id": int(h["id"]),
                    "recipe_id": h.get("recipe_id"),
                    "title": (h.get("recipe") or {}).get("title") or h.get("custom_title") or "Dinner",
                    "use_first": bool(h.get("use_first")),
                    "plan_date": str(h.get("plan_date") or ""),
                    "servings": int(h.get("servings") or 4),
                    "total_minutes": (h.get("recipe") or {}).get("total_minutes"),
                }
                for h in (hopper.get("active") or [])
            ]
            expiring = list_pantry_items(cconn, expiring_within_days=3)
            add_action_card(
                cards,
                {
                    "id": "chef-plan",
                    "title": f"Dinner Hopper ({len(hopper_active)} ready · {len(plan)} pinned)",
                    "subtitle": "Open Dinner Hopper, pinned dates & prep reminders",
                    "badge": "Hopper",
                    "action_hash": "#/chef/plan",
                },
            )
            return {
                "count": len(plan),
                "entries": plan[:20],
                "hopper_active": hopper_active,
                "hopper_unsynced_count": int(hopper.get("unsynced_count") or 0),
                "expiring_pantry": expiring[:12],
            }, f"Loaded {len(hopper_active)} Dinner Hopper item(s), {len(plan)} pinned entry(s), & {len(expiring)} expiring pantry item(s)"

        if fn == "manage_chef_groceries":
            act = str(args.get("action") or "list").strip().lower()
            added: List[Dict[str, Any]] = []
            if act == "add":
                for raw_item in args.get("items") or []:
                    s = str(raw_item).strip()
                    if s:
                        added.append(add_or_merge_grocery_item(cconn, item_name=s))
            items = list_grocery_items(cconn)
            unchecked = [it for it in items if not it["checked"]]
            add_action_card(
                cards,
                {
                    "id": "chef-groceries",
                    "title": f"Grocery List ({len(unchecked)} unchecked)",
                    "subtitle": "Grouped by grocery aisle",
                    "badge": "Groceries",
                    "action_hash": "#/chef/groceries",
                },
            )
            return {
                "added": added,
                "unchecked_count": len(unchecked),
                "items": unchecked[:40],
            }, (f"Added {len(added)} grocery item(s); {len(unchecked)} unchecked total" if act == "add" else f"{len(unchecked)} unchecked grocery item(s)")

        if fn == "send_grocery_list_telegram":
            msg = format_grocery_list_for_telegram(cconn)
            res = send_telegram_push(conn, msg)
            if not res.get("ok"):
                raise ValueError(str(res.get("error") or "Telegram send failed"))
            return {"ok": True, "message": msg}, "Sent grocery list to Telegram"

        raise ValueError(f"Unknown Chef tool '{fn}'")
    finally:
        cconn.close()
