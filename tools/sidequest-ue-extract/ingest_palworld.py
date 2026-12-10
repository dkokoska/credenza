"""Ingest real Palworld UE5 CUE4Parse exports into Sidequest."""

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
ICONS_DIR = BACKEND_DIR / "sidequest_icons" / "palworld"

sys.path.insert(0, str(BACKEND_DIR))

from app.apps.sidequest.db import (  # noqa: E402
    _slugify,
    create_game,
    get_sidequest_connection,
    set_game_data,
    update_game,
)
from app.apps.sidequest.importer import commit_import_file  # noqa: E402
from app.apps.sidequest.models import (  # noqa: E402
    SidequestCoordCalibration,
    SidequestImportCommitOptions,
)

# Exact MainMap & Tree bounds from DT_WorldMapUIData
MAIN_MIN_X = -1099400.0
MAIN_MAX_X = 349400.0
MAIN_MIN_Y = -724400.0
MAIN_MAX_Y = 724400.0

TREE_MIN_X = 347351.5
TREE_MAX_X = 689148.5
TREE_MIN_Y = -818197.0
TREE_MAX_Y = -476400.0

_BAD_TEXT_MARKERS = {"en text", "en_text", "none", "test", "dummy", "rowname"}

_BOSS_TOWER_META: Dict[str, Tuple[str, str, str]] = {
    "GrassBoss": ("Rayne Syndicate Tower", "Zoe & Grizzbolt", "Lv 10"),
    "ForestBoss": ("Free Pal Alliance Tower", "Lily & Lyleen", "Lv 25"),
    "ElectricBoss": ("Brothers of the Eternal Pyre Tower", "Axel & Orserk", "Lv 40"),
    "DesertBoss": ("PIDF Tower", "Marcus & Faleris", "Lv 45"),
    "SnowBoss": ("PAL Genetic Research Unit Tower", "Victor & Shadowbeak", "Lv 50"),
    "SakurajimaBoss": ("Moonflower Tower", "Saya & Selyne", "Lv 55"),
    "VikingBoss": ("Feybreak Tower", "Bjorn & Bastigor", "Lv 60"),
    "SorajimaBoss": ("Sky Island Tower", "Sorajima Boss", "Lv 55"),
    "KingWhale": ("King Whale Arena Tower", "King Whale", "Lv 60"),
    "WorldTreeBoss": ("World Tree Final Sanctum", "World Tree Guardian", "Lv 65"),
    "WorldTreeMiddleBoss1": ("World Tree Root Spire I", "Root Guardian", "Lv 62"),
    "WorldTreeMiddleBoss2": ("World Tree Root Spire II", "Root Guardian", "Lv 62"),
    "WorldTreeMiddleBoss3": ("World Tree Root Spire III", "Root Guardian", "Lv 62"),
}

_DUNGEON_BIOME_INFO: Dict[str, Tuple[str, str]] = {
    "Grass1": ("Hillside Cavern", "Lv 13"),
    "Forest": ("Sacred Grove Cavern", "Lv 29"),
    "Desert": ("Sand Dunes Cavern", "Lv 38"),
    "Volcano": ("Volcanic Cavern", "Lv 40"),
    "Snow": ("Sacred Mountain Cavern", "Lv 45"),
    "Sakura": ("Sakurajima Cavern", "Lv 52"),
    "Viking": ("Feybreak Cavern (West)", "Lv 58"),
    "Viking_B": ("Feybreak Cavern (South)", "Lv 59"),
    "Viking_C": ("Feybreak Cavern (East)", "Lv 57"),
    "Skyland": ("Celestial Island Cavern", "Lv 56"),
    "Yakushima": ("Sealed Shrine Cavern", "Lv 55"),
}

_TOWER_PAL_ICONS: Dict[str, str] = {
    "GrassBoss": "ElecPanda",
    "ForestBoss": "LilyQueen",
    "ElectricBoss": "ThunderDragonMan",
    "DesertBoss": "Horus",
    "SnowBoss": "BlackGriffon",
    "SakurajimaBoss": "MoonQueen",
    "VikingBoss": "WhiteTiger",
}

_BASE_CATEGORY_MAP: Dict[str, str] = {
    "Product_Repair": "Base: Crafting & Production",
    "Weapon": "Base: Crafting & Production",
    "PalCaptureItem": "Base: Crafting & Production",
    "Refine": "Base: Crafting & Production",
    "Medicine": "Base: Crafting & Production",
    "Cooking": "Base: Crafting & Production",
    "Milling_Crusher": "Base: Crafting & Production",
    "Ancient": "Base: Crafting & Production",
    "Deforest_Mining": "Base: Mining & Farming",
    "Farm": "Base: Mining & Farming",
    "FishingPond": "Base: Mining & Farming",
    "PalManagement": "Base: Pal & Breeding",
    "PalTraining": "Base: Pal & Breeding",
    "PalOther": "Base: Pal & Breeding",
    "FeedBox": "Base: Pal & Breeding",
    "Health": "Base: Pal & Breeding",
    "EfficiencEnhancement": "Base: Pal & Breeding",
    "Chest": "Base: Storage & Power",
    "StorageFurniture": "Base: Storage & Power",
    "Electricity": "Base: Storage & Power",
    "Barieer": "Base: Defenses",
    "Interception": "Base: Defenses",
    "Wood": "Base: Structures",
    "Stone": "Base: Structures",
    "Metal": "Base: Structures",
    "Glass": "Base: Structures",
    "JapaneseStyle": "Base: Structures",
    "Ceiling": "Base: Structures",
}

_WORK_SUITABILITY_LABELS: Dict[str, str] = {
    "EmitFlame": "Kindling",
    "Watering": "Watering",
    "Seeding": "Planting",
    "GenerateElectricity": "Electricity",
    "Handcraft": "Handiwork",
    "Collection": "Gathering",
    "Deforest": "Lumbering",
    "Mining": "Mining",
    "OilExtraction": "Oil Extraction",
    "ProductMedicine": "Medicine",
    "Cool": "Cooling",
    "Transport": "Transporting",
    "MonsterFarm": "Farming",
}


def _load_json(name: str) -> Any:
    with open(EXPORTS_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


def _load_tables(name: str) -> Dict[str, Dict[str, Any]]:
    data = _load_json(name)
    out: Dict[str, Dict[str, Any]] = {}
    for entry in data:
        for exp in entry.get("Exports") or []:
            if "Rows" in exp and isinstance(exp["Rows"], dict):
                out[exp["Name"]] = exp["Rows"]
    return out


def _world_to_map(wx: float, wy: float) -> Tuple[float, float]:
    """Convert Palworld MainMap UE world (X=North, Y=East) to [0, 1000] map coords."""
    u = (wy - MAIN_MIN_Y) / (MAIN_MAX_Y - MAIN_MIN_Y)
    v = 1.0 - (wx - MAIN_MIN_X) / (MAIN_MAX_X - MAIN_MIN_X)
    return (round(max(0.0, min(1000.0, u * 1000.0)), 2), round(max(0.0, min(1000.0, v * 1000.0)), 2))


def _in_main_map(wx: float, wy: float) -> bool:
    return -1105000.0 <= wx <= 355000.0 and -730000.0 <= wy <= 730000.0


def _in_tree_map(wx: float, wy: float) -> bool:
    return TREE_MIN_X - 5000.0 <= wx <= TREE_MAX_X + 5000.0 and TREE_MIN_Y - 5000.0 <= wy <= TREE_MAX_Y + 5000.0


def _world_to_tree_map(wx: float, wy: float) -> Tuple[float, float]:
    u = (wy - TREE_MIN_Y) / (TREE_MAX_Y - TREE_MIN_Y)
    v = 1.0 - (wx - TREE_MIN_X) / (TREE_MAX_X - TREE_MIN_X)
    return (round(max(0.0, min(1000.0, u * 1000.0)), 2), round(max(0.0, min(1000.0, v * 1000.0)), 2))


def _place_on_layer(wx: float, wy: float) -> Optional[Tuple[str, float, float, str]]:
    """Map UE world coordinates to (map_layer, mx, my, region)."""
    if _in_main_map(wx, wy):
        mx, my = _world_to_map(wx, wy)
        return ("main", mx, my, _region_from_map_xy(mx, my))
    if _in_tree_map(wx, wy):
        mx, my = _world_to_tree_map(wx, wy)
        return ("world_tree", mx, my, "World Tree")
    return None


def _region_from_map_xy(mx: float, my: float) -> str:
    """Classify Palpagos Islands region from verified map coordinates."""
    if mx < 430 and my > 565:
        return "Feybreak Island"
    if 320 <= mx <= 490 and 380 <= my <= 575:
        return "Mount Obsidian"
    if 345 <= mx <= 505 and 210 <= my <= 320:
        return "Sakurajima"
    if 435 <= mx <= 665 and my < 285:
        return "Astral Mountains"
    if mx > 645 and my < 345:
        return "Desiccated Desert"
    if 410 <= mx <= 585 and my > 690:
        return "Southern Archipelago"
    if 610 <= mx <= 725 and 465 <= my <= 575:
        return "Windswept Hills"
    if 525 <= mx <= 615 and 470 <= my <= 605:
        return "Sea Breeze Archipelago"
    if 535 <= mx <= 665 and 355 <= my <= 470:
        return "Bamboo Groves"
    if 650 <= mx <= 775 and 345 <= my <= 465:
        return "Verdant Brook & Marsh"
    if 470 <= mx <= 565 and 315 <= my <= 425:
        return "Forgotten Island"
    if my > 580 and mx > 590:
        return "No. 1 Wildlife Sanctuary"
    if mx < 450 and 300 <= my <= 390:
        return "No. 2 Wildlife Sanctuary"
    if mx > 760 and my < 200:
        return "No. 3 Wildlife Sanctuary"
    return "Palpagos Islands"


def _humanize_slug(slug: str) -> str:
    s = re.sub(r"^(BP_|DT_|BOSS_|U_|Male_|Female_|ITEM_NAME_|MAPOBJECT_NAME_|PAL_NAME_)", "", slug)
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)
    return re.sub(r"_+", " ", s).strip()


