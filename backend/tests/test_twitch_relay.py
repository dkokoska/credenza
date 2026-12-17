from fastapi.testclient import TestClient

from app import main
from app.core import twitch_relay


class _FakeResp:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self.encoding = "utf-8"

    def json(self):
        return self._json_data


def test_twitch_live_m3u8_relay_success_offline_and_validation(monkeypatch):
    client = TestClient(main.app)

    def _fake_post(url, headers=None, json=None, timeout=10):
        return _FakeResp(
            200,
            {"data": {"streamPlaybackAccessToken": {"value": "tok_val", "signature": "sig_hex"}}},
        )

    def _fake_get_ok(url, params=None, headers=None, timeout=10):
        assert "gamesdonequick.m3u8" in url
        assert params["token"] == "tok_val"
        assert params["sig"] == "sig_hex"
        return _FakeResp(200, text="#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=6000000\nhttps://video-weaver.example/v1.m3u8\n")

    monkeypatch.setattr(twitch_relay.requests, "post", _fake_post)
    monkeypatch.setattr(twitch_relay.requests, "get", _fake_get_ok)

    res = client.get("/api/media/twitch/live/GamesDoneQuick.m3u8")
    assert res.status_code == 200
    assert "application/vnd.apple.mpegurl" in res.headers["content-type"]
    assert res.headers["cache-control"] == "no-store"
    assert "#EXTM3U" in res.text

    # Offline channel (Usher 404)
    monkeypatch.setattr(twitch_relay.requests, "get", lambda *a, **kw: _FakeResp(404, text="offline"))
    res_off = client.get("/api/media/twitch/live/offline_ch.m3u8")
    assert res_off.status_code == 404

    # Invalid channel name rejected cleanly
    res_bad = client.get("/api/media/twitch/live/bad!channel.m3u8")
    assert res_bad.status_code == 400


def test_twitch_vod_m3u8_relay_and_clip_redirect(monkeypatch):
    client = TestClient(main.app)

    def _fake_post(url, headers=None, json=None, timeout=10):
        q = (json or {}).get("query") or ""
        if "ClipPlaybackAccess" in q:
            slug = (json.get("variables") or {}).get("slug")
            if slug == "MissingSlug":
                return _FakeResp(200, {"data": {"clip": None}})
            return _FakeResp(
                200,
                {
                    "data": {
                        "clip": {
                            "title": "Clutch Play",
                            "playbackAccessToken": {"signature": "csig", "value": "ctok"},
                            "videoQualities": [
                                {"quality": "720", "frameRate": 60, "sourceURL": "https://cdn.example/clip-720.mp4"},
                                {"quality": "1080", "frameRate": 60, "sourceURL": "https://cdn.example/clip-1080.mp4"},
                            ],
                        }
                    }
                },
            )
        return _FakeResp(
            200,
            {"data": {"videoPlaybackAccessToken": {"value": "vtok", "signature": "vsig"}}},
        )

    monkeypatch.setattr(twitch_relay.requests, "post", _fake_post)
    monkeypatch.setattr(
        twitch_relay.requests,
        "get",
        lambda *a, **kw: _FakeResp(200, text="#EXTM3U\nhttps://cdn.example/vod.m3u8\n"),
    )

    vod_res = client.get("/api/media/twitch/vod/123456789.m3u8")
    assert vod_res.status_code == 200
    assert "#EXTM3U" in vod_res.text

    assert client.get("/api/media/twitch/vod/abc.m3u8").status_code == 400

    clip_meta = client.get("/api/media/twitch/clip/ClutchSlug-123")
    assert clip_meta.status_code == 200
    body = clip_meta.json()
    assert body["quality"] == "1080"
    assert "sig=csig" in body["mp4_url"]
    assert "token=ctok" in body["mp4_url"]

    clip_redir = client.get("/api/media/twitch/clip/ClutchSlug-123.mp4", follow_redirects=False)
    assert clip_redir.status_code == 302
    assert clip_redir.headers["location"].startswith("https://cdn.example/clip-1080.mp4?")

    assert client.get("/api/media/twitch/clip/MissingSlug").status_code == 404
