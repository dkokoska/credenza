import json
from pathlib import Path
import sqlite3
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app import main
from app.core import database, llm
from app.core.plugins import discover_app_plugins
from app.core.url_safety import validate_local_llm_url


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
    assert any(m["id"] == "gemini-helium" for m in body["available_gemini_models"])
    assert any(m["id"] == "gemini-4-hydrogen" for m in body["available_gemini_models"])
    assert any(m["id"] == "gemini-4-carbon" for m in body["available_gemini_models"])
    assert not any(m["id"] == "gemini-4-argon" for m in body["available_gemini_models"])
    assert any(m["id"] == "gemini-4-live" for m in body["available_gemini_live_models"])
    assert body["tmdb_api_key_configured"] is False
    assert body["enabled_apps"]["stocks"] is True
    assert body["enabled_apps"]["chef"] is True
    assert body["enabled_apps"]["watchroom"] is True
    assert body["background_jobs"]["stocks_watchlist_refresh"] is True
    plugins = discover_app_plugins()
    expected_apps = {"stocks", "baseball", "chef", "sitroom", "watchroom", "reel", "trips", "games", "sidequest", "photos"} | {
        p.app_id for p in plugins
    }
    expected_jobs = {
        "stocks_ticker_pulse",
        "stocks_watchlist_refresh",
        "stocks_local_digest",
        "stocks_local_filings",
        "stocks_maintenance",
        "stocks_metis_portfolio",
        "sitroom_intel_refresh",
        "sitroom_local_triage",
        "sitroom_wire_synthesis",
        "sitroom_video_summaries",
        "baseball_local_scout",
        "photos_library_scan",
        "photos_local_vision",
        "photos_local_faces",
        "chef_local_photo_painter",
        "metis_proactive_pulse",
        "metis_memory_consolidation",
        "metis_mnemosyne_cycle",
    }
    for plugin in plugins:
        if plugin.app_definition is not None:
            expected_jobs.update(j.id for j in plugin.app_definition.background_jobs)
    assert {a["id"] for a in body["registered_apps"]} == expected_apps
    assert {j["id"] for j in body["registered_jobs"]} == expected_jobs
    assert body["background_jobs"]["stocks_local_digest"] is False
    assert body["background_jobs"]["stocks_local_filings"] is False
    assert body["background_jobs"]["sitroom_local_triage"] is False
    assert body["background_jobs"]["sitroom_wire_synthesis"] is False
    assert body["background_jobs"]["sitroom_video_summaries"] is True
    assert body["background_jobs"]["baseball_local_scout"] is False
    assert body["job_intervals_sec"]["sitroom_intel_refresh"] == 1800
    assert body["job_intervals_sec"]["sitroom_local_triage"] == 1800
    assert body["job_intervals_sec"]["sitroom_wire_synthesis"] == 1800
    assert body["chef_flux_batch_size"] == 24
    assert body["chef_flux_gpu_batch_size"] == 2
    assert body["photos_vision_batch_size"] == 24

    r_put = client.put(
        "/api/system/settings",
        json={
            "gemini_api_key": "test-shared-key",
            "gemini_model": "gemini-helium",
            "gemini_live_model": "gemini-3.8-live-extended-thinking",
            "tmdb_api_key": "tmdb-v3-secret-9999",
            "google_places_api_key": "gplaces-secret-4321",
            "ticketmaster_api_key": "tm-secret-7788",
            "home_city": "Pittsburgh, PA",
            "home_airport": "pit",
            "enabled_apps": {"stocks": False},
            "background_jobs": {"stocks_watchlist_refresh": False},
            "chef_flux_batch_size": 48,
            "chef_flux_gpu_batch_size": 3,
            "photos_vision_batch_size": 32,
        },
    )
    assert r_put.status_code == 200
    updated = r_put.json()
    assert updated["chef_flux_batch_size"] == 48
    assert updated["chef_flux_gpu_batch_size"] == 3
    assert updated["photos_vision_batch_size"] == 32
    assert updated["gemini_api_key"] == ""
    assert updated["gemini_api_key_configured"] is True
    assert updated["gemini_api_key_masked"] == "••••-key"
    assert updated["gemini_model"] == "gemini-helium"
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
    assert updated["enabled_apps"]["chef"] is True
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
        json={
            "clear_gemini_api_key": True,
            "clear_tmdb_api_key": True,
            "chef_flux_batch_size": 999,
            "chef_flux_gpu_batch_size": 99,
            "photos_vision_batch_size": 999,
        },
    )
    assert r_clear.status_code == 200
    cleared = r_clear.json()
    assert cleared["gemini_api_key"] == ""
    assert cleared["gemini_api_key_configured"] is False
    assert cleared["gemini_api_key_masked"] == ""
    assert cleared["tmdb_api_key_configured"] is False
    assert cleared["chef_flux_batch_size"] == 200
    assert cleared["chef_flux_gpu_batch_size"] == 4
    assert cleared["photos_vision_batch_size"] == 100


def test_system_settings_forbids_disabling_all_apps(system_client):
    _, client = system_client

    disabled_apps = {"stocks": False, "baseball": False, "chef": False, "sitroom": False, "watchroom": False, "reel": False, "trips": False, "games": False, "sidequest": False, "photos": False}
    for plugin in discover_app_plugins():
        disabled_apps[plugin.app_id] = False
    r_bad = client.put(
        "/api/system/settings",
        json={"enabled_apps": disabled_apps},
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
                "enabled_apps": {"sitroom": False, "chef": True},
                "background_jobs": {"sitroom_intel_refresh": True},
            },
        )
        assert main._should_run_sitroom_refresh(conn2) is False

        # Disabling stocks app also suppresses refresh loop even if job flag is True
        database.save_core_settings(
            conn2,
            {
                "enabled_apps": {"stocks": False, "chef": True},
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
                "enabled_apps": {"sitroom": False, "chef": True},
                "background_jobs": {"sitroom_intel_refresh": True},
            },
        )
        assert main._should_run_sitroom_refresh(conn2) is False
    finally:
        conn2.close()


