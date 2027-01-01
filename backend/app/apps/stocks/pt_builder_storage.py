from datetime import datetime, timezone
import json
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Tuple

from .models import (
    PtBuilderContextResponse,
    PtBuilderInputs,
    PtBuilderOutput,
    PtCalibrationAuditItem,
    PtCustomSummaryItem,
)
from .playbook import get_investor_profile
from .schema import record_price_target_snapshot

def _ptb():
    mod = sys.modules.get("app.apps.stocks.pt_builder")
    if mod is None:
        from . import pt_builder as mod  # type: ignore[no-redef]
    return mod


def preview_pt_for_symbol(
    conn: sqlite3.Connection,
    symbol: str,
    inputs: PtBuilderInputs,
) -> PtBuilderOutput:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")
    current_price = _ptb()._safe_float(row["price"]) or 0.0
    durability_payload = _ptb()._peek_cached_durability_payload(sym)
    live_fund = _ptb()._load_cached_pt_fundamentals(conn, sym)
    ws_details = _ptb()._peek_cached_wall_street_details(sym)
    algo_pt = _ptb()._compute_algo_snapshot_offline(conn, row, durability_payload, ws_details, live_fund)
    algo_peers = _ptb()._get_peer_multiples(conn, sym, row["sector"], row["industry"])
    eff_cycle = (durability_payload or {}).get("cycle_risk_level") or row["cycle_risk_level"]
    eff_dur = (durability_payload or {}).get("durability_score") or row["durability_score"]
    algo_haircut_pct = _ptb()._estimate_algo_haircut_pct(
        algo_pt,
        eff_cycle,
        eff_dur,
        _ptb()._safe_float(row["pe_fwd"]),
        float(algo_peers.get("peer_median_pe") or 20.0),
    )
    profile = get_investor_profile(conn)
    return _ptb().calculate_pt_preview(
        current_price=current_price,
        inputs=inputs,
        algo_base_pt=_ptb()._safe_float((algo_pt or {}).get("base_target")),
        algo_haircut_pct=algo_haircut_pct,
        min_upside_pct=float(profile.get("min_upside_to_base_pct") or 18.0),
        min_asymmetry_rr=float(profile.get("min_asymmetry_rr") or 1.75),
        eps_growth_fwd=_ptb()._safe_float(row["eps_growth_fwd"]),
        hist_5y_pe=_ptb()._safe_float(live_fund.get("hist_5y_pe")),
        peer_median_pe=float(algo_peers.get("peer_median_pe") or 20.0),
    )


def _evict_ticker_caches(conn: sqlite3.Connection, sym: str) -> None:
    try:
        from .durability import _DURABILITY_CACHE, _DURABILITY_LOCK

        with _DURABILITY_LOCK:
            _DURABILITY_CACHE.pop(sym, None)
    except Exception:
        pass
    try:
        conn.execute(
            "DELETE FROM ai_cache WHERE cache_key = ? OR cache_key LIKE 'prebuy_ai_rank%'",
            (f"memo:{sym}",),
        )
    except Exception:
        pass


