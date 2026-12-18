import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  CheckSquare,
  Crown,
  FileText,
  Filter,
  Layers,
  Loader2,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { photoThumbUrl, photosApi } from "../api";
import type {
  DocumentClutterCandidate,
  DocumentClutterScanResponse,
  PhotoAutoTrashResponse,
  PhotoBurstAiPickResponse,
  PhotoDuplicateGroup,
  PhotoDuplicatesResponse,
  PhotoItem,
} from "../types";

type TrashFilter = "all" | "photo" | "video" | "auto_flagged";

const TRASH_PAGE_SIZE = 120;

const REASON_LABELS: Record<string, { label: string; badgeCls: string }> = {
  blank_dark: {
    label: "Blank / Pocket",
    badgeCls: "bg-slate-900/90 border-rose-500/45 text-rose-200",
  },
  severe_blur: {
    label: "Severe Blur",
    badgeCls: "bg-slate-900/90 border-amber-500/45 text-amber-200",
  },
  ai_blur: {
    label: "AI Blurry",
    badgeCls: "bg-slate-900/90 border-violet-500/45 text-violet-200",
  },
  receipt: {
    label: "Receipt / Invoice",
    badgeCls: "bg-slate-900/90 border-amber-500/45 text-amber-200",
  },
  financial_statement: {
    label: "Bank / Fin Statement",
    badgeCls: "bg-slate-900/90 border-rose-500/45 text-rose-200",
  },
  paper_doc_screenshot: {
    label: "Paper Doc / Screen",
    badgeCls: "bg-slate-900/90 border-cyan-500/45 text-cyan-200",
  },
};

export type CleanupSubTab = "bursts" | "blurry" | "docs" | "trash";

interface Props {
  onOpenLightbox: (id: number) => void;
  onChanged: () => void;
  refreshToken?: number;
  initialSubTab?: CleanupSubTab;
}

