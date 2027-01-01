import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BookmarkPlus,
  BookOpen,
  Brain,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  ExternalLink,
  FolderSync,
  GitBranch,
  Link2,
  List,
  Loader2,
  Moon,
  Play,
  Plus,
  RotateCcw,
  Scale,
  Send,
  ShieldAlert,
  Sparkles,
  Target,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Volume2,
  Wrench,
  XCircle,
  Zap,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type {
  CrossSuitePulse,
  MetisActivityEvent,
  MetisDecision,
  MetisDream,
  MetisEpisode,
  MetisHandoff,
  MetisHygieneProposal,
  MetisNightmare,
  MetisPlaybook,
  MetisPocketBrief,
  MetisSemanticStatus,
  MnemosyneSubTab,
} from "../metis/types";
import type { MetisController } from "../metis/useMetisController";
import { FormattedMarkdown } from "./FormattedMarkdown";
import { MetisZettelGraph } from "./MetisZettelGraph";
import { MetisZettelInterviewStage } from "./MetisZettelInterviewStage";

interface Props {
  controller: MetisController;
  isStage?: boolean;
  cls: {
    sub: string;
    input: string;
    border: string;
    accentBtn: string;
    textMuted: string;
  };
  initialSubTab?: MnemosyneSubTab | null;
  onNavigateMain?: (hash: string) => void;
  onStartDebate?: (topic: string) => void;
  onOpenZettelInterview?: (opts?: { topic?: string; deck?: string; bridgeIds?: number[] }) => void;
  memoryChildren: React.ReactNode;
}

const VALID_SUBS = new Set<MnemosyneSubTab>(["episodes", "decisions", "handoffs", "dreams", "memory"]);

function readSubTabFromLocation(): MnemosyneSubTab | null {
  if (typeof window === "undefined") return null;
  const h = window.location.hash || "";
  const idx = h.indexOf("?");
  if (idx < 0) return null;
  const raw = (new URLSearchParams(h.slice(idx + 1)).get("sub") || "").toLowerCase() as MnemosyneSubTab;
  return VALID_SUBS.has(raw) ? raw : null;
}

function decisionSourceLabel(src: string): string {
  if (src === "prebuy") return "Antechamber";
  if (src === "target_lock") return "Target Lock";
  if (src === "debate") return "Debate";
  if (src === "chat") return "Chat";
  return "Manual";
}

function fmtRelativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "";
  const mins = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (mins < 2) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 48) return `${hrs}h ago`;
  return `${Math.round(hrs / 24)}d ago`;
}

