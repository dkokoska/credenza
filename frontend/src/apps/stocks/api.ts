import { request } from "../../core/http";
import type {
  CatalystsResponse,
  CopilotMessage,
  CopilotResponse,
  EarningsCallAnalysisResponse,
  FilingBriefResponse,
  HydrationStatus,
  InsiderFeedResponse,
  InsiderTransactionItem,
  MarketChartResponse,
  MarketsOverviewResponse,
  MorningBriefResponse,
  NewsDigestResponse,
  NewsFeedResponse,
  OfficialYouTubeChannelResponse,
  PeerCompareAiResponse,
  PortfolioAiReviewResponse,
  PortfolioSummaryResponse,
  PreBuyAiRankResponse,
  PreBuyPromoteResponse,
  PreBuyStage,
  PreBuySummaryResponse,
  SecFilingDiffResponse,
  SecFilingsResponse,
  SettingsModel,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
  StockSummary,
  UniversePackInfo,
  YouTubeAnalysis,
  YouTubeChannel,
  YouTubeFeedResponse,
} from "./types";

export const api = {
  getStocks: () => request<StockSummary[]>("/api/stocks"),
  getBenchmarks: () => request<StockSummary[]>("/api/benchmarks"),
  getStockDetail: (symbol: string, period = "1Y") =>
    request<StockDetailResponse>(`/api/stocks/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`),
  getCatalysts: (symbol: string, forceRefresh = false) =>
    request<CatalystsResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/catalysts${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  compareStocks: (symbols: string[]) =>
    request<StockSummary[]>("/api/stocks/compare", {
      method: "POST",
      body: JSON.stringify({ symbols }),
    }),
  addToWatchlist: (symbol: string) =>
    request<StockSummary>(`/api/stocks/${encodeURIComponent(symbol)}`, { method: "POST" }),
  removeFromWatchlist: (symbol: string) =>
    request<{ removed: string }>(`/api/stocks/${encodeURIComponent(symbol)}`, { method: "DELETE" }),
  refreshSingleStock: (symbol: string) =>
    request<StockSummary>(`/api/stocks/${encodeURIComponent(symbol)}/refresh`, { method: "POST" }),
  refreshAll: () =>
    request<{ refreshed: number; failed: number; symbols: string[] }>("/api/stocks/refresh", {
      method: "POST",
    }),
  refreshPrices: () =>
    request<{ refreshed: number; failed: number; symbols: string[]; mode: string }>(
      "/api/stocks/refresh-prices",
      { method: "POST" }
    ),
  refreshValuations: (symbols?: string[], forceRefresh = false) =>
    request<{ refreshed: number; failed: number; symbols: string[] }>(
      "/api/stocks/refresh-valuations",
      {
        method: "POST",
        body: JSON.stringify({
          symbols: symbols && symbols.length > 0 ? symbols : null,
          force_refresh: forceRefresh,
        }),
      }
    ),
  getUniversePacks: () => request<UniversePackInfo[]>("/api/stocks/universe-packs"),
  seedUniversePack: (packId: string) =>
    request<{
      pack_id: string;
      label: string;
      added: number;
      refreshed: number;
      failed: number;
      total_symbols: number;
      packs: UniversePackInfo[];
    }>(`/api/stocks/universe-packs/${encodeURIComponent(packId)}/seed`, { method: "POST" }),
  saveNotes: (symbol: string, notes: string) =>
    request<{ symbol: string; notes: string }>(`/api/stocks/${encodeURIComponent(symbol)}/notes`, {
      method: "PUT",
      body: JSON.stringify({ notes }),
    }),
  getSettings: () => request<SettingsModel>("/api/settings"),
  saveSettings: (settings: SettingsModel) =>
    request<SettingsModel>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  getMarketsOverview: (forceRefresh = false) =>
    request<MarketsOverviewResponse>(`/api/markets/overview?force_refresh=${forceRefresh ? "true" : "false"}`),
  getMarketChart: (symbol: string, period = "1Y") =>
    request<MarketChartResponse>(`/api/markets/chart/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`),
  getNews: (forceRefresh = false) =>
    request<NewsFeedResponse>(`/api/news?force_refresh=${forceRefresh ? "true" : "false"}`),
  getCachedNewsDigest: () => request<NewsDigestResponse | null>("/api/news/digest"),
  generateNewsDigest: (force_refresh = false) =>
    request<NewsDigestResponse>("/api/news/digest", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
    }),
  getYouTubeFeed: (forceRefresh = false) =>
    request<YouTubeFeedResponse>(`/api/youtube/feed?force_refresh=${forceRefresh ? "true" : "false"}`),
  addYouTubeChannel: (channel_input: string, category = "Macro & Markets") =>
    request<YouTubeChannel>("/api/youtube/channels", {
      method: "POST",
      body: JSON.stringify({ channel_input, category }),
    }),
  removeYouTubeChannel: (channelId: string) =>
    request<{ removed: string }>(`/api/youtube/channels/${encodeURIComponent(channelId)}`, {
      method: "DELETE",
    }),
  analyzeYouTubeVideo: (url: string, force_refresh = false) =>
    request<YouTubeAnalysis>("/api/youtube/analyze", {
      method: "POST",
      body: JSON.stringify({ url, force_refresh }),
    }),
  getYouTubeAnalyses: () => request<YouTubeAnalysis[]>("/api/youtube/analyses"),
  getYouTubeAnalysesForStock: (symbol: string) =>
    request<YouTubeAnalysis[]>(`/api/youtube/analyses/${encodeURIComponent(symbol)}`),
  startHydrateFundamentals: (onlyMissing = true) =>
    request<HydrationStatus>(`/api/stocks/hydrate-fundamentals?only_missing=${onlyMissing ? "true" : "false"}`, {
      method: "POST",
    }),
  getHydrateStatus: () => request<HydrationStatus>("/api/stocks/hydrate-status"),
  getCachedMorningBrief: () => request<MorningBriefResponse | null>("/api/ai/brief"),
  generateMorningBrief: (force_refresh = false) =>
    request<MorningBriefResponse>("/api/ai/brief", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
    }),
  getCachedStockMemo: (symbol: string) =>
    request<StockMemoResponse | null>(`/api/ai/memo/${encodeURIComponent(symbol)}`),
  generateStockMemo: (symbol: string, force_refresh = false) =>
    request<StockMemoResponse>(`/api/ai/memo/${encodeURIComponent(symbol)}`, {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
    }),
  askCopilot: (question: string, history: Pick<CopilotMessage, "role" | "content">[]) =>
    request<CopilotResponse>("/api/ai/copilot", {
      method: "POST",
      body: JSON.stringify({ question, history }),
    }),
  getCachedPeerComparison: (symbols: string[]) =>
    request<PeerCompareAiResponse | null>(`/api/ai/compare?symbols=${encodeURIComponent(symbols.join(","))}`),
  generatePeerComparison: (symbols: string[], force_refresh = false) =>
    request<PeerCompareAiResponse>("/api/ai/compare", {
      method: "POST",
      body: JSON.stringify({ symbols, force_refresh }),
    }),
  getPortfolio: () => request<PortfolioSummaryResponse>("/api/portfolio"),
  addPortfolioHolding: (payload: { symbol: string; shares: number; avg_cost: number; notes: string }) =>
    request<PortfolioSummaryResponse>("/api/portfolio/holdings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePortfolioHolding: (symbol: string, payload: { shares: number; avg_cost: number; notes: string }) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/holdings/${encodeURIComponent(symbol)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deletePortfolioHolding: (symbol: string) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/holdings/${encodeURIComponent(symbol)}`, {
      method: "DELETE",
    }),
  updatePortfolioCash: (cash: number) =>
    request<PortfolioSummaryResponse>("/api/portfolio/cash", {
      method: "PUT",
      body: JSON.stringify({ cash }),
    }),
  getCachedPortfolioReview: () =>
    request<PortfolioAiReviewResponse | null>("/api/portfolio/ai-review"),
  generatePortfolioReview: (force_refresh = false) =>
    request<PortfolioAiReviewResponse>("/api/portfolio/ai-review", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
    }),
  getInsiderFeed: (forceRefresh = false) =>
    request<InsiderFeedResponse>(`/api/insider/feed?force_refresh=${forceRefresh ? "true" : "false"}`),
  getInsiderForStock: (symbol: string) =>
    request<InsiderTransactionItem[]>(`/api/insider/stock/${encodeURIComponent(symbol)}`),
  getPreBuy: () => request<PreBuySummaryResponse>("/api/prebuy"),
  upsertPreBuy: (payload: {
    symbol: string;
    stage?: PreBuyStage | string;
    target_entry?: number | null;
    stop_loss?: number | null;
    price_target?: number | null;
    planned_amount?: number | null;
    notes?: string;
  }) =>
    request<PreBuySummaryResponse>("/api/prebuy", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePreBuy: (
    symbol: string,
    payload: {
      stage?: PreBuyStage | string;
      target_entry?: number | null;
      stop_loss?: number | null;
      price_target?: number | null;
      planned_amount?: number | null;
      notes?: string;
    }
  ) =>
    request<PreBuySummaryResponse>(`/api/prebuy/${encodeURIComponent(symbol)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deletePreBuy: (symbol: string) =>
    request<PreBuySummaryResponse>(`/api/prebuy/${encodeURIComponent(symbol)}`, {
      method: "DELETE",
    }),
  promotePreBuy: (
    symbol: string,
    payload: { shares: number; avg_cost: number; notes?: string; deduct_cash?: boolean }
  ) =>
    request<PreBuyPromoteResponse>(`/api/prebuy/${encodeURIComponent(symbol)}/promote`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCachedPreBuyRanker: () =>
    request<PreBuyAiRankResponse | null>("/api/prebuy/ai-rank"),
  generatePreBuyRanker: (force_refresh = false) =>
    request<PreBuyAiRankResponse>("/api/prebuy/ai-rank", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
    }),
  getSecFilings: (symbol: string, forceRefresh = false) =>
    request<SecFilingsResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/filings?force_refresh=${forceRefresh ? "true" : "false"}`
    ),
  summarizeSecFiling: (
    symbol: string,
    payload: {
      accession_number: string;
      form: string;
      primary_document: string;
      filing_url: string;
      filing_date?: string | null;
      force_refresh?: boolean;
    }
  ) =>
    request<FilingBriefResponse>(`/api/stocks/${encodeURIComponent(symbol)}/filings/summarize`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCachedEarningsCall: (symbol: string) =>
    request<EarningsCallAnalysisResponse | null>(`/api/stocks/${encodeURIComponent(symbol)}/earnings-call`),
  analyzeEarningsCall: (
    symbol: string,
    payload: {
      transcript_text?: string;
      youtube_url?: string;
      quarter_label?: string;
      force_refresh?: boolean;
    }
  ) =>
    request<EarningsCallAnalysisResponse>(`/api/stocks/${encodeURIComponent(symbol)}/earnings-call`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getOfficialYouTube: (symbol: string, website?: string | null, forceRefresh = false) => {
    const params = new URLSearchParams();
    if (website) params.set("website", website);
    if (forceRefresh) params.set("force_refresh", "true");
    const qs = params.toString();
    return request<OfficialYouTubeChannelResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/official-youtube${qs ? `?${qs}` : ""}`
    );
  },
  getDurability: (symbol: string, forceRefresh = false) =>
    request<StockDurabilityResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/durability?force_refresh=${forceRefresh ? "true" : "false"}`
    ),
  getCachedSecFilingDiff: (symbol: string, form?: "10-Q" | "10-K") =>
    request<SecFilingDiffResponse | null>(
      `/api/stocks/${encodeURIComponent(symbol)}/filings/diff${form ? `?form=${encodeURIComponent(form)}` : ""}`
    ),
  diffSecFilings: (
    symbol: string,
    payload: { form: "10-Q" | "10-K"; force_refresh?: boolean }
  ) =>
    request<SecFilingDiffResponse>(`/api/stocks/${encodeURIComponent(symbol)}/filings/diff`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
