export interface UsMlbTeam {
  team_id: number;
  name: string;
  stadium: string;
  lat: number;
  lon: number;
}

export interface UsCityItem {
  city: string;
  state: string;
  lat: number;
  lon: number;
  airport: string;
  timezone: string;
  mlb_teams: UsMlbTeam[];
}

export interface TripStatusResponse {
  google_places_configured: boolean;
  ticketmaster_configured: boolean;
  nps_configured?: boolean;
  gemini_configured: boolean;
  home_city: string;
  home_airport: string;
  us_cities: UsCityItem[];
}

export interface TripSummaryRecord {
  id: number;
  name: string;
  destination_city: string;
  destination_state: string;
  dest_lat: number;
  dest_lon: number;
  dest_airport: string;
  home_city: string;
  home_airport: string;
  travel_mode: string;
  travelers_group: string;
  start_date: string;
  end_date: string;
  budget_usd: number;
  notes: string;
  status?: string;
  is_completed?: boolean;
  trip_rating?: number | null;
  favorite_meal?: string;
  favorite_memory?: string;
  item_count: number;
  total_expenses_usd: number;
  created_at: string;
  updated_at: string;
}

export interface TripItemRecord {
  id: number;
  trip_id: number;
  day_number: number;
  sort_order: number;
  category: string;
  title: string;
  start_time: string;
  end_time: string;
  venue_name: string;
  address: string;
  lat?: number | null;
  lon?: number | null;
  cost_usd: number;
  booking_status: string;
  confirmation_code: string;
  external_url: string;
  notes: string;
  created_at: string;
}

export interface TripExpenseRecord {
  id: number;
  trip_id: number;
  category: string;
  label: string;
  amount_usd: number;
  is_booked: boolean;
  notes: string;
  created_at: string;
}

export interface TripPackingRecord {
  id: number;
  trip_id: number;
  category: string;
  item_name: string;
  is_packed: boolean;
  created_at: string;
}

export interface TripDetailResponse {
  trip: TripSummaryRecord;
  items: TripItemRecord[];
  expenses: TripExpenseRecord[];
  packing: TripPackingRecord[];
}

export interface OptimizeDayResponse {
  day_number: number;
  ordered_ids: number[];
  original_miles: number;
  optimized_miles: number;
  miles_saved: number;
}

export interface WeatherDayItem {
  date: string;
  temp_max_f?: number | null;
  temp_min_f?: number | null;
  precip_prob_pct?: number | null;
  weather_code: number;
  condition: string;
}

export interface TripOverviewResponse {
  trip_id: number;
  weather: {
    is_historical_estimate: boolean;
    source: string;
    days: WeatherDayItem[];
    packing_hints: string[];
  };
  home_drive_route?: {
    from: string;
    distance_miles: number;
    duration_min: number;
    source: string;
  } | null;
  travel_links: Record<string, string>;
  city_guide: {
    title: string;
    extract: string;
    thumbnail_url: string;
    url: string;
  };
  day_routes: Record<
    string,
    {
      distance_miles: number;
      duration_min: number;
      legs: { leg_index: number; distance_miles: number; duration_min: number }[];
      geometry: [number, number][];
      source: string;
    }
  >;
}

export interface EventItem {
  event_id: string;
  source: string;
  category: string;
  league: string;
  title: string;
  venue: string;
  city: string;
  state: string;
  lat?: number | null;
  lon?: number | null;
  date: string;
  start_time: string;
  price_min?: number | null;
  price_max?: number | null;
  url: string;
  image_url?: string | null;
  ticket_links?: Record<string, string>;
}

export interface EventsSearchResponse {
  city: string;
  start_date: string;
  end_date: string;
  ticketmaster_configured: boolean;
  gemini_entertainment_enabled?: boolean;
  sources_used: string[];
  warnings: string[];
  city_ticket_links?: Record<string, string>;
  events: EventItem[];
}

export interface PlaceItem {
  place_id: string;
  source: string;
  name: string;
  category: string;
  address: string;
  lat: number;
  lon: number;
  rating?: number | null;
  review_count?: number | null;
  price_tier: string;
  hours_summary: string;
  summary: string;
  website: string;
  maps_url: string;
  photo_ref?: string;
  attributes?: string[];
  review_links?: Record<string, string>;
}

export interface PlaceReviewItem {
  author: string;
  author_url: string;
  rating?: number | null;
  relative_time: string;
  text: string;
}

export interface PlaceDetailResponse {
  place_id: string;
  source: string;
  name: string;
  address: string;
  phone: string;
  rating?: number | null;
  review_count?: number | null;
  price_tier: string;
  hours: string[];
  editorial_summary: string;
  review_summary_text: string;
  review_summary_uri: string;
  reviews: PlaceReviewItem[];
  photo_refs: string[];
  attributes: string[];
  website: string;
  maps_url: string;
  review_links: Record<string, string>;
  cached: boolean;
}

export interface PlaceReviewVerdictResponse {
  name: string;
  city: string;
  verdict_headline: string;
  worth_it_rating: string;
  consensus_summary: string;
  must_order_or_do: string[];
  best_time_to_visit: string;
  reservation_tip: string;
  watch_outs: string[];
  sources_cited: string[];
  review_links: Record<string, string>;
  model: string;
  cached: boolean;
}

export interface GuideSectionItem {
  heading: string;
  content: string;
}

