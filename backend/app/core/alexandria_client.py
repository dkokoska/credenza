"""Shared Firecrawl Alexandria client with SQLite response cache and daily soft credit cap."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import os
import sqlite3
import threading
import time
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import requests

from .database import register_schema_initializer
from .firecrawl_client import resolve_firecrawl_api_key

logger = logging.getLogger(__name__)

DEFAULT_DAILY_CREDIT_CAP = 150
FIRECRAWL_SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
FIRECRAWL_CREDIT_URL = "https://api.firecrawl.dev/v2/team/credit-usage"
_DEFAULT_TIMEOUT_SEC = 25
_REMOTE_BALANCE_TTL_SEC = 900.0  # 15 minutes

_REMOTE_BALANCE_LOCK = threading.Lock()
_REMOTE_BALANCE_CACHE: Dict[str, Any] = {"ts": 0.0, "remaining": None, "plan": None}


def init_alexandria_schema(conn: sqlite3.Connection) -> None:
    """Idempotently create SQLite cache and daily credit budget tables for Alexandria."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alexandria_cache (
            cache_key TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            capability TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            credits_cost INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS alexandria_daily_usage (
            usage_date_et TEXT PRIMARY KEY,
            credits_used INTEGER NOT NULL DEFAULT 0,
            call_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )


register_schema_initializer(init_alexandria_schema)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_et() -> str:
    try:
        return _utc_now().astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    except Exception:
        return _utc_now().astimezone(timezone(timedelta(hours=-5))).strftime("%Y-%m-%d")


def _parse_iso(raw: str) -> Optional[datetime]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def get_daily_credit_usage(conn: sqlite3.Connection) -> tuple[str, int, int]:
    """Return (usage_date_et, credits_used, call_count) for today (ET)."""
    init_alexandria_schema(conn)
    today = _today_et()
    row = conn.execute(
        "SELECT credits_used, call_count FROM alexandria_daily_usage WHERE usage_date_et = ?",
        (today,),
    ).fetchone()
    if not row:
        return today, 0, 0
    return today, int(row[0] or 0), int(row[1] or 0)


def _fetch_remote_credit_balance(api_key: str) -> tuple[Optional[int], Optional[int]]:
    if not api_key or os.environ.get("CREDENZA_TESTING") == "1":
        return None, None
    now_mono = time.monotonic()
    with _REMOTE_BALANCE_LOCK:
        if (
            _REMOTE_BALANCE_CACHE["ts"] > 0
            and (now_mono - _REMOTE_BALANCE_CACHE["ts"]) < _REMOTE_BALANCE_TTL_SEC
        ):
            return _REMOTE_BALANCE_CACHE["remaining"], _REMOTE_BALANCE_CACHE["plan"]

    remaining: Optional[int] = None
    plan: Optional[int] = None
    try:
        resp = requests.get(
            FIRECRAWL_CREDIT_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=10,
        )
        if resp.status_code == 200:
            body = resp.json() or {}
            d = body.get("data") if isinstance(body.get("data"), dict) else {}
            if d.get("remainingCredits") is not None:
                remaining = int(d["remainingCredits"])
            if d.get("planCredits") is not None:
                plan = int(d["planCredits"])
            with _REMOTE_BALANCE_LOCK:
                _REMOTE_BALANCE_CACHE.update({"ts": now_mono, "remaining": remaining, "plan": plan})
    except Exception as exc:
        logger.debug("Firecrawl credit-usage check failed: %s", exc)
    return remaining, plan


def get_alexandria_budget_status(
    conn: sqlite3.Connection,
    *,
    fetch_remote_balance: bool = False,
) -> Dict[str, Any]:
    """Return local daily credit usage/soft cap and optional cached Firecrawl team balance."""
    init_alexandria_schema(conn)
    api_key = resolve_firecrawl_api_key(conn)
    usage_date, daily_used, call_count = get_daily_credit_usage(conn)
    remaining: Optional[int] = None
    plan: Optional[int] = None
    if fetch_remote_balance and api_key:
        remaining, plan = _fetch_remote_credit_balance(api_key)
    else:
        with _REMOTE_BALANCE_LOCK:
            remaining = _REMOTE_BALANCE_CACHE["remaining"]
            plan = _REMOTE_BALANCE_CACHE["plan"]
    return {
        "configured": bool(api_key),
        "usage_date_et": usage_date,
        "daily_used": daily_used,
        "daily_cap": DEFAULT_DAILY_CREDIT_CAP,
        "daily_remaining": max(0, DEFAULT_DAILY_CREDIT_CAP - daily_used),
        "call_count": call_count,
        "team_remaining_credits": remaining,
        "team_plan_credits": plan,
    }


