import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.sidequest import ai_builder as sq_ai, db as sq_db, router as sq_router
from app.core import agent_toolkits, database


@pytest.fixture
def sidequest_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_sq_core.db"
    sq_db_file = tmp_path / "test_sidequest.db"
    maps_dir = tmp_path / "sidequest_maps"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sq_db, "SIDEQUEST_DB_PATH", sq_db_file)
    monkeypatch.setattr(sq_router, "SIDEQUEST_MAPS_DIR", maps_dir)
    sq_db._SQ_INITIALIZED_PATHS.clear()
    database.init_db(core_db)
    sq_db.init_sidequest_db(sq_db_file)
    return TestClient(main.app)


def test_sidequest_bellwright_auto_seed_and_pins_and_map_upload(sidequest_client):
    r_ws = sidequest_client.get("/api/sidequest")
    assert r_ws.status_code == 200, r_ws.text
    ws = r_ws.json()
    assert ws["game"]["id"] == "bellwright"
    assert ws["game"]["world_name"] == "Karvenia"
    assert len(ws["pins"]) >= 50
    assert len(ws["recipes"]) >= 20
    assert len(ws["tech_nodes"]) >= 25
    assert len(ws["quests"]) >= 15

    # Create a custom game, upload valid PNG map, reject invalid bytes
    r_new = sidequest_client.post(
        "/api/sidequest/games",
        json={"name": "Enshrouded", "world_name": "Embervale", "genre": "Survival Action RPG"},
    )
    assert r_new.status_code == 200, r_new.text
    new_gid = r_new.json()["game"]["id"]

    # Reject non-image bytes
    r_bad_up = sidequest_client.post(
        f"/api/sidequest/games/{new_gid}/map-upload",
        files={"file": ("bad.txt", b"not-a-png", "text/plain")},
    )
    assert r_bad_up.status_code == 400

    # Upload valid PNG header -> disk-backed /api/sidequest/maps/{filename}
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    r_ok_up = sidequest_client.post(
        f"/api/sidequest/games/{new_gid}/map-upload",
        files={"file": ("map.png", fake_png, "image/png")},
    )
    assert r_ok_up.status_code == 200, r_ok_up.text
    map_url = r_ok_up.json()["map_image_url"]
    assert r_ok_up.json()["map_mode"] == "custom_image"
    assert map_url.startswith("/api/sidequest/maps/")

    r_fetch_map = sidequest_client.get(map_url)
    assert r_fetch_map.status_code == 200
    assert r_fetch_map.content == fake_png

    # Invalid filename / traversal attempt rejected
    assert sidequest_client.get("/api/sidequest/maps/bad.txt").status_code == 400

    # Custom pin CRUD & Mark Found
    r_pin = sidequest_client.post(
        f"/api/sidequest/games/{new_gid}/pins",
        json={
            "title": "Starter Flame Shrine",
            "group_name": "Settlements & POIs",
            "category": "Shrine",
            "region": "Springlands",
            "x": 320.0,
            "y": 410.0,
            "description": "Home flame altar location.",
        },
    )
    assert r_pin.status_code == 200, r_pin.text
    pin_id = r_pin.json()["id"]

    r_mark = sidequest_client.patch(
        f"/api/sidequest/pins/{pin_id}",
        json={"found": True, "notes": "Upgraded to Flame Level 2"},
    )
    assert r_mark.status_code == 200
    assert r_mark.json()["found"] is True
    assert "Flame Level 2" in r_mark.json()["notes"]

    assert sidequest_client.delete(f"/api/sidequest/pins/{pin_id}").status_code == 200


def test_sidequest_resource_finder_compass_and_radius(sidequest_client):
    # South Haerndean Copper Vein is at (430, 735); Haerndean base is (415, 645) -> South (~91.2 units, dir "S")
    # Crimson Bend Tin Deposit is at (455, 515) -> North (~136 units, dir "N")
    r_find = sidequest_client.post(
        "/api/sidequest/games/bellwright/resource-finder",
        json={
            "base_x": 415.0,
            "base_y": 645.0,
            "categories": ["Copper Ore", "Tin Ore", "Flax Plants"],
            "radius": 150.0,
        },
    )
    assert r_find.status_code == 200, r_find.text
    groups = {g["category"]: g for g in r_find.json()["groups"]}

    cu_top = groups["Copper Ore"]["nearest"][0]
    assert cu_top["title"] == "South Haerndean Copper Vein"
    assert cu_top["direction"] == "S"
    assert cu_top["within_radius"] is True
    assert cu_top["distance"] == pytest.approx(91.2, abs=1.0)

    sn_top = groups["Tin Ore"]["nearest"][0]
    assert sn_top["title"] == "Crimson Bend Tin Deposit"
    assert sn_top["direction"] in ("N", "NE")
    assert sn_top["within_radius"] is True


def test_sidequest_recursive_crafting_calculator_and_shopping_list(sidequest_client):
    # Brigandine Armor x1: Steel Ingot x3 + Leather x4 + Linen Cloth x3 + Bronze Rivets x6 + Strap x4
    r_calc = sidequest_client.post(
        "/api/sidequest/games/bellwright/craft-calc",
        json={"recipe_id": "bw-rec-brigandine", "quantity": 1},
    )
    assert r_calc.status_code == 200, r_calc.text
    c1 = r_calc.json()
    assert c1["recipe"]["name"] == "Brigandine Armor"
    assert len(c1["steps"]) >= 6
    assert len(c1["raw_materials"]) >= 5
    steps_by_name = {s["item_name"]: s for s in c1["steps"]}
    # Bronze Rivets makes 4 per batch; needing 6 requires 2 batches -> 8 produced -> 2 leftover!
    assert steps_by_name["Bronze Rivets"]["batches"] == 2
    assert steps_by_name["Bronze Rivets"]["leftover_qty"] == pytest.approx(2.0)

    # Stock subtraction: owning 3 Steel Ingots reduces total raw Iron Ore needed
    raw1 = {r["item_name"]: r["remaining"] for r in c1["raw_materials"]}
    r_calc_owned = sidequest_client.post(
        "/api/sidequest/games/bellwright/craft-calc",
        json={
            "recipe_id": "bw-rec-brigandine",
            "quantity": 1,
            "owned_intermediate": {"Steel Ingot": 3},
        },
    )
    assert r_calc_owned.status_code == 200
    raw2 = {r["item_name"]: r["remaining"] for r in r_calc_owned.json()["raw_materials"]}
    assert raw2.get("Iron Ore", 0.0) < raw1["Iron Ore"]

    # Shopping list CRUD
    r_shop = sidequest_client.post(
        "/api/sidequest/games/bellwright/shopping-list",
        json={"recipe_id": "bw-rec-brigandine", "item_name": "Brigandine Armor", "quantity": 2},
    )
    assert r_shop.status_code == 200, r_shop.text
    sid = r_shop.json()["id"]
    assert sidequest_client.patch(f"/api/sidequest/shopping-list/{sid}", json={"completed": True}).json()["completed"] is True
    assert sidequest_client.delete(f"/api/sidequest/shopping-list/{sid}").status_code == 200


