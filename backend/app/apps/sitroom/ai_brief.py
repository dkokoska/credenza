from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional

from ...core.alpha_lock import is_alpha_unlocked_in_context
from ...core.database import get_core_settings
from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _LAST_LLM_MODEL_USED,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_last_llm_model_used,
    get_local_llm_context_length,
    is_interactive_local_llm_busy,
    require_gemini_key,
)
from ...core.media_feeds import _fetch_transcript_text, _fetch_video_oembed, extract_video_id
from .intel import fetch_osint_news, get_flashpoints_radar, get_market_impact, get_theater_detail
from .polymarket import get_polymarket_payload
from .theaters import (
    THEATER_BY_ID,
    US_STATE_CODES,
    classify_theater,
    extract_us_states,
    get_all_theaters,
    get_regional_theater_ids,
    get_theater_map,
    is_infra_emergency_text,
)
from .watches import list_watch_rules


def _parse_sitrep_row(row: sqlite3.Row, cached: bool = True) -> Dict[str, Any]:
    payload = json.loads(row["payload_json"])
    payload["model"] = row["model"]
    payload["generated_at"] = row["generated_at"]
    payload["cached"] = cached
    return payload


def get_cached_sitrep(conn: sqlite3.Connection, theater_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT theater, payload_json, model, generated_at FROM sitroom_sitrep_cache WHERE theater = ?",
        (theater_id,),
    ).fetchone()
    if not row:
        return None
    try:
        return _parse_sitrep_row(row, cached=True)
    except Exception:
        return None


def generate_theater_sitrep(
    conn: sqlite3.Connection,
    theater_id: str,
    force: bool = False,
    *,
    local_only: bool = False,
) -> Dict[str, Any]:
    theater_map = get_theater_map(conn)
    if theater_id not in theater_map:
        raise ValueError(f"Unknown theater '{theater_id}'")

    if not force:
        cached = get_cached_sitrep(conn, theater_id)
        if cached is not None:
            return cached

    api_key = "" if local_only else require_gemini_key(conn)
    detail = get_theater_detail(conn, theater_id, force=False)
    market = get_market_impact(conn, force=False)
    th = theater_map[theater_id]
    summary = detail["summary"]

    headlines = [
        f"- [{a['severity'].upper()} | {a['publisher']} | {a.get('location_name') or theater_id}] {a['title']}"
        for a in detail["articles"][:14]
    ]
    event_lines = [
        f"- ({e['severity'].upper()}, {e['mention_count']}x) {e['location_name']}: {e['title']}"
        for e in detail["events"][:10]
    ]
    proxy_lines = [
        f"- {p['symbol']} ({p['name']}): {p['price']} ({(p['change_pct'] or 0)*100:+.2f}%)"
        for p in market["proxies"][:8]
        if p.get("price") is not None
    ]
    pm_items = get_polymarket_payload(conn, theater=theater_id, limit=6, force=False).get("markets") or []
    pm_lines = []
    for m in pm_items:
        chg = f"{m['change_24h_pts']:+.1f} pts 24h" if m.get("change_24h_pts") is not None else "n/a 24h"
        label = f" [{m['outcome_label']}]" if m.get("outcome_label") else ""
        pm_lines.append(
            f"- [YES {m['yes_prob']:.1f}% | {chg} | ${m['volume_24h']:,.0f} 24h vol] {m['title']}{label}"
        )

    from .acled import get_acled_sitrep_context

    acled_ctx = get_acled_sitrep_context(conn, theater_id)
    acled_section = f"\n\nACLED Ground-Truth Weekly Baseline:\n{acled_ctx}" if acled_ctx else ""

    video_briefs = get_recent_video_summaries(conn, theater=theater_id, hours=72, limit=4)
    video_section = (
        f"\n\nAnalyst Video Briefings (72h):\n{format_video_summaries_context(video_briefs, max_items=4)}"
        if video_briefs
        else ""
    )

    wire_syntheses = get_cached_wire_syntheses(
        conn,
        theater=None if theater_id == "global" else theater_id,
        max_age_hours=72,
        limit=5,
    )
    synth_lines = []
    for ws in wire_syntheses:
        st_tag = f" [States: {', '.join(ws['affected_states'])}]" if ws.get("affected_states") else ""
        infra_tag = " [INFRASTRUCTURE EMERGENCY]" if ws.get("infra_emergency") else ""
        pts = "; ".join(str(p) for p in (ws.get("confirmed_points") or [])[:2])
        synth_lines.append(
            f"- [{ws.get('corroboration_grade', 'LOW')} | {ws.get('source_count', 1)} src | {str(ws.get('severity', 'elevated')).upper()}]{infra_tag}{st_tag} "
            f"{ws.get('headline', '')}: {ws.get('what_happened', '')}"
            + (f" Confirmed: {pts}" if pts else "")
        )
    synth_section = (
        "\n\nSynthesized Multi-Source Wire Briefs:\n" + "\n".join(synth_lines)
        if synth_lines
        else ""
    )

    prompt = (
        "You are a senior geopolitical & defense intelligence analyst preparing a concise Situation Report (SitRep).\n"
        f"Theater: {th['name']} ({th['description']})\n"
        f"Current Quant Escalation Score: {summary['escalation_score']}/100 ({summary['alert_level']})\n"
        f"24h Volume Surge vs 7D Baseline: {summary['surge_pct_24h']:+.1f}%\n"
        f"Average GDELT Tone: {summary.get('avg_tone')}\n\n"
        "Latest OSINT & Wire Dispatches:\n"
        + ("\n".join(headlines) if headlines else "- No recent headlines captured.")
        + "\n\nTop Geolocated Events:\n"
        + ("\n".join(event_lines) if event_lines else "- None.")
        + "\n\nLive Market Proxies:\n"
        + ("\n".join(proxy_lines) if proxy_lines else "- Unavailable.")
        + "\n\nLive Polymarket Prediction Odds:\n"
        + ("\n".join(pm_lines) if pm_lines else "- None matched.")
        + acled_section
        + synth_section
        + video_section
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "headline": short 6-10 word Situation Report headline summarizing current kinetic/strategic posture\n'
        '- "threat_level": one of "CRITICAL", "HIGH", "ELEVATED", or "WATCH"\n'
        '- "escalation_trajectory": one of "Escalating", "Volatile / Holding", or "De-escalating"\n'
        '- "executive_summary": crisp 2-3 sentence intelligence assessment of developments, capabilities, and intent\n'
        '- "key_developments": array of 3-5 factual bullet strings synthesizing verified dispatches\n'
        '- "watchouts_72h": array of 2-4 specific triggers, troop/naval movements, or retaliation risks to monitor over the next 72 hours\n'
        '- "market_implications": array of 2-3 concise transmission bullets (oil, shipping, semis, defense, safe-havens)\n'
        '- "confidence_note": 1 short sentence on source coverage and uncertainty\n'
    )

    if local_only:
        parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)
    else:
        tok = _LAST_LLM_MODEL_USED.set("")
        try:
            parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
            model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
        finally:
            _LAST_LLM_MODEL_USED.reset(tok)
    threat = str(parsed.get("threat_level") or summary["alert_level"]).strip().upper()
    if threat not in ("CRITICAL", "HIGH", "ELEVATED", "WATCH"):
        threat = summary["alert_level"]

    traj = str(parsed.get("escalation_trajectory") or "Volatile / Holding").strip()
    if traj not in ("Escalating", "Volatile / Holding", "De-escalating"):
        traj = "Volatile / Holding"

    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "theater": theater_id,
        "theater_name": th["name"],
        "headline": str(parsed.get("headline") or f"{th['name']} Situation Report").strip(),
        "threat_level": threat,
        "escalation_trajectory": traj,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "key_developments": _str_list(parsed.get("key_developments"), 5),
        "watchouts_72h": _str_list(parsed.get("watchouts_72h"), 4),
        "market_implications": _str_list(parsed.get("market_implications"), 3),
        "confidence_note": str(parsed.get("confidence_note") or "Synthesized from GDELT and configured OSINT feeds.").strip(),
    }

    conn.execute(
        """
        INSERT INTO sitroom_sitrep_cache (theater, payload_json, model, generated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(theater) DO UPDATE SET
            payload_json = excluded.payload_json,
            model = excluded.model,
            generated_at = excluded.generated_at
        """,
        (theater_id, json.dumps(payload), model_used, now),
    )
    conn.commit()
    return {
        **payload,
        "model": model_used,
        "generated_at": now,
        "cached": False,
    }


def _parse_video_cache_row(row: sqlite3.Row, cached: bool = True) -> Dict[str, Any]:
    payload = json.loads(row["payload_json"])
    return {
        "video_id": row["video_id"],
        "title": row["title"],
        "channel_name": row["channel_name"],
        "video_url": row["video_url"],
        "executive_summary": str(payload.get("executive_summary") or ""),
        "theaters_covered": list(payload.get("theaters_covered") or []),
        "key_takeaways": list(payload.get("key_takeaways") or []),
        "escalation_signals": list(payload.get("escalation_signals") or []),
        "market_angles": list(payload.get("market_angles") or []),
        "model": row["model"],
        "analyzed_at": row["analyzed_at"],
        "cached": cached,
    }


