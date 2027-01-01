from __future__ import annotations

import asyncio
import html as html_lib
import logging
import re
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

from .database import get_connection
from .metis_db import get_metis_config, save_metis_config

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org/bot"

_CATEGORY_LABELS: Dict[str, Tuple[str, str]] = {
    "morning_brief": ("☀️", "Morning Brief"),
    "nooner": ("🌞", "The Nooner"),
    "day_wrap": ("🌇", "Day Wrap"),
    "holding_guard": ("🛡️", "Holding Guard"),
    "prebuy": ("🎯", "Pre-Buy Zone"),
    "sitroom_watch": ("🌍", "Briefcase Watch"),
    "sitroom_homeland": ("🏛️", "Homeland Alert"),
    "sitroom_flashpoint": ("🚨", "Confirmed Escalation"),
    "sitroom_odds_shock": ("⚡", "Odds Shock"),
    "sitroom_convergence": ("📡", "Stream Convergence"),
    "news_pulse": ("📡", "Alpha News Regime"),
    "tactical_market": ("📊", "Tactical Market"),
    "holding_video": ("🎬", "Holding Video"),
    "bargain_radar": ("💎", "Bargain Radar"),
    "sports_live": ("🏟️", "Live Game"),
    "chef_prep": ("🍳", "Kitchen Prep"),
    "decision_review": ("🧭", "Decision Check-In"),
    "timer": ("⏰", "Timer"),
    "reminder": ("⏰", "Reminder"),
}

_ALWAYS_PUSH_CATEGORIES = {
    "morning_brief",
    "nooner",
    "day_wrap",
    "timer",
    "reminder",
    "holding_guard",
    "sitroom_homeland",
    "sitroom_flashpoint",
    "sitroom_odds_shock",
    "sitroom_convergence",
}
_FLASH_ESCALATION_CATEGORIES = {
    "sitroom_homeland",
    "sitroom_flashpoint",
    "sitroom_odds_shock",
    "sitroom_convergence",
    "sitroom_watch",
}
_HIGH_ONLY_PUSH_CATEGORIES = {
    "prebuy",
    "sitroom_watch",
    "news_pulse",
    "tactical_market",
    "chef_prep",
}


def format_nudge_for_telegram(nudge: Dict[str, Any]) -> str:
    """Format a Metis nudge into clean, scannable Telegram Markdown (zero [snake_case] prefixes)."""
    cat = str(nudge.get("category") or "").strip().lower()
    title = str(nudge.get("title") or "").strip()
    body = str(nudge.get("body") or "").strip()
    icon, label = _CATEGORY_LABELS.get(cat, ("•", ""))

    if cat in ("morning_brief", "day_wrap"):
        prefix = "Morning Brief" if cat == "morning_brief" else "Day Wrap"
        rest = re.sub(rf"^{re.escape(prefix)}\s*[·—-]\s*", "", title, flags=re.IGNORECASE).strip()
        header = f"{icon} **{label}**" + (f" — {rest}" if rest else "")
        return f"{header}\n\n{body}" if body else header

    header = f"{icon} **{title}**" if title else (f"{icon} **{label}**" if label else "")
    if not header:
        return body
    return f"{header}\n{body}" if body else header


def format_nudge_bundle_for_telegram(
    nudges: List[Dict[str, Any]],
    *,
    header: str = "⚡ Metis Pulse",
) -> str:
    """Format multiple nudges into one clean, separated Telegram message."""
    if not nudges:
        return ""
    if len(nudges) == 1:
        return format_nudge_for_telegram(nudges[0])
    blocks = [f"**{header} ({len(nudges)} updates)**"]
    for n in nudges:
        blocks.append(format_nudge_for_telegram(n))
    return "\n\n".join(b for b in blocks if b)


