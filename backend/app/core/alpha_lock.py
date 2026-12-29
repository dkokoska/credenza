from __future__ import annotations

import base64
from contextvars import ContextVar, Token
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, List, Mapping, Optional

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from . import database as _db_mod
from .database import get_connection

ALPHA_SESSION_COOKIE = "credenza_alpha_session"
ALPHA_LOCK_SETTINGS_KEY = "alpha_lock_config"

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32

_RATE_LIMIT_WINDOW_SEC = 60.0
_RATE_LIMIT_MAX_ATTEMPTS = 5

_ALPHA_LOCKED_NUDGE_CATEGORIES = {
    "morning_brief",
    "day_wrap",
    "holding_guard",
    "prebuy",
    "tactical_market",
    "bargain_radar",
}
_ALPHA_LOCKED_ACTION_TYPES = {
    "stage_prebuy",
    "update_prebuy",
    "promote_prebuy",
    "record_trade",
    "update_cash",
}
_ALPHA_LOCKED_MEMORY_CATEGORIES = {"investing_rule", "retirement"}
_ALPHA_LOCKED_METIS_TOOLS = {
    "query_alpha_and_endgame",
    "socratic_stress_test",
    "stage_guarded_financial_action",
    "deliver_proactive_briefing",
}

ALPHA_LOCKED_NUDGE_CATEGORIES = frozenset(_ALPHA_LOCKED_NUDGE_CATEGORIES)
ALPHA_LOCKED_ACTION_TYPES = frozenset(_ALPHA_LOCKED_ACTION_TYPES)
ALPHA_LOCKED_MEMORY_CATEGORIES = frozenset(_ALPHA_LOCKED_MEMORY_CATEGORIES)
ALPHA_LOCKED_METIS_TOOLS = frozenset(_ALPHA_LOCKED_METIS_TOOLS)

# Defaults to True so background scheduler jobs, Telegram poller, and direct Python
# callers continue working; HTTP middleware & Live WS bind per-session state.
_ALPHA_UNLOCKED_CTX: ContextVar[bool] = ContextVar("credenza_alpha_unlocked", default=True)

_SESSION_LOCK = threading.Lock()
_ACTIVE_SESSIONS: set[str] = set()
_FAILED_ATTEMPTS: Dict[str, List[float]] = {}
_LOCK_RECORD_CACHE: Dict[str, Dict[str, Any]] = {}
_LOCALHOST_MANUAL_LOCK: bool = False
_TRUSTED_MANUAL_LOCK_IPS: set[str] = set()

_ALPHA_API_EXACT_OR_PREFIXES = (
    "/api/stocks",
    "/api/benchmarks",
    "/api/portfolio",
    "/api/prebuy",
    "/api/endgame",
    "/api/markets",
    "/api/news",
    "/api/insider",
    "/api/youtube",
    "/api/ai",
    "/api/screener",
    "/api/settings",
    "/api/agents/stocks",
)


def is_alpha_unlocked_in_context() -> bool:
    return bool(_ALPHA_UNLOCKED_CTX.get())


def set_alpha_unlocked_context(val: bool) -> Token:
    return _ALPHA_UNLOCKED_CTX.set(bool(val))


def reset_alpha_unlocked_context(tok: Token) -> None:
    try:
        _ALPHA_UNLOCKED_CTX.reset(tok)
    except ValueError:
        pass


def reset_alpha_lock_runtime_state() -> None:
    """Clear in-memory sessions, lock-record cache, and failed-attempt counters (intended for tests)."""
    global _LOCALHOST_MANUAL_LOCK
    with _SESSION_LOCK:
        _ACTIVE_SESSIONS.clear()
        _FAILED_ATTEMPTS.clear()
        _LOCK_RECORD_CACHE.clear()
        _LOCALHOST_MANUAL_LOCK = False
        _TRUSTED_MANUAL_LOCK_IPS.clear()


def _hash_pin(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        pin.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )


def _sanitize_trusted_ips(raw: Any) -> List[Dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, dict):
            raw_ip = str(item.get("ip") or "").strip()
            lbl = str(item.get("label") or "").strip()[:60]
        else:
            raw_ip = str(item or "").strip()
            lbl = ""
        norm = _normalize_raw_ip(raw_ip)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        out.append({"ip": norm, "label": lbl})
    return out


