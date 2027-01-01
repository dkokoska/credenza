"""Unit tests for Mnemosyne v2.5 (Zettelkasten Graph, Typed Links, 1-Hop Recall, Seeder & Interview)."""

from __future__ import annotations

from contextlib import contextmanager
import sqlite3
from unittest.mock import patch

import numpy as np

from app.core import database
from app.core.metis_agent import build_metis_system_instruction
from app.core.metis_db import create_memory, init_metis_schema, list_memories
from app.core.metis_memory import retrieve_relevant_memories
from app.core.metis_rituals import parse_ritual_intent
from app.core.metis_semantic import rebuild_memory_links, reindex_all_memories
from app.core.metis_sleep_v2 import approve_hygiene_proposal, run_memory_hygiene_pass, sync_mnemosyne_vault
from app.core.metis_zettel import (
    build_zettel_graph,
    classify_memory_links,
    commit_zettel_drafts,
    extract_zettel_interview,
    get_interview_decks,
    reply_zettel_interview,
    seed_zettels_from_source,
    start_zettel_interview,
)


def _make_temp_db(tmp_path):
    db_path = tmp_path / "zettel_test.db"
    database.init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    init_metis_schema(conn)
    conn.execute("DELETE FROM metis_memories")
    conn.commit()
    return conn


def test_typed_links_preserved_and_stale_pruned_on_hygiene(tmp_path, monkeypatch):
    monkeypatch.delenv("METIS_DISABLE_EMBEDDINGS", raising=False)
    conn = _make_temp_db(tmp_path)
    try:
        m1 = create_memory(conn, category="investing_rule", title="Rule A", content="Keep 10% cash.")
        m2 = create_memory(conn, category="investing_rule", title="Rule B", content="Hold reserve cash.")
        m3 = create_memory(conn, category="project", title="Homelab Budget", content="Keep 4090 headroom.")

        v1 = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
        v2 = np.array([0.96, 0.28, 0.0, 0.0], dtype=np.float32)
        v3 = np.array([0.85, 0.526, 0.0, 0.0], dtype=np.float32)
        with patch("app.core.metis_semantic.embed_texts", return_value=[v1, v2, v3]):
            reindex_all_memories(conn)

        # Label m1 <-> m3 as analogy_to
        l_row = conn.execute(
            "SELECT id FROM metis_memory_links WHERE (src_id = ? AND dst_id = ?) OR (src_id = ? AND dst_id = ?)",
            (m1["id"], m3["id"], m3["id"], m1["id"]),
        ).fetchone()
        assert l_row is not None
        fake_cls = (
            {"labels": [{"link_id": int(l_row["id"]), "relation": "analogy_to", "rationale": "Both preserve buffers."}]},
            "gemma4:26b",
        )
        with patch("app.core.metis_zettel.call_local_loaded_json", return_value=fake_cls):
            res_c = classify_memory_links(conn, limit=10)
        assert res_c["ok"] is True and res_c["classified"] == 1

        # Rebuilding links preserves the typed analogy_to relation & rationale
        rebuild_memory_links(conn)
        kept = conn.execute("SELECT relation, rationale FROM metis_memory_links WHERE id = ?", (int(l_row["id"]),)).fetchone()
        assert kept is not None
        assert kept["relation"] == "analogy_to"
        assert "buffers" in kept["rationale"]

        # Deterministic fallback leaves remaining links semantic without error
        with patch("app.core.metis_zettel.call_local_loaded_json", side_effect=RuntimeError("offline")):
            res_fb = classify_memory_links(conn, limit=10)
        assert res_fb["ok"] is True and res_fb["classified"] == 0

        # Hygiene merge archives m2 & immediately prunes m2 from metis_memory_links
        fake_hy = (
            {
                "proposals": [
                    {
                        "kind": "merge",
                        "source_ids": [m1["id"], m2["id"]],
                        "proposed_title": "Unified Cash Rule",
                        "proposed_content": "Hold 10% cash reserve.",
                        "proposed_category": "investing_rule",
                        "reason": "Duplicate.",
                    }
                ]
            },
            "gemma4:26b",
        )
        with patch("app.core.metis_sleep_v2.call_local_loaded_json", return_value=fake_hy):
            st = run_memory_hygiene_pass(conn, force=True)
        assert st["created"] == 1
        with patch("app.core.metis_sleep_v2.sync_mnemosyne_vault", return_value={"ok": True}), patch(
            "app.core.metis_semantic.embed_texts", return_value=None
        ):
            approve_hygiene_proposal(conn, st["proposals"][0]["id"])

        stale = conn.execute(
            "SELECT 1 FROM metis_memory_links WHERE src_id = ? OR dst_id = ?",
            (m2["id"], m2["id"]),
        ).fetchone()
        assert stale is None
    finally:
        conn.close()


