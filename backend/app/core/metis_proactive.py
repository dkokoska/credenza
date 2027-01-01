from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional

from .metis_briefings import (
    _collect_holding_guardrails,
    _eastern_now,
    _is_watch_filler_title,
    check_and_notify_desk_timer_completion,
    check_and_notify_due_tasks,
    compose_executive_briefing,
)
from .metis_db import (
    add_nudge_if_new,
    count_nudges_matching,
    get_metis_config,
    has_recent_nudge_matching,
    is_in_quiet_hours,
)
from .metis_gmail import send_or_stage_gmail
from .metis_telegram import (
    format_nudge_bundle_for_telegram,
    format_nudge_for_telegram,
    select_telegram_nudges_with_mode,
    send_telegram_push,
)
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone


def _ma():
    mod = sys.modules.get("app.core.metis_agent")
    if mod is None:
        from . import metis_agent as mod  # type: ignore[no-redef]
    return mod


def _observed_date(d: date) -> date:
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + (n - 1) * 7)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        nxt = date(year + 1, 1, 1)
    else:
        nxt = date(year, month + 1, 1)
    last = nxt - timedelta(days=1)
    offset = (last.weekday() - weekday) % 7
    return last - timedelta(days=offset)


def _easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm (Meeus/Jones/Butcher) for Good Friday."""
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def _nyse_holidays(year: int) -> set[date]:
    hols = {
        _observed_date(date(year, 1, 1)),      # New Year's Day
        _nth_weekday(year, 1, 0, 3),           # MLK Day
        _nth_weekday(year, 2, 0, 3),           # Presidents' Day
        _easter_sunday(year) - timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),             # Memorial Day
        _observed_date(date(year, 6, 19)),     # Juneteenth
        _observed_date(date(year, 7, 4)),      # Independence Day
        _nth_weekday(year, 9, 0, 1),           # Labor Day
        _nth_weekday(year, 11, 3, 4),          # Thanksgiving
        _observed_date(date(year, 12, 25)),    # Christmas
    }
    # If next year's Jan 1 falls on Saturday, Dec 31 of `year` is observed
    nxt_ny = _observed_date(date(year + 1, 1, 1))
    if nxt_ny.year == year:
        hols.add(nxt_ny)
    return hols


def _is_us_market_day(d: date) -> bool:
    """Self-contained NYSE trading day check (no dependency on app.apps.stocks)."""
    if d.weekday() >= 5:
        return False
    return d not in _nyse_holidays(d.year)


def run_metis_proactive_pulse(
    conn: sqlite3.Connection,
    *,
    force_brief: bool = False,
    brief_type: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate deduplicated ET morning/close briefings, holding guardrails, Pre-Buy, tactical, and sports alerts."""
    cfg = get_metis_config(conn)
    if not cfg.get("enabled", True) and not force_brief:
        return {"created": 0, "skipped": "Metis disabled", "nudges": []}

    now_eff = now_utc or datetime.now(timezone.utc)
    if now_eff.tzinfo is None:
        now_eff = now_eff.replace(tzinfo=timezone.utc)
    et_now = _eastern_now(now_eff)

    quiet = is_in_quiet_hours(cfg, now_utc=now_eff)
    today_et = et_now.strftime("%Y-%m-%d")
    is_market_day = _is_us_market_day(et_now.date())
    created_nudges: List[Dict[str, Any]] = []

    # 0. Completed Desk Timer check (full suite only) + due reminders check
    if not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            check_and_notify_desk_timer_completion(conn)
        except Exception:
            pass
    try:
        check_and_notify_due_tasks(conn)
    except Exception:
        pass

    # Check due Decision Journal entries
    try:
        from .metis_db import list_due_decision_memories

        for dec in list_due_decision_memories(conn, limit=5):
            dedup_dec = f"decision_review:{dec['id']}:{dec.get('review_at') or today_et}"
            n_dec = add_nudge_if_new(
                conn,
                dedup_key=dedup_dec,
                category="decision_review",
                severity="info",
                title=f"Decision Check-In: {dec['title']}",
                body=f"Scheduled for {dec.get('review_at')}. {dec['content'][:300]}",
                action_hash="#/companion",
            )
            if n_dec:
                created_nudges.append(n_dec)
    except Exception:
        pass

    morning_hour = int(cfg.get("morning_brief_hour", 9))
    close_hour = int(cfg.get("close_wrap_hour", 17))
    req_btype = str(brief_type or "").strip().lower() if brief_type else ""

    # 1a. ET Morning Briefing (scheduled at morning_brief_hour ET, or on demand)
    run_morning = (force_brief and req_btype in ("", "morning")) or (
        not force_brief
        and cfg.get("proactive_morning_brief", True)
        and not quiet
        and et_now.hour >= morning_hour
    )
    if run_morning:
        dedup = f"morning_brief:{today_et}:{int(time.time())}" if force_brief else f"morning_brief:{today_et}"
        try:
            brief = compose_executive_briefing(conn, brief_type="morning", now_utc=now_eff)
            nudge = add_nudge_if_new(
                conn,
                dedup_key=dedup,
                category="morning_brief",
                severity="info",
                title=brief["title"],
                body=brief["body"],
                action_hash="#/sitroom/desk" if is_briefcase_standalone() else "#/markets",
            )
            if nudge:
                created_nudges.append(nudge)
                if cfg.get("proactive_email_morning_digest") and cfg.get("gmail_enabled") and cfg.get("gmail_address"):
                    try:
                        send_or_stage_gmail(
                            conn,
                            to_address=str(cfg["gmail_address"]),
                            subject=f"Metis Morning Brief ({today_et})",
                            body=brief["body"],
                            source_channel="proactive",
                        )
                    except Exception:
                        pass
        except Exception:
            pass

    # 1b-nooner. Daily 12:00 PM ET Broadcast ("The Nooner", 7 days/week)
    nooner_hour = int(cfg.get("nooner_hour", 12))
    run_nooner = (force_brief and req_btype == "nooner") or (
        not force_brief
        and cfg.get("proactive_nooner", True)
        and not quiet
        and et_now.hour >= nooner_hour
    )
    if run_nooner:
        dedup_n = f"nooner:{today_et}:{int(time.time())}" if force_brief else f"nooner:{today_et}"
        try:
            from .metis_nooner import (
                deliver_nooner_voice_to_telegram,
                generate_nooner_edition,
                get_nooner_edition,
            )

            already_today = get_nooner_edition(conn, today_et)
            if force_brief or not already_today:
                synth_audio = force_brief or (os.environ.get("CREDENZA_TESTING") != "1")
                edition = generate_nooner_edition(
                    conn,
                    force=force_brief,
                    deliver_telegram=False,
                    synthesize_audio=synth_audio,
                    now_utc=now_eff,
                )
                if edition and edition.get("title"):
                    nudge_n = add_nudge_if_new(
                        conn,
                        dedup_key=dedup_n,
                        category="nooner",
                        severity="info",
                        title=f"The Nooner is Ready · {edition['title']}",
                        body=str(edition.get("summary_md") or edition.get("headline") or "Your midday audio & slide broadcast is ready."),
                        action_hash="#/companion",
                    )
                    if nudge_n:
                        created_nudges.append(nudge_n)
                        if (
                            cfg.get("telegram_enabled")
                            and cfg.get("nooner_telegram_voice", True)
                            and edition.get("has_ogg")
                        ):
                            deliver_nooner_voice_to_telegram(conn, edition, silent=True)
        except Exception:
            pass

    # 1b-shows. Wave B Broadcast Shows (The Nightcap, Saturday Collector's Spin, Sunday Roundtable)
    if not force_brief and not quiet:
        nightcap_hour = int(cfg.get("nightcap_hour", 21))
        past_nightcap = (et_now.hour == nightcap_hour and et_now.minute >= 30) or (et_now.hour > nightcap_hour)
        if cfg.get("proactive_nightcap", True) and past_nightcap:
            try:
                from .metis_shows import generate_show_edition, get_show_edition

                if not get_show_edition(conn, "nightcap", today_et):
                    synth_audio = os.environ.get("CREDENZA_TESTING") != "1"
                    ed = generate_show_edition(
                        conn,
                        "nightcap",
                        force=False,
                        synthesize_audio=synth_audio,
                        deliver_telegram=False,
                        now_utc=now_eff,
                    )
                    if ed and ed.get("title"):
                        nudge_nc = add_nudge_if_new(
                            conn,
                            dedup_key=f"show_nightcap:{today_et}",
                            category="show_nightcap",
                            severity="info",
                            title=f"The Nightcap is Ready · {ed['title']}",
                            body=str(ed.get("headline") or "Calm fireside day recap & Stoic closer."),
                            action_hash="#/metis?tab=nooner&show=nightcap",
                        )
                        if nudge_nc:
                            created_nudges.append(nudge_nc)
            except Exception:
                pass

        if cfg.get("proactive_weekend_shows", True):
            wk_show = None
            if et_now.weekday() == 5 and et_now.hour >= 10:
                wk_show = ("collector", "Weekend Collector's Spin")
            elif et_now.weekday() == 6 and et_now.hour >= 11:
                wk_show = ("roundtable", "Sunday Roundtable")
            if wk_show:
                wk_id, wk_label = wk_show
                try:
                    from .metis_shows import generate_show_edition, get_show_edition

                    if not get_show_edition(conn, wk_id, today_et):
                        synth_audio = os.environ.get("CREDENZA_TESTING") != "1"
                        ed = generate_show_edition(
                            conn,
                            wk_id,
                            force=False,
                            synthesize_audio=synth_audio,
                            deliver_telegram=False,
                            now_utc=now_eff,
                        )
                        if ed and ed.get("title"):
                            nudge_wk = add_nudge_if_new(
                                conn,
                                dedup_key=f"show_{wk_id}:{today_et}",
                                category=f"show_{wk_id}",
                                severity="info",
                                title=f"{wk_label} is Ready · {ed['title']}",
                                body=str(ed.get("headline") or "Your weekend broadcast is ready."),
                                action_hash=f"#/metis?tab=nooner&show={wk_id}",
                            )
                            if nudge_wk:
                                created_nudges.append(nudge_wk)
                except Exception:
                    pass

    # 1b. Weekday After-Close Day Wrap (fires at close_wrap_hour ET; 16 waits until 16:10)
    close_min_gate = 10 if close_hour == 16 else 0
    past_close_time = (et_now.hour > close_hour) or (et_now.hour == close_hour and et_now.minute >= close_min_gate)
    run_day_wrap = (force_brief and req_btype in ("day_wrap", "close", "eod")) or (
        not force_brief
        and cfg.get("proactive_close_wrap", True)
        and not quiet
        and is_market_day
        and past_close_time
    )
    if run_day_wrap:
        dedup_w = f"day_wrap:{today_et}:{int(time.time())}" if force_brief else f"day_wrap:{today_et}"
        try:
            wrap = compose_executive_briefing(conn, brief_type="day_wrap", now_utc=now_eff)
            nudge = add_nudge_if_new(
                conn,
                dedup_key=dedup_w,
                category="day_wrap",
                severity="info",
                title=wrap["title"],
                body=wrap["body"],
                action_hash="#/sitroom/desk" if is_briefcase_standalone() else "#/portfolio",
            )
            if nudge:
                created_nudges.append(nudge)
        except Exception:
            pass

    # 1c. Portfolio Holding Guardrail Nudges (market days only)
    if not is_briefcase_standalone() and is_market_day and cfg.get("proactive_holding_alerts", True) and not quiet and not (force_brief and req_btype):
        try:
            for fl in _collect_holding_guardrails(conn)[:5]:
                sym = str(fl["symbol"]).upper()
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"hold_{fl['kind']}:{sym}:{today_et}",
                    category="holding_guard",
                    severity=str(fl.get("severity") or "high"),
                    title=fl["title"],
                    body=fl["body"],
                    action_hash=f"#/stock/{sym}",
                )
                if nudge:
                    created_nudges.append(nudge)
        except Exception:
            pass

    # 2. Pre-Buy Zone Nudges (market days only, quiet-hours gated, 24h cross-dedup, grouped near-entry)
    if not is_briefcase_standalone() and is_market_day and cfg.get("proactive_prebuy_alerts", True) and not quiet and not (force_brief and req_btype):
        try:
            from ..apps.stocks.prebuy import get_prebuy_summary
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                pb = get_prebuy_summary(aconn, include_extended=False)
            in_zone = [it for it in (pb.get("items") or []) if it.get("in_buy_zone")]
            for it in in_zone[:5]:
                sym = str(it["symbol"]).upper()
                if (
                    has_recent_nudge_matching(conn, f"prebuy:%{sym}%", hours=24, now_utc=now_eff)
                    or has_recent_nudge_matching(conn, f"prebuy_near:%{sym}%", hours=24, now_utc=now_eff)
                ):
                    continue
                pt_sum = str(it.get("model_pt_summary") or "").strip()
                pt_suffix = f" {pt_sum}." if pt_sum else ""
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"prebuy:{sym}:{today_et}",
                    category="prebuy",
                    severity="high",
                    title=f"Pre-Buy Zone Trigger: {sym}",
                    body=f"{sym} is at ${float(it.get('price') or 0):.2f} vs entry target ${float(it.get('target_entry') or 0):.2f}.{pt_suffix}",
                    action_hash="#/prebuy",
                )
                if nudge:
                    created_nudges.append(nudge)

            near_zone = [
                it for it in (pb.get("items") or []) if it.get("near_buy_zone") and not it.get("in_buy_zone")
            ]
            eligible_near: List[Dict[str, Any]] = []
            for it in near_zone[:6]:
                sym = str(it["symbol"]).upper()
                if (
                    has_recent_nudge_matching(conn, f"prebuy_near:%{sym}%", hours=24, now_utc=now_eff)
                    or has_recent_nudge_matching(conn, f"prebuy:%{sym}%", hours=24, now_utc=now_eff)
                ):
                    continue
                eligible_near.append(it)

            if len(eligible_near) == 1:
                it = eligible_near[0]
                sym = str(it["symbol"]).upper()
                gap_v = float(it.get("pct_to_entry") or 0.0)
                pt_sum = str(it.get("model_pt_summary") or "").strip()
                pt_suffix = f" {pt_sum}." if pt_sum else ""
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"prebuy_near:{sym}:{today_et}",
                    category="prebuy",
                    severity="medium",
                    title=f"Pre-Buy Near Entry: {sym} (+{gap_v:.1f}%)",
                    body=f"{sym} is ${float(it.get('price') or 0):.2f}, within +{gap_v:.1f}% of your ${float(it.get('target_entry') or 0):.2f} target entry.{pt_suffix}",
                    action_hash="#/prebuy",
                )
                if nudge:
                    created_nudges.append(nudge)
            elif len(eligible_near) >= 2:
                syms = [str(it["symbol"]).upper() for it in eligible_near]
                lines = [
                    f"• {str(it['symbol']).upper()} ${float(it.get('price') or 0):.2f} vs ${float(it.get('target_entry') or 0):.2f} (+{float(it.get('pct_to_entry') or 0.0):.1f}%)"
                    for it in eligible_near
                ]
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"prebuy_near:{','.join(syms)}:{today_et}",
                    category="prebuy",
                    severity="medium",
                    title=f"Pre-Buy Near Entry ({len(eligible_near)}): {', '.join(syms[:4])}",
                    body="\n".join(lines),
                    action_hash="#/prebuy",
                )
                if nudge:
                    created_nudges.append(nudge)
        except Exception:
            pass

    # 2b. 2-5D Tactical Market Extreme & Stabilized Bargain Radar Nudges (market days only)
    if not is_briefcase_standalone() and is_market_day and cfg.get("proactive_prebuy_alerts", True) and not quiet and not (force_brief and req_btype):
        try:
            from ..apps.stocks.markets import get_cached_markets_state
            from ..apps.stocks.tactical import compute_tactical_horizon, scan_bargain_radar

            ov, frames = get_cached_markets_state()
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                outlook = compute_tactical_horizon(aconn, frames=frames, overview=ov)
            t_score = int(outlook.get("composite_score") or 0)
            if abs(t_score) >= 45:
                regime_name = str(outlook.get("regime") or "Tactical Shift")
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"tactical_2_5d:{regime_name}:{today_et}",
                    category="tactical_market",
                    severity="high" if t_score <= -45 else "info",
                    title=f"2-5D Tactical Outlook: {regime_name} ({t_score:+d})",
                    body=f"{outlook.get('headline', '')} Posture: {outlook.get('tranche_label', '')}".strip(),
                    action_hash="#/markets",
                )
                if nudge:
                    created_nudges.append(nudge)

            with alpha_conn_for(conn) as aconn:
                radar = scan_bargain_radar(aconn, tactical_outlook=outlook, limit=8)
            stabilized_top = [
                b for b in radar.get("bargains", [])
                if b.get("knife_status") == "stabilized" and int(b.get("bargain_score") or 0) >= 68
            ]
            for b in stabilized_top[:2]:
                sym = str(b["symbol"]).upper()
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"bargain_radar:{sym}:{today_et}",
                    category="bargain_radar",
                    severity="info",
                    title=f"Bargain Radar (Stabilized): {sym} · {b['bargain_score']}/100",
                    body=f"{sym} @ ${b['price']:.2f} ({b.get('recommended_tranche_label', 'Deploy')}): {b.get('summary', '')}",
                    action_hash=f"#/stock/{sym}",
                )
                if nudge:
                    created_nudges.append(nudge)
        except Exception:
            pass

    # 3. My Teams Live Game Nudges
    if not is_alpha_standalone() and not is_briefcase_standalone() and cfg.get("proactive_sports_alerts", True) and not quiet and not (force_brief and req_btype):
        try:
            from ..apps.watchroom.sports import get_my_teams_slate

            slate = get_my_teams_slate(conn, days_ahead=2, force=False)
            for ev in (slate.get("live_games") or [])[:4]:
                eid = str(ev.get("id") or "")
                if not eid:
                    continue
                nudge = add_nudge_if_new(
                    conn,
                    dedup_key=f"sports_live:{eid}",
                    category="sports_live",
                    severity="info",
                    title=f"Live Game: {ev.get('short_name') or ev.get('name') or eid}",
                    body=f"{ev.get('league', '').upper()} — {ev.get('status_detail') or 'Live now'}",
                    action_hash="#/watchroom/sports",
                )
                if nudge:
                    created_nudges.append(nudge)
        except Exception:
            pass

    # 4. Chef Proactive Kitchen Prep / Thaw Reminders
    if not is_alpha_standalone() and not is_briefcase_standalone() and not (force_brief and req_btype):
        try:
            from ..apps.chef.db import get_chef_connection, init_chef_db, list_meal_plan
            from ..apps.chef.search_engine import build_zero_waste_week_plan

            init_chef_db()
            cconn = get_chef_connection()
            try:
                now_mins = et_now.hour * 60 + et_now.minute
                for entry in list_meal_plan(cconn, start_date=today_et, end_date=today_et):
                    r_time = str(entry.get("prep_reminder_time") or "").strip()
                    r_text = str(entry.get("prep_reminder_text") or "").strip()
                    if not r_time or not r_text:
                        continue
                    m_hhmm = re.match(r"^(\d{1,2}):(\d{2})$", r_time)
                    if not m_hhmm:
                        continue
                    target_mins = int(m_hhmm.group(1)) * 60 + int(m_hhmm.group(2))
                    if not quiet and now_mins >= target_mins:
                        rec = entry.get("recipe")
                        meal_title = (rec["title"] if rec else entry.get("custom_title")) or "Tonight's Dinner"
                        nudge = add_nudge_if_new(
                            conn,
                            dedup_key=f"chef_prep:{entry['id']}:{today_et}",
                            category="chef_prep",
                            severity="high",
                            title=f"Kitchen Prep Reminder: {meal_title}",
                            body=f"{r_time} ET — {r_text}",
                            action_hash="#/chef/plan",
                        )
                        if nudge:
                            created_nudges.append(nudge)

                if not quiet and et_now.weekday() == 6 and 8 <= et_now.hour < 12:
                    next_monday = (et_now.date() + timedelta(days=1)).isoformat()
                    next_friday = (et_now.date() + timedelta(days=5)).isoformat()
                    upcoming = list_meal_plan(cconn, start_date=next_monday, end_date=next_friday)
                    if not upcoming:
                        zw = build_zero_waste_week_plan(cconn, start_date=next_monday, days=5)
                        if zw["entries"]:
                            titles_preview = ", ".join(
                                (e["recipe"]["title"] if e.get("recipe") else e["custom_title"])
                                for e in zw["entries"][:3]
                            )
                            nudge = add_nudge_if_new(
                                conn,
                                dedup_key=f"chef_sunday_menu:{next_monday}",
                                category="chef_prep",
                                severity="normal",
                                title="Sunday Zero-Waste Dinner Menu Ready",
                                body=f"{zw['savings_summary']} Picks include {titles_preview}. Open Meal Plan to review & sync groceries.",
                                action_hash="#/chef/plan",
                            )
                            if nudge:
                                created_nudges.append(nudge)
            finally:
                cconn.close()
        except Exception:
            pass

    # 5. Briefcase Geopolitical Watch, Confirmed Escalation, Odds Shock & Convergence Nudges
    flash_mode = str(cfg.get("quiet_hours_flash_mode") or "silent").strip().lower()
    allow_sitroom_flash = (not quiet) or (flash_mode != "block")
    if not is_alpha_standalone() and not (force_brief and req_btype) and allow_sitroom_flash:
        try:
            from ..apps.sitroom.crosscheck import (
                build_theater_crosscheck,
                load_cached_crosscheck_bundle,
                load_cached_rss_articles,
            )
            from ..apps.sitroom.intel import get_theater_summaries
            from ..apps.sitroom.theaters import get_regional_theater_ids, get_theater_map
            from ..apps.sitroom.watches import evaluate_watch_alerts

            cached_arts = load_cached_rss_articles(conn)
            if cached_arts:
                watch_hits = list((evaluate_watch_alerts(conn, cached_arts) or {}).get("matches") or [])
                crit_hits = []
                for m in watch_hits:
                    if str(m.get("severity") or "").lower() != "critical":
                        continue
                    title_txt = str(m.get("title") or "")
                    if _is_watch_filler_title(title_txt):
                        continue
                    kw = str(m.get("keyword") or "").strip()
                    if kw and not re.search(rf"\b{re.escape(kw)}\b", title_txt, re.IGNORECASE):
                        continue
                    crit_hits.append(m)
                if count_nudges_matching(conn, f"sitroom_watch:{today_et}:%", category="sitroom_watch") < 2:
                    for top_hit in crit_hits:
                        rule_id = top_hit["rule_id"]
                        if has_recent_nudge_matching(conn, f"sitroom_watch:%:{rule_id}:%", hours=12, now_utc=now_eff):
                            continue
                        nudge = add_nudge_if_new(
                            conn,
                            dedup_key=f"sitroom_watch:{today_et}:{rule_id}:{top_hit['article_id']}",
                            category="sitroom_watch",
                            severity="high",
                            title=f"Briefcase Watch \"{top_hit['keyword']}\": Critical",
                            body=f"{top_hit.get('publisher', 'OSINT')} — {top_hit.get('title', '')}",
                            action_hash="#/sitroom/news",
                        )
                        if nudge:
                            created_nudges.append(nudge)
                        break

                cached_ext = load_cached_crosscheck_bundle(conn)
                if cached_ext is not None:
                    tmap = get_theater_map(conn)
                    regional_set = set(get_regional_theater_ids(conn))
                    for s in get_theater_summaries(conn, force=False):
                        tid = s["id"]
                        if tid not in regional_set:
                            continue
                        cc = build_theater_crosscheck(conn, tid, s, tmap.get(tid, {}), cached_ext)
                        if cc.get("verdict") == "CONFIRMED_HIGH":
                            nudge = add_nudge_if_new(
                                conn,
                                dedup_key=f"sitroom_confirmed:{tid}:{today_et}",
                                category="sitroom_flashpoint",
                                severity="high",
                                title=f"Briefcase Confirmed Escalation: {s['name']}",
                                body=f"Calibrated Threat {cc['calibrated_score']}/100 (Media {cc['media_score']}/100) corroborated across external sources.",
                                action_hash=f"#/sitroom/theaters?theater={tid}",
                            )
                            if nudge:
                                created_nudges.append(nudge)
                            break

            # 5c. Verified State-Matched Homeland Emergencies (max 2/day, 24h cooldown per cluster)
            try:
                from ..apps.sitroom.domestic_intel import (
                    collect_domestic_wire_alerts,
                    get_local_safety_watch_config,
                )

                lcfg = get_local_safety_watch_config(conn)
                st_code = str(lcfg.get("state_code") or "").strip().upper()
                if st_code or (lcfg.get("locations") or []):
                    wb = collect_domestic_wire_alerts(
                        conn,
                        state_code=st_code,
                        locations=list(lcfg.get("locations") or []),
                    )
                    if count_nudges_matching(conn, f"sitroom_homeland:{today_et}:%", category="sitroom_homeland") < 2:
                        for alert_it in wb.get("items") or []:
                            if not alert_it.get("local_state_match"):
                                continue
                            is_infra = bool(alert_it.get("infra_emergency"))
                            sev_low = str(alert_it.get("severity") or "").lower()
                            if not (is_infra or sev_low in ("high", "critical")):
                                continue
                            sc = max(1, int(alert_it.get("source_count") or 1))
                            is_synth = bool(alert_it.get("auto_synthesized")) or str(alert_it.get("model_used") or "") not in ("", "cluster-preview")
                            if sc < 2 and not is_synth:
                                continue
                            ckey = str(alert_it.get("cluster_key") or "").strip()
                            if not ckey or has_recent_nudge_matching(conn, f"sitroom_homeland:%:{ckey}", hours=24, now_utc=now_eff):
                                continue
                            hl = str(alert_it.get("headline") or "Domestic Alert").strip()[:90]
                            body = str(alert_it.get("what_happened") or hl).strip()[:240]
                            lbl = f"Homeland Alert ({st_code}): {hl}" if st_code else f"Homeland Alert: {hl}"
                            nudge = add_nudge_if_new(
                                conn,
                                dedup_key=f"sitroom_homeland:{today_et}:{ckey}",
                                category="sitroom_homeland",
                                severity="high",
                                title=lbl,
                                body=body,
                                action_hash="#/sitroom/domestic",
                            )
                            if nudge:
                                created_nudges.append(nudge)
                            break
            except Exception:
                pass

            # 5b. Rapid Polymarket / Kalshi Geopolitical Odds-Shock Alerts
            try:
                from ..apps.sitroom.polymarket import detect_rapid_odds_shocks

                shocks = detect_rapid_odds_shocks(
                    conn,
                    min_delta_pts=10.0,
                    min_volume_24h=10000.0,
                    window_minutes=60,
                    now_utc=now_eff,
                )
                for shock in shocks[:2]:
                    if count_nudges_matching(conn, f"sitroom_odds:%:{today_et}", category="sitroom_odds_shock") >= 3:
                        break
                    mid = str(shock.get("market_id") or "")
                    if not mid or has_recent_nudge_matching(conn, f"sitroom_odds:{mid}:%", hours=24, now_utc=now_eff):
                        continue
                    th = str(shock.get("theater") or "global")
                    elapsed = shock.get("elapsed_min")
                    win_lbl = f"in {elapsed}m" if elapsed else "24h move"
                    vol_k = round(float(shock.get("volume_24h") or 0.0) / 1000.0)
                    action = (
                        f"#/sitroom/theaters?theater={th}"
                        if th != "global"
                        else "#/sitroom/desk?tab=threats"
                    )
                    nudge = add_nudge_if_new(
                        conn,
                        dedup_key=f"sitroom_odds:{mid}:{today_et}",
                        category="sitroom_odds_shock",
                        severity="high",
                        title=f"Odds Shock ({shock['delta_pts']:+.0f} pts): {shock['title'][:72]}",
                        body=(
                            f"{shock['source']}: {shock['prev_prob']:.0f}% → {shock['yes_prob']:.0f}% "
                            f"({win_lbl}, ~${vol_k}K 24h vol)."
                        ),
                        action_hash=action,
                    )
                    if nudge:
                        created_nudges.append(nudge)
            except Exception:
                pass

            # 5c. Cross-Stream Convergence Escalation Alerts (HIGH / CRITICAL)
            try:
                from ..apps.sitroom.convergence import compute_convergence_alerts

                conv = compute_convergence_alerts(conn, "global", update_baselines=False)
                for alert in conv.get("alerts") or []:
                    if str(alert.get("level") or "").upper() not in ("HIGH", "CRITICAL"):
                        continue
                    tid = str(alert.get("theater") or "")
                    if not tid or has_recent_nudge_matching(conn, f"sitroom_conv:{tid}:%", hours=6, now_utc=now_eff):
                        continue
                    sig_details = ", ".join(
                        f"{s['label']} {s['detail']}"
                        for s in (alert.get("signals") or [])[:4]
                    )
                    nudge = add_nudge_if_new(
                        conn,
                        dedup_key=f"sitroom_conv:{tid}:{today_et}:{et_now.hour // 6}",
                        category="sitroom_convergence",
                        severity="high",
                        title=f"Convergence ({alert['level']}): {alert['theater_name']}",
                        body=sig_details or str(alert.get("headline") or ""),
                        action_hash=f"#/sitroom/map?theater={tid}",
                    )
                    if nudge:
                        created_nudges.append(nudge)
            except Exception:
                pass
        except Exception:
            pass

    # 5b. AI Diffusion Regime Flip Alert (market days only, silently seeds first reading, 7d cooldown)
    if not is_briefcase_standalone() and _is_us_market_day(et_now):
        try:
            from ..apps.stocks.ai_diffusion import get_cached_ai_diffusion
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                diff_snap = get_cached_ai_diffusion(aconn)
            if diff_snap and diff_snap.get("regime"):
                cur_regime = str(diff_snap["regime"])
                cur_score = diff_snap.get("composite_score")
                prev_row = conn.execute(
                    "SELECT value FROM core_settings WHERE key = 'metis_last_ai_diffusion_regime' LIMIT 1"
                ).fetchone()
                prev_regime = str(prev_row[0] or "") if prev_row else ""
                if not prev_regime:
                    conn.execute(
                        "INSERT INTO core_settings (key, value) VALUES ('metis_last_ai_diffusion_regime', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (cur_regime,),
                    )
                    conn.commit()
                elif prev_regime != cur_regime:
                    conn.execute(
                        "INSERT INTO core_settings (key, value) VALUES ('metis_last_ai_diffusion_regime', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        (cur_regime,),
                    )
                    conn.commit()
                    dk = f"ai_diff_flip:{cur_regime.lower().replace(' ', '_')}:{today_et[:7]}"
                    if not has_recent_nudge_matching(conn, "ai_diff_flip:%", hours=24 * 7, now_utc=now_eff):
                        nudge = add_nudge_if_new(
                            conn,
                            dedup_key=dk,
                            category="tactical_market",
                            severity="high" if cur_regime == "CapEx Air Pocket" else "medium",
                            title=f"AI Diffusion Shift: {prev_regime} → {cur_regime} ({cur_score}/100)",
                            body=str(diff_snap.get("verdict") or ""),
                            action_hash="#/macro?tab=diffusion",
                        )
                        if nudge:
                            created_nudges.append(nudge)
        except Exception:
            pass

    # 5c. Macro Labor High-Severity Break Alerts (market days only, 7d cooldown per trigger type)
    if not is_briefcase_standalone() and is_market_day:
        try:
            from ..apps.stocks.db import alpha_conn_for
            from ..apps.stocks.macro_engine import get_cached_macro_horizon

            with alpha_conn_for(conn) as aconn:
                macro_snap = get_cached_macro_horizon(aconn)
            lp = (macro_snap or {}).get("labor_pulse") if isinstance(macro_snap, dict) else None
            if isinstance(lp, dict):
                labor_alerts: List[Tuple[str, str, str]] = []
                sahm_v = lp.get("sahm")
                if sahm_v is not None and float(sahm_v) >= 0.45:
                    labor_alerts.append(
                        (
                            "sahm",
                            f"Macro Labor Break: Sahm Rule {float(sahm_v):+.2f} pts",
                            f"Real-time Sahm Rule hit {float(sahm_v):+.2f} pts (recession trigger +0.50). Check Labor & Wages pillar before sizing new risk.",
                        )
                    )
                temp_yoy = lp.get("temp_help_yoy_pct")
                if temp_yoy is not None and float(temp_yoy) <= -3.0:
                    labor_alerts.append(
                        (
                            "temp_help",
                            f"Macro Labor Break: Temp Help {float(temp_yoy):+.1f}% YoY",
                            f"Temporary Help Services payrolls contracted {float(temp_yoy):+.1f}% YoY — a classic 6–9 month early warning before full-time payroll weakness.",
                        )
                    )
                wage_yoy = lp.get("wage_yoy_pct")
                if wage_yoy is not None and float(wage_yoy) >= 4.2:
                    labor_alerts.append(
                        (
                            "wage_heat",
                            f"Macro Labor Break: Wages {float(wage_yoy):+.1f}% YoY",
                            f"Average hourly earnings accelerated to {float(wage_yoy):+.1f}% YoY, above the Fed's comfort band — raises hawkish rate and margin pressure.",
                        )
                    )
                for key_tag, title, body in labor_alerts:
                    pattern = f"labor_alert:{key_tag}:%"
                    if not has_recent_nudge_matching(conn, pattern, hours=24 * 7, now_utc=now_eff):
                        nudge = add_nudge_if_new(
                            conn,
                            dedup_key=f"labor_alert:{key_tag}:{today_et[:7]}",
                            category="tactical_market",
                            severity="high",
                            title=title,
                            body=body,
                            action_hash="#/macro?tab=pillars",
                        )
                        if nudge:
                            created_nudges.append(nudge)
        except Exception:
            pass

    # 6. Adaptive Sparks (jittered brain-candy, strictly in-app — zero Telegram push)
    if not (force_brief and req_btype):
        try:
            from .metis_sparks import maybe_emit_spark_nudge

            spark = maybe_emit_spark_nudge(conn, now_utc=now_eff, quiet=quiet)
            if spark:
                created_nudges.append(spark)
        except Exception:
            pass

    if created_nudges and cfg.get("telegram_enabled"):
        tg_nudges, tg_silent = select_telegram_nudges_with_mode(created_nudges, cfg, quiet=quiet)
        if tg_nudges:
            try:
                if len(tg_nudges) == 1:
                    tg_body = format_nudge_for_telegram(tg_nudges[0])
                else:
                    tg_body = format_nudge_bundle_for_telegram(tg_nudges, header="⚡ Metis Pulse")
                _ma().send_telegram_push(conn, tg_body, silent=tg_silent)
            except Exception:
                pass

    return {
        "created": len(created_nudges),
        "quiet_hours": quiet,
        "nudges": created_nudges,
    }
