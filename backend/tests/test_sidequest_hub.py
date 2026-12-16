from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.sidequest import db as sq_db, router as sq_router, steam_hub
from app.core import database


@pytest.fixture
def sidequest_hub_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_sq_hub_core.db"
    sq_db_file = tmp_path / "test_sq_hub.db"
    maps_dir = tmp_path / "sq_hub_maps"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sq_db, "SIDEQUEST_DB_PATH", sq_db_file)
    monkeypatch.setattr(sq_router, "SIDEQUEST_MAPS_DIR", maps_dir)
    sq_db._SQ_INITIALIZED_PATHS.clear()
    database.init_db(core_db)
    sq_db.init_sidequest_db(sq_db_file)
    with TestClient(main.app) as client:
        yield core_db, sq_db_file, client


def test_local_acf_manifest_scan_and_sync_without_key(sidequest_hub_client, tmp_path, monkeypatch):
    _, _, client = sidequest_hub_client

    steamapps = tmp_path / "SteamLibrary" / "steamapps"
    common = steamapps / "common"
    (common / "Bellwright" / "Bellwright" / "Content" / "Paks").mkdir(parents=True)
    (common / "Bellwright" / "Bellwright" / "Content" / "Paks" / "pakchunk0-Windows.pak").write_bytes(b"pak")
    (common / "Baldur's Gate 3").mkdir(parents=True)
    (common / "Baldur's Gate 3" / "UnityPlayer.dll").write_bytes(b"unity")

    (steamapps / "appmanifest_1812450.acf").write_text(
        '"AppState"\n{\n  "appid" "1812450"\n  "name" "Bellwright"\n  "installdir" "Bellwright"\n  "SizeOnDisk" "21474836480"\n}\n',
        encoding="utf-8",
    )
    (steamapps / "appmanifest_1086940.acf").write_text(
        '"AppState"\n{\n  "appid" "1086940"\n  "name" "Baldur\'s Gate 3"\n  "installdir" "Baldur\'s Gate 3"\n  "SizeOnDisk" "150323855360"\n}\n',
        encoding="utf-8",
    )

    monkeypatch.setattr(steam_hub, "DEFAULT_STEAM_COMMON_DIRS", [str(common)])
    monkeypatch.setattr(steam_hub, "STEAM_VDF_PATH", tmp_path / "missing.vdf")

    r_sync = client.post("/api/sidequest/library/sync-local", json={})
    assert r_sync.status_code == 200, r_sync.text
    data = r_sync.json()
    assert data["installed_detected"] == 2
    assert data["added"] == 2
    assert data["web_api_synced"] is False

    by_title = {g["title"]: g for g in data["games"]}
    assert by_title["Bellwright"]["installed"] is True
    assert by_title["Bellwright"]["engine"] == "Unreal Engine"
    assert by_title["Bellwright"]["ue_pak_count"] == 1
    assert by_title["Bellwright"]["disk_size_gb"] == 20.0
    assert by_title["Bellwright"]["companion_game_id"] == "bellwright"
    assert by_title["Baldur's Gate 3"]["installed"] is True
    assert by_title["Baldur's Gate 3"]["disk_size_gb"] == 140.0

    # Curated lists should reflect Bellwright & BG3 now
    r_lists = client.get("/api/curated-lists/sidequest")
    assert r_lists.status_code == 200
    top50 = next(x for x in r_lists.json()["lists"] if x["slug"] == "top-50-pc-games")
    items = {it["title"]: it for it in top50["items"]}
    assert items["Baldur's Gate 3"]["match_state"] == "available"
    assert "Installed" in items["Baldur's Gate 3"]["match_label"]


