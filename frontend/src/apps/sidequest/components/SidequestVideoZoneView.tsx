import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bookmark,
  Film,
  Gamepad2,
  Loader2,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Search,
  Settings2,
  Trash2,
  Video,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestVideoChannel, SidequestVideoFeedResponse, SidequestVideoItem } from "../types";
import { SidequestVideoTheaterModal } from "./SidequestVideoTheaterModal";

interface Props {
  onOpenCompanionGame: (gameId: string, subTab?: string) => void;
  onNavigateHash: (hash: string) => void;
}

type FeedTab = "all" | "youtube" | "trailers" | "twitch" | "watch_later";
type TrailerScope = "mixed" | "wishlist" | "backlog" | "playing";
type TwitchSubFilter = "all" | "streams" | "clips";

const SOURCE_BADGE: Record<string, { label: string; cls: string }> = {
  youtube: { label: "YouTube", cls: "bg-rose-500/85 text-white" },
  steam_trailer: { label: "Trailer", cls: "bg-amber-500/90 text-slate-950" },
  twitch_stream: { label: "Twitch Live", cls: "bg-violet-500/90 text-white" },
  twitch_clip: { label: "Twitch Clip", cls: "bg-indigo-500/90 text-white" },
};

const MATCH_PILL: Record<string, { label: string; cls: string }> = {
  playing: { label: "Playing", cls: "bg-emerald-500/20 border-emerald-500/45 text-emerald-200" },
  next_up: { label: "Next Up", cls: "bg-amber-500/20 border-amber-500/45 text-amber-200" },
  atlas: { label: "Atlas", cls: "bg-amber-500/20 border-amber-500/45 text-amber-200" },
  owned: { label: "Owned", cls: "bg-sky-500/20 border-sky-500/45 text-sky-200" },
  wishlist: { label: "Wishlist", cls: "bg-violet-500/20 border-violet-500/45 text-violet-200" },
};

