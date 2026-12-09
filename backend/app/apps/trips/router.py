from datetime import datetime, timezone
import os
import sqlite3
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from ...core.database import get_connection, get_core_settings
from .agent import (
    create_trip_from_agent_message,
    delete_trip_agent_thread,
    get_trip_agent_thread,
    list_trip_agent_threads,
    run_trip_agent_chat,
)
from .catalog import US_CITIES, build_travel_links
from .db import get_trips_connection
from .importer import (
    _MAX_UPLOAD_BYTES,
    generate_smart_packing_suggestions,
    generate_trip_ics,
    import_booking_document,
)
from .models import (
    BookingImportResponse,
    CreateTripFromAgentMessageRequest,
    EventsSearchRequest,
    EventsSearchResponse,
    OptimizeDayResponse,
    PlacesSearchRequest,
    PlacesSearchResponse,
    TripAgentChatRequest,
    TripAgentChatResponse,
    TripAgentThreadDetailResponse,
    TripAgentThreadSummary,
    TripCreateRequest,
    TripDetailResponse,
    TripExpenseCreateRequest,
    TripExpenseRecord,
    TripExpenseUpdateRequest,
    TripItemCreateRequest,
    TripItemRecord,
    TripItemUpdateRequest,
    TripOverviewResponse,
    TripPackingCreateRequest,
    TripPackingRecord,
    TripPackingUpdateRequest,
    TripStatusResponse,
    TripSummaryRecord,
    TripUpdateRequest,
)
from .providers import (
    compute_route,
    fetch_city_guide_summary,
    fetch_trip_weather,
    geocode_place,
    optimize_stop_sequence,
    search_places,
    search_sports_and_events,
)

router = APIRouter(prefix="/api/trips", tags=["trips"])


def _row_to_item(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "trip_id": int(r["trip_id"]),
        "day_number": int(r["day_number"]),
        "sort_order": int(r["sort_order"]),
        "category": str(r["category"]),
        "title": str(r["title"]),
        "start_time": str(r["start_time"] or ""),
        "end_time": str(r["end_time"] or ""),
        "venue_name": str(r["venue_name"] or ""),
        "address": str(r["address"] or ""),
        "lat": float(r["lat"]) if r["lat"] is not None else None,
        "lon": float(r["lon"]) if r["lon"] is not None else None,
        "cost_usd": float(r["cost_usd"] or 0.0),
        "booking_status": str(r["booking_status"] or "planned"),
        "confirmation_code": str(r["confirmation_code"] or ""),
        "external_url": str(r["external_url"] or ""),
        "notes": str(r["notes"] or ""),
        "created_at": str(r["created_at"]),
    }


def _row_to_expense(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "trip_id": int(r["trip_id"]),
        "category": str(r["category"]),
        "label": str(r["label"]),
        "amount_usd": float(r["amount_usd"] or 0.0),
        "is_booked": bool(r["is_booked"]),
        "notes": str(r["notes"] or ""),
        "created_at": str(r["created_at"]),
    }


def _row_to_packing(r: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(r["id"]),
        "trip_id": int(r["trip_id"]),
        "category": str(r["category"]),
        "item_name": str(r["item_name"]),
        "is_packed": bool(r["is_packed"]),
        "created_at": str(r["created_at"]),
    }


