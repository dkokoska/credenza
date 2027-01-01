import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  BarChart3,
  Globe,
  LayoutGrid,
  RefreshCw,
  X,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import { EcbFxRatesCard } from "../components/EcbFxRatesCard";
import { InfoTooltip } from "../components/InfoTooltip";
import { CandlestickChart } from "../components/CandlestickChart";
import { MarketHeatmap } from "../components/MarketHeatmap";
import { PerformanceStrip } from "../components/PerformanceStrip";
import { TacticalHorizonCard } from "../components/TacticalSignalsPanel";
import type {
  MarketAssetItem,
  MarketChartResponse,
  MarketsOverviewResponse,
  PreBuyItem,
  StockSummary,
} from "../types";
import { fmtPct } from "../utils/format";

type AssetSortKey = "name" | "price" | "change_pct" | "perf_1w" | "perf_1m";
type CrossWindow = "1D" | "1W" | "1M";
export type MarketRegionFilter =
  | "all"
  | "us"
  | "europe"
  | "asia"
  | "fx_rates"
  | "crypto"
  | "commodities";

const REGION_FILTER_OPTIONS: Array<{ id: MarketRegionFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "us", label: "US" },
  { id: "europe", label: "Europe" },
  { id: "asia", label: "Asia" },
  { id: "fx_rates", label: "FX & Rates" },
  { id: "crypto", label: "Crypto" },
  { id: "commodities", label: "Commodities" },
];

const YIELD_SYMBOLS = new Set(["^IRX", "^FVX", "^TNX", "^TYX"]);
const FX_FOUR_DECIMAL_SYMBOLS = new Set(["EURUSD=X", "GBPUSD=X"]);
const NO_DOLLAR_FX_SYMBOLS = new Set(["DX-Y.NYB", "JPY=X"]);
const US_EQUITY_SYMS = new Set(["SPX", "IXIC", "DJI", "RUT"]);

const CROSS_ASSET_META: Record<string, { label: string; assetClass: string }> = {
  SPX: { label: "S&P 500", assetClass: "US Equity" },
  SX5E: { label: "Euro Stoxx 50", assetClass: "Europe Equity" },
  N225: { label: "Nikkei 225", assetClass: "Asia Equity" },
  GOLD: { label: "Gold", assetClass: "Precious Metal" },
  WTI: { label: "WTI Crude", assetClass: "Energy" },
  COPPER: { label: "Copper", assetClass: "Industrial Metal" },
  BTC: { label: "Bitcoin", assetClass: "Crypto" },
  DXY: { label: "US Dollar", assetClass: "FX" },
};

