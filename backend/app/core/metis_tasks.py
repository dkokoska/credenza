from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
import sqlite3
import sys
from typing import Any, Dict, List, Optional


def _mdb():
    mod = sys.modules.get("app.core.metis_db")
    if mod is None:
        from . import metis_db as mod  # type: ignore[no-redef]
    return mod


def _parse_clock_fragment(text: Optional[str], default_hour: int = 9, default_min: int = 0) -> tuple[int, int]:
    """Parse time-of-day fragments like '5pm', '9:30 am', '14:00', 'noon', 'evening'."""
    t = (text or "").strip().lower()
    if not t:
        return default_hour, default_min
    t = _mdb()._re.sub(r"^(?:at|around|by)\s+", "", t).strip()
    if t in ("noon", "12pm", "12:00pm"):
        return 12, 0
    if t in ("midnight", "12am", "12:00am"):
        return 0, 0
    if t in ("morning", "this morning"):
        return 9, 0
    if t in ("afternoon", "this afternoon"):
        return 14, 0
    if t in ("evening", "tonight", "this evening"):
        return 19, 0
    m = _mdb()._re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", t)
    if not m:
        raise ValueError(f"Unrecognized time expression: {text}")
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower()
    if minute < 0 or minute > 59:
        raise ValueError(f"Invalid minute in time expression: {text}")
    if ampm:
        if hour < 1 or hour > 12:
            raise ValueError(f"Invalid 12h hour in time expression: {text}")
        if ampm == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    elif hour < 0 or hour > 23:
        raise ValueError(f"Invalid 24h hour in time expression: {text}")
    return hour, minute


