import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Crown, Filter, Loader2, RotateCcw, Sparkles, Trash2 } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type {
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
};

interface Props {
  onOpenLightbox: (id: number) => void;
  onChanged: () => void;
  refreshToken?: number;
}

export const PhotoCullDuplicatesView: React.FC<Props> = ({
  onOpenLightbox,
  onChanged,
  refreshToken = 0,
}) => {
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

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [dRes] = await Promise.all([
        photosApi.getDuplicates(),
        refreshTrashAndPreview(),
      ]);
      setDups(dRes);
    } finally {
      setLoading(false);
    }
  }, [refreshTrashAndPreview]);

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

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 text-xs">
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
              <div className="font-bold uppercase tracking-wider text-slate-400">
                Exact SHA-256 Duplicates ({dups.exact_groups.length})
              </div>
              {dups.exact_groups.map(renderGroup)}
            </div>
          )}

          {dups && dups.burst_groups.length > 0 && (
            <div className="space-y-2">
              <div className="font-bold uppercase tracking-wider text-slate-400">
                Similar / Burst Stacks ({dups.burst_groups.length})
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

      {/* .trash Recovery Bin */}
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
    </div>
  );
};
