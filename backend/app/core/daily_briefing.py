from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .alpha_lock import ALPHA_LOCKED_NUDGE_CATEGORIES
from .database import get_connection, get_core_settings
from .great_reads import get_cached_great_reads
from .metis_db import get_metis_config, get_task_rollup_summary, list_nudges
from .plugins import discover_app_plugins
from .scheduler import get_jobs_status_snapshot

_ET_TZ = ZoneInfo("America/New_York")
_BRIEFING_SNAPSHOT_TTL_SEC = 45.0
_BRIEFING_CACHE_LOCK = threading.Lock()
_BRIEFING_SNAPSHOT_CACHE: Dict[Tuple[str, str, bool, bool], Tuple[float, Dict[str, Any]]] = {}


def invalidate_daily_briefing_cache() -> None:
    """Clear the short-lived in-memory Front Page snapshot cache."""
    with _BRIEFING_CACHE_LOCK:
        _BRIEFING_SNAPSHOT_CACHE.clear()


def _resolve_sqlite_file_path(conn: sqlite3.Connection) -> Optional[Path]:
    try:
        rows = conn.execute("PRAGMA database_list").fetchall()
        for r in rows:
            name = r["name"] if hasattr(r, "keys") else r[1]
            fname = r["file"] if hasattr(r, "keys") else r[2]
            if name == "main" and fname:
                p = Path(str(fname))
                if p.exists():
                    return p
    except Exception:
        pass
    return None