def test_sidequest_tech_quests_journal_and_search(sidequest_client):
    # Toggle tech unlock
    r_tech = sidequest_client.patch("/api/sidequest/tech/bw-tech-1", json={"unlocked": True})
    assert r_tech.status_code == 200
    assert r_tech.json()["unlocked"] is True

    # Complete all steps on bw-q-main1 and check status transitions to completed
    ws = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    q1 = next(q for q in ws["quests"] if q["id"] == "bw-q-main1")
    all_done = [{"text": s["text"], "done": True} for s in q1["steps"]]
    r_q = sidequest_client.patch("/api/sidequest/quests/bw-q-main1", json={"steps": all_done})
    assert r_q.status_code == 200
    assert r_q.json()["status"] == "completed"

    # Journal CRUD
    r_j = sidequest_client.post(
        "/api/sidequest/games/bellwright/journal",
        json={"title": "Age 2 Transition", "body": "Built Smelter and mined 12 Tin Ore."},
    )
    assert r_j.status_code == 200
    jid = r_j.json()["id"]
    assert sidequest_client.delete(f"/api/sidequest/journal/{jid}").status_code == 200

    # Ctrl+K Search
    r_s = sidequest_client.get("/api/sidequest/games/bellwright/search?q=Copper")
    assert r_s.status_code == 200
    hits = r_s.json()["hits"]
    assert len(hits) >= 3
    assert any(h["kind"] == "pin" for h in hits)


def test_sidequest_ai_builder_copilot_and_agent_tools(sidequest_client, monkeypatch):
    monkeypatch.setattr(sq_ai, "require_gemini_key", lambda conn, app_id=None: "fake-sq-key")

    def fake_gemini(api_key, prompt, temperature=0.3, timeout=120):
        if "companion dataset" in prompt.lower():
            return {
                "world_name": "The Tenth World",
                "genre": "Viking Survival",
                "base_x": 500,
                "base_y": 500,
                "base_label": "Meadows Spawn",
                "regions": ["Meadows", "Black Forest", "Swamp"],
                "stages": [
                    {"step": 1, "title": "Meadows Camp", "summary": "Hunt Eikthyr.", "focus_categories": ["Boss Altar"]}
                ],
                "pins": [
                    {"title": "Eikthyr Altar", "group_name": "Settlements & POIs", "category": "Boss Altar", "region": "Meadows", "x": 460, "y": 530, "description": "First boss", "difficulty": "Boss"}
                ],
                "recipes": [
                    {"name": "Bronze Axe", "category": "Tools", "station": "Forge", "skill_req": "", "output_qty": 1, "craft_time_sec": 15, "ingredients": [{"item_name": "Bronze", "qty": 8}], "gather_sources": ["Copper"]}
                ],
                "tech_nodes": [
                    {"name": "Workbench", "tier": "Tier 1", "category": "Buildings", "prereq": "", "materials_required": True, "material_summary": "Wood 10", "description": "Starter bench"}
                ],
                "quests": [
                    {"title": "Defeat Eikthyr", "quest_type": "main", "act_or_group": "Meadows", "region": "Meadows", "giver": "Hugin", "prereq": "", "rewards": "Antler Pickaxe", "steps": ["Offer 2 Deer Trophies", "Slay Eikthyr"]}
                ],
            }
        return {
            "answer": "Look just south of Haerndean for your closest early Copper outcrop without venturing north across the river.",
            "hints": ["Build a Crude Pickaxe first", "Check the ridge southwest of town"],
            "related_pins": ["South Haerndean Copper Vein"],
            "related_recipes": ["Copper Ingot"],
        }

    monkeypatch.setattr(sq_ai, "call_gemini_json", fake_gemini)

    # 1. AI Game Companion Pack Builder
    r_gen = sidequest_client.post(
        "/api/sidequest/games/ai-generate",
        json={"game_name": "Valheim", "genre": "Viking Survival"},
    )
    assert r_gen.status_code == 200, r_gen.text
    gen_ws = r_gen.json()
    assert gen_ws["game"]["name"] == "Valheim"
    assert gen_ws["game"]["world_name"] == "The Tenth World"
    assert len(gen_ws["pins"]) == 1
    assert len(gen_ws["recipes"]) == 1

    # 2. Spoiler-Free AI Copilot on Bellwright
    r_ask = sidequest_client.post(
        "/api/sidequest/games/bellwright/ask",
        json={"question": "Where is early Copper Ore?", "spoiler_free": True},
    )
    assert r_ask.status_code == 200, r_ask.text
    assert r_ask.json()["spoiler_free"] is True
    assert "South Haerndean Copper Vein" in r_ask.json()["related_pins"]

    # 3. Standard Agent metadata + tool execution
    r_meta = sidequest_client.get("/api/agents/sidequest/meta")
    assert r_meta.status_code == 200, r_meta.text
    assert len(r_meta.json()["tools"]) == 6

    cards = {}
    with database.get_connection() as core_conn:
        res_near, msg = agent_toolkits._exec_sidequest_tool(
            core_conn,
            "find_nearest_game_resources",
            {"game_id": "bellwright", "categories": ["Copper Ore"]},
            cards,
        )
        assert "Found nearest nodes" in msg
        assert res_near["groups"][0]["category"] == "Copper Ore"
        assert res_near["groups"][0]["nearest"][0]["title"] == "South Haerndean Copper Vein"

        res_bom, msg2 = agent_toolkits._exec_sidequest_tool(
            core_conn,
            "calculate_crafting_tree",
            {"game_id": "bellwright", "recipe_name_or_id": "Bronze Pickaxe", "quantity": 1},
            cards,
        )
        assert "Bronze Pickaxe" in msg2
        assert len(res_bom["raw_materials"]) >= 3


