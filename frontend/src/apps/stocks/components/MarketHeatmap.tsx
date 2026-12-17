import React, { useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, Briefcase, GitCompare, Layers, Search, Target } from "lucide-react";
import type { PreBuyItem, StockSummary } from "../types";
import { canonicalSector, fmtCompact, fmtPct, fmtPrice, scoreTextColor } from "../utils/format";

export type HeatmapLens = "change_1d" | "perf_3m" | "buy_score" | "model_upside" | "bargain";
export type SizeMode = "market_cap" | "equal";

interface Props {
  stocks: StockSummary[];
  ownedSymbols?: Set<string>;
  prebuyMap?: Record<string, PreBuyItem>;
  onSelectStock?: (symbol: string) => void;
  onCompareSymbols?: (symbols: string[]) => void;
  onOpenTickerLab?: (symbol: string) => void;
}

interface HeatmapPrefs {
  universe: string;
  lens: HeatmapLens;
  sizeMode: SizeMode;
  focusPositions: boolean;
}

const PREFS_KEY = "alpha_heatmap_prefs_v1";

const DEFAULT_PREFS: HeatmapPrefs = {
  universe: "sp500",
  lens: "change_1d",
  sizeMode: "market_cap",
  focusPositions: false,
};

function loadPrefs(): HeatmapPrefs {
  try {
    const raw = window.localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    const p = JSON.parse(raw) as Partial<HeatmapPrefs>;
    return {
      universe: typeof p.universe === "string" && p.universe ? p.universe : "sp500",
      lens:
        p.lens === "perf_3m" ||
        p.lens === "buy_score" ||
        p.lens === "model_upside" ||
        p.lens === "bargain"
          ? p.lens
          : "change_1d",
      sizeMode: p.sizeMode === "equal" ? "equal" : "market_cap",
      focusPositions: Boolean(p.focusPositions),
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

const PACK_LABELS: Record<string, string> = {
  global_adrs: "Global ADRs",
  hard_assets: "Hard Assets & Metals",
  etf_core: "Core ETFs",
};

function formatPackLabel(packId: string): string {
  if (PACK_LABELS[packId]) return PACK_LABELS[packId];
  return packId
    .split(/[_-]+/)
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

const SECTOR_SHORT: Record<string, string> = {
  "Information Technology": "Info Tech",
  "Consumer Discretionary": "Cons Disc",
  "Consumer Staples": "Cons Staples",
  "Communication Services": "Comm Svcs",
  "Health Care": "Health Care",
  "Real Estate": "Real Estate",
};

function shortSectorLabel(sector: string): string {
  return SECTOR_SHORT[sector] ?? sector;
}

const LENS_OPTIONS: Array<{ id: HeatmapLens; label: string }> = [
  { id: "change_1d", label: "1D %" },
  { id: "perf_3m", label: "3M Trend" },
  { id: "buy_score", label: "Buy Score" },
  { id: "model_upside", label: "Model PT" },
  { id: "bargain", label: "Bargain" },
];

type RGB = [number, number, number];

function lerpColor(val: number, stops: Array<[number, RGB]>): string {
  if (val <= stops[0][0]) {
    const [r, g, b] = stops[0][1];
    return `rgb(${r}, ${g}, ${b})`;
  }
  const last = stops[stops.length - 1];
  if (val >= last[0]) {
    const [r, g, b] = last[1];
    return `rgb(${r}, ${g}, ${b})`;
  }
  for (let i = 0; i < stops.length - 1; i++) {
    const [x0, c0] = stops[i];
    const [x1, c1] = stops[i + 1];
    if (val >= x0 && val <= x1) {
      const t = x1 === x0 ? 0 : (val - x0) / (x1 - x0);
      const r = Math.round(c0[0] + (c1[0] - c0[0]) * t);
      const g = Math.round(c0[1] + (c1[1] - c0[1]) * t);
      const b = Math.round(c0[2] + (c1[2] - c0[2]) * t);
      return `rgb(${r}, ${g}, ${b})`;
    }
  }
  return "#1e293b";
}

const DIVERGING_STOPS: Array<[number, RGB]> = [
  [-1, [185, 28, 28]],
  [-0.45, [127, 29, 29]],
  [0, [30, 41, 59]],
  [0.45, [6, 95, 70]],
  [1, [16, 185, 129]],
];

const SCORE_STOPS: Array<[number, RGB]> = [
  [35, [153, 27, 27]],
  [52, [30, 41, 59]],
  [68, [13, 148, 136]],
  [84, [16, 185, 129]],
];

const BARGAIN_STOPS: Array<[number, RGB]> = [
  [15, [153, 27, 27]],
  [40, [30, 41, 59]],
  [65, [8, 145, 178]],
  [85, [16, 185, 129]],
];

function getMetricValue(s: StockSummary, lens: HeatmapLens): number | null {
  switch (lens) {
    case "change_1d":
      return s.change_pct ?? null;
    case "perf_3m":
      return s.perf_3m ?? null;
    case "buy_score":
      return s.composite_score ?? null;
    case "model_upside":
      return s.model_upside_pct ?? null;
    case "bargain":
      if (s.bargain_score != null) return s.bargain_score;
      if (s.rsi_14 != null) return Math.max(0, Math.min(100, (70 - s.rsi_14) * 2.2));
      return null;
  }
}

function formatMetricValue(val: number | null, lens: HeatmapLens): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  switch (lens) {
    case "change_1d":
    case "perf_3m":
    case "model_upside": {
      const pct = val * 100;
      const sign = pct > 0 ? "+" : "";
      return `${sign}${pct.toFixed(Math.abs(pct) >= 10 ? 1 : 2)}%`;
    }
    case "buy_score":
    case "bargain":
      return val.toFixed(0);
  }
}

function getTileFill(val: number | null, lens: HeatmapLens): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "#172033";
  switch (lens) {
    case "change_1d":
      return lerpColor(Math.max(-1, Math.min(1, val / 0.03)), DIVERGING_STOPS);
    case "perf_3m":
      return lerpColor(Math.max(-1, Math.min(1, val / 0.20)), DIVERGING_STOPS);
    case "model_upside":
      return lerpColor(Math.max(-1, Math.min(1, val / 0.30)), DIVERGING_STOPS);
    case "buy_score":
      return lerpColor(val, SCORE_STOPS);
    case "bargain":
      return lerpColor(val, BARGAIN_STOPS);
  }
}

interface LayoutNode<T> {
  item: T;
  x: number;
  y: number;
  w: number;
  h: number;
}

function squarify<T extends { weight: number }>(
  items: T[],
  x: number,
  y: number,
  w: number,
  h: number
): LayoutNode<T>[] {
  if (items.length === 0 || w <= 0 || h <= 0) return [];
  const valid = items
    .filter((i) => Number.isFinite(i.weight) && i.weight > 0)
    .sort((a, b) => b.weight - a.weight);
  if (valid.length === 0) return [];

  const totalWeight = valid.reduce((acc, i) => acc + i.weight, 0);
  if (totalWeight <= 0) return [];

  const totalArea = w * h;
  const scaled = valid.map((item) => ({
    item,
    area: (item.weight / totalWeight) * totalArea,
  }));

  const results: LayoutNode<T>[] = [];
  let rx = x;
  let ry = y;
  let rw = w;
  let rh = h;

  const worstAspect = (row: Array<{ area: number }>, side: number): number => {
    if (row.length === 0 || side <= 0) return Infinity;
    let sum = 0;
    let maxA = 0;
    let minA = Infinity;
    for (const r of row) {
      sum += r.area;
      if (r.area > maxA) maxA = r.area;
      if (r.area < minA) minA = r.area;
    }
    if (sum <= 0 || minA <= 0) return Infinity;
    const s2 = side * side;
    const sum2 = sum * sum;
    return Math.max((s2 * maxA) / sum2, sum2 / (s2 * minA));
  };

  const commitRow = (row: typeof scaled) => {
    const rowSum = row.reduce((acc, r) => acc + r.area, 0);
    if (rowSum <= 0 || rw <= 0 || rh <= 0) return;

    if (rw >= rh) {
      // Lay out vertical strip on the left
      const stripW = Math.min(rw, rowSum / rh);
      let cy = ry;
      for (let i = 0; i < row.length; i++) {
        const entry = row[i];
        const cellH = i === row.length - 1 ? Math.max(0, ry + rh - cy) : entry.area / Math.max(stripW, 1e-6);
        results.push({
          item: entry.item,
          x: rx,
          y: cy,
          w: stripW,
          h: Math.max(0, cellH),
        });
        cy += cellH;
      }
      rx += stripW;
      rw = Math.max(0, rw - stripW);
    } else {
      // Lay out horizontal strip on top
      const stripH = Math.min(rh, rowSum / rw);
      let cx = rx;
      for (let i = 0; i < row.length; i++) {
        const entry = row[i];
        const cellW = i === row.length - 1 ? Math.max(0, rx + rw - cx) : entry.area / Math.max(stripH, 1e-6);
        results.push({
          item: entry.item,
          x: cx,
          y: ry,
          w: Math.max(0, cellW),
          h: stripH,
        });
        cx += cellW;
      }
      ry += stripH;
      rh = Math.max(0, rh - stripH);
    }
  };

  let row: typeof scaled = [];
  for (const next of scaled) {
    const side = Math.min(rw, rh);
    if (row.length === 0 || worstAspect([...row, next], side) <= worstAspect(row, side)) {
      row.push(next);
    } else {
      commitRow(row);
      row = [next];
    }
  }
  if (row.length > 0) {
    commitRow(row);
  }

  return results;
}

interface HoveredTile {
  stock: StockSummary;
  x: number;
  y: number;
  w: number;
  h: number;
}

const MAP_HEIGHT = 660;
const SECTOR_HEADER_H = 22;

export const MarketHeatmap: React.FC<Props> = ({
  stocks,
  ownedSymbols,
  prebuyMap,
  onSelectStock,
  onCompareSymbols,
  onOpenTickerLab,
}) => {
  const initialPrefs = useMemo(() => loadPrefs(), []);
  const [universe, setUniverse] = useState<string>(initialPrefs.universe);
  const [lens, setLens] = useState<HeatmapLens>(initialPrefs.lens);
  const [sizeMode, setSizeMode] = useState<SizeMode>(initialPrefs.sizeMode);
  const [focusPositions, setFocusPositions] = useState<boolean>(initialPrefs.focusPositions);
  const [selectedSector, setSelectedSector] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [hovered, setHovered] = useState<HoveredTile | null>(null);

  const containerRef = useRef<HTMLDivElement | null>(null);
  const [mapWidth, setMapWidth] = useState<number>(1100);
  const lastWidthRef = useRef<number>(0);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(
        PREFS_KEY,
        JSON.stringify({ universe, lens, sizeMode, focusPositions })
      );
    } catch {
      // Ignore storage failures
    }
  }, [universe, lens, sizeMode, focusPositions]);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    if (el.clientWidth > 0) {
      lastWidthRef.current = el.clientWidth;
      setMapWidth(el.clientWidth);
    }
    const observer = new ResizeObserver(() => {
      if (rafRef.current !== null) return;
      rafRef.current = window.requestAnimationFrame(() => {
        rafRef.current = null;
        if (!containerRef.current) return;
        const w = containerRef.current.clientWidth;
        if (w <= 0 || w === lastWidthRef.current) return;
        lastWidthRef.current = w;
        setMapWidth(w);
      });
    });
    observer.observe(el);
    return () => {
      observer.disconnect();
      if (rafRef.current !== null) {
        window.cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, []);

  const equities = useMemo(
    () => stocks.filter((s) => s.is_benchmark === 0),
    [stocks]
  );

  const universeOptions = useMemo(() => {
    const extraPacks = new Map<string, number>();
    let spCount = 0;
    let trackedCount = 0;

    for (const s of equities) {
      const pack = (s.universe_pack || "sp500").trim();
      if (!s.universe_pack || pack === "sp500") {
        spCount += 1;
      } else {
        extraPacks.set(pack, (extraPacks.get(pack) ?? 0) + 1);
      }
      if (ownedSymbols?.has(s.symbol) || Boolean(prebuyMap?.[s.symbol])) {
        trackedCount += 1;
      }
    }

    const opts: Array<{ id: string; label: string }> = [
      { id: "sp500", label: `S&P 500 (${spCount})` },
      { id: "all", label: `All Equities (${equities.length})` },
      { id: "tracked", label: `My Portfolio + Pre-Buy (${trackedCount})` },
    ];

    for (const [packId, cnt] of Array.from(extraPacks.entries()).sort((a, b) => a[0].localeCompare(b[0]))) {
      opts.push({ id: `pack:${packId}`, label: `${formatPackLabel(packId)} (${cnt})` });
    }
    return opts;
  }, [equities, ownedSymbols, prebuyMap]);

  // Reset universe to sp500 if a selected pack disappears
  useEffect(() => {
    if (!universeOptions.some((o) => o.id === universe)) {
      setUniverse("sp500");
    }
  }, [universe, universeOptions]);

  const universeStocks = useMemo(() => {
    if (universe === "all") return equities;
    if (universe === "tracked") {
      return equities.filter(
        (s) => ownedSymbols?.has(s.symbol) || Boolean(prebuyMap?.[s.symbol])
      );
    }
    if (universe.startsWith("pack:")) {
      const packId = universe.slice(5);
      return equities.filter((s) => (s.universe_pack || "sp500").trim() === packId);
    }
    return equities.filter((s) => !s.universe_pack || s.universe_pack === "sp500");
  }, [equities, universe, ownedSymbols, prebuyMap]);

  // Reset drill-down when switching universes if the sector has no matches
  useEffect(() => {
    if (
      selectedSector &&
      !universeStocks.some((s) => (canonicalSector(s.sector) || "Other") === selectedSector)
    ) {
      setSelectedSector(null);
    }
  }, [selectedSector, universeStocks]);

  const activeStocks = useMemo(() => {
    if (!selectedSector) return universeStocks;
    return universeStocks.filter(
      (s) => (canonicalSector(s.sector) || "Other") === selectedSector
    );
  }, [universeStocks, selectedSector]);

  // Fallback median cap so unhydrated rows still render cleanly in Market Cap mode
  const fallbackCap = useMemo(() => {
    const caps = activeStocks
      .map((s) => s.market_cap)
      .filter((v): v is number => v !== null && v !== undefined && v > 0)
      .sort((a, b) => a - b);
    if (caps.length === 0) return 15_000_000_000;
    return caps[Math.floor(caps.length / 2)];
  }, [activeStocks]);

  // Summary breadth stats for current view
  const stats = useMemo(() => {
    let adv = 0;
    let dec = 0;
    let weightedSum = 0;
    let weightedWeight = 0;
    let ownedCnt = 0;
    let prebuyCnt = 0;

    for (const s of activeStocks) {
      if ((s.change_pct ?? 0) > 0) adv += 1;
      else if ((s.change_pct ?? 0) < 0) dec += 1;
      if (ownedSymbols?.has(s.symbol)) ownedCnt += 1;
      if (prebuyMap?.[s.symbol]) prebuyCnt += 1;

      const v = getMetricValue(s, lens);
      if (v !== null && !Number.isNaN(v)) {
        const w =
          sizeMode === "equal"
            ? 1
            : s.market_cap && s.market_cap > 0
            ? s.market_cap
            : fallbackCap;
        weightedSum += v * w;
        weightedWeight += w;
      }
    }

    const totalDecided = adv + dec;
    return {
      total: activeStocks.length,
      adv,
      dec,
      advPct: totalDecided > 0 ? (adv / totalDecided) * 100 : null,
      weightedAvg: weightedWeight > 0 ? weightedSum / weightedWeight : null,
      ownedCnt,
      prebuyCnt,
    };
  }, [activeStocks, lens, sizeMode, fallbackCap, ownedSymbols, prebuyMap]);

  // Build 2-level treemap layout: Sector (or Industry when drilled down) -> Stocks
  const groupsLayout = useMemo(() => {
    if (activeStocks.length === 0 || mapWidth <= 0) return [];

    const buckets = new Map<
      string,
      { name: string; weight: number; weightedSum: number; metricWeight: number; items: Array<{ stock: StockSummary; weight: number }> }
    >();

    for (const s of activeStocks) {
      const groupName = selectedSector
        ? (s.industry || "").trim() || "General"
        : canonicalSector(s.sector) || "Other";
      const w =
        sizeMode === "equal"
          ? 1
          : s.market_cap && s.market_cap > 0
          ? s.market_cap
          : fallbackCap;

      let b = buckets.get(groupName);
      if (!b) {
        b = { name: groupName, weight: 0, weightedSum: 0, metricWeight: 0, items: [] };
        buckets.set(groupName, b);
      }
      b.weight += w;
      b.items.push({ stock: s, weight: w });
      const val = getMetricValue(s, lens);
      if (val !== null && !Number.isNaN(val)) {
        b.weightedSum += val * w;
        b.metricWeight += w;
      }
    }

    const topNodes = squarify(Array.from(buckets.values()), 0, 0, mapWidth, MAP_HEIGHT);

    return topNodes.map((gNode) => {
      const b = gNode.item;
      const innerW = Math.max(0, gNode.w - 2);
      const innerH = Math.max(0, gNode.h - SECTOR_HEADER_H - 1);
      const tiles =
        innerW >= 8 && innerH >= 8
          ? squarify(b.items, gNode.x + 1, gNode.y + SECTOR_HEADER_H, innerW, innerH)
          : [];
      const avgVal = b.metricWeight > 0 ? b.weightedSum / b.metricWeight : null;
      return {
        name: b.name,
        avgVal,
        count: b.items.length,
        x: gNode.x,
        y: gNode.y,
        w: gNode.w,
        h: gNode.h,
        tiles,
      };
    });
  }, [activeStocks, mapWidth, selectedSector, sizeMode, fallbackCap, lens]);

  const cleanQuery = query.trim().toLowerCase();

  const top4InView = useMemo(() => {
    return [...activeStocks]
      .sort(
        (a, b) =>
          (b.composite_score ?? -1) - (a.composite_score ?? -1) ||
          (b.market_cap ?? 0) - (a.market_cap ?? 0)
      )
      .slice(0, 4)
      .map((s) => s.symbol);
  }, [activeStocks]);

  const legendStops = useMemo(() => {
    switch (lens) {
      case "change_1d":
        return { low: "-3%+", mid: "0%", high: "+3%+", grad: "from-red-700 via-slate-800 to-emerald-500" };
      case "perf_3m":
        return { low: "-20%+", mid: "0%", high: "+20%+", grad: "from-red-700 via-slate-800 to-emerald-500" };
      case "model_upside":
        return { low: "-15%+", mid: "0%", high: "+30%+", grad: "from-red-700 via-slate-800 to-emerald-500" };
      case "buy_score":
        return { low: "35", mid: "55", high: "82+", grad: "from-red-800 via-teal-700 to-emerald-500" };
      case "bargain":
        return { low: "Pricey", mid: "Neutral", high: "Bargain", grad: "from-red-800 via-cyan-700 to-emerald-500" };
    }
  }, [lens]);

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      {/* Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800">
            <Layers className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
            <select
              value={universe}
              onChange={(e) => {
                setUniverse(e.target.value);
                setHovered(null);
              }}
              aria-label="Heatmap Universe"
              className="bg-transparent text-xs font-semibold text-slate-200 focus:outline-none cursor-pointer pr-1"
            >
              {universeOptions.map((opt) => (
                <option key={opt.id} value={opt.id} className="bg-slate-900 text-slate-100">
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
            {LENS_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setLens(opt.id)}
                className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                  lens === opt.id
                    ? "bg-cyan-500 text-slate-950"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
            <button
              type="button"
              onClick={() => setSizeMode("market_cap")}
              className={`px-2 py-1 rounded-md text-[11px] font-semibold transition ${
                sizeMode === "market_cap"
                  ? "bg-slate-800 text-cyan-300"
                  : "text-slate-500 hover:text-slate-300"
              }`}
              title="Tile area proportional to Market Cap"
            >
              Mkt Cap
            </button>
            <button
              type="button"
              onClick={() => setSizeMode("equal")}
              className={`px-2 py-1 rounded-md text-[11px] font-semibold transition ${
                sizeMode === "equal"
                  ? "bg-slate-800 text-cyan-300"
                  : "text-slate-500 hover:text-slate-300"
              }`}
              title="Equal-weight tile size for breadth inspection"
            >
              Equal
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setFocusPositions((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
              focusPositions
                ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-300"
                : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
            }`}
            title="Highlight Portfolio holdings and Pre-Buy staged stocks"
          >
            <Briefcase className="w-3.5 h-3.5" />
            My Positions
          </button>

          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Find ticker..."
              className="w-32 focus:w-44 transition-all pl-8 pr-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-cyan-500"
            />
          </div>
        </div>
      </div>

      {/* Breadth Strip + Breadcrumb + Color Legend */}
      <div className="flex flex-wrap items-center justify-between gap-3 text-[11px] px-1">
        <div className="flex flex-wrap items-center gap-2.5 text-slate-400">
          {selectedSector && (
            <button
              type="button"
              onClick={() => {
                setSelectedSector(null);
                setHovered(null);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 font-semibold hover:bg-cyan-500/25 transition"
            >
              <ArrowLeft className="w-3 h-3" />
              All Sectors
            </button>
          )}
          <span className="font-semibold text-slate-200">
            {selectedSector ? `${selectedSector} (Sub-Industries)` : "All Sectors"}
          </span>
          <span className="text-slate-600">·</span>
          <span className="tabular-nums">{stats.total} equities</span>
          {stats.advPct !== null && (
            <>
              <span className="text-slate-600">·</span>
              <span className="tabular-nums">
                Breadth{" "}
                <span className="text-emerald-400 font-semibold">{stats.adv}▲</span>
                {" / "}
                <span className="text-rose-400 font-semibold">{stats.dec}▼</span>{" "}
                <span className="text-slate-500">({stats.advPct.toFixed(0)}% adv)</span>
              </span>
            </>
          )}
          {stats.weightedAvg !== null && (
            <>
              <span className="text-slate-600">·</span>
              <span className="tabular-nums">
                {sizeMode === "equal" ? "Avg" : "Cap-Wtd"}{" "}
                <span className="text-slate-200 font-semibold">
                  {formatMetricValue(stats.weightedAvg, lens)}
                </span>
              </span>
            </>
          )}
          {(stats.ownedCnt > 0 || stats.prebuyCnt > 0) && (
            <>
              <span className="text-slate-600">·</span>
              <span className="inline-flex items-center gap-2">
                {stats.ownedCnt > 0 && (
                  <span className="inline-flex items-center gap-1 text-emerald-300">
                    <span className="w-2 h-2 rounded-full bg-emerald-400" />
                    {stats.ownedCnt} Owned
                  </span>
                )}
                {stats.prebuyCnt > 0 && (
                  <span className="inline-flex items-center gap-1 text-cyan-300">
                    <span className="w-2 h-2 rounded-full bg-cyan-400" />
                    {stats.prebuyCnt} Pre-Buy
                  </span>
                )}
              </span>
            </>
          )}
          {onCompareSymbols && top4InView.length >= 2 && (
            <>
              <span className="text-slate-600">·</span>
              <button
                type="button"
                onClick={() => onCompareSymbols(top4InView)}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/40 text-cyan-300 font-semibold hover:bg-cyan-500/25 transition"
                title="Compare the top 4 Alpha-scored stocks currently visible on the heatmap"
              >
                <GitCompare className="w-3 h-3" />
                {selectedSector ? `Compare ${shortSectorLabel(selectedSector)} Top 4` : "Compare Top 4"}
              </button>
            </>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <span>{legendStops.low}</span>
          <div className={`w-24 h-2 rounded-full bg-gradient-to-r ${legendStops.grad} border border-slate-700/70`} />
          <span>{legendStops.high}</span>
        </div>
      </div>

      {/* Treemap Canvas */}
      <div
        ref={containerRef}
        className="relative w-full rounded-lg overflow-hidden border border-slate-800 bg-slate-950 select-none"
        style={{ height: MAP_HEIGHT, contain: "layout paint" }}
        onMouseLeave={() => setHovered(null)}
      >
        {activeStocks.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-sm text-slate-500 gap-2">
            <span>No stocks in the selected universe filter.</span>
            {universe === "tracked" && (
              <span className="text-xs text-slate-600">
                Add holdings to your Portfolio or stage tickers in Antechamber, or switch the Universe dropdown above.
              </span>
            )}
          </div>
        ) : (
          groupsLayout.map((grp) => (
            <div
              key={grp.name}
              className="absolute border border-slate-950/95 bg-slate-950 overflow-hidden"
              style={{
                left: grp.x,
                top: grp.y,
                width: grp.w,
                height: grp.h,
              }}
            >
              {/* Sector / Sub-Industry Header */}
              {grp.w >= 48 && (
                <div className="w-full h-[22px] px-1.5 flex items-center justify-between gap-1 bg-slate-900/95 border-b border-slate-800/80 text-[10px] font-bold tracking-tight text-slate-200">
                  <button
                    type="button"
                    disabled={Boolean(selectedSector)}
                    onClick={() => {
                      if (!selectedSector) {
                        setSelectedSector(grp.name);
                        setHovered(null);
                      }
                    }}
                    className={`flex-1 min-w-0 flex items-center justify-between gap-1 text-left ${
                      selectedSector
                        ? "cursor-default"
                        : "hover:text-cyan-300 cursor-pointer"
                    }`}
                    title={
                      selectedSector
                        ? `${grp.name} (${grp.count})`
                        : `Zoom into ${grp.name} (${grp.count} stocks)`
                    }
                  >
                    <span className="truncate">{shortSectorLabel(grp.name)}</span>
                    {grp.w >= 115 && grp.avgVal !== null && (
                      <span
                        className={`tabular-nums shrink-0 ${
                          lens === "change_1d" || lens === "perf_3m" || lens === "model_upside"
                            ? grp.avgVal >= 0
                              ? "text-emerald-400"
                              : "text-rose-400"
                            : "text-cyan-300"
                        }`}
                      >
                        {formatMetricValue(grp.avgVal, lens)}
                      </span>
                    )}
                  </button>
                  {grp.w >= 145 && !selectedSector && onCompareSymbols && grp.tiles.length >= 2 && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        const picks = [...grp.tiles]
                          .map((t) => t.item.stock)
                          .sort(
                            (a, b) =>
                              (b.composite_score ?? -1) - (a.composite_score ?? -1) ||
                              (b.market_cap ?? 0) - (a.market_cap ?? 0)
                          )
                          .slice(0, 4)
                          .map((s) => s.symbol);
                        onCompareSymbols(picks);
                      }}
                      title={`Compare Top 4 in ${grp.name}`}
                      className="p-0.5 rounded text-slate-400 hover:text-cyan-300 hover:bg-slate-800 shrink-0"
                    >
                      <GitCompare className="w-2.5 h-2.5" />
                    </button>
                  )}
                </div>
              )}

              {/* Constituent Stock Tiles */}
              {grp.tiles.map((t) => {
                const s = t.item.stock;
                const val = getMetricValue(s, lens);
                const bg = getTileFill(val, lens);
                const isOwned = ownedSymbols?.has(s.symbol) ?? false;
                const isPrebuy = Boolean(prebuyMap?.[s.symbol]);
                const matchesSearch =
                  !cleanQuery ||
                  s.symbol.toLowerCase().includes(cleanQuery) ||
                  (s.name ?? "").toLowerCase().includes(cleanQuery);
                const dimmedByPos = focusPositions && !isOwned && !isPrebuy;
                const dimmed = dimmedByPos || !matchesSearch;

                const showSymbolAndVal = t.w >= 46 && t.h >= 30;
                const showSymbolOnly = !showSymbolAndVal && t.w >= 26 && t.h >= 17;
                const showSubLine = t.w >= 86 && t.h >= 54 && s.price != null;

                return (
                  <button
                    key={s.symbol}
                    type="button"
                    onClick={(e) => {
                      if (e.shiftKey && onOpenTickerLab) {
                        onOpenTickerLab(s.symbol);
                      } else {
                        onSelectStock?.(s.symbol);
                      }
                    }}
                    onContextMenu={(e) => {
                      if (onOpenTickerLab) {
                        e.preventDefault();
                        onOpenTickerLab(s.symbol);
                      }
                    }}
                    onMouseEnter={() =>
                      setHovered({ stock: s, x: t.x, y: t.y, w: t.w, h: t.h })
                    }
                    className={`absolute flex flex-col items-center justify-center text-center overflow-hidden border transition-opacity duration-150 ${
                      isOwned
                        ? "border-emerald-300/90 ring-1 ring-inset ring-emerald-400/60"
                        : isPrebuy
                        ? "border-cyan-300/90 ring-1 ring-inset ring-cyan-400/60"
                        : "border-slate-950/85 hover:border-white/90"
                    } ${dimmed ? "opacity-20" : "opacity-100"} hover:z-10`}
                    style={{
                      left: t.x - grp.x,
                      top: t.y - grp.y,
                      width: t.w,
                      height: t.h,
                      backgroundColor: bg,
                    }}
                  >
                    {(isOwned || isPrebuy) && t.w >= 18 && t.h >= 18 && (
                      <span
                        className={`absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full ${
                          isOwned ? "bg-emerald-300" : "bg-cyan-300"
                        }`}
                      />
                    )}
                    {showSymbolAndVal && (
                      <>
                        <span
                          className={`font-extrabold leading-none tracking-tight text-white drop-shadow-[0_1px_2px_rgba(0,0,0,0.85)] ${
                            t.w >= 95 && t.h >= 58 ? "text-sm" : t.w >= 62 ? "text-[11px]" : "text-[9px]"
                          }`}
                        >
                          {s.symbol}
                        </span>
                        <span
                          className={`font-semibold tabular-nums leading-tight text-white/95 drop-shadow-[0_1px_2px_rgba(0,0,0,0.85)] mt-0.5 ${
                            t.w >= 95 && t.h >= 58 ? "text-xs" : "text-[9px]"
                          }`}
                        >
                          {formatMetricValue(val, lens)}
                        </span>
                        {showSubLine && (
                          <span className="text-[9px] tabular-nums text-white/75 leading-tight mt-0.5">
                            {fmtPrice(s.price)}
                          </span>
                        )}
                      </>
                    )}
                    {showSymbolOnly && (
                      <span className="text-[8px] font-bold leading-none text-white/95 drop-shadow-[0_1px_1px_rgba(0,0,0,0.85)]">
                        {s.symbol}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          ))
        )}

        {/* Crisp Floating Hover Tooltip (No backdrop-blur for 60fps over 500 tiles) */}
        {hovered && (() => {
          const s = hovered.stock;
          const isOwned = ownedSymbols?.has(s.symbol) ?? false;
          const isPrebuy = Boolean(prebuyMap?.[s.symbol]);
          const tipW = 264;
          const tipH = 195;
          const placeLeft = hovered.x + hovered.w + tipW + 14 > mapWidth;
          const left = placeLeft
            ? Math.max(8, hovered.x - tipW - 8)
            : Math.min(mapWidth - tipW - 8, hovered.x + hovered.w + 8);
          const top = Math.max(8, Math.min(MAP_HEIGHT - tipH - 8, hovered.y));

          return (
            <div
              className="pointer-events-none absolute z-30 rounded-xl bg-slate-950/95 border border-slate-700 p-3 shadow-2xl space-y-2"
              style={{ left, top, width: tipW }}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="text-sm font-bold text-slate-100">{s.symbol}</span>
                    {isOwned && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/40 text-[9px] font-bold text-emerald-300">
                        OWNED
                      </span>
                    )}
                    {isPrebuy && (
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-500/40 text-[9px] font-bold text-cyan-300">
                        PRE-BUY
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-300 truncate">{s.name || s.symbol}</div>
                  <div className="text-[10px] text-slate-500 truncate">
                    {canonicalSector(s.sector) || "Other"}
                    {s.industry ? ` › ${s.industry}` : ""}
                  </div>
                </div>
                <div className="text-right shrink-0 tabular-nums">
                  <div className="text-sm font-bold text-slate-100">{fmtPrice(s.price)}</div>
                  <div
                    className={`text-[11px] font-semibold ${
                      (s.change_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {fmtPct(s.change_pct, true)} 1D
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-x-3 gap-y-1 pt-1.5 border-t border-slate-800 text-[11px] tabular-nums">
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Mkt Cap</span>
                  <span className="text-slate-200 font-medium">{fmtCompact(s.market_cap, true)}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">3M Perf</span>
                  <span className={(s.perf_3m ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                    {fmtPct(s.perf_3m, true)}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">Buy Score</span>
                  <span className={`font-bold ${scoreTextColor(s.composite_score)}`}>
                    {s.composite_score != null ? s.composite_score.toFixed(1) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">RSI (14)</span>
                  <span className="text-slate-200">
                    {s.rsi_14 != null ? s.rsi_14.toFixed(1) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500 inline-flex items-center gap-1">
                    <Target className="w-3 h-3 text-indigo-400" /> Model PT
                  </span>
                  <span className="text-indigo-300 font-semibold">
                    {s.model_base_target != null ? fmtPrice(s.model_base_target) : "—"}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-500">PT Upside</span>
                  <span className={(s.model_upside_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                    {fmtPct(s.model_upside_pct, true)}
                  </span>
                </div>
              </div>

              <div className="text-[10px] text-cyan-400/90 font-medium pt-0.5">
                {onOpenTickerLab
                  ? "Click: Terminal · Shift/Right-Click: Ticker Lab &rarr;"
                  : "Click tile to open full stock analysis &rarr;"}
              </div>
            </div>
          );
        })()}
      </div>
    </div>
  );
};
