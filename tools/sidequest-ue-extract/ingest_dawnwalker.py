"""Ingest real The Blood of Dawnwalker UE5 exports into Sidequest."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
EXPORTS_DIR = Path(__file__).resolve().parent / "exports"
MAPS_DIR = BACKEND_DIR / "sidequest_maps"
ICONS_DIR = BACKEND_DIR / "sidequest_icons" / "the-blood-of-dawnwalker"

sys.path.insert(0, str(BACKEND_DIR))

from app.apps.sidequest.db import (  # noqa: E402
    get_sidequest_connection,
    set_game_data,
    update_game,
)
from app.apps.sidequest.importer import commit_import_file  # noqa: E402
from app.apps.sidequest.models import (  # noqa: E402
    SidequestCoordCalibration,
    SidequestImportCommitOptions,
)

GAME_ID = "the-blood-of-dawnwalker"

# Exact bounds from WBP_Map_C + visually verified North=+X (top), Y=left->right
MAP_X0 = -236584.0
MAP_Y0 = 64666.0
MAP_X1 = 372834.0
MAP_Y1 = 551934.0

REAL_REGIONS: List[str] = [
    "Laslea Glen",
    "Briar Sloughs",
    "Maragir Wealds",
    "St. Tyna's Grove",
    "Svartrau City",
    "Boar's Back",
    "Rockfalls",
    "The Silts",
    "Tantari Woods",
    "Greifberg Castle",
]

REGION_DISPLAY_MAP: Dict[str, str] = {
    "Altenmarkt": "Altenmarkt",
    "Neustadt": "Neustadt",
    "Silberstein": "Silberstein",
    "CathedralComplex": "The Cathedral Complex",
    "GreifbergCastle": "Greifberg Castle",
    "GriefbergCastle": "Greifberg Castle",
    "Middens": "Middens",
    "LasleaGlen": "Laslea Glen",
    "SvartauCity": "Svartrau City",
    "SvartauOutskirts": "Svartrau City",
    "BriarSloughs": "Briar Sloughs",
    "MaragirWealds": "Maragir Wealds",
    "St.TynaGrove": "St. Tyna's Grove",
    "StTynasGrove": "St. Tyna's Grove",
    "BoarsBack": "Boar's Back",
    "Rockfalls": "Rockfalls",
    "TheSilts": "The Silts",
    "TantariWoods": "Tantari Woods",
    "Parlita": "Parlita",
    "Maragir": "Maragir",
    "Tantari": "Tantari",
}

# MappinType -> (group_name, category, label, icon_filename, locres_desc_key)
MAPPIN_TYPE_SPEC: Dict[str, Tuple[str, str, str, str, str]] = {
    "EMappinType::OpenWorldFirst": (
        "Fast Travel & Shrines",
        "Shrine",
        "Fast Travel Shrine",
        "cat_ShrineNormal.png",
        "Description_FastTravel",
    ),
    "EMappinType::NanoPoiFirst": (
        "Fast Travel & Shrines",
        "Destroyed Shrine",
        "Destroyed Shrine",
        "cat_ShrineDestroyed.png",
        "Description_NanoPoiDestroyedShrine",
    ),
    "EMappinType::Village": (
        "Settlements & POIs",
        "Settlement",
        "Settlement",
        "cat_Village.png",
        "",
    ),
    "EMappinType::House": (
        "Settlements & POIs",
        "Building",
        "Notable Building",
        "cat_House.png",
        "",
    ),
    "EMappinType::NanoPoiTower": (
        "Settlements & POIs",
        "Tower",
        "Watchtower",
        "cat_Vista.png",
        "Description_NanoPoiTower",
    ),
    "EMappinType::Pillory": (
        "Settlements & POIs",
        "Pillory",
        "Pillory",
        "cat_Gate.png",
        "",
    ),
    "EMappinType::OpenWorldLast": (
        "Settlements & POIs",
        "Gate",
        "City Gate",
        "cat_Gate.png",
        "Description_NanoPoiGate",
    ),
    "EMappinType::NanoPoiEnvirostorytellingInHouses": (
        "Secrets & Lore",
        "Curious House",
        "Curious House",
        "cat_EnviroStorytellingInHouses.png",
        "Description_NanoPoiEnvirostorytellingInHouses",
    ),
    "EMappinType::NanoPoiAoHRemnants": (
        "Secrets & Lore",
        "Ancient Circle",
        "Ancient Circle",
        "cat_AoHRemmnants.png",
        "Description_NanoPoiAoHRemnants",
    ),
    "EMappinType::NanoPoiHauntedPlace": (
        "Secrets & Lore",
        "Haunted Site",
        "Haunted Site",
        "cat_HauntedPlaces.png",
        "Description_NanoPoiHauntedPlace",
    ),
    "EMappinType::NanoPoiPixie": (
        "Secrets & Lore",
        "Will-o-the-Wisps",
        "Will-o-the-Wisps",
        "cat_Wisps.png",
        "Description_NanoPoiPixie",
    ),
    "EMappinType::NanoPoiBanditCamp": (
        "Enemy Camps",
        "Bandit Camp",
        "Bandit Camp",
        "cat_BanditCamp.png",
        "Description_NanoPoiBanditCamp",
    ),
    "EMappinType::NanoPoiBrencisMenCamp": (
        "Enemy Camps",
        "Soldier Camp",
        "Soldier Camp",
        "cat_MilitaryCamp.png",
        "Description_NanoPoiBrencisMenCamp",
    ),
    "EMappinType::NanoPoiHumanEnemyCamp": (
        "Enemy Camps",
        "Soldier Picket",
        "Soldier Picket",
        "cat_MilitaryCheckpoint.png",
        "Description_NanoPoiHumanEnemyCamp",
    ),
    "EMappinType::NanoPoiMonsterNest": (
        "Enemy Camps",
        "Monster's Lair",
        "Monster's Lair",
        "cat_MonsterNest.png",
        "Description_NanoPoiMonsterNest",
    ),
    "EMappinType::NanoPoiBrencisFlag": (
        "Enemy Camps",
        "Brencis's Banner",
        "Brencis's Banner",
        "cat_BrencisFlag.png",
        "Description_NanoPoiBrencisFlag",
    ),
    "EMappinType::NanoPoiLast": (
        "Enemy Camps",
        "Headhunters",
        "Headhunters Ambush",
        "cat_BountyHunter.png",
        "Description_NanoPoiHeadhunters",
    ),
    "EMappinType::NanoPoiManVsMan": (
        "Activities & Events",
        "Person in Danger",
        "Person in Danger",
        "cat_ManVsManNature.png",
        "Description_NanoPoiManVsMan",
    ),
    "EMappinType::NPCMedic": (
        "Traders & NPCs",
        "Medic",
        "Herbalist / Medic",
        "cat_Ingredients.png",
        "Description_NPCMedic",
    ),
    "EMappinType::NpcFirst": (
        "Traders & NPCs",
        "Vendor / Teacher",
        "Merchant / Trainer",
        "cat_Teacher.png",
        "Description_NPCSwordmaster",
    ),
}


def _load_json(name: str) -> Any:
    return json.loads((EXPORTS_DIR / name).read_text(encoding="utf-8"))


def _world_to_map(wx: float, wy: float) -> Tuple[float, float]:
    """Convert Dawnwalker UE5 world coordinates to [0..1000] map coordinates."""
    mx = ((wy - MAP_Y0) / (MAP_Y1 - MAP_Y0)) * 1000.0
    my = ((MAP_X1 - wx) / (MAP_X1 - MAP_X0)) * 1000.0
    return (round(max(0.0, min(1000.0, mx)), 2), round(max(0.0, min(1000.0, my)), 2))


def _clean_rich_text(raw: Any) -> str:
    """Strip Unreal rich-text tags like <BoldCD>...</> and <img .../>."""
    if not raw:
        return ""
    s = str(raw).replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"<img[^>]*/>", "", s)
    s = re.sub(r"<inputImg[^>]*/>", "", s)
    s = re.sub(r"</?>", "", s)
    s = re.sub(r"<[A-Za-z0-9_\"'= \t.-]+>", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _text(val: Any, loc: Dict[str, Dict[str, str]]) -> str:
    if isinstance(val, dict):
        key = str(val.get("Key") or "")
        tid = str(val.get("TableId") or "")
        ns = tid.rsplit(".", 1)[-1] if "." in tid else ""
        if ns and ns in loc and key in loc[ns]:
            return _clean_rich_text(loc[ns][key])
        src = val.get("LocalizedString") or val.get("SourceString") or val.get("CultureInvariantString")
        if src:
            return _clean_rich_text(src)
        return ""
    if isinstance(val, str):
        return _clean_rich_text(val)
    return ""


def _icon_url(filename: str) -> str:
    if filename and (ICONS_DIR / filename).is_file():
        return f"/api/sidequest/icons/{GAME_ID}/{filename}"
    return ""


def _nearest_region(wx: float, wy: float, region_anchors: List[Tuple[str, float, float]]) -> str:
    if not region_anchors:
        return "Svartrau City"
    best_name = region_anchors[0][0]
    best_d2 = float("inf")
    for rname, ax, ay in region_anchors:
        d2 = (wx - ax) ** 2 + (wy - ay) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_name = rname
    return best_name


def _build_pins(
    caches: List[Dict[str, Any]],
    loc: Dict[str, Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], Tuple[float, float]]:
    st_mappins = loc.get("ST_Mappins", {})
    labels_rows: Dict[str, Any] = {}
    ow_rows: Dict[str, Any] = {}
    ft_rows: Dict[str, Any] = {}
    for item in caches:
        p = item.get("PackagePath", "")
        if "MapLabels" in p:
            labels_rows = item["Exports"][0].get("Rows", {})
        elif "OpenWorldMappinCache" in p:
            ow_rows = item["Exports"][0].get("Rows", {})
        elif "FastTravelDestinationCache" in p:
            ft_rows = item["Exports"][0].get("Rows", {})

    region_anchors: List[Tuple[str, float, float]] = []
    for k, row in labels_rows.items():
        if row.get("Type") in ("EMapLabelType::Region", "EMapLabelType::District") and k in REGION_DISPLAY_MAP:
            rname = REGION_DISPLAY_MAP[k]
            if rname in REAL_REGIONS:
                wp = row.get("WorldPosition", {})
                region_anchors.append((rname, float(wp.get("X", 0)), float(wp.get("Y", 0))))

    pins: List[Dict[str, Any]] = []
    laslea_xy = (518.0, 206.0)

    # 1. Named District, Village & Region Landmark pins from MapLabels
    for key, row in labels_rows.items():
        wp = row.get("WorldPosition", {})
        wx, wy = float(wp.get("X", 0.0)), float(wp.get("Y", 0.0))
        mx, my = _world_to_map(wx, wy)
        ltype = str(row.get("Type") or "")
        display = _text(row.get("LabelText"), loc) or REGION_DISPLAY_MAP.get(key, key)
        region = _nearest_region(wx, wy, region_anchors)
        if key == "LasleaGlen":
            laslea_xy = (mx, my)

        if ltype == "EMapLabelType::Village":
            cat, icon = "Settlement", _icon_url("cat_Village.png")
            desc = f"{display} — major settlement in {region} (UE5 X={wx:.0f}, Y={wy:.0f})."
        elif ltype == "EMapLabelType::District":
            cat, icon = "District", _icon_url("cat_Gate.png")
            desc = f"{display} — district in {region} (UE5 X={wx:.0f}, Y={wy:.0f})."
        else:
            cat, icon = "Region", _icon_url("cat_Vista.png")
            desc = f"{display} — region of Vale Sangora (UE5 X={wx:.0f}, Y={wy:.0f})."

        pins.append(
            {
                "source_key": f"dw-label-{key}",
                "title": display,
                "x": mx,
                "y": my,
                "map_layer": "main",
                "group_name": "Settlements & POIs",
                "category": cat,
                "region": region,
                "description": desc,
                "icon_url": icon,
            }
        )

    # 2. All 320 OpenWorldMappinCache POIs (including all 119 Fast Travel Shrines/Pillories)
    type_counters: Dict[str, int] = {}
    for guid, row in ow_rows.items():
        loc_v = row.get("MappinLocation", {})
        wx = float(loc_v.get("X", 0.0))
        wy = float(loc_v.get("Y", 0.0))
        wz = float(loc_v.get("Z", 0.0))
        mx, my = _world_to_map(wx, wy)
        mtype = str(row.get("MappinType") or "")
        group_name, category, base_label, icon_file, desc_key = MAPPIN_TYPE_SPEC.get(
            mtype,
            ("Settlements & POIs", "Point of Interest", "Point of Interest", "cat_Vista.png", ""),
        )
        region = _nearest_region(wx, wy, region_anchors)
        type_counters[mtype] = type_counters.get(mtype, 0) + 1
        idx_num = type_counters[mtype]
        is_ft = guid in ft_rows

        title = f"{base_label} ({region} #{idx_num})"
        desc_parts = []
        if desc_key and desc_key in st_mappins:
            desc_parts.append(_clean_rich_text(st_mappins[desc_key]))
        if is_ft and category != "Shrine":
            desc_parts.append("Fast Travel destination.")
        desc_parts.append(f"Region: {region} · UE5 World ({wx:.0f}, {wy:.0f}, {wz:.0f})")

        pins.append(
            {
                "source_key": f"dw-ow-{guid}",
                "title": title,
                "x": mx,
                "y": my,
                "map_layer": "main",
                "group_name": group_name,
                "category": category,
                "region": region,
                "description": " | ".join(desc_parts),
                "icon_url": _icon_url(icon_file),
            }
        )

    return pins, laslea_xy


def _build_recipes(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    craft = _load_json("dawnwalker_crafting.json")
    rows: Dict[str, Any] = {}
    for item in craft:
        if "DT_CraftingRecipes" in item.get("PackagePath", ""):
            rows = item["Exports"][0].get("Rows", {})
            break

    items_list = _load_json("dawnwalker_craft_items.json")
    item_meta: Dict[str, Dict[str, Any]] = {}
    st_items = loc.get("ST_Content_Items", {})
    for it in items_list:
        pkg = it["PackagePath"].split("/")[-1].replace(".uasset", "")
        props = it["Exports"][0].get("Properties", {})
        iid = str(props.get("ItemID") or "")
        name = _text(props.get("ItemName"), loc) or st_items.get(f"{iid}_ItemName", "") or pkg
        desc = _text(props.get("ItemDescription"), loc) or st_items.get(f"{iid}_ItemDescription", "")
        mat = str(props.get("ItemMaterial") or "").split("::")[-1]
        buy_cost = props.get("BuyCost")
        sell_cost = props.get("SellCost")
        item_meta[pkg] = {
            "name": name,
            "desc": _clean_rich_text(desc),
            "material": mat or "Consumable",
            "buy_cost": buy_cost,
            "sell_cost": sell_cost,
            "icon_url": _icon_url(f"itm_{pkg}.webp"),
        }

    recipes: List[Dict[str, Any]] = []
    for key, row in rows.items():
        crafted_obj = row.get("CraftedItem", {})
        obj_path = str(crafted_obj.get("ObjectPath") or "")
        pkg_slug = obj_path.split("/")[-1].split(".")[0] if obj_path else key
        meta = item_meta.get(pkg_slug, {})
        name = meta.get("name") or key.replace("ITM_Consumable_", "")
        mat = meta.get("material", "Alchemy")
        cat = "Healing & Tonics" if "Medicament" in key else ("Elixirs & Spirits" if "Alko" in key else mat)

        ingredients: List[Dict[str, Any]] = []
        for ing in row.get("Ingredients", []):
            ing_raw = str(ing.get("Key") or "")
            ing_slug = ing_raw.split(".")[-1].strip("'\"")
            qty = int(ing.get("Value") or 1)
            ing_info = item_meta.get(ing_slug, {})
            ingredients.append({"name": ing_info.get("name") or ing_slug, "qty": qty})

        notes_parts = []
        if meta.get("desc"):
            notes_parts.append(meta["desc"])
        if meta.get("buy_cost"):
            notes_parts.append(f"Value: Buy {meta['buy_cost']} / Sell {meta.get('sell_cost', 0)} Denarii")

        recipes.append(
            {
                "source_key": f"dw-rec-{key}",
                "name": name,
                "category": cat,
                "station": "Campfire & Alchemy",
                "skill_req": "",
                "output_qty": int(row.get("Quantity") or row.get("OutputAmount") or 1),
                "ingredients": ingredients,
                "gather_sources": [i["name"] for i in ingredients],
                "notes": " · ".join(notes_parts),
                "icon_url": meta.get("icon_url", ""),
            }
        )
    return recipes


def _build_tech_nodes(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    traits_pkgs = _load_json("dawnwalker_traits.json")
    st_traits = loc.get("ST_Content_Traits", {})
    nodes: List[Dict[str, Any]] = []
    seen_names: set[str] = set()

    for item in traits_pkgs:
        p = item.get("PackagePath", "")
        if "DA_Trait_" not in p:
            continue
        props = item["Exports"][0].get("Properties", {})
        skill_id = str(props.get("Skill_ID") or "")
        if not skill_id:
            continue

        title = _clean_rich_text(st_traits.get(f"{skill_id}_LocalizedName", ""))
        if not title:
            title = re.sub(r"^(Human|Vampire|Shared|CombatFocus)_", "", skill_id).replace("_", " ")
        desc = _clean_rich_text(st_traits.get(f"{skill_id}_LocalizedSkillDescription", ""))
        lvl_notes: List[str] = []
        for lv in (1, 2, 3, 4):
            lv_txt = _clean_rich_text(st_traits.get(f"{skill_id}_LocalizationDescription_Level_{lv}", ""))
            if lv_txt:
                lvl_notes.append(f"Lv.{lv}: {lv_txt}")
        if lvl_notes:
            desc = (desc + ("\n" if desc else "") + " | ".join(lvl_notes[:2])).strip()

        raw_tree = str(props.get("SkillTree") or "").split("::")[-1]
        raw_type = str(props.get("SkillType") or "").split("::")[-1]
        if raw_tree == "CombatFocus":
            category = f"Combat Focus ({raw_type or 'Ability'})"
            tier = 3 if props.get("UnlockWithQuest") else 2
        elif raw_tree in ("Human", "Vampire", "Shared"):
            category = f"{raw_tree} Perks"
            tier = max(1, min(4, int(props.get("Tier") or 1) + 1))
        else:
            category = raw_type or "Character Perks"
            tier = max(1, min(4, int(props.get("Tier") or 1) + 1))

        # Keep clean unique names
        final_title = title if title not in seen_names else f"{title} ({raw_type or raw_tree})"
        seen_names.add(final_title)
        nodes.append(
            {
                "source_key": f"dw-trait-{skill_id}",
                "name": final_title,
                "tier": tier,
                "category": category,
                "prereq": "Quest Unlock" if props.get("UnlockWithQuest") else "",
                "material_summary": "1 Skill Point",
                "description": desc or f"{category} ability ({skill_id}).",
            }
        )
    return nodes


def _parse_quest_namespace(
    ns_dict: Dict[str, str],
    quest_type: str,
    act_or_group: str,
    rewards_rows: Dict[str, Any],
    xp_map: Dict[str, int],
) -> List[Dict[str, Any]]:
    grouped: Dict[str, Dict[str, Any]] = {}
    for k, val in ns_dict.items():
        if "[OBSOLETE]" in k or "[DB]" in k or "chicken" in k.lower() or "test" in k.lower():
            continue
        if k.endswith("_Name") and "_Objective" not in k:
            prefix = k[:-5]
            grouped.setdefault(prefix, {})["title"] = _clean_rich_text(val)
        elif k.endswith("_InitialDescription"):
            prefix = k[:-19]
            grouped.setdefault(prefix, {})["desc"] = _clean_rich_text(val)
        elif "_Objective" in k and k.endswith("_Name"):
            m = re.match(r"^(.+)_Objective(\d+)_Name$", k)
            if m:
                prefix, idx = m.group(1), int(m.group(2))
                grouped.setdefault(prefix, {}).setdefault("steps", []).append((idx, _clean_rich_text(val)))

    out: List[Dict[str, Any]] = []
    for prefix, data in grouped.items():
        title = str(data.get("title") or "").strip()
        if not title or title == "Quest Name":
            continue
        steps_raw = sorted(data.get("steps", []), key=lambda x: x[0])
        steps = [{"text": txt, "done": False} for _, txt in steps_raw if txt][:25]

        # Match XP reward if prefix matches DT_QuestRewards
        reward_str = ""
        for rk, rrow in rewards_rows.items():
            if rk.lower().startswith(prefix.lower().rstrip("_")):
                xpt = str(rrow.get("XPRewardAmount") or "").split("::")[-1]
                xp = xp_map.get(xpt, 0)
                if xp:
                    reward_str = f"{xp} XP"
                    break

        out.append(
            {
                "source_key": f"dw-q-{prefix}",
                "title": title,
                "quest_type": quest_type,
                "act_or_group": act_or_group,
                "region": "",
                "giver": "",
                "prereq": "",
                "rewards": reward_str,
                "steps": steps,
                "notes": data.get("desc", ""),
            }
        )
    return out


def _build_quests(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    quests_json = _load_json("dawnwalker_quests.json")
    rewards_rows: Dict[str, Any] = {}
    for item in quests_json:
        if "DT_QuestRewards" in item.get("PackagePath", ""):
            rewards_rows = item["Exports"][0].get("Rows", {})
            break

    traits_json = _load_json("dawnwalker_traits.json")
    xp_map: Dict[str, int] = {}
    for item in traits_json:
        if "DT_XPQuestRewards" in item.get("PackagePath", ""):
            for k, v in item["Exports"][0].get("Rows", {}).items():
                xp_enum = str(v.get("QuestXPRewardType") or "").split("::")[-1]
                if xp_enum and xp_enum != "None":
                    xp_map[xp_enum] = int(v.get("QuestXPRewardNormal") or 0)

    all_quests: List[Dict[str, Any]] = []
    # Main story chapters
    main_order = [
        ("ST_Content_Journal_q000", "Prologue"),
        ("ST_Content_Journal_q001", "Prologue"),
        ("ST_Content_Journal_q002", "Prologue"),
        ("ST_Content_Journal_q101", "Act I · St. Tyna's"),
        ("ST_Content_Journal_q102", "Act I · Svartrau Cathedral"),
        ("ST_Content_Journal_q103", "Act I · Uriash Lairs"),
        ("ST_Content_Journal_q104", "Act I · Astral Memory"),
        ("ST_Content_Journal_q105", "Act I · The Rebels"),
        ("ST_Content_Journal_q106", "Act I · Svartrau Issues"),
        ("ST_Content_Journal_q301", "Climax · Vampire Assault"),
        ("ST_Content_Journal_q302", "Climax · Rebel Assault"),
        ("ST_Content_Journal_q303", "Climax · Lone Wolf"),
        ("ST_Content_Journal_q401", "Epilogue"),
    ]
    for ns, act_lbl in main_order:
        if ns in loc:
            all_quests.extend(_parse_quest_namespace(loc[ns], "main", act_lbl, rewards_rows, xp_map))

    # Side Quests
    if "ST_Content_Journal_SideQuests" in loc:
        all_quests.extend(
            _parse_quest_namespace(loc["ST_Content_Journal_SideQuests"], "side", "Side Quests", rewards_rows, xp_map)
        )

    # Open World POI / Faction quests (cap to cleanest 40 with steps)
    if "ST_Content_Journal_POIs" in loc:
        poi_qs = _parse_quest_namespace(loc["ST_Content_Journal_POIs"], "side", "Open-World Investigations", rewards_rows, xp_map)
        poi_with_steps = [q for q in poi_qs if len(q["steps"]) >= 2][:40]
        all_quests.extend(poi_with_steps)

    return all_quests


def _build_glossary_entries(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    st_gloss = loc.get("ST_Content_Glossary", {})
    glossary_raw = _load_json("dawnwalker_glossary.json")
    creatures_rows: Dict[str, Any] = {}
    for item in glossary_raw:
        if "DT_Creatures" in item.get("PackagePath", ""):
            creatures_rows = item["Exports"][0].get("Rows", {})
            break

    grouped: Dict[str, Dict[str, Any]] = {}
    for k, v in st_gloss.items():
        if k.endswith("_Name"):
            prefix = k[:-5]
            grouped.setdefault(prefix, {})["name"] = _clean_rich_text(v)
        elif "_Content_" in k:
            prefix = k.split("_Content_")[0]
            grouped.setdefault(prefix, {}).setdefault("paragraphs", []).append(_clean_rich_text(v))

    entries: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for prefix, data in grouped.items():
        name = str(data.get("name") or "").strip()
        if not name:
            continue
        kind = prefix.split("_", 1)[0]
        cat_map = {
            "Monster": "Bestiary & Monsters",
            "Character": "Characters & Factions",
            "Region": "Regions & Landmarks",
            "Lore": "Codex & Lore",
        }
        cat = cat_map.get(kind, "Codex & Lore")
        desc = "\n\n".join(p for p in data.get("paragraphs", []) if p)
        entries.append(
            {
                "id": f"dw-gloss-{prefix}",
                "name": name,
                "category": cat,
                "sub_category": kind,
                "description": desc,
                "icon_url": _icon_url("cat_MonsterNest.png" if kind == "Monster" else "cat_Village.png"),
                "tags": [cat, kind],
            }
        )
        seen.add(name.lower())

    # Add structured creature entries from DT_Creatures not already covered
    for ck, crow in creatures_rows.items():
        if ck.lower() in seen:
            continue
        cat_enum = str(crow.get("Category") or "").split("::")[-1]
        size_enum = str(crow.get("CreatureSize") or "").split("::")[-1]
        drinkable = "Feedable (Blood Source)" if crow.get("bDrinkable") else "Not Feedable"
        entries.append(
            {
                "id": f"dw-creature-{ck}",
                "name": re.sub(r"(?<=[a-z])(?=[A-Z])", " ", ck.replace("_", " ")),
                "category": "Bestiary & Monsters",
                "sub_category": cat_enum or "Creature",
                "tier": f"{size_enum} · {drinkable}" if size_enum else drinkable,
                "description": f"Creature Type: {cat_enum} | Size: {size_enum} | Blood: {drinkable}.",
                "icon_url": _icon_url("cat_MonsterNest.png"),
                "tags": ["Bestiary & Monsters", cat_enum],
            }
        )
    return entries


def _clean_mapgenie_desc(raw: str) -> str:
    """Turn MapGenie markdown links '[Label](url)' into 'Label' cleanly."""
    if not raw:
        return ""
    s = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", raw)
    s = s.replace("**", "").replace("_", "")
    return _clean_rich_text(s)


def _norm_item_name(name: str) -> str:
    s = (name or "").lower().strip()
    s = s.replace("’", "'").replace("armour", "armor")
    return re.sub(r"[^a-z0-9]+", "", s)


def _build_legendary_equipment_entries(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    curated = _load_json("dawnwalker_mapgenie_curated.json")
    mg_items = curated.get("legendary_equipment", [])
    equip_pkgs = _load_json("dawnwalker_equipment.json")
    st_items = loc.get("ST_Content_Items", {})

    # Index Unique (non-Mythic NG+) game-file equipment by normalized name
    game_equip: Dict[str, Dict[str, Any]] = {}
    for item in equip_pkgs:
        pkg = item["PackagePath"].split("/")[-1].replace(".uasset", "")
        props = item["Exports"][0].get("Properties", {})
        rar = str(props.get("ItemRarity") or "").split("::")[-1]
        if rar != "Unique":
            continue
        iid = str(props.get("ItemID") or "")
        nm = _text(props.get("ItemName"), loc) or _clean_rich_text(st_items.get(f"{iid}_ItemName", "")) or pkg
        desc = _text(props.get("ItemDescription"), loc) or _clean_rich_text(st_items.get(f"{iid}_ItemDescription", ""))
        slot = str(props.get("EquipmentSlotType") or "").split("::")[-1]
        if not slot:
            if "Weapon" in pkg:
                slot = "Weapon"
            elif "Ring" in pkg:
                slot = "Ring"
            elif "Amulet" in pkg or "Pendant" in pkg or "Necklace" in pkg:
                slot = "Amulet"
            elif "Feet" in pkg or "Boot" in pkg:
                slot = "Boots"
            elif "Bracer" in pkg or "Glove" in pkg or "Gauntlet" in pkg or "Vambrace" in pkg:
                slot = "Bracers"
            elif "Legs" in pkg or "Greave" in pkg or "Trouser" in pkg:
                slot = "Legs"
            else:
                slot = "Armor"
        stats: List[str] = []
        if props.get("WeaponDamage"):
            stats.append(f"Damage {props['WeaponDamage']}")
        if props.get("Armor_Toughness"):
            stats.append(f"Armor {props['Armor_Toughness']}")
        mods = props.get("CustomEffectParameters") or []
        if isinstance(mods, list) and mods:
            mod_names = []
            for m in mods[:3]:
                eff = str((m.get("Effect") or {}).get("ObjectName") or "")
                eff = eff.replace("BlueprintGeneratedClass'", "").rstrip("'").replace("GE_", "").replace("_C", "")
                eff = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", eff.replace("_", " "))
                val = m.get("Value")
                if eff:
                    mod_names.append(f"{eff} ({val})" if val is not None else eff)
            if mod_names:
                stats.append(", ".join(mod_names))
        game_equip[_norm_item_name(nm)] = {
            "pkg": pkg,
            "name": nm,
            "slot": slot,
            "desc": desc,
            "stats": " · ".join(stats),
            "icon_url": _icon_url(f"itm_{pkg}.webp"),
            "buy_cost": props.get("BuyCost"),
        }

    # Merge duplicate MapGenie locations per Legendary title
    grouped_mg: Dict[str, List[Dict[str, Any]]] = {}
    for row in mg_items:
        grouped_mg.setdefault(str(row.get("title") or "").strip(), []).append(row)

    entries: List[Dict[str, Any]] = []
    matched_norms: set[str] = set()

    for title, rows in grouped_mg.items():
        norm = _norm_item_name(title)
        matched_norms.add(norm)
        g_info = game_equip.get(norm, {})
        sub_cat = g_info.get("slot") or (
            "Skill Phial" if "Phial" in title
            else ("Recipe" if title.startswith("Recipe") else ("Armor Set" if "Set" in title else "Unique Gear"))
        )
        descs: List[str] = []
        sources: List[str] = ["MapGenie Guide"]
        if len(rows) > 1:
            for idx, r in enumerate(rows, 1):
                cleaned = _clean_mapgenie_desc(str(r.get("description") or ""))
                if cleaned:
                    descs.append(f"Location #{idx}: {cleaned}")
        elif rows:
            cleaned = _clean_mapgenie_desc(str(rows[0].get("description") or ""))
            if cleaned:
                descs.append(f"How to Get: {cleaned}")

        if g_info.get("stats"):
            descs.append(f"Stats: {g_info['stats']}")
            sources.append("Game Files")
        if g_info.get("desc"):
            descs.append(g_info["desc"])

        fallback_icon = (
            "cat_Blacksmith.png"
            if sub_cat == "Weapon"
            else ("cat_Jewelry.png" if sub_cat in ("Ring", "Amulet") else ("cat_Ingredients.png" if "Phial" in title or "Recipe" in title else "cat_Armorer.png"))
        )
        icon_url = g_info.get("icon_url") or _icon_url(fallback_icon)
        entries.append(
            {
                "id": f"dw-leg-{norm}",
                "name": title,
                "category": "Legendary Equipment",
                "sub_category": sub_cat,
                "tier": "Legendary",
                "region": "Vale Sangora",
                "description": "\n".join(descs),
                "gather_sources": sources,
                "icon_url": icon_url,
                "tags": ["Legendary Equipment", sub_cat, "MapGenie"],
            }
        )

    # Also append any additional Unique (Legendary) items found in game files not listed individually on MapGenie
    for norm, g_info in sorted(game_equip.items(), key=lambda kv: kv[1]["name"]):
        if norm in matched_norms:
            continue
        desc_parts = ["Legendary item found in Dawnwalker game files (may drop from high-level chests/enemies or vendors)."]
        if g_info.get("stats"):
            desc_parts.append(f"Stats: {g_info['stats']}")
        if g_info.get("desc"):
            desc_parts.append(g_info["desc"])
        sub_cat = g_info.get("slot") or "Unique Gear"
        entries.append(
            {
                "id": f"dw-leg-{norm}",
                "name": g_info["name"],
                "category": "Legendary Equipment",
                "sub_category": sub_cat,
                "tier": "Legendary",
                "region": "Vale Sangora",
                "description": "\n".join(desc_parts),
                "gather_sources": ["Game Files"],
                "icon_url": g_info.get("icon_url") or _icon_url("cat_Armorer.png"),
                "tags": ["Legendary Equipment", sub_cat],
            }
        )

    return entries


def _build_manual_entries(loc: Dict[str, Dict[str, str]]) -> List[Dict[str, Any]]:
    curated = _load_json("dawnwalker_mapgenie_curated.json")
    mg_manuals = curated.get("manuals", [])
    manuals_pkgs = _load_json("dawnwalker_manuals.json")
    st_items = loc.get("ST_Content_Items", {})
    st_traits = loc.get("ST_Content_Traits", {})

    # Map named MapGenie manuals (Charge, Ravenous Flock, Medicus II, Broad Swing, Soul Stigma, Burning Blood)
    named_mg: Dict[str, List[str]] = {}
    generic_groups: Dict[str, List[str]] = {}
    for row in mg_manuals:
        title = str(row.get("title") or "Manual").strip()
        desc = _clean_mapgenie_desc(str(row.get("description") or ""))
        if title not in ("Swordmastery Manual", "Witchcraft Manual", "Manual"):
            named_mg.setdefault(_norm_item_name(title), []).append(desc)
        else:
            dl = desc.lower()
            if "silts tower" in dl or "miniboss in the tower" in dl or "miniboss's room of the tower" in dl:
                grp = "Silts Tower Cache (7 Manuals)"
            elif "echoes of silenced bells" in dl:
                grp = "St. Tyna's Library & Catacombs (9 Manuals · Echoes of Silenced Bells)"
            elif "buried past" in dl:
                grp = "Buried Past Cache (2 Manuals)"
            elif title == "Manual":
                grp = "Quest & Dungeon Manual Caches"
            elif "ancient circle" in dl:
                grp = f"{title}s · Ancient Circles"
            elif "kobold" in dl:
                grp = f"{title}s · Kobold Nests"
            elif "will-o-the-wisps" in dl or "wisp treasure" in dl:
                grp = f"{title}s · Will-o-the-Wisps Chests"
            elif "haunted" in dl:
                grp = f"{title}s · Haunted Sites"
            elif "top of the tower" in dl or "base of the tower" in dl:
                grp = f"{title}s · Watchtowers"
            elif "bandit camp" in dl:
                grp = f"{title}s · Bandit Camps"
            elif "soldier camp" in dl or "soldier picket" in dl:
                grp = f"{title}s · Soldier Camps & Pickets"
            else:
                grp = f"{title}s · Bosses & Exploration"
            if desc:
                generic_groups.setdefault(grp, []).append(desc)

    entries: List[Dict[str, Any]] = []
    # 1. All 49 named Skill & Ability Manuals from game files (+ MapGenie guaranteed drops)
    for item in manuals_pkgs:
        pkg = item["PackagePath"].split("/")[-1].replace(".uasset", "")
        props = item["Exports"][0].get("Properties", {})
        iid = str(props.get("ItemID") or "")
        name = _text(props.get("ItemName"), loc) or _clean_rich_text(st_items.get(f"{iid}_ItemName", "")) or pkg
        trait_id = str(props.get("LvlUnblockTraitID") or "")
        trait_desc = _clean_rich_text(st_traits.get(f"{trait_id}_LocalizedSkillDescription", ""))
        item_desc = _text(props.get("ItemDescription"), loc) or _clean_rich_text(st_items.get(f"{iid}_ItemDescription", ""))
        buy_cost = props.get("BuyCost")

        sub_cat = (
            "Active Ability Manual"
            if pkg.startswith("ITM_CharDev_AAB")
            else ("Skill Book" if pkg.startswith("ITM_CharDev_SKB") else "Character Manual")
        )
        norm = _norm_item_name(name)
        desc_parts: List[str] = []
        sources: List[str] = []
        if norm in named_mg:
            sources.append("MapGenie Guaranteed Drop")
            desc_parts.append("Guaranteed Locations (MapGenie): " + " | ".join(named_mg[norm]))
        else:
            sources.append("Vendors / Exploration Drops")
        if trait_desc:
            desc_parts.append(f"Skill Effect: {trait_desc}")
        if item_desc and item_desc != trait_desc:
            desc_parts.append(item_desc)
        if buy_cost:
            desc_parts.append(f"Merchant Value: {buy_cost} Denarii")

        fallback_icon = "cat_BookWeapon.png" if "Sword" in name or "Parry" in name or "AAB" in pkg else "cat_BookMagic.png"
        entries.append(
            {
                "id": f"dw-man-{pkg}",
                "name": name,
                "category": "Manuals",
                "sub_category": sub_cat,
                "tier": f"Unlocks {re.sub(r'^(CombatFocus|Human|Shared)_', '', trait_id).replace('_', ' ')}" if trait_id else "Perk Manual",
                "region": "Vale Sangora",
                "description": "\n".join(desc_parts) or "Skill development manual.",
                "gather_sources": sources,
                "icon_url": _icon_url(f"itm_{pkg}.webp") or _icon_url(fallback_icon),
                "tags": ["Manuals", sub_cat],
            }
        )

    # 2. MapGenie grouped World Drop Guides for the 139 MapGenie Manual pins
    for grp_title, spots in sorted(generic_groups.items()):
        unique_spots: List[str] = []
        counts: Dict[str, int] = {}
        for s in spots:
            counts[s] = counts.get(s, 0) + 1
        for s, cnt in counts.items():
            unique_spots.append(f"{s} (×{cnt})" if cnt > 1 else s)
        icon_file = "cat_BookMagic.png" if "Witchcraft" in grp_title else "cat_BookWeapon.png"
        entries.append(
            {
                "id": f"dw-man-guide-{_norm_item_name(grp_title)}",
                "name": grp_title,
                "category": "Manuals",
                "sub_category": "World Drop Locations",
                "tier": f"{len(spots)} MapGenie Spawns",
                "region": "Vale Sangora",
                "description": " · ".join(unique_spots),
                "gather_sources": ["MapGenie Guide"],
                "icon_url": _icon_url(icon_file),
                "tags": ["Manuals", "World Drops", "MapGenie"],
            }
        )

    return entries


def _render_verify_pins(pins: List[Dict[str, Any]]) -> None:
    base = Image.open(EXPORTS_DIR / "dawnwalker_verify_map.png").convert("RGBA")
    w, h = base.size
    draw = ImageDraw.Draw(base)
    palette = {
        "Settlements & POIs": (251, 191, 36, 235),
        "Fast Travel & Shrines": (56, 189, 248, 220),
        "Enemy Camps": (244, 63, 94, 215),
        "Secrets & Lore": (168, 85, 247, 220),
        "Activities & Events": (34, 197, 94, 220),
        "Traders & NPCs": (249, 115, 22, 235),
    }
    for p in pins:
        px = (float(p["x"]) / 1000.0) * w
        py = (float(p["y"]) / 1000.0) * h
        col = palette.get(p["group_name"], (255, 255, 255, 220))
        r = 6 if p["category"] in ("Settlement", "District") else 4
        draw.ellipse((px - r, py - r, px + r, py + r), fill=col, outline=(15, 23, 42, 255))
        if p["category"] in ("Settlement", "District"):
            draw.text((px + 8, py - 5), p["title"], fill=(255, 245, 200, 255))
    out = EXPORTS_DIR / "dawnwalker_verify_pins.png"
    base.save(out)
    print(f"Rendered pin verification image: {out} ({len(pins)} pins)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest The Blood of Dawnwalker exports into Sidequest.")
    parser.add_argument(
        "--compendium-only",
        action="store_true",
        help="Only refresh compendium (Legendary Equipment, Manuals, Glossary) without touching pins/recipes/tech/quests.",
    )
    args = parser.parse_args()

    loc = _load_json("dawnwalker_locres_en.json")
    legendary_entries = _build_legendary_equipment_entries(loc)
    manual_entries = _build_manual_entries(loc)
    glossary_entries = _build_glossary_entries(loc)
    all_compendium_entries = [*legendary_entries, *manual_entries, *glossary_entries]

    if args.compendium_only:
        conn = get_sidequest_connection()
        try:
            set_game_data(conn, GAME_ID, "compendium", {"entries": all_compendium_entries}, commit=True)
            print(
                f"Refreshed compendium: {len(legendary_entries)} Legendary Equipment, "
                f"{len(manual_entries)} Manuals, {len(glossary_entries)} Glossary "
                f"({len(all_compendium_entries)} total custom entries)"
            )
        finally:
            conn.close()
        return

    caches = _load_json("dawnwalker_mappin_caches.json")

    pins, laslea_xy = _build_pins(caches, loc)
    recipes = _build_recipes(loc)
    tech_nodes = _build_tech_nodes(loc)
    quests = _build_quests(loc)

    _render_verify_pins(pins)

    pack = {
        "format": "sidequest_pack",
        "game_id": GAME_ID,
        "world_name": "Vale Sangora",
        "pins": pins,
        "recipes": recipes,
        "tech_nodes": tech_nodes,
        "quests": quests,
    }
    pack_path = EXPORTS_DIR / "dawnwalker_sidequest_pack.json"
    pack_bytes = json.dumps(pack, indent=2, ensure_ascii=False).encode("utf-8")
    pack_path.write_bytes(pack_bytes)
    print(
        f"Built pack: {len(pins)} pins, {len(recipes)} recipes, "
        f"{len(tech_nodes)} tech/perks, {len(quests)} quests, "
        f"{len(all_compendium_entries)} compendium entries "
        f"({len(legendary_entries)} legendary, {len(manual_entries)} manuals, {len(glossary_entries)} glossary)"
    )

    conn = get_sidequest_connection()
    try:
        # Clear AI-generated placeholder rows before committing real game files
        for tbl in ("sq_pins", "sq_recipes", "sq_tech_nodes", "sq_quests"):
            conn.execute(f"DELETE FROM {tbl} WHERE game_id = ?", (GAME_ID,))
        conn.commit()

        cal = SidequestCoordCalibration(
            enabled=True,
            mode="two_point",
            p1_label="Vale NW Corner",
            p1_world_x=MAP_X1,
            p1_world_y=MAP_Y0,
            p1_map_x=0.0,
            p1_map_y=0.0,
            p2_label="Vale SE Corner",
            p2_world_x=MAP_X0,
            p2_world_y=MAP_Y1,
            p2_map_x=1000.0,
            p2_map_y=1000.0,
            swap_xy=True,
            flip_y=True,
            clamp_to_bounds=True,
        )

        res = commit_import_file(
            conn,
            GAME_ID,
            pack_bytes,
            pack_path.name,
            SidequestImportCommitOptions(target_kind="pack", coord_mode="direct"),
            calibration=cal,
        )
        print("Import commit result:", res.section_counts)

        update_game(
            conn,
            GAME_ID,
            {
                "world_name": "Vale Sangora",
                "genre": "Dark Fantasy Open-World RPG",
                "map_mode": "custom_image",
                "map_image_url": f"/api/sidequest/maps/{GAME_ID}.webp",
                "regions": REAL_REGIONS,
                "base_x": laslea_xy[0],
                "base_y": laslea_xy[1],
                "base_label": "Laslea Glen",
                "coord_calibration": cal,
            },
        )

        # Replace placeholder progression stages with authentic Vale Sangora regions
        real_stages = [
            {
                "step": 1,
                "title": "Laslea & Briar Sloughs",
                "summary": "Begin Coen's journey in Laslea Glen, restore nearby shrines, and prepare alchemy tonics before heading toward Briar Sloughs.",
                "focus_categories": ["Settlements & POIs", "Fast Travel & Shrines", "Traders & NPCs"],
            },
            {
                "step": 2,
                "title": "Outskirts & Sacred Shrines",
                "summary": "Explore Maragir Wealds, St. Tyna's Grove, and Boar's Back while uncovering Ancient Circles and leveling Human & Vampire perks.",
                "focus_categories": ["Secrets & Lore", "Fast Travel & Shrines", "Activities & Events"],
            },
            {
                "step": 3,
                "title": "Svartrau City & Districts",
                "summary": "Navigate Altenmarkt, Neustadt, Silberstein, Middens, and the Cathedral Complex while dealing with the Rebels and Brencis's patrols.",
                "focus_categories": ["Settlements & POIs", "Enemy Camps", "Traders & NPCs"],
            },
            {
                "step": 4,
                "title": "The Silts, Tantari & Greifberg",
                "summary": "Push into Rockfalls, The Silts, Tantari Woods, and storm Greifberg Castle for the final confrontation.",
                "focus_categories": ["Enemy Camps", "Secrets & Lore", "Settlements & POIs"],
            },
        ]
        conn.execute(
            "UPDATE sq_games SET stages_json = ? WHERE id = ?",
            (json.dumps(real_stages), GAME_ID),
        )
        conn.commit()

        set_game_data(conn, GAME_ID, "compendium", {"entries": all_compendium_entries}, commit=True)
        print("Ingested Dawnwalker into Sidequest DB successfully!")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
