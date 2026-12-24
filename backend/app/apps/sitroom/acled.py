from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import logging
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse
import zipfile

from bs4 import BeautifulSoup
import openpyxl
import requests

logger = logging.getLogger(__name__)

ACLED_LOGIN_URL = "https://acleddata.com/user/login"
ACLED_AGGREGATED_INDEX_URL = "https://acleddata.com/conflict-data/download-data-files/aggregated-data"

ACLED_REGIONAL_DATASETS: List[Dict[str, str]] = [
    {
        "slug": "us_canada",
        "label": "US & Canada",
        "url": "https://acleddata.com/aggregated/aggregated-data-united-states-canada",
        "default_theater": "us_domestic",
    },
    {
        "slug": "middle_east",
        "label": "Middle East",
        "url": "https://acleddata.com/aggregated/aggregated-data-middle-east",
        "default_theater": "iran_me",
    },
    {
        "slug": "europe_central_asia",
        "label": "Europe & Central Asia",
        "url": "https://acleddata.com/aggregated/aggregated-data-europe-and-central-asia",
        "default_theater": "ukraine",
    },
    {
        "slug": "asia_pacific",
        "label": "Asia-Pacific",
        "url": "https://acleddata.com/aggregated/aggregated-data-asia-pacific",
        "default_theater": "indo_pacific",
    },
    {
        "slug": "africa",
        "label": "Africa",
        "url": "https://acleddata.com/aggregated/aggregated-data-africa",
        "default_theater": "africa_other",
    },
    {
        "slug": "latin_america",
        "label": "Latin America & Caribbean",
        "url": "https://acleddata.com/aggregated/aggregated-data-latin-america-caribbean",
        "default_theater": "americas_latam",
    },
]

_DATASET_BY_SLUG: Dict[str, Dict[str, str]] = {d["slug"]: d for d in ACLED_REGIONAL_DATASETS}
_DEFAULT_REGION_SLUGS: List[str] = [d["slug"] for d in ACLED_REGIONAL_DATASETS]

_ACLED_SYNC_LOCK = threading.Lock()
_REGION_REQUEST_DELAY_S = 1.5
_COOLDOWN_CACHE_KEY = "acled_cooldown_until"

_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

_THEATER_COUNTRY_ALIASES: Dict[str, str] = {
    # us_domestic
    "united states": "us_domestic",
    "united states of america": "us_domestic",
    "usa": "us_domestic",
    "u.s.": "us_domestic",
    "puerto rico": "us_domestic",
    # iran_me
    "iran": "iran_me",
    "israel": "iran_me",
    "palestine": "iran_me",
    "palestinian territories": "iran_me",
    "gaza": "iran_me",
    "west bank": "iran_me",
    "lebanon": "iran_me",
    "syria": "iran_me",
    "iraq": "iran_me",
    "yemen": "iran_me",
    "jordan": "iran_me",
    "oman": "iran_me",
    "saudi arabia": "iran_me",
    "bahrain": "iran_me",
    "qatar": "iran_me",
    "kuwait": "iran_me",
    "united arab emirates": "iran_me",
    # ukraine
    "ukraine": "ukraine",
    "russia": "ukraine",
    "russian federation": "ukraine",
    "belarus": "ukraine",
    "moldova": "ukraine",
    "poland": "ukraine",
    "romania": "ukraine",
    "georgia": "ukraine",
    # korea
    "north korea": "korea",
    "democratic people's republic of korea": "korea",
    "korea, democratic people's republic of": "korea",
    "south korea": "korea",
    "republic of korea": "korea",
    "korea": "korea",
    # indo_pacific
    "taiwan": "indo_pacific",
    "china": "indo_pacific",
    "philippines": "indo_pacific",
    "japan": "indo_pacific",
    "vietnam": "indo_pacific",
    "myanmar": "indo_pacific",
    "india": "indo_pacific",
    "pakistan": "indo_pacific",
    "thailand": "indo_pacific",
    "indonesia": "indo_pacific",
    "malaysia": "indo_pacific",
    "bangladesh": "indo_pacific",
    # africa_other
    "sudan": "africa_other",
    "south sudan": "africa_other",
    "somalia": "africa_other",
    "ethiopia": "africa_other",
    "mali": "africa_other",
    "niger": "africa_other",
    "burkina faso": "africa_other",
    "congo": "africa_other",
    "democratic republic of congo": "africa_other",
    "democratic republic of the congo": "africa_other",
    "chad": "africa_other",
    "nigeria": "africa_other",
    "kenya": "africa_other",
    "libya": "africa_other",
    "egypt": "africa_other",
    "mozambique": "africa_other",
    # americas_latam
    "venezuela": "americas_latam",
    "guyana": "americas_latam",
    "colombia": "americas_latam",
    "ecuador": "americas_latam",
    "haiti": "americas_latam",
    "mexico": "americas_latam",
    "peru": "americas_latam",
    "bolivia": "americas_latam",
    "panama": "americas_latam",
    "brazil": "americas_latam",
    "argentina": "americas_latam",
    "chile": "americas_latam",
    "guatemala": "americas_latam",
    "honduras": "americas_latam",
    "el salvador": "americas_latam",
    "nicaragua": "americas_latam",
    "cuba": "americas_latam",
}

_US_STATE_NAME_TO_CODE: Dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA",
    "kansas": "KS", "kentucky": "KY", "louisiana": "LA", "maine": "ME",
    "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE",
    "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM",
    "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH",
    "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "puerto rico": "PR",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}

_US_COUNTRY_NAMES = {"united states", "united states of america", "usa", "u.s."}

_VIOLENT_KEYWORDS = (
    "battle",
    "explosion",
    "remote violence",
    "violence against civilians",
    "riot",
    "mob",
    "attack",
    "armed clash",
    "air/drone strike",
    "shelling",
    "excessive force",
)


class AcledAuthError(Exception):
    """Raised when myACLED authentication fails or requires interactive verification."""


class AcledAntiBotError(Exception):
    """Raised when ACLED presents a CAPTCHA or bot-challenge page (never bypassed)."""


class AcledRateLimitError(Exception):
    """Raised when ACLED responds with HTTP 429 or 503."""

    def __init__(self, message: str, retry_after: int = 1800) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AcledFetchError(Exception):
    """Raised when downloading or locating the regional aggregated file fails."""


def _invalidate_related_caches() -> None:
    try:
        from .domestic_intel import invalidate_domestic_intel_caches

        invalidate_domestic_intel_caches()
    except Exception:
        pass
    try:
        from .crosscheck import invalidate_crosscheck_caches

        invalidate_crosscheck_caches()
    except Exception:
        pass


def _mask_email(email: str) -> str:
    clean = str(email or "").strip()
    if "@" not in clean:
        return (clean[:2] + "***") if len(clean) >= 2 else ""
    local, dom = clean.split("@", 1)
    masked_local = (local[:2] + "***") if len(local) > 2 else "***"
    return f"{masked_local}@{dom}"


def _stable_id(prefix: str, key: str) -> str:
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{digest}"


