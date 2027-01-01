from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from . import database
from .agent_runtime import MAX_ACTION_CARDS, add_action_card
from .alpha_lock import (
    ALPHA_LOCKED_METIS_TOOLS,
    is_alpha_unlocked_in_context,
    reset_alpha_unlocked_context,
    set_alpha_unlocked_context,
)
from .metis_arcade import run_metis_arcade_action
from .metis_briefings import _eastern_now, compose_executive_briefing
from .metis_constants import _PARALLEL_SAFE_METIS_TOOLS, _SCREEN_HASH_MAP
from .metis_db import (
    control_desk_timer,
    create_pending_action,
    dismiss_nudges,
    format_due_label_et,
    get_desk_pad,
    get_metis_config,
    get_pending_action,
    is_in_quiet_hours,
    list_memories,
    list_nudges,
    manage_desk_pad,
    mark_nudges_read,
    mark_pending_action,
    push_ui_command,
    resolve_and_manage_memory,
    resolve_and_manage_task,
    upsert_nudge,
)
from .metis_gmail import list_gmail_messages, read_gmail_message, send_or_stage_gmail, transmit_gmail_now
from .metis_telegram import send_telegram_push
from .metis_tool_pruning import _prune_tool_output_for_llm
from .plugins import discover_app_plugins, get_app_plugin
from .runtime_scope import (
    ALPHA_ALLOWED_SCREEN_KEYS,
    BRIEFCASE_ALLOWED_SCREEN_KEYS,
    is_alpha_standalone,
    is_briefcase_standalone,
    is_metis_tool_allowed_in_scope,
)


def _ma():
    mod = sys.modules.get("app.core.metis_agent")
    if mod is None:
        from . import metis_agent as mod  # type: ignore[no-redef]
    return mod


def resolve_metis_pending_action(
    conn: sqlite3.Connection,
    action_id: int,
    *,
    approve: bool,
    via_ui_or_telegram: bool = True,
) -> Dict[str, Any]:
    """Execute or reject a staged Metis pending action with security checks."""
    action = get_pending_action(conn, action_id)
    if not action:
        raise KeyError(f"Pending action #{action_id} not found.")
    if action["status"] != "pending":
        raise ValueError(f"Action #{action_id} is already {action['status']}.")

    if not approve:
        return mark_pending_action(conn, action_id, status="rejected", result_text="Rejected by user.")

    atype = action["action_type"]
    payload = dict(action.get("payload") or {})

    if atype == "send_external_email":
        if not via_ui_or_telegram:
            raise PermissionError(
                "External emails require explicit on-screen UI or Telegram button approval."
            )
        sent = transmit_gmail_now(
            conn,
            to_address=str(payload.get("to") or ""),
            subject=str(payload.get("subject") or ""),
            body=str(payload.get("body") or ""),
        )
        return mark_pending_action(
            conn,
            action_id,
            status="approved",
            result_text=f"Sent email to {sent['to']} ({sent['subject']}).",
        )

    if atype == "portfolio_trade":
        from ..apps.stocks.portfolio import execute_trade

        sym = str(payload.get("symbol") or "").strip().upper()
        side = str(payload.get("trade_side") or "buy").strip().lower()
        shares = float(payload.get("shares") or 0.0)
        price = float(payload.get("price") or 0.0)
        notes = str(payload.get("notes") or "Metis guarded trade")
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            summary = execute_trade(aconn, sym, side, shares, price, adjust_cash=True, notes=notes)
        return mark_pending_action(
            conn,
            action_id,
            status="approved",
            result_text=f"Executed {side.upper()} {shares} {sym} @ ${price:.2f} (Cash ${summary['cash']:,.2f}).",
        )

    if atype == "portfolio_cash":
        from ..apps.stocks.portfolio import update_portfolio_cash

        new_cash = float(payload.get("cash_amount") or 0.0)
        from ..apps.stocks.db import alpha_conn_for

        with alpha_conn_for(conn) as aconn:
            summary = update_portfolio_cash(aconn, cash=new_cash)
        return mark_pending_action(
            conn,
            action_id,
            status="approved",
            result_text=f"Updated Portfolio Cash to ${summary['cash']:,.2f}.",
        )

    raise ValueError(f"Unsupported pending action type '{atype}'.")


def _stage_and_maybe_notify_telegram(
    conn: sqlite3.Connection,
    *,
    action_type: str,
    title: str,
    summary: str,
    payload: Dict[str, Any],
    source_channel: str,
) -> Dict[str, Any]:
    pending = create_pending_action(
        conn,
        action_type=action_type,
        title=title,
        summary=summary,
        payload=payload,
        source_channel=source_channel,
    )
    cfg = get_metis_config(conn)
    if cfg.get("telegram_enabled") and source_channel != "telegram":
        try:
            _ma().send_telegram_push(
                conn,
                f"Metis Approval Needed (#{pending['id']}):\n{title}\n{summary}",
                silent=is_in_quiet_hours(cfg),
                pending_action_id=int(pending["id"]),
            )
        except Exception:
            pass
    return pending


