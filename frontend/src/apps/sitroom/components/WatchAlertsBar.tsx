import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Bell, ChevronDown, ChevronUp, ExternalLink, MapPin, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { THEATER_LABELS, formatRelativeTime, severityBadgeStyle, sitroomApi } from "../api";
import type { TheaterSummary, WatchAlertsResponse, WatchRuleItem } from "../types";

interface Props {
  refreshRevision?: number;
  onLocateOnMap?: (theaterId: string) => void;
  onOpenSitRep?: (theaterId: string) => void;
}

export const WatchAlertsBar: React.FC<Props> = ({
  refreshRevision = 0,
  onLocateOnMap,
  onOpenSitRep,
}) => {
  const [data, setData] = useState<WatchAlertsResponse | null>(null);
  const [theaters, setTheaters] = useState<TheaterSummary[]>([]);
  const [open, setOpen] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [theater, setTheater] = useState("all");
  const [minSev, setMinSev] = useState("high");
  const [err, setErr] = useState<string | null>(null);

  const loadWatches = useCallback(async () => {
    try {
      const [res, thRes] = await Promise.all([
        sitroomApi.getWatches(false),
        sitroomApi.getTheaters(false).catch(() => []),
      ]);
      setData(res);
      if (thRes.length > 0) setTheaters(thRes);
    } catch {
      // non-fatal
    }
  }, []);

  const theaterOptions = useMemo(() => {
    if (theaters.length > 0) {
      return theaters.map((t) => ({ id: t.id, name: t.name }));
    }
    return Object.entries(THEATER_LABELS).map(([id, name]) => ({ id, name }));
  }, [theaters]);

  const theaterNameMap = useMemo(() => {
    const map: Record<string, string> = { ...THEATER_LABELS };
    for (const t of theaters) map[t.id] = t.name;
    return map;
  }, [theaters]);

  useEffect(() => {
    void loadWatches();
  }, [loadWatches, refreshRevision]);

  const handleAddRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await sitroomApi.addWatchRule({ keyword, theater, min_severity: minSev });
      setKeyword("");
      await loadWatches();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Could not add watch rule");
    }
  };

  const handleToggleRule = async (rule: WatchRuleItem) => {
    await sitroomApi.toggleWatchRule(rule.id, !rule.enabled);
    await loadWatches();
  };

  const handleDeleteRule = async (id: number) => {
    await sitroomApi.deleteWatchRule(id);
    await loadWatches();
  };

  const matchCount = data?.total_matches ?? 0;
  const activeRuleCount = (data?.rules ?? []).filter((r) => r.enabled).length;
  const tickerMatches = (data?.matches ?? []).slice(0, 15);
  const tickerDuration = `${Math.max(22, Math.min(95, tickerMatches.length * 9))}s`;

  return (
    <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
      <div className="px-3.5 py-2 flex items-center justify-between gap-3 text-xs">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className={`shrink-0 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-semibold transition ${
            matchCount > 0
              ? "bg-rose-500/15 border-rose-500/40 text-rose-200"
              : "bg-slate-900 border-slate-700 text-slate-300"
          }`}
        >
          <Bell className={`w-3.5 h-3.5 ${matchCount > 0 ? "text-rose-400" : "text-slate-400"}`} />
          <span>Watch Alerts ({matchCount})</span>
          {open ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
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
                      <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/40 text-amber-200 text-[9px] font-bold uppercase shrink-0">
                        {m.keyword}
                      </span>
                      <span
                        className={`px-1.5 py-0.2 rounded border text-[9px] font-bold uppercase shrink-0 ${severityBadgeStyle(
                          m.severity
                        )}`}
                      >
                        {m.severity}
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
        <div className="border-t border-slate-800 p-4 grid grid-cols-1 lg:grid-cols-12 gap-4 bg-slate-950/35">
          {/* Matched Dispatches */}
          <div className="lg:col-span-7 space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Matched High-Signal Alerts ({data?.matches.length ?? 0})
            </div>
            <div className="max-h-56 overflow-y-auto divide-y divide-slate-800/70 bg-slate-900/50 border border-slate-800 rounded-lg">
              {(data?.matches ?? []).map((m) => (
                <div key={`${m.rule_id}-${m.article_id}`} className="px-3 py-2 flex items-start justify-between gap-2 text-xs">
                  <div className="space-y-0.5 min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span className="px-1.5 py-0.2 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 font-bold">
                        {m.keyword}
                      </span>
                      <span
                        className={`px-1.5 py-0.2 rounded border font-bold uppercase ${severityBadgeStyle(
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

          {/* Watch Rules Manager */}
          <div className="lg:col-span-5 space-y-2.5">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Keyword Watch Rules
            </div>
            <form onSubmit={handleAddRule} className="grid grid-cols-4 gap-1.5 text-xs">
              <input
                type="text"
                required
                placeholder="Keyword (e.g. Hormuz)"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                className="col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
              />
              <select
                value={minSev}
                onChange={(e) => setMinSev(e.target.value)}
                className="px-2 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="moderate">Moderate+</option>
                <option value="elevated">Elevated+</option>
                <option value="high">High+</option>
                <option value="critical">Critical</option>
              </select>
              <button
                type="submit"
                className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
              >
                <Plus className="w-3.5 h-3.5" />
                Add
              </button>
              <select
                value={theater}
                onChange={(e) => setTheater(e.target.value)}
                className="col-span-4 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] text-slate-300"
              >
                <option value="all">Theater Scope: All Theaters</option>
                {theaterOptions.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </form>

            {err && <div className="text-[11px] text-rose-400">{err}</div>}

            <div className="max-h-36 overflow-y-auto space-y-1.5">
              {(data?.rules ?? []).map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-slate-900/70 border border-slate-800 text-xs"
                >
                  <label className="flex items-center gap-2 min-w-0 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={r.enabled}
                      onChange={() => void handleToggleRule(r)}
                      className="rounded border-slate-700 bg-slate-950"
                    />
                    <span className="font-medium text-slate-200 truncate">{r.keyword}</span>
                    <span className="text-[10px] text-slate-500 shrink-0">
                      {r.theater === "all" ? "All" : theaterNameMap[r.theater] || r.theater} · {r.min_severity}+
                    </span>
                  </label>
                  <button
                    type="button"
                    title="Delete rule"
                    onClick={() => void handleDeleteRule(r.id)}
                    className="p-1 text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
