import React, { useMemo } from "react";
import { ArrowRightLeft, ShieldCheck, TriangleAlert } from "lucide-react";
import type { EndgamePlan, EndgameProjectionResponse } from "../types";
import { InfoTooltip } from "./InfoTooltip";

interface Props {
  plan: EndgamePlan;
  projection: EndgameProjectionResponse;
  dollarMode: "real" | "nominal";
  onChangePlan: (next: EndgamePlan) => void;
}

function fmtUsd(val: number): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return val < 0 ? `-$${str}` : `$${str}`;
}

export const EndgameTaxAndSsPanel: React.FC<Props> = ({
  plan,
  projection,
  dollarMode,
  onChangePlan,
}) => {
  const s = projection.summary;
  const isReal = dollarMode === "real";

  const irmaaYears = useMemo(
    () => projection.yearly.filter((r) => r.irmaa_tier > 0),
    [projection.yearly]
  );

  const age75TradCompare = useMemo(() => {
    const row75 = projection.yearly.find((r) => r.primary_age === 75);
    return row75 ? (isReal ? row75.traditional_end_real : row75.traditional_end_nominal) : null;
  }, [projection.yearly, isReal]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
      {/* Left Card: Roth Conversion Optimizer + Medicare IRMAA Radar */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ArrowRightLeft className="w-4 h-4 text-cyan-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              <InfoTooltip term="roth_conversion" showIcon>
                Roth Conversion Optimizer &amp; Medicare IRMAA Radar
              </InfoTooltip>
            </h3>
          </div>
          <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
            {[
              { val: 0, label: "Off" },
              { val: 12, label: "Fill 12%" },
              { val: 22, label: "Fill 22%" },
              { val: 24, label: "Fill 24%" },
            ].map((opt) => (
              <button
                key={opt.val}
                type="button"
                onClick={() =>
                  onChangePlan({ ...plan, roth_conversion_bracket_pct: opt.val })
                }
                className={`px-2 py-0.5 rounded-md font-semibold transition ${
                  Math.abs((plan.roth_conversion_bracket_pct ?? 0) - opt.val) < 0.1
                    ? "bg-cyan-500/20 text-cyan-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-3 gap-2.5">
          <div className="bg-slate-900/65 border border-slate-800 rounded-lg p-2.5">
            <div className="text-[10px] text-slate-400">Lifetime Roth Converted</div>
            <div className="text-sm font-bold text-cyan-300 tabular-nums mt-0.5">
              {fmtUsd(s.lifetime_roth_converted_real)}
            </div>
            <div className="text-[10px] text-slate-500 tabular-nums">
              {plan.roth_conversion_bracket_pct > 0
                ? `Filling ${plan.roth_conversion_bracket_pct}% through age ${plan.roth_conversion_end_age}`
                : age75TradCompare != null
                ? `Trad @ 75: ${fmtUsd(age75TradCompare)}`
                : "Select bracket to convert"}
            </div>
          </div>

          <div className="bg-slate-900/65 border border-slate-800 rounded-lg p-2.5">
            <div className="text-[10px] text-slate-400">
              <InfoTooltip term="medicare_irmaa" showIcon>
                IRMAA Breach Years
              </InfoTooltip>
            </div>
            <div
              className={`text-sm font-bold tabular-nums mt-0.5 ${
                s.irmaa_breach_years === 0 ? "text-emerald-400" : "text-amber-300"
              }`}
            >
              {s.irmaa_breach_years} {s.irmaa_breach_years === 1 ? "yr" : "yrs"}
            </div>
            <div className="text-[10px] text-slate-500 tabular-nums">MFJ &gt;$212k MAGI (2yr lookback)</div>
          </div>

          <div className="bg-slate-900/65 border border-slate-800 rounded-lg p-2.5">
            <div className="text-[10px] text-slate-400">Lifetime IRMAA Penalty</div>
            <div
              className={`text-sm font-bold tabular-nums mt-0.5 ${
                s.lifetime_irmaa_real <= 0 ? "text-emerald-400" : "text-rose-300"
              }`}
            >
              {fmtUsd(s.lifetime_irmaa_real)}
            </div>
            <div className="text-[10px] text-slate-500">Part B/D surcharges (Today&apos;s $)</div>
          </div>
        </div>

        {irmaaYears.length > 0 ? (
          <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2 space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-amber-200">
              <TriangleAlert className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              Medicare IRMAA Surcharges Triggered ({irmaaYears.length} years)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {irmaaYears.slice(0, 8).map((r) => (
                <span
                  key={r.year}
                  className="px-2 py-0.5 rounded bg-slate-950/80 border border-amber-500/35 text-[10px] text-amber-200 tabular-nums"
                  title={`MAGI: ${fmtUsd(r.magi_real)} real`}
                >
                  Age {r.primary_age} · T{r.irmaa_tier} (+{fmtUsd(isReal ? r.irmaa_surcharge_real : r.irmaa_surcharge_nominal)})
                </span>
              ))}
              {irmaaYears.length > 8 && (
                <span className="text-[10px] text-amber-300/80 self-center">
                  +{irmaaYears.length - 8} more in Ledger
                </span>
              )}
            </div>
          </div>
        ) : (
          <div className="bg-emerald-500/10 border border-emerald-500/25 rounded-lg px-3 py-2 text-[11px] text-emerald-200 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
            Clear of Medicare IRMAA Tiers: projected 2-year lookback MAGI stays under the MFJ $212k cliff across all Medicare years.
          </div>
        )}
      </section>

      {/* Right Card: Dual Social Security Breakeven & Survivor Matrix */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-indigo-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              <InfoTooltip term="ss_breakeven" showIcon>
                Dual SS Claiming Breakeven &amp; Survivor Matrix
              </InfoTooltip>
            </h3>
          </div>
          <span className="text-[10px] text-slate-400">
            Click Apply to update claiming ages ({plan.primary_name} / {plan.spouse_name})
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-[11px] tabular-nums">
            <thead>
              <tr className="border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-2 px-2 text-left">Claim Ages</th>
                <th className="py-2 px-2 text-right">Combined/mo</th>
                <th className="py-2 px-2 text-right">Survivor Floor</th>
                <th className="py-2 px-2 text-right">Lifetime Real</th>
                <th className="py-2 px-2 text-right">Breakeven vs 62</th>
                <th className="py-2 px-2 text-right"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {(projection.ss_matrix ?? []).map((row) => (
                <tr
                  key={row.label}
                  className={row.is_active ? "bg-cyan-500/10" : "hover:bg-slate-800/35"}
                >
                  <td className="py-1.5 px-2 font-bold text-slate-200">
                    {row.label}
                    {row.is_active && (
                      <span className="ml-1.5 px-1 py-0.5 rounded bg-cyan-500/20 text-cyan-300 text-[9px]">
                        ACTIVE
                      </span>
                    )}
                  </td>
                  <td className="py-1.5 px-2 text-right text-indigo-300 font-semibold">
                    {fmtUsd(row.combined_monthly)}/mo
                  </td>
                  <td className="py-1.5 px-2 text-right text-emerald-300">
                    {fmtUsd(row.survivor_monthly_floor)}/mo
                  </td>
                  <td className="py-1.5 px-2 text-right text-slate-200 font-semibold">
                    {fmtUsd(row.lifetime_real_total)}
                  </td>
                  <td className="py-1.5 px-2 text-right text-slate-400">
                    {row.breakeven_age_vs_62 != null ? `Age ${row.breakeven_age_vs_62}` : "Baseline"}
                  </td>
                  <td className="py-1.5 px-2 text-right">
                    {!row.is_active && (
                      <button
                        type="button"
                        onClick={() =>
                          onChangePlan({
                            ...plan,
                            primary_ss_claim_age: row.primary_claim_age,
                            spouse_ss_claim_age: row.spouse_claim_age,
                          })
                        }
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10px] text-cyan-300 font-medium"
                      >
                        Apply
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
