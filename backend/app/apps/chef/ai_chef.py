from __future__ import annotations

from datetime import datetime, timedelta
import base64
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

import requests

from ...core.curated_lists import build_curated_advice_context
from ...core.database import get_core_settings
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    INTERACTIONS_API_REVISION,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    require_gemini_key,
)
from . import db as chef_db
from .db import (
    VALID_AISLES,
    classify_aisle,
    get_chef_settings,
    get_recipe,
    list_recipes,
    parse_step_duration_seconds,
    update_recipe,
)


def _call_chef_llm_json(
    core_conn: sqlite3.Connection,
    prompt: str,
    *,
    temperature: float = 0.3,
    timeout: int = 75,
    fast_lane: bool = True,
) -> Tuple[Dict[str, Any], str]:
    core_cfg = get_core_settings(core_conn)
    local_enabled = bool(core_cfg.get("local_llm_enabled", False))
    local_mode = str(core_cfg.get("local_llm_mode") or "hybrid").strip().lower()

    api_key = ""
    try:
        api_key = require_gemini_key(core_conn, app_id="chef")
    except ValueError:
        api_key = ""

    # Fast-lane creative calls go straight to loaded local model (e.g. gemma4:e4b @ ~192 tok/s) first
    if local_enabled and (local_mode == "local_only" or not api_key or (fast_lane and local_mode != "cloud")):
        try:
            return call_local_loaded_json(core_conn, prompt, temperature=temperature, timeout=timeout)
        except Exception:
            if local_mode == "local_only" or not api_key:
                raise

    if api_key:
        if fast_lane:
            parsed = call_gemini_json(
                api_key,
                prompt,
                temperature=temperature,
                timeout=timeout,
                model=DEFAULT_GEMINI_MODEL,
                thinking_level="minimal",
            )
        else:
            parsed = call_gemini_json(api_key, prompt, temperature=temperature, timeout=timeout)
        used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
        return parsed, used

    if local_enabled:
        return call_local_loaded_json(core_conn, prompt, temperature=temperature, timeout=timeout)

    raise ValueError(
        "Configure either a Gemini API key or Local LLM in System Settings to use AI Chef features."
    )