def test_one_hop_associative_recall_and_alpha_lock(tmp_path):
    conn = _make_temp_db(tmp_path)
    try:
        m_ceg = create_memory(
            conn,
            category="note",
            title="CEG Nuclear Power",
            content="Data centers require 24/7 carbon-free nuclear baseload.",
            pinned=False,
        )
        m_rule = create_memory(
            conn,
            category="investing_rule",
            title="Utility Valuation Guardrail",
            content="Avoid paying peak multiples for regulated power assets.",
            pinned=False,
        )
        m_proj = create_memory(
            conn,
            category="project",
            title="Atlas Thermal Budget",
            content="Keep GPU cooling quiet under sustained load.",
            pinned=False,
        )
        # Connect CEG -> Utility rule (investing_rule) & CEG -> Atlas project (project)
        conn.execute(
            "INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at) VALUES (?, ?, 0.85, 'applies_to', 'Valuation cap', '2027-01-01T00:00:00Z')",
            (m_ceg["id"], m_rule["id"]),
        )
        conn.execute(
            "INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at) VALUES (?, ?, 0.72, 'analogy_to', 'Power limit', '2027-01-01T00:00:00Z')",
            (m_ceg["id"], m_proj["id"]),
        )
        conn.commit()

        # Age neighbor memories past 30 days so recency bump doesn't pull them without graph expansion
        conn.execute(
            "UPDATE metis_memories SET updated_at = '2026-01-01T00:00:00+00:00' WHERE id IN (?, ?)",
            (m_rule["id"], m_proj["id"]),
        )
        conn.commit()

        # Unlocked: pulls both 1-hop neighbors even though query only mentions "nuclear"
        rec_open = retrieve_relevant_memories(conn, query_text="nuclear baseload", alpha_unlocked=True, bump_stats=False)
        ids_open = {m["id"] for m in rec_open["recalled"]}
        assert m_ceg["id"] in ids_open
        assert m_rule["id"] in ids_open
        assert m_proj["id"] in ids_open
        via_rule = next(m for m in rec_open["recalled"] if m["id"] == m_rule["id"])
        assert via_rule.get("recalled_via", "").startswith("applies_to #")

        # Alpha locked: hides investing_rule 1-hop neighbor
        rec_locked = retrieve_relevant_memories(conn, query_text="nuclear baseload", alpha_unlocked=False, bump_stats=False)
        ids_locked = {m["id"] for m in rec_locked["recalled"]}
        assert m_rule["id"] not in ids_locked
        assert m_proj["id"] in ids_locked

        # System prompt surfaces [via: ...] provenance
        sys_txt = build_metis_system_instruction(conn, user_message="nuclear baseload")
        assert "[via:" in sys_txt
    finally:
        conn.close()


