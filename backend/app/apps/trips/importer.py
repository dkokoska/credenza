from datetime import datetime, timezone
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from ...core.database import get_connection
from ...core.llm import call_gemini_json, call_gemini_multimodal_json, require_gemini_key

_ALLOWED_MIMES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
_MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def import_booking_document(
    file_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
    filename: Optional[str] = None,
    raw_text: str = "",
) -> Dict[str, Any]:
    clean_text = (raw_text or "").strip()
    if not file_bytes and not clean_text:
        raise ValueError("Upload a booking PDF/screenshot or paste confirmation text.")

    if file_bytes:
        if len(file_bytes) > _MAX_UPLOAD_BYTES:
            raise ValueError("Uploaded file exceeds 15 MB limit.")
        clean_mime = (mime_type or "").strip().lower()
        if clean_mime not in _ALLOWED_MIMES:
            raise ValueError(f"Unsupported file type '{clean_mime}'. Allowed: PDF, PNG, JPEG, WEBP.")

    core_conn = get_connection()
    try:
        api_key = require_gemini_key(core_conn)
    finally:
        core_conn.close()

    prompt = (
        "You are a travel itinerary parser extracting confirmed travel reservations.\n"
        "Extract every flight leg, hotel check-in, rental car, sports/concert ticket, or dining reservation from this document.\n"
        "Return valid JSON:\n"
        "{\n"
        '  "summary": "1-sentence summary of booking",\n'
        '  "bookings": [\n'
        "    {\n"
        '      "title": "concise item title e.g. United UA 1245 PIT -> ORD",\n'
        '      "category": "flight | hotel | car | sports | dining | museum | attraction",\n'
        '      "date": "YYYY-MM-DD or empty",\n'
        '      "start_time": "HH:MM (24h) or empty",\n'
        '      "end_time": "HH:MM (24h) or empty",\n'
        '      "venue_name": "airline/airport, hotel name, or stadium",\n'
        '      "address": "street address or airport code",\n'
        '      "confirmation_code": "confirmation / PNR / order ID",\n'
        '      "cost_usd": 0.0,\n'
        '      "notes": "seat, gate, check-in window, or key detail"\n'
        "    }\n"
        "  ]\n"
        "}"
    )

    if file_bytes:
        parsed = call_gemini_multimodal_json(
            api_key,
            prompt + (f"\nExtra Notes:\n{clean_text}" if clean_text else ""),
            mime_type=(mime_type or "application/pdf"),
            file_bytes=file_bytes,
            temperature=0.1,
            timeout=65,
        )
    else:
        parsed = call_gemini_json(
            api_key,
            prompt + f"\nConfirmation Text:\n{clean_text[:25000]}",
            temperature=0.1,
            timeout=45,
        )

    raw_list = parsed.get("bookings")
    if not isinstance(raw_list, list):
        raw_list = []

    bookings: List[Dict[str, Any]] = []
    for item in raw_list[:20]:
        if not isinstance(item, dict):
            continue
        try:
            cost_val = float(item.get("cost_usd") or 0.0)
        except (TypeError, ValueError):
            cost_val = 0.0
        cat = str(item.get("category") or "attraction").strip().lower()
        if cat not in ("flight", "hotel", "car", "sports", "dining", "museum", "attraction", "event"):
            cat = "attraction"
        bookings.append(
            {
                "title": str(item.get("title") or "Confirmed Reservation").strip(),
                "category": cat,
                "date": str(item.get("date") or "").strip(),
                "start_time": str(item.get("start_time") or "").strip(),
                "end_time": str(item.get("end_time") or "").strip(),
                "venue_name": str(item.get("venue_name") or "").strip(),
                "address": str(item.get("address") or "").strip(),
                "confirmation_code": str(item.get("confirmation_code") or "").strip(),
                "cost_usd": round(max(0.0, cost_val), 2),
                "notes": str(item.get("notes") or "").strip(),
            }
        )

    return {
        "summary": str(parsed.get("summary") or filename or "Parsed Reservation").strip(),
        "bookings": bookings,
    }


