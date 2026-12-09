import json
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from app import main
from app.apps.trips import agent, db as trips_db, importer, providers
from app.core import database


class _FakeResp:
    def __init__(self, status_code: int = 200, payload: Any = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        return self._payload


@pytest.fixture
def trips_client(tmp_path, monkeypatch):
    core_db = tmp_path / "test_core.db"
    tdb_file = tmp_path / "test_trips.db"
    monkeypatch.setattr(database, "DB_PATH", core_db)
    monkeypatch.setattr(trips_db, "TRIPS_DB_PATH", tdb_file)
    for env_var in ("GEMINI_API_KEY", "GOOGLE_PLACES_API_KEY", "TICKETMASTER_API_KEY"):
        monkeypatch.delenv(env_var, raising=False)
    database.init_db(core_db)
    trips_db.init_trips_db(tdb_file)
    return core_db, tdb_file, TestClient(main.app)


def test_seeded_chicago_trip_and_crud(trips_client):
    _, _, client = trips_client

    status_res = client.get("/api/trips/status")
    assert status_res.status_code == 200
    st = status_res.json()
    assert st["google_places_configured"] is False
    assert st["ticketmaster_configured"] is False
    assert st["gemini_configured"] is False
    assert len(st["us_cities"]) >= 25

    list_res = client.get("/api/trips")
    assert list_res.status_code == 200
    trips = list_res.json()
    assert len(trips) == 1
    chicago = trips[0]
    assert chicago["name"] == "Chicago Ballpark & Museums Weekend"
    assert chicago["destination_city"] == "Chicago"
    assert chicago["item_count"] == 8

    detail_res = client.get(f"/api/trips/{chicago['id']}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["items"]) == 8
    assert len(detail["expenses"]) == 5
    assert len(detail["packing"]) == 5

    # Create a new Boston trip
    create_res = client.post(
        "/api/trips",
        json={
            "name": "Fenway & Freedom Trail",
            "destination_city": "Boston",
            "destination_state": "MA",
            "home_city": "Indianapolis, IN",
            "home_airport": "IND",
            "travel_mode": "both",
            "travelers_group": "couple",
            "start_date": "2026-07-10",
            "end_date": "2026-07-12",
            "budget_usd": 1950.0,
            "notes": "Catch Friday night Red Sox game",
        },
    )
    assert create_res.status_code == 200
    created = create_res.json()
    bos_id = created["trip"]["id"]
    assert created["trip"]["dest_airport"] == "BOS"

    # Add stops, update & delete
    item_res = client.post(
        f"/api/trips/{bos_id}/items",
        json={
            "day_number": 1,
            "category": "sports",
            "title": "Yankees at Red Sox",
            "venue_name": "Fenway Park",
            "lat": 42.3467,
            "lon": -71.0972,
            "cost_usd": 140.0,
            "booking_status": "booked",
            "confirmation_code": "SOX123",
        },
    )
    assert item_res.status_code == 200
    item_id = item_res.json()["id"]

    patch_res = client.patch(f"/api/trips/{bos_id}/items/{item_id}", json={"cost_usd": 155.0})
    assert patch_res.status_code == 200
    assert patch_res.json()["cost_usd"] == 155.0

    # Expense + packing CRUD
    exp_res = client.post(
        f"/api/trips/{bos_id}/expenses",
        json={"category": "hotel", "label": "Back Bay Hotel", "amount_usd": 520.0, "is_booked": True},
    )
    assert exp_res.status_code == 200
    exp_id = exp_res.json()["id"]

    exp_patch = client.patch(f"/api/trips/{bos_id}/expenses/{exp_id}", json={"is_booked": False})
    assert exp_patch.status_code == 200
    assert exp_patch.json()["is_booked"] is False

    pack_res = client.post(
        f"/api/trips/{bos_id}/packing",
        json={"category": "Game Day", "item_name": "Red Sox cap"},
    )
    assert pack_res.status_code == 200
    pack_id = pack_res.json()["id"]
    assert client.patch(f"/api/trips/{bos_id}/packing/{pack_id}", json={"is_packed": True}).json()["is_packed"] is True

    # Delete custom trip cleans up
    del_res = client.delete(f"/api/trips/{bos_id}")
    assert del_res.status_code == 200
    assert client.get(f"/api/trips/{bos_id}").status_code == 404


def test_day_route_optimizer_and_ics_export(trips_client):
    _, _, client = trips_client

    create_res = client.post(
        "/api/trips",
        json={
            "name": "Route Optimization Test",
            "destination_city": "Chicago",
            "start_date": "2026-08-01",
            "end_date": "2026-08-02",
            "budget_usd": 1000.0,
        },
    )
    trip_id = create_res.json()["trip"]["id"]

    # Intentionally zig-zagged coordinates from North (Wrigley) -> South (MSI) -> Downtown (Art Institute) -> North (Lincoln Park)
    stops = [
        ("Wrigley Field", "sports", 41.9484, -87.6553),
        ("Museum of Science and Industry", "museum", 41.7906, -87.5831),
        ("Art Institute of Chicago", "museum", 41.8796, -87.6237),
        ("Lincoln Park Zoo", "attraction", 41.9211, -87.6340),
    ]
    ids: List[int] = []
    for idx, (title, cat, lat, lon) in enumerate(stops):
        r = client.post(
            f"/api/trips/{trip_id}/items",
            json={"day_number": 1, "category": cat, "title": title, "lat": lat, "lon": lon, "start_time": f"{10 + idx}:00"},
        )
        assert r.status_code == 200
        ids.append(r.json()["id"])

    opt_res = client.post(f"/api/trips/{trip_id}/days/1/optimize")
    assert opt_res.status_code == 200
    opt = opt_res.json()
    assert opt["day_number"] == 1
    assert set(opt["ordered_ids"]) == set(ids)
    assert opt["optimized_miles"] <= opt["original_miles"]
    assert opt["miles_saved"] >= 0.0

    ics_res = client.get(f"/api/trips/{trip_id}/export.ics")
    assert ics_res.status_code == 200
    assert "text/calendar" in ics_res.headers["content-type"]
    body = ics_res.text
    assert "BEGIN:VCALENDAR" in body
    assert "SUMMARY:Wrigley Field" in body
    assert "END:VCALENDAR" in body


def test_overview_weather_routing_and_packing_generation(trips_client, monkeypatch):
    _, _, client = trips_client

    def fake_get(url, params=None, headers=None, timeout=None):
        if "open-meteo.com" in url:
            return _FakeResp(
                200,
                {
                    "daily": {
                        "time": ["2025-07-10", "2025-07-11"],
                        "temperature_2m_max": [86.0, 79.0],
                        "temperature_2m_min": [68.0, 50.0],
                        "weather_code": [1, 61],
                        "precipitation_sum": [0.0, 5.4],
                        "precipitation_probability_max": [15, 70],
                    }
                },
            )
        if "router.project-osrm.org" in url:
            return _FakeResp(
                200,
                {
                    "code": "Ok",
                    "routes": [
                        {
                            "distance": 16093.4,
                            "duration": 1800.0,
                            "geometry": {"coordinates": [[-87.62, 41.88], [-87.65, 41.94]]},
                        }
                    ],
                },
            )
        if "en.wikipedia.org" in url:
            return _FakeResp(
                200,
                {
                    "title": "Chicago",
                    "description": "City in Illinois",
                    "extract": "Chicago is famous for architecture, museums, and Wrigley Field.",
                    "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Chicago"}},
                },
            )
        return _FakeResp(404, {})

    monkeypatch.setattr(providers.requests, "get", fake_get)

    trip_id = client.get("/api/trips").json()[0]["id"]
    ov_res = client.get(f"/api/trips/{trip_id}/overview")
    assert ov_res.status_code == 200
    ov = ov_res.json()
    assert len(ov["weather"]["days"]) >= 1
    assert any("rain" in h.lower() for h in ov["weather"]["packing_hints"])
    assert ov["city_guide"]["title"] == "Chicago"
    assert "google_flights" in ov["travel_links"]
    assert "day_routes" in ov

    pack_gen = client.post(f"/api/trips/{trip_id}/packing/generate")
    assert pack_gen.status_code == 200
    item_names = [p["item_name"].lower() for p in pack_gen.json()]
    assert any("umbrella" in n or "poncho" in n for n in item_names)


