import React, { useEffect, useRef, useState } from "react";
import { Check, FolderPlus, Loader2, Pin, Plus } from "lucide-react";
import { sitroomApi } from "../api";
import type { CaseSummary } from "../types";

export interface PinToCasePayload {
  item_type: string;
  title: string;
  subtitle?: string;
  url?: string;
  source?: string;
  theater?: string;
  severity?: string;
  occurred_at?: string;
  metadata?: Record<string, unknown>;
}

interface Props {
  item: PinToCasePayload;
  compact?: boolean;
  label?: string;
  className?: string;
}

const CASES_CACHE_TTL_MS = 15_000;
let _casesCache: { ts: number; data: CaseSummary[] } | null = null;
let _casesInflight: Promise<CaseSummary[]> | null = null;

export function invalidateCasesCache(): void {
  _casesCache = null;
  window.dispatchEvent(new CustomEvent("sitroom:cases-changed"));
}

function loadCasesCached(force = false): Promise<CaseSummary[]> {
  if (!force && _casesCache && Date.now() - _casesCache.ts < CASES_CACHE_TTL_MS) {
    return Promise.resolve(_casesCache.data);
  }
  if (_casesInflight) return _casesInflight;
  _casesInflight = sitroomApi
    .listCases()
    .then((data) => {
      _casesCache = { ts: Date.now(), data };
      return data;
    })
    .finally(() => {
      _casesInflight = null;
    });
  return _casesInflight;
}

export const PinToCaseButton: React.FC<Props> = ({
  item,
  compact = false,
  label = "Pin",
  className = "",
}) => {
  const [open, setOpen] = useState(false);
  const [cases, setCases] = useState<CaseSummary[]>(_casesCache?.data ?? []);
  const [loading, setLoading] = useState(false);
  const [pinningId, setPinningId] = useState<number | null>(null);
  const [pinnedLabel, setPinnedLabel] = useState<string | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onChanged = () => {
      if (open) {
        void loadCasesCached(true).then(setCases).catch(() => {});
      }
    };
    window.addEventListener("sitroom:cases-changed", onChanged);
    return () => window.removeEventListener("sitroom:cases-changed", onChanged);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setErr(null);
    loadCasesCached()
      .then((list) => setCases(list.filter((c) => c.status !== "closed")))
      .catch(() => setErr("Could not load cases"))
      .finally(() => setLoading(false));

    const onDocDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const handlePinToExisting = async (c: CaseSummary) => {
    setPinningId(c.id);
    setErr(null);
    try {
      await sitroomApi.addCaseItem(c.id, item);
      invalidateCasesCache();
      setPinnedLabel(c.title);
      setOpen(false);
      window.setTimeout(() => setPinnedLabel(null), 2200);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to pin item");
    } finally {
      setPinningId(null);
    }
  };

  const handleCreateAndPin = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = newTitle.trim();
    if (!clean) return;
    setCreating(true);
    setErr(null);
    try {
      const created = await sitroomApi.createCase({
        title: clean,
        theater: item.theater || "global",
      });
      await sitroomApi.addCaseItem(created.id, item);
      invalidateCasesCache();
      setNewTitle("");
      setPinnedLabel(created.title);
      setOpen(false);
      window.setTimeout(() => setPinnedLabel(null), 2200);
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Failed to create case");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className={`relative inline-block ${className}`} ref={wrapRef} onClick={(e) => e.stopPropagation()}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="Pin to Investigation Dossier (Case)"
        aria-expanded={open}
        className={`inline-flex items-center gap-1 rounded-lg border transition ${
          compact ? "px-1.5 py-0.5 text-[10px]" : "px-2 py-1.5 text-xs"
        } ${
          pinnedLabel
            ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200 font-semibold"
            : open
            ? "bg-rose-500/20 border-rose-500/45 text-rose-200"
            : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300 hover:text-rose-200"
        }`}
      >
        {pinnedLabel ? <Check className={compact ? "w-2.5 h-2.5" : "w-3.5 h-3.5"} /> : <Pin className={compact ? "w-2.5 h-2.5" : "w-3.5 h-3.5"} />}
        <span>{pinnedLabel ? "Pinned" : label}</span>
      </button>

      {open && (
        <div className="absolute right-0 mt-1.5 w-64 z-50 rounded-xl border border-slate-700 bg-[#0b1220] shadow-2xl p-2 space-y-2 text-xs">
          <div className="px-1 flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-400">
            <span className="inline-flex items-center gap-1">
              <FolderPlus className="w-3 h-3 text-rose-400" /> Pin to Dossier
            </span>
          </div>

          {err && (
            <div className="px-2 py-1 rounded bg-rose-500/15 border border-rose-500/35 text-[11px] text-rose-200">
              {err}
            </div>
          )}

          {loading ? (
            <div className="py-2 text-center text-[11px] text-slate-500 inline-flex items-center justify-center gap-1.5 w-full">
              <Loader2 className="w-3 h-3 animate-spin" /> Loading cases...
            </div>
          ) : cases.length === 0 ? (
            <div className="px-1 text-[11px] text-slate-500">
              No active cases yet — create one below.
            </div>
          ) : (
            <div className="max-h-40 overflow-y-auto space-y-0.5">
              {cases.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  disabled={pinningId === c.id}
                  onClick={() => void handlePinToExisting(c)}
                  className="w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-lg text-left text-slate-200 hover:bg-slate-800/80 transition disabled:opacity-50"
                >
                  <span className="truncate font-medium">{c.title}</span>
                  <span className="text-[10px] text-slate-500 tabular-nums shrink-0">
                    {pinningId === c.id ? "..." : c.item_count}
                  </span>
                </button>
              ))}
            </div>
          )}

          <form onSubmit={handleCreateAndPin} className="pt-1.5 border-t border-slate-800 flex items-center gap-1">
            <input
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="New case name..."
              className="flex-1 min-w-0 px-2 py-1 rounded-lg bg-slate-950 border border-slate-700 text-[11px] text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-rose-500"
            />
            <button
              type="submit"
              disabled={creating || !newTitle.trim()}
              className="inline-flex items-center gap-0.5 px-2 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-45 text-slate-950 font-bold text-[11px] shrink-0"
            >
              {creating ? <Loader2 className="w-3 h-3 animate-spin" /> : <Plus className="w-3 h-3" />}
              Add
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