def execute_metis_tool(
    conn: sqlite3.Connection,
    fn: str,
    args: Dict[str, Any],
    cards: Dict[str, Dict[str, Any]],
    *,
    source_channel: Optional[str] = None,
    pending_out: Optional[List[Dict[str, Any]]] = None,
    ui_cmds_out: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], str]:
    if fn in ALPHA_LOCKED_METIS_TOOLS and not is_alpha_unlocked_in_context():
        return (
            {
                "locked": True,
                "error": "Alpha is locked on this browser. Unlock Alpha with your PIN to access portfolio, market, or retirement data.",
            },
            "Alpha locked",
        )
    if not is_metis_tool_allowed_in_scope(fn):
        return (
            {"error": f"Tool '{fn}' is not available in Standalone Alpha."},
            "Unavailable in Standalone Alpha",
        )
    ch = source_channel or _ma()._ACTIVE_SOURCE_CHANNEL.get() or "web"

    if fn == "remember_mentor_fact":
        res = resolve_and_manage_memory(
            conn,
            action="upsert",
            category=str(args.get("category") or "preference"),
            title=str(args.get("title") or "Mentor Note"),
            content=str(args.get("content") or ""),
            importance=int(args.get("importance") or 4),
            pinned=True,
            entity_tags=args.get("entity_tags"),
            review_at=args.get("review_at"),
            source="metis",
        )
        mem = res["memory"]
        verb = "Updated" if res["status"] == "updated" else "Saved"
        add_action_card(
            cards,
            {
                "id": f"metis-mem-{mem['id']}",
                "title": f"{verb} Memory #{mem['id']}: {mem['title']}",
                "subtitle": mem["content"][:120],
                "badge": mem["category"],
            },
        )
        return {"saved": True, "status": res["status"], "memory": mem}, f"{verb} memory '{mem['title']}'"

    if fn == "manage_mentor_memory":
        res = resolve_and_manage_memory(
            conn,
            action=str(args.get("action") or "update"),
            memory_id=int(args["memory_id"]) if args.get("memory_id") is not None else None,
            match_query=args.get("match_query"),
            category=args.get("category"),
            title=args.get("title"),
            content=args.get("content"),
            importance=int(args["importance"]) if args.get("importance") is not None else None,
            entity_tags=args.get("entity_tags"),
            review_at=args.get("review_at"),
            source="metis",
        )
        if res["status"] == "deleted":
            return res, f"Deleted memory #{res['deleted_id']} ('{res['title']}')"
        mem = res["memory"]
        add_action_card(
            cards,
            {
                "id": f"metis-mem-{mem['id']}",
                "title": f"Memory #{mem['id']} ({res['status']}): {mem['title']}",
                "subtitle": mem["content"][:120],
                "badge": mem["category"],
            },
        )
        return res, f"{res['status'].title()} memory '{mem['title']}'"

    if fn == "recall_mentor_memories":
        mems = list_memories(
            conn,
            category=args.get("category"),
            query=args.get("query"),
            limit=20,
        )
        return {"count": len(mems), "memories": mems}, f"Recalled {len(mems)} mentor memories"

    if fn == "navigate_credenza_ui":
        emitted: List[Dict[str, Any]] = []
        target = re.sub(r"[\s/-]+", "_", str(args.get("target_screen") or "").strip().lower())
        if is_alpha_standalone() and target and target not in ALPHA_ALLOWED_SCREEN_KEYS:
            return (
                {"ok": False, "error": f"Screen '{target}' is not available in Standalone Alpha."},
                "Screen unavailable in Standalone Alpha",
            )
        if is_briefcase_standalone() and target and target not in BRIEFCASE_ALLOWED_SCREEN_KEYS:
            return (
                {"ok": False, "error": f"Screen '{target}' is not available in Standalone Briefcase."},
                "Screen unavailable in Standalone Briefcase",
            )
        r_hash = str(args.get("route_hash") or "").strip() or _SCREEN_HASH_MAP.get(target, "")
        if is_alpha_standalone() and r_hash and r_hash not in set(_SCREEN_HASH_MAP[k] for k in ALPHA_ALLOWED_SCREEN_KEYS if k in _SCREEN_HASH_MAP) and not r_hash.startswith("#/stock/"):
            r_hash = "#/home"
        if is_briefcase_standalone() and r_hash and r_hash not in set(_SCREEN_HASH_MAP[k] for k in BRIEFCASE_ALLOWED_SCREEN_KEYS if k in _SCREEN_HASH_MAP):
            r_hash = "#/sitroom/map"
        if r_hash:
            cmd = push_ui_command({"type": "navigate_main", "hash": r_hash, "target_screen": target or r_hash})
            emitted.append(cmd)

        desk_mode = str(args.get("desk_mode") or "").strip().lower()
        video_preset = str(args.get("video_preset") or "").strip().lower()
        frame_source = str(args.get("frame_source") or "").strip()
        if desk_mode in {"desk", "video", "music", "frame", "sidequest"} or video_preset or frame_source:
            if not desk_mode and video_preset:
                desk_mode = "video"
            elif not desk_mode and frame_source:
                desk_mode = "frame"
            cmd = push_ui_command(
                {
                    "type": "set_desk_mode",
                    "mode": desk_mode or "desk",
                    "video_preset": video_preset,
                    "frame_source": frame_source,
                }
            )
            emitted.append(cmd)

        sp_act = str(args.get("spotify_action") or "").strip().lower()
        spotify_note = ""
        if sp_act in {"play", "pause", "next", "previous"}:
            try:
                from .spotify_router import SpotifyControlRequest, spotify_player_control

                spotify_player_control(SpotifyControlRequest(action=sp_act))  # type: ignore[arg-type]
                spotify_note = f"Spotify {sp_act} sent"
            except Exception as exc:
                spotify_note = f"Spotify unavailable ({exc})"

        sq_act = str(args.get("sidequest_action") or "").strip().lower()
        sq_gid = str(args.get("sidequest_game_id") or "").strip() or _ma()._default_sidequest_game_id()
        sq_query = str(args.get("sidequest_query") or "").strip()
        sq_cats = [str(c) for c in (args.get("sidequest_categories") or []) if str(c).strip()]
        if sq_act or sq_query or sq_cats:
            pin_id = None
            resolved_title = ""
            if sq_query and (not sq_act or sq_act == "focus_pin"):
                try:
                    from ..apps.sidequest.db import get_sidequest_connection, get_workspace

                    sconn = get_sidequest_connection()
                    try:
                        ws = get_workspace(sconn, game_id=sq_gid)
                        ql = sq_query.lower()
                        match_pin = next(
                            (p for p in ws.pins if ql in p.title.lower() or ql in p.category.lower()),
                            None,
                        )
                        if match_pin:
                            pin_id = match_pin.id
                            resolved_title = match_pin.title
                    finally:
                        sconn.close()
                except Exception:
                    pass
            if pin_id:
                emitted.append(
                    push_ui_command(
                        {
                            "type": "sidequest_map",
                            "action": "focus_pin",
                            "gameId": sq_gid,
                            "pinId": pin_id,
                            "label": resolved_title,
                        }
                    )
                )
            elif sq_cats:
                emitted.append(
                    push_ui_command(
                        {
                            "type": "sidequest_map",
                            "action": "focus_categories",
                            "gameId": sq_gid,
                            "categories": sq_cats,
                            "openFinder": True,
                        }
                    )
                )
            elif sq_act in {"switch_game", "refresh"}:
                emitted.append(
                    push_ui_command(
                        {
                            "type": "sidequest_map",
                            "action": sq_act,
                            "gameId": sq_gid,
                        }
                    )
                )

        t_act = str(args.get("timer_action") or "").strip().lower()
        timer_note = ""
        if t_act:
            t_state = control_desk_timer(
                conn,
                action=t_act,
                minutes=args.get("timer_minutes"),
                label=args.get("timer_label"),
                emit_ui_command=False,
            )
            if t_act != "status":
                emitted.append(push_ui_command({"type": "desk_timer", "timer": t_state}))
            timer_note = f"Timer {t_state['status']} ({t_state['remaining_formatted']})"

        if ui_cmds_out is not None:
            ui_cmds_out.extend(emitted)

        parts_note = [p for p in (spotify_note, timer_note) if p]
        return {
            "ok": True,
            "commands": emitted,
            "spotify": spotify_note,
            "timer": timer_note,
        }, f"Dispatched {len(emitted)} UI command(s)" + (f" · {' · '.join(parts_note)}" if parts_note else "")

    if fn == "query_alpha_and_endgame":
        from ..apps.stocks.db import alpha_conn_for

        focus = str(args.get("focus") or "market_pulse").strip().lower()
        with alpha_conn_for(conn) as conn:
            if focus in ("macro_horizon", "macro", "labor", "labor_wages"):
                from ..apps.stocks.macro_engine import (
                    get_cached_macro_horizon,
                    get_macro_horizon,
                )

                fast_cache = bool(_ma()._PREFER_FAST_CACHE.get())
                raw_macro = get_cached_macro_horizon(conn) if fast_cache else None
                if raw_macro is None:
                    raw_macro = get_macro_horizon(conn, force_refresh=False)
                macro = raw_macro.model_dump() if hasattr(raw_macro, "model_dump") else dict(raw_macro or {})
                quad = str(macro.get("quadrant") or "Unknown")
                score = int(macro.get("composite_score") or 0)
                summary_obj: Dict[str, Any] = {
                    "market_date_et": macro.get("market_date_et"),
                    "quadrant": quad,
                    "composite_score": score,
                    "regime_label": macro.get("regime_label"),
                    "tone": macro.get("tone"),
                    "growth_axis": macro.get("growth_axis"),
                    "inflation_axis": macro.get("inflation_axis"),
                    "drift_label": macro.get("drift_label"),
                    "action_posture": macro.get("action_posture"),
                    "labor_pulse": macro.get("labor_pulse"),
                    "divergences": list(macro.get("divergences") or [])[:8],
                    "pillars": [
                        {
                            "key": p.get("key"),
                            "name": p.get("name"),
                            "weight": p.get("weight"),
                            "score": p.get("score"),
                            "status": p.get("status"),
                            "indicators": [
                                {
                                    "name": i.get("name"),
                                    "value": i.get("display_value"),
                                    "delta": i.get("delta_label"),
                                    "status": i.get("status"),
                                }
                                for i in (p.get("indicators") or [])
                                if isinstance(i, dict)
                            ],
                        }
                        for p in (macro.get("pillars") or [])
                        if isinstance(p, dict)
                    ],
                    "prediction_markets": list(macro.get("prediction_markets") or [])[:8],
                    "cftc_positioning": list(macro.get("cftc_positioning") or [])[:4],
                }
                try:
                    from ..apps.stocks.ai_diffusion import (
                        get_cached_ai_diffusion,
                        summarize_ai_diffusion_for_ai,
                    )

                    summary_obj["ai_diffusion"] = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(conn))
                except Exception:
                    pass
                try:
                    from ..apps.stocks.ai_credit import (
                        get_cached_ai_credit,
                        summarize_ai_credit_for_ai,
                    )

                    summary_obj["ai_credit"] = summarize_ai_credit_for_ai(get_cached_ai_credit(conn))
                except Exception:
                    pass
                add_action_card(
                    cards,
                    {
                        "id": "metis-macro-horizon",
                        "title": f"Macro Horizon: {quad} ({score:+d})",
                        "subtitle": str(macro.get("regime_label") or "6-pillar macro regime synthesis"),
                        "badge": "Macro",
                        "action_hash": "#/macro?tab=pillars",
                    },
                )
                return summary_obj, f"Macro Horizon: {quad} ({score:+d})"

            if focus in ("metis_portfolio", "metis_book"):
                from .agent_toolkits import _exec_stocks_tool

                return _exec_stocks_tool(conn, "inspect_metis_portfolio", {}, cards)

            if focus == "ai_diffusion":
                from ..apps.stocks.ai_diffusion import (
                    get_ai_diffusion,
                    get_cached_ai_diffusion,
                    summarize_ai_diffusion_for_ai,
                )

                fast_cache = bool(_ma()._PREFER_FAST_CACHE.get())
                snap = get_cached_ai_diffusion(conn) if fast_cache else None
                if snap is None:
                    snap = get_ai_diffusion(conn, force_refresh=False)
                summary_obj = summarize_ai_diffusion_for_ai(snap) or {}
                regime = str(snap.get("regime") or "Buildout")
                score = snap.get("composite_score")
                add_action_card(
                    cards,
                    {
                        "id": "metis-ai-diffusion",
                        "title": f"AI Diffusion: {regime} ({score}/100)",
                        "subtitle": str(snap.get("verdict") or "")[:120],
                        "badge": "AI Diffusion",
                        "action_hash": "#/macro?tab=diffusion",
                    },
                )
                return summary_obj, f"AI Diffusion: {regime} ({score}/100)"

            if focus == "ai_credit":
                from ..apps.stocks.ai_credit import (
                    get_ai_credit,
                    get_cached_ai_credit,
                    summarize_ai_credit_for_ai,
                )

                fast_cache = bool(_ma()._PREFER_FAST_CACHE.get())
                snap = get_cached_ai_credit(conn) if fast_cache else None
                if snap is None:
                    snap = get_ai_credit(conn, force_refresh=False)
                summary_obj = summarize_ai_credit_for_ai(snap) or {}
                regime = str(snap.get("regime") or "Selective / Bifurcated")
                score = snap.get("composite_score")
                add_action_card(
                    cards,
                    {
                        "id": "metis-ai-credit",
                        "title": f"AI Private Credit: {regime} ({score}/100)",
                        "subtitle": str(snap.get("verdict") or "")[:120],
                        "badge": "AI Credit",
                        "action_hash": "#/macro?tab=ai_credit",
                    },
                )
                return summary_obj, f"AI Private Credit: {regime} ({score}/100)"

            if focus == "calibration_audit":
                from ..apps.stocks.pt_builder import get_pt_calibration_audit

                audit = get_pt_calibration_audit(conn, limit=12)
                add_action_card(
                    cards,
                    {
                        "id": "metis-pt-audit",
                        "title": f"Target Lock Audit ({len(audit)} flagged)",
                        "subtitle": ", ".join(a.symbol for a in audit[:4]) or "All PTs calibrated",
                        "badge": "Target Lock",
                        "action_hash": "#/pt-builder",
                    },
                )
                return {
                    "flagged_count": len(audit),
                    "items": [a.model_dump() for a in audit],
                }, f"Checked Target Lock Calibration Queue ({len(audit)} flagged)"

            if focus == "swap_simulate":
                from ..apps.stocks.models import PortfolioSwapSimulateRequest, SwapFundingLegInput
                from ..apps.stocks.portfolio import simulate_portfolio_swap

                buy_sym = str(args.get("symbol") or "NVDA").strip().upper()
                sell_sym = str(args.get("sell_symbol") or "").strip().upper()
                amt_usd = float(args.get("amount_usd") or 10000.0)
                legs = [SwapFundingLegInput(symbol=sell_sym, mode="full_exit")] if sell_sym else []
                sim = simulate_portfolio_swap(
                    conn,
                    PortfolioSwapSimulateRequest(buy_symbol=buy_sym, buy_amount_usd=amt_usd, funding_legs=legs),
                )
                buy_cost = float(sim.get("buy_cost_usd") or 0.0)
                h_before = int(sim.get("holdings_count_before") or 0)
                h_after = int(sim.get("holdings_count_after") or 0)
                h_max = int(sim.get("max_holdings") or 19)
                q_parts = [f"swap_buy={buy_sym}", f"swap_amt={int(round(buy_cost))}"]
                if sell_sym:
                    q_parts.append(f"swap_sell={sell_sym}")
                add_action_card(
                    cards,
                    {
                        "id": f"metis-swap-{buy_sym}",
                        "title": f"Open Swap Simulator ({buy_sym})",
                        "subtitle": f"Holdings {h_before}->{h_after}/{h_max} · Buy ~${buy_cost:,.0f}",
                        "badge": "Swap Sim",
                        "action_hash": f"#/portfolio?{'&'.join(q_parts)}",
                    },
                )
                return sim, f"Simulated swap into {buy_sym}"

            if focus == "endgame":
                from ..apps.stocks.endgame import get_or_create_plan, run_endgame_projection

                plan = get_or_create_plan(conn)
                proj = run_endgame_projection(conn, plan)
                add_action_card(
                    cards,
                    {
                        "id": "metis-endgame",
                        "title": f"Endgame: {proj.monte_carlo.success_rate_pct:.1f}% Success",
                        "subtitle": f"Net worth ${proj.summary.current_net_worth:,.0f} · Retire age {plan.primary_retire_age}",
                        "badge": "Endgame",
                        "action_hash": "#/endgame",
                    },
                )
                return {
                    "current_net_worth": proj.summary.current_net_worth,
                    "success_rate_pct": proj.monte_carlo.success_rate_pct,
                    "median_ending_real": proj.monte_carlo.median_ending_real,
                    "primary_retire_age": plan.primary_retire_age,
                    "pension_annual": float(proj.summary.primary_pension_annual or 0.0) + float(proj.summary.spouse_pension_annual or 0.0),
                    "first_years": [r.model_dump() for r in proj.yearly[:5]],
                }, f"Checked Endgame ({proj.monte_carlo.success_rate_pct:.1f}% Monte Carlo success)"

            from .agent_toolkits import _exec_stocks_tool

            fast_cache = bool(_ma()._PREFER_FAST_CACHE.get())
            tool_map = {
                "market_pulse": ("get_insider_and_market_pulse", {"include_markets": True, "include_insiders": True}),
                "tactical_outlook": ("get_tactical_outlook_and_bargains", {"symbol": args.get("symbol"), "limit": 10}),
                "bargains": ("get_tactical_outlook_and_bargains", {"symbol": args.get("symbol"), "limit": 12}),
                "portfolio": ("get_portfolio_and_prebuy", {"include_extended": not fast_cache}),
                "prebuy": ("get_portfolio_and_prebuy", {"include_extended": not fast_cache}),
                "stock_detail": (
                    "inspect_stock_detail",
                    {"symbol": str(args.get("symbol") or "MSFT"), "include_live_catalysts": not fast_cache},
                ),
                "screen": (
                    "screen_watchlist_stocks",
                    {
                        "sector": args.get("sector"),
                        "min_score": args.get("min_score"),
                        "query": args.get("symbol"),
                        "limit": 10,
                    },
                ),
            }
            mapped_fn, mapped_args = tool_map.get(focus, tool_map["market_pulse"])
            res_obj, res_summary = _exec_stocks_tool(conn, mapped_fn, mapped_args, cards)
            if mapped_fn == "get_insider_and_market_pulse" and isinstance(res_obj, dict):
                try:
                    from ..apps.stocks.ai_diffusion import (
                        get_cached_ai_diffusion,
                        summarize_ai_diffusion_for_ai,
                    )

                    diff_summary = summarize_ai_diffusion_for_ai(get_cached_ai_diffusion(conn))
                    if diff_summary:
                        res_obj["ai_diffusion"] = diff_summary
                except Exception:
                    pass
                try:
                    from ..apps.stocks.ai_credit import (
                        get_cached_ai_credit,
                        summarize_ai_credit_for_ai,
                    )

                    credit_summary = summarize_ai_credit_for_ai(get_cached_ai_credit(conn))
                    if credit_summary:
                        res_obj["ai_credit"] = credit_summary
                except Exception:
                    pass
                try:
                    from ..apps.stocks.macro_engine import get_cached_macro_horizon

                    msnap = get_cached_macro_horizon(conn)
                    if isinstance(msnap, dict):
                        res_obj["macro_horizon"] = {
                            "quadrant": msnap.get("quadrant"),
                            "composite_score": msnap.get("composite_score"),
                            "growth_axis": msnap.get("growth_axis"),
                            "inflation_axis": msnap.get("inflation_axis"),
                            "pillar_scores": {
                                str(p.get("key")): p.get("score")
                                for p in (msnap.get("pillars") or [])
                                if isinstance(p, dict) and p.get("key")
                            },
                            "divergences": [
                                str(d.get("title") or "")
                                for d in (msnap.get("divergences") or [])[:6]
                                if isinstance(d, dict) and d.get("title")
                            ],
                            "labor_pulse": msnap.get("labor_pulse"),
                        }
                        if msnap.get("labor_pulse"):
                            res_obj["macro_labor"] = {
                                "quadrant": msnap.get("quadrant"),
                                "composite_score": msnap.get("composite_score"),
                                "labor_pulse": msnap.get("labor_pulse"),
                            }
                except Exception:
                    pass
            return res_obj, res_summary

    if fn == "socratic_stress_test":
        return _ma()._exec_socratic_stress_test(conn, args)

    if fn == "stage_guarded_financial_action":
        atype = str(args.get("action_type") or "portfolio_trade").strip().lower()
        lean_res: Optional[Dict[str, Any]] = None
        if atype == "portfolio_cash":
            cash_amt = float(args.get("cash_amount") or 0.0)
            if cash_amt < 0:
                raise ValueError("Cash amount cannot be negative.")
            pending = _stage_and_maybe_notify_telegram(
                conn,
                action_type="portfolio_cash",
                title=f"Set Portfolio Cash to ${cash_amt:,.2f}",
                summary=str(args.get("notes") or "Requested via Metis mentor"),
                payload={"cash_amount": cash_amt, "notes": str(args.get("notes") or "")},
                source_channel=ch,
            )
        else:
            sym = str(args.get("symbol") or "").strip().upper()
            side = str(args.get("trade_side") or "buy").strip().lower()
            shares = float(args.get("shares") or 0.0)
            if not sym or shares <= 0 or side not in {"buy", "sell"}:
                raise ValueError("portfolio_trade requires symbol, trade_side ('buy'|'sell'), and shares > 0.")
            px_raw = args.get("price")
            if px_raw is None:
                from ..apps.stocks.db import alpha_conn_for
                with alpha_conn_for(conn) as aconn:
                    row = aconn.execute("SELECT price FROM stocks WHERE symbol = ?", (sym,)).fetchone()
                px_val = float(row["price"]) if (row and row["price"] is not None) else 0.0
            else:
                px_val = float(px_raw)
            if px_val <= 0:
                raise ValueError(f"Could not determine a valid price for {sym}; pass price explicitly.")

            if side == "buy":
                try:
                    from ..apps.stocks.lean_guardrails import verify_trade_against_portfolio

                    plan_dict: Optional[Dict[str, Any]] = None
                    from ..apps.stocks.db import alpha_conn_for
                    with alpha_conn_for(conn) as aconn:
                        pb_row = aconn.execute(
                            "SELECT stop_loss, price_target FROM prebuy_items WHERE symbol = ?",
                            (sym,),
                        ).fetchone()
                        h_row = aconn.execute(
                            "SELECT stop_loss, price_target FROM portfolio_holdings WHERE symbol = ?",
                            (sym,),
                        ).fetchone()
                    sl = (
                        (pb_row["stop_loss"] if pb_row and pb_row["stop_loss"] else None)
                        or (h_row["stop_loss"] if h_row and h_row["stop_loss"] else None)
                    )
                    pt = (
                        (pb_row["price_target"] if pb_row and pb_row["price_target"] else None)
                        or (h_row["price_target"] if h_row and h_row["price_target"] else None)
                    )
                    if sl and pt and float(sl) > 0 and float(pt) > 0:
                        plan_dict = {"entry_usd": px_val, "stop_usd": float(sl), "target_usd": float(pt)}

                    with alpha_conn_for(conn) as aconn:
                        lean_res = verify_trade_against_portfolio(
                            aconn,
                            symbol=sym,
                            trade_amount_usd=shares * px_val,
                            plan=plan_dict,
                        )
                except Exception:
                    lean_res = None

            base_summary = str(args.get("notes") or f"Total ${shares * px_val:,.2f}")
            violations = (lean_res or {}).get("violations") or []
            if violations:
                warn_text = "; ".join(f"{v['rule']}: {v['message']}" for v in violations[:2])
                summary_text = f"{base_summary} | Guardrail warning: {warn_text}"
            else:
                summary_text = base_summary

            payload_data: Dict[str, Any] = {
                "symbol": sym,
                "trade_side": side,
                "shares": shares,
                "price": px_val,
                "notes": str(args.get("notes") or ""),
            }
            if lean_res is not None:
                payload_data["lean_guardrails"] = lean_res

            pending = _stage_and_maybe_notify_telegram(
                conn,
                action_type="portfolio_trade",
                title=f"{side.upper()} {shares:g} {sym} @ ${px_val:.2f}",
                summary=summary_text,
                payload=payload_data,
                source_channel=ch,
            )

        if pending_out is not None:
            pending_out.append(pending)
        has_violations = bool((lean_res or {}).get("violations"))
        add_action_card(
            cards,
            {
                "id": f"metis-pending-{pending['id']}",
                "title": f"Approval #{pending['id']}: {pending['title']}",
                "subtitle": pending["summary"],
                "badge": "Guardrail Alert" if has_violations else "Pending",
                "action_hash": "#/portfolio",
            },
        )
        result_obj: Dict[str, Any] = {
            "status": "pending_approval",
            "pending_action": pending,
            "instruction": "Ask the user to confirm this action (by Approve click, Telegram button, or voice confirmation).",
        }
        if lean_res is not None:
            result_obj["lean_guardrails"] = lean_res
        return result_obj, f"Staged approval #{pending['id']}: {pending['title']}"

    if fn == "confirm_or_reject_pending_action":
        aid = int(args.get("action_id") or 0)
        approve = bool(args.get("approve"))
        target = get_pending_action(conn, aid)
        if not target:
            raise ValueError(f"Pending action #{aid} not found.")
        if approve and target["action_type"] == "send_external_email":
            return {
                "status": "blocked_needs_button",
                "message": "For security against email prompt-injection, please click Approve on screen or tap Approve in Telegram to send external emails.",
                "pending_action": target,
            }, "Blocked external email self-approval; waiting for UI/Telegram tap"
        resolved = resolve_metis_pending_action(conn, aid, approve=approve, via_ui_or_telegram=True)
        return {"status": resolved["status"], "action": resolved}, resolved["result_text"] or f"Action #{aid} {resolved['status']}"

    if fn == "query_suite_app":
        raw_app = str(args.get("app_id") or "").strip().lower()
        alias_map = {
            "tube": "watchroom",
            "bullpen": "baseball",
            "wayfinder": "trips",
            "parlor": "games",
            "darkroom": "photos",
        }
        for _plugin in discover_app_plugins():
            for _alias in _plugin.metis_aliases:
                alias_map[_alias] = _plugin.app_id
        app_id = alias_map.get(raw_app, raw_app)
        act = str(args.get("action") or "").strip().lower()
        q = str(args.get("query") or "").strip()
        ql = q.lower()

        from .agent_toolkits import (
            _exec_baseball_tool,
            _exec_games_tool,
            _exec_photos_tool,
            _exec_sitroom_tool,
            _exec_watchroom_tool,
            compute_roto_valuations,
        )

        if app_id == "watchroom":
            if act == "queue" or "queue" in ql or ql in {"watchlist", "saved", "my shows", "my movies"}:
                return _exec_watchroom_tool(conn, "get_watch_queue", {}, cards)
            if act == "sports" or ql in {"sports", "my teams", "teams", "scores", "scoreboard", "slate"}:
                return _exec_watchroom_tool(conn, "get_live_sports_and_favorites", {"league": "my_teams"}, cards)
            if act == "devices" or any(k in ql for k in ("tv", "device", "remote", "subscription")):
                return _exec_watchroom_tool(conn, "list_living_room_tv_devices", {}, cards)
            if act == "discover":
                return _exec_watchroom_tool(conn, "discover_on_my_services", {}, cards)
            if q:
                return _exec_watchroom_tool(conn, "search_streaming_titles", {"query": q}, cards)
            q_out, _ = _exec_watchroom_tool(conn, "get_watch_queue", {}, cards)
            sp_out, _ = _exec_watchroom_tool(conn, "get_live_sports_and_favorites", {"league": "my_teams"}, cards)
            return {
                "queue_count": q_out.get("count", 0),
                "queue": q_out.get("queue", []),
                "favorites": sp_out.get("favorites", []),
                "slate": sp_out.get("slate", {}),
            }, f"Loaded {q_out.get('count', 0)} queued title(s) & live sports"

        if app_id == "sitroom":
            if act == "crosscheck" or "crosscheck" in ql or "cross-check" in ql or "calibrated" in ql or "triangulat" in ql:
                from ..apps.sitroom.crosscheck import get_all_theaters_crosscheck, get_threat_crosscheck
                from ..apps.sitroom.theaters import get_theater_map

                tmap = get_theater_map(conn)
                if q and act != "crosscheck":
                    matched_tid = next(
                        (
                            tid
                            for tid, tobj in tmap.items()
                            if tid.lower() == ql or ql in str(tobj.get("name") or "").lower()
                        ),
                        None,
                    )
                    if matched_tid:
                        cc = get_threat_crosscheck(conn, theater=matched_tid, force=False)
                        return cc, f"Threat Cross-Check for {cc['theater_name']}: {cc['verdict_label']} ({cc['calibrated_score']}/100)"
                ov_cc = get_all_theaters_crosscheck(conn, force=False)
                g_cc = ov_cc.get("global_check") or {}
                return ov_cc, (
                    f"Briefcase Threat Cross-Check: {g_cc.get('verdict_label', 'Balanced')} "
                    f"(calibrated {g_cc.get('calibrated_score', 0)}/100 across {len(ov_cc.get('theaters') or [])} theaters)"
                )
            if act == "watches" or "watch" in ql or "alert rule" in ql:
                from ..apps.sitroom.crosscheck import load_cached_rss_articles
                from ..apps.sitroom.intel import fetch_osint_news
                from ..apps.sitroom.watches import evaluate_watch_alerts, list_watch_rules

                rules = list_watch_rules(conn)
                arts = load_cached_rss_articles(conn)
                if not arts:
                    arts, _, _ = fetch_osint_news(conn, theater="all", category="all", q="", force=False)
                ev = evaluate_watch_alerts(conn, arts) or {}
                matched_items = list(ev.get("matches") or [])
                return {
                    "rules": ev.get("rules") or rules,
                    "matches": matched_items[:10],
                    "total_matches": int(ev.get("total_matches") or len(matched_items)),
                }, f"Briefcase Watch Alerts: {len(matched_items)} match(es) across {sum(1 for r in rules if r.get('enabled'))} active rule(s)"
            if act == "polymarket" or "polymarket" in ql or "odds" in ql:
                return _exec_sitroom_tool(
                    conn,
                    "get_polymarket_odds",
                    {"query": q} if q and "polymarket" not in ql else {},
                    cards,
                )
            if act == "impact" or "impact" in ql:
                return _exec_sitroom_tool(conn, "get_geopolitical_market_and_portfolio_impact", {}, cards)
            if act == "wire" or "wire" in ql or "osint" in ql:
                return _exec_sitroom_tool(
                    conn,
                    "get_osint_wire",
                    {"query": q} if q and ql not in {"wire", "osint"} else {},
                    cards,
                )
            if act == "videos" or any(
                kw in ql
                for kw in (
                    "video",
                    "youtube",
                    "perun",
                    "caspian",
                    "shipping",
                    "ward carroll",
                    "anders",
                    "ryan mcbeth",
                    "covert cabal",
                    "sub brief",
                    "good times",
                )
            ):
                return _exec_sitroom_tool(
                    conn,
                    "get_video_briefing_summaries",
                    {"query": q} if q and ql not in {"videos", "video", "youtube"} else {},
                    cards,
                )
            ov, sum_txt = _exec_sitroom_tool(conn, "get_active_theaters_and_flashpoints", {}, cards)
            if q:
                theaters = ov.get("theaters") or []
                matched = next(
                    (
                        t
                        for t in theaters
                        if str(t.get("id") or "").lower() == ql or ql in str(t.get("name") or "").lower()
                    ),
                    None,
                )
                if matched:
                    return _exec_sitroom_tool(conn, "inspect_theater_detail", {"theater_id": matched["id"]}, cards)
                wire_out, _ = _exec_sitroom_tool(conn, "get_osint_wire", {"query": q}, cards)
                return {**ov, "osint_wire": wire_out}, f"Loaded SitRoom overview & OSINT for '{q}'"
            return ov, sum_txt

        if app_id == "baseball":
            did = int(args["detail_id"]) if args.get("detail_id") is not None else None
            base_args: Dict[str, Any] = {"draft_id": did} if did is not None else {}
            if act == "breakouts" or "breakout" in ql or "statcast" in ql:
                return _exec_baseball_tool(conn, "get_statcast_breakouts", {**base_args, "limit": 12}, cards)
            if act == "recommendations" or "recommend" in ql:
                return _exec_baseball_tool(conn, "get_draft_board_recommendations", base_args, cards)
            if act == "exposure" or "exposure" in ql:
                return _exec_baseball_tool(conn, "get_dc_portfolio_exposure", {}, cards)
            if act == "scratchpad" or "scratchpad" in ql or "target" in ql:
                return _exec_baseball_tool(conn, "get_scratchpad_targets", {}, cards)
            if q and ql not in {"valuations", "players", "board"}:
                res = compute_roto_valuations(conn, source="consensus", draft_id=did)
                players = res.get("players") or []
                hits = [
                    {
                        "name": p.get("name"),
                        "team": p.get("team"),
                        "positions": p.get("positions"),
                        "adp": p.get("adp"),
                        "dollar_value": p.get("dollar_value"),
                        "z_total": p.get("z_total"),
                        "drafted_by": p.get("drafted_by"),
                    }
                    for p in players
                    if ql in str(p.get("name") or "").lower() or ql in str(p.get("team") or "").lower()
                ][:15]
                return {"count": len(hits), "players": hits}, f"Matched {len(hits)} Bullpen player(s) for '{q}'"
            return _exec_baseball_tool(conn, "get_player_valuations", {**base_args, "limit": 20}, cards)

        if app_id == "trips":
            from ..apps.trips.db import get_trips_connection, init_trips_db

            init_trips_db()
            tconn = get_trips_connection()
            try:
                today_et = _eastern_now().date().isoformat()
                trip_rows = [dict(r) for r in tconn.execute("SELECT * FROM trips ORDER BY updated_at DESC LIMIT 25").fetchall()]
                try:
                    idea_rows = [
                        dict(r)
                        for r in tconn.execute(
                            """
                            SELECT id, title, destination_city, destination_state, country, airport,
                                   target_season, est_days, est_budget_usd, drive_hours, flight_note,
                                   hook, priority, source
                            FROM trip_ideas
                            ORDER BY CASE WHEN priority = 'next' THEN 0 ELSE 1 END, id DESC
                            LIMIT 20
                            """
                        ).fetchall()
                    ]
                except Exception:
                    idea_rows = []
                try:
                    saved_places = [
                        dict(r)
                        for r in tconn.execute(
                            """
                            SELECT id, name, category, destination_city, destination_state, rating, price_tier, summary
                            FROM trip_saved_places
                            ORDER BY id DESC
                            LIMIT 20
                            """
                        ).fetchall()
                    ]
                except Exception:
                    saved_places = []

                completed_trips = [
                    t
                    for t in trip_rows
                    if str(t.get("status") or "").lower() == "completed"
                    or (str(t.get("status") or "auto").lower() != "active" and str(t.get("end_date") or "") < today_et)
                ]

                if act == "bucket" or "bucket" in ql or "idea" in ql:
                    add_action_card(
                        cards,
                        {
                            "id": "trips-bucket-list",
                            "title": f"Wayfinder Bucket List ({len(idea_rows)} ideas)",
                            "subtitle": f"{len(saved_places)} saved spot(s)",
                            "badge": "Wayfinder",
                            "action_hash": "#/trips/discover?tab=bucket",
                        },
                    )
                    return {
                        "bucket_ideas_count": len(idea_rows),
                        "bucket_ideas": idea_rows,
                        "saved_places_count": len(saved_places),
                        "saved_places": saved_places[:15],
                    }, f"Loaded {len(idea_rows)} Wayfinder Bucket List idea(s) & {len(saved_places)} saved place(s)"

                if act == "scrapbook" or "scrapbook" in ql or "past trip" in ql or "completed" in ql:
                    add_action_card(
                        cards,
                        {
                            "id": "trips-scrapbook",
                            "title": f"Wayfinder Scrapbook ({len(completed_trips)} trips)",
                            "subtitle": "Past trip memories, ratings & highlights",
                            "badge": "Scrapbook",
                            "action_hash": "#/trips/scrapbook",
                        },
                    )
                    return {
                        "completed_count": len(completed_trips),
                        "completed_trips": completed_trips,
                    }, f"Loaded {len(completed_trips)} completed Wayfinder trip(s)"

                did = int(args["detail_id"]) if args.get("detail_id") is not None else None
                chosen = None
                if did is not None:
                    chosen = next((t for t in trip_rows if int(t["id"]) == did), None)
                elif q:
                    chosen = next(
                        (
                            t
                            for t in trip_rows
                            if ql in str(t.get("name") or "").lower()
                            or ql in str(t.get("destination_city") or "").lower()
                        ),
                        None,
                    )
                if chosen is None and trip_rows:
                    chosen = trip_rows[0]
                active_detail: Optional[Dict[str, Any]] = None
                if chosen is not None:
                    tid = int(chosen["id"])
                    active_detail = {
                        "trip": chosen,
                        "items": [
                            dict(r)
                            for r in tconn.execute(
                                "SELECT * FROM trip_items WHERE trip_id = ? ORDER BY day_number, sort_order, id",
                                (tid,),
                            ).fetchall()
                        ],
                        "expenses": [
                            dict(r)
                            for r in tconn.execute(
                                "SELECT * FROM trip_expenses WHERE trip_id = ? ORDER BY id",
                                (tid,),
                            ).fetchall()
                        ],
                        "packing": [
                            dict(r)
                            for r in tconn.execute(
                                "SELECT * FROM trip_packing WHERE trip_id = ? ORDER BY id",
                                (tid,),
                            ).fetchall()
                        ],
                    }
                    add_action_card(
                        cards,
                        {
                            "id": f"trip-{tid}",
                            "title": str(chosen.get("name") or f"Trip #{tid}"),
                            "subtitle": f"{chosen.get('destination_city', '')} · {chosen.get('start_date', '')} to {chosen.get('end_date', '')}".strip(" ·"),
                            "badge": "Wayfinder",
                            "action_hash": "#/trips/itinerary",
                        },
                    )
                return {
                    "count": len(trip_rows),
                    "trips": trip_rows,
                    "active_detail": active_detail,
                    "bucket_ideas_count": len(idea_rows),
                    "bucket_ideas_preview": idea_rows[:8],
                    "saved_places_count": len(saved_places),
                    "completed_trips_count": len(completed_trips),
                }, f"Loaded {len(trip_rows)} Wayfinder trip(s) & {len(idea_rows)} Bucket List idea(s)"
            finally:
                tconn.close()

        if app_id == "games":
            if act == "scoreboard" or "score" in ql:
                return _exec_games_tool(conn, "get_scoreboard_and_history", {}, cards)
            return _exec_games_tool(conn, "list_active_game_rooms", {}, cards)

        if app_id == "photos":
            if act == "on_this_day" or "on this day" in ql or "memory" in ql:
                return _exec_photos_tool(conn, "get_on_this_day_memories", {}, cards)
            if act == "duplicates" or "duplicate" in ql or "burst" in ql:
                return _exec_photos_tool(conn, "list_duplicate_and_burst_stacks", {}, cards)
            if q:
                return _exec_photos_tool(conn, "search_photos_archive", {"query": q}, cards)
            return _exec_photos_tool(conn, "get_darkroom_library_overview", {}, cards)

        if app_id == "chef":
            from ..apps.chef.db import (
                get_chef_connection,
                get_dinner_hopper,
                init_chef_db,
                list_grocery_items,
                list_meal_plan,
                list_pantry_items,
                list_recipes,
            )
            from ..apps.chef.search_engine import search_recipes_indexed

            init_chef_db()
            cconn = get_chef_connection()
            try:
                today_et = _eastern_now().date()
                today_str = today_et.isoformat()
                week_end = (today_et + timedelta(days=6)).isoformat()
                plan_week = list_meal_plan(cconn, start_date=today_str, end_date=week_end)
                tonight = [m for m in plan_week if m["plan_date"] == today_str]
                hopper = get_dinner_hopper(cconn)
                hopper_active = [
                    {
                        "id": int(h["id"]),
                        "recipe_id": h.get("recipe_id"),
                        "title": (h.get("recipe") or {}).get("title") or h.get("custom_title") or "Dinner",
                        "use_first": bool(h.get("use_first")),
                        "plan_date": str(h.get("plan_date") or ""),
                        "servings": int(h.get("servings") or 4),
                        "groceries_synced": bool(h.get("groceries_synced_at")),
                        "total_minutes": (h.get("recipe") or {}).get("total_minutes"),
                        "cuisine": (h.get("recipe") or {}).get("cuisine") or "",
                    }
                    for h in (hopper.get("active") or [])
                ]
                all_pantry = list_pantry_items(cconn)
                expiring_pantry = list_pantry_items(cconn, expiring_within_days=3)
                groceries = [g for g in list_grocery_items(cconn) if not g["checked"]]
                total_recipes = int(cconn.execute("SELECT COUNT(*) FROM chef_recipes").fetchone()[0])
                recipes = search_recipes_indexed(cconn, q=q, limit=10) if q else list_recipes(cconn, limit=10)

                if act == "hopper" or "hopper" in ql:
                    add_action_card(
                        cards,
                        {
                            "id": "chef-dinner-hopper",
                            "title": f"Dinner Hopper ({len(hopper_active)} stocked)",
                            "subtitle": ", ".join(h["title"] for h in hopper_active[:3]) or "Hopper is empty",
                            "badge": "Hopper",
                            "action_hash": "#/chef/plan",
                        },
                    )
                    return {
                        "active": hopper_active,
                        "unsynced_count": int(hopper.get("unsynced_count") or 0),
                        "pinned_count": int(hopper.get("pinned_count") or 0),
                        "cooked_recent": [
                            {
                                "id": int(c["id"]),
                                "title": (c.get("recipe") or {}).get("title") or c.get("custom_title") or "Dinner",
                                "cooked_at": c.get("cooked_at") or "",
                            }
                            for c in (hopper.get("cooked_recent") or [])[:5]
                        ],
                        "expiring_pantry": expiring_pantry[:12],
                    }, f"{len(hopper_active)} active dinner(s) in Hopper ({int(hopper.get('unsynced_count') or 0)} unsynced)"

                if act == "pantry" or "pantry" in ql or "fridge" in ql or "expir" in ql:
                    add_action_card(
                        cards,
                        {
                            "id": "chef-pantry",
                            "title": f"Fridge & Pantry ({len(all_pantry)} items)",
                            "subtitle": f"{len(expiring_pantry)} expiring soon (<=3d)",
                            "badge": "Pantry",
                            "action_hash": "#/chef/groceries?view=pantry",
                        },
                    )
                    return {
                        "pantry_count": len(all_pantry),
                        "expiring_soon_count": len(expiring_pantry),
                        "expiring_pantry": expiring_pantry[:20],
                        "pantry_items": all_pantry[:40],
                    }, f"{len(all_pantry)} pantry item(s) ({len(expiring_pantry)} expiring soon)"

                if act == "groceries":
                    add_action_card(
                        cards,
                        {
                            "id": "chef-groceries",
                            "title": f"Chef Grocery List ({len(groceries)} unchecked)",
                            "subtitle": "Grouped by aisle",
                            "badge": "Groceries",
                            "action_hash": "#/chef/groceries",
                        },
                    )
                    return {"unchecked_count": len(groceries), "groceries": groceries[:40]}, f"{len(groceries)} unchecked grocery item(s)"

                target_hash = "#/chef/plan" if (tonight or hopper_active) else "#/chef/tonight"
                subtitle_txt = (
                    ", ".join((m["recipe"]["title"] if m.get("recipe") else m["custom_title"]) or "Planned meal" for m in tonight)
                    if tonight
                    else f"{len(hopper_active)} in Hopper · {len(expiring_pantry)} expiring pantry · {len(groceries)} groceries"
                )
                add_action_card(
                    cards,
                    {
                        "id": "chef-tonight-summary",
                        "title": "Chef Dinner & Kitchen Overview",
                        "subtitle": subtitle_txt[:140],
                        "badge": "Chef",
                        "action_hash": target_hash,
                    },
                )
                return {
                    "today_date": today_str,
                    "total_recipes": total_recipes,
                    "tonight_meals": tonight,
                    "week_plan": plan_week,
                    "hopper_active": hopper_active,
                    "hopper_unsynced_count": int(hopper.get("unsynced_count") or 0),
                    "pantry_count": len(all_pantry),
                    "expiring_pantry": expiring_pantry[:10],
                    "unchecked_grocery_count": len(groceries),
                    "unchecked_groceries_preview": groceries[:15],
                    "recipes": [
                        {
                            "id": r["id"],
                            "title": r["title"],
                            "total_minutes": r["total_minutes"],
                            "calories": r["calories"],
                            "protein_g": r["protein_g"],
                            "cuisine": r["cuisine"],
                            "source_domain": r.get("source_domain") or "",
                        }
                        for r in recipes
                    ],
                }, f"Loaded Chef ({total_recipes:,} recipes): {len(hopper_active)} in Hopper, {len(tonight)} pinned tonight, {len(expiring_pantry)} expiring pantry, {len(groceries)} grocery items"
            finally:
                cconn.close()

        if app_id == "reel":
            from .toolkits.reel_tools import _exec_reel_tool

            if act == "queue" or "queue" in ql:
                import sqlite3 as _sq
                from ..apps.reel.db import REEL_DB_PATH, list_queue

                items: List[Dict[str, Any]] = []
                if REEL_DB_PATH.exists():
                    rconn = _sq.connect(f"file:{REEL_DB_PATH}?mode=ro", uri=True)
                    rconn.row_factory = _sq.Row
                    try:
                        items = list_queue(rconn)
                    finally:
                        rconn.close()
                for it in items[:4]:
                    add_action_card(
                        cards,
                        {
                            "id": f"reel-q:{it.get('video_id')}",
                            "title": str(it.get("title") or "Queued Video"),
                            "subtitle": str(it.get("channel_title") or "YouTube"),
                            "badge": "Queue",
                            "action_hash": f"#/reel/watch/{it.get('video_id')}",
                        },
                    )
                if not items:
                    add_action_card(
                        cards,
                        {
                            "id": "reel-queue-empty",
                            "title": "Reel Watch Queue (0 videos)",
                            "subtitle": "Queue is currently empty",
                            "badge": "Reel",
                            "action_hash": "#/reel/queue",
                        },
                    )
                return {"count": len(items), "queue": items}, f"Loaded Reel watch queue ({len(items)} video(s))"
            if act == "channels" or "channel" in ql or "folder" in ql:
                return _exec_reel_tool(conn, "list_reel_channels_and_folders", {}, cards)
            if (act == "search" or "search" in ql) and q:
                return _exec_reel_tool(conn, "search_reel_youtube", {"query": q}, cards)
            return _exec_reel_tool(conn, "get_reel_inbox", {"query": q, "limit": 10}, cards)

        _plugin = get_app_plugin(app_id)
        if _plugin is not None and _plugin.metis_query is not None:
            return _plugin.metis_query(act, q, ql, cards)

        raise ValueError(f"Unknown suite app '{raw_app}'.")

    if fn == "sidequest_gaming_copilot":
        act = str(args.get("action") or "search").strip().lower()
        gid = str(args.get("game_id") or "").strip() or _ma()._default_sidequest_game_id()
        pan_map = True if args.get("pan_map") is None else bool(args.get("pan_map"))
        from ..apps.sidequest.db import (
            add_journal_entry,
            compute_crafting_plan,
            create_pin,
            find_nearest_resources,
            get_sidequest_connection,
            get_workspace,
        )

        sconn = get_sidequest_connection()
        try:
            emitted: List[Dict[str, Any]] = []
            if act == "nearest_resources":
                ws = get_workspace(sconn, game_id=gid)
                cats = [str(c) for c in (args.get("categories") or []) if str(c).strip()]
                if not cats and args.get("query"):
                    cats = [str(args["query"]).strip()]
                res = find_nearest_resources(sconn, gid, ws.game.base_x, ws.game.base_y, cats, radius=300.0)
                first_pin = None
                for grp in res.groups:
                    if grp.nearest:
                        first_pin = grp.nearest[0]
                        break
                if pan_map:
                    emitted.append(push_ui_command({"type": "set_desk_mode", "mode": "sidequest"}))
                    if first_pin:
                        emitted.append(
                            push_ui_command(
                                {
                                    "type": "sidequest_map",
                                    "action": "focus_pin",
                                    "gameId": gid,
                                    "pinId": first_pin.pin_id,
                                    "label": first_pin.title,
                                }
                            )
                        )
                    elif cats:
                        emitted.append(
                            push_ui_command(
                                {
                                    "type": "sidequest_map",
                                    "action": "focus_categories",
                                    "gameId": gid,
                                    "categories": cats,
                                    "openFinder": True,
                                }
                            )
                        )
                if ui_cmds_out is not None:
                    ui_cmds_out.extend(emitted)
                return {**res.model_dump(), "ui_commands": emitted}, f"Found nearest {cats or 'resources'} in {ws.game.name}"

            if act == "crafting_bom":
                target = str(args.get("recipe_name") or args.get("query") or "").strip()
                qty = max(1, min(999, int(args.get("quantity") or 1)))
                plan = compute_crafting_plan(sconn, gid, target, quantity=qty)
                return plan.model_dump(), f"Crafting plan for {plan.recipe.name} x{qty}"

            if act == "drop_pin":
                title = str(args.get("pin_title") or args.get("query") or "Metis Pin").strip()
                x = float(args.get("x") or 500.0)
                y = float(args.get("y") or 500.0)
                pin = create_pin(
                    sconn,
                    gid,
                    {
                        "title": title,
                        "category": str((args.get("categories") or ["Point of Interest"])[0]),
                        "group_name": "Settlements & POIs",
                        "x": x,
                        "y": y,
                        "description": str(args.get("notes") or "Pinned by Metis"),
                    },
                )
                if pan_map:
                    emitted.append(push_ui_command({"type": "set_desk_mode", "mode": "sidequest"}))
                    emitted.append(
                        push_ui_command(
                            {
                                "type": "sidequest_map",
                                "action": "focus_pin",
                                "gameId": gid,
                                "pinId": pin.id,
                                "label": pin.title,
                            }
                        )
                    )
                    if ui_cmds_out is not None:
                        ui_cmds_out.extend(emitted)
                return {"pin": pin.model_dump(), "ui_commands": emitted}, f"Dropped pin '{pin.title}'"

            if act == "journal_note":
                entry = add_journal_entry(
                    sconn,
                    gid,
                    title=str(args.get("pin_title") or args.get("query") or "Metis Session Note"),
                    body=str(args.get("notes") or ""),
                    tags=["metis"],
                )
                return entry.model_dump(), f"Saved Sidequest journal note '{entry.title}'"

            # Default: 'search' workspace quests/pins/recipes
            ws = get_workspace(sconn, game_id=gid)
            ql = str(args.get("query") or "").strip().lower()
            matching_pins = [p for p in ws.pins if not ql or ql in p.title.lower() or ql in p.category.lower()][:8]
            matching_quests = [q for q in ws.quests if not ql or ql in q.title.lower() or ql in q.summary.lower()][:6]
            matching_recipes = [r for r in ws.recipes if not ql or ql in r.name.lower()][:6]
            if pan_map and matching_pins and ql:
                emitted.append(push_ui_command({"type": "set_desk_mode", "mode": "sidequest"}))
                emitted.append(
                    push_ui_command(
                        {
                            "type": "sidequest_map",
                            "action": "focus_pin",
                            "gameId": gid,
                            "pinId": matching_pins[0].id,
                            "label": matching_pins[0].title,
                        }
                    )
                )
                if ui_cmds_out is not None:
                    ui_cmds_out.extend(emitted)
            return {
                "game": ws.game.name,
                "pins": [{"id": p.id, "title": p.title, "category": p.category, "x": p.x, "y": p.y} for p in matching_pins],
                "quests": [{"id": q.id, "title": q.title, "status": q.status, "summary": q.summary[:220]} for q in matching_quests],
                "recipes": [{"id": r.id, "name": r.name, "station": r.station} for r in matching_recipes],
                "ui_commands": emitted,
            }, f"Searched {ws.game.name} ({len(matching_pins)} pins, {len(matching_quests)} quests)"
        finally:
            sconn.close()

    if fn == "play_interactive_game":
        res = run_metis_arcade_action(
            conn,
            action=str(args.get("action") or "status"),
            mode=args.get("mode"),
            topic=args.get("topic"),
            user_input=args.get("user_input"),
        )
        return res, str(res.get("message") or "Arcade updated")[:120]

    if fn == "check_gmail_inbox":
        mid = str(args.get("message_id") or "").strip()
        if mid:
            msg = read_gmail_message(conn, mid)
            return msg, f"Read email '{msg['subject']}'"
        msgs = list_gmail_messages(
            conn,
            query=str(args.get("query") or ""),
            unread_only=bool(args.get("unread_only", False)),
            max_results=int(args.get("max_results") or 6),
        )
        return {"count": len(msgs), "messages": msgs}, f"Listed {len(msgs)} Gmail messages"

    if fn == "send_email_via_metis":
        res = send_or_stage_gmail(
            conn,
            to_address=str(args.get("to") or ""),
            subject=str(args.get("subject") or ""),
            body=str(args.get("body") or ""),
            source_channel=ch,
        )
        if res.get("status") == "pending_approval" and res.get("pending_action"):
            p = res["pending_action"]
            if pending_out is not None:
                pending_out.append(p)
            cfg = get_metis_config(conn)
            if cfg.get("telegram_enabled") and ch != "telegram":
                try:
                    _ma().send_telegram_push(
                        conn,
                        f"Metis External Email Approval (#{p['id']}):\n{p['title']}\n{p['summary']}",
                        silent=is_in_quiet_hours(cfg),
                        pending_action_id=int(p["id"]),
                    )
                except Exception:
                    pass
            add_action_card(
                cards,
                {
                    "id": f"metis-email-{p['id']}",
                    "title": p["title"],
                    "subtitle": p["summary"],
                    "badge": "Approve to Send",
                },
            )
            return res, f"Staged external email #{p['id']} for button approval"
        return res, f"Sent self-email to {res.get('to')}"

    if fn == "send_telegram_note":
        res = _ma().send_telegram_push(conn, str(args.get("message") or ""), silent=False)
        return res, "Sent Telegram message" if res.get("ok") else str(res.get("skipped") or "Skipped")

    if fn == "control_desk_timer":
        act = str(args.get("action") or "status").strip().lower()
        t_state = control_desk_timer(
            conn,
            action=act,
            minutes=args.get("minutes"),
            seconds=args.get("seconds"),
            label=args.get("label"),
            emit_ui_command=False,
        )
        emitted: List[Dict[str, Any]] = []
        if act != "status":
            cmd = push_ui_command({"type": "desk_timer", "timer": t_state})
            emitted.append(cmd)
            if ui_cmds_out is not None:
                ui_cmds_out.append(cmd)

        lbl = str(t_state.get("label") or "").strip()
        lbl_badge = f" · {lbl}" if lbl else ""
        add_action_card(
            cards,
            {
                "id": "metis-desk-timer",
                "title": f"Desk Timer: {str(t_state['status']).title()} ({t_state['remaining_formatted']})",
                "subtitle": lbl or "Credenza Desk Companion",
                "badge": "Timer" + lbl_badge,
                "action_hash": "#/companion",
            },
        )
        return {
            "ok": True,
            "timer": t_state,
            "ui_commands": emitted,
        }, f"Timer {t_state['status']}: {t_state['remaining_formatted']}{lbl_badge}"

    if fn == "manage_desk_pad":
        from .metis_desk_pad_notes import (
            get_desk_pad_note,
            list_desk_pad_notes,
            save_desk_pad_note,
        )

        act = str(args.get("action") or "read").strip().lower()
        if act in ("list_notes", "search_notes"):
            query = str(args.get("query") or args.get("title") or "").strip()
            notes = list_desk_pad_notes(conn, query=query, limit=20)
            include_full = len(notes) <= 3
            out_notes = [
                {
                    "id": n["id"],
                    "title": n["title"],
                    "updated_at": n["updated_at"],
                    "preview": n["content"][:200],
                    **({"content": n["content"]} if include_full else {}),
                }
                for n in notes
            ]
            summary = f"Found {len(notes)} saved Desk Pad note(s)" + (f" matching '{query}'" if query else "")
            return {"ok": True, "notes": out_notes, "count": len(notes)}, summary

        if act == "read_note":
            raw_nid = args.get("note_id")
            note = None
            if raw_nid is not None and str(raw_nid).strip().isdigit():
                note = get_desk_pad_note(conn, int(str(raw_nid).strip()))
            else:
                q = str(args.get("query") or args.get("title") or "").strip()
                matches = list_desk_pad_notes(conn, query=q, limit=1)
                note = matches[0] if matches else None
            if not note:
                return {"ok": False, "error": "Saved note not found."}, "Saved Desk Pad note not found"
            return {"ok": True, "note": note}, f"Read saved note: {note['title']}"

        if act == "save_note":
            raw_content = args.get("content")
            content = str(raw_content) if (raw_content is not None and str(raw_content).strip()) else str(get_desk_pad(conn).get("content") or "")
            raw_nid = args.get("note_id")
            note_id = int(str(raw_nid).strip()) if (raw_nid is not None and str(raw_nid).strip().isdigit()) else None
            try:
                note = save_desk_pad_note(
                    conn,
                    title=str(args.get("title") or ""),
                    content=content,
                    note_id=note_id,
                )
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}, str(exc)
            add_action_card(
                cards,
                {
                    "id": f"metis-desk-pad-note-{note['id']}",
                    "title": "Saved Desk Pad Note",
                    "subtitle": note["title"],
                    "badge": "Saved Note",
                    "action_hash": "#/metis",
                },
            )
            return {"ok": True, "note": note}, f"Saved Desk Pad note: {note['title']}"

        pad_state = manage_desk_pad(
            conn,
            action=act,
            content=args.get("content"),
            updated_by="metis",
            emit_ui_command=False,
        )
        emitted: List[Dict[str, Any]] = []
        is_read = act in ("read", "get", "status")
        if not is_read:
            cmd = push_ui_command({"type": "desk_pad", "pad": pad_state})
            emitted.append(cmd)
            if ui_cmds_out is not None:
                ui_cmds_out.append(cmd)

        raw_txt = str(pad_state.get("content") or "")
        collapsed = " | ".join(line.strip() for line in raw_txt.splitlines() if line.strip())
        subtitle = (collapsed[:117] + "...") if len(collapsed) > 120 else (collapsed or "(Empty)")
        add_action_card(
            cards,
            {
                "id": "metis-desk-pad",
                "title": "Desk Pad" if is_read else "Desk Pad Updated",
                "subtitle": subtitle,
                "badge": "Desk Pad",
                "action_hash": "#/companion",
            },
        )
        summary = (
            f"Read Desk Pad ({pad_state['char_count']} chars)"
            if is_read
            else f"Desk Pad {act} ({pad_state['char_count']} chars)"
        )
        return {
            "ok": True,
            "pad": pad_state,
            "ui_commands": emitted,
        }, summary

    if fn == "manage_tasks":
        act = str(args.get("action") or "list").strip().lower()
        res = resolve_and_manage_task(
            conn,
            action=act,
            task_id=args.get("task_id"),
            match_query=args.get("match_query"),
            title=args.get("title"),
            notes=args.get("notes"),
            due_at=args.get("due_at"),
            snooze=args.get("snooze"),
            status_filter=args.get("status_filter") or "open",
            priority=args.get("priority"),
            app_tag=args.get("app_tag"),
            recurrence=args.get("recurrence"),
            pinned_today=args.get("pinned_today"),
            source="metis",
        )
        emitted_task_cmds: List[Dict[str, Any]] = []
        if act not in ("list", "read", "status"):
            cmd = push_ui_command(
                {
                    "type": "tasks_changed",
                    "action": act,
                    "task": res.get("task"),
                    "deleted_id": res.get("deleted_id"),
                }
            )
            emitted_task_cmds.append(cmd)
            if ui_cmds_out is not None:
                ui_cmds_out.append(cmd)

        def _emit_task_card(t_obj: Dict[str, Any], header_label: str) -> None:
            due_lbl = format_due_label_et(t_obj.get("due_at"))
            prio_lbl = f"P{t_obj.get('priority', 2)}"
            tag_lbl = f" · #{t_obj['app_tag']}" if t_obj.get("app_tag") else ""
            sub = f"{t_obj['title']}" + (f" · {due_lbl}" if due_lbl else " · To-Do")
            add_action_card(
                cards,
                {
                    "id": f"metis-task-{t_obj['id']}",
                    "kind": "task",
                    "task_id": t_obj["id"],
                    "task": t_obj,
                    "title": header_label,
                    "subtitle": sub[:140],
                    "badge": f"{prio_lbl} · Reminder" if t_obj.get("due_at") else f"{prio_lbl} · To-Do",
                    "meta": tag_lbl.lstrip(" · "),
                    "action_hash": "#/companion",
                },
            )

        task_obj = res.get("task")
        if task_obj:
            _emit_task_card(task_obj, f"Task {res['status'].title()}")
            if isinstance(task_obj.get("next_task"), dict):
                _emit_task_card(task_obj["next_task"], "Next Recurrence Scheduled")
            summary = f"{res['status'].title()}: {task_obj['title']}"
        elif act == "delete":
            summary = f"Deleted reminder/to-do: {res.get('title')}"
        else:
            listed = res.get("tasks") or []
            for t_item in listed[:6]:
                _emit_task_card(t_item, "Open Task" if t_item.get("status") == "open" else "Done Task")
            summary = f"Listed {res.get('count', 0)} reminder(s)/to-do(s)"
        return {"ok": True, **res, "ui_commands": emitted_task_cmds}, summary

    if fn == "deliver_proactive_briefing":
        btype = str(args.get("brief_type") or "morning").strip().lower()
        brief = compose_executive_briefing(conn, brief_type=btype)
        now_et = _eastern_now(datetime.now(timezone.utc))
        today_et = now_et.strftime("%Y-%m-%d")
        cat = "day_wrap" if brief["brief_type"] == "day_wrap" else "morning_brief"
        act_hash = "#/portfolio" if cat == "day_wrap" else "#/markets"
        nudge_rec = None
        if args.get("persist_nudge", True):
            nudge_rec = upsert_nudge(
                conn,
                dedup_key=f"{cat}:{today_et}",
                category=cat,
                severity="info",
                title=brief["title"],
                body=brief["body"],
                action_hash=act_hash,
            )
        if args.get("email_self"):
            cfg = get_metis_config(conn)
            if cfg.get("gmail_enabled") and cfg.get("gmail_address"):
                try:
                    send_or_stage_gmail(
                        conn,
                        to_address=str(cfg["gmail_address"]),
                        subject=f"{brief['title']} ({today_et})",
                        body=brief["body"],
                        source_channel="proactive",
                    )
                except Exception:
                    pass
        add_action_card(
            cards,
            {
                "id": f"metis-brief-{cat}",
                "title": brief["title"],
                "subtitle": brief["body"][:140],
                "badge": "Day Wrap" if cat == "day_wrap" else "Morning Brief",
                "action_hash": act_hash,
            },
        )
        return {**brief, "nudge": nudge_rec}, f"Compiled {brief['title']}"

    if fn == "manage_metis_nudges":
        act = str(args.get("action") or "list").strip().lower()
        nid = int(args["nudge_id"]) if args.get("nudge_id") is not None else None
        if act == "list":
            items = list_nudges(conn, unread_only=False, limit=20)
            return {"count": len(items), "unread_count": sum(1 for n in items if not n["read"]), "nudges": items}, f"Listed {len(items)} active nudges"
        if act == "mark_read":
            cnt = mark_nudges_read(conn, [nid] if nid is not None else None)
            return {"ok": True, "marked": cnt}, f"Marked {cnt} nudge(s) read"
        if act == "clear_read":
            cnt = dismiss_nudges(conn, read_only=True)
            return {"ok": True, "dismissed": cnt}, f"Cleared {cnt} read nudge(s)"
        if act in ("clear_all", "clear"):
            cnt = dismiss_nudges(conn)
            return {"ok": True, "dismissed": cnt}, f"Cleared {cnt} nudge(s)"
        if act == "dismiss":
            if nid is None:
                raise ValueError("nudge_id is required to dismiss a single nudge.")
            cnt = dismiss_nudges(conn, nudge_ids=[nid])
            return {"ok": True, "dismissed": cnt}, f"Dismissed nudge #{nid}"
        raise ValueError(f"Unsupported nudge action '{act}'.")

    if fn == "manage_chef_kitchen":
        from ..apps.chef.db import (
            add_or_merge_grocery_item,
            create_meal_plan_entry,
            format_grocery_list_for_telegram,
            format_hopper_for_telegram,
            get_chef_connection,
            get_dinner_hopper,
            init_chef_db,
            list_grocery_items,
            list_meal_plan,
            list_pantry_items,
            mark_hopper_entry_cooked,
            update_meal_plan_entry,
        )

        init_chef_db()
        cconn = get_chef_connection()
        try:
            act = str(args.get("action") or "tonight").strip().lower()
            today_str = _eastern_now().date().isoformat()
            p_date = str(args.get("plan_date") or today_str).strip() or today_str
            slot = str(args.get("meal_slot") or "dinner").strip().lower() or "dinner"

            if act == "hopper":
                hopper = get_dinner_hopper(cconn)
                active_list = [
                    {
                        "id": int(h["id"]),
                        "recipe_id": h.get("recipe_id"),
                        "title": (h.get("recipe") or {}).get("title") or h.get("custom_title") or "Dinner",
                        "use_first": bool(h.get("use_first")),
                        "plan_date": str(h.get("plan_date") or ""),
                        "servings": int(h.get("servings") or 4),
                        "groceries_synced": bool(h.get("groceries_synced_at")),
                        "total_minutes": (h.get("recipe") or {}).get("total_minutes"),
                    }
                    for h in (hopper.get("active") or [])
                ]
                expiring = list_pantry_items(cconn, expiring_within_days=3)
                add_action_card(
                    cards,
                    {
                        "id": "chef-dinner-hopper",
                        "title": f"Dinner Hopper ({len(active_list)} dinners)",
                        "subtitle": ", ".join(h["title"] for h in active_list[:3]) or "Hopper is empty",
                        "badge": "Hopper",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {
                    "active": active_list,
                    "use_first_items": [h for h in active_list if h["use_first"]],
                    "unsynced_count": int(hopper.get("unsynced_count") or 0),
                    "pinned_count": int(hopper.get("pinned_count") or 0),
                    "cooked_recent": [
                        {
                            "id": int(c["id"]),
                            "title": (c.get("recipe") or {}).get("title") or c.get("custom_title") or "Dinner",
                            "cooked_at": c.get("cooked_at") or "",
                        }
                        for c in (hopper.get("cooked_recent") or [])[:5]
                    ],
                    "expiring_pantry": expiring[:12],
                }, f"{len(active_list)} active dinner(s) in Hopper ({int(hopper.get('unsynced_count') or 0)} unsynced)"

            if act == "add_to_hopper":
                rid = int(args["recipe_id"]) if args.get("recipe_id") is not None else None
                raw_title = str(args.get("title") or args.get("query") or "").strip()
                if rid is None and not raw_title:
                    raise ValueError("recipe_id or title is required for add_to_hopper.")
                entry = create_meal_plan_entry(
                    cconn,
                    {
                        "plan_date": "",
                        "meal_slot": slot,
                        "recipe_id": rid,
                        "custom_title": raw_title,
                        "servings": 4,
                        "status": "active",
                        "use_first": bool(args.get("use_first", False)),
                    },
                )
                lbl = (entry.get("recipe") or {}).get("title") or entry.get("custom_title") or "Dinner"
                add_action_card(
                    cards,
                    {
                        "id": f"chef-hopper-{entry['id']}",
                        "title": f"Added to Hopper: {lbl}",
                        "subtitle": "Use First priority" if entry.get("use_first") else "Ready in Dinner Hopper",
                        "badge": "Hopper",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {"entry": entry}, f"Added '{lbl}' to Dinner Hopper"

            if act == "mark_hopper_cooked":
                hopper = get_dinner_hopper(cconn)
                active = hopper.get("active") or []
                target = None
                if args.get("entry_id") is not None:
                    eid = int(args["entry_id"])
                    target = next((h for h in active if int(h["id"]) == eid), None)
                else:
                    match_q = str(args.get("title") or args.get("query") or "").strip().lower()
                    if match_q:
                        target = next(
                            (
                                h
                                for h in active
                                if match_q in str((h.get("recipe") or {}).get("title") or h.get("custom_title") or "").lower()
                            ),
                            None,
                        )
                if target is None:
                    raise ValueError("Matching active Dinner Hopper entry not found.")
                updated = mark_hopper_entry_cooked(cconn, int(target["id"]), log_cook=True)
                lbl = ((updated or target).get("recipe") or {}).get("title") or (updated or target).get("custom_title") or "Dinner"
                add_action_card(
                    cards,
                    {
                        "id": f"chef-cooked-{target['id']}",
                        "title": f"Cooked: {lbl}",
                        "subtitle": "Moved to Cooked Recently",
                        "badge": "Chef",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {"entry": updated}, f"Marked '{lbl}' cooked"

            if act == "send_hopper_telegram":
                msg = format_hopper_for_telegram(cconn)
                res = _ma().send_telegram_push(conn, msg)
                if not res.get("ok"):
                    raise ValueError(str(res.get("error") or "Telegram send failed"))
                return {"ok": True, "message": msg}, "Sent Dinner Hopper lineup to Telegram"

            if act == "search_recipes":
                from ..apps.chef.search_engine import (
                    match_vault_recipes_indexed,
                    search_recipes_indexed,
                )

                raw_ings = args.get("items") or []
                if isinstance(raw_ings, str):
                    raw_ings = [x.strip() for x in raw_ings.split(",") if x.strip()]
                q_str = str(args.get("query") or "").strip()
                cuis = str(args.get("cuisine") or "").strip()
                dom = str(args.get("source_domain") or "").strip()
                scope_val = str(args.get("scope") or "all").strip()
                max_m = int(args["max_minutes"]) if args.get("max_minutes") is not None else None
                max_c = int(args["max_calories"]) if args.get("max_calories") is not None else None
                min_p = int(args["min_protein"]) if args.get("min_protein") is not None else None

                if raw_ings:
                    res = match_vault_recipes_indexed(
                        cconn,
                        ingredients=[str(x) for x in raw_ings],
                        mood=q_str,
                        max_minutes=max_m,
                        max_calories=max_c,
                        min_protein=min_p,
                        cuisine=cuis,
                        scope=scope_val,
                        use_pantry=True,
                        limit=10,
                    )
                    for m in res["matches"][:3]:
                        r = m["recipe"]
                        add_action_card(
                            cards,
                            {
                                "id": f"chef-recipe-{r['id']}",
                                "title": r["title"],
                                "subtitle": f"{m['match_pct']}% match · {r['total_minutes']}m · {r['calories'] or '—'} kcal",
                                "badge": "Cook Mode",
                                "action_hash": f"#/chef/cook/{r['id']}",
                            },
                        )
                    return {
                        "searched_count": res["searched_count"],
                        "recipes": [
                            {
                                "id": m["recipe"]["id"],
                                "title": m["recipe"]["title"],
                                "cuisine": m["recipe"]["cuisine"],
                                "total_minutes": m["recipe"]["total_minutes"],
                                "calories": m["recipe"]["calories"],
                                "protein_g": m["recipe"]["protein_g"],
                                "match_pct": m["match_pct"],
                                "matched_ingredients": m["matched_ingredients"],
                                "missing_ingredients": m["missing_ingredients"],
                            }
                            for m in res["matches"]
                        ],
                    }, f"Found {len(res['matches'])} ingredient-matched recipe(s) across {res['searched_count']:,}"

                recs = search_recipes_indexed(
                    cconn,
                    q=q_str,
                    scope=scope_val,
                    cuisine=cuis,
                    source_domain=dom,
                    max_minutes=max_m,
                    max_calories=max_c,
                    min_protein=min_p,
                    limit=12,
                )
                for r in recs[:3]:
                    add_action_card(
                        cards,
                        {
                            "id": f"chef-recipe-{r['id']}",
                            "title": r["title"],
                            "subtitle": f"{r['total_minutes']}m · {r['calories'] or '—'} kcal · {r['cuisine'] or r['category']}",
                            "badge": "Cook Mode",
                            "action_hash": f"#/chef/cook/{r['id']}",
                        },
                    )
                return {
                    "count": len(recs),
                    "recipes": [
                        {
                            "id": r["id"],
                            "title": r["title"],
                            "cuisine": r["cuisine"],
                            "source_domain": r.get("source_domain") or "",
                            "total_minutes": r["total_minutes"],
                            "calories": r["calories"],
                            "protein_g": r["protein_g"],
                        }
                        for r in recs
                    ],
                }, f"Found {len(recs)} Chef recipe(s)"

            if act == "zero_waste_plan":
                from ..apps.chef.search_engine import build_zero_waste_week_plan

                days_n = int(args.get("days") or 5)
                plan = build_zero_waste_week_plan(
                    cconn,
                    start_date=p_date,
                    days=days_n,
                    max_minutes=int(args["max_minutes"]) if args.get("max_minutes") is not None else None,
                    max_calories=int(args["max_calories"]) if args.get("max_calories") is not None else None,
                    scope=str(args.get("scope") or "all"),
                )
                saved_cnt = 0
                if args.get("save_to_plan"):
                    for ent in plan["entries"]:
                        create_meal_plan_entry(cconn, ent)
                        saved_cnt += 1
                add_action_card(
                    cards,
                    {
                        "id": "chef-zero-waste-plan",
                        "title": f"Zero-Waste Menu ({len(plan['entries'])} dinners)",
                        "subtitle": plan["savings_summary"][:120],
                        "badge": "Meal Plan",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {
                    "saved": saved_cnt,
                    "savings_summary": plan["savings_summary"],
                    "shared_perishables": plan["shared_perishables"],
                    "entries": [
                        {
                            "plan_date": e["plan_date"],
                            "recipe_id": e["recipe_id"],
                            "title": e["recipe"]["title"] if e.get("recipe") else e["custom_title"],
                            "notes": e["notes"],
                        }
                        for e in plan["entries"]
                    ],
                }, plan["savings_summary"]

            if act == "tonight":
                meals = list_meal_plan(cconn, start_date=p_date, end_date=p_date)
                hopper = get_dinner_hopper(cconn)
                hopper_active = [
                    {
                        "id": int(h["id"]),
                        "recipe_id": h.get("recipe_id"),
                        "title": (h.get("recipe") or {}).get("title") or h.get("custom_title") or "Dinner",
                        "use_first": bool(h.get("use_first")),
                        "plan_date": str(h.get("plan_date") or ""),
                        "servings": int(h.get("servings") or 4),
                        "total_minutes": (h.get("recipe") or {}).get("total_minutes"),
                    }
                    for h in (hopper.get("active") or [])
                ]
                all_pantry = list_pantry_items(cconn)
                expiring = list_pantry_items(cconn, expiring_within_days=3)
                for m in meals[:2]:
                    rec = m.get("recipe")
                    add_action_card(
                        cards,
                        {
                            "id": f"chef-tonight-{m['id']}",
                            "title": (rec["title"] if rec else m["custom_title"]) or "Planned Meal",
                            "subtitle": m["prep_reminder_text"] or f"{m['servings']} servings · {m['meal_slot']}",
                            "badge": "Cook Mode" if rec else "Meal Plan",
                            "action_hash": f"#/chef/cook/{rec['id']}" if rec else "#/chef/plan",
                        },
                    )
                if not meals and hopper_active:
                    add_action_card(
                        cards,
                        {
                            "id": "chef-tonight-hopper",
                            "title": f"Dinner Hopper ({len(hopper_active)} ready)",
                            "subtitle": ", ".join(h["title"] for h in hopper_active[:3]),
                            "badge": "Hopper",
                            "action_hash": "#/chef/plan",
                        },
                    )
                return {
                    "plan_date": p_date,
                    "meals": meals,
                    "hopper_active": hopper_active,
                    "expiring_pantry": expiring[:12],
                    "pantry_count": len(all_pantry),
                }, f"Found {len(meals)} pinned meal(s) for {p_date}, {len(hopper_active)} in Hopper, {len(expiring)} expiring pantry item(s)"

            if act == "add_grocery":
                raw_items = args.get("items") or []
                if isinstance(raw_items, str):
                    raw_items = [x.strip() for x in raw_items.split(",")]
                added = []
                for item in raw_items:
                    clean = str(item).strip()
                    if clean:
                        added.append(add_or_merge_grocery_item(cconn, item_name=clean))
                unchecked = [g for g in list_grocery_items(cconn) if not g["checked"]]
                add_action_card(
                    cards,
                    {
                        "id": "chef-grocery-add",
                        "title": f"Added {len(added)} to Grocery List",
                        "subtitle": f"{len(unchecked)} unchecked items",
                        "badge": "Groceries",
                        "action_hash": "#/chef/groceries",
                    },
                )
                return {"added": added, "unchecked_count": len(unchecked)}, f"Added {len(added)} item(s) to Chef groceries"

            if act == "send_grocery_telegram":
                msg = format_grocery_list_for_telegram(cconn)
                res = _ma().send_telegram_push(conn, msg)
                if not res.get("ok"):
                    raise ValueError(str(res.get("error") or "Telegram send failed"))
                return {"ok": True, "message": msg}, "Sent grocery list to Telegram"

            if act == "plan_meal":
                rid = int(args["recipe_id"]) if args.get("recipe_id") is not None else None
                entry = create_meal_plan_entry(
                    cconn,
                    {
                        "plan_date": p_date,
                        "meal_slot": slot,
                        "recipe_id": rid,
                        "custom_title": str(args.get("title") or "").strip(),
                        "servings": 4,
                        "prep_reminder_time": str(args.get("prep_reminder_time") or "").strip(),
                        "prep_reminder_text": str(args.get("prep_reminder_text") or "").strip(),
                    },
                )
                add_action_card(
                    cards,
                    {
                        "id": f"chef-plan-{entry['id']}",
                        "title": f"Planned {p_date}: {(entry['recipe']['title'] if entry.get('recipe') else entry['custom_title'])}",
                        "subtitle": entry["prep_reminder_text"] or "Saved to Meal Plan",
                        "badge": "Meal Plan",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {"entry": entry}, f"Scheduled meal for {p_date}"

            if act == "set_prep_reminder":
                r_time = str(args.get("prep_reminder_time") or "").strip()
                r_text = str(args.get("prep_reminder_text") or "").strip()
                if not r_time or not r_text:
                    raise ValueError("prep_reminder_time (HH:MM) and prep_reminder_text are required.")
                existing = list_meal_plan(cconn, start_date=p_date, end_date=p_date)
                rid = int(args["recipe_id"]) if args.get("recipe_id") is not None else None
                target = None
                if rid is not None:
                    target = next((m for m in existing if m.get("recipe_id") == rid), None)
                if target is None and existing:
                    target = next((m for m in existing if m.get("meal_slot") == slot), existing[0])
                if target is not None:
                    entry = update_meal_plan_entry(
                        cconn,
                        target["id"],
                        {"prep_reminder_time": r_time, "prep_reminder_text": r_text},
                    )
                else:
                    entry = create_meal_plan_entry(
                        cconn,
                        {
                            "plan_date": p_date,
                            "meal_slot": slot,
                            "recipe_id": rid,
                            "custom_title": str(args.get("title") or "Dinner Prep").strip(),
                            "servings": 4,
                            "prep_reminder_time": r_time,
                            "prep_reminder_text": r_text,
                        },
                    )
                add_action_card(
                    cards,
                    {
                        "id": f"chef-prep-{p_date}",
                        "title": f"Prep Reminder ({r_time} ET)",
                        "subtitle": r_text,
                        "badge": "Chef Reminder",
                        "action_hash": "#/chef/plan",
                    },
                )
                return {"entry": entry}, f"Set prep reminder for {p_date} at {r_time} ET"

            raise ValueError(f"Unsupported manage_chef_kitchen action '{act}'.")
        finally:
            cconn.close()

    if fn == "search_web":
        return _ma()._exec_metis_web_search(conn, args, cards)

    if fn == "scrape_web_page":
        return _ma()._exec_metis_scrape_web_page(conn, args, cards)

    if fn == "deep_research_web":
        from .metis_suite_tools import exec_deep_research_web

        out, summary = exec_deep_research_web(args)
        if out.get("sources"):
            add_action_card(
                cards,
                {
                    "id": f"metis-research-{int(time.time())}",
                    "title": f"Deep Research: {str(args.get('query') or '')[:60]}",
                    "subtitle": f"{len(out['sources'])} cited source(s) · {out.get('depth', 'standard')}",
                    "badge": "Atlas Intel",
                },
            )
        return out, summary

    if fn == "discover_website":
        from .metis_suite_tools import exec_discover_website

        return exec_discover_website(args)

    if fn == "read_rsshub_feed":
        from .metis_suite_tools import exec_read_rsshub_feed

        return exec_read_rsshub_feed(args)

    if fn == "lookup_alexandria_market_intel":
        from ..apps.stocks.alexandria_intel import execute_alexandria_tool

        return execute_alexandria_tool(args, core_conn=conn)

    if fn == "query_atlas_homelab":
        from .metis_suite_tools import exec_query_atlas_homelab

        return exec_query_atlas_homelab(args)

    if fn == "query_cogworks":
        from .metis_suite_tools import exec_query_cogworks

        return exec_query_cogworks(args)

    if fn == "query_dude_page":
        from .metis_suite_tools import exec_query_dude_page

        return exec_query_dude_page(args)

    raise ValueError(f"Unknown Metis tool '{fn}'.")


def _can_parallelize_conn(conn: sqlite3.Connection) -> bool:
    try:
        db_row = conn.execute("PRAGMA database_list").fetchone()
        if db_row and str(db_row["file"] or "").strip():
            return True
    except Exception:
        pass
    return False


def _execute_metis_tool_calls(
    conn: sqlite3.Connection,
    fcalls: List[Dict[str, Any]],
    cards: Dict[str, Dict[str, Any]],
    *,
    channel: str,
    pending_created: List[Dict[str, Any]],
    ui_commands: List[Dict[str, Any]],
) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Execute one turn's tool calls (parallelizing read-only tools when safe) in order."""
    can_parallel = (
        len(fcalls) >= 2
        and all(fc.get("name") in _PARALLEL_SAFE_METIS_TOOLS for fc in fcalls)
        and _can_parallelize_conn(conn)
    )
    fast_cache_val = bool(_ma()._PREFER_FAST_CACHE.get())
    alpha_unlocked_val = is_alpha_unlocked_in_context()

    if can_parallel:
        def _worker(fc: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Dict[str, Any]]]:
            fn = fc["name"]
            fargs = fc.get("args") or {}
            local_cards: Dict[str, Dict[str, Any]] = {}
            wconn = database.get_connection()
            tok = _ma()._PREFER_FAST_CACHE.set(fast_cache_val)
            ch_tok = _ma()._ACTIVE_SOURCE_CHANNEL.set((channel or "web").strip().lower())
            alpha_tok = set_alpha_unlocked_context(alpha_unlocked_val)
            t0 = time.perf_counter()
            try:
                out_obj, sum_txt = execute_metis_tool(
                    wconn,
                    fn,
                    fargs,
                    local_cards,
                    source_channel=channel,
                )
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                return (
                    {"tool": fn, "status": "ok", "summary": sum_txt, "duration_ms": elapsed},
                    _prune_tool_output_for_llm(fn, out_obj),
                    local_cards,
                )
            except Exception as exc:
                elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
                return (
                    {"tool": fn, "status": "error", "summary": f"Error: {exc}", "duration_ms": elapsed},
                    {"error": str(exc)},
                    local_cards,
                )
            finally:
                reset_alpha_unlocked_context(alpha_tok)
                _ma()._ACTIVE_SOURCE_CHANNEL.reset(ch_tok)
                _ma()._PREFER_FAST_CACHE.reset(tok)
                wconn.close()

        with ThreadPoolExecutor(max_workers=min(4, len(fcalls))) as pool:
            worker_results = list(pool.map(_worker, fcalls))

        ordered: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for step_meta, pruned_out, local_cards in worker_results:
            for cid, cval in local_cards.items():
                if len(cards) < MAX_ACTION_CARDS or cid in cards:
                    cards[cid] = cval
            ordered.append((step_meta, pruned_out))
        return ordered

    ordered_seq: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for fc in fcalls:
        fn = fc["name"]
        fargs = fc.get("args") or {}
        t0 = time.perf_counter()
        try:
            out_obj, sum_txt = execute_metis_tool(
                conn,
                fn,
                fargs,
                cards,
                source_channel=channel,
                pending_out=pending_created,
                ui_cmds_out=ui_commands,
            )
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            ordered_seq.append(
                (
                    {"tool": fn, "status": "ok", "summary": sum_txt, "duration_ms": elapsed},
                    _prune_tool_output_for_llm(fn, out_obj),
                )
            )
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
            ordered_seq.append(
                (
                    {"tool": fn, "status": "error", "summary": f"Error: {exc}", "duration_ms": elapsed},
                    {"error": str(exc)},
                )
            )
    return ordered_seq
