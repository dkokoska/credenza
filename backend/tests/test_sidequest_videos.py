from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.apps.sidequest import db as sq_db, router as sq_router, steam_hub, video_zone
from app.core import database


@pytest.fixture
def video_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_sq_vid_core.db"
    sq_db_file = tmp_path / "test_sq_vid.db"
    maps_dir = tmp_path / "sq_vid_maps"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(sq_db, "SIDEQUEST_DB_PATH", sq_db_file)
    monkeypatch.setattr(sq_router, "SIDEQUEST_MAPS_DIR", maps_dir)
    sq_db._SQ_INITIALIZED_PATHS.clear()
    video_zone.invalidate_sidequest_video_cache()
    video_zone._TWITCH_GAMES_CACHE.clear()
    database.init_db(core_db)
    sq_db.init_sidequest_db(sq_db_file)
    with TestClient(main.app) as client:
        yield core_db, sq_db_file, client


def test_starter_channels_seed_once_and_crud(video_client, monkeypatch):
    _, sq_db_file, client = video_client

    r0 = client.get("/api/sidequest/videos/channels")
    assert r0.status_code == 200
    channels = r0.json()["channels"]
    assert len(channels) == 9
    assert {c["name"] for c in channels} >= {"Skill Up", "Gameranx", "Digital Foundry", "Mortismal Gaming"}

    # Delete all channels & re-run init_sidequest_db() -> should NOT re-seed deleted starter pack
    for ch in channels:
        assert client.delete(f"/api/sidequest/videos/channels/{ch['channel_id']}").status_code == 200

    sq_db._SQ_INITIALIZED_PATHS.clear()
    sq_db.init_sidequest_db(sq_db_file)
    assert client.get("/api/sidequest/videos/channels").json()["channels"] == []

    # Add custom channel, toggle mute, delete
    monkeypatch.setattr(
        video_zone,
        "resolve_youtube_channel",
        lambda q: ("UC1234567890123456789012", "CohhCarnage", "@CohhCarnage"),
    )
    r_add = client.post(
        "/api/sidequest/videos/channels",
        json={"query": "@CohhCarnage", "category": "Creators"},
    )
    assert r_add.status_code == 200
    created = r_add.json()
    assert created["name"] == "CohhCarnage"
    assert created["enabled"] is True

    r_mute = client.patch(
        f"/api/sidequest/videos/channels/{created['channel_id']}",
        json={"enabled": False, "category": "Guides & RPG"},
    )
    assert r_mute.status_code == 200
    assert r_mute.json()["enabled"] is False
    assert r_mute.json()["category"] == "Guides & RPG"


