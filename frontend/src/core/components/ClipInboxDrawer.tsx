import React, { useCallback, useEffect, useState } from "react";
import {
  Archive,
  Bookmark,
  Check,
  Copy,
  ExternalLink,
  Link2,
  Loader2,
  Plus,
  Search,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { coreApi } from "../api";
import { OPTIONAL_APP_PLUGINS } from "../plugins";
import { APP_REGISTRY } from "../registry";
import type { ClipItem } from "../types";

const FILTER_TABS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "all", label: "All" },
  { id: "chef", label: "Chef" },
  { id: "stocks", label: "Alpha" },
  { id: "sitroom", label: "Briefcase" },
  { id: "watchroom", label: "Tube" },
  { id: "reel", label: "Reel" },
  ...OPTIONAL_APP_PLUGINS.map((p) => ({ id: p.id, label: p.manifest.name })),
  { id: "metis", label: "Notes" },
  { id: "archived", label: "Archived" },
];

const APP_BADGE_LABELS: Record<string, string> = {
  chef: "Chef",
  stocks: "Alpha",
  sitroom: "Briefcase",
  watchroom: "Tube",
  reel: "Reel",
  sidequest: "Sidequest",
  trips: "Wayfinder",
  metis: "Metis",
};

function getAppBadgeLabel(id: string): string {
  return APP_BADGE_LABELS[id] ?? APP_REGISTRY.find((a) => a.id === id)?.name ?? id;
}

interface ClipInboxDrawerProps {
  open: boolean;
  initialUrl?: string;
  onClose: () => void;
  onClearInitialUrl?: () => void;
  onNavigateHash: (hash: string) => void;
}

const ClipThumbnail: React.FC<{ src: string; alt: string }> = ({ src, alt }) => {
  const [failed, setFailed] = useState(false);
  if (!src || failed) return null;
  return (
    <img
      src={src}
      alt={alt}
      loading="lazy"
      onError={() => setFailed(true)}
      className="w-16 h-16 rounded-lg object-cover border border-slate-700/80 shrink-0 bg-slate-900"
    />
  );
};

