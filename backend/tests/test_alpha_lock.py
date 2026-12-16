import json
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.chef import db as chef_db
from app.apps.games import db as games_db
from app.apps.photos import db as photos_db
from app.core import alpha_lock, database, live_router, metis_agent, metis_db


@pytest.fixture
def alpha_lock_clients(tmp_path, monkeypatch):
    core_db = tmp_path / "test_alpha_lock_core.db"
    c_db = tmp_path / "test_alpha_lock_chef.db"
    g_db = tmp_path / "test_alpha_lock_games.db"
    vault_dir = tmp_path / "vault"
    vault_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(chef_db, "CHEF_DB_PATH", c_db)
    monkeypatch.setattr(games_db, "GAMES_DB_PATH", g_db)
    monkeypatch.setattr(photos_db, "PHOTOS_ROOT_OVERRIDE", vault_dir)
    monkeypatch.setenv("CREDENZA_TESTING", "1")

    alpha_lock.reset_alpha_lock_runtime_state()
    database.init_db(core_db)
    chef_db.init_chef_db(c_db)
    games_db.init_games_db(g_db)
    photos_db.init_photos_db(vault_dir)

    owner_client = TestClient(main.app)
    family_client = TestClient(main.app)
    yield core_db, owner_client, family_client
    alpha_lock.reset_alpha_lock_runtime_state()


def test_alpha_pin_setup_browser_close_cookie_route_gating_and_rate_limit(alpha_lock_clients):
    core_db, owner, family = alpha_lock_clients

    # 1. Default state is disabled + unlocked
    st0 = owner.get("/api/alpha-lock/status")
    assert st0.status_code == 200
    assert st0.json() == {"enabled": False, "unlocked": True}
    assert owner.get("/api/stocks").status_code == 200

    # 2. Setup PIN sets hashed value (never leaked via /api/system/settings) and browser-close cookie
    setup_res = owner.post("/api/alpha-lock/setup", json={"pin": "2468"})
    assert setup_res.status_code == 200
    assert setup_res.json() == {"enabled": True, "unlocked": True}

    set_cookie_hdr = setup_res.headers.get("set-cookie", "")
    assert alpha_lock.ALPHA_SESSION_COOKIE in set_cookie_hdr
    assert "httponly" in set_cookie_hdr.lower()
    # Browser-close only: cookie must NOT have Max-Age or Expires
    assert "max-age=" not in set_cookie_hdr.lower()
    assert "expires=" not in set_cookie_hdr.lower()

    sys_cfg = owner.get("/api/system/settings")
    assert sys_cfg.status_code == 200
    assert "alpha_lock_config" not in sys_cfg.json()

    conn = database.get_connection(core_db)
    try:
        raw_cfg = database.get_core_settings(conn)
        assert "alpha_lock_config" not in raw_cfg
        rec = alpha_lock.get_alpha_lock_record(conn)
        assert rec["enabled"] is True
        assert rec["hash_b64"] != "2468"
        assert rec["salt_b64"]
    finally:
        conn.close()

    # 3. Owner stays unlocked; unauthenticated family browser gets 423 on all Alpha routes
    assert owner.get("/api/stocks").status_code == 200
    assert owner.get("/api/portfolio").status_code == 200

    fam_st = family.get("/api/alpha-lock/status")
    assert fam_st.status_code == 200
    assert fam_st.json() == {"enabled": True, "unlocked": False}

    for alpha_path in (
        "/api/stocks",
        "/api/benchmarks",
        "/api/portfolio",
        "/api/prebuy",
        "/api/endgame",
        "/api/markets/overview",
        "/api/settings",
        "/api/agents/stocks/meta",
    ):
        r = family.get(alpha_path)
        assert r.status_code == 423, f"Expected 423 for locked Alpha route {alpha_path}, got {r.status_code}"
        assert r.json().get("alpha_locked") is True

    # 4. Every non-Alpha app stays 100% open to family members
    for open_path in (
        "/api/games/rooms",
        "/api/chef/overview",
        "/api/sitroom/theaters",
        "/api/watchroom/subscriptions",
        "/api/photos/status",
        "/api/health",
        "/api/system/settings",
    ):
        r = family.get(open_path)
        assert r.status_code == 200, f"Expected 200 for non-Alpha route {open_path}, got {r.status_code}"

    # 5. Wrong PIN -> 403, then 5 failures -> 429 rate limit
    for _ in range(5):
        bad = family.post("/api/alpha-lock/unlock", json={"pin": "0000"})
        assert bad.status_code == 403
    limited = family.post("/api/alpha-lock/unlock", json={"pin": "2468"})
    assert limited.status_code == 429

    # Reset rate limiter and unlock cleanly
    alpha_lock.reset_alpha_lock_runtime_state()
    # Note: reset_alpha_lock_runtime_state clears sessions, so re-unlock both as needed
    unlock_fam = family.post("/api/alpha-lock/unlock", json={"pin": "2468"})
    assert unlock_fam.status_code == 200
    assert unlock_fam.json() == {"enabled": True, "unlocked": True}
    assert family.get("/api/portfolio").status_code == 200

    # 6. Manual Lock revokes session immediately
    lock_res = family.post("/api/alpha-lock/lock")
    assert lock_res.status_code == 200
    assert lock_res.json() == {"enabled": True, "unlocked": False}
    assert family.get("/api/portfolio").status_code == 423

    # 7. Changing or disabling PIN requires current_pin
    assert family.post("/api/alpha-lock/setup", json={"pin": "9999"}).status_code == 403
    assert family.post("/api/alpha-lock/setup", json={"pin": "9999", "current_pin": "2468"}).status_code == 200
    assert family.get("/api/stocks").status_code == 200

    assert family.post("/api/alpha-lock/disable", json={"current_pin": "wrong"}).status_code == 403
    dis_res = family.post("/api/alpha-lock/disable", json={"current_pin": "9999"})
    assert dis_res.status_code == 200
    assert dis_res.json() == {"enabled": False, "unlocked": True}

    fresh_family = TestClient(main.app)
    assert fresh_family.get("/api/stocks").status_code == 200


