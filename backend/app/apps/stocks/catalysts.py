from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import yfinance as yf


def _safe_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if f != f:  # NaN
            return None
        return f
    except (ValueError, TypeError):
        return None


def _pick_first(*vals: Any) -> Optional[float]:
    for v in vals:
        n = _safe_num(v)
        if n is not None:
            return n
    return None


def _to_iso_date(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        try:
            return datetime.fromtimestamp(float(val), tz=timezone.utc).strftime("%Y-%m-%d")
        except Exception:
            return None
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return None


def _extract_next_earnings_date(ticker: Any, info: Dict[str, Any]) -> Optional[str]:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    candidates: List[str] = []

    try:
        cal = ticker.calendar
        if isinstance(cal, dict):
            ed = cal.get("Earnings Date")
            if isinstance(ed, (list, tuple)):
                for item in ed:
                    d = _to_iso_date(item)
                    if d:
                        candidates.append(d)
            else:
                d = _to_iso_date(ed)
                if d:
                    candidates.append(d)
        elif hasattr(cal, "empty") and not cal.empty:
            if "Earnings Date" in cal.index:
                for val in cal.loc["Earnings Date"].values:
                    d = _to_iso_date(val)
                    if d:
                        candidates.append(d)
            elif "Earnings Date" in cal.columns:
                for val in cal["Earnings Date"].values:
                    d = _to_iso_date(val)
                    if d:
                        candidates.append(d)
    except Exception:
        pass

    for key in ("earningsTimestampStart", "earningsTimestamp", "earningsCallTimestampStart"):
        d = _to_iso_date(info.get(key))
        if d:
            candidates.append(d)

    future = sorted([c for c in candidates if c >= today])
    if future:
        return future[0]
    return sorted(candidates)[-1] if candidates else None


def _parse_news_items(raw_news: Any) -> List[Dict[str, Any]]:
    if not raw_news or not isinstance(raw_news, list):
        return []
    parsed: List[Dict[str, Any]] = []
    for item in raw_news:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("content"), dict):
            c = item["content"]
            title = (c.get("title") or "").strip()
            provider = c.get("provider") if isinstance(c.get("provider"), dict) else {}
            publisher = (provider.get("displayName") or "Yahoo Finance").strip()
            canon = c.get("canonicalUrl") if isinstance(c.get("canonicalUrl"), dict) else {}
            click = c.get("clickThroughUrl") if isinstance(c.get("clickThroughUrl"), dict) else {}
            link = (canon.get("url") or click.get("url") or "").strip()
            pub_at = c.get("pubDate")
            summary = c.get("summary")
        else:
            title = (item.get("title") or "").strip()
            publisher = (item.get("publisher") or "Yahoo Finance").strip()
            link = (item.get("link") or "").strip()
            ts = item.get("providerPublishTime")
            pub_at = None
            if ts is not None:
                try:
                    pub_at = datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat()
                except Exception:
                    pub_at = str(ts)
            summary = item.get("summary")

        if title and link:
            parsed.append({
                "title": title,
                "publisher": publisher,
                "link": link,
                "published_at": pub_at,
                "summary": summary,
            })
        if len(parsed) >= 10:
            break
    return parsed


_EXCHANGE_LABELS = {
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NCM": "NASDAQ",
    "NYQ": "NYSE",
    "ASE": "NYSE American",
    "PCX": "NYSE Arca",
    "BTS": "Cboe BZX",
    "CCC": "Crypto",
    "OPR": "OPRA",
}


