import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Cpu,
  ExternalLink,
  Loader2,
  Newspaper,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  Sparkles,
  Trash2,
  Youtube,
} from "lucide-react";
import { baseballApi } from "../api";
import { TagPillButton, type DraftTag } from "../components/TagPillButton";
import type {
  BaseballNewsDigestResponse,
  BaseballNewsResponse,
  BaseballYouTubeAnalysis,
  BaseballYouTubeFeedResponse,
  LocalPlayerBadgesResponse,
} from "../types";

interface Props {
  draftId?: number;
  dataVersion: number;
  onSelectPlayer: (playerId: number) => void;
  taggedMap?: Record<number, string>;
  onQuickTag?: (playerId: number, nextTag: DraftTag) => void | Promise<void>;
}

function fmtRelDate(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  const diffHours = (Date.now() - dt.getTime()) / 3600000;
  if (diffHours < 1 && diffHours >= 0) return `${Math.max(1, Math.round(diffHours * 60))}m ago`;
  if (diffHours < 24 && diffHours >= 0) return `${Math.round(diffHours)}h ago`;
  return dt.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function topicChipCls(topic: string): string {
  if (topic === "injury") return "bg-rose-500/20 border-rose-500/40 text-rose-300";
  if (topic === "closer") return "bg-emerald-500/20 border-emerald-500/40 text-emerald-300";
  if (topic === "prospect") return "bg-cyan-500/20 border-cyan-500/40 text-cyan-300";
  return "bg-amber-500/15 border-amber-500/35 text-amber-300";
}

function topicLabel(topic: string): string {
  if (topic === "injury") return "Injury / IL";
  if (topic === "closer") return "Closer / Pen";
  if (topic === "prospect") return "Prospect / Stash";
  if (topic === "transaction") return "Transaction";
  return topic;
}

function verdictPillCls(verdict: string): string {
  const v = verdict.toLowerCase();
  if (v === "target") return "bg-emerald-500/20 border-emerald-500/45 text-emerald-300";
  if (v === "sleeper") return "bg-cyan-500/20 border-cyan-500/45 text-cyan-300";
  if (v === "fade") return "bg-rose-500/20 border-rose-500/45 text-rose-300";
  if (v === "injury") return "bg-amber-500/20 border-rose-500/45 text-amber-200";
  return "bg-slate-800 border-slate-700 text-slate-300";
}

export const NewsVideoHubPage: React.FC<Props> = ({
  draftId,
  dataVersion,
  onSelectPlayer,
  taggedMap,
  onQuickTag,
}) => {
  const [subTab, setSubTab] = useState<"news" | "video">("news");

  // --- News state ---
  const [newsData, setNewsData] = useState<BaseballNewsResponse | null>(null);
  const [newsLoading, setNewsLoading] = useState(true);
  const [newsRefreshing, setNewsRefreshing] = useState(false);
  const [newsError, setNewsError] = useState<string | null>(null);
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [topicFilter, setTopicFilter] = useState("all");
  const [onlyTaggedNews, setOnlyTaggedNews] = useState(false);
  const [onlyMyTeamNews, setOnlyMyTeamNews] = useState(false);
  const [newsSearch, setNewsSearch] = useState("");
  const [showManageFeeds, setShowManageFeeds] = useState(false);
  const [newFeedPub, setNewFeedPub] = useState("");
  const [newFeedUrl, setNewFeedUrl] = useState("");
  const [newFeedCat, setNewFeedCat] = useState("Strategy");
  const [addingFeed, setAddingFeed] = useState(false);

  const [digest, setDigest] = useState<BaseballNewsDigestResponse | null>(null);
  const [digestLoading, setDigestLoading] = useState(false);
  const [localBadges, setLocalBadges] = useState<LocalPlayerBadgesResponse | null>(null);
  const [localBadgesLoading, setLocalBadgesLoading] = useState(false);

  // --- YouTube state ---
  const [ytData, setYtData] = useState<BaseballYouTubeFeedResponse | null>(null);
  const [ytLoading, setYtLoading] = useState(false);
  const [ytRefreshing, setYtRefreshing] = useState(false);
  const [ytError, setYtError] = useState<string | null>(null);
  const [channelFilter, setChannelFilter] = useState("all");
  const [onlyTaggedYt, setOnlyTaggedYt] = useState(false);
  const [onlyMyTeamYt, setOnlyMyTeamYt] = useState(false);
  const [ytSearch, setYtSearch] = useState("");
  const [showManageChannels, setShowManageChannels] = useState(false);
  const [newChannelInput, setNewChannelInput] = useState("");
  const [newChannelCat, setNewChannelCat] = useState("Strategy & Analysis");
  const [addingChannel, setAddingChannel] = useState(false);
  const [pasteVideoUrl, setPasteVideoUrl] = useState("");
  const [analyzingId, setAnalyzingId] = useState<string | null>(null);
  const [expandedAnalyses, setExpandedAnalyses] = useState<Record<string, BaseballYouTubeAnalysis>>({});
  const [openAnalysisIds, setOpenAnalysisIds] = useState<Record<string, boolean>>({});
  const [standaloneAnalysis, setStandaloneAnalysis] = useState<BaseballYouTubeAnalysis | null>(null);

  const loadNews = async (refresh = false) => {
    if (refresh) setNewsRefreshing(true);
    else setNewsLoading(true);
    setNewsError(null);
    try {
      const res = await baseballApi.getNews({
        draft_id: draftId,
        refresh,
      });
      setNewsData(res);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "Failed to load news wire");
    } finally {
      setNewsLoading(false);
      setNewsRefreshing(false);
    }
  };

  const loadYouTube = async (refresh = false) => {
    if (refresh) setYtRefreshing(true);
    else setYtLoading(true);
    setYtError(null);
    try {
      const res = await baseballApi.getYouTubeFeed({
        draft_id: draftId,
        refresh,
      });
      setYtData(res);
    } catch (err) {
      setYtError(err instanceof Error ? err.message : "Failed to load YouTube feeds");
    } finally {
      setYtLoading(false);
      setYtRefreshing(false);
    }
  };

  useEffect(() => {
    void loadNews(false);
    baseballApi
      .getLocalPlayerBadges()
      .then((res) => {
        if (res) setLocalBadges(res);
      })
      .catch(() => {});
  }, [draftId, dataVersion]);

  useEffect(() => {
    if (subTab === "video" && !ytData) {
      void loadYouTube(false);
    }
  }, [subTab, draftId]);

  const handleRunLocalBadges = async () => {
    setLocalBadgesLoading(true);
    setNewsError(null);
    try {
      const res = await baseballApi.runLocalPlayerBadges(true);
      setLocalBadges(res);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "Local player badge tagging failed");
    } finally {
      setLocalBadgesLoading(false);
    }
  };

  const handleGenerateDigest = async (force = false) => {
    setDigestLoading(true);
    setNewsError(null);
    try {
      const res = await baseballApi.generateNewsDigest(draftId, force);
      setDigest(res);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "AI Draft Digest failed");
    } finally {
      setDigestLoading(false);
    }
  };

  const handleAddFeed = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFeedPub.trim() || !newFeedUrl.trim()) return;
    setAddingFeed(true);
    setNewsError(null);
    try {
      await baseballApi.addNewsFeed({
        publisher: newFeedPub.trim(),
        url: newFeedUrl.trim(),
        category: newFeedCat.trim() || "Fantasy",
      });
      setNewFeedPub("");
      setNewFeedUrl("");
      await loadNews(true);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "Failed to add RSS feed");
    } finally {
      setAddingFeed(false);
    }
  };

  const handleDeleteFeed = async (id: number) => {
    try {
      await baseballApi.deleteNewsFeed(id);
      await loadNews(true);
    } catch (err) {
      setNewsError(err instanceof Error ? err.message : "Failed to remove feed");
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newChannelInput.trim()) return;
    setAddingChannel(true);
    setYtError(null);
    try {
      await baseballApi.addYouTubeChannel(newChannelInput.trim(), newChannelCat.trim() || "Strategy");
      setNewChannelInput("");
      await loadYouTube(true);
    } catch (err) {
      setYtError(err instanceof Error ? err.message : "Failed to add YouTube channel");
    } finally {
      setAddingChannel(false);
    }
  };

  const handleDeleteChannel = async (channelId: string) => {
    try {
      await baseballApi.deleteYouTubeChannel(channelId);
      await loadYouTube(true);
    } catch (err) {
      setYtError(err instanceof Error ? err.message : "Failed to delete channel");
    }
  };

  const handleAnalyzeVideo = async (urlOrId: string, isPaste = false) => {
    setAnalyzingId(isPaste ? "__paste__" : urlOrId);
    setYtError(null);
    try {
      const res = await baseballApi.analyzeYouTubeVideo(urlOrId, false);
      setExpandedAnalyses((prev) => ({ ...prev, [res.video_id]: res }));
      setOpenAnalysisIds((prev) => ({ ...prev, [res.video_id]: true }));
      if (isPaste) {
        setStandaloneAnalysis(res);
        setPasteVideoUrl("");
      }
    } catch (err) {
      setYtError(err instanceof Error ? err.message : "Video transcript analysis failed");
    } finally {
      setAnalyzingId(null);
    }
  };

  const filteredArticles = useMemo(() => {
    const q = newsSearch.trim().toLowerCase();
    return (newsData?.articles ?? []).filter((a) => {
      if (categoryFilter !== "All" && a.category !== categoryFilter) return false;
      if (topicFilter !== "all" && !(a.topics || []).includes(topicFilter)) return false;
      if (onlyTaggedNews && !a.mentions_tagged) return false;
      if (onlyMyTeamNews && !a.mentions_my_team) return false;
      if (q) {
        return (
          a.title.toLowerCase().includes(q) ||
          (a.summary || "").toLowerCase().includes(q) ||
          a.publisher.toLowerCase().includes(q) ||
          (a.matched_players || []).some((m) => m.name.toLowerCase().includes(q))
        );
      }
      return true;
    });
  }, [newsData, categoryFilter, topicFilter, onlyTaggedNews, onlyMyTeamNews, newsSearch]);

  const filteredVideos = useMemo(() => {
    const q = ytSearch.trim().toLowerCase();
    return (ytData?.videos ?? []).filter((v) => {
      if (channelFilter !== "all" && v.channel_id !== channelFilter) return false;
      if (onlyTaggedYt && !v.mentions_tagged) return false;
      if (onlyMyTeamYt && !v.mentions_my_team) return false;
      if (q) {
        return (
          v.title.toLowerCase().includes(q) ||
          v.channel_name.toLowerCase().includes(q) ||
          (v.description || "").toLowerCase().includes(q) ||
          (v.matched_players || []).some((m) => m.name.toLowerCase().includes(q))
        );
      }
      return true;
    });
  }, [ytData, channelFilter, onlyTaggedYt, onlyMyTeamYt, ytSearch]);

  const renderAnalysisBox = (analysis: BaseballYouTubeAnalysis) => (
    <div className="mt-3 p-3.5 rounded-xl bg-slate-950/90 border border-amber-500/30 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-bold text-amber-300 flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5" />
          AI Fantasy Video Breakdown
        </span>
        <span className="text-[10px] text-slate-500">{analysis.model_used}</span>
      </div>

      <p className="text-slate-200 leading-relaxed">{analysis.summary}</p>

      {analysis.takeaways.length > 0 && (
        <div className="space-y-1">
          <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
            Key Draft &amp; Fantasy Takeaways
          </div>
          <ul className="list-disc pl-4 space-y-1 text-slate-300">
            {analysis.takeaways.map((t, i) => (
              <li key={i}>{t}</li>
            ))}
          </ul>
        </div>
      )}

      {analysis.injury_role_alerts.length > 0 && (
        <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/25 space-y-1">
          <div className="text-[10px] font-bold uppercase tracking-wider text-rose-300">
            Injury &amp; Role Alerts
          </div>
          <ul className="list-disc pl-4 space-y-0.5 text-rose-200/90">
            {analysis.injury_role_alerts.map((al, i) => (
              <li key={i}>{al}</li>
            ))}
          </ul>
        </div>
      )}

      {analysis.player_mentions.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-300">
            Players Mentioned ({analysis.player_mentions.length})
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {analysis.player_mentions.map((pm, idx) => {
              const curTag = (pm.player_id ? taggedMap?.[pm.player_id] : undefined) ?? pm.tag ?? "";
              return (
                <div
                  key={`${pm.name}-${idx}`}
                  className="flex items-start justify-between gap-2 p-2 rounded-lg bg-slate-900/80 border border-slate-800"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span
                        className={`px-1.5 py-0.5 rounded border text-[9px] font-bold uppercase ${verdictPillCls(
                          pm.verdict
                        )}`}
                      >
                        {pm.verdict}
                      </span>
                      {pm.player_id ? (
                        <button
                          type="button"
                          onClick={() => onSelectPlayer(pm.player_id!)}
                          className="font-semibold text-slate-100 hover:text-amber-300 underline decoration-slate-700"
                        >
                          {pm.name}
                        </button>
                      ) : (
                        <span className="font-semibold text-slate-200">{pm.name}</span>
                      )}
                      {pm.team && (
                        <span className="text-[10px] text-slate-400">
                          {pm.team} {pm.primary_pos}
                        </span>
                      )}
                    </div>
                    {pm.note && <div className="text-[11px] text-slate-400">{pm.note}</div>}
                  </div>
                  {pm.player_id && onQuickTag && (
                    <TagPillButton
                      tag={curTag as DraftTag}
                      onChangeTag={(nextTag) => onQuickTag(pm.player_id!, nextTag)}
                    />
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="space-y-4">
      {/* Header + 2-Sub-Tab Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          {subTab === "news" ? (
            <Newspaper className="w-5 h-5 text-amber-400" />
          ) : (
            <Youtube className="w-5 h-5 text-rose-400" />
          )}
          <div>
            <h1 className="text-xl font-bold text-slate-100">Fantasy Baseball News &amp; Video Hub</h1>
            <p className="text-xs text-slate-400">
              MLB Trade Rumors, RotoGraphs, Pitcher List, Official MLB Transactions, and Fantasy Baseball YouTube with automatic player linking &amp; Gemini AI summaries
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1 bg-[#0d1424] border border-slate-800 rounded-xl p-1 text-xs">
          <button
            type="button"
            onClick={() => setSubTab("news")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold transition ${
              subTab === "news"
                ? "bg-amber-500 text-slate-950"
                : "text-slate-300 hover:text-slate-100"
            }`}
          >
            <Newspaper className="w-3.5 h-3.5" />
            News &amp; Roster Wire
          </button>
          <button
            type="button"
            onClick={() => setSubTab("video")}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold transition ${
              subTab === "video"
                ? "bg-rose-500 text-white"
                : "text-slate-300 hover:text-slate-100"
            }`}
          >
            <Youtube className="w-3.5 h-3.5" />
            Analyst Video Zone
          </button>
        </div>
      </div>

      {subTab === "news" ? (
        <div className="space-y-4">
          {/* News Toolbar */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {["All", ...(newsData?.categories ?? [])].map((cat) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setCategoryFilter(cat)}
                    className={`px-2.5 py-1 rounded-lg border font-medium transition ${
                      categoryFilter === cat
                        ? "bg-amber-500/20 border-amber-400/50 text-amber-300"
                        : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {cat}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {newsData?.updated_at && (
                  <span className="text-[11px] text-slate-500">
                    Updated {new Date(newsData.updated_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => setShowManageFeeds((v) => !v)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium"
                >
                  <Settings2 className="w-3.5 h-3.5 text-slate-400" />
                  Manage Feeds ({newsData?.feeds.length ?? 0})
                </button>
                <button
                  type="button"
                  disabled={localBadgesLoading}
                  onClick={() => void handleRunLocalBadges()}
                  title="Scan player-pool news locally for Injury Risk, Closer Committee, Role Change & Pitch-Mix tags"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 font-semibold disabled:opacity-50"
                >
                  {localBadgesLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Cpu className="w-3.5 h-3.5" />
                  )}
                  {localBadges ? "Re-tag Badges (Local)" : "Tag Player Pool (Local)"}
                </button>
                <button
                  type="button"
                  disabled={digestLoading}
                  onClick={() => void handleGenerateDigest(Boolean(digest))}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 font-semibold disabled:opacity-50"
                >
                  {digestLoading ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  {digest ? "Refresh AI Digest" : "AI Draft Digest"}
                </button>
                <button
                  type="button"
                  disabled={newsRefreshing}
                  onClick={() => void loadNews(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
                >
                  {newsRefreshing ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="w-3.5 h-3.5" />
                  )}
                  Refresh Wire
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="flex items-center gap-1 bg-slate-950 border border-slate-800 rounded-lg p-0.5">
                {[
                  { id: "all", label: "All Topics" },
                  { id: "injury", label: "Injury / IL" },
                  { id: "closer", label: "Closers" },
                  { id: "prospect", label: "Prospects" },
                  { id: "transaction", label: "Transactions" },
                ].map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTopicFilter(t.id)}
                    className={`px-2 py-1 rounded-md font-medium transition ${
                      topicFilter === t.id
                        ? "bg-cyan-500/20 text-cyan-300"
                        : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              <label className="inline-flex items-center gap-1.5 text-amber-300 cursor-pointer select-none px-1">
                <input
                  type="checkbox"
                  checked={onlyTaggedNews}
                  onChange={(e) => setOnlyTaggedNews(e.target.checked)}
                  className="accent-amber-400"
                />
                Scratch Pad Only
              </label>

              <label className="inline-flex items-center gap-1.5 text-emerald-300 cursor-pointer select-none px-1">
                <input
                  type="checkbox"
                  checked={onlyMyTeamNews}
                  onChange={(e) => setOnlyMyTeamNews(e.target.checked)}
                  className="accent-emerald-400"
                />
                My Team Only
              </label>

              <div className="relative flex-1 min-w-[200px]">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={newsSearch}
                  onChange={(e) => setNewsSearch(e.target.value)}
                  placeholder="Search headline, source, player..."
                  className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400"
                />
              </div>
            </div>
          </div>

          {newsError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {newsError}
            </div>
          )}

          {/* Manage RSS Feeds Panel */}
          {showManageFeeds && (
            <div className="bg-[#0d1424] border border-slate-700 rounded-xl p-4 space-y-3 text-xs">
              <div className="font-bold text-slate-200">Custom &amp; Preloaded Fantasy Baseball RSS Feeds</div>
              <form onSubmit={(e) => void handleAddFeed(e)} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                <input
                  type="text"
                  value={newFeedPub}
                  onChange={(e) => setNewFeedPub(e.target.value)}
                  placeholder="Source (e.g. Lance Brozdowski Substack)"
                  className="sm:col-span-3 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="url"
                  value={newFeedUrl}
                  onChange={(e) => setNewFeedUrl(e.target.value)}
                  placeholder="https://.../feed"
                  className="sm:col-span-5 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="text"
                  value={newFeedCat}
                  onChange={(e) => setNewFeedCat(e.target.value)}
                  placeholder="Category"
                  className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <button
                  type="submit"
                  disabled={addingFeed}
                  className="sm:col-span-2 inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold disabled:opacity-50"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add Feed
                </button>
              </form>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-1.5 max-h-48 overflow-y-auto">
                {(newsData?.feeds ?? []).map((f) => (
                  <div
                    key={f.id}
                    className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800"
                  >
                    <div className="min-w-0">
                      <span className="font-semibold text-slate-200">{f.publisher}</span>{" "}
                      <span className="text-[10px] text-amber-300">({f.category})</span>
                      <div className="text-[10px] text-slate-500 truncate">{f.url}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteFeed(f.id)}
                      className="p-1 text-slate-500 hover:text-rose-400 shrink-0"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Local Role & Injury Tagger */}
          {localBadges && (
            <div className="bg-[#0d1424] border border-emerald-500/35 rounded-xl p-4 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold text-emerald-300 flex items-center gap-2">
                  <Cpu className="w-4 h-4" />
                  Local Role &amp; Injury Badges ({localBadges.badges.length} players from {localBadges.articles_scanned} headlines)
                </div>
                <span className="text-[10px] font-mono text-slate-500">{localBadges.model_used}</span>
              </div>
              {localBadges.badges.length === 0 ? (
                <div className="text-slate-400">No high-signal player alerts extracted in the latest headlines.</div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2">
                  {localBadges.badges.map((b, idx) => {
                    const pillCls =
                      b.severity === "high"
                        ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                        : b.severity === "positive"
                        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                        : "bg-amber-500/15 border-amber-500/35 text-amber-300";
                    return (
                      <div
                        key={`${b.player_name}-${idx}`}
                        className="bg-slate-950/60 border border-slate-800 rounded-lg p-2.5 space-y-1"
                      >
                        <div className="flex items-center justify-between gap-2">
                          {b.player_id ? (
                            <button
                              type="button"
                              onClick={() => onSelectPlayer(b.player_id!)}
                              className="font-semibold text-cyan-300 hover:underline truncate text-left"
                            >
                              {b.player_name} {b.team ? `(${b.team})` : ""}
                            </button>
                          ) : (
                            <span className="font-semibold text-slate-200 truncate">
                              {b.player_name} {b.team ? `(${b.team})` : ""}
                            </span>
                          )}
                          <span className={`px-1.5 py-0.2 rounded border text-[10px] font-semibold shrink-0 ${pillCls}`}>
                            {b.tag_type}
                          </span>
                        </div>
                        {b.note && <div className="text-[11px] text-slate-300 leading-snug">{b.note}</div>}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* AI Draft Digest */}
          {digest && (
            <div className="bg-[#0d1424] border border-amber-500/35 rounded-xl p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold text-sm text-amber-300 flex items-center gap-2">
                  <Sparkles className="w-4 h-4" />
                  {digest.headline}
                </div>
                <span className="text-[10px] text-slate-500">{digest.model_used}</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
                {[
                  { title: "Injury & IL Alerts", items: digest.injury_alerts, cls: "border-rose-500/30 text-rose-300" },
                  { title: "Closer & Role Shifts", items: digest.role_and_closer_shifts, cls: "border-emerald-500/30 text-emerald-300" },
                  { title: "Breakout & Stash Buzz", items: digest.breakout_and_stash_buzz, cls: "border-cyan-500/30 text-cyan-300" },
                  { title: "My Players Watch", items: digest.my_players_watch, cls: "border-amber-500/30 text-amber-300" },
                ].map((box) => (
                  <div key={box.title} className={`bg-slate-950/75 border rounded-lg p-3 space-y-1.5 ${box.cls}`}>
                    <div className="text-[10px] font-bold uppercase tracking-wider">{box.title}</div>
                    {box.items.length === 0 ? (
                      <div className="text-slate-500 text-[11px]">No items flagged.</div>
                    ) : (
                      <ul className="list-disc pl-4 space-y-1 text-slate-300">
                        {box.items.map((it, idx) => (
                          <li key={idx}>{it}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Article List */}
          {newsLoading && !newsData ? (
            <div className="py-16 text-center text-sm text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-amber-400" />
              Fetching Fantasy Baseball RSS &amp; Official MLB Transactions...
            </div>
          ) : filteredArticles.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
              No articles match the current filters.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {filteredArticles.map((art, idx) => (
                <div
                  key={`${art.url}-${idx}`}
                  className="bg-[#0d1424] border border-slate-800 hover:border-slate-700 rounded-xl p-4 flex flex-col justify-between gap-2.5"
                >
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300 font-bold">
                          {art.publisher}
                        </span>
                        <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">
                          {art.category}
                        </span>
                        {(art.topics || []).map((t) => (
                          <span key={t} className={`px-1.5 py-0.5 rounded border font-semibold ${topicChipCls(t)}`}>
                            {topicLabel(t)}
                          </span>
                        ))}
                      </div>
                      <span className="text-slate-500">{fmtRelDate(art.published_at)}</span>
                    </div>

                    <a
                      href={art.url}
                      target="_blank"
                      rel="noreferrer"
                      className="block text-sm font-semibold text-slate-100 hover:text-amber-300 leading-snug"
                    >
                      {art.title}{" "}
                      <ExternalLink className="w-3 h-3 inline text-slate-500 ml-0.5" />
                    </a>

                    {art.summary && (
                      <p className="text-xs text-slate-400 line-clamp-2 leading-relaxed">{art.summary}</p>
                    )}
                  </div>

                  {(art.matched_players || []).length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/70">
                      {art.matched_players.map((mp) => (
                        <button
                          key={mp.player_id}
                          type="button"
                          onClick={() => onSelectPlayer(mp.player_id)}
                          className={`px-2 py-0.5 rounded-md border text-[10px] font-semibold transition ${
                            mp.draft_status === "my_team"
                              ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                              : mp.tag
                              ? "bg-amber-500/20 border-amber-500/45 text-amber-300"
                              : "bg-slate-900 border-slate-700 text-slate-200 hover:border-amber-400/50"
                          }`}
                        >
                          {mp.name}
                          {mp.team ? ` (${mp.team})` : ""}
                          {mp.roster_status && mp.roster_status !== "ACT" ? ` · ${mp.roster_status}` : ""}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        /* Analyst Video Zone */
        <div className="space-y-4">
          {/* Analyze Any URL Bar */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={pasteVideoUrl}
                onChange={(e) => setPasteVideoUrl(e.target.value)}
                placeholder="Paste any Fantasy Baseball YouTube video URL or video ID for AI transcript breakdown..."
                className="flex-1 min-w-[240px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-400"
              />
              <button
                type="button"
                disabled={analyzingId === "__paste__" || !pasteVideoUrl.trim()}
                onClick={() => void handleAnalyzeVideo(pasteVideoUrl.trim(), true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-white font-bold disabled:opacity-40"
              >
                {analyzingId === "__paste__" ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                Analyze Video URL
              </button>
              <button
                type="button"
                onClick={() => setShowManageChannels((v) => !v)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-medium"
              >
                <Settings2 className="w-3.5 h-3.5 text-slate-400" />
                Manage Channels ({ytData?.channels.length ?? 0})
              </button>
              <button
                type="button"
                disabled={ytRefreshing}
                onClick={() => void loadYouTube(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
              >
                {ytRefreshing ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="w-3.5 h-3.5" />
                )}
                Refresh Videos
              </button>
              {ytData?.updated_at && (
                <span className="text-[11px] text-slate-500">
                  Updated {new Date(ytData.updated_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                </span>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={channelFilter}
                onChange={(e) => setChannelFilter(e.target.value)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200"
              >
                <option value="all">All Channels</option>
                {(ytData?.channels ?? []).map((ch) => (
                  <option key={ch.channel_id} value={ch.channel_id}>
                    {ch.name}
                  </option>
                ))}
              </select>

              <label className="inline-flex items-center gap-1.5 text-amber-300 cursor-pointer select-none px-1">
                <input
                  type="checkbox"
                  checked={onlyTaggedYt}
                  onChange={(e) => setOnlyTaggedYt(e.target.checked)}
                  className="accent-amber-400"
                />
                Scratch Pad Only
              </label>

              <label className="inline-flex items-center gap-1.5 text-emerald-300 cursor-pointer select-none px-1">
                <input
                  type="checkbox"
                  checked={onlyMyTeamYt}
                  onChange={(e) => setOnlyMyTeamYt(e.target.checked)}
                  className="accent-emerald-400"
                />
                My Team Only
              </label>

              <div className="relative flex-1 min-w-[200px]">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={ytSearch}
                  onChange={(e) => setYtSearch(e.target.value)}
                  placeholder="Search video title, channel, or player..."
                  className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-400"
                />
              </div>
            </div>
          </div>

          {ytError && (
            <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {ytError}
            </div>
          )}

          {/* Manage YouTube Channels */}
          {showManageChannels && (
            <div className="bg-[#0d1424] border border-slate-700 rounded-xl p-4 space-y-3 text-xs">
              <div className="font-bold text-slate-200">Subscribed Fantasy Baseball YouTube Channels</div>
              <form onSubmit={(e) => void handleAddChannel(e)} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                <input
                  type="text"
                  value={newChannelInput}
                  onChange={(e) => setNewChannelInput(e.target.value)}
                  placeholder="@handle, channel URL, or UC... ID"
                  className="sm:col-span-6 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <input
                  type="text"
                  value={newChannelCat}
                  onChange={(e) => setNewChannelCat(e.target.value)}
                  placeholder="Category"
                  className="sm:col-span-4 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
                <button
                  type="submit"
                  disabled={addingChannel}
                  className="sm:col-span-2 inline-flex items-center justify-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-white font-bold disabled:opacity-50"
                >
                  {addingChannel ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                  Add Channel
                </button>
              </form>
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-1.5">
                {(ytData?.channels ?? []).map((ch) => (
                  <div
                    key={ch.channel_id}
                    className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-200 truncate">{ch.name}</div>
                      <div className="text-[10px] text-slate-500 truncate">
                        {ch.handle || ch.channel_id} · {ch.category}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteChannel(ch.channel_id)}
                      className="p-1 text-slate-500 hover:text-rose-400 shrink-0"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Standalone pasted video breakdown */}
          {standaloneAnalysis && (
            <div className="bg-[#0d1424] border border-rose-500/35 rounded-xl p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <a
                  href={standaloneAnalysis.video_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm font-bold text-slate-100 hover:text-amber-300"
                >
                  {standaloneAnalysis.title} <ExternalLink className="w-3.5 h-3.5 inline ml-1" />
                </a>
                <button
                  type="button"
                  onClick={() => setStandaloneAnalysis(null)}
                  className="text-xs text-slate-400 hover:text-slate-200"
                >
                  Dismiss
                </button>
              </div>
              {renderAnalysisBox(standaloneAnalysis)}
            </div>
          )}

          {/* Video Grid */}
          {ytLoading && !ytData ? (
            <div className="py-16 text-center text-sm text-slate-400">
              <Loader2 className="w-5 h-5 animate-spin mx-auto mb-2 text-rose-400" />
              Loading Fantasy Baseball YouTube channels...
            </div>
          ) : filteredVideos.length === 0 ? (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400">
              No videos matched your filters. Click Refresh Videos or Manage Channels to verify handles.
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {filteredVideos.map((v) => {
                const analysis = expandedAnalyses[v.video_id] ?? v.analysis ?? null;
                const isOpen = openAnalysisIds[v.video_id] ?? false;
                const isBusy = analyzingId === v.video_id;

                return (
                  <div
                    key={v.video_id}
                    className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5"
                  >
                    <div className="flex gap-3">
                      <a
                        href={v.video_url}
                        target="_blank"
                        rel="noreferrer"
                        className="w-36 h-20 rounded-lg overflow-hidden bg-slate-950 border border-slate-800 shrink-0"
                      >
                        <img
                          src={v.thumbnail_url}
                          alt={v.title}
                          className="w-full h-full object-cover"
                          loading="lazy"
                        />
                      </a>
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center justify-between gap-2 text-[10px]">
                          <span className="px-2 py-0.5 rounded bg-rose-500/15 text-rose-300 font-bold truncate">
                            {v.channel_name}
                          </span>
                          <span className="text-slate-500 shrink-0">{fmtRelDate(v.published_at)}</span>
                        </div>
                        <a
                          href={v.video_url}
                          target="_blank"
                          rel="noreferrer"
                          className="block text-sm font-semibold text-slate-100 hover:text-amber-300 line-clamp-2 leading-snug"
                        >
                          {v.title}
                        </a>
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          {analysis ? (
                            <button
                              type="button"
                              onClick={() =>
                                setOpenAnalysisIds((prev) => ({
                                  ...prev,
                                  [v.video_id]: !prev[v.video_id],
                                }))
                              }
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/35 text-[11px] font-semibold text-emerald-300"
                            >
                              <Sparkles className="w-3 h-3" />
                              {isOpen ? "Hide Analysis" : "View Analysis"}
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleAnalyzeVideo(v.video_id, false)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-[11px] font-semibold text-amber-300 disabled:opacity-50"
                            >
                              {isBusy ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Sparkles className="w-3 h-3" />
                              )}
                              {isBusy ? "Analyzing..." : "AI Analyze"}
                            </button>
                          )}
                          <a
                            href={v.video_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[11px] text-slate-400 hover:text-slate-200 inline-flex items-center gap-1"
                          >
                            Watch <ExternalLink className="w-3 h-3" />
                          </a>
                        </div>
                      </div>
                    </div>

                    {(v.matched_players || []).length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/70">
                        {v.matched_players.map((mp) => (
                          <button
                            key={mp.player_id}
                            type="button"
                            onClick={() => onSelectPlayer(mp.player_id)}
                            className={`px-2 py-0.5 rounded-md border text-[10px] font-semibold ${
                              mp.draft_status === "my_team"
                                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                                : mp.tag
                                ? "bg-amber-500/20 border-amber-500/45 text-amber-300"
                                : "bg-slate-900 border-slate-700 text-slate-200 hover:border-amber-400/50"
                            }`}
                          >
                            {mp.name} {mp.team ? `(${mp.team})` : ""}
                          </button>
                        ))}
                      </div>
                    )}

                    {analysis && isOpen && renderAnalysisBox(analysis)}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
