import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy, ExternalLink, Flame, Loader2, RefreshCw, X } from "lucide-react";
import { coreApi } from "../api";
import type { FirecrawlScrapeResponse } from "../types";

interface Props {
  open: boolean;
  url: string;
  fallbackTitle?: string;
  onClose: () => void;
}

function getDomain(rawUrl: string): string {
  try {
    return new URL(rawUrl).hostname.replace(/^www\./, "");
  } catch {
    return rawUrl;
  }
}

export const DeepReadModal: React.FC<Props> = ({ open, url, fallbackTitle, onClose }) => {
  const [data, setData] = useState<FirecrawlScrapeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const fetchContent = useCallback(
    async (force: boolean) => {
      if (!url) return;
      setLoading(true);
      setError(null);
      try {
        const res = await coreApi.scrapeUrl(url, force);
        setData(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not extract article text.");
      } finally {
        setLoading(false);
      }
    },
    [url]
  );

  useEffect(() => {
    if (!open || !url) return;
    setData(null);
    setCopied(false);
    void fetchContent(false);
  }, [open, url, fetchContent]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const handleCopy = async () => {
    if (!data?.markdown) return;
    try {
      await navigator.clipboard.writeText(data.markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard unavailable
    }
  };

  if (!open) return null;

  const title = data?.title || fallbackTitle || getDomain(url);
  const isFirecrawl = data?.source === "firecrawl";
  const badgeLabel = data
    ? isFirecrawl
      ? data.cached
        ? "Firecrawl · Cached (0 cr)"
        : `Firecrawl (${data.credits_used} cr)`
      : "HTTP Fallback (0 cr)"
    : "";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3 sm:p-5"
      onClick={onClose}
    >
      <div
        className="w-full max-w-3xl max-h-[88vh] flex flex-col rounded-2xl bg-slate-950 border border-slate-700/90 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 px-4 py-3.5 border-b border-slate-800 bg-slate-900/80">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Flame className="w-4 h-4 text-orange-400 shrink-0" />
              <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-300">
                Deep Read
              </span>
              {badgeLabel && (
                <span
                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                    isFirecrawl
                      ? data?.cached
                        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                        : "bg-orange-500/15 border-orange-500/35 text-orange-300"
                      : "bg-slate-800 border-slate-700 text-slate-300"
                  }`}
                >
                  {badgeLabel}
                </span>
              )}
              <span className="text-[11px] text-slate-400 truncate">{getDomain(url)}</span>
            </div>
            <h2 className="text-sm sm:text-base font-semibold text-slate-100 leading-snug line-clamp-2">
              {title}
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition shrink-0"
            title="Close (Esc)"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b border-slate-800/80 bg-slate-900/40 text-xs">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => void fetchContent(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 disabled:opacity-50 transition"
              title="Re-fetch fresh content (bypasses 24h cache)"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              type="button"
              disabled={!data?.markdown}
              onClick={() => void handleCopy()}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 disabled:opacity-50 transition"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? "Copied" : "Copy Markdown"}
            </button>
          </div>
          <a
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-cyan-300 hover:text-cyan-200 transition"
          >
            Open Original
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>

        <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-4">
          {loading && !data && (
            <div className="py-12 flex flex-col items-center justify-center gap-2 text-slate-400 text-xs">
              <Loader2 className="w-5 h-5 animate-spin text-orange-400" />
              Extracting clean article text...
            </div>
          )}

          {error && (
            <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-200 space-y-1">
              <div className="font-semibold">Deep Read Failed</div>
              <div className="text-rose-300/90">{error}</div>
            </div>
          )}

          {data?.warning && (
            <div className="mb-3 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-[11px] text-amber-200">
              Firecrawl fallback notice: {data.warning}
            </div>
          )}

          {data?.markdown && (
            <div className="text-[13.5px] leading-relaxed text-slate-200 whitespace-pre-wrap break-words font-sans selection:bg-orange-500/30">
              {data.markdown}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
