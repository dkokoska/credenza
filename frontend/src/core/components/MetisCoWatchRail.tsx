import React, { useState } from "react";
import {
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  Headphones,
  Loader2,
  MessageSquare,
  Pin,
  Radio,
  Scale,
  Square,
  Trash2,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import type { DeskTheme } from "../desk/deskThemes";
import type { MetisCoWatchState } from "../metis/useMetisCoWatch";
import type { MetisController } from "../metis/useMetisController";

interface Props {
  controller: MetisController;
  cowatch: MetisCoWatchState;
  theme?: DeskTheme;
  onNavigateHash: (hash: string) => void;
  onOpenDebateHash: (hash: string) => void;
  onAskMetis: (prompt: string) => void;
}

function badgeCls(badge: string): string {
  const b = (badge || "").toLowerCase();
  if (b.includes("holding")) return "border-emerald-500/40 bg-emerald-500/15 text-emerald-200";
  if (b.includes("watch")) return "border-cyan-500/40 bg-cyan-500/15 text-cyan-200";
  if (b.includes("sitroom") || b.includes("theater")) return "border-rose-500/40 bg-rose-500/15 text-rose-200";
  if (b.includes("claim")) return "border-amber-500/40 bg-amber-500/15 text-amber-200";
  return "border-violet-500/40 bg-violet-500/15 text-violet-200";
}

function fmtShortTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  } catch {
    return "";
  }
}