def _eastern_now(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return base.astimezone(_ET_TZ)


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _build_alpha_section(
    core_conn: sqlite3.Connection,
    *,
    enabled: bool,
    alpha_unlocked: bool,
) -> Dict[str, Any]:
    if not alpha_unlocked:
        return {
            "enabled": enabled,
            "locked": True,
        }

    section: Dict[str, Any] = {
        "enabled": enabled,
        "locked": False,
        "regime": "Unavailable",
        "indices": [],
        "commodities": [],
        "tactical": None,
        "portfolio": {
            "total_value": 0.0,
            "cash": 0.0,
            "day_pnl": 0.0,
            "day_pnl_pct": None,
            "holding_count": 0,
            "top_movers": [],
        },
        "playbook": None,
        "macro": None,
        "prebuy": {
            "in_buy_zone_count": 0,
            "in_buy_zone": [],
        },
    }
    if not enabled:
        return section

    try:
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.markets import get_cached_markets_state
        from ..apps.stocks.tactical import compute_tactical_horizon

        ov, frames = get_cached_markets_state()
        if isinstance(ov, dict):
            regime_obj = ov.get("market_regime") or {}
            if isinstance(regime_obj, dict) and regime_obj.get("label"):
                section["regime"] = str(regime_obj.get("label"))
            elif ov.get("regime"):
                section["regime"] = str(ov.get("regime"))

            wanted_idx = {"^GSPC", "^IXIC", "^DJI", "^VIX"}
            idx_items = [
                {
                    "symbol": str(it.get("display_symbol") or it.get("symbol") or ""),
                    "name": str(it.get("name") or ""),
                    "price": it.get("price"),
                    "change_pct": it.get("change_pct"),
                }
                for it in (ov.get("indices") or []) + (ov.get("futures") or [])
                if str(it.get("symbol") or "") in wanted_idx or str(it.get("symbol") or "") in {"ES=F", "NQ=F"}
            ]
            section["indices"] = idx_items[:6]

            wanted_comm = {"GC=F", "SI=F", "CL=F", "BTC-USD"}
            comm_items = [
                {
                    "symbol": str(it.get("display_symbol") or it.get("symbol") or ""),
                    "name": str(it.get("name") or ""),
                    "price": it.get("price"),
                    "change_pct": it.get("change_pct"),
                }
                for it in (ov.get("commodities") or []) + (ov.get("crypto") or [])
                if str(it.get("symbol") or "") in wanted_comm
            ]
            section["commodities"] = comm_items[:4]

        if frames:
            with alpha_conn_for(core_conn) as aconn:
                tact = compute_tactical_horizon(aconn, frames=frames, overview=ov)
            if isinstance(tact, dict):
                section["tactical"] = {
                    "composite_score": tact.get("composite_score"),
                    "regime": str(tact.get("regime") or ""),
                }
    except Exception:
        pass

    try:
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.portfolio import get_portfolio_summary

        with alpha_conn_for(core_conn) as aconn:
            port = get_portfolio_summary(aconn, include_extended=False)
        holdings = list(port.get("holdings") or [])
        sorted_movers = sorted(
            [h for h in holdings if h.get("change_pct") is not None],
            key=lambda x: abs(float(x["change_pct"])),
            reverse=True,
        )[:4]
        section["portfolio"] = {
            "total_value": round(float(port.get("total_value") or 0.0), 2),
            "cash": round(float(port.get("cash") or 0.0), 2),
            "day_pnl": round(float(port.get("day_pnl") or 0.0), 2),
            "day_pnl_pct": port.get("day_pnl_pct"),
            "holding_count": len(holdings),
            "top_movers": [
                {
                    "symbol": str(h.get("symbol") or ""),
                    "price": h.get("current_price"),
                    "change_pct": h.get("change_pct"),
                }
                for h in sorted_movers
            ],
        }
        max_h = int(port.get("max_holdings") or 19)
        cap_status = str(port.get("holdings_cap_status") or ("over" if len(holdings) > max_h else "at" if len(holdings) == max_h else "ok"))
        breaches: List[str] = []
        if cap_status == "over":
            breaches.append(f"Holdings {len(holdings)}/{max_h} over cap")
        for nf in port.get("no_fly_breaches") or []:
            sym = str(nf.get("symbol") or "").strip() if isinstance(nf, dict) else str(nf).strip()
            if sym:
                breaches.append(f"No-Fly {sym}")
        for sb in port.get("sector_cap_breaches") or []:
            sec_name = str(sb.get("sector") or "").strip() if isinstance(sb, dict) else str(sb).strip()
            if sec_name:
                breaches.append(f"Sector cap {sec_name}")
        for pb_b in port.get("position_cap_breaches") or []:
            sym = str(pb_b.get("symbol") or "").strip() if isinstance(pb_b, dict) else str(pb_b).strip()
            if sym:
                breaches.append(f"Pos cap {sym}")
        for sf in port.get("sub_floor_positions") or []:
            sym = str(sf.get("symbol") or "").strip() if isinstance(sf, dict) else str(sf).strip()
            if sym:
                breaches.append(f"Dust {sym}")

        section["playbook"] = {
            "holdings_count": len(holdings),
            "max_holdings": max_h,
            "holdings_cap_status": cap_status,
            "permanent_cash_buffer_usd": float(port.get("permanent_cash_buffer_usd") or 0.0),
            "deployable_cash_usd": float(port.get("deployable_cash_usd") or 0.0),
            "beta_band_status": str(port.get("beta_band_status") or "ok"),
            "breach_count": len(breaches),
            "breaches": breaches[:4],
        }

        macro_align = port.get("macro_alignment")
        if isinstance(macro_align, dict):
            section["macro"] = {
                "quadrant": macro_align.get("quadrant"),
                "regime_label": macro_align.get("regime_label"),
                "drift_label": macro_align.get("drift_label"),
                "exposure_status": macro_align.get("exposure_status"),
                "tailwind_weight_pct": macro_align.get("tailwind_weight_pct"),
                "headwind_weight_pct": macro_align.get("headwind_weight_pct"),
            }
    except Exception:
        pass

    if section.get("macro") is None:
        try:
            from ..apps.stocks.db import alpha_conn_for
            from ..apps.stocks.macro_engine import get_cached_macro_horizon

            with alpha_conn_for(core_conn) as aconn:
                cached_macro = get_cached_macro_horizon(aconn)
            if isinstance(cached_macro, dict) and (cached_macro.get("regime_label") or cached_macro.get("quadrant")):
                section["macro"] = {
                    "quadrant": cached_macro.get("quadrant"),
                    "regime_label": cached_macro.get("regime_label"),
                    "drift_label": cached_macro.get("drift_label"),
                    "exposure_status": None,
                    "tailwind_weight_pct": None,
                    "headwind_weight_pct": None,
                }
        except Exception:
            pass

    try:
        from ..apps.stocks.db import alpha_conn_for
        from ..apps.stocks.prebuy import get_prebuy_summary

        with alpha_conn_for(core_conn) as aconn:
            pb = get_prebuy_summary(aconn, include_extended=False)
        in_zone = [it for it in (pb.get("items") or []) if it.get("in_buy_zone")]
        section["prebuy"] = {
            "in_buy_zone_count": len(in_zone),
            "in_buy_zone": [
                {
                    "symbol": str(it.get("symbol") or ""),
                    "current_price": it.get("current_price"),
                    "target_price": it.get("target_price"),
                    "distance_pct": it.get("distance_pct"),
                    "planned_amount": it.get("planned_amount"),
                }
                for it in in_zone[:4]
            ],
        }
    except Exception:
        pass

    return section


def _build_briefcase_section(core_conn: sqlite3.Connection, *, enabled: bool) -> Dict[str, Any]:
    section: Dict[str, Any] = {
        "enabled": enabled,
        "global_brief": None,
        "osint_triage": None,
        "theater_deltas": [],
        "top_headlines": [],
        "watch_rules_count": 0,
        "domestic_headline": "",
        "domestic_updated_at": None,
    }
    if not enabled:
        return section

    try:
        from ..apps.sitroom.ai_brief import get_cached_global_brief, get_cached_osint_triage

        gb = get_cached_global_brief(core_conn)
        if isinstance(gb, dict):
            section["global_brief"] = {
                "headline": str(gb.get("headline") or gb.get("title") or "Cached Global SitRep"),
                "summary": str(gb.get("executive_summary") or gb.get("summary") or "")[:360],
                "alert_level": str(gb.get("global_alert_level") or gb.get("alert_level") or ""),
                "generated_at": str(gb.get("generated_at") or ""),
            }
        tri = get_cached_osint_triage(core_conn)
        if isinstance(tri, dict):
            clusters = tri.get("incidents") or tri.get("clusters") or []
            alerts = tri.get("watch_alerts") or []
            section["osint_triage"] = {
                "cluster_count": len(clusters) if isinstance(clusters, list) else 0,
                "watch_alert_count": len(alerts) if isinstance(alerts, list) else 0,
                "summary": str(tri.get("summary") or "")[:240],
                "generated_at": str(tri.get("generated_at") or ""),
            }
    except Exception:
        pass

    try:
        dates_rows = core_conn.execute(
            "SELECT DISTINCT metric_date FROM sitroom_daily_metrics ORDER BY metric_date DESC LIMIT 2"
        ).fetchall()
        dates = [str(r["metric_date"]) for r in dates_rows if r["metric_date"]]
        if dates:
            latest_date = dates[0]
            prev_date = dates[1] if len(dates) > 1 else None
            latest_rows = core_conn.execute(
                """
                SELECT theater, article_count, high_crit_count, escalation_score
                FROM sitroom_daily_metrics
                WHERE metric_date = ?
                ORDER BY escalation_score DESC, high_crit_count DESC
                """,
                (latest_date,),
            ).fetchall()
            prev_map: Dict[str, int] = {}
            if prev_date:
                for pr in core_conn.execute(
                    "SELECT theater, escalation_score FROM sitroom_daily_metrics WHERE metric_date = ?",
                    (prev_date,),
                ).fetchall():
                    prev_map[str(pr["theater"])] = int(pr["escalation_score"] or 0)

            deltas: List[Dict[str, Any]] = []
            for lr in latest_rows:
                th = str(lr["theater"] or "")
                if not th or th == "global":
                    continue
                score = int(lr["escalation_score"] or 0)
                prev_score = prev_map.get(th)
                deltas.append(
                    {
                        "theater": th,
                        "escalation_score": score,
                        "delta": (score - prev_score) if prev_score is not None else 0,
                        "high_crit_count": int(lr["high_crit_count"] or 0),
                        "article_count": int(lr["article_count"] or 0),
                        "metric_date": latest_date,
                    }
                )
            section["theater_deltas"] = deltas[:5]
    except Exception:
        pass

    try:
        wrow = core_conn.execute(
            "SELECT COUNT(*) AS cnt FROM sitroom_watch_rules WHERE enabled = 1"
        ).fetchone()
        section["watch_rules_count"] = int(wrow["cnt"] or 0) if wrow else 0
    except Exception:
        pass

    try:
        drow = core_conn.execute(
            """
            SELECT cache_key, payload_json, updated_at
            FROM sitroom_snapshot_cache
            WHERE cache_key LIKE '%domestic%'
            ORDER BY updated_at DESC
            LIMIT 1
            """
        ).fetchone()
        if drow:
            section["domestic_updated_at"] = str(drow["updated_at"] or "")
            payload = json.loads(drow["payload_json"])
            if isinstance(payload, dict):
                hl = (
                    payload.get("summary")
                    or payload.get("headline")
                    or payload.get("status_note")
                    or ""
                )
                if not hl and isinstance(payload.get("ground_truth"), dict):
                    gt = payload["ground_truth"]
                    cnt = gt.get("event_count") or len(gt.get("events") or [])
                    hl = f"{cnt} tracked domestic incidents/declarations in cache"
                section["domestic_headline"] = str(hl)[:220]
    except Exception:
        pass

    try:
        rss_row = core_conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = 'rss_articles' LIMIT 1"
        ).fetchone()
        headlines: List[Dict[str, str]] = []
        if rss_row and rss_row["payload_json"]:
            rss_items = json.loads(rss_row["payload_json"])
            if isinstance(rss_items, list):
                sev_rank = {"critical": 0, "high": 1, "elevated": 2, "medium": 3, "low": 4}
                sorted_rss = sorted(
                    [it for it in rss_items if isinstance(it, dict) and str(it.get("title") or "").strip()],
                    key=lambda it: sev_rank.get(str(it.get("severity") or "").strip().lower(), 5),
                )
                for it in sorted_rss[:5]:
                    headlines.append(
                        {
                            "title": str(it.get("title") or "").strip(),
                            "source": str(it.get("source") or it.get("feed_name") or "").strip(),
                            "theater": str(it.get("theater") or "").strip(),
                            "severity": str(it.get("severity") or "").strip().lower(),
                            "url": str(it.get("url") or it.get("link") or "").strip(),
                        }
                    )
        if not headlines and isinstance(section.get("osint_triage"), dict):
            from ..apps.sitroom.ai_brief import get_cached_osint_triage

            tri = get_cached_osint_triage(core_conn)
            if isinstance(tri, dict):
                raw_clusters = tri.get("incidents") or tri.get("clusters") or []
                if isinstance(raw_clusters, list):
                    for cl in raw_clusters[:5]:
                        if not isinstance(cl, dict):
                            continue
                        t = str(cl.get("title") or cl.get("headline") or "").strip()
                        if t:
                            headlines.append(
                                {
                                    "title": t,
                                    "source": str(cl.get("source") or "OSINT Triage").strip(),
                                    "theater": str(cl.get("theater") or "").strip(),
                                    "severity": str(cl.get("severity") or "").strip().lower(),
                                    "url": str(cl.get("url") or "").strip(),
                                }
                            )
        section["top_headlines"] = headlines
    except Exception:
        pass

    return section


