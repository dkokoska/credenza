import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Loader2,
  MessageSquare,
  Pause,
  Play,
  RefreshCw,
  Send,
  Sun,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisController } from "../metis/useMetisController";
import type {
  MetisNoonerChapter,
  MetisNoonerEdition,
  MetisNoonerLatestResponse,
} from "../metis/types";

interface Props {
  controller: MetisController;
  latest: MetisNoonerLatestResponse | null;
  onUpdateLatest: (next: MetisNoonerLatestResponse) => void;
  onBackToChat: () => void;
  onAskAboutChapter: (prompt: string) => void;
  onNavigateMain?: (hash: string) => void;
  autoPlayNonce?: number;
  isStage?: boolean;
}

function fmtDuration(sec: number): string {
  const s = Math.max(0, Math.round(sec || 0));
  if (s <= 0) return "~2m";
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

function accentClasses(accent: string, active: boolean): string {
  if (active) {
    switch (accent) {
      case "emerald":
        return "border-emerald-400/60 bg-emerald-500/20 text-emerald-100";
      case "amber":
        return "border-amber-400/60 bg-amber-500/20 text-amber-100";
      case "rose":
        return "border-rose-400/60 bg-rose-500/20 text-rose-100";
      default:
        return "border-cyan-400/60 bg-cyan-500/20 text-cyan-100";
    }
  }
  return "border-slate-700/70 bg-[#081020]/65 text-slate-300 hover:border-slate-500 hover:text-white";
}

function metricToneClasses(tone: string): string {
  switch (tone) {
    case "pos":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-200";
    case "neg":
      return "border-rose-500/40 bg-rose-500/15 text-rose-200";
    case "warn":
      return "border-amber-500/40 bg-amber-500/15 text-amber-200";
    case "info":
      return "border-cyan-500/40 bg-cyan-500/15 text-cyan-200";
    default:
      return "border-slate-700/80 bg-slate-900/70 text-slate-200";
  }
}

export const MetisNoonerDeck: React.FC<Props> = ({
  controller,
  latest,
  onUpdateLatest,
  onBackToChat,
  onAskAboutChapter,
  onNavigateMain,
  autoPlayNonce = 0,
  isStage = false,
}) => {
  const [selectedEdition, setSelectedEdition] = useState<MetisNoonerEdition | null>(
    latest?.edition ?? null
  );
  const [chapterIdx, setChapterIdx] = useState(0);
  const [isPlayingSeq, setIsPlayingSeq] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [sendingTg, setSendingTg] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!selectedEdition && latest?.edition) {
      setSelectedEdition(latest.edition);
    }
  }, [latest?.edition, selectedEdition]);

  const edition = selectedEdition ?? latest?.edition ?? null;
  const chapters: MetisNoonerChapter[] = edition?.chapters ?? [];
  const safeIdx = chapters.length > 0 ? Math.min(chapterIdx, chapters.length - 1) : 0;
  const activeChapter = chapters[safeIdx] ?? null;

  const playChapterAt = async (targetEdition: MetisNoonerEdition, idx: number) => {
    const chList = targetEdition.chapters || [];
    if (idx < 0 || idx >= chList.length) {
      setIsPlayingSeq(false);
      return;
    }
    setChapterIdx(idx);
    setIsPlayingSeq(true);
    setStatusMsg(null);
    const url = metisApi.getNoonerAudioUrl(targetEdition.edition_date, idx);
    try {
      await controller.playAudioUrl(url, {
        messageId: `nooner-${targetEdition.edition_date}-${idx}`,
        onEnded: () => {
          if (idx + 1 < chList.length) {
            void playChapterAt(targetEdition, idx + 1);
          } else {
            setIsPlayingSeq(false);
          }
        },
      });
    } catch (err) {
      setIsPlayingSeq(false);
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Could not play chapter audio.",
      });
    }
  };

  useEffect(() => {
    if (autoPlayNonce > 0 && edition && edition.chapters.length > 0) {
      void playChapterAt(edition, 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoPlayNonce]);

  const handleGenerate = async (force: boolean) => {
    setGenerating(true);
    setStatusMsg(null);
    try {
      const res = await metisApi.generateNooner({
        force,
        deliver_telegram: false,
        synthesize_audio: true,
      });
      onUpdateLatest(res);
      setSelectedEdition(res.edition);
      setChapterIdx(0);
      setStatusMsg({
        ok: true,
        text: force ? "Regenerated today's Nooner broadcast." : "Today's Nooner is ready!",
      });
    } catch (err) {
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to generate The Nooner.",
      });
    } finally {
      setGenerating(false);
    }
  };

  const handleSelectDate = async (dateStr: string) => {
    if (!dateStr || dateStr === edition?.edition_date) return;
    controller.stopTts();
    setIsPlayingSeq(false);
    try {
      const ed = await metisApi.getNoonerEdition(dateStr);
      setSelectedEdition(ed);
      setChapterIdx(0);
      setStatusMsg(null);
    } catch (err) {
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Could not load that edition.",
      });
    }
  };

  const handleSendTelegram = async () => {
    if (!edition) return;
    setSendingTg(true);
    setStatusMsg(null);
    try {
      const res = await metisApi.sendNoonerTelegram(edition.edition_date);
      setSelectedEdition(res.edition);
      setStatusMsg({
        ok: true,
        text: res.voice_sent
          ? "Sent digest + voice note to Telegram!"
          : "Sent digest text to Telegram.",
      });
    } catch (err) {
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : "Telegram send failed.",
      });
    } finally {
      setSendingTg(false);
    }
  };

  const isThisPlaying =
    Boolean(edition) &&
    controller.ttsSpeaking &&
    String(controller.speakingMessageId || "").startsWith(`nooner-${edition?.edition_date}-`);

  const handleTogglePlay = () => {
    if (!edition || chapters.length === 0) return;
    if (isThisPlaying || isPlayingSeq) {
      controller.stopTts();
      setIsPlayingSeq(false);
    } else {
      void playChapterAt(edition, safeIdx);
    }
  };

  const recentList = latest?.recent ?? [];

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2.5 overflow-hidden">
      {/* Broadcast Top Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/30 bg-[#081020]/75 backdrop-blur-md px-3 py-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => {
              controller.stopTts();
              setIsPlayingSeq(false);
              onBackToChat();
            }}
            className="p-1 rounded-lg border border-slate-700/80 bg-slate-900/70 text-slate-300 hover:text-white transition"
            title="Back to Chat"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
          </button>
          <Sun className="w-4 h-4 text-amber-400 shrink-0" />
          <span className="font-bold text-amber-200 text-sm whitespace-nowrap">The Nooner</span>
          {edition?.is_weekend && (
            <span className="px-1.5 py-0.5 rounded bg-violet-500/20 border border-violet-500/40 text-violet-200 text-[10px] font-bold uppercase shrink-0">
              Weekend
            </span>
          )}
          {recentList.length > 0 && (
            <select
              value={edition?.edition_date || ""}
              onChange={(e) => void handleSelectDate(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950/90 text-slate-200 text-xs px-2 py-1 max-w-[130px]"
            >
              {recentList.map((item) => (
                <option key={item.edition_date} value={item.edition_date}>
                  {item.edition_date}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {edition && (
            <button
              type="button"
              disabled={sendingTg}
              onClick={() => void handleSendTelegram()}
              title="Send digest + voice note to Telegram"
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-cyan-500/40 bg-cyan-500/15 text-cyan-200 text-xs font-semibold hover:bg-cyan-500/25 disabled:opacity-50"
            >
              {sendingTg ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
              <span className="hidden sm:inline">Telegram</span>
            </button>
          )}
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerate(Boolean(edition && edition.edition_date === latest?.today_date))}
            title={edition ? "Regenerate today's broadcast" : "Generate today's broadcast"}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-slate-700 bg-slate-900/80 text-slate-200 text-xs font-semibold hover:border-amber-400/50 hover:text-amber-200 disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${generating ? "animate-spin text-amber-300" : ""}`} />
            <span className="hidden sm:inline">{edition ? "Refresh" : "Generate"}</span>
          </button>
        </div>
      </div>

      {statusMsg && (
        <div
          className={`shrink-0 rounded-lg border px-3 py-1.5 text-xs ${
            statusMsg.ok
              ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
              : "border-rose-500/40 bg-rose-500/15 text-rose-200"
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      {!edition ? (
        <div className="flex-1 min-h-0 flex flex-col items-center justify-center text-center gap-3 px-6 rounded-2xl border border-slate-800/80 bg-[#070d1c]/70 backdrop-blur-md">
          <Sun className="w-10 h-10 text-amber-400/90" />
          <div className="space-y-1 max-w-sm">
            <h3 className="text-base font-bold text-slate-100">No Broadcast Ready Yet</h3>
            <p className="text-xs text-slate-400">
              The Nooner builds automatically every day at 12:00 PM ET — combining midday markets, YouTube highlights, Briefcase intel, and your Desk radar.
            </p>
          </div>
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerate(false)}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-sm transition disabled:opacity-50"
          >
            {generating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4 fill-current" />}
            {generating ? "Producing The Nooner…" : "Generate Today's Nooner"}
          </button>
        </div>
      ) : (
        <>
          {/* Chapter Pills */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5 shrink-0">
            {chapters.map((ch, idx) => {
              const active = idx === safeIdx;
              const speakingThis = isThisPlaying && active;
              return (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => {
                    if (isThisPlaying || isPlayingSeq) {
                      void playChapterAt(edition, idx);
                    } else {
                      setChapterIdx(idx);
                    }
                  }}
                  className={`flex items-center justify-between gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold backdrop-blur-md transition ${accentClasses(ch.accent, active)}`}
                >
                  <span className="truncate">{ch.kicker || ch.id}</span>
                  {speakingThis ? (
                    <span className="h-2 w-2 rounded-full bg-amber-300 animate-pulse shrink-0" />
                  ) : (
                    <span className="text-[10px] opacity-65 tabular-nums shrink-0">{idx + 1}</span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Active Frosted Slide Card */}
          {activeChapter && (
            <div className="flex-1 min-h-0 overflow-y-auto rounded-2xl border border-slate-700/75 bg-[#070d1c]/78 backdrop-blur-md p-4 flex flex-col gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300">
                    {edition.headline}
                  </span>
                  {edition.audio_engine && (
                    <span className="px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-700 text-[10px] text-slate-400">
                      Voice: {edition.audio_engine === "orpheus" ? "Orpheus 5090" : "Kokoro CPU"}
                    </span>
                  )}
                </div>
                <h3 className={`font-bold text-slate-100 ${isStage ? "text-lg" : "text-base"}`}>
                  {activeChapter.title}
                </h3>
              </div>

              {activeChapter.metrics.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {activeChapter.metrics.map((m, mi) => (
                    <div
                      key={`${m.label}-${mi}`}
                      className={`rounded-lg border px-2.5 py-1.5 text-xs ${metricToneClasses(m.tone)}`}
                    >
                      <div className="text-[10px] uppercase tracking-wider opacity-75">{m.label}</div>
                      <div className="font-bold tabular-nums">{m.value}</div>
                    </div>
                  ))}
                </div>
              )}

              {activeChapter.bullets.length > 0 && (
                <ul className="space-y-2 text-sm text-slate-200 leading-relaxed">
                  {activeChapter.bullets.map((b, bi) => (
                    <li key={bi} className="flex items-start gap-2">
                      <span className="mt-2 h-1.5 w-1.5 rounded-full bg-amber-400 shrink-0" />
                      <span>{b}</span>
                    </li>
                  ))}
                </ul>
              )}

              {activeChapter.links.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {activeChapter.links.map((lk, li) =>
                    lk.external ? (
                      <a
                        key={li}
                        href={lk.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-amber-500/35 bg-amber-500/10 text-amber-200 text-xs font-medium hover:bg-amber-500/20 transition"
                      >
                        <ExternalLink className="w-3 h-3" />
                        <span className="truncate max-w-[200px]">{lk.label}</span>
                      </a>
                    ) : (
                      <button
                        key={li}
                        type="button"
                        onClick={() => onNavigateMain?.(lk.href)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-cyan-500/35 bg-cyan-500/10 text-cyan-200 text-xs font-medium hover:bg-cyan-500/20 transition"
                      >
                        {lk.label}
                      </button>
                    )
                  )}
                </div>
              )}

              {activeChapter.sources && activeChapter.sources.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[10.5px] text-slate-400">
                  <span className="uppercase tracking-wider font-semibold text-slate-500">Sources:</span>
                  {activeChapter.sources.map((src, si) => (
                    <span
                      key={`${src}-${si}`}
                      className="px-1.5 py-0.5 rounded bg-slate-900/75 border border-slate-700/70 text-slate-300"
                    >
                      {src}
                    </span>
                  ))}
                </div>
              )}

              <div className="mt-auto pt-2 border-t border-slate-800/70 flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() =>
                    onAskAboutChapter(
                      `Dig deeper into "${activeChapter.title}" from today's Nooner (${edition.edition_date}): ${(activeChapter.bullets || []).slice(0, 3).join(" | ")}`
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 text-violet-200 text-xs font-semibold hover:bg-violet-500/25 transition"
                >
                  <MessageSquare className="w-3.5 h-3.5" />
                  Ask Metis about this chapter
                </button>
                <span className="text-[11px] text-slate-500 tabular-nums">
                  {safeIdx + 1} / {chapters.length}
                </span>
              </div>
            </div>
          )}

          {/* Bottom Transport Bar */}
          <div className="shrink-0 flex items-center justify-between gap-2 rounded-xl border border-slate-700/80 bg-[#070d1c]/82 backdrop-blur-md px-3 py-2">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={safeIdx === 0}
                onClick={() => {
                  const prev = Math.max(0, safeIdx - 1);
                  if (isThisPlaying || isPlayingSeq) void playChapterAt(edition, prev);
                  else setChapterIdx(prev);
                }}
                className="p-1.5 rounded-lg border border-slate-700 bg-slate-900/70 text-slate-200 hover:text-white disabled:opacity-40"
                title="Previous chapter"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={handleTogglePlay}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-xs transition"
              >
                {isThisPlaying || isPlayingSeq ? (
                  <>
                    <Pause className="w-3.5 h-3.5 fill-current" />
                    Pause
                  </>
                ) : (
                  <>
                    <Play className="w-3.5 h-3.5 fill-current" />
                    Play Broadcast
                  </>
                )}
              </button>
              <button
                type="button"
                disabled={safeIdx >= chapters.length - 1}
                onClick={() => {
                  const next = Math.min(chapters.length - 1, safeIdx + 1);
                  if (isThisPlaying || isPlayingSeq) void playChapterAt(edition, next);
                  else setChapterIdx(next);
                }}
                className="p-1.5 rounded-lg border border-slate-700 bg-slate-900/70 text-slate-200 hover:text-white disabled:opacity-40"
                title="Next chapter"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <div className="flex items-center gap-2 text-xs text-slate-400 tabular-nums">
              <span>{fmtDuration(edition.audio_duration_sec)}</span>
              {edition.telegram_voice_sent && (
                <span className="hidden sm:inline px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[10px] font-semibold">
                  TG Sent
                </span>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
};
