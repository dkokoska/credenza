from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.llm import DEFAULT_GEMINI_MODEL, _str_list, call_gemini_json, require_gemini_key
from ..stocks.youtube import _fetch_transcript_text, _fetch_video_oembed, extract_video_id
from .intel import fetch_osint_news, get_flashpoints_radar, get_market_impact, get_theater_detail
from .polymarket import get_polymarket_payload
from .theaters import THEATER_BY_ID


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
) -> Dict[str, Any]:
    if theater_id not in THEATER_BY_ID:
        raise ValueError(f"Unknown theater '{theater_id}'")

    if not force:
        cached = get_cached_sitrep(conn, theater_id)
        if cached is not None:
            return cached

    api_key = require_gemini_key(conn)
    detail = get_theater_detail(conn, theater_id, force=False)
    market = get_market_impact(conn, force=False)
    th = THEATER_BY_ID[theater_id]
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

    parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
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
        (theater_id, json.dumps(payload), DEFAULT_GEMINI_MODEL, now),
    )
    conn.commit()
    return {
        **payload,
        "model": DEFAULT_GEMINI_MODEL,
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


def analyze_sitroom_video(
    conn: sqlite3.Connection,
    url_or_id: str,
    title: Optional[str] = None,
    channel_name: Optional[str] = None,
    force: bool = False,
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

    api_key = require_gemini_key(conn)
    meta = _fetch_video_oembed(video_id)
    resolved_title = (title or "").strip() or meta["title"]
    resolved_channel = (channel_name or "").strip() or meta["channel_name"]
    video_url = f"https://www.youtube.com/watch?v={video_id}"

    transcript = _fetch_transcript_text(video_id)
    clipped = transcript[:28000]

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

    parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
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
        (video_id, resolved_title, resolved_channel, video_url, json.dumps(payload), DEFAULT_GEMINI_MODEL, now),
    )
    conn.commit()
    return {
        "video_id": video_id,
        "title": resolved_title,
        "channel_name": resolved_channel,
        "video_url": video_url,
        **payload,
        "model": DEFAULT_GEMINI_MODEL,
        "analyzed_at": now,
        "cached": False,
    }


_GLOBAL_BRIEF_KEY = "pdb_global"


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
        return payload
    except Exception:
        return None


def generate_global_brief(conn: sqlite3.Connection, force: bool = False) -> Dict[str, Any]:
    if not force:
        cached = get_cached_global_brief(conn)
        if cached is not None:
            return cached

    api_key = require_gemini_key(conn)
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
    holding_lines = [
        f"- {h['symbol']} (${h['market_value'] or 0:,.0f}, {h['channel']} / {h['sensitivity']})"
        for h in market["portfolio_exposures"][:10]
    ]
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

    prompt = (
        "You are preparing a concise Global Morning Intelligence Brief (President's Daily Brief style) "
        "combining active war zones, flashpoint escalations, and portfolio risk.\n\n"
        "Theater Flashpoint Radar:\n"
        + ("\n".join(theater_lines) if theater_lines else "- Unavailable")
        + "\n\nHighest-Severity Global Dispatches:\n"
        + ("\n".join(top_dispatches) if top_dispatches else "- None")
        + "\n\nLive Polymarket Geopolitical Odds:\n"
        + ("\n".join(pm_lines) if pm_lines else "- Unavailable")
        + "\n\nMarket Proxies:\n"
        + ("\n".join(proxy_lines) if proxy_lines else "- Unavailable")
        + "\n\nUser Portfolio Exposed Holdings:\n"
        + ("\n".join(holding_lines) if holding_lines else "- No directly exposed holdings recorded.")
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

    parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
    posture = str(parsed.get("overall_posture") or "ELEVATED").strip().upper()
    if posture not in ("CRITICAL", "HIGH", "ELEVATED", "GUARDED"):
        posture = "ELEVATED"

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
    payload = {
        "headline": str(parsed.get("headline") or "Global Intelligence Morning Brief").strip(),
        "overall_posture": posture,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "theater_bullets": clean_bullets,
        "top_escalation_risks": _str_list(parsed.get("top_escalation_risks"), 4),
        "portfolio_action_notes": _str_list(parsed.get("portfolio_action_notes"), 4),
        "watch_next_24h": _str_list(parsed.get("watch_next_24h"), 4),
        "confidence_note": str(parsed.get("confidence_note") or "Synthesized from OSINT wires, GDELT, and Stock Scavenger holdings.").strip(),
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
        (_GLOBAL_BRIEF_KEY, json.dumps(payload), DEFAULT_GEMINI_MODEL, now),
    )
    conn.commit()
    return {
        **payload,
        "model": DEFAULT_GEMINI_MODEL,
        "generated_at": now,
        "cached": False,
    }
