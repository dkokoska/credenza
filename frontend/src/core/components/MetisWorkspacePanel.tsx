import React, { useEffect, useMemo, useRef, useState } from "react";
import {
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
  HelpCircle,
  ListTodo,
  Loader2,
  Mail,
  MessageSquare,
  Mic,
  MicOff,
  Monitor,
  Moon,
  Pencil,
  PhoneCall,
  PhoneOff,
  Plus,
  Radio,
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
  Volume2,
  X,
  Zap,
} from "lucide-react";
import { metisApi } from "../metis/api";
import { SLASH_COMMANDS, getContextChips } from "../metis/shortcuts";
import type { MetisController } from "../metis/useMetisController";
import type { MetisActionCard, MetisMemory, MetisNudge, MetisSpeedMode, MetisThreadMessage } from "../metis/types";
import { FormattedMarkdown } from "./FormattedMarkdown";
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
  day_wrap: "Day Wrap",
  holding_guard: "Holding Guard",
  prebuy: "Pre-Buy Zone",
  tactical_market: "2-5D Outlook",
  bargain_radar: "Bargain Radar",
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
}

export type MetisTab = "chat" | "tasks" | "arcade" | "memory" | "comms";

const MEMORY_CATEGORIES = [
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
}) => {
  const isStage = variant === "stage";
  const [activeTab, setActiveTab] = useState<MetisTab>("chat");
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
  const [memCat, setMemCat] = useState("investing_rule");
  const [memTitle, setMemTitle] = useState("");
  const [memContent, setMemContent] = useState("");
  const [memBusy, setMemBusy] = useState(false);
  const [briefingBusy, setBriefingBusy] = useState<"morning" | "day_wrap" | null>(null);
  const [expandedNudgeIds, setExpandedNudgeIds] = useState<Record<number, boolean>>({});
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [capturingKey, setCapturingKey] = useState<string | null>(null);

  const chatTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (requestedTab?.tab) {
      setActiveTab(requestedTab.tab);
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
  const [proMorning, setProMorning] = useState(cfg?.proactive_morning_brief ?? true);
  const [morningHour, setMorningHour] = useState(cfg?.morning_brief_hour ?? 8);
  const [proCloseWrap, setProCloseWrap] = useState(cfg?.proactive_close_wrap ?? true);
  const [closeWrapHour, setCloseWrapHour] = useState(cfg?.close_wrap_hour ?? 16);
  const [proPrebuy, setProPrebuy] = useState(cfg?.proactive_prebuy_alerts ?? true);
  const [proHoldings, setProHoldings] = useState(cfg?.proactive_holding_alerts ?? true);
  const [proSports, setProSports] = useState(cfg?.proactive_sports_alerts ?? true);
  const [proEmailDigest, setProEmailDigest] = useState(Boolean(cfg?.proactive_email_morning_digest));
  const [tgFilter, setTgFilter] = useState(cfg?.telegram_nudge_filter || "all");
  const [webSearchEnabled, setWebSearchEnabled] = useState(cfg?.web_search_enabled ?? true);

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
    if (!cfg || cfgSyncedIdRef.current) return;
    setVoiceVal(cfg.voice || "Aoede");
    setWakeDefault(Boolean(cfg.wake_word_default_on));
    setAutoSleepSec(cfg.auto_sleep_silence_sec ?? 45);
    setChimeEnabled(cfg.chime_enabled ?? true);
    setSpokenAlerts(Boolean(cfg.spoken_desk_alerts));
    setQuietEnabled(cfg.quiet_hours_enabled ?? true);
    setQuietStart(cfg.quiet_hours_start ?? 22);
    setQuietEnd(cfg.quiet_hours_end ?? 7);
    setProMorning(cfg.proactive_morning_brief ?? true);
    setMorningHour(cfg.morning_brief_hour ?? 8);
    setProCloseWrap(cfg.proactive_close_wrap ?? true);
    setCloseWrapHour(cfg.close_wrap_hour ?? 16);
    setProPrebuy(cfg.proactive_prebuy_alerts ?? true);
    setProHoldings(cfg.proactive_holding_alerts ?? true);
    setProSports(cfg.proactive_sports_alerts ?? true);
    setProEmailDigest(Boolean(cfg.proactive_email_morning_digest));
    setTgFilter(cfg.telegram_nudge_filter || "all");
    setWebSearchEnabled(cfg.web_search_enabled ?? true);
    setGmailEnabled(Boolean(cfg.gmail_enabled));
    setGmailMode(cfg.gmail_auth_mode || "app_password");
    setGmailAddr(cfg.gmail_address || "");
    setGmailClientId(cfg.gmail_client_id || "");
    setTgEnabled(Boolean(cfg.telegram_enabled));
    cfgSyncedIdRef.current = true;
  }, [cfg]);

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
        proactive_morning_brief: proMorning,
        morning_brief_hour: morningHour,
        proactive_close_wrap: proCloseWrap,
        close_wrap_hour: closeWrapHour,
        proactive_prebuy_alerts: proPrebuy,
        proactive_holding_alerts: proHoldings,
        proactive_sports_alerts: proSports,
        proactive_email_morning_digest: proEmailDigest,
        telegram_nudge_filter: tgFilter,
        web_search_enabled: webSearchEnabled,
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

  return (
    <div className="flex flex-col h-full min-h-0 gap-2.5">
      {/* Header Bar: Identity + Wake Word + Live Talk + Screen Peek */}
      <div className={`flex flex-wrap items-center justify-between gap-2 pb-2 border-b ${cls.divider} shrink-0`}>
        <div className="flex items-center gap-2 min-w-0">
          <div className={`inline-flex items-center gap-1.5 font-bold uppercase tracking-wider ${isStage ? "text-2xl" : "text-sm"} ${cls.accentText}`}>
            <Sparkles className={isStage ? "w-6 h-6" : "w-4 h-4"} />
            Metis
          </div>
          <span className={`rounded-full border font-semibold ${isStage ? "px-2.5 py-1 text-xs" : "px-2 py-0.5 text-[10.5px]"} ${
            liveActive
              ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-300 animate-pulse"
              : controller.wakeListening
              ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
              : `${cls.badge} ${cls.textMuted}`
          }`}>
            {controller.liveStatus === "speaking"
              ? "Speaking"
              : controller.liveStatus === "listening"
              ? "Live Mic"
              : controller.liveStatus === "connecting"
              ? "Connecting..."
              : controller.wakeListening
              ? 'Listening "Metis"'
              : "Standby"}
          </span>
          {controller.inQuietHours && (
            <span className={`px-2 py-0.5 rounded bg-slate-800 border border-slate-700 ${isStage ? "text-xs" : "text-[10px]"} text-slate-400`}>
              Quiet Hours
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {controller.wakeSupported && (
            <button
              type="button"
              onClick={() => controller.setOnDuty(!controller.onDuty)}
              title='Listen locally for "Metis" wake phrase (0 cloud tokens until triggered)'
              className={`inline-flex items-center gap-1 rounded-lg border font-semibold transition ${
                isStage ? "px-3 py-1.5 text-sm" : "px-2.5 py-1 text-xs"
              } ${
                controller.onDuty
                  ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                  : `${cls.badge} ${cls.textMuted}`
              }`}
            >
              <Radio className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />
              On Duty
            </button>
          )}

          <button
            type="button"
            onClick={controller.toggleLiveVoice}
            title="Start or end Gemini Live voice call (Ctrl+Space)"
            className={`inline-flex items-center gap-1 rounded-lg font-bold transition ${
              isStage ? "px-3 py-1.5 text-sm" : "px-2.5 py-1 text-xs"
            } ${
              liveActive
                ? "bg-rose-500 hover:bg-rose-400 text-slate-950"
                : cls.accentBtn
            }`}
          >
            {liveActive ? <PhoneOff className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} /> : <PhoneCall className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />}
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
              {controller.liveMuted ? <MicOff className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} /> : <Mic className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />}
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
              isStage ? "px-3 py-1.5 text-sm" : "px-2 py-1 text-xs"
            } ${
              controller.screenPeekActive
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : `${cls.badge} ${cls.textMuted}`
            }`}
          >
            {controller.screenPeekActive ? <Eye className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} /> : <EyeOff className={isStage ? "w-4 h-4" : "w-3.5 h-3.5"} />}
            Peek
          </button>
        </div>
      </div>

      {/* Sub-Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className={`inline-flex flex-nowrap items-center max-w-full overflow-x-auto rounded-lg border p-0.5 ${cls.sub} ${cls.border} ${isStage ? "text-sm" : "text-xs"} font-semibold`}>
          {(
            [
              { id: "chat", label: "Chat", title: "Live & Chat", icon: MessageSquare, badge: 0, overdue: false },
              {
                id: "tasks",
                label: "Tasks",
                title: "Tasks",
                icon: ListTodo,
                badge: controller.openTaskCount,
                overdue: overdueTaskCount > 0,
              },
              { id: "arcade", label: "Arcade", title: "Arcade", icon: Gamepad2, badge: 0, overdue: false },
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

          {(() => {
            const unread = controller.nudges.filter((n) => !n.read);
            if (unread.length === 0) return null;
            return (
              <div className="rounded-xl border border-cyan-500/35 bg-cyan-950/20 px-3 py-2 space-y-1.5 shrink-0">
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
                      className={`rounded-xl border ${isStage ? "p-4 space-y-2.5" : "p-3 space-y-2"} ${
                        m.role === "user" ? `${cls.userBubble} ml-8` : `${cls.aiBubble} mr-4`
                      }`}
                    >
                      <div className={`leading-relaxed select-text ${isStage ? "text-xl" : "text-[13px]"}`}>
                        {isAssistant ? (
                          <FormattedMarkdown
                            content={m.content}
                            size={isStage ? "stage" : "drawer"}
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
                          t.role === "user" ? `${cls.userBubble} ml-8` : `${cls.aiBubble} mr-4`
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
              <div className={`rounded-xl border ${cls.border} ${cls.sub} ${isStage ? "p-4 space-y-2.5" : "p-3 space-y-2"} mr-4`}>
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
                  <div className={`leading-relaxed select-text ${isStage ? "text-xl" : "text-[13px]"} ${cls.textSecondary}`}>
                    <FormattedMarkdown
                      content={controller.streamText}
                      size={isStage ? "stage" : "drawer"}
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
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition ${
                      isStage ? "text-xs" : "text-[10.5px]"
                    } ${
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
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition disabled:opacity-45 disabled:cursor-not-allowed ${
                      isStage ? "text-xs" : "text-[10.5px]"
                    } ${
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
                    className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold transition ${
                      isStage ? "text-xs" : "text-[10.5px]"
                    } ${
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

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSendChat();
            }}
            className="relative shrink-0 flex items-end gap-1.5 pt-1"
          >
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
            <textarea
              ref={chatTextareaRef}
              rows={2}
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
              className={`flex-1 min-w-0 resize-none rounded-xl border p-2.5 focus:outline-none select-text ${
                isStage ? "text-lg" : "text-xs"
              } ${cls.input}`}
            />
            <button
              type="button"
              disabled={controller.chatLoading || controller.localAudioState === "processing"}
              onClick={() => void controller.toggleLocalAudio("chat")}
              title="Offline voice message via Local Gemma 4 E4B Audio (100% local)"
              className={`p-3 rounded-xl border disabled:opacity-45 font-bold shrink-0 transition ${
                controller.localAudioState === "recording_chat"
                  ? "bg-rose-500 border-rose-400 text-slate-950 animate-pulse"
                  : `${cls.badge} ${cls.textSecondary} hover:border-cyan-400/60 hover:text-cyan-200`
              }`}
            >
              {controller.localAudioState === "recording_chat" ? (
                <Square className={isStage ? "w-5 h-5" : "w-4 h-4"} />
              ) : (
                <Mic className={isStage ? "w-5 h-5" : "w-4 h-4"} />
              )}
            </button>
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
                <Square className={isStage ? "w-5 h-5" : "w-4 h-4"} />
              ) : (
                <BookmarkPlus className={isStage ? "w-5 h-5" : "w-4 h-4"} />
              )}
            </button>
            <button
              type="submit"
              disabled={controller.chatLoading || !chatInput.trim()}
              className={`p-3 rounded-xl disabled:opacity-45 font-bold shrink-0 transition ${cls.accentBtn}`}
              title="Send message"
            >
              <Send className={isStage ? "w-5 h-5" : "w-4 h-4"} />
            </button>
          </form>
        </div>
      )}

      {/* TAB 2: TASKS & REMINDERS */}
      {activeTab === "tasks" && (
        <MetisTasksTab controller={controller} isStage={isStage} cls={cls} />
      )}

      {/* TAB 3: GAMING & ARCADE */}
      {activeTab === "arcade" && (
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

          {/* Long-Term Mentor Memory */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-2.5`}>
            <div className="flex items-center justify-between gap-2">
              <div className={`${isStage ? "text-base" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                <BookmarkPlus className={`${isStage ? "w-4 h-4" : "w-3.5 h-3.5"} text-violet-400`} />
                Mentor Long-Term Memory ({controller.memories.length})
              </div>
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
                <span className="text-[11px] text-slate-400 block">Voice</span>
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
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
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
                  <option value="all">All Nudges (Bundled)</option>
                  <option value="high_and_briefs">Briefings &amp; High Priority</option>
                  <option value="off">Muted on Telegram</option>
                </select>
              </label>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1">
              {[
                { label: "Start On Duty by default", val: wakeDefault, set: setWakeDefault },
                { label: "Wake & nudge chime", val: chimeEnabled, set: setChimeEnabled },
                { label: "Spoken Desk alerts", val: spokenAlerts, set: setSpokenAlerts },
                { label: "Enforce Quiet Hours", val: quietEnabled, set: setQuietEnabled },
                { label: "Morning brief nudge", val: proMorning, set: setProMorning },
                { label: "After-close Day Wrap", val: proCloseWrap, set: setProCloseWrap },
                { label: "Holding guardrail alerts", val: proHoldings, set: setProHoldings },
                { label: "Pre-Buy zone alerts", val: proPrebuy, set: setProPrebuy },
                { label: "Live team game alerts", val: proSports, set: setProSports },
                { label: "Email morning digest", val: proEmailDigest, set: setProEmailDigest },
                { label: "Allow live web search", val: webSearchEnabled, set: setWebSearchEnabled },
              ].map((item) => (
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
  );
};
