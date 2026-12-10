import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Eye,
  EyeOff,
  FilePenLine,
  History,
  LayoutGrid,
  Lightbulb,
  Loader2,
  MessageSquare,
  Printer,
  Save,
  Search,
  ShieldAlert,
  Sparkles,
  Table2,
  Trash2,
  TrendingUp,
  Users,
} from "lucide-react";
import { api } from "../api";
import { DualJudgeCard } from "../components/DualJudgeCard";
import {
  downloadCanvasGradebookCsv,
  formatStudentFeedbackText,
  openPrintableStudentReports,
} from "../feedbackExport";
import type {
  EssayAssignment,
  EssayCriterionScore,
  EssaySubmissionDetail,
  EssaySubmissionSummary,
} from "../types";
import type { EssayDraftSeed } from "./EssayGraderPage";

interface Props {
  initialAssignmentId?: number | null;
  onReviseDraft: (draft: EssayDraftSeed) => void;
}

function scoreColor(score: number): string {
  if (score >= 90) return "text-emerald-400";
  if (score >= 80) return "text-cyan-400";
  if (score >= 70) return "text-amber-400";
  return "text-rose-400";
}

function scoreBar(score: number): string {
  if (score >= 90) return "bg-emerald-500";
  if (score >= 80) return "bg-cyan-400";
  if (score >= 70) return "bg-amber-400";
  return "bg-rose-500";
}

function letterFromPct(pct: number): string {
  if (pct >= 97) return "A+";
  if (pct >= 93) return "A";
  if (pct >= 90) return "A-";
  if (pct >= 87) return "B+";
  if (pct >= 83) return "B";
  if (pct >= 80) return "B-";
  if (pct >= 77) return "C+";
  if (pct >= 73) return "C";
  if (pct >= 70) return "C-";
  if (pct >= 67) return "D+";
  if (pct >= 60) return "D";
  return "F";
}

function aiRiskBadgeCls(level?: string): string {
  if (level === "High") return "bg-rose-500/15 border-rose-500/35 text-rose-300";
  if (level === "Elevated") return "bg-orange-500/15 border-orange-500/35 text-orange-300";
  if (level === "Moderate") return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  return "bg-emerald-500/15 border-emerald-500/30 text-emerald-300";
}

