import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  createChart,
  ColorType,
  LineStyle,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
} from "lightweight-charts";
import { api } from "../api";
import type {
  CandlePoint,
  ChartSeries,
  DividendEvent,
  EarningsQuarter,
  PreBuyItem,
  PriceLevelRow,
} from "../types";
import { fmtPrice } from "../utils/format";

interface Props {
  symbol?: string;
  chart: ChartSeries;
  period: string;
  onPeriodChange: (period: string) => void;
  loading?: boolean;
  fairValuePrice?: number | null;
  modelTargets?: { bear: number; base: number; bull: number } | null;
  prebuyItem?: PreBuyItem;
  supportResistance?: PriceLevelRow[];
  earningsHistory?: EarningsQuarter[];
  dividendEvents?: DividendEvent[];
  refreshVersion?: number;
  defaultShowSubCharts?: boolean;
}

const PERIODS = ["1M", "3M", "6M", "1Y", "3Y", "ALL"];
const SPY_CACHE_TTL_MS = 15 * 60_000;
const spyCandlesCache = new Map<string, { ts: number; data: CandlePoint[] }>();

type OverlayKey =
  | "sma20"
  | "sma50"
  | "sma200"
  | "ema12"
  | "ema26"
  | "bollinger"
  | "srLevels"
  | "tradePlan"
  | "events";

function snapToCandleTime(dateStr: string, candles: CandlePoint[]): string | null {
  if (!dateStr || candles.length === 0) return null;
  const first = candles[0].time;
  const last = candles[candles.length - 1].time;
  if (dateStr < first) return null;
  for (const c of candles) {
    if (c.time >= dateStr) return c.time;
  }
  const diffMs =
    new Date(`${dateStr}T00:00:00`).getTime() - new Date(`${last}T00:00:00`).getTime();
  if (Number.isFinite(diffMs) && diffMs >= 0 && diffMs <= 7 * 86_400_000) {
    return last;
  }
  return null;
}