def publish_custom_pt(
    conn: sqlite3.Connection,
    symbol: str,
    inputs: PtBuilderInputs,
) -> PtBuilderContextResponse:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")
    current_price = _ptb()._safe_float(row["price"]) or 0.0
    preview = preview_pt_for_symbol(conn, sym, inputs)
    if (
        preview.final_base_pt is None
        or preview.final_base_pt <= 0
        or preview.bear_pt is None
        or preview.bull_pt is None
    ):
        raise ValueError("Cannot publish Custom PT: final Base, Bear, and Bull targets must be positive.")

    now_iso = _ptb()._now_iso()
    today_iso = now_iso[:10]
    conn.execute(
        """
        INSERT INTO custom_price_targets (
            symbol, updated_at, payload_json, raw_pt, final_base_pt, bear_pt, bull_pt,
            asymmetry_rr, override_group, cyclical_haircut_pct, mos_discount_pct,
            haircut_note, thesis_note
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            updated_at = excluded.updated_at,
            payload_json = excluded.payload_json,
            raw_pt = excluded.raw_pt,
            final_base_pt = excluded.final_base_pt,
            bear_pt = excluded.bear_pt,
            bull_pt = excluded.bull_pt,
            asymmetry_rr = excluded.asymmetry_rr,
            override_group = excluded.override_group,
            cyclical_haircut_pct = excluded.cyclical_haircut_pct,
            mos_discount_pct = excluded.mos_discount_pct,
            haircut_note = excluded.haircut_note,
            thesis_note = excluded.thesis_note
        """,
        (
            sym,
            now_iso,
            inputs.model_dump_json(),
            preview.raw_blended_pt,
            preview.final_base_pt,
            preview.bear_pt,
            preview.bull_pt,
            preview.asymmetry_rr,
            inputs.override_group,
            float(inputs.cyclical_haircut_pct or 0.0),
            float(inputs.mos_discount_pct or 0.0),
            (inputs.haircut_note or "").strip(),
            (inputs.thesis_note or "").strip(),
        ),
    )

    conn.execute(
        """
        UPDATE stocks
        SET model_bear_target = ?,
            model_base_target = ?,
            model_bull_target = ?,
            model_asymmetry_rr = ?,
            model_pt_is_custom = 1,
            model_updated_at = ?
        WHERE symbol = ?
        """,
        (
            preview.bear_pt,
            preview.final_base_pt,
            preview.bull_pt,
            preview.asymmetry_rr,
            now_iso,
            sym,
        ),
    )

    record_price_target_snapshot(
        conn,
        sym,
        {
            "current_price": current_price,
            "bear_target": preview.bear_pt,
            "base_target": preview.final_base_pt,
            "bull_target": preview.bull_pt,
            "weighting_regime": "Custom PT",
            "confidence": "Custom",
            "discount_rate": None,
            "signal_alignment": "Custom",
        },
    )
    conn.execute(
        "UPDATE score_history SET model_base_target = ? WHERE symbol = ? AND date = ?",
        (preview.final_base_pt, sym, today_iso),
    )
    _evict_ticker_caches(conn, sym)
    conn.commit()
    try:
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        from ...core.metis_mnemosyne import log_decision_safe

        today_et = datetime.now(timezone.utc).astimezone(ZoneInfo("America/New_York")).date().isoformat()
        rationale = (inputs.thesis_note or inputs.haircut_note or f"Published custom Target Lock PT ${preview.final_base_pt:.2f}").strip()
        log_decision_safe(
            title=f"Target Lock {sym}: Base PT ${preview.final_base_pt:.2f}",
            rationale=rationale,
            source="target_lock",
            symbol=sym,
            target_price=preview.final_base_pt,
            review_days=30,
            action_hash=f"#/pt-builder?symbol={sym}",
            dedup_key=f"target_lock:{sym}:{today_et}",
        )
    except Exception:
        pass
    return _ptb().load_pt_builder_context(conn, sym, live_refresh=False)


