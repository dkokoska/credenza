import io
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.chef import ai_chef, db as chef_db
from app.apps.watchroom import ai_concierge
from app.core import curated_lists, database


@pytest.fixture
def curated_client(tmp_path, monkeypatch):
    core_db = tmp_path / "curated_core.db"
    c_db = tmp_path / "curated_chef.db"
    c_media = tmp_path / "curated_chef_media"

    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", c_db)
    monkeypatch.setattr(chef_db, "CHEF_MEDIA_DIR", c_media)
    chef_db._CHEF_INITIALIZED_PATHS.clear()

    database.init_db(core_db)
    chef_db.init_chef_db(c_db)
    with TestClient(main.app) as client:
        yield core_db, c_db, client


def _tiny_png_bytes() -> bytes:
    img = Image.new("RGB", (48, 48), color=(30, 80, 140))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_starter_packs_seeded_and_app_validation(curated_client):
    _, _, client = curated_client

    r_tv = client.get("/api/curated-lists/watchroom")
    assert r_tv.status_code == 200
    tv_lists = r_tv.json()["lists"]
    by_slug = {lst["slug"]: lst for lst in tv_lists}
    assert by_slug["vc-52-best-tv"]["total_items"] == 52
    assert by_slug["vc-52-best-tv"]["is_builtin"] is True
    assert by_slug["essential-films-25"]["total_items"] == 25

    r_chef = client.get("/api/curated-lists/chef")
    assert r_chef.status_code == 200
    chef_lists = r_chef.json()["lists"]
    chef_by_slug = {lst["slug"]: lst for lst in chef_lists}
    assert chef_by_slug["essential-50-dishes"]["total_items"] == 50
    assert chef_by_slug["weeknight-25-hof"]["total_items"] == 25

    r_sq = client.get("/api/curated-lists/sidequest")
    assert r_sq.status_code == 200
    sq_lists = r_sq.json()["lists"]
    sq_by_slug = {lst["slug"]: lst for lst in sq_lists}
    assert sq_by_slug["top-50-pc-games"]["total_items"] == 50
    assert sq_by_slug["top-50-pc-games"]["is_builtin"] is True

    r_bad = client.get("/api/curated-lists/invalid_app")
    assert r_bad.status_code == 400


def test_watchroom_queue_sub_matching_and_manual_toggle(curated_client):
    _, _, client = curated_client

    # Add The Wire (watching) and Chernobyl (completed) to queue
    r1 = client.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "tv",
            "external_id": "wire-1",
            "title": "The Wire",
            "services": ["max"],
            "status": "watching",
        },
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "tv",
            "external_id": "chernobyl-1",
            "title": "Chernobyl",
            "services": ["max"],
            "status": "completed",
        },
    )
    assert r2.status_code == 200

    res = client.get("/api/curated-lists/watchroom").json()
    vc_list = next(lst for lst in res["lists"] if lst["slug"] == "vc-52-best-tv")
    items_by_title = {it["title"]: it for it in vc_list["items"]}

    assert items_by_title["Breaking Bad"]["match_state"] == "available"
    assert items_by_title["Breaking Bad"]["match_label"] == "On NFLX"
    assert items_by_title["The Wire"]["match_state"] == "active"
    assert items_by_title["The Wire"]["match_label"] == "Watching"
    assert items_by_title["Chernobyl"]["match_state"] == "done"
    assert items_by_title["Chernobyl"]["match_label"] == "Watched"
    assert vc_list["done_count"] == 1

    # Manually mark Breaking Bad done + rate 5
    bb_id = items_by_title["Breaking Bad"]["id"]
    patched = client.patch(
        f"/api/curated-lists/watchroom/items/{bb_id}",
        json={"user_status": "done", "user_rating": 5},
    )
    assert patched.status_code == 200
    pdata = patched.json()
    assert pdata["done_count"] == 2
    p_items = {it["title"]: it for it in pdata["items"]}
    assert p_items["Breaking Bad"]["match_state"] == "done"
    assert p_items["Breaking Bad"]["user_rating"] == 5

    # Reset manual status back to unmatched (falls back to On Netflix)
    cleared = client.patch(
        f"/api/curated-lists/watchroom/items/{bb_id}",
        json={"user_status": ""},
    )
    assert cleared.status_code == 200
    c_items = {it["title"]: it for it in cleared.json()["items"]}
    assert c_items["Breaking Bad"]["match_state"] == "available"


