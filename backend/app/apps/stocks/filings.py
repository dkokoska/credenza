from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import html
import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse
import xml.etree.ElementTree as ET

import requests

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    call_gemini_json,
    call_local_loaded_json,
    get_effective_input_char_budget,
    get_last_llm_model_used,
    is_interactive_local_llm_busy,
)
from ...core.url_safety import validate_outbound_url
from .insider import SEC_HEADERS
from .news import _clean_company_name
from .youtube import _fetch_transcript_text, extract_video_id

_CIK_TTL_SECONDS = 86400
_FILINGS_TTL_SECONDS = 1800
_MAX_SUBMISSIONS_ENTRIES = 32
_SUBMISSIONS_LOCK = threading.Lock()
_CIK_CACHE: Dict[str, Any] = {"ts": None, "map": {}}
_SUBMISSIONS_CACHE: Dict[str, Tuple[datetime, Dict[str, Any]]] = {}

_WEB_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_HREF_YT_RE = re.compile(r'href=["\'](https?://(?:www\.)?(?:youtube\.com|youtu\.be)/[^"\'\s<>]+)["\']', re.IGNORECASE)
_RAW_YT_RE = re.compile(r'(https?://(?:www\.)?youtube\.com/(?:@|channel/|c/|user/)[^"\'\s<>\\]+)', re.IGNORECASE)
_JSONLD_RE = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_BLOCKED_YT_SEGMENTS = ("/watch", "/embed", "/shorts", "/playlist", "/results", "/redirect", "/share", "/feed")
_YT_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YT_CALL_PHRASE_RE = re.compile(
    r"(?:earnings\s+(?:conference\s+)?call|conference\s+call|earnings\s+webcast|results\s+call|q[1-4]\s+(?:fy\s*\d{2,4}|\d{4})\s+(?:earnings|results|call))",
    re.IGNORECASE,
)
_YT_QUARTER_RE = re.compile(
    r"\b(Q[1-4])\s*(?:FY\s*'?\s*(\d{2,4})|(\d{4}))\b|\b(FY)\s*'?\s*(\d{2,4})\b|\b(H[12])\s*(\d{4})\b",
    re.IGNORECASE,
)
_YT_LIKELY_PUBLISHERS = (
    "castify",
    "earnmoar",
    "benzinga",
    "quartr",
    "earnings",
    "investor",
    "seeking alpha",
    "motley fool",
    "yahoo finance",
)