def test_events_and_places_providers_keyless_and_configured(trips_client, monkeypatch):
    core_db, _, client = trips_client

    def fake_get(url, params=None, headers=None, timeout=None):
        if "statsapi.mlb.com" in url:
            return _FakeResp(
                200,
                {
                    "dates": [
                        {
                            "date": "2026-07-11",
                            "games": [
                                {
                                    "gamePk": 777123,
                                    "gameDate": "2026-07-11T18:20:00Z",
                                    "teams": {
                                        "home": {"team": {"id": 112, "name": "Chicago Cubs"}},
                                        "away": {"team": {"id": 138, "name": "St. Louis Cardinals"}},
                                    },
                                    "venue": {"name": "Wrigley Field"},
                                }
                            ],
                        }
                    ]
                },
            )
        if "site.api.espn.com" in url:
            return _FakeResp(200, {"events": []})
        if "app.ticketmaster.com" in url:
            return _FakeResp(
                200,
                {
                    "_embedded": {
                        "events": [
                            {
                                "id": "TM-1",
                                "name": "Lakefront Summer Symphony",
                                "url": "https://ticketmaster.example/tm-1",
                                "dates": {"start": {"localDate": "2026-07-11", "localTime": "19:30:00"}},
                                "classifications": [{"segment": {"name": "Music"}, "genre": {"name": "Classical"}}],
                                "priceRanges": [{"min": 45.0, "max": 120.0}],
                                "_embedded": {
                                    "venues": [
                                        {
                                            "name": "Jay Pritzker Pavilion",
                                            "city": {"name": "Chicago"},
                                            "state": {"stateCode": "IL"},
                                            "location": {"latitude": "41.8826", "longitude": "-87.6226"},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                },
            )
        return _FakeResp(404, {})

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        if "overpass-api.de" in url:
            return _FakeResp(
                200,
                {
                    "elements": [
                        {
                            "type": "way",
                            "id": 991,
                            "center": {"lat": 41.8796, "lon": -87.6237},
                            "tags": {
                                "name": "Art Institute of Chicago",
                                "tourism": "museum",
                                "addr:street": "S Michigan Ave",
                                "addr:housenumber": "111",
                            },
                        }
                    ]
                },
            )
        if "places.googleapis.com" in url:
            return _FakeResp(
                200,
                {
                    "places": [
                        {
                            "id": "gp-field-museum",
                            "displayName": {"text": "Field Museum"},
                            "formattedAddress": "1400 S DuSable Lake Shore Dr, Chicago, IL",
                            "location": {"latitude": 41.8663, "longitude": -87.6170},
                            "rating": 4.8,
                            "userRatingCount": 32400,
                            "priceLevel": "PRICE_LEVEL_MODERATE",
                            "editorialSummary": {"text": "World-renowned natural history museum."},
                            "primaryTypeDisplayName": {"text": "Museum"},
                            "websiteUri": "https://www.fieldmuseum.org",
                            "googleMapsUri": "https://maps.google.com/?cid=field",
                        }
                    ]
                },
            )
        return _FakeResp(404, {})

    monkeypatch.setattr(providers.requests, "get", fake_get)
    monkeypatch.setattr(providers.requests, "post", fake_post)

    # 1. Keyless mode: MLB + OpenStreetMap Overpass
    ev_keyless = client.post(
        "/api/trips/events/search",
        json={"city": "Chicago", "start_date": "2026-07-10", "end_date": "2026-07-12"},
    )
    assert ev_keyless.status_code == 200
    ev_data = ev_keyless.json()
    assert ev_data["ticketmaster_configured"] is False
    assert any("Cardinals at Chicago Cubs" in e["title"] for e in ev_data["events"])

    pl_keyless = client.post(
        "/api/trips/places/search",
        json={"city": "Chicago", "category": "museum"},
    )
    assert pl_keyless.status_code == 200
    pl_data = pl_keyless.json()
    assert pl_data["google_places_configured"] is False
    assert pl_data["source_used"] == "OpenStreetMap (Overpass)"
    assert pl_data["places"][0]["name"] == "Art Institute of Chicago"

    # 2. Configure Google Places + Ticketmaster keys in core settings
    conn = database.get_connection(core_db)
    database.save_core_settings(
        conn,
        {
            "google_places_api_key": "gp-test-key",
            "ticketmaster_api_key": "tm-test-key",
            "home_city": "Columbus, OH",
            "home_airport": "CMH",
        },
    )
    conn.close()

    ev_cfg = client.post(
        "/api/trips/events/search",
        json={"city": "Chicago", "start_date": "2026-07-10", "end_date": "2026-07-12", "force": True},
    )
    assert ev_cfg.status_code == 200
    ev_cfg_data = ev_cfg.json()
    assert ev_cfg_data["ticketmaster_configured"] is True
    assert any(e["title"] == "Lakefront Summer Symphony" for e in ev_cfg_data["events"])

    pl_cfg = client.post(
        "/api/trips/places/search",
        json={"city": "Chicago", "category": "museum", "force": True},
    )
    assert pl_cfg.status_code == 200
    pl_cfg_data = pl_cfg.json()
    assert pl_cfg_data["google_places_configured"] is True
    assert pl_cfg_data["source_used"] == "Google Places API"
    assert pl_cfg_data["places"][0]["name"] == "Field Museum"
    assert pl_cfg_data["places"][0]["rating"] == 4.8


def test_booking_import_and_travel_agent_workflow(trips_client, monkeypatch):
    core_db, _, client = trips_client

    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": "fake-gemini-key"})
    conn.close()

    monkeypatch.setattr(
        importer,
        "call_gemini_json",
        lambda api_key, prompt, **kwargs: {
            "summary": "Parsed United Airlines flight and Cubs tickets.",
            "bookings": [
                {
                    "title": "United Flight UA 412 (CMH -> ORD)",
                    "category": "flight",
                    "date": "2026-07-10",
                    "start_time": "09:15",
                    "end_time": "10:40",
                    "venue_name": "Chicago O'Hare (ORD)",
                    "address": "10000 W O'Hare Ave, Chicago, IL",
                    "confirmation_code": "UA99XYZ",
                    "cost_usd": 318.5,
                    "notes": "Main Cabin",
                }
            ],
        },
    )

    imp_res = client.post(
        "/api/trips/import/booking",
        data={"raw_text": "United confirmation UA99XYZ CMH to ORD 2026-07-10 $318.50"},
    )
    assert imp_res.status_code == 200
    imp_data = imp_res.json()
    assert len(imp_data["bookings"]) == 1
    assert imp_data["bookings"][0]["confirmation_code"] == "UA99XYZ"

    monkeypatch.setattr(
        providers.requests,
        "post",
        lambda url, data=None, json=None, headers=None, timeout=None: _FakeResp(
            200,
            {
                "elements": [
                    {
                        "type": "node",
                        "id": 501,
                        "lat": 41.9219,
                        "lon": -87.6644,
                        "tags": {"name": "Pequod's Pizza", "amenity": "restaurant"},
                    }
                ]
            },
        ),
    )

    # Mock Travel Agent multi-turn tool call: search_places_and_museums -> add_itinerary_stop -> final response
    trip_id = client.get("/api/trips").json()[0]["id"]
    turn_counter = {"n": 0}

    def fake_tool_turn(api_key, contents, function_declarations, **kwargs):
        turn_counter["n"] += 1
        if turn_counter["n"] == 1:
            return {
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "search_places_and_museums", "args": {"city": "Chicago", "category": "dining", "query": "deep dish pizza"}}}],
                },
                "function_calls": [{"name": "search_places_and_museums", "args": {"city": "Chicago", "category": "dining", "query": "deep dish pizza"}}],
                "text": "",
            }
        if turn_counter["n"] == 2:
            return {
                "content": {
                    "role": "model",
                    "parts": [
                        {
                            "functionCall": {
                                "name": "add_itinerary_stop",
                                "args": {
                                    "trip_id": trip_id,
                                    "day_number": 2,
                                    "category": "dining",
                                    "title": "Pequod's Pizza Dinner",
                                    "venue_name": "Pequod's Pizza",
                                    "address": "2207 N Clybourn Ave, Chicago, IL",
                                    "lat": 41.9219,
                                    "lon": -87.6644,
                                    "start_time": "19:00",
                                    "cost_usd": 65.0,
                                },
                            }
                        }
                    ],
                },
                "function_calls": [
                    {
                        "name": "add_itinerary_stop",
                        "args": {
                            "trip_id": trip_id,
                            "day_number": 2,
                            "category": "dining",
                            "title": "Pequod's Pizza Dinner",
                            "venue_name": "Pequod's Pizza",
                            "address": "2207 N Clybourn Ave, Chicago, IL",
                            "lat": 41.9219,
                            "lon": -87.6644,
                            "start_time": "19:00",
                            "cost_usd": 65.0,
                        },
                    }
                ],
                "text": "",
            }
        return {
            "content": {"role": "model", "parts": [{"text": "Added Pequod's Pizza to Day 2 near Lincoln Park."}]},
            "function_calls": [],
            "text": "Added Pequod's Pizza to Day 2 near Lincoln Park.",
        }

    monkeypatch.setattr(agent, "call_gemini_tool_turn", fake_tool_turn)

    chat_res = client.post(
        "/api/trips/agent/chat",
        json={"message": "Add a deep dish pizza dinner after Lincoln Park on Day 2.", "trip_id": trip_id},
    )
    assert chat_res.status_code == 200
    chat_data = chat_res.json()
    thread_id = chat_data["thread"]["id"]
    assert "Pequod's Pizza" in chat_data["message"]["content"]
    assert len(chat_data["message"]["tool_steps"]) == 2
    assert len(chat_data["message"]["suggested_stops"]) == 1

    # Verify stop persisted in trips.db
    updated_trip = client.get(f"/api/trips/{trip_id}").json()
    assert any(it["title"] == "Pequod's Pizza Dinner" for it in updated_trip["items"])

    # Verify thread listing, detail, and deletion
    threads = client.get("/api/trips/agent/threads").json()
    assert len(threads) == 1
    assert threads[0]["id"] == thread_id

    thread_detail = client.get(f"/api/trips/agent/threads/{thread_id}").json()
    assert len(thread_detail["messages"]) == 2

    assert client.delete(f"/api/trips/agent/threads/{thread_id}").status_code == 200
    assert client.get(f"/api/trips/agent/threads/{thread_id}").status_code == 404


def test_milb_expanded_espn_and_gemini_live_entertainment(trips_client, monkeypatch):
    core_db, _, client = trips_client

    conn = database.get_connection(core_db)
    database.save_core_settings(conn, {"gemini_api_key": "fake-gemini-key"})
    conn.close()

    seen_espn_dates = []

    def fake_get(url, params=None, headers=None, timeout=None):
        p = params or {}
        if "statsapi.mlb.com" in url:
            if str(p.get("sportId")) == "1":
                return _FakeResp(200, {"dates": []})
            assert p.get("hydrate") == "team,venue(location)"
            return _FakeResp(
                200,
                {
                    "dates": [
                        {
                            "date": "2026-07-18",
                            "games": [
                                {
                                    "gamePk": 888456,
                                    "gameDate": "2026-07-18T23:05:00Z",
                                    "sport": {"id": 11},
                                    "teams": {
                                        "home": {"team": {"id": 484, "name": "Indianapolis Indians", "locationName": "Indianapolis", "sport": {"id": 11}}},
                                        "away": {"team": {"id": 490, "name": "Louisville Bats"}},
                                    },
                                    "venue": {
                                        "name": "Victory Field",
                                        "location": {
                                            "city": "Indianapolis",
                                            "stateAbbrev": "IN",
                                            "defaultCoordinates": {"latitude": 39.7651, "longitude": -86.1684},
                                        },
                                    },
                                }
                            ],
                        }
                    ]
                },
            )
        if "site.api.espn.com" in url:
            d_val = str(p.get("dates") or "")
            assert "-" not in d_val
            seen_espn_dates.append((url, d_val))
            if "/basketball/wnba/" in url:
                assert len(d_val) == 8
                if d_val == "20260720":
                    return _FakeResp(
                        200,
                        {
                            "events": [
                                {
                                    "id": "4018001",
                                    "name": "New York Liberty at Indiana Fever",
                                    "date": "2026-07-21T00:00Z",
                                    "competitions": [
                                        {
                                            "venue": {
                                                "fullName": "Gainbridge Fieldhouse",
                                                "address": {"city": "Indianapolis", "state": "IN"},
                                            }
                                        }
                                    ],
                                    "links": [{"href": "https://www.espn.com/wnba/game/_/gameId/4018001"}],
                                }
                            ]
                        },
                    )
                return _FakeResp(200, {"events": []})
            if "/racing/irl/" in url:
                assert d_val == "2026"
                return _FakeResp(
                    200,
                    {
                        "events": [
                            {
                                "id": "irl-500",
                                "name": "Grand Prix at the Brickyard",
                                "date": "2026-07-19T17:00Z",
                                "circuit": {
                                    "fullName": "Indianapolis Motor Speedway",
                                    "address": {"city": "Indianapolis", "state": "IN"},
                                },
                                "links": [{"href": "https://www.espn.com/racing/story/_/id/irl500"}],
                            }
                        ]
                    },
                )
            return _FakeResp(200, {"events": []})
        return _FakeResp(404, {})

    monkeypatch.setattr(providers.requests, "get", fake_get)
    monkeypatch.setattr(
        providers,
        "call_gemini_grounded_json",
        lambda api_key, prompt, **kwargs: {
            "events": [
                {
                    "title": "White River Amp Concert",
                    "category": "Music · Concert",
                    "league": "Music",
                    "venue": "Everwise Amphitheater at White River State Park",
                    "date": "2026-07-18",
                    "start_time": "20:00",
                    "price_min": 55.0,
                    "price_max": 140.0,
                    "url": "https://example.org/concert",
                },
                {
                    "title": "Newfields Impressionist Exhibition",
                    "category": "Arts · Exhibition",
                    "league": "Arts",
                    "venue": "Newfields (Indianapolis Museum of Art)",
                    "date": "2026-07-19",
                    "start_time": "11:00",
                    "price_min": 25.0,
                    "price_max": None,
                    "url": "",
                },
            ],
            "_grounding_urls": [{"uri": "https://discovernewfields.org/exhibit", "title": "Newfields"}],
        },
    )

    res = client.post(
        "/api/trips/events/search",
        json={"city": "Indianapolis", "state": "IN", "start_date": "2026-07-17", "end_date": "2026-07-20"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["gemini_entertainment_enabled"] is True
    assert "MiLB StatsAPI" in data["sources_used"]
    assert "ESPN Pro/College/Racing" in data["sources_used"]
    assert "Live Shows (Gemini Search)" in data["sources_used"]
    assert "seatgeek.com/search" in data["city_ticket_links"]["seatgeek"]
    assert "stubhub.com/secure/search" in data["city_ticket_links"]["stubhub"]

    titles = {e["title"]: e for e in data["events"]}
    assert "Louisville Bats at Indianapolis Indians" in titles
    assert titles["Louisville Bats at Indianapolis Indians"]["league"] == "MiLB"
    assert "Triple-A" in titles["Louisville Bats at Indianapolis Indians"]["category"]
    assert "seatgeek" in titles["Louisville Bats at Indianapolis Indians"]["ticket_links"]

    assert "New York Liberty at Indiana Fever" in titles
    assert titles["New York Liberty at Indiana Fever"]["league"] == "WNBA"

    assert "Grand Prix at the Brickyard" in titles
    assert titles["Grand Prix at the Brickyard"]["league"] == "IndyCar"

    assert "White River Amp Concert" in titles
    assert titles["White River Amp Concert"]["source"] == "Live Web (Gemini)"
    assert titles["Newfields Impressionist Exhibition"]["url"] == "https://discovernewfields.org/exhibit"


def test_create_trip_from_agent_message_and_tool(trips_client, monkeypatch):
    core_db, _, client = trips_client

    conn = database.get_connection(core_db)
    database.save_core_settings(
        conn,
        {
            "gemini_api_key": "fake-gemini-key",
            "home_city": "Indianapolis, IN",
            "home_airport": "IND",
        },
    )
    conn.close()

    monkeypatch.setattr(
        agent,
        "search_places",
        lambda *args, **kwargs: {
            "city": "Boston",
            "category": "museum",
            "source_used": "Google Places API",
            "google_places_configured": True,
            "warnings": [],
            "places": [
                {
                    "place_id": "mfa-1",
                    "source": "Google Places",
                    "name": "Museum of Fine Arts Boston",
                    "category": "Museum",
                    "address": "465 Huntington Ave, Boston, MA",
                    "lat": 42.3394,
                    "lon": -71.0940,
                    "rating": 4.7,
                    "review_count": 12000,
                    "price_tier": "$$",
                    "hours_summary": "",
                    "summary": "",
                    "website": "https://www.mfa.org",
                    "maps_url": "https://maps.google.com/?q=MFA+Boston",
                }
            ],
        },
    )

    turns = {"n": 0}

    def fake_tool_turn(api_key, contents, function_declarations, **kwargs):
        turns["n"] += 1
        if turns["n"] == 1:
            return {
                "content": {
                    "role": "model",
                    "parts": [{"functionCall": {"name": "search_places_and_museums", "args": {"city": "Boston", "category": "museum"}}}],
                },
                "function_calls": [{"name": "search_places_and_museums", "args": {"city": "Boston", "category": "museum"}}],
                "text": "",
            }
        return {
            "content": {
                "role": "model",
                "parts": [{"text": "Day 1: Fenway Park tour + Museum of Fine Arts Boston + North End dinner. Day 2: Freedom Trail."}],
            },
            "function_calls": [],
            "text": "Day 1: Fenway Park tour + Museum of Fine Arts Boston + North End dinner. Day 2: Freedom Trail.",
        }

    monkeypatch.setattr(agent, "call_gemini_tool_turn", fake_tool_turn)

    chat_res = client.post(
        "/api/trips/agent/chat",
        json={"message": "Plan a 2-day Boston trip around Fenway and the Museum of Fine Arts for next month."},
    )
    assert chat_res.status_code == 200
    msg_id = chat_res.json()["message"]["id"]

    monkeypatch.setattr(
        agent,
        "call_gemini_json",
        lambda api_key, prompt, **kwargs: {
            "name": "Boston Fenway & Culture Weekend",
            "destination_city": "Boston",
            "destination_state": "MA",
            "start_date": "2026-08-14",
            "end_date": "2026-08-16",
            "budget_usd": 2200,
            "notes": "Generated from agent plan",
            "items": [
                {
                    "day_number": 1,
                    "category": "sports",
                    "title": "Fenway Park Tour & Game",
                    "start_time": "13:00",
                    "venue_name": "Fenway Park",
                    "lat": 42.3467,
                    "lon": -71.0972,
                    "cost_usd": 95,
                },
                {
                    "day_number": 1,
                    "category": "museum",
                    "title": "Museum of Fine Arts Boston",
                    "start_time": "16:00",
                    "venue_name": "Museum of Fine Arts Boston",
                    "cost_usd": 27,
                },
                {
                    "day_number": 2,
                    "category": "attraction",
                    "title": "Freedom Trail Walk",
                    "start_time": "10:00",
                    "venue_name": "Boston Common",
                    "lat": 42.3551,
                    "lon": -71.0656,
                    "cost_usd": 0,
                },
            ],
            "expenses": [
                {"category": "lodging", "label": "Back Bay Hotel (2 nights)", "amount_usd": 640},
                {"category": "tickets", "label": "Red Sox & Museum passes", "amount_usd": 122},
            ],
            "packing": [
                {"category": "Essentials", "item_name": "Comfortable walking shoes"},
                {"category": "Game Day", "item_name": "Sunscreen & cap"},
            ],
        },
    )

    assert client.post("/api/trips/agent/messages/999999/create-trip", json={}).status_code == 404

    conv_res = client.post(f"/api/trips/agent/messages/{msg_id}/create-trip", json={})
    assert conv_res.status_code == 200
    created = conv_res.json()
    assert created["trip"]["name"] == "Boston Fenway & Culture Weekend"
    assert created["trip"]["destination_city"] == "Boston"
    assert created["trip"]["home_city"] == "Indianapolis, IN"
    assert created["trip"]["home_airport"] == "IND"
    assert len(created["items"]) == 3
    mfa_item = next(it for it in created["items"] if it["title"] == "Museum of Fine Arts Boston")
    assert mfa_item["lat"] == 42.3394
    assert mfa_item["external_url"] == "https://maps.google.com/?q=MFA+Boston"
    assert len(created["expenses"]) == 2
    assert len(created["packing"]) == 2

    # Also test direct create_trip_with_itinerary agent tool
    tool_turns = {"n": 0}

    def fake_direct_tool(api_key, contents, function_declarations, **kwargs):
        tool_turns["n"] += 1
        if tool_turns["n"] == 1:
            return {
                "content": {
                    "role": "model",
                    "parts": [
                        {
                            "functionCall": {
                                "name": "create_trip_with_itinerary",
                                "args": {
                                    "name": "Nashville Honky Tonk Weekend",
                                    "destination_city": "Nashville",
                                    "destination_state": "TN",
                                    "items": [
                                        {
                                            "day_number": 1,
                                            "category": "museum",
                                            "title": "Country Music Hall of Fame",
                                            "venue_name": "Country Music Hall of Fame",
                                            "lat": 36.1583,
                                            "lon": -86.7761,
                                        }
                                    ],
                                },
                            }
                        }
                    ],
                },
                "function_calls": [
                    {
                        "name": "create_trip_with_itinerary",
                        "args": {
                            "name": "Nashville Honky Tonk Weekend",
                            "destination_city": "Nashville",
                            "destination_state": "TN",
                            "items": [
                                {
                                    "day_number": 1,
                                    "category": "museum",
                                    "title": "Country Music Hall of Fame",
                                    "venue_name": "Country Music Hall of Fame",
                                    "lat": 36.1583,
                                    "lon": -86.7761,
                                }
                            ],
                        },
                    }
                ],
                "text": "",
            }
        return {
            "content": {"role": "model", "parts": [{"text": "Saved your Nashville trip!"}]},
            "function_calls": [],
            "text": "Saved your Nashville trip!",
        }

    monkeypatch.setattr(agent, "call_gemini_tool_turn", fake_direct_tool)
    direct_res = client.post(
        "/api/trips/agent/chat",
        json={"message": "Create and save a Nashville weekend trip with the Country Music Hall of Fame."},
    )
    assert direct_res.status_code == 200
    assert any(tr["tool"] == "create_trip_with_itinerary" and tr["status"] == "ok" for tr in direct_res.json()["message"]["tool_steps"])
    all_trips = client.get("/api/trips").json()
    assert any(t["name"] == "Nashville Honky Tonk Weekend" for t in all_trips)