def _build_chef_section(now_et: datetime, *, enabled: bool) -> Dict[str, Any]:
    today_str = now_et.strftime("%Y-%m-%d")
    tomorrow_str = (now_et + timedelta(days=1)).strftime("%Y-%m-%d")
    section: Dict[str, Any] = {
        "enabled": enabled,
        "today_meals": [],
        "tomorrow_meals": [],
        "hopper_active": [],
        "hopper_count": 0,
        "hopper_unsynced_count": 0,
        "expiring_pantry": [],
        "pantry_count": 0,
        "expiring_soon_count": 0,
        "unchecked_groceries_count": 0,
    }
    if not enabled:
        return section

    chef_conn = None
    try:
        from ..apps.chef.db import get_chef_connection, get_dinner_hopper, list_meal_plan, list_pantry_items

        chef_conn = get_chef_connection()
        plans = list_meal_plan(chef_conn, start_date=today_str, end_date=tomorrow_str)
        for p in plans:
            recipe = p.get("recipe") or {}
            title = str(p.get("custom_title") or recipe.get("title") or "Planned Meal").strip()
            entry = {
                "id": int(p["id"]),
                "plan_date": str(p["plan_date"]),
                "meal_slot": str(p.get("meal_slot") or "dinner"),
                "recipe_id": p.get("recipe_id"),
                "title": title,
                "servings": int(p.get("servings") or 4),
                "prep_reminder_time": str(p.get("prep_reminder_time") or ""),
                "prep_reminder_text": str(p.get("prep_reminder_text") or ""),
            }
            if entry["plan_date"] == today_str:
                section["today_meals"].append(entry)
            else:
                section["tomorrow_meals"].append(entry)

        hopper = get_dinner_hopper(chef_conn)
        h_active = list(hopper.get("active") or [])
        section["hopper_count"] = len(h_active)
        section["hopper_unsynced_count"] = int(hopper.get("unsynced_count") or 0)
        section["hopper_active"] = [
            {
                "id": int(h["id"]),
                "recipe_id": h.get("recipe_id"),
                "title": str((h.get("recipe") or {}).get("title") or h.get("custom_title") or "Dinner").strip(),
                "use_first": bool(h.get("use_first")),
                "plan_date": str(h.get("plan_date") or ""),
                "servings": int(h.get("servings") or 4),
                "groceries_synced": bool(h.get("groceries_synced_at")),
                "total_minutes": (h.get("recipe") or {}).get("total_minutes"),
            }
            for h in h_active[:6]
        ]

        all_pantry = list_pantry_items(chef_conn)
        expiring = list_pantry_items(chef_conn, expiring_within_days=3)
        section["pantry_count"] = len(all_pantry)
        section["expiring_soon_count"] = len(expiring)
        section["expiring_pantry"] = [
            {
                "id": int(it["id"]),
                "name": str(it.get("item_name") or it.get("name") or ""),
                "location": str(it.get("location") or "Fridge"),
                "quantity_text": (
                    f"{float(it['amount']):g} {it.get('unit') or ''}".strip()
                    if it.get("amount") is not None
                    else str(it.get("unit") or "")
                ),
                "expires_on": it.get("expires_on"),
                "days_until_expiry": it.get("days_until_expiry"),
                "expiry_status": str(it.get("expiry_status") or "soon"),
            }
            for it in expiring[:8]
        ]

        grow = chef_conn.execute(
            "SELECT COUNT(*) AS cnt FROM chef_grocery_items WHERE checked = 0"
        ).fetchone()
        section["unchecked_groceries_count"] = int(grow["cnt"] or 0) if grow else 0
    except Exception:
        pass
    finally:
        if chef_conn is not None:
            chef_conn.close()

    return section


def _build_watchroom_section(
    core_conn: sqlite3.Connection,
    *,
    enabled: bool,
    include_live_sports: bool,
) -> Dict[str, Any]:
    section: Dict[str, Any] = {
        "enabled": enabled,
        "favorite_teams_count": 0,
        "live_games": [],
        "upcoming_games": [],
        "queue_items": [],
        "slate_loaded": False,
    }
    if not enabled:
        return section

    try:
        from ..apps.watchroom.sports import list_favorite_teams, get_my_teams_slate

        favs = list_favorite_teams(core_conn)
        section["favorite_teams_count"] = len(favs)
        if include_live_sports and favs:
            slate = get_my_teams_slate(core_conn, days_ahead=1, force=False)
            section["slate_loaded"] = True
            section["live_games"] = [
                {
                    "id": str(ev.get("id") or ""),
                    "league": str(ev.get("league") or ""),
                    "name": str(ev.get("short_name") or ev.get("name") or ""),
                    "status_detail": str(ev.get("status_detail") or "Live"),
                    "broadcasts": list(ev.get("broadcasts") or [])[:3],
                }
                for ev in (slate.get("live_games") or [])[:4]
            ]
            upcoming = [
                ev
                for ev in (slate.get("events") or [])
                if str(ev.get("state") or "").lower() != "in"
            ]
            section["upcoming_games"] = [
                {
                    "id": str(ev.get("id") or ""),
                    "league": str(ev.get("league") or ""),
                    "name": str(ev.get("short_name") or ev.get("name") or ""),
                    "status_detail": str(ev.get("status_detail") or ev.get("state") or "Scheduled"),
                    "broadcasts": list(ev.get("broadcasts") or [])[:3],
                }
                for ev in upcoming[:5]
            ]
    except Exception:
        pass

    try:
        from ..apps.watchroom.catalog import list_queue

        all_q = list_queue(core_conn)
        active_q = [q for q in all_q if str(q.get("status") or "").lower() in ("watching", "want")]
        active_q.sort(key=lambda x: (0 if x.get("status") == "watching" else 1))
        section["queue_items"] = [
            {
                "id": int(q["id"]),
                "title": str(q.get("title") or ""),
                "media_type": str(q.get("media_type") or ""),
                "status": str(q.get("status") or ""),
                "year": q.get("year"),
                "services": list(q.get("services") or [])[:3],
            }
            for q in active_q[:6]
        ]
    except Exception:
        pass

    return section


