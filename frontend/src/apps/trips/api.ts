import { request } from "../../core/http";
import type {
  BookingImportResponse,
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
  TripAgentChatResponse,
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
} from "./types";

export const getPlacePhotoUrl = (photoRef: string, maxWidth = 640): string => {
  if (!photoRef || import.meta.env.VITE_DEMO_MODE === "true") return "";
  return `/api/trips/places/photo?ref=${encodeURIComponent(photoRef)}&max_width=${maxWidth}`;
};

export const tripsApi = {
  getStatus: () => request<TripStatusResponse>("/api/trips/status"),

  listTrips: () => request<TripSummaryRecord[]>("/api/trips"),

  createTrip: (payload: {
    name: string;
    destination_city: string;
    destination_state?: string;
    home_city?: string;
    home_airport?: string;
    travel_mode?: string;
    travelers_group?: string;
    start_date: string;
    end_date: string;
    budget_usd?: number;
    notes?: string;
    status?: string;
    trip_rating?: number | null;
    favorite_meal?: string;
    favorite_memory?: string;
  }) =>
    request<TripDetailResponse>("/api/trips", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTrip: (tripId: number) => request<TripDetailResponse>(`/api/trips/${tripId}`),

  updateTrip: (
    tripId: number,
    payload: {
      name?: string;
      start_date?: string;
      end_date?: string;
      home_city?: string;
      home_airport?: string;
      travel_mode?: string;
      budget_usd?: number;
      notes?: string;
      status?: string;
      trip_rating?: number | null;
      favorite_meal?: string;
      favorite_memory?: string;
    }
  ) =>
    request<TripDetailResponse>(`/api/trips/${tripId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteTrip: (tripId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/${tripId}`, { method: "DELETE" }),

  getOverview: (tripId: number) =>
    request<TripOverviewResponse>(`/api/trips/${tripId}/overview`, { timeoutMs: 120_000 }),

  addItem: (
    tripId: number,
    payload: {
      day_number: number;
      category: string;
      title: string;
      start_time?: string;
      end_time?: string;
      venue_name?: string;
      address?: string;
      lat?: number | null;
      lon?: number | null;
      cost_usd?: number;
      booking_status?: string;
      confirmation_code?: string;
      external_url?: string;
      notes?: string;
    }
  ) =>
    request<TripItemRecord>(`/api/trips/${tripId}/items`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateItem: (
    tripId: number,
    itemId: number,
    payload: {
      day_number?: number;
      sort_order?: number;
      category?: string;
      title?: string;
      start_time?: string;
      end_time?: string;
      venue_name?: string;
      address?: string;
      cost_usd?: number;
      booking_status?: string;
      confirmation_code?: string;
      notes?: string;
    }
  ) =>
    request<TripItemRecord>(`/api/trips/${tripId}/items/${itemId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteItem: (tripId: number, itemId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/${tripId}/items/${itemId}`, {
      method: "DELETE",
    }),

  optimizeDay: (tripId: number, dayNumber: number) =>
    request<OptimizeDayResponse>(`/api/trips/${tripId}/days/${dayNumber}/optimize`, {
      method: "POST",
    }),

  searchEvents: (payload: {
    city: string;
    state?: string;
    start_date: string;
    end_date: string;
    categories?: string[];
    include_ai_shows?: boolean;
    force?: boolean;
  }) =>
    request<EventsSearchResponse>("/api/trips/events/search", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  searchPlaces: (payload: {
    city: string;
    state?: string;
    lat?: number;
    lon?: number;
    category: string;
    query?: string;
    force?: boolean;
  }) =>
    request<PlacesSearchResponse>("/api/trips/places/search", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  getPlaceDetail: (payload: {
    place_id: string;
    name?: string;
    city?: string;
    state?: string;
    category?: string;
    force?: boolean;
  }) =>
    request<PlaceDetailResponse>("/api/trips/places/detail", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    }),

  getPlaceReviewVerdict: (payload: {
    place_id?: string;
    name: string;
    city: string;
    state?: string;
    category?: string;
    force?: boolean;
  }) =>
    request<PlaceReviewVerdictResponse>("/api/trips/places/review-verdict", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  getDestinationGuide: (city: string, state = "", force = false) =>
    request<WikivoyageGuideResponse>(
      `/api/trips/guide?city=${encodeURIComponent(city)}&state=${encodeURIComponent(state)}&force=${force ? "true" : "false"}`,
      { timeoutMs: 60_000 }
    ),

  searchParks: (params?: { state?: string; q?: string; force?: boolean }) =>
    request<ParksSearchResponse>(
      `/api/trips/parks?state=${encodeURIComponent(params?.state || "")}&q=${encodeURIComponent(params?.q || "")}&force=${params?.force ? "true" : "false"}`,
      { timeoutMs: 60_000 }
    ),

  discoverSuggest: (payload: {
    home_city?: string;
    home_airport?: string;
    travel_radius?: string;
    vibes?: string[];
    month?: string;
    days?: number;
    budget_usd?: number;
    custom_prompt?: string;
    mode?: "instant" | "ai";
    force?: boolean;
  }) =>
    request<TripDiscoverResponse>("/api/trips/discover/suggest", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  draftTripFromIdea: (payload: {
    name?: string;
    destination_city: string;
    destination_state?: string;
    country?: string;
    lat?: number | null;
    lon?: number | null;
    airport?: string;
    start_date: string;
    end_date: string;
    budget_usd?: number;
    vibes?: string[];
    highlights?: string[];
    hook?: string;
    use_ai?: boolean;
  }) =>
    request<TripDetailResponse>("/api/trips/discover/draft-trip", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  getBucket: () => request<TripBucketResponse>("/api/trips/bucket"),

  saveIdea: (payload: {
    title: string;
    destination_city: string;
    destination_state?: string;
    country?: string;
    lat?: number | null;
    lon?: number | null;
    airport?: string;
    target_season?: string;
    vibes?: string[];
    est_days?: number;
    est_budget_usd?: number;
    drive_hours?: number | null;
    flight_note?: string;
    hook?: string;
    highlights?: string[];
    notes?: string;
    source?: string;
    priority?: "next_up" | "someday" | "visited";
    pack_id?: string;
  }) =>
    request<TripIdeaRecord>("/api/trips/bucket/ideas", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteIdea: (ideaId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/bucket/ideas/${ideaId}`, {
      method: "DELETE",
    }),

  savePlace: (payload: {
    place_id?: string;
    name: string;
    category?: string;
    destination_city?: string;
    destination_state?: string;
    address?: string;
    lat?: number | null;
    lon?: number | null;
    rating?: number | null;
    review_count?: number | null;
    price_tier?: string;
    summary?: string;
    website?: string;
    maps_url?: string;
    review_links?: Record<string, string>;
    notes?: string;
  }) =>
    request<SavedPlaceRecord>("/api/trips/bucket/places", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteSavedPlace: (savedId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/bucket/places/${savedId}`, {
      method: "DELETE",
    }),

  listBucketPacks: () => request<BucketPackInfo[]>("/api/trips/bucket/packs"),

  applyBucketPack: (packId: string) =>
    request<BucketPackApplyResponse>(`/api/trips/bucket/packs/${encodeURIComponent(packId)}/apply`, {
      method: "POST",
    }),

  generateBucketIdeas: (payload: { prompt?: string; count?: number }) =>
    request<BucketGenerateResponse>("/api/trips/bucket/generate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 120_000,
    }),

  updateIdea: (
    ideaId: number,
    payload: {
      priority?: "next_up" | "someday" | "visited";
      target_season?: string;
      est_days?: number;
      est_budget_usd?: number;
      notes?: string;
      hook?: string;
    }
  ) =>
    request<TripIdeaRecord>(`/api/trips/bucket/ideas/${ideaId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  logPriorTrip: (payload: {
    name?: string;
    destination_city: string;
    destination_state?: string;
    start_date?: string;
    end_date?: string;
    month_year?: string;
    trip_rating?: number | null;
    favorite_meal?: string;
    favorite_memory?: string;
    notes?: string;
  }) =>
    request<TripDetailResponse>("/api/trips/scrapbook/log", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  importPriorTrips: (rawText: string) =>
    request<ScrapbookImportResponse>("/api/trips/scrapbook/import", {
      method: "POST",
      body: JSON.stringify({ raw_text: rawText }),
    }),

  addExpense: (
    tripId: number,
    payload: { category: string; label: string; amount_usd: number; is_booked?: boolean; notes?: string }
  ) =>
    request<TripExpenseRecord>(`/api/trips/${tripId}/expenses`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateExpense: (
    tripId: number,
    expenseId: number,
    payload: { is_booked?: boolean; amount_usd?: number; label?: string }
  ) =>
    request<TripExpenseRecord>(`/api/trips/${tripId}/expenses/${expenseId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  deleteExpense: (tripId: number, expenseId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/${tripId}/expenses/${expenseId}`, {
      method: "DELETE",
    }),

  addPacking: (tripId: number, payload: { category: string; item_name: string }) =>
    request<TripPackingRecord>(`/api/trips/${tripId}/packing`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generatePacking: (tripId: number) =>
    request<TripPackingRecord[]>(`/api/trips/${tripId}/packing/generate`, {
      method: "POST",
    }),

  updatePacking: (tripId: number, packingId: number, is_packed: boolean) =>
    request<TripPackingRecord>(`/api/trips/${tripId}/packing/${packingId}`, {
      method: "PATCH",
      body: JSON.stringify({ is_packed }),
    }),

  deletePacking: (tripId: number, packingId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/${tripId}/packing/${packingId}`, {
      method: "DELETE",
    }),

  importBooking: (payload: { file?: File | null; rawText?: string }) => {
    const fd = new FormData();
    if (payload.file) fd.append("file", payload.file);
    if (payload.rawText) fd.append("raw_text", payload.rawText);
    return request<BookingImportResponse>("/api/trips/import/booking", {
      method: "POST",
      body: fd,
      timeoutMs: 120_000,
    });
  },

  listAgentThreads: () => request<TripAgentThreadSummary[]>("/api/trips/agent/threads"),

  getAgentThread: (threadId: number) =>
    request<TripAgentThreadDetailResponse>(`/api/trips/agent/threads/${threadId}`),

  deleteAgentThread: (threadId: number) =>
    request<{ deleted: boolean; id: number }>(`/api/trips/agent/threads/${threadId}`, {
      method: "DELETE",
    }),

  chatWithAgent: (payload: { message: string; thread_id?: number | null; trip_id?: number | null }) =>
    request<TripAgentChatResponse>("/api/trips/agent/chat", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 240_000,
    }),

  createTripFromAgentMessage: (
    messageId: number,
    payload?: { name?: string; start_date?: string; end_date?: string; budget_usd?: number }
  ) =>
    request<TripDetailResponse>(`/api/trips/agent/messages/${messageId}/create-trip`, {
      method: "POST",
      body: JSON.stringify(payload ?? {}),
      timeoutMs: 120_000,
    }),

  getTravelFootprint: () =>
    request<import("./components/TravelFootprintView").TravelFootprintResponse>("/api/trips/footprint"),

  saveManualVisitedPlace: (payload: {
    code: string;
    kind?: "us_state" | "country";
    name?: string;
    visited_year?: number | null;
    notes?: string;
  }) =>
    request<{ code: string; kind: string; name: string }>("/api/trips/footprint/manual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteManualVisitedPlace: (code: string) =>
    request<{ ok: boolean; code: string }>(`/api/trips/footprint/manual/${encodeURIComponent(code)}`, {
      method: "DELETE",
    }),
};
