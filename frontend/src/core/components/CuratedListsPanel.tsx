import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Award,
  Check,
  ExternalLink,
  Image as ImageIcon,
  Link2,
  Loader2,
  Plus,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import {
  curatedListsApi,
  type CuratedAppId,
  type CuratedListItem,
  type CuratedListSummary,
} from "../curatedListsApi";

export interface CuratedPanelLabels {
  doneLabel: string;
  activeLabel: string;
  availableLabel: string;
  itemUnit: string;
  primaryActionLabel?: string;
}

interface Props {
  appId: CuratedAppId;
  accent?: "violet" | "orange" | "emerald" | "amber";
  refreshKey?: number | string;
  labels: CuratedPanelLabels;
  onPrimaryAction?: (item: CuratedListItem) => void | Promise<void>;
  onOpenMatched?: (item: CuratedListItem) => void;
}

const ACCENT_STYLES = {
  violet: {
    pillActive: "bg-violet-500/20 border-violet-500/45 text-violet-200",
    barFill: "from-violet-500 via-fuchsia-500 to-cyan-400",
    accentBtn: "bg-violet-500 hover:bg-violet-400 text-slate-950",
    badgeAvail: "bg-cyan-500/15 border-cyan-500/40 text-cyan-200",
  },
  orange: {
    pillActive: "bg-orange-500/20 border-orange-500/45 text-orange-200",
    barFill: "from-orange-500 via-amber-500 to-emerald-400",
    accentBtn: "bg-orange-500 hover:bg-orange-400 text-slate-950",
    badgeAvail: "bg-amber-500/15 border-amber-500/40 text-amber-200",
  },
  emerald: {
    pillActive: "bg-emerald-500/20 border-emerald-500/45 text-emerald-200",
    barFill: "from-emerald-500 via-teal-400 to-cyan-400",
    accentBtn: "bg-emerald-500 hover:bg-emerald-400 text-slate-950",
    badgeAvail: "bg-cyan-500/15 border-cyan-500/40 text-cyan-200",
  },
  amber: {
    pillActive: "bg-amber-500/20 border-amber-500/45 text-amber-200",
    barFill: "from-amber-400 via-yellow-500 to-emerald-400",
    accentBtn: "bg-amber-500 hover:bg-amber-400 text-slate-950",
    badgeAvail: "bg-emerald-500/15 border-emerald-500/40 text-emerald-200",
  },
} as const;

const CATEGORY_PALETTE = [
  { badge: "bg-violet-500/15 border-violet-500/40 text-violet-200", bar: "bg-gradient-to-r from-violet-500 to-fuchsia-400" },
  { badge: "bg-cyan-500/15 border-cyan-500/40 text-cyan-200", bar: "bg-gradient-to-r from-cyan-500 to-sky-400" },
  { badge: "bg-amber-500/15 border-amber-500/40 text-amber-200", bar: "bg-gradient-to-r from-amber-500 to-yellow-400" },
  { badge: "bg-emerald-500/15 border-emerald-500/40 text-emerald-200", bar: "bg-gradient-to-r from-emerald-500 to-teal-400" },
  { badge: "bg-rose-500/15 border-rose-500/40 text-rose-200", bar: "bg-gradient-to-r from-rose-500 to-pink-400" },
  { badge: "bg-indigo-500/15 border-indigo-500/40 text-indigo-200", bar: "bg-gradient-to-r from-indigo-500 to-blue-400" },
];

function categoryStyle(category: string): (typeof CATEGORY_PALETTE)[number] {
  const key = (category || "Other").trim().toLowerCase();
  let h = 0;
  for (let i = 0; i < key.length; i++) {
    h = (h * 31 + key.charCodeAt(i)) >>> 0;
  }
  return CATEGORY_PALETTE[h % CATEGORY_PALETTE.length];
}

