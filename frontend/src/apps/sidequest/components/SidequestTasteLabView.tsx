import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookmarkPlus,
  Clock,
  ExternalLink,
  Heart,
  Loader2,
  RefreshCw,
  RotateCcw,
  Sliders,
  Sparkles,
  Star,
  ThumbsDown,
} from "lucide-react";
import { sidequestApi } from "../api";
import { SidequestGameArt } from "./SidequestGameArt";
import type {
  SidequestLibraryGameItem,
  SidequestTasteDiscoverResponse,
  SidequestTasteProfileResponse,
  SidequestTasteResultItem,
} from "../types";

interface Props {
  onOpenLibraryItem?: (item: SidequestLibraryGameItem) => void;
  onLibraryMutated?: () => void;
}

const PRESETS: { id: string; label: string; want: string[]; exclude?: string[] }[] = [
  {
    id: "craft_explore",
    label: "Open-World Craft & Explore",
    want: ["open_world", "survival_crafting", "base_building", "exploration_discovery"],
  },
  {
    id: "loot_builds",
    label: "Loot & Deep Builds",
    want: ["loot_chase", "deep_builds", "action_combat"],
  },
  {
    id: "story_party",
    label: "Story & Companions",
    want: ["story_choices", "companion_party", "quest_driven"],
  },
  {
    id: "cozy_short",
    label: "Short Cozy Runs",
    want: ["cozy_chill", "short_sessions", "solo_friendly"],
    exclude: ["extraction_risk"],
  },
];

const SOURCE_BADGE: Record<string, { label: string; cls: string }> = {
  backlog: {
    label: "Owned",
    cls: "bg-amber-500/20 border-amber-500/40 text-amber-200",
  },
  wishlist: {
    label: "Wishlist",
    cls: "bg-violet-500/20 border-violet-500/40 text-violet-200",
  },
  igdb: {
    label: "IGDB New",
    cls: "bg-cyan-500/20 border-cyan-500/40 text-cyan-200",
  },
};