def map_country_to_theater(country: str, region: str = "", dataset_slug: str = "") -> str:
    """Map an ACLED country/region/dataset slug to one of Briefcase's tracked theaters."""
    c_low = str(country or "").strip().lower()
    if c_low in _THEATER_COUNTRY_ALIASES:
        return _THEATER_COUNTRY_ALIASES[c_low]

    if c_low == "canada":
        return "global"

    r_low = str(region or "").strip().lower()
    if "middle east" in r_low:
        return "iran_me"
    if "africa" in r_low:
        return "africa_other"
    if "latin america" in r_low or "caribbean" in r_low or "south america" in r_low or "central america" in r_low:
        return "americas_latam"
    if "east asia" in r_low or "southeast asia" in r_low or "south asia" in r_low or "oceania" in r_low:
        return "indo_pacific"
    if "europe" in r_low or "caucasus" in r_low or "central asia" in r_low:
        return "ukraine"

    ds = _DATASET_BY_SLUG.get(str(dataset_slug or "").strip())
    if ds:
        if ds["slug"] == "us_canada":
            return "global"
        return ds["default_theater"]
    return "global"


def _normalize_regions(regions: Optional[List[str]]) -> List[str]:
    if regions is None:
        return list(_DEFAULT_REGION_SLUGS)
    valid = [str(r).strip() for r in regions if str(r).strip() in _DATASET_BY_SLUG]
    seen: List[str] = []
    for r in valid:
        if r not in seen:
            seen.append(r)
    return seen


def _get_cooldown_until(conn: sqlite3.Connection) -> Optional[str]:
    try:
        row = conn.execute(
            "SELECT payload_json FROM sitroom_snapshot_cache WHERE cache_key = ?",
            (_COOLDOWN_CACHE_KEY,),
        ).fetchone()
        if not row:
            return None
        val = str(json.loads(row["payload_json"]) or "").strip()
        if not val:
            return None
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt <= datetime.now(timezone.utc):
            return None
        return dt.isoformat()
    except Exception:
        return None


