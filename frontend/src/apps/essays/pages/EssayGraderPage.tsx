import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ClipboardCheck,
  ClipboardList,
  Copy,
  Cpu,
  Download,
  Eye,
  EyeOff,
  FilePenLine,
  FileText,
  FileUp,
  Image as ImageIcon,
  Lightbulb,
  Loader2,
  Play,
  Plus,
  RotateCcw,
  Save,
  ShieldAlert,
  Sparkles,
  Trash2,
  Users,
  Wand2,
  X,
} from "lucide-react";
import { api } from "../api";
import { DualJudgeCard } from "../components/DualJudgeCard";
import { downloadCanvasGradebookCsv, formatStudentFeedbackText } from "../feedbackExport";
import type {
  EssayAssignment,
  EssayCriterionScore,
  EssayRubric,
  EssaySubmissionDetail,
} from "../types";

export interface EssayDraftSeed {
  title: string;
  student_name: string;
  parent_submission_id?: number | null;
  assignment_id?: number | null;
  grade_level: string;
  rubric_id: string;
  prompt_text: string;
  essay_text: string;
}

interface Props {
  initialAssignmentId?: number | null;
  onOpenAssignments?: () => void;
  draftSeed?: EssayDraftSeed | null;
  onDraftConsumed?: () => void;
}

type QueueStatus = "extracting" | "ready" | "grading" | "graded" | "error";

