import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  LabelList,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  BarChart3,
  Bookmark,
  Download,
  Eye,
  EyeOff,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  TrendingUp,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  FundamentalCatalogItem,
  FundamentalChartResponse,
  FundamentalSeriesConfig,
  FundamentalSeriesPoint,
  FundamentalSymbolDataset,
  SavedFundamentalChartConfig,
  SavedFundamentalChartItem,
} from "../types";

interface Props {
  initialSymbols: string[];
  compact?: boolean;
  availableSymbols?: string[];
}

const SERIES_COLORS = [
  "#0ea5e9", // sky
  "#f97316", // orange
  "#10b981", // emerald
  "#a855f7", // purple
  "#f43f5e", // rose
  "#eab308", // amber
  "#06b6d4", // cyan
  "#84cc16", // lime
];

const GROWTH_KEY_MAP: Record<string, string> = {
  revenue: "revenue_growth",
  gross_profit: "gross_profit_growth",
  operating_income: "operating_income_growth",
  net_income: "net_income_growth",
  free_cashflow: "fcf_growth",
  eps_diluted: "eps_growth",
};

const PRESETS: { id: string; label: string; items: { indicator: string; chartType: "bar" | "line" | "area"; periodMode?: "annual" | "quarterly" | "ttm" }[] }[] = [
  {
    id: "growth",
    label: "Growth",
    items: [
      { indicator: "revenue", chartType: "bar", periodMode: "quarterly" },
      { indicator: "revenue_growth", chartType: "line", periodMode: "quarterly" },
    ],
  },
  {
    id: "margins",
    label: "Margins",
    items: [
      { indicator: "gross_margin", chartType: "line", periodMode: "quarterly" },
      { indicator: "operating_margin", chartType: "line", periodMode: "quarterly" },
      { indicator: "net_margin", chartType: "line", periodMode: "quarterly" },
      { indicator: "fcf_margin", chartType: "line", periodMode: "quarterly" },
    ],
  },
  {
    id: "cash_capex",
    label: "Cash & CapEx",
    items: [
      { indicator: "operating_cashflow", chartType: "bar", periodMode: "annual" },
      { indicator: "capex", chartType: "bar", periodMode: "annual" },
      { indicator: "free_cashflow", chartType: "line", periodMode: "annual" },
    ],
  },
  {
    id: "balance_sheet",
    label: "Balance Sheet",
    items: [
      { indicator: "cash", chartType: "bar", periodMode: "quarterly" },
      { indicator: "total_debt", chartType: "bar", periodMode: "quarterly" },
      { indicator: "net_cash", chartType: "line", periodMode: "quarterly" },
    ],
  },
];

