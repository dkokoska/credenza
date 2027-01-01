"""Daily 12:00 PM ET 'The Nooner' multimedia broadcast pipeline for Metis."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
import io
import json
import logging
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple
import wave
from zoneinfo import ZoneInfo

from .database import register_schema_initializer
from .llm import call_gemini_json, resolve_gemini_api_key
from .metis_db import get_metis_config, get_task_rollup_summary
from .metis_telegram import send_telegram_push, send_telegram_voice
from .metis_tts import DEFAULT_ORPHEUS_VOICE, DEFAULT_TTS_VOICE, synthesize_metis_speech_with_meta
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

logger = logging.getLogger(__name__)

_NOONER_AUDIO_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "metis_nooner"
_CHAPTER_ORDER = ("markets", "youtube", "briefcase", "desk")
_CHAPTER_ACCENTS = {
    "markets": "emerald",
    "youtube": "amber",
    "briefcase": "rose",
    "desk": "cyan",
}
_CHAPTER_DEFAULT_TITLES = {
    "markets": "Midday Markets & Portfolio",
    "youtube": "Morning YouTube Highlights",
    "briefcase": "Briefcase Breaking Intel",
    "desk": "Desk & Afternoon Radar",
}


def init_metis_nooner_schema(conn: sqlite3.Connection) -> None:
    from .database import table_exists

    if table_exists(conn, "metis_nooner_editions"):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metis_nooner_editions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            edition_date TEXT NOT NULL UNIQUE,
            is_weekend INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            headline TEXT NOT NULL,
            summary_md TEXT NOT NULL,
            spoken_script TEXT NOT NULL,
            chapters_json TEXT NOT NULL,
            sources_json TEXT NOT NULL DEFAULT '{}',
            model_used TEXT NOT NULL DEFAULT '',
            audio_duration_sec REAL NOT NULL DEFAULT 0,
            audio_engine TEXT NOT NULL DEFAULT '',
            telegram_text_sent INTEGER NOT NULL DEFAULT 0,
            telegram_voice_sent INTEGER NOT NULL DEFAULT 0,
            played_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_metis_nooner_date ON metis_nooner_editions(edition_date DESC)"
    )


register_schema_initializer(init_metis_nooner_schema)


def _eastern_now(now_utc: Optional[datetime] = None) -> datetime:
    eff = now_utc or datetime.now(timezone.utc)
    if eff.tzinfo is None:
        eff = eff.replace(tzinfo=timezone.utc)
    try:
        return eff.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return eff.astimezone(timezone(timedelta(hours=-5)))


def _prune_old_audio(keep_days: int = 14) -> None:
    if not _NOONER_AUDIO_DIR.is_dir():
        return
    cutoff = time.time() - max(1, keep_days) * 86400
    for f in _NOONER_AUDIO_DIR.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
        except Exception:
            pass


def _chapter_wav_path(edition_date: str, chapter_idx: int) -> Path:
    safe = re.sub(r"[^0-9-]", "", edition_date)
    return _NOONER_AUDIO_DIR / f"{safe}_ch_{chapter_idx}.wav"


def _full_wav_path(edition_date: str) -> Path:
    safe = re.sub(r"[^0-9-]", "", edition_date)
    return _NOONER_AUDIO_DIR / f"{safe}_full.wav"


def _full_ogg_path(edition_date: str) -> Path:
    safe = re.sub(r"[^0-9-]", "", edition_date)
    return _NOONER_AUDIO_DIR / f"{safe}_full.ogg"


def _wav_duration_sec(wav_bytes: bytes) -> float:
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            if rate > 0:
                return round(frames / float(rate), 2)
    except Exception:
        pass
    return 0.0


def _concat_wav_segments(wav_list: List[bytes], pause_sec: float = 0.45) -> Tuple[bytes, float]:
    """Concatenate compatible PCM WAV payloads with a short silence gap between chapters."""
    valid = [w for w in wav_list if w and len(w) >= 44]
    if not valid:
        return b"", 0.0
    params: Optional[wave._wave_params] = None
    chunks: List[bytes] = []
    total_frames = 0
    for w in valid:
        try:
            with wave.open(io.BytesIO(w), "rb") as wf:
                p = wf.getparams()
                if params is None:
                    params = p
                elif (p.nchannels, p.sampwidth, p.framerate) != (
                    params.nchannels,
                    params.sampwidth,
                    params.framerate,
                ):
                    continue
                frames = wf.readframes(wf.getnframes())
                if chunks and pause_sec > 0:
                    silence_frames = int(params.framerate * pause_sec)
                    chunks.append(b"\x00" * (silence_frames * params.nchannels * params.sampwidth))
                    total_frames += silence_frames
                chunks.append(frames)
                total_frames += wf.getnframes()
        except Exception:
            continue
    if params is None or not chunks:
        return valid[0], _wav_duration_sec(valid[0])
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(params.nchannels)
        wf.setsampwidth(params.sampwidth)
        wf.setframerate(params.framerate)
        wf.writeframes(b"".join(chunks))
    duration = round(total_frames / float(params.framerate), 2) if params.framerate > 0 else 0.0
    return out.getvalue(), duration


def _convert_wav_to_ogg_opus(wav_path: Path, ogg_path: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not wav_path.is_file():
        return False
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(wav_path),
        "-c:a",
        "libopus",
        "-b:a",
        "32k",
        "-ac",
        "1",
        "-ar",
        "24000",
        str(ogg_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=90,
            creationflags=creationflags,
        )
        return proc.returncode == 0 and ogg_path.is_file() and ogg_path.stat().st_size > 128
    except Exception as exc:
        logger.warning("ffmpeg OGG conversion failed for The Nooner: %s", exc)
        return False


def _row_to_edition(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        chapters = json.loads(row["chapters_json"] or "[]")
        if not isinstance(chapters, list):
            chapters = []
    except Exception:
        chapters = []
    try:
        sources = json.loads(row["sources_json"] or "{}")
        if not isinstance(sources, dict):
            sources = {}
    except Exception:
        sources = {}
    ed_date = str(row["edition_date"])
    full_ogg = _full_ogg_path(ed_date)
    full_wav = _full_wav_path(ed_date)
    has_audio = full_wav.is_file() or any(
        _chapter_wav_path(ed_date, idx).is_file() for idx in range(len(chapters))
    )
    return {
        "id": int(row["id"]),
        "edition_date": ed_date,
        "is_weekend": bool(row["is_weekend"]),
        "title": str(row["title"]),
        "headline": str(row["headline"]),
        "summary_md": str(row["summary_md"]),
        "spoken_script": str(row["spoken_script"]),
        "chapters": chapters,
        "sources": sources,
        "model_used": str(row["model_used"] or ""),
        "audio_duration_sec": float(row["audio_duration_sec"] or 0.0),
        "audio_engine": str(row["audio_engine"] or ""),
        "has_audio": has_audio,
        "has_ogg": full_ogg.is_file(),
        "telegram_text_sent": bool(row["telegram_text_sent"]),
        "telegram_voice_sent": bool(row["telegram_voice_sent"]),
        "played_at": row["played_at"],
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def get_nooner_edition(conn: sqlite3.Connection, edition_date: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT * FROM metis_nooner_editions WHERE edition_date = ?",
        (str(edition_date or "").strip(),),
    ).fetchone()
    return _row_to_edition(row) if row else None


def list_recent_nooner_editions(conn: sqlite3.Connection, limit: int = 7) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT edition_date, is_weekend, title, headline, audio_duration_sec, played_at, created_at "
        "FROM metis_nooner_editions ORDER BY edition_date DESC LIMIT ?",
        (max(1, min(30, int(limit))),),
    ).fetchall()
    return [
        {
            "edition_date": str(r["edition_date"]),
            "is_weekend": bool(r["is_weekend"]),
            "title": str(r["title"]),
            "headline": str(r["headline"]),
            "audio_duration_sec": float(r["audio_duration_sec"] or 0.0),
            "played_at": r["played_at"],
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]


def get_latest_nooner_payload(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    et_now = _eastern_now(now_utc)
    today_et = et_now.strftime("%Y-%m-%d")
    row = conn.execute(
        "SELECT * FROM metis_nooner_editions ORDER BY edition_date DESC LIMIT 1"
    ).fetchone()
    edition = _row_to_edition(row) if row else None
    today_row = conn.execute(
        "SELECT id, played_at FROM metis_nooner_editions WHERE edition_date = ?",
        (today_et,),
    ).fetchone()
    has_today = today_row is not None
    ready_unplayed = bool(today_row is not None and not today_row["played_at"])
    return {
        "edition": edition,
        "today_date": today_et,
        "has_today": has_today,
        "ready_unplayed": ready_unplayed,
        "recent": list_recent_nooner_editions(conn, limit=7),
    }


def mark_nooner_played(conn: sqlite3.Connection, edition_date: str) -> Optional[Dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE metis_nooner_editions SET played_at = ?, updated_at = ? WHERE edition_date = ?",
        (now_iso, now_iso, str(edition_date or "").strip()),
    )
    conn.commit()
    return get_nooner_edition(conn, edition_date)


def collect_nooner_context(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Gather all 4 pillars for The Nooner safely; individual failures never abort generation."""
    et_now = _eastern_now(now_utc)
    is_weekend = et_now.weekday() >= 5
    ctx: Dict[str, Any] = {
        "edition_date": et_now.strftime("%Y-%m-%d"),
        "day_label": et_now.strftime("%A, %b %d, %Y"),
        "is_weekend": is_weekend,
        "markets": {},
        "youtube": {"alpha": [], "briefcase": [], "live_pins": []},
        "briefcase": {"theaters": [], "watches": [], "headlines": []},
        "desk": {"tasks": {}, "weather": None, "sports": {"live": [], "upcoming": []}},
    }

    # Pillar 1: Midday Markets & Portfolio Movers
    if not is_briefcase_standalone():
        markets_out: Dict[str, Any] = {}
        try:
            from ..apps.stocks.markets import summarize_opening_tape_for_ai

            markets_out["tape"] = summarize_opening_tape_for_ai() or {}
        except Exception:
            pass
        from .alpha_lock import is_alpha_unlocked_in_context

        if is_alpha_unlocked_in_context():
            try:
                from ..apps.stocks.db import alpha_conn_for
                from ..apps.stocks.portfolio import get_portfolio_summary

                with alpha_conn_for(conn) as aconn:
                    port = get_portfolio_summary(aconn, include_extended=is_weekend) or {}
                holdings = list(port.get("holdings") or [])

                def _h_chg_pct(h: Dict[str, Any]) -> Optional[float]:
                    raw = h.get("day_change_pct")
                    if raw is None:
                        raw = h.get("day_pnl_pct")
                    if raw is None:
                        raw = h.get("change_pct")
                    if raw is None:
                        return None
                    val = float(raw)
                    return val * 100.0 if abs(val) <= 0.50 else val

                movers = sorted(
                    [h for h in holdings if _h_chg_pct(h) is not None],
                    key=lambda h: abs(_h_chg_pct(h) or 0.0),
                    reverse=True,
                )[:6]
                markets_out["portfolio"] = {
                    "total_value": port.get("total_value"),
                    "day_pnl": port.get("day_pnl"),
                    "day_pnl_pct": port.get("day_pnl_pct"),
                    "cash": port.get("cash"),
                    "top_movers": [
                        {
                            "symbol": h.get("symbol"),
                            "price": h.get("price"),
                            "day_change_pct": round(_h_chg_pct(h) or 0.0, 2),
                            "day_pnl": h.get("day_pnl"),
                        }
                        for h in movers
                    ],
                }
            except Exception:
                pass
            try:
                from ..apps.stocks.db import alpha_conn_for
                from ..apps.stocks.prebuy import get_prebuy_summary

                with alpha_conn_for(conn) as aconn:
                    pb = get_prebuy_summary(aconn, include_extended=False) or {}
                pb_items = list(pb.get("items") or [])
                markets_out["prebuy_hits"] = [
                    {
                        "symbol": it.get("symbol"),
                        "price": it.get("price"),
                        "entry_target": it.get("entry_target") or it.get("target_entry"),
                        "in_buy_zone": bool(it.get("in_buy_zone")),
                    }
                    for it in pb_items
                    if it.get("in_buy_zone") or it.get("near_buy_zone")
                ][:5]
            except Exception:
                pass
            try:
                from ..apps.stocks.ai_diffusion import get_cached_ai_diffusion, summarize_ai_diffusion_for_ai
                from ..apps.stocks.db import alpha_conn_for

                with alpha_conn_for(conn) as aconn:
                    diff = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(aconn))
                if diff:
                    markets_out["ai_diffusion"] = diff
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
                    divs = [
                        str(d.get("title") or "")
                        for d in (msnap.get("divergences") or [])[:5]
                        if isinstance(d, dict) and d.get("title")
                    ]
                    markets_out["macro_horizon"] = {
                        "quadrant": msnap.get("quadrant"),
                        "composite_score": msnap.get("composite_score"),
                        "growth_axis": msnap.get("growth_axis"),
                        "inflation_axis": msnap.get("inflation_axis"),
                        "pillar_scores": pscores,
                        "divergences": divs,
                        "labor_pulse": msnap.get("labor_pulse"),
                    }
                    if msnap.get("labor_pulse"):
                        markets_out["macro_labor"] = {
                            "quadrant": msnap.get("quadrant"),
                            "composite_score": msnap.get("composite_score"),
                            "pillar_scores": pscores,
                            "divergences": divs,
                            "labor_pulse": msnap.get("labor_pulse"),
                        }
            except Exception:
                pass
            try:
                from ..apps.stocks.ai_credit import get_cached_ai_credit, summarize_ai_credit_for_ai
                from ..apps.stocks.db import alpha_conn_for

                with alpha_conn_for(conn) as aconn:
                    cred = summarize_ai_credit_for_ai(get_cached_ai_credit(aconn))
                if cred:
                    markets_out["ai_credit"] = cred
            except Exception:
                pass
        ctx["markets"] = markets_out

    # Pillar 2: Morning YouTube Highlights (Alpha + Briefcase cached feeds & analyses)
    cutoff_utc = (now_utc or datetime.now(timezone.utc)) - timedelta(hours=48)
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for
            from ..apps.stocks.youtube import get_youtube_feed, list_youtube_analyses

            with alpha_conn_for(conn) as aconn:
                analyses = list_youtube_analyses(aconn) or []
                feed = get_youtube_feed(aconn, force_refresh=False) or {}
            analysis_by_id = {str(a.get("video_id") or ""): a for a in analyses if isinstance(a, dict)}
            videos = list(feed.get("videos") or []) if isinstance(feed, dict) else []
            alpha_vids: List[Dict[str, Any]] = []
            for v in videos[:10]:
                if not isinstance(v, dict):
                    continue
                vid = str(v.get("video_id") or v.get("id") or "")
                an = analysis_by_id.get(vid, {})
                alpha_vids.append(
                    {
                        "title": str(v.get("title") or "").strip(),
                        "channel": str(v.get("channel_name") or v.get("channel") or "").strip(),
                        "url": str(v.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")),
                        "published_at": str(v.get("published_at") or v.get("published") or ""),
                        "summary": str(an.get("summary") or an.get("executive_summary") or v.get("summary") or "")[:360],
                        "tickers": list(an.get("tickers") or an.get("mentioned_tickers") or [])[:5],
                    }
                )
            if not alpha_vids and analyses:
                for an in analyses[:6]:
                    alpha_vids.append(
                        {
                            "title": str(an.get("title") or an.get("video_title") or "YouTube Analysis").strip(),
                            "channel": str(an.get("channel_name") or "").strip(),
                            "url": str(an.get("url") or ""),
                            "published_at": str(an.get("analyzed_at") or ""),
                            "summary": str(an.get("summary") or "")[:360],
                            "tickers": list(an.get("tickers") or [])[:5],
                        }
                    )
            ctx["youtube"]["alpha"] = alpha_vids[:6]
        except Exception:
            pass

    if not is_alpha_standalone():
        try:
            from ..apps.sitroom.youtube_feed import get_sitroom_youtube_feed

            sr_feed = get_sitroom_youtube_feed(conn, force_refresh=False) or {}
            sr_vids = list(sr_feed.get("videos") or []) if isinstance(sr_feed, dict) else []
            parsed_sr: List[Dict[str, Any]] = []
            for v in sr_vids[:6]:
                if not isinstance(v, dict):
                    continue
                pub = str(v.get("published_at") or v.get("published") or "")
                try:
                    if pub:
                        dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
                        if dt.tzinfo is None:
                            dt = dt.replace(tzinfo=timezone.utc)
                        if dt < cutoff_utc and len(parsed_sr) >= 2:
                            continue
                except Exception:
                    pass
                vid = str(v.get("video_id") or v.get("id") or "")
                parsed_sr.append(
                    {
                        "title": str(v.get("title") or "").strip(),
                        "channel": str(v.get("channel_name") or v.get("channel") or "").strip(),
                        "url": str(v.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else "")),
                        "published_at": pub,
                        "summary": str(v.get("summary") or v.get("description") or "")[:280],
                    }
                )
            ctx["youtube"]["briefcase"] = parsed_sr[:4]
        except Exception:
            pass

    # Fold any pinned live tab audio transcripts captured today into Chapter 2
    try:
        from .metis_listen import list_live_transcript_pins

        pins = list_live_transcript_pins(conn, edition_date=et_now.strftime("%Y-%m-%d"), limit=6)
        ctx["youtube"]["live_pins"] = [
            {
                "title": p["title"],
                "source": p["source_label"] or "Live Tab Audio",
                "excerpt": p["transcript"][:600],
            }
            for p in pins
        ]
    except Exception:
        pass

    # Pillar 3: Briefcase Breaking Intel
    if not is_alpha_standalone():
        try:
            from ..apps.sitroom.crosscheck import (
                build_theater_crosscheck,
                load_cached_crosscheck_bundle,
                load_cached_rss_articles,
            )
            from ..apps.sitroom.intel import get_theater_summaries
            from ..apps.sitroom.theaters import get_regional_theater_ids, get_theater_map
            from ..apps.sitroom.watches import evaluate_watch_alerts

            cached_arts = load_cached_rss_articles(conn) or []
            cached_ext = load_cached_crosscheck_bundle(conn)
            tmap = get_theater_map(conn)
            regional_set = set(get_regional_theater_ids(conn))
            summaries = get_theater_summaries(conn, force=False) or []
            ranked: List[Dict[str, Any]] = []
            for s in summaries:
                tid = s.get("id")
                if tid not in regional_set:
                    continue
                score = int(s.get("escalation_score") or 0)
                if cached_ext is not None:
                    cc = build_theater_crosscheck(conn, tid, s, tmap.get(tid, {}), cached_ext)
                    score = max(score, int(cc.get("calibrated_score") or 0))
                ranked.append({"id": tid, "name": s.get("name"), "score": score})
            ranked.sort(key=lambda x: x["score"], reverse=True)
            ctx["briefcase"]["theaters"] = ranked[:4]

            if cached_arts:
                wm = list((evaluate_watch_alerts(conn, cached_arts) or {}).get("matches") or [])
                ctx["briefcase"]["watches"] = [
                    {
                        "keyword": m.get("keyword"),
                        "title": str(m.get("title") or "")[:140],
                        "source": m.get("source"),
                    }
                    for m in wm[:5]
                ]
                ctx["briefcase"]["headlines"] = [
                    {
                        "title": str(a.get("title") or "")[:140],
                        "source": str(a.get("source") or a.get("feed_name") or ""),
                    }
                    for a in cached_arts[:6]
                ]
        except Exception:
            pass

    # Pillar 4: Personal Desk, Weather & Sports
    try:
        ctx["desk"]["tasks"] = get_task_rollup_summary(conn, now_utc=now_utc)
    except Exception:
        pass
    try:
        from .desk_weather import get_desk_weather

        w = get_desk_weather(auto_location=True, force=False) or {}
        if isinstance(w, dict) and w.get("current"):
            cur = w["current"]
            ctx["desk"]["weather"] = {
                "location": w.get("location_label") or w.get("location") or "",
                "temp_f": cur.get("temp_f") or cur.get("temperature_f"),
                "condition": cur.get("condition") or cur.get("summary") or "",
                "high_f": (w.get("today") or {}).get("high_f") if isinstance(w.get("today"), dict) else None,
                "low_f": (w.get("today") or {}).get("low_f") if isinstance(w.get("today"), dict) else None,
            }
    except Exception:
        pass
    if not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            from ..apps.watchroom.sports import get_my_teams_slate

            slate = get_my_teams_slate(conn, days_ahead=1, force=False) or {}
            ctx["desk"]["sports"]["live"] = [
                f"{ev.get('short_name') or ev.get('name')} ({ev.get('status_detail') or 'Live'})"
                for ev in (slate.get("live_games") or [])[:4]
            ]
            other = [
                ev for ev in (slate.get("events") or []) if str(ev.get("state") or "").lower() != "in"
            ]
            ctx["desk"]["sports"]["upcoming"] = [
                f"{ev.get('short_name') or ev.get('name')} ({ev.get('status_detail') or ev.get('state') or 'Scheduled'})"
                for ev in other[:4]
            ]
        except Exception:
            pass

    return ctx