def _set_cooldown(conn: sqlite3.Connection, seconds: int) -> str:
    clamped = max(300, min(86400, int(seconds or 1800)))
    until = (datetime.now(timezone.utc) + timedelta(seconds=clamped)).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO sitroom_snapshot_cache (cache_key, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            updated_at = excluded.updated_at
        """,
        (_COOLDOWN_CACHE_KEY, json.dumps(until), now),
    )
    conn.commit()
    return until


def _parse_retry_after(header_val: Optional[str], default_s: int = 1800) -> int:
    if not header_val:
        return default_s
    s = str(header_val).strip()
    try:
        return max(300, min(86400, int(float(s))))
    except Exception:
        return default_s


def _has_antibot_gate(html_text: str) -> bool:
    return bool(
        re.search(
            r"cf-challenge|challenge-platform|cf-turnstile|g-recaptcha|h-captcha|verify you are human",
            str(html_text or ""),
            re.IGNORECASE,
        )
    )


def _get_db_summary(conn: sqlite3.Connection) -> Dict[str, Any]:
    try:
        agg = conn.execute(
            "SELECT COUNT(*) AS cnt, MAX(week) AS latest_week FROM sitroom_acled_weekly"
        ).fetchone()
        row_count = int(agg["cnt"] or 0) if agg else 0
        latest_week = str(agg["latest_week"] or "") if agg and agg["latest_week"] else None
        reg_rows = conn.execute(
            """
            SELECT dataset_slug, COUNT(*) AS cnt, MAX(week) AS latest_week
            FROM sitroom_acled_weekly
            GROUP BY dataset_slug
            """
        ).fetchall()
        region_counts: Dict[str, int] = {}
        for rr in reg_rows:
            slug = str(rr["dataset_slug"] or "unknown").strip() or "unknown"
            region_counts[slug] = int(rr["cnt"] or 0)
        return {
            "row_count": row_count,
            "latest_week": latest_week,
            "region_counts": region_counts,
        }
    except Exception:
        return {"row_count": 0, "latest_week": None, "region_counts": {}}


def _load_raw_provider_cfg(conn: sqlite3.Connection) -> Tuple[Dict[str, Any], Optional[str]]:
    row = conn.execute(
        "SELECT config_json, updated_at FROM sitroom_provider_config WHERE provider = 'acled'"
    ).fetchone()
    if not row:
        return {}, None
    try:
        cfg = json.loads(row["config_json"])
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    return cfg, row["updated_at"]


def _persist_sync_metadata(
    conn: sqlite3.Connection,
    status: str,
    message: str,
) -> None:
    cfg, _ = _load_raw_provider_cfg(conn)
    now = datetime.now(timezone.utc).isoformat()
    cfg["last_sync_at"] = now
    cfg["last_sync_status"] = status
    cfg["last_sync_message"] = str(message or "")[:400]
    if "regions" not in cfg:
        cfg["regions"] = list(_DEFAULT_REGION_SLUGS)
    if "auto_sync_enabled" not in cfg:
        cfg["auto_sync_enabled"] = False
    conn.execute(
        """
        INSERT INTO sitroom_provider_config (provider, config_json, updated_at)
        VALUES ('acled', ?, ?)
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = excluded.updated_at
        """,
        (json.dumps(cfg), now),
    )
    conn.commit()


def get_acled_config(conn: sqlite3.Connection, include_secret: bool = False) -> Dict[str, Any]:
    cfg, updated_at = _load_raw_provider_cfg(conn)
    email = str(cfg.get("email") or "").strip()
    password = str(cfg.get("password") or "").strip()
    api_key = str(cfg.get("api_key") or "").strip()

    has_password = bool(password)
    has_api_key = bool(api_key)

    if email and has_password:
        auth_mode = "myacled_web"
        configured = True
    elif email and has_api_key:
        auth_mode = "legacy_api"
        configured = True
    else:
        auth_mode = "none"
        configured = False

    regions = cfg.get("regions")
    if isinstance(regions, list):
        clean_regions = _normalize_regions([str(x) for x in regions])
    else:
        clean_regions = list(_DEFAULT_REGION_SLUGS)

    stats = _get_db_summary(conn)
    out: Dict[str, Any] = {
        "configured": configured,
        "auth_mode": auth_mode,
        "email_masked": _mask_email(email) if email else "",
        "has_password": has_password,
        "has_api_key": has_api_key,
        "regions": clean_regions,
        "auto_sync_enabled": bool(cfg.get("auto_sync_enabled", False)),
        "row_count": stats["row_count"],
        "latest_week": stats["latest_week"],
        "region_counts": stats["region_counts"],
        "last_sync_at": cfg.get("last_sync_at"),
        "last_sync_status": cfg.get("last_sync_status"),
        "last_sync_message": cfg.get("last_sync_message"),
        "cooldown_until": _get_cooldown_until(conn),
        "available_regions": [
            {"slug": d["slug"], "label": d["label"], "url": d["url"], "default_theater": d["default_theater"]}
            for d in ACLED_REGIONAL_DATASETS
        ],
        "updated_at": updated_at,
    }
    if include_secret:
        out["email"] = email
        out["password"] = password
        out["api_key"] = api_key
    return out


def save_acled_config(
    conn: sqlite3.Connection,
    email: str = "",
    api_key: str = "",
    password: str = "",
    regions: Optional[List[str]] = None,
    auto_sync_enabled: Optional[bool] = None,
) -> Dict[str, Any]:
    clean_email = str(email or "").strip()
    clean_key = str(api_key or "").strip()
    clean_pass = str(password or "").strip()
    now = datetime.now(timezone.utc).isoformat()

    existing_cfg, _ = _load_raw_provider_cfg(conn)

    # Full clear when all credentials are explicitly empty and no settings fields are specified.
    if (
        not clean_email
        and not clean_key
        and not clean_pass
        and regions is None
        and auto_sync_enabled is None
    ):
        conn.execute("DELETE FROM sitroom_provider_config WHERE provider = 'acled'")
        conn.commit()
        _invalidate_related_caches()
        return get_acled_config(conn, include_secret=False)

    # Updating regions/auto-sync/email while preserving existing stored secret if secret inputs omitted.
    final_email = clean_email or str(existing_cfg.get("email") or "").strip()
    final_pass = clean_pass if clean_pass else ("" if clean_key else str(existing_cfg.get("password") or "").strip())
    final_key = clean_key if clean_key else ("" if clean_pass else str(existing_cfg.get("api_key") or "").strip())

    # If caller explicitly provided only email (no password, no api_key, and nothing already stored) raise clear error.
    if clean_email and not (final_pass or final_key):
        raise ValueError("Enter your myACLED password or API key alongside your email (or clear all fields).")
    if (final_pass or final_key) and not final_email:
        raise ValueError("ACLED account email is required.")

    final_regions = (
        _normalize_regions(regions)
        if regions is not None
        else _normalize_regions(existing_cfg.get("regions") if isinstance(existing_cfg.get("regions"), list) else None)
    )
    final_auto_sync = (
        bool(auto_sync_enabled)
        if auto_sync_enabled is not None
        else bool(existing_cfg.get("auto_sync_enabled", False))
    )

    payload: Dict[str, Any] = {
        "email": final_email,
        "password": final_pass,
        "api_key": final_key,
        "regions": final_regions,
        "auto_sync_enabled": final_auto_sync,
        "last_sync_at": existing_cfg.get("last_sync_at"),
        "last_sync_status": existing_cfg.get("last_sync_status"),
        "last_sync_message": existing_cfg.get("last_sync_message"),
    }
    conn.execute(
        """
        INSERT INTO sitroom_provider_config (provider, config_json, updated_at)
        VALUES ('acled', ?, ?)
        ON CONFLICT(provider) DO UPDATE SET
            config_json = excluded.config_json,
            updated_at = excluded.updated_at
        """,
        (json.dumps(payload), now),
    )
    conn.commit()
    _invalidate_related_caches()
    return get_acled_config(conn, include_secret=False)


# ---------------------------------------------------------------------------
# myACLED Drupal Web Session & Regional File Download
# ---------------------------------------------------------------------------

def _login_myacled(session: requests.Session, email: str, password: str) -> None:
    resp = session.get(ACLED_LOGIN_URL, headers=_REQUEST_HEADERS, timeout=25)
    resp.encoding = "utf-8"
    if resp.status_code in (429, 503):
        ra = _parse_retry_after(resp.headers.get("Retry-After"), 1800)
        raise AcledRateLimitError(f"ACLED login returned HTTP {resp.status_code}; cooling down {ra}s.", retry_after=ra)
    if _has_antibot_gate(resp.text):
        raise AcledAntiBotError(
            "ACLED login page presented a CAPTCHA or Cloudflare anti-bot challenge; use manual CSV/XLSX upload."
        )
    if resp.status_code != 200:
        raise AcledAuthError(f"Unable to load ACLED login form (HTTP {resp.status_code}).")

    soup = BeautifulSoup(resp.text, "html.parser")
    form = soup.find("form", id="user-login-form") or soup.find("form", class_=re.compile(r"user-login-form"))
    if not form:
        raise AcledAuthError("Could not locate Drupal login form on acleddata.com/user/login.")

    form_data: Dict[str, str] = {}
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "").lower()
        if itype in ("hidden", "submit"):
            form_data[name] = str(inp.get("value") or "")
    form_data["name"] = email
    form_data["pass"] = password
    form_data.setdefault("form_id", "user_login_form")
    form_data.setdefault("op", "Log in")
    form_data["url"] = ""  # Drupal honeypot must remain blank

    action = str(form.get("action") or "/user/login").strip()
    post_url = urljoin(ACLED_LOGIN_URL, action)
    post_resp = session.post(
        post_url,
        data=form_data,
        headers={**_REQUEST_HEADERS, "Referer": ACLED_LOGIN_URL},
        allow_redirects=True,
        timeout=30,
    )
    post_resp.encoding = "utf-8"

    if post_resp.status_code in (429, 503):
        ra = _parse_retry_after(post_resp.headers.get("Retry-After"), 1800)
        raise AcledRateLimitError(
            f"ACLED login POST returned HTTP {post_resp.status_code}; cooling down {ra}s.",
            retry_after=ra,
        )
    if _has_antibot_gate(post_resp.text):
        raise AcledAntiBotError(
            "ACLED login submission triggered a CAPTCHA or anti-bot gate; use manual CSV/XLSX upload."
        )

    body_low = (post_resp.text or "").lower()
    if any(
        marker in body_low
        for marker in (
            "unrecognized username or password",
            "too many failed login attempts",
            "have not activated your account",
            "two-factor authentication",
            "enter the verification code",
            "tfa code",
        )
    ):
        raise AcledAuthError("myACLED login rejected credentials or requires verification.")

    if "messages--error" in body_low:
        raise AcledAuthError("myACLED login returned a form error; verify your email and password.")

    final_path = urlparse(post_resp.url).path.rstrip("/")
    has_drupal_cookie = any(c.name.startswith(("SESS", "SSESS")) for c in session.cookies)
    if final_path == "/user/login" and not has_drupal_cookie:
        raise AcledAuthError("myACLED login did not establish a session (still on /user/login).")


def _extract_filename(headers: Dict[str, Any], url: str, default_slug: str) -> str:
    cd = str(headers.get("Content-Disposition") or headers.get("content-disposition") or "")
    m = re.search(r'filename\*?=UTF-8\'\'([^;\n]+)|filename="?([^";\n]+)"?', cd, re.IGNORECASE)
    if m:
        name = (m.group(1) or m.group(2) or "").strip()
        if name:
            return name
    path_name = urlparse(url).path.rsplit("/", 1)[-1].strip()
    if path_name and "." in path_name:
        return path_name
    ctype = str(headers.get("Content-Type") or headers.get("content-type") or "").lower()
    if "spreadsheet" in ctype or "excel" in ctype:
        return f"{default_slug}.xlsx"
    if "zip" in ctype:
        return f"{default_slug}.zip"
    return f"{default_slug}.csv"


def _is_binary_data_response(resp: requests.Response) -> bool:
    ctype = str(resp.headers.get("Content-Type") or "").lower()
    cd = str(resp.headers.get("Content-Disposition") or "").lower()
    url_low = str(resp.url or "").lower()
    if any(tok in ctype for tok in ("text/csv", "application/csv", "spreadsheet", "excel", "octet-stream", "zip")):
        return True
    if any(ext in cd for ext in (".csv", ".xlsx", ".zip")):
        return True
    if any(url_low.split("?", 1)[0].endswith(ext) for ext in (".csv", ".xlsx", ".zip")):
        return True
    return False


def _score_candidate_link(href: str, text: str) -> int:
    href_low = href.lower()
    text_low = text.lower()
    path_low = urlparse(href_low).path
    if any(bad in href_low for bad in ("/user/login", "/user/register", "javascript:", "mailto:")):
        return -100
    score = 0
    if path_low.endswith(".csv") or ".csv" in href_low:
        score += 120
    elif path_low.endswith(".xlsx") or ".xlsx" in href_low:
        score += 100
    elif path_low.endswith(".zip") or ".zip" in href_low:
        score += 80
    if any(tok in href_low for tok in ("/system/files/", "/sites/default/files/", "/media/", "/download")):
        score += 45
    if any(tok in text_low for tok in ("download", "csv", "xlsx", "excel", "aggregated")):
        score += 25
    return score


def _download_region_file(session: requests.Session, slug: str, url: str) -> Tuple[bytes, str]:
    resp = session.get(url, headers=_REQUEST_HEADERS, allow_redirects=True, timeout=45)
    if resp.status_code in (429, 503):
        ra = _parse_retry_after(resp.headers.get("Retry-After"), 1800)
        raise AcledRateLimitError(f"ACLED download rate-limited (HTTP {resp.status_code}) on {slug}.", retry_after=ra)
    if resp.status_code in (401, 403):
        raise AcledAuthError(f"ACLED rejected download for {slug} (HTTP {resp.status_code}); check account access.")

    if _is_binary_data_response(resp):
        return resp.content, _extract_filename(dict(resp.headers), resp.url, slug)

    resp.encoding = "utf-8"
    if _has_antibot_gate(resp.text):
        raise AcledAntiBotError(f"ACLED presented an anti-bot gate on {slug}; use manual CSV/XLSX upload.")

    soup = BeautifulSoup(resp.text, "html.parser")
    candidates: List[Tuple[int, str]] = []
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        if not href:
            continue
        resolved = urljoin(resp.url, href)
        text = a.get_text(" ", strip=True)
        sc = _score_candidate_link(resolved, text)
        if sc > 0:
            candidates.append((sc, resolved))

    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates:
        ctype = str(resp.headers.get("Content-Type") or "unknown")
        raise AcledFetchError(
            f"No CSV/XLSX download link found on {slug} (status={resp.status_code}, ctype={ctype})."
        )

    best_url = candidates[0][1]
    file_resp = session.get(best_url, headers={**_REQUEST_HEADERS, "Referer": resp.url}, allow_redirects=True, timeout=60)
    if file_resp.status_code in (429, 503):
        ra = _parse_retry_after(file_resp.headers.get("Retry-After"), 1800)
        raise AcledRateLimitError(
            f"ACLED file endpoint rate-limited (HTTP {file_resp.status_code}) on {slug}.",
            retry_after=ra,
        )
    if file_resp.status_code in (401, 403):
        raise AcledAuthError(f"ACLED rejected file fetch for {slug} (HTTP {file_resp.status_code}).")
    if file_resp.status_code != 200:
        raise AcledFetchError(f"File fetch failed on {slug} with HTTP {file_resp.status_code}.")

    ctype = str(file_resp.headers.get("Content-Type") or "").lower()
    if "text/html" in ctype and not _is_binary_data_response(file_resp):
        file_resp.encoding = "utf-8"
        if _has_antibot_gate(file_resp.text):
            raise AcledAntiBotError(f"Anti-bot gate encountered fetching {slug} file.")
        raise AcledFetchError(f"Expected CSV/XLSX file for {slug} but received HTML.")

    return file_resp.content, _extract_filename(dict(file_resp.headers), file_resp.url, slug)


# ---------------------------------------------------------------------------
# CSV / XLSX / ZIP Parser & SQLite Upsert
# ---------------------------------------------------------------------------

def _norm_header(h: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h or "").strip().lower()).strip("_")


def _parse_week_iso(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    s = str(val).strip()
    if not s:
        return None
    # Strip ISO timestamp suffix if present
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%d %B %Y", "%d %b %Y", "%m/%d/%Y", "%Y/%m/%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _to_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        if isinstance(val, (int, float)):
            return int(round(val))
        clean = str(val).replace(",", "").strip()
        if not clean:
            return default
        return int(round(float(clean)))
    except Exception:
        return default


def _to_float_opt(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        clean = str(val).replace(",", "").strip()
        if not clean:
            return None
        num = float(clean)
        if num != num:  # NaN check
            return None
        return num
    except Exception:
        return None


def _col_lookup(header_map: Dict[str, int], *aliases: str) -> Optional[int]:
    for alias in aliases:
        if alias in header_map:
            return header_map[alias]
    return None


def _rows_from_table(
    headers: List[Any],
    data_rows: Any,
    dataset_slug: str,
) -> List[Dict[str, Any]]:
    header_map: Dict[str, int] = {}
    for idx, h in enumerate(headers):
        nh = _norm_header(h)
        if nh and nh not in header_map:
            header_map[nh] = idx

    idx_week = _col_lookup(header_map, "week", "event_date", "date")
    idx_region = _col_lookup(header_map, "region")
    idx_country = _col_lookup(header_map, "country")
    idx_admin1 = _col_lookup(header_map, "admin1", "admin_1", "state", "province")
    idx_disorder = _col_lookup(header_map, "disorder_type", "disorder")
    idx_event_type = _col_lookup(header_map, "event_type")
    idx_sub_event = _col_lookup(header_map, "sub_event_type", "sub_event")
    idx_events = _col_lookup(header_map, "events", "event_count", "count")
    idx_fatalities = _col_lookup(header_map, "fatalities", "fatalities_count")
    idx_pop = _col_lookup(header_map, "population_exposure", "population_best", "population_exposed")
    idx_lat = _col_lookup(header_map, "centroid_latitude", "latitude", "lat")
    idx_lng = _col_lookup(header_map, "centroid_longitude", "longitude", "lon", "lng")

    if idx_week is None or idx_country is None:
        raise ValueError("ACLED file missing required 'week'/'event_date' or 'country' column.")

    parsed: List[Dict[str, Any]] = []
    for raw_row in data_rows:
        if not raw_row:
            continue
        row = list(raw_row)
        n = len(row)

        def _get(col_idx: Optional[int]) -> Any:
            if col_idx is None or col_idx >= n:
                return None
            return row[col_idx]

        week_iso = _parse_week_iso(_get(idx_week))
        country = str(_get(idx_country) or "").strip()
        if not week_iso or not country:
            continue

        region = str(_get(idx_region) or "").strip()
        admin1 = str(_get(idx_admin1) or "").strip()
        disorder_type = str(_get(idx_disorder) or "").strip()
        event_type = str(_get(idx_event_type) or "").strip()
        sub_event_type = str(_get(idx_sub_event) or event_type or "").strip()

        ev_count = _to_int(_get(idx_events), default=1) if idx_events is not None else 1
        fatalities = _to_int(_get(idx_fatalities), default=0)
        pop_exp = _to_int(_get(idx_pop), default=0)
        lat = _to_float_opt(_get(idx_lat))
        lng = _to_float_opt(_get(idx_lng))

        parsed.append(
            {
                "week": week_iso,
                "region": region,
                "country": country,
                "admin1": admin1,
                "disorder_type": disorder_type,
                "event_type": event_type,
                "sub_event_type": sub_event_type,
                "events": max(0, ev_count),
                "fatalities": max(0, fatalities),
                "population_exposure": max(0, pop_exp),
                "centroid_lat": lat,
                "centroid_lng": lng,
                "theater": map_country_to_theater(country, region=region, dataset_slug=dataset_slug),
                "dataset_slug": dataset_slug,
            }
        )
    return parsed


def _parse_csv_bytes(data: bytes, dataset_slug: str) -> List[Dict[str, Any]]:
    text = data.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    headers = next(reader, None)
    if not headers:
        return []
    return _rows_from_table(headers, reader, dataset_slug)


def _parse_xlsx_bytes(data: bytes, dataset_slug: str) -> List[Dict[str, Any]]:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        chosen_sheet = None
        chosen_headers: Optional[List[Any]] = None
        for name in wb.sheetnames:
            ws = wb[name]
            ws.reset_dimensions()
            it = ws.iter_rows(values_only=True)
            first_row = next(it, None)
            if not first_row:
                continue
            norms = {_norm_header(c) for c in first_row if c is not None}
            if ("week" in norms or "event_date" in norms or "date" in norms) and "country" in norms:
                chosen_sheet = ws
                chosen_headers = list(first_row)
                break
        if chosen_sheet is None or chosen_headers is None:
            raise ValueError("ACLED workbook does not contain a sheet with week/country columns.")

        chosen_sheet.reset_dimensions()
        it = chosen_sheet.iter_rows(values_only=True)
        next(it, None)  # skip header row already captured
        return _rows_from_table(chosen_headers, it, dataset_slug)
    finally:
        wb.close()


def parse_acled_aggregated_bytes(
    data: bytes,
    filename: str = "",
    dataset_slug: str = "",
    max_weeks: int = 52,
) -> List[Dict[str, Any]]:
    """Parse ACLED CSV, XLSX, or ZIP bytes, filter recent weeks, and deduplicate without summing population_exposure."""
    if not data:
        return []

    fname_low = str(filename or "").strip().lower()
    raw_rows: List[Dict[str, Any]] = []

    if fname_low.endswith(".zip") or data[:2] == b"PK" and not fname_low.endswith(".xlsx"):
        # Distinguish ZIP archive containing csv/xlsx vs plain XLSX (both start with PK)
        is_xlsx = False
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = zf.namelist()
                if any(n.lower().startswith("xl/") for n in names):
                    is_xlsx = True
                else:
                    target = next(
                        (n for n in names if n.lower().endswith(".csv")),
                        next((n for n in names if n.lower().endswith(".xlsx")), None),
                    )
                    if not target:
                        raise ValueError("ZIP archive contains no CSV or XLSX file.")
                    inner = zf.read(target)
                    return parse_acled_aggregated_bytes(
                        inner,
                        filename=target,
                        dataset_slug=dataset_slug,
                        max_weeks=max_weeks,
                    )
        except zipfile.BadZipFile:
            is_xlsx = False

        if is_xlsx:
            raw_rows = _parse_xlsx_bytes(data, dataset_slug)
        else:
            raw_rows = _parse_csv_bytes(data, dataset_slug)
    elif fname_low.endswith(".xlsx") or data[:2] == b"PK":
        raw_rows = _parse_xlsx_bytes(data, dataset_slug)
    else:
        raw_rows = _parse_csv_bytes(data, dataset_slug)

    if not raw_rows:
        return []

    max_week_str = max(r["week"] for r in raw_rows)
    if max_weeks > 0:
        max_dt = datetime.strptime(max_week_str, "%Y-%m-%d").date()
        cutoff_iso = (max_dt - timedelta(weeks=max_weeks)).isoformat()
        raw_rows = [r for r in raw_rows if r["week"] >= cutoff_iso]

    dedup: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for r in raw_rows:
        key = (r["week"], r["country"], r["admin1"], r["sub_event_type"])
        existing = dedup.get(key)
        if existing is None:
            dedup[key] = dict(r)
        else:
            existing["events"] += r["events"]
            existing["fatalities"] += r["fatalities"]
            # ACLED rule: NEVER sum population_exposure — always take MAX
            existing["population_exposure"] = max(existing["population_exposure"], r["population_exposure"])
            if existing["centroid_lat"] is None and r["centroid_lat"] is not None:
                existing["centroid_lat"] = r["centroid_lat"]
            if existing["centroid_lng"] is None and r["centroid_lng"] is not None:
                existing["centroid_lng"] = r["centroid_lng"]
            if not existing["event_type"] and r["event_type"]:
                existing["event_type"] = r["event_type"]
            if not existing["disorder_type"] and r["disorder_type"]:
                existing["disorder_type"] = r["disorder_type"]
            if not existing["region"] and r["region"]:
                existing["region"] = r["region"]

    return list(dedup.values())


def import_acled_bytes(
    conn: sqlite3.Connection,
    data: bytes,
    filename: str = "",
    dataset_slug: str = "manual_upload",
    max_weeks: int = 52,
) -> Dict[str, Any]:
    rows = parse_acled_aggregated_bytes(
        data,
        filename=filename,
        dataset_slug=dataset_slug,
        max_weeks=max_weeks,
    )
    now = datetime.now(timezone.utc).isoformat()
    params = [
        (
            r["week"],
            r["region"],
            r["country"],
            r["admin1"],
            r["disorder_type"],
            r["event_type"],
            r["sub_event_type"],
            r["events"],
            r["fatalities"],
            r["population_exposure"],
            r["centroid_lat"],
            r["centroid_lng"],
            r["theater"],
            r["dataset_slug"],
            now,
        )
        for r in rows
    ]
    if params:
        conn.executemany(
            """
            INSERT OR REPLACE INTO sitroom_acled_weekly (
                week, region, country, admin1, disorder_type, event_type, sub_event_type,
                events, fatalities, population_exposure, centroid_lat, centroid_lng,
                theater, dataset_slug, imported_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            params,
        )
        conn.commit()

    weeks = sorted({r["week"] for r in rows})
    countries = {r["country"] for r in rows}
    latest_week = weeks[-1] if weeks else None
    msg = f"Imported {len(rows)} rows ({len(weeks)} weeks, latest {latest_week or 'n/a'}) from {filename or dataset_slug}."
    _persist_sync_metadata(conn, "ok", msg)
    _invalidate_related_caches()

    return {
        "imported_rows": len(rows),
        "weeks_covered": len(weeks),
        "latest_week": latest_week,
        "countries_count": len(countries),
        "filename": filename or f"{dataset_slug}.csv",
        "dataset_slug": dataset_slug,
    }


def sync_acled_aggregated(
    conn: sqlite3.Connection,
    regions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Authenticate once with saved myACLED credentials and sync selected regional aggregated files."""
    if not _ACLED_SYNC_LOCK.acquire(blocking=False):
        raise RuntimeError("An ACLED sync is already in progress.")

    try:
        cooldown_until = _get_cooldown_until(conn)
        if cooldown_until:
            return {
                "status": "rate_limited",
                "message": f"ACLED rate-limit cooldown active until {cooldown_until}.",
                "imported_rows": 0,
                "latest_week": _get_db_summary(conn)["latest_week"],
                "cooldown_until": cooldown_until,
                "regions": [],
            }

        cfg = get_acled_config(conn, include_secret=True)
        if cfg.get("auth_mode") != "myacled_web" or not cfg.get("email") or not cfg.get("password"):
            raise ValueError("Save your myACLED email and password first before running Web Sync.")

        target_slugs = _normalize_regions(regions if regions is not None else cfg.get("regions"))
        if not target_slugs:
            raise ValueError("Select at least one ACLED region to sync.")

        session = requests.Session()
        try:
            _login_myacled(session, cfg["email"], cfg["password"])
        except AcledRateLimitError as exc:
            cd = _set_cooldown(conn, exc.retry_after)
            _persist_sync_metadata(conn, "rate_limited", str(exc))
            return {
                "status": "rate_limited",
                "message": str(exc),
                "imported_rows": 0,
                "latest_week": _get_db_summary(conn)["latest_week"],
                "cooldown_until": cd,
                "regions": [],
            }
        except AcledAntiBotError as exc:
            _persist_sync_metadata(conn, "anti_bot_blocked", str(exc))
            return {
                "status": "anti_bot_blocked",
                "message": str(exc),
                "imported_rows": 0,
                "latest_week": _get_db_summary(conn)["latest_week"],
                "cooldown_until": None,
                "regions": [],
            }
        except AcledAuthError as exc:
            _persist_sync_metadata(conn, "auth_error", str(exc))
            return {
                "status": "auth_error",
                "message": str(exc),
                "imported_rows": 0,
                "latest_week": _get_db_summary(conn)["latest_week"],
                "cooldown_until": None,
                "regions": [],
            }

        results: List[Dict[str, Any]] = []
        total_rows = 0
        latest_overall: Optional[str] = None
        any_error = False

        for idx, slug in enumerate(target_slugs):
            if idx > 0 and _REGION_REQUEST_DELAY_S > 0:
                time.sleep(_REGION_REQUEST_DELAY_S)
            ds = _DATASET_BY_SLUG[slug]
            try:
                raw_bytes, fname = _download_region_file(session, slug, ds["url"])
                imp = import_acled_bytes(conn, raw_bytes, filename=fname, dataset_slug=slug)
                total_rows += imp["imported_rows"]
                if imp["latest_week"] and (latest_overall is None or imp["latest_week"] > latest_overall):
                    latest_overall = imp["latest_week"]
                results.append(
                    {
                        "slug": slug,
                        "label": ds["label"],
                        "status": "ok",
                        "imported_rows": imp["imported_rows"],
                        "latest_week": imp["latest_week"],
                        "message": f"{imp['imported_rows']} rows ({fname})",
                    }
                )
            except AcledRateLimitError as exc:
                cd = _set_cooldown(conn, exc.retry_after)
                results.append(
                    {
                        "slug": slug,
                        "label": ds["label"],
                        "status": "rate_limited",
                        "imported_rows": 0,
                        "latest_week": None,
                        "message": str(exc),
                    }
                )
                msg = f"Rate-limited on {ds['label']}; cooldown active until {cd}."
                _persist_sync_metadata(conn, "rate_limited", msg)
                return {
                    "status": "rate_limited",
                    "message": msg,
                    "imported_rows": total_rows,
                    "latest_week": latest_overall or _get_db_summary(conn)["latest_week"],
                    "cooldown_until": cd,
                    "regions": results,
                }
            except AcledAntiBotError as exc:
                results.append(
                    {
                        "slug": slug,
                        "label": ds["label"],
                        "status": "anti_bot_blocked",
                        "imported_rows": 0,
                        "latest_week": None,
                        "message": str(exc),
                    }
                )
                _persist_sync_metadata(conn, "anti_bot_blocked", str(exc))
                return {
                    "status": "anti_bot_blocked",
                    "message": str(exc),
                    "imported_rows": total_rows,
                    "latest_week": latest_overall or _get_db_summary(conn)["latest_week"],
                    "cooldown_until": None,
                    "regions": results,
                }
            except Exception as exc:
                any_error = True
                logger.debug("ACLED region sync failed (%s): %s", slug, exc)
                results.append(
                    {
                        "slug": slug,
                        "label": ds["label"],
                        "status": "error",
                        "imported_rows": 0,
                        "latest_week": None,
                        "message": str(exc)[:240],
                    }
                )

        ok_count = sum(1 for r in results if r["status"] == "ok")
        if ok_count == len(results):
            final_status = "ok"
            final_msg = f"Synced {ok_count}/{len(results)} regions ({total_rows} rows; latest {latest_overall or 'n/a'})."
        elif ok_count > 0 or any_error:
            final_status = "partial" if ok_count > 0 else "error"
            first_err = next((r for r in results if r["status"] != "ok"), None)
            err_detail = (
                f" First error ({first_err['label']}): {first_err['message']}"
                if first_err
                else ""
            )
            final_msg = f"Synced {ok_count}/{len(results)} regions ({total_rows} rows).{err_detail}"
        else:
            final_status = "error"
            final_msg = "ACLED sync completed with errors."

        _persist_sync_metadata(conn, final_status, final_msg)
        _invalidate_related_caches()
        return {
            "status": final_status,
            "message": final_msg,
            "imported_rows": total_rows,
            "latest_week": latest_overall or _get_db_summary(conn)["latest_week"],
            "cooldown_until": _get_cooldown_until(conn),
            "regions": results,
        }
    finally:
        _ACLED_SYNC_LOCK.release()


# ---------------------------------------------------------------------------
# Briefcase Analytics Consumers: Domestic, Cross-Check, Map, AI SitRep
# ---------------------------------------------------------------------------

def get_acled_us_domestic_events(
    conn: sqlite3.Connection,
    now: datetime,
    days: int = 90,
) -> List[Dict[str, Any]]:
    """Return US Admin-1 weekly aggregated rows shaped for Domestic Intel Ground Truth."""
    try:
        max_row = conn.execute(
            """
            SELECT MAX(week) AS max_w
            FROM sitroom_acled_weekly
            WHERE LOWER(country) IN ('united states', 'united states of america', 'usa', 'u.s.')
            """
        ).fetchone()
    except Exception:
        return []

    if not max_row or not max_row["max_w"]:
        return []

    max_dt = datetime.strptime(str(max_row["max_w"])[:10], "%Y-%m-%d").date()
    # Compare against whichever is earlier so historical imports or live imports both populate cleanly up to 90d window
    ref_cutoff = min(now.date(), max_dt) - timedelta(days=days)
    rows = conn.execute(
        """
        SELECT week, admin1, disorder_type, event_type, sub_event_type,
               events, fatalities, population_exposure, centroid_lat, centroid_lng
        FROM sitroom_acled_weekly
        WHERE LOWER(country) IN ('united states', 'united states of america', 'usa', 'u.s.')
          AND week >= ?
        ORDER BY week DESC, fatalities DESC, events DESC
        LIMIT 120
        """,
        (ref_cutoff.isoformat(),),
    ).fetchall()

    out: List[Dict[str, Any]] = []
    for r in rows:
        sub = str(r["sub_event_type"] or r["event_type"] or "Demonstrations").strip()
        sub_low = sub.lower()
        fatalities = int(r["fatalities"] or 0)
        events_cnt = int(r["events"] or 0)
        pop_exp = int(r["population_exposure"] or 0)
        admin1 = str(r["admin1"] or "United States").strip()

        if "peaceful protest" in sub_low or "protest" in sub_low and "intervention" not in sub_low and "excessive" not in sub_low:
            cat, sev, sev_score, peaceful = "peaceful_protest", "moderate", min(48, 30 + min(15, events_cnt)), True
        elif "intervention" in sub_low:
            cat, sev, sev_score, peaceful = "protest_intervention", "elevated", min(70, 54 + min(12, events_cnt)), False
        elif any(k in sub_low for k in _VIOLENT_KEYWORDS) or fatalities > 0:
            cat = "violent_unrest"
            sev = "critical" if fatalities > 0 else "high"
            sev_score = 92 if fatalities > 0 else min(86, 74 + min(10, events_cnt))
            peaceful = False
        else:
            cat, sev, sev_score, peaceful = "peaceful_protest", "moderate", 34, True

        st_code = _US_STATE_NAME_TO_CODE.get(admin1.lower(), admin1[:2].upper() if len(admin1) >= 2 else "US")
        lat = float(r["centroid_lat"]) if r["centroid_lat"] is not None else 39.8283
        lng = float(r["centroid_lng"]) if r["centroid_lng"] is not None else -98.5795
        week_str = str(r["week"])[:10]

        summary = (
            f"Week of {week_str}: {events_cnt} event(s), {fatalities} fatalit(y/ies)"
            + (f", max {pop_exp:,} exposed" if pop_exp > 0 else "")
            + f" ({r['event_type'] or sub})."
        )
        out.append(
            {
                "id": _stable_id("acled_wk", f"{week_str}:{admin1}:{sub}"),
                "title": f"{sub} ({events_cnt}x): {admin1}",
                "category": cat,
                "severity": sev,
                "severity_score": sev_score,
                "lat": lat,
                "lng": lng,
                "city": admin1,
                "state": st_code,
                "actors": [str(r["event_type"] or r["disorder_type"] or "ACLED Aggregated")],
                "source": "ACLED",
                "url": "https://acleddata.com/aggregated/aggregated-data-united-states-canada",
                "published_at": f"{week_str}T12:00:00+00:00",
                "summary": summary,
                "peaceful": peaceful,
            }
        )
    return out


def get_acled_crosscheck_source(conn: sqlite3.Connection, theater_id: str) -> Optional[Dict[str, Any]]:
    """Compute ACLED weekly ground-truth external benchmark for Threat Cross-Check."""
    try:
        where_clause = "" if theater_id == "global" else "WHERE theater = ?"
        params: Tuple[Any, ...] = () if theater_id == "global" else (theater_id,)
        row_max = conn.execute(
            f"SELECT MAX(week) AS max_w FROM sitroom_acled_weekly {where_clause}",
            params,
        ).fetchone()
    except Exception:
        return None

    if not row_max or not row_max["max_w"]:
        return None

    max_w_str = str(row_max["max_w"])[:10]
    max_dt = datetime.strptime(max_w_str, "%Y-%m-%d").date()
    cut_4w = (max_dt - timedelta(weeks=3)).isoformat()  # inclusive 4 weekly buckets
    cut_12w = (max_dt - timedelta(weeks=11)).isoformat()

    rows = conn.execute(
        f"""
        SELECT week, country, admin1, disorder_type, event_type, sub_event_type, events, fatalities
        FROM sitroom_acled_weekly
        {where_clause + (" AND " if where_clause else "WHERE ")} week >= ?
        """,
        (*params, cut_12w),
    ).fetchall()

    if not rows:
        return None

    ev_4w = 0
    fat_4w = 0
    violent_4w = 0
    ev_prior_8w = 0
    hotspots: Dict[str, int] = {}

    for r in rows:
        wk = str(r["week"])[:10]
        ev = int(r["events"] or 0)
        fat = int(r["fatalities"] or 0)
        txt = f"{r['disorder_type']} {r['event_type']} {r['sub_event_type']}".lower()
        is_violent = any(k in txt for k in _VIOLENT_KEYWORDS) or fat > 0

        if wk >= cut_4w:
            ev_4w += ev
            fat_4w += fat
            if is_violent:
                violent_4w += ev
            spot = f"{r['admin1']}, {r['country']}" if r["admin1"] else str(r["country"])
            hotspots[spot] = hotspots.get(spot, 0) + ev
        else:
            ev_prior_8w += ev

    avg_prior_4w = (ev_prior_8w / 2.0) if ev_prior_8w > 0 else 0.0
    if avg_prior_4w > 0:
        trend_pct = ((ev_4w - avg_prior_4w) / avg_prior_4w) * 100.0
    else:
        trend_pct = 0.0

    violent_share = (violent_4w / max(1, ev_4w)) if ev_4w > 0 else 0.0
    fatality_comp = min(40.0, (fat_4w ** 0.5) * 4.5)
    volume_comp = min(30.0, (ev_4w ** 0.45) * 3.0)
    violence_comp = violent_share * 22.0
    trend_comp = max(-6.0, min(18.0, trend_pct * 0.25))
    score = int(round(max(10.0, min(98.0, 12.0 + fatality_comp + volume_comp + violence_comp + trend_comp))))

    top_spot = max(hotspots.items(), key=lambda item: item[1])[0] if hotspots else "Theater-wide"
    trend_label = f"{trend_pct:+.0f}% vs 8w avg" if avg_prior_4w > 0 else "baseline"
    badge = f"{ev_4w} ev / {fat_4w} fat (4w)"
    summary = (
        f"ACLED 4w ({max_w_str}): {ev_4w:,} events, {fat_4w:,} fatalities ({trend_label}). "
        f"Top hotspot: {top_spot}."
    )
    return {
        "id": "acled_weekly",
        "name": "ACLED Weekly",
        "available": True,
        "score": score,
        "badge": badge,
        "summary": summary,
        "url": "https://acleddata.com/conflict-data/download-data-files/aggregated-data",
    }


def get_acled_map_points(
    conn: sqlite3.Connection,
    theater: str = "global",
    weeks: int = 4,
) -> Dict[str, Any]:
    """Return Admin-1 centroid hotspots aggregated across recent weeks (MAX population_exposure, never summed)."""
    weeks = max(1, min(52, int(weeks or 4)))
    where_clause = "" if theater == "global" else "WHERE theater = ?"
    params: Tuple[Any, ...] = () if theater == "global" else (theater,)
    try:
        row_max = conn.execute(
            f"SELECT MAX(week) AS max_w FROM sitroom_acled_weekly {where_clause}",
            params,
        ).fetchone()
    except Exception:
        row_max = None

    if not row_max or not row_max["max_w"]:
        return {
            "theater": theater,
            "weeks": weeks,
            "latest_week": None,
            "total_events": 0,
            "total_fatalities": 0,
            "points": [],
        }

    latest_week = str(row_max["max_w"])[:10]
    max_dt = datetime.strptime(latest_week, "%Y-%m-%d").date()
    curr_cutoff = (max_dt - timedelta(weeks=weeks - 1)).isoformat()
    prev_cutoff = (max_dt - timedelta(weeks=(weeks * 2) - 1)).isoformat()

    rows = conn.execute(
        f"""
        SELECT week, country, admin1, disorder_type, event_type, sub_event_type,
               events, fatalities, population_exposure, centroid_lat, centroid_lng, theater
        FROM sitroom_acled_weekly
        {where_clause + (" AND " if where_clause else "WHERE ")} week >= ?
        """,
        (*params, prev_cutoff),
    ).fetchall()

    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in rows:
        wk = str(r["week"])[:10]
        country = str(r["country"] or "").strip()
        admin1 = str(r["admin1"] or country).strip()
        ev = int(r["events"] or 0)
        fat = int(r["fatalities"] or 0)
        pop = int(r["population_exposure"] or 0)
        lat = r["centroid_lat"]
        lng = r["centroid_lng"]

        key = (country, admin1)
        slot = grouped.get(key)
        if slot is None:
            slot = {
                "country": country,
                "admin1": admin1,
                "theater": str(r["theater"] or "global"),
                "lat": float(lat) if lat is not None else None,
                "lng": float(lng) if lng is not None else None,
                "events": 0,
                "prev_events": 0,
                "fatalities": 0,
                "violent_events": 0,
                "demonstration_events": 0,
                "max_population_exposure": 0,
                "event_type_counts": {},
                "weeks_set": set(),
                "latest_week": wk,
            }
            grouped[key] = slot

        if slot["lat"] is None and lat is not None:
            slot["lat"] = float(lat)
        if slot["lng"] is None and lng is not None:
            slot["lng"] = float(lng)

        if wk >= curr_cutoff:
            slot["events"] += ev
            slot["fatalities"] += fat
            # CRITICAL ACLED invariant: take MAX(population_exposure), never SUM
            slot["max_population_exposure"] = max(slot["max_population_exposure"], pop)
            slot["weeks_set"].add(wk)
            if wk > slot["latest_week"]:
                slot["latest_week"] = wk

            etype = str(r["event_type"] or r["sub_event_type"] or "Events").strip()
            slot["event_type_counts"][etype] = slot["event_type_counts"].get(etype, 0) + ev

            txt = f"{r['disorder_type']} {r['event_type']} {r['sub_event_type']}".lower()
            if any(k in txt for k in _VIOLENT_KEYWORDS) or fat > 0:
                slot["violent_events"] += ev
            elif "protest" in txt or "demonstration" in txt:
                slot["demonstration_events"] += ev
        else:
            slot["prev_events"] += ev

    points: List[Dict[str, Any]] = []
    total_events = 0
    total_fatalities = 0

    for slot in grouped.values():
        if slot["events"] <= 0 or slot["lat"] is None or slot["lng"] is None:
            continue
        total_events += slot["events"]
        total_fatalities += slot["fatalities"]
        prev_ev = slot["prev_events"]
        trend_pct: Optional[float] = None
        if prev_ev > 0:
            trend_pct = round(((slot["events"] - prev_ev) / prev_ev) * 100.0, 1)
        top_etype = (
            max(slot["event_type_counts"].items(), key=lambda x: x[1])[0]
            if slot["event_type_counts"]
            else "Events"
        )
        points.append(
            {
                "id": _stable_id("acled_pt", f"{slot['country']}:{slot['admin1']}"),
                "country": slot["country"],
                "admin1": slot["admin1"],
                "theater": slot["theater"],
                "lat": slot["lat"],
                "lng": slot["lng"],
                "events": slot["events"],
                "fatalities": slot["fatalities"],
                "violent_events": slot["violent_events"],
                "demonstration_events": slot["demonstration_events"],
                "max_population_exposure": slot["max_population_exposure"],
                "top_event_type": top_etype,
                "latest_week": slot["latest_week"],
                "weeks_covered": len(slot["weeks_set"]),
                "trend_pct": trend_pct,
            }
        )

    points.sort(key=lambda p: (p["fatalities"] * 5 + p["events"]), reverse=True)
    return {
        "theater": theater,
        "weeks": weeks,
        "latest_week": latest_week,
        "total_events": total_events,
        "total_fatalities": total_fatalities,
        "points": points[:200],
    }


def get_acled_sitrep_context(conn: sqlite3.Connection, theater_id: str) -> str:
    """Return a concise ground-truth prompt block summarizing ACLED 4-week totals & top hotspots."""
    payload = get_acled_map_points(conn, theater=theater_id, weeks=4)
    pts = payload.get("points") or []
    if not pts or not payload.get("latest_week"):
        return ""
    lines = [
        f"- 4-Week Window Ending {payload['latest_week']}: "
        f"{payload['total_events']:,} total events, {payload['total_fatalities']:,} fatalities across {len(pts)} tracked Admin-1 regions."
    ]
    for pt in pts[:3]:
        trend_str = f", trend {pt['trend_pct']:+.1f}% vs prior 4w" if pt.get("trend_pct") is not None else ""
        pop_str = (
            f", max weekly exposure {pt['max_population_exposure']:,}"
            if pt.get("max_population_exposure")
            else ""
        )
        lines.append(
            f"- {pt['admin1']} ({pt['country']}): {pt['events']} events, {pt['fatalities']} fatalities, "
            f"top={pt['top_event_type']}{trend_str}{pop_str}."
        )
    return "\n".join(lines)
