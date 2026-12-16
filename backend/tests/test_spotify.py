import base64
import hashlib
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database, spotify_router


class _DummyResp:
    def __init__(self, status_code=200, json_data=None, text="", content=None, headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self.headers = dict(headers or {})
        if content is not None:
            self.content = content
        elif status_code == 204:
            self.content = b""
        elif json_data is not None:
            self.content = b"{}"
        else:
            self.content = text.encode("utf-8")

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON body")
        return self._json_data


@pytest.fixture
def spotify_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_spotify_core.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    database.init_db(core_db)
    spotify_router._PKCE_STATES.clear()
    spotify_router._clear_playback_caches(include_devices=True)
    return TestClient(main.app)


def test_spotify_config_pkce_auth_url_and_callback(spotify_client, monkeypatch):
    # 1. Initially unconfigured
    r0 = spotify_client.get("/api/system/spotify/status")
    assert r0.status_code == 200
    assert r0.json()["configured"] is False
    assert r0.json()["connected"] is False
    assert r0.json()["redirect_uri"] == "http://127.0.0.1:8080/api/system/spotify/callback"

    # Reject empty Client ID
    r_bad = spotify_client.post("/api/system/spotify/config", json={"client_id": "   "})
    assert r_bad.status_code == 400

    # 2. Save Client ID + normalize localhost -> 127.0.0.1
    r_cfg = spotify_client.post(
        "/api/system/spotify/config",
        json={
            "client_id": "abcd1234efgh5678ijkl",
            "redirect_uri": "http://localhost:8080/api/system/spotify/callback",
        },
    )
    assert r_cfg.status_code == 200, r_cfg.text
    cfg = r_cfg.json()
    assert cfg["configured"] is True
    assert cfg["connected"] is False
    assert cfg["client_id_masked"] == "abcd...ijkl"
    assert cfg["redirect_uri"] == "http://127.0.0.1:8080/api/system/spotify/callback"

    # Tokens & Spotify credentials never leak via /api/system/settings
    sys_cfg = spotify_client.get("/api/system/settings").json()
    assert "access_token" not in sys_cfg
    assert "refresh_token" not in sys_cfg

    # 3. Generate PKCE auth URL
    r_auth = spotify_client.get("/api/system/spotify/auth-url")
    assert r_auth.status_code == 200, r_auth.text
    auth_data = r_auth.json()
    parsed = urlparse(auth_data["auth_url"])
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["abcd1234efgh5678ijkl"]
    assert qs["response_type"] == ["code"]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["redirect_uri"] == ["http://127.0.0.1:8080/api/system/spotify/callback"]
    state = qs["state"][0]
    verifier = spotify_router._PKCE_STATES[state]["verifier"]
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert qs["code_challenge"] == [expected_challenge]

    # 4. OAuth callback exchanges code + verifier and fetches /me profile
    captured_token_post = {}

    def fake_post(url, data=None, timeout=12):
        captured_token_post["url"] = url
        captured_token_post["data"] = dict(data or {})
        return _DummyResp(
            200,
            {
                "access_token": "sp_access_1",
                "refresh_token": "sp_refresh_1",
                "expires_in": 3600,
                "scope": "user-read-playback-state user-modify-playback-state",
            },
        )

    def fake_get(url, headers=None, timeout=10):
        assert headers["Authorization"] == "Bearer sp_access_1"
        return _DummyResp(
            200,
            {
                "id": "david_u1",
                "display_name": "David",
                "product": "premium",
                "images": [{"url": "https://img.example/avatar.jpg"}],
            },
        )

    monkeypatch.setattr(spotify_router.requests, "post", fake_post)
    monkeypatch.setattr(spotify_router.requests, "get", fake_get)

    r_cb = spotify_client.get(f"/api/system/spotify/callback?code=auth_code_99&state={state}")
    assert r_cb.status_code == 200
    assert "credenza_spotify_auth" in r_cb.text
    assert "BroadcastChannel" in r_cb.text
    assert captured_token_post["url"] == spotify_router.SPOTIFY_TOKEN_URL
    assert captured_token_post["data"]["code"] == "auth_code_99"
    assert captured_token_post["data"]["code_verifier"] == verifier

    # Reused state is rejected cleanly with 400 HTML
    r_cb_reuse = spotify_client.get(f"/api/system/spotify/callback?code=auth_code_99&state={state}")
    assert r_cb_reuse.status_code == 400

    # Status now connected
    st = spotify_client.get("/api/system/spotify/status").json()
    assert st["connected"] is True
    assert st["user_display_name"] == "David"
    assert st["is_premium"] is True

    # 5. Disconnect preserves client_id unless clear_config=True
    r_disc = spotify_client.post("/api/system/spotify/disconnect", json={"clear_config": False})
    assert r_disc.status_code == 200
    assert r_disc.json()["connected"] is False
    assert r_disc.json()["configured"] is True


def test_spotify_token_refresh_player_library_and_controls(spotify_client, monkeypatch):
    # Seed expired access token + valid refresh token
    conn = database.get_connection()
    try:
        spotify_router._ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET client_id = 'cid_12345678',
                access_token = 'expired_tok',
                refresh_token = 'keep_refresh_tok',
                expires_at = ?,
                user_display_name = 'David',
                user_product = 'premium'
            WHERE id = 1
            """,
            (int(time.time()) - 120,),
        )
        conn.commit()
    finally:
        conn.close()

    refresh_calls = []
    api_calls = []

    def fake_post(url, data=None, timeout=12):
        refresh_calls.append(dict(data or {}))
        return _DummyResp(
            200,
            {
                "access_token": "fresh_tok_2",
                "expires_in": 3600,
            },
        )

    def fake_request(method, url, headers=None, params=None, json=None, timeout=12):
        api_calls.append({"method": method, "url": url, "auth": headers.get("Authorization"), "params": params, "json": json})
        if url.endswith("/me/player") and method == "GET":
            return _DummyResp(
                200,
                {
                    "is_playing": True,
                    "progress_ms": 42000,
                    "shuffle_state": True,
                    "repeat_state": "context",
                    "device": {"id": "dev1", "name": "Desktop PC", "type": "Computer", "is_active": True, "volume_percent": 72},
                    "item": {
                        "id": "t1",
                        "uri": "spotify:track:t1",
                        "name": "Midnight City",
                        "artists": [{"name": "M83"}],
                        "album": {"name": "Hurry Up", "images": [{"url": "https://img/cover.jpg"}]},
                        "duration_ms": 243000,
                        "external_urls": {"spotify": "https://open.spotify.com/track/t1"},
                        "type": "track",
                    },
                },
            )
        if url.endswith("/me/playlists"):
            return _DummyResp(
                200,
                {
                    "items": [
                        {
                            "id": "pl1",
                            "uri": "spotify:playlist:pl1",
                            "name": "Deep Focus",
                            "description": "",
                            "owner": {"display_name": "David"},
                            "tracks": {"total": 12},
                            "images": [{"url": "https://img/pl1.jpg"}],
                            "external_urls": {},
                        }
                    ]
                },
            )
        if url.endswith("/me/tracks"):
            return _DummyResp(
                200,
                {
                    "items": [
                        {
                            "track": {
                                "id": "t2",
                                "uri": "spotify:track:t2",
                                "name": "Resonance",
                                "artists": [{"name": "HOME"}],
                                "album": {"name": "Odyssey", "images": []},
                                "duration_ms": 212000,
                                "type": "track",
                            }
                        }
                    ]
                },
            )
        if url.endswith("/me/player/recently-played"):
            return _DummyResp(
                200,
                {
                    "items": [
                        {
                            "played_at": "2026-12-10T01:00:00Z",
                            "track": {
                                "id": "t3",
                                "uri": "spotify:track:t3",
                                "name": "Nightcall",
                                "artists": [{"name": "Kavinsky"}],
                                "album": {"name": "OutRun", "images": []},
                                "duration_ms": 258000,
                                "type": "track",
                            },
                        }
                    ]
                },
            )
        if url.endswith("/search"):
            assert params["limit"] <= 10
            assert "artist" in params["type"]
            return _DummyResp(
                200,
                {
                    "artists": {
                        "items": [
                            {
                                "id": "ar1",
                                "uri": "spotify:artist:ar1",
                                "name": "Daft Punk",
                                "images": [{"url": "https://img/daft.jpg"}],
                                "genres": ["electronic", "french house"],
                                "followers": {"total": 9000000},
                                "external_urls": {},
                            }
                        ]
                    },
                    "tracks": {"items": []},
                    "playlists": {"items": []},
                    "albums": {
                        "items": [
                            {
                                "id": "al1",
                                "uri": "spotify:album:al1",
                                "name": "Discovery",
                                "artists": [{"name": "Daft Punk"}],
                                "release_date": "2001",
                                "total_tracks": 14,
                                "images": [],
                                "external_urls": {},
                            }
                        ]
                    },
                },
            )
        if url.endswith("/me/player/pause") and method == "PUT":
            return _DummyResp(404, {"error": {"status": 404, "message": "Player command failed: No active device found", "reason": "NO_ACTIVE_DEVICE"}})
        if method in ("PUT", "POST"):
            return _DummyResp(204)
        return _DummyResp(200, {})

    monkeypatch.setattr(spotify_router.requests, "post", fake_post)
    monkeypatch.setattr(spotify_router.requests, "request", fake_request)

    # 1. Player endpoint auto-refreshes expired token and preserves refresh_token
    r_pl = spotify_client.get("/api/system/spotify/player")
    assert r_pl.status_code == 200, r_pl.text
    pl = r_pl.json()
    assert len(refresh_calls) == 1
    assert refresh_calls[0]["refresh_token"] == "keep_refresh_tok"
    assert pl["is_playing"] is True
    assert pl["item"]["name"] == "Midnight City"
    assert pl["device"]["volume_percent"] == 72

    # 2. Control endpoints: play context with offset + volume + NO_ACTIVE_DEVICE handling
    r_play = spotify_client.post(
        "/api/system/spotify/player/control",
        json={"action": "play", "device_id": "dev1", "context_uri": "spotify:playlist:pl1", "offset_position": 2},
    )
    assert r_play.status_code == 200
    assert api_calls[-1]["json"] == {"context_uri": "spotify:playlist:pl1", "offset": {"position": 2}}

    r_vol = spotify_client.post(
        "/api/system/spotify/player/control",
        json={"action": "volume", "volume_percent": 55},
    )
    assert r_vol.status_code == 200
    assert api_calls[-1]["params"]["volume_percent"] == 55

    r_no_dev = spotify_client.post("/api/system/spotify/player/control", json={"action": "pause"})
    assert r_no_dev.status_code == 404
    assert "NO_ACTIVE_DEVICE" in r_no_dev.json()["detail"]

    # 3. Library endpoints + search (cap limit<=10 & include artists) normalize cleanly
    assert spotify_client.get("/api/system/spotify/playlists").json()["items"][0]["name"] == "Deep Focus"
    assert spotify_client.get("/api/system/spotify/liked").json()["items"][0]["name"] == "Resonance"
    assert spotify_client.get("/api/system/spotify/recent").json()["items"][0]["played_at"] == "2026-12-10T01:00:00Z"
    search_json = spotify_client.get("/api/system/spotify/search?q=daft").json()
    assert search_json["artists"][0]["name"] == "Daft Punk"
    assert search_json["albums"][0]["name"] == "Discovery"
    assert spotify_client.get("/api/system/spotify/search?q=daft&limit=15").status_code == 422


def test_spotify_queue_albums_lyrics_and_music_video(spotify_client, monkeypatch):
    spotify_router._LYRICS_CACHE.clear()
    spotify_router._VIDEO_CACHE.clear()

    conn = database.get_connection()
    try:
        spotify_router._ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET client_id = 'cid_12345678',
                access_token = 'valid_tok',
                refresh_token = 'valid_refresh',
                expires_at = ?,
                user_display_name = 'David',
                user_product = 'premium'
            WHERE id = 1
            """,
            (int(time.time()) + 3600,),
        )
        conn.commit()
    finally:
        conn.close()

    def fake_request(method, url, headers=None, params=None, json=None, timeout=12):
        if url.endswith("/me/player/queue"):
            return _DummyResp(
                200,
                {
                    "currently_playing": {
                        "id": "t1",
                        "uri": "spotify:track:t1",
                        "name": "Midnight City",
                        "artists": [{"name": "M83"}],
                        "album": {"name": "Hurry Up", "images": []},
                        "duration_ms": 243000,
                        "type": "track",
                    },
                    "queue": [
                        {
                            "id": "t4",
                            "uri": "spotify:track:t4",
                            "name": "Wait",
                            "artists": [{"name": "M83"}],
                            "album": {"name": "Hurry Up", "images": []},
                            "duration_ms": 343000,
                            "type": "track",
                        }
                    ],
                },
            )
        if url.endswith("/me/albums"):
            return _DummyResp(
                200,
                {
                    "items": [
                        {
                            "album": {
                                "id": "alb1",
                                "uri": "spotify:album:alb1",
                                "name": "Hurry Up, We're Dreaming",
                                "artists": [{"name": "M83"}],
                                "release_date": "2011",
                                "total_tracks": 22,
                                "images": [{"url": "https://img/alb1.jpg"}],
                                "external_urls": {},
                            }
                        }
                    ]
                },
            )
        if url.endswith("/albums/alb1"):
            return _DummyResp(
                200,
                {
                    "id": "alb1",
                    "uri": "spotify:album:alb1",
                    "name": "Hurry Up, We're Dreaming",
                    "artists": [{"name": "M83"}],
                    "release_date": "2011",
                    "total_tracks": 22,
                    "images": [{"url": "https://img/alb1.jpg"}],
                    "tracks": {
                        "items": [
                            {
                                "id": "t1",
                                "uri": "spotify:track:t1",
                                "name": "Intro",
                                "artists": [{"name": "M83"}],
                                "duration_ms": 322000,
                                "type": "track",
                            }
                        ]
                    },
                },
            )
        if url.endswith("/me/playlists"):
            return _DummyResp(
                200,
                {
                    "items": [
                        {
                            "id": "pl_personal",
                            "uri": "spotify:playlist:pl_personal",
                            "name": "Workout Jams",
                            "owner": {"display_name": "David", "id": "david"},
                            "tracks": {"total": 10},
                            "images": [],
                        },
                        {
                            "id": "pl_dm2",
                            "uri": "spotify:playlist:pl_dm2",
                            "name": "Daily Mix 2",
                            "owner": {"display_name": "Spotify", "id": "spotify"},
                            "tracks": {"total": 50},
                            "images": [{"url": "https://img/dm2.jpg"}],
                        },
                    ]
                },
            )
        if url.endswith("/search"):
            raise AssertionError("Made For You must never query public /search playlists")
        return _DummyResp(200, {})

    def fake_get(url, params=None, headers=None, timeout=10):
        if "lrclib.net/api/get" in url:
            if params and "Remix" in str(params.get("track_name")):
                return _DummyResp(404, {})
            return _DummyResp(
                200,
                {
                    "trackName": "Midnight City",
                    "artistName": "M83",
                    "syncedLyrics": "[00:12.50] Waiting in a car\n[00:16.00][01:05.25] Waiting for a ride in the dark",
                    "plainLyrics": "Waiting in a car\nWaiting for a ride in the dark",
                    "instrumental": False,
                },
            )
        if "lrclib.net/api/search" in url:
            return _DummyResp(
                200,
                [
                    {
                        "trackName": "Midnight City",
                        "artistName": "M83",
                        "duration": 243,
                        "syncedLyrics": "[00:12.00] Fallback synced line",
                        "plainLyrics": "Fallback synced line",
                    }
                ],
            )
        if "youtube.com/results" in url:
            import json as _json

            yt_data = {
                "contents": {
                    "list": [
                        {
                            "videoRenderer": {
                                "videoId": "wrongSong99",
                                "title": {"runs": [{"text": "M83 'We Own The Sky' Official video"}]},
                                "ownerText": {"runs": [{"text": "M83VEVO"}]},
                            }
                        },
                        {
                            "videoRenderer": {
                                "videoId": "cov12345678",
                                "title": {"runs": [{"text": "Midnight City (Acoustic Cover)"}]},
                                "ownerText": {"runs": [{"text": "Random Covers"}]},
                            }
                        },
                        {
                            "videoRenderer": {
                                "videoId": "blockedVid1",
                                "title": {"runs": [{"text": "M83 'Midnight City' Official Music Video"}]},
                                "ownerText": {"runs": [{"text": "M83VEVO"}]},
                            }
                        },
                        {
                            "videoRenderer": {
                                "videoId": "dX3k_QDnzHE",
                                "title": {"runs": [{"text": "M83 'Midnight City' Official video"}]},
                                "ownerText": {"runs": [{"text": "M83VEVO"}]},
                            }
                        },
                    ]
                }
            }
            html_payload = f"<html><script>var ytInitialData = {_json.dumps(yt_data)};</script></html>"
            return _DummyResp(200, text=html_payload, content=html_payload.encode("utf-8"))
        if "youtube.com/watch?v=blockedVid1" in url:
            body = '{"playabilityStatus":{"status":"OK","playableInEmbed":false}}'
            return _DummyResp(200, text=body, content=body.encode("utf-8"))
        if "youtube.com/watch?v=" in url:
            body = '{"playabilityStatus":{"status":"OK","playableInEmbed":true}}'
            return _DummyResp(200, text=body, content=body.encode("utf-8"))
        if "open.spotify.com/oembed" in url:
            return _DummyResp(
                200,
                {
                    "title": "Discover Weekly",
                    "thumbnail_url": "https://img/dw_pinned.jpg",
                },
            )
        return _DummyResp(404, {})

    monkeypatch.setattr(spotify_router.requests, "request", fake_request)
    monkeypatch.setattr(spotify_router.requests, "get", fake_get)

    # 1. Queue & Saved Albums & Album Tracks
    r_q = spotify_client.get("/api/system/spotify/queue")
    assert r_q.status_code == 200
    assert r_q.json()["currently_playing"]["name"] == "Midnight City"
    assert r_q.json()["queue"][0]["name"] == "Wait"

    r_alb = spotify_client.get("/api/system/spotify/albums")
    assert r_alb.status_code == 200
    assert r_alb.json()["items"][0]["name"] == "Hurry Up, We're Dreaming"

    r_alb_tr = spotify_client.get("/api/system/spotify/albums/alb1/tracks")
    assert r_alb_tr.status_code == 200
    assert r_alb_tr.json()["album"]["id"] == "alb1"
    assert r_alb_tr.json()["items"][0]["album_art_url"] == "https://img/alb1.jpg"

    # 2. Lyrics (direct synced parse + search fallback)
    r_lyr = spotify_client.get("/api/system/spotify/lyrics?artist=M83&track=Midnight+City&duration_sec=243")
    assert r_lyr.status_code == 200
    lyr = r_lyr.json()
    assert lyr["found"] is True
    assert lyr["synced"] is True
    assert len(lyr["synced_lines"]) == 3
    assert lyr["synced_lines"][0]["time_ms"] == 12500
    assert lyr["synced_lines"][2]["time_ms"] == 65250

    r_lyr_fb = spotify_client.get("/api/system/spotify/lyrics?artist=M83&track=Midnight+City+(Remix)")
    assert r_lyr_fb.status_code == 200
    assert r_lyr_fb.json()["synced"] is True
    assert r_lyr_fb.json()["synced_lines"][0]["text"] == "Fallback synced line"

    # 3. Music Video skips non-embeddable candidate via watch?v=... & rejects wrong-song title
    r_vid = spotify_client.get("/api/system/spotify/music-video?artist=M83&track=Midnight+City+(2011+Remaster)")
    assert r_vid.status_code == 200
    assert r_vid.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    vid = r_vid.json()
    assert vid["found"] is True
    assert vid["video_id"] == "dX3k_QDnzHE"
    assert vid["channel_name"] == "M83VEVO"
    assert vid["embeddable"] is True
    assert vid["embed_url"] == "https://www.youtube.com/embed/dX3k_QDnzHE"
    assert vid["candidates"][0]["video_id"] == "dX3k_QDnzHE"
    assert "wrongSong99" not in [c["video_id"] for c in vid["candidates"][:2]]

    # 4. Made For You returns ONLY user library mixes + user-pinned personal mixes (never /search)
    spotify_router._MADE_FOR_YOU_CACHE.clear()
    r_mfy = spotify_client.get("/api/system/spotify/made-for-you")
    assert r_mfy.status_code == 200, r_mfy.text
    assert [x["id"] for x in r_mfy.json()["items"]] == ["pl_dm2"]

    # Pin user's personal Discover Weekly link via oEmbed and verify ordering + unpin
    r_pin = spotify_client.post(
        "/api/system/spotify/made-for-you/pin",
        json={"url_or_uri": "https://open.spotify.com/playlist/37i9dQZEVXcFakePersonal123?si=abc"},
    )
    assert r_pin.status_code == 200, r_pin.text
    pinned_item = r_pin.json()
    assert pinned_item["name"] == "Discover Weekly"
    assert pinned_item["pinned"] is True

    r_mfy2 = spotify_client.get("/api/system/spotify/made-for-you")
    assert [x["id"] for x in r_mfy2.json()["items"]] == ["37i9dQZEVXcFakePersonal123", "pl_dm2"]

    r_unpin = spotify_client.delete("/api/system/spotify/made-for-you/pin/37i9dQZEVXcFakePersonal123")
    assert r_unpin.status_code == 200
    assert [x["id"] for x in spotify_client.get("/api/system/spotify/made-for-you").json()["items"]] == ["pl_dm2"]


