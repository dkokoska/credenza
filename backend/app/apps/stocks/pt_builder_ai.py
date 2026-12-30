"""On-demand AI Valuation Synthesis & 10-Q Segment SOTP drafting for Target Lock."""

from datetime import datetime, timezone
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    call_gemini_json,
    get_last_llm_model_used,
    resolve_gemini_api_key,
)
from .economic_dcf import _clamp, _load_evidence_inputs, _load_profile_from_db, _safe_float
from .price_target import _resolve_consolidated_shares, backfill_baseline_price_targets


def _evict_durability_cache(sym: str) -> None:
    try:
        from .durability import _DURABILITY_CACHE, _DURABILITY_LOCK

        with _DURABILITY_LOCK:
            _DURABILITY_CACHE.pop(sym, None)
    except Exception:
        pass


def _refresh_unlocked_stock_pt(conn: sqlite3.Connection, sym: str) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        return None
    from .price_target import _compute_price_target

    prof = _load_profile_from_db(conn, sym)
    shares_out = _resolve_consolidated_shares(
        conn, sym, row["name"], _safe_float(row["price"]), _safe_float(row["market_cap"])
    )
    pt = _compute_price_target(
        conn=conn,
        sym=sym,
        current_price=_safe_float(row["price"]),
        beta=_safe_float(row["beta_24m"]),
        forward_pe=_safe_float(row["pe_fwd"]),
        eps_growth_fwd=_safe_float(row["eps_growth_fwd"]),
        sector=row["sector"],
        industry=row["industry"],
        wall_street_target=None,
        consensus={},
        cycle_val={},
        bs={},
        eco=None,
        cycle_risk_level=str(row["cycle_risk_level"] or "Moderate"),
        stock_metrics={
            "price_to_cf": _safe_float(row["price_to_cf"]),
            "debt_to_fcf": _safe_float(row["debt_to_fcf"]),
            "lt_debt_to_cap": _safe_float(row["lt_debt_to_cap"]),
            "yield_fwd": _safe_float(row["yield_fwd"]),
            "payout_ratio": _safe_float(row["payout_ratio"]),
            "week52_low": _safe_float(row["week52_low"]),
            "week52_high": _safe_float(row["week52_high"]),
            "sma_200": _safe_float(row["sma_200"]),
            "eps_actual": _safe_float(row["eps_actual"]),
            "eps_estimate": _safe_float(row["eps_estimate"]),
            "short_interest": _safe_float(row["short_interest"]),
            "revenue_fwd": _safe_float(row["revenue_fwd"]),
            "market_cap": _safe_float(row["market_cap"]),
            "total_cash": _safe_float(row["total_cash"]),
            "total_revenue": _safe_float(prof.get("total_revenue")),
            "ev_to_ebitda": _safe_float(prof.get("ev_to_ebitda")),
            "shares_out": shares_out,
            "name": row["name"],
            "profile": prof,
        },
        durability_score=(int(row["durability_score"]) if row["durability_score"] is not None else None),
    )
    if pt is not None and not bool(row["model_pt_is_custom"]):
        conn.execute(
            """
            UPDATE stocks
            SET model_bear_target = ?,
                model_base_target = ?,
                model_bull_target = ?,
                model_asymmetry_rr = ?
            WHERE symbol = ? AND COALESCE(model_pt_is_custom, 0) = 0
            """,
            (pt["bear_target"], pt["base_target"], pt["bull_target"], pt["asymmetry_rr"], sym),
        )
        conn.commit()
    return pt


