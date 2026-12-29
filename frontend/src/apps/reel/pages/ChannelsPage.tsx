import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, FolderPlus, Plus, RefreshCw, Search, Sparkles, Trash2, Upload, X } from "lucide-react";
import { reelApi } from "../api";
import type {
  ReelAutoCategorizeProposal,
  ReelChannelItem,
  ReelFolderItem,
  ReelStatusResponse,
} from "../types";

interface Props {
  status: ReelStatusResponse | null;
  folders: ReelFolderItem[];
  onFoldersChanged: (next: ReelFolderItem[]) => void;
  onOpenChannel: (channelId: string, channelTitle: string) => void;
  onSubscriptionsChanged: () => void;
}

export const ChannelsPage: React.FC<Props> = ({
  status,
  folders,
  onFoldersChanged,
  onOpenChannel,
  onSubscriptionsChanged,
}) => {
  const [channels, setChannels] = useState<ReelChannelItem[]>([]);
  const [includeCredenza, setIncludeCredenza] = useState<boolean>(
    () => status?.include_credenza_channels ?? true
  );
  const syncedCredenzaPrefRef = useRef<boolean>(Boolean(status));

  useEffect(() => {
    if (status && !syncedCredenzaPrefRef.current) {
      syncedCredenzaPrefRef.current = true;
      setIncludeCredenza(status.include_credenza_channels);
    }
  }, [status]);
  const [filterText, setFilterText] = useState("");
  const [folderFilter, setFolderFilter] = useState("");
  const [newFolderName, setNewFolderName] = useState("");
  const [newChannelInput, setNewChannelInput] = useState("");
  const [newChannelFolder, setNewChannelFolder] = useState<string>("");
  const [subscribeOnYt, setSubscribeOnYt] = useState(false);
  const [onlyUnfiledAi, setOnlyUnfiledAi] = useState(true);
  const [proposal, setProposal] = useState<ReelAutoCategorizeProposal | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [bulkFolderId, setBulkFolderId] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  const loadChannels = useCallback(async () => {
    try {
      const list = await reelApi.getChannels(includeCredenza);
      setChannels(list);
    } catch {
      // ignore
    }
  }, [includeCredenza]);

  useEffect(() => {
    void loadChannels();
  }, [loadChannels]);

  const filteredChannels = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    return channels.filter((ch) => {
      if (folderFilter === "unfiled" && ch.folder_id != null) return false;
      if (folderFilter === "credenza" && !ch.is_credenza_virtual && !(ch.credenza_apps && ch.credenza_apps.length > 0)) return false;
      if (folderFilter && folderFilter !== "unfiled" && folderFilter !== "credenza" && String(ch.folder_id) !== folderFilter) {
        return false;
      }
      if (q && !`${ch.title} ${ch.handle || ""} ${ch.folder_name || ""}`.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [channels, filterText, folderFilter]);

  const handleCreateFolder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newFolderName.trim()) return;
    setMsg(null);
    try {
      const created = await reelApi.createFolder(newFolderName.trim());
      onFoldersChanged([...folders, created]);
      setNewFolderName("");
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "Could not create folder." });
    }
  };

  const handleDeleteFolder = async (id: number) => {
    try {
      await reelApi.deleteFolder(id);
      onFoldersChanged(folders.filter((f) => f.id !== id));
      await loadChannels();
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "Delete failed." });
    }
  };

  const handleAddChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newChannelInput.trim()) return;
    setBusy("add");
    setMsg(null);
    try {
      await reelApi.addChannel(
        newChannelInput.trim(),
        newChannelFolder ? Number(newChannelFolder) : null,
        subscribeOnYt && Boolean(status?.oauth_connected)
      );
      setNewChannelInput("");
      await loadChannels();
      onSubscriptionsChanged();
      setMsg({ kind: "ok", text: "Channel added." });
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "Failed to add channel." });
    } finally {
      setBusy(null);
    }
  };

  const handleSyncOAuth = async () => {
    setBusy("sync");
    setMsg(null);
    try {
      const res = await reelApi.syncOAuthChannels();
      await loadChannels();
      onSubscriptionsChanged();
      setMsg({ kind: "ok", text: `Synced ${res.unique_channels} subscriptions from Google.` });
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "OAuth sync failed." });
    } finally {
      setBusy(null);
    }
  };

  const handleRunAutoCategorize = async () => {
    setBusy("ai");
    setMsg(null);
    try {
      const res = await reelApi.autoCategorizeChannels(onlyUnfiledAi, includeCredenza);
      if (res.total_channels === 0) {
        setMsg({ kind: "ok", text: "All matching channels are already categorized." });
      } else {
        setProposal(res);
      }
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "AI auto-categorize failed." });
    } finally {
      setBusy(null);
    }
  };

  const handleApplyProposal = async () => {
    if (!proposal) return;
    setBusy("apply");
    setMsg(null);
    try {
      const res = await reelApi.applyChannelCategories(proposal.assignments);
      onFoldersChanged(res.folders);
      setProposal(null);
      await loadChannels();
      onSubscriptionsChanged();
      setMsg({
        kind: "ok",
        text: `Applied! Created ${res.created_folders} folder(s) and organized ${res.updated_channels} channel(s).`,
      });
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "Failed to apply categories." });
    } finally {
      setBusy(null);
    }
  };

  const handleBulkAssign = async () => {
    if (selectedIds.size === 0 || !bulkFolderId) return;
    setBusy("bulk");
    try {
      const ids = Array.from(selectedIds);
      for (const cid of ids) {
        await reelApi.updateChannel(
          cid,
          bulkFolderId === "unfiled" ? { clear_folder: true } : { folder_id: Number(bulkFolderId) }
        );
      }
      setSelectedIds(new Set());
      await loadChannels();
      const nextFolders = await reelApi.getFolders();
      onFoldersChanged(nextFolders);
      onSubscriptionsChanged();
      setMsg({ kind: "ok", text: `Updated ${ids.length} channel(s).` });
    } catch {
      setMsg({ kind: "err", text: "Bulk update failed." });
    } finally {
      setBusy(null);
    }
  };

  const handleCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy("csv");
    setMsg(null);
    try {
      const text = await file.text();
      const res = await reelApi.importCsvChannels(text, newChannelFolder ? Number(newChannelFolder) : null);
      await loadChannels();
      onSubscriptionsChanged();
      setMsg({ kind: "ok", text: `Imported ${res.imported_count} channels (${res.skipped_count} skipped).` });
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "CSV import failed." });
    } finally {
      setBusy(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const handleAssignFolder = async (ch: ReelChannelItem, value: string) => {
    try {
      const updated = await reelApi.updateChannel(
        ch.channel_id,
        value === "" ? { clear_folder: true } : { folder_id: Number(value) }
      );
      setChannels((prev) => prev.map((x) => (x.channel_id === ch.channel_id ? updated : x)));
      const nextFolders = await reelApi.getFolders();
      onFoldersChanged(nextFolders);
      onSubscriptionsChanged();
    } catch {
      // ignore
    }
  };

  const handleRemoveChannel = async (ch: ReelChannelItem) => {
    if (ch.is_credenza_virtual) return;
    try {
      await reelApi.deleteChannel(ch.channel_id, false);
      setChannels((prev) => prev.filter((x) => x.channel_id !== ch.channel_id));
      onSubscriptionsChanged();
    } catch (err) {
      setMsg({ kind: "err", text: err instanceof Error ? err.message : "Remove failed." });
    }
  };

  const proposalFolderNames = useMemo(() => {
    if (!proposal) return [];
    return Array.from(
      new Set([...folders.map((f) => f.name), ...proposal.assignments.map((a) => a.folder)])
    ).sort((a, b) => a.localeCompare(b));
  }, [proposal, folders]);

  return (
    <div className="space-y-4">
      {msg && (
        <div
          className={`rounded-lg border px-3 py-2 text-xs ${
            msg.kind === "ok"
              ? "bg-emerald-500/10 border-emerald-500/35 text-emerald-200"
              : "bg-rose-500/10 border-rose-500/35 text-rose-200"
          }`}
        >
          {msg.text}
        </div>
      )}

      {/* AI Auto-Categorize Banner */}
      <div className="rounded-xl bg-gradient-to-r from-rose-950/35 via-slate-900/90 to-slate-900/90 border border-rose-500/30 p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-0.5">
          <div className="text-xs font-bold text-slate-100 inline-flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-rose-400" />
            AI Topic Organizer
          </div>
          <div className="text-[11px] text-slate-400">
            Automatically group your {channels.length} channels
            {channels.filter((c) => c.folder_id == null).length > 0 && (
              <> ({channels.filter((c) => c.folder_id == null).length} unfiled)</>
            )}{" "}
            into clean Topic Folders (preview &amp; edit before applying).
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={onlyUnfiledAi}
              onChange={(e) => setOnlyUnfiledAi(e.target.checked)}
              className="accent-rose-500"
            />
            Only unfiled
          </label>
          <button
            type="button"
            onClick={() => void handleRunAutoCategorize()}
            disabled={busy === "ai"}
            className="px-3.5 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-xs font-bold inline-flex items-center gap-1.5 transition"
          >
            <Sparkles className="w-3.5 h-3.5" />
            {busy === "ai" ? "Categorizing…" : "Auto-Organize with AI"}
          </button>
        </div>
      </div>

      {/* Proposal Review Panel */}
      {proposal && (
        <div className="rounded-xl bg-[#0d1424] border border-rose-500/45 p-4 space-y-3 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-bold text-slate-100">
                Review Proposed Folders ({proposal.total_channels} channels)
              </h3>
              <p className="text-[11px] text-slate-400">
                Model: {proposal.model_used || "AI"} • Edit any dropdown below before applying.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setProposal(null)}
                className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 inline-flex items-center gap-1"
              >
                <X className="w-3.5 h-3.5" />
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleApplyProposal()}
                disabled={busy === "apply"}
                className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold inline-flex items-center gap-1"
              >
                <Check className="w-3.5 h-3.5" />
                {busy === "apply" ? "Applying…" : "Apply Categories"}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {proposal.folders.map((f) => (
              <span
                key={f.name}
                className="px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
              >
                {f.name} <span className="text-slate-500 tabular-nums">({f.count})</span>
              </span>
            ))}
          </div>

          <div className="max-h-72 overflow-y-auto divide-y divide-slate-800/70 rounded-lg border border-slate-800 bg-slate-950/60">
            {proposal.assignments.map((a, idx) => (
              <div key={a.channel_id} className="px-3 py-1.5 flex items-center justify-between gap-2 text-xs">
                <span className="text-slate-200 truncate">{a.channel_title}</span>
                <select
                  value={a.folder}
                  onChange={(e) => {
                    const nextFolder = e.target.value;
                    setProposal((prev) =>
                      prev
                        ? {
                            ...prev,
                            assignments: prev.assignments.map((x, i) =>
                              i === idx ? { ...x, folder: nextFolder } : x
                            ),
                          }
                        : null
                    );
                  }}
                  className="px-2 py-1 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-200 shrink-0"
                >
                  {proposalFolderNames.map((fn) => (
                    <option key={fn} value={fn}>
                      {fn}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3.5">
        {/* Add Channel / Sync */}
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-slate-200">Add or Sync Channels</span>
            <div className="flex items-center gap-1.5">
              <input ref={fileRef} type="file" accept=".csv,text/csv" onChange={handleCsv} className="hidden" />
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                disabled={busy === "csv"}
                className="px-2 py-1 rounded-md bg-slate-950 hover:bg-slate-800 border border-slate-800 text-[11px] text-slate-300 inline-flex items-center gap-1"
              >
                <Upload className="w-3 h-3" />
                CSV
              </button>
              {status?.oauth_connected && (
                <button
                  type="button"
                  onClick={() => void handleSyncOAuth()}
                  disabled={busy === "sync"}
                  className="px-2 py-1 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-[11px] text-cyan-200 font-semibold inline-flex items-center gap-1"
                >
                  <RefreshCw className={`w-3 h-3 ${busy === "sync" ? "animate-spin" : ""}`} />
                  Sync Google
                </button>
              )}
            </div>
          </div>

          <form onSubmit={handleAddChannel} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={newChannelInput}
              onChange={(e) => setNewChannelInput(e.target.value)}
              placeholder="@handle, channel URL, or UC… ID"
              className="flex-1 min-w-[180px] px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
            />
            <select
              value={newChannelFolder}
              onChange={(e) => setNewChannelFolder(e.target.value)}
              className="px-2 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200"
            >
              <option value="">Unfiled</option>
              {folders.map((f) => (
                <option key={f.id} value={String(f.id)}>
                  {f.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={!newChannelInput.trim() || busy === "add"}
              className="px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 disabled:opacity-40 text-slate-950 text-xs font-bold inline-flex items-center gap-1"
            >
              <Plus className="w-3.5 h-3.5" />
              Add
            </button>
          </form>

          {status?.oauth_connected && (
            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
              <input
                type="checkbox"
                checked={subscribeOnYt}
                onChange={(e) => setSubscribeOnYt(e.target.checked)}
                className="accent-rose-500"
              />
              Also subscribe on my Google/YouTube account (50 quota units)
            </label>
          )}
        </div>

        {/* Custom Folders */}
        <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 space-y-2.5">
          <div className="text-xs font-bold text-slate-200">Custom Folders / Topics</div>
          <form onSubmit={handleCreateFolder} className="flex gap-2">
            <input
              type="text"
              value={newFolderName}
              onChange={(e) => setNewFolderName(e.target.value)}
              placeholder="e.g. Tech, Finance, Sports, Science…"
              className="flex-1 min-w-0 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
            />
            <button
              type="submit"
              disabled={!newFolderName.trim()}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-xs font-semibold text-slate-100 inline-flex items-center gap-1"
            >
              <FolderPlus className="w-3.5 h-3.5 text-rose-400" />
              Create
            </button>
          </form>
          <div className="flex flex-wrap gap-1.5">
            {folders.map((f) => (
              <span
                key={f.id}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-950 border border-slate-800 text-[11px] text-slate-200"
              >
                <button
                  type="button"
                  onClick={() => setFolderFilter((prev) => (prev === String(f.id) ? "" : String(f.id)))}
                  className={folderFilter === String(f.id) ? "text-rose-300 font-semibold" : ""}
                >
                  {f.name}
                </button>
                <span className="text-slate-500 tabular-nums">({f.channel_count})</span>
                <button
                  type="button"
                  onClick={() => void handleDeleteFolder(f.id)}
                  className="text-slate-500 hover:text-rose-400"
                  title="Delete folder"
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        </div>
      </div>

      {/* Channels List with Search & Bulk Assign */}
      <div className="rounded-xl bg-slate-900/80 border border-slate-800 overflow-hidden">
        <div className="px-3.5 py-2.5 border-b border-slate-800 flex flex-wrap items-center gap-2 text-xs">
          <span className="font-bold text-slate-200">Channels ({filteredChannels.length})</span>

          <div className="relative flex-1 min-w-[160px] max-w-xs">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Search channels…"
              className="w-full pl-8 pr-2.5 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11.5px] text-slate-100 placeholder-slate-500 focus:outline-none focus:border-slate-700"
            />
          </div>

          <select
            value={folderFilter}
            onChange={(e) => setFolderFilter(e.target.value)}
            className="px-2 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] text-slate-200"
          >
            <option value="">All Folders</option>
            <option value="unfiled">Unfiled Only</option>
            <option value="credenza">Credenza Suite</option>
            {folders.map((f) => (
              <option key={f.id} value={String(f.id)}>
                {f.name}
              </option>
            ))}
          </select>

          {selectedIds.size > 0 && (
            <div className="flex items-center gap-1.5 ml-auto">
              <span className="text-[11px] text-rose-300">{selectedIds.size} selected</span>
              <select
                value={bulkFolderId}
                onChange={(e) => setBulkFolderId(e.target.value)}
                className="px-2 py-1 rounded-md bg-slate-950 border border-slate-700 text-[11px] text-slate-200"
              >
                <option value="">Move to…</option>
                <option value="unfiled">Unfiled</option>
                {folders.map((f) => (
                  <option key={f.id} value={String(f.id)}>
                    {f.name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={!bulkFolderId || busy === "bulk"}
                onClick={() => void handleBulkAssign()}
                className="px-2.5 py-1 rounded-md bg-rose-500 disabled:opacity-40 text-slate-950 text-[11px] font-bold"
              >
                Move
              </button>
            </div>
          )}

          <label className={`inline-flex items-center gap-1.5 text-[11px] text-cyan-300 cursor-pointer ${selectedIds.size === 0 ? "ml-auto" : ""}`}>
            <input
              type="checkbox"
              checked={includeCredenza}
              onChange={(e) => setIncludeCredenza(e.target.checked)}
              className="accent-cyan-400"
            />
            Credenza Suite
          </label>
        </div>

        <div className="divide-y divide-slate-800/70">
          {filteredChannels.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No matching channels.</div>
          ) : (
            filteredChannels.map((ch) => (
              <div key={ch.channel_id} className="px-3.5 py-2 flex flex-wrap items-center gap-3 text-xs">
                <input
                  type="checkbox"
                  checked={selectedIds.has(ch.channel_id)}
                  onChange={(e) => {
                    setSelectedIds((prev) => {
                      const next = new Set(prev);
                      if (e.target.checked) next.add(ch.channel_id);
                      else next.delete(ch.channel_id);
                      return next;
                    });
                  }}
                  className="accent-rose-500 shrink-0"
                />
                <div className="min-w-0 flex-1">
                  <div className="font-semibold text-slate-100 flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => onOpenChannel(ch.channel_id, ch.title)}
                      className="truncate hover:text-rose-300 hover:underline text-left"
                    >
                      {ch.title}
                    </button>
                    {(ch.is_credenza_virtual || (ch.credenza_apps && ch.credenza_apps.length > 0)) && (
                      <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300">
                        {(ch.credenza_apps || []).join(" · ") || "Credenza"}
                      </span>
                    )}
                    {ch.source === "oauth" && (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[9.5px] font-semibold text-emerald-300">
                        OAuth
                      </span>
                    )}
                  </div>
                  <div className="text-[10.5px] text-slate-500 truncate">
                    {ch.handle || ch.channel_id}
                    {(!ch.is_credenza_virtual || ch.video_count > 0) && ` • ${ch.video_count} videos cached`}
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <select
                    value={ch.folder_id ? String(ch.folder_id) : ""}
                    onChange={(e) => void handleAssignFolder(ch, e.target.value)}
                    className="px-2 py-1 rounded-md bg-slate-950 border border-slate-800 text-[11px] text-slate-200"
                  >
                    <option value="">Unfiled</option>
                    {folders.map((f) => (
                      <option key={f.id} value={String(f.id)}>
                        {f.name}
                      </option>
                    ))}
                  </select>
                  {!ch.is_credenza_virtual ? (
                    <button
                      type="button"
                      onClick={() => void handleRemoveChannel(ch)}
                      title="Remove from Reel"
                      className="p-1 rounded-md hover:bg-rose-500/15 text-slate-500 hover:text-rose-300"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  ) : (
                    <span className="w-[22px] shrink-0" aria-hidden="true" />
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