def test_sidequest_embed_mode_url_normalization_pin_colors_and_migration(sidequest_client, tmp_path):
    # 1. Pasting a PinDrop webpage URL into map_image_url auto-routes to map_embed_url + embed_url mode
    r_pd = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={"map_image_url": "https://pindrop.gg/bellwright/map?cat=copper-ore"},
    )
    assert r_pd.status_code == 200, r_pd.text
    pd_data = r_pd.json()
    assert pd_data["map_mode"] == "embed_url"
    assert pd_data["map_image_url"] == ""
    assert pd_data["map_embed_url"] == "https://pindrop.gg/bellwright/map?cat=copper-ore"

    # 2. Pasting a raw MapGenie <iframe> snippet extracts src & auto-appends ?embed=light
    r_mg = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={
            "map_embed_url": '<iframe src="https://mapgenie.io/elden-ring/maps/the-lands-between" height="500"></iframe>'
        },
    )
    assert r_mg.status_code == 200, r_mg.text
    assert r_mg.json()["map_embed_url"] == "https://mapgenie.io/elden-ring/maps/the-lands-between?embed=light"
    assert r_mg.json()["map_mode"] == "embed_url"

    # 3. Reject dangerous javascript: URI
    r_bad = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={"map_embed_url": "javascript:alert(1)"},
    )
    assert r_bad.status_code == 400

    # 4. Pin color persists across create and patch
    r_pin = sidequest_client.post(
        "/api/sidequest/games/bellwright/pins",
        json={
            "title": "Violet Raid Marker",
            "group_name": "Bandit Camps",
            "category": "Bandit Camp",
            "region": "Lowlands",
            "x": 450.0,
            "y": 500.0,
            "color": "violet",
        },
    )
    assert r_pin.status_code == 200
    assert r_pin.json()["color"] == "violet"
    pid = r_pin.json()["id"]
    r_p2 = sidequest_client.patch(f"/api/sidequest/pins/{pid}", json={"color": "cyan"})
    assert r_p2.status_code == 200
    assert r_p2.json()["color"] == "cyan"

    # 5. Migration self-heals a legacy DB row containing a PinDrop URL in map_image_url
    legacy_db = tmp_path / "legacy_sq.db"
    conn = sq_db.get_connection(legacy_db)
    conn.executescript(
        """
        CREATE TABLE sq_games (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, world_name TEXT NOT NULL,
            genre TEXT NOT NULL, accent TEXT NOT NULL, map_mode TEXT NOT NULL,
            map_image_url TEXT NOT NULL, regions_json TEXT NOT NULL, stages_json TEXT NOT NULL,
            base_x REAL NOT NULL, base_y REAL NOT NULL, base_label TEXT NOT NULL,
            active_stage INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE sq_pins (
            id TEXT PRIMARY KEY, game_id TEXT NOT NULL, title TEXT NOT NULL,
            group_name TEXT NOT NULL, category TEXT NOT NULL, region TEXT NOT NULL,
            x REAL NOT NULL, y REAL NOT NULL, description TEXT NOT NULL,
            difficulty TEXT NOT NULL, notes TEXT NOT NULL, found INTEGER NOT NULL,
            is_custom INTEGER NOT NULL, created_at TEXT NOT NULL
        );
        INSERT INTO sq_games VALUES (
            'bellwright', 'Bellwright', 'Karvenia', 'RPG', 'amber', 'custom_image',
            'https://pindrop.gg/bellwright/map?cat=tin-ore', '[]', '[]',
            415, 645, 'Haerndean', 1, '2026-01-01', '2026-01-01'
        );
        """
    )
    conn.commit()
    conn.close()

    sq_db.init_sidequest_db(legacy_db)
    conn2 = sq_db.get_connection(legacy_db)
    try:
        row = conn2.execute("SELECT map_mode, map_image_url, map_embed_url FROM sq_games WHERE id = 'bellwright'").fetchone()
        assert row["map_mode"] == "embed_url"
        assert row["map_image_url"] == ""
        assert row["map_embed_url"] == "https://pindrop.gg/bellwright/map?cat=tin-ore"
    finally:
        conn2.close()


def test_sidequest_fmodel_ue5_importer_calibration_and_progress_safe_merge(sidequest_client):
    # 1. Configure 2-point World Calibration on bellwright:
    #    (-100000, 100000) -> (400, 650) and (100000, -100000) -> (800, 250)
    #    scale_x = 400 / 200000 = 0.002, offset_x = 600
    #    scale_y = -400 / -200000 = 0.002, offset_y = 450
    #    Test midpoint (0, 0) -> (600, 450)
    r_cal = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={
            "coord_calibration": {
                "enabled": True,
                "mode": "two_point",
                "p1_label": "Haerndean",
                "p1_world_x": -100000.0,
                "p1_world_y": 100000.0,
                "p1_map_x": 400.0,
                "p1_map_y": 650.0,
                "p2_label": "Crasmere",
                "p2_world_x": 100000.0,
                "p2_world_y": -100000.0,
                "p2_map_x": 800.0,
                "p2_map_y": 250.0,
            }
        },
    )
    assert r_cal.status_code == 200, r_cal.text
    cal = r_cal.json()["coord_calibration"]
    assert cal["enabled"] is True
    assert cal["scale_x"] == pytest.approx(0.002)
    assert cal["offset_x"] == pytest.approx(600.0)
    assert cal["scale_y"] == pytest.approx(0.002)
    assert cal["offset_y"] == pytest.approx(450.0)

    # 2. FModel UE5 Level/Actor JSON with sibling Outer SceneComponent RelativeLocation & FText
    ue_actors = [
        {
            "Type": "BP_CopperOreVein_C",
            "Name": "BP_CopperOreVein_42",
            "Properties": {
                "DisplayName": {"LocalizedString": "Karvenia Rich Copper Vein"},
                "Category": "Copper Ore",
                "RegionName": "Lowlands",
            },
        },
        {
            "Type": "SceneComponent",
            "Name": "DefaultSceneRoot",
            "Outer": "BP_CopperOreVein_42",
            "Properties": {
                "RelativeLocation": {"X": 0.0, "Y": 0.0, "Z": 450.0},
            },
        },
        {
            "Type": "BP_RockBunch_C",
            "Name": "BP_RockBunch_1",
            "Properties": {
                "DisplayName": {"LocalizedString": "Decorative Boulder"},
                "Category": "Decor",
                "RelativeLocation": {"X": 50000.0, "Y": -50000.0, "Z": 100.0},
            },
        },
    ]
    actor_bytes = json.dumps(ue_actors).encode("utf-8")

    r_prev = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/preview",
        files={"file": ("PersistentLevel.json", actor_bytes, "application/json")},
        data={"target_kind": "auto"},
    )
    assert r_prev.status_code == 200, r_prev.text
    prev = r_prev.json()
    assert prev["detected_format"] == "ue_actors"
    assert prev["detected_kind"] == "pins"
    assert prev["coord_stats"]["looks_like_world_coords"] is True

    # Commit with filter_contains="Copper" -> skips boulder, maps (0,0) -> (600, 450)
    r_commit = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("PersistentLevel.json", actor_bytes, "application/json")},
        data={
            "options_json": json.dumps(
                {
                    "target_kind": "pins",
                    "mapping": prev["suggested_mapping"],
                    "coord_mode": "saved",
                    "filter_contains": "Copper",
                }
            )
        },
    )
    assert r_commit.status_code == 200, r_commit.text
    cm = r_commit.json()
    assert cm["inserted"] == 1
    assert cm["skipped"] == 1

    ws1 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    imp_pin = next(p for p in ws1["pins"] if p["title"] == "Karvenia Rich Copper Vein")
    assert imp_pin["x"] == pytest.approx(600.0)
    assert imp_pin["y"] == pytest.approx(450.0)

    # Mark imported pin as found with personal note & color, then add a custom pin
    sidequest_client.patch(
        f"/api/sidequest/pins/{imp_pin['id']}",
        json={"found": True, "notes": "Build outpost near ridge", "color": "cyan"},
    )
    sidequest_client.post(
        "/api/sidequest/games/bellwright/pins",
        json={"title": "My Camp Marker", "group_name": "Settlements & POIs", "category": "Camp", "x": 410, "y": 640},
    )

    # Re-import updated position (-50000, 50000) -> (500, 550); verify progress preserved!
    ue_actors[0]["Properties"]["Description"] = "Updated richness tier"
    ue_actors[1]["Properties"]["RelativeLocation"] = {"X": -50000.0, "Y": 50000.0, "Z": 450.0}
    r_reimp = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("PersistentLevel.json", json.dumps(ue_actors).encode("utf-8"), "application/json")},
        data={"options_json": json.dumps({"target_kind": "pins", "mapping": prev["suggested_mapping"], "coord_mode": "saved", "filter_contains": "Copper"})},
    )
    assert r_reimp.status_code == 200
    assert r_reimp.json()["updated"] == 1

    ws2 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    imp_pin2 = next(p for p in ws2["pins"] if p["id"] == imp_pin["id"])
    assert imp_pin2["x"] == pytest.approx(500.0)
    assert imp_pin2["y"] == pytest.approx(550.0)
    assert imp_pin2["found"] is True
    assert imp_pin2["notes"] == "Build outpost near ridge"
    assert imp_pin2["color"] == "cyan"
    assert imp_pin2["description"] == "Updated richness tier"
    assert any(p["title"] == "My Camp Marker" for p in ws2["pins"])

    # 3. FModel UE5 UDataTable JSON for Crafting Recipes -> feeds Craft Calculator
    dt_recipes = [
        {
            "Type": "DataTable",
            "Name": "DT_CraftingRecipes",
            "Rows": {
                "Recipe_FineShield": {
                    "DisplayName": {"LocalizedString": "Reinforced Oak Shield"},
                    "Category": "Shields",
                    "Station": {"RowName": "Workbench"},
                    "CraftTime": 25,
                    "Ingredients": [
                        {"ItemId": {"RowName": "Copper Ingot"}, "Count": 2},
                        {"ItemId": {"RowName": "Wood"}, "Count": 4},
                    ],
                }
            },
        }
    ]
    dt_bytes = json.dumps(dt_recipes).encode("utf-8")
    r_rprev = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/preview",
        files={"file": ("DT_CraftingRecipes.json", dt_bytes, "application/json")},
        data={"target_kind": "auto"},
    )
    assert r_rprev.status_code == 200, r_rprev.text
    assert r_rprev.json()["detected_format"] == "ue_datatable"
    assert r_rprev.json()["detected_kind"] == "recipes"

    r_rcom = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("DT_CraftingRecipes.json", dt_bytes, "application/json")},
        data={"options_json": json.dumps({"target_kind": "recipes", "mapping": r_rprev.json()["suggested_mapping"]})},
    )
    assert r_rcom.status_code == 200
    assert r_rcom.json()["inserted"] == 1

    ws3 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    shield_rec = next(r for r in ws3["recipes"] if r["name"] == "Reinforced Oak Shield")
    r_calc = sidequest_client.post(
        "/api/sidequest/games/bellwright/craft-calc",
        json={"recipe_id": shield_rec["id"], "quantity": 1},
    )
    assert r_calc.status_code == 200
    raw_names = {m["item_name"] for m in r_calc.json()["raw_materials"]}
    assert "Copper Ore" in raw_names

    # 4. CSV Tech/Quest import & progress-safe merge
    tech_csv = "name,tier,category,prereq,material_summary,description\nAdvanced Apiary,Age 2,Farming,Carpentry,Wood 10 | Nails 4,Produces honey.\n".encode("utf-8")
    r_t1 = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("tech.csv", tech_csv, "text/csv")},
        data={"options_json": json.dumps({"target_kind": "tech_nodes"})},
    )
    assert r_t1.status_code == 200
    assert r_t1.json()["inserted"] == 1
    ws_t1 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    apiary = next(t for t in ws_t1["tech_nodes"] if t["name"] == "Advanced Apiary")
    sidequest_client.patch(f"/api/sidequest/tech/{apiary['id']}", json={"unlocked": True})

    tech_csv_v2 = "name,tier,category,prereq,material_summary,description\nAdvanced Apiary,Age 2,Farming,Carpentry,Wood 12 | Nails 6,Produces honey and wax.\n".encode("utf-8")
    r_t2 = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("tech.csv", tech_csv_v2, "text/csv")},
        data={"options_json": json.dumps({"target_kind": "tech_nodes"})},
    )
    assert r_t2.json()["updated"] == 1
    ws_t2 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    apiary2 = next(t for t in ws_t2["tech_nodes"] if t["id"] == apiary["id"])
    assert apiary2["unlocked"] is True
    assert "wax" in apiary2["description"]

    # 5. Full Sidequest Pack JSON import
    pack_json = json.dumps(
        {
            "pins": [{"title": "Pack Shrine", "category": "Shrine", "group_name": "Settlements & POIs", "x": 300, "y": 300}],
            "quests": [{"title": "Honey Harvest", "quest_type": "side", "steps": ["Build Apiary", "Collect Honey"]}],
        }
    ).encode("utf-8")
    r_pack = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("pack.json", pack_json, "application/json")},
        data={"options_json": json.dumps({"target_kind": "pack", "coord_mode": "direct"})},
    )
    assert r_pack.status_code == 200
    pack_res = r_pack.json()
    assert pack_res["target_kind"] == "pack"
    assert pack_res["section_counts"]["pins"]["inserted"] == 1
    assert pack_res["section_counts"]["quests"]["inserted"] == 1


