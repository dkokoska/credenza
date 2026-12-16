import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Bot,
  ChevronDown,
  ChevronRight,
  Cpu,
  ExternalLink,
  Lightbulb,
  MessageSquarePlus,
  Mic,
  Play,
  Send,
  Trash2,
} from "lucide-react";
import type { AppId } from "../types";
import { FormattedMarkdown } from "./FormattedMarkdown";
import { LiveVoicePanel } from "./LiveVoicePanel";

export interface AgentSamplePrompt {
  id: string;
  tag: string;
  level: string;
  title: string;
  what_you_learn: string;
  prompt: string;
}

export interface AgentMeta {
  app_id: string;
  title: string;
  subtitle: string;
  accent: string;
  tools: string[];
  sample_prompts: AgentSamplePrompt[];
}

export interface AgentToolStep {
  tool: string;
  status: string;
  summary: string;
  duration_ms: number;
}

export interface AgentActionCard {
  id: string;
  title: string;
  subtitle?: string;
  badge?: string;
  meta?: string;
  url?: string;
  action_hash?: string;
}

export interface AgentMessage {
  id: number;
  thread_id: number;
  role: string;
  content: string;
  tool_steps: AgentToolStep[];
  cards: AgentActionCard[];
  model: string;
  created_at: string;
}

export interface AgentThreadSummary {
  id: number;
  app_id: string;
  title: string;
  message_count: number;
  created_at: string;
  updated_at: string;
}

interface Props {
  appId: AppId;
  context?: Record<string, unknown>;
  contextLabel?: string;
  enableVoice?: boolean;
  onNavigateHash?: (hash: string) => void;
  onDataMutated?: () => void;
}

const ACCENT_STYLES: Record<
  string,
  { iconBg: string; tagCls: string; runBtn: string; sendBtn: string; activeThread: string; bubble: string }
> = {
  cyan: {
    iconBg: "bg-cyan-500/15 border-cyan-500/40 text-cyan-300",
    tagCls: "bg-cyan-500/15 border-cyan-500/35 text-cyan-200",
    runBtn: "bg-cyan-500/20 hover:bg-cyan-500/30 border-cyan-500/45 text-cyan-200",
    sendBtn: "bg-cyan-500 hover:bg-cyan-400 text-slate-950",
    activeThread: "bg-cyan-500/15 border-cyan-500/45 text-cyan-100",
    bubble: "bg-cyan-500/15 border-cyan-500/40 text-cyan-50",
  },
  amber: {
    iconBg: "bg-amber-500/15 border-amber-500/40 text-amber-300",
    tagCls: "bg-amber-500/15 border-amber-500/35 text-amber-200",
    runBtn: "bg-amber-500/20 hover:bg-amber-500/30 border-amber-500/45 text-amber-200",
    sendBtn: "bg-amber-500 hover:bg-amber-400 text-slate-950",
    activeThread: "bg-amber-500/15 border-amber-500/45 text-amber-100",
    bubble: "bg-amber-500/15 border-amber-500/40 text-amber-50",
  },
  rose: {
    iconBg: "bg-rose-500/15 border-rose-500/40 text-rose-300",
    tagCls: "bg-rose-500/15 border-rose-500/35 text-rose-200",
    runBtn: "bg-rose-500/20 hover:bg-rose-500/30 border-rose-500/45 text-rose-200",
    sendBtn: "bg-rose-500 hover:bg-rose-400 text-slate-950",
    activeThread: "bg-rose-500/15 border-rose-500/45 text-rose-100",
    bubble: "bg-rose-500/15 border-rose-500/40 text-rose-50",
  },
  violet: {
    iconBg: "bg-violet-500/15 border-violet-500/40 text-violet-300",
    tagCls: "bg-violet-500/15 border-violet-500/35 text-violet-200",
    runBtn: "bg-violet-500/20 hover:bg-violet-500/30 border-violet-500/45 text-violet-200",
    sendBtn: "bg-violet-500 hover:bg-violet-400 text-slate-950",
    activeThread: "bg-violet-500/15 border-violet-500/45 text-violet-100",
    bubble: "bg-violet-500/15 border-violet-500/40 text-violet-50",
  },
  indigo: {
    iconBg: "bg-indigo-500/15 border-indigo-500/40 text-indigo-300",
    tagCls: "bg-indigo-500/15 border-indigo-500/35 text-indigo-200",
    runBtn: "bg-indigo-500/20 hover:bg-indigo-500/30 border-indigo-500/45 text-indigo-200",
    sendBtn: "bg-indigo-500 hover:bg-indigo-400 text-slate-950",
    activeThread: "bg-indigo-500/15 border-indigo-500/45 text-indigo-100",
    bubble: "bg-indigo-500/15 border-indigo-500/40 text-indigo-50",
  },
  emerald: {
    iconBg: "bg-emerald-500/15 border-emerald-500/40 text-emerald-300",
    tagCls: "bg-emerald-500/15 border-emerald-500/35 text-emerald-200",
    runBtn: "bg-emerald-500/20 hover:bg-emerald-500/30 border-emerald-500/45 text-emerald-200",
    sendBtn: "bg-emerald-500 hover:bg-emerald-400 text-slate-950",
    activeThread: "bg-emerald-500/15 border-emerald-500/45 text-emerald-100",
    bubble: "bg-emerald-500/15 border-emerald-500/40 text-emerald-50",
  },
};