def test_steam_web_api_sync_enrich_bulk_organize_and_promote(sidequest_hub_client, monkeypatch):
    _, _, client = sidequest_hub_client

    monkeypatch.setattr(steam_hub, "scan_local_steam_manifests", lambda extra_paths="": [
        {
            "steam_appid": 1086940,
            "title": "Baldur's Gate 3",
            "install_path": "D:/SteamLibrary/steamapps/common/Baldurs Gate 3",
            "engine": "Other",
            "ue_pak_count": 0,
        }
    ])

    def fake_resolve(api_key: str, raw_id: str) -> str:
        assert api_key == "test-steam-key"
        return "76561198000000042"

    def fake_owned(api_key: str, sid64: str):
        return [
            {
                "appid": 1086940,
                "name": "Baldur's Gate 3",
                "playtime_forever": 6420,
                "playtime_2weeks": 310,
                "rtime_last_played": 1700000000,
            },
            {
                "appid": 620,
                "name": "Portal 2",
                "playtime_forever": 480,
                "playtime_2weeks": 0,
                "rtime_last_played": 1650000000,
            },
            {
                "appid": 292030,
                "name": "The Witcher 3: Wild Hunt",
                "playtime_forever": 0,
                "playtime_2weeks": 0,
                "rtime_last_played": 0,
            },
        ]

    monkeypatch.setattr(steam_hub, "resolve_steam_id64", fake_resolve)
    monkeypatch.setattr(steam_hub, "fetch_steam_owned_games", fake_owned)

    r_sync = client.post(
        "/api/sidequest/library/sync-steam",
        json={"steam_api_key": "test-steam-key", "steam_id": "testplayer"},
    )
    assert r_sync.status_code == 200, r_sync.text
    sync_data = r_sync.json()
    assert sync_data["web_api_synced"] is True
    assert sync_data["total_owned"] == 3
    assert sync_data["settings"]["has_steam_api_key"] is True
    assert "steam_api_key" not in sync_data["settings"]  # never expose raw key!
    assert sync_data["settings"]["steam_id"] == "76561198000000042"

    by_title = {g["title"]: g for g in sync_data["games"]}
    bg3 = by_title["Baldur's Gate 3"]
    assert bg3["status"] == "playing"
    assert bg3["installed"] is True
    assert bg3["playtime_hours"] == 107.0

    witcher = by_title["The Witcher 3: Wild Hunt"]
    assert witcher["status"] == "backlog"

    # Enrich genres & reviews via mocked StoreBrowseService batch
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_store_items_batch",
        lambda api_key, appids: {
            aid: {
                "steam_appid": aid,
                "name": "",
                "genres": ["RPG", "Adventure"],
                "tags": ["Story Rich", "Fantasy"],
                "release_date": "2023-08-03",
                "is_coming_soon": False,
                "review_summary": "Overwhelmingly Positive",
                "review_pct": 96,
                "price_formatted": "$59.99",
                "discount_pct": 0,
                "header_image_url": "",
                "cover_image_url": "",
            }
            for aid in appids
        },
    )
    r_enrich = client.post("/api/sidequest/library/enrich", json={"limit": 10})
    assert r_enrich.status_code == 200
    assert r_enrich.json()["enriched_count"] == 3

    # Bulk update Portal 2 + Witcher 3 into a shelf & Completed/Next Up status
    portal_id = by_title["Portal 2"]["id"]
    witcher_id = witcher["id"]
    r_bulk = client.post(
        "/api/sidequest/library/bulk",
        json={
            "item_ids": [portal_id, witcher_id],
            "status": "next_up",
            "add_collection": "Essentials Queue",
            "add_tag": "Must Play",
        },
    )
    assert r_bulk.status_code == 200
    assert r_bulk.json()["updated_count"] == 2

    # Promote Witcher 3 to a full Companion Atlas (manual mode)
    r_prom = client.post(
        f"/api/sidequest/library/{witcher_id}/promote",
        json={"mode": "manual"},
    )
    assert r_prom.status_code == 200, r_prom.text
    prom_data = r_prom.json()
    assert prom_data["game_id"] == "the-witcher-3-wild-hunt"
    assert prom_data["library_item"]["companion_game_id"] == "the-witcher-3-wild-hunt"

    # Overview reflects Playing, Next Up, Genres, and Collections
    r_ov = client.get("/api/sidequest/hub/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["owned_count"] == 3
    assert ov["installed_count"] == 1
    assert "Essentials Queue" in ov["collections"]
    assert "RPG" in ov["genres"]


def test_wishlist_sync_and_ai_advisors(sidequest_hub_client, monkeypatch):
    _, _, client = sidequest_hub_client

    # Add a game manually + configure mocked key
    client.post(
        "/api/sidequest/library/settings",
        json={"steam_api_key": "secret-k", "steam_id": "76561198000000099"},
    )
    r_man = client.post(
        "/api/sidequest/library",
        json={
            "title": "Hades II",
            "steam_appid": 1145350,
            "status": "playing",
            "installed": True,
            "genres": ["Roguelike"],
        },
    )
    assert r_man.status_code == 200

    # Mock Steam Wishlist sync
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_wishlist_raw",
        lambda key, sid: [
            {"appid": 1245620, "priority": 1, "date_added": 1700000000},
            {"appid": 2358720, "priority": 2, "date_added": 1700100000},
        ],
    )
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_store_items_batch",
        lambda key, appids: {
            1245620: {
                "steam_appid": 1245620,
                "name": "Elden Ring",
                "genres": ["Action RPG"],
                "tags": ["Souls-like"],
                "release_date": "2022-02-24",
                "is_coming_soon": False,
                "review_summary": "Very Positive",
                "review_pct": 92,
                "price_formatted": "$35.99",
                "discount_pct": 40,
                "header_image_url": "https://example.com/er.jpg",
            },
            2358720: {
                "steam_appid": 2358720,
                "name": "Upcoming Sci-Fi Epic",
                "genres": ["RPG"],
                "tags": ["Sci-Fi"],
                "release_date": "TBA 2027",
                "is_coming_soon": True,
                "review_summary": "",
                "review_pct": None,
                "price_formatted": "",
                "discount_pct": 0,
                "header_image_url": "",
            },
        },
    )
    r_wish = client.post("/api/sidequest/wishlist/sync", json={})
    assert r_wish.status_code == 200, r_wish.text
    w_data = r_wish.json()
    assert w_data["synced_count"] == 2
    assert w_data["items"][0]["title"] == "Elden Ring"
    assert w_data["items"][0]["discount_pct"] == 40

    # Curated Lists shows Wishlisted (-40%) for Elden Ring
    top50 = next(
        x for x in client.get("/api/curated-lists/sidequest").json()["lists"] if x["slug"] == "top-50-pc-games"
    )
    items = {it["title"]: it for it in top50["items"]}
    assert items["Elden Ring"]["match_state"] == "available"
    assert items["Elden Ring"]["match_label"] == "Wishlist (-40%)"
    assert items["Elden Ring"]["matched_meta"]["image_url"] == "https://example.com/er.jpg"
    assert items["Hades II"]["match_state"] == "active"
    assert items["Hades II"]["match_label"] == "Playing"
    assert "/store_item_assets/steam/apps/1086940/" in items["Baldur's Gate 3"]["matched_meta"]["image_url"]

    # Play Tonight respects include_curated_lists toggle & AI Organizer returns shelves
    tonight_prompts = []

    def fake_sq_llm(core_conn, prompt, **kwargs):
        tonight_prompts.append(prompt)
        if "shelves" in prompt:
            return (
                {
                    "summary": "Grouped into 1 clean shelf",
                    "shelves": [{"name": "Quick Action Runs", "description": "Fast runs", "game_ids": [r_man.json()["id"]]}],
                    "status_suggestions": [],
                },
                "mock-gemini",
            )
        return (
            {
                "mood_summary": "Crisp action night",
                "picks": [
                    {
                        "library_id": r_man.json()["id"],
                        "title": "Hades II",
                        "reason": "Installed and active.",
                        "session_fit": "45m run",
                    }
                ],
            },
            "mock-gemini",
        )

    monkeypatch.setattr(steam_hub, "_call_sidequest_llm_json", fake_sq_llm)

    r_on = client.post("/api/sidequest/ai/tonight", json={"mood": "action", "include_curated_lists": True})
    assert r_on.status_code == 200
    assert "Curated Canon Lists Signal" in tonight_prompts[-1]
    assert r_on.json()["picks"][0]["title"] == "Hades II"

    r_off = client.post("/api/sidequest/ai/tonight", json={"mood": "action", "include_curated_lists": False})
    assert r_off.status_code == 200
    assert "Curated Canon Lists Signal" not in tonight_prompts[-1]

    r_org = client.post("/api/sidequest/ai/organize", json={"scope": "all"})
    assert r_org.status_code == 200
    assert r_org.json()["shelves"][0]["name"] == "Quick Action Runs"