def test_unified_video_feed_matching_trailers_twitch_and_watch_later(video_client, monkeypatch):
    _, sq_db_file, client = video_client

    # Seed owned + playing + wishlist games, including short common-word title to verify false-positive guard
    assert (
        client.post(
            "/api/sidequest/library",
            json={"title": "Palworld", "steam_appid": 1623730, "status": "playing", "installed": True},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/sidequest/library",
            json={"title": "Home", "steam_appid": 215670, "status": "backlog"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/sidequest/wishlist",
            json={"title": "Elden Ring", "steam_appid": 1245620, "discount_pct": 40},
        ).status_code
        == 200
    )

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <yt:videoId>dQw4w9WgXcQ</yt:videoId>
        <title>Palworld 1.0 Massive Review &amp; Base Tips</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=dQw4w9WgXcQ"/>
        <published>2026-12-10T18:00:00+00:00</published>
        <media:group><media:thumbnail url="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"/></media:group>
      </entry>
      <entry>
        <yt:videoId>abc12345678</yt:videoId>
        <title>Best Home Console Controllers of 2026</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=abc12345678"/>
        <published>2026-12-09T12:00:00+00:00</published>
        <media:group><media:thumbnail url="https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"/></media:group>
      </entry>
    </feed>"""

    class FakeResp:
        def __init__(self, status_code=200, text="", json_data=None):
            self.status_code = status_code
            self.text = text
            self._json = json_data
            self.encoding = "utf-8"

        def json(self):
            return self._json

    steam_trailer_calls = {"n": 0}

    def fake_get(url, headers=None, params=None, timeout=None):
        if "youtube.com/feeds/videos.xml" in url:
            if "UCZ7AeeVbyslLM_8-nVy2B8Q" in url:
                return FakeResp(200, text=atom_xml)
            return FakeResp(200, text="<feed xmlns='http://www.w3.org/2005/Atom'></feed>")
        if "IStoreBrowseService/GetItems" in url:
            steam_trailer_calls["n"] += 1
            return FakeResp(
                200,
                json_data={
                    "response": {
                        "store_items": [
                            {
                                "appid": 1623730,
                                "trailers": {
                                    "highlights": [
                                        {
                                            "trailer_id": 1248102289,
                                            "trailer_name": "Palworld Launch Trailer",
                                            "adaptive_trailers": [
                                                {
                                                    "encoding": "hls_h264",
                                                    "cdn_path": "1623730/1248102289/hls_264_master.m3u8",
                                                }
                                            ],
                                            "microtrailer": [
                                                {
                                                    "type": "video/mp4",
                                                    "filename": "1623730/1248102289/microtrailer.mp4",
                                                }
                                            ],
                                            "screenshot_medium": "257373728/movie_600x337.jpg",
                                        }
                                    ]
                                },
                            },
                            {
                                "appid": 1245620,
                                "trailers": {
                                    "highlights": [
                                        {
                                            "trailer_id": 999001,
                                            "trailer_name": "Elden Ring Overview Trailer",
                                            "adaptive_trailers": [],
                                            "microtrailer": [
                                                {
                                                    "type": "video/mp4",
                                                    "filename": "1245620/999001/microtrailer.mp4",
                                                }
                                            ],
                                            "screenshot_medium": "999001/movie_600x337.jpg",
                                        }
                                    ]
                                },
                            },
                        ]
                    }
                },
            )
        if "api.twitch.tv/helix/games" in url:
            return FakeResp(200, json_data={"data": [{"id": "1036710512", "name": "Palworld"}]})
        if "api.twitch.tv/helix/streams" in url:
            return FakeResp(
                200,
                json_data={
                    "data": [
                        {
                            "id": "stream-1",
                            "user_id": "u1",
                            "user_login": "palstreamer",
                            "user_name": "PalStreamer",
                            "game_name": "Palworld",
                            "title": "Feybreak Boss Raid Live!",
                            "viewer_count": 412,
                            "started_at": "2026-12-14T20:00:00Z",
                            "thumbnail_url": "https://static-cdn.jtvnw.net/previews-ttv/live_user_pal-{width}x{height}.jpg",
                            "language": "en",
                        }
                    ]
                },
            )
        if "api.twitch.tv/helix/clips" in url:
            return FakeResp(
                200,
                json_data={
                    "data": [
                        {
                            "id": "ClipXYZ123",
                            "broadcaster_id": "u1",
                            "broadcaster_name": "PalStreamer",
                            "title": "Insane Jetragon Catch",
                            "view_count": 15200,
                            "duration": 29.4,
                            "created_at": "2026-12-13T15:00:00Z",
                            "thumbnail_url": "https://clips-media-assets2.twitch.tv/clip.jpg",
                            "url": "https://clips.twitch.tv/ClipXYZ123",
                        }
                    ]
                },
            )
        return FakeResp(404)

    monkeypatch.setattr(video_zone.requests, "get", fake_get)
    monkeypatch.setattr(steam_hub, "_rate_pause", lambda s: None)

    # First check Twitch graceful unconfigured state before setting credentials
    r_tw_unconf = client.get("/api/sidequest/videos/feed?tab=twitch")
    assert r_tw_unconf.status_code == 200
    assert r_tw_unconf.json()["twitch_configured"] is False
    assert r_tw_unconf.json()["items"] == []

    # Save Twitch creds & mock token fetch
    client.post(
        "/api/sidequest/library/settings",
        json={"igdb_client_id": "tw-cid", "igdb_client_secret": "tw-csec"},
    )
    monkeypatch.setattr(steam_hub, "get_igdb_access_token", lambda conn, **kw: ("tw-cid", "tok-live"))

    # Unified 'all' feed pulls YouTube + Steam Trailers + Twitch
    r_all = client.get("/api/sidequest/videos/feed?tab=all")
    assert r_all.status_code == 200, r_all.text
    d_all = r_all.json()
    assert d_all["twitch_configured"] is True
    assert d_all["counts"]["youtube"] >= 2
    assert d_all["counts"]["trailers"] == 2
    assert d_all["counts"]["twitch"] == 2

    by_key = {it["video_key"]: it for it in d_all["items"]}
    # YouTube matched Palworld as Playing; generic 'Home Console' did NOT falsely match 'Home'
    assert by_key["yt:dQw4w9WgXcQ"]["matched_status"] == "playing"
    assert by_key["yt:dQw4w9WgXcQ"]["matched_game_title"] == "Palworld"
    assert by_key["yt:abc12345678"]["matched_status"] == ""

    # Steam trailer uses 1080p HLS + fallback MP4 + store_item_assets thumbnail
    pal_tr = by_key["steam:1623730:1248102289"]
    assert pal_tr["embed_kind"] == "hls"
    assert pal_tr["embed_target"].endswith("hls_264_master.m3u8")
    assert pal_tr["fallback_mp4_url"].endswith("microtrailer.mp4")
    assert "/store_item_assets/steam/apps/" in pal_tr["thumbnail_url"]

    # Twitch live stream formats 640x360 thumbnail
    tw_live = by_key["tw_live:palstreamer:stream-1"]
    assert tw_live["is_live"] is True
    assert tw_live["viewer_count"] == 412
    assert "640x360" in tw_live["thumbnail_url"]
    assert tw_live["matched_status"] == "playing"

    # my_games_only filters out unmatched 'Home Console' video
    r_mine = client.get("/api/sidequest/videos/feed?tab=youtube&my_games_only=true")
    assert r_mine.status_code == 200
    assert [it["video_key"] for it in r_mine.json()["items"]] == ["yt:dQw4w9WgXcQ"]

    # Watch Later save -> persisted -> reflected in feed -> delete
    r_wl_add = client.post("/api/sidequest/videos/watch-later", json=pal_tr)
    assert r_wl_add.status_code == 200
    assert r_wl_add.json()["in_watch_later"] is True

    r_wl_feed = client.get("/api/sidequest/videos/feed?tab=watch_later")
    assert r_wl_feed.status_code == 200
    assert r_wl_feed.json()["watch_later_count"] == 1

    # Contextual Game Videos endpoint aggregates trailers + YouTube + Twitch + saved without re-hitting trailers cache
    prev_tr_calls = steam_trailer_calls["n"]
    r_game = client.get("/api/sidequest/videos/game?steam_appid=1623730&title=Palworld")
    assert r_game.status_code == 200
    dg = r_game.json()
    assert len(dg["trailers"]) == 1
    assert len(dg["youtube"]) == 1
    assert len(dg["twitch"]) == 2
    assert len(dg["saved"]) == 1
    assert steam_trailer_calls["n"] == prev_tr_calls

    # Delete from Watch Later
    r_del = client.delete("/api/sidequest/videos/watch-later/steam:1623730:1248102289")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True
    assert client.get("/api/sidequest/videos/watch-later").json()["items"] == []


def test_twitch_helix_401_auto_refreshes_token(video_client, monkeypatch):
    _, sq_db_file, client = video_client

    assert (
        client.post(
            "/api/sidequest/library",
            json={"title": "Palworld", "steam_appid": 1623730, "status": "playing"},
        ).status_code
        == 200
    )
    client.post(
        "/api/sidequest/library/settings",
        json={"igdb_client_id": "tw-cid", "igdb_client_secret": "tw-csec"},
    )

    refresh_calls = []

    def fake_token(conn, *, force_refresh=False, **kw):
        refresh_calls.append(force_refresh)
        return ("tw-cid", "fresh-tok" if force_refresh else "stale-tok")

    monkeypatch.setattr(steam_hub, "get_igdb_access_token", fake_token)

    class FakeResp:
        def __init__(self, status_code=200, json_data=None):
            self.status_code = status_code
            self._json = json_data or {}
            self.encoding = "utf-8"

        def json(self):
            return self._json

    seen_auths = []

    def fake_get(url, headers=None, params=None, timeout=None):
        auth = (headers or {}).get("Authorization", "")
        seen_auths.append((url, auth))
        if auth == "Bearer stale-tok":
            return FakeResp(401)
        if "api.twitch.tv/helix/games" in url:
            return FakeResp(200, {"data": [{"id": "1036710512", "name": "Palworld"}]})
        if "api.twitch.tv/helix/streams" in url:
            return FakeResp(
                200,
                {
                    "data": [
                        {
                            "id": "s1",
                            "user_id": "u1",
                            "user_login": "palhero",
                            "user_name": "PalHero",
                            "game_name": "Palworld",
                            "title": "Refreshed Stream",
                            "viewer_count": 55,
                            "started_at": "2026-12-15T00:00:00Z",
                            "thumbnail_url": "https://static-cdn.jtvnw.net/live-{width}x{height}.jpg",
                            "language": "en",
                        }
                    ]
                },
            )
        return FakeResp(200, {"data": []})

    monkeypatch.setattr(video_zone.requests, "get", fake_get)

    with sq_db.get_sidequest_connection(sq_db_file) as conn:
        res = video_zone.get_twitch_video_items(conn, force=True)

    assert refresh_calls == [False, True]
    assert res["configured"] is True
    assert len(res["items"]) == 1
    assert res["items"][0]["title"] == "Refreshed Stream"
