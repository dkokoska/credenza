import React, { useEffect, useState } from "react";
import { CheckCircle2, Crown, RotateCcw, Sparkles, Trash2 } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoDuplicateGroup, PhotoDuplicatesResponse, PhotoItem } from "../types";

interface Props {
  onOpenLightbox: (id: number) => void;
  onChanged: () => void;
}

export const PhotoCullDuplicatesView: React.FC<Props> = ({ onOpenLightbox, onChanged }) => {
  const [dups, setDups] = useState<PhotoDuplicatesResponse | null>(null);
  const [trashedItems, setTrashedItems] = useState<PhotoItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const [dRes, tRes] = await Promise.all([
        photosApi.getDuplicates(),
        photosApi.listItems({ trashed: true, limit: 120 }),
      ]);
      setDups(dRes);
      setTrashedItems(tRes.items);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const handleResolveGroup = async (grp: PhotoDuplicateGroup) => {
    const keepId = grp.recommended_keep_id;
    const removeIds = grp.items.filter((i) => i.id !== keepId).map((i) => i.id);
    if (removeIds.length === 0) return;
    await photosApi.resolveDuplicate({ keep_id: keepId, remove_ids: removeIds, mode: "trash" });
    setStatusMsg(`Kept best shot (#${keepId}) and moved ${removeIds.length} duplicate(s) to .trash.`);
    onChanged();
    await loadData();
  };

  const handleRestore = async (id: number) => {
    await photosApi.batchUpdate({ photo_ids: [id], action: "restore" });
    onChanged();
    await loadData();
  };

  const handleEmptyTrash = async () => {
    const res = await photosApi.emptyTrash();
    setStatusMsg(`Permanently deleted ${res.deleted} item(s) from .trash.`);
    onChanged();
    await loadData();
  };

  const renderGroup = (grp: PhotoDuplicateGroup) => (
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
        <button
          type="button"
          onClick={() => void handleResolveGroup(grp)}
          className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
        >
          <CheckCircle2 className="w-3.5 h-3.5" />
          Keep Sharpest &amp; Trash Rest
        </button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
        {grp.items.map((it) => {
          const isKeeper = it.id === grp.recommended_keep_id;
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
                    BEST
                  </span>
                )}
              </div>
              <div className="p-1.5 text-[10px] space-y-0.5">
                <div className="truncate font-semibold text-slate-200">{it.filename}</div>
                <div className="text-slate-400 tabular-nums">
                  {it.width}×{it.height} · Sharp {Math.round(it.sharpness)}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-1 text-xs">
      {statusMsg && (
        <div className="px-3 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-emerald-200">
          {statusMsg}
        </div>
      )}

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
        <div className="flex items-center justify-between">
          <div className="font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
            <Trash2 className="w-4 h-4 text-rose-400" />
            Soft Trash (.credenza/.trash · {trashedItems.length})
          </div>
          {trashedItems.length > 0 && (
            <button
              type="button"
              onClick={() => void handleEmptyTrash()}
              className="px-3 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold hover:bg-rose-500/25"
            >
              Empty Trash Permanently
            </button>
          )}
        </div>

        {trashedItems.length === 0 ? (
          <div className="text-slate-500">Trash bin is empty.</div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-2">
            {trashedItems.map((it) => (
              <div key={it.id} className="rounded-lg border border-slate-800 bg-slate-950 overflow-hidden">
                <div className="aspect-square bg-slate-900">
                  <img
                    src={photoThumbUrl(it.id, "sm", it.thumb_version)}
                    alt={it.filename}
                    className="w-full h-full object-cover opacity-70"
                  />
                </div>
                <div className="p-1.5 flex items-center justify-between gap-1">
                  <span className="truncate text-[10px] text-slate-300">{it.filename}</span>
                  <button
                    type="button"
                    onClick={() => void handleRestore(it.id)}
                    title="Restore to vault"
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-emerald-500/20 text-emerald-300 text-[10px] font-semibold shrink-0"
                  >
                    <RotateCcw className="w-2.5 h-2.5" />
                    Restore
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