def test_wave1_intel_pcgw_achievements_news_and_wave2_igdb(sidequest_hub_client, monkeypatch):
    _, _, client = sidequest_hub_client

    client.post(
        "/api/sidequest/library/settings",
        json={"steam_api_key": "steam-key", "steam_id": "76561198000000123"},
    )
    r_game = client.post(
        "/api/sidequest/library",
        json={
            "title": "The Witcher 3: Wild Hunt",
            "steam_appid": 292030,
            "status": "playing",
            "installed": True,
        },
    )
    assert r_game.status_code == 200
    item_id = r_game.json()["id"]

    # Track live intel call counts to verify caching
    calls = {"players": 0, "news": 0, "ach": 0, "pcgw": 0}

    def fake_players(aid):
        calls["players"] += 1
        return 14320

    def fake_news(aid, count=5):
        calls["news"] += 1
        return [
            {
                "gid": "901",
                "title": "Next-Gen Hotfix — Patch 4.04",
                "url": "https://store.steampowered.com/news/app/292030",
                "feedlabel": "Community Announcements",
                "date_iso": "2026-11-01T12:00:00+00:00",
                "excerpt": "Stability improvements and controller fixes.",
            }
        ]

    def fake_ach(api_key, sid, aid):
        calls["ach"] += 1
        return {
            "unlocked": 42,
            "total": 78,
            "pct": 53.8,
            "rarest_unlocked": [
                {
                    "apiname": "WALKED_THE_PATH",
                    "name": "Walked the Path",
                    "description": "Finish on Death March!",
                    "unlock_time": "2026-10-12T10:00:00+00:00",
                    "global_pct": 4.2,
                }
            ],
        }

    def fake_pcgw(aid):
        calls["pcgw"] += 1
        return {
            "page_name": "The Witcher 3: Wild Hunt",
            "wiki_url": "https://www.pcgamingwiki.com/wiki/The_Witcher_3:_Wild_Hunt",
            "engines": ["REDengine 3"],
            "developers": ["CD Projekt Red"],
        }

    monkeypatch.setattr(steam_hub, "fetch_steam_current_players", fake_players)
    monkeypatch.setattr(steam_hub, "fetch_steam_news", fake_news)
    monkeypatch.setattr(steam_hub, "fetch_steam_player_achievements", fake_ach)
    monkeypatch.setattr(steam_hub, "fetch_pcgamingwiki_info", fake_pcgw)
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_screenshots",
        lambda key, aid, limit=8: [
            f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/ss_shot1.jpg"
        ],
    )
    monkeypatch.setattr(steam_hub, "_rate_pause", lambda s: None)

    r_intel1 = client.get(f"/api/sidequest/library/{item_id}/intel")
    assert r_intel1.status_code == 200, r_intel1.text
    d1 = r_intel1.json()
    assert d1["current_players"] == 14320
    assert d1["achievements"]["pct"] == 53.8
    assert d1["library_item"]["achievements_pct"] == 53.8
    assert d1["pcgw"]["engines"] == ["REDengine 3"]
    assert d1["news"][0]["title"] == "Next-Gen Hotfix — Patch 4.04"
    assert len(d1["screenshots"]) == 1
    assert "/store_item_assets/steam/apps/292030/ss_shot1.jpg" in d1["screenshots"][0]
    assert calls == {"players": 1, "news": 1, "ach": 1, "pcgw": 1}

    # Second call uses sq_game_intel_cache without hitting external APIs
    r_intel2 = client.get(f"/api/sidequest/library/{item_id}/intel")
    assert r_intel2.status_code == 200
    assert len(r_intel2.json()["screenshots"]) == 1
    assert calls == {"players": 1, "news": 1, "ach": 1, "pcgw": 1}

    # Hub recent news pulls cached/fresh patch notes with header artwork
    r_hub_news = client.get("/api/sidequest/hub/news")
    assert r_hub_news.status_code == 200
    assert r_hub_news.json()["items"][0]["game_title"] == "The Witcher 3: Wild Hunt"
    assert "/store_item_assets/steam/apps/292030/" in r_hub_news.json()["items"][0]["header_image_url"]

    # Mock Twitch OAuth2 + IGDB Apicalypse calls cleanly
    class FakeResp:
        def __init__(self, payload, status_code=200):
            self._payload = payload
            self.status_code = status_code
            self.encoding = None

        def json(self):
            return self._payload

    def fake_post(url, data=None, headers=None, timeout=None):
        if "id.twitch.tv/oauth2/token" in url:
            return FakeResp({"access_token": "tok-abc", "expires_in": 7200})
        if "/v4/external_games" in url:
            return FakeResp([{"uid": "292030", "game": 1942, "external_game_source": 1}])
        if "/v4/games" in url:
            return FakeResp(
                [
                    {
                        "id": 1942,
                        "name": "The Witcher 3: Wild Hunt",
                        "summary": "Monster hunter saga — across the Continent.",
                        "aggregated_rating": 92.6,
                        "franchises": [{"name": "The Witcher"}],
                        "genres": [{"name": "Role-playing (RPG)"}],
                        "game_modes": [{"name": "Single player"}],
                    }
                ]
            )
        if "/v4/game_time_to_beats" in url:
            return FakeResp([{"game": 1942, "hastily": 108000, "normally": 185400, "completely": 622800}])
        return FakeResp([])

    monkeypatch.setattr(steam_hub.requests, "post", fake_post)

    r_igdb = client.post(
        "/api/sidequest/library/enrich-igdb",
        json={"limit": 10, "igdb_client_id": "tw-cid", "igdb_client_secret": "tw-secret"},
    )
    assert r_igdb.status_code == 200, r_igdb.text
    igdb_res = r_igdb.json()
    assert igdb_res["matched_count"] == 1
    assert igdb_res["settings"]["has_igdb_credentials"] is True
    assert "igdb_client_secret" not in igdb_res["settings"]

    r_lib = client.get("/api/sidequest/library")
    assert r_lib.status_code == 200
    lib_data = r_lib.json()
    assert "The Witcher" in lib_data["franchises"]
    w3 = next(g for g in lib_data["games"] if g["steam_appid"] == 292030)
    assert w3["critic_score"] == 93
    assert w3["franchise"] == "The Witcher"
    assert w3["ttb_normally_hr"] == 51.5
    assert w3["ttb_completely_hr"] == 173.0
    assert w3["achievements_pct"] == 53.8


