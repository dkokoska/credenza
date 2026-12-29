import React, { useEffect, useMemo, useState } from "react";
import { ArrowLeftRight, ExternalLink, Globe, Loader2, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { EcbFxData, EcbFxPairItem } from "../types";

interface Props {
  initialData?: EcbFxData | null;
  compact?: boolean;
  onUpdated?: (data: EcbFxData) => void;
}

function fmtPct(v?: number | null): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}%`;
}

function pctCls(v?: number | null): string {
  if (v === null || v === undefined || !Number.isFinite(v) || Math.abs(v) < 0.01) {
    return "text-slate-400";
  }
  return v > 0 ? "text-emerald-300" : "text-rose-300";
}

function MiniSparkline({ values, inverted }: { values: number[]; inverted: boolean }) {
  if (!Array.isArray(values) || values.length < 2) {
    return <div className="h-6 w-full" />;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(1e-6, max - min);
  const w = 100;
  const h = 24;
  const pts = values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const y = h - 2 - ((v - min) / span) * (h - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const delta = values[values.length - 1] - values[0];
  const usdUp = inverted ? delta < 0 : delta > 0;
  const stroke = Math.abs(delta) < span * 0.03 ? "#94a3b8" : usdUp ? "#38bdf8" : "#d4a853";
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-6 overflow-visible" preserveAspectRatio="none">
      <polyline fill="none" stroke={stroke} strokeWidth="1.75" strokeLinejoin="round" points={pts} />
    </svg>
  );
}

export const EcbFxRatesCard: React.FC<Props> = ({ initialData = null, compact = false, onUpdated }) => {
  const [fxData, setFxData] = useState<EcbFxData | null>(initialData);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [amountStr, setAmountStr] = useState("100");
  const [fromCcy, setFromCcy] = useState("USD");
  const [toCcy, setToCcy] = useState("EUR");

  const activeData = fxData ?? initialData;

  const loadFx = async (force: boolean) => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getEcbFx(force);
      if (res.fx) {
        setFxData(res.fx);
        onUpdated?.(res.fx);
      }
      if (!res.ok && res.error) {
        setError(res.error);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to fetch ECB FX rates.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!initialData && !fxData) {
      void loadFx(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const currencies = useMemo(() => {
    const keys = Object.keys(activeData?.usd_rates || { USD: 1, EUR: 0.94, GBP: 0.78, JPY: 162 });
    return keys.sort((a, b) => (a === "USD" ? -1 : b === "USD" ? 1 : a.localeCompare(b)));
  }, [activeData?.usd_rates]);

  const conversion = useMemo(() => {
    const rates = activeData?.usd_rates;
    const amt = parseFloat(amountStr);
    if (!rates || !Number.isFinite(amt) || amt <= 0) return null;
    const rFrom = rates[fromCcy];
    const rTo = rates[toCcy];
    if (!rFrom || !rTo) return null;
    const cross = rTo / rFrom;
    const out = amt * cross;
    const dec = toCcy === "JPY" ? 2 : 4;
    return {
      rate: cross,
      result: out.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }),
    };
  }, [activeData?.usd_rates, amountStr, fromCcy, toCcy]);

  const handleSwap = () => {
    setFromCcy(toCcy);
    setToCcy(fromCcy);
  };

  const pairs: EcbFxPairItem[] = activeData?.pairs || [];

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Globe className="w-4 h-4 text-cyan-400 shrink-0" />
          <div className="min-w-0">
            <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              ECB Reference FX · Frankfurter (Free · 6h Cache)
            </div>
            <div className="text-[11px] text-slate-400 truncate">
              {activeData
                ? `${activeData.usd_pulse.summary} · As of ${activeData.as_of_date}`
                : "Daily European Central Bank reference rates & 1M USD trend (0 credits)"}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className="px-2 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-[10px] font-semibold text-emerald-300">
            0 cr · Free
          </span>
          {activeData?.source_url && (
            <a
              href={activeData.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-700/80 bg-slate-900/70 text-[10.5px] text-slate-300 hover:text-cyan-200 transition"
              title="Open Frankfurter ECB FX Docs"
            >
              <ExternalLink className="w-3 h-3" />
              ECB
            </a>
          )}
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadFx(Boolean(activeData))}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-[11px] font-semibold disabled:opacity-50 transition"
          >
            {loading ? <Loader2 className="w-3 h-3 animate-spin" /> : <RefreshCw className="w-3 h-3" />}
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3 py-1.5 text-xs text-rose-200">
          {error}
        </div>
      )}

      {pairs.length > 0 && (
        <>
          <div className={`grid ${compact ? "grid-cols-2 lg:grid-cols-4" : "grid-cols-2 sm:grid-cols-4"} gap-2`}>
            {pairs.map((p) => (
              <div
                key={p.pair}
                className="rounded-lg border border-slate-800/90 bg-slate-950/65 px-3 py-2 space-y-1 hover:border-cyan-500/35 transition"
                title={p.name}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[11px] font-bold text-slate-200">{p.pair}</span>
                  <span
                    className={`px-1 py-0.2 rounded text-[9px] font-semibold border ${
                      p.usd_1m_direction === "stronger"
                        ? "bg-sky-500/10 border-sky-500/30 text-sky-300"
                        : p.usd_1m_direction === "weakened"
                        ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                        : "bg-slate-800 border-slate-700 text-slate-400"
                    }`}
                  >
                    {p.usd_1m_direction === "stronger" ? "USD↑" : p.usd_1m_direction === "weakened" ? "USD↓" : "Flat"}
                  </span>
                </div>
                <div className="text-sm font-extrabold text-white tabular-nums">
                  {p.rate.toFixed(p.decimals)}
                </div>
                <MiniSparkline values={p.sparkline} inverted={p.inverted} />
                <div className="flex items-center justify-between text-[9.5px] tabular-nums">
                  <span className={pctCls(p.chg_1d_pct)}>1D {fmtPct(p.chg_1d_pct)}</span>
                  <span className={pctCls(p.chg_1w_pct)}>1W {fmtPct(p.chg_1w_pct)}</span>
                  <span className={pctCls(p.chg_1m_pct)}>1M {fmtPct(p.chg_1m_pct)}</span>
                </div>
              </div>
            ))}
          </div>

          {/* Inline FX Converter */}
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-800/80 bg-slate-950/75 px-3 py-2 text-xs">
            <span className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400 mr-1">
              Convert
            </span>
            <input
              type="number"
              min="0"
              step="any"
              value={amountStr}
              onChange={(e) => setAmountStr(e.target.value)}
              className="w-24 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-white tabular-nums focus:outline-none focus:border-cyan-400"
              aria-label="FX amount"
            />
            <select
              value={fromCcy}
              onChange={(e) => setFromCcy(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
              aria-label="Source currency"
            >
              {currencies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleSwap}
              title="Swap currencies"
              className="p-1 rounded border border-slate-700 bg-slate-900 text-slate-300 hover:text-cyan-300 hover:border-cyan-500/40 transition"
            >
              <ArrowLeftRight className="w-3.5 h-3.5" />
            </button>
            <select
              value={toCcy}
              onChange={(e) => setToCcy(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
              aria-label="Target currency"
            >
              {currencies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <span className="text-slate-500">=</span>
            <span className="font-bold text-amber-300 tabular-nums text-sm">
              {conversion ? `${conversion.result} ${toCcy}` : "—"}
            </span>
            {conversion && (
              <span className="text-[10px] text-slate-500 tabular-nums ml-auto">
                1 {fromCcy} = {conversion.rate.toFixed(toCcy === "JPY" ? 3 : 5)} {toCcy}
              </span>
            )}
          </div>
        </>
      )}

      {!pairs.length && !loading && !error && (
        <div className="text-xs text-slate-500 py-1">
          Click <strong className="text-slate-300">Refresh</strong> to load ECB reference FX rates from Frankfurter (free).
        </div>
      )}
    </div>
  );
};
