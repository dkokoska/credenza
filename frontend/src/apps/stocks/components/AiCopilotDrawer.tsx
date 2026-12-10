import React, { useEffect, useRef, useState } from "react";
import { Send, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { CopilotMessage } from "../types";

interface Props {
  open: boolean;
  watchlistCount?: number;
  activeSymbol?: string | null;
  onClose: () => void;
  onSelectStock: (symbol: string) => void;
}

const STARTER_PROMPTS = [
  "Which Strong Buy stocks have PEG < 1.2 and RSI < 50?",
  "Summarize today's macro & Fed news and YouTube themes",
  "Which top-scored stocks have upcoming earnings?",
  "Best dividend + quality setups in Financials or Energy",
];

function renderInlineMarkdown(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={i} className="font-semibold text-slate-100">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={i} className="px-1 py-0.2 rounded bg-slate-900 text-cyan-300 font-mono text-[11px]">
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

function renderFormattedReply(content: string): React.ReactNode {
  const lines = content.split(/\r?\n/);
  return (
    <div className="space-y-1.5">
      {lines.map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={i} className="h-1" />;
        const bulletMatch = trimmed.match(/^(?:[-*•])\s+(.*)$/);
        if (bulletMatch) {
          return (
            <div key={i} className="flex items-start gap-1.5 pl-1">
              <span className="text-cyan-400 mt-0.5">•</span>
              <span>{renderInlineMarkdown(bulletMatch[1])}</span>
            </div>
          );
        }
        return <div key={i}>{renderInlineMarkdown(line)}</div>;
      })}
    </div>
  );
}

export const AiCopilotDrawer: React.FC<Props> = ({
  open,
  watchlistCount = 0,
  activeSymbol = null,
  onClose,
  onSelectStock,
}) => {
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const sendQuestion = async (rawQ: string) => {
    const q = rawQ.trim();
    if (!q || loading) return;

    const history = messages.map((m) => ({ role: m.role, content: m.content }));
    const nextUserMsg: CopilotMessage = { role: "user", content: q };
    setMessages((prev) => [...prev, nextUserMsg]);
    setInput("");
    setError(null);
    setLoading(true);

    try {
      const res = await api.askCopilot(q, history, activeSymbol);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.answer,
          tickers: res.tickers,
          follow_ups: res.follow_ups,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to query Terminal AI");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md bg-[#0b1120] border-l border-slate-800 h-full flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="h-14 px-4 border-b border-slate-800 flex items-center justify-between bg-[#0d1424]">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-cyan-400" />
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-slate-100">Alpha AI Copilot</h2>
                {activeSymbol && (
                  <span className="px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40 text-[10px] font-bold text-cyan-300">
                    Active: {activeSymbol}
                  </span>
                )}
              </div>
              <p className="text-[10px] text-slate-400">
                Grounded in your {watchlistCount > 0 ? watchlistCount : "live"} tracked stocks, news &amp; YouTube theses
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            {messages.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setMessages([]);
                  setError(null);
                }}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800"
                title="Clear conversation"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 ? (
            <div className="space-y-4 pt-2">
              <div className="text-xs text-slate-400 leading-relaxed">
                Ask anything about your watchlist fundamentals, technical setups, earnings calendar, market sentiment, news feeds, or analyzed YouTube videos.
              </div>
              <div className="space-y-2">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Suggested Prompts
                </div>
                {activeSymbol && (
                  <button
                    type="button"
                    onClick={() =>
                      sendQuestion(
                        `Give me the bull/bear risk-reward, Model Price Target vs current price, and entry timing for ${activeSymbol}.`
                      )
                    }
                    className="w-full text-left px-3 py-2 rounded-lg bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/35 text-xs text-cyan-200 font-medium transition"
                  >
                    Analyze {activeSymbol} risk-reward, Model PT &amp; entry timing
                  </button>
                )}
                {STARTER_PROMPTS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => sendQuestion(p)}
                    className="w-full text-left px-3 py-2 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-cyan-500/40 text-xs text-slate-200 transition"
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, idx) => (
              <div
                key={idx}
                className={`space-y-2 ${
                  msg.role === "user" ? "flex flex-col items-end" : "flex flex-col items-start"
                }`}
              >
                <div
                  className={`max-w-[92%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                    msg.role === "user"
                      ? "bg-cyan-500/20 border border-cyan-500/40 text-slate-100 whitespace-pre-wrap"
                      : "bg-[#0d1424] border border-slate-800 text-slate-200"
                  }`}
                >
                  {msg.role === "assistant" ? renderFormattedReply(msg.content) : msg.content}
                </div>

                {msg.role === "assistant" && msg.tickers && msg.tickers.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    {msg.tickers.map((sym) => (
                      <button
                        key={sym}
                        type="button"
                        onClick={() => {
                          onSelectStock(sym);
                          onClose();
                        }}
                        className="px-2 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/35 text-cyan-300 text-[11px] font-semibold transition"
                      >
                        {sym}
                      </button>
                    ))}
                  </div>
                )}

                {msg.role === "assistant" && msg.follow_ups && msg.follow_ups.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                    {msg.follow_ups.map((f) => (
                      <button
                        key={f}
                        type="button"
                        onClick={() => sendQuestion(f)}
                        className="px-2 py-1 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-800 text-[11px] text-slate-400 hover:text-cyan-300 transition text-left"
                      >
                        {f}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}

          {loading && (
            <div className="inline-flex items-center gap-2 px-3 py-2 rounded-xl bg-[#0d1424] border border-slate-800 text-xs text-cyan-300">
              <Sparkles className="w-3.5 h-3.5 animate-spin" />
              Analyzing live terminal data...
            </div>
          )}

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Input */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="p-3 border-t border-slate-800 bg-[#0d1424] flex items-center gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about stocks, macro, news, or valuations..."
            className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
          />
          <button
            type="submit"
            disabled={!input.trim() || loading}
            className="p-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 disabled:opacity-50 transition"
            title="Send question"
          >
            <Send className="w-4 h-4" />
          </button>
        </form>
      </div>
    </div>
  );
};
