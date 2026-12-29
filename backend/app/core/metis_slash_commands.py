"""Fast-path slash commands and task turns extracted from metis_agent.py."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional

from .agent_runtime import add_action_card
from .alpha_lock import is_alpha_unlocked_in_context
from .metis_constants import _SCREEN_HASH_MAP
from .metis_db import (
    complete_task_by_ref,
    control_desk_timer,
    create_task,
    format_due_label_et,
    get_desk_pad,
    get_task_rollup_summary,
    list_tasks,
    manage_desk_pad,
    parse_quick_task_command,
    push_ui_command,
)

def _ma_finalize_turn():
    m = sys.modules["app.core.metis_agent"]
    return m._finalize_metis_turn

def _ensure_fast_path_thread(
    conn: sqlite3.Connection,
    clean_msg: str,
    *,
    thread_id: Optional[int],
    active_context: Optional[Dict[str, Any]],
) -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    ctx_clean = active_context if isinstance(active_context, dict) else {}
    if thread_id is None:
        thread_title = clean_msg[:64] + ("..." if len(clean_msg) > 64 else "")
        cur = conn.execute(
            "INSERT INTO core_agent_threads (app_id, title, context_json, created_at, updated_at) VALUES ('metis', ?, ?, ?, ?)",
            (thread_title, json.dumps(ctx_clean), now_iso, now_iso),
        )
        conn.commit()
        return int(cur.lastrowid)
    row = conn.execute(
        "SELECT id FROM core_agent_threads WHERE id = ? AND app_id = 'metis'",
        (thread_id,),
    ).fetchone()
    if not row:
        raise ValueError("Metis conversation thread not found.")
    return int(thread_id)

def _extract_slash_task_modifiers(raw_body: str, default_due: Optional[str] = None) -> Dict[str, Any]:
    """Parse `!p1..p3`, `#app_tag`, `*`/`--pin`, `every daily|weekdays|weekly`, and `@due` from a slash command body."""
    text = (raw_body or "").strip()
    priority = 2
    app_tag = ""
    recurrence = ""
    pinned_today = False
    due_at: Optional[str] = default_due

    m_due = re.search(r"\s+@\s*(.+)$", text)
    if m_due:
        cand_due = m_due.group(1).strip()
        if cand_due:
            due_at = cand_due
        text = text[: m_due.start()].strip()

    m_prio = re.search(r"(?:^|\s)!p([123])(?=\s|$)", text, flags=re.IGNORECASE)
    if m_prio:
        priority = int(m_prio.group(1))
        text = (text[: m_prio.start()] + " " + text[m_prio.end() :]).strip()

    m_rec = re.search(r"(?:^|\s)every\s+(daily|weekdays|weekly)(?=\s|$)", text, flags=re.IGNORECASE)
    if m_rec:
        recurrence = m_rec.group(1).lower()
        text = (text[: m_rec.start()] + " " + text[m_rec.end() :]).strip()

    m_tag = re.search(r"(?:^|\s)#([a-zA-Z0-9_-]{2,24})(?=\s|$)", text)
    if m_tag:
        app_tag = m_tag.group(1).lower()
        text = (text[: m_tag.start()] + " " + text[m_tag.end() :]).strip()

    if re.search(r"(?:^|\s)(?:\*|--pin)(?=\s|$)", text, flags=re.IGNORECASE):
        pinned_today = True
        text = re.sub(r"(?:^|\s)(?:\*|--pin)(?=\s|$)", " ", text, flags=re.IGNORECASE).strip()

    title = re.sub(r"\s+", " ", text).strip().strip("\"\u201c\u201d'").strip()
    return {
        "title": title,
        "due_at": due_at,
        "priority": priority,
        "app_tag": app_tag,
        "recurrence": recurrence,
        "pinned_today": pinned_today,
    }

def _try_fast_path_slash_command(
    conn: sqlite3.Connection,
    message: str,
    *,
    thread_id: Optional[int] = None,
    channel: str = "web",
    active_context: Optional[Dict[str, Any]] = None,
    speed_mode: str = "fast",
    streamed: bool = False,
) -> Optional[Dict[str, Any]]:
    """Zero-LLM fast-path for `/` slash commands (`/todo`, `/remind`, `/tasks`, `/timer`, `/pad`, `/go`, `/help`)."""
    clean_msg = (message or "").strip()
    if not clean_msg.startswith("/"):
        return None
    m_cmd = re.match(r"^/([a-zA-Z]+)(?:\s+(.*))?$", clean_msg, flags=re.DOTALL)
    if not m_cmd:
        return None

    cmd_name = m_cmd.group(1).lower()
    arg_str = (m_cmd.group(2) or "").strip()
    supported = {
        "todo",
        "remind",
        "tasks",
        "todos",
        "done",
        "check",
        "playbook",
        "strikes",
        "swap",
        "timer",
        "pad",
        "nooner",
        "go",
        "help",
    }
    if cmd_name not in supported:
        return None

    t_turn0 = time.perf_counter()
    tid = _ensure_fast_path_thread(conn, clean_msg, thread_id=thread_id, active_context=active_context)
    cards: Dict[str, Dict[str, Any]] = {}
    ui_commands: List[Dict[str, Any]] = []
    tool_steps: List[Dict[str, Any]] = []
    quick_replies: List[str] = []
    reply_text = ""

    def _add_task_card(t_obj: Dict[str, Any], hdr: str) -> None:
        due_lbl = format_due_label_et(t_obj.get("due_at"))
        prio_lbl = f"P{t_obj.get('priority', 2)}"
        sub = f"{t_obj['title']}" + (f" · {due_lbl}" if due_lbl else " · To-Do")
        add_action_card(
            cards,
            {
                "id": f"metis-task-{t_obj['id']}",
                "kind": "task",
                "task_id": t_obj["id"],
                "task": t_obj,
                "title": hdr,
                "subtitle": sub[:140],
                "badge": f"{prio_lbl} · Reminder" if t_obj.get("due_at") else f"{prio_lbl} · To-Do",
                "meta": f"#{t_obj['app_tag']}" if t_obj.get("app_tag") else "",
                "action_hash": "#/companion",
            },
        )

    if cmd_name in ("todo", "remind"):
        if not arg_str:
            reply_text = (
                f"Usage: `/{cmd_name} <task title>` — supports `!p1`/`!p2`, `#alpha`, `*` (pin Top 3), "
                "`every daily|weekdays|weekly`, and `@ tomorrow 9am`."
            )
            quick_replies = ["/tasks", "/todo Check portfolio risk !p1 #alpha *", "/help"]
        else:
            parsed = _extract_slash_task_modifiers(arg_str)
            due_val = parsed["due_at"]
            title_val = parsed["title"]
            if cmd_name == "remind" and not due_val:
                natural = parse_quick_task_command(f"remind me {title_val}")
                if natural and natural.get("due_at"):
                    title_val = natural["title"]
                    due_val = natural["due_at"]
            if not title_val:
                reply_text = f"Please provide a title after `/{cmd_name}`."
                quick_replies = ["/tasks", "/help"]
            else:
                ctx_app = str((active_context or {}).get("active_app") or "").strip().lower()
                tag = parsed["app_tag"] or ("alpha" if ctx_app == "stocks" else ctx_app)
                task = create_task(
                    conn,
                    title=title_val,
                    due_at=due_val,
                    priority=parsed["priority"],
                    app_tag=tag,
                    recurrence=parsed["recurrence"],
                    pinned_today=parsed["pinned_today"],
                    source=channel or "web",
                )
                ui_commands.append(push_ui_command({"type": "tasks_changed", "action": "created", "task": task}))
                _add_task_card(task, "Reminder Saved" if task.get("due_at") else "To-Do Saved")
                due_lbl = format_due_label_et(task.get("due_at"))
                bits = [f"**P{task['priority']}**"]
                if task.get("app_tag"):
                    bits.append(f"#{task['app_tag']}")
                if task.get("recurrence"):
                    bits.append(f"every {task['recurrence']}")
                if task.get("pinned_today"):
                    bits.append("Top 3 ★")
                meta_txt = " · ".join(bits)
                reply_text = (
                    f"Saved **#{task['id']}**: \"{task['title']}\" ({meta_txt})"
                    + (f" — due **{due_lbl}**." if due_lbl else ".")
                )
                tool_steps.append(
                    {"tool": "manage_tasks", "status": "ok", "summary": f"Saved task #{task['id']}", "duration_ms": 0.0}
                )
                quick_replies = ["/tasks", "What are my Top 3 tasks?", "Add another /todo"]

    elif cmd_name in ("tasks", "todos"):
        open_list = list_tasks(conn, status="open", limit=8)
        summary = get_task_rollup_summary(conn)
        for item in open_list[:6]:
            _add_task_card(item, "Top 3 Focus ★" if item.get("pinned_today") else "Open Task")
        tool_steps.append(
            {"tool": "manage_tasks", "status": "ok", "summary": f"Listed {len(open_list)} open tasks", "duration_ms": 0.0}
        )
        if not open_list:
            reply_text = "You have **0 open tasks** right now. Use `/todo <title>` or `/remind <title> @ tomorrow 9am` to add one."
            quick_replies = ["/todo Review market pulse * #alpha", "/timer 25m Focus", "Good morning, Metis"]
        else:
            reply_text = (
                f"**{summary['open_count']} open tasks** "
                f"({summary['overdue_count']} overdue · {summary['due_today_count']} due today · "
                f"{summary['pinned_today_count']} pinned Top 3). Check off or snooze directly below:"
            )
            quick_replies = ["Prioritize my Top 3 tasks", "/done ", "/todo "]

    elif cmd_name == "done":
        if not arg_str:
            reply_text = "Usage: `/done <task id or title>` — e.g. `/done 14` or `/done review NVDA`."
            quick_replies = ["/tasks", "/todo "]
        else:
            completed = complete_task_by_ref(conn, arg_str)
            if not completed:
                reply_text = f"Could not find an open task matching `{arg_str}`. Run `/tasks` to see task IDs."
                quick_replies = ["/tasks", "/todo "]
            else:
                ui_commands.append(push_ui_command({"type": "tasks_changed", "action": "completed", "task": completed}))
                _add_task_card(completed, "Completed ✓")
                tool_steps.append({"tool": "manage_tasks", "status": "ok", "summary": f"Completed task #{completed['id']}", "duration_ms": 0.0})
                reply_text = f"Marked **#{completed['id']}** done: \"{completed['title']}\"."
                quick_replies = ["/tasks", "What are my Top 3 tasks?", "/todo "]

    elif cmd_name == "nooner":
        from .metis_nooner import deliver_nooner_voice_to_telegram, generate_nooner_edition

        sub = arg_str.lower().strip()
        force_regen = sub in ("refresh", "rebuild", "recreate", "new", "force")
        send_tg = sub in ("telegram", "send")
        synth_audio = (os.environ.get("CREDENZA_TESTING") != "1") or force_regen or channel == "telegram"
        try:
            edition = generate_nooner_edition(
                conn,
                force=force_regen,
                deliver_telegram=send_tg,
                synthesize_audio=synth_audio,
            )
            if channel == "telegram" and force_regen and edition.get("has_ogg"):
                deliver_nooner_voice_to_telegram(conn, edition, silent=True)
            add_action_card(
                cards,
                {
                    "id": f"nooner-{edition.get('edition_date', '')}",
                    "title": str(edition.get("title") or "The Nooner"),
                    "subtitle": str(edition.get("headline") or ""),
                    "badge": "NOONER",
                    "action_hash": "#/companion",
                },
            )
            tool_steps.append(
                {
                    "tool": "the_nooner",
                    "status": "ok",
                    "summary": f"{'Regenerated' if force_regen else 'Recalled'} {edition.get('edition_date')}",
                    "duration_ms": 0.0,
                }
            )
            reply_text = str(edition.get("summary_md") or edition.get("headline") or "The Nooner is ready.")
            if send_tg:
                reply_text += "\n\n*(Sent to Telegram.)*"
            quick_replies = ["/nooner play", "/nooner refresh", "/nooner telegram"]
        except Exception as exc:
            reply_text = f"Could not load The Nooner: {exc}"
            quick_replies = ["/nooner refresh", "/help"]

    elif cmd_name in ("check", "playbook", "strikes", "swap"):
        if not is_alpha_unlocked_in_context():
            reply_text = "Alpha is currently **PIN-locked**. Unlock Alpha to run financial slash commands (`/check`, `/playbook`, `/strikes`, `/swap`)."
            quick_replies = ["/tasks", "/timer 25m Focus", "/help"]
        elif cmd_name == "check":
            from ..apps.stocks.db import alpha_conn_for
            with alpha_conn_for(conn) as _ac:
                ctx_sym = str((active_context or {}).get("symbol") or (active_context or {}).get("ticker") or "").strip().upper()
                if not ctx_sym:
                    m_hash_sym = re.search(r"#/(?:stock|pt-builder|research)/([A-Za-z0-9.-]+)", str((active_context or {}).get("hash") or ""))
                    if m_hash_sym:
                        ctx_sym = m_hash_sym.group(1).upper()
                sym = (re.split(r"\s+", arg_str)[0].lstrip("$").upper() if arg_str else ctx_sym)
                if not sym:
                    reply_text = "Usage: `/check <TICKER>` — e.g. `/check NVDA`."
                    quick_replies = ["/playbook", "/strikes", "/help"]
                else:
                    srow = _ac.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
                    if not srow:
                        reply_text = f"Ticker `{sym}` is not in your tracked Alpha database."
                        quick_replies = ["/strikes", "/playbook", "/go screening"]
                    else:
                        from ..apps.stocks.playbook import get_investor_profile, match_no_fly_exclusions
                        from ..apps.stocks.pt_builder import load_pt_builder_context

                        stock = dict(srow)
                        prof = get_investor_profile(_ac)
                        nf = match_no_fly_exclusions(
                            prof.get("no_fly_exclusions") or [],
                            symbol=sym,
                            name=stock.get("name"),
                            sector=stock.get("sector"),
                            industry=stock.get("industry"),
                        )
                        try:
                            pt_ctx = load_pt_builder_context(_ac, sym, live_refresh=False)
                            prev = pt_ctx.preview
                        except Exception:
                            prev = None

                        px = float(stock.get("price") or 0.0)
                        score = stock.get("composite_score")
                        tier = stock.get("signal_tier") or "Unrated"
                        base_pt = prev.final_base_pt if (prev and prev.final_base_pt) else stock.get("model_base_target")
                        bear_pt = prev.bear_pt if (prev and prev.bear_pt) else stock.get("model_bear_target")
                        bull_pt = prev.bull_pt if (prev and prev.bull_pt) else stock.get("model_bull_target")
                        up_pct = ((float(base_pt) - px) / px * 100.0) if (px > 0 and base_pt) else None
                        rr = prev.asymmetry_rr if prev else stock.get("model_asymmetry_rr")
                        max_buy = prev.hurdle_max_buy_price if prev else None
                        clears_hurdle = prev.hurdle_clears_now if prev else False

                        lines = [
                            f"**{sym}** ({stock.get('name') or sym}) · `${px:,.2f}` · Score **{score:.1f}** ({tier})" if score is not None else f"**{sym}** ({stock.get('name') or sym}) · `${px:,.2f}` · {tier}",
                        ]
                        if base_pt:
                            bear_s = f"${float(bear_pt):,.2f}" if bear_pt else "--"
                            bull_s = f"${float(bull_pt):,.2f}" if bull_pt else "--"
                            up_s = f" ({up_pct:+.1f}%)" if up_pct is not None else ""
                            rr_s = f" · **{rr:.2f}x R/R**" if rr is not None else ""
                            lines.append(f"- **Target Lock PT:** Bear {bear_s} / **Base ${float(base_pt):,.2f}**{up_s} / Bull {bull_s}{rr_s}")
                        if max_buy:
                            h_tag = "✓ Clears Now" if clears_hurdle else f"Wait {((max_buy - px) / px * 100.0):.1f}%"
                            lines.append(f"- **Playbook Max Buy:** ≤ `${max_buy:,.2f}` ({h_tag})")
                        if nf:
                            lines.append(f"- **No-Fly Warning:** Matches `{', '.join(nf)}`")
                        else:
                            lines.append("- **Playbook Screen:** No No-Fly exclusions triggered.")

                        add_action_card(
                            cards,
                            {
                                "id": f"check-detail-{sym}",
                                "title": f"{sym} Detail & Charts",
                                "subtitle": f"${px:,.2f} · {tier}",
                                "badge": "Stock",
                                "action_hash": f"#/stock/{sym}",
                            },
                        )
                        add_action_card(
                            cards,
                            {
                                "id": f"check-swap-{sym}",
                                "title": f"Simulate Swap -> {sym}",
                                "subtitle": "Open Playbook Swap Simulator pre-seeded",
                                "badge": "Swap Sim",
                                "action_hash": f"#/portfolio?swap_buy={sym}",
                            },
                        )
                        tool_steps.append({"tool": "query_alpha_and_endgame", "status": "ok", "summary": f"Checked {sym}", "duration_ms": 0.0})
                        reply_text = "\n".join(lines)
                        quick_replies = [f"/swap {sym}", f"Stress-test buying {sym}", f"/remind Review {sym} @ tomorrow 9am #alpha"]

        elif cmd_name == "playbook":
            from ..apps.stocks.db import alpha_conn_for
            with alpha_conn_for(conn) as _ac:
                from ..apps.stocks.portfolio import get_portfolio_summary

                port = get_portfolio_summary(_ac)
                h_cnt = len(port.get("holdings") or [])
                max_h = int(port.get("max_holdings") or 19)
                pos_caps = port.get("position_cap_breaches") or []
                dust = port.get("sub_floor_positions") or []
                sec_caps = port.get("sector_cap_breaches") or []
                no_fly = port.get("no_fly_breaches") or []
                lines = [
                    f"**Playbook Live Guardrails Audit ({h_cnt}/{max_h} holdings):**",
                    f"- **Cash:** `${float(port.get('cash') or 0):,.0f}` total · `${float(port.get('deployable_cash_usd') or 0):,.0f}` deployable (buffer `${float(port.get('permanent_cash_buffer_usd') or 0):,.0f}`)",
                    f"- **Portfolio Beta:** `{port.get('weighted_beta') or '--'}` (`{port.get('beta_band_status') or 'in_band'}`)",
                    f"- **Position Cap Overweights:** {', '.join(pos_caps) if pos_caps else 'None'}",
                    f"- **Sub-Floor Dust Positions:** {', '.join(dust) if dust else 'None'}",
                    f"- **Sector Cap Breaches:** {', '.join(sec_caps) if sec_caps else 'None'}",
                    f"- **No-Fly Exclusions:** {', '.join(no_fly) if no_fly else 'None'}",
                ]
                add_action_card(
                    cards,
                    {
                        "id": "playbook-port",
                        "title": f"Portfolio ({h_cnt}/{max_h} Holdings)",
                        "subtitle": f"Deployable ${float(port.get('deployable_cash_usd') or 0):,.0f}",
                        "badge": "Portfolio",
                        "action_hash": "#/portfolio",
                    },
                )
                add_action_card(
                    cards,
                    {
                        "id": "playbook-rules",
                        "title": "Edit Playbook Rules",
                        "subtitle": "Caps, hurdles & No-Fly list",
                        "badge": "Playbook",
                        "action_hash": "#/settings?section=playbook",
                    },
                )
                tool_steps.append({"tool": "query_alpha_and_endgame", "status": "ok", "summary": "Audited Playbook compliance", "duration_ms": 0.0})
                reply_text = "\n".join(lines)
                quick_replies = ["/strikes", "/go portfolio", "Which holding should I trim first?"]

        elif cmd_name == "strikes":
            from ..apps.stocks.db import alpha_conn_for
            with alpha_conn_for(conn) as _ac:
                from ..apps.stocks.prebuy import get_prebuy_summary

                pb = get_prebuy_summary(_ac)
                pb_items = pb.get("items") or []
                in_zone = [i for i in pb_items if i.get("in_buy_zone") or i.get("near_buy_zone")]
                show_list = sorted(
                    in_zone or pb_items,
                    key=lambda x: (abs(float(x.get("pct_to_entry") if x.get("pct_to_entry") is not None else 999.0))),
                )[:6]
                if not show_list:
                    reply_text = "Your **Antechamber** is currently empty. Stage candidates in Alpha -> Antechamber."
                    quick_replies = ["/playbook", "/go antechamber"]
                else:
                    lines = [
                        f"**Antechamber Strike Watch ({pb.get('in_buy_zone_count', 0)} in zone · {pb.get('near_buy_zone_count', 0)} near):**"
                    ]
                    for it in show_list:
                        sym_i = str(it.get("symbol") or "").upper()
                        px_i = float(it.get("price") or 0.0)
                        te_i = it.get("target_entry")
                        pct_i = it.get("pct_to_entry")
                        zone_lbl = "IN ZONE" if it.get("in_buy_zone") else ("NEAR" if it.get("near_buy_zone") else str(it.get("stage") or "staged").upper())
                        hurdle_lbl = "✓ Hurdle" if it.get("meets_buy_hurdle") else "Below Hurdle"
                        nf_lbl = " · NO-FLY" if it.get("no_fly_matches") else ""
                        te_str = f"strike `${float(te_i):,.2f}`" if te_i else "no strike"
                        pct_str = f" ({pct_i:+.1f}%)" if pct_i is not None else ""
                        lines.append(f"- **{sym_i}** [{zone_lbl}] `${px_i:,.2f}` vs {te_str}{pct_str} · {hurdle_lbl}{nf_lbl}")
                    for it in show_list[:2]:
                        sym_i = str(it.get("symbol") or "").upper()
                        amt_i = int(round(float(it.get("planned_amount") or 10000)))
                        add_action_card(
                            cards,
                            {
                                "id": f"strike-swap-{sym_i}",
                                "title": f"Swap Sim -> {sym_i}",
                                "subtitle": f"Planned ${amt_i:,} · {'In Buy Zone' if it.get('in_buy_zone') else 'Antechamber'}",
                                "badge": "Swap Sim",
                                "action_hash": f"#/portfolio?swap_buy={sym_i}&swap_amt={amt_i}",
                            },
                        )
                    tool_steps.append({"tool": "query_alpha_and_endgame", "status": "ok", "summary": f"Checked {len(show_list)} Antechamber setups", "duration_ms": 0.0})
                    reply_text = "\n".join(lines)
                    top_sym = str(show_list[0].get("symbol") or "")
                    quick_replies = [f"/check {top_sym}", f"/swap {top_sym}", "/playbook"]

        else:  # /swap <BUY> [from <SELL>] [$amount]
            from ..apps.stocks.db import alpha_conn_for
            with alpha_conn_for(conn) as _ac:
                body_swap = arg_str.strip()
                sell_sym: Optional[str] = None
                buy_amt: Optional[float] = None
                m_amt = re.search(r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\b", body_swap, flags=re.IGNORECASE)
                if m_amt:
                    raw_n = float(m_amt.group(1).replace(",", ""))
                    if m_amt.group(2):
                        raw_n *= 1000.0
                    if raw_n >= 100:
                        buy_amt = raw_n
                        body_swap = (body_swap[: m_amt.start()] + " " + body_swap[m_amt.end() :]).strip()
                m_from = re.search(r"\b(?:from|for|vs|out)\s+\$?([A-Za-z0-9.-]{1,10})\b", body_swap, flags=re.IGNORECASE)
                if m_from:
                    sell_sym = m_from.group(1).upper()
                    body_swap = (body_swap[: m_from.start()] + " " + body_swap[m_from.end() :]).strip()
                toks = [t.lstrip("$").upper() for t in re.split(r"\s+", body_swap) if t.strip()]
                buy_sym = toks[0] if toks else ""
                if not buy_sym:
                    buy_sym = str((active_context or {}).get("symbol") or (active_context or {}).get("ticker") or "").strip().upper()

                if not buy_sym:
                    reply_text = "Usage: `/swap <BUY> [from <SELL>] [$amount]` — e.g. `/swap COST from XOM $12000`."
                    quick_replies = ["/strikes", "/playbook", "/help"]
                else:
                    srow = _ac.execute("SELECT symbol FROM stocks WHERE symbol = ?", (buy_sym,)).fetchone()
                    if not srow:
                        reply_text = f"Ticker `{buy_sym}` was not found in your Alpha watchlist."
                        quick_replies = ["/strikes", "/playbook"]
                    else:
                        from ..apps.stocks.models import PortfolioSwapSimulateRequest, SwapFundingLegInput
                        from ..apps.stocks.portfolio import simulate_portfolio_swap

                        pb_row = _ac.execute("SELECT planned_amount FROM prebuy_items WHERE symbol = ?", (buy_sym,)).fetchone()
                        eff_amt = buy_amt or (float(pb_row["planned_amount"]) if (pb_row and pb_row["planned_amount"]) else 10000.0)
                        legs = [SwapFundingLegInput(symbol=sell_sym, mode="full_exit")] if sell_sym else []
                        sim = simulate_portfolio_swap(
                            _ac,
                            PortfolioSwapSimulateRequest(buy_symbol=buy_sym, buy_amount_usd=eff_amt, funding_legs=legs),
                        )
                        funding_legs = sim.get("funding_legs") or []
                        buy_shares = float(sim.get("buy_shares") or 0.0)
                        buy_cost = float(sim.get("buy_cost_usd") or 0.0)
                        h_before = int(sim.get("holdings_count_before") or 0)
                        h_after = int(sim.get("holdings_count_after") or 0)
                        h_max = int(sim.get("max_holdings") or 19)
                        cash_before = float(sim.get("cash_before") or 0.0)
                        cash_after = float(sim.get("cash_after") or 0.0)
                        net_cash_delta = float(sim.get("net_cash_delta_usd") or 0.0)
                        buy_wt_after = float(sim.get("buy_weight_after_pct") or 0.0)
                        buy_cap_pct = float(sim.get("buy_cap_pct") or 0.0)
                        buy_sec_wt_after = float(sim.get("buy_sector_weight_after_pct") or 0.0)
                        max_sec_pct = float(sim.get("max_sector_weight_pct") or 0.0)
                        est_rpnl = float(sim.get("estimated_realized_pnl_usd") or 0.0)
                        sim_warnings = sim.get("warnings") or []
                        sugg_exits = sim.get("suggested_full_exits") or []

                        legs_txt = ", ".join(
                            f"Exit **{leg.get('symbol')}** (+`${float(leg.get('proceeds_usd') or 0.0):,.0f}`)"
                            for leg in funding_legs
                        ) or "Cash only (no exit leg)"
                        lines = [
                            f"**Swap Preview — Buy ~{buy_shares:g} {buy_sym} (`${buy_cost:,.0f}`) · Funding: {legs_txt}**",
                            f"- **Holdings:** `{h_before}` → `{h_after}` / `{h_max}` max",
                            f"- **Cash After:** `${cash_before:,.0f}` → `${cash_after:,.0f}` (net `${net_cash_delta:+,.0f}`)",
                            f"- **Position & Sector Weight:** {buy_sym} `{buy_wt_after:.1f}%` (cap `{buy_cap_pct:.0f}%`) · {sim.get('buy_sector') or 'Sector'} `{buy_sec_wt_after:.1f}%` (cap `{max_sec_pct:.0f}%`)",
                        ]
                        if funding_legs:
                            lines.append(f"- **Est. Realized P&L:** `${est_rpnl:+,.0f}`")
                        if sim_warnings:
                            lines.append("- **Warnings:** " + " · ".join(str(w.get("title") or "") for w in sim_warnings[:3] if w.get("title")))
                        if not sell_sym and sugg_exits:
                            top_ex = ", ".join(f"`{c.get('symbol')}` ({c.get('reason')})" for c in sugg_exits[:2])
                            lines.append(f"- **Top Suggested Exits:** {top_ex}")

                        q_parts = [f"swap_buy={buy_sym}", f"swap_amt={int(round(buy_cost))}"]
                        if sell_sym:
                            q_parts.append(f"swap_sell={sell_sym}")
                        add_action_card(
                            cards,
                            {
                                "id": f"slash-swap-{buy_sym}",
                                "title": f"Open Swap Simulator ({buy_sym})",
                                "subtitle": f"{h_before}->{h_after}/{h_max} · Click to tweak & execute",
                                "badge": "Swap Sim",
                                "action_hash": f"#/portfolio?{'&'.join(q_parts)}",
                            },
                        )
                        tool_steps.append({"tool": "query_alpha_and_endgame", "status": "ok", "summary": f"Simulated swap into {buy_sym}", "duration_ms": 0.0})
                        reply_text = "\n".join(lines)
                        quick_replies = [f"/check {buy_sym}", "/playbook", f"Stress-test swapping into {buy_sym}"]

    elif cmd_name == "timer":
        sub = arg_str.lower()
        timer_kwargs: Dict[str, Any] = {}
        if not sub or sub == "status":
            timer_kwargs = {"action": "status"}
        elif sub in ("pause", "stop", "resume", "reset"):
            timer_kwargs = {"action": "pause" if sub == "stop" else sub}
        else:
            m_dur = re.match(r"^(\d+(?:\.\d+)?)\s*(m|min|mins|minute|minutes|s|sec|secs)?(?:\s+(.*))?$", arg_str, flags=re.I)
            if m_dur:
                num = float(m_dur.group(1))
                unit = (m_dur.group(2) or "m").lower()
                lbl = (m_dur.group(3) or "").strip() or None
                if unit.startswith("s"):
                    timer_kwargs = {"action": "start", "seconds": max(5, int(num)), "label": lbl}
                else:
                    timer_kwargs = {"action": "start", "minutes": max(0.25, num), "label": lbl}
            else:
                timer_kwargs = {"action": "start", "minutes": 25, "label": arg_str}
        t_res = control_desk_timer(conn, **timer_kwargs)
        ui_commands.append(push_ui_command({"type": "desk_timer", "timer": t_res}))
        tool_steps.append(
            {"tool": "desk_timer", "status": "ok", "summary": f"Timer {t_res['status']} ({t_res['remaining_formatted']})", "duration_ms": 0.0}
        )
        lbl_txt = f" (**{t_res['label']}**)" if t_res.get("label") else ""
        reply_text = f"Desk Timer is **{t_res['status']}** — `{t_res['remaining_formatted']}`{lbl_txt}."
        quick_replies = ["/timer pause" if t_res["status"] == "running" else "/timer resume", "/timer reset", "/timer 15m Sprint"]

    elif cmd_name == "pad":
        if not arg_str:
            pad_res = get_desk_pad(conn)
            preview = (pad_res.get("content") or "").strip()
            reply_text = f"**Desk Pad ({pad_res.get('line_count', 0)} lines):**\n\n{preview or '_Empty scratchpad_'}"
        else:
            pad_res = manage_desk_pad(conn, action="append", content=arg_str, updated_by="user")
            ui_commands.append(push_ui_command({"type": "desk_pad", "pad": pad_res}))
            reply_text = f"Added to **Desk Pad**: \"{arg_str}\""
        tool_steps.append({"tool": "manage_desk_pad", "status": "ok", "summary": "Updated Desk Pad", "duration_ms": 0.0})
        quick_replies = ["/go companion", "/tasks", "Summarize my Desk Pad notes"]

    elif cmd_name == "go":
        key = re.sub(r"[^a-z0-9]+", "_", arg_str.lower()).strip("_")
        target_hash = _SCREEN_HASH_MAP.get(key)
        if not target_hash and arg_str:
            for k, h in _SCREEN_HASH_MAP.items():
                if key and (key in k or k in key):
                    target_hash = h
                    break
        if not target_hash:
            reply_text = "Unknown screen. Try `/go portfolio`, `/go target lock`, `/go antechamber`, `/go briefcase`, `/go chef`, `/go chronicle`, or `/go companion`."
            quick_replies = ["/go portfolio", "/go briefcase", "/go chronicle"]
        else:
            ui_commands.append(push_ui_command({"type": "navigate_main", "hash": target_hash, "target_screen": key or target_hash}))
            add_action_card(
                cards,
                {
                    "id": f"nav-{key or 'screen'}",
                    "title": f"Opened {arg_str or target_hash}",
                    "subtitle": target_hash,
                    "badge": "Navigate",
                    "action_hash": target_hash,
                },
            )
            tool_steps.append({"tool": "navigate_ui", "status": "ok", "summary": f"Navigated to {target_hash}", "duration_ms": 0.0})
            reply_text = f"Navigated main workspace to `{target_hash}`."
            quick_replies = ["/tasks", "/go companion", "Summarize what's on this screen"]

    else:  # /help
        reply_text = (
            "**Metis Instant Slash Commands (0ms, zero-LLM):**\n"
            "- `/todo <text>` — add task (`!p1`, `#alpha`, `*` Top 3, `every daily|weekdays|weekly`, `@ tomorrow 9am`)\n"
            "- `/remind <text> @ <when>` — set timed reminder\n"
            "- `/done <id|title>` — complete an open task immediately\n"
            "- `/tasks` — interactive checklist of open tasks\n"
            "- `/check <TICKER>` — Target Lock PT, Playbook Max Buy & No-Fly check\n"
            "- `/playbook` — live 19-holding cap, weight & dust audit\n"
            "- `/strikes` — Antechamber stocks in or near Buy Zone\n"
            "- `/swap <BUY> [from <SELL>] [$amt]` — what-if swap simulation & deep-link\n"
            "- `/timer 25m [label]` | `pause` | `resume` | `reset`\n"
            "- `/pad <note>` — append to Desk Scratchpad\n"
            "- `/nooner [play|refresh|telegram]` — recall, play, regenerate, or send today's Nooner broadcast\n"
            "- `/dj [vibe]` — start Radio DJ mode & queue a matching Spotify playlist\n"
            "- `/catchup [since ...]` — instant 60-second digest across markets, YT, tasks & alerts\n"
            "- `/debate <topic> [as contrarian|realist|futurist]` — open Debate Desk with foil\n"
            "- `/mood <calm|lively|war_room|socratic|radio_dj|silent> [rain|hearth|hum|off]` — switch mood\n"
            "- `/show <nooner|nightcap|roundtable|collector>` — jump to a broadcast show deck\n"
            "- `/sleep` | `/wake` — mute Metis into Silent sleep until 7 AM ET, or wake & restore mood\n"
            "- `/go <screen>` — jump to `portfolio`, `target lock`, `antechamber`, `briefcase`, `chef`, `chronicle`, `companion`"
        )
        quick_replies = ["/tasks", "/playbook", "/strikes", "/timer 25m Focus"]

    total_ms = round((time.perf_counter() - t_turn0) * 1000.0, 1)
    for st in tool_steps:
        st["duration_ms"] = total_ms
    timings = {
        "total_ms": total_ms,
        "llm_ms": 0.0,
        "tools_ms": total_ms,
        "llm_calls": 0,
        "tools_count": len(tool_steps),
        "tools_offered": 0,
        "speed_mode": speed_mode or "fast",
        "streamed": streamed,
        "fast_path": True,
    }
    return _ma_finalize_turn()(
        conn,
        tid=tid,
        clean_msg=clean_msg,
        final_text=reply_text,
        used_model="fast-path",
        tool_steps=tool_steps,
        cards=cards,
        ui_commands=ui_commands,
        pending_created=[],
        timings=timings,
        quick_replies=quick_replies,
        active_context=active_context,
    )

def _try_fast_path_task_turn(
    conn: sqlite3.Connection,
    message: str,
    *,
    thread_id: Optional[int] = None,
    channel: str = "web",
    active_context: Optional[Dict[str, Any]] = None,
    speed_mode: str = "fast",
    streamed: bool = False,
) -> Optional[Dict[str, Any]]:
    """Zero-LLM fast-path for explicit reminder/to-do capture phrases."""
    t_turn0 = time.perf_counter()
    clean_msg = (message or "").strip()
    parsed = parse_quick_task_command(clean_msg)
    if parsed is None:
        return None

    tid = _ensure_fast_path_thread(conn, clean_msg, thread_id=thread_id, active_context=active_context)
    ctx_app = str((active_context or {}).get("active_app") or "").strip().lower()
    inferred_tag = "alpha" if ctx_app == "stocks" else ctx_app

    task = create_task(
        conn,
        title=parsed["title"],
        due_at=parsed["due_at"],
        app_tag=inferred_tag,
        source=channel or "web",
    )
    cmd = push_ui_command({"type": "tasks_changed", "action": "created", "task": task})
    due_lbl = format_due_label_et(task.get("due_at"))
    kind_label = "Reminder" if task.get("due_at") else "To-Do"
    if due_lbl:
        reply_text = f"Saved {kind_label.lower()} **#{task['id']}**: \"{task['title']}\" — due **{due_lbl}**."
    else:
        reply_text = f"Added to-do **#{task['id']}**: \"{task['title']}\" (no due date)."

    cards = {
        f"metis-task-{task['id']}": {
            "id": f"metis-task-{task['id']}",
            "kind": "task",
            "task_id": task["id"],
            "task": task,
            "title": f"{kind_label} Saved",
            "subtitle": f"{task['title']}" + (f" · {due_lbl}" if due_lbl else " · Open to-do"),
            "badge": f"P{task.get('priority', 2)} · {kind_label}",
            "meta": f"#{task['app_tag']}" if task.get("app_tag") else "",
            "action_hash": "#/companion",
        }
    }
    tool_steps = [
        {
            "tool": "manage_tasks",
            "status": "ok",
            "summary": f"Saved {kind_label.lower()}: {task['title']}",
            "duration_ms": round((time.perf_counter() - t_turn0) * 1000.0, 1),
        }
    ]
    timings = {
        "total_ms": round((time.perf_counter() - t_turn0) * 1000.0, 1),
        "llm_ms": 0.0,
        "tools_ms": tool_steps[0]["duration_ms"],
        "llm_calls": 0,
        "tools_count": 1,
        "tools_offered": 0,
        "speed_mode": speed_mode or "fast",
        "streamed": streamed,
        "fast_path": True,
    }
    return _ma_finalize_turn()(
        conn,
        tid=tid,
        clean_msg=clean_msg,
        final_text=reply_text,
        used_model="fast-path",
        tool_steps=tool_steps,
        cards=cards,
        ui_commands=[cmd],
        pending_created=[],
        timings=timings,
        quick_replies=["/tasks", "Pin to Top 3", "Snooze 1h"],
        active_context=active_context,
    )
