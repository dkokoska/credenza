"""Unit tests for the Companion Dock Hi-Fi Radio metadata proxy."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core import hifi_radio
from app.main import app


@pytest.fixture(autouse=True)
def _reset_cache():
    hifi_radio.clear_hifi_radio_cache()
    yield
    hifi_radio.clear_hifi_radio_cache()


def test_offline_guard_returns_empty_under_testing(monkeypatch):
    monkeypatch.setenv("CREDENZA_TESTING", "1")
    data = hifi_radio.get_hifi_radio_now_playing(force=True)
    assert data == {}


def test_parses_rp_and_somafm_and_caches(monkeypatch):
    calls = []

    def fake_fetch(url: str):
        calls.append(url)
        if "radioparadise.com" in url:
            if "chan=0" in url:
                return {"artist": "Khruangbin", "title": "Time (You and I)", "album": "Mordechai"}
            if "chan=1" in url:
                return {"artist": "Ólafur Arnalds", "title": "Saman"}
            return {}
        if "somafm.com/channels.json" in url:
            return {
                "channels": [
                    {
                        "id": "groovesalad",
                        "lastPlaying": "Tycho - Awake - Deluxe",
                        "listeners": "1248",
                    },
                    {
                        "id": "dronezone",
                        "lastPlaying": "Ambient One",
                        "listeners": 512,
                    },
                    {
                        "id": "ignored_station",
                        "lastPlaying": "Skip - Me",
                        "listeners": 10,
                    },
                ]
            }
        return None

    monkeypatch.setattr(hifi_radio, "_fetch_json", fake_fetch)

    first = hifi_radio.get_hifi_radio_now_playing(force=True)
    assert first["rp-main"] == {
        "artist": "Khruangbin",
        "title": "Time (You and I)",
        "album": "Mordechai",
    }
    assert first["rp-mellow"] == {
        "artist": "Ólafur Arnalds",
        "title": "Saman",
    }
    assert first["somafm-groovesalad"] == {
        "artist": "Tycho",
        "title": "Awake - Deluxe",
        "listeners": 1248,
    }
    assert first["somafm-dronezone"] == {
        "artist": "SomaFM",
        "title": "Ambient One",
        "listeners": 512,
    }
    assert "ignored_station" not in first
    initial_calls = len(calls)
    assert initial_calls == 5

    # Cached hit does not invoke _fetch_json again
    second = hifi_radio.get_hifi_radio_now_playing(force=False)
    assert second == first
    assert len(calls) == initial_calls

    # Force bypasses cache
    third = hifi_radio.get_hifi_radio_now_playing(force=True)
    assert third == first
    assert len(calls) == initial_calls * 2


def test_endpoint_returns_200(monkeypatch):
    def fake_fetch(url: str):
        if "chan=0" in url:
            return {"artist": "Radiohead", "title": "Everything In Its Right Place"}
        return None

    monkeypatch.setattr(hifi_radio, "_fetch_json", fake_fetch)

    client = TestClient(app)
    resp = client.get("/api/system/hifi-radio/now-playing?force=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["rp-main"]["artist"] == "Radiohead"
    assert body["rp-main"]["title"] == "Everything In Its Right Place"
