import json
from pathlib import Path
import sqlite3
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database


@pytest.fixture
def system_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_system.db"
    monkeypatch.setattr(database, "DB_PATH", db_file)
    database.init_db(db_file)
    return db_file, TestClient(main.app)


def test_system_settings_defaults_and_updates(system_client):
    db_file, client = system_client

    r_get = client.get("/api/system/settings")
    assert r_get.status_code == 200
    body = r_get.json()
    assert body["gemini_api_key"] == ""
    assert body["gemini_api_key_configured"] is False
    assert body["gemini_api_key_masked"] == ""
    assert body["gemini_model"] == "gemini-3.5-flash-lite"
    assert body["gemini_live_model"] == "gemini-4-live"
    assert any(m["id"] == "gemini-4-hydrogen" for m in body["available_gemini_models"])
    assert any(m["id"] == "gemini-4-carbon" for m in body["available_gemini_models"])
    assert any(m["id"] == "gemini-4-live" for m in body["available_gemini_live_models"])
    assert body["tmdb_api_key_configured"] is False
    assert body["enabled_apps"]["stocks"] is True
    assert body["enabled_apps"]["essays"] is True
    assert body["enabled_apps"]["watchroom"] is True
    assert body["background_jobs"]["stocks_watchlist_refresh"] is True
    assert {a["id"] for a in body["registered_apps"]} == {"stocks", "essays", "baseball", "sitroom", "watchroom", "trips", "games"}
    assert {j["id"] for j in body["registered_jobs"]} == {"stocks_watchlist_refresh", "sitroom_intel_refresh"}

    r_put = client.put(
        "/api/system/settings",
        json={
            "gemini_api_key": "test-shared-key",
            "gemini_model": "gemini-4-hydrogen",
            "gemini_live_model": "gemini-3.8-live-extended-thinking",
            "tmdb_api_key": "tmdb-v3-secret-9999",
            "google_places_api_key": "gplaces-secret-4321",
            "ticketmaster_api_key": "tm-secret-7788",
            "home_city": "Pittsburgh, PA",
            "home_airport": "pit",
            "enabled_apps": {"stocks": False},
            "background_jobs": {"stocks_watchlist_refresh": False},
        },
    )
    assert r_put.status_code == 200
    updated = r_put.json()
    assert updated["gemini_api_key"] == ""
    assert updated["gemini_api_key_configured"] is True
    assert updated["gemini_api_key_masked"] == "••••-key"
    assert updated["gemini_model"] == "gemini-4-hydrogen"
    assert updated["gemini_live_model"] == "gemini-3.8-live-extended-thinking"
    assert updated["tmdb_api_key_configured"] is True
    assert updated["tmdb_api_key_masked"] == "••••9999"
    assert updated["google_places_api_key_configured"] is True
    assert updated["google_places_api_key_masked"] == "••••4321"
    assert updated["ticketmaster_api_key_configured"] is True
    assert updated["ticketmaster_api_key_masked"] == "••••7788"
    assert updated["home_city"] == "Pittsburgh, PA"
    assert updated["home_airport"] == "PIT"
    assert updated["enabled_apps"]["stocks"] is False
    assert updated["enabled_apps"]["essays"] is True
    assert updated["background_jobs"]["stocks_watchlist_refresh"] is False

    conn = database.get_connection(db_file)
    try:
        cfg = database.get_core_settings(conn)
        assert cfg["gemini_api_key"] == "test-shared-key"
        assert cfg["tmdb_api_key"] == "tmdb-v3-secret-9999"
    finally:
        conn.close()

    r_bad_model = client.put("/api/system/settings", json={"gemini_model": "not-a-real-model"})
    assert r_bad_model.status_code == 400
    r_bad_live = client.put("/api/system/settings", json={"gemini_live_model": "invalid-live"})
    assert r_bad_live.status_code == 400

    r_clear = client.put(
        "/api/system/settings",
        json={"clear_gemini_api_key": True, "clear_tmdb_api_key": True},
    )
    assert r_clear.status_code == 200
    cleared = r_clear.json()
    assert cleared["gemini_api_key"] == ""
    assert cleared["gemini_api_key_configured"] is False
    assert cleared["gemini_api_key_masked"] == ""
    assert cleared["tmdb_api_key_configured"] is False


def test_system_settings_forbids_disabling_all_apps(system_client):
    _, client = system_client

    r_bad = client.put(
        "/api/system/settings",
        json={"enabled_apps": {"stocks": False, "essays": False, "baseball": False, "sitroom": False, "watchroom": False, "trips": False, "games": False}},
    )
    assert r_bad.status_code == 400
    assert "At least one app" in r_bad.json()["detail"]


def test_legacy_gemini_key_migration_and_refresh_guard(tmp_path):
    db_file = tmp_path / "legacy_key.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('gemini_api_key', ?)",
        (json.dumps("legacy-gemini-123"),),
    )
    conn.commit()
    conn.close()

    database.init_db(db_file)
    conn2 = database.get_connection(db_file)
    try:
        core_cfg = database.get_core_settings(conn2)
        assert core_cfg["gemini_api_key"] == "legacy-gemini-123"
        assert main._should_run_stocks_refresh(conn2) is True

        # Disabling background job suppresses refresh loop
        database.save_core_settings(conn2, {"background_jobs": {"stocks_watchlist_refresh": False}})
        assert main._should_run_stocks_refresh(conn2) is False

        assert main._should_run_sitroom_refresh(conn2) is True
        database.save_core_settings(conn2, {"background_jobs": {"sitroom_intel_refresh": False}})
        assert main._should_run_sitroom_refresh(conn2) is False
        database.save_core_settings(
            conn2,
            {
                "enabled_apps": {"sitroom": False, "essays": True},
                "background_jobs": {"sitroom_intel_refresh": True},
            },
        )
        assert main._should_run_sitroom_refresh(conn2) is False

        # Disabling stocks app also suppresses refresh loop even if job flag is True
        database.save_core_settings(
            conn2,
            {
                "enabled_apps": {"stocks": False, "essays": True},
                "background_jobs": {"stocks_watchlist_refresh": True},
            },
        )
        assert main._should_run_stocks_refresh(conn2) is False

        assert main._should_run_sitroom_refresh(conn2) is True
        database.save_core_settings(conn2, {"background_jobs": {"sitroom_intel_refresh": False}})
        assert main._should_run_sitroom_refresh(conn2) is False
        database.save_core_settings(
            conn2,
            {
                "enabled_apps": {"sitroom": False, "essays": True},
                "background_jobs": {"sitroom_intel_refresh": True},
            },
        )
        assert main._should_run_sitroom_refresh(conn2) is False
    finally:
        conn2.close()