def test_spotify_like_contains_and_toggle_with_fallback(spotify_client, monkeypatch):
    assert "user-library-modify" in spotify_router.SPOTIFY_SCOPES

    conn = database.get_connection()
    try:
        spotify_router._ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET client_id = 'cid_12345678',
                access_token = 'valid_tok',
                refresh_token = 'valid_refresh',
                expires_at = ?,
                scope = 'user-library-read user-library-modify',
                user_display_name = 'David',
                user_product = 'premium'
            WHERE id = 1
            """,
            (int(time.time()) + 3600,),
        )
        conn.commit()
    finally:
        conn.close()

    st = spotify_client.get("/api/system/spotify/status").json()
    assert st["can_modify_library"] is True

    calls = []
    mode = {"use_fallback": False, "forbid": False}

    def fake_request(method, url, headers=None, params=None, json=None, timeout=12):
        calls.append({"method": method, "url": url, "params": params, "json": json})
        if mode["forbid"]:
            return _DummyResp(403, {"error": {"status": 403, "message": "Insufficient client scope"}})
        if url.endswith("/me/library/contains"):
            if mode["use_fallback"]:
                return _DummyResp(404, {"error": {"status": 404, "message": "Not found"}})
            return _DummyResp(200, [True, False])
        if url.endswith("/me/tracks/contains"):
            return _DummyResp(200, [False, True])
        if url.endswith("/me/library"):
            if mode["use_fallback"]:
                return _DummyResp(404, {"error": {"status": 404, "message": "Not found"}})
            return _DummyResp(200, {})
        if url.endswith("/me/tracks"):
            return _DummyResp(200, {})
        return _DummyResp(200, {})

    monkeypatch.setattr(spotify_router.requests, "request", fake_request)

    # 1. Primary /me/library/contains & /me/library toggle
    r_chk = spotify_client.get(
        "/api/system/spotify/liked/contains?uris=spotify:track:abc123456789012345,spotify:track:xyz123456789012345"
    )
    assert r_chk.status_code == 200
    assert r_chk.json()["liked"] == {
        "spotify:track:abc123456789012345": True,
        "spotify:track:xyz123456789012345": False,
    }

    r_like = spotify_client.post(
        "/api/system/spotify/liked/toggle",
        json={"uri": "spotify:track:xyz123456789012345", "liked": True},
    )
    assert r_like.status_code == 200
    assert r_like.json() == {"ok": True, "uri": "spotify:track:xyz123456789012345", "liked": True}
    assert calls[-1]["method"] == "PUT"
    assert calls[-1]["url"].endswith("/me/library")

    r_unlike = spotify_client.post(
        "/api/system/spotify/liked/toggle",
        json={"uri": "https://open.spotify.com/track/xyz123456789012345?si=test", "liked": False},
    )
    assert r_unlike.status_code == 200
    assert calls[-1]["method"] == "DELETE"
    assert calls[-1]["url"].endswith("/me/library")

    # 2. Automatic 404 fallback to /me/tracks/contains & /me/tracks
    mode["use_fallback"] = True
    r_chk_fb = spotify_client.get(
        "/api/system/spotify/liked/contains?uris=spotify:track:abc123456789012345,spotify:track:xyz123456789012345"
    )
    assert r_chk_fb.status_code == 200
    assert calls[-1]["url"].endswith("/me/tracks/contains")
    assert r_chk_fb.json()["liked"]["spotify:track:xyz123456789012345"] is True

    r_like_fb = spotify_client.post(
        "/api/system/spotify/liked/toggle",
        json={"uri": "spotify:track:abc123456789012345", "liked": True},
    )
    assert r_like_fb.status_code == 200
    assert calls[-1]["url"].endswith("/me/tracks")
    assert calls[-1]["json"] == {"ids": ["abc123456789012345"]}

    # 3. 403 insufficient scope surfaces clear Reconnect instruction
    mode["use_fallback"] = False
    mode["forbid"] = True
    r_403 = spotify_client.post(
        "/api/system/spotify/liked/toggle",
        json={"uri": "spotify:track:abc123456789012345", "liked": True},
    )
    assert r_403.status_code == 403
    assert "INSUFFICIENT_SCOPE" in r_403.json()["detail"]


def test_spotify_player_and_devices_caching_and_invalidation(spotify_client, monkeypatch):
    conn = database.get_connection()
    try:
        spotify_router._ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET client_id = 'cid_12345678',
                access_token = 'tok_cache_1',
                refresh_token = 'ref_cache_1',
                expires_at = ?,
                user_display_name = 'David',
                user_product = 'premium'
            WHERE id = 1
            """,
            (int(time.time()) + 3600,),
        )
        conn.commit()
    finally:
        conn.close()

    counts = {"player": 0, "devices": 0, "control": 0}

    def fake_request(method, url, headers=None, params=None, json=None, timeout=12):
        if url.endswith("/me/player/devices") and method == "GET":
            counts["devices"] += 1
            return _DummyResp(
                200,
                {
                    "devices": [
                        {
                            "id": "dev_pc",
                            "name": f"Desktop PC #{counts['devices']}",
                            "type": "Computer",
                            "is_active": True,
                            "is_restricted": False,
                            "volume_percent": 70,
                        }
                    ]
                },
            )
        if url.endswith("/me/player") and method == "GET":
            counts["player"] += 1
            return _DummyResp(
                200,
                {
                    "is_playing": True,
                    "progress_ms": 10000 * counts["player"],
                    "shuffle_state": False,
                    "repeat_state": "off",
                    "device": {
                        "id": "dev_pc",
                        "name": "Desktop PC",
                        "type": "Computer",
                        "is_active": True,
                        "volume_percent": 70,
                    },
                    "item": {
                        "id": "t1",
                        "uri": "spotify:track:t1",
                        "name": "Test Track",
                        "duration_ms": 180000,
                        "artists": [{"name": "Artist One"}],
                        "album": {"name": "Album One", "images": []},
                    },
                },
            )
        if method in ("PUT", "POST"):
            counts["control"] += 1
            return _DummyResp(204)
        raise AssertionError(f"Unexpected call: {method} {url}")

    monkeypatch.setattr(spotify_router.requests, "request", fake_request)

    # Devices: 2 consecutive GETs hit upstream once; force=true hits upstream; transfer invalidates
    d1 = spotify_client.get("/api/system/spotify/devices")
    d2 = spotify_client.get("/api/system/spotify/devices")
    assert d1.status_code == 200 and d2.status_code == 200
    assert counts["devices"] == 1
    assert d2.json()["devices"][0]["name"] == "Desktop PC #1"

    d3 = spotify_client.get("/api/system/spotify/devices?force=true")
    assert d3.status_code == 200
    assert counts["devices"] == 2
    assert d3.json()["devices"][0]["name"] == "Desktop PC #2"

    tr = spotify_client.post(
        "/api/system/spotify/player/control",
        json={"action": "transfer", "device_id": "dev_pc", "play_on_transfer": True},
    )
    assert tr.status_code == 200
    d4 = spotify_client.get("/api/system/spotify/devices")
    assert d4.status_code == 200
    assert counts["devices"] == 3

    # Player: 2 consecutive GETs hit upstream once; force=true hits upstream; pause invalidates
    p1 = spotify_client.get("/api/system/spotify/player")
    p2 = spotify_client.get("/api/system/spotify/player")
    assert p1.status_code == 200 and p2.status_code == 200
    assert counts["player"] == 1
    assert p2.json()["progress_ms"] == 10000

    p3 = spotify_client.get("/api/system/spotify/player?force=true")
    assert p3.status_code == 200
    assert counts["player"] == 2
    assert p3.json()["progress_ms"] == 20000

    ps = spotify_client.post("/api/system/spotify/player/control", json={"action": "pause"})
    assert ps.status_code == 200
    p4 = spotify_client.get("/api/system/spotify/player")
    assert p4.status_code == 200
    assert counts["player"] == 3


