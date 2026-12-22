import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Award,
  Bookmark,
  Calendar,
  Check,
  Dices,
  ExternalLink,
  Film,
  Newspaper,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Ticket,
  Trophy,
  Tv,
} from "lucide-react";
import { CuratedListsPanel } from "../../../core/components/CuratedListsPanel";
import type { CuratedListItem } from "../../../core/curatedListsApi";
import { openStreamWindow, serviceBadgeCls, serviceLabel, watchroomApi } from "../api";
import { GameCenterModal } from "../components/GameCenterModal";
import type {
  ComingSoonItem,
  ComingSoonResponse,
  InTheatersResponse,
  QueueItem,
  SportsEventItem,
  SubscriptionItem,
  TheaterMovieItem,
  TitleSummary,
  TvDeviceItem,
} from "../types";

interface Props {
  subscriptions: SubscriptionItem[];
  activeTv: TvDeviceItem | null;
  queueRevision: number;
  onOpenTitle: (source: string, mediaType: string, externalId: string) => void;
  onQueueChanged: () => void;
  onNavigateHash: (hash: string) => void;
}

const COMING_BUCKETS: { key: string; label: string }[] = [
  { key: "this_week", label: "This Week" },
  { key: "next_week", label: "Next Week" },
  { key: "later_this_month", label: "Later This Month" },
  { key: "coming_soon", label: "Coming Soon" },
];

const RELEASE_KIND_META: Record<string, { label: string; cls: string }> = {
  series_premiere: {
    label: "Series Premiere",
    cls: "bg-emerald-500/20 border-emerald-400/50 text-emerald-200",
  },
  season_premiere: {
    label: "Season Premiere",
    cls: "bg-cyan-500/20 border-cyan-400/50 text-cyan-200",
  },
  movie_release: {
    label: "New Movie",
    cls: "bg-violet-500/20 border-violet-400/50 text-violet-200",
  },
  returning_episode: {
    label: "New Episode",
    cls: "bg-slate-800 border-slate-600 text-slate-300",
  },
};

