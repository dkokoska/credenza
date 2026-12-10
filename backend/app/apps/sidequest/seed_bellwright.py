"""Flagship Bellwright (Karvenia) dataset for Sidequest."""

from typing import Any, Dict, List


def _pin(
    pid: str,
    title: str,
    group_name: str,
    category: str,
    region: str,
    x: float,
    y: float,
    description: str,
    difficulty: str = "",
) -> Dict[str, Any]:
    return {
        "id": pid,
        "title": title,
        "group_name": group_name,
        "category": category,
        "region": region,
        "x": float(x),
        "y": float(y),
        "description": description,
        "difficulty": difficulty,
        "notes": "",
        "found": False,
        "is_custom": False,
    }


def _recipe(
    rid: str,
    name: str,
    category: str,
    station: str,
    skill_req: str,
    output_qty: float,
    craft_time_sec: int,
    ingredients: List[tuple[str, float]],
    gather_sources: List[str] | None = None,
    notes: str = "",
) -> Dict[str, Any]:
    return {
        "id": rid,
        "name": name,
        "category": category,
        "station": station,
        "skill_req": skill_req,
        "output_qty": float(output_qty),
        "craft_time_sec": int(craft_time_sec),
        "ingredients": [{"item_name": n, "qty": float(q)} for n, q in ingredients],
        "gather_sources": list(gather_sources or []),
        "notes": notes,
    }


def _tech(
    tid: str,
    name: str,
    tier: str,
    category: str,
    prereq: str,
    materials_required: bool,
    material_summary: str,
    description: str,
) -> Dict[str, Any]:
    return {
        "id": tid,
        "name": name,
        "tier": tier,
        "category": category,
        "prereq": prereq,
        "materials_required": bool(materials_required),
        "material_summary": material_summary,
        "description": description,
        "unlocked": False,
    }


def _quest(
    qid: str,
    title: str,
    quest_type: str,
    act_or_group: str,
    region: str,
    giver: str,
    prereq: str,
    rewards: str,
    steps: List[str],
    sort_order: int,
) -> Dict[str, Any]:
    return {
        "id": qid,
        "title": title,
        "quest_type": quest_type,
        "act_or_group": act_or_group,
        "region": region,
        "giver": giver,
        "prereq": prereq,
        "rewards": rewards,
        "status": "not_started",
        "steps": [{"text": s, "done": False} for s in steps],
        "notes": "",
        "sort_order": sort_order,
    }