export const SidequestTasteLabView: React.FC<Props> = ({
  onOpenLibraryItem,
  onLibraryMutated,
}) => {
  const [profile, setProfile] = useState<SidequestTasteProfileResponse | null>(null);
  const [profileLoading, setProfileLoading] = useState(true);
  const [discoverRes, setDiscoverRes] = useState<SidequestTasteDiscoverResponse | null>(null);
  const [discoverLoading, setDiscoverLoading] = useState(false);
  const [hydrating, setHydrating] = useState<null | "igdb" | "steamspy">(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [wantMechs, setWantMechs] = useState<string[]>([]);
  const [excludeMechs, setExcludeMechs] = useState<string[]>([]);
  const [scope, setScope] = useState<"all" | "backlog" | "wishlist" | "igdb">("all");
  const [unplayedOnly, setUnplayedOnly] = useState(false);
  const [installedOnly, setInstalledOnly] = useState(false);
  const [useDnaBoost, setUseDnaBoost] = useState(true);
  const [maxTtb, setMaxTtb] = useState<string>("");
  const [minRating, setMinRating] = useState<number>(0);
  const [wishlistedTitles, setWishlistedTitles] = useState<Record<string, boolean>>({});
  const [busyGameId, setBusyGameId] = useState<number | null>(null);

  const mechanicLabelMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const m of profile?.mechanics || []) {
      map[m.id] = m.label;
    }
    return map;
  }, [profile]);

  const mechanicsByBucket = useMemo(() => {
    const grouped: Record<string, SidequestTasteProfileResponse["mechanics"]> = {};
    for (const b of profile?.buckets || []) {
      grouped[b.id] = [];
    }
    for (const m of profile?.mechanics || []) {
      if (!grouped[m.bucket]) grouped[m.bucket] = [];
      grouped[m.bucket].push(m);
    }
    return grouped;
  }, [profile]);

  const loadProfile = useCallback(async () => {
    setProfileLoading(true);
    setErrorMsg(null);
    try {
      const res = await sidequestApi.getTasteProfile();
      setProfile(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to load Taste Lab profile.");
    } finally {
      setProfileLoading(false);
    }
  }, []);

  const runDiscover = useCallback(
    async (opts?: {
      want?: string[];
      exclude?: string[];
      nextScope?: "all" | "backlog" | "wishlist" | "igdb";
    }) => {
      setDiscoverLoading(true);
      setErrorMsg(null);
      try {
        const res = await sidequestApi.discoverByMechanics({
          want_mechanics: opts?.want ?? wantMechs,
          exclude_mechanics: opts?.exclude ?? excludeMechs,
          scope: opts?.nextScope ?? scope,
          unplayed_only: unplayedOnly,
          installed_only: installedOnly,
          max_ttb_hr: maxTtb ? Number(maxTtb) : null,
          min_rating: minRating,
          use_dna_boost: useDnaBoost,
          limit: 36,
        });
        setDiscoverRes(res);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : "Discovery query failed.");
      } finally {
        setDiscoverLoading(false);
      }
    },
    [wantMechs, excludeMechs, scope, unplayedOnly, installedOnly, maxTtb, minRating, useDnaBoost]
  );

  useEffect(() => {
    void loadProfile();
  }, [loadProfile]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void runDiscover();
    }, 180);
    return () => window.clearTimeout(timer);
  }, [runDiscover]);

  const cycleMechanic = (mid: string) => {
    if (wantMechs.includes(mid)) {
      setWantMechs((prev) => prev.filter((x) => x !== mid));
      setExcludeMechs((prev) => (prev.includes(mid) ? prev : [...prev, mid]));
    } else if (excludeMechs.includes(mid)) {
      setExcludeMechs((prev) => prev.filter((x) => x !== mid));
    } else {
      setWantMechs((prev) => [...prev, mid]);
    }
  };

  const toggleWantFromDna = (mid: string) => {
    setExcludeMechs((prev) => prev.filter((x) => x !== mid));
    setWantMechs((prev) =>
      prev.includes(mid) ? prev.filter((x) => x !== mid) : [...prev, mid]
    );
  };

  const handleHydrate = async (mode: "igdb" | "steamspy") => {
    if (hydrating) return;
    setHydrating(mode);
    setStatusMsg(null);
    setErrorMsg(null);
    try {
      const res = await sidequestApi.hydrateTasteMechanics({
        include_igdb: mode === "igdb",
        include_steamspy: mode === "steamspy",
        steamspy_limit: 30,
        force: false,
      });
      const msgParts: string[] = [];
      if (mode === "igdb") msgParts.push(`${res.igdb_updated} IGDB enriched`);
      if (mode === "steamspy") msgParts.push(`${res.steamspy_updated} Steam tag sets`);
      msgParts.push(`${res.mechanics_recomputed} games mapped`);
      setStatusMsg(msgParts.join(" · "));
      if (res.errors && res.errors.length > 0) {
        setErrorMsg(res.errors[0]);
      }
      await loadProfile();
      await runDiscover();
      onLibraryMutated?.();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Hydration failed.");
    } finally {
      setHydrating(null);
    }
  };

  const handleSetStance = async (
    item: SidequestTasteResultItem,
    nextStance: "" | "loved" | "bounced"
  ) => {
    if (!item.id) return;
    setBusyGameId(item.id);
    try {
      const finalStance = item.taste_stance === nextStance ? "" : nextStance;
      await sidequestApi.updateLibraryGame(item.id, { taste_stance: finalStance });
      await loadProfile();
      await runDiscover();
      onLibraryMutated?.();
    } finally {
      setBusyGameId(null);
    }
  };

  const handleSetRating = async (item: SidequestTasteResultItem, star: number) => {
    if (!item.id) return;
    setBusyGameId(item.id);
    try {
      const nextRating = item.user_rating === star ? null : star;
      await sidequestApi.updateLibraryGame(item.id, { user_rating: nextRating });
      await loadProfile();
      await runDiscover();
      onLibraryMutated?.();
    } finally {
      setBusyGameId(null);
    }
  };

  const handleOpenOwned = async (item: SidequestTasteResultItem) => {
    if (!item.id || !onOpenLibraryItem) return;
    try {
      const res = await sidequestApi.getLibrary(true);
      const found = res.games.find((g) => g.id === item.id);
      if (found) onOpenLibraryItem(found);
    } catch {
      // ignore
    }
  };

  const handleAddToWishlist = async (item: SidequestTasteResultItem) => {
    try {
      await sidequestApi.addManualWishlistItem({
        title: item.title,
        steam_appid: item.steam_appid ?? null,
        release_date: item.release_year || "",
        notes: item.summary ? item.summary.slice(0, 180) : "Added from Sidequest Taste Lab",
      });
      setWishlistedTitles((prev) => ({ ...prev, [item.title]: true }));
      setStatusMsg(`Added "${item.title}" to Wishlist.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Could not add to wishlist.");
    }
  };

  const coverage = profile?.coverage;
  const coveragePct =
    coverage && coverage.total > 0
      ? Math.round((coverage.with_mechanics / coverage.total) * 100)
      : 0;
  const topDna = (profile?.dna_ranking || []).filter((d) => d.score > 0).slice(0, 8);
  const maxDnaScore = Math.max(...topDna.map((d) => d.score), 1);

  return (
    <div className="space-y-4 text-xs">
      {/* Compact Header & Coverage Bar */}
      <div className="bg-[#0d1424] border border-amber-500/25 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <div className="inline-flex items-center gap-1.5 text-amber-200 font-bold text-xs">
            <Sliders className="w-4 h-4 text-amber-400" />
            Mechanics Matrix
          </div>
          {coverage && (
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-300">
              <span className="tabular-nums">
                <strong className="text-slate-100">{coverage.with_mechanics}</strong>/{coverage.total} mapped ({coveragePct}%)
              </span>
              <span className="text-slate-600">·</span>
              <span className="tabular-nums text-cyan-300">{coverage.with_igdb_keywords} IGDB keywords</span>
              <span className="text-slate-600">·</span>
              <span className="tabular-nums text-emerald-300">{coverage.with_steam_tags} Steam tags</span>
              {(coverage.loved_count > 0 || coverage.bounced_count > 0) && (
                <>
                  <span className="text-slate-600">·</span>
                  <span className="text-amber-300">
                    {coverage.loved_count} loved / {coverage.bounced_count} bounced
                  </span>
                </>
              )}
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={hydrating !== null}
            onClick={() => void handleHydrate("igdb")}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/45 text-amber-100 text-[11px] font-semibold disabled:opacity-50"
          >
            {hydrating === "igdb" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            Hydrate IGDB (Fast)
          </button>
          <button
            type="button"
            disabled={hydrating !== null}
            onClick={() => void handleHydrate("steamspy")}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[11px] font-semibold disabled:opacity-50"
          >
            {hydrating === "steamspy" ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
            + Enrich 30 Steam Tags
          </button>
        </div>
      </div>

      {(statusMsg || errorMsg) && (
        <div className="flex flex-wrap items-center gap-3 text-[11px]">
          {statusMsg && (
            <span className="px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-emerald-200">
              {statusMsg}
            </span>
          )}
          {errorMsg && (
            <span className="px-2.5 py-1 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200">
              {errorMsg}
            </span>
          )}
        </div>
      )}

      {/* Playtime DNA Strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
            Playtime DNA (Click to filter)
          </div>
          {profileLoading && <Loader2 className="w-3.5 h-3.5 text-slate-500 animate-spin" />}
        </div>
        {topDna.length === 0 ? (
          <div className="text-[11px] text-slate-500">
            Click <strong className="text-amber-200">Hydrate IGDB (Fast)</strong> to map your library into mechanics and compute your Playtime DNA.
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {topDna.map((d) => {
              const pct = Math.max(8, Math.round((d.score / maxDnaScore) * 100));
              const active = wantMechs.includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => toggleWantFromDna(d.id)}
                  className={`text-left p-2 rounded-lg border transition-colors ${
                    active
                      ? "bg-emerald-500/15 border-emerald-500/50"
                      : "bg-slate-950/60 border-slate-800 hover:border-amber-500/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-1 text-[11px]">
                    <span className="font-semibold text-slate-100 truncate">{d.label}</span>
                    <span className="text-[10px] text-slate-400 tabular-nums shrink-0">
                      {Math.round(d.total_hours)}h
                    </span>
                  </div>
                  <div className="mt-1.5 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${active ? "bg-emerald-400" : "bg-amber-400/80"}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 5-Bucket Mechanic Mixer */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-1">
              Mechanic Mixer
            </span>
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setWantMechs(p.want);
                  setExcludeMechs(p.exclude || []);
                }}
                className="px-2 py-0.5 rounded-full bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[10px] text-slate-300"
              >
                {p.label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 text-[10px] text-slate-400">
            <span className="text-emerald-300">1st click: Want</span>
            <span className="text-rose-300">2nd: Avoid</span>
            <button
              type="button"
              onClick={() => {
                setWantMechs([]);
                setExcludeMechs([]);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 hover:text-white"
            >
              <RotateCcw className="w-2.5 h-2.5" /> Clear
            </button>
          </div>
        </div>

        <div className="space-y-2.5">
          {(profile?.buckets || []).map((bucket) => {
            const list = mechanicsByBucket[bucket.id] || [];
            if (list.length === 0) return null;
            return (
              <div key={bucket.id} className="flex flex-col sm:flex-row sm:items-start gap-2">
                <div className="w-36 shrink-0 text-[10px] font-semibold uppercase tracking-wider text-slate-400 pt-1">
                  {bucket.label}
                </div>
                <div className="flex flex-wrap gap-1.5 flex-1">
                  {list.map((m) => {
                    const isWant = wantMechs.includes(m.id);
                    const isExcl = excludeMechs.includes(m.id);
                    return (
                      <button
                        key={m.id}
                        type="button"
                        title={m.short_desc}
                        onClick={() => cycleMechanic(m.id)}
                        className={`px-2 py-1 rounded-full border text-[11px] font-medium transition-colors ${
                          isWant
                            ? "bg-emerald-500/20 border-emerald-400/60 text-emerald-100"
                            : isExcl
                            ? "bg-rose-500/20 border-rose-400/60 text-rose-200 line-through"
                            : "bg-slate-950/70 border-slate-800 text-slate-300 hover:border-slate-600"
                        }`}
                      >
                        {isWant ? "+ " : isExcl ? "− " : ""}
                        {m.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* Scope & Quick Filters */}
        <div className="pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { k: "all", label: "All Sources" },
                { k: "backlog", label: "My Backlog" },
                { k: "wishlist", label: "Wishlist" },
                { k: "igdb", label: "Discover Unowned" },
              ] as const
            ).map((sc) => (
              <button
                key={sc.k}
                type="button"
                onClick={() => setScope(sc.k)}
                className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
                  scope === sc.k
                    ? "bg-amber-500/20 border-amber-500/50 text-amber-200"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {sc.label}
                {discoverRes?.counts?.[sc.k] !== undefined && sc.k !== "all"
                  ? ` (${discoverRes.counts[sc.k]})`
                  : ""}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <button
              type="button"
              onClick={() => setUnplayedOnly((v) => !v)}
              className={`px-2 py-1 rounded border ${
                unplayedOnly
                  ? "bg-sky-500/20 border-sky-400/50 text-sky-200"
                  : "bg-slate-950 border-slate-800 text-slate-400"
              }`}
            >
              Unplayed
            </button>
            <button
              type="button"
              onClick={() => setInstalledOnly((v) => !v)}
              className={`px-2 py-1 rounded border ${
                installedOnly
                  ? "bg-emerald-500/20 border-emerald-400/50 text-emerald-200"
                  : "bg-slate-950 border-slate-800 text-slate-400"
              }`}
            >
              Installed
            </button>
            <button
              type="button"
              onClick={() => setUseDnaBoost((v) => !v)}
              className={`px-2 py-1 rounded border ${
                useDnaBoost
                  ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                  : "bg-slate-950 border-slate-800 text-slate-400"
              }`}
            >
              DNA Boost
            </button>
            <select
              value={maxTtb}
              onChange={(e) => setMaxTtb(e.target.value)}
              className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-slate-200"
            >
              <option value="">Any Length</option>
              <option value="12">≤ 12h</option>
              <option value="25">≤ 25h</option>
              <option value="50">≤ 50h</option>
            </select>
            <select
              value={minRating}
              onChange={(e) => setMinRating(Number(e.target.value))}
              className="px-2 py-1 rounded bg-slate-950 border border-slate-800 text-slate-200"
            >
              <option value={0}>Any Score</option>
              <option value={75}>75+</option>
              <option value={85}>85+</option>
            </select>
          </div>
        </div>
      </div>

      {/* Results Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
        <div className="flex items-center gap-2">
          <span>
            Showing <strong className="text-slate-100">{discoverRes?.results.length ?? 0}</strong> matches
          </span>
          {discoverRes?.igdb_live_used && (
            <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 text-[10px]">
              Live IGDB included
            </span>
          )}
          {discoverRes?.igdb_error && (
            <span className="text-rose-400">IGDB: {discoverRes.igdb_error}</span>
          )}
        </div>
        {discoverLoading && (
          <span className="inline-flex items-center gap-1 text-amber-300">
            <Loader2 className="w-3 h-3 animate-spin" /> Scoring...
          </span>
        )}
      </div>

      {/* Scored Results Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {(discoverRes?.results || []).map((item) => {
          const badge = SOURCE_BADGE[item.source] ?? SOURCE_BADGE.backlog;
          const isOwned = item.source === "backlog" && Boolean(item.id);
          const isWishlisted = Boolean(wishlistedTitles[item.title]) || item.source === "wishlist";
          const isBusy = Boolean(item.id && busyGameId === item.id);
          const chipIds = (
            item.matched_mechanics.length > 0 ? item.matched_mechanics : item.mechanics
          ).slice(0, 4);

          return (
            <div
              key={`${item.source}-${item.id ?? item.igdb_id ?? item.steam_appid ?? item.title}`}
              className="bg-[#0d1424] border border-slate-800 hover:border-amber-500/40 rounded-xl overflow-hidden flex flex-col"
            >
              <div className="flex gap-3 p-3">
                <SidequestGameArt
                  sources={[item.cover_image_url, item.header_image_url]}
                  alt={item.title}
                  className="w-20 h-28 rounded-lg shrink-0"
                  fallbackLabel={item.title}
                />
                <div className="min-w-0 flex-1 flex flex-col justify-between gap-1.5">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-bold text-slate-100 text-xs leading-snug line-clamp-2">
                        {item.title}
                      </div>
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 text-[10px] font-bold tabular-nums shrink-0">
                        {item.match_pct}%
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 mt-1 text-[10px]">
                      <span className={`px-1.5 py-0.5 rounded border font-semibold ${badge.cls}`}>
                        {badge.label}
                      </span>
                      {item.release_year && <span className="text-slate-500">{item.release_year}</span>}
                      {item.critic_score != null && (
                        <span className="text-amber-300 tabular-nums">{item.critic_score}/100</span>
                      )}
                      {item.ttb_normally_hr != null && (
                        <span className="inline-flex items-center gap-0.5 text-slate-400 tabular-nums">
                          <Clock className="w-2.5 h-2.5" /> {Math.round(item.ttb_normally_hr)}h
                        </span>
                      )}
                      {isOwned && (item.playtime_hours ?? 0) > 0 && (
                        <span className="text-slate-400 tabular-nums">{item.playtime_hours}h played</span>
                      )}
                    </div>
                  </div>

                  {chipIds.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {chipIds.map((mid) => (
                        <span
                          key={mid}
                          className={`px-1.5 py-0.5 rounded text-[9px] border ${
                            wantMechs.includes(mid)
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-200"
                              : "bg-slate-900 border-slate-800 text-slate-300"
                          }`}
                        >
                          {mechanicLabelMap[mid] || mid}
                        </span>
                      ))}
                    </div>
                  )}

                  {item.similar_to.length > 0 && (
                    <div className="text-[10px] text-cyan-300/90 truncate">
                      Because you played: {item.similar_to.join(", ")}
                    </div>
                  )}
                </div>
              </div>

              <div className="px-3 py-2 border-t border-slate-800/80 bg-slate-950/40 flex flex-wrap items-center justify-between gap-2">
                {isOwned ? (
                  <>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleSetStance(item, "loved")}
                        title="Love this game (boosts its mechanics in DNA)"
                        className={`p-1 rounded border ${
                          item.taste_stance === "loved"
                            ? "bg-emerald-500/20 border-emerald-400/60 text-emerald-300"
                            : "bg-slate-900 border-slate-800 text-slate-500 hover:text-emerald-300"
                        }`}
                      >
                        <Heart className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleSetStance(item, "bounced")}
                        title="Bounced off it (penalizes its mechanics in DNA)"
                        className={`p-1 rounded border ${
                          item.taste_stance === "bounced"
                            ? "bg-rose-500/20 border-rose-400/60 text-rose-300"
                            : "bg-slate-900 border-slate-800 text-slate-500 hover:text-rose-300"
                        }`}
                      >
                        <ThumbsDown className="w-3 h-3" />
                      </button>
                      <div className="flex items-center ml-1">
                        {[1, 2, 3, 4, 5].map((st) => (
                          <button
                            key={st}
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleSetRating(item, st)}
                            className="p-0.5 text-slate-600 hover:text-amber-300"
                            title={`Rate ${st}/5`}
                          >
                            <Star
                              className={`w-3 h-3 ${
                                (item.user_rating ?? 0) >= st
                                  ? "fill-amber-400 text-amber-400"
                                  : ""
                              }`}
                            />
                          </button>
                        ))}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleOpenOwned(item)}
                      className="px-2 py-1 rounded bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-200 text-[10px] font-semibold"
                    >
                      Open Game
                    </button>
                  </>
                ) : (
                  <>
                    <span className="text-[10px] text-slate-500 truncate max-w-[140px]">
                      {item.source === "wishlist" ? "On your wishlist" : "Not in your library"}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {!isWishlisted && (
                        <button
                          type="button"
                          onClick={() => void handleAddToWishlist(item)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-violet-200 text-[10px] font-semibold"
                        >
                          <BookmarkPlus className="w-3 h-3" /> + Wishlist
                        </button>
                      )}
                      {item.steam_search_url && (
                        <a
                          href={item.steam_search_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-[10px]"
                        >
                          <ExternalLink className="w-2.5 h-2.5" /> Steam
                        </a>
                      )}
                    </div>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {!discoverLoading && (discoverRes?.results.length ?? 0) === 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
          No games matched these filters. Try removing a mechanic filter or clicking{" "}
          <strong className="text-amber-200">Hydrate IGDB (Fast)</strong>.
        </div>
      )}
    </div>
  );
};