def test_local_llm_url_validation_and_settings_persistence(system_client):
    _, client = system_client

    assert validate_local_llm_url("http://127.0.0.1:8081/") == "http://127.0.0.1:8081"
    assert validate_local_llm_url("http://192.168.1.50:8080") == "http://192.168.1.50:8080"
    assert validate_local_llm_url("http://mac-studio.local:8081") == "http://mac-studio.local:8081"

    for bad_url in (
        "https://8.8.8.8:8081",
        "http://169.254.169.254/latest",
        "http://user:pass@127.0.0.1:8081",
        "ftp://127.0.0.1:8081",
        "https://evil.com",
    ):
        r_bad = client.put("/api/system/settings", json={"local_llm_url": bad_url})
        assert r_bad.status_code == 400

    assert client.put("/api/system/settings", json={"local_llm_routing": "bogus"}).status_code == 400
    assert client.put("/api/system/settings", json={"local_llm_app_routes": {"chef": "bogus"}}).status_code == 400

    r_ok = client.put(
        "/api/system/settings",
        json={
            "local_llm_enabled": True,
            "local_llm_url": "http://127.0.0.1:8081/",
            "local_llm_model": "unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M",
            "local_llm_routing": "hybrid",
            "local_llm_app_routes": {
                "chef": "local_only",
                "stocks": "cloud",
                "games": "inherit",
            },
        },
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["local_llm_enabled"] is True
    assert body["local_llm_url"] == "http://127.0.0.1:8081"
    assert body["local_llm_model"] == "unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M"
    assert body["local_llm_routing"] == "hybrid"
    assert body["local_llm_app_routes"] == {"chef": "local_only", "stocks": "cloud"}


def test_local_llm_probe_endpoint_router_mode(system_client, monkeypatch):
    _, client = system_client
    llm._LOCAL_MODELS_CACHE.clear()

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    def fake_get(url, timeout=5):
        assert url == "http://127.0.0.1:8081/v1/models"
        return _FakeResp(
            200,
            {
                "data": [
                    {
                        "id": "ggml-org/gemma-4-e4b-it-GGUF:Q4_0",
                        "status": {"value": "unloaded"},
                        "architecture": {"input_modalities": ["text", "image"]},
                        "meta": {"n_ctx": 16384},
                    },
                    {
                        "id": "unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M",
                        "status": {"value": "loaded"},
                        "architecture": {"input_modalities": ["text"]},
                        "meta": {"n_ctx": 16384},
                        "memory": {
                            "effective": {
                                "devices": [
                                    {"kind": "device", "model": 2483623296, "context": 1143472128, "compute": 92551184},
                                    {"kind": "host", "model": 504161280, "context": 0, "compute": 42223712},
                                ]
                            }
                        },
                    },
                ]
            },
        )

    def fake_post(url, json=None, timeout=None):
        assert url == "http://127.0.0.1:8081/v1/chat/completions"
        assert json["model"] == "unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M"
        return _FakeResp(
            200,
            {
                "choices": [{"message": {"role": "assistant", "content": '{"status": "ok"}'}}],
                "timings": {"predicted_per_second": 64.25},
            },
        )

    monkeypatch.setattr(llm.requests, "get", fake_get)
    monkeypatch.setattr(llm.requests, "post", fake_post)

    r = client.post("/api/system/local-llm/probe", json={"url": "http://127.0.0.1:8081", "run_test": True})
    assert r.status_code == 200
    data = r.json()
    assert data["reachable"] is True
    assert data["loaded_model"] == "unsloth/Phi-4-mini-instruct-GGUF:Q4_K_M"
    assert data["test_ok"] is True
    assert data["tokens_per_sec"] == 64.2 or data["tokens_per_sec"] == 64.3
    assert data["models"][1]["vram_gb"] == 3.72

    assert client.post("/api/system/local-llm/probe", json={"url": "https://8.8.8.8"}).status_code == 400


def test_local_llm_hybrid_privacy_per_app_and_tool_calling(system_client, monkeypatch):
    db_file, _ = system_client
    llm._LOCAL_MODELS_CACHE.clear()

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    conn = database.get_connection(db_file)
    try:
        database.save_core_settings(
            conn,
            {
                "gemini_api_key": "",
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:8081",
                "local_llm_model": "Phi-4-mini",
                "local_llm_routing": "hybrid",
                "local_llm_app_routes": {"chef": "local_only", "stocks": "cloud"},
            },
        )
        # Hybrid allows running without Gemini key via sentinel
        assert llm.require_gemini_key(conn, app_id="chef") == llm.LOCAL_LLM_SENTINEL
    finally:
        conn.close()

    # 1. Local text JSON call succeeds without Gemini key and strips <think> blocks
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, json))
        if url.startswith("http://127.0.0.1:8081"):
            return _FakeResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": '<think>private reasoning</think>\n{"answer": "local-ok"}',
                            }
                        }
                    ]
                },
            )
        return _FakeResp(
            200,
            {"candidates": [{"content": {"parts": [{"text": '{"answer": "cloud-ok"}'}]}}]},
        )

    monkeypatch.setattr(llm.requests, "post", fake_post)
    monkeypatch.setattr(
        llm.requests,
        "get",
        lambda url, timeout=5: _FakeResp(
            200,
            {
                "data": [
                    {
                        "id": "Phi-4-mini",
                        "status": {"value": "loaded"},
                        "architecture": {"input_modalities": ["text"]},
                    }
                ]
            },
        ),
    )

    tok_chef = llm.set_active_llm_app("chef")
    try:
        out = llm.call_gemini_json(llm.LOCAL_LLM_SENTINEL, "Say ok")
        assert out == {"answer": "local-ok"}
        assert llm.get_last_llm_model_used() == "local:Phi-4-mini"
    finally:
        llm.reset_active_llm_app(tok_chef)

    # 2. Per-app override: stocks=cloud uses Gemini even when global routing is hybrid
    tok_stocks = llm.set_active_llm_app("stocks")
    try:
        out_cloud = llm.call_gemini_json("real-gemini-key", "Say ok")
        assert out_cloud == {"answer": "cloud-ok"}
        assert calls[-1][0].startswith("https://generativelanguage.googleapis.com/")
    finally:
        llm.reset_active_llm_app(tok_stocks)

    # 3. Multimodal fallback on text-only local model: hybrid falls back to Gemini; local_only blocks
    tok_games = llm.set_active_llm_app("games")
    try:
        out_mm_fallback = llm.call_gemini_multimodal_json(
            "real-gemini-key", "Describe image", "image/png", b"\x89PNG\r\n\x1a\n"
        )
        assert out_mm_fallback == {"answer": "cloud-ok"}
    finally:
        llm.reset_active_llm_app(tok_games)

    tok_chef = llm.set_active_llm_app("chef")
    try:
        with pytest.raises(ValueError, match="does not support"):
            llm.call_gemini_multimodal_json(
                "real-gemini-key", "Describe image", "image/png", b"\x89PNG\r\n\x1a\n"
            )
    finally:
        llm.reset_active_llm_app(tok_chef)

    # 4. Hybrid falls back to Gemini on local error; local_only refuses fallback
    def failing_local_post(url, headers=None, json=None, timeout=None):
        if url.startswith("http://127.0.0.1:8081"):
            raise llm.requests.ConnectionError("connection refused")
        return _FakeResp(
            200,
            {"candidates": [{"content": {"parts": [{"text": '{"answer": "cloud-fallback"}'}]}}]},
        )

    monkeypatch.setattr(llm.requests, "post", failing_local_post)
    tok_games = llm.set_active_llm_app("games")
    try:
        assert llm.call_gemini_json("real-gemini-key", "hello") == {"answer": "cloud-fallback"}
    finally:
        llm.reset_active_llm_app(tok_games)

    tok_chef = llm.set_active_llm_app("chef")
    try:
        with pytest.raises(ValueError, match="Local LLM error"):
            llm.call_gemini_json("real-gemini-key", "hello")
    finally:
        llm.reset_active_llm_app(tok_chef)

    # 5. Tool-calling translation (Gemini functionDeclarations <-> OpenAI tools/tool_calls)
    tool_payloads = []

    def fake_tool_post(url, headers=None, json=None, timeout=None):
        tool_payloads.append(json)
        if len(tool_payloads) == 1:
            return _FakeResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_abc",
                                        "type": "function",
                                        "function": {
                                            "name": "lookup_quote",
                                            "arguments": '{"ticker": "NVDA"}',
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )
        return _FakeResp(
            200,
            {"choices": [{"message": {"role": "assistant", "content": "NVDA is trading strongly."}}]},
        )

    monkeypatch.setattr(llm.requests, "post", fake_tool_post)
    tok_games = llm.set_active_llm_app("games")
    try:
        decls = [
            {
                "name": "lookup_quote",
                "description": "Fetch quote",
                "parameters": {
                    "type": "OBJECT",
                    "properties": {"ticker": {"type": "STRING"}},
                    "required": ["ticker"],
                },
            }
        ]
        contents = [{"role": "user", "parts": [{"text": "Check NVDA"}]}]
        turn1 = llm.call_gemini_tool_turn(llm.LOCAL_LLM_SENTINEL, contents, decls, system_instruction="Be concise")
        assert turn1["model"] == "local:Phi-4-mini"
        assert turn1["function_calls"] == [{"name": "lookup_quote", "args": {"ticker": "NVDA"}}]
        assert tool_payloads[0]["tools"][0]["function"]["parameters"]["type"] == "object"

        contents.append(turn1["content"])
        contents.append({"role": "user", "parts": [{"functionResponse": {"name": "lookup_quote", "response": {"price": 140}}}]})
        turn2 = llm.call_gemini_tool_turn(llm.LOCAL_LLM_SENTINEL, contents, decls, system_instruction="Be concise")
        assert turn2["text"] == "NVDA is trading strongly."
        assert any(m.get("role") == "tool" and m.get("tool_call_id") == "call_abc" for m in tool_payloads[1]["messages"])
    finally:
        llm.reset_active_llm_app(tok_games)