def reset_custom_pt(conn: sqlite3.Connection, symbol: str) -> PtBuilderContextResponse:
    sym = (symbol or "").strip().upper()
    row = conn.execute("SELECT * FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    if row is None:
        raise ValueError(f"Stock symbol '{sym}' not found.")

    conn.execute("DELETE FROM custom_price_targets WHERE symbol = ?", (sym,))
    conn.execute("UPDATE stocks SET model_pt_is_custom = 0 WHERE symbol = ?", (sym,))

    durability_payload = _ptb()._peek_cached_durability_payload(sym)
    live_fund = _ptb()._load_cached_pt_fundamentals(conn, sym)
    ws_details = _ptb()._peek_cached_wall_street_details(sym)
    algo_pt = _ptb()._compute_algo_snapshot_offline(conn, row, durability_payload, ws_details, live_fund)

    now_iso = _ptb()._now_iso()
    if algo_pt is not None:
        conn.execute(
            """
            UPDATE stocks
            SET model_bear_target = ?,
                model_base_target = ?,
                model_bull_target = ?,
                model_asymmetry_rr = ?,
                model_pt_is_custom = 0,
                model_updated_at = ?
            WHERE symbol = ?
            """,
            (
                algo_pt.get("bear_target"),
                algo_pt.get("base_target"),
                algo_pt.get("bull_target"),
                algo_pt.get("asymmetry_rr"),
                now_iso,
                sym,
            ),
        )
        record_price_target_snapshot(conn, sym, algo_pt)
    else:
        conn.execute(
            """
            UPDATE stocks
            SET model_bear_target = NULL,
                model_base_target = NULL,
                model_bull_target = NULL,
                model_asymmetry_rr = NULL,
                model_pt_is_custom = 0,
                model_updated_at = NULL
            WHERE symbol = ?
            """,
            (sym,),
        )

    _evict_ticker_caches(conn, sym)
    conn.commit()
    return _ptb().load_pt_builder_context(conn, sym, live_refresh=False)


def list_custom_pts(conn: sqlite3.Connection) -> List[PtCustomSummaryItem]:
    rows = conn.execute(
        """
        SELECT c.*, s.name, s.sector, s.price, s.model_pt_is_custom
        FROM custom_price_targets c
        LEFT JOIN stocks s ON s.symbol = c.symbol
        WHERE COALESCE(s.model_pt_is_custom, 1) = 1
        ORDER BY c.updated_at DESC
        """
    ).fetchall()
    items: List[PtCustomSummaryItem] = []
    for r in rows:
        px = _ptb()._safe_float(r["price"])
        base = float(r["final_base_pt"])
        bear = float(r["bear_pt"])
        bull = float(r["bull_pt"])
        upside = round((base - px) / px, 4) if (px is not None and px > 0) else None
        rr = _ptb()._safe_rr(px, bear, base)
        items.append(
            PtCustomSummaryItem(
                symbol=str(r["symbol"]).upper(),
                name=r["name"],
                sector=r["sector"],
                price=round(px, 2) if px is not None else None,
                bear_pt=round(bear, 2),
                final_base_pt=round(base, 2),
                bull_pt=round(bull, 2),
                upside_pct=upside,
                asymmetry_rr=rr,
                override_group=r["override_group"],
                cyclical_haircut_pct=float(r["cyclical_haircut_pct"] or 0.0),
                mos_discount_pct=float(r["mos_discount_pct"] or 0.0),
                haircut_note=str(r["haircut_note"] or ""),
                thesis_note=str(r["thesis_note"] or ""),
                updated_at=str(r["updated_at"]),
            )
        )
    return items


def get_pt_calibration_audit(conn: sqlite3.Connection, limit: int = 15) -> List[PtCalibrationAuditItem]:
    """Identify Portfolio, Antechamber, and Custom PT tickers needing PT calibration review."""
    lim = max(1, min(50, int(limit)))
    port_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM prebuy_items").fetchall()
    }
    custom_rows = conn.execute(
        "SELECT symbol, updated_at, payload_json FROM custom_price_targets"
    ).fetchall()
    custom_map = {str(r["symbol"]).upper(): dict(r) for r in custom_rows}
    target_syms = sorted(port_syms | prebuy_syms | set(custom_map.keys()))
    if not target_syms:
        return []

    placeholders = ",".join("?" for _ in target_syms)
    srows = conn.execute(
        f"""
        SELECT symbol, yahoo_symbol, name, sector, price, model_base_target,
               model_pt_is_custom, model_updated_at
        FROM stocks
        WHERE symbol IN ({placeholders})
        """,
        tuple(target_syms),
    ).fetchall()
    now = datetime.now(timezone.utc)
    items: List[Tuple[int, PtCalibrationAuditItem]] = []

    for r in srows:
        sym = str(r["symbol"]).upper()
        yahoo_sym = str(r["yahoo_symbol"] or sym)
        px = _ptb()._safe_float(r["price"])
        base_pt = _ptb()._safe_float(r["model_base_target"])
        in_port = sym in port_syms
        in_pb = sym in prebuy_syms
        is_custom = bool(r["model_pt_is_custom"]) and sym in custom_map

        c_row = custom_map.get(sym)
        street_pt: Optional[float] = None
        if c_row and c_row.get("payload_json"):
            try:
                pjson = json.loads(c_row["payload_json"])
                street_pt = _ptb()._safe_float(pjson.get("street_target"))
            except Exception:
                pass
        if street_pt is None:
            ws = _ptb()._peek_cached_wall_street_details(sym)
            if ws.get("target_mean") is None and yahoo_sym != sym:
                ws = _ptb()._peek_cached_wall_street_details(yahoo_sym)
            street_pt = _ptb()._safe_float(ws.get("target_mean"))
        if street_pt is None:
            lf = _ptb()._load_cached_pt_fundamentals(conn, sym)
            street_pt = _ptb()._safe_float(lf.get("target_mean"))

        vs_street_pct: Optional[float] = None
        if base_pt is not None and street_pt is not None and street_pt > 0:
            vs_street_pct = round((base_pt - street_pt) / street_pt, 4)

        ref_ts = (c_row.get("updated_at") if is_custom and c_row else None) or r["model_updated_at"]
        days_old: Optional[int] = None
        if ref_ts:
            try:
                dt = datetime.fromisoformat(str(ref_ts).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                days_old = max(0, (now - dt).days)
            except Exception:
                days_old = None

        flags: List[str] = []
        notes: List[str] = []
        if base_pt is None or base_pt <= 0:
            flags.append("missing_pt")
            notes.append("No Model PT")
        if is_custom and days_old is not None and days_old > 45:
            flags.append("stale_custom")
            notes.append(f"Custom PT {days_old}d old")
        if vs_street_pct is not None and abs(vs_street_pct) >= 0.25:
            flags.append("wide_street_divergence")
            notes.append(f"{vs_street_pct * 100:+.0f}% vs Street")
        if in_pb and px is not None and px > 0 and base_pt is not None and base_pt > 0 and base_pt < px:
            flags.append("below_spot")
            notes.append("PT below spot")

        if not flags:
            continue

        severity = "critical" if ("missing_pt" in flags or "below_spot" in flags) else "warning"
        priority = (2 if in_port else (1 if in_pb else 0)) * 10 + len(flags) * 3 + (2 if severity == "critical" else 0)
        items.append(
            (
                priority,
                PtCalibrationAuditItem(
                    symbol=sym,
                    name=r["name"],
                    sector=r["sector"],
                    price=round(px, 2) if px is not None else None,
                    in_portfolio=in_port,
                    in_prebuy=in_pb,
                    is_custom=is_custom,
                    model_base_target=round(base_pt, 2) if base_pt is not None else None,
                    street_target=round(street_pt, 2) if street_pt is not None else None,
                    vs_street_pct=vs_street_pct,
                    days_since_update=days_old,
                    flags=flags,
                    severity=severity,
                    summary=" · ".join(notes),
                ),
            )
        )

    items.sort(key=lambda pair: (-pair[0], pair[1].symbol))
    return [pair[1] for pair in items[:lim]]


def apply_custom_pt_overlay(
    conn: sqlite3.Connection,
    sym: str,
    current_price: Optional[float],
    algo_pt: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Overlay a published Custom PT onto a durability price_target dict without mutating algo_pt."""
    key = (sym or "").strip().upper()
    srow = conn.execute(
        "SELECT COALESCE(model_pt_is_custom, 0) AS is_custom, price, sector, industry FROM stocks WHERE symbol = ?",
        (key,),
    ).fetchone()
    if srow is None or int(srow["is_custom"] or 0) != 1:
        return algo_pt

    crow = conn.execute(
        "SELECT * FROM custom_price_targets WHERE symbol = ?",
        (key,),
    ).fetchone()
    if crow is None:
        return algo_pt

    px = current_price if (current_price is not None and current_price > 0) else (_ptb()._safe_float(srow["price"]) or 0.0)
    bear = float(crow["bear_pt"])
    base = float(crow["final_base_pt"])
    bull = float(crow["bull_pt"])

    inputs_obj: Optional[PtBuilderInputs] = None
    anchors_out: List[Dict[str, Any]] = []
    if crow["payload_json"]:
        try:
            inputs_obj = PtBuilderInputs(**json.loads(crow["payload_json"]))
            prev = _ptb().calculate_pt_preview(px if px > 0 else base, inputs_obj)
            for m in prev.methods:
                if m.enabled and m.available and m.effective_weight_pct > 0 and m.implied_price is not None:
                    anchors_out.append(
                        {
                            "id": m.id,
                            "name": m.label,
                            "implied_price": m.implied_price,
                            "weight_pct": m.effective_weight_pct,
                            "summary": m.formula_text,
                        }
                    )
        except Exception:
            pass

    out = dict(algo_pt) if algo_pt else {}
    algo_base = _ptb()._safe_float((algo_pt or {}).get("base_target"))

    upside_base = round((base - px) / px, 4) if px > 0 else 0.0
    downside_bear = round((bear - px) / px, 4) if px > 0 else 0.0
    upside_bull = round((bull - px) / px, 4) if px > 0 else 0.0
    rr = _ptb()._safe_rr(px, bear, base)

    ws_target = _ptb()._safe_float(out.get("wall_street_target"))
    if ws_target is None and inputs_obj and inputs_obj.street_target:
        ws_target = _ptb()._safe_float(inputs_obj.street_target)
    vs_ws = round((base - ws_target) / ws_target, 4) if (ws_target is not None and ws_target > 0) else None

    note_parts = []
    if crow["override_group"]:
        note_parts.append(f"Group: {crow['override_group'].split(':', 1)[-1]}")
    if float(crow["cyclical_haircut_pct"] or 0.0) > 0:
        note_parts.append(f"Cycle Haircut -{float(crow['cyclical_haircut_pct']):.0f}%")
    if float(crow["mos_discount_pct"] or 0.0) > 0:
        note_parts.append(f"MOS -{float(crow['mos_discount_pct']):.0f}%")
    if algo_base is not None:
        note_parts.append(f"Algo PT ${algo_base:.2f}")
    custom_note = (crow["thesis_note"] or "").strip() or (crow["haircut_note"] or "").strip() or None

    out.update(
        {
            "current_price": round(px, 2),
            "bear_target": round(bear, 2),
            "base_target": round(base, 2),
            "bull_target": round(bull, 2),
            "upside_to_base_pct": upside_base,
            "downside_to_bear_pct": downside_bear,
            "upside_to_bull_pct": upside_bull,
            "asymmetry_rr": rr,
            "wall_street_target": round(ws_target, 2) if ws_target is not None else out.get("wall_street_target"),
            "vs_wall_street_pct": vs_ws,
            "peer_median_pe": out.get("peer_median_pe") or 20.0,
            "peer_group_scope": (crow["override_group"] or out.get("peer_group_scope") or "Custom"),
            "discount_rate": out.get("discount_rate") or 0.095,
            "signal_alignment": out.get("signal_alignment") or "Neutral",
            "conviction_score": out.get("conviction_score") or 50,
            "signal_notes": out.get("signal_notes") or [],
            "confidence": "Custom",
            "weighting_regime": "Custom PT",
            "methodology_summary": (
                f"Published Custom PT ({', '.join(note_parts) if note_parts else 'custom valuation blend'})."
                + (f" Thesis: {custom_note}" if custom_note else "")
            ),
            "anchors": anchors_out or out.get("anchors") or [],
            "is_custom": True,
            "algo_base_target": round(algo_base, 2) if algo_base is not None else None,
            "custom_updated_at": str(crow["updated_at"]),
            "custom_note": custom_note,
            "override_group": crow["override_group"],
        }
    )
    return out
