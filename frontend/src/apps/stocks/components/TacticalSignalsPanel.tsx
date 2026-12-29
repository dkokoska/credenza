import React, { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  Plus,
  Radar,
  ShieldAlert,
} from "lucide-react";
import type {
  BargainCandidateItem,
  PreBuyItem,
  PreBuyStage,
  TacticalHorizonSignal,
  TacticalSignalsResponse,
} from "../types";
import { fmtNum, fmtPct, fmtPrice } from "../utils/format";
import { InfoTooltip } from "./InfoTooltip";

function horizonToneStyles(tone: string): {
  shell: string;
  badge: string;
  bar: string;
  text: string;
} {
  if (tone === "bullish") {
    return {
      shell: "bg-emerald-500/[0.05] border-emerald-500/30",
      badge: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
      bar: "bg-emerald-400",
      text: "text-emerald-300",
    };
  }
  if (tone === "bearish") {
    return {
      shell: "bg-rose-500/[0.06] border-rose-500/35",
      badge: "bg-rose-500/15 border-rose-500/40 text-rose-300",
      bar: "bg-rose-400",
      text: "text-rose-300",
    };
  }
  return {
    shell: "bg-[#0d1424] border-slate-800",
    badge: "bg-slate-800 border-slate-700 text-slate-200",
    bar: "bg-amber-400",
    text: "text-amber-300",
  };
}

function knifeBadgeStyles(status: string): string {
  switch (status) {
    case "stabilized":
      return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
    case "falling_knife":
      return "bg-rose-500/15 border-rose-500/40 text-rose-300";
    default:
      return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  }
}

export const TacticalHorizonCard: React.FC<{
  outlook?: TacticalHorizonSignal | null;
  compact?: boolean;
}> = ({ outlook, compact = false }) => {
  if (!outlook) {
    return (
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-200">
          <Compass className="w-4 h-4 text-cyan-400" />
          <InfoTooltip term="tactical_outlook" showIcon>
            2–5 Day Tactical Market Outlook
          </InfoTooltip>
        </div>
        <p className="text-xs text-slate-500">Computing short-horizon volatility, breadth, and credit flow...</p>
      </section>
    );
  }

  const st = horizonToneStyles(outlook.tone);
  const clamped = Math.max(-100, Math.min(100, outlook.composite_score));
  const halfPct = Math.abs(clamped) / 2;

  return (
    <section className={`border rounded-xl p-4 space-y-3 ${st.shell}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-1 min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Compass className="w-4 h-4 text-cyan-400 shrink-0" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
              <InfoTooltip term="tactical_outlook" showIcon>
                2–5D Tactical Outlook
              </InfoTooltip>
            </h2>
            <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold ${st.badge}`}>
              {outlook.regime}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-snug">{outlook.headline}</p>
        </div>

        <div className="text-right shrink-0">
          <div className={`text-2xl font-extrabold tabular-nums leading-none ${st.text}`}>
            {clamped >= 0 ? `+${clamped}` : clamped}
          </div>
          <div className="text-[10px] text-slate-400 tabular-nums mt-1 whitespace-nowrap">
            {outlook.horizon_bias} · {outlook.probability_up_pct}% up-odds
          </div>
        </div>
      </div>

      {/* Bipolar -100..+100 Gauge */}
      <div className="space-y-1">
        <div className="relative h-2 rounded-full bg-slate-900 border border-slate-800 overflow-hidden">
          <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600 z-10" />
          {clamped >= 0 ? (
            <div
              className="absolute top-0 bottom-0 left-1/2 bg-emerald-400 transition-all"
              style={{ width: `${halfPct}%` }}
            />
          ) : (
            <div
              className="absolute top-0 bottom-0 right-1/2 bg-rose-400 transition-all"
              style={{ width: `${halfPct}%` }}
            />
          )}
        </div>
        <div className="flex items-center justify-between text-[10px] text-slate-500">
          <span>-100 Liquidation</span>
          <span className={`font-semibold ${st.text}`}>{outlook.tranche_label}</span>
          <span>+100 Springboard</span>
        </div>
      </div>

      {/* 6 Sub-Signals Grid */}
      <div className={`grid grid-cols-1 ${compact ? "sm:grid-cols-2 lg:grid-cols-3" : "sm:grid-cols-2"} gap-2`}>
        {outlook.sub_signals.map((sub) => {
          const scoreCls =
            sub.tone === "bullish"
              ? "text-emerald-300"
              : sub.tone === "bearish"
              ? "text-rose-300"
              : "text-slate-300";
          const dotCls =
            sub.tone === "bullish"
              ? "bg-emerald-400"
              : sub.tone === "bearish"
              ? "bg-rose-400"
              : "bg-slate-500";
          return (
            <div
              key={sub.key}
              className="rounded-lg border border-slate-800/80 bg-slate-950/55 px-2.5 py-2 space-y-0.5"
              title={sub.detail}
            >
              <div className="flex items-center justify-between gap-2 text-[11px]">
                <span className="inline-flex items-center gap-1.5 font-medium text-slate-200 truncate">
                  <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotCls}`} />
                  <span className="truncate">{sub.name}</span>
                </span>
                <span className={`font-mono font-bold tabular-nums shrink-0 ${scoreCls}`}>
                  {sub.score >= 0 ? `+${sub.score}` : sub.score}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 text-[10px] pl-3">
                <span className="text-slate-400 truncate">{sub.status}</span>
                <span className="font-medium tabular-nums text-slate-300 shrink-0">{sub.display_value}</span>
              </div>
            </div>
          );
        })}
      </div>

      <div className="rounded-lg bg-slate-950/70 border border-slate-800/80 px-3 py-2 text-[11px] text-slate-300 flex items-center gap-2">
        <Activity className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
        <span>{outlook.action_posture}</span>
      </div>
    </section>
  );
};

const TacticalSubSignalsGrid: React.FC<{
  subSignals: TacticalHorizonSignal["sub_signals"];
  gridClassName: string;
}> = ({ subSignals, gridClassName }) => (
  <div className={gridClassName}>
    {subSignals.map((sub) => {
      const scoreCls =
        sub.tone === "bullish"
          ? "text-emerald-300"
          : sub.tone === "bearish"
          ? "text-rose-300"
          : "text-slate-300";
      const dotCls =
        sub.tone === "bullish"
          ? "bg-emerald-400"
          : sub.tone === "bearish"
          ? "bg-rose-400"
          : "bg-slate-500";
      return (
        <div
          key={sub.key}
          className="rounded-lg border border-slate-800/80 bg-slate-950/55 px-2.5 py-2 space-y-0.5"
          title={sub.detail}
        >
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-200 truncate">
              <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotCls}`} />
              <span className="truncate">{sub.name}</span>
            </span>
            <span className={`font-mono font-bold tabular-nums shrink-0 ${scoreCls}`}>
              {sub.score >= 0 ? `+${sub.score}` : sub.score}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2 text-[10px] pl-3">
            <span className="text-slate-400 truncate">{sub.status}</span>
            <span className="font-medium tabular-nums text-slate-300 shrink-0">
              {sub.display_value}
            </span>
          </div>
        </div>
      );
    })}
  </div>
);