def test_chef_vault_cook_and_pantry_matching(curated_client):
    _, _, client = curated_client

    # Add Pan-Seared Salmon to Chef Vault
    r_rec = client.post(
        "/api/chef/recipes",
        json={
            "title": "Pan-Seared Salmon",
            "cuisine": "Seafood",
            "category": "Dinner",
            "ingredients": [
                {"amount": 1.0, "unit": "lb", "item": "salmon fillet", "prep": ""},
                {"amount": 2.0, "unit": "tbsp", "item": "butter", "prep": ""},
                {"amount": 1.0, "unit": "", "item": "lemon", "prep": "halved"},
                {"amount": 2.0, "unit": "clove", "item": "garlic", "prep": "smashed"},
            ],
            "steps": [
                {"step_num": 1, "instruction": "Sear salmon skin-side down."},
                {"step_num": 2, "instruction": "Baste with garlic butter."},
            ],
        },
    )
    assert r_rec.status_code == 200
    rec_id = r_rec.json()["id"]

    # Add pantry ingredients for Cacio e Pepe
    for ing in ("pasta", "parmesan", "black pepper", "butter"):
        rp = client.post(
            "/api/chef/pantry",
            json={"item_name": ing, "location": "Pantry"},
        )
        assert rp.status_code == 200

    res = client.get("/api/curated-lists/chef").json()
    essentials = next(lst for lst in res["lists"] if lst["slug"] == "essential-50-dishes")
    by_title = {it["title"]: it for it in essentials["items"]}

    salmon_key = "Pan-Seared Salmon with Lemon Garlic Butter"
    assert by_title[salmon_key]["match_state"] == "active"
    assert by_title[salmon_key]["match_label"] == "In Vault"
    assert by_title[salmon_key]["matched_local_id"] == rec_id
    assert by_title["Cacio e Pepe"]["match_state"] == "available"
    assert by_title["Cacio e Pepe"]["match_label"].startswith("Pantry ")

    # Log a cook on Pan-Seared Salmon -> Done / Cooked
    r_log = client.post(
        f"/api/chef/recipes/{rec_id}/logs",
        json={"rating": 5, "notes": "Crispy skin"},
    )
    assert r_log.status_code == 200

    res2 = client.get("/api/curated-lists/chef").json()
    essentials2 = next(lst for lst in res2["lists"] if lst["slug"] == "essential-50-dishes")
    by_title2 = {it["title"]: it for it in essentials2["items"]}
    assert by_title2[salmon_key]["match_state"] == "done"
    assert by_title2[salmon_key]["match_label"] == "Cooked"


