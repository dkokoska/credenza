"""Ingest real Bellwright UE5 FModel/CUE4Parse exports into Sidequest."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
EXPORTS_DIR = Path(__file__).resolve().parent / "exports"
MAPS_DIR = BACKEND_DIR / "sidequest_maps"
ICONS_DIR = BACKEND_DIR / "sidequest_icons" / "bellwright"

sys.path.insert(0, str(BACKEND_DIR))

from app.apps.sidequest.db import get_sidequest_connection, update_game  # noqa: E402
from app.apps.sidequest.importer import commit_import_file  # noqa: E402
from app.apps.sidequest.models import SidequestCoordCalibration, SidequestImportCommitOptions  # noqa: E402

# From Karvenia_08.umap -> MapBackground -> AreaBounds BoxComponent
AREA_CENTER_X = 500.0
AREA_CENTER_Y = 0.0
AREA_EXTENT = 257000.0

_HARVESTABLE_LABELS: Dict[str, Tuple[str, str, str]] = {
    "CopperNodeParent_MineHarvest_C": ("Copper Ore Deposit", "Copper Ore", "Ore & Mining"),
    "TinNodeParent_MineHarvest_C": ("Tin Ore Deposit", "Tin Ore", "Ore & Mining"),
    "IronNodeParent_MineHarvest_C": ("Iron Ore Deposit", "Iron Ore", "Ore & Mining"),
    "GranitePCGNodeParent_MineHarvest_C": ("Granite Outcrop", "Granite", "Ore & Mining"),
    "Peat_DigHarvest_C": ("Peat Dig Spot", "Peat", "Ore & Mining"),
    "Mud_DigHarvest_C": ("Mud Bank", "Mud", "Ore & Mining"),
    "RiverReedFoliage_PickupHarvest_C": ("River Reeds", "River Reeds", "Farming & Herbs"),
    "SageFoliage_PickupHarvest_C": ("Wild Sage", "Sage", "Farming & Herbs"),
    "HempHerbFoliage_PickupHarvest_C": ("Wild Hemp", "Hemp", "Farming & Herbs"),
    "CottonGrassFoliage_PickupHarvest_C": ("Cottongrass", "Cottongrass", "Farming & Herbs"),
    "MossFoliage_PickupHarvest_C": ("Forest Moss", "Moss", "Farming & Herbs"),
    "GarlicHerbFoliage_PickupHarvest_C": ("Wild Garlic", "Garlic", "Farming & Herbs"),
    "StrawFoliage_PickupHarvest_C": ("Dry Straw Patch", "Straw", "Farming & Herbs"),
}

_SPAWNER_LABELS: Dict[str, Tuple[str, str]] = {
    "WolfSpawner_C": ("Wolf Territory", "Wolves"),
    "HighlandsWolfSpawner_C": ("Highlands Wolf Pack", "Wolves"),
    "BoarSpawner_C": ("Wild Boar Sighting", "Boars"),
    "BearSpawner_C": ("Bear Den", "Bears"),
    "DeerStagSpawner_C": ("Stag Herd", "Deer"),
    "DeerDoeSpawner_C": ("Doe Herd", "Deer"),
    "WildGoatKarveniaSpawner_C": ("Wild Goats", "Wild Goats"),
}


def _text(val: Any) -> str:
    if isinstance(val, dict):
        return str(
            val.get("LocalizedString")
            or val.get("SourceString")
            or val.get("CultureInvariantString")
            or ""
        ).strip()
    if isinstance(val, str):
        return val.strip()
    return ""


def _class_basename(ref: Any) -> str:
    raw = ""
    if isinstance(ref, dict):
        raw = str(ref.get("AssetPathName") or ref.get("ObjectName") or ref.get("ObjectPath") or "")
    elif isinstance(ref, str):
        raw = ref
    raw = raw.strip().strip("'\"")
    if not raw:
        return ""
    if "'" in raw:
        raw = raw.split("'", 1)[1].rstrip("'")
    if "/" in raw:
        raw = raw.rsplit("/", 1)[-1]
    if "." in raw:
        raw = raw.split(".")[-1]
    if raw.endswith("_C"):
        raw = raw[:-2]
    return raw


def _humanize_slug(slug: str) -> str:
    s = re.sub(r"^(BP_|SM_|VM_|UI_)", "", slug)
    s = re.sub(r"_\d+$", "", s)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)
    return s.replace("_", " ").strip()


def _world_to_map(wx: float, wy: float) -> Tuple[float, float]:
    mx = ((wx - (AREA_CENTER_X - AREA_EXTENT)) / (2.0 * AREA_EXTENT)) * 1000.0
    my = ((wy - (AREA_CENTER_Y - AREA_EXTENT)) / (2.0 * AREA_EXTENT)) * 1000.0
    return (round(max(0.0, min(1000.0, mx)), 2), round(max(0.0, min(1000.0, my)), 2))


def _load_json(name: str) -> Any:
    path = EXPORTS_DIR / name
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _find_root_locs(persistent: List[Dict[str, Any]]) -> Dict[str, Tuple[float, float]]:
    """Build mapping from actor Outer ObjectName -> RootComponent (or non-attach) RelativeLocation."""
    candidates: Dict[str, List[Tuple[int, float, float]]] = {}
    for exp in persistent:
        props = exp.get("Properties")
        outer = exp.get("Outer")
        if not isinstance(props, dict) or not isinstance(outer, dict):
            continue
        loc = props.get("RelativeLocation")
        if not isinstance(loc, dict) or "X" not in loc or "Y" not in loc:
            continue
        on = str(outer.get("ObjectName") or "")
        if not on:
            continue
        nm = str(exp.get("Name") or "")
        has_parent = "AttachParent" in props and props["AttachParent"] is not None
        priority = 3
        if not has_parent and nm in ("DefaultSceneRoot", "Scene", "RootComponent"):
            priority = 0
        elif not has_parent:
            priority = 1
        elif nm in ("DefaultSceneRoot", "Scene", "RootComponent"):
            priority = 2
        candidates.setdefault(on, []).append((priority, float(loc["X"]), float(loc["Y"])))

    out: Dict[str, Tuple[float, float]] = {}
    for on, lst in candidates.items():
        lst.sort(key=lambda item: item[0])
        out[on] = (lst[0][1], lst[0][2])
    return out


def _nearest_region_label(x: float, y: float, villages: List[Tuple[str, float, float]]) -> str:
    if not villages:
        return "Karvenia"
    best_name, best_d = min(
        ((nm, math.hypot(x - vx, y - vy)) for nm, vx, vy in villages),
        key=lambda it: it[1],
    )
    if best_d < 130.0:
        return f"Near {best_name}"
    if y < 380:
        return "Northern Highlands" if x > 480 else "Crimson Valley"
    if y > 740 and x > 560:
        return "Southern Coast & Marsh"
    if x < 420 and y < 560:
        return "Western Heartlands"
    return "Karvenia"


def _quest_region(title: str, ppath: str, desc: str, steps: List[str]) -> str:
    haystack = " ".join([title, ppath, desc, *steps]).lower()
    for village in ("haerndean", "padstow", "bradford", "blackridgepool", "horndean", "crasmere", "farnworth"):
        if village in haystack:
            return village.capitalize()
    return "Karvenia"


def build_sidequest_pack() -> Tuple[Dict[str, Any], Tuple[float, float]]:
    items_raw = _load_json("bw_items.json")
    crafting_raw = _load_json("bw_crafting.json")
    placeables_raw = _load_json("bw_placeables.json")
    tech_raw = _load_json("bw_techtree.json")
    quests_raw = _load_json("bw_quests.json")
    villages_raw = _load_json("bw_villages.json")
    persistent = _load_json("karvenia_persistent.json")

    existing_icons: set[str] = (
        {p.name for p in ICONS_DIR.iterdir() if p.is_file()}
        if ICONS_DIR.is_dir()
        else set()
    )

    def _bw_icon(slug: str, prefix: str = "item") -> str:
        if not slug:
            return ""
        cand = f"{prefix}_{slug}.webp"
        if cand in existing_icons:
            return f"/api/sidequest/icons/bellwright/{cand}"
        alt_prefix = "build" if prefix == "item" else "item"
        cand2 = f"{alt_prefix}_{slug}.webp"
        if cand2 in existing_icons:
            return f"/api/sidequest/icons/bellwright/{cand2}"
        return ""

    # 1. Lookup tables: class slug -> display name / description
    item_names: Dict[str, str] = {}
    item_cats: Dict[str, str] = {}
    for pkg in items_raw:
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            cls_name = _class_basename(exp.get("Name"))
            if cls_name.startswith("Default__"):
                cls_name = cls_name[len("Default__") :]
            nm = _text(props.get("Name"))
            if cls_name and nm:
                item_names[cls_name] = nm
                cat = _class_basename(props.get("Category"))
                if cat:
                    item_cats[cls_name] = _humanize_slug(cat)

    station_names: Dict[str, str] = {}
    for pkg in crafting_raw:
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            if not exp.get("Name", "").startswith("Default__"):
                continue
            cls_name = exp["Name"][len("Default__") :].removesuffix("_C")
            tname = _text(props.get("TechtreeName")) or _text(props.get("DisplayName")) or _humanize_slug(cls_name)
            if cls_name and tname:
                station_names[cls_name] = tname

    placeable_info: Dict[str, Tuple[str, str]] = {}
    for pkg in placeables_raw:
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            if not exp.get("Name", "").startswith("Default__"):
                continue
            cls_name = exp["Name"][len("Default__") :].removesuffix("_C")
            nm = _text(props.get("Name")) or _humanize_slug(cls_name)
            desc = _text(props.get("Description"))
            placeable_info[cls_name] = (nm, desc)

    # 2. Recipes from bw_items.json (skip Broken / system repair recipes)
    recipes: List[Dict[str, Any]] = []
    seen_recipes: set[str] = set()
    for pkg in items_raw:
        ppath = pkg.get("PackagePath", "")
        if "/BrokenItems/" in ppath or "Broken" in ppath:
            continue
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            inst = props.get("InstancedRecipes")
            if not isinstance(inst, list) or not inst:
                continue
            item_name = _text(props.get("Name"))
            if not item_name:
                continue
            item_cat = _humanize_slug(_class_basename(props.get("Category"))) or "Crafted Goods"
            for r_idx, rec in enumerate(inst):
                if not isinstance(rec, dict) or rec.get("bIsSystemRecipe"):
                    continue
                ings = []
                for inp in rec.get("Inputs") or []:
                    if not isinstance(inp, dict):
                        continue
                    ing_slug = _class_basename(inp.get("Key"))
                    ing_name = item_names.get(ing_slug) or _humanize_slug(ing_slug)
                    qty = float(inp.get("Value") or 1.0)
                    if ing_name and qty > 0:
                        ings.append({"item_name": ing_name, "qty": qty})
                if not ings:
                    continue
                st_slug = _class_basename(rec.get("Category"))
                station = station_names.get(st_slug) or _humanize_slug(st_slug) or "Workbench"
                skill_val = rec.get("SkillRequiredValue")
                skill_req = f"Crafting {skill_val}" if skill_val else ""
                rec_title = item_name if item_name.lower() not in seen_recipes else f"{item_name} ({station})"
                if rec_title.lower() in seen_recipes:
                    continue
                seen_recipes.add(rec_title.lower())
                item_slug = _class_basename(exp.get("Name")).replace("Default__", "").removesuffix("_C")
                src_key = f"bw-item:{_class_basename(exp.get('Name')).replace('Default__', '')}:{r_idx}"
                icon_u = _bw_icon(item_slug, "item") or _bw_icon(_class_basename(props.get("Category")).removesuffix("_C"), "item")
                recipes.append(
                    {
                        "source_key": src_key,
                        "name": rec_title,
                        "category": item_cat,
                        "station": station,
                        "skill_req": skill_req,
                        "output_qty": float(rec.get("Quantity") or 1.0),
                        "craft_time_sec": int(float(rec.get("CraftingTime") or 10)),
                        "ingredients": ings,
                        "gather_sources": [],
                        "notes": f"Extracted from {ppath.split('/')[-1].replace('.uasset', '')}",
                        "icon_url": icon_u,
                    }
                )

    # 3. Tech Tree nodes from bw_techtree.json
    tech_names_by_slug: Dict[str, str] = {}
    tech_raw_entries: List[Tuple[str, str, Dict[str, Any]]] = []
    for pkg in tech_raw:
        ppath = pkg.get("PackagePath", "")
        if "TechTreeEditor" in ppath:
            continue
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            if not exp.get("Name", "").startswith("Default__"):
                continue
            slug = exp["Name"][len("Default__") :].removesuffix("_C")
            if props.get("bHidden"):
                continue
            display = _text(props.get("Name"))
            desc = _text(props.get("Description"))
            if not display:
                cinfo = props.get("CachedDisplayInfo") or {}
                for bldg in cinfo.get("BuildingTemplates") or []:
                    bslug = _class_basename(bldg)
                    if bslug in placeable_info:
                        display, pdesc = placeable_info[bslug]
                        desc = desc or pdesc
                        break
            if not display:
                display = item_names.get(slug) or (placeable_info.get(slug, ("", ""))[0]) or _humanize_slug(slug)
            tech_names_by_slug[slug] = display
            tech_raw_entries.append((ppath, slug, props))

    tech_nodes: List[Dict[str, Any]] = []
    seen_tech: set[str] = set()
    for ppath, slug, props in tech_raw_entries:
        display = tech_names_by_slug.get(slug) or _humanize_slug(slug)
        if not display or display.lower() in seen_tech:
            continue
        seen_tech.add(display.lower())
        age_num = int(props.get("TechnologicalAge") or 1)
        tier = f"Age {max(1, age_num)}"
        parts = ppath.split("TechTree/")[-1].split("/")
        cat = _humanize_slug(parts[0]) if len(parts) > 1 else "General"
        if cat == "Town Building":
            cat = "Buildings"
        elif cat == "Intermediary":
            cat = "Materials"

        prereqs = []
        for req in props.get("Requirements") or []:
            rslug = _class_basename(req)
            if rslug and rslug != slug:
                prereqs.append(tech_names_by_slug.get(rslug) or _humanize_slug(rslug))
        prereq_str = ", ".join(dict.fromkeys(prereqs))[:120]

        mats = []
        for rc in props.get("ResearchCost") or []:
            if isinstance(rc, dict):
                mslug = _class_basename(rc.get("Key"))
                mnm = item_names.get(mslug) or _humanize_slug(mslug)
                qty = int(rc.get("Value") or 1)
                if mnm:
                    mats.append(f"{mnm} x{qty}")
        coins = int(props.get("CoinsCost") or 0)
        if coins > 0:
            mats.append(f"Gold x{coins}")
        mat_summary = ", ".join(mats)[:200]

        desc = _text(props.get("Description"))
        if not desc and slug in placeable_info:
            desc = placeable_info[slug][1]

        tech_icon = _bw_icon(slug, "item")
        if not tech_icon:
            cinfo = props.get("CachedDisplayInfo") or {}
            for bldg in cinfo.get("BuildingTemplates") or []:
                tech_icon = _bw_icon(_class_basename(bldg), "build")
                if tech_icon:
                    break
            if not tech_icon:
                for itm in cinfo.get("UnlockItems") or cinfo.get("Items") or []:
                    tech_icon = _bw_icon(_class_basename(itm), "item")
                    if tech_icon:
                        break

        tech_nodes.append(
            {
                "source_key": f"bw-tech:{slug}",
                "name": display,
                "tier": tier,
                "category": cat,
                "prereq": prereq_str,
                "materials_required": bool(mats),
                "material_summary": mat_summary,
                "description": desc[:400],
                "icon_url": tech_icon,
            }
        )

    # 4. Quests from bw_quests.json (MistChainQuest packages + their Subquest steps)
    subquest_labels: Dict[str, str] = {}
    for pkg in quests_raw:
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            if not exp.get("Name", "").startswith("Default__"):
                continue
            slug = exp["Name"][len("Default__") :].removesuffix("_C")
            lbl = (
                _text(props.get("Title"))
                or _text(props.get("BuildTaskDescription"))
                or _text(props.get("Description"))
                or _humanize_slug(slug)
            )
            # Clean placeholder {Structure} using StructureClass if available
            if "{Structure}" in lbl and props.get("StructureClass"):
                snm = _humanize_slug(_class_basename(props.get("StructureClass")))
                lbl = lbl.replace("{Structure}", snm)
            subquest_labels[slug] = lbl[:140]

    quests: List[Dict[str, Any]] = []
    seen_quests: set[str] = set()
    for pkg in quests_raw:
        ppath = pkg.get("PackagePath", "")
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            if not isinstance(props.get("Subquests"), list):
                continue
            title = _text(props.get("Title"))
            if not title:
                continue
            slug = exp["Name"].removeprefix("Default__").removesuffix("_C")
            if title.lower() in seen_quests:
                continue
            seen_quests.add(title.lower())
            qtype = "main" if props.get("bMainStoryQuest") else "side"
            rel_path = ppath.split("Quests/")[-1]
            top_dir = rel_path.split("/")[0] if "/" in rel_path else "SideQuests"
            act_group = (
                "Village Liberation"
                if "Liberation" in top_dir
                else ("Main Story" if qtype == "main" or "MainQuest" in top_dir else "Side Quests")
            )
            steps = []
            for sq in props.get("Subquests") or []:
                if isinstance(sq, dict):
                    sslug = _class_basename(sq.get("QuestClass"))
                    st_txt = subquest_labels.get(sslug) or _humanize_slug(sslug)
                    if st_txt:
                        steps.append(st_txt)
            renown = int(props.get("RenownReward") or 0)
            rewards = f"+{renown} Renown" if renown > 0 else ""
            qdesc = _text(props.get("Description"))[:500]
            qregion = _quest_region(title, ppath, qdesc, steps)
            quests.append(
                {
                    "source_key": f"bw-quest:{slug}",
                    "title": title,
                    "quest_type": qtype,
                    "act_or_group": act_group,
                    "region": qregion,
                    "giver": "",
                    "prereq": "",
                    "rewards": rewards,
                    "steps": steps or ["Complete quest objectives"],
                    "notes": qdesc,
                }
            )

    # 5. Villages, Resource Nodes, Bandit Camps & Wildlife from karvenia_persistent.json
    village_meta: Dict[str, str] = {}
    for pkg in villages_raw:
        for exp in pkg.get("Exports", []):
            props = exp.get("Properties") or {}
            vn = _text(props.get("VillageName"))
            if vn:
                vslug = _class_basename(exp.get("Name"))
                village_meta[vslug] = vn

    locs_by_outer = _find_root_locs(persistent)
    pins: List[Dict[str, Any]] = []
    village_coords: List[Tuple[str, float, float]] = []
    haerndean_map_xy = (500.0, 500.0)

    # 5a. Villages
    for exp in persistent:
        if exp.get("Type") != "MistNeutralVillageComponent":
            continue
        props = exp.get("Properties") or {}
        vprof = _class_basename(props.get("VillageProfile"))
        vname = village_meta.get(vprof) or vprof.replace("VillageProfile", "")
        actor_ref = str((exp.get("Outer") or {}).get("ObjectName") or "")
        wloc = locs_by_outer.get(actor_ref)
        if not wloc:
            continue
        mx, my = _world_to_map(wloc[0], wloc[1])
        village_coords.append((vname, mx, my))
        if vname.lower() == "haerndean":
            haerndean_map_xy = (mx, my)
        pins.append(
            {
                "source_key": f"bw-village:{vprof}",
                "title": vname,
                "group_name": "Settlements & POIs",
                "category": "Village",
                "region": vname,
                "x": mx,
                "y": my,
                "description": f"Liberatable village of {vname}. Recruit villagers & establish trade routes.",
                "difficulty": "",
            }
        )

    # 5b. All 339 Resource Map Icons (Ore veins, Herbs, Peat, Mud, Reeds)
    for exp in persistent:
        if exp.get("Type") != "MistResourceMapIcon":
            continue
        props = exp.get("Properties") or {}
        ref = f"MistResourceMapIcon'Karvenia_08:PersistentLevel.{exp['Name']}'"
        wloc = locs_by_outer.get(ref)
        if not wloc:
            continue
        harv_list = props.get("Harvestables") or []
        if not harv_list:
            continue
        hslug = _class_basename(harv_list[0]) + "_C"
        title, cat, grp = _HARVESTABLE_LABELS.get(
            hslug,
            (_humanize_slug(hslug), _humanize_slug(hslug), "Ore & Mining"),
        )
        mx, my = _world_to_map(wloc[0], wloc[1])
        reg = _nearest_region_label(mx, my, village_coords)
        pins.append(
            {
                "source_key": f"bw-rmi:{exp['Name']}",
                "title": f"{title} ({reg.replace('Near ', '')})",
                "group_name": grp,
                "category": cat,
                "region": reg,
                "x": mx,
                "y": my,
                "description": f"Exact Karvenia world resource deposit extracted from {hslug.removesuffix('_C')}.",
                "difficulty": "",
            }
        )

    # 5c. Bandit Camps & Brigand Strongholds
    seen_bandit_actors: set[str] = set()
    for exp in persistent:
        if exp.get("Type") != "MistBanditCampComponent":
            continue
        actor_ref = str((exp.get("Outer") or {}).get("ObjectName") or "")
        if not actor_ref or actor_ref in seen_bandit_actors:
            continue
        seen_bandit_actors.add(actor_ref)
        wloc = locs_by_outer.get(actor_ref)
        if not wloc or (abs(wloc[0]) < 1500 and abs(wloc[1]) < 1500):
            continue
        raw_actor = actor_ref.split(".")[-1].split("_UAID")[0].rstrip("'")
        low = raw_actor.lower()
        if "brigandhq" in low:
            title, cat, diff = ("Brigand Headquarters", "Brigand HQ", "Boss / Raid")
        elif "brigandprison" in low:
            title, cat, diff = ("Brigand Prison", "Brigand Stronghold", "Hard")
        elif "big_robbers" in low or "large" in low:
            title, cat, diff = ("Large Bandit Camp", "Bandit Camp", "Hard")
        elif "mid_robbers" in low or "tower" in low:
            title, cat, diff = ("Fortified Bandit Camp", "Bandit Camp", "Medium")
        else:
            title, cat, diff = ("Bandit Camp", "Bandit Camp", "Standard")
        mx, my = _world_to_map(wloc[0], wloc[1])
        reg = _nearest_region_label(mx, my, village_coords)
        pins.append(
            {
                "source_key": f"bw-camp:{actor_ref.split('.')[-1].rstrip(chr(39))}",
                "title": f"{title} ({reg.replace('Near ', '')})",
                "group_name": "Bandit Camps",
                "category": cat,
                "region": reg,
                "x": mx,
                "y": my,
                "description": f"Enemy encampment ({raw_actor}).",
                "difficulty": diff,
            }
        )

    # 5d. Wildlife Spawners
    for exp in persistent:
        etype = str(exp.get("Type") or "")
        if etype not in _SPAWNER_LABELS:
            continue
        actor_ref = f"{etype}'Karvenia_08:PersistentLevel.{exp['Name']}'"
        wloc = locs_by_outer.get(actor_ref)
        if not wloc:
            continue
        title, cat = _SPAWNER_LABELS[etype]
        mx, my = _world_to_map(wloc[0], wloc[1])
        reg = _nearest_region_label(mx, my, village_coords)
        pins.append(
            {
                "source_key": f"bw-wild:{exp['Name']}",
                "title": title,
                "group_name": "Wildlife",
                "category": cat,
                "region": reg,
                "x": mx,
                "y": my,
                "description": f"Wildlife hunting zone ({cat}).",
                "difficulty": "",
            }
        )

    # 5e. Town Traders, Herbalists, Blacksmiths & Trading Posts
    _SHOP_TYPES = {
        "HerbalistHouse_C": ("Herbalist Shop", "Herbalist"),
        "VillageProduction_Blacksmith_02_C": ("Village Blacksmith", "Blacksmith"),
        "VillageProduction_Blacksmith_01_C": ("Village Blacksmith", "Blacksmith"),
        "Tavern_C": ("Village Tavern", "Tavern"),
    }
    for exp in persistent:
        etype = str(exp.get("Type") or "")
        if etype in _SHOP_TYPES:
            actor_ref = f"{etype}'Karvenia_08:PersistentLevel.{exp['Name']}'"
            wloc = locs_by_outer.get(actor_ref)
            if not wloc or (abs(wloc[0]) < 1500 and abs(wloc[1]) < 1500):
                continue
            label, cat = _SHOP_TYPES[etype]
            mx, my = _world_to_map(wloc[0], wloc[1])
            reg = _nearest_region_label(mx, my, village_coords)
            pins.append(
                {
                    "source_key": f"bw-shop:{exp['Name']}",
                    "title": f"{label} ({reg.replace('Near ', '')})",
                    "group_name": "Traders & Villagers",
                    "category": cat,
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "description": f"Settlement merchant / crafting vendor ({cat}).",
                    "difficulty": "",
                }
            )

    # 5f. Quest POIs (QuestPOI / QuestPoi actors in Karvenia_08)
    for exp in persistent:
        etype = str(exp.get("Type") or "")
        if "questpoi" not in etype.lower():
            continue
        actor_ref = f"{etype}'Karvenia_08:PersistentLevel.{exp['Name']}'"
        wloc = locs_by_outer.get(actor_ref)
        if not wloc or (abs(wloc[0]) < 1500 and abs(wloc[1]) < 1500):
            continue
        raw_qname = etype.removesuffix("_C")
        raw_qname = re.sub(r"_?Quest_?POI", "", raw_qname, flags=re.IGNORECASE)
        qlabel = _humanize_slug(raw_qname) or "Quest Location"
        mx, my = _world_to_map(wloc[0], wloc[1])
        reg = _nearest_region_label(mx, my, village_coords)
        pins.append(
            {
                "source_key": f"bw-qpoi:{exp['Name']}",
                "title": qlabel,
                "group_name": "Quests & Events",
                "category": "Quest Location",
                "region": reg,
                "x": mx,
                "y": my,
                "description": f"Quest point of interest ({qlabel}).",
                "difficulty": "",
            }
        )

    pack = {
        "pins": pins,
        "recipes": recipes,
        "tech_nodes": tech_nodes,
        "quests": quests,
    }
    return pack, haerndean_map_xy


def main() -> None:
    src_map = EXPORTS_DIR / "bellwright_karvenia_4k.webp"
    if not src_map.is_file():
        raise FileNotFoundError(f"Missing 4K map image: {src_map}")
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    dst_map = MAPS_DIR / "bellwright_karvenia.webp"
    shutil.copy2(src_map, dst_map)

    pack, (haer_x, haer_y) = build_sidequest_pack()
    pack_path = EXPORTS_DIR / "bellwright_sidequest_pack.json"
    pack_bytes = json.dumps(pack, indent=2).encode("utf-8")
    pack_path.write_bytes(pack_bytes)

    cal = SidequestCoordCalibration(
        enabled=True,
        mode="two_point",
        p1_label="Karvenia Bounds NW",
        p1_world_x=AREA_CENTER_X - AREA_EXTENT,
        p1_world_y=AREA_CENTER_Y - AREA_EXTENT,
        p1_map_x=0.0,
        p1_map_y=0.0,
        p2_label="Karvenia Bounds SE",
        p2_world_x=AREA_CENTER_X + AREA_EXTENT,
        p2_world_y=AREA_CENTER_Y + AREA_EXTENT,
        p2_map_x=1000.0,
        p2_map_y=1000.0,
    )

    conn = get_sidequest_connection()
    try:
        update_game(
            conn,
            "bellwright",
            {
                "map_image_url": "/api/sidequest/maps/bellwright_karvenia.webp",
                "map_mode": "custom_image",
                "base_x": haer_x,
                "base_y": haer_y,
                "base_label": "Haerndean",
                "coord_calibration": cal,
            },
        )
        # Clear legacy hand-seeded pins/recipes/tech/quests that have no source_key and were untouched (not found/unlocked/custom)
        conn.execute("DELETE FROM sq_pins WHERE game_id = 'bellwright' AND source_key = '' AND is_custom = 0 AND found = 0")
        conn.execute("DELETE FROM sq_recipes WHERE game_id = 'bellwright' AND source_key = ''")
        conn.execute("DELETE FROM sq_tech_nodes WHERE game_id = 'bellwright' AND source_key = '' AND unlocked = 0")
        conn.execute("DELETE FROM sq_quests WHERE game_id = 'bellwright' AND source_key = '' AND status = 'not_started'")
        conn.commit()

        res = commit_import_file(
            conn,
            game_id="bellwright",
            raw_bytes=pack_bytes,
            filename="bellwright_sidequest_pack.json",
            options=SidequestImportCommitOptions(
                target_kind="pack",
                coord_mode="direct",
                replace_unmatched_imported=True,
            ),
            calibration=cal,
        )
        print("INGEST COMPLETE:", res.model_dump())
    finally:
        conn.close()


if __name__ == "__main__":
    main()
