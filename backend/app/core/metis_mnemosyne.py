"""The Mnemosyne Engine: Episodic Memory, Unified 6 PM Closeout, Async Handoffs & Grounded Dreaming.

Lives strictly inside Credenza's Metis engine and uses local Ollama (gemma4:26b)
by default with zero GPU swaps, deterministic fallbacks, and optional Gemini
Cloud synthesis per async handoff.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import requests

from .alpha_lock import is_alpha_unlocked_in_context
from .llm import background_local_llm_scope, call_gemini_cloud_only_json, resolve_gemini_api_key
from .llm_local import call_local_loaded_json
from .metis_db import (
    add_nudge_if_new,
    get_metis_config,
    list_memories,
    list_tasks,
)
from .metis_memory import consolidate_metis_memories, retrieve_relevant_memories
from .metis_telegram import send_telegram_push
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

_ET = ZoneInfo("America/New_York")
_SCRAPER_SEARCH_URL = os.environ.get("ATLAS_SCRAPER_URL", "http://127.0.0.1:8004").rstrip("/") + "/v1/search"
_TICKER_RE = re.compile(r"\b[A-Z]{2,5}\b")
_TICKER_STOPWORDS = {
    "AI", "AM", "AN", "AND", "API", "ARE", "AS", "AT", "BE", "BUT", "BY", "CEO",
    "CFO", "CPI", "DB", "DIY", "DNS", "DO", "ECB", "EPS", "ET", "ETF", "EV", "FAQ",
    "FCF", "FED", "FOR", "FROM", "FX", "GDP", "GET", "GO", "GPU", "HAS", "HAVE",
    "HER", "HIM", "HIS", "HOW", "HTTP", "HTTPS", "IF", "IN", "INTO", "IPO", "IRS",
    "IS", "IT", "ITS", "JSON", "LAN", "LLM", "MAY", "ME", "MEMO", "MY", "NEW",
    "NO", "NOT", "NOW", "OF", "OFF", "OK", "ON", "ONE", "OR", "OS", "OSINT", "OUT",
    "OUR", "OWN", "PE", "PM", "PT", "PTS", "QQQ", "RE", "ROI", "RSS", "SEC", "SEE",
    "SO", "SQL", "SPY", "SSH", "TCP", "THE", "THIS", "TO", "TOP", "TV", "UI", "UP",
    "US", "USA", "USD", "UTC", "VIX", "VS", "WAN", "WAS", "WE", "WHAT", "WHEN",
    "WHO", "WHY", "WILL", "WITH", "YOU", "YOUR", "YOY", "YTD",
}


def _et_now() -> datetime:
    return datetime.now(timezone.utc).astimezone(_ET)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_json_loads(raw: Any, fallback: Any) -> Any:
    if isinstance(raw, (list, dict)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(fallback)) else fallback
    except Exception:
        return fallback


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (name,),
    ).fetchone()
    return row is not None


def _get_conn_db_path(conn: sqlite3.Connection) -> Optional[str]:
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
        for r in rows:
            if r[1] == "main" and r[2]:
                return str(r[2])
    except Exception:
        pass
    return None


def _row_to_episode(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "episode_date": str(row["episode_date"]),
        "title": str(row["title"]),
        "narrative": str(row["narrative"]),
        "highlights": _safe_json_loads(row["highlights_json"], []),
        "carry_forward": _safe_json_loads(row["carry_forward_json"], []),
        "pick_summary": _safe_json_loads(row["pick_summary_json"], {}),
        "stats": _safe_json_loads(row["stats_json"], {}),
        "source_model": str(row["source_model"] or ""),
        "delivered_telegram": bool(row["delivered_telegram"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _row_to_handoff(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "prompt": str(row["prompt"]),
        "engine": str(row["engine"] or "local"),
        "status": str(row["status"] or "queued"),
        "memo_markdown": str(row["memo_markdown"] or ""),
        "summary": str(row["summary"] or ""),
        "sources": _safe_json_loads(row["sources_json"], []),
        "suggested_actions": _safe_json_loads(row["suggested_actions_json"], []),
        "model_used": str(row["model_used"] or ""),
        "error_text": str(row["error_text"] or ""),
        "source_channel": str(row["source_channel"] or "studio"),
        "created_at": str(row["created_at"]),
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
    }


def _row_to_dream(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "dream_date": str(row["dream_date"]),
        "title": str(row["title"]),
        "temperature": float(row["temperature"] or 1.05),
        "connections": _safe_json_loads(row["connections_json"], []),
        "sampled_inputs": _safe_json_loads(row["sampled_inputs_json"], []),
        "model_used": str(row["model_used"] or ""),
        "created_at": str(row["created_at"]),
    }


# ---------------------------------------------------------------------------
# 1. Episodic Memory & Unified 6 PM ET Closeout
# ---------------------------------------------------------------------------

def list_episodes(conn: sqlite3.Connection, limit: int = 14) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_episodes"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_episodes ORDER BY episode_date DESC LIMIT ?",
        (max(1, min(90, int(limit))),),
    ).fetchall()
    return [_row_to_episode(r) for r in rows]


def get_episode_by_date(conn: sqlite3.Connection, episode_date: str) -> Optional[Dict[str, Any]]:
    if not _table_exists(conn, "metis_episodes"):
        return None
    row = conn.execute(
        "SELECT * FROM metis_episodes WHERE episode_date = ? LIMIT 1",
        (episode_date,),
    ).fetchone()
    return _row_to_episode(row) if row else None


def format_recent_episodes_for_prompt(conn: sqlite3.Connection, days: int = 7) -> str:
    if not _table_exists(conn, "metis_episodes"):
        return ""
    cutoff = (_et_now().date() - timedelta(days=max(1, int(days)))).isoformat()
    rows = conn.execute(
        "SELECT * FROM metis_episodes WHERE episode_date >= ? ORDER BY episode_date DESC LIMIT ?",
        (cutoff, max(1, min(14, int(days)))),
    ).fetchall()
    if not rows:
        return ""
    lines: List[str] = []
    for r in rows:
        ep = _row_to_episode(r)
        cf = "; ".join(str(x).strip() for x in (ep.get("carry_forward") or [])[:3] if str(x).strip())
        nar = ep["narrative"].replace("\n", " ").strip()[:240]
        line = f"  - {ep['episode_date']} — {ep['title']}: {nar}"
        if cf:
            line += f" | Carry-forward: {cf}"
        lines.append(line)
    return "\n".join(lines)


def _et_day_bounds_utc_iso(day_date) -> tuple[str, str]:
    start_et = datetime(day_date.year, day_date.month, day_date.day, 0, 0, 0, tzinfo=_ET)
    end_et = start_et + timedelta(days=1)
    return start_et.astimezone(timezone.utc).isoformat(), end_et.astimezone(timezone.utc).isoformat()


def _extract_pick_summary(
    conn: sqlite3.Connection,
    today_str: str,
    pick_session: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    raw: Optional[Dict[str, Any]] = pick_session if isinstance(pick_session, dict) else None
    if raw is None and not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "metis_portfolio_sessions"):
                    row = aconn.execute(
                        "SELECT * FROM metis_portfolio_sessions WHERE trade_date = ? ORDER BY id DESC LIMIT 1",
                        (today_str,),
                    ).fetchone()
                    if row is not None:
                        raw = dict(row)
        except Exception:
            pass
    if not raw:
        return {}
    return {
        "trade_date": str(raw.get("trade_date") or today_str),
        "rising_star": str(raw.get("rising_star_symbol") or "").strip(),
        "floundering": str(raw.get("floundering_symbol") or "").strip(),
        "journal_entry": str(raw.get("journal_entry") or "").strip()[:400],
    }


def run_evening_closeout(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    pick_session: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build or update today's Daily Episode (combining chats, debates, todos & 6 PM pick)."""
    now_et = _et_now()
    today_str = now_et.date().isoformat()
    existing = get_episode_by_date(conn, today_str)
    if existing and not force:
        return {"ok": True, "skipped": True, "reason": "Already created for today", "episode": existing}

    start_utc, end_utc = _et_day_bounds_utc_iso(now_et.date())
    date_prefix = today_str

    # 1. Opportunistic memory consolidation so notebook updates are captured
    mem_consolidate_summary = ""
    try:
        cons = consolidate_metis_memories(conn, force=False)
        mem_consolidate_summary = str(cons.get("summary") or "")
    except Exception:
        pass

    # 2. Today's chats
    msg_snippets: List[str] = []
    msg_count = 0
    if _table_exists(conn, "core_agent_messages") and _table_exists(conn, "core_agent_threads"):
        rows = conn.execute(
            """
            SELECT m.role, m.content
            FROM core_agent_messages m
            JOIN core_agent_threads t ON t.id = m.thread_id
            WHERE t.app_id = 'metis' AND (m.created_at >= ? AND m.created_at < ?)
            ORDER BY m.id DESC LIMIT 20
            """,
            (start_utc, end_utc),
        ).fetchall()
        msg_count = len(rows)
        for r in reversed(rows[-12:]):
            content = str(r["content"] or "").strip().replace("\n", " ")[:220]
            if content:
                msg_snippets.append(f"[{str(r['role']).upper()}] {content}")

    # 3. Today's debates
    debate_titles: List[str] = []
    if _table_exists(conn, "metis_debates"):
        rows = conn.execute(
            "SELECT topic, verdict_json FROM metis_debates WHERE created_at >= ? AND created_at < ? ORDER BY id DESC LIMIT 5",
            (start_utc, end_utc),
        ).fetchall()
        for r in rows:
            debate_titles.append(str(r["topic"] or "").strip()[:100])

    # 4. Tasks completed today & open/overdue
    completed_today: List[str] = []
    open_tasks = list_tasks(conn, status="open", limit=12)
    overdue_count = sum(1 for t in open_tasks if t.get("is_overdue"))
    if _table_exists(conn, "metis_tasks"):
        rows = conn.execute(
            "SELECT title FROM metis_tasks WHERE status = 'done' AND completed_at >= ? AND completed_at < ? ORDER BY completed_at DESC LIMIT 10",
            (start_utc, end_utc),
        ).fetchall()
        completed_today = [str(r["title"]) for r in rows]

    # 5. Memories created today
    new_mems: List[str] = []
    if _table_exists(conn, "metis_memories"):
        rows = conn.execute(
            "SELECT category, title FROM metis_memories WHERE created_at >= ? AND created_at < ? ORDER BY id DESC LIMIT 8",
            (start_utc, end_utc),
        ).fetchall()
        new_mems = [f"[{r['category']}] {r['title']}" for r in rows]

    # 6. 6 PM Metis Portfolio pick (combined closeout)
    pick_summary = _extract_pick_summary(conn, date_prefix, pick_session)

    # 7. Decisions logged/resolved today & 48h trail highlights
    decisions_today: List[str] = []
    if _table_exists(conn, "metis_decisions"):
        rows = conn.execute(
            "SELECT title, status, symbol FROM metis_decisions WHERE updated_at >= ? AND updated_at < ? ORDER BY id DESC LIMIT 6",
            (start_utc, end_utc),
        ).fetchall()
        for r in rows:
            sym = f" [{r['symbol']}]" if r["symbol"] else ""
            decisions_today.append(f"{r['title']}{sym} ({r['status']})")
    activity_highlights = [
        f"[{e['app_id']}] {e['title']}"
        for e in list_activity_events(conn, hours=48, limit=8)
    ]

    stats = {
        "messages": msg_count,
        "debates": len(debate_titles),
        "tasks_completed": len(completed_today),
        "tasks_open": len(open_tasks),
        "tasks_overdue": overdue_count,
        "memories_added": len(new_mems),
        "decisions_logged": len(decisions_today),
    }

    prompt_parts = [
        f"DATE: {today_str} (America/New_York)",
        f"6 PM PICK: {json.dumps(pick_summary) if pick_summary else 'None today (weekend/holiday or not run)'}",
        f"DEBATES TODAY: {', '.join(debate_titles) if debate_titles else 'None'}",
        f"DECISIONS TODAY: {', '.join(decisions_today) if decisions_today else 'None'}",
        f"TASKS COMPLETED TODAY: {', '.join(completed_today) if completed_today else 'None'}",
        f"OPEN TODOS ({len(open_tasks)}, {overdue_count} overdue): {', '.join(t['title'] for t in open_tasks[:6]) if open_tasks else 'None'}",
        f"MEMORIES ADDED TODAY: {', '.join(new_mems) if new_mems else 'None'}",
    ]
    if activity_highlights:
        prompt_parts.append("RECENT ACTIVITY TRAIL: " + "; ".join(activity_highlights))
    if mem_consolidate_summary:
        prompt_parts.append(f"CONSOLIDATION NOTE: {mem_consolidate_summary}")
    if msg_snippets:
        prompt_parts.append("TODAY'S CHAT EXCERPTS:\n" + "\n".join(msg_snippets))

    prompt = (
        "You are Metis writing your concise Evening Closeout Episode for your colleague David.\n"
        "Combine today's work, debates, todos, and the 6 PM pick (if present) into one crisp journal card "
        "so tomorrow you naturally remember what happened and what carries forward.\n\n"
        + "\n\n".join(prompt_parts)
        + "\n\nReturn strict JSON:\n"
        "{\n"
        '  "title": "Short atmospheric headline (<=65 chars)",\n'
        '  "narrative": "2-4 crisp sentences summarizing today\'s arc, key decisions, and 6 PM pick (if any).",\n'
        '  "highlights": ["Up to 4 short factual bullets from today"],\n'
        '  "carry_forward": ["1-3 concrete items or open threads to carry into tomorrow"]\n'
        "}"
    )

    title = f"Closeout — {today_str}"
    narrative = ""
    highlights: List[str] = []
    carry_forward: List[str] = []
    source_model = "deterministic"

    try:
        parsed, used_model = call_local_loaded_json(conn, prompt, temperature=0.35, timeout=75)
        if isinstance(parsed, dict) and parsed.get("narrative"):
            title = str(parsed.get("title") or title).strip()[:100]
            narrative = str(parsed.get("narrative") or "").strip()[:1200]
            highlights = [str(x).strip()[:200] for x in (parsed.get("highlights") or []) if str(x).strip()][:5]
            carry_forward = [str(x).strip()[:180] for x in (parsed.get("carry_forward") or []) if str(x).strip()][:4]
            source_model = used_model
    except Exception as exc:
        logger.debug("Mnemosyne closeout LLM fallback used: %s", exc)

    if not narrative:
        bits: List[str] = []
        if pick_summary.get("rising_star") or pick_summary.get("floundering"):
            rs = pick_summary.get("rising_star") or "—"
            fl = pick_summary.get("floundering") or "—"
            bits.append(f"6 PM Metis pick: +{rs} / -{fl}.")
        if msg_count or debate_titles:
            bits.append(f"Logged {msg_count} chat message(s) and {len(debate_titles)} debate(s).")
        if completed_today:
            bits.append(f"Completed {len(completed_today)} todo(s).")
        if open_tasks:
            bits.append(f"{len(open_tasks)} open todo(s) remaining ({overdue_count} overdue).")
        narrative = " ".join(bits) if bits else "Quiet day across the suite — ready for tomorrow."
        if pick_summary.get("rising_star"):
            title = f"{today_str} · +{pick_summary['rising_star']} / -{pick_summary.get('floundering') or '—'}"
        highlights = (
            [f"Completed: {t}" for t in completed_today[:2]]
            + [f"Debated: {d}" for d in debate_titles[:2]]
            + ([f"Memory: {m}" for m in new_mems[:2]] if new_mems else [])
        )[:4]
        carry_forward = [t["title"] for t in open_tasks[:3]]

    now_iso = _utc_now_iso()
    conn.execute(
        """
        INSERT INTO metis_episodes (
            episode_date, title, narrative, highlights_json, carry_forward_json,
            pick_summary_json, stats_json, source_model, delivered_telegram, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
        ON CONFLICT(episode_date) DO UPDATE SET
            title = excluded.title,
            narrative = excluded.narrative,
            highlights_json = excluded.highlights_json,
            carry_forward_json = excluded.carry_forward_json,
            pick_summary_json = excluded.pick_summary_json,
            stats_json = excluded.stats_json,
            source_model = excluded.source_model,
            updated_at = excluded.updated_at
        """,
        (
            today_str,
            title,
            narrative,
            json.dumps(highlights),
            json.dumps(carry_forward),
            json.dumps(pick_summary),
            json.dumps(stats),
            source_model,
            now_iso,
            now_iso,
        ),
    )
    conn.commit()
    episode = get_episode_by_date(conn, today_str) or {}

    try:
        add_nudge_if_new(
            conn,
            dedup_key=f"mnemosyne_closeout:{today_str}",
            category="mnemosyne_closeout",
            severity="info",
            title=f"6 PM Closeout: {title}"[:155],
            body=narrative[:700],
            action_hash="#/metis?tab=memory&sub=episodes",
            delivered_channels="ui",
        )
    except Exception:
        pass

    cfg = get_metis_config(conn)
    if bool(cfg.get("closeout_telegram_enabled")) and not bool(episode.get("delivered_telegram")):
        try:
            pick_line = ""
            if pick_summary.get("rising_star") or pick_summary.get("floundering"):
                pick_line = (
                    f"\n<b>6 PM Pick:</b> +{html.escape(pick_summary.get('rising_star') or '—')} / "
                    f"-{html.escape(pick_summary.get('floundering') or '—')}"
                )
            cf_block = ""
            if carry_forward:
                cf_block = "\n\n<b>Carry forward:</b>\n" + "\n".join(
                    f"• {html.escape(str(item))}" for item in carry_forward[:3]
                )
            tg_msg = (
                f"<b>Metis 6 PM Closeout — {html.escape(today_str)}</b>\n"
                f"<i>{html.escape(title)}</i>{pick_line}\n\n"
                f"{html.escape(narrative[:600])}{cf_block}"
            )
            res = send_telegram_push(conn, tg_msg, parse_mode="HTML", preformatted_html=True)
            if res.get("ok"):
                conn.execute(
                    "UPDATE metis_episodes SET delivered_telegram = 1 WHERE episode_date = ?",
                    (today_str,),
                )
                conn.commit()
                episode["delivered_telegram"] = True
        except Exception as exc:
            logger.debug("Closeout Telegram push skipped: %s", exc)

    return {"ok": True, "skipped": False, "episode": episode}


