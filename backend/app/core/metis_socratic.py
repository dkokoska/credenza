"""Socratic portfolio stress-test executor extracted from metis_agent.py."""

from __future__ import annotations

import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .metis_db import list_memories

def _exec_socratic_stress_test(
    conn: sqlite3.Connection,
    args: Dict[str, Any],
) -> Tuple[Dict[str, Any], str]:
    topic_type = str(args.get("topic_type") or "general").strip().lower()
    sym = str(args.get("symbol") or "").strip().upper()
    proposed = str(args.get("proposed_action") or "").strip()
    amt = args.get("shares_or_amount")

    relevant_cats = ["investing_rule", "retirement", "goal"] if topic_type != "general" else None
    all_mems = list_memories(conn, limit=30)
    matched_rules = [
        {"title": m["title"], "category": m["category"], "content": m["content"]}
        for m in all_mems
        if (relevant_cats is None or m["category"] in relevant_cats)
    ][:6]

    from ..apps.stocks.db import alpha_conn_for

    with alpha_conn_for(conn) as aconn:
        playbook: Dict[str, Any] = {}
        try:
            from ..apps.stocks.playbook import get_investor_profile

            playbook = get_investor_profile(aconn)
            seen_contents = {str(r["content"]).strip().lower() for r in matched_rules}
            for idx, p_rule in enumerate(playbook.get("playbook_rules") or [], start=1):
                clean_pr = str(p_rule or "").strip()
                if clean_pr and clean_pr.lower() not in seen_contents:
                    seen_contents.add(clean_pr.lower())
                    matched_rules.append(
                        {"title": f"Playbook Rule #{idx}", "category": "investor_playbook", "content": clean_pr}
                    )
        except Exception:
            playbook = {}

        facts: Dict[str, Any] = {"proposed_action": proposed, "topic_type": topic_type}
        if playbook:
            facts["investor_playbook"] = playbook
        red_flags: List[str] = []
        questions: List[str] = []

        outlook: Optional[Dict[str, Any]] = None
        try:
            from ..apps.stocks.markets import get_cached_markets_state
            from ..apps.stocks.tactical import compute_tactical_horizon, evaluate_symbol_entry_guard

            ov, frames = get_cached_markets_state()
            outlook = compute_tactical_horizon(aconn, frames=frames, overview=ov)
            facts["tactical_outlook_2_5d"] = {
                "score": outlook["composite_score"],
                "regime": outlook["regime"],
                "tranche_label": outlook["tranche_label"],
                "headline": outlook["headline"],
            }
            if int(outlook["composite_score"]) <= -20 and topic_type == "stock_buy":
                red_flags.append(
                    f"2-5D Tactical Market Outlook is bearish at {outlook['composite_score']:+d} ({outlook['regime']}) — favor {outlook['tranche_label']} rather than 100% single-shot deployment."
                )
        except Exception:
            pass

        if sym:
            row = aconn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
            price = None
            if row:
                st = dict(row)
                price = st.get("price")
                rsi = st.get("rsi_14")
                pe = st.get("pe_fwd")
                peg = st.get("peg_fwd")
                tier = st.get("signal_tier")
                score = st.get("composite_score")
                facts["stock"] = {
                    "symbol": sym,
                    "sector": st.get("sector"),
                    "price": price,
                    "composite_score": score,
                    "signal_tier": tier,
                    "pe_fwd": pe,
                    "peg_fwd": peg,
                    "rsi_14": rsi,
                    "model_base_target": st.get("model_base_target"),
                }
                base_pt_f = st.get("model_base_target")
                bear_pt_f = st.get("model_bear_target")
                if base_pt_f and float(base_pt_f) > 0 and bear_pt_f and float(bear_pt_f) > 0 and playbook:
                    m_up = float(playbook.get("min_upside_to_base_pct") or 18.0)
                    m_rr = float(playbook.get("min_asymmetry_rr") or 1.75)
                    p_up = float(base_pt_f) / (1.0 + m_up / 100.0)
                    p_rr = (float(base_pt_f) + m_rr * float(bear_pt_f)) / (1.0 + m_rr)
                    facts["stock"]["hurdle_max_buy_price"] = round(min(p_up, p_rr), 2)
                try:
                    from ..apps.stocks.playbook import match_no_fly_exclusions

                    nf_hits = match_no_fly_exclusions(
                        playbook.get("no_fly_exclusions") or [],
                        symbol=sym,
                        name=st.get("name"),
                        sector=st.get("sector"),
                        industry=st.get("industry"),
                    )
                    if nf_hits:
                        facts["no_fly_matches"] = nf_hits
                        red_flags.append(
                            f"Playbook No-Fly Exclusion: {sym} matches your restricted list ({', '.join(nf_hits)})."
                        )
                except Exception:
                    pass
                if rsi is not None and float(rsi) >= 68:
                    red_flags.append(f"{sym} RSI-14 is elevated at {float(rsi):.1f} — risk of chasing a stretched entry.")
                if peg is not None and float(peg) > 2.5:
                    red_flags.append(f"{sym} Forward PEG is {float(peg):.2f}, above classic GARP discipline.")

                if playbook and topic_type == "stock_buy":
                    base_pt = st.get("model_base_target")
                    bear_pt = st.get("model_bear_target")
                    min_up = float(playbook.get("min_upside_to_base_pct") or 18.0)
                    min_rr = float(playbook.get("min_asymmetry_rr") or 1.75)
                    if price and float(price) > 0 and base_pt and float(base_pt) > 0:
                        up_pct = ((float(base_pt) - float(price)) / float(price)) * 100.0
                        if up_pct < min_up:
                            red_flags.append(
                                f"Buy Hurdle: {sym} upside to Model Base PT is {up_pct:+.1f}%, below your {min_up:.0f}% minimum hurdle."
                            )
                        if bear_pt and float(bear_pt) > 0 and float(price) > float(bear_pt) and float(base_pt) > float(price):
                            calc_rr = (float(base_pt) - float(price)) / (float(price) - float(bear_pt))
                            if calc_rr < min_rr:
                                red_flags.append(
                                    f"Buy Hurdle: {sym} asymmetry R/R is {calc_rr:.2f}x, below your {min_rr:.2f}x minimum."
                                )

            try:
                from ..apps.stocks.tactical import evaluate_symbol_entry_guard

                guard = evaluate_symbol_entry_guard(aconn, sym, tactical_outlook=outlook)
                facts["entry_tranche_guard"] = guard
                if guard.get("knife_status") == "falling_knife":
                    red_flags.append(
                        f"Falling Knife Guard: {sym} sits below 20/50-DMA without stabilization confirmation — size no more than {guard.get('recommended_tranche_label', '1/2 Tranche')}."
                    )
                elif guard.get("earnings_days") is not None and 0 <= int(guard["earnings_days"]) <= 7:
                    red_flags.append(
                        f"Imminent Earnings Risk: {sym} reports in {guard['earnings_days']} day(s) — wait or limit to a starter tranche."
                    )
            except Exception:
                pass

            pb = aconn.execute("SELECT * FROM prebuy_items WHERE symbol = ?", (sym,)).fetchone()
            if pb:
                pbd = dict(pb)
                target_entry = pbd.get("target_entry")
                facts["prebuy"] = {
                    "target_entry": target_entry,
                    "stage": pbd.get("stage"),
                    "notes": pbd.get("notes"),
                }
                if price is not None and target_entry and float(price) > float(target_entry) * 1.03:
                    red_flags.append(
                        f"Live price ${float(price):.2f} is above your staged Pre-Buy target ${float(target_entry):.2f}."
                    )

            from ..apps.stocks.portfolio import get_portfolio_summary

            port = get_portfolio_summary(aconn)
            existing_h = next((h for h in port["holdings"] if h["symbol"] == sym), None)
            if existing_h:
                facts["existing_holding"] = {
                    "shares": existing_h["shares"],
                    "sleeve": existing_h.get("sleeve") or "core",
                    "weight_pct": existing_h["weight_pct"],
                    "target_weight_pct": existing_h.get("target_weight_pct"),
                }
                if amt and price and float(port["total_value"] or 0) > 0:
                    extra_val = float(amt) * float(price) if float(amt) < 10000 else float(amt)
                    new_wt = ((existing_h["market_value"] + extra_val) / (port["total_value"] + extra_val)) * 100.0
                    facts["projected_weight_pct"] = round(new_wt, 2)
                    tw = existing_h.get("target_weight_pct")
                    if tw is not None and new_wt > float(tw) + 1.5:
                        red_flags.append(
                            f"Adding here pushes {sym} weight to ~{new_wt:.1f}%, above your {float(tw):.1f}% target cap."
                        )

            if playbook:
                stock_sec = str((facts.get("stock") or {}).get("sector") or "").strip()
                if not stock_sec and existing_h:
                    stock_sec = str(existing_h.get("sector") or "").strip()
                max_sec_pct = float(playbook.get("max_sector_weight_pct") or 35.0)
                if topic_type == "stock_buy" and stock_sec and (stock_sec in (port.get("sector_cap_breaches") or [])):
                    red_flags.append(
                        f"Sector Cap: {stock_sec} already exceeds your {max_sec_pct:.0f}% sector weight limit."
                    )
                dep_cash = float(port.get("deployable_cash_usd") or 0.0)
                perm_buf = float(playbook.get("permanent_cash_buffer_usd") or 0.0)
                est_buy_usd = (
                    float(amt) * float(price)
                    if (amt and price and float(amt) < 10000)
                    else (float(amt) if amt else 0.0)
                )
                if topic_type == "stock_buy" and perm_buf > 0 and est_buy_usd > dep_cash:
                    red_flags.append(
                        f"Cash Barbell Reserve: ${est_buy_usd:,.0f} order exceeds deployable equity cash (${dep_cash:,.0f}) above your ${perm_buf:,.0f} permanent safety buffer."
                    )
                if existing_h and str(existing_h.get("sleeve") or "core") == "core" and (
                    "sell" in proposed.lower() or "trim" in proposed.lower()
                ):
                    red_flags.append(
                        f"Core Compounder Sleeve: {sym} is tagged 'core' — confirm a broken thesis or weight-cap breach rather than reacting to routine volatility."
                    )
                max_h = int(playbook.get("max_holdings") or 19)
                if topic_type == "stock_buy" and not existing_h and len(port.get("holdings") or []) >= max_h:
                    swap_hints: List[str] = []
                    try:
                        from ..apps.stocks.models import PortfolioSwapSimulateRequest
                        from ..apps.stocks.portfolio import simulate_portfolio_swap

                        est_amt = est_buy_usd if est_buy_usd > 0 else 10000.0
                        sim = simulate_portfolio_swap(
                            aconn,
                            PortfolioSwapSimulateRequest(buy_symbol=sym, buy_amount_usd=est_amt, funding_legs=[]),
                        )
                        swap_hints = [
                            f"{c.get('symbol')} ({c.get('reason')})"
                            for c in (sim.get("suggested_full_exits") or [])[:2]
                        ]
                        facts["swap_suggestions"] = swap_hints
                    except Exception:
                        pass
                    hint_txt = f" Suggested swap exits: {', '.join(swap_hints)}." if swap_hints else ""
                    red_flags.append(
                        f"Holdings Cap ({len(port.get('holdings') or [])}/{max_h}): Opening a new position requires a One-In / One-Out swap to stay within your Playbook cap.{hint_txt}"
                    )

            try:
                from ..apps.stocks.lean_guardrails import verify_trade_against_portfolio

                trade_amount_usd = 0.0
                if amt and float(amt) > 0:
                    trade_amount_usd = float(amt) * float(price) if (price and float(amt) < 10000) else float(amt)

                pb_dict = dict(pb) if pb else {}
                entry_val = price or pb_dict.get("target_entry") or (existing_h.get("price") if existing_h else None)
                stop_val = pb_dict.get("stop_loss") or (existing_h.get("stop_loss") if existing_h else None)
                target_val = pb_dict.get("price_target") or (existing_h.get("price_target") if existing_h else None)
                plan_dict: Optional[Dict[str, Any]] = None
                if entry_val and stop_val and target_val:
                    e_f, s_f, t_f = float(entry_val), float(stop_val), float(target_val)
                    if e_f > 0 and s_f > 0 and t_f > 0:
                        plan_dict = {"entry_usd": e_f, "stop_usd": s_f, "target_usd": t_f}

                if trade_amount_usd > 0 or plan_dict is not None:
                    lean_res = verify_trade_against_portfolio(
                        aconn,
                        symbol=sym,
                        trade_amount_usd=trade_amount_usd,
                        plan=plan_dict,
                    )
                    facts["lean_guardrails"] = lean_res
                    for v in lean_res.get("violations") or []:
                        red_flags.append(f"Lean Guardrail ({v['theorem_ref']}): {v['message']}")
            except Exception:
                pass

        if topic_type == "retirement":
            try:
                from ..apps.stocks.endgame import get_or_create_plan, run_endgame_projection
                from ..apps.stocks.lean_guardrails import verify_endgame_snapshot

                plan = get_or_create_plan(aconn)
                proj = run_endgame_projection(aconn, plan)
                facts["endgame_summary"] = {
                    "success_rate_pct": proj.monte_carlo.success_rate_pct,
                    "current_net_worth": proj.summary.current_net_worth,
                    "retire_age": plan.primary_retire_age,
                    "cash_buffer_years": getattr(plan, "cash_buffer_years", None),
                }
                lean_eg = verify_endgame_snapshot(aconn, plan=plan, projection=proj)
                facts["lean_endgame_guardrails"] = lean_eg
                if "lean_guardrails" not in facts:
                    facts["lean_guardrails"] = lean_eg
                for v in lean_eg.get("violations") or []:
                    red_flags.append(f"Lean Guardrail ({v['theorem_ref']}): {v['message']}")
            except Exception:
                pass
    if not questions:
        if sym:
            questions.extend(
                [
                    f"What fundamental catalyst breaks if {sym} misses next quarter, and where is your invalidation price?",
                    "If the market opens -2% tomorrow on macro shock, are you comfortable holding this size?",
                ]
            )
        else:
            questions.extend(
                [
                    "Which saved mentor rule does this move advance, and what is your reversible exit criteria?",
                    "What is the second-order downside if volatility spikes 30% over the next 3 months?",
                ]
            )

    return {
        "matched_rules": matched_rules,
        "facts": facts,
        "red_flags": red_flags,
        "devil_advocate_questions": questions,
    }, f"Stress-tested '{proposed[:60]}' ({len(red_flags)} flags)"