def test_sidequest_shopping_bom_and_region_sync(sidequest_client):
    # Add 2 recipes + 1 raw material to Shopping List and fetch combined BOM
    r1 = sidequest_client.post(
        "/api/sidequest/games/bellwright/shopping-list",
        json={"recipe_id": "bw-rec-brigandine", "item_name": "Brigandine Armor", "quantity": 1},
    )
    assert r1.status_code == 200
    r2 = sidequest_client.post(
        "/api/sidequest/games/bellwright/shopping-list",
        json={"recipe_id": "bw-rec-bronze-pick", "item_name": "Bronze Pickaxe", "quantity": 1},
    )
    assert r2.status_code == 200
    r3 = sidequest_client.post(
        "/api/sidequest/games/bellwright/shopping-list",
        json={"recipe_id": "", "item_name": "Copper Ore", "quantity": 5},
    )
    assert r3.status_code == 200

    bom = sidequest_client.get("/api/sidequest/games/bellwright/shopping-bom")
    assert bom.status_code == 200, bom.text
    b = bom.json()
    assert b["open_items_count"] == 3
    assert b["total_time_sec"] > 0
    assert len(b["stations_needed"]) >= 2
    by_name = {rm["item_name"]: rm for rm in b["raw_materials"]}
    assert by_name["Copper Ore"]["total_needed"] > 5
    assert "Copper Ore" in by_name["Copper Ore"]["gather_sources"]
    assert by_name["Copper Ore"]["nearest_pin"] is not None
    assert by_name["Copper Ore"]["nearest_pin"]["direction"] in ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "HERE")
    assert "Copper Ore" in b["map_categories"]

    # Importing pins with distinct regions automatically syncs game.regions
    pack_bytes = json.dumps(
        {
            "pins": [
                {"title": "Alpine Ridge Vein", "category": "Iron Ore", "group_name": "Ore & Mining", "region": "Near Farnworth", "x": 650, "y": 500},
                {"title": "River Bend Reeds", "category": "River Reeds", "group_name": "Farming & Herbs", "region": "Crimson Valley", "x": 450, "y": 420},
            ]
        }
    ).encode("utf-8")
    r_imp = sidequest_client.post(
        "/api/sidequest/games/bellwright/import/commit",
        files={"file": ("regs.json", pack_bytes, "application/json")},
        data={"options_json": json.dumps({"target_kind": "pack", "coord_mode": "direct"})},
    )
    assert r_imp.status_code == 200
    ws = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    assert "Near Farnworth" in ws["game"]["regions"]
    assert "Crimson Valley" in ws["game"]["regions"]


