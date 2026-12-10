from __future__ import annotations

import base64
from email import message_from_bytes
from email.header import decode_header
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr
import hashlib
import html
import imaplib
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import requests

from .metis_db import create_pending_action, get_metis_config, save_metis_config

GMAIL_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GMAIL_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_SCOPES = "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/userinfo.email"

_OAUTH_STATE_LOCK = threading.Lock()
_GMAIL_OAUTH_STATES: Dict[str, Tuple[float, str, str]] = {}


def _decode_mime_header(raw_val: Optional[str]) -> str:
    if not raw_val:
        return ""
    parts: List[str] = []
    for chunk, charset in decode_header(str(raw_val)):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", errors="replace"))
            except Exception:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip()


def _strip_html(raw_html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html or "")
    text = re.sub(r"(?is)<br\s*/?>|</p>|</div>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_email_body(msg: Any) -> str:
    plain_parts: List[str] = []
    html_parts: List[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            ctype = (part.get_content_type() or "").lower()
            disp = (part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if ctype == "text/plain":
                plain_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload is not None:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if (msg.get_content_type() or "").lower() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    if plain_parts:
        return "\n".join(p.strip() for p in plain_parts if p.strip())[:4000]
    if html_parts:
        return _strip_html("\n".join(html_parts))[:4000]
    return ""


def _parse_gmail_oauth_payload(part: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    plains: List[str] = []
    htmls: List[str] = []
    mime = str(part.get("mimeType") or "").lower()
    body = part.get("body") or {}
    data_b64 = body.get("data")
    if data_b64:
        padded = data_b64 + "=" * (-len(data_b64) % 4)
        try:
            text = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
        except Exception:
            text = ""
        if mime == "text/plain":
            plains.append(text)
        elif mime == "text/html":
            htmls.append(text)
        elif text and not part.get("parts"):
            plains.append(text)
    for sub in part.get("parts") or []:
        if isinstance(sub, dict):
            sp, sh = _parse_gmail_oauth_payload(sub)
            plains.extend(sp)
            htmls.extend(sh)
    return plains, htmls


# ── OAuth2 Helpers ────────────────────────────────────────────────────────────

def build_gmail_auth_url(conn: sqlite3.Connection, redirect_uri: str) -> Dict[str, str]:
    cfg = get_metis_config(conn)
    client_id = str(cfg.get("gmail_client_id") or "").strip()
    if not client_id:
        raise ValueError("Enter your Google OAuth Client ID in Metis Comms settings first.")

    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    state = secrets.token_urlsafe(24)

    now = time.time()
    with _OAUTH_STATE_LOCK:
        stale = [k for k, (ts, _, _) in _GMAIL_OAUTH_STATES.items() if now - ts > 900]
        for k in stale:
            _GMAIL_OAUTH_STATES.pop(k, None)
        _GMAIL_OAUTH_STATES[state] = (now, verifier, redirect_uri)

    qs = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": GMAIL_SCOPES,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    return {"auth_url": f"{GMAIL_AUTH_URL}?{qs}", "redirect_uri": redirect_uri, "state": state}


def complete_gmail_oauth_callback(
    conn: sqlite3.Connection,
    *,
    code: str,
    state: str,
    redirect_uri: str,
) -> Dict[str, Any]:
    with _OAUTH_STATE_LOCK:
        entry = _GMAIL_OAUTH_STATES.pop(state, None)
    if not entry:
        raise ValueError("Invalid or expired Gmail OAuth state token. Please try connecting again.")
    _, verifier, stored_redirect = entry
    effective_redirect = stored_redirect or redirect_uri

    cfg = get_metis_config(conn)
    client_id = str(cfg.get("gmail_client_id") or "").strip()
    client_secret = str(cfg.get("gmail_client_secret") or "").strip()
    if not client_id:
        raise ValueError("Google OAuth Client ID is not configured.")

    token_data: Dict[str, str] = {
        "client_id": client_id,
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": effective_redirect,
    }
    if client_secret:
        token_data["client_secret"] = client_secret

    resp = requests.post(GMAIL_TOKEN_URL, data=token_data, timeout=15)
    if resp.status_code != 200:
        raise ValueError(f"Google token exchange failed ({resp.status_code}): {resp.text[:240]}")
    tok = resp.json() or {}
    access_token = str(tok.get("access_token") or "").strip()
    if not access_token:
        raise ValueError("Google OAuth response did not include an access_token.")

    expires_in = int(tok.get("expires_in") or 3600)
    prev_tokens = cfg.get("gmail_oauth_tokens") if isinstance(cfg.get("gmail_oauth_tokens"), dict) else {}
    tokens_saved = {
        "access_token": access_token,
        "refresh_token": str(tok.get("refresh_token") or prev_tokens.get("refresh_token") or ""),
        "expires_at": int(time.time()) + max(60, expires_in - 60),
        "token_type": str(tok.get("token_type") or "Bearer"),
    }

    email_addr = str(cfg.get("gmail_address") or "").strip()
    try:
        prof = requests.get(
            f"{GMAIL_API_BASE}/profile",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        if prof.status_code == 200:
            detected = str((prof.json() or {}).get("emailAddress") or "").strip()
            if detected:
                email_addr = detected
    except Exception:
        pass

    save_metis_config(
        conn,
        {
            "gmail_enabled": True,
            "gmail_auth_mode": "oauth2",
            "gmail_address": email_addr,
            "gmail_oauth_tokens": tokens_saved,
        },
    )
    return {"connected": True, "gmail_address": email_addr}


def _ensure_valid_oauth_access_token(conn: sqlite3.Connection) -> Tuple[str, str]:
    cfg = get_metis_config(conn)
    tokens = cfg.get("gmail_oauth_tokens") if isinstance(cfg.get("gmail_oauth_tokens"), dict) else {}
    access = str(tokens.get("access_token") or "").strip()
    refresh = str(tokens.get("refresh_token") or "").strip()
    expires_at = int(tokens.get("expires_at") or 0)
    email_addr = str(cfg.get("gmail_address") or "").strip()

    if access and (expires_at == 0 or time.time() < expires_at):
        return access, email_addr

    if not refresh:
        if access:
            return access, email_addr
        raise ValueError("Gmail OAuth2 is not connected. Click Connect Gmail OAuth2 in Metis settings.")

    client_id = str(cfg.get("gmail_client_id") or "").strip()
    client_secret = str(cfg.get("gmail_client_secret") or "").strip()
    if not client_id:
        raise ValueError("Google OAuth Client ID is missing for token refresh.")

    data: Dict[str, str] = {
        "client_id": client_id,
        "refresh_token": refresh,
        "grant_type": "refresh_token",
    }
    if client_secret:
        data["client_secret"] = client_secret

    resp = requests.post(GMAIL_TOKEN_URL, data=data, timeout=15)
    if resp.status_code != 200:
        raise ValueError(f"Gmail OAuth token refresh failed ({resp.status_code}): {resp.text[:200]}")
    body = resp.json() or {}
    new_access = str(body.get("access_token") or "").strip()
    if not new_access:
        raise ValueError("Gmail OAuth refresh returned no access_token.")

    new_tokens = {
        **tokens,
        "access_token": new_access,
        "expires_at": int(time.time()) + max(60, int(body.get("expires_in") or 3600) - 60),
    }
    save_metis_config(conn, {"gmail_oauth_tokens": new_tokens})
    return new_access, email_addr


# ── IMAP/SMTP (App Password) & Unified Read/Send ──────────────────────────────

def _require_gmail_ready(conn: sqlite3.Connection) -> Dict[str, Any]:
    cfg = get_metis_config(conn)
    if not cfg.get("gmail_enabled"):
        raise ValueError("Gmail connector is disabled. Enable it in Metis -> Comms & Rules.")
    mode = cfg.get("gmail_auth_mode") or "app_password"
    if mode == "app_password":
        if not cfg.get("gmail_address") or not cfg.get("gmail_app_password"):
            raise ValueError("Configure your Gmail Address and 16-char App Password in Metis -> Comms & Rules.")
    return cfg


def list_gmail_messages(
    conn: sqlite3.Connection,
    *,
    query: str = "",
    unread_only: bool = False,
    max_results: int = 8,
) -> List[Dict[str, Any]]:
    cfg = _require_gmail_ready(conn)
    limit = max(1, min(20, int(max_results)))
    mode = cfg.get("gmail_auth_mode") or "app_password"

    if mode == "oauth2":
        access_tok, _ = _ensure_valid_oauth_access_token(conn)
        headers = {"Authorization": f"Bearer {access_tok}"}
        q_parts: List[str] = []
        if unread_only:
            q_parts.append("is:unread")
        if (query or "").strip():
            q_parts.append(query.strip())
        params: Dict[str, Any] = {"maxResults": limit}
        if q_parts:
            params["q"] = " ".join(q_parts)
        resp = requests.get(f"{GMAIL_API_BASE}/messages", headers=headers, params=params, timeout=15)
        if resp.status_code != 200:
            raise ValueError(f"Gmail API list error ({resp.status_code}): {resp.text[:220]}")
        refs = (resp.json() or {}).get("messages") or []
        out: List[Dict[str, Any]] = []
        for ref in refs[:limit]:
            mid = str(ref.get("id") or "")
            if not mid:
                continue
            r_det = requests.get(
                f"{GMAIL_API_BASE}/messages/{mid}",
                headers=headers,
                params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
                timeout=12,
            )
            if r_det.status_code != 200:
                continue
            d = r_det.json() or {}
            hdrs = {
                str(h.get("name") or "").lower(): str(h.get("value") or "")
                for h in ((d.get("payload") or {}).get("headers") or [])
                if isinstance(h, dict)
            }
            labels = set(d.get("labelIds") or [])
            out.append(
                {
                    "id": mid,
                    "from": hdrs.get("from", ""),
                    "subject": hdrs.get("subject", "(No subject)"),
                    "date": hdrs.get("date", ""),
                    "snippet": html.unescape(str(d.get("snippet") or "")),
                    "unread": "UNREAD" in labels,
                }
            )
        return out

    # IMAP App Password mode
    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    try:
        imap.login(cfg["gmail_address"], cfg["gmail_app_password"])
        imap.select("INBOX", readonly=True)
        criteria_parts: List[str] = []
        if unread_only:
            criteria_parts.append("UNSEEN")
        q_clean = (query or "").replace('"', " ").strip()
        if q_clean:
            criteria_parts.append(f'(OR SUBJECT "{q_clean}" FROM "{q_clean}")')
        criteria = " ".join(criteria_parts) if criteria_parts else "ALL"
        typ, data = imap.uid("search", None, criteria)
        if typ != "OK":
            raise ValueError("IMAP search failed.")
        uids = (data[0] or b"").split()
        latest_uids = list(reversed(uids[-limit:]))
        messages_out: List[Dict[str, Any]] = []
        for uid_b in latest_uids:
            uid_s = uid_b.decode("ascii", errors="ignore")
            typ_f, fetched = imap.uid("fetch", uid_b, "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if typ_f != "OK" or not fetched:
                continue
            raw_hdr = b""
            flags_str = ""
            for item in fetched:
                if isinstance(item, tuple):
                    flags_str += item[0].decode("utf-8", errors="ignore")
                    raw_hdr += item[1]
            parsed_hdr = message_from_bytes(raw_hdr)
            messages_out.append(
                {
                    "id": uid_s,
                    "from": _decode_mime_header(parsed_hdr.get("From")),
                    "subject": _decode_mime_header(parsed_hdr.get("Subject")) or "(No subject)",
                    "date": _decode_mime_header(parsed_hdr.get("Date")),
                    "snippet": "",
                    "unread": "\\Seen" not in flags_str,
                }
            )
        return messages_out
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def read_gmail_message(conn: sqlite3.Connection, message_id: str) -> Dict[str, Any]:
    cfg = _require_gmail_ready(conn)
    mid = (message_id or "").strip()
    if not mid:
        raise ValueError("message_id is required.")
    mode = cfg.get("gmail_auth_mode") or "app_password"

    if mode == "oauth2":
        access_tok, _ = _ensure_valid_oauth_access_token(conn)
        resp = requests.get(
            f"{GMAIL_API_BASE}/messages/{mid}",
            headers={"Authorization": f"Bearer {access_tok}"},
            params={"format": "full"},
            timeout=15,
        )
        if resp.status_code != 200:
            raise ValueError(f"Gmail read error ({resp.status_code}): {resp.text[:200]}")
        d = resp.json() or {}
        payload = d.get("payload") or {}
        hdrs = {
            str(h.get("name") or "").lower(): str(h.get("value") or "")
            for h in (payload.get("headers") or [])
            if isinstance(h, dict)
        }
        plains, htmls = _parse_gmail_oauth_payload(payload)
        body_text = "\n".join(p.strip() for p in plains if p.strip())[:4000]
        if not body_text and htmls:
            body_text = _strip_html("\n".join(htmls))[:4000]
        return {
            "id": mid,
            "from": hdrs.get("from", ""),
            "to": hdrs.get("to", ""),
            "subject": hdrs.get("subject", "(No subject)"),
            "date": hdrs.get("date", ""),
            "body": body_text or html.unescape(str(d.get("snippet") or "")),
        }

    imap = imaplib.IMAP4_SSL("imap.gmail.com", 993)
    try:
        imap.login(cfg["gmail_address"], cfg["gmail_app_password"])
        imap.select("INBOX", readonly=True)
        typ, fetched = imap.uid("fetch", mid.encode("ascii"), "(RFC822)")
        if typ != "OK" or not fetched:
            raise ValueError(f"Message '{mid}' not found.")
        raw_bytes = b""
        for item in fetched:
            if isinstance(item, tuple):
                raw_bytes += item[1]
        msg = message_from_bytes(raw_bytes)
        return {
            "id": mid,
            "from": _decode_mime_header(msg.get("From")),
            "to": _decode_mime_header(msg.get("To")),
            "subject": _decode_mime_header(msg.get("Subject")) or "(No subject)",
            "date": _decode_mime_header(msg.get("Date")),
            "body": _extract_email_body(msg),
        }
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _is_self_only_recipient(to_address: str, own_address: str) -> bool:
    own = parseaddr(own_address or "")[1].strip().lower()
    if not own or "@" not in own:
        return False
    addrs = [addr.strip().lower() for _, addr in getaddresses([to_address or ""]) if addr and "@" in addr]
    if not addrs:
        return False
    return all(a == own for a in addrs)


def transmit_gmail_now(
    conn: sqlite3.Connection,
    *,
    to_address: str,
    subject: str,
    body: str,
) -> Dict[str, Any]:
    """Actually send an email via Gmail (called only after self-send verification or explicit UI/Telegram approval)."""
    cfg = _require_gmail_ready(conn)
    clean_to = (to_address or "").strip()
    if not clean_to or "@" not in clean_to:
        raise ValueError("A valid recipient email address is required.")

    from_addr = str(cfg.get("gmail_address") or "").strip()
    msg = EmailMessage()
    if from_addr:
        msg["From"] = from_addr
    msg["To"] = clean_to
    msg["Subject"] = (subject or "Message from Metis").strip()[:240]
    msg.set_content(body or "")

    mode = cfg.get("gmail_auth_mode") or "app_password"
    if mode == "oauth2":
        access_tok, detected_email = _ensure_valid_oauth_access_token(conn)
        if not msg["From"] and detected_email:
            msg["From"] = detected_email
        raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        resp = requests.post(
            f"{GMAIL_API_BASE}/messages/send",
            headers={"Authorization": f"Bearer {access_tok}"},
            json={"raw": raw_b64},
            timeout=15,
        )
        if resp.status_code not in (200, 202):
            raise ValueError(f"Gmail send error ({resp.status_code}): {resp.text[:220]}")
        return {"status": "sent", "mode": "oauth2", "to": clean_to, "subject": msg["Subject"]}

    smtp = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15)
    try:
        smtp.login(cfg["gmail_address"], cfg["gmail_app_password"])
        smtp.send_message(msg)
        return {"status": "sent", "mode": "app_password", "to": clean_to, "subject": msg["Subject"]}
    finally:
        try:
            smtp.quit()
        except Exception:
            pass


def send_or_stage_gmail(
    conn: sqlite3.Connection,
    *,
    to_address: str,
    subject: str,
    body: str,
    source_channel: str = "web",
) -> Dict[str, Any]:
    """Send immediately ONLY if emailing yourself; otherwise stage in metis_pending_actions."""
    cfg = _require_gmail_ready(conn)
    clean_to = (to_address or "").strip()
    if clean_to.lower() in {"", "self", "me", "myself"}:
        clean_to = str(cfg.get("gmail_address") or "").strip()
        if not clean_to:
            raise ValueError("Your Gmail address is not configured yet in Metis Comms settings.")
    parsed = [addr for _, addr in getaddresses([clean_to]) if addr and "@" in addr]
    if not parsed:
        raise ValueError("Please provide a valid recipient email address.")

    if _is_self_only_recipient(clean_to, str(cfg.get("gmail_address") or "")):
        sent = transmit_gmail_now(conn, to_address=clean_to, subject=subject, body=body)
        return {"status": "sent", **sent}

    pending = create_pending_action(
        conn,
        action_type="send_external_email",
        title=f"Send Email to {clean_to}",
        summary=f"Subject: {(subject or '').strip()[:120]}",
        payload={
            "to": clean_to,
            "subject": (subject or "").strip()[:240],
            "body": (body or "").strip()[:8000],
        },
        source_channel=source_channel,
    )
    return {"status": "pending_approval", "pending_action": pending}


def test_gmail_connection(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Verify Gmail connectivity cleanly by reading up to 3 recent headers."""
    msgs = list_gmail_messages(conn, max_results=3)
    cfg = get_metis_config(conn)
    return {
        "ok": True,
        "mode": cfg.get("gmail_auth_mode") or "app_password",
        "gmail_address": cfg.get("gmail_address") or "",
        "sample_count": len(msgs),
    }
