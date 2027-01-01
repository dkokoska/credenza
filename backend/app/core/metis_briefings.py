"""Executive briefings, holding guardrails, and due-task/timer checks extracted from metis_agent.py."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .alpha_lock import is_alpha_unlocked_in_context
from .metis_constants import _COMMON_UPPER_WORDS, _WATCH_FILLER_RE
from .metis_db import (
    add_nudge_if_new,
    format_due_label_et,
    format_timer_ms,
    get_desk_timer,
    get_metis_config,
    get_task_rollup_summary,
    is_in_quiet_hours,
    list_due_unnotified_tasks,
    list_recent_nudges_by_category,
    mark_desk_timer_notified,
    mark_task_notified,
    push_ui_command,
)
from .metis_gmail import list_gmail_messages
from .metis_telegram import send_telegram_push
from .runtime_scope import is_alpha_standalone, is_briefcase_standalone

def _eastern_now(now_utc: Optional[datetime] = None) -> datetime:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    try:
        return base.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        return base.astimezone(timezone(timedelta(hours=-5)))

def detect_briefing_phrase_trigger(text: str) -> Optional[str]:
    """Recognize conversational ritual triggers for morning brief and end-of-day wrap."""
    clean = re.sub(r"\s+", " ", (text or "").strip().lower())
    if not clean:
        return None
    if re.search(r"\bgood\s+morning\b", clean):
        return "morning"
    if re.search(r"\bhow\s+(?:was|did|is)\s+(?:our|my|the)\s+day\b", clean):
        return "day_wrap"
    if re.search(r"\bhow(?:'d|\s+did)\s+we\s+do\s+today\b", clean):
        return "day_wrap"
    if re.search(r"\b(?:day|closing|after[- ]close|eod)\s+wrap\b", clean):
        return "day_wrap"
    return None

def _collect_holding_guardrails(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Inspect owned holdings against stop_loss, price_target, 200-DMA floor, earnings window, and sharp 1D drops."""
    flags: List[Dict[str, Any]] = []
    try:
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            rows = aconn.execute(
                """
                SELECT p.symbol, p.shares, p.avg_cost, p.stop_loss, p.price_target,
                       s.price, s.change_pct, s.sma_200, s.next_earnings_date
                FROM portfolio_holdings p
                LEFT JOIN stocks s ON UPPER(s.symbol) = UPPER(p.symbol)
                WHERE COALESCE(p.shares, 0) > 0
                """
            ).fetchall()
    except Exception:
        return flags

    today_utc = datetime.now(timezone.utc).date()
    for r in rows:
        sym = str(r["symbol"]).upper()
        px = r["price"]
        if px is None or float(px) <= 0:
            continue
        p_val = float(px)
        sl = r["stop_loss"]
        pt = r["price_target"]
        chg = float(r["change_pct"]) if r["change_pct"] is not None else None
        sma200 = float(r["sma_200"]) if r["sma_200"] is not None else None

        if sl is not None and float(sl) > 0 and p_val <= float(sl) * 1.01:
            sl_f = float(sl)
            breached = p_val <= sl_f
            flags.append({
                "symbol": sym,
                "kind": "stop_loss",
                "severity": "high",
                "title": f"Stop-Loss {'Hit' if breached else 'Test'}: {sym}",
                "body": f"{sym} @ ${p_val:.2f} vs your stop-loss ${sl_f:.2f}.",
            })
        elif pt is not None and float(pt) > 0 and p_val >= float(pt) * 0.995:
            pt_f = float(pt)
            flags.append({
                "symbol": sym,
                "kind": "take_profit",
                "severity": "high",
                "title": f"Target Reached: {sym}",
                "body": f"{sym} @ ${p_val:.2f} reached take-profit target ${pt_f:.2f}.",
            })

        if chg is not None and chg <= -0.04:
            flags.append({
                "symbol": sym,
                "kind": "sharp_drop",
                "severity": "high",
                "title": f"Holding Drop Alert: {sym} ({chg * 100:+.1f}%)",
                "body": f"{sym} slid {chg * 100:+.1f}% today to ${p_val:.2f}.",
            })
        elif sma200 and sma200 > 0 and -0.015 <= ((p_val - sma200) / sma200) <= 0.012 and (chg is None or chg < 0):
            pct200 = ((p_val - sma200) / sma200) * 100.0
            flags.append({
                "symbol": sym,
                "kind": "sma200_test",
                "severity": "info",
                "title": f"200-DMA Floor Test: {sym}",
                "body": f"{sym} @ ${p_val:.2f} ({pct200:+.1f}% vs 200-DMA ${sma200:.2f}).",
            })

        raw_earn = str(r["next_earnings_date"] or "").strip()[:10]
        if len(raw_earn) == 10:
            try:
                days = (datetime.strptime(raw_earn, "%Y-%m-%d").date() - today_utc).days
                if 0 <= days <= 3:
                    flags.append({
                        "symbol": sym,
                        "kind": "earnings_soon",
                        "severity": "high",
                        "title": f"Earnings in {days}d: {sym}",
                        "body": f"Owned holding {sym} reports on {raw_earn} ({days} day(s)).",
                    })
            except ValueError:
                pass
    return flags

