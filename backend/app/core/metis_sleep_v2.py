"""Mnemosyne v2: 4-Stage Sleep Engine (Hygiene, Pocket Briefs, Nightmares), Playbooks & Vault Mirror."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from .alpha_lock import is_alpha_unlocked_in_context
from .llm_local import call_local_loaded_json
from .metis_db import (
    add_nudge_if_new,
    list_memories,
    list_tasks,
    update_memory,
)
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)
_ET = ZoneInfo("America/New_York")


def _et_now() -> datetime:
    return datetime.now(timezone.utc).astimezone(_ET)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _safe_json(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        v = json.loads(raw)
        return v if isinstance(v, type(fallback)) else fallback
    except Exception:
        return fallback


def _slugify(raw: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (raw or "").strip().lower()).strip("-")
    return s[:48] or "playbook"


# ---------------------------------------------------------------------------
# Stage 1: NREM Memory Hygiene (Dry-Run Diff Proposals)
# ---------------------------------------------------------------------------

def _row_to_hygiene(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "kind": str(r["kind"]),
        "source_ids": _safe_json(r["source_ids_json"], []),
        "proposed_title": str(r["proposed_title"] or ""),
        "proposed_content": str(r["proposed_content"] or ""),
        "proposed_category": str(r["proposed_category"] or ""),
        "reason": str(r["reason"] or ""),
        "status": str(r["status"] or "pending"),
        "created_at": str(r["created_at"]),
        "resolved_at": r["resolved_at"],
    }


def list_hygiene_proposals(
    conn: sqlite3.Connection, *, status: str = "pending", limit: int = 20
) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_hygiene_proposals"):
        return []
    lim = max(1, min(100, int(limit)))
    if status == "all":
        rows = conn.execute(
            "SELECT * FROM metis_hygiene_proposals ORDER BY id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_hygiene_proposals WHERE status = ? ORDER BY id DESC LIMIT ?",
            (status, lim),
        ).fetchall()
    return [_row_to_hygiene(r) for r in rows]


def _stage_hygiene_proposal(
    conn: sqlite3.Connection,
    *,
    kind: str,
    source_ids: List[int],
    proposed_title: str,
    proposed_content: str,
    proposed_category: str,
    reason: str,
) -> Optional[Dict[str, Any]]:
    clean_ids = sorted({int(i) for i in source_ids if int(i) > 0})
    if not clean_ids:
        return None
    ids_json = json.dumps(clean_ids)
    dup = conn.execute(
        "SELECT id FROM metis_hygiene_proposals WHERE kind = ? AND source_ids_json = ? AND status = 'pending' LIMIT 1",
        (kind, ids_json),
    ).fetchone()
    if dup is not None:
        return None
    now_iso = _utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO metis_hygiene_proposals (
            kind, source_ids_json, proposed_title, proposed_content,
            proposed_category, reason, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (
            kind,
            ids_json,
            (proposed_title or "").strip()[:120],
            (proposed_content or "").strip()[:2000],
            (proposed_category or "").strip()[:40],
            (reason or "").strip()[:400],
            now_iso,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_hygiene_proposals WHERE id = ?", (int(cur.lastrowid),)).fetchone()
    return _row_to_hygiene(row) if row else None


def run_memory_hygiene_pass(conn: sqlite3.Connection, *, force: bool = False) -> Dict[str, Any]:
    """Audit active memories for near-duplicates, stale notes, or contradictions (staged as diffs)."""
    if not _table_exists(conn, "metis_hygiene_proposals"):
        return {"ok": False, "created": 0, "proposals": []}
    active = list_memories(conn, status="active", limit=120)
    if len(active) < 2:
        return {"ok": True, "created": 0, "proposals": [], "reason": "Too few memories to audit"}

    if not force:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        recent = conn.execute(
            "SELECT id FROM metis_hygiene_proposals WHERE created_at >= ? LIMIT 1",
            (cutoff,),
        ).fetchone()
        if recent is not None:
            return {"ok": True, "skipped": True, "created": 0, "reason": "Hygiene ran recently"}

    mem_by_id = {int(m["id"]): m for m in active}
    mem_summary = "\n".join(
        f"  #{m['id']} [{m['category']}] {m['title']}: {m['content'][:220]}"
        for m in active[:40]
    )
    prompt = (
        "You are Metis running a weekly NREM Memory Hygiene audit (dry-run — never delete directly).\n"
        "Identify up to 3 genuine opportunities to:\n"
        "- merge near-duplicate memories into one sharper rule/note\n"
        "- resolve a direct contradiction between two memories\n"
        "- expire an obsolete temporary note\n"
        "If the notebook is already clean, return an empty array.\n\n"
        f"ACTIVE MEMORIES:\n{mem_summary}\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "proposals": [\n'
        "    {\n"
        '      "kind": "merge | contradiction | expire",\n'
        '      "source_ids": [1, 2],\n'
        '      "proposed_title": "Merged/updated title",\n'
        '      "proposed_content": "Clean merged/updated content",\n'
        '      "proposed_category": "investing_rule",\n'
        '      "reason": "Brief explanation"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    staged: List[Dict[str, Any]] = []
    used_llm = False
    try:
        parsed, _model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)
        used_llm = True
        for p in (parsed.get("proposals") or [])[:4]:
            if not isinstance(p, dict):
                continue
            kind = str(p.get("kind") or "merge").strip().lower()
            if kind not in ("merge", "contradiction", "expire"):
                kind = "merge"
            raw_ids = [int(x) for x in (p.get("source_ids") or []) if isinstance(x, int) and int(x) in mem_by_id]
            if not raw_ids:
                continue
            res = _stage_hygiene_proposal(
                conn,
                kind=kind,
                source_ids=raw_ids,
                proposed_title=str(p.get("proposed_title") or mem_by_id[raw_ids[0]]["title"]),
                proposed_content=str(p.get("proposed_content") or mem_by_id[raw_ids[0]]["content"]),
                proposed_category=str(p.get("proposed_category") or mem_by_id[raw_ids[0]]["category"]),
                reason=str(p.get("reason") or "Weekly hygiene suggestion"),
            )
            if res is not None:
                staged.append(res)
    except Exception as exc:
        logger.debug("Hygiene LLM fallback used: %s", exc)

    # Deterministic fallback: flag very high-similarity semantic links (>= 0.86)
    if not used_llm and _table_exists(conn, "metis_memory_links"):
        link_rows = conn.execute(
            "SELECT src_id, dst_id, score FROM metis_memory_links WHERE score >= 0.86 ORDER BY score DESC LIMIT 3"
        ).fetchall()
        for lr in link_rows:
            a = mem_by_id.get(int(lr["src_id"]))
            b = mem_by_id.get(int(lr["dst_id"]))
            if not a or not b:
                continue
            res = _stage_hygiene_proposal(
                conn,
                kind="merge",
                source_ids=[a["id"], b["id"]],
                proposed_title=a["title"],
                proposed_content=f"{a['content']}\n\n{b['content']}"[:1800],
                proposed_category=a["category"],
                reason=f"High semantic similarity ({float(lr['score']):.2f}) — review potential duplicate merge.",
            )
            if res is not None:
                staged.append(res)

    return {"ok": True, "created": len(staged), "proposals": staged}


def approve_hygiene_proposal(conn: sqlite3.Connection, proposal_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM metis_hygiene_proposals WHERE id = ? LIMIT 1", (int(proposal_id),)).fetchone()
    if not row:
        return None
    prop = _row_to_hygiene(row)
    src_ids: List[int] = [int(x) for x in (prop.get("source_ids") or [])]
    now_iso = _utc_now_iso()

    if prop["kind"] == "expire":
        for sid in src_ids:
            try:
                update_memory(conn, sid, status="superseded", pinned=False)
            except Exception:
                pass
    elif prop["kind"] in ("merge", "contradiction") and src_ids:
        primary_id = src_ids[0]
        try:
            update_memory(
                conn,
                primary_id,
                title=prop["proposed_title"] or None,
                content=prop["proposed_content"] or None,
                category=prop["proposed_category"] or None,
                status="active",
            )
        except Exception:
            pass
        for sec_id in src_ids[1:]:
            try:
                conn.execute(
                    "UPDATE metis_memories SET status = 'superseded', pinned = 0, valid_to = ?, superseded_by_id = ?, updated_at = ? WHERE id = ?",
                    (now_iso, primary_id, now_iso, sec_id),
                )
            except Exception:
                pass
        conn.commit()

    conn.execute(
        "UPDATE metis_hygiene_proposals SET status = 'approved', resolved_at = ? WHERE id = ?",
        (now_iso, int(proposal_id)),
    )
    conn.commit()
    try:
        from .metis_semantic import rebuild_memory_links

        rebuild_memory_links(conn)
    except Exception:
        pass
    try:
        sync_mnemosyne_vault(conn)
    except Exception:
        pass
    updated = conn.execute("SELECT * FROM metis_hygiene_proposals WHERE id = ?", (int(proposal_id),)).fetchone()
    return _row_to_hygiene(updated) if updated else None


def dismiss_hygiene_proposal(conn: sqlite3.Connection, proposal_id: int) -> Optional[Dict[str, Any]]:
    now_iso = _utc_now_iso()
    cur = conn.execute(
        "UPDATE metis_hygiene_proposals SET status = 'dismissed', resolved_at = ? WHERE id = ?",
        (now_iso, int(proposal_id)),
    )
    conn.commit()
    if cur.rowcount == 0:
        return None
    row = conn.execute("SELECT * FROM metis_hygiene_proposals WHERE id = ?", (int(proposal_id),)).fetchone()
    return _row_to_hygiene(row) if row else None


# ---------------------------------------------------------------------------
# Stage 3: Sleep-Time Compute Pocket Briefs
# ---------------------------------------------------------------------------

def _row_to_brief(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "brief_date": str(r["brief_date"]),
        "target_key": str(r["target_key"]),
        "kind": str(r["kind"]),
        "symbol": str(r["symbol"] or ""),
        "title": str(r["title"]),
        "summary": str(r["summary"]),
        "brief_markdown": str(r["brief_markdown"]),
        "model_used": str(r["model_used"] or ""),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_pocket_briefs(conn: sqlite3.Connection, limit: int = 12) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_pocket_briefs"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_pocket_briefs ORDER BY updated_at DESC, id DESC LIMIT ?",
        (max(1, min(50, int(limit))),),
    ).fetchall()
    alpha_ok = is_alpha_unlocked_in_context()
    return [_row_to_brief(r) for r in rows if alpha_ok or not r["symbol"]]


def format_pocket_briefs_for_prompt(
    conn: sqlite3.Connection,
    user_message: str,
    active_context: Optional[Dict[str, Any]] = None,
) -> str:
    briefs = list_pocket_briefs(conn, limit=10)
    if not briefs:
        return ""
    msg_up = (user_message or "").upper()
    ctx_sym = str((active_context or {}).get("symbol") or "").upper()
    matched = [
        b
        for b in briefs
        if (b["symbol"] and (b["symbol"] == ctx_sym or re.search(rf"\b{re.escape(b['symbol'])}\b", msg_up)))
    ][:2]
    if not matched:
        return ""
    return "\n".join(
        f"  - [{b['brief_date']}] {b['title']}: {b['summary']}\n    {b['brief_markdown'][:500]}"
        for b in matched
    )


def run_sleep_pocket_briefs(conn: sqlite3.Connection, *, force: bool = False) -> Dict[str, Any]:
    """Pre-compute crisp Pocket Briefs for top likely morning targets (earnings <7d, buy zone, due decisions)."""
    if not _table_exists(conn, "metis_pocket_briefs"):
        return {"ok": False, "created": 0, "briefs": []}
    today_et = _et_now().date().isoformat()
    soon_et = (_et_now().date() + timedelta(days=7)).isoformat()

    if not force:
        exists = conn.execute(
            "SELECT id FROM metis_pocket_briefs WHERE brief_date = ? LIMIT 1",
            (today_et,),
        ).fetchone()
        if exists is not None:
            return {"ok": True, "skipped": True, "created": 0, "briefs": list_pocket_briefs(conn, limit=8)}

    targets: List[Dict[str, str]] = []
    if not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT symbol, name, price, composite_score, model_base_target, next_earnings_date
                        FROM stocks
                        WHERE next_earnings_date IS NOT NULL
                          AND SUBSTR(next_earnings_date, 1, 10) >= ?
                          AND SUBSTR(next_earnings_date, 1, 10) <= ?
                        ORDER BY next_earnings_date ASC LIMIT 2
                        """,
                        (today_et, soon_et),
                    ).fetchall()
                    for r in rows:
                        st_pt = None
                        try:
                            from ..apps.stocks.price_target import _peek_cached_wall_street_details
                            st_pt = _peek_cached_wall_street_details(str(r["symbol"])).get("target_mean")
                        except Exception:
                            pass
                        targets.append(
                            {
                                "target_key": f"earnings:{r['symbol']}",
                                "kind": "earnings",
                                "symbol": str(r["symbol"]).upper(),
                                "title": f"{r['symbol']} Earnings Prep ({str(r['next_earnings_date'])[:10]})",
                                "context": f"{r['name']} spot={r['price']}, score={r['composite_score']}, street_pt={st_pt}, model_pt={r['model_base_target']}",
                            }
                        )
                if _table_exists(aconn, "prebuy_items") and _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT p.symbol, p.stage, p.target_entry, s.price, s.composite_score, s.model_base_target
                        FROM prebuy_items p
                        JOIN stocks s ON s.symbol = p.symbol
                        WHERE p.target_entry IS NOT NULL AND p.target_entry > 0 AND s.price IS NOT NULL
                          AND s.price <= p.target_entry * 1.03
                        ORDER BY (s.price / p.target_entry) ASC LIMIT 2
                        """
                    ).fetchall()
                    for r in rows:
                        key = f"buyzone:{r['symbol']}"
                        if any(t["target_key"] == key for t in targets):
                            continue
                        st_pt = None
                        try:
                            from ..apps.stocks.price_target import _peek_cached_wall_street_details
                            st_pt = _peek_cached_wall_street_details(str(r["symbol"])).get("target_mean")
                        except Exception:
                            pass
                        targets.append(
                            {
                                "target_key": key,
                                "kind": "buyzone",
                                "symbol": str(r["symbol"]).upper(),
                                "title": f"{r['symbol']} Near Buy Zone (${float(r['price']):.2f} vs ${float(r['target_entry']):.2f})",
                                "context": f"Stage={r['stage']}, score={r['composite_score']}, model_pt={r['model_base_target']}, street_pt={st_pt}",
                            }
                        )
        except Exception:
            pass

    if _table_exists(conn, "metis_decisions"):
        from .metis_mnemosyne import list_decisions

        for d in [x for x in list_decisions(conn, status="open", limit=20) if x.get("is_due")][:2]:
            targets.append(
                {
                    "target_key": f"decision:{d['id']}",
                    "kind": "decision",
                    "symbol": str(d.get("symbol") or ""),
                    "title": f"Decision Check: {d['title'][:60]}",
                    "context": f"Entry={d.get('entry_price')}, current={d.get('current_price')}, target={d.get('target_price')}, rationale={d.get('rationale','')[:200]}",
                }
            )

    created_briefs: List[Dict[str, Any]] = []
    now_iso = _utc_now_iso()
    for t in targets[:4]:
        summary = f"Pre-computed briefing for {t['title']}."
        brief_md = f"- **Context:** {t['context']}\n- **Check:** Validate thesis, invalidation price, and saved rules before acting."
        model_used = "deterministic"
        try:
            prompt = (
                f"Compile a super crisp Sleep-Time Pocket Brief for David so tomorrow morning's question is already answered.\n"
                f"TODAY: {today_et}\n"
                f"TARGET: {t['title']}\nCONTEXT: {t['context']}\n"
                "Use exact dates or accurate day counts relative to TODAY (never say 'tomorrow' unless the date is literally 1 day after TODAY).\n\n"
                "Return strict JSON: {\"summary\": \"1 crisp sentence\", \"brief_markdown\": \"3 tight bullet points (Setup, Key Risk, Next Move)\"}"
            )
            parsed, used = call_local_loaded_json(conn, prompt, temperature=0.25, timeout=60)
            if isinstance(parsed, dict) and parsed.get("summary"):
                summary = str(parsed["summary"]).strip()[:300]
                brief_md = str(parsed.get("brief_markdown") or brief_md).strip()[:2000]
                model_used = used
        except Exception:
            pass

        conn.execute(
            """
            INSERT INTO metis_pocket_briefs (
                brief_date, target_key, kind, symbol, title, summary, brief_markdown, model_used, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(target_key) DO UPDATE SET
                brief_date = excluded.brief_date,
                title = excluded.title,
                summary = excluded.summary,
                brief_markdown = excluded.brief_markdown,
                model_used = excluded.model_used,
                updated_at = excluded.updated_at
            """,
            (today_et, t["target_key"], t["kind"], t["symbol"], t["title"], summary, brief_md, model_used, now_iso, now_iso),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM metis_pocket_briefs WHERE target_key = ?", (t["target_key"],)).fetchone()
        if row:
            created_briefs.append(_row_to_brief(row))

    return {"ok": True, "created": len(created_briefs), "briefs": created_briefs}


# ---------------------------------------------------------------------------
# Stage 4: Weekly Adversarial Nightmare Stress-Test
# ---------------------------------------------------------------------------

def _row_to_nightmare(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "run_date": str(r["run_date"]),
        "title": str(r["title"]),
        "shock_scenario": str(r["shock_scenario"]),
        "vulnerabilities": _safe_json(r["vulnerabilities_json"], []),
        "broken_rules": _safe_json(r["broken_rules_json"], []),
        "mitigations": _safe_json(r["mitigations_json"], []),
        "debate_topic": str(r["debate_topic"] or ""),
        "model_used": str(r["model_used"] or ""),
        "created_at": str(r["created_at"]),
    }


def list_nightmares(conn: sqlite3.Connection, limit: int = 10) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_nightmares"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_nightmares ORDER BY id DESC LIMIT ?",
        (max(1, min(30, int(limit))),),
    ).fetchall()
    return [_row_to_nightmare(r) for r in rows]


def delete_nightmare(conn: sqlite3.Connection, nightmare_id: int) -> bool:
    if not _table_exists(conn, "metis_nightmares"):
        return False
    cur = conn.execute("DELETE FROM metis_nightmares WHERE id = ?", (int(nightmare_id),))
    conn.commit()
    return cur.rowcount > 0


def run_adversarial_nightmare(conn: sqlite3.Connection, *, force: bool = False) -> Dict[str, Any]:
    """Run an adversarial failure-mode stress test against live holdings, rules & geopolitics."""
    if not _table_exists(conn, "metis_nightmares"):
        return {"ok": False}
    today_et = _et_now().date().isoformat()
    if not force:
        cutoff = (_et_now().date() - timedelta(days=5)).isoformat()
        recent = conn.execute(
            "SELECT id FROM metis_nightmares WHERE run_date >= ? LIMIT 1",
            (cutoff,),
        ).fetchone()
        if recent is not None:
            return {"ok": True, "skipped": True, "reason": "Nightmare already ran this week"}

    rules = [
        f"- {m['title']}: {m['content'][:160]}"
        for m in list_memories(conn, status="active", limit=30)
        if m["category"] in ("investing_rule", "analysis_rule", "retirement")
    ][:8]
    holdings_txt = "No holdings available"
    if not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "portfolio_holdings") and _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT h.symbol, h.shares, h.sleeve, s.sector, s.price
                        FROM portfolio_holdings h
                        LEFT JOIN stocks s ON s.symbol = h.symbol
                        WHERE h.shares > 0 LIMIT 20
                        """
                    ).fetchall()
                    if rows:
                        holdings_txt = ", ".join(
                            f"{r['symbol']} ({r['sector'] or 'n/a'}, {r['sleeve']})" for r in rows
                        )
        except Exception:
            pass

    prompt = (
        "You are Metis running a weekly Adversarial Nightmare stress-test (inspired by llm-sleep).\n"
        "Construct ONE plausible, correlated downside shock that breaks the user's current assumptions/rules.\n\n"
        f"HOLDINGS: {holdings_txt}\n\n"
        f"SAVED RULES:\n" + ("\n".join(rules) if rules else "- (none)") + "\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "title": "Short stress-test headline (<=65 chars)",\n'
        '  "shock_scenario": "2-3 sentences describing the plausible correlated shock.",\n'
        '  "vulnerabilities": [{"target": "Sector/Ticker/System", "impact": "Why it hurts"}],\n'
        '  "broken_rules": ["Which saved rule gets stressed or breaks first"],\n'
        '  "mitigations": ["2-3 concrete pre-emptive checks or hedges"],\n'
        '  "debate_topic": "Sharp topic to bring to the Debate Desk"\n'
        "}"
    )

    title = f"Stress Test — {today_et}"
    shock = "A sharp 100 bps rates spike paired with an AI capex digestion pause hits growth multiples and correlated tech holdings simultaneously."
    vulns = [{"target": "High-multiple growth & AI sleeve", "impact": "Duration compression amplifies drawdowns even if earnings beat."}]
    broken = ["Core 'never sell' conviction tested during a 25% multiple reset."]
    mitigations = ["Confirm opportunistic cash buffer size before earnings week.", "Audit invalidation levels on top 3 positions."]
    debate_topic = "Does our barbell cash buffer survive a correlated rates + AI capex shock?"
    model_used = "deterministic"

    try:
        parsed, used = call_local_loaded_json(conn, prompt, temperature=0.65, timeout=90)
        if isinstance(parsed, dict) and parsed.get("shock_scenario"):
            title = str(parsed.get("title") or title).strip()[:120]
            shock = str(parsed.get("shock_scenario") or shock).strip()[:1000]
            if isinstance(parsed.get("vulnerabilities"), list) and parsed["vulnerabilities"]:
                vulns = parsed["vulnerabilities"][:4]
            if isinstance(parsed.get("broken_rules"), list) and parsed["broken_rules"]:
                broken = [str(x).strip()[:240] for x in parsed["broken_rules"][:4] if str(x).strip()]
            if isinstance(parsed.get("mitigations"), list) and parsed["mitigations"]:
                mitigations = [str(x).strip()[:240] for x in parsed["mitigations"][:4] if str(x).strip()]
            debate_topic = str(parsed.get("debate_topic") or title).strip()[:160]
            model_used = used
    except Exception as exc:
        logger.debug("Nightmare LLM fallback used: %s", exc)

    now_iso = _utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO metis_nightmares (
            run_date, title, shock_scenario, vulnerabilities_json, broken_rules_json,
            mitigations_json, debate_topic, model_used, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (today_et, title, shock, json.dumps(vulns), json.dumps(broken), json.dumps(mitigations), debate_topic, model_used, now_iso),
    )
    conn.commit()
    nid = int(cur.lastrowid)
    row = conn.execute("SELECT * FROM metis_nightmares WHERE id = ?", (nid,)).fetchone()
    nightmare = _row_to_nightmare(row) if row else {}

    try:
        add_nudge_if_new(
            conn,
            dedup_key=f"mnemosyne_nightmare:{today_et}:{nid}",
            category="mnemosyne_nightmare",
            severity="warning",
            title=f"Weekly Nightmare: {title}"[:155],
            body=shock[:600],
            action_hash="#/metis?tab=memory&sub=dreams",
            delivered_channels="ui",
        )
    except Exception:
        pass
    return {"ok": True, "skipped": False, "nightmare": nightmare}


