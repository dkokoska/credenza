import type {
  EventsSearchResponse,
  OptimizeDayResponse,
  PlacesSearchResponse,
  TripAgentThreadDetailResponse,
  TripAgentThreadSummary,
  TripDetailResponse,
  TripExpenseRecord,
  TripItemRecord,
  TripOverviewResponse,
  TripPackingRecord,
  TripStatusResponse,
  TripSummaryRecord,
} from "../../apps/trips/types";
import {
  type DemoParsedRequest,
  loadSlice,
  nextNumericId,
  nowIso,
  saveSlice,
} from "../demoStore";

interface TripsDemoState {
  trips: TripSummaryRecord[];
  itemsByTrip: Record<number, TripItemRecord[]>;
  expensesByTrip: Record<number, TripExpenseRecord[]>;
  packingByTrip: Record<number, TripPackingRecord[]>;
  threads: TripAgentThreadSummary[];
  messages: Record<number, TripAgentThreadDetailResponse["messages"]>;
}

function buildInitialTripsState(): TripsDemoState {
  const now = nowIso();
  const s1 = new Date(Date.now() + 14 * 86_400_000).toISOString().slice(0, 10);
  const e1 = new Date(Date.now() + 16 * 86_400_000).toISOString().slice(0, 10);

  const trips: TripSummaryRecord[] = [
    {
      id: 1,
      name: "Boston & Fenway Weekend",
      destination_city: "Boston",
      destination_state: "MA",
      dest_lat: 42.3601,
      dest_lon: -71.0589,
      dest_airport: "BOS",
      home_city: "New York",
      home_airport: "LGA",
      travel_mode: "train",
      travelers_group: "Couple",
      start_date: s1,
      end_date: e1,
      budget_usd: 1850,
      notes: "Back Bay walkability + Museum of Fine Arts + Fenway afternoon game.",
      item_count: 3,
      total_expenses_usd: 740,
      created_at: now,
      updated_at: now,
    },
  ];

  const itemsByTrip: Record<number, TripItemRecord[]> = {
    1: [
      { id: 1, trip_id: 1, day_number: 1, sort_order: 1, category: "museum", title: "Isabella Stewart Gardner Museum", start_time: "10:30", end_time: "12:45", venue_name: "Gardner Museum", address: "25 Evans Way, Boston, MA", lat: 42.3382, lon: -71.0991, cost_usd: 44, booking_status: "booked", confirmation_code: "ISG-402", external_url: "", notes: "Reserve courtyard entry", created_at: now },
      { id: 2, trip_id: 1, day_number: 1, sort_order: 2, category: "sports", title: "Red Sox Afternoon Matchup", start_time: "16:10", end_time: "19:15", venue_name: "Fenway Park", address: "4 Jersey St, Boston, MA", lat: 42.3467, lon: -71.0972, cost_usd: 180, booking_status: "booked", confirmation_code: "FEN-881", external_url: "", notes: "Right Field Roof Box", created_at: now },
      { id: 3, trip_id: 1, day_number: 2, sort_order: 1, category: "food", title: "North End Espresso & Freedom Trail Walk", start_time: "09:30", end_time: "12:00", venue_name: "Hanover Street", address: "Hanover St, Boston, MA", lat: 42.3638, lon: -71.0548, cost_usd: 36, booking_status: "planned", confirmation_code: "", external_url: "", notes: "", created_at: now },
    ],
  };

  const expensesByTrip: Record<number, TripExpenseRecord[]> = {
    1: [
      { id: 1, trip_id: 1, category: "lodging", label: "Back Bay Boutique Hotel (2 nights)", amount_usd: 520, is_booked: true, notes: "", created_at: now },
      { id: 2, trip_id: 1, category: "tickets", label: "Fenway Park Seats (x2)", amount_usd: 180, is_booked: true, notes: "", created_at: now },
      { id: 3, trip_id: 1, category: "transit", label: "Acela Round-Trip Rail", amount_usd: 220, is_booked: true, notes: "", created_at: now },
    ],
  };

  const packingByTrip: Record<number, TripPackingRecord[]> = {
    1: [
      { id: 1, trip_id: 1, category: "Clothing", item_name: "Light windbreaker", is_packed: true, created_at: now },
      { id: 2, trip_id: 1, category: "Gear", item_name: "Camera + 23mm lens", is_packed: false, created_at: now },
      { id: 3, trip_id: 1, category: "Tickets", item_name: "Fenway mobile pass", is_packed: true, created_at: now },
    ],
  };

  return { trips, itemsByTrip, expensesByTrip, packingByTrip, threads: [], messages: {} };
}

