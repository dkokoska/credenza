import React, { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Loader2,
  MessageSquare,
  Moon,
  Pause,
  Play,
  RefreshCw,
  Send,
  Sparkles,
  Sun,
  Users,
} from "lucide-react";
import type { DeskTheme } from "../desk/deskThemes";
import { metisApi } from "../metis/api";
import type { MetisController } from "../metis/useMetisController";
import type {
  MetisBroadcastShowId,
  MetisNoonerEdition,
  MetisNoonerLatestResponse,
  MetisNoonerSummaryItem,
  MetisShowChapter,
  MetisShowEdition,
} from "../metis/types";

interface Props {
  controller: MetisController;
  theme?: Partial<Pick<DeskTheme, "cardBg" | "subCardBg" | "borderCls" | "textMuted">>;
  latest: MetisNoonerLatestResponse | null;
  onUpdateLatest: (next: MetisNoonerLatestResponse) => void;
  onBackToChat: () => void;
  onAskAboutChapter: (prompt: string) => void;
  onNavigateMain?: (hash: string) => void;
  autoPlayNonce?: number;
  isStage?: boolean;
  initialShowId?: MetisBroadcastShowId | null;
  showSeq?: number;
  onActiveBroadcastChange?: (info: {
    showId: MetisBroadcastShowId;
    showLabel: string;
    edition: MetisShowEdition | MetisNoonerEdition | null;
  }) => void;
}

const SHOW_TABS: Array<{
  id: MetisBroadcastShowId;
  label: string;
  shortLabel: string;
  schedule: string;
  icon: React.ComponentType<{ className?: string }>;
  activeBtn: string;
  headerBorder: string;
  titleText: string;
  playBtn: string;
  emptyDesc: string;
}> = [
  {
    id: "nooner",
    label: "The Nooner",
    shortLabel: "The Nooner",
    schedule: "Daily · 12:00 PM ET",
    icon: Sun,
    activeBtn: "border-amber-400/60 bg-amber-500/20 text-amber-100",
    headerBorder: "border-amber-500/30",
    titleText: "text-amber-200",
    playBtn: "bg-amber-400 hover:bg-amber-300 text-slate-950",
    emptyDesc:
      "The Nooner builds automatically every day at 12:00 PM ET — combining midday markets, YouTube highlights, Briefcase intel, and your Desk radar.",
  },
  {
    id: "nightcap",
    label: "The Nightcap",
    shortLabel: "Nightcap",
    schedule: "Daily · 9:30 PM ET",
    icon: Moon,
    activeBtn: "border-indigo-400/60 bg-indigo-500/20 text-indigo-100",
    headerBorder: "border-indigo-500/30",
    titleText: "text-indigo-200",
    playBtn: "bg-indigo-400 hover:bg-indigo-300 text-slate-950",
    emptyDesc:
      "Calm fireside evening recap: closing tape, tomorrow's desk & weather, kitchen plan, and a Stoic closer.",
  },
  {
    id: "roundtable",
    label: "Sunday Roundtable",
    shortLabel: "Roundtable",
    schedule: "Sundays · 11:00 AM ET",
    icon: Users,
    activeBtn: "border-violet-400/60 bg-violet-500/20 text-violet-100",
    headerBorder: "border-violet-500/30",
    titleText: "text-violet-200",
    playBtn: "bg-violet-400 hover:bg-violet-300 text-slate-950",
    emptyDesc:
      "Two-voice Sunday talk show featuring Metis debating your chosen Foil on markets, geopolitics, and the week ahead.",
  },
  {
    id: "collector",
    label: "Weekend Collector's Spin",
    shortLabel: "Collector's",
    schedule: "Saturdays · 10:00 AM ET",
    icon: Sparkles,
    activeBtn: "border-emerald-400/60 bg-emerald-500/20 text-emerald-100",
    headerBorder: "border-emerald-500/30",
    titleText: "text-emerald-200",
    playBtn: "bg-emerald-400 hover:bg-emerald-300 text-slate-950",
    emptyDesc:
      "Saturday magazine across your suite — Chef picks, Sidequest games, Wayfinder trips & Reel.",
  },
];

