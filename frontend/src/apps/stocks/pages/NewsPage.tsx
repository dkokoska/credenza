import React, { useEffect, useMemo, useState } from "react";
import {
  Bookmark,
  BookmarkCheck,
  Briefcase,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileText,
  Flame,
  Landmark,
  Layers,
  Newspaper,
  RefreshCw,
  Search,
  Sparkles,
  Tag,
  UserCheck,
  X,
  Youtube,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { DeepReadModal } from "../../../core/components/DeepReadModal";
import { api } from "../api";
import { CongressTapePanel } from "../components/CongressTapePanel";
import { InfoTooltip } from "../components/InfoTooltip";
import { InsiderForm4FeedPanel } from "../components/InsiderForm4FeedPanel";
import { PreBuyPillButton } from "../components/PreBuyPillButton";
import { SecFilingsFeedPanel } from "../components/SecFilingsFeedPanel";
import type {
  NewsDigestResponse,
  NewsFeedResponse,
  PreBuyItem,
  PreBuyStage,
  StockSummary,
  WsjArticle,
} from "../types";
import { publisherBadgeStyle, scoreTextColor } from "../utils/format";

const YouTubePage = React.lazy(() =>
  import("./YouTubePage").then((m) => ({ default: m.YouTubePage }))
);

interface Props {
  watchlist?: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  refreshVersion?: number;
  initialView?: "news" | "filings" | "form4" | "congress" | "videos";
  openNonce?: number;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onRemovePreBuy?: (symbol: string) => Promise<void> | void;
  onSelectStock: (symbol: string) => void;
}

interface StoryCluster {
  primary: WsjArticle;
  related: WsjArticle[];
  publishers: string[];
  tickers: string[];
  isOwned: boolean;
}

const STOP_WORDS = new Set([
  "the", "and", "for", "with", "that", "this", "from", "into", "over", "after",
  "under", "about", "amid", "says", "said", "will", "could", "would", "what",
  "when", "where", "why", "how", "more", "than", "are", "was", "were", "have",
  "has", "had", "not", "but", "you", "your", "our", "out", "new", "top", "big",
  "stock", "stocks", "market", "markets", "shares", "inc", "corp", "company",
  "report", "reports", "quarter", "year", "wall", "street", "today", "week",
]);

function significantTokens(title: string): Set<string> {
  const words = title
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, " ")
    .split(/\s+/)
    .filter((w) => w.length >= 3 && !STOP_WORDS.has(w));
  return new Set(words);
}

function areTitlesRelated(
  tokensA: Set<string>,
  tickersA: string[],
  tokensB: Set<string>,
  tickersB: string[]
): boolean {
  if (tokensA.size === 0 || tokensB.size === 0) return false;
  let overlap = 0;
  for (const t of tokensA) {
    if (tokensB.has(t)) overlap++;
  }
  const union = tokensA.size + tokensB.size - overlap;
  const jaccard = union > 0 ? overlap / union : 0;
  if (overlap >= 3 || jaccard >= 0.42) return true;
  if (overlap >= 2 && tickersA.length > 0 && tickersA.some((sym) => tickersB.includes(sym))) {
    return true;
  }
  return false;
}

function timeAgo(iso?: string | null): { label: string; isNew: boolean } {
  if (!iso) return { label: "", isNew: false };
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return { label: "", isNew: false };
  const diffMin = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (diffMin < 1) return { label: "Just now", isNew: true };
  if (diffMin < 60) return { label: `${diffMin}m ago`, isNew: true };
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) return { label: `${diffHrs}h ago`, isNew: false };
  const diffDays = Math.floor(diffHrs / 24);
  if (diffDays < 7) return { label: `${diffDays}d ago`, isNew: false };
  return { label: new Date(ms).toLocaleDateString(), isNew: false };
}