export const SidequestVideoZoneView: React.FC<Props> = ({
  onOpenCompanionGame,
  onNavigateHash,
}) => {
  const [tab, setTab] = useState<FeedTab>("all");
  const [myGamesOnly, setMyGamesOnly] = useState(false);
  const [trailerScope, setTrailerScope] = useState<TrailerScope>("mixed");
  const [channelId, setChannelId] = useState("");
  const [twitchFilter, setTwitchFilter] = useState<TwitchSubFilter>("all");
  const [search, setSearch] = useState("");

  const [feed, setFeed] = useState<SidequestVideoFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [theaterVideo, setTheaterVideo] = useState<SidequestVideoItem | null>(null);
  const [channelsOpen, setChannelsOpen] = useState(false);
  const [newChannelQuery, setNewChannelQuery] = useState("");
  const [newChannelCat, setNewChannelCat] = useState("Creators");
  const [addingChannel, setAddingChannel] = useState(false);
  const [channelErr, setChannelErr] = useState<string | null>(null);

  const loadFeed = useCallback(
    async (force = false) => {
      if (force) setRefreshing(true);
      else setLoading(true);
      setErr(null);
      try {
        const res = await sidequestApi.getVideoFeed({
          tab,
          my_games_only: myGamesOnly,
          trailer_scope: trailerScope,
          channel_id: channelId || undefined,
          force,
        });
        setFeed(res);
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Failed to load Video Zone");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [tab, myGamesOnly, trailerScope, channelId]
  );

  useEffect(() => {
    void loadFeed(false);
  }, [loadFeed]);

  const handleToggleWatchLater = async (item: SidequestVideoItem) => {
    const nextSaved = !item.in_watch_later;
    try {
      if (nextSaved) {
        await sidequestApi.addWatchLater(item);
      } else {
        await sidequestApi.removeWatchLater(item.video_key);
      }
      setFeed((prev) => {
        if (!prev) return prev;
        const nextItems =
          tab === "watch_later" && !nextSaved
            ? prev.items.filter((x) => x.video_key !== item.video_key)
            : prev.items.map((x) =>
                x.video_key === item.video_key ? { ...x, in_watch_later: nextSaved } : x
              );
        const delta = nextSaved ? 1 : -1;
        return {
          ...prev,
          watch_later_count: Math.max(0, prev.watch_later_count + delta),
          counts: {
            ...prev.counts,
            watch_later: Math.max(0, prev.counts.watch_later + delta),
          },
          items: nextItems,
        };
      });
      setTheaterVideo((prev) =>
        prev && prev.video_key === item.video_key ? { ...prev, in_watch_later: nextSaved } : prev
      );
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not update Watch Later queue");
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newChannelQuery.trim()) return;
    setAddingChannel(true);
    setChannelErr(null);
    try {
      await sidequestApi.addVideoChannel(newChannelQuery.trim(), newChannelCat);
      setNewChannelQuery("");
      await loadFeed(true);
    } catch (e2) {
      setChannelErr(e2 instanceof Error ? e2.message : "Could not add channel");
    } finally {
      setAddingChannel(false);
    }
  };

  const handleToggleChannel = async (ch: SidequestVideoChannel) => {
    await sidequestApi.updateVideoChannel(ch.channel_id, { enabled: !ch.enabled });
    await loadFeed(true);
  };

  const handleDeleteChannel = async (ch: SidequestVideoChannel) => {
    await sidequestApi.deleteVideoChannel(ch.channel_id);
    if (channelId === ch.channel_id) setChannelId("");
    await loadFeed(true);
  };

  const handleOpenMatched = (item: SidequestVideoItem) => {
    if (item.matched_companion_game_id) {
      onOpenCompanionGame(item.matched_companion_game_id, "overview");
      return;
    }
    if (item.matched_status === "wishlist") {
      onNavigateHash("#/sidequest/wishlist");
      return;
    }
    onNavigateHash("#/sidequest/library");
  };

  const visibleItems = useMemo(() => {
    const items = feed?.items || [];
    const q = search.trim().toLowerCase();
    return items.filter((it) => {
      if (tab === "twitch" && twitchFilter === "streams" && it.source !== "twitch_stream") {
        return false;
      }
      if (tab === "twitch" && twitchFilter === "clips" && it.source !== "twitch_clip") {
        return false;
      }
      if (q) {
        const hay = `${it.title} ${it.channel_name} ${it.matched_game_title} ${it.category || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [feed?.items, search, tab, twitchFilter]);

  const tabs: { id: FeedTab; label: string; count?: number }[] = [
    { id: "all", label: "All Feeds" },
    { id: "youtube", label: "YouTube", count: feed?.counts.youtube },
    { id: "trailers", label: "Steam Trailers", count: feed?.counts.trailers },
    { id: "twitch", label: "Twitch Live & Clips", count: feed?.counts.twitch },
    { id: "watch_later", label: "Watch Later", count: feed?.watch_later_count },
  ];

  return (
    <div className="space-y-4 text-xs">
      {/* Header + Source Tabs */}
      <div className="bg-[#0d1424] border border-amber-500/25 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/15 border border-amber-500/40 text-amber-300 flex items-center justify-center shrink-0">
              <Video className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-slate-100">Sidequest Video Zone</h1>
              <p className="text-[11px] text-slate-400">
                Gaming creators, official 1080p Steam trailers &amp; Twitch live streams matched to your library
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadFeed(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-amber-400 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setChannelsOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/40 text-amber-200 font-semibold"
            >
              <Settings2 className="w-3.5 h-3.5" />
              Channels ({feed?.channels.filter((c) => c.enabled).length ?? 0})
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => {
                setTab(t.id);
                if (t.id !== "youtube" && t.id !== "all") setChannelId("");
              }}
              className={`px-3 py-1.5 rounded-lg font-semibold inline-flex items-center gap-1.5 transition ${
                tab === t.id
                  ? "bg-amber-500 text-slate-950"
                  : "bg-slate-900/75 hover:bg-slate-800 border border-slate-800 text-slate-300"
              }`}
            >
              <span>{t.label}</span>
              {t.count != null && t.count > 0 && (
                <span
                  className={`px-1.5 py-0 rounded text-[10px] tabular-nums ${
                    tab === t.id ? "bg-slate-950/20 text-slate-950" : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {t.count}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      {/* Filter Strip */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setMyGamesOnly((v) => !v)}
            className={`px-3 py-1.5 rounded-lg border font-semibold inline-flex items-center gap-1.5 transition ${
              myGamesOnly
                ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-200"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:text-slate-100"
            }`}
          >
            <Gamepad2 className="w-3.5 h-3.5" />
            My Games Only
          </button>

          {(tab === "all" || tab === "youtube") && (feed?.channels?.length || 0) > 0 && (
            <select
              value={channelId}
              onChange={(e) => setChannelId(e.target.value)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="">All Creators</option>
              {feed?.channels
                .filter((c) => c.enabled)
                .map((c) => (
                  <option key={c.channel_id} value={c.channel_id}>
                    {c.name} ({c.category})
                  </option>
                ))}
            </select>
          )}

          {(tab === "trailers" || tab === "all") && (
            <select
              value={trailerScope}
              onChange={(e) => setTrailerScope(e.target.value as TrailerScope)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
            >
              <option value="mixed">Trailers: Playing + Wishlist + Backlog</option>
              <option value="wishlist">Trailers: Wishlist Deals &amp; Upcoming</option>
              <option value="backlog">Trailers: Unplayed High-Critic Backlog</option>
              <option value="playing">Trailers: Playing &amp; Atlases</option>
            </select>
          )}

          {tab === "twitch" && (
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900 p-0.5">
              {(
                [
                  { id: "all", label: "Live + Clips" },
                  { id: "streams", label: "Live Streams" },
                  { id: "clips", label: "Top Clips" },
                ] as const
              ).map((sub) => (
                <button
                  key={sub.id}
                  type="button"
                  onClick={() => setTwitchFilter(sub.id)}
                  className={`px-2.5 py-1 rounded text-[11px] font-semibold ${
                    twitchFilter === sub.id ? "bg-violet-500 text-white" : "text-slate-400"
                  }`}
                >
                  {sub.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by title, game, channel..."
            className="w-56 pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
        </div>
      </div>

      {err && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">
          {err}
        </div>
      )}

      {tab === "twitch" && feed && !feed.twitch_configured && (
        <div className="bg-[#0d1424] border border-violet-500/35 rounded-xl p-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="font-bold text-slate-100">Connect Twitch Credentials to Stream Live Channels &amp; Clips</div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Twitch uses the same Twitch Developer Client ID &amp; Secret as IGDB in My Library &rarr; Tools.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onNavigateHash("#/sidequest/library")}
            className="px-3.5 py-2 rounded-lg bg-violet-500 hover:bg-violet-400 text-white font-bold"
          >
            Open My Library &rarr;
          </button>
        </div>
      )}

      {/* Video Card Grid */}
      {loading && !feed ? (
        <div className="py-12 text-center text-slate-400 inline-flex items-center justify-center w-full gap-2">
          <Loader2 className="w-4 h-4 animate-spin text-amber-400" />
          Loading Video Zone feeds...
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-slate-400 space-y-2">
          <Film className="w-7 h-7 mx-auto text-slate-600" />
          <div className="font-semibold text-slate-200">
            {tab === "watch_later"
              ? "Your Watch Later queue is empty"
              : "No videos match the active filters"}
          </div>
          <p className="text-[11px] text-slate-500">
            {tab === "watch_later"
              ? "Click the Bookmark button on any video card to queue reviews, trailers, or streams for later."
              : "Try turning off My Games Only, clearing search, or refreshing feeds."}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3.5">
          {visibleItems.map((it) => {
            const badge = SOURCE_BADGE[it.source] || {
              label: it.source,
              cls: "bg-slate-800 text-slate-200",
            };
            const matchPill = it.matched_status ? MATCH_PILL[it.matched_status] : null;
            return (
              <div
                key={it.video_key}
                onClick={() => setTheaterVideo(it)}
                className="bg-[#0d1424] hover:border-amber-500/45 border border-slate-800 rounded-xl overflow-hidden cursor-pointer flex flex-col justify-between transition group"
              >
                <div>
                  <div className="aspect-video bg-slate-950 relative overflow-hidden">
                    {it.thumbnail_url ? (
                      <img
                        src={it.thumbnail_url}
                        alt={it.title}
                        className="w-full h-full object-cover opacity-90 group-hover:scale-[1.03] transition duration-300"
                        loading="lazy"
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-slate-600">
                        <Film className="w-8 h-8" />
                      </div>
                    )}
                    <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-slate-950/90 via-transparent to-slate-950/35" />
                    <div className="absolute top-2 left-2 flex items-center gap-1">
                      <span className={`px-1.5 py-0.5 rounded text-[9.5px] font-bold ${badge.cls}`}>
                        {it.is_live && <Radio className="w-2.5 h-2.5 inline mr-0.5" />}
                        {badge.label}
                      </span>
                      {it.viewer_count != null && it.viewer_count > 0 && (
                        <span className="px-1.5 py-0.5 rounded bg-slate-950/85 text-slate-200 text-[9.5px] font-semibold tabular-nums">
                          {it.viewer_count.toLocaleString()} {it.is_live ? "live" : "views"}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleToggleWatchLater(it);
                      }}
                      title={it.in_watch_later ? "Remove from Watch Later" : "Save to Watch Later"}
                      className={`absolute top-2 right-2 p-1.5 rounded-lg border backdrop-blur-sm transition ${
                        it.in_watch_later
                          ? "bg-amber-500 border-amber-400 text-slate-950"
                          : "bg-slate-950/75 border-slate-700 text-slate-200 hover:border-amber-400"
                      }`}
                    >
                      <Bookmark className="w-3.5 h-3.5" />
                    </button>
                    <div className="pointer-events-none absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition">
                      <div className="w-11 h-11 rounded-full bg-amber-500/95 text-slate-950 flex items-center justify-center shadow-lg">
                        <Play className="w-5 h-5 fill-current ml-0.5" />
                      </div>
                    </div>
                    {matchPill && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          handleOpenMatched(it);
                        }}
                        className={`absolute bottom-2 left-2 px-1.5 py-0.5 rounded border text-[9.5px] font-bold backdrop-blur-sm max-w-[88%] truncate ${matchPill.cls}`}
                      >
                        {matchPill.label} · {it.matched_game_title}
                      </button>
                    )}
                  </div>
                  <div className="p-3 space-y-1">
                    <div className="font-bold text-slate-100 line-clamp-2 leading-snug group-hover:text-amber-300 transition">
                      {it.title}
                    </div>
                  </div>
                </div>
                <div className="px-3 pb-3 flex items-center justify-between text-[10.5px] text-slate-400">
                  <span className="truncate font-medium text-slate-300">{it.channel_name}</span>
                  <span className="shrink-0">
                    {it.published_at ? it.published_at.slice(0, 10) : it.category || ""}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Manage YouTube Channels Modal */}
      {channelsOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setChannelsOpen(false)}
        >
          <div
            className="w-full max-w-xl bg-[#0d1424] border border-amber-500/40 rounded-2xl p-5 space-y-4 text-xs max-h-[85vh] overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <div className="font-bold text-sm text-slate-100 flex items-center gap-2">
                <Settings2 className="w-4 h-4 text-amber-400" />
                YouTube Gaming Channels
              </div>
              <button
                type="button"
                onClick={() => setChannelsOpen(false)}
                className="text-slate-400 hover:text-slate-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleAddChannel} className="flex flex-wrap gap-2">
              <input
                type="text"
                value={newChannelQuery}
                onChange={(e) => setNewChannelQuery(e.target.value)}
                placeholder="@handle, channel URL, or UC... ID"
                className="flex-1 min-w-[200px] px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />
              <select
                value={newChannelCat}
                onChange={(e) => setNewChannelCat(e.target.value)}
                className="px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="Reviews">Reviews</option>
                <option value="News & Trailers">News &amp; Trailers</option>
                <option value="Guides & RPG">Guides &amp; RPG</option>
                <option value="Tech">Tech</option>
                <option value="Creators">Creators</option>
              </select>
              <button
                type="submit"
                disabled={addingChannel || !newChannelQuery.trim()}
                className="px-3.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold inline-flex items-center gap-1 disabled:opacity-50"
              >
                {addingChannel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                Add
              </button>
            </form>
            {channelErr && <div className="text-rose-400 text-[11px]">{channelErr}</div>}

            <div className="space-y-1.5">
              {(feed?.channels || []).map((ch) => (
                <div
                  key={ch.channel_id}
                  className="px-3 py-2 rounded-lg bg-slate-900/70 border border-slate-800 flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100 truncate">
                      {ch.name}{" "}
                      {ch.handle && <span className="text-slate-400 font-normal">{ch.handle}</span>}
                    </div>
                    <div className="text-[10px] text-slate-500">{ch.category}</div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => void handleToggleChannel(ch)}
                      className={`px-2 py-1 rounded border text-[10.5px] font-semibold ${
                        ch.enabled
                          ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                          : "bg-slate-800 border-slate-700 text-slate-400"
                      }`}
                    >
                      {ch.enabled ? "Enabled" : "Muted"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteChannel(ch)}
                      className="p-1 text-slate-500 hover:text-rose-400"
                      title="Remove channel"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      <SidequestVideoTheaterModal
        video={theaterVideo}
        onClose={() => setTheaterVideo(null)}
        onToggleWatchLater={handleToggleWatchLater}
        onOpenMatchedGame={handleOpenMatched}
      />
    </div>
  );
};
