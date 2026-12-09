import React, { useEffect, useRef, useState } from "react";
import { RefreshCw, Sparkles } from "lucide-react";
import { api } from "../api";
import type { StockMemoResponse } from "../types";
import { tierStyle } from "../utils/format";

interface Props {
  symbol: string;
  onMemoLoaded?: (memo: StockMemoResponse | null) => void;
  onMemoGenerated?: (memo: StockMemoResponse) => void;
}

export const AiStockMemoCard: React.FC<Props> = ({
  symbol,
  onMemoLoaded,
  onMemoGenerated,
}) => {
  const mountedRef = useRef(true);
  const symbolRef = useRef(symbol);
  symbolRef.current = symbol;

  const [memo, setMemo] = useState<StockMemoResponse | null>(null);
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
    setMemo(null);
    setError(null);
    api
      .getCachedStockMemo(symbol)
      .then((res) => {
        if (active && mountedRef.current) {
          if (res) setMemo(res);
          onMemoLoaded?.(res ?? null);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [symbol]);

  const handleGenerate = async (forceRefresh = false) => {
    const reqSymbol = symbol;
    setLoading(true);
    setError(null);
    try {
      const res = await api.generateStockMemo(reqSymbol, forceRefresh);
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setMemo(res);
      onMemoLoaded?.(res);
      onMemoGenerated?.(res);
    } catch (err) {
      if (!mountedRef.current || symbolRef.current !== reqSymbol) return;
      setError(err instanceof Error ? err.message : "Failed to generate AI thesis");
    } finally {
      if (mountedRef.current && symbolRef.current === reqSymbol) {
        setLoading(false);
      }
    }
  };

  if (!memo) {
    return (
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
          <div>
            <div className="text-xs font-semibold text-slate-100">
              AI Equity Investment Memo for {symbol}
            </div>
            <div className="text-[11px] text-slate-400">
              Generate Bull vs Bear thesis, catalyst watch, and technical entry verdict via Gemini
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {error && <span className="text-xs text-rose-400">{error}</span>}
          <button
            type="button"
            onClick={() => handleGenerate(false)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-300 text-xs font-semibold disabled:opacity-50 transition"
          >
            <Sparkles className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Synthesizing Memo..." : "Generate AI Investment Memo"}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-4">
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
            Bear Case & Risks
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