def _conn_db_key(conn: sqlite3.Connection) -> str:
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        if row and row[2]:
            return str(Path(str(row[2])).resolve())
    except Exception:
        pass
    return ""


def _default_db_key() -> str:
    try:
        return str(Path(str(_db_mod.DB_PATH)).resolve())
    except Exception:
        return ""


def get_alpha_lock_record(conn: sqlite3.Connection) -> Dict[str, Any]:
    default_rec: Dict[str, Any] = {
        "enabled": False,
        "salt_b64": "",
        "hash_b64": "",
        "updated_at": "",
        "bypass_localhost": True,
        "trusted_ips": [],
    }
    db_key = _conn_db_key(conn)
    if db_key and db_key != ":memory:":
        with _SESSION_LOCK:
            cached = _LOCK_RECORD_CACHE.get(db_key)
            if cached is not None:
                return {**cached, "trusted_ips": list(cached.get("trusted_ips") or [])}
    try:
        row = conn.execute(
            "SELECT value FROM core_settings WHERE key = ?",
            (ALPHA_LOCK_SETTINGS_KEY,),
        ).fetchone()
    except sqlite3.OperationalError:
        return default_rec
    if not row or not row["value"]:
        if db_key and db_key != ":memory:":
            with _SESSION_LOCK:
                _LOCK_RECORD_CACHE[db_key] = dict(default_rec)
        return default_rec
    try:
        parsed = json.loads(row["value"])
    except Exception:
        return default_rec
    if not isinstance(parsed, dict):
        return default_rec
    rec = {
        "enabled": bool(parsed.get("enabled", False)),
        "salt_b64": str(parsed.get("salt_b64") or ""),
        "hash_b64": str(parsed.get("hash_b64") or ""),
        "updated_at": str(parsed.get("updated_at") or ""),
        "bypass_localhost": bool(parsed.get("bypass_localhost", True)),
        "trusted_ips": _sanitize_trusted_ips(parsed.get("trusted_ips")),
    }
    if db_key and db_key != ":memory:":
        with _SESSION_LOCK:
            _LOCK_RECORD_CACHE[db_key] = {**rec, "trusted_ips": list(rec["trusted_ips"])}
    return rec


def is_alpha_pin_enabled(conn: sqlite3.Connection) -> bool:
    rec = get_alpha_lock_record(conn)
    return bool(rec["enabled"] and rec["salt_b64"] and rec["hash_b64"])


def verify_alpha_pin(conn: sqlite3.Connection, pin: str) -> bool:
    clean_pin = (pin or "").strip()
    if not clean_pin:
        return False
    rec = get_alpha_lock_record(conn)
    if not (rec["enabled"] and rec["salt_b64"] and rec["hash_b64"]):
        return False
    try:
        salt = base64.b64decode(rec["salt_b64"].encode("ascii"))
        expected = base64.b64decode(rec["hash_b64"].encode("ascii"))
    except Exception:
        return False
    actual = _hash_pin(clean_pin, salt)
    return hmac.compare_digest(actual, expected)


def _save_alpha_lock_record(conn: sqlite3.Connection, rec: Dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO core_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (ALPHA_LOCK_SETTINGS_KEY, json.dumps(rec)),
    )
    conn.commit()
    db_key = _conn_db_key(conn)
    if db_key and db_key != ":memory:":
        with _SESSION_LOCK:
            _LOCK_RECORD_CACHE[db_key] = {**rec, "trusted_ips": list(rec.get("trusted_ips") or [])}


def set_alpha_pin(
    conn: sqlite3.Connection,
    new_pin: str,
    *,
    bypass_localhost: Optional[bool] = None,
) -> None:
    global _LOCALHOST_MANUAL_LOCK
    clean = (new_pin or "").strip()
    if len(clean) < 4 or len(clean) > 64:
        raise ValueError("PIN must be between 4 and 64 characters.")
    existing = get_alpha_lock_record(conn)
    salt = secrets.token_bytes(16)
    digest = _hash_pin(clean, salt)
    rec = {
        "enabled": True,
        "salt_b64": base64.b64encode(salt).decode("ascii"),
        "hash_b64": base64.b64encode(digest).decode("ascii"),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "bypass_localhost": (
            bool(bypass_localhost)
            if bypass_localhost is not None
            else bool(existing.get("bypass_localhost", True))
        ),
        "trusted_ips": list(existing.get("trusted_ips") or []),
    }
    _save_alpha_lock_record(conn, rec)
    clear_all_alpha_sessions()
    with _SESSION_LOCK:
        _LOCALHOST_MANUAL_LOCK = False
        _TRUSTED_MANUAL_LOCK_IPS.clear()


