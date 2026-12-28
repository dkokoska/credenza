from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlparse

import requests

from ...core.media_feeds import (
    _fetch_video_oembed,
    extract_video_id,
    parse_youtube_atom,
    resolve_youtube_channel,
)
from .db import (
    DEFAULT_REDIRECT_URI,
    get_effective_api_key,
    get_effective_oauth_client,
    get_setting,
    load_credenza_suite_channels,
    record_quota_usage,
    set_setting,
    set_settings_bulk,
    update_video_state,
    upsert_channel,
    upsert_video,
    utc_now_iso,
)

_YT_API_BASE = "https://www.googleapis.com/youtube/v3"
_OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
_OAUTH_SCOPE = "https://www.googleapis.com/auth/youtube"

_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
_ISO_DUR_RE = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
_CHAPTER_LINE_RE = re.compile(r"^\s*(?:[-*•]\s*)?((?:\d{1,2}:)?\d{1,2}:\d{2})\s*(?:[-–—:|]\s*|\s+)(.+?)\s*$")
_PLAYLIST_ID_RE = re.compile(r"^(PL|UU|FL|RD|OLAK5uy_)[A-Za-z0-9_-]{8,}$")
_OAUTH_REFRESH_LOCK = threading.Lock()


class YouTubeApiError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def parse_iso8601_duration(raw: Optional[str]) -> Optional[int]:
    if not raw:
        return None
    m = _ISO_DUR_RE.match(raw.strip())
    if not m:
        return None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    secs = int(m.group(4) or 0)
    return days * 86400 + hours * 3600 + mins * 60 + secs


def _detect_is_short(title: str, description: str, duration_sec: Optional[int], url: str = "") -> bool:
    if "/shorts/" in (url or "").lower():
        return True
    text_low = f"{title or ''} {description or ''}".lower()
    if duration_sec is not None:
        if 0 < duration_sec <= 62:
            return True
        if duration_sec <= 180 and "#shorts" in text_low:
            return True
        return False
    return "#shorts" in text_low


def _probe_is_short_urls(video_ids: List[str]) -> Dict[str, bool]:
    """Zero-quota HEAD probe against /shorts/{id}: HTTP 200 -> Short, 3xx redirect -> regular video."""
    if not video_ids or os.environ.get("CREDENZA_TESTING") == "1":
        return {}
    seen = set()
    ids: List[str] = []
    for raw in video_ids:
        vid = str(raw or "").strip()
        if vid and vid not in seen:
            seen.add(vid)
            ids.append(vid)
            if len(ids) >= 40:
                break
    if not ids:
        return {}

    def _check_one(vid: str) -> Tuple[str, Optional[bool]]:
        try:
            resp = requests.head(
                f"https://www.youtube.com/shorts/{vid}",
                headers=_HEADERS,
                allow_redirects=False,
                timeout=4,
            )
            if resp.status_code == 200:
                return vid, True
            if resp.status_code in (301, 302, 303, 307, 308):
                return vid, False
        except Exception:
            pass
        return vid, None

    out: Dict[str, bool] = {}
    with ThreadPoolExecutor(max_workers=min(8, len(ids))) as pool:
        for vid, verdict in pool.map(_check_one, ids):
            if verdict is not None:
                out[vid] = verdict
    return out