def select_telegram_nudges(
    nudges: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    *,
    quiet: bool,
) -> List[Dict[str, Any]]:
    """Filter nudges for Telegram delivery, enforcing Quiet Hours and streamlined routing."""
    if not nudges or not cfg.get("telegram_enabled"):
        return []
    tg_filter = str(cfg.get("telegram_nudge_filter") or "streamlined").strip().lower()
    if tg_filter == "off":
        return []
    if quiet:
        return []
    # Sparks are strictly in-app brain candy — never push to Telegram even on "all"
    nudges = [n for n in nudges if not str(n.get("category") or "").strip().lower().startswith("spark_")]
    if not nudges:
        return []
    if tg_filter == "all":
        return list(nudges)

    selected: List[Dict[str, Any]] = []
    for n in nudges:
        cat = str(n.get("category") or "").strip().lower()
        sev = str(n.get("severity") or "").strip().lower()
        if cat in _ALWAYS_PUSH_CATEGORIES:
            selected.append(n)
        elif cat in _HIGH_ONLY_PUSH_CATEGORIES and sev == "high":
            selected.append(n)
    return selected


def select_telegram_nudges_with_mode(
    nudges: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    *,
    quiet: bool,
) -> Tuple[List[Dict[str, Any]], bool]:
    """Return (nudges_to_send, silent_flag), honoring quiet_hours_flash_mode for flash escalations."""
    if not nudges or not cfg.get("telegram_enabled"):
        return [], False
    tg_filter = str(cfg.get("telegram_nudge_filter") or "streamlined").strip().lower()
    if tg_filter == "off":
        return [], False
    # Sparks stay strictly in-app regardless of mode
    nudges = [n for n in nudges if not str(n.get("category") or "").strip().lower().startswith("spark_")]
    if not nudges:
        return [], False
    if not quiet:
        return select_telegram_nudges(nudges, cfg, quiet=False), False

    mode = str(cfg.get("quiet_hours_flash_mode") or "silent").strip().lower()
    if mode == "block":
        return [], True

    flashes: List[Dict[str, Any]] = []
    for n in nudges:
        cat = str(n.get("category") or "").strip().lower()
        sev = str(n.get("severity") or "").strip().lower()
        if cat in _FLASH_ESCALATION_CATEGORIES and (cat != "sitroom_watch" or sev == "high"):
            flashes.append(n)
    return flashes, (mode != "audible")


