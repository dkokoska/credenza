from __future__ import annotations

import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.sidequest import (
    db as sq_db,
    mapgenie_catalog,
    recon,
    router as sq_router,
    steam_hub,
    taste_matrix,
    video_zone,
)
from app.core import database


@pytest.fixture
def sq_client(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    core_db = tmp_path / "test_sq_enh_core.db"
    sq_db_file = tmp_path / "test_sq_enh.db"
    maps_dir = tmp_path / "sq_enh_maps"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sq_db, "SIDEQUEST_DB_PATH", sq_db_file)
    monkeypatch.setattr(sq_router, "SIDEQUEST_MAPS_DIR", maps_dir)
    sq_db._SQ_INITIALIZED_PATHS.clear()
    video_zone.invalidate_sidequest_video_cache()
    database.init_db(core_db)
    sq_db.init_sidequest_db(sq_db_file)
    with TestClient(main.app) as client:
        yield core_db, sq_db_file, client


def test_mapgenie_catalog_matching_and_sweep(sq_client):
    _, sq_db_file, client = sq_client
    assert mapgenie_catalog.match_mapgenie_for_title("Bellwright") is None
    assert mapgenie_catalog.match_mapgenie_for_title("Soulmask") is None
    er = mapgenie_catalog.match_mapgenie_for_title("Elden Ring")
    assert er is not None and "mapgenie.io/elden-ring" in er["url"]
    assert mapgenie_catalog.match_mapgenie_for_title("Red Dead Redemption 2") is not None

    # Roman numeral / subtitle normalization
    witcher = mapgenie_catalog.match_mapgenie_for_title("The Witcher III: Wild Hunt - Complete Edition")
    assert witcher is not None and "witcher" in witcher["url"]

    # Insert library rows and sweep
    conn = sq_db.get_sidequest_connection(sq_db_file)
    try:
        conn.execute(
            "INSERT INTO sq_library_games (title, title_norm, steam_appid, status, created_at, updated_at) VALUES (?, ?, ?, 'backlog', '2026-01-01', '2026-01-01')",
            ("Enshrouded", "enshrouded", 1203620),
        )
        conn.execute(
            "INSERT INTO sq_library_games (title, title_norm, steam_appid, status, created_at, updated_at) VALUES (?, ?, ?, 'backlog', '2026-01-01', '2026-01-01')",
            ("Soulmask", "soulmask", 2646460),
        )
        conn.commit()
    finally:
        conn.close()

    r = client.post("/api/sidequest/library/mapgenie-sweep")
    assert r.status_code == 200
    body = r.json()
    assert body["matched_library"] >= 1
    assert body["updated_library"] >= 1

    # Verify Enshrouded got mapgenie_url and promoting auto-fills map_embed_url
    lib_resp = client.get("/api/sidequest/library")
    assert lib_resp.status_code == 200
    by_title = {g["title"]: g for g in lib_resp.json()["games"]}
    assert "mapgenie.io/enshrouded" in (by_title["Enshrouded"].get("mapgenie_url") or "")
    assert not (by_title["Soulmask"].get("mapgenie_url") or "")

    ens_id = by_title["Enshrouded"]["id"]
    pr = client.post(f"/api/sidequest/library/{ens_id}/promote", json={"mode": "manual"})
    assert pr.status_code == 200
    game = pr.json()["workspace"]["game"]
    assert "mapgenie.io/enshrouded" in (game.get("map_embed_url") or "")