def test_sidequest_multi_base_and_sub_maps(sidequest_client):
    # 1. Default primary base is synthesized automatically on read
    ws0 = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    assert len(ws0["game"]["bases"]) == 1
    assert ws0["game"]["bases"][0]["is_primary"] is True
    assert ws0["game"]["bases"][0]["label"] == ws0["game"]["base_label"]

    # 2. Add a satellite base and promote it to primary -> syncs base_x/base_y/base_label
    r_b = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={
            "bases": [
                {"id": "primary", "label": "Haerndean", "x": 415.0, "y": 645.0, "map_layer": "main", "is_primary": False, "color": "amber"},
                {"id": "outpost-iron", "label": "Iron Outpost", "x": 710.0, "y": 290.0, "map_layer": "main", "is_primary": True, "color": "cyan"},
            ],
            "sub_maps": [
                {"id": "main", "name": "Karvenia", "image_url": "", "base_x": 415.0, "base_y": 645.0},
                {"id": "vault", "name": "Undervault", "image_url": "/api/sidequest/maps/vault.png", "base_x": 500.0, "base_y": 500.0},
            ],
        },
    )
    assert r_b.status_code == 200, r_b.text
    g = r_b.json()
    assert len(g["bases"]) == 2
    assert g["base_label"] == "Iron Outpost"
    assert g["base_x"] == pytest.approx(710.0)
    assert len(g["sub_maps"]) == 2

    # 3. Creating a pin with map_layer isolates Resource Finder queries per layer
    r_p = sidequest_client.post(
        "/api/sidequest/games/bellwright/pins",
        json={
            "title": "Vault Crystal",
            "group_name": "Ore & Mining",
            "category": "Crystal Node",
            "x": 510.0,
            "y": 490.0,
            "map_layer": "vault",
        },
    )
    assert r_p.status_code == 200
    assert r_p.json()["map_layer"] == "vault"

    rf_main = sidequest_client.post(
        "/api/sidequest/games/bellwright/resource-finder",
        json={"base_x": 500.0, "base_y": 500.0, "categories": ["Crystal Node"], "radius": 200.0, "map_layer": "main"},
    ).json()
    assert rf_main["groups"][0]["total_count"] == 0

    rf_vault = sidequest_client.post(
        "/api/sidequest/games/bellwright/resource-finder",
        json={"base_x": 500.0, "base_y": 500.0, "categories": ["Crystal Node"], "radius": 200.0, "map_layer": "vault"},
    ).json()
    assert rf_vault["groups"][0]["total_count"] == 1


def _ue_fstr(text: str) -> bytes:
    if not text:
        return b"\x00\x00\x00\x00"
    raw = text.encode("utf-8") + b"\x00"
    return len(raw).to_bytes(4, "little", signed=True) + raw


def _gvas_str_prop(name: str, val: str) -> bytes:
    body = _ue_fstr(val)
    return _ue_fstr(name) + _ue_fstr("StrProperty") + len(body).to_bytes(8, "little") + b"\x00" + body


def _gvas_name_array(name: str, items: list[str]) -> bytes:
    payload = len(items).to_bytes(4, "little") + b"".join(_ue_fstr(i) for i in items)
    return (
        _ue_fstr(name)
        + _ue_fstr("ArrayProperty")
        + len(payload).to_bytes(8, "little")
        + _ue_fstr("NameProperty")
        + b"\x00"
        + payload
    )


def _gvas_name_bool_map(name: str, entries: dict[str, bool]) -> bytes:
    inner = (0).to_bytes(4, "little") + len(entries).to_bytes(4, "little")
    for k, v in entries.items():
        inner += _ue_fstr(k) + (b"\x01" if v else b"\x00")
    return (
        _ue_fstr(name)
        + _ue_fstr("MapProperty")
        + len(inner).to_bytes(8, "little")
        + _ue_fstr("NameProperty")
        + _ue_fstr("BoolProperty")
        + b"\x00"
        + inner
    )


def _gvas_name_int_map(name: str, entries: dict[str, int]) -> bytes:
    inner = (0).to_bytes(4, "little") + len(entries).to_bytes(4, "little")
    for k, v in entries.items():
        inner += _ue_fstr(k) + int(v).to_bytes(4, "little", signed=True)
    return (
        _ue_fstr(name)
        + _ue_fstr("MapProperty")
        + len(inner).to_bytes(8, "little")
        + _ue_fstr("NameProperty")
        + _ue_fstr("IntProperty")
        + b"\x00"
        + inner
    )


def _gvas_byte_array(name: str, raw_bytes: bytes) -> bytes:
    payload = len(raw_bytes).to_bytes(4, "little") + raw_bytes
    return (
        _ue_fstr(name)
        + _ue_fstr("ArrayProperty")
        + len(payload).to_bytes(8, "little")
        + _ue_fstr("ByteProperty")
        + b"\x00"
        + payload
    )


def _wrap_plz1(gvas: bytes) -> bytes:
    import struct, zlib

    comp = zlib.compress(gvas)
    return struct.pack("<II", len(gvas), len(comp)) + b"PlZ1" + comp


def test_sidequest_icons_compendium_and_inventory(sidequest_client, tmp_path, monkeypatch):
    icons_dir = tmp_path / "sidequest_icons"
    (icons_dir / "palworld").mkdir(parents=True, exist_ok=True)
    fake_webp = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 16
    (icons_dir / "palworld" / "item_Stone.webp").write_bytes(fake_webp)
    monkeypatch.setattr(sq_router, "SIDEQUEST_ICONS_DIR", icons_dir)

    r_ok = sidequest_client.get("/api/sidequest/icons/palworld/item_Stone.webp")
    assert r_ok.status_code == 200
    assert r_ok.headers["content-type"].startswith("image/webp")
    assert r_ok.content == fake_webp

    # Path traversal / disallowed extensions rejected
    assert sidequest_client.get("/api/sidequest/icons/palworld/..secret.webp").status_code in (400, 404)
    assert sidequest_client.get("/api/sidequest/icons/palworld/bad.exe").status_code == 400
    assert sidequest_client.get("/api/sidequest/icons/BadGame/item_Stone.webp").status_code == 400

    # Compendium & inventory persistence in sq_game_data
    conn = sq_db.get_sidequest_connection()
    try:
        sq_db.set_game_data(
            conn,
            "bellwright",
            "compendium",
            {"pals": [{"id": "SheepBall", "name": "Lamball"}], "habitats": {}},
        )
    finally:
        conn.close()

    r_comp = sidequest_client.get("/api/sidequest/games/bellwright/compendium")
    assert r_comp.status_code == 200
    assert r_comp.json()["pals"][0]["id"] == "SheepBall"

    r_set_inv = sidequest_client.post(
        "/api/sidequest/games/bellwright/inventory",
        json={"by_name": {"Copper Ore": 25, "Wood": 80}},
    )
    assert r_set_inv.status_code == 200
    assert r_set_inv.json()["count"] == 2

    r_get_inv = sidequest_client.get("/api/sidequest/games/bellwright/inventory")
    assert r_get_inv.status_code == 200
    assert r_get_inv.json()["by_name"]["Copper Ore"] == 25

    ws = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    assert ws["game"]["has_compendium"] is True
    assert ws["game"]["saved_inventory_count"] == 2


