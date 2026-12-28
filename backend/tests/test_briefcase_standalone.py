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

        # Tool scoping allows OSINT/Whisper and blocks Alpha/Chef/Parlor/Sidequest/Timer/Pad
        assert runtime_scope.is_metis_tool_allowed_in_scope("get_osint_wire") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("get_active_theaters_and_flashpoints") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("remember_mentor_fact") is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("query_alpha_and_endgame") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("manage_chef_kitchen") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("sidequest_gaming_copilot") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("play_interactive_game") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("query_suite_app") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("control_desk_timer") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("manage_desk_pad") is False

        # Alpha standalone also blocks desk timer & desk pad
        monkeypatch.setenv("CREDENZA_APP_SCOPE", "alpha")
        assert runtime_scope.is_alpha_standalone() is True
        assert runtime_scope.is_metis_tool_allowed_in_scope("control_desk_timer") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("manage_desk_pad") is False
        assert runtime_scope.is_metis_tool_allowed_in_scope("query_alpha_and_endgame") is True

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

# Metis tool scoping & navigate_credenza_ui guard in Briefcase standalone
from app.core import metis_agent, database
database.init_db()
tool_names = {t.get("name") for t in metis_agent.select_metis_tools("", speed_mode="deep")}
assert "query_alpha_and_endgame" not in tool_names, tool_names
assert "control_desk_timer" not in tool_names, tool_names
assert "manage_desk_pad" not in tool_names, tool_names
assert "remember_mentor_fact" in tool_names, tool_names

conn = database.get_connection()
try:
    nav_out, _ = metis_agent.execute_metis_tool(
        conn, "navigate_credenza_ui", {"target_screen": "portfolio"}, {}
    )
    assert nav_out.get("ok") is False, nav_out
finally:
    conn.close()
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


def test_sync_briefcase_public_export_passes_hygiene_and_compiles(tmp_path: Path):
    """Ensure the standalone Briefcase exporter passes zero-trace audit and syntax checks."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    out_dir = tmp_path / "briefcase_export"
    script = repo_root / "tools" / "sync_briefcase_public.py"
    if not script.exists():
        # Inside an already-exported standalone repo, tools/ is omitted.
        return
    proc = subprocess.run(
        [sys.executable, str(script), "--out", str(out_dir), "--clean"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    assert "0 audit errors" in proc.stdout
    assert (out_dir / "backend" / "app" / "briefcase_main.py").is_file()
    assert (out_dir / "frontend" / "src" / "BriefcaseStandaloneApp.tsx").is_file()
    assert not (out_dir / "backend" / "app" / "apps" / "stocks").exists()
    assert not (out_dir / "backend" / "app" / "apps" / "chef").exists()


def test_briefcase_access_token_gate_in_subprocess(tmp_path: Path):
    """Verify optional BRIEFCASE_ACCESS_TOKEN protects /api/* via Bearer or cookie."""
    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "briefcase_auth_test.db"
    env = dict(os.environ)
    env.pop("ALPHA_STANDALONE", None)
    env["BRIEFCASE_STANDALONE"] = "1"
    env["CREDENZA_APP_SCOPE"] = "briefcase"
    env["CREDENZA_TESTING"] = "1"
    env["BRIEFCASE_DB_PATH"] = str(db_file)
    env["BRIEFCASE_ACCESS_TOKEN"] = "s3cret-briefcase-tok"

    script = """
from fastapi.testclient import TestClient
from app.briefcase_main import app
from app.core import database

database.init_db()
client = TestClient(app)

# Exempt health & access-status endpoints
assert client.get("/api/health").status_code == 200
st = client.get("/api/system/access-status")
assert st.status_code == 200
assert st.json() == {"protected": True, "unlocked": False}

# Protected route blocked without token
assert client.get("/api/sitroom/theaters").status_code == 401

# Wrong token rejected
assert client.post("/api/system/access-unlock", json={"token": "nope"}).status_code == 401

# Valid Bearer token allowed
r_bearer = client.get("/api/sitroom/theaters", headers={"Authorization": "Bearer s3cret-briefcase-tok"})
assert r_bearer.status_code == 200, r_bearer.text

# Cookie unlock flow
r_unlock = client.post("/api/system/access-unlock", json={"token": "s3cret-briefcase-tok"})
assert r_unlock.status_code == 200, r_unlock.text
assert client.get("/api/system/access-status").json() == {"protected": True, "unlocked": True}
assert client.get("/api/sitroom/theaters").status_code == 200
print("AUTH_OK")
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
    assert "AUTH_OK" in proc.stdout


def test_briefcase_metis_seeds_briefing_and_pulse_scoped_in_subprocess(tmp_path: Path):
    """Ensure Briefcase standalone Metis seeds, briefings & pulse never leak Alpha/Sidequest/Chef."""
    backend_dir = Path(__file__).resolve().parent.parent
    db_file = tmp_path / "briefcase_metis_test.db"
    env = dict(os.environ)
    env.pop("ALPHA_STANDALONE", None)
    env["BRIEFCASE_STANDALONE"] = "1"
    env["CREDENZA_APP_SCOPE"] = "briefcase"
    env["CREDENZA_TESTING"] = "1"
    env["BRIEFCASE_DB_PATH"] = str(db_file)

    script = """
from app import briefcase_main  # configures BRIEFCASE_DB_PATH
from app.core import database, metis_agent, metis_db

database.init_db()
conn = database.get_connection()
try:
    cats = {r["category"] for r in conn.execute("SELECT category FROM metis_memories").fetchall()}
    assert cats == {"analysis_rule", "watch_focus"}, cats
    scopes = {r["app_scope"] for r in conn.execute("SELECT app_scope FROM metis_phrases").fetchall()}
    assert "alpha" not in scopes and "chef" not in scopes, scopes
    assert "briefcase" in scopes, scopes

    brief = metis_agent.compose_executive_briefing(conn, brief_type="morning")
    assert brief["title"].startswith("Briefcase Morning Brief"), brief
    assert "Portfolio:" not in brief["body"] and "Tape:" not in brief["body"], brief

    pulse = metis_agent.run_metis_proactive_pulse(conn, force_brief=True, brief_type="morning")
    bad_cats = {"prebuy", "holding_guard", "tactical_market", "bargain_radar", "sports_live", "chef_prep"}
    for n in pulse.get("nudges", []):
        assert n["category"] not in bad_cats, n
        assert n["action_hash"].startswith("#/sitroom/"), n
finally:
    conn.close()
print("METIS_BRIEFCASE_OK")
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
    assert "METIS_BRIEFCASE_OK" in proc.stdout

