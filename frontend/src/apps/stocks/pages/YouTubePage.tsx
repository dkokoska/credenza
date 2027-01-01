import React, { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  Bookmark,
  BookmarkCheck,
  CheckCircle2,
  ExternalLink,
  LayoutGrid,
  List,
  Play,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sparkles,
  Tag,
  Trash2,
  X,
  Youtube,
} from "lucide-react";
import { api } from "../api";
import { DarkSelect } from "../components/DarkSelect";
import { InfoTooltip } from "../components/InfoTooltip";
import type { PreBuyItem, PreBuyStage, YouTubeAnalysis, YouTubeFeedResponse } from "../types";

interface Props {
  embedded?: boolean;
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  refreshVersion?: number;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
}

type StanceFilter = "ALL" | "Bullish" | "Neutral" | "Bearish";
type ViewMode = "grid" | "list";

const PAGE_STEP = 24;

function stanceBadgeClass(stance: string): string {
  switch (stance) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Bearish":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
}

function timeAgo(iso?: string | null): { label: string; isNew: boolean } {
  if (!iso) return { label: "", isNew: false };
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return { label: "", isNew: false };
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 60) return { label: `${Math.max(1, diffMin)}m ago`, isNew: true };
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return { label: `${diffHrs}h ago`, isNew: true };
  const diffDays = Math.floor(diffHrs / 24);
  if (diffDays < 30) return { label: `${diffDays}d ago`, isNew: false };
  return { label: new Date(ms).toLocaleDateString(), isNew: false };
}

const VideoThumbnail: React.FC<{
  videoId: string;
  title: string;
  fallbackUrl?: string | null;
  className?: string;
  onClick?: () => void;
  children?: React.ReactNode;
}> = ({ videoId, title, fallbackUrl, className = "", onClick, children }) => {
  const [stage, setStage] = useState(0);

  useEffect(() => {
    setStage(0);
  }, [videoId]);

  const src =
    stage === 0
      ? `https://i.ytimg.com/vi/${videoId}/maxresdefault.jpg`
      : stage === 1
      ? `https://i.ytimg.com/vi/${videoId}/mqdefault.jpg`
      : fallbackUrl || "";

  return (
    <div
      onClick={onClick}
      className={`relative aspect-video bg-slate-950 overflow-hidden group cursor-pointer ${className}`}
    >
      {src && (
        <img
          src={src}
          alt={title}
          loading="lazy"
          onLoad={(e) => {
            if (stage === 0 && e.currentTarget.naturalWidth <= 120) {
              setStage(1);
            }
          }}
          onError={() => {
            setStage((s) => (s < 2 ? s + 1 : 2));
          }}
          className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-300"
        />
      )}
      <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/10 to-black/20 pointer-events-none" />
      <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none">
        <span className="w-10 h-10 rounded-full bg-rose-600/90 text-white flex items-center justify-center shadow-lg">
          <Play className="w-4 h-4 fill-white ml-0.5" />
        </span>
      </div>
      {children}
    </div>
  );
};