def _tg_call(
    token: str,
    method: str,
    *,
    http_method: str = "GET",
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    timeout: int = 12,
) -> Dict[str, Any]:
    clean_tok = (token or "").strip()
    if not clean_tok:
        raise ValueError("Telegram Bot Token is not configured.")
    url = f"{TELEGRAM_API_BASE}{clean_tok}/{method}"
    try:
        if http_method.upper() == "POST":
            resp = requests.post(url, json=json_body or {}, timeout=timeout)
        else:
            resp = requests.get(url, params=params or {}, timeout=timeout)
    except requests.RequestException as exc:
        safe_err = str(exc).replace(clean_tok, "[REDACTED]")
        raise ValueError(f"Telegram network error: {safe_err}") from None

    if resp.status_code != 200:
        safe_body = resp.text[:220].replace(clean_tok, "[REDACTED]")
        raise ValueError(f"Telegram API HTTP {resp.status_code}: {safe_body}")
    try:
        data = resp.json()
    except Exception as exc:
        raise ValueError(f"Telegram returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or not data.get("ok"):
        raise ValueError(f"Telegram API error: {(data or {}).get('description') or 'Unknown error'}")
    return data


def probe_telegram_bot(token: str, conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Verify a Telegram Bot token via getMe and store bot username if conn is provided."""
    data = _tg_call(token, "getMe", http_method="GET", timeout=10)
    res = data.get("result") or {}
    username = str(res.get("username") or "").strip()
    first_name = str(res.get("first_name") or "").strip()
    if conn is not None and username:
        save_metis_config(conn, {"telegram_bot_username": username})
    return {
        "ok": True,
        "id": res.get("id"),
        "username": username,
        "first_name": first_name,
    }


def pair_latest_telegram_chat(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Poll recent Telegram getUpdates to pair the user's DM chat ID."""
    cfg = get_metis_config(conn)
    token = str(cfg.get("telegram_bot_token") or "").strip()
    if not token:
        raise ValueError("Enter and save your Telegram Bot Token first.")

    data = _tg_call(token, "getUpdates", http_method="GET", params={"limit": 15, "timeout": 1}, timeout=10)
    updates = data.get("result") or []
    if not updates:
        raise ValueError(
            "No recent messages found. Open Telegram, send 'hi' to your bot, then click Pair Latest Chat again."
        )

    chosen_chat: Optional[Dict[str, Any]] = None
    max_uid = int(cfg.get("telegram_last_update_id") or 0)
    for upd in updates:
        if not isinstance(upd, dict):
            continue
        uid = int(upd.get("update_id") or 0)
        if uid > max_uid:
            max_uid = uid
        msg = upd.get("message") or (upd.get("callback_query") or {}).get("message") or {}
        if isinstance(msg, dict) and isinstance(msg.get("chat"), dict):
            chosen_chat = msg["chat"]

    if not chosen_chat or chosen_chat.get("id") is None:
        raise ValueError("Found updates, but no valid chat metadata to pair.")

    chat_id = str(chosen_chat["id"])
    uname = str(chosen_chat.get("username") or "").strip()
    name_label = " ".join(
        p for p in [str(chosen_chat.get("first_name") or "").strip(), str(chosen_chat.get("last_name") or "").strip()] if p
    ).strip()
    chat_label = f"@{uname}" if uname else (name_label or f"Chat {chat_id}")

    save_metis_config(
        conn,
        {
            "telegram_enabled": True,
            "telegram_allowed_chat_id": chat_id,
            "telegram_chat_label": chat_label,
            "telegram_last_update_id": max_uid,
        },
    )

    try:
        send_telegram_push(
            conn,
            "Metis linked! You can text me anytime for market updates, Sidequest help, or pending approvals.",
            silent=False,
        )
    except Exception:
        pass

    return {"ok": True, "chat_id": chat_id, "chat_label": chat_label}


def _markdown_to_telegram_html(text: str) -> str:
    """Convert Metis Markdown into Telegram-safe HTML while keeping links and emphasis crisp."""
    raw = str(text or "")
    placeholders: List[str] = []

    def _stash(html_fragment: str) -> str:
        token = f"\x00TGPH{len(placeholders)}\x00"
        placeholders.append(html_fragment)
        return token

    raw = re.sub(
        r"```[a-zA-Z0-9_+-]*\n?([\s\S]*?)```",
        lambda m: _stash(f"<pre><code>{html_lib.escape(m.group(1).strip())}</code></pre>"),
        raw,
    )
    raw = re.sub(
        r"`([^`\n]+)`",
        lambda m: _stash(f"<code>{html_lib.escape(m.group(1))}</code>"),
        raw,
    )
    raw = re.sub(
        r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)",
        lambda m: _stash(
            f'<a href="{html_lib.escape(m.group(2), quote=True)}">{html_lib.escape(m.group(1))}</a>'
        ),
        raw,
    )

    escaped = html_lib.escape(raw, quote=False)
    lines: List[str] = []
    for ln in escaped.splitlines():
        hm = re.match(r"^\s{0,3}#{1,6}\s+(.+)$", ln)
        if hm:
            lines.append(f"<b>{hm.group(1).strip()}</b>")
            continue
        bm = re.match(r"^\s*[-*]\s+(.+)$", ln)
        if bm:
            lines.append(f"• {bm.group(1)}")
            continue
        lines.append(ln)
    formatted = "\n".join(lines)

    formatted = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", formatted)
    formatted = re.sub(r"__(.+?)__", r"<b>\1</b>", formatted)
    formatted = re.sub(r"(?<!\*)\*(?!\s)([^*\n]+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", formatted)

    for idx, frag in enumerate(placeholders):
        formatted = formatted.replace(f"\x00TGPH{idx}\x00", frag)
    return formatted


def send_telegram_push(
    conn: sqlite3.Connection,
    text: str,
    *,
    silent: bool = False,
    pending_action_id: Optional[int] = None,
    task_id: Optional[int] = None,
    reply_markup: Optional[Dict[str, Any]] = None,
    parse_mode: Optional[str] = "HTML",
    preformatted_html: bool = False,
) -> Dict[str, Any]:
    """Push a text message (with optional inline Approve/Reject buttons) to the paired Telegram chat."""
    cfg = get_metis_config(conn)
    if not cfg.get("telegram_enabled"):
        return {"ok": False, "skipped": "Telegram disabled"}
    token = str(cfg.get("telegram_bot_token") or "").strip()
    chat_id = str(cfg.get("telegram_allowed_chat_id") or "").strip()
    if not token or not chat_id:
        return {"ok": False, "skipped": "Telegram bot token or paired chat ID missing"}

    clean_text = (text or "").strip()
    if not clean_text:
        return {"ok": False, "skipped": "Empty message"}

    use_html = str(parse_mode or "").strip().upper() == "HTML"
    chunk_size = 3400 if use_html else 3900
    chunks: List[str] = [clean_text[i : i + chunk_size] for i in range(0, len(clean_text), chunk_size)]
    sent_count = 0
    for idx, chunk in enumerate(chunks):
        body: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": (chunk if preformatted_html else _markdown_to_telegram_html(chunk)) if use_html else chunk,
            "disable_notification": bool(silent),
        }
        if use_html:
            body["parse_mode"] = "HTML"
        if pending_action_id is not None and idx == len(chunks) - 1:
            body["reply_markup"] = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Approve", "callback_data": f"approve:{int(pending_action_id)}"},
                        {"text": "❌ Reject", "callback_data": f"reject:{int(pending_action_id)}"},
                    ]
                ]
            }
        elif task_id is not None and idx == len(chunks) - 1:
            body["reply_markup"] = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Done", "callback_data": f"task_done:{int(task_id)}"},
                        {"text": "💤 1h", "callback_data": f"task_snooze_1h:{int(task_id)}"},
                        {"text": "⏰ Tomorrow", "callback_data": f"task_snooze_tmrw:{int(task_id)}"},
                    ]
                ]
            }
        elif reply_markup is not None and idx == len(chunks) - 1:
            body["reply_markup"] = reply_markup
        try:
            _tg_call(token, "sendMessage", http_method="POST", json_body=body, timeout=12)
        except ValueError as exc:
            if use_html and ("parse" in str(exc).lower() or "http 400" in str(exc).lower()):
                fallback_body = dict(body)
                fallback_body.pop("parse_mode", None)
                fallback_body["text"] = chunk
                _tg_call(token, "sendMessage", http_method="POST", json_body=fallback_body, timeout=12)
            else:
                raise
        sent_count += 1
    return {"ok": True, "sent_chunks": sent_count}