export interface WikivoyageGuideResponse {
  title: string;
  city: string;
  state: string;
  source: string;
  url: string;
  thumbnail_url: string;
  summary: string;
  sections: GuideSectionItem[];
  cached: boolean;
}

export interface ParkItem {
  park_code: string;
  full_name: string;
  states: string;
  country: string;
  lat?: number | null;
  lon?: number | null;
  designation: string;
  best_months: string;
  description: string;
  highlights: string[];
  alerts: { title: string; category: string; description: string }[];
  entrance_fee: string;
  url: string;
  alltrails_url: string;
}

export interface ParksSearchResponse {
  source: string;
  nps_configured: boolean;
  state_code: string;
  query: string;
  warnings: string[];
  parks: ParkItem[];
}

export interface TripPitchItem {
  id: string;
  title: string;
  destination_city: string;
  destination_state: string;
  country: string;
  lat?: number | null;
  lon?: number | null;
  airport: string;
  target_season: string;
  vibes: string[];
  est_days: number;
  est_budget_usd: number;
  distance_miles?: number | null;
  drive_hours?: number | null;
  flight_note: string;
  hook: string;
  signature_eat: string;
  highlights: string[];
  travel_links: Record<string, string>;
  review_links: Record<string, string>;
  source: string;
}

export interface SeasonalRadarDeck {
  id: string;
  season: string;
  months: number[];
  title: string;
  summary: string;
  destinations: { city: string; state: string; why: string }[];
}

export interface TripDiscoverResponse {
  home_city: string;
  home_airport: string;
  mode_used: string;
  gemini_configured: boolean;
  suggestions: TripPitchItem[];
  seasonal_radar: SeasonalRadarDeck[];
  warnings: string[];
  cached: boolean;
}

export interface TripIdeaRecord {
  id: number;
  title: string;
  destination_city: string;
  destination_state: string;
  country: string;
  lat?: number | null;
  lon?: number | null;
  airport: string;
  target_season: string;
  vibes: string[];
  est_days: number;
  est_budget_usd: number;
  drive_hours?: number | null;
  flight_note: string;
  hook: string;
  highlights: string[];
  notes: string;
  source: string;
  priority: "next_up" | "someday" | "visited";
  pack_id?: string;
  created_at: string;
}

export interface BucketPackInfo {
  id: string;
  name: string;
  description: string;
  idea_count: number;
  place_count: number;
  already_added_ideas: number;
  preview_cities: string[];
}

export interface BucketPackApplyResponse {
  pack_id: string;
  pack_name: string;
  ideas_added: number;
  places_added: number;
  skipped: number;
}

export interface BucketGeneratedIdea {
  title: string;
  destination_city: string;
  destination_state: string;
  country: string;
  lat?: number | null;
  lon?: number | null;
  airport?: string;
  target_season?: string;
  vibes: string[];
  est_days: number;
  est_budget_usd: number;
  drive_hours?: number | null;
  flight_note?: string;
  hook: string;
  highlights: string[];
  priority: "next_up" | "someday" | "visited";
}

export interface BucketGeneratedPlace {
  name: string;
  category: string;
  destination_city: string;
  destination_state: string;
  price_tier: string;
  summary: string;
  review_links: Record<string, string>;
}

export interface BucketGenerateResponse {
  prompt_used: string;
  excluded_cities: string[];
  ideas: BucketGeneratedIdea[];
  places: BucketGeneratedPlace[];
  model: string;
}

export interface ScrapbookImportResponse {
  created: TripSummaryRecord[];
  skipped: string[];
}

export interface SavedPlaceRecord {
  id: number;
  place_id: string;
  name: string;
  category: string;
  destination_city: string;
  destination_state: string;
  address: string;
  lat?: number | null;
  lon?: number | null;
  rating?: number | null;
  review_count?: number | null;
  price_tier: string;
  summary: string;
  website: string;
  maps_url: string;
  review_links: Record<string, string>;
  notes: string;
  created_at: string;
}

export interface TripBucketResponse {
  ideas: TripIdeaRecord[];
  places: SavedPlaceRecord[];
}

export interface PlacesSearchResponse {
  city: string;
  category: string;
  source_used: string;
  google_places_configured: boolean;
  warnings: string[];
  places: PlaceItem[];
}

export interface ParsedBookingItem {
  title: string;
  category: string;
  date: string;
  start_time: string;
  end_time: string;
  venue_name: string;
  address: string;
  confirmation_code: string;
  cost_usd: number;
  notes: string;
}

export interface BookingImportResponse {
  summary: string;
  bookings: ParsedBookingItem[];
}

export interface TripAgentToolStep {
  tool: string;
  status: string;
  summary: string;
  duration_ms: number;
}

export interface TripAgentSuggestedStop {
  title: string;
  category: string;
  venue_name: string;
  address: string;
  lat?: number | null;
  lon?: number | null;
  date: string;
  rating?: number | null;
  price_tier: string;
  external_url: string;
  source: string;
}

export interface TripAgentMessageRecord {
  id: number;
  thread_id: number;
  role: string;
  content: string;
  tool_steps: TripAgentToolStep[];
  suggested_stops: TripAgentSuggestedStop[];
  model: string;
  created_at: string;
}

export interface TripAgentThreadSummary {
  id: number;
  trip_id?: number | null;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface TripAgentThreadDetailResponse {
  thread: TripAgentThreadSummary;
  messages: TripAgentMessageRecord[];
}

export interface TripAgentChatResponse {
  thread: TripAgentThreadSummary;
  message: TripAgentMessageRecord;
}
