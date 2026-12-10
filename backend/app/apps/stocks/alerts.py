from datetime import date, datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Optional, Set

from .portfolio import get_portfolio_summary
from .prebuy import get_prebuy_summary
from .schema import get_score_deltas_7d


def _today_dismissed_key() -> str:
    return f"alerts_dismissed:{datetime.now(timezone.utc).strftime('%Y-%m-%d')}"


def _load_dismissed_ids(conn: sqlite3.Connection) -> Set[str]:
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (_today_dismissed_key(),),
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


def _save_dismissed_ids(conn: sqlite3.Connection, ids: Set[str]) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, 'system', ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            created_at = excluded.created_at
        """,
        (_today_dismissed_key(), json.dumps({"ids": sorted(ids)}), now_iso),
    )
    conn.commit()


def _days_until(date_str: Optional[str]) -> Optional[int]:
    if not date_str:
        return None
    raw = str(date_str).strip()[:10]
    if len(raw) < 10:
        return None
    try:
        return (date.fromisoformat(raw) - datetime.now(timezone.utc).date()).days
    except ValueError:
        return None


_SEV_ORDER = {"critical": 0, "warning": 1, "opportunity": 2}


def get_stock_alerts(conn: sqlite3.Connection) -> Dict[str, Any]:
    dismissed = _load_dismissed_ids(conn)
    portfolio = get_portfolio_summary(conn)
    prebuy = get_prebuy_summary(conn)
    deltas = get_score_deltas_7d(conn)

    # Pre-load cached SEC YoY filing diffs for portfolio holdings
    filing_drift_map: Dict[str, str] = {}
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
                    filing_drift_map[sym] = str(payload.get("headline") or "YoY risk language escalated")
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

    # 1-6. Portfolio Holdings Discipline & Risk Alerts
    for h in portfolio.get("holdings", []):
        sym = h["symbol"]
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
        elif dur_score is not None and m_base is not None and px is not None and px >= m_base:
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
        if rsi is not None and rsi >= 75.0:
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
            _push(
                f"FILING_ESCALATING:{sym}",
                sym,
                "FILING_ESCALATING",
                "warning",
                f"{sym} 10-Q/K risk drift escalating",
                filing_drift_map[sym],
                "SEC Drift",
                "detail",
            )

    # 7-8. Pre-Buy Staging Alerts
    for it in prebuy.get("items", []):
        sym = it["symbol"]
        if it.get("in_buy_zone") and it.get("price") is not None and it.get("target_entry") is not None:
            pct = it.get("pct_to_entry")
            _push(
                f"BUY_ZONE_HIT:{sym}",
                sym,
                "BUY_ZONE_HIT",
                "opportunity",
                f"{sym} entered Pre-Buy zone",
                f"Live ${it['price']:.2f} vs entry ${it['target_entry']:.2f} ({pct:+.1f}%)."
                if pct is not None
                else f"Live ${it['price']:.2f} at/below target entry ${it['target_entry']:.2f}.",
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
        dismissed = _load_dismissed_ids(conn)
        dismissed.add(clean_id)
        _save_dismissed_ids(conn, dismissed)
    return get_stock_alerts(conn)