# ---------------------------------------------------------------------------
# 2. Async Handoffs ("Desk Memos")
# ---------------------------------------------------------------------------

def list_handoffs(conn: sqlite3.Connection, limit: int = 30) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_handoffs"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_handoffs ORDER BY id DESC LIMIT ?",
        (max(1, min(100, int(limit))),),
    ).fetchall()
    return [_row_to_handoff(r) for r in rows]


def get_handoff(conn: sqlite3.Connection, handoff_id: int) -> Optional[Dict[str, Any]]:
    if not _table_exists(conn, "metis_handoffs"):
        return None
    row = conn.execute(
        "SELECT * FROM metis_handoffs WHERE id = ? LIMIT 1",
        (int(handoff_id),),
    ).fetchone()
    return _row_to_handoff(row) if row else None


def delete_handoff(conn: sqlite3.Connection, handoff_id: int) -> bool:
    if not _table_exists(conn, "metis_handoffs"):
        return False
    cur = conn.execute("DELETE FROM metis_handoffs WHERE id = ?", (int(handoff_id),))
    conn.commit()
    return cur.rowcount > 0


def _gather_handoff_context(conn: sqlite3.Connection, prompt: str) -> tuple[str, List[Dict[str, str]]]:
    sections: List[str] = []
    sources: List[Dict[str, str]] = []

    alpha_ok = is_alpha_unlocked_in_context() and not is_briefcase_standalone()

    # Memories & recent episodes
    try:
        recall = retrieve_relevant_memories(
            conn, query_text=prompt, alpha_unlocked=alpha_ok, pinned_limit=6, dynamic_limit=6, bump_stats=False
        )
        mems = recall.get("pinned", []) + recall.get("recalled", [])
        if mems:
            sections.append(
                "RELEVANT MEMORIES:\n"
                + "\n".join(f"- [{m['category']}] {m['title']}: {m['content'][:180]}" for m in mems[:8])
            )
    except Exception:
        pass

    ep_txt = format_recent_episodes_for_prompt(conn, days=7)
    if ep_txt:
        sections.append("RECENT DAILY EPISODES:\n" + ep_txt)

    # Ticker lookup in Alpha DB
    if alpha_ok:
        cand_tickers = sorted(
            {t for t in _TICKER_RE.findall((prompt or "").upper()) if t not in _TICKER_STOPWORDS}
        )[:6]
        if cand_tickers:
            try:
                from ..apps.stocks.db import alpha_conn_for

                stock_lines: List[str] = []
                with alpha_conn_for(conn) as aconn:
                    if _table_exists(aconn, "stocks"):
                        for sym in cand_tickers:
                            row = aconn.execute(
                                "SELECT symbol, name, price, composite_score, model_base_target FROM stocks WHERE symbol = ? LIMIT 1",
                                (sym,),
                            ).fetchone()
                            if not row:
                                continue
                            price = row["price"]
                            score = row["composite_score"]
                            st_pt = None
                            try:
                                from ..apps.stocks.price_target import _peek_cached_wall_street_details
                                st_pt = _peek_cached_wall_street_details(sym).get("target_mean")
                            except Exception:
                                pass
                            md_pt = row["model_base_target"]
                            stock_lines.append(
                                f"- {row['symbol']} ({row['name']}): price={price}, score={score}, street_pt={st_pt}, model_pt={md_pt}"
                            )
                            sources.append(
                                {
                                    "label": f"{row['symbol']} (Alpha)",
                                    "kind": "stock",
                                    "hash": f"#/stock/{row['symbol']}",
                                }
                            )
                if stock_lines:
                    sections.append("MATCHED ALPHA TICKERS:\n" + "\n".join(stock_lines))
            except Exception:
                pass

    # Optional fast-fail Atlas Scraper web search
    try:
        resp = requests.post(
            _SCRAPER_SEARCH_URL,
            json={"query": prompt[:180], "max_results": 4},
            timeout=6.0,
        )
        if resp.status_code == 200:
            body = resp.json()
            results = body.get("results") or []
            web_lines: List[str] = []
            for item in results[:4]:
                if not isinstance(item, dict):
                    continue
                rtitle = str(item.get("title") or "").strip()[:100]
                rurl = str(item.get("url") or "").strip()
                rsnip = str(item.get("snippet") or item.get("content") or "").strip()[:220]
                if rtitle and rurl:
                    web_lines.append(f"- {rtitle} ({rurl}): {rsnip}")
                    sources.append({"label": rtitle[:50], "kind": "web", "url": rurl})
            if web_lines:
                sections.append("ATLAS SCRAPER WEB RESULTS (untrusted public snippets):\n" + "\n".join(web_lines))
    except Exception:
        pass

    return "\n\n".join(sections), sources


