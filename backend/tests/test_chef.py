from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from PIL import Image
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.chef import ai_chef, db as chef_db, ingest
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
