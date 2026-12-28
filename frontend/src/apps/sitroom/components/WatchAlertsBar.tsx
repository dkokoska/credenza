import React, { useCallback, useEffect, useState } from "react";
import { ArrowRight, Bell, ChevronDown, ChevronUp, ExternalLink, MapPin, ShieldAlert } from "lucide-react";
import { formatRelativeTime, severityBadgeStyle, sitroomApi, statusDotClass } from "../api";
import type { WatchAlertsResponse } from "../types";

interface Props {
  refreshRevision?: number;
  onLocateOnMap?: (theaterId: string) => void;
  onOpenSitRep?: (theaterId: string) => void;
  onManageRules?: () => void;
  variant?: "card" | "topbar";
}

export const WatchAlertsBar: React.FC<Props> = ({
  refreshRevision = 0,
  onLocateOnMap,
  onOpenSitRep,
  onManageRules,
  variant = "card",
}) => {
  const [data, setData] = useState<WatchAlertsResponse | null>(null);
  const [open, setOpen] = useState(false);

  const loadWatches = useCallback(async () => {
    try {
      const res = await sitroomApi.getWatches(false);
      setData(res);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    void loadWatches();
  }, [loadWatches, refreshRevision]);

  useEffect(() => {
    const onChanged = () => {
      void loadWatches();
    };
    window.addEventListener("sitroom:watches-changed", onChanged);
    return () => window.removeEventListener("sitroom:watches-changed", onChanged);
  }, [loadWatches]);

  const matchCount = data?.total_matches ?? 0;
  const activeRuleCount = (data?.rules ?? []).filter((r) => r.enabled).length;
  const tickerMatches = (data?.matches ?? []).slice(0, 15);
  const tickerDuration = `${Math.max(22, Math.min(95, tickerMatches.length * 9))}s`;

  const isTopbar = variant === "topbar";
  const WrapperTag = isTopbar ? "header" : "div";

  return (
    <WrapperTag
      className={
        isTopbar
          ? "mx-3 sm:mx-4 lg:mx-6 mt-2.5 rounded-xl border border-slate-800/90 bg-[#0d1424]/95 backdrop-blur-md shadow-md sticky top-2.5 z-20 overflow-hidden"
          : "bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden"
      }
    >
      <div
        className={`${
          isTopbar ? "min-h-12" : ""
        } px-3.5 py-2 flex items-center justify-between gap-3 text-xs`}
      >
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700/90 text-slate-200 font-semibold transition"
        >
          {matchCount > 0 ? (
            <span className="w-1.5 h-1.5 rounded-full bg-rose-400 shrink-0" />
          ) : (
            <Bell className="w-3.5 h-3.5 text-slate-400" />
          )}
          <span>
            Watch Alerts{" "}
            <span className={matchCount > 0 ? "text-rose-300 tabular-nums" : "text-slate-400 tabular-nums"}>
              ({matchCount})
            </span>
          </span>
          {open ? <ChevronUp className="w-3.5 h-3.5 text-slate-400" /> : <ChevronDown className="w-3.5 h-3.5 text-slate-400" />}
        </button>

        {tickerMatches.length > 0 ? (
          <div className="flex-1 min-w-0 overflow-hidden relative ticker-container">
            <div className="pointer-events-none absolute inset-y-0 left-0 w-4 bg-gradient-to-r from-[#0d1424] to-transparent z-10" />
            <div className="pointer-events-none absolute inset-y-0 right-0 w-4 bg-gradient-to-l from-[#0d1424] to-transparent z-10" />
            <div
              className="animate-ticker items-center"
              style={{ "--ticker-duration": tickerDuration } as React.CSSProperties}
            >
              {[0, 1].map((dup) => (
                <div key={dup} className="flex items-center gap-6 pr-6 shrink-0">
                  {tickerMatches.map((m) => (
                    <a
                      key={`${dup}-${m.rule_id}-${m.article_id}`}
                      href={m.link}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 whitespace-nowrap text-[11px] text-slate-300 hover:text-cyan-200 transition"
                    >
                      <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${statusDotClass(m.severity)}`} />
                      <span className="px-1.5 py-0.5 rounded bg-slate-800/90 border border-slate-700/70 text-slate-300 text-[9px] font-semibold uppercase shrink-0">
                        {m.keyword}
                      </span>
                      <span>{m.title}</span>
                      <span className="text-slate-500">
                        · {m.publisher} · {formatRelativeTime(m.published_at)}
                      </span>
                      <span className="text-slate-700 pl-2">•</span>
                    </a>
                  ))}
                </div>
              ))}
            </div>
          </div>
        ) : (
          <span className="flex-1 text-[11px] text-slate-500 truncate">
            Monitoring {activeRuleCount} keyword alert rule{activeRuleCount === 1 ? "" : "s"}
          </span>
        )}

        <span className="shrink-0 hidden sm:inline text-[11px] text-slate-500">
          {activeRuleCount} active rule{activeRuleCount === 1 ? "" : "s"}
        </span>
      </div>

      {open && (
        <div
          className={`border-t border-slate-800 p-4 space-y-2.5 bg-slate-950/90 ${
            isTopbar ? "max-h-[70vh] overflow-y-auto" : ""
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Matched High-Signal Alerts ({data?.matches.length ?? 0})
            </div>
            {onManageRules && (
              <button
                type="button"
                onClick={() => {
                  setOpen(false);
                  onManageRules();
                }}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300 hover:text-cyan-200 transition"
              >
                <span>Manage Watch Rules</span>
                <ArrowRight className="w-3 h-3" />
              </button>
            )}
          </div>
          <div className="max-h-72 overflow-y-auto divide-y divide-slate-800/70 bg-slate-900/50 border border-slate-800 rounded-lg">
            {(data?.matches ?? []).map((m) => (
              <div key={`${m.rule_id}-${m.article_id}`} className="px-3 py-2 flex items-start justify-between gap-2 text-xs">
                <div className="space-y-0.5 min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span className="px-1.5 py-0.5 rounded bg-slate-800/90 border border-slate-700/70 text-slate-300 font-semibold uppercase">
                      {m.keyword}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(
                        m.severity
                      )}`}
                    >
                      {m.severity}
                    </span>
                    <span className="text-slate-400">{m.publisher}</span>
                    <span className="text-slate-500">· {formatRelativeTime(m.published_at)}</span>
                  </div>
                  <div className="text-slate-200 line-clamp-1">{m.title}</div>
                </div>
                <div className="flex items-center gap-1 shrink-0">
                  {onLocateOnMap && (
                    <button
                      type="button"
                      title="Locate theater on Command Map"
                      onClick={() => {
                        onLocateOnMap(m.theater === "all" ? "global" : m.theater);
                        setOpen(false);
                      }}
                      className="p-1 text-cyan-300 hover:text-cyan-200"
                    >
                      <MapPin className="w-3.5 h-3.5" />
                    </button>
                  )}
                  {onOpenSitRep && m.theater !== "all" && (
                    <button
                      type="button"
                      title="Open Theater SitRep"
                      onClick={() => {
                        onOpenSitRep(m.theater);
                        setOpen(false);
                      }}
                      className="p-1 text-rose-300 hover:text-rose-200"
                    >
                      <ShieldAlert className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <a
                    href={m.link}
                    target="_blank"
                    rel="noreferrer"
                    title="Open report"
                    className="p-1 text-cyan-300 hover:text-cyan-200"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                </div>
              </div>
            ))}
            {(data?.matches ?? []).length === 0 && (
              <div className="p-4 text-center text-xs text-slate-500">
                No current dispatches match your active keyword/severity rules.
              </div>
            )}
          </div>
        </div>
      )}
    </WrapperTag>
  );
};
