import React, { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { LayoutDashboard, LayoutGrid, X } from "lucide-react";
import { coreApi } from "../../core/api";
import type { AppShellProps } from "../../core/types";
import { FolderTabShell } from "../../core/components/FolderTabBar";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { AlphaQuantHeader } from "./components/AlphaQuantHeader";
import { api } from "./api";
import { AcademyMetricDrawer, type AcademyMetricContext } from "./components/AcademyMetricDrawer";
import { AlphaCommandPalette } from "./components/AlphaCommandPalette";
import { BenchmarkBar } from "./components/BenchmarkBar";
import { PreBuyDrawer } from "./components/PreBuyDrawer";
import { SwapSimulatorModal, type SwapSimulatorSeed } from "./components/SwapSimulatorModal";
import type { AcademySubTab } from "./pages/AlphaAcademyPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import type { MarketPulseTab } from "./pages/MarketPulsePage";
import type {
  OpeningTapeSignal,
  PortfolioHoldingItem,
  PortfolioSwapExecuteResponse,
  PositionSleeve,
  PreBuyItem,
  PreBuyPromoteResponse,
  PreBuyStage,
  PreBuySummaryResponse,
  StockAlertsResponse,
  StockSummary,
} from "./types";

const PortfolioPage = React.lazy(() =>
  import("./pages/PortfolioPage").then((m) => ({ default: m.PortfolioPage }))
);
const EndgamePage = React.lazy(() =>
  import("./pages/EndgamePage").then((m) => ({ default: m.EndgamePage }))
);
const MetisPortfolioPage = React.lazy(() =>
  import("./pages/MetisPortfolioPage").then((m) => ({ default: m.MetisPortfolioPage }))
);
const PreBuyPage = React.lazy(() =>
  import("./pages/PreBuyPage").then((m) => ({ default: m.PreBuyPage }))
);
const StockListsPage = React.lazy(() =>
  import("./pages/StockListsPage").then((m) => ({ default: m.StockListsPage }))
);
const MarketPulsePage = React.lazy(() =>
  import("./pages/MarketPulsePage").then((m) => ({ default: m.MarketPulsePage }))
);
const MarketHeatmap = React.lazy(() =>
  import("./components/MarketHeatmap").then((m) => ({ default: m.MarketHeatmap }))
);
const MacroHorizonPage = React.lazy(() =>
  import("./pages/MacroHorizonPage").then((m) => ({ default: m.MacroHorizonPage }))
);
const NewsPage = React.lazy(() =>
  import("./pages/NewsPage").then((m) => ({ default: m.NewsPage }))
);
const AlphaAcademyPage = React.lazy(() =>
  import("./pages/AlphaAcademyPage").then((m) => ({ default: m.AlphaAcademyPage }))
);
const ComparePage = React.lazy(() =>
  import("./pages/ComparePage").then((m) => ({ default: m.ComparePage }))
);
const PtBuilderPage = React.lazy(() =>
  import("./pages/PtBuilderPage").then((m) => ({ default: m.PtBuilderPage }))
);
const SettingsPage = React.lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const StockDetailPage = React.lazy(() =>
  import("./pages/StockDetailPage").then((m) => ({ default: m.StockDetailPage }))
);
import type { DetailTab } from "./pages/StockDetailPage";

const VALID_DETAIL_TABS = new Set<DetailTab>([
  "overview",
  "technicals",
  "valuation",
  "quality",
  "fundamentals",
  "catalysts",
  "intel",
]);

export type StockTab =
  | "home"
  | "dashboard"
  | "lists"
  | "portfolio"
  | "endgame"
  | "metis_portfolio"
  | "prebuy"
  | "markets"
  | "heatmap"
  | "macro"
  | "sentiment"
  | "news"
  | "youtube"
  | "academy"
  | "compare"
  | "pt_builder"
  | "stocks_agent"
  | "settings"
  | "detail";

const TAB_TO_HASH: Record<Exclude<StockTab, "detail">, string> = {
  home: "#/home",
  dashboard: "#/screening",
  lists: "#/themes",
  portfolio: "#/portfolio",
  endgame: "#/endgame",
  metis_portfolio: "#/metis-portfolio",
  prebuy: "#/prebuy",
  markets: "#/markets",
  heatmap: "#/heatmap",
  macro: "#/macro",
  sentiment: "#/sentiment",
  news: "#/news",
  youtube: "#/youtube",
  academy: "#/academy",
  compare: "#/compare",
  pt_builder: "#/pt-builder",
  stocks_agent: "#/stocks/agent",
  settings: "#/settings",
};

const TAB_LABELS: Record<StockTab, string> = {
  home: "Home",
  dashboard: "Screening Room",
  lists: "Curated Themes",
  portfolio: "Portfolio",
  endgame: "Endgame",
  metis_portfolio: "Metis Portfolio",
  prebuy: "Antechamber",
  markets: "Market Pulse",
  heatmap: "S&P 500 Heatmap",
  macro: "Macro Horizon",
  sentiment: "Market Pulse",
  news: "Media Coverage",
  youtube: "Media Coverage",
  academy: "Alpha Academy",
  compare: "Comparison Tool",
  pt_builder: "Target Lock",
  stocks_agent: "Quant Agent",
  settings: "Scoring Settings",
  detail: "Home",
};

export const StocksApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const [previousTab, setPreviousTab] = useState<Exclude<StockTab, "detail">>("home");
  const [visitedTabs, setVisitedTabs] = useState<Set<Exclude<StockTab, "detail">>>(
    () => new Set([activeTab === "detail" ? "home" : (activeTab as Exclude<StockTab, "detail">)])
  );
  const [stocks, setStocks] = useState<StockSummary[]>([]);
  const [benchmarks, setBenchmarks] = useState<StockSummary[]>([]);
  const [openingTape, setOpeningTape] = useState<OpeningTapeSignal | null>(null);
  const [ownedMap, setOwnedMap] = useState<Record<string, PortfolioHoldingItem>>({});
  const [prebuy, setPrebuy] = useState<PreBuySummaryResponse | null>(null);
  const [alerts, setAlerts] = useState<StockAlertsResponse | null>(null);
  const [prebuyOpen, setPrebuyOpen] = useState(false);
  const [quantExternalPrompt, setQuantExternalPrompt] = useState<{
    text: string;
    autoRun?: boolean;
    seq: number;
  } | null>(null);
  const [refreshMode, setRefreshMode] = useState<"prices" | "full" | "pts" | null>(null);
  const [autoRefreshLabel, setAutoRefreshLabel] = useState<string | null>(null);
  const [refreshToast, setRefreshToast] = useState<{ tone: "ok" | "err"; message: string } | null>(null);
  const [compareSeed, setCompareSeed] = useState<string[] | null>(null);
  const [settingsSeed, setSettingsSeed] = useState<{ section?: string; nonce: number } | null>(() => {
    const trimmed = (hash || "").trim();
    const [pathOnly, queryStr] = trimmed.split("?");
    if (/^#\/settings$/i.test(pathOnly) && queryStr) {
      const sec = new URLSearchParams(queryStr).get("section")?.trim();
      if (sec) return { section: sec, nonce: 1 };
    }
    return null;
  });
  const [ptBuilderSeed, setPtBuilderSeed] = useState<{ symbol?: string; nonce: number } | null>(() => {
    const trimmed = (hash || "").trim();
    const [pathOnly, queryStr] = trimmed.split("?");
    const m = pathOnly.match(/^#\/pt-builder\/([^/?#]+)$/i);
    if (m) {
      try {
        return { symbol: decodeURIComponent(m[1]).trim().toUpperCase(), nonce: 1 };
      } catch {
        return { symbol: m[1].trim().toUpperCase(), nonce: 1 };
      }
    }
    if (/^#\/pt-builder$/i.test(pathOnly) && queryStr) {
      const sym = new URLSearchParams(queryStr).get("symbol")?.trim().toUpperCase();
      if (sym) return { symbol: sym, nonce: 1 };
    }
    return null;
  });
  const [detailTabSeed, setDetailTabSeed] = useState<{ tab?: DetailTab; nonce: number }>(() => {
    const trimmed = (hash || "").trim();
    const [pathOnly, queryStr] = trimmed.split("?");
    if (/^#\/stock\/[^/?#]+$/i.test(pathOnly) && queryStr) {
      const qt = new URLSearchParams(queryStr).get("tab")?.trim().toLowerCase() as DetailTab | undefined;
      if (qt && VALID_DETAIL_TABS.has(qt)) {
        return { tab: qt, nonce: 1 };
      }
    }
    return { tab: undefined, nonce: 0 };
  });
  const [refreshVersion, setRefreshVersion] = useState(0);
  const [priceRefreshVersion, setPriceRefreshVersion] = useState(0);
  const [portfolioVersion, setPortfolioVersion] = useState(0);
  const [pollIntervalMs, setPollIntervalMs] = useState(60_000);
  const [academyDrawer, setAcademyDrawer] = useState<AcademyMetricContext | null>(null);
  const [academySeed, setAcademySeed] = useState<{
    subTab?: AcademySubTab;
    symbol?: string;
    guideSlug?: string;
    nonce: number;
  } | null>(null);
  const [screeningSubTab, setScreeningSubTab] = useState<"screener" | "themes">(() =>
    /^#\/(themes|lists)/i.test((hash || "").trim()) ? "themes" : "screener"
  );
  const [pulseSeed, setPulseSeed] = useState<{ tab: MarketPulseTab; nonce: number }>(() => {
    const clean = (hash || "").trim();
    if (/^#\/sentiment/i.test(clean)) return { tab: "sentiment", nonce: 1 };
    if (/^#\/markets\?tab=sentiment/i.test(clean)) return { tab: "sentiment", nonce: 1 };
    if (/^#\/markets\?tab=breadth/i.test(clean)) return { tab: "breadth", nonce: 1 };
    if (/^#\/markets\?tab=tables/i.test(clean)) return { tab: "tables", nonce: 1 };
    return { tab: "tape", nonce: 1 };
  });
  const [scoopSeed, setScoopSeed] = useState<{
    tab: "news" | "form4" | "videos";
    nonce: number;
  }>(() => {
    const clean = (hash || "").trim();
    if (/^#\/insider/i.test(clean)) return { tab: "form4", nonce: 1 };
    if (/^#\/youtube/i.test(clean)) return { tab: "videos", nonce: 1 };
    return { tab: "news", nonce: 1 };
  });
  const [prebuySeed, setPrebuySeed] = useState<{
    tab: "queue" | "ranker" | "discovery" | "scorecard";
    nonce: number;
  }>(() => {
    const clean = (hash || "").trim();
    const [pathPart, qs] = clean.split("?");
    if (/^#\/prebuy$/i.test(pathPart)) {
      const qt = new URLSearchParams(qs || "").get("tab");
      if (qt === "ranker" || qt === "discovery" || qt === "scorecard" || qt === "queue") {
        return { tab: qt, nonce: 1 };
      }
    }
    return { tab: "queue", nonce: 1 };
  });
  const hydratedBenchmarksRef = useRef<Set<string>>(new Set());
  const mutationSeqRef = useRef(0);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastSwapHashRef = useRef<string>("");
  const [swapSimSeed, setSwapSimSeed] = useState<SwapSimulatorSeed | null>(null);

  const openSwapSimulator = useCallback((seed?: Partial<SwapSimulatorSeed>) => {
    setSwapSimSeed({
      buySymbol: seed?.buySymbol,
      sellSymbol: seed?.sellSymbol,
      plannedAmount: seed?.plannedAmount,
      sleeve: seed?.sleeve,
      nonce: Date.now(),
    });
  }, []);

  const showToast = useCallback((tone: "ok" | "err", message: string) => {
    setRefreshToast({ tone, message });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setRefreshToast(null), 4500);
  }, []);

  const selectedSymbol = useMemo(() => {
    const clean = (hash || "").trim().split("?")[0].replace(/\/+$/, "");
    const m = clean.match(/^#\/stock\/([^/?#]+)$/i);
    if (!m) return null;
    try {
      return decodeURIComponent(m[1]).trim().toUpperCase() || null;
    } catch {
      return m[1].trim().toUpperCase() || null;
    }
  }, [hash]);

  useEffect(() => {
    const trimmed = (hash || "").trim();
    const [pathOnly, queryStr] = trimmed.split("?");
    if (/^#\/(themes|lists)$/i.test(pathOnly)) {
      setScreeningSubTab("themes");
    } else if (/^#\/screening$/i.test(pathOnly)) {
      setScreeningSubTab("screener");
    } else if (/^#\/sentiment$/i.test(pathOnly)) {
      setPulseSeed((p) => ({ tab: "sentiment", nonce: p.nonce + 1 }));
    } else if (/^#\/markets$/i.test(pathOnly)) {
      const params = new URLSearchParams(queryStr || "");
      const qt = params.get("tab");
      if (qt === "heatmap") {
        onNavigateHash("#/heatmap");
      } else if (qt === "tape" || qt === "sentiment" || qt === "breadth" || qt === "tables") {
        setPulseSeed((p) => ({ tab: qt, nonce: p.nonce + 1 }));
      }
    } else if (/^#\/insider$/i.test(pathOnly)) {
      setScoopSeed((p) => ({ tab: "form4", nonce: p.nonce + 1 }));
    } else if (/^#\/youtube$/i.test(pathOnly)) {
      setScoopSeed((p) => ({ tab: "videos", nonce: p.nonce + 1 }));
    } else if (/^#\/news$/i.test(pathOnly)) {
      setScoopSeed((p) => ({ tab: "news", nonce: p.nonce + 1 }));
    } else if (/^#\/pt-builder(\/([^/?#]+))?$/i.test(pathOnly)) {
      const m = pathOnly.match(/^#\/pt-builder\/([^/?#]+)$/i);
      const qSym = new URLSearchParams(queryStr || "").get("symbol")?.trim().toUpperCase();
      const targetSym = m ? decodeURIComponent(m[1]).trim().toUpperCase() : qSym;
      if (targetSym) {
        setPreviousTab((prev) => (activeTab !== "detail" && activeTab in TAB_TO_HASH ? (activeTab as Exclude<StockTab, "detail">) : prev || "pt_builder"));
        setDetailTabSeed((prev) => ({ tab: "valuation", nonce: prev.nonce + 1 }));
        onNavigateHash(`#/stock/${encodeURIComponent(targetSym)}?tab=valuation`);
      }
    } else if (/^#\/stock\/[^/?#]+$/i.test(pathOnly) && queryStr) {
      const qt = new URLSearchParams(queryStr).get("tab")?.trim().toLowerCase() as DetailTab | undefined;
      if (qt && VALID_DETAIL_TABS.has(qt)) {
        setDetailTabSeed((prev) => ({ tab: qt, nonce: prev.nonce + 1 }));
      }
    } else if (/^#\/portfolio$/i.test(pathOnly) && queryStr) {
      const params = new URLSearchParams(queryStr);
      const buySym = params.get("swap_buy")?.trim().toUpperCase() || undefined;
      const sellSym = params.get("swap_sell")?.trim().toUpperCase() || undefined;
      const rawAmt = params.get("swap_amt");
      const parsedAmt = rawAmt ? Number(rawAmt) : undefined;
      if ((buySym || sellSym) && trimmed !== lastSwapHashRef.current) {
        lastSwapHashRef.current = trimmed;
        setSwapSimSeed({
          buySymbol: buySym,
          sellSymbol: sellSym,
          plannedAmount: parsedAmt && Number.isFinite(parsedAmt) && parsedAmt > 0 ? parsedAmt : undefined,
          nonce: Date.now(),
        });
      }
    } else if (/^#\/prebuy$/i.test(pathOnly)) {
      const qt = new URLSearchParams(queryStr || "").get("tab");
      if (qt === "ranker" || qt === "discovery" || qt === "scorecard" || qt === "queue") {
        setPrebuySeed((p) => ({ tab: qt, nonce: p.nonce + 1 }));
      }
    } else if (/^#\/settings$/i.test(pathOnly) && queryStr) {
      const sec = new URLSearchParams(queryStr).get("section")?.trim();
      if (sec) {
        setSettingsSeed((prev) => ({ section: sec, nonce: (prev?.nonce ?? 0) + 1 }));
      }
    }
  }, [hash]);

  useEffect(() => {
    if (activeTab !== "detail" && activeTab in TAB_TO_HASH) {
      const tabKey = activeTab as Exclude<StockTab, "detail">;
      setPreviousTab(tabKey);
      setVisitedTabs((prev) => {
        if (prev.has(tabKey)) return prev;
        const next = new Set(prev);
        next.add(tabKey);
        return next;
      });
    }
  }, [activeTab]);

  const loadAlerts = useCallback(async () => {
    const seq = mutationSeqRef.current;
    try {
      const a = await api.getStockAlerts();
      if (mutationSeqRef.current !== seq) return;
      setAlerts(a);
    } catch {
      // non-fatal
    }
  }, []);

  const loadOpeningTape = useCallback(async () => {
    try {
      const overview = await api.getMarketsOverview();
      setOpeningTape(overview.opening_tape ?? null);
    } catch {
      // non-fatal
    }
  }, []);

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
      const TOP_HYDRATE = ["SPX:IND", "COMP:IND", "DJI", "BTC-USD", "GC=F", "CL=F"];
      const missingBench = b.filter(
        (x) =>
          TOP_HYDRATE.includes(x.symbol) &&
          x.price == null &&
          !hydratedBenchmarksRef.current.has(x.symbol)
      );
      if (missingBench.length > 0) {
        for (const item of missingBench) {
          hydratedBenchmarksRef.current.add(item.symbol);
          api
            .refreshSingleStock(item.symbol)
            .then((refreshed) => {
              setBenchmarks((prev) =>
                prev.map((x) => (x.symbol === refreshed.symbol ? refreshed : x))
              );
            })
            .catch(() => {
              // non-fatal
            });
        }
      }
      loadPortfolioMap();
      loadPreBuy();
      loadAlerts();
      loadOpeningTape();
    } catch {
      // non-fatal
    }
  }, [loadPortfolioMap, loadPreBuy, loadAlerts, loadOpeningTape]);

  useEffect(() => {
    const syncPollCadence = () => {
      coreApi
        .getSystemJobs()
        .then((res) => {
          const sec = res.recommended_ticker_poll_sec;
          if (typeof sec === "number" && Number.isFinite(sec)) {
            setPollIntervalMs(Math.max(30_000, Math.min(300_000, Math.round(sec * 1000))));
          }
          const jobs = res.jobs || [];
          const pulse = jobs.find((j) => j.id === "stocks_ticker_pulse");
          const full = jobs.find((j) => j.id === "stocks_watchlist_refresh");
          const parts: string[] = [];
          if (pulse?.state_label) parts.push(`Prices: ${pulse.state_label}`);
          if (full?.state_label) parts.push(`Scores: ${full.state_label}`);
          setAutoRefreshLabel(parts.length > 0 ? parts.join(" · ") : null);
        })
        .catch(() => {
          // non-fatal
        });
    };
    syncPollCadence();
    const id = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      syncPollCadence();
    }, 5 * 60_000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    loadWatchlistAndBenchmarks();
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      loadWatchlistAndBenchmarks();
    }, pollIntervalMs);
    return () => clearInterval(timer);
  }, [loadWatchlistAndBenchmarks, pollIntervalMs]);

  const navigateStockTab = useCallback(
    (tab: StockTab) => {
      if (tab === "detail") return;
      if (tab === "lists") {
        setScreeningSubTab("themes");
        onNavigateHash("#/themes");
        return;
      }
      if (tab === "sentiment") {
        setPulseSeed((p) => ({ tab: "sentiment", nonce: p.nonce + 1 }));
        onNavigateHash("#/sentiment");
        return;
      }
      if (tab === "markets") {
        setPulseSeed((p) => ({ tab: "tape", nonce: p.nonce + 1 }));
        onNavigateHash("#/markets");
        return;
      }
      if (tab === "youtube") {
        setScoopSeed((p) => ({ tab: "videos", nonce: p.nonce + 1 }));
        onNavigateHash("#/youtube");
        return;
      }
      onNavigateHash(TAB_TO_HASH[tab]);
    },
    [onNavigateHash]
  );

  const openAcademyTarget = useCallback(
    (opts: { subTab?: AcademySubTab; symbol?: string; guideSlug?: string }) => {
      setAcademySeed((prev) => ({
        ...opts,
        nonce: (prev?.nonce ?? 0) + 1,
      }));
      onNavigateHash(TAB_TO_HASH.academy);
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
    (symbol: string, tab?: DetailTab) => {
      const sym = symbol.trim().toUpperCase();
      if (!sym) return;
      if (activeTab !== "detail" && activeTab in TAB_TO_HASH) {
        setPreviousTab(activeTab as Exclude<StockTab, "detail">);
      }
      if (tab && VALID_DETAIL_TABS.has(tab)) {
        setDetailTabSeed((prev) => ({ tab, nonce: prev.nonce + 1 }));
        onNavigateHash(`#/stock/${encodeURIComponent(sym)}?tab=${tab}`);
      } else {
        setDetailTabSeed((prev) => ({ tab: "overview", nonce: prev.nonce + 1 }));
        onNavigateHash(`#/stock/${encodeURIComponent(sym)}`);
      }
    },
    [activeTab, onNavigateHash]
  );

  const openPtBuilder = useCallback(
    (symbol?: string) => {
      const sym = symbol?.trim().toUpperCase();
      if (sym) {
        openStockDetail(sym, "valuation");
      } else {
        onNavigateHash("#/pt-builder");
      }
    },
    [openStockDetail, onNavigateHash]
  );

  const openPlaybook = useCallback(() => {
    setSettingsSeed((prev) => ({ section: "playbook", nonce: (prev?.nonce ?? 0) + 1 }));
    onNavigateHash("#/settings?section=playbook");
  }, [onNavigateHash]);

  const handleRefreshPrices = async () => {
    setRefreshMode("prices");
    try {
      const res = await api.refreshPrices();
      await loadWatchlistAndBenchmarks();
      setPortfolioVersion((v) => v + 1);
      setPriceRefreshVersion((v) => v + 1);
      showToast("ok", `Quick Prices updated ${res.refreshed} tickers`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Quick price refresh failed");
    } finally {
      setRefreshMode(null);
    }
  };

  const handleRefreshAll = async () => {
    setRefreshMode("full");
    try {
      const res = await api.refreshAll();
      await loadWatchlistAndBenchmarks();
      setPortfolioVersion((v) => v + 1);
      setRefreshVersion((v) => v + 1);
      showToast("ok", `Full Refresh completed (${res.refreshed} tickers updated)`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Full refresh failed");
    } finally {
      setRefreshMode(null);
    }
  };

  const handleRefreshActivePts = async () => {
    const syms = Array.from(
      new Set([
        ...Object.keys(ownedMap).map((s) => s.toUpperCase()),
        ...(prebuy?.items ?? []).map((it) => it.symbol.toUpperCase()),
      ])
    ).filter(Boolean);
    if (syms.length === 0) {
      showToast("ok", "No active Portfolio or Pre-Buy tickers to refresh.");
      return;
    }
    setRefreshMode("pts");
    try {
      const res = await api.refreshValuations(syms, false);
      await loadWatchlistAndBenchmarks();
      setPortfolioVersion((v) => v + 1);
      setRefreshVersion((v) => v + 1);
      showToast(
        "ok",
        `Refreshed Model PTs for ${res.refreshed} active ticker(s) (Custom PTs protected)`
      );
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Model PT refresh failed");
    } finally {
      setRefreshMode(null);
    }
  };

  const ownedSymbols = useMemo(() => new Set(Object.keys(ownedMap)), [ownedMap]);

  const handleDismissAlert = useCallback(async (alertId: string) => {
    mutationSeqRef.current += 1;
    setAlerts((prev) =>
      prev
        ? {
            ...prev,
            alerts: prev.alerts.filter((a) => a.id !== alertId),
            total_count: Math.max(0, prev.total_count - 1),
          }
        : prev
    );
    try {
      const next = await api.dismissStockAlert(alertId);
      setAlerts(next);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to dismiss alert");
      void loadAlerts();
    }
  }, [showToast, loadAlerts]);

  const handleDismissAllAlerts = useCallback(async () => {
    mutationSeqRef.current += 1;
    setAlerts((prev) =>
      prev
        ? {
            ...prev,
            alerts: [],
            critical_count: 0,
            warning_count: 0,
            opportunity_count: 0,
            total_count: 0,
          }
        : prev
    );
    try {
      const next = await api.dismissAllStockAlerts();
      setAlerts(next);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : "Failed to clear alerts");
      void loadAlerts();
    }
  }, [showToast, loadAlerts]);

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
    void loadAlerts();
  }, [loadAlerts]);

  const handleStageAndAutoPlan = useCallback(async (symbol: string, stage: PreBuyStage) => {
    mutationSeqRef.current += 1;
    await api.upsertPreBuy({ symbol, stage });
    const planned = await api.autoPlanPreBuy({ symbol });
    setPrebuy(planned);
    void loadAlerts();
  }, [loadAlerts]);

  const handleRemovePreBuy = useCallback(async (symbol: string) => {
    mutationSeqRef.current += 1;
    const updated = await api.deletePreBuy(symbol);
    setPrebuy(updated);
    void loadAlerts();
  }, [loadAlerts]);

  const handleSetPreBuyTargetEntry = useCallback(
    async (symbol: string, targetEntry: number) => {
      mutationSeqRef.current += 1;
      const existing = prebuyMap[symbol];
      const updated = existing
        ? await api.updatePreBuy(symbol, { target_entry: targetEntry })
        : await api.upsertPreBuy({ symbol, stage: "pullback", target_entry: targetEntry });
      setPrebuy(updated);
      void loadAlerts();
    },
    [prebuyMap, loadAlerts]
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
      void loadAlerts();
    },
    [prebuyMap, loadAlerts]
  );

  const handlePreBuyUpdated = useCallback(
    (next: PreBuySummaryResponse) => {
      mutationSeqRef.current += 1;
      setPrebuy(next);
      void loadAlerts();
    },
    [loadAlerts]
  );

  const handlePortfolioChanged = useCallback(async () => {
    mutationSeqRef.current += 1;
    await Promise.all([loadPortfolioMap(), loadPreBuy(), loadAlerts()]);
    setPortfolioVersion((v) => v + 1);
  }, [loadPortfolioMap, loadPreBuy, loadAlerts]);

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

  const handleSwapExecuted = useCallback(
    (res: PortfolioSwapExecuteResponse) => {
      mutationSeqRef.current += 1;
      const map: Record<string, PortfolioHoldingItem> = {};
      for (const h of res.portfolio.holdings) {
        map[h.symbol] = h;
      }
      setOwnedMap(map);
      if (res.prebuy) {
        setPrebuy(res.prebuy);
      }
      setPortfolioVersion((v) => v + 1);
      setSwapSimSeed(null);
      showToast("ok", res.summary || "Executed portfolio swap");
      void loadAlerts();
      void loadWatchlistAndBenchmarks();
    },
    [loadAlerts, loadWatchlistAndBenchmarks, showToast]
  );

  return (
    <>
      <BenchmarkBar
        benchmarks={benchmarks}
        openingTape={openingTape}
        watchlist={stocks}
        alerts={alerts}
        refreshing={refreshMode !== null}
        refreshMode={refreshMode}
        onRefreshPrices={handleRefreshPrices}
        onRefresh={handleRefreshAll}
        onRefreshModelPts={handleRefreshActivePts}
        autoRefreshLabel={autoRefreshLabel}
        onOpenSystemJobs={() => onNavigateHash("#/system")}
        onSearchTicker={openStockDetail}
        onDismissAlert={handleDismissAlert}
        onDismissAllAlerts={handleDismissAllAlerts}
        onNavigateTab={navigateStockTab}
        onOpenMarkets={() => navigateStockTab("markets")}
      />

      {refreshToast && (
        <div
          className={`fixed bottom-16 right-5 z-40 px-3.5 py-2 rounded-xl border text-xs font-semibold shadow-xl flex items-center gap-2 backdrop-blur ${
            refreshToast.tone === "ok"
              ? "bg-emerald-950/90 border-emerald-500/45 text-emerald-200"
              : "bg-rose-950/90 border-rose-500/45 text-rose-200"
          }`}
        >
          <span>{refreshToast.message}</span>
          <button
            type="button"
            onClick={() => setRefreshToast(null)}
            className="opacity-70 hover:opacity-100"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
        <Suspense
          fallback={<div className="py-16 text-center text-sm text-slate-400">Loading view...</div>}
        >
          {visitedTabs.has("home") && (
            <div className={activeTab === "home" ? "block" : "hidden"}>
              <HomePage
                stocks={stocks}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                alerts={alerts}
                refreshVersion={refreshVersion}
                portfolioVersion={portfolioVersion}
                onSelectStock={openStockDetail}
                onStagePreBuy={handleStagePreBuy}
                onStageAndAutoPlan={handleStageAndAutoPlan}
                onNavigate={navigateStockTab}
                onOpenPlaybook={openPlaybook}
                onOpenPreBuyRanker={() => onNavigateHash("#/prebuy?tab=ranker")}
                onOpenMacroHorizon={() => onNavigateHash("#/macro")}
                onOpenPtBuilder={openPtBuilder}
                onDismissAlert={handleDismissAlert}
              />
            </div>
          )}

          {visitedTabs.has("dashboard") && (
            <div className={`${activeTab === "dashboard" ? "block" : "hidden"} space-y-4`}>
              <FolderTabShell
                ariaLabel="Screening Room sections"
                activeTab={screeningSubTab}
                onTabChange={(id) => setScreeningSubTab(id as "screener" | "themes")}
                tabs={[
                  {
                    id: "screener",
                    label: "Screening Room",
                    icon: <LayoutDashboard className="w-3.5 h-3.5" />,
                  },
                  {
                    id: "themes",
                    label: "Curated Themes",
                    icon: <LayoutGrid className="w-3.5 h-3.5" />,
                  },
                ]}
              />

              {screeningSubTab === "screener" ? (
                <DashboardPage
                  stocks={stocks}
                  ownedSymbols={ownedSymbols}
                  prebuyMap={prebuyMap}
                  onStagePreBuy={handleStagePreBuy}
                  onRemovePreBuy={handleRemovePreBuy}
                  onSelectStock={openStockDetail}
                  onCompareSymbols={openCompareWith}
                  onRefreshWatchlist={loadWatchlistAndBenchmarks}
                  onExplainMetric={(ctx) => setAcademyDrawer(ctx)}
                />
              ) : (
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
            </div>
          )}

          {visitedTabs.has("portfolio") && (
            <div className={activeTab === "portfolio" ? "block" : "hidden"}>
              <PortfolioPage
                watchlist={stocks}
                refreshVersion={refreshVersion}
                portfolioVersion={portfolioVersion}
                onSelectStock={openStockDetail}
                onCompareSymbols={openCompareWith}
                onOpenPlaybook={openPlaybook}
                onOpenSwapSimulator={openSwapSimulator}
                onOpenMacroHorizon={() => onNavigateHash("#/macro")}
                onOpenPtBuilder={openPtBuilder}
                onPortfolioChanged={handlePortfolioChanged}
              />
            </div>
          )}

          {visitedTabs.has("endgame") && (
            <div className={activeTab === "endgame" ? "block" : "hidden"}>
              <EndgamePage
                portfolioVersion={portfolioVersion}
                onNavigatePortfolio={() => navigateStockTab("portfolio")}
              />
            </div>
          )}

          {visitedTabs.has("metis_portfolio") && (
            <div className={activeTab === "metis_portfolio" ? "block" : "hidden"}>
              <MetisPortfolioPage
                onSelectStock={openStockDetail}
                onStagePreBuy={(sym) => handleStagePreBuy(sym, "researching")}
                onNavigateHash={onNavigateHash}
                refreshVersion={refreshVersion}
              />
            </div>
          )}

          {visitedTabs.has("prebuy") && (
            <div className={activeTab === "prebuy" ? "block" : "hidden"}>
              <PreBuyPage
                prebuy={prebuy}
                ownedMap={ownedMap}
                prebuyMap={prebuyMap}
                initialTabSeed={prebuySeed}
                onSelectStock={openStockDetail}
                onCompareSymbols={openCompareWith}
                onOpenPlaybook={openPlaybook}
                onOpenSwapSimulator={openSwapSimulator}
                onOpenMacroHorizon={() => onNavigateHash("#/macro")}
                onOpenPtBuilder={openPtBuilder}
                onStagePreBuy={handleStagePreBuy}
                onStageAndAutoPlan={handleStageAndAutoPlan}
                onPreBuyUpdated={handlePreBuyUpdated}
                onPromoted={handlePromoted}
              />
            </div>
          )}

          {visitedTabs.has("markets") && (
            <div className={activeTab === "markets" ? "block" : "hidden"}>
              <MarketPulsePage
                stocks={stocks}
                refreshVersion={refreshVersion}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                initialTab={pulseSeed.tab}
                openNonce={pulseSeed.nonce}
                onStagePreBuy={handleStagePreBuy}
                onRemovePreBuy={handleRemovePreBuy}
                onSelectStock={openStockDetail}
                onCompareSymbols={openCompareWith}
                onOpenTickerLab={(sym) => openAcademyTarget({ subTab: "lab", symbol: sym })}
                onOpenScoopTab={(tab) => {
                  setScoopSeed((p) => ({ tab, nonce: p.nonce + 1 }));
                  onNavigateHash(tab === "videos" ? "#/youtube" : tab === "form4" ? "#/insider" : "#/news");
                }}
              />
            </div>
          )}

          {visitedTabs.has("heatmap") && (
            <div className={activeTab === "heatmap" ? "block" : "hidden"}>
              <MarketHeatmap
                stocks={stocks}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                onSelectStock={openStockDetail}
                onCompareSymbols={openCompareWith}
                onOpenTickerLab={(sym) => openAcademyTarget({ subTab: "lab", symbol: sym })}
              />
            </div>
          )}

          {visitedTabs.has("macro") && (
            <div className={activeTab === "macro" ? "block" : "hidden"}>
              <MacroHorizonPage onNavigateHash={onNavigateHash} />
            </div>
          )}

          {visitedTabs.has("news") && (
            <div className={activeTab === "news" ? "block" : "hidden"}>
              <NewsPage
                watchlist={stocks}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                refreshVersion={refreshVersion}
                initialView={scoopSeed.tab}
                openNonce={scoopSeed.nonce}
                onStagePreBuy={handleStagePreBuy}
                onRemovePreBuy={handleRemovePreBuy}
                onSelectStock={openStockDetail}
              />
            </div>
          )}

          {visitedTabs.has("academy") && (
            <div className={activeTab === "academy" ? "block" : "hidden"}>
              <AlphaAcademyPage
                stocks={stocks}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                refreshVersion={refreshVersion}
                initialSubTab={academySeed?.subTab}
                initialSymbol={academySeed?.symbol}
                initialGuideSlug={academySeed?.guideSlug}
                openNonce={academySeed?.nonce}
                onStagePreBuy={handleStagePreBuy}
                onRemovePreBuy={handleRemovePreBuy}
                onSelectStock={openStockDetail}
              />
            </div>
          )}

          {visitedTabs.has("compare") && (
            <div className={activeTab === "compare" ? "block" : "hidden"}>
              <ComparePage
                watchlist={stocks}
                initialSymbols={compareSeed}
                ownedSymbols={ownedSymbols}
                prebuyMap={prebuyMap}
                refreshVersion={refreshVersion}
                onStagePreBuy={handleStagePreBuy}
                onRemovePreBuy={handleRemovePreBuy}
                onSeedConsumed={() => setCompareSeed(null)}
                onSelectStock={openStockDetail}
                onExplainMetric={(ctx) => setAcademyDrawer(ctx)}
                onOpenTickerLab={(sym) => openAcademyTarget({ subTab: "lab", symbol: sym })}
              />
            </div>
          )}

          {visitedTabs.has("pt_builder") && (
            <div className={activeTab === "pt_builder" ? "block" : "hidden"}>
              <PtBuilderPage
                watchlist={stocks}
                ownedSymbols={Object.keys(ownedMap)}
                initialSymbol={ptBuilderSeed?.symbol}
                openNonce={ptBuilderSeed?.nonce}
                onSelectStock={openStockDetail}
                onOpenValuation={(sym) => openStockDetail(sym, "valuation")}
                onOpenSwapSimulator={openSwapSimulator}
                onOpenMacroHorizon={() => onNavigateHash("#/macro")}
                onPtPublished={async () => {
                  await Promise.all([loadWatchlistAndBenchmarks(), handlePortfolioChanged()]);
                  setRefreshVersion((v) => v + 1);
                }}
              />
            </div>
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
              initialTab={detailTabSeed.tab}
              tabNonce={detailTabSeed.nonce}
              onBack={() => navigateStockTab(previousTab)}
              onWatchlistChanged={loadWatchlistAndBenchmarks}
              onSelectStock={openStockDetail}
              onCompareSymbols={openCompareWith}
              onStagePreBuy={handleStagePreBuy}
              onStageAndAutoPlan={handleStageAndAutoPlan}
              onRemovePreBuy={handleRemovePreBuy}
              onUpdatePreBuyPlan={handleUpdatePreBuyPlan}
              onOpenPreBuyPad={() => setPrebuyOpen(true)}
              onPortfolioChanged={handlePortfolioChanged}
              onExplainMetric={(ctx) => setAcademyDrawer(ctx)}
              onOpenTickerLab={(sym) => openAcademyTarget({ subTab: "lab", symbol: sym })}
              onOpenBookLedger={() => navigateStockTab("pt_builder")}
              onPtPublished={async () => {
                await Promise.all([loadWatchlistAndBenchmarks(), handlePortfolioChanged()]);
                setRefreshVersion((v) => v + 1);
              }}
            />
          )}

          {activeTab === "stocks_agent" && (
            <StandardAgentWorkspace
              appId="stocks"
              voiceMode="compact"
              metisHandoff
              defaultSidebarOpen={false}
              externalPrompt={quantExternalPrompt}
              headerSlot={
                <AlphaQuantHeader
                  ownedMap={ownedMap}
                  prebuy={prebuy}
                  onNavigateHash={onNavigateHash}
                  onTriggerPrompt={(text, autoRun) =>
                    setQuantExternalPrompt((prev) => ({
                      text,
                      autoRun,
                      seq: (prev?.seq ?? 0) + 1,
                    }))
                  }
                />
              }
              onNavigateHash={onNavigateHash}
              onDataMutated={() => {
                void handlePortfolioChanged();
                void loadWatchlistAndBenchmarks();
              }}
            />
          )}

          {activeTab === "settings" && (
            <SettingsPage
              onSaved={loadWatchlistAndBenchmarks}
              onSelectStock={openStockDetail}
              focusSection={settingsSeed?.section}
              focusNonce={settingsSeed?.nonce}
              onOpenSystemJobs={() => onNavigateHash("#/system")}
            />
          )}
        </Suspense>
      </main>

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
        onPreBuyUpdated={handlePreBuyUpdated}
        onPromoted={handlePromoted}
      />

      <AcademyMetricDrawer
        open={academyDrawer !== null}
        context={academyDrawer}
        onClose={() => setAcademyDrawer(null)}
        onOpenInTickerLab={(sym) => openAcademyTarget({ subTab: "lab", symbol: sym })}
        onOpenAcademyGuide={(slug) =>
          openAcademyTarget({ subTab: "guides", guideSlug: slug })
        }
      />

      <SwapSimulatorModal
        open={swapSimSeed !== null}
        seed={swapSimSeed}
        holdings={Object.values(ownedMap)}
        prebuyItems={prebuy?.items ?? []}
        watchlist={stocks}
        onClose={() => setSwapSimSeed(null)}
        onExecuted={handleSwapExecuted}
        onStageInPreBuy={async (symbol, sleeve?: PositionSleeve) => {
          mutationSeqRef.current += 1;
          const updated = await api.upsertPreBuy({
            symbol,
            stage: "ready",
            sleeve: sleeve ?? "core",
          });
          setPrebuy(updated);
          showToast("ok", `Staged ${symbol} in Antechamber`);
          void loadAlerts();
        }}
      />

      <AlphaCommandPalette
        watchlist={stocks}
        holdings={Object.values(ownedMap)}
        onNavigateHash={onNavigateHash}
        onSelectStock={openStockDetail}
      />
    </>
  );
};
