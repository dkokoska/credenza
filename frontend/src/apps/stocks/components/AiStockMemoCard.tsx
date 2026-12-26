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
  { id: "committee", label: "3-Voice Committee", hint: "Buffett vs. Graham vs. Short-Seller debate & vote" },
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

interface InFlightMemoEntry {
  startedAt: number;
  promise: Promise<StockMemoResponse>;
  result?: StockMemoResponse;
  error?: string;
  settled: boolean;
  listeners: Set<() => void>;
}

const IN_FLIGHT_MEMOS = new Map<string, InFlightMemoEntry>();
const LAST_MEMO_ERRORS = new Map<string, string>();
const MAX_MEMO_ERROR_ENTRIES = 50;

function memoKey(symbol: string, lens: MemoLens): string {
  return `${symbol.trim().toUpperCase()}:${lens}`;
}

function startOrJoinMemoSynthesis(
  symbol: string,
  lens: MemoLens,
  forceRefresh: boolean
): InFlightMemoEntry {
  const key = memoKey(symbol, lens);
  const existing = IN_FLIGHT_MEMOS.get(key);
  if (existing && !existing.settled) {
    return existing;
  }
  LAST_MEMO_ERRORS.delete(key);
  const entry: InFlightMemoEntry = {
    startedAt: Date.now(),
    promise: api.generateStockMemo(symbol, forceRefresh, lens),
    settled: false,
    listeners: new Set(),
  };
  IN_FLIGHT_MEMOS.set(key, entry);
  entry.promise
    .then((res) => {
      entry.result = res;
    })
    .catch((err) => {
      const msg = err instanceof Error ? err.message : "Failed to generate AI thesis";
      entry.error = msg;
      if (LAST_MEMO_ERRORS.size >= MAX_MEMO_ERROR_ENTRIES && !LAST_MEMO_ERRORS.has(key)) {
        const oldestKey = LAST_MEMO_ERRORS.keys().next().value;
        if (oldestKey !== undefined) LAST_MEMO_ERRORS.delete(oldestKey);
      }
      LAST_MEMO_ERRORS.set(key, msg);
    })
    .finally(() => {
      entry.settled = true;
      if (IN_FLIGHT_MEMOS.get(key) === entry) {
        IN_FLIGHT_MEMOS.delete(key);
      }
      entry.listeners.forEach((fn) => fn());
      entry.listeners.clear();
    });
  return entry;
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
  const lensRef = useRef<MemoLens>(lens);
  lensRef.current = lens;
  const [memo, setMemo] = useState<StockMemoResponse | null>(null);
  const [conflicts, setConflicts] = useState<StockSignalConflictsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(() =>
    IN_FLIGHT_MEMOS.has(memoKey(symbol, "balanced"))
  );
  const [startedAtMs, setStartedAtMs] = useState<number | null>(
    () => IN_FLIGHT_MEMOS.get(memoKey(symbol, "balanced"))?.startedAt ?? null
  );
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const [error, setError] = useState<string | null>(null);
  const onMemoLoadedRef = useRef(onMemoLoaded);
  onMemoLoadedRef.current = onMemoLoaded;
  const onMemoGeneratedRef = useRef(onMemoGenerated);
  onMemoGeneratedRef.current = onMemoGenerated;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!loading || startedAtMs == null) {
      setElapsedSec(0);
      return;
    }
    const tick = () => {
      setElapsedSec(Math.max(0, Math.floor((Date.now() - startedAtMs) / 1000)));
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [loading, startedAtMs]);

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
    let pollTimer: number | null = null;
    let unsubInFlight: (() => void) | null = null;
    const key = memoKey(symbol, lens);
    const reqSymbol = symbol;
    const reqLens = lens;

    setMemo(null);
    setError(LAST_MEMO_ERRORS.get(key) ?? null);

    const attachInFlight = (entry: InFlightMemoEntry) => {
      setLoading(true);
      setStartedAtMs(entry.startedAt);
      const onSettled = () => {
        if (!active || !mountedRef.current) return;
        if (symbolRef.current !== reqSymbol || lensRef.current !== reqLens) return;
        setLoading(false);
        setStartedAtMs(null);
        if (entry.result) {
          setError(null);
          setMemo(entry.result);
          if (entry.result.signal_conflicts) setConflicts(entry.result.signal_conflicts);
          if (reqLens === "balanced") {
            onMemoLoadedRef.current?.(entry.result);
            onMemoGeneratedRef.current?.(entry.result);
          }
        } else if (entry.error) {
          setError(entry.error);
        }
      };
      if (entry.settled) {
        onSettled();
        return;
      }
      entry.listeners.add(onSettled);
      unsubInFlight = () => {
        entry.listeners.delete(onSettled);
      };
    };

    const existing = IN_FLIGHT_MEMOS.get(key);
    if (existing && !existing.settled) {
      attachInFlight(existing);
    } else {
      setLoading(false);
      setStartedAtMs(null);
      api
        .getStockMemoStatus(reqSymbol, reqLens)
        .then((st) => {
          if (!active || !mountedRef.current) return;
          if (symbolRef.current !== reqSymbol || lensRef.current !== reqLens) return;
          if (!st?.running) return;
          setLoading(true);
          setStartedAtMs(Date.now() - Math.max(0, st.elapsed_sec ?? 0) * 1000);
          const poll = () => {
            pollTimer = window.setTimeout(() => {
              api
                .getStockMemoStatus(reqSymbol, reqLens)
                .then((nextSt) => {
                  if (!active || !mountedRef.current) return;
                  if (symbolRef.current !== reqSymbol || lensRef.current !== reqLens) return;
                  if (nextSt?.running) {
                    poll();
                    return;
                  }
                  setLoading(false);
                  setStartedAtMs(null);
                  api
                    .getCachedStockMemo(reqSymbol, reqLens)
                    .then((fresh) => {
                      if (!active || !mountedRef.current) return;
                      if (symbolRef.current !== reqSymbol || lensRef.current !== reqLens) return;
                      if (fresh) {
                        setMemo(fresh);
                        if (fresh.signal_conflicts) setConflicts(fresh.signal_conflicts);
                        if (reqLens === "balanced") {
                          onMemoLoadedRef.current?.(fresh);
                          onMemoGeneratedRef.current?.(fresh);
                        }
                      }
                    })
                    .catch(() => {});
                })
                .catch(() => {
                  if (active && mountedRef.current) poll();
                });
            }, 2500);
          };
          poll();
        })
        .catch(() => {});
    }

    api
      .getCachedStockMemo(reqSymbol, reqLens)
      .then((res) => {
        if (active && mountedRef.current && symbolRef.current === reqSymbol && lensRef.current === reqLens) {
          if (res) setMemo((prev) => prev ?? res);
          if (reqLens === "balanced") onMemoLoadedRef.current?.(res ?? null);
        }
      })
      .catch(() => {});

    return () => {
      active = false;
      if (unsubInFlight) unsubInFlight();
      if (pollTimer !== null) window.clearTimeout(pollTimer);
    };
  }, [symbol, lens]);

  const handleGenerate = (forceRefresh = false) => {
    const reqSymbol = symbol;
    const reqLens = lens;
    const entry = startOrJoinMemoSynthesis(reqSymbol, reqLens, forceRefresh);
    setError(null);
    setLoading(true);
    setStartedAtMs(entry.startedAt);
    const onSettled = () => {
      if (!mountedRef.current) return;
      if (symbolRef.current !== reqSymbol || lensRef.current !== reqLens) return;
      setLoading(false);
      setStartedAtMs(null);
      if (entry.result) {
        setMemo(entry.result);
        if (entry.result.signal_conflicts) setConflicts(entry.result.signal_conflicts);
        if (reqLens === "balanced") {
          onMemoLoadedRef.current?.(entry.result);
          onMemoGeneratedRef.current?.(entry.result);
        }
      } else if (entry.error) {
        setError(entry.error);
      }
    };
    if (entry.settled) {
      onSettled();
    } else {
      entry.listeners.add(onSettled);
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
            {loading && (
              <span className="text-[10.5px] text-cyan-300/80 hidden sm:inline">
                Runs in background — safe to navigate away
              </span>
            )}
            <button
              type="button"
              onClick={() => handleGenerate(false)}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition tabular-nums"
            >
              <Sparkles className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              {loading
                ? `Synthesizing...${elapsedSec > 0 ? ` ${elapsedSec}s` : ""}`
                : `Generate ${LENS_OPTIONS.find((l) => l.id === lens)?.label} Memo`}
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
          {loading && (
            <span className="text-[10.5px] text-cyan-300/80 hidden sm:inline">
              Safe to navigate away
            </span>
          )}
          <button
            type="button"
            onClick={() => handleGenerate(true)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 disabled:opacity-50 tabular-nums"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            {loading ? `Refreshing...${elapsedSec > 0 ? ` ${elapsedSec}s` : ""}` : "Regenerate"}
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
