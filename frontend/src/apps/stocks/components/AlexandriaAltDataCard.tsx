import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  ExternalLink,
  Landmark,
  Loader2,
  Sparkles,
  Target,
  TrendingUp,
  Zap,
} from "lucide-react";
import { api } from "../api";
import type { TickerAltDataResponse } from "../types";

interface Props {
  symbol: string;
}

type AltTab = "targets" | "institutions" | "congress" | "benzinga";

function fmtUsdCompact(val?: number | null): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  if (abs >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  if (abs >= 1e3) return `$${(val / 1e3).toFixed(0)}K`;
  return `$${val.toFixed(0)}`;
}

function fmtSharesCompact(val?: number | null): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  const sign = val > 0 ? "+" : "";
  if (abs >= 1e6) return `${sign}${(val / 1e6).toFixed(2)}M`;
  if (abs >= 1e3) return `${sign}${(val / 1e3).toFixed(1)}K`;
  return `${sign}${val.toFixed(0)}`;
}

export const AlexandriaAltDataCard: React.FC<Props> = ({ symbol }) => {
  const [data, setData] = useState<TickerAltDataResponse | null>(null);
  const [loadingCache, setLoadingCache] = useState(false);
  const [busySection, setBusySection] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<AltTab>("targets");
  const [statusError, setStatusError] = useState<string | null>(null);

  // Load 0-credit cached data on mount / symbol change
  useEffect(() => {
    let active = true;
    setLoadingCache(true);
    setStatusError(null);
    void api
      .getTickerAltData(symbol)
      .then((res) => {
        if (!active) return;
        setData(res);
        if (res.targets) setActiveTab("targets");
        else if (res.institutions) setActiveTab("institutions");
        else if (res.congress) setActiveTab("congress");
        else if (res.benzinga_wiims || res.benzinga_ratings) setActiveTab("benzinga");
      })
      .catch(() => {
        if (active) setData(null);
      })
      .finally(() => {
        if (active) setLoadingCache(false);
      });
    return () => {
      active = false;
    };
  }, [symbol]);

  const fetchSections = useCallback(
    async (sections: string[], keyLabel: string, force = false, switchTab?: AltTab) => {
      setBusySection(keyLabel);
      setStatusError(null);
      try {
        const res = await api.fetchTickerAltData(symbol, sections, force);
        setData(res);
        if (switchTab) setActiveTab(switchTab);
        const errs = Object.values(res.errors || {}).filter(Boolean);
        if (errs.length > 0) {
          setStatusError(errs.join(" · "));
        }
      } catch (err) {
        setStatusError(err instanceof Error ? err.message : "Alexandria lookup failed.");
      } finally {
        setBusySection(null);
      }
    },
    [symbol]
  );

  const budget = data?.budget;
  const hasAny = Boolean(
    data?.congress ||
      data?.institutions ||
      data?.targets ||
      data?.benzinga_wiims ||
      data?.benzinga_ratings
  );

  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 space-y-3">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-slate-100">
              Alt-Data &amp; Street Intel (Alexandria)
            </h3>
            <p className="text-[11px] text-slate-400">
              On-demand Quiver Quantitative (13F 7d cache · Targets/Congress 24h cache) &amp; click-only Benzinga catalysts
            </p>
          </div>
        </div>
        {budget && (
          <div className="flex items-center gap-1.5 text-[10.5px] tabular-nums">
            <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-300">
              {budget.daily_used}/{budget.daily_cap} cr today
            </span>
            {typeof budget.team_remaining_credits === "number" && (
              <span className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-slate-500">
                {budget.team_remaining_credits.toLocaleString()} left
              </span>
            )}
          </div>
        )}
      </div>

      {/* Action Toolbar */}
      <div className="flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          disabled={busySection !== null}
          onClick={() =>
            void fetchSections(["targets", "institutions", "congress"], "quiver_pack", false, "targets")
          }
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 text-xs font-semibold disabled:opacity-50 transition"
        >
          {busySection === "quiver_pack" ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Sparkles className="w-3.5 h-3.5" />
          )}
          Quiver Pack (15 cr)
        </button>

        <button
          type="button"
          disabled={busySection !== null}
          onClick={() => void fetchSections(["targets"], "targets", Boolean(data?.targets), "targets")}
          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-slate-700 bg-slate-950/80 hover:border-cyan-500/40 text-slate-300 hover:text-cyan-200 text-[11px] font-medium disabled:opacity-50 transition"
        >
          <Target className="w-3 h-3" />
          Targets · 5cr
        </button>

        <button
          type="button"
          disabled={busySection !== null}
          onClick={() =>
            void fetchSections(["institutions"], "institutions", Boolean(data?.institutions), "institutions")
          }
          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-slate-700 bg-slate-950/80 hover:border-cyan-500/40 text-slate-300 hover:text-cyan-200 text-[11px] font-medium disabled:opacity-50 transition"
        >
          <Building2 className="w-3 h-3" />
          13F · 5cr
        </button>

        <button
          type="button"
          disabled={busySection !== null}
          onClick={() => void fetchSections(["congress"], "congress", Boolean(data?.congress), "congress")}
          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg border border-slate-700 bg-slate-950/80 hover:border-cyan-500/40 text-slate-300 hover:text-cyan-200 text-[11px] font-medium disabled:opacity-50 transition"
        >
          <Landmark className="w-3 h-3" />
          Congress · 5cr
        </button>

        <span className="h-4 w-px bg-slate-800 mx-0.5 hidden sm:inline-block" />

        <button
          type="button"
          disabled={busySection !== null}
          onClick={() =>
            void fetchSections(["benzinga_wiims"], "wiims", Boolean(data?.benzinga_wiims), "benzinga")
          }
          title="Click-only Benzinga Why Is It Moving (45 Firecrawl credits, 12h cache)"
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/12 hover:bg-amber-500/20 text-amber-200 text-[11px] font-semibold disabled:opacity-50 transition"
        >
          {busySection === "wiims" ? (
            <Loader2 className="w-3 h-3 animate-spin" />
          ) : (
            <Zap className="w-3 h-3" />
          )}
          Why Moving? (45 cr)
        </button>

        <button
          type="button"
          disabled={busySection !== null}
          onClick={() =>
            void fetchSections(["benzinga_ratings"], "ratings", Boolean(data?.benzinga_ratings), "benzinga")
          }
          title="Click-only Benzinga Analyst Ratings (30 Firecrawl credits, 12h cache)"
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-amber-500/35 bg-amber-500/10 hover:bg-amber-500/20 text-amber-200/90 text-[11px] font-semibold disabled:opacity-50 transition"
        >
          {busySection === "ratings" ? (
            <Loader2 className="w-3 h-3 animate-spin" />
          ) : (
            <TrendingUp className="w-3 h-3" />
          )}
          Benzinga Ratings (30 cr)
        </button>
      </div>

      {statusError && (
        <div className="rounded-lg border border-rose-500/35 bg-rose-950/30 px-3 py-1.5 text-xs text-rose-200">
          {statusError}
        </div>
      )}

      {loadingCache && !data && (
        <div className="text-xs text-slate-500 py-2">Checking local cache…</div>
      )}

      {!loadingCache && !hasAny && (
        <div className="rounded-lg border border-dashed border-slate-800 bg-slate-950/40 px-3 py-4 text-center text-xs text-slate-500">
          Nothing cached for <strong className="text-slate-300">{symbol}</strong> yet. Zero credits spent on page load — click a button above to fetch.
        </div>
      )}

      {hasAny && (
        <div className="space-y-3">
          {/* Sub-tabs */}
          <div className="flex flex-wrap items-center gap-1 border-b border-slate-800 pb-2 text-xs">
            {(
              [
                { id: "targets" as const, label: "Analyst Targets", show: Boolean(data?.targets) },
                { id: "institutions" as const, label: "13F Holders", show: Boolean(data?.institutions) },
                { id: "congress" as const, label: "Congress Trades", show: Boolean(data?.congress) },
                {
                  id: "benzinga" as const,
                  label: "Benzinga",
                  show: Boolean(data?.benzinga_wiims || data?.benzinga_ratings),
                },
              ]
            )
              .filter((t) => t.show)
              .map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTab(t.id)}
                  className={`px-2.5 py-1 rounded-lg font-semibold transition border ${
                    activeTab === t.id
                      ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                      : "border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
                  }`}
                >
                  {t.label}
                </button>
              ))}
          </div>

          {/* Quiver Targets */}
          {activeTab === "targets" && data?.targets && (
            <div className="space-y-2.5">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs tabular-nums">
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">Median Target</div>
                  <div className="text-sm font-bold text-emerald-300">
                    {data.targets.median_target ? `$${data.targets.median_target.toFixed(2)}` : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">Range</div>
                  <div className="text-sm font-bold text-slate-200">
                    {data.targets.low_target ? `$${data.targets.low_target.toFixed(0)}` : "—"}–
                    {data.targets.high_target ? `$${data.targets.high_target.toFixed(0)}` : "—"}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">Analysts</div>
                  <div className="text-sm font-bold text-cyan-300">{data.targets.analyst_count}</div>
                </div>
                <div className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2">
                  <div className="text-[10px] text-slate-500 uppercase">Source</div>
                  <div className="text-xs font-semibold text-slate-300">
                    Quiver {data.targets.stale ? "(stale)" : "(cached)"}
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-[10.5px] text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="text-left px-3 py-1.5">Date</th>
                      <th className="text-left px-2 py-1.5">Firm / Analyst</th>
                      <th className="text-left px-2 py-1.5">Grade</th>
                      <th className="text-right px-3 py-1.5">Target (Prior)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {data.targets.analysts.slice(0, 10).map((a, i) => (
                      <tr key={i} className="text-slate-300">
                        <td className="px-3 py-1.5 text-slate-500">{a.published_date || "—"}</td>
                        <td className="px-2 py-1.5">
                          <span className="font-medium text-slate-100">{a.firm || "—"}</span>
                          {a.analyst_name && (
                            <span className="text-slate-500 ml-1.5">{a.analyst_name}</span>
                          )}
                        </td>
                        <td className="px-2 py-1.5">
                          {a.new_grade || "—"}
                          {a.previous_grade && a.previous_grade !== a.new_grade && (
                            <span className="text-slate-500 text-[10.5px]"> (from {a.previous_grade})</span>
                          )}
                        </td>
                        <td className="text-right px-3 py-1.5">
                          {a.price_target ? `$${a.price_target.toFixed(0)}` : "—"}
                          {a.prior_price_target && (
                            <span className="text-slate-500 ml-1">
                              (${a.prior_price_target.toFixed(0)})
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 13F Institutional Holders & Options Skew */}
          {activeTab === "institutions" && data?.institutions && (
            <div className="space-y-3">
              <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
                <table className="w-full text-xs tabular-nums">
                  <thead className="text-[10.5px] text-slate-400 border-b border-slate-800">
                    <tr>
                      <th className="text-left px-3 py-1.5">Fund</th>
                      <th className="text-right px-2 py-1.5">Shares</th>
                      <th className="text-right px-2 py-1.5">Change</th>
                      <th className="text-right px-2 py-1.5">Value</th>
                      <th className="text-right px-3 py-1.5">Period</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/60">
                    {data.institutions.holders.slice(0, 12).map((h, i) => {
                      const chg = h.change_shares ?? 0;
                      return (
                        <tr key={i} className="text-slate-300">
                          <td className="px-3 py-1.5 font-medium text-slate-100">
                            {h.url ? (
                              <a
                                href={h.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="hover:text-cyan-300 inline-flex items-center gap-1"
                              >
                                {h.fund}
                                <ExternalLink className="w-2.5 h-2.5 opacity-60" />
                              </a>
                            ) : (
                              h.fund
                            )}
                            {h.top_fund_rank != null && (
                              <span
                                title={
                                  h.top_fund_est_return_pct != null
                                    ? `Quiver Top-100 Fund (#${h.top_fund_rank}, est. return ${h.top_fund_est_return_pct.toFixed(1)}%)`
                                    : `Quiver Top-100 Fund (#${h.top_fund_rank})`
                                }
                                className="ml-1.5 px-1 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 text-amber-200 text-[9px] font-bold"
                              >
                                Top #{h.top_fund_rank}
                              </span>
                            )}
                            {h.new_position && (
                              <span className="ml-1.5 px-1 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[9px] font-bold">
                                NEW
                              </span>
                            )}
                          </td>
                          <td className="text-right px-2 py-1.5">{fmtSharesCompact(h.shares).replace(/^\+/, "")}</td>
                          <td
                            className={`text-right px-2 py-1.5 font-semibold ${
                              chg > 0 ? "text-emerald-300" : chg < 0 ? "text-rose-300" : "text-slate-400"
                            }`}
                          >
                            {fmtSharesCompact(h.change_shares)}
                          </td>
                          <td className="text-right px-2 py-1.5">{fmtUsdCompact(h.value_usd)}</td>
                          <td className="text-right px-3 py-1.5 text-slate-500">{h.report_period}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {(data.institutions.option_holders?.length ?? 0) > 0 && (() => {
                const calls = data.institutions.call_shares ?? 0;
                const puts = data.institutions.put_shares ?? 0;
                const total = Math.max(1, calls + puts);
                const callPct = Math.round((calls / total) * 100);
                const sent = data.institutions.options_sentiment;
                return (
                  <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 p-3 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="font-semibold text-slate-200">
                        Institutional 13F Options (Calls vs. Puts)
                      </div>
                      <div className="flex items-center gap-2 text-[11px] tabular-nums">
                        <span className="text-emerald-300">Calls {fmtSharesCompact(calls).replace(/^\+/, "")}</span>
                        <span className="text-slate-600">/</span>
                        <span className="text-rose-300">Puts {fmtSharesCompact(puts).replace(/^\+/, "")}</span>
                        {sent && (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${
                              sent === "Bullish"
                                ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                                : sent === "Bearish"
                                ? "bg-rose-500/20 border-rose-500/40 text-rose-200"
                                : "bg-slate-800 border-slate-700 text-slate-300"
                            }`}
                          >
                            {sent}
                            {data.institutions.call_put_ratio != null ? ` ${data.institutions.call_put_ratio.toFixed(2)}×` : ""}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="h-2 rounded-full bg-rose-500/40 overflow-hidden">
                      <div className="h-full bg-emerald-400" style={{ width: `${callPct}%` }} />
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-[11px] tabular-nums">
                        <thead className="text-[10px] text-slate-500 border-b border-slate-800/80">
                          <tr>
                            <th className="text-left py-1 pr-2">Fund</th>
                            <th className="text-left py-1 px-2">Type</th>
                            <th className="text-right py-1 px-2">Shares Eq.</th>
                            <th className="text-right py-1 pl-2">Change</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/50">
                          {data.institutions.option_holders!.slice(0, 6).map((oh, idx) => (
                            <tr key={idx} className="text-slate-300">
                              <td className="py-1 pr-2 font-medium text-slate-200 truncate max-w-[200px]">{oh.fund}</td>
                              <td className={`py-1 px-2 font-bold ${oh.option_type === "Call" ? "text-emerald-300" : "text-rose-300"}`}>
                                {oh.option_type}
                              </td>
                              <td className="py-1 px-2 text-right">{fmtSharesCompact(oh.shares).replace(/^\+/, "")}</td>
                              <td className={`py-1 pl-2 text-right ${(oh.change_shares ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                                {fmtSharesCompact(oh.change_shares)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}

          {/* Congress Trades */}
          {activeTab === "congress" && data?.congress && (
            <div className="space-y-2">
              {data.congress.trades.length === 0 ? (
                <div className="text-xs text-slate-500 py-3">
                  No disclosed Congressional trades for {symbol} in Quiver&apos;s latest 300 STOCK Act filings.
                </div>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="text-[10.5px] text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="text-left px-3 py-1.5">Politician</th>
                        <th className="text-left px-2 py-1.5">Action</th>
                        <th className="text-left px-2 py-1.5">Amount</th>
                        <th className="text-right px-2 py-1.5">Traded</th>
                        <th className="text-right px-3 py-1.5">Filed</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60">
                      {data.congress.trades.map((t, i) => {
                        const isBuy = /purchase|buy/i.test(t.transaction);
                        return (
                          <tr key={t.trade_id || i} className="text-slate-300">
                            <td className="px-3 py-1.5 font-medium text-slate-100">
                              {t.trade_url ? (
                                <a
                                  href={t.trade_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="hover:text-cyan-300 inline-flex items-center gap-1"
                                >
                                  {t.politician}
                                  <ExternalLink className="w-2.5 h-2.5 opacity-60" />
                                </a>
                              ) : (
                                t.politician
                              )}
                              <span className="text-slate-500 ml-1.5 text-[10.5px]">
                                ({t.party} · {t.chamber})
                              </span>
                            </td>
                            <td className="px-2 py-1.5">
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${
                                  isBuy
                                    ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                                    : "bg-rose-500/15 border-rose-500/40 text-rose-300"
                                }`}
                              >
                                {t.transaction}
                              </span>
                            </td>
                            <td className="px-2 py-1.5">{t.amount_range}</td>
                            <td className="text-right px-2 py-1.5 text-slate-400">{t.traded_date}</td>
                            <td className="text-right px-3 py-1.5 text-slate-500">{t.filed_date}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* Benzinga WIIMs & Ratings */}
          {activeTab === "benzinga" && (data?.benzinga_wiims || data?.benzinga_ratings) && (
            <div className="space-y-3">
              {data.benzinga_wiims && (
                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300">
                    Why Is It Moving? ({data.benzinga_wiims.items.length})
                  </div>
                  {data.benzinga_wiims.items.length === 0 ? (
                    <div className="text-xs text-slate-500">No recent Benzinga WIIM items for {symbol}.</div>
                  ) : (
                    data.benzinga_wiims.items.map((w) => (
                      <div
                        key={w.id || w.title}
                        className="rounded-lg border border-slate-800 bg-slate-950/65 p-2.5 space-y-1 text-xs"
                      >
                        <div className="text-slate-100 leading-snug">{w.title}</div>
                        <div className="flex items-center justify-between text-[10.5px] text-slate-500">
                          <span>{w.created}</span>
                          {w.url && (
                            <a
                              href={w.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-amber-300 hover:underline inline-flex items-center gap-0.5"
                            >
                              Benzinga <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          )}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}

              {data.benzinga_ratings && (
                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300">
                    Benzinga Analyst Ratings ({data.benzinga_ratings.items.length})
                  </div>
                  {data.benzinga_ratings.items.length === 0 ? (
                    <div className="text-xs text-slate-500">No recent Benzinga rating changes for {symbol}.</div>
                  ) : (
                    <div className="overflow-x-auto rounded-lg border border-slate-800/80 bg-slate-950/50">
                      <table className="w-full text-xs tabular-nums">
                        <thead className="text-[10.5px] text-slate-400 border-b border-slate-800">
                          <tr>
                            <th className="text-left px-3 py-1.5">Date</th>
                            <th className="text-left px-2 py-1.5">Firm</th>
                            <th className="text-left px-2 py-1.5">Action / Rating</th>
                            <th className="text-right px-3 py-1.5">PT (Prior)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/60">
                          {data.benzinga_ratings.items.map((r, i) => (
                            <tr key={r.id || i} className="text-slate-300">
                              <td className="px-3 py-1.5 text-slate-500">{r.date}</td>
                              <td className="px-2 py-1.5 font-medium text-slate-100">{r.firm || "—"}</td>
                              <td className="px-2 py-1.5">
                                {r.action_company && (
                                  <span className="text-slate-400 mr-1">{r.action_company}</span>
                                )}
                                <span>{r.rating_current || "—"}</span>
                              </td>
                              <td className="text-right px-3 py-1.5">
                                {r.pt_current ? `$${r.pt_current.toFixed(0)}` : "—"}
                                {r.pt_prior && (
                                  <span className="text-slate-500 ml-1">(${r.pt_prior.toFixed(0)})</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
