import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  createChart,
  ColorType,
  LineStyle,
  PriceScaleMode,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type LogicalRange,
  type MouseEventParams,
  type SeriesMarker,
  type TickMarkType,
  type Time,
  type WhitespaceData,
} from "lightweight-charts";
import { api } from "../api";
import type {
  CandlePoint,
  ChartSeries,
  ChartTime,
  DividendEvent,
  EarningsQuarter,
  PreBuyItem,
  PriceLevelRow,
} from "../types";
import { fmtCompact, fmtPrice } from "../utils/format";

interface Props {
  symbol?: string;
  chart: ChartSeries;
  period: string;
  onPeriodChange: (period: string) => void;
  loading?: boolean;
  fairValuePrice?: number | null;
  modelTargets?: { bear: number; base: number; bull: number } | null;
  avgCostPrice?: number | null;
  hasModelTargets?: boolean;
  showModelTargets?: boolean;
  onToggleModelTargets?: () => void;
  prebuyItem?: PreBuyItem;
  supportResistance?: PriceLevelRow[];
  earningsHistory?: EarningsQuarter[];
  dividendEvents?: DividendEvent[];
  refreshVersion?: number;
  defaultShowSubCharts?: boolean;
}

const PERIODS = ["1W", "1M", "3M", "6M", "1Y", "3Y", "ALL"];
const SPY_CACHE_TTL_MS = 15 * 60_000;
const MAX_SPY_CACHE_ENTRIES = 16;
const spyCandlesCache = new Map<string, { ts: number; data: CandlePoint[] }>();
const CHART_PREFS_KEY = "alpha_chart_prefs_v1";

type OverlayKey =
  | "sma20"
  | "sma50"
  | "sma200"
  | "ema12"
  | "ema26"
  | "bollinger"
  | "srLevels"
  | "tradePlan"
  | "avgCost"
  | "events";

type ChartDisplayMode = "candles" | "area";

interface ChartPrefs {
  overlays: Record<OverlayKey, boolean>;
  chartType: ChartDisplayMode;
  logScale: boolean;
  compareSpy: boolean;
}

const DEFAULT_OVERLAYS: Record<OverlayKey, boolean> = {
  sma20: false,
  sma50: true,
  sma200: true,
  ema12: false,
  ema26: false,
  bollinger: false,
  srLevels: false,
  tradePlan: true,
  avgCost: true,
  events: true,
};

function loadChartPrefs(): ChartPrefs {
  try {
    const raw = window.localStorage.getItem(CHART_PREFS_KEY);
    if (!raw) {
      return {
        overlays: { ...DEFAULT_OVERLAYS },
        chartType: "candles",
        logScale: false,
        compareSpy: false,
      };
    }
    const parsed = JSON.parse(raw) as Partial<ChartPrefs>;
    return {
      overlays: { ...DEFAULT_OVERLAYS, ...(parsed.overlays ?? {}) },
      chartType: parsed.chartType === "area" ? "area" : "candles",
      logScale: Boolean(parsed.logScale),
      compareSpy: Boolean(parsed.compareSpy),
    };
  } catch {
    return {
      overlays: { ...DEFAULT_OVERLAYS },
      chartType: "candles",
      logScale: false,
      compareSpy: false,
    };
  }
}

interface CandleHudSnapshot {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  changePct: number | null;
  overlays: Record<string, number | null>;
}

interface SpyHudSnapshot {
  time: string;
  stock: number;
  spy: number;
}

const COMMON_LAYOUT = {
  background: { type: ColorType.Solid, color: "#0f172a" },
  textColor: "#94a3b8",
};

const COMMON_GRID = {
  vertLines: { color: "#1e293b" },
  horzLines: { color: "#1e293b" },
};

const COMMON_INTERACTION = {
  handleScale: {
    mouseWheel: false,
    axisPressedMouseMove: true,
    pinch: true,
  },
  handleScroll: {
    mouseWheel: false,
    pressedMouseMove: true,
    horzTouchDrag: true,
    vertTouchDrag: false,
  },
  crosshair: { mode: 0 },
};

const ET_DATE_FMT = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/New_York",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

const ET_HUD_FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

const ET_AXIS_DATE_FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  month: "short",
  day: "numeric",
});

const ET_AXIS_TIME_FMT = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York",
  hour: "numeric",
  minute: "2-digit",
  hour12: false,
});

function toEtDateKey(t: ChartTime): string {
  if (typeof t === "number") {
    return ET_DATE_FMT.format(new Date(t * 1000));
  }
  return String(t).slice(0, 10);
}

function formatHudTime(key: string): string {
  if (/^\d+$/.test(key)) {
    return `${ET_HUD_FMT.format(new Date(Number(key) * 1000))} ET`;
  }
  return key;
}

function compareChartTime(a: ChartTime, b: ChartTime): number {
  if (typeof a === "number" && typeof b === "number") {
    return a - b;
  }
  return String(a).localeCompare(String(b));
}

function formatChartTickET(t: Time, tickMarkType: TickMarkType): string | null {
  if (typeof t !== "number") return null;
  const d = new Date(t * 1000);
  if (tickMarkType <= 2) {
    return ET_AXIS_DATE_FMT.format(d);
  }
  return ET_AXIS_TIME_FMT.format(d);
}

function formatChartTimeET(t: Time): string {
  if (typeof t === "number") {
    return `${ET_HUD_FMT.format(new Date(t * 1000))} ET`;
  }
  return timeToKey(t) ?? "";
}

function snapToCandleTime(dateStr: string, candles: CandlePoint[]): ChartTime | null {
  if (!dateStr || candles.length === 0) return null;
  const first = toEtDateKey(candles[0].time);
  const last = toEtDateKey(candles[candles.length - 1].time);
  if (dateStr < first) return null;
  for (const c of candles) {
    if (toEtDateKey(c.time) >= dateStr) return c.time;
  }
  const diffMs =
    new Date(`${dateStr}T00:00:00`).getTime() - new Date(`${last}T00:00:00`).getTime();
  if (Number.isFinite(diffMs) && diffMs >= 0 && diffMs <= 7 * 86_400_000) {
    return candles[candles.length - 1].time;
  }
  return null;
}

function timeToKey(t: Time | undefined): string | null {
  if (t === undefined || t === null) return null;
  if (typeof t === "string") return t;
  if (typeof t === "number") return String(t);
  if (typeof t === "object" && "year" in t) {
    const m = String(t.month).padStart(2, "0");
    const d = String(t.day).padStart(2, "0");
    return `${t.year}-${m}-${d}`;
  }
  return String(t);
}

function buildWhitespaceAlignedLine(
  candles: CandlePoint[],
  pts: { time: ChartTime; value: number | null }[]
): Array<{ time: Time; value: number } | WhitespaceData<Time>> {
  const lookup = new Map<string, number>();
  for (const p of pts) {
    if (p.value !== null && p.value !== undefined) {
      lookup.set(String(p.time), p.value);
    }
  }
  return candles.map((c) => {
    const val = lookup.get(String(c.time));
    return val !== undefined ? { time: c.time as Time, value: val } : { time: c.time as Time };
  });
}

function buildWhitespaceAlignedMacd(
  candles: CandlePoint[],
  macdPts: ChartSeries["macd"]
): {
  hist: Array<{ time: Time; value: number; color: string } | WhitespaceData<Time>>;
  macd: Array<{ time: Time; value: number } | WhitespaceData<Time>>;
  signal: Array<{ time: Time; value: number } | WhitespaceData<Time>>;
} {
  const lookup = new Map<string, ChartSeries["macd"][number]>();
  for (const p of macdPts) {
    lookup.set(String(p.time), p);
  }
  const hist: Array<{ time: Time; value: number; color: string } | WhitespaceData<Time>> = [];
  const macd: Array<{ time: Time; value: number } | WhitespaceData<Time>> = [];
  const signal: Array<{ time: Time; value: number } | WhitespaceData<Time>> = [];
  for (const c of candles) {
    const pt = lookup.get(String(c.time));
    const t = c.time as Time;
    if (pt && pt.hist !== null && pt.hist !== undefined) {
      hist.push({
        time: t,
        value: pt.hist,
        color: pt.hist >= 0 ? "rgba(16, 185, 129, 0.55)" : "rgba(244, 63, 94, 0.55)",
      });
    } else {
      hist.push({ time: t });
    }
    if (pt && pt.macd !== null && pt.macd !== undefined) {
      macd.push({ time: t, value: pt.macd });
    } else {
      macd.push({ time: t });
    }
    if (pt && pt.signal !== null && pt.signal !== undefined) {
      signal.push({ time: t, value: pt.signal });
    } else {
      signal.push({ time: t });
    }
  }
  return { hist, macd, signal };
}