def test_delisted_and_no_ach_guards_plus_background_enrich_job(sidequest_hub_client, monkeypatch):
    _, sq_db_file, client = sidequest_hub_client

    client.post(
        "/api/sidequest/library/settings",
        json={
            "steam_api_key": "k-1",
            "steam_id": "76561198000000777",
            "igdb_client_id": "cid",
            "igdb_client_secret": "csec",
        },
    )
    # Seed 2 played games: one delisted/unavailable on Store & 0 achievements, one valid
    r_a = client.post("/api/sidequest/library", json={"title": "Delisted Game", "steam_appid": 9999991})
    r_b = client.post("/api/sidequest/library", json={"title": "Portal 2", "steam_appid": 620})
    assert r_a.status_code == 200 and r_b.status_code == 200

    # Mark both played > 0 so achievement batch checks them
    with sq_db.get_sidequest_connection(sq_db_file) as c:
        c.execute("UPDATE sq_library_games SET playtime_forever_min = 120")
        c.commit()

    monkeypatch.setattr(steam_hub, "_rate_pause", lambda s: None)
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_store_items_batch",
        lambda key, appids: {
            620: {
                "steam_appid": 620,
                "name": "Portal 2",
                "genres": ["Puzzle"],
                "tags": ["Co-op"],
                "release_date": "2011-04-19",
                "is_coming_soon": False,
                "review_summary": "Overwhelmingly Positive",
                "review_pct": 99,
                "price_formatted": "$9.99",
                "discount_pct": 0,
                "header_image_url": "",
                "cover_image_url": "",
                "short_description": "",
                "developers": ["Valve"],
                "game_modes": ["Single-player", "Co-op"],
                "steam_deck_compat": "verified",
            }
        }
        if 620 in appids
        else {},
    )
    monkeypatch.setattr(steam_hub, "get_igdb_access_token", lambda conn, **kw: ("cid", "tok"))
    monkeypatch.setattr(
        steam_hub,
        "fetch_igdb_metadata_batch",
        lambda cid, tok, appids: {
            620: {
                "igdb_id": 72,
                "critic_score": 95,
                "franchise": "Portal",
                "summary": "",
                "genres": ["Puzzle"],
                "game_modes": ["Single player"],
                "ttb_hastily_hr": 6.0,
                "ttb_normally_hr": 8.5,
                "ttb_completely_hr": 21.0,
            }
        }
        if 620 in appids
        else {},
    )
    monkeypatch.setattr(
        steam_hub,
        "fetch_steam_player_achievements",
        lambda key, sid, aid: {"unlocked": 30, "total": 51, "pct": 58.8, "rarest_unlocked": []}
        if aid == 620
        else None,
    )

    # Trigger background enrichment job directly against test db_path
    st0 = steam_hub.start_enrichment_job(db_path=sq_db_file)
    assert "steam_total" in st0
    if steam_hub._JOB_THREAD is not None:
        steam_hub._JOB_THREAD.join(timeout=5.0)

    r_status = client.get("/api/sidequest/library/enrich-job")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["running"] is False
    assert st["steam_done"] == 2
    assert st["igdb_done"] == 2
    assert st["ach_done"] == 2  # both stamped (0 for delisted, 51 for Portal 2)

    games = {g["steam_appid"]: g for g in client.get("/api/sidequest/library").json()["games"]}
    assert games[9999991]["enriched_at"] != ""
    assert games[9999991]["achievements_pct"] is None
    assert games[620]["steam_deck_compat"] == "verified"
    assert games[620]["franchise"] == "Portal"
    assert games[620]["achievements_pct"] == 58.8

    # Stop endpoint returns clean non-error response
    r_stop = client.post("/api/sidequest/library/enrich-job/stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["stop_requested"] is True


def test_steam_cdn_url_repair_hero_backfill_and_companion_art(sidequest_hub_client):
    _, sq_db_file, client = sidequest_hub_client

    # Helpers always emit store_item_assets path and rewrite legacy bare URLs
    assert "/store_item_assets/steam/apps/1623730/header.jpg" in steam_hub._steam_header_url(1623730)
    assert "/store_item_assets/steam/apps/1623730/library_600x900_2x.jpg" in steam_hub._steam_cover_url(1623730)
    assert "/store_item_assets/steam/apps/1623730/library_hero.jpg" in steam_hub._steam_hero_url(1623730)
    extracted = steam_hub._extract_store_asset_url(
        {
            "asset_url_format": "steam/apps/1374490/${FILENAME}?t=123",
            "library_hero_2x": "abc/library_hero_2x.jpg",
        },
        ("library_hero_2x", "library_hero"),
        "",
    )
    assert extracted == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1374490/abc/library_hero_2x.jpg?t=123"

    # Seed legacy bare URLs in library and wishlist, then run init_sidequest_db()
    with sq_db.get_sidequest_connection(sq_db_file) as c:
        c.execute(
            """
            INSERT INTO sq_library_games (
                steam_appid, title, title_norm, platform, header_image_url, cover_image_url, hero_image_url,
                companion_game_id, created_at, updated_at
            ) VALUES (
                1812450, 'Bellwright', 'bellwright', 'steam',
                'https://shared.fastly.steamstatic.com/steam/apps/1812450/header.jpg',
                'https://shared.fastly.steamstatic.com/steam/apps/1812450/library_600x900_2x.jpg',
                '', 'bellwright', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
            )
            """
        )
        c.execute(
            """
            INSERT INTO sq_wishlist_items (
                steam_appid, title, title_norm, header_image_url, updated_at
            ) VALUES (
                1245620, 'Elden Ring', 'elden ring',
                'https://shared.fastly.steamstatic.com/steam/apps/1245620/header.jpg',
                '2026-01-01T00:00:00Z'
            )
            """
        )
        c.commit()

    sq_db.init_sidequest_db(sq_db_file)

    r_lib = client.get("/api/sidequest/library")
    assert r_lib.status_code == 200
    bell = next(g for g in r_lib.json()["games"] if g["steam_appid"] == 1812450)
    assert bell["header_image_url"] == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1812450/header.jpg"
    assert bell["cover_image_url"] == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1812450/library_600x900_2x.jpg"
    assert bell["hero_image_url"] == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1812450/library_hero.jpg"

    r_wish = client.get("/api/sidequest/wishlist")
    assert r_wish.status_code == 200
    er = next(w for w in r_wish.json()["items"] if w["steam_appid"] == 1245620)
    assert er["header_image_url"] == "https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/1245620/header.jpg"

    r_ov = client.get("/api/sidequest/hub/overview")
    assert r_ov.status_code == 200
    comp_bell = next(g for g in r_ov.json()["companion_games"] if g["id"] == "bellwright")
    assert "/store_item_assets/steam/apps/1812450/" in comp_bell["header_image_url"]