function latestNumericValue(pts: { time: string; value: number | null }[]): number | null {
  for (let i = pts.length - 1; i >= 0; i--) {
    if (pts[i].value !== null && pts[i].value !== undefined) {
      return pts[i].value;
    }
  }
  return null;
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
  const pairs: Array<{ time: string; sClose: number; spyClose: number }> = [];
  let j = 0;
  for (const sc of stockCandles) {
    if (sc.close <= 0) continue;
    while (j + 1 < spyCandles.length && spyCandles[j + 1].time <= sc.time) {
      j += 1;
    }
    const spyBar = spyCandles[j];
    if (!spyBar || spyBar.time > sc.time || spyBar.close <= 0) continue;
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
  const mainRef = useRef<HTMLDivElement | null>(null);
  const rsiRef = useRef<HTMLDivElement | null>(null);
  const macdRef = useRef<HTMLDivElement | null>(null);

  const [showSubCharts, setShowSubCharts] = useState(defaultShowSubCharts);
  useEffect(() => {
    setShowSubCharts(defaultShowSubCharts);
  }, [defaultShowSubCharts]);

  const [overlays, setOverlays] = useState<Record<OverlayKey, boolean>>({
    sma20: false,
    sma50: true,
    sma200: true,
    ema12: false,
    ema26: false,
    bollinger: false,
    srLevels: false,
    tradePlan: true,
    events: true,
  });

  const [compareSpy, setCompareSpy] = useState(false);
  const [spyCandles, setSpyCandles] = useState<CandlePoint[] | null>(null);
  const [spyLoading, setSpyLoading] = useState(false);
  const [spyHover, setSpyHover] = useState<{ stock: number; spy: number } | null>(null);

  const isSpySelf = symbol?.toUpperCase() === "SPY";
  const hasTradePlan = Boolean(
    prebuyItem && (prebuyItem.target_entry || prebuyItem.stop_loss || prebuyItem.price_target)
  );
  const hasEvents = Boolean(
    (earningsHistory && earningsHistory.length > 0) ||
      (dividendEvents && dividendEvents.length > 0)
  );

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
        spyCandlesCache.set(pKey, { ts: Date.now(), data: candles });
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

  const latestOverlayValues = useMemo<Record<string, number | null>>(
    () => ({
      sma20: latestNumericValue(chart.sma_20),
      sma50: latestNumericValue(chart.sma_50),
      sma200: latestNumericValue(chart.sma_200),
      ema12: latestNumericValue(chart.ema_12),
      ema26: latestNumericValue(chart.ema_26),
    }),
    [chart]
  );

  const [hoverValues, setHoverValues] = useState<Record<string, number | null> | null>(null);

  const toggleOverlay = (key: OverlayKey) => {
    setOverlays((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  useEffect(() => {
    setHoverValues(null);
    setSpyHover(null);
    if (!mainRef.current || chart.candles.length === 0) return;

    const commonLayout = {
      background: { type: ColorType.Solid, color: "#0f172a" },
      textColor: "#94a3b8",
    };
    const commonGrid = {
      vertLines: { color: "#1e293b" },
      horzLines: { color: "#1e293b" },
    };

    const mainChart = createChart(mainRef.current, {
      layout: commonLayout,
      grid: commonGrid,
      height: 360,
      rightPriceScale: { borderColor: "#1f2937" },
      timeScale: { borderColor: "#1f2937", timeVisible: true },
      crosshair: { mode: 0 },
    });

    if (compareSpy && spyAligned.stockPct.length >= 2) {
      const pctFormat = {
        type: "custom" as const,
        formatter: (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`,
      };
      const stockPctSeries = mainChart.addLineSeries({
        color: "#22d3ee",
        lineWidth: 2,
        priceFormat: pctFormat,
        priceLineVisible: false,
        lastValueVisible: true,
        title: symbol || "Stock",
      });
      stockPctSeries.setData(spyAligned.stockPct);
      stockPctSeries.createPriceLine({
        price: 0,
        color: "rgba(148, 163, 184, 0.45)",
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: "0%",
      });

      const spyPctSeries = mainChart.addLineSeries({
        color: "#f59e0b",
        lineWidth: 2,
        lineStyle: LineStyle.Dashed,
        priceFormat: pctFormat,
        priceLineVisible: false,
        lastValueVisible: true,
        title: "SPY",
      });
      spyPctSeries.setData(spyAligned.spyPct);

      mainChart.subscribeCrosshairMove((param) => {
        if (!param.time) {
          setSpyHover(null);
          return;
        }
        const sPt = param.seriesData.get(stockPctSeries);
        const spyPt = param.seriesData.get(spyPctSeries);
        if (
          sPt &&
          spyPt &&
          "value" in sPt &&
          "value" in spyPt &&
          typeof sPt.value === "number" &&
          typeof spyPt.value === "number"
        ) {
          setSpyHover({ stock: sPt.value, spy: spyPt.value });
        } else {
          setSpyHover(null);
        }
      });
    } else {
      const candleSeries = mainChart.addCandlestickSeries({
        upColor: "#10b981",
        downColor: "#f43f5e",
        borderVisible: false,
        wickUpColor: "#10b981",
        wickDownColor: "#f43f5e",
      });

      candleSeries.setData(
        chart.candles.map((c) => ({
          time: c.time as Time,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        }))
      );

      const volSeries = mainChart.addHistogramSeries({
        priceFormat: { type: "volume" },
        priceScaleId: "volume",
      });
      mainChart.priceScale("volume").applyOptions({
        scaleMargins: { top: 0.82, bottom: 0 },
      });
      volSeries.setData(
        chart.candles.map((c) => ({
          time: c.time as Time,
          value: c.volume,
          color: c.close >= c.open ? "rgba(16, 185, 129, 0.28)" : "rgba(244, 63, 94, 0.28)",
        }))
      );

      const trackedSeries: Array<{ key: string; api: ISeriesApi<"Line"> }> = [];

      const addOverlayLine = (
        pts: { time: string; value: number | null }[],
        color: string,
        trackKey?: string,
        dashed = false
      ) => {
        const valid = pts
          .filter((p) => p.value !== null)
          .map((p) => ({
            time: p.time as Time,
            value: p.value as number,
          }));
        if (valid.length === 0) return;
        const line = mainChart.addLineSeries({
          color,
          lineWidth: 1,
          lineStyle: dashed ? LineStyle.Dashed : LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        line.setData(valid);
        if (trackKey) {
          trackedSeries.push({ key: trackKey, api: line });
        }
      };

      if (overlays.sma20) addOverlayLine(chart.sma_20, "#38bdf8", "sma20");
      if (overlays.sma50) addOverlayLine(chart.sma_50, "#f59e0b", "sma50");
      if (overlays.sma200) addOverlayLine(chart.sma_200, "#c084fc", "sma200");
      if (overlays.ema12) addOverlayLine(chart.ema_12, "#2dd4bf", "ema12");
      if (overlays.ema26) addOverlayLine(chart.ema_26, "#fb7185", "ema26");
      if (overlays.bollinger) {
        if (chart.bb_upper) addOverlayLine(chart.bb_upper, "rgba(148, 163, 184, 0.7)", undefined, true);
        if (chart.bb_lower) addOverlayLine(chart.bb_lower, "rgba(148, 163, 184, 0.7)", undefined, true);
      }

      if (overlays.srLevels && supportResistance) {
        for (const lvl of supportResistance) {
          if (lvl.type === "Resistance" || lvl.type === "Support") {
            const isMajor = lvl.strength === "Major";
            const prefix = lvl.type === "Resistance" ? "R" : "S";
            const metaParts: string[] = [];
            if ((lvl.touches ?? 1) >= 2) metaParts.push(`${lvl.touches}x`);
            const firstConf = lvl.confluence?.[0];
            if (firstConf) {
              metaParts.push(
                firstConf
                  .replace("SMA ", "")
                  .replace("S/R Flip", "Flip")
              );
            }
            const label = metaParts.length > 0 ? `${prefix} (${metaParts.join(" · ")})` : prefix;

            candleSeries.createPriceLine({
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
          candleSeries.createPriceLine({
            price: pbEntry,
            color: "#22d3ee",
            lineWidth: 2,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "Entry",
          });
        }
        if (pbStop && pbStop > 0) {
          candleSeries.createPriceLine({
            price: pbStop,
            color: "#f43f5e",
            lineWidth: 1,
            lineStyle: LineStyle.Dotted,
            axisLabelVisible: true,
            title: "Stop",
          });
        }
        if (pbTarget && pbTarget > 0) {
          candleSeries.createPriceLine({
            price: pbTarget,
            color: "#10b981",
            lineWidth: 1,
            lineStyle: LineStyle.Dashed,
            axisLabelVisible: true,
            title: "Target",
          });
        }
      }

      if (fairValuePrice && fairValuePrice > 0) {
        candleSeries.createPriceLine({
          price: fairValuePrice,
          color: "#10b981",
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "Fair Value",
        });
      }

      if (mtBear && mtBear > 0) {
        candleSeries.createPriceLine({
          price: mtBear,
          color: "#f43f5e",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Model Bear",
        });
      }
      if (mtBase && mtBase > 0) {
        candleSeries.createPriceLine({
          price: mtBase,
          color: "#818cf8",
          lineWidth: 2,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: "Model Base",
        });
      }
      if (mtBull && mtBull > 0) {
        candleSeries.createPriceLine({
          price: mtBull,
          color: "#38bdf8",
          lineWidth: 1,
          lineStyle: LineStyle.Dotted,
          axisLabelVisible: true,
          title: "Model Bull",
        });
      }

      if (overlays.events && hasEvents) {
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
            q.surprise_pct != null
              ? `${beat ? "+" : ""}${(q.surprise_pct * 100).toFixed(0)}%`
              : "";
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
          String(a.time).localeCompare(String(b.time))
        );
        if (sortedMarkers.length > 0) {
          candleSeries.setMarkers(sortedMarkers);
        }
      }

      mainChart.subscribeCrosshairMove((param) => {
        if (!param.time || trackedSeries.length === 0) {
          setHoverValues(null);
          return;
        }
        const next: Record<string, number | null> = {};
        let found = false;
        for (const item of trackedSeries) {
          const pt = param.seriesData.get(item.api);
          if (pt && "value" in pt && typeof pt.value === "number") {
            next[item.key] = pt.value;
            found = true;
          }
        }
        setHoverValues(found ? next : null);
      });
    }

    mainChart.timeScale().fitContent();

    // RSI Sub-chart
    let rsiChart: ReturnType<typeof createChart> | null = null;
    if (showSubCharts && rsiRef.current && chart.rsi_14.length > 0) {
      rsiChart = createChart(rsiRef.current, {
        layout: commonLayout,
        grid: commonGrid,
        height: 120,
        rightPriceScale: { borderColor: "#1f2937" },
        timeScale: { borderColor: "#1f2937", visible: false },
      });
      const rsiSeries = rsiChart.addLineSeries({
        color: "#22d3ee",
        lineWidth: 2,
        title: "RSI (14)",
        priceLineVisible: false,
      });
      rsiSeries.setData(
        chart.rsi_14
          .filter((p) => p.value !== null)
          .map((p) => ({ time: p.time as Time, value: p.value as number }))
      );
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
      rsiChart.timeScale().fitContent();
    }

    // MACD Sub-chart
    let macdChart: ReturnType<typeof createChart> | null = null;
    if (showSubCharts && macdRef.current && chart.macd.length > 0) {
      macdChart = createChart(macdRef.current, {
        layout: commonLayout,
        grid: commonGrid,
        height: 125,
        rightPriceScale: { borderColor: "#1f2937" },
        timeScale: { borderColor: "#1f2937" },
      });
      const histSeries = macdChart.addHistogramSeries({ priceLineVisible: false });
      histSeries.setData(
        chart.macd
          .filter((p) => p.hist !== null)
          .map((p) => ({
            time: p.time as Time,
            value: p.hist as number,
            color: (p.hist ?? 0) >= 0 ? "rgba(16, 185, 129, 0.55)" : "rgba(244, 63, 94, 0.55)",
          }))
      );
      const macdLine = macdChart.addLineSeries({
        color: "#38bdf8",
        lineWidth: 1,
        title: "MACD",
        priceLineVisible: false,
      });
      macdLine.setData(
        chart.macd
          .filter((p) => p.macd !== null)
          .map((p) => ({ time: p.time as Time, value: p.macd as number }))
      );
      const signalLine = macdChart.addLineSeries({
        color: "#f59e0b",
        lineWidth: 1,
        title: "Signal",
        priceLineVisible: false,
      });
      signalLine.setData(
        chart.macd
          .filter((p) => p.signal !== null)
          .map((p) => ({ time: p.time as Time, value: p.signal as number }))
      );
      macdChart.timeScale().fitContent();
    }

    const observer = new ResizeObserver(() => {
      if (mainRef.current) mainChart.applyOptions({ width: mainRef.current.clientWidth });
      if (rsiChart && rsiRef.current) rsiChart.applyOptions({ width: rsiRef.current.clientWidth });
      if (macdChart && macdRef.current) macdChart.applyOptions({ width: macdRef.current.clientWidth });
    });
    observer.observe(mainRef.current);

    return () => {
      observer.disconnect();
      mainChart.remove();
      rsiChart?.remove();
      macdChart?.remove();
    };
  }, [
    chart,
    overlays,
    fairValuePrice,
    mtBear,
    mtBase,
    mtBull,
    pbEntry,
    pbStop,
    pbTarget,
    supportResistance,
    earningsHistory,
    dividendEvents,
    hasEvents,
    showSubCharts,
    compareSpy,
    spyAligned,
    symbol,
  ]);

  const badgeVals = hoverValues ?? latestOverlayValues;
  const centerBadges = compareSpy
    ? []
    : [
        { key: "sma50" as OverlayKey, label: "SMA 50", dotCls: "bg-amber-400", textCls: "text-amber-300" },
        { key: "sma200" as OverlayKey, label: "SMA 200", dotCls: "bg-purple-400", textCls: "text-purple-300" },
        { key: "sma20" as OverlayKey, label: "SMA 20", dotCls: "bg-sky-400", textCls: "text-sky-300" },
        { key: "ema12" as OverlayKey, label: "EMA 12", dotCls: "bg-teal-400", textCls: "text-teal-300" },
        { key: "ema26" as OverlayKey, label: "EMA 26", dotCls: "bg-rose-400", textCls: "text-rose-300" },
      ].filter((b) => overlays[b.key] && badgeVals[b.key] !== null && badgeVals[b.key] !== undefined);

  const activeStockPct = spyHover?.stock ?? spyAligned.latestStockPct;
  const activeSpyPct = spyHover?.spy ?? spyAligned.latestSpyPct;
  const activeAlpha =
    activeStockPct !== null && activeSpyPct !== null ? activeStockPct - activeSpyPct : null;

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1.5">
          {PERIODS.map((p) => (
            <button
              key={p}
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
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {!compareSpy &&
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
          {!compareSpy && hasTradePlan && (
            <button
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
          {!compareSpy && hasEvents && (
            <button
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

      {chart.candles.length === 0 ? (
        <div className="h-[360px] flex items-center justify-center text-sm text-slate-500 border border-dashed border-slate-800 rounded-lg">
          No historical price candles returned by Yahoo Finance for this symbol.
        </div>
      ) : (
        <div className="space-y-2">
          <div className="relative">
            {(loading || spyLoading) && (
              <div className="pointer-events-none absolute top-2.5 right-3 z-20 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950/90 border border-cyan-500/40 text-[11px] font-semibold text-cyan-300 shadow-lg">
                <span className="w-2 h-2 rounded-full bg-cyan-400 animate-ping" />
                {spyLoading
                  ? "Loading SPY benchmark..."
                  : `Loading ${period === "ALL" ? "All" : period} chart...`}
              </div>
            )}

            {compareSpy && activeStockPct !== null && activeSpyPct !== null && (
              <div className="pointer-events-none absolute top-2.5 left-1/2 -translate-x-1/2 z-10 flex flex-wrap items-center justify-center gap-1.5 max-w-[90%]">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-950/85 backdrop-blur border border-slate-700/80 text-[11px] font-semibold tabular-nums shadow-lg">
                  <span className="w-2 h-2 rounded-full bg-cyan-400" />
                  <span className="text-slate-400">{symbol || "Stock"}</span>
                  <span className="text-cyan-300">
                    {activeStockPct >= 0 ? "+" : ""}
                    {activeStockPct.toFixed(1)}%
                  </span>
                </span>
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-950/85 backdrop-blur border border-slate-700/80 text-[11px] font-semibold tabular-nums shadow-lg">
                  <span className="w-2 h-2 rounded-full bg-amber-400" />
                  <span className="text-slate-400">SPY</span>
                  <span className="text-amber-300">
                    {activeSpyPct >= 0 ? "+" : ""}
                    {activeSpyPct.toFixed(1)}%
                  </span>
                </span>
                {activeAlpha !== null && (
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-950/85 backdrop-blur border border-slate-700/80 text-[11px] font-semibold tabular-nums shadow-lg">
                    <span className="text-slate-400">Alpha</span>
                    <span className={activeAlpha >= 0 ? "text-emerald-400" : "text-rose-400"}>
                      {activeAlpha >= 0 ? "+" : ""}
                      {activeAlpha.toFixed(1)}%
                    </span>
                  </span>
                )}
              </div>
            )}

            {centerBadges.length > 0 && (
              <div className="pointer-events-none absolute top-2.5 left-1/2 -translate-x-1/2 z-10 flex flex-wrap items-center justify-center gap-1.5 max-w-[90%]">
                {centerBadges.map((b) => (
                  <span
                    key={b.key}
                    className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-950/85 backdrop-blur border border-slate-700/80 text-[11px] font-semibold tabular-nums shadow-lg"
                  >
                    <span className={`w-2 h-2 rounded-full ${b.dotCls}`} />
                    <span className="text-slate-400">{b.label}</span>
                    <span className={b.textCls}>{fmtPrice(badgeVals[b.key])}</span>
                  </span>
                ))}
              </div>
            )}
            <div ref={mainRef} className="w-full rounded-lg overflow-hidden border border-slate-800/80" />
          </div>
          {showSubCharts && (
            <>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 pt-1">
                RSI (14) — Oversold &lt; 30 / Overbought &gt; 70
              </div>
              <div ref={rsiRef} className="w-full rounded-lg overflow-hidden border border-slate-800/80" />
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 pt-1">
                MACD (12, 26, 9)
              </div>
              <div ref={macdRef} className="w-full rounded-lg overflow-hidden border border-slate-800/80" />
            </>
          )}
        </div>
      )}
    </div>
  );
};