const LEVEL_BADGE: Record<string, string> = {
  Beginner: "bg-emerald-500/15 border-emerald-500/40 text-emerald-200",
  Intermediate: "bg-sky-500/15 border-sky-500/40 text-sky-200",
  Advanced: "bg-fuchsia-500/15 border-fuchsia-500/40 text-fuchsia-200",
};

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export const StandardAgentWorkspace: React.FC<Props> = ({
  appId,
  context,
  contextLabel,
  enableVoice = true,
  onNavigateHash,
  onDataMutated,
}) => {
  const [meta, setMeta] = useState<AgentMeta | null>(null);
  const [threads, setThreads] = useState<AgentThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [expandedTraces, setExpandedTraces] = useState<Record<number, boolean>>({});
  const [showPromptDrawer, setShowPromptDrawer] = useState(false);
  const [showLiveVoice, setShowLiveVoice] = useState(false);

  const reqSeqRef = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);

  const loadThreads = useCallback(async () => {
    try {
      const list = await apiJson<AgentThreadSummary[]>(`/api/agents/${appId}/threads`);
      setThreads(list);
    } catch {
      // non-fatal
    }
  }, [appId]);

  useEffect(() => {
    let alive = true;
    apiJson<AgentMeta>(`/api/agents/${appId}/meta`)
      .then((m) => {
        if (alive) setMeta(m);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "Failed to load agent metadata");
      });
    void loadThreads();
    return () => {
      alive = false;
    };
  }, [appId, loadThreads]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  const handleSelectThread = async (tid: number) => {
    const seq = ++reqSeqRef.current;
    setActiveThreadId(tid);
    setErr(null);
    setShowPromptDrawer(false);
    try {
      const det = await apiJson<{ thread: AgentThreadSummary; messages: AgentMessage[] }>(
        `/api/agents/${appId}/threads/${tid}`
      );
      if (seq === reqSeqRef.current) setMessages(det.messages);
    } catch (e) {
      if (seq === reqSeqRef.current) setErr(e instanceof Error ? e.message : "Could not load conversation");
    }
  };

  const handleSend = async (override?: string) => {
    const clean = (override ?? draft).trim();
    if (!clean || sending) return;
    const seq = ++reqSeqRef.current;
    setSending(true);
    setErr(null);
    setShowPromptDrawer(false);
    if (!override) setDraft("");

    const optUser: AgentMessage = {
      id: -Date.now(),
      thread_id: activeThreadId ?? 0,
      role: "user",
      content: clean,
      tool_steps: [],
      cards: [],
      model: "",
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optUser]);

    try {
      const res = await apiJson<{ thread: AgentThreadSummary; message: AgentMessage; mutated?: boolean }>(
        `/api/agents/${appId}/chat`,
        {
          method: "POST",
          body: JSON.stringify({
            message: clean,
            thread_id: activeThreadId,
            context: context ?? null,
          }),
        }
      );
      if (seq !== reqSeqRef.current) return;
      setActiveThreadId(res.thread.id);
      const det = await apiJson<{ thread: AgentThreadSummary; messages: AgentMessage[] }>(
        `/api/agents/${appId}/threads/${res.thread.id}`
      );
      if (seq !== reqSeqRef.current) return;
      setMessages(det.messages);
      await loadThreads();
      if (res.mutated && onDataMutated) {
        onDataMutated();
      }
    } catch (e) {
      if (seq === reqSeqRef.current) {
        setErr(e instanceof Error ? e.message : "Agent request failed");
        setMessages((prev) => prev.filter((m) => m.id !== optUser.id));
      }
    } finally {
      if (seq === reqSeqRef.current) setSending(false);
    }
  };

  const styles = ACCENT_STYLES[meta?.accent || "cyan"] ?? ACCENT_STYLES.cyan;
  const prompts = meta?.sample_prompts ?? [];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <aside className="lg:col-span-3 bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3 text-xs">
        <button
          type="button"
          onClick={() => {
            ++reqSeqRef.current;
            setActiveThreadId(null);
            setMessages([]);
            setErr(null);
            setShowPromptDrawer(false);
          }}
          className={`w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg font-semibold ${styles.sendBtn}`}
        >
          <MessageSquarePlus className="w-4 h-4" />
          New Chat
        </button>

        {contextLabel && (
          <div className="p-2.5 rounded-lg bg-slate-900/75 border border-slate-800 text-[11px] space-y-0.5">
            <div className="text-slate-400">Active Context:</div>
            <div className="font-semibold text-slate-100 truncate">{contextLabel}</div>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="text-[10px] uppercase tracking-wider font-semibold text-slate-400 px-1">
            Saved Chats ({threads.length})
          </div>
          <div className="space-y-1 max-h-[420px] overflow-y-auto">
            {threads.length === 0 ? (
              <div className="p-2.5 text-[11px] text-slate-500 bg-slate-900/40 border border-slate-800/80 rounded-lg">
                Pick any sample prompt or ask a question to start a persisted thread.
              </div>
            ) : (
              threads.map((t) => (
                <div
                  key={t.id}
                  onClick={() => void handleSelectThread(t.id)}
                  className={`group flex items-center justify-between gap-1.5 px-2.5 py-2 rounded-lg border cursor-pointer ${
                    t.id === activeThreadId
                      ? styles.activeThread
                      : "bg-slate-900/60 hover:bg-slate-900 border-slate-800 text-slate-300"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate text-[11.5px]">{t.title}</div>
                    <div className="text-[9.5px] text-slate-500">{t.message_count} msgs</div>
                  </div>
                  <button
                    type="button"
                    onClick={async (e) => {
                      e.stopPropagation();
                      await apiJson(`/api/agents/${appId}/threads/${t.id}`, { method: "DELETE" });
                      if (activeThreadId === t.id) {
                        setActiveThreadId(null);
                        setMessages([]);
                      }
                      await loadThreads();
                    }}
                    className="p-1 text-slate-500 hover:text-rose-300"
                    title="Delete thread"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </aside>

      <section className="lg:col-span-9 bg-[#0d1424] border border-slate-800 rounded-xl flex flex-col min-h-[620px] max-h-[80vh]">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2.5">
            <div className={`w-8 h-8 rounded-lg border flex items-center justify-center ${styles.iconBg}`}>
              <Bot className="w-4 h-4" />
            </div>
            <div>
              <div className="font-bold text-slate-100">{meta?.title || "AI Workspace Agent"}</div>
              <div className="text-[10.5px] text-slate-400">
                {meta?.subtitle || "Multi-step tool execution with persisted conversation history"}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {enableVoice && (
              <button
                type="button"
                onClick={() => setShowLiveVoice((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
                  showLiveVoice
                    ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-cyan-200"
                }`}
              >
                <Mic className="w-3.5 h-3.5" />
                {showLiveVoice ? "Hide Voice" : "Live Voice (Gemini 4 Live)"}
              </button>
            )}
            {messages.length > 0 && prompts.length > 0 && (
              <button
                type="button"
                onClick={() => setShowPromptDrawer((v) => !v)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
                  showPromptDrawer
                    ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
                    : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-amber-200"
                }`}
              >
                <Lightbulb className="w-3.5 h-3.5" />
                Sample Prompts ({prompts.length})
              </button>
            )}
          </div>
        </div>

        {enableVoice && showLiveVoice && (
          <div className="p-3 border-b border-slate-800 bg-slate-950/50">
            <LiveVoicePanel
              app={appId}
              onDataMutated={onDataMutated}
              onTranscriptSaved={async ({ thread_id }) => {
                await loadThreads();
                await handleSelectThread(thread_id);
              }}
              onClose={() => setShowLiveVoice(false)}
            />
          </div>
        )}

        {showPromptDrawer && messages.length > 0 && (
          <div className="p-3 bg-slate-950/90 border-b border-slate-800 grid grid-cols-1 md:grid-cols-3 gap-2 text-xs">
            {prompts.map((sp) => (
              <div
                key={sp.id}
                className="bg-slate-900/85 border border-slate-800 rounded-lg p-2.5 flex flex-col justify-between gap-2"
              >
                <div>
                  <div className="flex items-center justify-between gap-1 mb-1">
                    <span className="text-[10px] font-semibold text-slate-400">{sp.tag}</span>
                    <span className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${LEVEL_BADGE[sp.level] || LEVEL_BADGE.Beginner}`}>
                      {sp.level}
                    </span>
                  </div>
                  <div className="font-semibold text-slate-100 text-[11.5px]">{sp.title}</div>
                  <div className="text-[10px] text-slate-400 mt-0.5">{sp.what_you_learn}</div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={sending}
                    onClick={() => void handleSend(sp.prompt)}
                    className={`flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded border text-[10px] font-semibold ${styles.runBtn}`}
                  >
                    <Play className="w-3 h-3" />
                    Run
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setDraft(sp.prompt);
                      setShowPromptDrawer(false);
                    }}
                    className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px]"
                  >
                    Edit
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 ? (
            <div className="space-y-4">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 text-xs flex items-center gap-2 text-slate-200">
                <Lightbulb className="w-4 h-4 text-amber-300 shrink-0" />
                <span>
                  Start with any curated prompt below—every prompt triggers live tool calls against your workspace data—or click <strong>Live Voice</strong> to talk hands-free.
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {prompts.map((sp) => (
                  <div
                    key={sp.id}
                    className="bg-slate-900/65 hover:bg-slate-900 border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5 transition"
                  >
                    <div className="space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${styles.tagCls}`}>
                          {sp.tag}
                        </span>
                        <span className={`px-1.5 py-0.5 rounded border text-[9px] font-bold ${LEVEL_BADGE[sp.level] || LEVEL_BADGE.Beginner}`}>
                          {sp.level}
                        </span>
                      </div>
                      <div className="font-bold text-slate-100 text-[13px] pt-0.5">{sp.title}</div>
                      <div className="text-[11px] text-slate-400 leading-snug">{sp.what_you_learn}</div>
                    </div>
                    <div className="flex items-center gap-2 pt-1">
                      <button
                        type="button"
                        disabled={sending}
                        onClick={() => void handleSend(sp.prompt)}
                        className={`flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border font-semibold text-[11px] disabled:opacity-50 ${styles.runBtn}`}
                      >
                        <Play className="w-3.5 h-3.5" />
                        Run Prompt
                      </button>
                      <button
                        type="button"
                        onClick={() => setDraft(sp.prompt)}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                      >
                        Load
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="flex justify-end">
                  <div className={`max-w-[82%] border rounded-xl px-3.5 py-2.5 text-xs whitespace-pre-wrap ${styles.bubble}`}>
                    {m.content}
                  </div>
                </div>
              ) : (
                <div key={m.id} className="bg-slate-900/65 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
                  {m.tool_steps.length > 0 && (
                    <div className="bg-slate-950/75 border border-slate-800 rounded-lg text-[11px]">
                      <button
                        type="button"
                        onClick={() => setExpandedTraces((p) => ({ ...p, [m.id]: !p[m.id] }))}
                        className="w-full px-3 py-1.5 flex items-center justify-between text-slate-300"
                      >
                        <span className="inline-flex items-center gap-1.5">
                          <Cpu className="w-3.5 h-3.5 text-cyan-400" />
                          Executed {m.tool_steps.length} live workspace tool call{m.tool_steps.length === 1 ? "" : "s"}
                        </span>
                        {expandedTraces[m.id] ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                      </button>
                      {expandedTraces[m.id] && (
                        <div className="px-3 pb-2 pt-1 border-t border-slate-800 space-y-1">
                          {m.tool_steps.map((st, idx) => (
                            <div key={idx} className="flex items-center justify-between gap-2 text-[10.5px]">
                              <span className="truncate">
                                <code className="text-sky-300 mr-1.5">{st.tool}</code>
                                <span className="text-slate-400">{st.summary}</span>
                              </span>
                              <span className="text-slate-500 tabular-nums">{st.duration_ms}ms</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="text-slate-200 leading-relaxed">
                    <FormattedMarkdown content={m.content} size="drawer" onNavigateHash={onNavigateHash} />
                  </div>

                  {m.cards.length > 0 && (
                    <div className="pt-2 border-t border-slate-800 grid grid-cols-1 md:grid-cols-2 gap-2">
                      {m.cards.map((c) => (
                        <div
                          key={c.id}
                          className="bg-slate-950/80 border border-slate-800 rounded-lg p-2.5 flex items-center justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              {c.badge && (
                                <span className={`px-1.5 py-0.5 rounded border text-[9px] font-bold shrink-0 ${styles.tagCls}`}>
                                  {c.badge}
                                </span>
                              )}
                              <span className="font-semibold text-slate-100 truncate">{c.title}</span>
                            </div>
                            {(c.subtitle || c.meta) && (
                              <div className="text-[10px] text-slate-400 truncate mt-0.5">
                                {c.subtitle}
                                {c.subtitle && c.meta ? " · " : ""}
                                {c.meta}
                              </div>
                            )}
                          </div>
                          {c.action_hash && onNavigateHash ? (
                            <button
                              type="button"
                              onClick={() => onNavigateHash(c.action_hash!)}
                              className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px] font-semibold shrink-0 inline-flex items-center gap-1"
                            >
                              Open
                              <ArrowRight className="w-3 h-3" />
                            </button>
                          ) : c.url ? (
                            <a
                              href={c.url}
                              target="_blank"
                              rel="noreferrer"
                              className="px-2 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px] font-semibold shrink-0 inline-flex items-center gap-1"
                            >
                              Link
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  )}

                  {m.model && (
                    <div className="text-[9.5px] font-mono text-slate-500 text-right">model: {m.model}</div>
                  )}
                </div>
              )
            )
          )}

          {sending && (
            <div className="bg-slate-900/70 border border-slate-700 rounded-xl p-3 text-xs text-slate-200 flex items-center gap-2">
              <Bot className="w-4 h-4 animate-pulse text-cyan-400" />
              <span>Running workspace tools &amp; synthesizing analysis...</span>
            </div>
          )}
          {err && <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">{err}</div>}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend();
          }}
          className="p-3 border-t border-slate-800 flex items-end gap-2 bg-slate-950/60 rounded-b-xl"
        >
          <textarea
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder={`Ask ${meta?.title || "the agent"} anything about your workspace...`}
            className="flex-1 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 resize-none"
          />
          <button
            type="submit"
            disabled={sending || !draft.trim()}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg font-semibold text-xs disabled:opacity-50 ${styles.sendBtn}`}
          >
            <Send className="w-3.5 h-3.5" />
            Send
          </button>
        </form>
      </section>
    </div>
  );
};