export const ClipInboxDrawer: React.FC<ClipInboxDrawerProps> = ({
  open,
  initialUrl = "",
  onClose,
  onClearInitialUrl,
  onNavigateHash,
}) => {
  const [clips, setClips] = useState<ClipItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [activeTab, setActiveTab] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [inputVal, setInputVal] = useState("");
  const [noteVal, setNoteVal] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [showBookmarklet, setShowBookmarklet] = useState(false);
  const [copiedBookmarklet, setCopiedBookmarklet] = useState(false);

  const loadClips = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const isArchived = activeTab === "archived";
      const res = await coreApi.listClips({
        q: search.trim(),
        app: isArchived ? undefined : activeTab,
        archived: isArchived,
        limit: 80,
      });
      setClips(res.clips || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load clips.");
    } finally {
      setLoading(false);
    }
  }, [activeTab, search]);

  useEffect(() => {
    if (!open) return;
    void loadClips();
  }, [open, loadClips]);

  useEffect(() => {
    if (open && initialUrl) {
      setInputVal(initialUrl);
      onClearInitialUrl?.();
    }
  }, [open, initialUrl, onClearInitialUrl]);

  if (!open) return null;

  const bookmarkletCode = `javascript:void(window.open('${window.location.origin}/#/?clip='+encodeURIComponent(location.href),'_blank'))`;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const raw = inputVal.trim();
    const extraNote = noteVal.trim();
    if (!raw && !extraNote) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const isUrl = /^https?:\/\//i.test(raw);
      const created = await coreApi.createClip({
        url: isUrl ? raw : "",
        note: isUrl ? extraNote : [raw, extraNote].filter(Boolean).join("\n"),
      });
      setInputVal("");
      setNoteVal("");
      setNotice(`Clipped "${created.title}" → suggested ${getAppBadgeLabel(created.suggested_app)}.`);
      if (activeTab === "archived") setActiveTab("all");
      await loadClips();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save clip.");
    } finally {
      setSaving(false);
    }
  };

  const handleRoute = async (clip: ClipItem, targetApp: string) => {
    setError(null);
    try {
      const res = await coreApi.routeClip(clip.id, targetApp);
      setNotice(res.message);
      if (targetApp === "chef" && res.prefill_url) {
        try {
          sessionStorage.setItem("credenza_chef_import_url", res.prefill_url);
        } catch {
          // ignore storage errors
        }
      }
      await loadClips();
      if (res.navigate_hash && targetApp !== "metis") {
        onClose();
        onNavigateHash(res.navigate_hash);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to route clip.");
    }
  };

  const handleArchive = async (clip: ClipItem) => {
    try {
      await coreApi.updateClip(clip.id, { archived: !clip.archived });
      await loadClips();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update clip.");
    }
  };

  const handleDelete = async (clip: ClipItem) => {
    try {
      await coreApi.deleteClip(clip.id);
      await loadClips();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete clip.");
    }
  };

  const copyBookmarklet = async () => {
    try {
      await navigator.clipboard.writeText(bookmarkletCode);
      setCopiedBookmarklet(true);
      window.setTimeout(() => setCopiedBookmarklet(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="fixed inset-0 z-[65] flex justify-end">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative z-10 w-full max-w-lg h-full bg-[#0b1120] border-l border-slate-800 flex flex-col shadow-2xl">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <Bookmark className="w-4 h-4 text-amber-400 shrink-0" />
            <h2 className="text-sm font-bold text-slate-100 truncate">Clip Stash</h2>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              onClick={() => setShowBookmarklet((v) => !v)}
              className="px-2 py-1 rounded-md text-[11px] font-medium border border-slate-700 bg-slate-900 text-slate-300 hover:text-amber-200 hover:border-amber-500/40 flex items-center gap-1 transition"
            >
              <Link2 className="w-3 h-3" />
              Bookmarklet
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800"
              aria-label="Close Clip Stash"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {showBookmarklet && (
          <div className="px-4 py-3 border-b border-slate-800 bg-slate-950/70 space-y-2 text-[11px] text-slate-300 shrink-0">
            <p className="text-slate-400">
              Drag this link to your browser bookmarks bar (or send <span className="font-mono text-amber-300">/clip &lt;url&gt;</span> in Telegram):
            </p>
            <div className="flex items-center gap-2 flex-wrap">
              <a
                href={bookmarkletCode}
                onClick={(e) => e.preventDefault()}
                className="px-2.5 py-1 rounded-md bg-amber-500/20 border border-amber-500/40 text-amber-200 font-semibold"
              >
                + Clip to Credenza
              </a>
              <button
                type="button"
                onClick={() => void copyBookmarklet()}
                className="px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 flex items-center gap-1"
              >
                {copiedBookmarklet ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                {copiedBookmarklet ? "Copied" : "Copy JS"}
              </button>
            </div>
          </div>
        )}

        {/* Quick add form */}
        <form onSubmit={handleCreate} className="p-3.5 border-b border-slate-800 space-y-2 shrink-0">
          <div className="flex gap-2">
            <input
              type="text"
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              placeholder="Paste any URL or quick note…"
              className="flex-1 min-w-0 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-500/60"
            />
            <button
              type="submit"
              disabled={saving || (!inputVal.trim() && !noteVal.trim())}
              className="px-3 py-2 rounded-lg bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-slate-950 text-xs font-bold flex items-center gap-1 shrink-0 transition"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
              Clip
            </button>
          </div>
          <input
            type="text"
            value={noteVal}
            onChange={(e) => setNoteVal(e.target.value)}
            placeholder="Optional note or tag context…"
            className="w-full px-3 py-1.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-slate-600"
          />
          {notice && <div className="text-[11px] text-emerald-300">{notice}</div>}
          {error && <div className="text-[11px] text-rose-300">{error}</div>}
        </form>

        {/* Tabs & Search */}
        <div className="px-3.5 pt-2.5 pb-2 border-b border-slate-800 space-y-2 shrink-0">
          <div className="flex gap-1 overflow-x-auto pb-0.5">
            {FILTER_TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold whitespace-nowrap transition ${
                  activeTab === t.id
                    ? "bg-amber-500/20 border border-amber-500/40 text-amber-200"
                    : "border border-transparent text-slate-400 hover:text-slate-200 hover:bg-slate-800/70"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter clips…"
              className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-[11px] text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-slate-600"
            />
          </div>
        </div>

        {/* List */}
        <div className="flex-1 overflow-y-auto p-3.5 space-y-2.5">
          {loading ? (
            <div className="py-12 text-center text-xs text-slate-500">
              <Loader2 className="w-4 h-4 animate-spin inline mr-1.5" />
              Loading clips…
            </div>
          ) : clips.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-500">
              No clips here yet. Paste a URL or note above to stash it locally.
            </div>
          ) : (
            clips.map((clip) => (
              <div
                key={clip.id}
                className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 space-y-2"
              >
                <div className="flex gap-3">
                  <ClipThumbnail src={clip.image_url} alt={clip.title} />
                  <div className="flex-1 min-w-0 space-y-1">
                    <div className="flex items-start justify-between gap-2">
                      <div className="text-xs font-semibold text-slate-100 line-clamp-2">
                        {clip.title}
                      </div>
                      <span className="shrink-0 px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] font-semibold text-amber-200">
                        {getAppBadgeLabel(clip.suggested_app)}
                      </span>
                    </div>
                    {clip.domain && (
                      <a
                        href={clip.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[10.5px] text-cyan-400 hover:underline truncate max-w-full"
                      >
                        <ExternalLink className="w-2.5 h-2.5 shrink-0" />
                        {clip.domain}
                      </a>
                    )}
                    {clip.excerpt && (
                      <p className="text-[11px] text-slate-400 line-clamp-2">{clip.excerpt}</p>
                    )}
                    {clip.note && (
                      <p className="text-[11px] text-slate-300 bg-slate-950/60 border border-slate-800 rounded px-2 py-1">
                        {clip.note}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1 border-t border-slate-800/80">
                  <div className="flex flex-wrap items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void handleRoute(clip, clip.suggested_app)}
                      className="px-2 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-200 text-[10.5px] font-semibold flex items-center gap-1 transition"
                    >
                      <Send className="w-2.5 h-2.5" />
                      Send to {getAppBadgeLabel(clip.suggested_app)}
                    </button>
                    {clip.suggested_app !== "metis" && (
                      <button
                        type="button"
                        onClick={() => void handleRoute(clip, "metis")}
                        className="px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10.5px] transition"
                      >
                        Save to Metis
                      </button>
                    )}
                    {clip.routed_to && (
                      <span className="text-[10px] text-emerald-400 px-1">
                        Sent → {getAppBadgeLabel(clip.routed_to)}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void handleArchive(clip)}
                      title={clip.archived ? "Restore clip" : "Archive clip"}
                      className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800"
                    >
                      <Archive className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(clip)}
                      title="Delete clip"
                      className="p-1 rounded text-slate-400 hover:text-rose-300 hover:bg-slate-800"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
};
