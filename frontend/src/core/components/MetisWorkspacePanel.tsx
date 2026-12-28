import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Bell,
  BookmarkPlus,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  Copy,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  FileText,
  Gamepad2,
  Globe,
  Headphones,
  HelpCircle,
  ListTodo,
  Loader2,
  Mail,
  MessageSquare,
  Mic,
  MicOff,
  Monitor,
  Moon,
  MoreHorizontal,
  PanelTopClose,
  PanelTopOpen,
  Pencil,
  PhoneCall,
  PhoneOff,
  Play,
  Plus,
  Radio,
  RotateCcw,
  Scale,
  Send,
  ShieldAlert,
  Sparkles,
  Square,
  Star,
  StickyNote,
  Sun,
  Terminal,
  Trash2,
  Trophy,
  Upload,
  Volume2,
  X,
  Zap,
} from "lucide-react";
import { MetisAstrolabeOrb, MetisPortraitStage, type MetisMood } from "./MetisPresence";

const Metis3DStage = React.lazy(() =>
  import("./Metis3DStage").then((m) => ({ default: m.Metis3DStage }))
);
import { metisApi } from "../metis/api";
import { SLASH_COMMANDS, getContextChips } from "../metis/shortcuts";
import type { MetisController } from "../metis/useMetisController";
import type {
  DebatePrefill,
  DebateStageState,
  MetisActionCard,
  MetisBroadcastShowId,
  MetisMemory,
  MetisNoonerEdition,
  MetisNoonerLatestResponse,
  MetisNudge,
  MetisShowEdition,
  MetisSpeedMode,
  MetisThreadMessage,
} from "../metis/types";
import { FormattedMarkdown } from "./FormattedMarkdown";
import { MetisDebateDeck } from "./MetisDebateDeck";
import { MetisNoonerDeck } from "./MetisNoonerDeck";
import { MetisPhrasesPopover } from "./MetisPhrasesPopover";
import { MetisTasksTab } from "./MetisTasksTab";