def send_telegram_voice(
    conn: sqlite3.Connection,
    ogg_bytes: bytes,
    *,
    caption: str = "",
    duration_sec: int = 0,
    silent: bool = False,
    filename: str = "the-nooner.ogg",
    preformatted_html: bool = False,
) -> Dict[str, Any]:
    """Send a playable OGG/Opus voice note to the paired Telegram chat."""
    cfg = get_metis_config(conn)
    if not cfg.get("telegram_enabled"):
        return {"ok": False, "skipped": "Telegram disabled"}
    token = str(cfg.get("telegram_bot_token") or "").strip()
    chat_id = str(cfg.get("telegram_allowed_chat_id") or "").strip()
    if not token or not chat_id:
        return {"ok": False, "skipped": "Telegram bot token or paired chat ID missing"}
    if not ogg_bytes or len(ogg_bytes) < 64:
        return {"ok": False, "skipped": "Voice audio payload is empty"}

    url = f"{TELEGRAM_API_BASE}{token}/sendVoice"
    data: Dict[str, Any] = {
        "chat_id": chat_id,
        "disable_notification": "true" if silent else "false",
    }
    clean_caption = (caption or "").strip()
    if clean_caption:
        cap_text = clean_caption[:1000] if preformatted_html else _markdown_to_telegram_html(clean_caption[:1000])[:1000]
        data["caption"] = cap_text
        data["parse_mode"] = "HTML"
    if duration_sec and int(duration_sec) > 0:
        data["duration"] = str(int(duration_sec))

    files = {"voice": (filename, ogg_bytes, "audio/ogg")}
    try:
        resp = requests.post(url, data=data, files=files, timeout=45)
        resp.encoding = "utf-8"
        if resp.status_code >= 400:
            raise ValueError(f"Telegram sendVoice HTTP {resp.status_code}: {resp.text[:240]}")
        payload = resp.json()
        if not payload.get("ok"):
            raise ValueError(f"Telegram sendVoice failed: {payload.get('description') or 'unknown error'}")
        return {"ok": True, "message_id": (payload.get("result") or {}).get("message_id")}
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Telegram sendVoice error: {exc}") from exc


