from datetime import datetime, timedelta, timezone
import json
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

import requests

from .theaters import classify_theater, is_conflict_relevant

GAMMA_EVENTS_URL = "https://gamma-api.polymarket.com/events"
KALSHI_EVENTS_URL = "https://api.elections.kalshi.com/trade-api/v2/events"
POLYMARKET_TIMEOUT_SECONDS = 8
_KALSHI_ALLOWED_CATS = {"politics", "elections", "economics", "world", "financials", "climate and weather"}
_KALSHI_RELEVANCE_KWS = (
    "war", "strike", "iran", "hormuz", "ukraine", "russia", "china", "taiwan",
    "korea", "israel", "gaza", "red sea", "houthi", "nato", "tariff", "sanction",
    "export control", "fed ", "federal reserve", "rate ", "shutdown", "recession",
    "inflation", "oil", "crude", "opec", "congress", "president", "ceasefire",
    "military", "nuclear", "conflict", "election", "treaty",
)
POLYMARKET_SNAPSHOT_KEY = "polymarket_markets"
POLYMARKET_HISTORY_KEY = "polymarket_odds_history"
ODDS_HISTORY_WINDOW_MINUTES = 75
ODDS_HISTORY_MIN_SPACING_SECONDS = 120
ODDS_HISTORY_MAX_POINTS = 24
DEGRADED_TTL_SECONDS = 60
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

_POLYMARKET_LOCK = threading.Lock()
_POLYMARKET_CACHE: Dict[str, Any] = {"ts": None, "data": None, "degraded": False}


def invalidate_polymarket_cache() -> None:
    with _POLYMARKET_LOCK:
        _POLYMARKET_CACHE.update({"ts": None, "data": None, "degraded": False})


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None or val == "":
        return default
    try:
        num = float(val)
        return num
    except (TypeError, ValueError):
        return default


def _load_polymarket_snapshot(conn: Optional[sqlite3.Connection]) -> Optional[Tuple[datetime, List[Dict[str, Any]]]]:
    if conn is None:
        return None
    try:
        row = conn.execute(
            "SELECT payload_json, updated_at FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (POLYMARKET_SNAPSHOT_KEY,),
        ).fetchone()
        if not row:
            return None
        ts = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        data = json.loads(row["payload_json"])
        if isinstance(data, list):
            return ts, data
        return None
    except Exception:
        return None