def disable_alpha_pin(conn: sqlite3.Connection) -> None:
    global _LOCALHOST_MANUAL_LOCK
    existing = get_alpha_lock_record(conn)
    rec = {
        "enabled": False,
        "salt_b64": "",
        "hash_b64": "",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "bypass_localhost": bool(existing.get("bypass_localhost", True)),
        "trusted_ips": list(existing.get("trusted_ips") or []),
    }
    _save_alpha_lock_record(conn, rec)
    clear_all_alpha_sessions()
    with _SESSION_LOCK:
        _LOCALHOST_MANUAL_LOCK = False
        _TRUSTED_MANUAL_LOCK_IPS.clear()


def set_alpha_localhost_bypass(conn: sqlite3.Connection, enabled: bool) -> Dict[str, Any]:
    global _LOCALHOST_MANUAL_LOCK
    rec = get_alpha_lock_record(conn)
    rec["bypass_localhost"] = bool(enabled)
    rec["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_alpha_lock_record(conn, rec)
    if enabled:
        with _SESSION_LOCK:
            _LOCALHOST_MANUAL_LOCK = False
    return rec


def create_alpha_session() -> str:
    token = secrets.token_urlsafe(32)
    with _SESSION_LOCK:
        _ACTIVE_SESSIONS.add(token)
    return token


def revoke_alpha_session(tok: Optional[str]) -> None:
    if not tok:
        return
    with _SESSION_LOCK:
        _ACTIVE_SESSIONS.discard(tok)


def clear_all_alpha_sessions() -> None:
    with _SESSION_LOCK:
        _ACTIVE_SESSIONS.clear()


def is_alpha_session_valid(tok: Optional[str]) -> bool:
    if not tok:
        return False
    with _SESSION_LOCK:
        return tok in _ACTIVE_SESSIONS


def _is_raw_loopback_ip(raw_host: Optional[str]) -> bool:
    clean = (raw_host or "").strip()
    if not clean:
        return False
    if clean.startswith("[") and clean.endswith("]"):
        clean = clean[1:-1].strip()
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    if addr.is_loopback:
        return True
    v4_mapped = getattr(addr, "ipv4_mapped", None)
    return bool(v4_mapped is not None and v4_mapped.is_loopback)


def is_loopback_host(
    host: Optional[str],
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    """Return True only when the connection originates from loopback and isn't forwarded from LAN/WAN."""
    if not _is_raw_loopback_ip(host):
        return False
    if headers:
        xff = None
        for key, val in headers.items():
            if str(key).lower() == "x-forwarded-for":
                xff = val
                break
        if xff and str(xff).strip():
            # Trust only the rightmost hop appended by the local reverse proxy.
            proxy_hop = str(xff).split(",")[-1].strip()
            if not _is_raw_loopback_ip(proxy_hop):
                return False
    return True


def _normalize_raw_ip(raw_host: Optional[str]) -> str:
    clean = (raw_host or "").strip()
    if not clean:
        return ""
    if clean.startswith("[") and clean.endswith("]"):
        clean = clean[1:-1].strip()
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return ""
    v4_mapped = getattr(addr, "ipv4_mapped", None)
    if v4_mapped is not None:
        return str(v4_mapped)
    return str(addr)


def _validate_private_lan_ip(raw_ip: str) -> str:
    norm = _normalize_raw_ip(raw_ip)
    if not norm:
        raise ValueError(f"Invalid IP address: '{raw_ip}'.")
    addr = ipaddress.ip_address(norm)
    if not (addr.is_private or addr.is_loopback or addr.is_link_local):
        raise ValueError("Only private home LAN or loopback IP addresses may be added.")
    return norm


def _effective_client_ip(
    client_host: Optional[str],
    headers: Optional[Mapping[str, str]] = None,
) -> str:
    # Only honor X-Forwarded-For when the TCP peer itself is a local reverse proxy on loopback,
    # taking the rightmost hop appended by that proxy. If a direct non-loopback peer sends
    # X-Forwarded-For, fail closed ("") so neither spoofing nor proxying can bypass PIN lock.
    if headers:
        for key, val in headers.items():
            if str(key).lower() == "x-forwarded-for" and str(val).strip():
                if _is_raw_loopback_ip(client_host):
                    last_hop = str(val).split(",")[-1].strip()
                    norm_hop = _normalize_raw_ip(last_hop)
                    return norm_hop
                return ""
    return _normalize_raw_ip(client_host)


def is_trusted_lan_host(
    conn: sqlite3.Connection,
    client_host: Optional[str],
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    eff = _effective_client_ip(client_host, headers)
    if not eff:
        return False
    rec = get_alpha_lock_record(conn)
    trusted_set = {item["ip"] for item in (rec.get("trusted_ips") or [])}
    return eff in trusted_set


def add_alpha_trusted_ip(
    conn: sqlite3.Connection,
    ip: str,
    label: str = "",
) -> Dict[str, Any]:
    norm_ip = _validate_private_lan_ip(ip)
    clean_label = (label or "").strip()[:60]
    rec = get_alpha_lock_record(conn)
    items = [item for item in (rec.get("trusted_ips") or []) if item["ip"] != norm_ip]
    items.append({"ip": norm_ip, "label": clean_label})
    rec["trusted_ips"] = items
    rec["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_alpha_lock_record(conn, rec)
    with _SESSION_LOCK:
        _TRUSTED_MANUAL_LOCK_IPS.discard(norm_ip)
    return rec


def remove_alpha_trusted_ip(conn: sqlite3.Connection, ip: str) -> Dict[str, Any]:
    norm_ip = _normalize_raw_ip(ip) or (ip or "").strip()
    rec = get_alpha_lock_record(conn)
    rec["trusted_ips"] = [item for item in (rec.get("trusted_ips") or []) if item["ip"] != norm_ip]
    rec["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_alpha_lock_record(conn, rec)
    with _SESSION_LOCK:
        _TRUSTED_MANUAL_LOCK_IPS.discard(norm_ip)
    return rec


def _is_alpha_unlocked_from_record(
    rec: Dict[str, Any],
    cookie_val: Optional[str],
    *,
    client_host: Optional[str] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    if not (rec.get("enabled") and rec.get("salt_b64") and rec.get("hash_b64")):
        return True
    if is_alpha_session_valid(cookie_val):
        return True
    if rec.get("bypass_localhost", True) and is_loopback_host(client_host, headers):
        with _SESSION_LOCK:
            manual_locked = _LOCALHOST_MANUAL_LOCK
        if not manual_locked:
            return True
    eff_ip = _effective_client_ip(client_host, headers)
    if eff_ip:
        trusted_set = {item["ip"] for item in (rec.get("trusted_ips") or [])}
        if eff_ip in trusted_set:
            with _SESSION_LOCK:
                manually_locked = eff_ip in _TRUSTED_MANUAL_LOCK_IPS
            if not manually_locked:
                return True
    return False


def is_alpha_unlocked_fast(
    cookie_val: Optional[str],
    *,
    client_host: Optional[str] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    """Fast middleware check that avoids opening SQLite on every request once cached."""
    db_key = _default_db_key()
    cached: Optional[Dict[str, Any]] = None
    if db_key:
        with _SESSION_LOCK:
            hit = _LOCK_RECORD_CACHE.get(db_key)
            if hit is not None:
                cached = {**hit, "trusted_ips": list(hit.get("trusted_ips") or [])}
    if cached is not None:
        return _is_alpha_unlocked_from_record(cached, cookie_val, client_host=client_host, headers=headers)
    conn = get_connection()
    try:
        return is_alpha_unlocked_for_cookie(conn, cookie_val, client_host=client_host, headers=headers)
    finally:
        conn.close()


def is_alpha_unlocked_for_cookie(
    conn: sqlite3.Connection,
    cookie_val: Optional[str],
    *,
    client_host: Optional[str] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    rec = get_alpha_lock_record(conn)
    return _is_alpha_unlocked_from_record(rec, cookie_val, client_host=client_host, headers=headers)


def is_alpha_api_path(path: str) -> bool:
    clean = (path or "").strip().lower()
    if not clean.startswith("/api/"):
        return False
    for prefix in _ALPHA_API_EXACT_OR_PREFIXES:
        if clean == prefix or clean.startswith(prefix + "/"):
            return True
    return False


def _client_key(request: Request) -> str:
    if request.client and request.client.host:
        return str(request.client.host)
    return "unknown"


def _check_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    with _SESSION_LOCK:
        recent = [ts for ts in _FAILED_ATTEMPTS.get(client_ip, []) if now - ts < _RATE_LIMIT_WINDOW_SEC]
        if recent:
            _FAILED_ATTEMPTS[client_ip] = recent
        else:
            _FAILED_ATTEMPTS.pop(client_ip, None)
        if len(recent) >= _RATE_LIMIT_MAX_ATTEMPTS:
            retry_sec = max(1, int(round(_RATE_LIMIT_WINDOW_SEC - (now - recent[0]))))
            raise HTTPException(
                status_code=429,
                detail=f"Too many failed PIN attempts. Try again in {retry_sec}s.",
            )


def _record_failed_attempt(client_ip: str) -> None:
    now = time.monotonic()
    with _SESSION_LOCK:
        recent = [ts for ts in _FAILED_ATTEMPTS.get(client_ip, []) if now - ts < _RATE_LIMIT_WINDOW_SEC]
        recent.append(now)
        _FAILED_ATTEMPTS[client_ip] = recent


def _clear_failed_attempts(client_ip: str) -> None:
    with _SESSION_LOCK:
        _FAILED_ATTEMPTS.pop(client_ip, None)


def _set_session_cookie(response: Response, token: str) -> None:
    # Omit max_age and expires intentionally so the cookie lasts only until browser close.
    response.set_cookie(
        key=ALPHA_SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=ALPHA_SESSION_COOKIE, path="/")


router = APIRouter(prefix="/api/alpha-lock", tags=["alpha-lock"])


class AlphaPinSetupRequest(BaseModel):
    pin: str
    current_pin: Optional[str] = None


class AlphaPinVerifyRequest(BaseModel):
    pin: str


class AlphaPinDisableRequest(BaseModel):
    current_pin: str


class AlphaLocalhostBypassRequest(BaseModel):
    enabled: bool


class AlphaTrustedIpRequest(BaseModel):
    ip: str
    label: str = ""


@router.get("/status")
def alpha_lock_status(request: Request):
    conn = get_connection()
    try:
        enabled = is_alpha_pin_enabled(conn)
        cookie_val = request.cookies.get(ALPHA_SESSION_COOKIE)
        unlocked = is_alpha_unlocked_for_cookie(
            conn,
            cookie_val,
            client_host=_client_key(request),
            headers=request.headers,
        )
        return {"enabled": enabled, "unlocked": unlocked}
    finally:
        conn.close()


@router.get("/settings")
def alpha_lock_settings(request: Request):
    conn = get_connection()
    try:
        rec = get_alpha_lock_record(conn)
        client_host = _client_key(request)
        eff_ip = _effective_client_ip(client_host, request.headers)
        unlocked = is_alpha_unlocked_for_cookie(
            conn,
            request.cookies.get(ALPHA_SESSION_COOKIE),
            client_host=client_host,
            headers=request.headers,
        )
        return {
            "enabled": is_alpha_pin_enabled(conn),
            "bypass_localhost": bool(rec.get("bypass_localhost", True)),
            "trusted_ips": list(rec.get("trusted_ips") or []) if unlocked else [],
            "client_ip": eff_ip,
        }
    finally:
        conn.close()


@router.post("/trusted-ips")
def alpha_lock_add_trusted_ip(payload: AlphaTrustedIpRequest, request: Request):
    conn = get_connection()
    try:
        cookie_val = request.cookies.get(ALPHA_SESSION_COOKIE)
        if not is_alpha_unlocked_for_cookie(
            conn,
            cookie_val,
            client_host=_client_key(request),
            headers=request.headers,
        ):
            raise HTTPException(status_code=423, detail="Alpha is locked.")
        try:
            rec = add_alpha_trusted_ip(conn, payload.ip, payload.label)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"trusted_ips": list(rec.get("trusted_ips") or [])}
    finally:
        conn.close()


@router.delete("/trusted-ips/{ip}")
def alpha_lock_remove_trusted_ip(ip: str, request: Request):
    conn = get_connection()
    try:
        cookie_val = request.cookies.get(ALPHA_SESSION_COOKIE)
        if not is_alpha_unlocked_for_cookie(
            conn,
            cookie_val,
            client_host=_client_key(request),
            headers=request.headers,
        ):
            raise HTTPException(status_code=423, detail="Alpha is locked.")
        rec = remove_alpha_trusted_ip(conn, ip)
        return {"trusted_ips": list(rec.get("trusted_ips") or [])}
    finally:
        conn.close()


@router.post("/localhost-bypass")
def alpha_lock_localhost_bypass(payload: AlphaLocalhostBypassRequest, request: Request):
    conn = get_connection()
    try:
        cookie_val = request.cookies.get(ALPHA_SESSION_COOKIE)
        if not is_alpha_unlocked_for_cookie(
            conn,
            cookie_val,
            client_host=_client_key(request),
            headers=request.headers,
        ):
            raise HTTPException(status_code=423, detail="Alpha is locked.")
        rec = set_alpha_localhost_bypass(conn, payload.enabled)
        return {
            "enabled": is_alpha_pin_enabled(conn),
            "bypass_localhost": bool(rec.get("bypass_localhost", True)),
        }
    finally:
        conn.close()


@router.post("/setup")
def alpha_lock_setup(payload: AlphaPinSetupRequest, request: Request, response: Response):
    client_ip = _client_key(request)
    conn = get_connection()
    try:
        if is_alpha_pin_enabled(conn):
            _check_rate_limit(client_ip)
            if not verify_alpha_pin(conn, payload.current_pin or ""):
                _record_failed_attempt(client_ip)
                raise HTTPException(status_code=403, detail="Current PIN is incorrect.")
            _clear_failed_attempts(client_ip)
        try:
            set_alpha_pin(conn, payload.pin)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        token = create_alpha_session()
        _set_session_cookie(response, token)
        return {"enabled": True, "unlocked": True}
    finally:
        conn.close()


@router.post("/unlock")
def alpha_lock_unlock(payload: AlphaPinVerifyRequest, request: Request, response: Response):
    global _LOCALHOST_MANUAL_LOCK
    client_ip = _client_key(request)
    conn = get_connection()
    try:
        if not is_alpha_pin_enabled(conn):
            return {"enabled": False, "unlocked": True}
        _check_rate_limit(client_ip)
        if not verify_alpha_pin(conn, payload.pin):
            _record_failed_attempt(client_ip)
            raise HTTPException(status_code=403, detail="Incorrect PIN.")
        _clear_failed_attempts(client_ip)
        eff_ip = _effective_client_ip(client_ip, request.headers)
        with _SESSION_LOCK:
            _LOCALHOST_MANUAL_LOCK = False
            if eff_ip:
                _TRUSTED_MANUAL_LOCK_IPS.discard(eff_ip)
        token = create_alpha_session()
        _set_session_cookie(response, token)
        return {"enabled": True, "unlocked": True}
    finally:
        conn.close()


@router.post("/lock")
def alpha_lock_now(request: Request, response: Response):
    global _LOCALHOST_MANUAL_LOCK
    revoke_alpha_session(request.cookies.get(ALPHA_SESSION_COOKIE))
    _clear_session_cookie(response)
    if is_loopback_host(_client_key(request), request.headers):
        with _SESSION_LOCK:
            _LOCALHOST_MANUAL_LOCK = True
    conn = get_connection()
    try:
        eff_ip = _effective_client_ip(_client_key(request), request.headers)
        if eff_ip and is_trusted_lan_host(conn, _client_key(request), request.headers):
            with _SESSION_LOCK:
                _TRUSTED_MANUAL_LOCK_IPS.add(eff_ip)
        enabled = is_alpha_pin_enabled(conn)
        return {"enabled": enabled, "unlocked": not enabled}
    finally:
        conn.close()


@router.post("/disable")
def alpha_lock_disable(payload: AlphaPinDisableRequest, request: Request, response: Response):
    client_ip = _client_key(request)
    conn = get_connection()
    try:
        if is_alpha_pin_enabled(conn):
            _check_rate_limit(client_ip)
            if not verify_alpha_pin(conn, payload.current_pin):
                _record_failed_attempt(client_ip)
                raise HTTPException(status_code=403, detail="Current PIN is incorrect.")
            _clear_failed_attempts(client_ip)
        disable_alpha_pin(conn)
        _clear_session_cookie(response)
        return {"enabled": False, "unlocked": True}
    finally:
        conn.close()