function toneBadgeClass(tone: string): string {
  switch (tone) {
    case "Bullish":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "Bearish":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
}

export const NewsPage: React.FC<Props> = ({
  watchlist = [],
  ownedSymbols,
  prebuyMap,
  refreshVersion = 0,
  initialView,
  openNonce = 0,
  onStagePreBuy,
  onRemovePreBuy,
  onSelectStock,
}) => {
  const [scoopTab, setScoopTab] = useState<"news" | "filings" | "form4" | "congress" | "videos">(initialView ?? "news");

  useEffect(() => {
    if (openNonce > 0 && initialView) {
      setScoopTab(initialView);
    }
  }, [initialView, openNonce]);
  const [data, setData] = useState<NewsFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedSource, setSelectedSource] = useState<string>("ALL");
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [selectedTier, setSelectedTier] = useState<"ALL" | "direct" | "sector" | "macro">("ALL");
  const [sortMode, setSortMode] = useState<"latest" | "relevance">("latest");
  const [selectedTicker, setSelectedTicker] = useState<string | null>(null);
  const [onlyWatchlist, setOnlyWatchlist] = useState<boolean>(false);
  const [onlyPortfolio, setOnlyPortfolio] = useState<boolean>(false);
  const [groupStories, setGroupStories] = useState<boolean>(true);
  const [search, setSearch] = useState<string>("");

  // AI News Digest state
  const [digest, setDigest] = useState<NewsDigestResponse | null>(null);
  const [digestLoading, setDigestLoading] = useState(false);
  const [digestCollapsed, setDigestCollapsed] = useState(false);
  const [digestError, setDigestError] = useState<string | null>(null);
  const [deepReadTarget, setDeepReadTarget] = useState<{ url: string; title: string } | null>(null);

  const loadNews = async (force = false) => {
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getNews(force);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load news feed");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    if (initialView === "form4") {
      setScoopTab("form4");
    } else if (initialView === "news") {
      setScoopTab("news");
    }
  }, [initialView]);

  useEffect(() => {
    loadNews(false);
    api
      .getCachedNewsDigest()
      .then((res) => {
        if (res) setDigest(res);
      })
      .catch(() => {});
  }, [refreshVersion]);

  const handleGenerateDigest = async (forceRefresh = false) => {
    setDigestLoading(true);
    setDigestError(null);
    try {
      const res = await api.generateNewsDigest(forceRefresh);
      setDigest(res);
      setDigestCollapsed(false);
    } catch (err) {
      setDigestError(err instanceof Error ? err.message : "Failed to generate news pulse");
    } finally {
      setDigestLoading(false);
    }
  };

  const stockScoreMap = useMemo(() => {
    const map: Record<string, StockSummary> = {};
    for (const s of watchlist) {
      map[s.symbol] = s;
    }
    return map;
  }, [watchlist]);

  const sources = useMemo(() => {
    if (data?.sources && data.sources.length > 0) return data.sources;
    const set = new Set<string>();
    for (const art of data?.articles ?? []) {
      if (art.publisher) set.add(art.publisher);
    }
    return Array.from(set);
  }, [data]);

  const sourceCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const art of data?.articles ?? []) {
      counts[art.publisher] = (counts[art.publisher] ?? 0) + 1;
    }
    return counts;
  }, [data]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const art of data?.articles ?? []) {
      if (selectedSource !== "ALL" && art.publisher !== selectedSource) continue;
      counts[art.category] = (counts[art.category] ?? 0) + 1;
    }
    return counts;
  }, [data, selectedSource]);

  const watchlistMentionCount = useMemo(
    () =>
      (data?.articles ?? []).filter(
        (a) =>
          (selectedSource === "ALL" || a.publisher === selectedSource) &&
          a.tickers.length > 0
      ).length,
    [data, selectedSource]
  );

  const portfolioMentionCount = useMemo(() => {
    if (!ownedSymbols || ownedSymbols.size === 0) return 0;
    return (data?.articles ?? []).filter(
      (a) =>
        (selectedSource === "ALL" || a.publisher === selectedSource) &&
        a.tickers.some((sym) => ownedSymbols.has(sym))
    ).length;
  }, [data, selectedSource, ownedSymbols]);

  const trendingTickers = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const art of data?.articles ?? []) {
      for (const sym of art.tickers ?? []) {
        counts[sym] = (counts[sym] ?? 0) + 1;
      }
    }
    return Object.entries(counts)
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 10)
      .map(([symbol, count]) => ({
        symbol,
        count,
        score: stockScoreMap[symbol]?.composite_score ?? null,
        owned: Boolean(ownedSymbols?.has(symbol)),
      }));
  }, [data, stockScoreMap, ownedSymbols]);

  const tierCounts = useMemo(() => {
    const articles = data?.articles ?? [];
    const counts = { direct: 0, sector: 0, macro: 0 };
    for (const a of articles) {
      if (a.relevance_tier === "direct") counts.direct += 1;
      else if (a.relevance_tier === "sector") counts.sector += 1;
      else counts.macro += 1;
    }
    return counts;
  }, [data]);

  const filteredArticles = useMemo(() => {
    const articles = data?.articles ?? [];
    const q = search.trim().toLowerCase();
    const list = articles.filter((art) => {
      if (selectedSource !== "ALL" && art.publisher !== selectedSource) return false;
      if (selectedCategory !== "ALL" && art.category !== selectedCategory) return false;
      if (selectedTier !== "ALL") {
        const t = art.relevance_tier === "direct" || art.relevance_tier === "sector" ? art.relevance_tier : "macro";
        if (t !== selectedTier) return false;
      }
      if (selectedTicker && !art.tickers.includes(selectedTicker)) return false;
      if (onlyWatchlist && art.tickers.length === 0) return false;
      if (onlyPortfolio && (!ownedSymbols || !art.tickers.some((s) => ownedSymbols.has(s)))) {
        return false;
      }
      if (q) {
        const hay = `${art.title} ${art.summary ?? ""} ${art.publisher} ${art.tickers.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if (sortMode === "relevance") {
      const rank = (t?: string | null) => (t === "direct" ? 0 : t === "sector" ? 1 : 2);
      return [...list].sort((a, b) => {
        const rd = rank(a.relevance_tier) - rank(b.relevance_tier);
        if (rd !== 0) return rd;
        const sd = (b.relevance_score ?? 0) - (a.relevance_score ?? 0);
        if (sd !== 0) return sd;
        return (b.published_at || "").localeCompare(a.published_at || "");
      });
    }
    return list;
  }, [
    data,
    selectedSource,
    selectedCategory,
    selectedTier,
    sortMode,
    selectedTicker,
    onlyWatchlist,
    onlyPortfolio,
    ownedSymbols,
    search,
  ]);

  const storyClusters = useMemo<StoryCluster[]>(() => {
    const isArtOwned = (a: WsjArticle) =>
      Boolean(ownedSymbols && a.tickers.some((s) => ownedSymbols.has(s)));

    if (!groupStories) {
      return filteredArticles.map((art) => ({
        primary: art,
        related: [],
        publishers: [art.publisher],
        tickers: art.tickers,
        isOwned: isArtOwned(art),
      }));
    }

    const clusters: {
      primary: WsjArticle;
      tokens: Set<string>;
      related: WsjArticle[];
      publishers: Set<string>;
      tickers: Set<string>;
    }[] = [];

    for (const art of filteredArticles) {
      const toks = significantTokens(art.title);
      let matched = false;
      for (const cl of clusters) {
        if (areTitlesRelated(cl.tokens, cl.primary.tickers, toks, art.tickers)) {
          cl.related.push(art);
          cl.publishers.add(art.publisher);
          for (const t of art.tickers) cl.tickers.add(t);
          matched = true;
          break;
        }
      }
      if (!matched) {
        clusters.push({
          primary: art,
          tokens: toks,
          related: [],
          publishers: new Set([art.publisher]),
          tickers: new Set(art.tickers),
        });
      }
    }

    return clusters.map((cl) => {
      const allTickers = Array.from(cl.tickers).sort();
      return {
        primary: cl.primary,
        related: cl.related,
        publishers: Array.from(cl.publishers),
        tickers: allTickers,
        isOwned: Boolean(ownedSymbols && allTickers.some((s) => ownedSymbols.has(s))),
      };
    });
  }, [filteredArticles, groupStories, ownedSymbols]);

  return (
    <div className="space-y-4">
      <FolderTabShell
        ariaLabel="Media Coverage sections"
        activeTab={scoopTab}
        onTabChange={(id) => setScoopTab(id as "news" | "filings" | "form4" | "congress" | "videos")}
        tabs={[
          {
            id: "news",
            label: "News & Filings",
            icon: <Newspaper className="w-3.5 h-3.5" />,
            badge: data ? (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {data.articles.length}
              </span>
            ) : undefined,
          },
          {
            id: "filings",
            label: "10-Q / 10-K Filings",
            icon: <FileText className="w-3.5 h-3.5 text-cyan-400" />,
          },
          {
            id: "form4",
            label: "Form 4 Insider Filings",
            icon: <UserCheck className="w-3.5 h-3.5" />,
          },
          {
            id: "congress",
            label: "Congress Tape",
            icon: <Landmark className="w-3.5 h-3.5 text-amber-400" />,
          },
          {
            id: "videos",
            label: "Analyst Videos",
            icon: <Youtube className="w-3.5 h-3.5 text-rose-400" />,
          },
        ]}
        rightSlot={
          scoopTab === "news" && data ? (
            <>
              <span className="text-[11px] text-slate-500">
                Updated: {new Date(data.updated_at).toLocaleTimeString()}
              </span>
              <button
                type="button"
                onClick={() => loadNews(true)}
                disabled={refreshing}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
                {refreshing ? "Refreshing..." : "Refresh Feed"}
              </button>
            </>
          ) : undefined
        }
      />

      {scoopTab === "videos" ? (
        <React.Suspense
          fallback={<div className="py-12 text-center text-xs text-slate-400">Loading Analyst Videos...</div>}
        >
          <YouTubePage
            embedded
            ownedSymbols={ownedSymbols}
            prebuyMap={prebuyMap}
            refreshVersion={refreshVersion}
            onStagePreBuy={onStagePreBuy}
            onRemovePreBuy={onRemovePreBuy}
            onSelectStock={onSelectStock}
          />
        </React.Suspense>
      ) : scoopTab === "filings" ? (
        <SecFilingsFeedPanel
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onStagePreBuy={onStagePreBuy}
          onRemovePreBuy={onRemovePreBuy}
          onSelectStock={onSelectStock}
        />
      ) : scoopTab === "form4" ? (
        <InsiderForm4FeedPanel
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onStagePreBuy={onStagePreBuy}
          onRemovePreBuy={onRemovePreBuy}
          onSelectStock={onSelectStock}
        />
      ) : scoopTab === "congress" ? (
        <CongressTapePanel
          onSelectStock={onSelectStock}
          onStagePreBuy={onStagePreBuy}
        />
      ) : loading && !data ? (
        <div className="py-16 text-center text-sm text-slate-400">
          Fetching WSJ, Seeking Alpha, CNBC, MarketWatch, FT, Federal Reserve &amp; SEC EDGAR feeds...
        </div>
      ) : error && !data ? (
        <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
          {error}
        </div>
      ) : !data ? null : (
        <>

      {/* 1. AI News Digest & Market-Mover Pulse */}
      {digest ? (
        <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <Sparkles className="w-4 h-4 text-cyan-400" />
              <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
                <InfoTooltip term="news_catalyst_triage" showIcon>
                  <span>AI News Pulse</span>
                </InfoTooltip>
              </span>
              <span
                className={`px-2 py-0.5 rounded border text-[10px] font-bold ${toneBadgeClass(
                  digest.tone
                )}`}
              >
                Tone: {digest.tone}
              </span>
              <span className="text-[11px] text-slate-500">
                {new Date(digest.generated_at).toLocaleTimeString()}
              </span>
            </div>

            <div className="flex items-center gap-2">
              {digestError && <span className="text-xs text-rose-400">{digestError}</span>}
              <button
                type="button"
                onClick={() => handleGenerateDigest(true)}
                disabled={digestLoading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
              >
                <RefreshCw className={`w-3 h-3 ${digestLoading ? "animate-spin" : ""}`} />
                {digestLoading ? "Updating..." : "Regenerate"}
              </button>
              <button
                type="button"
                onClick={() => setDigestCollapsed((c) => !c)}
                className="p-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
                title={digestCollapsed ? "Expand news pulse" : "Collapse news pulse"}
              >
                {digestCollapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {!digestCollapsed && (
            <>
              <p className="text-xs text-slate-200 leading-relaxed">{digest.summary}</p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-400">
                    Top Developing Stories
                  </div>
                  <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {digest.top_stories.map((st, i) => (
                      <li key={i}>{st}</li>
                    ))}
                  </ul>
                </div>

                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
                    Stock &amp; Filing Catalysts
                  </div>
                  <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {digest.catalyst_highlights.map((ch, i) => (
                      <li key={i}>{ch}</li>
                    ))}
                  </ul>
                </div>
              </div>

              {digest.tickers.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                  <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                    In the News:
                  </span>
                  {digest.tickers.map((sym) => (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => onSelectStock(sym)}
                      className="px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[11px] font-semibold transition"
                    >
                      {sym}
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      ) : (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
            <div>
              <div className="text-xs font-semibold text-slate-100">
                AI News Digest &amp; Market-Mover Pulse
              </div>
              <div className="text-[11px] text-slate-400">
                Summarize the dominant market tone, top breaking stories, and SEC/stock catalysts across all 7 feeds
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {digestError && <span className="text-xs text-rose-400">{digestError}</span>}
            <button
              type="button"
              onClick={() => handleGenerateDigest(false)}
              disabled={digestLoading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
            >
              <Sparkles className={`w-3.5 h-3.5 ${digestLoading ? "animate-spin" : ""}`} />
              {digestLoading ? "Summarizing..." : "Generate AI News Pulse"}
            </button>
          </div>
        </div>
      )}

      {/* 3. Trending Tickers Strip */}
      {trendingTickers.length > 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-amber-300 mr-1">
            <Flame className="w-3.5 h-3.5 text-amber-400" />
            Trending:
          </span>
          {trendingTickers.map((t) => {
            const active = selectedTicker === t.symbol;
            return (
              <button
                key={t.symbol}
                type="button"
                onClick={() => setSelectedTicker(active ? null : t.symbol)}
                title={
                  t.score !== null
                    ? `${t.symbol}: ${t.count} mentions · Buy Score ${t.score.toFixed(1)}`
                    : `${t.symbol}: ${t.count} mentions`
                }
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] transition ${
                  active
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200 font-semibold"
                    : "bg-slate-900/80 hover:bg-slate-800 border-slate-800 text-slate-200"
                }`}
              >
                {t.owned && (
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" title="Owned in Portfolio" />
                )}
                <span className="font-bold">{t.symbol}</span>
                <span className="text-slate-500 tabular-nums">{t.count}</span>
                {t.score !== null && (
                  <span className={`tabular-nums font-semibold ${scoreTextColor(t.score)}`}>
                    {Math.round(t.score)}
                  </span>
                )}
              </button>
            );
          })}
          {selectedTicker && (
            <div className="ml-auto flex items-center gap-1.5">
              {onStagePreBuy && onRemovePreBuy && (
                <PreBuyPillButton
                  compact
                  symbol={selectedTicker}
                  item={prebuyMap?.[selectedTicker]}
                  onStage={onStagePreBuy}
                  onRemove={onRemovePreBuy}
                />
              )}
              <button
                type="button"
                onClick={() => onSelectStock(selectedTicker)}
                className="px-2.5 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold"
              >
                Open {selectedTicker} Detail &rarr;
              </button>
              <button
                type="button"
                onClick={() => setSelectedTicker(null)}
                className="p-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-400"
                title="Clear ticker filter"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      )}

      {/* Filters */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
        {/* Source Filter Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] uppercase tracking-wider text-slate-500 mr-1">
              Source:
            </span>
            <button
              onClick={() => setSelectedSource("ALL")}
              className={`px-2.5 py-1 rounded-md border text-xs transition ${
                selectedSource === "ALL"
                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
              }`}
            >
              All Sources ({data.articles.length})
            </button>
            {sources.map((src) => {
              const active = selectedSource === src;
              return (
                <button
                  key={src}
                  onClick={() => setSelectedSource(src)}
                  className={`px-2.5 py-1 rounded-md border text-xs transition ${
                    active
                      ? `${publisherBadgeStyle(src)} font-semibold`
                      : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  {src} ({sourceCounts[src] ?? 0})
                </button>
              );
            })}
          </div>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search headlines, summaries, or tickers..."
              className="w-72 pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
        </div>

        {/* Category, Portfolio, Watchlist & Grouping Row */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-slate-800/80">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] uppercase tracking-wider text-slate-500 mr-1">
              Topic:
            </span>
            <button
              onClick={() => setSelectedCategory("ALL")}
              className={`px-2.5 py-1 rounded-md border text-xs transition ${
                selectedCategory === "ALL"
                  ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
              }`}
            >
              All
            </button>
            {data.categories.map((cat) => (
              <button
                key={cat}
                onClick={() => setSelectedCategory(cat)}
                className={`px-2.5 py-1 rounded-md border text-xs transition ${
                  selectedCategory === cat
                    ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-300 font-semibold"
                    : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
                }`}
              >
                {cat} ({categoryCounts[cat] ?? 0})
              </button>
            ))}

            <button
              onClick={() => setOnlyPortfolio((prev) => !prev)}
              className={`ml-1 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs transition ${
                onlyPortfolio
                  ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-300 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <Briefcase className="w-3 h-3" />
              My Portfolio ({portfolioMentionCount})
            </button>

            <button
              onClick={() => setOnlyWatchlist((prev) => !prev)}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs transition ${
                onlyWatchlist
                  ? "bg-amber-500/20 border-amber-500/50 text-amber-300 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-300 hover:bg-slate-800"
              }`}
            >
              <Tag className="w-3 h-3" />
              Watchlist Mentions ({watchlistMentionCount})
            </button>
          </div>

          <button
            type="button"
            onClick={() => setGroupStories((g) => !g)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-xs transition ${
              groupStories
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300 font-medium"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
            title="Cluster duplicate headlines about the same story across multiple publishers"
          >
            <Layers className="w-3 h-3" />
            Group Related {groupStories ? "On" : "Off"}
          </button>

          <div className="inline-flex items-center rounded-md bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
            {(
              [
                { id: "ALL", label: "All" },
                { id: "direct", label: `Direct (${tierCounts.direct})` },
                { id: "sector", label: `Sector (${tierCounts.sector})` },
                { id: "macro", label: `Macro (${tierCounts.macro})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setSelectedTier(opt.id)}
                className={`px-2 py-0.5 rounded font-medium transition ${
                  selectedTier === opt.id
                    ? opt.id === "direct"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : opt.id === "sector"
                      ? "bg-cyan-500/20 text-cyan-300"
                      : "bg-slate-800 text-slate-100"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setSortMode((m) => (m === "latest" ? "relevance" : "latest"))}
            className={`px-2.5 py-1 rounded-md text-xs border transition ${
              sortMode === "relevance"
                ? "bg-amber-500/15 border-amber-500/40 text-amber-200 font-medium"
                : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
            title="Sort chronologically or prioritize Direct > Sector > Macro relevance"
          >
            Sort: {sortMode === "relevance" ? "Relevance" : "Latest"}
          </button>
        </div>
      </div>

      {/* Article Feed */}
      {storyClusters.length === 0 ? (
        <div className="py-14 text-center text-sm text-slate-500 bg-[#0d1424] border border-slate-800 rounded-xl">
          No articles match your current filter.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {storyClusters.map((cluster, idx) => {
            const art = cluster.primary;
            const ago = timeAgo(art.published_at);
            const multiCount = 1 + cluster.related.length;

            return (
              <article
                key={`${art.link}-${idx}`}
                className={`bg-[#0d1424] border rounded-xl p-4 flex flex-col justify-between gap-3 transition ${
                  cluster.isOwned
                    ? "border-emerald-500/40 hover:border-emerald-400/60"
                    : "border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                    <div className="flex flex-wrap items-center gap-1.5">
                      {cluster.publishers.map((pub) => (
                        <span
                          key={pub}
                          className={`px-1.5 py-0.5 rounded border font-bold tracking-wide text-[10px] ${publisherBadgeStyle(
                            pub
                          )}`}
                        >
                          {pub}
                        </span>
                      ))}
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-medium text-[10px]">
                        {art.category}
                      </span>
                      {art.relevance_tier && (
                        <span
                          title={art.relevance_reason || undefined}
                          className={`px-1.5 py-0.5 rounded border font-semibold text-[10px] capitalize ${
                            art.relevance_tier === "direct"
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                              : art.relevance_tier === "sector"
                              ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-300"
                              : "bg-slate-800/80 border-slate-700 text-slate-400"
                          }`}
                        >
                          {art.relevance_tier}
                        </span>
                      )}
                      {art.date_unknown && (
                        <span
                          className="px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[9px] font-semibold"
                          title="Date unknown — do not cite as a near-term catalyst"
                        >
                          Undated
                        </span>
                      )}
                      {multiCount > 1 && (
                        <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 font-semibold text-[10px]">
                          Multi-Source ({multiCount})
                        </span>
                      )}
                      {cluster.isOwned && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 font-bold text-[10px]">
                          OWNED
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5">
                      {ago.isNew && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-400/40 text-cyan-300 font-bold text-[9px] tracking-wider">
                          NEW
                        </span>
                      )}
                      {ago.label && (
                        <span
                          className="text-slate-400 tabular-nums"
                          title={art.published_at ? new Date(art.published_at).toLocaleString() : undefined}
                        >
                          {ago.label}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex items-start justify-between gap-2">
                    <a
                      href={art.link}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group flex items-start justify-between gap-2 min-w-0 flex-1"
                    >
                      <h2 className="text-sm font-semibold text-slate-100 group-hover:text-cyan-300 leading-snug transition">
                        {art.title}
                      </h2>
                      <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 shrink-0 mt-0.5" />
                    </a>
                    <button
                      type="button"
                      onClick={() => setDeepReadTarget({ url: art.link, title: art.title })}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-orange-500/10 hover:bg-orange-500/20 border border-orange-500/30 text-[10px] font-semibold text-orange-300 shrink-0 transition"
                      title="Extract clean article / IR press release via Firecrawl"
                    >
                      <Flame className="w-3 h-3" />
                      Deep Read
                    </button>
                  </div>

                  {art.summary && (
                    <p className="text-xs text-slate-400 leading-relaxed line-clamp-3">
                      {art.summary}
                    </p>
                  )}

                  {cluster.related.length > 0 && (
                    <div className="pt-1.5 space-y-1 border-t border-slate-800/60">
                      {cluster.related.slice(0, 3).map((rel, rIdx) => (
                        <a
                          key={`${rel.link}-${rIdx}`}
                          href={rel.link}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center gap-2 text-[11px] text-slate-400 hover:text-cyan-300 group"
                        >
                          <span
                            className={`px-1 py-0.5 rounded border text-[9px] font-bold shrink-0 ${publisherBadgeStyle(
                              rel.publisher
                            )}`}
                          >
                            {rel.publisher}
                          </span>
                          <span className="truncate">{rel.title}</span>
                          <ExternalLink className="w-3 h-3 opacity-50 group-hover:opacity-100 shrink-0" />
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {cluster.tickers.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80">
                    <span className="text-[10px] uppercase tracking-wider text-slate-500 mr-1">
                      Tickers:
                    </span>
                    {cluster.tickers.map((sym) => {
                      const isSymOwned = Boolean(ownedSymbols?.has(sym));
                      const isPreBuy = Boolean(prebuyMap?.[sym]);
                      return (
                        <div key={sym} className="inline-flex items-center">
                          <button
                            type="button"
                            onClick={() => onSelectStock(sym)}
                            className={`px-2 py-0.5 border text-[11px] font-semibold transition ${
                              onStagePreBuy && onRemovePreBuy ? "rounded-l" : "rounded"
                            } ${
                              isSymOwned
                                ? "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/40 text-emerald-300"
                                : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/35 text-cyan-300"
                            }`}
                            title={isSymOwned ? `${sym} (Owned in Portfolio)` : `Open ${sym} detail`}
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
                                  ? `${sym} is in Antechamber (click to remove)`
                                  : `Stage ${sym} to Antechamber (Researching)`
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
              </article>
            );
          })}
        </div>
      )}
        </>
      )}
      <DeepReadModal
        open={Boolean(deepReadTarget)}
        url={deepReadTarget?.url || ""}
        fallbackTitle={deepReadTarget?.title}
        onClose={() => setDeepReadTarget(null)}
      />
    </div>
  );
};
