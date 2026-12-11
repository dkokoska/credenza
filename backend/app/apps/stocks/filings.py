from datetime import datetime, timedelta, timezone
import html
import json
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import requests

from ...core.llm import (
    DEFAULT_GEMINI_MODEL,
    _require_gemini_key,
    _str_list,
    call_gemini_json,
    get_effective_input_char_budget,
    get_last_llm_model_used,
)
from ...core.url_safety import validate_outbound_url
from .insider import SEC_HEADERS
from .youtube import _fetch_transcript_text, extract_video_id

_CIK_TTL_SECONDS = 86400
_FILINGS_TTL_SECONDS = 1800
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
    if not force_refresh and cik in _SUBMISSIONS_CACHE:
        ts, data = _SUBMISSIONS_CACHE[cik]
        if (now - ts).total_seconds() < _FILINGS_TTL_SECONDS:
            return data

    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    resp = requests.get(url, headers=SEC_HEADERS, timeout=12)
    if resp.status_code != 200:
        raise ValueError(f"SEC submissions lookup failed (HTTP {resp.status_code}).")
    data = resp.json()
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
    api_key = _require_gemini_key(conn)

    target_url = _resolve_best_8k_doc_url(filing_url, acc) if form_clean == "8-K" else filing_url
    try:
        resp = requests.get(target_url, headers=SEC_HEADERS, timeout=18)
        if resp.status_code != 200 and target_url != filing_url:
            resp = requests.get(filing_url, headers=SEC_HEADERS, timeout=18)
    except requests.RequestException as exc:
        raise ValueError(f"Failed to download SEC filing: {exc}") from exc
    if resp.status_code != 200:
        raise ValueError(f"Could not download SEC filing document (HTTP {resp.status_code}).")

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
    )

    parsed = call_gemini_json(api_key, prompt, temperature=0.2)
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
        "model_used": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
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

    api_key = _require_gemini_key(conn)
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

    parsed = call_gemini_json(api_key, prompt, temperature=0.2, timeout=60)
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
        "model_used": get_last_llm_model_used() or DEFAULT_GEMINI_MODEL,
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
