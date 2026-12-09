import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Archive,
  ArrowRight,
  Calendar,
  ClipboardCheck,
  ClipboardList,
  Copy,
  Download,
  FileUp,
  Loader2,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  ShieldAlert,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type { EssayAssignment, EssayRubric, EssaySubmissionDetail } from "../types";

interface Props {
  onGradeAssignment: (assignmentId: number) => void;
  onReviewAssignment: (assignmentId: number) => void;
}

type StatusTab = "active" | "archived" | "all";
type SortMode = "newest" | "due" | "graded" | "lowest";

const GRADE_LEVELS = [
  "Middle School",
  "High School",
  "AP / Honors",
  "College / University",
  "College Admissions",
];

function scoreColor(score: number): string {
  if (score >= 90) return "text-emerald-400";
  if (score >= 80) return "text-cyan-400";
  if (score >= 70) return "text-amber-400";
  return "text-rose-400";
}

function csvCell(val: unknown): string {
  const s = String(val ?? "");
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export const EssayAssignmentsPage: React.FC<Props> = ({
  onGradeAssignment,
  onReviewAssignment,
}) => {
  const [assignments, setAssignments] = useState<EssayAssignment[]>([]);
  const [rubrics, setRubrics] = useState<EssayRubric[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [statusTab, setStatusTab] = useState<StatusTab>("active");
  const [rubricFilter, setRubricFilter] = useState<string>("All");
  const [sortBy, setSortBy] = useState<SortMode>("newest");
  const [search, setSearch] = useState("");
  const [exportingId, setExportingId] = useState<number | null>(null);

  // Create / Edit / Duplicate Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [rubricId, setRubricId] = useState("expository");
  const [gradeLevel, setGradeLevel] = useState("Middle School");
  const [classPeriod, setClassPeriod] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [promptText, setPromptText] = useState("");
  const [extractingPrompt, setExtractingPrompt] = useState(false);
  const [saving, setSaving] = useState(false);

  // Delete confirmation modal
  const [deleteTarget, setDeleteTarget] = useState<EssayAssignment | null>(null);
  const [deleting, setDeleting] = useState(false);

  const promptFileRef = useRef<HTMLInputElement>(null);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [aList, rList] = await Promise.all([
        api.getEssayAssignments(),
        api.getEssayRubrics(),
      ]);
      setAssignments(aList);
      setRubrics(rList);
      if (rList.length > 0 && !rList.some((r) => r.id === rubricId)) {
        setRubricId(rList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load assignments");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const overviewStats = useMemo(() => {
    const activeCount = assignments.filter((a) => !a.is_archived).length;
    const archivedCount = assignments.filter((a) => a.is_archived).length;
    const totalGraded = assignments.reduce((acc, a) => acc + a.submission_count, 0);
    const totalFlags = assignments.reduce((acc, a) => acc + (a.ai_flagged_count || 0), 0);

    let weightedSum = 0;
    let weightedCount = 0;
    for (const a of assignments) {
      if (a.submission_count > 0 && a.avg_score !== null && a.avg_score !== undefined) {
        weightedSum += a.avg_score * a.submission_count;
        weightedCount += a.submission_count;
      }
    }
    const overallAvg = weightedCount > 0 ? Math.round((weightedSum / weightedCount) * 10) / 10 : null;
    return { activeCount, archivedCount, totalGraded, totalFlags, overallAvg };
  }, [assignments]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = assignments.filter((a) => {
      if (statusTab === "active" && a.is_archived) return false;
      if (statusTab === "archived" && !a.is_archived) return false;
      if (rubricFilter !== "All" && a.rubric_id !== rubricFilter) return false;
      if (!q) return true;
      return (
        a.name.toLowerCase().includes(q) ||
        a.class_period.toLowerCase().includes(q) ||
        a.rubric_name.toLowerCase().includes(q) ||
        a.prompt_text.toLowerCase().includes(q)
      );
    });

    const sorted = [...list];
    if (sortBy === "due") {
      sorted.sort((a, b) => {
        if (!a.due_date && !b.due_date) return b.id - a.id;
        if (!a.due_date) return 1;
        if (!b.due_date) return -1;
        return a.due_date.localeCompare(b.due_date);
      });
    } else if (sortBy === "graded") {
      sorted.sort((a, b) => b.submission_count - a.submission_count || b.id - a.id);
    } else if (sortBy === "lowest") {
      sorted.sort((a, b) => {
        const av = a.avg_score ?? 999;
        const bv = b.avg_score ?? 999;
        return av - bv;
      });
    } else {
      sorted.sort((a, b) => b.id - a.id);
    }
    return sorted;
  }, [assignments, statusTab, rubricFilter, sortBy, search]);

  const openCreate = () => {
    setEditingId(null);
    setName("");
    setRubricId(rubrics[0]?.id ?? "expository");
    setGradeLevel("Middle School");
    setClassPeriod("");
    setDueDate("");
    setPromptText("");
    setError(null);
    setModalOpen(true);
  };

  const openEdit = (a: EssayAssignment) => {
    setEditingId(a.id);
    setName(a.name);
    setRubricId(a.rubric_id);
    setGradeLevel(a.grade_level || "Middle School");
    setClassPeriod(a.class_period || "");
    setDueDate(a.due_date || "");
    setPromptText(a.prompt_text || "");
    setError(null);
    setModalOpen(true);
  };

  const openDuplicate = (a: EssayAssignment) => {
    setEditingId(null);
    setName(`${a.name} (Copy)`);
    setRubricId(a.rubric_id);
    setGradeLevel(a.grade_level || "Middle School");
    setClassPeriod(a.class_period || "");
    setDueDate(a.due_date || "");
    setPromptText(a.prompt_text || "");
    setError(null);
    setModalOpen(true);
  };

  const handlePromptFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setExtractingPrompt(true);
    setError(null);
    try {
      const res = await api.extractEssayFile(file);
      const extracted = (res.text || "").trim();
      if (extracted) {
        setPromptText((prev) => (prev.trim() ? `${prev.trim()}\n\n${extracted}` : extracted));
      }
      if (!name.trim() && res.detected_title) {
        setName(res.detected_title);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import prompt from file");
    } finally {
      setExtractingPrompt(false);
      if (promptFileRef.current) promptFileRef.current.value = "";
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    const payload = {
      name: name.trim(),
      rubric_id: rubricId,
      grade_level: gradeLevel,
      class_period: classPeriod.trim(),
      due_date: dueDate.trim(),
      prompt_text: promptText.trim(),
    };
    try {
      if (editingId !== null) {
        await api.updateEssayAssignment(editingId, payload);
      } else {
        await api.createEssayAssignment(payload);
      }
      setModalOpen(false);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save assignment");
    } finally {
      setSaving(false);
    }
  };

  const handleToggleArchive = async (a: EssayAssignment) => {
    try {
      await api.archiveEssayAssignment(a.id, !a.is_archived);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update archive status");
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await api.deleteEssayAssignment(deleteTarget.id);
      setDeleteTarget(null);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete assignment");
    } finally {
      setDeleting(false);
    }
  };

  const handleExportAssignmentCsv = async (a: EssayAssignment) => {
    setExportingId(a.id);
    try {
      const allSubs = await api.getEssaySubmissions();
      const matching = allSubs.filter((s) => s.assignment_id === a.id);
      if (matching.length === 0) return;

      const details = (
        await Promise.all(matching.map((s) => api.getEssaySubmission(s.id).catch(() => null)))
      ).filter((d): d is EssaySubmissionDetail => d !== null);

      const first = details[0];
      const criteriaHeaders = first ? first.criteria_scores.map((c) => `${c.name} (${c.max_points})`) : [];
      const header = [
        "Student Name",
        "Class / Period",
        "Essay Title",
        "Assignment",
        "Grade Level",
        "Rubric",
        "Word Count",
        ...criteriaHeaders,
        "Earned Points",
        "Max Points",
        "Score %",
        "Letter Grade",
        "AI Risk",
        "AI Likelihood %",
        "Summary",
      ];

      const rows = details.map((r) => {
        const critCols = criteriaHeaders.map((_, idx) => r.criteria_scores[idx]?.score ?? "");
        return [
          r.student_name || "Unnamed Student",
          r.class_period || a.class_period || "",
          r.title,
          a.name,
          r.grade_level,
          r.rubric_name,
          r.word_count,
          ...critCols,
          r.earned_points,
          r.max_points,
          r.overall_score.toFixed(1),
          r.letter_grade,
          r.ai_risk_level || "Low",
          r.ai_risk_score !== null && r.ai_risk_score !== undefined ? r.ai_risk_score.toFixed(0) : "",
          r.summary,
        ]
          .map(csvCell)
          .join(",");
      });

      const csv = [header.map(csvCell).join(","), ...rows].join("\r\n");
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const slug = a.name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "");
      const link = document.createElement("a");
      link.href = url;
      link.download = `${slug || "assignment"}-gradebook.csv`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export CSV");
    } finally {
      setExportingId(null);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <ClipboardList className="w-5 h-5 text-indigo-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Assignments</h1>
            <p className="text-xs text-slate-400">
              Teacher command center — each assignment links to 1 rubric, tracks class progress &amp; reteach focus, and launches grading or review
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold transition"
        >
          <Plus className="w-3.5 h-3.5" />
          New Assignment
        </button>
      </div>

      {/* Top 4-Stat Command Center Strip */}
      {assignments.length > 0 && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Active Assignments
            </div>
            <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
              {overviewStats.activeCount}{" "}
              {overviewStats.archivedCount > 0 && (
                <span className="text-xs font-normal text-slate-500">
                  ({overviewStats.archivedCount} archived)
                </span>
              )}
            </div>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Total Essays Graded
            </div>
            <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
              {overviewStats.totalGraded}
            </div>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Overall Average
            </div>
            <div
              className={`text-base font-bold tabular-nums mt-0.5 ${
                overviewStats.overallAvg !== null
                  ? scoreColor(overviewStats.overallAvg)
                  : "text-slate-500"
              }`}
            >
              {overviewStats.overallAvg !== null ? `${overviewStats.overallAvg.toFixed(1)}%` : "—"}
            </div>
          </div>

          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              AI Review Flags
            </div>
            <div
              className={`text-base font-bold tabular-nums mt-0.5 ${
                overviewStats.totalFlags > 0 ? "text-rose-400" : "text-emerald-400"
              }`}
            >
              {overviewStats.totalFlags}{" "}
              <span className="text-xs font-normal text-slate-400">elevated / high</span>
            </div>
          </div>
        </div>
      )}

      {/* Archive Tabs, Rubric Filter, Sort & Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5 text-xs">
            {(
              [
                { id: "active", label: `Active (${overviewStats.activeCount})` },
                { id: "archived", label: `Archived (${overviewStats.archivedCount})` },
                { id: "all", label: `All (${assignments.length})` },
              ] as const
            ).map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setStatusTab(t.id)}
                className={`px-2.5 py-1.5 rounded-md font-medium transition tabular-nums ${
                  statusTab === t.id
                    ? "bg-indigo-500/20 text-indigo-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          <select
            value={rubricFilter}
            onChange={(e) => setRubricFilter(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-indigo-400"
          >
            <option value="All">All Rubrics ({rubrics.length})</option>
            {rubrics.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortMode)}
            className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-indigo-400"
          >
            <option value="newest">Sort: Newest</option>
            <option value="due">Sort: Due Date</option>
            <option value="graded">Sort: Most Graded</option>
            <option value="lowest">Sort: Lowest Avg</option>
          </select>
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter assignments, period..."
            className="w-60 pl-8 pr-3 py-1.5 text-xs rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-400"
          />
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading && assignments.length === 0 ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading assignments...</div>
      ) : filtered.length === 0 ? (
        <div className="py-14 px-6 text-center bg-[#0d1424] border border-slate-800 rounded-xl space-y-3">
          <div className="w-11 h-11 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400 flex items-center justify-center mx-auto">
            <ClipboardList className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-slate-200">
            {assignments.length === 0
              ? "No assignments created yet"
              : "No assignments match your current filter"}
          </div>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Create an assignment with a rubric, grade level (default Middle School), optional class period, due date, and prompt before grading submissions.
          </p>
          {assignments.length === 0 && (
            <button
              type="button"
              onClick={openCreate}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold"
            >
              <Plus className="w-3.5 h-3.5" />
              Create First Assignment
            </button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filtered.map((a) => {
            const dist = a.grade_distribution || { a: 0, b: 0, c: 0, df: 0 };
            const totalDist = Math.max(1, a.submission_count);
            return (
              <div
                key={a.id}
                className={`bg-[#0d1424] border rounded-xl p-4 flex flex-col justify-between gap-4 transition ${
                  a.is_archived
                    ? "border-slate-800/60 opacity-80"
                    : "border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="space-y-3">
                  {/* Card Header & Quick Utility Actions */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-1 min-w-0">
                      <h2 className="text-sm font-bold text-slate-100 leading-snug">{a.name}</h2>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-semibold">
                          {a.grade_level}
                        </span>
                        {a.class_period && (
                          <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 font-medium">
                            {a.class_period}
                          </span>
                        )}
                        {a.due_date && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 tabular-nums">
                            <Calendar className="w-2.5 h-2.5 text-slate-400" />
                            Due {a.due_date}
                          </span>
                        )}
                        {a.is_archived && (
                          <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-400 font-medium">
                            Archived
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => openDuplicate(a)}
                        className="p-1.5 rounded text-slate-400 hover:text-cyan-300 hover:bg-slate-800"
                        title="Duplicate assignment"
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleToggleArchive(a)}
                        className="p-1.5 rounded text-slate-400 hover:text-amber-300 hover:bg-slate-800"
                        title={a.is_archived ? "Unarchive assignment" : "Archive assignment"}
                      >
                        {a.is_archived ? (
                          <RotateCcw className="w-3.5 h-3.5" />
                        ) : (
                          <Archive className="w-3.5 h-3.5" />
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => openEdit(a)}
                        className="p-1.5 rounded text-slate-400 hover:text-indigo-300 hover:bg-slate-800"
                        title="Edit assignment"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteTarget(a)}
                        className="p-1.5 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                        title="Delete assignment"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Linked Rubric Pill (1 Rubric per Assignment) */}
                  <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-500/10 border border-indigo-500/25 text-[11px] text-indigo-300">
                    <ClipboardCheck className="w-3.5 h-3.5 shrink-0" />
                    <span className="font-semibold">{a.rubric_name}</span>
                    <span className="text-indigo-400/80">
                      · {a.rubric_scoring_mode === "points" ? `${a.rubric_total_points} pts` : "100%"}
                    </span>
                  </div>

                  {a.prompt_text && (
                    <p className="text-xs text-slate-400 line-clamp-2 leading-relaxed">
                      {a.prompt_text}
                    </p>
                  )}

                  {/* Rich Per-Assignment Analytics (shown once graded) */}
                  {a.submission_count > 0 && (
                    <div className="bg-slate-950/60 border border-slate-800/80 rounded-lg p-3 space-y-2.5">
                      <div className="flex items-baseline justify-between gap-2 text-xs">
                        <div>
                          <span
                            className={`text-sm font-extrabold tabular-nums ${
                              a.avg_score !== null && a.avg_score !== undefined
                                ? scoreColor(a.avg_score)
                                : "text-slate-300"
                            }`}
                          >
                            Avg {a.avg_score?.toFixed(1)}%
                          </span>
                          {a.rubric_scoring_mode === "points" &&
                            a.avg_earned_points !== null &&
                            a.avg_earned_points !== undefined && (
                              <span className="ml-1.5 text-[11px] text-slate-400 tabular-nums">
                                ({a.avg_earned_points}/{a.rubric_total_points} pts)
                              </span>
                            )}
                        </div>
                        {a.min_score !== null &&
                          a.min_score !== undefined &&
                          a.max_score !== null &&
                          a.max_score !== undefined && (
                            <span className="text-[10px] text-slate-400 tabular-nums">
                              Range {a.min_score.toFixed(0)}–{a.max_score.toFixed(0)}%
                            </span>
                          )}
                      </div>

                      {/* Mini Grade Distribution Bar */}
                      <div className="space-y-1">
                        <div className="h-2 rounded-full bg-slate-800 overflow-hidden flex">
                          {dist.a > 0 && (
                            <div
                              className="bg-emerald-500 h-full"
                              style={{ width: `${(dist.a / totalDist) * 100}%` }}
                              title={`A: ${dist.a}`}
                            />
                          )}
                          {dist.b > 0 && (
                            <div
                              className="bg-cyan-400 h-full"
                              style={{ width: `${(dist.b / totalDist) * 100}%` }}
                              title={`B: ${dist.b}`}
                            />
                          )}
                          {dist.c > 0 && (
                            <div
                              className="bg-amber-400 h-full"
                              style={{ width: `${(dist.c / totalDist) * 100}%` }}
                              title={`C: ${dist.c}`}
                            />
                          )}
                          {dist.df > 0 && (
                            <div
                              className="bg-rose-500 h-full"
                              style={{ width: `${(dist.df / totalDist) * 100}%` }}
                              title={`D/F: ${dist.df}`}
                            />
                          )}
                        </div>
                        <div className="flex items-center justify-between text-[10px] text-slate-400 tabular-nums">
                          <span className="text-emerald-400">A:{dist.a}</span>
                          <span className="text-cyan-400">B:{dist.b}</span>
                          <span className="text-amber-400">C:{dist.c}</span>
                          <span className="text-rose-400">D/F:{dist.df}</span>
                        </div>
                      </div>

                      {/* Reteach Focus + AI Flag Count */}
                      <div className="flex flex-wrap items-center justify-between gap-1.5 text-[10px] pt-1 border-t border-slate-800/70">
                        {a.weakest_criterion ? (
                          <span className="text-amber-300 truncate max-w-[68%]">
                            Reteach: <span className="font-semibold">{a.weakest_criterion}</span>{" "}
                            <span className="tabular-nums text-slate-400">
                              ({a.weakest_criterion_pct?.toFixed(0)}%)
                            </span>
                          </span>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}

                        <span
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border font-semibold tabular-nums ${
                            a.ai_flagged_count > 0
                              ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                              : "bg-emerald-500/10 border-emerald-500/25 text-emerald-300"
                          }`}
                        >
                          <ShieldAlert className="w-2.5 h-2.5" />
                          {a.ai_flagged_count} AI {a.ai_flagged_count === 1 ? "flag" : "flags"}
                        </span>
                      </div>

                      {/* Per-Period Submission Breakdown */}
                      {a.period_breakdown && a.period_breakdown.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1 pt-0.5">
                          {a.period_breakdown.map((p) => (
                            <span
                              key={p.period}
                              className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-cyan-300 tabular-nums"
                            >
                              {p.period}: {p.count}
                              {p.avg_score !== null && p.avg_score !== undefined
                                ? ` · ${p.avg_score.toFixed(0)}%`
                                : ""}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Footer Actions */}
                <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between gap-2">
                  <div className="text-[11px] text-slate-400 tabular-nums">
                    <span className="font-semibold text-slate-200">{a.submission_count}</span> graded
                  </div>

                  <div className="flex items-center gap-1.5">
                    {a.submission_count > 0 && (
                      <>
                        <button
                          type="button"
                          disabled={exportingId === a.id}
                          onClick={() => void handleExportAssignmentCsv(a)}
                          title="Export assignment gradebook CSV"
                          className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-emerald-300 disabled:opacity-45 transition"
                        >
                          {exportingId === a.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Download className="w-3.5 h-3.5" />
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => onReviewAssignment(a.id)}
                          className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-semibold text-indigo-300 transition"
                        >
                          Review ({a.submission_count})
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => onGradeAssignment(a.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold transition"
                    >
                      Grade Essays
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Create / Edit Assignment Modal */}
      {modalOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleSave}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-xl w-full p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-100">
                {editingId !== null ? "Edit Assignment" : "New Assignment"}
              </h2>
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <label className="sm:col-span-2 space-y-1">
                <span className="text-slate-300 font-medium block">Assignment Name</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Industrial Revolution Expository Essay"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Grading Rubric (1 per assignment)</span>
                <select
                  value={rubricId}
                  onChange={(e) => setRubricId(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-indigo-400"
                >
                  {rubrics.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name} ({r.scoring_mode === "points" ? `${r.total_points} pts` : "100%"})
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Grade Level</span>
                <select
                  value={gradeLevel}
                  onChange={(e) => setGradeLevel(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-indigo-400"
                >
                  {GRADE_LEVELS.map((lvl) => (
                    <option key={lvl} value={lvl}>
                      {lvl}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Class / Period (optional)</span>
                <input
                  type="text"
                  value={classPeriod}
                  onChange={(e) => setClassPeriod(e.target.value)}
                  placeholder="e.g. Period 3 ELA"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Due Date (optional)</span>
                <input
                  type="date"
                  value={dueDate}
                  onChange={(e) => setDueDate(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 focus:outline-none focus:border-indigo-400"
                />
              </label>
            </div>

            <div className="space-y-1.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-slate-300 font-medium">Assignment Prompt (optional)</span>
                <div>
                  <input
                    ref={promptFileRef}
                    type="file"
                    accept=".docx,.pdf,.txt,.md,.png,.jpg,.jpeg,.webp"
                    onChange={handlePromptFileUpload}
                    className="hidden"
                  />
                  <button
                    type="button"
                    disabled={extractingPrompt}
                    onClick={() => promptFileRef.current?.click()}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-indigo-300 disabled:opacity-45"
                  >
                    {extractingPrompt ? (
                      <Loader2 className="w-3 h-3 animate-spin" />
                    ) : (
                      <FileUp className="w-3 h-3" />
                    )}
                    {extractingPrompt ? "Importing..." : "Import Prompt (.docx / .pdf / Image)"}
                  </button>
                </div>
              </div>
              <textarea
                value={promptText}
                onChange={(e) => setPromptText(e.target.value)}
                rows={4}
                placeholder="Paste the essay prompt, writing instructions, or import your prompt sheet..."
                className="w-full px-3 py-2 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
              />
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="px-3.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving || !name.trim()}
                className="px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-45"
              >
                {saving ? "Saving..." : editingId !== null ? "Save Changes" : "Create Assignment"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-md w-full p-5 space-y-4 shadow-2xl">
            <div className="space-y-1">
              <h2 className="text-sm font-bold text-slate-100">Delete Assignment?</h2>
              <p className="text-xs text-slate-400 leading-relaxed">
                Are you sure you want to delete{" "}
                <span className="font-semibold text-slate-200">&ldquo;{deleteTarget.name}&rdquo;</span>?
                All {deleteTarget.submission_count} previously graded essays will remain safely in Essay History.
              </p>
            </div>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                disabled={deleting}
                onClick={() => setDeleteTarget(null)}
                className="px-3.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={() => void confirmDelete()}
                className="px-4 py-2 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 text-xs font-bold disabled:opacity-45"
              >
                {deleting ? "Deleting..." : "Delete Assignment"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