def _build_trips_section(now_et: datetime, *, enabled: bool) -> Dict[str, Any]:
    section: Dict[str, Any] = {
        "enabled": enabled,
        "upcoming": [],
        "bucket_count": 0,
        "bucket_next": [],
        "completed_count": 0,
    }
    if not enabled:
        return section

    tconn = None
    try:
        from ..apps.trips import db as trips_db

        if not trips_db.TRIPS_DB_PATH.exists():
            return section
        tconn = trips_db.get_trips_connection()
        today_et = now_et.date()
        today_str = today_et.strftime("%Y-%m-%d")
        rows = tconn.execute(
            """
            SELECT id, name, destination_city, destination_state, start_date, end_date
            FROM trips
            WHERE end_date >= ?
            ORDER BY start_date ASC
            LIMIT 3
            """,
            (today_str,),
        ).fetchall()
        upcoming: List[Dict[str, Any]] = []
        for r in rows:
            s_str = str(r["start_date"] or "")
            days_until = 0
            try:
                start_d = datetime.strptime(s_str[:10], "%Y-%m-%d").date()
                days_until = (start_d - today_et).days
            except Exception:
                pass
            upcoming.append(
                {
                    "id": int(r["id"]),
                    "name": str(r["name"] or ""),
                    "destination_city": str(r["destination_city"] or ""),
                    "destination_state": str(r["destination_state"] or ""),
                    "start_date": s_str,
                    "end_date": str(r["end_date"] or ""),
                    "days_until": days_until,
                }
            )
        section["upcoming"] = upcoming

        try:
            bc_row = tconn.execute("SELECT COUNT(*) AS cnt FROM trip_ideas").fetchone()
            section["bucket_count"] = int(bc_row["cnt"] or 0) if bc_row else 0
            idea_rows = tconn.execute(
                """
                SELECT id, title, destination_city, destination_state, target_season, est_days, priority
                FROM trip_ideas
                ORDER BY CASE WHEN priority = 'next' THEN 0 ELSE 1 END, id DESC
                LIMIT 4
                """
            ).fetchall()
            section["bucket_next"] = [
                {
                    "id": int(ir["id"]),
                    "title": str(ir["title"] or ""),
                    "destination_city": str(ir["destination_city"] or ""),
                    "destination_state": str(ir["destination_state"] or ""),
                    "target_season": str(ir["target_season"] or ""),
                    "est_days": int(ir["est_days"] or 3),
                    "priority": str(ir["priority"] or "someday"),
                }
                for ir in idea_rows
            ]
        except Exception:
            pass

        try:
            comp_row = tconn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM trips
                WHERE status = 'completed'
                   OR (COALESCE(status, 'auto') != 'active' AND end_date < ?)
                """,
                (today_str,),
            ).fetchone()
            section["completed_count"] = int(comp_row["cnt"] or 0) if comp_row else 0
        except Exception:
            pass
    except Exception:
        pass
    finally:
        if tconn is not None:
            tconn.close()

    return section


from ..apps.photos.quality import evaluate_photo_showcase_quality

_FRONT_PAGE_PHOTO_DAILY_SKIPS_KEY = "front_page_photo_daily_skips"
_FRONT_PAGE_PHOTO_DAILY_CACHE_KEY = "front_page_photo_daily_cache"


def _get_daily_skipped_photo_ids(core_conn: sqlite3.Connection, today_et: str) -> List[int]:
    try:
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (_FRONT_PAGE_PHOTO_DAILY_SKIPS_KEY,),
        ).fetchone()
        if not row or not row["value"]:
            return []
        parsed = json.loads(row["value"])
        if not isinstance(parsed, dict) or str(parsed.get("date_et") or "") != today_et:
            return []
        out: List[int] = []
        for x in parsed.get("skipped_ids") or []:
            try:
                out.append(int(x))
            except Exception:
                continue
        return out
    except Exception:
        return []


def _record_daily_skipped_photo_id(
    core_conn: sqlite3.Connection,
    today_et: str,
    photo_id: int,
) -> List[int]:
    existing = _get_daily_skipped_photo_ids(core_conn, today_et)
    if photo_id not in existing:
        existing.append(photo_id)
    updated = existing[-50:]
    core_conn.execute(
        "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
        (
            _FRONT_PAGE_PHOTO_DAILY_SKIPS_KEY,
            json.dumps({"date_et": today_et, "skipped_ids": updated}),
        ),
    )
    core_conn.commit()
    return updated


def _evaluate_front_page_photo(row: sqlite3.Row) -> Tuple[bool, float]:
    """Return (is_eligible, quality_score) for featuring a photo on the Front Page."""
    return evaluate_photo_showcase_quality(row)


def _resolve_photos_db_file(core_conn: sqlite3.Connection) -> Optional[Path]:
    from ..apps.photos import db as photos_db

    configured_root = Path(photos_db.get_configured_photos_root(core_conn)).expanduser()
    db_file = photos_db.photos_db_path(configured_root)
    if db_file.exists():
        return db_file
    fb_db = photos_db.photos_db_path(photos_db.FALLBACK_PHOTOS_ROOT)
    return fb_db if fb_db.exists() else None


def _load_daily_photo_cache(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    skip_sig: str,
    db_path: str,
) -> Optional[Dict[str, Any]]:
    try:
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (_FRONT_PAGE_PHOTO_DAILY_CACHE_KEY,),
        ).fetchone()
        if not row or not row["value"]:
            return None
        parsed = json.loads(row["value"])
        if not isinstance(parsed, dict):
            return None
        if (
            str(parsed.get("date_et") or "") != today_et
            or str(parsed.get("skip_sig") or "") != skip_sig
            or str(parsed.get("db_path") or "") != db_path
        ):
            return None
        sec = parsed.get("section")
        if isinstance(sec, dict) and sec.get("featured"):
            return sec
    except Exception:
        pass
    return None


def _save_daily_photo_cache(
    core_conn: sqlite3.Connection,
    *,
    today_et: str,
    skip_sig: str,
    db_path: str,
    section: Dict[str, Any],
) -> None:
    try:
        core_conn.execute(
            "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
            (
                _FRONT_PAGE_PHOTO_DAILY_CACHE_KEY,
                json.dumps(
                    {
                        "date_et": today_et,
                        "skip_sig": skip_sig,
                        "db_path": db_path,
                        "section": section,
                    }
                ),
            ),
        )
        core_conn.commit()
    except Exception:
        pass


def _attach_face_counts(pconn: sqlite3.Connection, rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    if not rows:
        return []
    pids = [int(r["id"]) for r in rows]
    face_counts: Dict[int, int] = {}
    try:
        placeholders = ",".join("?" for _ in pids)
        frows = pconn.execute(
            f"SELECT photo_id, COUNT(*) AS cnt FROM photo_faces WHERE photo_id IN ({placeholders}) GROUP BY photo_id",
            pids,
        ).fetchall()
        for fr in frows:
            face_counts[int(fr["photo_id"])] = int(fr["cnt"] or 0)
    except Exception:
        pass
    out: List[Dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        item["face_count"] = face_counts.get(int(r["id"]), 0)
        out.append(item)
    return out


def _query_photos_section_from_db(
    *,
    db_file: Path,
    now_et: datetime,
    skipped_ids: set[int],
) -> Dict[str, Any]:
    section: Dict[str, Any] = {
        "enabled": True,
        "total_photos": 0,
        "on_this_day_count": 0,
        "featured": None,
    }
    pconn = None
    try:
        pconn = sqlite3.connect(str(db_file), timeout=3.0, check_same_thread=False)
        pconn.row_factory = sqlite3.Row
        pconn.execute("PRAGMA busy_timeout=2500")
        cnt_row = pconn.execute(
            "SELECT COUNT(*) AS cnt FROM photos WHERE trashed = 0 AND media_type = 'photo'"
        ).fetchone()
        total = int(cnt_row["cnt"] or 0) if cnt_row else 0
        section["total_photos"] = total
        if total <= 0:
            return section

        today_et = now_et.strftime("%Y-%m-%d")
        today_md = now_et.strftime("%m-%d")
        this_year = now_et.strftime("%Y")

        photo_cols = """
            p.id, p.filename, p.ext, p.folder_rel, p.captured_date, p.location_label,
            p.ai_caption, p.ai_scene, p.ai_tags_json, p.ocr_text, p.palette_json,
            p.favorite, p.rating, p.flag, p.sharpness, p.width, p.height,
            p.camera_make, p.camera_model, p.thumb_version
        """

        otd_raw = pconn.execute(
            f"""
            SELECT {photo_cols}
            FROM photos p
            WHERE p.trashed = 0 AND p.media_type = 'photo'
              AND COALESCE(p.flag, 'unflagged') != 'reject'
              AND p.month_day = ?
              AND substr(p.captured_date, 1, 4) < ?
            ORDER BY p.favorite DESC,
                     (CASE WHEN p.flag = 'pick' THEN 1 ELSE 0 END) DESC,
                     p.rating DESC,
                     p.sharpness DESC,
                     p.captured_date DESC,
                     p.id DESC
            LIMIT 30
            """,
            (today_md, this_year),
        ).fetchall()
        otd_rows = _attach_face_counts(pconn, otd_raw)

        eligible_otd: List[Tuple[float, str, int, Dict[str, Any]]] = []
        for r in otd_rows:
            pid_r = int(r["id"])
            if pid_r in skipped_ids:
                continue
            ok, sc = _evaluate_front_page_photo(r)  # type: ignore[arg-type]
            if ok:
                eligible_otd.append((sc, str(r["captured_date"] or ""), pid_r, r))
        eligible_otd.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        section["on_this_day_count"] = len(eligible_otd)

        picked: Optional[Dict[str, Any]] = None
        mode = "featured"
        years_ago: Optional[int] = None
        if eligible_otd:
            picked = eligible_otd[0][3]
            mode = "on_this_day"
            try:
                years_ago = max(1, now_et.year - int(str(picked["captured_date"] or "")[:4]))
            except Exception:
                years_ago = None
        else:
            pool_raw = pconn.execute(
                f"""
                SELECT {photo_cols}
                FROM photos p
                WHERE p.trashed = 0 AND p.media_type = 'photo'
                  AND COALESCE(p.flag, 'unflagged') != 'reject'
                ORDER BY p.favorite DESC,
                         (CASE WHEN p.flag = 'pick' THEN 1 ELSE 0 END) DESC,
                         p.rating DESC,
                         p.sharpness DESC,
                         p.captured_at DESC,
                         p.id DESC
                LIMIT 120
                """
            ).fetchall()
            pool_rows = _attach_face_counts(pconn, pool_raw)
            eligible_pool: List[Tuple[float, int, Dict[str, Any]]] = []
            for r in pool_rows:
                pid_r = int(r["id"])
                if pid_r in skipped_ids:
                    continue
                ok, sc = _evaluate_front_page_photo(r)  # type: ignore[arg-type]
                if ok:
                    eligible_pool.append((sc, pid_r, r))
            eligible_pool.sort(key=lambda item: (item[0], item[1]), reverse=True)
            top_pool = eligible_pool[:40]
            if top_pool:
                seed_str = f"{today_et}:{len(skipped_ids)}"
                idx = int(hashlib.sha256(seed_str.encode("utf-8")).hexdigest()[:8], 16) % len(top_pool)
                picked = top_pool[idx][2]

        if picked is not None:
            pid = int(picked["id"])
            tv = int(picked["thumb_version"] or 1)
            section["featured"] = {
                "id": pid,
                "mode": mode,
                "years_ago": years_ago,
                "filename": str(picked["filename"] or ""),
                "captured_date": str(picked["captured_date"] or ""),
                "location_label": str(picked["location_label"] or ""),
                "ai_caption": str(picked["ai_caption"] or ""),
                "favorite": bool(picked["favorite"]),
                "thumb_url": f"/api/photos/items/{pid}/thumb?size=lg&v={tv}",
            }
    except Exception:
        pass
    finally:
        if pconn is not None:
            pconn.close()

    return section


def _build_photos_section(
    core_conn: sqlite3.Connection,
    now_et: datetime,
    *,
    enabled: bool,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    section: Dict[str, Any] = {
        "enabled": enabled,
        "total_photos": 0,
        "on_this_day_count": 0,
        "featured": None,
    }
    if not enabled:
        return section

    db_file = _resolve_photos_db_file(core_conn)
    if db_file is None:
        return section

    today_et = now_et.strftime("%Y-%m-%d")
    skipped_list = _get_daily_skipped_photo_ids(core_conn, today_et)
    skip_sig = ",".join(str(x) for x in skipped_list)
    db_path_str = str(db_file)

    if not force_refresh:
        cached = _load_daily_photo_cache(
            core_conn,
            today_et=today_et,
            skip_sig=skip_sig,
            db_path=db_path_str,
        )
        if cached is not None:
            return cached

    section = _query_photos_section_from_db(
        db_file=db_file,
        now_et=now_et,
        skipped_ids=set(skipped_list),
    )
    if section.get("featured") is not None:
        _save_daily_photo_cache(
            core_conn,
            today_et=today_et,
            skip_sig=skip_sig,
            db_path=db_path_str,
            section=section,
        )
    return section


def act_on_daily_briefing_photo(
    core_conn: sqlite3.Connection,
    *,
    photo_id: int,
    action: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Skip a photo for today or permanently reject it in Darkroom, returning the updated photos section."""
    clean_action = str(action or "").strip().lower()
    if clean_action not in {"skip", "reject"}:
        raise ValueError("action must be 'skip' or 'reject'.")
    pid = int(photo_id)
    if pid <= 0:
        raise ValueError("photo_id must be a positive integer.")

    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_et = _eastern_now(now_dt)
    today_et = now_et.strftime("%Y-%m-%d")

    _record_daily_skipped_photo_id(core_conn, today_et, pid)

    if clean_action == "reject":
        db_file = _resolve_photos_db_file(core_conn)
        if db_file is not None and db_file.exists():
            pconn = get_connection(db_file)
            try:
                pconn.execute(
                    "UPDATE photos SET flag = 'reject', updated_at = ? WHERE id = ?",
                    (now_dt.isoformat(), pid),
                )
                pconn.commit()
            finally:
                pconn.close()

    res = _build_photos_section(core_conn, now_et, enabled=True, force_refresh=True)
    invalidate_daily_briefing_cache()
    return res


