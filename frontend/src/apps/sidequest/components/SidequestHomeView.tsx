import React, { useCallback, useEffect, useState } from "react";
import {
  Award,
  BookOpen,
  Compass,
  ExternalLink,
  Gamepad2,
  HardDrive,
  Loader2,
  Newspaper,
  Play,
  RefreshCw,
  Sparkles,
  Wrench,
} from "lucide-react";
import { sidequestApi } from "../api";
import { SidequestGameArt } from "./SidequestGameArt";
import type {
  SidequestGameSummary,
  SidequestHubOverviewResponse,
  SidequestLibraryGameItem,
  SidequestNewsItem,
  SidequestPlayTonightResponse,
} from "../types";

interface Props {
  onOpenCompanionGame: (gameId: string, subTab?: string) => void;
  onOpenLibraryItem: (item: SidequestLibraryGameItem) => void;
  onNavigateHash: (hash: string) => void;
}

const STATUS_BADGE: Record<string, string> = {
  playing: "bg-emerald-500/15 border-emerald-500/40 text-emerald-200",
  next_up: "bg-amber-500/15 border-amber-500/40 text-amber-200",
  endless: "bg-sky-500/15 border-sky-500/40 text-sky-200",
  completed: "bg-violet-500/15 border-violet-500/40 text-violet-200",
  backlog: "bg-slate-800 border-slate-700 text-slate-300",
  shelved: "bg-slate-900 border-slate-800 text-slate-500",
};

const STATUS_LABEL: Record<string, string> = {
  playing: "Playing",
  next_up: "Next Up",
  endless: "Endless",
  completed: "Completed",
  backlog: "Backlog",
  shelved: "Shelved",
};

