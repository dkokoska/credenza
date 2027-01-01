"""Wave C Quick Natural Rituals — zero-LLM fast-path handlers for Metis.

Supports both natural spoken/typed phrases (optional "Metis, " prefix) and slash commands:
- /dj [vibe]         ("Metis, spin a coding DJ set")
- /catchup [since..] ("60-second catchup since noon")
- /debate <topic>    ("Metis, debate me on NVDA as realist")
- /mood <mood> [snd] ("Switch to calm with rain")
- /show <show>       ("Play the nightcap")
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from zoneinfo import ZoneInfo

from .agent_runtime import add_action_card
from .alpha_lock import is_alpha_unlocked_in_context
from .metis_db import list_tasks, push_ui_command, set_metis_manual_sleep
from .metis_mood import VALID_AMBIENT_MOODS, select_ambient_mood
from .metis_slash_commands import _ensure_fast_path_thread
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

_METIS_PREFIX_RE = re.compile(r"^(?:hey\s+)?metis[,:\s]+", re.IGNORECASE)
_TRAILING_PUNCT_RE = re.compile(r"[.!?]+$")
_VALID_SOUNDSCAPES = ("off", "rain", "hearth", "hum")
_VALID_FOILS = ("contrarian", "realist", "futurist")

_VIBE_TOKENS: Dict[str, List[str]] = {
    "coding": ["coding", "code", "focus", "deep work", "lofi", "lo-fi", "synthwave", "instrumental", "flow"],
    "code": ["coding", "code", "focus", "deep work", "lofi", "lo-fi", "instrumental"],
    "focus": ["focus", "deep work", "coding", "lofi", "lo-fi", "instrumental", "study"],
    "study": ["study", "focus", "lofi", "classical", "ambient", "instrumental"],
    "chill": ["chill", "ambient", "acoustic", "calm", "lofi", "downtempo", "relax"],
    "calm": ["calm", "ambient", "acoustic", "chill", "piano", "classical"],
    "workout": ["workout", "gym", "energy", "run", "running", "hype", "power"],
    "synthwave": ["synthwave", "retrowave", "outrun", "cyberpunk", "electronic"],
    "jazz": ["jazz", "bossa", "lounge", "noir", "blue note"],
    "morning": ["morning", "coffee", "wake", "acoustic", "indie", "sun"],
    "evening": ["evening", "night", "late", "chill", "jazz", "ambient"],
}

_SHOW_ALIASES: Dict[str, tuple[str, str]] = {
    "nooner": ("nooner", "The Nooner"),
    "the nooner": ("nooner", "The Nooner"),
    "nightcap": ("nightcap", "The Nightcap"),
    "the nightcap": ("nightcap", "The Nightcap"),
    "roundtable": ("roundtable", "Sunday Roundtable"),
    "sunday roundtable": ("roundtable", "Sunday Roundtable"),
    "collector": ("collector", "Weekend Collector's Spin"),
    "collectors": ("collector", "Weekend Collector's Spin"),
    "collector's": ("collector", "Weekend Collector's Spin"),
    "collectors spin": ("collector", "Weekend Collector's Spin"),
    "collector's spin": ("collector", "Weekend Collector's Spin"),
    "weekend collector": ("collector", "Weekend Collector's Spin"),
    "weekend collector's spin": ("collector", "Weekend Collector's Spin"),
}


def _ma_finalize_turn():
    m = sys.modules["app.core.metis_agent"]
    return m._finalize_metis_turn


def _safe_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (table_name,),
    ).fetchone()
    return row is not None


def _eastern_now() -> datetime:
    now_utc = datetime.now(timezone.utc)
    try:
        return now_utc.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return now_utc.astimezone(timezone(timedelta(hours=-5)))


def _normalize_mood_token(raw: str) -> Optional[str]:
    clean = re.sub(r"[\s-]+", "_", str(raw or "").strip().lower())
    if clean in ("radiodj", "dj", "radio"):
        return "radio_dj"
    if clean in ("warroom", "war"):
        return "war_room"
    return clean if clean in VALID_AMBIENT_MOODS else None


def _normalize_soundscape_token(raw: str) -> str:
    clean = str(raw or "").strip().lower()
    if clean in ("fireplace", "fire", "hearth"):
        return "hearth"
    if clean in ("rain", "storm"):
        return "rain"
    if clean in ("hum", "observatory", "drone"):
        return "hum"
    if clean in ("off", "none", "mute"):
        return "off"
    return ""


def parse_ritual_intent(message: str) -> Optional[Dict[str, Any]]:
    """Parse a Quick Natural Ritual from either a slash command or natural phrasing."""
    raw = str(message or "").strip()
    if not raw:
        return None

    # 1. Explicit slash commands
    if raw.startswith("/"):
        m_slash = re.match(r"^/([a-zA-Z]+)(?:\s+(.*))?$", raw, flags=re.DOTALL)
        if not m_slash:
            return None
        cmd = m_slash.group(1).lower()
        arg = (m_slash.group(2) or "").strip()
        if cmd == "dj":
            return {"ritual": "dj_set", "vibe": (arg or "focus").strip().lower()}
        if cmd == "catchup":
            return {"ritual": "catchup", "since_hint": arg}
        if cmd == "debate":
            if not arg:
                return None
            return _parse_debate_payload(arg)
        if cmd == "mood":
            if not arg:
                return None
            parts = arg.split()
            # Handle two-word moods like "war room" or "radio dj"
            mood = _normalize_mood_token(" ".join(parts[:2]))
            rest = parts[2:]
            if not mood:
                mood = _normalize_mood_token(parts[0])
                rest = parts[1:]
            if not mood:
                return None
            snd = _normalize_soundscape_token(rest[0]) if rest else ""
            return {"ritual": "mood", "mood": mood, "soundscape": snd}
        if cmd == "show":
            key = re.sub(r"\s+", " ", (arg or "nooner").strip().lower())
            mapped = _SHOW_ALIASES.get(key)
            if not mapped:
                return None
            return {"ritual": "show", "show_id": mapped[0], "show_label": mapped[1]}
        if cmd == "sleep":
            return {"ritual": "sleep", "until_hour_et": 7}
        if cmd == "wake":
            return {"ritual": "wake"}
        if cmd == "handoff":
            if not arg:
                return None
            use_gemini = bool(re.search(r"(?:^|\s)--gemini(?:\s|$)", arg, flags=re.IGNORECASE))
            brief = re.sub(r"(?:^|\s)--gemini(?:\s|$)", " ", arg, flags=re.IGNORECASE).strip()
            if not brief:
                return None
            return {"ritual": "handoff", "prompt": brief, "engine": "gemini" if use_gemini else "local"}
        if cmd == "dream":
            return {"ritual": "dream"}
        if cmd == "closeout":
            return {"ritual": "closeout"}
        if cmd == "decide":
            if not arg:
                return None
            review_days = 14
            m_in = re.search(r"\s+in\s+(\d{1,3})\s*d(?:ays?)?\s*$", arg, flags=re.IGNORECASE)
            title = arg
            if m_in:
                review_days = max(1, min(365, int(m_in.group(1))))
                title = arg[: m_in.start()].strip()
            if not title:
                return None
            return {"ritual": "decide", "title": title, "review_days": review_days}
        if cmd == "resume":
            return {"ritual": "resume"}
        if cmd == "challenge":
            if not arg:
                return None
            return {"ritual": "challenge", "text": arg}
        if cmd == "huddle":
            return {"ritual": "huddle"}
        if cmd == "run":
            if not arg:
                return None
            parts = arg.split(None, 1)
            slug = parts[0].strip().lower()
            target = parts[1].strip() if len(parts) > 1 else ""
            return {"ritual": "run_playbook", "slug": slug, "target": target}
        if cmd == "nightmare":
            return {"ritual": "nightmare"}
        if cmd == "briefs":
            return {"ritual": "briefs"}
        if cmd == "seed":
            return {"ritual": "seed_zettel", "topic": arg}
        return None

    # 2. Natural language phrases (strip optional "Metis, " prefix and trailing punctuation)
    text = _METIS_PREFIX_RE.sub("", raw).strip()
    text = _TRAILING_PUNCT_RE.sub("", text).strip()
    low = re.sub(r"\s+", " ", text.lower())

    # Catchup
    if re.match(
        r"^(?:(?:give\s+me\s+a|do\s+a|run\s+a)\s+)?(?:(?:60|sixty)[-\s]*(?:second|sec)|quick|brief|fast)\s+catch[-\s]*up(?:\s+since\s+(.+))?$",
        low,
    ):
        m = re.search(r"\bsince\s+(.+)$", low)
        return {"ritual": "catchup", "since_hint": m.group(1).strip() if m else ""}
    if re.match(r"^(?:catch\s+me\s+up|what\s+did\s+i\s+miss)(?:\s+since\s+(.+))?$", low):
        m = re.search(r"\bsince\s+(.+)$", low)
        return {"ritual": "catchup", "since_hint": m.group(1).strip() if m else ""}

    # DJ Set
    m_dj = re.match(
        r"^(?:spin|play|start|put\s+on)\s+(?:me\s+)?(?:a|an|some)?\s*(.+?)\s+(?:dj\s*set|radio\s*set|playlist)(?:\s+please)?$",
        low,
    )
    if m_dj:
        vibe = m_dj.group(1).strip() or "focus"
        return {"ritual": "dj_set", "vibe": vibe}
    m_dj2 = re.match(r"^(?:spin|start|put\s+on)\s+(?:a\s+)?dj\s*set(?:\s+(?:for|of|with)\s+(.+))?$", low)
    if m_dj2:
        vibe = (m_dj2.group(1) or "focus").strip()
        return {"ritual": "dj_set", "vibe": vibe}

    # Debate
    m_deb = re.match(r"^(?:let'?s\s+)?debate\s+(?:me\s+)?(?:on|about)\s+(.+)$", text, flags=re.IGNORECASE)
    if not m_deb:
        m_deb = re.match(r"^start\s+a\s+debate\s+(?:on|about)\s+(.+)$", text, flags=re.IGNORECASE)
    if m_deb:
        return _parse_debate_payload(m_deb.group(1).strip())

    # Mood
    m_mood = re.match(
        r"^(?:switch|change|set)(?:\s+mood)?\s+to\s+(calm|lively|war\s*room|war_room|socratic|radio\s*dj|radio_dj|silent)(?:\s+(?:with|and)\s+(rain|hearth|hum|fireplace|fire|off))?$",
        low,
    )
    if m_mood:
        mood = _normalize_mood_token(m_mood.group(1))
        if mood:
            snd = _normalize_soundscape_token(m_mood.group(2) or "")
            return {"ritual": "mood", "mood": mood, "soundscape": snd}
    m_go = re.match(r"^go\s+(silent|calm|lively|war\s*room|socratic)$", low)
    if m_go:
        mood = _normalize_mood_token(m_go.group(1))
        if mood:
            return {"ritual": "mood", "mood": mood, "soundscape": ""}

    # Show
    m_show = re.match(
        r"^(?:play|open|start|put\s+on)(?:\s+(?:the|today'?s|this\s+week'?s|latest))?\s+(nooner|nightcap|sunday\s+roundtable|roundtable|weekend\s+collector'?s?\s+spin|collector'?s?\s+spin|collector)$",
        low,
    )
    if m_show:
        key = re.sub(r"\s+", " ", m_show.group(1).strip().lower())
        mapped = _SHOW_ALIASES.get(key)
        if mapped:
            return {"ritual": "show", "show_id": mapped[0], "show_label": mapped[1]}

    # Sleep / Wake
    if re.match(
        r"^(?:go\s+to\s+sleep|sleep\s+(?:until\s+(?:morning|7|7\s*am|seven)|now)|good\s*night|bedtime|do\s+not\s+disturb|dnd)$",
        low,
    ):
        return {"ritual": "sleep", "until_hour_et": 7}
    if re.match(
        r"^(?:wake\s+up|i'?m\s+awake|cancel\s+sleep|resume(?:\s+metis)?)$",
        low,
    ):
        return {"ritual": "wake"}

    # Async Handoff ("Desk Memo")
    m_ho = re.match(
        r"^(?:go\s+look\s+into|look\s+into|leave\s+(?:me\s+)?a\s+memo\s+(?:on|about)|research\s+in\s+the\s+background\s+(?:on|about)?|hand\s*off)\s+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if m_ho:
        raw_brief = m_ho.group(1).strip()
        use_gemini = bool(re.search(r"\b(?:with|using)\s+gemini\b", raw_brief, flags=re.IGNORECASE))
        brief = re.sub(r"\s*\b(?:with|using)\s+gemini\b\s*", " ", raw_brief, flags=re.IGNORECASE).strip()
        brief = _TRAILING_PUNCT_RE.sub("", brief).strip()
        if len(brief) >= 4:
            return {"ritual": "handoff", "prompt": brief, "engine": "gemini" if use_gemini else "local"}

    # Decision Log
    m_dec = re.match(
        r"^(?:log\s+decision|track\s+decision|record\s+decision)[:\s]+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if m_dec:
        raw_dec = m_dec.group(1).strip()
        review_days = 14
        m_in = re.search(r"\s+in\s+(\d{1,3})\s*d(?:ays?)?\s*$", raw_dec, flags=re.IGNORECASE)
        if m_in:
            review_days = max(1, min(365, int(m_in.group(1))))
            raw_dec = raw_dec[: m_in.start()].strip()
        raw_dec = _TRAILING_PUNCT_RE.sub("", raw_dec).strip()
        if raw_dec:
            return {"ritual": "decide", "title": raw_dec, "review_days": review_days}

    # Resume ("pick up where I left off")
    if re.match(
        r"^(?:pick\s+up\s+where\s+i\s+left\s+off|where\s+did\s+i\s+leave\s+off|what\s+was\s+i\s+working\s+on|resume\s+work)$",
        low,
    ):
        return {"ritual": "resume"}

    # Challenge / Pushback against saved rules
    m_chal = re.match(
        r"^(?:challenge\s+me\s+on|push\s+back\s+on|stress[-\s]*test|check\s+my\s+rules\s+on)\s+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if m_chal:
        target = _TRAILING_PUNCT_RE.sub("", m_chal.group(1).strip()).strip()
        if target:
            return {"ritual": "challenge", "text": target}

    # Morning Huddle
    if re.match(
        r"^(?:(?:morning|daily|60[-\s]*(?:second|sec))\s+huddle|let'?s\s+huddle|give\s+me\s+my\s+huddle)$",
        low,
    ):
        return {"ritual": "huddle"}

    # Procedural Playbook runner
    m_pb = re.match(r"^run\s+(?:the\s+)?playbook\s+([a-z0-9_-]+)(?:\s+(?:on|for)\s+(.+))?$", text, flags=re.IGNORECASE)
    if m_pb:
        return {"ritual": "run_playbook", "slug": m_pb.group(1).lower(), "target": (m_pb.group(2) or "").strip()}

    return None


def _parse_debate_payload(raw_topic: str) -> Dict[str, Any]:
    topic = raw_topic.strip()
    foil = "contrarian"
    m_foil = re.search(
        r"\s+(?:as|with|vs\.?|versus)\s+(?:the\s+)?(contrarian|realist|futurist)\s*$",
        topic,
        flags=re.IGNORECASE,
    )
    if m_foil:
        foil = m_foil.group(1).lower()
        topic = topic[: m_foil.start()].strip()
    topic = _TRAILING_PUNCT_RE.sub("", topic).strip() or "current market outlook"
    return {"ritual": "debate", "topic": topic, "foil": foil}


def _match_ticker(conn: sqlite3.Connection, topic: str) -> Optional[str]:
    clean = topic.strip()
    # Direct ticker form: "NVDA" or "$NVDA"
    m_direct = re.fullmatch(r"\$?([A-Za-z]{1,5})", clean)
    if m_direct:
        cand = m_direct.group(1).upper()
        # Reject common English short words unless in portfolio
        stop_words = {"GOLD", "OIL", "BOND", "BONDS", "RATES", "FED", "DEBT", "CASH", "TECH", "AI", "US", "WAR", "TAX", "JOBS"}
        if clean.isupper() or clean.startswith("$"):
            return cand
        if cand not in stop_words and not is_briefcase_standalone():
            try:
                from ..apps.stocks.db import alpha_conn_for

                with alpha_conn_for(conn) as aconn:
                    if _safe_table_exists(aconn, "portfolio_holdings"):
                        row = aconn.execute(
                            "SELECT symbol FROM portfolio_holdings WHERE UPPER(symbol) = ? LIMIT 1",
                            (cand,),
                        ).fetchone()
                        if row:
                            return str(row["symbol"]).upper()
            except Exception:
                pass
    # Look for explicit uppercase or $-prefixed ticker inside phrase
    for m in re.finditer(r"(?:\$([A-Za-z]{1,5})|\b([A-Z]{2,5})\b)", clean):
        cand = (m.group(1) or m.group(2) or "").upper()
        if cand and cand not in {"THE", "AND", "FOR", "USA", "FED", "CPI", "GDP", "FOMC", "EPS", "CEO", "ETF", "USD", "EUR", "JPY", "GBP", "AI"}:
            return cand
    return None


def _handle_dj_set(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    vibe = str(intent.get("vibe") or "focus").strip().lower()
    select_ambient_mood(conn, "radio_dj")
    ui_commands.append(push_ui_command({"type": "mood_changed", "mood": "radio_dj"}))

    playlist_name = ""
    playback_note = ""
    matched_uri = ""

    if os.environ.get("CREDENZA_TESTING") != "1" and not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            from . import spotify_client

            tokens = _VIBE_TOKENS.get(vibe, [vibe])
            pls = (spotify_client.fetch_playlists(limit=40) or {}).get("items") or []
            for pl in pls:
                nm = str(pl.get("name") or "")
                low_nm = nm.lower()
                if any(tok in low_nm for tok in tokens) and pl.get("uri"):
                    playlist_name = nm
                    matched_uri = str(pl["uri"])
                    break
            if not matched_uri:
                srch = spotify_client.search_catalog(q=f"{vibe} playlist", limit=6) or {}
                for pl in srch.get("playlists") or []:
                    if pl.get("uri"):
                        playlist_name = str(pl.get("name") or f"{vibe.title()} Mix")
                        matched_uri = str(pl["uri"])
                        break
            if matched_uri:
                spotify_client.control_player(
                    spotify_client.SpotifyControlRequest(
                        action="play",
                        context_uri=matched_uri,
                        shuffle=True,
                    )
                )
                playback_note = f"Queued **{playlist_name}** on shuffle."
            else:
                playback_note = "Couldn't find a matching playlist — Radio DJ mode is standing by."
        except Exception as exc:
            msg = str(getattr(exc, "detail", exc) or exc)
            playback_note = f"Radio DJ is live, though Spotify couldn't start playback ({msg[:100]})."
    else:
        playback_note = f"Radio DJ mood armed for a **{vibe}** set (playback skipped in offline/standalone mode)."

    add_action_card(
        cards,
        {
            "id": "ritual-dj",
            "title": f"Radio DJ Active · {vibe.title()}",
            "subtitle": playlist_name or "Observatory FM standing by",
            "badge": "Radio DJ",
            "action_hash": "#/metis",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_dj_set",
            "status": "ok",
            "summary": f"Activated Radio DJ ({vibe})" + (f" · {playlist_name}" if playlist_name else ""),
            "duration_ms": 0.0,
        }
    )
    reply = f"Switching to **Radio DJ** mode for a **{vibe}** set. {playback_note}"
    return reply, ["/mood calm with rain", "/mood silent", "/catchup"]


def _handle_catchup(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    active_context: Optional[Dict[str, Any]],
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    alpha_ok = bool(is_alpha_unlocked_in_context()) and not is_briefcase_standalone()
    since_hint = str(intent.get("since_hint") or "").strip()
    et_now = _eastern_now()
    cutoff_utc = datetime.now(timezone.utc) - timedelta(hours=6)
    cutoff_iso = cutoff_utc.isoformat()

    bullets: List[str] = []

    # 1. Cached Alpha market tape
    if alpha_ok:
        try:
            from ..apps.stocks.markets import get_cached_markets_state

            cached_data, _ = get_cached_markets_state()
            if isinstance(cached_data, dict):
                idx_items = cached_data.get("indices") or []
                tape_parts: List[str] = []
                for it in idx_items:
                    sym = str(it.get("symbol") or "")
                    if sym in ("^GSPC", "^IXIC", "^VIX") and it.get("price") is not None:
                        disp = str(it.get("display") or sym)
                        chg = it.get("change_pct")
                        if chg is not None:
                            tape_parts.append(f"{disp} {float(chg):+.2f}%")
                        else:
                            tape_parts.append(f"{disp} {float(it['price']):.1f}")
                if tape_parts:
                    bullets.append(f"**Markets:** {', '.join(tape_parts)}")
        except Exception:
            pass

    # 2. Recent YouTube analyses
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                if _safe_table_exists(aconn, "youtube_analyses"):
                    yt_rows = aconn.execute(
                        """
                        SELECT title, channel_name, analyzed_at
                        FROM youtube_analyses
                        WHERE analyzed_at >= ?
                        ORDER BY analyzed_at DESC
                        LIMIT 2
                        """,
                        (cutoff_iso,),
                    ).fetchall()
                else:
                    yt_rows = []
            if yt_rows:
                yt_list = [f"{str(r['channel_name'] or 'YT')}: {str(r['title'] or '')[:55]}" for r in yt_rows]
                bullets.append(f"**YouTube ({len(yt_rows)}):** " + " · ".join(yt_list))
        except Exception:
            pass

    # 3. Open Top-3 / priority tasks
    try:
        open_tasks = list_tasks(conn, status="open", limit=10)
        if open_tasks:
            top = [t for t in open_tasks if t.get("pinned_today")] or open_tasks[:3]
            titles = ", ".join(str(t.get("title") or "")[:40] for t in top[:3])
            bullets.append(f"**Tasks ({len(open_tasks)} open):** {titles}")
    except Exception:
        pass

    # 4. Recent nudges
    if _safe_table_exists(conn, "metis_nudges"):
        try:
            n_rows = conn.execute(
                """
                SELECT title, category
                FROM metis_nudges
                WHERE dismissed = 0 AND created_at >= ?
                ORDER BY id DESC
                LIMIT 3
                """,
                (cutoff_iso,),
            ).fetchall()
            if n_rows:
                n_list = ", ".join(str(r["title"] or "")[:48] for r in n_rows)
                bullets.append(f"**Alerts ({len(n_rows)}):** {n_list}")
        except Exception:
            pass

    # 5. Latest Briefcase sitrep headline
    if not is_alpha_standalone() and _safe_table_exists(conn, "sitroom_sitrep_cache"):
        try:
            sr_row = conn.execute(
                "SELECT * FROM sitroom_sitrep_cache ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if sr_row:
                keys = sr_row.keys()
                hl = ""
                for col in ("headline", "title", "theater", "summary"):
                    if col in keys and sr_row[col]:
                        hl = str(sr_row[col])[:75]
                        break
                if hl:
                    bullets.append(f"**Briefcase:** {hl}")
        except Exception:
            pass

    # 6. Show readiness
    today_et = et_now.strftime("%Y-%m-%d")
    ready_shows: List[str] = []
    if _safe_table_exists(conn, "metis_nooner_editions"):
        r = conn.execute(
            "SELECT 1 FROM metis_nooner_editions WHERE edition_date = ? LIMIT 1",
            (today_et,),
        ).fetchone()
        if r:
            ready_shows.append("The Nooner")
    if _safe_table_exists(conn, "metis_show_editions"):
        for r in conn.execute(
            "SELECT DISTINCT show_id FROM metis_show_editions WHERE edition_date = ?",
            (today_et,),
        ).fetchall():
            sid = str(r["show_id"] or "")
            if sid in _SHOW_ALIASES:
                ready_shows.append(_SHOW_ALIASES[sid][1])
    if ready_shows:
        bullets.append(f"**Shows ready:** {', '.join(ready_shows)}")

    if not bullets:
        bullets.append("All quiet — no new alerts, drops, or urgent tasks in the last 6 hours.")

    label = f"since {since_hint}" if since_hint else "last 6 hours"
    header = f"**60-Second Catchup ({et_now.strftime('%I:%M %p ET')} · {label}):**"
    reply = header + "\n" + "\n".join(f"- {b}" for b in bullets)

    add_action_card(
        cards,
        {
            "id": "ritual-catchup-tasks",
            "title": "60-Second Catchup",
            "subtitle": f"{len(bullets)} signals summarized (0ms, zero-LLM)",
            "badge": "Catchup",
            "action_hash": "#/metis?tab=tasks",
        },
    )
    if alpha_ok:
        add_action_card(
            cards,
            {
                "id": "ritual-catchup-markets",
                "title": "Markets Overview",
                "subtitle": "Open live Alpha tape & Macro Horizon",
                "badge": "Markets",
                "action_hash": "#/markets",
            },
        )
    tool_steps.append(
        {
            "tool": "ritual_catchup",
            "status": "ok",
            "summary": f"Compiled {len(bullets)} catchup signal(s) ({label})",
            "duration_ms": 0.0,
        }
    )
    return reply, ["/show nooner", "/tasks", "/playbook"]


def _handle_debate(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    active_context: Optional[Dict[str, Any]],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    topic = str(intent.get("topic") or "market outlook").strip()
    foil = str(intent.get("foil") or "contrarian").strip().lower()
    if foil not in _VALID_FOILS:
        foil = "contrarian"

    alpha_ok = bool(is_alpha_unlocked_in_context()) and not is_briefcase_standalone()
    sym = _match_ticker(conn, topic) if alpha_ok else None
    mode = "stock" if sym else "custom"
    target_hash = f"#/metis?tab=debate&mode={mode}&foil={foil}&topic={quote(topic)}"
    if sym:
        target_hash += f"&symbol={quote(sym)}"

    ui_commands.append(
        push_ui_command({"type": "navigate_main", "hash": target_hash, "target_screen": "debate"})
    )
    add_action_card(
        cards,
        {
            "id": f"ritual-debate-{foil}",
            "title": f"Debate: {sym or topic[:42]}",
            "subtitle": f"Foil: The {foil.title()} · Opening Debate Desk",
            "badge": "Debate",
            "action_hash": target_hash,
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_debate",
            "status": "ok",
            "summary": f"Opened Debate Desk ({mode}: {sym or topic}) vs The {foil.title()}",
            "duration_ms": 0.0,
        }
    )
    reply = (
        f"Opening the **Debate Desk** on **{sym or topic}** with **The {foil.title()}** "
        f"across the table. Take your seat — I'm ready for the opening clash."
    )
    return reply, ["/catchup", "/mood war_room", "/tasks"]


def _handle_mood(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    mood = str(intent.get("mood") or "calm").strip().lower()
    soundscape = str(intent.get("soundscape") or "").strip().lower()
    if soundscape not in _VALID_SOUNDSCAPES:
        soundscape = ""
    if mood != "calm" and soundscape and soundscape != "off":
        soundscape = ""

    select_ambient_mood(conn, mood)
    cmd_payload: Dict[str, Any] = {"type": "mood_changed", "mood": mood}
    if soundscape:
        cmd_payload["soundscape"] = soundscape
    ui_commands.append(push_ui_command(cmd_payload))

    mood_label = mood.replace("_", " ").title()
    snd_note = f" with **{soundscape}** soundscape" if soundscape and soundscape != "off" else (
        " (soundscape off)" if soundscape == "off" else ""
    )
    add_action_card(
        cards,
        {
            "id": f"ritual-mood-{mood}",
            "title": f"Mood: {mood_label}",
            "subtitle": f"Ambient engine updated{(' · ' + soundscape.title()) if soundscape else ''}",
            "badge": "Mood",
            "action_hash": "#/metis",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_mood",
            "status": "ok",
            "summary": f"Switched mood to {mood_label}" + (f" ({soundscape})" if soundscape else ""),
            "duration_ms": 0.0,
        }
    )
    reply = f"Mood switched to **{mood_label}**{snd_note}."
    return reply, ["/catchup", "/dj coding", "/mood silent"]


def _handle_show(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    show_id = str(intent.get("show_id") or "nooner")
    show_label = str(intent.get("show_label") or "The Nooner")
    target_hash = f"#/metis?tab=nooner&show={show_id}"

    exists_note = ""
    try:
        today_et = _eastern_now().strftime("%Y-%m-%d")
        if show_id == "nooner" and _safe_table_exists(conn, "metis_nooner_editions"):
            row = conn.execute(
                "SELECT title FROM metis_nooner_editions WHERE edition_date = ? ORDER BY id DESC LIMIT 1",
                (today_et,),
            ).fetchone()
            exists_note = f" Today's edition (**{row['title']}**) is queued." if row else " Ready to generate today's edition."
        elif _safe_table_exists(conn, "metis_show_editions"):
            row = conn.execute(
                "SELECT title, edition_date FROM metis_show_editions WHERE show_id = ? ORDER BY id DESC LIMIT 1",
                (show_id,),
            ).fetchone()
            exists_note = f" Latest edition: **{row['title']}** ({row['edition_date']})." if row else " Ready to generate on the studio deck."
    except Exception:
        pass

    ui_commands.append(
        push_ui_command({"type": "navigate_main", "hash": target_hash, "target_screen": "shows"})
    )
    add_action_card(
        cards,
        {
            "id": f"ritual-show-{show_id}",
            "title": show_label,
            "subtitle": "Open broadcast deck in Metis Studio",
            "badge": "Show",
            "action_hash": target_hash,
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_show",
            "status": "ok",
            "summary": f"Opened {show_label} deck",
            "duration_ms": 0.0,
        }
    )
    reply = f"Opening **{show_label}** in the broadcast deck.{exists_note}"
    return reply, ["/show nooner", "/show nightcap", "/show roundtable"]


def _handle_sleep(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    hr = int(intent.get("until_hour_et") or 7)
    res = set_metis_manual_sleep(conn, sleeping=True, until_hour_et=hr)
    ui_commands.append(
        {
            "type": "mood_changed",
            "mood": "silent",
            "soundscape": "off",
            "sleeping": True,
            "sleep_until": res.get("sleep_until") or "",
        }
    )
    add_action_card(
        cards,
        {
            "id": "ritual-sleep",
            "title": f"Sleeping until {hr}:00 AM ET",
            "subtitle": "Ambient voice muted & Silent mode active",
            "badge": "Sleep",
            "action_hash": "#/metis",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_sleep",
            "status": "ok",
            "summary": f"Enabled manual sleep until {hr}:00 AM ET",
            "duration_ms": 0.0,
        }
    )
    return f"Goodnight — going **Silent** until **{hr}:00 AM ET**. Say `/wake` anytime to resume.", ["/wake", "/mood calm"]


def _handle_wake(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    res = set_metis_manual_sleep(conn, sleeping=False)
    restored = str(res.get("ambient_mood") or "calm")
    lbl = restored.replace("_", " ").title()
    ui_commands.append(
        {
            "type": "mood_changed",
            "mood": restored,
            "sleeping": False,
            "sleep_until": "",
        }
    )
    add_action_card(
        cards,
        {
            "id": "ritual-wake",
            "title": f"Awake · {lbl}",
            "subtitle": "Manual sleep cleared; normal schedule resumed",
            "badge": "Awake",
            "action_hash": "#/metis",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_wake",
            "status": "ok",
            "summary": f"Cleared manual sleep; restored {lbl}",
            "duration_ms": 0.0,
        }
    )
    return f"I'm awake — restored **{lbl}** mode and cleared manual sleep.", ["/catchup", "/dj coding", "/sleep"]


def _handle_handoff(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import create_handoff

    prompt = str(intent.get("prompt") or "").strip()
    engine = "gemini" if intent.get("engine") == "gemini" else "local"
    ho = create_handoff(conn, prompt=prompt, engine=engine, source_channel="chat", auto_start=True)
    eng_label = "Gemini Cloud" if engine == "gemini" else "Local 4090"
    add_action_card(
        cards,
        {
            "id": f"mnemosyne-handoff-{ho.get('id')}",
            "title": f"Handoff Queued · {eng_label}",
            "subtitle": str(ho.get("title") or prompt)[:80],
            "badge": "Memo",
            "action_hash": "#/metis?tab=memory&sub=handoffs",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_handoff",
            "status": "ok",
            "summary": f"Queued async memo #{ho.get('id')} ({eng_label})",
            "duration_ms": 0.0,
        }
    )
    return (
        f"On it — queued a background memo on **{eng_label}**: *\"{ho.get('title') or prompt}\"*.\n\nI'll drop a notification and save the full brief under **Mnemosyne → Handoffs** as soon as it's ready.",
        ["/dream", "/closeout", "/tasks"],
    )


def _handle_dream(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import run_metis_dream

    res = run_metis_dream(conn, force=True)
    dream = res.get("dream") or {}
    conns = dream.get("connections") or []
    add_action_card(
        cards,
        {
            "id": f"mnemosyne-dream-{dream.get('id')}",
            "title": f"Dream · {dream.get('title') or 'New Pass'}",
            "subtitle": f"{len(conns)} lateral connection(s) at temp {dream.get('temperature', 1.05)}",
            "badge": "Dream",
            "action_hash": "#/metis?tab=memory&sub=dreams",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_dream",
            "status": "ok",
            "summary": f"Generated {len(conns)} dream connection(s)",
            "duration_ms": 0.0,
        }
    )
    bullets = "\n".join(f"- **{c.get('title')}** — {c.get('insight')}" for c in conns[:3])
    return (
        f"**{dream.get('title') or 'Dream Pass'}**\n\n{bullets or 'Dream saved.'}\n\nOpen **Mnemosyne → Dreams** to debate, hand off, or inspect source receipts.",
        ["/closeout", "/catchup", "/tasks"],
    )


def _handle_closeout(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import run_evening_closeout

    res = run_evening_closeout(conn, force=True)
    ep = res.get("episode") or {}
    add_action_card(
        cards,
        {
            "id": f"mnemosyne-episode-{ep.get('episode_date')}",
            "title": f"Closeout · {ep.get('title') or 'Today'}",
            "subtitle": f"Episode {ep.get('episode_date') or ''}",
            "badge": "Episode",
            "action_hash": "#/metis?tab=memory&sub=episodes",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_closeout",
            "status": "ok",
            "summary": f"Saved episode for {ep.get('episode_date')}",
            "duration_ms": 0.0,
        }
    )
    return (
        f"**{ep.get('title') or 'Evening Closeout'}**\n\n{ep.get('narrative') or 'Closeout saved.'}\n\nSaved to **Mnemosyne → Episodes** (rolled into my memory for the next 7 days).",
        ["/dream", "/catchup", "/tasks"],
    )


def _handle_decide(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import create_decision

    dec = create_decision(
        conn,
        title=str(intent.get("title") or "").strip(),
        source="chat",
        review_days=int(intent.get("review_days") or 14),
    )
    sym = dec.get("symbol") or ""
    px_part = f" · entry ${dec['entry_price']:.2f}" if dec.get("entry_price") is not None else ""
    add_action_card(
        cards,
        {
            "id": f"mnemosyne-decision-{dec.get('id')}",
            "title": f"Decision Logged · {sym or 'Suite'}",
            "subtitle": f"Review {dec.get('review_at')}{px_part}",
            "badge": "Decision",
            "action_hash": "#/metis?tab=memory&sub=decisions",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_decide",
            "status": "ok",
            "summary": f"Logged decision #{dec.get('id')} (review {dec.get('review_at')})",
            "duration_ms": 0.0,
        }
    )
    return (
        f"Logged Decision Card **#{dec.get('id')}**: *{dec.get('title')}*{px_part}\n\nI'll check back on **{dec.get('review_at')}** under **Mnemosyne → Decisions**.",
        ["/resume", "/dream", "/tasks"],
    )


def _handle_resume(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import build_resume_digest

    digest = build_resume_digest(conn)
    for ev in (digest.get("recent_events") or [])[:2]:
        if ev.get("action_hash"):
            add_action_card(
                cards,
                {
                    "id": f"resume-ev-{ev.get('id')}",
                    "title": str(ev.get("title") or "Resume")[:70],
                    "subtitle": f"{ev.get('app_id')} · {ev.get('kind')}",
                    "badge": "Trail",
                    "action_hash": str(ev["action_hash"]),
                },
            )
    if digest.get("due_decisions"):
        add_action_card(
            cards,
            {
                "id": "resume-decisions",
                "title": f"{len(digest['due_decisions'])} Decision(s) Due",
                "subtitle": "Review live deltas & outcomes",
                "badge": "Review",
                "action_hash": "#/metis?tab=memory&sub=decisions",
            },
        )
    tool_steps.append(
        {
            "tool": "ritual_resume",
            "status": "ok",
            "summary": f"Loaded {len(digest.get('recent_events') or [])} trail item(s) & live suite pulse",
            "duration_ms": 0.0,
        }
    )
    return str(digest.get("summary_markdown") or "Clean slate."), ["/closeout", "/dream", "/tasks"]


def _handle_challenge(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    active_context: Optional[Dict[str, Any]],
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import evaluate_playbook_pushback

    target = str(intent.get("text") or "").strip()
    res = evaluate_playbook_pushback(conn, target, active_context=active_context)
    flags = res.get("flags") or []
    rules = res.get("matched_rules") or []
    syms = res.get("symbols") or []

    add_action_card(
        cards,
        {
            "id": "challenge-debate",
            "title": f"Debate: {target[:48]}",
            "subtitle": f"{len(flags)} rule friction flag(s) found",
            "badge": "Debate",
            "action_hash": f"#/metis?tab=debate&mode={'stock' if syms else 'open'}&symbol={syms[0] if syms else ''}&topic={quote(target[:80])}",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_challenge",
            "status": "ok",
            "summary": f"Checked rules & Playbook ({len(flags)} flag(s), {len(rules)} rule(s))",
            "duration_ms": 0.0,
        }
    )

    lines = [f"**Playbook Pushback Check:** *{target}*"]
    if flags:
        lines.append("\n**Friction Flags:**")
        for f in flags:
            icon = "🔴" if f["severity"] == "high" else "🟡"
            lines.append(f"- {icon} **{f['rule_title']}:** {f['message']}")
    else:
        lines.append("\nNo hard rule conflicts tripped — double-check your invalidation price and opportunity cost before committing.")

    if rules:
        lines.append("\n**Matched Saved Rules:**")
        for r in rules[:4]:
            lines.append(f"- **{r['title']}** *({r['category']})*")

    return "\n".join(lines), ["/decide " + target[:28], "/debate " + target[:28], "/resume"]


def _handle_huddle(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_mnemosyne import build_morning_huddle

    huddle = build_morning_huddle(conn)
    bullets = huddle.get("bullets") or []
    for b in bullets[:2]:
        if b.get("action_hash"):
            add_action_card(
                cards,
                {
                    "id": str(b["id"]),
                    "title": str(b["label"]),
                    "subtitle": str(b["detail"])[:72],
                    "badge": "Huddle",
                    "action_hash": str(b["action_hash"]),
                },
            )
    tool_steps.append(
        {
            "tool": "ritual_huddle",
            "status": "ok",
            "summary": f"Assembled {len(bullets)}-point 60s Morning Huddle",
            "duration_ms": 0.0,
        }
    )
    return str(huddle.get("summary_markdown") or "All quiet."), ["/resume", "/dream", "/tasks"]


def _handle_run_playbook(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_sleep_v2 import run_playbook

    slug = str(intent.get("slug") or "").strip()
    target = str(intent.get("target") or "").strip()
    try:
        res = run_playbook(conn, slug, target=target, source_channel="chat", auto_start=True)
    except ValueError as exc:
        return f"Couldn't run playbook: {exc}", ["/huddle", "/handoff ", "/tasks"]
    pb = res["playbook"]
    ho = res["handoff"]
    add_action_card(
        cards,
        {
            "id": f"playbook-ho-{ho.get('id')}",
            "title": f"Playbook · {pb['name']}",
            "subtitle": target or "Running in background",
            "badge": "Playbook",
            "action_hash": "#/metis?tab=memory&sub=handoffs",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_run_playbook",
            "status": "ok",
            "summary": f"Queued playbook '{pb['slug']}' as handoff #{ho.get('id')}",
            "duration_ms": 0.0,
        }
    )
    return (
        f"Running playbook **{pb['name']}**" + (f" on **{target}**" if target else "") + " in the background.\n\nFind the completed memo under **Mnemosyne → Handoffs**.",
        ["/huddle", "/nightmare", "/tasks"],
    )


def _handle_nightmare(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_sleep_v2 import run_adversarial_nightmare

    res = run_adversarial_nightmare(conn, force=True)
    nm = res.get("nightmare") or {}
    add_action_card(
        cards,
        {
            "id": f"nightmare-{nm.get('id')}",
            "title": f"Nightmare · {nm.get('title') or 'Stress Test'}",
            "subtitle": "Open Mnemosyne → Dreams → Nightmares",
            "badge": "Stress",
            "action_hash": "#/metis?tab=memory&sub=dreams",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_nightmare",
            "status": "ok",
            "summary": f"Generated adversarial stress-test '{nm.get('title')}'",
            "duration_ms": 0.0,
        }
    )
    return (
        f"**Adversarial Nightmare: {nm.get('title')}**\n\n{nm.get('shock_scenario')}\n\nOpen **Mnemosyne → Dreams → Nightmares** to inspect vulnerabilities & debate mitigations.",
        ["/debate " + str(nm.get("debate_topic") or "stress test")[:32], "/huddle", "/dream"],
    )


def _handle_seed_zettel(
    conn: sqlite3.Connection,
    intent: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    topic = str(intent.get("topic") or "").strip()
    target_hash = "#/metis?tab=memory&sub=memory&seed=" + (quote(topic) if topic else "1")
    ui_commands.append(
        push_ui_command({"type": "navigate_main", "hash": target_hash, "target_screen": "metis"})
    )
    add_action_card(
        cards,
        {
            "id": "zettel-interview",
            "title": "Zettel Interview Stage",
            "subtitle": f"Topic: {topic}" if topic else "Pick a deck to start a 3-round session",
            "badge": "Zettelkasten",
            "action_hash": target_hash,
        },
    )
    tool_steps.append(
        {
            "tool": "open_zettel_interview",
            "args": {"topic": topic},
            "ok": True,
            "summary": "Opened Zettel Interview Stage",
        }
    )
    msg = (
        f"Opening the **Zettel Interview Stage**"
        + (f" seeded with **{topic}**" if topic else "")
        + ". Answer 3 quick rounds and I'll distill atomic slips straight into your Zettelkasten."
    )
    return msg, ["/huddle", "/dream"]


def _handle_briefs(
    conn: sqlite3.Connection,
    cards: Dict[str, Dict[str, Any]],
    tool_steps: List[Dict[str, Any]],
) -> tuple[str, List[str]]:
    from .metis_sleep_v2 import run_sleep_pocket_briefs

    res = run_sleep_pocket_briefs(conn, force=False)
    briefs = res.get("briefs") or []
    add_action_card(
        cards,
        {
            "id": "mnemosyne-briefs",
            "title": f"{len(briefs)} Pocket Brief(s)",
            "subtitle": "Sleep-Time pre-computed setups",
            "badge": "Briefs",
            "action_hash": "#/metis?tab=memory&sub=episodes",
        },
    )
    tool_steps.append(
        {
            "tool": "ritual_briefs",
            "status": "ok",
            "summary": f"Loaded {len(briefs)} pocket brief(s)",
            "duration_ms": 0.0,
        }
    )
    if not briefs:
        return "No Pocket Briefs ready yet — none of your tracked names have earnings <7d, buy-zone hits, or due decisions.", ["/huddle", "/dream"]
    lines = ["**Pre-Computed Pocket Briefs:**"] + [f"- **{b['title']}** — {b['summary']}" for b in briefs[:4]]
    return "\n".join(lines), ["/huddle", "/challenge ", "/resume"]


def try_fast_path_ritual(
    conn: sqlite3.Connection,
    message: str,
    *,
    thread_id: Optional[int] = None,
    channel: str = "web",
    active_context: Optional[Dict[str, Any]] = None,
    speed_mode: str = "fast",
    streamed: bool = False,
) -> Optional[Dict[str, Any]]:
    """Execute a Quick Natural Ritual with zero LLM calls if the message matches."""
    intent = parse_ritual_intent(message)
    if intent is None:
        return None

    import time

    t_turn0 = time.perf_counter()
    clean_msg = (message or "").strip()
    tid = _ensure_fast_path_thread(conn, clean_msg, thread_id=thread_id, active_context=active_context)
    cards: Dict[str, Dict[str, Any]] = {}
    ui_commands: List[Dict[str, Any]] = []
    tool_steps: List[Dict[str, Any]] = []

    ritual = intent["ritual"]
    if ritual == "dj_set":
        reply_text, quick_replies = _handle_dj_set(conn, intent, cards, ui_commands, tool_steps)
    elif ritual == "catchup":
        reply_text, quick_replies = _handle_catchup(conn, intent, active_context, cards, tool_steps)
    elif ritual == "debate":
        reply_text, quick_replies = _handle_debate(conn, intent, active_context, cards, ui_commands, tool_steps)
    elif ritual == "mood":
        reply_text, quick_replies = _handle_mood(conn, intent, cards, ui_commands, tool_steps)
    elif ritual == "show":
        reply_text, quick_replies = _handle_show(conn, intent, cards, ui_commands, tool_steps)
    elif ritual == "sleep":
        reply_text, quick_replies = _handle_sleep(conn, intent, cards, ui_commands, tool_steps)
    elif ritual == "wake":
        reply_text, quick_replies = _handle_wake(conn, cards, ui_commands, tool_steps)
    elif ritual == "handoff":
        reply_text, quick_replies = _handle_handoff(conn, intent, cards, tool_steps)
    elif ritual == "dream":
        reply_text, quick_replies = _handle_dream(conn, cards, tool_steps)
    elif ritual == "closeout":
        reply_text, quick_replies = _handle_closeout(conn, cards, tool_steps)
    elif ritual == "decide":
        reply_text, quick_replies = _handle_decide(conn, intent, cards, tool_steps)
    elif ritual == "resume":
        reply_text, quick_replies = _handle_resume(conn, cards, tool_steps)
    elif ritual == "challenge":
        reply_text, quick_replies = _handle_challenge(conn, intent, active_context, cards, tool_steps)
    elif ritual == "huddle":
        reply_text, quick_replies = _handle_huddle(conn, cards, tool_steps)
    elif ritual == "run_playbook":
        reply_text, quick_replies = _handle_run_playbook(conn, intent, cards, tool_steps)
    elif ritual == "nightmare":
        reply_text, quick_replies = _handle_nightmare(conn, cards, tool_steps)
    elif ritual == "briefs":
        reply_text, quick_replies = _handle_briefs(conn, cards, tool_steps)
    elif ritual == "seed_zettel":
        reply_text, quick_replies = _handle_seed_zettel(conn, intent, cards, ui_commands, tool_steps)
    else:
        return None

    total_ms = round((time.perf_counter() - t_turn0) * 1000.0, 1)
    for st in tool_steps:
        st["duration_ms"] = total_ms
    timings = {
        "total_ms": total_ms,
        "llm_ms": 0.0,
        "tools_ms": total_ms,
        "llm_calls": 0,
        "tools_count": len(tool_steps),
        "tools_offered": 0,
        "speed_mode": speed_mode or "fast",
        "streamed": streamed,
        "fast_path": True,
        "ritual": ritual,
    }
    return _ma_finalize_turn()(
        conn,
        tid=tid,
        clean_msg=clean_msg,
        final_text=reply_text,
        used_model="fast-path",
        tool_steps=tool_steps,
        cards=cards,
        ui_commands=ui_commands,
        pending_created=[],
        timings=timings,
        quick_replies=quick_replies,
        active_context=active_context,
    )
