import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  FileText,
  FolderOpen,
  FolderPlus,
  Loader2,
  MapPin,
  Plus,
  Printer,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import { THEATER_LABELS, formatRelativeTime, severityBadgeStyle, sitroomApi } from "../api";
import { invalidateCasesCache } from "../components/PinToCaseButton";
import {
  buildDossierFilename,
  downloadTextFile,
  formatDossierMarkdown,
  printReportHtml,
} from "../exportBriefs";
import type { CaseDetailResponse, CaseItemRecord, CaseSummary } from "../types";

interface Props {
  onLocateOnMap?: (theaterId: string) => void;
}

const STATUS_BADGE: Record<string, string> = {
  active: "bg-rose-500/15 border-rose-500/40 text-rose-200",
  monitoring: "bg-amber-500/15 border-amber-500/40 text-amber-200",
  closed: "bg-slate-800 border-slate-700 text-slate-400",
};

const TYPE_LABEL: Record<string, string> = {
  article: "Article",
  map_event: "Map Event",
  cluster: "Cluster",
  site: "Chokepoint",
  convergence: "Convergence",
  polymarket: "Market Odds",
  note: "Note",
};

export const DossiersPage: React.FC<Props> = ({ onLocateOnMap }) => {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "monitoring" | "closed">("all");
  const [selectedId, setSelectedId] = useState<number | null>(() => {
    const qIdx = window.location.hash.indexOf("?");
    if (qIdx === -1) return null;
    const raw = new URLSearchParams(window.location.hash.slice(qIdx + 1)).get("case");
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
  });
  const [copiedMd, setCopiedMd] = useState(false);
  const [detail, setDetail] = useState<CaseDetailResponse | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);

  // Create case form
  const [showCreate, setShowCreate] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newTheater, setNewTheater] = useState("global");
  const [creating, setCreating] = useState(false);

  // Edit case metadata & notes
  const [notesDraft, setNotesDraft] = useState("");
  const [savingNotes, setSavingNotes] = useState(false);
  const [notesSaved, setNotesSaved] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Evidence filter & quick note
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [showQuickNote, setShowQuickNote] = useState(false);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteBody, setNoteBody] = useState("");
  const [editingItemId, setEditingItemId] = useState<number | null>(null);
  const [itemNoteDraft, setItemNoteDraft] = useState("");

  const loadList = useCallback(async (preferredId?: number | null) => {
    setLoadingList(true);
    try {
      const list = await sitroomApi.listCases(statusFilter);
      setCases(list);
      setSelectedId((prev) => {
        if (preferredId != null && list.some((c) => c.id === preferredId)) return preferredId;
        if (prev != null && list.some((c) => c.id === prev)) return prev;
        return list[0]?.id ?? null;
      });
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to load dossiers");
    } finally {
      setLoadingList(false);
    }
  }, [statusFilter]);

  const loadDetail = useCallback(async (cid: number) => {
    setLoadingDetail(true);
    setErrorMsg(null);
    try {
      const d = await sitroomApi.getCase(cid);
      setDetail(d);
      setNotesDraft(d.case.notes || "");
      setNotesSaved(false);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to load case detail");
      setDetail(null);
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedId != null) {
      void loadDetail(selectedId);
      try {
        const nextHash = `#/sitroom/desk?tab=dossiers&case=${selectedId}`;
        if (window.location.hash !== nextHash) {
          window.history.replaceState(null, "", nextHash);
        }
      } catch {
        // ignore history errors
      }
    } else {
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  useEffect(() => {
    const onHashChange = () => {
      const qIdx = window.location.hash.indexOf("?");
      if (qIdx === -1) return;
      const raw = new URLSearchParams(window.location.hash.slice(qIdx + 1)).get("case");
      const parsed = raw ? Number(raw) : NaN;
      if (Number.isFinite(parsed) && parsed > 0) {
        setSelectedId((prev) => (prev === parsed ? prev : parsed));
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  useEffect(() => {
    const onChanged = () => {
      void loadList(selectedId);
      if (selectedId != null) void loadDetail(selectedId);
    };
    window.addEventListener("sitroom:cases-changed", onChanged);
    return () => window.removeEventListener("sitroom:cases-changed", onChanged);
  }, [loadList, loadDetail, selectedId]);

  const availableTypes = useMemo(() => {
    const set = new Set<string>();
    for (const it of detail?.items || []) set.add(it.item_type);
    return Array.from(set).sort();
  }, [detail?.items]);

  const filteredItems = useMemo(() => {
    const raw = detail?.items || [];
    if (typeFilter === "all") return raw;
    return raw.filter((it) => it.item_type === typeFilter);
  }, [detail?.items, typeFilter]);

  const handleCreateCase = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newTitle.trim();
    if (!clean) return;
    setCreating(true);
    setErrorMsg(null);
    try {
      const created = await sitroomApi.createCase({ title: clean, theater: newTheater });
      invalidateCasesCache();
      setNewTitle("");
      setShowCreate(false);
      await loadList(created.id);
      setSelectedId(created.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Failed to create case");
    } finally {
      setCreating(false);
    }
  };

  const handleUpdateCaseField = async (updates: { status?: string; theater?: string; notes?: string }) => {
    if (!detail) return;
    if (updates.notes !== undefined) setSavingNotes(true);
    try {
      await sitroomApi.updateCase(detail.case.id, updates);
      invalidateCasesCache();
      if (updates.notes !== undefined) {
        setNotesSaved(true);
        window.setTimeout(() => setNotesSaved(false), 1800);
      }
      await loadDetail(detail.case.id);
      await loadList(detail.case.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Failed to update case");
    } finally {
      setSavingNotes(false);
    }
  };

  const handleDeleteCase = async () => {
    if (!detail) return;
    const cid = detail.case.id;
    try {
      await sitroomApi.deleteCase(cid);
      invalidateCasesCache();
      setSelectedId(null);
      setDetail(null);
      await loadList();
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Failed to delete case");
    }
  };

  const handleSynthesize = async (force: boolean) => {
    if (!detail) return;
    setSynthesizing(true);
    setErrorMsg(null);
    try {
      const brief = await sitroomApi.synthesizeCase(detail.case.id, force);
      setDetail((prev) =>
        prev
          ? {
              ...prev,
              ai_brief: brief,
              case: { ...prev.case, has_ai_brief: true, ai_model: brief.model_used, ai_generated_at: brief.generated_at },
            }
          : prev
      );
      await loadList(detail.case.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Dossier synthesis failed");
    } finally {
      setSynthesizing(false);
    }
  };

  const handleAddQuickNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || !noteTitle.trim()) return;
    try {
      await sitroomApi.addCaseItem(detail.case.id, {
        item_type: "note",
        title: noteTitle.trim(),
        subtitle: noteBody.trim(),
        source: "Analyst Note",
        theater: detail.case.theater,
        severity: "elevated",
        occurred_at: new Date().toISOString(),
      });
      invalidateCasesCache();
      setNoteTitle("");
      setNoteBody("");
      setShowQuickNote(false);
      await loadDetail(detail.case.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Could not add note");
    }
  };

  const handleSaveItemNote = async (it: CaseItemRecord) => {
    if (!detail) return;
    try {
      await sitroomApi.updateCaseItem(detail.case.id, it.id, itemNoteDraft);
      setEditingItemId(null);
      await loadDetail(detail.case.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Could not save evidence note");
    }
  };

  const handleDeleteItem = async (itemId: number) => {
    if (!detail) return;
    try {
      await sitroomApi.deleteCaseItem(detail.case.id, itemId);
      invalidateCasesCache();
      await loadDetail(detail.case.id);
    } catch (ex) {
      setErrorMsg(ex instanceof Error ? ex.message : "Could not remove pinned item");
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Left Pane: Cases List */}
      <div className="lg:col-span-4 bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3 h-fit">
        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-200">
            <FolderOpen className="w-4 h-4 text-rose-400" />
            Investigation Cases ({cases.length})
          </div>
          <button
            type="button"
            onClick={() => setShowCreate((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold text-[11px]"
          >
            <FolderPlus className="w-3.5 h-3.5" /> New Case
          </button>
        </div>

        <div className="flex flex-wrap gap-1 text-[11px]">
          {(["all", "active", "monitoring", "closed"] as const).map((st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`px-2 py-0.5 rounded-md border capitalize transition ${
                statusFilter === st
                  ? "bg-slate-700 border-slate-500 text-slate-100 font-semibold"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        {showCreate && (
          <form onSubmit={handleCreateCase} className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-700 space-y-2">
            <input
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="e.g. Hormuz Tanker Risk"
              className="w-full px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-500"
            />
            <div className="flex items-center gap-2">
              <select
                value={newTheater}
                onChange={(e) => setNewTheater(e.target.value)}
                className="flex-1 px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
              >
                {Object.entries(THEATER_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={creating || !newTitle.trim()}
                className="px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-45 text-slate-950 font-bold text-xs"
              >
                {creating ? "..." : "Create"}
              </button>
            </div>
          </form>
        )}

        <div className="space-y-1.5 max-h-[60vh] overflow-y-auto">
          {loadingList && cases.length === 0 ? (
            <div className="py-6 text-center text-xs text-slate-500">Loading cases...</div>
          ) : cases.length === 0 ? (
            <div className="py-6 px-3 text-center text-xs text-slate-500">
              No cases yet. Click <strong className="text-slate-300">New Case</strong> or use{" "}
              <strong className="text-slate-300">Pin</strong> on any news dispatch, map event, or convergence alert.
            </div>
          ) : (
            cases.map((c) => {
              const active = c.id === selectedId;
              return (
                <button
                  key={c.id}
                  type="button"
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full text-left p-2.5 rounded-lg border transition space-y-1 ${
                    active
                      ? "bg-rose-500/10 border-rose-500/45"
                      : "bg-slate-950/50 border-slate-800 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-100 leading-snug">{c.title}</span>
                    <span className={`px-1.5 py-0.5 rounded border text-[9px] uppercase font-bold shrink-0 ${STATUS_BADGE[c.status] || STATUS_BADGE.active}`}>
                      {c.status}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                    <span>{THEATER_LABELS[c.theater] || c.theater}</span>
                    <span className="tabular-nums">{c.item_count} pinned</span>
                    {c.has_ai_brief && (
                      <span className="text-emerald-300 inline-flex items-center gap-0.5">
                        <Sparkles className="w-2.5 h-2.5" /> Briefed
                      </span>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Right Pane: Case Detail & Evidence */}
      <div className="lg:col-span-8 space-y-4">
        {errorMsg && (
          <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-200">
            {errorMsg}
          </div>
        )}

        {!detail ? (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-10 text-center text-xs text-slate-500">
            {loadingDetail ? "Loading dossier..." : "Select or create an investigation case to review pinned evidence and generate a grounded dossier brief."}
          </div>
        ) : (
          <>
            {/* Header & Controls */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1 min-w-0 flex-1">
                  <h2 className="text-base sm:text-lg font-bold text-slate-100">{detail.case.title}</h2>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                    <span>{THEATER_LABELS[detail.case.theater] || detail.case.theater}</span>
                    <span>· {detail.items.length} evidence item(s)</span>
                    <span>· Updated {formatRelativeTime(detail.case.updated_at)}</span>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <select
                    value={detail.case.status}
                    onChange={(e) => void handleUpdateCaseField({ status: e.target.value })}
                    className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200"
                  >
                    <option value="active">Active</option>
                    <option value="monitoring">Monitoring</option>
                    <option value="closed">Closed</option>
                  </select>
                  {onLocateOnMap && detail.case.theater !== "global" && (
                    <button
                      type="button"
                      onClick={() => onLocateOnMap(detail.case.theater)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
                    >
                      <MapPin className="w-3.5 h-3.5" /> Map
                    </button>
                  )}
                  <button
                    type="button"
                    title="Copy dossier as Markdown"
                    onClick={() => {
                      const md = formatDossierMarkdown(detail);
                      navigator.clipboard?.writeText(md).then(() => {
                        setCopiedMd(true);
                        window.setTimeout(() => setCopiedMd(false), 1800);
                      }).catch(() => {});
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
                  >
                    {copiedMd ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    <span className="hidden sm:inline">{copiedMd ? "Copied" : "Copy"}</span>
                  </button>
                  <button
                    type="button"
                    title="Download dossier Markdown (.md)"
                    onClick={() =>
                      downloadTextFile(buildDossierFilename(detail.case.title), formatDossierMarkdown(detail))
                    }
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span className="hidden sm:inline">.md</span>
                  </button>
                  <button
                    type="button"
                    title="Print / Save PDF"
                    onClick={() => {
                      const ok = printReportHtml(detail.case.title, formatDossierMarkdown(detail));
                      if (!ok) setErrorMsg("Popup blocked — allow popups to print or save PDF.");
                    }}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
                  >
                    <Printer className="w-3.5 h-3.5" />
                    <span className="hidden sm:inline">PDF</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteCase()}
                    title="Delete case"
                    className="p-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 border border-rose-500/30 text-rose-300"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>

              {/* Analyst Case Notes */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-slate-400">
                  <span className="font-semibold">Analyst Notes</span>
                  <button
                    type="button"
                    disabled={savingNotes}
                    onClick={() => void handleUpdateCaseField({ notes: notesDraft })}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                  >
                    {notesSaved ? <Check className="w-3 h-3 text-emerald-400" /> : <Save className="w-3 h-3" />}
                    {notesSaved ? "Saved" : savingNotes ? "Saving..." : "Save Notes"}
                  </button>
                </div>
                <textarea
                  rows={2}
                  value={notesDraft}
                  onChange={(e) => setNotesDraft(e.target.value)}
                  placeholder="Hypothesis, key actors, watch triggers..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950/70 border border-slate-800 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-500/60"
                />
              </div>
            </div>

            {/* AI Dossier Brief */}
            <div className="bg-[#0d1424] border border-emerald-500/25 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="inline-flex items-center gap-2">
                  <Sparkles className="w-4 h-4 text-emerald-400" />
                  <span className="text-xs font-bold uppercase tracking-wider text-slate-100">
                    Grounded AI Dossier Brief
                  </span>
                  {detail.ai_brief?.model_used && (
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400">
                      {detail.ai_brief.model_used}
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  disabled={synthesizing}
                  onClick={() => void handleSynthesize(Boolean(detail.ai_brief))}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-200 disabled:opacity-50"
                >
                  {synthesizing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : detail.ai_brief ? <RefreshCw className="w-3.5 h-3.5" /> : <Sparkles className="w-3.5 h-3.5" />}
                  {synthesizing ? "Synthesizing..." : detail.ai_brief ? "Refresh Brief" : "Synthesize Dossier"}
                </button>
              </div>

              {detail.ai_brief ? (
                <div className="space-y-3 text-xs">
                  <p className="text-slate-200 leading-relaxed">{detail.ai_brief.executive_assessment}</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {detail.ai_brief.key_findings.length > 0 && (
                      <div className="p-2.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-emerald-300">Key Findings</div>
                        <ul className="list-disc pl-4 space-y-1 text-slate-300">
                          {detail.ai_brief.key_findings.map((f, i) => <li key={i}>{f}</li>)}
                        </ul>
                      </div>
                    )}
                    {detail.ai_brief.corroboration_gaps.length > 0 && (
                      <div className="p-2.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-amber-300">Corroboration Gaps</div>
                        <ul className="list-disc pl-4 space-y-1 text-slate-300">
                          {detail.ai_brief.corroboration_gaps.map((g, i) => <li key={i}>{g}</li>)}
                        </ul>
                      </div>
                    )}
                    {detail.ai_brief.timeline.length > 0 && (
                      <div className="p-2.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-cyan-300">Evidence Timeline</div>
                        <ul className="space-y-1 text-slate-300">
                          {detail.ai_brief.timeline.map((t, i) => <li key={i}>{t}</li>)}
                        </ul>
                      </div>
                    )}
                    {detail.ai_brief.market_implications.length > 0 && (
                      <div className="p-2.5 rounded-lg bg-slate-950/60 border border-slate-800 space-y-1">
                        <div className="text-[10px] font-bold uppercase text-rose-300">Market Implications</div>
                        <ul className="list-disc pl-4 space-y-1 text-slate-300">
                          {detail.ai_brief.market_implications.map((m, i) => <li key={i}>{m}</li>)}
                        </ul>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  Run <strong className="text-slate-300">Synthesize Dossier</strong> to produce an assessment strictly grounded in this case&apos;s pinned evidence.
                </div>
              )}
            </div>

            {/* Pinned Evidence */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-slate-200">
                    <FileText className="w-4 h-4 text-cyan-400" />
                    Pinned Evidence ({filteredItems.length})
                  </span>
                  {availableTypes.length > 1 && (
                    <select
                      value={typeFilter}
                      onChange={(e) => setTypeFilter(e.target.value)}
                      className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                    >
                      <option value="all">All Types</option>
                      {availableTypes.map((t) => (
                        <option key={t} value={t}>{TYPE_LABEL[t] || t}</option>
                      ))}
                    </select>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => setShowQuickNote((v) => !v)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200"
                >
                  <Plus className="w-3 h-3" /> Add Quick Note
                </button>
              </div>

              {showQuickNote && (
                <form onSubmit={handleAddQuickNote} className="p-3 rounded-lg bg-slate-950/70 border border-slate-700 space-y-2">
                  <input
                    type="text"
                    value={noteTitle}
                    onChange={(e) => setNoteTitle(e.target.value)}
                    placeholder="Observation headline..."
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  />
                  <textarea
                    rows={2}
                    value={noteBody}
                    onChange={(e) => setNoteBody(e.target.value)}
                    placeholder="Supporting detail..."
                    className="w-full px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-xs text-slate-100"
                  />
                  <div className="flex justify-end gap-2">
                    <button type="button" onClick={() => setShowQuickNote(false)} className="text-xs text-slate-400">
                      Cancel
                    </button>
                    <button type="submit" disabled={!noteTitle.trim()} className="px-3 py-1 rounded bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold text-xs disabled:opacity-40">
                      Pin Note
                    </button>
                  </div>
                </form>
              )}

              <div className="divide-y divide-slate-800/70">
                {filteredItems.length === 0 ? (
                  <div className="py-6 text-center text-xs text-slate-500">
                    Nothing pinned yet. Use the <strong className="text-slate-300">Pin</strong> button on Intel Wire, Command Map, or Convergence alerts.
                  </div>
                ) : (
                  filteredItems.map((it) => (
                    <div key={it.id} className="py-3 space-y-1.5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1 flex-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                            <span className={`px-1.5 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(it.severity)}`}>
                              {it.severity}
                            </span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                              {TYPE_LABEL[it.item_type] || it.item_type}
                            </span>
                            {it.source && <span className="text-slate-300 font-semibold">{it.source}</span>}
                            <span className="text-slate-500">{formatRelativeTime(it.occurred_at || it.created_at)}</span>
                          </div>
                          <div className="text-xs font-semibold text-slate-100">{it.title}</div>
                          {it.subtitle && <p className="text-[11px] text-slate-400 line-clamp-2">{it.subtitle}</p>}
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {it.url && (
                            <a
                              href={it.url}
                              target="_blank"
                              rel="noreferrer"
                              className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300"
                              title="Open source"
                            >
                              <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                          )}
                          <button
                            type="button"
                            onClick={() => void handleDeleteItem(it.id)}
                            className="p-1.5 rounded-lg bg-slate-900 hover:bg-rose-500/20 border border-slate-700 text-slate-400 hover:text-rose-300"
                            title="Unpin item"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      {editingItemId === it.id ? (
                        <div className="flex items-center gap-2 pt-1">
                          <input
                            type="text"
                            value={itemNoteDraft}
                            onChange={(e) => setItemNoteDraft(e.target.value)}
                            placeholder="Add analyst annotation..."
                            className="flex-1 px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-100"
                          />
                          <button type="button" onClick={() => void handleSaveItemNote(it)} className="px-2 py-1 rounded bg-emerald-500 text-slate-950 font-bold text-[10px]">
                            Save
                          </button>
                          <button type="button" onClick={() => setEditingItemId(null)} className="text-[10px] text-slate-400">
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <div className="flex items-center gap-2 text-[11px]">
                          {it.analyst_note && (
                            <span className="text-amber-200/90 italic">Note: {it.analyst_note}</span>
                          )}
                          <button
                            type="button"
                            onClick={() => {
                              setEditingItemId(it.id);
                              setItemNoteDraft(it.analyst_note || "");
                            }}
                            className="text-[10px] text-slate-500 hover:text-slate-300 underline"
                          >
                            {it.analyst_note ? "Edit note" : "+ note"}
                          </button>
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