def format_time_label(total_sec: int) -> str:
    sec = max(0, int(total_sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def parse_timestamp_to_seconds(label: str) -> Optional[int]:
    parts = (label or "").strip().split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def parse_description_chapters(description: Optional[str]) -> List[Dict[str, Any]]:
    if not description:
        return []
    chapters: List[Dict[str, Any]] = []
    seen_sec = set()
    for line in description.splitlines():
        m = _CHAPTER_LINE_RE.match(line)
        if not m:
            continue
        ts_str, raw_title = m.group(1), m.group(2).strip()
        secs = parse_timestamp_to_seconds(ts_str)
        if secs is None or secs in seen_sec:
            continue
        clean_title = raw_title[:120].strip(" -–—:|")
        if not clean_title:
            continue
        seen_sec.add(secs)
        chapters.append(
            {
                "start_sec": secs,
                "time_label": format_time_label(secs),
                "title": clean_title,
            }
        )
    chapters.sort(key=lambda c: c["start_sec"])
    return chapters if len(chapters) >= 2 else []


def _pick_best_thumb(thumbnails: Optional[Dict[str, Any]], video_id: Optional[str] = None) -> str:
    if isinstance(thumbnails, dict):
        for key in ("maxres", "standard", "high", "medium", "default"):
            item = thumbnails.get(key)
            if isinstance(item, dict) and item.get("url"):
                return str(item["url"])
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return ""


def _extract_yt_error(resp: requests.Response) -> str:
    try:
        resp.encoding = "utf-8"
        data = resp.json()
        err = data.get("error") or {}
        if isinstance(err, dict):
            msg = str(err.get("message") or "").strip()
            errs = err.get("errors") or []
            if errs and isinstance(errs, list) and isinstance(errs[0], dict):
                reason = str(errs[0].get("reason") or "").strip()
                if reason:
                    return f"{msg} ({reason})" if msg else reason
            if msg:
                return msg
    except Exception:
        pass
    return f"YouTube API HTTP {resp.status_code}"


# ── OAuth 2.0 Helpers ─────────────────────────────────────────────────────────


def build_oauth_authorize_url(
    conn: sqlite3.Connection,
    redirect_uri: Optional[str] = None,
) -> Dict[str, str]:
    cid, csec, default_redir = get_effective_oauth_client(conn)
    if not cid or not csec:
        raise YouTubeApiError(
            "Configure your Google OAuth Client ID and Client Secret in Reel Setup first.",
            status_code=400,
        )
    redir = (redirect_uri or default_redir or DEFAULT_REDIRECT_URI).strip()
    state = secrets.token_urlsafe(24)
    set_settings_bulk(
        conn,
        {
            "oauth_state": state,
            "oauth_redirect_uri": redir,
        },
    )
    params = {
        "client_id": cid,
        "redirect_uri": redir,
        "response_type": "code",
        "scope": _OAUTH_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return {
        "auth_url": f"{_OAUTH_AUTH_URL}?{urlencode(params)}",
        "redirect_uri": redir,
        "state": state,
    }


def _extract_code_and_state(code_or_url: str) -> Tuple[str, Optional[str]]:
    raw = (code_or_url or "").strip()
    if not raw:
        raise YouTubeApiError("Authorization code or redirected URL is required.", status_code=400)
    if raw.startswith(("http://", "https://")) or "code=" in raw:
        parsed = urlparse(raw if raw.startswith(("http://", "https://")) else f"http://localhost/?{raw.lstrip('?')}")
        qs = parse_qs(parsed.query)
        err = (qs.get("error") or [None])[0]
        if err:
            raise YouTubeApiError(f"Google OAuth returned error: {err}", status_code=400)
        code = (qs.get("code") or [None])[0]
        state = (qs.get("state") or [None])[0]
        if not code:
            raise YouTubeApiError("No 'code' parameter found in pasted URL.", status_code=400)
        return code, state
    return raw, None


def exchange_oauth_code(
    conn: sqlite3.Connection,
    code_or_url: str,
    redirect_uri: Optional[str] = None,
    state_from_callback: Optional[str] = None,
) -> Dict[str, Any]:
    cid, csec, default_redir = get_effective_oauth_client(conn)
    if not cid or not csec:
        raise YouTubeApiError(
            "Google OAuth Client ID and Client Secret must be saved before exchanging a code.",
            status_code=400,
        )
    code, url_state = _extract_code_and_state(code_or_url)
    expected_state = get_setting(conn, "oauth_state").strip()
    provided_state = (state_from_callback or url_state or "").strip()
    if state_from_callback is not None and expected_state and provided_state != expected_state:
        raise YouTubeApiError("Invalid OAuth state parameter. Please restart the login flow.", status_code=400)

    redir = (redirect_uri or default_redir or DEFAULT_REDIRECT_URI).strip()
    try:
        resp = requests.post(
            _OAUTH_TOKEN_URL,
            data={
                "code": code,
                "client_id": cid,
                "client_secret": csec,
                "redirect_uri": redir,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        raise YouTubeApiError(f"Failed to reach Google OAuth token endpoint: {exc}", status_code=502) from exc

    if resp.status_code != 200:
        raise YouTubeApiError(f"Google OAuth token exchange failed: {resp.text[:300]}", status_code=400)

    data = resp.json()
    access_token = str(data.get("access_token") or "").strip()
    refresh_token = str(data.get("refresh_token") or get_setting(conn, "oauth_refresh_token") or "").strip()
    expires_in = int(data.get("expires_in") or 3600)
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=max(60, expires_in - 60))).isoformat()

    if not access_token:
        raise YouTubeApiError("Google OAuth did not return an access token.", status_code=400)

    set_settings_bulk(
        conn,
        {
            "oauth_access_token": access_token,
            "oauth_refresh_token": refresh_token,
            "oauth_token_expires_at": expires_at,
            "oauth_state": "",
        },
    )

    # Fetch connected YouTube channel identity (1 quota unit)
    account_info: Dict[str, Any] = {}
    try:
        me_resp = requests.get(
            f"{_YT_API_BASE}/channels",
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {access_token}", **_HEADERS},
            timeout=12,
        )
        me_resp.encoding = "utf-8"
        if me_resp.status_code == 200:
            record_quota_usage(conn, 1)
            items = me_resp.json().get("items") or []
            if items:
                sn = items[0].get("snippet") or {}
                account_info = {
                    "oauth_account_id": str(items[0].get("id") or ""),
                    "oauth_account_title": str(sn.get("title") or ""),
                    "oauth_account_handle": str(sn.get("customUrl") or ""),
                }
                set_settings_bulk(conn, account_info)
    except Exception:
        pass

    return {
        "connected": True,
        "account_title": account_info.get("oauth_account_title") or get_setting(conn, "oauth_account_title"),
        "account_handle": account_info.get("oauth_account_handle") or get_setting(conn, "oauth_account_handle"),
    }


def disconnect_oauth(conn: sqlite3.Connection) -> None:
    set_settings_bulk(
        conn,
        {
            "oauth_access_token": "",
            "oauth_refresh_token": "",
            "oauth_token_expires_at": "",
            "oauth_state": "",
            "oauth_account_title": "",
            "oauth_account_handle": "",
            "oauth_account_id": "",
        },
    )


def get_valid_access_token(conn: sqlite3.Connection, required: bool = False) -> Optional[str]:
    access_tok = get_setting(conn, "oauth_access_token").strip()
    refresh_tok = get_setting(conn, "oauth_refresh_token").strip()
    expires_raw = get_setting(conn, "oauth_token_expires_at").strip()

    if not access_tok and not refresh_tok:
        if required:
            raise YouTubeApiError(
                "Connect your Google account in Reel Setup to use this feature.",
                status_code=401,
            )
        return None

    expired = True
    if access_tok and expires_raw:
        try:
            exp_dt = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            expired = exp_dt <= datetime.now(timezone.utc) + timedelta(seconds=30)
        except Exception:
            expired = True
    elif access_tok and not refresh_tok:
        expired = False

    if not expired:
        return access_tok

    if not refresh_tok:
        if required:
            raise YouTubeApiError(
                "Google OAuth session expired. Reconnect in Reel Setup.",
                status_code=401,
            )
        return None

    with _OAUTH_REFRESH_LOCK:
        # Re-read inside lock
        access_tok = get_setting(conn, "oauth_access_token").strip()
        expires_raw = get_setting(conn, "oauth_token_expires_at").strip()
        if access_tok and expires_raw:
            try:
                exp_dt = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if exp_dt > datetime.now(timezone.utc) + timedelta(seconds=30):
                    return access_tok
            except Exception:
                pass

        cid, csec, _ = get_effective_oauth_client(conn)
        if not cid or not csec:
            if required:
                raise YouTubeApiError("Google OAuth client credentials missing.", status_code=401)
            return None
        try:
            resp = requests.post(
                _OAUTH_TOKEN_URL,
                data={
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": refresh_tok,
                    "grant_type": "refresh_token",
                },
                timeout=15,
            )
            resp.encoding = "utf-8"
        except requests.RequestException as exc:
            if required:
                raise YouTubeApiError(f"Could not refresh Google OAuth token: {exc}", status_code=502) from exc
            return None

        if resp.status_code != 200:
            if required:
                raise YouTubeApiError(
                    "Google OAuth refresh failed. Please reconnect in Reel Setup.",
                    status_code=401,
                )
            return None
        data = resp.json()
        new_tok = str(data.get("access_token") or "").strip()
        expires_in = int(data.get("expires_in") or 3600)
        new_exp = (datetime.now(timezone.utc) + timedelta(seconds=max(60, expires_in - 60))).isoformat()
        if new_tok:
            set_settings_bulk(
                conn,
                {
                    "oauth_access_token": new_tok,
                    "oauth_token_expires_at": new_exp,
                },
            )
            return new_tok
    return None


def _yt_request(
    conn: sqlite3.Connection,
    method: str,
    endpoint: str,
    *,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    quota_cost: int = 1,
    require_oauth: bool = False,
    prefer_oauth: bool = True,
) -> Optional[Dict[str, Any]]:
    headers = dict(_HEADERS)
    q = dict(params or {})

    token = get_valid_access_token(conn, required=require_oauth) if (require_oauth or prefer_oauth) else None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        api_key = get_effective_api_key(conn)
        if not api_key:
            raise YouTubeApiError(
                "Configure a YouTube Data API v3 key (or connect Google OAuth) in Reel Setup.",
                status_code=400,
            )
        q["key"] = api_key

    url = f"{_YT_API_BASE}/{endpoint.lstrip('/')}"
    try:
        resp = requests.request(method.upper(), url, params=q, json=json_body, headers=headers, timeout=15)
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        raise YouTubeApiError(f"YouTube API request failed: {exc}", status_code=502) from exc

    record_quota_usage(conn, quota_cost)

    if resp.status_code == 204:
        return {}
    if resp.status_code >= 400:
        raise YouTubeApiError(_extract_yt_error(resp), status_code=resp.status_code if resp.status_code < 500 else 502)
    try:
        return resp.json()
    except Exception:
        return {}


# ── Batch Video Enrichment & Feed Sync ────────────────────────────────────────


def batch_enrich_videos(
    conn: sqlite3.Connection,
    video_ids: List[str],
    force: bool = False,
) -> int:
    clean_ids = [v.strip() for v in video_ids if v and v.strip()]
    if not clean_ids:
        return 0
    # Dedupe preserving order
    seen = set()
    unique_ids: List[str] = []
    for vid in clean_ids:
        if vid not in seen:
            seen.add(vid)
            unique_ids.append(vid)

    if not force:
        placeholders = ",".join("?" for _ in unique_ids)
        rows = conn.execute(
            f"SELECT video_id FROM reel_videos WHERE video_id IN ({placeholders}) AND enriched_at IS NOT NULL",
            unique_ids,
        ).fetchall()
        already = {r["video_id"] for r in rows}
        unique_ids = [vid for vid in unique_ids if vid not in already]

    if not unique_ids:
        return 0

    if not get_effective_api_key(conn) and not get_valid_access_token(conn, required=False):
        return 0

    enriched = 0
    now = utc_now_iso()
    for i in range(0, len(unique_ids), 50):
        batch = unique_ids[i : i + 50]
        try:
            data = _yt_request(
                conn,
                "GET",
                "videos",
                params={
                    "part": "snippet,contentDetails,statistics,liveStreamingDetails",
                    "id": ",".join(batch),
                    "maxResults": 50,
                },
                quota_cost=1,
                prefer_oauth=False,
            )
        except YouTubeApiError:
            break
        items = (data or {}).get("items") or []
        batch_placeholders = ",".join("?" for _ in batch)
        existing_shorts = {
            r["video_id"]
            for r in conn.execute(
                f"SELECT video_id FROM reel_videos WHERE video_id IN ({batch_placeholders}) AND COALESCE(is_short, 0) = 1",
                batch,
            ).fetchall()
        }
        parsed_items: List[Dict[str, Any]] = []
        ambiguous_ids: List[str] = []
        for item in items:
            vid = str(item.get("id") or "").strip()
            if not vid:
                continue
            sn = item.get("snippet") or {}
            cd = item.get("contentDetails") or {}
            st = item.get("statistics") or {}
            title = str(sn.get("title") or vid)
            desc = str(sn.get("description") or "")
            dur = parse_iso8601_duration(cd.get("duration"))
            live_bc = str(sn.get("liveBroadcastContent") or "none").lower()
            if live_bc not in ("live", "upcoming"):
                live_bc = "none"
            try:
                views = int(st["viewCount"]) if "viewCount" in st else None
            except (TypeError, ValueError):
                views = None
            try:
                likes = int(st["likeCount"]) if "likeCount" in st else None
            except (TypeError, ValueError):
                likes = None
            is_short = _detect_is_short(title, desc, dur)
            if not is_short and vid not in existing_shorts and dur is not None and 63 <= dur <= 185:
                ambiguous_ids.append(vid)
            parsed_items.append(
                {
                    "video_id": vid,
                    "channel_id": str(sn.get("channelId") or ""),
                    "channel_title": str(sn.get("channelTitle") or "YouTube"),
                    "title": title,
                    "description": desc,
                    "thumbnail_url": _pick_best_thumb(sn.get("thumbnails"), vid),
                    "published_at": sn.get("publishedAt"),
                    "duration_sec": dur,
                    "is_short": is_short,
                    "live_status": live_bc,
                    "view_count": views,
                    "like_count": likes,
                    "enriched_at": now,
                }
            )
        probed_map = _probe_is_short_urls(ambiguous_ids) if ambiguous_ids else {}
        for row_data in parsed_items:
            if not row_data["is_short"] and probed_map.get(row_data["video_id"]):
                row_data["is_short"] = True
            upsert_video(conn, row_data, commit=False)
            enriched += 1
        conn.commit()
    return enriched


def _fetch_channel_rss(ch: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], Optional[str]]:
    cid = ch["channel_id"]
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    last_err: Optional[str] = None
    for attempt in range(2):
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=8)
            resp.encoding = "utf-8"
            if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                last_err = f"{ch.get('title') or cid}: HTTP {resp.status_code}"
                time.sleep(0.6)
                continue
            if resp.status_code != 200 or not resp.text:
                return cid, [], f"{ch.get('title') or cid}: HTTP {resp.status_code}"
            entries = parse_youtube_atom(
                resp.text,
                channel_id=cid,
                channel_name=ch.get("title") or cid,
                category="reel",
            )
            return cid, entries[:15], None
        except Exception as exc:
            last_err = f"{ch.get('title') or cid}: {exc}"
            if attempt == 0:
                time.sleep(0.4)
                continue
    return cid, [], last_err


def sync_feed(
    conn: sqlite3.Connection,
    *,
    include_credenza: bool = False,
) -> Dict[str, Any]:
    rows = conn.execute(
        "SELECT channel_id, title FROM reel_channels WHERE enabled = 1"
    ).fetchall()
    targets: List[Dict[str, Any]] = [{"channel_id": r["channel_id"], "title": r["title"], "virtual": False} for r in rows]
    seen_cids = {t["channel_id"] for t in targets}

    if include_credenza:
        for cch in load_credenza_suite_channels():
            if cch["channel_id"] not in seen_cids:
                targets.append({"channel_id": cch["channel_id"], "title": cch["title"], "virtual": True})
                seen_cids.add(cch["channel_id"])

    if not targets:
        now = utc_now_iso()
        set_setting(conn, "last_feed_sync_at", now)
        return {"fetched_count": 0, "enriched_count": 0, "sync_errors": [], "synced_at": now}

    all_entries: List[Dict[str, Any]] = []
    errors: List[str] = []
    fetched_cids: List[str] = []

    with ThreadPoolExecutor(max_workers=min(6, len(targets))) as pool:
        futs = [pool.submit(_fetch_channel_rss, t) for t in targets]
        for fut in as_completed(futs):
            cid, entries, err = fut.result()
            if err:
                errors.append(err)
            else:
                fetched_cids.append(cid)
            all_entries.extend(entries)

    all_entries.sort(key=lambda e: str(e.get("published_at") or ""), reverse=True)

    now = utc_now_iso()
    video_ids: List[str] = []
    for e in all_entries:
        vid = e.get("video_id")
        if not vid:
            continue
        is_short = _detect_is_short(e.get("title") or "", e.get("description") or "", None, e.get("video_url") or "")
        upsert_video(
            conn,
            {
                "video_id": vid,
                "channel_id": e.get("channel_id") or "",
                "channel_title": e.get("channel_name") or "YouTube",
                "title": e.get("title") or vid,
                "description": e.get("description") or "",
                "thumbnail_url": e.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                "published_at": e.get("published_at"),
                "is_short": is_short,
            },
            commit=False,
        )
        video_ids.append(vid)

    if fetched_cids:
        conn.executemany(
            "UPDATE reel_channels SET last_fetched_at = ? WHERE channel_id = ?",
            [(now, cid) for cid in fetched_cids],
        )
    conn.commit()

    enriched = batch_enrich_videos(conn, video_ids[:300], force=False)
    set_setting(conn, "last_feed_sync_at", now)
    return {
        "fetched_count": len(video_ids),
        "enriched_count": enriched,
        "sync_errors": errors[:10],
        "synced_at": now,
    }


# ── Subscriptions & CSV Import ────────────────────────────────────────────────


def sync_oauth_subscriptions(conn: sqlite3.Connection) -> Dict[str, Any]:
    page_token: Optional[str] = None
    total = 0
    seen_cids = set()
    for _ in range(40):  # safety cap: up to 2,000 subscriptions
        params: Dict[str, Any] = {
            "part": "snippet",
            "mine": "true",
            "maxResults": 50,
            "order": "alphabetical",
        }
        if page_token:
            params["pageToken"] = page_token
        data = _yt_request(
            conn,
            "GET",
            "subscriptions",
            params=params,
            quota_cost=1,
            require_oauth=True,
        )
        items = (data or {}).get("items") or []
        for item in items:
            sub_id = str(item.get("id") or "")
            sn = item.get("snippet") or {}
            res = sn.get("resourceId") or {}
            cid = str(res.get("channelId") or "").strip()
            if not cid:
                continue
            seen_cids.add(cid)
            upsert_channel(
                conn,
                channel_id=cid,
                title=str(sn.get("title") or cid),
                thumbnail_url=_pick_best_thumb(sn.get("thumbnails")),
                description=str(sn.get("description") or "")[:400],
                source="oauth",
                oauth_subscription_id=sub_id or None,
                preserve_folder=True,
            )
            total += 1
        page_token = (data or {}).get("nextPageToken")
        if not page_token:
            break
    now = utc_now_iso()
    set_setting(conn, "last_oauth_sync_at", now)
    return {"synced_count": total, "unique_channels": len(seen_cids), "synced_at": now}


def subscribe_channel_oauth(conn: sqlite3.Connection, channel_id: str) -> Optional[str]:
    data = _yt_request(
        conn,
        "POST",
        "subscriptions",
        params={"part": "snippet"},
        json_body={
            "snippet": {
                "resourceId": {
                    "kind": "youtube#channel",
                    "channelId": channel_id,
                }
            }
        },
        quota_cost=50,
        require_oauth=True,
    )
    return str((data or {}).get("id") or "") or None


def unsubscribe_channel_oauth(conn: sqlite3.Connection, subscription_id: str) -> None:
    _yt_request(
        conn,
        "DELETE",
        "subscriptions",
        params={"id": subscription_id},
        quota_cost=50,
        require_oauth=True,
    )


def import_subscriptions_csv(
    conn: sqlite3.Connection,
    csv_text: str,
    folder_id: Optional[int] = None,
) -> Dict[str, Any]:
    raw = (csv_text or "").strip()
    if not raw:
        raise ValueError("CSV content is empty.")
    reader = csv.DictReader(io.StringIO(raw))
    imported = 0
    skipped = 0
    for row in reader:
        norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
        cid = norm.get("channel id") or norm.get("channel_id") or ""
        title = norm.get("channel title") or norm.get("title") or norm.get("name") or cid
        url = norm.get("channel url") or norm.get("url") or ""
        if not cid and "/channel/" in url:
            m = re.search(r"/channel/(UC[A-Za-z0-9_-]{20,})", url)
            if m:
                cid = m.group(1)
        if not cid or not cid.startswith("UC"):
            skipped += 1
            continue
        upsert_channel(
            conn,
            channel_id=cid,
            title=title or cid,
            folder_id=folder_id,
            source="csv",
            preserve_folder=True,
        )
        imported += 1
    return {"imported_count": imported, "skipped_count": skipped}


# ── Video Detail, Search, Rating, Comments, Playlists ─────────────────────────


def get_video_detail(conn: sqlite3.Connection, video_id: str, refresh: bool = False) -> Dict[str, Any]:
    vid = extract_video_id(video_id) or video_id.strip()
    if not vid:
        raise YouTubeApiError("Invalid video ID.", status_code=400)

    row = conn.execute("SELECT * FROM reel_videos WHERE video_id = ?", (vid,)).fetchone()
    needs_enrich = refresh or row is None or not row["enriched_at"]
    if needs_enrich and (get_effective_api_key(conn) or get_valid_access_token(conn, required=False)):
        batch_enrich_videos(conn, [vid], force=refresh)
        row = conn.execute("SELECT * FROM reel_videos WHERE video_id = ?", (vid,)).fetchone()

    if row is None:
        meta = _fetch_video_oembed(vid)
        upsert_video(
            conn,
            {
                "video_id": vid,
                "channel_id": "",
                "channel_title": meta.get("channel_name") or "YouTube",
                "title": meta.get("title") or vid,
                "thumbnail_url": meta.get("thumbnail_url") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            },
            commit=True,
        )
        row = conn.execute("SELECT * FROM reel_videos WHERE video_id = ?", (vid,)).fetchone()

    state_row = conn.execute("SELECT * FROM reel_video_state WHERE video_id = ?", (vid,)).fetchone()
    rating = str(state_row["rating"]) if state_row else "none"

    # Check live rating via OAuth if connected and requested
    if refresh and get_valid_access_token(conn, required=False):
        try:
            rdata = _yt_request(
                conn,
                "GET",
                "videos/getRating",
                params={"id": vid},
                quota_cost=1,
                require_oauth=True,
            )
            ritems = (rdata or {}).get("items") or []
            if ritems:
                live_r = str(ritems[0].get("rating") or "none").lower()
                if live_r in ("like", "dislike", "none"):
                    rating = live_r
                    update_video_state(conn, vid, rating=live_r)
        except Exception:
            pass

    ch_row = None
    if row["channel_id"]:
        ch_row = conn.execute(
            """
            SELECT c.folder_id, c.oauth_subscription_id, f.name AS folder_name, f.color AS folder_color
            FROM reel_channels c
            LEFT JOIN reel_folders f ON f.id = c.folder_id
            WHERE c.channel_id = ?
            """,
            (row["channel_id"],),
        ).fetchone()
    in_queue = bool(conn.execute("SELECT 1 FROM reel_queue WHERE video_id = ?", (vid,)).fetchone())
    has_brief = bool(conn.execute("SELECT 1 FROM reel_ai_briefs WHERE video_id = ?", (vid,)).fetchone())

    return {
        "video_id": row["video_id"],
        "channel_id": row["channel_id"] or "",
        "channel_title": row["channel_title"] or "YouTube",
        "title": row["title"],
        "description": row["description"] or "",
        "thumbnail_url": row["thumbnail_url"] or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
        "published_at": row["published_at"],
        "duration_sec": row["duration_sec"],
        "is_short": bool(row["is_short"]),
        "live_status": row["live_status"] or "none",
        "view_count": row["view_count"],
        "like_count": row["like_count"],
        "enriched_at": row["enriched_at"],
        "folder_id": ch_row["folder_id"] if ch_row else None,
        "folder_name": ch_row["folder_name"] if ch_row else None,
        "folder_color": ch_row["folder_color"] if ch_row else None,
        "position_sec": float(state_row["position_sec"]) if state_row else 0.0,
        "watched": bool(state_row["watched"]) if state_row else False,
        "watched_at": state_row["watched_at"] if state_row else None,
        "last_played_at": state_row["last_played_at"] if state_row else None,
        "rating": rating,
        "in_queue": in_queue,
        "has_brief": has_brief,
        "chapters": parse_description_chapters(row["description"]),
        "is_subscribed": ch_row is not None,
        "oauth_subscription_id": ch_row["oauth_subscription_id"] if ch_row else None,
    }


def rate_video(conn: sqlite3.Connection, video_id: str, rating: str) -> Dict[str, Any]:
    clean = rating if rating in ("like", "dislike", "none") else "none"
    synced_to_youtube = False
    if get_valid_access_token(conn, required=False):
        _yt_request(
            conn,
            "POST",
            "videos/rate",
            params={"id": video_id, "rating": clean},
            quota_cost=50,
            require_oauth=True,
        )
        synced_to_youtube = True
    state = update_video_state(conn, video_id, rating=clean)
    return {**state, "synced_to_youtube": synced_to_youtube}


def search_youtube(
    conn: sqlite3.Connection,
    q: str,
    *,
    search_type: str = "video",
    order: str = "relevance",
    duration: str = "any",
    published_after: Optional[str] = None,
    channel_id: Optional[str] = None,
    max_results: int = 24,
    page_token: Optional[str] = None,
) -> Dict[str, Any]:
    query = (q or "").strip()
    if not query and not channel_id:
        return {"query": "", "items": [], "next_page_token": None, "total_results": 0, "requires_api_key": False}

    if not get_effective_api_key(conn) and not get_valid_access_token(conn, required=False):
        return {
            "query": query,
            "items": [],
            "next_page_token": None,
            "total_results": 0,
            "requires_api_key": True,
        }

    stype = search_type if search_type in ("video", "channel", "playlist") else "video"
    sorder = order if order in ("relevance", "date", "viewCount", "rating") else "relevance"
    params: Dict[str, Any] = {
        "part": "snippet",
        "type": stype,
        "order": sorder,
        "maxResults": max(1, min(max_results, 50)),
    }
    if query:
        params["q"] = query
    if channel_id and channel_id.strip():
        params["channelId"] = channel_id.strip()
    if stype == "video" and duration in ("short", "medium", "long"):
        params["videoDuration"] = duration
    if published_after:
        params["publishedAfter"] = published_after
    if page_token:
        params["pageToken"] = page_token

    data = _yt_request(conn, "GET", "search", params=params, quota_cost=100, prefer_oauth=False)
    raw_items = (data or {}).get("items") or []

    video_ids: List[str] = []
    for it in raw_items:
        id_obj = it.get("id") or {}
        if id_obj.get("videoId"):
            video_ids.append(str(id_obj["videoId"]))

    if video_ids:
        batch_enrich_videos(conn, video_ids, force=False)

    sub_cids = {r["channel_id"] for r in conn.execute("SELECT channel_id FROM reel_channels").fetchall()}
    queue_vids = {r["video_id"] for r in conn.execute("SELECT video_id FROM reel_queue").fetchall()}
    watched_vids = {
        r["video_id"] for r in conn.execute("SELECT video_id FROM reel_video_state WHERE watched = 1").fetchall()
    }
    enriched_map: Dict[str, sqlite3.Row] = {}
    if video_ids:
        ph = ",".join("?" for _ in video_ids)
        for r in conn.execute(f"SELECT * FROM reel_videos WHERE video_id IN ({ph})", video_ids).fetchall():
            enriched_map[r["video_id"]] = r

    results: List[Dict[str, Any]] = []
    for it in raw_items:
        id_obj = it.get("id") or {}
        sn = it.get("snippet") or {}
        if id_obj.get("videoId"):
            vid = str(id_obj["videoId"])
            er = enriched_map.get(vid)
            results.append(
                {
                    "kind": "video",
                    "id": vid,
                    "title": str(er["title"]) if er else str(sn.get("title") or vid),
                    "description": str(sn.get("description") or ""),
                    "channel_id": str(sn.get("channelId") or ""),
                    "channel_title": str(sn.get("channelTitle") or ""),
                    "thumbnail_url": _pick_best_thumb(sn.get("thumbnails"), vid),
                    "published_at": sn.get("publishedAt"),
                    "duration_sec": er["duration_sec"] if er else None,
                    "is_short": bool(er["is_short"]) if er else False,
                    "live_status": str(er["live_status"]) if er else str(sn.get("liveBroadcastContent") or "none"),
                    "view_count": er["view_count"] if er else None,
                    "is_subscribed": str(sn.get("channelId") or "") in sub_cids,
                    "in_queue": vid in queue_vids,
                    "watched": vid in watched_vids,
                }
            )
        elif id_obj.get("channelId"):
            cid = str(id_obj["channelId"])
            results.append(
                {
                    "kind": "channel",
                    "id": cid,
                    "title": str(sn.get("title") or cid),
                    "description": str(sn.get("description") or ""),
                    "channel_id": cid,
                    "channel_title": str(sn.get("title") or cid),
                    "thumbnail_url": _pick_best_thumb(sn.get("thumbnails")),
                    "published_at": sn.get("publishedAt"),
                    "is_subscribed": cid in sub_cids,
                }
            )
        elif id_obj.get("playlistId"):
            pid = str(id_obj["playlistId"])
            results.append(
                {
                    "kind": "playlist",
                    "id": pid,
                    "title": str(sn.get("title") or pid),
                    "description": str(sn.get("description") or ""),
                    "channel_id": str(sn.get("channelId") or ""),
                    "channel_title": str(sn.get("channelTitle") or ""),
                    "thumbnail_url": _pick_best_thumb(sn.get("thumbnails")),
                    "published_at": sn.get("publishedAt"),
                }
            )

    page_info = (data or {}).get("pageInfo") or {}
    return {
        "query": query,
        "items": results,
        "next_page_token": (data or {}).get("nextPageToken"),
        "total_results": page_info.get("totalResults"),
        "requires_api_key": False,
    }


def get_video_comments(
    conn: sqlite3.Connection,
    video_id: str,
    order: str = "relevance",
    max_results: int = 25,
    force: bool = False,
) -> Dict[str, Any]:
    vid = video_id.strip()
    sorder = order if order in ("relevance", "time") else "relevance"
    if not force:
        row = conn.execute(
            "SELECT comments_json, order_mode, fetched_at FROM reel_comments_cache WHERE video_id = ?",
            (vid,),
        ).fetchone()
        if row and row["order_mode"] == sorder:
            try:
                dt = datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if (datetime.now(timezone.utc) - dt).total_seconds() < 900:
                    return {
                        "video_id": vid,
                        "items": json.loads(row["comments_json"]),
                        "disabled": False,
                        "requires_api_key": False,
                    }
            except Exception:
                pass

    if not get_effective_api_key(conn) and not get_valid_access_token(conn, required=False):
        return {
            "video_id": vid,
            "items": [],
            "disabled": False,
            "requires_api_key": True,
            "error": "Add a YouTube Data API v3 key in Reel Setup to load comments.",
        }

    try:
        data = _yt_request(
            conn,
            "GET",
            "commentThreads",
            params={
                "part": "snippet",
                "videoId": vid,
                "order": sorder,
                "maxResults": max(1, min(max_results, 50)),
                "textFormat": "plainText",
            },
            quota_cost=1,
            prefer_oauth=False,
        )
    except YouTubeApiError as exc:
        low = str(exc).lower()
        if "commentsdisabled" in low or "disabled comments" in low:
            return {"video_id": vid, "items": [], "disabled": True, "requires_api_key": False}
        return {"video_id": vid, "items": [], "disabled": False, "requires_api_key": False, "error": str(exc)}

    items: List[Dict[str, Any]] = []
    for thread in (data or {}).get("items") or []:
        sn = thread.get("snippet") or {}
        top = (sn.get("topLevelComment") or {}).get("snippet") or {}
        items.append(
            {
                "comment_id": str(thread.get("id") or ""),
                "author_name": str(top.get("authorDisplayName") or "Anonymous"),
                "author_avatar": top.get("authorProfileImageUrl"),
                "text": str(top.get("textDisplay") or ""),
                "like_count": int(top.get("likeCount") or 0),
                "published_at": top.get("publishedAt"),
                "reply_count": int(sn.get("totalReplyCount") or 0),
            }
        )

    conn.execute(
        """
        INSERT INTO reel_comments_cache (video_id, comments_json, order_mode, fetched_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET
            comments_json = excluded.comments_json,
            order_mode = excluded.order_mode,
            fetched_at = excluded.fetched_at
        """,
        (vid, json.dumps(items), sorder, utc_now_iso()),
    )
    conn.commit()
    return {"video_id": vid, "items": items, "disabled": False, "requires_api_key": False}


def list_my_playlists(conn: sqlite3.Connection, force: bool = False) -> List[Dict[str, Any]]:
    if not force:
        rows = conn.execute("SELECT * FROM reel_playlists_cache ORDER BY LOWER(title) ASC").fetchall()
        if rows:
            return [dict(r) for r in rows]

    data = _yt_request(
        conn,
        "GET",
        "playlists",
        params={"part": "snippet,contentDetails,status", "mine": "true", "maxResults": 50},
        quota_cost=1,
        require_oauth=True,
    )
    now = utc_now_iso()
    out: List[Dict[str, Any]] = []
    conn.execute("DELETE FROM reel_playlists_cache")
    for item in (data or {}).get("items") or []:
        pid = str(item.get("id") or "")
        sn = item.get("snippet") or {}
        cd = item.get("contentDetails") or {}
        st = item.get("status") or {}
        rec = {
            "playlist_id": pid,
            "title": str(sn.get("title") or pid),
            "description": str(sn.get("description") or ""),
            "thumbnail_url": _pick_best_thumb(sn.get("thumbnails")),
            "item_count": int(cd.get("itemCount") or 0),
            "privacy_status": str(st.get("privacyStatus") or "private"),
            "channel_title": str(sn.get("channelTitle") or ""),
            "updated_at": now,
        }
        conn.execute(
            """
            INSERT INTO reel_playlists_cache (
                playlist_id, title, description, thumbnail_url, item_count, privacy_status, channel_title, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["playlist_id"],
                rec["title"],
                rec["description"],
                rec["thumbnail_url"],
                rec["item_count"],
                rec["privacy_status"],
                rec["channel_title"],
                rec["updated_at"],
            ),
        )
        out.append(rec)
    conn.commit()
    return sorted(out, key=lambda x: x["title"].lower())


def get_playlist_items(
    conn: sqlite3.Connection,
    playlist_id: str,
    page_token: Optional[str] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "part": "snippet,contentDetails",
        "playlistId": playlist_id,
        "maxResults": 50,
    }
    if page_token:
        params["pageToken"] = page_token
    data = _yt_request(conn, "GET", "playlistItems", params=params, quota_cost=1, prefer_oauth=True)
    raw = (data or {}).get("items") or []
    vids = [str((it.get("contentDetails") or {}).get("videoId") or "") for it in raw]
    vids = [v for v in vids if v]
    if vids:
        batch_enrich_videos(conn, vids, force=False)

    queue_vids = {r["video_id"] for r in conn.execute("SELECT video_id FROM reel_queue").fetchall()}
    watched_vids = {
        r["video_id"] for r in conn.execute("SELECT video_id FROM reel_video_state WHERE watched = 1").fetchall()
    }
    enriched: Dict[str, sqlite3.Row] = {}
    if vids:
        ph = ",".join("?" for _ in vids)
        for r in conn.execute(f"SELECT * FROM reel_videos WHERE video_id IN ({ph})", vids).fetchall():
            enriched[r["video_id"]] = r

    items: List[Dict[str, Any]] = []
    for it in raw:
        sn = it.get("snippet") or {}
        cd = it.get("contentDetails") or {}
        vid = str(cd.get("videoId") or (sn.get("resourceId") or {}).get("videoId") or "")
        if not vid:
            continue
        er = enriched.get(vid)
        items.append(
            {
                "playlist_item_id": str(it.get("id") or ""),
                "video_id": vid,
                "title": str(er["title"]) if er else str(sn.get("title") or vid),
                "channel_id": str(er["channel_id"]) if er else str(sn.get("videoOwnerChannelId") or ""),
                "channel_title": str(er["channel_title"]) if er else str(sn.get("videoOwnerChannelTitle") or ""),
                "thumbnail_url": _pick_best_thumb(sn.get("thumbnails"), vid),
                "published_at": cd.get("videoPublishedAt") or sn.get("publishedAt"),
                "duration_sec": er["duration_sec"] if er else None,
                "is_short": bool(er["is_short"]) if er else False,
                "view_count": er["view_count"] if er else None,
                "position": int(sn.get("position") or 0),
                "in_queue": vid in queue_vids,
                "watched": vid in watched_vids,
            }
        )
    return {
        "playlist_id": playlist_id,
        "items": items,
        "next_page_token": (data or {}).get("nextPageToken"),
    }


def add_video_to_playlist(conn: sqlite3.Connection, playlist_id: str, video_id: str) -> Dict[str, Any]:
    data = _yt_request(
        conn,
        "POST",
        "playlistItems",
        params={"part": "snippet"},
        json_body={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
        quota_cost=50,
        require_oauth=True,
    )
    conn.execute(
        "UPDATE reel_playlists_cache SET item_count = item_count + 1 WHERE playlist_id = ?",
        (playlist_id,),
    )
    conn.commit()
    return {"playlist_item_id": str((data or {}).get("id") or ""), "playlist_id": playlist_id, "video_id": video_id}


def remove_playlist_item(conn: sqlite3.Connection, playlist_item_id: str, playlist_id: Optional[str] = None) -> None:
    _yt_request(
        conn,
        "DELETE",
        "playlistItems",
        params={"id": playlist_item_id},
        quota_cost=50,
        require_oauth=True,
    )
    if playlist_id:
        conn.execute(
            "UPDATE reel_playlists_cache SET item_count = MAX(0, item_count - 1) WHERE playlist_id = ?",
            (playlist_id,),
        )
        conn.commit()


def get_liked_videos(conn: sqlite3.Connection, page_token: Optional[str] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "part": "snippet,contentDetails,statistics,liveStreamingDetails",
        "myRating": "like",
        "maxResults": 30,
    }
    if page_token:
        params["pageToken"] = page_token
    data = _yt_request(conn, "GET", "videos", params=params, quota_cost=1, require_oauth=True)
    queue_vids = {r["video_id"] for r in conn.execute("SELECT video_id FROM reel_queue").fetchall()}
    watched_vids = {
        r["video_id"] for r in conn.execute("SELECT video_id FROM reel_video_state WHERE watched = 1").fetchall()
    }
    items: List[Dict[str, Any]] = []
    now = utc_now_iso()
    for it in (data or {}).get("items") or []:
        vid = str(it.get("id") or "")
        sn = it.get("snippet") or {}
        cd = it.get("contentDetails") or {}
        st = it.get("statistics") or {}
        dur = parse_iso8601_duration(cd.get("duration"))
        title = str(sn.get("title") or vid)
        desc = str(sn.get("description") or "")
        is_short = _detect_is_short(title, desc, dur)
        rec = {
            "video_id": vid,
            "channel_id": str(sn.get("channelId") or ""),
            "channel_title": str(sn.get("channelTitle") or "YouTube"),
            "title": title,
            "description": desc,
            "thumbnail_url": _pick_best_thumb(sn.get("thumbnails"), vid),
            "published_at": sn.get("publishedAt"),
            "duration_sec": dur,
            "is_short": is_short,
            "live_status": str(sn.get("liveBroadcastContent") or "none"),
            "view_count": int(st["viewCount"]) if "viewCount" in st else None,
            "like_count": int(st["likeCount"]) if "likeCount" in st else None,
            "enriched_at": now,
            "rating": "like",
            "in_queue": vid in queue_vids,
            "watched": vid in watched_vids,
            "position_sec": 0.0,
        }
        upsert_video(conn, rec, commit=False)
        items.append(rec)
    conn.commit()
    return {"items": items, "next_page_token": (data or {}).get("nextPageToken")}


def resolve_any_youtube_url(conn: sqlite3.Connection, raw_url: str) -> Dict[str, Any]:
    clean = (raw_url or "").strip()
    if not clean:
        raise ValueError("URL or video ID is required.")

    vid = extract_video_id(clean)
    if vid:
        detail = get_video_detail(conn, vid)
        return {
            "kind": "video",
            "id": vid,
            "title": detail["title"],
            "channel_id": detail.get("channel_id") or None,
            "channel_title": detail.get("channel_title") or None,
            "thumbnail_url": detail.get("thumbnail_url"),
            "duration_sec": detail.get("duration_sec"),
            "raw_url": clean,
        }

    parsed = urlparse(clean if clean.startswith(("http://", "https://")) else f"https://{clean}")
    qs = parse_qs(parsed.query)
    pl_id = (qs.get("list") or [None])[0]
    if pl_id and _PLAYLIST_ID_RE.match(pl_id):
        return {
            "kind": "playlist",
            "id": pl_id,
            "title": f"Playlist {pl_id}",
            "raw_url": clean,
        }

    cid, name, handle = resolve_youtube_channel(clean)
    return {
        "kind": "channel",
        "id": cid,
        "title": name,
        "channel_id": cid,
        "channel_title": name,
        "handle": handle,
        "raw_url": clean,
    }
