from datetime import date, datetime, timedelta, timezone
import json
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from zoneinfo import ZoneInfo

from .portfolio import get_portfolio_summary
from .prebuy import get_prebuy_summary
from .schema import get_score_deltas_7d

_ET_TZ = ZoneInfo("America/New_York")
_PERSISTENT_DISMISSED_KEY = "alerts_dismissed_persistent"
_PERSISTENT_ALERT_PREFIXES = ("FILING_ESCALATING:", "VIDEO_SIGNAL:", "NEWS_PULSE_FLIP:")


def _today_dismissed_key(now_utc: Optional[datetime] = None) -> str:
    base = now_utc or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return f"alerts_dismissed:{base.astimezone(_ET_TZ).strftime('%Y-%m-%d')}"


def _is_persistent_alert_id(alert_id: str) -> bool:
    return str(alert_id or "").startswith(_PERSISTENT_ALERT_PREFIXES)


def _load_id_set(conn: sqlite3.Connection, cache_key: str) -> Set[str]:
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row or not row["payload_json"]:
        return set()
    try:
        data = json.loads(row["payload_json"])
        if isinstance(data, list):
            return {str(x) for x in data if x}
        if isinstance(data, dict) and isinstance(data.get("ids"), list):
            return {str(x) for x in data["ids"] if x}
    except Exception:
        pass
    return set()


def _save_id_set(conn: sqlite3.Connection, cache_key: str, ids: Set[str]) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, 'system', ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps({"ids": sorted(ids)}), now_iso),
    )
    conn.commit()


def _load_dismissed_ids(conn: sqlite3.Connection) -> Set[str]:
    return _load_id_set(conn, _today_dismissed_key()) | _load_id_set(conn, _PERSISTENT_DISMISSED_KEY)


def _record_dismissed_ids(conn: sqlite3.Connection, new_ids: Iterable[str]) -> None:
    clean = [str(x).strip() for x in new_ids if str(x or "").strip()]
    if not clean:
        return
    daily_new = {x for x in clean if not _is_persistent_alert_id(x)}
    persistent_new = {x for x in clean if _is_persistent_alert_id(x)}

    if daily_new:
        today_key = _today_dismissed_key()
        existing_daily = _load_id_set(conn, today_key)
        existing_daily.update(daily_new)
        _save_id_set(conn, today_key, existing_daily)

    if persistent_new:
        existing_persistent = _load_id_set(conn, _PERSISTENT_DISMISSED_KEY)
        existing_persistent.update(persistent_new)
        if len(existing_persistent) > 500:
            existing_persistent = set(sorted(existing_persistent)[-500:])
        _save_id_set(conn, _PERSISTENT_DISMISSED_KEY, existing_persistent)


