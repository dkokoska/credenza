import React, { useEffect, useMemo, useState } from "react";
import {
  ArrowUpDown,
  Award,
  BarChart3,
  CheckCircle2,
  Download,
  Loader2,
  Printer,
  RefreshCw,
  Scale,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import { api } from "../api";
import type {
  EssayAssignment,
  EssayInsightsResponse,
  EssayLessonPlanResponse,
} from "../types";

type ScopeTab = "class" | "assignment" | "student";

function scoreColor(score: number): string {
  if (score >= 90) return "text-emerald-400";
  if (score >= 80) return "text-cyan-400";
  if (score >= 70) return "text-amber-400";
  return "text-rose-400";
}

function barColor(pct: number): string {
  if (pct >= 88) return "bg-emerald-500";
  if (pct >= 78) return "bg-indigo-500";
  if (pct >= 68) return "bg-amber-400";
  return "bg-rose-500";
}

export const EssayInsightsPage: React.FC = () => {
  const [scope, setScope] = useState<ScopeTab>("assignment");
  const [assignments, setAssignments] = useState<EssayAssignment[]>([]);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState<number | null>(null);
  const [selectedPeriod, setSelectedPeriod] = useState<string>("");
  const [selectedStudent, setSelectedStudent] = useState<string>("");

  const [insights, setInsights] = useState<EssayInsightsResponse | null>(null);
  const [loadingInsights, setLoadingInsights] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [rubricSortAsc, setRubricSortAsc] = useState(true);
  const [selectedErrorIdx, setSelectedErrorIdx] = useState(0);

  const [lessonPlan, setLessonPlan] = useState<EssayLessonPlanResponse | null>(null);
  const [loadingPlan, setLoadingPlan] = useState(false);
  const [planError, setPlanError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getEssayAssignments()
      .then((list) => {
        setAssignments(list);
        const withSubs = list.find((a) => a.submission_count > 0) ?? list[0];
        if (withSubs) {
          setSelectedAssignmentId(withSubs.id);
        }
      })
      .catch(() => {});
  }, []);

  const loadInsights = async () => {
    setLoadingInsights(true);
    setError(null);
    setLessonPlan(null);
    setPlanError(null);
    setSelectedErrorIdx(0);
    try {
      const data = await api.getEssayInsights({
        scope,
        assignment_id: scope === "assignment" ? selectedAssignmentId : null,
        class_period: scope === "student" ? "" : selectedPeriod,
        student_name: scope === "student" ? selectedStudent : "",
      });
      setInsights(data);
      if (scope === "student" && !selectedStudent && data.available_students.length > 0) {
        setSelectedStudent(data.available_students[0]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load performance insights");
    } finally {
      setLoadingInsights(false);
    }
  };

  useEffect(() => {
    if (scope === "assignment" && selectedAssignmentId === null && assignments.length > 0) {
      return;
    }
    void loadInsights();
  }, [scope, selectedAssignmentId, selectedPeriod, selectedStudent, assignments.length]);

  const handleGenerateLessonPlan = async (force = false) => {
    if (!insights || insights.submission_count === 0) return;
    setLoadingPlan(true);
    setPlanError(null);
    try {
      const plan = await api.generateEssayLessonPlan({
        scope,
        assignment_id: scope === "assignment" ? selectedAssignmentId : null,
        class_period: scope === "student" ? "" : selectedPeriod,
        student_name: scope === "student" ? selectedStudent : "",
        force,
      });
      setLessonPlan(plan);
    } catch (err) {
      setPlanError(err instanceof Error ? err.message : "Failed to generate lesson plan");
    } finally {
      setLoadingPlan(false);
    }
  };

  const sortedRubric = useMemo(() => {
    if (!insights) return [];
    const copy = [...insights.rubric_breakdown];
    copy.sort((a, b) => (rubricSortAsc ? a.avg_pct - b.avg_pct : b.avg_pct - a.avg_pct));
    return copy;
  }, [insights, rubricSortAsc]);

  const maxBucketCount = useMemo(() => {
    if (!insights || insights.distribution.length === 0) return 1;
    return Math.max(1, ...insights.distribution.map((d) => d.count));
  }, [insights]);

  const activeError = insights?.error_breakdown[selectedErrorIdx] ?? null;

  return (
    <div className="space-y-5">
      {/* Header + Scope Tabs + Print / Export PDF */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-2">
          <div className="flex items-center gap-2.5">
            <BarChart3 className="w-5 h-5 text-indigo-400" />
            <h1 className="text-xl font-bold text-slate-100">Performance Insights</h1>
          </div>

          <div className="flex items-center gap-1 text-xs no-print">
            {(
              [
                { id: "class", label: "Class" },
                { id: "assignment", label: "Assignment" },
                { id: "student", label: "Student" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setScope(tab.id)}
                className={`px-3 py-1.5 rounded-lg font-semibold border transition ${
                  scope === tab.id
                    ? "bg-indigo-500/20 border-indigo-400/50 text-indigo-200"
                    : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2 no-print">
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-indigo-300 transition"
          >
            <Download className="w-3.5 h-3.5" />
            Export as PDF
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold transition"
          >
            <Printer className="w-3.5 h-3.5" />
            Print
          </button>
        </div>
      </div>

      {/* Scope Selectors */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-wrap items-center gap-3 text-xs no-print">
        {scope === "assignment" && (
          <label className="flex items-center gap-2 flex-1 min-w-[240px]">
            <span className="text-slate-400 font-medium shrink-0">Assignment</span>
            <select
              value={selectedAssignmentId ?? ""}
              onChange={(e) => setSelectedAssignmentId(Number(e.target.value))}
              className="flex-1 max-w-md px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-medium focus:outline-none focus:border-indigo-400"
            >
              {assignments.length === 0 ? (
                <option value="">No assignments found</option>
              ) : (
                assignments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name} ({a.submission_count} graded)
                  </option>
                ))
              )}
            </select>
          </label>
        )}

        {(scope === "assignment" || scope === "class") && (
          <label className="flex items-center gap-2">
            <span className="text-slate-400 font-medium shrink-0">Class / Period</span>
            <select
              value={selectedPeriod}
              onChange={(e) => setSelectedPeriod(e.target.value)}
              className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-indigo-400"
            >
              <option value="">All Periods</option>
              {(insights?.available_periods ?? []).map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </label>
        )}

        {scope === "student" && (
          <label className="flex items-center gap-2 flex-1 min-w-[240px]">
            <span className="text-slate-400 font-medium shrink-0">Student</span>
            <select
              value={selectedStudent}
              onChange={(e) => setSelectedStudent(e.target.value)}
              className="flex-1 max-w-md px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 font-medium focus:outline-none focus:border-indigo-400"
            >
              {(insights?.available_students ?? []).length === 0 ? (
                <option value="">No named students yet</option>
              ) : (
                (insights?.available_students ?? []).map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))
              )}
            </select>
          </label>
        )}

        {insights && (
          <span className="ml-auto text-[11px] text-slate-400 tabular-nums">
            {insights.submission_count} essay{insights.submission_count === 1 ? "" : "s"} in scope
          </span>
        )}
      </div>

      {/* Print-only scope banner */}
      {insights && (
        <div className="hidden print:block border-b border-slate-300 pb-2">
          <div className="text-sm font-bold">
            {insights.scope_label} ({insights.submission_count} essays)
          </div>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loadingInsights && !insights ? (
        <div className="py-16 text-center text-sm text-slate-400">Loading insights...</div>
      ) : !insights || insights.submission_count === 0 ? (
        <div className="py-16 px-6 text-center bg-[#0d1424] border border-slate-800 rounded-xl space-y-2">
          <BarChart3 className="w-8 h-8 text-indigo-400 mx-auto opacity-80" />
          <div className="text-sm font-semibold text-slate-200">No graded essays in this view yet</div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Grade an assignment batch or switch the scope tab above to view score distributions, rubric breakdowns, error reports, and AI lesson-plan recommendations.
          </p>
        </div>
      ) : (
        <>
          {/* Top Metrics + Score Distribution */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
            {/* 3 KPI Stat Cards */}
            <div className="lg:col-span-6 grid grid-cols-3 gap-3">
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between print-card">
                <div className="text-xs text-slate-400 font-medium">Average Score</div>
                <div className="mt-2">
                  <div
                    className={`text-3xl font-extrabold tabular-nums ${
                      insights.avg_score !== null && insights.avg_score !== undefined
                        ? scoreColor(insights.avg_score)
                        : "text-slate-200"
                    }`}
                  >
                    {insights.avg_score !== null && insights.avg_score !== undefined
                      ? `${insights.avg_score.toFixed(1)}%`
                      : "—"}
                  </div>
                  {insights.scoring_mode === "points" &&
                    insights.avg_earned_points !== null &&
                    insights.avg_earned_points !== undefined && (
                      <div className="text-[11px] text-slate-400 tabular-nums mt-0.5">
                        {insights.avg_earned_points} / {insights.max_points} pts
                      </div>
                    )}
                </div>
              </div>

              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between print-card">
                <div className="text-xs text-slate-400 font-medium flex items-center gap-1.5">
                  Bottom 25%
                  <TrendingUp className="w-3.5 h-3.5 text-amber-400" />
                </div>
                <div className="mt-2">
                  <div className="text-3xl font-extrabold tabular-nums text-amber-400">
                    {insights.bottom25_avg !== null && insights.bottom25_avg !== undefined
                      ? `${insights.bottom25_avg.toFixed(1)}%`
                      : "—"}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">Needs support quartile</div>
                </div>
              </div>

              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between print-card">
                <div className="text-xs text-slate-400 font-medium flex items-center gap-1.5">
                  Top 25%
                  <Award className="w-3.5 h-3.5 text-emerald-400" />
                </div>
                <div className="mt-2">
                  <div className="text-3xl font-extrabold tabular-nums text-emerald-400">
                    {insights.top25_avg !== null && insights.top25_avg !== undefined
                      ? `${insights.top25_avg.toFixed(1)}%`
                      : "—"}
                  </div>
                  <div className="text-[11px] text-slate-500 mt-0.5">Top quartile avg</div>
                </div>
              </div>
            </div>

            {/* Score Distribution Histogram */}
            <div className="lg:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-4 flex flex-col justify-between print-card">
              <div className="flex items-center justify-between gap-2 mb-2">
                <div className="text-xs font-semibold text-slate-300">Score Distribution</div>
                <div className="flex items-center gap-3 text-[10px] text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-sm bg-amber-400" /> Bottom 25%
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-sm bg-indigo-500" /> Middle
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="w-2 h-2 rounded-sm bg-emerald-500" /> Top 25%
                  </span>
                </div>
              </div>

              <div className="h-24 flex items-end gap-1.5 pt-2">
                {insights.distribution.map((b) => {
                  const pctHeight = b.count > 0 ? Math.max(18, (b.count / maxBucketCount) * 100) : 6;
                  const colCls =
                    b.count === 0
                      ? "bg-slate-800/70"
                      : b.zone === "bottom25"
                      ? "bg-amber-400"
                      : b.zone === "top25"
                      ? "bg-emerald-500"
                      : "bg-indigo-500";
                  return (
                    <div
                      key={b.label}
                      className="flex-1 flex flex-col items-center justify-end h-full group"
                      title={`${b.label}: ${b.count} essay${b.count === 1 ? "" : "s"}`}
                    >
                      {b.count > 0 && (
                        <span className="text-[10px] text-slate-300 font-bold tabular-nums mb-0.5">
                          {b.count}
                        </span>
                      )}
                      <div
                        className={`w-full rounded-t-md transition-all ${colCls}`}
                        style={{ height: `${pctHeight}%` }}
                      />
                    </div>
                  );
                })}
              </div>

              <div className="flex items-center justify-between text-[10px] text-slate-500 mt-1.5 border-t border-slate-800/70 pt-1 tabular-nums">
                <span>0%</span>
                <span>50%</span>
                <span>100%</span>
              </div>
            </div>
          </div>

          {/* Main Two-Column Insights Body */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
            {/* Left Column: Rubric Breakdown + Error Report Breakdown + Timeline */}
            <div className="xl:col-span-6 space-y-5">
              {/* Rubric Breakdown */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4 print-card">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-bold text-slate-100">
                      Rubric Breakdown{insights.rubric_name ? `: ${insights.rubric_name}` : ""}
                    </h2>
                    <p className="text-[11px] text-slate-400">
                      Average performance across grading criteria
                    </p>
                  </div>

                  <button
                    type="button"
                    onClick={() => setRubricSortAsc((v) => !v)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 no-print"
                  >
                    <ArrowUpDown className="w-3 h-3 text-indigo-400" />
                    {rubricSortAsc ? "Lowest First" : "Highest First"}
                  </button>
                </div>

                <div className="space-y-3">
                  {sortedRubric.map((crit) => (
                    <div key={crit.name} className="space-y-1">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-slate-200">{crit.name}</span>
                        <span className="tabular-nums text-slate-300 font-bold">
                          {crit.avg_score} / {crit.max_points}{" "}
                          <span className="text-slate-400 font-normal">({crit.avg_pct.toFixed(0)}%)</span>
                        </span>
                      </div>
                      <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${barColor(crit.avg_pct)}`}
                          style={{ width: `${Math.min(100, Math.max(2, crit.avg_pct))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Error Report Breakdown */}
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4 print-card">
                <div>
                  <h2 className="text-sm font-bold text-slate-100">Error Report Breakdown</h2>
                  <p className="text-[11px] text-slate-400">
                    Click any category segment below to inspect real student examples and teaching tips
                  </p>
                </div>

                {insights.error_breakdown.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No line-level revision notes recorded for this scope yet.
                  </p>
                ) : (
                  <>
                    {/* Segmented Multi-Color Bar */}
                    <div className="h-4 rounded-lg overflow-hidden flex gap-0.5 bg-slate-900 p-0.5">
                      {insights.error_breakdown.map((cat, idx) => (
                        <button
                          key={cat.category}
                          type="button"
                          onClick={() => setSelectedErrorIdx(idx)}
                          title={`${cat.category}: ${cat.count} (${cat.pct}%)`}
                          style={{
                            width: `${Math.max(6, cat.pct)}%`,
                            backgroundColor: cat.color,
                            opacity: selectedErrorIdx === idx ? 1 : 0.65,
                          }}
                          className={`h-full rounded-sm transition-opacity ${
                            selectedErrorIdx === idx ? "ring-2 ring-white/80" : "hover:opacity-90"
                          }`}
                        />
                      ))}
                    </div>

                    {/* Category Legend Pills */}
                    <div className="flex flex-wrap gap-1.5">
                      {insights.error_breakdown.map((cat, idx) => (
                        <button
                          key={cat.category}
                          type="button"
                          onClick={() => setSelectedErrorIdx(idx)}
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-medium transition ${
                            selectedErrorIdx === idx
                              ? "bg-slate-800 border-slate-600 text-slate-100"
                              : "bg-slate-950/60 border-slate-800 text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          <span
                            className="w-2 h-2 rounded-full shrink-0"
                            style={{ backgroundColor: cat.color }}
                          />
                          {cat.category}
                          <span className="text-slate-400 tabular-nums">({cat.count})</span>
                        </button>
                      ))}
                    </div>

                    {/* Selected Category Detail */}
                    {activeError && (
                      <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 space-y-3">
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-xs font-bold text-slate-100">
                            <span
                              className="w-2.5 h-2.5 rounded-full"
                              style={{ backgroundColor: activeError.color }}
                            />
                            {activeError.category}
                          </div>
                          <span className="text-[11px] text-slate-400 tabular-nums">
                            {activeError.count} occurrences ({activeError.pct.toFixed(0)}%)
                          </span>
                        </div>

                        <p className="text-xs text-slate-300 leading-relaxed">
                          <span className="font-semibold text-indigo-300">Suggestion to improve: </span>
                          {activeError.suggestion}
                        </p>

                        {activeError.examples.length > 0 && (
                          <div className="space-y-2 pt-1">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                              Top Error Examples from Submissions
                            </div>
                            {activeError.examples.map((ex, i) => (
                              <div
                                key={i}
                                className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 text-xs space-y-1"
                              >
                                <div className="text-rose-300/90 line-through">{ex.original}</div>
                                <div className="text-emerald-300 font-medium">{ex.suggestion}</div>
                                <div className="text-[10px] text-slate-500 flex justify-between gap-2">
                                  <span>{ex.reason}</span>
                                  <span>— {ex.student_name}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>

              {/* Assignment / Scope Dual-Judge Calibration Rollup */}
              {insights.dual_judge_rollup && insights.dual_judge_rollup.calibrated_count > 0 && (
                <div className="bg-[#0d1424] border border-indigo-500/30 rounded-xl p-5 space-y-3 print-card">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Scale className="w-4 h-4 text-indigo-300" />
                      <h2 className="text-sm font-bold text-slate-100">
                        Dual-Judge Calibration Rollup (Local vs. Gemini)
                      </h2>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                      <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 font-medium tabular-nums">
                        {insights.dual_judge_rollup.calibrated_count} /{" "}
                        {insights.dual_judge_rollup.total_submissions} calibrated
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full font-semibold tabular-nums ${
                          insights.dual_judge_rollup.agreement_rate_pct >= 80
                            ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                            : "bg-amber-500/15 text-amber-300 border border-amber-500/30"
                        }`}
                      >
                        {insights.dual_judge_rollup.agreement_rate_pct.toFixed(0)}% agreement
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full font-semibold tabular-nums ${
                          Math.abs(insights.dual_judge_rollup.avg_signed_bias_pct) <= 3
                            ? "bg-slate-800 text-slate-300"
                            : insights.dual_judge_rollup.avg_signed_bias_pct < 0
                            ? "bg-amber-500/15 text-amber-300 border border-amber-500/30"
                            : "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                        }`}
                      >
                        {Math.abs(insights.dual_judge_rollup.avg_signed_bias_pct) <= 1
                          ? "Balanced"
                          : insights.dual_judge_rollup.avg_signed_bias_pct < 0
                          ? `Local ${Math.abs(insights.dual_judge_rollup.avg_signed_bias_pct).toFixed(1)}% stricter`
                          : `Local +${insights.dual_judge_rollup.avg_signed_bias_pct.toFixed(1)}% lenient`}
                      </span>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2.5 text-xs">
                    <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                      <div className="text-[10px] uppercase tracking-wider text-slate-500">
                        Local Avg
                      </div>
                      <div className="text-sm font-bold text-slate-100 tabular-nums mt-0.5">
                        {insights.dual_judge_rollup.avg_local_pct.toFixed(1)}%
                      </div>
                    </div>
                    <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                      <div className="text-[10px] uppercase tracking-wider text-slate-500">
                        Gemini Avg
                      </div>
                      <div className="text-sm font-bold text-slate-100 tabular-nums mt-0.5">
                        {insights.dual_judge_rollup.avg_cloud_pct.toFixed(1)}%
                      </div>
                    </div>
                    <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                      <div className="text-[10px] uppercase tracking-wider text-slate-500">
                        Mean Abs Drift
                      </div>
                      <div className="text-sm font-bold text-indigo-300 tabular-nums mt-0.5">
                        {insights.dual_judge_rollup.avg_abs_diff_pct.toFixed(1)}%
                      </div>
                    </div>
                  </div>

                  {insights.dual_judge_rollup.criteria_bias.length > 0 && (
                    <div className="overflow-x-auto">
                      <table className="w-full text-[11px] text-left">
                        <thead>
                          <tr className="border-b border-slate-800 text-slate-400">
                            <th className="py-1.5 pr-2 font-medium">Criterion</th>
                            <th className="py-1.5 px-2 text-right font-medium">Local</th>
                            <th className="py-1.5 px-2 text-right font-medium">Gemini</th>
                            <th className="py-1.5 px-2 text-right font-medium">Bias</th>
                            <th className="py-1.5 pl-2 text-right font-medium">Flagged</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-800/70">
                          {insights.dual_judge_rollup.criteria_bias.map((c) => (
                            <tr key={c.name}>
                              <td className="py-1.5 pr-2 font-medium text-slate-200">{c.name}</td>
                              <td className="py-1.5 px-2 text-right tabular-nums text-slate-300">
                                {c.avg_local_pct.toFixed(1)}%
                              </td>
                              <td className="py-1.5 px-2 text-right tabular-nums text-slate-300">
                                {c.avg_cloud_pct.toFixed(1)}%
                              </td>
                              <td
                                className={`py-1.5 px-2 text-right tabular-nums font-semibold ${
                                  Math.abs(c.avg_signed_bias_pct) > 10
                                    ? "text-amber-300"
                                    : "text-slate-300"
                                }`}
                              >
                                {c.avg_signed_bias_pct >= 0 ? "+" : ""}
                                {c.avg_signed_bias_pct.toFixed(1)}%
                              </td>
                              <td className="py-1.5 pl-2 text-right tabular-nums">
                                {c.flagged_count > 0 ? (
                                  <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/35 text-rose-300 font-semibold">
                                    {c.flagged_count}
                                  </span>
                                ) : (
                                  <span className="text-slate-500">0</span>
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

              {/* Score Growth Timeline (especially useful in Student / Class view) */}
              {insights.timeline.length >= 2 && (
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3 print-card">
                  <h2 className="text-sm font-bold text-slate-100">Submission Trend</h2>
                  <div className="space-y-2 max-h-56 overflow-y-auto">
                    {insights.timeline.map((pt) => (
                      <div
                        key={pt.id}
                        className="flex items-center justify-between gap-3 text-xs bg-slate-950/60 border border-slate-800/80 rounded-lg px-3 py-2"
                      >
                        <div className="min-w-0">
                          <div className="font-medium text-slate-200 truncate">{pt.title}</div>
                          <div className="text-[10px] text-slate-500">
                            {pt.assignment_name ? `${pt.assignment_name} · ` : ""}
                            {new Date(pt.date).toLocaleDateString()}
                          </div>
                        </div>
                        <div className={`font-bold tabular-nums shrink-0 ${scoreColor(pt.overall_score)}`}>
                          {pt.overall_score.toFixed(1)}% ({pt.letter_grade})
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Right Column: Recommendations to Improve Lesson Plan */}
            <div className="xl:col-span-6 bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4 print-card">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-bold text-slate-100">
                    Recommendations to Improve Lesson Plan
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    Targeted teaching priorities synthesized from rubric scores and recurring errors
                  </p>
                </div>

                <button
                  type="button"
                  disabled={loadingPlan}
                  onClick={() => void handleGenerateLessonPlan(Boolean(lessonPlan))}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-45 transition no-print"
                >
                  {loadingPlan ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      Analyzing...
                    </>
                  ) : lessonPlan ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5" />
                      Regenerate
                    </>
                  ) : (
                    <>
                      <Sparkles className="w-3.5 h-3.5" />
                      Generate AI Lesson Plan
                    </>
                  )}
                </button>
              </div>

              {planError && (
                <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
                  {planError}
                </div>
              )}

              {!lessonPlan ? (
                /* Instant Deterministic Preview before AI Lesson Plan is generated */
                <div className="space-y-4">
                  <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-4 space-y-3">
                    <div className="flex items-center gap-2 text-xs font-bold text-indigo-300">
                      <Target className="w-4 h-4" />
                      Focus on... (Preview from Scores)
                    </div>
                    {insights.rubric_breakdown.slice(0, 2).map((c) => (
                      <div key={c.name} className="space-y-1 text-xs">
                        <div className="font-semibold text-slate-100">
                          {c.name}{" "}
                          <span className="text-amber-400 tabular-nums">
                            ({c.avg_score}/{c.max_points} · {c.avg_pct.toFixed(0)}%)
                          </span>
                        </div>
                        {c.top_feedback && (
                          <p className="text-[11px] text-slate-400 leading-relaxed">• {c.top_feedback}</p>
                        )}
                      </div>
                    ))}
                  </div>

                  {insights.rubric_breakdown.length > 2 && (
                    <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-4 space-y-2">
                      <div className="flex items-center gap-2 text-xs font-bold text-emerald-400">
                        <CheckCircle2 className="w-4 h-4" />
                        Spend less time on... (Preview from Scores)
                      </div>
                      {(() => {
                        const strongest =
                          insights.rubric_breakdown[insights.rubric_breakdown.length - 1];
                        return (
                          <div className="text-xs space-y-1">
                            <div className="font-semibold text-slate-100">
                              {strongest.name}{" "}
                              <span className="text-emerald-400 tabular-nums">
                                ({strongest.avg_score}/{strongest.max_points} · {strongest.avg_pct.toFixed(0)}%)
                              </span>
                            </div>
                            <p className="text-[11px] text-slate-400">
                              Highest-scoring criterion across {insights.submission_count} submissions.
                            </p>
                          </div>
                        );
                      })()}
                    </div>
                  )}

                  <p className="text-[11px] text-slate-500 text-center no-print">
                    Click <span className="text-indigo-300 font-semibold">Generate AI Lesson Plan</span> above for tailored mini-lessons &amp; concrete classroom activities (cached automatically per batch).
                  </p>
                </div>
              ) : (
                /* Full Gemini Lesson Plan Recommendations */
                <div className="space-y-5">
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 text-xs font-bold text-indigo-300">
                      <Target className="w-4 h-4" />
                      Focus on...
                    </div>
                    {lessonPlan.focus_on.map((item, idx) => (
                      <div
                        key={idx}
                        className="bg-slate-950/65 border border-slate-800 rounded-xl p-4 space-y-2"
                      >
                        <div className="text-xs font-bold text-slate-100">{item.topic}</div>
                        <p className="text-xs text-slate-300 leading-relaxed">{item.summary}</p>
                        {item.bullets.length > 0 && (
                          <ul className="space-y-1 text-[11px] text-slate-400 pt-1">
                            {item.bullets.map((b, bi) => (
                              <li key={bi}>• {b}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ))}
                  </div>

                  {lessonPlan.spend_less_time_on.length > 0 && (
                    <div className="space-y-3">
                      <div className="flex items-center gap-2 text-xs font-bold text-emerald-400">
                        <CheckCircle2 className="w-4 h-4" />
                        Spend less time on...
                      </div>
                      {lessonPlan.spend_less_time_on.map((item, idx) => (
                        <div
                          key={idx}
                          className="bg-slate-950/65 border border-emerald-500/20 rounded-xl p-4 space-y-2"
                        >
                          <div className="text-xs font-bold text-slate-100">{item.topic}</div>
                          <p className="text-xs text-slate-300 leading-relaxed">{item.summary}</p>
                          {item.bullets.length > 0 && (
                            <ul className="space-y-1 text-[11px] text-slate-400 pt-1">
                              {item.bullets.map((b, bi) => (
                                <li key={bi}>• {b}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  <div className="text-[10px] text-slate-500 flex justify-between pt-1 border-t border-slate-800/70">
                    <span>
                      {lessonPlan.cached ? "Loaded from cache" : "Freshly generated"} ·{" "}
                      {lessonPlan.model_used}
                    </span>
                    <span>{new Date(lessonPlan.generated_at).toLocaleString()}</span>
                  </div>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
