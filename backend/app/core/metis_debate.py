"""Two-Voice Debate Desk backend service (v1 ephemeral, hybrid flow) for Metis."""

from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import logging
import re
import sqlite3
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .alpha_lock import is_alpha_unlocked_in_context
from .database import register_schema_initializer
from .llm import call_gemini_json, call_local_loaded_json, resolve_gemini_api_key
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

_SEARXNG_URL = "http://127.0.0.1:8888/search"
_MAX_CONTEXT_CHARS = 7500
_VALID_MODES = {"stock", "briefcase", "open"}
_MD_CLEAN_RE = re.compile(r"[`*_#>~]+")
_MULTI_SPACE_RE = re.compile(r"\s+")

DEBATE_FOILS: Dict[str, Dict[str, Any]] = {
    "contrarian": {
        "id": "contrarian",
        "name": "The Contrarian",
        "subtitle": "Sharp Skeptic · Bear Case",
        "accent": "rose",
        "kokoro_voice": "bm_george",
        "orpheus_voice": "dan",
        "avatar_url": "/metis/debate-contrarian.png?v=2",
        "default_stance": "Skeptical Bear Case",
        "persona_prompt": (
            "You are The Contrarian, a razor-sharp British skeptic and bear-case analyst debating Metis. "
            "You probe valuation fragility, consensus blind spots, execution risk, hidden leverage, and "
            "base-rate disappointment. You are witty, incisive, never rude, and grounded in concrete evidence."
        ),
    },
    "realist": {
        "id": "realist",
        "name": "The Realist",
        "subtitle": "Macro & Geopolitics Pragmatist",
        "accent": "amber",
        "kokoro_voice": "am_fenrir",
        "orpheus_voice": "leo",
        "avatar_url": "/metis/debate-realist.png?v=2",
        "default_stance": "Hard-Nosed Realist Case",
        "persona_prompt": (
            "You are The Realist, a weathered geopolitics and macro strategist debating Metis. "
            "You focus on incentives, deterrence, supply chains, energy, second-order costs, and what "
            "decision-makers actually do under pressure rather than what they announce."
        ),
    },
    "futurist": {
        "id": "futurist",
        "name": "The Futurist",
        "subtitle": "Bold Optimist · Long Horizon",
        "accent": "violet",
        "kokoro_voice": "am_puck",
        "orpheus_voice": "zac",
        "avatar_url": "/metis/debate-futurist.png?v=2",
        "default_stance": "Bold Long-Horizon Case",
        "persona_prompt": (
            "You are The Futurist, an energetic systems architect and long-horizon optimist debating Metis. "
            "You spot compounding S-curves, cost-curve collapses, distribution shifts, and asymmetric upside "
            "that short-term skeptics miss—while still engaging directly with Metis's numbers."
        ),
    },
}

_FOIL_ORDER = ("contrarian", "realist", "futurist")


def init_metis_debate_schema(conn: sqlite3.Connection) -> None:
    """Idempotently initialize the saved Debate Desk table."""
    from .database import table_exists

    if table_exists(conn, "metis_debates"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_debates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            mode TEXT NOT NULL,
            topic TEXT NOT NULL,
            symbol TEXT NOT NULL DEFAULT '',
            theater TEXT NOT NULL DEFAULT '',
            foil_id TEXT NOT NULL,
            foil_json TEXT NOT NULL,
            metis_stance TEXT NOT NULL,
            opponent_stance TEXT NOT NULL,
            turns_json TEXT NOT NULL,
            verdict_json TEXT,
            context_summary TEXT NOT NULL DEFAULT '',
            sources_json TEXT NOT NULL DEFAULT '[]',
            model_used TEXT NOT NULL DEFAULT '',
            memory_saved INTEGER NOT NULL DEFAULT 0,
            telegram_sent INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_debates_updated ON metis_debates(updated_at DESC)"
    )


register_schema_initializer(init_metis_debate_schema)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_saved_debate(row: sqlite3.Row, *, include_full: bool = True) -> Dict[str, Any]:
    try:
        foil = json.loads(row["foil_json"] or "{}")
    except Exception:
        foil = {}
    try:
        turns = json.loads(row["turns_json"] or "[]")
        if not isinstance(turns, list):
            turns = []
    except Exception:
        turns = []
    try:
        verdict = json.loads(row["verdict_json"]) if row["verdict_json"] else None
    except Exception:
        verdict = None
    try:
        sources = json.loads(row["sources_json"] or "[]")
        if not isinstance(sources, list):
            sources = []
    except Exception:
        sources = []

    base: Dict[str, Any] = {
        "id": int(row["id"]),
        "title": str(row["title"] or ""),
        "mode": str(row["mode"] or "open"),
        "topic": str(row["topic"] or ""),
        "symbol": str(row["symbol"] or ""),
        "theater": str(row["theater"] or ""),
        "foil_id": str(row["foil_id"] or "contrarian"),
        "foil": foil,
        "metis_stance": str(row["metis_stance"] or ""),
        "opponent_stance": str(row["opponent_stance"] or ""),
        "turn_count": len(turns),
        "has_verdict": verdict is not None,
        "verdict_headline": str(verdict.get("headline") or "") if isinstance(verdict, dict) else "",
        "memory_saved": bool(row["memory_saved"]),
        "telegram_sent": bool(row["telegram_sent"]),
        "model_used": str(row["model_used"] or ""),
        "created_at": str(row["created_at"] or ""),
        "updated_at": str(row["updated_at"] or ""),
    }
    if include_full:
        base["turns"] = turns
        base["verdict"] = verdict
        base["context_summary"] = str(row["context_summary"] or "")
        base["sources"] = sources
    return base