def test_sidequest_palworld_plz1_save_sync_roundtrip(sidequest_client, tmp_path):
    import struct
    from app.apps.sidequest import save_sync

    # Seed a palworld workspace row + target pins/tech/compendium
    r_g = sidequest_client.post(
        "/api/sidequest/games",
        json={"name": "Palworld", "world_name": "Palpagos Islands", "genre": "Creature Survival"},
    )
    assert r_g.status_code == 200
    gid = r_g.json()["game"]["id"]
    assert gid == "palworld"

    conn = sq_db.get_sidequest_connection()
    try:
        conn.execute(
            """
            INSERT INTO sq_tech_nodes (id, game_id, name, tier, category, prereq, materials_required, material_summary, description, unlocked, source_key)
            VALUES ('pw-t1', 'palworld', 'Palbox', 'Lv 1-10', 'Base', '', 1, '', '', 0, 'pw-tech:PalBox')
            """
        )
        conn.execute(
            """
            INSERT INTO sq_pins (id, game_id, title, group_name, category, region, x, y, description, difficulty, notes, found, is_custom, color, source_key, map_layer, created_at)
            VALUES
              ('pw-p1', 'palworld', 'Plateau Travel', 'Fast Travel & Landmarks', 'Fast Travel', '', 680, 510, '', '', '', 0, 0, '', 'pw-ft:FT_Plateau', 'main', '2026-01-01'),
              ('pw-p2', 'palworld', 'Rayne Syndicate Tower', 'Bosses & Towers', 'Faction Tower', '', 650, 480, '', '', '', 0, 0, '', 'pw-tower:GrassBoss', 'main', '2026-01-01'),
              ('pw-p3', 'palworld', 'Mammorest Alpha', 'Bosses & Towers', 'Alpha Boss', '', 620, 470, '', '', '', 0, 0, '', 'pw-boss:81_1_grass_FBOSS_1', 'main', '2026-01-01')
            """
        )
        sq_db.set_game_data(
            conn,
            "palworld",
            "compendium",
            {"ft_guid_map": {"AABBCCDDEEFF00112233445566778899": "pw-ft:FT_Plateau"}},
            commit=False,
        )
        sq_db.set_game_data(conn, "palworld", "item_id_map", {"CopperOre": "Ore"}, commit=False)
        conn.commit()
    finally:
        conn.close()

    # Build synthetic PlZ1 Palworld world save
    save_root = tmp_path / "SaveGames"
    world_dir = save_root / "7656119799" / "WorldA"
    (world_dir / "Players").mkdir(parents=True, exist_ok=True)

    meta_gvas = b"GVAS" + _gvas_str_prop("WorldName", "Synthetic Test Island") + _gvas_str_prop("HostPlayerName", "Tester")
    (world_dir / "LevelMeta.sav").write_bytes(_wrap_plz1(meta_gvas))

    # BaseCampSaveData with valid UE coords (-347243.8, 263166.5) at offset 48
    base_raw = bytearray(118)
    struct.pack_into("<ddd", base_raw, 48, -347243.8, 263166.5, 100.0)
    base_map_inner = (0).to_bytes(4, "little") + (1).to_bytes(4, "little") + _gvas_byte_array("RawData", bytes(base_raw))
    base_map = (
        _ue_fstr("BaseCampSaveData")
        + _ue_fstr("MapProperty")
        + len(base_map_inner).to_bytes(8, "little")
        + _ue_fstr("Guid")
        + _ue_fstr("StructProperty")
        + b"\x00"
        + base_map_inner
    )
    # ItemContainerSaveData slot containing CopperOre x42
    sid_bytes = b"CopperOre\x00"
    slot_raw = struct.pack("<iii", 0, 42, len(sid_bytes)) + sid_bytes + b"\x00" * 4
    item_block = _ue_fstr("ItemContainerSaveData") + _ue_fstr("MapProperty") + (64).to_bytes(8, "little") + _gvas_byte_array("RawData", slot_raw)

    level_gvas = b"GVAS" + base_map + item_block
    (world_dir / "Level.sav").write_bytes(_wrap_plz1(level_gvas))

    player_gvas = (
        b"GVAS"
        + _gvas_name_array("UnlockedRecipeTechnologyNames", ["PALBOX"])
        + _gvas_name_bool_map("FastTravelPointUnlockFlag", {"aabbccddeeff00112233445566778899": True})
        + _gvas_name_bool_map("TowerBossDefeatFlag", {"BOSS_BATTLE_NAME_GrassBoss": True})
        + _gvas_name_bool_map("NormalBossDefeatFlag", {"81_1_grass_FBOSS_1": True})
        + _gvas_name_int_map("PalCaptureCount", {"SheepBall": 14})
    )
    (world_dir / "Players" / "00000000000000000000000000000001.sav").write_bytes(_wrap_plz1(player_gvas))

    worlds = save_sync.discover_palworld_saves(save_root=save_root)
    assert len(worlds) == 1
    assert worlds[0]["world_name"] == "Synthetic Test Island"
    assert worlds[0]["compression"] == "PlZ1"

    conn2 = sq_db.get_sidequest_connection()
    try:
        summary = save_sync.sync_palworld_save_to_db(conn2, "palworld", str(world_dir), save_root=save_root)
        assert summary["tech_unlocked"] == 1
        assert summary["fast_travels_completed"] == 1
        assert summary["bosses_completed"] == 2
        assert summary["bases_synced"] == 1
        assert summary["pals_captured"] == 1
        assert summary["inventory_total_units"] == 42

        assert conn2.execute("SELECT unlocked FROM sq_tech_nodes WHERE id='pw-t1'").fetchone()["unlocked"] == 1
        found_vals = [r["found"] for r in conn2.execute("SELECT found FROM sq_pins WHERE game_id='palworld'").fetchall()]
        assert found_vals == [1, 1, 1]
        assert sq_db.get_game_data(conn2, "palworld", "pal_captures")["SheepBall"] == 14
        assert sq_db.get_game_data(conn2, "palworld", "saved_inventory")["by_name"]["Ore"] == 42
    finally:
        conn2.close()


def _gvas_name_prop(name: str, val: str) -> bytes:
    body = _ue_fstr(val)
    return _ue_fstr(name) + _ue_fstr("NameProperty") + len(body).to_bytes(8, "little") + b"\x00" + body


def _gvas_byte_prop(name: str, val: int) -> bytes:
    return (
        _ue_fstr(name)
        + _ue_fstr("ByteProperty")
        + (1).to_bytes(8, "little")
        + _ue_fstr("None")
        + b"\x00"
        + bytes([val & 0xFF])
    )