_DAILY_PUZZLE_META: List[Tuple[str, str, str]] = [
    ("wordle", "Wordle", "#/games/wordle"),
    ("connections", "Connections", "#/games/connections"),
    ("crossword", "Crossword", "#/games/crossword"),
    ("sudoku", "Sudoku", "#/games/sudoku"),
    ("spectrum", "Spectrum", "#/games/spectrum"),
    ("wordhunt", "Word Hunt", "#/games/wordhunt"),
]


def _build_games_section(now_et: datetime, *, enabled: bool) -> Dict[str, Any]:
    today_date = now_et.date()
    today_str = today_date.strftime("%Y-%m-%d")
    section: Dict[str, Any] = {
        "enabled": enabled,
        "total_games": 0,
        "daily_streak": 0,
        "played_today": [],
        "recent_game": None,
        "daily_puzzles": [
            {"id": gid, "label": glabel, "hash": ghash, "played_today": False}
            for gid, glabel, ghash in _DAILY_PUZZLE_META
        ],
    }
    if not enabled:
        return section

    gconn = None
    try:
        from ..apps.games import db as games_db

        if not games_db.GAMES_DB_PATH.exists():
            return section
        gconn = get_connection(games_db.GAMES_DB_PATH)
        cnt_row = gconn.execute("SELECT COUNT(*) AS cnt FROM game_history").fetchone()
        section["total_games"] = int(cnt_row["cnt"] or 0) if cnt_row else 0

        rows = gconn.execute(
            """
            SELECT game_type, outcome, title, completed_at
            FROM game_history
            ORDER BY id DESC
            LIMIT 250
            """
        ).fetchall()
        if rows:
            first = rows[0]
            section["recent_game"] = {
                "game_type": str(first["game_type"] or ""),
                "title": str(first["title"] or ""),
                "outcome": str(first["outcome"] or ""),
                "completed_at": str(first["completed_at"] or ""),
            }

        active_dates: set[date] = set()
        played_today_set: set[str] = set()
        for r in rows:
            raw_ts = str(r["completed_at"] or "").strip()
            if not raw_ts:
                continue
            try:
                dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                d_et = dt.astimezone(_ET_TZ).date()
                active_dates.add(d_et)
                if d_et.strftime("%Y-%m-%d") == today_str:
                    played_today_set.add(str(r["game_type"] or "").strip().lower())
            except Exception:
                continue

        streak = 0
        cursor_day: Optional[date] = None
        if today_date in active_dates:
            cursor_day = today_date
        elif (today_date - timedelta(days=1)) in active_dates:
            cursor_day = today_date - timedelta(days=1)
        while cursor_day is not None and cursor_day in active_dates:
            streak += 1
            cursor_day = cursor_day - timedelta(days=1)

        section["daily_streak"] = streak
        section["played_today"] = sorted(played_today_set)
        section["daily_puzzles"] = [
            {
                "id": gid,
                "label": glabel,
                "hash": ghash,
                "played_today": gid in played_today_set,
            }
            for gid, glabel, ghash in _DAILY_PUZZLE_META
        ]
    except Exception:
        pass
    finally:
        if gconn is not None:
            gconn.close()

    return section


_ALLOWED_TTS_VOICES = {
    "charon": "Charon",
    "kore": "Kore",
    "puck": "Puck",
    "fenrir": "Fenrir",
    "aoede": "Aoede",
    "orus": "Orus",
}
_MAX_BRIEFING_AUDIO_ENTRIES = 4
_BRIEFING_AUDIO_CACHE: Dict[Tuple[str, str, str, str], Tuple[bytes, str]] = {}


def _normalize_tts_voice(voice: Optional[str]) -> str:
    clean = (voice or "Charon").strip().lower()
    if clean in _ALLOWED_TTS_VOICES:
        return _ALLOWED_TTS_VOICES[clean]
    raise ValueError(f"Unsupported voice '{voice}'. Choose one of: {', '.join(_ALLOWED_TTS_VOICES.values())}.")