export const MetisMnemosynePanel: React.FC<Props> = ({
  controller,
  isStage = false,
  cls,
  initialSubTab = null,
  onNavigateMain,
  onStartDebate,
  onOpenZettelInterview,
  memoryChildren,
}) => {
  const [subTab, setSubTab] = useState<MnemosyneSubTab>(
    () => initialSubTab ?? readSubTabFromLocation() ?? "episodes"
  );
  const [episodes, setEpisodes] = useState<MetisEpisode[]>([]);
  const [decisions, setDecisions] = useState<MetisDecision[]>([]);
  const [handoffs, setHandoffs] = useState<MetisHandoff[]>([]);
  const [dreams, setDreams] = useState<MetisDream[]>([]);
  const [nightmares, setNightmares] = useState<MetisNightmare[]>([]);
  const [pocketBriefs, setPocketBriefs] = useState<MetisPocketBrief[]>([]);
  const [hygieneProposals, setHygieneProposals] = useState<MetisHygieneProposal[]>([]);
  const [playbooks, setPlaybooks] = useState<MetisPlaybook[]>([]);
  const [semanticStatus, setSemanticStatus] = useState<MetisSemanticStatus | null>(null);
  const [vaultPath, setVaultPath] = useState<string>("~/mnemosyne-vault");
  const [activity, setActivity] = useState<MetisActivityEvent[]>([]);
  const [crossSuite, setCrossSuite] = useState<CrossSuitePulse | null>(null);
  const [trailOpen, setTrailOpen] = useState(false);
  const [dreamView, setDreamView] = useState<"rem" | "nightmares">("rem");
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // Busy flags
  const [closeoutBusy, setCloseoutBusy] = useState(false);
  const [dreamBusy, setDreamBusy] = useState(false);
  const [nightmareBusy, setNightmareBusy] = useState(false);
  const [briefsBusy, setBriefsBusy] = useState(false);
  const [hygieneBusy, setHygieneBusy] = useState(false);
  const [reindexBusy, setReindexBusy] = useState(false);
  const [vaultBusy, setVaultBusy] = useState(false);
  const [memoryView, setMemoryView] = useState<"list" | "graph">("list");
  const [seedBusy, setSeedBusy] = useState<string | null>(null);
  const [classifyBusy, setClassifyBusy] = useState(false);
  const [graphRefreshToken, setGraphRefreshToken] = useState(0);
  const [localInterviewOpen, setLocalInterviewOpen] = useState<{
    topic?: string;
    deck?: string;
    bridgeIds?: number[];
  } | null>(null);

  const openInterview = useCallback(
    (opts?: { topic?: string; deck?: string; bridgeIds?: number[] }) => {
      if (onOpenZettelInterview) {
        onOpenZettelInterview(opts);
      } else {
        setLocalInterviewOpen(opts || {});
      }
    },
    [onOpenZettelInterview]
  );

  const handleSeedZettels = async (source: "alpha" | "clips" | "debates" | "cogworks") => {
    setSeedBusy(source);
    try {
      const r = await metisApi.seedZettels(source);
      await controller.refreshState();
      await loadOverview(true);
      setGraphRefreshToken((n) => n + 1);
      showNotice(
        true,
        r.created > 0
          ? `Seeded ${r.created} active Zettel(s) from ${source}${r.skipped_duplicates ? ` (${r.skipped_duplicates} dup skipped)` : ""}.`
          : r.note || `No new slips found from ${source}.`
      );
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : `Seed from ${source} failed.`);
    } finally {
      setSeedBusy(null);
    }
  };

  const handleClassifyLinks = async () => {
    setClassifyBusy(true);
    try {
      const r = await metisApi.classifyZettelLinks(15);
      await loadOverview(true);
      setGraphRefreshToken((n) => n + 1);
      showNotice(
        true,
        r.classified > 0
          ? `Labeled ${r.classified} Zettelkasten link(s) with typed relations.`
          : r.note || "All active links are already typed."
      );
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Link labeling failed.");
    } finally {
      setClassifyBusy(false);
    }
  };

  // Decisions state
  const [decisionFilter, setDecisionFilter] = useState<"open" | "due" | "resolved">("open");
  const [decTitle, setDecTitle] = useState("");
  const [decSymbol, setDecSymbol] = useState("");
  const [decTarget, setDecTarget] = useState("");
  const [decRationale, setDecRationale] = useState("");
  const [decDays, setDecDays] = useState<number>(14);
  const [decBusy, setDecBusy] = useState(false);

  // Handoff & Playbook state
  const [handoffPrompt, setHandoffPrompt] = useState("");
  const [handoffEngine, setHandoffEngine] = useState<"local" | "gemini">("local");
  const [handoffBusy, setHandoffBusy] = useState(false);
  const [pbTarget, setPbTarget] = useState("");
  const [pbFormOpen, setPbFormOpen] = useState(false);
  const [pbName, setPbName] = useState("");
  const [pbDesc, setPbDesc] = useState("");
  const [pbSteps, setPbSteps] = useState("");

  const loadOverview = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await metisApi.getMnemosyneOverview();
      setEpisodes(res.episodes || []);
      setDecisions(res.decisions || []);
      setHandoffs(res.handoffs || []);
      setDreams(res.dreams || []);
      setNightmares(res.nightmares || []);
      setPocketBriefs(res.pocket_briefs || []);
      setHygieneProposals(res.hygiene_proposals || []);
      setPlaybooks(res.playbooks || []);
      setSemanticStatus(res.semantic_status || null);
      if (res.vault_path) setVaultPath(res.vault_path);
      setActivity(res.activity || []);
      setCrossSuite(res.cross_suite || null);
    } catch (err) {
      if (!silent) {
        setNotice({ ok: false, text: err instanceof Error ? err.message : "Failed to load Mnemosyne." });
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview(false);
  }, [loadOverview]);

  useEffect(() => {
    if (initialSubTab && VALID_SUBS.has(initialSubTab)) setSubTab(initialSubTab);
  }, [initialSubTab]);

  useEffect(() => {
    const onHashChange = () => {
      const next = readSubTabFromLocation();
      if (next) setSubTab(next);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const activeHandoffCount = handoffs.filter((h) => h.status === "queued" || h.status === "running").length;
  useEffect(() => {
    if (activeHandoffCount === 0) return;
    const id = window.setInterval(() => {
      void loadOverview(true);
    }, 4000);
    return () => window.clearInterval(id);
  }, [activeHandoffCount, loadOverview]);

  const showNotice = (ok: boolean, text: string) => {
    setNotice({ ok, text });
    window.setTimeout(() => setNotice(null), 4500);
  };

  const handleRunCloseout = async () => {
    setCloseoutBusy(true);
    try {
      await metisApi.runMnemosyneCloseout(true);
      await loadOverview(true);
      showNotice(true, "6 PM Closeout episode updated.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Closeout failed.");
    } finally {
      setCloseoutBusy(false);
    }
  };

  const handleRunBriefs = async () => {
    setBriefsBusy(true);
    try {
      const r = await metisApi.runMnemosyneBriefs(true);
      await loadOverview(true);
      showNotice(true, `Pre-computed ${r.created} Pocket Brief(s).`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Pocket briefs failed.");
    } finally {
      setBriefsBusy(false);
    }
  };

  const handleSyncVault = async () => {
    setVaultBusy(true);
    try {
      const r = await metisApi.syncMnemosyneVault();
      showNotice(r.ok, r.ok ? `Synced ${r.files_written} files to ${r.vault_dir}` : r.error || "Vault sync failed.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Vault sync failed.");
    } finally {
      setVaultBusy(false);
    }
  };

  const handleReindexSemantics = async () => {
    setReindexBusy(true);
    try {
      const r = await metisApi.reindexMnemosyneSemantics();
      await loadOverview(true);
      showNotice(r.ok, r.ok ? `Indexed ${r.indexed} vectors · ${r.links} Zettelkasten links` : r.reason || "Reindex skipped.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Semantic reindex failed.");
    } finally {
      setReindexBusy(false);
    }
  };

  const handleRunHygiene = async () => {
    setHygieneBusy(true);
    try {
      const r = await metisApi.runMnemosyneHygiene(true);
      await loadOverview(true);
      showNotice(true, r.created > 0 ? `Staged ${r.created} hygiene proposal(s).` : "Memory looks clean — no proposals.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Hygiene pass failed.");
    } finally {
      setHygieneBusy(false);
    }
  };

  const handleToggleCloseoutTelegram = async () => {
    const current = Boolean(controller.config?.closeout_telegram_enabled);
    try {
      await metisApi.saveConfig({ closeout_telegram_enabled: !current });
      await controller.refreshState();
      showNotice(true, `Closeout Telegram push ${!current ? "enabled" : "disabled"}.`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to update setting.");
    }
  };

  const handleCreateDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = decTitle.trim();
    if (!title || decBusy) return;
    setDecBusy(true);
    try {
      const targetNum = decTarget.trim() ? Number(decTarget.trim()) : null;
      await metisApi.createMnemosyneDecision({
        title,
        symbol: decSymbol.trim().toUpperCase(),
        target_price: targetNum && Number.isFinite(targetNum) && targetNum > 0 ? targetNum : null,
        rationale: decRationale.trim(),
        review_days: decDays,
        source: "manual",
      });
      setDecTitle("");
      setDecSymbol("");
      setDecTarget("");
      setDecRationale("");
      setDecisionFilter("open");
      await loadOverview(true);
      showNotice(true, "Decision card logged.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to log decision.");
    } finally {
      setDecBusy(false);
    }
  };

  const handleResolveDecision = async (
    id: number,
    payload: { status?: "open" | "played_out" | "changed_mind" | "archived"; snooze_days?: number }
  ) => {
    try {
      await metisApi.resolveMnemosyneDecision(id, payload);
      await loadOverview(true);
      showNotice(true, payload.snooze_days ? `Snoozed +${payload.snooze_days}d.` : `Marked ${payload.status?.replace("_", " ")}.`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Update failed.");
    }
  };

  const handleDeleteDecision = async (id: number) => {
    try {
      await metisApi.deleteMnemosyneDecision(id);
      setDecisions((prev) => prev.filter((d) => d.id !== id));
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleSubmitHandoff = async (e?: React.FormEvent, presetPrompt?: string) => {
    e?.preventDefault();
    const clean = (presetPrompt ?? handoffPrompt).trim();
    if (!clean || handoffBusy) return;
    setHandoffBusy(true);
    try {
      await metisApi.createMnemosyneHandoff({
        prompt: clean,
        engine: handoffEngine,
        source_channel: "studio",
      });
      if (!presetPrompt) setHandoffPrompt("");
      setSubTab("handoffs");
      await loadOverview(true);
      showNotice(true, `Handoff queued on ${handoffEngine === "gemini" ? "Gemini Cloud" : "Local 4090"}.`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to queue handoff.");
    } finally {
      setHandoffBusy(false);
    }
  };

  const handleCreatePlaybook = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pbName.trim() || !pbSteps.trim()) return;
    try {
      await metisApi.createMnemosynePlaybook({
        name: pbName.trim(),
        description: pbDesc.trim(),
        steps_markdown: pbSteps.trim(),
        engine: handoffEngine,
      });
      setPbName("");
      setPbDesc("");
      setPbSteps("");
      setPbFormOpen(false);
      await loadOverview(true);
      showNotice(true, "Playbook saved.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to save playbook.");
    }
  };

  const handleRunPlaybook = async (slug: string) => {
    try {
      await metisApi.runMnemosynePlaybook(slug, { target: pbTarget.trim(), engine: handoffEngine });
      setPbTarget("");
      await loadOverview(true);
      showNotice(true, `Dispatched playbook '${slug}'.`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Playbook run failed.");
    }
  };

  const handleDeleteHandoff = async (id: number) => {
    try {
      await metisApi.deleteMnemosyneHandoff(id);
      setHandoffs((prev) => prev.filter((h) => h.id !== id));
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleRunDream = async () => {
    setDreamBusy(true);
    try {
      await metisApi.runMnemosyneDream({ force: true, temperature: 1.05 });
      setDreamView("rem");
      await loadOverview(true);
      showNotice(true, "New grounded Dream synthesized.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Dream pass failed.");
    } finally {
      setDreamBusy(false);
    }
  };

  const handleRunNightmare = async () => {
    setNightmareBusy(true);
    try {
      await metisApi.runMnemosyneNightmare(true);
      setDreamView("nightmares");
      await loadOverview(true);
      showNotice(true, "Adversarial Nightmare stress-test generated.");
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Nightmare run failed.");
    } finally {
      setNightmareBusy(false);
    }
  };

  const handleDeleteDream = async (id: number) => {
    try {
      await metisApi.deleteMnemosyneDream(id);
      setDreams((prev) => prev.filter((d) => d.id !== id));
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleDeleteNightmare = async (id: number) => {
    try {
      await metisApi.deleteMnemosyneNightmare(id);
      setNightmares((prev) => prev.filter((n) => n.id !== id));
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Delete failed.");
    }
  };

  const handleAddTodo = async (title: string) => {
    try {
      await controller.createTask({ title: title.slice(0, 180), priority: 2 });
      showNotice(true, `Added todo: "${title.slice(0, 50)}"`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to add todo.");
    }
  };

  const handleSaveMemory = async (title: string, content: string, category = "note") => {
    try {
      await metisApi.createMemory({
        category,
        title: title.slice(0, 100),
        content: content.slice(0, 1200),
        importance: 3,
      });
      await controller.refreshState();
      showNotice(true, `Saved to Memory: "${title.slice(0, 50)}"`);
    } catch (err) {
      showNotice(false, err instanceof Error ? err.message : "Failed to save memory.");
    }
  };

  const handleSpeak = (text: string) => {
    try {
      controller.speakText?.(text);
    } catch {
      // ignore tts errors
    }
  };

  const tgEnabled = Boolean(controller.config?.closeout_telegram_enabled);
  const openDecisions = decisions.filter((d) => d.status === "open");
  const dueDecisions = openDecisions.filter((d) => d.is_due);
  const resolvedDecisions = decisions.filter((d) => d.status !== "open");
  const visibleDecisions =
    decisionFilter === "due" ? dueDecisions : decisionFilter === "resolved" ? resolvedDecisions : openDecisions;
  const memBadge = controller.pendingMemories.length + hygieneProposals.length;

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2.5">
      {/* Sub-navigation bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className={`inline-flex items-center gap-1 overflow-x-auto max-w-full rounded-lg border ${cls.border} bg-slate-950/70 p-0.5 text-[11px] font-semibold`}>
          {(
            [
              { id: "episodes" as const, label: "Episodes", icon: BookOpen, badge: episodes.length, accent: "bg-[#d4a853]/20 text-[#fde68a]" },
              {
                id: "decisions" as const,
                label: "Decisions",
                icon: Target,
                badge: dueDecisions.length > 0 ? dueDecisions.length : openDecisions.length,
                accent: dueDecisions.length > 0 ? "bg-rose-500/25 text-rose-200" : "bg-emerald-500/20 text-emerald-200",
              },
              {
                id: "handoffs" as const,
                label: "Handoffs",
                icon: Send,
                badge: activeHandoffCount > 0 ? activeHandoffCount : handoffs.length,
                accent: activeHandoffCount > 0 ? "bg-cyan-500/25 text-cyan-200 animate-pulse" : "bg-cyan-500/20 text-cyan-200",
              },
              { id: "dreams" as const, label: "Dreams", icon: Moon, badge: dreams.length + nightmares.length, accent: "bg-violet-500/25 text-violet-200" },
              {
                id: "memory" as const,
                label: "Memory",
                icon: Brain,
                badge: memBadge,
                accent: "bg-amber-500/25 text-amber-200",
              },
            ]
          ).map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSubTab(item.id)}
                className={`inline-flex items-center gap-1 rounded-md px-2 py-1 transition whitespace-nowrap shrink-0 ${
                  active ? item.accent : "text-slate-400 hover:text-slate-200"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{item.label}</span>
                {item.badge > 0 && (
                  <span className="px-1.5 rounded-full bg-slate-900/70 text-[9.5px] font-bold tabular-nums">
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {notice && (
          <div
            className={`text-[11px] font-medium px-2.5 py-1 rounded-md border ${
              notice.ok
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
                : "border-rose-500/35 bg-rose-500/10 text-rose-200"
            }`}
          >
            {notice.text}
          </div>
        )}
      </div>

      {/* Sub-view body */}
      {subTab === "memory" ? (
        <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
          {/* Semantic Brain, Hygiene & Vault Mirror Strip */}
          <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2.5`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <Cpu className="w-3.5 h-3.5 text-[#38bdf8]" />
                <span className="font-bold text-slate-100">Semantic Brain &amp; Hygiene</span>
                {semanticStatus && (
                  <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9.5px] font-mono text-cyan-200">
                    {semanticStatus.indexed_count}/{semanticStatus.active_count} vecs · {semanticStatus.links_count} links
                  </span>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => openInterview()}
                  className="inline-flex items-center gap-1 rounded-md border border-[#d4a853]/55 bg-[#d4a853]/20 hover:bg-[#d4a853]/30 px-2.5 py-1 text-[10px] font-bold text-[#f3dca6]"
                >
                  <Sparkles className="w-3 h-3" />
                  Play Zettel Interview
                </button>
                <div className="inline-flex items-center rounded-md border border-slate-700 bg-slate-950/80 p-0.5 text-[10px]">
                  <button
                    type="button"
                    onClick={() => setMemoryView("list")}
                    className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-semibold transition ${
                      memoryView === "list" ? "bg-slate-700/80 text-white" : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <List className="w-3 h-3" />
                    List
                  </button>
                  <button
                    type="button"
                    onClick={() => setMemoryView("graph")}
                    className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-semibold transition ${
                      memoryView === "graph" ? "bg-[#38bdf8]/25 text-cyan-200" : "text-slate-400 hover:text-slate-200"
                    }`}
                  >
                    <GitBranch className="w-3 h-3" />
                    Graph
                  </button>
                </div>
                <button
                  type="button"
                  disabled={reindexBusy}
                  onClick={() => void handleReindexSemantics()}
                  className="inline-flex items-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/10 hover:bg-cyan-500/20 px-2 py-1 text-[10px] font-semibold text-cyan-200 disabled:opacity-50"
                >
                  {reindexBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Cpu className="w-3 h-3" />}
                  Reindex CPU
                </button>
                <button
                  type="button"
                  disabled={hygieneBusy}
                  onClick={() => void handleRunHygiene()}
                  className="inline-flex items-center gap-1 rounded-md border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 px-2 py-1 text-[10px] font-semibold text-amber-200 disabled:opacity-50"
                >
                  {hygieneBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                  Run Hygiene
                </button>
                <button
                  type="button"
                  disabled={vaultBusy}
                  onClick={() => void handleSyncVault()}
                  title={`Mirror to ${vaultPath}`}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 hover:bg-slate-800 px-2 py-1 text-[10px] font-semibold text-slate-200 disabled:opacity-50"
                >
                  {vaultBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <FolderSync className="w-3 h-3" />}
                  Sync Vault
                </button>
              </div>
            </div>

            {/* 1-Click Suite Seeder + Typed Link Classifier */}
            <div className="flex flex-wrap items-center gap-1.5 pt-1.5 border-t border-slate-800/75 text-[10px]">
              <span className="font-bold uppercase tracking-wider text-slate-400 mr-1">
                Auto-Seed:
              </span>
              {(
                [
                  { id: "alpha", label: "Seed Alpha" },
                  { id: "clips", label: "Seed Clips" },
                  { id: "debates", label: "Seed Debates" },
                  { id: "cogworks", label: "Seed CogWorks" },
                ] as const
              ).map((src) => (
                <button
                  key={src.id}
                  type="button"
                  disabled={seedBusy !== null}
                  onClick={() => void handleSeedZettels(src.id)}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700/80 bg-slate-900/70 hover:border-[#d4a853]/50 hover:text-[#f3dca6] px-2 py-0.5 font-semibold text-slate-300 disabled:opacity-50"
                >
                  {seedBusy === src.id ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : <Plus className="w-2.5 h-2.5" />}
                  {src.label}
                </button>
              ))}
              <button
                type="button"
                disabled={classifyBusy}
                onClick={() => void handleClassifyLinks()}
                className="ml-auto inline-flex items-center gap-1 rounded-md border border-violet-500/40 bg-violet-500/15 hover:bg-violet-500/25 px-2 py-0.5 font-semibold text-violet-200 disabled:opacity-50"
              >
                {classifyBusy ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : <Link2 className="w-2.5 h-2.5" />}
                Label Links
              </button>
            </div>

            {hygieneProposals.length > 0 && (
              <div className="space-y-1.5 pt-1 border-t border-slate-800/80">
                <div className="text-[10px] font-bold uppercase tracking-wider text-amber-300">
                  Pending Hygiene Diffs ({hygieneProposals.length})
                </div>
                {hygieneProposals.map((p) => (
                  <div key={p.id} className="rounded-lg border border-amber-500/30 bg-slate-950/75 p-2.5 space-y-1.5 text-[11px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-200 text-[9.5px] font-bold uppercase">
                          {p.kind}
                        </span>
                        <span className="font-semibold text-slate-100">{p.proposed_title || `Memory #${p.source_ids.join(", #")}`}</span>
                      </div>
                      <span className="text-[9.5px] text-slate-500">src #{p.source_ids.join(", #")}</span>
                    </div>
                    <p className="text-slate-400">{p.reason}</p>
                    {p.proposed_content && (
                      <p className="rounded bg-slate-900/90 border border-slate-800 p-2 text-slate-300 line-clamp-3">
                        {p.proposed_content}
                      </p>
                    )}
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() =>
                          void metisApi.approveHygieneProposal(p.id).then(async () => {
                            await controller.refreshState();
                            await loadOverview(true);
                            showNotice(true, "Hygiene diff applied (old version archived bi-temporally).");
                          })
                        }
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 text-[10px] font-semibold"
                      >
                        <Check className="w-3 h-3" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          void metisApi.dismissHygieneProposal(p.id).then(() => loadOverview(true))
                        }
                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-[10px]"
                      >
                        Dismiss
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
          {memoryView === "graph" ? (
            <MetisZettelGraph
              refreshToken={graphRefreshToken}
              onStartBridgeInterview={(aId, bId, titleA, titleB) =>
                openInterview({
                  deck: "bridge",
                  topic: `Bridge: ${titleA} × ${titleB}`,
                  bridgeIds: [aId, bId],
                })
              }
            />
          ) : (
            memoryChildren
          )}
          {localInterviewOpen && (
            <MetisZettelInterviewStage
              controller={controller}
              initialTopic={localInterviewOpen.topic}
              initialDeck={localInterviewOpen.deck}
              initialBridgeIds={localInterviewOpen.bridgeIds}
              onClose={() => setLocalInterviewOpen(null)}
              onCommitted={() => {
                setGraphRefreshToken((n) => n + 1);
                void loadOverview(true);
              }}
            />
          )}
        </div>
      ) : (
        <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
          {/* EPISODES + COLLAPSIBLE 48H TRAIL + POCKET BRIEFS */}
          {subTab === "episodes" && (
            <>
              <div className={`rounded-xl border ${cls.border} bg-slate-950/55 overflow-hidden`}>
                <button
                  type="button"
                  onClick={() => setTrailOpen((v) => !v)}
                  className="w-full px-3 py-2 flex items-center justify-between gap-2 text-left hover:bg-slate-900/60 transition"
                >
                  <div className="flex flex-wrap items-center gap-2 min-w-0 text-[11px]">
                    <Activity className="w-3.5 h-3.5 text-[#38bdf8] shrink-0" />
                    <span className="font-semibold text-slate-200">48h Trail &amp; Suite Pulse</span>
                    <span className="text-[10px] text-slate-500 tabular-nums">{activity.length} events</span>
                    {crossSuite?.cogworks?.online && (
                      <span className="hidden sm:inline px-1.5 py-0.5 rounded bg-sky-500/10 border border-sky-500/25 text-[9.5px] text-sky-200">
                        CogWorks {crossSuite.cogworks.due_total} due
                      </span>
                    )}
                    {crossSuite?.atlas?.online && (
                      <span className="hidden sm:inline px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[9.5px] text-slate-300">
                        AdGuard {crossSuite.atlas.adguard_protection ? "on" : "paused"}
                      </span>
                    )}
                    {crossSuite?.dude_page?.online && (
                      <span className="hidden sm:inline px-1.5 py-0.5 rounded bg-emerald-500/10 border border-emerald-500/25 text-[9.5px] text-emerald-200">
                        {crossSuite.dude_page.live_count} live
                      </span>
                    )}
                  </div>
                  {trailOpen ? <ChevronUp className="w-3.5 h-3.5 text-slate-400 shrink-0" /> : <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />}
                </button>
                {trailOpen && (
                  <div className="border-t border-slate-800/80 px-3 py-2.5 text-[11px]">
                    {activity.length === 0 ? (
                      <div className="text-slate-500">No trail events logged yet — browse Alpha, Briefcase, or save a clip.</div>
                    ) : (
                      <div className="flex flex-wrap gap-1.5">
                        {activity.slice(0, 14).map((ev) => (
                          <button
                            key={ev.id}
                            type="button"
                            onClick={() => ev.action_hash && onNavigateMain?.(ev.action_hash)}
                            className="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg border border-slate-800 bg-slate-900/80 hover:border-[#38bdf8]/45 text-left transition"
                          >
                            <span className="text-[9.5px] uppercase font-bold text-[#38bdf8]/80">{ev.app_id}</span>
                            <span className="text-slate-200 truncate max-w-[160px]">{ev.title}</span>
                            <span className="text-[9.5px] text-slate-500 tabular-nums">{fmtRelativeTime(ev.created_at)}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Sleep-Time Pocket Briefs */}
              <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-bold text-slate-100 flex items-center gap-1.5">
                    <Zap className="w-3.5 h-3.5 text-cyan-300" />
                    Sleep-Time Pocket Briefs ({pocketBriefs.length})
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={briefsBusy}
                      onClick={() => void handleRunBriefs()}
                      className="inline-flex items-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/10 hover:bg-cyan-500/20 px-2 py-1 text-[10px] font-semibold text-cyan-200 disabled:opacity-50"
                    >
                      {briefsBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Zap className="w-3 h-3" />}
                      Pre-Compute Briefs
                    </button>
                    <button
                      type="button"
                      disabled={vaultBusy}
                      onClick={() => void handleSyncVault()}
                      title={`Mirror to ${vaultPath}`}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 hover:bg-slate-800 px-2 py-1 text-[10px] font-semibold text-slate-200 disabled:opacity-50"
                    >
                      {vaultBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <FolderSync className="w-3 h-3" />}
                      Vault
                    </button>
                  </div>
                </div>
                {pocketBriefs.length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {pocketBriefs.slice(0, 4).map((b) => (
                      <div key={b.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5 space-y-1 text-[11px]">
                        <div className="flex items-center justify-between gap-1.5">
                          <span className="font-bold text-cyan-200 truncate">{b.title}</span>
                          <span className="text-[9px] uppercase px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 shrink-0">{b.kind}</span>
                        </div>
                        <p className="text-slate-300 leading-snug">{b.summary}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 flex flex-wrap items-center justify-between gap-2`}>
                <div className="min-w-0">
                  <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                    <BookOpen className="w-3.5 h-3.5 text-[#d4a853]" />
                    Daily Episodes &amp; 6 PM Closeout
                  </div>
                  <div className={`text-[10.5px] ${cls.textMuted}`}>
                    Rolling 7-day continuity injected into Metis — combines chats, debates, decisions, todos &amp; the 6 PM pick.
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <label className="inline-flex items-center gap-1.5 text-[10.5px] text-slate-300 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={tgEnabled}
                      onChange={() => void handleToggleCloseoutTelegram()}
                      className="rounded border-slate-600 bg-slate-900 accent-[#d4a853]"
                    />
                    Telegram
                  </label>
                  <button
                    type="button"
                    disabled={closeoutBusy}
                    onClick={() => void handleRunCloseout()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#d4a853]/45 bg-[#d4a853]/15 hover:bg-[#d4a853]/25 px-2.5 py-1 text-[11px] font-semibold text-[#fde68a] disabled:opacity-50 transition"
                  >
                    {closeoutBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                    Run 6 PM Closeout
                  </button>
                </div>
              </div>

              {loading && episodes.length === 0 ? (
                <div className="py-10 text-center text-xs text-slate-400">
                  <Loader2 className="w-4 h-4 animate-spin inline mr-1.5" />
                  Loading episodes…
                </div>
              ) : episodes.length === 0 ? (
                <div className={`rounded-xl border ${cls.border} bg-slate-950/40 p-6 text-center text-xs text-slate-400`}>
                  No Daily Episodes yet. Click <strong className="text-[#fde68a]">Run 6 PM Closeout</strong> above or type <code className="text-cyan-300">/closeout</code> in Chat.
                </div>
              ) : (
                episodes.map((ep) => (
                  <article key={ep.id} className={`rounded-xl border ${cls.border} bg-[#09101d]/80 p-3.5 space-y-2.5`}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="px-1.5 py-0.5 rounded bg-[#d4a853]/15 border border-[#d4a853]/35 text-[10px] font-bold text-[#fde68a] tabular-nums">
                            {ep.episode_date}
                          </span>
                          {(ep.pick_summary?.rising_star || ep.pick_summary?.floundering) && (
                            <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[10px] font-semibold text-cyan-200">
                              +{ep.pick_summary.rising_star || "—"} / -{ep.pick_summary.floundering || "—"}
                            </span>
                          )}
                          {ep.source_model && <span className="text-[9.5px] text-slate-500 font-mono">{ep.source_model}</span>}
                        </div>
                        <h3 className="mt-1 text-sm font-bold text-slate-100">{ep.title}</h3>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleSpeak(`${ep.title}. ${ep.narrative}`)}
                        title="Read episode aloud"
                        className="p-1.5 rounded-lg border border-slate-800 bg-slate-900 text-amber-200 hover:border-[#d4a853]/50"
                      >
                        <Volume2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-300">{ep.narrative}</p>
                    {ep.highlights.length > 0 && (
                      <ul className="space-y-1 text-[11px] text-slate-400 list-disc pl-4">
                        {ep.highlights.map((h, i) => <li key={i}>{h}</li>)}
                      </ul>
                    )}
                    {ep.carry_forward.length > 0 && (
                      <div className="pt-2 border-t border-slate-800/80 space-y-1">
                        <div className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Carry Forward</div>
                        {ep.carry_forward.map((cf, i) => (
                          <div key={i} className="flex items-center justify-between gap-2 text-[11px] text-slate-200">
                            <span className="min-w-0 truncate">• {cf}</span>
                            <button
                              type="button"
                              onClick={() => void handleAddTodo(cf)}
                              className="shrink-0 inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-emerald-500/20 border border-slate-700 hover:border-emerald-500/40 text-[9.5px] font-semibold text-slate-300 hover:text-emerald-200 transition"
                            >
                              <Plus className="w-2.5 h-2.5" />
                              Todo
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </article>
                ))
              )}
            </>
          )}

          {/* DECISIONS */}
          {subTab === "decisions" && (
            <>
              <form onSubmit={(e) => void handleCreateDecision(e)} className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2`}>
                <div className="flex items-center justify-between gap-2">
                  <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                    <Target className="w-3.5 h-3.5 text-emerald-400" />
                    Log Decision Card
                  </div>
                  <span className="text-[10px] text-slate-500">Auto-captures Antechamber, Target Lock &amp; Debate verdicts</span>
                </div>
                <input
                  type="text"
                  value={decTitle}
                  onChange={(e) => setDecTitle(e.target.value)}
                  placeholder="Call to revisit (e.g. Wait for NVDA under $135 before adding)…"
                  className={`w-full rounded-lg border px-3 py-1.5 text-xs outline-none ${cls.input}`}
                />
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                  <input
                    type="text"
                    value={decSymbol}
                    onChange={(e) => setDecSymbol(e.target.value.toUpperCase())}
                    placeholder="Ticker (opt)"
                    className={`rounded-lg border px-2.5 py-1 text-[11px] outline-none ${cls.input}`}
                  />
                  <input
                    type="number"
                    step="0.01"
                    value={decTarget}
                    onChange={(e) => setDecTarget(e.target.value)}
                    placeholder="Target $ (opt)"
                    className={`rounded-lg border px-2.5 py-1 text-[11px] outline-none ${cls.input}`}
                  />
                  <select
                    value={decDays}
                    onChange={(e) => setDecDays(Number(e.target.value))}
                    className={`rounded-lg border px-2 py-1 text-[11px] outline-none ${cls.input}`}
                  >
                    <option value={7}>Review in 7d</option>
                    <option value={14}>Review in 14d</option>
                    <option value={30}>Review in 30d</option>
                    <option value={90}>Review in 90d</option>
                  </select>
                  <button
                    type="submit"
                    disabled={decBusy || !decTitle.trim()}
                    className={`inline-flex items-center justify-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold disabled:opacity-45 ${cls.accentBtn}`}
                  >
                    {decBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Plus className="w-3 h-3" />}
                    Track
                  </button>
                </div>
                <input
                  type="text"
                  value={decRationale}
                  onChange={(e) => setDecRationale(e.target.value)}
                  placeholder="Optional rationale / thesis…"
                  className={`w-full rounded-lg border px-2.5 py-1 text-[11px] outline-none ${cls.input}`}
                />
              </form>

              <div className="flex items-center gap-1 text-[10.5px] font-semibold">
                {(
                  [
                    { id: "open" as const, label: `Open (${openDecisions.length})` },
                    { id: "due" as const, label: `Due (${dueDecisions.length})` },
                    { id: "resolved" as const, label: `Resolved (${resolvedDecisions.length})` },
                  ]
                ).map((f) => (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => setDecisionFilter(f.id)}
                    className={`rounded-md px-2.5 py-1 transition ${
                      decisionFilter === f.id
                        ? f.id === "due" && dueDecisions.length > 0
                          ? "bg-rose-500/20 text-rose-200 border border-rose-500/40"
                          : "bg-slate-800 text-slate-100 border border-slate-700"
                        : "text-slate-400 hover:text-slate-200 border border-transparent"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>

              {visibleDecisions.length === 0 ? (
                <div className={`rounded-xl border ${cls.border} bg-slate-950/40 p-6 text-center text-xs text-slate-400`}>
                  {decisionFilter === "due" ? "No decision reviews due right now." : decisionFilter === "resolved" ? "No resolved decisions yet." : "No open Decision Cards yet."}
                </div>
              ) : (
                visibleDecisions.map((d) => (
                  <article key={d.id} className={`rounded-xl border ${d.is_due ? "border-rose-500/40" : cls.border} bg-[#09101d]/85 p-3 space-y-2`}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5 text-[9.5px] font-semibold">
                          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">{decisionSourceLabel(d.source)}</span>
                          {d.symbol && (
                            <button type="button" onClick={() => onNavigateMain?.(`#/stock/${d.symbol}`)} className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200">
                              {d.symbol}
                            </button>
                          )}
                          <span className={`inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded tabular-nums ${d.is_due ? "bg-rose-500/20 text-rose-200 border border-rose-500/40" : d.status !== "open" ? "bg-emerald-500/15 text-emerald-200" : "bg-slate-900 text-slate-400 border border-slate-700"}`}>
                            <Clock className="w-2.5 h-2.5" />
                            {d.status !== "open" ? d.status.replace("_", " ") : d.is_due ? `Due ${d.review_at}` : `Check ${d.review_at}`}
                          </span>
                        </div>
                        <h3 className="mt-1 text-xs font-bold text-slate-100">{d.title}</h3>
                        {d.rationale && <p className="mt-0.5 text-[11px] text-slate-400">{d.rationale}</p>}
                      </div>
                      <button type="button" onClick={() => void handleDeleteDecision(d.id)} className="p-1 rounded text-slate-500 hover:text-rose-300 hover:bg-slate-800">
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                    {(d.entry_price != null || d.current_price != null || d.target_price != null) && (
                      <div className="flex flex-wrap items-center gap-2 text-[10.5px] tabular-nums">
                        {d.entry_price != null && d.current_price != null && (
                          <span className="px-2 py-0.5 rounded bg-slate-950/70 border border-slate-800 text-slate-300">
                            ${d.entry_price.toFixed(2)} → ${d.current_price.toFixed(2)}{" "}
                            <strong className={(d.price_delta_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>
                              ({(d.price_delta_pct ?? 0) >= 0 ? "+" : ""}{(d.price_delta_pct ?? 0).toFixed(1)}%)
                            </strong>
                          </span>
                        )}
                        {d.target_price != null && (
                          <span className="px-2 py-0.5 rounded bg-[#d4a853]/10 border border-[#d4a853]/30 text-[#fde68a]">Target ${d.target_price.toFixed(2)}</span>
                        )}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-800/80">
                      {d.status === "open" ? (
                        <>
                          <button type="button" onClick={() => void handleResolveDecision(d.id, { status: "played_out" })} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-emerald-500/35 bg-emerald-500/10 text-[10px] font-semibold text-emerald-200">
                            <CheckCircle2 className="w-3 h-3" />Played Out
                          </button>
                          <button type="button" onClick={() => void handleResolveDecision(d.id, { status: "changed_mind" })} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-amber-500/35 bg-amber-500/10 text-[10px] font-semibold text-amber-200">
                            <XCircle className="w-3 h-3" />Changed Mind
                          </button>
                          <button type="button" onClick={() => void handleResolveDecision(d.id, { snooze_days: 14 })} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[10px] font-semibold text-slate-300">+14d</button>
                        </>
                      ) : (
                        <button type="button" onClick={() => void handleResolveDecision(d.id, { status: "open" })} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[10px] font-semibold text-slate-300">
                          <RotateCcw className="w-3 h-3" />Reopen
                        </button>
                      )}
                      <button type="button" onClick={() => onStartDebate?.(d.symbol ? `${d.symbol}: ${d.title}` : d.title)} className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-rose-500/35 bg-rose-500/10 text-[10px] font-semibold text-rose-200">
                        <Scale className="w-3 h-3" />Debate
                      </button>
                    </div>
                  </article>
                ))
              )}
            </>
          )}

          {/* HANDOFFS + PROCEDURAL PLAYBOOKS */}
          {subTab === "handoffs" && (
            <>
              <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-bold text-slate-100 flex items-center gap-1.5">
                    <Wrench className="w-3.5 h-3.5 text-[#d4a853]" />
                    Procedural Playbooks ({playbooks.length})
                  </span>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      value={pbTarget}
                      onChange={(e) => setPbTarget(e.target.value)}
                      placeholder="Target (e.g. NVDA)"
                      className={`w-28 rounded border px-2 py-0.5 text-[10px] outline-none ${cls.input}`}
                    />
                    <button
                      type="button"
                      onClick={() => setPbFormOpen((v) => !v)}
                      className="inline-flex items-center gap-0.5 rounded border border-slate-700 bg-slate-900 hover:bg-slate-800 px-2 py-0.5 text-[10px] font-semibold text-slate-200"
                    >
                      <Plus className="w-2.5 h-2.5" />
                      New
                    </button>
                  </div>
                </div>

                {pbFormOpen && (
                  <form onSubmit={(e) => void handleCreatePlaybook(e)} className="space-y-1.5 pt-2 border-t border-slate-800">
                    <input type="text" value={pbName} onChange={(e) => setPbName(e.target.value)} placeholder="Playbook name" className={`w-full rounded border px-2.5 py-1 text-[11px] outline-none ${cls.input}`} />
                    <input type="text" value={pbDesc} onChange={(e) => setPbDesc(e.target.value)} placeholder="Short description" className={`w-full rounded border px-2.5 py-1 text-[11px] outline-none ${cls.input}`} />
                    <textarea rows={2} value={pbSteps} onChange={(e) => setPbSteps(e.target.value)} placeholder="1. Step one\n2. Step two..." className={`w-full rounded border px-2.5 py-1 text-[11px] outline-none ${cls.input}`} />
                    <button type="submit" className={`rounded px-2.5 py-1 text-[10.5px] font-bold ${cls.accentBtn}`}>Save Playbook</button>
                  </form>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                  {playbooks.map((pb) => (
                    <div key={pb.id} className="rounded-lg border border-slate-800 bg-slate-950/65 p-2 flex flex-col justify-between gap-1.5">
                      <div>
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-[11px] font-bold text-slate-100 truncate">{pb.name}</span>
                          <span className="text-[9px] font-mono text-slate-500">/{pb.slug}</span>
                        </div>
                        <p className="text-[10px] text-slate-400 line-clamp-2">{pb.description}</p>
                      </div>
                      <div className="flex items-center justify-between gap-1">
                        <div className="flex items-center gap-1">
                          <button type="button" onClick={() => void handleRunPlaybook(pb.slug)} className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-[9.5px] font-semibold text-cyan-200">
                            <Play className="w-2.5 h-2.5" />Run
                          </button>
                          <button type="button" onClick={() => void metisApi.voteMnemosynePlaybook(pb.id, "up").then(() => loadOverview(true))} className="p-0.5 text-slate-500 hover:text-emerald-300" title={`Upvotes: ${pb.upvotes}`}>
                            <ThumbsUp className="w-3 h-3" />
                          </button>
                          <button type="button" onClick={() => void metisApi.voteMnemosynePlaybook(pb.id, "down").then(() => loadOverview(true))} className="p-0.5 text-slate-500 hover:text-rose-300" title={`Downvotes: ${pb.downvotes}`}>
                            <ThumbsDown className="w-3 h-3" />
                          </button>
                        </div>
                        <button type="button" onClick={() => void metisApi.deleteMnemosynePlaybook(pb.id).then(() => loadOverview(true))} className="p-0.5 text-slate-600 hover:text-rose-300">
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <form onSubmit={(e) => void handleSubmitHandoff(e)} className={`rounded-xl border ${cls.border} ${cls.sub} p-3 space-y-2`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className={`${isStage ? "text-sm" : "text-xs"} font-bold text-slate-100 flex items-center gap-1.5`}>
                    <Send className="w-3.5 h-3.5 text-cyan-400" />
                    Async Handoff (Desk Memo)
                  </div>
                  <div className="inline-flex rounded-lg border border-slate-700/80 bg-slate-950/70 p-0.5 text-[10px] font-semibold">
                    <button type="button" onClick={() => setHandoffEngine("local")} className={`px-2 py-0.5 rounded transition ${handoffEngine === "local" ? "bg-cyan-500/25 text-cyan-200" : "text-slate-400 hover:text-slate-200"}`}>Local 4090</button>
                    <button type="button" onClick={() => setHandoffEngine("gemini")} className={`px-2 py-0.5 rounded transition ${handoffEngine === "gemini" ? "bg-[#d4a853]/25 text-[#fde68a]" : "text-slate-400 hover:text-slate-200"}`}>Gemini Cloud</button>
                  </div>
                </div>
                <textarea rows={2} value={handoffPrompt} onChange={(e) => setHandoffPrompt(e.target.value)} placeholder="Toss Metis a brief to research in the background..." className={`w-full rounded-lg border px-3 py-2 text-xs outline-none resize-none ${cls.input}`} />
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] text-slate-500">Or <code className="text-cyan-300">/handoff &lt;brief&gt; [--gemini]</code> · <code className="text-cyan-300">/run &lt;slug&gt;</code></span>
                  <button type="submit" disabled={handoffBusy || !handoffPrompt.trim()} className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-bold disabled:opacity-45 ${cls.accentBtn}`}>
                    {handoffBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
                    Queue Memo
                  </button>
                </div>
              </form>

              {handoffs.map((h) => (
                <article key={h.id} className={`rounded-xl border ${cls.border} bg-[#09101d]/80 p-3.5 space-y-2.5`}>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold uppercase ${h.status === "done" ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200" : h.status === "error" ? "border-rose-500/40 bg-rose-500/15 text-rose-200" : "border-cyan-500/40 bg-cyan-500/15 text-cyan-200"}`}>
                          {h.status === "running" || h.status === "queued" ? <span className="inline-flex items-center gap-1"><Loader2 className="w-2.5 h-2.5 animate-spin" />{h.status}</span> : h.status}
                        </span>
                        <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[9.5px] font-semibold text-slate-300">{h.engine === "gemini" ? "Gemini Cloud" : "Local 4090"}</span>
                        {h.model_used && <span className="text-[9.5px] text-slate-500 font-mono">{h.model_used}</span>}
                      </div>
                      <h3 className="mt-1 text-sm font-bold text-slate-100">{h.title}</h3>
                    </div>
                    <button type="button" onClick={() => void handleDeleteHandoff(h.id)} className="p-1 rounded text-slate-500 hover:text-rose-300 hover:bg-slate-800"><Trash2 className="w-3.5 h-3.5" /></button>
                  </div>
                  {h.status === "error" && h.error_text && <div className="rounded-lg border border-rose-500/35 bg-rose-500/10 px-2.5 py-1.5 text-[11px] text-rose-200">{h.error_text}</div>}
                  {h.summary && <p className="text-xs font-medium text-cyan-100/90">{h.summary}</p>}
                  {h.memo_markdown && (
                    <div className="text-xs text-slate-300 bg-slate-950/60 border border-slate-800/80 rounded-lg p-3">
                      <FormattedMarkdown content={h.memo_markdown} size="compact" onNavigateHash={onNavigateMain} />
                    </div>
                  )}
                  {h.sources.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {h.sources.map((src, i) =>
                        src.url ? (
                          <a key={i} href={src.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-slate-700 bg-slate-900 text-[10px] text-cyan-300">
                            {src.label}<ExternalLink className="w-2.5 h-2.5" />
                          </a>
                        ) : src.hash ? (
                          <button key={i} type="button" onClick={() => onNavigateMain?.(src.hash!)} className="px-2 py-0.5 rounded-full border border-slate-700 bg-slate-900 text-[10px] text-[#fde68a]">{src.label}</button>
                        ) : null
                      )}
                    </div>
                  )}
                  {h.status === "done" && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80">
                      <button type="button" onClick={() => onStartDebate?.(h.title)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-rose-500/35 bg-rose-500/10 text-[10.5px] font-semibold text-rose-200"><Scale className="w-3 h-3" />Debate</button>
                      <button type="button" onClick={() => void handleAddTodo(h.suggested_actions[0] || `Review memo: ${h.title}`)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-emerald-500/35 bg-emerald-500/10 text-[10.5px] font-semibold text-emerald-200"><Plus className="w-3 h-3" />Todo</button>
                      <button type="button" onClick={() => void handleSaveMemory(h.title, h.summary || h.memo_markdown.slice(0, 600))} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700 bg-slate-900 text-[10.5px] font-semibold text-slate-200"><BookmarkPlus className="w-3 h-3" />Save Memory</button>
                      <button type="button" onClick={() => handleSpeak(`${h.title}. ${h.summary || h.memo_markdown.slice(0, 500)}`)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700 bg-slate-900 text-[10.5px] font-semibold text-amber-200"><Volume2 className="w-3 h-3" />Speak</button>
                    </div>
                  )}
                </article>
              ))}
            </>
          )}

          {/* DREAMS & WEEKLY NIGHTMARES */}
          {subTab === "dreams" && (
            <>
              <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3 flex flex-wrap items-center justify-between gap-2`}>
                <div className="inline-flex rounded-lg border border-slate-700/80 bg-slate-950/70 p-0.5 text-[10.5px] font-semibold">
                  <button type="button" onClick={() => setDreamView("rem")} className={`px-2.5 py-1 rounded transition ${dreamView === "rem" ? "bg-violet-500/25 text-violet-200" : "text-slate-400 hover:text-slate-200"}`}>
                    REM Dreams ({dreams.length})
                  </button>
                  <button type="button" onClick={() => setDreamView("nightmares")} className={`px-2.5 py-1 rounded transition ${dreamView === "nightmares" ? "bg-rose-500/25 text-rose-200" : "text-slate-400 hover:text-slate-200"}`}>
                    Nightmares ({nightmares.length})
                  </button>
                </div>
                <div className="flex items-center gap-1.5">
                  <button type="button" disabled={dreamBusy} onClick={() => void handleRunDream()} className="inline-flex items-center gap-1 rounded-lg border border-violet-500/45 bg-violet-500/15 hover:bg-violet-500/25 px-2.5 py-1 text-[10.5px] font-semibold text-violet-200 disabled:opacity-50">
                    {dreamBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <Moon className="w-3 h-3" />}
                    Dream Now
                  </button>
                  <button type="button" disabled={nightmareBusy} onClick={() => void handleRunNightmare()} className="inline-flex items-center gap-1 rounded-lg border border-rose-500/45 bg-rose-500/15 hover:bg-rose-500/25 px-2.5 py-1 text-[10.5px] font-semibold text-rose-200 disabled:opacity-50">
                    {nightmareBusy ? <Loader2 className="w-3 h-3 animate-spin" /> : <ShieldAlert className="w-3 h-3" />}
                    Run Nightmare
                  </button>
                </div>
              </div>

              {dreamView === "rem" ? (
                dreams.length === 0 ? (
                  <div className={`rounded-xl border ${cls.border} bg-slate-950/40 p-6 text-center text-xs text-slate-400`}>
                    No Dreams yet. Click <strong className="text-violet-200">Dream Now</strong> or type <code className="text-cyan-300">/dream</code> in Chat.
                  </div>
                ) : (
                  dreams.map((dream) => (
                    <article key={dream.id} className="rounded-xl border border-violet-500/25 bg-[#09101d]/85 p-3.5 space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="px-1.5 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-[10px] font-bold text-violet-200 tabular-nums">{dream.dream_date}</span>
                            <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[9.5px] font-mono text-slate-300">temp {dream.temperature.toFixed(2)}</span>
                            {dream.model_used && <span className="text-[9.5px] text-slate-500 font-mono">{dream.model_used}</span>}
                          </div>
                          <h3 className="mt-1 text-sm font-bold text-slate-100">{dream.title}</h3>
                        </div>
                        <button type="button" onClick={() => void handleDeleteDream(dream.id)} className="p-1 rounded text-slate-500 hover:text-rose-300 hover:bg-slate-800"><Trash2 className="w-3.5 h-3.5" /></button>
                      </div>
                      <div className="space-y-2.5">
                        {dream.connections.map((conn, idx) => (
                          <div key={idx} className="rounded-lg border border-slate-800/90 bg-slate-950/65 p-3 space-y-2">
                            <div className="text-xs font-bold text-violet-100">{conn.title}</div>
                            <p className="text-[11.5px] leading-relaxed text-slate-300">{conn.insight}</p>
                            {conn.angle && <p className="text-[11px] italic text-amber-200/85">Probe: {conn.angle}</p>}
                            {conn.sources?.length > 0 && (
                              <div className="flex flex-wrap gap-1">
                                {conn.sources.map((src, sIdx) => (
                                  <button key={sIdx} type="button" onClick={() => src.hash && onNavigateMain?.(src.hash)} className="px-2 py-0.5 rounded-full border border-slate-700/90 bg-slate-900 text-[9.5px] text-cyan-200">
                                    {src.kind}: {src.label}
                                  </button>
                                ))}
                              </div>
                            )}
                            <div className="flex flex-wrap items-center gap-1.5 pt-1">
                              <button type="button" onClick={() => onStartDebate?.(conn.debate_topic || conn.title)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-rose-500/35 bg-rose-500/10 text-[10px] font-semibold text-rose-200"><Scale className="w-3 h-3" />Debate This</button>
                              <button type="button" onClick={() => void handleSubmitHandoff(undefined, conn.handoff_prompt || conn.title)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-cyan-500/35 bg-cyan-500/10 text-[10px] font-semibold text-cyan-200"><Send className="w-3 h-3" />Handoff</button>
                              <button type="button" onClick={() => void handleSaveMemory(conn.title, `${conn.insight}\nProbe: ${conn.angle}`)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700 bg-slate-900 text-[10px] font-semibold text-slate-200"><BookmarkPlus className="w-3 h-3" />Save Memory</button>
                              <button type="button" onClick={() => handleSpeak(`${conn.title}. ${conn.insight} ${conn.angle}`)} className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-700 bg-slate-900 text-[10px] font-semibold text-amber-200"><Volume2 className="w-3 h-3" />Speak</button>
                            </div>
                          </div>
                        ))}
                      </div>
                    </article>
                  ))
                )
              ) : nightmares.length === 0 ? (
                <div className={`rounded-xl border ${cls.border} bg-slate-950/40 p-6 text-center text-xs text-slate-400`}>
                  No Adversarial Nightmares yet. Runs weekly Sunday night — or click <strong className="text-rose-200">Run Nightmare</strong>.
                </div>
              ) : (
                nightmares.map((nm) => (
                  <article key={nm.id} className="rounded-xl border border-rose-500/35 bg-[#09101d]/90 p-3.5 space-y-2.5">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-1.5">
                          <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/40 text-[10px] font-bold text-rose-200">{nm.run_date}</span>
                          {nm.model_used && <span className="text-[9.5px] text-slate-500 font-mono">{nm.model_used}</span>}
                        </div>
                        <h3 className="mt-1 text-sm font-bold text-slate-100">{nm.title}</h3>
                      </div>
                      <button type="button" onClick={() => void handleDeleteNightmare(nm.id)} className="p-1 rounded text-slate-500 hover:text-rose-300 hover:bg-slate-800"><Trash2 className="w-3.5 h-3.5" /></button>
                    </div>
                    <p className="text-xs leading-relaxed text-slate-300">{nm.shock_scenario}</p>
                    {nm.vulnerabilities.length > 0 && (
                      <div className="space-y-1 text-[11px]">
                        <div className="text-[9.5px] font-bold uppercase tracking-wider text-rose-300">Vulnerabilities</div>
                        {nm.vulnerabilities.map((v, i) => (
                          <div key={i} className="rounded border border-slate-800 bg-slate-950/60 px-2.5 py-1.5">
                            <strong className="text-slate-100">{v.target}:</strong> <span className="text-slate-400">{v.impact}</span>
                          </div>
                        ))}
                      </div>
                    )}
                    {nm.broken_rules.length > 0 && (
                      <ul className="space-y-0.5 text-[11px] text-amber-200/90 list-disc pl-4">
                        {nm.broken_rules.map((r, i) => <li key={i}>{r}</li>)}
                      </ul>
                    )}
                    {nm.mitigations.length > 0 && (
                      <ul className="space-y-0.5 text-[11px] text-emerald-200/90 list-disc pl-4">
                        {nm.mitigations.map((m, i) => <li key={i}>{m}</li>)}
                      </ul>
                    )}
                    <div className="pt-1 border-t border-slate-800/80">
                      <button type="button" onClick={() => onStartDebate?.(nm.debate_topic || nm.title)} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-rose-500/40 bg-rose-500/15 hover:bg-rose-500/25 text-[10.5px] font-semibold text-rose-200">
                        <Scale className="w-3 h-3" />Debate This Shock
                      </button>
                    </div>
                  </article>
                ))
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
};