def test_obsidian_wikilinks_and_mocs_vault(tmp_path):
    conn = _make_temp_db(tmp_path)
    try:
        ms = [
            create_memory(conn, category="investing_rule", title=f"Cluster Slip {i}", content=f"Principle {i}.")
            for i in range(4)
        ]
        # Chain all 4 at score >= 0.62 to form 1 connected component of size 4 -> 1 MOC
        for i in range(3):
            conn.execute(
                "INSERT INTO metis_memory_links (src_id, dst_id, score, relation, rationale, created_at) VALUES (?, ?, 0.78, 'supports', 'Links cluster', '2027-01-01T00:00:00Z')",
                (ms[i]["id"], ms[i + 1]["id"]),
            )
        conn.commit()

        vault_dir = tmp_path / "vault"
        res = sync_mnemosyne_vault(conn, vault_dir=vault_dir)
        assert res["ok"] is True

        z_files = list((vault_dir / "zettel").glob("*.md"))
        m_files = list((vault_dir / "mocs").glob("*.md"))
        assert len(z_files) == 4
        assert len(m_files) == 1

        z0_txt = (vault_dir / "zettel" / f"z-{ms[0]['id']}-cluster-slip-0.md").read_text(encoding="utf-8")
        assert "## Connected Zettels" in z0_txt
        assert "[[z-" in z0_txt
        assert "**[supports]**" in z0_txt

        moc_txt = m_files[0].read_text(encoding="utf-8")
        assert "Cluster Slip 0" in moc_txt and "Cluster Slip 3" in moc_txt

        graph = build_zettel_graph(conn)
        assert graph["stats"]["moc_count"] == 1
        assert graph["stats"]["typed_edge_count"] == 3
    finally:
        conn.close()


def test_suite_seeder_auto_active_and_dedup(tmp_path):
    conn = _make_temp_db(tmp_path)
    try:
        conn.execute(
            "INSERT INTO stocks (symbol, name, sector, price, composite_score, model_base_target, notes) VALUES ('AVGO', 'Broadcom', 'Tech', 210.0, 88.0, 260.0, 'Custom AI silicon moat')"
        )
        conn.execute(
            "INSERT INTO portfolio_holdings (symbol, shares, avg_cost, notes, updated_at, sleeve) VALUES ('AVGO', 10, 160.0, '', '2027-01-01T00:00:00Z', 'core')"
        )
        conn.execute(
            "INSERT INTO core_clips (url, domain, title, excerpt, note, clip_type, suggested_app, tags_json, created_at, updated_at) VALUES ('https://example.com', 'example.com', 'Grid Bottlenecks', 'Transformers face 2-year lead times.', '', 'article', 'stocks', '[]', '2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO metis_handoffs (prompt, title, status, summary, memo_markdown, created_at) VALUES ('Check copper', 'Copper Deficit Brief', 'done', 'Mine supply tight through 2029.', 'Memo body', '2027-01-01T00:00:00Z')"
        )
        conn.commit()

        @contextmanager
        def _fake_alpha_conn(_c=None):
            yield conn

        fake_alpha_slips = (
            {
                "slips": [
                    {
                        "title": "AVGO Custom AI Silicon Moat",
                        "category": "investing_rule",
                        "content": "Custom XPU design locks hyperscalers into multi-year co-development cycles.",
                        "entity_tags": "ticker:avgo",
                        "importance": 4,
                    }
                ]
            },
            "gemma4:26b",
        )
        with patch("app.apps.stocks.db.alpha_conn_for", side_effect=_fake_alpha_conn), patch(
            "app.core.metis_zettel.call_local_loaded_json", return_value=fake_alpha_slips
        ), patch("app.core.metis_zettel.sync_mnemosyne_vault", return_value={"ok": True}):
            r1 = seed_zettels_from_source(conn, "alpha")
            assert r1["ok"] is True and r1["created"] == 1
            assert r1["memories"][0]["status"] == "active"

            # Repeat run skips AVGO because ticker:avgo is already covered
            r2 = seed_zettels_from_source(conn, "alpha")
            assert r2["created"] == 0

        # Clips, Debates & CogWorks deterministic fallbacks
        class _FakeResp:
            status_code = 200

            def json(self):
                return {"by_factory": {"distsys": {"due": 10, "mastered": 25}}}

        with patch("app.core.metis_zettel.call_local_loaded_json", side_effect=RuntimeError("offline")), patch(
            "app.core.metis_zettel.requests.get", return_value=_FakeResp()
        ), patch("app.core.metis_zettel.sync_mnemosyne_vault", return_value={"ok": True}):
            assert seed_zettels_from_source(conn, "clips")["created"] >= 1
            assert seed_zettels_from_source(conn, "debates")["created"] >= 1
            assert seed_zettels_from_source(conn, "cogworks")["created"] >= 1
    finally:
        conn.close()