def build_briefing_spoken_script(payload: Dict[str, Any]) -> str:
    """Build a natural, punctuation-clean broadcast script grounded strictly in the briefing payload."""
    meta = payload.get("meta") or {}
    greeting = str(meta.get("greeting") or "Good morning")
    date_label = str(meta.get("date_label") or "today")
    parts: List[str] = [f"{greeting}. Here is The Credenza Chronicle for {date_label}."]

    editorial = payload.get("editorial")
    if isinstance(editorial, dict) and str(editorial.get("body") or "").strip():
        headline = str(editorial.get("headline") or "").strip()
        deck = str(editorial.get("deck") or "").strip()
        body = str(editorial.get("body") or "").strip()
        if headline:
            parts.append(f"Lead story: {headline}.")
        if deck:
            parts.append(deck if deck.endswith((".", "!", "?")) else f"{deck}.")
        parts.append(body)
        return "\n\n".join(parts)

    alpha = payload.get("alpha") or {}
    if alpha.get("locked"):
        parts.append("Alpha portfolio figures are currently locked for privacy.")
    elif alpha.get("enabled"):
        port = alpha.get("portfolio") or {}
        if port.get("holding_count"):
            pnl = float(port.get("day_pnl") or 0.0)
            sign = "up" if pnl >= 0 else "down"
            parts.append(
                f"In Alpha markets, regime is {alpha.get('regime') or 'steady'}. "
                f"Your portfolio stands at ${float(port.get('total_value') or 0):,.0f}, "
                f"{sign} ${abs(pnl):,.0f} on the day."
            )
        pb = alpha.get("prebuy") or {}
        if int(pb.get("in_buy_zone_count") or 0) > 0:
            syms = ", ".join(str(it.get("symbol") or "") for it in (pb.get("in_buy_zone") or [])[:3] if it.get("symbol"))
            if syms:
                parts.append(f"Antechamber strike triggers are active for {syms}.")

    bc = payload.get("briefcase") or {}
    if bc.get("enabled"):
        gb = bc.get("global_brief") or {}
        deltas = bc.get("theater_deltas") or []
        if gb.get("headline"):
            parts.append(f"From the Situation Room: {gb['headline']}.")
        elif deltas:
            top = deltas[0]
            parts.append(
                f"Top Briefcase watch is {str(top.get('theater') or '').replace('_', ' ')}, "
                f"at escalation score {top.get('escalation_score')} out of 100."
            )

    chef = payload.get("chef") or {}
    if chef.get("enabled"):
        meals = chef.get("today_meals") or []
        hopper_items = chef.get("hopper_active") or []
        exp = chef.get("expiring_pantry") or []
        if meals:
            parts.append(f"Tonight in the kitchen: {meals[0].get('title')}.")
        elif hopper_items:
            h_names = ", ".join(str(h.get("title") or "") for h in hopper_items[:3] if h.get("title"))
            if h_names:
                parts.append(f"In your Dinner Hopper: {h_names}.")
        if exp:
            names = ", ".join(str(e.get("name") or "") for e in exp[:3] if e.get("name"))
            parts.append(f"Use soon from the fridge: {names}.")

    for _plugin in discover_app_plugins():
        if _plugin.briefing_key and _plugin.format_briefing_spoken is not None:
            _spoken_line = _plugin.format_briefing_spoken(payload.get(_plugin.briefing_key) or {})
            if _spoken_line:
                parts.append(_spoken_line)

    wr = payload.get("watchroom") or {}
    if wr.get("enabled"):
        live = wr.get("live_games") or []
        up = wr.get("upcoming_games") or []
        if live:
            parts.append(f"Live in sports right now: {live[0].get('name')}.")
        elif up:
            parts.append(f"Upcoming on the slate: {up[0].get('name')}.")

    games = payload.get("games") or {}
    if games.get("enabled") and int(games.get("daily_streak") or 0) > 0:
        parts.append(f"In Parlor, your daily puzzle streak is {int(games['daily_streak'])} days.")

    trips = payload.get("trips") or {}
    upcoming_trips = trips.get("upcoming") or []
    if trips.get("enabled") and upcoming_trips:
        t0 = upcoming_trips[0]
        parts.append(
            f"Looking ahead on Wayfinder, {t0.get('name')} to {t0.get('destination_city')} "
            f"starts in {int(t0.get('days_until') or 0)} days."
        )

    return " ".join(parts)