def test_pre_import_recon_with_mocked_wiki_and_local_dir(sq_client, tmp_path, monkeypatch):
    _, _, client = sq_client
    game_dir = tmp_path / "MockUE5Game"
    (game_dir / "Content" / "Paks").mkdir(parents=True)
    (game_dir / "Content" / "Paks" / "Mock-Windows.pak").write_bytes(b"pakdata")

    monkeypatch.setattr(
        recon,
        "probe_wiki_sources",
        lambda name: {
            "found": True,
            "best": {"host": "wiki.gg", "url": "https://enshrouded.wiki.gg", "article_count": 4200},
            "sources": [{"host": "wiki.gg", "url": "https://enshrouded.wiki.gg", "article_count": 4200}],
        },
    )

    r = client.post(
        "/api/sidequest/recon",
        json={
            "game_name": "Enshrouded",
            "install_path": str(game_dir),
            "deep_ue_peek": False,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["mapgenie"]["found"] is True
    assert data["wiki"]["found"] is True
    assert data["wiki"]["best"]["article_count"] == 4200
    assert len(data["what_you_can_grab"]) >= 2
    assert data["verdict_badge"]


def test_youtube_search_parser_toggle_cache_and_quest_pin(sq_client, monkeypatch):
    _, sq_db_file, client = sq_client

    fake_yt_json = {
        "contents": {
            "twoColumnSearchResultsRenderer": {
                "primaryContents": {
                    "sectionListRenderer": {
                        "contents": [
                            {
                                "itemSectionRenderer": {
                                    "contents": [
                                        {
                                            "videoRenderer": {
                                                "videoId": "abcDEF12345",
                                                "title": {"runs": [{"text": "Crimson Desert Prologue Walkthrough"}]},
                                                "ownerText": {"runs": [{"text": "Fextralife"}]},
                                                "lengthText": {"simpleText": "14:22"},
                                                "shortViewCountText": {"simpleText": "82K views"},
                                                "publishedTimeText": {"simpleText": "3 days ago"},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "abcDEF12345",  # duplicate should dedupe
                                                "title": {"runs": [{"text": "Duplicate"}]},
                                            }
                                        },
                                        {
                                            "videoRenderer": {
                                                "videoId": "xyz98765432",
                                                "title": {"simpleText": "Hidden Shrine Location"},
                                                "longBylineText": {"runs": [{"text": "Mortismal"}]},
                                                "lengthText": {"simpleText": "05:10"},
                                            }
                                        },
                                    ]
                                }
                            }
                        ]
                    }
                }
            }
        }
    }
    html = f"<html><script>var ytInitialData = {json.dumps(fake_yt_json)};</script></html>"
    parsed = video_zone.parse_youtube_search_html(html, limit=4)
    assert len(parsed) == 2
    assert parsed[0]["video_id"] == "abcDEF12345"
    assert parsed[0]["channel_name"] == "Fextralife"
    assert parsed[0]["duration_text"] == "14:22"

    # Seed crimson-desert and another game to verify per-game default toggle
    conn = sq_db.get_sidequest_connection(sq_db_file)
    try:
        conn.execute(
            "INSERT INTO sq_games (id, name, world_name, genre, accent, regions_json, stages_json, created_at, updated_at) "
            "VALUES ('crimson-desert', 'Crimson Desert', 'Pywel', 'Action RPG', 'amber', '[]', '[]', '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO sq_games (id, name, world_name, genre, accent, regions_json, stages_json, created_at, updated_at) "
            "VALUES ('other-game', 'Other Game', 'World', 'RPG', 'amber', '[]', '[]', '2026-01-01', '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO sq_quests (id, game_id, title, quest_type, act_or_group, region, status, steps_json, sort_order) "
            "VALUES ('q-cd-1', 'crimson-desert', 'Pywel Prologue', 'main', 'Act I', 'Pywel', 'active', '[]', 1)"
        )
        conn.commit()
    finally:
        conn.close()

    assert client.get("/api/sidequest/games/crimson-desert/quest-videos/settings").json()["enabled"] is True
    assert client.get("/api/sidequest/games/other-game/quest-videos/settings").json()["enabled"] is False
    put_r = client.put("/api/sidequest/games/other-game/quest-videos/settings", json={"enabled": True})
    assert put_r.status_code == 200 and put_r.json()["enabled"] is True

    # Caching check via call counter
    calls = {"count": 0}

    def fake_fetch(query: str) -> str:
        calls["count"] += 1
        return html

    monkeypatch.setattr(video_zone, "_fetch_youtube_search_html", fake_fetch)

    v1 = client.get("/api/sidequest/games/crimson-desert/quests/q-cd-1/videos")
    assert v1.status_code == 200
    assert v1.json()["cached"] is False
    assert len(v1.json()["videos"]) == 2
    assert calls["count"] == 1

    v2 = client.get("/api/sidequest/games/crimson-desert/quests/q-cd-1/videos")
    assert v2.status_code == 200
    assert v2.json()["cached"] is True
    assert calls["count"] == 1

    # Pin walkthrough onto quest via PATCH
    pin_r = client.patch(
        "/api/sidequest/quests/q-cd-1",
        json={
            "video_id": "abcDEF12345",
            "video_url": "https://www.youtube.com/watch?v=abcDEF12345",
            "video_title": "Crimson Desert Prologue Walkthrough",
        },
    )
    assert pin_r.status_code == 200
    assert pin_r.json()["video_id"] == "abcDEF12345"


def test_taste_matrix_hydration_dna_and_discovery(sq_client, monkeypatch):
    _, sq_db_file, client = sq_client

    # Deterministic mapper
    mechs = taste_matrix.derive_game_mechanics(
        genres=["Role-playing (RPG)", "Adventure"],
        keywords=["open world", "crafting", "base building"],
        themes=["Survival", "Fantasy"],
        perspectives=["Third person"],
        game_modes=["Single player", "Co-operative"],
        ttb_normally_hr=65,
    )
    for expected in ("open_world", "survival_crafting", "base_building", "dark_fantasy", "epic_campaign", "coop_multiplayer", "third_person"):
        assert expected in mechs

    conn = sq_db.get_sidequest_connection(sq_db_file)
    try:
        conn.execute(
            """
            INSERT INTO sq_library_games
            (title, title_norm, steam_appid, igdb_id, playtime_forever_min, installed, status, user_rating, taste_stance, created_at, updated_at)
            VALUES ('Enshrouded', 'enshrouded', 1203620, 1001, 20160, 1, 'playing', 5, 'loved', '2026-01-01', '2026-01-01')
            """
        )
        conn.execute(
            """
            INSERT INTO sq_library_games
            (title, title_norm, steam_appid, igdb_id, playtime_forever_min, installed, status, user_rating, taste_stance, created_at, updated_at)
            VALUES ('Bounced Shooter', 'bounced shooter', 999999, 1002, 120, 0, 'shelved', 1, 'bounced', '2026-01-01', '2026-01-01')
            """
        )
        conn.execute(
            """
            INSERT INTO sq_library_games
            (title, title_norm, steam_appid, igdb_id, playtime_forever_min, installed, status, created_at, updated_at)
            VALUES ('Unplayed Gem', 'unplayed gem', 123456, 1003, 0, 1, 'backlog', '2026-01-01', '2026-01-01')
            """
        )
        conn.commit()
    finally:
        conn.close()

    def fake_igdb_post(conn_arg, apicalypse: str):
        if "where id = (1001,1002,1003)" in apicalypse:
            return [
                {
                    "id": 1001,
                    "genres": [{"name": "Role-playing (RPG)"}],
                    "themes": [{"name": "Survival"}, {"name": "Fantasy"}],
                    "keywords": [{"name": "open world"}, {"name": "base building"}, {"name": "crafting"}],
                    "player_perspectives": [{"name": "Third person"}],
                    "game_modes": [{"name": "Co-operative"}],
                    "similar_games": [1003, 2001],
                    "summary": "Voxel survival RPG.",
                },
                {
                    "id": 1002,
                    "genres": [{"name": "Shooter"}],
                    "themes": [],
                    "keywords": [{"name": "extraction"}],
                    "player_perspectives": [{"name": "First person"}],
                    "game_modes": [{"name": "Multiplayer"}],
                    "similar_games": [],
                    "summary": "Hardcore extraction shooter.",
                },
                {
                    "id": 1003,
                    "genres": [{"name": "Role-playing (RPG)"}],
                    "themes": [{"name": "Survival"}, {"name": "Fantasy"}],
                    "keywords": [{"name": "open world"}, {"name": "crafting"}],
                    "player_perspectives": [{"name": "Third person"}],
                    "game_modes": [{"name": "Single player"}],
                    "similar_games": [],
                    "summary": "Cozy crafting adventure.",
                },
            ]
        # Discovery call returning one owned game (1001) and one unowned game (2001)
        return [
            {
                "id": 1001,
                "name": "Enshrouded",
                "genres": [{"name": "Role-playing (RPG)"}],
                "themes": [{"name": "Survival"}],
                "keywords": [{"name": "open world"}],
                "total_rating": 88,
            },
            {
                "id": 2001,
                "name": "Valheim Next",
                "genres": [{"name": "Role-playing (RPG)"}],
                "themes": [{"name": "Survival"}, {"name": "Fantasy"}],
                "keywords": [{"name": "open world"}, {"name": "base building"}, {"name": "crafting"}],
                "total_rating": 91,
                "first_release_date": 1767225600,
                "summary": "Unowned Nordic survival crafting adventure.",
            },
        ]

    monkeypatch.setattr(taste_matrix, "_igdb_post_games", fake_igdb_post)
    monkeypatch.setattr(taste_matrix, "_fetch_steamspy_tags", lambda appid: ["Open World Survival Craft", "Base Building"])

    hr = client.post(
        "/api/sidequest/taste/hydrate",
        json={"include_igdb": True, "include_steamspy": True, "steamspy_limit": 5},
    )
    assert hr.status_code == 200
    hdata = hr.json()
    assert hdata["igdb_updated"] == 3
    assert hdata["steamspy_updated"] == 3
    assert hdata["mechanics_recomputed"] == 3

    pr = client.get("/api/sidequest/taste/profile")
    assert pr.status_code == 200
    pdata = pr.json()
    dna_by_id = {d["id"]: d["score"] for d in pdata["dna_ranking"]}
    assert dna_by_id["open_world"] > 0
    assert dna_by_id["extraction_risk"] < 0
    assert any(g["title"] == "Unplayed Gem" for g in pdata["top_backlog_gems"])

    # Discover excluding extraction_risk, verifying owned 1001 excluded from IGDB results
    dr = client.post(
        "/api/sidequest/taste/discover",
        json={
            "want_mechanics": ["open_world", "base_building"],
            "exclude_mechanics": ["extraction_risk"],
            "scope": "igdb",
        },
    )
    assert dr.status_code == 200
    ddata = dr.json()
    assert ddata["igdb_live_used"] is True
    titles = [x["title"] for x in ddata["results"]]
    assert "Valheim Next" in titles
    assert "Enshrouded" not in titles