const FOIL_OPTIONS = [
  { id: "realist", label: "The Realist" },
  { id: "contrarian", label: "The Contrarian" },
  { id: "futurist", label: "The Futurist" },
];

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
      case "indigo":
        return "border-indigo-400/60 bg-indigo-500/20 text-indigo-100";
      case "violet":
        return "border-violet-400/60 bg-violet-500/20 text-violet-100";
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
  theme,
  latest,
  onUpdateLatest,
  onBackToChat,
  onAskAboutChapter,
  onNavigateMain,
  autoPlayNonce = 0,
  isStage = false,
  initialShowId = null,
  showSeq = 0,
  onActiveBroadcastChange,
}) => {
  const [activeShow, setActiveShow] = useState<MetisBroadcastShowId>(initialShowId || "nooner");
  const [showStates, setShowStates] = useState<
    Partial<
      Record<
        Exclude<MetisBroadcastShowId, "nooner">,
        { edition: MetisShowEdition | null; today_date: string; recent: MetisNoonerSummaryItem[] }
      >
    >
  >({});
  const [loadingShow, setLoadingShow] = useState(false);
  const [foilId, setFoilId] = useState<string>("realist");

  const [selectedNooner, setSelectedNooner] = useState<MetisNoonerEdition | null>(
    latest?.edition ?? null
  );
  const [chapterIdx, setChapterIdx] = useState(0);
  const [isPlayingSeq, setIsPlayingSeq] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [sendingTg, setSendingTg] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const mountedRef = useRef(true);
  const loadingAudioRef = useRef(false);
  const isPlayingSeqRef = useRef(false);
  isPlayingSeqRef.current = isPlayingSeq;
  const stopTtsRef = useRef(controller.stopTts);
  stopTtsRef.current = controller.stopTts;
  const speakingMsgIdRef = useRef(controller.speakingMessageId);
  speakingMsgIdRef.current = controller.speakingMessageId;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const msgId = String(speakingMsgIdRef.current || "");
      const isShowAudio =
        msgId.startsWith("nooner-") ||
        msgId.startsWith("nightcap-") ||
        msgId.startsWith("roundtable-") ||
        msgId.startsWith("collector-");
      if (isPlayingSeqRef.current || isShowAudio) {
        stopTtsRef.current();
      }
    };
  }, []);

  useEffect(() => {
    if (!controller.ttsSpeaking && !loadingAudioRef.current && isPlayingSeq) {
      setIsPlayingSeq(false);
    }
  }, [controller.ttsSpeaking, isPlayingSeq]);

  useEffect(() => {
    if (initialShowId && showSeq > 0) {
      setActiveShow(initialShowId);
      setChapterIdx(0);
      setStatusMsg(null);
    }
  }, [initialShowId, showSeq]);

  useEffect(() => {
    if (!selectedNooner && latest?.edition) {
      setSelectedNooner(latest.edition);
    }
  }, [latest?.edition, selectedNooner]);

  // Fetch non-nooner show latest when switched to
  useEffect(() => {
    if (activeShow === "nooner") return;
    let cancelled = false;
    setLoadingShow(true);
    void metisApi
      .getShowLatest(activeShow)
      .then((res) => {
        if (cancelled) return;
        setShowStates((prev) => ({
          ...prev,
          [activeShow]: {
            edition: res.edition,
            today_date: res.today_date,
            recent: res.recent || [],
          },
        }));
        if (activeShow === "roundtable" && res.edition?.foil_id) {
          setFoilId(res.edition.foil_id);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setStatusMsg({
            ok: false,
            text: err instanceof Error ? err.message : "Could not load show.",
          });
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingShow(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeShow]);

  const showMeta = SHOW_TABS.find((t) => t.id === activeShow) || SHOW_TABS[0];
  const ShowIcon = showMeta.icon;

  const edition: MetisShowEdition | MetisNoonerEdition | null =
    activeShow === "nooner"
      ? selectedNooner ?? latest?.edition ?? null
      : showStates[activeShow]?.edition ?? null;

  const todayDate =
    activeShow === "nooner" ? latest?.today_date || "" : showStates[activeShow]?.today_date || "";

  const recentList: MetisNoonerSummaryItem[] =
    activeShow === "nooner" ? latest?.recent ?? [] : showStates[activeShow]?.recent ?? [];

  const chapters: MetisShowChapter[] = (edition?.chapters as MetisShowChapter[]) ?? [];
  const safeIdx = chapters.length > 0 ? Math.min(chapterIdx, chapters.length - 1) : 0;
  const activeChapter = chapters[safeIdx] ?? null;

  useEffect(() => {
    onActiveBroadcastChange?.({
      showId: activeShow,
      showLabel: showMeta.label,
      edition,
    });
  }, [activeShow, showMeta.label, edition, onActiveBroadcastChange]);

  const playChapterAt = async (
    targetShow: MetisBroadcastShowId,
    targetEdition: MetisShowEdition | MetisNoonerEdition,
    idx: number
  ) => {
    if (!mountedRef.current) return;
    const chList = targetEdition.chapters || [];
    if (idx < 0 || idx >= chList.length) {
      setIsPlayingSeq(false);
      return;
    }
    setChapterIdx(idx);
    setIsPlayingSeq(true);
    setStatusMsg(null);
    loadingAudioRef.current = true;
    const url =
      targetShow === "nooner"
        ? metisApi.getNoonerAudioUrl(targetEdition.edition_date, idx)
        : metisApi.getShowAudioUrl(targetShow, targetEdition.edition_date, idx);
    try {
      await controller.playAudioUrl(url, {
        messageId: `${targetShow}-${targetEdition.edition_date}-${idx}`,
        onEnded: () => {
          if (!mountedRef.current) return;
          if (idx + 1 < chList.length) {
            void playChapterAt(targetShow, targetEdition, idx + 1);
          } else {
            setIsPlayingSeq(false);
            if (targetShow === "nooner") {
              void metisApi.markNoonerPlayed(targetEdition.edition_date).catch(() => undefined);
            } else {
              void metisApi.markShowPlayed(targetShow, targetEdition.edition_date).catch(() => undefined);
            }
          }
        },
      });
    } catch (err) {
      if (mountedRef.current) {
        setIsPlayingSeq(false);
        setStatusMsg({
          ok: false,
          text: err instanceof Error ? err.message : "Could not play chapter audio.",
        });
      }
    } finally {
      loadingAudioRef.current = false;
    }
  };

  useEffect(() => {
    if (autoPlayNonce > 0 && activeShow === "nooner" && edition && edition.chapters.length > 0) {
      void playChapterAt("nooner", edition, 0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoPlayNonce]);

  const handleGenerate = async (force: boolean) => {
    setGenerating(true);
    setStatusMsg(null);
    try {
      if (activeShow === "nooner") {
        const res = await metisApi.generateNooner({
          force,
          deliver_telegram: false,
          synthesize_audio: true,
        });
        onUpdateLatest(res);
        setSelectedNooner(res.edition);
      } else {
        const res = await metisApi.generateShow(activeShow, {
          foil_id: activeShow === "roundtable" ? foilId : undefined,
          force,
          synthesize_audio: true,
          deliver_telegram: false,
        });
        setShowStates((prev) => ({
          ...prev,
          [activeShow]: {
            edition: res.edition,
            today_date: res.today_date,
            recent: res.recent || [],
          },
        }));
      }
      setChapterIdx(0);
      setStatusMsg({
        ok: true,
        text: force ? `Regenerated today's ${showMeta.label}.` : `${showMeta.label} is ready!`,
      });
    } catch (err) {
      setStatusMsg({
        ok: false,
        text: err instanceof Error ? err.message : `Failed to generate ${showMeta.label}.`,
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
      if (activeShow === "nooner") {
        const ed = await metisApi.getNoonerEdition(dateStr);
        setSelectedNooner(ed);
      } else {
        const ed = await metisApi.getShowEdition(activeShow, dateStr);
        setShowStates((prev) => ({
          ...prev,
          [activeShow]: {
            edition: ed,
            today_date: prev[activeShow]?.today_date || "",
            recent: prev[activeShow]?.recent || [],
          },
        }));
      }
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
      if (activeShow === "nooner") {
        const res = await metisApi.sendNoonerTelegram(edition.edition_date);
        setSelectedNooner(res.edition);
        setStatusMsg({
          ok: true,
          text: res.voice_sent
            ? "Sent digest + voice note to Telegram!"
            : "Sent digest text to Telegram.",
        });
      } else {
        const res = await metisApi.sendShowTelegram(activeShow, edition.edition_date);
        setShowStates((prev) => ({
          ...prev,
          [activeShow]: {
            edition: res.edition,
            today_date: prev[activeShow]?.today_date || "",
            recent: prev[activeShow]?.recent || [],
          },
        }));
        setStatusMsg({
          ok: true,
          text: res.voice_sent
            ? "Sent show digest + voice note to Telegram!"
            : "Sent show digest text to Telegram.",
        });
      }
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
    String(controller.speakingMessageId || "").startsWith(`${activeShow}-${edition?.edition_date}-`);

  const handleTogglePlay = () => {
    if (!edition || chapters.length === 0) return;
    if (isThisPlaying || isPlayingSeq) {
      controller.stopTts();
      setIsPlayingSeq(false);
    } else {
      void playChapterAt(activeShow, edition, safeIdx);
    }
  };

  const roundtableFoil =
    activeShow === "roundtable" && edition && "foil" in edition ? edition.foil : undefined;

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2 overflow-hidden">
      {/* 4-Show Broadcast Studio Switcher */}
      <div className="shrink-0 grid grid-cols-2 sm:grid-cols-4 gap-1.5">
        {SHOW_TABS.map((t) => {
          const Icon = t.icon;
          const active = activeShow === t.id;
          return (
            <button
              key={t.id}
              type="button"
              title={`${t.label} · ${t.schedule}`}
              onClick={() => {
                controller.stopTts();
                setIsPlayingSeq(false);
                setActiveShow(t.id);
                setChapterIdx(0);
                setStatusMsg(null);
              }}
              className={`flex items-center justify-center gap-1.5 rounded-xl border px-2 py-1.5 text-xs font-bold transition ${
                active
                  ? t.activeBtn
                  : `${theme?.borderCls ?? "border-slate-800/90"} ${theme?.subCardBg ?? "bg-[#070d1c]/70"} ${theme?.textMuted ?? "text-slate-400"} hover:border-slate-600 hover:text-slate-100`
              }`}
            >
              <Icon className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{t.shortLabel}</span>
            </button>
          );
        })}
      </div>

      {/* Broadcast Header Bar */}
      <div
        className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border ${showMeta.headerBorder} ${theme?.cardBg ?? "bg-[#081020]/75"} backdrop-blur-md px-3 py-2 shrink-0`}
      >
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
          <ShowIcon className={`w-4 h-4 shrink-0 ${showMeta.titleText}`} />
          <span className={`font-bold text-sm whitespace-nowrap ${showMeta.titleText}`}>
            {showMeta.label}
          </span>
          <span className="hidden md:inline text-[10.5px] text-slate-500 whitespace-nowrap">
            {showMeta.schedule}
          </span>
          {activeShow === "roundtable" && (
            <select
              value={foilId}
              onChange={(e) => setFoilId(e.target.value)}
              title="Roundtable co-host foil"
              className="rounded-lg border border-violet-500/40 bg-slate-950/90 text-violet-200 text-xs px-2 py-1"
            >
              {FOIL_OPTIONS.map((f) => (
                <option key={f.id} value={f.id}>
                  w/ {f.label}
                </option>
              ))}
            </select>
          )}
          {recentList.length > 0 && (
            <select
              value={edition?.edition_date || ""}
              onChange={(e) => void handleSelectDate(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950/90 text-slate-200 text-xs px-2 py-1 max-w-[125px]"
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
              {sendingTg ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Send className="w-3.5 h-3.5" />
              )}
              <span className="hidden sm:inline">Telegram</span>
            </button>
          )}
          <button
            type="button"
            disabled={generating}
            onClick={() =>
              void handleGenerate(Boolean(edition && edition.edition_date === todayDate))
            }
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

      {loadingShow && !edition ? (
        <div className="flex-1 min-h-0 flex items-center justify-center text-xs text-slate-400 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" />
          Loading {showMeta.label}…
        </div>
      ) : !edition ? (
        <div className={`flex-1 min-h-0 flex flex-col items-center justify-center text-center gap-3 px-6 rounded-2xl border ${theme?.borderCls ?? "border-slate-800/80"} ${theme?.cardBg ?? "bg-[#070d1c]/70"} backdrop-blur-md`}>
          <ShowIcon className={`w-10 h-10 opacity-90 ${showMeta.titleText}`} />
          <div className="space-y-1 max-w-sm">
            <h3 className="text-base font-bold text-slate-100">No {showMeta.label} Ready Yet</h3>
            <p className="text-xs text-slate-400">{showMeta.emptyDesc}</p>
          </div>
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerate(false)}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl font-bold text-sm transition disabled:opacity-50 ${showMeta.playBtn}`}
          >
            {generating ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4 fill-current" />
            )}
            {generating ? `Producing ${showMeta.shortLabel}…` : `Generate ${showMeta.label}`}
          </button>
        </div>
      ) : (
        <>
          {/* Chapter Pills */}
          <div
            className={`grid gap-1.5 shrink-0 ${
              chapters.length <= 3 ? "grid-cols-3" : "grid-cols-2 sm:grid-cols-4"
            }`}
          >
            {chapters.map((ch, idx) => {
              const active = idx === safeIdx;
              const speakingThis = isThisPlaying && active;
              return (
                <button
                  key={ch.id}
                  type="button"
                  onClick={() => {
                    if (isThisPlaying || isPlayingSeq) {
                      void playChapterAt(activeShow, edition, idx);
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
            <div className={`flex-1 min-h-0 overflow-y-auto rounded-2xl border ${theme?.borderCls ?? "border-slate-700/75"} ${theme?.cardBg ?? "bg-[#070d1c]/78"} backdrop-blur-md p-4 flex flex-col gap-3`}>
              <div className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className={`text-[10.5px] font-bold uppercase tracking-wider ${showMeta.titleText}`}>
                    {edition.headline}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {roundtableFoil && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-[10px] text-violet-200 font-semibold">
                        Two-Voice · {roundtableFoil.name}
                      </span>
                    )}
                    {edition.audio_engine && (
                      <span className="px-1.5 py-0.5 rounded bg-slate-900/80 border border-slate-700 text-[10px] text-slate-400">
                        {edition.audio_engine === "orpheus" ? "Orpheus 5090" : "Kokoro CPU"}
                      </span>
                    )}
                  </div>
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

              {/* Two-Voice Roundtable Dialogue */}
              {Array.isArray(activeChapter.dialogue) && activeChapter.dialogue.length > 0 && (
                <div className={`space-y-2 rounded-xl border ${theme?.borderCls ?? "border-slate-800/85"} ${theme?.subCardBg ?? "bg-[#050912]/70"} p-3`}>
                  {activeChapter.dialogue.map((turn, ti) => {
                    const isOpp = turn.speaker === "opponent";
                    return (
                      <div
                        key={ti}
                        className={`flex items-start gap-2.5 ${isOpp ? "flex-row-reverse" : ""}`}
                      >
                        <img
                          src={
                            isOpp
                              ? roundtableFoil?.avatar_url || "/metis/debate-realist.png?v=2"
                              : "/metis/metis-idle.png?v=3"
                          }
                          alt={turn.name}
                          className={`w-7 h-7 rounded-full object-cover shrink-0 border ${
                            isOpp ? "border-violet-400/50" : "border-amber-400/50"
                          }`}
                        />
                        <div
                          className={`max-w-[85%] rounded-xl border px-3 py-1.5 text-xs leading-relaxed ${
                            isOpp
                              ? "border-violet-500/35 bg-violet-950/30 text-violet-100"
                              : "border-amber-500/30 bg-amber-950/20 text-amber-50"
                          }`}
                        >
                          <div className="text-[10px] font-bold uppercase tracking-wider opacity-75 mb-0.5">
                            {turn.name}
                          </div>
                          <div>{turn.text}</div>
                        </div>
                      </div>
                    );
                  })}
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
                      `Dig deeper into "${activeChapter.title}" from ${showMeta.label} (${edition.edition_date}): ${(activeChapter.bullets || []).slice(0, 3).join(" | ")}`
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-violet-500/40 bg-violet-500/15 text-violet-200 text-xs font-semibold hover:bg-violet-500/25 transition"
                >
                  <MessageSquare className="w-3.5 h-3.5" />
                  Ask Metis about this segment
                </button>
                <span className="text-[11px] text-slate-500 tabular-nums">
                  {safeIdx + 1} / {chapters.length}
                </span>
              </div>
            </div>
          )}

          {/* Bottom Transport Bar */}
          <div className={`shrink-0 flex items-center justify-between gap-2 rounded-xl border ${theme?.borderCls ?? "border-slate-700/80"} ${theme?.cardBg ?? "bg-[#070d1c]/82"} backdrop-blur-md px-3 py-2`}>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={safeIdx === 0}
                onClick={() => {
                  const prev = Math.max(0, safeIdx - 1);
                  if (isThisPlaying || isPlayingSeq) void playChapterAt(activeShow, edition, prev);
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
                className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg font-bold text-xs transition ${showMeta.playBtn}`}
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
                  if (isThisPlaying || isPlayingSeq) void playChapterAt(activeShow, edition, next);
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