function inferTickerFromMessage(
  msg: MetisThreadMessage,
  prevMsg?: MetisThreadMessage
): string | null {
  for (const c of msg.cards || []) {
    const m = (c.action_hash || "").match(/#\/stock\/([A-Z0-9.-]+)/i);
    if (m) return m[1].toUpperCase();
  }
  const msgHash = (msg.content || "").match(/#\/stock\/([A-Z0-9.-]+)/i);
  if (msgHash) return msgHash[1].toUpperCase();
  const prevHash = (prevMsg?.content || "").match(/#\/stock\/([A-Z0-9.-]+)/i);
  if (prevHash) return prevHash[1].toUpperCase();
  const nudgeMatch = (prevMsg?.content || "").match(
    /(?:Holding Drop Alert|Stop-Loss (?:Hit|Test)|Target Reached|200-DMA Floor Test|Pre-Buy Zone Trigger|Earnings in \d+d):\s*([A-Z]{1,6})\b/i
  );
  if (nudgeMatch) return nudgeMatch[1].toUpperCase();
  const titleMatch = (msg.content || "").match(
    /(?:Alert|Breakdown|Review|Position|Stock):\s*`?([A-Z]{1,5})\b/
  );
  if (titleMatch) return titleMatch[1].toUpperCase();
  return null;
}

function inferCaptureTitle(
  msg: MetisThreadMessage,
  prevMsg?: MetisThreadMessage,
  symbol?: string | null
): string {
  if (symbol) return `Metis ${symbol} Walkthrough`;
  const headingLine = (msg.content || "")
    .split(/\r?\n/)
    .map((l) => l.replace(/^#+\s*/, "").replace(/\*\*/g, "").trim())
    .find((l) => l.length >= 6);
  if (headingLine) return headingLine.slice(0, 80);
  const prevClean = (prevMsg?.content || "").trim();
  if (prevClean) return prevClean.slice(0, 80);
  return "Metis Captured Response";
}

function fmtNudgeAgo(iso?: string): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (Number.isNaN(ms)) return "";
  const mins = Math.max(0, Math.floor((Date.now() - ms) / 60000));
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

const NUDGE_CAT_LABELS: Record<string, string> = {
  morning_brief: "Morning Brief",
  nooner: "The Nooner",
  debate: "Debate Desk",
  day_wrap: "Day Wrap",
  holding_guard: "Holding Guard",
  prebuy: "Pre-Buy Zone",
  tactical_market: "2-5D Outlook",
  bargain_radar: "Bargain Radar",
  sitroom_watch: "Watch Alert",
  sitroom_flashpoint: "Confirmed Escalation",
  sports_live: "Live Sports",
  timer: "Desk Timer",
  reminder: "Reminder",
};

import type { MetisTask } from "../metis/types";

function fmtTaskDue(dueAt: string | null | undefined): string {
  if (!dueAt) return "";
  try {
    const d = new Date(dueAt);
    if (Number.isNaN(d.getTime())) return String(dueAt);
    return d.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  } catch {
    return String(dueAt);
  }
}

export interface MetisStageTheme {
  isLight?: boolean;
  cardBg?: string;
  subCardBg?: string;
  inputBg?: string;
  borderCls?: string;
  dividerCls?: string;
  textPrimary?: string;
  textSecondary?: string;
  textMuted?: string;
  accentText?: string;
  accentBtn?: string;
  accentSoft?: string;
  userBubble?: string;
  aiBubble?: string;
  badgeCls?: string;
}

interface Props {
  controller: MetisController;
  variant?: "drawer" | "stage";
  theme?: MetisStageTheme;
  onNavigateMain?: (hash: string) => void;
  requestedTab?: { tab: MetisTab; seq: number } | null;
  requestedShow?: { showId: MetisBroadcastShowId; seq: number } | null;
  onBroadcastEditionChange?: (info: {
    showId: MetisBroadcastShowId;
    showLabel: string;
    edition: MetisShowEdition | MetisNoonerEdition | null;
  }) => void;
  externalAvatarStage?: boolean;
  onFocusAvatarStage?: () => void;
  onDebateStageChange?: (state: DebateStageState | null) => void;
  onActiveTabChange?: (tab: MetisTab) => void;
  debatePrefill?: DebatePrefill | null;
}

export type MetisTab = "chat" | "nooner" | "debate" | "tasks" | "arcade" | "memory" | "comms";

const IS_STANDALONE_ALPHA = import.meta.env.VITE_ALPHA_STANDALONE === "true";
const IS_STANDALONE_BRIEFCASE = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
const IS_STANDALONE_APP = IS_STANDALONE_ALPHA || IS_STANDALONE_BRIEFCASE;

const MEMORY_CATEGORIES = IS_STANDALONE_BRIEFCASE
  ? [
      { value: "analysis_rule", label: "Analysis Rule" },
      { value: "watch_focus", label: "Watch Focus" },
      { value: "source_note", label: "Source Note" },
      { value: "goal", label: "Goal" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ]
  : IS_STANDALONE_ALPHA
  ? [
      { value: "investing_rule", label: "Investing Rule" },
      { value: "retirement", label: "Retirement" },
      { value: "goal", label: "Goal" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ]
  : [
      { value: "investing_rule", label: "Investing Rule" },
      { value: "retirement", label: "Retirement" },
      { value: "goal", label: "Goal" },
      { value: "gaming", label: "Gaming" },
      { value: "preference", label: "Preference" },
      { value: "contact", label: "Contact" },
    ];

export const MetisWorkspacePanel: React.FC<Props> = ({
  controller,
  variant = "drawer",
  theme,
  onNavigateMain,
  requestedTab = null,
  requestedShow = null,
  onBroadcastEditionChange,
  externalAvatarStage = false,
  onFocusAvatarStage,
  onDebateStageChange,
  onActiveTabChange,
  debatePrefill = null,
}) => {
  const isStage = variant === "stage";
  const [activeTab, setActiveTab] = useState<MetisTab>("chat");

  useEffect(() => {
    onActiveTabChange?.(activeTab);
  }, [activeTab, onActiveTabChange]);
  const [chatInput, setChatInput] = useState("");
  const [phrasesOpen, setPhrasesOpen] = useState(false);
  const [slashIndex, setSlashIndex] = useState(0);
  const [resolvingId, setResolvingId] = useState<number | null>(null);
  const [statusNotice, setStatusNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // Arcade local state
  const [arcadeInput, setArcadeInput] = useState("");
  const [arcadeTopic, setArcadeTopic] = useState("General");
  const [arcadeBusy, setArcadeBusy] = useState(false);
  const [arcadeMsg, setArcadeMsg] = useState<string | null>(null);
  const [sidequestQuery, setSidequestQuery] = useState("");

  // Memory & capture local state
  const [editingMemId, setEditingMemId] = useState<number | null>(null);
  const [memCat, setMemCat] = useState(
    IS_STANDALONE_BRIEFCASE ? "analysis_rule" : "investing_rule"
  );
  const [memTitle, setMemTitle] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memBusy, setMemBusy] = useState(false);
  const [briefingBusy, setBriefingBusy] = useState<"morning" | "day_wrap" | null>(null);
  const [expandedNudgeIds, setExpandedNudgeIds] = useState<Record<number, boolean>>({});
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [audioMenuOpen, setAudioMenuOpen] = useState(false);
  const audioMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!audioMenuOpen) return;
    const onPointerDown = (ev: MouseEvent) => {
      if (audioMenuRef.current && !audioMenuRef.current.contains(ev.target as Node)) {
        setAudioMenuOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") setAudioMenuOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [audioMenuOpen]);
  const [capturingKey, setCapturingKey] = useState<string | null>(null);

  const chatTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (requestedTab?.tab) {
      if (IS_STANDALONE_APP && requestedTab.tab === "arcade") {
        setActiveTab("chat");
      } else {
        setActiveTab(requestedTab.tab);
      }
    }
  }, [requestedTab]);

  const contextChips = useMemo(
    () => getContextChips(controller.activeContext),
    [controller.activeContext]
  );

  const slashMatches = useMemo(() => {
    const trimmed = chatInput.trimStart();
    if (!trimmed.startsWith("/") || trimmed.includes("\n")) return [];
    const cmdPart = trimmed.split(/\s+/)[0].toLowerCase();
    return SLASH_COMMANDS.filter((s) => s.cmd.startsWith(cmdPart));
  }, [chatInput]);

  useEffect(() => {
    setSlashIndex(0);
  }, [slashMatches.length]);

  const overdueTaskCount = useMemo(
    () => controller.tasks.filter((t) => t.status === "open" && t.is_overdue).length,
    [controller.tasks]
  );

  const lastAssistantMsgId = useMemo(() => {
    for (let i = controller.messages.length - 1; i >= 0; i--) {
      if (controller.messages[i].role === "assistant") {
        return controller.messages[i].id;
      }
    }
    return null;
  }, [controller.messages]);

  const latestQuickReplies = useMemo(() => {
    if (!lastAssistantMsgId) return [];
    const msg = controller.messages.find((m) => m.id === lastAssistantMsgId);
    return msg?.quick_replies || [];
  }, [controller.messages, lastAssistantMsgId]);

  useEffect(() => {
    if (activeTab !== "chat" || latestQuickReplies.length === 0) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (!e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const idx = ["1", "2", "3", "4"].indexOf(e.key);
      if (idx === -1 || idx >= latestQuickReplies.length || controller.chatLoading) return;
      e.preventDefault();
      const raw = latestQuickReplies[idx];
      if (/\s$/.test(raw)) {
        setChatInput(raw);
        chatTextareaRef.current?.focus();
      } else {
        setPhrasesOpen(false);
        shouldAutoScrollRef.current = true;
        void controller.sendChat(raw.trim());
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeTab, latestQuickReplies, controller]);

  const handleTaskNudgeAction = async (
    nudgeId: number,
    actionHash: string,
    mode: "done" | "1h" | "tomorrow"
  ) => {
    const rawId = actionHash.startsWith("task:") ? Number(actionHash.slice(5)) : NaN;
    try {
      if (Number.isFinite(rawId) && rawId > 0) {
        if (mode === "done") {
          await controller.completeTask(rawId);
        } else {
          await controller.snoozeTask(rawId, mode);
        }
        await controller.dismissNudge(nudgeId);
      } else if (mode === "done") {
        await controller.dismissNudge(nudgeId);
      } else {
        await controller.snoozeNudge(nudgeId, mode);
      }
    } catch {
      // ignore if task/nudge was already removed
    }
  };

  // Comms / Config form state
  const cfg = controller.config;
  const [voiceVal, setVoiceVal] = useState(cfg?.voice || "Aoede");
  const [wakeDefault, setWakeDefault] = useState(Boolean(cfg?.wake_word_default_on));
  const [autoSleepSec, setAutoSleepSec] = useState(cfg?.auto_sleep_silence_sec ?? 45);
  const [chimeEnabled, setChimeEnabled] = useState(cfg?.chime_enabled ?? true);
  const [spokenAlerts, setSpokenAlerts] = useState(Boolean(cfg?.spoken_desk_alerts));
  const [quietEnabled, setQuietEnabled] = useState(cfg?.quiet_hours_enabled ?? true);
  const [quietStart, setQuietStart] = useState(cfg?.quiet_hours_start ?? 22);
  const [quietEnd, setQuietEnd] = useState(cfg?.quiet_hours_end ?? 7);
  const [quietFlashMode, setQuietFlashMode] = useState<"silent" | "audible" | "block">(
    cfg?.quiet_hours_flash_mode || "silent"
  );
  const [proMorning, setProMorning] = useState(cfg?.proactive_morning_brief ?? true);
  const [morningHour, setMorningHour] = useState(cfg?.morning_brief_hour ?? 9);
  const [proNooner, setProNooner] = useState(cfg?.proactive_nooner ?? true);
  const [noonerHour, setNoonerHour] = useState(cfg?.nooner_hour ?? 12);
  const [noonerTgVoice, setNoonerTgVoice] = useState(cfg?.nooner_telegram_voice ?? true);
  const [noonerLatest, setNoonerLatest] = useState<MetisNoonerLatestResponse | null>(null);
  const [noonerBannerDismissed, setNoonerBannerDismissed] = useState<string>("");
  const [noonerAutoPlayNonce, setNoonerAutoPlayNonce] = useState(0);
  const [proCloseWrap, setProCloseWrap] = useState(cfg?.proactive_close_wrap ?? true);
  const [closeWrapHour, setCloseWrapHour] = useState(cfg?.close_wrap_hour ?? 17);
  const [proPrebuy, setProPrebuy] = useState(cfg?.proactive_prebuy_alerts ?? true);
  const [proHoldings, setProHoldings] = useState(cfg?.proactive_holding_alerts ?? true);
  const [proSports, setProSports] = useState(cfg?.proactive_sports_alerts ?? true);
  const [proEmailDigest, setProEmailDigest] = useState(Boolean(cfg?.proactive_email_morning_digest));
  const [tgFilter, setTgFilter] = useState(cfg?.telegram_nudge_filter || "streamlined");
  const [webSearchEnabled, setWebSearchEnabled] = useState(cfg?.web_search_enabled ?? true);
  const [ttsVoice, setTtsVoice] = useState(cfg?.tts_voice || "blend_transatlantic");
  const [ttsSpeed, setTtsSpeed] = useState(cfg?.tts_speed ?? 1.0);
  const [ttsAutoSpeak, setTtsAutoSpeak] = useState(Boolean(cfg?.tts_auto_speak));
  const [autoMemoryEnabled, setAutoMemoryEnabled] = useState(cfg?.auto_memory_enabled ?? true);
  const [avatarMode, setAvatarMode] = useState<string>(cfg?.avatar_mode || "3d");
  const [consolidatingMem, setConsolidatingMem] = useState(false);
  const [drawerPortraitOpen, setDrawerPortraitOpen] = useState(true);
  const [stageBackdropLevel, setStageBackdropLevel] = useState<"auto" | "vivid" | "subtle" | "off">(() => {
    try {
      const saved = localStorage.getItem("credenza.metis.stageBackdropLevel");
      if (saved === "auto" || saved === "vivid" || saved === "subtle" || saved === "off") {
        return saved;
      }
      return "auto";
    } catch {
      return "auto";
    }
  });
  const lastNonOffBackdropRef = useRef<"auto" | "vivid" | "subtle">(
    stageBackdropLevel === "off" ? "auto" : stageBackdropLevel
  );
  const [stageVrmVersion, setStageVrmVersion] = useState(0);
  const [stageVrmBusy, setStageVrmBusy] = useState(false);
  const [stageHasCustomVrm, setStageHasCustomVrm] = useState(false);
  const stageVrmInputRef = useRef<HTMLInputElement | null>(null);
  const [stageMenuOpen, setStageMenuOpen] = useState(false);
  const [composerToolsOpen, setComposerToolsOpen] = useState(false);
  const [transcriptExpanded, setTranscriptExpanded] = useState(false);
  const [pinningTranscript, setPinningTranscript] = useState(false);
  const stageMenuRef = useRef<HTMLDivElement | null>(null);
  const composerToolsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (stageBackdropLevel !== "off") {
      lastNonOffBackdropRef.current = stageBackdropLevel;
    }
    try {
      localStorage.setItem("credenza.metis.stageBackdropLevel", stageBackdropLevel);
    } catch {
      // ignore storage errors
    }
  }, [stageBackdropLevel]);

  useEffect(() => {
    if (!isStage) return;
    let active = true;
    metisApi
      .getVrmStatus()
      .then((st) => {
        if (active) setStageHasCustomVrm(Boolean(st.has_custom_vrm));
      })
      .catch(() => {
        // non-fatal
      });
    return () => {
      active = false;
    };
  }, [isStage]);

  const handleStageUploadVrm = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setStageVrmBusy(true);
    try {
      await metisApi.uploadVrm(file);
      setStageHasCustomVrm(true);
      setStageVrmVersion((v) => v + 1);
      window.dispatchEvent(new CustomEvent("metis-vrm-updated"));
      setStatusNotice({ ok: true, text: `Uploaded custom avatar "${file.name}".` });
    } catch (err) {
      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "VRM upload failed." });
    } finally {
      setStageVrmBusy(false);
    }
  };

  const handleStageResetVrm = async () => {
    setStageVrmBusy(true);
    try {
      await metisApi.deleteVrm();
      setStageHasCustomVrm(false);
      setStageVrmVersion((v) => v + 1);
      window.dispatchEvent(new CustomEvent("metis-vrm-updated"));
      setStatusNotice({ ok: true, text: "Restored default Oracle avatar." });
    } catch (err) {
      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to remove custom VRM." });
    } finally {
      setStageVrmBusy(false);
    }
  };

  useEffect(() => {
    if (!stageMenuOpen && !composerToolsOpen) return;
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (stageMenuOpen && stageMenuRef.current && !stageMenuRef.current.contains(target)) {
        setStageMenuOpen(false);
      }
      if (composerToolsOpen && composerToolsRef.current && !composerToolsRef.current.contains(target)) {
        setComposerToolsOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setStageMenuOpen(false);
        setComposerToolsOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [stageMenuOpen, composerToolsOpen]);

  useEffect(() => {
    if (!isStage || !chatTextareaRef.current) return;
    const el = chatTextareaRef.current;
    el.style.height = "auto";
    el.style.height = `${Math.min(104, Math.max(34, el.scrollHeight))}px`;
  }, [chatInput, isStage, activeTab]);

  const [gmailEnabled, setGmailEnabled] = useState(Boolean(cfg?.gmail_enabled));
  const [gmailMode, setGmailMode] = useState(cfg?.gmail_auth_mode || "app_password");
  const [gmailAddr, setGmailAddr] = useState(cfg?.gmail_address || "");
  const [gmailAppPw, setGmailAppPw] = useState("");
  const [gmailClientId, setGmailClientId] = useState(cfg?.gmail_client_id || "");
  const [gmailClientSec, setGmailClientSec] = useState("");

  const [tgEnabled, setTgEnabled] = useState(Boolean(cfg?.telegram_enabled));
  const [tgToken, setTgToken] = useState("");
  const [savingCfg, setSavingCfg] = useState(false);
  const [commsBusy, setCommsBusy] = useState(false);

  const endRef = useRef<HTMLDivElement | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const cfgSyncedIdRef = useRef(false);

  useEffect(() => {
    let active = true;
    const loadNooner = () => {
      if (typeof document !== "undefined" && document.hidden) return;
      metisApi
        .getNoonerLatest()
        .then((res) => {
          if (active) setNoonerLatest(res);
        })
        .catch(() => {
          // non-fatal
        });
    };
    loadNooner();
    const id = window.setInterval(loadNooner, 5 * 60_000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [controller.nudges.length]);

  useEffect(() => {
    if (!cfg || cfgSyncedIdRef.current) return;
    setVoiceVal(cfg.voice || "Aoede");
    setWakeDefault(Boolean(cfg.wake_word_default_on));
    setAutoSleepSec(cfg.auto_sleep_silence_sec ?? 45);
    setChimeEnabled(cfg.chime_enabled ?? true);
    setSpokenAlerts(Boolean(cfg.spoken_desk_alerts));
    setQuietEnabled(cfg.quiet_hours_enabled ?? true);
    setQuietStart(cfg.quiet_hours_start ?? 22);
    setQuietEnd(cfg.quiet_hours_end ?? 7);
    setQuietFlashMode(cfg.quiet_hours_flash_mode || "silent");
    setProMorning(cfg.proactive_morning_brief ?? true);
    setMorningHour(cfg.morning_brief_hour ?? 9);
    setProNooner(cfg.proactive_nooner ?? true);
    setNoonerHour(cfg.nooner_hour ?? 12);
    setNoonerTgVoice(cfg.nooner_telegram_voice ?? true);
    setProCloseWrap(cfg.proactive_close_wrap ?? true);
    setCloseWrapHour(cfg.close_wrap_hour ?? 17);
    setProPrebuy(cfg.proactive_prebuy_alerts ?? true);
    setProHoldings(cfg.proactive_holding_alerts ?? true);
    setProSports(cfg.proactive_sports_alerts ?? true);
    setProEmailDigest(Boolean(cfg.proactive_email_morning_digest));
    setTgFilter(cfg.telegram_nudge_filter || "streamlined");
    setWebSearchEnabled(cfg.web_search_enabled ?? true);
    setTtsVoice(cfg.tts_voice || "blend_transatlantic");
    setTtsSpeed(cfg.tts_speed ?? 1.0);
    setTtsAutoSpeak(Boolean(cfg.tts_auto_speak));
    setAutoMemoryEnabled(cfg.auto_memory_enabled ?? true);
    setAvatarMode(cfg.avatar_mode || "3d");
    setGmailEnabled(Boolean(cfg.gmail_enabled));
    setGmailMode(cfg.gmail_auth_mode || "app_password");
    setGmailAddr(cfg.gmail_address || "");
    setGmailClientId(cfg.gmail_client_id || "");
    setTgEnabled(Boolean(cfg.telegram_enabled));
    cfgSyncedIdRef.current = true;
  }, [cfg]);

  useEffect(() => {
    if (!cfg) return;
    if (cfg.tts_voice) setTtsVoice(cfg.tts_voice);
    if (typeof cfg.tts_speed === "number") setTtsSpeed(cfg.tts_speed);
    if (typeof cfg.tts_auto_speak === "boolean") setTtsAutoSpeak(cfg.tts_auto_speak);
    if (cfg.avatar_mode) setAvatarMode(cfg.avatar_mode);
  }, [cfg?.tts_voice, cfg?.tts_speed, cfg?.tts_auto_speak, cfg?.avatar_mode]);

  useEffect(() => {
    const onOAuthMsg = (ev: MessageEvent) => {
      if (ev.origin !== window.location.origin) return;
      const d = ev.data as { type?: string; ok?: boolean } | null;
      if (d?.type === "metis-gmail-oauth") {
        cfgSyncedIdRef.current = false;
        void controller.refreshState();
        setStatusNotice({
          ok: Boolean(d.ok),
          text: d.ok ? "Gmail OAuth2 connected!" : "Gmail OAuth2 authorization did not complete.",
        });
      }
    };
    window.addEventListener("message", onOAuthMsg);
    return () => window.removeEventListener("message", onOAuthMsg);
  }, [controller]);

  useEffect(() => {
    if (!shouldAutoScrollRef.current) return;
    endRef.current?.scrollIntoView({ behavior: controller.streamText ? "auto" : "smooth" });
  }, [controller.messages.length, controller.liveTurns.length, controller.chatLoading, controller.streamText, controller.streamTools.length]);

  const cls = {
    card: theme?.cardBg || "bg-[#0d1424]",
    sub: theme?.subCardBg || "bg-slate-900/75",
    input: theme?.inputBg || "bg-slate-950/90 text-slate-100 placeholder:text-slate-500 border-slate-700",
    border: theme?.borderCls || "border-slate-800",
    divider: theme?.dividerCls || "border-slate-800",
    textPrimary: theme?.textPrimary || "text-slate-100",
    textSecondary: theme?.textSecondary || "text-slate-200",
    textMuted: theme?.textMuted || "text-slate-400",
    accentText: theme?.accentText || "text-violet-300",
    accentBtn: theme?.accentBtn || "bg-violet-500 hover:bg-violet-400 text-slate-950",
    accentSoft: theme?.accentSoft || "bg-violet-500/20 text-violet-200 border-violet-500/45",
    userBubble: theme?.userBubble || "bg-slate-900/90 border-slate-700 text-slate-100",
    aiBubble: theme?.aiBubble || "bg-violet-950/35 border-violet-500/35 text-slate-100",
    badge: theme?.badgeCls || "bg-slate-900 border-slate-700 text-slate-200",
  };

  const handleResolveAction = async (id: number, approve: boolean) => {
    setResolvingId(id);
    setStatusNotice(null);
    try {
      await controller.resolvePendingAction(id, approve);
      setStatusNotice({
        ok: true,
        text: approve ? `Action #${id} executed.` : `Action #${id} rejected.`,
      });
    } catch (err) {
      setStatusNotice({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to resolve action",
      });
    } finally {
      setResolvingId(null);
    }
  };

  const handleSendChat = async (overrideText?: string, speedModeOverride?: MetisSpeedMode) => {
    if (overrideText !== undefined && /\s$/.test(overrideText)) {
      setChatInput(overrideText);
      chatTextareaRef.current?.focus();
      return;
    }
    const txt = (overrideText ?? chatInput).trim();
    if (!txt) return;
    if (overrideText === undefined) setChatInput("");
    setPhrasesOpen(false);
    shouldAutoScrollRef.current = true;

    const noonerMatch = txt.match(/^\/nooner(?:\s+([a-zA-Z]+))?$/i);
    if (noonerMatch) {
      const sub = (noonerMatch[1] || "").toLowerCase();
      if (sub === "refresh" || sub === "rebuild" || sub === "recreate" || sub === "new") {
        setActiveTab("nooner");
        setStatusNotice({ ok: true, text: "Regenerating today's Nooner broadcast…" });
        try {
          const res = await metisApi.generateNooner({
            force: true,
            deliver_telegram: false,
            synthesize_audio: true,
          });
          setNoonerLatest(res);
          setStatusNotice({ ok: true, text: "Today's Nooner has been recreated!" });
        } catch (err) {
          setStatusNotice({
            ok: false,
            text: err instanceof Error ? err.message : "Failed to recreate The Nooner.",
          });
        }
        return;
      }
      if (sub === "telegram" || sub === "send") {
        const edDate = noonerLatest?.edition?.edition_date || noonerLatest?.today_date;
        if (!edDate) {
          setStatusNotice({ ok: false, text: "No Nooner edition yet — run /nooner refresh first." });
          return;
        }
        try {
          const res = await metisApi.sendNoonerTelegram(edDate);
          setStatusNotice({
            ok: true,
            text: res.voice_sent
              ? "Sent The Nooner digest + voice note to Telegram!"
              : "Sent The Nooner digest to Telegram.",
          });
        } catch (err) {
          setStatusNotice({
            ok: false,
            text: err instanceof Error ? err.message : "Telegram send failed.",
          });
        }
        return;
      }
      setActiveTab("nooner");
      if (sub === "play") {
        setNoonerAutoPlayNonce((n) => n + 1);
      }
      if (noonerLatest?.edition?.edition_date) {
        void metisApi
          .markNoonerPlayed(noonerLatest.edition.edition_date)
          .then((res) => setNoonerLatest(res))
          .catch(() => undefined);
      } else {
        void metisApi
          .getNoonerLatest()
          .then((res) => setNoonerLatest(res))
          .catch(() => undefined);
      }
      return;
    }

    await controller.sendChat(txt, speedModeOverride ? { speedModeOverride } : undefined);
  };

  const handleCreateTodoFromMessage = async (key: string, msg: MetisThreadMessage, prevMsg?: MetisThreadMessage) => {
    setCapturingKey(key);
    try {
      const sym = inferTickerFromMessage(msg, prevMsg);
      const titleCandidate = inferCaptureTitle(msg, prevMsg, sym)
        .replace(/^Metis\s+/i, "Follow up: ")
        .slice(0, 140);
      await controller.createTask({
        title: titleCandidate || "Follow up on Metis note",
        notes: msg.content.slice(0, 400),
        app_tag: String(controller.activeContext?.active_app || "").toLowerCase() === "stocks" ? "alpha" : String(controller.activeContext?.active_app || "").toLowerCase(),
        source: "chat_action",
      });
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 1800);
    } finally {
      setCapturingKey(null);
    }
  };

  const handlePinMessageToDeskPad = async (key: string, msg: MetisThreadMessage, prevMsg?: MetisThreadMessage) => {
    setCapturingKey(key);
    try {
      const sym = inferTickerFromMessage(msg, prevMsg);
      const title = inferCaptureTitle(msg, prevMsg, sym);
      const firstBody = msg.content
        .split(/\r?\n/)
        .map((l) => l.replace(/^#+\s*/, "").trim())
        .filter(Boolean)
        .slice(0, 2)
        .join(" ")
        .slice(0, 180);
      await controller.appendToDeskPad(`• ${title}: ${firstBody}`);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 1800);
    } finally {
      setCapturingKey(null);
    }
  };

  const handleArcadeCall = async (
    action: "start" | "respond" | "hint" | "status" | "end",
    mode?: string
  ) => {
    setArcadeBusy(true);
    setArcadeMsg(null);
    try {
      const res = await metisApi.arcadeAction({
        action,
        mode,
        topic: arcadeTopic,
        user_input: action === "respond" ? arcadeInput : undefined,
      });
      if (action === "respond") setArcadeInput("");
      controller.setActiveGame(res.game);
      setArcadeMsg(res.message);
    } catch (err) {
      setArcadeMsg(err instanceof Error ? err.message : "Arcade request failed");
    } finally {
      setArcadeBusy(false);
    }
  };

  const handleSaveMemory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!memTitle.trim() || !memContent.trim()) return;
    setMemBusy(true);
    try {
      if (editingMemId !== null) {
        await metisApi.updateMemory(editingMemId, {
          category: memCat,
          title: memTitle.trim(),
          content: memContent.trim(),
        });
        setEditingMemId(null);
      } else {
        await metisApi.createMemory({
          category: memCat,
          title: memTitle.trim(),
          content: memContent.trim(),
          importance: 4,
          pinned: true,
        });
      }
      setMemTitle("");
      setMemContent("");
      await controller.refreshState();
    } finally {
      setMemBusy(false);
    }
  };

  const handleStartEditMemory = (m: MetisMemory) => {
    setEditingMemId(m.id);
    setMemCat(m.category);
    setMemTitle(m.title);
    setMemContent(m.content);
  };

  const handleAskAboutNudge = async (n: MetisNudge) => {
    setActiveTab("chat");
    shouldAutoScrollRef.current = true;
    await controller.sendChat(
      `Walk me through this Metis nudge and recommend any action: "${n.title}" — ${n.body}`,
      { newThread: true, nudgeId: n.id, speedModeOverride: "fast" }
    );
  };

  const handleOpenNudgeThread = async (n: MetisNudge) => {
    if (!n.thread_id) {
      await handleAskAboutNudge(n);
      return;
    }
    setActiveTab("chat");
    void controller.markNudgeRead(n.id);
    await controller.selectThread(n.thread_id);
  };

  const handleCopyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((cur) => (cur === key ? null : cur));
      }, 2000);
    } catch {
      setStatusNotice({ ok: false, text: "Clipboard copy was blocked by the browser." });
    }
  };

  const handleCaptureMemory = async (
    key: string,
    title: string,
    content: string,
    category = "note"
  ) => {
    setCapturingKey(key);
    setStatusNotice(null);
    try {
      const res = await metisApi.capture({
        target: "memory",
        title,
        content,
        category,
      });
      await controller.refreshState();
      setStatusNotice({
        ok: true,
        text: `Saved to Metis Memory: "${res.memory?.title || title}"`,
      });
    } catch (err) {
      setStatusNotice({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save to Memory",
      });
    } finally {
      setCapturingKey(null);
    }
  };

  const handleCaptureStockNotes = async (
    key: string,
    symbol: string,
    title: string,
    content: string
  ) => {
    setCapturingKey(key);
    setStatusNotice(null);
    try {
      const res = await metisApi.capture({
        target: "stock_notes",
        symbol,
        title,
        content,
      });
      setStatusNotice({
        ok: true,
        text: `Appended Metis response to ${res.symbol || symbol} Notes in Alpha.`,
      });
    } catch (err) {
      setStatusNotice({
        ok: false,
        text: err instanceof Error ? err.message : `Failed to save to ${symbol} Notes`,
      });
    } finally {
      setCapturingKey(null);
    }
  };

  const handleDownloadMarkdown = (title: string, content: string) => {
    const slug = (title || "metis-note")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 48);
    const day = new Date().toISOString().slice(0, 10);
    const blob = new Blob([`# ${title}\n\n${content}\n`], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${slug || "metis-note"}-${day}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleTogglePinMemory = async (m: MetisMemory) => {
    await metisApi.updateMemory(m.id, { pinned: !m.pinned });
    await controller.refreshState();
  };

  const handleDeleteMemory = async (id: number) => {
    await metisApi.deleteMemory(id);
    await controller.refreshState();
  };

  const handleSaveConfig = async () => {
    setSavingCfg(true);
    setStatusNotice(null);
    try {
      await metisApi.saveConfig({
        voice: voiceVal,
        wake_word_default_on: wakeDefault,
        auto_sleep_silence_sec: autoSleepSec,
        chime_enabled: chimeEnabled,
        spoken_desk_alerts: spokenAlerts,
        quiet_hours_enabled: quietEnabled,
        quiet_hours_start: quietStart,
        quiet_hours_end: quietEnd,
        quiet_hours_flash_mode: quietFlashMode,
        proactive_morning_brief: proMorning,
        morning_brief_hour: morningHour,
        proactive_nooner: proNooner,
        nooner_hour: noonerHour,
        nooner_telegram_voice: noonerTgVoice,
        proactive_close_wrap: proCloseWrap,
        close_wrap_hour: closeWrapHour,
        proactive_prebuy_alerts: proPrebuy,
        proactive_holding_alerts: proHoldings,
        proactive_sports_alerts: proSports,
        proactive_email_morning_digest: proEmailDigest,
        telegram_nudge_filter: tgFilter,
        web_search_enabled: webSearchEnabled,
        tts_voice: ttsVoice,
        tts_speed: ttsSpeed,
        tts_auto_speak: ttsAutoSpeak,
        auto_memory_enabled: autoMemoryEnabled,
        avatar_mode: avatarMode,
        gmail_enabled: gmailEnabled,
        gmail_auth_mode: gmailMode,
        gmail_address: gmailAddr.trim(),
        ...(gmailAppPw.trim() ? { gmail_app_password: gmailAppPw.trim() } : {}),
        gmail_client_id: gmailClientId.trim(),
        ...(gmailClientSec.trim() ? { gmail_client_secret: gmailClientSec.trim() } : {}),
        telegram_enabled: tgEnabled,
        ...(tgToken.trim() ? { telegram_bot_token: tgToken.trim() } : {}),
      });
      setGmailAppPw("");
      setGmailClientSec("");
      setTgToken("");
      cfgSyncedIdRef.current = false;
      await controller.refreshState();
      setStatusNotice({ ok: true, text: "Metis settings saved." });
    } catch (err) {
      setStatusNotice({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save Metis config",
      });
    } finally {
      setSavingCfg(false);
    }
  };

  const renderCard = (c: MetisActionCard) => {
    if (c.kind === "task") {
      const liveTask =
        c.task_id != null
          ? controller.tasks.find((t) => t.id === c.task_id) ?? c.task
          : c.task;
      if (liveTask) {
        const dueTxt = fmtTaskDue(liveTask.due_at);
        return (
          <div
            key={c.id}
            className={`sm:col-span-2 flex items-center justify-between gap-2 rounded-xl border ${cls.border} ${cls.sub} px-3 py-2`}
          >
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <button
                type="button"
                onClick={() => void controller.toggleTaskDone(liveTask)}
                title={liveTask.status === "done" ? "Reopen" : "Complete"}
                className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 transition ${
                  liveTask.status === "done"
                    ? "border-emerald-500 bg-emerald-500/20 text-emerald-300"
                    : "border-slate-600 hover:border-cyan-400 text-transparent hover:text-cyan-300"
                }`}
              >
                <Check className="w-3 h-3" />
              </button>
              <div className="min-w-0 flex-1">
                <div className={`truncate font-semibold ${isStage ? "text-sm" : "text-xs"} ${liveTask.status === "done" ? "line-through text-slate-500" : cls.textPrimary}`}>
                  {liveTask.title}
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-slate-400">
                  <span className={liveTask.priority === 1 ? "text-rose-300 font-bold" : "text-cyan-300 font-semibold"}>
                    P{liveTask.priority ?? 2}
                  </span>
                  {dueTxt ? (
                    <span className={liveTask.is_overdue ? "text-rose-300 font-semibold" : "text-slate-300"}>
                      · {dueTxt}
                    </span>
                  ) : (
                    <span>· To-Do</span>
                  )}
                  {liveTask.app_tag && <span>· #{liveTask.app_tag}</span>}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              {liveTask.status === "open" && (
                <>
                  <button
                    type="button"
                    onClick={() => void controller.toggleTaskPin(liveTask)}
                    title={liveTask.pinned_today ? "Unpin Top 3" : "Pin to Today's Top 3"}
                    className={`p-1 rounded ${liveTask.pinned_today ? "text-amber-400" : "text-slate-500 hover:text-amber-300"}`}
                  >
                    <Star className={`w-3.5 h-3.5 ${liveTask.pinned_today ? "fill-amber-400" : ""}`} />
                  </button>
                  <button
                    type="button"
                    onClick={() => void controller.snoozeTask(liveTask.id, "1h")}
                    title="Snooze 1h"
                    className="px-1.5 py-0.5 rounded border border-slate-700 text-[10px] text-slate-300 hover:text-amber-200"
                  >
                    1h
                  </button>
                  <button
                    type="button"
                    onClick={() => void controller.snoozeTask(liveTask.id, "tomorrow")}
                    title="Snooze to tomorrow 9am"
                    className="px-1.5 py-0.5 rounded border border-slate-700 text-[10px] text-slate-300 hover:text-amber-200"
                  >
                    Tmrw
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={() => void controller.deleteTask(liveTask.id)}
                title="Delete task"
                className="p-1 text-slate-500 hover:text-rose-400"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        );
      }
    }
    const isExternal = /^https?:\/\//i.test(c.action_hash || "");
    return (
      <button
        key={c.id}
        type="button"
        onClick={() => {
          if (!c.action_hash) return;
          if (isExternal) {
            window.open(c.action_hash, "_blank", "noopener,noreferrer");
          } else if (onNavigateMain) {
            onNavigateMain(c.action_hash);
          }
        }}
        className={`text-left rounded-xl border ${cls.border} ${cls.sub} p-2.5 hover:brightness-110 transition`}
      >
        <div className="flex items-center justify-between gap-2">
          <span className={`font-semibold truncate flex items-center gap-1 ${isStage ? "text-base" : "text-xs"} ${cls.textPrimary}`}>
            {isExternal && <ExternalLink className="w-3 h-3 text-cyan-400 shrink-0" />}
            <span className="truncate">{c.title}</span>
          </span>
          {c.badge && (
            <span className={`px-1.5 py-0.5 rounded border ${isStage ? "text-xs" : "text-[10px]"} font-bold shrink-0 ${cls.accentSoft}`}>
              {c.badge}
            </span>
          )}
        </div>
        {c.subtitle && (
          <div className={`mt-0.5 truncate ${isStage ? "text-sm" : "text-[11px]"} ${cls.textMuted}`}>
            {c.subtitle}
          </div>
        )}
      </button>
    );
  };

  const liveActive = controller.liveStatus !== "idle";

  const metisIsSpeaking =
    controller.liveStatus === "speaking" ||
    (controller.ttsSpeaking && controller.activeAudioSpeaker !== "opponent");
  const opponentIsSpeaking =
    controller.ttsSpeaking && controller.activeAudioSpeaker === "opponent";

  const currentMood: MetisMood =
    metisIsSpeaking
      ? "speaking"
      : opponentIsSpeaking || controller.liveStatus === "listening" || controller.wakeListening || controller.tabListenActive
      ? "listening"
      : controller.chatLoading || Boolean(controller.streamStatus)
      ? "thinking"
      : controller.inQuietHours
      ? "sleeping"
      : "idle";

  const showPortraitBanner = avatarMode !== "orb" && (isStage ? stageBackdropLevel !== "off" : drawerPortraitOpen);
  const use3dAvatar = avatarMode === "3d" || avatarMode === "hybrid";
  const togglePortraitBanner = () => {
    if (isStage) {
      setStageBackdropLevel((cur) => (cur === "off" ? lastNonOffBackdropRef.current : "off"));
    } else {
      setDrawerPortraitOpen((v) => !v);
    }
  };

  const hasConversation =
    controller.messages.length > 0 || controller.liveTurns.length > 0 || controller.chatLoading;
  const backdropOpacity =
    activeTab === "nooner"
      ? liveActive || controller.ttsSpeaking
        ? 0.68
        : 0.42
      : stageBackdropLevel === "vivid"
      ? hasConversation
        ? 0.38
        : 0.72
      : stageBackdropLevel === "subtle"
      ? hasConversation
        ? 0.14
        : 0.34
      : liveActive || controller.ttsSpeaking
      ? 0.68
      : hasConversation
      ? 0.22
      : 0.56;

  return (
    <div
      className={
        isStage
          ? `relative flex flex-col h-full min-h-0 overflow-hidden transition-shadow duration-500 ${
              currentMood === "speaking"
                ? "shadow-[inset_0_0_48px_rgba(212,168,83,0.16)]"
                : currentMood === "listening"
                ? "shadow-[inset_0_0_48px_rgba(56,189,248,0.16)]"
                : currentMood === "thinking"
                ? "shadow-[inset_0_0_40px_rgba(139,92,246,0.12)]"
                : ""
            }`
          : "flex flex-col h-full min-h-0 gap-2"
      }
    >
      {isStage && !externalAvatarStage && (activeTab === "chat" || activeTab === "nooner") && avatarMode !== "orb" && stageBackdropLevel !== "off" && (
        <div className="absolute inset-0 z-0 pointer-events-none overflow-hidden">
          <div
            className="h-full w-full transition-opacity duration-500"
            style={{ opacity: backdropOpacity }}
          >
            {use3dAvatar ? (
              <Suspense
                fallback={
                  <MetisPortraitStage
                    mood={currentMood}
                    backdropMode
                    statusLabel={controller.streamStatus || undefined}
                    getAudioEnergy={controller.getAudioEnergy}
                    className="h-full w-full"
                  />
                }
              >
                <Metis3DStage
                  mood={currentMood}
                  backdropMode
                  vrmVersion={stageVrmVersion}
                  statusLabel={controller.streamStatus || undefined}
                  getAudioEnergy={controller.getAudioEnergy}
                  activeTtsEngine={controller.lastTtsEngine}
                  className="h-full w-full"
                />
              </Suspense>
            ) : (
              <MetisPortraitStage
                mood={currentMood}
                backdropMode
                statusLabel={controller.streamStatus || undefined}
                getAudioEnergy={controller.getAudioEnergy}
                className="h-full w-full"
              />
            )}
          </div>
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-[#060a14]/55 via-transparent to-[#060a14]/75" />
        </div>
      )}

      <div className={isStage ? "relative z-10 flex flex-col h-full min-h-0 gap-2 p-3" : "contents"}>
      {/* Header Bar: Consolidated Chat-First Header (Stage) vs Standard Header (Drawer) */}
      <div className={`relative z-30 flex flex-wrap items-center justify-between gap-1.5 pb-2 border-b ${cls.divider} shrink-0 ${isStage ? "rounded-t-xl -mx-1 px-1 backdrop-blur-[2px]" : ""}`}>
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => {
              if (externalAvatarStage) {
                onFocusAvatarStage?.();
              } else {
                togglePortraitBanner();
              }
            }}
            title={
              externalAvatarStage
                ? "Show Metis stage"
                : showPortraitBanner
                ? "Collapse Metis stage"
                : "Expand animated Metis portrait"
            }
            className="inline-flex items-center gap-1.5 rounded-full transition hover:brightness-110 shrink-0"
          >
            <MetisAstrolabeOrb
              mood={currentMood}
              size={isStage ? 30 : 28}
              getAudioEnergy={controller.getAudioEnergy}
            />
            <span className={`font-bold uppercase tracking-wider ${isStage ? "text-base" : "text-sm"} ${cls.accentText}`}>
              Metis
            </span>
          </button>
          {!externalAvatarStage && (
            <span className={`rounded-full border font-semibold whitespace-nowrap shrink-0 px-2 py-0.5 text-[10.5px] ${
              liveActive || controller.ttsSpeaking
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300 animate-pulse"
                : controller.wakeListening
                ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                : `${cls.badge} ${cls.textMuted}`
            }`}>
              {controller.liveStatus === "speaking" || controller.ttsSpeaking
                ? "Speaking"
                : controller.liveStatus === "listening"
                ? "Live Mic"
                : controller.liveStatus === "connecting"
                ? "Connecting..."
                : controller.chatLoading
                ? "Thinking…"
                : controller.wakeListening
                ? 'Listening "Metis"'
                : "Standby"}
            </span>
          )}
          {controller.inQuietHours && (
            <span className={`hidden sm:inline px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-400 shrink-0`}>
              Quiet
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {isStage && activeTab !== "chat" && (
            <button
              type="button"
              onClick={() => {
                if (activeTab === "nooner" && controller.ttsSpeaking) {
                  controller.stopTts();
                }
                setActiveTab("chat");
              }}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-semibold ${cls.accentSoft} hover:brightness-110 transition`}
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Chat
            </button>
          )}

          {isStage && activeTab === "chat" && (
            <div className="flex items-center gap-1 min-w-0">
              <select
                value={controller.threadId ? String(controller.threadId) : ""}
                onFocus={() => void controller.refreshThreads()}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v) void controller.selectThread(Number(v));
                  else controller.resetChat();
                }}
                title="Switch Metis conversation thread"
                className={`truncate rounded-lg border max-w-[160px] px-2 py-1 text-xs ${cls.input}`}
              >
                <option value="">New Thread</option>
                {controller.threads.map((th) => (
                  <option key={th.id} value={String(th.id)}>
                    {th.title} ({th.message_count})
                  </option>
                ))}
              </select>
              {(controller.messages.length > 0 || controller.liveTurns.length > 0 || controller.threadId !== null) && (
                <button
                  type="button"
                  onClick={controller.resetChat}
                  title="New thread"
                  className={`p-1 rounded-lg border ${cls.badge} ${cls.textMuted} hover:text-cyan-300`}
                >
                  <Plus className="w-3.5 h-3.5" />
                </button>
              )}
              {controller.threadId !== null && (
                <button
                  type="button"
                  onClick={() => {
                    if (controller.threadId !== null) void controller.deleteThread(controller.threadId);
                  }}
                  title="Delete current thread"
                  className={`p-1 rounded-lg ${cls.textMuted} hover:text-rose-400`}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          )}

          {isStage && externalAvatarStage ? (
            <>
              {controller.ttsSpeaking && !liveActive && (
                <button
                  type="button"
                  onClick={controller.stopTts}
                  title="Stop Metis speaking"
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-500/90 hover:bg-rose-400 text-slate-950 font-bold transition px-2.5 py-1 text-xs"
                >
                  <Square className="w-3 h-3 fill-current" />
                  Stop
                </button>
              )}

              <button
                type="button"
                onClick={controller.toggleLiveVoice}
                title="Start or end Gemini Live voice call (Ctrl+Space)"
                className={`inline-flex items-center gap-1 rounded-lg font-bold transition px-2.5 py-1 text-xs ${
                  liveActive
                    ? "bg-rose-500 hover:bg-rose-400 text-slate-950"
                    : cls.accentBtn
                }`}
              >
                {liveActive ? <PhoneOff className="w-3.5 h-3.5" /> : <PhoneCall className="w-3.5 h-3.5" />}
                {liveActive ? "Sleep" : "Talk"}
              </button>

              {liveActive && (
                <button
                  type="button"
                  onClick={() => controller.setLiveMuted(!controller.liveMuted)}
                  title={controller.liveMuted ? "Unmute mic" : "Mute mic"}
                  className={`p-1.5 rounded-lg border ${
                    controller.liveMuted
                      ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                      : `${cls.badge} ${cls.textSecondary}`
                  }`}
                >
                  {controller.liveMuted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                </button>
              )}

              <button
                type="button"
                onClick={() => void controller.toggleTabListen()}
                title="Listen to Chrome tab or desktop audio (local faster-whisper transcription)"
                className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition px-2 py-1 text-xs ${
                  controller.tabListenActive
                    ? "bg-cyan-500/20 border-cyan-400/55 text-cyan-200 animate-pulse"
                    : `${cls.badge} ${cls.textMuted} hover:text-cyan-200`
                }`}
              >
                <Headphones className="w-3.5 h-3.5" />
                <span className="hidden xl:inline">Co-Watch</span>
              </button>

              <div ref={audioMenuRef} className="relative">
                <button
                  type="button"
                  onClick={() => setAudioMenuOpen((v) => !v)}
                  title="Wake word & screen sharing controls"
                  aria-expanded={audioMenuOpen}
                  className={`relative inline-flex items-center gap-1 rounded-lg border font-semibold transition px-2 py-1 text-xs ${
                    audioMenuOpen ? cls.accentSoft : `${cls.badge} ${cls.textMuted} hover:text-white`
                  }`}
                >
                  <Radio className="w-3.5 h-3.5" />
                  <ChevronDown className="w-3 h-3" />
                  {(controller.onDuty || controller.screenPeekActive) && (
                    <span
                      className={`absolute -top-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-[#070b14] ${
                        controller.screenPeekActive ? "bg-emerald-400" : "bg-cyan-400"
                      }`}
                    />
                  )}
                </button>
                {audioMenuOpen && (
                  <div className={`absolute right-0 top-full mt-1.5 z-40 w-60 rounded-xl border ${cls.border} bg-[#0b1220]/98 backdrop-blur-md shadow-2xl p-1.5 space-y-1 text-xs`}>
                    {controller.wakeSupported && (
                      <button
                        type="button"
                        onClick={() => controller.setOnDuty(!controller.onDuty)}
                        className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-slate-200 hover:bg-slate-800/80 transition"
                      >
                        <span className="inline-flex items-center gap-2">
                          <Radio className={`w-3.5 h-3.5 ${controller.onDuty ? "text-cyan-400" : "text-slate-400"}`} />
                          <span>On Duty (&ldquo;Metis&rdquo; wake)</span>
                        </span>
                        <span
                          className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                            controller.onDuty
                              ? "bg-cyan-500/20 text-cyan-200"
                              : "bg-slate-800 text-slate-400"
                          }`}
                        >
                          {controller.onDuty ? "ON" : "OFF"}
                        </span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        if (controller.screenPeekActive) controller.stopScreenPeek();
                        else void controller.startScreenPeek();
                        setAudioMenuOpen(false);
                      }}
                      className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-slate-200 hover:bg-slate-800/80 transition"
                    >
                      <span className="inline-flex items-center gap-2">
                        {controller.screenPeekActive ? (
                          <Eye className="w-3.5 h-3.5 text-emerald-400" />
                        ) : (
                          <EyeOff className="w-3.5 h-3.5 text-slate-400" />
                        )}
                        <span>Screen Peek</span>
                      </span>
                      <span
                        className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${
                          controller.screenPeekActive
                            ? "bg-emerald-500/20 text-emerald-200"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {controller.screenPeekActive ? "ON" : "OFF"}
                      </span>
                    </button>
                  </div>
                )}
              </div>
            </>
          ) : (
            <>
              {controller.wakeSupported && (
                <button
                  type="button"
                  onClick={() => controller.setOnDuty(!controller.onDuty)}
                  title='Listen locally for "Metis" wake phrase (0 cloud tokens until triggered)'
                  className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition ${
                    isStage ? "px-2 py-1 text-xs" : "px-2.5 py-1 text-xs"
                  } ${
                    controller.onDuty
                      ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                      : `${cls.badge} ${cls.textMuted}`
                  }`}
                >
                  <Radio className="w-3.5 h-3.5" />
                  <span className={isStage ? "hidden xl:inline" : ""}>On Duty</span>
                </button>
              )}

              {controller.ttsSpeaking && !liveActive && (
                <button
                  type="button"
                  onClick={controller.stopTts}
                  title="Stop Metis speaking"
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-500/90 hover:bg-rose-400 text-slate-950 font-bold transition px-2.5 py-1 text-xs"
                >
                  <Square className="w-3 h-3 fill-current" />
                  Stop
                </button>
              )}

              <button
                type="button"
                onClick={controller.toggleLiveVoice}
                title="Start or end Gemini Live voice call (Ctrl+Space)"
                className={`inline-flex items-center gap-1 rounded-lg font-bold transition ${
                  isStage ? "px-2.5 py-1 text-xs" : "px-2.5 py-1 text-xs"
                } ${
                  liveActive
                    ? "bg-rose-500 hover:bg-rose-400 text-slate-950"
                    : cls.accentBtn
                }`}
              >
                {liveActive ? <PhoneOff className="w-3.5 h-3.5" /> : <PhoneCall className="w-3.5 h-3.5" />}
                {liveActive ? "Sleep" : "Talk"}
              </button>

              {liveActive && (
                <button
                  type="button"
                  onClick={() => controller.setLiveMuted(!controller.liveMuted)}
                  title={controller.liveMuted ? "Unmute mic" : "Mute mic"}
                  className={`p-1.5 rounded-lg border ${
                    controller.liveMuted
                      ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                      : `${cls.badge} ${cls.textSecondary}`
                  }`}
                >
                  {controller.liveMuted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                </button>
              )}

              <button
                type="button"
                onClick={() => {
                  if (controller.screenPeekActive) controller.stopScreenPeek();
                  else void controller.startScreenPeek();
                }}
                title="Share screen snapshot / live frames so Metis can see your game or workspace"
                className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition ${
                  isStage ? "p-1.5 text-xs" : "px-2 py-1 text-xs"
                } ${
                  controller.screenPeekActive
                    ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                    : `${cls.badge} ${cls.textMuted}`
                }`}
              >
                {controller.screenPeekActive ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                {!isStage && "Peek"}
              </button>

              <button
                type="button"
                onClick={() => void controller.toggleTabListen()}
                title="Listen to Chrome tab or desktop audio (local faster-whisper CPU transcription)"
                className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition ${
                  isStage ? "p-1.5 text-xs" : "px-2 py-1 text-xs"
                } ${
                  controller.tabListenActive
                    ? "bg-cyan-500/20 border-cyan-400/55 text-cyan-200 animate-pulse"
                    : `${cls.badge} ${cls.textMuted} hover:text-cyan-200`
                }`}
              >
                <Headphones className="w-3.5 h-3.5" />
                {!isStage && "Listen"}
              </button>
            </>
          )}

          {isStage && !externalAvatarStage && avatarMode !== "orb" && activeTab === "chat" && (
            <button
              type="button"
              onClick={togglePortraitBanner}
              title={stageBackdropLevel !== "off" ? "Hide Metis backdrop" : "Show Metis backdrop"}
              className={`p-1.5 rounded-lg border transition ${cls.badge} ${cls.textMuted} hover:text-cyan-200`}
            >
              {stageBackdropLevel !== "off" ? <PanelTopClose className="w-3.5 h-3.5" /> : <PanelTopOpen className="w-3.5 h-3.5" />}
            </button>
          )}

          {isStage && (
            <div ref={stageMenuRef} className="relative">
              <input
                ref={stageVrmInputRef}
                type="file"
                accept=".vrm,.glb"
                className="hidden"
                onChange={(e) => void handleStageUploadVrm(e)}
              />
              <button
                type="button"
                onClick={() => setStageMenuOpen((v) => !v)}
                title="More Metis views, backdrop & avatar controls"
                className={`relative p-1.5 rounded-lg border transition ${
                  stageMenuOpen || activeTab !== "chat" ? cls.accentSoft : `${cls.badge} ${cls.textMuted} hover:text-white`
                }`}
              >
                <MoreHorizontal className="w-3.5 h-3.5" />
                {controller.unreadNudgeCount > 0 && (
                  <span className="absolute -top-1 -right-1 h-2.5 w-2.5 rounded-full bg-cyan-400 ring-2 ring-[#070b14]" />
                )}
              </button>
              {stageMenuOpen && (
                <div className={`absolute right-0 top-full mt-1.5 z-40 w-60 rounded-xl border ${cls.border} bg-[#0b1220]/95 backdrop-blur-md shadow-2xl p-1.5 space-y-0.5 text-xs`}>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("chat");
                      setStageMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                      activeTab === "chat" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-medium">
                      <MessageSquare className="w-3.5 h-3.5 text-cyan-400" />
                      Chat
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("nooner");
                      setStageMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                      activeTab === "nooner" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-medium">
                      <Sun className="w-3.5 h-3.5 text-amber-400" />
                      The Nooner
                    </span>
                    {noonerLatest?.ready_unplayed && (
                      <span className="h-2 w-2 rounded-full bg-amber-400 animate-pulse" />
                    )}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("debate");
                      setStageMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                      activeTab === "debate" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-medium">
                      <Scale className="w-3.5 h-3.5 text-rose-400" />
                      Debate Desk
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("memory");
                      setStageMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                      activeTab === "memory" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-medium">
                      <Bell className="w-3.5 h-3.5 text-amber-400" />
                      Memory &amp; Nudges
                    </span>
                    {controller.unreadNudgeCount > 0 && (
                      <span className="px-1.5 rounded-full bg-cyan-500/20 text-cyan-200 text-[10px] font-bold tabular-nums">
                        {controller.unreadNudgeCount}
                      </span>
                    )}
                  </button>
                  {!IS_STANDALONE_APP && (
                    <button
                      type="button"
                      onClick={() => {
                        setActiveTab("arcade");
                        setStageMenuOpen(false);
                      }}
                      className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                        activeTab === "arcade" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                      }`}
                    >
                      <span className="inline-flex items-center gap-2 font-medium">
                        <Gamepad2 className="w-3.5 h-3.5 text-violet-400" />
                        Arcade
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("comms");
                      setStageMenuOpen(false);
                    }}
                    className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg transition ${
                      activeTab === "comms" ? cls.accentSoft : "text-slate-200 hover:bg-slate-800/80"
                    }`}
                  >
                    <span className="inline-flex items-center gap-2 font-medium">
                      <Mail className="w-3.5 h-3.5 text-emerald-400" />
                      Comms &amp; Rules
                    </span>
                  </button>
                  {avatarMode !== "orb" && (
                    <>
                      {!externalAvatarStage && (
                        <>
                          <div className="my-1 border-t border-slate-800" />
                          <div className="px-2 pt-1 pb-1.5 space-y-1.5">
                            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                              Backdrop
                            </div>
                            <div className="grid grid-cols-4 gap-1">
                              {(
                                [
                                  { id: "auto", label: "Auto" },
                                  { id: "vivid", label: "Vivid" },
                                  { id: "subtle", label: "Subtle" },
                                  { id: "off", label: "Off" },
                                ] as const
                              ).map((opt) => (
                                <button
                                  key={opt.id}
                                  type="button"
                                  onClick={() => setStageBackdropLevel(opt.id)}
                                  className={`px-1.5 py-1 rounded-md border text-[10.5px] font-semibold transition ${
                                    stageBackdropLevel === opt.id
                                      ? cls.accentSoft
                                      : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                                  }`}
                                >
                                  {opt.label}
                                </button>
                              ))}
                            </div>
                          </div>
                        </>
                      )}
                      <div className="my-1 border-t border-slate-800" />
                      <div className="px-2 pt-1 text-[10px] font-bold uppercase tracking-wider text-slate-400">
                        Avatar
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          const nextMode = use3dAvatar ? "portrait" : "3d";
                          setAvatarMode(nextMode);
                          setStageMenuOpen(false);
                          void metisApi.saveConfig({ avatar_mode: nextMode }).then(() => {
                            window.dispatchEvent(new CustomEvent("metis-config-updated"));
                          });
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-slate-200 hover:bg-slate-800/80 transition"
                      >
                        <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                        {use3dAvatar ? "Switch to 2D Portrait" : "Switch to 3D Stage"}
                      </button>
                      <button
                        type="button"
                        disabled={stageVrmBusy}
                        onClick={() => {
                          setStageMenuOpen(false);
                          stageVrmInputRef.current?.click();
                        }}
                        className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-slate-200 hover:bg-slate-800/80 transition disabled:opacity-50"
                      >
                        <Upload className="w-3.5 h-3.5 text-amber-400" />
                        Upload Custom .vrm / .glb
                      </button>
                      {stageHasCustomVrm && (
                        <button
                          type="button"
                          disabled={stageVrmBusy}
                          onClick={() => {
                            setStageMenuOpen(false);
                            void handleStageResetVrm();
                          }}
                          className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-rose-300 hover:bg-rose-500/15 transition disabled:opacity-50"
                        >
                          <RotateCcw className="w-3.5 h-3.5" />
                          Reset to Default Oracle
                        </button>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Animated 3D / 2D Metis Avatar Stage (Drawer only — Stage renders full-bleed backdrop) */}
      {!isStage && showPortraitBanner && activeTab === "chat" && (
        use3dAvatar ? (
          <Suspense
            fallback={
              <MetisPortraitStage
                mood={currentMood}
                compact
                statusLabel={controller.streamStatus || undefined}
                getAudioEnergy={controller.getAudioEnergy}
                className="shrink-0"
              />
            }
          >
            <Metis3DStage
              mood={currentMood}
              compact
              statusLabel={controller.streamStatus || undefined}
              getAudioEnergy={controller.getAudioEnergy}
              activeTtsEngine={controller.lastTtsEngine}
              onSwitchTo2D={() => {
                setAvatarMode("portrait");
                void metisApi.saveConfig({ avatar_mode: "portrait" }).then(() => {
                  window.dispatchEvent(new CustomEvent("metis-config-updated"));
                });
              }}
              className="shrink-0"
            />
          </Suspense>
        ) : (
          <MetisPortraitStage
            mood={currentMood}
            compact
            statusLabel={controller.streamStatus || undefined}
            getAudioEnergy={controller.getAudioEnergy}
            className="shrink-0"
          />
        )
      )}

      {noonerLatest?.ready_unplayed &&
        noonerLatest.edition &&
        noonerBannerDismissed !== noonerLatest.edition.edition_date &&
        activeTab === "chat" && (
          <div className="shrink-0 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-400/45 bg-amber-950/35 backdrop-blur-md px-3 py-2 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <Sun className="w-4 h-4 text-amber-300 shrink-0" />
              <div className="min-w-0">
                <div className="font-bold text-amber-200 truncate">The Nooner is Ready</div>
                <div className="text-[11px] text-amber-100/80 truncate">{noonerLatest.edition.headline}</div>
              </div>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                onClick={() => {
                  const edDate = noonerLatest.edition!.edition_date;
                  setActiveTab("nooner");
                  setNoonerAutoPlayNonce((n) => n + 1);
                  void metisApi.markNoonerPlayed(edDate).then((res) => setNoonerLatest(res)).catch(() => undefined);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold transition"
              >
                <Play className="w-3 h-3 fill-current" />
                Play
              </button>
              <button
                type="button"
                onClick={() => {
                  const edDate = noonerLatest.edition!.edition_date;
                  setActiveTab("nooner");
                  void metisApi.markNoonerPlayed(edDate).then((res) => setNoonerLatest(res)).catch(() => undefined);
                }}
                className="px-2 py-1 rounded-lg border border-amber-400/40 bg-amber-500/15 text-amber-100 font-semibold hover:bg-amber-500/25 transition"
              >
                View
              </button>
              <button
                type="button"
                onClick={() => setNoonerBannerDismissed(noonerLatest.edition!.edition_date)}
                title="Dismiss ready banner"
                className="p-1 rounded text-amber-200/70 hover:text-amber-100"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

      {controller.ttsError && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1 text-[11px] text-amber-200 shrink-0">
          Voice: {controller.ttsError}
        </div>
      )}

      {/* Sub-Tabs (Drawer only — Stage uses consolidated Chat-first header + More menu) */}
      {!isStage && (
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className={`inline-flex flex-nowrap items-center max-w-full overflow-x-auto rounded-lg border p-0.5 ${cls.sub} ${cls.border} ${isStage ? "text-sm" : "text-xs"} font-semibold`}>
          {(
            [
              { id: "chat", label: "Chat", title: "Live & Chat", icon: MessageSquare, badge: 0, overdue: false },
              {
                id: "nooner",
                label: "Shows",
                title: "Broadcast Studio — The Nooner, Nightcap, Sunday Roundtable & Collector's Spin",
                icon: Sun,
                badge: noonerLatest?.ready_unplayed ? 1 : 0,
                overdue: false,
              },
              {
                id: "debate",
                label: "Debate",
                title: "Two-Voice Debate Desk",
                icon: Scale,
                badge: 0,
                overdue: false,
              },
              {
                id: "tasks",
                label: "Tasks",
                title: "Tasks",
                icon: ListTodo,
                badge: controller.openTaskCount,
                overdue: overdueTaskCount > 0,
              },
              ...(IS_STANDALONE_APP
                ? []
                : [{ id: "arcade" as const, label: "Arcade", title: "Arcade", icon: Gamepad2, badge: 0, overdue: false }]),
              {
                id: "memory",
                label: "Memory",
                title: "Memory & Nudges",
                icon: Bell,
                badge: controller.unreadNudgeCount,
                overdue: false,
              },
              { id: "comms", label: "Comms", title: "Comms & Rules", icon: Mail, badge: 0, overdue: false },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                title={t.title}
                onClick={() => setActiveTab(t.id)}
                className={`inline-flex items-center whitespace-nowrap shrink-0 ${isStage ? "gap-1.5 px-3 py-1.5" : "gap-1 px-2 py-1"} rounded-md transition ${
                  active ? `border ${cls.accentSoft}` : `${cls.textMuted} hover:opacity-100`
                }`}
              >
                <Icon className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />
                <span>{t.label}</span>
                {t.badge > 0 && (
                  <span
                    className={`px-1.5 py-0 rounded-full text-[10px] font-bold tabular-nums ${
                      t.overdue
                        ? "bg-rose-500/25 text-rose-200 border border-rose-500/40"
                        : "bg-cyan-500/20 text-cyan-200"
                    }`}
                  >
                    {t.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {activeTab === "chat" && (
          <div className="flex items-center gap-1.5 min-w-0">
            <select
              value={controller.threadId ? String(controller.threadId) : ""}
              onFocus={() => void controller.refreshThreads()}
              onChange={(e) => {
                const v = e.target.value;
                if (v) void controller.selectThread(Number(v));
                else controller.resetChat();
              }}
              title="Switch Metis conversation thread"
              className={`truncate rounded-md border ${isStage ? "max-w-[260px] px-2.5 py-1.5 text-sm" : "max-w-[165px] px-2 py-1 text-[11px]"} ${cls.input}`}
            >
              <option value="">New Thread</option>
              {controller.threads.map((th) => (
                <option key={th.id} value={String(th.id)}>
                  {th.title} ({th.message_count})
                </option>
              ))}
            </select>
            {(controller.messages.length > 0 || controller.liveTurns.length > 0 || controller.threadId !== null) && (
              <button
                type="button"
                onClick={controller.resetChat}
                className={`${isStage ? "text-sm px-2.5 py-1" : "text-xs px-1.5 py-0.5"} rounded border ${cls.badge} ${cls.textMuted} hover:text-cyan-300`}
              >
                New
              </button>
            )}
            {controller.threadId !== null && (
              <button
                type="button"
                onClick={() => {
                  if (controller.threadId !== null) void controller.deleteThread(controller.threadId);
                }}
                title="Delete current thread"
                className={`p-1 rounded ${cls.textMuted} hover:text-rose-400`}
              >
                <Trash2 className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />
              </button>
            )}
          </div>
        )}
      </div>
      )}

      {statusNotice && (
        <div
          className={`px-3 py-2 rounded-lg border ${isStage ? "text-sm" : "text-xs"} shrink-0 flex items-center justify-between ${
            statusNotice.ok
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
              : "bg-rose-500/15 border-rose-500/40 text-rose-200"
          }`}
        >
          <span>{statusNotice.text}</span>
          <button type="button" onClick={() => setStatusNotice(null)}>
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Pending Approvals Banner (visible across tabs whenever pending items exist) */}
      {controller.pendingActions.length > 0 && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-2.5 space-y-2 shrink-0">
          <div className="flex items-center gap-1.5 text-xs font-bold text-amber-300">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            Pending Confirmation ({controller.pendingActions.length})
          </div>
          {controller.pendingActions.slice(0, 3).map((pa) => (
            <div
              key={pa.id}
              className="flex items-center justify-between gap-2 rounded-lg bg-slate-950/75 border border-amber-500/30 px-2.5 py-1.5 text-xs"
            >
              <div className="min-w-0">
                <div className="font-semibold text-slate-100 truncate">
                  #{pa.id} · {pa.title}
                </div>
                <div className="text-[11px] text-slate-400 truncate">{pa.summary}</div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  disabled={resolvingId === pa.id}
                  onClick={() => void handleResolveAction(pa.id, true)}
                  className="px-2 py-1 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold disabled:opacity-50"
                >
                  Approve
                </button>
                <button
                  type="button"
                  disabled={resolvingId === pa.id}
                  onClick={() => void handleResolveAction(pa.id, false)}
                  className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-50"
                >
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* TAB 1: LIVE & CHAT */}
      {activeTab === "chat" && (
        <div className="flex-1 min-h-0 flex flex-col gap-2">
          {controller.screenPeekActive && controller.screenPreviewUrl && (
            <div className={`flex items-center justify-between gap-2 rounded-lg border ${cls.border} ${cls.sub} px-2.5 py-1.5 shrink-0`}>
              <div className="flex items-center gap-2 min-w-0">
                <img
                  src={controller.screenPreviewUrl}
                  alt="Screen Peek"
                  className="h-9 w-16 object-cover rounded border border-slate-700"
                />
                <span className="text-xs text-emerald-300 font-medium truncate">
                  Screen Peek active — Metis can see your screen
                </span>
              </div>
              <button
                type="button"
                onClick={controller.stopScreenPeek}
                className="text-xs text-slate-400 hover:text-rose-300"
              >
                Stop
              </button>
            </div>
          )}

          {controller.liveError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 shrink-0">
              {controller.liveError}
            </div>
          )}

          {(controller.tabListenActive || controller.liveTranscriptChunks.length > 0 || controller.tabListenError) && (
            <div className={`shrink-0 rounded-xl border px-3 py-2 space-y-1.5 ${
              controller.tabListenError
                ? "border-rose-500/40 bg-rose-950/35"
                : "border-cyan-500/40 bg-[#081526]/78 backdrop-blur-md"
            }`}>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className={`h-2 w-2 rounded-full shrink-0 ${
                    controller.tabListenActive
                      ? "bg-cyan-400 animate-pulse"
                      : "bg-slate-500"
                  }`} />
                  <span className="font-bold text-cyan-200 truncate">
                    {controller.tabListenActive
                      ? `Listening · ${controller.tabListenSource || "Tab Audio"}`
                      : `Transcript (${controller.liveTranscriptChunks.length} segments)`}
                  </span>
                  {controller.tabListenBusy && (
                    <Loader2 className="w-3 h-3 animate-spin text-cyan-300 shrink-0" />
                  )}
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {controller.liveTranscriptChunks.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setTranscriptExpanded((v) => !v)}
                      className="text-[11px] text-slate-300 hover:text-white"
                      title={transcriptExpanded ? "Collapse transcript" : "Expand transcript"}
                    >
                      {transcriptExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                    </button>
                  )}
                  {controller.liveTranscriptChunks.length > 0 && (
                    <button
                      type="button"
                      onClick={controller.clearLiveTranscript}
                      className="text-[11px] text-slate-400 hover:text-rose-300 font-semibold"
                    >
                      Clear
                    </button>
                  )}
                  {controller.tabListenActive && (
                    <button
                      type="button"
                      onClick={() => void controller.stopTabListen()}
                      className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/40 text-rose-200 text-[10px] font-bold hover:bg-rose-500/30"
                    >
                      Stop
                    </button>
                  )}
                </div>
              </div>

              {controller.tabListenError && (
                <div className="text-[11px] text-rose-300">{controller.tabListenError}</div>
              )}

              {controller.liveTranscriptChunks.length > 0 && (
                <>
                  <div className={`${transcriptExpanded ? "max-h-36 overflow-y-auto" : "line-clamp-2"} text-xs text-slate-200 leading-relaxed select-text`}>
                    {transcriptExpanded
                      ? controller.liveTranscriptChunks.map((ch) => (
                          <div key={ch.id} className="py-0.5">
                            <span className="text-[10px] text-cyan-400/80 font-mono mr-1.5">{ch.ts}</span>
                            <span>{ch.text}</span>
                          </div>
                        ))
                      : controller.liveTranscriptText}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                    <button
                      type="button"
                      onClick={() => void handleSendChat("Summarize the live tab audio transcript concisely.")}
                      className="px-2 py-0.5 rounded-full border border-cyan-500/35 bg-cyan-500/10 text-cyan-200 text-[10.5px] font-semibold hover:bg-cyan-500/20"
                    >
                      Summarize
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleSendChat("Extract any stock tickers, price levels, or catalysts mentioned in the live tab audio transcript.")}
                      className="px-2 py-0.5 rounded-full border border-emerald-500/35 bg-emerald-500/10 text-emerald-200 text-[10.5px] font-semibold hover:bg-emerald-500/20"
                    >
                      Tickers &amp; Catalysts
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleSendChat("List any concrete action items or to-dos from the live tab audio transcript.")}
                      className="px-2 py-0.5 rounded-full border border-slate-600 bg-slate-800/70 text-slate-200 text-[10.5px] font-semibold hover:bg-slate-700"
                    >
                      To-Dos
                    </button>
                    <button
                      type="button"
                      disabled={pinningTranscript}
                      onClick={() => {
                        setPinningTranscript(true);
                        void controller
                          .pinCurrentTranscriptToNooner()
                          .then((pin) => {
                            setStatusNotice({
                              ok: true,
                              text: `Pinned "${pin.title}" to today's Nooner! Run /nooner refresh to include it.`,
                            });
                          })
                          .catch((err) => {
                            setStatusNotice({
                              ok: false,
                              text: err instanceof Error ? err.message : "Failed to pin transcript.",
                            });
                          })
                          .finally(() => setPinningTranscript(false));
                      }}
                      className="px-2 py-0.5 rounded-full border border-amber-500/40 bg-amber-500/15 text-amber-200 text-[10.5px] font-semibold hover:bg-amber-500/25 disabled:opacity-50"
                    >
                      {pinningTranscript ? "Pinning…" : "Pin to Nooner"}
                    </button>
                    <button
                      type="button"
                      disabled={capturingKey === "listen-mem"}
                      onClick={() =>
                        void handleCaptureMemory(
                          "listen-mem",
                          `Live Audio · ${controller.tabListenSource || "Tab"}`,
                          controller.liveTranscriptText,
                          "note"
                        )
                      }
                      className="px-2 py-0.5 rounded-full border border-violet-500/35 bg-violet-500/15 text-violet-200 text-[10.5px] font-semibold hover:bg-violet-500/25 disabled:opacity-50"
                    >
                      Save to Memory
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {(() => {
            const unread = controller.nudges.filter((n) => !n.read);
            if (unread.length === 0) return null;
            return (
              <div className={`rounded-xl border border-cyan-500/35 px-3 py-2 space-y-1.5 shrink-0 ${isStage ? "bg-cyan-950/35 backdrop-blur-md" : "bg-cyan-950/20"}`}>
                <div className={`flex items-center justify-between gap-2 ${isStage ? "text-sm" : "text-[11px]"}`}>
                  <span className="font-bold text-cyan-300 inline-flex items-center gap-1.5">
                    <Bell className={isStage ? "w-4 h-4" : "w-3 h-3"} />
                    Unread Nudges ({unread.length})
                  </span>
                  <div className="flex items-center gap-2.5">
                    <button
                      type="button"
                      onClick={() => setActiveTab("memory")}
                      className="text-cyan-300 hover:underline font-semibold"
                    >
                      All ({controller.nudges.length})
                    </button>
                    <button
                      type="button"
                      onClick={() => void controller.clearAllNudges()}
                      className="text-slate-400 hover:text-rose-300 font-semibold"
                    >
                      Clear
                    </button>
                  </div>
                </div>
                {unread.slice(0, 3).map((n) => {
                  const isExpanded = Boolean(expandedNudgeIds[n.id]);
                  return (
                    <div
                      key={n.id}
                      className={`flex items-start justify-between gap-2 rounded-lg bg-slate-950/65 border border-cyan-500/25 px-2.5 py-2 ${isStage ? "text-sm" : "text-[11px]"}`}
                    >
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedNudgeIds((prev) => ({ ...prev, [n.id]: !prev[n.id] }))
                        }
                        className="min-w-0 flex-1 text-left"
                        title={isExpanded ? "Collapse nudge" : "Expand full nudge"}
                      >
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-100 truncate">{n.title}</span>
                          <span className={`${isStage ? "text-xs" : "text-[10px]"} text-slate-500 shrink-0`}>
                            {fmtNudgeAgo(n.created_at)}
                          </span>
                          {isExpanded ? (
                            <ChevronUp className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          )}
                        </div>
                        <div className={`${isStage ? "text-sm" : "text-[11px]"} text-slate-300 ${isExpanded ? "mt-1.5" : "line-clamp-2"}`}>
                          {isExpanded ? (
                            <FormattedMarkdown
                              content={n.body}
                              size="compact"
                              isLight={Boolean(theme?.isLight)}
                              onNavigateHash={onNavigateMain}
                            />
                          ) : (
                            n.body
                          )}
                        </div>
                      </button>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "done")}
                          title="Mark done & clear nudge"
                          className="rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 px-1.5 py-0.5 text-[10px] font-semibold hover:bg-emerald-500/25"
                        >
                          Done
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "1h")}
                          title="Snooze 1h into Tasks"
                          className="rounded bg-amber-500/15 border border-amber-500/40 text-amber-200 px-1.5 py-0.5 text-[10px] font-semibold hover:bg-amber-500/25"
                        >
                          1h
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "tomorrow")}
                          title="Snooze to tomorrow 9am"
                          className="rounded bg-slate-900 border border-slate-700 text-slate-300 px-1.5 py-0.5 text-[10px] hover:text-white"
                        >
                          Tmrw
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            void (n.thread_id ? handleOpenNudgeThread(n) : handleAskAboutNudge(n))
                          }
                          className={`rounded bg-violet-500/25 border border-violet-500/45 text-violet-100 font-semibold ${
                            isStage ? "px-2.5 py-1 text-xs" : "px-1.5 py-0.5 text-[10px]"
                          }`}
                        >
                          {n.thread_id ? "View" : "Ask"}
                        </button>
                        {n.action_hash && !n.action_hash.startsWith("task:") && onNavigateMain && (
                          <button
                            type="button"
                            onClick={() => {
                              void controller.markNudgeRead(n.id);
                              onNavigateMain(n.action_hash);
                            }}
                            className={`${isStage ? "text-xs" : "text-[10px]"} text-cyan-300 underline`}
                          >
                            Open
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void controller.dismissNudge(n.id)}
                          title="Dismiss nudge"
                          className="p-0.5 text-slate-500 hover:text-rose-300"
                        >
                          <X className={isStage ? "w-4 h-4" : "w-3 h-3"} />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })()}

          <div
            ref={scrollContainerRef}
            onScroll={(e) => {
              const el = e.currentTarget;
              shouldAutoScrollRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
            }}
            className="flex-1 min-h-0 overflow-y-auto space-y-2.5 pr-1"
          >
            {isStage && controller.messages.length === 0 && controller.liveTurns.length === 0 && !controller.chatLoading && (
              externalAvatarStage ? (
                (() => {
                  const hr = new Date().getHours();
                  const greeting = hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening";
                  const pendingMemCount = controller.pendingMemories.length;
                  const unreadCount = controller.unreadNudgeCount;
                  const launchCards = [
                    {
                      title: "Morning Brief",
                      desc: "Tape, portfolio pulse, Briefcase alerts & open tasks",
                      icon: Sun,
                      accent: "text-amber-300",
                      border: "hover:border-amber-400/45",
                      onClick: () =>
                        void handleSendChat(
                          "Give me my Morning Brief: market tape, Alpha portfolio status, top Briefcase escalations, and open tasks."
                        ),
                    },
                    {
                      title: "Alpha Book & Antechamber",
                      desc: "Check stops, trim watches & near-entry setups",
                      icon: Compass,
                      accent: "text-emerald-300",
                      border: "hover:border-emerald-400/45",
                      onClick: () =>
                        void handleSendChat(
                          "Check my Alpha portfolio for near-stop or trim risks and list any Antechamber names near buy zone."
                        ),
                    },
                    {
                      title: "Briefcase Escalations",
                      desc: "Top theater shifts, odds movers & watch hits",
                      icon: ShieldAlert,
                      accent: "text-rose-300",
                      border: "hover:border-rose-400/45",
                      onClick: () =>
                        void handleSendChat(
                          "Summarize the top Briefcase theater escalations, convergence alerts, and active watch rule matches right now."
                        ),
                    },
                    noonerLatest?.edition
                      ? {
                          title: "Play Latest Show",
                          desc: noonerLatest.edition.headline || "Open Broadcast Shows rundown",
                          icon: Play,
                          accent: "text-cyan-300",
                          border: "hover:border-cyan-400/45",
                          onClick: () => {
                            setActiveTab("nooner");
                            setNoonerAutoPlayNonce((n) => n + 1);
                          },
                        }
                      : {
                          title: "Start a Debate",
                          desc: "Stress-test a stock thesis or geopolitical scenario",
                          icon: Scale,
                          accent: "text-rose-300",
                          border: "hover:border-rose-400/45",
                          onClick: () => setActiveTab("debate"),
                        },
                  ];
                  return (
                    <div className="h-full flex flex-col items-center justify-center px-5 py-8">
                      <div className="w-full max-w-xl space-y-5">
                        <div className="text-center space-y-1.5">
                          <h2 className="text-xl font-bold tracking-tight text-slate-100">
                            {greeting}. What are we working on?
                          </h2>
                          <div className="flex flex-wrap items-center justify-center gap-2 text-[11px] text-slate-400">
                            {controller.openTaskCount > 0 && (
                              <button
                                type="button"
                                onClick={() => setActiveTab("tasks")}
                                className="px-2 py-0.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 text-emerald-200 hover:bg-emerald-500/20 tabular-nums transition"
                              >
                                {controller.openTaskCount} open task{controller.openTaskCount === 1 ? "" : "s"}
                              </button>
                            )}
                            {pendingMemCount > 0 && (
                              <button
                                type="button"
                                onClick={() => setActiveTab("memory")}
                                className="px-2 py-0.5 rounded-full border border-amber-500/35 bg-amber-500/10 text-amber-200 hover:bg-amber-500/20 tabular-nums transition"
                              >
                                {pendingMemCount} pending memor{pendingMemCount === 1 ? "y" : "ies"}
                              </button>
                            )}
                            {unreadCount > 0 && (
                              <button
                                type="button"
                                onClick={() => setActiveTab("memory")}
                                className="px-2 py-0.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20 tabular-nums transition"
                              >
                                {unreadCount} unread nudge{unreadCount === 1 ? "" : "s"}
                              </button>
                            )}
                            {noonerLatest?.ready_unplayed && (
                              <button
                                type="button"
                                onClick={() => setActiveTab("nooner")}
                                className="px-2 py-0.5 rounded-full border border-amber-400/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25 transition"
                              >
                                Nooner ready
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                          {launchCards.map((card) => {
                            const Icon = card.icon;
                            return (
                              <button
                                key={card.title}
                                type="button"
                                disabled={controller.chatLoading}
                                onClick={card.onClick}
                                className={`text-left rounded-xl border border-slate-800/90 bg-[#091122]/85 hover:bg-slate-900/90 ${card.border} p-3.5 transition space-y-1.5 disabled:opacity-45 group`}
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-100">
                                    <Icon className={`w-3.5 h-3.5 ${card.accent} shrink-0`} />
                                    {card.title}
                                  </span>
                                  <ArrowRight className="w-3.5 h-3.5 text-slate-600 group-hover:text-cyan-300 transition shrink-0" />
                                </div>
                                <p className="text-[11px] text-slate-400 leading-snug line-clamp-2">
                                  {card.desc}
                                </p>
                              </button>
                            );
                          })}
                        </div>

                        <div className="flex flex-wrap justify-center gap-1.5">
                          {contextChips.map((chip) => (
                            <button
                              key={chip.label}
                              type="button"
                              disabled={controller.chatLoading}
                              onClick={() => void handleSendChat(chip.prompt)}
                              className="px-2.5 py-1 rounded-full border border-slate-800 bg-slate-950/70 text-slate-400 hover:text-cyan-200 hover:border-cyan-500/35 text-[11px] font-medium transition disabled:opacity-45"
                              title={chip.prompt}
                            >
                              {chip.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  );
                })()
              ) : (
                <div className="h-full flex flex-col items-center justify-end text-center px-4 pb-3">
                  <div className="flex flex-wrap justify-center gap-1.5 max-w-lg">
                    {contextChips.map((chip) => (
                      <button
                        key={chip.label}
                        type="button"
                        disabled={controller.chatLoading}
                        onClick={() => void handleSendChat(chip.prompt)}
                        className="px-3 py-1.5 rounded-full border border-cyan-500/35 bg-[#081020]/70 backdrop-blur-md text-cyan-200 text-xs font-medium hover:bg-cyan-500/20 transition disabled:opacity-45"
                        title={chip.prompt}
                      >
                        {chip.label}
                      </button>
                    ))}
                  </div>
                </div>
              )
            )}
            {(controller.messages.length > 0 || controller.liveTurns.length > 0) && (
              <>
                {controller.messages.map((m, mIdx) => {
                  const isAssistant = m.role === "assistant";
                  const prevMsg = mIdx > 0 ? controller.messages[mIdx - 1] : undefined;
                  const detectedSym = isAssistant ? inferTickerFromMessage(m, prevMsg) : null;
                  const captureTitle = isAssistant ? inferCaptureTitle(m, prevMsg, detectedSym) : "";
                  const msgKey = `msg-${m.id}`;

                  return (
                    <div
                      key={m.id}
                      className={`rounded-xl border ${isStage ? "p-3 space-y-2 backdrop-blur-md" : "p-3 space-y-2"} ${
                        m.role === "user"
                          ? `${cls.userBubble} ml-8 ${isStage ? "bg-[#0a1324]/80" : ""}`
                          : `${cls.aiBubble} mr-4 ${isStage ? "bg-[#070d1c]/78" : ""}`
                      }`}
                    >
                      <div className={`leading-relaxed select-text ${isStage ? "text-sm" : "text-[13px]"}`}>
                        {isAssistant ? (
                          <FormattedMarkdown
                            content={m.content}
                            size="drawer"
                            isLight={Boolean(theme?.isLight)}
                            onNavigateHash={onNavigateMain}
                          />
                        ) : (
                          <div className="whitespace-pre-wrap">{m.content}</div>
                        )}
                      </div>
                      {m.tool_steps && m.tool_steps.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {m.tool_steps.map((st, idx) => (
                            <span
                              key={`${st.tool}-${idx}`}
                              className={`rounded border ${isStage ? "px-2 py-0.5 text-xs" : "px-1.5 py-0.5 text-[10px]"} ${
                                st.status === "error"
                                  ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                                  : `${cls.badge} ${cls.textMuted}`
                              }`}
                              title={st.summary}
                            >
                              {st.tool}
                            </span>
                          ))}
                        </div>
                      )}
                      {m.cards && m.cards.length > 0 && (
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 pt-1">
                          {m.cards.map(renderCard)}
                        </div>
                      )}
                      {isAssistant && m.content.trim() && (
                        <div className={`flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-slate-800/60 ${isStage ? "text-xs" : "text-[10.5px]"}`}>
                          <button
                            type="button"
                            onClick={() => {
                              if (controller.speakingMessageId === msgKey && controller.ttsSpeaking) {
                                controller.stopTts();
                              } else {
                                void controller.speakText(m.content, { messageId: msgKey });
                              }
                            }}
                            title="Speak aloud using local Kokoro neural TTS"
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
                              controller.speakingMessageId === msgKey && controller.ttsSpeaking
                                ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                                : `${cls.badge} ${cls.textSecondary} hover:border-amber-400/50 hover:text-amber-200`
                            }`}
                          >
                            {controller.speakingMessageId === msgKey && controller.ttsSpeaking ? (
                              <Square className="w-3 h-3 fill-current" />
                            ) : (
                              <Volume2 className="w-3.5 h-3.5 text-amber-400" />
                            )}
                            {controller.speakingMessageId === msgKey && controller.ttsSpeaking ? "Stop" : "Speak"}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleCopyText(msgKey, m.content)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border ${cls.badge} ${cls.textSecondary} hover:brightness-125 transition`}
                          >
                            {copiedKey === msgKey ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                            {copiedKey === msgKey ? "Copied" : "Copy"}
                          </button>
                          <button
                            type="button"
                            disabled={capturingKey === `${msgKey}-todo`}
                            onClick={() => void handleCreateTodoFromMessage(`${msgKey}-todo`, m, prevMsg)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border ${cls.badge} ${cls.textSecondary} hover:border-cyan-400/60 hover:text-cyan-200 transition disabled:opacity-50`}
                            title="Create a To-Do item from this response"
                          >
                            {copiedKey === `${msgKey}-todo` ? (
                              <Check className="w-3.5 h-3.5 text-emerald-400" />
                            ) : (
                              <ListTodo className="w-3.5 h-3.5 text-cyan-400" />
                            )}
                            {copiedKey === `${msgKey}-todo` ? "Added" : "→ To-Do"}
                          </button>
                          <button
                            type="button"
                            disabled={capturingKey === `${msgKey}-pad`}
                            onClick={() => void handlePinMessageToDeskPad(`${msgKey}-pad`, m, prevMsg)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border ${cls.badge} ${cls.textSecondary} hover:border-amber-400/60 hover:text-amber-200 transition disabled:opacity-50`}
                            title="Append summary to Desk Scratchpad"
                          >
                            {copiedKey === `${msgKey}-pad` ? (
                              <Check className="w-3.5 h-3.5 text-emerald-400" />
                            ) : (
                              <StickyNote className="w-3.5 h-3.5 text-amber-400" />
                            )}
                            {copiedKey === `${msgKey}-pad` ? "Pinned" : "→ Desk Pad"}
                          </button>
                          <button
                            type="button"
                            disabled={capturingKey === `${msgKey}-mem`}
                            onClick={() =>
                              void handleCaptureMemory(
                                `${msgKey}-mem`,
                                captureTitle,
                                m.content,
                                detectedSym ? "investing_rule" : "note"
                              )
                            }
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border ${cls.badge} ${cls.textSecondary} hover:border-violet-400/60 hover:text-violet-200 transition disabled:opacity-50`}
                          >
                            <BookmarkPlus className="w-3.5 h-3.5 text-violet-400" />
                            Save to Memory
                          </button>
                          {detectedSym && (
                            <button
                              type="button"
                              disabled={capturingKey === `${msgKey}-stk`}
                              onClick={() =>
                                void handleCaptureStockNotes(
                                  `${msgKey}-stk`,
                                  detectedSym,
                                  captureTitle,
                                  m.content
                                )
                              }
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-cyan-500/40 bg-cyan-500/15 text-cyan-200 font-semibold hover:bg-cyan-500/25 transition disabled:opacity-50"
                            >
                              <FileText className="w-3.5 h-3.5" />
                              Save to {detectedSym} Notes
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleDownloadMarkdown(captureTitle, m.content)}
                            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border ${cls.badge} ${cls.textMuted} hover:text-slate-100 transition`}
                            title="Download response as Markdown (.md)"
                          >
                            <Download className="w-3.5 h-3.5" />
                            .md
                          </button>
                          {(m.timings || m.model) && (
                            <span
                              className={`ml-auto tabular-nums ${cls.textMuted} ${isStage ? "text-xs" : "text-[10px]"}`}
                              title={
                                m.timings
                                  ? `Total ${Math.round(m.timings.total_ms)}ms · LLM ${Math.round(m.timings.llm_ms)}ms (${m.timings.llm_calls} calls) · Tools ${Math.round(m.timings.tools_ms)}ms · Tools offered: ${m.timings.tools_offered} · Mode: ${m.timings.speed_mode}${m.timings.streamed ? " (streamed)" : ""}`
                                  : m.model
                              }
                            >
                              {m.timings ? (
                                <>
                                  {(m.timings.total_ms / 1000).toFixed(1)}s
                                  {m.timings.tools_count > 0 &&
                                    ` · ${m.timings.tools_count} tool${m.timings.tools_count > 1 ? "s" : ""} (${Math.round(m.timings.tools_ms)}ms)`}
                                  {m.model ? ` · ${m.model}` : ""}
                                </>
                              ) : (
                                <>
                                  {m.tool_steps && m.tool_steps.length > 0
                                    ? `${m.tool_steps.length} tool${m.tool_steps.length > 1 ? "s" : ""} · `
                                    : ""}
                                  {m.model}
                                </>
                              )}
                            </span>
                          )}
                        </div>
                      )}
                      {isAssistant && m.id === lastAssistantMsgId && m.quick_replies && m.quick_replies.length > 0 && !controller.chatLoading && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {m.quick_replies.map((qr, qIdx) => (
                            <button
                              key={qr}
                              type="button"
                              onClick={() => void handleSendChat(qr)}
                              title={`Shortcut: Alt+${qIdx + 1}`}
                              className={`inline-flex items-center gap-1.5 rounded-full border border-violet-500/40 bg-violet-500/15 text-violet-100 font-medium hover:bg-violet-500/25 hover:border-violet-400 transition ${
                                isStage ? "px-3 py-1 text-xs" : "px-2.5 py-0.5 text-[11px]"
                              }`}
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
                  );
                })}

                {controller.liveTurns.length > 0 && (
                  <div className="space-y-1.5 pt-2 border-t border-slate-800/80">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className={`${isStage ? "text-xs" : "text-[10.5px]"} uppercase tracking-wider text-emerald-400 font-bold`}>
                        Live Voice Transcript
                      </span>
                      <div className={`flex items-center gap-1.5 ${isStage ? "text-xs" : "text-[10.5px]"}`}>
                        <button
                          type="button"
                          onClick={() => {
                            const txt = controller.liveTurns
                              .map((t) => `${t.role === "user" ? "You" : "Metis"}: ${t.text}`)
                              .join("\n\n");
                            void handleCopyText("live-transcript", txt);
                          }}
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border ${cls.badge} ${cls.textSecondary}`}
                        >
                          {copiedKey === "live-transcript" ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                          {copiedKey === "live-transcript" ? "Copied" : "Copy"}
                        </button>
                        <button
                          type="button"
                          disabled={capturingKey === "live-mem"}
                          onClick={() => {
                            const txt = controller.liveTurns
                              .map((t) => `${t.role === "user" ? "You" : "Metis"}: ${t.text}`)
                              .join("\n\n");
                            void handleCaptureMemory("live-mem", "Metis Live Voice Note", txt, "note");
                          }}
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border ${cls.badge} ${cls.textSecondary}`}
                        >
                          <BookmarkPlus className="w-3 h-3 text-violet-400" />
                          Save Transcript
                        </button>
                      </div>
                    </div>
                    {controller.liveTurns.map((t) => (
                      <div
                        key={t.id}
                        className={`rounded-lg border px-3 py-2 ${
                          t.role === "user"
                            ? `${cls.userBubble} ml-8 ${isStage ? "bg-[#0a1324]/80 backdrop-blur-md" : ""}`
                            : `${cls.aiBubble} mr-4 ${isStage ? "bg-[#070d1c]/78 backdrop-blur-md" : ""}`
                        } ${isStage ? "text-lg" : "text-xs"}`}
                      >
                        <span className="font-bold mr-1.5">{t.role === "user" ? "You:" : "Metis:"}</span>
                        {t.text}
                      </div>
                    ))}
                    {controller.liveCards.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {controller.liveCards.map(renderCard)}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}

            {controller.chatLoading && (
              <div className={`rounded-xl border ${cls.border} ${isStage ? "bg-[#070d1c]/78 backdrop-blur-md p-4 space-y-2.5" : `${cls.sub} p-3 space-y-2`} mr-4`}>
                <div className={`${isStage ? "text-base" : "text-xs"} ${cls.accentText} flex items-center gap-2 font-semibold`}>
                  <Loader2 className={`${isStage ? "w-5 h-5" : "w-3.5 h-3.5"} animate-spin shrink-0`} />
                  <span>{controller.streamStatus || "Metis is thinking..."}</span>
                </div>
                {controller.streamTools.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {controller.streamTools.map((st, idx) => (
                      <span
                        key={`${st.tool}-${idx}`}
                        className={`rounded border ${isStage ? "px-2 py-0.5 text-xs" : "px-1.5 py-0.5 text-[10px]"} ${
                          st.status === "error"
                            ? "bg-rose-500/15 border-rose-500/35 text-rose-300"
                            : `${cls.badge} ${cls.textMuted}`
                        }`}
                        title={st.summary}
                      >
                        {st.tool}
                        {typeof st.duration_ms === "number" ? ` (${Math.round(st.duration_ms)}ms)` : ""}
                      </span>
                    ))}
                  </div>
                )}
                {controller.streamText && (
                  <div className={`leading-relaxed select-text ${isStage ? "text-sm" : "text-[13px]"} ${cls.textSecondary}`}>
                    <FormattedMarkdown
                      content={controller.streamText}
                      size="drawer"
                      isLight={Boolean(theme?.isLight)}
                      onNavigateHash={onNavigateMain}
                    />
                  </div>
                )}
              </div>
            )}
            {controller.chatError && (
              <div className={`rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 ${isStage ? "text-base" : "text-xs"} text-rose-300`}>
                {controller.chatError}
              </div>
            )}
            <div ref={endRef} />
          </div>

          {(controller.localAudioState !== "idle" || controller.localAudioError) && (
            <div
              className={`shrink-0 flex items-center justify-between gap-2 rounded-xl border px-3 py-2 ${isStage ? "text-sm" : "text-xs"} ${
                controller.localAudioError
                  ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                  : controller.localAudioState === "recording_memo"
                  ? "border-amber-500/45 bg-amber-500/10 text-amber-200"
                  : "border-cyan-500/45 bg-cyan-500/10 text-cyan-200"
              }`}
            >
              <span className="truncate">
                {controller.localAudioError
                  ? controller.localAudioError
                  : controller.localAudioState === "recording_memo"
                  ? "Recording private offline Voice Memo (Gemma 4)… click Stop to save to Memory."
                  : controller.localAudioState === "recording_chat"
                  ? "Recording offline Voice Message (Gemma 4)… click Stop to send."
                  : "Transcribing audio locally via Gemma 4 E4B…"}
              </span>
              {(controller.localAudioState === "recording_chat" ||
                controller.localAudioState === "recording_memo") && (
                <button
                  type="button"
                  onClick={controller.cancelLocalAudio}
                  className="text-[11px] font-semibold underline shrink-0 hover:text-rose-200"
                >
                  Cancel
                </button>
              )}
            </div>
          )}

          {/* Composer: Ultra-Minimal single-row (Stage) vs Full strip (Drawer) */}
          {!isStage ? (
            <>
              {/* App-Aware Context Strip + Saved Phrases */}
              <div className="relative shrink-0 flex items-center gap-1.5 overflow-x-auto pb-0.5">
                <MetisPhrasesPopover
                  open={phrasesOpen}
                  onClose={() => setPhrasesOpen(false)}
                  controller={controller}
                  onSelectPhrase={(prompt) => void handleSendChat(prompt)}
                  activeApp={String(controller.activeContext?.active_app || "")}
                />
                <button
                  type="button"
                  onClick={() => setPhrasesOpen((v) => !v)}
                  title="Open Saved Canned Phrases (add, edit, or 1-click send)"
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border shrink-0 text-[11px] font-semibold transition ${
                    phrasesOpen
                      ? "border-amber-400/70 bg-amber-500/20 text-amber-200"
                      : "border-slate-700 bg-slate-900/90 text-amber-300 hover:border-amber-500/50"
                  }`}
                >
                  <Zap className="w-3 h-3" />
                  Phrases
                </button>
                {contextChips.map((chip) => (
                  <button
                    key={chip.label}
                    type="button"
                    disabled={controller.chatLoading}
                    onClick={() => void handleSendChat(chip.prompt)}
                    className="px-2 py-0.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 text-cyan-200 text-[11px] font-medium whitespace-nowrap shrink-0 hover:bg-cyan-500/20 transition disabled:opacity-45"
                    title={chip.prompt}
                  >
                    {chip.label}
                  </button>
                ))}
              </div>

              {(() => {
                const liveWebAllowed = cfg?.web_search_enabled !== false;
                return (
                  <div className={`shrink-0 flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t ${cls.divider}`}>
                    <div className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950/70 p-0.5">
                      <button
                        type="button"
                        onClick={() => controller.setSpeedMode("fast")}
                        disabled={controller.chatLoading}
                        title="Fast mode: dynamic tool pruning, cached data first, low thinking budget, and live streaming"
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition text-[10.5px] ${
                          controller.speedMode === "fast"
                            ? "bg-amber-500/20 border border-amber-500/45 text-amber-200"
                            : `${cls.textMuted} border border-transparent hover:text-slate-200`
                        }`}
                      >
                        <Zap className="w-3 h-3" />
                        Fast
                      </button>
                      <button
                        type="button"
                        onClick={() => controller.setSpeedMode("web")}
                        disabled={controller.chatLoading || !liveWebAllowed}
                        title={
                          liveWebAllowed
                            ? "Fast Web: skips tool routing, runs live web search directly, and streams a cited answer"
                            : "Live web search is turned off — enable it in Comms"
                        }
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition disabled:opacity-45 disabled:cursor-not-allowed text-[10.5px] ${
                          controller.speedMode === "web"
                            ? "bg-cyan-500/20 border border-cyan-500/45 text-cyan-200"
                            : `${cls.textMuted} border border-transparent hover:text-slate-200`
                        }`}
                      >
                        <Globe className="w-3 h-3" />
                        Fast Web
                      </button>
                      <button
                        type="button"
                        onClick={() => controller.setSpeedMode("deep")}
                        disabled={controller.chatLoading}
                        title="Deep mode: exposes all Metis tools, live catalyst/extended quotes, and full reasoning budget"
                        className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition text-[10.5px] ${
                          controller.speedMode === "deep"
                            ? "bg-violet-500/20 border border-violet-500/45 text-violet-200"
                            : `${cls.textMuted} border border-transparent hover:text-slate-200`
                        }`}
                      >
                        <Sparkles className="w-3 h-3" />
                        Deep
                      </button>
                    </div>

                    <div className="inline-flex items-center gap-0.5 rounded-lg border border-slate-800 bg-slate-950/70 p-0.5" title="Reply length style">
                      <button
                        type="button"
                        onClick={() => controller.setReplyStyle("crisp")}
                        className={`px-2 py-0.5 rounded-md text-[10.5px] font-semibold transition ${
                          controller.replyStyle === "crisp"
                            ? "bg-emerald-500/20 border border-emerald-500/45 text-emerald-200"
                            : `${cls.textMuted} border border-transparent hover:text-slate-200`
                        }`}
                      >
                        Crisp
                      </button>
                      <button
                        type="button"
                        onClick={() => controller.setReplyStyle("detailed")}
                        className={`px-2 py-0.5 rounded-md text-[10.5px] font-semibold transition ${
                          controller.replyStyle === "detailed"
                            ? "bg-violet-500/20 border border-violet-500/45 text-violet-200"
                            : `${cls.textMuted} border border-transparent hover:text-slate-200`
                        }`}
                      >
                        Detailed
                      </button>
                    </div>
                  </div>
                );
              })()}
            </>
          ) : null}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSendChat();
            }}
            className={`relative shrink-0 flex items-end gap-1.5 ${
              isStage ? `rounded-xl border ${cls.border} bg-[#070d1c]/80 backdrop-blur-md p-1.5` : "pt-1"
            }`}
          >
            {isStage && (
              <MetisPhrasesPopover
                open={phrasesOpen}
                onClose={() => setPhrasesOpen(false)}
                controller={controller}
                onSelectPhrase={(prompt) => void handleSendChat(prompt)}
                activeApp={String(controller.activeContext?.active_app || "")}
              />
            )}

            {slashMatches.length > 0 && (
              <div className="absolute bottom-full left-0 right-0 mb-1.5 z-30 rounded-xl border border-slate-700 bg-[#0d1424] shadow-2xl p-2 space-y-1">
                <div className="px-1.5 text-[10px] font-bold uppercase tracking-wider text-cyan-300 flex items-center gap-1">
                  <Terminal className="w-3 h-3" />
                  Slash Commands (Zero-LLM · Tab/Enter to pick)
                </div>
                {slashMatches.map((sc, idx) => (
                  <button
                    key={sc.cmd}
                    type="button"
                    onMouseDown={(ev) => {
                      ev.preventDefault();
                      setChatInput(sc.insertPrefix);
                      chatTextareaRef.current?.focus();
                    }}
                    className={`w-full flex items-center justify-between gap-2 text-left rounded-lg px-2 py-1 text-xs transition ${
                      idx === slashIndex ? "bg-cyan-500/20 text-cyan-100" : "hover:bg-slate-800/80 text-slate-200"
                    }`}
                  >
                    <div className="min-w-0 truncate">
                      <span className="font-mono font-bold text-cyan-300 mr-2">{sc.cmd}</span>
                      <span className="text-[11px] text-slate-400">{sc.description}</span>
                    </div>
                    <span className="text-[10px] font-mono text-slate-500 shrink-0 hidden sm:inline">
                      {sc.example}
                    </span>
                  </button>
                ))}
              </div>
            )}

            {isStage && (
              <div ref={composerToolsRef} className="relative shrink-0 flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setComposerToolsOpen((v) => !v)}
                  title="Tools: Mode (Fast/Web/Deep), Style, Phrases & Voice Memo"
                  className={`p-2 rounded-lg border transition ${
                    composerToolsOpen ? cls.accentSoft : `${cls.badge} ${cls.textSecondary} hover:text-white`
                  }`}
                >
                  <Plus className={`w-4 h-4 transition-transform ${composerToolsOpen ? "rotate-45" : ""}`} />
                </button>
                {controller.speedMode !== "fast" && (
                  <button
                    type="button"
                    onClick={() => setComposerToolsOpen(true)}
                    title={`Active mode: ${controller.speedMode}. Click to change.`}
                    className={`px-1.5 py-0.5 rounded-md border text-[10px] font-bold uppercase ${
                      controller.speedMode === "web"
                        ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                        : "bg-violet-500/20 border-violet-500/45 text-violet-200"
                    }`}
                  >
                    {controller.speedMode === "web" ? "Web" : "Deep"}
                  </button>
                )}
                {composerToolsOpen && (() => {
                  const liveWebAllowed = cfg?.web_search_enabled !== false;
                  return (
                    <div className={`absolute bottom-full left-0 mb-2 z-40 w-64 rounded-xl border ${cls.border} bg-[#0b1220] shadow-2xl p-2.5 space-y-2.5 text-xs`}>
                      <div className="space-y-1">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Mode</div>
                        <div className="grid grid-cols-3 gap-1">
                          <button
                            type="button"
                            onClick={() => controller.setSpeedMode("fast")}
                            className={`inline-flex items-center justify-center gap-1 rounded-lg px-2 py-1.5 font-semibold border transition ${
                              controller.speedMode === "fast"
                                ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                                : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                            }`}
                          >
                            <Zap className="w-3 h-3" /> Fast
                          </button>
                          <button
                            type="button"
                            disabled={!liveWebAllowed}
                            onClick={() => controller.setSpeedMode("web")}
                            className={`inline-flex items-center justify-center gap-1 rounded-lg px-2 py-1.5 font-semibold border transition disabled:opacity-40 ${
                              controller.speedMode === "web"
                                ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                                : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                            }`}
                          >
                            <Globe className="w-3 h-3" /> Web
                          </button>
                          <button
                            type="button"
                            onClick={() => controller.setSpeedMode("deep")}
                            className={`inline-flex items-center justify-center gap-1 rounded-lg px-2 py-1.5 font-semibold border transition ${
                              controller.speedMode === "deep"
                                ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                                : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                            }`}
                          >
                            <Sparkles className="w-3 h-3" /> Deep
                          </button>
                        </div>
                      </div>

                      <div className="space-y-1">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">Reply Style</div>
                        <div className="grid grid-cols-2 gap-1">
                          <button
                            type="button"
                            onClick={() => controller.setReplyStyle("crisp")}
                            className={`rounded-lg px-2 py-1.5 font-semibold border transition ${
                              controller.replyStyle === "crisp"
                                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                                : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                            }`}
                          >
                            Crisp
                          </button>
                          <button
                            type="button"
                            onClick={() => controller.setReplyStyle("detailed")}
                            className={`rounded-lg px-2 py-1.5 font-semibold border transition ${
                              controller.replyStyle === "detailed"
                                ? "bg-violet-500/20 border-violet-500/45 text-violet-200"
                                : "border-slate-800 bg-slate-900/70 text-slate-300 hover:text-white"
                            }`}
                          >
                            Detailed
                          </button>
                        </div>
                      </div>

                      <div className="pt-1.5 border-t border-slate-800 space-y-1">
                        <button
                          type="button"
                          onClick={() => {
                            setComposerToolsOpen(false);
                            setPhrasesOpen(true);
                          }}
                          className="w-full flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-amber-200 hover:bg-slate-800/80 transition font-medium"
                        >
                          <Zap className="w-3.5 h-3.5 text-amber-400" />
                          Saved Phrases
                        </button>
                        <button
                          type="button"
                          disabled={controller.chatLoading || controller.localAudioState === "processing"}
                          onClick={() => {
                            setComposerToolsOpen(false);
                            void controller.toggleLocalAudio("memo").then((res) => {
                              if (res?.mode === "memo" && res.memory) {
                                setStatusNotice({
                                  ok: true,
                                  text: `Saved offline voice memo (${res.audio_model}): "${res.memory.title}"`,
                                });
                              }
                            });
                          }}
                          className="w-full flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-slate-200 hover:bg-slate-800/80 transition font-medium disabled:opacity-40"
                        >
                          <BookmarkPlus className="w-3.5 h-3.5 text-amber-400" />
                          {controller.localAudioState === "recording_memo" ? "Stop Voice Memo" : "Record Voice Memo"}
                        </button>
                      </div>
                    </div>
                  );
                })()}
              </div>
            )}

            <textarea
              ref={chatTextareaRef}
              rows={isStage ? 1 : 2}
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => {
                if (slashMatches.length > 0) {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setSlashIndex((i) => (i + 1) % slashMatches.length);
                    return;
                  }
                  if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setSlashIndex((i) => (i - 1 + slashMatches.length) % slashMatches.length);
                    return;
                  }
                  if (e.key === "Tab") {
                    e.preventDefault();
                    const picked = slashMatches[slashIndex] ?? slashMatches[0];
                    if (picked) setChatInput(picked.insertPrefix);
                    return;
                  }
                }
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  void handleSendChat();
                }
              }}
              placeholder={
                liveActive
                  ? "Type a note into Live Voice... (Enter to send)"
                  : controller.speedMode === "web"
                    ? "Search the live web with Metis... (Enter to send)"
                    : "Ask Metis or type /todo, /remind, /timer, /pad, /go..."
              }
              className={
                isStage
                  ? `flex-1 min-w-0 resize-none bg-transparent border-0 px-2 py-1.5 text-sm leading-5 focus:outline-none select-text overflow-y-auto ${cls.textPrimary} placeholder:text-slate-500`
                  : `flex-1 min-w-0 resize-none rounded-xl border p-2.5 focus:outline-none select-text text-xs ${cls.input}`
              }
              style={isStage ? { maxHeight: "104px" } : undefined}
            />
            <button
              type="button"
              disabled={controller.chatLoading || controller.localAudioState === "processing"}
              onClick={() => void controller.toggleLocalAudio("chat")}
              title="Offline voice message via Local Gemma 4 E4B Audio (100% local)"
              className={`${isStage ? "p-2 rounded-lg" : "p-3 rounded-xl"} border disabled:opacity-45 font-bold shrink-0 transition ${
                controller.localAudioState === "recording_chat"
                  ? "bg-rose-500 border-rose-400 text-slate-950 animate-pulse"
                  : `${cls.badge} ${cls.textSecondary} hover:border-cyan-400/60 hover:text-cyan-200`
              }`}
            >
              {controller.localAudioState === "recording_chat" ? (
                <Square className="w-4 h-4" />
              ) : (
                <Mic className="w-4 h-4" />
              )}
            </button>
            {!isStage && (
              <button
                type="button"
                disabled={controller.chatLoading || controller.localAudioState === "processing"}
                onClick={() => {
                  void controller.toggleLocalAudio("memo").then((res) => {
                    if (res?.mode === "memo" && res.memory) {
                      setStatusNotice({
                        ok: true,
                        text: `Saved offline voice memo (${res.audio_model}): "${res.memory.title}"`,
                      });
                    }
                  });
                }}
                title="Record private offline Voice Memo into Metis Memory (Gemma 4 E4B)"
                className={`p-3 rounded-xl border disabled:opacity-45 font-bold shrink-0 transition ${
                  controller.localAudioState === "recording_memo"
                    ? "bg-amber-400 border-amber-300 text-slate-950 animate-pulse"
                    : `${cls.badge} ${cls.textSecondary} hover:border-amber-400/60 hover:text-amber-200`
                }`}
              >
                {controller.localAudioState === "recording_memo" ? (
                  <Square className="w-4 h-4" />
                ) : (
                  <BookmarkPlus className="w-4 h-4" />
                )}
              </button>
            )}
            <button
              type="submit"
              disabled={controller.chatLoading || !chatInput.trim()}
              className={`${isStage ? "p-2 rounded-lg" : "p-3 rounded-xl"} disabled:opacity-45 font-bold shrink-0 transition ${cls.accentBtn}`}
              title="Send message"
            >
              <Send className="w-4 h-4" />
            </button>
          </form>
        </div>
      )}

      {/* BROADCAST STUDIO DECK (Nooner, Nightcap, Sunday Roundtable, Collector's Spin) */}
      {activeTab === "nooner" && (
        <MetisNoonerDeck
          controller={controller}
          latest={noonerLatest}
          onUpdateLatest={setNoonerLatest}
          onBackToChat={() => setActiveTab("chat")}
          onAskAboutChapter={(prompt) => {
            setActiveTab("chat");
            void handleSendChat(prompt);
          }}
          onNavigateMain={onNavigateMain}
          autoPlayNonce={noonerAutoPlayNonce}
          isStage={isStage}
          initialShowId={requestedShow?.showId ?? null}
          showSeq={requestedShow?.seq ?? 0}
          onActiveBroadcastChange={onBroadcastEditionChange}
        />
      )}

      {/* TWO-VOICE DEBATE DESK */}
      {activeTab === "debate" && (
        <MetisDebateDeck
          controller={controller}
          onBackToChat={() => setActiveTab("chat")}
          onStageStateChange={onDebateStageChange}
          externalAvatarStage={externalAvatarStage}
          isStage={isStage}
          prefill={debatePrefill}
        />
      )}

      {/* TAB 2: TASKS & REMINDERS */}
      {activeTab === "tasks" && (
        <MetisTasksTab controller={controller} isStage={isStage} cls={cls} />
      )}

      {/* TAB 3: GAMING & ARCADE */}
      {!IS_STANDALONE_APP && activeTab === "arcade" && (
        <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
          {/* Interactive Arcade */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-3`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Trophy className="w-4 h-4 text-amber-400" />
                <span className={`font-bold ${cls.textPrimary} ${isStage ? "text-lg" : "text-xs"}`}>
                  Metis Interactive Arcade
                </span>
              </div>
              <select
                value={arcadeTopic}
                onChange={(e) => setArcadeTopic(e.target.value)}
                className={`px-2.5 py-1.5 rounded-lg border ${isStage ? "text-sm" : "text-xs"} ${cls.input}`}
              >
                {["General", "Markets", "Sports", "Gaming", "Science", "History"].map((t) => (
                  <option key={t} value={t}>
                    Topic: {t}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {(
                [
                  { mode: "trivia_duel", label: "Trivia Duel" },
                  { mode: "twenty_questions", label: "20 Questions" },
                  { mode: "tactical_riddle", label: "Riddles" },
                  { mode: "parlor_hint", label: "Parlor Coach" },
                ] as const
              ).map((m) => (
                <button
                  key={m.mode}
                  type="button"
                  disabled={arcadeBusy}
                  onClick={() => void handleArcadeCall("start", m.mode)}
                  className={`px-3 py-2 rounded-lg border ${isStage ? "text-sm" : "text-xs"} font-semibold transition ${
                    controller.activeGame?.mode === m.mode
                      ? cls.accentSoft
                      : `${cls.badge} ${cls.textSecondary} hover:brightness-125`
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {controller.activeGame ? (
              <div className={`rounded-lg border ${cls.border} bg-slate-950/60 p-3 space-y-2.5`}>
                <div className={`flex items-center justify-between ${isStage ? "text-sm" : "text-xs"}`}>
                  <span className="font-bold text-amber-300 uppercase">
                    {controller.activeGame.mode.replace("_", " ")} · Round {controller.activeGame.round_num}
                  </span>
                  <span className="font-mono font-bold text-slate-200">
                    You {controller.activeGame.score_user} – {controller.activeGame.score_metis} Metis
                  </span>
                </div>
                {controller.activeGame.last_feedback && (
                  <div className={`${isStage ? "text-sm" : "text-xs"} text-emerald-300`}>{controller.activeGame.last_feedback}</div>
                )}
                <div className={`${isStage ? "text-lg" : "text-sm"} font-medium ${cls.textPrimary}`}>
                  {controller.activeGame.prompt_text}
                </div>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (arcadeInput.trim()) void handleArcadeCall("respond");
                  }}
                  className="flex flex-wrap items-center gap-2"
                >
                  <input
                    type="text"
                    value={arcadeInput}
                    onChange={(e) => setArcadeInput(e.target.value)}
                    placeholder="Your answer or guess..."
                    className={`flex-1 min-w-[160px] px-3 py-2 rounded-lg border ${isStage ? "text-base" : "text-xs"} select-text ${cls.input}`}
                  />
                  <button
                    type="submit"
                    disabled={arcadeBusy || !arcadeInput.trim()}
                    className={`px-3.5 py-2 rounded-lg ${isStage ? "text-sm" : "text-xs"} font-bold disabled:opacity-50 ${cls.accentBtn}`}
                  >
                    Submit
                  </button>
                  <button
                    type="button"
                    disabled={arcadeBusy}
                    onClick={() => void handleArcadeCall("hint")}
                    className={`inline-flex items-center gap-1 px-2.5 py-2 rounded-lg border ${isStage ? "text-sm" : "text-xs"} ${cls.badge}`}
                  >
                    <HelpCircle className="w-3.5 h-3.5" /> Hint
                  </button>
                  <button
                    type="button"
                    disabled={arcadeBusy}
                    onClick={() => void handleArcadeCall("end")}
                    className={`px-2.5 py-2 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 ${isStage ? "text-sm" : "text-xs"}`}
                  >
                    End
                  </button>
                </form>
              </div>
            ) : (
              <div className={`${isStage ? "text-sm" : "text-xs"} text-slate-400`}>
                Pick a game above or say &ldquo;Metis, let&apos;s play Trivia Duel&rdquo;.
              </div>
            )}

            {arcadeMsg && <div className={`${isStage ? "text-sm" : "text-xs"} text-cyan-300`}>{arcadeMsg}</div>}
          </div>

          {/* Hands-Free Sidequest Co-Pilot */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-2.5`}>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Compass className="w-4 h-4 text-amber-400" />
                <span className={`font-bold ${cls.textPrimary} ${isStage ? "text-lg" : "text-xs"}`}>
                  Sidequest Hands-Free Co-Pilot
                </span>
              </div>
              <button
                type="button"
                onClick={() => {
                  if (controller.screenPeekActive) controller.stopScreenPeek();
                  else void controller.startScreenPeek();
                }}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border ${isStage ? "text-sm" : "text-xs"} font-semibold ${
                  controller.screenPeekActive
                    ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                    : cls.badge
                }`}
              >
                <Monitor className="w-3.5 h-3.5" />
                {controller.screenPeekActive ? "Screen Peek ON" : "Share Game Screen"}
              </button>
            </div>
            <p className={`${isStage ? "text-sm" : "text-xs"} text-slate-400`}>
              While gaming on Monitor 1, say &ldquo;Metis, find nearest copper ore on Sidequest&rdquo; or ask right here to focus pins on Monitor 2.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const q = sidequestQuery.trim();
                if (!q) return;
                setSidequestQuery("");
                setActiveTab("chat");
                void controller.sendChat(
                  `In my active Sidequest game, help me with "${q}" spoiler-free and highlight matching pins on Monitor 2.`
                );
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                value={sidequestQuery}
                onChange={(e) => setSidequestQuery(e.target.value)}
                placeholder="Search Sidequest resource, quest, or crafting recipe..."
                className={`flex-1 px-3 py-2 rounded-lg border ${isStage ? "text-base" : "text-xs"} select-text ${cls.input}`}
              />
              <button type="submit" className={`px-3.5 py-2 rounded-lg ${isStage ? "text-sm" : "text-xs"} font-bold ${cls.accentBtn}`}>
                Ask &amp; Focus
              </button>
            </form>
          </div>
        </div>
      )}

      {/* TAB 3: MEMORY & NUDGES */}
      {activeTab === "memory" && (
        <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
          {/* Proactive Nudges */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className={`${isStage ? "text-base" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                <Bell className={`${isStage ? "w-4 h-4" : "w-3.5 h-3.5"} text-cyan-400`} />
                Proactive Briefings &amp; Nudges ({controller.nudges.length})
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  disabled={briefingBusy !== null}
                  onClick={async () => {
                    setBriefingBusy("morning");
                    try {
                      await metisApi.runBriefing("morning");
                      await controller.refreshState();
                    } finally {
                      setBriefingBusy(null);
                    }
                  }}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border ${isStage ? "text-xs" : "text-[11px]"} font-semibold ${cls.badge}`}
                >
                  <Sun className={`w-3.5 h-3.5 text-amber-300 ${briefingBusy === "morning" ? "animate-spin" : ""}`} />
                  Morning Brief
                </button>
                <button
                  type="button"
                  disabled={briefingBusy !== null}
                  onClick={async () => {
                    setBriefingBusy("day_wrap");
                    try {
                      await metisApi.runBriefing("day_wrap");
                      await controller.refreshState();
                    } finally {
                      setBriefingBusy(null);
                    }
                  }}
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border ${isStage ? "text-xs" : "text-[11px]"} font-semibold ${cls.badge}`}
                >
                  <Moon className={`w-3.5 h-3.5 text-cyan-300 ${briefingBusy === "day_wrap" ? "animate-spin" : ""}`} />
                  Day Wrap
                </button>
                {controller.unreadNudgeCount > 0 && (
                  <button
                    type="button"
                    onClick={() => void controller.markAllNudgesRead()}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 ${isStage ? "text-xs" : "text-[11px]"}`}
                  >
                    <Check className="w-3.5 h-3.5" /> Read All
                  </button>
                )}
                {controller.nudges.some((n) => n.read) && (
                  <button
                    type="button"
                    onClick={() => void controller.clearReadNudges()}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-700 bg-slate-900/70 text-slate-300 hover:text-white ${isStage ? "text-xs" : "text-[11px]"}`}
                  >
                    Clear Read
                  </button>
                )}
                {controller.nudges.length > 0 && (
                  <button
                    type="button"
                    onClick={() => void controller.clearAllNudges()}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border border-rose-500/35 bg-rose-500/10 text-rose-200 hover:bg-rose-500/20 ${isStage ? "text-xs" : "text-[11px]"}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" /> Clear All
                  </button>
                )}
              </div>
            </div>

            {controller.nudges.length === 0 ? (
              <div className={`${isStage ? "text-sm" : "text-xs"} text-slate-400`}>
                No active nudges. Trigger Morning Brief or Day Wrap above, or say &ldquo;Good morning, Metis&rdquo; / &ldquo;How was our day, Metis?&rdquo;.
              </div>
            ) : (
              <div className={`space-y-2 ${isStage ? "max-h-80" : "max-h-56"} overflow-y-auto pr-1`}>
                {controller.nudges.map((n) => (
                  <div
                    key={n.id}
                    className={`rounded-lg border px-3 py-2.5 ${isStage ? "text-sm" : "text-xs"} ${
                      n.read
                        ? "border-slate-800 bg-slate-950/40 text-slate-300"
                        : n.severity === "high"
                        ? "border-amber-500/45 bg-amber-950/20 text-slate-100"
                        : "border-cyan-500/40 bg-cyan-950/25 text-slate-100"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className={`px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 ${isStage ? "text-xs" : "text-[10px]"} font-semibold text-slate-300`}>
                            {NUDGE_CAT_LABELS[n.category] || n.category}
                          </span>
                          <span className={`font-semibold ${isStage ? "text-base" : "text-xs"}`}>{n.title}</span>
                          <span className={`${isStage ? "text-xs" : "text-[10px]"} text-slate-500`}>{fmtNudgeAgo(n.created_at)}</span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        {n.thread_id && (
                          <button
                            type="button"
                            onClick={() => void handleOpenNudgeThread(n)}
                            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 ${isStage ? "text-xs" : "text-[10.5px]"} font-semibold`}
                          >
                            <ExternalLink className="w-3 h-3" />
                            View Analysis
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void handleAskAboutNudge(n)}
                          className={`px-2 py-0.5 rounded bg-violet-500/20 border border-violet-500/40 text-violet-200 ${isStage ? "text-xs" : "text-[10.5px]"} font-semibold`}
                        >
                          {n.thread_id ? "Re-Ask" : "Ask Metis"}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleCopyText(`nudge-${n.id}`, `${n.title}\n${n.body}`)}
                          title="Copy nudge text"
                          className={`p-1 rounded border ${cls.badge} ${cls.textMuted} hover:text-slate-100`}
                        >
                          {copiedKey === `nudge-${n.id}` ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "done")}
                          className={`px-1.5 py-0.5 rounded border border-emerald-500/40 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25 ${
                            isStage ? "text-xs" : "text-[10px]"
                          } font-semibold`}
                        >
                          Done
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "1h")}
                          className={`px-1.5 py-0.5 rounded border border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25 ${
                            isStage ? "text-xs" : "text-[10px]"
                          } font-semibold`}
                        >
                          Snooze 1h
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleTaskNudgeAction(n.id, n.action_hash || "", "tomorrow")}
                          className={`px-1.5 py-0.5 rounded border border-slate-700 bg-slate-900/70 text-slate-300 hover:text-white ${
                            isStage ? "text-xs" : "text-[10px]"
                          }`}
                        >
                          Tmrw
                        </button>
                        {n.action_hash && onNavigateMain && !n.action_hash.startsWith("task:") && (
                          <button
                            type="button"
                            onClick={() => {
                              void controller.markNudgeRead(n.id);
                              onNavigateMain(n.action_hash);
                            }}
                            className={`${isStage ? "text-xs" : "text-[10.5px]"} text-cyan-300 underline`}
                          >
                            Open
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => void controller.dismissNudge(n.id)}
                          title="Dismiss nudge"
                          className="p-0.5 text-slate-500 hover:text-rose-400"
                        >
                          <X className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />
                        </button>
                      </div>
                    </div>
                    <div className={`${isStage ? "text-sm" : "text-[11px]"} text-slate-300 mt-1.5`}>{n.body}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Auto-Memory Pending Review Inbox */}
          {(controller.pendingMemories || []).length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3.5 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-amber-200 flex items-center gap-1.5`}>
                  <Sparkles className="w-3.5 h-3.5" />
                  Metis Learned ({controller.pendingMemories.length}) — Review Needed
                </div>
                <span className="text-[10px] text-amber-300/80">High-stakes rules &amp; decisions</span>
              </div>
              <div className="space-y-1.5">
                {controller.pendingMemories.map((pm) => (
                  <div
                    key={pm.id}
                    className="rounded-lg border border-amber-500/30 bg-slate-950/75 px-3 py-2 text-xs flex flex-col gap-1.5"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[10px] font-semibold">
                        {pm.category}
                      </span>
                      <span className="font-semibold text-slate-100">{pm.title}</span>
                      {pm.review_at && (
                        <span className="text-[10px] font-mono text-cyan-300">review {pm.review_at}</span>
                      )}
                      {pm.contradicts_id ? (
                        <span className="text-[10px] text-rose-300">updates #{pm.contradicts_id}</span>
                      ) : null}
                    </div>
                    <p className="text-slate-300 text-[11px]">{pm.content}</p>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => void controller.approvePendingMemory(pm.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 border border-emerald-500/45 text-emerald-200 text-[10.5px] font-semibold hover:bg-emerald-500/30"
                      >
                        <Check className="w-3 h-3" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => void controller.dismissPendingMemory(pm.id)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300 text-[10.5px] hover:text-rose-300"
                      >
                        <X className="w-3 h-3" />
                        Forget
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Decision Journal Due Check-Ins */}
          {(controller.dueDecisions || []).length > 0 && (
            <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-3.5 space-y-2">
              <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-cyan-200`}>
                Decision Check-Ins Due ({controller.dueDecisions.length})
              </div>
              <div className="space-y-1.5">
                {controller.dueDecisions.map((d) => (
                  <div
                    key={d.id}
                    className="flex items-start justify-between gap-2 rounded-lg border border-cyan-500/25 bg-slate-950/70 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-100">
                        {d.title}{" "}
                        <span className="font-mono text-[10px] text-cyan-300">due {d.review_at}</span>
                      </div>
                      <p className="text-[11px] text-slate-300 mt-0.5">{d.content}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void controller.markDecisionReviewed(d.id)}
                      className="shrink-0 px-2 py-1 rounded bg-cyan-500/20 border border-cyan-500/45 text-cyan-200 text-[10.5px] font-semibold hover:bg-cyan-500/30"
                    >
                      Mark Reviewed
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Long-Term Mentor Memory */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className={`${isStage ? "text-base" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                <BookmarkPlus className={`${isStage ? "w-4 h-4" : "w-3.5 h-3.5"} text-violet-400`} />
                Mentor Long-Term Memory ({controller.memories.length})
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={consolidatingMem}
                  onClick={() => {
                    setConsolidatingMem(true);
                    setStatusNotice(null);
                    void controller
                      .consolidateMemories(false)
                      .then((r) => {
                        setStatusNotice({
                          ok: Boolean(r.ok),
                          text: r.summary || `Auto-memory: ${r.auto_saved} saved, ${r.staged} staged.`,
                        });
                      })
                      .catch((err) => {
                        setStatusNotice({
                          ok: false,
                          text: err instanceof Error ? err.message : "Consolidation failed.",
                        });
                      })
                      .finally(() => setConsolidatingMem(false));
                  }}
                  className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border border-cyan-500/40 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-45 ${isStage ? "text-xs" : "text-[10.5px]"} font-semibold`}
                  title="Extract durable memories from recent chats via local Gemma 4"
                >
                  {consolidatingMem ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                  Consolidate Now
                </button>
                {editingMemId !== null && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditingMemId(null);
                      setMemTitle("");
                      setMemContent("");
                    }}
                    className={`${isStage ? "text-xs" : "text-[11px]"} text-slate-400 hover:text-slate-200`}
                  >
                    Cancel Edit
                  </button>
                )}
              </div>
            </div>
            <form onSubmit={handleSaveMemory} className={`grid grid-cols-1 sm:grid-cols-3 gap-2 ${isStage ? "text-sm" : "text-xs"}`}>
              <select
                value={memCat}
                onChange={(e) => setMemCat(e.target.value)}
                className={`px-2.5 py-1.5 rounded-lg border ${cls.input}`}
              >
                {MEMORY_CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={memTitle}
                onChange={(e) => setMemTitle(e.target.value)}
                placeholder="Rule / Fact Title"
                className={`sm:col-span-2 px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
              />
              <input
                type="text"
                value={memContent}
                onChange={(e) => setMemContent(e.target.value)}
                placeholder="What should Metis always remember & enforce?"
                className={`sm:col-span-2 px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
              />
              <button
                type="submit"
                disabled={memBusy || !memTitle.trim() || !memContent.trim()}
                className={`inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg font-bold disabled:opacity-45 ${cls.accentBtn}`}
              >
                {editingMemId !== null ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                {editingMemId !== null ? "Update Memory" : "Save Memory"}
              </button>
            </form>

            <div className="space-y-1.5">
              {controller.memories.map((m) => (
                <div
                  key={m.id}
                  className={`flex items-start justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/55 px-3 py-2.5 ${isStage ? "text-sm" : "text-xs"}`}
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className={`${isStage ? "text-xs" : "text-[10px]"} font-mono text-slate-500`}>#{m.id}</span>
                      <span className={`px-1.5 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-violet-200 ${isStage ? "text-xs" : "text-[10px]"} font-semibold`}>
                        {m.category}
                      </span>
                      {m.source === "auto" && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/30 text-cyan-200 text-[9.5px] font-semibold">
                          Auto
                        </span>
                      )}
                      {m.entity_tags &&
                        m.entity_tags
                          .split(",")
                          .filter(Boolean)
                          .slice(0, 3)
                          .map((tg) => (
                            <span
                              key={tg}
                              className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[9.5px]"
                            >
                              {tg}
                            </span>
                          ))}
                      <span className={`font-semibold text-slate-100 truncate ${isStage ? "text-base" : "text-xs"}`}>{m.title}</span>
                    </div>
                    <div className={`${isStage ? "text-sm" : "text-xs"} text-slate-300 mt-1`}>
                      <FormattedMarkdown
                        content={m.content}
                        size="compact"
                        isLight={Boolean(theme?.isLight)}
                        onNavigateHash={onNavigateMain}
                      />
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleStartEditMemory(m)}
                      className="p-1 text-slate-500 hover:text-cyan-300"
                      title="Edit memory"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleTogglePinMemory(m)}
                      className={`px-2 py-0.5 rounded border ${isStage ? "text-xs" : "text-[10px]"} ${
                        m.pinned ? "border-cyan-500/40 text-cyan-300" : "border-slate-700 text-slate-500"
                      }`}
                    >
                      {m.pinned ? "Pinned" : "Pin"}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteMemory(m.id)}
                      className="p-1 text-slate-500 hover:text-rose-400"
                      title="Delete memory"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: COMMS & RULES */}
      {activeTab === "comms" && (
        <div className={`flex-1 min-h-0 overflow-y-auto space-y-3 pr-1 ${isStage ? "text-sm" : "text-xs"}`}>
          {/* Voice & Alerts */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
            <div className="font-bold text-slate-100 flex items-center gap-1.5">
              <Volume2 className="w-3.5 h-3.5 text-cyan-400" />
              Voice, Auto-Sleep &amp; Quiet Hours
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Gemini Live Voice (Cloud)</span>
                <select
                  value={voiceVal}
                  onChange={(e) => setVoiceVal(e.target.value)}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                >
                  {["Aoede", "Puck", "Charon", "Kore", "Fenrir"].map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Silence Auto-Sleep (sec)</span>
                <input
                  type="number"
                  min={15}
                  max={300}
                  value={autoSleepSec}
                  onChange={(e) => setAutoSleepSec(Math.max(15, Math.min(300, Number(e.target.value))))}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                />
              </label>
              <div className="grid grid-cols-2 gap-1.5">
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400 block">Quiet Start (ET)</span>
                  <input
                    type="number"
                    min={0}
                    max={23}
                    value={quietStart}
                    onChange={(e) => setQuietStart(Number(e.target.value))}
                    className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[11px] text-slate-400 block">Quiet End (ET)</span>
                  <input
                    type="number"
                    min={0}
                    max={23}
                    value={quietEnd}
                    onChange={(e) => setQuietEnd(Number(e.target.value))}
                    className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                  />
                </label>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Morning Brief Hour (ET)</span>
                <input
                  type="number"
                  min={0}
                  max={23}
                  value={morningHour}
                  onChange={(e) => setMorningHour(Math.max(0, Math.min(23, Number(e.target.value))))}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Nooner Hour (ET)</span>
                <input
                  type="number"
                  min={0}
                  max={23}
                  value={noonerHour}
                  onChange={(e) => setNoonerHour(Math.max(0, Math.min(23, Number(e.target.value))))}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Close Wrap Hour (ET)</span>
                <input
                  type="number"
                  min={0}
                  max={23}
                  value={closeWrapHour}
                  onChange={(e) => setCloseWrapHour(Math.max(0, Math.min(23, Number(e.target.value))))}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Telegram Nudge Filter</span>
                <select
                  value={tgFilter}
                  onChange={(e) => setTgFilter(e.target.value)}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                >
                  <option value="streamlined">Streamlined · 9am/5pm Digests + Urgent Only (Recommended)</option>
                  <option value="high_and_briefs">Briefings &amp; High Priority</option>
                  <option value="all">All Nudges (Bundled)</option>
                  <option value="off">Muted on Telegram</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Overnight Flash Escalations</span>
                <select
                  value={quietFlashMode}
                  onChange={(e) => setQuietFlashMode(e.target.value as "silent" | "audible" | "block")}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                >
                  <option value="silent">Silent Push Overnight (Recommended)</option>
                  <option value="audible">Audible Break-Glass</option>
                  <option value="block">Block During Quiet Hours</option>
                </select>
              </label>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1">
              {[
                { label: "Start On Duty by default", val: wakeDefault, set: setWakeDefault, show: true },
                { label: "Wake & nudge chime", val: chimeEnabled, set: setChimeEnabled, show: true },
                { label: "Spoken Desk alerts", val: spokenAlerts, set: setSpokenAlerts, show: !IS_STANDALONE_APP },
                { label: "Enforce Quiet Hours", val: quietEnabled, set: setQuietEnabled, show: true },
                { label: "Morning brief nudge", val: proMorning, set: setProMorning, show: true },
                { label: "Daily Nooner broadcast", val: proNooner, set: setProNooner, show: true },
                { label: "Nooner Telegram voice note", val: noonerTgVoice, set: setNoonerTgVoice, show: true },
                {
                  label: IS_STANDALONE_BRIEFCASE ? "Evening Day Wrap" : "After-close Day Wrap",
                  val: proCloseWrap,
                  set: setProCloseWrap,
                  show: true,
                },
                { label: "Holding guardrail alerts", val: proHoldings, set: setProHoldings, show: !IS_STANDALONE_BRIEFCASE },
                { label: "Pre-Buy zone alerts", val: proPrebuy, set: setProPrebuy, show: !IS_STANDALONE_BRIEFCASE },
                { label: "Live team game alerts", val: proSports, set: setProSports, show: !IS_STANDALONE_APP },
                { label: "Email morning digest", val: proEmailDigest, set: setProEmailDigest, show: true },
                { label: "Allow live web search", val: webSearchEnabled, set: setWebSearchEnabled, show: true },
                { label: "Auto-speak replies (Kokoro)", val: ttsAutoSpeak, set: setTtsAutoSpeak, show: true },
                { label: "Auto-Memory consolidation", val: autoMemoryEnabled, set: setAutoMemoryEnabled, show: true },
              ]
                .filter((item) => item.show)
                .map((item) => (
                <label key={item.label} className="inline-flex items-center gap-1.5 text-[11px] text-slate-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={item.val}
                    onChange={(e) => item.set(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-950"
                  />
                  {item.label}
                </label>
              ))}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 pt-2 border-t border-slate-800/70">
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Local Neural Voice (Kokoro CPU)</span>
                <select
                  value={ttsVoice}
                  onChange={(e) => setTtsVoice(e.target.value)}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                >
                  {(controller.ttsStatus?.voices?.length
                    ? controller.ttsStatus.voices
                    : [
                        { id: "blend_transatlantic", label: "Transatlantic Scholar · Heart + Emma (Blend)" },
                        { id: "blend_poised_bright", label: "Poised & Bright · Aoede + Bella (Blend)" },
                        { id: "blend_soft_observatory", label: "Soft Observatory · Sarah + Nicole (Blend)" },
                        { id: "af_heart", label: "Heart · Warm & Natural" },
                        { id: "af_aoede", label: "Aoede · Smooth & Poised" },
                        { id: "af_bella", label: "Bella · Bright Conversational" },
                        { id: "af_nova", label: "Nova · Calm Analytical" },
                        { id: "bf_emma", label: "Emma · Crisp British Scholar" },
                        { id: "bm_george", label: "George · Classic British" },
                        { id: "am_michael", label: "Michael · Steady American" },
                      ]
                  ).map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 flex items-center justify-between">
                  <span>Voice Speed</span>
                  <span className="text-amber-300 font-mono">{ttsSpeed.toFixed(2)}×</span>
                </span>
                <div className="flex items-center h-[34px]">
                  <input
                    type="range"
                    min={0.8}
                    max={1.2}
                    step={0.05}
                    value={ttsSpeed}
                    onChange={(e) => setTtsSpeed(parseFloat(e.target.value))}
                    className="w-full accent-amber-400 cursor-pointer"
                  />
                </div>
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-slate-400 block">Presence Style</span>
                <select
                  value={avatarMode}
                  onChange={(e) => setAvatarMode(e.target.value)}
                  className={`w-full px-2 py-1.5 rounded-lg border ${cls.input}`}
                >
                  <option value="3d">3D Observatory Avatar (WebGL / VRM)</option>
                  <option value="hybrid">Hybrid (3D + Orb)</option>
                  <option value="portrait">2D Portrait Always Shown</option>
                  <option value="orb">Astrolabe Orb Only</option>
                </select>
              </label>
              <div className="flex items-end gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    void controller.speakText(
                      "Hello! I am Metis, ready across Credenza, Atlas, and CogWorks.",
                      { voice: ttsVoice, speed: ttsSpeed, messageId: "__preview__" }
                    )
                  }
                  className="flex-1 inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 font-semibold hover:bg-amber-500/25"
                >
                  <Volume2 className="w-3.5 h-3.5" />
                  Test Voice
                </button>
              </div>
            </div>
          </div>

          {/* Gmail Connector */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
            <div className="flex items-center justify-between">
              <span className="font-bold text-slate-100 flex items-center gap-1.5">
                <Mail className="w-3.5 h-3.5 text-rose-400" />
                Gmail Connector (Self-emails auto-send; external emails require button tap)
              </span>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={gmailEnabled} onChange={(e) => setGmailEnabled(e.target.checked)} />
                Enabled
              </label>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <select
                value={gmailMode}
                onChange={(e) => setGmailMode(e.target.value)}
                className={`px-2 py-1.5 rounded-lg border ${cls.input}`}
              >
                <option value="app_password">App Password (IMAP / SMTP — 1-min setup)</option>
                <option value="oauth2">Google OAuth2 (Client ID &amp; Secret)</option>
              </select>
              <input
                type="email"
                value={gmailAddr}
                onChange={(e) => setGmailAddr(e.target.value)}
                placeholder="your.email@gmail.com"
                className={`px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
              />
            </div>

            {gmailMode === "app_password" ? (
              <input
                type="password"
                value={gmailAppPw}
                onChange={(e) => setGmailAppPw(e.target.value)}
                placeholder={
                  cfg?.gmail_app_password_configured
                    ? `Saved (${cfg.gmail_app_password_masked}) — enter new App Password to replace`
                    : "16-character Google App Password"
                }
                className={`w-full px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
              />
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  type="text"
                  value={gmailClientId}
                  onChange={(e) => setGmailClientId(e.target.value)}
                  placeholder="Google OAuth Client ID"
                  className={`px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
                />
                <input
                  type="password"
                  value={gmailClientSec}
                  onChange={(e) => setGmailClientSec(e.target.value)}
                  placeholder={
                    cfg?.gmail_client_secret_configured
                      ? `Secret saved (${cfg.gmail_client_secret_masked})`
                      : "Google OAuth Client Secret"
                  }
                  className={`px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
                />
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              {gmailMode === "oauth2" && (
                <button
                  type="button"
                  disabled={commsBusy}
                  onClick={async () => {
                    setCommsBusy(true);
                    setStatusNotice(null);
                    const popup = window.open("about:blank", "metis-gmail-oauth", "width=540,height=680");
                    try {
                      if (gmailClientId.trim() || gmailClientSec.trim() || gmailAddr.trim()) {
                        await metisApi.saveConfig({
                          gmail_enabled: true,
                          gmail_auth_mode: "oauth2",
                          gmail_address: gmailAddr.trim(),
                          gmail_client_id: gmailClientId.trim(),
                          ...(gmailClientSec.trim() ? { gmail_client_secret: gmailClientSec.trim() } : {}),
                        });
                        setGmailEnabled(true);
                        setGmailClientSec("");
                        cfgSyncedIdRef.current = false;
                        await controller.refreshState();
                      }
                      const res = await metisApi.getGmailAuthUrl();
                      if (popup && !popup.closed) {
                        popup.location.href = res.auth_url;
                      } else {
                        window.open(res.auth_url, "metis-gmail-oauth", "width=540,height=680");
                      }
                    } catch (err) {
                      if (popup && !popup.closed) popup.close();
                      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "OAuth error" });
                    } finally {
                      setCommsBusy(false);
                    }
                  }}
                  className="px-2.5 py-1 rounded-lg bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 font-semibold"
                >
                  {cfg?.gmail_oauth_connected ? "Reconnect Gmail OAuth2" : "Connect Gmail OAuth2"}
                </button>
              )}
              <button
                type="button"
                disabled={commsBusy}
                onClick={async () => {
                  setCommsBusy(true);
                  try {
                    const res = await metisApi.testGmail();
                    setStatusNotice({ ok: true, text: `Gmail connected (${res.mode}): read ${res.sample_count} header(s).` });
                  } catch (err) {
                    setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Gmail test failed" });
                  } finally {
                    setCommsBusy(false);
                  }
                }}
                className={`px-2.5 py-1 rounded-lg border font-semibold ${cls.badge}`}
              >
                Test Gmail
              </button>
              {(cfg?.gmail_oauth_connected || cfg?.gmail_app_password_configured || cfg?.gmail_enabled) && (
                <button
                  type="button"
                  disabled={commsBusy}
                  onClick={async () => {
                    setCommsBusy(true);
                    try {
                      await metisApi.disconnectGmail();
                      setGmailEnabled(false);
                      setGmailAppPw("");
                      setGmailClientSec("");
                      cfgSyncedIdRef.current = false;
                      await controller.refreshState();
                      setStatusNotice({ ok: true, text: "Gmail disconnected." });
                    } catch (err) {
                      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Disconnect failed" });
                    } finally {
                      setCommsBusy(false);
                    }
                  }}
                  className="px-2.5 py-1 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold"
                >
                  Disconnect Gmail
                </button>
              )}
            </div>
          </div>

          {/* Telegram 2-Way Bot */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
            <div className="flex items-center justify-between">
              <span className="font-bold text-slate-100">
                Telegram 2-Way Bot {cfg?.telegram_bot_username ? `(@${cfg.telegram_bot_username})` : ""}
              </span>
              <label className="inline-flex items-center gap-1.5 cursor-pointer">
                <input type="checkbox" checked={tgEnabled} onChange={(e) => setTgEnabled(e.target.checked)} />
                Enabled
              </label>
            </div>
            <input
              type="password"
              value={tgToken}
              onChange={(e) => setTgToken(e.target.value)}
              placeholder={
                cfg?.telegram_bot_token_configured
                  ? `Token saved (${cfg.telegram_bot_token_masked}) — enter new BotFather token to replace`
                  : "Paste Telegram BotFather Token"
              }
              className={`w-full px-2.5 py-1.5 rounded-lg border select-text ${cls.input}`}
            />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] text-slate-400">
                Paired chat:{" "}
                <strong className="text-slate-200">
                  {cfg?.telegram_allowed_chat_id
                    ? `${cfg.telegram_chat_label || "Linked"} (${cfg.telegram_allowed_chat_id})`
                    : "Not paired yet (DM your bot 'hi', then click Pair)"}
                </strong>
              </span>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  disabled={commsBusy}
                  onClick={async () => {
                    setCommsBusy(true);
                    try {
                      const res = await metisApi.probeTelegram(tgToken.trim() || undefined);
                      await controller.refreshState();
                      setStatusNotice({ ok: true, text: `Bot verified: @${res.username}` });
                    } catch (err) {
                      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Probe failed" });
                    } finally {
                      setCommsBusy(false);
                    }
                  }}
                  className={`px-2 py-1 rounded border font-semibold ${cls.badge}`}
                >
                  Verify Bot
                </button>
                <button
                  type="button"
                  disabled={commsBusy}
                  onClick={async () => {
                    setCommsBusy(true);
                    try {
                      const res = await metisApi.pairTelegram();
                      await controller.refreshState();
                      setStatusNotice({ ok: true, text: `Paired ${res.chat_label} (${res.chat_id})!` });
                    } catch (err) {
                      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Pair failed" });
                    } finally {
                      setCommsBusy(false);
                    }
                  }}
                  className="px-2 py-1 rounded bg-cyan-500/20 border border-cyan-500/40 text-cyan-200 font-semibold"
                >
                  Pair Latest Chat
                </button>
                <button
                  type="button"
                  disabled={commsBusy}
                  onClick={async () => {
                    setCommsBusy(true);
                    try {
                      await metisApi.testTelegram();
                      setStatusNotice({ ok: true, text: "Sent test Telegram ping!" });
                    } catch (err) {
                      setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Ping failed" });
                    } finally {
                      setCommsBusy(false);
                    }
                  }}
                  className={`px-2 py-1 rounded border font-semibold ${cls.badge}`}
                >
                  Test Ping
                </button>
                {(cfg?.telegram_bot_token_configured || cfg?.telegram_allowed_chat_id) && (
                  <button
                    type="button"
                    disabled={commsBusy}
                    onClick={async () => {
                      setCommsBusy(true);
                      try {
                        await metisApi.saveConfig({
                          telegram_enabled: false,
                          clear_telegram_bot_token: true,
                          telegram_allowed_chat_id: "",
                        });
                        setTgEnabled(false);
                        setTgToken("");
                        cfgSyncedIdRef.current = false;
                        await controller.refreshState();
                        setStatusNotice({ ok: true, text: "Telegram bot unlinked." });
                      } catch (err) {
                        setStatusNotice({ ok: false, text: err instanceof Error ? err.message : "Unlink failed" });
                      } finally {
                        setCommsBusy(false);
                      }
                    }}
                    className="px-2 py-1 rounded border border-rose-500/40 bg-rose-500/15 text-rose-200 font-semibold"
                  >
                    Unlink
                  </button>
                )}
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={savingCfg}
            onClick={() => void handleSaveConfig()}
            className={`inline-flex items-center gap-1.5 px-4 py-2 rounded-lg font-bold disabled:opacity-50 ${cls.accentBtn}`}
          >
            <CheckCircle2 className="w-4 h-4" />
            {savingCfg ? "Saving..." : "Save Metis Settings"}
          </button>
        </div>
      )}
      </div>
    </div>
  );
};