def test_call_local_loaded_json_avoids_vram_swap(system_client, monkeypatch):
    db_file, _ = system_client
    llm._LOCAL_MODELS_CACHE.clear()

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    conn = database.get_connection(db_file)
    try:
        database.save_core_settings(
            conn,
            {
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:8081",
                "local_llm_model": "unloaded-30b",
            },
        )
        # Case A: All router models are unloaded -> refuse rather than trigger VRAM swap
        monkeypatch.setattr(
            llm.requests,
            "get",
            lambda url, timeout=5: _FakeResp(
                200,
                {"data": [{"id": "unloaded-30b", "status": {"value": "unloaded"}}]},
            ),
        )
        with pytest.raises(ValueError, match="automatic VRAM swap"):
            llm.call_local_loaded_json(conn, "Ping")

        # Case B: Loaded model exists -> ignores unloaded configured model and uses loaded one
        posted_models = []

        def fake_post(url, json=None, timeout=None):
            posted_models.append(json["model"])
            return _FakeResp(200, {"choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}]})

        monkeypatch.setattr(
            llm.requests,
            "get",
            lambda url, timeout=5: _FakeResp(
                200,
                {
                    "data": [
                        {"id": "unloaded-30b", "status": {"value": "unloaded"}},
                        {"id": "loaded-phi4", "status": {"value": "loaded"}},
                    ]
                },
            ),
        )
        monkeypatch.setattr(llm.requests, "post", fake_post)
        res, model_used = llm.call_local_loaded_json(conn, "Ping")
        assert res == {"ok": True}
        assert model_used == "local:loaded-phi4"
        assert posted_models == ["loaded-phi4"]
    finally:
        conn.close()


def test_call_local_loaded_json_skips_embedding_models(system_client, monkeypatch):
    db_file, _ = system_client
    llm._LOCAL_MODELS_CACHE.clear()

    assert llm._is_embedding_only_model({"id": "embeddinggemma-biomed:latest", "capabilities": []}) is True
    assert llm._is_embedding_only_model({"id": "nomic-embed-text:latest", "capabilities": []}) is True
    assert llm._is_embedding_only_model({"id": "bge-m3:latest", "capabilities": []}) is True
    assert llm._is_embedding_only_model({"id": "custom-model:latest", "capabilities": ["embedding"]}) is True
    assert llm._is_embedding_only_model({"id": "gemma4:e4b", "capabilities": ["completion", "vision"]}) is False
    assert llm._is_embedding_only_model({"id": "qwen3:14b", "capabilities": ["completion", "tools"]}) is False
    assert llm._is_embedding_only_model({"id": "llama3.3:70b", "capabilities": []}) is False

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload
            self.text = json.dumps(payload)

        def json(self):
            return self._payload

    conn = database.get_connection(db_file)
    try:
        database.save_core_settings(
            conn,
            {
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:11434",
                "local_llm_model": "",
            },
        )
        # Case A: Both embedding model (listed first) and chat model are loaded -> pick chat model
        posted_models = []

        def fake_post(url, json=None, timeout=60):
            posted_models.append(json["model"])
            return _FakeResp(200, {"choices": [{"message": {"role": "assistant", "content": '{"ok": true}'}}]})

        monkeypatch.setattr(llm.requests, "post", fake_post)
        monkeypatch.setattr(
            llm,
            "fetch_local_llm_models",
            lambda url, force_refresh=True, timeout=5: [
                {"id": "embeddinggemma-biomed:latest", "status": "loaded", "modalities": ["text"], "capabilities": ["embedding"]},
                {"id": "gemma4:e4b", "status": "loaded", "modalities": ["text", "vision"], "capabilities": ["completion", "vision"]},
            ],
        )
        res, model_used = llm.call_local_loaded_json(conn, "Ping")
        assert res == {"ok": True}
        assert model_used == "local:gemma4:e4b"
        assert posted_models == ["gemma4:e4b"]

        # Case B: Only embedding model is loaded (chat model unloaded) -> refuse without hitting HTTP 400
        monkeypatch.setattr(
            llm,
            "fetch_local_llm_models",
            lambda url, force_refresh=True, timeout=5: [
                {"id": "embeddinggemma-biomed:latest", "status": "loaded", "modalities": ["text"], "capabilities": ["embedding"]},
                {"id": "gemma4:e4b", "status": "available", "modalities": ["text", "vision"], "capabilities": ["completion", "vision"]},
            ],
        )
        with pytest.raises(ValueError, match="automatic VRAM swap"):
            llm.call_local_loaded_json(conn, "Ping")
    finally:
        conn.close()


def test_system_desk_weather_endpoint_mocked(system_client, monkeypatch):
    from app.core import system_router

    _, client = system_client
    system_router._WEATHER_CACHE.clear()

    r_home = client.put("/api/system/settings", json={"home_city": "Austin, TX"})
    assert r_home.status_code == 200

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    calls = []

    def fake_get(url, params=None, headers=None, timeout=6):
        calls.append((url, dict(params or {})))
        if "geocoding-api.open-meteo.com" in url:
            q = (params or {}).get("name", "")
            if q == "Austin, TX":
                return _FakeResp(200, {"results": []})
            if q == "Austin":
                return _FakeResp(
                    200,
                    {
                        "results": [
                            {
                                "name": "Austin",
                                "admin1": "Texas",
                                "country_code": "US",
                                "latitude": 30.2672,
                                "longitude": -97.7431,
                            }
                        ]
                    },
                )
            return _FakeResp(
                200,
                {
                    "results": [
                        {
                            "name": "Chicago",
                            "admin1": "Illinois",
                            "country_code": "US",
                            "latitude": 41.8781,
                            "longitude": -87.6298,
                        }
                    ]
                },
            )

        assert "api.open-meteo.com" in url
        return _FakeResp(
            200,
            {
                "timezone": "America/Chicago",
                "current": {
                    "time": "2026-12-09T13:00",
                    "temperature_2m": 72.4,
                    "apparent_temperature": 71.0,
                    "relative_humidity_2m": 48,
                    "dew_point_2m": 51.5,
                    "precipitation": 0.0,
                    "weather_code": 1,
                    "cloud_cover": 22,
                    "pressure_msl": 1015.0,
                    "wind_speed_10m": 8.5,
                    "wind_direction_10m": 225,
                    "wind_gusts_10m": 15.2,
                    "is_day": 1,
                },
                "hourly": {
                    "time": [
                        "2026-12-09T12:00",
                        "2026-12-09T13:00",
                        "2026-12-09T14:00",
                        "2026-12-09T15:00",
                        "2026-12-09T16:00",
                        "2026-12-09T17:00",
                    ],
                    "temperature_2m": [70.0, 72.4, 74.0, 74.8, 73.5, 71.0],
                    "precipitation_probability": [5, 10, 15, 20, 10, 5],
                    "weather_code": [1, 1, 2, 2, 1, 0],
                    "uv_index": [3.2, 4.1, 3.8, 2.5, 1.2, 0.2],
                },
                "daily": {
                    "time": ["2026-12-09", "2026-12-10"],
                    "temperature_2m_max": [75.0, 77.2],
                    "temperature_2m_min": [52.1, 54.0],
                    "weather_code": [1, 2],
                    "precipitation_probability_max": [10, 20],
                    "sunrise": ["2026-12-09T07:12", "2026-12-10T07:13"],
                    "sunset": ["2026-12-09T17:32", "2026-12-10T17:32"],
                    "uv_index_max": [4.5, 4.2],
                    "wind_speed_10m_max": [14.0, 12.0],
                },
            },
        )

    monkeypatch.setattr(system_router.requests, "get", fake_get)

    r1 = client.get("/api/system/weather")
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["location_label"] == "Austin, TX"
    assert d1["temp_f"] == 72.4
    assert d1["condition"] == "Mainly Clear"
    assert d1["wind_dir"] == "SW"
    assert d1["dew_point_f"] == 51.5
    assert d1["pressure_inhg"] == 29.97
    assert d1["uv_index"] == 4.1
    assert d1["sunrise"] == "2026-12-09T07:12"
    assert len(d1["hourly"]) >= 2
    assert len(d1["daily"]) == 2
    assert len(calls) == 3  # Austin, TX empty -> Austin -> forecast

    # Second call within TTL hits cache without triggering new HTTP calls
    r2 = client.get("/api/system/weather")
    assert r2.status_code == 200
    assert r2.json()["location_label"] == "Austin, TX"
    assert len(calls) == 3

    # Explicit city + force bypasses cache
    r3 = client.get("/api/system/weather?city=Chicago&force=true")
    assert r3.status_code == 200
    assert r3.json()["location_label"] == "Chicago, IL"
    assert len(calls) == 5


def test_system_desk_weather_current_location_mocked(system_client, monkeypatch):
    from app.core import desk_weather, system_router

    _, client = system_client
    system_router._WEATHER_CACHE.clear()
    desk_weather.clear_ip_loc_cache()

    class _FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    calls = []

    def fake_get(url, params=None, headers=None, timeout=6):
        calls.append(url)
        if "bigdatacloud.net" in url:
            return _FakeResp(
                200,
                {"city": "Charlotte", "principalSubdivision": "North Carolina", "countryCode": "US"},
            )
        if "ip-api.com" in url:
            return _FakeResp(
                200,
                {
                    "status": "success",
                    "city": "Raleigh",
                    "region": "NC",
                    "countryCode": "US",
                    "lat": 35.7796,
                    "lon": -78.6382,
                },
            )
        assert "api.open-meteo.com" in url
        return _FakeResp(
            200,
            {
                "timezone": "America/New_York",
                "current": {
                    "temperature_2m": 64.2,
                    "apparent_temperature": 62.5,
                    "relative_humidity_2m": 55,
                    "weather_code": 2,
                    "wind_speed_10m": 7.4,
                    "is_day": 1,
                },
                "daily": {
                    "time": ["2026-12-09", "2026-12-10"],
                    "temperature_2m_max": [68.0, 70.0],
                    "temperature_2m_min": [45.0, 47.0],
                    "weather_code": [2, 0],
                    "precipitation_probability_max": [15, 5],
                },
            },
        )

    monkeypatch.setattr(system_router.requests, "get", fake_get)

    # 1. Explicit lat/lon (browser geolocation path)
    r_geo = client.get("/api/system/weather?lat=35.22&lon=-80.84")
    assert r_geo.status_code == 200, r_geo.text
    d_geo = r_geo.json()
    assert d_geo["location_label"] == "Charlotte, NC"
    assert d_geo["temp_f"] == 64.2
    assert d_geo["condition"] == "Partly Cloudy"

    # 2. Invalid coordinates return 400
    assert client.get("/api/system/weather?lat=120&lon=-80").status_code == 400

    # 3. auto_location=true falls back to IP location when browser coordinates unavailable
    r_ip = client.get("/api/system/weather?auto_location=true")
    assert r_ip.status_code == 200, r_ip.text
    assert r_ip.json()["location_label"] == "Raleigh, NC"
    assert any("ip-api.com" in u for u in calls)


def test_system_desk_window_dock_endpoint_and_monitor_selection(system_client, monkeypatch):
    from app.core import system_router

    _, client = system_client

    # Unit-test monitor sorting and Monitor 2 ultrawide selection
    monitors = [
        {"left": 2480, "top": 2160, "width": 2560, "height": 720, "primary": False},
        {"left": 0, "top": 0, "width": 7680, "height": 2160, "primary": True},
    ]
    idx, target = system_router._select_target_monitor(monitors, 2)
    assert idx == 2
    assert target["width"] == 2560 and target["height"] == 720
    assert target["left"] == 2480 and target["top"] == 2160

    idx_primary, target_primary = system_router._select_target_monitor(monitors, 1)
    assert idx_primary == 1
    assert target_primary["primary"] is True

    # Single-monitor fallback stays valid
    single = [{"left": 0, "top": 0, "width": 1920, "height": 1080, "primary": True}]
    idx_single, mon_single = system_router._select_target_monitor(single, 2)
    assert idx_single == 1
    assert mon_single["width"] == 1920

    # Endpoint validation
    assert client.post("/api/system/desk-window/dock", json={"title_hint": "   "}).status_code == 400
    assert client.post("/api/system/desk-window/dock", json={"title_hint": "Desk", "monitor": 0}).status_code == 400

    # Mocked endpoint execution
    captured = {}

    def fake_dock(title_hint: str, monitor: int = 2, fullscreen=True):
        captured["args"] = (title_hint, monitor, fullscreen)
        return system_router.DeskWindowDockResponse(
            ok=True,
            message="Docked to Monitor 2 (2560x720) in borderless fullscreen.",
            monitor_count=2,
            monitor_index=2,
            bounds={"left": 2480, "top": 2160, "width": 2560, "height": 720},
            fullscreen=True,
        )

    monkeypatch.setattr(system_router, "_dock_desk_window_win32", fake_dock)
    resp = client.post(
        "/api/system/desk-window/dock",
        json={"title_hint": "Credenza Desk Companion", "monitor": 2, "fullscreen": True},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["monitor_index"] == 2
    assert body["bounds"]["width"] == 2560
    assert body["fullscreen"] is True
    assert captured["args"] == ("Credenza Desk Companion", 2, True)


def test_system_desk_live_streams_presets_and_resolver_mocked(system_client, monkeypatch):
    from app.core import system_router

    _, client = system_client
    system_router._DESK_STREAM_CACHE.clear()

    r_presets = client.get("/api/system/desk-streams/presets")
    assert r_presets.status_code == 200, r_presets.text
    presets = r_presets.json()
    preset_ids = {p["id"] for p in presets}
    assert {
        "bloomberg",
        "yahoo_finance",
        "cnbc",
        "schwab",
        "al_jazeera",
        "dw_news",
        "abc_news",
        "aquarium",
        "shibuya",
        "times_square",
        "jazz_cafe",
    }.issubset(preset_ids)

    class _FakeResp:
        def __init__(self, status_code, text):
            self.status_code = status_code
            self.text = text

    def fake_get(url, headers=None, timeout=10):
        if "/@earthcam/streams" in url:
            payload = {
                "contents": [
                    {
                        "videoRenderer": {
                            "videoId": "other123456",
                            "title": {"runs": [{"text": "Miami Beach Skyline Cam"}]},
                            "badges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_LIVE_NOW"}}],
                        }
                    },
                    {
                        "videoRenderer": {
                            "videoId": "tsqLive1234",
                            "title": {"runs": [{"text": "EarthCam Live: Times Square NYC 4K"}]},
                            "badges": [{"metadataBadgeRenderer": {"style": "BADGE_STYLE_TYPE_LIVE_NOW"}}],
                        }
                    },
                ]
            }
            html_doc = f'<html><script>var ytInitialData = {json.dumps(payload)};</script></html>'
            return _FakeResp(200, html_doc)
        if "/@YahooFinance/live" in url:
            html_doc = (
                '<html><head><link rel="canonical" href="https://www.youtube.com/watch?v=yfLive98765">'
                '<meta property="og:title" content="Yahoo Finance Live Coverage"></head>'
                '<script>{"externalId":"UC-iQfm48s_9f0-2jz_J5KeA"}</script></html>'
            )
            return _FakeResp(200, html_doc)
        return _FakeResp(404, "")

    monkeypatch.setattr(system_router.requests, "get", fake_get)

    r_tsq = client.post("/api/system/desk-streams/resolve", json={"preset_id": "times_square"})
    assert r_tsq.status_code == 200, r_tsq.text
    tsq = r_tsq.json()
    assert tsq["video_id"] == "tsqLive1234"
    assert "youtube.com/embed/tsqLive1234" in tsq["embed_url"]
    assert tsq["is_live"] is True

    r_yf = client.post("/api/system/desk-streams/resolve", json={"url": "https://www.youtube.com/@YahooFinance/live"})
    assert r_yf.status_code == 200, r_yf.text
    yf = r_yf.json()
    assert yf["video_id"] == "yfLive98765"
    assert yf["channel_id"] == "UC-iQfm48s_9f0-2jz_J5KeA"

    assert client.post("/api/system/desk-streams/resolve", json={"url": "https://evil.example.com/live"}).status_code == 400
    assert client.post("/api/system/desk-streams/resolve", json={}).status_code == 400