# ---------------------------------------------------------------------------
# Procedural Memory: Editable Metis Playbooks
# ---------------------------------------------------------------------------

_STARTER_PLAYBOOKS: tuple[Dict[str, str], ...] = (
    {
        "slug": "earnings-prep",
        "name": "Earnings Prep Checklist",
        "description": "Target Lock vs Street, insider flow, forensic EPS check & invalidation price.",
        "engine": "local",
        "steps_markdown": (
            "1. Compare current spot, Target Lock Base PT, and Street consensus.\n"
            "2. Check recent Form 4 insider activity and Congress/13F alt-data.\n"
            "3. Run forensic EPS check (non-cash items, margins, guidance bar).\n"
            "4. List 2 bull catalysts, 2 bear risks, and an explicit invalidation price."
        ),
    },
    {
        "slug": "antechamber-audit",
        "name": "Antechamber Buy-Zone Audit",
        "description": "Rank staged setups vs Buy Zone, check Foreign Stock Exclusion & swap caps.",
        "engine": "local",
        "steps_markdown": (
            "1. Review staged Antechamber names closest to their target entry.\n"
            "2. Flag any Foreign Stock Exclusion conflicts or chasing >3% above entry.\n"
            "3. Identify One-In / One-Out swap candidates if holdings cap is full.\n"
            "4. Recommend top 2 actionable alerts for the coming week."
        ),
    },
    {
        "slug": "weekly-review",
        "name": "Weekly Colleague Review",
        "description": "Synthesize last 7 Daily Episodes, due Decisions, open todos & suite pulse.",
        "engine": "local",
        "steps_markdown": (
            "1. Summarize key themes from the last 7 Daily Episodes.\n"
            "2. Highlight any overdue/due Decision Cards with live price moves.\n"
            "3. Flag stale open todos and pick top 3 priorities for next week.\n"
            "4. Note any Atlas (AdGuard/Scraper) or CogWorks study backlogs."
        ),
    },
)