class PalworldL10N:
    def __init__(self, l10n_entries: List[Dict[str, Any]]) -> None:
        self.by_table: Dict[str, Dict[str, str]] = {}
        self.all: Dict[str, str] = {}
        self.all_lower: Dict[str, str] = {}

        # Load base tables first, then /L10N/en/ overrides so English L10N always wins
        ordered = sorted(
            l10n_entries,
            key=lambda e: 1 if "/L10N/en/" in str(e.get("PackagePath") or "") else 0,
        )
        for entry in ordered:
            for exp in entry.get("Exports") or []:
                tname = str(exp.get("Name") or "")
                rows = exp.get("Rows") or {}
                if not isinstance(rows, dict):
                    continue
                bucket = self.by_table.setdefault(tname, {})
                for k, v in rows.items():
                    td = v.get("TextData") if isinstance(v, dict) else None
                    if not isinstance(td, dict):
                        continue
                    txt = str(td.get("LocalizedString") or td.get("SourceString") or "").strip()
                    if not txt or txt.lower() in _BAD_TEXT_MARKERS:
                        continue
                    bucket[k] = txt
                    bucket.setdefault(k.lower(), txt)
                    self.all[k] = txt
                    self.all_lower[k.lower()] = txt

    def lookup(self, key: str, *tables: str) -> str:
        if not key or key == "None":
            return ""
        kl = key.lower()
        for t in tables:
            b = self.by_table.get(t)
            if b:
                if key in b:
                    return b[key]
                if kl in b:
                    return b[kl]
        return self.all.get(key) or self.all_lower.get(kl) or ""

    def item_name(self, item_id: str, override_key: str = "") -> str:
        if not item_id or item_id == "None":
            return ""
        if override_key and override_key != "None":
            v = self.lookup(override_key, "DT_ItemNameText_Common", "DT_ItemNameText")
            if v:
                return self.clean_text(v)
        v = self.lookup(f"ITEM_NAME_{item_id}", "DT_ItemNameText_Common", "DT_ItemNameText")
        if v:
            return self.clean_text(v)
        v = self.lookup(item_id, "DT_ItemNameText_Common", "DT_ItemNameText")
        if v:
            return self.clean_text(v)
        return _humanize_slug(item_id)

    def item_desc(self, item_id: str, override_key: str = "") -> str:
        if override_key and override_key != "None":
            v = self.lookup(override_key, "DT_ItemDescriptionText_Common", "DT_ItemDescriptionText")
            if v:
                return self.clean_text(v)
        v = self.lookup(f"ITEM_DESC_{item_id}", "DT_ItemDescriptionText_Common", "DT_ItemDescriptionText")
        return self.clean_text(v) if v else ""

    def map_obj_name(self, obj_id: str) -> str:
        if not obj_id or obj_id == "None":
            return ""
        v = self.lookup(
            f"MAPOBJECT_NAME_{obj_id}",
            "DT_MapObjectNameText_Common",
            "DT_MapObjectNameText",
        ) or self.lookup(obj_id, "DT_MapObjectNameText_Common", "DT_MapObjectNameText")
        return self.clean_text(v) if v else _humanize_slug(obj_id)

    def pal_name(self, char_id: str) -> str:
        if not char_id or char_id == "None":
            return ""
        base = char_id[5:] if char_id.startswith("BOSS_") else char_id
        v = self.lookup(f"PAL_NAME_{base}", "DT_PalNameText_Common", "DT_PalNameText")
        if not v:
            v = self.lookup(f"PAL_NAME_{char_id}", "DT_PalNameText_Common", "DT_PalNameText")
        return self.clean_text(v) if v else _humanize_slug(base)

    def boss_title(self, char_id: str) -> str:
        base = char_id[5:] if char_id.startswith("BOSS_") else char_id
        v = self.lookup(f"BOSS_NAME_{base}", "DT_NamePrefixText_Common", "DT_UI_Common_Text_Common")
        return self.clean_text(v) if v else ""

    def clean_text(self, text: str, depth: int = 0) -> str:
        if not text or depth > 3:
            return ""
        s = text.replace("\r\n", "\n").replace("\r", "\n")

        def _repl_tag(match: re.Match[str]) -> str:
            tag = match.group(1).lower()
            ident = match.group(2).strip()
            if tag == "mapobjectname":
                return self.map_obj_name(ident)
            if tag == "itemname":
                return self.item_name(ident)
            if tag in ("charactername", "palname"):
                return self.pal_name(ident)
            if tag == "humanname":
                return self.lookup(f"HUMAN_NAME_{ident}", "DT_HumanNameText_Common") or _humanize_slug(ident)
            return self.lookup(ident) or _humanize_slug(ident)

        s = re.sub(r"<([A-Za-z0-9_]+)\s+id=\|([^|>]+)\|/>", _repl_tag, s)
        s = re.sub(r"</?>", "", s)
        s = re.sub(r"<[^>]+>", "", s)
        s = re.sub(r"[ \t]+\n", "\n", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return s.strip()


def _resolve_root_actor_xy(exps: List[Dict[str, Any]]) -> Dict[str, Tuple[float, float]]:
    """Build mapping Actor ObjectPath/Name -> (wx, wy) resolving AttachParent chains."""
    comps: Dict[str, Dict[str, Any]] = {}
    by_actor_outer: Dict[str, List[str]] = {}
    for e in exps:
        outer = (e.get("Outer") or {}).get("ObjectName", "")
        nm = str(e.get("Name") or "")
        tp = str(e.get("Type") or "")
        if outer and "'" in outer:
            actor_full = outer.split("'", 1)[1].rstrip("'")
            comp_ref = f"{tp}'{actor_full}.{nm}'"
            comps[comp_ref] = e
            by_actor_outer.setdefault(outer, []).append(comp_ref)

    cache: Dict[str, Optional[Tuple[float, float]]] = {}

    def walk(ref: str, seen: set[str]) -> Optional[Tuple[float, float]]:
        if ref in cache:
            return cache[ref]
        if not ref or ref in seen:
            return None
        seen.add(ref)
        c = comps.get(ref)
        if not c:
            return None
        cp = c.get("Properties") or {}
        rl = cp.get("RelativeLocation") or {}
        has_rl = isinstance(rl, dict) and ("X" in rl or "Y" in rl)
        x = float(rl.get("X", 0.0) or 0.0) if has_rl else 0.0
        y = float(rl.get("Y", 0.0) or 0.0) if has_rl else 0.0
        ap = (cp.get("AttachParent") or {}).get("ObjectName", "")
        if ap:
            pxy = walk(ap, seen)
            if pxy is None and not has_rl:
                cache[ref] = None
                return None
            if pxy is not None:
                x += pxy[0]
                y += pxy[1]
        elif not has_rl:
            cache[ref] = None
            return None
        cache[ref] = (x, y)
        return cache[ref]

    out: Dict[str, Tuple[float, float]] = {}
    for e in exps:
        tp = str(e.get("Type") or "")
        nm = str(e.get("Name") or "")
        if not tp or not nm:
            continue
        props = e.get("Properties") or {}
        rc = (props.get("RootComponent") or {}).get("ObjectName", "")
        xy = walk(rc, set()) if rc else None
        if xy is None:
            full_outer = f"{tp}'PL_MainWorld5:PersistentLevel.{nm}'"
            for ck in by_actor_outer.get(full_outer, []):
                xy = walk(ck, set())
                if xy is not None:
                    break
        if xy is not None:
            out[nm] = xy
    return out


def _recipe_station(item_row: Dict[str, Any], rec_id: str) -> Tuple[str, str]:
    """Return (category, station) for a Palworld DT_ItemRecipeDataTable row."""
    type_a = str(item_row.get("TypeA") or "")
    type_b = str(item_row.get("TypeB") or "")
    rank = int(item_row.get("Rank") or 1)
    rid_l = rec_id.lower()

    if "ingot" in rid_l or "charcoal" in rid_l or "hexolite" in rid_l or "plasteel" in rid_l:
        if rank >= 4 or "plasteel" in rid_l or "hexolite" in rid_l:
            return ("Materials", "Electric Furnace")
        if rank >= 2 or "iron" in rid_l:
            return ("Materials", "Improved Furnace")
        return ("Materials", "Primitive Furnace")

    if any(k in rid_l for k in ("pal_crystal", "paldium", "flour", "polymer", "carbonfiber", "circuit", "gunpowder")):
        if rid_l == "pal_crystal_s":
            return ("Materials", "Crusher")
        if "flour" in rid_l:
            return ("Ingredients", "Mill")
        return ("Materials", "Production Assembly Line" if rank >= 3 else "High Quality Workbench")

    if type_b == "EPalItemTypeB::Essential_PalGear":
        return ("Pal Gear", "Pal Gear Workbench")
    if "sphere" in rid_l or type_b == "EPalItemTypeB::Capture":
        if rank >= 5:
            return ("Pal Spheres", "Sphere Assembly Line II")
        if rank >= 3:
            return ("Pal Spheres", "Sphere Assembly Line")
        if rank >= 2:
            return ("Pal Spheres", "Sphere Workbench")
        return ("Pal Spheres", "Primitive Workbench")

    if type_a == "EPalItemTypeA::Food":
        return ("Food & Cooking", "Electric Kitchen" if rank >= 3 else ("Cooking Pot" if rank >= 2 else "Campfire"))
    if type_a in ("EPalItemTypeA::Consume",) and any(k in rid_l for k in ("potion", "medicine", "elixir", "bandage", "mind")):
        return ("Medicine", "Electric Medicine Workbench" if rank >= 3 else "Medieval Medicine Workbench")
    if type_a == "EPalItemTypeA::Weapon" or type_a == "EPalItemTypeA::Ammo":
        cat = "Ammo" if type_a == "EPalItemTypeA::Ammo" else "Weapons & Tools"
        if rank >= 4:
            return (cat, "Weapon Assembly Line II")
        if rank >= 2:
            return (cat, "Weapon Assembly Line")
        return (cat, "Primitive Workbench")
    if type_a in ("EPalItemTypeA::Armor", "EPalItemTypeA::Accessory", "EPalItemTypeA::Glider"):
        cat = "Armor & Shields" if type_a == "EPalItemTypeA::Armor" else "Gear & Accessories"
        if rank >= 4:
            return (cat, "Production Assembly Line II")
        if rank >= 2:
            return (cat, "High Quality Workbench")
        return (cat, "Primitive Workbench")
    if type_a == "EPalItemTypeA::Essential":
        return ("Key Gear", "Primitive Workbench")

    if rank >= 3:
        return ("Materials", "Production Assembly Line")
    if rank >= 2:
        return ("Materials", "High Quality Workbench")
    return ("Materials", "Primitive Workbench")


def _tech_category(row_id: str, row: Dict[str, Any], name: str) -> str:
    if row.get("IsBossTechnology"):
        return "Ancient Technology"
    hay = f"{row_id} {name}".lower()
    if any(k in hay for k in ("sphere", "launcher", "module", "homing")):
        return "Spheres & Capture"
    if any(k in hay for k in ("saddle", "harness", "gloves", "necklace", "collar", "pal gear")):
        return "Pal Gear"
    if any(k in hay for k in ("bow", "gun", "rifle", "shotgun", "pistol", "sword", "spear", "axe", "pickaxe", "rocket", "ammo", "arrow", "grenade", "katana", "bat")):
        return "Weapons & Tools"
    if any(k in hay for k in ("armor", "helm", "shield", "shirt", "hat", "robe")):
        return "Armor & Shields"
    if any(k in hay for k in ("plantation", "feed box", "campfire", "pot", "kitchen", "mill", "ranch", "breeding", "incubator", "cauldron")):
        return "Farming & Food"
    if any(k in hay for k in ("chest", "palbox", "storage", "display", "cage", "bed", "bath", "hot spring")):
        return "Base & Comfort"
    return "Stations & Structures"


def _level_tier(level_cap: int) -> str:
    lv = max(1, int(level_cap or 1))
    if lv <= 10:
        return "Lv 1–10"
    if lv <= 20:
        return "Lv 11–20"
    if lv <= 30:
        return "Lv 21–30"
    if lv <= 40:
        return "Lv 31–40"
    if lv <= 50:
        return "Lv 41–50"
    return "Lv 51–65"


def build_sidequest_pack() -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, str], Tuple[float, float], Tuple[float, float]]:
    l10n = PalworldL10N(_load_json("palworld_l10n_en.json"))
    wm = _load_tables("palworld_worldmap.json")
    sp = _load_tables("palworld_spawners.json")
    ct = _load_tables("palworld_crafting_tech.json")
    qu = _load_tables("palworld_quests.json")
    ex = _load_tables("palworld_extras.json")
    sl = _load_tables("palworld_skills_loot.json")
    root_entries = _load_json("palworld_mainmap_root.json")
    exps = root_entries[0].get("Exports") or []
    quest_bps = _load_json("palworld_quest_bps.json")

    existing_icons: set[str] = (
        {p.name for p in ICONS_DIR.iterdir() if p.is_file()}
        if ICONS_DIR.is_dir()
        else set()
    )
    icon_manifest: Dict[str, str] = {}
    if (EXPORTS_DIR / "palworld_icon_manifest.json").is_file():
        icon_manifest = _load_json("palworld_icon_manifest.json") or {}
    icon_by_asset_stem: Dict[str, str] = {}
    for fname, apath in icon_manifest.items():
        if fname in existing_icons and isinstance(apath, str):
            stem = Path(apath).stem.lower()
            icon_by_asset_stem.setdefault(stem, fname)

    item_icon_dt = ex.get("DT_ItemIconDataTable") or {}
    build_icon_dt = ex.get("DT_BuildObjectIconDataTable") or {}
    pal_icon_dt = ex.get("DT_PalCharacterIconDataTable") or {}

    def _icon_url(fname: str) -> str:
        if fname and fname in existing_icons:
            return f"/api/sidequest/icons/palworld/{fname}"
        return ""

    def _asset_icon_url(dt_row: Any) -> str:
        if not isinstance(dt_row, dict):
            return ""
        for k in ("Icon", "SoftIcon"):
            ap = str((dt_row.get(k) or {}).get("AssetPathName") or "")
            if ap and ap != "None":
                stem = ap.rsplit("/", 1)[-1].split(".", 1)[0].lower()
                fname = icon_by_asset_stem.get(stem, "")
                if fname:
                    return _icon_url(fname)
        return ""

    def _item_icon(pid: str, item_row: Optional[Dict[str, Any]] = None) -> str:
        if not pid or pid == "None":
            return ""
        u = _icon_url(f"item_{pid}.webp")
        if u:
            return u
        if item_row:
            inm = str(item_row.get("IconName") or "")
            if inm and inm != "None":
                u = _icon_url(f"item_{inm}.webp")
                if u:
                    return u
        return _asset_icon_url(item_icon_dt.get(pid))

    def _build_icon(bkey: str, brow: Optional[Dict[str, Any]] = None) -> str:
        if not bkey:
            return ""
        u = _icon_url(f"build_{bkey}.webp")
        if u:
            return u
        if brow:
            mid = str(brow.get("MapObjectId") or "")
            if mid:
                u = _icon_url(f"build_{mid}.webp")
                if u:
                    return u
        return _asset_icon_url(build_icon_dt.get(bkey))

    def _pal_icon(cid: str) -> str:
        if not cid or cid == "None":
            return ""
        base = cid.removeprefix("BOSS_")
        for cand in (f"pal_{cid}.webp", f"pal_{base}.webp"):
            u = _icon_url(cand)
            if u:
                return u
        return _asset_icon_url(pal_icon_dt.get(base)) or _asset_icon_url(pal_icon_dt.get(cid))

    actor_xy = _resolve_root_actor_xy(exps)

    # Pre-index Pal drops (CharacterID -> list of notable drop item names)
    drops_by_pal: Dict[str, List[str]] = {}
    items_dt = ct["DT_ItemDataTable"]
    for _, drow in sp["DT_PalDropItem"].items():
        cid = str(drow.get("CharacterID") or "")
        if not cid or cid == "None":
            continue
        lst = drops_by_pal.setdefault(cid, [])
        for idx in range(1, 11):
            iid = str(drow.get(f"ItemId{idx}") or "None")
            if iid and iid != "None":
                nm = l10n.item_name(iid, str((items_dt.get(iid) or {}).get("OverrideName") or ""))
                if nm and nm not in lst:
                    lst.append(nm)

    # Pre-index DT_UniqueNPC
    unique_npc_dt = sp["DT_UniqueNPC"]

    pins: List[Dict[str, Any]] = []
    plateau_xy: Optional[Tuple[float, float]] = None
    tree_entry_xy: Optional[Tuple[float, float]] = None

    # 1. Starter Respawn Points (8)
    respawn_dt = wm["DT_RespawnPointInfo"]
    for e in exps:
        if e.get("Type") != "BP_LevelObject_StaticRespawnPoint_C":
            continue
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed
        props = e.get("Properties") or {}
        rid = str(props.get("RespawnPointID") or nm)
        title = l10n.lookup(f"{rid}_Title", "DT_MapRespawnPointInfoText") or f"Respawn: {rid}"
        desc = l10n.clean_text(l10n.lookup(rid, "DT_MapRespawnPointInfoText"))
        info = respawn_dt.get(rid) or {}
        res_score = info.get("ResourcesAbundant")
        pal_score = info.get("PalAbundant")
        if res_score is not None:
            extra = f" (Resources {res_score}/5, Pals {pal_score}/5)"
            desc = (desc + extra).strip() if desc else extra.strip()
        if rid == "SpawnPoint_1":
            plateau_xy = (mx, my)
        pins.append(
            {
                "source_key": f"pw-spawn:{rid}",
                "title": title,
                "group_name": "Fast Travel & Landmarks",
                "category": "Respawn Point",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "description": desc,
                "difficulty": "Starter" if rid == "SpawnPoint_1" else "",
            }
        )

    # 2. Fast Travel Statues & Map Watchtowers (MainMap + World Tree)
    ft_seen: set[str] = set()
    ft_guid_map: Dict[str, str] = {}
    for e in exps:
        tp = str(e.get("Type") or "")
        if tp not in ("BP_LevelObject_TowerFastTravelPoint_C", "BP_LevelObject_UnlockMapPoint_C"):
            continue
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed
        props = e.get("Properties") or {}
        fid = str(props.get("FastTravelPointID") or nm)
        inst_guid = str(props.get("LevelObjectInstanceId") or "").replace("-", "").strip().upper()
        if len(inst_guid) == 32:
            ft_guid_map[inst_guid] = f"pw-ft:{fid}"
        if fid in ft_seen:
            continue
        ft_seen.add(fid)
        label = l10n.clean_text(l10n.lookup(fid, "DT_MapRespawnPointInfoText")) or _humanize_slug(fid)
        is_watch = tp == "BP_LevelObject_UnlockMapPoint_C"
        if fid == "WorldTree_A" or (layer == "world_tree" and tree_entry_xy is None):
            tree_entry_xy = (mx, my)
        pins.append(
            {
                "source_key": f"pw-ft:{fid}",
                "title": label,
                "group_name": "Fast Travel & Landmarks",
                "category": "Watchtower" if is_watch else "Fast Travel",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "description": "Map Watchtower & Fast Travel Statue" if is_watch else "Great Eagle Fast Travel Statue",
                "difficulty": "",
            }
        )

    # 3. Faction Towers (MainMap + World Tree)
    for e in exps:
        tp = str(e.get("Type") or "")
        if tp not in (
            "BP_PalBossTower_C",
            "BP_PalBossTower_KingWhale_C",
            "BP_PalBossTower_MiddleBoss_C",
            "BP_PalBossTower_LastBoss_C",
        ):
            continue
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed
        props = e.get("Properties") or {}
        braw = str(props.get("BossType") or ("KingWhale" if "KingWhale" in tp else ""))
        bkey = braw.split("::")[-1]
        tname, bpal, diff = _BOSS_TOWER_META.get(bkey, (_humanize_slug(bkey), bkey, "Lv 40+"))
        pins.append(
            {
                "source_key": f"pw-tower:{bkey or nm}",
                "title": f"{tname} ({bpal})",
                "group_name": "Bosses & Towers",
                "category": "Faction Tower",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "icon_url": _pal_icon(_TOWER_PAL_ICONS.get(bkey, "")),
                "description": f"Boss Tower encounter: {bpal}. Drops Ancient Technology Points & first-clear rewards.",
                "difficulty": diff,
            }
        )

    # 4. Alpha Pal World Bosses & Human Bounty Targets (DT_BossSpawnerLoactionData)
    for row_key, brow in wm["DT_BossSpawnerLoactionData"].items():
        loc = brow.get("Location") or {}
        wx = float(loc.get("X", 0.0) or 0.0)
        wy = float(loc.get("Y", 0.0) or 0.0)
        placed = _place_on_layer(wx, wy)
        if not placed:
            continue
        layer, mx, my, reg = placed
        cid = str(brow.get("CharacterID") or "")
        sid = str(brow.get("SpawnerID") or "")
        lv = int(brow.get("Level") or 0)

        is_human_bounty = (not cid or cid == "None")
        if is_human_bounty:
            base = sid[5:] if sid.startswith("BOSS_") else sid
            btitle = l10n.clean_text(
                l10n.lookup(f"BOSS_NAME_{base}", "DT_NamePrefixText_Common", "DT_UI_Common_Text_Common")
            )
            hname = l10n.clean_text(
                l10n.lookup(f"NAME_{base}", "DT_HumanNameText_Common", "DT_UniqueNPCText_Common")
                or l10n.lookup(f"HUMAN_NAME_{base}", "DT_HumanNameText_Common")
            )
            if btitle and hname:
                label = f"Bounty: {btitle} ({hname})"
            elif btitle:
                label = f"Bounty: {btitle}"
            elif hname:
                label = f"Bounty: {hname}"
            else:
                label = f"Bounty: {_humanize_slug(base)}"
            pins.append(
                {
                    "source_key": f"pw-boss:{sid or row_key}",
                    "title": label,
                    "group_name": "Bosses & Towers",
                    "category": "Bounty Target",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": f"Lv {lv} Human Bounty Target ({label}). Drops Bounty Tokens & Gold.",
                    "difficulty": f"Lv {lv}" if lv else "",
                }
            )
            continue

        pname = l10n.pal_name(cid)
        ptitle = l10n.boss_title(cid)
        label = f"{pname} — {ptitle}" if ptitle and pname else (pname or _humanize_slug(cid))
        drops = drops_by_pal.get(cid) or drops_by_pal.get(cid.removeprefix("BOSS_")) or []
        desc = f"Lv {lv} Alpha Pal Boss"
        if drops:
            desc += f" · Drops: {', '.join(drops[:6])}"
        pins.append(
            {
                "source_key": f"pw-boss:{sid or row_key}",
                "title": label,
                "group_name": "Bosses & Towers",
                "category": "Alpha Boss",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "icon_url": _pal_icon(cid),
                "description": desc,
                "difficulty": f"Lv {lv}" if lv else "",
            }
        )

    # 4b. Sealed Realm / Imprisonment Bosses (DT_PalSpawnerPlacement + DT_PalWildSpawner)
    wild_by_spawner: Dict[str, Dict[str, Any]] = {}
    for _, wrow in sp["DT_PalWildSpawner"].items():
        sname = str(wrow.get("SpawnerName") or "")
        pal1 = str(wrow.get("Pal_1") or "")
        if sname and pal1 and pal1 not in ("None", "RowName"):
            wild_by_spawner.setdefault(sname, wrow)

    for row_key, srow in sp["DT_PalSpawnerPlacement"].items():
        if srow.get("SpawnerType") != "EPalSpawnedCharacterType::ImprisonmentBoss":
            continue
        loc = srow.get("Location") or {}
        wx = float(loc.get("X", 0.0) or 0.0)
        wy = float(loc.get("Y", 0.0) or 0.0)
        placed = _place_on_layer(wx, wy)
        if not placed:
            continue
        layer, mx, my, reg = placed
        sname = str(srow.get("SpawnerName") or "")
        wrow = wild_by_spawner.get(sname) or {}
        cid = str(wrow.get("Pal_1") or sname)
        lv = int(wrow.get("LvMin_1") or 0)
        pname = l10n.pal_name(cid)
        ptitle = l10n.boss_title(cid)
        label = f"Sealed Realm: {pname}" + (f" ({ptitle})" if ptitle else "")
        pins.append(
            {
                "source_key": f"pw-seal:{srow.get('InstanceName') or row_key}",
                "title": label,
                "group_name": "Bosses & Towers",
                "category": "Sealed Realm Boss",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "description": f"Sealed Realm instanced Alpha boss (Lv {lv}).",
                "difficulty": f"Lv {lv}" if lv else "",
            }
        )

    # 5. Dungeon Portals (BP_DungeonPortalMarker_*)
    for e in exps:
        tp = str(e.get("Type") or "")
        if not tp.startswith("BP_DungeonPortalMarker_") or not tp.endswith("_C"):
            continue
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed
        biome_key = tp.removeprefix("BP_DungeonPortalMarker_").removesuffix("_C")
        dtitle, dlv = _DUNGEON_BIOME_INFO.get(biome_key, (f"{_humanize_slug(biome_key)} Cavern", ""))
        props = e.get("Properties") or {}
        sids = [str(s.get("Key") or "") for s in (props.get("SpawnAreaIds") or []) if isinstance(s, dict) and s.get("Key")]
        desc = f"{dtitle} entrance in {reg} ({dlv}). Contains Lotuses, Paldium clusters, Tech Manuals & Alpha Boss."
        if sids:
            desc = f"{dtitle} [{', '.join(sids)}] in {reg} ({dlv})."
        pins.append(
            {
                "source_key": f"pw-dungeon:{nm}",
                "title": f"{dtitle} ({reg})",
                "group_name": "Dungeons & Exploration",
                "category": "Dungeon",
                "region": reg,
                "x": mx,
                "y": my,
                "map_layer": layer,
                "description": desc,
                "difficulty": dlv,
            }
        )

    # 6. Resource Node Clusters (Copper/Ore, Coal, Pure Quartz, Sulfur)
    _ROCK_META = {
        "BP_PalMapObjectSpawner_RockCopper_C": ("Ore Cluster", "Ore Deposit", "Mineable Ore veins (Metal / Ore) for Ingot smelting."),
        "BP_PalMapObjectSpawner_RockCoal_C": ("Coal Cluster", "Coal Deposit", "Mineable Coal veins for Refined Ingots & Carbon Fiber."),
        "BP_PalMapObjectSpawner_RockQuartz_C": ("Pure Quartz Cluster", "Pure Quartz Deposit", "Mineable Pure Quartz veins for Circuit Boards."),
        "BP_PalMapObjectSpawner_Sulfur_C": ("Sulfur Cluster", "Sulfur Deposit", "Mineable Sulfur veins for Gunpowder & Polymer."),
    }
    raw_clusters: Dict[Tuple[str, str], List[Tuple[str, float, float, str]]] = {}
    for e in exps:
        tp = str(e.get("Type") or "")
        if tp not in _ROCK_META:
            continue
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed
        raw_clusters.setdefault((tp, layer), []).append((nm, mx, my, reg))

    for (tp, layer), pts in raw_clusters.items():
        base_title, cat, base_desc = _ROCK_META[tp]
        clustered: List[List[Any]] = []
        for nm, mx, my, reg in pts:
            placed_cl = False
            for cl in clustered:
                cx = cl[1] / cl[3]
                cy = cl[2] / cl[3]
                if math.hypot(mx - cx, my - cy) <= 5.5:
                    cl[1] += mx
                    cl[2] += my
                    cl[3] += 1
                    placed_cl = True
                    break
            if not placed_cl:
                clustered.append([nm, mx, my, 1, reg])
        for nm, sx, sy, cnt, reg in clustered:
            mx = round(sx / cnt, 2)
            my = round(sy / cnt, 2)
            pins.append(
                {
                    "source_key": f"pw-res:{nm}",
                    "title": f"{base_title} ({cnt}x)" if cnt > 1 else base_title.replace("Cluster", "Node"),
                    "group_name": "Resources & Gathering",
                    "category": cat,
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": f"{cnt} spawned node(s). {base_desc}",
                    "difficulty": "",
                }
            )

    # 7. Treasure Map Points, Memoirs/Notes, Arena Entrance, Unique NPCs
    for e in exps:
        tp = str(e.get("Type") or "")
        nm = str(e.get("Name") or "")
        xy = actor_xy.get(nm)
        placed = _place_on_layer(xy[0], xy[1]) if xy else None
        if not placed:
            continue
        layer, mx, my, reg = placed

        if tp == "BP_LevelObject_TreasureMapPoint_C":
            pins.append(
                {
                    "source_key": f"pw-treasure:{nm}",
                    "title": f"Treasure Chest ({reg})",
                    "group_name": "Dungeons & Exploration",
                    "category": "Treasure Chest",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": "Hidden Treasure Map stash location.",
                    "difficulty": "",
                }
            )
        elif tp == "BP_LevelObject_Note_C":
            pins.append(
                {
                    "source_key": f"pw-note:{nm}",
                    "title": f"Castaway's Journal ({reg})",
                    "group_name": "Dungeons & Exploration",
                    "category": "Journal / Note",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": "Collectible Island Castaway memoir entry.",
                    "difficulty": "",
                }
            )
        elif tp == "BP_ArenaEntrance_C":
            pins.append(
                {
                    "source_key": f"pw-arena:{nm}",
                    "title": "Palworld Arena Entrance",
                    "group_name": "Fast Travel & Landmarks",
                    "category": "Arena",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": "Colosseum Arena island entrance for solo/PvP battles.",
                    "difficulty": "",
                }
            )
        elif tp == "BP_MonoNPCSpawner_C":
            props = e.get("Properties") or {}
            ukey = str(((props.get("UniqueName") or {}).get("Key")) or nm)
            urow = unique_npc_dt.get(ukey) or {}
            name_id = str(urow.get("NameTextID") or "")
            npc_label = (
                l10n.clean_text(l10n.lookup(name_id, "DT_UniqueNPCText_Common", "DT_HumanNameText_Common"))
                or _humanize_slug(ukey)
            )
            if "BlackMarketeer" in ukey or "DarkTrader" in ukey:
                npc_label = "Black Marketeer" if npc_label == "Dark Trader" else f"Black Marketeer ({npc_label})"
            lv = int(props.get("Level") or 0)
            pins.append(
                {
                    "source_key": f"pw-npc:{ukey}_{nm[-6:]}",
                    "title": npc_label,
                    "group_name": "Settlements & NPCs",
                    "category": "Unique NPC",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": f"Named NPC / Vendor in {reg}" + (f" (Lv {lv})" if lv else ""),
                    "difficulty": f"Lv {lv}" if lv else "",
                }
            )

    # 8. Quest Locations (DT_PalQuestLocationData) -> build lookup + add Sub/Main non-redundant pins
    quest_loc_pins: Dict[str, Tuple[str, str, float, float]] = {}  # row_key -> (source_key, region, mx, my)
    for qk, qv in wm["DT_PalQuestLocationData"].items():
        if qk.startswith("Test_") or qk.startswith("AlternativeTracking_"):
            continue
        pos = qv.get("Position") or {}
        wx = float(pos.get("X", 0.0) or 0.0)
        wy = float(pos.get("Y", 0.0) or 0.0)
        placed = _place_on_layer(wx, wy)
        if not placed:
            continue
        layer, mx, my, reg = placed
        src_key = f"pw-qloc:{qk}"
        quest_loc_pins[qk] = (src_key, reg, mx, my)
        if qk.startswith("Main_") or qk.startswith("Sub_") or qk.endswith("_Deliver") or qk.endswith("_Talk") or layer == "world_tree":
            pins.append(
                {
                    "source_key": src_key,
                    "title": f"Quest POI: {_humanize_slug(qk)}",
                    "group_name": "Quests & Events",
                    "category": "Quest Location",
                    "region": reg,
                    "x": mx,
                    "y": my,
                    "map_layer": layer,
                    "description": f"Objective marker for {qk}.",
                    "difficulty": "",
                }
            )

    # ======================================================================
    # CRAFTING RECIPES (DT_ItemRecipeDataTable + DT_BuildObjectDataTable)
    # ======================================================================
    recipes: List[Dict[str, Any]] = []
    seen_recipe_names: set[str] = set()

    def _gather_hints(name: str) -> List[str]:
        nl = name.lower()
        hints: List[str] = []
        if "ore" in nl and "quartz" not in nl:
            hints.append("Ore Deposit")
        if "coal" in nl:
            hints.append("Coal Deposit")
        if "quartz" in nl:
            hints.append("Pure Quartz Deposit")
        if "sulfur" in nl:
            hints.append("Sulfur Deposit")
        if "paldium" in nl:
            hints.extend(["Dungeon", "Ore Deposit"])
        if "ancient civilization" in nl:
            hints.extend(["Alpha Boss", "Dungeon", "Faction Tower"])
        if "crude oil" in nl:
            hints.append("Alpha Boss")
        return hints

    # Sort so Rarity 0 and shorter canonical keys win over Rarity 1..4 / _2.._5 / CryStal_* recycling
    sorted_rec_items = sorted(
        ct["DT_ItemRecipeDataTable"].items(),
        key=lambda kv: (
            1 if kv[0].startswith("CryStal_") else 0,
            int((items_dt.get(str(kv[1].get("Product_Id") or "")) or {}).get("Rarity") or 0),
            0 if (items_dt.get(str(kv[1].get("Product_Id") or "")) or {}).get("bLegalInGame", True) else 1,
            len(kv[0]),
            kv[0],
        ),
    )

    for rkey, rrow in sorted_rec_items:
        rkl = rkey.lower()
        if any(bad in rkl for bad in ("debug", "test", "dummy", "_old")) or rkey.startswith("CryStal_"):
            continue
        pid = str(rrow.get("Product_Id") or "")
        if not pid or pid == "None":
            continue
        item_row = items_dt.get(pid) or {}
        if item_row.get("bLegalInGame") is False:
            continue
        ov_name = str(item_row.get("OverrideName") or "")
        name = l10n.item_name(pid, ov_name)
        if not name or name.lower() in _BAD_TEXT_MARKERS:
            continue
        # Skip unnamed schematic tiers like *_2..*_5 that share the base item name
        if int(item_row.get("Rarity") or 0) > 0 and name.lower() in seen_recipe_names:
            continue
        if name.lower() in seen_recipe_names:
            continue

        ings: List[Dict[str, Any]] = []
        for idx in range(1, 6):
            mid = str(rrow.get(f"Material{idx}_Id") or "None")
            mcnt = int(rrow.get(f"Material{idx}_Count") or 0)
            if mid and mid != "None" and mcnt > 0:
                mat_item = items_dt.get(mid) or {}
                mname = l10n.item_name(mid, str(mat_item.get("OverrideName") or ""))
                if mname and mname.lower() not in _BAD_TEXT_MARKERS:
                    ings.append({"item_name": mname, "qty": float(mcnt)})
        if not ings:
            continue

        seen_recipe_names.add(name.lower())
        cat, station = _recipe_station(item_row, rkey)
        work_amt = float(rrow.get("WorkAmount") or 300.0)
        craft_sec = max(1, min(300, int(round(work_amt / 150.0))))
        desc = l10n.item_desc(pid, str(item_row.get("OverrideDescription") or ""))
        istats: Dict[str, Any] = {
            "static_id": pid,
            "rarity": int(item_row.get("Rarity") or 0),
        }
        for stat_k, col_k in (
            ("price", "Price"),
            ("weight", "Weight"),
            ("attack", "PhysicalAttackValue"),
            ("hp", "HPValue"),
            ("shield", "ShieldValue"),
            ("durability", "Durability"),
            ("satiety", "RestoreSatiety"),
            ("sanity", "RestoreSanity"),
        ):
            val = item_row.get(col_k)
            if isinstance(val, (int, float)) and val > 0:
                istats[stat_k] = round(float(val), 2) if isinstance(val, float) else int(val)

        recipes.append(
            {
                "source_key": f"pw-rec:{rkey}",
                "name": name,
                "category": cat,
                "station": station,
                "skill_req": "",
                "output_qty": float(max(1, int(rrow.get("Product_Count") or 1))),
                "craft_time_sec": craft_sec,
                "ingredients": ings,
                "gather_sources": _gather_hints(name),
                "notes": desc[:350] if desc else "",
                "icon_url": _item_icon(pid, item_row),
                "stats": istats,
            }
        )

    # Add Base Buildings from DT_BuildObjectDataTable
    for bkey, brow in ct["DT_BuildObjectDataTable"].items():
        bkl = bkey.lower()
        if any(bad in bkl for bad in ("debug", "test", "dummy", "_old")):
            continue
        bname = l10n.map_obj_name(str(brow.get("MapObjectId") or bkey))
        if not bname or bname.lower() in _BAD_TEXT_MARKERS or bname.lower() in seen_recipe_names:
            continue
        ings = []
        for idx in range(1, 5):
            mid = str(brow.get(f"Material{idx}_Id") or "None")
            mcnt = int(brow.get(f"Material{idx}_Count") or 0)
            if mid and mid != "None" and mcnt > 0:
                mat_item = items_dt.get(mid) or {}
                mname = l10n.item_name(mid, str(mat_item.get("OverrideName") or ""))
                if mname and mname.lower() not in _BAD_TEXT_MARKERS:
                    ings.append({"item_name": mname, "qty": float(mcnt)})
        if not ings:
            continue
        seen_recipe_names.add(bname.lower())
        bdesc = l10n.clean_text(
            l10n.lookup(f"BUILDOBJECT_DESC_{bkey}", "DT_BuildObjectDescText_Common", "DT_BuildObjectDescText")
        )
        type_ui = str(brow.get("TypeUIDisplay") or "").split("::")[-1]
        base_cat = _BASE_CATEGORY_MAP.get(type_ui, "Base: Decor & Furniture")
        build_work = int(round(float(brow.get("RequiredBuildWorkAmount") or 0)))
        recipes.append(
            {
                "source_key": f"pw-bld:{bkey}",
                "name": bname,
                "category": base_cat,
                "station": "Build Menu",
                "skill_req": "",
                "output_qty": 1.0,
                "craft_time_sec": max(2, min(180, int(round(float(brow.get("RequiredBuildWorkAmount") or 1000.0) / 500.0)))),
                "ingredients": ings,
                "gather_sources": [],
                "notes": bdesc[:350] if bdesc else "",
                "icon_url": _build_icon(bkey, brow),
                "stats": {"static_id": bkey, "build_work": build_work} if build_work > 0 else {"static_id": bkey},
            }
        )

    # ======================================================================
    # TECH TREE (DT_TechnologyRecipeUnlock)
    # ======================================================================
    tech_raw = ct["DT_TechnologyRecipeUnlock"]
    tech_name_by_id: Dict[str, str] = {}
    for tk, trow in tech_raw.items():
        if any(bad in tk.lower() for bad in ("debug", "test", "dummy", "_old")):
            continue
        raw_tname = l10n.clean_text(
            l10n.lookup(str(trow.get("Name") or ""), "DT_TechnologyNameText_Common", "DT_TechnologyNameText")
        )
        if not raw_tname or raw_tname.lower() in _BAD_TEXT_MARKERS:
            raw_tname = _humanize_slug(tk)
        tech_name_by_id[tk] = raw_tname

    tech_nodes: List[Dict[str, Any]] = []
    seen_tech_names: set[str] = set()
    for tk, trow in sorted(
        tech_raw.items(),
        key=lambda kv: (int(kv[1].get("LevelCap") or 1), 1 if kv[1].get("IsBossTechnology") else 0, kv[0]),
    ):
        tname = tech_name_by_id.get(tk)
        if not tname:
            continue
        key_l = f"{tname.lower()}::{'anc' if trow.get('IsBossTechnology') else 'std'}"
        if key_l in seen_tech_names:
            continue
        seen_tech_names.add(key_l)

        lv = int(trow.get("LevelCap") or 1)
        cost = max(1, int(trow.get("Cost") or 1))
        is_anc = bool(trow.get("IsBossTechnology"))
        tdesc = l10n.clean_text(
            l10n.lookup(str(trow.get("Description") or ""), "DT_TechnologyDescText_Common", "DT_TechnologyDescText")
        )
        unlocks: List[str] = []
        for bid in trow.get("UnlockBuildObjects") or []:
            nm = l10n.map_obj_name(str(bid))
            if nm and nm not in unlocks:
                unlocks.append(nm)
        for rid in trow.get("UnlockItemRecipes") or []:
            it_row = items_dt.get(str(rid)) or {}
            nm = l10n.item_name(str(rid), str(it_row.get("OverrideName") or ""))
            if nm and nm not in unlocks:
                unlocks.append(nm)

        req_tech = str(trow.get("RequireTechnology") or "None")
        prereq = tech_name_by_id.get(req_tech, "") if req_tech != "None" else ""
        if not prereq and lv >= 2:
            prereq = ""
        boss_req = str(trow.get("RequireDefeatTowerBoss") or "EPalBossType::None").split("::")[-1]
        if boss_req != "None" and not prereq:
            prereq = _BOSS_TOWER_META.get(boss_req, (boss_req, "", ""))[0]

        desc_parts = [tdesc] if tdesc else []
        if unlocks:
            desc_parts.append("Unlocks: " + ", ".join(unlocks[:6]))

        tech_icon = ""
        for rid in trow.get("UnlockItemRecipes") or []:
            r_obj = ct["DT_ItemRecipeDataTable"].get(str(rid)) or {}
            pid_cand = str(r_obj.get("Product_Id") or rid)
            tech_icon = _item_icon(pid_cand, items_dt.get(pid_cand))
            if tech_icon:
                break
        if not tech_icon:
            for bid in trow.get("UnlockBuildObjects") or []:
                tech_icon = _build_icon(str(bid), ct["DT_BuildObjectDataTable"].get(str(bid)))
                if tech_icon:
                    break
        if not tech_icon:
            tech_icon = _item_icon(tk, items_dt.get(tk)) or _build_icon(tk, ct["DT_BuildObjectDataTable"].get(tk)) or _pal_icon(tk)

        tech_nodes.append(
            {
                "source_key": f"pw-tech:{tk}",
                "name": tname if tname.lower() not in {n["name"].lower() for n in tech_nodes} else f"{tname} (Ancient)",
                "tier": _level_tier(lv),
                "category": _tech_category(tk, trow, tname),
                "prereq": prereq,
                "materials_required": cost,
                "material_summary": f"{cost} {'Ancient ' if is_anc else ''}Tech Pt{'s' if cost != 1 else ''} · Lv {lv}",
                "description": " — ".join(desc_parts)[:480],
                "icon_url": tech_icon,
            }
        )

    # ======================================================================
    # QUESTS (DT_PalQuestData + Quest Blueprints + DT_BaseCampTask)
    # ======================================================================
    bp_by_pkg: Dict[str, Dict[str, Any]] = {}
    for entry in quest_bps:
        pkg = str(entry.get("PackagePath") or "").removesuffix(".uasset")
        bp_by_pkg[pkg] = entry

    def _bp_default_props(pkg_path: str) -> Dict[str, Any]:
        entry = bp_by_pkg.get(pkg_path)
        if not entry:
            return {}
        for exp in entry.get("Exports") or []:
            if str(exp.get("Name") or "").startswith("Default__"):
                return exp.get("Properties") or {}
        return {}

    quests: List[Dict[str, Any]] = []
    sort_idx = 1

    for qid, qrow in qu["DT_PalQuestData"].items():
        if "test" in qid.lower() or "old" in qid.lower():
            continue
        qtype_raw = str(qrow.get("QuestType") or "EPalQuestType::Sub").split("::")[-1].lower()
        qtype = "main" if qtype_raw == "main" else "side"
        ap = str(((qrow.get("QuestData") or {}).get("AssetPathName")) or "")
        pkg = "Pal/Content/" + ap.split(".")[0].lstrip("/").removeprefix("Game/")
        props = _bp_default_props(pkg)

        title = l10n.clean_text(l10n.lookup(str(props.get("QuestTitleMsgId") or ""))) or _humanize_slug(qid)
        desc = l10n.clean_text(l10n.lookup(str(props.get("QuestDescriptionMsgId") or "")))

        steps: List[str] = []
        region_hint = "Palpagos Islands"
        # Extract ordered QuestBlock steps & locations
        for grp in props.get("QuestBlockGroupList") or []:
            for blk in grp.get("BlockList") or []:
                b_ap = str(blk.get("AssetPathName") or "")
                b_pkg = "Pal/Content/" + b_ap.split(".")[0].lstrip("/").removeprefix("Game/")
                bprops = _bp_default_props(b_pkg)

                # Step text candidate
                step_txt = ""
                for txt_field in ("ObjectiveText", "DescriptionText", "NewLocalVar", "NewVar"):
                    fv = bprops.get(txt_field)
                    if isinstance(fv, dict) and fv.get("RowName"):
                        step_txt = l10n.clean_text(l10n.lookup(str(fv["RowName"])))
                        if step_txt:
                            break
                if not step_txt:
                    req_items = bprops.get("RequireItemMap") or []
                    if req_items:
                        parts = []
                        for ri in req_items:
                            ik = str(((ri.get("Key") or {}).get("Key")) or "")
                            iv = int(ri.get("Value") or 1)
                            if ik:
                                parts.append(f"{iv}x {l10n.item_name(ik)}")
                        if parts:
                            step_txt = "Deliver / Gather: " + ", ".join(parts)
                if not step_txt and isinstance(bprops.get("RequiredItem"), dict) and bprops["RequiredItem"].get("Key"):
                    step_txt = f"Craft {l10n.item_name(str(bprops['RequiredItem']['Key']))}"
                if not step_txt and isinstance(bprops.get("DetectItemName"), dict) and bprops["DetectItemName"].get("Key"):
                    cnt = int(bprops.get("RequireCount") or 1)
                    step_txt = f"Gather {cnt}x {l10n.item_name(str(bprops['DetectItemName']['Key']))}"
                if not step_txt and bprops.get("CheckBossType"):
                    bk = str(bprops["CheckBossType"]).split("::")[-1]
                    tname, bpal, _ = _BOSS_TOWER_META.get(bk, (_humanize_slug(bk), bk, ""))
                    step_txt = f"Defeat {bpal} at {tname}"
                if not step_txt and isinstance(bprops.get("RequireTechnologyName"), dict) and bprops["RequireTechnologyName"].get("Key"):
                    tk = str(bprops["RequireTechnologyName"]["Key"])
                    step_txt = f"Unlock Technology: {tech_name_by_id.get(tk) or _humanize_slug(tk)}"
                if not step_txt and bprops.get("RequirePalIdArray_OR"):
                    pnames = [l10n.pal_name(str(x.get("Key") or "")) for x in bprops["RequirePalIdArray_OR"] if isinstance(x, dict)]
                    rnum = int(bprops.get("RequireNum") or 1)
                    step_txt = f"Obtain {rnum}x " + " / ".join(p for p in pnames if p)
                if not step_txt and bprops.get("CountHumanId"):
                    rc = int(bprops.get("RequireCount") or 1)
                    step_txt = f"Defeat {rc} target hostiles"

                if step_txt and step_txt not in steps:
                    steps.append(step_txt)

                # Match region from FixedLocationPointArray -> DT_PalQuestLocationData
                loc_arr = ((bprops.get("LocationSettingData") or {}).get("FixedLocationPointArray")) or []
                for la in loc_arr:
                    rn = str((la.get("RowName") if isinstance(la, dict) else "") or "")
                    if rn and rn in quest_loc_pins:
                        region_hint = quest_loc_pins[rn][1]
                        break

        if region_hint == "Palpagos Islands" and qid in quest_loc_pins:
            region_hint = quest_loc_pins[qid][1]

        rew_data = props.get("CommonRewardData") or {}
        rew_parts: List[str] = []
        if rew_data.get("Exp"):
            rew_parts.append(f"{rew_data['Exp']} EXP")
        for it in rew_data.get("Items") or []:
            ik = str(((it.get("Key") or {}).get("Key")) or "")
            iv = int(it.get("Value") or 1)
            if ik:
                rew_parts.append(f"{iv}x {l10n.item_name(ik)}")

        quests.append(
            {
                "source_key": f"pw-quest:{qid}",
                "title": title,
                "quest_type": qtype,
                "act_or_group": "Main Journey" if qtype == "main" else "Palpagos Side Quests",
                "region": region_hint,
                "giver": "",
                "prereq": "",
                "rewards": ", ".join(rew_parts) if rew_parts else "Quest Progression",
                "steps": steps or [desc or title],
                "notes": desc[:500],
                "sort_order": sort_idx,
            }
        )
        sort_idx += 1

    # Add Base Camp Upgrade Tasks (DT_BaseCampTask)
    for tid, trow in sorted(qu["DT_BaseCampTask"].items(), key=lambda kv: int(kv[1].get("Level") or 0)):
        lv = int(trow.get("Level") or 0)
        if lv <= 0:
            continue
        task_steps: List[str] = []
        wnum = int(trow.get("WorkerNum") or 0)
        if wnum > 0:
            task_steps.append(f"Assign {wnum} worker Pal(s) to Base")
        for idx in (1, 2, 3):
            b_list = trow.get(f"BuildObject{idx}") or []
            b_cnt = int(trow.get(f"BuildObjectNum{idx}") or 0)
            if b_list and b_cnt > 0:
                bnames = [l10n.map_obj_name(str(b)) for b in b_list]
                task_steps.append(f"Build {b_cnt}x {' / '.join(bnames)}")
        if not task_steps:
            continue
        quests.append(
            {
                "source_key": f"pw-base:{tid}",
                "title": f"Base Upgrade: Level {lv}",
                "quest_type": "main",
                "act_or_group": "Palbox Base Missions",
                "region": "Main Base",
                "giver": "Palbox",
                "prereq": f"Base Upgrade: Level {lv - 1}" if lv > 1 else "",
                "rewards": f"Unlock Base Lv {lv} (More Worker Pals / Max Bases)",
                "steps": task_steps,
                "notes": f"Palbox base upgrade requirements for Level {lv}.",
                "sort_order": sort_idx,
            }
        )
        sort_idx += 1

    pack = {
        "pins": pins,
        "recipes": recipes,
        "tech_nodes": tech_nodes,
        "quests": quests,
    }

    # ======================================================================
    # PALWORLD COMPENDIUM (Paldex, Skills, Research, Schematics, Breeding)
    # ======================================================================
    # 0. Pre-index Waza Active Skills & Passive Skills
    waza_by_id: Dict[str, Dict[str, Any]] = {}
    for _, wrow in (sl.get("DT_WazaDataTable") or {}).items():
        wid = str(wrow.get("WazaType") or "").split("::")[-1]
        if not wid or wid == "None":
            continue
        wname = l10n.clean_text(l10n.lookup(f"ACTION_SKILL_{wid}", "DT_SkillNameText_Common")) or _humanize_slug(wid)
        wdesc = l10n.clean_text(l10n.lookup(f"ACTION_SKILL_{wid}", "DT_SkillDescText_Common"))
        if wdesc.lower() in _BAD_TEXT_MARKERS:
            wdesc = ""
        waza_by_id[wid] = {
            "id": wid,
            "name": wname,
            "element": str(wrow.get("Element") or "").split("::")[-1],
            "power": int(wrow.get("DisplayPower") or wrow.get("Power") or 0),
            "description": wdesc[:240],
        }

    skills_by_pal: Dict[str, List[Dict[str, Any]]] = {}
    for _, mrow in (sl.get("DT_WazaMasterLevel") or {}).items():
        pid_w = str(mrow.get("PalID") or "")
        wid = str(mrow.get("WazaID") or "").split("::")[-1]
        lv = int(mrow.get("Level") or 1)
        if pid_w and wid in waza_by_id:
            w = waza_by_id[wid]
            skills_by_pal.setdefault(pid_w, []).append(
                {
                    "level": lv,
                    "id": wid,
                    "name": w["name"],
                    "element": w["element"],
                    "power": w["power"],
                    "description": w["description"],
                }
            )
    for lst in skills_by_pal.values():
        lst.sort(key=lambda x: (x["level"], x["name"]))

    passives_map: Dict[str, Dict[str, Any]] = {}
    for psk, prow in (sl.get("DT_PassiveSkill_Main") or {}).items():
        if psk.lower().startswith("test"):
            continue
        name_key = str(prow.get("OverrideNameTextId") or "")
        pname = l10n.clean_text(
            (l10n.lookup(name_key, "DT_SkillNameText_Common") if name_key and name_key != "None" else "")
            or l10n.lookup(f"PASSIVE_{psk}", "DT_SkillNameText_Common")
        )
        if not pname or pname.lower() in _BAD_TEXT_MARKERS:
            continue
        desc_key = str(prow.get("OverrideDescMsgID") or "")
        raw_desc = l10n.lookup(
            desc_key if desc_key and desc_key != "None" else f"PASSIVE_{psk}_DESC",
            "DT_SkillDescText_Common",
        )
        if raw_desc:
            for eidx in range(1, 5):
                ev = prow.get(f"EffectValue{eidx}")
                if isinstance(ev, (int, float)):
                    num_str = f"{abs(float(ev)):g}" if "{-" in raw_desc else f"{float(ev):g}"
                    raw_desc = raw_desc.replace(f"{{EffectValue{eidx}}}", num_str)
            pdesc = l10n.clean_text(raw_desc)
        else:
            effs: List[str] = []
            for eidx in range(1, 5):
                et = str(prow.get(f"EffectType{eidx}") or "").split("::")[-1]
                ev = float(prow.get(f"EffectValue{eidx}") or 0.0)
                if et and et != "no" and ev != 0:
                    sign = "+" if ev > 0 else ""
                    effs.append(f"{_humanize_slug(et)} {sign}{ev:g}%")
            pdesc = ", ".join(effs)
        rank = int(prow.get("Rank") or 0)
        tier = (
            "Rainbow" if rank >= 4
            else "Gold" if rank >= 3
            else "Silver" if rank >= 1
            else "Negative" if rank < 0
            else "Neutral"
        )
        passives_map[psk] = {
            "id": psk,
            "name": pname,
            "description": pdesc[:240],
            "rank": rank,
            "tier": tier,
        }

    # 1. Canonical Paldex entries from DT_PalMonsterParameter
    pal_by_zukan: Dict[Tuple[int, str], Dict[str, Any]] = {}
    for pid, prow in (sp.get("DT_PalMonsterParameter") or {}).items():
        if not prow.get("IsPal"):
            continue
        z_idx = int(prow.get("ZukanIndex") or 0)
        if z_idx <= 0:
            continue
        pid_u = pid.upper()
        if pid_u.startswith(("BOSS_", "RAID_", "GYM_", "PREDATOR_", "SUMMON_", "TEST_")):
            continue
        z_suf = str(prow.get("ZukanIndexSuffix") or "")
        existing_pal = pal_by_zukan.get((z_idx, z_suf))
        if existing_pal and len(existing_pal["id"]) <= len(pid):
            continue

        pname = l10n.pal_name(pid)
        if not pname or pname.lower() in _BAD_TEXT_MARKERS:
            continue
        elms = []
        for ek in ("ElementType1", "ElementType2"):
            ev = str(prow.get(ek) or "").split("::")[-1]
            if ev and ev != "None" and ev not in elms:
                elms.append(ev)

        work_suit: Dict[str, int] = {}
        for wk, label in _WORK_SUITABILITY_LABELS.items():
            wval = int(prow.get(f"WorkSuitability_{wk}") or 0)
            if wval > 0:
                work_suit[label] = wval

        ps_name = l10n.clean_text(
            l10n.lookup(f"PARTNERSKILL_{pid}", "DT_SkillNameText_Common")
            or l10n.lookup(f"PARTNERSKILL_{pid.split('_')[0]}", "DT_SkillNameText_Common")
        )
        ps_desc = l10n.clean_text(
            l10n.lookup(f"PAL_FIRST_SPAWN_DESC_{pid}", "DT_PalFirstActivatedInfoText")
            or l10n.lookup(f"PAL_FIRST_SPAWN_DESC_{pid.split('_')[0]}", "DT_PalFirstActivatedInfoText")
        )
        # Replace remaining unresolved {Passive...} format braces if any
        if ps_desc:
            ps_desc = re.sub(r"\{[A-Za-z0-9_]+\}", "", ps_desc).replace("  ", " ").strip()

        pal_by_zukan[(z_idx, z_suf)] = {
            "id": pid,
            "name": pname,
            "zukan_index": z_idx,
            "zukan_suffix": z_suf,
            "zukan_label": f"{z_idx:03d}{z_suf}",
            "icon_url": _pal_icon(pid),
            "elements": elms,
            "rarity": int(prow.get("Rarity") or 0),
            "hp": int(prow.get("HP") or 0),
            "attack": int(prow.get("ShotAttack") or prow.get("MeleeAttack") or 0),
            "defense": int(prow.get("Defense") or 0),
            "work_suitability": work_suit,
            "partner_skill": {"name": ps_name, "description": ps_desc[:320]} if (ps_name or ps_desc) else None,
            "active_skills": skills_by_pal.get(pid, []),
            "combi_rank": int(prow.get("CombiRank") or 0),
            "combi_dup_priority": int(prow.get("CombiDuplicatePriority") or 0),
            "ignore_combi": bool(prow.get("IgnoreCombi")),
            "nocturnal": bool(prow.get("Nocturnal")),
            "food_amount": int(prow.get("FoodAmount") or 0),
            "drops": drops_by_pal.get(pid, []),
            "habitat_count": 0,
        }

    pals_list = sorted(
        pal_by_zukan.values(),
        key=lambda p: (int(p["zukan_index"]), str(p["zukan_suffix"]), str(p["id"])),
    )
    pal_by_id = {p["id"]: p for p in pals_list}

    # 2. Breeding special combinations (DT_PalCombiUnique)
    breeding_specials: List[Dict[str, str]] = []
    for _, brow in (ex.get("DT_PalCombiUnique") or {}).items():
        pa = str(brow.get("ParentTribeA") or "").split("::")[-1]
        pb = str(brow.get("ParentTribeB") or "").split("::")[-1]
        ch = str(brow.get("ChildCharacterID") or "")
        if pa and pb and ch and pa in pal_by_id and pb in pal_by_id and ch in pal_by_id:
            breeding_specials.append({"parent_a": pa, "parent_b": pb, "child": ch})

    # 3. Wild Pal Habitats (DT_PalWildSpawner + DT_PalSpawnerPlacement)
    spawner_pal_entries: Dict[str, List[Tuple[str, int, int]]] = {}
    for _, wrow in (sp.get("DT_PalWildSpawner") or {}).items():
        sname = str(wrow.get("SpawnerName") or "")
        if not sname:
            continue
        lst = spawner_pal_entries.setdefault(sname, [])
        for idx in (1, 2, 3):
            cid = str(wrow.get(f"Pal_{idx}") or "").removeprefix("BOSS_")
            if not cid or cid == "None" or cid not in pal_by_id:
                continue
            lv_min = int(wrow.get(f"LvMin_{idx}") or 1)
            lv_max = int(wrow.get(f"LvMax_{idx}") or lv_min)
            lst.append((cid, lv_min, max(lv_min, lv_max)))

    habitat_buckets: Dict[Tuple[str, str, int, int], Dict[str, Any]] = {}
    for _, prow in (sp.get("DT_PalSpawnerPlacement") or {}).items():
        if str(prow.get("SpawnerType") or "") != "EPalSpawnedCharacterType::Common":
            continue
        sname = str(prow.get("SpawnerName") or "")
        entries = spawner_pal_entries.get(sname)
        if not entries:
            continue
        loc = prow.get("Location") or {}
        wx = float(loc.get("X", 0.0) or 0.0)
        wy = float(loc.get("Y", 0.0) or 0.0)
        placed = _place_on_layer(wx, wy)
        if not placed:
            continue
        layer, mx, my, _reg = placed
        cx = int(mx // 18.0)
        cy = int(my // 18.0)
        for cid, lmin, lmax in entries:
            bkey = (cid, layer, cx, cy)
            b = habitat_buckets.get(bkey)
            if not b:
                habitat_buckets[bkey] = {
                    "pal_id": cid,
                    "map_layer": layer,
                    "sum_x": mx,
                    "sum_y": my,
                    "min_lv": lmin,
                    "max_lv": lmax,
                    "count": 1,
                }
            else:
                b["sum_x"] += mx
                b["sum_y"] += my
                b["min_lv"] = min(b["min_lv"], lmin)
                b["max_lv"] = max(b["max_lv"], lmax)
                b["count"] += 1

    habitats: Dict[str, List[Dict[str, Any]]] = {}
    for b in habitat_buckets.values():
        cnt = b["count"]
        habitats.setdefault(b["pal_id"], []).append(
            {
                "x": round(b["sum_x"] / cnt, 1),
                "y": round(b["sum_y"] / cnt, 1),
                "map_layer": b["map_layer"],
                "min_lv": b["min_lv"],
                "max_lv": b["max_lv"],
                "count": cnt,
            }
        )
    for pid_k, clusters in habitats.items():
        clusters.sort(key=lambda c: (-c["count"], c["min_lv"]))
        if len(clusters) > 60:
            habitats[pid_k] = clusters[:60]
        if pid_k in pal_by_id:
            pal_by_id[pid_k]["habitat_count"] = sum(c["count"] for c in clusters)

    # 4. Item Sources (Drops + Vendors) and item_id_map
    item_id_map: Dict[str, str] = {}
    for iid, irow in items_dt.items():
        if not iid or iid == "None":
            continue
        nm = l10n.item_name(iid, str((irow or {}).get("OverrideName") or ""))
        if nm and nm.lower() not in _BAD_TEXT_MARKERS:
            item_id_map[iid] = nm

    item_sources: Dict[str, Dict[str, Any]] = {}

    def _ensure_src(item_name: str, iid: str) -> Dict[str, Any]:
        s = item_sources.get(item_name)
        if s is None:
            irow = items_dt.get(iid) or {}
            s = {
                "static_id": iid,
                "icon_url": _item_icon(iid, irow),
                "price": int(irow.get("Price") or 0),
                "dropped_by": [],
                "sold_by": [],
            }
            item_sources[item_name] = s
        return s

    seen_drops: set[Tuple[str, str]] = set()
    for _, drow in (sp.get("DT_PalDropItem") or {}).items():
        cid = str(drow.get("CharacterID") or "").removeprefix("BOSS_")
        pinfo = pal_by_id.get(cid)
        if not pinfo:
            continue
        for idx in range(1, 11):
            iid = str(drow.get(f"ItemId{idx}") or "None")
            if not iid or iid == "None":
                continue
            rate = float(drow.get(f"Rate{idx}") or 0.0)
            if rate <= 0:
                continue
            iname = item_id_map.get(iid)
            if not iname:
                continue
            if (iname, cid) in seen_drops:
                continue
            seen_drops.add((iname, cid))
            src = _ensure_src(iname, iid)
            src["dropped_by"].append(
                {
                    "pal_id": cid,
                    "pal_name": pinfo["name"],
                    "icon_url": pinfo["icon_url"],
                    "rate": round(rate, 1),
                    "min": int(drow.get(f"min{idx}") or 1),
                    "max": max(int(drow.get(f"min{idx}") or 1), int(drow.get(f"Max{idx}") or 1)),
                }
            )
    for src in item_sources.values():
        src["dropped_by"].sort(key=lambda d: -float(d["rate"]))
        src["dropped_by"] = src["dropped_by"][:12]

    seen_shops: set[Tuple[str, str]] = set()
    for skey, srow in (ex.get("DT_ItemShopCreateData") or {}).items():
        if "test" in skey.lower():
            continue
        shop_label = _humanize_slug(re.sub(r"(_\d+)+$", "", skey))
        for prod in srow.get("productDataArray") or []:
            iid = str(prod.get("StaticItemID") or "")
            iname = item_id_map.get(iid)
            if not iname or (iname, shop_label) in seen_shops:
                continue
            seen_shops.add((iname, shop_label))
            irow = items_dt.get(iid) or {}
            price = int(prod.get("OverridePrice") or 0) or int(irow.get("Price") or 0)
            src = _ensure_src(iname, iid)
            src["sold_by"].append({"shop_name": shop_label, "price": price})

    # 5. Schematics & Dungeon Chest Loot Lookup
    dungeon_lottery_labels: Dict[str, str] = {}
    for _, dlrow in (ex.get("DT_DungeonItemLotteryDataTable") or {}).items():
        area = str(dlrow.get("SpawnAreaId") or "")
        if "test" in area.lower():
            continue
        lot = str(dlrow.get("ItemFieldLotteryName") or "")
        ctype = str(dlrow.get("Type") or "").split("::")[-1]
        if lot:
            dungeon_lottery_labels.setdefault(
                lot, f"{_humanize_slug(area)} Dungeon ({ctype})"
            )

    bp_chest_sources: Dict[str, set[str]] = {}
    for _, lrow in (sl.get("DT_ItemLotteryDataTable") or {}).items():
        sid = str(lrow.get("StaticItemId") or "")
        if not sid or "Blueprint" not in sid:
            continue
        fname = str(lrow.get("FieldName") or "")
        grade = str(lrow.get("TreasureBoxGrade") or "").split("::")[-1]
        area_lbl = dungeon_lottery_labels.get(fname) or f"{_humanize_slug(fname)} Chest"
        if grade and grade != "None":
            area_lbl = f"{area_lbl} [{grade}]"
        bp_chest_sources.setdefault(sid, set()).add(area_lbl)

    bp_boss_sources: Dict[str, set[str]] = {}
    for _, drow in (sp.get("DT_PalDropItem") or {}).items():
        cid = str(drow.get("CharacterID") or "")
        is_alpha = cid.startswith("BOSS_")
        pname = l10n.pal_name(cid)
        for idx in range(1, 11):
            iid = str(drow.get(f"ItemId{idx}") or "")
            if "Blueprint" in iid and float(drow.get(f"Rate{idx}") or 0.0) > 0:
                lbl = f"{pname} ({'Alpha Boss' if is_alpha else 'Drop'})"
                bp_boss_sources.setdefault(iid, set()).add(lbl)

    _TIER_LABELS = {1: "Uncommon", 2: "Rare", 3: "Epic", 4: "Legendary"}
    seen_schem: set[Tuple[str, str]] = set()
    for bp_id, bp_row in items_dt.items():
        if not bp_id.startswith("Blueprint_"):
            continue
        rarity = int(bp_row.get("Rarity") or 0)
        if rarity <= 0:
            continue
        srcs = sorted(bp_boss_sources.get(bp_id, set()))[:5] + sorted(bp_chest_sources.get(bp_id, set()))[:5]
        if not srcs:
            continue
        # Resolve base craftable item name from Blueprint_<BaseKey>_<2..5>
        base_slug = re.sub(r"^Blueprint_", "", bp_id)
        base_slug = re.sub(r"_\d+$", "", base_slug)
        base_name = item_id_map.get(base_slug)
        if not base_name:
            # Try appending _Default1 or matching recipe name prefix from bp localized name
            base_name = item_id_map.get(f"{base_slug}_Default1")
        if not base_name:
            bp_disp = item_id_map.get(bp_id, "")
            clean_disp = re.sub(r"\s*Schematic\s*\d*\s*$", "", bp_disp, flags=re.IGNORECASE).strip()
            if clean_disp in item_id_map.values():
                base_name = clean_disp
        if not base_name or (base_name, bp_id) in seen_schem:
            continue
        seen_schem.add((base_name, bp_id))
        src_obj = _ensure_src(base_name, base_slug)
        src_obj.setdefault("schematics", []).append(
            {
                "static_id": bp_id,
                "name": item_id_map.get(bp_id, _humanize_slug(bp_id)),
                "rarity": min(4, rarity),
                "tier_label": _TIER_LABELS.get(min(4, rarity), f"Tier {rarity}"),
                "sources": srcs[:8],
            }
        )
    for src in item_sources.values():
        if "schematics" in src:
            src["schematics"].sort(key=lambda sc: sc["rarity"])

    # 6. Labor Research Tree (DT_LabResearchDataTable)
    lab_research_list: List[Dict[str, Any]] = []
    for lid, lrow in (ct.get("DT_LabResearchDataTable") or {}).items():
        if "test" in lid.lower():
            continue
        tid = str(lrow.get("TextId") or "")
        lname = l10n.clean_text(l10n.lookup(tid, "DT_LabResearchText")) or _humanize_slug(lid)
        work_raw = str(lrow.get("LabCategoryWorkSuitability") or "").split("::")[-1]
        category = _WORK_SUITABILITY_LABELS.get(work_raw, _humanize_slug(work_raw) or "General")
        eff_over = str(lrow.get("EffectDescriptionTextIdOverwrite") or "")
        ldesc = ""
        if eff_over and eff_over != "None":
            ldesc = l10n.clean_text(l10n.lookup(eff_over, "DT_LabResearchText"))
        if not ldesc:
            et = str(lrow.get("EffectType") or "").split("::")[-1]
            ev = float(lrow.get("EffectValue") or 0.0)
            if et and et != "no" and ev != 0:
                ldesc = f"{category} {_humanize_slug(et)} +{ev:g}%"
        mats: List[Dict[str, Any]] = []
        for idx in range(1, 5):
            mid = str(lrow.get(f"Material{idx}_Id") or "None")
            mcnt = int(lrow.get(f"Material{idx}_Count") or 0)
            if mid and mid != "None" and mcnt > 0:
                mnm = item_id_map.get(mid) or _humanize_slug(mid)
                mats.append(
                    {
                        "item_name": mnm,
                        "qty": mcnt,
                        "icon_url": _item_icon(mid, items_dt.get(mid)),
                    }
                )
        req_id = str(lrow.get("RequiredResearchId") or "None")
        lab_research_list.append(
            {
                "id": lid,
                "name": lname,
                "category": category,
                "effect": ldesc or "Unlocks Lab Upgrade",
                "prereq_id": "" if req_id == "None" else req_id,
                "work_amount": int(lrow.get("RequiredWorkAmount") or 0),
                "is_essential": bool(lrow.get("bIsEssential")),
                "materials": mats,
            }
        )
    lab_research_list.sort(key=lambda r: (r["category"], r["work_amount"], r["name"]))

    compendium = {
        "pals": pals_list,
        "breeding_specials": breeding_specials,
        "habitats": habitats,
        "item_sources": item_sources,
        "passives": passives_map,
        "lab_research": lab_research_list,
        "ft_guid_map": ft_guid_map,
    }
    return pack, compendium, item_id_map, (plateau_xy or (682.0, 520.0)), (tree_entry_xy or (895.0, 515.0))


def main() -> None:
    src_map = EXPORTS_DIR / "palworld_palpagos_4k.webp"
    src_tree = EXPORTS_DIR / "palworld_worldtree_4k.webp"
    if not src_map.is_file():
        raise FileNotFoundError(f"Missing 4K map image: {src_map}")
    MAPS_DIR.mkdir(parents=True, exist_ok=True)
    dst_map = MAPS_DIR / "palworld_palpagos.webp"
    shutil.copy2(src_map, dst_map)
    if src_tree.is_file():
        shutil.copy2(src_tree, MAPS_DIR / "palworld_worldtree.webp")

    pack, compendium, item_id_map, (base_x, base_y), (tree_bx, tree_by) = build_sidequest_pack()
    pack_path = EXPORTS_DIR / "palworld_sidequest_pack.json"
    pack_bytes = json.dumps(pack, indent=2).encode("utf-8")
    pack_path.write_bytes(pack_bytes)

    cal = SidequestCoordCalibration(
        enabled=True,
        mode="two_point",
        p1_label="PalpagosBoundsNW",
        p1_world_x=MAIN_MIN_Y,
        p1_world_y=MAIN_MAX_X,
        p1_map_x=0.0,
        p1_map_y=0.0,
        p2_label="PalpagosBoundsSE",
        p2_world_x=MAIN_MAX_Y,
        p2_world_y=MAIN_MIN_X,
        p2_map_x=1000.0,
        p2_map_y=1000.0,
    )

    stages = [
        {"stage": 1, "title": "Early Base & Spheres (Lv 1–15)", "focus": "Plateau of Beginnings, Stone/Wood Base, Syndicate Tower"},
        {"stage": 2, "title": "Ore, Ingots & Bamboo Groves (Lv 15–30)", "focus": "Metal Ore clusters, Sphere Workbench, Free Pal Tower"},
        {"stage": 3, "title": "Volcano, Desert & Tundra (Lv 30–45)", "focus": "Mount Obsidian, Desiccated Desert, Astral Mountains"},
        {"stage": 4, "title": "Sakurajima & Plasteel (Lv 45–55)", "focus": "Crude Oil, Moonflower Tower, Legendaries"},
        {"stage": 5, "title": "Feybreak & Endgame Raids (Lv 55–65)", "focus": "Hexolite, Feybreak Tower, Summoned Raid Bosses"},
    ]

    conn = get_sidequest_connection()
    try:
        exists = conn.execute("SELECT id FROM sq_games WHERE id = 'palworld'").fetchone()
        if not exists:
            create_game(
                conn,
                name="Palworld",
                world_name="Palpagos Islands",
                genre="Open-World Creature Survival",
                accent="sky",
                map_mode="custom_image",
                map_image_url="/api/sidequest/maps/palworld_palpagos.webp",
                map_embed_url="https://mapgenie.io/palworld/maps/palpagos-islands?embed=light",
            )
        update_game(
            conn,
            "palworld",
            {
                "world_name": "Palpagos Islands",
                "genre": "Open-World Creature Survival",
                "map_image_url": "/api/sidequest/maps/palworld_palpagos.webp",
                "map_embed_url": "https://mapgenie.io/palworld/maps/palpagos-islands?embed=light",
                "map_mode": "custom_image",
                "base_x": base_x,
                "base_y": base_y,
                "base_label": "Hill of Beginnings",
                "coord_calibration": cal,
                "sub_maps": [
                    {
                        "id": "main",
                        "name": "Palpagos Islands",
                        "image_url": "/api/sidequest/maps/palworld_palpagos.webp",
                        "base_x": base_x,
                        "base_y": base_y,
                    },
                    {
                        "id": "world_tree",
                        "name": "World Tree",
                        "image_url": "/api/sidequest/maps/palworld_worldtree.webp",
                        "base_x": tree_bx,
                        "base_y": tree_by,
                    },
                ],
            },
        )
        conn.execute(
            "UPDATE sq_games SET stages_json = ? WHERE id = 'palworld'",
            (json.dumps(stages),),
        )
        conn.commit()

        res = commit_import_file(
            conn,
            game_id="palworld",
            raw_bytes=pack_bytes,
            filename="palworld_sidequest_pack.json",
            options=SidequestImportCommitOptions(
                target_kind="pack",
                coord_mode="direct",
                replace_unmatched_imported=True,
            ),
            calibration=cal,
        )
        set_game_data(conn, "palworld", "compendium", compendium, commit=False)
        set_game_data(conn, "palworld", "item_id_map", item_id_map, commit=False)
        conn.commit()
        print(
            "INGEST COMPLETE:",
            res.model_dump(),
            f"pals={len(compendium['pals'])}",
            f"specials={len(compendium['breeding_specials'])}",
            f"habitats={len(compendium['habitats'])}",
            f"passives={len(compendium['passives'])}",
            f"lab_research={len(compendium['lab_research'])}",
            f"ft_guids={len(compendium['ft_guid_map'])}",
            f"item_sources={len(compendium['item_sources'])}",
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