interface QueueItem {
  id: string;
  filename: string;
  sourceType: "document" | "pdf" | "image" | "pasted";
  studentName: string;
  classPeriod: string;
  canvasStudentId: string;
  parentSubmissionId?: number | null;
  title: string;
  essayText: string;
  wordCount: number;
  status: QueueStatus;
  error?: string;
  result?: EssaySubmissionDetail;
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

function aiRiskBadgeCls(level?: string): string {
  if (level === "High") return "bg-rose-500/15 border-rose-500/35 text-rose-300";
  if (level === "Elevated") return "bg-orange-500/15 border-orange-500/35 text-orange-300";
  if (level === "Moderate") return "bg-amber-500/15 border-amber-500/35 text-amber-300";
  return "bg-emerald-500/15 border-emerald-500/30 text-emerald-300";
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

function countWords(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).filter(Boolean).length : 0;
}

function makeQueueId(): string {
  return `q_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function inferSourceType(filename: string): QueueItem["sourceType"] {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".pdf")) return "pdf";
  if (/\.(png|jpe?g|webp)$/i.test(lower)) return "image";
  return "document";
}

function parseFilenameMeta(filename: string): {
  studentName: string;
  title: string;
  canvasStudentId: string;
} {
  const noExt = filename.replace(/\.(docx|txt|md|pdf|png|jpe?g|webp)$/i, "").trim();
  const canvasMatch = noExt.match(/^[a-z0-9]+_(?:LATE_)?(\d+)_\d+_(.+)$/i);
  const canvasStudentId = canvasMatch ? canvasMatch[1] : "";
  const cleanedSource = canvasMatch ? canvasMatch[2] : noExt;
  const base = cleanedSource.replace(/_/g, " ").replace(/\s+/g, " ").trim();
  if (!base) return { studentName: "", title: "Untitled Essay", canvasStudentId };
  const sep = base.indexOf(" - ");
  if (sep > 0) {
    return {
      studentName: base.slice(0, sep).trim(),
      title: base.slice(sep + 3).trim() || "Untitled Essay",
      canvasStudentId,
    };
  }
  return { studentName: "", title: base, canvasStudentId };
}

function csvCell(val: unknown): string {
  const s = String(val ?? "");
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export const EssayGraderPage: React.FC<Props> = ({
  initialAssignmentId,
  onOpenAssignments,
  draftSeed,
  onDraftConsumed,
}) => {
  const [assignments, setAssignments] = useState<EssayAssignment[]>([]);
  const [loadingSetup, setLoadingSetup] = useState(true);
  const [setupLoaded, setSetupLoaded] = useState(false);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState<number | null>(
    initialAssignmentId ?? null
  );
  const [rubrics, setRubrics] = useState<EssayRubric[]>([]);

  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);

  const [batchRunning, setBatchRunning] = useState(false);
  const [batchDone, setBatchDone] = useState(0);
  const [batchTotal, setBatchTotal] = useState(0);
  const [batchFailed, setBatchFailed] = useState(0);
  const [batchCurrentLabel, setBatchCurrentLabel] = useState<string | null>(null);
  const [batchCancelling, setBatchCancelling] = useState(false);
  const [batchElapsedSec, setBatchElapsedSec] = useState(0);
  const [forceLocalBatch, setForceLocalBatch] = useState(false);
  const [runningDualJudge, setRunningDualJudge] = useState(false);
  const batchCancelRef = useRef(false);

  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteStudent, setPasteStudent] = useState("");
  const [pastePeriod, setPastePeriod] = useState("");
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteText, setPasteText] = useState("");

  const [editedScores, setEditedScores] = useState<EssayCriterionScore[]>([]);
  const [savingOverrides, setSavingOverrides] = useState(false);
  const [overrideSaved, setOverrideSaved] = useState(false);
  const [showRawText, setShowRawText] = useState(false);
  const [showRubricDetails, setShowRubricDetails] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const queueRowRefs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    setLoadingSetup(true);
    setSetupLoaded(false);
    Promise.all([api.getEssayAssignments(), api.getEssayRubrics()])
      .then(([aList, rList]) => {
        const usable = aList.filter((a) => !a.is_archived || a.id === initialAssignmentId);
        setAssignments(usable);
        setRubrics(rList);
        setSelectedAssignmentId((prev) => {
          if (initialAssignmentId && usable.some((a) => a.id === initialAssignmentId)) {
            return initialAssignmentId;
          }
          if (prev && usable.some((a) => a.id === prev)) {
            return prev;
          }
          return null;
        });
      })
      .catch(() => {})
      .finally(() => {
        setLoadingSetup(false);
        setSetupLoaded(true);
      });
  }, [initialAssignmentId]);

  // Support "Revise in Editor" handoff from EssayHistoryPage
  useEffect(() => {
    if (!draftSeed || !setupLoaded) return;
    const newId = makeQueueId();
    const item: QueueItem = {
      id: newId,
      filename: "Revised Draft",
      sourceType: "pasted",
      studentName: draftSeed.student_name || "",
      classPeriod: "",
      canvasStudentId: "",
      parentSubmissionId: draftSeed.parent_submission_id ?? null,
      title: draftSeed.title || "Untitled Essay",
      essayText: draftSeed.essay_text || "",
      wordCount: countWords(draftSeed.essay_text || ""),
      status: "ready",
    };
    if (draftSeed.assignment_id && assignments.some((a) => a.id === draftSeed.assignment_id)) {
      setSelectedAssignmentId(draftSeed.assignment_id);
    } else if (draftSeed.rubric_id) {
      const match = assignments.find((a) => a.rubric_id === draftSeed.rubric_id);
      if (match) setSelectedAssignmentId(match.id);
    }
    setQueue((prev) => [item, ...prev]);
    setSelectedId(newId);
    setGlobalError(null);
    onDraftConsumed?.();
  }, [draftSeed, setupLoaded, onDraftConsumed, assignments]);

  const activeAssignment = useMemo(
    () => assignments.find((a) => a.id === selectedAssignmentId) ?? null,
    [assignments, selectedAssignmentId]
  );

  const activeRubric = useMemo(
    () => rubrics.find((r) => r.id === activeAssignment?.rubric_id) ?? null,
    [rubrics, activeAssignment?.rubric_id]
  );

  const selectedIndex = useMemo(
    () => queue.findIndex((q) => q.id === selectedId),
    [queue, selectedId]
  );
  const selectedItem = selectedIndex >= 0 ? queue[selectedIndex] : queue[0] ?? null;

  // Keep editedScores synced when switching students or updating a result
  useEffect(() => {
    if (selectedItem?.result) {
      setEditedScores(selectedItem.result.criteria_scores.map((cs) => ({ ...cs })));
    } else {
      setEditedScores([]);
    }
    setOverrideSaved(false);
  }, [selectedItem?.id, selectedItem?.result]);

  // Keep left Submission Queue scrolled to the active record
  useEffect(() => {
    if (!selectedItem?.id) return;
    queueRowRefs.current[selectedItem.id]?.scrollIntoView({
      block: "nearest",
      behavior: "smooth",
    });
  }, [selectedItem?.id]);

  const liveTotals = useMemo(() => {
    if (!selectedItem?.result || editedScores.length === 0) return null;
    if (selectedItem.result.scoring_mode === "points") {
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
  }, [selectedItem?.result, editedScores]);

  const hasDirtyOverrides = useMemo(() => {
    const res = selectedItem?.result;
    if (!res || editedScores.length !== res.criteria_scores.length) return false;
    return editedScores.some((cs, idx) => Math.abs(cs.score - res.criteria_scores[idx].score) > 0.01);
  }, [selectedItem?.result, editedScores]);

  const gradableItems = useMemo(
    () =>
      queue.filter(
        (item) =>
          (item.status === "ready" || item.status === "error") &&
          item.essayText.trim().length >= 30
      ),
    [queue]
  );

  const gradedItems = useMemo(
    () => queue.filter((item) => item.status === "graded" && item.result),
    [queue]
  );

  const classStats = useMemo(() => {
    if (gradedItems.length === 0) return null;
    const scores = gradedItems.map((q) => ({
      name: q.studentName || q.title || q.filename,
      pct: q.result!.overall_score,
      earned: q.result!.earned_points,
      max: q.result!.max_points,
      mode: q.result!.scoring_mode,
    }));
    const avgPct = scores.reduce((a, b) => a + b.pct, 0) / scores.length;
    const avgEarned = scores.reduce((a, b) => a + b.earned, 0) / scores.length;
    const avgMax = scores[0].max;
    const highest = scores.reduce((best, cur) => (cur.pct > best.pct ? cur : best), scores[0]);
    const lowest = scores.reduce((low, cur) => (cur.pct < low.pct ? cur : low), scores[0]);
    const aiFlagged = gradedItems.filter(
      (q) => q.result?.ai_risk_level === "Elevated" || q.result?.ai_risk_level === "High"
    ).length;
    return {
      count: gradedItems.length,
      total: queue.length,
      avgPct: Math.round(avgPct * 10) / 10,
      avgEarned: Math.round(avgEarned * 10) / 10,
      avgMax,
      mode: scores[0].mode,
      highest,
      lowest,
      aiFlagged,
    };
  }, [gradedItems, queue.length]);

  const updateItem = (id: string, patch: Partial<QueueItem>) => {
    setQueue((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  };

  const enqueueFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    setGlobalError(null);

    const newRows: { item: QueueItem; file: File }[] = files.map((file) => {
      const guess = parseFilenameMeta(file.name);
      return {
        file,
        item: {
          id: makeQueueId(),
          filename: file.name,
          sourceType: inferSourceType(file.name),
          studentName: guess.studentName,
          classPeriod: activeAssignment?.class_period || "",
          canvasStudentId: guess.canvasStudentId,
          title: guess.title,
          essayText: "",
          wordCount: 0,
          status: "extracting",
        },
      };
    });

    setQueue((prev) => [...prev, ...newRows.map((r) => r.item)]);
    if (!selectedId && newRows.length > 0) {
      setSelectedId(newRows[0].item.id);
    }

    // Extract files with controlled concurrency (up to 3 at a time)
    const pending = [...newRows];
    const workerCount = Math.min(3, pending.length);
    const workers = Array.from({ length: workerCount }, async () => {
      while (pending.length > 0) {
        const next = pending.shift();
        if (!next) break;
        try {
          const res = await api.extractEssayFile(next.file);
          const cleanText = (res.text || "").trim();
          const detectedStudent = (res.detected_student || "").trim();
          const detectedPeriod = (res.detected_class_period || "").trim();
          const detectedTitle = (res.detected_title || "").trim();
          setQueue((prev) =>
            prev.map((it) => {
              if (it.id !== next.item.id) return it;
              return {
                ...it,
                essayText: cleanText,
                wordCount: countWords(cleanText),
                studentName: detectedStudent || it.studentName,
                classPeriod: detectedPeriod || it.classPeriod,
                title: detectedTitle || it.title,
                status: cleanText.length >= 30 ? "ready" : "error",
                error:
                  cleanText.length >= 30
                    ? undefined
                    : "Extracted text is shorter than 30 characters.",
              };
            })
          );
        } catch (err) {
          const msg = err instanceof Error ? err.message : "Failed to extract text from file";
          updateItem(next.item.id, { status: "error", error: msg });
        }
      }
    });
    await Promise.all(workers);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      void enqueueFiles(e.target.files);
    }
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      void enqueueFiles(e.dataTransfer.files);
    }
  };

  const handleAddPasted = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = pasteText.trim();
    if (cleaned.length < 30) return;
    const id = makeQueueId();
    const item: QueueItem = {
      id,
      filename: "Pasted Essay",
      sourceType: "pasted",
      studentName: pasteStudent.trim(),
      classPeriod: pastePeriod.trim() || activeAssignment?.class_period || "",
      canvasStudentId: "",
      title: pasteTitle.trim() || "Untitled Essay",
      essayText: cleaned,
      wordCount: countWords(cleaned),
      status: "ready",
    };
    setQueue((prev) => [...prev, item]);
    setSelectedId(id);
    setPasteStudent("");
    setPastePeriod("");
    setPasteTitle("");
    setPasteText("");
    setPasteOpen(false);
  };

  const gradeSingleItem = async (item: QueueItem): Promise<boolean> => {
    if (!activeAssignment) {
      setGlobalError("Select or create an assignment before grading.");
      return false;
    }
    if (item.essayText.trim().length < 30) {
      updateItem(item.id, {
        status: "error",
        error: "Essay text must be at least 30 characters.",
      });
      return false;
    }
    updateItem(item.id, { status: "grading", error: undefined });
    try {
      const res = await api.gradeEssay({
        title: item.title.trim() || "Untitled Essay",
        student_name: item.studentName.trim(),
        class_period: item.classPeriod.trim() || activeAssignment.class_period || "",
        canvas_student_id: item.canvasStudentId || "",
        parent_submission_id: item.parentSubmissionId ?? null,
        assignment_id: activeAssignment.id,
        assignment_name: activeAssignment.name,
        grade_level: activeAssignment.grade_level || "Middle School",
        rubric_id: activeAssignment.rubric_id,
        prompt_text: activeAssignment.prompt_text || "",
        essay_text: item.essayText,
        force_local: forceLocalBatch,
      });
      updateItem(item.id, { status: "graded", result: res, error: undefined });
      return true;
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to grade essay";
      updateItem(item.id, { status: "error", error: msg });
      return false;
    }
  };

  const handleGradeAll = async () => {
    const targets = queue.filter(
      (q) => (q.status === "ready" || q.status === "error") && q.essayText.trim().length >= 30
    );
    if (targets.length === 0) return;
    batchCancelRef.current = false;
    setBatchCancelling(false);
    setBatchRunning(true);
    setBatchDone(0);
    setBatchFailed(0);
    setBatchTotal(targets.length);
    setBatchElapsedSec(0);
    setBatchCurrentLabel(null);
    setGlobalError(null);

    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setBatchElapsedSec(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);

    try {
      const remaining = [...targets];
      const concurrency = forceLocalBatch ? 1 : Math.min(2, remaining.length);
      const workers = Array.from({ length: concurrency }, async () => {
        while (remaining.length > 0 && !batchCancelRef.current) {
          const next = remaining.shift();
          if (!next) break;
          const label =
            next.studentName.trim() || next.title.trim() || next.filename || "Untitled Essay";
          setBatchCurrentLabel(label);
          const ok = await gradeSingleItem(next);
          if (!ok) {
            setBatchFailed((f) => f + 1);
          }
          setBatchDone((d) => d + 1);
        }
      });
      await Promise.all(workers);
    } finally {
      window.clearInterval(timer);
      setBatchRunning(false);
      setBatchCurrentLabel(null);
      setBatchCancelling(false);
    }
  };

  const handleRemoveItem = (id: string, e?: React.MouseEvent) => {
    e?.stopPropagation();
    setQueue((prev) => {
      const next = prev.filter((it) => it.id !== id);
      if (selectedId === id) {
        setSelectedId(next[0]?.id ?? null);
      }
      return next;
    });
  };

  const handleClearQueue = () => {
    if (batchRunning) return;
    setQueue([]);
    setSelectedId(null);
    setGlobalError(null);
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
    if (!selectedItem?.result) return;
    setSavingOverrides(true);
    setGlobalError(null);
    try {
      const updated = await api.overrideEssayScores(selectedItem.result.id, editedScores);
      updateItem(selectedItem.id, { result: updated });
      setEditedScores(updated.criteria_scores.map((cs) => ({ ...cs })));
      setOverrideSaved(true);
      setTimeout(() => setOverrideSaved(false), 3000);
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Failed to save score adjustments");
    } finally {
      setSavingOverrides(false);
    }
  };

  const handleRunDualJudge = async () => {
    if (!selectedItem?.result) return;
    setRunningDualJudge(true);
    setGlobalError(null);
    try {
      const updated = await api.runDualJudge(selectedItem.result.id);
      updateItem(selectedItem.id, { result: updated });
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : "Dual-Judge calibration failed");
    } finally {
      setRunningDualJudge(false);
    }
  };

  const handleExportCsv = () => {
    if (gradedItems.length === 0) return;
    const criteriaHeaders =
      gradedItems[0].result!.criteria_scores.map((c) => `${c.name} (${c.max_points})`) ?? [];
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
    const rows = gradedItems.map((item) => {
      const r = item.result!;
      const critCols = criteriaHeaders.map((_, idx) => r.criteria_scores[idx]?.score ?? "");
      return [
        item.studentName || r.student_name || "Unnamed Student",
        item.classPeriod || r.class_period || activeAssignment?.class_period || "",
        item.title || r.title,
        r.assignment_name || activeAssignment?.name || "",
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
    const slug = (activeAssignment?.name || activeRubric?.name || "essays")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug || "essay"}-gradebook.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const navigateStudent = (delta: number) => {
    if (queue.length <= 1) return;
    const cur = selectedIndex >= 0 ? selectedIndex : 0;
    const nextIdx = (cur + delta + queue.length) % queue.length;
    setSelectedId(queue[nextIdx].id);
  };

  const activeIndexDisplay = selectedIndex >= 0 ? selectedIndex + 1 : queue.length > 0 ? 1 : 0;

  return (
    <div className="space-y-4">
      {/* Streamlined Single-Row Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[260px]">
          <div className="flex items-center gap-2 shrink-0">
            <FilePenLine className="w-5 h-5 text-indigo-400" />
            <h1 className="text-xl font-bold text-slate-100">Grade Essays</h1>
          </div>

          {!loadingSetup && assignments.length > 0 && (
            <div className="flex items-center gap-2 flex-1 min-w-[220px] max-w-md">
              <select
                value={selectedAssignmentId ?? ""}
                onChange={(e) => {
                  const val = e.target.value;
                  setSelectedAssignmentId(val ? Number(val) : null);
                  setShowRubricDetails(false);
                }}
                disabled={batchRunning}
                className="flex-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs font-semibold text-slate-100 focus:outline-none focus:border-indigo-400"
              >
                <option value="">Select an assignment...</option>
                {assignments.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                    {a.class_period ? ` (${a.class_period})` : ""}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => onOpenAssignments?.()}
                className="text-xs font-medium text-indigo-400 hover:text-indigo-300 shrink-0"
              >
                Manage
              </button>
            </div>
          )}
        </div>

        {activeAssignment && (
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setPasteOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 transition"
            >
              <Plus className="w-3.5 h-3.5 text-indigo-400" />
              Paste
            </button>

            {gradedItems.length > 0 && (
              <>
                <button
                  type="button"
                  onClick={() =>
                    downloadCanvasGradebookCsv(
                      gradedItems.map((g) => g.result!),
                      activeAssignment.name
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-cyan-300 transition"
                >
                  <Download className="w-3.5 h-3.5" />
                  Canvas CSV
                </button>
                <button
                  type="button"
                  onClick={handleExportCsv}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-emerald-300 transition"
                >
                  <Download className="w-3.5 h-3.5" />
                  Export CSV ({gradedItems.length})
                </button>
              </>
            )}

            <button
              type="button"
              disabled={batchRunning}
              onClick={() => setForceLocalBatch((v) => !v)}
              title="Force grading sequentially on your loaded local LLM (keeps essays on your LAN, zero cloud calls)"
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold transition disabled:opacity-45 ${
                forceLocalBatch
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300"
                  : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
              }`}
            >
              <Cpu className="w-3.5 h-3.5" />
              Local Batch {forceLocalBatch ? "ON" : "OFF"}
            </button>