_CALLBACK_HOOKS: List[Callable[[sqlite3.Connection, str, str, str, str], Optional[Dict[str, Any]]]] = []
_MESSAGE_HOOKS: List[Callable[[sqlite3.Connection, str], Optional[Dict[str, Any]]]] = []


def register_telegram_callback_hook(
    hook: Callable[[sqlite3.Connection, str, str, str, str], Optional[Dict[str, Any]]],
) -> None:
    if hook not in _CALLBACK_HOOKS:
        _CALLBACK_HOOKS.append(hook)


def register_telegram_message_hook(
    hook: Callable[[sqlite3.Connection, str], Optional[Dict[str, Any]]],
) -> None:
    if hook not in _MESSAGE_HOOKS:
        _MESSAGE_HOOKS.append(hook)


def process_telegram_update(conn: sqlite3.Connection, upd: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one Telegram update strictly gated by telegram_allowed_chat_id."""
    if not isinstance(upd, dict):
        return None
    cfg = get_metis_config(conn)
    token = str(cfg.get("telegram_bot_token") or "").strip()
    allowed_chat = str(cfg.get("telegram_allowed_chat_id") or "").strip()

    uid = int(upd.get("update_id") or 0)
    if uid > int(cfg.get("telegram_last_update_id") or 0):
        save_metis_config(conn, {"telegram_last_update_id": uid})

    if not allowed_chat:
        return {"status": "ignored", "reason": "No paired chat_id configured"}

    cb = upd.get("callback_query")
    if isinstance(cb, dict):
        cb_msg = cb.get("message") or {}
        cb_chat = str((cb_msg.get("chat") or {}).get("id") or "")
        if cb_chat != allowed_chat:
            return {"status": "ignored", "reason": "Unauthorized chat callback"}

        data_str = str(cb.get("data") or "").strip()
        cb_id = str(cb.get("id") or "")
        if ":" in data_str:
            verb, raw_aid = data_str.split(":", 1)
            if verb in ("approve", "reject") and raw_aid.isdigit():
                from .metis_agent import resolve_metis_pending_action

                approve = verb == "approve"
                try:
                    resolved = resolve_metis_pending_action(
                        conn,
                        int(raw_aid),
                        approve=approve,
                        via_ui_or_telegram=True,
                    )
                    reply_msg = (
                        f"✅ Approved #{raw_aid}: {resolved.get('result_text') or resolved.get('title')}"
                        if approve
                        else f"❌ Rejected #{raw_aid}: {resolved.get('title')}"
                    )
                except Exception as exc:
                    reply_msg = f"Could not resolve #{raw_aid}: {exc}"

                if token and cb_id:
                    try:
                        _tg_call(
                            token,
                            "answerCallbackQuery",
                            http_method="POST",
                            json_body={"callback_query_id": cb_id, "text": reply_msg[:180]},
                            timeout=8,
                        )
                    except Exception:
                        pass
                send_telegram_push(conn, reply_msg, silent=False)
                return {"status": "callback_resolved", "message": reply_msg}
            if verb in ("task_done", "task_snooze_1h", "task_snooze_tmrw") and raw_aid.isdigit():
                from .metis_db import format_due_label_et, push_ui_command, snooze_task, update_task

                tid = int(raw_aid)
                try:
                    if verb == "task_done":
                        updated = update_task(conn, tid, status="done")
                        reply_msg = f"✅ Completed #{tid}: {updated['title']}"
                    elif verb == "task_snooze_1h":
                        updated = snooze_task(conn, tid, "1h")
                        reply_msg = f"💤 Snoozed #{tid} 1h → {format_due_label_et(updated.get('due_at'))}"
                    else:
                        updated = snooze_task(conn, tid, "tomorrow")
                        reply_msg = f"⏰ Snoozed #{tid} → {format_due_label_et(updated.get('due_at'))}"
                    push_ui_command({"type": "tasks_changed", "action": verb, "task": updated})
                except Exception as exc:
                    reply_msg = f"Could not update task #{tid}: {exc}"

                if token and cb_id:
                    try:
                        _tg_call(
                            token,
                            "answerCallbackQuery",
                            http_method="POST",
                            json_body={"callback_query_id": cb_id, "text": reply_msg[:180]},
                            timeout=8,
                        )
                    except Exception:
                        pass
                send_telegram_push(conn, reply_msg, silent=False)
                return {"status": "callback_resolved", "message": reply_msg}
            for hook in list(_CALLBACK_HOOKS):
                hook_res = hook(conn, verb, raw_aid, token, cb_id)
                if hook_res is not None:
                    return hook_res
        return {"status": "ignored", "reason": "Unrecognized callback_data"}

    msg = upd.get("message")
    if not isinstance(msg, dict):
        return None
    msg_chat = str((msg.get("chat") or {}).get("id") or "")
    if msg_chat != allowed_chat:
        return {"status": "ignored", "reason": "Unauthorized sender chat_id"}

    text = str(msg.get("text") or "").strip()
    if not text:
        return {"status": "ignored", "reason": "No text content"}

    if text.lower() in ("/start", "/help"):
        help_txt = (
            "Hi, I'm **Metis**. Ask me about your portfolio, Opening Tape futures, Endgame retirement, "
            "Chef recipes, Desk Timer (e.g. 'set a 15 minute timer for tea'), Gmail inbox, Sidequest maps/crafting, "
            "or say 'let's play trivia'.\n\n"
            "Shortcuts:\n"
            "- `/web <query>` — Fast Web direct live search\n"
            "- `/deep <query>` — Full multi-tool Deep reasoning\n"
            "- `/clip <url or note>` — Save to Credenza Clip Stash\n"
            "- `/new` — Start a fresh thread"
        )
        send_telegram_push(conn, help_txt, silent=False)
        return {"status": "replied", "reply": help_txt}

    if text.lower() in ("/new", "/reset"):
        save_metis_config(conn, {"telegram_active_thread_id": 0, "telegram_last_message_at": ""})
        reset_msg = "Started a fresh Metis conversation thread!"
        send_telegram_push(conn, reset_msg, silent=False)
        return {"status": "reset", "reply": reset_msg}

    m_clip = re.match(r"^/clip(?:@\w+)?(?:\s+(.*))?$", text, flags=re.IGNORECASE | re.DOTALL)
    if m_clip:
        raw_clip = str(m_clip.group(1) or "").strip()
        if not raw_clip:
            usage_msg = "Usage: `/clip <url or note>`"
            send_telegram_push(conn, usage_msg, silent=False)
            return {"status": "replied", "reply": usage_msg}
        from .clips import create_clip

        url_match = re.search(r"(https?://\S+)", raw_clip)
        clip_url = url_match.group(1).rstrip(".,);]") if url_match else ""
        clip_note = raw_clip.replace(url_match.group(1), "").strip() if url_match else raw_clip
        clip = create_clip(conn, url=clip_url, note=clip_note)
        reply_clip = (
            f"📎 Clipped #{clip['id']}: {clip['title']} "
            f"(suggested: {clip['suggested_app']})"
        )
        send_telegram_push(conn, reply_clip, silent=False)
        return {"status": "clipped", "reply": reply_clip, "clip_id": clip["id"]}

    for hook in list(_MESSAGE_HOOKS):
        hook_res = hook(conn, text)
        if hook_res is not None:
            return hook_res

    tg_speed_mode = "fast"
    clean_query = text
    m_web = re.match(r"^/web(?:@\w+)?(?:\s+(.*))?$", text, flags=re.IGNORECASE | re.DOTALL)
    m_deep = re.match(r"^/deep(?:@\w+)?(?:\s+(.*))?$", text, flags=re.IGNORECASE | re.DOTALL)
    if m_web:
        clean_query = str(m_web.group(1) or "").strip()
        if not clean_query:
            usage_msg = "Usage: `/web <your search question>`"
            send_telegram_push(conn, usage_msg, silent=False)
            return {"status": "replied", "reply": usage_msg}
        tg_speed_mode = "web"
    elif m_deep:
        clean_query = str(m_deep.group(1) or "").strip()
        if not clean_query:
            usage_msg = "Usage: `/deep <your question>`"
            send_telegram_push(conn, usage_msg, silent=False)
            return {"status": "replied", "reply": usage_msg}
        tg_speed_mode = "deep"

    active_tid: Optional[int] = None
    saved_tid = int(cfg.get("telegram_active_thread_id") or 0)
    last_iso = str(cfg.get("telegram_last_message_at") or "").strip()
    if saved_tid > 0:
        row = conn.execute(
            "SELECT id FROM core_agent_threads WHERE id = ? AND app_id = 'metis'",
            (saved_tid,),
        ).fetchone()
        if row:
            within_window = True
            if last_iso:
                try:
                    from datetime import datetime, timezone

                    last_dt = datetime.fromisoformat(last_iso.replace("Z", "+00:00"))
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    within_window = (datetime.now(timezone.utc) - last_dt).total_seconds() <= 21600
                except Exception:
                    within_window = True
            if within_window:
                active_tid = saved_tid

    from .metis_agent import run_metis_turn

    turn_res = run_metis_turn(
        conn,
        clean_query,
        thread_id=active_tid,
        channel="telegram",
        speed_mode=tg_speed_mode,
    )
    if turn_res.get("thread_id"):
        from datetime import datetime, timezone

        save_metis_config(
            conn,
            {
                "telegram_active_thread_id": int(turn_res["thread_id"]),
                "telegram_last_message_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    reply_txt = str(turn_res.get("reply") or "(No response)").strip()
    pending_list = turn_res.get("pending_actions") or []
    first_pending_id = int(pending_list[0]["id"]) if pending_list else None
    send_telegram_push(conn, reply_txt, silent=False, pending_action_id=first_pending_id)
    return {"status": "replied", "reply": reply_txt, "pending_action_id": first_pending_id}


def _poll_telegram_once_sync() -> Tuple[bool, str]:
    conn = get_connection()
    try:
        cfg = get_metis_config(conn)
        if not cfg.get("enabled", True) or not cfg.get("telegram_enabled"):
            return False, "disabled"
        try:
            from .metis_agent import check_and_notify_desk_timer_completion, check_and_notify_due_tasks

            check_and_notify_desk_timer_completion(conn)
            check_and_notify_due_tasks(conn)
        except Exception:
            pass
        token = str(cfg.get("telegram_bot_token") or "").strip()
        allowed_chat = str(cfg.get("telegram_allowed_chat_id") or "").strip()
        if not token or not allowed_chat:
            return False, "unpaired"
        offset = int(cfg.get("telegram_last_update_id") or 0) + 1
    finally:
        conn.close()

    data = _tg_call(
        token,
        "getUpdates",
        http_method="GET",
        params={"offset": offset, "timeout": 18, "allowed_updates": '["message","callback_query"]'},
        timeout=25,
    )
    updates = data.get("result") or []
    if not updates:
        return True, "empty"

    conn2 = get_connection()
    try:
        for upd in updates:
            try:
                process_telegram_update(conn2, upd)
            except Exception:
                logger.exception("Error processing Telegram update")
    finally:
        conn2.close()
    return True, f"processed:{len(updates)}"


async def _telegram_polling_loop() -> None:
    try:
        await asyncio.sleep(12.0)
        while True:
            try:
                active, _ = await asyncio.to_thread(_poll_telegram_once_sync)
                await asyncio.sleep(0.5 if active else 5.0)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("Telegram poll cycle warning: %s", exc)
                await asyncio.sleep(10.0)
    except asyncio.CancelledError:
        return


def start_telegram_poller() -> asyncio.Task:
    return asyncio.create_task(_telegram_polling_loop())


async def stop_telegram_poller(task: Optional[asyncio.Task]) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