function alignRelativeVsSpy(
  stockCandles: CandlePoint[],
  spyCandles: CandlePoint[]
): {
  stockPct: { time: Time; value: number }[];
  spyPct: { time: Time; value: number }[];
  latestStockPct: number | null;
  latestSpyPct: number | null;
} {
  if (stockCandles.length === 0 || spyCandles.length === 0) {
    return { stockPct: [], spyPct: [], latestStockPct: null, latestSpyPct: null };
  }
  const pairs: Array<{ time: ChartTime; sClose: number; spyClose: number }> = [];
  let j = 0;
  for (const sc of stockCandles) {
    if (sc.close <= 0) continue;
    while (j + 1 < spyCandles.length && compareChartTime(spyCandles[j + 1].time, sc.time) <= 0) {
      j += 1;
    }
    const spyBar = spyCandles[j];
    if (!spyBar || compareChartTime(spyBar.time, sc.time) > 0 || spyBar.close <= 0) continue;
    pairs.push({ time: sc.time, sClose: sc.close, spyClose: spyBar.close });
  }
  if (pairs.length < 2) {
    return { stockPct: [], spyPct: [], latestStockPct: null, latestSpyPct: null };
  }
  const baseStock = pairs[0].sClose;
  const baseSpy = pairs[0].spyClose;
  const stockPct = pairs.map((p) => ({
    time: p.time as Time,
    value: ((p.sClose - baseStock) / baseStock) * 100,
  }));
  const spyPct = pairs.map((p) => ({
    time: p.time as Time,
    value: ((p.spyClose - baseSpy) / baseSpy) * 100,
  }));
  return {
    stockPct,
    spyPct,
    latestStockPct: stockPct[stockPct.length - 1]?.value ?? null,
    latestSpyPct: spyPct[spyPct.length - 1]?.value ?? null,
  };
}

