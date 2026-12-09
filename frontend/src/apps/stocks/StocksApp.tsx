import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Bookmark } from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { api } from "./api";
import { AiCopilotDrawer } from "./components/AiCopilotDrawer";
import { BenchmarkBar } from "./components/BenchmarkBar";
import { PreBuyDrawer } from "./components/PreBuyDrawer";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import type {
  PortfolioHoldingItem,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyStage,
  PreBuySummaryResponse,
  StockSummary,
} from "./types";

const PortfolioPage = React.lazy(() =>
  import("./pages/PortfolioPage").then((m) => ({ default: m.PortfolioPage }))
);
const PreBuyPage = React.lazy(() =>
  import("./pages/PreBuyPage").then((m) => ({ default: m.PreBuyPage }))
);
const StockListsPage = React.lazy(() =>
  import("./pages/StockListsPage").then((m) => ({ default: m.StockListsPage }))
);
const InsiderPage = React.lazy(() =>
  import("./pages/InsiderPage").then((m) => ({ default: m.InsiderPage }))
);
const MarketsPage = React.lazy(() =>
  import("./pages/MarketsPage").then((m) => ({ default: m.MarketsPage }))
);
const SentimentPage = React.lazy(() =>
  import("./pages/SentimentPage").then((m) => ({ default: m.SentimentPage }))
);
const NewsPage = React.lazy(() =>
  import("./pages/NewsPage").then((m) => ({ default: m.NewsPage }))
);
const YouTubePage = React.lazy(() =>
  import("./pages/YouTubePage").then((m) => ({ default: m.YouTubePage }))
);
const ComparePage = React.lazy(() =>
  import("./pages/ComparePage").then((m) => ({ default: m.ComparePage }))
);
const SettingsPage = React.lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const StockDetailPage = React.lazy(() =>
  import("./pages/StockDetailPage").then((m) => ({ default: m.StockDetailPage }))
);

export type StockTab =
  | "home"
  | "dashboard"
  | "lists"
  | "insider"
  | "portfolio"
  | "prebuy"
  | "markets"
  | "sentiment"
  | "news"
  | "youtube"
  | "compare"
  | "stocks_agent"
  | "settings"
  | "detail";

const TAB_TO_HASH: Record<Exclude<StockTab, "detail">, string> = {
  home: "#/home",
  dashboard: "#/screening",
  lists: "#/themes",
  insider: "#/insider",
  portfolio: "#/portfolio",
  prebuy: "#/prebuy",
  markets: "#/markets",
  sentiment: "#/sentiment",
  news: "#/news",
  youtube: "#/youtube",
  compare: "#/compare",
  stocks_agent: "#/stocks/agent",
  settings: "#/settings",
};

const TAB_LABELS: Record<StockTab, string> = {
  home: "Home",
  dashboard: "Screening Room",
  lists: "Curated Themes",
  insider: "Insider Trading",
  portfolio: "Portfolio",
  prebuy: "Pre-Buy Pad",
  markets: "Global Market Data",
  sentiment: "Sentiment Hub",
  news: "Market Scoop",
  youtube: "Analyst Video Zone",
  compare: "Comparison Tool",
  stocks_agent: "Quant Agent",
  settings: "Scoring Settings",
  detail: "Home",
};