function csvCell(val: unknown): string {
  const s = String(val ?? "");
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

type SortKey =
  | "student"
  | "rubric"
  | "level"
  | "words"
  | "points"
  | "score"
  | "grade"
  | "ai_risk"
  | "reviewed"
  | "date";

export const EssayHistoryPage: React.FC<Props> = ({ initialAssignmentId, onReviseDraft }) => {
  const [items, setItems] = useState<EssaySubmissionSummary[]>([]);
  const [assignments, setAssignments] = useState<EssayAssignment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<"studio" | "table">("studio");
  const [assignmentFilter, setAssignmentFilter] = useState<string>(
    initialAssignmentId ? String(initialAssignmentId) : "All"
  );
  const [periodFilter, setPeriodFilter] = useState<string>("All");
  const [riskFilter, setRiskFilter] = useState<string>("All");
  const [reviewFilter, setReviewFilter] = useState<"all" | "unreviewed" | "reviewed">("all");
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("date");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detailsById, setDetailsById] = useState<Record<number, EssaySubmissionDetail>>({});
  const [loadingDetail, setLoadingDetail] = useState(false);
  const rowRefs = useRef<Record<number, HTMLDivElement | null>>({});

  // Inline editable meta drafts per submission id (synced lazily when editing)
  const [metaDrafts, setMetaDrafts] = useState<
    Record<number, { student_name: string; class_period: string; title: string }>
  >({});

  // Manual score override state for selected submission
  const [editedScores, setEditedScores] = useState<EssayCriterionScore[]>([]);
  const [savingOverrides, setSavingOverrides] = useState(false);
  const [overrideSaved, setOverrideSaved] = useState(false);
  const [showRawText, setShowRawText] = useState(false);
  const [exportingCsv, setExportingCsv] = useState(false);
  const [printingBulk, setPrintingBulk] = useState(false);
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [teacherNoteDraft, setTeacherNoteDraft] = useState("");
  const [savingNote, setSavingNote] = useState(false);
  const [noteSaved, setNoteSaved] = useState(false);
  const [togglingReviewId, setTogglingReviewId] = useState<number | null>(null);
  const [runningDualJudge, setRunningDualJudge] = useState(false);

  const loadData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [subs, assigns] = await Promise.all([
        api.getEssaySubmissions(),
        api.getEssayAssignments(),
      ]);
      setItems(subs);
      setAssignments(assigns);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load saved essays");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  useEffect(() => {
    if (initialAssignmentId) {
      setAssignmentFilter(String(initialAssignmentId));
      setViewMode("studio");
    }
  }, [initialAssignmentId]);

  const assignmentOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const a of assignments) {
      map.set(String(a.id), a.name);
    }
    for (const s of items) {
      if (s.assignment_id) {
        if (!map.has(String(s.assignment_id))) {
          map.set(String(s.assignment_id), s.assignment_name || `Assignment #${s.assignment_id}`);
        }
      } else if (s.assignment_name) {
        map.set(`name:${s.assignment_name}`, s.assignment_name);
      }
    }
    return Array.from(map.entries()).map(([value, label]) => ({ value, label }));
  }, [assignments, items]);

  const periodOptions = useMemo(() => {
    const set = new Set<string>();
    for (const s of items) {
      if (s.class_period) set.add(s.class_period);
    }
    return Array.from(set).sort();
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((i) => {
      if (assignmentFilter !== "All") {
        if (assignmentFilter.startsWith("name:")) {
          if ((i.assignment_name || "") !== assignmentFilter.slice(5)) return false;
        } else if (String(i.assignment_id ?? "") !== assignmentFilter) {
          return false;
        }
      }
      if (periodFilter !== "All" && (i.class_period || "") !== periodFilter) {
        return false;
      }
      if (reviewFilter === "unreviewed" && i.is_reviewed) return false;
      if (reviewFilter === "reviewed" && !i.is_reviewed) return false;
      if (riskFilter === "flagged") {
        if (i.ai_risk_level !== "Elevated" && i.ai_risk_level !== "High") return false;
      } else if (riskFilter === "moderate+") {
        if (
          i.ai_risk_level !== "Moderate" &&
          i.ai_risk_level !== "Elevated" &&
          i.ai_risk_level !== "High"
        ) {
          return false;
        }
      }
      if (!q) return true;
      return (
        i.title.toLowerCase().includes(q) ||
        i.student_name.toLowerCase().includes(q) ||
        (i.class_period || "").toLowerCase().includes(q) ||
        (i.assignment_name || "").toLowerCase().includes(q) ||
        i.rubric_name.toLowerCase().includes(q)
      );
    });
  }, [items, assignmentFilter, periodFilter, reviewFilter, riskFilter, search]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      const textCol = key === "student" || key === "rubric" || key === "level";
      setSortDir(textCol ? "asc" : "desc");
    }
  };

  const sortedFiltered = useMemo(() => {
    const riskRank = (level?: string) => {
      if (level === "High") return 4;
      if (level === "Elevated") return 3;
      if (level === "Moderate") return 2;
      if (level === "Low") return 1;
      return 0;
    };
    const arr = [...filtered];
    arr.sort((a, b) => {
      let cmp = 0;
      if (sortKey === "student") {
        const sa = `${a.student_name || ""} ${a.title}`.trim().toLowerCase();
        const sb = `${b.student_name || ""} ${b.title}`.trim().toLowerCase();
        cmp = sa.localeCompare(sb);
      } else if (sortKey === "rubric") {
        cmp = a.rubric_name.localeCompare(b.rubric_name);
      } else if (sortKey === "level") {
        cmp = a.grade_level.localeCompare(b.grade_level);
      } else if (sortKey === "words") {
        cmp = a.word_count - b.word_count;
      } else if (sortKey === "points") {
        cmp = a.earned_points - b.earned_points;
      } else if (sortKey === "score" || sortKey === "grade") {
        cmp = a.overall_score - b.overall_score;
      } else if (sortKey === "ai_risk") {
        const ra = a.ai_risk_score ?? riskRank(a.ai_risk_level) * 25;
        const rb = b.ai_risk_score ?? riskRank(b.ai_risk_level) * 25;
        cmp = ra - rb;
      } else if (sortKey === "reviewed") {
        cmp = (a.is_reviewed ? 1 : 0) - (b.is_reviewed ? 1 : 0) || a.created_at.localeCompare(b.created_at);
      } else {
        cmp = a.created_at.localeCompare(b.created_at) || a.id - b.id;
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
    return arr;
  }, [filtered, sortKey, sortDir]);

  // Keep selectedId pointed to a valid visible submission
  useEffect(() => {
    if (sortedFiltered.length === 0) {
      setSelectedId(null);
      return;
    }
    if (selectedId === null || !sortedFiltered.some((i) => i.id === selectedId)) {
      setSelectedId(sortedFiltered[0].id);
    }
  }, [sortedFiltered, selectedId]);

  // Keep left Graded Submissions queue scrolled to the active record
  useEffect(() => {
    if (viewMode !== "studio" || selectedId === null) return;
    rowRefs.current[selectedId]?.scrollIntoView({
      block: "nearest",
      behavior: "smooth",
    });
  }, [selectedId, viewMode]);

  // Fetch detail on demand when selectedId changes
  useEffect(() => {
    if (selectedId === null) return;
    if (detailsById[selectedId]) return;
    let cancelled = false;
    setLoadingDetail(true);
    api
      .getEssaySubmission(selectedId)
      .then((detail) => {
        if (cancelled) return;
        setDetailsById((prev) => ({ ...prev, [detail.id]: detail }));
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load submission details");
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingDetail(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, detailsById]);

  const selectedIndex = useMemo(
    () => sortedFiltered.findIndex((i) => i.id === selectedId),
    [sortedFiltered, selectedId]
  );
  const selectedSummary = selectedIndex >= 0 ? sortedFiltered[selectedIndex] : null;
  const selectedDetail = selectedId !== null ? detailsById[selectedId] ?? null : null;

  // Locate a prior draft (explicit parent_submission_id or earlier submission by same student/assignment)
  const priorSummary = useMemo(() => {
    if (!selectedDetail) return null;
    if (selectedDetail.parent_submission_id) {
      const explicit = items.find((i) => i.id === selectedDetail.parent_submission_id);
      if (explicit) return explicit;
    }
    const stu = (selectedDetail.student_name || "").trim().toLowerCase();
    if (!stu) return null;
    const candidates = items
      .filter(
        (i) =>
          i.id !== selectedDetail.id &&
          (i.student_name || "").trim().toLowerCase() === stu &&
          (selectedDetail.assignment_id
            ? i.assignment_id === selectedDetail.assignment_id
            : i.rubric_id === selectedDetail.rubric_id) &&
          (i.created_at < selectedDetail.created_at || i.id < selectedDetail.id)
      )
      .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id);
    return candidates[0] ?? null;
  }, [selectedDetail, items]);

  const priorDetail = priorSummary ? detailsById[priorSummary.id] ?? null : null;

  useEffect(() => {
    if (!priorSummary || detailsById[priorSummary.id]) return;
    let cancelled = false;
    api
      .getEssaySubmission(priorSummary.id)
      .then((d) => {
        if (!cancelled) setDetailsById((prev) => ({ ...prev, [d.id]: d }));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [priorSummary, detailsById]);

  useEffect(() => {
    if (selectedDetail) {
      setEditedScores(selectedDetail.criteria_scores.map((cs) => ({ ...cs })));
      setTeacherNoteDraft(selectedDetail.teacher_notes || "");
    } else {
      setEditedScores([]);
      setTeacherNoteDraft("");
    }
    setOverrideSaved(false);
    setNoteSaved(false);
  }, [selectedDetail]);

  const classStats = useMemo(() => {
    if (filtered.length === 0) return null;
    const rows = filtered.map((r) => ({
      name: r.student_name || r.title,
      pct: r.overall_score,
      earned: r.earned_points,
      max: r.max_points,
      mode: r.scoring_mode,
    }));
    const avgPct = rows.reduce((a, b) => a + b.pct, 0) / rows.length;
    const avgEarned = rows.reduce((a, b) => a + b.earned, 0) / rows.length;
    const avgMax = rows[0].max;
    const highest = rows.reduce((best, cur) => (cur.pct > best.pct ? cur : best), rows[0]);
    const lowest = rows.reduce((low, cur) => (cur.pct < low.pct ? cur : low), rows[0]);
    const aiFlagged = filtered.filter(
      (r) => r.ai_risk_level === "Elevated" || r.ai_risk_level === "High"
    ).length;
    return {
      count: filtered.length,
      avgPct: Math.round(avgPct * 10) / 10,
      avgEarned: Math.round(avgEarned * 10) / 10,
      avgMax,
      mode: rows[0].mode,
      highest,
      lowest,
      aiFlagged,
    };
  }, [filtered]);

  const liveTotals = useMemo(() => {
    if (!selectedDetail || editedScores.length === 0) return null;
    if (selectedDetail.scoring_mode === "points") {
      const earned = editedScores.reduce((acc, c) => acc + Number(c.score || 0), 0);
      const maxPts = editedScores.reduce((acc, c) => acc + Number(c.max_points || 100), 0);
      const pct = maxPts > 0 ? (earned / maxPts) * 100 : 0;
      return {
        earned: Math.round(earned * 10) / 10,
        max: Math.round(maxPts * 10) / 10,
        pct: Math.round(pct * 10) / 10,
        letter: letterFromPct(pct),
      };
    }
    const totW = editedScores.reduce((acc, c) => acc + Number(c.weight || 0), 0);
    const pct =
      totW > 0
        ? editedScores.reduce((acc, c) => acc + Number(c.score || 0) * Number(c.weight || 0), 0) /
          totW
        : 0;
    const rounded = Math.round(pct * 10) / 10;
    return { earned: rounded, max: 100, pct: rounded, letter: letterFromPct(rounded) };
  }, [selectedDetail, editedScores]);

  const hasDirtyOverrides = useMemo(() => {
    if (!selectedDetail || editedScores.length !== selectedDetail.criteria_scores.length) {
      return false;
    }
    return editedScores.some(
      (cs, idx) => Math.abs(cs.score - selectedDetail.criteria_scores[idx].score) > 0.01
    );
  }, [selectedDetail, editedScores]);

  const getDraft = (item: EssaySubmissionSummary) =>
    metaDrafts[item.id] ?? {
      student_name: item.student_name || "",
      class_period: item.class_period || "",
      title: item.title || "",
    };

  const setDraftField = (
    item: EssaySubmissionSummary,
    field: "student_name" | "class_period" | "title",
    value: string
  ) => {
    const base = getDraft(item);
    setMetaDrafts((prev) => ({
      ...prev,
      [item.id]: { ...base, [field]: value },
    }));
  };

  const commitMetaUpdate = async (item: EssaySubmissionSummary) => {
    const draft = metaDrafts[item.id];
    if (!draft) return;
    const changed =
      draft.student_name.trim() !== (item.student_name || "").trim() ||
      draft.class_period.trim() !== (item.class_period || "").trim() ||
      (draft.title.trim() || item.title) !== item.title;
    if (!changed) return;

    try {
      const updated = await api.updateEssaySubmissionMeta(item.id, {
        student_name: draft.student_name.trim(),
        class_period: draft.class_period.trim(),
        title: draft.title.trim() || item.title,
      });
      setItems((prev) => prev.map((it) => (it.id === item.id ? { ...it, ...updated } : it)));
      setDetailsById((prev) =>
        prev[item.id] ? { ...prev, [item.id]: updated } : prev
      );
      setMetaDrafts((prev) => {
        const copy = { ...prev };
        delete copy[item.id];
        return copy;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save student info");
    }
  };

  const handleAdjustCriterion = (idx: number, rawVal: string) => {
    const num = Number(rawVal);
    if (!Number.isFinite(num)) return;
    setOverrideSaved(false);
    setEditedScores((prev) =>
      prev.map((cs, i) => {
        if (i !== idx) return cs;
        const clamped = Math.max(0, Math.min(cs.max_points || 100, num));
        return { ...cs, score: clamped };
      })
    );
  };

  const handleSaveOverrides = async () => {
    if (!selectedDetail) return;
    setSavingOverrides(true);
    setError(null);
    try {
      const updated = await api.overrideEssayScores(selectedDetail.id, editedScores);
      setDetailsById((prev) => ({ ...prev, [updated.id]: updated }));
      setItems((prev) => prev.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)));
      setEditedScores(updated.criteria_scores.map((cs) => ({ ...cs })));
      setOverrideSaved(true);
      setTimeout(() => setOverrideSaved(false), 3000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save score adjustments");
    } finally {
      setSavingOverrides(false);
    }
  };

  const handleRunDualJudge = async () => {
    if (!selectedDetail) return;
    setRunningDualJudge(true);
    setError(null);
    try {
      const updated = await api.runDualJudge(selectedDetail.id);
      setDetailsById((prev) => ({ ...prev, [updated.id]: updated }));
      setItems((prev) => prev.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dual-Judge calibration failed");
    } finally {
      setRunningDualJudge(false);
    }
  };

  const handleDelete = async (id: number, e?: React.MouseEvent) => {
    e?.stopPropagation();
    try {
      await api.deleteEssaySubmission(id);
      setItems((prev) => prev.filter((it) => it.id !== id));
      setDetailsById((prev) => {
        const copy = { ...prev };
        delete copy[id];
        return copy;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete submission");
    }
  };

  const handleExportCsv = async () => {
    if (sortedFiltered.length === 0) return;
    setExportingCsv(true);
    try {
      const loadedDetails: Record<number, EssaySubmissionDetail> = { ...detailsById };
      const missingIds = sortedFiltered.map((f) => f.id).filter((id) => !loadedDetails[id]);
      if (missingIds.length > 0) {
        const fetched = await Promise.all(
          missingIds.map((id) => api.getEssaySubmission(id).catch(() => null))
        );
        for (const d of fetched) {
          if (d) loadedDetails[d.id] = d;
        }
        setDetailsById(loadedDetails);
      }

      const firstDetail = loadedDetails[sortedFiltered[0].id];
      const sameRubricAll =
        firstDetail &&
        sortedFiltered.every(
          (f) =>
            f.rubric_id === sortedFiltered[0].rubric_id &&
            loadedDetails[f.id]?.criteria_scores.length === firstDetail.criteria_scores.length
        );
      const criteriaHeaders = sameRubricAll
        ? firstDetail.criteria_scores.map((c) => `${c.name} (${c.max_points})`)
        : [];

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

      const rows = sortedFiltered.map((item) => {
        const d = loadedDetails[item.id];
        const critCols = criteriaHeaders.map((_, idx) => d?.criteria_scores[idx]?.score ?? "");
        return [
          item.student_name || "Unnamed Student",
          item.class_period || "",
          item.title,
          item.assignment_name || "",
          item.grade_level,
          item.rubric_name,
          item.word_count,
          ...critCols,
          item.earned_points,
          item.max_points,
          item.overall_score.toFixed(1),
          item.letter_grade,
          item.ai_risk_level || "Low",
          item.ai_risk_score !== null && item.ai_risk_score !== undefined
            ? item.ai_risk_score.toFixed(0)
            : "",
          item.summary,
        ]
          .map(csvCell)
          .join(",");
      });

      const csv = [header.map(csvCell).join(","), ...rows].join("\r\n");
      const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "essay-history-gradebook.csv";
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setExportingCsv(false);
    }
  };

  const handleBulkPrintHandouts = async () => {
    if (sortedFiltered.length === 0) return;
    setPrintingBulk(true);
    try {
      const loaded: Record<number, EssaySubmissionDetail> = { ...detailsById };
      const missingIds = sortedFiltered.map((f) => f.id).filter((id) => !loaded[id]);
      if (missingIds.length > 0) {
        const fetched = await Promise.all(
          missingIds.map((id) => api.getEssaySubmission(id).catch(() => null))
        );
        for (const d of fetched) {
          if (d) loaded[d.id] = d;
        }
        setDetailsById(loaded);
      }
      const list = sortedFiltered
        .map((s) => loaded[s.id])
        .filter((d): d is EssaySubmissionDetail => Boolean(d));
      openPrintableStudentReports(list);
    } finally {
      setPrintingBulk(false);
    }
  };

  const handleToggleReviewed = async (
    item: Pick<EssaySubmissionSummary, "id" | "is_reviewed">,
    e?: React.MouseEvent
  ) => {
    e?.stopPropagation();
    if (togglingReviewId === item.id) return;
    setTogglingReviewId(item.id);
    try {
      const updated = await api.updateEssaySubmissionMeta(item.id, {
        is_reviewed: !item.is_reviewed,
      });
      setItems((prev) => prev.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)));
      setDetailsById((prev) => ({ ...prev, [updated.id]: updated }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update reviewed status");
    } finally {
      setTogglingReviewId(null);
    }
  };

  const handleSaveTeacherNote = async () => {
    if (!selectedDetail) return;
    const trimmed = teacherNoteDraft.trim();
    if (trimmed === (selectedDetail.teacher_notes || "").trim()) return;
    setSavingNote(true);
    try {
      const updated = await api.updateEssaySubmissionMeta(selectedDetail.id, {
        teacher_notes: trimmed,
      });
      setItems((prev) => prev.map((it) => (it.id === updated.id ? { ...it, ...updated } : it)));
      setDetailsById((prev) => ({ ...prev, [updated.id]: updated }));
      setNoteSaved(true);
      setTimeout(() => setNoteSaved(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save teacher note");
    } finally {
      setSavingNote(false);
    }
  };

  const navigateStudent = (delta: number) => {
    if (sortedFiltered.length <= 1) return;
    const cur = selectedIndex >= 0 ? selectedIndex : 0;
    const nextIdx = (cur + delta + sortedFiltered.length) % sortedFiltered.length;
    setSelectedId(sortedFiltered[nextIdx].id);
  };

  const sortIcon = (key: SortKey) => {
    if (sortKey !== key) {
      return <ArrowUpDown className="w-3 h-3 opacity-35" />;
    }
    return sortDir === "asc" ? (
      <ArrowUp className="w-3 h-3 text-indigo-400" />
    ) : (
      <ArrowDown className="w-3 h-3 text-indigo-400" />
    );
  };

  return (
    <div className="space-y-4">
      {/* Header + Filters + View Mode */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <History className="w-5 h-5 text-indigo-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Post-Grading Review Studio</h1>
            <p className="text-xs text-slate-400">
              Reopen any graded assignment batch, adjust rubric scores or student details, inspect AI checks, and export CSV
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setViewMode("studio")}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md font-medium transition ${
                viewMode === "studio"
                  ? "bg-indigo-500/20 text-indigo-200"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              Review Studio
            </button>
            <button
              type="button"
              onClick={() => setViewMode("table")}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md font-medium transition ${
                viewMode === "table"
                  ? "bg-indigo-500/20 text-indigo-200"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Table2 className="w-3.5 h-3.5" />
              Table
            </button>
          </div>

          <button
            type="button"
            disabled={sortedFiltered.length === 0 || printingBulk}
            onClick={() => void handleBulkPrintHandouts()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-indigo-300 disabled:opacity-40 transition"
            title="Print 1 feedback handout per page for every filtered student"
          >
            {printingBulk ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Printer className="w-3.5 h-3.5" />
            )}
            Print Handouts
          </button>

          <button
            type="button"
            disabled={sortedFiltered.length === 0}
            onClick={() => {
              const activeLabel =
                assignmentFilter !== "All"
                  ? assignmentOptions.find((o) => o.value === assignmentFilter)?.label
                  : undefined;
              downloadCanvasGradebookCsv(sortedFiltered, activeLabel);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-cyan-300 disabled:opacity-40 transition"
            title="Download Canvas Gradebook import CSV"
          >
            <Download className="w-3.5 h-3.5" />
            Canvas CSV
          </button>

          <button
            type="button"
            disabled={sortedFiltered.length === 0 || exportingCsv}
            onClick={() => void handleExportCsv()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-emerald-300 disabled:opacity-40 transition"
          >
            {exportingCsv ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Download className="w-3.5 h-3.5" />
            )}
            Export CSV {sortedFiltered.length > 0 ? `(${sortedFiltered.length})` : ""}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Class Summary Strip */}
      {classStats && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Graded Essays
            </div>
            <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
              {classStats.count} <span className="text-xs font-normal text-slate-400">saved</span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Class Average
            </div>
            <div className={`text-base font-bold tabular-nums mt-0.5 ${scoreColor(classStats.avgPct)}`}>
              {classStats.avgPct.toFixed(1)}%{" "}
              {classStats.mode === "points" && (
                <span className="text-xs font-normal text-slate-400">
                  ({classStats.avgEarned}/{classStats.avgMax} pts)
                </span>
              )}
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Highest Score
            </div>
            <div className="text-sm font-bold text-emerald-400 tabular-nums mt-0.5 truncate">
              {classStats.highest.pct.toFixed(1)}%{" "}
              <span className="text-xs font-normal text-slate-400">· {classStats.highest.name}</span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Lowest Score
            </div>
            <div className="text-sm font-bold text-amber-400 tabular-nums mt-0.5 truncate">
              {classStats.lowest.pct.toFixed(1)}%{" "}
              <span className="text-xs font-normal text-slate-400">· {classStats.lowest.name}</span>
            </div>
          </div>
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              AI Review Flags
            </div>
            <div
              className={`text-sm font-bold tabular-nums mt-0.5 ${
                classStats.aiFlagged > 0 ? "text-rose-400" : "text-emerald-400"
              }`}
            >
              {classStats.aiFlagged}{" "}
              <span className="text-xs font-normal text-slate-400">elevated / high</span>
            </div>
          </div>
        </div>
      )}

      {/* Filter Bar (directly above table & submissions workspace) */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2.5 text-xs">
        <select
          value={assignmentFilter}
          onChange={(e) => setAssignmentFilter(e.target.value)}
          className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 font-medium focus:outline-none focus:border-indigo-400"
        >
          <option value="All">All Assignments ({items.length})</option>
          {assignmentOptions.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        {periodOptions.length > 0 && (
          <select
            value={periodFilter}
            onChange={(e) => setPeriodFilter(e.target.value)}
            className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-indigo-400"
          >
            <option value="All">All Periods</option>
            {periodOptions.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        )}

        <select
          value={riskFilter}
          onChange={(e) => setRiskFilter(e.target.value)}
          className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-indigo-400"
        >
          <option value="All">All AI Risk Levels</option>
          <option value="flagged">Elevated / High Risk Only</option>
          <option value="moderate+">Moderate+ Risk Only</option>
        </select>

        <select
          value={reviewFilter}
          onChange={(e) => setReviewFilter(e.target.value as "all" | "unreviewed" | "reviewed")}
          className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-200 focus:outline-none focus:border-indigo-400"
        >
          <option value="all">All Review Status</option>
          <option value="unreviewed">Unreviewed Only</option>
          <option value="reviewed">Reviewed Only</option>
        </select>

        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search student, title, period, assignment..."
            className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-indigo-400"
          />
        </div>
      </div>

      {loading && items.length === 0 ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading saved essays...</div>
      ) : sortedFiltered.length === 0 ? (
        <div className="py-14 text-center text-sm text-slate-500 bg-[#0d1424] border border-slate-800 rounded-xl">
          No graded essays match the current filters.
        </div>
      ) : viewMode === "table" ? (
        /* Table View (Sortable Columns) */
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-950/60 text-[10px] font-semibold uppercase tracking-wider text-slate-400 select-none">
                  <th
                    onClick={() => toggleSort("student")}
                    className="py-3 px-4 cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center gap-1">
                      Essay &amp; Student {sortIcon("student")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("rubric")}
                    className="py-3 px-3 cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center gap-1">
                      Rubric {sortIcon("rubric")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("level")}
                    className="py-3 px-3 cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center gap-1">
                      Level {sortIcon("level")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("words")}
                    className="py-3 px-3 text-right cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-end gap-1">
                      Words {sortIcon("words")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("points")}
                    className="py-3 px-3 text-right cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-end gap-1">
                      Points {sortIcon("points")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("score")}
                    className="py-3 px-3 text-right cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-end gap-1">
                      Score {sortIcon("score")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("grade")}
                    className="py-3 px-3 text-center cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-center gap-1">
                      Grade {sortIcon("grade")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("ai_risk")}
                    className="py-3 px-3 text-center cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-center gap-1">
                      AI Risk {sortIcon("ai_risk")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("reviewed")}
                    className="py-3 px-3 text-center cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-center gap-1">
                      Reviewed {sortIcon("reviewed")}
                    </span>
                  </th>
                  <th
                    onClick={() => toggleSort("date")}
                    className="py-3 px-3 text-right cursor-pointer hover:text-slate-200 transition"
                  >
                    <span className="inline-flex items-center justify-end gap-1">
                      Date {sortIcon("date")}
                    </span>
                  </th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {sortedFiltered.map((item) => (
                  <tr
                    key={item.id}
                    onClick={() => {
                      setSelectedId(item.id);
                      setViewMode("studio");
                    }}
                    className="hover:bg-slate-800/45 cursor-pointer transition"
                  >
                    <td className="py-2.5 px-4">
                      <div className="font-semibold text-slate-100">
                        <span>{item.title}</span>
                      </div>
                      {(item.student_name || item.class_period || item.assignment_name) && (
                        <div className="text-[11px] text-slate-400 flex flex-wrap items-center gap-1.5 mt-0.5">
                          {item.student_name && <span>{item.student_name}</span>}
                          {item.class_period && (
                            <span className="px-1.5 py-0.2 rounded bg-cyan-500/15 border border-cyan-500/25 text-[10px] text-cyan-300">
                              {item.class_period}
                            </span>
                          )}
                          {item.assignment_name && (
                            <span className="px-1.5 py-0.2 rounded bg-indigo-500/15 border border-indigo-500/25 text-[10px] text-indigo-300">
                              {item.assignment_name}
                            </span>
                          )}
                          {item.dual_judge_flagged && (
                            <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] text-amber-300 font-semibold">
                              Dual-Judge Flag
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-slate-300">{item.rubric_name}</td>
                    <td className="py-2.5 px-3 text-slate-400">{item.grade_level}</td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                      {item.word_count}
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums text-slate-300">
                      {item.scoring_mode === "points"
                        ? `${item.earned_points} / ${item.max_points}`
                        : "—"}
                    </td>
                    <td className={`py-2.5 px-3 text-right tabular-nums font-bold ${scoreColor(item.overall_score)}`}>
                      {item.overall_score.toFixed(1)}%
                    </td>
                    <td className={`py-2.5 px-3 text-center font-bold ${scoreColor(item.overall_score)}`}>
                      {item.letter_grade}
                    </td>
                    <td className="py-2.5 px-3 text-center">
                      {item.ai_risk_level ? (
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${aiRiskBadgeCls(
                            item.ai_risk_level
                          )}`}
                        >
                          {item.ai_risk_level}
                          {item.ai_risk_score !== null && item.ai_risk_score !== undefined
                            ? ` ${Math.round(item.ai_risk_score)}%`
                            : ""}
                        </span>
                      ) : (
                        <span className="text-slate-600">—</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-center" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        disabled={togglingReviewId === item.id}
                        onClick={(e) => void handleToggleReviewed(item, e)}
                        title={item.is_reviewed ? "Click to mark unreviewed" : "Click to mark reviewed"}
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-semibold transition disabled:opacity-50 ${
                          item.is_reviewed
                            ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300 hover:bg-emerald-500/25"
                            : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200 hover:border-slate-500"
                        }`}
                      >
                        {togglingReviewId === item.id ? (
                          <Loader2 className="w-3 h-3 animate-spin" />
                        ) : item.is_reviewed ? (
                          <CheckCircle2 className="w-3 h-3" />
                        ) : (
                          <span className="w-2 h-2 rounded-full border border-slate-500" />
                        )}
                        {item.is_reviewed ? "Reviewed" : "Unreviewed"}
                      </button>
                    </td>
                    <td className="py-2.5 px-3 text-right text-slate-400 tabular-nums whitespace-nowrap">
                      {new Date(item.created_at).toLocaleDateString()}
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        type="button"
                        onClick={(e) => handleDelete(item.id, e)}
                        className="p-1.5 rounded text-slate-400 hover:text-rose-400 hover:bg-slate-800"
                        title="Delete submission"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        /* Master-Detail Review Studio (matches Bulk Grading Studio) */
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Left: Persistent Student Queue */}
          <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-200">
                <Users className="w-4 h-4 text-indigo-400" />
                <span>
                  Graded Submissions (
                  {selectedIndex >= 0 ? `${selectedIndex + 1} / ` : ""}
                  {sortedFiltered.length})
                </span>
              </div>
              <span className="text-[11px] text-slate-500">Edit name / period inline</span>
            </div>

            <div className="divide-y divide-slate-800/70 max-h-[720px] overflow-y-auto">
              {sortedFiltered.map((item) => {
                const isSelected = selectedSummary?.id === item.id;
                const draft = getDraft(item);
                return (
                  <div
                    key={item.id}
                    ref={(el) => {
                      rowRefs.current[item.id] = el;
                    }}
                    onClick={() => setSelectedId(item.id)}
                    className={`p-3 cursor-pointer transition space-y-2 ${
                      isSelected
                        ? "bg-indigo-500/15 border-l-4 border-l-indigo-400 ring-1 ring-inset ring-indigo-400/30"
                        : "hover:bg-slate-900/70"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="grid grid-cols-12 gap-1.5 flex-1 min-w-0" onClick={(e) => e.stopPropagation()}>
                        <input
                          type="text"
                          value={draft.student_name}
                          onChange={(e) => setDraftField(item, "student_name", e.target.value)}
                          onBlur={() => void commitMetaUpdate(item)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                          }}
                          placeholder="Student name"
                          className="col-span-5 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs font-medium text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                        <input
                          type="text"
                          value={draft.class_period}
                          onChange={(e) => setDraftField(item, "class_period", e.target.value)}
                          onBlur={() => void commitMetaUpdate(item)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                          }}
                          placeholder="Period"
                          className="col-span-3 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs text-cyan-300 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                        <input
                          type="text"
                          value={draft.title}
                          onChange={(e) => setDraftField(item, "title", e.target.value)}
                          onBlur={() => void commitMetaUpdate(item)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                          }}
                          placeholder="Essay title"
                          className="col-span-4 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                      </div>

                      <button
                        type="button"
                        onClick={(e) => handleDelete(item.id, e)}
                        title="Delete submission"
                        className="p-1.5 rounded text-slate-500 hover:text-rose-400 hover:bg-slate-800 shrink-0"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>

                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <div className="flex items-center gap-2 text-slate-500 truncate">
                        {item.assignment_name && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-indigo-300 truncate max-w-[130px]">
                            {item.assignment_name}
                          </span>
                        )}
                        <span className="tabular-nums">{item.word_count}w</span>
                        <span>· {new Date(item.created_at).toLocaleDateString()}</span>
                      </div>

                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          disabled={togglingReviewId === item.id}
                          onClick={(e) => void handleToggleReviewed(item, e)}
                          title={
                            item.is_reviewed
                              ? "Reviewed — click to mark unreviewed"
                              : "Unreviewed — click to mark reviewed"
                          }
                          className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-semibold transition disabled:opacity-50 ${
                            item.is_reviewed
                              ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300 hover:bg-emerald-500/25"
                              : "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200 hover:border-slate-500"
                          }`}
                        >
                          {togglingReviewId === item.id ? (
                            <Loader2 className="w-2.5 h-2.5 animate-spin" />
                          ) : item.is_reviewed ? (
                            <Check className="w-2.5 h-2.5" />
                          ) : (
                            <span className="w-2 h-2 rounded-full border border-slate-500" />
                          )}
                          {item.is_reviewed ? "Reviewed" : "Unreviewed"}
                        </button>
                        {item.dual_judge_flagged && (
                          <span className="px-1.5 py-0.5 rounded border bg-amber-500/15 border-amber-500/35 text-[10px] font-semibold text-amber-300">
                            Judge Δ&gt;10%
                          </span>
                        )}
                        {item.ai_risk_level && (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${aiRiskBadgeCls(
                              item.ai_risk_level
                            )}`}
                          >
                            AI: {item.ai_risk_level}
                            {item.ai_risk_score !== null && item.ai_risk_score !== undefined
                              ? ` ${Math.round(item.ai_risk_score)}%`
                              : ""}
                          </span>
                        )}
                        <span
                          className={`px-2 py-0.5 rounded bg-slate-950 border border-slate-800 font-bold tabular-nums ${scoreColor(
                            item.overall_score
                          )}`}
                        >
                          {item.scoring_mode === "points"
                            ? `${item.earned_points}/${item.max_points} · `
                            : ""}
                          {item.overall_score.toFixed(1)}% · {item.letter_grade}
                        </span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Full Student Evaluation Report */}
          <div className="xl:col-span-7 space-y-4">
            {selectedSummary && (
              <>
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-100 truncate">
                      {selectedSummary.student_name || "Unnamed Student"} —{" "}
                      <span className="text-indigo-300">{selectedSummary.title}</span>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Submission {selectedIndex + 1} of {sortedFiltered.length} · {selectedSummary.word_count} words
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    {selectedDetail && (
                      <>
                        <button
                          type="button"
                          onClick={() => void handleToggleReviewed(selectedDetail)}
                          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition ${
                            selectedDetail.is_reviewed
                              ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-300"
                              : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
                          }`}
                          title="Mark this student's essay as reviewed & ready to return"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          {selectedDetail.is_reviewed ? "Reviewed" : "Mark Reviewed"}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard.writeText(
                              formatStudentFeedbackText(selectedDetail)
                            );
                            setCopiedId(selectedDetail.id);
                            setTimeout(() => setCopiedId(null), 2000);
                          }}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-300 font-medium"
                          title="Copy clean feedback comment for Canvas SpeedGrader"
                        >
                          {copiedId === selectedDetail.id ? (
                            <>
                              <Check className="w-3.5 h-3.5 text-emerald-400" />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="w-3.5 h-3.5" />
                              Copy for Canvas
                            </>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => openPrintableStudentReports([selectedDetail])}
                          className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200"
                          title="Print single-student feedback handout"
                        >
                          <Printer className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            onReviseDraft({
                              title: selectedDetail.title,
                              student_name: selectedDetail.student_name,
                              parent_submission_id: selectedDetail.id,
                              assignment_id: selectedDetail.assignment_id,
                              grade_level: selectedDetail.grade_level,
                              rubric_id: selectedDetail.rubric_id,
                              prompt_text: selectedDetail.prompt_text,
                              essay_text: selectedDetail.essay_text,
                            })
                          }
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-indigo-300 font-medium"
                          title="Reload into Grade Essays queue to compare Draft 1 vs. Revision"
                        >
                          <FilePenLine className="w-3.5 h-3.5" />
                          Revise
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      disabled={sortedFiltered.length <= 1}
                      onClick={() => navigateStudent(-1)}
                      className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-40"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={sortedFiltered.length <= 1}
                      onClick={() => navigateStudent(1)}
                      className="inline-flex items-center gap-1 px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-40"
                    >
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {!selectedDetail ? (
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-400 flex items-center justify-center gap-2">
                    <Loader2 className={`w-4 h-4 text-indigo-400 ${loadingDetail ? "animate-spin" : ""}`} />
                    Loading student evaluation report...
                  </div>
                ) : (
                  <div className="space-y-4">
                    {/* Score Banner */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-300">
                            {selectedDetail.rubric_name} · {selectedDetail.grade_level}
                            {selectedDetail.assignment_name ? ` · ${selectedDetail.assignment_name}` : ""}
                          </div>
                          <h2 className="text-lg font-bold text-slate-100 mt-0.5">
                            {selectedDetail.title}
                          </h2>
                          <div className="text-xs text-slate-400 mt-0.5 flex flex-wrap items-center gap-1.5">
                            {selectedDetail.student_name && <span>{selectedDetail.student_name}</span>}
                            {selectedDetail.class_period && (
                              <span className="px-1.5 py-0.2 rounded bg-cyan-500/15 border border-cyan-500/30 text-[10px] text-cyan-300 font-medium">
                                {selectedDetail.class_period}
                              </span>
                            )}
                            <span>
                              · {selectedDetail.word_count} words · Graded{" "}
                              {new Date(selectedDetail.created_at).toLocaleString()}
                            </span>
                          </div>
                        </div>

                        {liveTotals && (
                          <div className="flex items-center gap-3">
                            {selectedDetail.scoring_mode === "points" && (
                              <div className="text-right pr-2 border-r border-slate-800">
                                <div className="text-[10px] uppercase tracking-wider text-slate-500">
                                  Points
                                </div>
                                <div className="text-xl font-extrabold tabular-nums text-slate-100">
                                  {liveTotals.earned}
                                  <span className="text-xs font-normal text-slate-400">
                                    {" "}
                                    / {liveTotals.max}
                                  </span>
                                </div>
                              </div>
                            )}
                            <div className="text-right">
                              <div className="text-[10px] uppercase tracking-wider text-slate-500">
                                Score
                              </div>
                              <div className={`text-2xl font-extrabold tabular-nums ${scoreColor(liveTotals.pct)}`}>
                                {liveTotals.pct.toFixed(1)}%
                              </div>
                            </div>
                            <div
                              className={`w-12 h-12 rounded-xl border border-slate-700 bg-slate-900 flex items-center justify-center text-lg font-extrabold ${scoreColor(
                                liveTotals.pct
                              )}`}
                            >
                              {liveTotals.letter}
                            </div>
                          </div>
                        )}
                      </div>

                      <p className="text-xs leading-relaxed text-slate-300 bg-slate-900/70 border border-slate-800 rounded-lg p-3">
                        {selectedDetail.summary}
                      </p>

                      {/* Teacher Personal Note (included in Copy for Canvas & Print Handout) */}
                      <div className="pt-1 space-y-1.5">
                        <div className="flex items-center justify-between text-[11px]">
                          <label className="flex items-center gap-1.5 font-semibold text-slate-300">
                            <MessageSquare className="w-3.5 h-3.5 text-amber-300" />
                            Teacher Note (included in student handouts &amp; Canvas copy)
                          </label>
                          <div className="flex items-center gap-2">
                            {noteSaved && (
                              <span className="text-emerald-400 font-semibold">Saved</span>
                            )}
                            {teacherNoteDraft.trim() !== (selectedDetail.teacher_notes || "").trim() && (
                              <button
                                type="button"
                                disabled={savingNote}
                                onClick={() => void handleSaveTeacherNote()}
                                className="px-2.5 py-0.5 rounded bg-indigo-500 hover:bg-indigo-400 text-slate-950 font-bold"
                              >
                                {savingNote ? "Saving..." : "Save Note"}
                              </button>
                            )}
                          </div>
                        </div>
                        <textarea
                          value={teacherNoteDraft}
                          onChange={(e) => {
                            setTeacherNoteDraft(e.target.value);
                            setNoteSaved(false);
                          }}
                          onBlur={() => void handleSaveTeacherNote()}
                          rows={2}
                          placeholder="Add a personal encouragement or instruction for this student..."
                          className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                      </div>
                    </div>

                    {/* Draft 1 vs Final Revision Growth Comparison */}
                    {priorDetail && (() => {
                      const pctDelta = Math.round((selectedDetail.overall_score - priorDetail.overall_score) * 10) / 10;
                      const ptsDelta = Math.round((selectedDetail.earned_points - priorDetail.earned_points) * 10) / 10;
                      return (
                        <div className="bg-[#0d1424] border border-emerald-500/30 rounded-xl p-4 space-y-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2 text-xs font-bold text-emerald-300">
                              <TrendingUp className="w-4 h-4" />
                              Draft Growth Comparison vs. Prior Submission (#{priorDetail.id})
                            </div>
                            <div
                              className={`text-xs font-extrabold tabular-nums ${
                                pctDelta >= 0 ? "text-emerald-400" : "text-rose-400"
                              }`}
                            >
                              {priorDetail.overall_score.toFixed(1)}% ({priorDetail.letter_grade}) →{" "}
                              {selectedDetail.overall_score.toFixed(1)}% ({selectedDetail.letter_grade}){" "}
                              ({pctDelta >= 0 ? `+${pctDelta}` : pctDelta}%
                              {selectedDetail.scoring_mode === "points"
                                ? ` · ${ptsDelta >= 0 ? `+${ptsDelta}` : ptsDelta} pts`
                                : ""}
                              )
                            </div>
                          </div>

                          <div className="flex flex-wrap gap-1.5">
                            {selectedDetail.criteria_scores.map((cur) => {
                              const prev = priorDetail.criteria_scores.find(
                                (p) => p.name.toLowerCase() === cur.name.toLowerCase()
                              );
                              if (!prev) return null;
                              const d = Math.round((cur.score - prev.score) * 10) / 10;
                              return (
                                <span
                                  key={cur.name}
                                  className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 tabular-nums"
                                >
                                  {cur.name}: {prev.score} → {cur.score}{" "}
                                  <span
                                    className={`font-bold ${
                                      d > 0
                                        ? "text-emerald-400"
                                        : d < 0
                                        ? "text-rose-400"
                                        : "text-slate-500"
                                    }`}
                                  >
                                    ({d > 0 ? `+${d}` : d})
                                  </span>
                                </span>
                              );
                            })}
                          </div>
                        </div>
                      );
                    })()}

                    {/* AI Usage & Authorship Check */}
                    {selectedDetail.ai_check && (
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="flex items-center gap-2">
                            <ShieldAlert className="w-4 h-4 text-indigo-400" />
                            <div>
                              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                                AI Usage &amp; Authorship Check
                              </h3>
                              <p className="text-[10px] text-slate-500">
                                Advisory signal combining readability, burstiness, and forensic phrasing
                              </p>
                            </div>
                          </div>

                          <span
                            className={`px-2.5 py-1 rounded-lg border text-xs font-bold tabular-nums ${aiRiskBadgeCls(
                              selectedDetail.ai_check.risk_level
                            )}`}
                          >
                            {selectedDetail.ai_check.risk_level} Risk ·{" "}
                            {Math.round(selectedDetail.ai_check.score)}%
                          </span>
                        </div>

                        {selectedDetail.ai_check.summary && (
                          <p className="text-xs text-slate-300 leading-relaxed">
                            {selectedDetail.ai_check.summary}
                          </p>
                        )}

                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Reading Level</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              Grade {selectedDetail.ai_check.stylometrics.reading_grade_level}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Burstiness</div>
                            <div className="font-bold text-slate-200">
                              {selectedDetail.ai_check.stylometrics.burstiness_label}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Avg Sentence</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              {selectedDetail.ai_check.stylometrics.avg_sentence_length}w (σ{" "}
                              {selectedDetail.ai_check.stylometrics.sentence_length_std})
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">AI Cliché Hits</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              {selectedDetail.ai_check.stylometrics.ai_phrase_count}
                            </div>
                          </div>
                        </div>

                        {selectedDetail.ai_check.stylometrics.grade_mismatch_note && (
                          <div className="px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200">
                            {selectedDetail.ai_check.stylometrics.grade_mismatch_note}
                          </div>
                        )}

                        {selectedDetail.ai_check.signals.length > 0 && (
                          <ul className="space-y-1 text-xs text-slate-300">
                            {selectedDetail.ai_check.signals.map((sig, i) => (
                              <li key={i}>• {sig}</li>
                            ))}
                          </ul>
                        )}

                        {selectedDetail.ai_check.flagged_excerpts.length > 0 && (
                          <div className="space-y-1.5">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-orange-300">
                              Passages to Review
                            </div>
                            {selectedDetail.ai_check.flagged_excerpts.map((ex, i) => (
                              <blockquote
                                key={i}
                                className="px-3 py-2 rounded-lg bg-orange-500/5 border-l-2 border-orange-400 text-[11px] italic text-slate-300"
                              >
                                &ldquo;{ex}&rdquo;
                              </blockquote>
                            ))}
                          </div>
                        )}

                        {selectedDetail.ai_check.verification_questions.length > 0 && (
                          <div className="space-y-1 bg-slate-900/60 border border-slate-800 rounded-lg p-3">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                              Suggested Student Check-In Questions
                            </div>
                            <ul className="space-y-1 text-xs text-slate-300">
                              {selectedDetail.ai_check.verification_questions.map((q, i) => (
                                <li key={i}>
                                  {i + 1}. {q}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Rubric Breakdown with Manual Score Overrides */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                            Rubric Breakdown &amp; Manual Overrides
                          </h3>
                          <p className="text-[11px] text-slate-500">
                            Adjust any criterion score directly and click Save Adjusted Scores
                          </p>
                        </div>

                        {(hasDirtyOverrides || overrideSaved) && (
                          <button
                            type="button"
                            disabled={savingOverrides || !hasDirtyOverrides}
                            onClick={() => void handleSaveOverrides()}
                            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition ${
                              overrideSaved
                                ? "bg-emerald-500/20 border border-emerald-500/40 text-emerald-300"
                                : "bg-indigo-500 hover:bg-indigo-400 text-slate-950"
                            }`}
                          >
                            {overrideSaved ? (
                              <>
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                Saved
                              </>
                            ) : (
                              <>
                                <Save className="w-3.5 h-3.5" />
                                {savingOverrides ? "Saving..." : "Save Adjusted Scores"}
                              </>
                            )}
                          </button>
                        )}
                      </div>

                      <div className="space-y-3">
                        {editedScores.map((cs, idx) => {
                          const maxP = cs.max_points > 0 ? cs.max_points : 100;
                          const pct = (cs.score / maxP) * 100;
                          return (
                            <div
                              key={cs.name}
                              className="space-y-1.5 bg-slate-950/60 border border-slate-800/80 rounded-lg p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                <span className="font-semibold text-slate-200">
                                  {cs.name}
                                  {cs.level_label && (
                                    <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-medium text-indigo-300">
                                      {cs.level_label}
                                    </span>
                                  )}
                                </span>

                                <div className="flex items-center gap-1.5">
                                  <input
                                    type="number"
                                    step="0.5"
                                    min={0}
                                    max={maxP}
                                    value={cs.score}
                                    onChange={(e) => handleAdjustCriterion(idx, e.target.value)}
                                    className={`w-16 px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-right font-bold tabular-nums focus:outline-none focus:border-indigo-400 ${scoreColor(
                                      pct
                                    )}`}
                                  />
                                  <span className="text-slate-400 text-[11px] tabular-nums">
                                    / {maxP} {selectedDetail.scoring_mode === "points" ? "pts" : "%"}
                                  </span>
                                </div>
                              </div>
                              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                                <div
                                  className={`h-full ${scoreBar(pct)}`}
                                  style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                                />
                              </div>
                              <p className="text-[11px] text-slate-400">{cs.feedback}</p>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    {/* Dual-Judge Calibration */}
                    <DualJudgeCard
                      report={selectedDetail.dual_judge}
                      modelUsed={selectedDetail.model_used}
                      running={runningDualJudge}
                      onRunDualJudge={() => void handleRunDualJudge()}
                    />

                    {/* Strengths & Revisions */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-400 flex items-center gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Strengths
                        </h3>
                        <ul className="space-y-1.5 text-xs text-slate-300">
                          {selectedDetail.strengths.map((s, i) => (
                            <li key={i} className="leading-relaxed">
                              • {s}
                            </li>
                          ))}
                        </ul>
                      </div>

                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-amber-400 flex items-center gap-1.5">
                          <Lightbulb className="w-3.5 h-3.5" /> Priority Revisions
                        </h3>
                        <ul className="space-y-1.5 text-xs text-slate-300">
                          {selectedDetail.improvements.map((imp, i) => (
                            <li key={i} className="leading-relaxed">
                              • {imp}
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {/* Line Edits */}
                    {selectedDetail.line_edits.length > 0 && (
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-400">
                          Concrete Line Edits
                        </h3>
                        <div className="space-y-3">
                          {selectedDetail.line_edits.map((ed, i) => (
                            <div
                              key={i}
                              className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5 text-xs"
                            >
                              <div className="text-rose-300/90 line-through">{ed.original}</div>
                              <div className="text-emerald-300 font-medium">{ed.suggestion}</div>
                              {ed.reason && (
                                <div className="text-[11px] text-slate-400 italic">{ed.reason}</div>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Sample Rewrite */}
                    {selectedDetail.sample_rewrite && (
                      <div className="bg-[#0d1424] border border-indigo-500/30 rounded-xl p-5 space-y-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
                          <Sparkles className="w-3.5 h-3.5" /> Model Paragraph Rewrite
                        </h3>
                        <p className="text-xs leading-relaxed text-slate-200 whitespace-pre-line">
                          {selectedDetail.sample_rewrite}
                        </p>
                      </div>
                    )}

                    {/* Collapsible Original / OCR Essay Text */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setShowRawText((v) => !v)}
                        className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-medium text-slate-300 hover:bg-slate-900/60"
                      >
                        <span>Submitted Essay Text ({selectedDetail.word_count} words)</span>
                        {showRawText ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                      </button>
                      {showRawText && (
                        <div className="px-4 pb-4 pt-1 border-t border-slate-800 text-xs leading-relaxed text-slate-300 whitespace-pre-wrap max-h-80 overflow-y-auto">
                          {selectedDetail.essay_text}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