def test_work_hours_window_job_plans_and_dynamic_markets_ttl(system_client, monkeypatch):
    from datetime import datetime, timezone
    from app.apps.stocks import markets
    from app.core import scheduler
    from app.core.registry import get_registered_job

    db_file, client = system_client
    scheduler.reset_scheduler_state()

    default_sched = {
        "mode": "work_hours",
        "timezone": "America/New_York",
        "work_start_hour": 7,
        "work_end_hour": 18,
        "weekdays_only": True,
        "active_interval_sec": 60,
        "offhours_mode": "23x5_crypto",
        "offhours_interval_sec": 900,
        "offhours_full_refresh": "throttled",
        "desk_extended_tickers": True,
    }

    # Tuesday 10:00 AM EST (15:00 UTC in December) -> inside Mon-Fri 07:00-18:00 ET
    tue_10am_et = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    win_work = scheduler.evaluate_market_window(default_sched, now_utc=tue_10am_et)
    assert win_work["in_active_window"] is True
    assert win_work["recommended_ticker_poll_sec"] == 60

    # Tuesday 08:00 PM EST (01:00 UTC next day in December) -> outside 07:00-18:00 ET
    tue_8pm_et = datetime(2026, 12, 9, 1, 0, tzinfo=timezone.utc)
    win_off = scheduler.evaluate_market_window(default_sched, now_utc=tue_8pm_et)
    assert win_off["in_active_window"] is False
    assert win_off["recommended_ticker_poll_sec"] == 180

    # Saturday 10:00 AM EST -> weekend off-hours
    sat_10am_et = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)
    win_wknd = scheduler.evaluate_market_window(default_sched, now_utc=sat_10am_et)
    assert win_wknd["in_active_window"] is False

    # rth_only mode: Tuesday 08:00 AM EST (premarket) is outside RTH; 10:00 AM EST is inside
    tue_8am_et = datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc)
    rth_sched = {**default_sched, "mode": "rth_only", "active_interval_sec": 30}
    assert scheduler.evaluate_market_window(rth_sched, now_utc=tue_8am_et)["in_active_window"] is False
    assert scheduler.evaluate_market_window(rth_sched, now_utc=tue_10am_et)["in_active_window"] is True

    # always_fast mode stays active even on Saturday
    fast_sched = {**default_sched, "mode": "always_fast", "active_interval_sec": 30}
    win_always = scheduler.evaluate_market_window(fast_sched, now_utc=sat_10am_et)
    assert win_always["in_active_window"] is True
    assert win_always["recommended_ticker_poll_sec"] == 30

    # Dynamic markets.py cache TTL tracks active window
    assert client.put(
        "/api/system/settings",
        json={"market_refresh_schedule": {"mode": "always_fast", "active_interval_sec": 60}},
    ).status_code == 200
    assert markets.get_effective_markets_cache_ttl_sec() == 55

    # Job plans: active work-hours pulse vs off-hours 23x5_crypto vs paused local LLM
    conn = database.get_connection(db_file)
    try:
        cfg = database.get_core_settings(conn)
    finally:
        conn.close()

    pulse_def = get_registered_job("stocks_ticker_pulse")
    full_def = get_registered_job("stocks_watchlist_refresh")
    local_def = get_registered_job("stocks_local_digest")
    assert pulse_def and full_def and local_def

    plan_work = scheduler.compute_job_plan(pulse_def, {**cfg, "market_refresh_schedule": default_sched}, now_utc=tue_10am_et)
    assert plan_work["can_run"] is True
    assert plan_work["execution_mode"] == "full_prices"
    assert plan_work["effective_interval_sec"] == 60
    assert plan_work["effective_state"] == "active_fast"

    plan_off = scheduler.compute_job_plan(pulse_def, {**cfg, "market_refresh_schedule": default_sched}, now_utc=sat_10am_et)
    assert plan_off["can_run"] is True
    assert plan_off["execution_mode"] == "23x5_crypto"
    assert plan_off["effective_state"] == "off_hours"

    plan_paused = scheduler.compute_job_plan(
        pulse_def,
        {**cfg, "market_refresh_schedule": {**default_sched, "offhours_mode": "paused"}},
        now_utc=sat_10am_et,
    )
    assert plan_paused["can_run"] is False
    assert plan_paused["effective_state"] == "off_hours"

    plan_full_off = scheduler.compute_job_plan(full_def, {**cfg, "market_refresh_schedule": default_sched}, now_utc=sat_10am_et)
    assert plan_full_off["can_run"] is True
    assert plan_full_off["effective_interval_sec"] >= 3600

    plan_local = scheduler.compute_job_plan(local_def, {**cfg, "local_llm_enabled": False, "background_jobs": {**cfg["background_jobs"], "stocks_local_digest": True}})
    assert plan_local["can_run"] is False
    assert plan_local["effective_state"] == "paused_local_llm"
    assert "Local LLM disabled" in plan_local["state_label"]


