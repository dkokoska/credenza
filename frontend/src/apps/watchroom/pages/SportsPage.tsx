import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bookmark,
  Calendar,
  Check,
  CheckCircle2,
  Flag,
  Play,
  Plus,
  RefreshCw,
  Search,
  Star,
  Trophy,
  Tv,
  X,
} from "lucide-react";
import { openStreamWindow, serviceBadgeCls, serviceLabel, watchroomApi } from "../api";
import { GameCenterModal } from "../components/GameCenterModal";
import type {
  SportsCompetitor,
  SportsEventItem,
  SportsFavoriteItem,
  SportsLeagueInfo,
  SportsMyTeamsResponse,
  SportsScoreboardResponse,
  SportsTeamOption,
  SubscriptionItem,
  TvDeviceItem,
} from "../types";

interface Props {
  subscriptions: SubscriptionItem[];
  activeTv: TvDeviceItem | null;
  queueRevision?: number;
  onQueueChanged?: () => void;
}

const DEFAULT_LEAGUES: SportsLeagueInfo[] = [
  { id: "nhl", name: "NHL", short_name: "NHL", sport: "hockey", mode: "team" },
  { id: "mlb", name: "MLB", short_name: "MLB", sport: "baseball", mode: "team" },
  { id: "ncaafb", name: "NCAA Football", short_name: "NCAA FB", sport: "football", mode: "team" },
  { id: "ncaabb", name: "NCAA Basketball", short_name: "NCAA BB", sport: "basketball", mode: "team" },
  { id: "nfl", name: "NFL", short_name: "NFL", sport: "football", mode: "team" },
  { id: "usmnt", name: "USMNT", short_name: "USMNT", sport: "soccer", mode: "national" },
  { id: "uswnt", name: "USWNT", short_name: "USWNT", sport: "soccer", mode: "national" },
  { id: "indycar", name: "IndyCar Series", short_name: "IndyCar", sport: "racing", mode: "racing" },
];