def test_alpha_lock_closes_metis_and_live_voice_side_doors(alpha_lock_clients):
    core_db, owner, family = alpha_lock_clients

    # Seed mixed nudges, pending actions, and memories
    conn = database.get_connection(core_db)
    try:
        metis_db.add_nudge_if_new(
            conn,
            dedup_key="prebuy:NVDA:2026-12-11",
            category="prebuy",
            severity="high",
            title="Pre-Buy Zone Trigger: NVDA",
            body="NVDA hit staged target",
            action_hash="#/prebuy",
        )
        metis_db.add_nudge_if_new(
            conn,
            dedup_key="chef_prep:1:2026-12-11",
            category="chef_prep",
            severity="high",
            title="Kitchen Prep Reminder: Chili",
            body="Thaw beef at 4 PM",
            action_hash="#/chef/plan",
        )
        act = metis_db.create_pending_action(
            conn,
            action_type="stage_prebuy",
            title="Stage NVDA Buy",
            summary="Stage NVDA at $115",
            payload={"symbol": "NVDA", "target_entry": 115.0},
        )
        metis_db.create_memory(
            conn,
            category="investing_rule",
            title="Max Position Size",
            content="Never exceed 12% in one stock.",
        )
    finally:
        conn.close()

    assert owner.post("/api/alpha-lock/setup", json={"pin": "4321"}).status_code == 200

    # Family sees non-financial nudges in Metis state, never financial nudges/actions
    fam_metis = family.get("/api/metis/state")
    assert fam_metis.status_code == 200
    f_body = fam_metis.json()
    nudge_cats = {n["category"] for n in f_body["nudges"]}
    assert "chef_prep" in nudge_cats
    assert "prebuy" not in nudge_cats
    assert all(p["action_type"] != "stage_prebuy" for p in f_body["pending_actions"])

    # Owner still sees financial nudges & pending actions
    own_metis = owner.get("/api/metis/state").json()
    assert "prebuy" in {n["category"] for n in own_metis["nudges"]}
    assert any(p["action_type"] == "stage_prebuy" for p in own_metis["pending_actions"])

    # Family cannot trigger morning brief, stock note capture, or financial action resolve via Metis
    assert family.post("/api/metis/briefing/run").status_code == 423
    assert (
        family.post(
            "/api/metis/capture",
            json={"target": "stock_notes", "symbol": "NVDA", "content": "Secret note"},
        ).status_code
        == 423
    )
    assert family.post(f"/api/metis/actions/{act['id']}/resolve", json={"approve": True}).status_code == 423

    # Direct Metis tool pruning & execution guard when Alpha is locked in context
    tok = alpha_lock.set_alpha_unlocked_context(False)
    conn2 = database.get_connection(core_db)
    try:
        fast_tools = metis_agent.select_metis_tools("check my NVDA portfolio and retirement", {"active_app": "stocks"}, speed_mode="fast")
        deep_tools = metis_agent.select_metis_tools("check everything", {}, speed_mode="deep")
        for tset in ({t["name"] for t in fast_tools}, {t["name"] for t in deep_tools}):
            assert not (tset & alpha_lock.ALPHA_LOCKED_METIS_TOOLS)

        cards: Dict[str, Any] = {}
        out_locked, summary_locked = metis_agent.execute_metis_tool(
            conn2,
            "query_alpha_and_endgame",
            {"query": "portfolio"},
            cards,
        )
        assert out_locked.get("locked") is True
        assert summary_locked == "Alpha locked"

        sys_inst = metis_agent.build_metis_system_instruction(conn2)
        assert "PRIVACY LOCK" in sys_inst
        assert "Max Position Size" not in sys_inst
    finally:
        conn2.close()
        alpha_lock.reset_alpha_unlocked_context(tok)

    # Live Voice spec strips Alpha tools when alpha_unlocked=False
    sys_live, decls_locked, _ = live_router._build_live_session_spec("metis", None, "", "", alpha_unlocked=False)
    live_names_locked = {d["name"] for d in decls_locked}
    assert not (live_names_locked & alpha_lock.ALPHA_LOCKED_METIS_TOOLS)
    assert "PRIVACY LOCK" in sys_live