export const TacticalSignalsDrawer: React.FC<{
  outlook: TacticalHorizonSignal;
}> = ({ outlook }) => {
  const st = horizonToneStyles(outlook.tone);
  return (
    <div className={`border rounded-xl p-3 space-y-2.5 ${st.shell}`}>
      <TacticalSubSignalsGrid
        subSignals={outlook.sub_signals}
        gridClassName="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-2.5"
      />
      <div className="rounded-lg bg-slate-950/70 border border-slate-800/80 px-3 py-1.5 text-[11px] text-slate-300 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Activity className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
          <span>{outlook.action_posture}</span>
        </div>
        {outlook.headline && outlook.headline !== outlook.action_posture && (
          <span className="text-slate-400 truncate">{outlook.headline}</span>
        )}
      </div>
    </div>
  );
};

export const TacticalHorizonStrip: React.FC<{
  outlook?: TacticalHorizonSignal | null;
  compact?: boolean;
  expanded?: boolean;
  onToggleExpanded?: () => void;
  hideInlineDrawer?: boolean;
}> = ({ outlook, compact = false, expanded, onToggleExpanded, hideInlineDrawer = false }) => {
  const [internalExpanded, setInternalExpanded] = useState(false);
  const isExpanded = expanded ?? internalExpanded;
  const handleToggle = onToggleExpanded ?? (() => setInternalExpanded((v) => !v));

  if (!outlook) {
    return (
      <section
        className={`bg-[#0d1424] border border-slate-800 rounded-xl flex items-center justify-between gap-3 ${
          compact ? "px-3 py-2" : "px-3.5 py-2.5"
        }`}
      >
        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-200 whitespace-nowrap">
          <Compass className="w-4 h-4 text-cyan-400 shrink-0" />
          <span>{compact ? "2–5D Tactical" : "2–5D Tactical Outlook"}</span>
        </div>
        <span className="text-xs text-slate-500 truncate">
          {compact ? "Loading tactical tape..." : "Computing short-horizon volatility, breadth, and credit flow..."}
        </span>
      </section>
    );
  }

  const st = horizonToneStyles(outlook.tone);
  const clamped = Math.max(-100, Math.min(100, outlook.composite_score));
  const halfPct = Math.abs(clamped) / 2;

  return (
    <section
      className={`border rounded-xl ${st.shell} ${compact ? "px-3 py-2" : "px-3.5 py-2.5"}`}
      title={compact ? outlook.action_posture : undefined}
    >
      <div className={`flex items-center justify-between gap-2 ${compact ? "flex-nowrap" : "flex-wrap gap-x-4 gap-y-2"}`}>
        <div className="flex items-center gap-2 min-w-0">
          <Compass className="w-4 h-4 text-cyan-400 shrink-0" />
          <span className="text-xs font-bold uppercase tracking-wider text-slate-100 whitespace-nowrap">
            2–5D Tactical
          </span>
          <span className={`text-base font-extrabold tabular-nums leading-none ${st.text}`}>
            {clamped >= 0 ? `+${clamped}` : clamped}
          </span>
          <span className={`px-2 py-0.5 rounded-full border text-[10.5px] font-bold truncate max-w-[175px] ${st.badge}`}>
            {outlook.regime}
          </span>
        </div>

        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className={`${
              compact ? "w-14 hidden md:block" : "w-24 sm:w-32"
            } h-1.5 rounded-full bg-slate-900 border border-slate-800 overflow-hidden relative shrink-0`}
          >
            <div className="absolute left-1/2 top-0 bottom-0 w-px bg-slate-600 z-10" />
            {clamped >= 0 ? (
              <div
                className="absolute top-0 bottom-0 left-1/2 bg-emerald-400 transition-all"
                style={{ width: `${halfPct}%` }}
              />
            ) : (
              <div
                className="absolute top-0 bottom-0 right-1/2 bg-rose-400 transition-all"
                style={{ width: `${halfPct}%` }}
              />
            )}
          </div>
          <span className="text-[11px] text-slate-300 tabular-nums whitespace-nowrap hidden sm:inline">
            {outlook.probability_up_pct}%{compact ? " up" : " up-odds"} ·{" "}
            <span className={`font-semibold ${st.text}`}>{outlook.tranche_label}</span>
          </span>
          {!compact && (
            <span
              className="hidden xl:inline text-[11px] text-slate-300 truncate max-w-[420px]"
              title={outlook.action_posture}
            >
              {outlook.action_posture}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={handleToggle}
          className={`inline-flex items-center gap-1 rounded-lg bg-slate-900/90 hover:bg-slate-800 border border-slate-700/80 font-semibold text-slate-300 shrink-0 transition ${
            compact ? "px-2 py-0.5 text-[10.5px]" : "px-2.5 py-1 text-[11px]"
          }`}
          title={isExpanded ? "Hide 6 tactical sub-signals" : "Show 6 tactical sub-signals"}
        >
          <span>Signals</span>
          {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
        </button>
      </div>

      {isExpanded && !hideInlineDrawer && (
        <div className="space-y-2 pt-2.5 mt-2.5 border-t border-slate-800/70">
          <TacticalSubSignalsGrid
            subSignals={outlook.sub_signals}
            gridClassName="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-2"
          />
          <div className="xl:hidden rounded-lg bg-slate-950/70 border border-slate-800/80 px-3 py-1.5 text-[11px] text-slate-300 flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
            <span>{outlook.action_posture}</span>
          </div>
        </div>
      )}
    </section>
  );
};

type BargainFilter = "all" | "unstaged" | "stabilized" | "quality_washout" | "tracked";

export const BargainRadarPanel: React.FC<{
  bargains: BargainCandidateItem[];
  summary?: Record<string, number>;
  prebuyMap?: Record<string, PreBuyItem>;
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  onStageAndAutoPlan?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
  defaultFilter?: BargainFilter;
  initialVisibleCount?: number;
}> = ({
  bargains,
  summary = {},
  prebuyMap = {},
  onSelectStock,
  onStagePreBuy,
  onStageAndAutoPlan,
  defaultFilter = "all",
  initialVisibleCount = 5,
}) => {
  const [filter, setFilter] = useState<BargainFilter>(defaultFilter);
  const [expanded, setExpanded] = useState(false);
  const [stagingSym, setStagingSym] = useState<string | null>(null);

  const filtered = useMemo(() => {
    switch (filter) {
      case "unstaged":
        return bargains.filter((b) => !b.is_owned && !b.in_prebuy && !prebuyMap[b.symbol]);
      case "stabilized":
        return bargains.filter((b) => b.knife_status === "stabilized");
      case "quality_washout":
        return bargains.filter((b) => b.triggers.some((t) => t.key === "quality_washout"));
      case "tracked":
        return bargains.filter((b) => b.is_owned || b.in_prebuy || Boolean(prebuyMap[b.symbol]));
      default:
        return bargains;
    }
  }, [bargains, filter, prebuyMap]);

  const unstagedCount =
    summary.unstaged_count ??
    bargains.filter((b) => !b.is_owned && !b.in_prebuy && !prebuyMap[b.symbol]).length;
  const stabilizedCount =
    summary.stabilized_count ?? bargains.filter((b) => b.knife_status === "stabilized").length;
  const knifeCount =
    summary.falling_knife_count ?? bargains.filter((b) => b.knife_status === "falling_knife").length;
  const visibleRows = expanded ? filtered : filtered.slice(0, initialVisibleCount);

  const handleStageRow = async (symbol: string, stage: PreBuyStage) => {
    const fn = onStageAndAutoPlan ?? onStagePreBuy;
    if (!fn || stagingSym) return;
    setStagingSym(symbol);
    try {
      await fn(symbol, stage);
    } finally {
      setStagingSym(null);
    }
  };

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 h-full flex flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2.5 min-w-0">
          <div className="flex items-center gap-2">
            <Radar className="w-4 h-4 text-emerald-400 shrink-0" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
              Bargain Radar
            </h2>
          </div>
          <span className="text-[11px] text-slate-400 tabular-nums">
            <span className="text-emerald-300 font-semibold">{stabilizedCount}</span> stabilized ·{" "}
            <span className="text-cyan-300 font-semibold">{unstagedCount}</span> unstaged ·{" "}
            <span className="text-rose-300 font-semibold">{knifeCount}</span> knives
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1 bg-slate-950/70 p-0.5 rounded-lg border border-slate-800">
          {(
            [
              ["all", "All"],
              ["unstaged", "Fresh"],
              ["stabilized", "Stabilized"],
              ["quality_washout", "Washout"],
              ["tracked", "Tracked"],
            ] as [BargainFilter, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setFilter(key)}
              className={`px-2 py-1 rounded text-[11px] font-medium transition ${
                filter === key
                  ? "bg-cyan-500/20 text-cyan-300 border border-cyan-500/40"
                  : "text-slate-400 hover:text-slate-200 border border-transparent"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 p-4 text-xs text-slate-400">
          No active candidates match this filter right now. Try switching to All or refreshing watchlist prices.
        </div>
      ) : (
        <div className={`space-y-1.5 flex-1 ${expanded ? "max-h-[560px] overflow-y-auto pr-1" : ""}`}>
          {visibleRows.map((item) => {
            const isStaged = item.in_prebuy || Boolean(prebuyMap[item.symbol]);
            const chgUp = (item.change_pct ?? 0) >= 0;
            const isBusy = stagingSym === item.symbol;
            const statusShort =
              item.knife_status === "stabilized"
                ? "Stabilized"
                : item.knife_status === "falling_knife"
                ? "Knife"
                : "Caution";
            return (
              <div
                key={item.symbol}
                className="rounded-lg bg-slate-950/55 hover:bg-slate-900/90 border border-slate-800/80 px-3 py-2 space-y-1.5 transition"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <button
                      type="button"
                      onClick={() => onSelectStock(item.symbol)}
                      className="text-sm font-bold text-cyan-300 hover:text-cyan-200"
                    >
                      {item.symbol}
                    </button>
                    <span className="text-xs text-slate-400 truncate max-w-[140px]">{item.name}</span>
                    {item.is_owned && (
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-semibold text-cyan-300">
                        Held
                      </span>
                    )}
                    <span
                      title={`${item.knife_label} · ${item.recommended_tranche_label}`}
                      className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full border text-[10px] font-semibold ${knifeBadgeStyles(
                        item.knife_status
                      )}`}
                    >
                      {item.knife_status === "stabilized" ? (
                        <CheckCircle2 className="w-2.5 h-2.5" />
                      ) : item.knife_status === "falling_knife" ? (
                        <ShieldAlert className="w-2.5 h-2.5" />
                      ) : (
                        <AlertTriangle className="w-2.5 h-2.5" />
                      )}
                      {statusShort}
                    </span>
                    <span className="hidden sm:inline text-[10.5px] text-slate-500 truncate max-w-[120px]">
                      {item.recommended_tranche_label}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <div className="text-right tabular-nums">
                      <span className="text-xs font-bold text-slate-100">{fmtPrice(item.price)}</span>
                      {item.change_pct != null && (
                        <span
                          className={`ml-1.5 text-[11px] font-semibold ${
                            chgUp ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          {fmtPct(item.change_pct, true)}
                        </span>
                      )}
                    </div>
                    <span
                      className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[11px] font-bold text-emerald-300 tabular-nums"
                      title="Bargain Radar Conviction Score"
                    >
                      {item.bargain_score}
                    </span>
                    {(onStageAndAutoPlan || onStagePreBuy) && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() =>
                          isStaged
                            ? onSelectStock(item.symbol)
                            : void handleStageRow(
                                item.symbol,
                                item.knife_status === "stabilized" ? "ready" : "pullback"
                              )
                        }
                        title={
                          isStaged
                            ? "Already in Antechamber — view setup"
                            : onStageAndAutoPlan
                            ? "Stage in Antechamber and auto-calculate entry, stop, target, and tranche size"
                            : "Stage in Antechamber"
                        }
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10.5px] font-semibold border transition disabled:opacity-50 ${
                          isStaged
                            ? "bg-slate-800 border-slate-700 text-slate-300 hover:bg-slate-700"
                            : "bg-cyan-500/15 border-cyan-500/35 text-cyan-300 hover:bg-cyan-500/25"
                        }`}
                      >
                        {!isStaged && <Plus className="w-3 h-3" />}
                        {isBusy ? "Staging..." : isStaged ? "Staged" : onStageAndAutoPlan ? "Stage" : "Pre-Buy"}
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-[10.5px] text-slate-400">
                  <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    {item.triggers.slice(0, 3).map((tr) => (
                      <span
                        key={tr.key}
                        title={tr.detail}
                        className={`px-1.5 py-0.5 rounded border text-[10px] ${
                          tr.tone === "bearish"
                            ? "bg-rose-500/10 border-rose-500/25 text-rose-300"
                            : tr.tone === "warning"
                            ? "bg-amber-500/10 border-amber-500/25 text-amber-300"
                            : "bg-slate-900 border-slate-700/80 text-slate-300"
                        }`}
                      >
                        {tr.label}
                      </span>
                    ))}
                    {item.triggers.length > 3 && (
                      <span className="text-[10px] text-slate-500">
                        +{item.triggers.length - 3}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2.5 tabular-nums text-slate-400 shrink-0 text-[10.5px]">
                    {item.rsi_14 != null && <span>RSI {fmtNum(item.rsi_14, 1)}</span>}
                    {item.valuation_score != null && <span>Val {fmtNum(item.valuation_score, 0)}</span>}
                    {item.pct_vs_sma200 != null && (
                      <span>200D {fmtPct(item.pct_vs_sma200, true)}</span>
                    )}
                    {item.model_asymmetry_rr != null && (
                      <span className="text-cyan-300 font-medium">{fmtNum(item.model_asymmetry_rr, 1)}x R/R</span>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
          {filtered.length > 5 && (
            <div className="pt-1 flex justify-center">
              <button
                type="button"
                onClick={() => setExpanded((e) => !e)}
                className="px-3 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-semibold text-cyan-300 transition"
              >
                {expanded ? "Show Top 5" : `Show All (${filtered.length})`}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
};

export const TacticalSignalsPanel: React.FC<{
  data: TacticalSignalsResponse | null;
  prebuyMap?: Record<string, PreBuyItem>;
  onSelectStock: (symbol: string) => void;
  onStagePreBuy?: (symbol: string, stage: PreBuyStage) => void;
  onStageAndAutoPlan?: (symbol: string, stage: PreBuyStage) => Promise<void> | void;
}> = ({ data, prebuyMap, onSelectStock, onStagePreBuy, onStageAndAutoPlan }) => {
  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
      <div className="xl:col-span-5">
        <TacticalHorizonCard outlook={data?.tactical_outlook ?? null} />
      </div>
      <div className="xl:col-span-7">
        <BargainRadarPanel
          bargains={data?.bargains ?? []}
          summary={data?.summary}
          prebuyMap={prebuyMap}
          onSelectStock={onSelectStock}
          onStagePreBuy={onStagePreBuy}
          onStageAndAutoPlan={onStageAndAutoPlan}
        />
      </div>
    </div>
  );
};
