from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from .theaters import get_regional_theater_ids, get_theater_map

BASELINE_MIN_UPDATE_SECONDS = 3600
BASELINE_MIN_SAMPLES = 5
BASELINE_MIN_STD = 0.25
ANOMALY_Z_THRESHOLD = 1.5

_STREAM_SPECS: Dict[str, Tuple[str, float]] = {
    "rss_high_crit": ("RSS High/Crit", 4.0),
    "escalation": ("Escalation Score", 60.0),
    "mil_air": ("Mil Air", 5.0),
    "gps_jamming": ("GPS Jamming", 2.0),
    "ioda_outages": ("IODA Outages", 1.0),
    "hazards": ("Physical Hazards", 2.0),
    "acled_events": ("ACLED (4w)", 25.0),
    "polymarket_peak": ("Polymarket Peak", 45.0),
}

_PHYSICAL_STREAMS = {"mil_air", "gps_jamming", "ioda_outages", "hazards", "acled_events"}


def _parse_iso(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _load_snapshot_json(conn: sqlite3.Connection, cache_key: str) -> Any:
    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row or not row["payload_json"]:
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None


def _update_welford_baseline(
    conn: sqlite3.Connection,
    theater: str,
    stream_key: str,
    value: float,
    now: datetime,
    *,
    persist: bool = True,
) -> Tuple[int, float, float]:
    """Return (sample_count, mean, std) using Welford's online algorithm.

    Persists at most once per hour per (theater, stream_key) so frequent UI polls
    do not collapse variance or artificially normalize active spikes.
    """
    row = conn.execute(
        """
        SELECT sample_count, mean, m2, last_updated_at
        FROM sitroom_signal_baselines
        WHERE theater = ? AND stream_key = ?
        """,
        (theater, stream_key),
    ).fetchone()

    if row is None:
        if persist:
            conn.execute(
                """
                INSERT INTO sitroom_signal_baselines
                    (theater, stream_key, sample_count, mean, m2, last_value, last_updated_at)
                VALUES (?, ?, 1, ?, 0.0, ?, ?)
                """,
                (theater, stream_key, float(value), float(value), now.isoformat()),
            )
        return 1, float(value), 0.0

    count = int(row["sample_count"] or 0)
    mean = float(row["mean"] or 0.0)
    m2 = float(row["m2"] or 0.0)
    last_dt = _parse_iso(row["last_updated_at"])

    # Compute prior std before folding in the current observation so spikes aren't muted.
    prior_std = math.sqrt(m2 / max(1, count - 1)) if count > 1 else 0.0

    should_update = persist and (
        last_dt is None or (now - last_dt).total_seconds() >= BASELINE_MIN_UPDATE_SECONDS
    )
    if should_update:
        new_count = count + 1
        delta = float(value) - mean
        new_mean = mean + delta / new_count
        delta2 = float(value) - new_mean
        new_m2 = m2 + delta * delta2
        conn.execute(
            """
            UPDATE sitroom_signal_baselines
            SET sample_count = ?, mean = ?, m2 = ?, last_value = ?, last_updated_at = ?
            WHERE theater = ? AND stream_key = ?
            """,
            (new_count, new_mean, new_m2, float(value), now.isoformat(), theater, stream_key),
        )
        return count, mean, prior_std

    return count, mean, prior_std


def _collect_cached_stream_values(
    conn: sqlite3.Connection,
    regional_ids: List[str],
) -> Dict[str, Dict[str, float]]:
    matrix: Dict[str, Dict[str, float]] = {
        tid: {k: 0.0 for k in _STREAM_SPECS} for tid in regional_ids
    }

    # 1. RSS High/Crit dispatches
    rss_raw = _load_snapshot_json(conn, "rss_articles")
    rss_list: List[Dict[str, Any]] = []
    if isinstance(rss_raw, list):
        rss_list = rss_raw
    elif isinstance(rss_raw, dict):
        rss_list = list(rss_raw.get("articles") or [])
    for art in rss_list:
        if not isinstance(art, dict):
            continue
        th = str(art.get("theater") or "")
        sev = str(art.get("severity") or "").lower()
        if th in matrix and sev in ("high", "critical"):
            matrix[th]["rss_high_crit"] += 1.0

    # 2. Latest escalation score per theater from sitroom_daily_metrics
    try:
        rows = conn.execute(
            """
            SELECT m.theater, m.escalation_score
            FROM sitroom_daily_metrics m
            INNER JOIN (
                SELECT theater, MAX(metric_date) AS max_dt
                FROM sitroom_daily_metrics
                GROUP BY theater
            ) latest ON m.theater = latest.theater AND m.metric_date = latest.max_dt
            """
        ).fetchall()
        for r in rows:
            th = str(r["theater"] or "")
            if th in matrix:
                matrix[th]["escalation"] = float(r["escalation_score"] or 0.0)
    except Exception:
        pass

    # 3 & 4. Mil-Air & GPS Jamming from cached telemetry:mil_air
    mil_raw = _load_snapshot_json(conn, "telemetry:mil_air")
    if isinstance(mil_raw, dict):
        for ac in mil_raw.get("aircraft") or []:
            if not isinstance(ac, dict) or ac.get("on_ground"):
                continue
            th = str(ac.get("theater") or "")
            if th in matrix:
                matrix[th]["mil_air"] += 1.0
                if ac.get("gps_degraded"):
                    matrix[th]["gps_jamming"] += 1.0

    # 5. IODA Internet Outages
    out_raw = _load_snapshot_json(conn, "telemetry:outages")
    if isinstance(out_raw, dict):
        for al in out_raw.get("alerts") or []:
            if not isinstance(al, dict):
                continue
            th = str(al.get("theater") or "")
            if th in matrix:
                matrix[th]["ioda_outages"] += 1.0

    # 6. Physical Hazards
    haz_raw = _load_snapshot_json(conn, "telemetry:hazards")
    if isinstance(haz_raw, dict):
        for hz in haz_raw.get("hazards") or []:
            if not isinstance(hz, dict):
                continue
            th = str(hz.get("theater") or "")
            if th in matrix:
                matrix[th]["hazards"] += 1.0

    # 7. ACLED 4-week totals from sitroom_acled_weekly
    try:
        rows = conn.execute(
            """
            SELECT theater, SUM(events) AS total_ev
            FROM sitroom_acled_weekly
            WHERE week >= (
                SELECT COALESCE(date(MAX(week), '-28 days'), '1970-01-01') FROM sitroom_acled_weekly
            )
            GROUP BY theater
            """
        ).fetchall()
        for r in rows:
            th = str(r["theater"] or "")
            if th in matrix:
                matrix[th]["acled_events"] = float(r["total_ev"] or 0.0)
    except Exception:
        pass

    # 8. Polymarket peak probability per theater
    pm_raw = _load_snapshot_json(conn, "polymarket")
    pm_list: List[Dict[str, Any]] = []
    if isinstance(pm_raw, dict):
        pm_list = list(pm_raw.get("markets") or [])
    elif isinstance(pm_raw, list):
        pm_list = pm_raw
    for mk in pm_list:
        if not isinstance(mk, dict):
            continue
        th = str(mk.get("theater") or "")
        prob = mk.get("yes_prob")
        if th in matrix and prob is not None:
            try:
                p_val = float(prob)
                if p_val > matrix[th]["polymarket_peak"]:
                    matrix[th]["polymarket_peak"] = p_val
            except Exception:
                pass

    return matrix


def _format_signal_detail(stream: str, current: float, z_score: Optional[float], is_cold: bool) -> str:
    val_str = f"{current:.0f}%" if stream == "polymarket_peak" else f"{current:.0f}"
    if not is_cold and z_score is not None:
        return f"{val_str} ({z_score:+.1f}σ)"
    return f"{val_str} (baseline building)"


def compute_convergence_alerts(
    conn: sqlite3.Connection,
    theater: str = "global",
    *,
    update_baselines: bool = True,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    theater_map = get_theater_map(conn)
    all_regional = get_regional_theater_ids(conn)
    target_ids = (
        [theater]
        if (theater and theater not in ("global", "all") and theater in theater_map)
        else list(all_regional)
    )

    matrix = _collect_cached_stream_values(conn, all_regional)
    alerts: List[Dict[str, Any]] = []
    streams_evaluated = 0

    for tid in all_regional:
        row_vals = matrix.get(tid) or {}
        anomalous: List[Dict[str, Any]] = []
        for stream_key, (label, cold_threshold) in _STREAM_SPECS.items():
            cur_val = float(row_vals.get(stream_key) or 0.0)
            count, mean, std = _update_welford_baseline(
                conn, tid, stream_key, cur_val, now, persist=update_baselines
            )
            streams_evaluated += 1
            is_cold = count < BASELINE_MIN_SAMPLES or std < BASELINE_MIN_STD
            z_score: Optional[float] = None
            is_anom = False
            if not is_cold:
                z_score = round((cur_val - mean) / std, 2)
                floor_min = min(cold_threshold, max(1.0, cold_threshold * 0.5))
                if cur_val >= floor_min and z_score >= ANOMALY_Z_THRESHOLD:
                    is_anom = True
            else:
                if cur_val >= cold_threshold:
                    is_anom = True

            if is_anom:
                anomalous.append(
                    {
                        "stream": stream_key,
                        "label": label,
                        "current": round(cur_val, 1),
                        "baseline_mean": round(mean, 2),
                        "baseline_samples": count,
                        "z_score": z_score,
                        "is_cold_start": is_cold,
                        "detail": _format_signal_detail(stream_key, cur_val, z_score, is_cold),
                    }
                )

        if tid not in target_ids:
            continue
        if len(anomalous) >= 2:
            anomalous.sort(key=lambda s: (-(s["z_score"] or 1.6), -s["current"]))
            max_z = max((s["z_score"] or 0.0) for s in anomalous)
            stream_set = {s["stream"] for s in anomalous}
            has_esc_plus_phys = "escalation" in stream_set and bool(stream_set & _PHYSICAL_STREAMS)
            if len(anomalous) >= 4 or (len(anomalous) >= 3 and max_z >= 2.8):
                level = "CRITICAL"
            elif len(anomalous) >= 3 or has_esc_plus_phys:
                level = "HIGH"
            else:
                level = "ELEVATED"

            score = min(100, int(len(anomalous) * 20 + max_z * 8 + (12 if has_esc_plus_phys else 0)))
            th_name = str((theater_map.get(tid) or {}).get("name") or tid)
            labels_str = ", ".join(s["label"] for s in anomalous[:4])
            headline = f"{th_name}: {len(anomalous)} converging streams ({labels_str})"
            alerts.append(
                {
                    "theater": tid,
                    "theater_name": th_name,
                    "level": level,
                    "stream_count": len(anomalous),
                    "score": score,
                    "headline": headline,
                    "signals": anomalous,
                    "detected_at": now.isoformat(),
                }
            )

    if update_baselines:
        conn.commit()

    alerts.sort(key=lambda a: ({"CRITICAL": 0, "HIGH": 1, "ELEVATED": 2}.get(a["level"], 9), -a["score"]))
    baselines_tracked = int(
        conn.execute("SELECT COUNT(*) FROM sitroom_signal_baselines").fetchone()[0]
    )
    return {
        "alerts": alerts,
        "baselines_tracked": baselines_tracked,
        "streams_evaluated": streams_evaluated,
        "updated_at": now.isoformat(),
    }
