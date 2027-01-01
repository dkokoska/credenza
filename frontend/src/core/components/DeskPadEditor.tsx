import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bold,
  BookmarkPlus,
  Check,
  CheckSquare,
  Code,
  Copy,
  Download,
  Eye,
  FolderOpen,
  Heading2,
  Italic,
  List,
  Pencil,
  Search,
  StickyNote,
  Trash2,
  X,
} from "lucide-react";
import type { DeskTheme } from "../desk/deskThemes";
import { deskPadNotesApi, type MetisDeskPadNote } from "../metis/deskPadNotesApi";
import { FormattedMarkdown } from "./FormattedMarkdown";
import { fmtRelativeIso } from "./metis/workspaceConstants";

export interface DeskPadEditorProps {
  value: string;
  onChange: (next: string) => void;
  onSaveLive?: (overrideContent?: string) => void | Promise<void>;
  onClear?: () => void;
  onNavigateHash?: (hash: string) => void;
  dirty?: boolean;
  saving?: boolean;
  savedToast?: boolean;
  updatedByMetis?: boolean;
  showTitle?: boolean;
  theme?: DeskTheme;
  placeholder?: string;
  className?: string;
}

function suggestNoteTitle(content: string): string {
  const lines = (content || "").split(/\r?\n/);
  for (const raw of lines) {
    const cleaned = raw
      .trim()
      .replace(/^(?:#{1,6}\s+|[-*•]\s+\[[ xX]\]\s+|[-*•]\s+|>\s+|\d+[.)]\s+)+/, "")
      .trim();
    if (cleaned) return cleaned.slice(0, 72);
  }
  return "";
}

function slugifyFilename(title: string): string {
  const slug = (title || "desk-pad-note")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return `${slug || "desk-pad-note"}.md`;
}

function triggerMarkdownDownload(title: string, content: string): void {
  const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = slugifyFilename(title);
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const DeskPadEditor: React.FC<DeskPadEditorProps> = ({
  value,
  onChange,
  onSaveLive,
  onClear,
  onNavigateHash,
  dirty = false,
  saving = false,
  savedToast = false,
  updatedByMetis = false,
  showTitle = true,
  theme,
  placeholder = "Quick notes, checklists, tickers… (Markdown supported)",
  className = "",
}) => {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const titleInputRef = useRef<HTMLInputElement | null>(null);

  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [notesOpen, setNotesOpen] = useState(false);
  const [notes, setNotes] = useState<MetisDeskPadNote[]>([]);
  const [notesQuery, setNotesQuery] = useState("");
  const [notesLoading, setNotesLoading] = useState(false);
  const [notesError, setNotesError] = useState<string | null>(null);

  const [saveOpen, setSaveOpen] = useState(false);
  const [saveTitle, setSaveTitle] = useState("");
  const [clearAfterSave, setClearAfterSave] = useState(false);
  const [saveBusy, setSaveBusy] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [localToast, setLocalToast] = useState<string | null>(null);

  const [copiedLive, setCopiedLive] = useState(false);
  const [copiedNoteId, setCopiedNoteId] = useState<number | null>(null);
  const [deletingNoteId, setDeletingNoteId] = useState<number | null>(null);

  const showToast = useCallback((msg: string) => {
    setLocalToast(msg);
    window.setTimeout(() => {
      setLocalToast((cur) => (cur === msg ? null : cur));
    }, 1800);
  }, []);

  const refreshNotes = useCallback(async () => {
    setNotesLoading(true);
    setNotesError(null);
    try {
      const list = await deskPadNotesApi.list("", 80);
      setNotes(list);
    } catch (err) {
      setNotesError(err instanceof Error ? err.message : "Failed to load notes");
    } finally {
      setNotesLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshNotes();
    const onUpdated = () => void refreshNotes();
    window.addEventListener("metis-deskpad-notes-updated", onUpdated);

    let ch: BroadcastChannel | null = null;
    const onChannel = (ev: MessageEvent) => {
      const data = ev.data as { type?: string } | null;
      if (data?.type === "desk_pad_notes_changed") {
        void refreshNotes();
      }
    };
    if (typeof BroadcastChannel !== "undefined") {
      try {
        ch = new BroadcastChannel("credenza-companion");
        ch.addEventListener("message", onChannel);
      } catch {
        // ignore
      }
    }
    return () => {
      window.removeEventListener("metis-deskpad-notes-updated", onUpdated);
      ch?.removeEventListener("message", onChannel);
      ch?.close();
    };
  }, [refreshNotes]);

  useEffect(() => {
    if (saveOpen) {
      window.setTimeout(() => titleInputRef.current?.focus(), 20);
    }
  }, [saveOpen]);

  const filteredNotes = useMemo(() => {
    const q = notesQuery.trim().toLowerCase();
    if (!q) return notes;
    return notes.filter(
      (n) => n.title.toLowerCase().includes(q) || n.content.toLowerCase().includes(q)
    );
  }, [notes, notesQuery]);

  const restoreSelection = useCallback((start: number, end: number) => {
    window.requestAnimationFrame(() => {
      const el = textareaRef.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(start, end);
    });
  }, []);

  const applyWrap = useCallback(
    (prefix: string, suffix: string, fallbackText: string) => {
      const el = textareaRef.current;
      const start = el ? el.selectionStart : value.length;
      const end = el ? el.selectionEnd : value.length;
      const selected = value.slice(start, end);
      const inner = selected || fallbackText;
      const next = value.slice(0, start) + prefix + inner + suffix + value.slice(end);
      onChange(next);
      restoreSelection(start + prefix.length, start + prefix.length + inner.length);
    },
    [onChange, restoreSelection, value]
  );

  const applyLinePrefix = useCallback(
    (prefix: string, togglePattern: RegExp) => {
      const el = textareaRef.current;
      const start = el ? el.selectionStart : value.length;
      const end = el ? el.selectionEnd : value.length;
      const lineStart = value.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
      const lineEndIdx = value.indexOf("\n", end);
      const lineEnd = lineEndIdx === -1 ? value.length : lineEndIdx;
      const block = value.slice(lineStart, lineEnd);
      const lines = block.split("\n");
      const allPrefixed = lines.every((ln) => togglePattern.test(ln));
      const updated = lines
        .map((ln) => {
          if (allPrefixed) return ln.replace(togglePattern, "");
          if (!ln.trim()) return `${prefix}`;
          return `${prefix}${ln.replace(togglePattern, "")}`;
        })
        .join("\n");
      const next = value.slice(0, lineStart) + updated + value.slice(lineEnd);
      onChange(next);
      restoreSelection(lineStart, lineStart + updated.length);
    },
    [onChange, restoreSelection, value]
  );

  const handleToggleCheckbox = useCallback(
    (lineIndex: number, nextChecked: boolean) => {
      const lines = (value || "").split(/\r?\n/);
      if (lineIndex < 0 || lineIndex >= lines.length) return;
      const cur = lines[lineIndex];
      const replaced = cur.replace(
        /^([ \t]*[-*•]\s+)\[[ xX]\](\s+)/,
        `$1[${nextChecked ? "x" : " "}]$2`
      );
      if (replaced === cur) return;
      lines[lineIndex] = replaced;
      const next = lines.join("\n");
      onChange(next);
      void onSaveLive?.(next);
    },
    [onChange, onSaveLive, value]
  );

  const handleOpenSavePopover = () => {
    if (!value.trim()) return;
    setNotesOpen(false);
    setSaveError(null);
    setSaveTitle(suggestNoteTitle(value));
    setSaveOpen((v) => !v);
  };

  const handleSubmitSave = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!value.trim() || saveBusy) return;
    setSaveBusy(true);
    setSaveError(null);
    try {
      const res = await deskPadNotesApi.save({
        title: saveTitle.trim(),
        content: value,
        clear_pad: clearAfterSave,
      });
      if (res?.note) {
        setNotes((prev) => [res.note, ...prev.filter((n) => n.id !== res.note.id)]);
      }
      if (clearAfterSave) {
        onChange("");
        onClear?.();
      } else {
        void onSaveLive?.(value);
      }
      setSaveOpen(false);
      setSaveTitle("");
      showToast("Note saved");
    } catch (err) {
      setSaveError(err instanceof Error ? err.message : "Failed to save note");
    } finally {
      setSaveBusy(false);
    }
  };

  const handleLoadNote = (note: MetisDeskPadNote) => {
    onChange(note.content);
    void onSaveLive?.(note.content);
    setNotesOpen(false);
    setMode("edit");
    showToast("Loaded note");
  };

  const handleAppendNote = (note: MetisDeskPadNote) => {
    const next = value.trim() ? `${value.trimEnd()}\n\n${note.content}` : note.content;
    onChange(next);
    void onSaveLive?.(next);
    setNotesOpen(false);
    setMode("edit");
    showToast("Appended note");
  };

  const handleDeleteNote = async (noteId: number) => {
    setDeletingNoteId(noteId);
    try {
      await deskPadNotesApi.remove(noteId);
      setNotes((prev) => prev.filter((n) => n.id !== noteId));
    } catch (err) {
      setNotesError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setDeletingNoteId(null);
    }
  };

  const handleCopyLive = () => {
    navigator.clipboard?.writeText(value);
    setCopiedLive(true);
    window.setTimeout(() => setCopiedLive(false), 1400);
  };

  const handleTextareaKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    const mod = e.ctrlKey || e.metaKey;
    if (!mod) return;
    const key = e.key.toLowerCase();
    if (key === "b") {
      e.preventDefault();
      applyWrap("**", "**", "bold");
    } else if (key === "i") {
      e.preventDefault();
      applyWrap("*", "*", "italic");
    } else if (key === "s") {
      e.preventDefault();
      void onSaveLive?.(value);
      showToast("Saved");
    }
  };

  const activeToast = localToast || (savedToast ? "Saved" : null);
  const borderCls = theme?.borderCls ?? "border-slate-800";
  const subBgCls = theme?.subCardBg ?? "bg-[#060a14]/80";
  const mutedCls = theme?.textMuted ?? "text-slate-400";
  const textCls = theme?.textPrimary ?? "text-slate-100";

  return (
    <div className={`flex flex-col gap-1.5 min-h-0 ${className}`}>
      {/* Slim Header Bar */}
      <div className="shrink-0 flex items-center justify-between gap-2 min-w-0">
        <div className="flex items-center gap-1.5 min-w-0">
          {showTitle && (
            <span className="inline-flex items-center gap-1 text-[11px] font-bold uppercase tracking-wider text-slate-400 shrink-0">
              <StickyNote className="w-3.5 h-3.5 text-cyan-400" />
              Desk Pad
            </span>
          )}
          {updatedByMetis && (
            <span className="px-1.5 py-0.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 text-emerald-300 text-[10px] font-semibold shrink-0">
              Metis
            </span>
          )}
          {activeToast ? (
            <span className="text-[11px] text-emerald-400 font-semibold shrink-0">
              {activeToast}
            </span>
          ) : dirty && onSaveLive ? (
            <button
              type="button"
              disabled={saving}
              onClick={() => void onSaveLive(value)}
              className="text-[11px] text-cyan-300 hover:text-cyan-200 font-semibold shrink-0 disabled:opacity-50"
              title="Sync live Desk Pad now (Ctrl+S)"
            >
              {saving ? "Syncing…" : "Sync"}
            </button>
          ) : null}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <div className="inline-flex items-center rounded-md border border-slate-700/80 bg-[#060a14] p-0.5 text-[11px] font-semibold">
            <button
              type="button"
              onClick={() => {
                setNotesOpen(false);
                setMode("edit");
              }}
              title="Edit Markdown"
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded transition ${
                !notesOpen && mode === "edit"
                  ? "bg-slate-800 text-slate-100"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Pencil className="w-3 h-3" />
              Edit
            </button>
            <button
              type="button"
              onClick={() => {
                setNotesOpen(false);
                setMode("preview");
              }}
              title="Preview formatted Markdown & toggle checkboxes"
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded transition ${
                !notesOpen && mode === "preview"
                  ? "bg-cyan-500/20 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Eye className="w-3 h-3" />
              Preview
            </button>
          </div>

          <button
            type="button"
            disabled={!value.trim()}
            onClick={handleOpenSavePopover}
            title="Save named snapshot to Saved Notes"
            className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-1 text-[11px] font-semibold transition disabled:opacity-40 ${
              saveOpen
                ? "border-amber-400/55 bg-amber-500/20 text-amber-200"
                : "border-slate-700/80 bg-[#060a14] text-slate-300 hover:border-amber-400/45 hover:text-amber-200"
            }`}
          >
            <BookmarkPlus className="w-3 h-3" />
            Save
          </button>

          <button
            type="button"
            onClick={() => {
              setSaveOpen(false);
              setNotesOpen((v) => {
                const next = !v;
                if (next) void refreshNotes();
                return next;
              });
            }}
            title="Browse Saved Notes"
            className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-1 text-[11px] font-semibold transition ${
              notesOpen
                ? "border-cyan-400/55 bg-cyan-500/20 text-cyan-200"
                : "border-slate-700/80 bg-[#060a14] text-slate-300 hover:border-cyan-400/45 hover:text-cyan-200"
            }`}
          >
            <FolderOpen className="w-3 h-3" />
            <span className="tabular-nums">Notes{notes.length > 0 ? ` (${notes.length})` : ""}</span>
          </button>
        </div>
      </div>

      {/* Inline Save Snapshot Popover */}
      {saveOpen && (
        <form
          onSubmit={handleSubmitSave}
          className={`shrink-0 rounded-lg border border-amber-500/40 bg-slate-950/95 p-2 space-y-1.5 text-xs`}
        >
          <input
            ref={titleInputRef}
            type="text"
            value={saveTitle}
            onChange={(e) => setSaveTitle(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                setSaveOpen(false);
              }
            }}
            placeholder="Note title…"
            className="w-full rounded-md border border-slate-700/90 bg-[#060a14] px-2 py-1 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-amber-400/60"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={clearAfterSave}
                onChange={(e) => setClearAfterSave(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 accent-amber-400"
              />
              Clear pad after saving
            </label>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setSaveOpen(false)}
                className="px-2 py-0.5 rounded border border-slate-700 text-[11px] text-slate-300 hover:text-white"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saveBusy || !value.trim()}
                className="px-2.5 py-0.5 rounded bg-amber-400 hover:bg-amber-300 disabled:opacity-50 text-slate-950 text-[11px] font-bold"
              >
                {saveBusy ? "Saving…" : "Save Note"}
              </button>
            </div>
          </div>
          {saveError && <div className="text-[11px] text-rose-300">{saveError}</div>}
        </form>
      )}

      {/* Body: Saved Notes Drawer OR Editor / Preview */}
      {notesOpen ? (
        <div className={`flex-1 min-h-0 flex flex-col gap-1.5 rounded-xl border ${borderCls} ${subBgCls} p-2 overflow-hidden`}>
          <div className="shrink-0 flex items-center justify-between gap-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
              Saved Notes ({notes.length})
            </span>
            <button
              type="button"
              onClick={() => setNotesOpen(false)}
              title="Close Saved Notes"
              className="p-0.5 rounded text-slate-500 hover:text-slate-200"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          {notes.length > 4 && (
            <div className="relative shrink-0">
              <Search className="w-3 h-3 text-slate-500 absolute left-2 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={notesQuery}
                onChange={(e) => setNotesQuery(e.target.value)}
                placeholder="Search saved notes…"
                className="w-full rounded-md border border-slate-700/80 bg-[#060a14] pl-6 pr-2 py-1 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/45"
              />
            </div>
          )}
          {notesError && <div className="text-[11px] text-rose-300 shrink-0">{notesError}</div>}
          <div className="flex-1 min-h-0 overflow-y-auto space-y-1.5 pr-0.5">
            {notesLoading && notes.length === 0 ? (
              <div className={`text-xs py-4 text-center ${mutedCls}`}>Loading…</div>
            ) : filteredNotes.length === 0 ? (
              <div className={`text-xs py-4 text-center ${mutedCls}`}>
                {notes.length === 0 ? "No saved notes yet." : "No matches."}
              </div>
            ) : (
              filteredNotes.map((n) => {
                const snippet = n.content
                  .replace(/\s+/g, " ")
                  .trim()
                  .slice(0, 120);
                return (
                  <div
                    key={n.id}
                    className="rounded-lg border border-slate-800 bg-slate-950/75 p-2 space-y-1 text-xs hover:border-slate-700 transition"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-semibold text-slate-100 leading-snug truncate">
                        {n.title}
                      </span>
                      <span className="text-[10.5px] text-slate-500 shrink-0 tabular-nums">
                        {fmtRelativeIso(n.updated_at)}
                      </span>
                    </div>
                    <p className="text-[11px] text-slate-400 truncate">{snippet}</p>
                    <div className="flex items-center justify-between gap-1.5 pt-0.5">
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleLoadNote(n)}
                          className="px-1.5 py-0.5 rounded border border-cyan-500/35 bg-cyan-500/10 hover:bg-cyan-500/20 text-cyan-200 text-[10.5px] font-semibold"
                        >
                          Load
                        </button>
                        <button
                          type="button"
                          onClick={() => handleAppendNote(n)}
                          className="px-1.5 py-0.5 rounded border border-slate-700/90 bg-slate-900 hover:bg-slate-800 text-slate-200 text-[10.5px] font-semibold"
                        >
                          Append
                        </button>
                      </div>
                      <div className="flex items-center gap-0.5">
                        <button
                          type="button"
                          onClick={() => {
                            navigator.clipboard?.writeText(n.content);
                            setCopiedNoteId(n.id);
                            window.setTimeout(() => setCopiedNoteId(null), 1300);
                          }}
                          title="Copy note"
                          className="p-1 rounded text-slate-400 hover:text-cyan-200 hover:bg-slate-800/80"
                        >
                          {copiedNoteId === n.id ? (
                            <Check className="w-3 h-3 text-emerald-400" />
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => triggerMarkdownDownload(n.title, n.content)}
                          title="Download as .md"
                          className="inline-flex items-center gap-0.5 px-1 py-0.5 rounded text-[10px] text-slate-400 hover:text-amber-200 hover:bg-slate-800/80 font-mono"
                        >
                          <Download className="w-2.5 h-2.5" />
                          .md
                        </button>
                        <button
                          type="button"
                          disabled={deletingNoteId === n.id}
                          onClick={() => void handleDeleteNote(n.id)}
                          title="Delete saved note"
                          className="p-1 rounded text-slate-500 hover:text-rose-300 hover:bg-rose-500/10 disabled:opacity-40"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      ) : mode === "preview" ? (
        <div
          className={`flex-1 min-h-0 overflow-y-auto rounded-xl border ${borderCls} ${subBgCls} px-3 py-2 text-xs leading-relaxed ${textCls}`}
        >
          {value.trim() ? (
            <FormattedMarkdown
              content={value}
              size="compact"
              isLight={false}
              onNavigateHash={onNavigateHash}
              onToggleCheckbox={handleToggleCheckbox}
            />
          ) : (
            <span className={`italic ${mutedCls}`}>Nothing to preview yet.</span>
          )}
        </div>
      ) : (
        <div className={`flex-1 min-h-0 flex flex-col rounded-xl border ${borderCls} ${subBgCls} overflow-hidden focus-within:border-cyan-500/45 transition`}>
          {/* Compact Markdown Formatting Toolbar */}
          <div className="shrink-0 flex items-center justify-between gap-1 px-1.5 py-1 border-b border-slate-800/80 bg-slate-950/60">
            <div className="flex items-center gap-0.5">
              <button
                type="button"
                onClick={() => applyWrap("**", "**", "bold")}
                title="Bold (Ctrl+B)"
                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
              >
                <Bold className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => applyWrap("*", "*", "italic")}
                title="Italic (Ctrl+I)"
                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
              >
                <Italic className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => applyLinePrefix("## ", /^#{1,6}\s+/)}
                title="Heading"
                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
              >
                <Heading2 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => applyLinePrefix("- ", /^[-*•]\s+(?!\[[ xX]\])/)}
                title="Bullet list"
                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
              >
                <List className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => applyLinePrefix("- [ ] ", /^[-*•]\s+\[[ xX]\]\s+/)}
                title="Checklist item"
                className="p-1 rounded text-slate-400 hover:text-cyan-200 hover:bg-slate-800/80 transition"
              >
                <CheckSquare className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => applyWrap("`", "`", "code")}
                title="Inline code"
                className="p-1 rounded text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition"
              >
                <Code className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex items-center gap-0.5 shrink-0">
              <button
                type="button"
                disabled={!value}
                onClick={handleCopyLive}
                title="Copy live Desk Pad"
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[11px] text-slate-400 hover:text-cyan-200 hover:bg-slate-800/80 disabled:opacity-35 transition"
              >
                {copiedLive ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                <span>{copiedLive ? "Copied" : "Copy"}</span>
              </button>
              {value && (
                <button
                  type="button"
                  onClick={() => {
                    if (onClear) onClear();
                    else onChange("");
                  }}
                  title="Clear live Desk Pad"
                  className="p-1 rounded text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 transition"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              )}
            </div>
          </div>

          <textarea
            ref={textareaRef}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={handleTextareaKeyDown}
            onBlur={() => {
              if (dirty && onSaveLive) void onSaveLive(value);
            }}
            placeholder={placeholder}
            className={`flex-1 min-h-0 w-full resize-none bg-transparent px-3 py-2 text-xs leading-relaxed ${textCls} placeholder:text-slate-500 focus:outline-none select-text`}
          />
        </div>
      )}
    </div>
  );
};
