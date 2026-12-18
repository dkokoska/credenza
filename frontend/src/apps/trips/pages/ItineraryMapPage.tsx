import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Bookmark,
  BookOpen,
  Camera,
  Check,
  CloudRain,
  ExternalLink,
  FolderPlus,
  MapPin,
  Pencil,
  Plus,
  Route,
  Sparkles,
  Sun,
  Ticket,
  Trash2,
} from "lucide-react";
import { tripsApi } from "../api";
import { photoThumbUrl, photosApi } from "../../photos/api";
import type { TripPhotoMatchesResponse } from "../../photos/types";
import { PlaceDetailDrawer } from "../components/PlaceDetailDrawer";
import { TripMap } from "../components/TripMap";
import type {
  PlaceItem,
  SavedPlaceRecord,
  TripDetailResponse,
  TripItemRecord,
  TripOverviewResponse,
  WikivoyageGuideResponse,
} from "../types";

interface Props {
  detail: TripDetailResponse | null;
  overview: TripOverviewResponse | null;
  onRefresh: () => Promise<void>;
  onOpenSports: () => void;
  onOpenExplore: () => void;
}

const CAT_BADGE: Record<string, string> = {
  sports: "bg-emerald-500/15 border-emerald-500/40 text-emerald-200",
  museum: "bg-violet-500/15 border-violet-500/40 text-violet-200",
  dining: "bg-amber-500/15 border-amber-500/40 text-amber-200",
  hotel: "bg-sky-500/15 border-sky-500/40 text-sky-200",
  flight: "bg-fuchsia-500/15 border-fuchsia-500/40 text-fuchsia-200",
  attraction: "bg-cyan-500/15 border-cyan-500/40 text-cyan-200",
  event: "bg-rose-500/15 border-rose-500/40 text-rose-200",
};

function calcDayCount(start: string, end: string): number {
  const s = new Date(start + "T00:00:00");
  const e = new Date(end + "T00:00:00");
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return 3;
  return Math.max(1, Math.min(14, Math.round((e.getTime() - s.getTime()) / 86400000) + 1));
}

function buildQuickReviewLinks(it: TripItemRecord, city: string, state: string): Record<string, string> {
  const name = (it.venue_name || it.title || "").trim();
  const loc = [city, state].filter(Boolean).join(", ");
  const fullQ = encodeURIComponent([name, loc].filter(Boolean).join(" "));
  const nameQ = encodeURIComponent(name || loc);
  const locQ = encodeURIComponent(loc);
  const links: Record<string, string> = {
    google_maps: `https://www.google.com/maps/search/?api=1&query=${fullQ}`,
    yelp: `https://www.yelp.com/search?find_desc=${nameQ}&find_loc=${locQ}`,
    tripadvisor: `https://www.tripadvisor.com/Search?q=${fullQ}`,
  };
  if (it.category === "dining") {
    links.opentable = `https://www.opentable.com/s?term=${fullQ}`;
  }
  return links;
}

