import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, Briefcase, ExternalLink, MapPin, Scale, ShieldCheck } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import {
  CATEGORY_LABELS,
  alertBadgeStyle,
  buildOsintLinks,
  formatRelativeTime,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { PredictionMarketsPanel } from "../components/PredictionMarketsPanel";
import { SitRepCard } from "../components/SitRepCard";
import { ThreatCrossCheckPanel } from "../components/ThreatCrossCheckPanel";
import type { SitRepResponse, TheaterDetailResponse, TheaterSummary, ThreatCrossCheckResponse } from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  theater: string;
  onChangeTheater: (theaterId: string) => void;
  onLocateOnMap: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
}

const FALLBACK_THEATERS: Array<{ id: string; label: string; is_custom?: boolean }> = [
  { id: "iran_me", label: "Iran & Middle East" },
  { id: "ukraine", label: "Ukraine & Black Sea" },
  { id: "korea", label: "Korean Peninsula" },
  { id: "indo_pacific", label: "Taiwan & Indo-Pacific" },
  { id: "africa_other", label: "Sudan / Red Sea" },
  { id: "americas_latam", label: "Americas & LatAm" },
  { id: "us_domestic", label: "US Domestic" },
  { id: "global", label: "Global Overview" },
];

export const TheatersPage: React.FC<Props> = ({
  theater,
  onChangeTheater,
  onLocateOnMap,
  onNavigateHash,
  refresh,
}) => {
  type TheaterTab = "sitrep" | "timeline" | "odds" | "dispatches";
  const [activeTab, setActiveTab] = useState<TheaterTab>("sitrep");
  const [theaterList, setTheaterList] = useState<TheaterSummary[]>([]);
  const [detail, setDetail] = useState<TheaterDetailResponse | null>(null);
  const [crossCheck, setCrossCheck] = useState<ThreatCrossCheckResponse | null>(null);
  const [ccLoading, setCcLoading] = useState(false);
  const [sitrep, setSitrep] = useState<SitRepResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [genLoading, setGenLoading] = useState(false);
  const [genError, setGenError] = useState<string | null>(null);
  const reqIdRef = useRef(0);
  const genReqRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);
  const activeTheaterRef = useRef(theater);
  activeTheaterRef.current = theater;

  useEffect(() => {
    genReqRef.current += 1;
    setGenLoading(false);
    setGenError(null);
  }, [theater]);

  const loadTheater = useCallback(
    async (silent = false) => {
      const myReqId = ++reqIdRef.current;
      if (!silent) {
        setLoading(true);
        setLoadError(null);
      }
      try {
        const [res, ths, cc] = await Promise.all([
          sitroomApi.getTheaterDetail(theater, false),
          sitroomApi.getTheaters(false).catch(() => null),
          sitroomApi.getThreatCrossCheck(theater, false).catch(() => null),
        ]);
        if (myReqId !== reqIdRef.current) return;
        setDetail(res);
        setSitrep(res.sitrep ?? null);
        setCrossCheck(cc);
        if (ths && ths.length > 0) setTheaterList(ths);
        setLoadError(null);
      } catch (err) {
        if (myReqId !== reqIdRef.current) return;
        if (!silent) {
          setLoadError(err instanceof Error ? err.message : "Failed to load theater intelligence");
        }
      } finally {
        if (!silent && myReqId === reqIdRef.current) {
          setLoading(false);
        }
      }
    },
    [theater]
  );

  useEffect(() => {
    void loadTheater(false);
  }, [loadTheater]);

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadTheater(true);
    }
  }, [refresh.revision, loadTheater]);

  const handleGenerateSitRep = async (force: boolean, localOnly = false) => {
    const reqTheater = theater;
    const myGenId = ++genReqRef.current;
    setGenLoading(true);
    setGenError(null);
    try {
      const res = await sitroomApi.generateSitRep(reqTheater, force, localOnly);
      if (myGenId !== genReqRef.current || activeTheaterRef.current !== reqTheater) return;
      setSitrep(res);
    } catch (err) {
      if (myGenId !== genReqRef.current || activeTheaterRef.current !== reqTheater) return;
      setGenError(err instanceof Error ? err.message : "Failed to generate SitRep");
    } finally {
      if (myGenId === genReqRef.current && activeTheaterRef.current === reqTheater) {
        setGenLoading(false);
      }
    }
  };

  const handleRecheckCrossCheck = async () => {
    const reqTheater = theater;
    setCcLoading(true);
    try {
      const cc = await sitroomApi.getThreatCrossCheck(reqTheater, true);
      if (activeTheaterRef.current === reqTheater) {
        setCrossCheck(cc);
      }
    } catch {
      // ignore non-fatal refresh error
    } finally {
      setCcLoading(false);
    }
  };

  const summary = detail?.summary;
  const exposedHoldings = detail?.exposed_holdings ?? [];

  return (
    <div className="space-y-4">
      <FolderTabShell
        sticky
        stickyTopClass="top-16"
        accent="rose"
        ariaLabel="Active theater views"
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as TheaterTab)}
        topContent={
          <div>
            <div className="px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {(theaterList.length > 0
                  ? [
                      ...theaterList
                        .filter((t) => t.id !== "global")
                        .map((t) => ({ id: t.id, label: t.short_name || t.name, is_custom: Boolean(t.is_custom) })),
                      { id: "global", label: "Global Overview", is_custom: false },
                    ]
                  : FALLBACK_THEATERS
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => onChangeTheater(t.id)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition ${
                      theater === t.id
                        ? "bg-rose-500/20 border-rose-500/50 text-rose-200 font-semibold"
                        : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
                    }`}
                  >
                    <span>{t.label}</span>
                    {t.is_custom && (
                      <span className="px-1 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9px] font-bold text-cyan-300">
                        CUSTOM
                      </span>
                    )}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {theater === "us_domestic" && onNavigateHash && (
                  <button
                    type="button"
                    onClick={() => onNavigateHash("#/sitroom/domestic")}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-200 text-xs font-medium"
                  >
                    <ShieldCheck className="w-3.5 h-3.5" />
                    Domestic Deep-Dive
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    const label =
                      detail?.summary?.name ||
                      theaterList.find((t) => t.id === theater)?.name ||
                      FALLBACK_THEATERS.find((t) => t.id === theater)?.label ||
                      theater;
                    const target = `#/metis?tab=debate&mode=briefcase&theater=${encodeURIComponent(
                      theater
                    )}&name=${encodeURIComponent(label)}`;
                    if (onNavigateHash) onNavigateHash(target);
                    else window.location.hash = target;
                  }}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/40 text-amber-200 text-xs font-medium"
                  title="Open a two-voice Metis Debate on this theater"
                >
                  <Scale className="w-3.5 h-3.5" />
                  Debate
                </button>
                <button
                  type="button"
                  onClick={() => onLocateOnMap(theater)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-xs font-medium"
                >
                  <MapPin className="w-3.5 h-3.5" />
                  Command Map
                </button>
              </div>
            </div>

            {summary && (
              <div
                className={`grid grid-cols-2 sm:grid-cols-4 divide-x divide-slate-800/80 border-t border-slate-800/80 text-xs transition-opacity ${
                  loading ? "opacity-65" : ""
                }`}
              >
                <div className="px-3.5 py-2 flex items-center justify-between gap-2">
                  <span className="text-[10.5px] uppercase tracking-wider text-slate-400">Threat</span>
                  <span
                    className={`px-2 py-0.5 rounded border text-[10.5px] font-bold ${alertBadgeStyle(
                      summary.alert_level
                    )}`}
                  >
                    {summary.alert_level}
                  </span>
                </div>
                <div className="px-3.5 py-2 flex items-center justify-between gap-2">
                  <span className="text-[10.5px] uppercase tracking-wider text-slate-400">Escalation</span>
                  <span className="font-bold tabular-nums text-slate-100">
                    {summary.escalation_score}
                    <span className="text-[10px] font-normal text-slate-500">/100</span>
                  </span>
                </div>
                <div className="px-3.5 py-2 flex items-center justify-between gap-2">
                  <span className="text-[10.5px] uppercase tracking-wider text-slate-400">24h Surge</span>
                  <span
                    className={`font-bold tabular-nums ${
                      summary.surge_pct_24h >= 25
                        ? "text-rose-400"
                        : summary.surge_pct_24h >= 0
                        ? "text-amber-300"
                        : "text-emerald-400"
                    }`}
                  >
                    {summary.surge_pct_24h >= 0 ? "+" : ""}
                    {summary.surge_pct_24h.toFixed(1)}%
                  </span>
                </div>
                <div className="px-3.5 py-2 flex items-center justify-between gap-2">
                  <span className="text-[10.5px] uppercase tracking-wider text-slate-400">Reports</span>
                  <span className="font-bold tabular-nums text-slate-200">
                    {summary.events_24h}
                    <span className="text-[10px] font-normal text-slate-500 ml-1">
                      (tone {summary.avg_tone != null ? summary.avg_tone.toFixed(1) : "—"})
                    </span>
                  </span>
                </div>
              </div>
            )}
          </div>
        }
        tabs={[
          {
            id: "sitrep",
            label:
              import.meta.env.VITE_BRIEFCASE_STANDALONE === "true"
                ? "SitRep & Sites"
                : "SitRep & Exposure",
          },
          { id: "timeline", label: "Timeline & Typology" },
          { id: "odds", label: "Odds & Cross-Check" },
          {
            id: "dispatches",
            label: "Dispatches",
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {detail?.articles.length ?? 0}
              </span>
            ),
          },
        ]}
        rightSlot={
          summary && summary.market_channels.length > 0 ? (
            <div className="hidden md:flex items-center gap-1">
              {summary.market_channels.slice(0, 3).map((ch) => (
                <span
                  key={ch}
                  className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-400"
                >
                  {ch}
                </span>
              ))}
            </div>
          ) : undefined
        }
      />

      {loadError && (
        <div className="flex items-center gap-2 px-3.5 py-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{loadError}</span>
        </div>
      )}

      <div className="relative isolate z-0 space-y-4">
        {activeTab === "sitrep" && (
          <>
            <SitRepCard
              theaterName={summary?.name ?? theater}
              theaterSummary={summary}
              sitrep={sitrep}
              hasGeminiKey={Boolean(detail?.has_gemini_key)}
              loading={genLoading}
              error={genError}
              intelUpdatedAt={refresh.status?.last_rss_at ?? detail?.updated_at}
              onGenerate={handleGenerateSitRep}
            />

            {import.meta.env.VITE_BRIEFCASE_STANDALONE !== "true" &&
              !detail?.alpha_locked &&
              exposedHoldings.length > 0 && (
              <div className="bg-[#0d1424] border border-emerald-500/25 rounded-xl p-4 space-y-2.5">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                  <Briefcase className="w-4 h-4" />
                  Your Exposed Holdings — {summary?.name ?? theater}
                </div>
                <div className="flex flex-wrap gap-2">
                  {exposedHoldings.map((h) => (
                    <button
                      key={h.symbol}
                      type="button"
                      onClick={() => onNavigateHash?.(`#/stock/${encodeURIComponent(h.symbol)}`)}
                      className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700 text-xs transition"
                    >
                      <span className="font-bold text-cyan-300">{h.symbol}</span>
                      <span className="text-slate-300">{h.channel}</span>
                      <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] font-semibold text-amber-300">
                        {h.sensitivity}
                      </span>
                      {h.market_value != null && (
                        <span className="text-[11px] font-mono text-slate-400">
                          ${h.market_value.toLocaleString()}
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {(detail?.sites ?? []).length > 0 && (
              <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Monitored Chokepoints &amp; Strategic Sites
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {detail?.sites.map((s) => {
                    const links = buildOsintLinks(s.lat, s.lng);
                    return (
                      <div
                        key={s.id}
                        title={s.summary}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-300"
                      >
                        <span>{s.name}</span>
                        <a href={links.adsb} target="_blank" rel="noreferrer" className="text-[9.5px] text-sky-400 hover:underline">
                          ADS-B
                        </a>
                        <a href={links.ais} target="_blank" rel="noreferrer" className="text-[9.5px] text-cyan-400 hover:underline">
                          AIS
                        </a>
                        <a href={links.firms} target="_blank" rel="noreferrer" className="text-[9.5px] text-amber-400 hover:underline">
                          FIRMS
                        </a>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </>
        )}

        {activeTab === "timeline" && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                  Escalation Volume &amp; Tone Trajectory
                </h3>
                <span className="text-[11px] text-slate-500">
                  {detail?.timeline_source === "local_history"
                    ? "Local SQLite History"
                    : detail?.timeline_source === "rss_fallback"
                    ? "OSINT Date Fallback"
                    : "GDELT DOC 2.0"}
                </span>
              </div>
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={detail?.timeline ?? []}>
                    <defs>
                      <linearGradient id="sitroomVolGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.45} />
                        <stop offset="95%" stopColor="#f43f5e" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                    <YAxis yAxisId="left" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                    <YAxis
                      yAxisId="right"
                      orientation="right"
                      tick={{ fill: "#38bdf8", fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "#0f172a",
                        borderColor: "#334155",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Area
                      yAxisId="left"
                      type="monotone"
                      dataKey="volume"
                      name="Report Volume"
                      stroke="#f43f5e"
                      fill="url(#sitroomVolGrad)"
                      strokeWidth={2}
                    />
                    <Line
                      yAxisId="right"
                      type="monotone"
                      dataKey="avg_tone"
                      name="Avg Tone"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      dot={false}
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                Event Typology Breakdown
              </h3>
              <div className="space-y-2.5">
                {(detail?.category_breakdown ?? []).slice(0, 6).map((item) => {
                  const maxCnt = detail?.category_breakdown[0]?.count || 1;
                  const pct = Math.max(8, Math.round((item.count / maxCnt) * 100));
                  return (
                    <div key={item.category} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">
                          {CATEGORY_LABELS[item.category] || item.category}
                        </span>
                        <span className="tabular-nums text-slate-400 font-semibold">{item.count}</span>
                      </div>
                      <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                        <div
                          className="h-full bg-gradient-to-r from-rose-500 to-amber-400 rounded-full"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
                {(detail?.category_breakdown ?? []).length === 0 && (
                  <div className="text-xs text-slate-500">No classified incidents yet.</div>
                )}
              </div>
            </div>
          </div>
        )}

        {activeTab === "odds" && (
          <div className="space-y-4">
            <ThreatCrossCheckPanel
              data={crossCheck}
              loading={loading && !crossCheck}
              rechecking={ccLoading}
              onRecheck={() => void handleRecheckCrossCheck()}
            />
            <PredictionMarketsPanel
              title={`Polymarket Implied Odds — ${summary?.name ?? theater}`}
              subtitle="Real-money crowd probabilities matched to this theater (fed into AI SitRep)"
              markets={detail?.prediction_markets ?? []}
              emptyText="No active Polymarket geopolitical contracts matched this theater yet — click Refresh Intel to sync."
            />
          </div>
        )}

        {activeTab === "dispatches" && (
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-200">
                Latest {summary?.name ?? theater} Dispatches ({detail?.articles.length ?? 0})
              </span>
            </div>
            <div className="divide-y divide-slate-800/70">
              {(detail?.articles ?? []).slice(0, 20).map((art) => (
                <div key={art.id} className="px-4 py-3 flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1 flex-1 min-w-[240px]">
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                      <span
                        className={`px-1.5 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(
                          art.severity
                        )}`}
                      >
                        {art.severity}
                      </span>
                      <span className="text-slate-400 font-semibold">{art.publisher}</span>
                      {art.location_name && <span className="text-cyan-300">· {art.location_name}</span>}
                      <span className="text-slate-500">· {formatRelativeTime(art.published_at)}</span>
                    </div>
                    <div className="text-xs font-medium text-slate-100">{art.title}</div>
                    {art.summary && <p className="text-[11px] text-slate-400 line-clamp-2">{art.summary}</p>}
                  </div>
                  <a
                    href={art.link}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-cyan-300 shrink-0"
                  >
                    Read
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              ))}
              {(detail?.articles ?? []).length === 0 && (
                <div className="p-6 text-center text-xs text-slate-500">
                  {loading ? "Loading theater dispatches..." : "No recent dispatches captured for this theater."}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
