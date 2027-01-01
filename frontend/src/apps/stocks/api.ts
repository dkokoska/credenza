import { request } from "../../core/http";
import { IS_DEMO_MODE } from "../../demo/isDemo";
import type {
  AcademyGuideItem,
  AcademyReferenceData,
  AcademyTickerLabResponse,
  AcademyTickerWalkthrough,
  AiCreditBorrowerDetailResponse,
  AiCreditBorrowerProbeResponse,
  AiCreditPromotePayload,
  AiCreditResponse,
  AiDiffusionResponse,
  CatalystsResponse,
  CopilotMessage,
  CopilotResponse,
  EarningsCallAnalysisResponse,
  EarningsCallSearchResponse,
  EndgameAiReviewResponse,
  EndgamePlan,
  EndgameProjectionResponse,
  EndgameScenarioCompareResponse,
  EndgameScenarioItem,
  EndgameWorkspaceResponse,
  FilingBriefResponse,
  FinnhubPulseResponse,
  FinraShortFlowResponse,
  GuardrailSettings,
  GuardrailStatusResponse,
  GuardrailVerifyRequest,
  GuardrailVerifyResponse,
  HydrationStatus,
  InsiderFeedResponse,
  InsiderTransactionItem,
  LocalWatchlistDigestResponse,
  MacroAiForecastResponse,
  MacroHorizonResponse,
  AlexandriaBudgetStatus,
  CmeFedWatchResponse,
  EcbFxResponse,
  TickerAltDataResponse,
  MarketChartResponse,
  MarketsOverviewResponse,
  MorningBriefResponse,
  NewsDigestResponse,
  NewsFeedResponse,
  OfficialYouTubeChannelResponse,
  PeerCompareAiResponse,
  PortfolioAiReviewResponse,
  PortfolioCorrelationResponse,
  PortfolioCsvImportResponse,
  PortfolioHistoryResponse,
  PortfolioSummaryResponse,
  PortfolioSwapExecuteRequest,
  PortfolioSwapExecuteResponse,
  PortfolioSwapSimulateRequest,
  PortfolioSwapSimulateResponse,
  PortfolioTransactionItem,
  PositionSleeve,
  ClosedTradesScorecardResponse,
  PreBuyAiRankResponse,
  PreBuyPromoteResponse,
  PreBuyScorecardResponse,
  PreBuyStage,
  PreBuySummaryResponse,
  PreBuyTradeImpactResponse,
  RetailBuzzFeedResponse,
  SymbolRetailBuzzResponse,
  InvestorProfileSettings,
  PtBuilderContextResponse,
  PtBuilderInputs,
  PtBuilderOutput,
  PtCalibrationAuditItem,
  PtCustomSummaryItem,
  ScoringCalibrationPreviewResponse,
  ScoringOverviewResponse,
  ScoringPreviewRequest,
  SecFilingDiffResponse,
  SecFilingsResponse,
  SecQuarterlyFilingsFeedResponse,
  SettingsModel,
  StockAlertsResponse,
  StockDetailResponse,
  StockDurabilityResponse,
  StockMemoResponse,
  StockSummary,
  TacticalSignalsResponse,
  UniversePackInfo,
  ValuationUpgradeStatus,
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
  getCyclePtUpgradeStatus: () =>
    request<ValuationUpgradeStatus>("/api/stocks/upgrade-cycle-pts/status"),
  startCyclePtUpgrade: (
    symbols?: string[],
    limit?: number | null,
    forceRefresh = false,
    staleDays?: number | null
  ) =>
    request<ValuationUpgradeStatus>("/api/stocks/upgrade-cycle-pts", {
      method: "POST",
      body: JSON.stringify({
        symbols: symbols && symbols.length > 0 ? symbols : null,
        limit: limit ?? null,
        force_refresh: forceRefresh,
        stale_days: staleDays ?? null,
      }),
    }),
  cancelCyclePtUpgrade: () =>
    request<ValuationUpgradeStatus>("/api/stocks/upgrade-cycle-pts/cancel", {
      method: "POST",
    }),
  recalcBaselinePts: () =>
    request<{ recalculated: number }>("/api/stocks/recalc-baseline-pts", {
      method: "POST",
    }),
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
  getScoringOverview: (limit = 20) =>
    request<ScoringOverviewResponse>(`/api/settings/scoring-overview?limit=${limit}`),
  previewScoringCalibration: (payload: ScoringPreviewRequest) =>
    request<ScoringCalibrationPreviewResponse>("/api/settings/scoring-preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  saveSettings: (settings: SettingsModel) =>
    request<SettingsModel>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(settings),
    }),
  getMarketsOverview: (forceRefresh = false) =>
    request<MarketsOverviewResponse>(`/api/markets/overview?force_refresh=${forceRefresh ? "true" : "false"}`),
  getMacroHorizon: (forceRefresh = false) =>
    request<MacroHorizonResponse>(`/api/markets/macro-horizon?force_refresh=${forceRefresh ? "true" : "false"}`),
  getAiDiffusion: (forceRefresh = false) =>
    request<AiDiffusionResponse>(`/api/markets/ai-diffusion?force_refresh=${forceRefresh ? "true" : "false"}`),
  getAiCredit: (forceRefresh = false) =>
    request<AiCreditResponse>(`/api/markets/ai-credit?force_refresh=${forceRefresh ? "true" : "false"}`),
  getAiCreditBorrower: (slug: string, forceRefresh = false) =>
    request<AiCreditBorrowerDetailResponse>(
      `/api/markets/ai-credit/borrower/${encodeURIComponent(slug)}?force_refresh=${forceRefresh ? "true" : "false"}`
    ),
  probeAiCreditBorrower: (payload: { query: string; ticker?: string; bucket?: string }) =>
    request<AiCreditBorrowerProbeResponse>("/api/markets/ai-credit/borrower/probe", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  promoteAiCreditEntrant: (payload: AiCreditPromotePayload) =>
    request<{ slug: string; name: string; status: string }>("/api/markets/ai-credit/entrants/promote", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  dismissAiCreditEntrant: (slug: string) =>
    request<{ dismissed: string[] }>("/api/markets/ai-credit/entrants/dismiss", {
      method: "POST",
      body: JSON.stringify({ slug }),
    }),
  deleteCustomAiCreditBorrower: (slug: string) =>
    request<{ slug: string; status: string }>(`/api/markets/ai-credit/borrower/${encodeURIComponent(slug)}`, {
      method: "DELETE",
    }),
  getFedWatch: (forceRefresh = false) =>
    request<CmeFedWatchResponse>(`/api/markets/fedwatch?force_refresh=${forceRefresh ? "true" : "false"}`),
  getEcbFx: (forceRefresh = false) =>
    request<EcbFxResponse>(`/api/markets/fx-ecb?force_refresh=${forceRefresh ? "true" : "false"}`),
  getAlexandriaBudget: (includeRemote = false) =>
    request<AlexandriaBudgetStatus>(`/api/markets/alexandria/budget?include_remote=${includeRemote ? "true" : "false"}`),
  getTickerAltData: (symbol: string) =>
    request<TickerAltDataResponse>(`/api/stocks/${encodeURIComponent(symbol)}/alt-data`),
  fetchTickerAltData: (symbol: string, sections: string[], force = false) =>
    request<TickerAltDataResponse>(`/api/stocks/${encodeURIComponent(symbol)}/alt-data/fetch`, {
      method: "POST",
      body: JSON.stringify({ sections, force }),
      timeoutMs: 60_000,
    }),
  getCachedMacroForecast: () =>
    request<MacroAiForecastResponse | null>("/api/markets/macro-horizon/forecast"),
  generateMacroForecast: (force_refresh = false, local_only = false) =>
    request<MacroAiForecastResponse>("/api/markets/macro-horizon/forecast", {
      method: "POST",
      body: JSON.stringify({ force_refresh, local_only }),
      timeoutMs: 180_000,
    }),
  getMarketChart: (symbol: string, period = "1Y") =>
    request<MarketChartResponse>(`/api/markets/chart/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`),
  getNews: (forceRefresh = false) =>
    request<NewsFeedResponse>(`/api/news?force_refresh=${forceRefresh ? "true" : "false"}`),
  getCachedNewsDigest: () => request<NewsDigestResponse | null>("/api/news/digest"),
  generateNewsDigest: (force_refresh = false) =>
    request<NewsDigestResponse>("/api/news/digest", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
      timeoutMs: 180_000,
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
      timeoutMs: 180_000,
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
  generateMorningBrief: (force_refresh = false, local_only = false) =>
    request<MorningBriefResponse>("/api/ai/brief", {
      method: "POST",
      body: JSON.stringify({ force_refresh, local_only }),
      timeoutMs: 180_000,
    }),
  augmentMorningBrief: (local_only = false) =>
    request<MorningBriefResponse>("/api/ai/brief/update", {
      method: "POST",
      body: JSON.stringify({ force_refresh: true, local_only }),
      timeoutMs: 180_000,
    }),
  getCachedLocalWatchlistDigest: () =>
    request<LocalWatchlistDigestResponse | null>("/api/ai/local-watchlist-digest"),
  generateLocalWatchlistDigest: (force_refresh = false) =>
    request<LocalWatchlistDigestResponse>("/api/ai/local-watchlist-digest", {
      method: "POST",
      body: JSON.stringify({ force_refresh }),
      timeoutMs: 180_000,
    }),
  getCachedStockMemo: (symbol: string, lens: string = "balanced") =>
    request<StockMemoResponse | null>(
      `/api/ai/memo/${encodeURIComponent(symbol)}?lens=${encodeURIComponent(lens)}`
    ),
  getStockMemoStatus: (symbol: string, lens: string = "balanced") =>
    request<{
      symbol: string;
      lens: string;
      running: boolean;
      started_at: string | null;
      elapsed_sec: number | null;
    }>(`/api/ai/memo/${encodeURIComponent(symbol)}/status?lens=${encodeURIComponent(lens)}`),
  generateStockMemo: (symbol: string, force_refresh = false, lens: string = "balanced") =>
    request<StockMemoResponse>(`/api/ai/memo/${encodeURIComponent(symbol)}`, {
      method: "POST",
      body: JSON.stringify({ force_refresh, lens }),
      timeoutMs: 180_000,
    }),
  getStockSignalConflicts: (symbol: string) =>
    request<import("./types").StockSignalConflictsResponse>(
      `/api/ai/conflicts/${encodeURIComponent(symbol)}`
    ),
  askCopilot: (
    question: string,
    history: Pick<CopilotMessage, "role" | "content">[],
    active_symbol?: string | null
  ) =>
    request<CopilotResponse>("/api/ai/copilot", {
      method: "POST",
      body: JSON.stringify({ question, history, active_symbol: active_symbol || undefined }),
      timeoutMs: 180_000,
    }),
  getCachedPeerComparison: (symbols: string[]) =>
    request<PeerCompareAiResponse | null>(`/api/ai/compare?symbols=${encodeURIComponent(symbols.join(","))}`),
  generatePeerComparison: (symbols: string[], force_refresh = false) =>
    request<PeerCompareAiResponse>("/api/ai/compare", {
      method: "POST",
      body: JSON.stringify({ symbols, force_refresh }),
      timeoutMs: 180_000,
    }),
  getStockAlerts: () => request<StockAlertsResponse>("/api/stocks/alerts"),
  dismissStockAlert: (alertId: string) =>
    request<StockAlertsResponse>(`/api/stocks/alerts/${encodeURIComponent(alertId)}/dismiss`, {
      method: "POST",
    }),
  dismissAllStockAlerts: () =>
    request<StockAlertsResponse>("/api/stocks/alerts/dismiss-all", {
      method: "POST",
    }),
  getPortfolio: (includeExtended = false, forceExtended = false) => {
    const params = new URLSearchParams();
    if (includeExtended) params.set("include_extended", "true");
    if (forceExtended) params.set("force_extended", "true");
    const qs = params.toString();
    return request<PortfolioSummaryResponse>(`/api/portfolio${qs ? `?${qs}` : ""}`);
  },
  addPortfolioHolding: (payload: {
    symbol: string;
    shares: number;
    avg_cost: number;
    stop_loss?: number | null;
    price_target?: number | null;
    target_weight_pct?: number | null;
    sleeve?: PositionSleeve | string;
    adjust_cash?: boolean;
    notes: string;
  }) =>
    request<PortfolioSummaryResponse>("/api/portfolio/holdings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePortfolioHolding: (
    symbol: string,
    payload: {
      shares: number;
      avg_cost: number;
      stop_loss?: number | null;
      price_target?: number | null;
      target_weight_pct?: number | null;
      sleeve?: PositionSleeve | string;
      adjust_cash?: boolean;
      execution_price?: number | null;
      notes: string;
    }
  ) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/holdings/${encodeURIComponent(symbol)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  updateHoldingSleeve: (symbol: string, sleeve: PositionSleeve | string) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/holdings/${encodeURIComponent(symbol)}/sleeve`, {
      method: "PATCH",
      body: JSON.stringify({ sleeve }),
    }),
  executePortfolioTrade: (
    symbol: string,
    payload: {
      action: "buy" | "sell";
      shares: number;
      price: number;
      adjust_cash?: boolean;
      stop_loss?: number | null;
      price_target?: number | null;
      target_weight_pct?: number | null;
      notes?: string;
      exit_tag?: string;
    }
  ) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/holdings/${encodeURIComponent(symbol)}/trade`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deletePortfolioHolding: (symbol: string, adjustCash = false, salePrice?: number | null) => {
    const params = new URLSearchParams();
    if (adjustCash) params.set("adjust_cash", "true");
    if (salePrice !== undefined && salePrice !== null) params.set("sale_price", String(salePrice));
    const qs = params.toString();
    return request<PortfolioSummaryResponse>(
      `/api/portfolio/holdings/${encodeURIComponent(symbol)}${qs ? `?${qs}` : ""}`,
      { method: "DELETE" }
    );
  },
  autoPlanPortfolioLevels: (
    payload: {
      symbol?: string;
      atr_multiplier?: number;
      overwrite?: boolean;
    } = {}
  ) =>
    request<PortfolioSummaryResponse>("/api/portfolio/holdings/auto-plan", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 60_000,
    }),
  simulatePortfolioSwap: (payload: PortfolioSwapSimulateRequest) =>
    request<PortfolioSwapSimulateResponse>("/api/portfolio/swap/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  executePortfolioSwap: (payload: PortfolioSwapExecuteRequest) =>
    request<PortfolioSwapExecuteResponse>("/api/portfolio/swap/execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePortfolioCash: (cash: number, cash_apy_pct?: number) =>
    request<PortfolioSummaryResponse>("/api/portfolio/cash", {
      method: "PUT",
      body: JSON.stringify(
        cash_apy_pct !== undefined ? { cash, cash_apy_pct } : { cash }
      ),
    }),
  applyPortfolioCashFlow: (payload: { action: "deposit" | "withdraw" | "set"; amount: number; notes?: string }) =>
    request<PortfolioSummaryResponse>("/api/portfolio/cash-flow", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deletePortfolioTransaction: (txId: number) =>
    request<PortfolioSummaryResponse>(`/api/portfolio/transactions/${txId}`, {
      method: "DELETE",
    }),
  getClosedTrades: (timeframe: "all" | "ytd" | "1y" | "90d" = "all") =>
    request<ClosedTradesScorecardResponse>(
      `/api/portfolio/closed-trades?timeframe=${encodeURIComponent(timeframe)}`
    ),
  updatePortfolioTransaction: (
    txId: number,
    payload: { exit_tag?: string; notes?: string }
  ) =>
    request<PortfolioTransactionItem>(`/api/portfolio/transactions/${txId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getPortfolioHistory: (period = "3M", mode: "auto" | "snapshots" | "backfill" = "auto") =>
    request<PortfolioHistoryResponse>(
      `/api/portfolio/history?period=${encodeURIComponent(period)}&mode=${encodeURIComponent(mode)}`
    ),
  getPortfolioXray: () =>
    request<import("./types").PortfolioXrayResponse>("/api/portfolio/xray"),
  importPortfolioCsv: (payload: {
    csv_text: string;
    mode?: "upsert" | "replace";
    adjust_cash?: boolean;
  }) =>
    request<PortfolioCsvImportResponse>("/api/portfolio/import-csv", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  exportPortfolioCsvUrl: () => "/api/portfolio/export.csv",
  downloadPortfolioCsv: async () => {
    if (IS_DEMO_MODE) {
      const csvText = await request<string>("/api/portfolio/export.csv");
      const blob = new Blob([typeof csvText === "string" ? csvText : ""], {
        type: "text/csv;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "alpha-portfolio.csv";
      a.click();
      URL.revokeObjectURL(url);
      return;
    }
    const resp = await fetch("/api/portfolio/export.csv");
    if (!resp.ok) throw new Error(`Export failed (${resp.status})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "alpha-portfolio.csv";
    a.click();
    URL.revokeObjectURL(url);
  },
  downloadAlphaBackupDb: async () => {
    const stamp = new Date().toISOString().slice(0, 10);
    if (IS_DEMO_MODE) {
      const snapshot = await request<PortfolioSummaryResponse>("/api/portfolio");
      const blob = new Blob([JSON.stringify(snapshot, null, 2)], {
        type: "application/json;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `alpha-demo-backup-${stamp}.json`;
      a.click();
      URL.revokeObjectURL(url);
      return;
    }
    const resp = await fetch("/api/portfolio/backup.db");
    if (!resp.ok) throw new Error(`Backup failed (${resp.status})`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `alpha-backup-${stamp}.db`;
    a.click();
    URL.revokeObjectURL(url);
  },
  getPortfolioCorrelation: (lookbackDays = 90) =>
    request<PortfolioCorrelationResponse>(`/api/portfolio/correlation?lookback_days=${lookbackDays}`),
  getCachedPortfolioReview: () =>
    request<PortfolioAiReviewResponse | null>("/api/portfolio/ai-review"),
  generatePortfolioReview: (force_refresh = false, local_only = false) =>
    request<PortfolioAiReviewResponse>("/api/portfolio/ai-review", {
      method: "POST",
      body: JSON.stringify({ force_refresh, local_only }),
      timeoutMs: 180_000,
    }),
  getInsiderFeed: (forceRefresh = false) =>
    request<InsiderFeedResponse>(`/api/insider/feed?force_refresh=${forceRefresh ? "true" : "false"}`),
  getInsiderForStock: (symbol: string) =>
    request<InsiderTransactionItem[]>(`/api/insider/stock/${encodeURIComponent(symbol)}`),
  getQuarterlyFilingsFeed: (forceRefresh = false) =>
    request<SecQuarterlyFilingsFeedResponse>(
      `/api/news/filings/feed?force_refresh=${forceRefresh ? "true" : "false"}`
    ),
  getPreBuy: (includeExtended = false, forceExtended = false) => {
    const params = new URLSearchParams();
    if (includeExtended) params.set("include_extended", "true");
    if (forceExtended) params.set("force_extended", "true");
    const qs = params.toString();
    return request<PreBuySummaryResponse>(`/api/prebuy${qs ? `?${qs}` : ""}`);
  },
  upsertPreBuy: (payload: {
    symbol: string;
    stage?: PreBuyStage | string;
    sleeve?: PositionSleeve | string;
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
      sleeve?: PositionSleeve | string;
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
  autoPlanPreBuy: (
    payload: {
      symbol?: string;
      sizing_mode?: "portfolio_pct" | "risk_pct" | "fixed_usd";
      portfolio_pct?: number;
      risk_pct?: number;
      fixed_usd?: number;
      overwrite?: boolean;
    } = {}
  ) =>
    request<PreBuySummaryResponse>("/api/prebuy/auto-plan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getPreBuyImpact: (symbol: string, amount: number, includeCorrelation = true) =>
    request<PreBuyTradeImpactResponse>(
      `/api/prebuy/impact?symbol=${encodeURIComponent(symbol)}&amount=${encodeURIComponent(
        String(amount)
      )}&include_correlation=${includeCorrelation ? "true" : "false"}`
    ),
  getPreBuyScorecard: () =>
    request<PreBuyScorecardResponse>("/api/prebuy/scorecard"),
  getSignalBacktest: (source: string = "all", forceRefresh = false) =>
    request<import("./types").SignalBacktestResponse>(
      `/api/prebuy/signal-backtest?source=${encodeURIComponent(source)}&force_refresh=${forceRefresh ? "true" : "false"}`
    ),
  runSignalBacktest: (source: string = "all") =>
    request<import("./types").SignalBacktestResponse>(
      `/api/prebuy/signal-backtest/run?source=${encodeURIComponent(source)}`,
      { method: "POST" }
    ),
  getPortfolioRiskXRay: (period: "3M" | "6M" | "1Y" = "1Y") =>
    request<import("./types").PortfolioRiskXRayResponse>(
      `/api/portfolio/risk-xray?period=${encodeURIComponent(period)}`
    ),
  getPortfolioBrinson: (period: "3M" | "6M" | "1Y" = "1Y") =>
    request<import("./types").PortfolioBrinsonResponse>(
      `/api/portfolio/brinson?period=${encodeURIComponent(period)}`
    ),
  previewPortfolioRebalance: (target_weights: Record<string, number>) =>
    request<import("./types").RebalancePreviewResponse>("/api/portfolio/rebalance/preview", {
      method: "POST",
      body: JSON.stringify({ target_weights }),
    }),
  applyPortfolioRebalance: (target_weights: Record<string, number>, stage_buys_to_prebuy = false) =>
    request<import("./types").RebalanceApplyResponse>("/api/portfolio/rebalance/apply", {
      method: "POST",
      body: JSON.stringify({ target_weights, stage_buys_to_prebuy }),
    }),
  getShadowAccount: (timeframe: "all" | "ytd" | "1y" | "90d" = "all") =>
    request<import("./types").ShadowAccountResponse>(
      `/api/portfolio/shadow-account?timeframe=${encodeURIComponent(timeframe)}`
    ),
  getHoldingThesisStatuses: () =>
    request<Record<string, import("./types").HoldingThesisStatus>>("/api/portfolio/theses"),
  getSymbolThesis: (symbol: string) =>
    request<import("./types").InvestmentThesisResponse>(
      `/api/portfolio/theses/${encodeURIComponent(symbol)}`
    ),
  saveSymbolThesis: (
    symbol: string,
    payload: {
      thesis_summary: string;
      assumptions: string[];
      invalidation_rule: string;
      entry_price?: number | null;
      status?: string;
    }
  ) =>
    request<import("./types").InvestmentThesisResponse>(
      `/api/portfolio/theses/${encodeURIComponent(symbol)}`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    ),
  seedThesisFromMemo: (symbol: string) =>
    request<import("./types").InvestmentThesisResponse>(
      `/api/portfolio/theses/${encodeURIComponent(symbol)}/seed-memo`,
      { method: "POST" }
    ),
  addThesisCheckpoint: (
    symbol: string,
    payload: { horizon: string; verdict: string; notes?: string }
  ) =>
    request<import("./types").InvestmentThesisResponse>(
      `/api/portfolio/theses/${encodeURIComponent(symbol)}/checkpoints`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
  promotePreBuy: (
    symbol: string,
    payload: {
      shares: number;
      avg_cost: number;
      stop_loss?: number | null;
      price_target?: number | null;
      notes?: string;
      deduct_cash?: boolean;
      keep_in_prebuy?: boolean;
      next_entry_step_pct?: number | null;
    }
  ) =>
    request<PreBuyPromoteResponse>(`/api/prebuy/${encodeURIComponent(symbol)}/promote`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getCachedPreBuyRanker: (includePortfolio = true) =>
    request<PreBuyAiRankResponse | null>(
      `/api/prebuy/ai-rank?include_portfolio=${includePortfolio ? "true" : "false"}`
    ),
  generatePreBuyRanker: (force_refresh = false, local_only = false, include_portfolio = true) =>
    request<PreBuyAiRankResponse>("/api/prebuy/ai-rank", {
      method: "POST",
      body: JSON.stringify({ force_refresh, local_only, include_portfolio }),
      timeoutMs: 180_000,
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
      local_only?: boolean;
    }
  ) =>
    request<FilingBriefResponse>(`/api/stocks/${encodeURIComponent(symbol)}/filings/summarize`, {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 180_000,
    }),
  getCachedEarningsCall: (symbol: string) =>
    request<EarningsCallAnalysisResponse | null>(`/api/stocks/${encodeURIComponent(symbol)}/earnings-call`),
  searchEarningsCalls: (symbol: string, query?: string, limit = 8) => {
    const params = new URLSearchParams();
    if (query && query.trim()) params.set("q", query.trim());
    params.set("limit", String(limit));
    return request<EarningsCallSearchResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/earnings-call/search?${params.toString()}`
    );
  },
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
      timeoutMs: 180_000,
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
    payload: { form: "10-Q" | "10-K"; force_refresh?: boolean; local_only?: boolean }
  ) =>
    request<SecFilingDiffResponse>(`/api/stocks/${encodeURIComponent(symbol)}/filings/diff`, {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 180_000,
    }),
  getEndgame: () => request<EndgameWorkspaceResponse>("/api/endgame"),
  saveEndgamePlan: (plan: EndgamePlan) =>
    request<{ plan: EndgamePlan; projection: EndgameProjectionResponse }>("/api/endgame/plan", {
      method: "PUT",
      body: JSON.stringify(plan),
    }),
  simulateEndgamePlan: (plan: EndgamePlan) =>
    request<EndgameProjectionResponse>("/api/endgame/simulate", {
      method: "POST",
      body: JSON.stringify(plan),
    }),
  listEndgameScenarios: () => request<EndgameScenarioItem[]>("/api/endgame/scenarios"),
  createEndgameScenario: (payload: { name: string; description?: string; plan?: EndgamePlan }) =>
    request<EndgameScenarioItem>("/api/endgame/scenarios", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteEndgameScenario: (scenarioId: number) =>
    request<{ deleted: boolean }>(`/api/endgame/scenarios/${scenarioId}`, {
      method: "DELETE",
    }),
  compareEndgameScenarios: (
    scenarioIds: number[],
    includeActive = true,
    activePlan?: EndgamePlan
  ) =>
    request<EndgameScenarioCompareResponse>("/api/endgame/scenarios/compare", {
      method: "POST",
      body: JSON.stringify({
        scenario_ids: scenarioIds,
        include_active: includeActive,
        active_plan: activePlan ?? null,
      }),
    }),
  runEndgameAiReview: (force_refresh = false, local_only = false) =>
    request<EndgameAiReviewResponse>("/api/endgame/ai-review", {
      method: "POST",
      body: JSON.stringify({ force_refresh, local_only }),
      timeoutMs: 180_000,
    }),
  getTacticalSignals: (opts?: {
    symbol?: string;
    limit?: number;
    liveMarkets?: boolean;
    forceRefresh?: boolean;
  }) => {
    const params = new URLSearchParams();
    if (opts?.symbol) params.set("symbol", opts.symbol);
    if (opts?.limit != null) params.set("limit", String(opts.limit));
    if (opts?.liveMarkets === false) params.set("live_markets", "false");
    if (opts?.forceRefresh) params.set("force_refresh", "true");
    const qs = params.toString();
    return request<TacticalSignalsResponse>(`/api/stocks/tactical-signals${qs ? `?${qs}` : ""}`);
  },
  listAcademyGuides: (params?: {
    track?: string;
    level?: string;
    q?: string;
    metric_key?: string;
    favorite_only?: boolean;
  }) => {
    const qs = new URLSearchParams();
    if (params?.track && params.track !== "All") qs.set("track", params.track);
    if (params?.level && params.level !== "All") qs.set("level", params.level);
    if (params?.q) qs.set("q", params.q);
    if (params?.metric_key) qs.set("metric_key", params.metric_key);
    if (params?.favorite_only) qs.set("favorite_only", "true");
    const tail = qs.toString();
    return request<AcademyGuideItem[]>(`/api/stocks/academy/guides${tail ? `?${tail}` : ""}`);
  },
  generateAcademyGuide: (payload: { topic: string; track?: string; level?: string }) =>
    request<AcademyGuideItem>("/api/stocks/academy/guides/generate", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: 180_000,
    }),
  updateAcademyGuide: (
    guideId: number,
    payload: Partial<{ favorite: boolean; title: string; summary: string }>
  ) =>
    request<AcademyGuideItem>(`/api/stocks/academy/guides/${guideId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  deleteAcademyGuide: (guideId: number) =>
    request<{ deleted: number }>(`/api/stocks/academy/guides/${guideId}`, {
      method: "DELETE",
    }),
  getAcademyReference: () => request<AcademyReferenceData>("/api/stocks/academy/reference"),
  getAcademyTickerLab: (symbol: string) =>
    request<AcademyTickerLabResponse>(`/api/stocks/academy/ticker-lab/${encodeURIComponent(symbol)}`),
  generateAcademyWalkthrough: (symbol: string, force = false) =>
    request<AcademyTickerWalkthrough>(
      `/api/stocks/academy/ticker-lab/${encodeURIComponent(symbol)}/walkthrough?force=${force ? "true" : "false"}`,
      { method: "POST", timeoutMs: 180_000 }
    ),
  getGuardrailsStatus: () =>
    request<GuardrailStatusResponse>("/api/stocks/guardrails/status"),
  getGuardrailDefaults: () =>
    request<GuardrailSettings>("/api/stocks/guardrails/defaults"),
  saveGuardrailDefaults: (payload: GuardrailSettings) =>
    request<GuardrailSettings>("/api/stocks/guardrails/defaults", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  verifyGuardrails: (payload: GuardrailVerifyRequest) =>
    request<GuardrailVerifyResponse>("/api/stocks/guardrails/verify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getPtBuilderCustomList: () =>
    request<PtCustomSummaryItem[]>("/api/stocks/pt-builder/custom"),
  getPtCalibrationAudit: (limit = 15) =>
    request<PtCalibrationAuditItem[]>(`/api/stocks/pt-builder/audit?limit=${limit}`),
  getPtBuilderContext: (symbol: string, liveRefresh = false) =>
    request<PtBuilderContextResponse>(
      `/api/stocks/pt-builder/${encodeURIComponent(symbol)}${liveRefresh ? "?live_refresh=true" : ""}`
    ),
  previewPtBuilder: (symbol: string, inputs: PtBuilderInputs) =>
    request<PtBuilderOutput>("/api/stocks/pt-builder/preview", {
      method: "POST",
      body: JSON.stringify({ symbol, inputs }),
    }),
  publishCustomPt: (symbol: string, inputs: PtBuilderInputs) =>
    request<PtBuilderContextResponse>(`/api/stocks/pt-builder/${encodeURIComponent(symbol)}/publish`, {
      method: "POST",
      body: JSON.stringify({ inputs }),
    }),
  resetCustomPt: (symbol: string) =>
    request<PtBuilderContextResponse>(`/api/stocks/pt-builder/${encodeURIComponent(symbol)}`, {
      method: "DELETE",
    }),
  synthesizePtEvidence: (symbol: string, forceRefresh = false) =>
    request<import("./types").PtSynthesisResponse>(
      `/api/stocks/pt-builder/${encodeURIComponent(symbol)}/synthesize-evidence${forceRefresh ? "?force_refresh=true" : ""}`,
      { method: "POST" }
    ),
  clearPtSynthesis: (symbol: string) =>
    request<import("./types").PtSynthesisResponse>(
      `/api/stocks/pt-builder/${encodeURIComponent(symbol)}/synthesize-evidence`,
      { method: "DELETE" }
    ),
  draftPtSotp: (symbol: string) =>
    request<import("./types").PtSotpDraftResponse>(
      `/api/stocks/pt-builder/${encodeURIComponent(symbol)}/draft-sotp`,
      { method: "POST" }
    ),
  getInvestorPlaybook: () =>
    request<InvestorProfileSettings>("/api/settings/playbook"),
  saveInvestorPlaybook: (payload: InvestorProfileSettings) =>
    request<InvestorProfileSettings>("/api/settings/playbook", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  importMetisPlaybookRules: () =>
    request<InvestorProfileSettings>("/api/settings/playbook/import-metis", {
      method: "POST",
    }),
  getFinraShortFlow: (symbol: string, forceRefresh = false) =>
    request<FinraShortFlowResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/finra-short${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  getRetailBuzzFeed: (limit = 25, forceRefresh = false) =>
    request<RetailBuzzFeedResponse>(
      `/api/markets/retail-buzz?limit=${limit}${forceRefresh ? "&force_refresh=true" : ""}`
    ),
  getSymbolRetailBuzz: (symbol: string, forceRefresh = false) =>
    request<SymbolRetailBuzzResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/retail-buzz${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  getFinnhubPulse: (symbol: string, forceRefresh = false) =>
    request<FinnhubPulseResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/finnhub-pulse${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  getFundamentalChart: (symbols: string[], forceRefresh = false) => {
    const clean = symbols.map((s) => s.trim().toUpperCase()).filter(Boolean).slice(0, 5);
    return request<import("./types").FundamentalChartResponse>(
      `/api/stocks/fundamentals/chart?symbols=${encodeURIComponent(clean.join(","))}${forceRefresh ? "&force_refresh=true" : ""}`
    );
  },
  listSavedFundamentalCharts: () =>
    request<{ items: import("./types").SavedFundamentalChartItem[] }>("/api/stocks/fundamentals/saved"),
  saveFundamentalChart: (name: string, config: import("./types").SavedFundamentalChartConfig) =>
    request<import("./types").SavedFundamentalChartItem>("/api/stocks/fundamentals/saved", {
      method: "POST",
      body: JSON.stringify({ name, config }),
    }),
  deleteSavedFundamentalChart: (chartId: string) =>
    request<{ ok: boolean; id: string }>(`/api/stocks/fundamentals/saved/${encodeURIComponent(chartId)}`, {
      method: "DELETE",
    }),
  getIpoRadar: (forceRefresh = false) =>
    request<import("./types").IpoRadarResponse>(
      `/api/markets/ipos${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  getIpoLockupsBySymbol: (forceRefresh = false) =>
    request<import("./types").IpoLockupsBySymbolResponse>(
      `/api/markets/ipos/lockups-by-symbol${forceRefresh ? "?force_refresh=true" : ""}`
    ),
  getCongressTape: (opts?: { forceRefresh?: boolean; cacheOnly?: boolean }) => {
    const qs = new URLSearchParams();
    if (opts?.forceRefresh) qs.set("force_refresh", "true");
    if (opts?.cacheOnly) qs.set("cache_only", "true");
    const tail = qs.toString();
    return request<import("./types").CongressTapeResponse>(`/api/markets/congress-tape${tail ? `?${tail}` : ""}`);
  },
  getCongressPolitician: (params: { name?: string; bioguideId?: string; forceRefresh?: boolean }) => {
    const qs = new URLSearchParams();
    if (params.name) qs.set("name", params.name);
    if (params.bioguideId) qs.set("bioguide_id", params.bioguideId);
    if (params.forceRefresh) qs.set("force_refresh", "true");
    return request<import("./types").PoliticianTradesResponse>(`/api/markets/congress-politician?${qs.toString()}`);
  },
  getInstitutionLeaderboard: (opts?: { forceRefresh?: boolean; cacheOnly?: boolean }) => {
    const qs = new URLSearchParams();
    if (opts?.forceRefresh) qs.set("force_refresh", "true");
    if (opts?.cacheOnly) qs.set("cache_only", "true");
    const tail = qs.toString();
    return request<import("./types").InstitutionLeaderboardResponse>(`/api/markets/institution-leaderboard${tail ? `?${tail}` : ""}`);
  },
  getQuiverBadges: () =>
    request<{ badges: Record<string, import("./types").QuiverBadgeInfo>; updated_at: string }>(
      "/api/stocks/alt-data/badges"
    ),
  previewBookQuiverRefresh: () =>
    request<import("./types").QuiverBookPreviewResponse>("/api/stocks/alt-data/book-preview"),
  runBookQuiverRefresh: (sections = ["targets", "institutions", "congress"]) =>
    request<import("./types").QuiverBookRefreshResponse>("/api/stocks/alt-data/book-refresh", {
      method: "POST",
      body: JSON.stringify({ sections }),
    }),
  getFederalContracts: (symbol: string, forceRefresh = false, cacheOnly = false) => {
    const qs = new URLSearchParams();
    if (forceRefresh) qs.set("force_refresh", "true");
    if (cacheOnly) qs.set("cache_only", "true");
    const tail = qs.toString();
    return request<import("./types").FederalContractsResponse>(
      `/api/stocks/${encodeURIComponent(symbol)}/federal-contracts${tail ? `?${tail}` : ""}`
    );
  },
  getCongressContractConvergences: () =>
    request<import("./types").CongressContractConvergencesResponse>(
      "/api/markets/congress-contract-convergences"
    ),
  getYouTubeConsensus: (symbol: string, days = 30) =>
    request<import("./types").YouTubeConsensusResponse | null>(
      `/api/youtube/consensus/${encodeURIComponent(symbol)}?days=${days}`
    ),
  synthesizeYouTubeConsensus: (
    symbol: string,
    opts?: { days?: number; force_refresh?: boolean; local_only?: boolean }
  ) =>
    request<import("./types").YouTubeConsensusResponse>(
      `/api/youtube/consensus/${encodeURIComponent(symbol)}`,
      {
        method: "POST",
        body: JSON.stringify({
          days: opts?.days ?? 30,
          force_refresh: opts?.force_refresh ?? false,
          local_only: opts?.local_only ?? false,
        }),
        timeoutMs: 120_000,
      }
    ),
  getMetisPortfolio: (seasonId?: number) =>
    request<import("./types").MetisPortfolioWorkspaceResponse>(
      `/api/stocks/metis-portfolio${seasonId != null ? `?season_id=${encodeURIComponent(String(seasonId))}` : ""}`
    ),
  getMetisPortfolioSummary: () =>
    request<import("./types").MetisPortfolioHomeSummary>("/api/stocks/metis-portfolio/summary"),
  runMetisPortfolioSession: (force = false) =>
    request<{
      status: string;
      trade_date: string;
      engine_mode?: string;
      actions_count?: number;
      summary?: string;
      session: import("./types").MetisPortfolioSession;
      workspace: import("./types").MetisPortfolioWorkspaceResponse;
    }>("/api/stocks/metis-portfolio/run", {
      method: "POST",
      body: JSON.stringify({ force }),
      timeoutMs: 90_000,
    }),
  resetMetisPortfolioSeason: (payload?: { name?: string; starting_capital?: number }) =>
    request<import("./types").MetisPortfolioWorkspaceResponse>(
      "/api/stocks/metis-portfolio/seasons/reset",
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    ),
  updateMetisPortfolioSettings: (payload: { telegram_enabled?: boolean }) =>
    request<import("./types").MetisPortfolioWorkspaceResponse>(
      "/api/stocks/metis-portfolio/settings",
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    ),
};