function localIsoDate(offsetDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatGameTime(iso: string): string {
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

function formatCountdown(iso: string, nowMs: number): string | null {
  if (!iso) return null;
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return null;
  const diffMs = ts - nowMs;
  if (diffMs <= 0) return "Starting soon";
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 60) return `Starts in ${Math.max(1, mins)}m`;
  const hrs = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hrs < 24) return remMins > 0 ? `Starts in ${hrs}h ${remMins}m` : `Starts in ${hrs}h`;
  const dt = new Date(ts);
  const nowDt = new Date(nowMs);
  const tom = new Date(nowDt);
  tom.setDate(tom.getDate() + 1);
  if (dt.toDateString() === tom.toDateString()) {
    return `Tomorrow ${dt.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
  }
  if (hrs < 72) {
    return dt.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
  }
  return null;
}

function resolveEventChannelStatus(
  ev: SportsEventItem,
  enabledServiceIds: Set<string>
): { matchedEnabled: string[]; broadcasts: string[]; included: boolean } {
  const matchedEnabled = (ev.matched_services || []).filter(
    (sid) => enabledServiceIds.size === 0 || enabledServiceIds.has(sid)
  );
  return {
    matchedEnabled,
    broadcasts: ev.broadcasts || [],
    included: matchedEnabled.length > 0,
  };
}

const CompetitorRow: React.FC<{
  side?: SportsCompetitor | null;
  showScore: boolean;
}> = ({ side, showScore }) => {
  if (!side) return null;
  return (
    <div
      className={`flex items-center justify-between gap-2 text-xs ${
        side.is_favorite ? "text-slate-100 font-semibold" : "text-slate-300"
      }`}
    >
      <div className="flex items-center gap-2 min-w-0">
        {side.logo_url ? (
          <img
            src={side.logo_url}
            alt={side.abbr || side.short_name}
            className="w-5 h-5 object-contain shrink-0"
          />
        ) : (
          <div className="w-5 h-5 rounded-full bg-slate-800 border border-slate-700 flex items-center justify-center text-[9px] font-bold text-slate-400 shrink-0">
            {side.abbr?.slice(0, 3) || "?"}
          </div>
        )}
        <div className="flex items-center gap-1.5 min-w-0">
          {side.rank && (
            <span className="text-[10px] font-bold text-amber-300">#{side.rank}</span>
          )}
          <span className="truncate">{side.short_name || side.name}</span>
          {side.is_favorite && (
            <span title="Favorite team" className="text-amber-400 shrink-0">
              <Star className="w-3 h-3 fill-amber-400" />
            </span>
          )}
          {side.record && (
            <span className="text-[10px] text-slate-500 hidden sm:inline">({side.record})</span>
          )}
        </div>
      </div>

      {showScore && (
        <span
          className={`font-mono text-sm tabular-nums ${
            side.winner ? "text-emerald-300 font-bold" : "text-slate-200"
          }`}
        >
          {side.score ?? "-"}
        </span>
      )}
    </div>
  );
};

export const SportsPage: React.FC<Props> = ({
  subscriptions,
  activeTv,
  queueRevision = 0,
  onQueueChanged,
}) => {
  const [viewMode, setViewMode] = useState<"my_teams" | "scoreboard">("my_teams");
  const [leagueFilter, setLeagueFilter] = useState<string>("all");
  const [leagues, setLeagues] = useState<SportsLeagueInfo[]>(DEFAULT_LEAGUES);

  const [myTeamsData, setMyTeamsData] = useState<SportsMyTeamsResponse | null>(null);
  const [scoreboardData, setScoreboardData] = useState<SportsScoreboardResponse | null>(null);
  const [sbDate, setSbDate] = useState<string>(localIsoDate(0));
  const [top25Only, setTop25Only] = useState<boolean>(false);

  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tvMsg, setTvMsg] = useState<string | null>(null);
  const [tvErr, setTvErr] = useState<string | null>(null);

  const [showFavDrawer, setShowFavDrawer] = useState(false);
  const [pickerLeague, setPickerLeague] = useState<string>("nfl");
  const [pickerQuery, setPickerQuery] = useState<string>("");
  const [pickerTeams, setPickerTeams] = useState<SportsTeamOption[]>([]);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [selectedGame, setSelectedGame] = useState<{
    league: string;
    eventId: string;
  } | null>(null);
  const [queuedSportsMap, setQueuedSportsMap] = useState<Record<string, number>>({});
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  const enabledServiceIds = new Set(subscriptions.filter((s) => s.enabled).map((s) => s.service_id));
  const enabledSubsKey = Array.from(enabledServiceIds).sort().join(",");

  const loadQueuedSports = useCallback(async () => {
    try {
      const q = await watchroomApi.getQueue();
      const next: Record<string, number> = {};
      for (const item of q) {
        if (item.media_type === "sports" || item.source === "espn") {
          next[item.external_id] = item.id;
        }
      }
      setQueuedSportsMap(next);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    void loadQueuedSports();
  }, [loadQueuedSports, queueRevision]);

  useEffect(() => {
    watchroomApi
      .getSportsLeagues()
      .then((list) => {
        if (list.length > 0) setLeagues(list);
      })
      .catch(() => {
        // fallback already set
      });
  }, []);

  const loadMyTeams = useCallback(async (force = false) => {
    setLoading(true);
    setErr(null);
    try {
      const res = await watchroomApi.getMyTeamsSports(14, force);
      setMyTeamsData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not load tracked teams");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadScoreboard = useCallback(
    async (force = false) => {
      setLoading(true);
      setErr(null);
      try {
        const res = await watchroomApi.getSportsScoreboard({
          league: leagueFilter,
          date: sbDate,
          top25_only: top25Only,
          force,
        });
        setScoreboardData(res);
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Could not load scoreboard");
      } finally {
        setLoading(false);
      }
    },
    [leagueFilter, sbDate, top25Only]
  );

  useEffect(() => {
    if (viewMode === "my_teams") {
      void loadMyTeams(false);
    } else {
      void loadScoreboard(false);
      if (!myTeamsData) void loadMyTeams(false);
    }
  }, [viewMode, loadMyTeams, loadScoreboard, enabledSubsKey]);

  useEffect(() => {
    if (!showFavDrawer) return;
    let cancelled = false;
    setPickerLoading(true);
    const timer = window.setTimeout(() => {
      watchroomApi
        .getSportsTeams(pickerLeague, pickerQuery)
        .then((list) => {
          if (!cancelled) setPickerTeams(list);
        })
        .catch(() => {
          if (!cancelled) setPickerTeams([]);
        })
        .finally(() => {
          if (!cancelled) setPickerLoading(false);
        });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [showFavDrawer, pickerLeague, pickerQuery]);

  const handleLaunchTvService = async (serviceId: string) => {
    if (!activeTv) {
      setTvErr("Select or pair a Fire TV or Google TV Streamer in the sidebar first.");
      return;
    }
    setTvErr(null);
    setTvMsg(null);
    try {
      const res = await watchroomApi.launchTvApp(activeTv.id, serviceId);
      setTvMsg(res.message);
    } catch (e) {
      setTvErr(e instanceof Error ? e.message : "Could not launch app on TV");
    }
  };

  const handleAddFavorite = async (team: SportsTeamOption) => {
    try {
      await watchroomApi.addSportsFavorite(team);
      await loadMyTeams(false);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to follow team");
    }
  };

  const handleDeleteFavorite = async (favId: number) => {
    try {
      await watchroomApi.deleteSportsFavorite(favId);
      await loadMyTeams(false);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to remove favorite");
    }
  };

  const handleToggleQueueGame = async (ev: SportsEventItem) => {
    const extKey = `${ev.league}:${ev.id}`;
    const existingId = queuedSportsMap[extKey];
    if (existingId) {
      await watchroomApi.deleteQueue(existingId);
      setQueuedSportsMap((prev) => {
        const copy = { ...prev };
        delete copy[extKey];
        return copy;
      });
      onQueueChanged?.();
      return;
    }

    const favLogo =
      (ev.home?.is_favorite ? ev.home.logo_url : ev.away?.logo_url) ||
      ev.home?.logo_url ||
      ev.away?.logo_url ||
      null;
    const summaryParts = [
      ev.league_name,
      ev.state === "live" ? "LIVE" : formatGameTime(ev.start_time),
      ev.broadcasts.join(", "),
      ev.venue || "",
    ].filter(Boolean);

    const created = await watchroomApi.upsertQueue({
      source: "espn",
      media_type: "sports",
      external_id: extKey,
      title: ev.name,
      poster_url: favLogo,
      overview: summaryParts.join(" · "),
      year: ev.start_time,
      services: ev.matched_services,
      status: ev.state === "live" ? "watching" : "want",
      notes: ev.watch_url || ev.gamecast_url || "",
    });
    setQueuedSportsMap((prev) => ({ ...prev, [extKey]: created.id }));
    onQueueChanged?.();
  };

  const renderEventCard = (ev: SportsEventItem) => {
    const isLive = ev.state === "live";
    const isFinal = ev.state === "final";
    const showScore = isLive || isFinal;
    const primarySvc = ev.primary_service;

    return (
      <div
        key={`${ev.league}-${ev.id}`}
        className={`rounded-xl border p-3.5 space-y-2.5 transition ${
          isLive
            ? "bg-rose-500/5 border-rose-500/45"
            : ev.is_favorite
            ? "bg-[#0d1424] border-cyan-500/35"
            : "bg-[#0d1424] border-slate-800"
        }`}
      >
        <div className="flex items-center justify-between gap-2 text-[11px]">
          <div className="flex items-center gap-1.5">
            <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-semibold text-slate-200 uppercase">
              {ev.league_name}
            </span>
            {ev.is_favorite && (
              <span title="Favorite" className="text-amber-400">
                <Star className="w-3.5 h-3.5 fill-amber-400" />
              </span>
            )}
          </div>

          {isLive ? (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-500/20 border border-rose-500/45 text-rose-200 font-semibold">
              <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-pulse" />
              LIVE · {ev.status_detail || "In Progress"}
            </span>
          ) : isFinal ? (
            <span className="text-slate-400 font-medium">{ev.status_detail || "Final"}</span>
          ) : (
            <div className="flex items-center gap-1.5">
              {formatCountdown(ev.start_time, nowMs) && (
                <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 text-[10px] font-semibold tabular-nums">
                  {formatCountdown(ev.start_time, nowMs)}
                </span>
              )}
              <span className="text-slate-400 font-medium">{formatGameTime(ev.start_time)}</span>
            </div>
          )}
        </div>

        {ev.is_racing ? (
          <div className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-100">
              <Flag className="w-4 h-4 text-amber-400 shrink-0" />
              <span className="truncate">{ev.name}</span>
            </div>
            {ev.venue && <div className="text-[11px] text-slate-400 truncate">{ev.venue}</div>}
            {ev.leaders.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {ev.leaders.map((leader) => (
                  <span
                    key={leader}
                    className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-300"
                  >
                    {leader}
                  </span>
                ))}
              </div>
            )}
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setSelectedGame({ league: ev.league, eventId: ev.id })}
            title="Open GameCenter (box score, plays & video highlights)"
            className="w-full text-left space-y-1.5 hover:bg-slate-900/50 rounded-lg p-1 -m-1 transition"
          >
            <CompetitorRow side={ev.away} showScore={showScore} />
            <CompetitorRow side={ev.home} showScore={showScore} />
          </button>
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            {ev.broadcasts.length > 0 ? (
              ev.broadcasts.map((net) => (
                <span
                  key={net}
                  className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 font-medium"
                >
                  {net}
                </span>
              ))
            ) : (
              <span className="text-slate-500">Broadcast TBD</span>
            )}
            {ev.matched_services
              .filter((sid) => enabledServiceIds.size === 0 || enabledServiceIds.has(sid))
              .map((sid) => (
                <span
                  key={sid}
                  className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${serviceBadgeCls(
                    sid
                  )}`}
                >
                  {serviceLabel(sid)}
                </span>
              ))}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {!ev.is_racing && (
              <button
                type="button"
                onClick={() => setSelectedGame({ league: ev.league, eventId: ev.id })}
                title="Open in-app GameCenter (highlights, box score & plays)"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium transition"
              >
                <Activity className="w-3 h-3 text-cyan-400" />
                <span>GameCenter</span>
              </button>
            )}

            {ev.watch_url && (
              <button
                type="button"
                onClick={() => openStreamWindow(ev.watch_url!)}
                title="Play stream in pop-out browser window"
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-medium transition"
              >
                <Play className="w-3 h-3" />
                <span>Play</span>
              </button>
            )}

            {primarySvc && (
              <button
                type="button"
                onClick={() => void handleLaunchTvService(primarySvc)}
                title={
                  activeTv
                    ? `Launch ${serviceLabel(primarySvc)} on ${activeTv.name}`
                    : "Pair or select a TV in TV Remotes first"
                }
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-medium transition"
              >
                <Tv className="w-3 h-3" />
                <span>TV ({serviceLabel(primarySvc)})</span>
              </button>
            )}

            <button
              type="button"
              onClick={() => void handleToggleQueueGame(ev)}
              title={
                queuedSportsMap[`${ev.league}:${ev.id}`]
                  ? "Remove game from Queue"
                  : "Post game to Queue"
              }
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border font-medium transition ${
                queuedSportsMap[`${ev.league}:${ev.id}`]
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : "bg-violet-500/15 hover:bg-violet-500/25 border-violet-500/40 text-violet-200"
              }`}
            >
              {queuedSportsMap[`${ev.league}:${ev.id}`] ? (
                <Check className="w-3 h-3" />
              ) : (
                <Bookmark className="w-3 h-3" />
              )}
              <span>{queuedSportsMap[`${ev.league}:${ev.id}`] ? "Queued" : "+ Queue"}</span>
            </button>
          </div>
        </div>
      </div>
    );
  };

  const favorites: SportsFavoriteItem[] = myTeamsData?.favorites ?? [];
  const favKeySet = new Set(favorites.map((f) => `${f.league}:${f.team_id}`));

  const filterByLeague = (items: SportsEventItem[]) =>
    leagueFilter === "all" ? items : items.filter((e) => e.league === leagueFilter);

  const liveGames = filterByLeague(myTeamsData?.live_games ?? []);
  const upcomingGames = filterByLeague(myTeamsData?.upcoming_games ?? []);
  const recentResults = filterByLeague(myTeamsData?.recent_results ?? []);
  const teamCards =
    leagueFilter === "all"
      ? myTeamsData?.team_cards ?? []
      : (myTeamsData?.team_cards ?? []).filter((c) => c.league === leagueFilter);

  const activeErrors =
    viewMode === "my_teams" ? myTeamsData?.errors ?? [] : scoreboardData?.errors ?? [];

  return (
    <div className="space-y-4">
      {/* Top Sports Control Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setViewMode("my_teams")}
                className={`px-3 py-1.5 rounded-md font-semibold transition ${
                  viewMode === "my_teams"
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                My Teams ({favorites.length})
              </button>
              <button
                type="button"
                onClick={() => setViewMode("scoreboard")}
                className={`px-3 py-1.5 rounded-md font-semibold transition ${
                  viewMode === "scoreboard"
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                League Scoreboards
              </button>
            </div>

            <button
              type="button"
              onClick={() => setShowFavDrawer((v) => !v)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-amber-300 font-medium"
            >
              <Star className="w-3.5 h-3.5" />
              <span>Manage Teams</span>
            </button>
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() =>
              viewMode === "my_teams" ? void loadMyTeams(true) : void loadScoreboard(true)
            }
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* League Filter Pills */}
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <button
            type="button"
            onClick={() => setLeagueFilter("all")}
            className={`px-2.5 py-1 rounded-lg border font-medium transition ${
              leagueFilter === "all"
                ? "bg-violet-500/20 border-violet-400/60 text-violet-200"
                : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
          >
            All Sports
          </button>
          {leagues.map((lg) => (
            <button
              key={lg.id}
              type="button"
              onClick={() => setLeagueFilter(lg.id)}
              className={`px-2.5 py-1 rounded-lg border font-medium transition ${
                leagueFilter === lg.id
                  ? "bg-cyan-500/20 border-cyan-400/60 text-cyan-200"
                  : "bg-slate-900/70 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {lg.short_name}
            </button>
          ))}
        </div>

        {/* Scoreboard Date & Top 25 Controls */}
        {viewMode === "scoreboard" && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800 text-xs">
            {leagueFilter === "usmnt" || leagueFilter === "uswnt" || leagueFilter === "indycar" ? (
              <div className="flex items-center gap-1.5 text-slate-400">
                <Calendar className="w-3.5 h-3.5 text-cyan-400" />
                <span>
                  {leagueFilter === "indycar"
                    ? "Showing full season race calendar"
                    : "Showing full schedule (upcoming & recent)"}
                </span>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-slate-400 mr-1" />
                <button
                  type="button"
                  onClick={() => setSbDate(localIsoDate(-1))}
                  className="px-2.5 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                >
                  Yesterday
                </button>
                <button
                  type="button"
                  onClick={() => setSbDate(localIsoDate(0))}
                  className="px-2.5 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
                >
                  Today
                </button>
                <button
                  type="button"
                  onClick={() => setSbDate(localIsoDate(1))}
                  className="px-2.5 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
                >
                  Tomorrow
                </button>
                <input
                  type="date"
                  value={sbDate}
                  onChange={(e) => setSbDate(e.target.value)}
                  className="px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
                />
              </div>
            )}

            {(leagueFilter === "ncaafb" || leagueFilter === "ncaabb") && (
              <label className="inline-flex items-center gap-1.5 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={top25Only}
                  onChange={(e) => setTop25Only(e.target.checked)}
                  className="rounded border-slate-700 bg-slate-950"
                />
                <span>AP Top 25 Only</span>
              </label>
            )}
          </div>
        )}

        {/* Collapsible Favorite Teams Manager */}
        {showFavDrawer && (
          <div className="pt-3 border-t border-slate-800 space-y-3 text-xs">
            <div className="flex flex-wrap gap-1.5">
              {favorites.map((fav) => (
                <span
                  key={fav.id}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
                >
                  <span className="text-[10px] font-bold text-cyan-300 uppercase">
                    {fav.league_name}
                  </span>
                  <span>{fav.team_name}</span>
                  <button
                    type="button"
                    onClick={() => void handleDeleteFavorite(fav.id)}
                    title={`Unfollow ${fav.team_name}`}
                    className="text-slate-400 hover:text-rose-400"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5 items-start">
              <div className="md:col-span-3">
                <select
                  value={pickerLeague}
                  onChange={(e) => setPickerLeague(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                >
                  {leagues.map((lg) => (
                    <option key={lg.id} value={lg.id}>
                      {lg.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="md:col-span-9 space-y-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={pickerQuery}
                    onChange={(e) => setPickerQuery(e.target.value)}
                    placeholder={`Search ${
                      leagues.find((l) => l.id === pickerLeague)?.short_name ?? "league"
                    } teams to follow...`}
                    className="w-full pl-8 pr-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                  />
                </div>
                <div className="max-h-40 overflow-y-auto grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-1.5">
                  {pickerLoading ? (
                    <div className="text-slate-500 py-2">Loading teams...</div>
                  ) : (
                    pickerTeams.slice(0, 36).map((t) => {
                      const followed = favKeySet.has(`${t.league}:${t.team_id}`);
                      return (
                        <button
                          key={`${t.league}-${t.team_id}`}
                          type="button"
                          disabled={followed}
                          onClick={() => void handleAddFavorite(t)}
                          className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-800 text-left disabled:opacity-45"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            {t.logo_url && (
                              <img
                                src={t.logo_url}
                                alt={t.team_abbr}
                                className="w-4 h-4 object-contain shrink-0"
                              />
                            )}
                            <span className="truncate text-slate-200">{t.team_name}</span>
                          </div>
                          <span className="text-[10px] font-semibold text-cyan-300 shrink-0">
                            {followed ? (
                              "Added"
                            ) : (
                              <span className="inline-flex items-center gap-0.5">
                                <Plus className="w-3 h-3" /> Follow
                              </span>
                            )}
                          </span>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Favorite Teams Game-Day Spotlight Strip */}
      {(() => {
        const spotlight = [...(myTeamsData?.live_games ?? []), ...(myTeamsData?.upcoming_games ?? [])].slice(0, 6);
        if (spotlight.length === 0) return null;
        return (
          <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-1.5 font-bold text-slate-100">
                <Star className="w-3.5 h-3.5 text-amber-400 fill-amber-400" />
                <span>Favorite Teams Spotlight</span>
                <span className="text-[10.5px] font-medium text-slate-400 tabular-nums">
                  ({(myTeamsData?.live_games ?? []).length} live · {(myTeamsData?.upcoming_games ?? []).length} upcoming)
                </span>
              </div>
              <span className="text-[10px] text-slate-500">Live score &amp; active sub channel match</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
              {spotlight.map((ev) => {
                const isLive = ev.state === "live";
                const ch = resolveEventChannelStatus(ev, enabledServiceIds);
                const countdown = !isLive ? formatCountdown(ev.start_time, nowMs) : null;
                const primarySvc = ch.matchedEnabled[0] || ev.primary_service;
                return (
                  <div
                    key={`spot-${ev.league}-${ev.id}`}
                    className={`rounded-xl border p-3 space-y-2 ${
                      isLive
                        ? "bg-emerald-500/[0.06] border-emerald-500/45"
                        : "bg-slate-950/75 border-slate-800"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-[10px]">
                      <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-bold text-slate-200 uppercase">
                        {ev.league_name}
                      </span>
                      {isLive ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 font-bold">
                          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                          LIVE · {ev.status_detail || "In Progress"}
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 font-semibold tabular-nums">
                          {countdown || formatGameTime(ev.start_time)}
                        </span>
                      )}
                    </div>

                    {ev.is_racing ? (
                      <div className="text-xs font-semibold text-slate-100 truncate">{ev.name}</div>
                    ) : (
                      <div className="space-y-1">
                        <CompetitorRow side={ev.away} showScore={isLive} />
                        <CompetitorRow side={ev.home} showScore={isLive} />
                      </div>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1.5 border-t border-slate-800/80 text-[10px]">
                      <div className="flex flex-wrap items-center gap-1 min-w-0">
                        {ch.included ? (
                          ch.matchedEnabled.slice(0, 2).map((sid) => (
                            <span
                              key={sid}
                              className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 font-semibold"
                            >
                              ✓ On {serviceLabel(sid)}
                            </span>
                          ))
                        ) : ch.broadcasts.length > 0 ? (
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/35 text-amber-200 font-medium">
                            Network: {ch.broadcasts.slice(0, 2).join(", ")}
                          </span>
                        ) : (
                          <span className="text-slate-500">Broadcast TBD</span>
                        )}
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        {!ev.is_racing && (
                          <button
                            type="button"
                            onClick={() => setSelectedGame({ league: ev.league, eventId: ev.id })}
                            className="px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium"
                          >
                            GameCenter
                          </button>
                        )}
                        {primarySvc && (
                          <button
                            type="button"
                            onClick={() => void handleLaunchTvService(primarySvc)}
                            className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold"
                          >
                            <Tv className="w-2.5 h-2.5" />
                            TV
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })()}

      {/* Feedback & Errors */}
      {tvMsg && (
        <div className="flex items-center gap-2 px-3.5 py-2 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-xs text-emerald-300">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{tvMsg}</span>
        </div>
      )}
      {(tvErr || err) && (
        <div className="px-3.5 py-2 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {tvErr || err}
        </div>
      )}
      {activeErrors.length > 0 && (
        <div className="px-3.5 py-2 rounded-xl bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200">
          Partial feed notice: {activeErrors.slice(0, 3).join(" · ")}
        </div>
      )}

      {viewMode === "my_teams" ? (
        <div className="space-y-5">
          {/* Live Now */}
          {liveGames.length > 0 && (
            <section className="space-y-2.5">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-rose-300">
                <span className="w-2 h-2 rounded-full bg-rose-400 animate-pulse" />
                <span>Live Now ({liveGames.length})</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                {liveGames.map(renderEventCard)}
              </div>
            </section>
          )}

          {/* Upcoming Favorite Games */}
          <section className="space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold uppercase tracking-wider text-slate-200">
                Upcoming Favorite Games ({upcomingGames.length})
              </span>
              <span className="text-slate-500">Next 14 days + next scheduled per team</span>
            </div>
            {upcomingGames.length === 0 ? (
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-xs text-slate-500">
                {loading
                  ? "Fetching upcoming schedules..."
                  : "No upcoming games found for the selected filter."}
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                {upcomingGames.map(renderEventCard)}
              </div>
            )}
          </section>

          {/* Tracked Teams Summary Grid */}
          <section className="space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
              <Trophy className="w-3.5 h-3.5 text-amber-400" />
              <span>Tracked Teams ({teamCards.length})</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3">
              {teamCards.map((card) => (
                <div
                  key={card.favorite_id}
                  className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      {card.logo_url ? (
                        <img
                          src={card.logo_url}
                          alt={card.team_abbr}
                          className="w-6 h-6 object-contain shrink-0"
                        />
                      ) : (
                        <Flag className="w-5 h-5 text-amber-400 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-semibold text-slate-100 truncate">
                          {card.team_name}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {card.league_name}
                          {card.record ? ` · ${card.record}` : ""}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="pt-1.5 border-t border-slate-800/80 space-y-1 text-[11px]">
                    <div className="text-slate-300 truncate">
                      <span className="text-slate-500">Next: </span>
                      {card.next_game
                        ? `${card.next_game.short_name} · ${
                            card.next_game.state === "live"
                              ? "LIVE"
                              : formatGameTime(card.next_game.start_time)
                          }`
                        : "Offseason / TBD"}
                    </div>
                    {card.last_game && (
                      <div className="text-slate-400 truncate">
                        <span className="text-slate-500">Last: </span>
                        {card.last_game.away && card.last_game.home
                          ? `${card.last_game.away.abbr} ${card.last_game.away.score ?? "-"} - ${
                              card.last_game.home.abbr
                            } ${card.last_game.home.score ?? "-"}`
                          : card.last_game.short_name}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Recent Finals */}
          {recentResults.length > 0 && (
            <section className="space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Recent Finals ({recentResults.length})
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
                {recentResults.map(renderEventCard)}
              </div>
            </section>
          )}
        </div>
      ) : (
        <section className="space-y-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold uppercase tracking-wider text-slate-200">
              {leagueFilter === "all"
                ? "All Sports Scoreboard"
                : `${leagues.find((l) => l.id === leagueFilter)?.name ?? leagueFilter} Scoreboard`}
              {scoreboardData ? ` (${scoreboardData.events.length})` : ""}
            </span>
            <span className="text-slate-500">{sbDate}</span>
          </div>

          {!scoreboardData || scoreboardData.events.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
              {loading
                ? "Loading league scoreboard..."
                : "No scheduled events for this league/date."}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {scoreboardData.events.map(renderEventCard)}
            </div>
          )}
        </section>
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
