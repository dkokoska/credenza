from datetime import datetime, timezone
import json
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
from .catalog import US_CITIES, build_travel_links, lookup_us_city
from .db import get_trips_connection
from .discover import (
    _normalize_priority,
    apply_bucket_pack,
    compute_trip_is_completed,
    draft_trip_from_idea,
    fetch_place_photo_bytes,
    fetch_wikivoyage_guide,
    generate_bucket_ideas,
    get_place_detail,
    list_bucket,
    list_bucket_packs,
    mark_matching_ideas_visited,
    normalize_prior_trip_dates,
    parse_and_import_prior_trips,
    search_national_parks,
    suggest_trips,
    synthesize_place_reviews,
)
from .importer import (
    _MAX_UPLOAD_BYTES,
    generate_smart_packing_suggestions,
    generate_trip_ics,
    import_booking_document,
)
from .models import (
    BookingImportResponse,
    BucketGenerateRequest,
    BucketGenerateResponse,
    BucketPackApplyResponse,
    BucketPackInfo,
    CreateTripFromAgentMessageRequest,
    DraftTripFromIdeaRequest,
    EventsSearchRequest,
    EventsSearchResponse,
    OptimizeDayResponse,
    ParksSearchResponse,
    PlaceDetailRequest,
    PlaceDetailResponse,
    PlaceReviewVerdictRequest,
    PlaceReviewVerdictResponse,
    PlacesSearchRequest,
    PlacesSearchResponse,
    SavedPlaceCreateRequest,
    SavedPlaceRecord,
    ScrapbookImportRequest,
    ScrapbookImportResponse,
    ScrapbookLogRequest,
    TripAgentChatRequest,
    TripAgentChatResponse,
    TripAgentThreadDetailResponse,
    TripAgentThreadSummary,
    TripBucketResponse,
    TripCreateRequest,
    TripDetailResponse,
    TripDiscoverRequest,
    TripDiscoverResponse,
    TripExpenseCreateRequest,
    TripExpenseRecord,
    TripExpenseUpdateRequest,
    TripIdeaCreateRequest,
    TripIdeaRecord,
    TripIdeaUpdateRequest,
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
    WikivoyageGuideResponse,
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


def _enrich_trip_summary_dict(d: Dict[str, Any]) -> Dict[str, Any]:
    d["item_count"] = int(d.get("item_count") or 0)
    d["total_expenses_usd"] = round(float(d.get("total_expenses_usd") or 0.0), 2)
    raw_status = str(d.get("status") or "auto").strip().lower()
    if raw_status not in ("auto", "active", "completed"):
        raw_status = "auto"
    d["status"] = raw_status
    d["is_completed"] = compute_trip_is_completed(raw_status, str(d.get("end_date") or ""))
    d["trip_rating"] = int(d["trip_rating"]) if d.get("trip_rating") is not None else None
    d["favorite_meal"] = str(d.get("favorite_meal") or "")
    d["favorite_memory"] = str(d.get("favorite_memory") or "")
    return d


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
    return _enrich_trip_summary_dict(dict(row))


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
            "nps_configured": bool(str(cfg.get("nps_api_key") or os.environ.get("NPS_API_KEY") or "").strip()),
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
            include_ai_shows=payload.include_ai_shows,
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


@router.post("/places/detail", response_model=PlaceDetailResponse)
def get_trip_place_detail(payload: PlaceDetailRequest):
    conn = get_trips_connection()
    try:
        return get_place_detail(
            conn,
            payload.place_id,
            name=payload.name,
            city=payload.city,
            state=payload.state,
            category=payload.category,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/places/photo")
def get_trip_place_photo(ref: str = Query(""), max_width: int = Query(640)):
    try:
        img_bytes, ctype = fetch_place_photo_bytes(ref, max_width=max_width)
        return Response(
            content=img_bytes,
            media_type=ctype,
            headers={"Cache-Control": "public, max-age=86400"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/places/review-verdict", response_model=PlaceReviewVerdictResponse)
def post_place_review_verdict(payload: PlaceReviewVerdictRequest):
    conn = get_trips_connection()
    try:
        return synthesize_place_reviews(
            conn,
            name=payload.name,
            city=payload.city,
            state=payload.state,
            category=payload.category,
            place_id=payload.place_id,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/guide", response_model=WikivoyageGuideResponse)
def get_trip_destination_guide(city: str = Query(""), state: str = Query(""), force: bool = Query(False)):
    conn = get_trips_connection()
    try:
        return fetch_wikivoyage_guide(conn, city, state, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/parks", response_model=ParksSearchResponse)
def get_trip_parks(state: str = Query(""), q: str = Query(""), force: bool = Query(False)):
    conn = get_trips_connection()
    try:
        return search_national_parks(conn, state_code=state, query=q, force=force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/discover/suggest", response_model=TripDiscoverResponse)
def post_discover_suggest(payload: TripDiscoverRequest):
    conn = get_trips_connection()
    try:
        return suggest_trips(
            conn,
            home_city=payload.home_city,
            home_airport=payload.home_airport,
            travel_radius=payload.travel_radius,
            vibes=payload.vibes,
            month=payload.month,
            days=payload.days,
            budget_usd=payload.budget_usd,
            custom_prompt=payload.custom_prompt,
            mode=payload.mode,
            force=payload.force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/discover/draft-trip", response_model=TripDetailResponse)
def post_discover_draft_trip(payload: DraftTripFromIdeaRequest):
    conn = get_trips_connection()
    try:
        new_id = draft_trip_from_idea(conn, payload.model_dump())
        return _load_trip_detail(conn, new_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get("/bucket", response_model=TripBucketResponse)
def get_trip_bucket():
    conn = get_trips_connection()
    try:
        return list_bucket(conn)
    finally:
        conn.close()


def _row_to_idea_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "destination_city": str(row["destination_city"]),
        "destination_state": str(row["destination_state"] or ""),
        "country": str(row["country"] or "US"),
        "lat": float(row["lat"]) if row["lat"] is not None else None,
        "lon": float(row["lon"]) if row["lon"] is not None else None,
        "airport": str(row["airport"] or ""),
        "target_season": str(row["target_season"] or ""),
        "vibes": json.loads(row["vibes_json"] or "[]"),
        "est_days": int(row["est_days"] or 3),
        "est_budget_usd": float(row["est_budget_usd"] or 1500.0),
        "drive_hours": float(row["drive_hours"]) if row["drive_hours"] is not None else None,
        "flight_note": str(row["flight_note"] or ""),
        "hook": str(row["hook"] or ""),
        "highlights": json.loads(row["highlights_json"] or "[]"),
        "notes": str(row["notes"] or ""),
        "source": str(row["source"] or "discover"),
        "priority": _normalize_priority(str(row["priority"] or "someday")),
        "pack_id": str(row["pack_id"] or ""),
        "created_at": str(row["created_at"]),
    }


@router.get("/bucket/packs", response_model=List[BucketPackInfo])
def get_trip_bucket_packs():
    conn = get_trips_connection()
    try:
        return list_bucket_packs(conn)
    finally:
        conn.close()


@router.post("/bucket/packs/{pack_id}/apply", response_model=BucketPackApplyResponse)
def apply_trip_bucket_pack(pack_id: str):
    conn = get_trips_connection()
    try:
        return apply_bucket_pack(conn, pack_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/bucket/generate", response_model=BucketGenerateResponse)
async def generate_trip_bucket_ideas_route(payload: BucketGenerateRequest):
    conn = get_trips_connection()
    try:
        return await run_in_threadpool(
            generate_bucket_ideas,
            conn,
            prompt=payload.prompt,
            count=payload.count,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/bucket/ideas", response_model=TripIdeaRecord)
def save_trip_bucket_idea(payload: TripIdeaCreateRequest):
    conn = get_trips_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        existing = conn.execute(
            "SELECT id FROM trip_ideas WHERE lower(destination_city) = lower(?) AND lower(destination_state) = lower(?) AND lower(title) = lower(?)",
            (payload.destination_city.strip(), payload.destination_state.strip(), payload.title.strip()),
        ).fetchone()
        if existing:
            row = conn.execute("SELECT * FROM trip_ideas WHERE id = ?", (existing["id"],)).fetchone()
        else:
            lat = payload.lat
            lon = payload.lon
            airport = payload.airport.strip().upper()
            if lat is None or lon is None:
                hit = lookup_us_city(f"{payload.destination_city}, {payload.destination_state}".strip(", "))
                if hit:
                    lat = float(hit["lat"])
                    lon = float(hit["lon"])
                    airport = airport or str(hit.get("airport") or "")
            cur = conn.execute(
                """
                INSERT INTO trip_ideas (
                    title, destination_city, destination_state, country, lat, lon, airport,
                    target_season, vibes_json, est_days, est_budget_usd, drive_hours,
                    flight_note, hook, highlights_json, notes, source, priority, pack_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.title.strip(),
                    payload.destination_city.strip(),
                    payload.destination_state.strip(),
                    payload.country.strip() or "US",
                    lat,
                    lon,
                    airport,
                    payload.target_season.strip(),
                    json.dumps(payload.vibes),
                    int(payload.est_days),
                    float(payload.est_budget_usd),
                    payload.drive_hours,
                    payload.flight_note.strip(),
                    payload.hook.strip(),
                    json.dumps(payload.highlights),
                    payload.notes.strip(),
                    payload.source.strip() or "discover",
                    _normalize_priority(payload.priority),
                    payload.pack_id.strip(),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM trip_ideas WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_idea_dict(row)
    finally:
        conn.close()


@router.patch("/bucket/ideas/{idea_id}", response_model=TripIdeaRecord)
def update_trip_bucket_idea(idea_id: int, payload: TripIdeaUpdateRequest):
    conn = get_trips_connection()
    try:
        existing = conn.execute("SELECT id FROM trip_ideas WHERE id = ?", (idea_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Trip idea not found.")
        fields: List[str] = []
        vals: List[Any] = []
        if payload.priority is not None:
            fields.append("priority = ?")
            vals.append(_normalize_priority(payload.priority))
        if payload.target_season is not None:
            fields.append("target_season = ?")
            vals.append(payload.target_season.strip())
        if payload.est_days is not None:
            fields.append("est_days = ?")
            vals.append(int(payload.est_days))
        if payload.est_budget_usd is not None:
            fields.append("est_budget_usd = ?")
            vals.append(float(payload.est_budget_usd))
        if payload.notes is not None:
            fields.append("notes = ?")
            vals.append(payload.notes.strip())
        if payload.hook is not None:
            fields.append("hook = ?")
            vals.append(payload.hook.strip())
        if fields:
            vals.append(idea_id)
            conn.execute(f"UPDATE trip_ideas SET {', '.join(fields)} WHERE id = ?", vals)
            conn.commit()
        row = conn.execute("SELECT * FROM trip_ideas WHERE id = ?", (idea_id,)).fetchone()
        return _row_to_idea_dict(row)
    finally:
        conn.close()


@router.delete("/bucket/ideas/{idea_id}")
def delete_trip_bucket_idea(idea_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trip_ideas WHERE id = ?", (idea_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Trip idea not found.")
        return {"deleted": True, "id": idea_id}
    finally:
        conn.close()


@router.post("/bucket/places", response_model=SavedPlaceRecord)
def save_trip_bucket_place(payload: SavedPlaceCreateRequest):
    conn = get_trips_connection()
    try:
        now = datetime.now(timezone.utc).isoformat()
        existing = conn.execute(
            "SELECT id FROM trip_saved_places WHERE (place_id != '' AND place_id = ?) OR (lower(name) = lower(?) AND lower(destination_city) = lower(?))",
            (payload.place_id.strip(), payload.name.strip(), payload.destination_city.strip()),
        ).fetchone()
        if existing:
            row = conn.execute("SELECT * FROM trip_saved_places WHERE id = ?", (existing["id"],)).fetchone()
        else:
            cur = conn.execute(
                """
                INSERT INTO trip_saved_places (
                    place_id, name, category, destination_city, destination_state, address,
                    lat, lon, rating, review_count, price_tier, summary, website, maps_url,
                    review_links_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.place_id.strip(),
                    payload.name.strip(),
                    payload.category.strip() or "attraction",
                    payload.destination_city.strip(),
                    payload.destination_state.strip(),
                    payload.address.strip(),
                    payload.lat,
                    payload.lon,
                    payload.rating,
                    payload.review_count,
                    payload.price_tier.strip(),
                    payload.summary.strip(),
                    payload.website.strip(),
                    payload.maps_url.strip(),
                    json.dumps(payload.review_links),
                    payload.notes.strip(),
                    now,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM trip_saved_places WHERE id = ?", (cur.lastrowid,)).fetchone()
        return {
            "id": int(row["id"]),
            "place_id": str(row["place_id"] or ""),
            "name": str(row["name"]),
            "category": str(row["category"] or "attraction"),
            "destination_city": str(row["destination_city"] or ""),
            "destination_state": str(row["destination_state"] or ""),
            "address": str(row["address"] or ""),
            "lat": float(row["lat"]) if row["lat"] is not None else None,
            "lon": float(row["lon"]) if row["lon"] is not None else None,
            "rating": float(row["rating"]) if row["rating"] is not None else None,
            "review_count": int(row["review_count"]) if row["review_count"] is not None else None,
            "price_tier": str(row["price_tier"] or ""),
            "summary": str(row["summary"] or ""),
            "website": str(row["website"] or ""),
            "maps_url": str(row["maps_url"] or ""),
            "review_links": json.loads(row["review_links_json"] or "{}"),
            "notes": str(row["notes"] or ""),
            "created_at": str(row["created_at"]),
        }
    finally:
        conn.close()


@router.delete("/bucket/places/{saved_id}")
def delete_trip_bucket_place(saved_id: int):
    conn = get_trips_connection()
    try:
        cur = conn.execute("DELETE FROM trip_saved_places WHERE id = ?", (saved_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Saved place not found.")
        return {"deleted": True, "id": saved_id}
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


@router.post("/scrapbook/log", response_model=TripDetailResponse)
def log_prior_scrapbook_trip(payload: ScrapbookLogRequest):
    clean_city = payload.destination_city.strip()
    if not clean_city:
        raise HTTPException(status_code=400, detail="Destination city is required.")
    conn = get_trips_connection()
    try:
        q = f"{clean_city} {payload.destination_state.strip()}".strip()
        hit = lookup_us_city(q)
        if hit:
            geo = {
                "city": str(hit["city"]),
                "state": str(payload.destination_state.strip() or hit.get("state") or ""),
                "lat": float(hit["lat"]),
                "lon": float(hit["lon"]),
                "airport": str(hit.get("airport") or ""),
            }
        else:
            geo = geocode_place(conn, q)

        start_d, end_d = normalize_prior_trip_dates(
            payload.start_date,
            payload.end_date,
            payload.month_year,
        )
        core_conn = get_connection()
        try:
            cfg = get_core_settings(core_conn)
        finally:
            core_conn.close()
        h_city = str(cfg.get("home_city") or "").strip()
        h_air = str(cfg.get("home_airport") or "").strip().upper()
        title = payload.name.strip() or f"{geo['city']} ({start_d[:4]})"
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO trips (
                name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
                home_city, home_airport, travel_mode, travelers_group,
                start_date, end_date, budget_usd, notes,
                status, trip_rating, favorite_meal, favorite_memory,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'both', 'couple', ?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?)
            """,
            (
                title,
                geo["city"],
                geo.get("state") or payload.destination_state.strip(),
                geo["lat"],
                geo["lon"],
                geo.get("airport") or "",
                h_city,
                h_air,
                start_d,
                end_d,
                float(payload.budget_usd or 0.0),
                payload.notes.strip(),
                payload.trip_rating,
                payload.favorite_meal.strip(),
                payload.favorite_memory.strip(),
                now,
                now,
            ),
        )
        conn.commit()
        new_id = int(cur.lastrowid)
        mark_matching_ideas_visited(conn, geo["city"], geo.get("state") or payload.destination_state.strip())
        return _load_trip_detail(conn, new_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post("/scrapbook/import", response_model=ScrapbookImportResponse)
def import_prior_scrapbook_trips(payload: ScrapbookImportRequest):
    conn = get_trips_connection()
    try:
        created_ids, skipped = parse_and_import_prior_trips(conn, payload.raw_text)
        created = []
        for tid in created_ids:
            s = _load_trip_summary(conn, tid)
            if s:
                created.append(s)
        return {"created": created, "skipped": skipped}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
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
        return [_enrich_trip_summary_dict(dict(r)) for r in rows]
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
        raw_status = (payload.status or "auto").strip().lower()
        if raw_status not in ("auto", "active", "completed"):
            raw_status = "auto"
        now = datetime.now(timezone.utc).isoformat()
        cur = conn.execute(
            """
            INSERT INTO trips (
                name, destination_city, destination_state, dest_lat, dest_lon, dest_airport,
                home_city, home_airport, travel_mode, travelers_group,
                start_date, end_date, budget_usd, notes,
                status, trip_rating, favorite_meal, favorite_memory,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                raw_status,
                payload.trip_rating,
                payload.favorite_meal.strip(),
                payload.favorite_memory.strip(),
                now,
                now,
            ),
        )
        conn.commit()
        new_id = int(cur.lastrowid)
        if compute_trip_is_completed(raw_status, payload.end_date):
            mark_matching_ideas_visited(conn, geo["city"], payload.destination_state or geo.get("state") or "")
        return _load_trip_detail(conn, new_id)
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
        existing = conn.execute("SELECT id, destination_city, destination_state, status, end_date FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Trip not found.")
        fields: List[str] = []
        vals: List[Any] = []
        next_status = existing["status"]
        if payload.status is not None:
            st_val = payload.status.strip().lower()
            if st_val not in ("auto", "active", "completed"):
                raise HTTPException(status_code=400, detail="Invalid trip status (use auto, active, or completed).")
            next_status = st_val
        for col, val in (
            ("name", payload.name),
            ("start_date", payload.start_date),
            ("end_date", payload.end_date),
            ("home_city", payload.home_city),
            ("home_airport", payload.home_airport.upper() if payload.home_airport is not None else None),
            ("travel_mode", payload.travel_mode),
            ("budget_usd", payload.budget_usd),
            ("notes", payload.notes),
            ("status", next_status if payload.status is not None else None),
            ("trip_rating", payload.trip_rating),
            ("favorite_meal", payload.favorite_meal),
            ("favorite_memory", payload.favorite_memory),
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
        next_end = payload.end_date if payload.end_date is not None else str(existing["end_date"] or "")
        if compute_trip_is_completed(str(next_status or "auto"), next_end):
            mark_matching_ideas_visited(conn, str(existing["destination_city"]), str(existing["destination_state"] or ""))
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


# ── Travel Footprint (Wayfinder x Darkroom) ─────────────────────────────────

from pydantic import BaseModel as _TripBaseModel


class ManualVisitedPlaceRequest(_TripBaseModel):
    code: str
    kind: str = "us_state"
    name: str = ""
    visited_year: Optional[int] = None
    notes: str = ""


@router.get("/footprint")
def read_travel_footprint():
    from .footprint import build_travel_footprint

    tconn = get_trips_connection()
    try:
        return build_travel_footprint(tconn)
    finally:
        tconn.close()


@router.post("/footprint/manual")
def save_manual_visited_place(payload: ManualVisitedPlaceRequest):
    from .footprint import upsert_manual_visited_place

    tconn = get_trips_connection()
    try:
        return upsert_manual_visited_place(
            tconn,
            code=payload.code,
            kind=payload.kind,
            name=payload.name,
            visited_year=payload.visited_year,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        tconn.close()


@router.delete("/footprint/manual/{code}")
def remove_manual_visited_place(code: str):
    from .footprint import delete_manual_visited_place

    tconn = get_trips_connection()
    try:
        ok = delete_manual_visited_place(tconn, code)
        if not ok:
            raise HTTPException(status_code=404, detail="Manual visited place not found.")
        return {"ok": True, "code": code.upper()}
    finally:
        tconn.close()