function formatAssetPrice(item: MarketAssetItem): string {
  const p = item.price;
  if (p === null || p === undefined || Number.isNaN(p)) return "—";
  if (YIELD_SYMBOLS.has(item.symbol)) return `${p.toFixed(2)}%`;
  if (FX_FOUR_DECIMAL_SYMBOLS.has(item.symbol)) return p.toFixed(4);
  if (NO_DOLLAR_FX_SYMBOLS.has(item.symbol)) return p.toFixed(2);
  if (item.category === "indices" || item.category === "futures" || item.category === "europe" || item.category === "asia") {
    return p.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  const decimals = p < 5 ? 4 : 2;
  return `$${p.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}`;
}

export function getGlobalSessionStatus(): {
  region: string;
  hours: string;
  open: boolean;
}[] {
  const now = new Date();
  const day = now.getUTCDay(); // 0=Sun, 6=Sat
  const isWeekday = day >= 1 && day <= 5;
  const mins = now.getUTCHours() * 60 + now.getUTCMinutes();

  return [
    {
      region: "23×5 Futures",
      hours: "Sun 18:00 – Fri 17:00 ET (1h break 17–18 ET)",
      open:
        (day >= 1 && day <= 4 && !(mins >= 22 * 60 && mins < 23 * 60)) ||
        (day === 5 && mins < 22 * 60) ||
        (day === 0 && mins >= 23 * 60),
    },
    {
      region: "US (NYSE/Nasdaq)",
      hours: "09:30–16:00 ET",
      open: isWeekday && mins >= 14 * 60 + 30 && mins < 21 * 60,
    },
    {
      region: "Europe (LSE/Xetra)",
      hours: "08:00–16:30 CET",
      open: isWeekday && mins >= 7 * 60 && mins < 15 * 60 + 30,
    },
    {
      region: "Asia (TSE/HKEX)",
      hours: "09:00–15:00 JST",
      open: isWeekday && mins >= 0 && mins < 7 * 60,
    },
  ];
}

const Sparkline: React.FC<{ data: number[]; positive: boolean }> = ({ data, positive }) => {
  if (!data || data.length < 2) {
    return <span className="text-slate-600 text-[10px]">—</span>;
  }
  const min = Math.min(...data);
  const max = Math.max(...data);
  const span = max - min || 1;
  const w = 72;
  const h = 22;
  const pts = data
    .map((v, i) => {
      const x = (i / (data.length - 1)) * w;
      const y = h - ((v - min) / span) * (h - 4) - 2;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={w} height={h} className="inline-block overflow-visible">
      <polyline
        fill="none"
        stroke={positive ? "#10b981" : "#f43f5e"}
        strokeWidth={1.75}
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
};

function trendPill(trend: string): string {
  switch (trend) {
    case "Bullish":
      return "bg-emerald-500/15 text-emerald-400";
    case "Bearish":
      return "bg-rose-500/15 text-rose-400";
    default:
      return "bg-slate-800 text-slate-300";
  }
}

const AssetTableCard: React.FC<{
  title: string;
  items: MarketAssetItem[];
  onSelectAsset: (item: MarketAssetItem) => void;
}> = ({ title, items, onSelectAsset }) => {
  const [sortKey, setSortKey] = useState<AssetSortKey | null>(null);
  const [sortAsc, setSortAsc] = useState(false);

  const { leaderSym, laggardSym } = useMemo(() => {
    const valid = items.filter((i) => i.change_pct !== null && i.change_pct !== undefined);
    if (valid.length < 2) return { leaderSym: null as string | null, laggardSym: null as string | null };
    let top = valid[0];
    let bot = valid[0];
    for (const item of valid) {
      if ((item.change_pct ?? 0) > (top.change_pct ?? 0)) top = item;
      if ((item.change_pct ?? 0) < (bot.change_pct ?? 0)) bot = item;
    }
    return {
      leaderSym: top.symbol !== bot.symbol ? top.symbol : null,
      laggardSym: top.symbol !== bot.symbol ? bot.symbol : null,
    };
  }, [items]);

  const sortedItems = useMemo(() => {
    if (!sortKey) return items;
    return [...items].sort((a, b) => {
      if (sortKey === "name") {
        return sortAsc ? a.name.localeCompare(b.name) : b.name.localeCompare(a.name);
      }
      const va = (a[sortKey] as number | null | undefined) ?? -Infinity;
      const vb = (b[sortKey] as number | null | undefined) ?? -Infinity;
      return sortAsc ? va - vb : vb - va;
    });
  }, [items, sortKey, sortAsc]);

  const toggleSort = (key: AssetSortKey) => {
    if (sortKey === key) {
      setSortAsc((v) => !v);
    } else {
      setSortKey(key);
      setSortAsc(key === "name");
    }
  };

  const SortIcon: React.FC<{ col: AssetSortKey }> = ({ col }) => {
    if (sortKey !== col) return <ArrowUpDown className="w-2.5 h-2.5 opacity-40" />;
    return sortAsc ? <ArrowUp className="w-2.5 h-2.5 text-cyan-400" /> : <ArrowDown className="w-2.5 h-2.5 text-cyan-400" />;
  };

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slate-800 flex items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
          <InfoTooltip term="markets_heatmap_internals" showIcon>
            <span>{title}</span>
          </InfoTooltip>
        </h3>
        <span className="text-[10px] text-slate-500">Click row to chart</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-slate-800/80 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              <th className="py-2.5 px-4 text-left sticky left-0 z-10 bg-[#0d1424] border-r border-slate-800/60">
                <button onClick={() => toggleSort("name")} className="inline-flex items-center gap-1 hover:text-slate-200">
                  Asset <SortIcon col="name" />
                </button>
              </th>
              <th className="py-2.5 px-3 text-right">
                <button onClick={() => toggleSort("price")} className="inline-flex items-center justify-end gap-1 hover:text-slate-200">
                  Price <SortIcon col="price" />
                </button>
              </th>
              <th className="py-2.5 px-3 text-right">
                <button onClick={() => toggleSort("change_pct")} className="inline-flex items-center justify-end gap-1 hover:text-slate-200">
                  1D % <SortIcon col="change_pct" />
                </button>
              </th>
              <th className="py-2.5 px-3 text-right">
                <button onClick={() => toggleSort("perf_1w")} className="inline-flex items-center justify-end gap-1 hover:text-slate-200">
                  1W % <SortIcon col="perf_1w" />
                </button>
              </th>
              <th className="py-2.5 px-3 text-right">
                <button onClick={() => toggleSort("perf_1m")} className="inline-flex items-center justify-end gap-1 hover:text-slate-200">
                  1M % <SortIcon col="perf_1m" />
                </button>
              </th>
              <th className="py-2.5 px-3 text-center">30D Trend</th>
              <th className="py-2.5 px-4 text-right">Signal</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/70">
            {sortedItems.map((item) => {
              const up1d = (item.change_pct ?? 0) >= 0;
              const up1w = (item.perf_1w ?? 0) >= 0;
              const up1m = (item.perf_1m ?? 0) >= 0;
              const isLeader = item.symbol === leaderSym;
              const isLaggard = item.symbol === laggardSym;

              return (
                <tr
                  key={item.symbol}
                  onClick={() => onSelectAsset(item)}
                  className="hover:bg-slate-800/45 cursor-pointer transition"
                  title={`Open interactive chart for ${item.name}`}
                >
                  <td className="py-2.5 px-4 sticky left-0 z-10 bg-[#0d1424] border-r border-slate-800/60">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-slate-100">{item.name}</span>
                      {isLeader && (
                        <span className="px-1 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[9px] font-bold">
                          TOP
                        </span>
                      )}
                      {isLaggard && (
                        <span className="px-1 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-300 text-[9px] font-bold">
                          LAG
                        </span>
                      )}
                    </div>
                    <div className="text-[10px] text-slate-500">{item.display_symbol}</div>
                  </td>
                  <td className="py-2.5 px-3 text-right tabular-nums font-semibold text-slate-100">
                    {formatAssetPrice(item)}
                  </td>
                  <td className={`py-2.5 px-3 text-right tabular-nums font-medium ${up1d ? "text-emerald-400" : "text-rose-400"}`}>
                    {fmtPct(item.change_pct, true)}
                  </td>
                  <td className={`py-2.5 px-3 text-right tabular-nums ${up1w ? "text-emerald-400" : "text-rose-400"}`}>
                    {fmtPct(item.perf_1w, true)}
                  </td>
                  <td className={`py-2.5 px-3 text-right tabular-nums ${up1m ? "text-emerald-400" : "text-rose-400"}`}>
                    {fmtPct(item.perf_1m, true)}
                  </td>
                  <td className="py-2.5 px-3 text-center">
                    <Sparkline data={item.sparkline} positive={up1m} />
                  </td>
                  <td className="py-2.5 px-4 text-right">
                    <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold ${trendPill(item.trend)}`}>
                      {item.trend}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
};

interface MarketsProps {
  embedded?: boolean;
  embeddedView?: "overview" | "tables";
  externalData?: MarketsOverviewResponse | null;
  externalLoading?: boolean;
  externalError?: string | null;
  regionFilter?: MarketRegionFilter;
  onChangeRegionFilter?: (next: MarketRegionFilter) => void;
  onJumpToRegion?: (region: MarketRegionFilter) => void;
  refreshVersion?: number;
  stocks?: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onSelectStock?: (symbol: string) => void;
}

export const MarketsPage: React.FC<MarketsProps> = ({
  embedded = false,
  embeddedView,
  externalData,
  externalLoading,
  externalError,
  regionFilter: regionFilterProp,
  onChangeRegionFilter,
  onJumpToRegion,
  refreshVersion = 0,
  stocks = [],
  ownedSymbols,
  prebuyMap,
  onSelectStock,
}) => {
  const [viewTab, setViewTab] = useState<"overview" | "heatmap">("overview");
  const [internalData, setInternalData] = useState<MarketsOverviewResponse | null>(null);
  const [internalLoading, setInternalLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [internalError, setInternalError] = useState<string | null>(null);
  const [crossWindow, setCrossWindow] = useState<CrossWindow>("1M");
  const [localRegion, setLocalRegion] = useState<MarketRegionFilter>("all");

  const useExternal = externalData !== undefined;
  const data = useExternal ? externalData : internalData;
  const loading = useExternal ? (externalLoading ?? false) : internalLoading;
  const error = useExternal ? (externalError ?? null) : internalError;
  const activeRegion = regionFilterProp ?? localRegion;
  const setActiveRegion = (next: MarketRegionFilter) => {
    if (onChangeRegionFilter) onChangeRegionFilter(next);
    else setLocalRegion(next);
  };

  // Click-to-chart modal state
  const [selectedAsset, setSelectedAsset] = useState<MarketAssetItem | null>(null);
  const [chartPeriod, setChartPeriod] = useState("1Y");
  const [chartData, setChartData] = useState<MarketChartResponse | null>(null);
  const [chartLoading, setChartLoading] = useState(false);
  const [chartError, setChartError] = useState<string | null>(null);

  const loadData = async (force = false) => {
    if (useExternal) return;
    if (force) setRefreshing(true);
    else setInternalLoading(true);
    setInternalError(null);
    try {
      const res = await api.getMarketsOverview(force);
      setInternalData(res);
    } catch (err) {
      setInternalError(err instanceof Error ? err.message : "Failed to load market overview");
    } finally {
      setInternalLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    if (useExternal) return;
    loadData(false);
  }, [refreshVersion, useExternal]);

  useEffect(() => {
    if (!selectedAsset) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedAsset(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectedAsset]);

  useEffect(() => {
    if (!selectedAsset) {
      setChartData(null);
      return;
    }
    let active = true;
    setChartLoading(true);
    setChartError(null);
    api
      .getMarketChart(selectedAsset.symbol, chartPeriod)
      .then((res) => {
        if (active) setChartData(res);
      })
      .catch((err) => {
        if (active) setChartError(err instanceof Error ? err.message : "Chart unavailable");
      })
      .finally(() => {
        if (active) setChartLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedAsset, chartPeriod]);

  const sessions = useMemo(() => getGlobalSessionStatus(), []);

  const regionalPulse = useMemo(() => {
    if (!data) return [];
    const usEquities = data.indices.filter((i) => US_EQUITY_SYMS.has(i.display_symbol));
    const groups: { regionKey: MarketRegionFilter; label: string; items: MarketAssetItem[] }[] = [
      { regionKey: "us", label: "US Equities", items: usEquities.length > 0 ? usEquities : data.indices },
      { regionKey: "europe", label: "Europe", items: data.europe ?? [] },
      { regionKey: "asia", label: "Asia", items: data.asia ?? [] },
      { regionKey: "fx_rates", label: "FX & Rates", items: data.fx_rates ?? [] },
      { regionKey: "crypto", label: "Crypto", items: data.crypto },
      { regionKey: "commodities", label: "Commodities", items: data.commodities },
    ];

    const avgField = (
      list: MarketAssetItem[],
      field: "change_pct" | "perf_1w" | "perf_1m"
    ): number | null => {
      const vals = list
        .map((i) => i[field])
        .filter((v): v is number => v !== null && v !== undefined && !Number.isNaN(v));
      if (vals.length === 0) return null;
      return vals.reduce((acc, v) => acc + v, 0) / vals.length;
    };

    return groups.map((g) => {
      const valid1d = g.items.filter(
        (i) => i.change_pct !== null && i.change_pct !== undefined && !Number.isNaN(i.change_pct)
      );
      const adv = valid1d.filter((i) => (i.change_pct ?? 0) >= 0).length;
      const tot = valid1d.length;
      const advPct = tot > 0 ? (adv / tot) * 100 : 0;

      let leader: MarketAssetItem | null = null;
      let laggard: MarketAssetItem | null = null;
      if (valid1d.length > 0) {
        leader = valid1d[0];
        laggard = valid1d[0];
        for (const item of valid1d) {
          if ((item.change_pct ?? 0) > (leader.change_pct ?? 0)) leader = item;
          if ((item.change_pct ?? 0) < (laggard.change_pct ?? 0)) laggard = item;
        }
      }

      return {
        regionKey: g.regionKey,
        label: g.label,
        adv,
        tot,
        advPct,
        avg1d: avgField(g.items, "change_pct"),
        avg1w: avgField(g.items, "perf_1w"),
        avg1m: avgField(g.items, "perf_1m"),
        leader,
        laggard,
      };
    });
  }, [data]);

  const crossAssetData = useMemo(() => {
    if (!data) return [];
    const all = [
      ...data.indices,
      ...(data.europe ?? []),
      ...(data.asia ?? []),
      ...(data.fx_rates ?? []),
      ...data.commodities,
      ...data.crypto,
    ];
    const byDisplay = new Map<string, MarketAssetItem>();
    for (const item of all) {
      byDisplay.set(item.display_symbol, item);
    }
    const targetSymbols = ["SPX", "SX5E", "N225", "GOLD", "WTI", "COPPER", "BTC", "DXY"];
    return targetSymbols
      .map((sym) => {
        const item = byDisplay.get(sym);
        if (!item) return null;
        const raw =
          crossWindow === "1D"
            ? item.change_pct
            : crossWindow === "1W"
            ? item.perf_1w
            : item.perf_1m;
        if (raw === null || raw === undefined) return null;
        const meta = CROSS_ASSET_META[sym];
        return {
          symbol: item.display_symbol,
          name: meta?.label ?? item.name,
          assetClass: meta?.assetClass ?? item.category,
          pct: Number((raw * 100).toFixed(2)),
          item,
        };
      })
      .filter(
        (
          x
        ): x is {
          symbol: string;
          name: string;
          assetClass: string;
          pct: number;
          item: MarketAssetItem;
        } => x !== null
      )
      .sort((a, b) => b.pct - a.pct);
  }, [data, crossWindow]);

  const equityCount = useMemo(
    () => stocks.filter((s) => s.is_benchmark === 0).length,
    [stocks]
  );

  const showOverview = !embeddedView || embeddedView === "overview";
  const showTables = !embeddedView || embeddedView === "tables";

  return (
    <div className="space-y-5">
      {/* Header & Session Clocks (hidden when parent MarketPulsePage renders shared header) */}
      {!embeddedView && (
      <div className="flex flex-wrap items-center justify-between gap-4">
        {!embedded ? (
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-2.5">
              <Globe className="w-5 h-5 text-cyan-400" />
              <div>
                <h1 className="text-xl font-bold text-slate-100">Global Markets</h1>
                <p className="text-xs text-slate-400">
                  US, European, and Asian indices, FX, Treasury yields, crypto, commodities &amp; S&amp;P heatmap
                </p>
              </div>
            </div>

            <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
              <button
                type="button"
                onClick={() => setViewTab("overview")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  viewTab === "overview"
                    ? "bg-cyan-500 text-slate-950"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Globe className="w-3.5 h-3.5" />
                Overview
              </button>
              <button
                type="button"
                onClick={() => setViewTab("heatmap")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition ${
                  viewTab === "heatmap"
                    ? "bg-cyan-500 text-slate-950"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                S&amp;P 500 Heatmap
                {equityCount > 0 && (
                  <span
                    className={`px-1.5 py-0.5 rounded-full text-[10px] tabular-nums ${
                      viewTab === "heatmap"
                        ? "bg-slate-950/20 text-slate-950"
                        : "bg-slate-800 text-slate-400"
                    }`}
                  >
                    {equityCount}
                  </span>
                )}
              </button>
            </div>
          </div>
        ) : (
          <div className="text-xs text-slate-400">
            US, European, Asian indices, FX, Treasury yields, crypto &amp; commodities
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2.5">
          {sessions.map((s) => (
            <div
              key={s.region}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-900/90 border border-slate-800 text-[11px]"
              title={s.hours}
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  s.open ? "bg-emerald-400 animate-pulse" : "bg-slate-600"
                }`}
              />
              <span className="text-slate-300 font-medium">{s.region}</span>
              <span className={s.open ? "text-emerald-400 font-semibold" : "text-slate-500"}>
                {s.open ? "Open" : "Closed"}
              </span>
            </div>
          ))}

          {data?.updated_at && (
            <span className="text-[11px] text-slate-500">
              Updated: {new Date(data.updated_at).toLocaleTimeString()}
            </span>
          )}
          <button
            onClick={() => loadData(true)}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {refreshing ? "Refreshing..." : "Refresh Markets"}
          </button>
        </div>
      </div>
      )}

      {!embedded && viewTab === "heatmap" ? (
        <MarketHeatmap
          stocks={stocks}
          ownedSymbols={ownedSymbols}
          prebuyMap={prebuyMap}
          onSelectStock={onSelectStock}
        />
      ) : loading && !data ? (
        <div className="py-16 text-center text-sm text-slate-400">
          Fetching US, European, Asian indices, FX/rates, crypto, and commodities...
        </div>
      ) : error && !data ? (
        <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
          {error}
        </div>
      ) : data ? (
        <>

      {/* 23×5 Opening Tape & US Equity Futures Strip */}
      {showOverview && (data.opening_tape || (data.futures && data.futures.length > 0)) && (
        <section
          className={`rounded-xl border p-4 space-y-3 ${
            data.opening_tape?.tone === "bearish"
              ? "bg-rose-500/[0.06] border-rose-500/35"
              : data.opening_tape?.tone === "bullish"
              ? "bg-emerald-500/[0.06] border-emerald-500/35"
              : "bg-slate-900/75 border-slate-800"
          }`}
        >
          {data.opening_tape && (
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1 min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-slate-900/90 border border-slate-700 text-[10px] font-semibold uppercase tracking-wider text-slate-300">
                    {data.opening_tape.session_label}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-bold ${
                      data.opening_tape.tone === "bearish"
                        ? "bg-rose-500/20 border border-rose-500/45 text-rose-300"
                        : data.opening_tape.tone === "bullish"
                        ? "bg-emerald-500/20 border border-emerald-500/45 text-emerald-300"
                        : "bg-slate-800 border border-slate-700 text-slate-200"
                    }`}
                  >
                    {data.opening_tape.regime}
                  </span>
                  {data.opening_tape.lead_index && (
                    <span className="text-[11px] font-medium text-cyan-300">
                      {data.opening_tape.lead_index}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-200 font-medium">
                  {data.opening_tape.headline}
                </p>
              </div>

              {data.opening_tape.drivers && data.opening_tape.drivers.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {data.opening_tape.drivers.map((drv) => (
                    <span
                      key={drv}
                      className="px-2 py-1 rounded-md bg-slate-950/75 border border-slate-800 text-[11px] text-slate-300 tabular-nums"
                    >
                      {drv}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {data.futures && data.futures.length > 0 && (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
              {data.futures.map((fut) => {
                const pos = (fut.change_pct ?? 0) >= 0;
                return (
                  <button
                    key={fut.symbol}
                    type="button"
                    onClick={() => {
                      setChartPeriod("1Y");
                      setSelectedAsset(fut);
                    }}
                    className="text-left bg-slate-950/70 hover:bg-slate-900 border border-slate-800 hover:border-cyan-500/40 rounded-lg px-3 py-2.5 transition"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-cyan-300">{fut.display_symbol}</span>
                      <span
                        className={`text-[11px] font-bold tabular-nums ${
                          fut.change_pct == null
                            ? "text-slate-400"
                            : pos
                            ? "text-emerald-400"
                            : "text-rose-400"
                        }`}
                      >
                        {fmtPct(fut.change_pct, true)}
                      </span>
                    </div>
                    <div className="flex items-baseline justify-between gap-2 mt-1">
                      <span className="text-sm font-bold text-slate-100 tabular-nums">
                        {formatAssetPrice(fut)}
                      </span>
                      <span className="text-[10px] text-slate-400 truncate">{fut.name}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </section>
      )}

      {showOverview && data.tactical_outlook && (
        <TacticalHorizonCard outlook={data.tactical_outlook} compact />
      )}

      {/* Regional Breadth Pulse Strip */}
      {showOverview && (
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-3">
        {regionalPulse.map((p) => {
          const up1d = (p.avg1d ?? 0) >= 0;
          const up1w = (p.avg1w ?? 0) >= 0;
          const up1m = (p.avg1m ?? 0) >= 0;
          return (
            <div
              key={p.label}
              onClick={onJumpToRegion ? () => onJumpToRegion(p.regionKey) : undefined}
              role={onJumpToRegion ? "button" : undefined}
              tabIndex={onJumpToRegion ? 0 : undefined}
              onKeyDown={
                onJumpToRegion
                  ? (e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onJumpToRegion(p.regionKey);
                      }
                    }
                  : undefined
              }
              title={onJumpToRegion ? `Jump to ${p.label} table` : undefined}
              className={`bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2 ${
                onJumpToRegion
                  ? "cursor-pointer hover:border-cyan-500/45 transition"
                  : ""
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-slate-200">{p.label}</span>
                <span
                  className={`px-1.5 py-0.5 rounded text-[11px] font-bold tabular-nums ${
                    p.avg1d == null
                      ? "bg-slate-800 text-slate-400"
                      : up1d
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-rose-500/15 text-rose-300"
                  }`}
                  title="Equal-weighted average 1D change"
                >
                  1D {p.avg1d != null ? fmtPct(p.avg1d, true) : "—"}
                </span>
              </div>

              <div className="space-y-1">
                <div className="flex items-center justify-between text-[11px] text-slate-400 tabular-nums">
                  <span>
                    <strong className="text-slate-100">{p.adv}/{p.tot}</strong> Advancing
                  </span>
                  <span>{p.tot > 0 ? `${Math.round(p.advPct)}%` : "—"}</span>
                </div>
                <div className="h-1.5 bg-rose-500/45 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-emerald-400 rounded-full"
                    style={{ width: `${Math.min(100, Math.max(0, p.advPct))}%` }}
                  />
                </div>
              </div>

              <div className="flex items-center justify-between gap-2 text-[10px] tabular-nums pt-0.5 border-t border-slate-800/80">
                <div className="flex items-center gap-2 text-slate-400">
                  <span>
                    1W{" "}
                    <strong className={p.avg1w == null ? "text-slate-500" : up1w ? "text-emerald-400" : "text-rose-400"}>
                      {p.avg1w != null ? fmtPct(p.avg1w, true) : "—"}
                    </strong>
                  </span>
                  <span>
                    1M{" "}
                    <strong className={p.avg1m == null ? "text-slate-500" : up1m ? "text-emerald-400" : "text-rose-400"}>
                      {p.avg1m != null ? fmtPct(p.avg1m, true) : "—"}
                    </strong>
                  </span>
                </div>

                {p.leader && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setChartPeriod("1Y");
                      setSelectedAsset(p.leader);
                    }}
                    className="text-slate-300 hover:text-cyan-300 truncate max-w-[105px] transition"
                    title={
                      p.laggard && p.laggard.symbol !== p.leader.symbol
                        ? `Leader: ${p.leader.name} (${fmtPct(p.leader.change_pct, true)}) · Laggard: ${p.laggard.name} (${fmtPct(p.laggard.change_pct, true)})`
                        : `Open chart for ${p.leader.name}`
                    }
                  >
                    Top{" "}
                    <span className="font-semibold text-emerald-400">
                      {p.leader.display_symbol} {fmtPct(p.leader.change_pct, true)}
                    </span>
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
      )}

      {/* Cross-Asset Relative Performance Chart */}
      {showOverview && crossAssetData.length > 0 && (
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <BarChart3 className="w-4 h-4 text-cyan-400" />
              <div>
                <h2 className="text-sm font-bold text-slate-100">Cross-Asset Relative Performance</h2>
                <p className="text-[11px] text-slate-400">
                  Global capital rotation across equities, metals, energy, Bitcoin, and US Dollar
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-3 text-[11px] text-slate-300">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" />
                  Gain ({crossWindow})
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-sm bg-rose-500" />
                  Loss ({crossWindow})
                </span>
              </div>

              <div className="inline-flex rounded-lg border border-slate-700 overflow-hidden text-xs">
                {(["1D", "1W", "1M"] as CrossWindow[]).map((w) => (
                  <button
                    key={w}
                    type="button"
                    onClick={() => setCrossWindow(w)}
                    className={`px-3 py-1 transition ${
                      crossWindow === w
                        ? "bg-cyan-500/20 text-cyan-300 font-semibold"
                        : "bg-slate-900 text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {w}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={crossAssetData}
                layout="vertical"
                margin={{ top: 4, right: 24, left: 10, bottom: 4 }}
              >
                <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" horizontal={false} />
                <XAxis
                  type="number"
                  stroke="#64748b"
                  fontSize={10}
                  tickFormatter={(v) => `${v}%`}
                />
                <YAxis type="category" dataKey="symbol" stroke="#cbd5e1" fontSize={11} width={60} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0f172a",
                    border: "1px solid #334155",
                    borderRadius: "8px",
                    fontSize: "11px",
                  }}
                  labelFormatter={(label, payload) => {
                    const row = payload?.[0]?.payload as
                      | { name?: string; symbol?: string; assetClass?: string }
                      | undefined;
                    return row
                      ? `${row.name} (${row.symbol}) · ${row.assetClass}`
                      : String(label);
                  }}
                  formatter={(value) => [`${Number(value) >= 0 ? "+" : ""}${Number(value).toFixed(2)}%`, crossWindow]}
                />
                <ReferenceLine x={0} stroke="#475569" />
                <Bar dataKey="pct" radius={[0, 4, 4, 0]}>
                  {crossAssetData.map((entry) => (
                    <Cell key={entry.symbol} fill={entry.pct >= 0 ? "#10b981" : "#f43f5e"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Compact Single-Line Interactive Ticker Legend */}
          <div className="flex flex-wrap items-center gap-1.5 pt-2.5 border-t border-slate-800/80 text-[11px]">
            {crossAssetData.map((entry) => {
              const pos = entry.pct >= 0;
              return (
                <button
                  key={entry.symbol}
                  type="button"
                  onClick={() => {
                    setChartPeriod("1Y");
                    setSelectedAsset(entry.item);
                  }}
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-slate-900/75 hover:bg-slate-800 border border-slate-800 hover:border-cyan-500/40 transition whitespace-nowrap"
                  title={`${entry.name} · ${entry.assetClass} — Click to open chart`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                      pos ? "bg-emerald-400" : "bg-rose-400"
                    }`}
                  />
                  <span className="font-bold text-slate-100">{entry.symbol}</span>
                  <span
                    className={`font-semibold tabular-nums ${
                      pos ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {pos ? "+" : ""}
                    {entry.pct.toFixed(2)}%
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Market Asset Tables */}
      {showTables && (
        <div className="space-y-4">
          {embeddedView === "tables" && (
            <div className="flex flex-wrap items-center gap-1.5 bg-[#0d1424]/70 border border-slate-800 rounded-xl px-3 py-2 text-[11px]">
              {REGION_FILTER_OPTIONS.map((opt) => {
                const active = activeRegion === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setActiveRegion(opt.id)}
                    className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
                      active
                        ? "bg-cyan-500/20 border-cyan-400/70 text-cyan-200"
                        : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200 hover:border-slate-700"
                    }`}
                  >
                    {opt.label}
                  </button>
                );
              })}
            </div>
          )}

          <div
            className={`grid grid-cols-1 gap-5 ${
              embeddedView === "tables" && activeRegion !== "all" && activeRegion !== "us"
                ? ""
                : "xl:grid-cols-2"
            }`}
          >
            {(activeRegion === "all" || activeRegion === "us") &&
              data.futures &&
              data.futures.length > 0 && (
                <AssetTableCard
                  title="US Equity Futures (23×5)"
                  items={data.futures}
                  onSelectAsset={(item) => {
                    setChartPeriod("1Y");
                    setSelectedAsset(item);
                  }}
                />
              )}
            {(activeRegion === "all" || activeRegion === "us") && (
              <AssetTableCard
                title="US Markets & Rates"
                items={data.indices}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
            {(activeRegion === "all" || activeRegion === "fx_rates") && (
              <AssetTableCard
                title="FX & US Treasury Yields"
                items={data.fx_rates ?? []}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
            {activeRegion === "fx_rates" && (
              <div className="lg:col-span-2">
                <EcbFxRatesCard />
              </div>
            )}
            {(activeRegion === "all" || activeRegion === "europe") && (
              <AssetTableCard
                title="European Markets"
                items={data.europe ?? []}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
            {(activeRegion === "all" || activeRegion === "asia") && (
              <AssetTableCard
                title="Asian Markets"
                items={data.asia ?? []}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
            {(activeRegion === "all" || activeRegion === "crypto") && (
              <AssetTableCard
                title="Crypto"
                items={data.crypto}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
            {(activeRegion === "all" || activeRegion === "commodities") && (
              <AssetTableCard
                title="Commodities"
                items={data.commodities}
                onSelectAsset={(item) => {
                  setChartPeriod("1Y");
                  setSelectedAsset(item);
                }}
              />
            )}
          </div>
        </div>
      )}

      {/* Interactive Asset Chart Modal */}
      {selectedAsset && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setSelectedAsset(null)}
        >
          <div
            className="bg-[#0b1120] border border-slate-700 rounded-2xl max-w-5xl w-full max-h-[92vh] overflow-y-auto p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2.5">
                  <h2 className="text-lg font-bold text-slate-100">{selectedAsset.name}</h2>
                  <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-xs font-semibold text-cyan-300">
                    {selectedAsset.display_symbol}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs mt-1">
                  <span className="font-bold text-slate-200 tabular-nums">
                    {formatAssetPrice(selectedAsset)}
                  </span>
                  <span
                    className={`font-semibold tabular-nums ${
                      (selectedAsset.change_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {fmtPct(selectedAsset.change_pct, true)} (1D)
                  </span>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setSelectedAsset(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {chartLoading && !chartData ? (
              <div className="py-16 text-center text-sm text-slate-400">
                Loading historical candles for {selectedAsset.name}...
              </div>
            ) : chartError ? (
              <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                {chartError}
              </div>
            ) : chartData ? (
              <div className="space-y-4">
                <PerformanceStrip performance={chartData.performance} />
                <CandlestickChart
                  chart={chartData.chart}
                  period={chartPeriod}
                  onPeriodChange={setChartPeriod}
                  supportResistance={chartData.technical_overview?.support_resistance}
                  defaultShowSubCharts={false}
                />
              </div>
            ) : null}
          </div>
        </div>
      )}
        </>
      ) : null}
    </div>
  );
};
