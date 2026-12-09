from pathlib import Path
import sys
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database


@pytest.fixture
def watchroom_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_watchroom.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)

    from app.apps.watchroom import catalog, firetv, googletv, media, sports

    catalog.invalidate_watchroom_catalog_caches()
    media.invalidate_watchroom_media_caches()
    sports.invalidate_watchroom_sports_caches()
    monkeypatch.setattr(firetv, "ADB_PRIVKEY_PATH", tmp_path / ".watchroom_adbkey")
    monkeypatch.setattr(googletv, "GOOGLETV_CERT_PATH", tmp_path / ".watchroom_googletv_cert.pem")
    monkeypatch.setattr(googletv, "GOOGLETV_KEY_PATH", tmp_path / ".watchroom_googletv_key.pem")
    firetv.clear_firetv_sessions()
    googletv.clear_googletv_sessions()
    with TestClient(main.app) as client:
        yield db_file, client
    firetv.clear_firetv_sessions()
    googletv.clear_googletv_sessions()


def test_watchroom_schema_seeds_12_subs_feeds_and_channels(watchroom_client):
    _, client = watchroom_client

    r_subs = client.get("/api/watchroom/subscriptions")
    assert r_subs.status_code == 200
    subs = r_subs.json()
    assert len(subs) == 12
    assert {s["service_id"] for s in subs} == {
        "disney",
        "hulu",
        "paramount",
        "peacock",
        "netflix",
        "prime",
        "max",
        "appletv",
        "espn",
        "foxone",
        "youtube",
        "discovery",
    }
    assert all(s["enabled"] is True for s in subs)

    # Toggle subscription
    r_tog = client.patch("/api/watchroom/subscriptions/peacock", json={"enabled": False})
    assert r_tog.status_code == 200
    assert r_tog.json()["enabled"] is False

    r_feeds = client.get("/api/watchroom/news/feeds")
    assert r_feeds.status_code == 200
    assert len(r_feeds.json()) == 7


def test_watchroom_keyless_tvmaze_discover_airing_search_and_detail(watchroom_client, monkeypatch):
    from app.apps.watchroom import catalog

    def fake_tvmaze(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        if "/schedule/web" in url:
            resp.json.return_value = [
                {
                    "id": 9001,
                    "name": "Severance Test Ep",
                    "season": 2,
                    "number": 4,
                    "airdate": "2026-12-07",
                    "runtime": 48,
                    "_embedded": {
                        "show": {
                            "id": 44933,
                            "name": "Severance",
                            "summary": "<p>Lumon employees undergo severance.</p>",
                            "premiered": "2022-02-18",
                            "rating": {"average": 8.7},
                            "genres": ["Drama", "Sci-Fi", "Thriller"],
                            "webChannel": {"name": "Apple TV+"},
                            "image": {"medium": "https://img/sev.jpg"},
                        }
                    },
                }
            ]
        elif "/search/shows" in url:
            resp.json.return_value = [
                {
                    "score": 1.0,
                    "show": {
                        "id": 44933,
                        "name": "Severance",
                        "summary": "<p>Lumon.</p>",
                        "premiered": "2022-02-18",
                        "rating": {"average": 8.7},
                        "genres": ["Drama"],
                        "webChannel": {"name": "Apple TV+"},
                    },
                }
            ]
        elif "/shows?" in url or url.endswith("/shows"):
            resp.json.return_value = [
                {
                    "id": 1001,
                    "name": "Andor",
                    "summary": "<p>Rebel origins.</p>",
                    "premiered": "2022-09-21",
                    "rating": {"average": 8.5},
                    "genres": ["Drama", "Action"],
                    "webChannel": {"name": "Disney+"},
                    "image": {"medium": "https://img/andor.jpg"},
                }
            ]
        elif "/shows/44933" in url:
            resp.json.return_value = {
                "id": 44933,
                "name": "Severance",
                "summary": "<p>Lumon.</p>",
                "premiered": "2022-02-18",
                "status": "Running",
                "averageRuntime": 48,
                "rating": {"average": 8.7},
                "genres": ["Drama", "Sci-Fi"],
                "webChannel": {"name": "Apple TV+"},
                "officialSite": "https://tv.apple.com/show/severance/umc.cmc.1srk2goyh2q2zdxcx605w8vtx",
                "image": {"medium": "https://img/sev.jpg"},
                "_embedded": {
                    "episodes": [
                        {"id": 1, "season": 1, "number": 1, "name": "Good News About Hell", "airdate": "2022-02-18"}
                    ],
                    "cast": [
                        {"person": {"name": "Adam Scott"}, "character": {"name": "Mark Scout"}}
                    ],
                },
            }
        else:
            resp.json.return_value = []
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tvmaze)
    _, client = watchroom_client

    r_disc = client.get("/api/watchroom/discover")
    assert r_disc.status_code == 200, r_disc.text
    disc = r_disc.json()
    assert disc["catalog_mode"] == "tvmaze"
    assert disc["has_tmdb_key"] is False
    titles = {it["title"]: it for it in disc["items"]}
    assert "Severance" in titles and "appletv" in titles["Severance"]["services"]
    assert "Andor" in titles and "disney" in titles["Andor"]["services"]

    r_air = client.get("/api/watchroom/airing?days=2")
    assert r_air.status_code == 200
    assert r_air.json()["episodes"][0]["service"] == "appletv"

    r_srch = client.get("/api/watchroom/search?q=Severance")
    assert r_srch.status_code == 200
    assert r_srch.json()["items"][0]["title"] == "Severance"

    r_det = client.get("/api/watchroom/title/tvmaze/tv/44933")
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["included_services"] == ["appletv"]
    assert det["direct_watch_urls"]["appletv"] == "https://tv.apple.com/show/severance/umc.cmc.1srk2goyh2q2zdxcx605w8vtx"
    assert det["episodes"][0]["id"] == "S01E01"
    assert det["cast"][0]["name"] == "Adam Scott"