export const StocksApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [previousTab, setPreviousTab] = useState<Exclude<StockTab, "detail">>("home");
  const [stocks, setStocks] = useState<StockSummary[]>([]);
  const [benchmarks, setBenchmarks] = useState<StockSummary[]>([]);
  const [ownedMap, setOwnedMap] = useState<Record<string, PortfolioHoldingItem>>({});
  const [prebuy, setPrebuy] = useState<PreBuySummaryResponse | null>(null);
  const [prebuyOpen, setPrebuyOpen] = useState(false);
  const [refreshMode, setRefreshMode] = useState<"prices" | "full" | null>(null);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [compareSeed, setCompareSeed] = useState<string[] | null>(null);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [priceRefreshVersion, setPriceRefreshVersion] = useState(0);
  const [portfolioVersion, setPortfolioVersion] = useState(0);
  const btcHydratedRef = useRef(false);
  const mutationSeqRef = useRef(0);

  const selectedSymbol = useMemo(() => {
    const m = (hash || "").trim().match(/^#\/stock\/([^/?#]+)$/i);
    if (!m) return null;
    try {
      return decodeURIComponent(m[1]).trim().toUpperCase() || null;
    } catch {
      return m[1].trim().toUpperCase() || null;
    }
  }, [hash]);

  useEffect(() => {
    if (activeTab !== "detail" && activeTab in TAB_TO_HASH) {
      setPreviousTab(activeTab as Exclude<StockTab, "detail">);
    }
  }, [activeTab]);

  const loadPortfolioMap = useCallback(async () => {
    const seq = mutationSeqRef.current;
    try {
      const p = await api.getPortfolio();
      if (mutationSeqRef.current !== seq) return;
      const map: Record<string, PortfolioHoldingItem> = {};
      for (const h of p.holdings) {
        map[h.symbol] = h;
      }
      setOwnedMap(map);
    } catch {
      // non-fatal
    }
  }, []);

  const loadPreBuy = useCallback(async () => {
    const seq = mutationSeqRef.current;
    try {
      const pb = await api.getPreBuy();
      if (mutationSeqRef.current !== seq) return;
      setPrebuy(pb);
    } catch {
      // non-fatal
    }
  }, []);

  const loadWatchlistAndBenchmarks = useCallback(async () => {
    try {
      const [s, b] = await Promise.all([api.getStocks(), api.getBenchmarks()]);
      setStocks(s);
      setBenchmarks(b);
      const btc = b.find((x) => x.symbol === "BTC-USD");
      if (btc && btc.price == null && !btcHydratedRef.current) {
        btcHydratedRef.current = true;
        api
          .refreshSingleStock("BTC-USD")
          .then((refreshed) => {
            setBenchmarks((prev) =>
              prev.map((x) => (x.symbol === refreshed.symbol ? refreshed : x))
            );
          })
          .catch(() => {
            // non-fatal
          });
      }
      loadPortfolioMap();
      loadPreBuy();
    } catch {
      // non-fatal
    }
  }, [loadPortfolioMap, loadPreBuy]);

  useEffect(() => {
    loadWatchlistAndBenchmarks();
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      loadWatchlistAndBenchmarks();
    }, 60_000);
    return () => clearInterval(timer);
  }, [loadWatchlistAndBenchmarks]);

  const navigateStockTab = useCallback(
    (tab: StockTab) => {
      if (tab === "detail") return;
      onNavigateHash(TAB_TO_HASH[tab]);
    },
    [onNavigateHash]
  );

  const openCompareWith = useCallback(
    (symbols: string[]) => {
      if (symbols.length > 0) {
        setCompareSeed([...symbols.slice(0, 4)]);
      }
      onNavigateHash("#/compare");
    },
    [onNavigateHash]
  );

  const openStockDetail = useCallback(
    (symbol: string) => {
      const sym = symbol.trim().toUpperCase();
      if (!sym) return;
      if (activeTab !== "detail" && activeTab in TAB_TO_HASH) {
        setPreviousTab(activeTab as Exclude<StockTab, "detail">);
      }
      onNavigateHash(`#/stock/${encodeURIComponent(sym)}`);
    },
    [activeTab, onNavigateHash]
  );

  const handleRefreshPrices = async () => {
    setRefreshMode("prices");
    try {
      await api.refreshPrices();
      await loadWatchlistAndBenchmarks();
      setPortfolioVersion((v) => v + 1);
      setPriceRefreshVersion((v) => v + 1);
    } catch {
      // non-fatal
    } finally {
      setRefreshMode(null);
    }
  };

  const handleRefreshAll = async () => {
    setRefreshMode("full");
    try {
      await api.refreshAll();
      await loadWatchlistAndBenchmarks();
      setPortfolioVersion((v) => v + 1);
      setRefreshVersion((v) => v + 1);
    } catch {
      // non-fatal
    } finally {
      setRefreshMode(null);
    }
  };

  const ownedSymbols = useMemo(() => new Set(Object.keys(ownedMap)), [ownedMap]);
  const pinnedHeaderStocks = useMemo(
    () => stocks.filter((s) => s.symbol === "GOOG"),
    [stocks]
  );

  const prebuyMap = useMemo(() => {
    const map: Record<string, PreBuyItem> = {};
    for (const it of prebuy?.items ?? []) {
      map[it.symbol] = it;
    }
    return map;
  }, [prebuy]);

  const handleStagePreBuy = useCallback(async (symbol: string, stage: PreBuyStage) => {
    mutationSeqRef.current += 1;
    const updated = await api.upsertPreBuy({ symbol, stage });
    setPrebuy(updated);
  }, []);

  const handleRemovePreBuy = useCallback(async (symbol: string) => {
    mutationSeqRef.current += 1;
    const updated = await api.deletePreBuy(symbol);
    setPrebuy(updated);
  }, []);

  const handleSetPreBuyTargetEntry = useCallback(
    async (symbol: string, targetEntry: number) => {
      mutationSeqRef.current += 1;
      const existing = prebuyMap[symbol];
      const updated = existing
        ? await api.updatePreBuy(symbol, { target_entry: targetEntry })
        : await api.upsertPreBuy({ symbol, stage: "pullback", target_entry: targetEntry });
      setPrebuy(updated);
    },
    [prebuyMap]
  );

  const handleUpdatePreBuyPlan = useCallback(
    async (
      symbol: string,
      patch: {
        target_entry?: number | null;
        stop_loss?: number | null;
        price_target?: number | null;
        planned_amount?: number | null;
        notes?: string;
      }
    ) => {
      mutationSeqRef.current += 1;
      const existing = prebuyMap[symbol];
      const updated = existing
        ? await api.updatePreBuy(symbol, patch)
        : await api.upsertPreBuy({ symbol, stage: "pullback", ...patch });
      setPrebuy(updated);
    },
    [prebuyMap]
  );

  const handlePortfolioChanged = useCallback(async () => {
    mutationSeqRef.current += 1;
    await Promise.all([loadPortfolioMap(), loadPreBuy()]);
    setPortfolioVersion((v) => v + 1);
  }, [loadPortfolioMap, loadPreBuy]);

  const handlePromoted = useCallback(
    (res: PreBuyPromoteResponse) => {
      mutationSeqRef.current += 1;
      setPrebuy(res.prebuy);
      const map: Record<string, PortfolioHoldingItem> = {};
      for (const h of res.portfolio.holdings) {
        map[h.symbol] = h;
      }
      setOwnedMap(map);
      setPortfolioVersion((v) => v + 1);
      loadWatchlistAndBenchmarks();
    },
    [loadWatchlistAndBenchmarks]
  );

  return (
    <>
      <BenchmarkBar
        benchmarks={benchmarks}
        pinnedStocks={pinnedHeaderStocks}
        refreshing={refreshMode !== null}
        refreshMode={refreshMode}
        onRefreshPrices={handleRefreshPrices}
        onRefresh={handleRefreshAll}
        onSearchTicker={openStockDetail}
        onOpenCopilot={() => setCopilotOpen(true)}
        onOpenMarkets={() => navigateStockTab("markets")}
      />

      <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
        <Suspense
          fallback={<div className="py-16 text-center text-sm text-slate-400">Loading view...</div>}
        >
          {activeTab === "home" && (
            <HomePage
              stocks={stocks}
              ownedSymbols={ownedSymbols}
              refreshVersion={refreshVersion}
              portfolioVersion={portfolioVersion}
              onSelectStock={openStockDetail}
              onNavigate={navigateStockTab}
            />
          )}

          {activeTab === "dashboard" && (
            <DashboardPage
              stocks={stocks}
              ownedSymbols={ownedSymbols}
              prebuyMap={prebuyMap}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSelectStock={openStockDetail}
              onRefreshWatchlist={loadWatchlistAndBenchmarks}
            />
          )}

          {activeTab === "lists" && (
            <StockListsPage
              stocks={stocks}
              ownedSymbols={ownedSymbols}
              prebuyMap={prebuyMap}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSelectStock={openStockDetail}
              onCompareSymbols={openCompareWith}
            />
          )}

          {activeTab === "insider" && (
            <InsiderPage
              stocks={stocks}
              ownedSymbols={ownedSymbols}
              prebuyMap={prebuyMap}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSelectStock={openStockDetail}
            />
          )}

          {activeTab === "portfolio" && (
            <PortfolioPage
              watchlist={stocks}
              refreshVersion={refreshVersion}
              portfolioVersion={portfolioVersion}
              onSelectStock={openStockDetail}
              onPortfolioChanged={handlePortfolioChanged}
            />
          )}

          {activeTab === "prebuy" && (
            <PreBuyPage
              prebuy={prebuy}
              ownedMap={ownedMap}
              onSelectStock={openStockDetail}
              onCompareSymbols={openCompareWith}
              onPreBuyUpdated={setPrebuy}
              onPromoted={handlePromoted}
            />
          )}

          {activeTab === "markets" && <MarketsPage />}

          {activeTab === "sentiment" && (
            <SentimentPage stocks={stocks} onSelectStock={openStockDetail} />
          )}

          {activeTab === "news" && (
            <NewsPage
              watchlist={stocks}
              ownedSymbols={ownedSymbols}
              prebuyMap={prebuyMap}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSelectStock={openStockDetail}
            />
          )}

          {activeTab === "youtube" && (
            <YouTubePage
              ownedSymbols={ownedSymbols}
              prebuyMap={prebuyMap}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSelectStock={openStockDetail}
            />
          )}

          {activeTab === "compare" && (
            <ComparePage
              watchlist={stocks}
              initialSymbols={compareSeed}
              refreshVersion={refreshVersion}
              onSeedConsumed={() => setCompareSeed(null)}
              onSelectStock={openStockDetail}
            />
          )}

          {activeTab === "detail" && selectedSymbol && (
            <StockDetailPage
              key={selectedSymbol}
              symbol={selectedSymbol}
              backLabel={TAB_LABELS[previousTab]}
              holding={ownedMap[selectedSymbol]}
              prebuyItem={prebuyMap[selectedSymbol]}
              watchlist={stocks}
              refreshVersion={refreshVersion}
              priceRefreshVersion={priceRefreshVersion}
              onBack={() => navigateStockTab(previousTab)}
              onWatchlistChanged={loadWatchlistAndBenchmarks}
              onSelectStock={openStockDetail}
              onCompareSymbols={openCompareWith}
              onStagePreBuy={handleStagePreBuy}
              onRemovePreBuy={handleRemovePreBuy}
              onSetPreBuyTargetEntry={handleSetPreBuyTargetEntry}
              onUpdatePreBuyPlan={handleUpdatePreBuyPlan}
              onOpenPreBuyPad={() => setPrebuyOpen(true)}
              onPortfolioChanged={handlePortfolioChanged}
            />
          )}

          {activeTab === "stocks_agent" && (
            <StandardAgentWorkspace
              appId="stocks"
              onNavigateHash={onNavigateHash}
              onDataMutated={() => {
                void handlePortfolioChanged();
                void loadWatchlistAndBenchmarks();
              }}
            />
          )}

          {activeTab === "settings" && (
            <SettingsPage onSaved={loadWatchlistAndBenchmarks} />
          )}
        </Suspense>
      </main>

      {activeTab !== "prebuy" && (
        <button
          type="button"
          onClick={() => setPrebuyOpen(true)}
          className="fixed bottom-5 right-5 z-30 inline-flex items-center gap-2 px-3.5 py-2.5 rounded-full bg-[#0d1424]/95 hover:bg-slate-800 border border-cyan-500/45 text-cyan-300 shadow-xl shadow-black/50 backdrop-blur text-xs font-bold transition-transform hover:scale-[1.02]"
          title="Open Pre-Buy Pad drawer"
        >
          <Bookmark className="w-4 h-4 text-cyan-400" />
          <span>Pre-Buy Pad</span>
          <span className="px-1.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-200 text-[11px] tabular-nums">
            {prebuy?.total_count ?? 0}
          </span>
          {(prebuy?.in_buy_zone_count ?? 0) > 0 && (
            <span
              className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"
              title={`${prebuy?.in_buy_zone_count} stock(s) in Buy Zone`}
            />
          )}
        </button>
      )}

      <PreBuyDrawer
        open={prebuyOpen}
        prebuy={prebuy}
        ownedMap={ownedMap}
        onClose={() => setPrebuyOpen(false)}
        onSelectStock={openStockDetail}
        onCompareSymbols={openCompareWith}
        onOpenFullPage={() => {
          setPrebuyOpen(false);
          onNavigateHash("#/prebuy");
        }}
        onPreBuyUpdated={setPrebuy}
        onPromoted={handlePromoted}
      />

      <AiCopilotDrawer
        open={copilotOpen}
        onClose={() => setCopilotOpen(false)}
        onSelectStock={openStockDetail}
      />
    </>
  );
};