def synthesize_valuation_evidence(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """On-demand AI call synthesizing cached 10-Q/Diff/Call/Video evidence into bounded DCF levers."""
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")

    cache_key = f"valuation_synthesis:{sym}"
    if not force_refresh:
        cached_row = conn.execute(
            "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if cached_row and cached_row[0]:
            try:
                syn = json.loads(cached_row[0])
                if isinstance(syn, dict):
                    pt = _refresh_unlocked_stock_pt(conn, sym)
                    return {"symbol": sym, "synthesis": syn, "cached": True, "price_target": pt}
            except Exception:
                pass

    api_key = resolve_gemini_api_key(conn)
    if os.environ.get("CREDENZA_TESTING") == "1" and not api_key:
        raise ValueError("Configure Gemini or Local LLM in Settings to run AI Valuation Synthesis.")
    if not api_key:
        raise ValueError("Configure Gemini or Local LLM in Settings to run AI Valuation Synthesis.")

    evidence = _load_evidence_inputs(conn, sym)
    prof = _load_profile_from_db(conn, sym)
    digest: Dict[str, Any] = {
        "symbol": sym,
        "name": row["name"],
        "sector": row["sector"],
        "industry": row["industry"],
        "price": _safe_float(row["price"]),
        "pe_fwd": _safe_float(row["pe_fwd"]),
        "eps_growth_fwd": _safe_float(row["eps_growth_fwd"]),
        "revenue_fwd": _safe_float(row["revenue_fwd"]),
        "operating_margin": _safe_float(prof.get("operating_margin")),
        "roe": _safe_float(prof.get("roe")),
        "roa": _safe_float(prof.get("roa")),
    }
    if evidence.get("filing_brief"):
        fb = evidence["filing_brief"]
        digest["filing_brief"] = {
            "form": fb.get("form"),
            "filing_date": fb.get("filing_date"),
            "tone": fb.get("tone"),
            "headline": fb.get("headline"),
            "guidance_updates": fb.get("guidance_updates"),
            "segment_highlights": fb.get("segment_highlights"),
            "risk_flags": fb.get("risk_flags"),
        }
    if evidence.get("filing_diff"):
        fd = evidence["filing_diff"]
        digest["filing_diff"] = {
            "risk_drift": fd.get("risk_drift"),
            "headline": fd.get("headline"),
            "demand_and_backlog_shifts": fd.get("demand_and_backlog_shifts"),
            "margin_and_pricing_shifts": fd.get("margin_and_pricing_shifts"),
            "new_risk_factors": fd.get("new_risk_factors"),
        }
    if evidence.get("call_brief"):
        cb = evidence["call_brief"]
        digest["call_brief"] = {
            "quarter_label": cb.get("quarter_label"),
            "management_tone": cb.get("management_tone"),
            "headline": cb.get("headline"),
            "guidance_highlights": cb.get("guidance_highlights"),
            "bullish_signals": cb.get("bullish_signals"),
            "red_flags": cb.get("red_flags"),
        }
    digest["video_sentiment_60d"] = {
        "bullish_count": evidence.get("video_bull", 0),
        "bearish_count": evidence.get("video_bear", 0),
    }
    digest["insider_form4"] = {
        "buys": evidence.get("insider_buys", 0),
        "sells": evidence.get("insider_sells", 0),
    }
    try:
        from .alexandria_intel import get_cached_quiver_summary

        q_sum = get_cached_quiver_summary(sym)
        if q_sum:
            digest["quiver_alt_data"] = q_sum
    except Exception:
        pass
    try:
        from .federal_contracts import get_cached_federal_contracts_summary

        fc_sum = get_cached_federal_contracts_summary(conn, sym)
        if fc_sum:
            digest["federal_contracts"] = fc_sum
    except Exception:
        pass
    if evidence.get("memo"):
        digest["ai_memo_verdict"] = evidence["memo"].get("verdict")

    prompt = (
        f"You are an institutional equity analyst calibrating a 10-year DCF for {sym}.\n"
        "Synthesize ONLY the qualitative evidence below into bounded, disciplined DCF lever adjustments.\n"
        "Be conservative — distinguish structural moat/margin gains from temporary/cyclical spikes (e.g., sports/election ad cycles, memory peaks).\n\n"
        f"Evidence Package:\n{json.dumps(digest, default=str)}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "g0_delta_pct": number in [-6.0, 6.0] (percentage-point nudge to starting growth rate)\n'
        '- "decay_delta": number in [-0.10, 0.10] (nudge to competitive-advantage fade persistence)\n'
        '- "hurdle_delta_bps": integer in [-100, 150] (basis-point risk/discount-rate adjustment)\n'
        '- "margin_delta_pct": number in [-5.0, 5.0] (percentage-point nudge to margin/FCF conversion)\n'
        '- "summary": 1-2 crisp sentences synthesizing why the evidence raises or lowers fair value\n'
        '- "drivers": array of 2-4 objects {"label": "short tag", "direction": "positive|negative|neutral", "rationale": "concise 1-sentence reason"}\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.2)
    now_iso = datetime.now(timezone.utc).isoformat()
    raw_drivers = parsed.get("drivers") if isinstance(parsed.get("drivers"), list) else []
    drivers: List[Dict[str, str]] = []
    for d in raw_drivers[:4]:
        if isinstance(d, dict) and d.get("label"):
            direction = str(d.get("direction") or "neutral").lower()
            if direction not in ("positive", "negative", "neutral"):
                direction = "neutral"
            drivers.append({
                "label": str(d.get("label")).strip()[:60],
                "direction": direction,
                "rationale": str(d.get("rationale") or "").strip()[:220],
            })

    synthesis = {
        "symbol": sym,
        "g0_delta_pct": round(_clamp(float(parsed.get("g0_delta_pct") or 0.0), -6.0, 6.0), 2),
        "decay_delta": round(_clamp(float(parsed.get("decay_delta") or 0.0), -0.10, 0.10), 3),
        "hurdle_delta_bps": int(round(_clamp(float(parsed.get("hurdle_delta_bps") or 0.0), -100.0, 150.0))),
        "margin_delta_pct": round(_clamp(float(parsed.get("margin_delta_pct") or 0.0), -5.0, 5.0), 2),
        "summary": str(parsed.get("summary") or f"Synthesized qualitative DCF view for {sym}.").strip(),
        "drivers": drivers,
        "model_used": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
        "generated_at": now_iso,
    }
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(synthesis), synthesis["model_used"], now_iso),
    )
    conn.commit()
    _evict_durability_cache(sym)
    pt = _refresh_unlocked_stock_pt(conn, sym)
    return {"symbol": sym, "synthesis": synthesis, "cached": False, "price_target": pt}


def clear_valuation_synthesis(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    sym = (symbol or "").strip().upper()
    conn.execute("DELETE FROM ai_cache WHERE cache_key = ?", (f"valuation_synthesis:{sym}",))
    conn.commit()
    _evict_durability_cache(sym)
    pt = _refresh_unlocked_stock_pt(conn, sym)
    return {"symbol": sym, "cleared": True, "price_target": pt}


def draft_sotp_segments(conn: sqlite3.Connection, symbol: str) -> Dict[str, Any]:
    """Draft Sum-of-the-Parts segments from cached 10-Q segment highlights (or starter split)."""
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")

    prof = _load_profile_from_db(conn, sym)
    price = _safe_float(row["price"]) or 0.0
    mcap = _safe_float(row["market_cap"]) or 0.0
    shares = _resolve_consolidated_shares(conn, sym, row["name"], price, mcap)
    shares_out_m = round(shares / 1e6, 2) if (shares and shares > 0) else 1000.0
    tot_rev_b = round((_safe_float(prof.get("total_revenue")) or 0.0) / 1e9, 2)
    opm = _safe_float(prof.get("operating_margin")) or 0.15
    ev_ebitda = _safe_float(prof.get("ev_to_ebitda"))

    evidence = _load_evidence_inputs(conn, sym)
    fb = evidence.get("filing_brief") or {}
    cb = evidence.get("call_brief") or {}

    if os.environ.get("CREDENZA_TESTING") != "1":
        try:
            api_key = resolve_gemini_api_key(conn)
            prompt = (
                f"Draft a clean Sum-of-the-Parts (SOTP) valuation table for {sym} ({row['name']}).\n"
                f"Annual Total Revenue: ${tot_rev_b:.2f}B | Operating Margin: {opm * 100:.1f}% | Market Cap: ${mcap / 1e9:.1f}B | EV/EBITDA: {ev_ebitda}\n"
                f"10-Q Segment Highlights: {json.dumps(fb.get('segment_highlights') or [])}\n"
                f"10-Q Key Metrics: {json.dumps(fb.get('key_metrics') or [])}\n"
                f"Earnings Call Headline: {json.dumps(cb.get('headline') or '')}\n\n"
                "Return valid JSON with:\n"
                '- "segments": array of 2-5 objects {"name": "segment", "metric_type": "revenue|ebit|ebitda|fcf", "value_b": positive float in USD billions, "multiple": fair target multiple float}\n'
                '- "rationale": 1 concise sentence explaining the segment split & multiples\n'
                "Ensure segment metrics reflect annual ($B) run-rate rather than a single quarter."
            )
            parsed = call_gemini_json(api_key, prompt, temperature=0.2) if api_key else {}
            raw_segs = parsed.get("segments") if isinstance(parsed.get("segments"), list) else []
            segs: List[Dict[str, Any]] = []
            for idx, s in enumerate(raw_segs[:5]):
                if not isinstance(s, dict):
                    continue
                val_b = _safe_float(s.get("value_b"))
                mult = _safe_float(s.get("multiple"))
                if val_b is None or val_b <= 0 or mult is None or mult <= 0:
                    continue
                mt = str(s.get("metric_type") or "revenue").lower()
                if mt not in ("revenue", "ebit", "ebitda", "fcf"):
                    mt = "revenue"
                segs.append({
                    "id": f"seg_{idx + 1}",
                    "name": str(s.get("name") or f"Segment {idx + 1}").strip()[:48],
                    "metric_type": mt,
                    "value_b": round(val_b, 2),
                    "multiple": round(_clamp(mult, 0.5, 100.0), 2),
                    "enabled": True,
                    "note": "",
                })
            if len(segs) >= 2:
                return {
                    "symbol": sym,
                    "source": "ai_10q",
                    "shares_out_m": shares_out_m,
                    "segments": segs,
                    "rationale": str(parsed.get("rationale") or f"Drafted {len(segs)} segments from cached 10-Q highlights.").strip(),
                }
        except Exception:
            pass

    # Clean deterministic fallback starter template
    base_rev = max(tot_rev_b, 1.0)
    core_rev = round(base_rev * 0.72, 2)
    sec_rev = round(base_rev * 0.28, 2)
    core_mult = round(_clamp(1.8 + opm * 8.0, 1.5, 6.0), 1)
    sec_mult = round(_clamp(3.0 + opm * 14.0, 2.5, 10.0), 1)
    return {
        "symbol": sym,
        "source": "starter_template",
        "shares_out_m": shares_out_m,
        "segments": [
            {
                "id": "seg_1",
                "name": "Core Operating Business",
                "metric_type": "revenue",
                "value_b": core_rev,
                "multiple": core_mult,
                "enabled": True,
                "note": "72% starter split",
            },
            {
                "id": "seg_2",
                "name": "Growth / Secondary Segment",
                "metric_type": "revenue",
                "value_b": sec_rev,
                "multiple": sec_mult,
                "enabled": True,
                "note": "28% starter split",
            },
        ],
        "rationale": "Starter template (configure AI key for 10-Q segment extraction).",
    }