def test_system_jobs_endpoints_telemetry_interval_sync_and_contention_guard(system_client, monkeypatch):
    from app.apps.stocks import markets
    from app.core import scheduler

    db_file, client = system_client
    scheduler.reset_scheduler_state()
    llm.reset_local_llm_contention_state()

    # 1. Bidirectional sync between System Settings job_intervals_sec and Alpha /api/settings
    r_sys = client.put(
        "/api/system/settings",
        json={
            "job_intervals_sec": {"stocks_watchlist_refresh": 600},
            "market_refresh_schedule": {"mode": "always_fast", "active_interval_sec": 30},
        },
    )
    assert r_sys.status_code == 200, r_sys.text
    sys_body = r_sys.json()
    assert sys_body["job_intervals_sec"]["stocks_ticker_pulse"] == 30
    assert sys_body["market_refresh_schedule"]["active_interval_sec"] == 30
    assert sys_body["job_intervals_sec"]["stocks_watchlist_refresh"] == 600
    assert client.get("/api/settings").json()["refresh_interval_minutes"] == 10

    r_alpha = client.put("/api/settings", json={"refresh_interval_minutes": 20})
    assert r_alpha.status_code == 200, r_alpha.text
    assert client.get("/api/system/settings").json()["job_intervals_sec"]["stocks_watchlist_refresh"] == 1200

    # 2. Manual job run updates telemetry & status snapshot
    called = []
    monkeypatch.setattr(
        "app.apps.stocks.market_data.refresh_watchlist_prices",
        lambda conn: called.append("prices") or {"refreshed": 12, "failed": 0, "symbols": [], "mode": "prices_only"},
    )
    monkeypatch.setattr(
        markets,
        "get_markets_overview",
        lambda force_refresh=False: called.append(f"overview:{force_refresh}") or {"updated_at": "now"},
    )

    r_run = client.post("/api/system/jobs/stocks_ticker_pulse/run")
    assert r_run.status_code == 200, r_run.text
    run_body = r_run.json()
    assert run_body["ok"] is True
    assert run_body["status"] == "ok"
    assert "12 tickers" in run_body["message"]
    assert run_body["job"]["last_status"] == "ok"
    assert run_body["job"]["run_count"] >= 1
    assert run_body["job"]["last_duration_ms"] is not None
    assert "prices" in called and "overview:True" in called

    r_jobs = client.get("/api/system/jobs")
    assert r_jobs.status_code == 200
    jobs_body = r_jobs.json()
    assert jobs_body["recommended_ticker_poll_sec"] == 30
    pulse_item = next(j for j in jobs_body["jobs"] if j["id"] == "stocks_ticker_pulse")
    assert pulse_item["last_status"] == "ok"
    assert pulse_item["run_count"] >= 1

    # Unknown job -> 404; local job when Local LLM disabled -> 400
    assert client.post("/api/system/jobs/does_not_exist/run").status_code == 404
    r_local_blocked = client.post("/api/system/jobs/stocks_local_digest/run")
    assert r_local_blocked.status_code == 400
    assert "Local LLM" in r_local_blocked.json()["detail"]

    # 3. Local LLM Contention Guard defers scheduled local jobs when interactive call is active
    assert client.put(
        "/api/system/settings",
        json={
            "local_llm_enabled": True,
            "background_jobs": {"stocks_local_digest": True},
        },
    ).status_code == 200

    digest_calls = []
    monkeypatch.setattr(
        "app.apps.stocks.ai.generate_local_watchlist_digest",
        lambda conn, force_refresh=True: digest_calls.append("ran"),
    )

    with llm._track_local_llm_call():
        assert llm.is_interactive_local_llm_busy() is True
        res_deferred = scheduler.execute_job_sync("stocks_local_digest", manual=False)
        assert res_deferred["status"] == "deferred"
        assert res_deferred["retry_in_sec"] == 30
        assert digest_calls == []

    snap_after = client.get("/api/system/jobs").json()
    digest_status = next(j for j in snap_after["jobs"] if j["id"] == "stocks_local_digest")
    assert digest_status["effective_state"] == "deferred"
    assert "Deferred" in digest_status["state_label"]

    llm.reset_local_llm_contention_state()
    res_ok = scheduler.execute_job_sync("stocks_local_digest", manual=False)
    assert res_ok["status"] == "ok"
    assert digest_calls == ["ran"]