function formatCompactValue(val: number | null | undefined, unit: string, isPctChg = false): string {
  if (val == null || !Number.isFinite(val)) return "—";
  if (isPctChg || unit === "pct") {
    return `${val.toFixed(1)}%`;
  }
  if (unit === "per_share") {
    return `$${val.toFixed(2)}`;
  }
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  const prefix = unit === "shares" ? "" : "$";
  if (abs >= 1e12) return `${sign}${prefix}${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}${prefix}${(abs / 1e9).toFixed(1)}B`;
  if (abs >= 1e6) return `${sign}${prefix}${(abs / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `${sign}${prefix}${(abs / 1e3).toFixed(0)}K`;
  return `${sign}${prefix}${abs.toFixed(0)}`;
}

function formatAxisTick(val: number, unit: string, isPctChg = false): string {
  if (!Number.isFinite(val)) return "";
  if (isPctChg || unit === "pct") return `${Math.round(val)}%`;
  if (unit === "per_share") return `$${val.toFixed(1)}`;
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  const prefix = unit === "shares" ? "" : "";
  if (abs >= 1e12) return `${sign}${prefix}${(abs / 1e12).toFixed(1)}T`;
  if (abs >= 1e9) return `${sign}${prefix}${(abs / 1e9).toFixed(0)}B`;
  if (abs >= 1e6) return `${sign}${prefix}${(abs / 1e6).toFixed(0)}M`;
  if (abs >= 1e3) return `${sign}${prefix}${(abs / 1e3).toFixed(0)}K`;
  return `${sign}${val.toFixed(0)}`;
}

function computeClientGrowth(pts: FundamentalSeriesPoint[], mode: "annual" | "quarterly" | "ttm"): FundamentalSeriesPoint[] {
  const byPeriod = new Map<string, number>();
  for (const p of pts) byPeriod.set(p.period, p.value);
  const out: FundamentalSeriesPoint[] = [];
  for (const p of pts) {
    let prevKey = "";
    if (mode === "annual") {
      const y = parseInt(p.period, 10);
      if (!Number.isFinite(y)) continue;
      prevKey = String(y - 1);
    } else {
      const m = p.period.match(/^(\d{4})-Q([1-4])$/);
      if (!m) continue;
      prevKey = `${parseInt(m[1], 10) - 1}-Q${m[2]}`;
    }
    const prev = byPeriod.get(prevKey);
    if (prev == null || Math.abs(prev) < 1e-9) continue;
    const pct = ((p.value - prev) / Math.abs(prev)) * 100;
    if (Math.abs(pct) > 50000) continue;
    out.push({ ...p, value: Number(pct.toFixed(2)) });
  }
  return out;
}

function makeDefaultSeries(symbols: string[]): FundamentalSeriesConfig[] {
  const primary = symbols[0] || "NVDA";
  if (symbols.length >= 2) {
    return symbols.slice(0, 5).map((sym, idx) => ({
      id: `${sym}-revenue-${idx}`,
      symbol: sym,
      indicator: "revenue",
      periodMode: "quarterly",
      valueMode: "value",
      chartType: "line",
      visible: true,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
    }));
  }
  return [
    {
      id: `${primary}-revenue-0`,
      symbol: primary,
      indicator: "revenue",
      periodMode: "quarterly",
      valueMode: "value",
      chartType: "bar",
      visible: true,
      color: SERIES_COLORS[0],
    },
    {
      id: `${primary}-revenue_growth-1`,
      symbol: primary,
      indicator: "revenue_growth",
      periodMode: "quarterly",
      valueMode: "value",
      chartType: "line",
      visible: true,
      color: SERIES_COLORS[1],
    },
  ];
}

function rangeCutoffDate(range: "5Y" | "10Y" | "20Y" | "MAX"): string | null {
  if (range === "MAX") return null;
  const years = range === "5Y" ? 5 : range === "10Y" ? 10 : 20;
  const d = new Date();
  d.setUTCFullYear(d.getUTCFullYear() - years);
  return d.toISOString().slice(0, 10);
}

export const FundamentalChartWorkbench: React.FC<Props> = ({
  initialSymbols,
  compact = false,
  availableSymbols = [],
}) => {
  const normalizedInit = useMemo(() => {
    const uniq = Array.from(
      new Set(initialSymbols.map((s) => s.trim().toUpperCase()).filter(Boolean))
    ).slice(0, 5);
    return uniq.length > 0 ? uniq : ["NVDA"];
  }, [initialSymbols]);

  const initKey = normalizedInit.join(",");

  const [symbols, setSymbols] = useState<string[]>(normalizedInit);
  const [symbolInput, setSymbolInput] = useState("");
  const [indicatorQuery, setIndicatorQuery] = useState("");
  const [showIndicatorMenu, setShowIndicatorMenu] = useState(false);
  const [showSavedMenu, setShowSavedMenu] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [savedCharts, setSavedCharts] = useState<SavedFundamentalChartItem[]>([]);
  const [range, setRange] = useState<"5Y" | "10Y" | "20Y" | "MAX">(compact ? "5Y" : "10Y");
  const [globalPeriod, setGlobalPeriod] = useState<"annual" | "quarterly" | "ttm">("quarterly");
  const [displayMode, setDisplayMode] = useState<"abs" | "pct_chg">("abs");
  const [showDataLabels, setShowDataLabels] = useState(true);
  const [series, setSeries] = useState<FundamentalSeriesConfig[]>(() => makeDefaultSeries(normalizedInit));
  const [data, setData] = useState<FundamentalChartResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const indMenuRef = useRef<HTMLDivElement | null>(null);
  const savedMenuRef = useRef<HTMLDivElement | null>(null);
  const lastInitKeyRef = useRef<string>(initKey);

  // Sync when primary symbols prop genuinely changes (e.g. navigating between stocks)
  useEffect(() => {
    if (lastInitKeyRef.current !== initKey) {
      lastInitKeyRef.current = initKey;
      setSymbols(normalizedInit);
      setSeries(makeDefaultSeries(normalizedInit));
    }
  }, [initKey, normalizedInit]);

  const symbolsQueryKey = symbols.join(",");

  const fetchData = useCallback(async (syms: string[], force = false) => {
    if (syms.length === 0) return;
    if (force) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getFundamentalChart(syms, force);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load fundamental data");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void fetchData(symbols, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbolsQueryKey]);

  const fetchSaved = useCallback(async () => {
    try {
      const res = await api.listSavedFundamentalCharts();
      setSavedCharts(res.items || []);
    } catch {
      // silent
    }
  }, []);

  useEffect(() => {
    void fetchSaved();
  }, [fetchSaved]);

  // Close popovers on outside click
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (indMenuRef.current && !indMenuRef.current.contains(e.target as Node)) {
        setShowIndicatorMenu(false);
      }
      if (savedMenuRef.current && !savedMenuRef.current.contains(e.target as Node)) {
        setShowSavedMenu(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const catalog = useMemo<FundamentalCatalogItem[]>(() => data?.catalog ?? [], [data]);
  const catalogByKey = useMemo(() => {
    const m = new Map<string, FundamentalCatalogItem>();
    for (const c of catalog) m.set(c.key, c);
    return m;
  }, [catalog]);

  const filteredCatalog = useMemo(() => {
    const q = indicatorQuery.trim().toLowerCase();
    const list = q
      ? catalog.filter(
          (c) =>
            c.label.toLowerCase().includes(q) ||
            c.category.toLowerCase().includes(q) ||
            c.key.toLowerCase().includes(q)
        )
      : catalog;
    const grouped: Record<string, FundamentalCatalogItem[]> = {};
    for (const item of list) {
      if (!grouped[item.category]) grouped[item.category] = [];
      grouped[item.category].push(item);
    }
    return grouped;
  }, [catalog, indicatorQuery]);

  const symbolSuggestions = useMemo(() => {
    const q = symbolInput.trim().toUpperCase();
    if (!q || availableSymbols.length === 0) return [];
    return availableSymbols
      .filter((s) => s.toUpperCase().includes(q) && !symbols.includes(s.toUpperCase()))
      .slice(0, 6);
  }, [availableSymbols, symbolInput, symbols]);

  const resolveSeriesPoints = useCallback(
    (s: FundamentalSeriesConfig): { pts: FundamentalSeriesPoint[]; unit: string; label: string } => {
      const ds: FundamentalSymbolDataset | undefined = data?.datasets?.[s.symbol];
      const meta = catalogByKey.get(s.indicator);
      if (!ds) {
        return { pts: [], unit: meta?.unit ?? "usd", label: meta?.label ?? s.indicator };
      }
      const bucket = s.periodMode === "annual" ? ds.annual : s.periodMode === "ttm" ? ds.ttm : ds.quarterly;
      if (s.valueMode === "growth" && meta?.unit !== "pct") {
        const mapped = GROWTH_KEY_MAP[s.indicator];
        const pts =
          mapped && bucket[mapped]?.length
            ? bucket[mapped]
            : computeClientGrowth(bucket[s.indicator] ?? [], s.periodMode);
        return { pts, unit: "pct", label: `${meta?.label ?? s.indicator} YoY` };
      }
      return {
        pts: bucket[s.indicator] ?? [],
        unit: meta?.unit ?? "usd",
        label: meta?.label ?? s.indicator,
      };
    },
    [catalogByKey, data]
  );

  // Build aligned chart rows, axis assignment, and latest pill values
  const chartBuild = useMemo(() => {
    const cutoff = rangeCutoffDate(range);
    const activeSeries = series.filter((s) => s.visible);
    const rowMap = new Map<string, Record<string, string | number | null>>();
    const periodMeta = new Map<string, { label: string; end_date: string }>();
    const seriesUnits = new Map<string, string>();
    const seriesLabels = new Map<string, string>();
    const latestValues = new Map<string, number>();

    let hasLeft = false;
    let hasRight = false;
    let leftUnit = "usd";

    for (const s of activeSeries) {
      const { pts, unit, label } = resolveSeriesPoints(s);
      seriesUnits.set(s.id, unit);
      seriesLabels.set(s.id, label);
      const isRight = displayMode === "pct_chg" ? false : unit === "pct";
      if (isRight) hasRight = true;
      else {
        if (!hasLeft) leftUnit = unit;
        hasLeft = true;
      }

      const filtered = cutoff ? pts.filter((p) => p.end_date >= cutoff) : pts;
      const baseVal = displayMode === "pct_chg" && filtered.length > 0 ? filtered[0].value : null;

      for (const p of filtered) {
        const key = p.period;
        if (!periodMeta.has(key) || p.end_date > (periodMeta.get(key)?.end_date ?? "")) {
          periodMeta.set(key, { label: p.label, end_date: p.end_date });
        }
        let val = p.value;
        if (displayMode === "pct_chg") {
          if (baseVal == null || Math.abs(baseVal) < 1e-9) continue;
          val = Number((((p.value - baseVal) / Math.abs(baseVal)) * 100).toFixed(2));
        }
        const row = rowMap.get(key) ?? { period: key, label: p.label, end_date: p.end_date };
        row[s.id] = val;
        rowMap.set(key, row);
        latestValues.set(s.id, val);
      }
    }

    const rows = Array.from(rowMap.values()).sort((a, b) =>
      String(a.end_date ?? "").localeCompare(String(b.end_date ?? ""))
    );

    const anySeriesRightOnly = hasRight && !hasLeft;
    return {
      rows,
      seriesUnits,
      seriesLabels,
      latestValues,
      hasLeft,
      hasRight,
      leftUnit,
      anySeriesRightOnly,
    };
  }, [displayMode, range, resolveSeriesPoints, series]);

  const handleAddSymbol = useCallback(
    (rawSym: string) => {
      const sym = rawSym.trim().toUpperCase();
      if (!sym) return;
      if (symbols.includes(sym)) {
        setSymbolInput("");
        return;
      }
      if (symbols.length >= 5) {
        setStatusMsg("Up to 5 tickers max on one chart");
        setTimeout(() => setStatusMsg(null), 2500);
        return;
      }
      const nextSyms = [...symbols, sym];
      setSymbols(nextSyms);
      setSymbolInput("");
      // Auto-add the first visible indicator for the new symbol so it shows immediately
      const refSeries = series[0];
      const ind = refSeries ? (refSeries.indicator === "revenue_growth" ? "revenue" : refSeries.indicator) : "revenue";
      const color = SERIES_COLORS[series.length % SERIES_COLORS.length];
      setSeries((prev) => [
        ...prev,
        {
          id: `${sym}-${ind}-${Date.now()}`,
          symbol: sym,
          indicator: ind,
          periodMode: globalPeriod,
          valueMode: refSeries?.valueMode ?? "value",
          chartType: prev.some((x) => x.chartType === "bar") ? "line" : "bar",
          visible: true,
          color,
        },
      ]);
    },
    [globalPeriod, series, symbols]
  );

  const handleRemoveSymbol = useCallback(
    (sym: string) => {
      if (symbols.length <= 1) return;
      setSymbols((prev) => prev.filter((s) => s !== sym));
      setSeries((prev) => prev.filter((s) => s.symbol !== sym));
    },
    [symbols.length]
  );

  const handleAddIndicator = useCallback(
    (item: FundamentalCatalogItem) => {
      const targetSym = symbols[0] || "NVDA";
      setSeries((prev) => [
        ...prev,
        {
          id: `${targetSym}-${item.key}-${Date.now()}`,
          symbol: targetSym,
          indicator: item.key,
          periodMode: globalPeriod,
          valueMode: "value",
          chartType: item.default_chart === "line" ? "line" : "bar",
          visible: true,
          color: SERIES_COLORS[prev.length % SERIES_COLORS.length],
        },
      ]);
      setIndicatorQuery("");
      setShowIndicatorMenu(false);
    },
    [globalPeriod, symbols]
  );

  const handleApplyPreset = useCallback(
    (preset: (typeof PRESETS)[number]) => {
      const primary = symbols[0] || "NVDA";
      const nextPeriod = preset.items[0]?.periodMode ?? globalPeriod;
      setGlobalPeriod(nextPeriod);
      setDisplayMode("abs");
      setSeries(
        preset.items.map((it, idx) => ({
          id: `${primary}-${it.indicator}-${idx}-${Date.now()}`,
          symbol: primary,
          indicator: it.indicator,
          periodMode: it.periodMode ?? nextPeriod,
          valueMode: "value",
          chartType: it.chartType,
          visible: true,
          color: SERIES_COLORS[idx % SERIES_COLORS.length],
        }))
      );
    },
    [globalPeriod, symbols]
  );

  const handleGlobalPeriod = useCallback((mode: "annual" | "quarterly" | "ttm") => {
    setGlobalPeriod(mode);
    setSeries((prev) => prev.map((s) => ({ ...s, periodMode: mode })));
  }, []);

  const handleApplyAll = useCallback(
    (patch: Partial<Pick<FundamentalSeriesConfig, "periodMode" | "valueMode" | "chartType" | "visible">>) => {
      if (patch.periodMode) setGlobalPeriod(patch.periodMode);
      setSeries((prev) => prev.map((s) => ({ ...s, ...patch })));
    },
    []
  );

  const handleUpdateSeries = useCallback(
    (id: string, patch: Partial<FundamentalSeriesConfig>) => {
      setSeries((prev) => prev.map((s) => (s.id === id ? { ...s, ...patch } : s)));
    },
    []
  );

  const handleRemoveSeries = useCallback((id: string) => {
    setSeries((prev) => prev.filter((s) => s.id !== id));
  }, []);

  const handleReset = useCallback(() => {
    setSymbols(normalizedInit);
    setRange(compact ? "5Y" : "10Y");
    setGlobalPeriod("quarterly");
    setDisplayMode("abs");
    setShowDataLabels(true);
    setSeries(makeDefaultSeries(normalizedInit));
  }, [compact, normalizedInit]);

  const handleExportCsv = useCallback(() => {
    if (chartBuild.rows.length === 0) return;
    const cols = ["Period", "End Date", ...series.filter((s) => s.visible).map((s) => `${s.symbol} ${chartBuild.seriesLabels.get(s.id) ?? s.indicator} (${s.periodMode})`)];
    const vis = series.filter((s) => s.visible);
    const lines = [cols.map((c) => `"${c.replace(/"/g, '""')}"`).join(",")];
    for (const r of chartBuild.rows) {
      const cells = [
        String(r.label ?? r.period ?? ""),
        String(r.end_date ?? ""),
        ...vis.map((s) => (r[s.id] == null ? "" : String(r[s.id]))),
      ];
      lines.push(cells.map((c) => `"${c.replace(/"/g, '""')}"`).join(","));
    }
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `fundamentals_${symbols.join("_")}_${globalPeriod}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, [chartBuild, globalPeriod, series, symbols]);

  const handleSaveChart = useCallback(async () => {
    const clean = saveName.trim();
    if (!clean) return;
    const cfg: SavedFundamentalChartConfig = {
      symbols,
      range,
      globalPeriod,
      displayMode,
      showDataLabels,
      series,
    };
    try {
      await api.saveFundamentalChart(clean, cfg);
      setSaveName("");
      setStatusMsg(`Saved "${clean}"`);
      setTimeout(() => setStatusMsg(null), 2500);
      void fetchSaved();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Save failed");
    }
  }, [displayMode, fetchSaved, globalPeriod, range, saveName, series, showDataLabels, symbols]);

  const handleLoadSaved = useCallback((item: SavedFundamentalChartItem) => {
    const cfg = item.config;
    if (!cfg) return;
    if (Array.isArray(cfg.symbols) && cfg.symbols.length > 0) setSymbols(cfg.symbols);
    if (cfg.range) setRange(cfg.range);
    if (cfg.globalPeriod) setGlobalPeriod(cfg.globalPeriod);
    if (cfg.displayMode) setDisplayMode(cfg.displayMode);
    if (typeof cfg.showDataLabels === "boolean") setShowDataLabels(cfg.showDataLabels);
    if (Array.isArray(cfg.series) && cfg.series.length > 0) setSeries(cfg.series);
    setShowSavedMenu(false);
  }, []);

  const handleDeleteSaved = useCallback(
    async (id: string) => {
      try {
        await api.deleteSavedFundamentalChart(id);
        void fetchSaved();
      } catch {
        // silent
      }
    },
    [fetchSaved]
  );

  const visibleSeries = useMemo(() => series.filter((s) => s.visible), [series]);
  const showLabelsNow = showDataLabels && chartBuild.rows.length <= 24;
  const sourceBadge = useMemo(() => {
    const sources = Object.values(data?.datasets ?? {}).map((d) => d.source);
    if (sources.includes("sec_xbrl")) return "SEC EDGAR XBRL";
    if (sources.includes("yfinance")) return "yfinance";
    return "No XBRL";
  }, [data]);

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
      {/* Row 1: Symbol chips + Indicator Search + Saved Charts */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5 flex-1 min-w-[220px]">
          {symbols.map((sym, idx) => (
            <span
              key={sym}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-900 border border-slate-700 text-xs font-semibold text-slate-100"
            >
              <span
                className="w-2 h-2 rounded-full"
                style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
              />
              {sym}
              {symbols.length > 1 && (
                <button
                  type="button"
                  onClick={() => handleRemoveSymbol(sym)}
                  className="text-slate-500 hover:text-rose-300 ml-0.5"
                  title={`Remove ${sym}`}
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </span>
          ))}
          {symbols.length < 5 && (
            <div className="relative">
              <input
                type="text"
                value={symbolInput}
                onChange={(e) => setSymbolInput(e.target.value.toUpperCase())}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleAddSymbol(symbolInput);
                  }
                }}
                placeholder="+ Add ticker..."
                className="w-28 px-2 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
              {symbolSuggestions.length > 0 && (
                <div className="absolute left-0 top-full mt-1 w-32 bg-slate-950 border border-slate-700 rounded-lg shadow-xl z-30 py-1">
                  {symbolSuggestions.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => handleAddSymbol(s)}
                      className="w-full text-left px-2.5 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Indicator Search Dropdown */}
          <div className="relative" ref={indMenuRef}>
            <div className="relative">
              <Search className="w-3 h-3 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={indicatorQuery}
                onFocus={() => setShowIndicatorMenu(true)}
                onChange={(e) => {
                  setIndicatorQuery(e.target.value);
                  setShowIndicatorMenu(true);
                }}
                placeholder={`Add indicator (${catalog.length || 29})...`}
                className="w-44 pl-7 pr-2 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
            {showIndicatorMenu && (
              <div className="absolute left-0 top-full mt-1 w-64 max-h-72 overflow-y-auto bg-slate-950 border border-slate-700 rounded-lg shadow-2xl z-30 p-1.5 space-y-1.5">
                {Object.entries(filteredCatalog).map(([cat, items]) => (
                  <div key={cat}>
                    <div className="px-2 py-0.5 text-[9.5px] font-bold uppercase tracking-wider text-slate-500">
                      {cat}
                    </div>
                    {items.map((item) => (
                      <button
                        key={item.key}
                        type="button"
                        onClick={() => handleAddIndicator(item)}
                        className="w-full flex items-center justify-between px-2 py-1 rounded text-[11px] text-slate-200 hover:bg-slate-800 text-left"
                      >
                        <span>{item.label}</span>
                        <span className="text-[9.5px] text-slate-500 uppercase">{item.unit}</span>
                      </button>
                    ))}
                  </div>
                ))}
                {Object.keys(filteredCatalog).length === 0 && (
                  <div className="px-2 py-3 text-[11px] text-slate-500 text-center">No matching indicators</div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Right: Source badge + Saved Charts + Refresh */}
        <div className="flex items-center gap-1.5">
          <span className="hidden sm:inline px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-400">
            {sourceBadge}
          </span>
          <div className="relative" ref={savedMenuRef}>
            <button
              type="button"
              onClick={() => setShowSavedMenu((v) => !v)}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200"
            >
              <Bookmark className="w-3 h-3 text-cyan-400" />
              Saved Charts
              {savedCharts.length > 0 && (
                <span className="px-1 rounded bg-slate-950 text-[9.5px] text-cyan-300 tabular-nums">
                  {savedCharts.length}
                </span>
              )}
            </button>
            {showSavedMenu && (
              <div className="absolute right-0 top-full mt-1 w-64 bg-slate-950 border border-slate-700 rounded-lg shadow-2xl z-30 p-2 space-y-2">
                <div className="flex items-center gap-1">
                  <input
                    type="text"
                    value={saveName}
                    onChange={(e) => setSaveName(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        void handleSaveChart();
                      }
                    }}
                    placeholder="Name current chart..."
                    className="flex-1 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
                  />
                  <button
                    type="button"
                    onClick={() => void handleSaveChart()}
                    className="px-2 py-1 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-300 text-[11px] font-semibold hover:bg-cyan-500/30"
                  >
                    <Plus className="w-3 h-3" />
                  </button>
                </div>
                <div className="max-h-48 overflow-y-auto space-y-1">
                  {savedCharts.length === 0 ? (
                    <div className="text-[11px] text-slate-500 py-2 text-center">No saved charts yet</div>
                  ) : (
                    savedCharts.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-center justify-between gap-1 px-2 py-1 rounded hover:bg-slate-900"
                      >
                        <button
                          type="button"
                          onClick={() => handleLoadSaved(item)}
                          className="text-left flex-1 text-[11px] text-slate-200 truncate"
                        >
                          {item.name}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteSaved(item.id)}
                          className="text-slate-500 hover:text-rose-400 p-0.5"
                          title="Delete saved chart"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => void fetchData(symbols, true)}
            disabled={refreshing || loading}
            className="p-1.5 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 disabled:opacity-50"
            title="Force refresh SEC EDGAR XBRL data"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Row 2: Toolbar (Reset | Period | Range | Presets | Toggles | CSV) */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5 border-t border-slate-800/80">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-[10.5px] text-slate-300"
            title="Reset chart defaults"
          >
            <RotateCcw className="w-3 h-3" />
            Reset
          </button>

          <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10.5px]">
            {(["annual", "quarterly", "ttm"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => handleGlobalPeriod(m)}
                className={`px-2 py-1 capitalize transition ${
                  globalPeriod === m
                    ? "bg-cyan-500/20 text-cyan-300 font-semibold"
                    : "bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {m === "annual" ? "Annual" : m === "quarterly" ? "Quarterly" : "TTM"}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10.5px]">
            {(["5Y", "10Y", "20Y", "MAX"] as const).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setRange(r)}
                className={`px-2 py-1 transition ${
                  range === r
                    ? "bg-slate-800 text-slate-100 font-semibold"
                    : "bg-slate-950 text-slate-400 hover:text-slate-200"
                }`}
              >
                {r}
              </button>
            ))}
          </div>

          <div className="hidden md:flex items-center gap-1 ml-1">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => handleApplyPreset(p)}
                className="px-2 py-0.5 rounded bg-slate-950 hover:bg-slate-800 border border-slate-800 text-[10px] text-slate-400 hover:text-cyan-300 transition"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowDataLabels((v) => !v)}
            className={`px-2 py-1 rounded border text-[10.5px] transition ${
              showDataLabels
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300 font-medium"
                : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
            title="Show numeric labels on bars/points (auto-hides if >24 periods)"
          >
            Labels
          </button>

          <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10.5px]">
            <button
              type="button"
              onClick={() => setDisplayMode("abs")}
              className={`px-2 py-1 ${
                displayMode === "abs"
                  ? "bg-slate-800 text-slate-100 font-semibold"
                  : "bg-slate-950 text-slate-400 hover:text-slate-200"
              }`}
            >
              Abs.
            </button>
            <button
              type="button"
              onClick={() => setDisplayMode("pct_chg")}
              className={`px-2 py-1 ${
                displayMode === "pct_chg"
                  ? "bg-slate-800 text-slate-100 font-semibold"
                  : "bg-slate-950 text-slate-400 hover:text-slate-200"
              }`}
            >
              % Chg
            </button>
          </div>

          <button
            type="button"
            onClick={handleExportCsv}
            disabled={chartBuild.rows.length === 0}
            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-800 text-[10.5px] text-slate-300 disabled:opacity-40"
            title="Download chart series as CSV"
          >
            <Download className="w-3 h-3" />
            CSV
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="text-[11px] text-cyan-300 bg-cyan-500/10 border border-cyan-500/30 rounded px-2.5 py-1">
          {statusMsg}
        </div>
      )}

      {error && (
        <div className="text-[11px] text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded px-2.5 py-1.5">
          {error}
        </div>
      )}

      {/* Chart Canvas */}
      <div className={`relative isolate z-0 w-full ${compact ? "h-[310px]" : "h-[410px]"}`}>
        {loading && !data ? (
          <div className="h-full flex items-center justify-center text-xs text-slate-400 gap-2">
            <RefreshCw className="w-4 h-4 animate-spin text-cyan-400" />
            Loading SEC EDGAR XBRL fundamentals...
          </div>
        ) : chartBuild.rows.length === 0 ? (
          <div className="h-full flex items-center justify-center text-xs text-slate-500 border border-dashed border-slate-800 rounded-lg">
            No fundamental history available for the selected series/range.
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart
              data={chartBuild.rows}
              margin={{ top: 22, right: 20, left: 6, bottom: 8 }}
            >
              <CartesianGrid stroke="#1e293b" strokeDasharray="3 3" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fill: "#94a3b8", fontSize: 10.5 }}
                axisLine={{ stroke: "#334155" }}
                tickLine={false}
                minTickGap={16}
              />
              {chartBuild.hasLeft && (
                <YAxis
                  yAxisId="left"
                  orientation="left"
                  tick={{ fill: "#94a3b8", fontSize: 10.5 }}
                  axisLine={false}
                  tickLine={false}
                  width={54}
                  tickFormatter={(v) =>
                    formatAxisTick(Number(v), chartBuild.leftUnit, displayMode === "pct_chg")
                  }
                />
              )}
              {chartBuild.hasRight && (
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  tick={{ fill: "#94a3b8", fontSize: 10.5 }}
                  axisLine={false}
                  tickLine={false}
                  width={50}
                  tickFormatter={(v) => formatAxisTick(Number(v), "pct", false)}
                />
              )}
              <Tooltip
                contentStyle={{
                  backgroundColor: "#020617",
                  borderColor: "#334155",
                  borderRadius: "0.5rem",
                  fontSize: "11px",
                  color: "#e2e8f0",
                }}
                labelStyle={{ color: "#94a3b8", fontWeight: 600, marginBottom: 4 }}
                formatter={(value: unknown, name: unknown) => {
                  const id = String(name ?? "");
                  const s = series.find((x) => x.id === id);
                  const unit = chartBuild.seriesUnits.get(id) ?? "usd";
                  const num = typeof value === "number" ? value : Number(value);
                  const label = s
                    ? `${s.symbol} · ${chartBuild.seriesLabels.get(id) ?? s.indicator}`
                    : id;
                  return [formatCompactValue(num, unit, displayMode === "pct_chg"), label];
                }}
              />
              {visibleSeries.map((s) => {
                const unit = chartBuild.seriesUnits.get(s.id) ?? "usd";
                const axisId =
                  displayMode === "pct_chg"
                    ? "left"
                    : unit === "pct"
                    ? "right"
                    : "left";
                if (s.chartType === "bar") {
                  return (
                    <Bar
                      key={s.id}
                      yAxisId={axisId}
                      dataKey={s.id}
                      name={s.id}
                      fill={s.color}
                      fillOpacity={0.85}
                      radius={[3, 3, 0, 0]}
                      maxBarSize={38}
                    >
                      {showLabelsNow && (
                        <LabelList
                          dataKey={s.id}
                          position="top"
                          fill="#cbd5e1"
                          fontSize={9}
                          formatter={(v: unknown) =>
                            v == null
                              ? ""
                              : formatCompactValue(Number(v), unit, displayMode === "pct_chg")
                          }
                        />
                      )}
                    </Bar>
                  );
                }
                if (s.chartType === "area") {
                  return (
                    <Area
                      key={s.id}
                      yAxisId={axisId}
                      type="monotone"
                      dataKey={s.id}
                      name={s.id}
                      stroke={s.color}
                      fill={s.color}
                      fillOpacity={0.16}
                      strokeWidth={2}
                      connectNulls
                      dot={showLabelsNow ? { r: 2.5, fill: s.color } : false}
                    />
                  );
                }
                return (
                  <Line
                    key={s.id}
                    yAxisId={axisId}
                    type="monotone"
                    dataKey={s.id}
                    name={s.id}
                    stroke={s.color}
                    strokeWidth={2.2}
                    connectNulls
                    dot={showLabelsNow ? { r: 2.5, fill: s.color } : false}
                  >
                    {showLabelsNow && (
                      <LabelList
                        dataKey={s.id}
                        position="top"
                        fill={s.color}
                        fontSize={9}
                        offset={6}
                        formatter={(v: unknown) =>
                          v == null
                            ? ""
                            : formatCompactValue(Number(v), unit, displayMode === "pct_chg")
                        }
                      />
                    )}
                  </Line>
                );
              })}
            </ComposedChart>
          </ResponsiveContainer>
        )}

        {/* Latest-value pill strip floating top-right inside chart container */}
        {visibleSeries.length > 0 && chartBuild.rows.length > 0 && (
          <div className="pointer-events-none absolute top-1 right-3 flex flex-wrap justify-end gap-1">
            {visibleSeries.map((s) => {
              const latest = chartBuild.latestValues.get(s.id);
              if (latest == null) return null;
              const unit = chartBuild.seriesUnits.get(s.id) ?? "usd";
              return (
                <span
                  key={s.id}
                  className="px-1.5 py-0.5 rounded text-[9.5px] font-bold text-white tabular-nums shadow"
                  style={{ backgroundColor: s.color }}
                >
                  {s.symbol}: {formatCompactValue(latest, unit, displayMode === "pct_chg")}
                </span>
              );
            })}
          </div>
        )}
      </div>

      {/* Bottom Per-Series Control Strip + Apply to all */}
      {series.length > 0 && (
        <div className="border-t border-slate-800/80 pt-2 space-y-1">
          {series.map((s) => {
            const meta = catalogByKey.get(s.indicator);
            const canToggleGrowth = meta?.unit !== "pct";
            return (
              <div
                key={s.id}
                className={`flex flex-wrap items-center justify-between gap-2 px-2 py-1 rounded-md text-[11px] ${
                  s.visible ? "bg-slate-900/60" : "bg-slate-950/50 opacity-55"
                }`}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className="w-2.5 h-2.5 rounded-full shrink-0"
                    style={{ backgroundColor: s.color }}
                  />
                  <span className="font-semibold text-slate-200">{s.symbol}</span>
                  <span className="text-slate-400 truncate">
                    — {meta?.label ?? s.indicator}
                    {s.valueMode === "growth" && canToggleGrowth ? " (YoY %)" : ""}
                  </span>
                </div>

                <div className="flex items-center gap-1.5 flex-wrap">
                  {/* Period Mode */}
                  <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10px]">
                    {(["annual", "quarterly", "ttm"] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => handleUpdateSeries(s.id, { periodMode: m })}
                        className={`px-1.5 py-0.5 ${
                          s.periodMode === m
                            ? "bg-slate-700 text-slate-100 font-semibold"
                            : "bg-slate-950 text-slate-500 hover:text-slate-300"
                        }`}
                      >
                        {m === "annual" ? "Ann" : m === "quarterly" ? "Qtr" : "TTM"}
                      </button>
                    ))}
                  </div>

                  {/* Value / Growth */}
                  {canToggleGrowth && (
                    <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10px]">
                      <button
                        type="button"
                        onClick={() => handleUpdateSeries(s.id, { valueMode: "value" })}
                        className={`px-1.5 py-0.5 ${
                          s.valueMode === "value"
                            ? "bg-slate-700 text-slate-100 font-semibold"
                            : "bg-slate-950 text-slate-500 hover:text-slate-300"
                        }`}
                      >
                        Value
                      </button>
                      <button
                        type="button"
                        onClick={() => handleUpdateSeries(s.id, { valueMode: "growth" })}
                        className={`px-1.5 py-0.5 ${
                          s.valueMode === "growth"
                            ? "bg-slate-700 text-slate-100 font-semibold"
                            : "bg-slate-950 text-slate-500 hover:text-slate-300"
                        }`}
                      >
                        Growth
                      </button>
                    </div>
                  )}

                  {/* Chart Type */}
                  <div className="inline-flex rounded border border-slate-800 overflow-hidden text-[10px]">
                    <button
                      type="button"
                      onClick={() => handleUpdateSeries(s.id, { chartType: "line" })}
                      className={`p-1 ${
                        s.chartType === "line" ? "bg-slate-700 text-cyan-300" : "bg-slate-950 text-slate-500 hover:text-slate-300"
                      }`}
                      title="Line"
                    >
                      <TrendingUp className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleUpdateSeries(s.id, { chartType: "bar" })}
                      className={`p-1 ${
                        s.chartType === "bar" ? "bg-slate-700 text-cyan-300" : "bg-slate-950 text-slate-500 hover:text-slate-300"
                      }`}
                      title="Bar"
                    >
                      <BarChart3 className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleUpdateSeries(s.id, { chartType: "area" })}
                      className={`p-1 ${
                        s.chartType === "area" ? "bg-slate-700 text-cyan-300" : "bg-slate-950 text-slate-500 hover:text-slate-300"
                      }`}
                      title="Area"
                    >
                      <Activity className="w-3 h-3" />
                    </button>
                  </div>

                  {/* Hide / Show */}
                  <button
                    type="button"
                    onClick={() => handleUpdateSeries(s.id, { visible: !s.visible })}
                    className="p-1 text-slate-400 hover:text-slate-100"
                    title={s.visible ? "Hide series" : "Show series"}
                  >
                    {s.visible ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                  </button>

                  {/* Remove */}
                  <button
                    type="button"
                    onClick={() => handleRemoveSeries(s.id)}
                    className="p-1 text-slate-500 hover:text-rose-400"
                    title="Remove series"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}

          {series.length >= 2 && (
            <div className="flex flex-wrap items-center justify-end gap-2 px-2 pt-1 text-[10px] text-slate-500">
              <span className="font-semibold text-slate-400">Apply to all:</span>
              <div className="inline-flex rounded border border-slate-800/80 overflow-hidden">
                {(["annual", "quarterly", "ttm"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => handleApplyAll({ periodMode: m })}
                    className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                  >
                    {m === "annual" ? "Ann" : m === "quarterly" ? "Qtr" : "TTM"}
                  </button>
                ))}
              </div>
              <div className="inline-flex rounded border border-slate-800/80 overflow-hidden">
                <button
                  type="button"
                  onClick={() => handleApplyAll({ valueMode: "value" })}
                  className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                >
                  Value
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyAll({ valueMode: "growth" })}
                  className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                >
                  Growth
                </button>
              </div>
              <div className="inline-flex rounded border border-slate-800/80 overflow-hidden">
                <button
                  type="button"
                  onClick={() => handleApplyAll({ chartType: "line" })}
                  className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                >
                  Line
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyAll({ chartType: "bar" })}
                  className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                >
                  Bar
                </button>
                <button
                  type="button"
                  onClick={() => handleApplyAll({ chartType: "area" })}
                  className="px-1.5 py-0.5 bg-slate-950 hover:bg-slate-800 text-slate-400 hover:text-slate-200"
                >
                  Area
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