def _is_watch_filler_title(title: str) -> bool:
    return bool(_WATCH_FILLER_RE.search(str(title or "")))

def compose_executive_briefing(
    conn: sqlite3.Connection,
    *,
    brief_type: str = "morning",
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Synthesize a suite-wide or standalone-scoped Morning Brief or End-of-Day Wrap."""
    btype = "day_wrap" if str(brief_type or "").strip().lower() in {"day_wrap", "close", "eod", "evening"} else "morning"
    cfg = get_metis_config(conn)

    if is_briefcase_standalone():
        parts: List[str] = []
        lead_geo: Optional[str] = None
        watch_count = 0
        open_dossiers = 0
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
            cached_ext = load_cached_crosscheck_bundle(conn)
            if cached_arts:
                watch_matches = list((evaluate_watch_alerts(conn, cached_arts) or {}).get("matches") or [])
                watch_count = len(watch_matches)
                tmap = get_theater_map(conn)
                regional_set = set(get_regional_theater_ids(conn))
                summaries = get_theater_summaries(conn, force=False)
                ranked: List[Tuple[int, str]] = []
                for s in summaries:
                    tid = s["id"]
                    if tid not in regional_set:
                        continue
                    score = int(s.get("escalation_score") or 0)
                    if cached_ext is not None:
                        cc = build_theater_crosscheck(conn, tid, s, tmap.get(tid, {}), cached_ext)
                        score = max(score, int(cc.get("calibrated_score") or 0))
                    ranked.append((score, f"{s['name']} ({score}/100)"))
                ranked.sort(key=lambda x: x[0], reverse=True)
                if ranked and ranked[0][0] > 0:
                    lead_geo = ranked[0][1]
                    top_txt = "; ".join(lbl for _, lbl in ranked[:2])
                    parts.append(f"Top Theaters: {top_txt}.")
            if watch_count:
                parts.append(f"Watch Alerts: {watch_count} active keyword match{'es' if watch_count != 1 else ''}.")
        except Exception:
            pass

        try:
            has_cases = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sitroom_cases'"
            ).fetchone()
            if has_cases is not None:
                open_dossiers = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM sitroom_cases WHERE status != 'closed'"
                    ).fetchone()[0]
                )
                if open_dossiers:
                    parts.append(f"Open Dossiers: {open_dossiers} active case{'s' if open_dossiers != 1 else ''}.")
        except Exception:
            pass

        unread_emails: List[Dict[str, Any]] = []
        if cfg.get("gmail_enabled"):
            try:
                unread_emails = list_gmail_messages(conn, unread_only=True, max_results=4)
            except Exception:
                unread_emails = []
        if unread_emails:
            parts.append(
                f"Unread Gmail ({len(unread_emails)}): "
                + "; ".join(str(m.get("subject") or "") for m in unread_emails[:2])
                + "."
            )

        task_rollup = {
            "open_count": 0,
            "overdue_count": 0,
            "due_today_count": 0,
            "upcoming_count": 0,
            "todo_count": 0,
            "overdue_items": [],
            "due_today_items": [],
            "upcoming_items": [],
            "todos": [],
        }
        try:
            task_rollup = get_task_rollup_summary(conn, now_utc=now_utc)
            task_bits: List[str] = []
            if task_rollup["overdue_count"]:
                names = ", ".join(str(x["title"]) for x in task_rollup["overdue_items"][:2])
                task_bits.append(f"{task_rollup['overdue_count']} overdue ({names})")
            if task_rollup["due_today_count"]:
                names = ", ".join(str(x["title"]) for x in task_rollup["due_today_items"][:2])
                task_bits.append(f"{task_rollup['due_today_count']} due today ({names})")
            if task_rollup["todo_count"]:
                task_bits.append(f"{task_rollup['todo_count']} open to-do{'s' if task_rollup['todo_count'] != 1 else ''}")
            if task_bits:
                parts.append("Tasks: " + "; ".join(task_bits) + ".")
        except Exception:
            pass

        if not parts:
            parts.append("All monitored theaters calm; no cached watch alerts or open dossiers yet.")

        title = (
            f"Briefcase Day Wrap · {lead_geo or 'Global Watch'}"
            if btype == "day_wrap"
            else f"Briefcase Morning Brief · {lead_geo or 'Global Watch'}"
        )
        return {
            "brief_type": btype,
            "title": title[:160],
            "body": " ".join(parts)[:1000],
            "market_tape": {},
            "tactical_2_5d": {},
            "portfolio": {},
            "holding_flags": [],
            "opportunities": {},
            "sports": {"live": [], "recent_or_upcoming": []},
            "unread_emails": [{"subject": m.get("subject"), "from": m.get("from")} for m in unread_emails],
            "tasks": task_rollup,
        }

    tape: Dict[str, Any] = {}
    try:
        from ..apps.stocks.markets import summarize_opening_tape_for_ai

        tape = summarize_opening_tape_for_ai() or {}
    except Exception:
        tape = {}

    tactical: Dict[str, Any] = {}
    stabilized_bargains: List[Dict[str, Any]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.markets import get_cached_markets_state
            from ..apps.stocks.tactical import compute_tactical_horizon, scan_bargain_radar

            ov, frames = get_cached_markets_state()
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                tactical = compute_tactical_horizon(aconn, frames=frames, overview=ov)
                radar = scan_bargain_radar(aconn, tactical_outlook=tactical, limit=8)
            stabilized_bargains = [
                b for b in radar.get("bargains", []) if b.get("knife_status") == "stabilized"
            ][:3]
        except Exception:
            tactical = {}

    port: Dict[str, Any] = {"total_value": 0.0, "cash": 0.0, "day_pnl": 0.0, "day_pnl_pct": None, "holdings": []}
    holding_flags: List[Dict[str, Any]] = []
    prebuy_zone: List[Dict[str, Any]] = []
    prebuy_near: List[Dict[str, Any]] = []
    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.portfolio import get_portfolio_summary

            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                port = get_portfolio_summary(aconn, include_extended=False)
        except Exception:
            pass

        holding_flags = _collect_holding_guardrails(conn)

        try:
            from ..apps.stocks.prebuy import get_prebuy_summary

            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                pb = get_prebuy_summary(aconn, include_extended=False)
            pb_items = pb.get("items") or []
            prebuy_zone = [it for it in pb_items if it.get("in_buy_zone")][:4]
            prebuy_near = [it for it in pb_items if it.get("near_buy_zone") and not it.get("in_buy_zone")][:4]
        except Exception:
            prebuy_zone = []
            prebuy_near = []

    sports_summary: Dict[str, Any] = {"live": [], "recent_or_upcoming": []}
    if not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            from ..apps.watchroom.sports import get_my_teams_slate

            slate = get_my_teams_slate(conn, days_ahead=1, force=False)
            sports_summary["live"] = [
                f"{ev.get('short_name') or ev.get('name')} ({ev.get('status_detail') or 'Live'})"
                for ev in (slate.get("live_games") or [])[:3]
            ]
            other = [
                ev for ev in (slate.get("events") or [])
                if str(ev.get("state") or "").lower() != "in"
            ]
            sports_summary["recent_or_upcoming"] = [
                f"{ev.get('short_name') or ev.get('name')} ({ev.get('status_detail') or ev.get('state') or 'Scheduled'})"
                for ev in other[:3]
            ]
        except Exception:
            pass
    unread_emails: List[Dict[str, Any]] = []
    if cfg.get("gmail_enabled"):
        try:
            unread_emails = list_gmail_messages(conn, unread_only=True, max_results=4)
        except Exception:
            unread_emails = []

    regime = str(tape.get("regime") or "Flat / Mixed")
    fut_avg = tape.get("avg_futures_chg_pct_pts")
    fut_txt = f"{float(fut_avg):+.2f}%" if fut_avg is not None else "n/a"
    t_score = tactical.get("composite_score")
    t_regime = tactical.get("regime") or ""
    t_clause = f" | 2-5D Outlook: {int(t_score):+d} ({t_regime})" if t_score is not None else ""

    holdings = list(port.get("holdings") or [])
    day_pnl = float(port.get("day_pnl") or 0.0)
    day_pct = port.get("day_pnl_pct")
    day_pct_txt = f" ({float(day_pct) * 100:+.2f}%)" if day_pct is not None else ""

    sorted_movers = sorted(
        [h for h in holdings if h.get("change_pct") is not None],
        key=lambda x: float(x["change_pct"]),
        reverse=True,
    )
    winners_txt = ", ".join(f"{h['symbol']} {float(h['change_pct']) * 100:+.1f}%" for h in sorted_movers[:2] if float(h["change_pct"]) > 0)
    laggards_txt = ", ".join(f"{h['symbol']} {float(h['change_pct']) * 100:+.1f}%" for h in reversed(sorted_movers[-2:]) if float(h["change_pct"]) < 0)

    parts: List[str] = []
    if btype == "day_wrap":
        title = f"Day Wrap · Portfolio ${day_pnl:+,.0f}{day_pct_txt}"
        mkt_lines = [
            f"- Close: **${float(port.get('total_value') or 0):,.0f}** (Day **${day_pnl:+,.0f}{day_pct_txt}**, Cash ${float(port.get('cash') or 0):,.0f})"
        ]
        if winners_txt:
            mkt_lines.append(f"- Leaders: {winners_txt}")
        if laggards_txt:
            mkt_lines.append(f"- Laggards: {laggards_txt}")
        mkt_lines.append(f"- Tape: {regime} (Futures {fut_txt}){t_clause}")
        parts.append("**Portfolio & Tape**\n" + "\n".join(mkt_lines))
    else:
        title = f"Morning Brief · {regime}" + (f" · 2-5D {int(t_score):+d}" if t_score is not None else "")
        mkt_lines = [
            f"- Tape: **{regime}** (Futures {fut_txt}){t_clause}",
            f"- Portfolio: **${float(port.get('total_value') or 0):,.0f}** (Cash ${float(port.get('cash') or 0):,.0f}, {len(holdings)} holdings)",
        ]
        parts.append("**Tape & Portfolio**\n" + "\n".join(mkt_lines))

    if holding_flags:
        parts.append("**Holding Alerts**\n" + "\n".join(f"- {f['title']}" for f in holding_flags[:3]))

    if btype == "day_wrap" and not is_briefcase_standalone():
        try:
            vid_nudges = list_recent_nudges_by_category(conn, "holding_video", hours=14, limit=3, now_utc=now_utc)
            if vid_nudges:
                v_lines = []
                for vn in vid_nudges[:2]:
                    v_head = str(vn.get("body") or "").split(":")[0].strip()[:90]
                    v_lines.append(f"- {vn.get('title')}" + (f" ({v_head})" if v_head else ""))
                parts.append("**Video Highlights**\n" + "\n".join(v_lines))
        except Exception:
            pass

    opp_lines: List[str] = []
    if prebuy_zone:
        z_txt = ", ".join(
            f"{x['symbol']} (${float(x.get('price') or 0):.2f} vs ${float(x.get('target_entry') or 0):.2f})"
            for x in prebuy_zone
        )
        opp_lines.append(f"- In buy zone: {z_txt}")
    if prebuy_near:
        n_txt = ", ".join(
            f"{x['symbol']} (+{float(x.get('pct_to_entry') or 0):.1f}%)"
            for x in prebuy_near[:3]
        )
        opp_lines.append(f"- Near entry: {n_txt}")
    if stabilized_bargains:
        opp_lines.append(
            "- Stabilized bargains: "
            + ", ".join(f"{b['symbol']} ({b['bargain_score']})" for b in stabilized_bargains)
        )
    if opp_lines:
        parts.append("**Pre-Buy & Watchlist**\n" + "\n".join(opp_lines))

    if not is_briefcase_standalone():
        try:
            from ..apps.stocks.db import alpha_conn_for
            from ..apps.stocks.macro_engine import get_cached_macro_horizon

            with alpha_conn_for(conn) as aconn:
                msnap = get_cached_macro_horizon(aconn)
            if isinstance(msnap, dict):
                pscores = {
                    str(p.get("key")): int(p.get("score") or 0)
                    for p in (msnap.get("pillars") or [])
                    if isinstance(p, dict) and p.get("key")
                }
                m_bits = [
                    f"{msnap.get('quadrant')} ({int(msnap.get('composite_score') or 0):+d})",
                    f"G {int(msnap.get('growth_axis') or 0):+d} / I {int(msnap.get('inflation_axis') or 0):+d}",
                ]
                if pscores:
                    m_bits.append("Pillars " + ", ".join(f"{k}={v:+d}" for k, v in pscores.items()))
                divs = [str(d.get("title") or "") for d in (msnap.get("divergences") or [])[:4] if isinstance(d, dict) and d.get("title")]
                if divs:
                    m_bits.append("Alerts: " + "; ".join(divs))
                parts.append("**Macro Horizon**\n- " + " · ".join(m_bits))
            lp = (msnap or {}).get("labor_pulse") if isinstance(msnap, dict) else None
            if isinstance(lp, dict):
                lbits = [f"{lp.get('status')} ({int(lp.get('score') or 0):+d})"]
                if lp.get("claims_k") is not None:
                    lbits.append(f"Claims {float(lp['claims_k']):.0f}k")
                if lp.get("continued_claims_m") is not None:
                    lbits.append(f"Cont {float(lp['continued_claims_m']):.2f}M")
                if lp.get("unemp_pct") is not None:
                    lbits.append(f"U-3 {float(lp['unemp_pct']):.1f}%")
                if lp.get("temp_help_yoy_pct") is not None:
                    lbits.append(f"TempHelp {float(lp['temp_help_yoy_pct']):+.1f}% YoY")
                if lp.get("wage_yoy_pct") is not None:
                    lbits.append(f"Wages {float(lp['wage_yoy_pct']):+.1f}% YoY")
                parts.append("**Labor & Wages**\n- " + " · ".join(lbits))
        except Exception:
            pass
        try:
            from ..apps.stocks.ai_credit import get_cached_ai_credit, summarize_ai_credit_for_ai
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                cred = summarize_ai_credit_for_ai(get_cached_ai_credit(aconn))
            if cred:
                cbits = [f"{cred.get('regime')} ({cred.get('composite_score')}/100)"]
                if cred.get("total_tracked_b") is not None:
                    cbits.append(f"${cred['total_tracked_b']:.1f}B tracked")
                if cred.get("bdc_median_price_to_nav") is not None:
                    cbits.append(f"BDC P/NAV {cred['bdc_median_price_to_nav']:.2f}x")
                if cred.get("signals"):
                    cbits.append(str(cred["signals"][0]))
                parts.append("**AI Private Credit**\n- " + " · ".join(cbits))
        except Exception:
            pass
        try:
            from ..apps.stocks.ai_diffusion import get_cached_ai_diffusion, summarize_ai_diffusion_for_ai
            from ..apps.stocks.db import alpha_conn_for

            with alpha_conn_for(conn) as aconn:
                diff = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(aconn))
            if diff:
                bits = [f"{diff.get('regime')} ({diff.get('composite_score')}/100)"]
                if diff.get("btos_business_ai_pct") is not None:
                    bits.append(f"BTOS {diff['btos_business_ai_pct']}%")
                if diff.get("hyperscaler_capex_yoy_pct") is not None and diff.get("saas_rev_yoy_pct") is not None:
                    bits.append(
                        f"CapEx {diff['hyperscaler_capex_yoy_pct']:+.1f}% vs SaaS {diff['saas_rev_yoy_pct']:+.1f}%"
                    )
                if diff.get("labor_productivity_yoy_pct") is not None:
                    bits.append(f"Prod {diff['labor_productivity_yoy_pct']:+.1f}%")
                if diff.get("info_payrolls_yoy_pct") is not None:
                    bits.append(f"USINFO {diff['info_payrolls_yoy_pct']:+.1f}%")
                parts.append("**AI Diffusion**\n- " + " · ".join(bits))
        except Exception:
            pass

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

            cached_arts = load_cached_rss_articles(conn)
            cached_ext = load_cached_crosscheck_bundle(conn)
            watch_matches = (
                list((evaluate_watch_alerts(conn, cached_arts) or {}).get("matches") or [])
                if cached_arts
                else []
            )
            geo_lines: List[str] = []
            if cached_arts:
                tmap = get_theater_map(conn)
                regional_set = set(get_regional_theater_ids(conn))
                summaries = get_theater_summaries(conn, force=False)
                top_th = None
                top_score = 0
                for s in summaries:
                    tid = s["id"]
                    if tid not in regional_set:
                        continue
                    score = int(s.get("escalation_score") or 0)
                    if cached_ext is not None:
                        cc = build_theater_crosscheck(conn, tid, s, tmap.get(tid, {}), cached_ext)
                        score = max(score, int(cc.get("calibrated_score") or 0))
                    if score >= 50 and score > top_score:
                        top_score = score
                        top_th = f"{s['name']} ({score}/100)"
                if top_th:
                    geo_lines.append(f"- Top theater: **{top_th}**")
            if watch_matches:
                sev_rank = {"critical": 3, "high": 2, "medium": 1, "low": 0}
                clean_hits = [
                    m for m in watch_matches
                    if not _is_watch_filler_title(str(m.get("title") or ""))
                ]
                ranked_hits = sorted(
                    clean_hits or watch_matches,
                    key=lambda m: sev_rank.get(str(m.get("severity") or "").lower(), 0),
                    reverse=True,
                )
                seen_rules = set()
                for m in ranked_hits:
                    rid = str(m.get("rule_id") or m.get("keyword") or "")
                    if rid in seen_rules:
                        continue
                    seen_rules.add(rid)
                    pub = str(m.get("publisher") or "OSINT").strip()
                    ht = str(m.get("title") or "").strip()[:110]
                    kw = str(m.get("keyword") or "Watch").strip()
                    geo_lines.append(f"- {kw}: {ht} _{pub}_")
                    if len(seen_rules) >= 2:
                        break
            if geo_lines:
                parts.append("**Briefcase Watch**\n" + "\n".join(geo_lines))
        except Exception:
            pass

    sp_bits = sports_summary["live"] + sports_summary["recent_or_upcoming"]
    if sp_bits:
        parts.append("**My Teams**\n" + "\n".join(f"- {s}" for s in sp_bits[:3]))

    if btype == "morning" and _eastern_now(now_utc).weekday() == 6 and not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            chef_nudges = list_recent_nudges_by_category(conn, "chef_prep", hours=18, limit=1, now_utc=now_utc)
            if chef_nudges:
                parts.append(f"**Sunday Menu**\n- {chef_nudges[0]['body'][:180]}")
        except Exception:
            pass

    if unread_emails:
        parts.append(
            f"**Unread Gmail ({len(unread_emails)})**\n"
            + "\n".join(f"- {str(m.get('subject') or '')[:90]}" for m in unread_emails[:2])
        )

    task_rollup: Dict[str, Any] = {
        "open_count": 0,
        "overdue_count": 0,
        "due_today_count": 0,
        "upcoming_count": 0,
        "todo_count": 0,
        "overdue_items": [],
        "due_today_items": [],
        "upcoming_items": [],
        "todos": [],
    }
    try:
        task_rollup = get_task_rollup_summary(conn, now_utc=now_utc)
        task_lines: List[str] = []
        if task_rollup["overdue_count"]:
            names = ", ".join(str(x["title"]) for x in task_rollup["overdue_items"][:2])
            task_lines.append(f"- {task_rollup['overdue_count']} overdue ({names})")
        if task_rollup["due_today_count"]:
            names = ", ".join(str(x["title"]) for x in task_rollup["due_today_items"][:2])
            task_lines.append(f"- {task_rollup['due_today_count']} due today ({names})")
        if task_rollup["todo_count"]:
            task_lines.append(f"- {task_rollup['todo_count']} open to-do{'s' if task_rollup['todo_count'] != 1 else ''}")
        if task_lines:
            parts.append("**Tasks & Reminders**\n" + "\n".join(task_lines))
    except Exception:
        pass

    on_this_day_count = 0
    if btype == "morning":
        try:
            from ..apps.photos.db import get_photos_connection, resolve_photos_root

            p_root, _ = resolve_photos_root(conn)
            p_conn = get_photos_connection(p_root)
            try:
                md_today = _eastern_now(now_utc).strftime("%m-%d")
                on_this_day_count = int(
                    p_conn.execute(
                        "SELECT COUNT(*) FROM photos WHERE trashed = 0 AND month_day = ?",
                        (md_today,),
                    ).fetchone()[0]
                )
            finally:
                p_conn.close()
        except Exception:
            on_this_day_count = 0
        if on_this_day_count > 0:
            parts.append(f"**Memory Lane**\n- {on_this_day_count} photo(s) from On This Day in Darkroom")

    # Cross-suite homelab & learning signals + due Decision Journal reviews
    cross_suite: Dict[str, Any] = {}
    if not is_alpha_standalone() and not is_briefcase_standalone():
        try:
            from .metis_suite_tools import collect_cross_suite_brief_signals

            cross_suite = collect_cross_suite_brief_signals()
            cs_bits: List[str] = []
            if cross_suite.get("gpu_temp_c") is not None:
                cs_bits.append(f"4090 {cross_suite['gpu_temp_c']}°C")
            offline = cross_suite.get("offline_services") or []
            if offline:
                cs_bits.append(f"{len(offline)} offline ({', '.join(offline[:2])})")
            elif cross_suite.get("online_count"):
                cs_bits.append(f"{cross_suite['online_count']} services online")
            if cross_suite.get("cogworks_due_cards"):
                cs_bits.append(f"{cross_suite['cogworks_due_cards']} CogWorks cards due")
            if cs_bits:
                parts.append("**Suite**\n- " + " · ".join(cs_bits))
        except Exception:
            pass

    due_decisions: List[Dict[str, Any]] = []
    try:
        from .metis_db import list_due_decision_memories

        due_decisions = list_due_decision_memories(conn, limit=3)
        if due_decisions:
            names = ", ".join(str(d["title"]) for d in due_decisions[:2])
            parts.append(f"**Decision Check-In ({len(due_decisions)} due)**\n- {names}")
    except Exception:
        pass

    return {
        "brief_type": btype,
        "title": title[:160],
        "body": "\n\n".join(parts)[:2400],
        "market_tape": tape,
        "tactical_2_5d": tactical,
        "portfolio": {
            "total_value": port.get("total_value"),
            "cash": port.get("cash"),
            "day_pnl": day_pnl,
            "day_pnl_pct": day_pct,
            "winners": winners_txt,
            "laggards": laggards_txt,
        },
        "holding_flags": holding_flags,
        "opportunities": {
            "prebuy_in_zone": [x.get("symbol") for x in prebuy_zone],
            "stabilized_bargains": [
                {"symbol": b["symbol"], "bargain_score": b["bargain_score"], "price": b["price"]}
                for b in stabilized_bargains
            ],
        },
        "sports": sports_summary,
        "unread_emails": [{"subject": m.get("subject"), "from": m.get("from")} for m in unread_emails],
        "tasks": task_rollup,
        "cross_suite": cross_suite,
        "due_decisions": due_decisions,
    }

def check_and_notify_desk_timer_completion(
    conn: sqlite3.Connection,
    *,
    now_ms: Optional[int] = None,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Detect completed Desk Timer runs, persist a deduplicated Metis nudge, and push Telegram if enabled."""
    timer = get_desk_timer(conn, now_ms=now_ms)
    if (
        timer.get("status") == "done"
        and not timer.get("notified_done")
        and int(timer.get("run_id") or 0) > 0
    ):
        run_id = int(timer["run_id"])
        if mark_desk_timer_notified(conn, run_id):
            timer["notified_done"] = True
            lbl = str(timer.get("label") or "").strip()
            dur_fmt = format_timer_ms(int(timer.get("duration_sec") or 0) * 1000)
            title = f"Timer Complete: {lbl}" if lbl else "Desk Timer Complete"
            body = f"Your {dur_fmt} timer{f' ({lbl})' if lbl else ''} is up."
            nudge = add_nudge_if_new(
                conn,
                dedup_key=f"desk_timer_done:{run_id}",
                category="timer",
                severity="high",
                title=title,
                body=body,
                action_hash="#/companion",
            )
            if nudge:
                cfg = get_metis_config(conn)
                tg_filter = str(cfg.get("telegram_nudge_filter") or "all").strip().lower()
                if cfg.get("telegram_enabled") and tg_filter != "off":
                    try:
                        send_telegram_push(
                            conn,
                            f"⏰ {title}\n{body}",
                            silent=is_in_quiet_hours(cfg),
                        )
                    except Exception:
                        pass
            return timer, nudge
    return timer, None

def check_and_notify_due_tasks(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Fire Metis nudge + chime + Telegram push for any open timed reminders now due."""
    cfg = get_metis_config(conn)
    if not cfg.get("enabled", True):
        return []
    due_items = list_due_unnotified_tasks(conn, now_utc=now_utc, limit=8)
    if not due_items:
        return []

    quiet = is_in_quiet_hours(cfg, now_utc=now_utc)
    fired: List[Dict[str, Any]] = []
    for task in due_items:
        tid = int(task["id"])
        due_lbl = format_due_label_et(task.get("due_at"))
        nudge_title = f"Reminder Due: {task['title']}"
        nudge_body = (
            f"{task['title']}"
            + (f" (scheduled {due_lbl})" if due_lbl else "")
            + (f" — {task['notes']}" if task.get("notes") else "")
        )
        dedup_key = f"task_due:{tid}:{task.get('due_at') or ''}"
        try:
            add_nudge_if_new(
                conn,
                dedup_key=dedup_key,
                category="reminder",
                severity="warn",
                title=nudge_title,
                body=nudge_body,
                action_hash=f"task:{tid}",
                delivered_channels="ui,telegram",
            )
        except Exception:
            pass
        try:
            push_ui_command(
                {
                    "type": "task_due",
                    "task": task,
                    "title": nudge_title,
                    "body": nudge_body,
                    "chime": bool(cfg.get("chime_enabled", True)) and not quiet,
                }
            )
        except Exception:
            pass
        if cfg.get("telegram_enabled"):
            try:
                from .metis_telegram import send_telegram_push

                tg_txt = f"⏰ **Reminder:** {task['title']}" + (f"\n_{due_lbl}_" if due_lbl else "")
                if task.get("notes"):
                    tg_txt += f"\n{task['notes']}"
                send_telegram_push(conn, tg_txt, silent=quiet, task_id=tid)
            except Exception:
                pass
        mark_task_notified(conn, tid, now_utc=now_utc)
        fired.append(task)
    return fired