def read_alexandria_cache(
    conn: sqlite3.Connection,
    cache_key: str,
    *,
    max_age_hours: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Read an Alexandria cache row without spending credits."""
    init_alexandria_schema(conn)
    row = conn.execute(
        "SELECT provider, capability, payload_json, credits_cost, fetched_at "
        "FROM alexandria_cache WHERE cache_key = ?",
        (str(cache_key),),
    ).fetchone()
    if not row:
        return None
    fetched_at = str(row[4] or "")
    stale = False
    if max_age_hours is not None:
        dt = _parse_iso(fetched_at)
        if dt is None or (_utc_now() - dt) > timedelta(hours=float(max_age_hours)):
            stale = True
    try:
        data = json.loads(row[2] or "null")
    except Exception:
        return None
    return {
        "provider": str(row[0] or ""),
        "capability": str(row[1] or ""),
        "data": data,
        "credits_cost": int(row[3] or 0),
        "fetched_at": fetched_at,
        "stale": stale,
    }


def _record_usage_and_cache(
    conn: sqlite3.Connection,
    *,
    cache_key: str,
    provider: str,
    capability: str,
    data: Any,
    credits_cost: int,
) -> str:
    now_iso = _utc_now().replace(microsecond=0).isoformat()
    today = _today_et()
    conn.execute(
        """
        INSERT INTO alexandria_cache (cache_key, provider, capability, payload_json, credits_cost, fetched_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            provider = excluded.provider,
            capability = excluded.capability,
            payload_json = excluded.payload_json,
            credits_cost = excluded.credits_cost,
            fetched_at = excluded.fetched_at
        """,
        (cache_key, provider, capability, json.dumps(data, ensure_ascii=False), int(credits_cost), now_iso),
    )
    conn.execute(
        """
        INSERT INTO alexandria_daily_usage (usage_date_et, credits_used, call_count, updated_at)
        VALUES (?, ?, 1, ?)
        ON CONFLICT(usage_date_et) DO UPDATE SET
            credits_used = credits_used + excluded.credits_used,
            call_count = call_count + 1,
            updated_at = excluded.updated_at
        """,
        (today, max(0, int(credits_cost)), now_iso),
    )
    conn.commit()
    return now_iso


def call_alexandria(
    conn: sqlite3.Connection,
    *,
    provider: str,
    capability: str,
    options: Optional[Dict[str, Any]] = None,
    cache_key: str,
    ttl_hours: float = 24.0,
    force: bool = False,
    estimated_cost: int = 5,
    allow_over_cap: bool = False,
    timeout_sec: int = _DEFAULT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """Call a Firecrawl Alexandria capability with SQLite caching and daily soft credit cap."""
    init_alexandria_schema(conn)

    if not force:
        cached = read_alexandria_cache(conn, cache_key, max_age_hours=ttl_hours)
        if cached is not None and not cached["stale"]:
            return {
                "ok": True,
                "cached": True,
                "provider": cached["provider"],
                "capability": cached["capability"],
                "credits_cost": 0,
                "cached_cost": cached["credits_cost"],
                "fetched_at": cached["fetched_at"],
                "data": cached["data"],
                "budget": get_alexandria_budget_status(conn),
            }

    api_key = resolve_firecrawl_api_key(conn)
    if not api_key:
        return {
            "ok": False,
            "cached": False,
            "error": "Firecrawl API key not configured in System Settings.",
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    _, daily_used, _ = get_daily_credit_usage(conn)
    est = max(0, int(estimated_cost))
    if not allow_over_cap and (daily_used + est > DEFAULT_DAILY_CREDIT_CAP):
        return {
            "ok": False,
            "cached": False,
            "cap_reached": True,
            "error": (
                f"Daily Alexandria soft cap ({DEFAULT_DAILY_CREDIT_CAP} cr) reached "
                f"({daily_used} cr used today; this call needs ~{est} cr)."
            ),
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    payload = {
        "alexandria": {
            "provider": provider,
            "capability": capability,
            "options": dict(options or {}),
        }
    }
    try:
        resp = requests.post(
            FIRECRAWL_SCRAPE_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout_sec,
        )
    except Exception as exc:
        logger.warning("Alexandria call %s/%s failed: %s", provider, capability, exc)
        return {
            "ok": False,
            "cached": False,
            "error": f"Request failed: {exc}",
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    if resp.status_code != 200:
        err_msg = f"HTTP {resp.status_code}"
        try:
            body = resp.json()
            if isinstance(body, dict) and body.get("error"):
                err_msg = str(body["error"])[:240]
        except Exception:
            pass
        return {
            "ok": False,
            "cached": False,
            "status_code": resp.status_code,
            "error": err_msg,
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    try:
        body = resp.json()
    except Exception as exc:
        return {
            "ok": False,
            "cached": False,
            "error": f"Invalid JSON response: {exc}",
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    entries = ((body.get("data") or {}).get("alexandria") or []) if isinstance(body, dict) else []
    if not isinstance(entries, list) or not entries:
        return {
            "ok": False,
            "cached": False,
            "error": "Empty Alexandria response.",
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    entry = entries[0] if isinstance(entries[0], dict) else {}
    if entry.get("error"):
        return {
            "ok": False,
            "cached": False,
            "error": str(entry["error"])[:240],
            "credits_cost": 0,
            "budget": get_alexandria_budget_status(conn),
        }

    actual_cost = int(entry["creditsCost"]) if entry.get("creditsCost") is not None else est
    data = entry.get("data")
    fetched_at = _record_usage_and_cache(
        conn,
        cache_key=cache_key,
        provider=provider,
        capability=capability,
        data=data,
        credits_cost=actual_cost,
    )
    return {
        "ok": True,
        "cached": False,
        "provider": provider,
        "capability": capability,
        "credits_cost": actual_cost,
        "fetched_at": fetched_at,
        "data": data,
        "budget": get_alexandria_budget_status(conn),
    }
