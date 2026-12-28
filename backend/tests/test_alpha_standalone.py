"""Tests for Standalone Alpha dual-deploy architecture (alpha.db split, scope guards, sync export)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import py_compile
import sqlite3
import sys

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.apps.stocks import db as stocks_db
from app.core import database, registry, runtime_scope, scheduler


def _seed_legacy_stockpicker_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE stocks (
            symbol TEXT PRIMARY KEY,
            yahoo_symbol TEXT,
            name TEXT,
            sector TEXT,
            is_benchmark INTEGER NOT NULL DEFAULT 0,
            in_watchlist INTEGER NOT NULL DEFAULT 1,
            price REAL,
            notes TEXT,
            data_source TEXT,
            last_updated TEXT
        )
        """
    )
    conn.execute(
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    conn.execute(
        """
        CREATE TABLE youtube_channels (
            channel_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            handle TEXT,
            category TEXT,
            added_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, price, notes, last_updated) "
        "VALUES ('MSFT', 'MSFT', 'Microsoft Corp', 'Technology', 425.0, 'legacy note', ?)",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.execute("INSERT INTO settings (key, value) VALUES ('portfolio_cash', '25000.0')")
    conn.execute("INSERT INTO settings (key, value) VALUES ('portfolio_cash_apy_pct', '4.15')")
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('weights', '{\"valuation\": 15.0, \"growth\": 30.0, \"health\": 30.0, \"technical\": 25.0}')"
    )
    conn.execute(
        "INSERT INTO settings (key, value) VALUES ('investor_profile', '{\"playbook_rules\": [\"Keep cash buffer intact\"]}')"
    )
    conn.execute(
        "INSERT INTO youtube_channels (channel_id, name, handle, category, added_at) "
        "VALUES ('UCLEGACYCUSTOM01', 'Legacy Custom Channel', '@legacycustom', 'Macro', ?)",
        (datetime.now(timezone.utc).isoformat(),),
    )
    conn.commit()
    conn.close()


def test_alpha_db_migration_is_nondestructive_and_idempotent(tmp_path, monkeypatch):
    legacy_db = tmp_path / "legacy_stockpicker.db"
    alpha_db = tmp_path / "alpha.db"
    _seed_legacy_stockpicker_db(legacy_db)

    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_db)
    stocks_db.reset_alpha_db_state()

    stocks_db.init_alpha_db(alpha_db, migrate_from_legacy=True, legacy_source_path=legacy_db)

    aconn = stocks_db.get_alpha_connection(alpha_db)
    try:
        import json as _json

        row = aconn.execute("SELECT symbol, price, notes FROM stocks WHERE symbol = 'MSFT'").fetchone()
        assert row is not None
        assert row["price"] == pytest.approx(425.0)
        assert row["notes"] == "legacy note"
        sentinel = aconn.execute(
            "SELECT value FROM settings WHERE key = '__alpha_db_migrated_v1'"
        ).fetchone()
        assert sentinel is not None

        # User settings must override init_schema() defaults
        smap = {r["key"]: _json.loads(r["value"]) for r in aconn.execute("SELECT key, value FROM settings").fetchall() if r["key"] != "__alpha_db_migrated_v1"}
        assert smap["portfolio_cash"] == pytest.approx(25000.0)
        assert smap["portfolio_cash_apy_pct"] == pytest.approx(4.15)
        assert smap["weights"] == {"valuation": 15.0, "growth": 30.0, "health": 30.0, "technical": 25.0}
        assert smap["investor_profile"]["playbook_rules"] == ["Keep cash buffer intact"]

        # Legacy YouTube channels must replace pre-seeded DEFAULT_YOUTUBE_CHANNELS
        yt_ids = [r["channel_id"] for r in aconn.execute("SELECT channel_id FROM youtube_channels").fetchall()]
        assert yt_ids == ["UCLEGACYCUSTOM01"]
    finally:
        aconn.close()

    # Second boot migration must be a no-op (even if we delete MSFT from alpha.db)
    aconn = stocks_db.get_alpha_connection(alpha_db)
    try:
        aconn.execute("DELETE FROM stocks WHERE symbol = 'MSFT'")
        aconn.commit()
        copied = stocks_db.migrate_alpha_from_legacy_db(legacy_db, aconn)
        assert copied == {}
    finally:
        aconn.close()

    # Legacy stockpicker.db must remain untouched
    lconn = sqlite3.connect(str(legacy_db))
    try:
        cnt = lconn.execute("SELECT COUNT(*) FROM stocks WHERE symbol = 'MSFT'").fetchone()[0]
        assert cnt == 1
    finally:
        lconn.close()


def test_shared_alpha_db_roundtrip_between_credenza_and_alpha(tmp_path, monkeypatch):
    core_db = tmp_path / "stockpicker.db"
    alpha_core_db = tmp_path / "alpha_core.db"
    shared_alpha_db = tmp_path / "alpha.db"

    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", shared_alpha_db)
    stocks_db.reset_alpha_db_state()
    stocks_db.init_alpha_db(shared_alpha_db, migrate_from_legacy=False)

    # Seed a stock in the shared alpha.db
    aconn = stocks_db.get_alpha_connection(shared_alpha_db)
    try:
        aconn.execute(
            "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist, price, last_updated) "
            "VALUES ('AAPL', 'AAPL', 'Apple Inc.', 'Technology', 0, 1, 210.0, ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        aconn.commit()
    finally:
        aconn.close()

    # Write via Credenza core DB context
    monkeypatch.setattr(database, "DB_PATH", core_db)
    database.init_db(core_db)
    from app import main as credenza_main

    credenza_client = TestClient(credenza_main.app)
    r_trade = credenza_client.post(
        "/api/portfolio/holdings/AAPL/trade",
        json={"action": "buy", "shares": 10, "price": 200.0},
    )
    assert r_trade.status_code == 200, r_trade.text

    # Read back via Standalone Alpha pointing at alpha_core.db + same shared alpha.db
    monkeypatch.setattr(database, "DB_PATH", alpha_core_db)
    database.init_db(alpha_core_db)
    runtime_scope.set_app_scope_override("stocks")
    from app import alpha_main

    alpha_client = TestClient(alpha_main.app)
    r_port = alpha_client.get("/api/portfolio")
    assert r_port.status_code == 200, r_port.text
    holdings = r_port.json().get("holdings") or []
    assert any(h["symbol"] == "AAPL" and float(h["shares"]) == pytest.approx(10.0) for h in holdings)


def test_standalone_alpha_routes_and_isolation(tmp_path, monkeypatch):
    alpha_core_db = tmp_path / "alpha_core.db"
    alpha_db = tmp_path / "alpha.db"

    monkeypatch.setenv("ALPHA_STANDALONE", "1")
    runtime_scope.set_app_scope_override("stocks")
    monkeypatch.setattr(database, "DB_PATH", alpha_core_db)
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_db)
    stocks_db.reset_alpha_db_state()
    database.init_db(alpha_core_db)
    stocks_db.init_alpha_db(alpha_db, migrate_from_legacy=False)

    from app import alpha_main

    client = TestClient(alpha_main.app)

    # Allowed Alpha + core routes
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["standalone_app"] == "stocks"
    assert r_health.json()["app_name"] == "Alpha"

    r_sys = client.get("/api/system/settings")
    assert r_sys.status_code == 200
    sys_body = r_sys.json()
    assert sys_body["standalone_app"] == "stocks"
    assert sys_body["app_name"] == "Alpha"
    assert [a["id"] for a in sys_body["registered_apps"]] == ["stocks"]

    assert client.get("/api/stocks").status_code == 200
    assert client.get("/api/alpha-lock/status").status_code == 200
    assert client.get("/api/metis/state").status_code == 200

    # Non-Alpha suite routes must 404
    for blocked in (
        "/api/chef/recipes",
        "/api/sitroom/overview",
        "/api/baseball/players",
        "/api/trips",
        "/api/games/catalog",
        "/api/watchroom/queue",
        "/api/sidequest/games",
        "/api/system/daily-briefing",
    ):
        assert client.get(blocked).status_code == 404, f"Expected 404 for {blocked}"


def test_standalone_alpha_metis_live_and_scheduler_scoping(tmp_path, monkeypatch):
    alpha_core_db = tmp_path / "alpha_core.db"
    alpha_db = tmp_path / "alpha.db"

    runtime_scope.set_app_scope_override("stocks")
    monkeypatch.setattr(database, "DB_PATH", alpha_core_db)
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_db)
    stocks_db.reset_alpha_db_state()
    database.init_db(alpha_core_db)
    stocks_db.init_alpha_db(alpha_db, migrate_from_legacy=False)

    # Registry & scheduler scoping
    job_ids = {j.id for j in registry.list_registered_jobs()}
    assert job_ids.issubset(runtime_scope.ALPHA_ALLOWED_JOB_IDS)
    assert "stocks_ticker_pulse" in job_ids
    assert "sitroom_intel_refresh" not in job_ids
    with pytest.raises(ValueError):
        scheduler.execute_job_sync("sitroom_intel_refresh", manual=True)

    # Metis tool scoping
    from app.core import live_router, metis_agent

    conn = database.get_connection(alpha_core_db)
    try:
        deep_tools = {t["name"] for t in metis_agent.select_metis_tools("audit everything", speed_mode="deep")}
        assert "query_alpha_and_endgame" in deep_tools
        assert "socratic_stress_test" in deep_tools
        assert "manage_chef_kitchen" not in deep_tools
        assert "query_suite_app" not in deep_tools
        assert "sidequest_gaming_copilot" not in deep_tools

        res_obj, sum_txt = metis_agent.execute_metis_tool(conn, "manage_chef_kitchen", {}, {})
        assert "error" in res_obj
        assert "Standalone Alpha" in sum_txt

        prompt = metis_agent.build_metis_system_instruction(conn)
        assert "Alpha's dedicated AI Investment Mentor" in prompt
        assert "Sidequest" not in prompt

        # Starter memories & canned phrases strictly scoped to Alpha
        mem_cats = {r["category"] for r in conn.execute("SELECT category FROM metis_memories").fetchall()}
        assert "gaming" not in mem_cats, mem_cats
        mem_titles = " ".join(r["title"] for r in conn.execute("SELECT title FROM metis_memories").fetchall())
        assert "Sidequest" not in mem_titles and "Dual-Pension" not in mem_titles, mem_titles
        phrase_scopes = {r["app_scope"] for r in conn.execute("SELECT app_scope FROM metis_phrases").fetchall()}
        assert "briefcase" not in phrase_scopes and "chef" not in phrase_scopes, phrase_scopes
        assert "alpha" in phrase_scopes, phrase_scopes
    finally:
        conn.close()

    # Live voice scoping
    sys_inst, decls, _ = live_router._build_live_session_spec("metis", None, "", "")
    decl_names = {d["name"] for d in decls}
    assert "query_alpha_and_endgame" in decl_names
    assert "manage_chef_kitchen" not in decl_names
    assert "Alpha's dedicated AI Investment Mentor" in sys_inst
    with pytest.raises(ValueError):
        live_router._build_live_session_spec("trips", None, "", "")


@pytest.mark.skipif(
    not (REPO_ROOT / "tools" / "sync_alpha_public.py").exists(),
    reason="Monorepo export script only",
)
def test_sync_alpha_public_export_passes_hygiene_and_compiles(tmp_path):
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    import sync_alpha_public

    out_dir = tmp_path / "alpha_export"
    res = sync_alpha_public.export_standalone_alpha(out_dir, clean=True)
    assert res["file_count"] > 50
    assert res["audit_errors"] == []
    assert (out_dir / "backend/app/main.py").exists()
    assert (out_dir / "backend/requirements.txt").exists()
    assert (out_dir / "frontend/index.html").exists()
    assert (out_dir / "frontend/src/AlphaStandaloneApp.tsx").exists()
    assert (out_dir / "manage.ps1").exists()
    assert (out_dir / "Dockerfile").exists()
    assert (out_dir / "docker-compose.yml").exists()
    assert (out_dir / ".dockerignore").exists()
    assert (out_dir / "backend/pytest.ini").exists()
    assert (out_dir / "frontend/package-lock.json").exists()
    assert (out_dir / ".env.example").exists()
    ci_yml = out_dir / ".github/workflows/ci.yml"
    assert ci_yml.exists()
    assert "actions/checkout@v7" in ci_yml.read_text(encoding="utf-8")
    pages_yml = out_dir / ".github/workflows/deploy-pages.yml"
    assert pages_yml.exists()
    pages_txt = pages_yml.read_text(encoding="utf-8")
    assert "dkokoska/alpha-two" in pages_txt
    assert "frontend/dist-alpha-demo" in pages_txt
    assert "actions/checkout@v7" in pages_txt
    docker_yml = out_dir / ".github/workflows/docker.yml"
    assert docker_yml.exists()
    docker_txt = docker_yml.read_text(encoding="utf-8")
    assert "ghcr.io/dkokoska/alpha-two" in docker_txt
    assert "actions/checkout@v7" in docker_txt
    readme_txt = (out_dir / "README.md").read_text(encoding="utf-8")
    assert "dkokoska/alpha-two" in readme_txt
    assert "https://dkokoska.github.io/alpha-two/" in readme_txt
    assert "ghcr.io/dkokoska/alpha-two:latest" in readme_txt
    assert "alpha-icon-192.png" in readme_txt
    for shot in (
        "01-alpha-home.png",
        "02-alpha-detail.png",
        "03-alpha-target-lock.png",
        "04-alpha-screening.png",
        "05-alpha-portfolio.png",
    ):
        assert (out_dir / "docs/screenshots" / shot).exists(), f"Missing exported screenshot: {shot}"
        assert f"docs/screenshots/{shot}" in readme_txt, f"Screenshot not referenced in README: {shot}"
    compose_txt = (out_dir / "docker-compose.yml").read_text(encoding="utf-8")
    assert "dockerfile: Dockerfile" in compose_txt
    assert "Dockerfile.alpha" not in compose_txt

    # Ensure exported Python entrypoint compiles cleanly
    py_compile.compile(str(out_dir / "backend/app/main.py"), doraise=True)
    py_compile.compile(str(out_dir / "backend/app/alpha_main.py"), doraise=True)


def test_alpha_data_dir_resolves_both_dbs(tmp_path, monkeypatch):
    data_dir = tmp_path / "custom_data"
    monkeypatch.setenv("ALPHA_DATA_DIR", str(data_dir))
    monkeypatch.delenv("ALPHA_CORE_DB_PATH", raising=False)
    monkeypatch.delenv("ALPHA_DB_PATH", raising=False)

    from app import alpha_main

    alpha_main.configure_standalone_db_paths()
    assert data_dir.exists()
    assert Path(database.DB_PATH).resolve() == (data_dir / "alpha_core.db").resolve()
    assert Path(stocks_db.ALPHA_DB_PATH).resolve() == (data_dir / "alpha.db").resolve()


def test_portfolio_csv_import_export_and_sqlite_backup(tmp_path, monkeypatch):
    alpha_core_db = tmp_path / "alpha_core.db"
    alpha_db = tmp_path / "alpha.db"

    runtime_scope.set_app_scope_override("stocks")
    monkeypatch.setattr(database, "DB_PATH", alpha_core_db)
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_db)
    stocks_db.reset_alpha_db_state()
    database.init_db(alpha_core_db)
    stocks_db.init_alpha_db(alpha_db, migrate_from_legacy=False)

    aconn = stocks_db.get_alpha_connection(alpha_db)
    try:
        now = datetime.now(timezone.utc).isoformat()
        for sym, name, price in (
            ("AAPL", "Apple Inc.", 210.0),
            ("MSFT", "Microsoft Corp.", 420.0),
            ("NVDA", "NVIDIA Corp.", 135.0),
        ):
            aconn.execute(
                "INSERT INTO stocks (symbol, yahoo_symbol, name, sector, is_benchmark, in_watchlist, price, last_updated) "
                "VALUES (?, ?, ?, 'Technology', 0, 1, ?, ?)",
                (sym, sym, name, price, now),
            )
        aconn.commit()
    finally:
        aconn.close()

    from app import alpha_main

    client = TestClient(alpha_main.app)

    broker_csv = "\n".join(
        [
            "Account Positions Export",
            "",
            "Symbol,Quantity,Average Cost Basis,Sleeve,Notes",
            "AAPL,10,\"$185.50\",core,Core winner",
            "SPAXX**,500,$1.00,core,Money market cash",
            "TOTAL,10,$1855.00,core,Summary row",
            "MSFT,5,\"$390.25\",swing,Cloud",
        ]
    )
    r_imp = client.post("/api/portfolio/import-csv", json={"csv_text": broker_csv, "mode": "upsert"})
    assert r_imp.status_code == 200, r_imp.text
    imp = r_imp.json()
    assert imp["imported_count"] == 2
    assert imp["skipped_count"] == 2
    assert len(imp["warnings"]) >= 2

    # Export CSV round-trip
    r_exp = client.get("/api/portfolio/export.csv")
    assert r_exp.status_code == 200
    assert "text/csv" in r_exp.headers.get("content-type", "")
    assert "AAPL" in r_exp.text and "MSFT" in r_exp.text

    # Replace mode with single holding
    replace_csv = "ticker,qty,cost_basis\nNVDA,4,$500.00\n"
    r_rep = client.post("/api/portfolio/import-csv", json={"csv_text": replace_csv, "mode": "replace"})
    assert r_rep.status_code == 200, r_rep.text
    rep_holdings = r_rep.json()["summary"]["holdings"]
    assert [h["symbol"] for h in rep_holdings] == ["NVDA"]
    assert float(rep_holdings[0]["avg_cost"]) == pytest.approx(125.0)

    # Empty/invalid replace must reject and preserve existing holding
    r_bad = client.post("/api/portfolio/import-csv", json={"csv_text": "symbol,qty,avg_cost\nCASH,10,1\n", "mode": "replace"})
    assert r_bad.status_code == 400
    assert [h["symbol"] for h in client.get("/api/portfolio").json()["holdings"]] == ["NVDA"]

    # Consistent SQLite backup integrity check
    r_bak = client.get("/api/portfolio/backup.db")
    assert r_bak.status_code == 200
    bak_path = tmp_path / "downloaded_backup.db"
    bak_path.write_bytes(r_bak.content)
    bconn = sqlite3.connect(str(bak_path))
    try:
        assert bconn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        syms = [r[0] for r in bconn.execute("SELECT symbol FROM portfolio_holdings").fetchall()]
        assert syms == ["NVDA"]
    finally:
        bconn.close()


def test_standalone_alpha_yields_shared_jobs_when_credenza_lease_active(tmp_path, monkeypatch):
    core_db = tmp_path / "alpha_core.db"
    alpha_db = tmp_path / "alpha.db"

    monkeypatch.setenv("ALPHA_STANDALONE", "1")
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(stocks_db, "ALPHA_DB_PATH", alpha_db)
    runtime_scope.set_app_scope_override("stocks")
    try:
        stocks_db.reset_alpha_db_state()
        scheduler.reset_scheduler_state()
        database.init_db(core_db)
        stocks_db.init_alpha_db(alpha_db, migrate_from_legacy=False)

        with database.get_connection(core_db) as conn:
            database.save_core_settings(
                conn,
                {
                    "enabled_apps": {"stocks": True},
                    "background_jobs": {"stocks_ticker_pulse": True},
                    "market_refresh_schedule": {"mode": "always_fast", "active_interval_sec": 60},
                },
            )

        calls = {"n": 0}

        def fake_handler(job_id, conn, plan, *, manual):
            calls["n"] += 1
            return "mock ok"

        monkeypatch.setattr(scheduler, "_execute_job_handler", fake_handler)

        # 1. Foreign Credenza PID holds an active lease -> Standalone Alpha yields automatic runs
        stocks_db.touch_credenza_alpha_lease(ttl_sec=90, pid=999999, db_path=alpha_db)
        r_auto = scheduler.execute_job_sync("stocks_ticker_pulse", manual=False)
        assert r_auto["status"] == "deferred"
        assert r_auto["retry_in_sec"] == 60
        assert "Yielded" in r_auto["telemetry"]["last_summary"]
        assert calls["n"] == 0

        # Snapshot surfaces clear Yielded badge
        snap = scheduler.get_jobs_status_snapshot()
        tp_job = next(j for j in snap["jobs"] if j["id"] == "stocks_ticker_pulse")
        assert tp_job["effective_state"] == "deferred"
        assert tp_job["state_label"] == "Yielded (Credenza active)"

        # 2. Manual trigger STILL executes immediately
        r_man = scheduler.execute_job_sync("stocks_ticker_pulse", manual=True)
        assert r_man["status"] == "ok"
        assert calls["n"] == 1

        # 3. Releasing lease with mismatched PID leaves foreign lease intact
        stocks_db.release_credenza_alpha_lease(pid=888888, db_path=alpha_db)
        assert stocks_db.get_active_credenza_alpha_lease(exclude_self_pid=True, db_path=alpha_db) is not None

        # 4. Releasing with matching PID lets Standalone Alpha resume automatic runs
        stocks_db.release_credenza_alpha_lease(pid=999999, db_path=alpha_db)
        r_resumed = scheduler.execute_job_sync("stocks_ticker_pulse", manual=False)
        assert r_resumed["status"] == "ok"
        assert calls["n"] == 2

        # 5. Expired lease is ignored automatically
        stocks_db.touch_credenza_alpha_lease(ttl_sec=-5, pid=999999, db_path=alpha_db)
        assert stocks_db.get_active_credenza_alpha_lease(exclude_self_pid=True, db_path=alpha_db) is None
        r_exp = scheduler.execute_job_sync("stocks_ticker_pulse", manual=False)
        assert r_exp["status"] == "ok"
        assert calls["n"] == 3
    finally:
        runtime_scope.set_app_scope_override(None)
        scheduler.reset_scheduler_state()