def test_alpha_lock_localhost_bypass_lan_enforcement_and_manual_lock(alpha_lock_clients):
    _core_db, owner, _family = alpha_lock_clients

    # Enable Alpha PIN
    assert owner.post("/api/alpha-lock/setup", json={"pin": "2468"}).status_code == 200

    # Loopback IPv4 and IPv6 clients bypass Alpha Lock without a session cookie by default
    local_v4 = TestClient(main.app, client=("127.0.0.1", 50001))
    local_v6 = TestClient(main.app, client=("::1", 50002))
    assert local_v4.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": True}
    assert local_v4.get("/api/stocks").status_code == 200
    assert local_v6.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": True}
    assert local_v6.get("/api/stocks").status_code == 200

    # Spoofed X-Forwarded-For from a LAN/WAN client on loopback must NOT bypass
    spoof_res = local_v4.get("/api/alpha-lock/status", headers={"X-Forwarded-For": "192.168.1.55"})
    assert spoof_res.status_code == 200
    assert spoof_res.json() == {"enabled": True, "unlocked": False}
    assert local_v4.get("/api/stocks", headers={"X-Forwarded-For": "192.168.1.55"}).status_code == 423

    # Real LAN client remains locked (423) and cannot mutate bypass settings while locked
    lan_client = TestClient(main.app, client=("192.168.1.55", 50003))
    assert lan_client.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": False}
    assert lan_client.get("/api/stocks").status_code == 423
    assert lan_client.post("/api/alpha-lock/localhost-bypass", json={"enabled": False}).status_code == 423

    # Manual "Lock Alpha Now" from localhost locks the host machine until unlocked by PIN
    lock_res = local_v4.post("/api/alpha-lock/lock")
    assert lock_res.status_code == 200
    assert lock_res.json() == {"enabled": True, "unlocked": False}
    assert local_v4.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": False}
    assert local_v4.get("/api/stocks").status_code == 423

    # Unlocking via PIN clears the manual lock override
    unlock_res = local_v4.post("/api/alpha-lock/unlock", json={"pin": "2468"})
    assert unlock_res.status_code == 200
    assert unlock_res.json() == {"enabled": True, "unlocked": True}
    assert local_v4.get("/api/stocks").status_code == 200

    # Disabling bypass_localhost forces even fresh loopback clients (without cookie) to enter PIN
    dis_res = local_v4.post("/api/alpha-lock/localhost-bypass", json={"enabled": False})
    assert dis_res.status_code == 200
    assert dis_res.json() == {"enabled": True, "bypass_localhost": False}

    fresh_local = TestClient(main.app, client=("127.0.0.1", 50004))
    assert fresh_local.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": False}
    assert fresh_local.get("/api/stocks").status_code == 423

    # Re-enabling via an already-unlocked session restores localhost bypass
    re_res = local_v4.post("/api/alpha-lock/localhost-bypass", json={"enabled": True})
    assert re_res.status_code == 200
    assert re_res.json() == {"enabled": True, "bypass_localhost": True}
    assert fresh_local.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": True}
    assert fresh_local.get("/api/stocks").status_code == 200