def _parse_int_opt(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return int(round(val))
    m = re.search(r"(\d+(?:\.\d+)?)", str(val))
    return int(round(float(m.group(1)))) if m else None


def _parse_float_opt(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    m_mix = re.match(r"^(\d+)\s+(\d+)/(\d+)$", s)
    if m_mix:
        den = float(m_mix.group(3)) or 1.0
        return float(m_mix.group(1)) + float(m_mix.group(2)) / den
    m_frac = re.match(r"^(\d+)/(\d+)$", s)
    if m_frac:
        den = float(m_frac.group(2)) or 1.0
        return float(m_frac.group(1)) / den
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None


def normalize_recipe_draft(
    raw: Dict[str, Any],
    *,
    default_servings: int = 4,
    source_type: str = "ai",
    source_url: str = "",
    image_url: str = "",
    video_url: str = "",
) -> Dict[str, Any]:
    ings_out: List[Dict[str, Any]] = []
    for ing in raw.get("ingredients") or []:
        if isinstance(ing, str):
            item_name = ing.strip()
            if item_name:
                ings_out.append(
                    {
                        "amount": None,
                        "unit": "",
                        "item": item_name,
                        "prep": "",
                        "aisle": classify_aisle(item_name),
                        "optional": False,
                    }
                )
        elif isinstance(ing, dict):
            item_name = str(ing.get("item") or ing.get("name") or "").strip()
            if not item_name:
                continue
            aisle_raw = str(ing.get("aisle") or "Other").strip()
            aisle = classify_aisle(item_name, aisle_raw if aisle_raw in VALID_AISLES else None)
            ings_out.append(
                {
                    "amount": _parse_float_opt(ing.get("amount")),
                    "unit": str(ing.get("unit") or "").strip(),
                    "item": item_name,
                    "prep": str(ing.get("prep") or "").strip(),
                    "aisle": aisle,
                    "optional": bool(ing.get("optional", False)),
                }
            )

    steps_out: List[Dict[str, Any]] = []
    for idx, st in enumerate(raw.get("steps") or [], 1):
        if isinstance(st, str):
            inst = st.strip()
            if inst:
                steps_out.append(
                    {
                        "step_num": len(steps_out) + 1,
                        "instruction": inst,
                        "duration_sec": parse_step_duration_seconds(inst),
                        "tip": "",
                        "video_timestamp_sec": None,
                    }
                )
        elif isinstance(st, dict):
            inst = str(st.get("instruction") or st.get("text") or "").strip()
            if not inst:
                continue
            dur = _parse_int_opt(st.get("duration_sec"))
            if dur is None:
                dur = parse_step_duration_seconds(inst)
            vts = _parse_int_opt(st.get("video_timestamp_sec"))
            steps_out.append(
                {
                    "step_num": len(steps_out) + 1,
                    "instruction": inst,
                    "duration_sec": dur,
                    "tip": str(st.get("tip") or "").strip(),
                    "video_timestamp_sec": max(0, vts) if vts is not None else None,
                }
            )

    prep_m = _parse_int_opt(raw.get("prep_minutes"))
    cook_m = _parse_int_opt(raw.get("cook_minutes"))
    servings_val = _parse_int_opt(raw.get("servings")) or default_servings

    return {
        "title": str(raw.get("title") or "Untitled Recipe").strip(),
        "subtitle": str(raw.get("subtitle") or "").strip(),
        "description": str(raw.get("description") or "").strip(),
        "cuisine": str(raw.get("cuisine") or "").strip(),
        "category": str(raw.get("category") or "Dinner").strip() or "Dinner",
        "servings": max(1, min(48, servings_val)),
        "prep_minutes": max(0, prep_m if prep_m is not None else 15),
        "cook_minutes": max(0, cook_m if cook_m is not None else 25),
        "ingredients": ings_out,
        "steps": steps_out,
        "tags": [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()][:12],
        "equipment": [str(e).strip() for e in (raw.get("equipment") or []) if str(e).strip()][:10],
        "calories": _parse_int_opt(raw.get("calories")),
        "protein_g": _parse_int_opt(raw.get("protein_g")),
        "carbs_g": _parse_int_opt(raw.get("carbs_g")),
        "fat_g": _parse_int_opt(raw.get("fat_g")),
        "source_type": source_type,
        "source_url": source_url,
        "video_url": video_url or str(raw.get("video_url") or "").strip(),
        "image_url": image_url or str(raw.get("image_url") or "").strip(),
        "notes": str(raw.get("notes") or "").strip(),
    }


def _recipe_json_schema_prompt() -> str:
    aisle_opts = ", ".join(f'"{a}"' for a in VALID_AISLES)
    return (
        "Return a valid JSON object with these exact keys:\n"
        '- "title": dish title\n'
        '- "subtitle": crisp 1-line subtitle\n'
        '- "description": 1-2 sentence overview\n'
        '- "cuisine": cuisine style (e.g. "Italian", "American", "Japanese")\n'
        '- "category": one of "Dinner", "Lunch", "Breakfast", "Side", "Sauce", "Dessert"\n'
        '- "servings": integer serving count\n'
        '- "prep_minutes": integer\n'
        '- "cook_minutes": integer\n'
        '- "calories": integer calories per serving (estimate realistically)\n'
        '- "protein_g": integer grams protein per serving\n'
        '- "carbs_g": integer grams carbs per serving\n'
        '- "fat_g": integer grams fat per serving\n'
        '- "tags": array of 2-6 lowercase tags\n'
        '- "equipment": array of kitchen tools used\n'
        '- "notes": concise chef pro-tip\n'
        '- "ingredients": array of {"amount": number|null, "unit": string, "item": string, "prep": string, '
        f'"aisle": one of [{aisle_opts}], "optional": boolean}}\n'
        '- "steps": array of {"step_num": integer, "instruction": string, "duration_sec": integer|null, "tip": string, "video_timestamp_sec": integer|null}\n'
    )


def match_and_suggest_tonight(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    ingredients: List[str],
    mood: str = "",
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
    min_protein: Optional[int] = None,
    cuisine: str = "",
    scope: str = "all",
    favorite_only: bool = False,
    use_pantry: bool = True,
    include_staples: bool = True,
    pantry_first: bool = False,
    max_missing: Optional[int] = None,
    prioritize_expiring: bool = False,
    include_ai: bool = True,
    skip_vault: bool = False,
    include_curated_lists: bool = True,
    dinners_only: bool = True,
    shuffle: bool = False,
) -> Dict[str, Any]:
    from .search_engine import match_vault_recipes_indexed

    settings = get_chef_settings(chef_conn)
    if skip_vault:
        indexed_res = {"matches": [], "searched_count": 0, "pantry_used": bool(use_pantry)}
    else:
        indexed_res = match_vault_recipes_indexed(
            chef_conn,
            ingredients=ingredients,
            mood=mood,
            max_minutes=max_minutes,
            max_calories=max_calories,
            min_protein=min_protein,
            cuisine=cuisine,
            scope=scope,
            favorite_only=favorite_only,
            use_pantry=use_pantry,
            include_staples=include_staples,
            pantry_first=pantry_first,
            max_missing=max_missing,
            prioritize_expiring=prioritize_expiring,
            dinners_only=dinners_only,
            shuffle=shuffle,
            limit=12,
        )
    vault_matches = indexed_res["matches"]

    ai_suggestions: List[Dict[str, Any]] = []
    model_used: Optional[str] = None
    ai_error: Optional[str] = None

    if include_ai:
        curated_block = (
            build_curated_advice_context(core_conn, "chef", max_done=6, max_next=10)
            if include_curated_lists
            else ""
        )
        pantry_lines: List[str] = []
        if use_pantry:
            try:
                live_pantry = chef_db.list_pantry_items(chef_conn)
                cooking = [it for it in live_pantry if it.get("is_cooking_ingredient", True)]
                expiring = [
                    str(it.get("canonical_ingredient") or it.get("item_name") or "").strip()
                    for it in cooking
                    if it.get("expiry_status") in ("soon", "expired")
                ][:10]
                fridge = [
                    str(it.get("canonical_ingredient") or it.get("item_name") or "").strip()
                    for it in cooking
                    if str(it.get("location") or "").lower() == "fridge"
                ][:18]
                pantry_dry = [
                    str(it.get("canonical_ingredient") or it.get("item_name") or "").strip()
                    for it in cooking
                    if str(it.get("location") or "").lower() in ("pantry", "spice rack", "freezer")
                ][:20]
                exp_clean = [x for x in dict.fromkeys(expiring) if x]
                fr_clean = [x for x in dict.fromkeys(fridge) if x]
                pd_clean = [x for x in dict.fromkeys(pantry_dry) if x]
                if exp_clean:
                    pantry_lines.append(f"Expiring soon — prioritize using: {', '.join(exp_clean)}.")
                if fr_clean:
                    pantry_lines.append(f"In Fridge: {', '.join(fr_clean)}.")
                if pd_clean:
                    pantry_lines.append(f"In Pantry/Spice Rack: {', '.join(pd_clean)}.")
            except Exception:
                pass

        if ingredients:
            ing_line = f"Anchor ingredients requested tonight: {', '.join(ingredients)}.\n"
        elif pantry_lines:
            ing_line = "No specific anchor ingredient requested — build dinners from the Fridge & Pantry below.\n"
        else:
            ing_line = "Ingredients on hand: Flexible pantry & fridge staples.\n"

        pantry_block = ("\n".join(pantry_lines) + "\n") if pantry_lines else ""
        staples_list = [str(s).strip() for s in (settings.get("pantry_staples") or []) if str(s).strip()]
        staples_line = (
            f"Always-on household staples & proteins (assume on hand): {', '.join(staples_list[:35])}.\n"
            if include_staples and staples_list
            else ""
        )

        prompt = (
            "You are a private chef helping plan tonight's dinner.\n"
            f"Household servings: {settings['default_servings']}.\n"
            f"Available high-end kitchen equipment: {', '.join(settings['equipment'])}.\n"
            + (f"Dietary notes: {settings['dietary_notes']}.\n" if settings["dietary_notes"] else "")
            + ing_line
            + pantry_block
            + staples_line
            + (f"Craving / mood: {mood}.\n" if mood.strip() else "")
            + (f"Time limit: max {max_minutes} total minutes.\n" if max_minutes else "")
            + (f"Calorie ceiling: max {max_calories} kcal/serving.\n" if max_calories else "")
            + (f"\n{curated_block}\n" if curated_block else "")
            + "\nSuggest 3 distinct, crave-worthy dinner ideas tailored to those ingredients and equipment (and highlight any strong canonical list matches when fitting).\n"
            "Return a valid JSON object with key:\n"
            '- "suggestions": array of 3 objects, each with '
            '{"title": string, "tagline": string, "cuisine": string, "est_minutes": integer, '
            '"est_calories": integer, "gear_used": [string], "missing_ingredients": [string], "why_it_works": string}'
        )
        try:
            parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.45, timeout=45)
            raw_sugs = parsed.get("suggestions") or []
            if isinstance(raw_sugs, list):
                for s in raw_sugs[:4]:
                    if not isinstance(s, dict) or not str(s.get("title") or "").strip():
                        continue
                    ai_suggestions.append(
                        {
                            "title": str(s["title"]).strip(),
                            "tagline": str(s.get("tagline") or "").strip(),
                            "cuisine": str(s.get("cuisine") or "").strip(),
                            "est_minutes": _parse_int_opt(s.get("est_minutes")) or 35,
                            "est_calories": _parse_int_opt(s.get("est_calories")),
                            "gear_used": [str(g) for g in (s.get("gear_used") or []) if str(g).strip()][:5],
                            "missing_ingredients": [str(m) for m in (s.get("missing_ingredients") or []) if str(m).strip()][:8],
                            "why_it_works": str(s.get("why_it_works") or "").strip(),
                        }
                    )
        except Exception as exc:
            ai_error = str(exc)

    return {
        "vault_matches": vault_matches,
        "searched_count": indexed_res["searched_count"],
        "pantry_used": indexed_res["pantry_used"],
        "ai_suggestions": ai_suggestions,
        "model_used": model_used,
        "ai_error": ai_error,
    }


def generate_full_recipe(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    prompt_text: str,
    servings: Optional[int] = None,
    ingredients: Optional[List[str]] = None,
    max_minutes: Optional[int] = None,
    max_calories: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_chef_settings(chef_conn)
    target_servings = int(servings or settings["default_servings"] or 4)
    prompt = (
        "You are an executive chef writing a precise, foolproof recipe.\n"
        f"Request: {prompt_text.strip()}\n"
        f"Target servings: {target_servings}\n"
        f"Kitchen gear available: {', '.join(settings['equipment'])}\n"
        + (f"Use these ingredients where appropriate: {', '.join(ingredients)}\n" if ingredients else "")
        + (f"Dietary notes: {settings['dietary_notes']}\n" if settings["dietary_notes"] else "")
        + (f"Keep total time under {max_minutes} minutes.\n" if max_minutes else "")
        + (f"Keep per-serving calories under {max_calories} kcal.\n" if max_calories else "")
        + "\nInclude exact durations (duration_sec) for every step that has a sear, simmer, roast, bake, boil, or rest timer.\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.35, timeout=90)
    draft = normalize_recipe_draft(parsed, default_servings=target_servings, source_type="ai")
    draft["model_used"] = model_used
    return draft


def polish_recipe_with_ai(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    recipe_id: int,
) -> Dict[str, Any]:
    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    settings = get_chef_settings(chef_conn)
    compact = {
        "title": rec["title"],
        "cuisine": rec["cuisine"],
        "category": rec["category"],
        "servings": rec["servings"],
        "prep_minutes": rec["prep_minutes"],
        "cook_minutes": rec["cook_minutes"],
        "ingredients": rec["ingredients"],
        "steps": rec["steps"],
    }
    prompt = (
        "You are a culinary editor upgrading an archived recipe for tablet-first Cook Mode.\n"
        f"Available high-end kitchen equipment: {', '.join(settings['equipment'])}.\n\n"
        f"Recipe:\n{json.dumps(compact)}\n\n"
        "Tasks:\n"
        "1. Refine terse instructions into clear, actionable Cook Mode steps with sensory cues and exact duration_sec timers.\n"
        "2. Adapt techniques smoothly to the cook's available equipment and fill equipment used.\n"
        "3. Provide a concise pairing_note recommending one drink/wine pairing and one fast side dish.\n\n"
        "Return a valid JSON object matching the recipe schema PLUS key \"pairing_note\" (string):\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.3, timeout=90)
    draft = normalize_recipe_draft(
        parsed,
        default_servings=rec["servings"],
        source_type=rec.get("source_type") or "manual",
        source_url=rec.get("source_url") or "",
        image_url=rec.get("image_url") or "",
    )
    draft["pairing_note"] = str(parsed.get("pairing_note") or "").strip()
    draft["model_used"] = model_used
    return draft


def remix_recipe(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    recipe_id: int,
    instruction: str,
) -> Dict[str, Any]:
    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    settings = get_chef_settings(chef_conn)
    compact = {
        "title": rec["title"],
        "servings": rec["servings"],
        "prep_minutes": rec["prep_minutes"],
        "cook_minutes": rec["cook_minutes"],
        "ingredients": rec["ingredients"],
        "steps": rec["steps"],
    }
    prompt = (
        "You are an executive chef remixing an existing saved recipe.\n"
        f"Remix instruction: {instruction.strip()}\n"
        f"Available equipment: {', '.join(settings['equipment'])}\n\n"
        f"Original Recipe:\n{json.dumps(compact)}\n\n"
        "Preserve precision and return the complete remixed recipe.\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.35, timeout=90)
    draft = normalize_recipe_draft(
        parsed,
        default_servings=rec["servings"],
        source_type="ai",
        source_url=rec.get("source_url") or "",
        image_url=rec.get("image_url") or "",
    )
    draft["model_used"] = model_used
    return draft


def polish_recipe_with_ai(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    recipe_id: int,
) -> Dict[str, Any]:
    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")
    settings = get_chef_settings(chef_conn)
    compact = {
        "title": rec["title"],
        "cuisine": rec["cuisine"],
        "category": rec["category"],
        "servings": rec["servings"],
        "prep_minutes": rec["prep_minutes"],
        "cook_minutes": rec["cook_minutes"],
        "ingredients": rec["ingredients"],
        "steps": rec["steps"],
    }
    prompt = (
        "You are a culinary editor upgrading an archived recipe for tablet-first Cook Mode.\n"
        f"Available high-end kitchen equipment: {', '.join(settings['equipment'])}.\n\n"
        f"Recipe:\n{json.dumps(compact)}\n\n"
        "Tasks:\n"
        "1. Refine terse instructions into clear, actionable Cook Mode steps with sensory cues and exact duration_sec timers.\n"
        "2. Adapt techniques smoothly to the cook's available equipment and fill equipment used.\n"
        "3. Provide a concise pairing_note recommending one drink/wine pairing and one fast side dish.\n\n"
        "Return a valid JSON object matching the recipe schema PLUS key \"pairing_note\" (string):\n"
        + _recipe_json_schema_prompt()
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.3, timeout=90)
    draft = normalize_recipe_draft(
        parsed,
        default_servings=rec["servings"],
        source_type=rec.get("source_type") or "manual",
        source_url=rec.get("source_url") or "",
        image_url=rec.get("image_url") or "",
    )
    draft["pairing_note"] = str(parsed.get("pairing_note") or "").strip()
    draft["model_used"] = model_used
    return draft


def estimate_recipe_nutrition(
    core_conn: sqlite3.Connection,
    *,
    title: str,
    servings: int,
    ingredients: List[Dict[str, Any]],
) -> Dict[str, Any]:
    prompt = (
        "Estimate accurate per-serving nutritional values for this recipe.\n"
        f"Title: {title}\nServings: {servings}\n"
        f"Ingredients: {json.dumps(ingredients)}\n\n"
        "Return a valid JSON object with integer keys per serving:\n"
        '- "calories": integer kcal\n'
        '- "protein_g": integer grams\n'
        '- "carbs_g": integer grams\n'
        '- "fat_g": integer grams\n'
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.1, timeout=45)
    return {
        "calories": _parse_int_opt(parsed.get("calories")),
        "protein_g": _parse_int_opt(parsed.get("protein_g")),
        "carbs_g": _parse_int_opt(parsed.get("carbs_g")),
        "fat_g": _parse_int_opt(parsed.get("fat_g")),
        "model_used": model_used,
    }


def ask_chef_in_kitchen(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    recipe_id: Optional[int],
    question: str,
    current_step: Optional[int] = None,
) -> Dict[str, Any]:
    settings = get_chef_settings(chef_conn)
    rec = get_recipe(chef_conn, recipe_id) if recipe_id is not None else None
    rec_ctx = (
        {
            "title": rec["title"],
            "servings": rec["servings"],
            "ingredients": rec["ingredients"][:25],
            "steps": rec["steps"][:15],
        }
        if rec
        else None
    )
    prompt = (
        "You are a calm, practical sous-chef answering a hands-free question in the middle of cooking.\n"
        f"Kitchen equipment: {', '.join(settings['equipment'])}.\n"
        + (f"Active recipe: {json.dumps(rec_ctx)}\n" if rec_ctx else "")
        + (f"Current step number: {current_step}\n" if current_step else "")
        + f"Cook's question: {question.strip()}\n\n"
        "Return a valid JSON object with keys:\n"
        '- "answer": concise, direct, actionable spoken-friendly answer in 1-3 sentences\n'
        '- "tip": optional quick technique or safety/temp tip (empty string if none)\n'
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.25, timeout=45)
    return {
        "answer": str(parsed.get("answer") or "").strip(),
        "tip": str(parsed.get("tip") or "").strip(),
        "model_used": model_used,
    }


def autofill_meal_plan(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    start_date: str,
    days: int = 5,
    preferences: str = "",
) -> Dict[str, Any]:
    from .search_engine import search_recipes_indexed

    settings = get_chef_settings(chef_conn)
    by_id: Dict[int, Dict[str, Any]] = {}
    if preferences.strip():
        for r in search_recipes_indexed(chef_conn, q=preferences.strip(), category="Dinner", limit=30):
            by_id[r["id"]] = r
    for r in search_recipes_indexed(chef_conn, scope="cookbook", category="Dinner", limit=25):
        by_id.setdefault(r["id"], r)
    for r in search_recipes_indexed(chef_conn, quality_tier="editorial", category="Dinner", limit=30):
        by_id.setdefault(r["id"], r)
    if len(by_id) < 25:
        for r in list_recipes(chef_conn, limit=60):
            by_id.setdefault(r["id"], r)
    recipes = list(by_id.values())[:80]
    vault_brief = [
        {
            "id": r["id"],
            "title": r["title"],
            "cuisine": r["cuisine"],
            "total_minutes": r["total_minutes"],
            "calories": r["calories"],
        }
        for r in recipes
    ]

    try:
        base_dt = datetime.strptime(start_date.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        base_dt = datetime.now(ZoneInfo("America/New_York")).date()
    date_list = [(base_dt + timedelta(days=i)).isoformat() for i in range(max(1, min(14, int(days))))]

    prompt = (
        "Plan a varied, appealing dinner schedule for the dates listed below.\n"
        f"Target dates: {json.dumps(date_list)}\n"
        f"Household servings: {settings['default_servings']}\n"
        + (f"Preferences: {preferences.strip()}\n" if preferences.strip() else "")
        + f"Saved Vault Recipes (prefer reusing several of these IDs when they fit): {json.dumps(vault_brief)}\n\n"
        "Return a valid JSON object with key:\n"
        '- "plan": array matching the target dates, each {"plan_date": "YYYY-MM-DD", "recipe_id": integer|null, '
        '"custom_title": string (required if recipe_id is null), "prep_reminder_time": "HH:MM or empty", '
        '"prep_reminder_text": string, "notes": string}'
    )
    parsed, model_used = _call_chef_llm_json(core_conn, prompt, temperature=0.35, timeout=75)
    valid_ids = {r["id"] for r in recipes}
    entries: List[Dict[str, Any]] = []
    raw_plan = parsed.get("plan") or []
    if isinstance(raw_plan, list):
        for item in raw_plan:
            if not isinstance(item, dict):
                continue
            p_date = str(item.get("plan_date") or "").strip()
            if p_date not in date_list:
                continue
            rid = item.get("recipe_id")
            rid_int = int(rid) if rid is not None and str(rid).isdigit() and int(rid) in valid_ids else None
            c_title = "" if rid_int is not None else str(item.get("custom_title") or "Chef Choice Dinner").strip()
            entries.append(
                {
                    "plan_date": p_date,
                    "meal_slot": "dinner",
                    "recipe_id": rid_int,
                    "custom_title": c_title,
                    "servings": settings["default_servings"],
                    "prep_reminder_time": str(item.get("prep_reminder_time") or "").strip(),
                    "prep_reminder_text": str(item.get("prep_reminder_text") or "").strip(),
                    "notes": str(item.get("notes") or "").strip(),
                }
            )
    return {"entries": entries, "model_used": model_used}


def _extract_gemini_image_b64(body: Dict[str, Any]) -> str:
    out_img = body.get("output_image")
    if isinstance(out_img, dict) and out_img.get("data"):
        return str(out_img["data"])
    for blk in reversed(body.get("outputs") or []):
        if isinstance(blk, dict) and blk.get("type") == "image" and blk.get("data"):
            return str(blk["data"])
    for step in reversed(body.get("steps") or []):
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for blk in step.get("content") or []:
            if isinstance(blk, dict) and blk.get("type") == "image" and blk.get("data"):
                return str(blk["data"])
    return ""


def generate_recipe_dish_photo(
    chef_conn: sqlite3.Connection,
    core_conn: sqlite3.Connection,
    *,
    recipe_id: int,
    provider: str = "auto",
) -> Dict[str, Any]:
    from .ingest import _image_bytes_to_jpeg
    from .photo_painter import generate_dish_photo_local_flux, is_local_flux_available

    rec = get_recipe(chef_conn, recipe_id)
    if rec is None:
        raise ValueError(f"Recipe #{recipe_id} not found.")

    prov = (provider or "auto").strip().lower()
    if prov == "local":
        return generate_dish_photo_local_flux(chef_conn, recipe_id, unload_after=True)

    if prov == "auto":
        flux_info = is_local_flux_available()
        if flux_info.get("ready"):
            try:
                return generate_dish_photo_local_flux(chef_conn, recipe_id, unload_after=True)
            except Exception:
                pass

    try:
        api_key = require_gemini_key(core_conn, app_id="chef")
    except ValueError as exc:
        if prov == "auto":
            return generate_dish_photo_local_flux(chef_conn, recipe_id, unload_after=True)
        raise ValueError("Gemini API key is required for AI Dish Photo generation.") from exc

    cuisine_or_cat = rec.get("cuisine") or rec.get("category") or "artisan home-cooked"
    top_ings = ", ".join(str(ing.get("item") or "").strip() for ing in (rec.get("ingredients") or [])[:6] if ing.get("item"))
    ing_clause = f"featuring {top_ings}, " if top_ings else ""
    prompt = (
        f"Editorial overhead 45-degree food photography of {rec['title']} ({cuisine_or_cat}), "
        f"freshly cooked and beautifully plated in warm natural kitchen lighting, {ing_clause}"
        "appetizing texture, shallow depth of field, magazine-quality culinary styling, "
        "no text, no labels, no watermark."
    )

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Api-Revision": INTERACTIONS_API_REVISION,
    }
    resp_format = {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "16:9"}

    img_b64 = ""
    last_err = ""
    for model_name in ("gemini-nano-banana-2.1", "gemini-3.1-flash-lite-image"):
        req_body = {
            "model": model_name,
            "input": prompt,
            "response_format": resp_format,
        }
        try:
            resp = requests.post(url, headers=headers, json=req_body, timeout=90)
        except Exception as exc:
            last_err = str(exc)
            continue
        if resp.status_code != 200:
            detail = resp.text[:250]
            try:
                err_j = resp.json()
                if isinstance(err_j, dict) and isinstance(err_j.get("error"), dict):
                    detail = str(err_j["error"].get("message") or detail)
            except Exception:
                pass
            last_err = f"Gemini Image API ({resp.status_code}): {detail}"
            continue
        img_b64 = _extract_gemini_image_b64(resp.json())
        if img_b64:
            break
        last_err = f"Gemini Image API ({model_name}) returned no image bytes."

    if not img_b64:
        raise ValueError(last_err or "Gemini Image API failed to generate a dish photo.")

    raw_bytes = base64.b64decode(img_b64)
    jpeg_bytes = _image_bytes_to_jpeg(raw_bytes, max_dim=1400)
    chef_db.CHEF_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    fname = f"recipe_{recipe_id}_ai_{uuid.uuid4().hex[:8]}.jpg"
    (chef_db.CHEF_MEDIA_DIR / fname).write_bytes(jpeg_bytes)

    updated = update_recipe(chef_conn, recipe_id, {"image_url": f"/api/chef/media/{fname}"})
    if updated is None:
        raise ValueError(f"Recipe #{recipe_id} not found after photo save.")
    return updated