export const CuratedListsPanel: React.FC<Props> = ({
  appId,
  accent = "violet",
  refreshKey,
  labels,
  onPrimaryAction,
  onOpenMatched,
}) => {
  const theme = ACCENT_STYLES[accent];
  const [lists, setLists] = useState<CuratedListSummary[]>([]);
  const [activeListId, setActiveListId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [stateFilter, setStateFilter] = useState<
    "all" | "done" | "active" | "available" | "remaining"
  >("all");
  const [catFilter, setCatFilter] = useState<string>("ALL");
  const [searchQ, setSearchQ] = useState("");
  const [busyItemId, setBusyItemId] = useState<number | null>(null);

  // Import modal state
  const [importOpen, setImportOpen] = useState(false);
  const [importMode, setImportMode] = useState<"url" | "text" | "image">("url");
  const [impTitle, setImpTitle] = useState("");
  const [impSource, setImpSource] = useState("");
  const [impUrl, setImpUrl] = useState("");
  const [impText, setImpText] = useState("");
  const [impFile, setImpFile] = useState<File | null>(null);
  const [importing, setImporting] = useState(false);
  const [importErr, setImportErr] = useState<string | null>(null);

  const loadLists = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await curatedListsApi.getLists(appId);
      setLists(res.lists);
      setActiveListId((prev) => {
        if (prev && res.lists.some((l) => l.id === prev)) return prev;
        return res.lists[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load curated lists");
    } finally {
      setLoading(false);
    }
  }, [appId]);

  useEffect(() => {
    void loadLists();
  }, [loadLists, refreshKey]);

  const activeList = useMemo(
    () => lists.find((l) => l.id === activeListId) ?? lists[0] ?? null,
    [lists, activeListId]
  );

  const replaceListSummary = (updated: CuratedListSummary) => {
    setLists((prev) => prev.map((l) => (l.id === updated.id ? updated : l)));
  };

  const handleToggleAdvice = async (lst: CuratedListSummary) => {
    const updated = await curatedListsApi.updateList(appId, lst.id, {
      enabled_for_advice: !lst.enabled_for_advice,
    });
    replaceListSummary(updated);
  };

  const handleDeleteList = async (lst: CuratedListSummary) => {
    if (lst.is_builtin) return;
    await curatedListsApi.deleteList(appId, lst.id);
    setLists((prev) => {
      const remaining = prev.filter((l) => l.id !== lst.id);
      if (activeListId === lst.id) setActiveListId(remaining[0]?.id ?? null);
      return remaining;
    });
  };

  const handleToggleDone = async (it: CuratedListItem) => {
    setBusyItemId(it.id);
    try {
      const nextStatus = it.match_state === "done" || it.user_status === "done" ? "" : "done";
      const updated = await curatedListsApi.updateItem(appId, it.id, { user_status: nextStatus });
      replaceListSummary(updated);
    } finally {
      setBusyItemId(null);
    }
  };

  const handlePrimaryClick = async (it: CuratedListItem) => {
    if (it.matched_local_id && onOpenMatched) {
      onOpenMatched(it);
      return;
    }
    if (!onPrimaryAction) return;
    setBusyItemId(it.id);
    try {
      await onPrimaryAction(it);
      await loadLists();
    } finally {
      setBusyItemId(null);
    }
  };

  const handleImportSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setImporting(true);
    setImportErr(null);
    try {
      let created: CuratedListSummary;
      if (importMode === "image") {
        if (!impFile) throw new Error("Choose an infographic or list screenshot to upload.");
        created = await curatedListsApi.importFromImage(appId, impFile, {
          title: impTitle.trim() || undefined,
          source_name: impSource.trim() || undefined,
          source_url: impUrl.trim() || undefined,
        });
      } else {
        created = await curatedListsApi.importFromTextOrUrl(appId, {
          title: impTitle.trim(),
          source_name: impSource.trim(),
          source_url: importMode === "url" ? impUrl.trim() : "",
          raw_text: importMode === "text" ? impText.trim() : "",
        });
      }
      setLists((prev) => [...prev, created]);
      setActiveListId(created.id);
      setStateFilter("all");
      setCatFilter("ALL");
      setImportOpen(false);
      setImpTitle("");
      setImpSource("");
      setImpUrl("");
      setImpText("");
      setImpFile(null);
    } catch (err) {
      setImportErr(err instanceof Error ? err.message : "Could not import list");
    } finally {
      setImporting(false);
    }
  };

  const filteredItems = useMemo(() => {
    if (!activeList) return [];
    const q = searchQ.trim().toLowerCase();
    return activeList.items.filter((it) => {
      if (catFilter !== "ALL" && (it.category || "Other") !== catFilter) return false;
      if (stateFilter === "done" && it.match_state !== "done") return false;
      if (stateFilter === "active" && it.match_state !== "active") return false;
      if (stateFilter === "available" && it.match_state !== "available") return false;
      if (stateFilter === "remaining" && (it.match_state === "done" || it.match_state === "skipped")) {
        return false;
      }
      if (q) {
        const hay = `${it.title} ${it.category} ${it.note} ${it.platform_hint}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [activeList, catFilter, stateFilter, searchQ]);

  const scoreRange = useMemo(() => {
    if (!activeList) return { min: 0, max: 100 };
    const scores = activeList.items
      .map((i) => i.score)
      .filter((s): s is number => typeof s === "number" && Number.isFinite(s));
    if (scores.length === 0) return { min: 0, max: activeList.score_max || 100 };
    const maxS = Math.max(...scores, activeList.score_max || 100);
    const minS = Math.min(...scores);
    return { min: Math.max(0, minS - 8), max: maxS };
  }, [activeList]);

  if (loading && lists.length === 0) {
    return (
      <div className="py-12 text-center text-xs text-slate-400">
        Loading Curated Canon Lists...
      </div>
    );
  }

  return (
    <div className="space-y-4 text-xs">
      {error && (
        <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/35 text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)}>
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* List Switcher + Import Button */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {lists.map((lst) => (
            <button
              key={lst.id}
              type="button"
              onClick={() => {
                setActiveListId(lst.id);
                setCatFilter("ALL");
                setStateFilter("all");
              }}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold transition ${
                activeList?.id === lst.id
                  ? theme.pillActive
                  : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              <Award className="w-3.5 h-3.5" />
              <span>{lst.title}</span>
              <span className="px-1.5 py-0.5 rounded bg-slate-950/70 text-[10px] tabular-nums text-slate-300">
                {lst.done_count}/{lst.total_items}
              </span>
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => {
            setImportErr(null);
            setImportOpen(true);
          }}
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-bold transition ${theme.accentBtn}`}
        >
          <Plus className="w-3.5 h-3.5" />
          Import List (URL / Text / Image)
        </button>
      </div>

      {activeList && (
        <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3.5">
          {/* Infographic Header */}
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1 max-w-3xl">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-300">
                  {activeList.source_name || "Curated"}
                </span>
                {activeList.source_url && (
                  <a
                    href={activeList.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:text-cyan-200"
                  >
                    Source <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </div>
              <h2 className="text-base font-bold text-slate-100">{activeList.title}</h2>
              {activeList.subtitle && <p className="text-[11px] text-slate-400">{activeList.subtitle}</p>}
            </div>

            <div className="flex items-center gap-2.5">
              <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-200 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={activeList.enabled_for_advice}
                  onChange={() => void handleToggleAdvice(activeList)}
                  className="accent-cyan-400"
                />
                <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                Use in AI Advice
              </label>

              {!activeList.is_builtin && (
                <button
                  type="button"
                  onClick={() => void handleDeleteList(activeList)}
                  title="Delete custom imported list"
                  className="p-1.5 rounded-lg border border-rose-500/35 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Slim 4-Metric Infographic Strip + Overall Progress Bar */}
          <div className="space-y-2">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 tabular-nums">
              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "done" ? "all" : "done")}
                className={`text-left rounded-lg border px-3 py-2 transition ${
                  stateFilter === "done"
                    ? "bg-emerald-500/15 border-emerald-500/45"
                    : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="text-[10px] uppercase text-slate-400">{labels.doneLabel}</div>
                <div className="text-base font-bold text-emerald-300">
                  {activeList.done_count}{" "}
                  <span className="text-xs font-normal text-slate-500">/ {activeList.total_items}</span>
                </div>
              </button>

              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "active" ? "all" : "active")}
                className={`text-left rounded-lg border px-3 py-2 transition ${
                  stateFilter === "active"
                    ? "bg-amber-500/15 border-amber-500/45"
                    : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="text-[10px] uppercase text-slate-400">{labels.activeLabel}</div>
                <div className="text-base font-bold text-amber-300">{activeList.active_count}</div>
              </button>

              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "available" ? "all" : "available")}
                className={`text-left rounded-lg border px-3 py-2 transition ${
                  stateFilter === "available"
                    ? "bg-cyan-500/15 border-cyan-500/45"
                    : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="text-[10px] uppercase text-slate-400">{labels.availableLabel}</div>
                <div className="text-base font-bold text-cyan-300">{activeList.available_count}</div>
              </button>

              <button
                type="button"
                onClick={() => setStateFilter(stateFilter === "remaining" ? "all" : "remaining")}
                className={`text-left rounded-lg border px-3 py-2 transition ${
                  stateFilter === "remaining"
                    ? "bg-violet-500/15 border-violet-500/45"
                    : "bg-slate-950/70 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div className="text-[10px] uppercase text-slate-400">Completion</div>
                <div className="text-base font-bold text-slate-100">{activeList.completion_pct.toFixed(0)}%</div>
              </button>
            </div>

            <div className="h-1.5 w-full rounded-full bg-slate-950 overflow-hidden border border-slate-800/80">
              <div
                className={`h-full bg-gradient-to-r ${theme.barFill} transition-all duration-300`}
                style={{ width: `${Math.min(100, Math.max(0, activeList.completion_pct))}%` }}
              />
            </div>
          </div>

          {/* Visual Capitalist Category Share Pills */}
          {activeList.category_breakdown.length > 1 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[10px] uppercase tracking-wider text-slate-500 font-bold mr-1">
                {activeList.category_label}:
              </span>
              <button
                type="button"
                onClick={() => setCatFilter("ALL")}
                className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold ${
                  catFilter === "ALL"
                    ? "bg-slate-800 border-slate-600 text-slate-100"
                    : "bg-slate-950 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                All ({activeList.total_items})
              </button>
              {activeList.category_breakdown.map((cb) => {
                const st = categoryStyle(cb.category);
                const selected = catFilter === cb.category;
                return (
                  <button
                    key={cb.category}
                    type="button"
                    onClick={() => setCatFilter(selected ? "ALL" : cb.category)}
                    className={`px-2 py-0.5 rounded-full border text-[10.5px] font-semibold tabular-nums transition ${
                      selected
                        ? `${st.badge} ring-1 ring-white/25`
                        : "bg-slate-950 border-slate-800 text-slate-300 hover:border-slate-700"
                    }`}
                  >
                    {cb.category} · {cb.total}
                    {cb.done > 0 ? ` (${cb.done}✓)` : ""}
                  </button>
                );
              })}
            </div>
          )}

          {/* Filter Strip + Search */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800/70">
            <div className="flex flex-wrap items-center gap-1">
              {(
                [
                  { id: "all", label: "All" },
                  { id: "remaining", label: "Unfinished" },
                  { id: "available", label: labels.availableLabel },
                  { id: "active", label: labels.activeLabel },
                  { id: "done", label: labels.doneLabel },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setStateFilter(tab.id)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition ${
                    stateFilter === tab.id
                      ? "bg-slate-800 text-slate-100"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="relative min-w-[200px]">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
                placeholder={`Filter ${labels.itemUnit}...`}
                className="w-full pl-8 pr-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-slate-100 placeholder:text-slate-500 text-[11px] focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>

          {/* Ranked Score Bar Chart */}
          <div className="space-y-1.5 max-h-[620px] overflow-y-auto pr-1">
            {filteredItems.length === 0 ? (
              <div className="py-8 text-center text-slate-500">
                No {labels.itemUnit} match the active filters.
              </div>
            ) : (
              filteredItems.map((it) => {
                const cStyle = categoryStyle(it.category);
                const isDone = it.match_state === "done";
                const isBusy = busyItemId === it.id;
                const thumbUrl = typeof it.matched_meta?.image_url === "string" ? it.matched_meta.image_url : "";
                const span = Math.max(1, scoreRange.max - scoreRange.min);
                const fillPct =
                  it.score != null
                    ? Math.max(14, Math.min(100, ((it.score - scoreRange.min) / span) * 100))
                    : 60;

                return (
                  <div
                    key={it.id}
                    className={`rounded-lg border px-2.5 py-2 flex flex-wrap sm:flex-nowrap items-center gap-2.5 transition ${
                      isDone
                        ? "bg-emerald-500/[0.06] border-emerald-500/30"
                        : "bg-slate-950/70 border-slate-800/90 hover:border-slate-700"
                    }`}
                  >
                    {/* Rank + Done Toggle */}
                    <div className="flex items-center gap-2 shrink-0 w-16">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleToggleDone(it)}
                        title={isDone ? `Unmark ${labels.doneLabel}` : `Mark ${labels.doneLabel}`}
                        className={`w-5 h-5 rounded flex items-center justify-center border transition ${
                          isDone
                            ? "bg-emerald-500 border-emerald-400 text-slate-950"
                            : "bg-slate-900 border-slate-700 text-slate-500 hover:text-emerald-300 hover:border-emerald-500/50"
                        }`}
                      >
                        <Check className="w-3 h-3" />
                      </button>
                      <span className="font-black text-slate-400 tabular-nums text-[11px]">
                        #{it.rank}
                      </span>
                    </div>

                    {thumbUrl && (
                      <img
                        src={thumbUrl}
                        alt={it.title}
                        loading="lazy"
                        onError={(e) => {
                          (e.currentTarget as HTMLImageElement).style.display = "none";
                        }}
                        className="w-16 h-9 rounded object-cover shrink-0 bg-slate-900 border border-slate-800/80"
                      />
                    )}

                    {/* Title + Year + Note */}
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`font-semibold truncate ${
                            isDone ? "text-emerald-200" : "text-slate-100"
                          }`}
                        >
                          {it.title}
                        </span>
                        {it.year && (
                          <span className="text-[10px] text-slate-500 tabular-nums">({it.year})</span>
                        )}
                        {it.category && (
                          <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-semibold ${cStyle.badge}`}>
                            {it.category}
                          </span>
                        )}
                        {it.match_label && (
                          <span
                            className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${
                              it.match_state === "done"
                                ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                                : it.match_state === "active"
                                ? "bg-amber-500/20 border-amber-500/40 text-amber-200"
                                : theme.badgeAvail
                            }`}
                          >
                            {it.match_label}
                          </span>
                        )}
                      </div>
                      {it.note && (
                        <div className="text-[10.5px] text-slate-400 truncate mt-0.5" title={it.note}>
                          {it.note}
                        </div>
                      )}
                    </div>

                    {/* Visual Capitalist Proportional Score Bar */}
                    <div className="w-full sm:w-44 shrink-0 flex items-center gap-2">
                      <div className="flex-1 h-2 rounded-full bg-slate-900 overflow-hidden border border-slate-800">
                        <div
                          className={`h-full rounded-full ${cStyle.bar}`}
                          style={{ width: `${fillPct}%` }}
                        />
                      </div>
                      <span className="w-10 text-right font-bold tabular-nums text-slate-200 text-[11px]">
                        {it.score != null ? it.score.toFixed(1) : "—"}
                      </span>
                    </div>

                    {/* Primary App Action */}
                    {(onPrimaryAction || (it.matched_local_id && onOpenMatched)) && (
                      <div className="shrink-0">
                        {it.matched_local_id && onOpenMatched ? (
                          <button
                            type="button"
                            onClick={() => void handlePrimaryClick(it)}
                            className="px-2 py-1 rounded-md border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-[10.5px] font-semibold"
                          >
                            Open
                          </button>
                        ) : (
                          it.match_state !== "active" &&
                          onPrimaryAction && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handlePrimaryClick(it)}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200 text-[10.5px] font-semibold disabled:opacity-50"
                            >
                              {isBusy ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Plus className="w-3 h-3" />
                              )}
                              {labels.primaryActionLabel || "Add"}
                            </button>
                          )
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Import Modal: URL / Text / Infographic Screenshot */}
      {importOpen && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-2xl border border-slate-700 bg-[#0d1424] p-5 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-slate-100">Import Curated List</h3>
                <p className="text-[11px] text-slate-400">
                  Extract any ranked list from a webpage, pasted text, or infographic screenshot
                </p>
              </div>
              <button
                type="button"
                onClick={() => setImportOpen(false)}
                className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
              {(
                [
                  { id: "url", label: "Paste URL", icon: <Link2 className="w-3 h-3" /> },
                  { id: "text", label: "Paste Text", icon: <Sparkles className="w-3 h-3" /> },
                  { id: "image", label: "Screenshot / Infographic", icon: <ImageIcon className="w-3 h-3" /> },
                ] as const
              ).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => setImportMode(m.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md font-semibold transition ${
                    importMode === m.id ? theme.pillActive : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {m.icon}
                  {m.label}
                </button>
              ))}
            </div>

            {importErr && (
              <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200 text-[11px]">
                {importErr}
              </div>
            )}

            <form onSubmit={handleImportSubmit} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <input
                  type="text"
                  value={impTitle}
                  onChange={(e) => setImpTitle(e.target.value)}
                  placeholder="List title (optional — auto-detected)"
                  className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
                <input
                  type="text"
                  value={impSource}
                  onChange={(e) => setImpSource(e.target.value)}
                  placeholder="Source name (e.g. Visual Capitalist)"
                  className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
              </div>

              {importMode === "url" && (
                <input
                  type="url"
                  required
                  value={impUrl}
                  onChange={(e) => setImpUrl(e.target.value)}
                  placeholder="https://www.visualcapitalist.com/..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
              )}

              {importMode === "text" && (
                <textarea
                  rows={6}
                  required
                  value={impText}
                  onChange={(e) => setImpText(e.target.value)}
                  placeholder="Paste the ranked list, table, or article text here..."
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                />
              )}

              {importMode === "image" && (
                <div className="space-y-2">
                  <input
                    type="file"
                    accept="image/*"
                    required
                    onChange={(e) => setImpFile(e.target.files?.[0] ?? null)}
                    className="w-full text-[11px] text-slate-300 file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border file:border-slate-700 file:bg-slate-900 file:text-slate-200"
                  />
                  <input
                    type="url"
                    value={impUrl}
                    onChange={(e) => setImpUrl(e.target.value)}
                    placeholder="Source URL (optional link back)"
                    className="w-full px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500"
                  />
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setImportOpen(false)}
                  className="px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-white"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={importing}
                  className={`inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg font-bold disabled:opacity-50 ${theme.accentBtn}`}
                >
                  {importing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  {importing ? "Extracting..." : "Extract & Match"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