def generate_smart_packing_suggestions(
    trip: Dict[str, Any],
    weather: Optional[Dict[str, Any]],
    items: List[Dict[str, Any]],
) -> List[Dict[str, str]]:
    suggestions: List[Tuple[str, str]] = [
        ("Essentials", "Government photo ID & credit cards"),
        ("Essentials", "Phone charger + portable power bank"),
        ("Clothing", "Comfortable walking shoes"),
        ("Toiletries", "Toothbrush, toiletries & personal meds"),
    ]

    if trip.get("travel_mode") in ("flight", "both"):
        suggestions.append(("Travel", "Carry-on TSA liquid bag & boarding passes"))
    if any(it.get("category") == "sports" for it in items):
        suggestions.extend(
            [
                ("Game Day", "Stadium-compliant clear bag & sunglasses"),
                ("Game Day", "Team cap / jersey & sunscreen"),
            ]
        )
    if any(it.get("category") == "museum" for it in items):
        suggestions.append(("Gear", "Compact daypack (check museum bag size rules)"))

    days = (weather or {}).get("days") or []
    highs = [d["temp_max_f"] for d in days if d.get("temp_max_f") is not None]
    lows = [d["temp_min_f"] for d in days if d.get("temp_min_f") is not None]
    if lows and min(lows) <= 52:
        suggestions.append(("Weather", "Warm fleece or packable jacket for chilly evenings"))
    if lows and min(lows) <= 36:
        suggestions.append(("Weather", "Gloves & knit beanie"))
    if highs and max(highs) >= 82:
        suggestions.append(("Weather", "Lightweight shorts/tees & refillable water bottle"))
    if any((d.get("precip_prob_pct") or 0) >= 40 for d in days):
        suggestions.append(("Weather", "Travel umbrella or light rain shell"))

    return [{"category": c, "item_name": nm} for c, nm in suggestions]


def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")


def generate_trip_ics(trip: Dict[str, Any], items: List[Dict[str, Any]]) -> str:
    from datetime import date, timedelta

    try:
        start_d = date.fromisoformat(str(trip["start_date"]))
    except ValueError:
        start_d = datetime.now(timezone.utc).date()

    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//StockPicker TripDesk//EN",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_ics_escape(trip['name'])}",
    ]

    for it in items:
        day_offset = max(0, int(it.get("day_number") or 1) - 1)
        ev_date = start_d + timedelta(days=day_offset)
        st_str = str(it.get("start_time") or "").strip()
        if len(st_str) >= 5 and ":" in st_str:
            hh, mm = st_str[:5].split(":", 1)
            if hh.isdigit() and mm.isdigit():
                dt_start = f"{ev_date.strftime('%Y%m%d')}T{int(hh):02d}{int(mm):02d}00"
                end_h = min(23, int(hh) + 2)
                dt_end = f"{ev_date.strftime('%Y%m%d')}T{end_h:02d}{int(mm):02d}00"
                dt_lines = [f"DTSTART:{dt_start}", f"DTEND:{dt_end}"]
            else:
                dt_lines = [f"DTSTART;VALUE=DATE:{ev_date.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(ev_date + timedelta(days=1)).strftime('%Y%m%d')}"]
        else:
            dt_lines = [f"DTSTART;VALUE=DATE:{ev_date.strftime('%Y%m%d')}", f"DTEND;VALUE=DATE:{(ev_date + timedelta(days=1)).strftime('%Y%m%d')}"]

        loc = ", ".join(p for p in (it.get("venue_name"), it.get("address")) if p)
        desc_parts = [f"Category: {it.get('category', '')}"]
        if it.get("confirmation_code"):
            desc_parts.append(f"Confirmation: {it['confirmation_code']}")
        if it.get("notes"):
            desc_parts.append(str(it["notes"]))

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:tripdesk-{trip['id']}-item-{it['id']}@stockpicker.local",
                f"DTSTAMP:{now_stamp}",
                *dt_lines,
                f"SUMMARY:{_ics_escape(str(it.get('title') or 'Trip Stop'))}",
                f"LOCATION:{_ics_escape(loc)}",
                f"DESCRIPTION:{_ics_escape(' | '.join(desc_parts))}",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