export const YouTubePage: React.FC<Props> = ({
  embedded = false,
  ownedSymbols,
  prebuyMap,
  refreshVersion = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
}) => {
  const [data, setData] = useState<YouTubeFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedChannelId, setSelectedChannelId] = useState<string>("ALL");
  const [onlyPortfolio, setOnlyPortfolio] = useState(false);
  const [onlyWatchlist, setOnlyWatchlist] = useState(false);
  const [onlyAnalyzed, setOnlyAnalyzed] = useState(false);
  const [stanceFilter, setStanceFilter] = useState<StanceFilter>("ALL");
  const [search, setSearch] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("grid");
  const [visibleLimit, setVisibleLimit] = useState(PAGE_STEP);

  // Collapsible tools & Channel Manager modal
  const [showUrlBar, setShowUrlBar] = useState(false);
  const [showChannelModal, setShowChannelModal] = useState(false);

  // Ad-hoc URL analyzer & per-card loading
  const [urlInput, setUrlInput] = useState("");
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);

  // Add/remove channel form
  const [newChannelInput, setNewChannelInput] = useState("");
  const [addingChannel, setAddingChannel] = useState(false);
  const [channelError, setChannelError] = useState<string | null>(null);

  // Modal state
  const [activeAnalysis, setActiveAnalysis] = useState<YouTubeAnalysis | null>(null);
  const [showPlayer, setShowPlayer] = useState(false);
  const [showExcerpt, setShowExcerpt] = useState(false);

  const loadFeed = async (force = false) => {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const [res, savedAnalyses] = await Promise.all([
        api.getYouTubeFeed(force),
        api.getYouTubeAnalyses().catch(() => [] as YouTubeAnalysis[]),
      ]);
      const presentIds = new Set(res.videos.map((v) => v.video_id));
      const adHocVideos = savedAnalyses
        .filter((a) => !presentIds.has(a.video_id))
        .map((a) => ({
          video_id: a.video_id,
          title: a.title,
          channel_id: "__adhoc__",
          channel_name: a.channel_name || "Saved / Ad-Hoc",
          category: "Saved / Ad-Hoc",
          published_at: a.published_at ?? a.analyzed_at,
          thumbnail_url: a.thumbnail_url,
          video_url: a.video_url,
          description: a.summary,
          tickers: a.tickers ?? [],
          analysis: a,
        }));
      setData({
        ...res,
        videos: [...res.videos, ...adHocVideos],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load video feed");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    loadFeed(false);
  }, [refreshVersion]);

  useEffect(() => {
    setVisibleLimit(PAGE_STEP);
  }, [selectedChannelId, onlyPortfolio, onlyWatchlist, onlyAnalyzed, stanceFilter, search]);

  const handleAnalyze = async (urlOrId: string, forceRefresh = false) => {
    const trimmed = urlOrId.trim();
    if (!trimmed) return;
    setAnalyzingId(trimmed);
    setAnalyzeError(null);
    try {
      const res = await api.analyzeYouTubeVideo(trimmed, forceRefresh);
      setActiveAnalysis(res);
      setShowPlayer(false);
      setShowExcerpt(false);
      setUrlInput("");
      setShowUrlBar(false);
      setData((prev) => {
        if (!prev) return prev;
        const exists = prev.videos.some((v) => v.video_id === res.video_id);
        if (exists) {
          return {
            ...prev,
            videos: prev.videos.map((v) =>
              v.video_id === res.video_id ? { ...v, analysis: res } : v
            ),
          };
        }
        return {
          ...prev,
          videos: [
            {
              video_id: res.video_id,
              title: res.title,
              channel_id: "__adhoc__",
              channel_name: res.channel_name || "Saved / Ad-Hoc",
              category: "Saved / Ad-Hoc",
              published_at: res.published_at ?? res.analyzed_at,
              thumbnail_url: res.thumbnail_url,
              video_url: res.video_url,
              description: res.summary,
              tickers: res.tickers ?? [],
              analysis: res,
            },
            ...prev.videos,
          ],
        };
      });
    } catch (err) {
      setAnalyzeError(err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setAnalyzingId(null);
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = newChannelInput.trim();
    if (!raw) return;
    setAddingChannel(true);
    setChannelError(null);
    try {
      await api.addYouTubeChannel(raw);
      setNewChannelInput("");
      await loadFeed(true);
    } catch (err) {
      setChannelError(err instanceof Error ? err.message : "Failed to add channel");
    } finally {
      setAddingChannel(false);
    }
  };

  const handleRemoveChannel = async (channelId: string) => {
    try {
      await api.removeYouTubeChannel(channelId);
      if (selectedChannelId === channelId) {
        setSelectedChannelId("ALL");
      }
      await loadFeed(true);
    } catch (err) {
      setChannelError(err instanceof Error ? err.message : "Failed to remove channel");
    }
  };

  const { channelCounts, stanceCounts, hasAdHoc } = useMemo(() => {
    const chMap = new Map<string, number>();
    const stCounts = { Bullish: 0, Neutral: 0, Bearish: 0 };
    let adHoc = false;
    for (const v of data?.videos ?? []) {
      chMap.set(v.channel_id, (chMap.get(v.channel_id) ?? 0) + 1);
      if (v.channel_id === "__adhoc__") adHoc = true;
      if (v.analysis?.stance === "Bullish") stCounts.Bullish++;
      else if (v.analysis?.stance === "Bearish") stCounts.Bearish++;
      else if (v.analysis) stCounts.Neutral++;
    }
    return { channelCounts: chMap, stanceCounts: stCounts, hasAdHoc: adHoc };
  }, [data?.videos]);

  const filteredVideos = useMemo(() => {
    const videos = data?.videos ?? [];
    const q = search.trim().toLowerCase();
    return videos.filter((v) => {
      if (selectedChannelId !== "ALL" && v.channel_id !== selectedChannelId) return false;
      const tickers = Array.from(
        new Set([...(v.tickers ?? []), ...(v.analysis?.tickers ?? [])])
      );
      if (onlyPortfolio && !tickers.some((sym) => ownedSymbols?.has(sym))) return false;
      if (onlyWatchlist && tickers.length === 0) return false;
      if (onlyAnalyzed && !v.analysis) return false;
      if (stanceFilter !== "ALL" && v.analysis?.stance !== stanceFilter) return false;
      if (q) {
        const hay = `${v.title} ${v.channel_name} ${v.description ?? ""} ${tickers.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [
    data,
    selectedChannelId,
    onlyPortfolio,
    onlyWatchlist,
    onlyAnalyzed,
    stanceFilter,
    search,
    ownedSymbols,
  ]);

  const visibleVideos = useMemo(
    () => filteredVideos.slice(0, visibleLimit),
    [filteredVideos, visibleLimit]
  );

  if (loading && !data) {
    return (
      <div className="py-16 text-center text-sm text-slate-400">
        Loading followed macro &amp; equity channels...
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
        {error}
      </div>
    );
  }

  if (!data) return null;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        {!embedded ? (
          <div className="flex items-center gap-2.5">
            <Youtube className="w-5 h-5 text-rose-400" />
            <div>
              <h1 className="text-xl font-bold text-slate-100">Analyst Video Zone</h1>
              <p className="text-xs text-slate-400">
                Latest uploads from macro &amp; investing channels — extract transcript theses, risks, and tickers via Gemini
              </p>
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-400">
            Macro &amp; investing channels — extract transcript theses, risks, and tickers via Gemini
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-slate-500 mr-1 hidden sm:inline">
            Updated: {new Date(data.updated_at).toLocaleTimeString()}
          </span>
          <button
            type="button"
            onClick={() => setShowUrlBar((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
              showUrlBar
                ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
            }`}
          >
            <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
            Analyze URL
          </button>
          <button
            type="button"
            onClick={() => {
              setChannelError(null);
              setShowChannelModal(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs font-medium transition"
          >
            <Settings2 className="w-3.5 h-3.5 text-rose-400" />
            Manage Channels ({data.channels.length})
          </button>
          <button
            type="button"
            onClick={() => loadFeed(true)}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {refreshing ? "Refreshing..." : "Refresh Feed"}
          </button>
        </div>
      </div>

      {!data.has_gemini_key && (
        <div className="flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200">
          <AlertCircle className="w-4 h-4 text-amber-400 shrink-0" />
          <span>
            No Gemini API key configured yet. Add your key in{" "}
            <strong className="text-amber-300">System Settings &rarr; AI Research (Gemini API)</strong>{" "}
            to unlock AI thesis, risk, and valuation extraction.
          </span>
        </div>
      )}

      {/* Collapsible Paste Any Video URL Bar */}
      {showUrlBar && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAnalyze(urlInput, false);
          }}
          className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-3.5 flex flex-wrap items-center gap-3"
        >
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
            <Sparkles className="w-4 h-4 text-cyan-400" />
            <span>Analyze Any Video:</span>
          </div>
          <input
            type="text"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="Paste YouTube video URL or 11-char ID (e.g. https://www.youtube.com/watch?v=...)"
            className="flex-1 min-w-[260px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
          />
          <button
            type="submit"
            disabled={!urlInput.trim() || analyzingId !== null}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Sparkles className="w-3.5 h-3.5" />
            {analyzingId === urlInput.trim() && urlInput.trim() ? "Analyzing..." : "Analyze Transcript"}
          </button>
        </form>
      )}

      {analyzeError && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center justify-between">
          <span>{analyzeError}</span>
          <button onClick={() => setAnalyzeError(null)} className="text-rose-400 hover:text-rose-200">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Unified Filter Bar */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <DarkSelect
            value={selectedChannelId}
            onChange={(val) => setSelectedChannelId(val)}
            ariaLabel="Filter by channel"
            searchable={data.channels.length > 8}
            buttonClassName="px-3 py-1.5 text-xs text-slate-100 min-w-[180px]"
            menuClassName="w-64"
            options={[
              { value: "ALL", label: `All Channels (${data.videos.length})` },
              ...[...data.channels]
                .sort((a, b) => a.name.localeCompare(b.name))
                .map((ch) => ({
                  value: ch.channel_id,
                  label: `${ch.name} (${channelCounts.get(ch.channel_id) ?? 0})`,
                })),
              ...(hasAdHoc
                ? [
                    {
                      value: "__adhoc__",
                      label: `Saved / Ad-Hoc (${channelCounts.get("__adhoc__") ?? 0})`,
                    },
                  ]
                : []),
            ]}
          />

          <button
            type="button"
            onClick={() => setOnlyPortfolio((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg border text-xs transition ${
              onlyPortfolio
                ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
            }`}
          >
            My Portfolio
          </button>

          <button
            type="button"
            onClick={() => setOnlyWatchlist((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs transition ${
              onlyWatchlist
                ? "bg-amber-500/20 border-amber-500/50 text-amber-300 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <Tag className="w-3 h-3" />
            Screening Room
          </button>

          <button
            type="button"
            onClick={() => setOnlyAnalyzed((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs transition ${
              onlyAnalyzed
                ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-300 font-semibold"
                : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
            }`}
          >
            <CheckCircle2 className="w-3 h-3" />
            Analyzed
          </button>

          {/* Stance Filter Pills */}
          <div className="flex items-center gap-1 pl-1 border-l border-slate-800">
            {(["Bullish", "Neutral", "Bearish"] as const).map((st) => {
              const active = stanceFilter === st;
              return (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStanceFilter(active ? "ALL" : st)}
                  className={`px-2 py-1 rounded-md border text-[11px] font-medium transition tabular-nums ${
                    active
                      ? stanceBadgeClass(st)
                      : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {st} ({stanceCounts[st]})
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search titles, channels, tickers..."
              className="w-56 pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <div className="inline-flex rounded-lg border border-slate-700 overflow-hidden">
            <button
              type="button"
              onClick={() => setViewMode("grid")}
              title="Grid view"
              className={`p-1.5 transition ${
                viewMode === "grid"
                  ? "bg-cyan-500/20 text-cyan-300"
                  : "bg-slate-950 text-slate-400 hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setViewMode("list")}
              title="Compact list view"
              className={`p-1.5 border-l border-slate-700 transition ${
                viewMode === "list"
                  ? "bg-cyan-500/20 text-cyan-300"
                  : "bg-slate-950 text-slate-400 hover:text-slate-200"
              }`}
            >
              <List className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>

      {/* Videos Display */}
      {filteredVideos.length === 0 ? (
        <div className="py-14 text-center text-sm text-slate-500 bg-[#0d1424] border border-slate-800 rounded-xl">
          No videos match your current filter.
        </div>
      ) : viewMode === "grid" ? (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {visibleVideos.map((v) => {
            const tickers = Array.from(
              new Set([...(v.tickers ?? []), ...(v.analysis?.tickers ?? [])])
            );
            const hasOwned = tickers.some((sym) => ownedSymbols?.has(sym));
            const isAnalyzingThis = analyzingId === v.video_id;
            const ago = timeAgo(v.published_at);

            const handleThumbClick = () => {
              if (v.analysis) {
                setActiveAnalysis(v.analysis);
                setShowPlayer(true);
                setShowExcerpt(false);
              } else {
                window.open(v.video_url, "_blank", "noopener,noreferrer");
              }
            };

            return (
              <div
                key={v.video_id}
                className="bg-[#0d1424] border border-slate-800 hover:border-slate-700 rounded-xl overflow-hidden flex flex-col justify-between transition"
              >
                <div>
                  <VideoThumbnail
                    videoId={v.video_id}
                    title={v.title}
                    fallbackUrl={v.thumbnail_url}
                    onClick={handleThumbClick}
                  >
                    <div className="absolute top-2 left-2 flex items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-slate-950/85 border border-slate-700 text-[10px] font-semibold text-slate-200">
                        {v.category}
                      </span>
                      {ago.isNew && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/90 text-slate-950 text-[9px] font-bold">
                          NEW
                        </span>
                      )}
                      {hasOwned && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/90 text-slate-950 text-[9px] font-bold">
                          PORTFOLIO
                        </span>
                      )}
                    </div>
                    {v.analysis && (
                      <div className="absolute top-2 right-2">
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-bold ${stanceBadgeClass(
                            v.analysis.stance
                          )}`}
                        >
                          {v.analysis.stance}
                        </span>
                      </div>
                    )}
                  </VideoThumbnail>

                  <div className="p-4 space-y-2">
                    <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
                      <span className="font-semibold text-rose-300 truncate">{v.channel_name}</span>
                      {ago.label && (
                        <span className="shrink-0 text-slate-500 tabular-nums">{ago.label}</span>
                      )}
                    </div>

                    <h2 className="text-sm font-semibold text-slate-100 leading-snug line-clamp-2">
                      {v.title}
                    </h2>

                    {v.analysis?.summary ? (
                      <p className="text-xs text-slate-400 line-clamp-2">{v.analysis.summary}</p>
                    ) : (
                      v.description && (
                        <p className="text-xs text-slate-500 line-clamp-2">{v.description}</p>
                      )
                    )}

                    {tickers.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        {tickers.slice(0, 6).map((sym) => {
                          const owned = ownedSymbols?.has(sym);
                          const isPreBuy = Boolean(prebuyMap?.[sym]);
                          return (
                            <div key={sym} className="inline-flex items-center">
                              <button
                                type="button"
                                onClick={() => onSelectStock(sym)}
                                className={`px-2 py-0.5 border text-[11px] font-semibold transition ${
                                  onStagePreBuy && onRemovePreBuy ? "rounded-l" : "rounded"
                                } ${
                                  owned
                                    ? "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-300"
                                    : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/35 text-cyan-300"
                                }`}
                              >
                                {sym}
                              </button>
                              {onStagePreBuy && onRemovePreBuy && (
                                <button
                                  type="button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    if (isPreBuy) void onRemovePreBuy(sym);
                                    else void onStagePreBuy(sym, "researching");
                                  }}
                                  title={
                                    isPreBuy
                                      ? `${sym} in Antechamber (click to remove)`
                                      : `Stage ${sym} to Antechamber`
                                  }
                                  className={`px-1 py-0.5 rounded-r border-y border-r text-[11px] transition ${
                                    isPreBuy
                                      ? "bg-amber-500/20 border-amber-500/45 text-amber-300"
                                      : "bg-slate-900 border-slate-700 text-slate-400 hover:text-cyan-300"
                                  }`}
                                >
                                  {isPreBuy ? (
                                    <BookmarkCheck className="w-3 h-3" />
                                  ) : (
                                    <Bookmark className="w-3 h-3" />
                                  )}
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>

                <div className="px-4 py-3 border-t border-slate-800/80 flex items-center justify-between gap-2">
                  {v.analysis ? (
                    <button
                      type="button"
                      onClick={() => {
                        setActiveAnalysis(v.analysis ?? null);
                        setShowPlayer(false);
                        setShowExcerpt(false);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold transition"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      View Analysis
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleAnalyze(v.video_id, false)}
                      disabled={isAnalyzingThis || analyzingId !== null}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Sparkles className={`w-3.5 h-3.5 ${isAnalyzingThis ? "animate-spin" : ""}`} />
                      {isAnalyzingThis ? "Analyzing..." : "Analyze with Gemini"}
                    </button>
                  )}

                  <a
                    href={v.video_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
                  >
                    YouTube
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        /* Compact List View */
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl divide-y divide-slate-800/80">
          {visibleVideos.map((v) => {
            const tickers = Array.from(
              new Set([...(v.tickers ?? []), ...(v.analysis?.tickers ?? [])])
            );
            const hasOwned = tickers.some((sym) => ownedSymbols?.has(sym));
            const isAnalyzingThis = analyzingId === v.video_id;
            const ago = timeAgo(v.published_at);

            const handleThumbClick = () => {
              if (v.analysis) {
                setActiveAnalysis(v.analysis);
                setShowPlayer(true);
                setShowExcerpt(false);
              } else {
                window.open(v.video_url, "_blank", "noopener,noreferrer");
              }
            };

            return (
              <div
                key={v.video_id}
                className="p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-slate-800/35 transition"
              >
                <div className="flex items-start gap-3.5 min-w-0 flex-1">
                  <VideoThumbnail
                    videoId={v.video_id}
                    title={v.title}
                    fallbackUrl={v.thumbnail_url}
                    className="w-36 sm:w-44 rounded-lg shrink-0 border border-slate-800"
                    onClick={handleThumbClick}
                  />

                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="font-semibold text-rose-300">{v.channel_name}</span>
                      {ago.label && (
                        <span className="text-slate-500 tabular-nums">· {ago.label}</span>
                      )}
                      {ago.isNew && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[9px] font-bold">
                          NEW
                        </span>
                      )}
                      {hasOwned && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-[9px] font-bold">
                          PORTFOLIO
                        </span>
                      )}
                      {v.analysis && (
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${stanceBadgeClass(
                            v.analysis.stance
                          )}`}
                        >
                          {v.analysis.stance}
                        </span>
                      )}
                    </div>

                    <h2 className="text-sm font-semibold text-slate-100 leading-snug line-clamp-1">
                      {v.title}
                    </h2>

                    {(v.analysis?.summary || v.description) && (
                      <p className="text-xs text-slate-400 line-clamp-1">
                        {v.analysis?.summary || v.description}
                      </p>
                    )}

                    {tickers.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1">
                        {tickers.slice(0, 6).map((sym) => {
                          const owned = ownedSymbols?.has(sym);
                          return (
                            <button
                              key={sym}
                              type="button"
                              onClick={() => onSelectStock(sym)}
                              className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold transition ${
                                owned
                                  ? "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-300"
                                  : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/35 text-cyan-300"
                              }`}
                            >
                              {sym}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex sm:flex-col items-center sm:items-end justify-between gap-2 shrink-0">
                  {v.analysis ? (
                    <button
                      type="button"
                      onClick={() => {
                        setActiveAnalysis(v.analysis ?? null);
                        setShowPlayer(false);
                        setShowExcerpt(false);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold transition"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      View Analysis
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleAnalyze(v.video_id, false)}
                      disabled={isAnalyzingThis || analyzingId !== null}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
                    >
                      <Sparkles className={`w-3.5 h-3.5 ${isAnalyzingThis ? "animate-spin" : ""}`} />
                      {isAnalyzingThis ? "Analyzing..." : "Analyze"}
                    </button>
                  )}

                  <a
                    href={v.video_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200"
                  >
                    YouTube <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Pagination Footer */}
      {filteredVideos.length > visibleLimit && (
        <div className="flex items-center justify-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => setVisibleLimit((n) => n + PAGE_STEP)}
            className="px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-slate-200 transition"
          >
            Load More ({filteredVideos.length - visibleLimit} remaining)
          </button>
          <span className="text-[11px] text-slate-500 tabular-nums">
            Showing {visibleVideos.length} of {filteredVideos.length}
          </span>
        </div>
      )}

      {/* Manage Channels Modal */}
      {showChannelModal && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-xl w-full max-h-[85vh] overflow-y-auto p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <Settings2 className="w-4 h-4 text-rose-400" />
                <div>
                  <h2 className="text-base font-bold text-slate-100">
                    Manage Followed Channels ({data.channels.length})
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    Add new investing/macro creators or cleanly unfollow existing channels
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setShowChannelModal(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleAddChannel} className="flex items-center gap-2">
              <input
                type="text"
                value={newChannelInput}
                onChange={(e) => setNewChannelInput(e.target.value)}
                placeholder="Paste @handle or youtube.com channel URL..."
                className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
              <button
                type="submit"
                disabled={!newChannelInput.trim() || addingChannel}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" />
                {addingChannel ? "Adding..." : "Add Channel"}
              </button>
            </form>

            {channelError && (
              <div className="text-xs text-rose-400">{channelError}</div>
            )}

            <div className="divide-y divide-slate-800/80 border border-slate-800 rounded-xl overflow-hidden bg-slate-950/50">
              {data.channels.map((ch) => (
                <div
                  key={ch.channel_id}
                  className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-slate-100 truncate">{ch.name}</div>
                    <div className="text-[10px] text-slate-500 truncate">
                      {[ch.handle, ch.category, `${channelCounts.get(ch.channel_id) ?? 0} videos`]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleRemoveChannel(ch.channel_id)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-rose-500/20 border border-slate-800 hover:border-rose-500/40 text-slate-400 hover:text-rose-300 text-[11px] transition shrink-0"
                    title={`Unfollow ${ch.name}`}
                  >
                    <Trash2 className="w-3 h-3" />
                    Remove
                  </button>
                </div>
              ))}
              {data.channels.length === 0 && (
                <div className="py-6 text-center text-xs text-slate-500">
                  No channels followed yet.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Analysis Drawer / Modal */}
      {activeAnalysis && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-3xl w-full max-h-[90vh] overflow-y-auto p-6 space-y-5 shadow-2xl">
            <div className="flex items-start justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`px-2 py-0.5 rounded border text-xs font-bold ${stanceBadgeClass(
                      activeAnalysis.stance
                    )}`}
                  >
                    {activeAnalysis.stance}
                  </span>
                  {activeAnalysis.channel_name && (
                    <span className="text-xs font-semibold text-rose-300">
                      {activeAnalysis.channel_name}
                    </span>
                  )}
                  {activeAnalysis.model_used && (
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] text-slate-400">
                      {activeAnalysis.model_used}
                    </span>
                  )}
                </div>
                <h2 className="text-lg font-bold text-slate-100 leading-snug">
                  {activeAnalysis.title}
                </h2>
              </div>

              <button
                onClick={() => setActiveAnalysis(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowPlayer((p) => !p)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
              >
                <Play className="w-3.5 h-3.5 text-rose-400" />
                {showPlayer ? "Hide Player" : "Watch Video"}
              </button>
              <a
                href={activeAnalysis.video_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
              >
                Open on YouTube
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
              <button
                type="button"
                onClick={() => handleAnalyze(activeAnalysis.video_id, true)}
                disabled={analyzingId !== null}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-xs text-cyan-300 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${analyzingId === activeAnalysis.video_id ? "animate-spin" : ""}`} />
                Re-analyze
              </button>
            </div>

            {showPlayer && (
              <div className="aspect-video w-full rounded-xl overflow-hidden border border-slate-800 bg-black">
                <iframe
                  className="w-full h-full"
                  src={`https://www.youtube.com/embed/${activeAnalysis.video_id}`}
                  title={activeAnalysis.title}
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                />
              </div>
            )}

            {/* Executive Summary */}
            <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-1.5">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                <InfoTooltip term="youtube_research_briefs" showIcon>
                  <span>Executive Summary</span>
                </InfoTooltip>
              </h3>
              <p className="text-sm text-slate-200 leading-relaxed">{activeAnalysis.summary}</p>
            </div>

            {/* Thesis & Risks */}
            {(activeAnalysis.thesis.length > 0 || activeAnalysis.risks.length > 0) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-400">
                    Core Thesis &amp; Catalysts
                  </h3>
                  <ul className="space-y-1.5 text-xs text-slate-200 list-disc pl-4">
                    {activeAnalysis.thesis.map((pt, i) => (
                      <li key={i}>{pt}</li>
                    ))}
                  </ul>
                </div>

                <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-rose-400">
                    Key Risks / Bear Case
                  </h3>
                  <ul className="space-y-1.5 text-xs text-slate-200 list-disc pl-4">
                    {activeAnalysis.risks.map((rk, i) => (
                      <li key={i}>{rk}</li>
                    ))}
                  </ul>
                </div>
              </div>
            )}

            {/* Valuation / Macro Notes */}
            {activeAnalysis.valuation_notes.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Valuation Targets &amp; Macro Levels
                </h3>
                <div className="flex flex-wrap gap-2">
                  {activeAnalysis.valuation_notes.map((vn, i) => (
                    <span
                      key={i}
                      className="px-2.5 py-1 rounded-md bg-slate-900 border border-slate-700 text-xs text-slate-200"
                    >
                      {vn}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Tickers Mentioned */}
            {activeAnalysis.tickers.length > 0 && (
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Tickers Mentioned (Click to open Stock Detail)
                </h3>
                <div className="flex flex-wrap gap-2">
                  {activeAnalysis.tickers.map((sym) => (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => {
                        setActiveAnalysis(null);
                        onSelectStock(sym);
                      }}
                      className="px-3 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold transition"
                    >
                      {sym}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Transcript Excerpt */}
            {activeAnalysis.transcript_excerpt && (
              <div className="pt-2 border-t border-slate-800">
                <button
                  type="button"
                  onClick={() => setShowExcerpt((v) => !v)}
                  className="text-xs font-medium text-slate-400 hover:text-slate-200"
                >
                  {showExcerpt ? "▾ Hide Transcript Excerpt" : "▸ Show Transcript Excerpt"}
                </button>
                {showExcerpt && (
                  <p className="mt-2 p-3 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-400 leading-relaxed max-h-48 overflow-y-auto">
                    {activeAnalysis.transcript_excerpt}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