def test_sidequest_live_position_owned_pals_and_lab_research(sidequest_client, tmp_path, monkeypatch):
    import struct
    from app.apps.sidequest import save_sync

    r_g = sidequest_client.post(
        "/api/sidequest/games",
        json={"name": "Palworld", "world_name": "Palpagos Islands", "genre": "Creature Survival"},
    )
    assert r_g.status_code == 200

    # Test /lab-research toggle endpoint + compendium persistence
    r_lab = sidequest_client.post(
        "/api/sidequest/games/palworld/lab-research",
        json={"research_id": "Handcraft1", "completed": True},
    )
    assert r_lab.status_code == 200
    assert r_lab.json()["lab_research_done"] == ["Handcraft1"]
    assert "Handcraft1" in sidequest_client.get("/api/sidequest/games/palworld/compendium").json()["lab_research_done"]

    # Build synthetic save world with LastTransform + Owned Pal entry
    save_root = tmp_path / "SaveGamesLive"
    world_dir = save_root / "7656119" / "WorldLive"
    (world_dir / "Players").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(save_sync, "get_palworld_save_root", lambda: save_root)
    monkeypatch.setitem(save_sync.SAVE_SYNC_PROVIDERS["palworld"], "get_root", lambda: save_root)
    monkeypatch.setitem(
        save_sync.SAVE_SYNC_PROVIDERS["palworld"],
        "discover",
        lambda: save_sync.discover_palworld_saves(save_root=save_root),
    )
    monkeypatch.setitem(
        save_sync.SAVE_SYNC_PROVIDERS["palworld"],
        "validate_dir",
        lambda wp: save_sync.validate_palworld_world_dir(wp, save_root=save_root),
    )

    meta_gvas = b"GVAS" + _gvas_str_prop("WorldName", "Live Tracker World")
    (world_dir / "LevelMeta.sav").write_bytes(_wrap_plz1(meta_gvas))

    # LastTransform -> Translation -> Vector + 17 bytes -> <ddd> (-347522.2, 264343.2, 4157.3)
    vec_bytes = struct.pack("<ddd", -347522.2, 264343.2, 4157.3)
    player_gvas = b"GVAS" + b"LastTransform\x00" + b"Translation\x00" + b"Vector\x00" + (b"\x00" * 17) + vec_bytes
    (world_dir / "Players" / "00000000000000000000000000000001.sav").write_bytes(_wrap_plz1(player_gvas))

    # Owned Pal in Level.sav
    pal_block = (
        _gvas_name_prop("CharacterID", "Anubis")
        + _gvas_byte_prop("Level", 55)
        + _gvas_byte_prop("Rank", 4)
        + _gvas_byte_prop("Talent_HP", 92)
        + _gvas_byte_prop("Talent_Shot", 88)
        + _gvas_byte_prop("Talent_Defense", 95)
        + _gvas_name_array("PassiveSkillList", ["Legend", "Noukin"])
        + b"OwnerPlayerUId\x00"
    )
    (world_dir / "Level.sav").write_bytes(_wrap_plz1(b"GVAS" + pal_block))

    pos = save_sync.parse_palworld_player_position(world_dir)
    assert pos is not None
    assert pos["map_layer"] == "main"
    assert pos["x"] == pytest.approx(682.46, abs=0.2)
    assert pos["y"] == pytest.approx(481.03, abs=0.2)

    owned = save_sync._parse_owned_pals(b"GVAS" + pal_block)
    assert len(owned) == 1
    assert owned[0]["pal_id"] == "Anubis"
    assert owned[0]["level"] == 55
    assert owned[0]["rank"] == 4
    assert owned[0]["passives"] == ["Legend", "Noukin"]

    r_live = sidequest_client.get("/api/sidequest/games/palworld/saves/live-position")
    assert r_live.status_code == 200, r_live.text
    lj = r_live.json()
    assert lj["supported"] is True
    assert lj["active"] is True
    assert lj["world_name"] == "Live Tracker World"
    assert lj["x"] == pytest.approx(682.46, abs=0.2)


def _pb_varint(val: int) -> bytes:
    out = bytearray()
    while True:
        byte = val & 0x7F
        val >>= 7
        if val:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _pb_bytes(field_num: int, payload: bytes) -> bytes:
    return _pb_varint((field_num << 3) | 2) + _pb_varint(len(payload)) + payload


def _pb_f32(field_num: int, val: float) -> bytes:
    import struct

    return _pb_varint((field_num << 3) | 5) + struct.pack("<f", val)


def test_sidequest_platform_live_position_and_bellwright_parser(sidequest_client):
    from app.apps.sidequest import live_position

    # Default Bellwright game should expose live_position_provider='bellwright' without save_sync_provider
    r_games = sidequest_client.get("/api/sidequest/games")
    assert r_games.status_code == 200
    bw_game = next(g for g in r_games.json() if g["id"] == "bellwright")
    assert bw_game["live_position_provider"] == "bellwright"
    assert bw_game["save_sync_provider"] == ""

    # Create a generic custom game with no save reader and test telemetry push + calibration
    r_custom = sidequest_client.post(
        "/api/sidequest/games",
        json={"name": "Valheim", "world_name": "Ashlands", "genre": "Survival"},
    )
    assert r_custom.status_code == 200
    game_obj = r_custom.json()["game"]
    gid = game_obj["id"]
    assert game_obj["live_position_provider"] == ""

    try:
        # Initially supported via telemetry push, not yet active
        r_init = sidequest_client.get(f"/api/sidequest/games/{gid}/live-position")
        assert r_init.status_code == 200
        assert r_init.json()["supported"] is True
        assert r_init.json()["active"] is False
        assert r_init.json()["mode"] == "telemetry_push"

        # Push direct normalized (x, y) + heading
        r_push = sidequest_client.post(
            f"/api/sidequest/games/{gid}/live-position",
            json={"x": 420.5, "y": 310.25, "heading": 135.0, "world_name": "Viking Seed"},
        )
        assert r_push.status_code == 200, r_push.text
        pj = r_push.json()
        assert pj["active"] is True
        assert pj["x"] == pytest.approx(420.5, abs=0.01)
        assert pj["y"] == pytest.approx(310.25, abs=0.01)
        assert pj["heading"] == pytest.approx(135.0, abs=0.1)

        # Verify both canonical GET and legacy /saves/live-position GET return the pushed fix
        for endpoint in (
            f"/api/sidequest/games/{gid}/live-position",
            f"/api/sidequest/games/{gid}/saves/live-position",
        ):
            rg = sidequest_client.get(endpoint)
            assert rg.status_code == 200
            gj = rg.json()
            assert gj["active"] is True
            assert gj["mode"] == "telemetry_push"
            assert gj["x"] == pytest.approx(420.5, abs=0.01)
            assert gj["heading"] == pytest.approx(135.0, abs=0.1)

        # Enable 2-point calibration on the custom game and push world coordinates
        r_cal = sidequest_client.patch(
            f"/api/sidequest/games/{gid}",
            json={
                "coord_calibration": {
                    "enabled": True,
                    "mode": "two_point",
                    "p1_world_x": 0.0,
                    "p1_world_y": 0.0,
                    "p1_map_x": 0.0,
                    "p1_map_y": 0.0,
                    "p2_world_x": 10000.0,
                    "p2_world_y": 10000.0,
                    "p2_map_x": 1000.0,
                    "p2_map_y": 1000.0,
                }
            },
        )
        assert r_cal.status_code == 200

        r_wpush = sidequest_client.post(
            f"/api/sidequest/games/{gid}/live-position",
            json={"world_x": 2500.0, "world_y": 7500.0},
        )
        assert r_wpush.status_code == 200, r_wpush.text
        assert r_wpush.json()["x"] == pytest.approx(250.0, abs=0.1)
        assert r_wpush.json()["y"] == pytest.approx(750.0, abs=0.1)

        # Clear pushed fix
        r_del = sidequest_client.delete(f"/api/sidequest/games/{gid}/live-position")
        assert r_del.status_code == 200
        assert r_del.json()["cleared"] is True
        assert sidequest_client.get(f"/api/sidequest/games/{gid}/live-position").json()["active"] is False
    finally:
        live_position.clear_pushed_position(gid)

    # Unit-test Bellwright Field 7 protobuf decoder against verified Karvenia coordinates
    rot_msg = _pb_f32(1, 0.0) + _pb_f32(2, 0.0) + _pb_f32(3, 0.70710677) + _pb_f32(4, 0.70710677)
    trans_msg = _pb_f32(1, 87085.6) + _pb_f32(2, -108740.7) + _pb_f32(3, -38363.1)
    transform_msg = _pb_bytes(1, rot_msg) + _pb_bytes(2, trans_msg)
    chunk0_pb = (
        _pb_bytes(1, b"Ned")
        + _pb_bytes(2, b"Karvenia_08")
        + _pb_bytes(7, transform_msg)
    )
    parsed_bw = live_position.parse_bellwright_chunk0_protobuf(chunk0_pb)
    assert parsed_bw is not None
    assert parsed_bw["save_name"] == "Ned"
    assert parsed_bw["map_name"] == "Karvenia_08"
    assert parsed_bw["map_layer"] == "main"
    assert parsed_bw["x"] == pytest.approx(668.45, abs=0.05)
    assert parsed_bw["y"] == pytest.approx(288.44, abs=0.05)
    assert parsed_bw["heading"] == pytest.approx(180.0, abs=0.2)