_VIDEO_NO_TRANSCRIPT_KEY = "meta:yt_no_transcript_ids"
_VIDEO_NO_TRANSCRIPT_TTL_SEC = 86400


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    val = str(raw or "").strip()
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def get_recent_video_summaries(
    conn: sqlite3.Connection,
    *,
    theater: Optional[str] = None,
    hours: int = 72,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Return recently cached Briefcase analyst video summaries sorted newest first."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, int(hours)))
    rows = conn.execute(
        "SELECT * FROM sitroom_video_cache ORDER BY analyzed_at DESC LIMIT 60"
    ).fetchall()

    clean_theater = str(theater or "").strip().lower()
    filter_theater = bool(clean_theater and clean_theater not in {"all", "global"})
    th_obj = THEATER_BY_ID.get(clean_theater) if filter_theater else None
    th_name_low = str(th_obj.get("name") or "").lower() if th_obj else ""

    out: List[Dict[str, Any]] = []
    for row in rows:
        dt = _parse_iso_utc(row["analyzed_at"])
        if dt is not None and dt < cutoff:
            continue
        try:
            item = _parse_video_cache_row(row, cached=True)
        except Exception:
            continue
        if filter_theater:
            blob = " ".join(
                [
                    str(item.get("title") or ""),
                    str(item.get("executive_summary") or ""),
                    " ".join(item.get("theaters_covered") or []),
                ]
            ).lower()
            classified = classify_theater(blob, default_theater="global")
            name_match = bool(th_name_low and any(tok in blob for tok in th_name_low.replace("&", " ").split() if len(tok) > 3))
            slug_match = clean_theater.replace("_", " ") in blob
            if classified != clean_theater and not name_match and not slug_match:
                continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


def format_video_summaries_context(summaries: List[Dict[str, Any]], max_items: int = 5) -> str:
    """Render cached video briefings into a compact prompt block for PDB/SitReps."""
    lines: List[str] = []
    for item in summaries[:max_items]:
        ch = str(item.get("channel_name") or "Analyst").strip()
        title = str(item.get("title") or "").strip()
        summary = str(item.get("executive_summary") or "").strip()
        bits = [f"- [{ch}] {title}: {summary}"]
        sigs = [str(x).strip() for x in (item.get("escalation_signals") or []) if str(x).strip()]
        if sigs:
            bits.append(f"Signals: {'; '.join(sigs[:2])}")
        mkts = [str(x).strip() for x in (item.get("market_angles") or []) if str(x).strip()]
        if mkts:
            bits.append(f"Markets: {'; '.join(mkts[:2])}")
        lines.append(" | ".join(bits))
    return "\n".join(lines)


def analyze_sitroom_video(
    conn: sqlite3.Connection,
    url_or_id: str,
    title: Optional[str] = None,
    channel_name: Optional[str] = None,
    force: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    video_id = extract_video_id(url_or_id)
    if not video_id:
        raise ValueError(f"Invalid YouTube URL or video ID: '{url_or_id}'")

    if not force:
        row = conn.execute(
            "SELECT * FROM sitroom_video_cache WHERE video_id = ?",
            (video_id,),
        ).fetchone()
        if row:
            return _parse_video_cache_row(row, cached=True)

    cfg = get_core_settings(conn)
    route = str((cfg.get("app_llm_routes") or {}).get("sitroom") or "auto").strip().lower()
    local_enabled = bool(cfg.get("local_llm_enabled", False))
    try_local = bool(local_only or (local_enabled and route != "cloud"))
    if not try_local:
        require_gemini_key(conn)

    meta = _fetch_video_oembed(video_id)
    resolved_title = (title or "").strip() or meta["title"]
    resolved_channel = (channel_name or "").strip() or meta["channel_name"]
    video_url = f"https://www.youtube.com/watch?v={video_id}"

    try:
        transcript = _fetch_transcript_text(video_id)
    except ValueError:
        raise
    except Exception as exc:
        exc_name = type(exc).__name__.lower()
        msg_low = str(exc).lower()
        transient_tokens = (
            "ipblocked",
            "requestblocked",
            "toomanyrequests",
            "429",
            "timeout",
            "timed out",
            "connection",
            "502",
            "503",
            "504",
        )
        if any(tok in exc_name or tok in msg_low for tok in transient_tokens):
            raise RuntimeError(f"Transient YouTube transcript error for {video_id}: {exc}") from exc
        raise ValueError(f"Could not fetch captions/transcript for {video_id}: {exc}") from exc
    clipped = transcript[: (16000 if try_local else 28000)]

    prompt = (
        "You are an OSINT and defense intelligence analyst summarizing a geopolitical briefing video.\n"
        f"Title: {resolved_title}\n"
        f"Channel: {resolved_channel}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "executive_summary": 2-3 sentence summary of the operational/strategic analysis\n'
        '- "theaters_covered": array of covered regions/theaters (e.g. "Iran & Middle East", "Ukraine", "Korean Peninsula", "Taiwan Strait")\n'
        '- "key_takeaways": array of 3-5 factual bullet points on force posture, attrition, weapons, or strategy\n'
        '- "escalation_signals": array of 2-4 forward risks, inflection indicators, or deadlines mentioned\n'
        '- "market_angles": array of 0-3 macroeconomic, energy, defense-industrial, or supply-chain takeaways\n\n'
        f"Transcript:\n{clipped}"
    )

    model_used = DEFAULT_GEMINI_MODEL
    if local_only:
        parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    elif try_local:
        try:
            parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
        except Exception:
            api_key = require_gemini_key(conn)
            tok = _LAST_LLM_MODEL_USED.set("")
            try:
                parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
                model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
            finally:
                _LAST_LLM_MODEL_USED.reset(tok)
    else:
        api_key = require_gemini_key(conn)
        tok = _LAST_LLM_MODEL_USED.set("")
        try:
            parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
            model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
        finally:
            _LAST_LLM_MODEL_USED.reset(tok)

    payload = {
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "theaters_covered": _str_list(parsed.get("theaters_covered"), 5),
        "key_takeaways": _str_list(parsed.get("key_takeaways"), 5),
        "escalation_signals": _str_list(parsed.get("escalation_signals"), 4),
        "market_angles": _str_list(parsed.get("market_angles"), 3),
    }

    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sitroom_video_cache (video_id, title, channel_name, video_url, payload_json, model, analyzed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            title = excluded.title,
            channel_name = excluded.channel_name,
            video_url = excluded.video_url,
            payload_json = excluded.payload_json,
            model = excluded.model,
            analyzed_at = excluded.analyzed_at
        """,
        (video_id, resolved_title, resolved_channel, video_url, json.dumps(payload), str(model_used), now),
    )
    conn.commit()
    return {
        "video_id": video_id,
        "title": resolved_title,
        "channel_name": resolved_channel,
        "video_url": video_url,
        **payload,
        "model": str(model_used),
        "analyzed_at": now,
        "cached": False,
    }


def _load_no_transcript_map(conn: sqlite3.Connection) -> Dict[str, str]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (_VIDEO_NO_TRANSCRIPT_KEY,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return {}
        parsed = json.loads(row["payload_json"])
        if not isinstance(parsed, dict):
            return {}
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=_VIDEO_NO_TRANSCRIPT_TTL_SEC)
        active: Dict[str, str] = {}
        for k, v in parsed.items():
            dt = _parse_iso_utc(str(v))
            if dt is not None and dt >= cutoff:
                active[str(k)] = str(v)
        return active
    except Exception:
        return {}


def _save_no_transcript_map(conn: sqlite3.Connection, mapping: Dict[str, str], now_iso: str) -> None:
    ordered = sorted(mapping.items(), key=lambda kv: kv[1], reverse=True)[:200]
    conn.execute(
        "INSERT OR REPLACE INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at) VALUES (?, ?, ?)",
        (_VIDEO_NO_TRANSCRIPT_KEY, json.dumps(dict(ordered)), now_iso),
    )
    conn.commit()


def run_local_video_summaries(
    conn: sqlite3.Connection,
    *,
    max_videos: int = 2,
    lookback_days: int = 7,
) -> Dict[str, Any]:
    """Summarize newest unanalyzed Briefcase YouTube videos locally via Ollama (batch_gpu safe)."""
    from .youtube_feed import get_sitroom_youtube_feed

    feed = get_sitroom_youtube_feed(conn, theater="all", force=True)
    videos = list(feed.get("videos") or [])
    no_tx = _load_no_transcript_map(conn)
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, int(lookback_days)))

    candidates: List[Dict[str, Any]] = []
    for v in videos:
        vid = str(v.get("video_id") or "").strip()
        if not vid or v.get("analyzed") or vid in no_tx:
            continue
        pub_dt = _parse_iso_utc(v.get("published_at"))
        if pub_dt is not None and pub_dt < cutoff:
            continue
        candidates.append(v)

    analyzed: List[str] = []
    skipped_no_tx: List[str] = []
    errors: List[str] = []
    yielded = False
    processed_slots = 0
    max_attempts = max(max_videos * 5, 10)

    for idx, v in enumerate(candidates[:max_attempts]):
        if processed_slots >= max_videos:
            break
        if is_interactive_local_llm_busy():
            yielded = True
            break
        if processed_slots > 0 and os.environ.get("CREDENZA_TESTING") != "1":
            time.sleep(1.0)

        vid = str(v["video_id"])
        try:
            analyze_sitroom_video(
                conn,
                str(v.get("video_url") or vid),
                title=v.get("title"),
                channel_name=v.get("channel_name"),
                force=False,
                local_only=True,
            )
            analyzed.append(vid)
            processed_slots += 1
        except ValueError as exc:
            msg_low = str(exc).lower()
            if any(tok in msg_low for tok in ("transcript", "caption", "disabled", "unavailable")):
                no_tx[vid] = datetime.now(timezone.utc).isoformat()
                _save_no_transcript_map(conn, no_tx, no_tx[vid])
                skipped_no_tx.append(vid)
            else:
                errors.append(f"{vid}: {exc}")
                processed_slots += 1
        except Exception as exc:
            errors.append(f"{vid}: {exc}")
            processed_slots += 1
            err_low = str(exc).lower()
            if any(tok in err_low for tok in ("ipblocked", "requestblocked", "toomanyrequests", "429", "transient youtube")):
                break

    remaining = max(0, len(candidates) - len(analyzed) - len(skipped_no_tx))
    return {
        "analyzed": analyzed,
        "skipped_no_transcript": skipped_no_tx,
        "errors": errors,
        "remaining": remaining,
        "yielded_interactive": yielded,
    }


_GLOBAL_BRIEF_KEY = "pdb_global"
_POSTURE_LEVELS = ("CRITICAL", "HIGH", "ELEVATED", "GUARDED")
_PDB_PROXY_SYMS = ("CL=F", "BZ=F", "GLD", "^VIX", "ITA", "SMH")


def _normalize_posture(val: Any) -> str:
    posture = str(val or "ELEVATED").strip().upper()
    return posture if posture in _POSTURE_LEVELS else "ELEVATED"


def _normalize_global_brief_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure legacy cached PDB briefs satisfy the Living PDB Brief schema."""
    out = dict(payload)
    out["overall_posture"] = _normalize_posture(out.get("overall_posture"))
    raw_updates = out.get("updates")
    norm_updates: List[Dict[str, Any]] = []
    if isinstance(raw_updates, list):
        for idx, item in enumerate(raw_updates):
            if not isinstance(item, dict):
                continue
            u = dict(item)
            u.setdefault("id", f"pdb-upd-{idx + 1}")
            u.setdefault("generated_at", out.get("generated_at") or "")
            u["headline"] = str(u.get("headline") or "").strip()
            u["overall_posture"] = _normalize_posture(u.get("overall_posture"))
            u["posture_shifted"] = bool(u.get("posture_shifted", False))
            if u.get("previous_posture"):
                u["previous_posture"] = _normalize_posture(u.get("previous_posture"))
            u["what_changed"] = _str_list(u.get("what_changed"), 5)
            u["action_watch"] = _str_list(u.get("action_watch"), 5)
            u.setdefault("model", out.get("model") or "")
            norm_updates.append(u)

    latest = norm_updates[-1] if norm_updates else None
    out["updates"] = norm_updates
    out["current_headline"] = str(
        out.get("current_headline") or (latest or {}).get("headline") or out.get("headline") or ""
    ).strip()
    out["current_posture"] = _normalize_posture(
        out.get("current_posture") or (latest or {}).get("overall_posture") or out.get("overall_posture")
    )
    out["last_updated_at"] = str(
        out.get("last_updated_at") or (latest or {}).get("generated_at") or out.get("generated_at") or ""
    )
    return out


def get_cached_global_brief(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json, model, generated_at FROM sitroom_sitrep_cache WHERE theater = ?",
        (_GLOBAL_BRIEF_KEY,),
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
        payload["model"] = row["model"]
        payload["generated_at"] = row["generated_at"]
        payload["cached"] = True
        return _normalize_global_brief_payload(payload)
    except Exception:
        return None


def _build_pdb_snapshot(
    radar: Dict[str, Any],
    market: Dict[str, Any],
    pm_combined: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Capture structured theater scores, key proxies, and prediction odds for delta tracking."""
    alerts = radar.get("alerts") or []
    theater_scores = {
        str(a.get("theater")): int(a.get("escalation_score") or 0)
        for a in alerts
        if a.get("theater")
    }
    top_alert = max(alerts, key=lambda a: int(a.get("escalation_score") or 0)) if alerts else None
    top_theater = (
        {
            "theater": top_alert.get("theater"),
            "name": top_alert.get("name"),
            "escalation_score": int(top_alert.get("escalation_score") or 0),
            "alert_level": top_alert.get("alert_level"),
            "surge_pct_24h": top_alert.get("surge_pct_24h"),
        }
        if top_alert
        else None
    )

    proxies_snap: Dict[str, Dict[str, Any]] = {}
    for p in market.get("proxies") or []:
        sym = str(p.get("symbol") or "")
        if sym in _PDB_PROXY_SYMS and p.get("price") is not None:
            chg = p.get("change_pct")
            proxies_snap[sym] = {
                "price": p.get("price"),
                "change_pct": round(float(chg) * 100.0, 2) if chg is not None else None,
            }

    top_odds = [
        {
            "id": m.get("id"),
            "title": m.get("title"),
            "theater": m.get("theater"),
            "yes_prob": m.get("yes_prob"),
            "change_24h_pts": m.get("change_24h_pts"),
        }
        for m in pm_combined[:5]
    ]

    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "theater_scores": theater_scores,
        "top_theater": top_theater,
        "proxies": proxies_snap,
        "top_odds": top_odds,
    }


def _compute_pdb_deltas(
    prev_snap: Optional[Dict[str, Any]],
    curr_snap: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute theater score deltas and proxy change deltas between two PDB snapshots."""
    if not prev_snap or not curr_snap:
        return {}

    prev_scores = prev_snap.get("theater_scores") or {}
    curr_scores = curr_snap.get("theater_scores") or {}
    theater_deltas: Dict[str, int] = {}
    for tid, curr_val in curr_scores.items():
        if tid not in prev_scores:
            continue
        diff = int(curr_val) - int(prev_scores[tid])
        if diff != 0:
            theater_deltas[tid] = diff

    biggest_mover = None
    if theater_deltas:
        top_tid, top_d = max(theater_deltas.items(), key=lambda kv: abs(kv[1]))
        biggest_mover = {"theater": top_tid, "delta": top_d}

    prev_prox = prev_snap.get("proxies") or {}
    curr_prox = curr_snap.get("proxies") or {}
    proxy_deltas_pp: Dict[str, float] = {}
    for sym, c_info in curr_prox.items():
        p_info = prev_prox.get(sym)
        if not p_info:
            continue
        c_chg = c_info.get("change_pct")
        p_chg = p_info.get("change_pct")
        if c_chg is not None and p_chg is not None:
            d_pp = round(float(c_chg) - float(p_chg), 2)
            if abs(d_pp) >= 0.01:
                proxy_deltas_pp[sym] = d_pp

    return {
        "theater_score_deltas": theater_deltas,
        "biggest_mover": biggest_mover,
        "proxy_deltas_pp": proxy_deltas_pp,
    }


def _collect_global_brief_inputs(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Gather shared flashpoints, OSINT wires, market proxies, Polymarket odds, ACLED, and exposure context."""
    radar = get_flashpoints_radar(conn, force=False)
    market = get_market_impact(conn, force=False)
    articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=False)

    theater_lines = [
        f"- {a['name']} | {a['alert_level']} ({a['escalation_score']}/100) | 24h Surge {a['surge_pct_24h']:+.1f}% | Top: {'; '.join(a['top_headlines'][:2]) or 'No breaking alert'}"
        for a in radar["alerts"]
    ]
    top_dispatches = [
        f"- [{a['severity'].upper()} | {a['theater']} | {a['publisher']}] {a['title']}"
        for a in sorted(articles, key=lambda x: x["severity_score"], reverse=True)[:15]
    ]
    proxy_lines = [
        f"- {p['symbol']} ({p['name']}): {p['price']} ({(p['change_pct'] or 0)*100:+.2f}%)"
        for p in market["proxies"]
        if p.get("price") is not None
    ]
    holding_lines = (
        [
            f"- {h['symbol']} (${h['market_value'] or 0:,.0f}, {h['channel']} / {h['sensitivity']})"
            for h in market["portfolio_exposures"][:10]
        ]
        if is_alpha_unlocked_in_context() and not market.get("alpha_locked")
        else []
    )
    pm_payload = get_polymarket_payload(conn, theater="all", limit=8, force=False)
    pm_combined: List[Dict[str, Any]] = []
    seen_pm: set[str] = set()
    for m in (pm_payload.get("movers") or [])[:4] + (pm_payload.get("markets") or [])[:6]:
        if m["id"] in seen_pm:
            continue
        seen_pm.add(m["id"])
        pm_combined.append(m)
    pm_lines = []
    for m in pm_combined[:8]:
        chg = f"{m['change_24h_pts']:+.1f} pts 24h" if m.get("change_24h_pts") is not None else "n/a 24h"
        label = f" [{m['outcome_label']}]" if m.get("outcome_label") else ""
        pm_lines.append(
            f"- [{m['theater']} | YES {m['yes_prob']:.1f}% | {chg} | ${m['volume_24h']:,.0f} 24h vol] {m['title']}{label}"
        )

    from .acled import get_acled_sitrep_context

    acled_global_ctx = get_acled_sitrep_context(conn, "global")

    telemetry_lines: List[str] = []
    try:
        from .telemetry import get_telemetry_pulse

        tp = get_telemetry_pulse(conn, theater="global", force=False)
        for fq in (tp.get("fab_zone_alerts") or [])[:3]:
            telemetry_lines.append(
                f"- [FAB-ZONE SEISMIC ALERT] {fq.get('title')} ({fq.get('fab_zone_name')})"
            )
        sw = tp.get("space_weather") or {}
        if (sw.get("kp_max_24h") or 0) >= 4.0:
            telemetry_lines.append(
                f"- [NOAA Space Weather] Kp max 24h {sw.get('kp_max_24h')} ({sw.get('storm_label')})"
            )
        for out in [o for o in (tp.get("outages") or []) if o.get("level") == "critical"][:4]:
            telemetry_lines.append(
                f"- [IODA Critical Blackout] {out.get('country_name')} ({out.get('country_code')}, {out.get('datasource')})"
            )
        for doc in (tp.get("federal_register") or [])[:4]:
            telemetry_lines.append(
                f"- [Federal Register {doc.get('category')}] {doc.get('publication_date')}: {doc.get('title')}"
            )
        if tp.get("mil_air_total"):
            telemetry_lines.append(
                f"- [Cached Mil Air ADS-B] {tp['mil_air_total']} active military transponders ({tp.get('mil_air_by_theater')})"
            )
    except Exception:
        pass
    telemetry_block = "\n".join(telemetry_lines)

    holdings_block = (
        "\n".join(holding_lines)
        if holding_lines
        else (
            "- Portfolio exposure hidden while Alpha PIN is locked."
            if (market.get("alpha_locked") or not is_alpha_unlocked_in_context())
            else "- No directly exposed holdings recorded."
        )
    )
    snapshot = _build_pdb_snapshot(radar, market, pm_combined)
    video_briefings_block = format_video_summaries_context(
        get_recent_video_summaries(conn, hours=72, limit=5),
        max_items=5,
    )
    return {
        "theater_lines": theater_lines,
        "top_dispatches": top_dispatches,
        "proxy_lines": proxy_lines,
        "pm_lines": pm_lines,
        "acled_global_ctx": acled_global_ctx,
        "telemetry_block": telemetry_block,
        "video_briefings_block": video_briefings_block,
        "holdings_block": holdings_block,
        "snapshot": snapshot,
    }


def _call_sitroom_json(
    conn: sqlite3.Connection,
    prompt: str,
    *,
    local_only: bool = False,
    cloud_timeout: int = 45,
) -> tuple[Dict[str, Any], str]:
    if local_only:
        return call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)
    api_key = require_gemini_key(conn)
    tok = _LAST_LLM_MODEL_USED.set("")
    try:
        parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=cloud_timeout)
        model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    finally:
        _LAST_LLM_MODEL_USED.reset(tok)
    return parsed, model_used


def _save_global_brief_cache(
    conn: sqlite3.Connection,
    payload: Dict[str, Any],
    model_used: str,
    ts_iso: str,
) -> None:
    conn.execute(
        """
        INSERT INTO sitroom_sitrep_cache (theater, payload_json, model, generated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(theater) DO UPDATE SET
            payload_json = excluded.payload_json,
            model = excluded.model,
            generated_at = excluded.generated_at
        """,
        (_GLOBAL_BRIEF_KEY, json.dumps(payload), model_used, ts_iso),
    )
    conn.commit()


def generate_global_brief(
    conn: sqlite3.Connection,
    force: bool = False,
    *,
    local_only: bool = False,
) -> Dict[str, Any]:
    if not force:
        cached = get_cached_global_brief(conn)
        if cached is not None:
            return cached

    if not local_only:
        require_gemini_key(conn)
    ctx = _collect_global_brief_inputs(conn)
    acled_global_section = (
        f"\n\nACLED Ground-Truth Weekly Baseline:\n{ctx['acled_global_ctx']}"
        if ctx["acled_global_ctx"]
        else ""
    )

    prompt = (
        "You are preparing a concise Global Morning Intelligence Brief (President's Daily Brief style) "
        "combining active war zones, flashpoint escalations, and portfolio risk.\n\n"
        "Theater Flashpoint Radar:\n"
        + ("\n".join(ctx["theater_lines"]) if ctx["theater_lines"] else "- Unavailable")
        + "\n\nHighest-Severity Global Dispatches:\n"
        + ("\n".join(ctx["top_dispatches"]) if ctx["top_dispatches"] else "- None")
        + "\n\nLive Polymarket Geopolitical Odds:\n"
        + ("\n".join(ctx["pm_lines"]) if ctx["pm_lines"] else "- Unavailable")
        + "\n\nMarket Proxies:\n"
        + ("\n".join(ctx["proxy_lines"]) if ctx["proxy_lines"] else "- Unavailable")
        + (f"\n\nPhysical Telemetry & Federal Filings:\n{ctx['telemetry_block']}" if ctx.get("telemetry_block") else "")
        + (f"\n\nAnalyst Video Briefings (72h):\n{ctx['video_briefings_block']}" if ctx.get("video_briefings_block") else "")
        + acled_global_section
        + "\n\nUser Portfolio Exposed Holdings:\n"
        + ctx["holdings_block"]
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "headline": crisp 7-12 word executive brief headline\n'
        '- "overall_posture": one of "CRITICAL", "HIGH", "ELEVATED", or "GUARDED"\n'
        '- "executive_summary": 2-3 sentences synthesizing today\'s primary global risks across Iran/ME, Ukraine, Korea, and Taiwan/Indo-Pacific\n'
        '- "theater_bullets": array of 4-5 objects { "theater": string, "status": "CRITICAL"|"HIGH"|"ELEVATED"|"WATCH", "summary": string }\n'
        '- "top_escalation_risks": array of 3-4 concrete near-term escalation triggers\n'
        '- "portfolio_action_notes": array of 2-4 specific positioning/hedging/monitoring notes referencing the exposed holdings or proxies\n'
        '- "watch_next_24h": array of 2-4 concrete upcoming events, exercises, deadlines, or chokepoint indicators\n'
        '- "confidence_note": 1 short sentence noting OSINT/GDELT source coverage\n'
    )

    parsed, model_used = _call_sitroom_json(conn, prompt, local_only=local_only, cloud_timeout=45)
    posture = _normalize_posture(parsed.get("overall_posture"))

    raw_bullets = parsed.get("theater_bullets") or []
    clean_bullets: List[Dict[str, str]] = []
    if isinstance(raw_bullets, list):
        for item in raw_bullets[:6]:
            if isinstance(item, dict) and item.get("summary"):
                st = str(item.get("status") or "ELEVATED").strip().upper()
                if st not in ("CRITICAL", "HIGH", "ELEVATED", "WATCH"):
                    st = "ELEVATED"
                clean_bullets.append({
                    "theater": str(item.get("theater") or "Theater").strip(),
                    "status": st,
                    "summary": str(item.get("summary") or "").strip(),
                })

    now = datetime.now(timezone.utc).isoformat()
    headline = str(parsed.get("headline") or "Global Intelligence Morning Brief").strip()
    payload = {
        "headline": headline,
        "overall_posture": posture,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "theater_bullets": clean_bullets,
        "top_escalation_risks": _str_list(parsed.get("top_escalation_risks"), 4),
        "portfolio_action_notes": _str_list(parsed.get("portfolio_action_notes"), 4),
        "watch_next_24h": _str_list(parsed.get("watch_next_24h"), 4),
        "confidence_note": str(parsed.get("confidence_note") or "Synthesized from OSINT wires, GDELT, and Stock Scavenger holdings.").strip(),
        "baseline_snapshot": ctx["snapshot"],
        "updates": [],
        "current_headline": headline,
        "current_posture": posture,
        "last_updated_at": now,
    }

    _save_global_brief_cache(conn, payload, model_used, now)
    return {
        **payload,
        "model": model_used,
        "generated_at": now,
        "cached": False,
    }


def augment_global_brief(
    conn: sqlite3.Connection,
    *,
    local_only: bool = False,
) -> Dict[str, Any]:
    """Append an intraday delta check-in to the cached PDB without overwriting the morning baseline."""
    cached = get_cached_global_brief(conn)
    if cached is None:
        return generate_global_brief(conn, force=True, local_only=local_only)

    if not local_only:
        require_gemini_key(conn)
    ctx = _collect_global_brief_inputs(conn)

    prior_updates = list(cached.get("updates") or [])
    deltas_vs_baseline = _compute_pdb_deltas(cached.get("baseline_snapshot"), ctx["snapshot"])
    previous_posture = _normalize_posture(cached.get("current_posture") or cached.get("overall_posture"))

    baseline_ctx = {
        "generated_at": cached.get("generated_at"),
        "headline": cached.get("headline"),
        "overall_posture": cached.get("overall_posture"),
        "executive_summary": cached.get("executive_summary"),
        "snapshot": cached.get("baseline_snapshot"),
    }
    prior_ctx = [
        {
            "generated_at": u.get("generated_at"),
            "headline": u.get("headline"),
            "overall_posture": u.get("overall_posture"),
            "what_changed": u.get("what_changed") or [],
        }
        for u in prior_updates[-3:]
    ]

    prompt = (
        "You are updating a live President's Daily Brief (PDB) with an intraday OSINT check-in.\n"
        "Compare the current theater escalation scores, dispatches, Polymarket odds, market proxies, and exposed holdings against the baseline PDB and prior check-ins.\n\n"
        f"Morning PDB Baseline:\n{json.dumps(baseline_ctx, default=str)}\n\n"
        f"Prior Intraday Check-Ins:\n{json.dumps(prior_ctx, default=str)}\n\n"
        f"Deterministic Deltas vs Morning Baseline:\n{json.dumps(deltas_vs_baseline, default=str)}\n\n"
        "Live Theater Flashpoint Radar:\n"
        + ("\n".join(ctx["theater_lines"]) if ctx["theater_lines"] else "- Unavailable")
        + "\n\nLatest High-Severity Dispatches:\n"
        + ("\n".join(ctx["top_dispatches"][:10]) if ctx["top_dispatches"] else "- None")
        + "\n\nLive Polymarket Odds:\n"
        + ("\n".join(ctx["pm_lines"][:6]) if ctx["pm_lines"] else "- Unavailable")
        + "\n\nMarket Proxies:\n"
        + ("\n".join(ctx["proxy_lines"]) if ctx["proxy_lines"] else "- Unavailable")
        + (f"\n\nPhysical Telemetry & Federal Filings:\n{ctx['telemetry_block']}" if ctx.get("telemetry_block") else "")
        + (f"\n\nAnalyst Video Briefings (72h):\n{ctx['video_briefings_block']}" if ctx.get("video_briefings_block") else "")
        + "\n\nUser Portfolio Exposed Holdings:\n"
        + ctx["holdings_block"]
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "headline": crisp 7-12 word intraday PDB update headline highlighting what shifted\n'
        '- "overall_posture": one of "CRITICAL", "HIGH", "ELEVATED", or "GUARDED"\n'
        '- "what_changed": array of 2-4 concise factual bullets on new escalations, score surges, market/odds shifts, or de-escalations\n'
        '- "action_watch": array of 2-4 concrete watch/hedging/monitoring actions over the next 6-12 hours\n'
    )

    parsed, model_used = _call_sitroom_json(conn, prompt, local_only=local_only, cloud_timeout=45)
    new_posture = _normalize_posture(parsed.get("overall_posture"))
    now = datetime.now(timezone.utc).isoformat()
    new_headline = str(parsed.get("headline") or "Intraday PDB Delta Check-In").strip()
    new_update = {
        "id": f"pdb-upd-{len(prior_updates) + 1}-{int(datetime.now(timezone.utc).timestamp())}",
        "generated_at": now,
        "headline": new_headline,
        "overall_posture": new_posture,
        "posture_shifted": new_posture != previous_posture,
        "previous_posture": previous_posture,
        "what_changed": _str_list(parsed.get("what_changed"), 4),
        "action_watch": _str_list(parsed.get("action_watch"), 4),
        "deltas_vs_baseline": deltas_vs_baseline,
        "model": model_used,
    }

    updates = (prior_updates + [new_update])[-12:]
    updated_payload = _normalize_global_brief_payload({
        **cached,
        "updates": updates,
        "current_headline": new_headline,
        "current_posture": new_posture,
        "last_updated_at": now,
    })
    # Preserve morning baseline timestamp in sitroom_sitrep_cache.generated_at while recording live updates inside payload.
    persist_body = {
        k: v
        for k, v in updated_payload.items()
        if k not in ("model", "generated_at", "cached")
    }
    baseline_gen_at = str(cached.get("generated_at") or now)
    baseline_model = str(cached.get("model") or model_used)
    _save_global_brief_cache(conn, persist_body, baseline_model, baseline_gen_at)
    return {
        **updated_payload,
        "model": baseline_model,
        "generated_at": baseline_gen_at,
        "cached": False,
    }


LOCAL_TRIAGE_CACHE_KEY = "local_osint_triage"
_LOCAL_TRIAGE_TTL_SECONDS = 900


def get_cached_osint_triage(conn: sqlite3.Connection) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key = ?",
        (LOCAL_TRIAGE_CACHE_KEY,),
    ).fetchone()
    if not row:
        return None
    try:
        payload = json.loads(row["payload_json"])
        if isinstance(payload, dict):
            payload["cached"] = True
            return payload
    except Exception:
        pass
    return None


def run_local_osint_triage(conn: sqlite3.Connection, force: bool = False) -> Dict[str, Any]:
    """Deduplicate latest OSINT dispatches into incident clusters & triage Watch Alerts locally."""
    if not force:
        cached = get_cached_osint_triage(conn)
        if cached is not None:
            try:
                gen_dt = datetime.fromisoformat(str(cached["generated_at"]).replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - gen_dt).total_seconds() < _LOCAL_TRIAGE_TTL_SECONDS:
                    return cached
            except Exception:
                pass

    articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=False)
    all_theaters = get_all_theaters(conn)
    valid_theater_ids = {t["id"] for t in all_theaters}
    tracked_regionals = [t for t in all_theaters if t["id"] != "global"]
    tracked_names_lower = {str(t["name"]).lower() for t in all_theaters}
    tracked_list_str = ", ".join(f"{t['id']} ({t['name']})" for t in tracked_regionals)

    n_ctx = get_local_llm_context_length(conn, "sitroom") or 16384
    # Scale dispatch intake to local context window (~180 tokens headroom per dispatch w/ snippet).
    max_articles = min(100, max(35, (max(4096, int(n_ctx)) - 3500) // 180))
    sample = articles[:max_articles]
    rules = [r for r in list_watch_rules(conn) if r.get("enabled")]

    headline_lines = []
    for a in sample:
        title_txt = str(a.get("title") or "").strip()
        summary_txt = str(a.get("summary") or "").strip()
        snippet = ""
        if summary_txt and summary_txt.lower() not in title_txt.lower():
            snippet = f" — {summary_txt[:120]}"
        headline_lines.append(
            f"- [{a.get('theater') or 'global'} | {str(a.get('severity') or 'moderate').upper()} | {a.get('publisher') or 'Wire'}] "
            f"{title_txt} ({a.get('location_name') or 'unspecified'}){snippet}"
        )
    rule_lines = [
        f"- \"{r['keyword']}\" (theater={r['theater']}, min_severity={r['min_severity']})"
        for r in rules[:12]
    ]

    prompt = (
        "You are an OSINT desk analyst triaging raw wire dispatches on a local GPU.\n"
        f"Currently tracked regional theaters: {tracked_list_str}.\n"
        "Deduplicate overlapping multi-source reports of the same event into 3-8 distinct incident clusters, "
        "extract actors and locations, score escalation 0-100, triage any triggered Watch Rules, "
        "AND detect 0-3 Emerging Flashpoint regions if >=2 dispatches (or a major crisis) point to an unlisted region outside the tracked theaters above.\n\n"
        "Raw OSINT Dispatches:\n"
        + ("\n".join(headline_lines) if headline_lines else "- No recent headlines available.")
        + "\n\nActive Watch Rules:\n"
        + ("\n".join(rule_lines) if rule_lines else "- None configured.")
        + "\n\nReturn a valid JSON object with these exact keys:\n"
        '- "clusters": array of 3-8 incident objects:\n'
        f'  {{"headline": "concise cluster title", "theater": "global|{"|".join(t["id"] for t in tracked_regionals)}", '
        '"severity": "critical|high|elevated|moderate", "escalation_score": <0-100 int>, '
        '"actors": ["actor1", ...], "locations": ["loc1", ...], "source_count": <int >= 1>, '
        '"summary": "1-2 sentence consolidated summary"}\n'
        '- "watch_triage": array of triggered or noteworthy Watch Rule assessments:\n'
        '  {"rule_keyword": "<keyword>", "urgency": "critical|high|elevated|low", "rationale": "1 short sentence"}\n'
        '- "emerging_theaters": array of 0-3 unlisted flashpoints outside tracked theaters (empty array [] if all activity fits existing theaters; do NOT propose sub-regions of already-tracked theaters like Cuba/Caribbean, South China Sea, Gaza, Ukraine, Korea, Sudan, or US Domestic):\n'
        '  {"suggested_id": "snake_case_id", "name": "Concise Theater Name", "short_name": "Short Name", '
        '"center_lat": <float>, "center_lng": <float>, "keywords": ["kw1", "kw2", "kw3"], '
        '"severity": "critical|high|elevated", "source_count": <int >= 1>, "rationale": "1 short sentence on why this needs tracking"}\n'
    )

    parsed, model_used = call_local_loaded_json(
        conn,
        prompt,
        temperature=0.15,
        timeout=75,
        disable_thinking=True,
    )

    clusters: List[Dict[str, Any]] = []
    raw_clusters = parsed.get("clusters") or []
    if isinstance(raw_clusters, list):
        for item in raw_clusters[:8]:
            if not isinstance(item, dict):
                continue
            hl = str(item.get("headline") or "").strip()
            if not hl:
                continue
            th = str(item.get("theater") or "global").strip().lower()
            if th not in valid_theater_ids:
                th = "global"
            sev = str(item.get("severity") or "elevated").strip().lower()
            if sev not in ("critical", "high", "elevated", "moderate"):
                sev = "elevated"
            try:
                esc = max(0, min(100, int(round(float(item.get("escalation_score") or 50)))))
            except (TypeError, ValueError):
                esc = 50
            try:
                sc = max(1, int(item.get("source_count") or 1))
            except (TypeError, ValueError):
                sc = 1
            clusters.append(
                {
                    "headline": hl,
                    "theater": th,
                    "severity": sev,
                    "escalation_score": esc,
                    "actors": _str_list(item.get("actors"), 5),
                    "locations": _str_list(item.get("locations"), 5),
                    "source_count": sc,
                    "summary": str(item.get("summary") or "").strip(),
                }
            )

    watch_triage: List[Dict[str, str]] = []
    raw_wt = parsed.get("watch_triage") or []
    if isinstance(raw_wt, list):
        for item in raw_wt[:10]:
            if not isinstance(item, dict):
                continue
            kw = str(item.get("rule_keyword") or "").strip()
            if not kw:
                continue
            urg = str(item.get("urgency") or "elevated").strip().lower()
            if urg not in ("critical", "high", "elevated", "low"):
                urg = "elevated"
            watch_triage.append(
                {
                    "rule_keyword": kw,
                    "urgency": urg,
                    "rationale": str(item.get("rationale") or "").strip(),
                }
            )

    emerging_theaters: List[Dict[str, Any]] = []
    raw_emerging = parsed.get("emerging_theaters") or []
    if isinstance(raw_emerging, list):
        for item in raw_emerging[:3]:
            if not isinstance(item, dict):
                continue
            ename = str(item.get("name") or "").strip()[:80]
            if not ename or ename.lower() in tracked_names_lower:
                continue
            raw_sid = re.sub(r"[^a-z0-9]+", "_", str(item.get("suggested_id") or ename).lower()).strip("_")[:36]
            if not raw_sid or raw_sid in valid_theater_ids:
                raw_sid = f"custom_{raw_sid or 'flashpoint'}"
            elif not raw_sid.startswith("custom_"):
                raw_sid = f"custom_{raw_sid}"
            if raw_sid in valid_theater_ids:
                continue
            kws = _str_list(item.get("keywords"), 8) or [ename]
            short_n = str(item.get("short_name") or ename).strip()[:28]
            # Block suggestions that overlap any built-in regional theater (e.g. Cuba -> americas_latam, SCS -> indo_pacific)
            candidate_blob = f"{ename} {short_n} {' '.join(kws)}"
            if classify_theater(candidate_blob, default_theater="global") != "global":
                continue
            try:
                lat_v = max(-85.0, min(85.0, float(item.get("center_lat") or 20.0)))
                lng_v = max(-180.0, min(180.0, float(item.get("center_lng") or 0.0)))
            except (TypeError, ValueError):
                lat_v, lng_v = 20.0, 0.0
            esev = str(item.get("severity") or "elevated").strip().lower()
            if esev not in ("critical", "high", "elevated", "moderate"):
                esev = "elevated"
            try:
                esc_cnt = max(1, int(item.get("source_count") or 1))
            except (TypeError, ValueError):
                esc_cnt = 1
            terms = " OR ".join(f'"{k}"' if " " in k else k for k in kws[:6])
            emerging_theaters.append(
                {
                    "suggested_id": raw_sid,
                    "name": ename,
                    "short_name": short_n,
                    "description": str(item.get("rationale") or f"Emerging flashpoint: {ename}").strip()[:240],
                    "center_lat": round(lat_v, 3),
                    "center_lng": round(lng_v, 3),
                    "keywords": kws,
                    "gdelt_query": f"({terms}) (crisis OR conflict OR military OR security OR strike OR protest) sourcelang:english",
                    "severity": esev,
                    "source_count": esc_cnt,
                    "rationale": str(item.get("rationale") or "").strip()[:240],
                }
            )

    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "clusters": clusters,
        "watch_triage": watch_triage,
        "emerging_theaters": emerging_theaters,
        "total_articles_scanned": len(sample),
        "deduped_count": max(0, len(sample) - len(clusters)),
        "model_used": model_used,
        "generated_at": now,
        "cached": False,
    }
    conn.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (LOCAL_TRIAGE_CACHE_KEY, json.dumps(payload), now),
    )
    conn.commit()
    return payload


def run_local_triage_and_sitreps(conn: sqlite3.Connection, force: bool = True) -> Dict[str, Any]:
    """Run local OSINT dispatch triage and regenerate Briefcase SitReps + Global Brief strictly locally."""
    triage = run_local_osint_triage(conn, force=force)
    sitreps_refreshed: List[str] = []
    global_brief_refreshed = False
    errors: List[str] = []

    try:
        generate_theater_sitrep(conn, "global", force=True, local_only=True)
        sitreps_refreshed.append("global")
    except Exception as exc:
        errors.append(f"global: {exc}")

    if not is_interactive_local_llm_busy():
        try:
            generate_global_brief(conn, force=True, local_only=True)
            global_brief_refreshed = True
        except Exception as exc:
            errors.append(f"pdb_global: {exc}")

    cached_rows = conn.execute(
        "SELECT theater FROM sitroom_sitrep_cache WHERE theater != ?",
        (_GLOBAL_BRIEF_KEY,),
    ).fetchall()
    cached_set = {str(r["theater"]) for r in cached_rows}
    regional_ids = get_regional_theater_ids(conn)
    ordered_regionals = [t for t in regional_ids if t in cached_set] + [
        t for t in regional_ids if t not in cached_set
    ]

    for th_id in ordered_regionals:
        if is_interactive_local_llm_busy():
            break
        try:
            generate_theater_sitrep(conn, th_id, force=True, local_only=True)
            sitreps_refreshed.append(th_id)
        except Exception as exc:
            errors.append(f"{th_id}: {exc}")

    return {
        "triage": triage,
        "sitreps_refreshed": sitreps_refreshed,
        "global_brief_refreshed": global_brief_refreshed,
        "errors": errors,
    }


_WIRE_STOP_WORDS = frozenset({
    "that", "this", "with", "from", "have", "will", "into", "over", "after",
    "about", "amid", "near", "more", "says", "said", "their", "they", "were",
    "been", "what", "when", "than", "then", "also", "some", "most", "could",
    "would", "should", "against", "between", "under", "during", "report", "reports",
})
_SEVERITY_RANK = {"moderate": 1, "elevated": 2, "high": 3, "critical": 4}
_WIRE_SYNTH_CACHE_MAX_AGE_SEC = 6 * 3600


def _tokenize_wire_title(title: str) -> set[str]:
    words = re.sub(r"[^a-z0-9\s]", " ", str(title or "").lower()).split()
    return {w for w in words if len(w) >= 3 and w not in _WIRE_STOP_WORDS}


def cluster_osint_articles(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deterministically cluster near-duplicate OSINT articles matching OsintNewsPage.tsx."""
    clusters: List[Dict[str, Any]] = []
    for art in articles or []:
        if not isinstance(art, dict) or not str(art.get("title") or "").strip():
            continue
        tokens = _tokenize_wire_title(str(art.get("title") or ""))
        theater = str(art.get("theater") or "global").strip().lower() or "global"
        loc = str(art.get("location_name") or "").strip().lower()
        matched = None
        for cl in clusters:
            if cl["theater"] != theater:
                continue
            lead_tokens = cl["_tokens"]
            if not lead_tokens or not tokens:
                continue
            inter = len(lead_tokens & tokens)
            union = len(lead_tokens | tokens)
            jaccard = (inter / union) if union else 0.0
            same_loc = bool(loc and cl["_loc"] and loc == cl["_loc"])
            if jaccard >= 0.36 or inter >= 3 or (same_loc and inter >= 2):
                matched = cl
                break
        if matched is not None:
            matched["articles"].append(art)
        else:
            clusters.append(
                {
                    "cluster_key": str(art.get("id") or "").strip(),
                    "lead": art,
                    "theater": theater,
                    "articles": [art],
                    "_tokens": tokens,
                    "_loc": loc,
                }
            )

    out: List[Dict[str, Any]] = []
    for cl in clusters:
        arts = cl["articles"]
        lead = cl["lead"]
        pubs = sorted({str(a.get("publisher") or "").strip() for a in arts if str(a.get("publisher") or "").strip()})
        max_sev_score = max(int(a.get("severity_score") or 38) for a in arts)
        combined_text = " ".join(
            f"{a.get('title') or ''} {a.get('summary') or ''}" for a in arts[:8]
        )
        infra = is_infra_emergency_text(combined_text)
        states = extract_us_states(combined_text) if cl["theater"] == "us_domestic" else []
        key = cl["cluster_key"]
        if not key:
            sig_parts = sorted(
                f"{str(a.get('link') or a.get('url') or '').strip()}|{str(a.get('title') or '').strip().lower()}"
                for a in arts
            )
            key = hashlib.sha256("\n".join(sig_parts).encode("utf-8")).hexdigest()[:16]
        out.append(
            {
                "cluster_key": key,
                "theater": cl["theater"],
                "category": "energy_infra" if infra else str(lead.get("category") or "general"),
                "lead": lead,
                "articles": arts,
                "publishers": pubs,
                "source_count": max(1, len(pubs) if pubs else len(arts)),
                "max_severity_score": max_sev_score,
                "is_infra_emergency": infra,
                "affected_states": states,
            }
        )
    return out


def _higher_severity(a: str, b: str) -> str:
    sa = str(a or "moderate").strip().lower()
    sb = str(b or "moderate").strip().lower()
    if sa not in _SEVERITY_RANK:
        sa = "moderate"
    if sb not in _SEVERITY_RANK:
        sb = "moderate"
    return sa if _SEVERITY_RANK[sa] >= _SEVERITY_RANK[sb] else sb


def _normalize_cluster_brief_payload(
    raw: Dict[str, Any],
    *,
    fallback_cluster_key: str = "",
    updated_at: str = "",
) -> Dict[str, Any]:
    """Normalize and backfill legacy `cluster_brief:*` payloads missing metadata."""
    out = dict(raw)
    ckey = str(out.get("cluster_key") or fallback_cluster_key).strip()
    headline = str(out.get("headline") or "").strip()
    what_happened = str(out.get("what_happened") or "").strip()
    confirmed = [str(p).strip() for p in (out.get("confirmed_points") or []) if str(p).strip()]
    disputed = [str(p).strip() for p in (out.get("disputed_or_unclear") or []) if str(p).strip()]
    blob = " ".join([headline, what_happened, " ".join(confirmed)])

    # Backfill affected_states (strict uppercase validated against 50 states + DC)
    raw_states = out.get("affected_states")
    valid_states: set[str] = set()
    if isinstance(raw_states, list):
        for s in raw_states:
            sc = str(s or "").strip().upper()
            if sc in US_STATE_CODES:
                valid_states.add(sc)
    valid_states.update(extract_us_states(blob))

    infra = bool(out.get("infra_emergency")) or is_infra_emergency_text(blob)
    theater = str(out.get("theater") or "").strip().lower()
    if not theater or theater == "none":
        inferred = classify_theater(blob, default_theater="global")
        if inferred == "global" and valid_states and (infra or "us " in blob.lower() or "u.s." in blob.lower() or "states" in blob.lower()):
            theater = "us_domestic"
        else:
            theater = inferred

    sev = str(out.get("severity") or "").strip().lower()
    if sev not in _SEVERITY_RANK:
        sev = "high" if infra else "elevated"

    category = str(out.get("category") or "").strip().lower()
    if not category:
        category = "energy_infra" if infra else "general"

    try:
        src_count = max(1, int(out.get("source_count") or 1))
    except (TypeError, ValueError):
        src_count = 1
    grade = str(out.get("corroboration_grade") or "").strip().upper()
    if grade not in ("HIGH", "MODERATE", "LOW"):
        grade = "HIGH" if src_count >= 4 else ("MODERATE" if src_count >= 2 else "LOW")

    out.update(
        {
            "cluster_key": ckey,
            "headline": headline or ckey,
            "theater": theater,
            "category": category,
            "severity": sev,
            "corroboration_grade": grade,
            "source_count": src_count,
            "what_happened": what_happened,
            "confirmed_points": confirmed,
            "disputed_or_unclear": disputed,
            "market_angle": str(out.get("market_angle") or "").strip(),
            "affected_states": sorted(valid_states) if theater == "us_domestic" else sorted(valid_states)[:6],
            "infra_emergency": infra,
            "auto_synthesized": bool(out.get("auto_synthesized", False)),
            "lead_url": str(out.get("lead_url") or "").strip(),
            "lead_published_at": str(out.get("lead_published_at") or "").strip(),
            "publishers": [str(p).strip() for p in (out.get("publishers") or []) if str(p).strip()],
            "generated_at": str(out.get("generated_at") or updated_at or "").strip(),
            "model_used": str(out.get("model_used") or "").strip(),
            "cached": True,
        }
    )
    return out


def get_cached_wire_syntheses(
    conn: sqlite3.Connection,
    *,
    theater: Optional[str] = None,
    max_age_hours: int = 72,
    limit: int = 40,
) -> List[Dict[str, Any]]:
    """Load cached `cluster_brief:*` syntheses, backfilling legacy metadata cleanly."""
    try:
        rows = conn.execute(
            """
            SELECT cache_key, payload_json, updated_at
            FROM sitroom_snapshot_cache
            WHERE cache_key LIKE 'cluster_brief:%'
            ORDER BY updated_at DESC
            """
        ).fetchall()
    except Exception:
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, int(max_age_hours)))
    filter_th = str(theater or "").strip().lower()
    if filter_th in ("", "all", "global"):
        filter_th = ""

    items: List[Dict[str, Any]] = []
    for r in rows:
        raw_json = r["payload_json"]
        if not raw_json:
            continue
        upd_str = str(r["updated_at"] or "")
        upd_dt = _parse_iso_utc(upd_str)
        if upd_dt is not None and upd_dt < cutoff:
            continue
        try:
            parsed = json.loads(raw_json)
        except Exception:
            continue
        if not isinstance(parsed, dict) or not str(parsed.get("what_happened") or "").strip():
            continue
        ckey = str(r["cache_key"] or "").removeprefix("cluster_brief:")
        norm = _normalize_cluster_brief_payload(parsed, fallback_cluster_key=ckey, updated_at=upd_str)
        if filter_th and norm["theater"] != filter_th:
            continue
        items.append(norm)

    items.sort(
        key=lambda x: (
            1 if x.get("infra_emergency") else 0,
            _SEVERITY_RANK.get(str(x.get("severity") or "moderate"), 1),
            str(x.get("generated_at") or ""),
        ),
        reverse=True,
    )
    return items[: max(1, int(limit))]


def synthesize_story_cluster(
    conn: sqlite3.Connection,
    *,
    cluster_key: str = "",
    theater: str = "global",
    articles: List[Dict[str, Any]],
    force: bool = False,
    local_only: bool = False,
    auto_synthesized: bool = False,
) -> Dict[str, Any]:
    """Cached multi-source synthesis for a clustered OSINT story."""
    clean_articles = [a for a in (articles or []) if str(a.get("title") or "").strip()]
    if not clean_articles:
        raise ValueError("At least one article is required to synthesize a cluster brief.")

    if not cluster_key.strip():
        sig_parts = sorted(
            f"{str(a.get('url') or a.get('link') or '').strip()}|{str(a.get('title') or '').strip().lower()}"
            for a in clean_articles
        )
        cluster_key = hashlib.sha256("\n".join(sig_parts).encode("utf-8")).hexdigest()[:16]
    cache_key = f"cluster_brief:{cluster_key[:40]}"

    if not force:
        row = conn.execute(
            "SELECT payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if row and row["payload_json"]:
            try:
                cached = json.loads(row["payload_json"])
                if isinstance(cached, dict):
                    norm = _normalize_cluster_brief_payload(
                        cached,
                        fallback_cluster_key=cluster_key,
                        updated_at=str(row["updated_at"] or ""),
                    )
                    norm["cached"] = True
                    return norm
            except Exception:
                pass

    publishers = sorted(
        {str(a.get("publisher") or "").strip() for a in clean_articles if str(a.get("publisher") or "").strip()}
    )
    src_count = max(1, len(publishers) if publishers else len(clean_articles))
    corroboration_grade = "HIGH" if src_count >= 4 else ("MODERATE" if src_count >= 2 else "LOW")
    now = datetime.now(timezone.utc).isoformat()
    lead = clean_articles[0]
    norm_theater = str(theater or lead.get("theater") or "global").strip().lower() or "global"
    lead_url = str(lead.get("url") or lead.get("link") or "").strip()
    lead_pub_at = str(lead.get("published_at") or "").strip()
    lead_sev = str(lead.get("severity") or "moderate").strip().lower()
    if lead_sev not in _SEVERITY_RANK:
        lead_sev = "moderate"
    article_ids = [str(a.get("id") or "").strip() for a in clean_articles[:12] if str(a.get("id") or "").strip()]

    bullet_lines = []
    for art in clean_articles[:12]:
        pub = str(art.get("publisher") or "Unknown").strip()
        sev = str(art.get("severity") or "moderate").upper()
        pub_at = str(art.get("published_at") or "")[:16]
        summ = str(art.get("summary") or "").strip()[:240]
        bullet_lines.append(
            f"- [{sev} | {pub} | {pub_at}] {str(art.get('title') or '').strip()}"
            + (f" — {summ}" if summ else "")
        )

    prompt = (
        "You are an OSINT desk editor synthesizing a multi-source story cluster.\n"
        f"Theater: {norm_theater}\n"
        f"Distinct publishers: {src_count} ({', '.join(publishers) or 'unlabeled'})\n\n"
        "Reports in this cluster:\n"
        + "\n".join(bullet_lines)
        + "\n\nReturn strict JSON with keys:\n"
        '- "headline": crisp unified 8-14 word headline\n'
        '- "severity": one of "critical", "high", "elevated", or "moderate"\n'
        '- "affected_states": array of 2-letter US state postal codes explicitly mentioned (e.g. ["IN", "CO"]), or [] if non-US / none\n'
        '- "infra_emergency": boolean (true if active power grid, blackout, pipeline, water, telecom, or critical infrastructure emergency)\n'
        '- "what_happened": 2 concise factual sentences strictly grounded in the reports\n'
        '- "confirmed_points": array of 2-4 facts reported consistently across sources\n'
        '- "disputed_or_unclear": array of 1-3 unconfirmed, single-source, or conflicting claims\n'
        '- "market_angle": 1 concise sentence on energy, shipping, defense, or macro relevance (or empty string if none)\n'
    )

    parsed: Optional[Dict[str, Any]] = None
    model_used = "deterministic-fallback"
    local_exc: Optional[Exception] = None
    try:
        local_res, local_model = call_local_loaded_json(
            conn,
            prompt,
            temperature=0.15,
            timeout=45,
            disable_thinking=True,
        )
        if isinstance(local_res, dict) and local_res.get("what_happened"):
            parsed = local_res
            model_used = local_model or get_last_llm_model_used() or "local-llm"
    except Exception as exc:
        local_exc = exc
        parsed = None

    if parsed is None and local_only:
        raise RuntimeError(str(local_exc or "Local LLM unavailable for wire synthesis"))

    if parsed is None:
        try:
            api_key = require_gemini_key(conn)
            if api_key:
                gem_res = call_gemini_json(api_key, prompt, timeout=35)
                if isinstance(gem_res, dict) and gem_res.get("what_happened"):
                    parsed = gem_res
                    model_used = get_last_llm_model_used() or "gemini"
        except Exception:
            parsed = None

    raw_source_blob = " ".join(
        f"{a.get('title') or ''} {a.get('summary') or ''}" for a in clean_articles[:12]
    )

    if parsed is None:
        lead_title = str(lead.get("title") or "").strip()
        pub_label = ", ".join(publishers[:4]) if publishers else "multiple feeds"
        what_happened = (
            f"{src_count} source(s) ({pub_label}) are covering: {lead_title}. "
            + (
                "Multiple outlets independently align on the core headline."
                if src_count >= 2
                else "Single-source reporting; await independent corroboration."
            )
        )
        confirmed = [
            f"{str(a.get('publisher') or 'Source')}: {str(a.get('title') or '').strip()}"
            for a in clean_articles[:3]
        ]
        disputed = (
            ["Specific casualty, damage, or attribution details may differ across outlets."]
            if src_count >= 2
            else ["Single-source report — not yet independently corroborated."]
        )
        infra = is_infra_emergency_text(raw_source_blob)
        states = extract_us_states(raw_source_blob) if norm_theater == "us_domestic" else []
        sev = _higher_severity(lead_sev, "high" if (infra and src_count >= 2) else lead_sev)
        payload = {
            "cluster_key": cluster_key,
            "headline": lead_title,
            "theater": norm_theater,
            "category": "energy_infra" if infra else str(lead.get("category") or "general"),
            "severity": sev,
            "corroboration_grade": corroboration_grade,
            "source_count": src_count,
            "what_happened": what_happened,
            "confirmed_points": confirmed,
            "disputed_or_unclear": disputed,
            "market_angle": "",
            "affected_states": states,
            "infra_emergency": infra,
            "auto_synthesized": bool(auto_synthesized),
            "lead_url": lead_url,
            "lead_published_at": lead_pub_at,
            "publishers": publishers,
            "article_ids": article_ids,
            "model_used": model_used,
            "cached": False,
            "generated_at": now,
        }
    else:
        headline_out = str(parsed.get("headline") or lead.get("title") or "").strip()
        what_out = str(parsed.get("what_happened") or "").strip()
        confirmed_out = _str_list(parsed.get("confirmed_points"), 5)
        disputed_out = _str_list(parsed.get("disputed_or_unclear"), 4)
        combined_blob = " ".join([raw_source_blob, headline_out, what_out, " ".join(confirmed_out)])
        llm_states = {
            str(s or "").strip().upper()
            for s in (parsed.get("affected_states") or [])
            if str(s or "").strip().upper() in US_STATE_CODES
        }
        states = sorted(llm_states | set(extract_us_states(combined_blob))) if (norm_theater == "us_domestic" or llm_states) else []
        infra = bool(parsed.get("infra_emergency")) or is_infra_emergency_text(combined_blob)
        sev = _higher_severity(str(parsed.get("severity") or lead_sev), lead_sev)
        if infra and src_count >= 2:
            sev = _higher_severity(sev, "high")
        payload = {
            "cluster_key": cluster_key,
            "headline": headline_out,
            "theater": norm_theater,
            "category": "energy_infra" if infra else str(lead.get("category") or "general"),
            "severity": sev,
            "corroboration_grade": corroboration_grade,
            "source_count": src_count,
            "what_happened": what_out,
            "confirmed_points": confirmed_out,
            "disputed_or_unclear": disputed_out,
            "market_angle": str(parsed.get("market_angle") or "").strip(),
            "affected_states": states,
            "infra_emergency": infra,
            "auto_synthesized": bool(auto_synthesized),
            "lead_url": lead_url,
            "lead_published_at": lead_pub_at,
            "publishers": publishers,
            "article_ids": article_ids,
            "model_used": model_used,
            "cached": False,
            "generated_at": now,
        }

    conn.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (cache_key, json.dumps(payload), now),
    )
    conn.commit()
    return payload


def run_local_wire_cluster_syntheses(
    conn: sqlite3.Connection,
    *,
    max_clusters: int = 8,
    force: bool = False,
) -> Dict[str, Any]:
    """Auto-synthesize priority Intel Wire clusters strictly on the local GPU."""
    if is_interactive_local_llm_busy():
        return {"synthesized_count": 0, "skipped_reason": "local_llm_busy", "cluster_keys": [], "errors": []}

    articles, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=False)
    clusters = cluster_osint_articles(articles)

    eligible = [
        c
        for c in clusters
        if c["source_count"] >= 2 or c["is_infra_emergency"] or c["max_severity_score"] >= 60
    ]

    def _priority(c: Dict[str, Any]) -> tuple:
        return (
            1 if c["is_infra_emergency"] else 0,
            1 if c["source_count"] >= 2 else 0,
            int(c["max_severity_score"]),
            int(c["source_count"]),
        )

    # Guarantee up to 3 top us_domestic slots so Homeland never gets starved by global kinetic news
    us_pool = sorted([c for c in eligible if c["theater"] == "us_domestic"], key=_priority, reverse=True)
    selected: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    for cl in us_pool[:3]:
        selected.append(cl)
        seen_keys.add(cl["cluster_key"])

    # Up to 2 top clusters per remaining regional theater
    by_theater: Dict[str, List[Dict[str, Any]]] = {}
    for cl in eligible:
        if cl["cluster_key"] in seen_keys or cl["theater"] == "us_domestic":
            continue
        by_theater.setdefault(cl["theater"], []).append(cl)
    for th_id in sorted(by_theater.keys()):
        th_sorted = sorted(by_theater[th_id], key=_priority, reverse=True)
        for cl in th_sorted[:2]:
            if cl["cluster_key"] not in seen_keys:
                selected.append(cl)
                seen_keys.add(cl["cluster_key"])

    # Re-sort non-reserved tail by priority and cap at max_clusters
    reserved_us = selected[:3] if len(us_pool) > 0 else []
    tail = [c for c in selected if c not in reserved_us]
    tail.sort(key=_priority, reverse=True)
    plan = (reserved_us + tail)[: max(1, int(max_clusters))]

    # Load existing cache metadata to avoid redundant GPU runs
    existing_meta: Dict[str, Tuple[Optional[datetime], int, bool]] = {}
    try:
        rows = conn.execute(
            "SELECT cache_key, payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key LIKE 'cluster_brief:%'"
        ).fetchall()
        for r in rows:
            ck = str(r["cache_key"] or "").removeprefix("cluster_brief:")
            dt = _parse_iso_utc(str(r["updated_at"] or ""))
            try:
                p = json.loads(r["payload_json"] or "{}")
            except Exception:
                p = {}
            has_th = bool(isinstance(p, dict) and str(p.get("theater") or "").strip())
            sc = int(p.get("source_count") or 1) if isinstance(p, dict) else 1
            existing_meta[ck] = (dt, sc, has_th)
    except Exception:
        existing_meta = {}

    now_utc = datetime.now(timezone.utc)
    synthesized_keys: List[str] = []
    errors: List[str] = []
    skipped_reason = ""

    for cl in plan:
        if is_interactive_local_llm_busy():
            skipped_reason = "local_llm_busy"
            break
        ckey = cl["cluster_key"]
        if not force and ckey in existing_meta:
            upd_dt, cached_sc, has_th = existing_meta[ckey]
            fresh = upd_dt is not None and (now_utc - upd_dt).total_seconds() < _WIRE_SYNTH_CACHE_MAX_AGE_SEC
            if fresh and has_th and cached_sc >= cl["source_count"]:
                continue
        try:
            synthesize_story_cluster(
                conn,
                cluster_key=ckey,
                theater=cl["theater"],
                articles=[
                    {
                        "id": a.get("id") or "",
                        "title": a.get("title") or "",
                        "publisher": a.get("publisher") or "",
                        "summary": a.get("summary") or "",
                        "published_at": a.get("published_at") or "",
                        "url": a.get("link") or a.get("url") or "",
                        "severity": a.get("severity") or "moderate",
                        "category": a.get("category") or "general",
                        "theater": a.get("theater") or cl["theater"],
                    }
                    for a in cl["articles"][:12]
                ],
                force=True,
                local_only=True,
                auto_synthesized=True,
            )
            synthesized_keys.append(ckey)
        except Exception as exc:
            errors.append(f"{ckey}: {exc}")
            if not synthesized_keys:
                skipped_reason = "local_llm_unavailable"
                break

    return {
        "synthesized_count": len(synthesized_keys),
        "skipped_reason": skipped_reason,
        "cluster_keys": synthesized_keys,
        "errors": errors,
    }