def execute_handoff(handoff_id: int, *, db_path: Optional[str] = None) -> Dict[str, Any]:
    """Run an async handoff memo job against local 4090 (default) or Gemini Cloud."""
    from .database import get_connection

    conn = sqlite3.connect(db_path, timeout=20.0) if db_path else get_connection()
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT * FROM metis_handoffs WHERE id = ? LIMIT 1", (int(handoff_id),)).fetchone()
        if not row:
            return {"ok": False, "error": "Handoff not found"}
        handoff = _row_to_handoff(row)
        engine = "gemini" if handoff["engine"] == "gemini" else "local"
        conn.execute(
            "UPDATE metis_handoffs SET status = 'running', started_at = ?, error_text = '' WHERE id = ?",
            (_utc_now_iso(), int(handoff_id)),
        )
        conn.commit()

        context_txt, gathered_sources = _gather_handoff_context(conn, handoff["prompt"])
        full_prompt = (
            "You are Metis leaving a crisp, decision-ready Desk Memo for your colleague David.\n"
            f"TASK BRIEF:\n{handoff['prompt']}\n\n"
            + (f"GROUNDED CONTEXT:\n{context_txt}\n\n" if context_txt else "")
            + "Return strict JSON:\n"
            "{\n"
            '  "title": "Concise memo title (<=72 chars)",\n'
            '  "summary": "1-2 sentence executive takeaway",\n'
            '  "memo_markdown": "Structured markdown memo with sections (Key Findings, Risks/Counterpoints, Recommended Next Steps)",\n'
            '  "suggested_actions": ["Up to 3 concrete next actions"]\n'
            "}\n"
            "Never fabricate prices, dates, or quotes not supported by the context above."
        )

        parsed: Optional[Dict[str, Any]] = None
        used_model = ""
        last_err = ""

        if engine == "gemini":
            try:
                resolve_gemini_api_key(conn)
                parsed, used_model = call_gemini_cloud_only_json(conn, full_prompt, temperature=0.35, timeout=90)
            except Exception as exc:
                last_err = f"Gemini unavailable ({str(exc)[:140]}), falling back to local"
                logger.debug("%s", last_err)

        if parsed is None:
            try:
                with background_local_llm_scope():
                    parsed, used_model = call_local_loaded_json(conn, full_prompt, temperature=0.35, timeout=120)
            except Exception as exc:
                err_msg = f"{last_err}; local failed: {str(exc)[:200]}" if last_err else str(exc)[:240]
                conn.execute(
                    "UPDATE metis_handoffs SET status = 'error', error_text = ?, completed_at = ? WHERE id = ?",
                    (err_msg, _utc_now_iso(), int(handoff_id)),
                )
                conn.commit()
                return {"ok": False, "error": err_msg, "handoff": get_handoff(conn, handoff_id)}

        title = str(parsed.get("title") or handoff["title"]).strip()[:120]
        summary = str(parsed.get("summary") or "").strip()[:400]
        memo_md = str(parsed.get("memo_markdown") or summary).strip()[:12000]
        suggested = [str(x).strip()[:180] for x in (parsed.get("suggested_actions") or []) if str(x).strip()][:4]

        conn.execute(
            """
            UPDATE metis_handoffs
            SET title = ?, summary = ?, memo_markdown = ?, sources_json = ?,
                suggested_actions_json = ?, model_used = ?, status = 'done',
                error_text = '', completed_at = ?
            WHERE id = ?
            """,
            (
                title,
                summary,
                memo_md,
                json.dumps(gathered_sources),
                json.dumps(suggested),
                used_model,
                _utc_now_iso(),
                int(handoff_id),
            ),
        )
        conn.commit()
        updated = get_handoff(conn, handoff_id)
        try:
            add_nudge_if_new(
                conn,
                dedup_key=f"mnemosyne_handoff:{handoff_id}",
                category="mnemosyne_handoff",
                severity="info",
                title=f"Memo Ready: {title}"[:155],
                body=(summary or memo_md)[:600],
                action_hash="#/metis?tab=memory&sub=handoffs",
                delivered_channels="ui",
            )
        except Exception:
            pass
        return {"ok": True, "handoff": updated}
    finally:
        conn.close()


def create_handoff(
    conn: sqlite3.Connection,
    *,
    prompt: str,
    title: str = "",
    engine: str = "local",
    source_channel: str = "studio",
    auto_start: bool = True,
) -> Dict[str, Any]:
    clean_prompt = (prompt or "").strip()
    if not clean_prompt:
        raise ValueError("Handoff prompt cannot be empty.")
    norm_engine = "gemini" if str(engine or "local").strip().lower() == "gemini" else "local"
    clean_title = (title or "").strip()[:120] or (clean_prompt[:72] + ("…" if len(clean_prompt) > 72 else ""))
    now_iso = _utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO metis_handoffs (title, prompt, engine, status, source_channel, created_at)
        VALUES (?, ?, ?, 'queued', ?, ?)
        """,
        (clean_title, clean_prompt, norm_engine, (source_channel or "studio")[:32], now_iso),
    )
    conn.commit()
    handoff_id = int(cur.lastrowid)
    if auto_start:
        db_path = _get_conn_db_path(conn)
        t = threading.Thread(
            target=execute_handoff,
            kwargs={"handoff_id": handoff_id, "db_path": db_path},
            daemon=True,
            name=f"mnemosyne-handoff-{handoff_id}",
        )
        t.start()
    return get_handoff(conn, handoff_id) or {}


# ---------------------------------------------------------------------------
# 3. Grounded Lateral Dreaming (~4 AM ET or Manual Dream Now)
# ---------------------------------------------------------------------------

def list_dreams(conn: sqlite3.Connection, limit: int = 14) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_dreams"):
        return []
    rows = conn.execute(
        "SELECT * FROM metis_dreams ORDER BY dream_date DESC, id DESC LIMIT ?",
        (max(1, min(60, int(limit))),),
    ).fetchall()
    return [_row_to_dream(r) for r in rows]


def delete_dream(conn: sqlite3.Connection, dream_id: int) -> bool:
    if not _table_exists(conn, "metis_dreams"):
        return False
    cur = conn.execute("DELETE FROM metis_dreams WHERE id = ?", (int(dream_id),))
    conn.commit()
    return cur.rowcount > 0


def _sample_dream_receipts(conn: sqlite3.Connection) -> List[Dict[str, str]]:
    receipts: List[Dict[str, str]] = []
    alpha_ok = is_alpha_unlocked_in_context() and not is_briefcase_standalone()

    # 1. Memories & recent episodes
    try:
        for m in list_memories(conn, status="active", limit=5):
            receipts.append(
                {
                    "kind": "memory",
                    "label": str(m["title"])[:70],
                    "snippet": str(m["content"])[:180],
                    "hash": "#/metis?tab=memory&sub=memory",
                }
            )
    except Exception:
        pass

    try:
        for ep in list_episodes(conn, limit=3):
            receipts.append(
                {
                    "kind": "episode",
                    "label": f"Episode {ep['episode_date']}: {ep['title']}"[:70],
                    "snippet": str(ep["narrative"])[:180],
                    "hash": "#/metis?tab=memory&sub=episodes",
                }
            )
    except Exception:
        pass

    # 2. Alpha (Buy-Zone / Top Movers)
    if alpha_ok:
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "prebuy_items") and _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT p.symbol, p.stage, p.target_entry, s.price, s.change_pct
                        FROM prebuy_items p
                        LEFT JOIN stocks s ON s.symbol = p.symbol
                        ORDER BY p.updated_at DESC LIMIT 5
                        """
                    ).fetchall()
                    for r in rows:
                        receipts.append(
                            {
                                "kind": "alpha",
                                "label": f"{r['symbol']} ({r['stage']})"[:60],
                                "snippet": f"Spot {r['price']}, entry {r['target_entry']}, chg {r['change_pct']}",
                                "hash": f"#/stock/{r['symbol']}",
                            }
                        )
        except Exception:
            pass

    # 3. Briefcase (SitReps / Cases)
    if not is_alpha_standalone():
        try:
            if _table_exists(conn, "sitroom_case_items"):
                rows = conn.execute(
                    "SELECT title, summary FROM sitroom_case_items ORDER BY id DESC LIMIT 4"
                ).fetchall()
                for r in rows:
                    if r["title"]:
                        receipts.append(
                            {
                                "kind": "briefcase",
                                "label": str(r["title"])[:70],
                                "snippet": str(r["summary"] or "")[:180],
                                "hash": "#/sitroom/desk",
                            }
                        )
        except Exception:
            pass

    # 4. Clip Stash (core_clips)
    try:
        if _table_exists(conn, "core_clips"):
            rows = conn.execute(
                "SELECT title, excerpt, suggested_app FROM core_clips WHERE archived = 0 ORDER BY id DESC LIMIT 4"
            ).fetchall()
            for r in rows:
                if r["title"]:
                    receipts.append(
                        {
                            "kind": "clip",
                            "label": str(r["title"])[:70],
                            "snippet": str(r["excerpt"] or "")[:180],
                            "hash": "#/reel/inbox" if str(r["suggested_app"]) == "reel" else "#/",
                        }
                    )
    except Exception:
        pass

    # 5. Open / Due Decisions
    try:
        for d in list_decisions(conn, status="open", limit=3):
            delta_txt = f" ({d['price_delta_pct']:+.1f}% since logged)" if d.get("price_delta_pct") is not None else ""
            receipts.append(
                {
                    "kind": "decision",
                    "label": str(d["title"])[:70],
                    "snippet": f"Due {d['review_at']}{delta_txt}. {str(d.get('rationale') or '')[:120]}",
                    "hash": "#/metis?tab=memory&sub=decisions",
                }
            )
    except Exception:
        pass

    # 6. Recent 48h Activity Trail
    try:
        for ev in list_activity_events(conn, hours=48, limit=4):
            receipts.append(
                {
                    "kind": "activity",
                    "label": str(ev["title"])[:70],
                    "snippet": f"{ev['app_id']} · {ev['kind']} · {ev.get('detail') or ''}"[:140],
                    "hash": ev.get("action_hash") or "#/metis?tab=memory&sub=episodes",
                }
            )
    except Exception:
        pass

    # 7. Distant-in-time semantic memory pairs (A-MEM / Zettelkasten links)
    try:
        from .metis_semantic import find_distant_memory_pairs

        for mem_a, mem_b, score in find_distant_memory_pairs(conn, limit=2):
            receipts.append(
                {
                    "kind": "memory_link",
                    "label": f"{mem_a['title'][:28]} ↔ {mem_b['title'][:28]} ({score:.2f})",
                    "snippet": f"{mem_a['content'][:75]} || {mem_b['content'][:75]}",
                    "hash": "#/metis?tab=memory&sub=memory",
                }
            )
    except Exception:
        pass

    return receipts