def test_watchroom_tmdb_hybrid_v3_and_v4_providers_trailers_and_seasons(watchroom_client, monkeypatch):
    from app.apps.watchroom import catalog

    seen_auth = []

    def fake_tmdb(url, params=None, headers=None, timeout=8):
        seen_auth.append({"params": dict(params or {}), "auth": (headers or {}).get("Authorization")})
        resp = MagicMock()
        resp.status_code = 200
        if "/discover/tv" in url:
            resp.json.return_value = {
                "total_results": 1,
                "results": [
                    {
                        "id": 95396,
                        "name": "Severance",
                        "overview": "Office memory split.",
                        "first_air_date": "2022-02-18",
                        "vote_average": 8.4,
                        "genre_ids": [18, 9648],
                        "poster_path": "/sev.jpg",
                    }
                ],
            }
        elif "/discover/movie" in url:
            resp.json.return_value = {
                "total_results": 1,
                "results": [
                    {
                        "id": 693134,
                        "title": "Dune: Part Two",
                        "overview": "Arrakis war.",
                        "release_date": "2024-02-27",
                        "vote_average": 8.3,
                        "genre_ids": [878, 12],
                        "poster_path": "/dune2.jpg",
                    }
                ],
            }
        elif url.endswith("/tv/95396/watch/providers"):
            resp.json.return_value = {"results": {"US": {"flatrate": [{"provider_id": 350, "provider_name": "Apple TV+"}]}}}
        elif url.endswith("/movie/693134/watch/providers"):
            resp.json.return_value = {"results": {"US": {"flatrate": [{"provider_id": 1899, "provider_name": "Max"}]}}}
        elif url.endswith("/tv/95396"):
            resp.json.return_value = {
                "id": 95396,
                "name": "Severance",
                "homepage": "https://tv.apple.com/show/severance/umc.cmc.1srk2goyh2q2zdxcx605w8vtx",
                "tagline": "We're all different people at work.",
                "overview": "Office split.",
                "first_air_date": "2022-02-18",
                "vote_average": 8.4,
                "episode_run_time": [50],
                "genres": [{"name": "Drama"}],
                "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 9}],
                "watch/providers": {"results": {"US": {"flatrate": [{"provider_id": 350, "provider_name": "Apple TV+"}]}}},
                "videos": {"results": [{"site": "YouTube", "type": "Trailer", "official": True, "key": "xEQP4VVuyrY", "name": "Official Trailer"}]},
                "credits": {"cast": [{"name": "Britt Lower", "character": "Helly R."}]},
                "recommendations": {"results": []},
            }
        elif "/tv/95396/season/1" in url:
            resp.json.return_value = {
                "episodes": [{"season_number": 1, "episode_number": 1, "name": "Good News About Hell"}]
            }
        else:
            resp.json.return_value = {"results": {}}
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tmdb)
    db_file, client = watchroom_client

    # Save v3 key first
    database.save_core_settings(database.get_connection(db_file), {"tmdb_api_key": "short_v3_key"})
    r_disc = client.get("/api/watchroom/discover")
    assert r_disc.status_code == 200
    body = r_disc.json()
    assert body["catalog_mode"] == "tmdb"
    assert any(it["media_type"] == "movie" and "max" in it["services"] for it in body["items"])
    assert any(c["params"].get("api_key") == "short_v3_key" for c in seen_auth)

    # Switch to v4 Bearer token and verify Authorization header used on title detail
    seen_auth.clear()
    catalog.invalidate_watchroom_catalog_caches()
    database.save_core_settings(database.get_connection(db_file), {"tmdb_api_key": "eyJhbGciOiJIUzI1NiJ9.payload.sig"})
    r_det = client.get("/api/watchroom/title/tmdb/tv/95396")
    assert r_det.status_code == 200, r_det.text
    det = r_det.json()
    assert det["included_services"] == ["appletv"]
    assert det["direct_watch_urls"]["appletv"] == "https://tv.apple.com/show/severance/umc.cmc.1srk2goyh2q2zdxcx605w8vtx"
    assert det["trailer_key"] == "xEQP4VVuyrY"
    assert det["episodes"][0]["id"] == "S01E01"
    assert seen_auth[0]["auth"].startswith("Bearer eyJ")


