import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.apps.chef import db as chef_db
from app.apps.chef import ingest as chef_ingest
from app.apps.sidequest import ai_builder as sq_ai_builder
from app.apps.sidequest import db as sidequest_db
from app.core import database, firecrawl_client, metis_agent
from app.main import app


def _make_response(status_code: int = 200, json_data=None, text: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text if text else (json.dumps(json_data) if json_data is not None else "")
    resp.encoding = "utf-8"
    if json_data is not None:
        resp.json.return_value = json_data
    else:
        resp.json.side_effect = ValueError("No JSON")
    return resp


def _mock_public_dns(monkeypatch, ip: str = "93.184.216.34"):
    monkeypatch.setattr(
        "app.core.url_safety.socket.getaddrinfo",
        lambda host, port, type=0: [(2, 1, 6, "", (ip, port))],
    )


def test_firecrawl_settings_mask_and_clear(tmp_path):
    database.init_db()
    client = TestClient(app)

    r_init = client.get("/api/system/settings")
    assert r_init.status_code == 200
    assert r_init.json()["firecrawl_api_key"] == ""
    assert r_init.json()["firecrawl_api_key_configured"] is False

    r_save = client.put("/api/system/settings", json={"firecrawl_api_key": "fc-test-secret-9876"})
    assert r_save.status_code == 200
    body = r_save.json()
    assert body["firecrawl_api_key"] == ""
    assert body["firecrawl_api_key_configured"] is True
    assert body["firecrawl_api_key_masked"] == "••••9876"

    r_clear = client.put("/api/system/settings", json={"clear_firecrawl_api_key": True})
    assert r_clear.status_code == 200
    assert r_clear.json()["firecrawl_api_key_configured"] is False
    assert r_clear.json()["firecrawl_api_key_masked"] == ""


def test_firecrawl_status_and_credit_check(monkeypatch):
    database.init_db()
    client = TestClient(app)

    client.put("/api/system/settings", json={"firecrawl_api_key": "fc-live-key-1234"})

    mock_get = MagicMock(
        return_value=_make_response(
            200,
            {
                "success": True,
                "data": {
                    "remainingCredits": 1200,
                    "planCredits": 1000,
                    "billingPeriodStart": "2026-12-21T00:00:00Z",
                    "billingPeriodEnd": "2027-01-21T00:00:00Z",
                },
            },
        )
    )
    monkeypatch.setattr(firecrawl_client.requests, "get", mock_get)

    r_status = client.get("/api/system/firecrawl/status?check_live=true")
    assert r_status.status_code == 200
    s_data = r_status.json()
    assert s_data["configured"] is True
    assert s_data["ok"] is True
    assert s_data["remaining_credits"] == 1200
    assert s_data["plan_credits"] == 1000
    assert s_data["billing_period_end"] == "2027-01-21T00:00:00Z"

    r_test = client.post("/api/system/firecrawl/test", json={"api_key": "fc-override-5678"})
    assert r_test.status_code == 200
    assert r_test.json()["ok"] is True
    called_headers = mock_get.call_args[1]["headers"]
    assert called_headers["Authorization"] == "Bearer fc-override-5678"


def test_firecrawl_scrape_cache_force_and_ssrf(monkeypatch):
    database.init_db()
    _mock_public_dns(monkeypatch)
    client = TestClient(app)

    client.put("/api/system/settings", json={"firecrawl_api_key": "fc-cache-key-4321"})

    # SSRF block for loopback
    r_ssrf = client.post("/api/system/firecrawl/scrape", json={"url": "http://127.0.0.1:8000/admin"})
    assert r_ssrf.status_code == 400

    mock_post = MagicMock(
        return_value=_make_response(
            200,
            {
                "success": True,
                "data": {
                    "markdown": "# Market Note\n\nClean extracted markdown body.",
                    "html": "<h1>Market Note</h1><p>Clean extracted markdown body.</p>",
                    "metadata": {
                        "title": "Market Note",
                        "description": "Concise summary",
                        "creditsUsed": 1,
                    },
                },
            },
        )
    )
    monkeypatch.setattr(firecrawl_client.requests, "post", mock_post)

    url = "https://example.com/research/note"
    r1 = client.post("/api/system/firecrawl/scrape", json={"url": url, "force": False})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["source"] == "firecrawl"
    assert d1["cached"] is False
    assert d1["credits_used"] == 1
    assert d1["title"] == "Market Note"
    assert mock_post.call_count == 1

    # Second read hits SQLite cache (0 credits, no HTTP call)
    r2 = client.post("/api/system/firecrawl/scrape", json={"url": url, "force": False})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["cached"] is True
    assert d2["credits_used"] == 0
    assert mock_post.call_count == 1

    # force=True bypasses cache
    r3 = client.post("/api/system/firecrawl/scrape", json={"url": url, "force": True})
    assert r3.status_code == 200
    assert r3.json()["cached"] is False
    assert mock_post.call_count == 2


def test_chef_recipe_url_falls_back_to_firecrawl_on_403(monkeypatch):
    database.init_db()
    chef_db.init_chef_db()
    _mock_public_dns(monkeypatch)

    core_conn = database.get_connection()
    chef_conn = chef_db.get_chef_connection()
    try:
        database.save_core_settings(core_conn, {"firecrawl_api_key": "fc-chef-key-1111"})

        # Free HTTP fetch returns 403 bot block
        monkeypatch.setattr(
            chef_ingest.requests,
            "get",
            MagicMock(return_value=_make_response(403, text="Access Denied")),
        )

        jsonld = {
            "@context": "https://schema.org",
            "@type": "Recipe",
            "name": "Cast Iron Ribeye",
            "description": "Seared steak with garlic herb butter.",
            "recipeYield": "2",
            "prepTime": "PT10M",
            "cookTime": "PT12M",
            "recipeIngredient": ["2 ribeye steaks", "2 tbsp unsalted butter"],
            "recipeInstructions": [{"@type": "HowToStep", "text": "Sear steaks 3 minutes per side."}],
        }
        fc_html = f'<html><body><script type="application/ld+json">{json.dumps(jsonld)}</script></body></html>'
        mock_post = MagicMock(
            return_value=_make_response(
                200,
                {
                    "success": True,
                    "data": {
                        "markdown": "# Cast Iron Ribeye",
                        "html": fc_html,
                        "metadata": {"title": "Cast Iron Ribeye", "creditsUsed": 1},
                    },
                },
            )
        )
        monkeypatch.setattr(firecrawl_client.requests, "post", mock_post)

        draft = chef_ingest.scrape_recipe_from_url(
            core_conn,
            chef_conn,
            "https://example.com/recipes/ribeye",
        )
        assert draft["title"] == "Cast Iron Ribeye"
        assert draft["model_used"] == "schema.org/json-ld (firecrawl)"
        assert mock_post.call_count == 1
    finally:
        chef_conn.close()
        core_conn.close()


def test_metis_selects_and_executes_scrape_web_page(monkeypatch):
    database.init_db()
    _mock_public_dns(monkeypatch)

    tools = metis_agent.select_metis_tools(
        "Can you summarize https://example.com/ir/q4-release ?",
        speed_mode="fast",
        web_search_enabled=True,
    )
    tool_names = {t["name"] for t in tools}
    assert "scrape_web_page" in tool_names

    tools_disabled = metis_agent.select_metis_tools(
        "Can you summarize https://example.com/ir/q4-release ?",
        speed_mode="fast",
        web_search_enabled=False,
    )
    assert "scrape_web_page" not in {t["name"] for t in tools_disabled}

    conn = database.get_connection()
    try:
        database.save_core_settings(conn, {"firecrawl_api_key": "fc-metis-2222"})
        monkeypatch.setattr(
            firecrawl_client.requests,
            "post",
            MagicMock(
                return_value=_make_response(
                    200,
                    {
                        "success": True,
                        "data": {
                            "markdown": "Revenue rose 18% YoY in Q4.",
                            "metadata": {"title": "Q4 Earnings Release", "creditsUsed": 1},
                        },
                    },
                )
            ),
        )
        cards = {}
        out, summary = metis_agent._exec_metis_scrape_web_page(
            conn,
            {"url": "https://example.com/ir/q4-release"},
            cards,
        )
        assert out["source"] == "firecrawl"
        assert out["title"] == "Q4 Earnings Release"
        assert "18% YoY" in out["content_markdown"]
        assert "example.com" in summary
        assert any(c.get("badge") == "Firecrawl" for c in cards.values())
    finally:
        conn.close()


def test_sidequest_ai_builder_injects_guide_url_context(monkeypatch):
    database.init_db()
    sidequest_db.init_sidequest_db()
    _mock_public_dns(monkeypatch)

    core_conn = database.get_connection()
    sq_conn = sidequest_db.get_sidequest_connection()
    try:
        database.save_core_settings(
            core_conn,
            {
                "gemini_api_key": "AIzaFakeKeyForTest",
                "firecrawl_api_key": "fc-sq-3333",
            },
        )
        monkeypatch.setattr(
            firecrawl_client.requests,
            "post",
            MagicMock(
                return_value=_make_response(
                    200,
                    {
                        "success": True,
                        "data": {
                            "markdown": "Elder Boss requires Ancient Seeds dropped by Greydwarf Brutes.",
                            "metadata": {"title": "Elder Boss Wiki Guide", "creditsUsed": 1},
                        },
                    },
                )
            ),
        )

        captured_prompts = []

        def fake_gemini_json(api_key, prompt, temperature=0.3, timeout=120):
            captured_prompts.append(prompt)
            return {
                "world_name": "Tenth World",
                "genre": "Survival RPG",
                "base_x": 500,
                "base_y": 500,
                "base_label": "Meadows Base",
                "regions": ["Meadows", "Black Forest"],
                "stages": [],
                "pins": [],
                "recipes": [],
                "tech_nodes": [],
                "quests": [],
            }

        monkeypatch.setattr(sq_ai_builder, "call_gemini_json", fake_gemini_json)

        res = sq_ai_builder.generate_game_companion_pack(
            core_conn,
            sq_conn,
            game_name="Testheim",
            genre="Survival",
            guide_url="https://example.com/wiki/elder-boss",
        )
        assert res["game_id"]
        assert len(captured_prompts) == 1
        assert "Ancient Seeds" in captured_prompts[0]
        assert "Elder Boss Wiki Guide" in captured_prompts[0]
    finally:
        sq_conn.close()
        core_conn.close()


def test_atlas_scraper_local_first_scrape_and_search(monkeypatch):
    database.init_db()
    _mock_public_dns(monkeypatch)
    monkeypatch.setenv("ATLAS_SCRAPER_URL", "http://127.0.0.1:8004")

    mock_post = MagicMock(
        return_value=_make_response(
            200,
            {
                "success": True,
                "data": {
                    "markdown": "# Local Scrape\n\nServed via Atlas Scraper.",
                    "metadata": {
                        "title": "Local Scrape",
                        "description": "Zero cloud credits",
                        "creditsUsed": 0,
                        "cached": False,
                        "fetchedAt": "2026-12-26T16:15:00+00:00",
                    },
                },
            },
        )
    )
    monkeypatch.setattr(firecrawl_client.requests, "post", mock_post)

    conn = database.get_connection()
    try:
        res = firecrawl_client.deep_read_url(conn, "https://example.com/local-test", force=True)
        assert res["source"] == "atlas-scraper"
        assert res["credits_used"] == 0
        assert "Atlas Scraper" in res["markdown"]
        assert mock_post.call_args[0][0] == "http://127.0.0.1:8004/v2/scrape"

        res2 = firecrawl_client.scrape_url_with_firecrawl(
            conn, "https://example.com/local-v2", force=True
        )
        assert res2["source"] == "atlas-scraper"
        assert res2["credits_used"] == 0
    finally:
        conn.close()

    mock_get = MagicMock(
        return_value=_make_response(
            200,
            {
                "results": [
                    {
                        "title": "Local SearXNG Hit",
                        "url": "https://example.com/search-hit",
                        "snippet": "Returned locally via SearXNG",
                    }
                ]
            },
        )
    )
    monkeypatch.setattr(metis_agent.requests, "get", mock_get)
    hits = metis_agent._duckduckgo_snippet_search("local ai", max_results=3)
    assert len(hits) == 1
    assert hits[0]["title"] == "Local SearXNG Hit"
    assert mock_get.call_args[0][0] == "http://127.0.0.1:8004/v1/search"