function getTripsState(): TripsDemoState {
  return loadSlice("trips", buildInitialTripsState);
}

function saveTripsState(st: TripsDemoState): void {
  saveSlice("trips", st);
}

export function handleTripsDemoRequest(req: DemoParsedRequest): unknown | undefined {
  const { path, method, body } = req;
  if (!path.startsWith("/api/trips")) return undefined;

  const st = getTripsState();

  if (path === "/api/trips/status") {
    return {
      google_places_configured: false,
      ticketmaster_configured: false,
      gemini_configured: true,
      home_city: "New York",
      home_airport: "LGA",
      us_cities: [
        { city: "Boston", state: "MA", lat: 42.3601, lon: -71.0589, airport: "BOS", timezone: "America/New_York", mlb_teams: [{ team_id: 111, name: "Boston Red Sox", stadium: "Fenway Park", lat: 42.3467, lon: -71.0972 }] },
        { city: "Chicago", state: "IL", lat: 41.8781, lon: -87.6298, airport: "ORD", timezone: "America/Chicago", mlb_teams: [{ team_id: 112, name: "Chicago Cubs", stadium: "Wrigley Field", lat: 41.9484, lon: -87.6553 }] },
        { city: "San Diego", state: "CA", lat: 32.7157, lon: -117.1611, airport: "SAN", timezone: "America/Los_Angeles", mlb_teams: [{ team_id: 135, name: "San Diego Padres", stadium: "Petco Park", lat: 32.7076, lon: -117.157 }] },
      ],
    } as TripStatusResponse;
  }

  if (path === "/api/trips" && method === "GET") return st.trips;
  if (path === "/api/trips" && method === "POST") {
    const p = body as Partial<TripSummaryRecord>;
    const id = nextNumericId(st.trips, 1);
    const created: TripSummaryRecord = {
      id,
      name: p.name || "New Demo Trip",
      destination_city: p.destination_city || "Chicago",
      destination_state: p.destination_state || "IL",
      dest_lat: 41.8781,
      dest_lon: -87.6298,
      dest_airport: "ORD",
      home_city: p.home_city || "Boston",
      home_airport: p.home_airport || "BOS",
      travel_mode: p.travel_mode || "flight",
      travelers_group: p.travelers_group || "Couple",
      start_date: p.start_date || nowIso().slice(0, 10),
      end_date: p.end_date || nowIso().slice(0, 10),
      budget_usd: p.budget_usd || 1500,
      notes: p.notes || "",
      item_count: 0,
      total_expenses_usd: 0,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.trips.push(created);
    st.itemsByTrip[id] = [];
    st.expensesByTrip[id] = [];
    st.packingByTrip[id] = [];
    saveTripsState(st);
    return { trip: created, items: [], expenses: [], packing: [] } as TripDetailResponse;
  }

  if (path === "/api/trips/events/search") {
    const city = String((body as { city?: string })?.city || "Boston");
    return {
      city,
      start_date: nowIso().slice(0, 10),
      end_date: nowIso().slice(0, 10),
      ticketmaster_configured: false,
      sources_used: ["demo_fixture"],
      warnings: [],
      events: [
        { event_id: "ev-1", source: "demo", category: "Sports", league: "MLB", title: `${city} Home Series Evening Game`, venue: "Downtown Ballpark", city, state: "", lat: 42.3467, lon: -71.0972, date: nowIso().slice(0, 10), start_time: "19:10", price_min: 42, price_max: 165, url: "https://mlb.com" },
      ],
    } as EventsSearchResponse;
  }

  if (path === "/api/trips/places/search") {
    const city = String((body as { city?: string })?.city || "Boston");
    return {
      city,
      category: "museum",
      source_used: "demo_fixture",
      google_places_configured: false,
      warnings: [],
      places: [
        { place_id: "pl-1", source: "demo", name: `${city} Museum of Fine Arts`, category: "Museum", address: `465 Huntington Ave, ${city}`, lat: 42.3394, lon: -71.094, rating: 4.8, review_count: 14200, price_tier: "$$", hours_summary: "10 AM – 5 PM", summary: "World-class art collection & courtyard cafe.", website: "https://mfa.org", maps_url: "https://maps.google.com" },
      ],
    } as PlacesSearchResponse;
  }

  if (path === "/api/trips/agent/threads") return st.threads;
  const threadMatch = path.match(/^\/api\/trips\/agent\/threads\/(\d+)$/);
  if (threadMatch) {
    const tid = Number(threadMatch[1]);
    if (method === "DELETE") {
      st.threads = st.threads.filter((t) => t.id !== tid);
      delete st.messages[tid];
      saveTripsState(st);
      return { deleted: true, id: tid };
    }
    const thread = st.threads.find((t) => t.id === tid) ?? { id: tid, trip_id: 1, title: "Trip Plan", message_count: 0, created_at: nowIso(), updated_at: nowIso() };
    return { thread, messages: st.messages[tid] || [] } as TripAgentThreadDetailResponse;
  }
  if (path === "/api/trips/agent/chat" && method === "POST") {
    const p = body as { message?: string; trip_id?: number; thread_id?: number | null };
    const tid = p.thread_id || nextNumericId(st.threads, 1);
    let th = st.threads.find((t) => t.id === tid);
    if (!th) {
      th = { id: tid, trip_id: p.trip_id ?? 1, title: (p.message || "Trip Plan").slice(0, 42), message_count: 0, created_at: nowIso(), updated_at: nowIso() };
      st.threads.unshift(th);
      st.messages[tid] = [];
    }
    const msg = {
      id: Date.now(),
      thread_id: tid,
      role: "assistant",
      content: `**Wayfinder Travel Agent (Demo):** Pair your morning museum block near Fenway with an afternoon walk along the Charles River Esplanade before evening dinner.`,
      tool_steps: [{ tool: "itinerary_cluster", status: "ok", summary: "Grouped stops by walking proximity", duration_ms: 30 }],
      suggested_stops: [{ title: "Charles River Esplanade Sunset Walk", category: "park", venue_name: "Esplanade", address: "Boston, MA", lat: 42.356, lon: -71.077, date: nowIso().slice(0, 10), rating: 4.9, price_tier: "Free", external_url: "", source: "demo" }],
      model: "credenza-demo",
      created_at: nowIso(),
    };
    st.messages[tid].push({ id: Date.now() - 1, thread_id: tid, role: "user", content: p.message || "", tool_steps: [], suggested_stops: [], model: "", created_at: nowIso() }, msg);
    th.message_count = st.messages[tid].length;
    saveTripsState(st);
    return { thread: th, message: msg };
  }

  const tripSubMatch = path.match(/^\/api\/trips\/(\d+)(?:\/(.+))?$/);
  if (tripSubMatch) {
    const tid = Number(tripSubMatch[1]);
    const tail = tripSubMatch[2] || "";
    const trip = st.trips.find((t) => t.id === tid) ?? st.trips[0];
    const items = st.itemsByTrip[trip.id] || [];
    const expenses = st.expensesByTrip[trip.id] || [];
    const packing = st.packingByTrip[trip.id] || [];

    if (!tail) {
      if (method === "PATCH") {
        Object.assign(trip, body as Partial<TripSummaryRecord>, { updated_at: nowIso() });
        saveTripsState(st);
        return { trip, items, expenses, packing } as TripDetailResponse;
      }
      if (method === "DELETE") {
        st.trips = st.trips.filter((t) => t.id !== tid);
        saveTripsState(st);
        return { deleted: true, id: tid };
      }
      return { trip, items, expenses, packing } as TripDetailResponse;
    }

    if (tail === "overview") {
      const startMs = Date.parse(`${trip.start_date}T00:00:00`) || Date.now();
      const d1 = new Date(startMs).toISOString().slice(0, 10);
      const d2 = new Date(startMs + 86_400_000).toISOString().slice(0, 10);
      const d3 = new Date(startMs + 2 * 86_400_000).toISOString().slice(0, 10);
      return {
        trip_id: trip.id,
        weather: {
          is_historical_estimate: false,
          source: "Demo Forecast",
          days: [
            { date: d1, temp_max_f: 54, temp_min_f: 41, precip_prob_pct: 10, weather_code: 1, condition: "Sunny & Crisp" },
            { date: d2, temp_max_f: 57, temp_min_f: 43, precip_prob_pct: 15, weather_code: 2, condition: "Partly Cloudy" },
            { date: d3, temp_max_f: 52, temp_min_f: 39, precip_prob_pct: 20, weather_code: 1, condition: "Clear Skies" },
          ],
          packing_hints: ["Bring a medium jacket for evening ballpark breezes."],
        },
        travel_links: { google_flights: "https://www.google.com/travel/flights", google_hotels: "https://www.google.com/travel/hotels" },
        city_guide: { title: `${trip.destination_city}, ${trip.destination_state}`, extract: "Compact walkable neighborhoods, historic ballparks, and waterfront trails.", thumbnail_url: "", url: "https://en.wikipedia.org" },
        day_routes: {
          "1": {
            distance_miles: 2.1,
            duration_min: 18,
            legs: [{ leg_index: 0, distance_miles: 0.7, duration_min: 8 }],
            geometry: items.filter((i) => i.lat && i.lon).map((i) => [i.lat!, i.lon!] as [number, number]),
            source: "demo",
          },
        },
      } as TripOverviewResponse;
    }

    if (tail === "items" && method === "POST") {
      const p = body as Partial<TripItemRecord>;
      const created: TripItemRecord = {
        id: nextNumericId(items, 1),
        trip_id: trip.id,
        day_number: p.day_number || 1,
        sort_order: items.length + 1,
        category: p.category || "activity",
        title: p.title || "New Stop",
        start_time: p.start_time || "13:00",
        end_time: p.end_time || "14:30",
        venue_name: p.venue_name || "",
        address: p.address || "",
        lat: p.lat ?? trip.dest_lat,
        lon: p.lon ?? trip.dest_lon,
        cost_usd: p.cost_usd ?? 0,
        booking_status: p.booking_status || "planned",
        confirmation_code: p.confirmation_code || "",
        external_url: p.external_url || "",
        notes: p.notes || "",
        created_at: nowIso(),
      };
      items.push(created);
      trip.item_count = items.length;
      saveTripsState(st);
      return created;
    }

    const itemDelMatch = tail.match(/^items\/(\d+)$/);
    if (itemDelMatch) {
      const iid = Number(itemDelMatch[1]);
      if (method === "DELETE") {
        st.itemsByTrip[trip.id] = items.filter((i) => i.id !== iid);
        saveTripsState(st);
        return { deleted: true, id: iid };
      }
      const found = items.find((i) => i.id === iid);
      if (found && method === "PATCH") {
        Object.assign(found, body as Partial<TripItemRecord>);
        saveTripsState(st);
        return found;
      }
    }

    if (tail.startsWith("days/") && tail.endsWith("/optimize")) {
      return { day_number: 1, ordered_ids: items.map((i) => i.id), original_miles: 2.8, optimized_miles: 2.1, miles_saved: 0.7 } as OptimizeDayResponse;
    }

    if (tail === "expenses" && method === "POST") {
      const p = body as Partial<TripExpenseRecord>;
      const exp: TripExpenseRecord = { id: nextNumericId(expenses, 1), trip_id: trip.id, category: p.category || "misc", label: p.label || "Expense", amount_usd: Number(p.amount_usd || 0), is_booked: Boolean(p.is_booked), notes: p.notes || "", created_at: nowIso() };
      expenses.push(exp);
      trip.total_expenses_usd = expenses.reduce((s, e) => s + e.amount_usd, 0);
      saveTripsState(st);
      return exp;
    }
    const expMatch = tail.match(/^expenses\/(\d+)$/);
    if (expMatch) {
      const eid = Number(expMatch[1]);
      if (method === "DELETE") {
        st.expensesByTrip[trip.id] = expenses.filter((e) => e.id !== eid);
        saveTripsState(st);
        return { deleted: true, id: eid };
      }
      const exp = expenses.find((e) => e.id === eid);
      if (exp && method === "PATCH") {
        Object.assign(exp, body as Partial<TripExpenseRecord>);
        trip.total_expenses_usd = expenses.reduce((s, e) => s + e.amount_usd, 0);
        saveTripsState(st);
        return exp;
      }
    }

    if (tail === "packing" && method === "POST") {
      const p = body as Partial<TripPackingRecord>;
      const pk: TripPackingRecord = { id: nextNumericId(packing, 1), trip_id: trip.id, category: p.category || "Essentials", item_name: p.item_name || "Item", is_packed: false, created_at: nowIso() };
      packing.push(pk);
      saveTripsState(st);
      return pk;
    }
    if (tail === "packing/generate" && method === "POST") return packing;
    const pkMatch = tail.match(/^packing\/(\d+)$/);
    if (pkMatch) {
      const pid = Number(pkMatch[1]);
      if (method === "DELETE") {
        st.packingByTrip[trip.id] = packing.filter((x) => x.id !== pid);
        saveTripsState(st);
        return { deleted: true, id: pid };
      }
      const pk = packing.find((x) => x.id === pid);
      if (pk && method === "PATCH") {
        Object.assign(pk, body as Partial<TripPackingRecord>);
        saveTripsState(st);
        return pk;
      }
    }
  }

  return { ok: true };
}