def test_gemma4_thought_channels_context_budget_and_multimodal_helpers(system_client, monkeypatch):
    db_file, _ = system_client
    llm._LOCAL_MODELS_CACHE.clear()
    llm._LOCAL_PROPS_CTX_CACHE.clear()
    llm.reset_local_llm_contention_state()

    # 1. Thought tag stripping across <think>, <thought>, and <|thought|> + reasoning_content fallback
    assert llm._strip_think_tags("<|thought|>deliberating...<|thought|>{\"ok\": true}") == '{"ok": true}'
    assert llm._strip_think_tags("<thought>step 1</thought>\n{\"ok\": 1}") == '{"ok": 1}'
    assert llm._extract_local_message_text({"content": "<|thought|>thinking", "reasoning_content": '{"fallback": 2}'}) == '{"fallback": 2}'

    conn = database.get_connection(db_file)
    try:
        # Cloud route -> None n_ctx -> returns cloud_chars
        assert llm.get_local_llm_context_length(conn, "stocks") is None
        assert llm.get_effective_input_char_budget(conn, "stocks", cloud_chars=31000) == 31000

        # Local route with Gemma 4 E4B reporting image + audio + n_ctx via /props
        database.save_core_settings(
            conn,
            {
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:8081",
                "local_llm_model": "gemma-4-E4B-it-Q4_K_M.gguf",
                "local_llm_routing": "local_only",
            },
        )

        class _MockResp:
            def __init__(self, status_code: int, body: dict):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        props_ctx_val = {"default_generation_settings": {"n_ctx": 16384}}
        models_payload = {
            "data": [
                {
                    "id": "gemma-4-E4B-it-Q4_K_M.gguf",
                    "status": {"value": "loaded"},
                    "architecture": {"input_modalities": ["text", "image", "audio"]},
                }
            ]
        }

        def _fake_get(url: str, timeout=None):
            if url.endswith("/v1/models"):
                return _MockResp(200, models_payload)
            if url.endswith("/props"):
                return _MockResp(200, props_ctx_val)
            raise AssertionError(f"Unexpected GET {url}")

        posted_bodies = []

        def _fake_post(url: str, json=None, timeout=None):
            posted_bodies.append(json)
            assert llm.is_interactive_local_llm_busy() is True
            return _MockResp(
                200,
                {
                    "choices": [
                        {
                            "message": {
                                "content": '<|thought|>checking frames<|thought|>{"caption": "Mountain sunset", "transcript": "buy nvda"}'
                            }
                        }
                    ]
                },
            )

        monkeypatch.setattr(llm.requests, "get", _fake_get)
        monkeypatch.setattr(llm.requests, "post", _fake_post)

        # Verify -c 16384 budget (~36,075 chars) vs larger -c 65536 budget
        assert llm.get_local_llm_context_length(conn, "stocks") == 16384
        b_16k = llm.get_effective_input_char_budget(conn, "stocks", local_min_chars=12000, local_max_chars=120000)
        assert 34000 <= b_16k <= 38000

        llm._LOCAL_PROPS_CTX_CACHE.clear()
        props_ctx_val["default_generation_settings"]["n_ctx"] = 65536
        b_64k = llm.get_effective_input_char_budget(conn, "stocks", local_min_chars=12000, local_max_chars=120000)
        assert b_64k == 120000

        # Vision helper accepts "image" modality (not just "vision") and handles multi-frame labels
        vis_parsed, vis_model = llm.call_local_vision_json(
            conn,
            "Describe frames",
            [b"jpeg1", b"jpeg2"],
            image_labels=["Frame 1", "Frame 2"],
        )
        assert vis_parsed["caption"] == "Mountain sunset"
        assert vis_model == "local:gemma-4-E4B-it-Q4_K_M.gguf"
        vis_blocks = posted_bodies[-1]["messages"][0]["content"]
        assert sum(1 for b in vis_blocks if b.get("type") == "image_url") == 2

        # Audio helper sends input_audio WAV payload
        aud_parsed, aud_model = llm.call_local_audio_json(
            conn,
            "Transcribe clip",
            b"RIFF\x00\x00\x00\x00WAVEfmt ",
            audio_format="wav",
        )
        assert aud_parsed["transcript"] == "buy nvda"
        assert aud_model == "local:gemma-4-E4B-it-Q4_K_M.gguf"
        aud_blocks = posted_bodies[-1]["messages"][0]["content"]
        assert aud_blocks[1]["type"] == "input_audio"
        assert aud_blocks[1]["input_audio"]["format"] == "wav"

        # Clear error when model lacks audio modality (--mmproj missing)
        llm._LOCAL_MODELS_CACHE.clear()
        models_payload["data"][0]["architecture"]["input_modalities"] = ["text"]
        with pytest.raises(ValueError, match="mmproj"):
            llm.call_local_audio_json(conn, "Transcribe", b"RIFF1234WAVE")
    finally:
        llm.reset_local_llm_contention_state()
        conn.close()


def test_ollama_adapter_enriches_capabilities_ps_context_and_probe_tps(system_client, monkeypatch):
    db_file, _ = system_client
    llm._LOCAL_MODELS_CACHE.clear()
    llm._LOCAL_PROPS_CTX_CACHE.clear()
    llm._LOCAL_SERVER_KIND_CACHE.clear()
    llm.reset_local_llm_contention_state()

    class _MockResp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body
            self.text = json.dumps(body)

        def json(self):
            return self._body

    def _fake_get(url: str, timeout=None):
        if url == "http://127.0.0.1:11434/v1/models":
            return _MockResp(
                200,
                {
                    "object": "list",
                    "data": [{"id": "gemma4:e4b", "object": "model", "owned_by": "library"}],
                },
            )
        if url == "http://127.0.0.1:11434/api/tags":
            return _MockResp(
                200,
                {
                    "models": [
                        {
                            "name": "gemma4:e4b",
                            "model": "gemma4:e4b",
                            "details": {"context_length": 131072, "quantization_level": "Q4_K_M"},
                            "capabilities": ["completion", "vision", "audio", "tools", "thinking"],
                        }
                    ]
                },
            )
        if url == "http://127.0.0.1:11434/api/ps":
            return _MockResp(
                200,
                {
                    "models": [
                        {
                            "name": "gemma4:e4b",
                            "model": "gemma4:e4b",
                            "size_vram": 593504500,
                            "context_length": 32768,
                        }
                    ]
                },
            )
        raise AssertionError(f"Unexpected GET {url}")

    posted_payloads = []

    def _fake_post(url: str, json=None, timeout=None):
        posted_payloads.append(json)
        return _MockResp(
            200,
            {
                "choices": [{"message": {"role": "assistant", "content": '{"status": "ok", "caption": "Harbor", "transcript": "test note"}'}}],
                "usage": {"completion_tokens": 20},
            },
        )

    monkeypatch.setattr(llm.requests, "get", _fake_get)
    monkeypatch.setattr(llm.requests, "post", _fake_post)

    conn = database.get_connection(db_file)
    try:
        database.save_core_settings(
            conn,
            {
                "local_llm_enabled": True,
                "local_llm_url": "http://127.0.0.1:11434",
                "local_llm_model": "gemma4:e4b",
                "local_llm_routing": "local_only",
            },
        )

        models = llm.fetch_local_llm_models("http://127.0.0.1:11434", force_refresh=True)
        assert len(models) == 1
        assert models[0]["id"] == "gemma4:e4b"
        assert models[0]["status"] == "loaded"
        assert models[0]["modalities"] == ["text", "vision", "audio"]
        assert models[0]["context_length"] == 32768
        assert models[0]["vram_gb"] == 0.59

        # Context scaling picks up 32,768 active Ollama context
        assert llm.get_local_llm_context_length(conn, "stocks") == 32768
        budget = llm.get_effective_input_char_budget(conn, "stocks", local_min_chars=12000, local_max_chars=120000)
        assert 80000 <= budget <= 84000

        # Vision + Audio helpers succeed against Ollama metadata
        vis_res, _ = llm.call_local_vision_json(conn, "Describe", [b"jpegbytes"])
        assert vis_res["caption"] == "Harbor"
        aud_res, _ = llm.call_local_audio_json(conn, "Transcribe", b"RIFF1234WAVE")
        assert aud_res["transcript"] == "test note"

        # Probe passes think=False and derives tokens_per_sec from usage.completion_tokens
        probe = llm.probe_local_llm("http://127.0.0.1:11434", "gemma4:e4b", run_test=True)
        assert probe["reachable"] is True
        assert probe["test_ok"] is True
        assert probe["tokens_per_sec"] is not None and probe["tokens_per_sec"] > 0
        assert posted_payloads[-1].get("think") is False
        assert posted_payloads[-1].get("max_tokens") == 256
    finally:
        llm.reset_local_llm_contention_state()
        conn.close()


