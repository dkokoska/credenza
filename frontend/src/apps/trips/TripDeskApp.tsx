import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Calendar,
  Car,
  ExternalLink,
  Plane,
  Plus,
  Printer,
  Trash2,
} from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { sitroomApi } from "../sitroom/api";
import type { TravelAdvisoryResponse } from "../sitroom/types";
import { tripsApi } from "./api";
import { openPrintableTripBinder } from "./tripPrint";
import { ExplorePlacesPage } from "./pages/ExplorePlacesPage";
import { ItineraryMapPage } from "./pages/ItineraryMapPage";
import { LogisticsBudgetPage } from "./pages/LogisticsBudgetPage";
import { SportsEventsPage } from "./pages/SportsEventsPage";
import { TravelAgentPage } from "./pages/TravelAgentPage";
import type {
  TripDetailResponse,
  TripOverviewResponse,
  TripStatusResponse,
  TripSummaryRecord,
} from "./types";

export const TripDeskApp: React.FC<AppShellProps> = ({ activeTab, onNavigateHash }) => {
  const [status, setStatus] = useState<TripStatusResponse | null>(null);
  const [trips, setTrips] = useState<TripSummaryRecord[]>([]);
  const [activeTripId, setActiveTripId] = useState<number | null>(null);
  const [detail, setDetail] = useState<TripDetailResponse | null>(null);
  const [overview, setOverview] = useState<TripOverviewResponse | null>(null);
  const [travelAdvisory, setTravelAdvisory] = useState<TravelAdvisoryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  // Create Trip modal
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newCity, setNewCity] = useState("Boston");
  const [newState, setNewState] = useState("MA");
  const [newHomeCity, setNewHomeCity] = useState("");
  const [newHomeAirport, setNewHomeAirport] = useState("");
  const [newStart, setNewStart] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 14);
    return d.toISOString().slice(0, 10);
  });
  const [newEnd, setNewEnd] = useState(() => {
    const d = new Date();
    d.setDate(d.getDate() + 17);
    return d.toISOString().slice(0, 10);
  });
  const [newBudget, setNewBudget] = useState(1800);
  const [creating, setCreating] = useState(false);

  const loadTrips = useCallback(async (selectId?: number) => {
    setLoading(true);
    setErr(null);
    try {
      const [st, list] = await Promise.all([tripsApi.getStatus(), tripsApi.listTrips()]);
      setStatus(st);
      setTrips(list);
      setNewHomeCity((prev) => prev || st.home_city || "");
      setNewHomeAirport((prev) => prev || st.home_airport || "");
      const targetId = selectId ?? (activeTripId && list.some((t) => t.id === activeTripId) ? activeTripId : list[0]?.id ?? null);
      setActiveTripId(targetId);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load trips");
    } finally {
      setLoading(false);
    }
  }, [activeTripId]);

  const refreshActiveTrip = useCallback(async () => {
    if (activeTripId == null) {
      setDetail(null);
      setOverview(null);
      return;
    }
    try {
      const [d, ov] = await Promise.all([
        tripsApi.getTrip(activeTripId),
        tripsApi.getOverview(activeTripId),
      ]);
      setDetail(d);
      setOverview(ov);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not load trip details");
    }
  }, [activeTripId]);

  useEffect(() => {
    void loadTrips();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    void refreshActiveTrip();
  }, [refreshActiveTrip]);

  const handleCreateTrip = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setErr(null);
    try {
      const created = await tripsApi.createTrip({
        name: newName.trim() || `${newCity} Getaway`,
        destination_city: newCity.trim(),
        destination_state: newState.trim(),
        home_city: newHomeCity.trim(),
        home_airport: newHomeAirport.trim().toUpperCase(),
        start_date: newStart,
        end_date: newEnd,
        budget_usd: newBudget,
      });
      setShowCreate(false);
      setNewName("");
      await loadTrips(created.trip.id);
      setDetail(created);
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not create trip");
    } finally {
      setCreating(false);
    }
  };

  const handleDeleteTrip = async () => {
    if (!detail) return;
    try {
      await tripsApi.deleteTrip(detail.trip.id);
      setActiveTripId(null);
      await loadTrips();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not delete trip");
    }
  };

  const activeTrip = detail?.trip ?? null;

  useEffect(() => {
    if (!activeTrip) {
      setTravelAdvisory(null);
      return;
    }
    const dest = [activeTrip.destination_city, activeTrip.destination_state].filter(Boolean).join(", ");
    if (!dest) {
      setTravelAdvisory(null);
      return;
    }
    let active = true;
    sitroomApi
      .getTravelAdvisory(dest)
      .then((res) => {
        if (active) setTravelAdvisory(res?.matched ? res : null);
      })
      .catch(() => {
        if (active) setTravelAdvisory(null);
      });
    return () => {
      active = false;
    };
  }, [activeTrip?.id, activeTrip?.destination_city, activeTrip?.destination_state]);

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-5">
      {/* Top Trip Switcher & Quick Links Banner */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-3 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="font-semibold text-sky-300 inline-flex items-center gap-1.5">
              <Plane className="w-4 h-4" />
              Wayfinder U.S. Planner
            </span>

            {trips.length > 0 && (
              <select
                value={activeTripId ?? ""}
                onChange={(e) => setActiveTripId(Number(e.target.value))}
                className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-semibold"
              >
                {trips.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.destination_city}, {t.destination_state})
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              New Trip
            </button>
          </div>

          {activeTrip && (
            <div className="flex flex-wrap items-center gap-2">
              {travelAdvisory &&
                ((travelAdvisory.advisory_level ?? 0) >= 2 || travelAdvisory.gdacs_alerts.length > 0) && (
                  <button
                    type="button"
                    onClick={() =>
                      onNavigateHash(
                        `#/sitroom/theaters?theater=${encodeURIComponent(travelAdvisory.theater_id || "global")}`
                      )
                    }
                    title={
                      travelAdvisory.advisory_title ||
                      travelAdvisory.gdacs_alerts[0]?.title ||
                      `Briefcase Travel Advisory (${travelAdvisory.country || activeTrip.destination_city})`
                    }
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs font-semibold transition ${
                      travelAdvisory.severity === "critical" || travelAdvisory.severity === "high"
                        ? "bg-rose-500/15 hover:bg-rose-500/25 border-rose-500/40 text-rose-200"
                        : "bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/40 text-amber-200"
                    }`}
                  >
                    <AlertTriangle className="w-3.5 h-3.5" />
                    {travelAdvisory.advisory_level != null
                      ? `State Dept L${travelAdvisory.advisory_level}`
                      : `GDACS ${travelAdvisory.gdacs_alerts[0]?.alert_level || "Alert"}`}
                  </button>
                )}
              {overview?.home_drive_route && (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800 text-emerald-300">
                  <Car className="w-3.5 h-3.5" />
                  Drive: {overview.home_drive_route.distance_miles} mi (
                  {(overview.home_drive_route.duration_min / 60).toFixed(1)}h)
                </span>
              )}

              {overview?.travel_links.google_flights && (
                <a
                  href={overview.travel_links.google_flights}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sky-200"
                >
                  Flights <ExternalLink className="w-3 h-3" />
                </a>
              )}
              {overview?.travel_links.google_hotels && (
                <a
                  href={overview.travel_links.google_hotels}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-200"
                >
                  Hotels <ExternalLink className="w-3 h-3" />
                </a>
              )}
              <a
                href={`/api/trips/${activeTrip.id}/export.ics`}
                onClick={(e) => {
                  if (import.meta.env.VITE_DEMO_MODE === "true") {
                    e.preventDefault();
                    const lines = [
                      "BEGIN:VCALENDAR",
                      "VERSION:2.0",
                      "PRODID:-//Credenza//Wayfinder Demo//EN",
                    ];
                    const items = detail?.items || [];
                    const baseDate = new Date(`${activeTrip.start_date}T00:00:00`);
                    for (const it of items) {
                      const d = new Date(baseDate.getTime() + Math.max(0, it.day_number - 1) * 86_400_000);
                      const ymd = d.toISOString().slice(0, 10).replace(/-/g, "");
                      const startHm = (it.start_time || "09:00").replace(/:/g, "").padEnd(4, "0").slice(0, 4);
                      const endHm = (it.end_time || "11:00").replace(/:/g, "").padEnd(4, "0").slice(0, 4);
                      lines.push(
                        "BEGIN:VEVENT",
                        `UID:credenza-trip-${activeTrip.id}-${it.id}@demo`,
                        `DTSTART:${ymd}T${startHm}00`,
                        `DTEND:${ymd}T${endHm}00`,
                        `SUMMARY:${it.title}`,
                        `LOCATION:${[it.venue_name, it.address].filter(Boolean).join(" - ")}`,
                        "END:VEVENT"
                      );
                    }
                    lines.push("END:VCALENDAR");
                    const blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = `${activeTrip.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.ics`;
                    a.click();
                    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                  }
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
              >
                <Calendar className="w-3.5 h-3.5" />
                .ics
              </a>
              <button
                type="button"
                onClick={() => detail && openPrintableTripBinder(detail, overview)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
              >
                <Printer className="w-3.5 h-3.5" />
                Print Binder
              </button>
              <button
                type="button"
                onClick={() => void handleDeleteTrip()}
                className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-800 text-slate-400 hover:text-rose-300"
                title="Delete active trip"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>

        {/* Status pills */}
        {status && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400 pt-1 border-t border-slate-800/80">
            <span
              className={`px-2 py-0.5 rounded border ${
                status.google_places_configured
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-slate-900 border-slate-800 text-slate-400"
              }`}
            >
              Places: {status.google_places_configured ? "Google Places Active" : "OpenStreetMap Fallback"}
            </span>
            <span className="px-2 py-0.5 rounded border bg-emerald-500/15 border-emerald-500/35 text-emerald-300">
              Events: MLB · MiLB · ESPN{status.gemini_configured ? " · Live Shows" : ""}
              {status.ticketmaster_configured ? " · Ticketmaster" : ""}
            </span>
            {(!status.google_places_configured || !status.home_city) && (
              <button
                type="button"
                onClick={() => onNavigateHash("#/system")}
                className="text-sky-300 hover:underline"
              >
                Add API keys / Home City in System Settings →
              </button>
            )}
          </div>
        )}

        {/* Create Trip Inline Panel */}
        {showCreate && (
          <form onSubmit={handleCreateTrip} className="pt-3 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-6 gap-2.5">
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Trip Name (e.g. Fenway Weekend)"
              className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <select
              value={`${newCity}|${newState}`}
              onChange={(e) => {
                const [c, s] = e.target.value.split("|");
                setNewCity(c);
                setNewState(s);
              }}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            >
              {(status?.us_cities ?? []).map((c) => (
                <option key={`${c.city}-${c.state}`} value={`${c.city}|${c.state}`}>
                  {c.city}, {c.state} ({c.airport})
                </option>
              ))}
            </select>
            <input
              type="date"
              value={newStart}
              onChange={(e) => setNewStart(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="date"
              value={newEnd}
              onChange={(e) => setNewEnd(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={creating}
              className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Trip"}
            </button>
            <input
              type="text"
              value={newHomeCity}
              onChange={(e) => setNewHomeCity(e.target.value)}
              placeholder="Home City (e.g. Pittsburgh, PA)"
              className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              maxLength={4}
              value={newHomeAirport}
              onChange={(e) => setNewHomeAirport(e.target.value.toUpperCase())}
              placeholder="Home Airport (PIT)"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-mono uppercase"
            />
            <input
              type="number"
              min={0}
              step={100}
              value={newBudget}
              onChange={(e) => setNewBudget(Number(e.target.value))}
              placeholder="Budget USD"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
          </form>
        )}

        {err && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
            {err}
          </div>
        )}
      </div>

      {loading && !detail ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading Wayfinder...</div>
      ) : (
        <>
          {activeTab === "trips_itinerary" && (
            <ItineraryMapPage
              detail={detail}
              overview={overview}
              onRefresh={refreshActiveTrip}
              onOpenSports={() => onNavigateHash("#/trips/sports")}
              onOpenExplore={() => onNavigateHash("#/trips/explore")}
            />
          )}

          {activeTab === "trips_sports" && (
            <SportsEventsPage
              activeTrip={activeTrip}
              usCities={status?.us_cities ?? []}
              onAddedToTrip={() => {
                void refreshActiveTrip();
              }}
            />
          )}

          {activeTab === "trips_explore" && (
            <ExplorePlacesPage
              activeTrip={activeTrip}
              usCities={status?.us_cities ?? []}
              onAddedToTrip={() => {
                void refreshActiveTrip();
              }}
            />
          )}

          {activeTab === "trips_logistics" && (
            <LogisticsBudgetPage
              detail={detail}
              onRefresh={refreshActiveTrip}
            />
          )}

          {activeTab === "trips_agent" && (
            <TravelAgentPage
              activeTrip={activeTrip}
              onTripMutated={() => {
                void loadTrips();
                void refreshActiveTrip();
              }}
              onTripCreated={(newTripId) => {
                void loadTrips(newTripId).then(() => onNavigateHash("#/trips/itinerary"));
              }}
            />
          )}
        </>
      )}
    </main>
  );
};
