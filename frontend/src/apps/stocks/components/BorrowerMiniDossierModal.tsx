import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  Cpu,
  Database,
  ExternalLink,
  FileText,
  Landmark,
  Loader2,
  RefreshCw,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import type { AiCreditBorrowerDetailResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  slug: string | null;
  onClose: () => void;
  onNavigateHash?: (hash: string) => void;
  onBorrowerChanged?: () => void;
}

function fmtUsdM(v?: number | null): string {
  if (v == null) return "—";
  const abs = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (abs >= 1000) return `${sign}$${(abs / 1000).toFixed(2)}B`;
  return `${sign}$${abs.toFixed(1)}M`;
}

function bucketBadge(bucket: string): { cls: string; label: string; icon: React.ReactNode } {
  if (bucket === "gpu_neocloud") {
    return {
      cls: "bg-amber-500/15 border-amber-500/40 text-amber-300",
      label: "GPU Neocloud",
      icon: <Cpu className="w-3 h-3" />,
    };
  }
  if (bucket === "dc_infra_jv") {
    return {
      cls: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
      label: "Data Center JV",
      icon: <Building2 className="w-3 h-3" />,
    };
  }
  return {
    cls: "bg-cyan-500/15 border-cyan-500/40 text-cyan-300",
    label: "ARR Software",
    icon: <Database className="w-3 h-3" />,
  };
}

