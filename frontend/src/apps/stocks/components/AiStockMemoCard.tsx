import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../api";
import type { MemoLens, StockMemoResponse, StockSignalConflictsResponse } from "../types";
import { tierStyle } from "../utils/format";

interface Props {
  symbol: string;
  onMemoLoaded?: (memo: StockMemoResponse | null) => void;
  onMemoGenerated?: (memo: StockMemoResponse) => void;
}

const LENS_OPTIONS: { id: MemoLens; label: string; hint: string }[] = [
  { id: "balanced", label: "Balanced", hint: "Weighs valuation, fundamentals, technicals & catalysts equally" },
  { id: "core_compounder", label: "Core Compounder", hint: "ROIC, moat durability, multi-year FCF & mid-cycle valuation" },
  { id: "tactical_swing", label: "Tactical Swing", hint: "Trend stack, S/R confluence, RSI-2/ATR & tight stop/target R:R" },
  { id: "event_catalyst", label: "Event / Catalyst", hint: "Earnings, EPS revisions, Form 4s, SEC diffs & direct news" },
];

function pillarCls(stance: string): string {
  if (stance === "bullish") return "bg-emerald-500/15 border-emerald-500/35 text-emerald-300";
  if (stance === "bearish") return "bg-rose-500/15 border-rose-500/35 text-rose-300";
  return "bg-slate-800/80 border-slate-700 text-slate-300";
}

function alignmentCls(alignment: string): string {
  if (alignment === "Conflicted") return "bg-rose-500/15 border-rose-500/40 text-rose-300";
  if (alignment === "Mixed") return "bg-amber-500/15 border-amber-500/40 text-amber-200";
  return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
}

export const AiStockMemoCard: React.FC<Props> = ({
  symbol,
  onMemoLoaded,
  onMemoGenerated,
}) => {
  const mountedRef = useRef(true);
  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;

  const [lens, setLens] = useState<MemoLens>("balanced");
  const [memo, setMemo] = useState<StockMemoResponse | null>(null);
  const [conflicts, setConflicts] = useState<StockSignalConflictsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setConflicts(null);
    api
      .getStockSignalConflicts(symbol)
      .then((res) => {
        if (active && mountedRef.current) setConflicts(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [symbol]);

  useEffect(() => {
    let active = true;
    setMemo(null);
    setError(null);
    api
      .getCachedStockMemo(symbol, lens)
      .then((res) => {
        if (active && mountedRef.current) {
          if (res) setMemo(res);
          if (lens === "balanced") onMemoLoaded?.(res ?? null);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [symbol, lens]);

  const handleGenerate = async (forceRefresh = false) => {
    const reqSymbol = symbol;
    const reqLens = lens;
    setLoading(true);
    setError(null);
    try {
      const res = await api.generateStockMemo(reqSymbol, forceRefresh, reqLens);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setMemo(res);
      if (res.signal_conflicts) setConflicts(res.signal_conflicts);
      if (reqLens === "balanced") {
        onMemoLoaded?.(res);
        onMemoGenerated?.(res);
      }
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setError(err instanceof Error ? err.message : "Failed to generate AI thesis");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setLoading(false);
      }
    }
  };

  const conflictStrip = conflicts ? (
    <div className="rounded-lg bg-slate-950/75 border border-slate-800 px-3 py-2.5 space-y-2 text-[11px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-semibold text-slate-200">
          {conflicts.conflicts.length > 0 ? (
            <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
          ) : (
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
          )}
          <span>Where Signals Disagree</span>
          <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${alignmentCls(conflicts.alignment)}`}>
            {conflicts.alignment} · {conflicts.agreement_score}%
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {conflicts.pillars.map((p) => (
            <span
              key={p.pillar}
              className={`px-1.5 py-0.5 rounded border text-[10px] ${pillarCls(p.stance)}`}
              title={p.detail}
            >
              {p.pillar}: {p.stance === "bullish" ? "▲" : p.stance === "bearish" ? "▼" : "•"}
            </span>
          ))}
        </div>
      </div>
      {conflicts.conflicts.length > 0 && (
        <ul className="space-y-1 text-slate-300 pl-4 list-disc">
          {conflicts.conflicts.map((c, idx) => (
            <li key={idx}>
              <strong className={c.severity === "high" ? "text-rose-300" : "text-amber-200"}>
                {c.pair}:
              </strong>{" "}
              {c.summary}
            </li>
          ))}
        </ul>
      )}
    </div>
  ) : null;

  const lensBar = (
    <div className="flex flex-wrap items-center gap-1">
      {LENS_OPTIONS.map((opt) => (
        <button
          key={opt.id}
          type="button"
          onClick={() => setLens(opt.id)}
          title={opt.hint}
          className={`px-2 py-0.5 rounded-md border text-[10.5px] font-medium transition ${
            lens === opt.id
              ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
              : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
          }`}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );

  if (!memo) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
            <div className="min-w-0">
              <div className="text-xs font-semibold text-slate-100">
                AI Equity Investment Memo for {symbol}
              </div>
              <div className="text-[11px] text-slate-400">
                Pick a strategy lens and synthesize Bull vs Bear thesis, conflicts &amp; entry verdict
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {error && <span className="text-xs text-rose-400">{error}</span>}
            <button
              type="button"
              onClick={() => handleGenerate(false)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
            >
              <Sparkles className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              {loading ? "Synthesizing..." : `Generate ${LENS_OPTIONS.find((l) => l.id === lens)?.label} Memo`}
            </button>
          </div>
        </div>

        {lensBar}
        {conflictStrip}
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Sparkles className="w-4 h-4 text-cyan-400" />
          <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
            AI Investment Memo · {memo.symbol}
          </span>
          <span className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${tierStyle(memo.verdict)}`}>
            {memo.verdict}
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] text-slate-200">
            Conviction: <strong>{memo.conviction}</strong>
          </span>
          <span className="text-[11px] text-slate-500">
            {new Date(memo.generated_at).toLocaleString()}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {error && <span className="text-xs text-rose-400">{error}</span>}
          <button
            type="button"
            onClick={() => handleGenerate(true)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Refreshing..." : "Regenerate"}
          </button>
        </div>
      </div>

      {lensBar}
      {conflictStrip}

      {memo.conflict_reconciliation && (
        <div className="rounded-lg bg-amber-500/10 border border-amber-500/30 px-3 py-2 text-[11.5px] text-amber-100">
          <span className="font-bold text-amber-300 mr-1.5">Conflict Resolution:</span>
          {memo.conflict_reconciliation}
        </div>
      )}

      <p className="text-xs text-slate-200 leading-relaxed">{memo.executive_summary}</p>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
            Bull Case
          </div>
          <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
            {memo.bull_case.map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-rose-400">
            Bear Case &amp; Risks
          </div>
          <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
            {memo.bear_case.map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {memo.catalyst_watch.length > 0 && (
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-amber-400">
              Catalyst Watch
            </div>
            <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
              {memo.catalyst_watch.map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {memo.entry_timing && (
          <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-400">
              Technical Entry Timing
            </div>
            <p className="text-xs text-slate-300 leading-relaxed">{memo.entry_timing}</p>
          </div>
        )}
      </div>
    </div>
  );
};
