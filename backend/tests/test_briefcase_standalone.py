"""Tests for Standalone Briefcase runtime scope isolation."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from app.core import runtime_scope
from app.core.registry import list_active_app_definitions, list_registered_jobs


def test_runtime_scope_helpers_for_briefcase(monkeypatch):
    monkeypatch.delenv("ALPHA_STANDALONE", raising=False)
    monkeypatch.delenv("BRIEFCASE_STANDALONE", raising=False)
    monkeypatch.delenv("CREDENZA_APP_SCOPE", raising=False)
    runtime_scope.set_app_scope_override(None)

    try:
        assert not runtime_scope.is_briefcase_standalone()
        assert runtime_scope.get_suite_display_name() == "Credenza"

        # CREDENZA_APP_SCOPE=briefcase
        monkeypatch.setenv("CREDENZA_APP_SCOPE", "briefcase")
        assert runtime_scope.get_active_app_scope() == "sitroom"
        assert runtime_scope.is_briefcase_standalone() is True
        assert runtime_scope.is_alpha_standalone() is False
        assert runtime_scope.get_suite_display_name() == "Briefcase"

        # Registry & jobs strictly scoped to Briefcase / Sitroom
        active_ids = [a.id for a in list_active_app_definitions()]
        assert active_ids == ["sitroom"]
        job_ids = {j.id for j in list_registered_jobs()}
        assert job_ids == set(runtime_scope.BRIEFCASE_ALLOWED_JOB_IDS)

        # Tool scoping allows OSINT/Whisper and blocks Alpha/Chef/Parlor/Sidequest
        assert runtime_scope.is_metis_tool_allowed_in_scope("get_osint_wire") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("get_active_theaters_and_flashpoints") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("remember_mentor_fact") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("query_alpha_and_endgame") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("manage_chef_kitchen") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("sidequest_gaming_copilot") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("play_interactive_game") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("query_suite_app") is False

        # BRIEFCASE_STANDALONE=1 alias
        monkeypatch.delenv("CREDENZA_APP_SCOPE", raising=False)
        monkeypatch.setenv("BRIEFCASE_STANDALONE", "1")
        assert runtime_scope.is_briefcase_standalone() is True
        assert runtime_scope.get_active_app_scope() == "sitroom"
    finally:
        runtime_scope.set_app_scope_override(None)


def test_briefcase_main_app_isolated_in_subprocess(tmp_path: Path):
    """Import app.briefcase_main in a clean subprocess so suite scope isn't polluted."""
    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "briefcase_test.db"
    env = dict(os.environ)
    env.pop("ALPHA_STANDALONE", None)
    env["BRIEFCASE_STANDALONE"] = "1"
    env["CREDENZA_APP_SCOPE"] = "briefcase"
    env["CREDENZA_TESTING"] = "1"
    env["BRIEFCASE_DB_PATH"] = str(db_file)

    script = """
from fastapi.testclient import TestClient
from app.briefcase_main import app
from app.core.agent_runtime import list_registered_agents

client = TestClient(app)

h = client.get("/api/health")
assert h.status_code == 200, h.text
data = h.json()
assert data.get("standalone_app") == "sitroom", data

# Briefcase routes are mounted (use OpenAPI paths to handle FastAPI _IncludedRouter wrappers)
paths = set(app.openapi().get("paths", {}).keys())
assert any(p.startswith("/api/sitroom/") for p in paths), "sitroom routes missing"
assert not any(p.startswith("/api/stocks/") for p in paths), "stocks routes leaked"
assert not any(p.startswith("/api/chef/") for p in paths), "chef routes leaked"
assert not any(p.startswith("/api/photos/") for p in paths), "photos routes leaked"

# Non-Briefcase API paths return 404
for path in ("/api/stocks/watchlist", "/api/chef/recipes", "/api/photos/timeline"):
    resp = client.get(path)
    assert resp.status_code == 404, f"{path} returned {resp.status_code}"

# Registered agents strictly limited to sitroom + metis
agent_ids = {a.app_id for a in list_registered_agents()}
assert "sitroom" in agent_ids, agent_ids
assert "metis" in agent_ids, agent_ids
assert "stocks" not in agent_ids, agent_ids
assert "chef" not in agent_ids, agent_ids
print("OK")
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "OK" in proc.stdout