def save_debate(
    conn: sqlite3.Connection,
    *,
    title: str,
    mode: str,
    topic: str,
    foil_id: str,
    metis_stance: str,
    opponent_stance: str,
    turns: List[Dict[str, Any]],
    context_summary: str = "",
    sources: Optional[List[str]] = None,
    verdict: Optional[Dict[str, Any]] = None,
    model_used: str = "",
    symbol: str = "",
    theater: str = "",
    debate_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Insert a new saved debate or update an existing saved debate in place."""
    init_metis_debate_schema(conn)
    m = _normalize_mode(mode)
    clean_topic = (topic or "").strip()[:400]
    clean_title = _clean_short(title or clean_topic or "Untitled Debate", max_chars=120)
    if not clean_topic:
        raise ValueError("Debate topic is required to save.")
    foil_full = _resolve_foil(foil_id, m, clean_topic)
    foil_public = {k: v for k, v in foil_full.items() if k != "persona_prompt"}
    now = _now_iso()
    turns_json = json.dumps(list(turns or []), ensure_ascii=False)
    verdict_json = json.dumps(verdict, ensure_ascii=False) if verdict else None
    sources_json = json.dumps(list(sources or []), ensure_ascii=False)
    clean_ctx = str(context_summary or "")[:_MAX_CONTEXT_CHARS]
    clean_sym = (symbol or "").upper().strip()[:20]
    clean_th = (theater or "").strip()[:80]
    clean_metis_stance = _clean_short(metis_stance or "Constructive Case", max_chars=60)
    clean_opp_stance = _clean_short(opponent_stance or foil_full["default_stance"], max_chars=60)
    clean_model = str(model_used or "")[:80]

    target_id: Optional[int] = None
    if debate_id is not None:
        existing = conn.execute(
            "SELECT id FROM metis_debates WHERE id = ? LIMIT 1",
            (int(debate_id),),
        ).fetchone()
        if existing:
            target_id = int(existing["id"])
            conn.execute(
                """
                UPDATE metis_debates
                SET title = ?, mode = ?, topic = ?, symbol = ?, theater = ?,
                    foil_id = ?, foil_json = ?, metis_stance = ?, opponent_stance = ?,
                    turns_json = ?, verdict_json = ?, context_summary = ?,
                    sources_json = ?, model_used = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    clean_title,
                    m,
                    clean_topic,
                    clean_sym,
                    clean_th,
                    foil_public["id"],
                    json.dumps(foil_public, ensure_ascii=False),
                    clean_metis_stance,
                    clean_opp_stance,
                    turns_json,
                    verdict_json,
                    clean_ctx,
                    sources_json,
                    clean_model,
                    now,
                    target_id,
                ),
            )
            conn.commit()

    if target_id is None:
        cur = conn.execute(
            """
            INSERT INTO metis_debates (
                title, mode, topic, symbol, theater, foil_id, foil_json,
                metis_stance, opponent_stance, turns_json, verdict_json,
                context_summary, sources_json, model_used,
                memory_saved, telegram_sent, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                clean_title,
                m,
                clean_topic,
                clean_sym,
                clean_th,
                foil_public["id"],
                json.dumps(foil_public, ensure_ascii=False),
                clean_metis_stance,
                clean_opp_stance,
                turns_json,
                verdict_json,
                clean_ctx,
                sources_json,
                clean_model,
                now,
                now,
            ),
        )
        conn.commit()
        target_id = int(cur.lastrowid)

    row = conn.execute("SELECT * FROM metis_debates WHERE id = ?", (target_id,)).fetchone()
    return _row_to_saved_debate(row, include_full=True)


def list_saved_debates(conn: sqlite3.Connection, limit: int = 30) -> List[Dict[str, Any]]:
    init_metis_debate_schema(conn)
    eff_limit = max(1, min(100, int(limit or 30)))
    rows = conn.execute(
        "SELECT * FROM metis_debates ORDER BY updated_at DESC, id DESC LIMIT ?",
        (eff_limit,),
    ).fetchall()
    return [_row_to_saved_debate(r, include_full=False) for r in rows]


def get_saved_debate(conn: sqlite3.Connection, debate_id: int) -> Optional[Dict[str, Any]]:
    init_metis_debate_schema(conn)
    row = conn.execute(
        "SELECT * FROM metis_debates WHERE id = ? LIMIT 1",
        (int(debate_id),),
    ).fetchone()
    if not row:
        return None
    return _row_to_saved_debate(row, include_full=True)


def delete_saved_debate(conn: sqlite3.Connection, debate_id: int) -> bool:
    init_metis_debate_schema(conn)
    cur = conn.execute("DELETE FROM metis_debates WHERE id = ?", (int(debate_id),))
    conn.commit()
    return cur.rowcount > 0


def save_verdict_to_memory(
    conn: sqlite3.Connection,
    *,
    title: str,
    topic: str,
    mode: str,
    foil_name: str,
    verdict: Dict[str, Any],
    debate_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Save a Debate Desk closing verdict into Metis Memory."""
    from .metis_db import create_memory

    m = _normalize_mode(mode)
    cat = "investing_rule" if m == "stock" else ("analysis_rule" if m == "briefcase" else "preference")
    clean_title = _clean_short(title or topic or "Debate Verdict", max_chars=96)
    headline = _clean_short(verdict.get("headline") or "", max_chars=180)
    metis_t = _clean_short(verdict.get("metis_takeaway") or "", max_chars=240)
    opp_t = _clean_short(verdict.get("opponent_takeaway") or "", max_chars=240)
    watch = _clean_short(verdict.get("key_watchpoint") or "", max_chars=240)
    opp_label = (foil_name or "Opponent").strip()

    content_lines = [
        f"Topic: {_clean_short(topic, max_chars=220)}",
        f"Verdict: {headline}" if headline else "",
        f"Metis: {metis_t}" if metis_t else "",
        f"{opp_label}: {opp_t}" if opp_t else "",
        f"Watchpoint: {watch}" if watch else "",
    ]
    mem_content = "\n".join(line for line in content_lines if line).strip()[:2000]
    mem = create_memory(
        conn,
        category=cat,
        title=f"Debate Verdict: {clean_title}"[:120],
        content=mem_content,
        importance=3,
        pinned=False,
        source="debate_desk",
    )

    if debate_id is not None:
        init_metis_debate_schema(conn)
        conn.execute(
            "UPDATE metis_debates SET memory_saved = 1, updated_at = ? WHERE id = ?",
            (_now_iso(), int(debate_id)),
        )
        conn.commit()

    try:
        from .metis_mnemosyne import create_decision

        create_decision(
            conn,
            title=f"Debate: {clean_title}"[:150],
            rationale=headline or watch or topic,
            source="debate",
            review_days=14,
            action_hash="#/metis?tab=debate",
            dedup_key=f"debate:{debate_id}" if debate_id is not None else "",
        )
    except Exception:
        pass

    return {"ok": True, "memory": mem, "debate_id": debate_id}


def send_verdict_to_telegram(
    conn: sqlite3.Connection,
    *,
    title: str,
    topic: str,
    foil_name: str,
    metis_stance: str,
    opponent_stance: str,
    verdict: Dict[str, Any],
    debate_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Send a clean HTML-escaped Debate Desk verdict digest to Telegram."""
    from .metis_telegram import send_telegram_push

    def _tg_text(val: Any, max_chars: int) -> str:
        s = _MULTI_SPACE_RE.sub(" ", str(val or "").strip()).strip()
        if len(s) > max_chars:
            s = s[:max_chars].rstrip() + "..."
        return html.escape(s)

    clean_title = _tg_text(title or topic or "Debate Verdict", 120)
    clean_foil = _tg_text((foil_name or "Opponent").strip(), 60)
    clean_ms = _tg_text(metis_stance or "Constructive Case", 60)
    clean_os = _tg_text(opponent_stance or "Counterpoint", 60)
    headline = _tg_text(verdict.get("headline") or "", 220)
    metis_t = _tg_text(verdict.get("metis_takeaway") or "", 260)
    opp_t = _tg_text(verdict.get("opponent_takeaway") or "", 260)
    watch = _tg_text(verdict.get("key_watchpoint") or "", 260)

    lines = [
        f"<b>Debate Verdict · {clean_title}</b>",
        f"<i>Metis ({clean_ms}) vs {clean_foil} ({clean_os})</i>",
        "",
        headline,
        "",
        f"<b>Metis:</b> {metis_t}",
        f"<b>{clean_foil}:</b> {opp_t}",
    ]
    if watch:
        lines.extend(["", f"<b>Watchpoint:</b> {watch}"])

    res = send_telegram_push(conn, "\n".join(lines).strip(), silent=False, parse_mode="HTML", preformatted_html=True)
    if res.get("ok") and debate_id is not None:
        init_metis_debate_schema(conn)
        conn.execute(
            "UPDATE metis_debates SET telegram_sent = 1, updated_at = ? WHERE id = ?",
            (_now_iso(), int(debate_id)),
        )
        conn.commit()
    return {**res, "debate_id": debate_id}


def _clean_spoken(text: Any, max_chars: int = 750) -> str:
    raw = str(text or "").strip()
    raw = _MD_CLEAN_RE.sub("", raw)
    raw = _MULTI_SPACE_RE.sub(" ", raw).strip()
    if len(raw) > max_chars:
        cut = raw.rfind(".", 0, max_chars)
        raw = raw[: cut + 1] if cut > 120 else raw[:max_chars].rstrip() + "..."
    return raw


def _clean_short(text: Any, max_chars: int = 120) -> str:
    return _clean_spoken(text, max_chars=max_chars)


def _normalize_mode(mode: Optional[str]) -> str:
    m = (mode or "open").strip().lower()
    return m if m in _VALID_MODES else "open"


def _resolve_foil(foil_id: Optional[str], mode: str, topic: str) -> Dict[str, Any]:
    fid = (foil_id or "").strip().lower()
    if fid in DEBATE_FOILS:
        return dict(DEBATE_FOILS[fid])
    return dict(DEBATE_FOILS[choose_default_foil(mode, topic)])


def list_debate_foils() -> List[Dict[str, Any]]:
    """Return public metadata for all 3 Debate Desk foils."""
    out: List[Dict[str, Any]] = []
    for fid in _FOIL_ORDER:
        f = DEBATE_FOILS[fid]
        out.append(
            {
                "id": f["id"],
                "name": f["name"],
                "subtitle": f["subtitle"],
                "accent": f["accent"],
                "kokoro_voice": f["kokoro_voice"],
                "orpheus_voice": f["orpheus_voice"],
                "avatar_url": f["avatar_url"],
                "default_stance": f["default_stance"],
            }
        )
    return out


def choose_default_foil(mode: str, topic: str) -> str:
    """Pick the best default foil for a debate mode and topic."""
    m = _normalize_mode(mode)
    t = (topic or "").lower()
    if m == "briefcase":
        return "realist"
    if m == "stock":
        return "contrarian"
    if any(k in t for k in ("war", "iran", "china", "taiwan", "ukraine", "nato", "oil", "sanction", "election", "fed", "tariff", "border", "russia", "israel", "korea")):
        return "realist"
    if any(k in t for k in ("ai", "robot", "future", "space", "agi", "model", "quantum", "fusion", "biotech", "local model", "open-weight", "software", "chip", "energy transition")):
        return "futurist"
    return "contrarian"


def _safe_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    from .database import table_exists

    return table_exists(conn, table_name)


def get_debate_launchers(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Return foils + 1-click Stock & Briefcase launchers, respecting Alpha PIN lock."""
    alpha_unlocked = bool(is_alpha_unlocked_in_context())
    stocks: List[Dict[str, Any]] = []
    theaters: List[Dict[str, Any]] = []

    if not is_briefcase_standalone():
        from ..apps.stocks.db import alpha_conn_for

        def _chg_pts(v: Any) -> Optional[float]:
            if v is None:
                return None
            fv = float(v)
            return round(fv * 100.0 if abs(fv) <= 0.50 else fv, 2)

        seen_syms = set()
        with alpha_conn_for(conn) as aconn:
            if _safe_table_exists(aconn, "stocks"):
                # Only pull personal holdings when Alpha is explicitly unlocked
                if alpha_unlocked and _safe_table_exists(aconn, "portfolio_holdings"):
                    try:
                        rows = aconn.execute(
                            """
                            SELECT h.symbol, s.name, s.price, s.change_pct, s.composite_score, s.signal_tier
                            FROM portfolio_holdings h
                            LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(h.symbol)
                            WHERE h.shares > 0
                            ORDER BY COALESCE(h.shares * COALESCE(s.price, h.avg_cost, 0), 0) DESC
                            LIMIT 6
                            """
                        ).fetchall()
                        for r in rows:
                            sym = str(r["symbol"] or "").upper().strip()
                            if not sym or sym in seen_syms:
                                continue
                            seen_syms.add(sym)
                            stocks.append(
                                {
                                    "symbol": sym,
                                    "name": str(r["name"] or sym)[:48],
                                    "price": round(float(r["price"]), 2) if r["price"] is not None else None,
                                    "change_pct": _chg_pts(r["change_pct"]),
                                    "composite_score": round(float(r["composite_score"]), 1) if r["composite_score"] is not None else None,
                                    "signal_tier": str(r["signal_tier"] or ""),
                                    "is_holding": True,
                                }
                            )
                    except Exception as exc:
                        logger.debug("Debate launchers holdings lookup skipped: %s", exc)

                # Fill remaining slots up to 8 with public watchlist/top-scored stocks (no personal data)
                if len(stocks) < 8:
                    try:
                        limit = 8 - len(stocks) + len(seen_syms)
                        rows = aconn.execute(
                            """
                            SELECT symbol, name, price, change_pct, composite_score, signal_tier
                            FROM stocks
                            WHERE COALESCE(is_benchmark, 0) = 0 AND price IS NOT NULL
                            ORDER BY COALESCE(in_watchlist, 0) DESC, COALESCE(composite_score, 0) DESC, symbol ASC
                            LIMIT ?
                            """,
                            (limit,),
                        ).fetchall()
                        for r in rows:
                            sym = str(r["symbol"] or "").upper().strip()
                            if not sym or sym in seen_syms:
                                continue
                            seen_syms.add(sym)
                            stocks.append(
                                {
                                    "symbol": sym,
                                    "name": str(r["name"] or sym)[:48],
                                    "price": round(float(r["price"]), 2) if r["price"] is not None else None,
                                    "change_pct": _chg_pts(r["change_pct"]),
                                    "composite_score": round(float(r["composite_score"]), 1) if r["composite_score"] is not None else None,
                                    "signal_tier": str(r["signal_tier"] or ""),
                                    "is_holding": False,
                                }
                            )
                            if len(stocks) >= 8:
                                break
                    except Exception as exc:
                        logger.debug("Debate launchers watchlist lookup skipped: %s", exc)

    if not is_alpha_standalone() and _safe_table_exists(conn, "sitroom_sitrep_cache"):
        try:
            rows = conn.execute(
                """
                SELECT theater, payload_json, generated_at
                FROM sitroom_sitrep_cache
                WHERE theater NOT IN ('global', 'pdb_global')
                ORDER BY generated_at DESC
                LIMIT 10
                """
            ).fetchall()
            seen_th = set()
            for r in rows:
                th = str(r["theater"] or "").strip()
                if not th or th in seen_th:
                    continue
                seen_th.add(th)
                try:
                    payload = json.loads(r["payload_json"] or "{}")
                except Exception:
                    payload = {}
                theaters.append(
                    {
                        "theater": th,
                        "name": str(payload.get("theater_name") or th.replace("_", " ").title())[:56],
                        "headline": str(payload.get("headline") or "")[:120],
                        "threat_level": str(payload.get("threat_level") or ""),
                    }
                )
                if len(theaters) >= 6:
                    break
        except Exception as exc:
            logger.debug("Debate launchers theater lookup skipped: %s", exc)

    return {
        "foils": list_debate_foils(),
        "stocks": stocks,
        "theaters": theaters,
        "alpha_unlocked": alpha_unlocked,
    }


def _searxng_search(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """Query local public SearXNG instance safely (never send private/personal data)."""
    q = (query or "").strip()[:240]
    if not q:
        return []
    url = f"{_SEARXNG_URL}?{urllib.parse.urlencode({'format': 'json', 'q': q})}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "credenza-debate-desk"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        results = data.get("results") or []
        out: List[Dict[str, str]] = []
        for item in results[:max_results]:
            if not isinstance(item, dict):
                continue
            title = _clean_short(item.get("title") or "", 110)
            snippet = _clean_spoken(item.get("content") or "", 260)
            src = _clean_short(item.get("url") or item.get("engine") or "", 120)
            if title or snippet:
                out.append({"title": title, "snippet": snippet, "source": src})
        return out
    except Exception as exc:
        logger.debug("Debate SearXNG lookup unavailable: %s", exc)
        return []


def gather_debate_context(
    conn: sqlite3.Connection,
    *,
    mode: str,
    topic: str,
    symbol: Optional[str] = None,
    theater: Optional[str] = None,
    use_web_search: bool = False,
) -> Dict[str, Any]:
    """Assemble grounded public (or unlocked-Alpha) context for a debate session."""
    m = _normalize_mode(mode)
    alpha_unlocked = bool(is_alpha_unlocked_in_context())
    chunks: List[str] = []
    sources: List[str] = []

    if m == "stock":
        sym = (symbol or "").upper().strip()
        if not sym:
            m_sym = re.search(r"\b([A-Z]{1,5})\b", topic or "")
            if m_sym:
                sym = m_sym.group(1)
        if sym and not is_briefcase_standalone():
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _safe_table_exists(aconn, "stocks"):
                    row = aconn.execute("SELECT * FROM stocks WHERE UPPER(symbol) = ? LIMIT 1", (sym,)).fetchone()
                    if row:
                        d = dict(row)
                        lines = [
                            f"Stock: {d.get('symbol')} ({d.get('name') or sym}) | Sector: {d.get('sector') or 'N/A'} | Industry: {d.get('industry') or 'N/A'}",
                            f"Price: {d.get('price')} | Day Chg%: {d.get('change_pct')} | 3M Perf%: {d.get('perf_3m')} | 52W Range: {d.get('week52_low')} - {d.get('week52_high')}",
                            f"Market Cap: {d.get('market_cap')} | Fwd P/E: {d.get('pe_fwd')} | Fwd PEG: {d.get('peg_fwd')} | P/CF: {d.get('price_to_cf')} | Fwd EPS Growth: {d.get('eps_growth_fwd')}",
                            f"Scores: Composite={d.get('composite_score')} ({d.get('signal_tier')}), Val={d.get('valuation_score')}, Growth={d.get('growth_score')}, Health={d.get('health_score')}, Tech={d.get('technical_score')}, Durability={d.get('durability_score')}",
                            f"Risk/Balance: Beta={d.get('beta_24m')} | Debt/FCF={d.get('debt_to_fcf')} | LT Debt/Cap={d.get('lt_debt_to_cap')} | Short Interest={d.get('short_interest')} | RSI-14={d.get('rsi_14')}",
                            f"Model Targets: Bear={d.get('model_bear_target')} | Base={d.get('model_base_target')} | Bull={d.get('model_bull_target')} | R/R={d.get('model_asymmetry_rr')} | Cycle Risk={d.get('cycle_risk_level')}",
                            f"Dividend: Yield TTM={d.get('yield_ttm')} | Fwd Yield={d.get('yield_fwd')} | Payout={d.get('payout_ratio')} | Next Earnings={d.get('next_earnings_date')}",
                        ]
                        chunks.append("\n".join(lines))
                        sources.append(f"Alpha Screener ({sym})")

                    if _safe_table_exists(aconn, "stock_company_profiles"):
                        pr = aconn.execute(
                            "SELECT profile_json FROM stock_company_profiles WHERE UPPER(symbol) = ? LIMIT 1",
                            (sym,),
                        ).fetchone()
                        if pr and pr["profile_json"]:
                            try:
                                pobj = json.loads(pr["profile_json"])
                                summary = str(pobj.get("description") or pobj.get("business_summary") or pobj.get("summary") or "")[:900]
                                if summary:
                                    chunks.append(f"Company Profile: {summary}")
                                    sources.append(f"Company Profile ({sym})")
                            except Exception:
                                pass

                    # Personal holding/prebuy data ONLY when Alpha is unlocked
                    if alpha_unlocked:
                        if _safe_table_exists(aconn, "portfolio_holdings"):
                            hr = aconn.execute(
                                "SELECT shares, avg_cost, stop_loss, price_target, target_weight_pct, sleeve, notes FROM portfolio_holdings WHERE UPPER(symbol) = ? LIMIT 1",
                                (sym,),
                            ).fetchone()
                            if hr and (hr["shares"] or 0) > 0:
                                chunks.append(
                                    f"David's Position (Alpha unlocked): shares={hr['shares']}, avg_cost={hr['avg_cost']}, "
                                    f"target={hr['price_target']}, stop_loss={hr['stop_loss']}, target_wt%={hr['target_weight_pct']}, "
                                    f"sleeve={hr['sleeve'] or 'core'}, thesis_notes={str(hr['notes'] or '')[:350]}"
                                )
                                sources.append(f"Alpha Position ({sym})")
                        if _safe_table_exists(aconn, "prebuy_items"):
                            pb = aconn.execute(
                                "SELECT stage, target_entry, stop_loss, price_target, notes FROM prebuy_items WHERE UPPER(symbol) = ? LIMIT 1",
                                (sym,),
                            ).fetchone()
                            if pb:
                                chunks.append(
                                    f"Pre-Buy Queue (Alpha unlocked): stage={pb['stage']}, target_entry={pb['target_entry']}, "
                                    f"stop_loss={pb['stop_loss']}, target={pb['price_target']}, notes={str(pb['notes'] or '')[:250]}"
                                )
                                sources.append(f"Pre-Buy ({sym})")

    elif m == "briefcase":
        th_key = (theater or "").strip()
        if _safe_table_exists(conn, "sitroom_sitrep_cache"):
            row = None
            if th_key:
                row = conn.execute(
                    "SELECT theater, payload_json, generated_at FROM sitroom_sitrep_cache WHERE theater = ? LIMIT 1",
                    (th_key,),
                ).fetchone()
            if not row and topic:
                q_low = topic.lower()
                for cand in conn.execute("SELECT theater, payload_json, generated_at FROM sitroom_sitrep_cache").fetchall():
                    if str(cand["theater"]).lower() in q_low:
                        row = cand
                        break
                    try:
                        p = json.loads(cand["payload_json"] or "{}")
                        tname = str(p.get("theater_name") or "").lower()
                        if tname and any(tok in q_low for tok in tname.split() if len(tok) > 3):
                            row = cand
                            break
                    except Exception:
                        pass
            if not row:
                row = conn.execute(
                    "SELECT theater, payload_json, generated_at FROM sitroom_sitrep_cache WHERE theater = 'global' LIMIT 1"
                ).fetchone()
            if row:
                try:
                    p = json.loads(row["payload_json"] or "{}")
                    th_key = str(row["theater"])
                    lines = [
                        f"Theater: {p.get('theater_name') or th_key} | Threat Level: {p.get('threat_level')} | Trajectory: {p.get('escalation_trajectory')}",
                        f"Headline: {p.get('headline')}",
                        f"Executive Summary: {str(p.get('executive_summary') or '')[:1200]}",
                    ]
                    devs = p.get("key_developments") or []
                    if devs:
                        lines.append("Key Developments: " + " | ".join(str(x)[:200] for x in devs[:5]))
                    watch = p.get("watchouts_72h") or []
                    if watch:
                        lines.append("72h Watchouts: " + " | ".join(str(x)[:160] for x in watch[:4]))
                    mkt = p.get("market_implications") or []
                    if mkt:
                        if isinstance(mkt, list):
                            lines.append("Market Implications: " + " | ".join(str(x)[:160] for x in mkt[:4]))
                        else:
                            lines.append(f"Market Implications: {str(mkt)[:400]}")
                    chunks.append("\n".join(lines))
                    sources.append(f"Briefcase SitRep ({p.get('theater_name') or th_key})")
                except Exception:
                    pass

        if _safe_table_exists(conn, "sitroom_snapshot_cache"):
            prow = conn.execute(
                "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = 'polymarket_markets' LIMIT 1"
            ).fetchone()
            if prow and prow["payload_json"]:
                try:
                    mkts = json.loads(prow["payload_json"])
                    if isinstance(mkts, list):
                        matched = [
                            mk for mk in mkts
                            if isinstance(mk, dict)
                            and (
                                (th_key and str(mk.get("theater") or "") == th_key)
                                or (topic and any(w in str(mk.get("question") or mk.get("title") or "").lower() for w in topic.lower().split() if len(w) > 4))
                            )
                        ][:6]
                        if matched:
                            plines = [
                                f"- {mk.get('question') or mk.get('title')} => YES {mk.get('yes_prob')}% (24h {mk.get('change_24h_pts')} pts)"
                                for mk in matched
                            ]
                            chunks.append("Polymarket Odds:\n" + "\n".join(plines))
                            sources.append("Polymarket Odds")
                except Exception:
                    pass

            rrow = conn.execute(
                "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles' LIMIT 1"
            ).fetchone()
            if rrow and rrow["payload_json"]:
                try:
                    robj = json.loads(rrow["payload_json"])
                    arts = robj.get("articles") if isinstance(robj, dict) else []
                    kws = [w for w in re.split(r"[^a-z0-9]+", (topic or "").lower()) if len(w) > 4]
                    if th_key:
                        kws.extend([w for w in th_key.lower().split("_") if len(w) > 3])
                    matched_a = []
                    for a in (arts or []):
                        if not isinstance(a, dict):
                            continue
                        blob = f"{a.get('title') or ''} {a.get('summary') or ''} {a.get('theater') or ''}".lower()
                        if (th_key and str(a.get("theater") or "") == th_key) or (kws and any(k in blob for k in kws)):
                            matched_a.append(a)
                        if len(matched_a) >= 6:
                            break
                    if matched_a:
                        alines = [
                            f"- [{a.get('source') or 'OSINT'}] {str(a.get('title') or '')[:150]}"
                            for a in matched_a
                        ]
                        chunks.append("Recent OSINT Wire:\n" + "\n".join(alines))
                        sources.append("Briefcase OSINT Wire")
                except Exception:
                    pass

    # AI Diffusion Monitor context (public macro/sector telemetry, safe to share in stock/general debates)
    if m in ("stock", "general") and not is_briefcase_standalone():
        try:
            from ..apps.stocks.ai_diffusion import get_cached_ai_diffusion, summarize_ai_diffusion_for_ai
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                diff = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(aconn))
            if diff:
                d_lines = [
                    f"AI Diffusion Monitor: Regime={diff.get('regime')} ({diff.get('composite_score')}/100) | Pillars={diff.get('pillar_scores')}",
                    f"Census BTOS ({diff.get('btos_period')}): Business AI={diff.get('btos_business_ai_pct')}%, Employee GenAI={diff.get('btos_employee_genai_pct')}%, 6M Intent={diff.get('btos_intent_6m_pct')}%, Non-Tech Median={diff.get('btos_non_tech_median_pct')}%",
                    f"FRED: BizApps YoY={diff.get('biz_apps_yoy_pct')}%, HighProp YoY={diff.get('high_propensity_apps_yoy_pct')}%, LaborProd YoY={diff.get('labor_productivity_yoy_pct')}%, ElecOrders YoY={diff.get('electronics_orders_yoy_pct')}%, PowerIP YoY={diff.get('power_generation_yoy_pct')}%",
                    f"Baskets: Hyperscaler CapEx=${diff.get('hyperscaler_capex_ttm_b')}B ({diff.get('hyperscaler_capex_yoy_pct')}% YoY) vs SaaS Rev={diff.get('saas_rev_yoy_pct')}% YoY (Spread={diff.get('capex_monetization_spread_pp')} pp), SMB={diff.get('smb_rev_yoy_pct')}%, Gig={diff.get('gig_rev_yoy_pct')}%, EdgeHW={diff.get('edge_hw_rev_yoy_pct')}%",
                    f"4-Layer 3M Returns: {diff.get('layers_3m_pct')} | L3-Infra Spread={diff.get('diffusion_rotation_spread_3m')} pp",
                ]
                if diff.get("info_payrolls_yoy_pct") is not None or diff.get("bachelors_unemp_pct") is not None:
                    d_lines.append(
                        f"White-Collar AI Labor ({diff.get('white_collar_status')}): USINFO YoY={diff.get('info_payrolls_yoy_pct')}%, USPBS YoY={diff.get('prof_services_yoy_pct')}%, Bach+ Unemp={diff.get('bachelors_unemp_pct')}% vs U-3={diff.get('headline_unemp_pct')}%"
                    )
                if diff.get("divergences"):
                    d_lines.append("Divergences: " + " | ".join(diff["divergences"]))
                chunks.append("\n".join(d_lines))
                sources.append("Alpha AI Diffusion")
        except Exception:
            pass
        try:
            from ..apps.stocks.db import alpha_conn_for
            from ..apps.stocks.macro_engine import get_cached_macro_horizon

            with alpha_conn_for(conn) as aconn:
                msnap = get_cached_macro_horizon(aconn)
            if isinstance(msnap, dict):
                pscores = {
                    str(p.get("key")): p.get("score")
                    for p in (msnap.get("pillars") or [])
                    if isinstance(p, dict) and p.get("key")
                }
                divs = [str(d.get("title") or "") for d in (msnap.get("divergences") or [])[:5] if isinstance(d, dict) and d.get("title")]
                m_lines = [
                    f"Macro Horizon: Quadrant={msnap.get('quadrant')} (Score={msnap.get('composite_score')}, Growth={msnap.get('growth_axis')}, Inflation={msnap.get('inflation_axis')}) | Pillars={pscores}",
                ]
                if divs:
                    m_lines.append("Macro Divergences: " + " | ".join(divs))
                lp = msnap.get("labor_pulse")
                if isinstance(lp, dict):
                    m_lines.append(
                        f"Labor & Wages ({lp.get('status')}, {lp.get('score')}): "
                        f"Claims={lp.get('claims_k')}k, Cont={lp.get('continued_claims_m')}M, U-3={lp.get('unemp_pct')}%, "
                        f"Sahm={lp.get('sahm')}, TempHelp YoY={lp.get('temp_help_yoy_pct')}%, "
                        f"Quits={lp.get('jolts_quits_pct')}%, Openings={lp.get('jolts_openings_m')}M, Wages YoY={lp.get('wage_yoy_pct')}%"
                    )
                chunks.append("\n".join(m_lines))
                sources.append("Alpha Macro Horizon")
        except Exception:
            pass
        try:
            from ..apps.stocks.ai_credit import get_cached_ai_credit, summarize_ai_credit_for_ai
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                cred = summarize_ai_credit_for_ai(get_cached_ai_credit(aconn))
            if cred:
                c_lines = [
                    f"AI Private Credit Monitor: Regime={cred.get('regime')} ({cred.get('composite_score')}/100) | Tracked=${cred.get('total_tracked_b')}B ({cred.get('deal_count')} deals) | BDC P/NAV={cred.get('bdc_median_price_to_nav')}",
                ]
                if cred.get("signals"):
                    c_lines.append("Credit Signals: " + " | ".join(cred["signals"]))
                chunks.append("\n".join(c_lines))
                sources.append("Alpha AI Credit")
        except Exception:
            pass

    # Public web search (never pass private/financial data)
    if use_web_search and topic:
        public_query = f"{symbol} stock news analysis" if (m == "stock" and symbol) else topic
        web_hits = _searxng_search(public_query, max_results=5)
        if web_hits:
            wlines = [f"- {h['title']}: {h['snippet']}" for h in web_hits]
            chunks.append("Public Web Search Context:\n" + "\n".join(wlines))
            sources.append("SearXNG Web Search")

    context_summary = "\n\n".join(c for c in chunks if c).strip()
    if len(context_summary) > _MAX_CONTEXT_CHARS:
        context_summary = context_summary[:_MAX_CONTEXT_CHARS].rstrip()

    return {
        "context_summary": context_summary,
        "sources": sources,
    }


def _call_debate_llm_json(
    conn: sqlite3.Connection,
    prompt: str,
    *,
    temperature: float = 0.5,
) -> Tuple[Dict[str, Any], str]:
    """Call Gemini (or configured app route), explicitly falling back to local loaded model once."""
    api_key = resolve_gemini_api_key(conn)
    try:
        parsed = call_gemini_json(api_key, prompt, temperature=temperature, timeout=90)
        model_used = str(parsed.get("_model") or "gemini")
        return parsed, model_used
    except Exception as gemini_exc:
        logger.warning("Debate LLM primary call failed (%s); attempting local fallback.", gemini_exc)
        parsed, local_model = call_local_loaded_json(conn, prompt, temperature=temperature, timeout=90)
        return parsed, local_model


def _normalize_turns(
    raw_turns: Any,
    *,
    expected_speakers: List[str],
    turn_offset: int,
    foil_name: str,
) -> List[Dict[str, Any]]:
    """Normalize LLM turn list into clean strictly alternating spoken turns."""
    out: List[Dict[str, Any]] = []
    items = raw_turns if isinstance(raw_turns, list) else []
    for idx, speaker in enumerate(expected_speakers):
        raw = items[idx] if idx < len(items) and isinstance(items[idx], dict) else {}
        text = _clean_spoken(raw.get("text") or raw.get("spoken_text") or raw.get("content") or "", max_chars=700)
        if not text:
            continue
        key_point = _clean_short(raw.get("key_point") or raw.get("point") or "", max_chars=100)
        if not key_point:
            first_sent = text.split(".")[0].strip()
            key_point = first_sent[:95] + ("..." if len(first_sent) > 95 else "")
        out.append(
            {
                "id": f"t-{turn_offset + idx + 1}",
                "turn_index": turn_offset + idx,
                "speaker": speaker,
                "speaker_name": "Metis" if speaker == "metis" else foil_name,
                "text": text,
                "key_point": key_point,
            }
        )
    if len(out) < len(expected_speakers):
        raise ValueError(f"LLM returned {len(out)} valid debate turns; expected {len(expected_speakers)}.")
    return out


def _format_history_block(history: List[Dict[str, Any]], foil_name: str) -> str:
    if not history:
        return "(no prior turns)"
    lines: List[str] = []
    for h in history[-10:]:
        if not isinstance(h, dict):
            continue
        sp = str(h.get("speaker") or "").lower()
        label = "Metis" if sp == "metis" else ("David (Moderator)" if sp == "user" else foil_name)
        txt = _clean_spoken(h.get("text") or "", max_chars=520)
        if txt:
            lines.append(f"{label}: {txt}")
    return "\n".join(lines) or "(no prior turns)"


def start_debate(
    conn: sqlite3.Connection,
    *,
    mode: str = "open",
    topic: str = "",
    symbol: Optional[str] = None,
    theater: Optional[str] = None,
    foil_id: Optional[str] = None,
    use_web_search: bool = False,
) -> Dict[str, Any]:
    """Start a fresh 4-turn opening clash between Metis and a chosen foil."""
    m = _normalize_mode(mode)
    clean_topic = (topic or "").strip()
    if m == "stock" and symbol and not clean_topic:
        clean_topic = f"Bull vs. Bear case on {symbol.upper().strip()}"
    elif m == "briefcase" and theater and not clean_topic:
        clean_topic = f"Outlook & risks in {theater.replace('_', ' ').title()}"
    if not clean_topic:
        raise ValueError("Please provide a debate topic, stock symbol, or theater.")

    foil = _resolve_foil(foil_id, m, clean_topic)
    ctx = gather_debate_context(
        conn,
        mode=m,
        topic=clean_topic,
        symbol=symbol,
        theater=theater,
        use_web_search=use_web_search,
    )
    context_block = ctx["context_summary"] or "(No external dossier attached; reason from first principles and be candid about uncertainty.)"

    stance_hint = (
        "For stock debates, Metis typically takes the constructive Bull Case (with disciplined guardrails) while The Contrarian takes the sharp Bear Case—or invert if the topic explicitly asks."
        if m == "stock"
        else "Assign sharp, genuinely contrasting stances so the exchange has real intellectual friction."
    )

    prompt = (
        "You are scripting the opening 4-turn clash of 'Debate Desk', a live two-voice audio debate inside Credenza.\n"
        f"Topic: {clean_topic}\n"
        f"Mode: {m}\n"
        "Debater 1 — Metis: David's sharp, warm, analytical Chief-of-Staff AI. Synthesizes evidence cleanly, stays balanced yet decisive, and speaks in crisp broadcast prose.\n"
        f"Debater 2 — {foil['name']} ({foil['subtitle']}): {foil['persona_prompt']}\n"
        f"{stance_hint}\n\n"
        "GROUNDING CONTEXT (cite only facts present here — never invent numbers, prices, or percentages):\n"
        f"{context_block}\n\n"
        "RULES:\n"
        "- Generate EXACTLY 4 alternating turns in order: metis, opponent, metis, opponent.\n"
        "- Each turn MUST be 45 to 75 words of punchy, natural spoken dialogue meant to be read aloud by TTS.\n"
        "- NO markdown, NO bullet points, NO asterisks, NO stage directions, NO URLs.\n"
        "- Each turn directly engages and rebuts the previous speaker.\n\n"
        "Return STRICT JSON with exact shape:\n"
        "{\n"
        '  "title": "<short catchy debate title, <= 60 chars>",\n'
        '  "metis_stance": "<2 to 4 word stance badge>",\n'
        '  "opponent_stance": "<2 to 4 word stance badge>",\n'
        '  "turns": [\n'
        '    {"speaker": "metis", "text": "<45-75 spoken words>", "key_point": "<= 90 chars crisp claim"},\n'
        '    {"speaker": "opponent", "text": "<45-75 spoken words>", "key_point": "<= 90 chars crisp claim"},\n'
        '    {"speaker": "metis", "text": "<45-75 spoken words>", "key_point": "<= 90 chars crisp claim"},\n'
        '    {"speaker": "opponent", "text": "<45-75 spoken words>", "key_point": "<= 90 chars crisp claim"}\n'
        "  ]\n"
        "}"
    )

    parsed, model_used = _call_debate_llm_json(conn, prompt, temperature=0.55)
    turns = _normalize_turns(
        parsed.get("turns"),
        expected_speakers=["metis", "opponent", "metis", "opponent"],
        turn_offset=0,
        foil_name=foil["name"],
    )

    return {
        "title": _clean_short(parsed.get("title") or clean_topic, max_chars=72),
        "mode": m,
        "topic": clean_topic,
        "foil": {k: v for k, v in foil.items() if k != "persona_prompt"},
        "metis_stance": _clean_short(parsed.get("metis_stance") or "Constructive Case", max_chars=40),
        "opponent_stance": _clean_short(parsed.get("opponent_stance") or foil["default_stance"], max_chars=40),
        "turns": turns,
        "context_summary": ctx["context_summary"],
        "sources": ctx["sources"],
        "model_used": model_used,
    }


def continue_debate(
    conn: sqlite3.Connection,
    *,
    topic: str,
    mode: str = "open",
    foil_id: Optional[str] = None,
    metis_stance: str = "Constructive Case",
    opponent_stance: str = "",
    context_summary: str = "",
    history: Optional[List[Dict[str, Any]]] = None,
    user_steer: str = "",
) -> Dict[str, Any]:
    """Generate the next 2 alternating turns (metis, opponent), optionally reacting to David's steer."""
    m = _normalize_mode(mode)
    foil = _resolve_foil(foil_id, m, topic)
    hist = list(history or [])
    opp_stance = opponent_stance.strip() or foil["default_stance"]
    steer_clean = _clean_spoken(user_steer, max_chars=400)
    turn_offset = len([h for h in hist if isinstance(h, dict) and h.get("speaker") in ("metis", "opponent")])

    steer_line = (
        f'David just chimed in from the moderator desk: "{steer_clean}" — BOTH debaters must address David\'s steer directly while defending their stance!'
        if steer_clean
        else "Keep sparring: escalate the clash with fresh angles, sharper rebuttals, and zero repetition of earlier phrasing."
    )

    prompt = (
        "You are continuing a live two-voice audio debate on 'Debate Desk'.\n"
        f"Topic: {topic}\n"
        f"Metis stance: {metis_stance}\n"
        f"{foil['name']} ({foil['subtitle']}) stance: {opp_stance}\n"
        f"{foil['name']} persona: {foil['persona_prompt']}\n\n"
        "GROUNDING CONTEXT (do not invent numbers outside this block):\n"
        f"{(context_summary or '(none)')[:5000]}\n\n"
        "TRANSCRIPT SO FAR:\n"
        f"{_format_history_block(hist, foil['name'])}\n\n"
        f"MODERATOR DIRECTION: {steer_line}\n\n"
        "RULES:\n"
        "- Generate EXACTLY 2 alternating turns: metis, then opponent.\n"
        "- Each turn MUST be 45 to 75 words of punchy spoken dialogue (NO markdown, NO bullets, NO asterisks, NO URLs).\n\n"
        "Return STRICT JSON:\n"
        "{\n"
        '  "turns": [\n'
        '    {"speaker": "metis", "text": "<45-75 spoken words>", "key_point": "<= 90 chars"},\n'
        '    {"speaker": "opponent", "text": "<45-75 spoken words>", "key_point": "<= 90 chars"}\n'
        "  ]\n"
        "}"
    )

    parsed, model_used = _call_debate_llm_json(conn, prompt, temperature=0.55)
    turns = _normalize_turns(
        parsed.get("turns"),
        expected_speakers=["metis", "opponent"],
        turn_offset=turn_offset,
        foil_name=foil["name"],
    )
    return {
        "turns": turns,
        "model_used": model_used,
    }


def verdict_debate(
    conn: sqlite3.Connection,
    *,
    topic: str,
    mode: str = "open",
    foil_id: Optional[str] = None,
    metis_stance: str = "Constructive Case",
    opponent_stance: str = "",
    context_summary: str = "",
    history: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Generate 2 closing statements plus a neutral executive verdict card."""
    m = _normalize_mode(mode)
    foil = _resolve_foil(foil_id, m, topic)
    hist = list(history or [])
    opp_stance = opponent_stance.strip() or foil["default_stance"]
    turn_offset = len([h for h in hist if isinstance(h, dict) and h.get("speaker") in ("metis", "opponent")])

    prompt = (
        "Wrap up this live two-voice audio debate on 'Debate Desk' with crisp closing statements and a balanced Verdict Card.\n"
        f"Topic: {topic}\n"
        f"Metis stance: {metis_stance}\n"
        f"{foil['name']} ({foil['subtitle']}) stance: {opp_stance}\n"
        f"{foil['name']} persona: {foil['persona_prompt']}\n\n"
        "GROUNDING CONTEXT:\n"
        f"{(context_summary or '(none)')[:5000]}\n\n"
        "TRANSCRIPT SO FAR:\n"
        f"{_format_history_block(hist, foil['name'])}\n\n"
        "RULES:\n"
        "- Generate EXACTLY 2 short closing spoken turns: metis, then opponent (35 to 60 words each, NO markdown/asterisks/bullets).\n"
        "- Also return a crisp verdict summary object.\n\n"
        "Return STRICT JSON:\n"
        "{\n"
        '  "turns": [\n'
        '    {"speaker": "metis", "text": "<35-60 spoken words closing>", "key_point": "<= 90 chars"},\n'
        '    {"speaker": "opponent", "text": "<35-60 spoken words closing>", "key_point": "<= 90 chars"}\n'
        "  ],\n"
        '  "verdict": {\n'
        '    "headline": "<sharp 1-sentence synthesis, <= 120 chars>",\n'
        '    "metis_takeaway": "<strongest point from Metis, <= 160 chars>",\n'
        '    "opponent_takeaway": "<strongest point from foil, <= 160 chars>",\n'
        '    "key_watchpoint": "<single concrete catalyst/metric to watch next, <= 160 chars>"\n'
        "  }\n"
        "}"
    )

    parsed, model_used = _call_debate_llm_json(conn, prompt, temperature=0.4)
    turns = _normalize_turns(
        parsed.get("turns"),
        expected_speakers=["metis", "opponent"],
        turn_offset=turn_offset,
        foil_name=foil["name"],
    )
    raw_v = parsed.get("verdict") if isinstance(parsed.get("verdict"), dict) else {}
    verdict = {
        "headline": _clean_short(raw_v.get("headline") or f"Debate closed: {topic}", max_chars=140),
        "metis_takeaway": _clean_short(raw_v.get("metis_takeaway") or turns[0]["key_point"], max_chars=180),
        "opponent_takeaway": _clean_short(raw_v.get("opponent_takeaway") or turns[1]["key_point"], max_chars=180),
        "key_watchpoint": _clean_short(raw_v.get("key_watchpoint") or "Track the next major data release or catalyst.", max_chars=180),
    }
    return {
        "turns": turns,
        "verdict": verdict,
        "model_used": model_used,
    }
