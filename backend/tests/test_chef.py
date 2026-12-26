from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import zipfile
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from PIL import Image
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.chef import ai_chef, barcode as chef_barcode, dataset_import, db as chef_db, ingest
from app.apps.chef import router as chef_router
from app.core import database, metis_agent, metis_db


@pytest.fixture
def chef_client(tmp_path, monkeypatch):
    core_db = tmp_path / "chef_core.db"
    c_db = tmp_path / "chef_test.db"
    c_media = tmp_path / "chef_media"

    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", c_db)
    monkeypatch.setattr(chef_db, "CHEF_MEDIA_DIR", c_media)
    chef_db._CHEF_INITIALIZED_PATHS.clear()

    database.init_db(core_db)
    chef_db.init_chef_db(c_db)
    return core_db, c_db, TestClient(main.app)


def _tiny_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (64, 64), color=(220, 120, 40))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_chef_seed_crud_logs_and_media_upload(chef_client):
    _, _, client = chef_client

    r_ov = client.get("/api/chef/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["recipe_count"] == 4
    assert ov["settings"]["default_servings"] == 4
    assert "Cast Iron Skillet" in ov["settings"]["equipment"]

    # Create recipe
    r_create = client.post(
        "/api/chef/recipes",
        json={
            "title": "Test Cast-Iron Ribeye",
            "cuisine": "Steakhouse",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 10,
            "cook_minutes": 12,
            "calories": 680,
            "protein_g": 52,
            "ingredients": [
                {"amount": 2.0, "unit": "lb", "item": "ribeye steak", "prep": "dry-brined"},
                {"amount": 2.0, "unit": "tbsp", "item": "unsalted butter", "prep": ""},
                {"amount": 3.0, "unit": "clove", "item": "garlic", "prep": "smashed"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Sear ribeyes in cast iron for 4 minutes per side."},
                {"step_num": 2, "instruction": "Baste with butter and garlic, rest 8 minutes."},
            ],
            "tags": ["steak", "cast-iron"],
        },
    )
    assert r_create.status_code == 200, r_create.text
    rec = r_create.json()
    rid = rec["id"]
    assert rec["steps"][0]["duration_sec"] == 240
    assert rec["ingredients"][0]["aisle"] == "Meat & Seafood"
    assert rec["ingredients"][1]["aisle"] == "Dairy & Eggs"
    assert rec["ingredients"][2]["aisle"] == "Produce"

    # Toggle favorite
    r_fav = client.post(f"/api/chef/recipes/{rid}/favorite")
    assert r_fav.status_code == 200
    assert r_fav.json()["favorite"] is True

    # Add cook log
    r_log = client.post(
        f"/api/chef/recipes/{rid}/logs",
        json={"rating": 5, "notes": "Crust was spotless", "tweaks": "Pull at 128F next time"},
    )
    assert r_log.status_code == 200
    r_det = client.get(f"/api/chef/recipes/{rid}")
    det = r_det.json()
    assert det["cook_count"] == 1
    assert det["rating"] == 5
    assert len(det["logs"]) == 1

    # Upload dish photo and serve via /api/chef/media/{filename}
    r_photo = client.post(
        f"/api/chef/recipes/{rid}/photo",
        files={"file": ("steak.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r_photo.status_code == 200, r_photo.text
    img_url = r_photo.json()["image_url"]
    assert img_url.startswith("/api/chef/media/")
    assert client.get(img_url).status_code == 200

    # Path traversal rejected
    assert client.get("/api/chef/media/..%2Fchef_test.db").status_code in (400, 404)

    # Delete recipe
    assert client.delete(f"/api/chef/recipes/{rid}").status_code == 200
    assert client.get(f"/api/chef/recipes/{rid}").status_code == 404


def test_chef_ingestion_url_youtube_and_vision(chef_client, monkeypatch):
    _, _, client = chef_client

    # 1. JSON-LD schema.org URL scraper (works deterministically even without AI keys!)
    sample_html = """
    <html><head><title>Crispy Pork Chops</title>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@type": "Recipe",
      "name": "Cast-Iron Herb Pork Chops",
      "description": "Juicy chops with sage brown butter.",
      "recipeYield": "4 servings",
      "prepTime": "PT10M",
      "cookTime": "PT15M",
      "recipeCuisine": "American",
      "recipeCategory": "Dinner",
      "nutrition": {"calories": "490 calories", "proteinContent": "42 g"},
      "recipeIngredient": [
        "4 bone-in pork chops, patted dry",
        "2 tbsp unsalted butter",
        "3 cloves garlic, smashed"
      ],
      "recipeInstructions": [
        {"@type": "HowToStep", "text": "Sear pork chops for 4 minutes per side."},
        {"@type": "HowToStep", "text": "Baste with butter and rest for 5 minutes."}
      ]
    }
    </script></head><body>Lots of blog story...</body></html>
    """

    class FakeResp:
        status_code = 200
        text = sample_html

    monkeypatch.setattr(ingest.requests, "get", lambda *a, **kw: FakeResp())
    r_url = client.post("/api/chef/import/url", json={"url": "https://example.com/pork-chops"})
    assert r_url.status_code == 200, r_url.text
    url_draft = r_url.json()
    assert url_draft["title"] == "Cast-Iron Herb Pork Chops"
    assert url_draft["servings"] == 4
    assert url_draft["calories"] == 490
    assert url_draft["ingredients"][0]["aisle"] == "Meat & Seafood"
    assert url_draft["steps"][0]["duration_sec"] == 240

    # 2. YouTube transcript import (mocked transcript + local LLM)
    monkeypatch.setattr(
        ingest,
        "_fetch_video_oembed",
        lambda vid: {"title": "Chef Pan Sauce", "channel_name": "Test Kitchen", "thumbnail_url": "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"},
    )
    monkeypatch.setattr(
        ingest,
        "_fetch_transcript_text",
        lambda vid: "Heat 2 tablespoons olive oil, sear 2 pounds chicken thighs for 8 minutes...",
    )
    monkeypatch.setattr(
        ingest,
        "_call_chef_llm_json",
        lambda core_conn, prompt, temperature=0.25, timeout=90: (
            {
                "title": "Chef Pan Sauce Chicken",
                "servings": 4,
                "prep_minutes": 10,
                "cook_minutes": 20,
                "calories": 510,
                "ingredients": [{"amount": 2, "unit": "lb", "item": "chicken thighs", "aisle": "Meat & Seafood"}],
                "steps": [{"step_num": 1, "instruction": "Sear chicken 8 minutes."}],
            },
            "local:gemma4:e4b",
        ),
    )
    r_yt = client.post("/api/chef/import/youtube", json={"url": "https://www.youtube.com/watch?v=abc12345678"})
    assert r_yt.status_code == 200, r_yt.text
    assert r_yt.json()["source_type"] == "youtube"
    assert r_yt.json()["title"] == "Chef Pan Sauce Chicken"

    # 3. Vision Photo Recipe OCR + Fridge Ingredient Scanner via Local Vision
    assert client.put("/api/system/settings", json={"local_llm_enabled": True}).status_code == 200
    monkeypatch.setattr(
        ingest,
        "call_local_vision_json",
        lambda core_conn, prompt, images_jpeg, **kw: (
            (
                {"ingredients": ["chicken thighs", "shallots", "lemon", "garlic"]}
                if "ingredients" in prompt.lower() and "fridge" in prompt.lower()
                else {
                    "title": "Handwritten Card Lemon Chicken",
                    "servings": 4,
                    "prep_minutes": 10,
                    "cook_minutes": 25,
                    "calories": 480,
                    "ingredients": [{"amount": 4, "unit": "", "item": "chicken thighs"}],
                    "steps": [{"step_num": 1, "instruction": "Roast for 25 minutes."}],
                }
            ),
            "local:gemma4:e4b",
        ),
    )

    r_fridge = client.post(
        "/api/chef/vision/ingredients",
        files={"file": ("fridge.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r_fridge.status_code == 200, r_fridge.text
    assert "shallots" in r_fridge.json()["ingredients"]

    r_ocr = client.post(
        "/api/chef/import/photo",
        files={"file": ("card.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r_ocr.status_code == 200, r_ocr.text
    assert r_ocr.json()["title"] == "Handwritten Card Lemon Chicken"
    assert r_ocr.json()["source_type"] == "photo"


def test_chef_tonight_meal_plan_groceries_telegram_and_metis(chef_client, monkeypatch):
    core_db, _, client = chef_client

    # Tonight matcher ranks Vault recipes + returns AI suggestions
    monkeypatch.setattr(
        ai_chef,
        "_call_chef_llm_json",
        lambda core_conn, prompt, temperature=0.45, timeout=75: (
            (
                {
                    "suggestions": [
                        {
                            "title": "Skillet Garlic Butter Salmon & Shallots",
                            "tagline": "Fast pan-roasted salmon",
                            "cuisine": "Coastal",
                            "est_minutes": 20,
                            "est_calories": 530,
                            "gear_used": ["Cast Iron Skillet"],
                            "missing_ingredients": ["fresh dill"],
                            "why_it_works": "Matches salmon & shallots on hand.",
                        }
                    ]
                }
                if "suggestions" in prompt
                else {"answer": "You can sub dry vermouth 1:1 for white wine.", "tip": "Reduce heat slightly."}
            ),
            "local:gemma4:e4b",
        ),
    )

    r_tonight = client.post(
        "/api/chef/tonight",
        json={"ingredients": ["chicken thighs", "shallots", "garlic"], "include_ai": True},
    )
    assert r_tonight.status_code == 200, r_tonight.text
    t_body = r_tonight.json()
    assert len(t_body["vault_matches"]) >= 1
    assert t_body["vault_matches"][0]["matched_count"] >= 2
    assert len(t_body["ai_suggestions"]) == 1

    # Ask Chef in-kitchen helper
    first_rid = t_body["vault_matches"][0]["recipe"]["id"]
    r_ask = client.post(
        f"/api/chef/recipes/{first_rid}/ask",
        json={"question": "Can I sub vermouth for white wine?", "current_step": 5},
    )
    assert r_ask.status_code == 200
    assert "vermouth" in r_ask.json()["answer"].lower()

    # Schedule two meals with prep reminder and consolidate into Grocery List
    today_et = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    r_m1 = client.post(
        "/api/chef/meal-plan",
        json={
            "plan_date": today_et,
            "meal_slot": "dinner",
            "recipe_id": 1,
            "servings": 4,
            "prep_reminder_time": "00:01",
            "prep_reminder_text": "Take chicken thighs out of freezer",
        },
    )
    assert r_m1.status_code == 200, r_m1.text
    r_m2 = client.post(
        "/api/chef/meal-plan",
        json={
            "plan_date": today_et,
            "meal_slot": "lunch",
            "recipe_id": 2,
            "servings": 4,
        },
    )
    assert r_m2.status_code == 200

    r_sync = client.post(
        "/api/chef/meal-plan/to-groceries",
        json={"start_date": today_et, "end_date": today_et},
    )
    assert r_sync.status_code == 200, r_sync.text
    sync_body = r_sync.json()
    assert sync_body["recipes_processed"] == 2
    # Garlic appeared in both recipes -> merged cleanly!
    garlic_items = [it for it in sync_body["items"] if it["item_name"].lower() == "garlic"]
    assert len(garlic_items) == 1
    assert garlic_items[0]["amount"] == pytest.approx(7.0)  # 3 + 4 cloves
    assert len(garlic_items[0]["source_recipe_ids"]) == 2

    # Send to Telegram
    sent_msgs = []
    monkeypatch.setattr(
        chef_router,
        "send_telegram_push",
        lambda conn, text, **kw: sent_msgs.append(text) or {"ok": True},
    )
    r_tg = client.post("/api/chef/groceries/send-telegram")
    assert r_tg.status_code == 200
    assert len(sent_msgs) == 1
    assert "Chef Grocery List" in sent_msgs[0]
    assert "Meat & Seafood" in sent_msgs[0]

    # Metis integration: query_suite_app("chef"), manage_chef_kitchen, and proactive chef_prep nudge
    conn = database.get_connection(core_db)
    try:
        metis_db.save_metis_config(conn, {"quiet_hours_enabled": False})
        cards = {}
        q_out, _ = metis_agent.execute_metis_tool(conn, "query_suite_app", {"app_id": "chef"}, cards)
        assert len(q_out["tonight_meals"]) == 2
        assert q_out["unchecked_grocery_count"] >= 5

        g_out, _ = metis_agent.execute_metis_tool(
            conn,
            "manage_chef_kitchen",
            {"action": "add_grocery", "items": ["2 lemons", "fresh dill"]},
            cards,
        )
        assert len(g_out["added"]) == 2

        pulse_res = metis_agent.run_metis_proactive_pulse(conn)
        prep_nudges = [n for n in pulse_res["nudges"] if n["category"] == "chef_prep"]
        assert len(prep_nudges) == 1
        assert "Take chicken thighs out of freezer" in prep_nudges[0]["body"]
    finally:
        conn.close()


def test_chef_dataset_import_github_gitlab_bbc_and_upload(chef_client, monkeypatch):
    _, _, client = chef_client
    dataset_import.clear_dataset_import_cache()

    # 1. Mock GitHub zipball mimicking dpapathanasiou/recipes-master/
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("recipes-master/README.md", "# Recipes\nThis repo stores JSON recipes.")
        zf.writestr(
            "recipes-master/recipes/index/s/seared-duck.json",
            json.dumps(
                {
                    "title": "Crispy Duck Breast with Cherry Jus",
                    "url": "https://www.seriouseats.com/duck-breast",
                    "source": "seriouseats.com",
                    "language": "en-US",
                    "tags": ["duck", "cast-iron"],
                    "ingredients": ["2 duck breasts", "1/2 cup cherries", "2 shallots, minced"],
                    "directions": ["Score duck skin and render for 9 minutes.", "Flip and roast 4 minutes."],
                }
            ),
        )
        zf.writestr(
            "recipes-master/recipes/index/s/scallion-noodles.json",
            json.dumps(
                {
                    "title": "Ginger Scallion Stir Noodles",
                    "url": "https://cooking.nytimes.com/recipes/scallion-noodles",
                    "source": "cooking.nytimes.com",
                    "language": "en-US",
                    "tags": ["quick", "noodles"],
                    "ingredients": ["12 oz noodles", "4 scallions, sliced"],
                    "directions": ["Boil noodles for 6 minutes and toss with ginger scallion oil."],
                }
            ),
        )
        zf.writestr(
            "recipes-master/recipes/index/c/crepes.json",
            json.dumps(
                {
                    "title": "Crepes Suzette Classique",
                    "url": "https://www.marmiton.org/crepes",
                    "source": "marmiton.org",
                    "language": "fr-FR",
                    "tags": ["dessert"],
                    "ingredients": ["250 g farine", "3 oeufs"],
                    "directions": ["Cuire 2 minutes."],
                }
            ),
        )
        zf.writestr(
            "recipes-master/markdown/garlic-bread.md",
            "# Roasted Garlic Ciabatta\n## Ingredients\n- 1 loaf ciabatta\n- 4 tbsp butter\n## Directions\n1. Bake at 400F for 12 minutes.\n",
        )
    gh_zip_bytes = zbuf.getvalue()

    def fake_fetch(source_input: str, branch: str = ""):
        if "dpapathanasiou/recipes" in source_input:
            return ("dpapathanasiou/recipes", "master", "github", gh_zip_bytes, "zip")
        if "frosch.cosy.sbg.ac.at" in source_input:
            bbc_payload = json.dumps(
                [
                    {
                        "Name": "Festive Venison Wellington",
                        "url": "https://www.bbcgoodfood.com/recipes/venison-wellington",
                        "Description": "Tender venison wrapped in mushroom duxelles and puff pastry.",
                        "Author": "Mary Cadogan",
                        "Ingredients": [
                            "1 kg venison loin",
                            "250 g chestnut mushrooms, finely chopped",
                            "1 pack puff pastry",
                        ],
                        "Method": [
                            "Sear venison in cast iron for 3 minutes until browned.",
                            "Wrap in pastry and roast for 25 minutes.",
                        ],
                    }
                ]
            ).encode("utf-8")
            return (source_input, "master", "dataset", bbc_payload, "json")
        raise AssertionError(f"Unexpected dataset fetch: {source_input}")

    monkeypatch.setattr(dataset_import, "_fetch_dataset_payload", fake_fetch)

    r_prev = client.post(
        "/api/chef/import/dataset/preview",
        json={"source": "dpapathanasiou/recipes", "language": "en-US", "source_filter": "seriouseats.com"},
    )
    assert r_prev.status_code == 200, r_prev.text
    p_body = r_prev.json()
    assert p_body["total_in_dataset"] == 4
    assert p_body["filtered_count"] == 1
    assert p_body["items"][0]["title"] == "Crispy Duck Breast with Cherry Jus"
    assert any(l["value"] == "en-US" and l["count"] == 2 for l in p_body["languages"])

    r_imp = client.post(
        "/api/chef/import/dataset/import",
        json={"source": "dpapathanasiou/recipes", "language": "en-US", "limit": 25, "skip_duplicates": True},
    )
    assert r_imp.status_code == 200, r_imp.text
    imp_body = r_imp.json()
    assert imp_body["imported_count"] == 2

    # Second import skips duplicates cleanly
    r_imp2 = client.post(
        "/api/chef/import/dataset/import",
        json={"source": "dpapathanasiou/recipes", "language": "en-US", "limit": 25, "skip_duplicates": True},
    )
    assert r_imp2.status_code == 200
    assert r_imp2.json()["imported_count"] == 0
    assert r_imp2.json()["skipped_duplicates"] == 2

    # 2. Salzburg BBC Good Food dataset (PascalCase Name / Ingredients / Method / Author)
    r_bbc_prev = client.post(
        "/api/chef/import/dataset/preview",
        json={"source": "https://frosch.cosy.sbg.ac.at/datasets/json/recipes"},
    )
    assert r_bbc_prev.status_code == 200, r_bbc_prev.text
    bbc_prev = r_bbc_prev.json()
    assert bbc_prev["total_in_dataset"] == 1
    assert bbc_prev["items"][0]["source"] == "bbcgoodfood.com"
    assert bbc_prev["items"][0]["author"] == "Mary Cadogan"

    r_bbc_imp = client.post(
        "/api/chef/import/dataset/import",
        json={"source": "https://frosch.cosy.sbg.ac.at/datasets/json/recipes", "limit": 10},
    )
    assert r_bbc_imp.status_code == 200
    assert r_bbc_imp.json()["imported_count"] == 1

    # Tonight matcher immediately finds the imported BBC recipe
    r_tonight = client.post(
        "/api/chef/tonight",
        json={"ingredients": ["venison loin", "puff pastry"], "include_ai": False},
    )
    assert r_tonight.status_code == 200
    assert any(m["recipe"]["title"] == "Festive Venison Wellington" for m in r_tonight.json()["vault_matches"])

    # 3. Local JSONL file upload -> preview -> import using returned source_key + branch="upload"
    jsonl_bytes = (
        json.dumps(
            {
                "title": "Uploaded Brown Butter Sage Gnocchi",
                "ingredients": ["1 lb potato gnocchi", "4 tbsp butter", "10 fresh sage leaves"],
                "directions": ["Boil gnocchi for 3 minutes.", "Crisp sage in brown butter 2 minutes."],
            }
        )
        + "\n"
    ).encode("utf-8")
    r_up = client.post(
        "/api/chef/import/dataset/upload",
        files={"file": ("my_recipes.jsonl", jsonl_bytes, "application/x-ndjson")},
    )
    assert r_up.status_code == 200, r_up.text
    up_body = r_up.json()
    assert up_body["source_key"].startswith("upload:")
    assert up_body["total_in_dataset"] == 1

    r_up_imp = client.post(
        "/api/chef/import/dataset/import",
        json={"source": up_body["source_key"], "branch": up_body["branch"], "limit": 10},
    )
    assert r_up_imp.status_code == 200, r_up_imp.text
    assert r_up_imp.json()["imported_count"] == 1


def test_chef_kaggle_extended_64k_csv_and_credentials(chef_client, monkeypatch):
    import csv

    _, _, client = chef_client
    dataset_import.clear_dataset_import_cache()

    # 1. URL spec parser supports both base 64k and extended 64k Kaggle URLs
    assert dataset_import.parse_kaggle_dataset_spec(
        "https://www.kaggle.com/datasets/prashantsingh001/recipes-dataset-64k-dishes"
    ) == ("prashantsingh001", "recipes-dataset-64k-dishes")
    assert dataset_import.parse_kaggle_dataset_spec(
        "https://www.kaggle.com/datasets/wafaaelhusseini/extended-recipes-dataset-64k-dishes?select=recipes_extended.csv"
    ) == ("wafaaelhusseini", "extended-recipes-dataset-64k-dishes")

    # 2. Save & mask Kaggle credentials cleanly (never leak kaggle_key!)
    r_save = client.put(
        "/api/chef/settings",
        json={"kaggle_username": "davidchef", "kaggle_key": "secret-kaggle-token-99"},
    )
    assert r_save.status_code == 200, r_save.text
    s_body = r_save.json()
    assert s_body["kaggle_username"] == "davidchef"
    assert s_body["kaggle_key_configured"] is True
    assert "kaggle_key" not in s_body

    # 3. Mock Kaggle download returning ZIP with enriched recipes_extended.csv + duplicate .jsonl
    csv_buf = io.StringIO()
    writer = csv.DictWriter(
        csv_buf,
        fieldnames=[
            "recipe_title",
            "course",
            "cuisine_list",
            "taste_profile",
            "difficulty",
            "is_gluten_free",
            "est_prep_time_min",
            "est_cook_time_min",
            "ingredients",
            "directions",
        ],
    )
    writer.writeheader()
    writer.writerow(
        {
            "recipe_title": "Saffron Seafood Zarzuela",
            "course": "Main Course",
            "cuisine_list": "['Spanish', 'Mediterranean']",
            "taste_profile": "savory",
            "difficulty": "medium",
            "is_gluten_free": "True",
            "est_prep_time_min": "20",
            "est_cook_time_min": "30",
            "ingredients": "['1 lb mussels', '2 tbsp olive oil', '3 cloves garlic, minced']",
            "directions": json.dumps(["Sauté garlic 2 minutes.", "Simmer mussels in broth 6 minutes."]),
        }
    )
    writer.writerow(
        {
            "recipe_title": "Maple Bourbon Pecan Tart",
            "course": "Dessert",
            "cuisine_list": "['American']",
            "taste_profile": "sweet",
            "difficulty": "easy",
            "is_gluten_free": "False",
            "est_prep_time_min": "15",
            "est_cook_time_min": "40",
            "ingredients": "['2 cups pecans', '1/2 cup maple syrup']",
            "directions": json.dumps(["Bake tart for 40 minutes at 350F."]),
        }
    )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("recipes_extended.csv", csv_buf.getvalue())
        # Companion JSONL repeating one title -> must deduplicate cleanly
        zf.writestr(
            "companion.jsonl",
            json.dumps(
                {
                    "recipe_title": "Saffron Seafood Zarzuela",
                    "ingredients": ["1 lb mussels"],
                    "directions": ["Simmer 6 minutes."],
                }
            )
            + "\n",
        )
    kaggle_zip = zbuf.getvalue()

    seen_auth = {}

    def fake_download_kaggle(chef_conn, owner, slug):
        u, k = chef_db.get_kaggle_credentials(chef_conn)
        seen_auth["pair"] = (u, k)
        return io.BytesIO(kaggle_zip), "zip"

    monkeypatch.setattr(dataset_import, "_download_kaggle_dataset", fake_download_kaggle)

    r_prev = client.post(
        "/api/chef/import/dataset/preview",
        json={
            "source": "https://www.kaggle.com/datasets/wafaaelhusseini/extended-recipes-dataset-64k-dishes",
            "cuisine": "Spanish",
        },
    )
    assert r_prev.status_code == 200, r_prev.text
    assert seen_auth["pair"] == ("davidchef", "secret-kaggle-token-99")
    prev_body = r_prev.json()
    assert prev_body["total_in_dataset"] == 2
    assert prev_body["filtered_count"] == 1
    assert any(c["value"] == "Spanish" for c in prev_body["top_cuisines"])
    assert prev_body["items"][0]["category"] == "Dinner"
    assert "gluten-free" in prev_body["items"][0]["tags"]

    r_imp = client.post(
        "/api/chef/import/dataset/import",
        json={
            "source": "https://www.kaggle.com/datasets/wafaaelhusseini/extended-recipes-dataset-64k-dishes",
            "cuisine": "Spanish",
            "limit": 10,
        },
    )
    assert r_imp.status_code == 200, r_imp.text
    assert r_imp.json()["imported_count"] == 1

    # Verify lazy materialization created aisle tags & step timers in SQLite
    recs = client.get("/api/chef/recipes?q=Zarzuela").json()
    assert len(recs) == 1
    zarz = recs[0]
    assert zarz["cuisine"] == "Spanish"
    assert zarz["prep_minutes"] == 20
    assert zarz["cook_minutes"] == 30
    assert zarz["steps"][0]["duration_sec"] == 120
    assert zarz["ingredients"][2]["aisle"] == "Produce"

    # 4. Raw .csv file upload works directly via streaming endpoint
    raw_csv_bytes = csv_buf.getvalue().encode("utf-8")
    r_csv_up = client.post(
        "/api/chef/import/dataset/upload",
        files={"file": ("recipes_extended.csv", raw_csv_bytes, "text/csv")},
    )
    assert r_csv_up.status_code == 200, r_csv_up.text
    assert r_csv_up.json()["total_in_dataset"] == 2


def test_chef_dataset_hide_in_vault_and_over_500_batch_import(chef_client):
    _, _, client = chef_client
    dataset_import.clear_dataset_import_cache()

    # 1. Upload 650 unique recipes via JSONL
    lines = []
    for idx in range(1, 651):
        lines.append(
            json.dumps(
                {
                    "title": f"Batch Test Dish #{idx:03d}",
                    "cuisine": "French" if idx % 2 == 0 else "Italian",
                    "category": "Dinner",
                    "ingredients": ["1 lb chicken breast", "2 cloves garlic", "1 tbsp olive oil"],
                    "directions": ["Cook for 15 minutes until tender."],
                }
            )
        )
    jsonl_650 = ("\n".join(lines) + "\n").encode("utf-8")
    r_up = client.post(
        "/api/chef/import/dataset/upload",
        files={"file": ("batch_650.jsonl", jsonl_650, "application/x-ndjson")},
    )
    assert r_up.status_code == 200, r_up.text
    up_body = r_up.json()
    src_key = up_body["source_key"]
    assert up_body["hide_in_vault"] is True
    assert up_body["remaining_count"] == 650
    assert up_body["already_in_vault_count"] == 0
    assert len(up_body["items"]) == 60

    # 2. Import first 300 recipes
    r_imp1 = client.post(
        "/api/chef/import/dataset/import",
        json={"source": src_key, "branch": "upload", "limit": 300, "skip_duplicates": True},
    )
    assert r_imp1.status_code == 200, r_imp1.text
    assert r_imp1.json()["imported_count"] == 300

    # 3. Preview now hides the 300 loaded recipes and shows #301 first
    r_prev_hidden = client.post(
        "/api/chef/import/dataset/preview",
        json={"source": src_key, "branch": "upload", "hide_in_vault": True},
    )
    assert r_prev_hidden.status_code == 200, r_prev_hidden.text
    ph_body = r_prev_hidden.json()
    assert ph_body["total_in_dataset"] == 650
    assert ph_body["already_in_vault_count"] == 300
    assert ph_body["remaining_count"] == 350
    assert ph_body["items"][0]["title"] == "Batch Test Dish #301"
    assert all(not item["already_in_vault"] for item in ph_body["items"])

    # With hide_in_vault=False, already-loaded items stay visible with already_in_vault=True
    r_prev_all = client.post(
        "/api/chef/import/dataset/preview",
        json={"source": src_key, "branch": "upload", "hide_in_vault": False},
    )
    assert r_prev_all.status_code == 200, r_prev_all.text
    pa_body = r_prev_all.json()
    assert pa_body["remaining_count"] == 350
    assert pa_body["items"][0]["title"] == "Batch Test Dish #001"
    assert pa_body["items"][0]["already_in_vault"] is True

    # 4. Second batch with limit=0 (Import All Remaining) skips past first 300 and imports remaining 350
    r_imp2 = client.post(
        "/api/chef/import/dataset/import",
        json={"source": src_key, "branch": "upload", "limit": 0, "skip_duplicates": True},
    )
    assert r_imp2.status_code == 200, r_imp2.text
    imp2_body = r_imp2.json()
    assert imp2_body["imported_count"] == 350
    assert imp2_body["skipped_duplicates"] == 300

    # 5. Fresh dataset of 600 recipes imported in a single call with limit=600 (verifies >500 cap works)
    fresh_lines = [
        json.dumps(
            {
                "title": f"Over500 Fresh Dish #{idx:03d}",
                "cuisine": "Mexican",
                "category": "Dinner",
                "ingredients": ["2 tbsp olive oil", "1 cup black beans"],
                "directions": ["Simmer 10 minutes."],
            }
        )
        for idx in range(1, 601)
    ]
    r_fresh_up = client.post(
        "/api/chef/import/dataset/upload",
        files={"file": ("fresh_600.jsonl", ("\n".join(fresh_lines) + "\n").encode("utf-8"), "application/x-ndjson")},
    )
    assert r_fresh_up.status_code == 200, r_fresh_up.text
    fresh_src = r_fresh_up.json()["source_key"]

    r_fresh_imp = client.post(
        "/api/chef/import/dataset/import",
        json={"source": fresh_src, "branch": "upload", "limit": 600, "skip_duplicates": True},
    )
    assert r_fresh_imp.status_code == 200, r_fresh_imp.text
    assert r_fresh_imp.json()["imported_count"] == 600

    # Verify list_recipes SQL filtering + search over 1,250+ recipes returns accurate results
    filtered_res = client.get("/api/chef/recipes?q=Over500+Fresh+Dish+%23599&category=Dinner&limit=50").json()
    assert len(filtered_res) == 1
    assert filtered_res[0]["title"] == "Over500 Fresh Dish #599"


def test_chef_83k_engine_nutrition_fts_pantry_collections_zerowaste_polish_metis(chef_client, monkeypatch):
    from app.core import agent_toolkits

    core_db, c_db, client = chef_client

    # 1. Insert un-enriched dataset recipes with messy category/cuisine/no calories + editorial source_url
    conn = chef_db.get_chef_connection(c_db)
    now_iso = datetime.now(timezone.utc).isoformat()
    sample_dishes = [
        (
            "Serious Eats Herb Chicken & Mushrooms",
            "seriouseats.com",
            "Serious Eats braised thighs with cremini mushrooms and shallots",
            "american_region",
            "Beef Recipes",
            4,
            15,
            25,
            json.dumps([
                {"amount": 2.0, "unit": "lb", "item": "chicken thighs", "prep": "", "aisle": "Meat & Seafood"},
                {"amount": 8.0, "unit": "oz", "item": "mushrooms", "prep": "sliced", "aisle": "Produce"},
                {"amount": 2.0, "unit": "", "item": "shallots", "prep": "minced", "aisle": "Produce"},
                {"amount": 1.0, "unit": "tbsp", "item": "olive oil", "prep": "", "aisle": "Spices & Oils"},
                {"amount": 1.0, "unit": "tsp", "item": "kosher salt", "prep": "", "aisle": "Spices & Oils"},
            ]),
            json.dumps([
                {"step_num": 1, "instruction": "Sear chicken thighs 8 minutes.", "duration_sec": 480},
                {"step_num": 2, "instruction": "Saute mushrooms and shallots 6 minutes.", "duration_sec": 360},
            ]),
            json.dumps(["weeknight", "skillet"]),
            json.dumps([]),
            None,
            None,
            None,
            None,
            "github",
            "https://www.seriouseats.com/herb-chicken-mushrooms",
            "",
            "",
        ),
        (
            "Garlic Spinach & Mushroom Pork Chops",
            "bbcgoodfood.com",
            "Fast pan-seared pork chops with mushrooms and wilted spinach",
            "unknown",
            "Dinner",
            4,
            10,
            20,
            json.dumps([
                {"amount": 1.5, "unit": "lb", "item": "pork chops", "prep": "", "aisle": "Meat & Seafood"},
                {"amount": 8.0, "unit": "oz", "item": "mushrooms", "prep": "", "aisle": "Produce"},
                {"amount": 4.0, "unit": "cup", "item": "spinach", "prep": "", "aisle": "Produce"},
                {"amount": 2.0, "unit": "clove", "item": "garlic", "prep": "", "aisle": "Produce"},
            ]),
            json.dumps([
                {"step_num": 1, "instruction": "Sear chops 6 minutes."},
                {"step_num": 2, "instruction": "Wilt spinach and mushrooms 4 minutes."},
            ]),
            json.dumps(["quick"]),
            json.dumps([]),
            None,
            None,
            None,
            None,
            "kaggle",
            "https://www.bbcgoodfood.com/recipes/pork-spinach-mushrooms",
            "",
            "",
        ),
        (
            "Wild Salmon with Spinach & Shallots",
            "epicurious.com",
            "Pan-roasted salmon over garlicky spinach",
            "european",
            "Dinner",
            4,
            10,
            15,
            json.dumps([
                {"amount": 1.5, "unit": "lb", "item": "salmon", "prep": "", "aisle": "Meat & Seafood"},
                {"amount": 5.0, "unit": "cup", "item": "spinach", "prep": "", "aisle": "Produce"},
                {"amount": 2.0, "unit": "", "item": "shallots", "prep": "", "aisle": "Produce"},
                {"amount": 1.0, "unit": "tbsp", "item": "butter", "prep": "", "aisle": "Dairy & Eggs"},
            ]),
            json.dumps([
                {"step_num": 1, "instruction": "Roast salmon 12 minutes."},
                {"step_num": 2, "instruction": "Toss spinach and shallots 3 minutes."},
            ]),
            json.dumps(["seafood"]),
            json.dumps([]),
            None,
            None,
            None,
            None,
            "dataset",
            "https://www.epicurious.com/recipes/salmon-spinach",
            "",
            "",
        ),
    ]
    for tup in sample_dishes:
        conn.execute(
            """
            INSERT INTO chef_recipes (
                title, subtitle, description, cuisine, category, servings,
                prep_minutes, cook_minutes, ingredients_json, steps_json,
                tags_json, equipment_json, calories, protein_g, carbs_g, fat_g,
                source_type, source_url, image_url, notes, favorite, rating,
                cook_count, last_cooked_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, 0, NULL, ?, ?)
            """,
            (*tup, now_iso, now_iso),
        )
    conn.commit()
    conn.close()

    # 2. Run offline enrichment endpoint (nutrition + taxonomy + FTS5/ingredient index)
    r_enr = client.post(
        "/api/chef/library/enrich",
        json={"compute_nutrition": True, "normalize_taxonomy": True, "deduplicate": False, "rebuild_index": True},
    )
    assert r_enr.status_code == 200, r_enr.text
    enr = r_enr.json()
    assert enr["recipes_scanned"] == 7
    assert enr["nutrition_populated"] == 3
    assert enr["indexed_recipes"] == 7

    # 3. FTS5 search, editorial quality filter, min_protein filter, punctuation-safe query
    r_fts = client.get("/api/chef/recipes?q=mushrooms&quality_tier=editorial&min_protein=20")
    assert r_fts.status_code == 200, r_fts.text
    fts_items = r_fts.json()
    assert len(fts_items) >= 2
    se_hit = next(r for r in fts_items if "Herb Chicken" in r["title"])
    assert se_hit["category"] == "Dinner"
    assert se_hit["cuisine"] == "American"
    assert se_hit["source_domain"] == "seriouseats.com"
    assert 150 <= (se_hit["calories"] or 0) <= 1200
    assert (se_hit["protein_g"] or 0) >= 25

    # Punctuation-safe FTS5 query
    r_punct = client.get("/api/chef/recipes?q=chicken+%26+%231!")
    assert r_punct.status_code == 200

    # Scope filter separates My Cookbook vs 83k Reference Library
    r_cb = client.get("/api/chef/recipes?scope=cookbook")
    r_lib = client.get("/api/chef/recipes?scope=library")
    assert r_cb.status_code == 200 and r_lib.status_code == 200
    assert all(r["source_type"] == "seed" for r in r_cb.json())
    assert len(r_lib.json()) == 3

    # 4. Collections CRUD + add recipe + filter by collection
    r_col = client.post("/api/chef/collections", json={"name": "Date Night Skillet", "description": "Fast pans"})
    assert r_col.status_code == 200, r_col.text
    cid = r_col.json()["id"]
    r_add_c = client.post(f"/api/chef/collections/{cid}/recipes/{se_hit['id']}")
    assert r_add_c.status_code == 200
    assert cid in r_add_c.json()["collection_ids"]
    r_filt_c = client.get(f"/api/chef/recipes?collection_id={cid}")
    assert [x["id"] for x in r_filt_c.json()] == [se_hit["id"]]

    # 5. Pantry-aware full-corpus Tonight Matcher
    r_ton = client.post(
        "/api/chef/tonight",
        json={
            "ingredients": ["chicken thighs", "cremini mushrooms", "shallot"],
            "use_pantry": True,
            "include_ai": False,
        },
    )
    assert r_ton.status_code == 200, r_ton.text
    t_body = r_ton.json()
    assert t_body["searched_count"] == 7
    assert t_body["pantry_used"] is True
    top_hit = t_body["vault_matches"][0]
    assert top_hit["recipe"]["id"] == se_hit["id"]
    assert top_hit["match_pct"] == 100
    assert top_hit["missing_count"] == 0
    assert any(
        "olive oil" in p.lower() or "salt" in p.lower()
        for p in (top_hit["pantry_matched"] + top_hit.get("staple_matched", []))
    )

    # 6. Zero-Waste Week Builder + Discovery Shelves + Roulette
    r_zw = client.post("/api/chef/meal-plan/zero-waste", json={"start_date": "2026-12-14", "days": 5})
    assert r_zw.status_code == 200, r_zw.text
    zw = r_zw.json()
    assert len(zw["entries"]) == 5
    assert len(zw["shared_perishables"]) >= 1
    assert any(sp["ingredient"].lower() in {"mushrooms", "shallots", "spinach"} for sp in zw["shared_perishables"])

    r_disc = client.get("/api/chef/discover")
    assert r_disc.status_code == 200
    assert len(r_disc.json()["shelves"]) == 5

    r_roul = client.post("/api/chef/discover/roulette", json={"category": "Dinner", "count": 2})
    assert r_roul.status_code == 200
    assert len(r_roul.json()["recipes"]) == 2

    # 7. AI Polish endpoint (mocked LLM)
    def fake_llm_polish(core_conn_arg, prompt, **kwargs):
        return (
            {
                "title": se_hit["title"],
                "subtitle": "Convection & Cast-Iron Crisp Finish",
                "description": "Deep golden skin finished in a cast-iron skillet.",
                "cuisine": "American",
                "category": "Dinner",
                "servings": 4,
                "prep_minutes": 15,
                "cook_minutes": 25,
                "ingredients": se_hit["ingredients"],
                "steps": [
                    {"step_num": 1, "instruction": "Sear skin-side down in preheated cast iron for 8 minutes.", "duration_sec": 480, "tip": "Dry skin thoroughly"},
                    {"step_num": 2, "instruction": "Saute mushrooms and shallots 6 minutes until browned.", "duration_sec": 360, "tip": ""},
                ],
                "tags": ["cast-iron"],
                "equipment": ["Cast Iron Skillet"],
                "pairing_note": "Pinot Noir or Chardonnay with roasted asparagus.",
            },
            "mock-gemma4",
        )

    monkeypatch.setattr(ai_chef, "_call_chef_llm_json", fake_llm_polish)
    r_pol = client.post(f"/api/chef/recipes/{se_hit['id']}/polish")
    assert r_pol.status_code == 200, r_pol.text
    pol = r_pol.json()
    assert "Pinot Noir" in pol["pairing_note"]
    assert pol["steps"][0]["duration_sec"] == 480

    # 8. Metis 83k search & zero-waste menu tools + Chef agent toolkit
    core_conn = database.get_connection(core_db)
    try:
        cards = {}
        out_search, _ = metis_agent.execute_metis_tool(
            core_conn,
            "manage_chef_kitchen",
            {"action": "search_recipes", "items": ["chicken thighs", "mushrooms"], "max_minutes": 45},
            cards,
        )
        assert out_search["searched_count"] == 7
        assert out_search["recipes"][0]["id"] == se_hit["id"]

        out_zw, _ = metis_agent.execute_metis_tool(
            core_conn,
            "manage_chef_kitchen",
            {"action": "zero_waste_plan", "plan_date": "2026-12-14", "days": 4, "save_to_plan": False},
            cards,
        )
        assert len(out_zw["entries"]) == 4

        tk_res, _ = agent_toolkits._exec_chef_tool(
            core_conn,
            "search_chef_recipes",
            {"cuisine": "American", "source_domain": "seriouseats.com"},
            {},
        )
        assert tk_res["count"] >= 1
        assert tk_res["recipes"][0]["id"] == se_hit["id"]
    finally:
        core_conn.close()


def test_chef_tonight_quick_add_favorites_diversity_and_ai_photo(chef_client, monkeypatch):
    import base64

    core_db, _, client = chef_client

    # 1. Editable quick_add_ingredients saves & persists in chef_settings
    custom_quick = ["ribeye", "chanterelles", "truffle butter", "shallots"]
    r_set = client.put("/api/chef/settings", json={"quick_add_ingredients": custom_quick})
    assert r_set.status_code == 200, r_set.text
    assert r_set.json()["quick_add_ingredients"] == custom_quick
    r_get = client.get("/api/chef/settings")
    assert r_get.status_code == 200
    assert r_get.json()["quick_add_ingredients"] == custom_quick

    # 2. Insert 10 Zucchini recipes with highest IDs alongside diverse dishes
    for i in range(1, 11):
        client.post(
            "/api/chef/recipes",
            json={
                "title": f"Zucchini Skillet Variation #{i}",
                "cuisine": "American",
                "category": "Dinner",
                "ingredients": [{"amount": 2, "unit": "", "item": "zucchini"}],
                "steps": [{"step_num": 1, "instruction": "Saute zucchini 5 minutes."}],
            },
        )
    for title_val, cuis_val in (
        ("Spicy Tuna Crispy Rice", "Japanese"),
        ("Cacio e Pepe", "Italian"),
        ("Birria Short Rib Tacos", "Mexican"),
        ("Roasted Cauliflower Shawarma", "Middle Eastern"),
        ("Braised Lamb Shanks", "Mediterranean"),
        ("Pad Kra Pao Chicken", "Thai"),
        ("Seared Scallops with Corn Puree", "American"),
        ("Miso Caramel Pork Belly", "Asian"),
    ):
        client.post(
            "/api/chef/recipes",
            json={
                "title": title_val,
                "cuisine": cuis_val,
                "category": "Dinner",
                "ingredients": [{"amount": 1, "unit": "tbsp", "item": "olive oil"}],
                "steps": [{"step_num": 1, "instruction": "Cook 15 minutes."}],
            },
        )

    # Default Tonight showcase avoids all-Zucchini domination (at most 1 "zucchini..." title)
    r_def = client.post("/api/chef/tonight", json={"ingredients": [], "include_ai": False})
    assert r_def.status_code == 200, r_def.text
    titles = [m["recipe"]["title"] for m in r_def.json()["vault_matches"]]
    zuc_count = sum(1 for t in titles if t.lower().startswith("zucchini"))
    assert zuc_count <= 1, f"Expected diverse showcase, got: {titles}"

    # 3. Favorites filter in Tonight Studio returns only favorited recipes
    fav_target_id = r_def.json()["vault_matches"][0]["recipe"]["id"]
    client.post(f"/api/chef/recipes/{fav_target_id}/favorite")
    r_fav = client.post(
        "/api/chef/tonight",
        json={"ingredients": [], "favorite_only": True, "include_ai": False},
    )
    assert r_fav.status_code == 200, r_fav.text
    fav_matches = r_fav.json()["vault_matches"]
    assert len(fav_matches) >= 1
    assert all(m["recipe"]["favorite"] is True for m in fav_matches)

    # 4. On-demand AI Dish Photo generation via Gemini Nano Banana Interactions API
    tiny_b64 = base64.b64encode(_tiny_jpeg_bytes()).decode("ascii")

    class FakeResp:
        status_code = 200
        text = "ok"

        @staticmethod
        def json():
            return {"output_image": {"type": "image", "data": tiny_b64}}

    monkeypatch.setattr(ai_chef, "require_gemini_key", lambda conn, app_id="chef": "fake-gemini-key")
    monkeypatch.setattr(ai_chef.requests, "post", lambda url, headers=None, json=None, timeout=90: FakeResp())

    r_gen = client.post(f"/api/chef/recipes/{fav_target_id}/generate-photo?provider=gemini")
    assert r_gen.status_code == 200, r_gen.text
    img_url = r_gen.json()["image_url"]
    assert img_url.startswith("/api/chef/media/recipe_")
    assert client.get(img_url).status_code == 200


def test_chef_fast_lane_local_llm_and_flux_batch_painter(chef_client, monkeypatch):
    from app.apps.chef import photo_painter
    from app.core import scheduler

    avail_initial = photo_painter.is_local_flux_available()
    assert isinstance(avail_initial["diffusers_installed"], bool)

    with monkeypatch.context() as mp:
        mp.setattr(photo_painter.importlib.util, "find_spec", lambda _name: object())
        assert photo_painter.is_local_flux_available()["diffusers_installed"] is True

        mp.setattr(photo_painter.importlib.util, "find_spec", lambda _name: None)
        assert photo_painter.is_local_flux_available()["diffusers_installed"] is False

    core_db, c_db, client = chef_client
    core_conn = database.get_connection(core_db)
    try:
        # 1. Fast-lane routes Chef LLM to loaded local model first instead of gemini-4-carbon
        database.save_core_settings(
            core_conn,
            {
                "gemini_api_key": "fake-key",
                "gemini_model": "gemini-4-carbon",
                "local_llm_enabled": True,
                "local_llm_mode": "hybrid",
            },
        )
        local_calls = []
        cloud_calls = []

        def fake_local(conn_arg, prompt, **kw):
            local_calls.append(prompt)
            return {"suggestions": [{"title": "Local Speed Chicken", "tagline": "Crisp & fast", "cuisine": "French", "est_minutes": 25, "est_calories": 480, "gear_used": ["Cast Iron Skillet"], "missing_ingredients": [], "why_it_works": "Rendered crisp"}]}, "gemma4:e4b"

        def fake_cloud(api_key, prompt, **kw):
            cloud_calls.append((kw.get("model"), kw.get("thinking_level")))
            return {"suggestions": [{"title": "Cloud Flash Duck", "tagline": "Minimal think", "cuisine": "French", "est_minutes": 30, "est_calories": 550, "gear_used": ["Cast Iron Skillet"], "missing_ingredients": [], "why_it_works": "Fast"}]}

        monkeypatch.setattr(ai_chef, "call_local_loaded_json", fake_local)
        monkeypatch.setattr(ai_chef, "call_gemini_json", fake_cloud)

        r_fast = client.post(
            "/api/chef/tonight",
            json={"ingredients": ["chicken thighs"], "skip_vault": True, "include_ai": True},
        )
        assert r_fast.status_code == 200, r_fast.text
        fb = r_fast.json()
        assert fb["vault_matches"] == []
        assert fb["searched_count"] == 0
        assert fb["model_used"] == "gemma4:e4b"
        assert len(local_calls) == 1
        assert len(cloud_calls) == 0

        # When local LLM is disabled, fast_lane uses DEFAULT_GEMINI_MODEL + thinking_level="minimal"
        database.save_core_settings(core_conn, {"local_llm_enabled": False})
        r_cloud_fast = client.post(
            "/api/chef/tonight",
            json={"ingredients": ["duck"], "skip_vault": True, "include_ai": True},
        )
        assert r_cloud_fast.status_code == 200, r_cloud_fast.text
        assert cloud_calls[0] == (ai_chef.DEFAULT_GEMINI_MODEL, "minimal")
    finally:
        core_conn.close()

    # 2. Priority selection puts Cookbook/Favorite/Meal Plan ahead of Editorial ahead of general Library
    conn = chef_db.get_chef_connection(c_db)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        for idx, (title_v, stype, sdom) in enumerate(
            [
                ("General Library Pasta", "github", "allrecipes.com"),
                ("Serious Eats Pork Chop", "github", "seriouseats.com"),
            ],
            1,
        ):
            conn.execute(
                """
                INSERT INTO chef_recipes (
                    title, subtitle, description, cuisine, category, servings,
                    prep_minutes, cook_minutes, ingredients_json, steps_json,
                    tags_json, equipment_json, source_type, source_url, source_domain,
                    image_url, notes, favorite, cook_count, created_at, updated_at
                ) VALUES (?, '', '', 'American', 'Dinner', 4, 10, 20, '[]', '[]', '[]', '[]', ?, '', ?, '', '', 0, 0, ?, ?)
                """,
                (title_v, stype, sdom, now_iso, now_iso),
            )
        conn.commit()
        se_id = int(conn.execute("SELECT id FROM chef_recipes WHERE title = 'Serious Eats Pork Chop'").fetchone()[0])
        gen_id = int(conn.execute("SELECT id FROM chef_recipes WHERE title = 'General Library Pasta'").fetchone()[0])

        cands = photo_painter.select_priority_photo_candidates(conn, tier="priority", limit=10)
        # Starter seed recipes (1..4) are cookbook priority -> appear before Serious Eats (editorial) -> before Allrecipes (general)
        assert cands.index(1) < cands.index(se_id) < cands.index(gen_id)

        # 3. Mock _render_flux_pil_image to run local batch painter -> writes WebP + updates image_url + status
        monkeypatch.setattr(photo_painter, "_render_flux_pil_image", lambda prompt: Image.new("RGB", (64, 64), color=(180, 90, 30)))
        monkeypatch.setattr(photo_painter, "unload_flux_pipeline", lambda: None)

        batch_res = photo_painter.run_local_flux_photo_batch(conn, limit=3, tier="cookbook", respect_contention=False)
        assert batch_res["completed"] == 3
        assert batch_res["failed"] == 0
        assert batch_res["avg_sec_per_image"] > 0

        rec1 = chef_db.get_recipe(conn, 1)
        assert rec1 is not None and rec1["image_url"].endswith(".webp")
        fname1 = rec1["image_url"].rsplit("/", 1)[-1]
        assert (chef_db.CHEF_MEDIA_DIR / fname1).exists()
        r_media = client.get(rec1["image_url"])
        assert r_media.status_code == 200
        assert r_media.headers["content-type"].startswith("image/webp")

        r_stat = client.get("/api/chef/photos/status")
        assert r_stat.status_code == 200, r_stat.text
        st_body = r_stat.json()
        assert st_body["total_with_photos_count"] >= 3
        assert st_body["completed"] == 3
        assert st_body["scheduled_batch_size"] == 24
        assert st_body["gpu_batch_size"] == 2

        # 4. Fatal gated-repo / auth errors abort immediately on attempt #1 and surface in scheduler telemetry
        render_attempts = []

        def fake_gated_error(_prompt):
            render_attempts.append(1)
            raise RuntimeError(
                "403 Client Error: Cannot access gated repo for url "
                "https://huggingface.co/black-forest-labs/FLUX.1-schnell/resolve/main/model_index.json"
            )

        monkeypatch.setattr(photo_painter, "_render_flux_pil_image", fake_gated_error)
        err_res = photo_painter.run_local_flux_photo_batch(conn, limit=3, tier="priority", respect_contention=False)
        assert len(render_attempts) == 1
        assert err_res["failed"] == 1
        assert err_res["completed"] == 0
        assert "huggingface.co/black-forest-labs/FLUX.1-schnell" in err_res["error"]

        job_conn = database.get_connection(core_db)
        try:
            database.save_core_settings(job_conn, {"local_llm_enabled": True})
            job_res = scheduler.execute_job_sync("chef_local_photo_painter", manual=True, conn_override=job_conn)
            assert job_res["status"] == "error"
            assert job_res["telemetry"]["last_status"] == "error"
            assert "gated" in job_res["telemetry"]["last_error"].lower()
        finally:
            job_conn.close()
    finally:
        conn.close()


def test_chef_two_phase_gpu_pinned_batch_oom_fallback_and_scheduler_batch_size(chef_client, monkeypatch):
    import contextlib
    import sys
    from types import SimpleNamespace
    import numpy as np
    from app.apps.chef import photo_painter
    from app.core import scheduler

    class _FakeTensor:
        def __init__(self, arr: np.ndarray):
            self.arr = arr

        @property
        def shape(self):
            return self.arr.shape

        def __getitem__(self, item):
            return _FakeTensor(self.arr[item])

        def to(self, _dev):
            return self

    fake_torch = SimpleNamespace(
        device=lambda s: str(s),
        cuda=SimpleNamespace(is_available=lambda: True),
        inference_mode=contextlib.nullcontext,
        ones=lambda shape: _FakeTensor(np.ones(shape, dtype=np.float32)),
        zeros=lambda shape: _FakeTensor(np.zeros(shape, dtype=np.float32)),
        cat=lambda seq, dim=0: _FakeTensor(np.concatenate([x.arr for x in seq], axis=dim)),
    )
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    torch = fake_torch

    core_db, c_db, client = chef_client
    moves = []
    encode_calls = []
    call_batches = []
    raised_oom = {"done": False}

    class _FakeMod:
        def __init__(self, tag):
            self.tag = tag
            self.device = torch.device("cpu")

        def to(self, dev):
            moves.append((self.tag, str(dev)))
            return self

    class _FakeFluxPipe:
        def __init__(self):
            self.text_encoder = _FakeMod("text_encoder")
            self.text_encoder_2 = _FakeMod("text_encoder_2")
            self.transformer = _FakeMod("transformer")
            self.vae = _FakeMod("vae")
            self.device = torch.device("cpu")

        def encode_prompt(self, prompt, prompt_2=None, device=None, max_sequence_length=256):
            encode_calls.append(list(prompt))
            bs = len(prompt)
            return torch.ones((bs, 4, 8)), torch.ones((bs, 8)), torch.zeros((4, 3))

        def enable_model_cpu_offload(self):
            moves.append(("offload", "enabled"))

        def __call__(self, prompt_embeds=None, pooled_prompt_embeds=None, width=896, height=512, **kw):
            assert width == photo_painter.FLUX_IMAGE_WIDTH
            assert height == photo_painter.FLUX_IMAGE_HEIGHT
            bs = int(prompt_embeds.shape[0])
            call_batches.append(bs)
            if bs > 1 and not raised_oom["done"]:
                raised_oom["done"] = True
                raise RuntimeError("CUDA out of memory. Tried to allocate 2.00 GiB")
            return SimpleNamespace(
                images=[Image.new("RGB", (64, 64), color=(140, 95, 45)) for _ in range(bs)]
            )

    fake_pipe = _FakeFluxPipe()
    monkeypatch.setattr(photo_painter, "_get_free_vram_gb", lambda: 29.5)
    monkeypatch.setattr(photo_painter, "_load_raw_flux_pipeline", lambda **kw: fake_pipe)
    monkeypatch.setattr(photo_painter, "_clear_cuda_cache", lambda: None)

    conn = chef_db.get_chef_connection(c_db)
    core_conn = database.get_connection(core_db)
    try:
        conn.execute("UPDATE chef_recipes SET image_url = '' WHERE id IN (1, 2, 3)")
        conn.commit()
        database.save_core_settings(
            core_conn,
            {
                "local_llm_enabled": True,
                "chef_flux_batch_size": 3,
                "chef_flux_gpu_batch_size": 2,
            },
        )
        res = scheduler.execute_job_sync("chef_local_photo_painter", manual=True, conn_override=core_conn)
        assert res["status"] == "ok", res
        assert "Painted 3/3 dish photo(s)" in res["telemetry"]["last_summary"]
        assert "s/img)" in res["telemetry"]["last_summary"]

        assert len(encode_calls) == 1 and len(encode_calls[0]) == 3
        assert fake_pipe.text_encoder is None and fake_pipe.text_encoder_2 is None
        assert ("transformer", "cuda") in moves
        assert ("vae", "cuda") in moves
        assert call_batches == [2, 1, 1, 1]

        st = client.get("/api/chef/photos/status").json()
        assert st["execution_mode"] == "gpu_pinned"
        assert st["scheduled_batch_size"] == 3
        assert st["gpu_batch_size"] == 2
        assert st["completed"] == 3
    finally:
        core_conn.close()
        conn.close()


def test_chef_flux_4bit_gpu_pinned_skips_quantized_to_moves(chef_client, monkeypatch):
    import contextlib
    import sys
    from types import SimpleNamespace
    import numpy as np
    from app.apps.chef import photo_painter

    class _FakeTensor:
        def __init__(self, arr: np.ndarray):
            self.arr = arr

        @property
        def shape(self):
            return self.arr.shape

        def __getitem__(self, item):
            return _FakeTensor(self.arr[item])

        def to(self, _dev):
            return self

    fake_torch = SimpleNamespace(
        device=lambda s: str(s),
        cuda=SimpleNamespace(is_available=lambda: True),
        inference_mode=contextlib.nullcontext,
        cat=lambda seq, dim=0: _FakeTensor(np.concatenate([x.arr for x in seq], axis=dim)),
    )
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    _, c_db, _ = chef_client
    moves = []

    class _QuantMod:
        def __init__(self, tag):
            self.tag = tag
            self.device = "cuda"

        def to(self, dev):
            raise AssertionError(f"Must not call .to({dev}) on 4-bit quantized module {self.tag}")

    class _SmallMod:
        def __init__(self, tag):
            self.tag = tag
            self.device = "cuda"

        def to(self, dev):
            moves.append((self.tag, str(dev)))
            return self

    class _Fake4BitPipe:
        def __init__(self):
            self._credenza_4bit = True
            self.text_encoder = _SmallMod("text_encoder")
            self.text_encoder_2 = _QuantMod("text_encoder_2")
            self.transformer = _QuantMod("transformer")
            self.vae = _SmallMod("vae")
            self.device = "cuda"

        def encode_prompt(self, prompt, prompt_2=None, device=None, max_sequence_length=256):
            bs = len(prompt)
            return _FakeTensor(np.ones((bs, 4, 8), dtype=np.float32)), _FakeTensor(np.ones((bs, 8), dtype=np.float32)), None

        def enable_model_cpu_offload(self):
            raise AssertionError("Must not enable CPU offload for 4-bit GPU-pinned pipeline")

        def __call__(self, prompt_embeds=None, pooled_prompt_embeds=None, width=896, height=512, **kw):
            bs = int(prompt_embeds.shape[0])
            return SimpleNamespace(
                images=[Image.new("RGB", (64, 64), color=(140, 95, 45)) for _ in range(bs)]
            )

    fake_pipe = _Fake4BitPipe()
    monkeypatch.setattr(photo_painter, "_get_free_vram_gb", lambda: 22.0)
    monkeypatch.setattr(photo_painter, "_load_raw_flux_pipeline", lambda **kw: fake_pipe)
    monkeypatch.setattr(photo_painter, "_clear_cuda_cache", lambda: None)

    conn = chef_db.get_chef_connection(c_db)
    try:
        conn.execute("UPDATE chef_recipes SET image_url = '' WHERE id IN (1, 2)")
        conn.commit()
        res = photo_painter.run_local_flux_photo_batch(
            conn, limit=2, tier="priority", gpu_batch_size=2, respect_contention=False
        )
        assert res["completed"] == 2
        assert res["failed"] == 0
        assert res["execution_mode"] == "gpu_pinned_4bit"
        assert fake_pipe.text_encoder is None and fake_pipe.text_encoder_2 is None
        assert ("text_encoder", "cpu") in moves
    finally:
        conn.close()


def test_chef_cuisine_backfill_placeholder_cleanup_and_orphan_media_pruning(chef_client):
    import os
    import time
    from app.apps.chef import nutrition_engine

    _core_db, c_db, client = chef_client

    # 1. Word-boundary safety & multi-tier cuisine classifier
    assert nutrition_engine.normalize_cuisine("", "Medal Winning Banana Photo Cake") == ""
    assert nutrition_engine.normalize_cuisine("", "Air Fryer Italian Sausage") == "Italian"
    assert nutrition_engine.normalize_cuisine("", "Classic Beef Kabobs") == "Middle Eastern"
    assert (
        nutrition_engine.normalize_cuisine(
            "",
            "Weeknight Skillet",
            ingredients=[{"item": "gochujang"}, {"item": "scallions"}],
        )
        == "Korean"
    )
    assert (
        nutrition_engine.normalize_cuisine(
            "",
            "Simple Soup",
            ingredients=[{"item": "parmigiano-reggiano"}, {"item": "pancetta"}, {"item": "orzo"}],
        )
        == "Italian"
    )
    assert (
        nutrition_engine.normalize_cuisine(
            "",
            "Avocado Grapefruit Salad",
            ingredients=[{"item": "lemon juice"}, {"item": "olive oil"}],
        )
        == ""
    )
    assert nutrition_engine.normalize_cuisine("", "Christmas Roast", source_domain="bbcgoodfood.com") == "British"
    assert nutrition_engine.normalize_cuisine("american_region", "Weeknight Roast", ["skillet"]) == "American"
    assert nutrition_engine.normalize_cuisine("european", "Baked Fish", ["seafood"]) == "European"

    # 2. Placeholder URL cleanup on ingestion/creation and live enrichment
    assert ingest._extract_image_url("https://www.allrecipes.com/img/misc/og-default.png") == ""
    r_created = client.post(
        "/api/chef/recipes",
        json={
            "title": "Allrecipes Placeholders Chicken",
            "cuisine": "",
            "category": "Dinner",
            "image_url": "https://www.allrecipes.com/img/misc/og-default.png",
            "ingredients": [{"item": "gochujang"}, {"item": "chicken thighs"}],
            "steps": [{"step_num": 1, "instruction": "Sear until glazed."}],
        },
    )
    assert r_created.status_code == 200, r_created.text
    created_data = r_created.json()
    assert created_data["image_url"] == ""
    assert created_data["cuisine"] == "Korean"

    conn = chef_db.get_chef_connection(c_db)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO chef_recipes (
                title, subtitle, description, cuisine, category, servings,
                prep_minutes, cook_minutes, ingredients_json, steps_json,
                tags_json, equipment_json, calories, protein_g, carbs_g, fat_g,
                source_type, source_url, source_domain, image_url, notes, favorite, rating,
                cook_count, last_cooked_at, created_at, updated_at
            ) VALUES (?, '', '', '', 'Dinner', 4, 10, 20, ?, ?, '[]', '[]', NULL, NULL, NULL, NULL,
                      'github', 'https://www.allrecipes.com/recipe/999/test/', 'allrecipes.com',
                      'https://www.allrecipes.com/img/misc/og-default.png', '', 0, NULL, 0, NULL, ?, ?)
            """,
            (
                "Simple Soup",
                json.dumps([{"item": "parmigiano-reggiano"}, {"item": "pancetta"}, {"item": "orzo"}]),
                json.dumps([{"step_num": 1, "instruction": "Simmer 10 minutes."}]),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()

        # Verify stats exclude og-default even before enrichment runs
        stats_before = client.get("/api/chef/library/stats").json()
        assert stats_before["with_image_count"] == 0

        r_enr = client.post(
            "/api/chef/library/enrich",
            json={"compute_nutrition": False, "normalize_taxonomy": True, "deduplicate": False, "rebuild_index": True},
        )
        assert r_enr.status_code == 200, r_enr.text
        enr = r_enr.json()
        assert enr["placeholders_cleared"] >= 1

        row_check = conn.execute(
            "SELECT cuisine, image_url FROM chef_recipes WHERE title = 'Simple Soup'"
        ).fetchone()
        assert row_check is not None
        assert row_check["cuisine"] == "Italian"
        assert row_check["image_url"] == ""

        # 3. Orphan media cleanup via update/delete and prune endpoint
        media_dir = chef_db.CHEF_MEDIA_DIR
        media_dir.mkdir(parents=True, exist_ok=True)
        rid = created_data["id"]

        old_local_name = f"recipe_{rid}_old123.webp"
        new_local_name = f"recipe_{rid}_new456.webp"
        log_local_name = f"cooklog_{rid}_kept.jpg"
        stale_orphan_name = "orphan_stale.webp"
        fresh_orphan_name = "orphan_fresh.webp"

        for fname in (old_local_name, new_local_name, log_local_name, stale_orphan_name, fresh_orphan_name):
            (media_dir / fname).write_bytes(b"fake-img-bytes")

        stale_ts = time.time() - 600.0
        os.utime(media_dir / stale_orphan_name, (stale_ts, stale_ts))

        chef_db.update_recipe(conn, rid, {"image_url": f"/api/chef/media/{old_local_name}"})
        assert (media_dir / old_local_name).exists()

        # Replacing local image removes superseded file
        chef_db.update_recipe(conn, rid, {"image_url": f"/api/chef/media/{new_local_name}"})
        assert not (media_dir / old_local_name).exists()
        assert (media_dir / new_local_name).exists()

        # Reference cook log photo so prune must preserve it
        chef_db.add_cook_log(conn, rid, rating=5, notes="Great!", photo_url=f"/api/chef/media/{log_local_name}")

        dry = client.post("/api/chef/media/prune?dry_run=true").json()
        assert dry["pruned_count"] == 1
        assert dry["pruned_files"] == [stale_orphan_name]
        assert (media_dir / stale_orphan_name).exists()

        pruned = client.post("/api/chef/media/prune").json()
        assert pruned["pruned_count"] == 1
        assert pruned["pruned_files"] == [stale_orphan_name]
        assert not (media_dir / stale_orphan_name).exists()
        assert (media_dir / fresh_orphan_name).exists()
        assert (media_dir / new_local_name).exists()
        assert (media_dir / log_local_name).exists()

        # Deleting recipe removes its local media file
        assert chef_db.delete_recipe(conn, rid) is True
        assert not (media_dir / new_local_name).exists()
    finally:
        conn.close()


def test_chef_kitchen_school_videos_guides_reference_and_recipe_video(chef_client, monkeypatch):
    from app.apps.chef import school
    from app.apps.stocks import youtube as stocks_yt

    _, c_db, client = chef_client
    school.invalidate_chef_video_cache()

    # 1. Seed counts: 12 culinary YouTube channels & 16 guides + idempotency
    conn = chef_db.get_chef_connection(c_db)
    try:
        ch_count = conn.execute("SELECT COUNT(*) FROM chef_youtube_channels").fetchone()[0]
        g_count = conn.execute("SELECT COUNT(*) FROM chef_guides").fetchone()[0]
        assert ch_count == 12
        assert g_count == 16
        chef_db.init_chef_db(c_db)
        assert conn.execute("SELECT COUNT(*) FROM chef_youtube_channels").fetchone()[0] == 12
        assert conn.execute("SELECT COUNT(*) FROM chef_guides").fetchone()[0] == 16
    finally:
        conn.close()

    # 2. Kitchen reference charts non-empty
    r_ref = client.get("/api/chef/school/reference")
    assert r_ref.status_code == 200
    ref = r_ref.json()
    for key in ("temperatures", "substitutions", "ratios", "conversions", "rescues"):
        assert len(ref[key]) > 0

    # 3. Channel add/delete & self-healing RSS feed on stale channel ID
    monkeypatch.setattr(
        stocks_yt,
        "resolve_youtube_channel",
        lambda raw: (
            "UCaaaaaaaaaaaaaaaaaaaaaa" if "newchef" in raw.lower() else "UChealed1234567890123456",
            "Healed Culinary Creator" if "helen" in raw.lower() else "New Culinary Creator",
            "@helenrennie" if "helen" in raw.lower() else "@newchef",
        ),
    )

    r_add = client.post(
        "/api/chef/school/channels",
        json={"channel_input": "@newchef", "style": "French"},
    )
    assert r_add.status_code == 200, r_add.text
    assert r_add.json()["channel_id"] == "UCaaaaaaaaaaaaaaaaaaaaaa"

    r_del = client.delete("/api/chef/school/channels/UCaaaaaaaaaaaaaaaaaaaaaa")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] == "UCaaaaaaaaaaaaaaaaaaaaaa"

    atom_template = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">
      <entry>
        <yt:videoId>{vid}</yt:videoId>
        <title>Perfect {tag} Pan Sauce</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v={vid}" />
        <published>2026-12-01T12:00:00Z</published>
        <media:group>
          <media:description>Deglaze the skillet cleanly.</media:description>
        </media:group>
      </entry>
    </feed>"""

    class _MockResp:
        def __init__(self, status_code: int, text: str = ""):
            self.status_code = status_code
            self.text = text

    def _mock_requests_get(url, *args, **kwargs):
        if "UCdTLhjAGVI_XDAuXrobtI6Q" in url:
            return _MockResp(404, "")
        if "UChealed1234567890123456" in url:
            return _MockResp(200, atom_template.format(vid="HealVid1234", tag="Healed"))
        if "UCqqJQ_cXSat0KIAVfIfKkVA" in url:
            return _MockResp(200, atom_template.format(vid="KenjiVid123", tag="Kenji"))
        return _MockResp(200, '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>')

    monkeypatch.setattr(school.requests, "get", _mock_requests_get)
    r_feed = client.get("/api/chef/school/videos?force_refresh=true")
    assert r_feed.status_code == 200, r_feed.text
    feed = r_feed.json()
    vids_returned = {v["video_id"] for v in feed["videos"]}
    assert "HealVid1234" in vids_returned
    assert "KenjiVid123" in vids_returned
    healed_ch_ids = {c["channel_id"] for c in feed["channels"]}
    assert "UChealed1234567890123456" in healed_ch_ids
    assert "UCdTLhjAGVI_XDAuXrobtI6Q" not in healed_ch_ids

    # 4. Bookmark save, saved_only filter, and delete
    monkeypatch.setattr(
        stocks_yt,
        "_fetch_video_oembed",
        lambda vid: {
            "title": f"Video {vid}",
            "channel_name": "Test Kitchen",
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        },
    )
    r_save = client.post(
        "/api/chef/school/videos/save",
        json={"video_url": "https://youtu.be/dQw4w9WgXcQ", "style": "Italian"},
    )
    assert r_save.status_code == 200, r_save.text
    assert r_save.json()["video_id"] == "dQw4w9WgXcQ"
    assert r_save.json()["is_saved"] is True

    r_saved_feed = client.get("/api/chef/school/videos?saved_only=true")
    assert r_saved_feed.status_code == 200
    assert [v["video_id"] for v in r_saved_feed.json()["videos"]] == ["dQw4w9WgXcQ"]

    assert client.delete("/api/chef/school/videos/save/dQw4w9WgXcQ").status_code == 200
    assert client.get("/api/chef/school/videos?saved_only=true").json()["videos"] == []

    # 5. 1-click extract recipe from video with step timestamps
    monkeypatch.setattr(
        ingest,
        "_fetch_timestamped_transcript_text",
        lambda vid: "[00:00] Sear chicken thighs. [01:30] Deglaze pan with white wine.",
    )
    monkeypatch.setattr(
        ingest,
        "_call_chef_llm_json",
        lambda core_conn, prompt, **kwargs: (
            {
                "title": "YouTube Pan-Roasted Chicken",
                "subtitle": "Crispy thighs & pan sauce",
                "cuisine": "French",
                "category": "Dinner",
                "servings": 4,
                "prep_minutes": 10,
                "cook_minutes": 25,
                "ingredients": [
                    {"amount": 2, "unit": "lb", "item": "chicken thighs", "aisle": "Meat & Seafood"},
                    {"amount": 0.5, "unit": "cup", "item": "dry white wine", "aisle": "Pantry & Dry Goods"},
                ],
                "steps": [
                    {"step_num": 1, "instruction": "Sear skin-side down 6 minutes.", "duration_sec": 360, "video_timestamp_sec": 12},
                    {"step_num": 2, "instruction": "Deglaze pan with white wine for 2 minutes.", "duration_sec": 120, "video_timestamp_sec": 90},
                ],
            },
            "mock-model",
        ),
    )

    r_ext = client.post(
        "/api/chef/school/videos/extract-recipe",
        json={"video_url": "https://www.youtube.com/watch?v=KenjiVid123", "auto_save": True, "style": "Technique & Science"},
    )
    assert r_ext.status_code == 200, r_ext.text
    ext = r_ext.json()
    saved_rec = ext["recipe"]
    assert saved_rec is not None
    assert saved_rec["video_url"] == "https://www.youtube.com/watch?v=KenjiVid123"
    assert saved_rec["steps"][1]["video_timestamp_sec"] == 90

    r_feed2 = client.get("/api/chef/school/videos")
    kenji_items = [v for v in r_feed2.json()["videos"] if v["video_id"] == "KenjiVid123"]
    assert len(kenji_items) == 1
    assert kenji_items[0]["linked_recipe_id"] == saved_rec["id"]

    # 6. Guide CRUD + pinning YouTube video + AI generation
    r_g_create = client.post(
        "/api/chef/school/guides",
        json={
            "title": "Pan-Sealing Scallops",
            "track": "Heat & Methods",
            "summary": "Dry surface + smoking oil equals caramel crust.",
            "why_it_works": "Steam prevents browning above 212F.",
            "steps": [{"step_num": 1, "title": "Pat Dry", "detail": "Press between paper towels.", "sensory_cue": "Dry sheen"}],
            "mistakes": [{"mistake": "Wet scallops", "fix": "Dry twice before salting."}],
            "keywords": ["scallops", "caramel crust"],
        },
    )
    assert r_g_create.status_code == 200, r_g_create.text
    gid = r_g_create.json()["id"]

    r_g_upd = client.put(
        f"/api/chef/school/guides/{gid}",
        json={"video_url": "https://youtu.be/Scallop1234", "favorite": True},
    )
    assert r_g_upd.status_code == 200, r_g_upd.text
    assert r_g_upd.json()["video_url"] == "https://www.youtube.com/watch?v=Scallop1234"
    assert r_g_upd.json()["favorite"] is True

    monkeypatch.setattr(
        school,
        "_call_chef_llm_json",
        lambda core_conn, prompt, **kwargs: (
            {
                "title": "Classic French Omelette",
                "track": "Heat & Methods",
                "difficulty": "Intermediate",
                "read_minutes": 4,
                "summary": "Pale-gold curds with zero browning.",
                "why_it_works": "Constant agitation keeps egg curds microscopic.",
                "steps": [{"step_num": 1, "title": "Beat Smooth", "detail": "Whisk eggs with salt until zero streaks.", "sensory_cue": "Even yellow ribbon"}],
                "mistakes": [{"mistake": "Too hot pan", "fix": "Keep over medium-low heat."}],
                "keywords": ["french omelette", "omelette"],
            },
            "mock-model",
        ),
    )
    r_g_ai = client.post(
        "/api/chef/school/guides/generate",
        json={"topic": "Classic French Omelette", "track": "Heat & Methods"},
    )
    assert r_g_ai.status_code == 200, r_g_ai.text
    assert r_g_ai.json()["title"] == "Classic French Omelette"
    assert r_g_ai.json()["is_custom"] is True

    assert client.delete(f"/api/chef/school/guides/{gid}").status_code == 200
    assert client.delete(f"/api/chef/school/guides/{r_g_ai.json()['id']}").status_code == 200

    # 7. Attach, validate & clear recipe video_url
    rid = saved_rec["id"]
    r_bad_vid = client.put(f"/api/chef/recipes/{rid}", json={"video_url": "https://example.com/not-youtube"})
    assert r_bad_vid.status_code == 400

    r_new_vid = client.put(f"/api/chef/recipes/{rid}", json={"video_url": "https://youtu.be/NewClip9876"})
    assert r_new_vid.status_code == 200
    assert r_new_vid.json()["video_url"] == "https://www.youtube.com/watch?v=NewClip9876"

    r_clr_vid = client.put(f"/api/chef/recipes/{rid}", json={"video_url": ""})
    assert r_clr_vid.status_code == 200
    # Note: cleared video_url on a youtube-sourced recipe stays empty when video_url column is empty ONLY if source_type != youtube,
    # or check raw DB column was cleared:
    conn2 = chef_db.get_chef_connection(c_db)
    try:
        raw_v = conn2.execute("SELECT video_url FROM chef_recipes WHERE id = ?", (rid,)).fetchone()["video_url"]
        assert raw_v == ""

        # 8. Cold-start persistence in chef_settings & invalidation on channel add/delete
        cached_row = conn2.execute(
            "SELECT value FROM chef_settings WHERE key = ?",
            (school._CHEF_VIDEO_DB_CACHE_KEY,),
        ).fetchone()
        assert cached_row is not None and len(cached_row["value"]) > 10
    finally:
        conn2.close()

    # Clear in-memory cache and simulate offline/blocked requests.get — must still hydrate from SQLite
    school.invalidate_chef_video_cache()
    monkeypatch.setattr(school.requests, "get", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Should hydrate from SQLite cache without HTTP fetch")))
    r_cold = client.get("/api/chef/school/videos")
    assert r_cold.status_code == 200
    assert "KenjiVid123" in {v["video_id"] for v in r_cold.json()["videos"]}

    # Channel add clears both in-memory and SQLite persisted feed cache
    assert client.post("/api/chef/school/channels", json={"channel_input": "@newchef2", "style": "Italian"}).status_code == 200
    conn3 = chef_db.get_chef_connection(c_db)
    try:
        cleared_row = conn3.execute(
            "SELECT value FROM chef_settings WHERE key = ?",
            (school._CHEF_VIDEO_DB_CACHE_KEY,),
        ).fetchone()
        assert cleared_row is None
    finally:
        conn3.close()


def test_chef_pantry_crud_grocery_transfer_and_tonight_matching(chef_client):
    from datetime import date, timedelta
    from app.apps.chef import search_engine

    _, c_db, client = chef_client

    # 1. Create Pantry item expiring soon (2 days) & an expired item
    soon_date = (date.today() + timedelta(days=2)).isoformat()
    old_date = (date.today() - timedelta(days=1)).isoformat()

    r_p1 = client.post(
        "/api/chef/pantry",
        json={"item_name": "white miso paste", "amount": 1, "unit": "tub", "location": "Fridge", "expires_on": soon_date},
    )
    assert r_p1.status_code == 200, r_p1.text
    p1 = r_p1.json()
    assert p1["expiry_status"] == "soon"

    # Restocking same item + unit + location merges amount instead of duplicating
    r_p1_merge = client.post(
        "/api/chef/pantry",
        json={"item_name": "white miso paste", "amount": 2, "unit": "tub", "location": "Fridge"},
    )
    assert r_p1_merge.status_code == 200
    assert r_p1_merge.json()["amount"] == 3.0

    r_p2 = client.post(
        "/api/chef/pantry",
        json={"item_name": "baby spinach", "location": "Fridge", "expires_on": old_date},
    )
    assert r_p2.status_code == 200
    assert r_p2.json()["expiry_status"] == "expired"

    # Overview reflects live pantry_count and expiring_soon_count
    ov = client.get("/api/chef/overview").json()
    assert ov["pantry_count"] == 2
    assert ov["expiring_soon_count"] == 2

    # Filtering by expiring_within_days works
    r_exp = client.get("/api/chef/pantry?expiring_within_days=3")
    assert r_exp.status_code == 200
    assert len(r_exp.json()) == 2

    # Update & Delete
    r_upd = client.put(f"/api/chef/pantry/{p1['id']}", json={"location": "Pantry", "notes": "Sealed"})
    assert r_upd.status_code == 200
    assert r_upd.json()["location"] == "Pantry"
    assert client.delete(f"/api/chef/pantry/{p1['id']}").status_code == 200

    # 2. Add groceries, check off one, and Stock to Pantry
    g1 = client.post("/api/chef/groceries", json={"item_name": "salmon fillets", "amount": 2, "unit": "lb"}).json()
    g2 = client.post("/api/chef/groceries", json={"item_name": "fresh parsley", "amount": 1, "unit": "bunch"}).json()
    client.put(f"/api/chef/groceries/{g1['id']}", json={"checked": True})

    r_move = client.post("/api/chef/groceries/move-to-pantry")
    assert r_move.status_code == 200, r_move.text
    moved = r_move.json()
    assert moved["moved_count"] == 1
    assert [it["id"] for it in moved["grocery_items"]] == [g2["id"]]
    salmon_pantry = next(it for it in moved["pantry_items"] if "salmon" in it["item_name"].lower())
    assert salmon_pantry["location"] == "Fridge"
    assert salmon_pantry["expires_on"] != ""

    # 3. Tonight matching automatically credits live chef_pantry_items when use_pantry=True
    conn = chef_db.get_chef_connection(c_db)
    try:
        chef_db.add_or_merge_pantry_item(conn, item_name="broccolini")
        chef_db.add_or_merge_pantry_item(conn, item_name="honey")
        chef_db.add_or_merge_pantry_item(conn, item_name="white miso paste")
        matched = search_engine.match_vault_recipes_indexed(
            conn,
            ingredients=["salmon fillets"],
            use_pantry=True,
            limit=5,
        )
        assert len(matched["matches"]) > 0
        miso_match = next(
            (m for m in matched["matches"] if "Miso" in m["recipe"]["title"]),
            matched["matches"][0],
        )
        assert any("broccolini" in x.lower() for x in miso_match["pantry_matched"])
    finally:
        conn.close()


def test_chef_cook_deduct_pantry_closed_loop(chef_client):
    _, c_db, client = chef_client

    rec = client.post(
        "/api/chef/recipes",
        json={
            "title": "Seared Skirt Steak & Spinach",
            "cuisine": "American",
            "category": "Dinner",
            "servings": 2,
            "ingredients": [
                {"item": "skirt steak", "amount": 1.0, "unit": "lb", "prep": ""},
                {"item": "baby spinach", "amount": 4.0, "unit": "oz", "prep": "washed"},
                {"item": "kosher salt", "amount": 1.0, "unit": "tsp", "prep": ""},
            ],
            "steps": [{"step_num": 1, "instruction": "Sear steak and wilt spinach."}],
        },
    ).json()

    # Stock pantry: 2.5 lb skirt steak (partial deduct -> 1.5), 4 oz baby spinach (fully used -> removed), kosher salt (different unit tsp vs jar -> preserved? exact match w/ tsp deducts or keep unit bottle!)
    p1 = client.post("/api/chef/pantry", json={"item_name": "skirt steak", "amount": 2.5, "unit": "lb"}).json()
    p2 = client.post("/api/chef/pantry", json={"item_name": "baby spinach", "amount": 4.0, "unit": "oz"}).json()
    p3 = client.post("/api/chef/pantry", json={"item_name": "kosher salt", "amount": 1.0, "unit": "jar"}).json()

    r_ded = client.post(
        f"/api/chef/recipes/{rec['id']}/cook-deduct",
        json={"servings": 2, "log_cook": True},
    )
    assert r_ded.status_code == 200, r_ded.text
    ded = r_ded.json()
    assert ded["cook_log_id"] is not None
    assert len(ded["updated_items"]) == 1
    assert ded["updated_items"][0]["id"] == p1["id"]
    assert ded["updated_items"][0]["new_amount"] == pytest.approx(1.5)
    assert any(r["id"] == p2["id"] for r in ded["removed_items"])

    pantry_after = client.get("/api/chef/pantry").json()
    by_id = {it["id"]: it for it in pantry_after}
    assert by_id[p1["id"]]["amount"] == pytest.approx(1.5)
    assert p2["id"] not in by_id
    assert p3["id"] in by_id
    rec_after = client.get(f"/api/chef/recipes/{rec['id']}").json()
    assert rec_after["cook_count"] == 1


def test_chef_dinner_hopper_workflow(chef_client, monkeypatch):
    _, _, client = chef_client

    # Seed recipes exist (IDs 1..4); mark recipe #3 favorite so rotation stays non-empty
    client.post("/api/chef/recipes/3/favorite")

    # 1. Create unpinned recipe-backed dinner, unpinned custom free-text dinner, and a pinned dinner
    h1 = client.post(
        "/api/chef/meal-plan",
        json={"plan_date": "", "recipe_id": 1, "servings": 2, "use_first": False},
    )
    assert h1.status_code == 200, h1.text
    e1 = h1.json()
    assert e1["plan_date"] == ""
    assert e1["status"] == "active"
    assert e1["use_first"] is False
    assert e1["groceries_synced_at"] is None

    h_custom = client.post(
        "/api/chef/meal-plan",
        json={"plan_date": "", "custom_title": "Leftover Pizza Night", "servings": 4},
    )
    assert h_custom.status_code == 200, h_custom.text
    e_custom = h_custom.json()
    assert e_custom["recipe_id"] is None
    assert e_custom["custom_title"] == "Leftover Pizza Night"

    h2 = client.post(
        "/api/chef/meal-plan",
        json={"plan_date": "2026-12-22", "recipe_id": 2, "servings": 4, "use_first": False},
    )
    assert h2.status_code == 200
    e2 = h2.json()

    # Neither recipe 1 nor recipe 2 nor custom should fail; check /hopper state & priority sorting
    hop1 = client.get("/api/chef/hopper").json()
    assert len(hop1["active"]) == 3
    assert hop1["unsynced_count"] == 2  # e1 and e2 (custom has no recipe)
    assert hop1["pinned_count"] == 1
    rotation_ids = {r["id"] for r in hop1["rotation"]}
    assert 1 not in rotation_ids
    assert 2 not in rotation_ids
    assert 3 in rotation_ids

    # Toggle use_first on e1 -> floats e1 to the very top
    client.put(f"/api/chef/meal-plan/{e1['id']}", json={"use_first": True})
    hop2 = client.get("/api/chef/hopper").json()
    assert hop2["active"][0]["id"] == e1["id"]
    assert hop2["active"][0]["use_first"] is True

    # 2. Smart incremental grocery sync
    sync1 = client.post("/api/chef/hopper/to-groceries", json={}).json()
    assert sync1["entries_synced"] == 2
    assert sync1["skipped_custom"] == 1
    assert sync1["skipped_already_synced"] == 0
    assert sync1["ingredients_added"] > 0

    hop_after_sync = client.get("/api/chef/hopper").json()
    assert hop_after_sync["unsynced_count"] == 0
    assert all(
        item["groceries_synced_at"] is not None
        for item in hop_after_sync["active"]
        if item["recipe_id"] is not None
    )

    # Repeat call skips already-synced dinners
    sync2 = client.post("/api/chef/hopper/to-groceries", json={}).json()
    assert sync2["entries_synced"] == 0
    assert sync2["skipped_already_synced"] == 2

    # Adding 1 new recipe dinner mid-week only pushes that 1 new dinner
    e3 = client.post(
        "/api/chef/meal-plan",
        json={"plan_date": "", "recipe_id": 3, "servings": 4},
    ).json()
    sync3 = client.post("/api/chef/hopper/to-groceries", json={}).json()
    assert sync3["entries_synced"] == 1
    assert sync3["skipped_already_synced"] == 2

    # Explicit per-card re-sync works even when already synced
    sync_one = client.post("/api/chef/hopper/to-groceries", json={"entry_ids": [e1["id"]]}).json()
    assert sync_one["entries_synced"] == 1

    # Pin & unpin date
    pinned = client.put(f"/api/chef/meal-plan/{e1['id']}", json={"plan_date": "2026-12-23"}).json()
    assert pinned["plan_date"] == "2026-12-23"
    unpinned = client.put(f"/api/chef/meal-plan/{e1['id']}", json={"plan_date": ""}).json()
    assert unpinned["plan_date"] == ""

    # 3. Mark cooked directly from Hopper
    r_cooked = client.post(f"/api/chef/hopper/{e1['id']}/cooked", json={"log_cook": True})
    assert r_cooked.status_code == 200
    assert r_cooked.json()["status"] == "cooked"
    assert r_cooked.json()["cooked_at"] is not None

    hop_after_cook = client.get("/api/chef/hopper").json()
    assert all(it["id"] != e1["id"] for it in hop_after_cook["active"])
    assert any(it["id"] == e1["id"] for it in hop_after_cook["cooked_recent"])

    # 4. Auto-complete active Hopper entries when logging cook / finishing Cook Mode
    client.post(f"/api/chef/recipes/{e2['recipe_id']}/logs", json={"rating": 5, "notes": "Great", "tweaks": ""})
    hop_after_log = client.get("/api/chef/hopper").json()
    assert all(it["id"] != e2["id"] for it in hop_after_log["active"])
    assert any(it["id"] == e2["id"] for it in hop_after_log["cooked_recent"])

    client.post(f"/api/chef/recipes/{e3['recipe_id']}/cook-deduct", json={"servings": 4, "log_cook": True})
    hop_after_deduct = client.get("/api/chef/hopper").json()
    assert all(it["id"] != e3["id"] for it in hop_after_deduct["active"])

    # 5. Re-add cooked entry back to Hopper cleanly (unpinned & unsynced)
    r_readd = client.post(f"/api/chef/hopper/{e1['id']}/readd")
    assert r_readd.status_code == 200, r_readd.text
    readded = r_readd.json()
    assert readded["id"] != e1["id"]
    assert readded["recipe_id"] == e1["recipe_id"]
    assert readded["status"] == "active"
    assert readded["plan_date"] == ""
    assert readded["groceries_synced_at"] is None
    assert readded["cooked_at"] is None

    # 6. Send Hopper lineup to Telegram via Metis
    sent_msgs = []
    monkeypatch.setattr(
        chef_router,
        "send_telegram_push",
        lambda core_conn, msg: (sent_msgs.append(msg) or {"ok": True}),
    )
    r_tg = client.post("/api/chef/hopper/send-telegram")
    assert r_tg.status_code == 200, r_tg.text
    tg_body = r_tg.json()
    assert tg_body["ok"] is True
    assert "Dinner Hopper" in tg_body["message"]
    assert "Leftover Pizza Night" in tg_body["message"]
    assert len(sent_msgs) == 1


def test_chef_pantry_barcode_lookup_cache_and_stock(chef_client, monkeypatch):
    _, _, client = chef_client

    http_calls = []

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.encoding = "utf-8"

        def json(self):
            return self._payload

    def fake_get(url, params=None, headers=None, timeout=8):
        http_calls.append((url, params))
        if "0041196010121.json" in url:
            return FakeResp(
                200,
                {
                    "status": 1,
                    "product": {
                        "product_name": "MINESTRONE",
                        "brands": "Progresso",
                        "quantity": "19oz",
                        "categories_tags": ["en:canned-foods", "en:soups"],
                        "image_front_small_url": "https://example.com/minestrone.jpg",
                    },
                },
            )
        if "upcitemdb" in url and (params or {}).get("upc") == "0038000138416":
            return FakeResp(
                200,
                {
                    "items": [
                        {
                            "title": "Pringles Original Potato Crisps 5.5 oz",
                            "brand": "Pringles",
                            "size": "5.5 oz",
                            "category": "Snacks",
                            "images": ["https://example.com/pringles.jpg"],
                        }
                    ]
                },
            )
        return FakeResp(200, {"status": 0, "items": []})

    monkeypatch.setattr(chef_barcode.requests, "get", fake_get)

    # 1. First lookup hits Open Food Facts -> cleans title, parses "19oz", infers Pantry, and caches
    r1 = client.get("/api/chef/pantry/barcode/0041196010121")
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    assert b1["found"] is True
    assert b1["cached"] is False
    assert b1["item_name"] == "Progresso Minestrone"
    assert b1["amount"] == pytest.approx(19.0)
    assert b1["unit"] == "oz"
    assert b1["location"] == "Pantry"
    assert b1["source"] == "openfoodfacts"
    assert len(http_calls) == 1

    # 2. Second lookup hits permanent SQLite cache with zero external HTTP calls
    r1_cached = client.get("/api/chef/pantry/barcode/0041196010121")
    assert r1_cached.status_code == 200
    assert r1_cached.json()["cached"] is True
    assert len(http_calls) == 1

    # 3. Open Food Facts miss -> UPCitemdb fallback
    r2 = client.get("/api/chef/pantry/barcode/0038000138416")
    assert r2.status_code == 200, r2.text
    b2 = r2.json()
    assert b2["found"] is True
    assert b2["source"] == "upcitemdb"
    assert "Pringles" in b2["item_name"]
    assert b2["amount"] == pytest.approx(5.5)
    assert b2["unit"] == "oz"

    # 4. Unknown barcode -> teaches cache on stock & merges repeated pantry stocks cleanly
    r_miss = client.get("/api/chef/pantry/barcode/999000111222")
    assert r_miss.status_code == 200
    assert r_miss.json()["found"] is False

    r_stock1 = client.post(
        "/api/chef/pantry/barcode/stock",
        json={
            "barcode": "999000111222",
            "item_name": "Rao's Marinara Sauce",
            "amount": 24,
            "unit": "oz",
            "location": "Pantry",
            "remember_barcode": True,
        },
    )
    assert r_stock1.status_code == 200, r_stock1.text
    assert r_stock1.json()["cached"] is True
    assert r_stock1.json()["pantry_item"]["amount"] == pytest.approx(24.0)

    # Stock again -> merges quantity in chef_pantry_items
    r_stock2 = client.post(
        "/api/chef/pantry/barcode/stock",
        json={
            "barcode": "999000111222",
            "item_name": "Rao's Marinara Sauce",
            "amount": 24,
            "unit": "oz",
            "location": "Pantry",
            "remember_barcode": True,
        },
    )
    assert r_stock2.status_code == 200
    assert r_stock2.json()["pantry_item"]["amount"] == pytest.approx(48.0)

    # Previously unknown barcode is now remembered in cache!
    r_remembered = client.get("/api/chef/pantry/barcode/999000111222")
    assert r_remembered.status_code == 200
    assert r_remembered.json()["found"] is True
    assert r_remembered.json()["cached"] is True
    assert r_remembered.json()["item_name"] == "Rao's Marinara Sauce"

    # 5. Server-side Vision LLM scan-photo fallback extracts barcode and resolves from cache/API
    monkeypatch.setattr(
        chef_barcode,
        "_call_chef_vision_json",
        lambda core_conn, prompt, jpeg_bytes: (
            {
                "barcode": "0041196010121",
                "item_name": "Progresso Minestrone",
                "brand": "Progresso",
                "quantity": "19 oz",
            },
            "local:gemma4:e4b",
        ),
    )
    r_photo = client.post(
        "/api/chef/pantry/barcode/scan-photo",
        files={"file": ("upc.jpg", _tiny_jpeg_bytes(), "image/jpeg")},
    )
    assert r_photo.status_code == 200, r_photo.text
    p_body = r_photo.json()
    assert p_body["found"] is True
    assert p_body["barcode"] == "0041196010121"
    assert p_body["item_name"] == "Progresso Minestrone"
    assert p_body["model_used"] == "local:gemma4:e4b"


def test_chef_pantry_nutrition_lookup_and_12_categories(chef_client, monkeypatch):
    from app.apps.chef import pantry_nutrition

    monkeypatch.setenv("CREDENZA_TESTING", "1")
    _, c_db, client = chef_client

    # 1. Fixed 12-category classifier rules
    assert chef_db.classify_pantry_category("La Preferida Red Enchilada Sauce") == "Sauces & Condiments"
    assert chef_db.classify_pantry_category("Dei Fratelli Pizza Sauce") == "Sauces & Condiments"
    assert chef_db.classify_pantry_category("Del Monte White Corn") == "Canned & Jarred"
    assert chef_db.classify_pantry_category("Chicken Breast") == "Proteins & Meat"
    assert chef_db.classify_pantry_category("Heavy Cream") == "Dairy & Eggs"
    assert chef_db.classify_pantry_category("Frozen Blueberries") == "Frozen"
    assert chef_db.classify_pantry_category("Honeycrisp Apple", explicit_category="Snacks & Sweets") == "Snacks & Sweets"
    # Invalid custom category falls back to auto-classification
    assert chef_db.classify_pantry_category("Olive Oil", explicit_category="Not A Real Bucket") == "Spices & Oils"

    # 2. Open Food Facts nutrition extraction (serving preferred + sodium g -> mg)
    off_srv = pantry_nutrition.extract_off_nutrition(
        {
            "serving_size": "0.25 cup (60 g)",
            "nutriments": {
                "energy-kcal_serving": 20,
                "proteins_serving": 1,
                "carbohydrates_serving": 4,
                "fat_serving": 0,
                "fiber_serving": 1,
                "sugars_serving": 2,
                "sodium_serving": 0.22,
            },
        }
    )
    assert off_srv["nutrition_source"] == "openfoodfacts"
    assert off_srv["serving_size"] == "0.25 cup (60 g)"
    assert off_srv["calories"] == 20.0
    assert off_srv["sodium_mg"] == 220.0

    # Per-100g fallback when serving keys absent
    off_100 = pantry_nutrition.extract_off_nutrition(
        {
            "nutriments": {
                "energy-kcal_100g": 150,
                "proteins_100g": 6,
                "salt_100g": 1.0,
            }
        }
    )
    assert off_100["serving_size"] == "100 g"
    assert off_100["calories"] == 150.0
    assert off_100["sodium_mg"] == 400.0

    # 3. Auto-nutrition on POST /api/chef/pantry using local table fallback (no network)
    r_add = client.post(
        "/api/chef/pantry",
        json={"item_name": "Tomato Sauce", "amount": 20, "unit": "oz", "location": "Fridge"},
    )
    assert r_add.status_code == 200, r_add.text
    added = r_add.json()
    assert added["category"] == "Sauces & Condiments"
    assert added["calories"] == 32.0
    assert added["nutrition_source"] == "local"

    # 4. Category filtering on GET /api/chef/pantry
    r_filt = client.get("/api/chef/pantry?category=Sauces%20%26%20Condiments")
    assert r_filt.status_code == 200
    assert len(r_filt.json()) == 1
    assert r_filt.json()[0]["item_name"] == "Tomato Sauce"

    # 5. Manual edit sets nutrition_source = "manual"
    r_upd = client.put(
        f"/api/chef/pantry/{added['id']}",
        json={"category": "Canned & Jarred", "calories": 45, "protein_g": 2.0, "serving_size": "1/2 cup"},
    )
    assert r_upd.status_code == 200
    upd = r_upd.json()
    assert upd["category"] == "Canned & Jarred"
    assert upd["calories"] == 45.0
    assert upd["nutrition_source"] == "manual"

    # 6. Mocked USDA refresh endpoint overrides with fresh lookup
    monkeypatch.setattr(
        pantry_nutrition,
        "_fetch_usda_nutrition",
        lambda query, api_key=None: {
            "serving_size": "61 g",
            "calories": 20.1,
            "protein_g": 1.0,
            "carbs_g": 4.0,
            "fat_g": 0.0,
            "fiber_g": 1.0,
            "sugar_g": 2.0,
            "sodium_mg": 280.0,
            "nutrition_source": "usda",
            "category_hint": "Tomatoes",
        },
    )
    r_ref = client.post(f"/api/chef/pantry/{added['id']}/nutrition/refresh")
    assert r_ref.status_code == 200
    ref = r_ref.json()
    assert ref["calories"] == 20.1
    assert ref["sodium_mg"] == 280.0
    assert ref["nutrition_source"] == "usda"

    # 7. Backfill endpoint fills un-enriched items
    r_raw = client.post(
        "/api/chef/pantry",
        json={"item_name": "White Corn", "auto_nutrition": False, "location": "Pantry"},
    )
    assert r_raw.status_code == 200
    assert r_raw.json()["calories"] is None

    r_bf = client.post("/api/chef/pantry/nutrition/backfill")
    assert r_bf.status_code == 200
    assert r_bf.json()["updated"] >= 1
    refreshed = client.get("/api/chef/pantry").json()
    corn = next(x for x in refreshed if x["item_name"] == "White Corn")
    assert corn["category"] == "Canned & Jarred"
    assert corn["calories"] == 20.1


def test_pantry_normalization_and_false_positive_guards():
    from app.apps.chef.pantry_matching import match_ingredient_against_pantry, normalize_pantry_item

    # Branded & bilingual normalization
    assert normalize_pantry_item("Kirkland Signature Vinaigre balsamique de Modène vielli", "Sauces & Condiments") == (
        "balsamic vinegar",
        True,
    )
    assert normalize_pantry_item("Cento San Marzano Tomatoes", "Canned & Jarred") == ("canned tomatoes", True)
    assert normalize_pantry_item("Classico Tomato & Basil Pasta Sauce", "Sauces & Condiments") == ("marinara sauce", True)
    assert normalize_pantry_item("Kroger Extra Wide Egg Noodles", "Grains, Pasta & Rice") == ("egg noodles", True)

    # Ready-to-eat & vague labels excluded from cooking ingredient matching
    assert normalize_pantry_item("Chef Boyardee Beef Ravioli in Pasta Sauce", "Canned & Jarred")[1] is False
    assert normalize_pantry_item("Progresso French Onion", "Canned & Jarred")[1] is False
    assert normalize_pantry_item("CheezIt Ultimate Mix", "Snacks & Sweets")[1] is False
    assert normalize_pantry_item("sauce", "Sauces & Condiments")[1] is False
    assert normalize_pantry_item("meat", "Frozen")[1] is False

    pantry = [
        {"id": 1, "item_name": "Chef Boyardee Beef Ravioli", "canonical_ingredient": "ravioli", "is_cooking_ingredient": False},
        {"id": 2, "item_name": "La Preferida Red Enchilada Sauce", "canonical_ingredient": "enchilada sauce", "is_cooking_ingredient": True},
        {"id": 3, "item_name": "peanut butter", "canonical_ingredient": "peanut butter", "is_cooking_ingredient": True},
        {"id": 4, "item_name": "chicken stock", "canonical_ingredient": "chicken stock", "is_cooking_ingredient": True},
        {"id": 5, "item_name": "Del Monte Sweet Corn Cream Style", "canonical_ingredient": "creamed corn", "is_cooking_ingredient": True},
        {"id": 6, "item_name": "Kroger Extra Wide Egg Noodles", "canonical_ingredient": "egg noodles", "is_cooking_ingredient": True},
        {"id": 7, "item_name": "Progresso French Onion", "canonical_ingredient": "french onion", "is_cooking_ingredient": False},
        {"id": 8, "item_name": "Kirkland Signature Balsamic", "canonical_ingredient": "balsamic vinegar", "is_cooking_ingredient": True},
        {"id": 9, "item_name": "Colby Jack cheese", "canonical_ingredient": "colby jack cheese", "is_cooking_ingredient": True},
        {"id": 10, "item_name": "garlic", "canonical_ingredient": "garlic", "is_cooking_ingredient": True},
    ]
    staples = ["black pepper", "kosher salt", "olive oil"]

    # Classic false positives must ALL be missing
    for bad in (
        "Whole Beef Tenderloin",
        "Dry, Fruity Red Wine",
        "unsalted butter",
        "chicken thighs",
        "heavy cream",
        "large eggs",
        "Shallots or Onion",
        "red bell pepper",
        "parmesan cheese",
        "beef stock",
    ):
        st, _ = match_ingredient_against_pantry(bad, pantry_entries=pantry, staple_terms=staples)
        assert st == "missing", f"False positive: {bad!r} matched as {st!r}"

    # True positives must match
    assert match_ingredient_against_pantry("balsamic vinegar", pantry_entries=pantry, staple_terms=staples)[0] == "pantry"
    assert match_ingredient_against_pantry("shredded colby jack cheese", pantry_entries=pantry, staple_terms=staples)[0] == "pantry"
    assert match_ingredient_against_pantry("4 cloves minced garlic", pantry_entries=pantry, staple_terms=staples)[0] == "pantry"
    assert match_ingredient_against_pantry("coarsely ground black pepper", pantry_entries=pantry, staple_terms=staples)[0] == "staple"
    assert match_ingredient_against_pantry("extra-virgin olive oil", pantry_entries=pantry, staple_terms=staples)[0] == "staple"
    assert match_ingredient_against_pantry("chicken broth", pantry_entries=pantry, staple_terms=staples)[0] == "pantry"


def test_pantry_first_tonight_check_vault_and_missing_groceries(chef_client):
    _, _, client = chef_client

    # Create two recipes: one matches stocked pantry closely, one misses lots of ingredients
    r1 = client.post(
        "/api/chef/recipes",
        json={
            "title": "Garlicky Marinara Cavatappi",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 5,
            "cook_minutes": 15,
            "ingredients": [
                {"amount": 1, "unit": "lb", "item": "cavatappi pasta", "aisle": "Pasta & Grains"},
                {"amount": 2, "unit": "cups", "item": "marinara sauce", "aisle": "Pantry & Dry Goods"},
                {"amount": 3, "unit": "cloves", "item": "garlic", "aisle": "Produce"},
                {"amount": 1, "unit": "tbsp", "item": "olive oil", "aisle": "Pantry & Dry Goods"},
                {"amount": 1, "unit": "bunch", "item": "fresh basil", "aisle": "Produce"},
            ],
            "steps": [{"step_num": 1, "instruction": "Boil pasta and toss with sauce."}],
        },
    )
    assert r1.status_code == 200
    r1_id = r1.json()["id"]

    r2 = client.post(
        "/api/chef/recipes",
        json={
            "title": "Prime Rib Roast",
            "category": "Dinner",
            "servings": 6,
            "prep_minutes": 20,
            "cook_minutes": 120,
            "ingredients": [
                {"amount": 4, "unit": "lb", "item": "whole beef tenderloin", "aisle": "Meat & Seafood"},
                {"amount": 1, "unit": "cup", "item": "dry red wine", "aisle": "Beverages"},
                {"amount": 2, "unit": "cups", "item": "beef stock", "aisle": "Pantry & Dry Goods"},
                {"amount": 3, "unit": "", "item": "shallots", "aisle": "Produce"},
                {"amount": 2, "unit": "tbsp", "item": "fresh thyme", "aisle": "Produce"},
            ],
            "steps": [{"step_num": 1, "instruction": "Roast beef."}],
        },
    )
    assert r2.status_code == 200

    # Stock branded pantry items + one ready-to-eat item that should NOT match beef
    for payload in (
        {"item_name": "Meijer Cavatappi", "auto_nutrition": False, "location": "Pantry"},
        {"item_name": "Classico Tomato & Basil Pasta Sauce", "auto_nutrition": False, "location": "Pantry"},
        {"item_name": "garlic", "auto_nutrition": False, "location": "Fridge"},
        {"item_name": "Chef Boyardee Beef Ravioli", "auto_nutrition": False, "location": "Pantry"},
    ):
        resp = client.post("/api/chef/pantry", json=payload)
        assert resp.status_code == 200

    # Verify canonicalization & ready-to-eat flag stored
    p_all = client.get("/api/chef/pantry").json()
    by_name = {p["item_name"]: p for p in p_all}
    assert by_name["Meijer Cavatappi"]["canonical_ingredient"] == "cavatappi pasta"
    assert by_name["Classico Tomato & Basil Pasta Sauce"]["canonical_ingredient"] == "marinara sauce"
    assert by_name["Chef Boyardee Beef Ravioli"]["is_cooking_ingredient"] is False

    # Normalize endpoint works cleanly
    norm_res = client.post("/api/chef/pantry/normalize?force=true")
    assert norm_res.status_code == 200
    assert norm_res.json()["excluded_count"] >= 1

    # Pantry-check endpoint accurately classifies owned vs staple vs missing
    chk = client.get(f"/api/chef/recipes/{r1_id}/pantry-check")
    assert chk.status_code == 200
    chk_data = chk.json()
    assert chk_data["missing_count"] == 1
    assert chk_data["missing_ingredients"] == ["fresh basil"]
    status_map = {row["item"]: row["status"] for row in chk_data["ingredients"]}
    assert status_map["cavatappi pasta"] == "pantry"
    assert status_map["marinara sauce"] == "pantry"
    assert status_map["garlic"] == "pantry"
    assert status_map["olive oil"] == "staple"
    assert status_map["fresh basil"] == "missing"

    # Tonight pantry_first with empty ingredients finds r1, excludes Prime Rib
    ton = client.post(
        "/api/chef/tonight",
        json={
            "ingredients": [],
            "use_pantry": True,
            "include_staples": True,
            "pantry_first": True,
            "max_missing": 2,
            "include_ai": False,
        },
    )
    assert ton.status_code == 200
    titles = [m["recipe"]["title"] for m in ton.json()["vault_matches"]]
    assert "Garlicky Marinara Cavatappi" in titles
    assert "Prime Rib Roast" not in titles

    # Vault pantry_ready filter annotates pantry_match_pct & pantry_missing_count
    v_res = client.get("/api/chef/recipes?pantry_ready=true&max_missing=2")
    assert v_res.status_code == 200
    v_items = v_res.json()
    match_r1 = next((x for x in v_items if x["title"] == "Garlicky Marinara Cavatappi"), None)
    assert match_r1 is not None
    assert match_r1["pantry_missing_count"] == 1
    assert match_r1["pantry_match_pct"] == 80
    assert all(x["title"] != "Prime Rib Roast" for x in v_items)

    # Groceries missing_only=true skips pantry & staple items
    g_res = client.post(
        f"/api/chef/groceries/from-recipe/{r1_id}",
        json={"servings": 4, "missing_only": True},
    )
    assert g_res.status_code == 200
    gd = g_res.json()
    assert gd["added_count"] == 1
    assert gd["skipped_pantry_count"] == 4
    assert [it["item_name"] for it in gd["items"]] == ["fresh basil"]


def test_expanded_staples_dinner_filtering_and_similar_recipes(chef_client):
    _, _, client = chef_client

    # 1. Core household proteins & staples included in defaults
    for core in ("chicken breast", "chicken thighs", "ground beef", "eggs", "milk", "butter"):
        assert core in chef_db.DEFAULT_PANTRY_STAPLES

    # 2. Seed Dinner entrees + non-entree dressing/marinade mislabeled as Dinner
    r_chicken_parm = client.post(
        "/api/chef/recipes",
        json={
            "title": "Baked Chicken Parmesan Skillet",
            "cuisine": "Italian",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 15,
            "cook_minutes": 25,
            "ingredients": [
                {"item": "chicken breast", "amount": 2, "unit": "lb"},
                {"item": "marinara sauce", "amount": 2, "unit": "cup"},
                {"item": "mozzarella", "amount": 8, "unit": "oz"},
                {"item": "parmesan", "amount": 0.5, "unit": "cup"},
                {"item": "fresh basil", "amount": 0.25, "unit": "cup"},
            ],
            "steps": [{"step_num": 1, "instruction": "Bake until bubbly."}],
        },
    ).json()

    client.post(
        "/api/chef/recipes",
        json={
            "title": "Chicken Marinara Baked Ziti",
            "cuisine": "Italian",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 15,
            "cook_minutes": 30,
            "ingredients": [
                {"item": "chicken breast", "amount": 1.5, "unit": "lb"},
                {"item": "marinara sauce", "amount": 2, "unit": "cup"},
                {"item": "mozzarella", "amount": 6, "unit": "oz"},
                {"item": "pasta", "amount": 1, "unit": "lb"},
                {"item": "fresh basil", "amount": 0.25, "unit": "cup"},
            ],
            "steps": [{"step_num": 1, "instruction": "Bake pasta and chicken."}],
        },
    )

    client.post(
        "/api/chef/recipes",
        json={
            "title": "Thai Basil Tofu Stir-Fry",
            "cuisine": "Thai",
            "category": "Dinner",
            "servings": 2,
            "prep_minutes": 10,
            "cook_minutes": 10,
            "ingredients": [
                {"item": "tofu", "amount": 14, "unit": "oz"},
                {"item": "soy sauce", "amount": 2, "unit": "tbsp"},
                {"item": "fish sauce", "amount": 1, "unit": "tbsp"},
                {"item": "lime juice", "amount": 1, "unit": "tbsp"},
            ],
            "steps": [{"step_num": 1, "instruction": "Stir-fry high heat."}],
        },
    )

    # Non-entree dressings/marinades tagged Dinner
    client.post(
        "/api/chef/recipes",
        json={
            "title": "Garlic Lemon Vinaigrette Dressing",
            "cuisine": "American",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 5,
            "cook_minutes": 0,
            "ingredients": [
                {"item": "olive oil", "amount": 0.5, "unit": "cup"},
                {"item": "lemon", "amount": 1, "unit": ""},
                {"item": "dijon mustard", "amount": 1, "unit": "tsp"},
                {"item": "garlic", "amount": 1, "unit": "clove"},
            ],
            "steps": [{"step_num": 1, "instruction": "Whisk together."}],
        },
    )
    client.post(
        "/api/chef/recipes",
        json={
            "title": "Herb Garlic Marinade",
            "cuisine": "Mediterranean",
            "category": "Dinner",
            "servings": 4,
            "prep_minutes": 5,
            "cook_minutes": 0,
            "ingredients": [
                {"item": "olive oil", "amount": 0.5, "unit": "cup"},
                {"item": "dried oregano", "amount": 1, "unit": "tbsp"},
                {"item": "garlic", "amount": 3, "unit": "clove"},
                {"item": "lemon", "amount": 1, "unit": ""},
            ],
            "steps": [{"step_num": 1, "instruction": "Blend."}],
        },
    )

    # 3. dinners_only=True excludes dressings & marinades
    ton = client.post(
        "/api/chef/tonight",
        json={
            "ingredients": [],
            "use_pantry": True,
            "include_staples": True,
            "pantry_first": True,
            "dinners_only": True,
            "include_ai": False,
        },
    )
    assert ton.status_code == 200
    titles = [m["recipe"]["title"] for m in ton.json()["vault_matches"]]
    assert "Baked Chicken Parmesan Skillet" in titles
    assert "Garlic Lemon Vinaigrette Dressing" not in titles
    assert "Herb Garlic Marinade" not in titles

    # 4. Similar recipes endpoint ranks Italian chicken/marinara dish first, excludes self
    sim_res = client.get(f"/api/chef/recipes/{r_chicken_parm['id']}/similar?limit=5")
    assert sim_res.status_code == 200
    sim_body = sim_res.json()
    assert sim_body["source_recipe_id"] == r_chicken_parm["id"]
    sim_items = sim_body["similar"]
    assert len(sim_items) >= 1
    assert all(it["recipe"]["id"] != r_chicken_parm["id"] for it in sim_items)
    assert sim_items[0]["recipe"]["title"] == "Chicken Marinara Baked Ziti"
    assert sim_items[0]["reason"]
    assert "shared_ingredients" in sim_items[0]
    assert "match_pct" in sim_items[0]
    assert "missing_count" in sim_items[0]

    # 5. Missing recipe returns 404
    missing_res = client.get("/api/chef/recipes/999999/similar")
    assert missing_res.status_code == 404

    # 6. Discovery shelves omit time/calorie/protein-limit shelf titles
    disc = client.get("/api/chef/discover")
    assert disc.status_code == 200
    shelf_ids = [s["id"] for s in disc.json()["shelves"]]
    assert "weeknight_comfort" in shelf_ids
    assert "high_protein_lean" not in shelf_ids
    assert "weeknight_30" not in shelf_ids

