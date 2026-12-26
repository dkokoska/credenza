import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Calendar,
  Camera,
  Check,
  FolderPlus,
  Heart,
  MapPin,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Star,
  Trash2,
  Upload,
  UtensilsCrossed,
  X,
} from "lucide-react";
import { photoMediaUrl, photosApi, photoThumbUrl } from "../../photos/api";
import type { PhotoItem, TripPhotoMatchesResponse } from "../../photos/types";
import { tripsApi } from "../api";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { BeenThereMap } from "../components/BeenThereMap";
import { TravelFootprintView } from "../components/TravelFootprintView";
import type { TripIdeaRecord, TripSummaryRecord, UsCityItem } from "../types";

interface Props {
  trips: TripSummaryRecord[];
  usCities: UsCityItem[];
  onRefreshTrips: (selectId?: number) => Promise<void> | void;
  onOpenItinerary: (tripId: number) => void;
}

function tripDurationDays(start: string, end: string): number {
  const s = Date.parse(`${start.slice(0, 10)}T00:00:00Z`);
  const e = Date.parse(`${end.slice(0, 10)}T00:00:00Z`);
  if (!Number.isFinite(s) || !Number.isFinite(e) || e < s) return 1;
  return Math.max(1, Math.round((e - s) / 86_400_000) + 1);
}