export const BorrowerMiniDossierModal: React.FC<Props> = ({ slug, onClose, onNavigateHash, onBorrowerChanged }) => {
  const [data, setData] = useState<AiCreditBorrowerDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadBorrower = useCallback(async (targetSlug: string, forceRefresh = false) => {
    if (forceRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await api.getAiCreditBorrower(targetSlug, forceRefresh);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load borrower dossier");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    if (!slug) {
      setData(null);
      setError(null);
      return;
    }
    void loadBorrower(slug, false);
  }, [slug, loadBorrower]);

  useEffect(() => {
    if (!slug) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [slug, onClose]);

  const jumpStock = useCallback(
    (ticker?: string | null) => {
      if (!ticker) return;
      onClose();
      const hash = `#/stocks/${encodeURIComponent(ticker)}`;
      if (onNavigateHash) onNavigateHash(hash);
      else window.location.hash = hash;
    },
    [onClose, onNavigateHash]
  );

  const handleRemove = useCallback(async () => {
    if (!slug || !data?.is_custom) return;
    setRemoving(true);
    try {
      await api.deleteCustomAiCreditBorrower(slug);
      onBorrowerChanged?.();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove borrower");
    } finally {
      setRemoving(false);
    }
  }, [slug, data?.is_custom, onBorrowerChanged, onClose]);

  if (!slug) return null;

  const bk = bucketBadge(data?.bucket || "arr_software");

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-sm flex items-center justify-center p-2 sm:p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Borrower Mini Stock Detail"
    >
      <div
        className="w-full max-w-4xl max-h-[90vh] overflow-y-auto rounded-2xl border border-slate-700 bg-[#070d19] shadow-[0_24px_80px_rgba(0,0,0,0.85)]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="sticky top-0 z-10 flex flex-wrap items-start justify-between gap-3 px-4 py-3 border-b border-slate-800 bg-[#070d19]/95 backdrop-blur">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base sm:text-lg font-black text-slate-100 leading-tight">
                {data?.name || slug}
              </h2>
              {data && (
                <>
                  <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[10px] font-bold text-slate-200">
                    {data.status_badge}
                  </span>
                  {data.is_custom && (
                    <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/40 text-[10px] font-bold text-emerald-300">
                      Custom
                    </span>
                  )}
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-bold ${bk.cls}`}>
                    {bk.icon}
                    {bk.label}
                  </span>
                </>
              )}
            </div>
            {data && (
              <div className="text-[11px] text-slate-400">
                {data.hq} · Est. {data.founded} · CEO {data.ceo}
              </div>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {data?.ticker && (data.ticker === "CRWV" || data.ticker === "APLD" || data.ticker === "ORCL") && (
              <button
                type="button"
                onClick={() => jumpStock(data.ticker)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-[11px] font-semibold"
              >
                Full Stock Detail ({data.ticker}) →
              </button>
            )}
            {data?.is_custom && (
              <button
                type="button"
                onClick={() => void handleRemove()}
                disabled={removing}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-[11px] font-semibold disabled:opacity-50"
              >
                <Trash2 className="w-3 h-3" />
                Remove
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadBorrower(slug, true)}
              disabled={refreshing || loading}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-[11px] font-semibold disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300"
              aria-label="Close"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="p-4 space-y-4">
          {loading && !data && (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-slate-300">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              Loading mini dossier (ownership, valuation, SEC XBRL &amp; BDC marks)...
            </div>
          )}

          {error && !data && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200">
              {error}
            </div>
          )}

          {data && (
            <>
              <p className="text-xs text-slate-300 leading-relaxed">{data.summary}</p>

              {/* 5-Tile Mini Stock Detail KPI Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
                <div className="rounded-xl border border-slate-800 bg-[#0b1324] px-3 py-2">
                  <InfoTooltip
                    title="Valuation / Market Cap"
                    summary="Latest disclosed private post-money round valuation (or live public share price for listed companies)."
                    why="Equity cushion absorbs losses before senior credit lenders ever take a haircut."
                  >
                    <div className="text-[10px] uppercase tracking-wide text-slate-400">Valuation</div>
                  </InfoTooltip>
                  <div className="text-sm font-black text-slate-100 tabular-nums mt-0.5">
                    {data.latest_valuation_b != null
                      ? `$${data.latest_valuation_b >= 1000 ? `${(data.latest_valuation_b / 1000).toFixed(2)}T` : `${data.latest_valuation_b.toFixed(1)}B`}`
                      : data.credit_metrics.live_price != null
                      ? `$${data.credit_metrics.live_price.toFixed(2)}`
                      : "Public"}
                  </div>
                  <div className="text-[9.5px] text-slate-500 truncate">
                    {data.credit_metrics.ev_to_arr_x != null
                      ? `${data.credit_metrics.ev_to_arr_x}x ARR`
                      : data.credit_metrics.live_ret_3m_pct != null
                      ? `${data.credit_metrics.live_ret_3m_pct >= 0 ? "+" : ""}${data.credit_metrics.live_ret_3m_pct.toFixed(1)}% 3M`
                      : data.status_badge}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-[#0b1324] px-3 py-2">
                  <InfoTooltip
                    title="Revenue / ARR Run-Rate"
                    summary="Annualized Recurring Revenue (software) or annualized run-rate sales from disclosed reports / SEC 10-Q filings."
                    why="Primary repayment engine backing ARR term loans like Databricks."
                  >
                    <div className="text-[10px] uppercase tracking-wide text-slate-400">Revenue / ARR</div>
                  </InfoTooltip>
                  <div className="text-sm font-black text-cyan-200 tabular-nums mt-0.5">
                    {data.arr_or_rev_b != null ? `$${data.arr_or_rev_b.toFixed(1)}B` : "Private"}
                  </div>
                  <div className="text-[9.5px] text-slate-500 truncate">{data.ndr_note}</div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-[#0b1324] px-3 py-2">
                  <InfoTooltip
                    title="Tracked Credit Facilities"
                    summary="Sum of major private credit loans, DDTLs, revolvers, and JV debt tracked for this borrower in Credenza's ledger."
                    why="Measures total debt scale sitting ahead of equity."
                  >
                    <div className="text-[10px] uppercase tracking-wide text-slate-400">Tracked Debt</div>
                  </InfoTooltip>
                  <div className="text-sm font-black text-amber-200 tabular-nums mt-0.5">
                    ${data.credit_metrics.tracked_debt_b.toFixed(2)}B
                  </div>
                  <div className="text-[9.5px] text-slate-500 truncate">
                    {data.deals.length} {data.deals.length === 1 ? "facility" : "facilities"}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-[#0b1324] px-3 py-2">
                  <InfoTooltip
                    title="Debt / Valuation (LTV) & Debt / ARR"
                    summary="Compares tracked debt against equity value (Loan-to-Value) and annual revenue."
                    ideal="<10% LTV and <1.5x Debt/ARR indicates fortress equity cushion."
                    why="Databricks at ~3% LTV vs. high-leverage neoclouds explains why software spreads stay tighter."
                  >
                    <div className="text-[10px] uppercase tracking-wide text-slate-400">Debt / Val (LTV)</div>
                  </InfoTooltip>
                  <div className="text-sm font-black text-emerald-300 tabular-nums mt-0.5">
                    {data.credit_metrics.debt_to_valuation_pct != null
                      ? `${data.credit_metrics.debt_to_valuation_pct.toFixed(1)}%`
                      : data.credit_metrics.debt_to_arr_x != null
                      ? `${data.credit_metrics.debt_to_arr_x.toFixed(2)}x ARR`
                      : "—"}
                  </div>
                  <div className="text-[9.5px] text-slate-500 truncate">
                    {data.credit_metrics.debt_to_arr_x != null
                      ? `${data.credit_metrics.debt_to_arr_x.toFixed(2)}x Debt/ARR`
                      : "Equity cushion"}
                  </div>
                </div>

                <div className="rounded-xl border border-slate-800 bg-[#0b1324] px-3 py-2 col-span-2 sm:col-span-1">
                  <InfoTooltip
                    title="Free Cash Flow Profile"
                    summary="Whether the business generates surplus cash after CapEx or still relies on external equity/debt rounds."
                    why="Positive FCF (Databricks) lets a borrower service interest from operations rather than raising fresh capital."
                  >
                    <div className="text-[10px] uppercase tracking-wide text-slate-400">FCF Profile</div>
                  </InfoTooltip>
                  <div className="text-xs font-black text-slate-100 mt-1 leading-tight">
                    {data.fcf_status}
                  </div>
                  <div className="text-[9.5px] text-slate-500 truncate mt-0.5">
                    {data.credit_metrics.median_mark_cents != null
                      ? `10-Q Mark: ${data.credit_metrics.median_mark_cents.toFixed(1)}¢/$`
                      : "No BDC mark parsed"}
                  </div>
                </div>
              </div>

              {/* Valuation & ARR Chart */}
              {data.valuation_history.length >= 2 && (
                <div className="rounded-xl border border-slate-800 bg-[#091122]/90 p-3.5 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-bold uppercase tracking-wider text-slate-100">
                      Valuation Progression ($B)
                    </span>
                    <span className="text-[10.5px] text-slate-400">{data.valuation_note}</span>
                  </div>
                  <div className="h-36 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={data.valuation_history} margin={{ top: 6, right: 10, left: 0, bottom: 0 }}>
                        <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={false} tickLine={false} />
                        <YAxis tick={{ fill: "#64748b", fontSize: 10 }} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}B`} width={48} />
                        <Tooltip
                          contentStyle={{
                            background: "#0b1220",
                            border: "1px solid #334155",
                            borderRadius: 8,
                            fontSize: 11,
                          }}
                          formatter={(val: unknown, _name: unknown, props: { payload?: { label?: string; arr_b?: number | null } }) => [
                            `$${Number(val).toFixed(1)}B${props?.payload?.arr_b ? ` · ARR $${props.payload.arr_b}B` : ""}`,
                            props?.payload?.label || "Valuation",
                          ]}
                        />
                        <Area
                          type="monotone"
                          dataKey="valuation_b"
                          stroke="#22d3ee"
                          strokeWidth={2}
                          fill="#22d3ee"
                          fillOpacity={0.14}
                          isAnimationActive={false}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {/* Income Statement & Operating Profile */}
              <div className="rounded-xl border border-slate-800 bg-[#091122]/90 p-3.5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-100">
                    <FileText className="w-3.5 h-3.5 text-cyan-300" />
                    {data.xbrl_quarters.length > 0
                      ? "Live SEC EDGAR XBRL Quarterly Income Statement"
                      : "Disclosed Financials & Operating Profile"}
                  </div>
                  {data.bs_period_end && (
                    <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
                      <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 font-mono text-emerald-300">
                        Cash: {fmtUsdM(data.cash_m)}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 font-mono text-amber-300">
                        LT Debt: {fmtUsdM(data.long_term_debt_m)}
                      </span>
                    </div>
                  )}
                </div>

                {data.xbrl_quarters.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wide text-slate-400 text-left">
                          <th className="py-1.5 pr-2">Quarter End</th>
                          <th className="py-1.5 px-2">Form</th>
                          <th className="py-1.5 px-2 text-right">Revenue</th>
                          <th className="py-1.5 px-2 text-right">Operating Inc</th>
                          <th className="py-1.5 px-2 text-right">Op Margin</th>
                          <th className="py-1.5 pl-2 text-right">Net Income</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {data.xbrl_quarters.map((q) => (
                          <tr key={q.period_end}>
                            <td className="py-1.5 pr-2 font-mono text-slate-200">{q.period_end}</td>
                            <td className="py-1.5 px-2 font-mono text-[10.5px] text-slate-400">{q.form}</td>
                            <td className="py-1.5 px-2 text-right font-mono tabular-nums text-slate-100">
                              {fmtUsdM(q.revenue_m)}
                            </td>
                            <td className={`py-1.5 px-2 text-right font-mono tabular-nums ${(q.operating_income_m ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                              {fmtUsdM(q.operating_income_m)}
                            </td>
                            <td className="py-1.5 px-2 text-right font-mono tabular-nums text-slate-300">
                              {q.operating_margin_pct != null ? `${q.operating_margin_pct.toFixed(1)}%` : "—"}
                            </td>
                            <td className={`py-1.5 pl-2 text-right font-mono tabular-nums ${(q.net_income_m ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                              {fmtUsdM(q.net_income_m)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="rounded-lg border border-slate-800/80 bg-[#080e1c] px-3 py-2 text-[11px] text-slate-400">
                    Private companies do not file public quarterly GAAP income statements (10-Q/10-K). Metrics below synthesize disclosed press/investor-round figures.
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px]">
                  <div className="rounded-lg border border-slate-800/80 bg-[#080e1c] p-2.5 space-y-1">
                    <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">Run-Rate &amp; Margins</div>
                    <div className="text-slate-100 font-semibold">{data.arr_label}</div>
                    <div className="text-slate-400">{data.gross_margin_note}</div>
                  </div>
                  <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/[0.06] p-2.5 space-y-1">
                    <div className="text-[10px] uppercase tracking-wide text-cyan-300 font-semibold">Why Credit Lenders Care</div>
                    <div className="text-slate-200 leading-relaxed">{data.why_credit_cares}</div>
                  </div>
                </div>
              </div>

              {/* Who Owns It (Ownership, Investors & SEC Form D) */}
              <div className="rounded-xl border border-slate-800 bg-[#091122]/90 p-3.5 space-y-2.5">
                <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-100">
                  <Users className="w-3.5 h-3.5 text-emerald-300" />
                  Who Owns It (Cap Table &amp; Strategic Backers)
                </div>
                <p className="text-[11px] text-slate-300 leading-relaxed">{data.ownership_note}</p>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[11px]">
                  <div className="space-y-1.5">
                    <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">
                      Lead / Institutional Investors
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {data.lead_investors.map((inv) => (
                        <span key={inv} className="px-2 py-0.5 rounded-full bg-slate-800/90 border border-slate-700 text-slate-200 text-[10.5px]">
                          {inv}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">
                      Strategic Backers &amp; Anchors
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {data.strategic_backers.map((sb) => (
                        <span key={sb} className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[10.5px]">
                          {sb}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>

                {data.form_d_filings.length > 0 && (
                  <div className="pt-2 border-t border-slate-800/80 space-y-1.5">
                    <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">
                      Live SEC Form D / Co-Invest SPV Filings
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                      {data.form_d_filings.map((fd) => (
                        <a
                          key={`${fd.cik}-${fd.file_date}`}
                          href={fd.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center justify-between gap-2 rounded-lg bg-[#080e1c] hover:bg-slate-800/80 border border-slate-800 px-2.5 py-1.5 text-[10.5px]"
                        >
                          <span className="truncate text-slate-200">{fd.entity_name}</span>
                          <span className="inline-flex items-center gap-1 font-mono text-cyan-300 shrink-0">
                            {fd.form} · {fd.file_date} <ExternalLink className="w-2.5 h-2.5" />
                          </span>
                        </a>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Credit Stack & Live 10-Q Marks */}
              {(data.deals.length > 0 || data.bdc_marks.length > 0) && (
                <div className="rounded-xl border border-slate-800 bg-[#091122]/90 p-3.5 space-y-2.5">
                  <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-100">
                    <Landmark className="w-3.5 h-3.5 text-amber-300" />
                    Credit Facilities &amp; Audited BDC 10-Q Marks
                  </div>

                  {data.deals.length > 0 && (
                    <div className="space-y-1.5">
                      {data.deals.map((d) => (
                        <div key={d.id} className="rounded-lg border border-slate-800/80 bg-[#080e1c] p-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <div className="min-w-0">
                            <div className="font-bold text-slate-100">
                              {d.borrower} · <span className="text-cyan-300 font-mono">${d.size_b.toFixed(2)}B</span>
                            </div>
                            <div className="text-slate-400">
                              {d.structure} · {d.date} → {d.maturity} · {d.lead_lenders.join(", ")}
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="font-mono text-slate-200">{d.pricing_label}</div>
                            {d.est_all_in_yield_pct != null && (
                              <div className="text-[10px] text-cyan-300">~{d.est_all_in_yield_pct.toFixed(2)}% all-in</div>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {data.bdc_marks.length > 0 && (
                    <div className="overflow-x-auto pt-1">
                      <table className="w-full text-[11px]">
                        <thead>
                          <tr className="border-b border-slate-800 text-[9.5px] uppercase text-slate-400 text-left">
                            <th className="py-1 pr-2">BDC / Fund</th>
                            <th className="py-1 px-2">Spread / Rate</th>
                            <th className="py-1 px-2">Maturity</th>
                            <th className="py-1 px-2 text-right">FV ($M)</th>
                            <th className="py-1 px-2 text-right">Mark</th>
                            <th className="py-1 pl-2 text-right">10-Q</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {data.bdc_marks.map((m, i) => (
                            <tr key={`${m.fund_name}-${i}`}>
                              <td className="py-1.5 pr-2 text-slate-200 truncate max-w-[200px]">{m.fund_name}</td>
                              <td className="py-1.5 px-2 font-mono text-slate-300">{m.spread_label || "—"}</td>
                              <td className="py-1.5 px-2 font-mono text-slate-400">{m.maturity || "—"}</td>
                              <td className="py-1.5 px-2 text-right font-mono text-slate-100">${(m.fair_value_k / 1000).toFixed(2)}</td>
                              <td className={`py-1.5 px-2 text-right font-mono font-bold ${m.mark_to_par_cents >= 97.5 ? "text-emerald-300" : "text-amber-300"}`}>
                                {m.mark_to_par_cents.toFixed(1)}¢
                              </td>
                              <td className="py-1.5 pl-2 text-right">
                                <a href={m.filing_url} target="_blank" rel="noopener noreferrer" className="text-cyan-300 inline-flex items-center gap-0.5 hover:underline">
                                  {m.form} <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