def test_curated_import_text_url_image_and_delete_guards(curated_client, monkeypatch):
    _, _, client = curated_client

    # 1. Mock URL fetch (verifying UTF-8 non-ASCII preservation) + text LLM extraction
    captured_prompts = []

    def fake_validate(url: str) -> str:
        return url

    class FakeResp:
        status_code = 200
        encoding = None

        def __init__(self):
            self.text = "<html><head><title>Top Mini Series</title></head><body><p>1. Band of Brothers — HBO — 96</p><p>2. Shogun — Hulu — 91</p></body></html>"

    def fake_get(url, headers=None, timeout=None):
        return FakeResp()

    def fake_llm_json(conn, app_id, prompt):
        captured_prompts.append(prompt)
        return {
            "title": "Top Miniseries Canon",
            "subtitle": "Limited series rankings",
            "source_name": "Critics Digest",
            "category_label": "Network",
            "score_label": "Score",
            "score_max": 100,
            "items": [
                {"rank": 1, "title": "Band of Brothers", "year": "2001", "category": "HBO", "sub_type": "tv", "score": 96, "platform_hint": "max", "note": "WWII"},
                {"rank": 2, "title": "Shogun", "year": "2024", "category": "Hulu", "sub_type": "tv", "score": 91, "platform_hint": "hulu", "note": "Feudal Japan"},
            ],
        }

    monkeypatch.setattr(curated_lists, "validate_outbound_url", fake_validate)
    monkeypatch.setattr(curated_lists.requests, "get", fake_get)
    monkeypatch.setattr(curated_lists, "_call_curated_llm_json", fake_llm_json)

    r_url = client.post(
        "/api/curated-lists/watchroom/import-text",
        json={"source_url": "https://example.com/miniseries"},
    )
    assert r_url.status_code == 200
    created_tv = r_url.json()
    assert created_tv["is_builtin"] is False
    assert created_tv["total_items"] == 2
    assert "Band of Brothers — HBO" in captured_prompts[0]

    # Toggle enabled_for_advice on custom list
    list_id = created_tv["id"]
    r_patch = client.patch(
        f"/api/curated-lists/watchroom/lists/{list_id}",
        json={"enabled_for_advice": False, "title": "Renamed Miniseries"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["enabled_for_advice"] is False
    assert r_patch.json()["title"] == "Renamed Miniseries"

    # Built-in delete fails cleanly with 400
    tv_lists = client.get("/api/curated-lists/watchroom").json()["lists"]
    builtin_id = next(lst["id"] for lst in tv_lists if lst["is_builtin"])
    assert client.delete(f"/api/curated-lists/watchroom/lists/{builtin_id}").status_code == 400

    # Custom delete succeeds
    assert client.delete(f"/api/curated-lists/watchroom/lists/{list_id}").status_code == 200

    # 2. Mock image upload extraction for Chef
    def fake_vision_json(conn, app_id, prompt, mime_type, image_bytes):
        assert len(image_bytes) > 0
        return {
            "title": "Chef Chart Top 2",
            "source_name": "Screenshot",
            "category_label": "Cuisine",
            "score_label": "Rating",
            "score_max": 100,
            "items": [
                {"rank": 1, "title": "Cacio e Pepe", "year": "20m", "category": "Italian", "sub_type": "dish", "score": 94, "platform_hint": "spaghetti,pecorino,black pepper", "note": ""},
                {"rank": 2, "title": "Pad Thai", "year": "30m", "category": "Thai", "sub_type": "dish", "score": 90, "platform_hint": "rice noodles,tamarind,peanuts", "note": ""},
            ],
        }

    monkeypatch.setattr(curated_lists, "_call_curated_vision_json", fake_vision_json)
    r_img = client.post(
        "/api/curated-lists/chef/import-image",
        files={"file": ("chart.png", _tiny_png_bytes(), "image/png")},
        data={"title": "Screenshot Top 2"},
    )
    assert r_img.status_code == 200
    assert r_img.json()["title"] == "Screenshot Top 2"
    assert r_img.json()["total_items"] == 2


def test_tonight_advice_respects_include_curated_lists_toggle(curated_client, monkeypatch):
    _, _, client = curated_client

    # Watchroom Tonight Concierge
    tv_prompts = []
    monkeypatch.setattr(ai_concierge, "require_gemini_key", lambda conn, app_id="watchroom": "fake-key")

    def fake_tv_gemini(api_key, prompt, **kwargs):
        tv_prompts.append(prompt)
        return {
            "mood_summary": "Prestige drama night",
            "picks": [{"title": "The Wire", "media_type": "tv", "service": "Max", "reason": "Top canon pick"}],
        }

    monkeypatch.setattr(ai_concierge, "call_gemini_json", fake_tv_gemini)

    r_tv_on = client.post("/api/watchroom/ai/tonight", json={"mood": "gritty", "include_curated_lists": True})
    assert r_tv_on.status_code == 200
    assert "Curated Canon Lists Signal" in tv_prompts[-1]

    r_tv_off = client.post("/api/watchroom/ai/tonight", json={"mood": "gritty", "include_curated_lists": False})
    assert r_tv_off.status_code == 200
    assert "Curated Canon Lists Signal" not in tv_prompts[-1]

    # Chef Tonight Dinner Advisor
    chef_prompts = []

    def fake_chef_llm(core_conn, prompt, temperature=0.35, timeout=90):
        chef_prompts.append(prompt)
        return (
            {
                "suggestions": [
                    {
                        "title": "Weeknight Ramen Upgrade",
                        "cuisine": "Japanese",
                        "prep_minutes": 10,
                        "cook_minutes": 15,
                        "why_it_fits": "Uses broth and eggs.",
                        "missing_ingredients": [],
                        "quick_steps": ["Simmer broth", "Top with soft egg"],
                    }
                ]
            },
            "mock-gemini",
        )

    monkeypatch.setattr(ai_chef, "_call_chef_llm_json", fake_chef_llm)

    r_chef_on = client.post(
        "/api/chef/tonight",
        json={"ingredients": ["eggs", "noodles"], "include_ai": True, "include_curated_lists": True},
    )
    assert r_chef_on.status_code == 200
    assert "Curated Canon Lists Signal" in chef_prompts[-1]

    r_chef_off = client.post(
        "/api/chef/tonight",
        json={"ingredients": ["eggs", "noodles"], "include_ai": True, "include_curated_lists": False},
    )
    assert r_chef_off.status_code == 200
    assert "Curated Canon Lists Signal" not in chef_prompts[-1]


def test_sidequest_curated_list_includes_steam_image_url(curated_client):
    _, _, client = curated_client
    r = client.get("/api/curated-lists/sidequest")
    assert r.status_code == 200
    top50 = next(x for x in r.json()["lists"] if x["slug"] == "top-50-pc-games")
    assert len(top50["items"]) >= 10
    bg3 = next(it for it in top50["items"] if it["title"] == "Baldur's Gate 3")
    assert bg3["matched_meta"]["image_url"].startswith(
        "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1086940/"
    )