BELLWRIGHT_SEED: Dict[str, Any] = {
    "id": "bellwright",
    "name": "Bellwright",
    "world_name": "Karvenia",
    "genre": "Medieval Survival RPG",
    "accent": "amber",
    "map_mode": "bellwright_svg",
    "map_image_url": "",
    "map_embed_url": "",
    "base_x": 415.0,
    "base_y": 645.0,
    "base_label": "Haerndean Outskirts",
    "active_stage": 1,
    "regions": [
        "Lowlands",
        "Crimson River",
        "Northern Highlands",
        "Eastern Woodlands",
        "Southern Marsh",
        "Brigand Frontier",
    ],
    "stages": [
        {
            "step": 1,
            "title": "Just Starting",
            "summary": "Set up camp south of Haerndean, gather Flax, River Reeds, and Hemp, buy early Straps, and recruit your first villagers.",
            "focus_categories": ["Village", "Flax Plants", "River Reed", "Hemp", "Trader"],
        },
        {
            "step": 2,
            "title": "Gathering & Farming",
            "summary": "Locate Copper & Tin ore veins, Garlic, Sage, and Wheat fields to transition out of starter gear and stabilize food supply.",
            "focus_categories": ["Copper Ore", "Tin Ore", "Garlic", "Sage", "Wheat", "Shrine"],
        },
        {
            "step": 3,
            "title": "Mining & Metal",
            "summary": "Tap Northern Highland Iron Ore, Southern Marsh Peat & Mosses, and build Bloomery & Blacksmith workshops for Age 2/3 gear.",
            "focus_categories": ["Iron Ore", "Peat", "Granite", "Mosses", "Copper Ore"],
        },
        {
            "step": 4,
            "title": "Bandits & Liberation",
            "summary": "Clear Easy–Very Hard bandit camps, equip Brigandine & shields, raise village Bell Towers, and storm Lord Ashbourne's Brigand HQ.",
            "focus_categories": ["Bandit Camp", "Village", "Bear", "Brigand HQ"],
        },
    ],
    "pins": [
        # ── Settlements & POIs ────────────────────────────────────────────────
        _pin("bw-vil-haerndean", "Haerndean", "Settlements & POIs", "Village", "Lowlands", 415, 645, "Starter friendly Lowlands village & recruitment hub.", "Diff 0"),
        _pin("bw-vil-padstow", "Padstow", "Settlements & POIs", "Village", "Lowlands", 300, 560, "Western Lowlands village near Wheat & Hemp patches.", "Diff 1"),
        _pin("bw-vil-bradford", "Bradford", "Settlements & POIs", "Village", "Eastern Woodlands", 535, 595, "Crossroads farming settlement east of Haerndean.", "Diff 1"),
        _pin("bw-vil-farnworth", "Farnworth", "Settlements & POIs", "Village", "Crimson River", 585, 430, "Strategic Crimson River crossing guarding Tin & Copper routes.", "Diff 2"),
        _pin("bw-vil-blackridge", "Blackridgepool", "Settlements & POIs", "Village", "Southern Marsh", 710, 745, "Marshland town bordered by Peat bogs, Cranberries, and Iron edges.", "Diff 2"),
        _pin("bw-vil-horndean", "Horndean", "Settlements & POIs", "Village", "Northern Highlands", 240, 290, "Fortified northwestern highland village near Copper & Iron.", "Diff 3"),
        _pin("bw-vil-crasmere", "Crasmere", "Settlements & POIs", "Village", "Northern Highlands", 520, 225, "Highland mining stronghold close to rich Iron & Granite cliffs.", "Diff 3"),
        _pin("bw-poi-hq", "Lord Ashbourne Brigand HQ", "Settlements & POIs", "Brigand HQ", "Brigand Frontier", 825, 220, "Heavily guarded Brigand fortress & late-game liberation climax.", "Very Hard"),
        _pin("bw-poi-shrine1", "Shrine of Old Oaks", "Settlements & POIs", "Shrine", "Lowlands", 360, 710, "Ancient Legacy Shrine overlooking the southern Lowlands ridge."),
        _pin("bw-poi-shrine2", "Crimson Ford Shrine", "Settlements & POIs", "Shrine", "Crimson River", 470, 445, "Riverside Ancient Legacy Shrine requiring herbal tribute."),
        _pin("bw-poi-shrine3", "Highland Watch Shrine", "Settlements & POIs", "Shrine", "Northern Highlands", 385, 210, "Mountain shrine carved beneath stone monoliths."),
        _pin("bw-poi-ruins1", "Sunken Mill Ruins", "Settlements & POIs", "Ruins", "Southern Marsh", 645, 790, "Collapsed stone mill holding hidden supply chests."),
        _pin("bw-poi-ruins2", "Old Watchtower Ruins", "Settlements & POIs", "Ruins", "Eastern Woodlands", 665, 510, "Abandoned border tower overlooking the woodland road."),
        _pin("bw-poi-jail1", "Roadside Prisoner Cage", "Settlements & POIs", "Prisoner", "Lowlands", 480, 680, "Guarded brigand wagon holding a skilled craftsman captive."),

        # ── Ore & Mining ──────────────────────────────────────────────────────
        _pin("bw-ore-cu1", "South Haerndean Copper Vein", "Ore & Mining", "Copper Ore", "Lowlands", 430, 735, "Reliable early Copper Ore outcrop south of Haerndean."),
        _pin("bw-ore-cu2", "Wheatfield Ridge Copper", "Ore & Mining", "Copper Ore", "Lowlands", 250, 620, "Cluster of 4 Copper nodes on rocky western slope."),
        _pin("bw-ore-cu3", "Farnworth Bluff Copper", "Ore & Mining", "Copper Ore", "Crimson River", 615, 485, "High-yield Copper cluster above the Crimson River bend."),
        _pin("bw-ore-cu4", "Horndean Ridge Copper", "Ore & Mining", "Copper Ore", "Northern Highlands", 285, 345, "Rich highland Copper ledge near pine woods."),
        _pin("bw-ore-sn1", "Crimson Bend Tin Deposit", "Ore & Mining", "Tin Ore", "Crimson River", 455, 515, "Accessible Tin Ore seam along gravel riverbank."),
        _pin("bw-ore-sn2", "Bradford Quarry Tin", "Ore & Mining", "Tin Ore", "Eastern Woodlands", 605, 620, "Exposed Tin veins nestled in mossy boulders."),
        _pin("bw-ore-sn3", "Padstow Creek Tin", "Ore & Mining", "Tin Ore", "Lowlands", 215, 480, "Tin cluster west of Padstow; moderate wolf presence."),
        _pin("bw-ore-fe1", "Crasmere Iron Cliffs", "Ore & Mining", "Iron Ore", "Northern Highlands", 555, 175, "Dense endgame Iron Ore ridge ideal for Mining Hut outpost."),
        _pin("bw-ore-fe2", "Highland Pass Iron Seam", "Ore & Mining", "Iron Ore", "Northern Highlands", 350, 260, "5 Iron Ore boulders along mountain ravine."),
        _pin("bw-ore-fe3", "Eastern Crag Iron Deposit", "Ore & Mining", "Iron Ore", "Brigand Frontier", 735, 345, "High-density Iron deposit near Brigand patrols."),
        _pin("bw-ore-fe4", "Blackridge North Iron", "Ore & Mining", "Iron Ore", "Southern Marsh", 755, 650, "Accessible Iron cluster north of Blackridgepool."),
        _pin("bw-ore-gr1", "Highland Granite Face", "Ore & Mining", "Granite", "Northern Highlands", 460, 280, "Quarrying wall rich in Granite blocks for Age 2+ foundations."),
        _pin("bw-ore-gr2", "Padstow Crags Granite", "Ore & Mining", "Granite", "Lowlands", 275, 705, "Lowlands Granite boulders near coastal cliffs."),
        _pin("bw-ore-pt1", "Blackridge Peat Bog", "Ore & Mining", "Peat", "Southern Marsh", 650, 725, "Primary Peat digging ground required for Bloomery smelting."),
        _pin("bw-ore-pt2", "East Marsh Peat Hollows", "Ore & Mining", "Peat", "Southern Marsh", 790, 775, "Sprawling Peat bed yielding fuel for charcoal & furnaces."),

        # ── Farming & Herbs ───────────────────────────────────────────────────
        _pin("bw-frm-flax1", "Haerndean Flax Meadow", "Farming & Herbs", "Flax Plants", "Lowlands", 385, 610, "Thick wild Flax patch essential for Simple Cord & Linen."),
        _pin("bw-frm-flax2", "Padstow North Flax Field", "Farming & Herbs", "Flax Plants", "Lowlands", 325, 505, "Wide meadow dense with mature Flax stalks."),
        _pin("bw-frm-hemp1", "South Lowlands Hemp Grove", "Farming & Herbs", "Hemp", "Lowlands", 345, 675, "Dense Hemp stand for early Rope & Sack crafting."),
        _pin("bw-frm-hemp2", "Bradford Glade Hemp", "Farming & Herbs", "Hemp", "Eastern Woodlands", 580, 565, "Shaded clearing packed with wild Hemp."),
        _pin("bw-frm-reed1", "Haerndean Stream Reeds", "Farming & Herbs", "River Reed", "Lowlands", 440, 595, "Shallow riverbank lined with River Reeds for thatch roofs."),
        _pin("bw-frm-reed2", "Crimson Bank Reeds", "Farming & Herbs", "River Reed", "Crimson River", 510, 460, "Long stretch of River Reeds along the Crimson River."),
        _pin("bw-frm-gar1", "Padstow Valley Garlic", "Farming & Herbs", "Garlic", "Lowlands", 255, 540, "Wild Garlic beds prized for stamina & healing stews."),
        _pin("bw-frm-gar2", "Bradford Orchard Garlic", "Farming & Herbs", "Garlic", "Eastern Woodlands", 500, 640, "Scented Garlic clusters near abandoned fenceposts."),
        _pin("bw-frm-sage1", "Farnworth Foothill Sage", "Farming & Herbs", "Sage", "Crimson River", 545, 375, "Fragrant wild Sage used in medicinal poultices."),
        _pin("bw-frm-sage2", "Shrine Clearing Sage", "Farming & Herbs", "Sage", "Lowlands", 375, 755, "Herbal grove near the Shrine of Old Oaks."),
        _pin("bw-frm-wht1", "Old Miller Wheat Fields", "Farming & Herbs", "Wheat", "Lowlands", 335, 590, "Wild & untended Wheat rows for Flour & Straw."),
        _pin("bw-frm-wht2", "Bradford Terraced Wheat", "Farming & Herbs", "Wheat", "Eastern Woodlands", 565, 650, "Sunny Wheat hillside harvested for Bakery recipes."),
        _pin("bw-frm-crn1", "Blackridge Cranberry Mire", "Farming & Herbs", "Cranberries", "Southern Marsh", 675, 815, "Marshland bushes packed with tart Cranberries."),
        _pin("bw-frm-mos1", "Sunken Log Moss Cluster", "Farming & Herbs", "Mosses", "Southern Marsh", 610, 745, "Damp tree trunks rich in Mosses for insulation & alchemy."),

        # ── Traders & Villagers ───────────────────────────────────────────────
        _pin("bw-trd-craft1", "Wandering Craftsman", "Traders & Villagers", "Trader", "Lowlands", 390, 690, "Independent Craftsman selling Leather Straps & Copper Nails early game."),
        _pin("bw-trd-fish1", "Crimson River Fisherman", "Traders & Villagers", "Trader", "Crimson River", 495, 520, "Sells Pike, Carp, and fishing bait along the dock."),
        _pin("bw-trd-herb1", "Marsh Herbalist", "Traders & Villagers", "Herbalist", "Southern Marsh", 740, 720, "Stocks Sage, Mosses, Cranberries, and healing salves."),
        _pin("bw-trd-merch1", "Farnworth Traveling Merchant", "Traders & Villagers", "Merchant", "Crimson River", 605, 415, "Caravan merchant buying excess bronze tools & pelts."),
        _pin("bw-trd-inn1", "Haerndean Innkeeper", "Traders & Villagers", "Innkeeper", "Lowlands", 422, 636, "Sells hearty stews, ale, and tracks local rumor leads."),

        # ── Bandit Camps ──────────────────────────────────────────────────────
        _pin("bw-bnd-easy1", "Woodcutter Thicket Camp", "Bandit Camps", "Bandit Camp", "Lowlands", 485, 610, "3–4 lightly armed scavengers. Good early renown target.", "Easy"),
        _pin("bw-bnd-easy2", "West Ridge Poacher Camp", "Bandit Camps", "Bandit Camp", "Lowlands", 230, 585, "Small poacher camp guarding Copper crate loot.", "Easy"),
        _pin("bw-bnd-med1", "Riverbank Marauder Camp", "Bandit Camps", "Bandit Camp", "Crimson River", 435, 395, "Mixed archers & shieldmen blocking northern river road.", "Medium"),
        _pin("bw-bnd-med2", "Mire Tollgate Camp", "Bandit Camps", "Bandit Camp", "Southern Marsh", 585, 705, "Palisaded bandit outpost taxing traffic toward Blackridgepool.", "Medium"),
        _pin("bw-bnd-hard1", "Ironcliff Brigand Garrison", "Bandit Camps", "Bandit Camp", "Northern Highlands", 460, 195, "Armored halberdiers protecting Crasmere ore routes.", "Hard"),
        _pin("bw-bnd-vh1", "Frontier Redoubt", "Bandit Camps", "Bandit Camp", "Brigand Frontier", 760, 290, "Elite Brigand heavy infantry garrison before HQ.", "Very Hard"),

        # ── Wildlife ──────────────────────────────────────────────────────────
        _pin("bw-wld-boar1", "Lowlands Boar Thicket", "Wildlife", "Boar", "Lowlands", 355, 535, "Active Boar grazing woods; reliable early Hide & Tough Meat."),
        _pin("bw-wld-wolf1", "Crimson Gorge Wolf Pack", "Wildlife", "Wolf", "Crimson River", 515, 355, "Hunting Wolf den guarding passage into the Highlands."),
        _pin("bw-wld-bear1", "Highland Grizzly Cave", "Wildlife", "Bear", "Northern Highlands", 305, 220, "Territorial Bear cavern; drops Thick Pelts for Age 3 armor."),
    ],
    "recipes": [
        # Base Craftables
        _recipe("bw-rec-cord", "Simple Cord", "Cloth & Cordage", "Workbench", "None", 2, 4, [("Flax", 2)], ["Flax Plants"], "Essential binding used across Age 1 tools and frames."),
        _recipe("bw-rec-thread", "Linen Thread", "Cloth & Cordage", "Loom", "Crafting 1", 2, 6, [("Flax", 3)], ["Flax Plants"]),
        _recipe("bw-rec-cloth", "Linen Cloth", "Cloth & Cordage", "Loom", "Crafting 2", 1, 12, [("Linen Thread", 3), ("Hemp", 1)]),
        _recipe("bw-rec-rope", "Fine Rope", "Cloth & Cordage", "Spinning Wheel", "Crafting 2", 1, 10, [("Hemp", 3), ("Simple Cord", 2)]),
        _recipe("bw-rec-plank", "Plank", "Building Materials", "Sawmill", "None", 2, 8, [("Logs", 1)], ["Woodland Logging"]),
        _recipe("bw-rec-hdplank", "Hardwood Plank", "Building Materials", "Lumbermill", "Crafting 3", 2, 12, [("Hardwood Logs", 1)], ["Highland Hardwood"]),
        _recipe("bw-rec-charcoal", "Charcoal", "Ore & Stone", "Charcoal Kiln", "None", 3, 18, [("Wood", 2), ("Peat", 1)], ["Peat", "Woodland Logging"]),
        _recipe("bw-rec-leather", "Leather", "Animal Materials", "Tanning Rack", "Crafting 1", 1, 14, [("Raw Hide", 2), ("Bark", 2)], ["Boar", "Wolf", "Bear"]),
        _recipe("bw-rec-strap", "Strap", "Animal Materials", "Toolmaker", "Crafting 1", 2, 6, [("Leather", 1)], [], "Can also be bought early from Wandering Craftsman."),
        _recipe("bw-rec-cu-ingot", "Copper Ingot", "Metal", "Smelter", "Crafting 2", 1, 15, [("Copper Ore", 2), ("Charcoal", 1)], ["Copper Ore"]),
        _recipe("bw-rec-sn-ingot", "Tin Ingot", "Metal", "Smelter", "Crafting 2", 1, 15, [("Tin Ore", 2), ("Charcoal", 1)], ["Tin Ore"]),
        _recipe("bw-rec-brz-ingot", "Bronze Ingot", "Metal", "Bloomery", "Crafting 3", 2, 20, [("Copper Ingot", 1), ("Tin Ingot", 1), ("Charcoal", 1)]),
        _recipe("bw-rec-fe-ingot", "Iron Ingot", "Metal", "Bloomery", "Crafting 5", 1, 24, [("Iron Ore", 2), ("Charcoal", 2)], ["Iron Ore"]),
        _recipe("bw-rec-stl-ingot", "Steel Ingot", "Metal", "Blast Furnace", "Crafting 7", 1, 30, [("Iron Ingot", 2), ("Charcoal", 3), ("Peat", 1)]),
        _recipe("bw-rec-rivets", "Bronze Rivets", "Components", "Blacksmith", "Crafting 3", 4, 8, [("Bronze Ingot", 1)]),
        _recipe("bw-rec-nails", "Iron Nails", "Components", "Blacksmith", "Crafting 4", 6, 8, [("Iron Ingot", 1)]),

        # Finished Gear & Structures (Multi-tier BOM showcase)
        _recipe("bw-rec-pick", "Bronze Pickaxe", "Tools", "Toolmaker", "Crafting 3", 1, 22, [("Bronze Ingot", 2), ("Hardwood Plank", 1), ("Strap", 2), ("Simple Cord", 2)], [], "Required to mine Northern Highland Iron Ore seams."),
        _recipe("bw-rec-hatchet", "Iron Hatchet", "Tools", "Blacksmith", "Crafting 5", 1, 24, [("Iron Ingot", 2), ("Hardwood Plank", 1), ("Strap", 2), ("Iron Nails", 2)]),
        _recipe("bw-rec-bow", "Reinforced Shortbow", "Weapons", "Weaponsmith", "Crafting 4", 1, 28, [("Hardwood Plank", 2), ("Fine Rope", 1), ("Linen Thread", 2), ("Bronze Rivets", 2)]),
        _recipe("bw-rec-shield", "Heater Shield", "Armour & Clothing", "Armorer", "Crafting 5", 1, 32, [("Iron Ingot", 2), ("Plank", 4), ("Leather", 2), ("Iron Nails", 4)]),
        _recipe("bw-rec-brigandine", "Brigandine Armor", "Armour & Clothing", "Armorer", "Crafting 7", 1, 45, [("Steel Ingot", 3), ("Leather", 4), ("Linen Cloth", 3), ("Bronze Rivets", 6), ("Strap", 4)]),
        _recipe("bw-rec-stew", "Fine Hunter Stew", "Food & Herbs", "Cauldron", "Cooking 2", 2, 16, [("Tough Meat", 2), ("Garlic", 2), ("Cranberries", 2), ("Sage", 1)], ["Boar", "Garlic", "Cranberries", "Sage"]),
        _recipe("bw-rec-bloomery", "Bloomery Furnace Kit", "Buildings", "Construction", "Crafting 3", 1, 40, [("Granite", 8), ("Plank", 6), ("Copper Ingot", 2), ("Simple Cord", 4)], ["Granite"]),
        _recipe("bw-rec-minhut", "Mining Hut Kit", "Buildings", "Construction", "Crafting 4", 1, 50, [("Hardwood Plank", 10), ("Granite", 6), ("Iron Nails", 8), ("Fine Rope", 2)], ["Granite"]),
    ],
    "tech_nodes": [
        # Age 1
        _tech("bw-tech-1", "Simple Workbench", "Age 1", "Buildings", "", True, "Wood 8, Stone 4, Flax 2", "Foundation crafting bench for starter cordage and camp frames."),
        _tech("bw-tech-2", "Foraging Camp", "Age 1", "Buildings", "Simple Workbench", True, "Wood 10, River Reed 8", "Assigns a villager to harvest berries, Garlic, Flax, and Herbs."),
        _tech("bw-tech-3", "Lumberjack Shack", "Age 1", "Buildings", "Simple Workbench", True, "Logs 8, Simple Cord 4", "Automated timber harvesting station."),
        _tech("bw-tech-4", "Tanning Rack", "Age 1", "Buildings", "Simple Workbench", True, "Wood 6, Simple Cord 2", "Processes Raw Hide and Bark into Leather."),
        _tech("bw-tech-5", "Spinning Wheel & Loom", "Age 1", "Materials", "Simple Workbench", True, "Plank 6, Flax 6", "Converts Flax & Hemp into Linen Thread, Fine Rope, and Cloth."),
        _tech("bw-tech-6", "Crude Pickaxe", "Age 1", "Tools", "Simple Workbench", True, "Stone 3, Wood 2, Simple Cord 2", "Starter mining tool capable of breaking Tin & Copper veins."),
        _tech("bw-tech-7", "Sturdy Cudgel & Bow", "Age 1", "Weapons", "Simple Workbench", True, "Wood 4, Hemp 3", "Starter defense gear against Lowlands wolves & poachers."),
        _tech("bw-tech-8", "Padded Tunic", "Age 1", "Armor", "Spinning Wheel & Loom", True, "Linen Cloth 2, Leather 1", "Light cloth tunic offering basic slash protection."),
        _tech("bw-tech-9", "Housing Tent", "Age 1", "Buildings", "", True, "Logs 6, Flax 8, River Reed 10", "Expands settlement villager population cap by +2."),

        # Age 2
        _tech("bw-tech-10", "Charcoal Kiln", "Age 2", "Materials", "Simple Workbench", True, "Stone 10, Peat 4, Wood 6", "Produces high-heat Charcoal required by Smelters and Bloomeries."),
        _tech("bw-tech-11", "Smelter", "Age 2", "Buildings", "Charcoal Kiln", True, "Granite 6, Copper Ore 2", "Refines Copper & Tin ore into ingots."),
        _tech("bw-tech-12", "Bronze Alloying", "Age 2", "Materials", "Smelter", True, "Copper Ingot 2, Tin Ingot 2", "Unlocks Bronze Ingots and Bronze Rivets for Age 2 gear."),
        _tech("bw-tech-13", "Toolmaker Workshop", "Age 2", "Buildings", "Bronze Alloying", True, "Plank 10, Bronze Ingot 2", "Crafts Bronze Pickaxes, Straps, and advanced farming tools."),
        _tech("bw-tech-14", "Bronze Pickaxe Mastery", "Age 2", "Tools", "Toolmaker Workshop", True, "Bronze Ingot 2, Hardwood Plank 1", "Allows mining of Iron Ore veins in Northern Highlands."),
        _tech("bw-tech-15", "Lumbermill", "Age 2", "Buildings", "Lumberjack Shack", True, "Plank 12, Bronze Rivets 4", "Processes Hardwood Logs into Hardwood Planks."),
        _tech("bw-tech-16", "Town Hall & Bell Tower", "Age 2", "Buildings", "Housing Tent", True, "Hardwood Plank 12, Granite 10, Bronze Ingot 3", "Required civic structure to rally militias and trigger Village Liberation."),
        _tech("bw-tech-17", "Reinforced Shortbow", "Age 2", "Weapons", "Toolmaker Workshop", True, "Hardwood Plank 2, Fine Rope 1", "High-draw bow effective against Medium Bandit Camp shields."),
        _tech("bw-tech-18", "Leather Brigandine", "Age 2", "Armor", "Tanning Rack", True, "Leather 4, Bronze Rivets 4", "Balanced medium armor for skirmishes."),
        _tech("bw-tech-19", "Cauldron Kitchen", "Age 2", "Buildings", "Foraging Camp", False, "", "Unlocks multi-ingredient herbal stews and buff rations."),

        # Age 3
        _tech("bw-tech-20", "Bloomery Furnace", "Age 3", "Buildings", "Smelter", True, "Granite 12, Copper Ingot 4", "High-temperature furnace able to smelt Iron Ore & Bronze at scale."),
        _tech("bw-tech-21", "Blacksmith Guildhall", "Age 3", "Buildings", "Bloomery Furnace", True, "Hardwood Plank 14, Iron Ingot 6", "Forges Iron Hatchets, Heater Shields, Nails, and heavy blades."),
        _tech("bw-tech-22", "Mining Hut Outpost", "Age 3", "Buildings", "Blacksmith Guildhall", True, "Hardwood Plank 10, Iron Nails 8", "Remote outpost allowing workers to mine Highland Iron automatically."),
        _tech("bw-tech-23", "Blast Furnace & Steel", "Age 3", "Materials", "Bloomery Furnace", True, "Iron Ingot 4, Peat 4, Charcoal 6", "Smelts Carbon Steel ingots for elite Brigandine and greatswords."),
        _tech("bw-tech-24", "Heater Shield Forge", "Age 3", "Armor", "Blacksmith Guildhall", True, "Iron Ingot 2, Plank 4", "Heavy kite/heater shield built to stop Brigand crossbows."),
        _tech("bw-tech-25", "Heavy Brigandine Armor", "Age 3", "Armor", "Blast Furnace & Steel", True, "Steel Ingot 3, Leather 4, Bronze Rivets 6", "Top-tier plated coat essential before assaulting Brigand HQ."),
        _tech("bw-tech-26", "Knightly Bastard Sword", "Age 3", "Weapons", "Blast Furnace & Steel", True, "Steel Ingot 3, Strap 2", "Long-reach Age 3 steel blade for Heavy Brigands."),
        _tech("bw-tech-27", "Master Bakery & Mill", "Age 3", "Buildings", "Cauldron Kitchen", True, "Hardwood Plank 8, Wheat 12", "Sustains large liberation armies with high-morale baked rations."),
        _tech("bw-tech-28", "Manor Stronghold", "Age 3", "Buildings", "Town Hall & Bell Tower", True, "Granite 20, Hardwood Plank 16, Steel Ingot 4", "Lordship headquarters anchoring full regional command."),
    ],
    "quests": [
        # Main Story
        _quest("bw-q-main1", "A Fugitive's Arrival", "main", "Act 1 · Dawn in Karvenia", "Lowlands", "Lubomir", "", "500 Renown, Workbench Unlock", ["Speak with Lubomir outside Haerndean", "Place a Personal Campfire and Simple Workbench", "Gather Flax and Wood around the Lowlands"], 1),
        _quest("bw-q-main2", "Maiden Voyage", "main", "Act 1 · Dawn in Karvenia", "Lowlands", "Elder of Haerndean", "A Fugitive's Arrival", "300 Gold, 2x Strap, Haerndean Trust +1", ["Purchase or craft 2 Leather Straps", "Clear Woodcutter Thicket Bandit Camp", "Report back to Haerndean Elder"], 2),
        _quest("bw-q-main3", "Proof of Loyalty", "main", "Act 1 · Dawn in Karvenia", "Lowlands", "Village Bailiff", "Maiden Voyage", "750 Renown, Padstow Map Pin", ["Recruit at least 2 settlers into your camp", "Supply 10 Linen/Food rations to Haerndean", "Investigate the Roadside Prisoner Cage"], 3),
        _quest("bw-q-main4", "Bronze & Blood", "main", "Act 2 · Shadows Over Crimson River", "Crimson River", "Master Blacksmith", "Proof of Loyalty", "1,200 Renown, Bloomery Blueprint", ["Scout Copper and Tin deposits along Crimson River", "Construct a Smelter and forge 4 Bronze Ingots", "Cross the river bridge toward Farnworth"], 4),
        _quest("bw-q-main5", "Voting & Truth and Power", "main", "Act 2 · Shadows Over Crimson River", "Crimson River", "Magistrate Hagan", "Bronze & Blood", "Village Alliance Charter, Farnworth Trust +2", ["Gather Elder petitions from Bradford and Padstow", "Defeat the Riverbank Marauder patrol", "Present testimony before the Farnworth council"], 5),
        _quest("bw-q-main6", "Liberating the First Bell", "main", "Act 2 · Shadows Over Crimson River", "Lowlands", "Town Marshal", "Voting & Truth and Power", "Haerndean Liberated, +1 Companion Cap", ["Build a Bell Tower in your settlement", "Ring the liberation bell in Haerndean", "Defend the town square against the Brigand Reclamation Party"], 6),
        _quest("bw-q-main7", "The Highland Iron Accord", "main", "Act 3 · March on the Brigands", "Northern Highlands", "Crasmere Thane", "Liberating the First Bell", "Steel Schematic, 2,500 Renown", ["Establish a Mining Outpost near Crasmere Iron Cliffs", "Deliver 10 Iron Ingots to Horndean's armorer", "Clear Ironcliff Brigand Garrison"], 7),
        _quest("bw-q-main8", "Fall of Lord Ashbourne", "main", "Act 3 · March on the Brigands", "Brigand Frontier", "Alliance Commander", "The Highland Iron Accord", "Karvenia Freed, Crown Banner", ["Assemble an armored squad with Heater Shields & Brigandine", "Breach the Frontier Redoubt", "Defeat Lord Ashbourne at Brigands' HQ"], 8),

        # Village Side Quests
        _quest("bw-q-side1", "Straps for the Tanner", "side", "Haerndean", "Lowlands", "Hilda the Tanner", "", "150 Gold, Leather x3", ["Hunt Boars northwest of Haerndean", "Bring 4 Raw Hide to Hilda", "Build a Tanning Rack in your camp"], 9),
        _quest("bw-q-side2", "The Missing Wheat Ledger", "side", "Padstow", "Lowlands", "Miller Garret", "", "200 Gold, Wheat Seed x6", ["Search Old Miller Wheat Fields", "Recover the stolen grain ledger from West Ridge Poachers", "Return the ledger to Miller Garret"], 10),
        _quest("bw-q-side3", "Herbals for the Fever", "side", "Bradford", "Eastern Woodlands", "Apothecary Maeve", "", "350 Renown, Fine Stew x3", ["Collect 6 Wild Garlic from Bradford Orchard", "Gather 4 Sage near the foothill woods", "Deliver herbs to Bradford Apothecary"], 11),
        _quest("bw-q-side4", "Black Tusker Hunt", "side", "Bradford", "Eastern Woodlands", "Huntsman Orin", "The Missing Wheat Ledger", "Black Tusker Tusk Trophy, +500 Renown", ["Track hoofprints east of Old Watchtower Ruins", "Prepare Reinforced Shortbow & Fine Stew", "Slay the giant Black Tusker boar"], 12),
        _quest("bw-q-side5", "Peat Runners of Blackridge", "side", "Blackridgepool", "Southern Marsh", "Peat Warden", "", "400 Gold, Swamp Boots", ["Clear Mire Tollgate Camp", "Harvest 12 Peat from Blackridge Peat Bog", "Deliver Peat crates to the smelter"], 13),
        _quest("bw-q-side6", "Steel for the Northern Watch", "side", "Crasmere", "Northern Highlands", "Watch Captain", "", "1,000 Renown, Heater Shield Plan", ["Mine 8 Iron Ore from Crasmere Cliffs", "Smelt Charcoal using Highland Kilns", "Donate 4 Iron Ingots to Crasmere gatehouse"], 14),

        # Ancient Legacy Shrines
        _quest("bw-q-shrine1", "Ancient Legacy · Shrine of Old Oaks", "shrine", "Ancient Legacy", "Lowlands", "Stone Inscription", "", "+150 Renown, Ancient Sigil I", ["Travel to the Shrine of Old Oaks south of Haerndean", "Place 3 River Reeds and 2 Garlic on the stone altar"], 15),
        _quest("bw-q-shrine2", "Ancient Legacy · Crimson Ford & Watch", "shrine", "Ancient Legacy", "Crimson River", "Highland Tablet", "Ancient Legacy · Shrine of Old Oaks", "+400 Renown, Relic Amulet", ["Offer Sage at Crimson Ford Shrine", "Slay the Crimson Wolf pack guardian", "Illuminate Highland Watch Shrine above Crasmere"], 16),
    ],
    "journal": [
        {
            "title": "Session 1 — Camp Setup Outside Haerndean",
            "body": "Set base pin south of Haerndean near the Flax Meadow and Stream Reeds. Next priorities: pick up cheap Straps from the Wandering Craftsman, locate Crimson Bend Tin + South Haerndean Copper, and push Age 2 Smelter.",
            "tags": ["bellwright", "base-planning", "age-1"],
        }
    ],
}