function formatReleasePill(iso: string): string {
  if (!iso) return "TBD";
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) return iso;
  const d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function formatTickerTime(iso: string): string {
  if (!iso) return "TBD";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  return new Date(ts).toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const GENRE_OPTIONS = [
  "",
  "Drama",
  "Comedy",
  "Sci-Fi & Fantasy",
  "Action & Adventure",
  "Crime",
  "Mystery",
  "Thriller",
  "Documentary",
  "Animation",
];

export const DiscoverPage: React.FC<Props> = ({
  subscriptions,
  activeTv,
  queueRevision,
  onOpenTitle,
  onQueueChanged,
  onNavigateHash,
}) => {
  const [discoverMode, setDiscoverMode] = useState<"browse" | "coming" | "theaters" | "lists">("browse");
  const [comingDays, setComingDays] = useState<number>(45);
  const [premieresOnly, setPremieresOnly] = useState<boolean>(false);
  const [theaterFilter, setTheaterFilter] = useState<"all" | "now" | "soon">("all");
  const [theaterGenre, setTheaterGenre] = useState<string>("");

  const [service, setService] = useState("all");
  const [mediaType, setMediaType] = useState("all");
  const [genre, setGenre] = useState("");
  const [sortBy, setSortBy] = useState("popularity");
  const [searchInput, setSearchInput] = useState("");
  const [activeSearch, setActiveSearch] = useState("");

  const [items, setItems] = useState<TitleSummary[]>([]);
  const [queueItems, setQueueItems] = useState<QueueItem[]>([]);
  const [comingData, setComingData] = useState<ComingSoonResponse | null>(null);
  const [theatersData, setTheatersData] = useState<InTheatersResponse | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerMood, setPickerMood] = useState("");
  const [pickerFormat, setPickerFormat] = useState<"any" | "quick_tv" | "movie" | "series">("any");
  const [pickerSubsOnly, setPickerSubsOnly] = useState(true);
  const [pickerIncludeQueue, setPickerIncludeQueue] = useState(true);
  const [pickerSeed, setPickerSeed] = useState(0);
  const [pickerMsg, setPickerMsg] = useState<string | null>(null);
  const [catalogMode, setCatalogMode] = useState<string | null>(null);
  const [hasTmdbKey, setHasTmdbKey] = useState<boolean | null>(null);
  const [sportsEvents, setSportsEvents] = useState<SportsEventItem[]>([]);
  const [selectedGame, setSelectedGame] = useState<{
    league: string;
    eventId: string;
  } | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const loadData = useCallback(
    async (force = false) => {
      if (discoverMode === "lists") {
        setLoading(false);
        return;
      }
      setLoading(true);
      setErr(null);
      try {
        if (discoverMode === "theaters") {
          const [tRes, spRes] = await Promise.all([
            watchroomApi.getInTheaters(force),
            watchroomApi.getMyTeamsSports(14, force).catch(() => null),
          ]);
          setTheatersData(tRes);
          setHasTmdbKey(tRes.has_tmdb_key);
          if (spRes) setSportsEvents([...spRes.live_games, ...spRes.upcoming_games]);
        } else if (discoverMode === "coming") {
          const [cRes, spRes] = await Promise.all([
            watchroomApi.getComingSoon({
              days: comingDays,
              service,
              media_type: mediaType,
              force,
            }),
            watchroomApi.getMyTeamsSports(14, force).catch(() => null),
          ]);
          setComingData(cRes);
          setCatalogMode(cRes.catalog_mode);
          setHasTmdbKey(cRes.has_tmdb_key);
          if (spRes) setSportsEvents([...spRes.live_games, ...spRes.upcoming_games]);
        } else if (activeSearch.trim()) {
          const [sRes, spRes] = await Promise.all([
            watchroomApi.search(activeSearch.trim(), mediaType),
            watchroomApi.getMyTeamsSports(14, force).catch(() => null),
          ]);
          setItems(sRes.items);
          setCatalogMode(sRes.catalog_mode);
          if (spRes) setSportsEvents([...spRes.live_games, ...spRes.upcoming_games]);
        } else {
          const [dRes, spRes] = await Promise.all([
            watchroomApi.discover({
              media_type: mediaType,
              service,
              genre,
              sort_by: sortBy,
              page: 1,
              force,
            }),
            watchroomApi.getMyTeamsSports(14, force).catch(() => null),
          ]);
          setItems(dRes.items);
          setCatalogMode(dRes.catalog_mode);
          setHasTmdbKey(dRes.has_tmdb_key);
          if (spRes) setSportsEvents([...spRes.live_games, ...spRes.upcoming_games]);
        }
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Failed to load catalog");
      } finally {
        setLoading(false);
      }
    },
    [discoverMode, comingDays, activeSearch, mediaType, service, genre, sortBy]
  );

  const enabledSubsKey = subscriptions
    .filter((s) => s.enabled)
    .map((s) => s.service_id)
    .sort()
    .join(",");

  useEffect(() => {
    if (
      service !== "all" &&
      subscriptions.length > 0 &&
      !subscriptions.some((s) => s.enabled && s.service_id === service)
    ) {
      setService("all");
    }
  }, [service, subscriptions]);

  useEffect(() => {
    void loadData(false);
  }, [loadData, queueRevision, enabledSubsKey]);

  useEffect(() => {
    let active = true;
    watchroomApi
      .getQueue()
      .then((res) => {
        if (active) setQueueItems(res);
      })
      .catch(() => {
        if (active) setQueueItems([]);
      });
    return () => {
      active = false;
    };
  }, [queueRevision]);

  const enabledSubs = useMemo(() => subscriptions.filter((s) => s.enabled), [subscriptions]);
  const enabledSubIds = useMemo(() => new Set(enabledSubs.map((s) => s.service_id)), [enabledSubs]);

  const tonightPicks = useMemo(() => {
    if (!pickerOpen) return [];
    type Candidate = {
      source: string;
      media_type: string;
      external_id: string;
      title: string;
      poster_url?: string | null;
      year?: string | null;
      rating?: number | null;
      services: string[];
      genres: string[];
      fromQueue: boolean;
      score: number;
    };
    const seen = new Set<string>();
    const pool: Candidate[] = [];

    const pushCand = (c: Candidate) => {
      const k = `${c.media_type}:${c.external_id}`;
      if (seen.has(k)) return;
      seen.add(k);
      pool.push(c);
    };

    if (pickerIncludeQueue) {
      for (const q of queueItems) {
        if (q.status === "completed" || q.media_type === "sports") continue;
        pushCand({
          source: q.source,
          media_type: q.media_type,
          external_id: q.external_id,
          title: q.title,
          poster_url: q.poster_url,
          year: q.year,
          rating: q.rating,
          services: q.services || [],
          genres: [],
          fromQueue: true,
          score: (q.status === "watching" ? 30 : 20) + Number(q.rating ?? 7),
        });
      }
    }

    for (const it of items) {
      pushCand({
        source: it.source,
        media_type: it.media_type,
        external_id: it.external_id,
        title: it.title,
        poster_url: it.poster_url,
        year: it.year,
        rating: it.rating,
        services: it.services || [],
        genres: it.genres || [],
        fromQueue: Boolean(it.in_queue),
        score: (it.in_queue ? 14 : 0) + Number(it.rating ?? 6.5),
      });
    }

    const filtered = pool.filter((c) => {
      if (pickerFormat === "movie" && c.media_type !== "movie") return false;
      if ((pickerFormat === "quick_tv" || pickerFormat === "series") && c.media_type !== "tv") {
        return false;
      }
      if (pickerMood) {
        const moodLow = pickerMood.toLowerCase();
        // Queue items may not carry genre tags — keep them only when genre is known to match or empty
        if (c.genres.length > 0 && !c.genres.some((g) => g.toLowerCase().includes(moodLow) || moodLow.includes(g.toLowerCase()))) {
          return false;
        }
        if (c.genres.length === 0 && !c.fromQueue) return false;
      }
      if (pickerSubsOnly && enabledSubIds.size > 0 && c.services.length > 0) {
        if (!c.services.some((sid) => enabledSubIds.has(sid))) return false;
      }
      return true;
    });

    const ranked = [...filtered].sort((a, b) => b.score - a.score);
    if (ranked.length <= 3) return ranked;
    const offset = (pickerSeed * 3) % ranked.length;
    const out: Candidate[] = [];
    for (let i = 0; i < 3; i += 1) {
      out.push(ranked[(offset + i) % ranked.length]);
    }
    return out;
  }, [pickerOpen, pickerIncludeQueue, pickerFormat, pickerMood, pickerSubsOnly, pickerSeed, queueItems, items, enabledSubIds]);

  const handleLaunchPick = async (title: string, services: string[]) => {
    setPickerMsg(null);
    const matchedSvc = services.find((sid) => enabledSubIds.has(sid)) || services[0];
    if (activeTv && matchedSvc) {
      try {
        const res = await watchroomApi.launchTvApp(activeTv.id, matchedSvc);
        setPickerMsg(res.message || `Launched ${serviceLabel(matchedSvc)} on ${activeTv.name}`);
        return;
      } catch (e) {
        setPickerMsg(e instanceof Error ? e.message : "Could not launch on TV");
        return;
      }
    }
    const sub = subscriptions.find((s) => s.service_id === matchedSvc);
    if (sub?.web_url) {
      openStreamWindow(sub.web_url);
      setPickerMsg(`Opened ${sub.name} for "${title}"`);
    } else {
      setPickerMsg(`Select a TV in TV Remotes or enable a matching streaming service.`);
    }
  };

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setDiscoverMode("browse");
    setActiveSearch(searchInput.trim());
  };

  const handleQuickQueue = async (
    e: React.MouseEvent,
    item: {
      source: string;
      media_type: string;
      external_id: string;
      title: string;
      poster_url?: string | null;
      backdrop_url?: string | null;
      overview?: string | null;
      year?: string | null;
      release_date?: string | null;
      rating?: number | null;
      services: string[];
      in_queue?: boolean;
      queue_status?: string | null;
    }
  ) => {
    e.stopPropagation();
    try {
      if (item.in_queue) {
        const qList = await watchroomApi.getQueue();
        const existing = qList.find(
          (q) =>
            q.source === item.source &&
            q.media_type === item.media_type &&
            String(q.external_id) === String(item.external_id)
        );
        if (existing) {
          await watchroomApi.deleteQueue(existing.id);
          onQueueChanged();
          return;
        }
      }
      await watchroomApi.upsertQueue({
        source: item.source,
        media_type: item.media_type,
        external_id: item.external_id,
        title: item.title,
        poster_url: item.poster_url,
        backdrop_url: item.backdrop_url,
        overview: item.overview,
        year: item.year || item.release_date?.slice(0, 4) || null,
        rating: item.rating,
        services: item.services,
        status: "want",
      });
      onQueueChanged();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to update queue");
    }
  };

  const visibleComingItems: ComingSoonItem[] = (comingData?.items ?? []).filter((it) =>
    premieresOnly ? it.release_kind !== "returning_episode" : true
  );

  const theaterGenres = Array.from(
    new Set(
      [...(theatersData?.now_playing ?? []), ...(theatersData?.opening_soon ?? [])].flatMap(
        (m) => m.genres || []
      )
    )
  ).sort();

  const matchesTheaterGenre = (m: TheaterMovieItem) =>
    !theaterGenre || (m.genres || []).includes(theaterGenre);

  const visibleNowPlaying =
    theaterFilter === "soon" ? [] : (theatersData?.now_playing ?? []).filter(matchesTheaterGenre);
  const visibleOpeningSoon =
    theaterFilter === "now" ? [] : (theatersData?.opening_soon ?? []).filter(matchesTheaterGenre);

  const renderSkeletonGrid = () => (
    <div
      className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5"
      aria-busy="true"
      aria-label="Loading catalog"
    >
      {Array.from({ length: 12 }).map((_, idx) => (
        <div
          key={`sk-${idx}`}
          className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden animate-pulse"
        >
          <div className="aspect-[2/3] bg-slate-800/70" />
          <div className="p-2.5 space-y-2">
            <div className="h-3 bg-slate-800 rounded w-4/5" />
            <div className="h-2.5 bg-slate-800/80 rounded w-1/2" />
          </div>
        </div>
      ))}
    </div>
  );

  const renderTheaterCard = (item: TheaterMovieItem) => (
    <div
      key={`theater-${item.external_id}`}
      onClick={() => onOpenTitle("tmdb", "movie", item.external_id)}
      className="group cursor-pointer bg-[#0d1424] hover:bg-slate-900 border border-slate-800 hover:border-amber-500/45 rounded-xl overflow-hidden flex flex-col justify-between transition"
    >
      <div className="relative aspect-[2/3] bg-slate-900 overflow-hidden">
        {item.poster_url ? (
          <img
            src={item.poster_url}
            alt={item.title}
            className="w-full h-full object-cover group-hover:scale-[1.03] transition duration-300"
          />
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center gap-1 text-slate-600 p-3 text-center">
            <Film className="w-6 h-6" />
            <span className="text-xs">{item.title}</span>
          </div>
        )}

        <div className="absolute top-2 left-2 flex flex-col gap-1">
          {item.rating != null && item.rating > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-slate-950/90 border border-slate-700 text-[10px] font-bold text-amber-300 tabular-nums">
              ★ {item.rating.toFixed(1)}
            </span>
          )}
          {item.release_date && (
            <span className="px-1.5 py-0.5 rounded bg-slate-950/90 border border-amber-500/45 text-[10px] font-bold text-amber-200 tabular-nums">
              {formatReleasePill(item.release_date)}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={(e) => void handleQuickQueue(e, item)}
          title={
            item.in_queue
              ? `Remove from queue (currently ${item.queue_status || "queued"})`
              : "Add to Want to Watch"
          }
          className={`absolute top-2 right-2 p-1.5 rounded-lg border transition ${
            item.in_queue
              ? "bg-emerald-500/90 border-emerald-300 text-slate-950"
              : "bg-slate-950/80 hover:bg-amber-500 border-slate-700 text-slate-200 hover:text-slate-950"
          }`}
        >
          {item.in_queue ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
        </button>
      </div>

      <div className="p-2.5 space-y-2">
        <div className="space-y-0.5">
          <div className="text-xs font-semibold text-slate-100 line-clamp-1">{item.title}</div>
          <div className="flex items-center justify-between gap-1 text-[10px] text-slate-500">
            <span className="line-clamp-1">{item.genres.slice(0, 2).join(" · ") || "Theatrical"}</span>
            <span className="shrink-0">{item.release_date || item.year || "—"}</span>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5" onClick={(e) => e.stopPropagation()}>
          <button
            type="button"
            onClick={() => openStreamWindow(item.showtimes_url)}
            title="Find local showtimes"
            className="inline-flex items-center justify-center gap-1 px-2 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-[10px] font-semibold transition"
          >
            <Ticket className="w-3 h-3" />
            <span>Showtimes</span>
          </button>
          <button
            type="button"
            onClick={() => openStreamWindow(item.fandango_url)}
            title="View on Fandango"
            className="inline-flex items-center justify-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 text-[10px] font-medium transition"
          >
            <ExternalLink className="w-3 h-3" />
            <span>Fandango</span>
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="space-y-5">
      {/* Free TMDB Key Callout when in keyless mode */}
      {discoverMode !== "theaters" && hasTmdbKey === false && catalogMode === "tvmaze" && (
        <div className="bg-violet-500/10 border border-violet-500/35 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-violet-200">
            <Sparkles className="w-4 h-4 text-violet-400 shrink-0" />
            <span>
              Running in <strong>keyless TVMaze mode</strong> (TV shows &amp; streaming schedule). Add a
              free personal <strong>TMDB API key</strong> in System Settings to unlock movies, official
              trailers, and full JustWatch-powered US availability across all {subscriptions.length || 12}{" "}
              subscriptions.
            </span>
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/system")}
            className="px-3 py-1 rounded-lg bg-violet-500/25 hover:bg-violet-500/35 border border-violet-500/50 text-violet-100 font-semibold shrink-0"
          >
            Add TMDB Key
          </button>
        </div>
      )}

      {/* Search & Service Filter Controls */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setDiscoverMode("browse")}
                className={`px-3 py-1.5 rounded-md font-semibold transition ${
                  discoverMode === "browse"
                    ? "bg-violet-500/20 text-violet-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Browse Catalog
              </button>
              <button
                type="button"
                onClick={() => {
                  setDiscoverMode("coming");
                  setActiveSearch("");
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold transition ${
                  discoverMode === "coming"
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Calendar className="w-3.5 h-3.5" />
                <span>Coming Soon</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setDiscoverMode("theaters");
                  setActiveSearch("");
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold transition ${
                  discoverMode === "theaters"
                    ? "bg-amber-500/20 text-amber-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Ticket className="w-3.5 h-3.5" />
                <span>In Theaters</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setDiscoverMode("lists");
                  setActiveSearch("");
                }}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold transition ${
                  discoverMode === "lists"
                    ? "bg-amber-500/20 text-amber-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Award className="w-3.5 h-3.5" />
                <span>Curated Lists</span>
              </button>
            </div>

            {discoverMode === "browse" && (
              <form onSubmit={handleSearchSubmit} className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={searchInput}
                    onChange={(e) => {
                      setSearchInput(e.target.value);
                      if (!e.target.value.trim() && activeSearch) {
                        setActiveSearch("");
                      }
                    }}
                    placeholder="Search shows or movies..."
                    className="w-56 sm:w-64 pl-9 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-violet-500"
                  />
                </div>
                <button
                  type="submit"
                  className="px-3 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-violet-200 text-xs font-semibold"
                >
                  Search
                </button>
                {activeSearch && (
                  <button
                    type="button"
                    onClick={() => {
                      setSearchInput("");
                      setActiveSearch("");
                    }}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 text-slate-300 text-xs"
                  >
                    Clear
                  </button>
                )}
              </form>
            )}
          </div>

          {discoverMode !== "lists" && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {discoverMode === "theaters" ? (
              <>
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5">
                  {(
                    [
                      { key: "all", label: "All" },
                      { key: "now", label: "Now Playing" },
                      { key: "soon", label: "Opening Soon" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.key}
                      type="button"
                      onClick={() => setTheaterFilter(opt.key)}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
                        theaterFilter === opt.key
                          ? "bg-slate-700 text-slate-100"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>

                <select
                  value={theaterGenre}
                  onChange={(e) => setTheaterGenre(e.target.value)}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
                >
                  <option value="">All Genres</option>
                  {theaterGenres.map((g) => (
                    <option key={g} value={g}>
                      {g}
                    </option>
                  ))}
                </select>
              </>
            ) : (
              <>
                <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5">
                  {(["all", "tv", "movie"] as const).map((mt) => (
                    <button
                      key={mt}
                      type="button"
                      onClick={() => setMediaType(mt)}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-medium capitalize transition ${
                        mediaType === mt ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {mt === "all" ? "All" : mt === "tv" ? "Series" : "Movies"}
                    </button>
                  ))}
                </div>

                {discoverMode === "browse" ? (
                  <>
                    <select
                      value={genre}
                      onChange={(e) => setGenre(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
                    >
                      <option value="">All Genres</option>
                      {GENRE_OPTIONS.filter(Boolean).map((g) => (
                        <option key={g} value={g}>
                          {g}
                        </option>
                      ))}
                    </select>

                    <select
                      value={sortBy}
                      onChange={(e) => setSortBy(e.target.value)}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
                    >
                      <option value="popularity">Trending</option>
                      <option value="rating">Top Rated</option>
                      <option value="newest">Newest</option>
                    </select>
                  </>
                ) : (
                  <>
                    <select
                      value={comingDays}
                      onChange={(e) => setComingDays(Number(e.target.value))}
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
                    >
                      <option value={30}>Next 30 Days</option>
                      <option value={45}>Next 45 Days</option>
                      <option value={60}>Next 60 Days</option>
                    </select>

                    <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={premieresOnly}
                        onChange={(e) => setPremieresOnly(e.target.checked)}
                        className="rounded border-slate-700 bg-slate-950"
                      />
                      <span>Premieres Only</span>
                    </label>
                  </>
                )}
              </>
            )}

            <button
              type="button"
              disabled={loading}
              onClick={() => void loadData(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-medium disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
          )}
        </div>

        {/* Service Filter Pills */}
        {discoverMode !== "theaters" && discoverMode !== "lists" && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setService("all")}
              className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition ${
                service === "all"
                  ? "bg-violet-500/20 border-violet-500/50 text-violet-200 font-semibold"
                  : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
              }`}
            >
              All My Subs ({enabledSubs.length})
            </button>
            {enabledSubs.map((s) => (
              <button
                key={s.service_id}
                type="button"
                onClick={() => setService(s.service_id)}
                className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition ${
                  service === s.service_id
                    ? serviceBadgeCls(s.service_id)
                    : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
                }`}
              >
                {s.name}
              </button>
            ))}
          </div>
        )}
      </div>

      {err && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {err}
        </div>
      )}

      {/* 1-Click Tonight Picker Bar (Browse mode) */}
      {discoverMode === "browse" && (
        <div className="bg-[#0d1424] border border-violet-500/30 rounded-xl p-3 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-violet-200 font-bold">
                <Sparkles className="w-3.5 h-3.5 text-violet-400" />
                Tonight Picker
              </span>
              <select
                value={pickerMood}
                onChange={(e) => {
                  setPickerMood(e.target.value);
                  setPickerSeed(0);
                }}
                aria-label="Mood or genre"
                className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 text-xs"
              >
                <option value="">Any Mood</option>
                {GENRE_OPTIONS.filter(Boolean).map((g) => (
                  <option key={g} value={g}>
                    {g}
                  </option>
                ))}
              </select>
              <select
                value={pickerFormat}
                onChange={(e) => {
                  setPickerFormat(e.target.value as "any" | "quick_tv" | "movie" | "series");
                  setPickerSeed(0);
                }}
                aria-label="Format or runtime"
                className="px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 text-xs"
              >
                <option value="any">Any Length</option>
                <option value="quick_tv">Quick TV (&le;45m)</option>
                <option value="movie">Movie Night</option>
                <option value="series">Series Binge</option>
              </select>
              <button
                type="button"
                onClick={() => {
                  setPickerSubsOnly((v) => !v);
                  setPickerSeed(0);
                }}
                className={`px-2 py-1 rounded-lg border text-[11px] font-medium transition ${
                  pickerSubsOnly
                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                    : "bg-slate-950 border-slate-800 text-slate-400"
                }`}
              >
                My Subs Only
              </button>
              <button
                type="button"
                onClick={() => {
                  setPickerIncludeQueue((v) => !v);
                  setPickerSeed(0);
                }}
                className={`px-2 py-1 rounded-lg border text-[11px] font-medium transition ${
                  pickerIncludeQueue
                    ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                    : "bg-slate-950 border-slate-800 text-slate-400"
                }`}
              >
                Pull from Queue
              </button>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => {
                  setPickerOpen(true);
                  setPickerMsg(null);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-bold text-xs transition"
              >
                <Sparkles className="w-3.5 h-3.5" />
                Pick 3 Tonight
              </button>
              {pickerOpen && (
                <>
                  <button
                    type="button"
                    onClick={() => setPickerSeed((s) => s + 1)}
                    title="Shuffle 3 different picks"
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs transition"
                  >
                    <Dices className="w-3.5 h-3.5 text-cyan-300" />
                    Shuffle
                  </button>
                  <button
                    type="button"
                    onClick={() => setPickerOpen(false)}
                    className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-400 text-xs"
                  >
                    Hide
                  </button>
                </>
              )}
            </div>
          </div>

          {pickerMsg && <div className="text-[11px] text-cyan-300 px-0.5">{pickerMsg}</div>}

          {pickerOpen && (
            tonightPicks.length === 0 ? (
              <div className="text-xs text-slate-400 py-2">
                No picks match those filters right now. Try switching to Any Mood or toggling My Subs Only.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5 pt-1">
                {tonightPicks.map((p) => {
                  const matchedSvc = p.services.find((sid) => enabledSubIds.has(sid)) || p.services[0];
                  return (
                    <div
                      key={`${p.media_type}:${p.external_id}`}
                      className="flex gap-2.5 p-2.5 rounded-xl bg-slate-950/80 border border-slate-800 hover:border-violet-500/45 transition"
                    >
                      <button
                        type="button"
                        onClick={() => onOpenTitle(p.source, p.media_type, p.external_id)}
                        className="w-12 h-[72px] rounded-lg overflow-hidden bg-slate-900 shrink-0"
                      >
                        {p.poster_url ? (
                          <img
                            src={p.poster_url}
                            alt={p.title}
                            onError={(e) => {
                              (e.currentTarget as HTMLImageElement).style.display = "none";
                            }}
                            className="w-full h-full object-cover"
                          />
                        ) : (
                          <div className="w-full h-full flex items-center justify-center text-slate-600">
                            <Film className="w-4 h-4" />
                          </div>
                        )}
                      </button>
                      <div className="flex-1 min-w-0 flex flex-col justify-between gap-1.5">
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-slate-100 truncate" title={p.title}>
                            {p.title}
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-0.5 text-[10px] text-slate-400 tabular-nums">
                            <span>{p.media_type === "movie" ? "Movie" : "TV"}</span>
                            {p.year && <span>· {String(p.year).slice(0, 4)}</span>}
                            {p.rating != null && p.rating > 0 && (
                              <span className="text-amber-300">· ★ {p.rating.toFixed(1)}</span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-1">
                            {p.fromQueue && (
                              <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 text-[9.5px] font-semibold">
                                From Queue
                              </span>
                            )}
                            {matchedSvc && (
                              <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold ${serviceBadgeCls(matchedSvc)}`}>
                                {serviceLabel(matchedSvc)}
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="flex items-center gap-1.5 text-[10.5px]">
                          <button
                            type="button"
                            onClick={() => onOpenTitle(p.source, p.media_type, p.external_id)}
                            className="px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-200 font-medium"
                          >
                            Details
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleLaunchPick(p.title, p.services)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 font-semibold"
                          >
                            {activeTv ? <Tv className="w-3 h-3" /> : <Play className="w-3 h-3" />}
                            {activeTv ? "Play on TV" : "Watch"}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          )}
        </div>
      )}

      {/* Upcoming Sports Ticker */}
      {sportsEvents.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-3.5 py-2 flex items-center justify-between gap-3 text-xs">
            <button
              type="button"
              onClick={() => onNavigateHash("#/watchroom/sports")}
              className="shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/15 border border-amber-500/40 text-amber-200 font-semibold hover:bg-amber-500/25 transition"
            >
              <Trophy className="w-3.5 h-3.5 text-amber-400" />
              <span>Upcoming Sports ({sportsEvents.length})</span>
            </button>

            <div className="flex-1 min-w-0 overflow-hidden relative ticker-container">
              <div className="pointer-events-none absolute inset-y-0 left-0 w-4 bg-gradient-to-r from-[#0d1424] to-transparent z-10" />
              <div className="pointer-events-none absolute inset-y-0 right-0 w-4 bg-gradient-to-l from-[#0d1424] to-transparent z-10" />
              <div
                className="animate-ticker items-center"
                style={
                  {
                    "--ticker-duration": `${Math.max(24, Math.min(110, sportsEvents.length * 8))}s`,
                  } as React.CSSProperties
                }
              >
                {[0, 1].map((dup) => (
                  <div key={dup} className="flex items-center gap-5 pr-5 shrink-0">
                    {sportsEvents.map((ev) => {
                      const isLive = ev.state === "live";
                      const scoreStr =
                        isLive && ev.away && ev.home
                          ? `${ev.away.abbr || ev.away.short_name} ${ev.away.score ?? "-"} - ${
                              ev.home.abbr || ev.home.short_name
                            } ${ev.home.score ?? "-"}`
                          : ev.short_name;
                      return (
                        <button
                          key={`${dup}-${ev.league}-${ev.id}`}
                          type="button"
                          onClick={() => {
                            if (ev.is_racing) {
                              onNavigateHash("#/watchroom/sports");
                            } else {
                              setSelectedGame({ league: ev.league, eventId: ev.id });
                            }
                          }}
                          className="inline-flex items-center gap-1.5 whitespace-nowrap text-[11px] text-slate-300 hover:text-cyan-200 transition"
                        >
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-200 text-[9px] font-bold uppercase shrink-0">
                            {ev.league_name}
                          </span>
                          {isLive && (
                            <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/45 text-rose-200 text-[9px] font-bold uppercase shrink-0">
                              LIVE
                            </span>
                          )}
                          <span className="font-semibold text-slate-100">{scoreStr}</span>
                          <span className="text-slate-400">
                            · {isLive ? ev.status_detail : formatTickerTime(ev.start_time)}
                          </span>
                          {ev.broadcasts[0] && (
                            <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9px] text-cyan-300 font-semibold">
                              {ev.broadcasts[0]}
                            </span>
                          )}
                          <span className="text-slate-700 pl-2">•</span>
                        </button>
                      );
                    })}
                  </div>
                ))}
              </div>
            </div>

            <button
              type="button"
              onClick={() => onNavigateHash("#/watchroom/sports")}
              className="shrink-0 hidden sm:inline text-[11px] font-medium text-cyan-300 hover:text-cyan-200"
            >
              All Sports →
            </button>
          </div>
        </div>
      )}

      {/* Catalog Grid OR Coming Soon Guide OR In Theaters OR Curated Lists */}
      {discoverMode === "lists" ? (
        <CuratedListsPanel
          appId="watchroom"
          accent="violet"
          refreshKey={queueRevision}
          labels={{
            doneLabel: "Watched",
            activeLabel: "In Queue",
            availableLabel: "Streamable",
            itemUnit: "titles",
            primaryActionLabel: "+ Queue",
          }}
          onPrimaryAction={async (it: CuratedListItem) => {
            await watchroomApi.upsertQueue({
              source: "curated",
              media_type: it.sub_type === "movie" ? "movie" : "tv",
              external_id: `curated-${it.id}`,
              title: it.title,
              year: it.year || undefined,
              rating: it.score != null ? Number((it.score / 10).toFixed(1)) : undefined,
              services: it.platform_hint ? [it.platform_hint] : [],
              status: "want",
              notes: it.note || undefined,
            });
            onQueueChanged();
          }}
          onOpenMatched={(it: CuratedListItem) => {
            const meta = it.matched_meta || {};
            if (meta.external_id && meta.source && meta.source !== "curated") {
              onOpenTitle(
                String(meta.source),
                it.sub_type === "movie" ? "movie" : "tv",
                String(meta.external_id)
              );
            }
          }}
        />
      ) : discoverMode === "theaters" ? (
        <div className="space-y-5">
          {theatersData && !theatersData.has_tmdb_key ? (
            <div className="bg-amber-500/10 border border-amber-500/35 rounded-xl p-6 flex flex-wrap items-center justify-between gap-4 text-xs">
              <div className="space-y-1 max-w-2xl">
                <div className="inline-flex items-center gap-1.5 text-amber-200 font-semibold text-sm">
                  <Ticket className="w-4 h-4 text-amber-400" />
                  <span>TMDB API Key Required for US Theater Listings</span>
                </div>
                <p className="text-slate-300 leading-relaxed">
                  <strong>Now Playing</strong> and <strong>Opening Soon</strong> theatrical releases are
                  powered by your free personal TMDB API key (including trailers, cast, ratings, and
                  1-click Showtimes / Fandango links). Add your key in System Settings to unlock In Theaters.
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigateHash("#/system")}
                className="px-3.5 py-2 rounded-lg bg-amber-500/25 hover:bg-amber-500/35 border border-amber-500/50 text-amber-100 font-semibold shrink-0"
              >
                Add TMDB Key
              </button>
            </div>
          ) : (
            <>
              {loading && visibleNowPlaying.length === 0 && visibleOpeningSoon.length === 0 && renderSkeletonGrid()}

              {visibleNowPlaying.length > 0 && (
                <section className="space-y-2.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-slate-200">
                      <Ticket className="w-3.5 h-3.5 text-amber-400" />
                      <span>Now Playing in US Theaters ({visibleNowPlaying.length})</span>
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
                    {visibleNowPlaying.map(renderTheaterCard)}
                  </div>
                </section>
              )}

              {visibleOpeningSoon.length > 0 && (
                <section className="space-y-2.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-slate-200">
                      <Calendar className="w-3.5 h-3.5 text-amber-400" />
                      <span>Opening Soon in Theaters ({visibleOpeningSoon.length})</span>
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
                    {visibleOpeningSoon.map(renderTheaterCard)}
                  </div>
                </section>
              )}

              {!loading &&
                theatersData?.has_tmdb_key &&
                visibleNowPlaying.length === 0 &&
                visibleOpeningSoon.length === 0 && (
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
                    No theatrical releases matched the current filter.
                  </div>
                )}
            </>
          )}
        </div>
      ) : discoverMode === "coming" ? (
        <div className="space-y-5">
          {comingData && comingData.guides.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-cyan-300">
                <Newspaper className="w-4 h-4" />
                <span>Monthly Streaming Guides &amp; Release Roundups ({comingData.guides.length})</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                {comingData.guides.map((g, idx) => (
                  <a
                    key={`${g.link}-${idx}`}
                    href={g.link}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-800 text-xs transition"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="text-slate-100 font-medium line-clamp-1">{g.title}</div>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                        <span>{g.publisher}</span>
                        {g.services.map((sid) => (
                          <span
                            key={sid}
                            className={`px-1.5 py-0.5 rounded border font-semibold ${serviceBadgeCls(
                              sid
                            )}`}
                          >
                            {serviceLabel(sid)}
                          </span>
                        ))}
                      </div>
                    </div>
                    <ExternalLink className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                  </a>
                ))}
              </div>
            </div>
          )}

          {loading && visibleComingItems.length === 0 && renderSkeletonGrid()}

          {COMING_BUCKETS.map((bucket) => {
            const bucketItems = visibleComingItems.filter((it) => it.bucket === bucket.key);
            if (bucketItems.length === 0) return null;
            return (
              <section key={bucket.key} className="space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-slate-200">
                    <Calendar className="w-3.5 h-3.5 text-cyan-400" />
                    <span>
                      {bucket.label} ({bucketItems.length})
                    </span>
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
                  {bucketItems.map((item) => {
                    const kindMeta =
                      RELEASE_KIND_META[item.release_kind] ?? RELEASE_KIND_META.returning_episode;
                    return (
                      <div
                        key={`${item.source}-${item.media_type}-${item.external_id}-${item.release_date}`}
                        onClick={() => onOpenTitle(item.source, item.media_type, item.external_id)}
                        className="group cursor-pointer bg-[#0d1424] hover:bg-slate-900 border border-slate-800 hover:border-cyan-500/45 rounded-xl overflow-hidden flex flex-col justify-between transition"
                      >
                        <div className="relative aspect-[2/3] bg-slate-900 overflow-hidden">
                          {item.poster_url ? (
                            <img
                              src={item.poster_url}
                              alt={item.title}
                              className="w-full h-full object-cover group-hover:scale-[1.03] transition duration-300"
                            />
                          ) : (
                            <div className="w-full h-full flex flex-col items-center justify-center gap-1 text-slate-600 p-3 text-center">
                              <Film className="w-6 h-6" />
                              <span className="text-xs">{item.title}</span>
                            </div>
                          )}

                          <div className="absolute top-2 left-2 flex flex-col gap-1">
                            <span className="px-1.5 py-0.5 rounded bg-slate-950/90 border border-cyan-500/45 text-[10px] font-bold text-cyan-200 tabular-nums">
                              {formatReleasePill(item.release_date)}
                            </span>
                          </div>

                          <button
                            type="button"
                            onClick={(e) => void handleQuickQueue(e, item)}
                            title={
                              item.in_queue
                                ? `Remove from queue (currently ${item.queue_status || "queued"})`
                                : "Remind / Add to Want to Watch"
                            }
                            className={`absolute top-2 right-2 p-1.5 rounded-lg border transition ${
                              item.in_queue
                                ? "bg-emerald-500/90 border-emerald-300 text-slate-950"
                                : "bg-slate-950/80 hover:bg-cyan-500 border-slate-700 text-slate-200 hover:text-slate-950"
                            }`}
                          >
                            {item.in_queue ? (
                              <Check className="w-3.5 h-3.5" />
                            ) : (
                              <Bookmark className="w-3.5 h-3.5" />
                            )}
                          </button>

                          <div className="absolute bottom-2 left-2 right-2">
                            <span
                              className={`inline-block px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase ${kindMeta.cls}`}
                            >
                              {kindMeta.label}
                            </span>
                          </div>
                        </div>

                        <div className="p-2.5 space-y-1">
                          <div className="text-xs font-semibold text-slate-100 line-clamp-1">
                            {item.title}
                          </div>
                          {item.episode_label ? (
                            <div className="text-[10px] text-slate-400 line-clamp-1">
                              {item.episode_label}
                            </div>
                          ) : (
                            <div className="flex items-center justify-between text-[10px] text-slate-500">
                              <span>{item.media_type === "tv" ? "Series" : "Movie"}</span>
                              <span>{item.release_date}</span>
                            </div>
                          )}
                          {item.services.length > 0 && (
                            <div className="flex flex-wrap gap-1 pt-0.5">
                              {item.services.slice(0, 3).map((sid) => (
                                <span
                                  key={sid}
                                  className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${serviceBadgeCls(
                                    sid
                                  )}`}
                                >
                                  {serviceLabel(sid)}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            );
          })}

          {!loading && visibleComingItems.length === 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
              {mediaType === "movie" && catalogMode === "tvmaze"
                ? "Upcoming movies require a free TMDB API key in System Settings (#/system). Switch filter to Series or All for keyless upcoming TV premieres."
                : "No upcoming premieres found for this window and service filter."}
            </div>
          )}
        </div>
      ) : (
        <>
          {loading && items.length === 0 ? (
            renderSkeletonGrid()
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3.5">
              {items.map((item) => (
              <div
                key={`${item.source}-${item.media_type}-${item.external_id}`}
                onClick={() => onOpenTitle(item.source, item.media_type, item.external_id)}
                className="group cursor-pointer bg-[#0d1424] hover:bg-slate-900 border border-slate-800 hover:border-violet-500/45 rounded-xl overflow-hidden flex flex-col justify-between transition"
              >
                <div className="relative aspect-[2/3] bg-slate-900 overflow-hidden">
                  {item.poster_url ? (
                    <img
                      src={item.poster_url}
                      alt={item.title}
                      className="w-full h-full object-cover group-hover:scale-[1.03] transition duration-300"
                    />
                  ) : (
                    <div className="w-full h-full flex flex-col items-center justify-center gap-1 text-slate-600 p-3 text-center">
                      <Film className="w-6 h-6" />
                      <span className="text-xs">{item.title}</span>
                    </div>
                  )}

                  <div className="absolute top-2 left-2 flex flex-wrap gap-1">
                    {item.rating != null && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-950/85 border border-slate-700 text-[10px] font-bold text-amber-300 tabular-nums">
                        ★ {item.rating.toFixed(1)}
                      </span>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={(e) => void handleQuickQueue(e, item)}
                    title={
                      item.in_queue
                        ? `Remove from queue (currently ${item.queue_status || "queued"})`
                        : "Add to Watchlist"
                    }
                    className={`absolute top-2 right-2 p-1.5 rounded-lg border transition ${
                      item.in_queue
                        ? "bg-emerald-500/90 border-emerald-300 text-slate-950"
                        : "bg-slate-950/80 hover:bg-violet-500 border-slate-700 text-slate-200 hover:text-slate-950"
                    }`}
                  >
                    {item.in_queue ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
                  </button>
                </div>

                <div className="p-2.5 space-y-1.5">
                  <div className="text-xs font-semibold text-slate-100 line-clamp-1">{item.title}</div>
                  <div className="flex items-center justify-between text-[10px] text-slate-500">
                    <span>{item.media_type === "tv" ? "Series" : "Movie"}</span>
                    <span>{item.year || "—"}</span>
                  </div>
                  {item.services.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {item.services.slice(0, 3).map((sid) => (
                        <span
                          key={sid}
                          className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold ${serviceBadgeCls(
                            sid
                          )}`}
                        >
                          {serviceLabel(sid)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
            </div>
          )}

          {!loading && items.length === 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
              {mediaType === "movie" && catalogMode === "tvmaze"
                ? "Movies require a free TMDB API key in System Settings (#/system). Switch filter to Series or All for keyless TV discovery."
                : "No matching titles found for this filter."}
            </div>
          )}
        </>
      )}

      <GameCenterModal
        target={selectedGame}
        activeTv={activeTv}
        onClose={() => setSelectedGame(null)}
        onQueueChanged={onQueueChanged}
      />
    </div>
  );
};
