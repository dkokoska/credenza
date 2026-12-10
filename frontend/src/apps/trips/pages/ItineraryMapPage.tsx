import React, { useEffect, useMemo, useState } from "react";
import {
  Camera,
  CloudRain,
  ExternalLink,
  FolderPlus,
  MapPin,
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
import { TripMap } from "../components/TripMap";
import type { TripDetailResponse, TripOverviewResponse } from "../types";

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

  const [tripPhotos, setTripPhotos] = useState<TripPhotoMatchesResponse | null>(null);
  const [savingAlbum, setSavingAlbum] = useState(false);
  const [albumMsg, setAlbumMsg] = useState<string | null>(null);

  const trip = detail?.trip ?? null;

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

  const dayRoute = overview?.day_routes?.[String(selectedDay)] ?? null;
  const dayWx = overview?.weather?.days?.[selectedDay - 1] ?? null;

  if (!trip || !detail) {
    return (
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-sm text-slate-400">
        Create or select a trip above to view your itinerary &amp; interactive route map.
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
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-violet-200 font-semibold"
            >
              <MapPin className="w-3.5 h-3.5" />
              Explore Museums &amp; Food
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

      {/* Main Split View: Day Timeline (Left) + Leaflet Route Map (Right) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
          {/* Day Tabs & Optimize Button */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1">
              {dayList.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setSelectedDay(d)}
                  className={`px-3 py-1 rounded-lg border font-semibold transition ${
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
                Add a ballgame from Sports &amp; Events, pick museums in Explore, or ask the Travel Agent!
              </div>
            </div>
          ) : (
            <div className="space-y-2.5">
              {activeDayItems.map((it, idx) => {
                const leg = dayRoute?.legs?.[idx] ?? null;
                return (
                  <React.Fragment key={it.id}>
                    <div className="bg-slate-900/75 border border-slate-800 rounded-xl p-3 flex items-start justify-between gap-2">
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
                          className="p-1.5 rounded bg-slate-950 hover:bg-rose-500/20 border border-slate-800 text-slate-500 hover:text-rose-300"
                          title="Remove stop"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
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

        {/* Right Column: Interactive Leaflet Map & City Brief */}
        <div className="lg:col-span-6 space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2">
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

          {(overview?.city_guide?.extract || (overview?.weather?.packing_hints?.length ?? 0) > 0) && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5 text-xs">
              {overview?.city_guide?.extract && (
                <div>
                  <div className="font-semibold text-slate-200 mb-1">
                    Destination Brief: {overview.city_guide.title}
                  </div>
                  <p className="text-[11.5px] text-slate-400 leading-relaxed">
                    {overview.city_guide.extract}
                  </p>
                </div>
              )}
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
    </div>
  );
};