export const ItineraryMapPage: React.FC<Props> = ({
  detail,
  overview,
  onRefresh,
  onOpenSports,
  onOpenExplore,
}) => {
  const [selectedDay, setSelectedDay] = useState<number>(1);
  const [optimizing, setOptimizing] = useState(false);
  const [optMsg, setOptMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  // Add Stop inline form
  const [showAdd, setShowAdd] = useState(false);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("attraction");
  const [startTime, setStartTime] = useState("");
  const [venueName, setVenueName] = useState("");
  const [costUsd, setCostUsd] = useState("");
  const [notes, setNotes] = useState("");
  const [adding, setAdding] = useState(false);

  // Inline Edit Stop state
  const [editingStopId, setEditingStopId] = useState<number | null>(null);
  const [editStopTitle, setEditStopTitle] = useState("");
  const [editStopTime, setEditStopTime] = useState("");
  const [editStopVenue, setEditStopVenue] = useState("");
  const [editStopCost, setEditStopCost] = useState("0");
  const [editStopStatus, setEditStopStatus] = useState("planned");
  const [editStopConf, setEditStopConf] = useState("");
  const [editStopNotes, setEditStopNotes] = useState("");
  const [savingStop, setSavingStop] = useState(false);

  // Reviews Drawer for Stops
  const [drawerPlace, setDrawerPlace] = useState<PlaceItem | null>(null);

  // Bucket List Quick-Drop
  const [savedPlaces, setSavedPlaces] = useState<SavedPlaceRecord[]>([]);
  const [showAllSaved, setShowAllSaved] = useState(false);
  const [bucketOpen, setBucketOpen] = useState(true);

  // Wikivoyage Destination Guide
  const [guide, setGuide] = useState<WikivoyageGuideResponse | null>(null);
  const [activeGuideSec, setActiveGuideSec] = useState(0);

  // Darkroom Scrapbook
  const [tripPhotos, setTripPhotos] = useState<TripPhotoMatchesResponse | null>(null);
  const [savingAlbum, setSavingAlbum] = useState(false);
  const [albumMsg, setAlbumMsg] = useState<string | null>(null);

  const trip = detail?.trip ?? null;

  const loadBucket = useCallback(() => {
    tripsApi
      .getBucket()
      .then((res) => setSavedPlaces(res.places || []))
      .catch(() => setSavedPlaces([]));
  }, []);

  useEffect(() => {
    loadBucket();
  }, [loadBucket]);

  useEffect(() => {
    setAlbumMsg(null);
    if (!trip?.id) {
      setTripPhotos(null);
      return;
    }
    let cancelled = false;
    photosApi
      .getTripMatches(trip.id)
      .then((res) => {
        if (!cancelled) setTripPhotos(res);
      })
      .catch(() => {
        if (!cancelled) setTripPhotos(null);
      });
    return () => {
      cancelled = true;
    };
  }, [trip?.id]);

  useEffect(() => {
    if (!trip?.destination_city) {
      setGuide(null);
      return;
    }
    let cancelled = false;
    setActiveGuideSec(0);
    tripsApi
      .getDestinationGuide(trip.destination_city, trip.destination_state || "")
      .then((res) => {
        if (!cancelled) setGuide(res);
      })
      .catch(() => {
        if (!cancelled) setGuide(null);
      });
    return () => {
      cancelled = true;
    };
  }, [trip?.destination_city, trip?.destination_state]);

  const numDays = useMemo(() => {
    if (!trip) return 3;
    const byDates = calcDayCount(trip.start_date, trip.end_date);
    const maxItemDay = detail?.items.reduce((m, it) => Math.max(m, it.day_number), 1) ?? 1;
    return Math.max(byDates, maxItemDay);
  }, [trip, detail?.items]);

  const dayList = useMemo(() => Array.from({ length: numDays }, (_, i) => i + 1), [numDays]);

  const activeDayItems = useMemo(() => {
    if (!detail) return [];
    return detail.items.filter((it) => it.day_number === selectedDay);
  }, [detail, selectedDay]);

  const matchingBucketPlaces = useMemo(() => {
    if (!trip) return [];
    const destLow = trip.destination_city.trim().toLowerCase();
    const cityMatches = savedPlaces.filter(
      (p) => p.destination_city.trim().toLowerCase() === destLow || p.address.toLowerCase().includes(destLow)
    );
    return showAllSaved ? savedPlaces : cityMatches;
  }, [savedPlaces, trip, showAllSaved]);

  const dayRoute = overview?.day_routes?.[String(selectedDay)] ?? null;
  const dayWx = overview?.weather?.days?.[selectedDay - 1] ?? null;

  if (!trip || !detail) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
        Create or select a trip above — or draft one from Discover — to view your itinerary &amp; interactive route map.
      </div>
    );
  }

  const handleOptimizeDay = async () => {
    setOptimizing(true);
    setErr(null);
    setOptMsg(null);
    try {
      const res = await tripsApi.optimizeDay(trip.id, selectedDay);
      setOptMsg(
        res.miles_saved > 0.05
          ? `Reordered Day ${selectedDay} stops — saved ${res.miles_saved} mi of backtracking (${res.optimized_miles} mi total).`
          : `Day ${selectedDay} is already in optimal order.`
      );
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Route optimization failed");
    } finally {
      setOptimizing(false);
    }
  };

  const handleAddStop = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setAdding(true);
    setErr(null);
    try {
      await tripsApi.addItem(trip.id, {
        day_number: selectedDay,
        category,
        title: title.trim(),
        start_time: startTime.trim(),
        venue_name: venueName.trim(),
        cost_usd: Number(costUsd) || 0,
        notes: notes.trim(),
      });
      setTitle("");
      setStartTime("");
      setVenueName("");
      setCostUsd("");
      setNotes("");
      setShowAdd(false);
      await onRefresh();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not add stop");
    } finally {
      setAdding(false);
    }
  };

  const beginEditStop = (it: TripItemRecord) => {
    if (editingStopId === it.id) {
      setEditingStopId(null);
      return;
    }
    setEditingStopId(it.id);
    setEditStopTitle(it.title);
    setEditStopTime(it.start_time || "");
    setEditStopVenue(it.venue_name || "");
    setEditStopCost(String(it.cost_usd || 0));
    setEditStopStatus(it.booking_status || "planned");
    setEditStopConf(it.confirmation_code || "");
    setEditStopNotes(it.notes || "");
  };

  const handleSaveStopEdit = async (e: React.FormEvent, itemId: number) => {
    e.preventDefault();
    if (savingStop) return;
    setSavingStop(true);
    setErr(null);
    try {
      await tripsApi.updateItem(trip.id, itemId, {
        title: editStopTitle.trim() || "Stop",
        start_time: editStopTime.trim(),
        venue_name: editStopVenue.trim(),
        cost_usd: Math.max(0, Number(editStopCost) || 0),
        booking_status: editStopStatus,
        confirmation_code: editStopConf.trim(),
        notes: editStopNotes.trim(),
      });
      setEditingStopId(null);
      await onRefresh();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not save stop edits");
    } finally {
      setSavingStop(false);
    }
  };

  const handleToggleBooked = async (it: TripItemRecord) => {
    try {
      await tripsApi.updateItem(trip.id, it.id, {
        booking_status: it.booking_status === "booked" ? "planned" : "booked",
      });
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not toggle status");
    }
  };

  const handleReorderStop = async (idx: number, delta: -1 | 1) => {
    const swapIdx = idx + delta;
    if (swapIdx < 0 || swapIdx >= activeDayItems.length) return;
    const reordered = [...activeDayItems];
    const [moved] = reordered.splice(idx, 1);
    reordered.splice(swapIdx, 0, moved);
    try {
      await Promise.all(
        reordered.map((item, pos) =>
          tripsApi.updateItem(trip.id, item.id, { sort_order: pos })
        )
      );
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not reorder stops");
    }
  };

  const handleMoveDay = async (itemId: number, newDay: number) => {
    try {
      await tripsApi.updateItem(trip.id, itemId, { day_number: newDay });
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not move stop");
    }
  };

  const handleDeleteStop = async (itemId: number) => {
    try {
      await tripsApi.deleteItem(trip.id, itemId);
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not delete stop");
    }
  };

  const handleDropSavedPlace = async (sp: SavedPlaceRecord) => {
    const cat = sp.category.toLowerCase();
    const mapped = cat.includes("museum")
      ? "museum"
      : cat.includes("hotel")
      ? "hotel"
      : cat.includes("dining") || cat.includes("restaurant") || cat.includes("food") || cat.includes("coffee") || cat.includes("bar")
      ? "dining"
      : "attraction";
    try {
      await tripsApi.addItem(trip.id, {
        day_number: selectedDay,
        category: mapped,
        title: sp.name,
        venue_name: sp.name,
        address: sp.address || `${sp.destination_city}, ${sp.destination_state}`.trim(),
        lat: sp.lat ?? undefined,
        lon: sp.lon ?? undefined,
        external_url: sp.maps_url || sp.website,
        notes: [sp.rating ? `Rated ${sp.rating}★` : "", sp.price_tier || "", "From Bucket List"].filter(Boolean).join(" · "),
      });
      await onRefresh();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not drop Bucket List spot");
    }
  };

  const openStopReviews = (it: TripItemRecord) => {
    const qLinks = buildQuickReviewLinks(it, trip.destination_city, trip.destination_state);
    setDrawerPlace({
      place_id: `osm-stop-${it.id}`,
      source: "Itinerary Stop",
      name: it.venue_name || it.title,
      category: it.category,
      address: it.address || `${trip.destination_city}, ${trip.destination_state}`,
      lat: it.lat ?? trip.dest_lat,
      lon: it.lon ?? trip.dest_lon,
      rating: null,
      review_count: null,
      price_tier: "",
      hours_summary: it.start_time || "",
      summary: it.notes || "",
      website: it.external_url || "",
      maps_url: qLinks.google_maps || "",
      photo_ref: "",
      attributes: [],
      review_links: qLinks,
    });
  };

  return (
    <div className="space-y-4">
      {/* Weather & Quick Action Strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100">
              {trip.name} — {trip.destination_city}, {trip.destination_state}
            </h2>
            <div className="text-[11px] text-slate-400">
              {trip.start_date} to {trip.end_date} · {detail.items.length} stops · Budget ${trip.budget_usd.toFixed(0)} (${trip.total_expenses_usd.toFixed(0)} tracked)
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onOpenSports}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
            >
              <Ticket className="w-3.5 h-3.5" />
              Find Ballgames &amp; Shows
            </button>
            <button
              type="button"
              onClick={onOpenExplore}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold"
            >
              <MapPin className="w-3.5 h-3.5" />
              Discover Dining &amp; Spots
            </button>
          </div>
        </div>

        {/* Daily Weather Strip */}
        {overview?.weather?.days && overview.weather.days.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-slate-800/80">
            <span className="text-[10.5px] text-slate-400 font-medium">
              {overview.weather.is_historical_estimate ? "Seasonal Climate Avg:" : "Live Forecast:"}
            </span>
            {overview.weather.days.map((d, idx) => {
              const rainy = (d.precip_prob_pct ?? 0) >= 45;
              return (
                <button
                  key={d.date}
                  type="button"
                  onClick={() => setSelectedDay(idx + 1)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] transition ${
                    selectedDay === idx + 1
                      ? "bg-sky-500/20 border-sky-400 text-sky-100"
                      : "bg-slate-900 border-slate-800 text-slate-300"
                  }`}
                >
                  {rainy ? (
                    <CloudRain className="w-3.5 h-3.5 text-cyan-300" />
                  ) : (
                    <Sun className="w-3.5 h-3.5 text-amber-300" />
                  )}
                  <span className="font-semibold">Day {idx + 1}</span>
                  <span className="tabular-nums">
                    {d.temp_max_f ?? "—"}° / {d.temp_min_f ?? "—"}°F
                  </span>
                  <span className="text-[10px] text-slate-400">{d.precip_prob_pct}%</span>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Bucket List Quick-Drop Strip */}
      {savedPlaces.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 text-xs space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setBucketOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 font-semibold text-amber-200"
            >
              <Bookmark className="w-3.5 h-3.5" />
              Bucket List Quick-Drop ({matchingBucketPlaces.length} matching {trip.destination_city})
            </button>
            <div className="flex items-center gap-2 text-[11px]">
              <button
                type="button"
                onClick={() => setShowAllSaved((v) => !v)}
                className="text-sky-300 hover:underline"
              >
                {showAllSaved ? `Only ${trip.destination_city}` : `Show all ${savedPlaces.length} saved`}
              </button>
            </div>
          </div>
          {bucketOpen && matchingBucketPlaces.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {matchingBucketPlaces.slice(0, 12).map((sp) => (
                <button
                  key={sp.id}
                  type="button"
                  onClick={() => void handleDropSavedPlace(sp)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                  title={`Add ${sp.name} to Day ${selectedDay}`}
                >
                  <Plus className="w-3 h-3 text-sky-400" />
                  <span>{sp.name}</span>
                  <span className="text-[10px] text-slate-400">{sp.destination_city}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Main Split View: Day Timeline (Left) + Leaflet Route Map (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          {/* Day Tabs & Optimize Button */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="w-full sm:w-auto flex flex-nowrap sm:flex-wrap gap-1 overflow-x-auto no-scrollbar pb-0.5">
              {dayList.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setSelectedDay(d)}
                  className={`shrink-0 px-3 py-1.5 sm:py-1 rounded-lg border font-semibold transition touch-manipulation ${
                    selectedDay === d
                      ? "bg-sky-500/20 border-sky-400 text-sky-200"
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Day {d} ({detail.items.filter((i) => i.day_number === d).length})
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={optimizing || activeDayItems.length < 3}
                onClick={() => void handleOptimizeDay()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold disabled:opacity-40"
              >
                <Route className="w-3.5 h-3.5" />
                {optimizing ? "Optimizing..." : "Optimize Route"}
              </button>
              <button
                type="button"
                onClick={() => setShowAdd((v) => !v)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Stop
              </button>
            </div>
          </div>

          {dayWx && (
            <div className="text-[11px] text-slate-400 bg-slate-900/60 border border-slate-800 rounded-lg px-3 py-1.5 flex flex-wrap items-center justify-between gap-2">
              <span>
                {dayWx.date} · <strong className="text-slate-200">{dayWx.condition}</strong> ({dayWx.temp_max_f}°/{dayWx.temp_min_f}°F, {dayWx.precip_prob_pct}% precip)
              </span>
              {dayRoute && dayRoute.distance_miles > 0 && (
                <span className="text-cyan-300 font-medium tabular-nums">
                  {dayRoute.distance_miles} mi · {dayRoute.duration_min} min transit ({dayRoute.source})
                </span>
              )}
            </div>
          )}

          {optMsg && <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-300">{optMsg}</div>}
          {err && <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{err}</div>}

          {showAdd && (
            <form onSubmit={handleAddStop} className="bg-slate-900/90 border border-slate-700 rounded-xl p-3 space-y-2">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Stop title (e.g. Fenway Park Tour)"
                  className="sm:col-span-2 px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                />
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="px-2 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="attraction">Attraction</option>
                  <option value="sports">Sports / Ballpark</option>
                  <option value="museum">Museum</option>
                  <option value="dining">Dining / Food</option>
                  <option value="hotel">Hotel</option>
                  <option value="flight">Flight</option>
                  <option value="event">Concert / Show</option>
                </select>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                <input
                  type="text"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  placeholder="Time (e.g. 13:30)"
                  className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="text"
                  value={venueName}
                  onChange={(e) => setVenueName(e.target.value)}
                  placeholder="Venue name (for map pin)"
                  className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="number"
                  min={0}
                  value={costUsd}
                  onChange={(e) => setCostUsd(e.target.value)}
                  placeholder="Est. Cost $"
                  className="px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
                />
              </div>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Notes, transit tip, or confirmation code..."
                className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowAdd(false)}
                  className="px-3 py-1 rounded bg-slate-800 text-slate-300"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={adding}
                  className="px-3 py-1 rounded bg-emerald-500 text-slate-950 font-semibold"
                >
                  {adding ? "Adding..." : `Add to Day ${selectedDay}`}
                </button>
              </div>
            </form>
          )}

          {activeDayItems.length === 0 ? (
            <div className="py-10 text-center text-slate-400 bg-slate-900/40 border border-slate-800 rounded-xl space-y-2">
              <Sparkles className="w-5 h-5 text-sky-400 mx-auto" />
              <div>No stops planned for Day {selectedDay} yet.</div>
              <div className="text-[11px] text-slate-500">
                Add a ballgame from Sports &amp; Events, pick spots in Discover Dining &amp; Spots, or ask the Travel Agent!
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              {activeDayItems.map((it, idx) => {
                const leg = dayRoute?.legs?.[idx] ?? null;
                const isEditing = editingStopId === it.id;
                const canReview = ["dining", "museum", "attraction", "hotel", "event"].includes(it.category);
                return (
                  <React.Fragment key={it.id}>
                    <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3 space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-start gap-2.5 min-w-0">
                          <span className="w-6 h-6 rounded-full bg-sky-500/20 border border-sky-400/50 text-sky-200 font-bold flex items-center justify-center shrink-0 mt-0.5">
                            {idx + 1}
                          </span>
                          <div className="min-w-0 space-y-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold uppercase ${
                                  CAT_BADGE[it.category] ?? CAT_BADGE.attraction
                                }`}
                              >
                                {it.category}
                              </span>
                              <button
                                type="button"
                                onClick={() => void handleToggleBooked(it)}
                                className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold inline-flex items-center gap-0.5 ${
                                  it.booking_status === "booked"
                                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                                    : "bg-slate-950 border-slate-700 text-slate-400 hover:text-slate-200"
                                }`}
                                title="Toggle planned / booked status"
                              >
                                {it.booking_status === "booked" && <Check className="w-2.5 h-2.5" />}
                                {it.booking_status === "booked" ? "Booked" : "Planned"}
                              </button>
                              {it.start_time && (
                                <span className="font-mono text-[10.5px] text-cyan-300">{it.start_time}</span>
                              )}
                              {it.confirmation_code && (
                                <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-200">
                                  Conf: {it.confirmation_code}
                                </span>
                              )}
                              {it.cost_usd > 0 && (
                                <span className="text-[10.5px] text-amber-300 font-semibold tabular-nums">
                                  ${it.cost_usd.toFixed(0)}
                                </span>
                              )}
                            </div>
                            <div className="font-semibold text-slate-100 text-[13px]">{it.title}</div>
                            {(it.venue_name || it.address) && (
                              <div className="text-[11px] text-slate-400">
                                {it.venue_name}
                                {it.venue_name && it.address ? " · " : ""}
                                {it.address}
                              </div>
                            )}
                            {it.notes && <div className="text-[11px] text-slate-300">{it.notes}</div>}
                          </div>
                        </div>

                        <div className="flex items-center gap-1 shrink-0">
                          {canReview && (
                            <button
                              type="button"
                              onClick={() => openStopReviews(it)}
                              className="px-2 py-1 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 text-[10px] font-semibold"
                              title="Open Yelp / TripAdvisor / Google Reviews verdict"
                            >
                              Reviews
                            </button>
                          )}
                          <button
                            type="button"
                            disabled={idx === 0}
                            onClick={() => void handleReorderStop(idx, -1)}
                            className="p-1 rounded bg-slate-950 border border-slate-800 text-slate-400 hover:text-slate-200 disabled:opacity-30"
                            title="Move up"
                          >
                            <ArrowUp className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            disabled={idx === activeDayItems.length - 1}
                            onClick={() => void handleReorderStop(idx, 1)}
                            className="p-1 rounded bg-slate-950 border border-slate-800 text-slate-400 hover:text-slate-200 disabled:opacity-30"
                            title="Move down"
                          >
                            <ArrowDown className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => beginEditStop(it)}
                            className={`p-1 rounded border ${
                              isEditing
                                ? "bg-sky-500/20 border-sky-400 text-sky-200"
                                : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                            }`}
                            title="Edit stop"
                          >
                            <Pencil className="w-3 h-3" />
                          </button>
                          <select
                            value={it.day_number}
                            onChange={(e) => void handleMoveDay(it.id, Number(e.target.value))}
                            className="px-1.5 py-1 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300"
                            title="Move to day"
                          >
                            {dayList.map((d) => (
                              <option key={d} value={d}>
                                D{d}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            onClick={() => void handleDeleteStop(it.id)}
                            className="p-1 rounded bg-slate-950 hover:bg-rose-500/20 border border-slate-800 text-slate-500 hover:text-rose-300"
                            title="Remove stop"
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        </div>
                      </div>

                      {isEditing && (
                        <form
                          onSubmit={(e) => void handleSaveStopEdit(e, it.id)}
                          className="pt-2 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-6 gap-2 text-[11px]"
                        >
                          <input
                            type="text"
                            required
                            value={editStopTitle}
                            onChange={(e) => setEditStopTitle(e.target.value)}
                            placeholder="Title"
                            className="sm:col-span-3 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <input
                            type="text"
                            value={editStopTime}
                            onChange={(e) => setEditStopTime(e.target.value)}
                            placeholder="HH:MM"
                            className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <input
                            type="number"
                            min={0}
                            value={editStopCost}
                            onChange={(e) => setEditStopCost(e.target.value)}
                            placeholder="Cost $"
                            className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <select
                            value={editStopStatus}
                            onChange={(e) => setEditStopStatus(e.target.value)}
                            className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          >
                            <option value="planned">Planned</option>
                            <option value="booked">Booked</option>
                          </select>
                          <input
                            type="text"
                            value={editStopVenue}
                            onChange={(e) => setEditStopVenue(e.target.value)}
                            placeholder="Venue"
                            className="sm:col-span-2 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <input
                            type="text"
                            value={editStopConf}
                            onChange={(e) => setEditStopConf(e.target.value)}
                            placeholder="Confirmation #"
                            className="sm:col-span-2 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <input
                            type="text"
                            value={editStopNotes}
                            onChange={(e) => setEditStopNotes(e.target.value)}
                            placeholder="Notes"
                            className="sm:col-span-4 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-100"
                          />
                          <div className="sm:col-span-2 flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => setEditingStopId(null)}
                              className="px-2.5 py-1 rounded bg-slate-800 text-slate-300"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={savingStop}
                              className="px-2.5 py-1 rounded bg-emerald-500 text-slate-950 font-semibold"
                            >
                              {savingStop ? "Saving..." : "Save"}
                            </button>
                          </div>
                        </form>
                      )}
                    </div>
                    {leg && idx < activeDayItems.length - 1 && (
                      <div className="pl-8 text-[10px] text-slate-500 flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-sky-500/60" />
                        <span>
                          Next stop: {leg.distance_miles} mi (~{leg.duration_min} min drive)
                        </span>
                      </div>
                    )}
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>

        {/* Right Column: Interactive Leaflet Map, Wikivoyage Guide & Scrapbook */}
        <div className="lg:col-span-6 space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2 relative isolate z-0">
            <div className="flex items-center justify-between text-xs px-1">
              <span className="font-semibold text-slate-200">
                Day {selectedDay} Interactive Route Map
              </span>
              <span className="text-[10.5px] text-slate-400">
                Click pins for venue info · OpenStreetMap + OSRM
              </span>
            </div>
            <TripMap
              centerLat={trip.dest_lat}
              centerLon={trip.dest_lon}
              items={activeDayItems}
              routeGeometry={dayRoute?.geometry ?? null}
              height={430}
            />
          </div>

          {(guide || overview?.city_guide?.extract || (overview?.weather?.packing_hints?.length ?? 0) > 0) && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
              {guide && guide.sections.length > 0 ? (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-200 inline-flex items-center gap-1.5">
                      <BookOpen className="w-3.5 h-3.5 text-cyan-400" />
                      {guide.title} ({guide.source})
                    </span>
                    {guide.url && (
                      <a href={guide.url} target="_blank" rel="noreferrer" className="text-[11px] text-sky-300 hover:underline inline-flex items-center gap-1">
                        Full Guide <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {guide.sections.map((sec, idx) => (
                      <button
                        key={sec.heading}
                        type="button"
                        onClick={() => setActiveGuideSec(idx)}
                        className={`px-2 py-0.5 rounded border text-[10.5px] font-medium transition ${
                          activeGuideSec === idx
                            ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                            : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {sec.heading}
                      </button>
                    ))}
                  </div>
                  {guide.sections[activeGuideSec] && (
                    <p className="text-[11.5px] text-slate-300 leading-relaxed whitespace-pre-line max-h-44 overflow-y-auto">
                      {guide.sections[activeGuideSec].content}
                    </p>
                  )}
                </div>
              ) : overview?.city_guide?.extract ? (
                <div>
                  <div className="font-semibold text-slate-200 mb-1">
                    Destination Brief: {overview.city_guide.title}
                  </div>
                  <p className="text-[11.5px] text-slate-400 leading-relaxed">
                    {overview.city_guide.extract}
                  </p>
                </div>
              ) : null}

              {overview?.weather?.packing_hints && overview.weather.packing_hints.length > 0 && (
                <div className="pt-2 border-t border-slate-800/80 space-y-1">
                  <div className="text-[10.5px] font-semibold uppercase tracking-wider text-amber-300">
                    Weather Advisories
                  </div>
                  {overview.weather.packing_hints.map((h, i) => (
                    <div key={i} className="text-[11px] text-slate-300">
                      • {h}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Darkroom Trip Photo Scrapbook */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-slate-200">
                <Camera className="w-4 h-4 text-indigo-400" />
                <span>Darkroom Trip Scrapbook</span>
                {tripPhotos && (
                  <span className="text-[11px] font-normal text-slate-400">
                    ({tripPhotos.total_matches} matched photo{tripPhotos.total_matches === 1 ? "" : "s"})
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {tripPhotos && tripPhotos.total_matches > 0 && (
                  <button
                    type="button"
                    disabled={savingAlbum}
                    onClick={async () => {
                      if (!trip) return;
                      setSavingAlbum(true);
                      setAlbumMsg(null);
                      try {
                        const res = await photosApi.createTripAlbum(trip.id);
                        setAlbumMsg(`Saved album "${res.name}" (${res.matched} photos)`);
                      } catch (e: unknown) {
                        setAlbumMsg(e instanceof Error ? e.message : "Failed to save album");
                      } finally {
                        setSavingAlbum(false);
                      }
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-indigo-500/20 border border-indigo-500/40 text-indigo-200 hover:bg-indigo-500/30 disabled:opacity-50"
                  >
                    <FolderPlus className="w-3.5 h-3.5" />
                    {savingAlbum ? "Saving..." : "Save Trip Album"}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    window.location.hash = "#/photos/timeline";
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-slate-200 hover:bg-slate-700"
                >
                  <ExternalLink className="w-3.5 h-3.5" /> Open Darkroom
                </button>
              </div>
            </div>

            {albumMsg && (
              <div className="text-[11px] text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 rounded-md px-2.5 py-1.5">
                {albumMsg}
              </div>
            )}

            {tripPhotos && tripPhotos.items.length > 0 ? (
              <div className="grid grid-cols-6 gap-1.5">
                {tripPhotos.items.slice(0, 12).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      window.location.hash = "#/photos/timeline";
                    }}
                    title={`${item.filename}${item.location_label ? ` — ${item.location_label}` : ""}`}
                    className="aspect-square rounded-md overflow-hidden border border-slate-800 hover:border-indigo-400 bg-slate-900"
                  >
                    <img
                      src={photoThumbUrl(item.id, "sm", item.thumb_version || 1)}
                      alt={item.filename}
                      className="w-full h-full object-cover"
                      loading="lazy"
                    />
                  </button>
                ))}
              </div>
            ) : (
              <div className="text-[11px] text-slate-400">
                No photos matched {trip.destination_city || trip.name} ({trip.start_date || "dates unset"} to{" "}
                {trip.end_date || "unset"}) yet. Upload or import trip photos in Darkroom to populate this scrapbook.
              </div>
            )}
          </div>
        </div>
      </div>

      <PlaceDetailDrawer
        place={drawerPlace}
        city={trip.destination_city}
        stateCode={trip.destination_state}
        targetDay={selectedDay}
        hasActiveTrip={false}
        isBookmarked={false}
        onClose={() => setDrawerPlace(null)}
        onAddToTrip={() => {}}
        onToggleBookmark={() => {}}
      />
    </div>
  );
};