def _normalize_chapter_links(raw_links: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(raw_links, list):
        return out
    for item in raw_links[:5]:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or "").strip()[:60]
        href = str(item.get("href") or "").strip()[:320]
        if not label or not href:
            continue
        is_ext = href.startswith("http://") or href.startswith("https://")
        out.append({"label": label, "href": href, "external": is_ext})
    return out


def _normalize_chapters(raw_chapters: Any, is_weekend: bool) -> List[Dict[str, Any]]:
    by_id: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_chapters, list):
        for c in raw_chapters:
            if not isinstance(c, dict):
                continue
            cid = str(c.get("id") or "").strip().lower()
            if cid not in _CHAPTER_ORDER:
                continue
            metrics: List[Dict[str, str]] = []
            for m in (c.get("metrics") or [])[:4]:
                if not isinstance(m, dict):
                    continue
                lbl = str(m.get("label") or "").strip()[:36]
                val = str(m.get("value") or "").strip()[:36]
                tone = str(m.get("tone") or "neutral").strip().lower()
                if tone not in ("pos", "neg", "warn", "info", "neutral"):
                    tone = "neutral"
                if lbl and val:
                    metrics.append({"label": lbl, "value": val, "tone": tone})
            bullets = [
                str(b).strip()[:220]
                for b in (c.get("bullets") or [])[:5]
                if str(b or "").strip()
            ]
            spoken = str(c.get("spoken_text") or "").strip()[:1400]
            raw_sources = c.get("sources") or []
            sources = [
                str(s).strip()[:48]
                for s in raw_sources[:6]
                if isinstance(s, str) and s.strip()
            ] if isinstance(raw_sources, list) else []
            default_title = (
                "Weekend Macro & Watchlist"
                if (cid == "markets" and is_weekend)
                else _CHAPTER_DEFAULT_TITLES[cid]
            )
            by_id[cid] = {
                "id": cid,
                "title": str(c.get("title") or default_title).strip()[:72],
                "accent": _CHAPTER_ACCENTS[cid],
                "kicker": str(c.get("kicker") or cid.upper()).strip()[:40],
                "spoken_text": spoken,
                "bullets": bullets,
                "metrics": metrics,
                "links": _normalize_chapter_links(c.get("links")),
                "sources": sources,
            }
    return [by_id[cid] for cid in _CHAPTER_ORDER if cid in by_id]