export const MetisCoWatchRail: React.FC<Props> = ({
  controller,
  cowatch,
  theme,
  onNavigateHash,
  onOpenDebateHash,
  onAskMetis,
}) => {
  const [showTranscript, setShowTranscript] = useState(false);
  const [pinBusy, setPinBusy] = useState(false);
  const [pinNotice, setPinNotice] = useState<string | null>(null);

  const handlePin = async () => {
    if (pinBusy) return;
    setPinBusy(true);
    setPinNotice(null);
    try {
      const pin = await controller.pinCurrentTranscriptToNooner();
      setPinNotice(`Pinned "${pin.title}"`);
    } catch (err) {
      setPinNotice(err instanceof Error ? err.message : "Pin failed.");
    } finally {
      setPinBusy(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 overflow-hidden">
      {/* Header + Start/Stop */}
      <div
        className={`shrink-0 rounded-xl border ${theme?.borderCls ?? "border-slate-800"} ${
          theme?.subCardBg ?? "bg-[#060a14]/80"
        } p-2.5 space-y-2`}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <span
              className={`h-2 w-2 rounded-full shrink-0 ${
                controller.tabListenActive ? "bg-cyan-400 animate-pulse" : "bg-slate-600"
              }`}
            />
            <div className="min-w-0">
              <div className="text-xs font-bold text-slate-100 truncate">Live Co-Watch</div>
              <div className="text-[10px] text-slate-400 truncate">
                {controller.tabListenActive
                  ? controller.tabListenSource || "Listening to tab audio"
                  : "Standby · CPU Whisper"}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void controller.toggleTabListen()}
            className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[10.5px] font-bold shrink-0 transition ${
              controller.tabListenActive
                ? "border-rose-400/50 bg-rose-500/20 text-rose-200 hover:bg-rose-500/30"
                : "border-cyan-400/50 bg-cyan-500/15 text-cyan-200 hover:bg-cyan-500/25"
            }`}
          >
            {controller.tabListenActive ? (
              <>
                <Square className="w-2.5 h-2.5 fill-current" />
                Stop
              </>
            ) : (
              <>
                <Headphones className="w-3 h-3" />
                Start Co-Watch
              </>
            )}
          </button>
        </div>

        {/* Speak Callouts toggle (OFF by default) + utility buttons */}
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <button
            type="button"
            onClick={() => cowatch.setSpeakCallouts((v) => !v)}
            title="Speak new footnotes aloud (off by default for silent reading)"
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-semibold transition ${
              cowatch.speakCallouts
                ? "border-amber-400/50 bg-amber-500/20 text-amber-200"
                : "border-slate-700/80 bg-slate-900/70 text-slate-400 hover:text-slate-200"
            }`}
          >
            {cowatch.speakCallouts ? (
              <>
                <Volume2 className="w-3 h-3" />
                Speak Callouts
              </>
            ) : (
              <>
                <VolumeX className="w-3 h-3" />
                Silent Footnotes
              </>
            )}
          </button>

          <div className="flex items-center gap-1">
            {(cowatch.analyzing || controller.tabListenBusy) && (
              <Loader2 className="w-3 h-3 animate-spin text-cyan-300" />
            )}
            {controller.liveTranscriptChunks.length > 0 && (
              <button
                type="button"
                disabled={pinBusy}
                onClick={() => void handlePin()}
                title="Pin transcript to today's Nooner"
                className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] text-amber-300/90 hover:bg-amber-500/15 disabled:opacity-45"
              >
                <Pin className="w-2.5 h-2.5" />
                Pin
              </button>
            )}
            {cowatch.footnotes.length > 0 && (
              <button
                type="button"
                onClick={cowatch.clearFootnotes}
                title="Clear footnotes"
                className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] text-slate-400 hover:text-rose-300 hover:bg-rose-500/10"
              >
                <Trash2 className="w-2.5 h-2.5" />
                Clear
              </button>
            )}
          </div>
        </div>

        {pinNotice && <div className="text-[10px] text-emerald-300">{pinNotice}</div>}
        {(controller.tabListenError || cowatch.lastError) && (
          <div className="text-[10.5px] text-rose-300 leading-snug">
            {controller.tabListenError || cowatch.lastError}
          </div>
        )}
      </div>

      {/* Scrollable Footnotes Feed */}
      <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-0.5">
        {cowatch.footnotes.length === 0 ? (
          <div
            className={`rounded-xl border border-dashed ${theme?.borderCls ?? "border-slate-800"} ${
              theme?.subCardBg ?? "bg-[#060a14]/50"
            } p-3.5 text-center space-y-1.5`}
          >
            <Radio className="w-5 h-5 text-cyan-400/70 mx-auto" />
            <div className="text-xs font-semibold text-slate-300">Silent Co-Watch Footnotes</div>
            <p className="text-[10.5px] text-slate-500 leading-relaxed">
              Share a browser tab with audio. Every 15–20s local <span className="text-slate-400">faster-whisper</span> (CPU int8, 0 GPU VRAM) feeds Metis to post quiet context cards for tickers, theaters &amp; claims.
            </p>
          </div>
        ) : (
          cowatch.footnotes.map((fn) => (
            <div
              key={fn.id}
              className={`rounded-xl border ${theme?.borderCls ?? "border-slate-800"} ${
                theme?.subCardBg ?? "bg-[#060a14]/80"
              } p-2.5 space-y-1.5 hover:border-cyan-500/35 transition`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[9.5px] font-bold uppercase shrink-0 ${badgeCls(
                      fn.badge
                    )}`}
                  >
                    {fn.badge}
                  </span>
                  <span className="text-[9.5px] text-slate-500 tabular-nums shrink-0">
                    {fmtShortTime(fn.created_at)}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => cowatch.dismissFootnote(fn.id)}
                  title="Dismiss footnote"
                  className="text-slate-500 hover:text-slate-200 shrink-0"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>

              <div className="text-xs font-bold text-slate-100 leading-snug">{fn.title}</div>
              <p className="text-[11px] text-slate-300 leading-relaxed">{fn.body}</p>

              <div className="flex flex-wrap items-center gap-1 pt-0.5">
                {fn.action_hash && (
                  <button
                    type="button"
                    onClick={() => onNavigateHash(fn.action_hash)}
                    className="inline-flex items-center gap-0.5 rounded border border-cyan-500/35 bg-cyan-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-200 hover:bg-cyan-500/20"
                  >
                    <ArrowUpRight className="w-2.5 h-2.5" />
                    Open
                  </button>
                )}
                {fn.debate_hash && (
                  <button
                    type="button"
                    onClick={() => onOpenDebateHash(fn.debate_hash)}
                    className="inline-flex items-center gap-0.5 rounded border border-rose-500/35 bg-rose-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-rose-200 hover:bg-rose-500/20"
                  >
                    <Scale className="w-2.5 h-2.5" />
                    Debate
                  </button>
                )}
                <button
                  type="button"
                  onClick={() =>
                    onAskMetis(`Expand on this Live Co-Watch note: "${fn.title}" — ${fn.body}`)
                  }
                  className="inline-flex items-center gap-0.5 rounded border border-violet-500/35 bg-violet-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-violet-200 hover:bg-violet-500/20"
                >
                  <MessageSquare className="w-2.5 h-2.5" />
                  Ask
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {/* Collapsible Live Transcript Drawer */}
      <div
        className={`shrink-0 rounded-xl border ${theme?.borderCls ?? "border-slate-800/90"} ${
          theme?.subCardBg ?? "bg-[#060a14]/80"
        } overflow-hidden`}
      >
        <button
          type="button"
          onClick={() => setShowTranscript((v) => !v)}
          className="w-full flex items-center justify-between px-2.5 py-1.5 text-[10.5px] font-semibold text-slate-300 hover:bg-slate-900/60"
        >
          <span>Live Transcript ({controller.liveTranscriptChunks.length})</span>
          {showTranscript ? (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
          ) : (
            <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
          )}
        </button>
        {showTranscript && (
          <div className="max-h-32 overflow-y-auto px-2.5 pb-2 space-y-1 border-t border-slate-800/80 text-[10.5px] text-slate-300 leading-snug">
            {controller.liveTranscriptChunks.length === 0 ? (
              <div className="py-2 text-slate-500">No transcript segments yet.</div>
            ) : (
              controller.liveTranscriptChunks.map((ch) => (
                <div key={ch.id} className="pt-1">
                  <span className="font-mono text-[9.5px] text-cyan-400/80 mr-1.5">{ch.ts}</span>
                  <span>{ch.text}</span>
                </div>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
};