def synthesize_daily_briefing_audio(
    core_conn: sqlite3.Connection,
    *,
    alpha_unlocked: bool,
    voice: str = "Charon",
    force: bool = False,
    include_live_sports: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Synthesize (or return cached) WAV spoken audio for The Credenza Chronicle."""
    from . import llm as core_llm

    norm_voice = _normalize_tts_voice(voice)
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    snapshot = build_daily_briefing(
        core_conn,
        alpha_unlocked=alpha_unlocked,
        include_live_sports=include_live_sports,
        now_utc=now_dt,
    )
    date_et = str(snapshot["meta"]["date_et"])
    script = build_briefing_spoken_script(snapshot)
    script_hash = hashlib.sha256(script.encode("utf-8")).hexdigest()[:16]
    lock_scope = "unlocked" if alpha_unlocked else "locked"
    cache_key = (date_et, lock_scope, norm_voice, script_hash)

    if not force:
        cached = _BRIEFING_AUDIO_CACHE.get(cache_key)
        if cached is not None:
            wav_bytes, model_used = cached
            return {
                "wav_bytes": wav_bytes,
                "model": model_used,
                "voice": norm_voice,
                "cached": True,
                "script": script,
                "date_et": date_et,
                "alpha_locked": not alpha_unlocked,
            }

    wav_bytes, model_used = core_llm.call_gemini_tts_wav(
        core_conn,
        script,
        voice=norm_voice,
        style="measured, warm morning news anchor tone",
    )
    stale_keys = [k for k in _BRIEFING_AUDIO_CACHE if k[0] != date_et]
    for k in stale_keys:
        _BRIEFING_AUDIO_CACHE.pop(k, None)
    while (
        len(_BRIEFING_AUDIO_CACHE) >= _MAX_BRIEFING_AUDIO_ENTRIES
        and cache_key not in _BRIEFING_AUDIO_CACHE
    ):
        _BRIEFING_AUDIO_CACHE.pop(next(iter(_BRIEFING_AUDIO_CACHE)), None)
    _BRIEFING_AUDIO_CACHE[cache_key] = (wav_bytes, str(model_used))
    return {
        "wav_bytes": wav_bytes,
        "model": str(model_used),
        "voice": norm_voice,
        "cached": False,
        "script": script,
        "date_et": date_et,
        "alpha_locked": not alpha_unlocked,
    }


def _editors_note_setting_key(alpha_unlocked: bool) -> str:
    return "front_page_editors_note_unlocked" if alpha_unlocked else "front_page_editors_note_locked"


def get_cached_editors_note(
    core_conn: sqlite3.Connection,
    *,
    date_et: str,
    alpha_unlocked: bool,
) -> Optional[Dict[str, Any]]:
    """Return today's cached Editor's Note matching date_et and alpha_unlocked state, or None."""
    try:
        key = _editors_note_setting_key(alpha_unlocked)
        row = core_conn.execute(
            "SELECT value FROM core_settings WHERE key = ? LIMIT 1",
            (key,),
        ).fetchone()
        if not row or not row["value"]:
            return None
        parsed = json.loads(row["value"])
        if not isinstance(parsed, dict) or str(parsed.get("date_et") or "") != date_et:
            return None
        return parsed
    except Exception:
        return None


def generate_editors_note(
    core_conn: sqlite3.Connection,
    *,
    alpha_unlocked: bool,
    force: bool = False,
    include_live_sports: bool = False,
    provider: str = "auto",
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate (or return cached) an editorial Managing Editor synthesis for The Credenza Chronicle."""
    from . import llm as core_llm

    prov = (provider or "auto").strip().lower()
    if prov not in {"auto", "local", "cloud"}:
        raise ValueError("Provider must be 'auto', 'local', or 'cloud'.")

    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_et = _eastern_now(now_dt)
    today_et = now_et.strftime("%Y-%m-%d")

    if not force:
        cached = get_cached_editors_note(core_conn, date_et=today_et, alpha_unlocked=alpha_unlocked)
        if cached is not None:
            return {**cached, "cached": True}

    snapshot = build_daily_briefing(
        core_conn,
        alpha_unlocked=alpha_unlocked,
        include_live_sports=include_live_sports,
        now_utc=now_dt,
    )

    brief_context = {
        "date_label": snapshot["meta"]["date_label"],
        "alpha": (
            {"locked": True}
            if snapshot["alpha"].get("locked")
            else {
                "regime": snapshot["alpha"].get("regime"),
                "tactical": snapshot["alpha"].get("tactical"),
                "portfolio": snapshot["alpha"].get("portfolio"),
                "playbook": snapshot["alpha"].get("playbook"),
                "macro": snapshot["alpha"].get("macro"),
                "prebuy_in_zone": (snapshot["alpha"].get("prebuy") or {}).get("in_buy_zone"),
            }
        ),
        "briefcase": {
            "global_brief": snapshot["briefcase"].get("global_brief"),
            "theater_deltas": snapshot["briefcase"].get("theater_deltas"),
            "top_headlines": snapshot["briefcase"].get("top_headlines"),
            "domestic_headline": snapshot["briefcase"].get("domestic_headline"),
        },
        "chef": {
            "today_meals": snapshot["chef"].get("today_meals"),
            "hopper_active": [h.get("title") for h in (snapshot["chef"].get("hopper_active") or [])[:5]],
            "expiring_pantry": snapshot["chef"].get("expiring_pantry"),
            "unchecked_groceries_count": snapshot["chef"].get("unchecked_groceries_count"),
        },
        **{
            _plugin.briefing_key: _plugin.format_briefing_editorial_ctx(snapshot.get(_plugin.briefing_key) or {})
            for _plugin in discover_app_plugins()
            if _plugin.briefing_key and _plugin.format_briefing_editorial_ctx is not None
        },
        "watchroom": {
            "live_games": snapshot["watchroom"].get("live_games"),
            "upcoming_games": snapshot["watchroom"].get("upcoming_games"),
            "queue_items": snapshot["watchroom"].get("queue_items"),
        },
        "trips": snapshot.get("trips"),
    }

    lock_rule = (
        "Alpha is PIN-LOCKED: do NOT mention portfolio balances, dollar PnL, or stock buy alerts; focus on intelligence, home, kitchen, sports, and schedule.\n"
        if not alpha_unlocked
        else ""
    )
    prompt = (
        "You are the Managing Editor of The Credenza Chronicle, a sharp WSJ / NYTimes-style daily personal briefing desk.\n"
        "Using ONLY facts directly grounded in the JSON snapshot below (never invent tickers, events, scores, or numbers), "
        "write a crisp executive front-page synthesis connecting markets, Playbook compliance, and Macro stance (if unlocked), world/Homeland dispatches, kitchen/pantry urgency, and tonight's slate.\n"
        f"{lock_rule}"
        'Respond strictly with JSON in this schema:\n'
        '{"headline": "<punchy 6-12 word broadsheet headline>", '
        '"deck": "<1-sentence subheadline>", '
        '"body": "<2 concise editorial paragraphs separated by \\n\\n>", '
        '"bullets": ["<short action or key point 1>", "<point 2>", "<point 3>"]}\n\n'
        f"Snapshot JSON:\n{json.dumps(brief_context)}"
    )

    cfg = get_core_settings(core_conn)
    local_enabled = bool(cfg.get("local_llm_enabled"))

    if prov == "local":
        parsed, model_used = core_llm.call_local_loaded_json(core_conn, prompt, temperature=0.25, timeout=60)
        provider_used = "local"
    elif prov == "cloud":
        parsed, model_used = core_llm.call_gemini_cloud_only_json(core_conn, prompt, temperature=0.25, timeout=45)
        provider_used = "cloud"
    else:
        if local_enabled:
            try:
                parsed, model_used = core_llm.call_local_loaded_json(core_conn, prompt, temperature=0.25, timeout=60)
                provider_used = "local"
            except Exception:
                parsed, model_used = core_llm.call_gemini_cloud_only_json(core_conn, prompt, temperature=0.25, timeout=45)
                provider_used = "cloud"
        else:
            parsed, model_used = core_llm.call_gemini_cloud_only_json(core_conn, prompt, temperature=0.25, timeout=45)
            provider_used = "cloud"

    if not isinstance(parsed, dict):
        parsed = {}
    headline = str(parsed.get("headline") or "").strip() or f"Credenza Daily Desk — {snapshot['meta']['date_label']}"
    deck = str(parsed.get("deck") or "").strip()
    body = str(parsed.get("body") or "").strip()
    raw_bullets = parsed.get("bullets") or []
    bullets = [str(b).strip() for b in raw_bullets if str(b).strip()][:4] if isinstance(raw_bullets, list) else []

    note: Dict[str, Any] = {
        "date_et": today_et,
        "headline": headline,
        "deck": deck,
        "body": body,
        "bullets": bullets,
        "generated_at": now_dt.isoformat(),
        "model": str(model_used or ""),
        "provider": provider_used,
        "alpha_locked": not alpha_unlocked,
    }
    key = _editors_note_setting_key(alpha_unlocked)
    core_conn.execute(
        "INSERT OR REPLACE INTO core_settings (key, value) VALUES (?, ?)",
        (key, json.dumps(note)),
    )
    core_conn.commit()
    invalidate_daily_briefing_cache()
    return {**note, "cached": False}


def _run_plugin_briefing_with_own_conn(plugin: Any, core_db_path: Path, enabled: bool) -> Dict[str, Any]:
    wconn = get_connection(core_db_path)
    try:
        return plugin.build_briefing_section(wconn, enabled)
    finally:
        wconn.close()


def build_daily_briefing(
    core_conn: sqlite3.Connection,
    *,
    alpha_unlocked: bool,
    include_live_sports: bool = False,
    force: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Assemble a fast, cache-first suite-wide Credenza Daily Briefing across all active apps."""
    now_dt = now_utc or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    now_et = _eastern_now(now_dt)
    today_et = now_et.strftime("%Y-%m-%d")

    core_db_path = _resolve_sqlite_file_path(core_conn)
    db_key = str(core_db_path) if core_db_path is not None else "memory"
    cache_key = (db_key, today_et, bool(alpha_unlocked), bool(include_live_sports))
    in_tests = os.environ.get("CREDENZA_TESTING") == "1"

    if not force and not in_tests and now_utc is None:
        with _BRIEFING_CACHE_LOCK:
            cached_entry = _BRIEFING_SNAPSHOT_CACHE.get(cache_key)
            if cached_entry is not None:
                cached_ts, cached_payload = cached_entry
                if (time.monotonic() - cached_ts) < _BRIEFING_SNAPSHOT_TTL_SEC:
                    return cached_payload

    core_cfg = get_core_settings(core_conn)
    enabled_apps = core_cfg.get("enabled_apps") or {}
    metis_cfg = get_metis_config(core_conn)
    telegram_ready = bool(
        metis_cfg.get("telegram_enabled")
        and str(metis_cfg.get("telegram_bot_token") or "").strip()
        and str(metis_cfg.get("telegram_allowed_chat_id") or "").strip()
    )

    # Pre-check Darkroom daily photo cache on the main thread so workers never touch core_conn.
    photos_enabled = bool(enabled_apps.get("photos", True))
    photos_cached: Optional[Dict[str, Any]] = None
    photos_db_file: Optional[Path] = None
    photos_skipped_list: List[int] = []
    photos_skip_sig = ""
    if photos_enabled:
        photos_db_file = _resolve_photos_db_file(core_conn)
        if photos_db_file is not None:
            photos_skipped_list = _get_daily_skipped_photo_ids(core_conn, today_et)
            photos_skip_sig = ",".join(str(x) for x in photos_skipped_list)
            if not force:
                photos_cached = _load_daily_photo_cache(
                    core_conn,
                    today_et=today_et,
                    skip_sig=photos_skip_sig,
                    db_path=str(photos_db_file),
                )

    plugins = [
        p
        for p in discover_app_plugins()
        if p.briefing_key and p.build_briefing_section is not None
    ]

    # Run independent separate-DB section builders concurrently while main thread queries core_conn.
    chef_sec: Optional[Dict[str, Any]] = None
    trips_sec: Optional[Dict[str, Any]] = None
    games_sec: Optional[Dict[str, Any]] = None
    photos_sec: Optional[Dict[str, Any]] = photos_cached
    plugin_secs: Dict[str, Any] = {}

    with ThreadPoolExecutor(max_workers=5) as pool:
        fut_chef = pool.submit(_build_chef_section, now_et, enabled=bool(enabled_apps.get("chef", True)))
        fut_trips = pool.submit(_build_trips_section, now_et, enabled=bool(enabled_apps.get("trips", True)))
        fut_games = pool.submit(_build_games_section, now_et, enabled=bool(enabled_apps.get("games", True)))

        fut_photos = None
        if photos_enabled and photos_sec is None:
            if photos_db_file is not None:
                fut_photos = pool.submit(
                    _query_photos_section_from_db,
                    db_file=photos_db_file,
                    now_et=now_et,
                    skipped_ids=set(photos_skipped_list),
                )
            else:
                photos_sec = {"enabled": True, "total_photos": 0, "on_this_day_count": 0, "featured": None}
        elif not photos_enabled:
            photos_sec = {"enabled": False, "total_photos": 0, "on_this_day_count": 0, "featured": None}

        plugin_futs: Dict[str, Any] = {}
        for _plugin in plugins:
            p_enabled = bool(enabled_apps.get(_plugin.app_id, True))
            if core_db_path is not None:
                plugin_futs[_plugin.briefing_key] = pool.submit(
                    _run_plugin_briefing_with_own_conn,
                    _plugin,
                    core_db_path,
                    p_enabled,
                )

        # Main-thread core_conn sections run in parallel with the worker pool above
        nudges_raw = list_nudges(core_conn, unread_only=True, limit=12)
        filtered_nudges: List[Dict[str, Any]] = []
        for n in nudges_raw:
            if not alpha_unlocked and str(n.get("category") or "").strip().lower() in ALPHA_LOCKED_NUDGE_CATEGORIES:
                continue
            filtered_nudges.append(n)
            if len(filtered_nudges) >= 6:
                break

        jobs_snap = get_jobs_status_snapshot(core_conn)
        jobs_list = list(jobs_snap.get("jobs") or [])
        running_jobs = [str(j.get("name") or j.get("id")) for j in jobs_list if j.get("running")]
        errored_jobs = [
            {"id": str(j.get("id")), "name": str(j.get("name") or j.get("id")), "error": str(j.get("last_error") or "")}
            for j in jobs_list
            if str(j.get("last_status") or "").lower() == "error"
        ]

        try:
            tasks_rollup = get_task_rollup_summary(core_conn, now_utc=now_dt)
        except Exception:
            tasks_rollup = {
                "open_count": 0,
                "overdue_count": 0,
                "due_today_count": 0,
                "upcoming_count": 0,
                "todo_count": 0,
                "pinned_today_count": 0,
                "pinned_today_items": [],
                "top_three_items": [],
                "overdue_items": [],
                "due_today_items": [],
                "upcoming_items": [],
                "todos": [],
            }

        alpha_sec = _build_alpha_section(
            core_conn,
            enabled=bool(enabled_apps.get("stocks", True)),
            alpha_unlocked=alpha_unlocked,
        )
        briefcase_sec = _build_briefcase_section(
            core_conn,
            enabled=bool(enabled_apps.get("sitroom", True)),
        )
        watchroom_sec = _build_watchroom_section(
            core_conn,
            enabled=bool(enabled_apps.get("watchroom", True)),
            include_live_sports=include_live_sports,
        )
        editorial_sec = get_cached_editors_note(
            core_conn,
            date_et=today_et,
            alpha_unlocked=alpha_unlocked,
        )
        great_reads_sec = get_cached_great_reads(
            core_conn,
            today_et=today_et,
            now_utc=now_dt,
        )

        # Fallback if core_conn is :memory: so plugin runs safely on main thread
        for _plugin in plugins:
            if _plugin.briefing_key not in plugin_futs:
                plugin_secs[_plugin.briefing_key] = _plugin.build_briefing_section(
                    core_conn,
                    bool(enabled_apps.get(_plugin.app_id, True)),
                )

        # Collect concurrent worker futures
        chef_sec = fut_chef.result()
        trips_sec = fut_trips.result()
        games_sec = fut_games.result()
        if fut_photos is not None:
            photos_sec = fut_photos.result()
            if photos_sec.get("featured") is not None and photos_db_file is not None:
                _save_daily_photo_cache(
                    core_conn,
                    today_et=today_et,
                    skip_sig=photos_skip_sig,
                    db_path=str(photos_db_file),
                    section=photos_sec,
                )
        for pkey, pfut in plugin_futs.items():
            plugin_secs[pkey] = pfut.result()

    payload: Dict[str, Any] = {
        "meta": {
            "generated_at": now_dt.isoformat(),
            "date_et": today_et,
            "date_label": now_et.strftime("%A, %B %d, %Y").replace(" 0", " "),
            "greeting": _greeting_for_hour(now_et.hour),
            "alpha_locked": not alpha_unlocked,
            "telegram_ready": telegram_ready,
        },
        "alpha": alpha_sec,
        "briefcase": briefcase_sec,
        "chef": chef_sec,
        "watchroom": watchroom_sec,
        **plugin_secs,
        "trips": trips_sec,
        "photos": photos_sec,
        "games": games_sec,
        "editorial": editorial_sec,
        "great_reads": great_reads_sec,
        "suite": {
            "nudges": filtered_nudges,
            "jobs": {
                "total_jobs": len(jobs_list),
                "enabled_jobs": sum(1 for j in jobs_list if j.get("enabled")),
                "running_jobs": running_jobs,
                "errored_jobs": errored_jobs,
                "batch_gpu_lane_paused": bool(jobs_snap.get("batch_gpu_lane_paused", False)),
            },
            "tasks": tasks_rollup,
        },
    }

    if not in_tests and now_utc is None:
        with _BRIEFING_CACHE_LOCK:
            if len(_BRIEFING_SNAPSHOT_CACHE) >= 8:
                _BRIEFING_SNAPSHOT_CACHE.clear()
            _BRIEFING_SNAPSHOT_CACHE[cache_key] = (time.monotonic(), payload)

    return payload


def format_daily_briefing_telegram(payload: Dict[str, Any]) -> str:
    """Format the suite-wide Daily Briefing into a concise Telegram-friendly digest."""
    meta = payload.get("meta") or {}
    lines: List[str] = [
        f"**Credenza Daily Briefing · {meta.get('date_label', 'Today')}**",
        "",
    ]

    alpha = payload.get("alpha") or {}
    if alpha.get("locked"):
        lines.append("**Alpha:** PIN-locked (portfolio & market balances omitted)")
    elif alpha.get("enabled"):
        port = alpha.get("portfolio") or {}
        pnl = float(port.get("day_pnl") or 0.0)
        regime = alpha.get("regime") or "Flat"
        pb_cnt = int((alpha.get("prebuy") or {}).get("in_buy_zone_count") or 0)
        lines.append(
            f"**Alpha ({regime}):** Portfolio ${float(port.get('total_value') or 0):,.0f} "
            f"(Day ${pnl:+,.0f}, Cash ${float(port.get('cash') or 0):,.0f}, {pb_cnt} in buy zone)"
        )

    bc = payload.get("briefcase") or {}
    if bc.get("enabled"):
        deltas = bc.get("theater_deltas") or []
        top_th = ", ".join(
            f"{d['theater']} {d['escalation_score']}/100 ({d['delta']:+d})"
            for d in deltas[:3]
        )
        gb = (bc.get("global_brief") or {}).get("headline") or ""
        bc_line = top_th or gb or f"{int(bc.get('watch_rules_count') or 0)} active watch rules"
        lines.append(f"**Briefcase:** {bc_line}")

    chef = payload.get("chef") or {}
    if chef.get("enabled"):
        meals = chef.get("today_meals") or []
        hopper_items = chef.get("hopper_active") or []
        if meals:
            meal_txt = ", ".join(m["title"] for m in meals[:3])
        elif hopper_items:
            meal_txt = f"Hopper ({len(hopper_items)}): " + ", ".join(
                str(h.get("title") or "") for h in hopper_items[:3] if h.get("title")
            )
        else:
            meal_txt = "No meal planned tonight"
        exp = chef.get("expiring_pantry") or []
        exp_txt = f" · Expiring soon ({len(exp)}): " + ", ".join(e["name"] for e in exp[:4]) if exp else ""
        lines.append(f"**Chef:** {meal_txt}{exp_txt}")

    for _plugin in discover_app_plugins():
        if _plugin.briefing_key and _plugin.format_briefing_telegram is not None:
            _tg_line = _plugin.format_briefing_telegram(payload.get(_plugin.briefing_key) or {})
            if _tg_line:
                lines.append(_tg_line)

    wr = payload.get("watchroom") or {}
    if wr.get("enabled"):
        games = (wr.get("live_games") or []) + (wr.get("upcoming_games") or [])
        q_items = wr.get("queue_items") or []
        g_txt = ", ".join(g["name"] for g in games[:2])
        q_txt = ", ".join(q["title"] for q in q_items[:3])
        bits = [b for b in (g_txt, f"Queue: {q_txt}" if q_txt else "") if b]
        if bits:
            lines.append(f"**WatchRoom:** {' | '.join(bits)}")

    tasks_sum = (payload.get("suite") or {}).get("tasks") or {}
    if int(tasks_sum.get("open_count") or 0) > 0:
        t_bits: List[str] = []
        if int(tasks_sum.get("overdue_count") or 0) > 0:
            t_bits.append(f"{int(tasks_sum['overdue_count'])} overdue")
        if int(tasks_sum.get("due_today_count") or 0) > 0:
            t_bits.append(f"{int(tasks_sum['due_today_count'])} due today")
        if int(tasks_sum.get("todo_count") or 0) > 0:
            t_bits.append(f"{int(tasks_sum['todo_count'])} open to-dos")
        if int(tasks_sum.get("pinned_today_count") or 0) > 0:
            t_bits.append(f"{int(tasks_sum['pinned_today_count'])} Top 3 pinned")
        top_titles = [
            str(it.get("title") or "")
            for it in (tasks_sum.get("top_three_items") or [])[:3]
            if it.get("title")
        ]
        if not top_titles:
            top_titles = [
                str(it.get("title") or "")
                for it in (tasks_sum.get("overdue_items") or [])[:2] + (tasks_sum.get("due_today_items") or [])[:2]
                if it.get("title")
            ]
        head_txt = "; ".join(t_bits) if t_bits else f"{int(tasks_sum['open_count'])} open"
        if top_titles:
            head_txt += " — " + ", ".join(top_titles[:3])
        lines.append(f"**Reminders & To-Dos:** {head_txt}")

    return "\n".join(lines).strip()