def _build_fallback_nooner(ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic zero-LLM fallback so The Nooner still delivers crisp live data if LLM fails."""
    is_weekend = bool(ctx.get("is_weekend"))
    day_label = str(ctx.get("day_label") or ctx.get("edition_date"))
    mk = ctx.get("markets") or {}
    tape = mk.get("tape") or {}
    port = mk.get("portfolio") or {}
    movers = list(port.get("top_movers") or [])
    prebuy = list(mk.get("prebuy_hits") or [])
    yt_alpha = list((ctx.get("youtube") or {}).get("alpha") or [])
    yt_sr = list((ctx.get("youtube") or {}).get("briefcase") or [])
    yt_pins = list((ctx.get("youtube") or {}).get("live_pins") or [])
    bc = ctx.get("briefcase") or {}
    theaters = list(bc.get("theaters") or [])
    watches = list(bc.get("watches") or [])
    headlines = list(bc.get("headlines") or [])
    desk = ctx.get("desk") or {}
    tasks = desk.get("tasks") or {}
    weather = desk.get("weather") or {}
    sports = desk.get("sports") or {}

    # Chapter 1: Markets
    mkt_metrics: List[Dict[str, str]] = []
    mkt_bullets: List[str] = []
    regime = str(tape.get("regime") or "Mixed")
    mkt_metrics.append({"label": "Regime", "value": regime[:24], "tone": "info"})
    if port.get("day_pnl") is not None:
        dp = float(port["day_pnl"])
        dp_pct = port.get("day_pnl_pct")
        val = f"{'+' if dp >= 0 else '-'}${abs(dp):,.0f}"
        if dp_pct is not None:
            val += f" ({float(dp_pct):+.2f}%)"
        mkt_metrics.append({"label": "Portfolio", "value": val[:30], "tone": "pos" if dp >= 0 else "neg"})
    for mv in movers[:3]:
        sym = str(mv.get("symbol") or "").upper()
        chg = mv.get("day_change_pct")
        if sym and chg is not None:
            mkt_bullets.append(f"{sym} moved {float(chg):+.2f}% (${float(mv.get('price') or 0):,.2f}).")
    if prebuy:
        for pb in prebuy[:2]:
            sym = str(pb.get("symbol") or "").upper()
            state = "in Buy Zone" if pb.get("in_buy_zone") else "near Buy Zone"
            if sym:
                mkt_bullets.append(f"{sym} is {state} at ${float(pb.get('price') or 0):,.2f}.")
    if not mkt_bullets:
        mkt_bullets.append(
            "Weekend macro preview — regular markets reopen Monday."
            if is_weekend
            else "No cached intraday mover data yet; open Markets for live quotes."
        )
    mkt_spoken = (
        f"Good afternoon! Here is your Nooner for {day_label}. "
        + (
            "Markets are closed for the weekend, so we are watching macro headlines and Monday's watchlist. "
            if is_weekend
            else f"Starting with markets, the tape regime reads {regime}. "
        )
        + " ".join(mkt_bullets[:2])
    )

    # Chapter 2: YouTube
    yt_bullets: List[str] = []
    yt_links: List[Dict[str, Any]] = []
    yt_sources: List[str] = []
    for lp in yt_pins[:3]:
        src = str(lp.get("source") or "Live Audio")
        yt_bullets.append(f"[Live] {lp.get('title')}: {str(lp.get('excerpt') or '')[:140]}")
        if src not in yt_sources:
            yt_sources.append(src)
    for v in (yt_alpha[:3] + yt_sr[:2]):
        ch = v.get("channel") or "YouTube"
        title = v.get("title") or "Recent video"
        summ = (v.get("summary") or "").strip()
        yt_bullets.append(f"{ch}: {title}" + (f" — {summ[:120]}" if summ else ""))
        if ch not in yt_sources:
            yt_sources.append(str(ch))
        if v.get("url"):
            yt_links.append({"label": f"{ch}: {title[:32]}", "href": v["url"], "external": True})
    if not yt_bullets:
        yt_bullets.append("No new Alpha or Briefcase YouTube uploads cached in the last 48 hours.")
    yt_spoken = (
        ("Next up, YouTube and live stream highlights. " if yt_pins else "Next up, YouTube highlights. ")
        + (
            f"We tracked {len(yt_alpha) + len(yt_sr)} recent videos"
            + (f" and {len(yt_pins)} pinned live stream captures" if yt_pins else "")
            + ". "
            + yt_bullets[0]
            if (yt_alpha or yt_sr or yt_pins)
            else "Your curated feeds are quiet right now with no fresh uploads cached."
        )
    )

    # Chapter 3: Briefcase
    bc_metrics: List[Dict[str, str]] = []
    bc_bullets: List[str] = []
    if theaters:
        top = theaters[0]
        score = int(top.get("score") or 0)
        bc_metrics.append(
            {
                "label": str(top.get("name") or "Lead Theater")[:24],
                "value": f"{score}/100",
                "tone": "neg" if score >= 70 else ("warn" if score >= 45 else "info"),
            }
        )
    if watches:
        bc_metrics.append({"label": "Watch Hits", "value": str(len(watches)), "tone": "warn"})
        for w in watches[:2]:
            bc_bullets.append(f"[{w.get('keyword')}] {w.get('title')}")
    for hl in headlines[:3]:
        bc_bullets.append(f"{hl.get('source') or 'Wire'}: {hl.get('title')}")
    if not bc_bullets:
        bc_bullets.append("All monitored theaters are calm with no cached watch alerts.")
    bc_spoken = (
        "Over on the Briefcase desk, "
        + (
            f"the top theater is {theaters[0]['name']} at score {theaters[0]['score']} out of 100. "
            if theaters
            else "global theaters are quiet right now. "
        )
        + (bc_bullets[0] if bc_bullets else "")
    )

    # Chapter 4: Desk
    desk_metrics: List[Dict[str, str]] = []
    desk_bullets: List[str] = []
    open_cnt = int(tasks.get("open_count") or 0)
    due_cnt = int(tasks.get("due_today_count") or 0)
    overdue_cnt = int(tasks.get("overdue_count") or 0)
    desk_metrics.append({"label": "Open Tasks", "value": str(open_cnt), "tone": "warn" if overdue_cnt else "info"})
    if weather.get("temp_f") is not None:
        desk_metrics.append({"label": "Weather", "value": f"{round(float(weather['temp_f']))}°F", "tone": "info"})
        desk_bullets.append(
            f"{weather.get('location') or 'Local'}: {round(float(weather['temp_f']))}°F, {weather.get('condition') or 'Clear'}."
        )
    if overdue_cnt:
        desk_bullets.append(f"{overdue_cnt} overdue task{'s' if overdue_cnt != 1 else ''} waiting on your desk.")
    if due_cnt:
        desk_bullets.append(f"{due_cnt} task{'s' if due_cnt != 1 else ''} due today.")
    for sp in (list(sports.get("live") or []) + list(sports.get("upcoming") or []))[:2]:
        desk_bullets.append(f"Sports: {sp}")
    if not desk_bullets:
        desk_bullets.append("Your afternoon slate is clear.")
    desk_spoken = (
        "Wrapping up on your personal desk, "
        + f"you have {open_cnt} open tasks"
        + (f" including {overdue_cnt} overdue" if overdue_cnt else "")
        + ". "
        + (desk_bullets[0] if desk_bullets else "")
        + " Have a great afternoon!"
    )

    chapters = [
        {
            "id": "markets",
            "title": "Weekend Macro & Watchlist" if is_weekend else "Midday Markets & Portfolio",
            "accent": "emerald",
            "kicker": "WEEKEND" if is_weekend else "MARKETS",
            "spoken_text": mkt_spoken,
            "bullets": mkt_bullets,
            "metrics": mkt_metrics,
            "links": [
                {"label": "Open Markets", "href": "#/markets", "external": False},
                {"label": "Open Portfolio", "href": "#/portfolio", "external": False},
            ],
            "sources": ["Credenza Markets Tape", "Alpha Portfolio"],
        },
        {
            "id": "youtube",
            "title": "YouTube & Live Highlights" if yt_pins else "Morning YouTube Highlights",
            "accent": "amber",
            "kicker": "VIDEOS",
            "spoken_text": yt_spoken,
            "bullets": yt_bullets,
            "metrics": [{"label": "Items", "value": str(len(yt_alpha) + len(yt_sr) + len(yt_pins)), "tone": "info"}],
            "links": yt_links[:3] or [{"label": "Alpha YouTube", "href": "#/youtube", "external": False}],
            "sources": yt_sources[:6] or ["YouTube Feeds"],
        },
        {
            "id": "briefcase",
            "title": "Briefcase Breaking Intel",
            "accent": "rose",
            "kicker": "INTEL",
            "spoken_text": bc_spoken,
            "bullets": bc_bullets,
            "metrics": bc_metrics,
            "links": [{"label": "Open Briefcase", "href": "#/sitroom/desk", "external": False}],
            "sources": list(dict.fromkeys([str(h.get("source") or "Briefcase RSS") for h in headlines[:4]])) or ["Briefcase Theaters"],
        },
        {
            "id": "desk",
            "title": "Desk & Afternoon Radar",
            "accent": "cyan",
            "kicker": "DESK",
            "spoken_text": desk_spoken,
            "bullets": desk_bullets,
            "metrics": desk_metrics,
            "links": [{"label": "Companion Dock", "href": "#/companion", "external": False}],
            "sources": [s for s in ["Metis Tasks", "Desk Weather" if weather else "", "Sports Slate" if (sports.get("live") or sports.get("upcoming")) else ""] if s],
        },
    ]
    headline = (
        f"{'Weekend Edition' if is_weekend else 'Midday Update'} · {regime}"
        + (f" · {len(watches)} watch alerts" if watches else "")
    )
    return {
        "title": f"The Nooner · {day_label}",
        "headline": headline[:140],
        "chapters": chapters,
        "model_used": "deterministic-fallback",
    }


def _synthesize_nooner_with_llm(conn: sqlite3.Connection, ctx: Dict[str, Any]) -> Dict[str, Any]:
    api_key = resolve_gemini_api_key(conn)
    is_weekend = bool(ctx.get("is_weekend"))
    has_live_pins = bool((ctx.get("youtube") or {}).get("live_pins"))
    prompt = (
        "You are Metis, a sharp, warm Chief-of-Staff AI delivering 'The Nooner' — a daily 12:00 PM ET "
        "multimedia audio+slide broadcast (~3 to 4 minutes, roughly 480 to 640 spoken words total).\n"
        f"Edition: {ctx.get('day_label')} ({'WEEKEND EDITION — lean into macro preview, YouTube, Briefcase, and personal/sports' if is_weekend else 'WEEKDAY MIDDAY EDITION'}).\n\n"
        "LIVE CONTEXT (use ONLY facts present here — never invent numbers, tickers, or URLs):\n"
        f"{json.dumps(ctx, ensure_ascii=False)[:16000]}\n\n"
        "Return STRICT JSON with exact shape:\n"
        "{\n"
        '  "title": "The Nooner · <short punchy theme, <= 55 chars>",\n'
        '  "headline": "<single crisp summary sentence, <= 120 chars>",\n'
        '  "chapters": [\n'
        "    {\n"
        '      "id": "markets" | "youtube" | "briefcase" | "desk",\n'
        '      "title": "<concise chapter title>",\n'
        '      "kicker": "<1-2 word badge>",\n'
        '      "spoken_text": "<120-160 words natural spoken script with context and why it matters; NO markdown/bullets/URLs/asterisks; spell percentages smoothly like up 1.4 percent>",\n'
        '      "bullets": ["<3 to 5 crisp slide bullets with exact numbers/names>"],\n'
        '      "metrics": [{"label": "<short>", "value": "<short>", "tone": "pos|neg|warn|info|neutral"}],\n'
        '      "links": [{"label": "<short>", "href": "<exact YouTube URL from context or #/markets, #/portfolio, #/youtube, #/sitroom/desk, #/companion>"}],\n'
        '      "sources": ["<up to 5 concise source/channel/wire names actually used in this chapter>"]\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Include all 4 chapters in exact order: markets, youtube, briefcase, desk."
        + (" Be sure to feature the pinned live stream transcript excerpts inside the youtube chapter." if has_live_pins else "")
    )
    parsed = call_gemini_json(api_key, prompt, temperature=0.35, timeout=90)
    chapters = _normalize_chapters(parsed.get("chapters"), is_weekend=is_weekend)
    if len(chapters) < 2:
        raise ValueError("LLM returned fewer than 2 valid Nooner chapters.")
    # Ensure all 4 slots exist cleanly using fallback fill if LLM skipped one
    if len(chapters) < 4:
        fb = _build_fallback_nooner(ctx)["chapters"]
        have = {c["id"] for c in chapters}
        for c in fb:
            if c["id"] not in have:
                chapters.append(c)
        order = {cid: i for i, cid in enumerate(_CHAPTER_ORDER)}
        chapters.sort(key=lambda c: order.get(c["id"], 99))
    title = str(parsed.get("title") or f"The Nooner · {ctx.get('day_label')}").strip()[:120]
    headline = str(parsed.get("headline") or chapters[0]["bullets"][0] if chapters[0]["bullets"] else title).strip()[:180]
    return {
        "title": title,
        "headline": headline,
        "chapters": chapters,
        "model_used": str(parsed.get("_model") or "gemini"),
    }


def _build_summary_md(edition_title: str, headline: str, chapters: List[Dict[str, Any]]) -> str:
    lines = [f"**{edition_title}**", headline, ""]
    for ch in chapters:
        lines.append(f"**{ch['title']}**")
        for b in ch.get("bullets") or []:
            lines.append(f"- {b}")
        lines.append("")
    return "\n".join(lines).strip()


def ensure_nooner_audio(
    conn: sqlite3.Connection,
    edition_date: str,
    *,
    chapter_index: Optional[int] = None,
    force: bool = False,
) -> Tuple[bytes, str, float]:
    """Ensure cached WAV audio exists for a chapter (or full broadcast) and return (bytes, engine, duration)."""
    edition = get_nooner_edition(conn, edition_date)
    if not edition:
        raise ValueError(f"No Nooner edition found for {edition_date}.")
    chapters = edition.get("chapters") or []
    if not chapters:
        raise ValueError("Nooner edition has no chapters.")

    _NOONER_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    cfg = get_metis_config(conn)
    engine = str(cfg.get("tts_engine") or "auto")
    voice = str(cfg.get("tts_voice") or DEFAULT_TTS_VOICE)
    speed = float(cfg.get("tts_speed") or 1.0)
    orpheus_url = str(cfg.get("orpheus_url") or "")
    orpheus_voice = str(cfg.get("orpheus_voice") or DEFAULT_ORPHEUS_VOICE)

    used_engine = edition.get("audio_engine") or ""

    def _synth_idx(idx: int) -> bytes:
        nonlocal used_engine
        p = _chapter_wav_path(edition_date, idx)
        if p.is_file() and not force:
            return p.read_bytes()
        text = str(chapters[idx].get("spoken_text") or "").strip()
        if not text:
            text = " ".join(chapters[idx].get("bullets") or []) or chapters[idx].get("title") or ""
        wav_bytes, eng = synthesize_metis_speech_with_meta(
            text,
            voice=voice,
            speed=speed,
            engine=engine,
            orpheus_url=orpheus_url,
            orpheus_voice=orpheus_voice,
        )
        p.write_bytes(wav_bytes)
        used_engine = eng
        return wav_bytes

    if chapter_index is not None:
        if chapter_index < 0 or chapter_index >= len(chapters):
            raise ValueError(f"Invalid chapter index {chapter_index}.")
        wav_bytes = _synth_idx(chapter_index)
        dur = _wav_duration_sec(wav_bytes)
        if used_engine and used_engine != edition.get("audio_engine"):
            conn.execute(
                "UPDATE metis_nooner_editions SET audio_engine = ?, updated_at = ? WHERE edition_date = ?",
                (used_engine, datetime.now(timezone.utc).isoformat(), edition_date),
            )
            conn.commit()
        return wav_bytes, used_engine or "kokoro", dur

    full_wav_p = _full_wav_path(edition_date)
    full_ogg_p = _full_ogg_path(edition_date)
    if full_wav_p.is_file() and not force:
        wav_bytes = full_wav_p.read_bytes()
        if not full_ogg_p.is_file():
            _convert_wav_to_ogg_opus(full_wav_p, full_ogg_p)
        return wav_bytes, used_engine or "kokoro", float(edition.get("audio_duration_sec") or _wav_duration_sec(wav_bytes))

    wav_parts = [_synth_idx(i) for i in range(len(chapters))]
    full_bytes, total_dur = _concat_wav_segments(wav_parts, pause_sec=0.45)
    full_wav_p.write_bytes(full_bytes)
    _convert_wav_to_ogg_opus(full_wav_p, full_ogg_p)
    _prune_old_audio(keep_days=14)
    conn.execute(
        "UPDATE metis_nooner_editions SET audio_duration_sec = ?, audio_engine = ?, updated_at = ? "
        "WHERE edition_date = ?",
        (total_dur, used_engine or "kokoro", datetime.now(timezone.utc).isoformat(), edition_date),
    )
    conn.commit()
    return full_bytes, used_engine or "kokoro", total_dur


def deliver_nooner_voice_to_telegram(
    conn: sqlite3.Connection,
    edition: Dict[str, Any],
    *,
    silent: bool = True,
) -> Dict[str, Any]:
    """Send only the playable OGG/Opus voice note for The Nooner to Telegram."""
    cfg = get_metis_config(conn)
    if not cfg.get("telegram_enabled"):
        return {"ok": False, "skipped": "Telegram disabled", "voice_sent": False}
    if not cfg.get("nooner_telegram_voice", True):
        return {"ok": False, "skipped": "Nooner Telegram voice disabled", "voice_sent": False}

    ed_date = str(edition["edition_date"])
    ogg_p = _full_ogg_path(ed_date)
    if not ogg_p.is_file():
        try:
            ensure_nooner_audio(conn, ed_date, chapter_index=None, force=False)
        except Exception as exc:
            logger.warning("Could not synthesize Nooner audio for Telegram: %s", exc)
    voice_sent = False
    if ogg_p.is_file():
        try:
            res_v = send_telegram_voice(
                conn,
                ogg_p.read_bytes(),
                caption=f"🌞 <b>{html.escape(str(edition.get('title') or ''))}</b>\n{html.escape(str(edition.get('headline') or ''))}",
                duration_sec=int(round(float(edition.get("audio_duration_sec") or 0))),
                silent=silent,
                filename=f"the-nooner-{ed_date}.ogg",
                preformatted_html=True,
            )
            voice_sent = bool(res_v.get("ok"))
        except Exception as exc:
            logger.warning("Telegram voice note failed for The Nooner: %s", exc)

    if voice_sent:
        conn.execute(
            "UPDATE metis_nooner_editions SET telegram_voice_sent = 1, updated_at = ? WHERE edition_date = ?",
            (datetime.now(timezone.utc).isoformat(), ed_date),
        )
        conn.commit()
    return {"ok": voice_sent, "voice_sent": voice_sent}


def deliver_nooner_to_telegram(
    conn: sqlite3.Connection,
    edition: Dict[str, Any],
    *,
    silent: bool = False,
) -> Dict[str, Any]:
    """Push The Nooner rich text digest and optional playable OGG voice note to Telegram."""
    cfg = get_metis_config(conn)
    if not cfg.get("telegram_enabled"):
        return {"ok": False, "skipped": "Telegram disabled", "text_sent": False, "voice_sent": False}

    ed_date = str(edition["edition_date"])
    res_txt = send_telegram_push(
        conn,
        edition["summary_md"],
        silent=silent,
        parse_mode="HTML",
    )
    text_sent = bool(res_txt.get("ok"))

    voice_res = deliver_nooner_voice_to_telegram(conn, edition, silent=True)
    voice_sent = bool(voice_res.get("voice_sent"))

    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE metis_nooner_editions SET telegram_text_sent = ?, telegram_voice_sent = ?, updated_at = ? "
        "WHERE edition_date = ?",
        (1 if text_sent else 0, 1 if voice_sent else 0, now_iso, ed_date),
    )
    conn.commit()
    return {"ok": text_sent or voice_sent, "text_sent": text_sent, "voice_sent": voice_sent}


def generate_nooner_edition(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    deliver_telegram: bool = False,
    synthesize_audio: bool = True,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate (or return cached) daily Nooner broadcast edition."""
    init_metis_nooner_schema(conn)
    et_now = _eastern_now(now_utc)
    edition_date = et_now.strftime("%Y-%m-%d")

    existing = get_nooner_edition(conn, edition_date)
    if existing and not force:
        if synthesize_audio and not existing.get("has_audio"):
            try:
                ensure_nooner_audio(conn, edition_date, chapter_index=None, force=False)
                existing = get_nooner_edition(conn, edition_date) or existing
            except Exception as exc:
                logger.warning("Nooner cached audio build skipped: %s", exc)
        if deliver_telegram and not existing.get("telegram_text_sent"):
            try:
                deliver_nooner_to_telegram(conn, existing)
                existing = get_nooner_edition(conn, edition_date) or existing
            except Exception as exc:
                logger.warning("Nooner Telegram delivery failed: %s", exc)
        return existing

    ctx = collect_nooner_context(conn, now_utc=now_utc)
    try:
        gen = _synthesize_nooner_with_llm(conn, ctx)
    except Exception as exc:
        logger.warning("Nooner LLM synthesis fell back to deterministic builder: %s", exc)
        gen = _build_fallback_nooner(ctx)

    chapters = gen["chapters"]
    spoken_script = "\n\n".join(str(c.get("spoken_text") or "").strip() for c in chapters if c.get("spoken_text"))
    summary_md = _build_summary_md(gen["title"], gen["headline"], chapters)
    sources = {
        "youtube_count": len((ctx.get("youtube") or {}).get("alpha") or [])
        + len((ctx.get("youtube") or {}).get("briefcase") or []),
        "watch_count": len((ctx.get("briefcase") or {}).get("watches") or []),
        "headline_count": len((ctx.get("briefcase") or {}).get("headlines") or []),
        "task_open_count": int(((ctx.get("desk") or {}).get("tasks") or {}).get("open_count") or 0),
    }
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO metis_nooner_editions (
            edition_date, is_weekend, title, headline, summary_md, spoken_script,
            chapters_json, sources_json, model_used, audio_duration_sec, audio_engine,
            telegram_text_sent, telegram_voice_sent, played_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', 0, 0, NULL, ?, ?)
        ON CONFLICT(edition_date) DO UPDATE SET
            is_weekend = excluded.is_weekend,
            title = excluded.title,
            headline = excluded.headline,
            summary_md = excluded.summary_md,
            spoken_script = excluded.spoken_script,
            chapters_json = excluded.chapters_json,
            sources_json = excluded.sources_json,
            model_used = excluded.model_used,
            audio_duration_sec = 0,
            audio_engine = '',
            telegram_text_sent = 0,
            telegram_voice_sent = 0,
            played_at = NULL,
            updated_at = excluded.updated_at
        """,
        (
            edition_date,
            1 if ctx.get("is_weekend") else 0,
            gen["title"],
            gen["headline"],
            summary_md,
            spoken_script,
            json.dumps(chapters, ensure_ascii=False),
            json.dumps(sources, ensure_ascii=False),
            gen["model_used"],
            now_iso,
            now_iso,
        ),
    )
    conn.commit()

    if synthesize_audio:
        try:
            ensure_nooner_audio(conn, edition_date, chapter_index=None, force=force)
        except Exception as exc:
            logger.warning("Nooner audio synthesis skipped: %s", exc)

    edition = get_nooner_edition(conn, edition_date)
    if edition and deliver_telegram:
        try:
            deliver_nooner_to_telegram(conn, edition)
            edition = get_nooner_edition(conn, edition_date) or edition
        except Exception as exc:
            logger.warning("Nooner Telegram delivery failed: %s", exc)

    return edition or {}
