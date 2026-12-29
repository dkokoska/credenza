"""Live Co-Watch silent footnote analyzer for Metis (local Whisper CPU chunks -> grounded cards)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sqlite3
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from .alpha_lock import is_alpha_unlocked_in_context
from .llm import call_gemini_json, call_local_loaded_json, resolve_gemini_api_key
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"\$[A-Za-z]{1,5}\b|\b[A-Z]{2,5}\b")
_STOPWORDS = {
    "A", "I", "IT", "ON", "IN", "AT", "BY", "TO", "OF", "OR", "AS", "IS", "BE", "DO", "GO", "SO",
    "UP", "US", "WE", "HE", "ALL", "AND", "ARE", "BIG", "BUT", "CAN", "DAY", "FOR", "GET", "HAS",
    "HER", "HIM", "HIS", "HOW", "LOW", "NEW", "NOT", "NOW", "OLD", "ONE", "OUR", "OUT", "RUN",
    "SAY", "SEE", "SHE", "THE", "TOO", "TOP", "TWO", "USE", "WAS", "WAY", "WHO", "WHY", "YOU",
    "YES", "OK", "NO", "AI", "TV", "UK", "EU", "UN", "CEO", "CFO", "IPO", "ETF", "GDP", "CPI",
    "FED", "SEC", "USD", "YOY", "QOQ", "BPS", "EPS", "PE", "EST", "EDT", "PST", "UTC", "LIVE",
    "NEWS", "WHAT", "WHEN", "THIS", "THAT", "WITH", "FROM", "HAVE", "BEEN", "WILL", "JUST",
    "INTO", "OVER", "MORE", "THAN", "THEM", "THEY", "YOUR", "HERE", "SOME", "VERY", "GOOD",
    "HIGH", "LONG", "REAL", "BACK", "LOOK", "MAKE", "TAKE", "TIME", "YEAR", "ALSO", "LIKE",
    "NEXT", "DOWN", "MOST", "MUCH", "EVEN", "ONLY", "WELL", "STILL", "MAYBE", "ABOUT", "THINK",
    "GOING", "RIGHT", "KNOW", "MEAN", "KIND", "TALK", "SHOW", "VIDEO", "WAIT", "YEAH", "OKAY",
    "OH", "UH", "UM", "IF", "MY", "ME", "AN", "AM", "PM",
}

_THEATER_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "iran": ("iran", "tehran", "hormuz", "strait of hormuz", "middle east", "persian gulf"),
    "ukraine": ("ukraine", "kyiv", "russia", "kremlin", "putin", "donbas", "crimea", "nato"),
    "taiwan": ("taiwan", "taipei", "beijing", "xi jinping", "south china sea", "indo-pacific"),
    "red_sea": ("red sea", "houthi", "yemen", "bab el-mandeb", "suez"),
    "gaza": ("gaza", "israel", "idf", "hamas", "hezbollah", "lebanon", "west bank"),
    "korea": ("north korea", "pyongyang", "kim jong", "korean peninsula"),
    "china": ("china", "chinese", "beijing", "prc", "tariff", "tariffs"),
}


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table_name,),
    ).fetchone()
    return row is not None


def _clean_text(val: Any, max_chars: int = 220) -> str:
    s = " ".join(str(val or "").split()).strip()
    if len(s) > max_chars:
        cut = s.rfind(".", 0, max_chars)
        s = s[: cut + 1] if cut > 40 else s[:max_chars].rstrip() + "..."
    return s


def _ensure_debate_topic(debate_hash: str, fallback_topic: str) -> str:
    h = str(debate_hash or "").strip()
    if not h:
        return ""
    if not re.search(r"[?&]topic=", h):
        sep = "&" if "?" in h else "?"
        h = f"{h}{sep}topic={urllib.parse.quote(_clean_text(fallback_topic, 120))}"
    return h


def _match_stocks(
    conn: sqlite3.Connection,
    chunk_text: str,
    alpha_unlocked: bool,
) -> List[Dict[str, Any]]:
    if is_briefcase_standalone():
        return []
    from ..apps.stocks.db import alpha_conn_for

    matched: List[Dict[str, Any]] = []
    seen_syms: set[str] = set()
    raw_tokens = {t.lstrip("$").upper() for t in _TOKEN_RE.findall(chunk_text)}
    cand_tokens = {t for t in raw_tokens if t not in _STOPWORDS}
    chunk_lower = chunk_text.lower()

    held_syms: set[str] = set()
    try:
        with alpha_conn_for(conn) as aconn:
            if not _table_exists(aconn, "stocks"):
                return []
            if alpha_unlocked and _table_exists(aconn, "portfolio_holdings"):
                try:
                    for r in aconn.execute("SELECT symbol FROM portfolio_holdings WHERE shares > 0").fetchall():
                        if r[0]:
                            held_syms.add(str(r[0]).upper())
                except Exception:
                    pass

            rows = aconn.execute(
                """
                SELECT symbol, name, price, change_pct, pe_fwd, composite_score, COALESCE(in_watchlist, 0) AS in_watchlist
                FROM stocks
                WHERE COALESCE(is_benchmark, 0) = 0
                LIMIT 400
                """
            ).fetchall()
    except Exception:
        return []

    for r in rows:
        sym = str(r["symbol"] or "").upper()
        if not sym or sym in seen_syms:
            continue
        is_holding = sym in held_syms
        in_watch = bool(r["in_watchlist"])
        # When Alpha is locked, never expose private non-watchlist holdings
        if not alpha_unlocked and not in_watch:
            continue
        name = str(r["name"] or "").strip()
        name_hit = False
        if len(name) >= 5:
            first_word = name.split()[0].rstrip(",.").lower()
            if len(first_word) >= 5 and re.search(rf"\b{re.escape(first_word)}\b", chunk_lower):
                name_hit = True
            elif name.lower() in chunk_lower:
                name_hit = True

        sym_hit = sym in cand_tokens
        if not (sym_hit or name_hit):
            continue

        seen_syms.add(sym)
        matched.append(
            {
                "symbol": sym,
                "name": name or sym,
                "price": r["price"],
                "change_pct": r["change_pct"],
                "pe_fwd": r["pe_fwd"],
                "composite_score": r["composite_score"],
                "is_holding": is_holding if alpha_unlocked else False,
            }
        )
        if len(matched) >= 4:
            break
    return matched


def _match_theaters(conn: sqlite3.Connection, chunk_text: str) -> List[Dict[str, Any]]:
    if is_alpha_standalone() or not _table_exists(conn, "sitroom_sitrep_cache"):
        return []
    lower = chunk_text.lower()
    matched: List[Dict[str, Any]] = []
    seen_th: set[str] = set()
    try:
        rows = conn.execute(
            """
            SELECT theater, payload_json
            FROM sitroom_sitrep_cache
            WHERE theater NOT IN ('global', 'pdb_global')
            ORDER BY generated_at DESC
            LIMIT 20
            """
        ).fetchall()
    except Exception:
        return []

    for r in rows:
        th = str(r["theater"] or "").strip()
        if not th or th in seen_th:
            continue
        try:
            p = json.loads(r["payload_json"] or "{}")
        except Exception:
            p = {}
        name = str(p.get("theater_name") or th.replace("_", " ").title()).strip()
        headline = str(p.get("headline") or p.get("summary") or "").strip()

        hit = False
        name_parts = [w for w in re.split(r"[^a-z0-9]+", name.lower()) if len(w) >= 4]
        for w in name_parts:
            if w in ("east", "west", "north", "south", "global", "region", "area", "zone", "desk"):
                continue
            if re.search(rf"\b{re.escape(w)}\b", lower):
                hit = True
                break
        if not hit:
            for key, kws in _THEATER_KEYWORDS.items():
                if key in th.lower() or key in name.lower():
                    if any(kw in lower for kw in kws):
                        hit = True
                        break
        if not hit:
            continue

        seen_th.add(th)
        matched.append(
            {
                "theater": th,
                "name": name,
                "headline": _clean_text(headline, 180),
            }
        )
        if len(matched) >= 3:
            break
    return matched


def _deterministic_footnotes(
    matched_tickers: List[Dict[str, Any]],
    matched_theaters: List[Dict[str, Any]],
    seen: set[str],
    ts_iso: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for s in matched_tickers:
        dk = f"cowatch:stk:{s['symbol']}"
        if dk in seen:
            continue
        price = f"${float(s['price']):.2f}" if s.get("price") is not None else "n/a"
        chg_num = s.get("change_pct")
        chg_pts = (float(chg_num) * 100.0 if abs(float(chg_num)) <= 0.50 else float(chg_num)) if chg_num is not None else None
        chg = f" ({'+' if chg_pts >= 0 else ''}{chg_pts:.1f}%)" if chg_pts is not None else ""
        pe = f" · Fwd P/E {float(s['pe_fwd']):.1f}x" if s.get("pe_fwd") is not None else ""
        score = f" · Score {round(float(s['composite_score']))}" if s.get("composite_score") is not None else ""
        badge = "Holding" if s.get("is_holding") else "Watchlist"
        title = _clean_text(f"{s['symbol']} · {price}{chg}", 84)
        body = _clean_text(f"{s['name']}{pe}{score}. Flagged from live audio.", 220)
        debate_hash = _ensure_debate_topic(
            f"#/metis?tab=debate&mode=stock&symbol={urllib.parse.quote(s['symbol'])}&name={urllib.parse.quote(s['name'])}",
            f"Co-Watch check on {s['symbol']}: {title}",
        )
        out.append(
            {
                "id": f"cw-{s['symbol']}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
                "dedup_key": dk,
                "kind": "ticker",
                "title": title,
                "body": body,
                "spoken_text": _clean_text(f"{s['symbol']} is trading at {price}{chg}.", 140),
                "badge": badge,
                "action_hash": f"#/stock/{s['symbol']}",
                "debate_hash": debate_hash,
                "created_at": ts_iso,
            }
        )
        if len(out) >= 2:
            return out

    for th in matched_theaters:
        dk = f"cowatch:th:{th['theater']}"
        if dk in seen:
            continue
        title = _clean_text(f"SitRoom · {th['name']}", 84)
        body = _clean_text(th.get("headline") or f"Active theater context for {th['name']}.", 220)
        debate_hash = _ensure_debate_topic(
            f"#/metis?tab=debate&mode=briefcase&theater={urllib.parse.quote(th['theater'])}&name={urllib.parse.quote(th['name'])}",
            f"Co-Watch check on {th['name']}: {th.get('headline') or th['name']}",
        )
        out.append(
            {
                "id": f"cw-{th['theater']}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
                "dedup_key": dk,
                "kind": "theater",
                "title": title,
                "body": body,
                "spoken_text": _clean_text(f"Context on {th['name']}: {body}", 140),
                "badge": "SitRoom",
                "action_hash": "#/sitroom/theaters",
                "debate_hash": debate_hash,
                "created_at": ts_iso,
            }
        )
        if len(out) >= 2:
            return out
    return out


def analyze_cowatch_chunk(
    conn: sqlite3.Connection,
    *,
    chunk_text: str,
    recent_transcript: str = "",
    source_label: str = "",
    seen_keys: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Analyze a live tab-audio transcript chunk into 0-2 silent right-rail footnotes."""
    clean_chunk = " ".join((chunk_text or "").split()).strip()
    if len(clean_chunk.split()) < 6:
        return {"footnotes": [], "matched_tickers": [], "matched_theaters": []}

    alpha_unlocked = bool(is_alpha_unlocked_in_context())
    seen = {str(k).strip() for k in (seen_keys or []) if str(k or "").strip()}
    ts_iso = datetime.now(timezone.utc).isoformat()

    matched_tickers = _match_stocks(conn, clean_chunk, alpha_unlocked)
    matched_theaters = _match_theaters(conn, clean_chunk)

    unseen_tickers = [t for t in matched_tickers if f"cowatch:stk:{t['symbol']}" not in seen]
    unseen_theaters = [t for t in matched_theaters if f"cowatch:th:{t['theater']}" not in seen]

    footnotes: List[Dict[str, Any]] = []
    try:
        grounding = {
            "source": _clean_text(source_label, 80),
            "new_chunk": clean_chunk[:900],
            "recent_context": _clean_text(recent_transcript, 900),
            "matched_tickers": unseen_tickers,
            "matched_theaters": unseen_theaters,
            "already_shown_keys": sorted(seen)[:20],
        }
        prompt = (
            "You are Metis running silent 'Live Co-Watch' footnotes beside a video or stream.\n"
            "Emit 0 to 2 crisp, high-signal, non-repetitive fact/context footnotes ONLY if the new chunk "
            "contains a concrete stock, geopolitical theater, claim, or notable insight worth verifying.\n"
            "NEVER repeat anything in already_shown_keys. NEVER mention private holdings unless listed in matched_tickers with is_holding=true.\n"
            f"Input:\n{json.dumps(grounding, ensure_ascii=False)}\n\n"
            "Return STRICT JSON:\n"
            '{"footnotes": [{"dedup_key": "cowatch:...", "kind": "ticker|theater|claim|fact", '
            '"title": "<=84 chars", "body": "<=220 chars", "spoken_text": "<=140 chars", '
            '"badge": "Holding|Watchlist|SitRoom|Claim|Context", "action_hash": "#/...", '
            '"debate_hash": "#/metis?tab=debate&..."}]}'
        )
        api_key = resolve_gemini_api_key(conn)
        try:
            parsed = call_gemini_json(api_key, prompt, temperature=0.35, timeout=18)
        except Exception:
            parsed, _ = call_local_loaded_json(conn, prompt, temperature=0.35, timeout=18)

        raw_list = parsed.get("footnotes") if isinstance(parsed, dict) else []
        if isinstance(raw_list, list):
            for idx, item in enumerate(raw_list[:2]):
                if not isinstance(item, dict):
                    continue
                dk = str(item.get("dedup_key") or "").strip()[:100]
                title = _clean_text(item.get("title") or "", 84)
                body = _clean_text(item.get("body") or "", 220)
                if not title or not body:
                    continue
                if not dk:
                    dk = f"cowatch:{re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')[:48]}"
                if dk in seen:
                    continue
                seen.add(dk)
                kind = str(item.get("kind") or "fact").strip().lower()
                if kind not in ("ticker", "theater", "claim", "fact"):
                    kind = "fact"
                badge = _clean_text(item.get("badge") or kind.title(), 24)
                action_hash = str(item.get("action_hash") or "").strip()[:200]
                raw_dh = str(item.get("debate_hash") or "").strip()[:400]
                debate_hash = _ensure_debate_topic(raw_dh, title) if raw_dh else _ensure_debate_topic(
                    "#/metis?tab=debate&mode=open", title
                )
                footnotes.append(
                    {
                        "id": f"cw-{idx}-{int(datetime.now(timezone.utc).timestamp() * 1000)}",
                        "dedup_key": dk,
                        "kind": kind,
                        "title": title,
                        "body": body,
                        "spoken_text": _clean_text(item.get("spoken_text") or title, 140),
                        "badge": badge,
                        "action_hash": action_hash,
                        "debate_hash": debate_hash,
                        "created_at": ts_iso,
                    }
                )
    except Exception as exc:
        logger.debug("Co-Watch LLM fallback used: %s", exc)

    if not footnotes and (unseen_tickers or unseen_theaters):
        footnotes = _deterministic_footnotes(unseen_tickers, unseen_theaters, seen, ts_iso)

    return {
        "footnotes": footnotes,
        "matched_tickers": [t["symbol"] for t in matched_tickers],
        "matched_theaters": [t["theater"] for t in matched_theaters],
    }
