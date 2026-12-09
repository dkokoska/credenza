import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  ClipboardCheck,
  FileUp,
  Pencil,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../api";
import type { EssayCriterion, EssayRubric } from "../types";

const RUBRIC_TYPES = [
  "All",
  "Expository",
  "Argumentative",
  "Narrative",
  "Literary Analysis",
  "Research",
  "Persuasive",
  "Journalism",
  "Custom",
] as const;

const EDITABLE_TYPES = RUBRIC_TYPES.filter((t) => t !== "All");

interface DraftRubric {
  editingId: string | null;
  name: string;
  rubric_type: string;
  scoring_mode: "points" | "percentage";
  grade_level: string;
  description: string;
  criteria: EssayCriterion[];
}

export const EssayRubricsPage: React.FC = () => {
  const [rubrics, setRubrics] = useState<EssayRubric[]>([]);
  const [typeFilter, setTypeFilter] = useState<string>("All");
  const [loading, setLoading] = useState(true);
  const [extracting, setExtracting] = useState(false);
  const [savingDraft, setSavingDraft] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<DraftRubric | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadRubrics = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.getEssayRubrics();
      setRubrics(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rubrics");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadRubrics();
  }, []);

  const filteredRubrics = useMemo(() => {
    if (typeFilter === "All") return rubrics;
    return rubrics.filter((r) => (r.rubric_type || "Custom") === typeFilter);
  }, [rubrics, typeFilter]);

  const handleUploadRubric = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setExtracting(true);
    setError(null);
    try {
      const parsed = await api.extractRubricFile(file);
      setDraft({
        editingId: null,
        name: parsed.name,
        rubric_type: parsed.rubric_type || "Custom",
        scoring_mode: parsed.scoring_mode === "percentage" ? "percentage" : "points",
        grade_level: parsed.grade_level || "High School",
        description: parsed.description || "",
        criteria: parsed.criteria ?? [],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to extract rubric from file");
    } finally {
      setExtracting(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const openEditModal = (r: EssayRubric) => {
    setDraft({
      editingId: r.id,
      name: r.name,
      rubric_type: r.rubric_type || "Custom",
      scoring_mode: r.scoring_mode === "percentage" ? "percentage" : "points",
      grade_level: r.grade_level,
      description: r.description,
      criteria: r.criteria.map((c) => ({
        ...c,
        levels: (c.levels ?? []).map((lv) => ({ ...lv })),
      })),
    });
  };

  const updateDraftCriterion = (idx: number, patch: Partial<EssayCriterion>) => {
    setDraft((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        criteria: prev.criteria.map((c, i) => (i === idx ? { ...c, ...patch } : c)),
      };
    });
  };

  const updateDraftLevel = (
    cIdx: number,
    lIdx: number,
    field: "label" | "points" | "description",
    value: string | number
  ) => {
    setDraft((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        criteria: prev.criteria.map((c, ci) => {
          if (ci !== cIdx) return c;
          const nextLevels = (c.levels ?? []).map((lv, li) =>
            li === lIdx ? { ...lv, [field]: value } : lv
          );
          return { ...c, levels: nextLevels };
        }),
      };
    });
  };

  const handleSaveDraft = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft) return;
    setSavingDraft(true);
    setError(null);
    try {
      const payload = {
        name: draft.name,
        rubric_type: draft.rubric_type,
        scoring_mode: draft.scoring_mode,
        grade_level: draft.grade_level,
        description: draft.description,
        criteria: draft.criteria,
      };
      if (draft.editingId) {
        await api.updateEssayRubric(draft.editingId, payload);
      } else {
        await api.createEssayRubric(payload);
      }
      setDraft(null);
      await loadRubrics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save rubric");
    } finally {
      setSavingDraft(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteEssayRubric(id);
      await loadRubrics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete rubric");
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Gemini Rubric Upload */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-2.5">
          <ClipboardCheck className="w-5 h-5 text-indigo-400" />
          <div>
            <h1 className="text-xl font-bold text-slate-100">Grading Rubrics</h1>
            <p className="text-xs text-slate-400">
              Point-based matrices &amp; weighted rubrics — upload any Word doc (.docx), PDF, or image to auto-import with Gemini
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <input
            ref={fileInputRef}
            type="file"
            accept=".docx,.pdf,.png,.jpg,.jpeg,.webp,.txt,.md"
            onChange={handleUploadRubric}
            className="hidden"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={extracting}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-50 transition"
          >
            {extracting ? (
              <Sparkles className="w-4 h-4 animate-spin" />
            ) : (
              <FileUp className="w-4 h-4" />
            )}
            {extracting ? "Extracting Matrix with Gemini..." : "Upload Rubric (Word / PDF / Image)"}
          </button>
        </div>
      </div>

      {/* Rubric Type Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-3">
        {RUBRIC_TYPES.map((t) => {
          const active = typeFilter === t;
          const count =
            t === "All"
              ? rubrics.length
              : rubrics.filter((r) => (r.rubric_type || "Custom") === t).length;
          return (
            <button
              key={t}
              type="button"
              onClick={() => setTypeFilter(t)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition tabular-nums ${
                active
                  ? "bg-indigo-500/20 border-indigo-400/50 text-indigo-200"
                  : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
              }`}
            >
              {t} ({count})
            </button>
          );
        })}
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {error}
        </div>
      )}

      {/* Rubrics Matrix Library */}
      {loading && rubrics.length === 0 ? (
        <div className="py-12 text-center text-sm text-slate-400">Loading rubrics...</div>
      ) : filteredRubrics.length === 0 ? (
        <div className="py-12 text-center text-sm text-slate-500 bg-[#0d1424] border border-slate-800 rounded-xl space-y-2">
          <div>No rubrics in &ldquo;{typeFilter}&rdquo; yet.</div>
          <div className="text-xs text-slate-400">
            Click <strong className="text-indigo-300">Upload Rubric Image / PDF</strong> above to extract a rubric into this category.
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {filteredRubrics.map((r) => {
            const hasLevels = r.criteria.some((c) => (c.levels?.length ?? 0) > 0);
            return (
              <div
                key={r.id}
                className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden"
              >
                <div className="px-5 py-4 border-b border-slate-800 flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base font-bold text-slate-100">{r.name}</h2>
                      <span className="px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/40 text-indigo-300 text-[10px] font-bold">
                        {r.rubric_type}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[10px] font-bold tabular-nums">
                        {r.scoring_mode === "points"
                          ? `${r.total_points} Total Pts`
                          : "100% Weighted"}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-[10px] font-medium">
                        {r.grade_level}
                      </span>
                    </div>
                    {r.description && (
                      <p className="text-xs text-slate-400">{r.description}</p>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400">
                      {r.is_builtin ? "Built-In Standard" : "Custom"}
                    </span>
                    {!r.is_builtin && (
                      <>
                        <button
                          type="button"
                          onClick={() => openEditModal(r)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200"
                        >
                          <Pencil className="w-3 h-3" /> Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(r.id)}
                          className="p-1.5 rounded bg-slate-900 hover:bg-rose-500/20 border border-slate-800 hover:border-rose-500/40 text-slate-400 hover:text-rose-300"
                          title="Delete rubric"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Analytic Matrix Table */}
                <div className="overflow-x-auto">
                  {hasLevels ? (
                    <table className="w-full text-xs text-left border-collapse">
                      <tbody className="divide-y divide-slate-800/80">
                        {r.criteria.map((c) => (
                          <tr key={c.name} className="align-top hover:bg-slate-800/20">
                            <td className="p-3.5 w-60 bg-slate-950/50 border-r border-slate-800/80">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-bold text-slate-100">{c.name}</span>
                                <span className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 text-[10px] font-bold tabular-nums shrink-0">
                                  {r.scoring_mode === "points"
                                    ? `${c.max_points} pts`
                                    : `${c.weight}%`}
                                </span>
                              </div>
                              {c.description && (
                                <p className="text-[11px] text-slate-400 mt-1.5 leading-snug">
                                  {c.description}
                                </p>
                              )}
                            </td>

                            {(c.levels ?? []).map((lv, idx) => (
                              <td
                                key={`${c.name}-${idx}`}
                                className="p-3 min-w-[145px] border-r border-slate-800/60 last:border-r-0"
                              >
                                <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300 mb-1 tabular-nums">
                                  {lv.points} – {lv.label}
                                </div>
                                <p className="text-[11px] text-slate-300 leading-snug">
                                  {lv.description}
                                </p>
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-3">
                      {r.criteria.map((c) => (
                        <div
                          key={c.name}
                          className="bg-slate-900/60 border border-slate-800 rounded-lg p-3 space-y-1"
                        >
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-bold text-slate-100">{c.name}</span>
                            <span className="text-indigo-300 font-bold tabular-nums">
                              {r.scoring_mode === "points"
                                ? `${c.max_points} pts`
                                : `${c.weight}%`}
                            </span>
                          </div>
                          {c.description && (
                            <p className="text-[11px] text-slate-400">{c.description}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Quick-Edit Modal (After Image/PDF Extract or Edit Custom) */}
      {draft && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <form
            onSubmit={handleSaveDraft}
            className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-4xl w-full max-h-[90vh] overflow-y-auto p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-100">
                  {draft.editingId ? "Edit Custom Rubric" : "Review & Save Extracted Rubric"}
                </h2>
                <p className="text-xs text-slate-400">
                  Verify or tweak criteria, points, and descriptors before saving to your library
                </p>
              </div>
              <button
                type="button"
                onClick={() => setDraft(null)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
              <label className="space-y-1 sm:col-span-2">
                <span className="text-slate-300 font-medium block">Rubric Name</span>
                <input
                  type="text"
                  required
                  value={draft.name}
                  onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Rubric Type</span>
                <select
                  value={draft.rubric_type}
                  onChange={(e) => setDraft({ ...draft, rubric_type: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  {EDITABLE_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </label>

              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Scoring Mode</span>
                <select
                  value={draft.scoring_mode}
                  onChange={(e) =>
                    setDraft({
                      ...draft,
                      scoring_mode: e.target.value === "percentage" ? "percentage" : "points",
                    })
                  }
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                >
                  <option value="points">Points Matrix</option>
                  <option value="percentage">Percentage Weighted</option>
                </select>
              </label>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Grade Level</span>
                <input
                  type="text"
                  value={draft.grade_level}
                  onChange={(e) => setDraft({ ...draft, grade_level: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-300 font-medium block">Description</span>
                <input
                  type="text"
                  value={draft.description}
                  onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
                />
              </label>
            </div>

            {/* Editable Criteria Rows */}
            <div className="space-y-3 pt-1">
              <div className="text-xs font-bold uppercase tracking-wider text-slate-400">
                Extracted Criteria ({draft.criteria.length})
              </div>
              {draft.criteria.map((c, cIdx) => (
                <div
                  key={cIdx}
                  className="bg-slate-950/70 border border-slate-800 rounded-xl p-3 space-y-2.5 text-xs"
                >
                  <div className="grid grid-cols-12 gap-2">
                    <input
                      type="text"
                      value={c.name}
                      onChange={(e) => updateDraftCriterion(cIdx, { name: e.target.value })}
                      placeholder="Criterion Name"
                      className="col-span-5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 font-semibold text-slate-100"
                    />
                    {draft.scoring_mode === "points" ? (
                      <input
                        type="number"
                        step="0.5"
                        min={1}
                        value={c.max_points}
                        onChange={(e) =>
                          updateDraftCriterion(cIdx, { max_points: Number(e.target.value) })
                        }
                        title="Max Points"
                        className="col-span-2 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-indigo-300 font-bold tabular-nums"
                      />
                    ) : (
                      <input
                        type="number"
                        step="1"
                        min={1}
                        value={c.weight}
                        onChange={(e) =>
                          updateDraftCriterion(cIdx, { weight: Number(e.target.value) })
                        }
                        title="Weight %"
                        className="col-span-2 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-indigo-300 font-bold tabular-nums"
                      />
                    )}
                    <input
                      type="text"
                      value={c.description}
                      onChange={(e) =>
                        updateDraftCriterion(cIdx, { description: e.target.value })
                      }
                      placeholder="Criterion description"
                      className="col-span-5 px-2.5 py-1.5 rounded bg-slate-900 border border-slate-700 text-slate-300"
                    />
                  </div>

                  {(c.levels?.length ?? 0) > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
                      {(c.levels ?? []).map((lv, lIdx) => (
                        <div
                          key={lIdx}
                          className="bg-slate-900/70 border border-slate-800 rounded-lg p-2 space-y-1"
                        >
                          <div className="flex gap-1">
                            <input
                              type="number"
                              step="0.5"
                              value={lv.points}
                              onChange={(e) =>
                                updateDraftLevel(cIdx, lIdx, "points", Number(e.target.value))
                              }
                              className="w-14 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] font-bold text-cyan-300 tabular-nums"
                            />
                            <input
                              type="text"
                              value={lv.label}
                              onChange={(e) =>
                                updateDraftLevel(cIdx, lIdx, "label", e.target.value)
                              }
                              className="flex-1 min-w-0 px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-[10px] font-semibold text-slate-200"
                            />
                          </div>
                          <textarea
                            rows={2}
                            value={lv.description}
                            onChange={(e) =>
                              updateDraftLevel(cIdx, lIdx, "description", e.target.value)
                            }
                            className="w-full px-1.5 py-1 rounded bg-slate-950 border border-slate-700 text-[10px] text-slate-300 leading-tight"
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-800">
              <button
                type="button"
                onClick={() => setDraft(null)}
                className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingDraft || !draft.name.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-slate-950 text-xs font-bold disabled:opacity-50"
              >
                <Check className="w-4 h-4" />
                {savingDraft ? "Saving..." : "Save Rubric"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