def test_scheduler_persists_last_run_across_restart_and_respects_remaining_interval(system_client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.apps.stocks import markets
    from app.core import scheduler

    db_file, client = system_client
    scheduler.reset_scheduler_state()

    monkeypatch.setattr(
        "app.apps.stocks.market_data.refresh_watchlist_prices",
        lambda conn: {"refreshed": 9, "failed": 0, "symbols": [], "mode": "prices_only"},
    )
    monkeypatch.setattr(
        markets,
        "get_markets_overview",
        lambda force_refresh=False: {"updated_at": "now"},
    )

    r_run = client.post("/api/system/jobs/stocks_ticker_pulse/run")
    assert r_run.status_code == 200, r_run.text
    run_job = r_run.json()["job"]
    assert run_job["last_status"] == "ok"
    assert run_job["run_count"] == 1
    persisted_ts = run_job["last_run_at"]
    persisted_summary = run_job["last_summary"]
    assert persisted_ts

    # Verify DB row directly
    conn = sqlite3.connect(str(db_file))
    try:
        row = conn.execute(
            "SELECT last_status, run_count, last_run_at, last_summary FROM core_job_telemetry WHERE job_id = 'stocks_ticker_pulse'"
        ).fetchone()
        assert row is not None
        assert row[0] == "ok"
        assert row[1] == 1
        assert row[2] == persisted_ts
        assert row[3] == persisted_summary
    finally:
        conn.close()

    # Simulate a server restart by clearing in-memory scheduler caches
    scheduler.reset_scheduler_state()
    after_restart = client.get("/api/system/jobs").json()
    pulse = next(j for j in after_restart["jobs"] if j["id"] == "stocks_ticker_pulse")
    assert pulse["last_status"] == "ok"
    assert pulse["run_count"] == 1
    assert pulse["running"] is False
    assert pulse["last_run_at"] == persisted_ts
    assert pulse["last_summary"] == persisted_summary

    # Startup countdown respects remaining interval instead of firing immediately after restart
    now_ref = datetime(2026, 12, 11, 6, 30, tzinfo=timezone.utc)
    ran_5m_ago = (now_ref - timedelta(minutes=5)).isoformat()
    delay_5m = scheduler.compute_remaining_delay_sec(
        "chef_local_photo_painter", 1800, ran_5m_ago, now_utc=now_ref, is_startup=True
    )
    assert delay_5m == pytest.approx(1500.0, abs=1.0)

    ran_2h_ago = (now_ref - timedelta(hours=2)).isoformat()
    delay_2h = scheduler.compute_remaining_delay_sec(
        "chef_local_photo_painter", 1800, ran_2h_ago, now_utc=now_ref, is_startup=True
    )
    assert delay_2h == pytest.approx(120.0)

    delay_never = scheduler.compute_remaining_delay_sec(
        "chef_local_photo_painter", 1800, None, now_utc=now_ref, is_startup=True
    )
    assert delay_never == pytest.approx(120.0)


def test_server_control_status_logs_scheduler_and_actions(system_client, tmp_path, monkeypatch):
    from app.core import server_control

    _, client = system_client

    # 1. /api/health returns boot_id, pid, started_at, uptime_sec
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["status"] == "ok"
    assert h["boot_id"] == server_control.BOOT_ID
    assert h["pid"] > 0
    assert h["uptime_sec"] >= 0.0

    # 2. Server status & log reader over a temporary .run folder
    run_dir = tmp_path / ".run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "server.log").write_text("line1\nline2\nline3\n", encoding="utf-8")
    (run_dir / "server.err.log").write_text("errA\nerrB\n", encoding="utf-8")
    manage_stub = tmp_path / "manage.ps1"
    manage_stub.write_text("# stub", encoding="utf-8")

    monkeypatch.setattr(server_control, "RUN_DIR", run_dir)
    monkeypatch.setattr(server_control, "MANAGE_PS1", manage_stub)

    r_status = client.get("/api/system/server/status")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["boot_id"] == server_control.BOOT_ID
    assert st["manage_script_available"] is True

    r_logs = client.get("/api/system/server/logs?lines=10")
    assert r_logs.status_code == 200
    lg = r_logs.json()
    assert lg["stdout"] == ["line1", "line2", "line3"]
    assert lg["stderr"] == ["errA", "errB"]

    # 3. Invalid server action returns 400; valid actions delegate to _spawn_manage_action
    assert client.post("/api/system/server/action", json={"action": "rm_rf"}).status_code == 400

    spawned: list[tuple[str, int, bool]] = []
    monkeypatch.setattr(
        server_control,
        "_spawn_manage_action",
        lambda action, port, force=False: spawned.append((action, port, force)),
    )

    for act, force_flag in (("restart", False), ("rebuild", True), ("stop", False)):
        r_act = client.post(
            "/api/system/server/action",
            json={"action": act, "force": force_flag},
        )
        assert r_act.status_code == 200, r_act.text
        body = r_act.json()
        assert body["ok"] is True
        assert body["action"] == act
        assert body["previous_boot_id"] == server_control.BOOT_ID

    assert [s[0] for s in spawned] == ["restart", "rebuild", "stop"]
    assert spawned[1][2] is True
    assert (run_dir / "last_control_action.json").exists()

    # 4. In-process background engine start/stop toggles cleanly (mocked poller/scheduler)
    stopped_called = []
    started_called = []

    async def _fake_stop_tg(_t):
        stopped_called.append("tg")

    async def _fake_stop_sched(_ts):
        stopped_called.append("sched")

    monkeypatch.setattr(server_control, "stop_telegram_poller", _fake_stop_tg)
    monkeypatch.setattr(server_control, "stop_background_scheduler", _fake_stop_sched)
    monkeypatch.setattr(server_control, "start_background_scheduler", lambda: started_called.append("sched") or ["dummy-task"])
    monkeypatch.setattr(server_control, "start_telegram_poller", lambda: started_called.append("tg") or "dummy-tg")

    server_control.register_runtime_handles(["t1"], "tg1", running=True)
    assert client.post("/api/system/server/scheduler", json={"action": "bad"}).status_code == 400

    r_pause = client.post("/api/system/server/scheduler", json={"action": "stop"})
    assert r_pause.status_code == 200
    assert r_pause.json()["scheduler_running"] is False
    assert set(stopped_called) == {"tg", "sched"}

    r_resume = client.post("/api/system/server/scheduler", json={"action": "start"})
    assert r_resume.status_code == 200
    assert r_resume.json()["scheduler_running"] is True
    assert set(started_called) == {"sched", "tg"}
    server_control.clear_runtime_handles()


def test_spawn_manage_action_logs_and_manage_ps1_only_protects_self_tree(tmp_path, monkeypatch):
    import os
    import subprocess
    from app.core import server_control

    run_dir = tmp_path / ".run"
    manage_stub = tmp_path / "manage.ps1"
    manage_stub.write_text("# stub", encoding="utf-8")

    monkeypatch.setattr(server_control, "RUN_DIR", run_dir)
    monkeypatch.setattr(server_control, "MANAGE_PS1", manage_stub)
    real_manage = Path(__file__).resolve().parents[2] / "manage.ps1"

    with monkeypatch.context() as mp:
        mp.setattr(server_control.os, "name", "nt")
        mp.setattr(server_control.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
        mp.setattr(server_control.subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200, raising=False)
        mp.setattr(server_control.subprocess, "DETACHED_PROCESS", 0x00000008, raising=False)

        popen_calls = []

        def _fake_popen(cmd, **kwargs):
            popen_calls.append((cmd, kwargs))
            return None

        mp.setattr(server_control.subprocess, "Popen", _fake_popen)
        server_control._spawn_manage_action("restart", 8080, force=True)

        assert len(popen_calls) == 1
        cmd, kwargs = popen_calls[0]
        ps_cmd = cmd[-1]
        assert "-NonInteractive" in cmd
        assert "-InputFormat" in cmd
        assert "None" in cmd
        assert "control_action.log" in ps_cmd
        assert f"-Action restart -Port 8080 -CallerPid {os.getpid()} -Force" in ps_cmd
        assert kwargs["close_fds"] is True
        flags = kwargs["creationflags"]
        assert flags & server_control.subprocess.CREATE_NO_WINDOW
        assert flags & server_control.subprocess.CREATE_NEW_PROCESS_GROUP
        assert not (flags & getattr(server_control.subprocess, "DETACHED_PROCESS", 0))
        assert (run_dir / "control_action.log").exists()

    logs = server_control.read_server_logs(20)
    assert len(logs["control"]) >= 1
    assert "Launching manage.ps1" in logs["control"][0]

    manage_text = real_manage.read_text(encoding="utf-8")
    assert "[int]$CallerPid = 0" in manage_text
    assert "Get-ProtectedSelfTreePids" in manage_text
    assert "Get-ProtectedAncestorPids" not in manage_text
    assert "return ,$protected" in manage_text
    assert "return $pids.ToArray()" in manage_text
    assert "@(Get-PortListeners -TargetPort $TargetPort)" in manage_text
    assert "return ,$pids.ToArray()" not in manage_text


def test_app_categories_and_scheduler_lane_isolation_serialization(system_client, monkeypatch):
    from app.core import scheduler

    _, client = system_client
    scheduler.reset_scheduler_state()

    # 1. Settings exposes category on all registered apps and lane on all jobs
    s_resp = client.get("/api/system/settings")
    assert s_resp.status_code == 200, s_resp.text
    s_data = s_resp.json()
    plugins = discover_app_plugins()
    assert len(s_data["registered_apps"]) == 10 + len(plugins)
    for app_meta in s_data["registered_apps"]:
        assert app_meta["category"] in ("command", "home", "play")
    app_cats = {a["id"]: a["category"] for a in s_data["registered_apps"]}
    assert app_cats["stocks"] == "command"
    assert app_cats["sitroom"] == "command"
    assert app_cats["baseball"] == "command"
    assert app_cats["chef"] == "home"
    assert app_cats["photos"] == "home"
    for plugin in plugins:
        if plugin.app_definition is not None:
            assert app_cats[plugin.app_id] == plugin.app_definition.category
    assert app_cats["watchroom"] == "home"
    assert app_cats["reel"] == "home"
    assert app_cats["games"] == "play"
    assert app_cats["sidequest"] == "play"
    assert app_cats["trips"] == "play"

    job_lanes = {j["id"]: j["lane"] for j in s_data["registered_jobs"]}
    assert job_lanes["stocks_ticker_pulse"] == "fast"
    assert job_lanes["stocks_watchlist_refresh"] == "fast"
    assert job_lanes["sitroom_intel_refresh"] == "fast"
    assert job_lanes["metis_proactive_pulse"] == "fast"
    for batch_id in (
        "stocks_local_digest",
        "stocks_local_filings",
        "sitroom_local_triage",
        "sitroom_wire_synthesis",
        "baseball_local_scout",
        "chef_local_photo_painter",
        "photos_library_scan",
        "photos_local_vision",
        "photos_local_faces",
    ):
        assert job_lanes[batch_id] == "batch_gpu"

    # 2. Pausing batch_gpu_lane_paused pauses enabled batch_gpu jobs while keeping fast-lane jobs active
    put_pause = client.put(
        "/api/system/settings",
        json={
            "local_llm_enabled": True,
            "background_jobs": {"chef_local_photo_painter": True},
            "batch_gpu_lane_paused": True,
        },
    )
    assert put_pause.status_code == 200, put_pause.text
    assert put_pause.json()["batch_gpu_lane_paused"] is True

    j_resp = client.get("/api/system/jobs")
    assert j_resp.status_code == 200, j_resp.text
    j_data = j_resp.json()
    assert j_data["batch_gpu_lane_paused"] is True
    by_id = {j["id"]: j for j in j_data["jobs"]}
    assert by_id["photos_library_scan"]["can_run"] is False
    assert by_id["photos_library_scan"]["effective_state"] == "paused_lane"
    assert by_id["chef_local_photo_painter"]["can_run"] is False
    assert by_id["chef_local_photo_painter"]["effective_state"] == "paused_lane"
    for fast_id in (
        "stocks_ticker_pulse",
        "stocks_watchlist_refresh",
        "sitroom_intel_refresh",
        "metis_proactive_pulse",
    ):
        assert by_id[fast_id]["can_run"] is True

    # Resume Batch/GPU lane before testing serialization lock
    assert client.put("/api/system/settings", json={"batch_gpu_lane_paused": False}).status_code == 200

    # 3. Simulated active Batch/GPU lock defers another scheduled batch_gpu job without blocking fast-lane jobs
    monkeypatch.setattr(
        scheduler,
        "_execute_job_handler",
        lambda job_id, conn, plan, manual=False: f"ok:{job_id}",
    )

    assert scheduler._BATCH_GPU_SERIAL_LOCK.acquire(blocking=False) is True
    scheduler._ACTIVE_BATCH_GPU_JOB = "Chef Local FLUX Dish Photo Painter"
    try:
        batch_res = scheduler.execute_job_sync("photos_library_scan", manual=False)
        assert batch_res["status"] == "deferred"
        assert batch_res["retry_in_sec"] == 30
        assert "Batch/GPU lane busy" in batch_res["telemetry"]["last_summary"]

        fast_res = scheduler.execute_job_sync("sitroom_intel_refresh", manual=False)
        assert fast_res["status"] == "ok"
        assert fast_res["telemetry"]["last_summary"] == "ok:sitroom_intel_refresh"
    finally:
        scheduler._ACTIVE_BATCH_GPU_JOB = None
        scheduler._BATCH_GPU_SERIAL_LOCK.release()


def test_system_vitals_endpoint_with_gpu_and_ollama(system_client, monkeypatch):
    import shutil
    import subprocess
    from app.core import system_vitals

    _, client = system_client
    system_vitals.reset_system_vitals_state()

    put_resp = client.put(
        "/api/system/settings",
        json={
            "local_llm_enabled": True,
            "local_llm_url": "http://192.168.50.55:11434",
            "local_llm_model": "gemma4:26b",
        },
    )
    assert put_resp.status_code == 200

    class _FakeCompleted:
        returncode = 0
        stdout = "NVIDIA GeForce RTX 5090, 9, 30.59, 10571, 32607, 59.29, 575.00\n"
        stderr = ""

    class _FakeResponse:
        status_code = 200

        def json(self):
            return {
                "models": [
                    {
                        "name": "gemma4:26b",
                        "size": 18730000000,
                        "size_vram": 18730000000,
                        "context_length": 32768,
                        "expires_at": "2026-12-23T12:00:00Z",
                    }
                ]
            }

    monkeypatch.setattr(shutil, "which", lambda name: "nvidia-smi" if name == "nvidia-smi" else None)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: _FakeCompleted())
    monkeypatch.setattr(system_vitals.requests, "get", lambda *args, **kwargs: _FakeResponse())

    resp = client.get("/api/system/vitals?include_ollama=true")
    assert resp.status_code == 200
    data = resp.json()
    assert data["cpu"]["percent"] >= 0
    assert data["memory"]["total_gb"] > 0
    assert data["gpu"] is not None
    assert data["gpu"]["short_name"] == "RTX 5090"
    assert data["gpu"]["temp_c"] == pytest.approx(30.6, abs=0.1)
    assert data["gpu"]["vram_used_gb"] == pytest.approx(10.3, abs=0.1)
    assert data["gpu"]["vram_total_gb"] == pytest.approx(31.8, abs=0.2)
    assert data["gpu"]["power_w"] == pytest.approx(59.3, abs=0.1)
    assert data["ollama"] is not None
    assert data["ollama"]["enabled"] is True
    assert data["ollama"]["host_label"] == "192.168.50.55"
    assert data["ollama"]["reachable"] is True
    assert data["ollama"]["loaded_models"][0]["name"] == "gemma4:26b"
    assert data["ollama"]["loaded_models"][0]["gpu_pct"] == pytest.approx(100.0, abs=0.1)
    assert data["ollama"]["loaded_models"][0]["context_length"] == 32768


def test_system_vitals_handles_missing_nvidia_smi(system_client, monkeypatch):
    import shutil
    from app.core import system_vitals

    _, client = system_client
    system_vitals.reset_system_vitals_state()
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    resp = client.get("/api/system/vitals?include_ollama=false")
    assert resp.status_code == 200
    data = resp.json()
    assert data["gpu"] is None
    assert data["cpu"]["percent"] >= 0
    assert data["memory"]["total_gb"] > 0
    assert isinstance(data["disks"], list)
    assert data["ollama"] is None








