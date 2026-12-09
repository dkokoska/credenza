import { request } from "../../core/http";
import type {
  BookingImportResponse,
  EventsSearchResponse,
  OptimizeDayResponse,
  PlacesSearchResponse,
  TripAgentChatResponse,
  TripAgentThreadDetailResponse,
  TripAgentThreadSummary,
  TripDetailResponse,
  TripExpenseRecord,
  TripItemRecord,
  TripOverviewResponse,
  TripPackingRecord,
  TripStatusResponse,
  TripSummaryRecord,
} from "./types";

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
};