export const SidequestHomeView: React.FC<Props> = ({
  onOpenCompanionGame,
  onOpenLibraryItem,
  onNavigateHash,
}) => {
  const [overview, setOverview] = useState<SidequestHubOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // What Should I Play Tonight?
  const [mood, setMood] = useState("");
  const [installedOnly, setInstalledOnly] = useState(true);
  const [unplayedOnly, setUnplayedOnly] = useState(false);
  const [includeCuratedLists, setIncludeCuratedLists] = useState(true);
  const [tonightLoading, setTonightLoading] = useState(false);
  const [tonightErr, setTonightErr] = useState<string | null>(null);
  const [tonightRes, setTonightRes] = useState<SidequestPlayTonightResponse | null>(null);
  const [newsItems, setNewsItems] = useState<SidequestNewsItem[]>([]);
  const [newsLoading, setNewsLoading] = useState(false);

  const loadHubNews = useCallback(async (force = false) => {
    setNewsLoading(true);
    try {
      const res = await sidequestApi.getHubNews(6, force);
      setNewsItems(res.items || []);
    } catch {
      // Optional feed before library sync
    } finally {
      setNewsLoading(false);
    }
  }, []);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await sidequestApi.getHubOverview();
      setOverview(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load Sidequest Hub");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
    void loadHubNews(false);
  }, [loadOverview, loadHubNews]);

  const handleQuickSync = async () => {
    if (!overview) return;
    setSyncing(true);
    setErr(null);
    setNotice(null);
    try {
      if (overview.settings.has_steam_api_key && overview.settings.steam_id) {
        const res = await sidequestApi.syncSteamLibrary({});
        setNotice(
          `Synced ${res.total_owned} Steam games (${res.added} added, ${res.installed_detected} installed).`
        );
      } else {
        const res = await sidequestApi.syncLocalLibrary();
        setNotice(`Detected ${res.installed_detected} installed Steam games locally.`);
      }
      await loadOverview();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Steam sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handlePlayTonight = async (e: React.FormEvent) => {
    e.preventDefault();
    setTonightLoading(true);
    setTonightErr(null);
    try {
      const res = await sidequestApi.recommendPlayTonight({
        mood,
        installed_only: installedOnly,
        unplayed_only: unplayedOnly,
        include_curated_lists: includeCuratedLists,
      });
      setTonightRes(res);
    } catch (e2) {
      setTonightErr(e2 instanceof Error ? e2.message : "Could not run Play Tonight advisor");
    } finally {
      setTonightLoading(false);
    }
  };

  const configuredSteam = Boolean(
    overview?.settings.has_steam_api_key && overview?.settings.steam_id
  );

  return (
    <div className="space-y-5 text-xs">
      {/* Slim Hub Hero + Quick Sync */}
      <div className="bg-[#0d1424] border border-amber-500/25 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-400 to-yellow-600 text-slate-950 flex items-center justify-center shadow shrink-0">
            <Gamepad2 className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-lg font-extrabold text-slate-100 tracking-tight">
              Sidequest Game Hub
            </h1>
            <p className="text-[11px] text-slate-400">
              Full Steam catalog triage, Curated Canon lists, Wishlist radar &amp; deep interactive game atlases
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleQuickSync()}
            disabled={syncing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncing ? "animate-spin" : ""}`} />
            {configuredSteam ? "Sync Steam Catalog" : "Scan Installed Games"}
          </button>
          <button
            type="button"
            onClick={() => onNavigateHash("#/sidequest/library")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
          >
            <Wrench className="w-3.5 h-3.5 text-amber-400" />
            {configuredSteam ? "Organize Library" : "Connect Steam Account"}
          </button>
        </div>
      </div>

      {err && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
          {err}
        </div>
      )}
      {notice && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/10 border border-emerald-500/35 text-emerald-200">
          {notice}
        </div>
      )}

      {/* Slim KPI Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
        {[
          {
            label: "Owned Games",
            value: overview ? overview.owned_count.toLocaleString() : "—",
            sub: `${overview?.unplayed_count ?? 0} unplayed`,
            onClick: () => onNavigateHash("#/sidequest/library"),
          },
          {
            label: "Installed Now",
            value: overview ? overview.installed_count.toLocaleString() : "—",
            sub: "Ready to launch",
            onClick: () => onNavigateHash("#/sidequest/library"),
          },
          {
            label: "Playing / Next Up",
            value: overview
              ? `${overview.playing_count} / ${overview.next_up_count}`
              : "—",
            sub: `${overview?.completed_count ?? 0} completed`,
            onClick: () => onNavigateHash("#/sidequest/library"),
          },
          {
            label: "Hours Logged",
            value: overview ? `${overview.total_hours.toLocaleString()}h` : "—",
            sub: `${overview?.companion_count ?? 0} companion atlases`,
            onClick: () => onNavigateHash("#/sidequest/game"),
          },
          {
            label: "Wishlist Deals",
            value: overview ? overview.wishlist_on_sale_count.toLocaleString() : "—",
            sub: `of ${overview?.wishlist_count ?? 0} tracked`,
            onClick: () => onNavigateHash("#/sidequest/wishlist"),
          },
        ].map((kpi) => (
          <button
            key={kpi.label}
            type="button"
            onClick={kpi.onClick}
            className="bg-[#0d1424] hover:border-amber-500/40 border border-slate-800 rounded-xl p-3 text-left transition"
          >
            <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              {kpi.label}
            </div>
            <div className="text-lg font-extrabold text-slate-100 tabular-nums mt-0.5">
              {kpi.value}
            </div>
            <div className="text-[11px] text-slate-500">{kpi.sub}</div>
          </button>
        ))}
      </div>

      {/* What Should I Play Tonight? AI Advisor */}
      <div className="bg-[#0d1424] border border-amber-500/30 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-amber-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                What Should I Play Tonight?
              </h2>
              <p className="text-[11px] text-slate-400">
                Matches your owned backlog, installed games, session mood &amp; Curated PC Canon lists
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
            <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={installedOnly}
                onChange={(e) => setInstalledOnly(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-500"
              />
              <span>Installed only</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={unplayedOnly}
                onChange={(e) => setUnplayedOnly(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-500"
              />
              <span>Unplayed / Fresh (&lt;1h)</span>
            </label>
            <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={includeCuratedLists}
                onChange={(e) => setIncludeCuratedLists(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-amber-500"
              />
              <span>Include Curated Lists</span>
            </label>
          </div>
        </div>

        <form onSubmit={handlePlayTonight} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={mood}
            onChange={(e) => setMood(e.target.value)}
            placeholder="Mood or vibe (e.g. tight 1-hour roguelike run, deep story RPG, chill strategy)..."
            className="flex-1 min-w-[240px] px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <button
            type="submit"
            disabled={tonightLoading}
            className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            {tonightLoading && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
            {tonightLoading ? "Picking..." : "Pick Tonight"}
          </button>
        </form>

        {tonightErr && <div className="text-rose-400">{tonightErr}</div>}

        {tonightRes && (
          <div className="space-y-2.5 pt-1">
            <div className="text-amber-200 font-medium">{tonightRes.mood_summary}</div>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
              {tonightRes.picks.map((pick, i) => (
                <div
                  key={`${pick.library_id}-${i}`}
                  className="bg-slate-900/75 border border-slate-800 rounded-lg overflow-hidden flex flex-col justify-between"
                >
                  <div>
                    <div className="h-28 relative overflow-hidden bg-slate-950">
                      <SidequestGameArt
                        sources={[
                          pick.header_image_url,
                          pick.steam_appid
                            ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${pick.steam_appid}/header.jpg`
                            : "",
                        ]}
                        alt={pick.title}
                        className="w-full h-full"
                        fallbackLabel={pick.title}
                      />
                      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-slate-950/90 to-transparent" />
                      {pick.session_fit && (
                        <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded bg-slate-950/80 border border-amber-500/45 text-[10px] text-amber-200 font-semibold backdrop-blur-sm">
                          {pick.session_fit}
                        </span>
                      )}
                    </div>
                    <div className="p-3 space-y-1">
                      <div className="font-bold text-slate-100 leading-snug">{pick.title}</div>
                      <div className="text-[10px] text-slate-400">
                        {STATUS_LABEL[pick.status] || pick.status} · {pick.playtime_hours}h ·{" "}
                        {pick.installed ? "Installed" : "Steam Library"}
                      </div>
                      <p className="text-[11px] text-slate-300 leading-relaxed">{pick.reason}</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 px-3 pb-3 pt-1">
                    {pick.installed && pick.steam_appid && (
                      <a
                        href={`steam://run/${pick.steam_appid}`}
                        className="px-2.5 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold inline-flex items-center gap-1"
                      >
                        <Play className="w-3 h-3" /> Launch
                      </a>
                    )}
                    {pick.companion_game_id && (
                      <button
                        type="button"
                        onClick={() => onOpenCompanionGame(pick.companion_game_id, "overview")}
                        className="px-2.5 py-1 rounded bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 font-semibold"
                      >
                        Open Atlas
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Now Playing Shelf */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Play className="w-4 h-4 text-emerald-400" />
            <h2 className="text-sm font-bold text-slate-100">
              Now Playing &amp; Active Backlog Queue
            </h2>
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/sidequest/library")}
            className="text-[11px] text-amber-300 hover:text-amber-200 font-semibold"
          >
            View All Owned Games &rarr;
          </button>
        </div>

        {loading ? (
          <div className="py-6 text-center text-slate-500">Loading your games...</div>
        ) : overview && overview.now_playing.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5 gap-3">
            {overview.now_playing.map((it) => (
              <div
                key={it.id}
                onClick={() => onOpenLibraryItem(it)}
                className="bg-[#0d1424] hover:border-amber-500/45 border border-slate-800 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
              >
                <div>
                  <div className="h-32 bg-slate-900 relative overflow-hidden">
                    <SidequestGameArt
                      sources={[it.header_image_url, it.cover_image_url]}
                      alt={it.title}
                      className="w-full h-full"
                      imgClassName="w-full h-full object-cover opacity-90 group-hover:scale-[1.03] transition duration-300"
                      iconClassName="w-7 h-7 text-slate-600"
                      fallbackLabel={it.title}
                    />
                    <div className="pointer-events-none absolute inset-x-0 bottom-0 h-12 bg-gradient-to-t from-[#0d1424] via-[#0d1424]/40 to-transparent" />
                    <span
                      className={`absolute top-2 right-2 px-1.5 py-0.5 rounded border text-[10px] font-semibold backdrop-blur-sm ${
                        STATUS_BADGE[it.status] || STATUS_BADGE.backlog
                      }`}
                    >
                      {STATUS_LABEL[it.status] || it.status}
                    </span>
                  </div>
                  <div className="p-3 space-y-1">
                    <div className="font-bold text-slate-100 truncate group-hover:text-amber-300 transition">
                      {it.title}
                    </div>
                    <div className="text-[11px] text-slate-400 flex items-center justify-between">
                      <span>{it.playtime_hours}h played</span>
                      <span className={it.installed ? "text-emerald-300" : "text-slate-500"}>
                        {it.installed ? "Installed" : "Cloud"}
                      </span>
                    </div>
                    {(it.critic_score != null || it.ttb_normally_hr != null || it.achievements_pct != null) && (
                      <div className="flex flex-wrap items-center gap-1 pt-0.5 text-[10px] tabular-nums">
                        {it.critic_score != null && (
                          <span className="text-amber-300 font-semibold">C:{it.critic_score}</span>
                        )}
                        {it.ttb_normally_hr != null && (
                          <span className="text-cyan-300">~{it.ttb_normally_hr}h beat</span>
                        )}
                        {it.achievements_pct != null && (
                          <span className="text-emerald-300">{it.achievements_pct}% ach</span>
                        )}
                      </div>
                    )}
                  </div>
                </div>
                <div
                  className="px-3 pb-2.5 flex items-center justify-between gap-2"
                  onClick={(e) => e.stopPropagation()}
                >
                  {it.companion_game_id ? (
                    <button
                      type="button"
                      onClick={() => onOpenCompanionGame(it.companion_game_id, "map")}
                      className="text-[10px] font-semibold text-amber-300 hover:underline"
                    >
                      World Map &rarr;
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onOpenLibraryItem(it)}
                      className="text-[10px] text-slate-400 hover:text-slate-200"
                    >
                      Workspace &rarr;
                    </button>
                  )}
                  {it.installed && it.steam_appid && (
                    <a
                      href={`steam://run/${it.steam_appid}`}
                      className="px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-[10px] font-semibold text-emerald-200 inline-flex items-center gap-1"
                    >
                      <Play className="w-2.5 h-2.5" /> Play
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="font-semibold text-slate-200">
                Your Steam Library isn&apos;t synced yet
              </div>
              <p className="text-slate-400 text-[11px]">
                Connect your free Steam Web API Key + SteamID64 to import all owned games, hours, genres &amp; installed status, or scan local Steam folders without any key.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigateHash("#/sidequest/library")}
              className="px-3.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold"
            >
              Connect / Scan Steam &rarr;
            </button>
          </div>
        )}
      </section>

      {/* Deep Companion Atlases */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Compass className="w-4 h-4 text-amber-400" />
            <h2 className="text-sm font-bold text-slate-100">
              Interactive Companion Atlases
            </h2>
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/sidequest/lists")}
            className="inline-flex items-center gap-1 text-[11px] text-amber-300 hover:text-amber-200 font-semibold"
          >
            <Award className="w-3.5 h-3.5" /> Curated PC Lists &rarr;
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {(overview?.companion_games || []).map((g: SidequestGameSummary) => (
            <div
              key={g.id}
              onClick={() => onOpenCompanionGame(g.id, "overview")}
              className="bg-[#0d1424] hover:border-amber-500/45 border border-slate-800 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
            >
              <div>
                <div className="h-28 relative overflow-hidden bg-slate-900">
                  <SidequestGameArt
                    sources={[g.header_image_url, g.hero_image_url, g.map_image_url]}
                    alt={g.name}
                    className="w-full h-full"
                    imgClassName="w-full h-full object-cover opacity-90 group-hover:scale-[1.03] transition duration-300"
                    fallbackLabel={g.name}
                  />
                  <div className="pointer-events-none absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-[#0d1424] via-[#0d1424]/50 to-transparent" />
                  <span className="absolute top-2 right-2 px-2 py-0.5 rounded bg-slate-950/80 border border-amber-500/45 text-[10px] font-semibold text-amber-200 backdrop-blur-sm">
                    Stage {g.active_stage}
                  </span>
                </div>
                <div className="px-4 pt-2.5 pb-3 space-y-2.5">
                  <div>
                    <div className="font-bold text-sm text-slate-100 group-hover:text-amber-300 transition">
                      {g.name}
                    </div>
                    <div className="text-[11px] text-slate-400">
                      {g.world_name} · {g.genre}
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-[11px] tabular-nums">
                    <div className="bg-slate-900/70 rounded-lg px-2.5 py-1.5">
                      <div className="text-slate-500">Map Pins</div>
                      <div className="font-bold text-slate-200">
                        {g.found_count}/{g.pin_count}
                      </div>
                    </div>
                    <div className="bg-slate-900/70 rounded-lg px-2.5 py-1.5">
                      <div className="text-slate-500">Recipes</div>
                      <div className="font-bold text-slate-200">{g.recipe_count}</div>
                    </div>
                    <div className="bg-slate-900/70 rounded-lg px-2.5 py-1.5">
                      <div className="text-slate-500">Quests</div>
                      <div className="font-bold text-slate-200">
                        {g.quest_done}/{g.quest_total}
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between px-4 pb-3.5 pt-0.5 text-[11px]" onClick={(e) => e.stopPropagation()}>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenCompanionGame(g.id, "map")}
                    className="text-amber-300 hover:underline font-semibold"
                  >
                    Map
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenCompanionGame(g.id, "crafting")}
                    className="text-slate-300 hover:underline"
                  >
                    Crafting
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenCompanionGame(g.id, "quests")}
                    className="text-slate-300 hover:underline"
                  >
                    <BookOpen className="w-3 h-3 inline mr-0.5" />
                    Quests
                  </button>
                </div>
                {g.map_embed_url ? (
                  <span className="text-[10px] text-emerald-300 inline-flex items-center gap-0.5">
                    <ExternalLink className="w-3 h-3" /> Embedded Map
                  </span>
                ) : (
                  <span className="text-[10px] text-slate-500 inline-flex items-center gap-0.5">
                    <HardDrive className="w-3 h-3" /> Local Atlas
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Recent Patches & Dev Updates */}
      {newsItems.length > 0 && (
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Newspaper className="w-4 h-4 text-sky-400" />
              <h2 className="text-sm font-bold text-slate-100">
                Recent Patches &amp; Updates Across Your Games
              </h2>
            </div>
            <button
              type="button"
              onClick={() => void loadHubNews(true)}
              disabled={newsLoading}
              className="text-[11px] text-slate-400 hover:text-slate-200 inline-flex items-center gap-1"
            >
              <RefreshCw className={`w-3 h-3 ${newsLoading ? "animate-spin" : ""}`} /> Refresh
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5">
            {newsItems.slice(0, 6).map((post) => (
              <a
                key={`${post.steam_appid}-${post.gid || post.title}`}
                href={post.url}
                target="_blank"
                rel="noreferrer"
                className="bg-slate-900/65 hover:border-amber-500/40 border border-slate-800 rounded-lg p-3 flex items-start gap-2.5 transition"
              >
                <SidequestGameArt
                  sources={[
                    post.header_image_url,
                    post.steam_appid
                      ? `https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/${post.steam_appid}/header.jpg`
                      : "",
                  ]}
                  alt={post.game_title || "Game update"}
                  className="w-16 h-9 rounded shrink-0 mt-0.5"
                  iconClassName="w-4 h-4 text-slate-600"
                />
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between gap-2 text-[10px] text-amber-300 font-semibold">
                    <span className="truncate">{post.game_title}</span>
                    <span className="text-slate-500 shrink-0">
                      {post.date_iso ? post.date_iso.slice(0, 10) : post.feedlabel}
                    </span>
                  </div>
                  <div className="font-semibold text-slate-100 line-clamp-1">{post.title}</div>
                  {post.excerpt && (
                    <p className="text-[11px] text-slate-400 line-clamp-2">{post.excerpt}</p>
                  )}
                </div>
              </a>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};
