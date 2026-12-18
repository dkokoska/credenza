import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Check,
  Loader2,
  Send,
  Sparkles,
  Star,
  Terminal,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { SLASH_COMMANDS, getContextChips } from "../metis/shortcuts";
import type { MetisController } from "../metis/useMetisController";
import type { MetisActionCard } from "../metis/types";
import { FormattedMarkdown } from "./FormattedMarkdown";

interface Props {
  open: boolean;
  onClose: () => void;
  onOpenDrawer: (tab?: "chat" | "tasks" | "memory") => void;
  controller: MetisController;
  onNavigateMain?: (hash: string) => void;
  glassOpacity?: number;
}

export const MetisQuickBar: React.FC<Props> = ({
  open,
  onClose,
  onOpenDrawer,
  controller,
  onNavigateMain,
  glassOpacity = 45,
}) => {
  const [input, setInput] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const t = window.setTimeout(() => {
      inputRef.current?.focus();
    }, 20);
    return () => window.clearTimeout(t);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [open, onClose]);

  const contextChips = useMemo(
    () => getContextChips(controller.activeContext),
    [controller.activeContext]
  );

  const slashMatches = useMemo(() => {
    const trimmed = input.trim().toLowerCase();
    if (!trimmed.startsWith("/")) return [];
    const cmdPart = trimmed.split(/\s+/)[0];
    return SLASH_COMMANDS.filter((s) => s.cmd.startsWith(cmdPart));
  }, [input]);

  const phraseMatches = useMemo(() => {
    const q = input.trim().toLowerCase();
    if (!q || q.startsWith("/")) return controller.phrases.slice(0, 4);
    return controller.phrases
      .filter(
        (p) =>
          p.label.toLowerCase().includes(q) ||
          p.prompt.toLowerCase().includes(q) ||
          p.app_scope.toLowerCase().includes(q)
      )
      .slice(0, 4);
  }, [controller.phrases, input]);

  const latestAssistant = useMemo(() => {
    for (let i = controller.messages.length - 1; i >= 0; i--) {
      if (controller.messages[i].role === "assistant") return controller.messages[i];
    }
    return null;
  }, [controller.messages]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {
        const idx = ["1", "2", "3", "4"].indexOf(e.key);
        const qrs = latestAssistant?.quick_replies || [];
        if (idx >= 0 && idx < qrs.length && !controller.chatLoading) {
          e.preventDefault();
          const raw = qrs[idx];
          if (/\s$/.test(raw)) {
            setInput(raw);
            inputRef.current?.focus();
          } else {
            setInput("");
            void controller.sendChat(raw.trim());
          }
        }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, latestAssistant, controller]);

  if (!open) return null;

  const runPrompt = async (raw: string) => {
    const clean = raw.trim();
    if (!clean) return;
    if (/\s$/.test(raw)) {
      setInput(raw);
      inputRef.current?.focus();
      return;
    }
    setInput("");
    await controller.sendChat(clean);
  };

  const renderTaskCard = (c: MetisActionCard) => {
    const liveTask =
      c.task_id != null
        ? controller.tasks.find((t) => t.id === c.task_id) ?? c.task
        : c.task;
    if (!liveTask) {
      return (
        <button
          key={c.id}
          type="button"
          onClick={() => {
            if (c.action_hash && onNavigateMain) {
              onNavigateMain(c.action_hash);
              onClose();
            }
          }}
          className="text-left rounded-lg border border-slate-800 bg-slate-900/80 px-2.5 py-2 hover:border-cyan-500/40 transition"
        >
          <div className="text-[11px] font-semibold text-slate-100 truncate">{c.title}</div>
          {c.subtitle && <div className="text-[10.5px] text-slate-400 truncate">{c.subtitle}</div>}
        </button>
      );
    }
    return (
      <div
        key={c.id}
        className="flex items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/75 px-2.5 py-1.5 text-xs"
      >
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <button
            type="button"
            onClick={() => void controller.toggleTaskDone(liveTask)}
            className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 ${
              liveTask.status === "done"
                ? "border-emerald-500 bg-emerald-500/20 text-emerald-300"
                : "border-slate-600 hover:border-cyan-400 text-transparent hover:text-cyan-300"
            }`}
          >
            <Check className="w-3 h-3" />
          </button>
          <span className={`truncate ${liveTask.status === "done" ? "line-through text-slate-500" : "text-slate-100 font-medium"}`}>
            {liveTask.title}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {liveTask.status === "open" && (
            <>
              <button
                type="button"
                onClick={() => void controller.toggleTaskPin(liveTask)}
                className={liveTask.pinned_today ? "text-amber-400" : "text-slate-600 hover:text-amber-300"}
                title="Pin Top 3"
              >
                <Star className={`w-3.5 h-3.5 ${liveTask.pinned_today ? "fill-amber-400" : ""}`} />
              </button>
              <button
                type="button"
                onClick={() => void controller.snoozeTask(liveTask.id, "1h")}
                className="px-1.5 py-0.5 rounded border border-slate-700 text-[10px] text-slate-300 hover:text-amber-200"
              >
                1h
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => void controller.deleteTask(liveTask.id)}
            className="p-0.5 text-slate-500 hover:text-rose-400"
          >
            <Trash2 className="w-3 h-3" />
          </button>
        </div>
      </div>
    );
  };

  const isFrosted = glassOpacity < 100;
  const glassStyle = {
    "--metis-glass-alpha": `${glassOpacity}%`,
    "--metis-glass-card-alpha": `${isFrosted ? Math.min(82, glassOpacity + 15) : 100}%`,
    "--metis-glass-blur": isFrosted ? "22px" : "0px",
  } as React.CSSProperties;

  return (
    <div
      className="fixed inset-0 z-[60] bg-black/45 backdrop-blur-[2px] flex items-start justify-center pt-[10vh] px-4"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        style={glassStyle}
        data-metis-glass={isFrosted ? "on" : "off"}
        className="metis-glass-surface w-full max-w-xl rounded-2xl border border-white/15 overflow-hidden flex flex-col max-h-[78vh] transition-[background-color,backdrop-filter] duration-200"
      >
        {/* Header Input */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runPrompt(input);
          }}
          className="flex items-center gap-2.5 px-4 py-3 border-b border-slate-800"
        >
          <Sparkles className="w-4 h-4 text-violet-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask Metis or type /todo, /remind, /timer, /pad, /go..."
            className="flex-1 min-w-0 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none select-text"
          />
          <button
            type="button"
            onClick={() =>
              controller.setReplyStyle(controller.replyStyle === "crisp" ? "detailed" : "crisp")
            }
            className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[10.5px] font-semibold text-slate-300 hover:text-cyan-200 shrink-0"
            title="Toggle Crisp / Detailed replies"
          >
            {controller.replyStyle === "crisp" ? "Crisp" : "Detailed"}
          </button>
          <button
            type="submit"
            disabled={!input.trim() || controller.chatLoading}
            className="p-1.5 rounded-lg bg-violet-500 text-slate-950 font-bold disabled:opacity-40 hover:bg-violet-400 transition shrink-0"
            title="Send"
          >
            {controller.chatLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-slate-100 shrink-0"
            title="Close (Esc)"
          >
            <X className="w-4 h-4" />
          </button>
        </form>

        {/* Slash Autocomplete */}
        {slashMatches.length > 0 && (
          <div className="px-3 py-2 border-b border-slate-800/80 bg-slate-950/60 space-y-1">
            <div className="text-[10px] font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1">
              <Terminal className="w-3 h-3" />
              Instant Zero-LLM Slash Commands
            </div>
            <div className="grid grid-cols-1 gap-1">
              {slashMatches.map((sc) => (
                <button
                  key={sc.cmd}
                  type="button"
                  onClick={() => {
                    setInput(sc.insertPrefix);
                    inputRef.current?.focus();
                  }}
                  className="flex items-center justify-between gap-2 text-left rounded-lg px-2.5 py-1.5 hover:bg-slate-800/80 transition"
                >
                  <div className="min-w-0">
                    <span className="font-mono text-xs font-bold text-cyan-300 mr-2">{sc.cmd}</span>
                    <span className="text-[11px] text-slate-400">{sc.description}</span>
                  </div>
                  <span className="text-[10px] font-mono text-slate-500 shrink-0">{sc.example}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Context & Saved Phrases Strip */}
        <div className="px-4 py-2 border-b border-slate-800/70 bg-slate-900/40 space-y-1.5">
          <div className="flex flex-wrap items-center gap-1.5">
            {contextChips.map((ch) => (
              <button
                key={ch.label}
                type="button"
                onClick={() => void runPrompt(ch.prompt)}
                className="px-2 py-0.5 rounded-full border border-cyan-500/35 bg-cyan-500/10 text-cyan-200 text-[11px] font-medium hover:bg-cyan-500/20 transition"
              >
                {ch.label}
              </button>
            ))}
          </div>
          {phraseMatches.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <Zap className="w-3 h-3 text-amber-400 shrink-0" />
              {phraseMatches.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => void runPrompt(p.prompt)}
                  className="px-2 py-0.5 rounded-full border border-slate-700 bg-slate-900/80 text-slate-300 text-[10.5px] hover:border-amber-400/50 hover:text-amber-200 transition"
                  title={p.prompt}
                >
                  {p.label}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Live Response / Stream Body */}
        <div className="flex-1 min-h-0 overflow-y-auto px-4 py-3 space-y-2.5">
          {controller.chatLoading && (
            <div className="space-y-1.5 text-xs text-violet-200">
              <div className="flex items-center gap-2 font-semibold">
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>{controller.streamStatus || "Thinking..."}</span>
              </div>
              {controller.streamText && (
                <FormattedMarkdown
                  content={controller.streamText}
                  size="compact"
                  onNavigateHash={(h) => {
                    onNavigateMain?.(h);
                    onClose();
                  }}
                />
              )}
            </div>
          )}

          {!controller.chatLoading && latestAssistant && (
            <div className="space-y-2">
              <FormattedMarkdown
                content={latestAssistant.content}
                size="compact"
                onNavigateHash={(h) => {
                  onNavigateMain?.(h);
                  onClose();
                }}
              />
              {latestAssistant.cards && latestAssistant.cards.length > 0 && (
                <div className="space-y-1.5">
                  {latestAssistant.cards.map(renderTaskCard)}
                </div>
              )}
              {latestAssistant.quick_replies && latestAssistant.quick_replies.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {latestAssistant.quick_replies.map((qr, qIdx) => (
                    <button
                      key={qr}
                      type="button"
                      onClick={() => void runPrompt(qr)}
                      title={`Shortcut: Alt+${qIdx + 1}`}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-violet-500/40 bg-violet-500/15 text-violet-100 text-[11px] font-medium hover:bg-violet-500/25 transition"
                    >
                      <kbd className="px-1 rounded bg-slate-950/70 border border-violet-500/30 text-[9px] text-violet-300 font-mono">
                        Alt+{qIdx + 1}
                      </kbd>
                      <span>{qr}</span>
                      <ArrowRight className="w-3 h-3 opacity-75" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {!controller.chatLoading && !latestAssistant && (
            <div className="text-xs text-slate-400">
              Tip: Start with <code className="text-cyan-300">/todo</code>,{" "}
              <code className="text-cyan-300">/remind</code>,{" "}
              <code className="text-cyan-300">/timer 25m</code>,{" "}
              <code className="text-cyan-300">/pad</code>, or{" "}
              <code className="text-cyan-300">/go</code> for instant zero-LLM actions.
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-4 py-2 border-t border-slate-800 bg-slate-950/60 text-[11px] text-slate-400">
          <span>
            <kbd className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">Ctrl+K</kbd> toggle ·{" "}
            <kbd className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300">Esc</kbd> close
          </span>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => onOpenDrawer("tasks")}
              className="text-cyan-300 hover:underline font-semibold"
            >
              Tasks ({controller.openTaskCount})
            </button>
            <button
              type="button"
              onClick={() => onOpenDrawer("chat")}
              className="inline-flex items-center gap-1 text-violet-300 hover:underline font-semibold"
            >
              Continue in Drawer
              <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
