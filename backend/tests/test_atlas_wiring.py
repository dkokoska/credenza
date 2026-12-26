from __future__ import annotations

from types import SimpleNamespace

from app.apps.chef import db as chef_db, ingest as chef_ingest
from app.apps.sitroom import intel as sitroom_intel
from app.core import atlas_scraper, backup_vault, clips, database as core_db


def test_atlas_scraper_client_and_unset_noop(monkeypatch):
    monkeypatch.delenv("ATLAS_SCRAPER_URL", raising=False)
    assert atlas_scraper.fetch_via_atlas_scraper("https://example.com") is None
    assert atlas_scraper.get_atlas_scraper_health()["configured"] is False

    monkeypatch.setenv("ATLAS_SCRAPER_URL", "http://127.0.0.1:8004")
    monkeypatch.delenv("CREDENZA_TESTING", raising=False)
    monkeypatch.setattr(
        atlas_scraper.requests,
        "post",
        lambda url, json=None, timeout=20: SimpleNamespace(
            status_code=200,
            encoding="utf-8",
            json=lambda: {
                "success": True,
                "data": {
                    "markdown": "# Hello",
                    "html": "<html><head><title>Test Page</title></head><body>Hi</body></html>",
                    "jsonLd": None,
                    "metadata": {"title": "Test Page", "description": "Desc", "sourceURL": "https://example.com", "statusCode": 200},
                },
            },
        ),
    )
    res = atlas_scraper.fetch_via_atlas_scraper("https://example.com")
    assert res is not None
    assert res["source"] == "atlas-scraper"
    assert res["title"] == "Test Page"


def test_clips_metadata_falls_back_to_atlas_scraper(monkeypatch):
    monkeypatch.setattr(clips, "validate_outbound_url", lambda u: u)
    monkeypatch.setattr(
        clips.requests,
        "get",
        lambda *a, **kw: SimpleNamespace(status_code=403, text="Forbidden", headers={"Content-Type": "text/html"}, encoding="utf-8"),
    )
    monkeypatch.setattr(
        atlas_scraper,
        "fetch_via_atlas_scraper",
        lambda url, **kw: {
            "url": url,
            "title": "Blocked Recipe",
            "description": "Crispy garlic chicken",
            "html": '<html><head><title>Blocked Recipe</title></head><script type="application/ld+json">{"@type":"Recipe"}</script></html>',
            "markdown": "",
            "source": "atlas-scraper",
        },
    )
    meta = clips.fetch_url_metadata("https://example.com/recipe")
    assert meta["title"] == "Blocked Recipe"
    assert clips.detect_clip_destination(url="https://example.com/recipe", title=meta["title"], html_text=meta["html_snippet"])[1] == "chef"


def test_chef_url_import_uses_atlas_scraper_on_403(tmp_path, monkeypatch):
    core_file = tmp_path / "stockpicker.db"
    chef_file = tmp_path / "chef.db"
    core_db.init_db(core_file)
    chef_db.init_chef_db(chef_file)
    cconn = core_db.get_connection(core_file)
    kconn = chef_db.get_chef_connection(chef_file)
    try:
        monkeypatch.setattr(chef_ingest, "validate_outbound_url", lambda u: u)
        monkeypatch.setattr(
            chef_ingest.requests,
            "get",
            lambda *a, **kw: SimpleNamespace(status_code=403, text="", encoding="utf-8"),
        )
        monkeypatch.setattr(atlas_scraper, "get_atlas_scraper_url", lambda: "http://127.0.0.1:8004")
        recipe_html = (
            '<html><script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Recipe","name":"Atlas Skillet Pasta",'
            '"recipeIngredient":["8 oz pasta","2 tbsp butter"],"recipeInstructions":["Boil pasta.","Toss with butter."]}'
            "</script></html>"
        )
        monkeypatch.setattr(
            atlas_scraper,
            "fetch_via_atlas_scraper",
            lambda url, **kw: {"url": url, "title": "Atlas Skillet Pasta", "description": "", "html": recipe_html, "markdown": "", "source": "atlas-scraper"},
        )
        draft = chef_ingest.scrape_recipe_from_url(cconn, kconn, "https://example.com/pasta")
        assert draft["title"] == "Atlas Skillet Pasta"
    finally:
        kconn.close()
        cconn.close()


def test_briefcase_rss_falls_back_to_atlas_scraper(monkeypatch):
    monkeypatch.setattr(sitroom_intel, "_record_feed_health", lambda *a, **kw: None)
    monkeypatch.setattr(
        sitroom_intel.requests,
        "get",
        lambda *a, **kw: SimpleNamespace(status_code=403, text="", encoding="utf-8"),
    )
    fake_rss = (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>Wire</title>'
        "<item><title>Missile strike alert near Strait of Hormuz</title>"
        "<link>https://example.com/1</link><description>Naval advisory issued.</description></item>"
        "</channel></rss>"
    )
    monkeypatch.setattr(
        atlas_scraper,
        "fetch_via_atlas_scraper",
        lambda url, **kw: {"url": url, "title": "", "description": "", "html": fake_rss, "markdown": "", "source": "atlas-scraper"},
    )
    items, failed = sitroom_intel._fetch_single_rss_feed(
        {"id": 1, "name": "TestWire", "url": "https://example.com/rss", "category": "osint", "theater": "global"}
    )
    assert failed is False
    assert len(items) == 1
    assert "Hormuz" in items[0]["title"]


def test_backup_vault_reports_external_atlas_timer_flag(tmp_path, monkeypatch):
    db_file = tmp_path / "stockpicker.db"
    monkeypatch.setattr(core_db, "DB_PATH", db_file)
    core_db.init_db(db_file)
    monkeypatch.setattr(backup_vault, "detect_external_atlas_backup_timer", lambda: True)
    conn = core_db.get_connection(db_file)
    try:
        payload = backup_vault.get_backup_status_payload(conn)
        assert payload["external_atlas_timer_active"] is True
    finally:
        conn.close()
