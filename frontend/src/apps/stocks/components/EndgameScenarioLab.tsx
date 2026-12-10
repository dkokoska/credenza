import React, { useEffect, useState } from "react";
import { ArrowUpRight, BookmarkPlus, GitCompare, Loader2, Trash2, Zap } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type {
  EndgamePlan,
  EndgameScenarioCompareItem,
  EndgameScenarioItem,
} from "../types";

interface Props {
  activePlan: EndgamePlan;
  scenarios: EndgameScenarioItem[];
  dollarMode: "real" | "nominal";
  onScenariosChanged: (next: EndgameScenarioItem[]) => void;
  onLoadPlanIntoActive: (plan: EndgamePlan) => void;
}

const COMPARE_COLORS = [
  "#22d3ee", // cyan-400 (Active Plan)
  "#10b981", // emerald-500
  "#f59e0b", // amber-500
  "#a78bfa", // violet-400
  "#f43f5e", // rose-500
  "#38bdf8", // sky-400
];

function fmtUsd(val: number): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return val < 0 ? `-$${str}` : `$${str}`;
}

function fmtAxisUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(0)}k`;
  return `${sign}$${abs.toFixed(0)}`;
}

interface ChartPoint {
  primaryAge: number;
  [key: string]: number;
}

const CompareTooltip: React.FC<{
  active?: boolean;
  payload?: Array<{ dataKey?: string; name?: string; value?: number; color?: string }>;
  label?: number;
}> = ({ active, payload, label }) => {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="bg-slate-950/95 border border-slate-700 rounded-lg px-3 py-2 text-xs shadow-xl space-y-1">
      <div className="font-bold text-slate-100">Primary Age {label}</div>
      {payload.map((entry) => (
        <div
          key={String(entry.dataKey)}
          className="flex items-center justify-between gap-4 tabular-nums text-[11px]"
        >
          <span className="inline-flex items-center gap-1.5 text-slate-300">
            <span
              className="w-2 h-2 rounded-full"
              style={{ backgroundColor: entry.color || "#22d3ee" }}
            />
            {entry.name}
          </span>
          <span className="font-semibold text-slate-100">{fmtUsd(Number(entry.value ?? 0))}</span>
        </div>
      ))}
    </div>
  );
};

export const EndgameScenarioLab: React.FC<Props> = ({
  activePlan,
  scenarios,
  dollarMode,
  onScenariosChanged,
  onLoadPlanIntoActive,
}) => {
  const [nameInput, setNameInput] = useState("");
  const [descInput, setDescInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [includeActive, setIncludeActive] = useState(true);
  const [selectedIds, setSelectedIds] = useState<number[]>(() => scenarios.slice(0, 3).map((s) => s.id));
  const [compareItems, setCompareItems] = useState<EndgameScenarioCompareItem[]>([]);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSelectedIds((prev) => {
      const valid = prev.filter((id) => scenarios.some((s) => s.id === id));
      if (valid.length === 0 && scenarios.length > 0 && prev.length === 0) {
        return scenarios.slice(0, 3).map((s) => s.id);
      }
      return valid;
    });
  }, [scenarios]);

  useEffect(() => {
    let active = true;
    setComparing(true);
    setError(null);
    api
      .compareEndgameScenarios(selectedIds, includeActive, activePlan)
      .then((res) => {
        if (active) setCompareItems(res.items);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Scenario comparison failed");
      })
      .finally(() => {
        if (active) setComparing(false);
      });
    return () => {
      active = false;
    };
  }, [selectedIds, includeActive, activePlan]);

  const handleSaveScenario = async (e: React.FormEvent) => {
    e.preventDefault();
    const nm = nameInput.trim();
    if (!nm) {
      setError("Enter a name to save this scenario.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const created = await api.createEndgameScenario({
        name: nm,
        description: descInput.trim(),
        plan: activePlan,
      });
      onScenariosChanged([created, ...scenarios]);
      setSelectedIds((prev) => Array.from(new Set([created.id, ...prev])));
      setNameInput("");
      setDescInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save scenario");
    } finally {
      setSaving(false);
    }
  };

  const handleCreatePreset = async (
    label: string,
    description: string,
    transform: (p: EndgamePlan) => EndgamePlan
  ) => {
    setSaving(true);
    setError(null);
    try {
      const variant = transform(activePlan);
      const created = await api.createEndgameScenario({
        name: label,
        description,
        plan: variant,
      });
      onScenariosChanged([created, ...scenarios]);
      setSelectedIds((prev) => Array.from(new Set([created.id, ...prev])));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create preset scenario");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    setError(null);
    try {
      await api.deleteEndgameScenario(id);
      onScenariosChanged(scenarios.filter((s) => s.id !== id));
      setSelectedIds((prev) => prev.filter((x) => x !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete scenario");
    }
  };

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  // Build merged chart data keyed by primaryAge
  const chartData: ChartPoint[] = React.useMemo(() => {
    const byAge = new Map<number, ChartPoint>();
    for (const item of compareItems) {
      for (const pt of item.trajectory) {
        let row = byAge.get(pt.primary_age);
        if (!row) {
          row = { primaryAge: pt.primary_age };
          byAge.set(pt.primary_age, row);
        }
        row[item.key] = dollarMode === "real" ? pt.p50_real : pt.p50_nominal;
      }
    }
    return Array.from(byAge.values()).sort((a, b) => a.primaryAge - b.primaryAge);
  }, [compareItems, dollarMode]);

  return (
    <div className="space-y-5">
      {/* Save Active + 1-Click Scenario Presets */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <GitCompare className="w-4 h-4 text-cyan-400" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Scenario Lab &amp; Stress Presets
            </h3>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-500 mr-1 inline-flex items-center gap-1">
              <Zap className="w-3 h-3 text-amber-400" /> Quick Forks:
            </span>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  `Retire Early (${Math.max(activePlan.primary_age + 1, activePlan.primary_retire_age - 3)})`,
                  "Primary & spouse retire 3 years earlier",
                  (p) => ({
                    ...p,
                    primary_retire_age: Math.max(p.primary_age + 1, p.primary_retire_age - 3),
                    spouse_retire_age: Math.max(p.spouse_age + 1, p.spouse_retire_age - 3),
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 disabled:opacity-50"
            >
              + Retire 3 Yrs Earlier
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "Bear Market (5.5% / 4.8%)",
                  "Lower long-run market return assumptions",
                  (p) => ({
                    ...p,
                    pre_retire_return_pct: 5.5,
                    post_retire_return_pct: 4.8,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 disabled:opacity-50"
            >
              + Lower Returns
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "Delay Both SS to 70",
                  "Maximize survivor & lifetime inflation-adjusted SS",
                  (p) => ({
                    ...p,
                    primary_ss_claim_age: 70,
                    spouse_ss_claim_age: 70,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 disabled:opacity-50"
            >
              + Delay SS to 70
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "Year-1 Crash (-30%)",
                  "Severe sequence-of-returns shock in retirement year 1",
                  (p) => ({
                    ...p,
                    stress_regime: "year1_crash",
                    stress_year1_crash_pct: -30.0,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/35 text-rose-200 disabled:opacity-50"
            >
              + Yr-1 -30% Crash
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "Fill 22% Roth Conv",
                  "Convert Traditional to Roth up to 22% MFJ bracket before age 72",
                  (p) => ({
                    ...p,
                    roth_conversion_bracket_pct: 22,
                    roth_conversion_end_age: 72,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/35 text-cyan-200 disabled:opacity-50"
            >
              + Fill 22% Roth
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "Guardrails (-10%)",
                  "Dynamic Guyton-Klinger spending flex during market drawdowns",
                  (p) => ({
                    ...p,
                    guardrails_enabled: true,
                    guardrails_cut_pct: 10,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/35 text-emerald-200 disabled:opacity-50"
            >
              + Guardrails (-10%)
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "1966 Stagflation",
                  "High-inflation 1966–1980 sequence eroding fixed pensions",
                  (p) => ({
                    ...p,
                    stress_regime: "stagflation_1966",
                    stress_year1_crash_pct: 0.0,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/35 text-amber-200 disabled:opacity-50"
            >
              + 1966 Stagflation
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "2000 Lost Decade",
                  "S&P 2000–2009 dot-com crash & GFC back-to-back bear sequence",
                  (p) => ({
                    ...p,
                    stress_regime: "dotcom_2000",
                    stress_year1_crash_pct: 0.0,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/35 text-rose-200 disabled:opacity-50"
            >
              + 2000 Lost Decade
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                handleCreatePreset(
                  "2008 GFC",
                  "Severe 2008–2012 financial crisis drawdown & rebound",
                  (p) => ({
                    ...p,
                    stress_regime: "gfc_2008",
                    stress_year1_crash_pct: 0.0,
                  })
                )
              }
              className="px-2.5 py-1 rounded-md bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/35 text-rose-200 disabled:opacity-50"
            >
              + 2008 GFC
            </button>
          </div>
        </div>

        <form onSubmit={handleSaveScenario} className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="text"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            placeholder="Snapshot name (e.g., Base Retire 60)"
            className="w-60 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
          />
          <input
            type="text"
            value={descInput}
            onChange={(e) => setDescInput(e.target.value)}
            placeholder="Optional note..."
            className="flex-1 min-w-[200px] px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-cyan-500"
          />
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold disabled:opacity-50"
          >
            {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <BookmarkPlus className="w-3.5 h-3.5" />}
            Snapshot Active Plan
          </button>
        </form>

        {error && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {error}
          </div>
        )}

        {/* Compare Selection Pills */}
        <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
          <span className="text-[11px] text-slate-400 mr-1">Compare:</span>
          <button
            type="button"
            onClick={() => setIncludeActive((v) => !v)}
            className={`px-2.5 py-1 rounded-md border text-[11px] font-semibold transition ${
              includeActive
                ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-200"
                : "bg-slate-900 border-slate-800 text-slate-400"
            }`}
          >
            Active Plan
          </button>
          {scenarios.map((s) => {
            const active = selectedIds.includes(s.id);
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => toggleSelect(s.id)}
                className={`px-2.5 py-1 rounded-md border text-[11px] font-medium transition ${
                  active
                    ? "bg-emerald-500/15 border-emerald-500/45 text-emerald-200"
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {s.name}
              </button>
            );
          })}
          {comparing && <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400 ml-1" />}
        </div>
      </section>

      {/* Overlay Trajectory Chart */}
      {compareItems.length > 0 && (
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
              Median Wealth Comparison ({dollarMode === "real" ? "Today's $" : "Future $"})
            </h3>
            <div className="flex flex-wrap items-center gap-3 text-[11px]">
              {compareItems.map((item, idx) => (
                <span key={item.key} className="inline-flex items-center gap-1.5 text-slate-300">
                  <span
                    className="w-2.5 h-2.5 rounded-full"
                    style={{ backgroundColor: COMPARE_COLORS[idx % COMPARE_COLORS.length] }}
                  />
                  {item.name}
                </span>
              ))}
            </div>
          </div>

          <div className="h-[260px]">
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={chartData} margin={{ top: 8, right: 14, left: 6, bottom: 4 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                <XAxis
                  dataKey="primaryAge"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#334155" }}
                  tickLine={false}
                  tickFormatter={(v: number) => `Age ${v}`}
                />
                <YAxis
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  width={62}
                  tickFormatter={fmtAxisUsd}
                />
                <Tooltip content={<CompareTooltip />} />
                {compareItems.map((item, idx) => (
                  <Line
                    key={item.key}
                    type="monotone"
                    dataKey={item.key}
                    name={item.name}
                    stroke={COMPARE_COLORS[idx % COMPARE_COLORS.length]}
                    strokeWidth={item.key === "active" ? 2.6 : 2}
                    dot={false}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {/* Side-by-Side Comparison Metrics Table */}
      <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-800 bg-slate-900/60 text-[10px] uppercase tracking-wider text-slate-400">
                <th className="py-3 px-4 text-left">Scenario</th>
                <th className="py-3 px-3 text-center">Retire Ages</th>
                <th className="py-3 px-3 text-right">MC Success</th>
                <th className="py-3 px-3 text-right">Retire Nest Egg</th>
                <th className="py-3 px-3 text-right">FI Progress</th>
                <th className="py-3 px-3 text-right">Div Coverage</th>
                <th className="py-3 px-3 text-right">SS + Pensions</th>
                <th className="py-3 px-3 text-right">Ending Legacy</th>
                <th className="py-3 px-3 text-right">Lifetime Tax</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {compareItems.map((item, idx) => {
                const isSaved = item.key.startsWith("scenario_");
                const savedId = isSaved ? Number(item.key.replace("scenario_", "")) : null;
                const savedObj = savedId != null ? scenarios.find((s) => s.id === savedId) : null;
                return (
                  <tr key={item.key} className="hover:bg-slate-800/35">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        <span
                          className="w-2.5 h-2.5 rounded-full shrink-0"
                          style={{ backgroundColor: COMPARE_COLORS[idx % COMPARE_COLORS.length] }}
                        />
                        <div>
                          <div className="font-bold text-slate-100">{item.name}</div>
                          {item.description && (
                            <div className="text-[10px] text-slate-500">{item.description}</div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="py-3 px-3 text-center tabular-nums text-slate-300">
                      {item.retire_ages_label}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums">
                      <span
                        className={`font-bold ${
                          item.success_rate_pct >= 85
                            ? "text-emerald-400"
                            : item.success_rate_pct >= 70
                            ? "text-amber-300"
                            : "text-rose-400"
                        }`}
                      >
                        {item.success_rate_pct.toFixed(1)}%
                      </span>
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-200 font-semibold">
                      {fmtUsd(item.retire_nest_egg_real)}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-cyan-300">
                      {item.fi_progress_pct.toFixed(1)}%
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-emerald-300">
                      {item.retire_dividend_coverage_pct.toFixed(1)}%
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-indigo-300">
                      <div>{fmtUsd(item.combined_ss_monthly + (item.combined_pension_monthly ?? 0))}/mo</div>
                      {item.combined_pension_monthly > 0 && (
                        <div className="text-[10px] text-purple-300/90">
                          SS {fmtUsd(item.combined_ss_monthly)} + Pen {fmtUsd(item.combined_pension_monthly)}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-100 font-semibold">
                      {fmtUsd(item.ending_legacy_real)}
                    </td>
                    <td className="py-3 px-3 text-right tabular-nums text-slate-400">
                      {fmtUsd(item.lifetime_taxes_real)}
                    </td>
                    <td className="py-3 px-4 text-right">
                      {savedObj ? (
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => onLoadPlanIntoActive(savedObj.plan)}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[10px] text-cyan-300 font-semibold"
                            title="Load this scenario into your Active Plan"
                          >
                            Load <ArrowUpRight className="w-3 h-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDelete(savedObj.id)}
                            className="p-1 text-slate-500 hover:text-rose-400"
                            title="Delete saved scenario"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <span className="text-[10px] text-slate-500">Current</span>
                      )}
                    </td>
                  </tr>
                );
              })}
              {compareItems.length === 0 && (
                <tr>
                  <td colSpan={10} className="py-8 text-center text-slate-500">
                    Select at least one scenario above to compare outcomes side-by-side.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