def test_sidequest_capabilities_generic_compendium_export_and_steam_scan(
    sidequest_client, tmp_path, monkeypatch
):
    from app.apps.sidequest import router as sq_router

    # 1. Game summary includes capabilities dict & Bellwright synthesizes generic compendium entries
    ws = sidequest_client.get("/api/sidequest?game_id=bellwright").json()
    caps = ws["game"]["capabilities"]
    assert caps["map"] is True
    assert caps["compendium"] is True
    assert caps["creatures"] is False
    assert caps["breeding"] is False

    # Update custom capability override
    r_patch = sidequest_client.patch(
        "/api/sidequest/games/bellwright",
        json={"capabilities": {"tech_tree": True, "breeding": False}},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["capabilities"]["tech_tree"] is True

    # Generic compendium entries populated from Bellwright's recipes/tech/POIs
    r_comp = sidequest_client.get("/api/sidequest/games/bellwright/compendium")
    assert r_comp.status_code == 200, r_comp.text
    comp_data = r_comp.json()
    assert len(comp_data["entries"]) > 0
    categories = {e["category"] for e in comp_data["entries"]}
    assert "Gear & Crafting" in categories or "Tech & Unlocks" in categories

    # 2. Portable JSON pack export
    r_exp = sidequest_client.get("/api/sidequest/games/bellwright/export")
    assert r_exp.status_code == 200, r_exp.text
    pack = r_exp.json()
    assert pack["schema_version"] == 1
    assert pack["game"]["id"] == "bellwright"
    assert len(pack["pins"]) > 0
    assert pack["compendium_summary"]["entry_count"] == len(comp_data["entries"])

    # 3. Steam library detector (UE5 & Unity mocked directory tree)
    ue_dir = tmp_path / "Bellwright" / "Bellwright" / "Content" / "Paks"
    ue_dir.mkdir(parents=True, exist_ok=True)
    (ue_dir / "Bellwright-Windows.pak").write_bytes(b"pak")

    unity_dir = tmp_path / "Hollow Knight Silksong"
    unity_dir.mkdir(parents=True, exist_ok=True)
    (unity_dir / "UnityPlayer.dll").write_bytes(b"dll")

    (tmp_path / "Steamworks Shared").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(sq_router, "_DEFAULT_STEAM_COMMON_DIRS", [str(tmp_path)])
    monkeypatch.setattr(sq_router, "_STEAM_VDF_PATH", tmp_path / "nonexistent_libraryfolders.vdf")
    r_steam = sidequest_client.get("/api/sidequest/steam-games")
    assert r_steam.status_code == 200, r_steam.text
    scan = r_steam.json()
    assert str(tmp_path) in scan["libraries_checked"]
    by_name = {g["folder_name"]: g for g in scan["games"]}
    assert "Steamworks Shared" not in by_name
    assert by_name["Bellwright"]["engine"] == "Unreal Engine"
    assert by_name["Bellwright"]["ue_pak_count"] == 1
    assert by_name["Bellwright"]["already_added"] is True
    assert by_name["Hollow Knight Silksong"]["engine"] == "Unity"
    assert by_name["Hollow Knight Silksong"]["already_added"] is False
    names = [g["name"] for g in scan["games"]]
    assert names == sorted(names, key=str.lower)


def test_sidequest_steam_probe_ue_encrypted_and_unencrypted(sidequest_client, tmp_path, monkeypatch):
    import struct
    from app.apps.sidequest import router as sq_router

    exports_dir = tmp_path / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sq_router, "_EXPORTS_DIR", exports_dir)

    # 1. Unencrypted UE5 mock install with Shipping exe
    open_dir = tmp_path / "OpenGame"
    paks_open = open_dir / "OpenGame" / "Content" / "Paks"
    bin_open = open_dir / "OpenGame" / "Binaries" / "Win64"
    paks_open.mkdir(parents=True, exist_ok=True)
    bin_open.mkdir(parents=True, exist_ok=True)
    (bin_open / "OpenGame-Win64-Shipping.exe").write_bytes(b"MZ" + b"\x00" * 64)
    # Valid v11 PAK footer with bEncryptedIndex=0 right before 0x5a6f12e1
    pak_open_bytes = b"\x00" * 64 + b"\x00" + struct.pack("<II", 0x5A6F12E1, 11) + b"\x00" * 40
    (paks_open / "OpenGame-Windows.pak").write_bytes(pak_open_bytes)

    r_open = sidequest_client.post(
        "/api/sidequest/steam-games/probe",
        json={"install_path": str(open_dir), "game_name": "Open Game"},
    )
    assert r_open.status_code == 200, r_open.text
    p1 = r_open.json()
    assert p1["exists"] is True
    assert p1["engine"] == "Unreal Engine"
    assert p1["encrypted"] is False
    assert p1["pak_version"] == 11
    assert p1["readiness"] == "ready_unencrypted"
    assert p1["shipping_exe"].endswith("OpenGame-Win64-Shipping.exe")

    # 2. Encrypted UE5 IoStore mock install + existing .usmap
    enc_dir = tmp_path / "SecretGame"
    paks_enc = enc_dir / "SecretGame" / "Content" / "Paks"
    paks_enc.mkdir(parents=True, exist_ok=True)
    (paks_enc / "SecretGame-Windows.pak").write_bytes(
        b"\x00" * 64 + b"\x01" + struct.pack("<II", 0x5A6F12E1, 11) + b"\x00" * 40
    )
    utoc_hdr = bytearray(144)
    utoc_hdr[:16] = b"-==--==--==--==-"
    utoc_hdr[16] = 8
    utoc_hdr[80] = 0x0B  # bit 0x02 compressed/encrypted flag set
    (paks_enc / "SecretGame-Windows.utoc").write_bytes(bytes(utoc_hdr))
    (exports_dir / "secretgame.usmap").write_bytes(b"USMAP")

    r_enc = sidequest_client.post(
        "/api/sidequest/steam-games/probe",
        json={"install_path": str(enc_dir), "game_name": "Secret Game"},
    )
    assert r_enc.status_code == 200, r_enc.text
    p2 = r_enc.json()
    assert p2["encrypted"] is True
    assert p2["utoc_count"] == 1
    assert p2["utoc_version"] == 8
    assert p2["ue_version_hint"] == "UE 5.4 / 5.5+"
    assert p2["usmap_exists"] is True
    assert p2["readiness"] == "needs_aes_key"

    # 3. Missing path fails gracefully
    r_miss = sidequest_client.post(
        "/api/sidequest/steam-games/probe",
        json={"install_path": str(tmp_path / "DoesNotExist")},
    )
    assert r_miss.status_code == 200
    assert r_miss.json()["exists"] is False
    assert r_miss.json()["readiness"] == "manual"








