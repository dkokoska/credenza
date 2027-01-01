from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
from typing import Any, Dict, List, Optional

_REEL_YT_URL_RE = re.compile(
    r"(https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s]+|shorts/[A-Za-z0-9_-]{6,}|live/[A-Za-z0-9_-]{6,}|@[A-Za-z0-9._-]+|channel/UC[A-Za-z0-9_-]+)|youtu\.be/[A-Za-z0-9_-]{6,}[^\s]*))",
    flags=re.IGNORECASE,
)
_CACHED_PUBLIC_URL: Optional[str] = None
_REGISTERED = False


def resolve_credenza_https_url() -> str:
    """Resolve an HTTPS Credenza base URL from env or local tailscale status (cached)."""
    global _CACHED_PUBLIC_URL
    if _CACHED_PUBLIC_URL is not None:
        return _CACHED_PUBLIC_URL

    env_url = str(os.environ.get("CREDENZA_PUBLIC_URL") or "").strip().rstrip("/")
    if env_url.startswith("https://"):
        _CACHED_PUBLIC_URL = env_url
        return _CACHED_PUBLIC_URL

    try:
        proc = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            data = json.loads(proc.stdout)
            dns_name = str(((data.get("Self") or {}).get("DNSName")) or "").strip().rstrip(".")
            if dns_name:
                _CACHED_PUBLIC_URL = f"https://{dns_name}:8440"
                return _CACHED_PUBLIC_URL
    except Exception:
        pass

    _CACHED_PUBLIC_URL = ""
    return _CACHED_PUBLIC_URL


def build_reel_inline_keyboard(video_id: str) -> Dict[str, Any]:
    rows: List[List[Dict[str, str]]] = []
    base = resolve_credenza_https_url()
    if base.startswith("https://"):
        rows.append(
            [
                {"text": "🎬 Watch", "url": f"{base}/#/reel/watch/{video_id}"},
                {"text": "🎧 Audio", "url": f"{base}/#/reel/watch/{video_id}?audio=1"},
            ]
        )
    rows.append(
        [
            {"text": "✨ AI Brief", "callback_data": f"reel_brief:{video_id}"},
            {"text": "📺 Cast TV", "callback_data": f"reel_cast:{video_id}"},
        ]
    )
    return {"inline_keyboard": rows}


def extract_youtube_share_url(text: str) -> Optional[str]:
    clean = (text or "").strip()
    if not clean:
        return None
    if re.match(r"^/(?:web|deep|clip|new|reset|help|start)(?:@\w+)?\b", clean, flags=re.IGNORECASE):
        return None
    m_cmd = re.match(r"^/reel(?:@\w+)?(?:\s+(.*))?$", clean, flags=re.IGNORECASE | re.DOTALL)
    if m_cmd:
        arg = str(m_cmd.group(1) or "").strip()
        m_url = _REEL_YT_URL_RE.search(arg)
        return m_url.group(1).rstrip(".,);]") if m_url else None
    if len(clean) >= 240:
        return None
    if "?" in clean and "youtube.com/watch?" not in clean.lower() and "youtu.be/" not in clean.lower():
        return None
    stripped_url_text = _REEL_YT_URL_RE.sub("", clean).strip()
    if stripped_url_text.endswith("?") or len(stripped_url_text) > 120:
        return None
    m_url = _REEL_YT_URL_RE.search(clean)
    return m_url.group(1).rstrip(".,);]") if m_url else None


def _fmt_duration(sec: Any) -> str:
    try:
        total = int(round(float(sec or 0)))
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m}:{s:02d}"