def _save_polymarket_snapshot(conn: Optional[sqlite3.Connection], data: List[Dict[str, Any]], ts: datetime) -> None:
    if conn is None:
        return
    try:
        conn.execute(
            """
            INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (POLYMARKET_SNAPSHOT_KEY, json.dumps(data), ts.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


def _load_odds_history(conn: Optional[sqlite3.Connection]) -> List[Dict[str, Any]]:
    if conn is None:
        return []
    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (POLYMARKET_HISTORY_KEY,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return []
        data = json.loads(row["payload_json"])
        return [e for e in data if isinstance(e, dict) and e.get("ts") and isinstance(e.get("probs"), dict)] if isinstance(data, list) else []
    except Exception:
        return []


def _record_odds_history_snapshot(
    conn: Optional[sqlite3.Connection],
    markets: List[Dict[str, Any]],
    now: datetime,
) -> None:
    if conn is None or not markets:
        return
    try:
        history = _load_odds_history(conn)
        if history:
            last_raw = str(history[-1].get("ts") or "")
            try:
                last_dt = datetime.fromisoformat(last_raw.replace("Z", "+00:00"))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                if (now - last_dt).total_seconds() < ODDS_HISTORY_MIN_SPACING_SECONDS:
                    return
            except Exception:
                pass

        probs = {
            str(m["id"]): float(m["yes_prob"])
            for m in markets
            if m.get("id") and m.get("yes_prob") is not None
        }
        if not probs:
            return
        history.append({"ts": now.isoformat(), "probs": probs})

        cutoff = now - timedelta(minutes=ODDS_HISTORY_WINDOW_MINUTES)
        pruned: List[Dict[str, Any]] = []
        for entry in history:
            try:
                dt = datetime.fromisoformat(str(entry["ts"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    pruned.append(entry)
            except Exception:
                continue
        if len(pruned) > ODDS_HISTORY_MAX_POINTS:
            pruned = pruned[-ODDS_HISTORY_MAX_POINTS:]

        conn.execute(
            """
            INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload_json = excluded.payload_json,
                updated_at = excluded.updated_at
            """,
            (POLYMARKET_HISTORY_KEY, json.dumps(pruned), now.isoformat()),
        )
        conn.commit()
    except Exception:
        pass


def detect_rapid_odds_shocks(
    conn: sqlite3.Connection,
    *,
    min_delta_pts: float = 10.0,
    min_volume_24h: float = 10000.0,
    window_minutes: int = 60,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Detect sudden geopolitical Polymarket/Kalshi probability moves inside a rolling window."""
    snap = _load_polymarket_snapshot(conn)
    if snap is None or not snap[1]:
        return []
    markets = snap[1]
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now - timedelta(minutes=max(1, int(window_minutes)))

    recent_history: List[Tuple[datetime, Dict[str, Any]]] = []
    for entry in _load_odds_history(conn):
        try:
            dt = datetime.fromisoformat(str(entry["ts"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff and dt <= now:
                recent_history.append((dt, entry["probs"]))
        except Exception:
            continue

    shocks: List[Dict[str, Any]] = []
    for m in markets:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or "").strip()
        if not mid:
            continue
        vol = _safe_float(m.get("volume_24h"), 0.0) or 0.0
        if vol < min_volume_24h:
            continue
        cur_prob = _safe_float(m.get("yes_prob"))
        if cur_prob is None:
            continue
        theater = str(m.get("theater") or "global")
        blob = f"{m.get('title') or ''} {m.get('question') or ''}".strip()
        if theater == "global" and not is_conflict_relevant(blob):
            continue

        best_delta: Optional[float] = None
        best_prev: Optional[float] = None
        best_elapsed: Optional[int] = None
        for dt, probs in recent_history:
            old_prob = _safe_float(probs.get(mid))
            if old_prob is None:
                continue
            delta = round(cur_prob - old_prob, 1)
            if abs(delta) >= min_delta_pts:
                if best_delta is None or abs(delta) > abs(best_delta):
                    best_delta = delta
                    best_prev = round(old_prob, 1)
                    best_elapsed = max(1, int(round((now - dt).total_seconds() / 60.0)))

        # Cold-start fallback before >= 2 snapshots exist inside the rolling window
        if best_delta is None and len(recent_history) < 2:
            chg_24 = _safe_float(m.get("change_24h_pts"))
            if chg_24 is not None and abs(chg_24) >= max(20.0, min_delta_pts * 2.0):
                best_delta = round(chg_24, 1)
                best_prev = round(max(0.0, min(100.0, cur_prob - chg_24)), 1)
                best_elapsed = None

        if best_delta is None or best_prev is None:
            continue

        # Ignore negative expiry-decay drops within final 48h before market resolution
        if best_delta < 0:
            raw_end = str(m.get("end_date") or "").strip()
            if raw_end:
                try:
                    end_txt = raw_end[:-1] + "+00:00" if raw_end.endswith("Z") else raw_end
                    if len(end_txt) == 10 and end_txt[4] == "-":
                        end_dt = datetime.fromisoformat(end_txt).replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
                    else:
                        end_dt = datetime.fromisoformat(end_txt)
                        if end_dt.tzinfo is None:
                            end_dt = end_dt.replace(tzinfo=timezone.utc)
                    if (end_dt - now).total_seconds() <= 48 * 3600:
                        continue
                except Exception:
                    pass

        shocks.append({
            "market_id": mid,
            "title": str(m.get("title") or m.get("question") or "Market"),
            "question": str(m.get("question") or ""),
            "theater": theater,
            "source": str(m.get("source") or "Polymarket"),
            "yes_prob": round(cur_prob, 1),
            "prev_prob": best_prev,
            "delta_pts": best_delta,
            "elapsed_min": best_elapsed,
            "volume_24h": round(vol, 2),
            "url": str(m.get("url") or ""),
            "severity": "critical" if abs(best_delta) >= 20.0 else "high",
        })

    shocks.sort(key=lambda s: (-abs(float(s["delta_pts"])), -float(s["volume_24h"])))
    return shocks


def get_polymarket_updated_at(conn: Optional[sqlite3.Connection]) -> Optional[str]:
    with _POLYMARKET_LOCK:
        ts = _POLYMARKET_CACHE.get("ts")
    if ts is not None:
        return ts.isoformat()
    snap = _load_polymarket_snapshot(conn)
    return snap[0].isoformat() if snap is not None else None


def _extract_event_market(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    raw_markets = [m for m in (event.get("markets") or []) if isinstance(m, dict)]
    if not raw_markets:
        return None

    candidates: List[Tuple[Dict[str, Any], float, int, float, float, float]] = []
    for m in raw_markets:
        if m.get("closed"):
            continue
        if m.get("active") is False:
            continue
        prices = _parse_json_list(m.get("outcomePrices"))
        if not prices:
            continue
        outcomes = [str(o).strip().lower() for o in _parse_json_list(m.get("outcomes"))]
        yes_idx = outcomes.index("yes") if "yes" in outcomes else 0
        if yes_idx >= len(prices):
            yes_idx = 0
        p_yes = _safe_float(prices[yes_idx])
        if p_yes is None or not (0.0 <= p_yes <= 1.0):
            continue

        vol_24h = _safe_float(m.get("volume24hr"), _safe_float(event.get("volume24hr"), 0.0)) or 0.0
        tot_vol = _safe_float(m.get("volumeNum"), _safe_float(m.get("volume"), _safe_float(event.get("volume"), 0.0))) or 0.0
        liq = _safe_float(m.get("liquidityNum"), _safe_float(m.get("liquidity"), _safe_float(event.get("liquidity"), 0.0))) or 0.0
        candidates.append((m, p_yes, yes_idx, vol_24h, tot_vol, liq))

    if not candidates:
        return None

    non_extreme = [c for c in candidates if 0.01 < c[1] < 0.99]
    pool = non_extreme if non_extreme else candidates
    pool.sort(key=lambda c: (c[3], c[4], c[5]), reverse=True)
    m, p_yes, yes_idx, vol_24h, tot_vol, liq = pool[0]

    yes_prob = round(max(0.0, min(100.0, p_yes * 100.0)), 1)
    raw_chg = _safe_float(m.get("oneDayPriceChange"))
    change_24h_pts: Optional[float] = None
    if raw_chg is not None:
        if yes_idx == 1:
            raw_chg = -raw_chg
        change_24h_pts = round(raw_chg * 100.0, 1)

    event_id = str(event.get("id") or m.get("id") or "")
    event_title = str(event.get("title") or m.get("question") or "Polymarket Contract").strip()
    question = str(m.get("question") or event_title).strip()
    group_label = str(m.get("groupItemTitle") or "").strip()
    outcome_label = (
        group_label
        if len(raw_markets) > 1 and group_label and group_label.lower() != event_title.lower()
        else None
    )

    slug = str(event.get("slug") or m.get("slug") or "").strip()
    url = f"https://polymarket.com/event/{slug}" if slug else "https://polymarket.com"
    text_blob = f"{event_title} {question} {event.get('description') or ''}".strip()
    theater = classify_theater(text_blob, default_theater="global")

    return {
        "id": str(m.get("id") or event_id),
        "event_id": event_id,
        "slug": slug,
        "title": event_title,
        "question": question,
        "outcome_label": outcome_label,
        "theater": theater,
        "yes_prob": yes_prob,
        "change_24h_pts": change_24h_pts,
        "volume_24h": round(vol_24h, 2),
        "total_volume": round(tot_vol, 2),
        "liquidity": round(liq, 2),
        "end_date": str(m.get("endDate") or event.get("endDate") or "") or None,
        "url": url,
        "source": "Polymarket",
    }


def _fetch_gamma_events(tag_slug: str, limit: int = 60) -> Tuple[List[Dict[str, Any]], bool]:
    try:
        resp = requests.get(
            GAMMA_EVENTS_URL,
            params={
                "tag_slug": tag_slug,
                "active": "true",
                "closed": "false",
                "limit": limit,
                "order": "volume24hr",
                "ascending": "false",
            },
            headers=_HEADERS,
            timeout=POLYMARKET_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return [], True
        payload = resp.json()
        return (payload if isinstance(payload, list) else []), False
    except Exception:
        return [], True


def _fetch_kalshi_markets(limit: int = 60) -> Tuple[List[Dict[str, Any]], bool]:
    """Fetch open macro/geopolitical/policy contracts from Kalshi public Events v2 API."""
    try:
        resp = requests.get(
            KALSHI_EVENTS_URL,
            params={"status": "open", "limit": limit, "with_nested_markets": "true"},
            headers=_HEADERS,
            timeout=10,
        )
        if resp.status_code != 200:
            return [], True
        raw = resp.json()
        events = raw.get("events") if isinstance(raw, dict) else None
        if not isinstance(events, list):
            return [], False

        out: List[Dict[str, Any]] = []
        for ev in events:
            if not isinstance(ev, dict):
                continue
            cat = str(ev.get("category") or "").strip().lower()
            if cat and cat not in _KALSHI_ALLOWED_CATS:
                continue
            ev_title = str(ev.get("title") or "").strip()
            ev_ticker = str(ev.get("event_ticker") or "").strip()
            if not ev_title or not ev_ticker:
                continue
            blob = f"{ev_title} {ev.get('sub_title') or ''}".lower()
            if not any(kw in blob for kw in _KALSHI_RELEVANCE_KWS):
                continue

            raw_markets = [m for m in (ev.get("markets") or []) if isinstance(m, dict)]
            best: Optional[Tuple[Dict[str, Any], float, float, float, float]] = None
            for m in raw_markets:
                if m.get("result"):
                    continue
                p_yes = _safe_float(m.get("last_price_dollars"))
                if p_yes is None:
                    yb = _safe_float(m.get("yes_bid_dollars"))
                    ya = _safe_float(m.get("yes_ask_dollars"))
                    if yb is not None and ya is not None:
                        p_yes = (yb + ya) / 2.0
                if p_yes is None or not (0.0 <= p_yes <= 1.0):
                    continue
                vol24 = _safe_float(m.get("volume_24h_fp"), 0.0) or 0.0
                tot_vol = _safe_float(m.get("volume_fp"), 0.0) or 0.0
                oi = _safe_float(m.get("open_interest_fp"), 0.0) or 0.0
                if best is None or (vol24, tot_vol, oi) > (best[2], best[3], best[4]):
                    best = (m, p_yes, vol24, tot_vol, oi)

            if best is None:
                continue
            m, p_yes, vol24, tot_vol, oi = best
            prev_p = _safe_float(m.get("previous_price_dollars"))
            chg_pts = round((p_yes - prev_p) * 100.0, 1) if prev_p is not None else None
            default_th = "us_domestic" if cat in ("elections", "politics", "economics", "financials") else "global"
            th = classify_theater(f"{ev_title} {m.get('title') or ''}", default_theater=default_th)
            m_title = str(m.get("title") or ev_title).strip()
            outcome_label = str(m.get("yes_sub_title") or "").strip() or None
            out.append(
                {
                    "id": f"kalshi_{m.get('ticker') or ev_ticker}",
                    "event_id": ev_ticker,
                    "slug": ev_ticker.lower(),
                    "title": ev_title,
                    "question": m_title,
                    "outcome_label": outcome_label,
                    "theater": th,
                    "yes_prob": round(max(0.0, min(100.0, p_yes * 100.0)), 1),
                    "change_24h_pts": chg_pts,
                    "volume_24h": round(vol24, 2),
                    "total_volume": round(tot_vol, 2),
                    "liquidity": round(oi, 2),
                    "end_date": str(m.get("close_time") or "") or None,
                    "url": f"https://kalshi.com/markets/{ev_ticker.lower()}",
                    "source": "Kalshi",
                }
            )
        return out[:20], False
    except Exception:
        return [], True


def fetch_polymarket_markets(
    conn: sqlite3.Connection,
    theater: str = "all",
    force: bool = False,
) -> Tuple[List[Dict[str, Any]], str, bool]:
    now = datetime.now(timezone.utc)
    base_markets: Optional[List[Dict[str, Any]]] = None
    stale_markets: Optional[List[Dict[str, Any]]] = None
    cache_ts: Optional[datetime] = None
    degraded = False

    with _POLYMARKET_LOCK:
        if _POLYMARKET_CACHE["data"] is not None and _POLYMARKET_CACHE["ts"] is not None:
            stale_markets = [dict(x) for x in _POLYMARKET_CACHE["data"]] or None
            has_items = bool(_POLYMARKET_CACHE["data"])
            if not force and (has_items or (now - _POLYMARKET_CACHE["ts"]).total_seconds() < DEGRADED_TTL_SECONDS):
                base_markets = [dict(x) for x in _POLYMARKET_CACHE["data"]]
                cache_ts = _POLYMARKET_CACHE["ts"]
                degraded = bool(_POLYMARKET_CACHE["degraded"])

    if base_markets is None and not force:
        snap = _load_polymarket_snapshot(conn)
        if snap is not None:
            snap_ts, snap_data = snap
            if snap_data:
                base_markets = [dict(x) for x in snap_data]
                cache_ts = snap_ts
                with _POLYMARKET_LOCK:
                    _POLYMARKET_CACHE.update({"ts": snap_ts, "data": snap_data, "degraded": False})

    if base_markets is None:
        if stale_markets is None:
            snap = _load_polymarket_snapshot(conn)
            if snap is not None and snap[1]:
                stale_markets = list(snap[1])

        raw_events, degraded = _fetch_gamma_events("geopolitics", limit=60)
        if not degraded and not raw_events:
            raw_events, degraded = _fetch_gamma_events("world", limit=60)
        kalshi_items, _ = _fetch_kalshi_markets(limit=60)

        parsed: List[Dict[str, Any]] = []
        seen_events: set[str] = set()
        for ev in raw_events:
            if not isinstance(ev, dict):
                continue
            item = _extract_event_market(ev)
            if item is None:
                continue
            key = item["event_id"] or item["id"]
            if key in seen_events:
                continue
            seen_events.add(key)
            parsed.append(item)

        significant = [m for m in parsed if m["total_volume"] >= 1000.0]
        if len(significant) >= 6:
            parsed = significant

        for k_item in kalshi_items:
            if k_item["id"] not in seen_events:
                seen_events.add(k_item["id"])
                parsed.append(k_item)

        parsed.sort(key=lambda m: (m["volume_24h"], m["total_volume"]), reverse=True)
        parsed = parsed[:55]

        if parsed and not degraded:
            _save_polymarket_snapshot(conn, parsed, now)
            _record_odds_history_snapshot(conn, parsed, now)
            cache_ts = now
        elif (degraded or not parsed) and stale_markets:
            parsed = list(stale_markets)
            degraded = True
            cache_ts = now
        else:
            cache_ts = now

        base_markets = parsed
        with _POLYMARKET_LOCK:
            _POLYMARKET_CACHE.update({"ts": now, "data": parsed, "degraded": degraded})

    filtered = base_markets
    if theater and theater not in ("all", "global"):
        filtered = [m for m in filtered if m.get("theater") == theater]

    return filtered, (cache_ts or now).isoformat(), degraded


def get_polymarket_payload(
    conn: sqlite3.Connection,
    theater: str = "all",
    limit: int = 24,
    force: bool = False,
) -> Dict[str, Any]:
    markets, updated_at, degraded = fetch_polymarket_markets(conn, theater=theater, force=force)
    movers = [m for m in markets if m.get("change_24h_pts") is not None]
    movers.sort(
        key=lambda m: (abs(float(m.get("change_24h_pts") or 0.0)), float(m.get("volume_24h") or 0.0)),
        reverse=True,
    )
    return {
        "markets": markets[:limit],
        "movers": movers[:8],
        "total": len(markets),
        "degraded": degraded,
        "updated_at": updated_at,
    }