export const ScrapbookPage: React.FC<Props> = ({
  trips,
  usCities,
  onRefreshTrips,
  onOpenItinerary,
}) => {
  const [bucketIdeas, setBucketIdeas] = useState<TripIdeaRecord[]>([]);
  const [subTab, setSubTab] = useState<"scrapbooks" | "footprint">("scrapbooks");
  const [showBucketPins, setShowBucketPins] = useState(false);
  const [selectedTripId, setSelectedTripId] = useState<number | null>(null);

  // Filters & sorting
  const [searchQuery, setSearchQuery] = useState("");
  const [yearFilter, setYearFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<"newest" | "rating" | "city">("newest");

  // Drawers
  const [showLogForm, setShowLogForm] = useState(false);
  const [showImportForm, setShowImportForm] = useState(false);

  // + Log Prior Trip state
  const [logCity, setLogCity] = useState("");
  const [logState, setLogState] = useState("");
  const [logTitle, setLogTitle] = useState("");
  const [logDateMode, setLogDateMode] = useState<"month" | "exact">("month");
  const [logMonthYear, setLogMonthYear] = useState("2024-07");
  const [logStartDate, setLogStartDate] = useState("");
  const [logEndDate, setLogEndDate] = useState("");
  const [logRating, setLogRating] = useState<number>(5);
  const [logMeal, setLogMeal] = useState("");
  const [logMemory, setLogMemory] = useState("");
  const [logging, setLogging] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  // Quick-Import List state
  const [importText, setImportText] = useState("");
  const [importing, setImporting] = useState(false);

  // Inline card editing
  const [editingTripId, setEditingTripId] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editStart, setEditStart] = useState("");
  const [editEnd, setEditEnd] = useState("");
  const [editRating, setEditRating] = useState<number>(0);
  const [editMeal, setEditMeal] = useState("");
  const [editMemory, setEditMemory] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Delete confirmation & Darkroom photo matches
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [photoMatches, setPhotoMatches] = useState<Record<number, TripPhotoMatchesResponse>>({});
  const [photoLoadingIds, setPhotoLoadingIds] = useState<Record<number, boolean>>({});
  const [expandedPhotoTripId, setExpandedPhotoTripId] = useState<number | null>(null);
  const [albumStatusByTrip, setAlbumStatusByTrip] = useState<Record<number, string>>({});
  const [savingAlbumId, setSavingAlbumId] = useState<number | null>(null);
  const [lightboxPhoto, setLightboxPhoto] = useState<{ photo: PhotoItem; tripName: string } | null>(null);

  const completedTrips = useMemo(
    () => trips.filter((t) => Boolean(t.is_completed)),
    [trips]
  );

  const yearsAvailable = useMemo(() => {
    const yrs = new Set<string>();
    for (const t of completedTrips) {
      const y = (t.start_date || "").slice(0, 4);
      if (/^\d{4}$/.test(y)) yrs.add(y);
    }
    return Array.from(yrs).sort((a, b) => b.localeCompare(a));
  }, [completedTrips]);

  const filteredTrips = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = completedTrips.filter((t) => {
      if (yearFilter !== "all" && !(t.start_date || "").startsWith(yearFilter)) {
        return false;
      }
      if (!q) return true;
      const hay = `${t.name} ${t.destination_city} ${t.destination_state} ${t.favorite_meal} ${t.favorite_memory}`.toLowerCase();
      return hay.includes(q);
    });
    return [...list].sort((a, b) => {
      if (sortBy === "rating") {
        const ra = a.trip_rating ?? 0;
        const rb = b.trip_rating ?? 0;
        if (rb !== ra) return rb - ra;
      } else if (sortBy === "city") {
        const cmp = a.destination_city.localeCompare(b.destination_city);
        if (cmp !== 0) return cmp;
      }
      return (b.start_date || "").localeCompare(a.start_date || "") || b.id - a.id;
    });
  }, [completedTrips, searchQuery, yearFilter, sortBy]);

  const stats = useMemo(() => {
    const states = new Set<string>();
    let totalDays = 0;
    let totalMatchedPhotos = 0;
    for (const t of completedTrips) {
      if (t.destination_state) states.add(t.destination_state.trim().toUpperCase());
      totalDays += tripDurationDays(t.start_date, t.end_date);
      const pm = photoMatches[t.id];
      if (pm) totalMatchedPhotos += pm.total_matches || 0;
    }
    return {
      tripsCount: completedTrips.length,
      statesCount: states.size,
      totalDays,
      totalMatchedPhotos,
    };
  }, [completedTrips, photoMatches]);

  const loadBucketIdeas = useCallback(() => {
    tripsApi
      .getBucket()
      .then((res) => setBucketIdeas(res.ideas || []))
      .catch(() => setBucketIdeas([]));
  }, []);

  useEffect(() => {
    loadBucketIdeas();
  }, [loadBucketIdeas, completedTrips.length]);

  const fetchPhotosForTrip = useCallback(async (tripId: number) => {
    setPhotoLoadingIds((prev) => ({ ...prev, [tripId]: true }));
    try {
      const res = await photosApi.getTripMatches(tripId);
      setPhotoMatches((prev) => ({ ...prev, [tripId]: res }));
    } catch {
      // Darkroom optional when vault is unconfigured
    } finally {
      setPhotoLoadingIds((prev) => ({ ...prev, [tripId]: false }));
    }
  }, []);

  useEffect(() => {
    const toFetch = completedTrips.slice(0, 6).filter((t) => !photoMatches[t.id] && !photoLoadingIds[t.id]);
    if (toFetch.length === 0) return;
    toFetch.forEach((t) => {
      void fetchPhotosForTrip(t.id);
    });
  }, [completedTrips, photoMatches, photoLoadingIds, fetchPhotosForTrip]);

  const handleLogCityChange = (val: string) => {
    setLogCity(val);
    const cleaned = val.split(",")[0].trim().toLowerCase();
    const match = usCities.find(
      (c) =>
        c.city.toLowerCase() === cleaned ||
        `${c.city}, ${c.state}`.toLowerCase() === val.trim().toLowerCase()
    );
    if (match) {
      setLogCity(match.city);
      setLogState(match.state);
    }
  };

  const handleLogPriorTrip = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!logCity.trim() || logging) return;
    setLogging(true);
    setErrMsg(null);
    setBannerMsg(null);
    try {
      const created = await tripsApi.logPriorTrip({
        name: logTitle.trim(),
        destination_city: logCity.trim(),
        destination_state: logState.trim().toUpperCase(),
        start_date: logDateMode === "exact" ? logStartDate : "",
        end_date: logDateMode === "exact" ? logEndDate : "",
        month_year: logDateMode === "month" ? logMonthYear : "",
        trip_rating: logRating || null,
        favorite_meal: logMeal.trim(),
        favorite_memory: logMemory.trim(),
      });
      setLogCity("");
      setLogState("");
      setLogTitle("");
      setLogMeal("");
      setLogMemory("");
      setShowLogForm(false);
      setBannerMsg(`Logged "${created.trip.name}" to your Scrapbook.`);
      await onRefreshTrips();
      void fetchPhotosForTrip(created.trip.id);
      loadBucketIdeas();
    } catch (e2) {
      setErrMsg(e2 instanceof Error ? e2.message : "Could not log prior trip.");
    } finally {
      setLogging(false);
    }
  };

  const handleImportTrips = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importText.trim() || importing) return;
    setImporting(true);
    setErrMsg(null);
    setBannerMsg(null);
    try {
      const res = await tripsApi.importPriorTrips(importText);
      const count = res.created.length;
      const skipTxt = res.skipped.length > 0 ? ` · Skipped ${res.skipped.length}: ${res.skipped.join("; ")}` : "";
      setBannerMsg(`Imported ${count} prior trip${count === 1 ? "" : "s"}${skipTxt}`);
      if (count > 0) {
        setImportText("");
        setShowImportForm(false);
        await onRefreshTrips();
        loadBucketIdeas();
      }
    } catch (e2) {
      setErrMsg(e2 instanceof Error ? e2.message : "Could not import trips.");
    } finally {
      setImporting(false);
    }
  };

  const handleQuickStar = async (trip: TripSummaryRecord, rating: number) => {
    setErrMsg(null);
    try {
      await tripsApi.updateTrip(trip.id, { trip_rating: rating });
      await onRefreshTrips();
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Failed to save rating");
    }
  };

  const startEditMemory = (t: TripSummaryRecord) => {
    setEditingTripId(t.id);
    setEditTitle(t.name);
    setEditStart(t.start_date);
    setEditEnd(t.end_date);
    setEditRating(t.trip_rating ?? 0);
    setEditMeal(t.favorite_meal ?? "");
    setEditMemory(t.favorite_memory ?? "");
  };

  const handleSaveMemory = async (e: React.FormEvent, tripId: number) => {
    e.preventDefault();
    if (savingEdit) return;
    setSavingEdit(true);
    setErrMsg(null);
    try {
      await tripsApi.updateTrip(tripId, {
        name: editTitle.trim(),
        start_date: editStart,
        end_date: editEnd,
        trip_rating: editRating > 0 ? editRating : undefined,
        favorite_meal: editMeal.trim(),
        favorite_memory: editMemory.trim(),
      });
      setEditingTripId(null);
      await onRefreshTrips();
    } catch (e2) {
      setErrMsg(e2 instanceof Error ? e2.message : "Failed to update trip memory.");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleReopenTrip = async (trip: TripSummaryRecord) => {
    setErrMsg(null);
    try {
      await tripsApi.updateTrip(trip.id, { status: "active" });
      setBannerMsg(`Moved "${trip.name}" back to Active Trips.`);
      await onRefreshTrips(trip.id);
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Failed to reopen trip");
    }
  };

  const handleDeleteTrip = async (tripId: number) => {
    setErrMsg(null);
    try {
      await tripsApi.deleteTrip(tripId);
      setConfirmDeleteId(null);
      await onRefreshTrips();
    } catch (e) {
      setErrMsg(e instanceof Error ? e.message : "Failed to delete trip");
    }
  };

  const handleSaveAlbum = async (tripId: number) => {
    setSavingAlbumId(tripId);
    try {
      const res = await photosApi.createTripAlbum(tripId);
      setAlbumStatusByTrip((prev) => ({
        ...prev,
        [tripId]: `Saved "${res.name}" (${res.matched} photos)`,
      }));
    } catch (e) {
      setAlbumStatusByTrip((prev) => ({
        ...prev,
        [tripId]: e instanceof Error ? e.message : "Album save failed",
      }));
    } finally {
      setSavingAlbumId(null);
    }
  };

  const unvisitedBucketCount = useMemo(
    () => bucketIdeas.filter((i) => i.priority !== "visited" && i.lat != null && i.lon != null).length,
    [bucketIdeas]
  );

  return (
    <div className="space-y-4 text-xs">
      <FolderTabShell
        accent="emerald"
        ariaLabel="Scrapbook view"
        activeTab={subTab}
        onTabChange={(id) => setSubTab(id as "scrapbooks" | "footprint")}
        tabs={[
          { id: "scrapbooks", label: "Scrapbooks", icon: <BookOpen className="w-3.5 h-3.5" /> },
          { id: "footprint", label: "Travel Footprint", icon: <MapPin className="w-3.5 h-3.5" /> },
        ]}
      />
      {subTab === "footprint" ? (
        <TravelFootprintView onOpenItinerary={onOpenItinerary} />
      ) : (
      <>
      <datalist id="wayfinder-scrapbook-cities">
        {usCities.map((c) => (
          <option key={`${c.city}-${c.state}`} value={`${c.city}, ${c.state}`} />
        ))}
      </datalist>

      {/* Slim KPI + Action Strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-2">
            <BookOpen className="w-3.5 h-3.5 text-emerald-400" />
            <span className="text-slate-400">Trips Logged</span>
            <strong className="text-slate-100 text-sm">{stats.tripsCount}</strong>
          </div>
          <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-2">
            <MapPin className="w-3.5 h-3.5 text-sky-400" />
            <span className="text-slate-400">States &amp; Provinces</span>
            <strong className="text-slate-100 text-sm">{stats.statesCount}</strong>
          </div>
          <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-2">
            <Calendar className="w-3.5 h-3.5 text-amber-300" />
            <span className="text-slate-400">Days Traveled</span>
            <strong className="text-slate-100 text-sm">{stats.totalDays}</strong>
          </div>
          <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800 flex items-center gap-2">
            <Camera className="w-3.5 h-3.5 text-indigo-400" />
            <span className="text-slate-400">Darkroom Photos</span>
            <strong className="text-slate-100 text-sm">{stats.totalMatchedPhotos}</strong>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowBucketPins((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-medium transition ${
              showBucketPins
                ? "bg-amber-500/20 border-amber-400 text-amber-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
            }`}
          >
            <MapPin className="w-3.5 h-3.5" />
            Show Bucket List ({unvisitedBucketCount})
          </button>

          <button
            type="button"
            onClick={() => {
              setShowLogForm(false);
              setShowImportForm((v) => !v);
            }}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-medium transition ${
              showImportForm
                ? "bg-cyan-500/20 border-cyan-400 text-cyan-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
            }`}
          >
            <Upload className="w-3.5 h-3.5" />
            Quick-Import List
          </button>

          <button
            type="button"
            onClick={() => {
              setShowImportForm(false);
              setShowLogForm((v) => !v);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold"
          >
            <Plus className="w-3.5 h-3.5" />
            Log Prior Trip
          </button>
        </div>
      </div>

      {bannerMsg && (
        <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-200 flex items-center justify-between gap-2">
          <span>{bannerMsg}</span>
          <button type="button" onClick={() => setBannerMsg(null)} className="text-emerald-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {errMsg && (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300 flex items-center justify-between gap-2">
          <span>{errMsg}</span>
          <button type="button" onClick={() => setErrMsg(null)} className="text-rose-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* + Log Prior Trip Form */}
      {showLogForm && (
        <form
          onSubmit={handleLogPriorTrip}
          className="bg-[#0d1424] border border-emerald-500/40 rounded-xl p-4 space-y-3"
        >
          <div className="flex items-center justify-between">
            <div className="font-bold text-slate-100 text-sm">Log a Prior Trip</div>
            <div className="inline-flex rounded-lg bg-slate-900 border border-slate-700 p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setLogDateMode("month")}
                className={`px-2 py-0.5 rounded ${logDateMode === "month" ? "bg-sky-500 text-slate-950 font-semibold" : "text-slate-300"}`}
              >
                Month &amp; Year
              </button>
              <button
                type="button"
                onClick={() => setLogDateMode("exact")}
                className={`px-2 py-0.5 rounded ${logDateMode === "exact" ? "bg-sky-500 text-slate-950 font-semibold" : "text-slate-300"}`}
              >
                Exact Dates
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-6 gap-2.5">
            <input
              type="text"
              required
              list="wayfinder-scrapbook-cities"
              value={logCity}
              onChange={(e) => handleLogCityChange(e.target.value)}
              placeholder="City (e.g. Asheville, NC)"
              className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              value={logState}
              onChange={(e) => setLogState(e.target.value.toUpperCase())}
              placeholder="State / Prov (NC)"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 uppercase font-mono"
            />
            {logDateMode === "month" ? (
              <input
                type="month"
                value={logMonthYear}
                onChange={(e) => setLogMonthYear(e.target.value)}
                className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />
            ) : (
              <>
                <input
                  type="date"
                  value={logStartDate}
                  onChange={(e) => setLogStartDate(e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
                <input
                  type="date"
                  value={logEndDate}
                  onChange={(e) => setLogEndDate(e.target.value)}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                />
              </>
            )}
            <div className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700">
              <span className="text-slate-400 mr-1">Rating:</span>
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => setLogRating(n)}
                  className="p-0.5"
                  title={`${n} star${n === 1 ? "" : "s"}`}
                >
                  <Star
                    className={`w-3.5 h-3.5 ${
                      n <= logRating ? "text-amber-300 fill-amber-300" : "text-slate-600"
                    }`}
                  />
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <input
              type="text"
              value={logTitle}
              onChange={(e) => setLogTitle(e.target.value)}
              placeholder="Trip title (optional, defaults to City + Year)"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              value={logMeal}
              onChange={(e) => setLogMeal(e.target.value)}
              placeholder="Favorite meal (e.g. Curate jamon & tapas)"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
            <input
              type="text"
              value={logMemory}
              onChange={(e) => setLogMemory(e.target.value)}
              placeholder="Favorite memory (e.g. Sunset drive on Blue Ridge Pkwy)"
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowLogForm(false)}
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={logging}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              <Check className="w-3.5 h-3.5" />
              {logging ? "Saving..." : "Save to Scrapbook"}
            </button>
          </div>
        </form>
      )}

      {/* Quick-Import List Drawer */}
      {showImportForm && (
        <form
          onSubmit={handleImportTrips}
          className="bg-[#0d1424] border border-cyan-500/40 rounded-xl p-4 space-y-2.5"
        >
          <div className="flex items-center justify-between">
            <div className="font-bold text-slate-100 text-sm">Quick-Import Past Trips (One per Line)</div>
            <span className="text-[11px] text-slate-400">
              Format: <code className="text-cyan-300">City, ST - Month Year | 5* | Favorite meal | Memory</code>
            </span>
          </div>
          <textarea
            rows={4}
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            placeholder={
              "Banff, AB - July 2023 | 5* | Elk burger at Park Distillery | Sunrise over Moraine Lake\n" +
              "Asheville, NC - Oct 2024 | 5* | Curate tapas | Peak Blue Ridge foliage\n" +
              "San Diego, CA 2022 | 4* | Fish tacos in La Jolla"
            }
            className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 font-mono text-[11px]"
          />
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowImportForm(false)}
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={importing || !importText.trim()}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50"
            >
              <Upload className="w-3.5 h-3.5" />
              {importing ? "Importing..." : "Import Trips"}
            </button>
          </div>
        </form>
      )}

      {/* North America Been-There Map */}
      <div className="relative isolate z-0">
        <BeenThereMap
          completedTrips={completedTrips}
          bucketIdeas={bucketIdeas}
          showBucketPins={showBucketPins}
          selectedTripId={selectedTripId}
          onSelectTrip={(tid) => setSelectedTripId(tid)}
          height={330}
        />
      </div>

      {/* Filter & Sort Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setYearFilter("all")}
            className={`px-2.5 py-1 rounded-lg border font-medium ${
              yearFilter === "all"
                ? "bg-emerald-500/20 border-emerald-400 text-emerald-200"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            All Years ({completedTrips.length})
          </button>
          {yearsAvailable.map((yr) => (
            <button
              key={yr}
              type="button"
              onClick={() => setYearFilter(yr)}
              className={`px-2.5 py-1 rounded-lg border font-medium ${
                yearFilter === yr
                  ? "bg-emerald-500/20 border-emerald-400 text-emerald-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {yr}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter city, meal, memory..."
              className="pl-8 pr-3 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 w-52"
            />
          </div>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "newest" | "rating" | "city")}
            className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          >
            <option value="newest">Sort: Newest</option>
            <option value="rating">Sort: Top Rated</option>
            <option value="city">Sort: Destination</option>
          </select>
        </div>
      </div>

      {/* Scrapbook Memory Cards Grid */}
      {filteredTrips.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center space-y-2">
          <div className="text-slate-200 font-semibold text-sm">No completed trips logged yet</div>
          <p className="text-slate-400 max-w-md mx-auto">
            Past trips appear here automatically once their end date passes, or click{" "}
            <strong className="text-emerald-300">+ Log Prior Trip</strong> or{" "}
            <strong className="text-cyan-300">Quick-Import List</strong> to backfill your travel memories and pin your map.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
          {filteredTrips.map((trip) => {
            const days = tripDurationDays(trip.start_date, trip.end_date);
            const matches = photoMatches[trip.id];
            const loadingPhotos = Boolean(photoLoadingIds[trip.id]);
            const isExpandedPhotos = expandedPhotoTripId === trip.id;
            const isSelected = selectedTripId === trip.id;
            const isEditing = editingTripId === trip.id;

            return (
              <div
                key={trip.id}
                onClick={() => setSelectedTripId(trip.id)}
                className={`bg-[#0d1424] border rounded-xl p-4 flex flex-col justify-between gap-3 transition ${
                  isSelected
                    ? "border-emerald-400/70 ring-1 ring-emerald-400/30"
                    : "border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[10.5px] font-semibold">
                        {trip.destination_city}
                        {trip.destination_state ? `, ${trip.destination_state}` : ""}
                      </span>
                      <span className="text-slate-400 text-[11px]">
                        {trip.start_date} · {days}d
                      </span>
                    </div>

                    {/* Interactive 1-5 Star Rating */}
                    <div
                      className="flex items-center gap-0.5"
                      onClick={(e) => e.stopPropagation()}
                    >
                      {[1, 2, 3, 4, 5].map((star) => (
                        <button
                          key={star}
                          type="button"
                          onClick={() => void handleQuickStar(trip, star)}
                          title={`Rate ${star} star${star === 1 ? "" : "s"}`}
                          className="p-0.5 hover:scale-110 transition"
                        >
                          <Star
                            className={`w-3.5 h-3.5 ${
                              (trip.trip_rating ?? 0) >= star
                                ? "text-amber-300 fill-amber-300"
                                : "text-slate-700 hover:text-amber-300/70"
                            }`}
                          />
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <h3 className="font-bold text-slate-100 text-sm">{trip.name}</h3>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        if (isEditing) {
                          setEditingTripId(null);
                        } else {
                          startEditMemory(trip);
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[10.5px]"
                    >
                      <Pencil className="w-3 h-3" />
                      {isEditing ? "Close" : "Edit"}
                    </button>
                  </div>

                  {isEditing ? (
                    <form
                      onSubmit={(e) => void handleSaveMemory(e, trip.id)}
                      onClick={(e) => e.stopPropagation()}
                      className="p-3 rounded-lg bg-slate-950 border border-slate-700 space-y-2"
                    >
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        <input
                          type="text"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          placeholder="Trip title"
                          className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        />
                        <input
                          type="date"
                          value={editStart}
                          onChange={(e) => setEditStart(e.target.value)}
                          className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        />
                        <input
                          type="date"
                          value={editEnd}
                          onChange={(e) => setEditEnd(e.target.value)}
                          className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                        />
                      </div>
                      <input
                        type="text"
                        value={editMeal}
                        onChange={(e) => setEditMeal(e.target.value)}
                        placeholder="Favorite meal..."
                        className="w-full px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                      />
                      <textarea
                        rows={2}
                        value={editMemory}
                        onChange={(e) => setEditMemory(e.target.value)}
                        placeholder="Favorite memory or highlight..."
                        className="w-full px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-100"
                      />
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-1">
                          <span className="text-slate-400">Stars:</span>
                          {[1, 2, 3, 4, 5].map((s) => (
                            <button key={s} type="button" onClick={() => setEditRating(s)}>
                              <Star
                                className={`w-3.5 h-3.5 ${
                                  s <= editRating ? "text-amber-300 fill-amber-300" : "text-slate-700"
                                }`}
                              />
                            </button>
                          ))}
                        </div>
                        <button
                          type="submit"
                          disabled={savingEdit}
                          className="px-3 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold"
                        >
                          {savingEdit ? "Saving..." : "Save Memory"}
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div className="space-y-1.5">
                      {trip.favorite_meal && (
                        <div className="flex items-start gap-2 text-slate-200">
                          <UtensilsCrossed className="w-3.5 h-3.5 text-amber-300 shrink-0 mt-0.5" />
                          <span>
                            <strong className="text-slate-400 font-medium">Favorite Meal:</strong>{" "}
                            {trip.favorite_meal}
                          </span>
                        </div>
                      )}
                      {trip.favorite_memory && (
                        <div className="flex items-start gap-2 text-slate-200">
                          <Heart className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
                          <span>
                            <strong className="text-slate-400 font-medium">Favorite Memory:</strong>{" "}
                            {trip.favorite_memory}
                          </span>
                        </div>
                      )}
                      {!trip.favorite_meal && !trip.favorite_memory && trip.notes && (
                        <p className="text-slate-400 leading-snug">{trip.notes}</p>
                      )}
                      {!trip.favorite_meal && !trip.favorite_memory && !trip.notes && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            startEditMemory(trip);
                          }}
                          className="text-[11px] text-slate-500 hover:text-emerald-300 italic"
                        >
                          + Add favorite meal or memory
                        </button>
                      )}
                    </div>
                  )}

                  {/* Darkroom Photo Strip */}
                  <div
                    className="pt-2 border-t border-slate-800/80 space-y-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="inline-flex items-center gap-1.5 text-[11px] text-indigo-300 font-medium">
                        <Camera className="w-3.5 h-3.5" />
                        {loadingPhotos
                          ? "Scanning Darkroom..."
                          : matches
                          ? `${matches.total_matches} Darkroom photo${matches.total_matches === 1 ? "" : "s"}`
                          : "Darkroom Photos"}
                      </div>
                      <div className="flex items-center gap-1.5">
                        {!matches && !loadingPhotos && (
                          <button
                            type="button"
                            onClick={() => void fetchPhotosForTrip(trip.id)}
                            className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[10.5px]"
                          >
                            Scan Photos
                          </button>
                        )}
                        {matches && matches.total_matches > 0 && (
                          <>
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedPhotoTripId(isExpandedPhotos ? null : trip.id)
                              }
                              className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-indigo-200 text-[10.5px]"
                            >
                              {isExpandedPhotos
                                ? "Hide Gallery"
                                : matches.items.length > 6
                                ? `View All (${matches.total_matches})`
                                : "Expand"}
                            </button>
                            <button
                              type="button"
                              disabled={savingAlbumId === trip.id}
                              onClick={() => void handleSaveAlbum(trip.id)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-500/20 hover:bg-indigo-500/30 border border-indigo-500/40 text-indigo-200 text-[10.5px] disabled:opacity-50"
                            >
                              <FolderPlus className="w-3 h-3" />
                              {savingAlbumId === trip.id ? "Saving..." : "Save Album"}
                            </button>
                          </>
                        )}
                      </div>
                    </div>

                    {albumStatusByTrip[trip.id] && (
                      <div className="text-[10.5px] text-emerald-300">{albumStatusByTrip[trip.id]}</div>
                    )}

                    {matches && matches.items.length > 0 && (
                      <div className="grid grid-cols-6 gap-1.5">
                        {matches.items
                          .slice(0, isExpandedPhotos ? 18 : 6)
                          .map((ph) => (
                            <button
                              key={ph.id}
                              type="button"
                              onClick={() => setLightboxPhoto({ photo: ph, tripName: trip.name })}
                              title={ph.filename}
                              className="aspect-square rounded-md overflow-hidden border border-slate-800 hover:border-indigo-400 bg-slate-900"
                            >
                              <img
                                src={photoThumbUrl(ph.id, "sm", ph.thumb_version || 1)}
                                alt={ph.filename}
                                loading="lazy"
                                className="w-full h-full object-cover"
                                onError={(e) => {
                                  e.currentTarget.style.display = "none";
                                }}
                              />
                            </button>
                          ))}
                      </div>
                    )}
                  </div>
                </div>

                {/* Card Footer Actions */}
                <div
                  className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]"
                  onClick={(e) => e.stopPropagation()}
                >
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onOpenItinerary(trip.id)}
                      className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sky-200 font-medium"
                    >
                      Open Itinerary{trip.item_count > 0 ? ` (${trip.item_count})` : ""}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleReopenTrip(trip)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                      title="Move back into Active Trips planning"
                    >
                      <RotateCcw className="w-3 h-3" />
                      Reopen
                    </button>
                  </div>

                  {confirmDeleteId === trip.id ? (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => void handleDeleteTrip(trip.id)}
                        className="px-2 py-1 rounded bg-rose-500/20 border border-rose-500/50 text-rose-200 font-semibold"
                      >
                        Confirm Delete
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeleteId(null)}
                        className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-400"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeleteId(trip.id)}
                      className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/15 border border-slate-800 text-slate-500 hover:text-rose-300"
                      title="Delete trip"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Lightbox Modal for Darkroom Photo Preview */}
      {lightboxPhoto && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/90 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setLightboxPhoto(null)}
        >
          <div
            className="max-w-3xl w-full bg-[#0d1424] border border-slate-700 rounded-2xl overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-4 py-2.5 border-b border-slate-800">
              <div>
                <div className="font-bold text-slate-100 text-sm">{lightboxPhoto.tripName}</div>
                <div className="text-[11px] text-slate-400">
                  {lightboxPhoto.photo.filename} · {lightboxPhoto.photo.captured_date}
                  {lightboxPhoto.photo.location_label ? ` · ${lightboxPhoto.photo.location_label}` : ""}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setLightboxPhoto(null);
                    window.location.hash = "#/photos/timeline";
                  }}
                  className="px-2.5 py-1 rounded-lg bg-indigo-500/20 border border-indigo-500/40 text-indigo-200 text-[11px]"
                >
                  Open in Darkroom
                </button>
                <button
                  type="button"
                  onClick={() => setLightboxPhoto(null)}
                  className="p-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-white"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="bg-black flex items-center justify-center max-h-[75vh]">
              <img
                src={photoMediaUrl(lightboxPhoto.photo.id)}
                alt={lightboxPhoto.photo.filename}
                className="max-h-[75vh] w-auto object-contain"
                onError={(e) => {
                  e.currentTarget.src = photoThumbUrl(
                    lightboxPhoto.photo.id,
                    "lg",
                    lightboxPhoto.photo.thumb_version || 1
                  );
                }}
              />
            </div>
          </div>
        </div>
      )}
      </>
      )}
    </div>
  );
};
