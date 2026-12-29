from __future__ import annotations

import json
import os
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
import pytest


@pytest.fixture()
def reel_client(tmp_path, monkeypatch):
    os.environ["CREDENZA_TESTING"] = "1"
    from app.apps.reel import db as reel_db

    test_db = tmp_path / "test_reel.db"
    monkeypatch.setattr(reel_db, "REEL_DB_PATH", test_db)
    reel_db._INITIALIZED_PATHS.clear()
    reel_db.init_reel_db(test_db, force=True)

    # Clear env fallbacks so tests are deterministic
    for k in ("YOUTUBE_API_KEY", "YOUTUBE_OAUTH_CLIENT_ID", "YOUTUBE_OAUTH_CLIENT_SECRET"):
        monkeypatch.delenv(k, raising=False)

    from app.main import app

    client = TestClient(app)
    return test_db, client


def test_reel_status_masks_secrets_and_persists_settings(reel_client):
    _, client = reel_client
    r0 = client.get("/api/reel/status")
    assert r0.status_code == 200
    d0 = r0.json()
    assert d0["has_api_key"] is False
    assert d0["oauth_connected"] is False
    assert d0["quota_daily_limit"] == 10000

    r1 = client.put(
        "/api/reel/settings",
        json={
            "api_key": "AIzaSyTESTKEY1234567890",
            "oauth_client_id": "123456.apps.googleusercontent.com",
            "oauth_client_secret": "GOCSPX-SUPERSECRETVALUE",
            "sponsorblock_enabled": True,
            "sponsorblock_categories": ["sponsor", "intro"],
            "hide_shorts_default": True,
        },
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["has_api_key"] is True
    assert d1["has_oauth_client"] is True
    assert "SUPERSECRET" not in json.dumps(d1)
    assert "TESTKEY1234567890" not in json.dumps(d1)
    assert d1["api_key_masked"].startswith("AIza")
    assert d1["sponsorblock_categories"] == ["sponsor", "intro"]


def test_reel_oauth_lan_url_exchange_and_disconnect(reel_client, monkeypatch):
    from app.apps.reel import youtube_client

    _, client = reel_client
    client.put(
        "/api/reel/settings",
        json={
            "oauth_client_id": "cid.apps.googleusercontent.com",
            "oauth_client_secret": "csec-123",
        },
    )

    r_url = client.get("/api/reel/oauth/url")
    assert r_url.status_code == 200
    auth_url = r_url.json()["auth_url"]
    assert "scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fyoutube" in auth_url
    assert "access_type=offline" in auth_url

    def fake_post(url, data=None, timeout=15):
        resp = MagicMock()
        resp.status_code = 200
        resp.encoding = "utf-8"
        resp.json.return_value = {
            "access_token": "tok-access-1",
            "refresh_token": "tok-refresh-1",
            "expires_in": 3600,
        }
        return resp

    def fake_get(url, params=None, headers=None, timeout=12):
        resp = MagicMock()
        resp.status_code = 200
        resp.encoding = "utf-8"
        resp.json.return_value = {
            "items": [
                {
                    "id": "UCme12345678901234567890",
                    "snippet": {"title": "David Test", "customUrl": "@davidtest"},
                }
            ]
        }
        return resp

    monkeypatch.setattr(youtube_client.requests, "post", fake_post)
    monkeypatch.setattr(youtube_client.requests, "get", fake_get)

    pasted = "http://localhost:8000/api/reel/oauth/callback?code=4/FAKECODE123&state=abc"
    r_ex = client.post("/api/reel/oauth/exchange", json={"code_or_url": pasted})
    assert r_ex.status_code == 200
    assert r_ex.json()["connected"] is True
    assert r_ex.json()["account_title"] == "David Test"
    assert r_ex.json()["status"]["quota_used_today"] == 1

    r_disc = client.post("/api/reel/oauth/disconnect")
    assert r_disc.status_code == 200
    assert r_disc.json()["oauth_connected"] is False


def test_reel_folders_csv_rss_enrichment_shorts_and_quota(reel_client, monkeypatch):
    from app.apps.reel import youtube_client

    _, client = reel_client
    client.put("/api/reel/settings", json={"api_key": "AIzaSyKEY99999999"})

    rf = client.post("/api/reel/folders", json={"name": "Engineering", "color": "rose"})
    assert rf.status_code == 200
    folder_id = rf.json()["id"]

    csv_text = (
        "Channel Id,Channel Url,Channel Title\n"
        "UC1234567890123456789012,https://www.youtube.com/channel/UC1234567890123456789012,Kernel Lab\n"
        "bad_row,,Ignored\n"
    )
    ri = client.post("/api/reel/channels/import-csv", json={"csv_text": csv_text, "folder_id": folder_id})
    assert ri.status_code == 200
    assert ri.json()["imported_count"] == 1
    assert ri.json()["skipped_count"] == 1

    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/" xmlns="http://www.w3.org/2005/Atom">
      <title>Kernel Lab</title>
      <entry>
        <yt:videoId>vidLong0001</yt:videoId>
        <title>Deep Dive on GPU Video Decode</title>
        <link rel="alternate" href="https://www.youtube.com/watch?v=vidLong0001"/>
        <published>2026-12-27T12:00:00+00:00</published>
        <media:group>
          <media:description>0:00 Intro
3:00 Architecture</media:description>
        </media:group>
      </entry>
      <entry>
        <yt:videoId>vidShort002</yt:videoId>
        <title>Quick Tip #shorts</title>
        <link rel="alternate" href="https://www.youtube.com/shorts/vidShort002"/>
        <published>2026-12-27T13:00:00+00:00</published>
      </entry>
    </feed>"""

    def fake_get(url, headers=None, timeout=10):
        resp = MagicMock()
        resp.status_code = 200
        resp.encoding = "utf-8"
        resp.text = atom_xml
        return resp

    def fake_request(method, url, params=None, json=None, headers=None, timeout=15):
        resp = MagicMock()
        resp.status_code = 200
        resp.encoding = "utf-8"
        resp.json.return_value = {
            "items": [
                {
                    "id": "vidLong0001",
                    "snippet": {
                        "channelId": "UC1234567890123456789012",
                        "channelTitle": "Kernel Lab",
                        "title": "Deep Dive on GPU Video Decode",
                        "description": "0:00 Intro\n3:00 Architecture",
                        "publishedAt": "2026-12-27T12:00:00Z",
                        "liveBroadcastContent": "none",
                        "thumbnails": {"high": {"url": "https://i.ytimg.com/vi/vidLong0001/hqdefault.jpg"}},
                    },
                    "contentDetails": {"duration": "PT18M42S"},
                    "statistics": {"viewCount": "12345", "likeCount": "987"},
                },
                {
                    "id": "vidShort002",
                    "snippet": {
                        "channelId": "UC1234567890123456789012",
                        "channelTitle": "Kernel Lab",
                        "title": "Quick Tip #shorts",
                        "description": "",
                        "publishedAt": "2026-12-27T13:00:00Z",
                        "liveBroadcastContent": "none",
                    },
                    "contentDetails": {"duration": "PT45S"},
                    "statistics": {"viewCount": "555"},
                },
            ]
        }
        return resp

    monkeypatch.setattr(youtube_client.requests, "get", fake_get)
    monkeypatch.setattr(youtube_client.requests, "request", fake_request)

    r_ref = client.post("/api/reel/feed/refresh")
    assert r_ref.status_code == 200
    assert r_ref.json()["fetched_count"] == 2
    assert r_ref.json()["enriched_count"] == 2

    # Shorts hidden by default
    r_feed = client.get(f"/api/reel/feed?folder_id={folder_id}&hide_shorts=true")
    assert r_feed.status_code == 200
    assert r_feed.json()["total"] == 1
    vid = r_feed.json()["items"][0]
    assert vid["video_id"] == "vidLong0001"
    assert vid["duration_sec"] == 18 * 60 + 42

    # All including shorts
    r_all = client.get("/api/reel/feed?hide_shorts=false")
    assert r_all.json()["total"] == 2

    # Video state auto-marks watched at >= 85%
    r_st = client.patch(
        "/api/reel/videos/vidLong0001/state",
        json={"position_sec": 1000, "duration_sec": 1122},
    )
    assert r_st.status_code == 200
    assert r_st.json()["watched"] is True

    # Chapters parsed in detail
    r_det = client.get("/api/reel/videos/vidLong0001")
    assert r_det.status_code == 200
    assert len(r_det.json()["chapters"]) == 2

    # Quota tracked (1 unit for batch videos.list)
    assert client.get("/api/reel/status").json()["quota_used_today"] == 1


def test_reel_queue_sponsorblock_transcript_and_ai_brief(reel_client, monkeypatch):
    from app.apps.reel import extras

    _, client = reel_client
    # Queue CRUD & reorder
    assert client.post("/api/reel/queue", json={"video_id": "v1", "title": "First", "channel_title": "Ch"}).status_code == 200
    assert client.post("/api/reel/queue", json={"video_id": "v2", "title": "Second", "channel_title": "Ch"}).status_code == 200
    r_re = client.post("/api/reel/queue/reorder", json={"video_ids": ["v2", "v1"]})
    assert [x["video_id"] for x in r_re.json()] == ["v2", "v1"]
    assert client.delete("/api/reel/queue/v1").status_code == 200
    assert client.delete("/api/reel/queue").status_code == 200

    # Transcript mock
    monkeypatch.setattr(
        extras,
        "_fetch_transcript_segments",
        lambda vid: [
            {"start": 0.0, "duration": 5.0, "text": "Hello world intro"},
            {"start": 30.0, "duration": 10.0, "text": "Main technical takeaway here"},
        ],
    )
    r_tr = client.get("/api/reel/videos/vidTest0001/transcript")
    assert r_tr.status_code == 200
    assert r_tr.json()["available"] is True
    assert len(r_tr.json()["segments"]) == 2
    # Second call comes from SQLite cache
    assert client.get("/api/reel/videos/vidTest0001/transcript").json()["cached"] is True

    # SponsorBlock mock
    def fake_sb_get(url, params=None, headers=None, timeout=6):
        resp = MagicMock()
        resp.status_code = 200
        resp.encoding = "utf-8"
        resp.json.return_value = [
            {
                "videoID": "vidTest0001",
                "segments": [{"UUID": "u1", "category": "sponsor", "actionType": "skip", "segment": [10.0, 25.0]}],
            }
        ]
        return resp

    monkeypatch.setattr(extras.requests, "get", fake_sb_get)
    r_sb = client.get("/api/reel/videos/vidTest0001/sponsorblock")
    assert r_sb.status_code == 200
    assert len(r_sb.json()["segments"]) == 1
    assert client.get("/api/reel/videos/vidTest0001/sponsorblock").json()["cached"] is True

    # On-demand AI brief (mock local LLM + video detail)
    monkeypatch.setattr(
        extras,
        "get_video_detail",
        lambda conn, vid, refresh=False: {
            "video_id": vid,
            "title": "Test Video",
            "channel_title": "Test Channel",
            "thumbnail_url": "https://i.ytimg.com/vi/vidTest0001/hqdefault.jpg",
            "duration_sec": 300,
            "description": "desc",
        },
    )
    monkeypatch.setattr(
        extras,
        "call_local_loaded_json",
        lambda conn, prompt, **kw: (
            {
                "summary": "Crisp test summary.",
                "takeaways": ["Point A", "Point B"],
                "chapters": [{"time": "0:00", "title": "Intro", "note": "Opening"}],
            },
            "local:test-model",
        ),
    )
    r_b1 = client.post("/api/reel/videos/vidTest0001/ai-brief")
    assert r_b1.status_code == 200
    assert r_b1.json()["summary"] == "Crisp test summary."
    assert r_b1.json()["cached"] is False
    # Cached hit
    r_b2 = client.post("/api/reel/videos/vidTest0001/ai-brief")
    assert r_b2.status_code == 200
    assert r_b2.json()["cached"] is True

    # Library briefs endpoint returns it
    r_lb = client.get("/api/reel/library/briefs")
    assert r_lb.status_code == 200
    assert len(r_lb.json()) == 1


def test_reel_agent_tools(reel_client):
    from app.core.toolkits.reel_tools import _exec_reel_tool

    cards = {}
    data, msg = _exec_reel_tool(None, "manage_reel_queue", {"action": "add", "video_id": "abc12345678", "title": "Agent Pick"}, cards)
    assert "Added" in msg
    assert len(cards) == 1
    assert data["item"]["video_id"] == "abc12345678"
    data2, msg2 = _exec_reel_tool(None, "list_reel_channels_and_folders", {}, {})
    assert "Quota" in msg2
    assert "status" in data2


def test_reel_v2_filters_hubs_local_search_pins_and_auto_categorize(reel_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.reel import db as reel_db, extras, youtube_client

    test_db, client = reel_client
    conn = reel_db.get_reel_connection(test_db)
    try:
        reel_db.upsert_channel(conn, "UCai001", "AI Lab", handle="@ailab", description="LLMs & GPUs")
        reel_db.upsert_channel(conn, "UCmkt001", "Macro Desk", handle="@macrodesk", description="Rates & Bonds")
        now = datetime.now(timezone.utc)
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_short_ai",
                "channel_id": "UCai001",
                "channel_title": "AI Lab",
                "title": "Fast GPU Kernel Tip",
                "published_at": (now - timedelta(hours=6)).isoformat(),
                "duration_sec": 600,
                "view_count": 5000,
                "is_short": False,
                "enriched_at": now.isoformat(),
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_long_mkt",
                "channel_id": "UCmkt001",
                "channel_title": "Macro Desk",
                "title": "Deep Bond Market Lecture",
                "published_at": (now - timedelta(days=12)).isoformat(),
                "duration_sec": 3600,
                "view_count": 90000,
                "is_short": False,
                "enriched_at": now.isoformat(),
            },
            commit=True,
        )
        conn.execute(
            "INSERT INTO reel_transcript_cache (video_id, segments_json, language, fetched_at) VALUES (?, ?, 'en', ?)",
            (
                "v_short_ai",
                json.dumps([{"start": 42.5, "duration": 4.0, "text": "Here is the secret warp scheduling trick"}]),
                now.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    # Feed filters: duration_bucket, recency_days, sort_by
    assert client.get("/api/reel/feed?duration_bucket=short").json()["total"] == 1
    assert client.get("/api/reel/feed?duration_bucket=long").json()["items"][0]["video_id"] == "v_long_mkt"
    assert client.get("/api/reel/feed?recency_days=2").json()["items"][0]["video_id"] == "v_short_ai"
    assert client.get("/api/reel/feed?sort_by=views").json()["items"][0]["video_id"] == "v_long_mkt"
    assert client.get("/api/reel/feed?sort_by=shortest").json()["items"][0]["video_id"] == "v_short_ai"

    # Saved queries CRUD
    rq = client.post("/api/reel/saved-queries", json={"label": "Warp Trick", "query": "warp"})
    assert rq.status_code == 200
    qid = rq.json()["id"]
    assert len(client.get("/api/reel/saved-queries").json()) == 1
    assert client.delete(f"/api/reel/saved-queries/{qid}").status_code == 200

    # Local search finds transcript timestamp hits!
    r_ls = client.get("/api/reel/local-search?q=warp")
    assert r_ls.status_code == 200
    hits = r_ls.json()["transcript_hits"]
    assert len(hits) == 1
    assert hits[0]["video_id"] == "v_short_ai"
    assert hits[0]["time_label"] == "0:42"

    # AI Auto-Categorize + Apply + Topic Hubs
    monkeypatch.setattr(
        extras,
        "call_local_loaded_json",
        lambda conn, prompt, **kw: (
            {
                "assignments": [
                    {"channel_id": "UCai001", "folder": "AI & Tech"},
                    {"channel_id": "UCmkt001", "folder": "Markets"},
                ]
            },
            "local:test",
        ),
    )
    r_prop = client.post("/api/reel/channels/auto-categorize", json={"only_unfiled": True})
    assert r_prop.status_code == 200
    assert r_prop.json()["total_channels"] == 2

    r_app = client.post(
        "/api/reel/channels/apply-categorization",
        json={"assignments": r_prop.json()["assignments"]},
    )
    assert r_app.status_code == 200
    assert r_app.json()["created_folders"] == 2
    assert r_app.json()["updated_channels"] == 2

    r_hubs = client.get("/api/reel/hubs?unwatched_only=true&hide_shorts=true")
    assert r_hubs.status_code == 200
    names = {s["name"] for s in r_hubs.json()["shelves"]}
    assert "AI & Tech" in names and "Markets" in names

    # Gentle RSS retry on HTTP 503 -> 200
    calls = {"n": 0}
    monkeypatch.setattr(youtube_client.time, "sleep", lambda s: None)

    def flaky_get(url, headers=None, timeout=8):
        calls["n"] += 1
        resp = MagicMock()
        resp.encoding = "utf-8"
        if calls["n"] == 1:
            resp.status_code = 503
            resp.text = ""
        else:
            resp.status_code = 200
            resp.text = """<?xml version="1.0" encoding="UTF-8"?>
            <feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
              <entry><yt:videoId>retryVid001</yt:videoId><title>Recovered</title></entry>
            </feed>"""
        return resp

    monkeypatch.setattr(youtube_client.requests, "get", flaky_get)
    cid, entries, err = youtube_client._fetch_channel_rss({"channel_id": "UCai001", "title": "AI Lab"})
    assert err is None
    assert len(entries) == 1
    assert calls["n"] == 2


def test_reel_shorts_flag_preserved_across_enrichment(reel_client):
    from app.apps.reel import db as reel_db

    _db_file, client = reel_client
    conn = reel_db.get_reel_connection()
    try:
        reel_db.upsert_channel(conn, "UCtestShort", "Test Ch")
        # 1. RSS flags 157s video via /shorts/ URL, then videos.list enriches without #shorts tag
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid_short_157",
                "channel_id": "UCtestShort",
                "channel_title": "Test Ch",
                "title": "Modern Short Clip",
                "published_at": "2026-12-28T18:00:00+00:00",
                "is_short": True,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid_short_157",
                "channel_id": "UCtestShort",
                "channel_title": "Test Ch",
                "title": "Modern Short Clip",
                "published_at": "2026-12-28T18:00:00+00:00",
                "duration_sec": 157,
                "is_short": False,
                "enriched_at": "2026-12-28T19:00:00+00:00",
            },
            commit=True,
        )
        # 2. Long video (>185s) clears false-positive is_short on enrichment
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid_long_1800",
                "channel_id": "UCtestShort",
                "channel_title": "Test Ch",
                "title": "Full Episode #shorts",
                "published_at": "2026-12-28T17:00:00+00:00",
                "is_short": True,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid_long_1800",
                "channel_id": "UCtestShort",
                "channel_title": "Test Ch",
                "title": "Full Episode #shorts",
                "published_at": "2026-12-28T17:00:00+00:00",
                "duration_sec": 1800,
                "is_short": False,
                "enriched_at": "2026-12-28T19:00:00+00:00",
            },
            commit=True,
        )
        # 3. 71s horizontal game trailer (not a Short) stays visible
        reel_db.upsert_video(
            conn,
            {
                "video_id": "vid_trailer_71",
                "channel_id": "UCtestShort",
                "channel_title": "Test Ch",
                "title": "Iron Husk Official Trailer",
                "published_at": "2026-12-28T16:00:00+00:00",
                "duration_sec": 71,
                "is_short": False,
                "enriched_at": "2026-12-28T19:00:00+00:00",
            },
            commit=True,
        )

        r1 = conn.execute("SELECT is_short FROM reel_videos WHERE video_id = 'vid_short_157'").fetchone()
        r2 = conn.execute("SELECT is_short FROM reel_videos WHERE video_id = 'vid_long_1800'").fetchone()
        assert r1["is_short"] == 1
        assert r2["is_short"] == 0
    finally:
        conn.close()

    resp = client.get("/api/reel/feed?hide_shorts=true")
    assert resp.status_code == 200
    vids = {it["video_id"] for it in resp.json()["items"]}
    assert "vid_short_157" not in vids
    assert "vid_long_1800" in vids
    assert "vid_trailer_71" in vids


def test_reel_credenza_channels_included_without_double_counting(reel_client, monkeypatch):
    from app.apps.reel import db as reel_db

    _db_file, client = reel_client
    conn = reel_db.get_reel_connection()
    try:
        folder = reel_db.create_folder(conn, "AI & Tech", color="rose")
        reel_db.upsert_channel(conn, "UCoverlap01", "Overlap Ch", folder_id=folder["id"])
        reel_db.upsert_channel(conn, "UCdisabled01", "Disabled Overlap", folder_id=folder["id"])
        reel_db.update_channel(conn, "UCdisabled01", enabled=False)

        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_overlap_1",
                "channel_id": "UCoverlap01",
                "channel_title": "Overlap Ch",
                "title": "Overlap Video",
                "published_at": "2026-12-28T18:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_disabled_1",
                "channel_id": "UCdisabled01",
                "channel_title": "Disabled Overlap",
                "title": "Disabled Video",
                "published_at": "2026-12-28T17:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_cred_only_1",
                "channel_id": "UCcredOnly01",
                "channel_title": "Cred Only Ch",
                "title": "Credenza Video",
                "published_at": "2026-12-28T16:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.set_setting(conn, "include_credenza_channels", "1")
    finally:
        conn.close()

    fake_credenza = [
        {
            "channel_id": "UCoverlap01",
            "title": "Overlap Ch",
            "handle": "@overlap",
            "thumbnail_url": None,
            "description": "Tracked in Credenza (Alpha)",
            "folder_id": None,
            "folder_name": "Credenza",
            "folder_color": "cyan",
            "source": "credenza:alpha",
            "oauth_subscription_id": None,
            "enabled": True,
            "added_at": "",
            "last_fetched_at": None,
            "video_count": 0,
            "is_credenza_virtual": True,
            "credenza_apps": ["Alpha"],
        },
        {
            "channel_id": "UCdisabled01",
            "title": "Disabled Overlap",
            "handle": "@disabled",
            "thumbnail_url": None,
            "description": "Tracked in Credenza (Sidequest)",
            "folder_id": None,
            "folder_name": "Credenza",
            "folder_color": "cyan",
            "source": "credenza:sidequest",
            "oauth_subscription_id": None,
            "enabled": True,
            "added_at": "",
            "last_fetched_at": None,
            "video_count": 0,
            "is_credenza_virtual": True,
            "credenza_apps": ["Sidequest"],
        },
        {
            "channel_id": "UCcredOnly01",
            "title": "Cred Only Ch",
            "handle": "@credonly",
            "thumbnail_url": None,
            "description": "Tracked in Credenza (Alpha)",
            "folder_id": None,
            "folder_name": "Credenza",
            "folder_color": "cyan",
            "source": "credenza:alpha",
            "oauth_subscription_id": None,
            "enabled": True,
            "added_at": "",
            "last_fetched_at": None,
            "video_count": 0,
            "is_credenza_virtual": True,
            "credenza_apps": ["Alpha"],
        },
    ]
    monkeypatch.setattr(reel_db, "load_credenza_suite_channels", lambda backend_dir=None: fake_credenza)
    from app.apps.reel import router as reel_router

    monkeypatch.setattr(reel_router, "load_credenza_suite_channels", lambda backend_dir=None: fake_credenza)

    # 1. Channels list deduplicates overlap, attaches credenza_apps badge, and populates video_count on virtual channel
    ch_resp = client.get("/api/reel/channels?include_credenza=true")
    assert ch_resp.status_code == 200
    ch_list = ch_resp.json()
    cids = [c["channel_id"] for c in ch_list]
    assert len(cids) == len(set(cids)) == 3
    by_id = {c["channel_id"]: c for c in ch_list}
    assert by_id["UCoverlap01"]["is_credenza_virtual"] is False
    assert by_id["UCoverlap01"]["credenza_apps"] == ["Alpha"]
    assert by_id["UCcredOnly01"]["is_credenza_virtual"] is True
    assert by_id["UCcredOnly01"]["video_count"] == 1

    # 2. Overall feed includes Credenza-only + enabled overlapping videos once each, excludes disabled overlapping channel
    feed_resp = client.get("/api/reel/feed?unwatched_only=true&hide_shorts=true")
    assert feed_resp.status_code == 200
    feed_data = feed_resp.json()
    feed_ids = [v["video_id"] for v in feed_data["items"]]
    assert feed_data["total"] == 2
    assert set(feed_ids) == {"v_overlap_1", "v_cred_only_1"}
    feed_by_id = {v["video_id"]: v for v in feed_data["items"]}
    assert feed_by_id["v_overlap_1"]["folder_name"] == "AI & Tech"
    assert feed_by_id["v_overlap_1"]["credenza_apps"] == ["Alpha"]
    assert feed_by_id["v_cred_only_1"]["folder_name"] == "Credenza"
    assert feed_by_id["v_cred_only_1"]["credenza_apps"] == ["Alpha"]

    # 3. Topic Hubs has zero duplicate videos and shelf totals sum exactly to overall feed total
    hubs_resp = client.get("/api/reel/hubs?unwatched_only=true&hide_shorts=true")
    assert hubs_resp.status_code == 200
    shelves = hubs_resp.json()["shelves"]
    hub_video_ids = [v["video_id"] for s in shelves for v in s["videos"]]
    assert len(hub_video_ids) == len(set(hub_video_ids)) == 2
    assert sum(s["total"] for s in shelves) == feed_data["total"] == 2
    cred_shelf = next(s for s in shelves if s["folder_id"] == "credenza")
    assert cred_shelf["total"] == 1
    assert [v["video_id"] for v in cred_shelf["videos"]] == ["v_cred_only_1"]


def test_reel_credenza_folder_assignment_and_ai_auto_categorize(reel_client, monkeypatch):
    from app.apps.reel import db as reel_db, extras, router as reel_router

    _db_file, client = reel_client
    conn = reel_db.get_reel_connection()
    try:
        ai_folder = reel_db.create_folder(conn, "AI & Tech", color="rose")
        fin_folder = reel_db.create_folder(conn, "Markets & Finance", color="cyan")
        reel_db.upsert_channel(conn, "UCsubAI", "Sub AI", folder_id=ai_folder["id"])
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_sub_1",
                "channel_id": "UCsubAI",
                "channel_title": "Sub AI",
                "title": "Subscribed Video",
                "published_at": "2026-12-28T18:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_virt_alpha",
                "channel_id": "UCvirtAlpha",
                "channel_title": "Ben Felix",
                "title": "Factor Investing 101",
                "published_at": "2026-12-28T17:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.upsert_video(
            conn,
            {
                "video_id": "v_virt_side",
                "channel_id": "UCvirtSide",
                "channel_title": "Digital Foundry",
                "title": "Shader Compilation",
                "published_at": "2026-12-28T16:00:00+00:00",
                "is_short": False,
            },
            commit=True,
        )
        reel_db.set_setting(conn, "include_credenza_channels", "1")
    finally:
        conn.close()

    fake_credenza = [
        {
            "channel_id": "UCvirtAlpha",
            "title": "Ben Felix",
            "handle": "@BenFelixCSI",
            "thumbnail_url": None,
            "description": "Tracked in Credenza (Alpha)",
            "folder_id": None,
            "folder_name": "Credenza",
            "folder_color": "cyan",
            "source": "credenza:alpha",
            "oauth_subscription_id": None,
            "enabled": True,
            "added_at": "",
            "last_fetched_at": None,
            "video_count": 0,
            "is_credenza_virtual": True,
            "credenza_apps": ["Alpha"],
        },
        {
            "channel_id": "UCvirtSide",
            "title": "Digital Foundry",
            "handle": "@DigitalFoundry",
            "thumbnail_url": None,
            "description": "Tracked in Credenza (Sidequest)",
            "folder_id": None,
            "folder_name": "Credenza",
            "folder_color": "cyan",
            "source": "credenza:sidequest",
            "oauth_subscription_id": None,
            "enabled": True,
            "added_at": "",
            "last_fetched_at": None,
            "video_count": 0,
            "is_credenza_virtual": True,
            "credenza_apps": ["Sidequest"],
        },
    ]
    monkeypatch.setattr(reel_db, "load_credenza_suite_channels", lambda backend_dir=None: fake_credenza)
    monkeypatch.setattr(reel_router, "load_credenza_suite_channels", lambda backend_dir=None: fake_credenza)
    monkeypatch.setattr(extras, "load_credenza_suite_channels", lambda backend_dir=None: fake_credenza)

    # 1. Initially both virtual Credenza channels report folder_id=None
    ch_init = {c["channel_id"]: c for c in client.get("/api/reel/channels?include_credenza=true").json()}
    assert ch_init["UCvirtAlpha"]["folder_id"] is None
    assert ch_init["UCvirtSide"]["folder_id"] is None

    # 2. Manual PATCH assigns & clears folder on virtual channel
    pr = client.patch("/api/reel/channels/UCvirtAlpha", json={"folder_id": fin_folder["id"]})
    assert pr.status_code == 200
    assert pr.json()["folder_id"] == fin_folder["id"]
    assert pr.json()["folder_name"] == "Markets & Finance"
    assert pr.json()["video_count"] == 1

    # Folder-filtered feed & folder counts include the categorized virtual channel
    f_feed = client.get(f"/api/reel/feed?folder_id={fin_folder['id']}&unwatched_only=true&hide_shorts=true")
    assert f_feed.status_code == 200
    assert [v["video_id"] for v in f_feed.json()["items"]] == ["v_virt_alpha"]
    assert f_feed.json()["items"][0]["folder_name"] == "Markets & Finance"
    assert f_feed.json()["items"][0]["credenza_apps"] == ["Alpha"]

    folders_now = {f["id"]: f for f in client.get("/api/reel/folders").json()}
    assert folders_now[fin_folder["id"]]["channel_count"] == 1
    assert folders_now[fin_folder["id"]]["unwatched_count"] == 1

    # Topic Hubs keeps disjoint shelves: alpha in Markets & Finance, sidequest in Credenza Channels, sum == 3
    all_feed = client.get("/api/reel/feed?unwatched_only=true&hide_shorts=true").json()
    assert all_feed["total"] == 3
    hubs = client.get("/api/reel/hubs?unwatched_only=true&hide_shorts=true").json()["shelves"]
    hub_vids = [v["video_id"] for s in hubs for v in s["videos"]]
    assert len(hub_vids) == len(set(hub_vids)) == 3
    assert sum(s["total"] for s in hubs) == all_feed["total"] == 3
    cred_shelf = next(s for s in hubs if s["folder_id"] == "credenza")
    assert [v["video_id"] for v in cred_shelf["videos"]] == ["v_virt_side"]

    # 3. AI Auto-Organize (only_unfiled=True, include_credenza=True) picks up ONLY UCvirtSide
    monkeypatch.setattr(
        extras,
        "call_local_loaded_json",
        lambda conn, prompt, **kw: (
            {"assignments": [{"channel_id": "UCvirtSide", "folder": "Gaming"}]},
            "local:test",
        ),
    )
    prop = client.post("/api/reel/channels/auto-categorize", json={"only_unfiled": True, "include_credenza": True})
    assert prop.status_code == 200
    assert prop.json()["total_channels"] == 1
    assert prop.json()["assignments"][0]["channel_id"] == "UCvirtSide"

    app_res = client.post("/api/reel/channels/apply-categorization", json={"assignments": prop.json()["assignments"]})
    assert app_res.status_code == 200
    assert app_res.json()["updated_channels"] == 1
    gaming = next(f for f in app_res.json()["folders"] if f["name"] == "Gaming")
    assert gaming["channel_count"] == 1

    # After categorizing both, Credenza Channels shelf disappears and sum still == 3
    hubs2 = client.get("/api/reel/hubs?unwatched_only=true&hide_shorts=true").json()["shelves"]
    assert all(s["folder_id"] != "credenza" for s in hubs2)
    assert sum(s["total"] for s in hubs2) == 3

    # 4. Clear folder + delete folder cleans up reel_credenza_folders
    clr = client.patch("/api/reel/channels/UCvirtAlpha", json={"clear_folder": True})
    assert clr.status_code == 200
    assert clr.json()["folder_id"] is None

    assert client.delete(f"/api/reel/folders/{gaming['id']}").status_code == 200
    ch_after = {c["channel_id"]: c for c in client.get("/api/reel/channels?include_credenza=true").json()}
    assert ch_after["UCvirtSide"]["folder_id"] is None