            <button
              type="button"
              disabled={batchRunning || gradableItems.length === 0}
              onClick={handleGradeAll}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-45 transition"
            >
              {batchRunning ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Grading {batchDone} / {batchTotal}...
                </>
              ) : (
                <>
                  <Wand2 className="w-3.5 h-3.5" />
                  Grade All ({gradableItems.length})
                </>
              )}
            </button>
          </div>
        )}
      </div>

      {globalError && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300 flex items-center justify-between">
          <span>{globalError}</span>
          <button type="button" onClick={() => setGlobalError(null)} className="text-rose-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* 1. Assignment State: Loading / None Exist / Pick One / Slim Metadata Strip */}
      {loadingSetup ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-6 text-center text-xs text-slate-400">
          Loading assignments...
        </div>
      ) : assignments.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center space-y-3">
          <div className="w-12 h-12 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400 flex items-center justify-center mx-auto">
            <ClipboardList className="w-6 h-6" />
          </div>
          <h2 className="text-sm font-bold text-slate-100">Create an Assignment to Start Grading</h2>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Grading is organized by assignment so every class batch inherits its rubric, grade level (default Middle School), and prompt automatically.
          </p>
          <button
            type="button"
            onClick={() => onOpenAssignments?.()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold"
          >
            <Plus className="w-3.5 h-3.5" />
            Create First Assignment
          </button>
        </div>
      ) : !activeAssignment ? (
        <div className="bg-[#0d1424] border border-dashed border-slate-700 rounded-xl p-8 text-center space-y-2">
          <ClipboardList className="w-6 h-6 text-indigo-400 mx-auto opacity-80" />
          <div className="text-sm font-semibold text-slate-200">
            Choose an assignment above to begin
          </div>
          <p className="text-xs text-slate-400">
            Select an assignment from the dropdown to load its rubric and unlock bulk upload &amp; grading.
          </p>
        </div>
      ) : (
        <>
          {/* Whisper-thin single-line metadata strip + collapsible criteria/prompt */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2 text-slate-300">
                <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-300">
                  <ClipboardCheck className="w-3.5 h-3.5" />
                  {activeAssignment.rubric_name} (
                  {activeAssignment.rubric_scoring_mode === "points"
                    ? `${activeAssignment.rubric_total_points} pts`
                    : "100%"}
                  )
                </span>
                <span className="text-slate-600">·</span>
                <span>{activeAssignment.grade_level}</span>
                {activeAssignment.class_period && (
                  <>
                    <span className="text-slate-600">·</span>
                    <span className="text-cyan-300">{activeAssignment.class_period}</span>
                  </>
                )}
                {activeAssignment.due_date && (
                  <>
                    <span className="text-slate-600">·</span>
                    <span className="inline-flex items-center gap-1 text-slate-400 tabular-nums">
                      <Calendar className="w-3 h-3" />
                      Due {activeAssignment.due_date}
                    </span>
                  </>
                )}
              </div>

              {(activeRubric || activeAssignment.prompt_text) && (
                <button
                  type="button"
                  onClick={() => setShowRubricDetails((v) => !v)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 hover:text-indigo-300 transition"
                >
                  {activeRubric ? `${activeRubric.criteria.length} criteria` : "Details"}
                  {activeAssignment.prompt_text ? " + prompt" : ""}
                  {showRubricDetails ? (
                    <ChevronUp className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5" />
                  )}
                </button>
              )}
            </div>

            {showRubricDetails && (
              <div className="pt-2 border-t border-slate-800/70 space-y-2">
                {activeAssignment.prompt_text && (
                  <p className="text-[11px] text-slate-300 leading-relaxed">
                    <span className="font-semibold text-slate-400">Prompt: </span>
                    {activeAssignment.prompt_text}
                  </p>
                )}
                {activeRubric && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {activeRubric.criteria.map((c) => (
                      <span
                        key={c.name}
                        className="px-2 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-slate-300 tabular-nums"
                      >
                        {c.name}{" "}
                        <span className="text-indigo-400 font-semibold">
                          {activeRubric.scoring_mode === "points"
                            ? `${c.max_points} pts`
                            : `${c.weight}%`}
                        </span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* 2. Multi-File Drag & Drop Zone (compact once queue is populated) */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`cursor-pointer rounded-xl border-2 border-dashed transition ${
              isDragging
                ? "border-indigo-400 bg-indigo-500/10"
                : "border-slate-700/80 bg-[#0d1424]/80 hover:border-indigo-500/60 hover:bg-slate-900/60"
            } ${queue.length === 0 ? "p-7 text-center" : "px-4 py-2.5"}`}
          >
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".txt,.md,.docx,.pdf,.png,.jpg,.jpeg,.webp"
              onChange={handleFileChange}
              className="hidden"
            />
            {queue.length === 0 ? (
              <div className="max-w-lg mx-auto space-y-2">
                <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400 flex items-center justify-center mx-auto">
                  <FileUp className="w-5 h-5" />
                </div>
                <div className="text-sm font-semibold text-slate-100">
                  Drop student essays for &ldquo;{activeAssignment.name}&rdquo; or click to browse
                </div>
                <p className="text-xs text-slate-400">
                  Supports <span className="text-slate-200 font-medium">.docx, .txt, .md, .pdf</span>{" "}
                  and <span className="text-indigo-300 font-medium">essay photos / scans (.png, .jpg, .webp)</span> with automatic OCR &amp; name/period detection.
                </p>
              </div>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 text-slate-300">
                  <FileUp className="w-4 h-4 text-indigo-400" />
                  <span className="font-medium">Drop more student files or click to add</span>
                  <span className="text-slate-500 hidden sm:inline">
                    (.docx, .txt, .md, .pdf, .png, .jpg, .webp)
                  </span>
                </div>
                <span className="text-[11px] text-indigo-300 font-semibold">+ Add Files</span>
              </div>
            )}
          </div>
        </>
      )}

      {/* Batch Progress Bar */}
      {batchRunning && batchTotal > 0 && (
        <div className="bg-[#0d1424] border border-indigo-500/35 rounded-xl px-4 py-3 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-indigo-300 font-semibold">
              {forceLocalBatch
                ? "Local Batch Grading (loaded local model, sequential)"
                : "Batch Grading (2 essays concurrently)"}
              {batchCurrentLabel ? ` — ${batchCurrentLabel}` : ""}
            </span>
            <div className="flex items-center gap-3 text-slate-300 tabular-nums">
              <span>
                {batchDone} / {batchTotal} done
                {batchFailed > 0 ? ` (${batchFailed} err)` : ""}
              </span>
              <span className="text-slate-400">
                {batchElapsedSec}s elapsed
                {batchDone > 0 && batchDone < batchTotal
                  ? ` · ~${Math.max(
                      1,
                      Math.round(((batchElapsedSec || 1) / batchDone) * (batchTotal - batchDone))
                    )}s left`
                  : ""}
              </span>
              <button
                type="button"
                disabled={batchCancelling}
                onClick={() => {
                  batchCancelRef.current = true;
                  setBatchCancelling(true);
                }}
                className="px-2 py-0.5 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/35 text-rose-300 text-[11px] font-medium disabled:opacity-50"
              >
                {batchCancelling ? "Stopping..." : "Stop"}
              </button>
            </div>
          </div>
          <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
            <div
              className="h-full bg-indigo-500 transition-all duration-300"
              style={{ width: `${Math.round((batchDone / batchTotal) * 100)}%` }}
            />
          </div>
        </div>
      )}

      {/* 4a. Class Summary Strip */}
      {classStats && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold">
              Graded Progress
            </div>
            <div className="text-base font-bold text-slate-100 tabular-nums mt-0.5">
              {classStats.count} <span className="text-xs font-normal text-slate-400">/ {classStats.total} essays</span>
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

      {/* 3 & 4. Master-Detail Bulk Grading Workspace */}
      {queue.length > 0 && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Left: Submission Queue */}
          <div className="xl:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold text-slate-200">
                <Users className="w-4 h-4 text-indigo-400" />
                <span>
                  Submission Queue ({selectedIndex >= 0 ? selectedIndex + 1 : queue.length > 0 ? 1 : 0} /{" "}
                  {queue.length})
                </span>
              </div>
              <button
                type="button"
                disabled={batchRunning}
                onClick={handleClearQueue}
                className="text-[11px] text-slate-400 hover:text-rose-300 disabled:opacity-40"
              >
                Clear Queue
              </button>
            </div>

            <div className="divide-y divide-slate-800/70 max-h-[680px] overflow-y-auto">
              {queue.map((item) => {
                const isSelected = selectedItem?.id === item.id;
                return (
                  <div
                    key={item.id}
                    ref={(el) => {
                      queueRowRefs.current[item.id] = el;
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
                          value={item.studentName}
                          onChange={(e) => updateItem(item.id, { studentName: e.target.value })}
                          placeholder="Student name"
                          className="col-span-5 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs font-medium text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                        <input
                          type="text"
                          value={item.classPeriod}
                          onChange={(e) => updateItem(item.id, { classPeriod: e.target.value })}
                          placeholder="Period"
                          className="col-span-3 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs text-cyan-300 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                        <input
                          type="text"
                          value={item.title}
                          onChange={(e) => updateItem(item.id, { title: e.target.value })}
                          placeholder="Essay title"
                          className="col-span-4 px-2 py-1 rounded bg-slate-950/80 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                        />
                      </div>

                      <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                        {(item.status === "ready" || item.status === "error" || item.status === "graded") && (
                          <button
                            type="button"
                            disabled={batchRunning}
                            onClick={() => void gradeSingleItem(item)}
                            title={item.status === "graded" ? "Re-grade essay" : "Grade this essay"}
                            className="p-1.5 rounded text-slate-400 hover:text-indigo-300 hover:bg-slate-800 disabled:opacity-40"
                          >
                            {item.status === "graded" || item.status === "error" ? (
                              <RotateCcw className="w-3.5 h-3.5" />
                            ) : (
                              <Play className="w-3.5 h-3.5" />
                            )}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={item.status === "grading"}
                          onClick={(e) => handleRemoveItem(item.id, e)}
                          title="Remove from queue"
                          className="p-1.5 rounded text-slate-500 hover:text-rose-400 hover:bg-slate-800 disabled:opacity-40"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="flex items-center justify-between text-[11px]">
                      <div className="flex items-center gap-2 text-slate-500 truncate">
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] uppercase text-slate-400">
                          {item.sourceType === "image" ? (
                            <ImageIcon className="w-2.5 h-2.5 text-cyan-400" />
                          ) : (
                            <FileText className="w-2.5 h-2.5 text-indigo-400" />
                          )}
                          {item.sourceType === "image"
                            ? "IMG OCR"
                            : item.sourceType === "pdf"
                            ? "PDF OCR"
                            : item.sourceType === "pasted"
                            ? "PASTED"
                            : "DOC"}
                        </span>
                        <span className="truncate max-w-[140px]">{item.filename}</span>
                        {item.wordCount > 0 && <span className="tabular-nums">{item.wordCount}w</span>}
                      </div>

                      <div>
                        {item.status === "extracting" && (
                          <span className="inline-flex items-center gap-1 text-cyan-300">
                            <Loader2 className="w-3 h-3 animate-spin" />
                            Extracting...
                          </span>
                        )}
                        {item.status === "ready" && (
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">Ready</span>
                        )}
                        {item.status === "grading" && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-semibold">
                            <Loader2 className="w-3 h-3 animate-spin" />
                            Grading...
                          </span>
                        )}
                        {item.status === "error" && (
                          <span className="px-2 py-0.5 rounded bg-rose-500/15 text-rose-300 font-semibold">
                            Error · Retry
                          </span>
                        )}
                        {item.status === "graded" && item.result && (
                          <div className="flex items-center gap-1.5">
                            {item.result.ai_risk_level && (
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold tabular-nums ${aiRiskBadgeCls(
                                  item.result.ai_risk_level
                                )}`}
                                title="AI Usage Risk Indicator"
                              >
                                AI: {item.result.ai_risk_level}
                                {item.result.ai_risk_score !== null &&
                                item.result.ai_risk_score !== undefined
                                  ? ` ${Math.round(item.result.ai_risk_score)}%`
                                  : ""}
                              </span>
                            )}
                            <span
                              className={`px-2 py-0.5 rounded bg-slate-950 border border-slate-800 font-bold tabular-nums ${scoreColor(
                                item.result.overall_score
                              )}`}
                            >
                              {item.result.scoring_mode === "points"
                                ? `${item.result.earned_points}/${item.result.max_points} · `
                                : ""}
                              {item.result.overall_score.toFixed(1)}% · {item.result.letter_grade}
                            </span>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: Selected Student Evaluation / Text Inspector */}
          <div className="xl:col-span-7 space-y-4">
            {selectedItem && (
              <>
                {/* Prev / Next Bar */}
                <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-4 py-2.5 flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="text-xs font-bold text-slate-100 truncate">
                      {selectedItem.studentName || "Unnamed Student"} —{" "}
                      <span className="text-indigo-300">{selectedItem.title || selectedItem.filename}</span>
                    </div>
                    <div className="text-[11px] text-slate-500">
                      Submission {activeIndexDisplay} of {queue.length} · {selectedItem.wordCount} words
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {selectedItem.result && (
                      <button
                        type="button"
                        onClick={() => {
                          void navigator.clipboard.writeText(
                            formatStudentFeedbackText(selectedItem.result!)
                          );
                          setCopiedId(selectedItem.id);
                          setTimeout(() => setCopiedId(null), 2000);
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-300 font-medium mr-1"
                        title="Copy clean student feedback for Canvas SpeedGrader"
                      >
                        {copiedId === selectedItem.id ? (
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
                    )}
                    <button
                      type="button"
                      disabled={queue.length <= 1}
                      onClick={() => navigateStudent(-1)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-40"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                      Prev
                    </button>
                    <button
                      type="button"
                      disabled={queue.length <= 1}
                      onClick={() => navigateStudent(1)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 disabled:opacity-40"
                    >
                      Next
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {/* Not Yet Graded: Text Editor & OCR Verification */}
                {!selectedItem.result ? (
                  <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-4">
                    {selectedItem.error && (
                      <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
                        {selectedItem.error}
                      </div>
                    )}

                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-300">
                        {selectedItem.status === "extracting"
                          ? "Extracting essay text..."
                          : "Preview / Edit Extracted Essay Text before Grading"}
                      </span>
                      <button
                        type="button"
                        disabled={
                          selectedItem.status === "extracting" ||
                          selectedItem.status === "grading" ||
                          selectedItem.essayText.trim().length < 30
                        }
                        onClick={() => void gradeSingleItem(selectedItem)}
                        className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-45"
                      >
                        {selectedItem.status === "grading" ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            Grading...
                          </>
                        ) : (
                          <>
                            <Wand2 className="w-3.5 h-3.5" />
                            Grade This Essay
                          </>
                        )}
                      </button>
                    </div>

                    <textarea
                      value={selectedItem.essayText}
                      onChange={(e) =>
                        updateItem(selectedItem.id, {
                          essayText: e.target.value,
                          wordCount: countWords(e.target.value),
                          status:
                            e.target.value.trim().length >= 30 && selectedItem.status === "error"
                              ? "ready"
                              : selectedItem.status,
                        })
                      }
                      rows={16}
                      placeholder="Extracted text will appear here..."
                      className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-xs leading-relaxed text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
                    />
                  </div>
                ) : (
                  /* Graded Report + Manual Score Overrides */
                  <div className="space-y-4">
                    {/* Score Banner */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div>
                          <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-300">
                            {selectedItem.result.rubric_name} · {selectedItem.result.grade_level}
                            {selectedItem.result.assignment_name
                              ? ` · ${selectedItem.result.assignment_name}`
                              : ""}
                          </div>
                          <h2 className="text-lg font-bold text-slate-100 mt-0.5">
                            {selectedItem.title || selectedItem.result.title}
                          </h2>
                          <div className="text-xs text-slate-400 mt-0.5 flex flex-wrap items-center gap-1.5">
                            {(selectedItem.studentName || selectedItem.result.student_name) && (
                              <span>
                                {selectedItem.studentName || selectedItem.result.student_name}
                              </span>
                            )}
                            {(selectedItem.classPeriod || selectedItem.result.class_period) && (
                              <span className="px-1.5 py-0.2 rounded bg-cyan-500/15 border border-cyan-500/30 text-[10px] text-cyan-300 font-medium">
                                {selectedItem.classPeriod || selectedItem.result.class_period}
                              </span>
                            )}
                            <span>
                              · {selectedItem.result.word_count} words · Saved to History (#{selectedItem.result.id})
                            </span>
                          </div>
                        </div>

                        {liveTotals && (
                          <div className="flex items-center gap-3">
                            {selectedItem.result.scoring_mode === "points" && (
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
                        {selectedItem.result.summary}
                      </p>
                    </div>

                    {/* AI Usage & Authorship Check */}
                    {selectedItem.result.ai_check && (
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div className="flex items-center gap-2">
                            <ShieldAlert className="w-4 h-4 text-indigo-400" />
                            <div>
                              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
                                AI Usage &amp; Authorship Check
                              </h3>
                              <p className="text-[10px] text-slate-500">
                                Advisory signal combining readability, burstiness, and forensic phrasing — always confirm via student conversation
                              </p>
                            </div>
                          </div>

                          <span
                            className={`px-2.5 py-1 rounded-lg border text-xs font-bold tabular-nums ${aiRiskBadgeCls(
                              selectedItem.result.ai_check.risk_level
                            )}`}
                          >
                            {selectedItem.result.ai_check.risk_level} Risk ·{" "}
                            {Math.round(selectedItem.result.ai_check.score)}%
                          </span>
                        </div>

                        {selectedItem.result.ai_check.summary && (
                          <p className="text-xs text-slate-300 leading-relaxed">
                            {selectedItem.result.ai_check.summary}
                          </p>
                        )}

                        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Reading Level</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              Grade {selectedItem.result.ai_check.stylometrics.reading_grade_level}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Burstiness</div>
                            <div className="font-bold text-slate-200">
                              {selectedItem.result.ai_check.stylometrics.burstiness_label}
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">Avg Sentence</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              {selectedItem.result.ai_check.stylometrics.avg_sentence_length}w (σ{" "}
                              {selectedItem.result.ai_check.stylometrics.sentence_length_std})
                            </div>
                          </div>
                          <div className="bg-slate-950/70 border border-slate-800 rounded-lg px-3 py-2">
                            <div className="text-slate-500 text-[10px]">AI Cliché Hits</div>
                            <div className="font-bold text-slate-200 tabular-nums">
                              {selectedItem.result.ai_check.stylometrics.ai_phrase_count}
                              {selectedItem.result.ai_check.stylometrics.ai_phrase_hits.length > 0 && (
                                <span className="font-normal text-slate-400">
                                  {" "}
                                  ({selectedItem.result.ai_check.stylometrics.ai_phrase_hits.slice(0, 2).join(", ")})
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        {selectedItem.result.ai_check.stylometrics.grade_mismatch_note && (
                          <div className="px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/30 text-[11px] text-amber-200">
                            {selectedItem.result.ai_check.stylometrics.grade_mismatch_note}
                          </div>
                        )}

                        {selectedItem.result.ai_check.signals.length > 0 && (
                          <div className="space-y-1">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                              Observed Signals
                            </div>
                            <ul className="space-y-1 text-xs text-slate-300">
                              {selectedItem.result.ai_check.signals.map((sig, i) => (
                                <li key={i}>• {sig}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {selectedItem.result.ai_check.flagged_excerpts.length > 0 && (
                          <div className="space-y-1.5">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-orange-300">
                              Passages to Review
                            </div>
                            {selectedItem.result.ai_check.flagged_excerpts.map((ex, i) => (
                              <blockquote
                                key={i}
                                className="px-3 py-2 rounded-lg bg-orange-500/5 border-l-2 border-orange-400 text-[11px] italic text-slate-300"
                              >
                                &ldquo;{ex}&rdquo;
                              </blockquote>
                            ))}
                          </div>
                        )}

                        {selectedItem.result.ai_check.verification_questions.length > 0 && (
                          <div className="space-y-1 bg-slate-900/60 border border-slate-800 rounded-lg p-3">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300">
                              Suggested Student Check-In Questions
                            </div>
                            <ul className="space-y-1 text-xs text-slate-300">
                              {selectedItem.result.ai_check.verification_questions.map((q, i) => (
                                <li key={i}>
                                  {i + 1}. {q}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Criterion Breakdown with Inline Manual Overrides */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                            Rubric Breakdown &amp; Manual Overrides
                          </h3>
                          <p className="text-[11px] text-slate-500">
                            Adjust any criterion score directly (including visual formatting checks) and click Save
                          </p>
                        </div>

                        {(hasDirtyOverrides || overrideSaved) && (
                          <button
                            type="button"
                            disabled={savingOverrides || !hasDirtyOverrides}
                            onClick={handleSaveOverrides}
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
                            <div key={cs.name} className="space-y-1.5 bg-slate-950/60 border border-slate-800/80 rounded-lg p-3">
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
                                    / {maxP} {selectedItem.result!.scoring_mode === "points" ? "pts" : "%"}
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
                      report={selectedItem.result.dual_judge}
                      modelUsed={selectedItem.result.model_used}
                      running={runningDualJudge}
                      onRunDualJudge={() => void handleRunDualJudge()}
                    />

                    {/* Strengths & Priority Revisions */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-400 flex items-center gap-1.5">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Strengths
                        </h3>
                        <ul className="space-y-1.5 text-xs text-slate-300">
                          {selectedItem.result.strengths.map((s, i) => (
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
                          {selectedItem.result.improvements.map((imp, i) => (
                            <li key={i} className="leading-relaxed">
                              • {imp}
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>

                    {/* Line Edits */}
                    {selectedItem.result.line_edits.length > 0 && (
                      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-5 space-y-3">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-cyan-400">
                          Concrete Line Edits
                        </h3>
                        <div className="space-y-3">
                          {selectedItem.result.line_edits.map((ed, i) => (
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
                    {selectedItem.result.sample_rewrite && (
                      <div className="bg-[#0d1424] border border-indigo-500/30 rounded-xl p-5 space-y-2">
                        <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-300 flex items-center gap-1.5">
                          <Sparkles className="w-3.5 h-3.5" /> Model Paragraph Rewrite
                        </h3>
                        <p className="text-xs leading-relaxed text-slate-200 whitespace-pre-line">
                          {selectedItem.result.sample_rewrite}
                        </p>
                      </div>
                    )}

                    {/* Collapsible Original / OCR Text */}
                    <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setShowRawText((v) => !v)}
                        className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-medium text-slate-300 hover:bg-slate-900/60"
                      >
                        <span>Submitted Essay Text ({selectedItem.result.word_count} words)</span>
                        {showRawText ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                      </button>
                      {showRawText && (
                        <div className="px-4 pb-4 pt-1 border-t border-slate-800 text-xs leading-relaxed text-slate-300 whitespace-pre-wrap max-h-80 overflow-y-auto">
                          {selectedItem.result.essay_text}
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

      {/* Paste Text Essay Modal */}
      {pasteOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleAddPasted}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-xl w-full p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-100">Add Pasted Essay to Queue</h2>
              <button
                type="button"
                onClick={() => setPasteOpen(false)}
                className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Student Name (optional)</span>
                <input
                  type="text"
                  value={pasteStudent}
                  onChange={(e) => setPasteStudent(e.target.value)}
                  placeholder="e.g. Jane Doe"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Class / Period (optional)</span>
                <input
                  type="text"
                  value={pastePeriod}
                  onChange={(e) => setPastePeriod(e.target.value)}
                  placeholder={activeAssignment?.class_period || "e.g. Period 3"}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Essay Title</span>
                <input
                  type="text"
                  value={pasteTitle}
                  onChange={(e) => setPasteTitle(e.target.value)}
                  placeholder="e.g. Causes of the Industrial Revolution"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>
            </div>

            <label className="space-y-1 block text-xs">
              <div className="flex justify-between">
                <span className="text-slate-300 font-medium">Essay Text</span>
                <span className="text-slate-500">{countWords(pasteText)} words</span>
              </div>
              <textarea
                value={pasteText}
                onChange={(e) => setPasteText(e.target.value)}
                rows={12}
                required
                minLength={30}
                placeholder="Paste the student's essay text here (minimum 30 characters)..."
                className="w-full px-3 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-600 focus:outline-none focus:border-indigo-400"
              />
            </label>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setPasteOpen(false)}
                className="px-3.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={pasteText.trim().length < 30}
                className="px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-45"
              >
                Add to Queue
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
