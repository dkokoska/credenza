import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  Check,
  Clock,
  Cpu,
  Flag,
  GitCompare,
  Loader2,
  RefreshCw,
  Save,
  Settings2,
  ShieldCheck,
  Sparkles,
  Table2,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import { EndgameCharts } from "../components/EndgameCharts";
import { EndgamePlanEditor } from "../components/EndgamePlanEditor";
import { EndgameScenarioLab } from "../components/EndgameScenarioLab";
import { EndgameTaxAndSsPanel } from "../components/EndgameTaxAndSsPanel";
import { InfoTooltip } from "../components/InfoTooltip";
import {
  LeanGuardrailsStrip,
  loadGuardrailPrefs,
  persistGuardrailPrefsToServer,
  syncGuardrailPrefsFromServer,
} from "../components/LeanGuardrailsStrip";
import type {
  EndgameAiReviewResponse,
  EndgamePlan,
  EndgameProjectionResponse,
  EndgameScenarioItem,
  EndgameStressRegime,
  GuardrailVerifyResponse,
} from "../types";

interface Props {
  portfolioVersion?: number;
  onNavigatePortfolio?: () => void;
}

type EndgameTab = "overview" | "plan" | "scenarios" | "ledger" | "ai";
type LedgerFilter = "all" | "accumulation" | "retirement";

function fmtUsd(val: number): string {
  const abs = Math.abs(val);
  const str = abs.toLocaleString("en-US", { maximumFractionDigits: 0 });
  return val < 0 ? `-$${str}` : `$${str}`;
}

function fmtCompactUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}$${Math.round(abs / 1_000)}k`;
  return `${sign}$${Math.round(abs)}`;
}

function gradeBadgeStyle(grade: string): string {
  if (grade.startsWith("A")) return "bg-emerald-500/15 border-emerald-500/40 text-emerald-300";
  if (grade.startsWith("B")) return "bg-cyan-500/15 border-cyan-500/40 text-cyan-300";
  if (grade.startsWith("C")) return "bg-amber-500/15 border-amber-500/40 text-amber-300";
  return "bg-rose-500/15 border-rose-500/40 text-rose-300";
}

function fmtRelativeAge(iso: string): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  const mins = Math.max(0, Math.floor((Date.now() - ts) / 60_000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export const EndgamePage: React.FC<Props> = ({
  portfolioVersion = 0,
  onNavigatePortfolio,
}) => {
  const [plan, setPlan] = useState<EndgamePlan | null>(null);
  const [projection, setProjection] = useState<EndgameProjectionResponse | null>(null);
  const [scenarios, setScenarios] = useState<EndgameScenarioItem[]>([]);
  const [review, setReview] = useState<EndgameAiReviewResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedToast, setSavedToast] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<EndgameTab>("overview");
  const [dollarMode, setDollarMode] = useState<"real" | "nominal">("real");
  const [ledgerFilter, setLedgerFilter] = useState<LedgerFilter>("all");

  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewStale, setReviewStale] = useState(false);

  const [egCashMonths, setEgCashMonths] = useState(() =>
    String(loadGuardrailPrefs().endgameCashMonths)
  );
  const [egIrmaaCliff, setEgIrmaaCliff] = useState(() =>
    String(loadGuardrailPrefs().endgameIrmaaCliffUsd)
  );
  const [endgameGuardrailRes, setEndgameGuardrailRes] =
    useState<GuardrailVerifyResponse | null>(null);
  const [endgameGuardrailLoading, setEndgameGuardrailLoading] = useState(false);
  const [auditedMeta, setAuditedMeta] = useState<string>("");

  const simTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const simSeqRef = useRef(0);

  const loadWorkspace = useCallback(async () => {
    setError(null);
    try {
      const res = await api.getEndgame();
      setPlan((prev) => (dirty && prev ? prev : res.plan));
      setProjection(res.projection);
      setScenarios(res.scenarios);
      setReview(res.cached_review ?? null);
      setReviewStale(Boolean(res.cached_review?.is_stale));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Endgame workspace");
    } finally {
      setLoading(false);
    }
  }, [dirty]);

  useEffect(() => {
    void loadWorkspace();
    let active = true;
    void syncGuardrailPrefsFromServer().then((remote) => {
      if (!active) return;
      setEgCashMonths(String(remote.endgameCashMonths));
      setEgIrmaaCliff(String(remote.endgameIrmaaCliffUsd));
    });
    return () => {
      active = false;
    };
  }, [portfolioVersion]);

  useEffect(() => {
    if (!plan || !projection) return;
    let active = true;
    const rawMonths = Number(egCashMonths);
    const monthsNum =
      Number.isFinite(rawMonths) && rawMonths >= 0 ? Math.round(rawMonths) : 24;
    const rawCliff = Number(egIrmaaCliff);
    const cliffNum =
      Number.isFinite(rawCliff) && rawCliff >= 0 ? rawCliff : 212000;

    const years = projection.yearly ?? [];
    const medicareRows = years.filter((r) => r.primary_age >= 63);
    const targetRow =
      medicareRows.length > 0
        ? medicareRows.reduce((best, r) =>
            r.magi_real > best.magi_real ? r : best
          )
        : years.find((r) => r.phase.toLowerCase() === "retirement") ?? years[0];

    const baseMagiUsd = targetRow
      ? Math.max(0, targetRow.magi_real - targetRow.roth_conversion_real)
      : 0;
    const rothUsd = targetRow ? Math.max(0, targetRow.roth_conversion_real) : 0;

    setAuditedMeta(
      targetRow
        ? `${medicareRows.length > 0 ? "Peak Medicare" : targetRow.phase} Yr ${targetRow.year} (Age ${targetRow.primary_age})`
        : ""
    );

    setEndgameGuardrailLoading(true);
    const timer = window.setTimeout(() => {
      api
        .verifyGuardrails({
          endgame: {
            cash_reserve_usd: projection.summary.cash_total,
            annual_spend_usd: plan.base_annual_spending,
            min_cash_months: monthsNum,
            projected_magi_usd: baseMagiUsd,
            roth_conversion_usd: rothUsd,
            irmaa_cliff_usd: cliffNum,
          },
        })
        .then((res) => {
          if (active) setEndgameGuardrailRes(res);
        })
        .catch(() => {
          if (active) setEndgameGuardrailRes(null);
        })
        .finally(() => {
          if (active) setEndgameGuardrailLoading(false);
        });
    }, 260);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [plan, projection, egCashMonths, egIrmaaCliff]);

  const scheduleSimulate = useCallback((nextPlan: EndgamePlan) => {
    if (simTimerRef.current) clearTimeout(simTimerRef.current);
    const seq = ++simSeqRef.current;
    setSimulating(true);
    simTimerRef.current = setTimeout(() => {
      api
        .simulateEndgamePlan(nextPlan)
        .then((res) => {
          if (simSeqRef.current === seq) {
            setProjection(res);
          }
        })
        .catch((err) => {
          if (simSeqRef.current === seq) {
            setError(err instanceof Error ? err.message : "Simulation failed");
          }
        })
        .finally(() => {
          if (simSeqRef.current === seq) {
            setSimulating(false);
          }
        });
    }, 180);
  }, []);

  const handlePlanChange = (nextPlan: EndgamePlan) => {
    setPlan(nextPlan);
    setDirty(true);
    setSavedToast(false);
    if (review) setReviewStale(true);
    scheduleSimulate(nextPlan);
  };

  const handleSavePlan = async () => {
    if (!plan) return;
    setSaving(true);
    setError(null);
    try {
      const res = await api.saveEndgamePlan(plan);
      setPlan(res.plan);
      setProjection(res.projection);
      setDirty(false);
      if (review) setReviewStale(true);
      setSavedToast(true);
      setTimeout(() => setSavedToast(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save plan");
    } finally {
      setSaving(false);
    }
  };

  const handleRunReview = async (forceRefresh = false, localOnly = false) => {
    if (dirty && plan) {
      await handleSavePlan();
    }
    setReviewLoading(true);
    setReviewError(null);
    try {
      const res = await api.runEndgameAiReview(forceRefresh, localOnly);
      setReview(res);
      setReviewStale(false);
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "AI review failed");
    } finally {
      setReviewLoading(false);
    }
  };

  const filteredLedger = useMemo(() => {
    const rows = projection?.yearly ?? [];
    if (ledgerFilter === "accumulation") {
      return rows.filter((r) => r.phase === "Accumulation");
    }
    if (ledgerFilter === "retirement") {
      return rows.filter((r) => r.phase !== "Accumulation");
    }
    return rows;
  }, [projection?.yearly, ledgerFilter]);

  const next10IncomeRows = useMemo(() => {
    const yearly = projection?.yearly ?? [];
    if (yearly.length === 0) return [];
    const firstRetireIdx = yearly.findIndex((r) => r.phase !== "Accumulation");
    const startIdx =
      firstRetireIdx > 0 ? firstRetireIdx : yearly.length > 1 ? 1 : 0;
    const slice = yearly.slice(startIdx, startIdx + 10);
    const useReal = dollarMode === "real";
    const computed = slice.map((r) => {
      const ss = useReal ? r.ss_income_real : r.ss_income_nominal;
      const pension = useReal ? r.pension_income_real : r.pension_income_nominal;
      const other = useReal ? r.other_income_real : r.other_income_nominal;
      const divs = useReal ? r.dividend_income_real : r.dividend_income_nominal;
      const wd = useReal ? r.portfolio_withdrawal_real : r.portfolio_withdrawal_nominal;
      const tax = useReal ? r.taxes_real : r.taxes_nominal;
      const hc = useReal ? r.healthcare_real : r.healthcare_nominal;
      const grossIncome =
        r.phase === "Accumulation"
          ? ss + pension + other + divs
          : ss + pension + other + Math.max(wd, divs);
      return {
        year: r.year,
        primaryAge: r.primary_age,
        phase: r.phase,
        depleted: r.depleted,
        ss,
        pension,
        other,
        divs,
        wd,
        tax,
        hc,
        grossIncome: Math.max(0, grossIncome),
      };
    });
    const maxGross = Math.max(1, ...computed.map((c) => c.grossIncome));
    return computed.map((c) => ({
      ...c,
      barPct: Math.max(8, Math.round((c.grossIncome / maxGross) * 100)),
    }));
  }, [projection?.yearly, dollarMode]);

  if (loading && !plan) {
    return (
      <div className="py-16 text-center text-sm text-slate-400">
        Loading Endgame Retirement Engine &amp; Monte Carlo simulator...
      </div>
    );
  }

  if (!plan || !projection) {
    return (
      <div className="p-6 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-300">
        {error || "Unable to load Endgame retirement plan."}
      </div>
    );
  }

  const s = projection.summary;
  const mc = projection.monte_carlo;
  const alphaLive = projection.alpha_live;
  const isReal = dollarMode === "real";
  const activeRegime: EndgameStressRegime =
    plan.stress_regime && plan.stress_regime !== "none"
      ? plan.stress_regime
      : plan.stress_year1_crash_pct < 0
      ? "year1_crash"
      : "none";

  const kpiStrip = (
    <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
        <div className="text-xs text-slate-400">
          <InfoTooltip term="monte_carlo_success" showIcon>
            Monte Carlo Success
          </InfoTooltip>
        </div>
        <div
          className={`text-xl font-bold tabular-nums mt-1 ${
            mc.success_rate_pct >= 85
              ? "text-emerald-400"
              : mc.success_rate_pct >= 70
              ? "text-amber-300"
              : "text-rose-400"
          }`}
        >
          {mc.success_rate_pct.toFixed(1)}%
        </div>
        <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
          {mc.worst_depletion_age != null
            ? `10th pct hits $0 at age ${mc.worst_depletion_age}`
            : `Funded to age ${s.funded_through_age} (${mc.trials} trials)`}
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
        <div className="text-xs text-slate-400">Retire Nest Egg ({isReal ? "Real" : "Nom"})</div>
        <div className="text-xl font-bold tabular-nums text-slate-100 mt-1">
          {fmtUsd(isReal ? s.projected_retire_nest_egg_real : s.projected_retire_nest_egg_nominal)}
        </div>
        <div className="text-[11px] text-cyan-300 mt-0.5 tabular-nums">
          Safe {plan.swr_pct.toFixed(1)}% draw: {fmtUsd(s.safe_annual_withdrawal)}/yr
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
        <div className="text-xs text-slate-400">FI &amp; Coast-FI Progress</div>
        <div className="text-xl font-bold tabular-nums text-cyan-300 mt-1">
          {s.fi_progress_pct.toFixed(1)}%
        </div>
        <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
          Now {fmtUsd(s.current_net_worth)} ·{" "}
          <span className={s.coast_fi_reached ? "text-emerald-300 font-semibold" : "text-slate-500"}>
            {s.coast_fi_reached ? "Coast-FI Reached" : `Coast ${fmtUsd(s.coast_fi_number)}`}
          </span>
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4">
        <div className="text-xs text-slate-400">Dividend Coverage</div>
        <div className="text-xl font-bold tabular-nums text-emerald-400 mt-1">
          {s.retire_dividend_coverage_pct.toFixed(1)}%
        </div>
        <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
          Now {s.current_dividend_coverage_pct.toFixed(1)}% ({fmtUsd(s.current_dividend_annual)}/yr)
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 col-span-2 lg:col-span-1">
        <div className="text-xs text-slate-400">
          {s.combined_pension_monthly > 0 ? "Guaranteed Income (SS + Pen)" : "Combined Social Security"}
        </div>
        <div className="text-xl font-bold tabular-nums text-indigo-300 mt-1">
          {fmtUsd(s.combined_ss_monthly + s.combined_pension_monthly)}/mo
        </div>
        <div className="text-[11px] text-slate-400 mt-0.5 tabular-nums">
          {s.combined_pension_monthly > 0 ? (
            <>
              SS {fmtUsd(s.combined_ss_monthly)} ({plan.primary_ss_claim_age}/{plan.spouse_ss_claim_age}) · Pen{" "}
              {fmtUsd(s.combined_pension_monthly)} ({plan.primary_pension_start_age}/{plan.spouse_pension_start_age})
            </>
          ) : (
            <>
              {fmtUsd(s.combined_ss_annual)}/yr · Ages {plan.primary_ss_claim_age}/{plan.spouse_ss_claim_age}
            </>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      {/* Sticky Endgame Scenario Control Bar + Folder-Tab Workspace Bar */}
      <FolderTabShell
        sticky
        ariaLabel="Endgame sections"
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as EndgameTab)}
        topContent={
          <div className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <Flag className="w-4 h-4 text-emerald-400 shrink-0" />
              <span className="px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/35 text-[10px] font-semibold text-indigo-300">
                MFJ · 2 SS Streams
              </span>
              {alphaLive.synced_account_ids.length > 0 && alphaLive.total_value > 0 && (
                <button
                  type="button"
                  onClick={onNavigatePortfolio}
                  className="px-2 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-[10px] font-medium text-emerald-300 hover:bg-emerald-500/20"
                  title="Synced live with Alpha Portfolio"
                >
                  Alpha Synced: {fmtUsd(alphaLive.total_value)} ({alphaLive.portfolio_yield_pct.toFixed(2)}% yld)
                </button>
              )}
              {plan.home_downsize_enabled && s.downsize_net_proceeds_real !== 0 && (
                <span className="px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-[10px] font-medium text-amber-300 tabular-nums">
                  {s.downsize_net_proceeds_real >= 0 ? "Downsize" : "Home Move"} @ {plan.home_downsize_age}:{" "}
                  {s.downsize_net_proceeds_real >= 0 ? "+" : ""}
                  {fmtUsd(s.downsize_net_proceeds_real)}
                </span>
              )}
              {simulating && <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400" />}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              {/* Today's $ vs Future $ */}
              <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
                <button
                  type="button"
                  onClick={() => setDollarMode("real")}
                  className={`px-2.5 py-1 rounded-md font-medium transition ${
                    isReal ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Today&apos;s $ (Real)
                </button>
                <button
                  type="button"
                  onClick={() => setDollarMode("nominal")}
                  className={`px-2.5 py-1 rounded-md font-medium transition ${
                    !isReal ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Future $ (Nominal)
                </button>
              </div>

              {/* Dynamic Spending Guardrails Toggle */}
              <button
                type="button"
                onClick={() =>
                  handlePlanChange({
                    ...plan,
                    guardrails_enabled: !plan.guardrails_enabled,
                  })
                }
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border font-semibold transition ${
                  plan.guardrails_enabled
                    ? "bg-emerald-500/20 border-emerald-500/50 text-emerald-200"
                    : "bg-slate-900 border-slate-800 text-slate-300 hover:text-emerald-200"
                }`}
                title="Guyton-Klinger spending flex: trim discretionary draws by 10% during drawdowns"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                {plan.guardrails_enabled ? `Guardrails (-${plan.guardrails_cut_pct}%) ON` : "Guardrails: Off"}
              </button>

              {/* Stress Regime Selector */}
              <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-800">
                <AlertTriangle
                  className={`w-3.5 h-3.5 ${activeRegime !== "none" ? "text-rose-400" : "text-slate-500"}`}
                />
                <select
                  value={activeRegime}
                  onChange={(e) => {
                    const reg = e.target.value as EndgameStressRegime;
                    handlePlanChange({
                      ...plan,
                      stress_regime: reg,
                      stress_year1_crash_pct: reg === "year1_crash" ? -30.0 : 0.0,
                    });
                  }}
                  aria-label="Sequence stress regime"
                  className={`bg-transparent text-xs font-semibold focus:outline-none ${
                    activeRegime !== "none" ? "text-rose-200" : "text-slate-300"
                  }`}
                >
                  <option value="none" className="bg-slate-950 text-slate-200">Stress: Normal</option>
                  <option value="year1_crash" className="bg-slate-950 text-rose-200">Yr-1 Crash (-30%)</option>
                  <option value="stagflation_1966" className="bg-slate-950 text-amber-200">1966–80 Stagflation</option>
                  <option value="dotcom_2000" className="bg-slate-950 text-rose-200">2000–09 Lost Decade</option>
                  <option value="gfc_2008" className="bg-slate-950 text-rose-200">2008 GFC Shock</option>
                </select>
              </div>

              {/* Save Plan Button */}
              <button
                type="button"
                onClick={() => void handleSavePlan()}
                disabled={saving}
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg font-semibold transition ${
                  savedToast
                    ? "bg-emerald-500/20 border border-emerald-500/50 text-emerald-200"
                    : dirty
                    ? "bg-cyan-500 hover:bg-cyan-400 text-slate-950"
                    : "bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200"
                }`}
              >
                {saving ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : savedToast ? (
                  <Check className="w-3.5 h-3.5" />
                ) : (
                  <Save className="w-3.5 h-3.5" />
                )}
                {savedToast ? "Saved" : dirty ? "Save Plan*" : "Save Plan"}
              </button>
            </div>
          </div>
        }
        tabs={[
          {
            id: "overview",
            label: "Overview & Monte Carlo",
            icon: <BarChart3 className="w-3.5 h-3.5" />,
          },
          {
            id: "plan",
            label: "Accounts & Plan",
            icon: <Settings2 className="w-3.5 h-3.5" />,
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {plan.accounts.length}
              </span>
            ),
          },
          {
            id: "scenarios",
            label: "Scenario Lab",
            icon: <GitCompare className="w-3.5 h-3.5" />,
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {scenarios.length}
              </span>
            ),
          },
          {
            id: "ledger",
            label: "Year-by-Year Ledger",
            icon: <Table2 className="w-3.5 h-3.5" />,
          },
          {
            id: "ai",
            label: "AI Advisor",
            icon: <Sparkles className="w-3.5 h-3.5" />,
            badge: review ? (
              <span className={`px-1.5 py-0.5 rounded border text-[10px] font-bold ${gradeBadgeStyle(review.grade)}`}>
                {review.grade}
              </span>
            ) : undefined,
            dotColor: reviewStale || review?.is_stale ? "amber" : undefined,
            dotTitle:
              reviewStale || review?.is_stale ? "Plan modified — regenerate review" : undefined,
          },
        ]}
      />

      <div className="relative isolate z-0 space-y-4">

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* First 10-Yr Retirement Income Strip (Pre-Tax / Pre-Medicare) */}
      {next10IncomeRows.length > 0 && (
        <div className="bg-[#0d1424]/90 border border-slate-800 rounded-xl px-3.5 py-2.5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex items-center gap-2">
              <span className="font-bold uppercase tracking-wider text-slate-300">
                First 10-Yr Retirement Income
              </span>
              <span className="text-slate-500">
                (Starting Retirement Yr 1 · Pre-Tax / Pre-Medicare · {isReal ? "Today's $" : "Future $"})
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-indigo-400 inline-block" /> Transition
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-2 h-2 rounded-xs bg-emerald-400 inline-block" /> Retired
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 lg:grid-cols-10 gap-1.5">
            {next10IncomeRows.map((item) => {
              const tone = item.depleted
                ? {
                    box: "bg-rose-500/10 border-rose-500/35",
                    val: "text-rose-300",
                    bar: "bg-rose-400",
                  }
                : item.phase === "Accumulation"
                ? {
                    box: "bg-cyan-500/10 border-cyan-500/25",
                    val: "text-cyan-200",
                    bar: "bg-cyan-400",
                  }
                : item.phase === "Transition"
                ? {
                    box: "bg-indigo-500/15 border-indigo-500/35",
                    val: "text-indigo-200",
                    bar: "bg-indigo-400",
                  }
                : {
                    box: "bg-emerald-500/10 border-emerald-500/30",
                    val: "text-emerald-200",
                    bar: "bg-emerald-400",
                  };

              const portfolioPortion =
                item.phase === "Accumulation" ? item.divs : Math.max(item.wd, item.divs);
              const tipParts = [
                `${item.year} (Age ${item.primaryAge} · ${item.phase})`,
                `Gross Pre-Tax Income: ${fmtUsd(item.grossIncome)}`,
                item.ss > 0 ? `SS: ${fmtUsd(item.ss)}` : null,
                item.pension > 0 ? `Pensions: ${fmtUsd(item.pension)}` : null,
                item.other > 0 ? `Other: ${fmtUsd(item.other)}` : null,
                `Portfolio${item.phase === "Accumulation" ? " Divs" : " (incl. Divs)"}: ${fmtUsd(portfolioPortion)}`,
                `Before ${fmtUsd(item.tax)} est. tax & ${fmtUsd(item.hc)} healthcare/Medicare`,
              ].filter(Boolean);

              return (
                <div
                  key={item.year}
                  title={tipParts.join("\n")}
                  className={`rounded-lg border px-2 py-1.5 flex flex-col justify-between gap-1 ${tone.box}`}
                >
                  <div className="flex items-center justify-between text-[10px] text-slate-400 tabular-nums">
                    <span>{item.year}</span>
                    <span className="text-slate-500">({item.primaryAge})</span>
                  </div>
                  <div className={`text-xs font-bold tabular-nums ${tone.val}`}>
                    {fmtCompactUsd(item.grossIncome)}
                  </div>
                  <div className="h-1 rounded-full bg-slate-900/90 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${tone.bar}`}
                      style={{ width: `${item.barPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Tab 1: Overview & Monte Carlo */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          {kpiStrip}
          <LeanGuardrailsStrip
            title="Lean 4 Retirement Guardrails"
            result={endgameGuardrailRes}
            loading={endgameGuardrailLoading}
            metaText={auditedMeta || undefined}
            passSummary={`Cash reserve ${fmtUsd(s.cash_total)} covers ${egCashMonths || "24"}m spend & peak MAGI + Roth stays below ${fmtUsd(Number(egIrmaaCliff) || 212000)} IRMAA cliff.`}
            controls={
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-[11px]">
                <label className="space-y-1">
                  <span className="text-slate-400 block">Min Cash Buffer (months)</span>
                  <input
                    type="number"
                    step="1"
                    min="0"
                    value={egCashMonths}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setEgCashMonths(raw);
                      const num = Number(raw);
                      if (Number.isFinite(num) && num >= 0) {
                        persistGuardrailPrefsToServer({
                          endgameCashMonths: Math.min(120, Math.round(num)),
                        });
                      }
                    }}
                    className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400 block">
                    <InfoTooltip term="magi_cliff" showIcon>
                      MFJ IRMAA Cliff ($/yr)
                    </InfoTooltip>
                  </span>
                  <input
                    type="number"
                    step="1000"
                    min="0"
                    value={egIrmaaCliff}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setEgIrmaaCliff(raw);
                      const num = Number(raw);
                      if (Number.isFinite(num) && num >= 0) {
                        persistGuardrailPrefsToServer({ endgameIrmaaCliffUsd: num });
                      }
                    }}
                    className="w-full px-2.5 py-1.5 rounded bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
                  />
                </label>
              </div>
            }
          />
          {/* Quick What-If Levers */}
          <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-4 text-xs">
            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">{plan.primary_name} Retire</span>
                <span className="font-bold text-cyan-300 tabular-nums">{plan.primary_retire_age}</span>
              </div>
              <input
                type="range"
                min={Math.max(plan.primary_age + 1, 45)}
                max={75}
                value={plan.primary_retire_age}
                onChange={(e) =>
                  handlePlanChange({ ...plan, primary_retire_age: Number(e.target.value) })
                }
                className="w-full accent-cyan-400"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">Living Spend/yr</span>
                <span className="font-bold text-amber-300 tabular-nums">{fmtUsd(plan.base_annual_spending)}</span>
              </div>
              <input
                type="range"
                min={40000}
                max={300000}
                step={5000}
                value={plan.base_annual_spending}
                onChange={(e) =>
                  handlePlanChange({ ...plan, base_annual_spending: Number(e.target.value) })
                }
                className="w-full accent-amber-400"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">Pre-Retire Return</span>
                <span className="font-bold text-emerald-300 tabular-nums">{plan.pre_retire_return_pct.toFixed(1)}%</span>
              </div>
              <input
                type="range"
                min={3.0}
                max={12.0}
                step={0.2}
                value={plan.pre_retire_return_pct}
                onChange={(e) =>
                  handlePlanChange({ ...plan, pre_retire_return_pct: Number(e.target.value) })
                }
                className="w-full accent-emerald-400"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">Post-Retire Return</span>
                <span className="font-bold text-emerald-300 tabular-nums">{plan.post_retire_return_pct.toFixed(1)}%</span>
              </div>
              <input
                type="range"
                min={2.5}
                max={10.0}
                step={0.2}
                value={plan.post_retire_return_pct}
                onChange={(e) =>
                  handlePlanChange({ ...plan, post_retire_return_pct: Number(e.target.value) })
                }
                className="w-full accent-emerald-400"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">{plan.primary_name} SS Claim</span>
                <span className="font-bold text-indigo-300 tabular-nums">{plan.primary_ss_claim_age}</span>
              </div>
              <input
                type="range"
                min={62}
                max={70}
                value={plan.primary_ss_claim_age}
                onChange={(e) =>
                  handlePlanChange({ ...plan, primary_ss_claim_age: Number(e.target.value) })
                }
                className="w-full accent-indigo-400"
              />
            </div>

            <div className="space-y-1">
              <div className="flex justify-between text-[11px]">
                <span className="text-slate-400">{plan.spouse_name} SS Claim</span>
                <span className="font-bold text-indigo-300 tabular-nums">{plan.spouse_ss_claim_age}</span>
              </div>
              <input
                type="range"
                min={62}
                max={70}
                value={plan.spouse_ss_claim_age}
                onChange={(e) =>
                  handlePlanChange({ ...plan, spouse_ss_claim_age: Number(e.target.value) })
                }
                className="w-full accent-indigo-400"
              />
            </div>
          </section>

          <EndgameCharts
            projection={projection}
            dollarMode={dollarMode}
            primaryRetireAge={plan.primary_retire_age}
            spouseRetireAge={plan.spouse_retire_age}
            primaryAge={plan.primary_age}
            spouseAge={plan.spouse_age}
          />

          <EndgameTaxAndSsPanel
            plan={plan}
            projection={projection}
            dollarMode={dollarMode}
            onChangePlan={handlePlanChange}
          />
        </div>
      )}

      {/* Tab 2: Accounts & Plan */}
      {activeTab === "plan" && (
        <EndgamePlanEditor
          plan={plan}
          alphaLive={alphaLive}
          onChange={handlePlanChange}
          onNavigatePortfolio={onNavigatePortfolio}
        />
      )}

      {/* Tab 3: Scenario Lab */}
      {activeTab === "scenarios" && (
        <div className="space-y-4">
          {kpiStrip}
          <EndgameScenarioLab
            activePlan={plan}
            scenarios={scenarios}
            dollarMode={dollarMode}
            onScenariosChanged={setScenarios}
            onLoadPlanIntoActive={(loaded) => {
              handlePlanChange(loaded);
              setActiveTab("overview");
            }}
          />
        </div>
      )}

      {/* Tab 4: Year-by-Year Ledger */}
      {activeTab === "ledger" && (
        <section className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-4 py-2.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 bg-slate-900/50 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-bold uppercase tracking-wider text-slate-200">
                Year-by-Year Projection ({isReal ? "Today's $" : "Future Nominal $"})
              </span>
              <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5 text-[11px]">
                {(
                  [
                    { key: "all", label: "All Years" },
                    { key: "accumulation", label: "Accumulation" },
                    { key: "retirement", label: "Retirement" },
                  ] as const
                ).map((f) => (
                  <button
                    key={f.key}
                    type="button"
                    onClick={() => setLedgerFilter(f.key)}
                    className={`px-2.5 py-0.5 rounded-md font-medium ${
                      ledgerFilter === f.key ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="text-slate-400 tabular-nums">
              Lifetime Est. Taxes (Real):{" "}
              <strong className="text-amber-300">{fmtUsd(s.lifetime_taxes_real)}</strong> · Ending Portfolio:{" "}
              <strong className="text-emerald-300">{fmtUsd(s.ending_legacy_real)}</strong>
              {s.ending_home_equity_real > 0 && (
                <>
                  {" "}
                  · Home Equity: <strong className="text-amber-300">{fmtUsd(s.ending_home_equity_real)}</strong>
                </>
              )}
            </div>
          </div>

          <div className="overflow-x-auto max-h-[600px]">
            <table className="w-full text-[11px] tabular-nums">
              <thead className="sticky top-0 bg-slate-900/95 border-b border-slate-800 text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="py-2.5 px-3 text-left">Year</th>
                  <th className="py-2.5 px-2 text-center">Ages</th>
                  <th className="py-2.5 px-2 text-left">Phase</th>
                  <th className="py-2.5 px-2 text-right">Contrib</th>
                  <th className="py-2.5 px-2 text-right">SS</th>
                  <th className="py-2.5 px-2 text-right">Pension</th>
                  <th className="py-2.5 px-2 text-right">Divs</th>
                  <th className="py-2.5 px-2 text-right">Spend+HC</th>
                  <th className="py-2.5 px-2 text-right">
                    <InfoTooltip term="rmd_tax_drag" showIcon>
                      RMD
                    </InfoTooltip>
                  </th>
                  {(plan.roth_conversion_bracket_pct > 0 || s.lifetime_roth_converted_real > 0) && (
                    <th className="py-2.5 px-2 text-right">
                      <InfoTooltip term="roth_conversion" showIcon>
                        Roth Conv
                      </InfoTooltip>
                    </th>
                  )}
                  <th className="py-2.5 px-2 text-right">Est Tax</th>
                  <th className="py-2.5 px-2 text-right">Draw</th>
                  <th className="py-2.5 px-2 text-right">Taxable</th>
                  <th className="py-2.5 px-2 text-right">Trad</th>
                  <th className="py-2.5 px-2 text-right">Roth</th>
                  {(s.current_home_equity > 0 || plan.home_downsize_enabled) && (
                    <th className="py-2.5 px-2 text-right">Home Eq</th>
                  )}
                  <th className="py-2.5 px-3 text-right">Total End</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {filteredLedger.map((r) => {
                  const contrib = isReal ? r.contributions_real : r.contributions_nominal;
                  const ss = isReal ? r.ss_income_real : r.ss_income_nominal;
                  const pension = isReal ? r.pension_income_real : r.pension_income_nominal;
                  const div = isReal ? r.dividend_income_real : r.dividend_income_nominal;
                  const spend = isReal
                    ? r.spending_real + r.healthcare_real
                    : r.spending_nominal + r.healthcare_nominal;
                  const rmd = isReal ? r.rmd_real : r.rmd_nominal;
                  const rothConv = isReal ? r.roth_conversion_real : r.roth_conversion_nominal;
                  const tax = isReal ? r.taxes_real : r.taxes_nominal;
                  const draw = isReal ? r.portfolio_withdrawal_real : r.portfolio_withdrawal_nominal;
                  const taxable = isReal ? r.taxable_end_real : r.taxable_end_nominal;
                  const trad = isReal ? r.traditional_end_real : r.traditional_end_nominal;
                  const roth = isReal ? r.roth_end_real : r.roth_end_nominal;
                  const total = isReal ? r.total_end_real : r.total_end_nominal;
                  const homeEq = isReal ? r.home_equity_real : r.home_equity_nominal;
                  const homeEv = isReal ? r.home_cash_event_real : r.home_cash_event_nominal;
                  return (
                    <tr
                      key={r.year}
                      className={`hover:bg-slate-800/35 ${
                        r.depleted ? "bg-rose-500/10" : homeEv !== 0 ? "bg-amber-500/10" : ""
                      }`}
                    >
                      <td className="py-2 px-3 font-semibold text-slate-200">{r.year}</td>
                      <td className="py-2 px-2 text-center text-slate-400">
                        {r.primary_age}/{r.spouse_age}
                      </td>
                      <td className="py-2 px-2">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                            r.phase === "Accumulation"
                              ? "bg-slate-800 text-slate-300"
                              : r.phase === "Transition"
                              ? "bg-indigo-500/15 text-indigo-300"
                              : "bg-cyan-500/15 text-cyan-300"
                          }`}
                        >
                          {r.phase}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-right text-emerald-300">{fmtUsd(contrib)}</td>
                      <td className="py-2 px-2 text-right text-indigo-300">{fmtUsd(ss)}</td>
                      <td className="py-2 px-2 text-right text-purple-300">{fmtUsd(pension)}</td>
                      <td className="py-2 px-2 text-right text-emerald-400">{fmtUsd(div)}</td>
                      <td className="py-2 px-2 text-right text-amber-200">
                        <div>{fmtUsd(spend)}</div>
                        {r.irmaa_tier > 0 && (
                          <div className="text-[9px] font-semibold text-amber-400">
                            IRMAA T{r.irmaa_tier}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-2 text-right text-slate-300">{fmtUsd(rmd)}</td>
                      {(plan.roth_conversion_bracket_pct > 0 || s.lifetime_roth_converted_real > 0) && (
                        <td className="py-2 px-2 text-right text-cyan-300">{fmtUsd(rothConv)}</td>
                      )}
                      <td className="py-2 px-2 text-right text-rose-300">
                        {fmtUsd(tax)}
                        {r.effective_tax_rate_pct > 0 && (
                          <span className="text-[9px] text-slate-500 ml-1">
                            ({r.effective_tax_rate_pct.toFixed(0)}%)
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-2 text-right text-cyan-300">{fmtUsd(draw)}</td>
                      <td className="py-2 px-2 text-right text-slate-300">{fmtUsd(taxable)}</td>
                      <td className="py-2 px-2 text-right text-slate-300">{fmtUsd(trad)}</td>
                      <td className="py-2 px-2 text-right text-slate-300">{fmtUsd(roth)}</td>
                      {(s.current_home_equity > 0 || plan.home_downsize_enabled) && (
                        <td className="py-2 px-2 text-right text-amber-300">
                          <div>{fmtUsd(homeEq)}</div>
                          {homeEv !== 0 && (
                            <div className={`text-[9px] font-semibold ${homeEv > 0 ? "text-emerald-300" : "text-rose-300"}`}>
                              {homeEv > 0 ? `Downsize +${fmtUsd(homeEv)}` : `Home ${fmtUsd(homeEv)}`}
                            </div>
                          )}
                        </td>
                      )}
                      <td
                        className={`py-2 px-3 text-right font-bold ${
                          r.depleted ? "text-rose-400" : "text-slate-100"
                        }`}
                      >
                        {fmtUsd(total)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Tab 5: AI Advisor (Gemini primary + Private Local LLM as 2nd option) */}
      {activeTab === "ai" && (
        <section className="space-y-4">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Sparkles className="w-4 h-4 text-cyan-400 shrink-0" />
              <div>
                <div className="text-xs font-bold uppercase tracking-wider text-slate-100">
                  AI Retirement Plan Advisor
                </div>
                <div className="text-[11px] text-slate-400">
                  Evaluates sequence-of-returns risk, dual SS claiming age, MFJ RMD tax drag, pre-65 healthcare bridge, and bucket mix
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {reviewError && <span className="text-xs text-rose-400">{reviewError}</span>}
              <button
                type="button"
                onClick={() => void handleRunReview(true, false)}
                disabled={reviewLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 text-xs font-semibold disabled:opacity-50"
              >
                <Sparkles className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                {reviewLoading
                  ? "Reviewing Plan (may take ~1 min)..."
                  : review
                  ? "Regenerate (Gemini)"
                  : "Run Gemini Review"}
              </button>
              <button
                type="button"
                onClick={() => void handleRunReview(true, true)}
                disabled={reviewLoading}
                title="2nd Option: Run strictly on your loaded local LLM so personal balances stay on your LAN"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-xs font-semibold disabled:opacity-50"
              >
                <Cpu className={`w-3.5 h-3.5 ${reviewLoading ? "animate-spin" : ""}`} />
                Private Local LLM (Zero Cloud)
              </button>
            </div>
          </div>

          {review && (
            <div className="bg-[#0d1424] border border-cyan-500/30 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`px-2 py-0.5 rounded border text-xs font-bold ${gradeBadgeStyle(review.grade)}`}>
                    Grade: {review.grade}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-xs font-semibold text-slate-200">
                    {review.readiness_verdict}
                  </span>
                  {review.model_used.startsWith("local:") ? (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-mono text-emerald-300">
                      <Cpu className="w-3 h-3" />
                      Local · Zero Cloud ({review.model_used.replace(/^local:/, "")})
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[10px] font-mono text-cyan-300">
                      <Sparkles className="w-3 h-3" />
                      Gemini · {review.model_used}
                    </span>
                  )}
                  <span
                    className={`inline-flex items-center px-2 py-0.5 rounded border text-[10px] font-semibold ${
                      review.cached
                        ? "bg-slate-800/90 border-slate-700 text-slate-300"
                        : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    }`}
                  >
                    {review.cached ? "Cached" : "Fresh"}
                  </span>
                  <span
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900/90 border border-slate-800 text-[11px] text-slate-400"
                    title={review.generated_at}
                  >
                    <Clock className="w-3 h-3 text-slate-500" />
                    {new Date(review.generated_at).toLocaleString()}
                    {fmtRelativeAge(review.generated_at) ? ` (${fmtRelativeAge(review.generated_at)})` : ""}
                  </span>
                  {(reviewStale || review.is_stale) && (
                    <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/40 text-[10px] font-semibold text-amber-300">
                      Plan changed since review — click Regenerate
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => void handleRunReview(true, review.model_used.startsWith("local:"))}
                  disabled={reviewLoading}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-300 disabled:opacity-50"
                >
                  <RefreshCw className={`w-3 h-3 ${reviewLoading ? "animate-spin" : ""}`} />
                  Refresh
                </button>
              </div>

              <p className="text-xs text-slate-200 leading-relaxed">{review.summary}</p>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400">
                    Key Strengths
                  </div>
                  <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {review.strengths.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>

                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-rose-400">
                    Watchouts &amp; Risks
                  </div>
                  <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {review.risks.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>

                <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-400">
                    Action Plan Levers
                  </div>
                  <ul className="space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {review.action_plan.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          )}
        </section>
      )}
      </div>
    </div>
  );
};
