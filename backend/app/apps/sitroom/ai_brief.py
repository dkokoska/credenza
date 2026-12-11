from datetime import datetime, timezone
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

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
from ..stocks.youtube import _fetch_transcript_text, _fetch_video_oembed, extract_video_id
from .intel import fetch_osint_news, get_flashpoints_radar, get_market_impact, get_theater_detail
from .polymarket import get_polymarket_payload
from .theaters import THEATER_BY_ID, get_all_theaters, get_regional_theater_ids, get_theater_map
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

    api_key = "" if local_only else require_gemini_key(conn)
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

    if local_only:
        parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=75)
    else:
        tok = _LAST_LLM_MODEL_USED.set("")
        try:
            parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=45)
            model_used = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
        finally:
            _LAST_LLM_MODEL_USED.reset(tok)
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
        (_GLOBAL_BRIEF_KEY, json.dumps(payload), model_used, now),
    )
    conn.commit()
    return {
        **payload,
        "model": model_used,
        "generated_at": now,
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
        '- "emerging_theaters": array of 0-3 unlisted flashpoints outside tracked theaters (empty array [] if all activity fits existing theaters):\n'
        '  {"suggested_id": "snake_case_id", "name": "Concise Theater Name", "short_name": "Short Name", '
        '"center_lat": <float>, "center_lng": <float>, "keywords": ["kw1", "kw2", "kw3"], '
        '"severity": "critical|high|elevated", "source_count": <int >= 1>, "rationale": "1 short sentence on why this needs tracking"}\n'
    )

    parsed, model_used = call_local_loaded_json(conn, prompt, temperature=0.15, timeout=75)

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
                    "short_name": str(item.get("short_name") or ename).strip()[:28],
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
