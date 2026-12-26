import type {
  BucketGenerateResponse,
  BucketPackApplyResponse,
  BucketPackInfo,
  EventsSearchResponse,
  OptimizeDayResponse,
  ParksSearchResponse,
  PlaceDetailResponse,
  PlaceReviewVerdictResponse,
  PlacesSearchResponse,
  SavedPlaceRecord,
  ScrapbookImportResponse,
  TripAgentThreadDetailResponse,
  TripAgentThreadSummary,
  TripBucketResponse,
  TripDetailResponse,
  TripDiscoverResponse,
  TripExpenseRecord,
  TripIdeaRecord,
  TripItemRecord,
  TripOverviewResponse,
  TripPackingRecord,
  TripStatusResponse,
  TripSummaryRecord,
  WikivoyageGuideResponse,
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
  ideas: TripIdeaRecord[];
  savedPlaces: SavedPlaceRecord[];
}

function computeDemoCompleted(status?: string, endDate?: string): boolean {
  const s = (status || "auto").toLowerCase();
  if (s === "completed") return true;
  if (s === "active") return false;
  return Boolean(endDate) && endDate!.slice(0, 10) < new Date().toISOString().slice(0, 10);
}

const DEMO_BUCKET_PACKS: Array<{
  info: BucketPackInfo;
  ideas: Array<Omit<TripIdeaRecord, "id" | "created_at">>;
  places: Array<Omit<SavedPlaceRecord, "id" | "created_at">>;
}> = [
  {
    info: {
      id: "midwest_weekenders",
      name: "Midwest Driveable Weekenders",
      description: "Easy 3–4 day road trips with lakes, mountains, and standout regional dining.",
      idea_count: 2,
      place_count: 1,
      already_added_ideas: 0,
      preview_cities: ["Traverse City, MI", "Nashville, TN"],
    },
    ideas: [
      {
        title: "Traverse City & Sleeping Bear Dunes",
        destination_city: "Traverse City",
        destination_state: "MI",
        country: "US",
        lat: 44.7631,
        lon: -85.6206,
        airport: "TVC",
        target_season: "Summer / Early Fall",
        vibes: ["lake", "outdoors", "wine"],
        est_days: 3,
        est_budget_usd: 1350,
        drive_hours: 5.5,
        flight_note: "~5.5h drive",
        hook: "Turquoise Lake Michigan bluffs & Old Mission Peninsula wineries.",
        highlights: ["Sleeping Bear Dunes", "Old Mission Wineries"],
        notes: "",
        source: "starter_pack",
        priority: "next_up",
        pack_id: "midwest_weekenders",
      },
      {
        title: "Nashville Honky-Tonks & Hot Chicken",
        destination_city: "Nashville",
        destination_state: "TN",
        country: "US",
        lat: 36.1627,
        lon: -86.7816,
        airport: "BNA",
        target_season: "Spring / Fall",
        vibes: ["music", "food"],
        est_days: 3,
        est_budget_usd: 1500,
        drive_hours: 4.5,
        flight_note: "~4.5h drive",
        hook: "Historic Ryman acoustics, Broadway sets & East Nashville dining.",
        highlights: ["Ryman Auditorium", "Broadway"],
        notes: "",
        source: "starter_pack",
        priority: "someday",
        pack_id: "midwest_weekenders",
      },
    ],
    places: [
      {
        place_id: "demo-trattoria-stella",
        name: "Trattoria Stella",
        category: "dining",
        destination_city: "Traverse City",
        destination_state: "MI",
        address: "Traverse City, MI",
        lat: 44.7631,
        lon: -85.6206,
        rating: 4.8,
        price_tier: "$$$",
        summary: "Northern Michigan farm-to-table cellar dining.",
        website: "",
        maps_url: "https://maps.google.com",
        review_links: { yelp: "https://www.yelp.com" },
        notes: "",
      },
    ],
  },
  {
    info: {
      id: "iconic_food_cities",
      name: "Iconic Food Cities",
      description: "Culinary cities built around signature regional dishes and markets.",
      idea_count: 1,
      place_count: 1,
      already_added_ideas: 0,
      preview_cities: ["Charleston, SC", "New Orleans, LA"],
    },
    ideas: [
      {
        title: "Charleston Lowcountry Table & Squares",
        destination_city: "Charleston",
        destination_state: "SC",
        country: "US",
        lat: 32.7765,
        lon: -79.9311,
        airport: "CHS",
        target_season: "Spring / Fall",
        vibes: ["food", "historic", "coastal"],
        est_days: 4,
        est_budget_usd: 1950,
        drive_hours: 10.5,
        flight_note: "Fly IND -> CHS",
        hook: "She-crab soup, wood-fired oysters, and cobblestone strolls.",
        highlights: ["King Street Dining", "Rainbow Row"],
        notes: "",
        source: "starter_pack",
        priority: "next_up",
        pack_id: "iconic_food_cities",
      },
    ],
    places: [
      {
        place_id: "demo-husk",
        name: "Husk Restaurant",
        category: "dining",
        destination_city: "Charleston",
        destination_state: "SC",
        address: "76 Queen St, Charleston, SC",
        lat: 32.7765,
        lon: -79.9311,
        rating: 4.7,
        price_tier: "$$$$",
        summary: "Iconic heirloom Southern kitchen in a restored Victorian home.",
        website: "",
        maps_url: "https://maps.google.com",
        review_links: { yelp: "https://www.yelp.com" },
        notes: "",
      },
    ],
  },
];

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
      status: "auto",
      is_completed: false,
      trip_rating: null,
      favorite_meal: "",
      favorite_memory: "",
      item_count: 3,
      total_expenses_usd: 740,
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      name: "Asheville Fall Blue Ridge Weekend",
      destination_city: "Asheville",
      destination_state: "NC",
      dest_lat: 35.5951,
      dest_lon: -82.5515,
      dest_airport: "AVL",
      home_city: "Fishers, IN",
      home_airport: "IND",
      travel_mode: "drive",
      travelers_group: "Couple",
      start_date: "2024-10-12",
      end_date: "2024-10-15",
      budget_usd: 1450,
      notes: "Peak October foliage along Craggy Gardens and River Arts District breweries.",
      status: "completed",
      is_completed: true,
      trip_rating: 5,
      favorite_meal: "Pan con tomate & jamon iberico at Curate Bar de Tapas",
      favorite_memory: "Golden hour sunset above the mist at Craggy Pinnacle overlook",
      item_count: 0,
      total_expenses_usd: 0,
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      name: "San Diego Gaslamp & Petco Park",
      destination_city: "San Diego",
      destination_state: "CA",
      dest_lat: 32.7157,
      dest_lon: -117.1611,
      dest_airport: "SAN",
      home_city: "Fishers, IN",
      home_airport: "IND",
      travel_mode: "flight",
      travelers_group: "Couple",
      start_date: "2023-07-08",
      end_date: "2023-07-12",
      budget_usd: 2100,
      notes: "Balboa Park, La Jolla sea lions, and sunset Padres game at Petco.",
      status: "completed",
      is_completed: true,
      trip_rating: 4,
      favorite_meal: "Grilled mahi tacos at The Taco Stand in La Jolla",
      favorite_memory: "Walk-off home run at Petco Park with bay breeze",
      item_count: 0,
      total_expenses_usd: 0,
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

  const ideas: TripIdeaRecord[] = [
    {
      id: 1,
      title: "Banff & Moraine Lake Glacial Loop",
      destination_city: "Banff",
      destination_state: "AB",
      country: "CA",
      lat: 51.1784,
      lon: -115.5708,
      airport: "YYC",
      target_season: "Jun–Sep",
      vibes: ["parks", "mountains", "outdoors"],
      est_days: 5,
      est_budget_usd: 2400,
      drive_hours: null,
      flight_note: "Fly IND -> YYC",
      hook: "Turquoise glacial lakes beneath rugged Canadian Rockies peaks.",
      highlights: ["Lake Louise", "Moraine Lake", "Johnston Canyon"],
      notes: "",
      source: "starter_pack",
      priority: "next_up",
      pack_id: "starter_default",
      created_at: now,
    },
    {
      id: 2,
      title: "Montreal Bagels, Smoked Meat & Bistros",
      destination_city: "Montreal",
      destination_state: "QC",
      country: "CA",
      lat: 45.5017,
      lon: -73.5673,
      airport: "YUL",
      target_season: "May–Oct",
      vibes: ["food", "historic", "walkable"],
      est_days: 4,
      est_budget_usd: 1650,
      drive_hours: 12.2,
      flight_note: "Fly IND -> YUL",
      hook: "Wood-fired Mile End bagels, Jean-Talon Market stalls, and Old Montreal cobblestoned evenings.",
      highlights: ["Old Montreal", "Jean-Talon Market", "Mount Royal"],
      notes: "",
      source: "starter_pack",
      priority: "someday",
      pack_id: "starter_default",
      created_at: now,
    },
  ];

  const savedPlaces: SavedPlaceRecord[] = [
    {
      id: 1,
      place_id: "demo-curate-asheville",
      name: "Curate Bar de Tapas",
      category: "Spanish Restaurant",
      destination_city: "Asheville",
      destination_state: "NC",
      address: "13 Biltmore Ave, Asheville, NC",
      lat: 35.5944,
      lon: -82.5514,
      rating: 4.8,
      review_count: 5400,
      price_tier: "$$$",
      summary: "James Beard-recognized tapas counter & vermouth bar.",
      website: "https://curatetapasbar.com",
      maps_url: "https://maps.google.com",
      review_links: {
        yelp: "https://www.yelp.com/search?find_desc=Curate&find_loc=Asheville%2C+NC",
        tripadvisor: "https://www.tripadvisor.com/Search?q=Curate+Asheville+NC",
        opentable: "https://www.opentable.com/s?term=Curate+Asheville",
        google_maps: "https://maps.google.com",
      },
      notes: "",
      created_at: now,
    },
  ];

  return { trips, itemsByTrip, expensesByTrip, packingByTrip, threads: [], messages: {}, ideas, savedPlaces };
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
      nps_configured: false,
      gemini_configured: true,
      home_city: "Fishers, IN",
      home_airport: "IND",
      us_cities: [
        { city: "Boston", state: "MA", lat: 42.3601, lon: -71.0589, airport: "BOS", timezone: "America/New_York", mlb_teams: [{ team_id: 111, name: "Boston Red Sox", stadium: "Fenway Park", lat: 42.3467, lon: -71.0972 }] },
        { city: "Chicago", state: "IL", lat: 41.8781, lon: -87.6298, airport: "ORD", timezone: "America/Chicago", mlb_teams: [{ team_id: 112, name: "Chicago Cubs", stadium: "Wrigley Field", lat: 41.9484, lon: -87.6553 }] },
        { city: "Asheville", state: "NC", lat: 35.5951, lon: -82.5515, airport: "AVL", timezone: "America/New_York", mlb_teams: [] },
        { city: "Montreal", state: "QC", lat: 45.5017, lon: -73.5673, airport: "YUL", timezone: "America/Toronto", mlb_teams: [] },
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
      status: p.status || "auto",
      is_completed: computeDemoCompleted(p.status, p.end_date || nowIso().slice(0, 10)),
      trip_rating: p.trip_rating ?? null,
      favorite_meal: p.favorite_meal || "",
      favorite_memory: p.favorite_memory || "",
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
      category: String((body as { category?: string })?.category || "dining"),
      source_used: "demo_fixture",
      google_places_configured: false,
      warnings: [],
      places: [
        {
          place_id: "pl-1",
          source: "demo",
          name: `${city} Tasting Table & Bistro`,
          category: "Restaurant",
          address: `120 Main St, ${city}`,
          lat: 42.3394,
          lon: -71.094,
          rating: 4.8,
          review_count: 1420,
          price_tier: "$$$",
          hours_summary: "5 PM – 10:30 PM",
          summary: "Neighborhood dining highlight with patio seating and seasonal cocktails.",
          website: "https://example.com",
          maps_url: "https://maps.google.com",
          photo_ref: "",
          attributes: ["Reservations", "Patio", "Cocktails"],
          review_links: {
            yelp: `https://www.yelp.com/search?find_desc=Restaurant&find_loc=${encodeURIComponent(city)}`,
            tripadvisor: `https://www.tripadvisor.com/Search?q=${encodeURIComponent(city)}`,
            opentable: `https://www.opentable.com/s?term=${encodeURIComponent(city)}`,
            google_maps: "https://maps.google.com",
          },
        },
      ],
    } as PlacesSearchResponse;
  }

  if (path === "/api/trips/places/detail") {
    const p = body as { place_id?: string; name?: string; city?: string };
    const name = p?.name || "Featured Spot";
    const city = p?.city || "Boston";
    return {
      place_id: p?.place_id || "pl-1",
      source: "demo_fixture",
      name,
      address: `120 Main St, ${city}`,
      phone: "(555) 234-5678",
      rating: 4.8,
      review_count: 1420,
      price_tier: "$$$",
      hours: ["Tue–Thu: 5:00 – 10:00 PM", "Fri–Sun: 4:30 – 11:00 PM"],
      editorial_summary: "Critically praised destination highlight.",
      review_summary_text: "Diners praise the lively atmosphere, attentive service, and wood-fired small plates.",
      review_summary_uri: "https://maps.google.com",
      reviews: [
        { author: "Alex M.", author_url: "", rating: 5, relative_time: "2 weeks ago", text: "Worth booking ahead — standout seasonal menu and great patio." },
      ],
      photo_refs: [],
      attributes: ["Reservations", "Patio", "Cocktails"],
      website: "https://example.com",
      maps_url: "https://maps.google.com",
      review_links: {
        yelp: `https://www.yelp.com/search?find_desc=${encodeURIComponent(name)}`,
        tripadvisor: `https://www.tripadvisor.com/Search?q=${encodeURIComponent(name)}`,
        opentable: `https://www.opentable.com/s?term=${encodeURIComponent(name)}`,
        google_maps: "https://maps.google.com",
      },
      cached: false,
    } as PlaceDetailResponse;
  }

  if (path === "/api/trips/places/review-verdict") {
    const p = body as { name?: string; city?: string };
    return {
      name: p?.name || "Featured Spot",
      city: p?.city || "Boston",
      verdict_headline: "Standout local favorite worth booking ahead",
      worth_it_rating: "Must-Go",
      consensus_summary: "Consistently high scores across Google, Yelp, and Reddit threads; book 1-2 weeks out or sit at the bar early.",
      must_order_or_do: ["Signature small plates", "Seasonal house cocktail", "Outdoor courtyard table"],
      best_time_to_visit: "Weeknights or early 5:15 PM seating",
      reservation_tip: "OpenTable drops tables 14 days ahead; bar seats hold for walk-ins.",
      watch_outs: ["Peak Friday waits can exceed 45 minutes without reservations"],
      sources_cited: ["Yelp", "TripAdvisor", "Eater", "Reddit"],
      review_links: { google_maps: "https://maps.google.com" },
      model: "credenza-demo",
      cached: false,
    } as PlaceReviewVerdictResponse;
  }

  if (path.startsWith("/api/trips/guide")) {
    return {
      title: "Asheville, NC",
      city: "Asheville",
      state: "NC",
      source: "Wikivoyage (Demo)",
      url: "https://en.wikivoyage.org/wiki/Asheville",
      thumbnail_url: "",
      summary: "Vibrant Blue Ridge mountain city known for craft breweries, tapas/Farm-to-Table dining, and Scenic Parkway overlooks.",
      sections: [
        { heading: "Overview", content: "Nested in the Blue Ridge Mountains, Asheville blends historic Art Deco architecture with riverfront trails and renowned food." },
        { heading: "Eat", content: "Highlight spots span Biltmore Avenue tapas, West Asheville biscuit bakeries, and South Slope wood-fired kitchens." },
        { heading: "Do", content: "Drive Blue Ridge Parkway overlooks, tour the River Arts District, and catch sunset from Craggy Gardens." },
      ],
      cached: false,
    } as WikivoyageGuideResponse;
  }

  if (path.startsWith("/api/trips/parks")) {
    return {
      source: "U.S. & Canada Parks Directory (Demo)",
      nps_configured: false,
      state_code: "",
      query: "",
      warnings: [],
      parks: [
        {
          park_code: "grsm",
          full_name: "Great Smoky Mountains National Park",
          states: "NC, TN",
          country: "US",
          lat: 35.6118,
          lon: -83.4895,
          designation: "National Park",
          best_months: "Apr–Jun, Sep–Nov",
          description: "Misty Appalachian ridges, Cades Cove wildlife loops, and waterfalls.",
          highlights: ["Clingmans Dome", "Cades Cove", "Alum Cave Trail"],
          alerts: [],
          entrance_fee: "",
          url: "https://www.nps.gov/grsm/index.htm",
          alltrails_url: "https://www.alltrails.com/parks/us/tennessee/great-smoky-mountains-national-park",
        },
      ],
    } as ParksSearchResponse;
  }

  if (path === "/api/trips/discover/suggest") {
    return {
      home_city: "Fishers, IN",
      home_airport: "IND",
      mode_used: "instant",
      gemini_configured: true,
      suggestions: [
        {
          id: "cat-asheville-nc",
          title: "Asheville Discovery Escape",
          destination_city: "Asheville",
          destination_state: "NC",
          country: "US",
          lat: 35.5951,
          lon: -82.5515,
          airport: "AVL",
          target_season: "Fall",
          vibes: ["outdoors", "food", "breweries"],
          est_days: 3,
          est_budget_usd: 1100,
          distance_miles: 360,
          drive_hours: 6.2,
          flight_note: "~6.2h drive (360 mi)",
          hook: "Blue Ridge Parkway hikes, River Arts District & acclaimed downtown dining.",
          signature_eat: "Curate Bar de Tapas",
          highlights: ["Blue Ridge Parkway", "River Arts District", "Biltmore Village"],
          travel_links: { google_flights: "https://www.google.com/travel/flights", google_hotels: "https://www.google.com/travel/hotels" },
          review_links: { yelp: "https://www.yelp.com", tripadvisor: "https://www.tripadvisor.com" },
          source: "Wayfinder Catalog (Demo)",
        },
      ],
      seasonal_radar: [
        {
          id: "radar-fall",
          season: "Fall (Sep–Nov)",
          months: [9, 10, 11],
          title: "Foliage Drives & October Baseball",
          summary: "Crisp Appalachian mountain hikes and autumn food halls.",
          destinations: [{ city: "Asheville", state: "NC", why: "Peak Blue Ridge color" }],
        },
      ],
      warnings: [],
      cached: false,
    } as TripDiscoverResponse;
  }

  if (path === "/api/trips/discover/draft-trip" && method === "POST") {
    const p = body as { name?: string; destination_city?: string; destination_state?: string; start_date?: string; end_date?: string; budget_usd?: number };
    const id = nextNumericId(st.trips, 1);
    const created: TripSummaryRecord = {
      id,
      name: p.name || `${p.destination_city || "New"} Discovery Trip`,
      destination_city: p.destination_city || "Asheville",
      destination_state: p.destination_state || "NC",
      dest_lat: 35.5951,
      dest_lon: -82.5515,
      dest_airport: "AVL",
      home_city: "Fishers, IN",
      home_airport: "IND",
      travel_mode: "both",
      travelers_group: "Couple",
      start_date: p.start_date || nowIso().slice(0, 10),
      end_date: p.end_date || nowIso().slice(0, 10),
      budget_usd: p.budget_usd || 1400,
      notes: "Drafted from Wayfinder Discover",
      item_count: 1,
      total_expenses_usd: 450,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.trips.unshift(created);
    st.itemsByTrip[id] = [
      { id: 1, trip_id: id, day_number: 1, sort_order: 0, category: "dining", title: "Signature Local Dinner", start_time: "19:00", end_time: "20:30", venue_name: "Downtown Square", address: `${created.destination_city}, ${created.destination_state}`, lat: 35.5951, lon: -82.5515, cost_usd: 90, booking_status: "planned", confirmation_code: "", external_url: "", notes: "", created_at: nowIso() },
    ];
    st.expensesByTrip[id] = [];
    st.packingByTrip[id] = [];
    saveTripsState(st);
    return { trip: created, items: st.itemsByTrip[id], expenses: [], packing: [] } as TripDetailResponse;
  }

  if (path === "/api/trips/bucket") {
    return { ideas: st.ideas || [], places: st.savedPlaces || [] } as TripBucketResponse;
  }
  if (path === "/api/trips/bucket/packs") {
    return DEMO_BUCKET_PACKS.map((p) => {
      const already = (st.ideas || []).filter((i) =>
        p.ideas.some(
          (pi) =>
            pi.destination_city.toLowerCase() === i.destination_city.toLowerCase() &&
            pi.destination_state.toLowerCase() === i.destination_state.toLowerCase()
        )
      ).length;
      return { ...p.info, already_added_ideas: already };
    });
  }
  const packApplyMatch = path.match(/^\/api\/trips\/bucket\/packs\/([^/]+)\/apply$/);
  if (packApplyMatch && method === "POST") {
    const pid = decodeURIComponent(packApplyMatch[1]);
    const pk = DEMO_BUCKET_PACKS.find((x) => x.info.id === pid) ?? DEMO_BUCKET_PACKS[0];
    let ideasAdded = 0;
    let placesAdded = 0;
    let skipped = 0;
    for (const idea of pk.ideas) {
      const dup = (st.ideas || []).some((i) => i.destination_city.toLowerCase() === idea.destination_city.toLowerCase());
      if (dup) {
        skipped++;
      } else {
        st.ideas = [{ ...idea, id: nextNumericId(st.ideas || [], 1), created_at: nowIso() }, ...(st.ideas || [])];
        ideasAdded++;
      }
    }
    for (const pl of pk.places) {
      const dup = (st.savedPlaces || []).some((x) => x.name.toLowerCase() === pl.name.toLowerCase());
      if (dup) {
        skipped++;
      } else {
        st.savedPlaces = [{ ...pl, id: nextNumericId(st.savedPlaces || [], 1), created_at: nowIso() }, ...(st.savedPlaces || [])];
        placesAdded++;
      }
    }
    saveTripsState(st);
    return {
      pack_id: pk.info.id,
      pack_name: pk.info.name,
      ideas_added: ideasAdded,
      places_added: placesAdded,
      skipped,
    } as BucketPackApplyResponse;
  }
  if (path === "/api/trips/bucket/generate" && method === "POST") {
    const prompt = String((body as { prompt?: string })?.prompt || "");
    return {
      prompt_used: prompt || "Balanced US/Canada Bucket Ideas",
      excluded_cities: st.trips.map((t) => `${t.destination_city}, ${t.destination_state}`),
      ideas: [
        {
          title: "Bar Harbor & Acadia Sunrise",
          destination_city: "Bar Harbor",
          destination_state: "ME",
          country: "US",
          lat: 44.3876,
          lon: -68.2039,
          airport: "BHB",
          target_season: "Jun–Oct",
          vibes: ["parks", "coastal", "food"],
          est_days: 4,
          est_budget_usd: 1850,
          drive_hours: 15.5,
          flight_note: "Fly IND -> BHB",
          hook: "Cadillac Mountain sunrise above granite sea cliffs & fresh lobster pounds.",
          highlights: ["Cadillac Mountain", "Jordan Pond Path"],
          priority: "next_up",
        },
      ],
      places: [
        {
          name: "Jordan Pond House",
          category: "dining",
          destination_city: "Bar Harbor",
          destination_state: "ME",
          price_tier: "$$",
          summary: "Historic lawn tea house famed for warm popovers overlooking the Bubbles.",
          review_links: { yelp: "https://www.yelp.com" },
        },
      ],
      model: "credenza-demo",
    } as BucketGenerateResponse;
  }
  if (path === "/api/trips/bucket/ideas" && method === "POST") {
    const p = body as Partial<TripIdeaRecord>;
    const rec: TripIdeaRecord = {
      id: nextNumericId(st.ideas || [], 1),
      title: p.title || "Trip Idea",
      destination_city: p.destination_city || "",
      destination_state: p.destination_state || "",
      country: p.country || "US",
      lat: p.lat ?? null,
      lon: p.lon ?? null,
      airport: p.airport || "",
      target_season: p.target_season || "",
      vibes: p.vibes || [],
      est_days: p.est_days || 3,
      est_budget_usd: p.est_budget_usd || 1500,
      drive_hours: p.drive_hours ?? null,
      flight_note: p.flight_note || "",
      hook: p.hook || "",
      highlights: p.highlights || [],
      notes: p.notes || "",
      source: p.source || "discover",
      priority: p.priority || "someday",
      pack_id: p.pack_id || "",
      created_at: nowIso(),
    };
    st.ideas = [rec, ...(st.ideas || [])];
    saveTripsState(st);
    return rec;
  }
  const ideaMatch = path.match(/^\/api\/trips\/bucket\/ideas\/(\d+)$/);
  if (ideaMatch && method === "PATCH") {
    const iid = Number(ideaMatch[1]);
    const rec = (st.ideas || []).find((i) => i.id === iid);
    if (rec) {
      Object.assign(rec, body as Partial<TripIdeaRecord>);
      saveTripsState(st);
      return rec;
    }
    return { error: "Not found" };
  }
  if (ideaMatch && method === "DELETE") {
    const iid = Number(ideaMatch[1]);
    st.ideas = (st.ideas || []).filter((i) => i.id !== iid);
    saveTripsState(st);
    return { deleted: true, id: iid };
  }
  if (path === "/api/trips/scrapbook/log" && method === "POST") {
    const p = body as { name?: string; destination_city?: string; destination_state?: string; start_date?: string; end_date?: string; month_year?: string; trip_rating?: number; favorite_meal?: string; favorite_memory?: string };
    const id = nextNumericId(st.trips, 1);
    const sDate = p.start_date || (p.month_year ? `${p.month_year}-01` : "2024-06-15");
    const eDate = p.end_date || (p.month_year ? `${p.month_year}-04` : "2024-06-18");
    const created: TripSummaryRecord = {
      id,
      name: p.name || `${p.destination_city || "Trip"} (${sDate.slice(0, 4)})`,
      destination_city: p.destination_city || "Chicago",
      destination_state: p.destination_state || "IL",
      dest_lat: 41.8781,
      dest_lon: -87.6298,
      dest_airport: "ORD",
      home_city: "Fishers, IN",
      home_airport: "IND",
      travel_mode: "both",
      travelers_group: "Couple",
      start_date: sDate,
      end_date: eDate,
      budget_usd: 0,
      notes: "",
      status: "completed",
      is_completed: true,
      trip_rating: p.trip_rating ?? 5,
      favorite_meal: p.favorite_meal || "",
      favorite_memory: p.favorite_memory || "",
      item_count: 0,
      total_expenses_usd: 0,
      created_at: nowIso(),
      updated_at: nowIso(),
    };
    st.trips.unshift(created);
    st.itemsByTrip[id] = [];
    st.expensesByTrip[id] = [];
    st.packingByTrip[id] = [];
    st.ideas = (st.ideas || []).map((i) =>
      i.destination_city.toLowerCase() === created.destination_city.toLowerCase()
        ? { ...i, priority: "visited" }
        : i
    );
    saveTripsState(st);
    return { trip: created, items: [], expenses: [], packing: [] } as TripDetailResponse;
  }
  if (path === "/api/trips/scrapbook/import" && method === "POST") {
    const raw = String((body as { raw_text?: string })?.raw_text || "");
    const lines = raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    const createdList: TripSummaryRecord[] = [];
    for (const ln of lines) {
      const city = ln.split(/[-|,]/)[0].trim() || "Chicago";
      const id = nextNumericId(st.trips, 1);
      const rec: TripSummaryRecord = {
        id,
        name: `${city} (2024)`,
        destination_city: city,
        destination_state: "",
        dest_lat: 41.8781,
        dest_lon: -87.6298,
        dest_airport: "",
        home_city: "Fishers, IN",
        home_airport: "IND",
        travel_mode: "both",
        travelers_group: "Couple",
        start_date: "2024-07-01",
        end_date: "2024-07-04",
        budget_usd: 0,
        notes: "",
        status: "completed",
        is_completed: true,
        trip_rating: 5,
        favorite_meal: "",
        favorite_memory: "",
        item_count: 0,
        total_expenses_usd: 0,
        created_at: nowIso(),
        updated_at: nowIso(),
      };
      st.trips.unshift(rec);
      st.itemsByTrip[id] = [];
      st.expensesByTrip[id] = [];
      st.packingByTrip[id] = [];
      createdList.push(rec);
    }
    saveTripsState(st);
    return { created: createdList, skipped: [] } as ScrapbookImportResponse;
  }
  if (path === "/api/trips/bucket/places" && method === "POST") {
    const p = body as Partial<SavedPlaceRecord>;
    const rec: SavedPlaceRecord = {
      id: nextNumericId(st.savedPlaces || [], 1),
      place_id: p.place_id || "",
      name: p.name || "Place",
      category: p.category || "dining",
      destination_city: p.destination_city || "",
      destination_state: p.destination_state || "",
      address: p.address || "",
      lat: p.lat ?? null,
      lon: p.lon ?? null,
      rating: p.rating ?? null,
      review_count: p.review_count ?? null,
      price_tier: p.price_tier || "",
      summary: p.summary || "",
      website: p.website || "",
      maps_url: p.maps_url || "",
      review_links: p.review_links || {},
      notes: p.notes || "",
      created_at: nowIso(),
    };
    st.savedPlaces = [rec, ...(st.savedPlaces || [])];
    saveTripsState(st);
    return rec;
  }
  const spDelMatch = path.match(/^\/api\/trips\/bucket\/places\/(\d+)$/);
  if (spDelMatch && method === "DELETE") {
    const sid = Number(spDelMatch[1]);
    st.savedPlaces = (st.savedPlaces || []).filter((x) => x.id !== sid);
    saveTripsState(st);
    return { deleted: true, id: sid };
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
        trip.is_completed = computeDemoCompleted(trip.status, trip.end_date);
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

  if (path === "/api/trips/footprint" && method === "GET") {
    return {
      stats: { us_states_visited: 6, us_states_total: 50, countries_visited: 1, total_places: 4, total_gps_photos: 214, est_miles_traveled: 1840 },
      us_states: [
        { code: "MA", name: "Massachusetts", lat: 42.23, lon: -71.53, visited: true, sources: ["trip", "photo"], is_manual: false, years: [2025] },
        { code: "FL", name: "Florida", lat: 27.77, lon: -81.69, visited: true, sources: ["photo"], is_manual: false, years: [2024] },
        { code: "CA", name: "California", lat: 36.12, lon: -119.68, visited: true, sources: ["manual"], is_manual: true, years: [2023] },
      ],
      countries: [{ code: "BS", name: "Bahamas", sources: ["photo"], photo_count: 28, trip_count: 0, is_manual: false }],
      places: [{ id: "geo:42.25:-71.00", label: "Boston, MA", lat: 42.36, lon: -71.06, region_code: "MA", photo_count: 64, trip_ids: [], trip_titles: [], years: [2025], sample_thumbs: [], sources: ["photo"] }],
      by_year: [{ year: 2025, photos: 64, trips: 1, states_count: 1, states: ["MA"] }],
    };
  }
  if (path.startsWith("/api/trips/footprint/manual")) {
    return { ok: true, code: "CA", kind: "us_state", name: "California" };
  }

  return { ok: true };
}