def _days_until(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    raw = str(date_str).strip()[:10]
    if len(raw) < 10:
        return None
    try:
        return (date.fromisoformat(raw) - datetime.now(_ET_TZ).date()).days
    except ValueError:
        return None


_SEV_ORDER = {"critical": 0, "warning": 1, "opportunity": 2}


def get_stock_alerts(conn: sqlite3.Connection) -> Dict[str, Any]:
    dismissed = _load_dismissed_ids(conn)
    portfolio = get_portfolio_summary(conn)
    prebuy = get_prebuy_summary(conn)
    deltas = get_score_deltas_7d(conn)

    # Pre-load cached SEC YoY filing diffs for portfolio holdings
    filing_drift_map: Dict[str, Tuple[str, str]] = {}
    held_syms = [h["symbol"] for h in portfolio.get("holdings", [])]
    if held_syms:
        keys = [f"filing_diff_latest:{sym}" for sym in held_syms]
        placeholders = ",".join("?" for _ in keys)
        diff_rows = conn.execute(
            f"SELECT cache_key, payload_json FROM ai_cache WHERE cache_key IN ({placeholders})",
            keys,
        ).fetchall()
        for dr in diff_rows:
            sym = str(dr["cache_key"]).split(":", 1)[-1].upper()
            try:
                payload = json.loads(dr["payload_json"] or "{}")
                if payload.get("risk_drift") == "Escalating":
                    headline = str(payload.get("headline") or "YoY risk language escalated")
                    version = str(
                        payload.get("current_accession")
                        or payload.get("current_filing_date")
                        or ""
                    ).strip()
                    filing_drift_map[sym] = (headline, version)
            except Exception:
                pass

    alerts: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    alerted_symbols: Set[str] = set()

    def _push(
        alert_id: str,
        symbol: str,
        category: str,
        severity: str,
        title: str,
        detail: str,
        metric_label: Optional[str] = None,
        action_tab: str = "detail",
    ) -> None:
        if alert_id in dismissed or alert_id in seen_ids:
            return
        seen_ids.add(alert_id)
        alerted_symbols.add(symbol)
        alerts.append(
            {
                "id": alert_id,
                "symbol": symbol,
                "category": category,
                "severity": severity,
                "title": title,
                "detail": detail,
                "metric_label": metric_label,
                "action_tab": action_tab,
            }
        )

    # 1-6. Portfolio Holdings Discipline & Risk Alerts (sleeve-aware)
    for h in portfolio.get("holdings", []):
        sym = h["symbol"]
        sleeve = str(h.get("sleeve") or "core").strip().lower()
        px = h.get("price")
        sl = h.get("stop_loss")
        pt = h.get("price_target")
        stop_dist = h.get("stop_distance_pct")
        target_dist = h.get("target_distance_pct")
        m_base = h.get("model_base_target")
        dur_score = h.get("durability_score")

        if stop_dist is not None and sl is not None and px is not None:
            if stop_dist <= 0:
                _push(
                    f"STOP_BREACH:{sym}",
                    sym,
                    "STOP_BREACH",
                    "critical",
                    f"{sym} breached stop loss",
                    f"Live ${px:.2f} is at/below stop ${sl:.2f} ({stop_dist * 100:.1f}%).",
                    f"Stop ${sl:.2f}",
                    "portfolio",
                )
            elif stop_dist <= 0.03:
                if sleeve == "core":
                    _push(
                        f"NEAR_STOP:{sym}",
                        sym,
                        "NEAR_STOP",
                        "warning",
                        f"{sym} (Core) near soft stop — verify thesis",
                        f"Live ${px:.2f} sits {stop_dist * 100:.1f}% above ${sl:.2f}. Core compounder: confirm thesis vs trim.",
                        f"+{stop_dist * 100:.1f}% buffer",
                        "portfolio",
                    )
                elif sleeve == "turnaround":
                    _push(
                        f"NEAR_STOP:{sym}",
                        sym,
                        "NEAR_STOP",
                        "warning",
                        f"{sym} (Turnaround) near wide stop",
                        f"Live ${px:.2f} sits {stop_dist * 100:.1f}% above ${sl:.2f}. Monitor turnaround milestones rather than hair-trigger stop.",
                        f"+{stop_dist * 100:.1f}% buffer",
                        "portfolio",
                    )
                else:
                    _push(
                        f"NEAR_STOP:{sym}",
                        sym,
                        "NEAR_STOP",
                        "warning",
                        f"{sym} within {stop_dist * 100:.1f}% of stop",
                        f"Live ${px:.2f} sits just above stop ${sl:.2f}.",
                        f"+{stop_dist * 100:.1f}% buffer",
                        "portfolio",
                    )

        if target_dist is not None and target_dist <= 0 and pt is not None and px is not None:
            _push(
                f"TARGET_HIT:{sym}",
                sym,
                "TARGET_HIT",
                "opportunity",
                f"{sym} reached take-profit target",
                f"Live ${px:.2f} reached/exceeded target ${pt:.2f}. Review trim discipline.",
                f"Target ${pt:.2f}",
                "portfolio",
            )

        elif sleeve != "core" and dur_score is not None and m_base is not None and px is not None and px >= m_base:
            _push(
                f"MODEL_BASE_HIT:{sym}",
                sym,
                "TARGET_HIT",
                "opportunity",
                f"{sym} reached Cycle Base PT",
                f"Live ${px:.2f} is at/above model base target ${m_base:.2f}.",
                f"Base ${m_base:.2f}",
                "portfolio",
            )

        tgt_wt = h.get("target_weight_pct")
        cur_wt = h.get("weight_pct")
        if tgt_wt is not None and float(tgt_wt) > 0 and cur_wt is not None:
            drift = float(cur_wt) - float(tgt_wt)
            if abs(drift) >= 3.0:
                _push(
                    f"WEIGHT_DRIFT:{sym}",
                    sym,
                    "WEIGHT_DRIFT",
                    "warning",
                    f"{sym} drifted {drift:+.1f}% vs {float(tgt_wt):.1f}% target",
                    f"Live weight {float(cur_wt):.1f}% vs target {float(tgt_wt):.1f}%. Open Portfolio -> Tools -> Rebalancer.",
                    f"{drift:+.1f}% drift",
                    "portfolio",
                )

        delta = h.get("score_delta_7d")
        if delta is not None and delta <= -8.0:
            _push(
                f"SCORE_DROP:{sym}",
                sym,
                "SCORE_DROP",
                "warning",
                f"{sym} quant score dropped {delta:.1f} pts (7D)",
                f"Composite score is now {h.get('composite_score') or '—'} ({h.get('signal_tier') or 'Watch'}).",
                f"{delta:.1f} pts",
                "detail",
            )

        rsi = h.get("rsi_14")
        if sleeve != "core" and rsi is not None and rsi >= 75.0:
            _push(
                f"OVERBOUGHT:{sym}",
                sym,
                "OVERBOUGHT",
                "warning",
                f"{sym} overbought (RSI {rsi:.1f})",
                "Extended short-term momentum — monitor trailing stop or partial trim.",
                f"RSI {rsi:.1f}",
                "detail",
            )

        edays = _days_until(h.get("next_earnings_date"))
        if edays is not None and 0 <= edays <= 5:
            _push(
                f"EARNINGS_SOON:{sym}",
                sym,
                "EARNINGS_SOON",
                "warning",
                f"{sym} reports earnings in {edays}d",
                f"Next earnings date: {h.get('next_earnings_date')}. Check position size and stop.",
                f"T-{edays}d",
                "detail",
            )

        if sym in filing_drift_map:
            headline, version = filing_drift_map[sym]
            alert_id = f"FILING_ESCALATING:{sym}:{version}" if version else f"FILING_ESCALATING:{sym}"
            _push(
                f"FILING_ESCALATING:{sym}:{version}" if version else f"FILING_ESCALATING:{sym}",
                sym,
                "FILING_ESCALATING",
                "warning",
                f"{sym} 10-Q/K risk drift escalating",
                headline,
                "SEC Drift",
                "detail",
            )

    max_sec_pct = float(portfolio.get("max_sector_weight_pct") or 35.0)
    sec_weight_lookup = {
        str(sw.get("sector")): float(sw.get("weight_pct") or 0.0)
        for sw in (portfolio.get("sector_weights") or [])
    }
    for sec_name in portfolio.get("sector_cap_breaches") or []:
        wt = sec_weight_lookup.get(sec_name, max_sec_pct)
        _push(
            f"SECTOR_CAP_BREACH:{sec_name}",
            sec_name.upper(),
            "SECTOR_CAP",
            "warning",
            f"{sec_name} sector weight {wt:.1f}% > {max_sec_pct:.0f}% cap",
            f"Holdings in {sec_name} exceed your {max_sec_pct:.0f}% sector cap. Avoid adding more sector exposure until rebalanced.",
            f"{wt:.1f}%",
            "portfolio",
        )

    # Living Investment Thesis Review-Due Alerts (auto-seeds skeleton theses for holdings)
    try:
        from .theses import list_holding_thesis_statuses

        for sym, tst in list_holding_thesis_statuses(conn).items():
            if tst.get("review_due") and tst.get("next_due_checkpoint"):
                cp = str(tst["next_due_checkpoint"])
                _push(
                    f"THESIS_REVIEW:{sym}:{cp}",
                    sym,
                    "THESIS_REVIEW",
                    "warning",
                    f"{sym} {cp} thesis review due",
                    "Confirm core assumptions & invalidation rule on Stock Detail.",
                    f"{cp} Due",
                    "detail",
                )
    except Exception:
        pass

    # 7-8. Pre-Buy Staging Alerts
    for it in prebuy.get("items", []):
        sym = it["symbol"]
        if it.get("in_buy_zone") and it.get("price") is not None and it.get("target_entry") is not None:
            pct = it.get("pct_to_entry")
            base_detail = (
                f"Live ${it['price']:.2f} vs entry ${it['target_entry']:.2f} ({pct:+.1f}%)."
                if pct is not None
                else f"Live ${it['price']:.2f} at/below target entry ${it['target_entry']:.2f}."
            )
            pt_sum = str(it.get("model_pt_summary") or "").strip()
            detail = f"{base_detail} · {pt_sum}" if pt_sum else base_detail
            _push(
                f"BUY_ZONE_HIT:{sym}",
                sym,
                "BUY_ZONE_HIT",
                "opportunity",
                f"{sym} entered Pre-Buy zone",
                detail,
                f"Entry ${it['target_entry']:.2f}",
                "prebuy",
            )
        if it.get("earnings_soon") and it.get("earnings_days") is not None:
            _push(
                f"PREBUY_EARNINGS:{sym}",
                sym,
                "EARNINGS_SOON",
                "warning",
                f"{sym} (Pre-Buy) earnings in {it['earnings_days']}d",
                "Upcoming earnings before entry — consider staging starter size after print.",
                f"T-{it['earnings_days']}d",
                "prebuy",
            )

    # 9. Watchlist Strong Buy Score Surges (cap 3)
    surge_candidates = []
    rows = conn.execute(
        """
        SELECT symbol, name, composite_score, signal_tier, price
        FROM stocks
        WHERE is_benchmark = 0 AND in_watchlist = 1 AND signal_tier = 'Strong Buy'
        ORDER BY COALESCE(composite_score, 0) DESC
        """
    ).fetchall()
    for r in rows:
        sym = str(r["symbol"]).upper()
        d7 = deltas.get(sym)
        if sym not in alerted_symbols and d7 is not None and d7 >= 6.0:
            surge_candidates.append((d7, sym, r["name"], r["composite_score"], r["price"]))
    surge_candidates.sort(key=lambda x: x[0], reverse=True)
    for d7, sym, name, score, px in surge_candidates[:3]:
        _push(
            f"STRONG_BUY_SURGE:{sym}",
            sym,
            "STRONG_BUY_SURGE",
            "opportunity",
            f"{sym} Strong Buy surge (+{d7:.1f} pts)",
            f"{name or sym} jumped to {score:.1f} Strong Buy ({f'${px:.2f}' if px else '—'}).",
            f"+{d7:.1f} 7D",
            "detail",
        )

    # 10. Recent AI News Pulse Tone Flip (within 24h)
    now_utc = datetime.now(timezone.utc)
    cutoff_24h = now_utc - timedelta(hours=24)
    flip_row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = 'news_pulse_flip_latest'"
    ).fetchone()
    if flip_row and flip_row["payload_json"]:
        try:
            flip_data = json.loads(flip_row["payload_json"])
            flipped_raw = str(flip_data.get("flipped_at") or "").strip()
            if flipped_raw:
                flipped_dt = datetime.fromisoformat(flipped_raw.replace("Z", "+00:00"))
                if flipped_dt.tzinfo is None:
                    flipped_dt = flipped_dt.replace(tzinfo=timezone.utc)
                if flipped_dt >= cutoff_24h:
                    prev_t = str(flip_data.get("previous_tone") or "Mixed")
                    new_t = str(flip_data.get("tone") or "Mixed")
                    sev = "warning" if new_t == "Bearish" else "opportunity"
                    _push(
                        f"NEWS_PULSE_FLIP:{prev_t}->{new_t}:{flipped_raw[:10]}",
                        "MACRO",
                        "NEWS_PULSE_FLIP",
                        sev,
                        f"News Pulse flipped {prev_t} → {new_t}",
                        str(flip_data.get("summary") or f"Headline narrative shifted from {prev_t} to {new_t}."),
                        f"Pulse: {new_t}",
                        "news",
                    )
        except Exception:
            pass

    # 11. Recent Portfolio Holding Video Signals (within 24h, cap 3)
    if held_syms:
        held_set = {str(s).upper() for s in held_syms}
        yt_rows = conn.execute(
            """
            SELECT video_id, title, channel_name, stance, summary, tickers_json, analyzed_at
            FROM youtube_analyses
            WHERE analyzed_at >= ? AND stance IN ('Bullish', 'Bearish')
            ORDER BY analyzed_at DESC
            LIMIT 25
            """,
            (cutoff_24h.isoformat(),),
        ).fetchall()
        yt_pushed = 0
        for yr in yt_rows:
            if yt_pushed >= 3:
                break
            try:
                v_tickers = {str(t).upper() for t in json.loads(yr["tickers_json"] or "[]")}
            except Exception:
                v_tickers = set()
            matched_syms = sorted(v_tickers & held_set)
            if not matched_syms:
                continue
            sym = matched_syms[0]
            stance = str(yr["stance"] or "Neutral")
            ch_name = str(yr["channel_name"] or "YouTube")
            v_title = str(yr["title"] or yr["video_id"])
            v_sum = str(yr["summary"] or "").strip()
            detail = f"{v_title} — {v_sum}".strip(" —")[:240]
            _push(
                f"VIDEO_SIGNAL:{sym}:{yr['video_id']}",
                sym,
                "VIDEO_SIGNAL",
                "warning" if stance == "Bearish" else "opportunity",
                f"{sym} {stance} video ({ch_name})",
                detail,
                f"YT {stance}",
                "detail",
            )
            yt_pushed += 1

    # 12. High-Conviction Unstaged Stabilized Bargains (cap 3, offline-safe)
    try:
        from .markets import get_cached_markets_state
        from .tactical import compute_tactical_horizon, scan_bargain_radar

        ov, frames = get_cached_markets_state()
        outlook = compute_tactical_horizon(conn, frames=frames, overview=ov)
        radar = scan_bargain_radar(conn, tactical_outlook=outlook, limit=25)
        pushed_bargains = 0
        for b in radar.get("bargains") or []:
            if pushed_bargains >= 3:
                break
            sym = str(b.get("symbol") or "").upper()
            bscore = int(b.get("bargain_score") or 0)
            if (
                not sym
                or b.get("is_owned")
                or b.get("in_prebuy")
                or b.get("knife_status") != "stabilized"
                or bscore < 55
                or sym in alerted_symbols
            ):
                continue
            _push(
                f"BARGAIN_RADAR:{sym}",
                sym,
                "BARGAIN_RADAR",
                "opportunity",
                f"{sym} Stabilized Bargain ({bscore}/100)",
                f"{b.get('summary') or 'Stabilized dislocation'} · {b.get('recommended_tranche_label') or 'Deploy'}.",
                f"Bargain {bscore}",
                "detail",
            )
            pushed_bargains += 1
    except Exception:
        pass

    alerts.sort(key=lambda a: (_SEV_ORDER.get(a["severity"], 9), a["symbol"], a["id"]))
    crit = sum(1 for a in alerts if a["severity"] == "critical")
    warn = sum(1 for a in alerts if a["severity"] == "warning")
    opp = sum(1 for a in alerts if a["severity"] == "opportunity")

    return {
        "alerts": alerts,
        "critical_count": crit,
        "warning_count": warn,
        "opportunity_count": opp,
        "total_count": len(alerts),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def dismiss_stock_alert(conn: sqlite3.Connection, alert_id: str) -> Dict[str, Any]:
    clean_id = (alert_id or "").strip()
    if clean_id:
        _record_dismissed_ids(conn, [clean_id])
    return get_stock_alerts(conn)


def dismiss_all_stock_alerts(conn: sqlite3.Connection) -> Dict[str, Any]:
    for _ in range(3):
        current = get_stock_alerts(conn)
        active_ids = [str(a["id"]) for a in current.get("alerts") or [] if a.get("id")]
        if not active_ids:
            return current
        _record_dismissed_ids(conn, active_ids)
    return get_stock_alerts(conn)