def _extract_company_profile(info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not info:
        return None
    company_name = str(info.get("longName") or info.get("shortName") or "").strip() or None
    desc = str(info.get("longBusinessSummary") or "").strip() or None
    sector = str(info.get("sector") or "").strip() or None
    industry = str(info.get("industry") or "").strip() or None
    website_raw = str(info.get("website") or "").strip()
    website = website_raw if website_raw else None
    country = str(info.get("country") or "").strip() or None
    hq_parts = [
        str(info.get(k) or "").strip()
        for k in ("city", "state", "country")
        if str(info.get(k) or "").strip()
    ]
    headquarters = ", ".join(hq_parts) if hq_parts else None

    employees: Optional[int] = None
    raw_emp = info.get("fullTimeEmployees")
    if raw_emp is not None:
        try:
            emp_i = int(raw_emp)
            if emp_i > 0:
                employees = emp_i
        except (TypeError, ValueError):
            pass

    raw_exch = str(info.get("exchange") or info.get("fullExchangeName") or "").strip()
    exchange = _EXCHANGE_LABELS.get(raw_exch.upper(), raw_exch) or None
    quote_type = str(info.get("quoteType") or "").strip() or None

    officers: List[Dict[str, str]] = []
    ceo: Optional[str] = None
    raw_officers = info.get("companyOfficers")
    if isinstance(raw_officers, list):
        for off in raw_officers[:6]:
            if not isinstance(off, dict):
                continue
            oname = str(off.get("name") or "").strip()
            otitle = str(off.get("title") or "").strip()
            if not oname:
                continue
            officers.append({"name": oname, "title": otitle})
            low_t = otitle.lower()
            if ceo is None and ("chief executive" in low_t or "ceo" in low_t):
                ceo = oname
        if ceo is None and officers:
            ceo = officers[0]["name"]

    profile = {
        "company_name": company_name,
        "description": desc,
        "sector": sector,
        "industry": industry,
        "website": website,
        "headquarters": headquarters,
        "country": country,
        "employees": employees,
        "exchange": exchange,
        "quote_type": quote_type,
        "ceo": ceo,
        "officers": officers[:4],
        "gross_margin": _safe_num(info.get("grossMargins")),
        "operating_margin": _safe_num(info.get("operatingMargins")),
        "profit_margin": _safe_num(info.get("profitMargins")),
        "roe": _safe_num(info.get("returnOnEquity")),
        "roa": _safe_num(info.get("returnOnAssets")),
        "total_revenue": _safe_num(info.get("totalRevenue")),
        "free_cashflow": _safe_num(info.get("freeCashflow")),
        "ev_to_ebitda": _safe_num(info.get("enterpriseToEbitda")),
        "price_to_book": _safe_num(info.get("priceToBook")),
        "institutional_pct": _safe_num(info.get("heldPercentInstitutions")),
    }
    has_any = any(
        v is not None and v != []
        for k, v in profile.items()
        if k != "officers"
    ) or bool(officers)
    return profile if has_any else None


def _lookup_stmt_row(df: Any, candidates: Tuple[str, ...]) -> Dict[str, Optional[float]]:
    """Extract {column_key: value} for the first matching row label (case-insensitive)."""
    if df is None or not hasattr(df, "empty") or df.empty:
        return {}
    try:
        idx_map = {str(idx).strip().lower(): idx for idx in df.index}
        matched_idx = None
        for label in candidates:
            if label in idx_map:
                matched_idx = idx_map[label]
                break
        if matched_idx is None:
            return {}
        series = df.loc[matched_idx]
        out: Dict[str, Optional[float]] = {}
        for col in df.columns:
            col_key = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)[:10]
            out[col_key] = _safe_num(series[col])
        return out
    except Exception:
        return {}


