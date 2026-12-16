from datetime import datetime, timedelta, timezone
import re
import sqlite3
from typing import Any, Dict, List, Optional

from .theaters import THEATER_BY_ID, get_theater_map

_SEVERITY_RANK = {
    "moderate": 1,
    "elevated": 2,
    "high": 3,
    "critical": 4,
}


def list_watch_rules(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, keyword, theater, min_severity, enabled, created_at FROM sitroom_watch_rules ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": int(r["id"]),
            "keyword": r["keyword"],
            "theater": r["theater"],
            "min_severity": r["min_severity"],
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def add_watch_rule(
    conn: sqlite3.Connection,
    keyword: str,
    theater: str = "all",
    min_severity: str = "high",
) -> Dict[str, Any]:
    kw = (keyword or "").strip()
    if len(kw) < 2:
        raise ValueError("Watch keyword must be at least 2 characters.")
    theater_map = get_theater_map(conn)
    clean_th = theater if (theater == "all" or theater in theater_map) else "all"
    clean_sev = min_severity.lower() if min_severity.lower() in _SEVERITY_RANK else "high"
    now = datetime.now(timezone.utc).isoformat()
    try:
        cur = conn.execute(
            """
            INSERT INTO sitroom_watch_rules (keyword, theater, min_severity, enabled, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (kw, clean_th, clean_sev, now),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValueError(f"Watch rule for '{kw}' already exists.") from exc

    row = conn.execute("SELECT * FROM sitroom_watch_rules WHERE id = ?", (cur.lastrowid,)).fetchone()
    return {
        "id": int(row["id"]),
        "keyword": row["keyword"],
        "theater": row["theater"],
        "min_severity": row["min_severity"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
    }


def toggle_watch_rule(conn: sqlite3.Connection, rule_id: int, enabled: bool) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM sitroom_watch_rules WHERE id = ?", (rule_id,)).fetchone()
    if not row:
        return None
    conn.execute("UPDATE sitroom_watch_rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id))
    conn.commit()
    updated = conn.execute("SELECT * FROM sitroom_watch_rules WHERE id = ?", (rule_id,)).fetchone()
    return {
        "id": int(updated["id"]),
        "keyword": updated["keyword"],
        "theater": updated["theater"],
        "min_severity": updated["min_severity"],
        "enabled": bool(updated["enabled"]),
        "created_at": updated["created_at"],
    }


def delete_watch_rule(conn: sqlite3.Connection, rule_id: int) -> bool:
    cur = conn.execute("DELETE FROM sitroom_watch_rules WHERE id = ?", (rule_id,))
    conn.commit()
    return cur.rowcount > 0


def evaluate_watch_alerts(conn: sqlite3.Connection, articles: List[Dict[str, Any]]) -> Dict[str, Any]:
    rules = list_watch_rules(conn)
    enabled_rules = [r for r in rules if r["enabled"]]
    matches: List[Dict[str, Any]] = []
    seen_pairs: set[str] = set()

    for rule in enabled_rules:
        kw = rule["keyword"].strip()
        if not kw:
            continue
        pat = re.compile(re.escape(kw), re.IGNORECASE)
        min_rank = _SEVERITY_RANK.get(rule["min_severity"].lower(), 1)

        for art in articles:
            if rule["theater"] not in ("all", "global") and art.get("theater") != rule["theater"]:
                continue
            art_rank = _SEVERITY_RANK.get(str(art.get("severity") or "moderate").lower(), 1)
            if art_rank < min_rank:
                continue
            hay = f"{art.get('title') or ''} {art.get('summary') or ''} {art.get('location_name') or ''}"
            if not pat.search(hay):
                continue
            dedupe_key = f"{rule['id']}::{art['id']}"
            if dedupe_key in seen_pairs:
                continue
            seen_pairs.add(dedupe_key)
            matches.append({
                "rule_id": rule["id"],
                "keyword": rule["keyword"],
                "article_id": art["id"],
                "title": art["title"],
                "link": art["link"],
                "publisher": art["publisher"],
                "theater": art["theater"],
                "severity": art["severity"],
                "location_name": art.get("location_name"),
                "published_at": art.get("published_at"),
            })

    matches.sort(
        key=lambda m: (_SEVERITY_RANK.get(m["severity"].lower(), 1), m.get("published_at") or ""),
        reverse=True,
    )
    return {
        "rules": rules,
        "matches": matches[:50],
        "total_matches": len(matches),
    }


def record_daily_theater_metrics(conn: sqlite3.Connection, articles: List[Dict[str, Any]]) -> None:
    """Persist per-day article & severity counts in SQLite for multi-day escalation trends."""
    if not articles:
        return
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    today_str = now.date().isoformat()

    buckets: Dict[tuple[str, str], Dict[str, Any]] = {}
    for art in articles:
        pub = art.get("published_at")
        day_str = str(pub)[:10] if (pub and len(str(pub)) >= 10) else today_str
        th = art.get("theater") or "global"
        sev_score = float(art.get("severity_score") or 40)
        is_hc = 1 if str(art.get("severity") or "").lower() in ("high", "critical") else 0

        for target_th in {th, "global"}:
            b = buckets.setdefault(
                (day_str, target_th),
                {"cnt": 0, "hc": 0, "sev_sum": 0.0},
            )
            b["cnt"] += 1
            b["hc"] += is_hc
            b["sev_sum"] += sev_score

    for (day_str, target_th), b in buckets.items():
        cnt = b["cnt"]
        hc = b["hc"]
        avg_sev = round(b["sev_sum"] / cnt, 2) if cnt > 0 else 0.0
        esc_score = int(round(max(12.0, min(100.0, min(45.0, cnt * 2.5) + (hc / max(1, cnt)) * 40.0 + max(0.0, avg_sev - 40.0) * 0.4))))
        conn.execute(
            """
            INSERT INTO sitroom_daily_metrics (
                metric_date, theater, article_count, high_crit_count, avg_severity, escalation_score, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(metric_date, theater) DO UPDATE SET
                article_count = MAX(article_count, excluded.article_count),
                high_crit_count = MAX(high_crit_count, excluded.high_crit_count),
                avg_severity = MAX(avg_severity, excluded.avg_severity),
                escalation_score = MAX(escalation_score, excluded.escalation_score),
                updated_at = excluded.updated_at
            """,
            (day_str, target_th, cnt, hc, avg_sev, esc_score, now_iso),
        )
    conn.commit()


def get_local_daily_timeline(
    conn: Optional[sqlite3.Connection],
    theater_id: str,
    days: int = 14,
) -> List[Dict[str, Any]]:
    if conn is None:
        return []
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=max(1, days - 1))).isoformat()
    try:
        rows = conn.execute(
            """
            SELECT metric_date, article_count
            FROM sitroom_daily_metrics
            WHERE theater = ? AND metric_date >= ?
            ORDER BY metric_date ASC
            """,
            (theater_id, cutoff),
        ).fetchall()
        return [
            {"date": r["metric_date"], "volume": int(r["article_count"]), "avg_tone": None}
            for r in rows
        ]
    except Exception:
        return []