export const CandlestickChart: React.FC<Props> = ({
  symbol,
  chart,
  period,
  onPeriodChange,
  loading = false,
  fairValuePrice,
  modelTargets,
  avgCostPrice,
  hasModelTargets = false,
  showModelTargets = false,
  onToggleModelTargets,
  prebuyItem,
  supportResistance,
  earningsHistory,
  dividendEvents,
  refreshVersion = 0,
  defaultShowSubCharts = true,
}) => {
  const pbEntry = prebuyItem?.target_entry ?? null;
  const pbStop = prebuyItem?.stop_loss ?? null;
  const pbTarget = prebuyItem?.price_target ?? null;
  const mtBear = modelTargets?.bear ?? null;
  const mtBase = modelTargets?.base ?? null;
  const mtBull = modelTargets?.bull ?? null;

  const stackRef = useRef<HTMLDivElement | null>(null);
  const mainRef = useRef<HTMLDivElement | null>(null);
  const rsiRef = useRef<HTMLDivElement | null>(null);
  const macdRef = useRef<HTMLDivElement | null>(null);

  const initialPrefs = useMemo(() => loadChartPrefs(), []);
  const [overlays, setOverlays] = useState<Record<OverlayKey, boolean>>(initialPrefs.overlays);
  const [chartType, setChartType] = useState<ChartDisplayMode>(initialPrefs.chartType);
  const [logScale, setLogScale] = useState<boolean>(initialPrefs.logScale);
  const [compareSpy, setCompareSpy] = useState<boolean>(initialPrefs.compareSpy);

  const [showSubCharts, setShowSubCharts] = useState(defaultShowSubCharts);
  useEffect(() => {
    setShowSubCharts(defaultShowSubCharts);
  }, [defaultShowSubCharts]);

  const [spyCandles, setSpyCandles] = useState<CandlePoint[] | null>(null);
  const [spyLoading, setSpyLoading] = useState(false);

  const [hoverCandleHud, setHoverCandleHud] = useState<CandleHudSnapshot | null>(null);
  const [hoverSpyHud, setHoverSpyHud] = useState<SpyHudSnapshot | null>(null);

  const isSpySelf = symbol?.toUpperCase() === "SPY";
  const hasCandles = chart.candles.length > 0;
  const isIntraday = hasCandles && typeof chart.candles[0].time === "number";
  const hasTradePlan = Boolean(
    prebuyItem && (prebuyItem.target_entry || prebuyItem.stop_loss || prebuyItem.price_target)
  );
  const hasAvgCost = avgCostPrice != null && avgCostPrice > 0;
  const hasEvents = Boolean(
    (earningsHistory && earningsHistory.length > 0) ||
      (dividendEvents && dividendEvents.length > 0)
  );

  // Persist user chart preferences across Overview <-> Technicals & ticker switches
  useEffect(() => {
    try {
      const existing = loadChartPrefs();
      const next: ChartPrefs = {
        overlays,
        chartType,
        logScale,
        compareSpy: isSpySelf ? existing.compareSpy : compareSpy,
      };
      window.localStorage.setItem(CHART_PREFS_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage failures in restricted modes
    }
  }, [overlays, chartType, logScale, compareSpy, isSpySelf]);

  useEffect(() => {
    if (isSpySelf && compareSpy) {
      setCompareSpy(false);
    }
  }, [isSpySelf, compareSpy]);

  const prevRefreshRef = useRef(refreshVersion);
  useEffect(() => {
    if (prevRefreshRef.current !== refreshVersion) {
      prevRefreshRef.current = refreshVersion;
      spyCandlesCache.clear();
    }
  }, [refreshVersion]);

  useEffect(() => {
    if (!compareSpy || isSpySelf) {
      setSpyLoading(false);
      return;
    }
    const pKey = period.toUpperCase();
    const cached = spyCandlesCache.get(pKey);
    if (cached && Date.now() - cached.ts < SPY_CACHE_TTL_MS) {
      setSpyCandles(cached.data);
      setSpyLoading(false);
      return;
    }
    let active = true;
    setSpyLoading(true);
    api
      .getMarketChart("SPY", pKey)
      .then((res) => {
        if (!active) return;
        const candles = res.chart?.candles ?? [];
        const now = Date.now();
        for (const [k, v] of spyCandlesCache.entries()) {
          if (now - v.ts >= SPY_CACHE_TTL_MS) {
            spyCandlesCache.delete(k);
          }
        }
        if (spyCandlesCache.size >= MAX_SPY_CACHE_ENTRIES && !spyCandlesCache.has(pKey)) {
          const oldestKey = spyCandlesCache.keys().next().value;
          if (oldestKey !== undefined) spyCandlesCache.delete(oldestKey);
        }
        spyCandlesCache.set(pKey, { ts: now, data: candles });
        setSpyCandles(candles);
      })
      .catch(() => {
        if (active) setSpyCandles([]);
      })
      .finally(() => {
        if (active) setSpyLoading(false);
      });
    return () => {
      active = false;
    };
  }, [compareSpy, isSpySelf, period, refreshVersion]);

  const spyAligned = useMemo(() => {
    if (!compareSpy || !spyCandles) {
      return { stockPct: [], spyPct: [], latestStockPct: null, latestSpyPct: null };
    }
    return alignRelativeVsSpy(chart.candles, spyCandles);
  }, [compareSpy, chart.candles, spyCandles]);

  // Persistent chart + series refs
  const mainChartRef = useRef<IChartApi | null>(null);
  const rsiChartRef = useRef<IChartApi | null>(null);
  const macdChartRef = useRef<IChartApi | null>(null);

  const mainPriceSeriesRef = useRef<ISeriesApi<"Candlestick"> | ISeriesApi<"Area"> | null>(null);
  const mainPriceSeriesKindRef = useRef<ChartDisplayMode | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);

  const spyStockSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const spyBenchSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);

  const overlaySeriesMapRef = useRef<Map<string, ISeriesApi<"Line">>>(new Map());
  const priceLinesRef = useRef<IPriceLine[]>([]);

  const rsiSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const macdHistSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const macdLineSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const macdSignalSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);

  // Lookup refs for rAF HUD + crosshair sync
  const candleByTimeRef = useRef<Map<string, CandleHudSnapshot>>(new Map());
  const rsiByTimeRef = useRef<Map<string, number>>(new Map());
  const macdByTimeRef = useRef<Map<string, number>>(new Map());
  const spyByTimeRef = useRef<Map<string, SpyHudSnapshot>>(new Map());

  const compareSpyActiveRef = useRef(false);
  const canSyncRangeRef = useRef(true);
  const syncingRangeRef = useRef(false);
  const syncingCrosshairRef = useRef(false);

  const hudRafRef = useRef<number | null>(null);
  const pendingHudTimeRef = useRef<string | null>(null);
  const lastAppliedHudTimeRef = useRef<string | null>(null);

  const lastWidthRef = useRef<number>(0);
  const resizeRafRef = useRef<number | null>(null);
  const lastFitKeyRef = useRef<string>("");
  const lastTimeFormatRef = useRef<"intraday" | "daily" | null>(null);
  const latestChartRef = useRef<ChartSeries>(chart);
  latestChartRef.current = chart;

  const candlesLengthRef = useRef<number>(chart.candles.length);
  candlesLengthRef.current = chart.candles.length;

  // Rebuild lookup maps whenever chart or spyAligned updates
  const latestCandleHud = useMemo<CandleHudSnapshot | null>(() => {
    const cMap = new Map<string, CandleHudSnapshot>();
    const ovByTime = new Map<string, Record<string, number | null>>();
    const ingestOverlay = (key: string, pts: { time: ChartTime; value: number | null }[]) => {
      for (const pt of pts) {
        if (pt.value === null || pt.value === undefined) continue;
        const tk = String(pt.time);
        let rec = ovByTime.get(tk);
        if (!rec) {
          rec = {};
          ovByTime.set(tk, rec);
        }
        rec[key] = pt.value;
      }
    };
    ingestOverlay("sma20", chart.sma_20);
    ingestOverlay("sma50", chart.sma_50);
    ingestOverlay("sma200", chart.sma_200);
    ingestOverlay("ema12", chart.ema_12);
    ingestOverlay("ema26", chart.ema_26);

    let lastSnap: CandleHudSnapshot | null = null;
    for (let i = 0; i < chart.candles.length; i++) {
      const c = chart.candles[i];
      const tk = String(c.time);
      const prevClose = i > 0 ? chart.candles[i - 1].close : c.open;
      const denom = prevClose > 0 ? prevClose : c.open;
      const changePct = denom > 0 ? ((c.close - denom) / denom) * 100 : null;
      const snap: CandleHudSnapshot = {
        time: tk,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: c.volume,
        changePct,
        overlays: ovByTime.get(tk) ?? {},
      };
      cMap.set(tk, snap);
      lastSnap = snap;
    }
    candleByTimeRef.current = cMap;

    const rMap = new Map<string, number>();
    for (const r of chart.rsi_14) {
      if (r.value !== null && r.value !== undefined) rMap.set(String(r.time), r.value);
    }
    rsiByTimeRef.current = rMap;

    const mMap = new Map<string, number>();
    for (const m of chart.macd) {
      if (m.macd !== null && m.macd !== undefined) mMap.set(String(m.time), m.macd);
    }
    macdByTimeRef.current = mMap;

    return lastSnap;
  }, [chart]);

  const latestSpyHud = useMemo<SpyHudSnapshot | null>(() => {
    const sMap = new Map<string, SpyHudSnapshot>();
    let last: SpyHudSnapshot | null = null;
    for (let i = 0; i < spyAligned.stockPct.length; i++) {
      const sp = spyAligned.stockPct[i];
      const bp = spyAligned.spyPct[i];
      const key = timeToKey(sp?.time);
      if (!key || !sp || !bp) continue;
      const snap = { time: key, stock: sp.value, spy: bp.value };
      sMap.set(key, snap);
      last = snap;
    }
    spyByTimeRef.current = sMap;
    return last;
  }, [spyAligned]);

  const scheduleHudUpdate = useCallback((timeKey: string | null) => {
    pendingHudTimeRef.current = timeKey;
    if (hudRafRef.current !== null) return;
    hudRafRef.current = window.requestAnimationFrame(() => {
      hudRafRef.current = null;
      const nextKey = pendingHudTimeRef.current;
      if (nextKey === lastAppliedHudTimeRef.current) return;
      lastAppliedHudTimeRef.current = nextKey;

      if (!nextKey) {
        setHoverCandleHud(null);
        setHoverSpyHud(null);
        return;
      }
      if (compareSpyActiveRef.current) {
        setHoverSpyHud(spyByTimeRef.current.get(nextKey) ?? null);
      } else {
        setHoverCandleHud(candleByTimeRef.current.get(nextKey) ?? null);
      }
    });
  }, []);

  const syncCrosshairsFrom = useCallback(
    (source: "main" | "rsi" | "macd", param: MouseEventParams<Time>) => {
      const timeKey = timeToKey(param.time);
      scheduleHudUpdate(timeKey);

      if (syncingCrosshairRef.current) return;
      syncingCrosshairRef.current = true;
      try {
        const t = param.time;
        const mainChart = mainChartRef.current;
        const rsiChart = rsiChartRef.current;
        const macdChart = macdChartRef.current;

        if (!t || !timeKey) {
          if (source !== "main") mainChart?.clearCrosshairPosition();
          if (source !== "rsi") rsiChart?.clearCrosshairPosition();
          if (source !== "macd") macdChart?.clearCrosshairPosition();
          return;
        }

        if (source !== "main" && mainChart) {
          if (compareSpyActiveRef.current) {
            const spySnap = spyByTimeRef.current.get(timeKey);
            if (spySnap && spyStockSeriesRef.current) {
              mainChart.setCrosshairPosition(spySnap.stock, t, spyStockSeriesRef.current);
            } else {
              mainChart.clearCrosshairPosition();
            }
          } else {
            const cSnap = candleByTimeRef.current.get(timeKey);
            if (cSnap && mainPriceSeriesRef.current) {
              mainChart.setCrosshairPosition(cSnap.close, t, mainPriceSeriesRef.current);
            } else {
              mainChart.clearCrosshairPosition();
            }
          }
        }

        if (source !== "rsi" && rsiChart && rsiSeriesRef.current) {
          const rVal = rsiByTimeRef.current.get(timeKey);
          if (rVal !== undefined) {
            rsiChart.setCrosshairPosition(rVal, t, rsiSeriesRef.current);
          } else {
            rsiChart.clearCrosshairPosition();
          }
        }

        if (source !== "macd" && macdChart && macdLineSeriesRef.current) {
          const mVal = macdByTimeRef.current.get(timeKey);
          if (mVal !== undefined) {
            macdChart.setCrosshairPosition(mVal, t, macdLineSeriesRef.current);
          } else {
            macdChart.clearCrosshairPosition();
          }
        }
      } catch {
        // Ignore transient crosshair sync issues while bars settle
      } finally {
        syncingCrosshairRef.current = false;
      }
    },
    [scheduleHudUpdate]
  );

  const syncVisibleRangeFrom = useCallback((source: "main" | "rsi" | "macd", range: LogicalRange | null) => {
    if (!range || syncingRangeRef.current || !canSyncRangeRef.current) return;
    syncingRangeRef.current = true;
    try {
      if (source !== "main") mainChartRef.current?.timeScale().setVisibleLogicalRange(range);
      if (source !== "rsi") rsiChartRef.current?.timeScale().setVisibleLogicalRange(range);
      if (source !== "macd") macdChartRef.current?.timeScale().setVisibleLogicalRange(range);
    } catch {
      // Ignore transient range sync issues
    } finally {
      syncingRangeRef.current = false;
    }
  }, []);

  const populateSubCharts = useCallback((c: ChartSeries) => {
    if (rsiSeriesRef.current) {
      rsiSeriesRef.current.setData(buildWhitespaceAlignedLine(c.candles, c.rsi_14));
    }
    if (macdHistSeriesRef.current && macdLineSeriesRef.current && macdSignalSeriesRef.current) {
      const m = buildWhitespaceAlignedMacd(c.candles, c.macd);
      macdHistSeriesRef.current.setData(m.hist);
      macdLineSeriesRef.current.setData(m.macd);
      macdSignalSeriesRef.current.setData(m.signal);
    }
  }, []);

  // Effect A: Main chart lifecycle + rAF ResizeObserver + Ctrl+Wheel zoom
  useEffect(() => {
    if (!hasCandles || !mainRef.current) return;

    const initialWidth = Math.max(mainRef.current.clientWidth || 0, 300);
    lastWidthRef.current = initialWidth;

    const mainChart = createChart(mainRef.current, {
      layout: COMMON_LAYOUT,
      grid: COMMON_GRID,
      width: initialWidth,
      height: 360,
      rightPriceScale: { borderColor: "#1f2937" },
      timeScale: { borderColor: "#1f2937", timeVisible: true },
      ...COMMON_INTERACTION,
    });
    mainChartRef.current = mainChart;

    const onRangeChange = (range: LogicalRange | null) => {
      syncVisibleRangeFrom("main", range);
    };
    const onCrosshairMove = (param: MouseEventParams<Time>) => {
      syncCrosshairsFrom("main", param);
    };
    mainChart.timeScale().subscribeVisibleLogicalRangeChange(onRangeChange);
    mainChart.subscribeCrosshairMove(onCrosshairMove);

    const observer = new ResizeObserver(() => {
      if (resizeRafRef.current !== null) return;
      resizeRafRef.current = window.requestAnimationFrame(() => {
        resizeRafRef.current = null;
        if (!mainRef.current) return;
        const w = mainRef.current.clientWidth;
        if (w <= 0 || w === lastWidthRef.current) return;
        lastWidthRef.current = w;
        mainChartRef.current?.applyOptions({ width: w });
        if (rsiChartRef.current && rsiRef.current) {
          rsiChartRef.current.applyOptions({ width: rsiRef.current.clientWidth || w });
        }
        if (macdChartRef.current && macdRef.current) {
          macdChartRef.current.applyOptions({ width: macdRef.current.clientWidth || w });
        }
      });
    });
    observer.observe(mainRef.current);

    const stackEl = stackRef.current;
    const onWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const mc = mainChartRef.current;
      const mEl = mainRef.current;
      if (!mc || !mEl) return;
      const range = mc.timeScale().getVisibleLogicalRange();
      if (!range) return;
      e.preventDefault();
      const span = range.to - range.from;
      const factor = e.deltaY > 0 ? 1.18 : 0.85;
      const minBars = 10;
      const maxBars = Math.max(candlesLengthRef.current * 1.15, 20);
      const nextSpan = Math.min(maxBars, Math.max(minBars, span * factor));
      const rect = mEl.getBoundingClientRect();
      const ratio = rect.width > 0 ? Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)) : 0.5;
      const anchor = range.from + span * ratio;
      mc.timeScale().setVisibleLogicalRange({
        from: anchor - nextSpan * ratio,
        to: anchor + nextSpan * (1 - ratio),
      });
    };
    stackEl?.addEventListener("wheel", onWheel, { passive: false });

    return () => {
      stackEl?.removeEventListener("wheel", onWheel);
      observer.disconnect();
      if (resizeRafRef.current !== null) {
        window.cancelAnimationFrame(resizeRafRef.current);
        resizeRafRef.current = null;
      }
      if (hudRafRef.current !== null) {
        window.cancelAnimationFrame(hudRafRef.current);
        hudRafRef.current = null;
      }
      mainChart.timeScale().unsubscribeVisibleLogicalRangeChange(onRangeChange);
      mainChart.unsubscribeCrosshairMove(onCrosshairMove);
      mainChart.remove();

      mainChartRef.current = null;
      mainPriceSeriesRef.current = null;
      mainPriceSeriesKindRef.current = null;
      volumeSeriesRef.current = null;
      spyStockSeriesRef.current = null;
      spyBenchSeriesRef.current = null;
      overlaySeriesMapRef.current.clear();
      priceLinesRef.current = [];
      lastFitKeyRef.current = "";
      lastTimeFormatRef.current = null;
    };
  }, [hasCandles, syncCrosshairsFrom, syncVisibleRangeFrom]);

  // Effect B: RSI + MACD sub-chart lifecycle
  useEffect(() => {
    if (!hasCandles || !showSubCharts) return;

    const currentChart = latestChartRef.current;
    const widthFallback = lastWidthRef.current || mainRef.current?.clientWidth || 600;

    let rsiChart: IChartApi | null = null;
    let onRsiRange: ((r: LogicalRange | null) => void) | null = null;
    let onRsiCross: ((p: MouseEventParams<Time>) => void) | null = null;

    if (rsiRef.current && currentChart.rsi_14.length > 0) {
      rsiChart = createChart(rsiRef.current, {
        layout: COMMON_LAYOUT,
        grid: COMMON_GRID,
        width: Math.max(rsiRef.current.clientWidth || widthFallback, 300),
        height: 120,
        rightPriceScale: { borderColor: "#1f2937" },
        timeScale: { borderColor: "#1f2937", visible: false },
        ...COMMON_INTERACTION,
      });
      const rsiSeries = rsiChart.addLineSeries({
        color: "#22d3ee",
        lineWidth: 2,
        title: "RSI (14)",
        priceLineVisible: false,
      });
      rsiSeries.createPriceLine({
        price: 70,
        color: "#f43f5e",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "70",
      });
      rsiSeries.createPriceLine({
        price: 30,
        color: "#10b981",
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "30",
      });
      rsiChartRef.current = rsiChart;
      rsiSeriesRef.current = rsiSeries;

      onRsiRange = (r) => syncVisibleRangeFrom("rsi", r);
      onRsiCross = (p) => syncCrosshairsFrom("rsi", p);
      rsiChart.timeScale().subscribeVisibleLogicalRangeChange(onRsiRange);
      rsiChart.subscribeCrosshairMove(onRsiCross);
    }

    let macdChart: IChartApi | null = null;
    let onMacdRange: ((r: LogicalRange | null) => void) | null = null;
    let onMacdCross: ((p: MouseEventParams<Time>) => void) | null = null;

    if (macdRef.current && currentChart.macd.length > 0) {
      macdChart = createChart(macdRef.current, {
        layout: COMMON_LAYOUT,
        grid: COMMON_GRID,
        width: Math.max(macdRef.current.clientWidth || widthFallback, 300),
        height: 125,
        rightPriceScale: { borderColor: "#1f2937" },
        timeScale: { borderColor: "#1f2937" },
        ...COMMON_INTERACTION,
      });
      const histSeries = macdChart.addHistogramSeries({ priceLineVisible: false });
      const macdLine = macdChart.addLineSeries({
        color: "#38bdf8",
        lineWidth: 1,
        title: "MACD",
        priceLineVisible: false,
      });
      const signalLine = macdChart.addLineSeries({
        color: "#f59e0b",
        lineWidth: 1,
        title: "Signal",
        priceLineVisible: false,
      });
      macdChartRef.current = macdChart;
      macdHistSeriesRef.current = histSeries;
      macdLineSeriesRef.current = macdLine;
      macdSignalSeriesRef.current = signalLine;

      onMacdRange = (r) => syncVisibleRangeFrom("macd", r);
      onMacdCross = (p) => syncCrosshairsFrom("macd", p);
      macdChart.timeScale().subscribeVisibleLogicalRangeChange(onMacdRange);
      macdChart.subscribeCrosshairMove(onMacdCross);
    }

    populateSubCharts(currentChart);

    const activeRange = canSyncRangeRef.current
      ? mainChartRef.current?.timeScale().getVisibleLogicalRange() ?? null
      : null;
    if (activeRange) {
      syncingRangeRef.current = true;
      try {
        rsiChart?.timeScale().setVisibleLogicalRange(activeRange);
        macdChart?.timeScale().setVisibleLogicalRange(activeRange);
      } catch {
        // Ignore initial sync edge
      } finally {
        syncingRangeRef.current = false;
      }
    } else {
      rsiChart?.timeScale().fitContent();
      macdChart?.timeScale().fitContent();
    }

    return () => {
      if (rsiChart) {
        if (onRsiRange) rsiChart.timeScale().unsubscribeVisibleLogicalRangeChange(onRsiRange);
        if (onRsiCross) rsiChart.unsubscribeCrosshairMove(onRsiCross);
        rsiChart.remove();
      }
      if (macdChart) {
        if (onMacdRange) macdChart.timeScale().unsubscribeVisibleLogicalRangeChange(onMacdRange);
        if (onMacdCross) macdChart.unsubscribeCrosshairMove(onMacdCross);
        macdChart.remove();
      }
      rsiChartRef.current = null;
      rsiSeriesRef.current = null;
      macdChartRef.current = null;
      macdHistSeriesRef.current = null;
      macdLineSeriesRef.current = null;
      macdSignalSeriesRef.current = null;
    };
  }, [hasCandles, showSubCharts, populateSubCharts, syncCrosshairsFrom, syncVisibleRangeFrom]);

  // Effect C: Main price series, volume, SPY comparison, and sub-chart data updates
  useEffect(() => {
    const mainChart = mainChartRef.current;
    if (!mainChart || chart.candles.length === 0) return;

    const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
    compareSpyActiveRef.current = useSpyMode;
    canSyncRangeRef.current = !useSpyMode || spyAligned.stockPct.length === chart.candles.length;
    lastAppliedHudTimeRef.current = null;
    setHoverCandleHud(null);
    setHoverSpyHud(null);

    const removeNormalSeries = () => {
      for (const line of priceLinesRef.current) {
        try {
          mainPriceSeriesRef.current?.removePriceLine(line);
        } catch {
          // Ignore already removed price lines
        }
      }
      priceLinesRef.current = [];
      if (mainPriceSeriesRef.current) {
        try {
          mainChart.removeSeries(mainPriceSeriesRef.current);
        } catch {
          // Ignore
        }
        mainPriceSeriesRef.current = null;
        mainPriceSeriesKindRef.current = null;
      }
      if (volumeSeriesRef.current) {
        try {
          mainChart.removeSeries(volumeSeriesRef.current);
        } catch {
          // Ignore
        }
        volumeSeriesRef.current = null;
      }
      for (const ovSeries of overlaySeriesMapRef.current.values()) {
        try {
          mainChart.removeSeries(ovSeries);
        } catch {
          // Ignore
        }
      }
      overlaySeriesMapRef.current.clear();
    };

    const removeSpySeries = () => {
      if (spyStockSeriesRef.current) {
        try {
          mainChart.removeSeries(spyStockSeriesRef.current);
        } catch {
          // Ignore
        }
        spyStockSeriesRef.current = null;
      }
      if (spyBenchSeriesRef.current) {
        try {
          mainChart.removeSeries(spyBenchSeriesRef.current);
        } catch {
          // Ignore
        }
        spyBenchSeriesRef.current = null;
      }
    };

    const nextTimeFormat: "intraday" | "daily" = isIntraday ? "intraday" : "daily";
    if (lastTimeFormatRef.current !== nextTimeFormat) {
      if (lastTimeFormatRef.current !== null) {
        removeNormalSeries();
        removeSpySeries();
        rsiSeriesRef.current?.setData([]);
        macdHistSeriesRef.current?.setData([]);
        macdLineSeriesRef.current?.setData([]);
        macdSignalSeriesRef.current?.setData([]);
      }
      const nextTimeScaleOpts = {
        borderColor: "#1f2937",
        timeVisible: isIntraday,
        secondsVisible: false,
        tickMarkFormatter: isIntraday ? formatChartTickET : undefined,
      };
      const nextLocOpts = {
        timeFormatter: isIntraday ? formatChartTimeET : undefined,
      };
      mainChart.applyOptions({ timeScale: nextTimeScaleOpts, localization: nextLocOpts });
      rsiChartRef.current?.applyOptions({
        timeScale: { borderColor: "#1f2937", visible: false, timeVisible: isIntraday },
        localization: nextLocOpts,
      });
      macdChartRef.current?.applyOptions({
        timeScale: nextTimeScaleOpts,
        localization: nextLocOpts,
      });
      lastTimeFormatRef.current = nextTimeFormat;
    }

    if (useSpyMode) {
      removeNormalSeries();
      const pctFormat = {
        type: "custom" as const,
        formatter: (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`,
      };
      if (!spyStockSeriesRef.current) {
        const stockPctSeries = mainChart.addLineSeries({
          color: "#22d3ee",
          lineWidth: 2,
          priceFormat: pctFormat,
          priceLineVisible: false,
          lastValueVisible: true,
          title: symbol || "Stock",
        });
        stockPctSeries.createPriceLine({
          price: 0,
          color: "rgba(148, 163, 184, 0.45)",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: false,
          title: "0%",
        });
        spyStockSeriesRef.current = stockPctSeries;
      } else {
        spyStockSeriesRef.current.applyOptions({ title: symbol || "Stock" });
      }
      spyStockSeriesRef.current.setData(spyAligned.stockPct);

      if (!spyBenchSeriesRef.current) {
        spyBenchSeriesRef.current = mainChart.addLineSeries({
          color: "#f59e0b",
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          priceFormat: pctFormat,
          priceLineVisible: false,
          lastValueVisible: true,
          title: "SPY",
        });
      }
      spyBenchSeriesRef.current.setData(spyAligned.spyPct);
    } else {
      removeSpySeries();

      if (mainPriceSeriesRef.current && mainPriceSeriesKindRef.current !== chartType) {
        for (const line of priceLinesRef.current) {
          try {
            mainPriceSeriesRef.current.removePriceLine(line);
          } catch {
            // Ignore
          }
        }
        priceLinesRef.current = [];
        try {
          mainChart.removeSeries(mainPriceSeriesRef.current);
        } catch {
          // Ignore
        }
        mainPriceSeriesRef.current = null;
        mainPriceSeriesKindRef.current = null;
      }

      if (!mainPriceSeriesRef.current) {
        if (chartType === "area") {
          mainPriceSeriesRef.current = mainChart.addAreaSeries({
            lineColor: "#22d3ee",
            topColor: "rgba(34, 211, 238, 0.28)",
            bottomColor: "rgba(34, 211, 238, 0.02)",
            lineWidth: 2,
          });
        } else {
          mainPriceSeriesRef.current = mainChart.addCandlestickSeries({
            upColor: "#10b981",
            downColor: "#f43f5e",
            borderVisible: false,
            wickUpColor: "#10b981",
            wickDownColor: "#f43f5e",
          });
        }
        mainPriceSeriesKindRef.current = chartType;
      }

      if (chartType === "area") {
        (mainPriceSeriesRef.current as ISeriesApi<"Area">).setData(
          chart.candles.map((c) => ({
            time: c.time as Time,
            value: c.close,
          }))
        );
      } else {
        (mainPriceSeriesRef.current as ISeriesApi<"Candlestick">).setData(
          chart.candles.map((c) => ({
            time: c.time as Time,
            open: c.open,
            high: c.high,
            low: c.low,
            close: c.close,
          }))
        );
      }

      if (!volumeSeriesRef.current) {
        volumeSeriesRef.current = mainChart.addHistogramSeries({
          priceFormat: { type: "volume" },
          priceScaleId: "volume",
        });
        mainChart.priceScale("volume").applyOptions({
          scaleMargins: { top: 0.82, bottom: 0 },
        });
      }
      volumeSeriesRef.current.setData(
        chart.candles.map((c) => ({
          time: c.time as Time,
          value: c.volume,
          color: c.close >= c.open ? "rgba(16, 185, 129, 0.28)" : "rgba(244, 63, 94, 0.28)",
        }))
      );
    }

    populateSubCharts(chart);

    const fitKey = `${symbol ?? ""}|${period}|${useSpyMode ? "spy" : "std"}|${chart.candles[0]?.time ?? ""}|${chart.candles.length}`;
    if (lastFitKeyRef.current !== fitKey) {
      lastFitKeyRef.current = fitKey;
      mainChart.timeScale().fitContent();
      const fitted = mainChart.timeScale().getVisibleLogicalRange();
      if (fitted && canSyncRangeRef.current) {
        syncingRangeRef.current = true;
        try {
          rsiChartRef.current?.timeScale().setVisibleLogicalRange(fitted);
          macdChartRef.current?.timeScale().setVisibleLogicalRange(fitted);
        } catch {
          // Ignore
        } finally {
          syncingRangeRef.current = false;
        }
      } else {
        rsiChartRef.current?.timeScale().fitContent();
        macdChartRef.current?.timeScale().fitContent();
      }
    }
  }, [chart, compareSpy, spyAligned, chartType, symbol, period, populateSubCharts]);

  // Effect D: Log / Linear price scale mode
  useEffect(() => {
    const mainChart = mainChartRef.current;
    if (!mainChart || !hasCandles) return;
    const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
    mainChart.priceScale("right").applyOptions({
      mode: !useSpyMode && logScale ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
    });
  }, [logScale, compareSpy, spyAligned.stockPct.length, hasCandles]);

  // Effect E: Incremental SMA / EMA / Bollinger overlay lines
  useEffect(() => {
    const mainChart = mainChartRef.current;
    if (!mainChart || !hasCandles) return;

    const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
    const activeDefs: Array<{
      key: string;
      pts: { time: ChartTime; value: number | null }[];
      color: string;
      dashed?: boolean;
    }> = [];

    if (!useSpyMode) {
      if (overlays.sma20) activeDefs.push({ key: "sma20", pts: chart.sma_20, color: "#38bdf8" });
      if (overlays.sma50) activeDefs.push({ key: "sma50", pts: chart.sma_50, color: "#f59e0b" });
      if (overlays.sma200) activeDefs.push({ key: "sma200", pts: chart.sma_200, color: "#c084fc" });
      if (overlays.ema12) activeDefs.push({ key: "ema12", pts: chart.ema_12, color: "#2dd4bf" });
      if (overlays.ema26) activeDefs.push({ key: "ema26", pts: chart.ema_26, color: "#fb7185" });
      if (overlays.bollinger) {
        if (chart.bb_upper) {
          activeDefs.push({
            key: "bb_upper",
            pts: chart.bb_upper,
            color: "rgba(148, 163, 184, 0.7)",
            dashed: true,
          });
        }
        if (chart.bb_lower) {
          activeDefs.push({
            key: "bb_lower",
            pts: chart.bb_lower,
            color: "rgba(148, 163, 184, 0.7)",
            dashed: true,
          });
        }
      }
    }

    const wantedKeys = new Set(activeDefs.map((d) => d.key));
    for (const [k, sApi] of overlaySeriesMapRef.current.entries()) {
      if (!wantedKeys.has(k)) {
        try {
          mainChart.removeSeries(sApi);
        } catch {
          // Ignore
        }
        overlaySeriesMapRef.current.delete(k);
      }
    }

    for (const def of activeDefs) {
      const valid = def.pts
        .filter((p) => p.value !== null && p.value !== undefined)
        .map((p) => ({ time: p.time as Time, value: p.value as number }));
      if (valid.length === 0) {
        const existing = overlaySeriesMapRef.current.get(def.key);
        if (existing) {
          try {
            mainChart.removeSeries(existing);
          } catch {
            // Ignore
          }
          overlaySeriesMapRef.current.delete(def.key);
        }
        continue;
      }
      let line = overlaySeriesMapRef.current.get(def.key);
      if (!line) {
        line = mainChart.addLineSeries({
          color: def.color,
          lineWidth: 1,
          lineStyle: def.dashed ? LineStyle.Dashed : LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        overlaySeriesMapRef.current.set(def.key, line);
      }
      line.setData(valid);
    }
  }, [
    chart,
    overlays.sma20,
    overlays.sma50,
    overlays.sma200,
    overlays.ema12,
    overlays.ema26,
    overlays.bollinger,
    compareSpy,
    spyAligned.stockPct.length,
    chartType,
    hasCandles,
    isIntraday,
  ]);

  // Effect F: Incremental price lines (S/R, Trade Plan, Avg Cost, Fair Value, Model Bear/Base/Bull)
  useEffect(() => {
    const priceSeries = mainPriceSeriesRef.current;
    if (!hasCandles || !priceSeries) return;

    for (const line of priceLinesRef.current) {
      try {
        priceSeries.removePriceLine(line);
      } catch {
        // Ignore
      }
    }
    priceLinesRef.current = [];

    const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
    if (useSpyMode) return;

    const addLine = (opts: Parameters<typeof priceSeries.createPriceLine>[0]) => {
      priceLinesRef.current.push(priceSeries.createPriceLine(opts));
    };

    if (overlays.srLevels && supportResistance) {
      for (const lvl of supportResistance) {
        if (lvl.type === "Resistance" || lvl.type === "Support") {
          const isMajor = lvl.strength === "Major";
          const prefix = lvl.type === "Resistance" ? "R" : "S";
          const metaParts: string[] = [];
          if ((lvl.touches ?? 1) >= 2) metaParts.push(`${lvl.touches}x`);
          const firstConf = lvl.confluence?.[0];
          if (firstConf) {
            metaParts.push(firstConf.replace("SMA ", "").replace("S/R Flip", "Flip"));
          }
          const label = metaParts.length > 0 ? `${prefix} (${metaParts.join(" · ")})` : prefix;
          addLine({
            price: lvl.level,
            color:
              lvl.type === "Resistance"
                ? isMajor
                  ? "rgba(244, 63, 94, 0.85)"
                  : "rgba(244, 63, 94, 0.55)"
                : isMajor
                ? "rgba(16, 185, 129, 0.85)"
                : "rgba(16, 185, 129, 0.55)",
            lineWidth: isMajor ? 2 : 1,
            lineStyle: isMajor ? LineStyle.Dashed : LineStyle.Dotted,
            axisLabelVisible: true,
            title: label,
          });
        }
      }
    }

    if (overlays.tradePlan && (pbEntry || pbStop || pbTarget)) {
      if (pbEntry && pbEntry > 0) {
        addLine({
          price: pbEntry,
          color: "#22d3ee",
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "Entry",
        });
      }
      if (pbStop && pbStop > 0) {
        addLine({
          price: pbStop,
          color: "#f43f5e",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Stop",
        });
      }
      if (pbTarget && pbTarget > 0) {
        addLine({
          price: pbTarget,
          color: "#10b981",
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "Target",
        });
      }
    }

    if (overlays.avgCost && avgCostPrice && avgCostPrice > 0) {
      addLine({
        price: avgCostPrice,
        color: "#fbbf24",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Avg Cost",
      });
    }

    if (fairValuePrice && fairValuePrice > 0) {
      addLine({
        price: fairValuePrice,
        color: "#10b981",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Fair Value",
      });
    }

    if (mtBear && mtBear > 0) {
      addLine({
        price: mtBear,
        color: "#f43f5e",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: "Model Bear",
      });
    }
    if (mtBase && mtBase > 0) {
      addLine({
        price: mtBase,
        color: "#818cf8",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: "Model Base",
      });
    }
    if (mtBull && mtBull > 0) {
      addLine({
        price: mtBull,
        color: "#38bdf8",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: true,
        title: "Model Bull",
      });
    }
  }, [
    overlays.srLevels,
    overlays.tradePlan,
    overlays.avgCost,
    fairValuePrice,
    mtBear,
    mtBase,
    mtBull,
    pbEntry,
    pbStop,
    pbTarget,
    avgCostPrice,
    supportResistance,
    compareSpy,
    spyAligned.stockPct.length,
    chartType,
    hasCandles,
    isIntraday,
    chart.candles,
  ]);

  // Effect G: Incremental Earnings (E) & Dividend (D) markers
  useEffect(() => {
    const priceSeries = mainPriceSeriesRef.current;
    if (!hasCandles || !priceSeries) return;

    const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
    if (useSpyMode || !overlays.events || !hasEvents) {
      priceSeries.setMarkers([]);
      return;
    }

    const markerBySlot = new Map<string, SeriesMarker<Time>>();
    for (const q of earningsHistory ?? []) {
      const snapped = snapToCandleTime(q.quarter, chart.candles);
      if (!snapped) continue;
      const beat =
        q.surprise_pct != null
          ? q.surprise_pct >= 0
          : q.eps_actual != null && q.eps_estimate != null
          ? q.eps_actual >= q.eps_estimate
          : true;
      const pctLabel =
        q.surprise_pct != null ? `${beat ? "+" : ""}${(q.surprise_pct * 100).toFixed(0)}%` : "";
      markerBySlot.set(`${snapped}|aboveBar`, {
        time: snapped as Time,
        position: "aboveBar",
        shape: "circle",
        color: beat ? "#10b981" : "#f43f5e",
        text: pctLabel ? `E ${pctLabel}` : "E",
      });
    }
    for (const d of dividendEvents ?? []) {
      const snapped = snapToCandleTime(d.date, chart.candles);
      if (!snapped) continue;
      markerBySlot.set(`${snapped}|belowBar`, {
        time: snapped as Time,
        position: "belowBar",
        shape: "square",
        color: "#38bdf8",
        text: `D $${d.amount.toFixed(2)}`,
      });
    }
    const sortedMarkers = Array.from(markerBySlot.values()).sort((a, b) =>
      compareChartTime(a.time as ChartTime, b.time as ChartTime)
    );
    priceSeries.setMarkers(sortedMarkers);
  }, [
    overlays.events,
    hasEvents,
    earningsHistory,
    dividendEvents,
    chart.candles,
    compareSpy,
    spyAligned.stockPct.length,
    chartType,
    hasCandles,
    isIntraday,
  ]);

  const toggleOverlay = (key: OverlayKey) => {
    setOverlays((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleZoomStep = (factor: number) => {
    const mc = mainChartRef.current;
    if (!mc) return;
    const range = mc.timeScale().getVisibleLogicalRange();
    if (!range) return;
    const span = range.to - range.from;
    const minBars = 10;
    const maxBars = Math.max(chart.candles.length * 1.15, 20);
    const nextSpan = Math.min(maxBars, Math.max(minBars, span * factor));
    const rightAnchor = range.to;
    mc.timeScale().setVisibleLogicalRange({
      from: rightAnchor - nextSpan,
      to: rightAnchor,
    });
  };

  const handleResetZoom = () => {
    const mc = mainChartRef.current;
    if (!mc) return;
    mc.timeScale().fitContent();
    const fitted = mc.timeScale().getVisibleLogicalRange();
    if (fitted && canSyncRangeRef.current) {
      syncingRangeRef.current = true;
      try {
        rsiChartRef.current?.timeScale().setVisibleLogicalRange(fitted);
        macdChartRef.current?.timeScale().setVisibleLogicalRange(fitted);
      } catch {
        // Ignore
      } finally {
        syncingRangeRef.current = false;
      }
    }
  };

  const useSpyMode = compareSpy && spyAligned.stockPct.length >= 2;
  const activeCandleHud = hoverCandleHud ?? latestCandleHud;
  const activeSpyHud = hoverSpyHud ?? latestSpyHud;

  const centerBadges = useSpyMode
    ? []
    : [
        { key: "sma50" as OverlayKey, label: "SMA 50", dotCls: "bg-amber-400", textCls: "text-amber-300" },
        { key: "sma200" as OverlayKey, label: "SMA 200", dotCls: "bg-purple-400", textCls: "text-purple-300" },
        { key: "sma20" as OverlayKey, label: "SMA 20", dotCls: "bg-sky-400", textCls: "text-sky-300" },
        { key: "ema12" as OverlayKey, label: "EMA 12", dotCls: "bg-teal-400", textCls: "text-teal-300" },
        { key: "ema26" as OverlayKey, label: "EMA 26", dotCls: "bg-rose-400", textCls: "text-rose-300" },
      ].filter(
        (b) =>
          overlays[b.key] &&
          activeCandleHud?.overlays[b.key] !== null &&
          activeCandleHud?.overlays[b.key] !== undefined
      );

  const activeAlpha =
    activeSpyHud !== null ? activeSpyHud.stock - activeSpyHud.spy : null;

  return (
    <div className="relative isolate bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {PERIODS.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => onPeriodChange(p)}
              className={`px-2.5 py-1 rounded-md text-xs font-semibold transition ${
                period === p
                  ? "bg-cyan-500 text-slate-950"
                  : "bg-slate-800 text-slate-300 hover:bg-slate-700"
              }`}
            >
              {p === "ALL" ? "All" : p}
            </button>
          ))}

          {!useSpyMode && (
            <div className="inline-flex items-center rounded-md border border-slate-800 bg-slate-950 p-0.5 ml-1">
              <button
                type="button"
                onClick={() => setChartType("candles")}
                className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                  chartType === "candles"
                    ? "bg-slate-800 text-cyan-300"
                    : "text-slate-500 hover:text-slate-300"
                }`}
              >
                Candles
              </button>
              <button
                type="button"
                onClick={() => setChartType("area")}
                className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                  chartType === "area"
                    ? "bg-slate-800 text-cyan-300"
                    : "text-slate-500 hover:text-slate-300"
                }`}
              >
                Area
              </button>
            </div>
          )}

          {!useSpyMode && (
            <button
              type="button"
              onClick={() => setLogScale((v) => !v)}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                logScale
                  ? "bg-cyan-500/15 border-cyan-500/45 text-cyan-300"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
              title="Toggle Logarithmic / Linear price scale"
            >
              {logScale ? "Log" : "Lin"}
            </button>
          )}

          <div
            className="inline-flex items-center rounded-md border border-slate-800 bg-slate-900 overflow-hidden"
            title="Ctrl + Scroll over chart to zoom"
          >
            <button
              type="button"
              onClick={() => handleZoomStep(0.75)}
              className="px-2 py-1 text-[11px] font-semibold text-slate-300 hover:bg-slate-800 border-r border-slate-800"
              title="Zoom in (Ctrl + Scroll)"
            >
              +
            </button>
            <button
              type="button"
              onClick={() => handleZoomStep(1.33)}
              className="px-2 py-1 text-[11px] font-semibold text-slate-300 hover:bg-slate-800 border-r border-slate-800"
              title="Zoom out (Ctrl + Scroll)"
            >
              -
            </button>
            <button
              type="button"
              onClick={handleResetZoom}
              className="px-2 py-1 text-[11px] font-medium text-slate-400 hover:text-slate-200 hover:bg-slate-800"
              title="Reset zoom to fit period"
            >
              Reset
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {!useSpyMode &&
            [
              { key: "sma20", label: "SMA 20", color: "text-sky-400" },
              { key: "sma50", label: "SMA 50", color: "text-amber-400" },
              { key: "sma200", label: "SMA 200", color: "text-purple-400" },
              { key: "ema12", label: "EMA 12", color: "text-teal-400" },
              { key: "ema26", label: "EMA 26", color: "text-rose-400" },
              { key: "bollinger", label: "Bollinger", color: "text-slate-200" },
              { key: "srLevels", label: "S/R Levels", color: "text-emerald-400" },
            ].map((ov) => {
              const k = ov.key as OverlayKey;
              return (
                <button
                  key={ov.key}
                  type="button"
                  onClick={() => toggleOverlay(k)}
                  className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                    overlays[k]
                      ? `bg-slate-800 border-slate-600 ${ov.color}`
                      : "bg-slate-900 border-slate-800 text-slate-500"
                  }`}
                >
                  {ov.label}
                </button>
              );
            })}
          {!useSpyMode && hasAvgCost && (
            <button
              type="button"
              onClick={() => toggleOverlay("avgCost")}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                overlays.avgCost
                  ? "bg-amber-500/15 border-amber-400/50 text-amber-300"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
              title={`Toggle Portfolio Avg Cost line (${fmtPrice(avgCostPrice)})`}
            >
              Avg Cost
            </button>
          )}
          {!useSpyMode && hasModelTargets && onToggleModelTargets && (
            <button
              type="button"
              onClick={onToggleModelTargets}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                showModelTargets
                  ? "bg-indigo-500/20 border-indigo-400/50 text-indigo-300"
                  : "bg-slate-900 border-slate-800 text-slate-500 hover:text-slate-300"
              }`}
              title="Toggle Model Bear / Base / Bull price target lines"
            >
              Model PT
            </button>
          )}
          {!useSpyMode && hasTradePlan && (
            <button
              type="button"
              onClick={() => toggleOverlay("tradePlan")}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                overlays.tradePlan
                  ? "bg-cyan-500/15 border-cyan-500/45 text-cyan-300"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
              title="Toggle Pre-Buy Entry / Stop / Target lines"
            >
              Trade Plan
            </button>
          )}
          {!useSpyMode && hasEvents && (
            <button
              type="button"
              onClick={() => toggleOverlay("events")}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                overlays.events
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
              title="Toggle Earnings (E) and Ex-Dividend (D) markers"
            >
              Events (E/D)
            </button>
          )}
          {!isSpySelf && (
            <button
              type="button"
              onClick={() => setCompareSpy((v) => !v)}
              className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
                compareSpy
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-300"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
              title="Compare cumulative % return against SPY"
            >
              vs. SPY
            </button>
          )}
          <button
            type="button"
            onClick={() => setShowSubCharts((v) => !v)}
            className={`px-2 py-1 rounded border text-[11px] font-medium transition ${
              showSubCharts
                ? "bg-slate-800 border-slate-600 text-cyan-300"
                : "bg-slate-900 border-slate-800 text-slate-500"
            }`}
          >
            RSI / MACD
          </button>
        </div>
      </div>

      {!hasCandles ? (
        <div className="h-[360px] flex items-center justify-center text-sm text-slate-500 border border-dashed border-slate-800 rounded-lg">
          No historical price candles returned by Yahoo Finance for this symbol.
        </div>
      ) : (
        <div ref={stackRef} className="space-y-2">
          <div className="relative">
            {(loading || spyLoading) && (
              <div className="pointer-events-none absolute top-2.5 right-3 z-20 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950/95 border border-cyan-500/40 text-[11px] font-semibold text-cyan-300 shadow-lg">
                <span className="w-2 h-2 rounded-full bg-cyan-400 animate-ping" />
                {spyLoading
                  ? "Loading SPY benchmark..."
                  : `Loading ${period === "ALL" ? "All" : period} chart...`}
              </div>
            )}

            {useSpyMode && activeSpyHud && (
              <div className="pointer-events-none absolute top-2 left-2.5 right-24 z-10 flex flex-wrap items-center gap-1.5">
                <span className="inline-flex items-center gap-2 px-2.5 py-0.5 rounded-md bg-slate-950/92 border border-slate-800/90 text-[11px] font-medium tabular-nums text-slate-300">
                  <span className="text-slate-400">{formatHudTime(activeSpyHud.time)}</span>
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <span className="w-2 h-2 rounded-full bg-cyan-400" />
                    <span className="text-slate-400">{symbol || "Stock"}</span>
                    <span className="text-cyan-300">
                      {activeSpyHud.stock >= 0 ? "+" : ""}
                      {activeSpyHud.stock.toFixed(1)}%
                    </span>
                  </span>
                  <span className="inline-flex items-center gap-1 font-semibold">
                    <span className="w-2 h-2 rounded-full bg-amber-400" />
                    <span className="text-slate-400">SPY</span>
                    <span className="text-amber-300">
                      {activeSpyHud.spy >= 0 ? "+" : ""}
                      {activeSpyHud.spy.toFixed(1)}%
                    </span>
                  </span>
                  {activeAlpha !== null && (
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <span className="text-slate-400">Alpha</span>
                      <span className={activeAlpha >= 0 ? "text-emerald-400" : "text-rose-400"}>
                        {activeAlpha >= 0 ? "+" : ""}
                        {activeAlpha.toFixed(1)}%
                      </span>
                    </span>
                  )}
                </span>
              </div>
            )}

            {!useSpyMode && activeCandleHud && (
              <div className="pointer-events-none absolute top-2 left-2.5 right-24 z-10 flex flex-col items-start gap-1">
                <div className="inline-flex flex-wrap items-center gap-x-2.5 gap-y-0.5 px-2.5 py-1 rounded-md bg-slate-950/92 border border-slate-800/90 text-[11px] tabular-nums shadow-sm">
                  <span className="text-slate-400 font-medium">{formatHudTime(activeCandleHud.time)}</span>
                  <span>
                    <span className="text-slate-500 mr-1">O</span>
                    <span className="text-slate-200">{fmtPrice(activeCandleHud.open)}</span>
                  </span>
                  <span>
                    <span className="text-slate-500 mr-1">H</span>
                    <span className="text-slate-200">{fmtPrice(activeCandleHud.high)}</span>
                  </span>
                  <span>
                    <span className="text-slate-500 mr-1">L</span>
                    <span className="text-slate-200">{fmtPrice(activeCandleHud.low)}</span>
                  </span>
                  <span>
                    <span className="text-slate-500 mr-1">C</span>
                    <span
                      className={
                        activeCandleHud.close >= activeCandleHud.open
                          ? "text-emerald-400 font-semibold"
                          : "text-rose-400 font-semibold"
                      }
                    >
                      {fmtPrice(activeCandleHud.close)}
                    </span>
                  </span>
                  {activeCandleHud.changePct !== null && (
                    <span
                      className={
                        activeCandleHud.changePct >= 0
                          ? "text-emerald-400 font-semibold"
                          : "text-rose-400 font-semibold"
                      }
                    >
                      {activeCandleHud.changePct >= 0 ? "+" : ""}
                      {activeCandleHud.changePct.toFixed(2)}%
                    </span>
                  )}
                  <span>
                    <span className="text-slate-500 mr-1">Vol</span>
                    <span className="text-slate-300">{fmtCompact(activeCandleHud.volume)}</span>
                  </span>
                </div>

                {centerBadges.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {centerBadges.map((b) => (
                      <span
                        key={b.key}
                        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-slate-950/92 border border-slate-800/90 text-[10px] font-semibold tabular-nums"
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${b.dotCls}`} />
                        <span className="text-slate-400">{b.label}</span>
                        <span className={b.textCls}>
                          {fmtPrice(activeCandleHud.overlays[b.key])}
                        </span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div
              ref={mainRef}
              className="w-full h-[360px] rounded-lg overflow-hidden border border-slate-800/80"
              style={{ contain: "layout paint" }}
            />
          </div>

          {showSubCharts && (
            <>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 pt-1">
                RSI (14) — Oversold &lt; 30 / Overbought &gt; 70
              </div>
              <div
                ref={rsiRef}
                className="w-full h-[120px] rounded-lg overflow-hidden border border-slate-800/80"
                style={{ contain: "layout paint" }}
              />
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 pt-1">
                MACD (12, 26, 9)
              </div>
              <div
                ref={macdRef}
                className="w-full h-[125px] rounded-lg overflow-hidden border border-slate-800/80"
                style={{ contain: "layout paint" }}
              />
            </>
          )}
        </div>
      )}
    </div>
  );
};
