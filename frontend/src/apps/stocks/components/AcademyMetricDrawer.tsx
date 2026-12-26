import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  FlaskConical,
  GraduationCap,
  Loader2,
  Star,
  X,
} from "lucide-react";
import { api } from "../api";
import type { AcademyGuideItem } from "../types";

export interface AcademyMetricContext {
  metricKey: string;
  symbol?: string;
  metricLabel?: string;
  metricValue?: string;
}

interface Props {
  open: boolean;
  context: AcademyMetricContext | null;
  onClose: () => void;
  onOpenInTickerLab?: (symbol: string) => void;
  onOpenAcademyGuide?: (guideSlug?: string) => void;
}

const GUIDE_KEY_CACHE = new Map<string, AcademyGuideItem[]>();
const MAX_GUIDE_KEY_CACHE_ENTRIES = 64;

function cacheGuideEntries(key: string, items: AcademyGuideItem[]): void {
  if (GUIDE_KEY_CACHE.size >= MAX_GUIDE_KEY_CACHE_ENTRIES && !GUIDE_KEY_CACHE.has(key)) {
    const oldestKey = GUIDE_KEY_CACHE.keys().next().value;
    if (oldestKey !== undefined) GUIDE_KEY_CACHE.delete(oldestKey);
  }
  GUIDE_KEY_CACHE.set(key, items);
}

export const AcademyMetricDrawer: React.FC<Props> = ({
  open,
  context,
  onClose,
  onOpenInTickerLab,
  onOpenAcademyGuide,
}) => {
  const [guide, setGuide] = useState<AcademyGuideItem | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !context?.metricKey) return;
    let cancelled = false;
    const key = context.metricKey.trim().toLowerCase();

    const cached = GUIDE_KEY_CACHE.get(key);
    if (cached && cached.length > 0) {
      setGuide(cached[0]);
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);
    void api
      .listAcademyGuides({ metric_key: key })
      .then(async (matches) => {
        if (cancelled) return;
        if (matches.length > 0) {
          cacheGuideEntries(key, matches);
          setGuide(matches[0]);
          return;
        }
        const all = await api.listAcademyGuides({ q: key });
        if (cancelled) return;
        if (all.length > 0) {
          cacheGuideEntries(key, all);
          setGuide(all[0]);
        } else {
          setGuide(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load Academy guide");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, context?.metricKey]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open || !context) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg h-full bg-[#0d1424] border-l border-slate-800 shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <GraduationCap className="w-4 h-4 text-cyan-400 shrink-0" />
            <span className="text-xs font-bold uppercase tracking-wider text-cyan-300">
              Alpha Academy · Quick Field Guide
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
            aria-label="Close Academy drawer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {context.metricLabel && (
            <div className="rounded-xl border border-cyan-500/35 bg-cyan-950/20 px-4 py-3 flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="text-[11px] uppercase tracking-wider text-cyan-300 font-semibold">
                  {context.symbol ? `${context.symbol} · Live Metric` : "Screening Metric"}
                </div>
                <div className="text-sm font-bold text-slate-100 truncate">
                  {context.metricLabel}
                </div>
              </div>
              {context.metricValue && (
                <span className="px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-700 font-mono text-sm font-bold text-cyan-200 shrink-0">
                  {context.metricValue}
                </span>
              )}
            </div>
          )}

          {loading ? (
            <div className="py-12 flex items-center justify-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin text-cyan-400" />
              Loading lesson...
            </div>
          ) : error ? (
            <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {error}
            </div>
          ) : guide ? (
            <>
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
                  <span className="px-2 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 font-semibold">
                    {guide.level}
                  </span>
                  <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-medium">
                    {guide.track}
                  </span>
                  <span className="text-slate-400">{guide.read_minutes} min read</span>
                  {guide.favorite && (
                    <Star className="w-3.5 h-3.5 fill-amber-400 text-amber-400" />
                  )}
                </div>
                <h2 className="text-lg font-bold text-slate-100 leading-snug">{guide.title}</h2>
                <p className="text-xs text-slate-300 leading-relaxed">{guide.summary}</p>
              </div>

              {(guide.formula || guide.healthy_range) && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 space-y-2 text-xs">
                  {guide.formula && (
                    <div>
                      <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                        Formula / Model
                      </span>
                      <div className="font-mono text-cyan-200 mt-0.5">{guide.formula}</div>
                    </div>
                  )}
                  {guide.healthy_range && (
                    <div className="pt-1 border-t border-slate-800/80">
                      <span className="text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">
                        Rule of Thumb
                      </span>
                      <div className="text-emerald-300 font-medium mt-0.5">
                        {guide.healthy_range}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {guide.steps.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                    How to Read It
                  </div>
                  <div className="space-y-2">
                    {guide.steps.map((st, idx) => (
                      <div
                        key={idx}
                        className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 space-y-1"
                      >
                        <div className="text-xs font-semibold text-slate-100">
                          {idx + 1}. {st.title}
                        </div>
                        <p className="text-xs text-slate-400 leading-relaxed">{st.detail}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {guide.red_flags.length > 0 && (
                <div className="space-y-2">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-amber-300 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                    Common Traps &amp; Red Flags
                  </div>
                  <div className="space-y-2">
                    {guide.red_flags.map((rf, idx) => (
                      <div
                        key={idx}
                        className="rounded-xl border border-amber-500/25 bg-amber-950/15 p-3 space-y-1 text-xs"
                      >
                        <div className="font-semibold text-amber-200">{rf.mistake}</div>
                        <div className="text-slate-300">Fix: {rf.fix}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="py-10 text-center text-xs text-slate-400 space-y-2">
              <BookOpen className="w-6 h-6 mx-auto text-slate-500" />
              <p>No specific lesson matched this metric key yet — explore all tracks in Alpha Academy.</p>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 border-t border-slate-800 bg-slate-950/70 flex flex-wrap items-center justify-between gap-2 shrink-0">
          {context.symbol && onOpenInTickerLab ? (
            <button
              type="button"
              onClick={() => {
                onClose();
                onOpenInTickerLab(context.symbol!);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-semibold transition"
            >
              <FlaskConical className="w-3.5 h-3.5" />
              Inspect {context.symbol} in Live Ticker Lab
            </button>
          ) : (
            <span />
          )}
          <button
            type="button"
            onClick={() => {
              onClose();
              onOpenAcademyGuide?.(guide?.slug);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold transition"
          >
            <span>Open Full Academy</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