def test_spotify_rate_limit_cooldown_respects_retry_after(spotify_client, monkeypatch):
    conn = database.get_connection()
    try:
        spotify_router._ensure_spotify_table(conn)
        conn.execute(
            """
            UPDATE spotify_auth
            SET client_id = 'cid_12345678',
                access_token = 'tok_429_1',
                refresh_token = 'ref_429_1',
                expires_at = ?,
                user_display_name = 'David',
                user_product = 'premium'
            WHERE id = 1
            """,
            (int(time.time()) + 3600,),
        )
        conn.commit()
    finally:
        conn.close()

    call_count = {"n": 0}

    def fake_request(method, url, headers=None, params=None, json=None, timeout=12):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return _DummyResp(429, {"error": {"status": 429, "message": "Rate limit exceeded"}}, headers={"Retry-After": "25"})
        return _DummyResp(200, {"items": []})

    monkeypatch.setattr(spotify_router.requests, "request", fake_request)

    r1 = spotify_client.get("/api/system/spotify/player")
    assert r1.status_code == 429
    assert "25s" in r1.json()["detail"]
    assert call_count["n"] == 1

    # Immediate follow-up call must short-circuit locally without making an HTTP request
    r2 = spotify_client.get("/api/system/spotify/playlists")
    assert r2.status_code == 429
    assert "backing off" in r2.json()["detail"].lower()
    assert call_count["n"] == 1

    # Clearing cooldown allows traffic again
    spotify_router.clear_spotify_cooldown()
    r3 = spotify_client.get("/api/system/spotify/playlists")
    assert r3.status_code == 200
    assert call_count["n"] == 2