def handle_reel_telegram_callback(
    conn: sqlite3.Connection,
    verb: str,
    raw_aid: str,
    token: str,
    cb_id: str,
) -> Optional[Dict[str, Any]]:
    from ...core import metis_telegram

    if verb == "reel_brief" and raw_aid:
        vid = raw_aid.strip()
        if token and cb_id:
            try:
                metis_telegram._tg_call(
                    token,
                    "answerCallbackQuery",
                    http_method="POST",
                    json_body={"callback_query_id": cb_id, "text": "Generating AI Brief…"},
                    timeout=8,
                )
            except Exception:
                pass
        from .db import get_reel_connection
        from .extras import generate_video_ai_brief

        rconn = get_reel_connection()
        try:
            brief = generate_video_ai_brief(rconn, vid, force=False)
            summary = str(brief.get("summary") or "").strip()
            takeaways = [str(t).strip() for t in (brief.get("takeaways") or []) if str(t).strip()][:5]
            lines = [f"✨ **AI Brief: {brief.get('title') or vid}**"]
            if summary:
                lines.append("")
                lines.append(summary)
            if takeaways:
                lines.append("")
                for t in takeaways:
                    lines.append(f"- {t}")
            reply_msg = "\n".join(lines)
        except Exception as exc:
            reply_msg = f"Could not generate AI Brief for `{vid}`: {exc}"
        finally:
            rconn.close()
        metis_telegram.send_telegram_push(
            conn,
            reply_msg,
            silent=False,
            reply_markup=build_reel_inline_keyboard(vid),
        )
        return {"status": "callback_resolved", "message": reply_msg}

    if verb == "reel_cast" and raw_aid:
        vid = raw_aid.strip()
        from ..watchroom.firetv import list_tv_devices, play_trailer_on_firetv
        from ..watchroom.googletv import play_trailer_on_googletv

        try:
            devices = list_tv_devices(conn)
            if not devices:
                reply_msg = "No living room TV device is configured in Tube."
            else:
                dev = devices[0]
                dev_id = int(dev["id"])
                if str(dev.get("device_type") or "").lower() == "googletv":
                    asyncio.run(play_trailer_on_googletv(conn, dev_id, vid))
                else:
                    play_trailer_on_firetv(conn, dev_id, vid)
                reply_msg = f"📺 Sent `{vid}` to **{dev.get('name') or 'TV'}**."
        except Exception as exc:
            reply_msg = f"TV cast failed for `{vid}`: {exc}"
        if token and cb_id:
            try:
                metis_telegram._tg_call(
                    token,
                    "answerCallbackQuery",
                    http_method="POST",
                    json_body={"callback_query_id": cb_id, "text": reply_msg[:180]},
                    timeout=8,
                )
            except Exception:
                pass
        metis_telegram.send_telegram_push(conn, reply_msg, silent=False)
        return {"status": "callback_resolved", "message": reply_msg}

    return None


def handle_reel_telegram_message(conn: sqlite3.Connection, text: str) -> Optional[Dict[str, Any]]:
    yt_share_url = extract_youtube_share_url(text)
    if not yt_share_url:
        return None

    from ...core import metis_telegram
    from ...core.metis_db import push_ui_command
    from .db import add_to_queue, get_reel_connection, upsert_channel
    from .youtube_client import get_video_detail, resolve_any_youtube_url

    rconn = get_reel_connection()
    try:
        resolved = resolve_any_youtube_url(rconn, yt_share_url)
        kind = str(resolved.get("kind") or "")
        rid = str(resolved.get("id") or "").strip()
        if kind == "video" and rid:
            title = str(resolved.get("title") or "").strip()
            ch_id = resolved.get("channel_id") or ""
            ch_title = str(resolved.get("channel_title") or "YouTube").strip()
            thumb = resolved.get("thumbnail_url")
            dur = resolved.get("duration_sec")
            if not title or not dur:
                try:
                    detail = get_video_detail(rconn, rid)
                    title = title or str(detail.get("title") or rid)
                    ch_id = ch_id or detail.get("channel_id") or ""
                    ch_title = ch_title if ch_title != "YouTube" else str(detail.get("channel_title") or "YouTube")
                    thumb = thumb or detail.get("thumbnail_url")
                    dur = dur or detail.get("duration_sec")
                except Exception:
                    pass
            item = add_to_queue(
                rconn,
                video_id=rid,
                title=title or rid,
                channel_id=ch_id,
                channel_title=ch_title,
                thumbnail_url=thumb,
                duration_sec=dur,
            )
            push_ui_command({"type": "reel_queue_changed", "video_id": rid})
            dur_label = _fmt_duration(item.get("duration_sec") or dur)
            meta_line = f"_{ch_title}_ · {dur_label}" if dur_label else f"_{ch_title}_"
            reply_reel = f"🎬 Queued in Reel: **{item.get('title') or title or rid}**\n{meta_line}"
            metis_telegram.send_telegram_push(
                conn,
                reply_reel,
                silent=False,
                reply_markup=build_reel_inline_keyboard(rid),
            )
            return {"status": "reel_queued", "reply": reply_reel, "video_id": rid}
        if kind == "channel" and rid:
            ch_title = str(resolved.get("title") or rid).strip()
            upsert_channel(rconn, channel_id=rid, title=ch_title, handle=resolved.get("handle"))
            reply_reel = f"📺 Added channel to Reel: **{ch_title}**"
            metis_telegram.send_telegram_push(conn, reply_reel, silent=False)
            return {"status": "reel_channel_added", "reply": reply_reel, "channel_id": rid}
    except Exception as exc:
        err_msg = f"Could not queue YouTube link in Reel: {exc}"
        metis_telegram.send_telegram_push(conn, err_msg, silent=False)
        return {"status": "reel_error", "reply": err_msg}
    finally:
        rconn.close()
    return None


def register_reel_telegram_hooks() -> None:
    global _REGISTERED
    if _REGISTERED:
        return
    from ...core.metis_telegram import register_telegram_callback_hook, register_telegram_message_hook

    register_telegram_callback_hook(handle_reel_telegram_callback)
    register_telegram_message_hook(handle_reel_telegram_message)
    _REGISTERED = True