export const PhotoCullDuplicatesView: React.FC<Props> = ({
  onOpenLightbox,
  onChanged,
  refreshToken = 0,
  initialSubTab = "bursts",
}) => {
  const [subTab, setSubTab] = useState<CleanupSubTab>(initialSubTab);

  useEffect(() => {
    setSubTab(initialSubTab);
  }, [initialSubTab]);
  const [dups, setDups] = useState<PhotoDuplicatesResponse | null>(null);
  const [trashedItems, setTrashedItems] = useState<PhotoItem[]>([]);
  const [trashedTotal, setTrashedTotal] = useState(0);
  const [trashedHasMore, setTrashedHasMore] = useState(false);
  const [loadingMoreTrash, setLoadingMoreTrash] = useState(false);
  const [trashFilter, setTrashFilter] = useState<TrashFilter>("all");
  const [confirmEmptyTrash, setConfirmEmptyTrash] = useState(false);

  const [autoTrashPreview, setAutoTrashPreview] = useState<PhotoAutoTrashResponse | null>(null);
  const [includeAiBlur, setIncludeAiBlur] = useState(true);
  const [autoTrashOnScan, setAutoTrashOnScan] = useState(false);
  const [autoTrashing, setAutoTrashing] = useState(false);
  const [savingScanToggle, setSavingScanToggle] = useState(false);

  const [loading, setLoading] = useState(true);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pickingGroupId, setPickingGroupId] = useState<string | null>(null);
  const [aiPickByGroup, setAiPickByGroup] = useState<Record<string, PhotoBurstAiPickResponse>>({});
  const [batchAiPicking, setBatchAiPicking] = useState(false);
  const [batchAiProgress, setBatchAiProgress] = useState<{ done: number; total: number } | null>(null);
  const batchAiStopRef = useRef(false);
  const [batchResolving, setBatchResolving] = useState(false);

  // Private Local Receipt / Statement / Document Clutter Cleaner
  const [docScan, setDocScan] = useState<DocumentClutterScanResponse | null>(null);
  const [docCategoryFilter, setDocCategoryFilter] = useState<
    "all" | "receipt" | "financial_statement" | "paper_doc_screenshot"
  >("all");
  const [docIncludeVisual, setDocIncludeVisual] = useState(true);
  const [docScanning, setDocScanning] = useState(false);
  const [docVerifying, setDocVerifying] = useState(false);
  const [docMutating, setDocMutating] = useState(false);
  const [selectedDocIds, setSelectedDocIds] = useState<Set<number>>(new Set());

  const fetchTrashPage = useCallback(
    async (filter: TrashFilter, offset: number, append: boolean) => {
      const res = await photosApi.listItems({
        trashed: true,
        media_type: filter === "photo" || filter === "video" ? filter : undefined,
        trash_reason_only: filter === "auto_flagged",
        limit: TRASH_PAGE_SIZE,
        offset,
      });
      setTrashedTotal(res.total);
      setTrashedHasMore(res.has_more);
      setTrashedItems((prev) => (append ? [...prev, ...res.items] : res.items));
    },
    []
  );

  const refreshTrashAndPreview = useCallback(
    async (filterOverride?: TrashFilter) => {
      const activeFilter = filterOverride ?? trashFilter;
      const [tRes, previewRes, statusRes] = await Promise.all([
        photosApi.listItems({
          trashed: true,
          media_type:
            activeFilter === "photo" || activeFilter === "video" ? activeFilter : undefined,
          trash_reason_only: activeFilter === "auto_flagged",
          limit: TRASH_PAGE_SIZE,
          offset: 0,
        }),
        photosApi.autoTrashBlurryBlank({ dry_run: true, include_ai_blur: includeAiBlur }),
        photosApi.getStatus(),
      ]);
      setTrashedItems(tRes.items);
      setTrashedTotal(tRes.total);
      setTrashedHasMore(tRes.has_more);
      setAutoTrashPreview(previewRes);
      setAutoTrashOnScan(Boolean(statusRes.auto_trash_on_scan));
    },
    [trashFilter, includeAiBlur]
  );

  const refreshDocScan = useCallback(async (visualOverride?: boolean) => {
    setDocScanning(true);
    try {
      const res = await photosApi.scanDocumentClutter({
        include_visual_heuristic: visualOverride ?? docIncludeVisual,
        limit: 200,
      });
      setDocScan(res);
      setSelectedDocIds((prev) => {
        const valid = new Set(res.candidates.map((c) => c.item.id));
        const next = new Set<number>();
        prev.forEach((id) => {
          if (valid.has(id)) next.add(id);
        });
        return next;
      });
    } catch {
      // non-fatal
    } finally {
      setDocScanning(false);
    }
  }, [docIncludeVisual]);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [dRes] = await Promise.all([
        photosApi.getDuplicates(),
        refreshTrashAndPreview(),
        refreshDocScan(),
      ]);
      setDups(dRes);
    } finally {
      setLoading(false);
    }
  }, [refreshTrashAndPreview, refreshDocScan]);

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let active = true;
    photosApi
      .autoTrashBlurryBlank({ dry_run: true, include_ai_blur: includeAiBlur })
      .then((res) => {
        if (active) setAutoTrashPreview(res);
      })
      .catch(() => {
        // Ignore transient dry-run error
      });
    return () => {
      active = false;
    };
  }, [includeAiBlur]);

  useEffect(() => {
    if (refreshToken > 0) {
      void refreshTrashAndPreview();
    }
  }, [refreshToken, refreshTrashAndPreview]);

  const handleTrashFilterChange = async (next: TrashFilter) => {
    setTrashFilter(next);
    setConfirmEmptyTrash(false);
    await fetchTrashPage(next, 0, false);
  };

  const handleLoadMoreTrash = async () => {
    if (loadingMoreTrash || !trashedHasMore) return;
    setLoadingMoreTrash(true);
    try {
      await fetchTrashPage(trashFilter, trashedItems.length, true);
    } finally {
      setLoadingMoreTrash(false);
    }
  };

  const handleAutoTrashSweep = async () => {
    setErrorMsg(null);
    setAutoTrashing(true);
    try {
      const res = await photosApi.autoTrashBlurryBlank({
        dry_run: false,
        include_ai_blur: includeAiBlur,
      });
      const blankCnt = res.counts_by_reason?.blank_dark ?? 0;
      const severeCnt = res.counts_by_reason?.severe_blur ?? 0;
      const aiCnt = res.counts_by_reason?.ai_blur ?? 0;
      setStatusMsg(
        `Moved ${res.trashed_count} photo(s) to .trash (${blankCnt} blank/pocket, ${severeCnt} severe blur, ${aiCnt} AI blurry). Review below to restore keepers or empty permanently.`
      );
      setTrashFilter("auto_flagged");
      setConfirmEmptyTrash(false);
      onChanged();
      await Promise.all([photosApi.getDuplicates().then(setDups), refreshTrashAndPreview("auto_flagged")]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Auto-trash sweep failed.");
    } finally {
      setAutoTrashing(false);
    }
  };

  const handleToggleScanAutoTrash = async (next: boolean) => {
    setErrorMsg(null);
    setSavingScanToggle(true);
    try {
      const updated = await photosApi.updateAutoTrashSetting(next);
      setAutoTrashOnScan(Boolean(updated.auto_trash_on_scan));
      setStatusMsg(
        next
          ? "Vault scans will now auto-trash newly added blank & severely blurred photos (reviewable in .trash)."
          : "Vault scan auto-trash disabled; scans will index all newly added photos as active."
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save scan auto-trash setting.");
    } finally {
      setSavingScanToggle(false);
    }
  };

  const handleAiPickGroup = async (grp: PhotoDuplicateGroup) => {
    setErrorMsg(null);
    setPickingGroupId(grp.group_id);
    try {
      const pick = await photosApi.aiPickBurstWinner(grp.items.map((i) => i.id));
      setAiPickByGroup((prev) => ({ ...prev, [grp.group_id]: pick }));
      setStatusMsg(`AI Vision compared ${Math.min(5, grp.items.length)} shots and picked #${pick.winner_id}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Local Vision burst pick failed.");
    } finally {
      setPickingGroupId(null);
    }
  };

  const handleResolveGroup = async (grp: PhotoDuplicateGroup) => {
    const aiPick = aiPickByGroup[grp.group_id];
    const keepId = aiPick?.winner_id ?? grp.recommended_keep_id;
    const removeIds = grp.items.filter((i) => i.id !== keepId).map((i) => i.id);
    if (removeIds.length === 0) return;
    await photosApi.resolveDuplicate({ keep_id: keepId, remove_ids: removeIds, mode: "trash" });
    setStatusMsg(`Kept best shot (#${keepId}) and moved ${removeIds.length} duplicate(s) to .trash.`);
    onChanged();
    await loadData();
  };

  const unpickedBursts = useMemo(
    () => (dups?.burst_groups ?? []).filter((g) => !aiPickByGroup[g.group_id]),
    [dups, aiPickByGroup]
  );

  const pickedBursts = useMemo(
    () => (dups?.burst_groups ?? []).filter((g) => Boolean(aiPickByGroup[g.group_id])),
    [dups, aiPickByGroup]
  );

  const handleAiPickAllBursts = async () => {
    if (batchAiPicking || unpickedBursts.length === 0) return;
    batchAiStopRef.current = false;
    setBatchAiPicking(true);
    setErrorMsg(null);
    const queue = [...unpickedBursts];
    setBatchAiProgress({ done: 0, total: queue.length });
    let picked = 0;
    let errors = 0;
    try {
      for (let idx = 0; idx < queue.length; idx += 1) {
        if (batchAiStopRef.current) break;
        const grp = queue[idx];
        setPickingGroupId(grp.group_id);
        try {
          const pick = await photosApi.aiPickBurstWinner(grp.items.map((i) => i.id));
          setAiPickByGroup((prev) => ({ ...prev, [grp.group_id]: pick }));
          picked += 1;
        } catch (err) {
          errors += 1;
          if (picked === 0 && errors === 1) {
            setErrorMsg(err instanceof Error ? err.message : "Local Vision burst pick failed.");
            break;
          }
        } finally {
          setBatchAiProgress({ done: idx + 1, total: queue.length });
        }
      }
      if (picked > 0) {
        setStatusMsg(
          `AI Pick Best finished for ${picked} burst group(s)${
            batchAiStopRef.current ? " (stopped early)" : ""
          }${errors > 0 ? ` · ${errors} skipped` : ""}. Review AI BEST badges below or click Resolve All AI-Picked.`
        );
      }
    } finally {
      setPickingGroupId(null);
      setBatchAiPicking(false);
    }
  };

  const handleResolveAllPickedBursts = async () => {
    if (batchResolving || pickedBursts.length === 0) return;
    setBatchResolving(true);
    setErrorMsg(null);
    let resolvedGroups = 0;
    let trashedShots = 0;
    try {
      for (const grp of pickedBursts) {
        const aiPick = aiPickByGroup[grp.group_id];
        const keepId = aiPick?.winner_id ?? grp.recommended_keep_id;
        const removeIds = grp.items.filter((i) => i.id !== keepId).map((i) => i.id);
        if (removeIds.length === 0) continue;
        await photosApi.resolveDuplicate({ keep_id: keepId, remove_ids: removeIds, mode: "trash" });
        resolvedGroups += 1;
        trashedShots += removeIds.length;
      }
      setStatusMsg(
        `Resolved ${resolvedGroups} AI-picked burst group(s) and moved ${trashedShots} non-keeper(s) to .trash.`
      );
      onChanged();
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Batch burst resolve failed.");
    } finally {
      setBatchResolving(false);
    }
  };

  const handleResolveAllExactDuplicates = async () => {
    const exact = dups?.exact_groups ?? [];
    if (batchResolving || exact.length === 0) return;
    setBatchResolving(true);
    setErrorMsg(null);
    let trashedShots = 0;
    try {
      for (const grp of exact) {
        const keepId = grp.recommended_keep_id;
        const removeIds = grp.items.filter((i) => i.id !== keepId).map((i) => i.id);
        if (removeIds.length === 0) continue;
        await photosApi.resolveDuplicate({ keep_id: keepId, remove_ids: removeIds, mode: "trash" });
        trashedShots += removeIds.length;
      }
      setStatusMsg(
        `Resolved ${exact.length} exact duplicate group(s) and moved ${trashedShots} redundant copy/copies to .trash.`
      );
      onChanged();
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Batch duplicate resolve failed.");
    } finally {
      setBatchResolving(false);
    }
  };

  const handleRestore = async (id: number) => {
    await photosApi.batchUpdate({ photo_ids: [id], action: "restore" });
    setStatusMsg(`Restored #${id} to the active vault and exempted it from future auto-trash sweeps.`);
    onChanged();
    await refreshTrashAndPreview();
  };

  const handlePermanentDeleteOne = async (id: number) => {
    await photosApi.batchUpdate({ photo_ids: [id], action: "permanent_delete" });
    setStatusMsg(`Permanently deleted item #${id} from .trash.`);
    onChanged();
    await refreshTrashAndPreview();
  };

  const handleEmptyTrash = async () => {
    const res = await photosApi.emptyTrash();
    setConfirmEmptyTrash(false);
    setStatusMsg(`Permanently deleted ${res.deleted} item(s) from .trash.`);
    onChanged();
    await refreshTrashAndPreview();
  };

  const visibleDocCandidates = useMemo(() => {
    const all = docScan?.candidates ?? [];
    if (docCategoryFilter === "all") return all;
    return all.filter((c) => c.category === docCategoryFilter);
  }, [docScan, docCategoryFilter]);

  const toggleDocSelected = (id: number) => {
    setSelectedDocIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleTrashSelectedDocs = async () => {
    const ids = Array.from(selectedDocIds);
    if (!ids.length || docMutating) return;
    setDocMutating(true);
    setErrorMsg(null);
    try {
      const byCat: Record<string, number[]> = {
        receipt: [],
        financial_statement: [],
        paper_doc_screenshot: [],
      };
      for (const c of docScan?.candidates ?? []) {
        if (selectedDocIds.has(c.item.id)) {
          const bucket = byCat[c.category] ?? byCat.paper_doc_screenshot;
          bucket.push(c.item.id);
        }
      }
      let moved = 0;
      for (const [reason, catIds] of Object.entries(byCat)) {
        if (!catIds.length) continue;
        const r = await photosApi.batchUpdate({
          photo_ids: catIds,
          action: "trash",
          trash_reason: reason,
        });
        moved += r.affected;
      }
      setStatusMsg(
        `Moved ${moved} receipt/statement/document photo(s) to .trash (review & restore anytime below).`
      );
      setSelectedDocIds(new Set());
      setTrashFilter("auto_flagged");
      onChanged();
      await Promise.all([refreshDocScan(), refreshTrashAndPreview("auto_flagged")]);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to move documents to .trash.");
    } finally {
      setDocMutating(false);
    }
  };

  const handleExemptSelectedDocs = async () => {
    const ids = Array.from(selectedDocIds);
    if (!ids.length || docMutating) return;
    setDocMutating(true);
    setErrorMsg(null);
    try {
      const res = await photosApi.batchUpdate({ photo_ids: ids, action: "exempt_cull" });
      setStatusMsg(`Kept & exempted ${res.affected} photo(s) from future clutter scans.`);
      setSelectedDocIds(new Set());
      onChanged();
      await refreshDocScan();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to exempt photos.");
    } finally {
      setDocMutating(false);
    }
  };

  const handleVerifyDocsLocal = async () => {
    const targetIds =
      selectedDocIds.size > 0
        ? Array.from(selectedDocIds)
        : visibleDocCandidates.filter((c) => c.needs_local_verify).map((c) => c.item.id);
    if (!targetIds.length || docVerifying) return;
    setDocVerifying(true);
    setErrorMsg(null);
    try {
      const res = await photosApi.verifyDocumentClutterLocal(targetIds);
      setStatusMsg(
        `Local Vision AI verified ${res.verified} photo(s) offline (0 cloud uploads)${
          res.errors.length ? ` · ${res.errors.length} warning(s)` : ""
        }.`
      );
      await refreshDocScan();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Local Vision verification failed.");
    } finally {
      setDocVerifying(false);
    }
  };

  const renderGroup = (grp: PhotoDuplicateGroup) => {
    const aiPick = aiPickByGroup[grp.group_id];
    const effectiveKeepId = aiPick?.winner_id ?? grp.recommended_keep_id;
    const isPicking = pickingGroupId === grp.group_id;

    return (
      <div key={grp.group_id} className="rounded-xl border border-slate-800 bg-[#0d1424] p-3.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs">
            <span
              className={`px-2 py-0.5 rounded-full border text-[10px] font-bold uppercase ${
                grp.match_type === "exact_sha256"
                  ? "bg-rose-500/15 border-rose-500/40 text-rose-200"
                  : "bg-amber-500/15 border-amber-500/40 text-amber-200"
              }`}
            >
              {grp.match_type === "exact_sha256" ? "Exact SHA-256 Match" : "Perceptual Burst Stack"}
            </span>
            <span className="text-slate-400">{grp.items.length} shots</span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {grp.match_type === "perceptual_burst" && grp.items.length >= 2 && (
              <button
                type="button"
                disabled={isPicking || pickingGroupId !== null}
                onClick={() => void handleAiPickGroup(grp)}
                className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border border-violet-500/45 bg-violet-500/15 hover:bg-violet-500/25 disabled:opacity-50 text-violet-200 text-xs font-bold"
              >
                {isPicking ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5" />
                )}
                {isPicking ? "Comparing shots..." : "AI Pick Best (Vision)"}
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleResolveGroup(grp)}
              className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              {aiPick ? "Keep AI Winner & Trash Rest" : "Keep Sharpest & Trash Rest"}
            </button>
          </div>
        </div>

        {aiPick && (
          <div className="rounded-lg border border-violet-500/35 bg-violet-500/10 px-3 py-2 text-[11px] text-violet-100 flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong className="text-violet-300">AI Vision Pick (#{aiPick.winner_id}):</strong> {aiPick.reason}
            </span>
            <span className="text-[10px] text-violet-300/80 font-mono">{aiPick.model}</span>
          </div>
        )}

        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
          {grp.items.map((it) => {
            const isKeeper = it.id === effectiveKeepId;
            const shotNote = aiPick?.notes?.[String(it.id)];
            return (
              <div
                key={it.id}
                onClick={() => onOpenLightbox(it.id)}
                className={`rounded-lg border overflow-hidden cursor-pointer bg-slate-950 ${
                  isKeeper ? "border-emerald-400 ring-1 ring-emerald-500/40" : "border-slate-800 opacity-85"
                }`}
              >
                <div className="aspect-square relative">
                  <img
                    src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                    alt={it.filename}
                    className="w-full h-full object-cover"
                  />
                  {isKeeper && (
                    <span className="absolute top-1.5 left-1.5 inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500 text-slate-950 text-[9.5px] font-black">
                      <Crown className="w-2.5 h-2.5" />
                      {aiPick ? "AI BEST" : "BEST"}
                    </span>
                  )}
                </div>
                <div className="p-1.5 text-[10px] space-y-0.5">
                  <div className="truncate font-semibold text-slate-200">{it.filename}</div>
                  <div className="text-slate-400 tabular-nums">
                    {it.width}×{it.height} · Sharp {Math.round(it.sharpness)}
                  </div>
                  {shotNote && (
                    <div className="text-[9.5px] text-violet-300 line-clamp-2">{shotNote}</div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  const blankCnt = autoTrashPreview?.counts_by_reason?.blank_dark ?? 0;
  const severeCnt = autoTrashPreview?.counts_by_reason?.severe_blur ?? 0;
  const aiBlurCnt = autoTrashPreview?.counts_by_reason?.ai_blur ?? 0;
  const matchedTotal = autoTrashPreview?.matched_count ?? 0;
  const burstsTotal = (dups?.exact_groups.length ?? 0) + (dups?.burst_groups.length ?? 0);
  const docsTotal = docScan?.candidates.length ?? 0;

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 pb-6 text-xs">
      <FolderTabShell
        accent="rose"
        ariaLabel="Darkroom Cleanup sections"
        activeTab={subTab}
        onTabChange={(id) => setSubTab(id as CleanupSubTab)}
        tabs={[
          {
            id: "bursts",
            label: "Bursts & Dupes",
            icon: <Layers className="w-3.5 h-3.5" />,
            badge:
              burstsTotal > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-amber-300 tabular-nums">
                  {burstsTotal}
                </span>
              ) : undefined,
          },
          {
            id: "blurry",
            label: "Blurry & Blank",
            icon: <Filter className="w-3.5 h-3.5" />,
            badge:
              matchedTotal > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-rose-300 tabular-nums">
                  {matchedTotal}
                </span>
              ) : undefined,
          },
          {
            id: "docs",
            label: "Receipts & Docs",
            icon: <FileText className="w-3.5 h-3.5" />,
            badge:
              docsTotal > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-cyan-300 tabular-nums">
                  {docsTotal}
                </span>
              ) : undefined,
          },
          {
            id: "trash",
            label: "Trash",
            icon: <Trash2 className="w-3.5 h-3.5" />,
            badge:
              trashedTotal > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-rose-300 tabular-nums">
                  {trashedTotal}
                </span>
              ) : undefined,
          },
        ]}
        rightSlot={
          <span className="text-[11px] text-slate-400 tabular-nums">
            Reclaimable stacks: <strong className="text-amber-300">{dups?.total_reclaimable_items ?? 0}</strong>
          </span>
        }
      />

      {statusMsg && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="px-3 py-2 rounded-lg bg-rose-500/15 border border-rose-500/40 text-rose-200">
          {errorMsg}
        </div>
      )}

      {/* Blurry & Blank Auto-Trash Panel */}
      {subTab === "blurry" && (
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="font-bold uppercase tracking-wider text-rose-300 flex items-center gap-1.5">
              <Filter className="w-4 h-4" />
              Blurry &amp; Blank Auto-Trash
            </div>
            <p className="text-slate-400">
              Flags solid black/white pocket frames, severe motion/focus blur (sharpness &lt; 25), and AI-detected blurry shots while protecting favorites, picks, 3+ star keepers, and restored photos.
            </p>
          </div>
          <button
            type="button"
            disabled={autoTrashing || matchedTotal === 0}
            onClick={() => void handleAutoTrashSweep()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-45 disabled:hover:bg-rose-500 text-slate-950 font-bold shrink-0"
          >
            {autoTrashing ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Trash2 className="w-3.5 h-3.5" />
            )}
            {autoTrashing
              ? "Moving to Trash..."
              : `Auto-Trash ${matchedTotal} Blurry & Blank`}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="px-2.5 py-1 rounded-full border border-rose-500/40 bg-rose-500/10 text-rose-200 font-semibold tabular-nums">
            Blank / Pocket: {blankCnt}
          </span>
          <span className="px-2.5 py-1 rounded-full border border-amber-500/40 bg-amber-500/10 text-amber-200 font-semibold tabular-nums">
            Severe Blur (&lt;25): {severeCnt}
          </span>
          {includeAiBlur && (
            <span className="px-2.5 py-1 rounded-full border border-violet-500/40 bg-violet-500/10 text-violet-200 font-semibold tabular-nums">
              AI Blurry: {aiBlurCnt}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-5 pt-1 border-t border-slate-800/80 text-[11px] text-slate-300">
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeAiBlur}
              onChange={(e) => setIncludeAiBlur(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 accent-violet-500"
            />
            <span>Include AI Vision blurry shots</span>
          </label>
          <label className="inline-flex items-center gap-2 cursor-pointer select-none">
            <input
              type="checkbox"
              disabled={savingScanToggle}
              checked={autoTrashOnScan}
              onChange={(e) => void handleToggleScanAutoTrash(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 accent-rose-500"
            />
            <span>Auto-trash blank &amp; blurry on vault scan (new photos only)</span>
          </label>
        </div>
      </section>
      )}

      {/* Receipts, Bank Statements & Paper Docs Cleaner (100% Local & Private) */}
      {subTab === "docs" && (
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="font-bold uppercase tracking-wider text-cyan-300 flex flex-wrap items-center gap-2">
              <FileText className="w-4 h-4" />
              <span>Receipts, Bank Statements &amp; Paper Docs</span>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[10px] font-bold normal-case">
                <ShieldCheck className="w-3 h-3" />
                100% Local &amp; Private
              </span>
            </div>
            <p className="text-slate-400">
              Detects receipts, bank/tax statements, screenshots, and scanned pages offline using local AI tags, OCR, filenames, and white-paper visual layout checks. Never uploaded to cloud APIs.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={docScanning}
              onClick={() => void refreshDocScan()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
            >
              {docScanning ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400" />
              ) : (
                <Filter className="w-3.5 h-3.5 text-cyan-400" />
              )}
              Rescan ({docScan?.total_scanned ?? 0})
            </button>
          </div>
        </div>

        {/* Category Filter Pills + Visual Detector Toggle */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {([
              { id: "all", label: `All (${docScan?.candidates.length ?? 0})`, cls: "border-cyan-400 bg-cyan-500/20 text-cyan-100" },
              { id: "receipt", label: `Receipts & Invoices (${docScan?.counts_by_category?.receipt ?? 0})`, cls: "border-amber-400 bg-amber-500/20 text-amber-100" },
              { id: "financial_statement", label: `Bank & Financial Statements (${docScan?.counts_by_category?.financial_statement ?? 0})`, cls: "border-rose-400 bg-rose-500/20 text-rose-100" },
              { id: "paper_doc_screenshot", label: `Paper Docs & Screenshots (${docScan?.counts_by_category?.paper_doc_screenshot ?? 0})`, cls: "border-sky-400 bg-sky-500/20 text-sky-100" },
            ] as const).map((pill) => (
              <button
                key={pill.id}
                type="button"
                onClick={() => setDocCategoryFilter(pill.id)}
                className={`px-2.5 py-1 rounded-full border font-semibold transition ${
                  docCategoryFilter === pill.id
                    ? pill.cls
                    : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
                }`}
              >
                {pill.label}
              </button>
            ))}
          </div>

          <label className="inline-flex items-center gap-2 cursor-pointer select-none text-[11px] text-slate-300">
            <input
              type="checkbox"
              checked={docIncludeVisual}
              onChange={(e) => {
                const next = e.target.checked;
                setDocIncludeVisual(next);
                void refreshDocScan(next);
              }}
              className="rounded border-slate-600 bg-slate-900 accent-cyan-400"
            />
            <span>Scan un-analyzed thumbnails for paper pages</span>
          </label>
        </div>

        {/* Review Selection Actions */}
        {visibleDocCandidates.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  if (selectedDocIds.size === visibleDocCandidates.length) {
                    setSelectedDocIds(new Set());
                  } else {
                    setSelectedDocIds(new Set(visibleDocCandidates.map((c) => c.item.id)));
                  }
                }}
                className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 font-semibold"
              >
                {selectedDocIds.size === visibleDocCandidates.length
                  ? "Deselect All"
                  : `Select All (${visibleDocCandidates.length})`}
              </button>
              <span className="text-slate-400">{selectedDocIds.size} selected</span>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {(visibleDocCandidates.some((c) => c.needs_local_verify) || selectedDocIds.size > 0) && (
                <button
                  type="button"
                  disabled={docVerifying}
                  onClick={() => void handleVerifyDocsLocal()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-violet-200 font-semibold disabled:opacity-50"
                  title="Classify ambiguous pages strictly with Local Vision LLM (never sends to cloud)"
                >
                  {docVerifying ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Sparkles className="w-3.5 h-3.5" />
                  )}
                  {docVerifying ? "Verifying Offline..." : "Verify (Local AI)"}
                </button>
              )}

              <button
                type="button"
                disabled={docMutating || selectedDocIds.size === 0}
                onClick={() => void handleExemptSelectedDocs()}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-emerald-500/15 border border-slate-700 hover:border-emerald-500/40 text-emerald-200 font-semibold disabled:opacity-40"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Keep &amp; Exempt ({selectedDocIds.size})
              </button>

              <button
                type="button"
                disabled={docMutating || selectedDocIds.size === 0}
                onClick={() => void handleTrashSelectedDocs()}
                className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold disabled:opacity-40"
              >
                <Trash2 className="w-3.5 h-3.5" />
                Move Selected to .trash ({selectedDocIds.size})
              </button>
            </div>
          </div>
        )}

        {/* Candidate Review Grid */}
        {visibleDocCandidates.length === 0 ? (
          <div className="rounded-lg bg-slate-950/60 border border-slate-800/80 p-4 text-center text-slate-400">
            No receipts, bank statements, or paper document clutter detected right now.
            {(docScan?.unanalyzed_photo_count ?? 0) > 0 && (
              <span className="block text-[11px] text-slate-500 mt-1">
                {docScan!.unanalyzed_photo_count.toLocaleString()} photo(s) have not run Local AI Vision caption/OCR yet—running Local Vision in Darkroom increases receipt &amp; statement recall.
              </span>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-2.5">
            {visibleDocCandidates.map((cand: DocumentClutterCandidate) => {
              const it = cand.item;
              const isSel = selectedDocIds.has(it.id);
              const meta = REASON_LABELS[cand.category] ?? REASON_LABELS.paper_doc_screenshot;
              return (
                <div
                  key={it.id}
                  className={`rounded-xl border overflow-hidden flex flex-col justify-between bg-slate-950/80 transition ${
                    isSel ? "border-cyan-400 ring-1 ring-cyan-400/40" : "border-slate-800 hover:border-slate-700"
                  }`}
                >
                  <div className="aspect-square relative bg-slate-900">
                    <button
                      type="button"
                      onClick={() => onOpenLightbox(it.id)}
                      className="w-full h-full block"
                      title={`Inspect ${it.filename}`}
                    >
                      <img
                        src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                        alt={it.filename}
                        loading="lazy"
                        className="w-full h-full object-cover"
                        onError={(e) => {
                          e.currentTarget.style.display = "none";
                        }}
                      />
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleDocSelected(it.id)}
                      className="absolute top-1.5 left-1.5 p-1 rounded bg-slate-950/85 border border-slate-700 text-slate-200 hover:text-cyan-300"
                    >
                      {isSel ? (
                        <CheckSquare className="w-3.5 h-3.5 text-cyan-400" />
                      ) : (
                        <Square className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <span
                      className={`absolute bottom-1.5 left-1.5 right-1.5 truncate px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${meta.badgeCls}`}
                    >
                      {meta.label} · {Math.round(cand.confidence * 100)}%
                    </span>
                  </div>
                  <div className="p-2 space-y-0.5 text-[10px]">
                    <div className="truncate font-semibold text-slate-200">{it.filename}</div>
                    <div className="text-slate-400 line-clamp-2">{cand.reason}</div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
      )}

      {subTab === "bursts" && (
      <div className="space-y-4">
      <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
            <Sparkles className="w-4 h-4" />
            Duplicate &amp; Perceptual Burst Auditor
          </div>
          <p className="text-slate-400 mt-0.5">
            Groups identical SHA-256 files and visually similar bursts (64-bit dHash), ranking the sharpest high-resolution keeper.
          </p>
        </div>
        <div className="text-right">
          <div className="text-lg font-black text-amber-300 tabular-nums">
            {dups?.total_reclaimable_items ?? 0}
          </div>
          <div className="text-[10.5px] text-slate-400">Reclaimable shots</div>
        </div>
      </div>

      {loading ? (
        <div className="p-6 text-center text-slate-400">Scanning hashes &amp; perceptual stacks...</div>
      ) : (
        <>
          {dups && dups.exact_groups.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold uppercase tracking-wider text-slate-400">
                  Exact SHA-256 Duplicates ({dups.exact_groups.length})
                </div>
                <button
                  type="button"
                  disabled={batchResolving}
                  onClick={() => void handleResolveAllExactDuplicates()}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-bold text-[11px] disabled:opacity-50"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Resolve All Exact ({dups.exact_groups.length})
                </button>
              </div>
              {dups.exact_groups.map(renderGroup)}
            </div>
          )}

          {dups && dups.burst_groups.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold uppercase tracking-wider text-slate-400">
                  Similar / Burst Stacks ({dups.burst_groups.length})
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {batchAiPicking ? (
                    <>
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-violet-500/15 border border-violet-500/40 text-violet-200 text-[11px] font-semibold tabular-nums">
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        Picking {batchAiProgress?.done ?? 0} / {batchAiProgress?.total ?? 0}...
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          batchAiStopRef.current = true;
                        }}
                        className="px-2.5 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 text-[11px] font-semibold"
                      >
                        Stop
                      </button>
                    </>
                  ) : (
                    unpickedBursts.length > 0 && (
                      <button
                        type="button"
                        onClick={() => void handleAiPickAllBursts()}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/45 text-violet-100 text-[11px] font-bold"
                        title="Sequentially run AI Pick Best across every unpicked burst stack in this queue"
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        AI Pick Best for All ({unpickedBursts.length})
                      </button>
                    )
                  )}

                  {pickedBursts.length > 0 && (
                    <button
                      type="button"
                      disabled={batchResolving || batchAiPicking}
                      onClick={() => void handleResolveAllPickedBursts()}
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-[11px] font-bold disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Resolve All AI-Picked ({pickedBursts.length})
                    </button>
                  )}
                </div>
              </div>
              {dups.burst_groups.map(renderGroup)}
            </div>
          )}

          {dups && dups.exact_groups.length === 0 && dups.burst_groups.length === 0 && (
            <div className="rounded-xl border border-slate-800 bg-[#0d1424] p-6 text-center text-slate-400">
              No duplicate or burst clusters detected in your archive right now.
            </div>
          )}
        </>
      )}
      </div>
      )}

      {/* .trash Recovery Bin */}
      {subTab === "trash" && (
      <section className="rounded-xl border border-slate-800 bg-[#0d1424] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <div className="font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
              <Trash2 className="w-4 h-4 text-rose-400" />
              Soft Trash (.credenza/.trash · {trashedTotal})
            </div>
            <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
              {(
                [
                  { id: "all", label: "All" },
                  { id: "photo", label: "Photos" },
                  { id: "video", label: "Videos" },
                  { id: "auto_flagged", label: "Auto-Flagged" },
                ] as { id: TrashFilter; label: string }[]
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => void handleTrashFilterChange(tab.id)}
                  className={`px-2.5 py-1 rounded-md font-semibold transition-colors ${
                    trashFilter === tab.id
                      ? "bg-slate-800 text-slate-100"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          {trashedTotal > 0 && (
            <div className="flex items-center gap-2">
              {confirmEmptyTrash ? (
                <>
                  <button
                    type="button"
                    onClick={() => void handleEmptyTrash()}
                    className="px-3 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold"
                  >
                    Confirm Empty All ({trashedTotal})
                  </button>
                  <button
                    type="button"
                    onClick={() => setConfirmEmptyTrash(false)}
                    className="px-2.5 py-1 rounded-lg border border-slate-700 bg-slate-900 text-slate-300 hover:text-white"
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  onClick={() => setConfirmEmptyTrash(true)}
                  className="px-3 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold hover:bg-rose-500/25"
                >
                  Empty Trash Permanently
                </button>
              )}
            </div>
          )}
        </div>

        {trashedItems.length === 0 ? (
          <div className="text-slate-500">
            {trashFilter === "all"
              ? "Trash bin is empty."
              : "No trashed items match this filter."}
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
              {trashedItems.map((it) => {
                const reasonMeta = it.trash_reason ? REASON_LABELS[it.trash_reason] : undefined;
                return (
                  <div
                    key={it.id}
                    className="rounded-lg border border-slate-800 bg-slate-950 overflow-hidden"
                  >
                    <div
                      onClick={() => onOpenLightbox(it.id)}
                      title="Click to inspect full image in Lightbox"
                      className="aspect-square bg-slate-900 relative cursor-pointer group"
                    >
                      <img
                        src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                        alt={it.filename}
                        className="w-full h-full object-cover opacity-80 group-hover:opacity-100 transition-opacity"
                      />
                      {reasonMeta && (
                        <span
                          className={`absolute top-1.5 left-1.5 px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${reasonMeta.badgeCls}`}
                        >
                          {reasonMeta.label}
                        </span>
                      )}
                      <span className="absolute bottom-1.5 right-1.5 px-1.5 py-0.5 rounded bg-slate-950/80 text-slate-300 text-[9.5px] tabular-nums">
                        Sharp {Math.round(it.sharpness)}
                      </span>
                    </div>
                    <div className="p-1.5 space-y-1">
                      <button
                        type="button"
                        onClick={() => onOpenLightbox(it.id)}
                        className="w-full text-left truncate text-[10px] text-slate-300 hover:text-white"
                      >
                        {it.filename}
                      </button>
                      <div className="flex items-center justify-between gap-1">
                        <button
                          type="button"
                          onClick={() => void handleRestore(it.id)}
                          title="Restore to vault (exempts from future auto-trash)"
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-emerald-500/20 text-emerald-300 text-[10px] font-semibold"
                        >
                          <RotateCcw className="w-2.5 h-2.5" />
                          Restore
                        </button>
                        <button
                          type="button"
                          onClick={() => void handlePermanentDeleteOne(it.id)}
                          title="Delete permanently from disk"
                          className="inline-flex items-center justify-center p-1 rounded bg-slate-800 hover:bg-rose-500/25 text-rose-300"
                        >
                          <Trash2 className="w-2.5 h-2.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {trashedHasMore && (
              <div className="flex justify-center pt-2">
                <button
                  type="button"
                  disabled={loadingMoreTrash}
                  onClick={() => void handleLoadMoreTrash()}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 text-slate-200 font-semibold disabled:opacity-50"
                >
                  {loadingMoreTrash && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  Show more ({trashedItems.length} of {trashedTotal})
                </button>
              </div>
            )}
          </>
        )}
      </section>
      )}
    </div>
  );
};