def _load_trip_summary(conn: sqlite3.Connection, trip_id: int) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        """
        SELECT t.*,
               (SELECT COUNT(*) FROM trip_items i WHERE i.trip_id = t.id) AS item_count,
               (SELECT COALESCE(SUM(e.amount_usd), 0.0) FROM trip_expenses e WHERE e.trip_id = t.id) AS total_expenses_usd
        FROM trips t
        WHERE t.id = ?
        """,
        (trip_id,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["item_count"] = int(d.get("item_count") or 0)
    d["total_expenses_usd"] = round(float(d.get("total_expenses_usd") or 0.0), 2)
    return d


def _load_trip_detail(conn: sqlite3.Connection, trip_id: int) -> Dict[str, Any]:
    summary = _load_trip_summary(conn, trip_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Trip not found.")
    items = conn.execute(
        "SELECT * FROM trip_items WHERE trip_id = ? ORDER BY day_number ASC, sort_order ASC, id ASC",
        (trip_id,),
    ).fetchall()
    exps = conn.execute(
        "SELECT * FROM trip_expenses WHERE trip_id = ? ORDER BY id ASC",
        (trip_id,),
    ).fetchall()
    packs = conn.execute(
        "SELECT * FROM trip_packing WHERE trip_id = ? ORDER BY category ASC, id ASC",
        (trip_id,),
    ).fetchall()
    return {
        "trip": summary,
        "items": [_row_to_item(r) for r in items],
        "expenses": [_row_to_expense(r) for r in exps],
        "packing": [_row_to_packing(r) for r in packs],
    }


# ── Static & Discovery Routes ────────────────────────────────────────────────


@router.get("/status", response_model=TripStatusResponse)
def get_trips_status():
    core_conn = get_connection()
    try:
        cfg = get_core_settings(core_conn)
        return {
            "google_places_configured": bool(str(cfg.get("google_places_api_key") or os.environ.get("GOOGLE_PLACES_API_KEY") or "").strip()),
            "ticketmaster_configured": bool(str(cfg.get("ticketmaster_api_key") or os.environ.get("TICKETMASTER_API_KEY") or "").strip()),
            "gemini_configured": bool(str(cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()),
            "home_city": str(cfg.get("home_city") or "").strip(),
            "home_airport": str(cfg.get("home_airport") or "").strip(),
            "us_cities": US_CITIES,
        }
    finally:
        core_conn.close()


@router.get("/geocode")
def geocode_trip_location(q: str = Query("")):
    conn = get_trips_connection()
    try:
        return geocode_place(conn, q)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/events/search", response_model=EventsSearchResponse)
def search_trip_events(payload: EventsSearchRequest):
    conn = get_trips_connection()
    try:
        return search_sports_and_events(
            conn,
            city=payload.city,
            state=payload.state,
            start_date=payload.start_date,
            end_date=payload.end_date,
            categories=payload.categories,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/places/search", response_model=PlacesSearchResponse)
def search_trip_places(payload: PlacesSearchRequest):
    conn = get_trips_connection()
    try:
        lat, lon = payload.lat, payload.lon
        city_clean = payload.city.strip()
        state_clean = payload.state.strip()
        if lat is None or lon is None:
            geo = geocode_place(conn, f"{city_clean} {state_clean}".strip())
            lat, lon = geo["lat"], geo["lon"]
            city_clean = geo["city"]
            state_clean = geo.get("state") or state_clean
        return search_places(
            conn,
            city=city_clean,
            state=state_clean,
            lat=float(lat),
            lon=float(lon),
            category=payload.category,
            query=payload.query,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/import/booking", response_model=BookingImportResponse)
async def import_trip_booking(
    file: Optional[UploadFile] = File(None),
    raw_text: str = Form(""),
):
    file_bytes: Optional[bytes] = None
    mime_type: Optional[str] = None
    filename: Optional[str] = None
    if file is not None and file.filename:
        file_bytes = await file.read(_MAX_UPLOAD_BYTES + 1)
        if len(file_bytes) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Uploaded file exceeds 15 MB limit.")
        mime_type = file.content_type or "application/pdf"
        filename = file.filename

    try:
        return await run_in_threadpool(
            import_booking_document,
            file_bytes=file_bytes,
            mime_type=mime_type,
            filename=filename,
            raw_text=raw_text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── Travel Agent Routes ──────────────────────────────────────────────────────


@router.get("/agent/threads", response_model=List[TripAgentThreadSummary])
def list_agent_threads_route():
    conn = get_trips_connection()
    try:
        return list_trip_agent_threads(conn)
    finally:
        conn.close()


@router.get("/agent/threads/{thread_id}", response_model=TripAgentThreadDetailResponse)
def get_agent_thread_route(thread_id: int):
    conn = get_trips_connection()
    try:
        return get_trip_agent_thread(conn, thread_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@router.delete("/agent/threads/{thread_id}")
def delete_agent_thread_route(thread_id: int):
    conn = get_trips_connection()
    try:
        deleted = delete_trip_agent_thread(conn, thread_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Travel agent thread not found.")
        return {"deleted": True, "id": thread_id}
    finally:
        conn.close()


@router.post("/agent/chat", response_model=TripAgentChatResponse)
def post_trip_agent_chat(payload: TripAgentChatRequest):
    conn = get_trips_connection()
    try:
        return run_trip_agent_chat(
            conn,
            message=payload.message,
            thread_id=payload.thread_id,
            trip_id=payload.trip_id,
        )
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg) from exc
    finally:
        conn.close()


@router.post("/agent/messages/{message_id}/create-trip", response_model=TripDetailResponse)
def create_trip_from_agent_message_route(
    message_id: int,
    payload: Optional[CreateTripFromAgentMessageRequest] = None,
):
    conn = get_trips_connection()
    try:
        ov = payload.model_dump(exclude_none=True) if payload is not None else {}
        new_id = create_trip_from_agent_message(conn, message_id, overrides=ov)
        return _load_trip_detail(conn, new_id)
    except ValueError as exc:
        msg = str(exc)
        raise HTTPException(status_code=404 if "not found" in msg.lower() else 400, detail=msg) from exc
    finally:
        conn.close()


# ── Trip CRUD & Logistics Routes ─────────────────────────────────────────────


@router.get("", response_model=List[TripSummaryRecord])
def list_trips():
    conn = get_trips_connection()
    try:
        rows = conn.execute(
            """
            SELECT t.*,
                   (SELECT COUNT(*) FROM trip_items i WHERE i.trip_id = t.id) AS item_count,
                   (SELECT COALESCE(SUM(e.amount_usd), 0.0) FROM trip_expenses e WHERE e.trip_id = t.id) AS total_expenses_usd
            FROM trips t
            ORDER BY t.updated_at DESC, t.id DESC
            """
        ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["item_count"] = int(d.get("item_count") or 0)
            d["total_expenses_usd"] = round(float(d.get("total_expenses_usd") or 0.0), 2)
            out.append(d)
        return out
    finally:
        conn.close()


@router.post("", response_model=TripDetailResponse)
def create_trip(payload: TripCreateRequest):
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Trip name is required.")
    conn = get_trips_connection()
    try:
        q = f"{payload.destination_city.strip()} {payload.destination_state or ''}".strip()
        geo = geocode_place(conn, q)
        core_conn = get_connection()
        try:
            cfg = get_core_settings(core_conn)
        finally:
            core_conn.close()
        h_city = (payload.home_city if payload.home_city is not None else cfg.get("home_city", "")).strip()
        h_air = (payload.home_airport if payload.home_airport is not None else cfg.get("home_airport", "")).strip().upper()
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO trips (
                name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
                home_city, home_airport, travel_mode, travelers_group,
                start_date, end_date, budget_usd, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_name,
                geo["city"],
                payload.destination_state or geo.get("state") or "",
                geo["lat"],
                geo["lon"],
                geo.get("airport") or "",
                h_city,
                h_air,
                payload.travel_mode,
                payload.travelers_group,
                payload.start_date,
                payload.end_date,
                float(payload.budget_usd),
                payload.notes.strip(),
                now,
                now,
            ),
        )
        conn.commit()
        return _load_trip_detail(conn, int(cur.lastrowid))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/{trip_id}", response_model=TripDetailResponse)
def get_trip_detail(trip_id: int):
    conn = get_trips_connection()
    try:
        return _load_trip_detail(conn, trip_id)
    finally:
        conn.close()


@router.patch("/{trip_id}", response_model=TripDetailResponse)
def update_trip(trip_id: int, payload: TripUpdateRequest):
    conn = get_trips_connection()
    try:
        existing = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Trip not found.")
        fields: List[str] = []
        vals: List[Any] = []
        for col, val in (
            ("name", payload.name),
            ("start_date", payload.start_date),
            ("end_date", payload.end_date),
            ("home_city", payload.home_city),
            ("home_airport", payload.home_airport.upper() if payload.home_airport is not None else None),
            ("travel_mode", payload.travel_mode),
            ("budget_usd", payload.budget_usd),
            ("notes", payload.notes),
        ):
            if val is not None:
                fields.append(f"{col} = ?")
                vals.append(val)
        if fields:
            fields.append("updated_at = ?")
            vals.append(datetime.now(timezone.utc).isoformat())
            vals.append(trip_id)
            conn.execute(f"UPDATE trips SET {', '.join(fields)} WHERE id = ?", vals)
            conn.commit()
        return _load_trip_detail(conn, trip_id)
    finally:
        conn.close()


@router.delete("/{trip_id}")
def delete_trip(trip_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Trip not found.")
        return {"deleted": True, "id": trip_id}
    finally:
        conn.close()


@router.get("/{trip_id}/overview", response_model=TripOverviewResponse)
def get_trip_overview(trip_id: int):
    conn = get_trips_connection()
    try:
        detail = _load_trip_detail(conn, trip_id)
        tr = detail["trip"]
        items = detail["items"]

        wx = fetch_trip_weather(conn, tr["dest_lat"], tr["dest_lon"], tr["start_date"], tr["end_date"])
        guide = fetch_city_guide_summary(conn, tr["destination_city"], tr["destination_state"])
        links = build_travel_links(
            tr["home_city"],
            tr["home_airport"],
            tr["destination_city"],
            tr["destination_state"],
            tr["dest_airport"],
            tr["start_date"],
            tr["end_date"],
        )

        home_drive = None
        if tr["home_city"]:
            try:
                h_geo = geocode_place(conn, tr["home_city"])
                rt = compute_route(conn, [(h_geo["lat"], h_geo["lon"]), (tr["dest_lat"], tr["dest_lon"])], profile="driving")
                home_drive = {
                    "from": h_geo["name"],
                    "distance_miles": rt["distance_miles"],
                    "duration_min": rt["duration_min"],
                    "source": rt["source"],
                }
            except Exception:
                home_drive = None

        day_routes: Dict[str, Dict[str, Any]] = {}
        days_present = sorted({it["day_number"] for it in items})
        for dnum in days_present:
            coords = [(it["lat"], it["lon"]) for it in items if it["day_number"] == dnum and it["lat"] is not None and it["lon"] is not None]
            if len(coords) >= 2:
                day_routes[str(dnum)] = compute_route(conn, coords, profile="driving")

        return {
            "trip_id": trip_id,
            "weather": wx,
            "home_drive_route": home_drive,
            "travel_links": links,
            "city_guide": guide,
            "day_routes": day_routes,
        }
    finally:
        conn.close()


@router.post("/{trip_id}/items", response_model=TripItemRecord)
def add_trip_item(trip_id: int, payload: TripItemCreateRequest):
    conn = get_trips_connection()
    try:
        tr = conn.execute("SELECT id, destination_city, destination_state FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not tr:
            raise HTTPException(status_code=404, detail="Trip not found.")
        max_ord = conn.execute(
            "SELECT COALESCE(MAX(sort_order), -1) AS m FROM trip_items WHERE trip_id = ? AND day_number = ?",
            (trip_id, payload.day_number),
        ).fetchone()["m"]
        lat, lon = payload.lat, payload.lon
        if (lat is None or lon is None) and (payload.venue_name or payload.address or payload.title):
            try:
                g = geocode_place(conn, f"{payload.venue_name or payload.title}, {tr['destination_city']} {tr['destination_state']}")
                lat, lon = g["lat"], g["lon"]
            except Exception:
                pass
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO trip_items (
                trip_id, day_number, sort_order, category, title, start_time, end_time,
                venue_name, address, lat, lon, cost_usd, booking_status, confirmation_code,
                external_url, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trip_id,
                payload.day_number,
                int(max_ord) + 1,
                payload.category,
                payload.title.strip(),
                payload.start_time.strip(),
                payload.end_time.strip(),
                payload.venue_name.strip(),
                payload.address.strip(),
                lat,
                lon,
                float(payload.cost_usd),
                payload.booking_status,
                payload.confirmation_code.strip(),
                payload.external_url.strip(),
                payload.notes.strip(),
                now,
            ),
        )
        conn.execute("UPDATE trips SET updated_at = ? WHERE id = ?", (now, trip_id))
        conn.commit()
        row = conn.execute("SELECT * FROM trip_items WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_item(row)
    finally:
        conn.close()


@router.patch("/{trip_id}/items/{item_id}", response_model=TripItemRecord)
def update_trip_item(trip_id: int, item_id: int, payload: TripItemUpdateRequest):
    conn = get_trips_connection()
    try:
        row = conn.execute("SELECT * FROM trip_items WHERE id = ? AND trip_id = ?", (item_id, trip_id)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Itinerary item not found.")
        fields: List[str] = []
        vals: List[Any] = []
        for col in (
            "day_number",
            "sort_order",
            "category",
            "title",
            "start_time",
            "end_time",
            "venue_name",
            "address",
            "cost_usd",
            "booking_status",
            "confirmation_code",
            "notes",
        ):
            v = getattr(payload, col)
            if v is not None:
                fields.append(f"{col} = ?")
                vals.append(v)
        if fields:
            vals.append(item_id)
            conn.execute(f"UPDATE trip_items SET {', '.join(fields)} WHERE id = ?", vals)
            conn.execute("UPDATE trips SET updated_at = ? WHERE id = ?", (datetime.now(timezone.utc).isoformat(), trip_id))
            conn.commit()
        updated = conn.execute("SELECT * FROM trip_items WHERE id = ?", (item_id,)).fetchone()
        return _row_to_item(updated)
    finally:
        conn.close()


@router.delete("/{trip_id}/items/{item_id}")
def delete_trip_item(trip_id: int, item_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trip_items WHERE id = ? AND trip_id = ?", (item_id, trip_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Itinerary item not found.")
        return {"deleted": True, "id": item_id}
    finally:
        conn.close()


@router.post("/{trip_id}/days/{day_number}/optimize", response_model=OptimizeDayResponse)
def optimize_trip_day(trip_id: int, day_number: int):
    conn = get_trips_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM trip_items WHERE trip_id = ? AND day_number = ? ORDER BY sort_order ASC, id ASC",
            (trip_id, day_number),
        ).fetchall()
        stops = [_row_to_item(r) for r in rows]
        opt = optimize_stop_sequence(stops)
        for new_idx, iid in enumerate(opt["ordered_ids"]):
            conn.execute("UPDATE trip_items SET sort_order = ? WHERE id = ?", (new_idx, iid))
        conn.commit()
        return {"day_number": day_number, **opt}
    finally:
        conn.close()


@router.post("/{trip_id}/expenses", response_model=TripExpenseRecord)
def add_trip_expense(trip_id: int, payload: TripExpenseCreateRequest):
    conn = get_trips_connection()
    try:
        tr = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not tr:
            raise HTTPException(status_code=404, detail="Trip not found.")
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            "INSERT INTO trip_expenses (trip_id, category, label, amount_usd, is_booked, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (trip_id, payload.category.strip(), payload.label.strip(), float(payload.amount_usd), int(payload.is_booked), payload.notes.strip(), now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM trip_expenses WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_expense(row)
    finally:
        conn.close()


@router.patch("/{trip_id}/expenses/{expense_id}", response_model=TripExpenseRecord)
def update_trip_expense(trip_id: int, expense_id: int, payload: TripExpenseUpdateRequest):
    conn = get_trips_connection()
    try:
        row = conn.execute("SELECT * FROM trip_expenses WHERE id = ? AND trip_id = ?", (expense_id, trip_id)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Expense not found.")
        fields, vals = [], []
        if payload.is_booked is not None:
            fields.append("is_booked = ?")
            vals.append(int(payload.is_booked))
        if payload.amount_usd is not None:
            fields.append("amount_usd = ?")
            vals.append(float(payload.amount_usd))
        if payload.label is not None:
            fields.append("label = ?")
            vals.append(payload.label.strip())
        if fields:
            vals.append(expense_id)
            conn.execute(f"UPDATE trip_expenses SET {', '.join(fields)} WHERE id = ?", vals)
            conn.commit()
        updated = conn.execute("SELECT * FROM trip_expenses WHERE id = ?", (expense_id,)).fetchone()
        return _row_to_expense(updated)
    finally:
        conn.close()


@router.delete("/{trip_id}/expenses/{expense_id}")
def delete_trip_expense(trip_id: int, expense_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trip_expenses WHERE id = ? AND trip_id = ?", (expense_id, trip_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Expense not found.")
        return {"deleted": True, "id": expense_id}
    finally:
        conn.close()


@router.post("/{trip_id}/packing", response_model=TripPackingRecord)
def add_packing_item(trip_id: int, payload: TripPackingCreateRequest):
    conn = get_trips_connection()
    try:
        tr = conn.execute("SELECT id FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not tr:
            raise HTTPException(status_code=404, detail="Trip not found.")
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, 0, ?)",
            (trip_id, payload.category.strip() or "Essentials", payload.item_name.strip(), now),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM trip_packing WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_packing(row)
    finally:
        conn.close()


@router.post("/{trip_id}/packing/generate", response_model=List[TripPackingRecord])
def generate_trip_packing(trip_id: int):
    conn = get_trips_connection()
    try:
        detail = _load_trip_detail(conn, trip_id)
        tr = detail["trip"]
        wx = fetch_trip_weather(conn, tr["dest_lat"], tr["dest_lon"], tr["start_date"], tr["end_date"])
        existing_names = {p["item_name"].lower() for p in detail["packing"]}
        now = datetime.now(timezone.utc).isoformat()
        for s in generate_smart_packing_suggestions(tr, wx, detail["items"]):
            if s["item_name"].lower() not in existing_names:
                conn.execute(
                    "INSERT INTO trip_packing (trip_id, category, item_name, is_packed, created_at) VALUES (?, ?, ?, 0, ?)",
                    (trip_id, s["category"], s["item_name"], now),
                )
                existing_names.add(s["item_name"].lower())
        conn.commit()
        rows = conn.execute(
            "SELECT * FROM trip_packing WHERE trip_id = ? ORDER BY category ASC, id ASC",
            (trip_id,),
        ).fetchall()
        return [_row_to_packing(r) for r in rows]
    finally:
        conn.close()


@router.patch("/{trip_id}/packing/{packing_id}", response_model=TripPackingRecord)
def update_packing_item(trip_id: int, packing_id: int, payload: TripPackingUpdateRequest):
    conn = get_trips_connection()
    try:
        row = conn.execute("SELECT * FROM trip_packing WHERE id = ? AND trip_id = ?", (packing_id, trip_id)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Packing item not found.")
        if payload.is_packed is not None:
            conn.execute("UPDATE trip_packing SET is_packed = ? WHERE id = ?", (int(payload.is_packed), packing_id))
            conn.commit()
        updated = conn.execute("SELECT * FROM trip_packing WHERE id = ?", (packing_id,)).fetchone()
        return _row_to_packing(updated)
    finally:
        conn.close()


@router.delete("/{trip_id}/packing/{packing_id}")
def delete_packing_item(trip_id: int, packing_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trip_packing WHERE id = ? AND trip_id = ?", (packing_id, trip_id))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Packing item not found.")
        return {"deleted": True, "id": packing_id}
    finally:
        conn.close()


@router.get("/{trip_id}/export.ics")
def export_trip_ics(trip_id: int):
    conn = get_trips_connection()
    try:
        detail = _load_trip_detail(conn, trip_id)
        ics_text = generate_trip_ics(detail["trip"], detail["items"])
        return Response(
            content=ics_text,
            media_type="text/calendar",
            headers={"Content-Disposition": f'attachment; filename="tripdesk_{trip_id}.ics"'},
        )
    finally:
        conn.close()