def _format_fin_period(col_key: str, quarterly: bool) -> str:
    try:
        dt = datetime.strptime(col_key[:10], "%Y-%m-%d")
        if quarterly:
            q = ((dt.month - 1) // 3) + 1
            return f"{dt.year}-Q{q}"
        return f"{dt.year}"
    except ValueError:
        return col_key[:10]


def _build_financial_points(inc_df: Any, cf_df: Any, quarterly: bool) -> List[Dict[str, Any]]:
    rev_map = _lookup_stmt_row(inc_df, ("total revenue", "operating revenue", "revenue"))
    ni_map = _lookup_stmt_row(
        inc_df,
        ("net income", "net income common stockholders", "net income continuous operations"),
    )
    fcf_map = _lookup_stmt_row(cf_df, ("free cash flow",))
    if not fcf_map:
        ocf_map = _lookup_stmt_row(
            cf_df,
            ("operating cash flow", "cash flow from continuing operating activities"),
        )
        capex_map = _lookup_stmt_row(cf_df, ("capital expenditure", "capital expenditures"))
        for col_k, ocf in ocf_map.items():
            cap = capex_map.get(col_k)
            if ocf is not None and cap is not None:
                fcf_map[col_k] = ocf + cap if cap < 0 else ocf - cap

    all_cols = sorted(set(rev_map.keys()) | set(ni_map.keys()) | set(fcf_map.keys()))
    if not all_cols:
        return []
    # Keep last 4 periods, chronological oldest -> newest
    recent_cols = all_cols[-4:]
    points: List[Dict[str, Any]] = []
    for col_k in recent_cols:
        rev = rev_map.get(col_k)
        ni = ni_map.get(col_k)
        fcf = fcf_map.get(col_k)
        if rev is None and ni is None and fcf is None:
            continue
        points.append({
            "period": _format_fin_period(col_k, quarterly=quarterly),
            "revenue": rev,
            "net_income": ni,
            "free_cashflow": fcf,
        })
    return points


def _extract_financial_history(ticker: Any) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    annual: List[Dict[str, Any]] = []
    quarterly: List[Dict[str, Any]] = []
    try:
        annual = _build_financial_points(
            getattr(ticker, "income_stmt", None),
            getattr(ticker, "cashflow", None),
            quarterly=False,
        )
    except Exception:
        annual = []
    try:
        quarterly = _build_financial_points(
            getattr(ticker, "quarterly_income_stmt", None),
            getattr(ticker, "quarterly_cashflow", None),
            quarterly=True,
        )
    except Exception:
        quarterly = []
    return annual, quarterly


def _extract_dividend_events(ticker: Any) -> List[Dict[str, Any]]:
    """Extract up to last 20 chronological ex-dividend events {date, amount}."""
    events: List[Dict[str, Any]] = []
    try:
        divs = getattr(ticker, "dividends", None)
        if divs is None or not hasattr(divs, "empty") or divs.empty:
            return []
        divs = divs.sort_index()
        for idx, raw_amt in divs.tail(20).items():
            amt = _safe_num(raw_amt)
            if amt is None or amt <= 0:
                continue
            d_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
            if len(d_str) == 10:
                events.append({"date": d_str, "amount": round(amt, 4)})
    except Exception:
        return []
    return events


def fetch_stock_catalysts(yahoo_symbol: str) -> Dict[str, Any]:
    """Fetch upcoming earnings date, quarterly EPS beat/miss history, and recent news."""
    ticker = yf.Ticker(yahoo_symbol)
    info: Dict[str, Any] = {}
    try:
        info = ticker.info or {}
    except Exception:
        info = {}

    next_earnings = _extract_next_earnings_date(ticker, info)

    earnings_history: List[Dict[str, Any]] = []
    try:
        eh = getattr(ticker, "earnings_history", None)
        if eh is not None and hasattr(eh, "empty") and not eh.empty:
            df = eh.sort_index()
            for idx, row in df.tail(6).iterrows():
                est = _safe_num(row.get("epsEstimate"))
                act = _safe_num(row.get("epsActual"))
                surp = _safe_num(row.get("surprisePercent"))
                if surp is None and est is not None and act is not None and abs(est) > 1e-6:
                    surp = (act - est) / abs(est)
                q_label = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                if est is not None or act is not None:
                    earnings_history.append({
                        "quarter": q_label,
                        "eps_estimate": est,
                        "eps_actual": act,
                        "surprise_pct": surp,
                    })
    except Exception:
        earnings_history = []

    if not earnings_history:
        try:
            ed = getattr(ticker, "earnings_dates", None)
            if ed is not None and hasattr(ed, "empty") and not ed.empty:
                reported = ed.dropna(subset=["Reported EPS"]) if "Reported EPS" in ed.columns else ed
                reported = reported.sort_index()
                for idx, row in reported.tail(6).iterrows():
                    est = _safe_num(row.get("EPS Estimate"))
                    act = _safe_num(row.get("Reported EPS"))
                    if est is not None and act is not None and abs(est) > 1e-6:
                        surp = (act - est) / abs(est)
                    else:
                        raw_surp = _safe_num(row.get("Surprise(%)"))
                        surp = (raw_surp / 100.0) if raw_surp is not None else None
                    q_label = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                    if est is not None or act is not None:
                        earnings_history.append({
                            "quarter": q_label,
                            "eps_estimate": est,
                            "eps_actual": act,
                            "surprise_pct": surp,
                        })
        except Exception:
            pass

    news: List[Dict[str, Any]] = []
    try:
        news = _parse_news_items(getattr(ticker, "news", None))
    except Exception:
        news = []

    analyst_targets = None
    try:
        t_low = _safe_num(info.get("targetLowPrice"))
        t_mean = _safe_num(info.get("targetMeanPrice"))
        t_med = _safe_num(info.get("targetMedianPrice"))
        t_high = _safe_num(info.get("targetHighPrice"))
        n_analysts = info.get("numberOfAnalystOpinions")
        rec_raw = info.get("recommendationKey")
        rec = str(rec_raw).replace("_", " ").title() if rec_raw else None
        cur_p = _pick_first(info.get("currentPrice"), info.get("regularMarketPrice"))
        upside = ((t_mean - cur_p) / cur_p) if (t_mean is not None and cur_p and cur_p > 0) else None
        if any(v is not None for v in (t_low, t_mean, t_med, t_high)):
            analyst_targets = {
                "target_low": t_low,
                "target_mean": t_mean,
                "target_median": t_med,
                "target_high": t_high,
                "analyst_count": int(n_analysts) if n_analysts is not None else None,
                "recommendation": rec,
                "upside_pct": round(upside, 4) if upside is not None else None,
            }
    except Exception:
        analyst_targets = None

    fin_annual, fin_quarterly = _extract_financial_history(ticker)
    dividend_events = _extract_dividend_events(ticker)

    return {
        "next_earnings_date": next_earnings,
        "earnings_history": earnings_history,
        "news": news,
        "analyst_targets": analyst_targets,
        "company_profile": _extract_company_profile(info),
        "financials_annual": fin_annual,
        "financials_quarterly": fin_quarterly,
        "dividend_events": dividend_events,
    }