def test_alpha_lock_trusted_lan_devices(alpha_lock_clients):
    _core_db, owner, _family = alpha_lock_clients
    assert owner.post("/api/alpha-lock/setup", json={"pin": "2468"}).status_code == 200

    tablet = TestClient(main.app, client=("192.168.1.50", 50010))
    other_lan = TestClient(main.app, client=("192.168.1.99", 50011))

    # Locked LAN client cannot add itself
    assert tablet.post("/api/alpha-lock/trusted-ips", json={"ip": "192.168.1.50"}).status_code == 423
    assert tablet.get("/api/stocks").status_code == 423

    # Rejects public WAN IPs and invalid IPs
    assert owner.post("/api/alpha-lock/trusted-ips", json={"ip": "8.8.8.8", "label": "WAN"}).status_code == 400
    assert owner.post("/api/alpha-lock/trusted-ips", json={"ip": "not-an-ip", "label": "Bad"}).status_code == 400

    # Owner adds Living Room Tablet to trusted LAN devices
    r_add = owner.post(
        "/api/alpha-lock/trusted-ips",
        json={"ip": "192.168.1.50", "label": "Living Room Tablet"},
    )
    assert r_add.status_code == 200
    assert r_add.json()["trusted_ips"] == [{"ip": "192.168.1.50", "label": "Living Room Tablet"}]

    # Trusted tablet auto-unlocks, including client_ip in settings, while other LAN stays locked
    assert tablet.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": True}
    assert tablet.get("/api/stocks").status_code == 200
    settings_body = tablet.get("/api/alpha-lock/settings").json()
    assert settings_body["client_ip"] == "192.168.1.50"
    assert len(settings_body["trusted_ips"]) == 1
    assert other_lan.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": False}
    assert other_lan.get("/api/stocks").status_code == 423

    # Untrusted X-Forwarded-For cannot hijack trusted LAN bypass
    assert (
        tablet.get("/api/alpha-lock/status", headers={"X-Forwarded-For": "192.168.1.99"}).json()
        == {"enabled": True, "unlocked": False}
    )

    # Manual "Lock Alpha Now" from trusted tablet locks that tablet until unlocked by PIN
    assert tablet.post("/api/alpha-lock/lock").json() == {"enabled": True, "unlocked": False}
    assert tablet.get("/api/stocks").status_code == 423
    assert tablet.post("/api/alpha-lock/unlock", json={"pin": "2468"}).json() == {"enabled": True, "unlocked": True}
    assert tablet.get("/api/stocks").status_code == 200

    # Removing trusted IP re-enforces PIN lock for fresh sessions from that IP
    assert owner.delete("/api/alpha-lock/trusted-ips/192.168.1.50").status_code == 200
    fresh_tablet = TestClient(main.app, client=("192.168.1.50", 50012))
    assert fresh_tablet.get("/api/alpha-lock/status").json() == {"enabled": True, "unlocked": False}
    assert fresh_tablet.get("/api/stocks").status_code == 423