def _row_to_playbook(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "slug": str(r["slug"]),
        "name": str(r["name"]),
        "description": str(r["description"] or ""),
        "steps_markdown": str(r["steps_markdown"]),
        "engine": str(r["engine"] or "local"),
        "run_count": int(r["run_count"] or 0),
        "last_run_at": r["last_run_at"],
        "upvotes": int(r["upvotes"] or 0),
        "downvotes": int(r["downvotes"] or 0),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def ensure_default_playbooks(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "metis_playbooks"):
        return
    cnt = int(conn.execute("SELECT COUNT(*) FROM metis_playbooks").fetchone()[0])
    if cnt > 0:
        return
    now_iso = _utc_now_iso()
    for pb in _STARTER_PLAYBOOKS:
        conn.execute(
            """
            INSERT OR IGNORE INTO metis_playbooks (slug, name, description, steps_markdown, engine, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (pb["slug"], pb["name"], pb["description"], pb["steps_markdown"], pb["engine"], now_iso, now_iso),
        )
    conn.commit()


def list_playbooks(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    ensure_default_playbooks(conn)
    if not _table_exists(conn, "metis_playbooks"):
        return []
    rows = conn.execute("SELECT * FROM metis_playbooks ORDER BY run_count DESC, id ASC").fetchall()
    return [_row_to_playbook(r) for r in rows]


def create_playbook(
    conn: sqlite3.Connection,
    *,
    name: str,
    steps_markdown: str,
    description: str = "",
    slug: str = "",
    engine: str = "local",
) -> Dict[str, Any]:
    clean_name = (name or "").strip()[:100]
    clean_steps = (steps_markdown or "").strip()[:4000]
    if not clean_name or not clean_steps:
        raise ValueError("Playbook name and steps are required.")
    clean_slug = _slugify(slug or clean_name)
    norm_engine = "gemini" if str(engine or "local").strip().lower() == "gemini" else "local"
    now_iso = _utc_now_iso()
    conn.execute(
        """
        INSERT INTO metis_playbooks (slug, name, description, steps_markdown, engine, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (clean_slug, clean_name, (description or "").strip()[:240], clean_steps, norm_engine, now_iso, now_iso),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_playbooks WHERE slug = ?", (clean_slug,)).fetchone()
    return _row_to_playbook(row) if row else {}


def update_playbook(
    conn: sqlite3.Connection,
    playbook_id: int,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    steps_markdown: Optional[str] = None,
    engine: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM metis_playbooks WHERE id = ?", (int(playbook_id),)).fetchone()
    if not row:
        return None
    next_name = (name.strip()[:100] if name is not None else row["name"]) or row["name"]
    next_desc = description.strip()[:240] if description is not None else row["description"]
    next_steps = (steps_markdown.strip()[:4000] if steps_markdown is not None else row["steps_markdown"]) or row["steps_markdown"]
    next_eng = ("gemini" if engine.strip().lower() == "gemini" else "local") if engine is not None else row["engine"]
    conn.execute(
        "UPDATE metis_playbooks SET name = ?, description = ?, steps_markdown = ?, engine = ?, updated_at = ? WHERE id = ?",
        (next_name, next_desc, next_steps, next_eng, _utc_now_iso(), int(playbook_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_playbooks WHERE id = ?", (int(playbook_id),)).fetchone()
    return _row_to_playbook(updated) if updated else None


def delete_playbook(conn: sqlite3.Connection, playbook_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_playbooks WHERE id = ?", (int(playbook_id),))
    conn.commit()
    return cur.rowcount > 0


def vote_playbook(conn: sqlite3.Connection, playbook_id: int, direction: str) -> Optional[Dict[str, Any]]:
    col = "upvotes" if direction == "up" else "downvotes"
    cur = conn.execute(
        f"UPDATE metis_playbooks SET {col} = COALESCE({col}, 0) + 1, updated_at = ? WHERE id = ?",
        (_utc_now_iso(), int(playbook_id)),
    )
    conn.commit()
    if cur.rowcount == 0:
        return None
    row = conn.execute("SELECT * FROM metis_playbooks WHERE id = ?", (int(playbook_id),)).fetchone()
    return _row_to_playbook(row) if row else None


def run_playbook(
    conn: sqlite3.Connection,
    slug: str,
    *,
    target: str = "",
    engine: Optional[str] = None,
    source_channel: str = "studio",
    auto_start: bool = True,
) -> Dict[str, Any]:
    ensure_default_playbooks(conn)
    clean_slug = _slugify(slug)
    row = conn.execute("SELECT * FROM metis_playbooks WHERE slug = ? LIMIT 1", (clean_slug,)).fetchone()
    if not row:
        raise ValueError(f"Playbook '{slug}' not found.")
    pb = _row_to_playbook(row)
    clean_target = (target or "").strip()
    eff_engine = engine if engine in ("local", "gemini") else pb["engine"]
    prompt = (
        f"PLAYBOOK: {pb['name']}\n"
        + (f"TARGET: {clean_target}\n\n" if clean_target else "\n")
        + f"STEPS:\n{pb['steps_markdown']}"
    )
    from .metis_mnemosyne import create_handoff

    ho_title = f"{pb['name']}" + (f": {clean_target}" if clean_target else "")
    handoff = create_handoff(
        conn,
        prompt=prompt,
        title=ho_title[:120],
        engine=eff_engine,
        source_channel=source_channel,
        auto_start=auto_start,
    )
    conn.execute(
        "UPDATE metis_playbooks SET run_count = COALESCE(run_count, 0) + 1, last_run_at = ?, updated_at = ? WHERE id = ?",
        (_utc_now_iso(), _utc_now_iso(), pb["id"]),
    )
    conn.commit()
    return {"ok": True, "playbook": pb, "handoff": handoff}


# ---------------------------------------------------------------------------
# Human-Editable Markdown Vault Mirror (~/mnemosyne-vault)
# ---------------------------------------------------------------------------

def get_vault_dir() -> Path:
    raw = os.environ.get("MNEMOSYNE_VAULT_DIR", "").strip()
    return Path(raw).expanduser() if raw else (Path.home() / "mnemosyne-vault")


def sync_mnemosyne_vault(conn: sqlite3.Connection, *, vault_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Mirror Mnemosyne memories, episodes, decisions, playbooks, briefs, dreams & nightmares to Markdown."""
    root = (vault_dir or get_vault_dir()).expanduser()
    written = 0
    synced_at = _utc_now_iso()
    try:
        for sub in ("memories", "zettel", "mocs", "episodes", "decisions", "playbooks", "briefs", "dreams", "nightmares"):
            (root / sub).mkdir(parents=True, exist_ok=True)

        # Clean stale zettel/ & mocs/ notes so superseded memories drop out cleanly
        for stale_dir in (root / "zettel", root / "mocs"):
            for old_md in stale_dir.glob("*.md"):
                try:
                    old_md.unlink()
                except Exception:
                    pass

        # Memories grouped by category (including superseded history)
        by_cat: Dict[str, List[Dict[str, Any]]] = {}
        all_mems = list_memories(conn, status="all", limit=500)
        for m in all_mems:
            by_cat.setdefault(str(m["category"] or "note"), []).append(m)
        for cat, items in by_cat.items():
            lines = [f"# Memories — {cat}", f"> Synced: {synced_at}", ""]
            for m in items:
                status_tag = f" [{m['status']}]" if m["status"] != "active" else ""
                v_span = f"valid_from: {m.get('valid_from') or m['created_at']}"
                if m.get("valid_to"):
                    v_span += f" | valid_to: {m['valid_to']}"
                lines.append(f"## #{m['id']} {m['title']}{status_tag}")
                lines.append(f"*{v_span} · importance: {m['importance']}*")
                lines.append("")
                lines.append(m["content"])
                lines.append("")
            (root / "memories" / f"{_slugify(cat)}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Episodes
        from .metis_mnemosyne import list_decisions, list_dreams, list_episodes

        for ep in list_episodes(conn, limit=30):
            lines = [
                f"# {ep['episode_date']} — {ep['title']}",
                f"> Model: {ep.get('source_model') or 'n/a'}",
                "",
                ep["narrative"],
                "",
            ]
            if ep.get("highlights"):
                lines.append("## Highlights")
                lines.extend(f"- {h}" for h in ep["highlights"])
                lines.append("")
            if ep.get("carry_forward"):
                lines.append("## Carry Forward")
                lines.extend(f"- {c}" for c in ep["carry_forward"])
                lines.append("")
            (root / "episodes" / f"{ep['episode_date']}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Decisions
        decs = list_decisions(conn, status="all", limit=100)
        for bucket_name, subset in (
            ("open", [d for d in decs if d["status"] == "open"]),
            ("resolved", [d for d in decs if d["status"] != "open"]),
        ):
            lines = [f"# Decisions ({bucket_name.title()})", f"> Synced: {synced_at}", ""]
            for d in subset:
                px = f" ({d['symbol']} ${d.get('entry_price')} → ${d.get('current_price')})" if d.get("symbol") else ""
                lines.append(f"## #{d['id']} {d['title']}{px}")
                lines.append(f"*source: {d['source']} · review: {d['review_at']} · status: {d['status']}*")
                if d.get("rationale"):
                    lines.append(f"\n{d['rationale']}")
                lines.append("")
            (root / "decisions" / f"{bucket_name}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Playbooks
        for pb in list_playbooks(conn):
            lines = [
                f"# {pb['name']} (`/{pb['slug']}`)",
                f"> {pb['description']}",
                f"> Engine: {pb['engine']} · Runs: {pb['run_count']}",
                "",
                pb["steps_markdown"],
                "",
            ]
            (root / "playbooks" / f"{pb['slug']}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Pocket Briefs
        for b in list_pocket_briefs(conn, limit=20):
            fname = f"{b['brief_date']}-{_slugify(b['target_key'])}.md"
            lines = [f"# {b['title']}", f"> {b['summary']}", "", b["brief_markdown"], ""]
            (root / "briefs" / fname).write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Dreams
        for dr in list_dreams(conn, limit=20):
            lines = [f"# {dr['dream_date']} — {dr['title']}", f"> temp: {dr['temperature']}", ""]
            for c in dr.get("connections") or []:
                lines.append(f"## {c.get('title')}")
                lines.append(str(c.get("insight") or ""))
                if c.get("angle"):
                    lines.append(f"\n*Probe:* {c['angle']}")
                lines.append("")
            (root / "dreams" / f"{dr['dream_date']}-{dr['id']}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Nightmares
        for nm in list_nightmares(conn, limit=12):
            lines = [f"# {nm['run_date']} — {nm['title']}", "", nm["shock_scenario"], ""]
            if nm.get("broken_rules"):
                lines.append("## Rules Stressed")
                lines.extend(f"- {r}" for r in nm["broken_rules"])
                lines.append("")
            if nm.get("mitigations"):
                lines.append("## Mitigations")
                lines.extend(f"- {m}" for m in nm["mitigations"])
                lines.append("")
            (root / "nightmares" / f"{nm['run_date']}-{nm['id']}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Obsidian Zettel slips with [[wikilinks]] & Auto-MOCs
        active_mems = [m for m in all_mems if m.get("status") == "active"]
        active_by_id: Dict[int, Dict[str, Any]] = {int(m["id"]): m for m in active_mems}
        zettel_stem: Dict[int, str] = {
            int(m["id"]): f"z-{int(m['id'])}-{_slugify(str(m.get('title') or 'note'))}"
            for m in active_mems
        }
        adj: Dict[int, List[Dict[str, Any]]] = {int(m["id"]): [] for m in active_mems}
        if _table_exists(conn, "metis_memory_links"):
            link_cols = {r["name"] for r in conn.execute("PRAGMA table_info(metis_memory_links)").fetchall()}
            if "rationale" in link_cols:
                lrows = conn.execute(
                    "SELECT src_id, dst_id, score, relation, rationale FROM metis_memory_links ORDER BY score DESC"
                ).fetchall()
            else:
                lrows = conn.execute(
                    "SELECT src_id, dst_id, score, relation, '' AS rationale FROM metis_memory_links ORDER BY score DESC"
                ).fetchall()
            for lr in lrows:
                s_id, d_id = int(lr["src_id"]), int(lr["dst_id"])
                if s_id not in active_by_id or d_id not in active_by_id:
                    continue
                edge_info_d = {
                    "other_id": d_id,
                    "score": float(lr["score"] or 0.0),
                    "relation": str(lr["relation"] or "semantic"),
                    "rationale": str(lr["rationale"] or ""),
                }
                edge_info_s = {
                    "other_id": s_id,
                    "score": float(lr["score"] or 0.0),
                    "relation": str(lr["relation"] or "semantic"),
                    "rationale": str(lr["rationale"] or ""),
                }
                adj[s_id].append(edge_info_d)
                adj[d_id].append(edge_info_s)

        for m in active_mems:
            mid = int(m["id"])
            tags_raw = str(m.get("entity_tags") or "").strip()
            tags_list = [t.strip() for t in tags_raw.split(",") if t.strip()]
            lines = [
                "---",
                f"id: {mid}",
                f"category: {m['category']}",
                f"importance: {m['importance']}",
                f"valid_from: {m.get('valid_from') or m['created_at']}",
                f"tags: [{', '.join(tags_list)}]",
                "---",
                "",
                f"# {m['title']}",
                "",
                m["content"],
                "",
            ]
            neighbors = sorted(adj.get(mid, []), key=lambda x: x["score"], reverse=True)
            if neighbors:
                lines.append("## Connected Zettels")
                for nb in neighbors:
                    oid = nb["other_id"]
                    otitle = str(active_by_id[oid]["title"]).replace("|", "/")
                    rat_suffix = f" — {nb['rationale']}" if nb["rationale"] else ""
                    lines.append(
                        f"- **[{nb['relation']}]** [[{zettel_stem[oid]}|{otitle}]] ({nb['score']:.2f}){rat_suffix}"
                    )
                lines.append("")
            (root / "zettel" / f"{zettel_stem[mid]}.md").write_text("\n".join(lines), encoding="utf-8")
            written += 1

        # Auto-MOCs: connected components of >= 4 active memories (edges score >= 0.62)
        visited_moc: set[int] = set()
        moc_idx = 0
        for m in active_mems:
            start_id = int(m["id"])
            if start_id in visited_moc:
                continue
            comp: List[int] = []
            stack = [start_id]
            visited_moc.add(start_id)
            while stack:
                cur_id = stack.pop()
                comp.append(cur_id)
                for nb in adj.get(cur_id, []):
                    if nb["score"] >= 0.62 and nb["other_id"] not in visited_moc:
                        visited_moc.add(nb["other_id"])
                        stack.append(nb["other_id"])
            if len(comp) >= 4:
                moc_idx += 1
                cat_counts: Dict[str, int] = {}
                for cid in comp:
                    cat = str(active_by_id[cid]["category"] or "note")
                    cat_counts[cat] = cat_counts.get(cat, 0) + 1
                top_cats = sorted(cat_counts.items(), key=lambda x: x[1], reverse=True)
                moc_label = f"Cluster {moc_idx}: " + " & ".join(c.replace("_", " ").title() for c, _ in top_cats[:2])
                moc_lines = [
                    f"# MOC — {moc_label}",
                    f"> Auto-generated Map of Content ({len(comp)} linked zettels · Synced: {synced_at})",
                    "",
                    "## Member Zettels",
                ]
                for cid in sorted(comp):
                    ctitle = str(active_by_id[cid]["title"]).replace("|", "/")
                    moc_lines.append(f"- [[{zettel_stem[cid]}|{ctitle}]] *({active_by_id[cid]['category']})*")
                moc_lines.append("")
                (root / "mocs" / f"moc-{moc_idx}-{_slugify(top_cats[0][0])}.md").write_text("\n".join(moc_lines), encoding="utf-8")
                written += 1

        # Index README
        readme = (
            "# Mnemosyne Vault\n\n"
            f"Last synced: `{synced_at}`\n\n"
            "Human-readable Markdown mirror of Metis's Mnemosyne Engine (`memories/`, `zettel/`, `mocs/`, `episodes/`, "
            "`decisions/`, `playbooks/`, `briefs/`, `dreams/`, `nightmares/`).\n\n"
            "Open this folder as an **Obsidian Vault** to explore typed `[[wikilinks]]` and auto-generated **MOCs**.\n"
        )
        (root / "README.md").write_text(readme, encoding="utf-8")
        written += 1
        return {"ok": True, "vault_dir": str(root), "files_written": written, "synced_at": synced_at}
    except Exception as exc:
        logger.warning("Vault sync failed: %s", exc)
        return {"ok": False, "vault_dir": str(root), "files_written": written, "error": str(exc)[:200]}