def test_watchroom_queue_episodes_and_ai_concierge(watchroom_client, monkeypatch):
    from app.apps.watchroom import ai_concierge, catalog

    def fake_tvmaze(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        if "/shows/42" in url:
            resp.json.return_value = {
                "id": 42,
                "name": "The Bear",
                "summary": "<p>Kitchen pressure.</p>",
                "premiered": "2022-06-23",
                "rating": {"average": 8.6},
                "genres": ["Drama", "Comedy"],
                "webChannel": {"name": "Hulu"},
                "_embedded": {"episodes": [], "cast": []},
            }
        else:
            resp.json.return_value = []
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tvmaze)
    db_file, client = watchroom_client
    database.save_core_settings(database.get_connection(db_file), {"gemini_api_key": "fake-gemini"})

    r_up = client.post(
        "/api/watchroom/queue",
        json={
            "source": "tvmaze",
            "media_type": "tv",
            "external_id": "42",
            "title": "The Bear",
            "services": ["hulu"],
            "status": "watching",
            "total_episodes": 10,
        },
    )
    assert r_up.status_code == 200
    qid = r_up.json()["id"]

    r_patch = client.patch(
        f"/api/watchroom/queue/{qid}",
        json={"user_rating": 5, "watched_episodes": ["S01E01", "S01E02"]},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["user_rating"] == 5
    assert r_patch.json()["watched_episodes"] == ["S01E01", "S01E02"]

    calls = {"brief": 0, "tonight": 0}

    def fake_gemini(api_key, prompt, temperature=0.35, timeout=45):
        if '"one_line_hook"' in prompt:
            calls["brief"] += 1
            return {
                "one_line_hook": "Frenetic culinary drama with huge heart.",
                "spoiler_free_pitch": "A fine-dining chef returns to run his family sandwich shop.",
                "vibe_tags": ["High-energy", "Character study"],
                "watch_if": ["You love kitchen tension"],
                "skip_if": ["Loud yelling stresses you out"],
                "binge_profile": "30-min episodes",
                "similar_vibes": ["Boiling Point"],
            }
        calls["tonight"] += 1
        return {
            "mood_summary": "Intense yet heartfelt 30-minute episodes on Hulu.",
            "picks": [
                {
                    "title": "The Bear",
                    "media_type": "tv",
                    "service": "Hulu",
                    "pitch": "Chef rebuilds a Chicago sandwich shop.",
                    "why_it_fits": "Already in your Watching queue.",
                    "time_commitment": "30m episodes",
                }
            ],
        }

    monkeypatch.setattr(ai_concierge, "call_gemini_json", fake_gemini)

    r_b1 = client.post("/api/watchroom/title/tvmaze/tv/42/ai-brief")
    assert r_b1.status_code == 200
    assert r_b1.json()["cached"] is False
    assert calls["brief"] == 1

    r_b2 = client.post("/api/watchroom/title/tvmaze/tv/42/ai-brief")
    assert r_b2.status_code == 200
    assert r_b2.json()["cached"] is True
    assert calls["brief"] == 1

    r_tonight = client.post(
        "/api/watchroom/ai/tonight",
        json={"mood": "fast-paced drama", "max_runtime_min": 40, "service": "hulu"},
    )
    assert r_tonight.status_code == 200
    assert r_tonight.json()["picks"][0]["title"] == "The Bear"
    assert calls["tonight"] == 1

    assert client.delete(f"/api/watchroom/queue/{qid}").status_code == 200


def test_watchroom_trailers_and_news_with_queue_matching_and_ssrf(watchroom_client, monkeypatch):
    from app.apps.watchroom import media

    _, client = watchroom_client

    client.post(
        "/api/watchroom/queue",
        json={
            "source": "tvmaze",
            "media_type": "tv",
            "external_id": "44933",
            "title": "Severance",
            "services": ["appletv"],
            "status": "watching",
        },
    )

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <yt:videoId>xEQP4VVuyrY</yt:videoId>
        <title>Severance Season 2 Official Trailer | Apple TV+</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=xEQP4VVuyrY"/>
        <published>2026-12-07T09:00:00+00:00</published>
      </entry>
    </feed>"""

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Variety</title>
      <item>
        <title>Severance Season 3 Renewed Early at Apple TV+ Alongside Netflix Sci-Fi Slate</title>
        <link>https://variety.com/severance-s3</link>
        <description>Major streaming renewal news.</description>
        <pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    def fake_media_get(url, headers=None, timeout=6):
        resp = MagicMock()
        resp.status_code = 200
        if "youtube.com/feeds/videos.xml" in url:
            resp.text = atom_xml
        elif "variety.com" in url or "deadline.com" in url:
            resp.text = rss_xml
        else:
            resp.status_code = 404
            resp.text = ""
        return resp

    monkeypatch.setattr(media.requests, "get", fake_media_get)
    monkeypatch.setattr(media, "resolve_youtube_channel", lambda q: ("UC1234567890", q, q))

    r_tr = client.get("/api/watchroom/trailers")
    assert r_tr.status_code == 200
    assert any(t["video_id"] == "xEQP4VVuyrY" for t in r_tr.json()["trailers"])

    r_news = client.get("/api/watchroom/news?queue_only=true")
    assert r_news.status_code == 200
    arts = r_news.json()["articles"]
    assert len(arts) >= 1
    assert "Severance" in arts[0]["watchlist_matches"]
    assert "appletv" in arts[0]["services"] and "netflix" in arts[0]["services"]

    # SSRF block on custom feed
    r_bad = client.post(
        "/api/watchroom/news/feeds",
        json={"name": "Bad Local", "url": "http://127.0.0.1/feed.xml", "category": "entertainment"},
    )
    assert r_bad.status_code == 400


def test_watchroom_firetv_lan_guard_and_mocked_adb(watchroom_client, monkeypatch):
    from app.apps.watchroom import firetv

    _, client = watchroom_client

    # Reject public IP
    r_bad = client.post(
        "/api/watchroom/tv/devices",
        json={"name": "Public Bad", "host": "8.8.8.8", "port": 5555},
    )
    assert r_bad.status_code == 400

    # Add LAN Fire TV
    r_add = client.post(
        "/api/watchroom/tv/devices",
        json={"name": "Living Room Fire TV", "host": "192.168.1.50", "port": 5555},
    )
    assert r_add.status_code == 200
    dev_id = r_add.json()["id"]

    executed_cmds = []
    adb_state = {"connects": 0, "closes": 0, "fail_next_shell": False}

    class FakeAdbDevice:
        def __init__(self, host, port, default_transport_timeout_s=5.0):
            self.host = host
            self.port = port
            self.available = True

        def connect(self, rsa_keys=None, auth_timeout_s=10.0):
            assert rsa_keys and len(rsa_keys) == 1
            adb_state["connects"] += 1
            return True

        def shell(self, cmd, read_timeout_s=6.0):
            if adb_state["fail_next_shell"]:
                adb_state["fail_next_shell"] = False
                raise OSError("broken pipe")
            executed_cmds.append(cmd)
            if "ro.product.model" in cmd:
                return "AFTKM"
            if "dumpsys window" in cmd:
                return "mCurrentFocus=Window{123 com.netflix.ninja/.MainActivity}"
            if "com.hulu.plus/.WKFactivity" in cmd:
                return "Error type 3: Activity class does not exist"
            return "OK"

        def close(self):
            self.available = False
            adb_state["closes"] += 1

    monkeypatch.setattr(firetv, "AdbDeviceTcp", FakeAdbDevice)

    r_test = client.post(f"/api/watchroom/tv/devices/{dev_id}/test")
    assert r_test.status_code == 200
    assert r_test.json()["model"] == "AFTKM"
    assert r_test.json()["current_app"] == "Netflix"

    r_key = client.post(f"/api/watchroom/tv/devices/{dev_id}/key", json={"key": "home"})
    assert r_key.status_code == 200
    assert "input keyevent 3" in executed_cmds

    # Verify am start -> monkey fallback for Hulu
    r_launch = client.post(f"/api/watchroom/tv/devices/{dev_id}/launch-app", json={"service_id": "hulu"})
    assert r_launch.status_code == 200
    assert any("monkey -p com.hulu.plus" in c for c in executed_cmds)

    r_tr = client.post(f"/api/watchroom/tv/devices/{dev_id}/play-trailer", json={"video_id": "xEQP4VVuyrY"})
    assert r_tr.status_code == 200
    assert any("https://www.youtube.com/watch?v=xEQP4VVuyrY" in c for c in executed_cmds)

    r_txt = client.post(f"/api/watchroom/tv/devices/{dev_id}/text", json={"text": "Severance season 2"})
    assert r_txt.status_code == 200
    assert any('input text "Severance%sseason%s2"' in c for c in executed_cmds)

    # All 5 sequential commands reused the single pooled ADB session
    assert adb_state["connects"] == 1

    # Simulate broken TCP socket on next key press -> auto reconnects once and succeeds
    adb_state["fail_next_shell"] = True
    r_key2 = client.post(f"/api/watchroom/tv/devices/{dev_id}/key", json={"key": "select"})
    assert r_key2.status_code == 200
    assert adb_state["connects"] == 2
    assert "input keyevent 23" in executed_cmds

    assert client.delete(f"/api/watchroom/tv/devices/{dev_id}").status_code == 200
    assert adb_state["closes"] >= 2


def test_watchroom_googletv_pairing_and_remote_actions(watchroom_client, monkeypatch):
    from androidtvremote2.exceptions import ConnectionClosed
    from app.apps.watchroom import googletv

    _, client = watchroom_client

    r_add = client.post(
        "/api/watchroom/tv/devices",
        json={
            "name": "Google TV Streamer",
            "host": "192.168.1.75",
            "port": 6466,
            "device_type": "googletv",
        },
    )
    assert r_add.status_code == 200, r_add.text
    dev_id = r_add.json()["id"]
    assert r_add.json()["device_type"] == "googletv"

    events = {
        "certs": 0,
        "paired_code": None,
        "enable_ime": [],
        "connects": 0,
        "disconnects": 0,
        "keys": [],
        "launches": [],
        "texts": [],
        "fail_next_key": False,
    }

    class FakeAndroidTVRemote:
        def __init__(self, client_name, certfile, keyfile, host, api_port=6466, pair_port=6467, enable_ime=False):
            self.host = host
            self.api_port = api_port
            self.enable_ime = enable_ime
            events["enable_ime"].append(enable_ime)
            self.device_info = {"model": "Google TV Streamer", "manufacturer": "Google"}
            self.current_app = "com.espn.score_center"

        async def async_generate_cert_if_missing(self):
            events["certs"] += 1
            return True

        async def async_start_pairing(self):
            return None

        async def async_finish_pairing(self, code):
            events["paired_code"] = code

        async def async_connect(self):
            events["connects"] += 1
            return None

        def send_key_command(self, key_code, direction=3):
            if events["fail_next_key"]:
                events["fail_next_key"] = False
                raise ConnectionClosed("Socket dropped")
            events["keys"].append(key_code)

        def send_launch_app_command(self, app_link):
            events["launches"].append(app_link)

        def send_text(self, text):
            events["texts"].append(text)

        def disconnect(self):
            events["disconnects"] += 1

    monkeypatch.setattr(googletv, "AndroidTVRemote", FakeAndroidTVRemote)

    r_ps = client.post(f"/api/watchroom/tv/devices/{dev_id}/pair/start")
    assert r_ps.status_code == 200, r_ps.text
    assert events["certs"] == 1
    assert events["enable_ime"][0] is True

    r_pf = client.post(f"/api/watchroom/tv/devices/{dev_id}/pair/finish", json={"code": "a1b2c3"})
    assert r_pf.status_code == 200, r_pf.text
    assert events["paired_code"] == "A1B2C3"
    assert r_pf.json()["model"] == "Google TV Streamer"
    assert r_pf.json()["current_app"] == "ESPN"
    assert events["connects"] == 1

    for key_name in ("up", "play_pause", "play", "pause", "stop"):
        r_key = client.post(f"/api/watchroom/tv/devices/{dev_id}/key", json={"key": key_name})
        assert r_key.status_code == 200, r_key.text

    assert events["keys"] == [
        "DPAD_UP",
        "MEDIA_PLAY_PAUSE",
        "MEDIA_PLAY",
        "MEDIA_PAUSE",
        "MEDIA_STOP",
    ]

    r_espn = client.post(f"/api/watchroom/tv/devices/{dev_id}/launch-app", json={"service_id": "espn"})
    assert r_espn.status_code == 200
    r_fox = client.post(f"/api/watchroom/tv/devices/{dev_id}/launch-app", json={"service_id": "foxone"})
    assert r_fox.status_code == 200
    assert "https://www.espn.com/watch/" in events["launches"]
    assert "https://www.fox.com" in events["launches"]

    r_tr = client.post(f"/api/watchroom/tv/devices/{dev_id}/play-trailer", json={"video_id": "xEQP4VVuyrY"})
    assert r_tr.status_code == 200
    assert "https://www.youtube.com/watch?v=xEQP4VVuyrY" in events["launches"]

    r_txt = client.post(f"/api/watchroom/tv/devices/{dev_id}/text", json={"text": "Severance"})
    assert r_txt.status_code == 200, r_txt.text
    assert events["texts"] == ["Severance"]

    # Persistent connection should have been reused across all commands above
    assert events["connects"] == 1

    # Simulate a dropped socket on the next key and verify transparent reconnect
    events["fail_next_key"] = True
    r_reconn = client.post(f"/api/watchroom/tv/devices/{dev_id}/key", json={"key": "play_pause"})
    assert r_reconn.status_code == 200, r_reconn.text
    assert events["connects"] == 2
    assert events["keys"][-1] == "MEDIA_PLAY_PAUSE"

    disconnects_before_delete = events["disconnects"]
    assert client.delete(f"/api/watchroom/tv/devices/{dev_id}").status_code == 200
    assert events["disconnects"] > disconnects_before_delete


def test_watchroom_sports_preseeded_favorites_crud_and_espn_parsing(watchroom_client, monkeypatch):
    from app.apps.watchroom import sports

    db_file, client = watchroom_client

    r_fav = client.get("/api/watchroom/sports/favorites")
    assert r_fav.status_code == 200, r_fav.text
    favs = r_fav.json()
    assert len(favs) == 14
    fav_pairs = {(f["league"], f["team_id"]) for f in favs}
    assert {
        ("ncaabb", "84"),
        ("ncaafb", "84"),
        ("nfl", "11"),
        ("nfl", "2"),
        ("nfl", "6"),
        ("mlb", "1"),
        ("mlb", "18"),
        ("mlb", "8"),
        ("nhl", "7"),
        ("nhl", "4"),
        ("nhl", "30"),
        ("usmnt", "660"),
        ("uswnt", "2765"),
        ("indycar", "indycar"),
    }.issubset(fav_pairs)

    # Deleting a default favorite persists across init_db (seeded sentinel prevents resurrection)
    cowboys = next(f for f in favs if f["league"] == "nfl" and f["team_id"] == "6")
    assert client.delete(f"/api/watchroom/sports/favorites/{cowboys['id']}").status_code == 200
    database.init_db(db_file)
    favs_after = client.get("/api/watchroom/sports/favorites").json()
    assert len(favs_after) == 13
    assert not any(f["league"] == "nfl" and f["team_id"] == "6" for f in favs_after)

    r_readd = client.post(
        "/api/watchroom/sports/favorites",
        json={
            "league": "nfl",
            "team_id": "6",
            "team_name": "Dallas Cowboys",
            "team_abbr": "DAL",
            "logo_url": "https://a.espncdn.com/i/teamlogos/nfl/500/dal.png",
        },
    )
    assert r_readd.status_code == 200, r_readd.text
    assert len(client.get("/api/watchroom/sports/favorites").json()) == 14

    def fake_espn_get(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = lambda: None
        params = params or {}

        if "hockey/nhl/teams/7/schedule" in url or "hockey/nhl/scoreboard" in url:
            resp.json.return_value = {
                "team": {"recordSummary": "18-8-1"},
                "events": [
                    {
                        "id": "401687001",
                        "name": "Carolina Hurricanes at New York Rangers",
                        "shortName": "CAR @ NYR",
                        "date": "2026-12-08T00:00Z",
                        "competitions": [
                            {
                                "date": "2026-12-08T00:00Z",
                                "status": {"type": {"state": "in", "shortDetail": "2nd - 11:20"}},
                                "broadcasts": [{"names": ["ESPN+"]}],
                                "competitors": [
                                    {
                                        "homeAway": "away",
                                        "score": "3",
                                        "team": {"id": "7", "displayName": "Carolina Hurricanes", "shortDisplayName": "Hurricanes", "abbreviation": "CAR"},
                                    },
                                    {
                                        "homeAway": "home",
                                        "score": "2",
                                        "team": {"id": "13", "displayName": "New York Rangers", "shortDisplayName": "Rangers", "abbreviation": "NYR"},
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        elif "hockey/nhl/teams" in url:
            resp.json.return_value = {
                "sports": [
                    {
                        "leagues": [
                            {
                                "teams": [
                                    {"team": {"id": "7", "displayName": "Carolina Hurricanes", "abbreviation": "CAR"}},
                                    {"team": {"id": "4", "displayName": "Chicago Blackhawks", "abbreviation": "CHI"}},
                                ]
                            }
                        ]
                    }
                ]
            }
        elif "football/nfl/teams/11/schedule" in url:
            resp.json.return_value = {
                "team": {"recordSummary": "8-5"},
                "events": [
                    {
                        "id": "401671700",
                        "name": "Tennessee Titans at Indianapolis Colts",
                        "shortName": "TEN @ IND",
                        "date": "2026-12-13T18:00Z",
                        "competitions": [
                            {
                                "date": "2026-12-13T18:00Z",
                                "status": {"type": {"state": "pre", "shortDetail": "12/13 - 1:00 PM EST"}},
                                "broadcasts": [{"names": ["FOX"]}],
                                "competitors": [
                                    {
                                        "homeAway": "home",
                                        "score": {"value": 0, "displayValue": "0"},
                                        "team": {"id": "11", "displayName": "Indianapolis Colts", "shortDisplayName": "Colts", "abbreviation": "IND"},
                                    },
                                    {
                                        "homeAway": "away",
                                        "score": {"value": 0, "displayValue": "0"},
                                        "team": {"id": "10", "displayName": "Tennessee Titans", "shortDisplayName": "Titans", "abbreviation": "TEN"},
                                    },
                                ],
                            }
                        ],
                    }
                ],
            }
        elif "soccer/all/teams/660/schedule" in url and params.get("fixture") == "true":
            resp.json.return_value = {
                "events": [
                    {
                        "id": "700100",
                        "name": "United States vs. Mexico",
                        "shortName": "USA vs MEX",
                        "date": "2027-01-20T01:00Z",
                        "competitions": [
                            {
                                "date": "2027-01-20T01:00Z",
                                "status": {"type": {"state": "pre", "shortDetail": "1/19 - 8:00 PM EST"}},
                                "broadcasts": [{"names": ["TNT"]}],
                                "competitors": [
                                    {
                                        "homeAway": "home",
                                        "team": {"id": "660", "displayName": "United States", "shortDisplayName": "USA", "abbreviation": "USA"},
                                    },
                                    {
                                        "homeAway": "away",
                                        "team": {"id": "203", "displayName": "Mexico", "shortDisplayName": "Mexico", "abbreviation": "MEX"},
                                    },
                                ],
                            }
                        ],
                    }
                ]
            }
        elif "racing/irl/scoreboard" in url:
            resp.json.return_value = {
                "events": [
                    {
                        "id": "800500",
                        "name": "Firestone Grand Prix of St. Petersburg",
                        "shortName": "St. Petersburg GP",
                        "date": "2027-03-01T17:00Z",
                        "competitions": [
                            {
                                "date": "2027-03-01T17:00Z",
                                "status": {"type": {"state": "pre", "shortDetail": "3/1 - 12:00 PM EST"}},
                                "venue": {"fullName": "Streets of St. Petersburg", "address": {"city": "St. Petersburg", "state": "FL"}},
                                "broadcasts": [{"names": ["FOX"]}],
                                "competitors": [],
                            }
                        ],
                    }
                ]
            }
        else:
            resp.json.return_value = {"events": []}
        return resp

    monkeypatch.setattr(sports.requests, "get", fake_espn_get)

    r_teams = client.get("/api/watchroom/sports/teams?league=nhl&q=carolina")
    assert r_teams.status_code == 200, r_teams.text
    assert len(r_teams.json()) == 1
    assert r_teams.json()[0]["team_id"] == "7"

    r_my = client.get("/api/watchroom/sports/my-teams?days=14")
    assert r_my.status_code == 200, r_my.text
    slate = r_my.json()
    assert len(slate["live_games"]) == 1
    live_ev = slate["live_games"][0]
    assert live_ev["league"] == "nhl"
    assert live_ev["state"] == "live"
    assert set(["espn", "hulu"]).issubset(set(live_ev["matched_services"]))

    upcoming_ids = {ev["id"]: ev for ev in slate["upcoming_games"]}
    assert "401671700" in upcoming_ids
    assert upcoming_ids["401671700"]["primary_service"] == "foxone"
    assert "700100" in upcoming_ids
    assert upcoming_ids["700100"]["primary_service"] == "max"
    assert "800500" in upcoming_ids
    assert upcoming_ids["800500"]["is_racing"] is True
    assert upcoming_ids["800500"]["primary_service"] == "foxone"
    assert len(slate["team_cards"]) == 14

    r_sb = client.get("/api/watchroom/sports/scoreboard?league=nhl")
    assert r_sb.status_code == 200, r_sb.text
    sb = r_sb.json()
    assert len(sb["events"]) >= 1
    assert sb["events"][0]["is_favorite"] is True
    assert sb["events"][0]["league"] == "nhl"


def test_watchroom_sports_game_center_highlights_and_stats(watchroom_client, monkeypatch):
    from app.apps.watchroom import sports

    _, client = watchroom_client

    def fake_summary_get(url, params=None, headers=None, timeout=8):
        assert "/summary" in url
        assert params and params.get("event") == "401671700"
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = lambda: None
        resp.json.return_value = {
            "header": {
                "id": "401671700",
                "links": [{"rel": ["gamecast"], "href": "https://www.espn.com/nfl/game/_/gameId/401671700"}],
                "competitions": [
                    {
                        "date": "2026-12-07T18:00Z",
                        "status": {"type": {"state": "in", "shortDetail": "Q3 08:15"}},
                        "broadcasts": [{"names": ["FOX"]}],
                        "competitors": [
                            {
                                "homeAway": "away",
                                "score": "14",
                                "team": {"id": "10", "displayName": "Tennessee Titans", "shortDisplayName": "Titans", "abbreviation": "TEN"},
                            },
                            {
                                "homeAway": "home",
                                "score": "21",
                                "team": {"id": "11", "displayName": "Indianapolis Colts", "shortDisplayName": "Colts", "abbreviation": "IND"},
                            },
                        ],
                    }
                ],
            },
            "gameInfo": {"venue": {"fullName": "Lucas Oil Stadium", "address": {"city": "Indianapolis", "state": "IN"}}},
            "videos": [
                {
                    "id": 991234,
                    "headline": "Jonathan Taylor 42-yard TD run",
                    "description": "Taylor sprints into the end zone.",
                    "duration": 38,
                    "thumbnail": "https://a.espncdn.com/thumb.jpg",
                    "links": {
                        "source": {"HD": {"href": "https://media.espn.com/video/991234.mp4"}},
                        "web": {"href": "https://www.espn.com/video/clip?id=991234"},
                    },
                }
            ],
            "scoringPlays": [
                {
                    "id": "sp-1",
                    "period": {"displayValue": "3rd Quarter"},
                    "clock": {"displayValue": "09:40"},
                    "team": {"abbreviation": "IND"},
                    "text": "Jonathan Taylor 42 Yd Run (Matt Gay Kick)",
                    "awayScore": 14,
                    "homeScore": 21,
                }
            ],
            "boxscore": {
                "teams": [
                    {
                        "team": {"id": "10"},
                        "statistics": [{"label": "Total Yards", "displayValue": "248"}],
                    },
                    {
                        "team": {"id": "11"},
                        "statistics": [{"label": "Total Yards", "displayValue": "335"}],
                    },
                ]
            },
            "leaders": [
                {
                    "team": {"abbreviation": "IND"},
                    "leaders": [
                        {
                            "displayName": "Rushing",
                            "leaders": [
                                {
                                    "athlete": {"displayName": "Jonathan Taylor"},
                                    "displayValue": "18 CAR, 124 YDS, 2 TD",
                                }
                            ],
                        }
                    ],
                }
            ],
            "winprobability": [{"homeWinPercentage": 0.685}],
        }
        return resp

    monkeypatch.setattr(sports.requests, "get", fake_summary_get)

    r_gc = client.get("/api/watchroom/sports/game/nfl/401671700")
    assert r_gc.status_code == 200, r_gc.text
    gc = r_gc.json()
    assert gc["event_id"] == "401671700"
    assert gc["primary_service"] == "foxone"
    assert gc["watch_url"] == "https://www.fox.com/live/"
    assert gc["gamecast_url"] == "https://www.espn.com/nfl/game/_/gameId/401671700"
    assert gc["highlights"][0]["video_url"].endswith(".mp4")
    assert gc["win_prob_home"] == 68.5
    assert gc["win_prob_away"] == 31.5
    assert gc["scoring_plays"][0]["score_text"] == "14-21"
    assert gc["team_stats"][0] == {"label": "Total Yards", "away_value": "248", "home_value": "335"}
    assert gc["leaders"][0]["athlete_name"] == "Jonathan Taylor"

    # Pin sports game to Queue (including stream URL in notes)
    r_q = client.post(
        "/api/watchroom/queue",
        json={
            "source": "espn",
            "media_type": "sports",
            "external_id": "nfl:401671700",
            "title": "Tennessee Titans at Indianapolis Colts",
            "overview": "NFL · Q3 08:15 · FOX · Lucas Oil Stadium",
            "year": "2026-12-07T18:00Z",
            "services": ["foxone"],
            "status": "want",
            "notes": "https://www.fox.com/live/",
        },
    )
    assert r_q.status_code == 200, r_q.text
    q_body = r_q.json()
    assert q_body["media_type"] == "sports"
    assert q_body["notes"] == "https://www.fox.com/live/"
    q_list = client.get("/api/watchroom/queue").json()
    assert any(it["external_id"] == "nfl:401671700" for it in q_list)
    assert client.delete(f"/api/watchroom/queue/{q_body['id']}").status_code == 200


def test_watchroom_coming_soon_tvmaze_and_tmdb_modes(watchroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.watchroom import catalog, media

    db_file, client = watchroom_client
    today = datetime.now(timezone.utc).date()
    d_this_week = (today + timedelta(days=2)).isoformat()
    d_next_week = (today + timedelta(days=10)).isoformat()

    # 1. Mock news RSS so a "What's Coming to Netflix" guide surfaces
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>TVLine</title>
      <item>
        <title>What's Coming to Netflix in December 2026: Full Lineup</title>
        <link>https://tvline.com/coming-netflix-dec</link>
        <description>Monthly Netflix releases.</description>
        <pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""

    def fake_news_get(url, headers=None, timeout=6):
        resp = MagicMock()
        if "tvline.com" in url:
            resp.status_code = 200
            resp.text = rss_xml
        else:
            resp.status_code = 404
            resp.text = ""
        return resp

    monkeypatch.setattr(media.requests, "get", fake_news_get)

    # 2. Keyless TVMaze mode
    def fake_tvmaze_schedule(url, params=None, headers=None, timeout=8):
        if "tvline.com" in url:
            return fake_news_get(url, headers=headers, timeout=timeout)
        resp = MagicMock()
        resp.status_code = 200
        req_date = (params or {}).get("date")
        if "/schedule/web" in url and req_date == d_this_week:
            resp.json.return_value = [
                {
                    "id": 101,
                    "name": "Pilot",
                    "season": 1,
                    "number": 1,
                    "airdate": d_this_week,
                    "_embedded": {
                        "show": {
                            "id": 5001,
                            "name": "Brand New Discovery Doc",
                            "webChannel": {"name": "Discovery+"},
                            "genres": ["Documentary"],
                            "rating": {"average": 8.1},
                        }
                    },
                },
                {
                    "id": 102,
                    "name": "Season 2 Premiere",
                    "season": 2,
                    "number": 1,
                    "airdate": d_this_week,
                    "_embedded": {
                        "show": {
                            "id": 5002,
                            "name": "Returning Netflix Hit",
                            "webChannel": {"name": "Netflix"},
                            "genres": ["Drama"],
                            "rating": {"average": 8.8},
                        }
                    },
                },
            ]
        elif "/schedule/web" in url and req_date == d_next_week:
            # Duplicate show 5002 should be ignored because earlier premiere exists
            resp.json.return_value = [
                {
                    "id": 103,
                    "name": "Episode 2",
                    "season": 2,
                    "number": 2,
                    "airdate": d_next_week,
                    "_embedded": {
                        "show": {
                            "id": 5002,
                            "name": "Returning Netflix Hit",
                            "webChannel": {"name": "Netflix"},
                        }
                    },
                }
            ]
        else:
            resp.json.return_value = []
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tvmaze_schedule)

    r_keyless = client.get("/api/watchroom/coming-soon?days=14")
    assert r_keyless.status_code == 200, r_keyless.text
    cs = r_keyless.json()
    assert cs["catalog_mode"] == "tvmaze"
    by_id = {it["external_id"]: it for it in cs["items"]}
    assert "5001" in by_id
    assert by_id["5001"]["release_kind"] == "series_premiere"
    assert by_id["5001"]["services"] == ["discovery"]
    assert by_id["5001"]["bucket"] == "this_week"
    assert by_id["5002"]["release_kind"] == "season_premiere"
    assert len([it for it in cs["items"] if it["external_id"] == "5002"]) == 1
    assert any("Coming to Netflix" in g["title"] for g in cs["guides"])

    # 3. TMDB mode with queue annotation
    catalog.invalidate_watchroom_catalog_caches()
    database.save_core_settings(database.get_connection(db_file), {"tmdb_api_key": "tmdb_v3_test"})
    client.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "movie",
            "external_id": "8801",
            "title": "Upcoming Sci-Fi Movie",
            "services": ["hulu"],
            "status": "want",
        },
    )

    def fake_tmdb_coming(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        if "/discover/tv" in url and (params or {}).get("first_air_date.gte"):
            resp.json.return_value = {
                "results": [
                    {
                        "id": 7701,
                        "name": "New Disney+ Series",
                        "first_air_date": d_this_week,
                        "vote_average": 7.9,
                        "genre_ids": [18],
                    }
                ]
            }
        elif "/discover/tv" in url:
            resp.json.return_value = {"results": []}
        elif "/discover/movie" in url:
            resp.json.return_value = {
                "results": [
                    {
                        "id": 8801,
                        "title": "Upcoming Sci-Fi Movie",
                        "release_date": d_next_week,
                        "vote_average": 8.0,
                        "genre_ids": [878],
                    }
                ]
            }
        elif "/tv/7701/watch/providers" in url:
            resp.json.return_value = {"results": {"US": {"flatrate": [{"provider_id": 337}]}}}
        elif "/movie/8801/watch/providers" in url:
            resp.json.return_value = {"results": {"US": {"flatrate": [{"provider_id": 15}]}}}
        else:
            resp.json.return_value = {"results": {}}
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tmdb_coming)

    r_tmdb = client.get("/api/watchroom/coming-soon?days=45")
    assert r_tmdb.status_code == 200, r_tmdb.text
    cs_tmdb = r_tmdb.json()
    assert cs_tmdb["catalog_mode"] == "tmdb"
    tmdb_map = {(it["media_type"], it["external_id"]): it for it in cs_tmdb["items"]}
    assert tmdb_map[("tv", "7701")]["release_kind"] == "series_premiere"
    assert tmdb_map[("tv", "7701")]["services"] == ["disney"]
    assert tmdb_map[("movie", "8801")]["release_kind"] == "movie_release"
    assert tmdb_map[("movie", "8801")]["bucket"] == "next_week"
    assert tmdb_map[("movie", "8801")]["in_queue"] is True


def test_watchroom_scoreboard_all_filters_national_and_racing_by_date(watchroom_client, monkeypatch):
    from app.apps.watchroom import sports

    _, client = watchroom_client

    def fake_espn_scoreboard(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        resp.raise_for_status = lambda: None
        params = params or {}

        if "hockey/nhl/scoreboard" in url:
            resp.json.return_value = {
                "events": [
                    {
                        "id": "401687999",
                        "name": "Carolina Hurricanes at Florida Panthers",
                        "shortName": "CAR @ FLA",
                        "date": "2026-12-06T23:00Z",
                        "competitions": [
                            {
                                "date": "2026-12-06T23:00Z",
                                "status": {"type": {"state": "post", "shortDetail": "Final"}},
                                "competitors": [
                                    {"homeAway": "away", "score": "4", "team": {"id": "7", "displayName": "Carolina Hurricanes", "abbreviation": "CAR"}},
                                    {"homeAway": "home", "score": "2", "team": {"id": "26", "displayName": "Florida Panthers", "abbreviation": "FLA"}},
                                ],
                            }
                        ],
                    }
                ]
            }
        elif "soccer/all/teams/2765/schedule" in url and params.get("fixture") == "true":
            resp.json.return_value = {
                "events": [
                    {
                        "id": "401937556",
                        "name": "Canada at United States",
                        "shortName": "CAN @ USA",
                        "date": "2027-02-28T19:00Z",
                        "competitions": [
                            {
                                "date": "2027-02-28T19:00Z",
                                "status": {"type": {"state": "pre", "shortDetail": "2/28 - 2:00 PM EST"}},
                                "competitors": [
                                    {"homeAway": "home", "team": {"id": "2765", "displayName": "United States", "abbreviation": "USA"}},
                                    {"homeAway": "away", "team": {"id": "2760", "displayName": "Canada", "abbreviation": "CAN"}},
                                ],
                            }
                        ],
                    }
                ]
            }
        elif "soccer/all/teams/2765/schedule" in url:
            resp.json.return_value = {
                "events": [
                    {
                        "id": "401934111",
                        "name": "Mexico at United States",
                        "shortName": "MEX @ USA",
                        "date": "2026-12-06T20:00Z",
                        "competitions": [
                            {
                                "date": "2026-12-06T20:00Z",
                                "status": {"type": {"state": "post", "shortDetail": "FT"}},
                                "competitors": [
                                    {"homeAway": "home", "score": {"value": 3, "displayValue": "3"}, "team": {"id": "2765", "displayName": "United States", "abbreviation": "USA"}},
                                    {"homeAway": "away", "score": {"value": 0, "displayValue": "0"}, "team": {"id": "204", "displayName": "Mexico", "abbreviation": "MEX"}},
                                ],
                            }
                        ],
                    }
                ]
            }
        elif "racing/irl/scoreboard" in url:
            resp.json.return_value = {
                "events": [
                    {
                        "id": "800500",
                        "name": "Firestone Grand Prix of St. Petersburg",
                        "shortName": "St. Petersburg GP",
                        "date": "2027-03-01T17:00Z",
                        "competitions": [
                            {
                                "date": "2027-03-01T17:00Z",
                                "status": {"type": {"state": "pre", "shortDetail": "3/1"}},
                                "competitors": [],
                            }
                        ],
                    }
                ]
            }
        else:
            resp.json.return_value = {"events": []}
        return resp

    monkeypatch.setattr(sports.requests, "get", fake_espn_scoreboard)

    r_all = client.get("/api/watchroom/sports/scoreboard?league=all&date=2026-12-06")
    assert r_all.status_code == 200, r_all.text
    ids_all = {ev["id"] for ev in r_all.json()["events"]}
    assert "401687999" in ids_all
    assert "401934111" in ids_all
    assert "401937556" not in ids_all  # future 2027 USWNT game excluded on 2026-12-06
    assert "800500" not in ids_all  # future 2027 IndyCar race excluded on 2026-12-06

    r_uswnt = client.get("/api/watchroom/sports/scoreboard?league=uswnt")
    assert r_uswnt.status_code == 200, r_uswnt.text
    ids_uswnt = {ev["id"] for ev in r_uswnt.json()["events"]}
    assert {"401934111", "401937556"}.issubset(ids_uswnt)


def test_watchroom_in_theaters_keyless_and_tmdb(watchroom_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.watchroom import catalog
    from app.core import database

    db_file, client = watchroom_client
    catalog.invalidate_watchroom_catalog_caches()

    r_keyless = client.get("/api/watchroom/theaters")
    assert r_keyless.status_code == 200, r_keyless.text
    d_keyless = r_keyless.json()
    assert d_keyless["has_tmdb_key"] is False
    assert d_keyless["now_playing"] == []
    assert d_keyless["opening_soon"] == []

    database.save_core_settings(database.get_connection(db_file), {"tmdb_api_key": "tmdb_v3_test"})
    client.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "movie",
            "external_id": "9001",
            "title": "Dune Messiah",
            "status": "want",
        },
    )

    today = datetime.now(timezone.utc).date()
    d_now = (today - timedelta(days=5)).isoformat()
    d_future = (today + timedelta(days=14)).isoformat()
    d_past = (today - timedelta(days=20)).isoformat()

    def fake_tmdb_theaters(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        if "/movie/now_playing" in url:
            resp.json.return_value = {
                "results": [
                    {
                        "id": 9001,
                        "title": "Dune Messiah",
                        "release_date": d_now,
                        "vote_average": 8.4,
                        "genre_ids": [878, 12],
                    },
                    {
                        "id": 9002,
                        "title": "Indie Thriller",
                        "release_date": d_now,
                        "vote_average": 7.1,
                        "genre_ids": [53],
                    },
                ]
            }
        elif "/movie/upcoming" in url:
            resp.json.return_value = {
                "results": [
                    {
                        "id": 9001,
                        "title": "Dune Messiah",
                        "release_date": d_now,
                        "vote_average": 8.4,
                        "genre_ids": [878, 12],
                    },
                    {
                        "id": 9003,
                        "title": "Project Hail Mary",
                        "release_date": d_future,
                        "vote_average": 8.2,
                        "genre_ids": [878],
                    },
                    {
                        "id": 9004,
                        "title": "Old Festival Run",
                        "release_date": d_past,
                        "vote_average": 6.5,
                        "genre_ids": [18],
                    },
                ]
            }
        else:
            resp.json.return_value = {"results": []}
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tmdb_theaters)

    r_tmdb = client.get("/api/watchroom/theaters")
    assert r_tmdb.status_code == 200, r_tmdb.text
    data = r_tmdb.json()
    assert data["has_tmdb_key"] is True
    np_map = {m["external_id"]: m for m in data["now_playing"]}
    soon_map = {m["external_id"]: m for m in data["opening_soon"]}

    assert "9001" in np_map
    assert np_map["9001"]["in_queue"] is True
    assert np_map["9001"]["queue_status"] == "want"
    assert "showtimes+near+me" in np_map["9001"]["showtimes_url"]
    assert "fandango.com/search?q=" in np_map["9001"]["fandango_url"]
    assert "9002" in np_map
    assert np_map["9002"]["in_queue"] is False

    assert "9003" in soon_map
    assert "9001" not in soon_map
    assert "9004" not in soon_map


def test_watchroom_genre_mapping_news_word_boundaries_and_snapshot_invalidation(watchroom_client, monkeypatch):
    from app.apps.watchroom import catalog, media
    from app.core import database

    db_file, client = watchroom_client
    database.save_core_settings(database.get_connection(db_file), {"tmdb_api_key": "tmdb_v3_test"})
    catalog.invalidate_watchroom_catalog_caches()

    seen_discover_calls = []

    def fake_tmdb_genres(url, params=None, headers=None, timeout=8):
        resp = MagicMock()
        resp.status_code = 200
        seen_discover_calls.append((url, dict(params or {})))
        resp.json.return_value = {"results": [], "total_results": 0}
        return resp

    monkeypatch.setattr(catalog.requests, "get", fake_tmdb_genres)

    assert client.get("/api/watchroom/discover?media_type=all&genre=Sci-Fi%20%26%20Fantasy").status_code == 200
    assert client.get("/api/watchroom/discover?media_type=all&genre=Action%20%26%20Adventure").status_code == 200

    scifi_tv = [p for u, p in seen_discover_calls if "/discover/tv" in u and p.get("with_genres") == "10765"]
    scifi_mv = [p for u, p in seen_discover_calls if "/discover/movie" in u and p.get("with_genres") == "878|14"]
    act_tv = [p for u, p in seen_discover_calls if "/discover/tv" in u and p.get("with_genres") == "10759"]
    act_mv = [p for u, p in seen_discover_calls if "/discover/movie" in u and p.get("with_genres") == "28|12"]
    assert len(scifi_tv) == 1 and len(scifi_mv) == 1
    assert len(act_tv) == 1 and len(act_mv) == 1

    # Word-boundary matching + snapshot invalidation on feed toggle
    client.post(
        "/api/watchroom/queue",
        json={
            "source": "tmdb",
            "media_type": "tv",
            "external_id": "5555",
            "title": "You",
            "status": "want",
        },
    )

    rss_by_host = {
        "variety.com": """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Variety</title>
  <item>
    <title>Check out your weekend streaming guide</title>
    <link>https://variety.com/your-guide</link>
    <description>Everything to watch around your living room.</description>
    <pubDate>Mon, 07 Dec 2026 12:00:00 GMT</pubDate>
  </item>
  <item>
    <title>You Season 5 drops on Netflix next week</title>
    <link>https://variety.com/you-s5</link>
    <description>Final season of You arrives soon.</description>
    <pubDate>Mon, 07 Dec 2026 11:00:00 GMT</pubDate>
  </item>
</channel></rss>""",
        "deadline.com": """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Deadline</title>
  <item>
    <title>Deadline exclusive pilot pickup</title>
    <link>https://deadline.com/pilot</link>
    <description>New drama ordered.</description>
    <pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate>
  </item>
</channel></rss>""",
    }

    def fake_news_get(url, headers=None, timeout=5):
        resp = MagicMock()
        resp.status_code = 200
        body = ""
        for host, xml in rss_by_host.items():
            if host in url:
                body = xml
                break
        resp.text = body
        return resp

    monkeypatch.setattr(media.requests, "get", fake_news_get)

    r_news1 = client.get("/api/watchroom/news")
    assert r_news1.status_code == 200, r_news1.text
    arts1 = {a["link"]: a for a in r_news1.json()["articles"]}
    assert "You" not in arts1["https://variety.com/your-guide"]["watchlist_matches"]
    assert "You" in arts1["https://variety.com/you-s5"]["watchlist_matches"]
    assert "https://deadline.com/pilot" in arts1

    feeds = r_news1.json()["feeds"]
    deadline_feed = next(f for f in feeds if "deadline.com" in f["url"])
    r_tog = client.patch(f"/api/watchroom/news/feeds/{deadline_feed['id']}", json={"enabled": False})
    assert r_tog.status_code == 200

    r_news2 = client.get("/api/watchroom/news")
    assert r_news2.status_code == 200
    links2 = {a["link"] for a in r_news2.json()["articles"]}
    assert "https://deadline.com/pilot" not in links2
    assert "https://variety.com/you-s5" in links2
