import React, { useEffect, useMemo, useRef, useState } from "react";
import { Bookmark, Calculator, Check, Eye, EyeOff } from "lucide-react";
import type { StockSummary } from "../types";
import { fmtPct, fmtPrice } from "../utils/format";

interface Props {
  stock: StockSummary;
  initialFairValue?: number | null;
  onFairValueChange: (val: number | null) => void;
  onSetPreBuyEntry?: (targetEntry: number) => Promise<void> | void;
  currentPreBuyEntry?: number | null;
}

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

export const FairValueCalculator: React.FC<Props> = ({
  stock,
  initialFairValue,
  onFairValueChange,
  onSetPreBuyEntry,
  currentPreBuyEntry,
}) => {
  const initialEps = useMemo(() => {
    if (stock.price && stock.pe_fwd && stock.pe_fwd > 0) {
      return Number((stock.price / stock.pe_fwd).toFixed(2));
    }
    if (stock.eps_estimate && stock.eps_estimate > 0) {
      return Number((stock.eps_estimate * 4).toFixed(2));
    }
    return 5.0;
  }, [stock.price, stock.pe_fwd, stock.eps_estimate]);

  const initialGrowth = useMemo(() => {
    const raw = (stock.eps_growth_fwd ?? 0.12) * 100;
    return Math.round(clamp(raw, 0, 45));
  }, [stock.eps_growth_fwd]);

  const initialTerminalPe = useMemo(() => {
    const raw = stock.pe_fwd && stock.pe_fwd > 0 ? stock.pe_fwd * 0.85 : 20;
    return Math.round(clamp(raw, 10, 35));
  }, [stock.pe_fwd]);

  const [fwdEps, setFwdEps] = useState<number>(initialEps);
  const [growthPct, setGrowthPct] = useState<number>(initialGrowth);
  const [terminalPe, setTerminalPe] = useState<number>(initialTerminalPe);
  const [discountPct, setDiscountPct] = useState<number>(10);
  const [showOnChart, setShowOnChart] = useState<boolean>(() => Boolean(initialFairValue));
  const [savingPreBuy, setSavingPreBuy] = useState<boolean>(false);
  const [savedPreBuy, setSavedPreBuy] = useState<boolean>(false);
  const prevSymbolRef = useRef<string>(stock.symbol);
  const prevShowRef = useRef<boolean>(Boolean(initialFairValue));

  const handleUseAsPreBuyEntry = async () => {
    if (!onSetPreBuyEntry || !Number.isFinite(fairValue) || fairValue <= 0) return;
    setSavingPreBuy(true);
    try {
      await onSetPreBuyEntry(Number(fairValue.toFixed(2)));
      setSavedPreBuy(true);
      setTimeout(() => setSavedPreBuy(false), 2500);
    } finally {
      setSavingPreBuy(false);
    }
  };

  useEffect(() => {
    if (prevSymbolRef.current === stock.symbol) return;
    prevSymbolRef.current = stock.symbol;
    setFwdEps(initialEps);
    setGrowthPct(initialGrowth);
    setTerminalPe(initialTerminalPe);
    setDiscountPct(10);
    setShowOnChart(false);
    prevShowRef.current = false;
    onFairValueChange(null);
  }, [stock.symbol, initialEps, initialGrowth, initialTerminalPe, onFairValueChange]);

  const targetPrice5Y = useMemo(() => {
    const g = growthPct / 100;
    return fwdEps * Math.pow(1 + g, 5) * terminalPe;
  }, [fwdEps, growthPct, terminalPe]);

  const fairValue = useMemo(() => {
    const r = discountPct / 100;
    return targetPrice5Y / Math.pow(1 + r, 5);
  }, [targetPrice5Y, discountPct]);

  const marginOfSafety = useMemo(() => {
    if (!stock.price || stock.price <= 0) return null;
    return (fairValue - stock.price) / stock.price;
  }, [fairValue, stock.price]);

  useEffect(() => {
    if (showOnChart) {
      onFairValueChange(fairValue);
    } else if (prevShowRef.current) {
      onFairValueChange(null);
    }
    prevShowRef.current = showOnChart;
  }, [showOnChart, fairValue, onFairValueChange]);

  const applyPreset = (mode: "conservative" | "base" | "bull") => {
    if (mode === "conservative") {
      setGrowthPct(Math.round(clamp(initialGrowth * 0.7, 2, 35)));
      setTerminalPe(Math.round(clamp(initialTerminalPe * 0.8, 10, 28)));
      setDiscountPct(12);
    } else if (mode === "base") {
      setGrowthPct(initialGrowth);
      setTerminalPe(initialTerminalPe);
      setDiscountPct(10);
    } else {
      setGrowthPct(Math.round(clamp(initialGrowth * 1.25, 5, 45)));
      setTerminalPe(Math.round(clamp(initialTerminalPe * 1.15, 12, 40)));
      setDiscountPct(9);
    }
  };

  const verdict = useMemo(() => {
    if (marginOfSafety === null) return { label: "N/A", cls: "text-slate-400 bg-slate-800 border-slate-700" };
    if (marginOfSafety >= 0.15) return { label: "Undervalued", cls: "text-emerald-300 bg-emerald-500/15 border-emerald-500/40" };
    if (marginOfSafety >= -0.10) return { label: "Fair Value", cls: "text-cyan-300 bg-cyan-500/15 border-cyan-500/40" };
    return { label: "Overvalued", cls: "text-rose-300 bg-rose-500/15 border-rose-500/40" };
  }, [marginOfSafety]);

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Calculator className="w-4 h-4 text-emerald-400" />
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Intrinsic Fair Value Calculator</h3>
            <p className="text-[11px] text-slate-400">5-Year Forward EPS & Terminal Multiple DCF</p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          {(["conservative", "base", "bull"] as const).map((m) => (
            <button
              key={m}
              onClick={() => applyPreset(m)}
              className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] capitalize text-slate-300"
            >
              {m}
            </button>
          ))}
        </div>
      </div>

      {/* Results Strip */}
      <div className="grid grid-cols-3 gap-3">
        <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wider text-slate-400">Est. Fair Value</div>
          <div className="text-lg font-bold tabular-nums text-emerald-400 mt-0.5">{fmtPrice(fairValue)}</div>
        </div>
        <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wider text-slate-400">5Y Target Price</div>
          <div className="text-lg font-bold tabular-nums text-slate-100 mt-0.5">{fmtPrice(targetPrice5Y)}</div>
        </div>
        <div className="p-3 rounded-lg bg-slate-950 border border-slate-800">
          <div className="text-[10px] uppercase tracking-wider text-slate-400">Margin of Safety</div>
          <div className="flex items-center gap-2 mt-0.5">
            <span
              className={`text-lg font-bold tabular-nums ${
                (marginOfSafety ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {fmtPct(marginOfSafety, true)}
            </span>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className={`px-2.5 py-0.5 rounded border text-xs font-semibold ${verdict.cls}`}>
          {verdict.label}
        </span>

        <div className="flex flex-wrap items-center gap-2">
          {onSetPreBuyEntry && Number.isFinite(fairValue) && fairValue > 0 && (
            <button
              type="button"
              onClick={handleUseAsPreBuyEntry}
              disabled={savingPreBuy}
              title={
                currentPreBuyEntry != null
                  ? `Current Pre-Buy Target Entry: ${fmtPrice(currentPreBuyEntry)}`
                  : "Stage or update Pre-Buy Target Entry with this Fair Value"
              }
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition disabled:opacity-50 ${
                savedPreBuy
                  ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-300"
                  : "bg-cyan-500/15 hover:bg-cyan-500/25 border-cyan-500/40 text-cyan-300"
              }`}
            >
              {savedPreBuy ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
              {savedPreBuy ? "Saved to Pre-Buy!" : savingPreBuy ? "Saving..." : "Use as Pre-Buy Entry"}
            </button>
          )}

          <button
            onClick={() => setShowOnChart((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
              showOnChart
                ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-300"
                : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300"
            }`}
          >
            {showOnChart ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
            {showOnChart ? "Hide Fair Value Line" : "Plot Fair Value on Chart"}
          </button>
        </div>
      </div>

      {/* Inputs & Sliders */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-1 text-xs">
        <label className="space-y-1">
          <div className="flex justify-between">
            <span className="text-slate-400">Annual Forward EPS ($)</span>
            <span className="font-semibold tabular-nums text-slate-200">${fwdEps.toFixed(2)}</span>
          </div>
          <input
            type="number"
            step="0.1"
            min="0.01"
            value={fwdEps}
            onChange={(e) => setFwdEps(Math.max(0.01, Number(e.target.value) || 0.01))}
            className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
          />
        </label>

        <label className="space-y-1">
          <div className="flex justify-between">
            <span className="text-slate-400">5Y EPS Growth Rate</span>
            <span className="font-semibold tabular-nums text-cyan-300">{growthPct}%</span>
          </div>
          <input
            type="range"
            min={0}
            max={45}
            value={growthPct}
            onChange={(e) => setGrowthPct(Number(e.target.value))}
            className="w-full accent-cyan-400"
          />
        </label>

        <label className="space-y-1">
          <div className="flex justify-between">
            <span className="text-slate-400">Terminal P/E Multiple</span>
            <span className="font-semibold tabular-nums text-cyan-300">{terminalPe}x</span>
          </div>
          <input
            type="range"
            min={8}
            max={45}
            value={terminalPe}
            onChange={(e) => setTerminalPe(Number(e.target.value))}
            className="w-full accent-cyan-400"
          />
        </label>

        <label className="space-y-1">
          <div className="flex justify-between">
            <span className="text-slate-400">Required Annual Return</span>
            <span className="font-semibold tabular-nums text-cyan-300">{discountPct}%</span>
          </div>
          <input
            type="range"
            min={6}
            max={20}
            value={discountPct}
            onChange={(e) => setDiscountPct(Number(e.target.value))}
            className="w-full accent-cyan-400"
          />
        </label>
      </div>
    </div>
  );
};