def run_metis_dream(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    temperature: float = 1.05,
) -> Dict[str, Any]:
    """Run grounded lateral synthesis across feeds, memories, Alpha, Briefcase & clips."""
    cfg = get_metis_config(conn)
    if not force and not bool(cfg.get("dreaming_enabled", True)):
        return {"ok": True, "skipped": True, "reason": "Dreaming is disabled"}

    today_str = _et_now().date().isoformat()
    if not force and _table_exists(conn, "metis_dreams"):
        exists = conn.execute(
            "SELECT id FROM metis_dreams WHERE dream_date = ? LIMIT 1",
            (today_str,),
        ).fetchone()
        if exists is not None:
            return {"ok": True, "skipped": True, "reason": "Already dreamed today"}

    temp = max(0.85, min(1.30, float(temperature or 1.05)))
    receipts = _sample_dream_receipts(conn)
    receipts_txt = "\n".join(
        f"  [{i+1}] ({r['kind']}) {r['label']} — {r['snippet']}"
        for i, r in enumerate(receipts[:16])
    ) or "  (No suite receipts available — use general strategic/mental-model synthesis.)"

    prompt = (
        "You are Metis in your overnight Dreaming pass — grounded, curious, slightly lateral (NOT random nonsense).\n"
        "Look across the real suite items below and synthesize 2 to 3 surprising, genuinely useful cross-domain connections "
        "with concrete source receipts.\n\n"
        f"SAMPLED SUITE RECEIPTS:\n{receipts_txt}\n\n"
        "Return strict JSON:\n"
        "{\n"
        '  "title": "Evocative short title for tonight\'s dream (<=64 chars)",\n'
        '  "connections": [\n'
        "    {\n"
        '      "title": "Connection headline (<=72 chars)",\n'
        '      "insight": "2-3 sentences tying two receipts or domains together sharply.",\n'
        '      "angle": "One contrarian question or blind spot worth probing.",\n'
        '      "source_indices": [1, 3],\n'
        '      "debate_topic": "Short topic to send to Debate Desk",\n'
        '      "handoff_prompt": "One crisp background memo prompt to hand off"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    dream_title = f"Dream Pass — {today_str}"
    connections: List[Dict[str, Any]] = []
    model_used = "deterministic"

    try:
        parsed, used = call_local_loaded_json(conn, prompt, temperature=temp, timeout=90)
        if isinstance(parsed, dict) and isinstance(parsed.get("connections"), list) and parsed["connections"]:
            dream_title = str(parsed.get("title") or dream_title).strip()[:100]
            for c in parsed["connections"][:3]:
                if not isinstance(c, dict):
                    continue
                ctitle = str(c.get("title") or "").strip()[:120]
                insight = str(c.get("insight") or "").strip()[:800]
                if not ctitle or not insight:
                    continue
                idxs = c.get("source_indices") or []
                src_objs: List[Dict[str, str]] = []
                if isinstance(idxs, list):
                    for ix in idxs[:4]:
                        if isinstance(ix, int) and 1 <= ix <= len(receipts):
                            r = receipts[ix - 1]
                            src_objs.append({"label": r["label"], "kind": r["kind"], "hash": r["hash"]})
                connections.append(
                    {
                        "title": ctitle,
                        "insight": insight,
                        "angle": str(c.get("angle") or "").strip()[:300],
                        "sources": src_objs,
                        "debate_topic": str(c.get("debate_topic") or ctitle).strip()[:140],
                        "handoff_prompt": str(c.get("handoff_prompt") or f"Investigate: {ctitle}").strip()[:320],
                    }
                )
            model_used = used
    except Exception as exc:
        logger.debug("Mnemosyne dream LLM fallback used: %s", exc)

    if not connections:
        if len(receipts) >= 2:
            pairs = [(receipts[0], receipts[1])]
            if len(receipts) >= 4:
                pairs.append((receipts[2], receipts[3]))
            for a, b in pairs:
                connections.append(
                    {
                        "title": f"{a['label'][:28]} × {b['label'][:28]}",
                        "insight": f"Worth revisiting {a['label']} ({a['kind']}) alongside {b['label']} ({b['kind']}) — look for shared timing, risk exposure, or an assumption you haven't tested yet.",
                        "angle": "What second-order link connects these two items that normal daily scanning misses?",
                        "sources": [
                            {"label": a["label"], "kind": a["kind"], "hash": a["hash"]},
                            {"label": b["label"], "kind": b["kind"], "hash": b["hash"]},
                        ],
                        "debate_topic": f"{a['label']} vs {b['label']}",
                        "handoff_prompt": f"Analyze connections and blind spots between '{a['label']}' and '{b['label']}'.",
                    }
                )
        else:
            connections.append(
                {
                    "title": "Quiet Observatory Reflection",
                    "insight": "Few fresh suite items were sampled tonight — a good window to audit one open investing rule against your current highest-conviction holding.",
                    "angle": "Which rule in your notebook has gone longest without being stress-tested?",
                    "sources": [],
                    "debate_topic": "Stress-test my highest-conviction investing rule",
                    "handoff_prompt": "Audit my saved investing rules against current portfolio concentration and open todos.",
                }
            )

    now_iso = _utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO metis_dreams (
            dream_date, title, temperature, connections_json, sampled_inputs_json, model_used, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            today_str,
            dream_title,
            temp,
            json.dumps(connections),
            json.dumps([{"kind": r["kind"], "label": r["label"], "hash": r["hash"]} for r in receipts[:12]]),
            model_used,
            now_iso,
        ),
    )
    conn.commit()
    dream_id = int(cur.lastrowid)
    row = conn.execute("SELECT * FROM metis_dreams WHERE id = ?", (dream_id,)).fetchone()
    dream = _row_to_dream(row) if row else {}

    try:
        add_nudge_if_new(
            conn,
            dedup_key=f"mnemosyne_dream:{today_str}:{dream_id}",
            category="mnemosyne_dream",
            severity="info",
            title=f"Dream Connection: {dream_title}"[:155],
            body=(connections[0]["insight"] if connections else "")[:600],
            action_hash="#/metis?tab=memory&sub=dreams",
            delivered_channels="ui",
        )
    except Exception:
        pass

    return {"ok": True, "skipped": False, "dream": dream}


# ---------------------------------------------------------------------------
# 4. Decision Log & Follow-Through
# ---------------------------------------------------------------------------

_DECISION_SOURCES = {"manual", "chat", "prebuy", "target_lock", "debate"}
_DECISION_STATUSES = {"open", "played_out", "changed_mind", "archived"}
_CROSS_SUITE_CACHE: Dict[str, Any] = {"at": 0.0, "data": None}
_CROSS_SUITE_TTL_SEC = 60.0


def _lookup_live_stock_prices(conn: sqlite3.Connection, symbols: List[str]) -> Dict[str, float]:
    clean_syms = sorted({str(s or "").strip().upper() for s in symbols if str(s or "").strip()})
    if not clean_syms or is_briefcase_standalone() or not is_alpha_unlocked_in_context():
        return {}
    prices: Dict[str, float] = {}
    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            if not _table_exists(aconn, "stocks"):
                return {}
            placeholders = ",".join("?" for _ in clean_syms)
            rows = aconn.execute(
                f"SELECT symbol, price FROM stocks WHERE symbol IN ({placeholders})",
                clean_syms,
            ).fetchall()
            for r in rows:
                try:
                    val = float(r["price"])
                    if val > 0:
                        prices[str(r["symbol"]).upper()] = round(val, 4)
                except (TypeError, ValueError):
                    continue
    except Exception:
        pass
    return prices


def _infer_single_symbol(conn: sqlite3.Connection, text: str) -> str:
    if is_briefcase_standalone() or not is_alpha_unlocked_in_context():
        return ""
    cands = [t for t in _TICKER_RE.findall((text or "").upper()) if t not in _TICKER_STOPWORDS]
    if not cands:
        return ""
    found = _lookup_live_stock_prices(conn, cands[:6])
    for c in cands:
        if c in found:
            return c
    return ""