def parse_natural_due_at(
    raw: Optional[str],
    now_utc: Optional[datetime] = None,
) -> Optional[str]:
    """Parse ISO or natural-language due date/time into a canonical UTC ISO string.

    Naive dates/times default to America/New_York (ET) so reminders match
    Metis quiet hours and market-hours expectations.
    """
    text = str(raw or "").strip()
    if not text or text.lower() in ("none", "null", "clear", "no due date"):
        return None

    now = _mdb()._ensure_utc(now_utc)
    et_tz = _mdb()._et_zone()
    now_et = now.astimezone(et_tz)

    # 1. Exact ISO date or datetime
    if _mdb()._re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        y, mo, d = map(int, text.split("-"))
        target_et = datetime(y, mo, d, 9, 0, tzinfo=et_tz)
        return _mdb()._to_utc_iso(target_et)
    if _mdb()._re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", text):
        dt = _mdb()._parse_iso_dt(text)
        if dt is not None:
            return _mdb()._to_utc_iso(dt)

    norm = _mdb()._re.sub(r"\s+", " ", text.lower().strip()).rstrip(".!?")
    norm = _mdb()._re.sub(r"\b(?:et|est|edt)\b$", "", norm).strip()

    # 2. Relative offsets: "in 2 hours", "15m", "in 3 days", "in half an hour"
    if norm in ("in half an hour", "half an hour", "in 30 mins"):
        return _mdb()._to_utc_iso(now + timedelta(minutes=30))
    if norm in ("in an hour", "an hour", "in 1 hour"):
        return _mdb()._to_utc_iso(now + timedelta(hours=1))
    m_rel = _mdb()._re.match(
        r"^(?:in\s+)?(\d+)\s*(m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks)$",
        norm,
    )
    if m_rel:
        val = int(m_rel.group(1))
        unit = m_rel.group(2)[0]
        if unit == "m":
            return _mdb()._to_utc_iso(now + timedelta(minutes=val))
        if unit == "h":
            return _mdb()._to_utc_iso(now + timedelta(hours=val))
        if unit == "d":
            return _mdb()._to_utc_iso(now + timedelta(days=val))
        return _mdb()._to_utc_iso(now + timedelta(weeks=val))

    # 3. Tonight / this morning / this afternoon / this evening
    if norm in ("tonight", "this evening"):
        target_et = now_et.replace(hour=19, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _mdb()._to_utc_iso(target_et)
    if norm == "this morning":
        target_et = now_et.replace(hour=9, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _mdb()._to_utc_iso(target_et)
    if norm == "this afternoon":
        target_et = now_et.replace(hour=14, minute=0, second=0, microsecond=0)
        if target_et <= now_et:
            target_et += timedelta(days=1)
        return _mdb()._to_utc_iso(target_et)

    # 4. Today / Tomorrow / Tmrw / Weekend (+ optional time)
    if norm in ("weekend", "this weekend"):
        days_to_sat = (5 - now_et.weekday()) % 7
        target_date = now_et.date() + timedelta(days=days_to_sat)
        target_et = datetime(target_date.year, target_date.month, target_date.day, 10, 0, tzinfo=et_tz)
        if target_et <= now_et:
            target_et += timedelta(days=7)
        return _mdb()._to_utc_iso(target_et)

    m_day = _mdb()._re.match(r"^(today|tomorrow|tmrw)(?:\s+(.+))?$", norm)
    if m_day:
        day_kw = m_day.group(1)
        time_part = m_day.group(2)
        base_date = now_et.date() if day_kw == "today" else (now_et.date() + timedelta(days=1))
        hour, minute = _parse_clock_fragment(time_part, default_hour=9, default_min=0)
        target_et = datetime(base_date.year, base_date.month, base_date.day, hour, minute, tzinfo=et_tz)
        if day_kw == "today" and not time_part and target_et <= now_et:
            target_et = now_et.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return _mdb()._to_utc_iso(target_et)

    # 5. Weekday (+ optional 'next' and optional time): "Fri 3pm", "next monday at 9am"
    m_wk = _mdb()._re.match(r"^(?:(next|this)\s+)?([a-z]+)(?:\s+(.+))?$", norm)
    if m_wk and m_wk.group(2) in _mdb()._WEEKDAY_MAP:
        prefix = m_wk.group(1) or ""
        target_wd = _mdb()._WEEKDAY_MAP[m_wk.group(2)]
        hour, minute = _parse_clock_fragment(m_wk.group(3), default_hour=9, default_min=0)
        days_ahead = (target_wd - now_et.weekday()) % 7
        if prefix == "next":
            days_ahead = days_ahead + 7 if days_ahead == 0 else days_ahead
        elif days_ahead == 0:
            candidate_today = datetime(
                now_et.year, now_et.month, now_et.day, hour, minute, tzinfo=et_tz
            )
            if candidate_today <= now_et:
                days_ahead = 7
        target_date = now_et.date() + timedelta(days=days_ahead)
        target_et = datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=et_tz)
        return _mdb()._to_utc_iso(target_et)

    # 6. Month Day or M/D (+ optional time): "Dec 20 at 3pm", "12/20 5pm"
    m_md = _mdb()._re.match(r"^([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(.+))?$", norm)
    if m_md and m_md.group(1) in _mdb()._MONTH_MAP:
        mo = _mdb()._MONTH_MAP[m_md.group(1)]
        d = int(m_md.group(2))
        hour, minute = _parse_clock_fragment(m_md.group(3), default_hour=9, default_min=0)
        year = now_et.year
        target_et = datetime(year, mo, d, hour, minute, tzinfo=et_tz)
        if target_et <= now_et - timedelta(hours=12):
            target_et = datetime(year + 1, mo, d, hour, minute, tzinfo=et_tz)
        return _mdb()._to_utc_iso(target_et)

    m_slash = _mdb()._re.match(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?:\s+(.+))?$", norm)
    if m_slash:
        mo = int(m_slash.group(1))
        d = int(m_slash.group(2))
        yr_raw = m_slash.group(3)
        year = int(yr_raw) if yr_raw else now_et.year
        if year < 100:
            year += 2000
        hour, minute = _parse_clock_fragment(m_slash.group(4), default_hour=9, default_min=0)
        target_et = datetime(year, mo, d, hour, minute, tzinfo=et_tz)
        if not yr_raw and target_et <= now_et - timedelta(hours=12):
            target_et = datetime(year + 1, mo, d, hour, minute, tzinfo=et_tz)
        return _mdb()._to_utc_iso(target_et)

    # 7. Standalone clock time: "at 5pm", "5pm", "17:30", "noon"
    hour, minute = _parse_clock_fragment(norm, default_hour=9, default_min=0)
    target_et = datetime(now_et.year, now_et.month, now_et.day, hour, minute, tzinfo=et_tz)
    if target_et <= now_et:
        target_et += timedelta(days=1)
    return _mdb()._to_utc_iso(target_et)


def _try_parse_due_at(raw: Optional[str], now_utc: Optional[datetime] = None) -> Optional[str]:
    if not raw or not str(raw).strip():
        return None
    try:
        return parse_natural_due_at(raw, now_utc=now_utc)
    except ValueError:
        return None


def parse_quick_task_command(
    text: str,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Detect zero-LLM reminder/to-do quick-capture prefixes.

    Examples:
      new reminder - "add reminders to metis"
      reminder: check NVDA earnings tomorrow 9am
      todo: review portfolio concentration
      remind me to check SNDK in 2 hours
    """
    raw = str(text or "").strip()
    if not raw:
        return None

    m = _mdb()._re.match(
        r"^(?:new\s+reminder|reminder|new\s+to-?do|to-?do|new\s+task|task)\s*(?::|-+|—)\s*(.+)$",
        raw,
        flags=_mdb()._re.IGNORECASE | _mdb()._re.DOTALL,
    )
    if not m:
        m = _mdb()._re.match(
            r"^remind\s+me\s*(?:[:\-—]\s*|\s+to\s+)(.+)$",
            raw,
            flags=_mdb()._re.IGNORECASE | _mdb()._re.DOTALL,
        )
    if not m:
        return None

    body = m.group(1).strip()
    if not body:
        return None

    title = body
    due_at: Optional[str] = None
    due_raw = ""

    # Quoted title with optional trailing schedule phrase: "task title" tomorrow 9am
    q_match = _mdb()._re.match(r'^([\"\u201c\'])(.+?)\1(?:\s*[-—,@]?\s*(.+))?$', body)
    if q_match and len(q_match.group(2).strip()) >= 1:
        title = q_match.group(2).strip()
        tail = (q_match.group(3) or "").strip()
        tail = _mdb()._re.sub(r"^(?:due|by|on)\s+", "", tail, flags=_mdb()._re.IGNORECASE).strip()
        if tail:
            parsed = _try_parse_due_at(tail, now_utc=now_utc)
            if parsed:
                due_at = parsed
                due_raw = tail
    else:
        # Unquoted body: inspect trailing explicit separators or natural time suffix
        split_patterns = (
            r"^(.+?)\s+(?:due|@)\s+(.+)$",
            r"^(.+?)\s+((?:in\s+\d+\s*(?:m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|w|wk|wks|week|weeks))|(?:in\s+(?:an\s+hour|half\s+an\s+hour))|(?:(?:today|tomorrow|tmrw|tonight|this\s+(?:morning|afternoon|evening)|(?:next\s+)?(?:mon|monday|tue|tues|tuesday|wed|wednesday|thu|thur|thurs|thursday|fri|friday|sat|saturday|sun|sunday))(?:\s+(?:at\s+)?(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)?|noon|midnight|morning|afternoon|evening))?)|(?:at\s+(?:\d{1,2}(?::\d{2})?\s*(?:am|pm)|noon|midnight)))$",
        )
        for pat in split_patterns:
            sm = _mdb()._re.match(pat, body, flags=_mdb()._re.IGNORECASE)
            if sm:
                cand_title = sm.group(1).strip().strip("\"\u201c\u201d'").strip()
                cand_due = sm.group(2).strip()
                parsed = _try_parse_due_at(cand_due, now_utc=now_utc)
                if cand_title and parsed:
                    title = cand_title
                    due_at = parsed
                    due_raw = cand_due
                    break
        title = title.strip().strip("\"\u201c\u201d'").strip()

    if not title:
        return None
    return {
        "title": title[:200],
        "due_at": due_at,
        "due_raw": due_raw,
        "kind": "reminder" if due_at else "todo",
    }


_VALID_RECURRENCES = {"", "daily", "weekdays", "weekly"}


def _normalize_app_tag(raw: Optional[str]) -> str:
    cleaned = _mdb()._re.sub(r"[^a-z0-9_-]", "", str(raw or "").strip().lower())
    return cleaned[:24]


def _normalize_priority(raw: Any, default: int = 2) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(3, val))


def _normalize_recurrence(raw: Optional[str]) -> str:
    val = str(raw or "").strip().lower()
    if val in ("none", "once", "off"):
        val = ""
    if val not in _VALID_RECURRENCES:
        raise ValueError("Recurrence must be '', 'daily', 'weekdays', or 'weekly'.")
    return val


def _compute_next_recurrence_due(
    due_at: Optional[str],
    recurrence: str,
    now_utc: datetime,
) -> str:
    et_tz = _mdb()._et_zone()
    now_et = _mdb()._ensure_utc(now_utc).astimezone(et_tz)
    base_dt = _mdb()._parse_iso_dt(due_at) if due_at else None
    if base_dt is not None:
        base_et = base_dt.astimezone(et_tz)
        hour, minute = base_et.hour, base_et.minute
        anchor_date = max(base_et.date(), now_et.date())
    else:
        hour, minute = 9, 0
        anchor_date = now_et.date()

    if recurrence == "weekly":
        next_date = anchor_date + timedelta(days=7)
    elif recurrence == "weekdays":
        next_date = anchor_date + timedelta(days=1)
        while next_date.weekday() >= 5:
            next_date += timedelta(days=1)
    else:  # daily
        next_date = anchor_date + timedelta(days=1)

    target_et = datetime(next_date.year, next_date.month, next_date.day, hour, minute, tzinfo=et_tz)
    if target_et <= now_et:
        target_et += timedelta(days=1)
    return _mdb()._to_utc_iso(target_et)


def _enforce_top3_pin_limit(conn: sqlite3.Connection, *, keep_id: Optional[int] = None) -> None:
    """Ensure at most 3 open tasks are pinned to Today's Top 3 by unpinning the oldest extra pin."""
    rows = conn.execute(
        "SELECT id FROM metis_tasks WHERE status = 'open' AND pinned_today = 1 ORDER BY updated_at DESC, id DESC"
    ).fetchall()
    kept: List[int] = []
    if keep_id is not None:
        kept.append(int(keep_id))
    for r in rows:
        rid = int(r["id"])
        if rid not in kept:
            kept.append(rid)
    if len(kept) > 3:
        drop_ids = kept[3:]
        placeholders = ",".join("?" for _ in drop_ids)
        conn.execute(f"UPDATE metis_tasks SET pinned_today = 0 WHERE id IN ({placeholders})", drop_ids)


def _resolve_snooze_due_iso(preset_or_due: str = "1h", *, now_utc: Optional[datetime] = None) -> str:
    now = _mdb()._ensure_utc(now_utc)
    p = (preset_or_due or "1h").strip().lower()
    if p in ("15m", "15min", "15"):
        return _mdb()._to_utc_iso(now + timedelta(minutes=15))
    if p in ("1h", "1hr", "60m"):
        return _mdb()._to_utc_iso(now + timedelta(hours=1))
    if p in ("3h", "3hr"):
        return _mdb()._to_utc_iso(now + timedelta(hours=3))
    if p in ("tomorrow", "1d", "tmrw"):
        res = parse_natural_due_at("tomorrow 9am", now_utc=now)
        if res:
            return res
    new_due = parse_natural_due_at(preset_or_due, now_utc=now)
    if not new_due:
        raise ValueError("Snooze target time cannot be empty.")
    return new_due


def _row_to_task(r: sqlite3.Row, now_utc: Optional[datetime] = None) -> Dict[str, Any]:
    now = _mdb()._ensure_utc(now_utc)
    keys = r.keys()
    due_at = str(r["due_at"]) if r["due_at"] else None
    status = str(r["status"] or "open")
    due_dt = _mdb()._parse_iso_dt(due_at) if due_at else None
    is_overdue = bool(status == "open" and due_dt is not None and due_dt <= now)
    return {
        "id": int(r["id"]),
        "title": str(r["title"]),
        "notes": str(r["notes"] or ""),
        "status": status,
        "kind": "reminder" if due_at else "todo",
        "due_at": due_at,
        "is_overdue": is_overdue,
        "priority": int(r["priority"]) if "priority" in keys and r["priority"] is not None else 2,
        "app_tag": str(r["app_tag"] or "") if "app_tag" in keys else "",
        "recurrence": str(r["recurrence"] or "") if "recurrence" in keys else "",
        "pinned_today": bool(r["pinned_today"]) if "pinned_today" in keys else False,
        "notified_at": str(r["notified_at"]) if r["notified_at"] else None,
        "completed_at": str(r["completed_at"]) if r["completed_at"] else None,
        "source": str(r["source"] or "user"),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_tasks(
    conn: sqlite3.Connection,
    *,
    status: Optional[str] = "open",
    app_tag: Optional[str] = None,
    pinned_only: bool = False,
    limit: int = 80,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    st = (status or "all").strip().lower()
    sql = "SELECT * FROM metis_tasks WHERE 1=1"
    params: List[Any] = []
    if st in ("open", "done"):
        sql += " AND status = ?"
        params.append(st)
    if app_tag and app_tag.strip():
        sql += " AND LOWER(app_tag) = LOWER(?)"
        params.append(_normalize_app_tag(app_tag))
    if pinned_only:
        sql += " AND pinned_today = 1"
    sql += (
        " ORDER BY CASE WHEN status = 'open' THEN 0 ELSE 1 END ASC, "
        "pinned_today DESC, "
        "priority ASC, "
        "CASE WHEN due_at IS NULL THEN 1 ELSE 0 END ASC, "
        "due_at ASC, id DESC LIMIT ?"
    )
    params.append(max(1, min(200, int(limit))))
    rows = conn.execute(sql, params).fetchall()
    return [_row_to_task(r, now_utc=now_utc) for r in rows]


def get_task(
    conn: sqlite3.Connection,
    task_id: int,
    now_utc: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM metis_tasks WHERE id = ?", (int(task_id),)).fetchone()
    return _row_to_task(row, now_utc=now_utc) if row else None


def create_task(
    conn: sqlite3.Connection,
    *,
    title: str,
    notes: str = "",
    due_at: Optional[str] = None,
    source: str = "user",
    priority: int = 2,
    app_tag: str = "",
    recurrence: str = "",
    pinned_today: bool = False,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    clean_title = (title or "").strip()[:200]
    if not clean_title:
        raise ValueError("Task title is required.")
    clean_notes = (notes or "").strip()[:2000]
    normalized_due = parse_natural_due_at(due_at, now_utc=now_utc) if due_at else None
    prio = _normalize_priority(priority, default=2)
    tag = _normalize_app_tag(app_tag)
    rec = _normalize_recurrence(recurrence)
    pin_int = 1 if pinned_today else 0
    now_iso = _mdb()._to_utc_iso(_mdb()._ensure_utc(now_utc))
    cur = conn.execute(
        """
        INSERT INTO metis_tasks (title, notes, status, due_at, priority, app_tag, recurrence, pinned_today, notified_at, completed_at, source, created_at, updated_at)
        VALUES (?, ?, 'open', ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
        """,
        (clean_title, clean_notes, normalized_due, prio, tag, rec, pin_int, (source or "user").strip()[:32], now_iso, now_iso),
    )
    new_id = int(cur.lastrowid)
    if pin_int:
        _enforce_top3_pin_limit(conn, keep_id=new_id)
    conn.commit()
    return get_task(conn, new_id, now_utc=now_utc)  # type: ignore[return-value]


_UNSET = object()


def update_task(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    status: Optional[str] = None,
    due_at: Any = _UNSET,
    priority: Optional[int] = None,
    app_tag: Optional[str] = None,
    recurrence: Optional[str] = None,
    pinned_today: Optional[bool] = None,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    existing = get_task(conn, task_id, now_utc=now_utc)
    if existing is None:
        raise ValueError(f"Task #{task_id} not found.")

    next_title = existing["title"] if title is None else (title.strip()[:200] or existing["title"])
    next_notes = existing["notes"] if notes is None else notes.strip()[:2000]

    next_status = existing["status"]
    if status is not None:
        st = status.strip().lower()
        if st not in _mdb().TASK_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Use 'open' or 'done'.")
        next_status = st

    next_due = existing["due_at"]
    due_changed = False
    if due_at is not _UNSET:
        normalized_due = parse_natural_due_at(due_at, now_utc=now_utc) if due_at else None
        due_changed = normalized_due != existing["due_at"]
        next_due = normalized_due

    next_prio = existing["priority"] if priority is None else _normalize_priority(priority, default=existing["priority"])
    next_tag = existing["app_tag"] if app_tag is None else _normalize_app_tag(app_tag)
    next_rec = existing["recurrence"] if recurrence is None else _normalize_recurrence(recurrence)
    next_pin = 1 if (existing["pinned_today"] if pinned_today is None else bool(pinned_today)) else 0

    now = _mdb()._ensure_utc(now_utc)
    now_iso = _mdb()._to_utc_iso(now)
    next_completed_at = existing["completed_at"]
    next_notified_at = existing["notified_at"]

    completing_now = next_status == "done" and existing["status"] != "done"
    if completing_now:
        next_completed_at = now_iso
        next_pin = 0
    elif next_status == "open" and existing["status"] == "done":
        next_completed_at = None
        next_notified_at = None

    if due_changed:
        next_notified_at = None

    conn.execute(
        """
        UPDATE metis_tasks
        SET title = ?, notes = ?, status = ?, due_at = ?, priority = ?, app_tag = ?, recurrence = ?, pinned_today = ?, notified_at = ?, completed_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            next_title,
            next_notes,
            next_status,
            next_due,
            next_prio,
            next_tag,
            next_rec,
            next_pin,
            next_notified_at,
            next_completed_at,
            now_iso,
            int(task_id),
        ),
    )
    if next_pin and next_status == "open":
        _enforce_top3_pin_limit(conn, keep_id=int(task_id))
    conn.commit()

    updated = get_task(conn, int(task_id), now_utc=now)  # type: ignore[return-value]
    if completing_now and next_rec:
        next_due_iso = _compute_next_recurrence_due(next_due, next_rec, now)
        next_occ = create_task(
            conn,
            title=next_title,
            notes=next_notes,
            due_at=next_due_iso,
            source="recurrence",
            priority=next_prio,
            app_tag=next_tag,
            recurrence=next_rec,
            pinned_today=False,
            now_utc=now,
        )
        updated["next_task"] = next_occ
    return updated


def snooze_task(
    conn: sqlite3.Connection,
    task_id: int,
    preset_or_due: str = "1h",
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    existing = get_task(conn, task_id, now_utc=now_utc)
    if existing is None:
        raise ValueError(f"Task #{task_id} not found.")
    now = _mdb()._ensure_utc(now_utc)
    new_due = _resolve_snooze_due_iso(preset_or_due, now_utc=now)
    now_iso = _mdb()._to_utc_iso(now)
    conn.execute(
        """
        UPDATE metis_tasks
        SET status = 'open', due_at = ?, notified_at = NULL, completed_at = NULL, updated_at = ?
        WHERE id = ?
        """,
        (new_due, now_iso, int(task_id)),
    )
    conn.commit()
    return get_task(conn, int(task_id), now_utc=now)  # type: ignore[return-value]


def delete_task(conn: sqlite3.Connection, task_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_tasks WHERE id = ?", (int(task_id),))
    conn.commit()
    return cur.rowcount > 0


def snooze_nudge(
    conn: sqlite3.Connection,
    nudge_id: int,
    preset_or_due: str = "1h",
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Dismiss a nudge and convert or reschedule it as a timed reminder."""
    row = conn.execute("SELECT * FROM metis_nudges WHERE id = ?", (int(nudge_id),)).fetchone()
    if row is None:
        raise KeyError(f"Nudge #{nudge_id} not found.")
    nudge = _mdb()._row_to_nudge(row)
    _mdb().dismiss_nudges(conn, nudge_ids=[int(nudge_id)])

    ah = str(nudge.get("action_hash") or "").strip()
    if ah.startswith("task:"):
        try:
            tid = int(ah.split(":", 1)[1])
            task = snooze_task(conn, tid, preset_or_due, now_utc=now_utc)
            return {"nudge_id": int(nudge_id), "task": task}
        except (ValueError, IndexError):
            pass

    due_iso = _resolve_snooze_due_iso(preset_or_due, now_utc=now_utc)
    cat = str(nudge.get("category") or "").lower()
    inferred_tag = ""
    if cat in ("prebuy", "holding", "morning_brief", "day_wrap"):
        inferred_tag = "alpha"
    elif cat == "sports":
        inferred_tag = "bullpen"
    elif cat == "chef":
        inferred_tag = "chef"
    task = create_task(
        conn,
        title=nudge["title"],
        notes=str(nudge.get("body") or "")[:300],
        due_at=due_iso,
        source="nudge_snooze",
        app_tag=inferred_tag,
        now_utc=now_utc,
    )
    return {"nudge_id": int(nudge_id), "task": task}


# ── Saved Phrases CRUD ────────────────────────────────────────────────────────


def _row_to_phrase(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "label": str(r["label"]),
        "prompt": str(r["prompt"]),
        "app_scope": str(r["app_scope"] or "all"),
        "sort_order": int(r["sort_order"] or 0),
        "created_at": str(r["created_at"]),
        "updated_at": str(r["updated_at"]),
    }


def list_phrases(
    conn: sqlite3.Connection,
    *,
    app_scope: Optional[str] = None,
) -> List[Dict[str, Any]]:
    sc = (app_scope or "").strip().lower()
    if sc and sc != "all":
        rows = conn.execute(
            """
            SELECT * FROM metis_phrases
            WHERE LOWER(app_scope) IN ('all', ?)
            ORDER BY CASE WHEN LOWER(app_scope) = ? THEN 0 ELSE 1 END ASC, sort_order ASC, id ASC
            """,
            (sc, sc),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM metis_phrases ORDER BY CASE WHEN app_scope = 'all' THEN 0 ELSE 1 END ASC, sort_order ASC, id ASC"
        ).fetchall()
    return [_row_to_phrase(r) for r in rows]


def create_phrase(
    conn: sqlite3.Connection,
    *,
    label: str,
    prompt: str,
    app_scope: str = "all",
    sort_order: int = 100,
) -> Dict[str, Any]:
    clean_lbl = (label or "").strip()[:60]
    clean_prm = (prompt or "")[:500]
    if not clean_lbl or not clean_prm.strip():
        raise ValueError("Phrase label and prompt are required.")
    sc = _normalize_app_tag(app_scope) or "all"
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """
        INSERT INTO metis_phrases (label, prompt, app_scope, sort_order, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (clean_lbl, clean_prm, sc, int(sort_order), now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _row_to_phrase(row)


def update_phrase(
    conn: sqlite3.Connection,
    phrase_id: int,
    *,
    label: Optional[str] = None,
    prompt: Optional[str] = None,
    app_scope: Optional[str] = None,
    sort_order: Optional[int] = None,
) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (int(phrase_id),)).fetchone()
    if row is None:
        raise KeyError("Phrase not found.")
    next_lbl = row["label"] if label is None else (label.strip()[:60] or row["label"])
    next_prm = row["prompt"] if prompt is None else (prompt[:500] if prompt.strip() else row["prompt"])
    next_sc = row["app_scope"] if app_scope is None else (_normalize_app_tag(app_scope) or "all")
    next_ord = int(row["sort_order"]) if sort_order is None else int(sort_order)
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        UPDATE metis_phrases
        SET label = ?, prompt = ?, app_scope = ?, sort_order = ?, updated_at = ?
        WHERE id = ?
        """,
        (next_lbl, next_prm, next_sc, next_ord, now, int(phrase_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM metis_phrases WHERE id = ?", (int(phrase_id),)).fetchone()
    return _row_to_phrase(updated)


def delete_phrase(conn: sqlite3.Connection, phrase_id: int) -> bool:
    cur = conn.execute("DELETE FROM metis_phrases WHERE id = ?", (int(phrase_id),))
    conn.commit()
    return cur.rowcount > 0


def list_due_unnotified_tasks(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    now = _mdb()._ensure_utc(now_utc)
    rows = conn.execute(
        """
        SELECT * FROM metis_tasks
        WHERE status = 'open' AND due_at IS NOT NULL AND notified_at IS NULL
        ORDER BY due_at ASC, id ASC
        LIMIT ?
        """,
        (max(1, min(50, int(limit) * 3)),),
    ).fetchall()
    due: List[Dict[str, Any]] = []
    for r in rows:
        task = _row_to_task(r, now_utc=now)
        due_dt = _mdb()._parse_iso_dt(task["due_at"])
        if due_dt is not None and due_dt <= now:
            due.append(task)
            if len(due) >= limit:
                break
    return due


def mark_task_notified(
    conn: sqlite3.Connection,
    task_id: int,
    *,
    now_utc: Optional[datetime] = None,
) -> None:
    now_iso = _mdb()._to_utc_iso(_mdb()._ensure_utc(now_utc))
    conn.execute(
        "UPDATE metis_tasks SET notified_at = ?, updated_at = ? WHERE id = ?",
        (now_iso, now_iso, int(task_id)),
    )
    conn.commit()


def format_due_label_et(due_at: Optional[str]) -> str:
    dt = _mdb()._parse_iso_dt(due_at)
    if dt is None:
        return ""
    et = dt.astimezone(_mdb()._et_zone())
    hour12 = et.strftime("%I").lstrip("0") or "12"
    ampm = et.strftime("%p").lower()
    return f"{et.strftime('%b %d')} {hour12}:{et.strftime('%M')}{ampm} ET"


def get_task_rollup_summary(
    conn: sqlite3.Connection,
    *,
    now_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = _mdb()._ensure_utc(now_utc)
    et_today = now.astimezone(_mdb()._et_zone()).date()
    open_tasks = list_tasks(conn, status="open", limit=100, now_utc=now)
    overdue: List[Dict[str, Any]] = []
    due_today: List[Dict[str, Any]] = []
    upcoming_reminders: List[Dict[str, Any]] = []
    todos: List[Dict[str, Any]] = []
    pinned_today_items: List[Dict[str, Any]] = [t for t in open_tasks if t.get("pinned_today")]
    for t in open_tasks:
        if t["due_at"]:
            due_dt = _mdb()._parse_iso_dt(t["due_at"])
            if due_dt is not None:
                due_et = due_dt.astimezone(_mdb()._et_zone())
                if due_dt <= now:
                    overdue.append(t)
                elif due_et.date() == et_today:
                    due_today.append(t)
                else:
                    upcoming_reminders.append(t)
        else:
            todos.append(t)

    top_three: List[Dict[str, Any]] = []
    seen_ids: set[int] = set()
    for bucket in (
        pinned_today_items,
        overdue,
        due_today,
        [t for t in open_tasks if int(t.get("priority") or 2) == 1],
        open_tasks,
    ):
        for item in bucket:
            if item["id"] in seen_ids:
                continue
            seen_ids.add(item["id"])
            top_three.append(item)
            if len(top_three) >= 3:
                break
        if len(top_three) >= 3:
            break

    return {
        "open_count": len(open_tasks),
        "overdue_count": len(overdue),
        "due_today_count": len(due_today),
        "upcoming_count": len(upcoming_reminders),
        "todo_count": len(todos),
        "pinned_today_count": len(pinned_today_items),
        "pinned_today_items": pinned_today_items[:3],
        "top_three_items": top_three,
        "overdue_items": overdue[:8],
        "due_today_items": due_today[:8],
        "upcoming_items": upcoming_reminders[:5],
        "todos": todos[:8],
    }


def _find_target_task(
    conn: sqlite3.Connection,
    *,
    task_id: Optional[int] = None,
    match_query: Optional[str] = None,
    title: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if task_id is not None:
        hit = get_task(conn, int(task_id))
        if hit is not None:
            return hit
    for q_raw in (match_query, title):
        q = (q_raw or "").strip()
        if not q:
            continue
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE LOWER(title) = LOWER(?) ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, id DESC LIMIT 1",
            (q,),
        ).fetchone()
        if row:
            return _row_to_task(row)
    mq = (match_query or title or "").strip()
    if mq:
        like = f"%{mq}%"
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE LOWER(title) LIKE LOWER(?) OR LOWER(notes) LIKE LOWER(?) ORDER BY CASE WHEN status='open' THEN 0 ELSE 1 END, id DESC LIMIT 1",
            (like, like),
        ).fetchone()
        if row:
            return _row_to_task(row)
    return None


def resolve_and_manage_task(
    conn: sqlite3.Connection,
    *,
    action: str = "list",
    task_id: Optional[int] = None,
    match_query: Optional[str] = None,
    title: Optional[str] = None,
    notes: Optional[str] = None,
    due_at: Optional[str] = None,
    snooze: Optional[str] = None,
    status_filter: Optional[str] = "open",
    priority: Optional[int] = None,
    app_tag: Optional[str] = None,
    recurrence: Optional[str] = None,
    pinned_today: Optional[bool] = None,
    source: str = "metis",
) -> Dict[str, Any]:
    """Create, list, update, complete, reopen, snooze, or delete Metis tasks/reminders."""
    act = (action or "list").strip().lower()
    if act in ("list", "read", "status"):
        tasks = list_tasks(conn, status=status_filter or "open", app_tag=app_tag, limit=40)
        return {"status": "ok", "count": len(tasks), "tasks": tasks}

    if act in ("create", "add", "remind"):
        task = create_task(
            conn,
            title=title or (match_query or ""),
            notes=notes or "",
            due_at=due_at,
            priority=2 if priority is None else int(priority),
            app_tag=app_tag or "",
            recurrence=recurrence or "",
            pinned_today=bool(pinned_today) if pinned_today is not None else False,
            source=source,
        )
        return {"status": "created", "task": task}

    target = _find_target_task(conn, task_id=task_id, match_query=match_query, title=title)
    if target is None:
        raise ValueError("No matching reminder or to-do found.")

    if act in ("complete", "done", "finish", "check"):
        updated = update_task(conn, target["id"], status="done")
        return {"status": "completed", "task": updated}

    if act in ("reopen", "open", "uncheck"):
        updated = update_task(conn, target["id"], status="open")
        return {"status": "reopened", "task": updated}

    if act == "snooze":
        updated = snooze_task(conn, target["id"], snooze or due_at or "1h")
        return {"status": "snoozed", "task": updated}

    if act in ("pin", "unpin"):
        updated = update_task(conn, target["id"], pinned_today=(act == "pin"))
        return {"status": act, "task": updated}

    if act == "update":
        updated = update_task(
            conn,
            target["id"],
            title=title,
            notes=notes,
            due_at=due_at if due_at is not None else _UNSET,
            priority=priority,
            app_tag=app_tag,
            recurrence=recurrence,
            pinned_today=pinned_today,
        )
        return {"status": "updated", "task": updated}

    if act == "delete":
        delete_task(conn, target["id"])
        return {"status": "deleted", "deleted_id": target["id"], "title": target["title"]}

    raise ValueError(f"Unsupported task action '{action}'.")


def complete_task_by_ref(conn: sqlite3.Connection, ref: str) -> Optional[Dict[str, Any]]:
    """Find an open task by numeric ID (or `#id`) or title substring and mark it done."""
    raw = (ref or "").strip()
    if not raw:
        return None
    m_id = re.match(r"^#?(\d+)$", raw)
    target: Optional[Dict[str, Any]] = None
    if m_id:
        target = get_task(conn, int(m_id.group(1)))
    if target is None:
        row = conn.execute(
            "SELECT * FROM metis_tasks WHERE status = 'open' AND (LOWER(title) = LOWER(?) OR LOWER(title) LIKE LOWER(?)) ORDER BY id DESC LIMIT 1",
            (raw, f"%{raw}%"),
        ).fetchone()
        if row:
            target = _row_to_task(row)
    if target is None:
        target = _find_target_task(conn, match_query=raw)
    if target is None:
        return None
    return update_task(conn, target["id"], status="done")


def bulk_triage_tasks(conn: sqlite3.Connection, action: str) -> Dict[str, Any]:
    """Perform one-click bulk triage actions (`clear_done` or `defer_overdue`)."""
    act = (action or "").strip().lower()
    affected = 0
    if act == "clear_done":
        cur = conn.execute("DELETE FROM metis_tasks WHERE status = 'done'")
        affected = int(cur.rowcount or 0)
        conn.commit()
    elif act == "defer_overdue":
        overdue_open = [t for t in list_tasks(conn, status="open", limit=200) if t.get("is_overdue")]
        for t in overdue_open:
            snooze_task(conn, int(t["id"]), "tomorrow")
            affected += 1
    else:
        raise ValueError(f"Unsupported bulk task action '{action}'.")
    return {
        "action": act,
        "affected": affected,
        "tasks": list_tasks(conn, status="all", limit=100),
    }

