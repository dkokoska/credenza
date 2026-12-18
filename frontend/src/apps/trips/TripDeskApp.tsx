import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Archive,
  Calendar,
  Car,
  ChevronDown,
  ExternalLink,
  Pencil,
  Plane,
  Plus,
  Printer,
  RotateCcw,
  Settings,
  Trash2,
  Wrench,
} from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { sitroomApi } from "../sitroom/api";
import type { TravelAdvisoryResponse } from "../sitroom/types";
import { tripsApi } from "./api";
import { openPrintableTripBinder } from "./tripPrint";
import { DiscoverPage } from "./pages/DiscoverPage";
import { ItineraryMapPage } from "./pages/ItineraryMapPage";
import { LogisticsBudgetPage } from "./pages/LogisticsBudgetPage";
import { ScrapbookPage } from "./pages/ScrapbookPage";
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

  // Edit Trip inline form & Tools popover
  const [showEdit, setShowEdit] = useState(false);
  const [editName, setEditName] = useState("");
  const [editStart, setEditStart] = useState("");
  const [editEnd, setEditEnd] = useState("");
  const [editBudget, setEditBudget] = useState(1500);
  const [editHomeCity, setEditHomeCity] = useState("");
  const [editHomeAirport, setEditHomeAirport] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);

  const loadTrips = useCallback(async (selectId?: number) => {
    setLoading(true);
    setErr(null);
    try {
      const [st, list] = await Promise.all([tripsApi.getStatus(), tripsApi.listTrips()]);
      setStatus(st);
      setTrips(list);
      setNewHomeCity((prev) => prev || st.home_city || "");
      setNewHomeAirport((prev) => prev || st.home_airport || "");
      const firstActive = list.find((t) => !t.is_completed);
      const targetId =
        selectId ??
        (activeTripId && list.some((t) => t.id === activeTripId)
          ? activeTripId
          : firstActive?.id ?? list[0]?.id ?? null);
      setActiveTripId(targetId);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load trips");
    } finally {
      setLoading(false);
    }
  }, [activeTripId]);

  const activeTrips = useMemo(() => trips.filter((t) => !t.is_completed), [trips]);
  const completedTrips = useMemo(() => trips.filter((t) => Boolean(t.is_completed)), [trips]);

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

  const openEditForm = () => {
    if (!activeTrip) return;
    setEditName(activeTrip.name);
    setEditStart(activeTrip.start_date);
    setEditEnd(activeTrip.end_date);
    setEditBudget(activeTrip.budget_usd);
    setEditHomeCity(activeTrip.home_city || status?.home_city || "");
    setEditHomeAirport(activeTrip.home_airport || status?.home_airport || "");
    setShowCreate(false);
    setShowEdit((v) => !v);
  };

  const handleSaveEditTrip = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeTrip || savingEdit) return;
    setSavingEdit(true);
    setErr(null);
    try {
      await tripsApi.updateTrip(activeTrip.id, {
        name: editName.trim() || activeTrip.name,
        start_date: editStart,
        end_date: editEnd,
        budget_usd: Number(editBudget) || 0,
        home_city: editHomeCity.trim(),
        home_airport: editHomeAirport.trim().toUpperCase(),
      });
      setShowEdit(false);
      await loadTrips(activeTrip.id);
      await refreshActiveTrip();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not update trip");
    } finally {
      setSavingEdit(false);
    }
  };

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
    <main className="flex-1 p-3 sm:p-4 lg:p-6 max-w-[1600px] w-full mx-auto space-y-5">
      {/* Slim Single-Row Header + Popovers */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 sm:px-4 py-2.5 space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto min-w-0">
            <span className="font-semibold text-sky-300 inline-flex items-center gap-1.5">
              <Plane className="w-4 h-4" />
              Wayfinder
            </span>

            {trips.length > 0 && (
              <select
                value={activeTripId ?? ""}
                onChange={(e) => {
                  setShowEdit(false);
                  setActiveTripId(Number(e.target.value));
                }}
                className="w-full sm:w-auto sm:max-w-[280px] min-w-0 px-2.5 py-1.5 sm:py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-semibold"
              >
                {activeTrips.length > 0 && (
                  <optgroup label="Active Trips">
                    {activeTrips.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.name} ({t.destination_city}, {t.destination_state})
                      </option>
                    ))}
                  </optgroup>
                )}
                {completedTrips.length > 0 && (
                  <optgroup label="Completed (Scrapbook)">
                    {completedTrips.map((t) => (
                      <option key={t.id} value={t.id}>
                        ✓ {t.name} ({t.destination_city}, {t.destination_state})
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            )}

            <button
              type="button"
              onClick={() => {
                setShowEdit(false);
                setShowCreate((v) => !v);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
            >
              <Plus className="w-3.5 h-3.5" />
              New Trip
            </button>

            {activeTrip && (
              <button
                type="button"
                onClick={openEditForm}
                className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-[11px] font-medium transition ${
                  showEdit
                    ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
                }`}
                title="Edit trip name, dates, budget, or home origin"
              >
                <Pencil className="w-3 h-3" />
                Edit
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {activeTrip && travelAdvisory &&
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
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-[11px] font-semibold transition ${
                    travelAdvisory.severity === "critical" || travelAdvisory.severity === "high"
                      ? "bg-rose-500/15 hover:bg-rose-500/25 border-rose-500/40 text-rose-200"
                      : "bg-amber-500/15 hover:bg-amber-500/25 border-amber-500/40 text-amber-200"
                  }`}
                >
                  <AlertTriangle className="w-3 h-3" />
                  {travelAdvisory.advisory_level != null
                    ? `State Dept L${travelAdvisory.advisory_level}`
                    : `GDACS ${travelAdvisory.gdacs_alerts[0]?.alert_level || "Alert"}`}
                </button>
              )}

            {activeTrip && overview?.home_drive_route && (
              <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 border border-slate-800 text-emerald-300 text-[11px]">
                <Car className="w-3 h-3" />
                {overview.home_drive_route.distance_miles} mi (
                {(overview.home_drive_route.duration_min / 60).toFixed(1)}h)
              </span>
            )}

            {activeTrip && overview?.travel_links.google_flights && (
              <a
                href={overview.travel_links.google_flights}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sky-200 text-[11px]"
              >
                Flights <ExternalLink className="w-3 h-3" />
              </a>
            )}
            {activeTrip && overview?.travel_links.google_hotels && (
              <a
                href={overview.travel_links.google_hotels}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-200 text-[11px]"
              >
                Hotels <ExternalLink className="w-3 h-3" />
              </a>
            )}

            {/* Tools Popover (Export, Print, Delete, Provider Status) */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setToolsOpen((v) => !v)}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition ${
                  toolsOpen
                    ? "bg-slate-800 border-sky-400 text-sky-200"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
              >
                <Wrench className="w-3 h-3" />
                Tools
                <ChevronDown className="w-3 h-3" />
              </button>

              {toolsOpen && (
                <div
                  className="absolute right-0 mt-1.5 w-72 bg-[#0b1120] border border-slate-700 rounded-xl shadow-2xl p-3 space-y-2.5 z-40"
                  onMouseLeave={() => setToolsOpen(false)}
                >
                  {activeTrip && (
                    <div className="space-y-1.5 pb-2 border-b border-slate-800">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                        Active Trip Actions
                      </div>
                      <div className="flex flex-wrap gap-1.5">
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
                            setToolsOpen(false);
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                        >
                          <Calendar className="w-3 h-3" />
                          Export .ics
                        </a>
                        <button
                          type="button"
                          onClick={() => {
                            if (detail) openPrintableTripBinder(detail, overview);
                            setToolsOpen(false);
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px]"
                        >
                          <Printer className="w-3 h-3" />
                          Print Binder
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setToolsOpen(false);
                            const nextStatus = activeTrip.is_completed ? "active" : "completed";
                            await tripsApi.updateTrip(activeTrip.id, { status: nextStatus });
                            await loadTrips(activeTrip.id);
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-200 text-[11px]"
                        >
                          {activeTrip.is_completed ? (
                            <>
                              <RotateCcw className="w-3 h-3" />
                              Reopen as Active
                            </>
                          ) : (
                            <>
                              <Archive className="w-3 h-3" />
                              Move to Scrapbook
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setToolsOpen(false);
                            void handleDeleteTrip();
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/35 text-rose-300 text-[11px]"
                        >
                          <Trash2 className="w-3 h-3" />
                          Delete
                        </button>
                      </div>
                    </div>
                  )}

                  {status && (
                    <div className="space-y-1.5 text-[11px]">
                      <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                        Data Sources
                      </div>
                      <div className="flex flex-col gap-1 text-slate-300">
                        <span>Places: <strong className={status.google_places_configured ? "text-emerald-300" : "text-slate-400"}>{status.google_places_configured ? "Google Places" : "OpenStreetMap"}</strong></span>
                        <span>Events: <strong className="text-emerald-300">MLB · MiLB · ESPN{status.ticketmaster_configured ? " · TM" : ""}</strong></span>
                        <span>Parks: <strong className={status.nps_configured ? "text-emerald-300" : "text-slate-400"}>{status.nps_configured ? "NPS Live API" : "Curated Directory"}</strong></span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setToolsOpen(false);
                          onNavigateHash("#/system");
                        }}
                        className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sky-300 font-medium"
                      >
                        <Settings className="w-3 h-3" />
                        API Keys &amp; Home Base
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Edit Active Trip Inline Form */}
        {showEdit && activeTrip && (
          <form onSubmit={handleSaveEditTrip} className="pt-2.5 border-t border-slate-800 grid grid-cols-1 sm:grid-cols-6 gap-2">
            <input
              type="text"
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              placeholder="Trip Name"
              className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="date"
              value={editStart}
              onChange={(e) => setEditStart(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="date"
              value={editEnd}
              onChange={(e) => setEditEnd(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="number"
              min={0}
              step={50}
              value={editBudget}
              onChange={(e) => setEditBudget(Number(e.target.value))}
              placeholder="Budget $"
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <button
              type="submit"
              disabled={savingEdit}
              className="px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              {savingEdit ? "Saving..." : "Save Trip"}
            </button>
            <input
              type="text"
              value={editHomeCity}
              onChange={(e) => setEditHomeCity(e.target.value)}
              placeholder="Home City (e.g. Fishers, IN)"
              className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              maxLength={4}
              value={editHomeAirport}
              onChange={(e) => setEditHomeAirport(e.target.value.toUpperCase())}
              placeholder="Home Airport (IND)"
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-mono uppercase"
            />
          </form>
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
            <input
              type="text"
              list="wayfinder-create-cities"
              value={newState ? `${newCity}, ${newState}` : newCity}
              onChange={(e) => {
                const raw = e.target.value;
                const parts = raw.split(",").map((s) => s.trim());
                setNewCity(parts[0] || "");
                setNewState(parts[1] || "");
              }}
              placeholder="City, State/Prov (e.g. Asheville, NC or Montreal, QC)"
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <datalist id="wayfinder-create-cities">
              {(status?.us_cities ?? []).map((c) => (
                <option key={`${c.city}-${c.state}`} value={`${c.city}, ${c.state}`} />
              ))}
            </datalist>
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
          {(activeTab === "trips_discover" || activeTab === "trips_explore") && (
            <DiscoverPage
              activeTrip={activeTrip}
              status={status}
              usCities={status?.us_cities ?? []}
              onAddedToTrip={() => {
                void refreshActiveTrip();
              }}
              onTripDrafted={(newTripId) => {
                void loadTrips(newTripId).then(() => onNavigateHash("#/trips/itinerary"));
              }}
              onLoggedToScrapbook={(newTripId) => {
                void loadTrips(newTripId).then(() => onNavigateHash("#/trips/scrapbook"));
              }}
            />
          )}

          {activeTab === "trips_itinerary" && (
            <ItineraryMapPage
              detail={detail}
              overview={overview}
              onRefresh={refreshActiveTrip}
              onOpenSports={() => onNavigateHash("#/trips/sports")}
              onOpenExplore={() => onNavigateHash("#/trips/discover?tab=places")}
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

          {activeTab === "trips_logistics" && (
            <LogisticsBudgetPage
              detail={detail}
              onRefresh={refreshActiveTrip}
            />
          )}

          {activeTab === "trips_scrapbook" && (
            <ScrapbookPage
              trips={trips}
              usCities={status?.us_cities ?? []}
              onRefreshTrips={loadTrips}
              onOpenItinerary={(tripId) => {
                setActiveTripId(tripId);
                onNavigateHash("#/trips/itinerary");
              }}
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