def _get_cached_ai_local(conn: sqlite3.Connection, cache_key: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        "SELECT payload_json FROM ai_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    try:
        parsed = json.loads(row["payload_json"])
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _save_cached_ai_local(
    conn: sqlite3.Connection,
    cache_key: str,
    payload: Dict[str, Any],
    model_used: str,
) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO ai_cache (cache_key, payload_json, model_used, created_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            model_used = excluded.model_used,
            created_at = excluded.created_at
        """,
        (cache_key, json.dumps(payload), model_used, now_iso),
    )
    conn.commit()


def _html_to_text(raw_html: str) -> str:
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw_html or "")
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    return _WS_RE.sub(" ", cleaned).strip()


def _get_cik_map() -> Dict[str, str]:
    now = datetime.now(timezone.utc)
    if (
        _CIK_CACHE["ts"] is not None
        and _CIK_CACHE["map"]
        and (now - _CIK_CACHE["ts"]).total_seconds() < _CIK_TTL_SECONDS
    ):
        return _CIK_CACHE["map"]

    resp = requests.get(
        "https://www.sec.gov/files/company_tickers.json",
        headers=SEC_HEADERS,
        timeout=12,
    )
    if resp.status_code != 200:
        raise ValueError(f"SEC ticker lookup failed (HTTP {resp.status_code}).")
    raw = resp.json()
    mapping: Dict[str, str] = {}
    items = raw.values() if isinstance(raw, dict) else []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        tkr = str(entry.get("ticker") or "").strip().upper()
        cik_raw = entry.get("cik_str")
        if not tkr or cik_raw is None:
            continue
        try:
            cik = str(int(cik_raw)).zfill(10)
        except (TypeError, ValueError):
            continue
        mapping[tkr] = cik
    _CIK_CACHE["ts"] = now
    _CIK_CACHE["map"] = mapping
    return mapping


def _get_cik_for_symbol(symbol: str) -> Optional[str]:
    sym = symbol.strip().upper()
    if not sym:
        return None
    mapping = _get_cik_map()
    candidates = [sym, sym.replace(".", "-"), sym.replace("-", ".")]
    for cand in candidates:
        if cand in mapping:
            return mapping[cand]
    return None


def _get_submissions_json(cik: str, force_refresh: bool = False) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    if not force_refresh:
        with _SUBMISSIONS_LOCK:
            cached = _SUBMISSIONS_CACHE.get(cik)
            if cached is not None:
                ts, data = cached
                if (now - ts).total_seconds() < _FILINGS_TTL_SECONDS:
                    return data
                _SUBMISSIONS_CACHE.pop(cik, None)

    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    resp = requests.get(url, headers=SEC_HEADERS, timeout=12)
    if resp.status_code != 200:
        raise ValueError(f"SEC submissions lookup failed (HTTP {resp.status_code}).")
    data = resp.json()
    with _SUBMISSIONS_LOCK:
        expired = [
            k for k, (ts, _) in _SUBMISSIONS_CACHE.items()
            if (now - ts).total_seconds() >= _FILINGS_TTL_SECONDS
        ]
        for k in expired:
            _SUBMISSIONS_CACHE.pop(k, None)
        while len(_SUBMISSIONS_CACHE) >= _MAX_SUBMISSIONS_ENTRIES and cik not in _SUBMISSIONS_CACHE:
            oldest_key = min(_SUBMISSIONS_CACHE, key=lambda k: _SUBMISSIONS_CACHE[k][0])
            _SUBMISSIONS_CACHE.pop(oldest_key, None)
        _SUBMISSIONS_CACHE[cik] = (now, data)
    return data


def _cached_brief_accessions(conn: sqlite3.Connection, symbol: str) -> set[str]:
    prefix = f"filing_brief:{symbol}:"
    rows = conn.execute(
        "SELECT cache_key FROM ai_cache WHERE cache_key LIKE ?",
        (f"{prefix}%",),
    ).fetchall()
    return {str(r["cache_key"])[len(prefix):] for r in rows}


def get_sec_filings_for_stock(
    conn: sqlite3.Connection,
    symbol: str,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    now_iso = datetime.now(timezone.utc).isoformat()
    latest_brief = _get_cached_ai_local(conn, f"filing_brief_latest:{sym}")

    try:
        cik = _get_cik_for_symbol(sym)
    except Exception:
        cik = None

    if not cik:
        return {
            "symbol": sym,
            "cik": None,
            "filings": [],
            "latest_brief": latest_brief,
            "updated_at": now_iso,
        }

    sub = _get_submissions_json(cik, force_refresh=force_refresh)
    recent = ((sub.get("filings") or {}).get("recent")) or {}
    forms = recent.get("form") or []
    accessions = recent.get("accessionNumber") or []
    filing_dates = recent.get("filingDate") or []
    report_dates = recent.get("reportDate") or []
    primary_docs = recent.get("primaryDocument") or []
    descriptions = recent.get("primaryDocDescription") or []
    items_list = recent.get("items") or []

    cik_int = str(int(cik))
    cached_accs = _cached_brief_accessions(conn, sym)
    picked_10q: List[Dict[str, Any]] = []
    picked_10k: List[Dict[str, Any]] = []
    picked_8k: List[Dict[str, Any]] = []

    count = len(forms)
    for idx in range(count):
        form = str(forms[idx] or "").strip().upper()
        if form not in ("10-Q", "10-K", "8-K"):
            continue
        acc = str(accessions[idx] or "").strip() if idx < len(accessions) else ""
        f_date = str(filing_dates[idx] or "").strip() if idx < len(filing_dates) else ""
        r_date = (str(report_dates[idx] or "").strip() or None) if idx < len(report_dates) else None
        doc = str(primary_docs[idx] or "").strip() if idx < len(primary_docs) else ""
        desc = str(descriptions[idx] or "").strip() if idx < len(descriptions) else ""
        raw_items = items_list[idx] if idx < len(items_list) else []
        if isinstance(raw_items, list):
            items_str = ",".join(str(x) for x in raw_items)
        else:
            items_str = str(raw_items or "")

        is_earnings = form == "8-K" and "2.02" in items_str
        if form == "8-K" and not is_earnings and len(picked_8k) >= 6:
            continue

        acc_nodash = acc.replace("-", "")
        base_dir = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"
        filing_url = f"{base_dir}/{doc}" if doc else f"{base_dir}/{acc}-index.htm"
        index_url = f"{base_dir}/{acc}-index.htm"

        entry = {
            "accession_number": acc,
            "form": form,
            "filing_date": f_date,
            "report_date": r_date,
            "primary_document": doc,
            "description": desc or ("Results of Operations (Item 2.02)" if is_earnings else form),
            "is_earnings_release": is_earnings,
            "filing_url": filing_url,
            "index_url": index_url,
            "has_summary": acc in cached_accs,
        }

        if form == "10-Q" and len(picked_10q) < 4:
            picked_10q.append(entry)
        elif form == "10-K" and len(picked_10k) < 2:
            picked_10k.append(entry)
        elif form == "8-K":
            picked_8k.append(entry)

        if len(picked_10q) >= 4 and len(picked_10k) >= 2 and len([x for x in picked_8k if x["is_earnings_release"]]) >= 4 and len(picked_8k) >= 6:
            break

    # Prioritize newest Item 2.02 earnings 8-Ks before general 8-Ks, keep up to 6 8-Ks
    earnings_first = sorted(
        [x for x in picked_8k if x["is_earnings_release"]],
        key=lambda x: x.get("filing_date") or "",
        reverse=True,
    )[:4]
    other_8k = sorted(
        [x for x in picked_8k if not x["is_earnings_release"]],
        key=lambda x: x.get("filing_date") or "",
        reverse=True,
    )[: max(0, 6 - len(earnings_first))]
    combined = picked_10q + picked_10k + earnings_first + other_8k
    combined.sort(key=lambda x: (x.get("filing_date") or "", 1 if x.get("is_earnings_release") else 0), reverse=True)

    return {
        "symbol": sym,
        "cik": cik,
        "filings": combined,
        "latest_brief": latest_brief,
        "updated_at": now_iso,
    }


def _resolve_best_8k_doc_url(filing_url: str, accession_number: str) -> str:
    """For 8-K filings, prefer Exhibit 99.1 earnings release when available in index.json."""
    try:
        filing_url = validate_outbound_url(filing_url, allowed_hosts={"sec.gov"}, allow_subdomains=True)
        acc_nodash = accession_number.replace("-", "")
        if f"/{acc_nodash}/" not in filing_url:
            return filing_url
        base_dir = filing_url.rsplit("/", 1)[0]
        idx_resp = requests.get(f"{base_dir}/index.json", headers=SEC_HEADERS, timeout=10)
        if idx_resp.status_code != 200:
            return filing_url
        items = (((idx_resp.json() or {}).get("directory") or {}).get("item")) or []
        for it in items:
            name = str(it.get("name") or "")
            low = name.lower()
            if not low.endswith((".htm", ".html", ".txt")):
                continue
            if re.search(r"(99[-_.]?1|ex99|release|earnings)", low):
                return f"{base_dir}/{name}"
    except Exception:
        pass
    return filing_url


def _resolve_primary_filing_doc_url(filing_url: str, accession_number: str) -> str:
    """Resolve an SEC -index.htm page to its main 10-Q/10-K HTML document via index.json."""
    try:
        filing_url = validate_outbound_url(filing_url, allowed_hosts={"sec.gov"}, allow_subdomains=True)
        base_dir = filing_url.rsplit("/", 1)[0]
        idx_resp = requests.get(f"{base_dir}/index.json", headers=SEC_HEADERS, timeout=10)
        if idx_resp.status_code != 200:
            return filing_url
        items = (((idx_resp.json() or {}).get("directory") or {}).get("item")) or []
        candidates: List[Tuple[int, str]] = []
        for it in items:
            name = str(it.get("name") or "")
            low = name.lower()
            if not low.endswith((".htm", ".html")):
                continue
            if (
                low.endswith(("-index.htm", "-index.html"))
                or re.match(r"^r\d+\.htm", low)
                or low in ("filingsummary.htm", "financial_report.htm")
                or re.match(r"^(?:ex|exhibit)[-_.]?\d", low)
            ):
                continue
            try:
                size_val = int(it.get("size") or 0)
            except (TypeError, ValueError):
                size_val = 0
            candidates.append((size_val, f"{base_dir}/{name}"))
        if candidates:
            candidates.sort(key=lambda pair: pair[0], reverse=True)
            return candidates[0][1]
    except Exception:
        pass
    return filing_url


_ITEM_HEADING_RE = re.compile(r"\bitem\s+\d+[a-z]?\.", re.IGNORECASE)
_TOC_PAGE_ITEM_RE = re.compile(r"\b\d{1,3}\s+item\b", re.IGNORECASE)


def _find_section_body(
    text: str,
    anchors: Tuple[str, ...],
    min_body_chars: int = 1200,
) -> int:
    """Locate the actual filing section body, skipping Table-of-Contents entries near the top."""
    lower = text.lower()
    text_len = len(text)
    if text_len == 0:
        return -1

    all_matches: List[int] = []
    for anchor in anchors:
        start = 0
        while True:
            pos = lower.find(anchor, start)
            if pos == -1:
                break
            if pos + min_body_chars < text_len:
                all_matches.append(pos)
            start = pos + len(anchor)

    if not all_matches:
        return -1

    all_matches.sort()
    has_later_candidate = any(p > text_len * 0.15 for p in all_matches)

    for pos in all_matches:
        window = lower[pos + 12 : pos + 240]
        is_early = pos < text_len * 0.20
        looks_like_toc = is_early and (
            bool(_ITEM_HEADING_RE.search(window))
            or bool(_TOC_PAGE_ITEM_RE.search(window))
            or has_later_candidate
        )
        if not looks_like_toc:
            return pos

    return all_matches[-1]


def _slice_filing_text(text: str, form: str, limit: int = 18000) -> str:
    if len(text) <= limit:
        return text
    if form.upper() in ("10-Q", "10-K"):
        pos = _find_section_body(
            text,
            (
                "management's discussion and analysis",
                "management’s discussion and analysis",
                "item 2. management",
                "item 7. management",
            ),
            min_body_chars=2000,
        )
        if pos != -1:
            return text[pos : pos + limit]
    return text[:limit]


def summarize_sec_filing(
    conn: sqlite3.Connection,
    symbol: str,
    accession_number: str,
    form: str,
    primary_document: str,
    filing_url: str,
    filing_date: Optional[str] = None,
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    acc = accession_number.strip()
    form_clean = form.strip().upper() or "10-Q"
    cache_key = f"filing_brief:{sym}:{acc}"

    if not force_refresh:
        cached = _get_cached_ai_local(conn, cache_key)
        if cached:
            return cached

    filing_url = validate_outbound_url(filing_url, allowed_hosts={"sec.gov"}, allow_subdomains=True)
    api_key = "" if local_only else _require_gemini_key(conn)

    if form_clean == "8-K":
        target_url = _resolve_best_8k_doc_url(filing_url, acc)
    elif form_clean in ("10-Q", "10-Q/A", "10-K", "10-K/A") and filing_url.lower().endswith(
        ("-index.htm", "-index.html")
    ):
        target_url = _resolve_primary_filing_doc_url(filing_url, acc)
    else:
        target_url = filing_url
    try:
        resp = requests.get(target_url, headers=SEC_HEADERS, timeout=18)
        if resp.status_code != 200 and target_url != filing_url:
            resp = requests.get(filing_url, headers=SEC_HEADERS, timeout=18)
    except requests.RequestException as exc:
        raise ValueError(f"Failed to download SEC filing: {exc}") from exc
    if resp.status_code != 200:
        raise ValueError(f"Could not download SEC filing document (HTTP {resp.status_code}).")
    resp.encoding = "utf-8"

    clean_text = _html_to_text(resp.text)
    if len(clean_text) < 100:
        raise ValueError("SEC filing returned insufficient readable text.")
    excerpt_limit = get_effective_input_char_budget(
        conn, "stocks", cloud_chars=28000, local_min_chars=18000, local_max_chars=96000
    )
    excerpt = _slice_filing_text(clean_text, form_clean, limit=excerpt_limit)

    prompt = (
        f"You are an institutional equity research analyst summarizing an SEC {form_clean} filing for {sym}.\n"
        "Extract concrete financial results, forward guidance shifts, segment drivers, and risk changes strictly from the filing excerpt below.\n\n"
        f"Filing Metadata:\n{json.dumps({'symbol': sym, 'form': form_clean, 'accession_number': acc, 'primary_document': primary_document})}\n\n"
        f"Filing Text Excerpt:\n{excerpt}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence takeaway on the quarter/annual results or release\n'
        '- "tone": one of "Bullish", "Neutral", or "Cautious"\n'
        '- "executive_summary": 2-3 sentences summarizing top/bottom-line performance, margin/cash flow dynamics, and management outlook\n'
        '- "key_metrics": array of 3-5 concise bullet strings with specific reported figures (revenue, EPS, margins, FCF, YoY %)\n'
        '- "guidance_updates": array of 1-3 concise bullet strings on raised/lowered/maintained outlook or capex plans (or empty array if none stated)\n'
        '- "segment_highlights": array of 2-3 bullet strings on business unit / product / geographic trends\n'
        '- "risk_flags": array of 1-3 bullet strings on key risks, headwinds, legal/regulatory, or balance-sheet flags\n'
        '- "valuation_signals": object with {"margin_durability": "expanding_structural|stable|cyclical_peak|compressing", "moat_trend": "widening|stable|eroding", "growth_confidence": "accelerating|confirmed|decelerating", "segment_mix_shift": "positive|neutral|negative", "rationale": "1 concise sentence"}\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=90)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.2)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    tone = str(parsed.get("tone") or "Neutral").strip()
    if tone not in ("Bullish", "Neutral", "Cautious"):
        tone = "Neutral"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "symbol": sym,
        "accession_number": acc,
        "form": form_clean,
        "filing_date": filing_date,
        "headline": str(parsed.get("headline") or f"{sym} SEC {form_clean} Summary").strip(),
        "tone": tone,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "key_metrics": _str_list(parsed.get("key_metrics"), 6),
        "guidance_updates": _str_list(parsed.get("guidance_updates"), 4),
        "segment_highlights": _str_list(parsed.get("segment_highlights"), 4),
        "risk_flags": _str_list(parsed.get("risk_flags"), 4),
        "valuation_signals": parsed.get("valuation_signals") if isinstance(parsed.get("valuation_signals"), dict) else None,
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai_local(conn, cache_key, result, result["model_used"])
    latest_key = f"filing_brief_latest:{sym}"
    prev_latest = _get_cached_ai_local(conn, latest_key)
    prev_date = prev_latest.get("filing_date") if isinstance(prev_latest, dict) else None
    if not prev_latest or not prev_date or not filing_date or filing_date >= prev_date:
        _save_cached_ai_local(conn, latest_key, result, result["model_used"])
    return result


def get_cached_filing_diff(
    conn: sqlite3.Connection,
    symbol: str,
    form: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    sym = symbol.strip().upper()
    if form:
        form_clean = form.strip().upper()
        if form_clean in ("10-Q", "10-K"):
            return _get_cached_ai_local(conn, f"filing_diff:{sym}:{form_clean}")
    return _get_cached_ai_local(conn, f"filing_diff_latest:{sym}")


def _extract_diff_sections(text: str, form: str, limit: int = 14000) -> str:
    """Extract Risk Factors (Item 1A) + MD&A (Item 2/7) slices for YoY comparison."""
    if len(text) <= limit:
        return text

    risk_budget = max(3500, int(limit * 0.40))
    mda_budget = max(5000, limit - risk_budget)
    risk_pos = _find_section_body(
        text,
        ("item 1a. risk factors", "item 1a risk factors", "risk factors"),
        min_body_chars=1000,
    )
    risk_slice = text[risk_pos : risk_pos + risk_budget] if risk_pos != -1 else ""

    mda_anchors = (
        ("item 7. management", "management's discussion and analysis", "management’s discussion and analysis")
        if form.upper() == "10-K"
        else ("item 2. management", "management's discussion and analysis", "management’s discussion and analysis")
    )
    mda_pos = _find_section_body(text, mda_anchors, min_body_chars=1500)
    mda_slice = text[mda_pos : mda_pos + mda_budget] if mda_pos != -1 else ""

    combined = "\n\n".join(s for s in (risk_slice, mda_slice) if s)
    if combined:
        return combined[:limit]
    return text[:limit]


def diff_sec_filings(
    conn: sqlite3.Connection,
    symbol: str,
    form: str = "10-Q",
    force_refresh: bool = False,
    local_only: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    form_clean = (form or "10-Q").strip().upper()
    if form_clean not in ("10-Q", "10-K"):
        raise ValueError("Form must be '10-Q' or '10-K'.")

    cache_key = f"filing_diff:{sym}:{form_clean}"
    if not force_refresh:
        cached = _get_cached_ai_local(conn, cache_key)
        if cached:
            return cached

    api_key = "" if local_only else _require_gemini_key(conn)
    cik = _get_cik_for_symbol(sym)
    if not cik:
        raise ValueError(f"Could not resolve SEC CIK for '{sym}'.")

    sub = _get_submissions_json(cik, force_refresh=force_refresh)
    recent = (sub.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    filing_dates = recent.get("filingDate") or []
    accs = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    cik_int = str(int(cik))

    matches: List[Dict[str, str]] = []
    for i, f in enumerate(forms):
        if str(f or "").upper() != form_clean:
            continue
        acc = str(accs[i] if i < len(accs) else "")
        doc = str(docs[i] if i < len(docs) else "")
        f_date = str(filing_dates[i] if i < len(filing_dates) else "")
        if not acc or not doc or not f_date:
            continue
        acc_nodash = acc.replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
        matches.append({"accession_number": acc, "filing_date": f_date, "url": url})

    matches.sort(key=lambda x: x["filing_date"], reverse=True)
    if len(matches) < 2:
        raise ValueError(f"Fewer than two {form_clean} filings found on SEC EDGAR for {sym}.")

    current = matches[0]
    prior = None
    if form_clean == "10-K":
        prior = matches[1]
    else:
        try:
            cur_dt = datetime.strptime(current["filing_date"][:10], "%Y-%m-%d")
            candidates: List[Tuple[int, Dict[str, str]]] = []
            for cand in matches[1:]:
                try:
                    c_dt = datetime.strptime(cand["filing_date"][:10], "%Y-%m-%d")
                    delta_days = (cur_dt - c_dt).days
                    if 270 <= delta_days <= 460:
                        candidates.append((abs(delta_days - 365), cand))
                except ValueError:
                    continue
            if candidates:
                candidates.sort(key=lambda x: x[0])
                prior = candidates[0][1]
        except ValueError:
            prior = None
        if prior is None:
            prior = matches[4] if len(matches) > 4 else matches[-1]

    cur_url = validate_outbound_url(current["url"], allowed_hosts={"sec.gov"}, allow_subdomains=True)
    prior_url = validate_outbound_url(prior["url"], allowed_hosts={"sec.gov"}, allow_subdomains=True)

    try:
        cur_resp = requests.get(cur_url, headers=SEC_HEADERS, timeout=18)
        prior_resp = requests.get(prior_url, headers=SEC_HEADERS, timeout=18)
    except requests.RequestException as exc:
        raise ValueError(f"Failed to download SEC filings for comparison: {exc}") from exc

    if cur_resp.status_code != 200 or prior_resp.status_code != 200:
        raise ValueError("Could not download both SEC filings for YoY comparison.")
    cur_resp.encoding = "utf-8"
    prior_resp.encoding = "utf-8"

    total_diff_budget = get_effective_input_char_budget(
        conn, "stocks", cloud_chars=28000, local_min_chars=16000, local_max_chars=90000
    )
    per_filing_limit = max(8000, total_diff_budget // 2)
    cur_text = _extract_diff_sections(_html_to_text(cur_resp.text), form_clean, limit=per_filing_limit)
    prior_text = _extract_diff_sections(_html_to_text(prior_resp.text), form_clean, limit=per_filing_limit)
    if len(cur_text) < 100 or len(prior_text) < 100:
        raise ValueError("SEC filings returned insufficient readable text for comparison.")

    prompt = (
        f"You are an institutional forensic equity analyst comparing {sym}'s latest {form_clean} ({current['filing_date']}) "
        f"against its prior-year {form_clean} ({prior['filing_date']}).\n"
        "Identify concrete wording shifts, demand/backlog changes, pricing/margin commentary shifts, customer concentration disclosures, "
        "and newly added vs eased Risk Factors.\n\n"
        f"PRIOR-YEAR {form_clean} ({prior['filing_date']}):\n{prior_text}\n\n"
        f"CURRENT {form_clean} ({current['filing_date']}):\n{cur_text}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "headline": crisp 1-sentence summary of the most consequential YoY language shift\n'
        '- "risk_drift": one of "Escalating", "Stable", or "Improving"\n'
        '- "executive_summary": 2-3 sentences comparing demand tone, margin commentary, and risk posture YoY\n'
        '- "demand_and_backlog_shifts": array of 1-4 concise strings on order trends, lead times, or digestion language\n'
        '- "margin_and_pricing_shifts": array of 1-4 concise strings on gross margin, discounting, or cost pressures\n'
        '- "customer_concentration_changes": array of 0-3 concise strings on top customer % concentration or hyperscaler dependency shifts\n'
        '- "new_risk_factors": array of 1-4 concise strings on newly added or sharpened risk disclosures\n'
        '- "removed_or_eased_risks": array of 0-3 concise strings on risks softened or removed YoY\n'
    )

    if local_only:
        parsed, actual_model = call_local_loaded_json(conn, prompt, temperature=0.2, timeout=95)
    else:
        parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=60)
        actual_model = get_last_llm_model_used() or DEFAULT_GEMINI_MODEL
    drift = str(parsed.get("risk_drift") or "Stable").strip().title()
    if drift not in ("Escalating", "Stable", "Improving"):
        drift = "Stable"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "symbol": sym,
        "form": form_clean,
        "current_filing_date": current["filing_date"],
        "prior_filing_date": prior["filing_date"],
        "current_accession": current["accession_number"],
        "prior_accession": prior["accession_number"],
        "current_url": cur_url,
        "prior_url": prior_url,
        "headline": str(parsed.get("headline") or f"{sym} YoY {form_clean} Filing Diff").strip(),
        "risk_drift": drift,
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "demand_and_backlog_shifts": _str_list(parsed.get("demand_and_backlog_shifts"), 4),
        "margin_and_pricing_shifts": _str_list(parsed.get("margin_and_pricing_shifts"), 4),
        "customer_concentration_changes": _str_list(parsed.get("customer_concentration_changes"), 3),
        "new_risk_factors": _str_list(parsed.get("new_risk_factors"), 4),
        "removed_or_eased_risks": _str_list(parsed.get("removed_or_eased_risks"), 3),
        "model_used": actual_model,
        "generated_at": now_iso,
    }
    _save_cached_ai_local(conn, cache_key, result, result["model_used"])
    _save_cached_ai_local(conn, f"filing_diff_latest:{sym}", result, result["model_used"])
    return result


def get_cached_call_analysis(conn: sqlite3.Connection, symbol: str) -> Optional[Dict[str, Any]]:
    return _get_cached_ai_local(conn, f"call_brief:{symbol.strip().upper()}")


def analyze_earnings_call(
    conn: sqlite3.Connection,
    symbol: str,
    transcript_text: Optional[str] = None,
    youtube_url: Optional[str] = None,
    quarter_label: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    cache_key = f"call_brief:{sym}"

    if not force_refresh and not (transcript_text or "").strip() and not (youtube_url or "").strip():
        cached = _get_cached_ai_local(conn, cache_key)
        if cached:
            return cached

    api_key = _require_gemini_key(conn)

    raw_yt = (youtube_url or "").strip()
    raw_txt = (transcript_text or "").strip()
    source_type = "transcript"
    source_url: Optional[str] = None

    if raw_yt:
        vid = extract_video_id(raw_yt)
        if not vid:
            raise ValueError("Could not parse a valid YouTube video URL or ID.")
        try:
            text = _fetch_transcript_text(vid)
        except Exception as exc:
            raise ValueError(f"Could not fetch captions for YouTube video {vid}: {exc}") from exc
        if len((text or "").strip()) < 100:
            raise ValueError("Transcript for this earnings call video was empty or too short.")
        source_type = "youtube"
        source_url = f"https://www.youtube.com/watch?v={vid}"
    else:
        text = _WS_RE.sub(" ", raw_txt).strip()
        if len(text) < 150:
            raise ValueError("Please paste at least 150 characters of an earnings call transcript or provide a YouTube call URL.")

    call_budget = get_effective_input_char_budget(
        conn, "stocks", cloud_chars=36000, local_min_chars=20000, local_max_chars=100000
    )
    if len(text) > call_budget:
        prepared_len = max(8000, int(call_budget * 0.58))
        qa_len = max(6000, call_budget - prepared_len)
        prepared = text[:prepared_len]
        qa = text[-qa_len:]
        excerpt = f"[PREPARED REMARKS]\n{prepared}\n\n[ANALYST Q&A]\n{qa}"
    else:
        excerpt = text

    q_label = (quarter_label or "").strip()
    prompt = (
        f"You are an institutional equity research analyst analyzing an earnings call for {sym}.\n"
        "Extract forward guidance, management confidence/evasiveness, analyst Q&A pushback, and actionable takeaways strictly from the transcript below.\n\n"
        f"Metadata:\n{json.dumps({'symbol': sym, 'quarter_label': q_label, 'source_type': source_type})}\n\n"
        f"Call Transcript:\n{excerpt}\n\n"
        "Return a valid JSON object with these exact keys:\n"
        '- "quarter_label": inferred quarter label e.g. "Q4 2026" if obvious or keep provided label\n'
        '- "management_tone": one of "Confident", "Constructive", "Cautious", or "Defensive"\n'
        '- "headline": crisp 1-sentence synthesis of the earnings call takeaway\n'
        '- "executive_summary": 2-3 sentences summarizing prepared remarks, margin/demand commentary, and Q&A mood\n'
        '- "guidance_highlights": array of 2-4 concise bullet strings on outlook, capex, margins, or demand visibility\n'
        '- "qa_pushback": array of 2-3 concise bullet strings summarizing the toughest analyst questions and management responses\n'
        '- "key_quotes": array of 1-3 direct short verbatim executive quotes reflecting strategy or demand\n'
        '- "bullish_signals": array of 2-3 bullet strings supporting the bull thesis\n'
        '- "red_flags": array of 1-3 bullet strings highlighting risks, evasiveness, or headwinds\n'
        '- "valuation_signals": object with {"margin_durability": "expanding_structural|stable|cyclical_peak|compressing", "moat_trend": "widening|stable|eroding", "growth_confidence": "accelerating|confirmed|decelerating", "segment_mix_shift": "positive|neutral|negative", "rationale": "1 concise sentence"}\n'
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.2)
    tone = str(parsed.get("management_tone") or "Constructive").strip()
    if tone not in ("Confident", "Constructive", "Cautious", "Defensive"):
        tone = "Constructive"

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "symbol": sym,
        "quarter_label": str(parsed.get("quarter_label") or q_label).strip(),
        "source_type": source_type,
        "source_url": source_url,
        "management_tone": tone,
        "headline": str(parsed.get("headline") or f"{sym} Earnings Call Analysis").strip(),
        "executive_summary": str(parsed.get("executive_summary") or "").strip(),
        "guidance_highlights": _str_list(parsed.get("guidance_highlights"), 4),
        "qa_pushback": _str_list(parsed.get("qa_pushback"), 4),
        "key_quotes": _str_list(parsed.get("key_quotes"), 3),
        "bullish_signals": _str_list(parsed.get("bullish_signals"), 4),
        "red_flags": _str_list(parsed.get("red_flags"), 4),
        "valuation_signals": parsed.get("valuation_signals") if isinstance(parsed.get("valuation_signals"), dict) else None,
        "model_used": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
        "generated_at": now_iso,
    }
    _save_cached_ai_local(conn, cache_key, result, result["model_used"])
    return result


def _clean_channel_url(raw_url: str) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
    """Validate and normalize a YouTube channel URL, rejecting individual video/search paths."""
    raw = (raw_url or "").strip().rstrip("\\/")
    if not raw:
        return None
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if "youtube.com" not in host:
        return None
    path = parsed.path or ""
    low_path = path.lower()
    if not path or low_path == "/" or any(low_path.startswith(b) for b in _BLOCKED_YT_SEGMENTS):
        return None

    parts = [p for p in path.split("/") if p]
    if not parts:
        return None
    if parts[0].startswith("@"):
        handle = parts[0]
        return (f"https://www.youtube.com/{handle}", handle, None)
    if parts[0].lower() == "channel" and len(parts) >= 2 and parts[1].startswith("UC"):
        cid = parts[1]
        return (f"https://www.youtube.com/channel/{cid}", None, cid)
    if parts[0].lower() in ("c", "user") and len(parts) >= 2:
        return (f"https://www.youtube.com/{parts[0].lower()}/{parts[1]}", parts[1], None)
    # Single-segment vanity path (e.g. youtube.com/NVIDIA)
    if len(parts) == 1 and re.match(r"^[A-Za-z0-9_.-]{3,}$", parts[0]):
        return (f"https://www.youtube.com/{parts[0]}", parts[0], None)
    return None


def _extract_yt_from_jsonld(html_text: str) -> Optional[str]:
    for match in _JSONLD_RE.findall(html_text):
        try:
            blob = json.loads(match.strip())
        except Exception:
            continue
        stack = [blob]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                same_as = node.get("sameAs")
                if isinstance(same_as, str) and "youtube.com" in same_as.lower():
                    if _clean_channel_url(same_as):
                        return same_as
                elif isinstance(same_as, list):
                    for item in same_as:
                        if isinstance(item, str) and "youtube.com" in item.lower():
                            if _clean_channel_url(item):
                                return item
                for v in node.values():
                    if isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(node, list):
                stack.extend(node)
    return None


def _is_channel_followed(
    conn: sqlite3.Connection,
    channel_id: Optional[str],
    channel_handle: Optional[str],
) -> bool:
    try:
        rows = conn.execute("SELECT channel_id, handle FROM youtube_channels").fetchall()
    except sqlite3.OperationalError:
        return False
    norm_handle = (channel_handle or "").lstrip("@").strip().lower()
    for r in rows:
        if channel_id and str(r["channel_id"] or "").strip() == channel_id:
            return True
        r_handle = str(r["handle"] or "").lstrip("@").strip().lower()
        if norm_handle and r_handle and r_handle == norm_handle:
            return True
    return False


def discover_official_youtube_channel(
    conn: sqlite3.Connection,
    symbol: str,
    website: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    row = conn.execute("SELECT name FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    company_name = (row["name"] if row and row["name"] else sym)
    search_url = f"https://www.youtube.com/results?search_query={quote_plus(f'{company_name} earnings call')}"
    cache_key = f"yt_official:{sym}"

    site = (website or "").strip()
    now = datetime.now(timezone.utc)
    if not force_refresh:
        cached = _get_cached_ai_local(conn, cache_key)
        if cached:
            use_cached = bool(cached.get("channel_url")) or not site
            if not use_cached and site:
                checked_raw = cached.get("checked_at")
                if checked_raw:
                    try:
                        checked_dt = datetime.fromisoformat(str(checked_raw))
                        if checked_dt.tzinfo is None:
                            checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                        if (now - checked_dt) < timedelta(hours=24):
                            use_cached = True
                    except Exception:
                        use_cached = False
            if use_cached:
                res = dict(cached)
                res["search_url"] = search_url
                res["is_followed"] = _is_channel_followed(
                    conn,
                    res.get("channel_id"),
                    res.get("channel_handle"),
                )
                return res

    found_url: Optional[str] = None
    found_handle: Optional[str] = None
    found_id: Optional[str] = None
    source = "none"
    fetch_ok = False

    if site:
        if not re.match(r"^https?://", site, re.IGNORECASE):
            site = f"https://{site}"
        try:
            site = validate_outbound_url(site)
            resp = requests.get(site, headers=_WEB_HEADERS, timeout=5)
            if resp.status_code == 200:
                fetch_ok = True
                if resp.text:
                    cand = _extract_yt_from_jsonld(resp.text)
                    candidates: List[str] = [cand] if cand else []
                    candidates.extend(_HREF_YT_RE.findall(resp.text))
                    candidates.extend(_RAW_YT_RE.findall(resp.text))
                    for raw_cand in candidates:
                        cleaned = _clean_channel_url(raw_cand)
                        if cleaned:
                            found_url, found_handle, found_id = cleaned
                            source = "website"
                            break
        except Exception:
            pass

    result = {
        "symbol": sym,
        "channel_url": found_url,
        "channel_handle": found_handle,
        "channel_id": found_id,
        "channel_name": company_name if found_url else None,
        "is_followed": _is_channel_followed(conn, found_id, found_handle) if found_url else False,
        "source": source,
        "search_url": search_url,
        "checked_at": now.isoformat(),
    }
    if found_url or (site and fetch_ok):
        _save_cached_ai_local(conn, cache_key, result, "discovery")
    return result


def _extract_yt_initial_data(html_text: str) -> Optional[Dict[str, Any]]:
    if not html_text:
        return None
    markers = (
        "var ytInitialData =",
        'window["ytInitialData"] =',
        'ytInitialData"] =',
    )
    decoder = json.JSONDecoder()
    for marker in markers:
        idx = html_text.find(marker)
        if idx == -1:
            continue
        brace_idx = html_text.find("{", idx + len(marker))
        if brace_idx == -1:
            continue
        try:
            obj, _ = decoder.raw_decode(html_text, brace_idx)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _parse_duration_seconds(text: str) -> Optional[int]:
    raw = (text or "").strip()
    if not raw or not re.match(r"^\d+(?::\d{1,2}){1,2}$", raw):
        return None
    parts = [int(p) for p in raw.split(":")]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return None


def _infer_quarter_label(title: str) -> Optional[str]:
    m = _YT_QUARTER_RE.search(title or "")
    if not m:
        return None
    if m.group(1):
        q = m.group(1).upper()
        if m.group(2):
            yr = m.group(2)
            return f"{q} FY{yr}"
        if m.group(3):
            return f"{q} {m.group(3)}"
    if m.group(4) and m.group(5):
        yr = m.group(5)
        return f"FY{yr}"
    if m.group(6) and m.group(7):
        return f"{m.group(6).upper()} {m.group(7)}"
    return None


def _extract_yt_text(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    simple = node.get("simpleText")
    if isinstance(simple, str) and simple.strip():
        return simple.strip()
    runs = node.get("runs")
    if isinstance(runs, list):
        return "".join(str(r.get("text") or "") for r in runs if isinstance(r, dict)).strip()
    return ""


def _parse_youtube_search_results(
    html_text: str,
    symbol: str,
    company_name: Optional[str] = None,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    data = _extract_yt_initial_data(html_text)
    if not data:
        return []

    sym = (symbol or "").strip().upper()
    brand = _clean_company_name(company_name, sym) if company_name else None
    sym_re = re.compile(rf"(?:\${re.escape(sym)}\b|\b{re.escape(sym)}\b)") if sym else None
    brand_re = re.compile(rf"\b{re.escape(brand)}\b", re.IGNORECASE) if brand else None
    brand_low = brand.lower() if brand else ""

    seen_ids: set[str] = set()
    candidates: List[Dict[str, Any]] = []

    stack: List[Any] = [data]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            vr = node.get("videoRenderer")
            if isinstance(vr, dict):
                vid = str(vr.get("videoId") or "").strip()
                title = _extract_yt_text(vr.get("title"))
                if vid and _YT_VIDEO_ID_RE.match(vid) and title and vid not in seen_ids:
                    seen_ids.add(vid)
                    channel_name = _extract_yt_text(vr.get("ownerText")) or _extract_yt_text(
                        vr.get("longBylineText")
                    )
                    published_text = _extract_yt_text(vr.get("publishedTimeText"))
                    duration_text = _extract_yt_text(vr.get("lengthText"))
                    duration_seconds = _parse_duration_seconds(duration_text)
                    view_count_text = _extract_yt_text(vr.get("shortViewCountText")) or _extract_yt_text(
                        vr.get("viewCountText")
                    )
                    inferred_quarter = _infer_quarter_label(title)

                    score = 0
                    call_phrase_hit = bool(_YT_CALL_PHRASE_RE.search(title))
                    if call_phrase_hit:
                        score += 45
                    if re.search(r"\b(?:earnings|q[1-4])\b", title, re.IGNORECASE):
                        score += 20
                    if (sym_re and sym_re.search(title.upper())) or (brand_re and brand_re.search(title)):
                        score += 25
                    if duration_seconds is not None:
                        if 900 <= duration_seconds <= 7200:
                            score += 15
                        elif duration_seconds < 240:
                            score -= 25
                    ch_low = channel_name.lower()
                    if (brand_low and brand_low in ch_low) or any(
                        pub in ch_low for pub in _YT_LIKELY_PUBLISHERS
                    ):
                        score += 10

                    is_likely_call = bool(
                        call_phrase_hit and (duration_seconds is None or duration_seconds >= 600)
                    )
                    candidates.append(
                        {
                            "video_id": vid,
                            "title": title,
                            "channel_name": channel_name,
                            "published_text": published_text,
                            "duration_text": duration_text,
                            "duration_seconds": duration_seconds,
                            "view_count_text": view_count_text,
                            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                            "video_url": f"https://www.youtube.com/watch?v={vid}",
                            "inferred_quarter": inferred_quarter,
                            "is_likely_call": is_likely_call,
                            "match_score": score,
                        }
                    )
            for v in reversed(list(node.values())):
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            stack.extend(reversed(node))

    candidates.sort(key=lambda c: (c["match_score"], c["duration_seconds"] or 0), reverse=True)
    return candidates[: max(1, min(limit, 15))]


def search_earnings_call_videos(
    conn: sqlite3.Connection,
    symbol: str,
    query: Optional[str] = None,
    limit: int = 8,
) -> Dict[str, Any]:
    sym = symbol.strip().upper()
    if not sym:
        raise ValueError("Ticker symbol is required.")
    row = conn.execute("SELECT name FROM stocks WHERE symbol = ?", (sym,)).fetchone()
    raw_name = (row["name"] if row and row["name"] else "")
    clean_name = _clean_company_name(raw_name, sym) if raw_name else None

    explicit_q = (query or "").strip()
    if explicit_q:
        effective_query = explicit_q
    elif clean_name and clean_name.upper() != sym:
        effective_query = f"{clean_name} {sym} earnings call"
    else:
        effective_query = f"{sym} earnings call"

    search_url = f"https://www.youtube.com/results?search_query={quote_plus(effective_query)}"
    headers = {
        **_WEB_HEADERS,
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        resp = requests.get(search_url, headers=headers, timeout=10)
        resp.encoding = "utf-8"
    except requests.RequestException as exc:
        raise ValueError(f"Could not reach YouTube search: {exc}") from exc
    if resp.status_code != 200 or not resp.text:
        raise ValueError(f"YouTube search returned HTTP {resp.status_code}")

    results = _parse_youtube_search_results(
        resp.text,
        symbol=sym,
        company_name=raw_name or clean_name,
        limit=limit,
    )
    return {
        "symbol": sym,
        "query": effective_query,
        "search_url": search_url,
        "results": results,
    }


SEC_10Q_ATOM_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&CIK=&type=10-Q&company=&dateb=&owner=include&start=0&count=100&output=atom"
)
SEC_10K_ATOM_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&CIK=&type=10-K&company=&dateb=&owner=include&start=0&count=40&output=atom"
)
QUARTERLY_FILINGS_FEED_CACHE_KEY = "sec_quarterly_filings_feed"
_QUARTERLY_FEED_LOCK = threading.Lock()
_ATOM_TITLE_RE = re.compile(r"^(10-[QK](?:/A)?)\s*-\s*(.+?)\s*\((\d{1,10})\)", re.IGNORECASE)
_ATOM_ACCESSION_RE = re.compile(r"/(\d{10}-\d{2}-\d{6})-index\.htm", re.IGNORECASE)


def _parse_sec_quarterly_atom(xml_text: str, cik_to_ticker: Dict[str, str]) -> List[Dict[str, Any]]:
    """Parse SEC EDGAR current 10-Q/10-K Atom XML into normalized feed items."""
    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    rows: List[Dict[str, Any]] = []
    for elem in root.iter():
        if elem.tag.split("}", 1)[-1] != "entry":
            continue
        title = ""
        link = ""
        updated = ""
        summary_text = ""
        for child in elem:
            t = child.tag.split("}", 1)[-1]
            text = (child.text or "").strip()
            if t == "title" and not title:
                title = text
            elif t == "link" and not link:
                href = (child.attrib.get("href") or "").strip()
                if href:
                    link = href
            elif t == "updated" and not updated:
                updated = text
            elif t == "summary" and not summary_text:
                summary_text = text

        if not title or not link:
            continue
        m_title = _ATOM_TITLE_RE.match(title)
        if not m_title:
            continue
        form = m_title.group(1).upper()
        company_name = m_title.group(2).strip()
        cik = m_title.group(3).zfill(10)
        sym = cik_to_ticker.get(cik)
        if not sym:
            continue

        m_acc = _ATOM_ACCESSION_RE.search(link)
        acc = m_acc.group(1) if m_acc else ""
        if not acc:
            continue

        filing_date = updated[:10] if len(updated) >= 10 else ""
        form_group = "10-K" if form.startswith("10-K") else "10-Q"
        clean_desc = _WS_RE.sub(" ", html.unescape(_TAG_RE.sub(" ", summary_text))).strip()
        rows.append({
            "symbol": sym,
            "company_name": company_name,
            "cik": cik,
            "accession_number": acc,
            "form": form,
            "form_group": form_group,
            "filing_date": filing_date,
            "filed_at": updated or None,
            "report_date": None,
            "primary_document": "",
            "description": clean_desc or f"Form {form}",
            "filing_url": link,
            "index_url": link,
            "source": "edgar",
        })
    return rows


def _load_cached_filing_ai_maps(
    conn: sqlite3.Connection,
) -> Tuple[Dict[Tuple[str, str], Dict[str, Optional[str]]], Dict[Tuple[str, str], Dict[str, Optional[str]]]]:
    """Load cached filing AI summaries and YoY Risk/MD&A diffs in one SQLite pass."""
    brief_map: Dict[Tuple[str, str], Dict[str, Optional[str]]] = {}
    diff_map: Dict[Tuple[str, str], Dict[str, Optional[str]]] = {}
    rows = conn.execute(
        "SELECT cache_key, payload_json FROM ai_cache WHERE cache_key LIKE 'filing_brief:%' OR cache_key LIKE 'filing_diff:%'"
    ).fetchall()
    for row in rows:
        key = str(row["cache_key"] or "")
        try:
            payload = json.loads(row["payload_json"])
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        parts = key.split(":", 2)
        if len(parts) != 3:
            continue
        prefix, sym, suffix = parts
        sym_u = sym.upper()
        if prefix == "filing_brief":
            brief_map[(sym_u, suffix)] = {
                "tone": payload.get("tone"),
                "headline": payload.get("headline"),
            }
        elif prefix == "filing_diff":
            diff_map[(sym_u, suffix.upper())] = {
                "risk_drift": payload.get("risk_drift"),
            }
    return brief_map, diff_map


def _hydrate_feed_flags(conn: sqlite3.Connection, raw_feed: Dict[str, Any]) -> Dict[str, Any]:
    """Attach live book membership and cached AI flags without hitting SEC EDGAR."""
    owned_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
    }
    prebuy_syms = {
        str(r["symbol"]).upper()
        for r in conn.execute("SELECT symbol FROM prebuy_items").fetchall()
    }
    stock_rows = conn.execute("SELECT symbol, name, in_watchlist FROM stocks").fetchall()
    stock_names = {str(r["symbol"]).upper(): str(r["name"] or "") for r in stock_rows}
    watch_syms = {
        str(r["symbol"]).upper()
        for r in stock_rows
        if int(r["in_watchlist"] or 0) == 1
    }
    brief_map, diff_map = _load_cached_filing_ai_maps(conn)

    hydrated_rows: List[Dict[str, Any]] = []
    count_10q = 0
    count_10k = 0
    portfolio_matches = 0
    prebuy_matches = 0
    watchlist_matches = 0
    analyzed_count = 0

    for item in raw_feed.get("filings") or []:
        row = dict(item)
        sym = str(row.get("symbol") or "").upper()
        acc = str(row.get("accession_number") or "")
        form_u = str(row.get("form") or "10-Q").upper()
        form_group = "10-K" if form_u.startswith("10-K") else "10-Q"

        is_owned = sym in owned_syms
        in_prebuy = sym in prebuy_syms
        in_watch = sym in watch_syms
        brief_info = brief_map.get((sym, acc))
        diff_info = diff_map.get((sym, form_group))

        row["form_group"] = form_group
        row["company_name"] = row.get("company_name") or stock_names.get(sym) or sym
        row["is_owned"] = is_owned
        row["in_prebuy"] = in_prebuy
        row["in_watchlist"] = in_watch
        row["has_summary"] = brief_info is not None
        row["summary_tone"] = brief_info.get("tone") if brief_info else None
        row["summary_headline"] = brief_info.get("headline") if brief_info else None
        row["has_diff"] = diff_info is not None
        row["risk_drift"] = diff_info.get("risk_drift") if diff_info else None

        if form_group == "10-K":
            count_10k += 1
        else:
            count_10q += 1
        if is_owned:
            portfolio_matches += 1
        if in_prebuy:
            prebuy_matches += 1
        if in_watch:
            watchlist_matches += 1
        if brief_info or diff_info:
            analyzed_count += 1

        hydrated_rows.append(row)

    return {
        "filings": hydrated_rows,
        "total_filings": len(hydrated_rows),
        "count_10q": count_10q,
        "count_10k": count_10k,
        "portfolio_matches": portfolio_matches,
        "prebuy_matches": prebuy_matches,
        "watchlist_matches": watchlist_matches,
        "analyzed_count": analyzed_count,
        "updated_at": str(raw_feed.get("updated_at") or datetime.now(timezone.utc).isoformat()),
    }


def _extract_book_filings_from_submissions(
    sym: str,
    cik: str,
    company_name: str,
    sub: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Extract newest 2x 10-Q and 1x 10-K entries from an SEC submissions JSON blob."""
    recent = ((sub.get("filings") or {}).get("recent")) or {}
    forms = recent.get("form") or []
    accessions = recent.get("accessionNumber") or []
    filing_dates = recent.get("filingDate") or []
    report_dates = recent.get("reportDate") or []
    primary_docs = recent.get("primaryDocument") or []
    descriptions = recent.get("primaryDocDescription") or []

    cik_int = str(int(cik))
    picked_10q: List[Dict[str, Any]] = []
    picked_10k: List[Dict[str, Any]] = []
    sub_name = str(sub.get("name") or company_name or sym).strip()

    for idx, raw_form in enumerate(forms):
        form = str(raw_form or "").strip().upper()
        if form not in ("10-Q", "10-Q/A", "10-K", "10-K/A"):
            continue
        form_group = "10-K" if form.startswith("10-K") else "10-Q"
        if form_group == "10-Q" and len(picked_10q) >= 2:
            continue
        if form_group == "10-K" and len(picked_10k) >= 1:
            continue

        acc = str(accessions[idx] or "").strip() if idx < len(accessions) else ""
        if not acc:
            continue
        f_date = str(filing_dates[idx] or "").strip() if idx < len(filing_dates) else ""
        r_date = (str(report_dates[idx] or "").strip() or None) if idx < len(report_dates) else None
        doc = str(primary_docs[idx] or "").strip() if idx < len(primary_docs) else ""
        desc = str(descriptions[idx] or "").strip() if idx < len(descriptions) else ""

        acc_nodash = acc.replace("-", "")
        base_dir = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}"
        entry = {
            "symbol": sym,
            "company_name": sub_name,
            "cik": cik,
            "accession_number": acc,
            "form": form,
            "form_group": form_group,
            "filing_date": f_date,
            "filed_at": f_date or None,
            "report_date": r_date,
            "primary_document": doc,
            "description": desc or f"Form {form}",
            "filing_url": f"{base_dir}/{doc}" if doc else f"{base_dir}/{acc}-index.htm",
            "index_url": f"{base_dir}/{acc}-index.htm",
            "source": "book",
        }
        if form_group == "10-K":
            picked_10k.append(entry)
        else:
            picked_10q.append(entry)
        if len(picked_10q) >= 2 and len(picked_10k) >= 1:
            break

    return picked_10q + picked_10k


def get_quarterly_filings_feed(
    conn: sqlite3.Connection,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Return merged Portfolio/Pre-Buy + live SEC EDGAR 10-Q/10-K feed cached in SQLite."""
    with _QUARTERLY_FEED_LOCK:
        if not force_refresh:
            cached = _get_cached_ai_local(conn, QUARTERLY_FILINGS_FEED_CACHE_KEY)
            if cached:
                return _hydrate_feed_flags(conn, cached)

        owned_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute("SELECT symbol FROM portfolio_holdings").fetchall()
        }
        prebuy_syms = {
            str(r["symbol"]).upper()
            for r in conn.execute("SELECT symbol FROM prebuy_items").fetchall()
        }
        stock_rows = conn.execute("SELECT symbol, name, in_watchlist FROM stocks").fetchall()
        stock_names = {str(r["symbol"]).upper(): str(r["name"] or "") for r in stock_rows}
        watch_syms = {
            str(r["symbol"]).upper()
            for r in stock_rows
            if int(r["in_watchlist"] or 0) == 1
        }

        try:
            ticker_to_cik = _get_cik_map()
        except Exception:
            ticker_to_cik = {}

        # Prefer tracked symbols when multiple ticker variants share a CIK.
        cik_to_ticker: Dict[str, str] = {}
        tracked_set = owned_syms | prebuy_syms | watch_syms
        for sym, cik in ticker_to_cik.items():
            if cik not in cik_to_ticker or sym in tracked_set:
                cik_to_ticker[cik] = sym

        merged: Dict[Tuple[str, str], Dict[str, Any]] = {}

        # 1. Book targets (Portfolio + Pre-Buy) via submissions/CIK*.json
        book_syms = sorted(owned_syms | prebuy_syms)[:40]
        book_jobs: List[Tuple[str, str, str]] = []
        for sym in book_syms:
            cik = (
                ticker_to_cik.get(sym)
                or ticker_to_cik.get(sym.replace(".", "-"))
                or ticker_to_cik.get(sym.replace("-", "."))
            )
            if cik:
                book_jobs.append((sym, cik, stock_names.get(sym) or sym))

        if book_jobs:
            def _fetch_sub(job: Tuple[str, str, str]) -> Tuple[str, str, str, Optional[Dict[str, Any]]]:
                s, c, nm = job
                try:
                    return s, c, nm, _get_submissions_json(c, force_refresh=force_refresh)
                except Exception:
                    return s, c, nm, None

            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [pool.submit(_fetch_sub, j) for j in book_jobs]
                for fut in as_completed(futs):
                    s, c, nm, sub = fut.result()
                    if not sub:
                        continue
                    for entry in _extract_book_filings_from_submissions(s, c, nm, sub):
                        merged[(s, entry["accession_number"])] = entry

        # 2. Live SEC EDGAR current 10-Q & 10-K Atom feeds
        for atom_url in (SEC_10Q_ATOM_URL, SEC_10K_ATOM_URL):
            try:
                resp = requests.get(atom_url, headers=SEC_HEADERS, timeout=12)
                if resp.status_code != 200:
                    continue
                resp.encoding = "utf-8"
                for entry in _parse_sec_quarterly_atom(resp.text, cik_to_ticker):
                    key = (entry["symbol"], entry["accession_number"])
                    if key not in merged:
                        merged[key] = entry
            except Exception:
                continue

        def _sort_key(row: Dict[str, Any]) -> Tuple[str, int, int, int, str]:
            sym = row["symbol"]
            return (
                row.get("filing_date") or "",
                1 if sym in owned_syms else 0,
                1 if sym in prebuy_syms else 0,
                1 if sym in watch_syms else 0,
                row.get("filed_at") or "",
            )

        sorted_rows = sorted(merged.values(), key=_sort_key, reverse=True)[:150]
        now_iso = datetime.now(timezone.utc).isoformat()
        raw_payload = {"filings": sorted_rows, "updated_at": now_iso}
        _save_cached_ai_local(conn, QUARTERLY_FILINGS_FEED_CACHE_KEY, raw_payload, "sec_edgar")
        return _hydrate_feed_flags(conn, raw_payload)


def _emit_escalating_filing_drift_nudge(
    conn: sqlite3.Connection,
    *,
    sym: str,
    form_group: str,
    acc: str,
    diff_res: Dict[str, Any],
) -> bool:
    """Create a deduplicated Metis nudge (and optional Telegram push) on Escalating owned risk drift."""
    try:
        from ...core.metis_db import add_nudge_if_new, get_metis_config, is_in_quiet_hours
        from ...core.metis_telegram import (
            format_nudge_for_telegram,
            select_telegram_nudges,
            send_telegram_push,
        )

        has_metis = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'metis_nudges'"
            ).fetchone()
            is not None
        )
        core_conn = conn
        close_core = False
        if not has_metis:
            from ...core.database import get_connection as _get_core_conn

            core_conn = _get_core_conn()
            close_core = True

        try:
            cfg = get_metis_config(core_conn)
            if not cfg.get("proactive_holding_alerts", True):
                return False

            current_acc = str(diff_res.get("current_accession") or acc or "").strip()
            headline = str(diff_res.get("headline") or "").strip()
            exec_sum = str(diff_res.get("executive_summary") or "").strip()
            body = f"{headline}. {exec_sum}".strip(". ") or f"Escalating YoY risk drift detected in {sym} {form_group}."

            nudge = add_nudge_if_new(
                core_conn,
                dedup_key=f"sec_filing_risk_drift:{sym}:{form_group}:{current_acc}",
                category="holding_guard",
                severity="high",
                title=f"{sym} {form_group} Risk Drift Escalating",
                body=body,
                action_hash=f"#/stock/{sym}",
            )
            if not nudge:
                return False

            if cfg.get("telegram_enabled"):
                tg_nudges = select_telegram_nudges([nudge], cfg, quiet=is_in_quiet_hours(cfg))
                if tg_nudges:
                    send_telegram_push(
                        core_conn,
                        format_nudge_for_telegram(tg_nudges[0]),
                        silent=False,
                    )
            return True
        finally:
            if close_core:
                core_conn.close()
    except Exception:
        return False


def _load_universe_filing_cache_state(conn: sqlite3.Connection) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Return ({SYMBOL: latest_brief_created_at}, {SYMBOL: latest_diff_created_at}) from ai_cache."""
    brief_map: Dict[str, str] = {}
    diff_map: Dict[str, str] = {}
    try:
        for row in conn.execute(
            "SELECT cache_key, created_at FROM ai_cache WHERE cache_key LIKE 'filing_brief_latest:%' OR cache_key LIKE 'filing_diff_latest:%'"
        ).fetchall():
            key = str(row[0] or "")
            upd = str(row[1] or "")
            if key.startswith("filing_brief_latest:"):
                sym = key[len("filing_brief_latest:"):].strip().upper()
                if sym:
                    prev = brief_map.get(sym, "")
                    if upd >= prev:
                        brief_map[sym] = upd
            elif key.startswith("filing_diff_latest:"):
                parts = key.split(":")
                if len(parts) >= 2:
                    sym = parts[1].strip().upper()
                    if sym:
                        prev = diff_map.get(sym, "")
                        if upd >= prev:
                            diff_map[sym] = upd
    except Exception:
        pass
    return brief_map, diff_map


def run_local_filings_sweep(
    conn: sqlite3.Connection,
    *,
    max_filings: int = 6,
    force_feed_refresh: bool = True,
    pause_sec: float = 1.2,
) -> Dict[str, Any]:
    """Summarize pending 10-Q/10-K filings locally (live feed + universe backfill) and diff Tier 0-2 holdings."""
    try:
        feed = get_quarterly_filings_feed(conn, force_refresh=force_feed_refresh)
    except Exception:
        feed = get_quarterly_filings_feed(conn, force_refresh=False)

    all_rows = list(feed.get("filings") or [])

    def _priority_tier(row: Dict[str, Any]) -> int:
        if row.get("is_owned"):
            return 0
        if row.get("in_prebuy"):
            return 1
        if row.get("in_watchlist"):
            return 2
        return 3

    candidates = [
        r
        for r in all_rows
        if (not r.get("has_summary"))
        or ((r.get("is_owned") or r.get("in_prebuy")) and not r.get("has_diff"))
    ]
    # Newest filing_date first within each priority tier.
    candidates.sort(key=lambda r: r.get("filing_date") or "", reverse=True)
    candidates.sort(key=_priority_tier)

    batch = candidates[: max(0, max_filings)]
    summarized: List[str] = []
    diffed: List[str] = []
    skipped_diff: List[str] = []
    errors: List[str] = []
    nudges_created = 0
    yielded_interactive = False
    diffed_pairs: set[Tuple[str, str]] = set()
    processed_syms: set[str] = set()
    processed_count = 0

    for idx, item in enumerate(batch):
        if is_interactive_local_llm_busy():
            yielded_interactive = True
            break

        sym = str(item.get("symbol") or "").upper()
        acc = str(item.get("accession_number") or "")
        form_u = str(item.get("form") or "10-Q").upper()
        form_group = "10-K" if form_u.startswith("10-K") else "10-Q"
        primary_doc = str(item.get("primary_document") or "")
        filing_url = str(item.get("filing_url") or "")
        filing_date = item.get("filing_date")
        is_book = bool(item.get("is_owned") or item.get("in_prebuy"))
        did_work = False

        if not item.get("has_summary") and sym and acc and filing_url:
            try:
                summarize_sec_filing(
                    conn,
                    symbol=sym,
                    accession_number=acc,
                    form=form_group,
                    primary_document=primary_doc,
                    filing_url=filing_url,
                    filing_date=filing_date,
                    force_refresh=False,
                    local_only=True,
                )
                summarized.append(f"{sym} {form_group}")
                did_work = True
            except Exception as exc:
                errors.append(f"{sym} {form_group} summary: {exc}")

        if is_book and not item.get("has_diff") and (sym, form_group) not in diffed_pairs:
            if is_interactive_local_llm_busy():
                yielded_interactive = True
                break
            diffed_pairs.add((sym, form_group))
            try:
                diff_res = diff_sec_filings(
                    conn,
                    symbol=sym,
                    form=form_group,
                    force_refresh=False,
                    local_only=True,
                )
                diffed.append(f"{sym} {form_group}")
                did_work = True
                if (
                    item.get("is_owned")
                    and str(diff_res.get("risk_drift") or "").strip().lower() == "escalating"
                ):
                    if _emit_escalating_filing_drift_nudge(
                        conn, sym=sym, form_group=form_group, acc=acc, diff_res=diff_res
                    ):
                        nudges_created += 1
            except ValueError as exc:
                skipped_diff.append(f"{sym} {form_group}: {exc}")
            except Exception as exc:
                errors.append(f"{sym} {form_group} diff: {exc}")

        if sym:
            processed_syms.add(sym)
        processed_count += 1

        if pause_sec > 0 and (idx + 1 < len(batch) or processed_count < max_filings):
            time.sleep(pause_sec)

    # Phase 2: Universe backfill (Portfolio -> Pre-Buy -> Buy/Strong Buy -> Rest)
    # Latest 10-Q/10-K summary for all equities; YoY risk diff for Tier 0, 1, and 2 only.
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
    owned_syms: set[str] = set()
    prebuy_syms: set[str] = set()
    try:
        owned_syms = {
            str(r[0]).upper()
            for r in conn.execute("SELECT DISTINCT symbol FROM portfolio_holdings WHERE shares > 0").fetchall()
            if r[0]
        }
    except Exception:
        pass
    try:
        prebuy_syms = {
            str(r[0]).upper()
            for r in conn.execute("SELECT DISTINCT symbol FROM prebuy_items").fetchall()
            if r[0]
        }
    except Exception:
        pass

    equity_rows: List[Tuple[str, str, str, float]] = []
    try:
        for r in conn.execute(
            """
            SELECT UPPER(symbol), COALESCE(name, symbol), COALESCE(signal_tier, ''), COALESCE(composite_score, 0)
            FROM stocks
            WHERE is_benchmark = 0 AND COALESCE(universe_pack, '') != 'etfs'
            """
        ).fetchall():
            if r[0]:
                equity_rows.append((str(r[0]), str(r[1]), str(r[2]), float(r[3] or 0.0)))
    except Exception:
        equity_rows = []

    brief_map, diff_map = _load_universe_filing_cache_state(conn)

    backfill_candidates: List[Tuple[int, float, str, str, bool, bool]] = []
    for sym, name, tier_label, score in equity_rows:
        if sym in owned_syms:
            tier = 0
        elif sym in prebuy_syms:
            tier = 1
        elif tier_label in ("Strong Buy", "Buy"):
            tier = 2
        else:
            tier = 3

        b_upd = brief_map.get(sym, "")
        d_upd = diff_map.get(sym, "")
        needs_summary = (not b_upd) or (b_upd < cutoff_iso)
        needs_diff = (tier <= 2) and ((not d_upd) or (d_upd < cutoff_iso))
        if needs_summary or needs_diff:
            backfill_candidates.append((tier, -score, sym, name, needs_summary, needs_diff))

    backfill_candidates.sort()

    if processed_count < max_filings and not yielded_interactive and backfill_candidates:
        try:
            ticker_to_cik = _get_cik_map()
        except Exception:
            ticker_to_cik = {}

        for tier, _, sym, name, needs_summary, needs_diff in backfill_candidates:
            if processed_count >= max_filings:
                break
            if sym in processed_syms:
                continue
            if is_interactive_local_llm_busy():
                yielded_interactive = True
                break

            cik = (
                ticker_to_cik.get(sym)
                or ticker_to_cik.get(sym.replace(".", "-"))
                or ticker_to_cik.get(sym.replace("-", "."))
            )
            if not cik:
                continue

            try:
                sub = _get_submissions_json(cik, force_refresh=False)
            except Exception:
                continue
            if not sub:
                continue

            entries = _extract_book_filings_from_submissions(sym, cik, name, sub)
            if not entries:
                continue
            entries.sort(key=lambda e: e.get("filing_date") or "", reverse=True)
            latest = entries[0]
            acc = str(latest.get("accession_number") or "")
            form_u = str(latest.get("form") or "10-Q").upper()
            form_group = "10-K" if form_u.startswith("10-K") else "10-Q"
            primary_doc = str(latest.get("primary_document") or "")
            filing_url = str(latest.get("filing_url") or "")
            filing_date = latest.get("filing_date")

            did_any = False
            if needs_summary and acc and filing_url:
                try:
                    summarize_sec_filing(
                        conn,
                        symbol=sym,
                        accession_number=acc,
                        form=form_group,
                        primary_document=primary_doc,
                        filing_url=filing_url,
                        filing_date=filing_date,
                        force_refresh=False,
                        local_only=True,
                    )
                    summarized.append(f"{sym} {form_group}")
                    did_any = True
                except Exception as exc:
                    errors.append(f"{sym} {form_group} summary: {exc}")

            if needs_diff and tier <= 2 and (sym, form_group) not in diffed_pairs:
                if is_interactive_local_llm_busy():
                    yielded_interactive = True
                    break
                diffed_pairs.add((sym, form_group))
                try:
                    diff_res = diff_sec_filings(
                        conn,
                        symbol=sym,
                        form=form_group,
                        force_refresh=False,
                        local_only=True,
                    )
                    diffed.append(f"{sym} {form_group}")
                    did_any = True
                    if (
                        sym in owned_syms
                        and str(diff_res.get("risk_drift") or "").strip().lower() == "escalating"
                    ):
                        if _emit_escalating_filing_drift_nudge(
                            conn, sym=sym, form_group=form_group, acc=acc, diff_res=diff_res
                        ):
                            nudges_created += 1
                except ValueError as exc:
                    skipped_diff.append(f"{sym} {form_group}: {exc}")
                except Exception as exc:
                    errors.append(f"{sym} {form_group} diff: {exc}")

            if did_any:
                processed_count += 1
                if pause_sec > 0 and processed_count < max_filings:
                    time.sleep(pause_sec)

    # Recompute universe coverage counts
    brief_map_after, _ = _load_universe_filing_cache_state(conn)
    universe_total = len(equity_rows)
    universe_covered = sum(
        1 for sym, _, _, _ in equity_rows if brief_map_after.get(sym, "") >= cutoff_iso
    )
    remaining_universe = max(0, universe_total - universe_covered)

    refreshed = get_quarterly_filings_feed(conn, force_refresh=False)
    remaining = sum(1 for r in (refreshed.get("filings") or []) if not r.get("has_summary"))

    return {
        "summarized": summarized,
        "diffed": diffed,
        "skipped_diff": skipped_diff,
        "nudges_created": nudges_created,
        "remaining_unsummarized": remaining,
        "universe_covered": universe_covered,
        "universe_total": universe_total,
        "remaining_universe": remaining_universe,
        "yielded_interactive": yielded_interactive,
        "errors": errors,
    }