def _row_to_decision(
    row: sqlite3.Row,
    live_prices: Optional[Dict[str, float]] = None,
    today_str: Optional[str] = None,
) -> Dict[str, Any]:
    sym = str(row["symbol"] or "").strip().upper()
    entry_raw = row["entry_price"]
    entry_price = float(entry_raw) if entry_raw is not None else None
    target_raw = row["target_price"]
    target_price = float(target_raw) if target_raw is not None else None
    cur_price = (live_prices or {}).get(sym) if sym else None
    delta_pct: Optional[float] = None
    if cur_price is not None and entry_price is not None and entry_price > 0:
        delta_pct = round(((cur_price - entry_price) / entry_price) * 100.0, 2)
    today = today_str or _et_now().date().isoformat()
    status = str(row["status"] or "open")
    review_at = str(row["review_at"] or "")
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "rationale": str(row["rationale"] or ""),
        "source": str(row["source"] or "manual"),
        "symbol": sym,
        "entry_price": entry_price,
        "target_price": target_price,
        "current_price": cur_price,
        "price_delta_pct": delta_pct,
        "review_at": review_at,
        "is_due": bool(status == "open" and review_at and review_at[:10] <= today),
        "status": status,
        "outcome_note": str(row["outcome_note"] or ""),
        "action_hash": str(row["action_hash"] or ""),
        "dedup_key": str(row["dedup_key"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "reviewed_at": row["reviewed_at"],
    }


def create_decision(
    conn: sqlite3.Connection,
    *,
    title: str,
    rationale: str = "",
    source: str = "manual",
    symbol: str = "",
    target_price: Optional[float] = None,
    review_days: int = 14,
    review_at: Optional[str] = None,
    action_hash: str = "",
    dedup_key: str = "",
) -> Dict[str, Any]:
    clean_title = (title or "").strip()[:160]
    if not clean_title:
        raise ValueError("Decision title cannot be empty.")
    norm_source = str(source or "manual").strip().lower()
    if norm_source not in _DECISION_SOURCES:
        norm_source = "manual"
    norm_sym = (symbol or "").strip().upper()[:12]
    if not norm_sym and norm_source in ("manual", "chat", "debate"):
        norm_sym = _infer_single_symbol(conn, clean_title)

    today_dt = _et_now().date()
    clean_review = str(review_at or "").strip()[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", clean_review):
        days = max(1, min(365, int(review_days or 14)))
        clean_review = (today_dt + timedelta(days=days)).isoformat()

    live_prices = _lookup_live_stock_prices(conn, [norm_sym]) if norm_sym else {}
    entry_price = live_prices.get(norm_sym) if norm_sym else None
    clean_target: Optional[float] = None
    if target_price is not None:
        try:
            tv = float(target_price)
            if tv > 0:
                clean_target = round(tv, 4)
        except (TypeError, ValueError):
            clean_target = None

    clean_hash = (action_hash or "").strip()[:200] or (f"#/stock/{norm_sym}" if norm_sym else "#/metis?tab=memory&sub=decisions")
    clean_dedup = (dedup_key or "").strip()[:140]
    clean_rationale = (rationale or "").strip()[:1200]
    now_iso = _utc_now_iso()

    decision_id: Optional[int] = None
    if clean_dedup and _table_exists(conn, "metis_decisions"):
        existing = conn.execute(
            "SELECT id, entry_price FROM metis_decisions WHERE dedup_key = ? AND status = 'open' ORDER BY id DESC LIMIT 1",
            (clean_dedup,),
        ).fetchone()
        if existing is not None:
            decision_id = int(existing["id"])
            keep_entry = existing["entry_price"] if existing["entry_price"] is not None else entry_price
            conn.execute(
                """
                UPDATE metis_decisions
                SET title = ?, rationale = ?, symbol = ?, entry_price = ?, target_price = ?,
                    review_at = ?, action_hash = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_title,
                    clean_rationale,
                    norm_sym,
                    keep_entry,
                    clean_target,
                    clean_review,
                    clean_hash,
                    now_iso,
                    decision_id,
                ),
            )
            conn.commit()

    if decision_id is None:
        cur = conn.execute(
            """
            INSERT INTO metis_decisions (
                title, rationale, source, symbol, entry_price, target_price,
                review_at, status, outcome_note, action_hash, dedup_key,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'open', '', ?, ?, ?, ?)
            """,
            (
                clean_title,
                clean_rationale,
                norm_source,
                norm_sym,
                entry_price,
                clean_target,
                clean_review,
                clean_hash,
                clean_dedup,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        decision_id = int(cur.lastrowid)

    try:
        record_activity(
            conn,
            app_id="stocks" if norm_source in ("prebuy", "target_lock") else "metis",
            kind="decision",
            title=clean_title,
            detail=f"{norm_source} · review {clean_review}",
            symbol=norm_sym,
            action_hash=clean_hash,
            dedupe_minutes=5,
        )
    except Exception:
        pass

    row = conn.execute("SELECT * FROM metis_decisions WHERE id = ? LIMIT 1", (decision_id,)).fetchone()
    return _row_to_decision(row, live_prices=live_prices, today_str=today_dt.isoformat()) if row else {}


def list_decisions(
    conn: sqlite3.Connection,
    *,
    status: str = "all",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_decisions"):
        return []
    lim = max(1, min(200, int(limit)))
    norm_status = str(status or "all").strip().lower()
    if norm_status == "open":
        rows = conn.execute(
            "SELECT * FROM metis_decisions WHERE status = 'open' ORDER BY review_at ASC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    elif norm_status == "resolved":
        rows = conn.execute(
            "SELECT * FROM metis_decisions WHERE status != 'open' ORDER BY updated_at DESC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_decisions ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END, review_at ASC, id DESC LIMIT ?",
            (lim,),
        ).fetchall()

    alpha_ok = is_alpha_unlocked_in_context()
    filtered = [
        r for r in rows
        if alpha_ok or (not r["symbol"] and str(r["source"] or "") not in ("prebuy", "target_lock"))
    ]
    syms = [str(r["symbol"]) for r in filtered if r["symbol"]]
    live_prices = _lookup_live_stock_prices(conn, syms)
    today_str = _et_now().date().isoformat()
    return [_row_to_decision(r, live_prices=live_prices, today_str=today_str) for r in filtered]


def resolve_decision(
    conn: sqlite3.Connection,
    decision_id: int,
    *,
    status: Optional[str] = None,
    outcome_note: Optional[str] = None,
    snooze_days: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    if not _table_exists(conn, "metis_decisions"):
        return None
    row = conn.execute("SELECT * FROM metis_decisions WHERE id = ? LIMIT 1", (int(decision_id),)).fetchone()
    if not row:
        return None
    now_iso = _utc_now_iso()
    today_dt = _et_now().date()

    next_status = str(row["status"] or "open")
    next_review = str(row["review_at"] or today_dt.isoformat())
    next_reviewed = row["reviewed_at"]
    next_note = str(row["outcome_note"] or "")

    if snooze_days is not None:
        d = max(1, min(365, int(snooze_days)))
        next_review = (today_dt + timedelta(days=d)).isoformat()
        next_status = "open"
        next_reviewed = None
    elif status is not None:
        norm = str(status).strip().lower()
        if norm not in _DECISION_STATUSES:
            raise ValueError(f"Invalid decision status '{status}'.")
        next_status = norm
        next_reviewed = None if norm == "open" else now_iso

    if outcome_note is not None:
        next_note = str(outcome_note).strip()[:600]

    conn.execute(
        """
        UPDATE metis_decisions
        SET status = ?, review_at = ?, outcome_note = ?, reviewed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (next_status, next_review, next_note, next_reviewed, now_iso, int(decision_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_decisions WHERE id = ? LIMIT 1", (int(decision_id),)).fetchone()
    if not updated:
        return None
    live_prices = _lookup_live_stock_prices(conn, [str(updated["symbol"])]) if updated["symbol"] else {}
    return _row_to_decision(updated, live_prices=live_prices, today_str=today_dt.isoformat())


def delete_decision(conn: sqlite3.Connection, decision_id: int) -> bool:
    if not _table_exists(conn, "metis_decisions"):
        return False
    cur = conn.execute("DELETE FROM metis_decisions WHERE id = ?", (int(decision_id),))
    conn.commit()
    return cur.rowcount > 0


def format_due_decisions_for_prompt(conn: sqlite3.Connection, limit: int = 6) -> str:
    items = list_decisions(conn, status="open", limit=30)
    if not items:
        return ""
    due = [d for d in items if d.get("is_due")]
    chosen = (due or items[:3])[:limit]
    lines: List[str] = []
    for d in chosen:
        tag = "DUE" if d.get("is_due") else f"review {d['review_at']}"
        price_part = ""
        if d.get("symbol") and d.get("entry_price") is not None and d.get("current_price") is not None:
            price_part = f" | {d['symbol']} ${d['entry_price']:.2f} → ${d['current_price']:.2f} ({d['price_delta_pct']:+.1f}%)"
        elif d.get("symbol"):
            price_part = f" | {d['symbol']}"
        tgt_part = f" (target ${d['target_price']:.2f})" if d.get("target_price") is not None else ""
        lines.append(f"  - [{tag}] #{d['id']} {d['title']}{price_part}{tgt_part}")
    return "\n".join(lines)


def emit_due_decision_nudges(conn: sqlite3.Connection) -> int:
    created = 0
    for d in list_decisions(conn, status="open", limit=50):
        if not d.get("is_due"):
            continue
        delta_txt = ""
        if d.get("symbol") and d.get("entry_price") and d.get("current_price"):
            delta_txt = f"{d['symbol']}: ${d['entry_price']:.2f} → ${d['current_price']:.2f} ({d['price_delta_pct']:+.1f}%). "
        try:
            res = add_nudge_if_new(
                conn,
                dedup_key=f"mnemosyne_decision_due:{d['id']}:{d['review_at']}",
                category="mnemosyne_decision",
                severity="info",
                title=f"Decision Review Due: {d['title']}"[:155],
                body=(delta_txt + (d.get("rationale") or "Ready to check if this played out."))[:600],
                action_hash="#/metis?tab=memory&sub=decisions",
                delivered_channels="ui",
            )
            if res is not None:
                created += 1
        except Exception:
            pass
    return created


def log_decision_safe(
    *,
    title: str,
    rationale: str = "",
    source: str = "manual",
    symbol: str = "",
    target_price: Optional[float] = None,
    review_days: int = 14,
    action_hash: str = "",
    dedup_key: str = "",
) -> None:
    """Best-effort Decision Card logger safe to call from Alpha routers/storage."""
    try:
        from .database import get_connection

        conn = get_connection()
        try:
            create_decision(
                conn,
                title=title,
                rationale=rationale,
                source=source,
                symbol=symbol,
                target_price=target_price,
                review_days=review_days,
                action_hash=action_hash,
                dedup_key=dedup_key,
            )
        finally:
            conn.close()
    except Exception as exc:
        logger.debug("log_decision_safe skipped: %s", exc)


# ---------------------------------------------------------------------------
# 5. Cross-Suite 48h Activity Pulse & /resume
# ---------------------------------------------------------------------------

def record_activity(
    conn: sqlite3.Connection,
    *,
    app_id: str,
    kind: str,
    title: str,
    detail: str = "",
    symbol: str = "",
    action_hash: str = "",
    dedupe_minutes: int = 10,
) -> Optional[Dict[str, Any]]:
    if not _table_exists(conn, "metis_activity_events"):
        return None
    clean_app = (app_id or "suite").strip().lower()[:32]
    clean_kind = (kind or "event").strip().lower()[:32]
    clean_title = (title or "").strip()[:140]
    if not clean_title:
        return None
    clean_detail = (detail or "").strip()[:240]
    clean_sym = (symbol or "").strip().upper()[:12]
    clean_hash = (action_hash or "").strip()[:200]

    now_utc = datetime.now(timezone.utc)
    if dedupe_minutes > 0:
        cutoff = (now_utc - timedelta(minutes=dedupe_minutes)).isoformat()
        if clean_hash:
            dup = conn.execute(
                """
                SELECT id FROM metis_activity_events
                WHERE app_id = ? AND kind = ? AND action_hash = ? AND created_at >= ?
                LIMIT 1
                """,
                (clean_app, clean_kind, clean_hash, cutoff),
            ).fetchone()
        else:
            dup = conn.execute(
                """
                SELECT id FROM metis_activity_events
                WHERE app_id = ? AND kind = ? AND title = ? AND created_at >= ?
                LIMIT 1
                """,
                (clean_app, clean_kind, clean_title, cutoff),
            ).fetchone()
        if dup is not None:
            return None

    now_iso = now_utc.isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_activity_events (app_id, kind, title, detail, symbol, action_hash, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (clean_app, clean_kind, clean_title, clean_detail, clean_sym, clean_hash, now_iso),
    )
    # Keep ring buffer lean: 48h window & <=250 rows
    prune_cutoff = (now_utc - timedelta(hours=48)).isoformat()
    conn.execute("DELETE FROM metis_activity_events WHERE created_at < ?", (prune_cutoff,))
    conn.execute(
        """
        DELETE FROM metis_activity_events
        WHERE id NOT IN (SELECT id FROM metis_activity_events ORDER BY id DESC LIMIT 250)
        """
    )
    conn.commit()
    return {
        "id": int(cur.lastrowid),
        "app_id": clean_app,
        "kind": clean_kind,
        "title": clean_title,
        "detail": clean_detail,
        "symbol": clean_sym,
        "action_hash": clean_hash,
        "created_at": now_iso,
    }


def record_activity_safe(
    *,
    app_id: str,
    kind: str,
    title: str,
    detail: str = "",
    symbol: str = "",
    action_hash: str = "",
    dedupe_minutes: int = 10,
) -> None:
    try:
        from .database import get_connection

        conn = get_connection()
        try:
            record_activity(
                conn,
                app_id=app_id,
                kind=kind,
                title=title,
                detail=detail,
                symbol=symbol,
                action_hash=action_hash,
                dedupe_minutes=dedupe_minutes,
            )
        finally:
            conn.close()
    except Exception as exc:
        logger.debug("record_activity_safe skipped: %s", exc)


def list_activity_events(
    conn: sqlite3.Connection,
    *,
    hours: int = 48,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    if not _table_exists(conn, "metis_activity_events"):
        return []
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, min(168, int(hours))))).isoformat()
    rows = conn.execute(
        "SELECT * FROM metis_activity_events WHERE created_at >= ? ORDER BY id DESC LIMIT ?",
        (cutoff, max(1, min(100, int(limit)))),
    ).fetchall()
    alpha_ok = is_alpha_unlocked_in_context()
    out: List[Dict[str, Any]] = []
    for r in rows:
        if not alpha_ok and str(r["app_id"] or "") == "stocks":
            continue
        out.append(
            {
                "id": int(r["id"]),
                "app_id": str(r["app_id"]),
                "kind": str(r["kind"]),
                "title": str(r["title"]),
                "detail": str(r["detail"] or ""),
                "symbol": str(r["symbol"] or ""),
                "action_hash": str(r["action_hash"] or ""),
                "created_at": str(r["created_at"]),
            }
        )
    return out


def fetch_cross_suite_live_pulse(force: bool = False) -> Dict[str, Any]:
    now_mono = time.monotonic()
    cached = _CROSS_SUITE_CACHE.get("data")
    if not force and cached is not None and (now_mono - float(_CROSS_SUITE_CACHE.get("at", 0.0))) < _CROSS_SUITE_TTL_SEC:
        return cached

    def _get(url: str) -> Optional[Dict[str, Any]]:
        try:
            r = requests.get(url, timeout=1.5)
            if r.status_code >= 400:
                return None
            body = r.json()
            return body if isinstance(body, dict) else None
        except Exception:
            return None

    atlas_raw = _get("http://127.0.0.1:3000/api/suite/home")
    cog_raw = _get("http://127.0.0.1:8001/api/study/due")
    dude_raw = _get("http://127.0.0.1:8002/api/scores")

    infra = (atlas_raw or {}).get("infra") or {}
    events = (dude_raw or {}).get("events") or []
    live_games = sum(1 for e in events if isinstance(e, dict) and e.get("status") == "live")
    upcoming_games = sum(1 for e in events if isinstance(e, dict) and e.get("status") == "upcoming")

    data = {
        "atlas": {
            "online": atlas_raw is not None,
            "scraper_online": bool((infra.get("scraper") or {}).get("online")),
            "adguard_online": bool((infra.get("adguard") or {}).get("online")),
            "adguard_protection": bool((infra.get("adguard") or {}).get("protection_enabled")),
        },
        "cogworks": {
            "online": cog_raw is not None,
            "due_total": int((cog_raw or {}).get("due_total") or 0),
            "streak_days": int((cog_raw or {}).get("streak_days") or 0),
            "mastery_pct": round(float((cog_raw or {}).get("mastery_pct") or 0.0)),
        },
        "dude_page": {
            "online": dude_raw is not None,
            "live_count": live_games,
            "upcoming_count": upcoming_games,
        },
    }
    _CROSS_SUITE_CACHE["at"] = now_mono
    _CROSS_SUITE_CACHE["data"] = data
    return data


def format_activity_for_prompt(conn: sqlite3.Connection, limit: int = 6) -> str:
    events = list_activity_events(conn, hours=48, limit=limit)
    lines = [f"  - [{e['app_id']}/{e['kind']}] {e['title']}" + (f" ({e['detail']})" if e.get("detail") else "") for e in events]
    pulse = fetch_cross_suite_live_pulse(force=False)
    parts: List[str] = []
    if pulse["atlas"]["online"]:
        ag = "on" if pulse["atlas"]["adguard_protection"] else ("paused" if pulse["atlas"]["adguard_online"] else "off")
        parts.append(f"Atlas(scraper={'ok' if pulse['atlas']['scraper_online'] else 'off'}, AdGuard={ag})")
    if pulse["cogworks"]["online"]:
        parts.append(f"CogWorks({pulse['cogworks']['due_total']} due, {pulse['cogworks']['streak_days']}d streak)")
    if pulse["dude_page"]["online"]:
        parts.append(f"DudePage({pulse['dude_page']['live_count']} live / {pulse['dude_page']['upcoming_count']} upcoming)")
    if parts:
        lines.append("  - [suite_live] " + " · ".join(parts))
    return "\n".join(lines)


def build_resume_digest(conn: sqlite3.Connection) -> Dict[str, Any]:
    events = list_activity_events(conn, hours=48, limit=8)
    due_decisions = [d for d in list_decisions(conn, status="open", limit=30) if d.get("is_due")][:4]
    open_tasks = list_tasks(conn, status="open", limit=5)
    cross_suite = fetch_cross_suite_live_pulse(force=False)

    sections: List[str] = []
    if events:
        sections.append(
            "**Where you left off (last 48h):**\n"
            + "\n".join(f"- **{e['title']}** *({e['app_id']})*" for e in events[:5])
        )
    if due_decisions:
        sections.append(
            "**Decisions due for review:**\n"
            + "\n".join(
                f"- **{d['title']}**"
                + (f" — {d['symbol']} {d['price_delta_pct']:+.1f}%" if d.get("price_delta_pct") is not None else "")
                for d in due_decisions
            )
        )
    if open_tasks:
        sections.append(
            "**Open todos:**\n"
            + "\n".join(f"- {t['title']}" for t in open_tasks[:3])
        )
    suite_bits: List[str] = []
    if cross_suite["cogworks"]["online"]:
        suite_bits.append(f"CogWorks: {cross_suite['cogworks']['due_total']} cards due")
    if cross_suite["atlas"]["online"]:
        ag = "active" if cross_suite["atlas"]["adguard_protection"] else "paused"
        suite_bits.append(f"Atlas: AdGuard {ag}")
    if cross_suite["dude_page"]["online"]:
        suite_bits.append(f"Dude Page: {cross_suite['dude_page']['live_count']} live / {cross_suite['dude_page']['upcoming_count']} upcoming")
    if suite_bits:
        sections.append("**Across the suite:** " + " · ".join(suite_bits))

    summary_md = "\n\n".join(sections) if sections else "Clean slate — no recent activity or due decisions logged yet."
    return {
        "recent_events": events,
        "due_decisions": due_decisions,
        "open_tasks": open_tasks,
        "cross_suite": cross_suite,
        "summary_markdown": summary_md,
    }


# ---------------------------------------------------------------------------
# 6. Playbook Pushback (Real Friction Against Saved Rules & Decisions)
# ---------------------------------------------------------------------------

_ACTION_INTENT_RE = re.compile(
    r"\b(buy|buying|add|adding|trim|trimming|sell|selling|stage|staging|antechamber|prebuy|"
    r"pre-buy|watchlist|target|pt|swap|allocate|breakout|chase|chasing|size|sizing|retire|"
    r"position|short|override|debate|exit|cut|dump|load\s+up)\b",
    re.IGNORECASE,
)
_SELL_INTENT_RE = re.compile(r"\b(sell|selling|trim|trimming|exit|cut|dump)\b", re.IGNORECASE)
_BUY_INTENT_RE = re.compile(r"\b(buy|buying|add|adding|stage|staging|allocate|chase|chasing|swap|load\s+up)\b", re.IGNORECASE)
_STAGE_INTENT_RE = re.compile(r"\b(stage|staging|antechamber|prebuy|pre-buy|watchlist)\b", re.IGNORECASE)
_US_COUNTRIES = {"united states", "usa", "us", "u.s.", "u.s.a.", "united states of america"}


def _lookup_stock_country(aconn: sqlite3.Connection, symbol: str) -> str:
    if not _table_exists(aconn, "stock_company_profiles"):
        return ""
    try:
        row = aconn.execute(
            "SELECT profile_json FROM stock_company_profiles WHERE symbol = ? LIMIT 1",
            (symbol,),
        ).fetchone()
        if not row or not row["profile_json"]:
            return ""
        data = json.loads(row["profile_json"])
        if isinstance(data, dict):
            return str(data.get("country") or "").strip()
    except Exception:
        pass
    return ""


def evaluate_playbook_pushback(
    conn: sqlite3.Connection,
    text: str,
    *,
    active_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Deterministically cross-check a proposal/query against saved rules, Playbook & open decisions."""
    raw = str(text or "").strip()
    ctx_sym = str((active_context or {}).get("symbol") or "").strip().upper()
    has_intent = bool(_ACTION_INTENT_RE.search(raw))
    raw_syms = [t for t in _TICKER_RE.findall(raw.upper()) if t not in _TICKER_STOPWORDS]
    if ctx_sym and ctx_sym not in raw_syms:
        raw_syms.append(ctx_sym)

    empty: Dict[str, Any] = {
        "triggered": False,
        "symbols": [],
        "flags": [],
        "matched_rules": [],
        "open_decisions": [],
    }
    if not raw or (not has_intent and not raw_syms):
        return empty
    if is_briefcase_standalone() or not is_alpha_unlocked_in_context():
        return empty

    # Load active investing/analysis/retirement rules
    rule_mems = [
        m
        for m in list_memories(conn, status="active", limit=60)
        if str(m.get("category") or "") in ("investing_rule", "analysis_rule", "retirement")
    ]
    is_sell = bool(_SELL_INTENT_RE.search(raw))
    is_buy = bool(_BUY_INTENT_RE.search(raw))
    is_stage = bool(_STAGE_INTENT_RE.search(raw))

    flags: List[Dict[str, str]] = []
    matched_rules: List[Dict[str, Any]] = []
    seen_rule_ids: set[int] = set()
    valid_syms: List[str] = []

    def _add_rule(m: Dict[str, Any]) -> None:
        mid = int(m["id"])
        if mid in seen_rule_ids:
            return
        seen_rule_ids.add(mid)
        matched_rules.append(
            {
                "id": mid,
                "category": str(m.get("category") or ""),
                "title": str(m.get("title") or ""),
                "content": str(m.get("content") or "")[:360],
            }
        )

    foreign_rule = next(
        (m for m in rule_mems if "foreign" in f"{m.get('title','')} {m.get('content','')}".lower()),
        None,
    )

    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            if not _table_exists(aconn, "stocks"):
                return empty

            cand_unique = list(dict.fromkeys(raw_syms))[:6]
            stock_map: Dict[str, Dict[str, Any]] = {}
            if cand_unique:
                ph = ",".join("?" for _ in cand_unique)
                for r in aconn.execute(f"SELECT symbol, name, price, change_pct, composite_score FROM stocks WHERE symbol IN ({ph})", cand_unique).fetchall():
                    stock_map[str(r["symbol"]).upper()] = dict(r)
            valid_syms = list(stock_map.keys())
            if not valid_syms and not has_intent:
                return empty

            # Portfolio holdings + total value + Playbook caps
            holdings_by_sym: Dict[str, Dict[str, Any]] = {}
            holdings_count = 0
            total_value = 0.0
            if _table_exists(aconn, "portfolio_holdings"):
                h_rows = aconn.execute(
                    """
                    SELECT h.symbol, h.shares, h.avg_cost, h.sleeve, s.price
                    FROM portfolio_holdings h
                    LEFT JOIN stocks s ON s.symbol = h.symbol
                    WHERE h.shares > 0
                    """
                ).fetchall()
                holdings_count = len(h_rows)
                for hr in h_rows:
                    sym_h = str(hr["symbol"]).upper()
                    px = float(hr["price"] or hr["avg_cost"] or 0.0)
                    mv = max(0.0, float(hr["shares"] or 0.0) * px)
                    total_value += mv
                    holdings_by_sym[sym_h] = {
                        "shares": float(hr["shares"] or 0.0),
                        "market_value": mv,
                        "sleeve": str(hr["sleeve"] or "core").lower(),
                    }
            if _table_exists(aconn, "settings"):
                cash_row = aconn.execute("SELECT value FROM settings WHERE key = 'portfolio_cash' LIMIT 1").fetchone()
                if cash_row and cash_row["value"]:
                    try:
                        total_value += max(0.0, float(cash_row["value"]))
                    except (TypeError, ValueError):
                        pass

            max_holdings = 20
            max_core_w = 12.0
            max_swing_w = 8.0
            try:
                from ..apps.stocks.playbook import get_investor_profile

                prof = get_investor_profile(aconn)
                max_holdings = int(prof.get("max_holdings") or max_holdings)
                max_core_w = float(prof.get("max_core_weight_pct") or max_core_w)
                max_swing_w = float(prof.get("max_swing_weight_pct") or max_swing_w)
            except Exception:
                pass

            # Pre-Buy lookup
            prebuy_map: Dict[str, Dict[str, Any]] = {}
            if valid_syms and _table_exists(aconn, "prebuy_items"):
                ph = ",".join("?" for _ in valid_syms)
                for pr in aconn.execute(
                    f"SELECT symbol, stage, target_entry, stop_loss FROM prebuy_items WHERE symbol IN ({ph})",
                    valid_syms,
                ).fetchall():
                    prebuy_map[str(pr["symbol"]).upper()] = dict(pr)

            for sym in valid_syms:
                st = stock_map[sym]
                px = float(st.get("price") or 0.0)

                # 1. Rule memories mentioning this symbol directly
                sym_re = re.compile(rf"\b{re.escape(sym)}\b", re.IGNORECASE)
                for m in rule_mems:
                    blob = f"{m.get('title', '')} {m.get('content', '')}"
                    if sym_re.search(blob):
                        _add_rule(m)
                        if is_sell and ("never sell" in blob.lower() or "never-sell" in blob.lower()):
                            flags.append(
                                {
                                    "severity": "high",
                                    "rule_title": str(m["title"]),
                                    "message": f"You're asking about selling/trimming {sym}, which your saved rule marks as a core 'never sell' holding.",
                                    "source": "memory",
                                }
                            )

                # 2. Holdings cap check on new buys/stages
                if (is_buy or is_stage) and sym not in holdings_by_sym and holdings_count >= max_holdings:
                    flags.append(
                        {
                            "severity": "high",
                            "rule_title": "Playbook Holdings Cap",
                            "message": f"Portfolio is at {holdings_count}/{max_holdings} positions — opening {sym} requires a One-In / One-Out swap.",
                            "source": "playbook",
                        }
                    )

                # 3. Sleeve weight cap check when adding to an existing holding
                if is_buy and sym in holdings_by_sym and total_value > 0:
                    h_info = holdings_by_sym[sym]
                    weight_pct = (h_info["market_value"] / total_value) * 100.0
                    cap = max_swing_w if h_info["sleeve"] == "swing" else max_core_w
                    if weight_pct >= cap:
                        flags.append(
                            {
                                "severity": "high",
                                "rule_title": "Single-Stock Sleeve Cap",
                                "message": f"{sym} is already {weight_pct:.1f}% of total portfolio (cap: {cap:.1f}% for {h_info['sleeve']} sleeve).",
                                "source": "playbook",
                            }
                        )

                # 4. Chasing above Antechamber target entry
                pb = prebuy_map.get(sym)
                if pb and (is_buy or has_intent) and not is_sell:
                    te = float(pb.get("target_entry") or 0.0)
                    if te > 0 and px > te * 1.03:
                        pct_above = ((px - te) / te) * 100.0
                        flags.append(
                            {
                                "severity": "warn",
                                "rule_title": "Buy-Zone Discipline",
                                "message": f"{sym} is trading at ${px:.2f} (+{pct_above:.1f}% above your staged entry ${te:.2f}). Deliberate chase or wait for pullback?",
                                "source": "prebuy",
                            }
                        )

                # 5. Foreign stock exclusion rule
                if is_stage and foreign_rule is not None:
                    country = _lookup_stock_country(aconn, sym)
                    if country and country.lower() not in _US_COUNTRIES:
                        _add_rule(foreign_rule)
                        flags.append(
                            {
                                "severity": "high",
                                "rule_title": str(foreign_rule["title"]),
                                "message": f"{sym} is domiciled in {country} — conflicts with your saved Foreign Stock Exclusion rule for the Antechamber.",
                                "source": "memory",
                            }
                        )
    except Exception as exc:
        logger.debug("evaluate_playbook_pushback alpha check skipped: %s", exc)

    # Check open Decision Cards on matched symbols
    open_decs: List[Dict[str, Any]] = []
    if valid_syms:
        for d in list_decisions(conn, status="open", limit=50):
            if d.get("symbol") in valid_syms:
                open_decs.append(d)
                flags.append(
                    {
                        "severity": "warn",
                        "rule_title": "Open Decision Card",
                        "message": f"You already logged '{d['title']}' (review {d['review_at']}). Are you updating or overriding that call?",
                        "source": "decision",
                    }
                )

    return {
        "triggered": bool(flags or matched_rules),
        "symbols": valid_syms,
        "flags": flags[:6],
        "matched_rules": matched_rules[:5],
        "open_decisions": open_decs[:4],
    }


def format_pushback_for_prompt(
    conn: sqlite3.Connection,
    user_message: str,
    active_context: Optional[Dict[str, Any]] = None,
) -> str:
    res = evaluate_playbook_pushback(conn, user_message, active_context=active_context)
    flags = res.get("flags") or []
    if not flags:
        return ""
    lines = [
        f"  - [{str(f['severity']).upper()}] {f['rule_title']}: {f['message']}"
        for f in flags
    ]
    return (
        "Before agreeing with this move, explicitly challenge the user with these saved rules/decisions "
        "and ask whether they are making a deliberate exception:\n"
        + "\n".join(lines)
    )


# ---------------------------------------------------------------------------
# 7. Crisp 60-Second Morning Huddle
# ---------------------------------------------------------------------------

def build_morning_huddle(conn: sqlite3.Connection) -> Dict[str, Any]:
    et = _et_now()
    date_et = et.date().isoformat()
    greeting = "Good morning" if et.hour < 12 else ("Good afternoon" if et.hour < 18 else "Good evening")

    episodes = list_episodes(conn, limit=1)
    latest_episode = episodes[0] if episodes else None

    dreams = list_dreams(conn, limit=1)
    latest_dream = dreams[0] if dreams else None

    all_open_decs = list_decisions(conn, status="open", limit=40)
    due_decisions = [d for d in all_open_decs if d.get("is_due")][:3]

    handoffs = list_handoffs(conn, limit=8)
    recent_memos = [h for h in handoffs if h.get("status") == "done"][:2]

    fresh_briefs: List[Dict[str, Any]] = []
    fresh_nightmare: Optional[Dict[str, Any]] = None
    try:
        from .metis_sleep_v2 import list_nightmares, list_pocket_briefs

        brief_cutoff = (et.date() - timedelta(days=1)).isoformat()
        fresh_briefs = [
            b for b in list_pocket_briefs(conn, limit=12) if str(b.get("brief_date") or "") >= brief_cutoff
        ]
        nm_cutoff = (et.date() - timedelta(days=2)).isoformat()
        nms = list_nightmares(conn, limit=3)
        if nms and str(nms[0].get("run_date") or "") >= nm_cutoff:
            fresh_nightmare = nms[0]
    except Exception:
        pass

    open_tasks = list_tasks(conn, status="open", limit=20)
    overdue_count = sum(1 for t in open_tasks if t.get("is_overdue"))
    top_tasks = sorted(
        open_tasks,
        key=lambda t: (0 if t.get("is_overdue") else (1 if t.get("pinned_today") else 2), int(t.get("priority") or 2)),
    )[:3]

    alpha_movers: List[Dict[str, Any]] = []
    buy_zone_count = 0
    if not is_briefcase_standalone() and is_alpha_unlocked_in_context():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _table_exists(aconn, "portfolio_holdings") and _table_exists(aconn, "stocks"):
                    rows = aconn.execute(
                        """
                        SELECT h.symbol, s.price, s.change_pct
                        FROM portfolio_holdings h
                        JOIN stocks s ON s.symbol = h.symbol
                        WHERE h.shares > 0 AND s.change_pct IS NOT NULL
                        """
                    ).fetchall()
                    movers = []
                    for r in rows:
                        pct = float(r["change_pct"] or 0.0)
                        # stocks.change_pct is stored as a decimal or percent depending on source; normalize safely
                        pct_disp = pct * 100.0 if abs(pct) <= 0.35 else pct
                        if abs(pct_disp) >= 2.0:
                            movers.append(
                                {
                                    "symbol": str(r["symbol"]).upper(),
                                    "price": float(r["price"] or 0.0),
                                    "change_pct": round(pct_disp, 2),
                                }
                            )
                    movers.sort(key=lambda x: abs(x["change_pct"]), reverse=True)
                    alpha_movers = movers[:2]
                if _table_exists(aconn, "prebuy_items") and _table_exists(aconn, "stocks"):
                    bz_row = aconn.execute(
                        """
                        SELECT COUNT(*) FROM prebuy_items p
                        JOIN stocks s ON s.symbol = p.symbol
                        WHERE p.target_entry IS NOT NULL AND p.target_entry > 0
                          AND s.price IS NOT NULL AND s.price <= p.target_entry * 1.01
                        """
                    ).fetchone()
                    buy_zone_count = int(bz_row[0] or 0) if bz_row else 0
        except Exception:
            pass

    cross_suite = fetch_cross_suite_live_pulse(force=False)

    bullets: List[Dict[str, str]] = []
    spoken_parts: List[str] = [f"{greeting}, David."]

    if alpha_movers or buy_zone_count > 0:
        parts: List[str] = []
        if alpha_movers:
            parts.append(" · ".join(f"{m['symbol']} {m['change_pct']:+.1f}%" for m in alpha_movers))
        if buy_zone_count > 0:
            parts.append(f"{buy_zone_count} in buy zone")
        detail = " | ".join(parts)
        bullets.append(
            {
                "id": "huddle-alpha",
                "kind": "alpha",
                "label": "Alpha Tape",
                "detail": detail,
                "tone": "emerald",
                "action_hash": "#/prebuy" if buy_zone_count > 0 else "#/portfolio",
            }
        )
        spoken_parts.append(f"On Alpha: {detail.replace('|', 'and').replace('·', 'and')}.")

    if due_decisions:
        d0 = due_decisions[0]
        delta_txt = f" ({d0['symbol']} {d0['price_delta_pct']:+.1f}%)" if d0.get("price_delta_pct") is not None else ""
        bullets.append(
            {
                "id": "huddle-decisions",
                "kind": "decision",
                "label": f"{len(due_decisions)} Decision{'s' if len(due_decisions) != 1 else ''} Due",
                "detail": f"{d0['title']}{delta_txt}",
                "tone": "rose",
                "action_hash": "#/metis?tab=memory&sub=decisions",
            }
        )
        spoken_parts.append(f"You have {len(due_decisions)} decision review due, led by {d0['title']}.")

    if top_tasks:
        t0 = top_tasks[0]
        bullets.append(
            {
                "id": "huddle-tasks",
                "kind": "task",
                "label": f"{overdue_count} Overdue" if overdue_count > 0 else f"{len(open_tasks)} Open Todos",
                "detail": str(t0["title"]),
                "tone": "rose" if overdue_count > 0 else "amber",
                "action_hash": "#/metis?tab=tasks",
            }
        )
        if overdue_count > 0:
            spoken_parts.append(f"{overdue_count} overdue todo, starting with {t0['title']}.")

    if latest_dream and latest_dream.get("connections"):
        c0 = latest_dream["connections"][0]
        bullets.append(
            {
                "id": "huddle-dream",
                "kind": "dream",
                "label": "Overnight Dream",
                "detail": str(c0.get("title") or latest_dream["title"]),
                "tone": "violet",
                "action_hash": "#/metis?tab=memory&sub=dreams",
            }
        )
        spoken_parts.append(f"Overnight dream connection: {c0.get('title') or latest_dream['title']}.")
    elif latest_episode:
        cf = (latest_episode.get("carry_forward") or [latest_episode["title"]])[0]
        bullets.append(
            {
                "id": "huddle-episode",
                "kind": "episode",
                "label": "Last Episode",
                "detail": str(cf),
                "tone": "amber",
                "action_hash": "#/metis?tab=memory&sub=episodes",
            }
        )
        spoken_parts.append(f"Carrying forward from your last closeout: {cf}.")

    if fresh_briefs and len(bullets) < 5:
        brief_labels = [str(b.get("symbol") or b.get("title") or "").strip() for b in fresh_briefs[:3]]
        brief_detail = " · ".join(lbl for lbl in brief_labels if lbl)
        bullets.append(
            {
                "id": "huddle-pocket-briefs",
                "kind": "pocket_brief",
                "label": f"{len(fresh_briefs)} Pocket Brief{'s' if len(fresh_briefs) != 1 else ''}",
                "detail": brief_detail or fresh_briefs[0]["title"],
                "tone": "cyan",
                "action_hash": "#/metis?tab=memory&sub=episodes",
            }
        )
        spoken_parts.append(
            f"{len(fresh_briefs)} overnight pocket brief{'s' if len(fresh_briefs) != 1 else ''} ready: {brief_detail.replace('·', ', ')}."
        )

    if fresh_nightmare and len(bullets) < 5:
        bullets.append(
            {
                "id": "huddle-nightmare",
                "kind": "nightmare",
                "label": "Weekly Nightmare",
                "detail": str(fresh_nightmare["title"]),
                "tone": "rose",
                "action_hash": "#/metis?tab=memory&sub=dreams",
            }
        )

    if len(bullets) < 5:
        if recent_memos:
            bullets.append(
                {
                    "id": "huddle-memo",
                    "kind": "memo",
                    "label": "Desk Memo",
                    "detail": str(recent_memos[0]["title"]),
                    "tone": "cyan",
                    "action_hash": "#/metis?tab=memory&sub=handoffs",
                }
            )
        else:
            suite_parts: List[str] = []
            if cross_suite["cogworks"]["online"]:
                suite_parts.append(f"CogWorks {cross_suite['cogworks']['due_total']} due")
            if cross_suite["atlas"]["online"]:
                suite_parts.append(f"AdGuard {'on' if cross_suite['atlas']['adguard_protection'] else 'paused'}")
            if cross_suite["dude_page"]["online"]:
                suite_parts.append(f"{cross_suite['dude_page']['live_count']} live game(s)")
            if suite_parts:
                bullets.append(
                    {
                        "id": "huddle-suite",
                        "kind": "suite",
                        "label": "Suite Pulse",
                        "detail": " · ".join(suite_parts),
                        "tone": "cyan",
                        "action_hash": "#/metis?tab=memory&sub=episodes",
                    }
                )

    if len(spoken_parts) == 1:
        spoken_parts.append("All quiet across the suite — ready when you are.")

    spoken_script = " ".join(spoken_parts)[:520]
    summary_lines = [f"**{greeting} — 60s Huddle ({date_et})**"]
    for b in bullets[:5]:
        summary_lines.append(f"- **{b['label']}:** {b['detail']}")

    return {
        "date_et": date_et,
        "greeting": greeting,
        "latest_episode": latest_episode,
        "latest_dream": latest_dream,
        "pocket_briefs": fresh_briefs,
        "latest_nightmare": fresh_nightmare,
        "due_decisions": due_decisions,
        "recent_memos": recent_memos,
        "open_tasks": {
            "open_count": len(open_tasks),
            "overdue_count": overdue_count,
            "top_items": top_tasks,
        },
        "alpha_movers": alpha_movers,
        "buy_zone_count": buy_zone_count,
        "cross_suite": cross_suite,
        "bullets": bullets[:5],
        "spoken_script": spoken_script,
        "summary_markdown": "\n".join(summary_lines),
    }


# ---------------------------------------------------------------------------
# 8. Overview & Scheduled Cycle
# ---------------------------------------------------------------------------

def get_mnemosyne_overview(conn: sqlite3.Connection) -> Dict[str, Any]:
    from .metis_semantic import get_semantic_status
    from .metis_sleep_v2 import (
        get_vault_dir,
        list_hygiene_proposals,
        list_nightmares,
        list_playbooks,
        list_pocket_briefs,
    )

    cfg = get_metis_config(conn)
    decisions = list_decisions(conn, status="all", limit=50)
    due_count = sum(1 for d in decisions if d.get("is_due"))
    return {
        "episodes": list_episodes(conn, limit=14),
        "decisions": decisions,
        "due_decisions_count": due_count,
        "handoffs": list_handoffs(conn, limit=30),
        "dreams": list_dreams(conn, limit=14),
        "activity": list_activity_events(conn, hours=48, limit=25),
        "cross_suite": fetch_cross_suite_live_pulse(force=False),
        "pocket_briefs": list_pocket_briefs(conn, limit=12),
        "nightmares": list_nightmares(conn, limit=10),
        "hygiene_proposals": list_hygiene_proposals(conn, status="pending", limit=20),
        "playbooks": list_playbooks(conn),
        "semantic_status": get_semantic_status(conn),
        "vault_path": str(get_vault_dir()),
        "config": {
            "closeout_telegram_enabled": bool(cfg.get("closeout_telegram_enabled", False)),
            "dreaming_enabled": bool(cfg.get("dreaming_enabled", True)),
        },
    }


def run_mnemosyne_cycle(conn: sqlite3.Connection) -> str:
    """Periodic runner for the 4-stage Sleep Cycle, due decisions, 6 PM Closeout & Vault mirror."""
    from .metis_semantic import reindex_all_memories
    from .metis_sleep_v2 import (
        run_adversarial_nightmare,
        run_memory_hygiene_pass,
        run_sleep_pocket_briefs,
        sync_mnemosyne_vault,
    )

    et = _et_now()
    notes: List[str] = []

    due_n = emit_due_decision_nudges(conn)
    if due_n > 0:
        notes.append(f"{due_n} decision review(s) due")

    if 3 <= et.hour < 7:
        # Semantic CPU index refresh + typed Zettelkasten link classification
        try:
            r_idx = reindex_all_memories(conn)
            if r_idx.get("ok"):
                notes.append(f"Indexed {r_idx.get('indexed', 0)} vecs")
        except Exception:
            pass
        try:
            from .metis_zettel import classify_memory_links

            r_cls = classify_memory_links(conn, limit=12)
            if r_cls.get("classified", 0) > 0:
                notes.append(f"Typed {r_cls['classified']} link(s)")
        except Exception:
            pass

        # Stage 2: REM Grounded Dream (uses distant memory links)
        d_res = run_metis_dream(conn, force=False)
        if not d_res.get("skipped"):
            notes.append(f"Dream: {(d_res.get('dream') or {}).get('title', 'ok')}")

        # Stage 3: Sleep-Time Pocket Briefs
        try:
            b_res = run_sleep_pocket_briefs(conn, force=False)
            if b_res.get("created", 0) > 0:
                notes.append(f"{b_res['created']} pocket brief(s)")
        except Exception:
            pass

        # Weekly Sunday night: Stage 1 (NREM Hygiene) + Stage 4 (Adversarial Nightmare)
        if et.weekday() == 6:
            try:
                h_res = run_memory_hygiene_pass(conn, force=False)
                if h_res.get("created", 0) > 0:
                    notes.append(f"{h_res['created']} hygiene proposal(s)")
            except Exception:
                pass
            try:
                nm_res = run_adversarial_nightmare(conn, force=False)
                if not nm_res.get("skipped"):
                    notes.append(f"Nightmare: {(nm_res.get('nightmare') or {}).get('title', 'ok')}")
            except Exception:
                pass

    if et.hour >= 18:
        c_res = run_evening_closeout(conn, force=False)
        if not c_res.get("skipped"):
            notes.append(f"Closeout: {(c_res.get('episode') or {}).get('title', 'ok')}")
        try:
            v_res = sync_mnemosyne_vault(conn)
            if v_res.get("ok"):
                notes.append(f"Vault synced ({v_res.get('files_written', 0)} files)")
        except Exception:
            pass

    return " · ".join(notes) if notes else f"Idle ({et.strftime('%H:%M')} ET)"