def test_zettel_interview_lifecycle_and_seed_ritual(tmp_path):
    conn = _make_temp_db(tmp_path)
    try:
        assert parse_ritual_intent("/seed NVDA") == {"ritual": "seed_zettel", "topic": "NVDA"}
        assert parse_ritual_intent("/seed") == {"ritual": "seed_zettel", "topic": ""}

        existing = create_memory(
            conn,
            category="investing_rule",
            title="Cash Reserve Floor",
            content="Hold 10% cash reserve.",
        )
        other = create_memory(
            conn,
            category="project",
            title="RTX 4090 Budget",
            content="Keep 4 GB VRAM headroom.",
        )

        decks = get_interview_decks(conn)
        assert {d["id"] for d in decks} == {"holdings", "projects", "mental_models", "bridge"}

        with patch(
            "app.core.metis_zettel.call_local_loaded_json",
            side_effect=[
                ({"question": "What links your cash buffer to VRAM headroom?"}, "gemma4:26b"),
                ({"question": "Where else do you avoid running at 100% utilization?"}, "gemma4:26b"),
                ({"question": "What rule would you hand your future self?"}, "gemma4:26b"),
                (
                    {
                        "drafts": [
                            {
                                "title": "Slack Creates Optionality",
                                "category": "note",
                                "content": "Keeping 10-15% headroom in cash and VRAM turns shocks into opportunities.",
                                "entity_tags": "topic:buffers",
                                "importance": 5,
                                "suggested_links": [
                                    {
                                        "target_id": existing["id"],
                                        "relation": "analogy_to",
                                        "rationale": "Mirrors cash floor discipline.",
                                    }
                                ],
                            }
                        ]
                    },
                    "gemma4:26b",
                ),
            ],
        ):
            iv = start_zettel_interview(conn, deck="bridge", topic="Buffers", bridge_ids=[existing["id"], other["id"]])
            assert iv["status"] == "active" and iv["round_num"] == 1

            iv2 = reply_zettel_interview(conn, iv["id"], answer="Both absorb sudden spikes without panic.")
            assert iv2["status"] == "active" and iv2["round_num"] == 2

            # +1 round extends max_rounds from 3 -> 4
            iv3 = reply_zettel_interview(conn, iv["id"], answer="", add_round=True)
            assert iv3["max_rounds"] == 4

            iv4 = reply_zettel_interview(conn, iv["id"], answer="Calendar blocks too.")
            assert iv4["round_num"] == 3

            iv_rev = extract_zettel_interview(conn, iv["id"])
            assert iv_rev["status"] == "review"
            assert len(iv_rev["drafts"]) == 1

        with patch("app.core.metis_zettel.sync_mnemosyne_vault", return_value={"ok": True}):
            committed = commit_zettel_drafts(conn, iv["id"], iv_rev["drafts"])
        assert committed["ok"] is True
        assert len(committed["saved_memories"]) == 1
        assert committed["links_created"] == 1
        assert committed["interview"]["status"] == "completed"

        new_id = committed["saved_memories"][0]["id"]
        link = conn.execute(
            "SELECT relation, rationale FROM metis_memory_links WHERE (src_id = ? AND dst_id = ?) OR (src_id = ? AND dst_id = ?)",
            (new_id, existing["id"], existing["id"], new_id),
        ).fetchone()
        assert link is not None and link["relation"] == "analogy_to"
        assert any(m["title"] == "Slack Creates Optionality" for m in list_memories(conn, status="active"))
    finally:
        conn.close()
