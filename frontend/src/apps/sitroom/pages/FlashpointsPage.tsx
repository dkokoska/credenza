import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, ArrowRight, ChevronDown, ChevronRight, ExternalLink, FileText, Flame, Globe, MapPin, Plane, Plus, Radar, Radio, ShieldAlert, Trash2, TrendingUp, WifiOff, Zap } from "lucide-react";
import { THEATER_LABELS, alertBadgeStyle, crossCheckVerdictStyle, formatRelativeTime, severityBadgeStyle, sitroomApi } from "../api";
import { GlobalBriefCard } from "../components/GlobalBriefCard";
import { MarketImpactStrip } from "../components/MarketImpactStrip";
import { PredictionMarketsPanel } from "../components/PredictionMarketsPanel";
import { RefreshControls } from "../components/RefreshControls";
import { ThreatCrossCheckPanel } from "../components/ThreatCrossCheckPanel";
import { WatchAlertsBar } from "../components/WatchAlertsBar";
import type {
  EmergingTheaterCandidate,
  FlashpointsResponse,
  GlobalBriefResponse,
  MarketImpactResponse,
  PredictionMarketsResponse,
  TelemetryPulseResponse,
  TheaterCrossCheckCompact,
  ThreatCrossCheckResponse,
} from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  onLocateOnMap: (theaterId: string) => void;
  onOpenSitRep: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
}

export const FlashpointsPage: React.FC<Props> = ({
  onLocateOnMap,
  onOpenSitRep,
  onNavigateHash,
  refresh,
}) => {
  const [radar, setRadar] = useState<FlashpointsResponse | null>(null);
  const [globalCrossCheck, setGlobalCrossCheck] = useState<ThreatCrossCheckResponse | null>(null);
  const [theaterCrossMap, setTheaterCrossMap] = useState<Record<string, TheaterCrossCheckCompact>>({});
  const [ccLoading, setCcLoading] = useState(false);
  const [market, setMarket] = useState<MarketImpactResponse | null>(null);
  const [pmData, setPmData] = useState<PredictionMarketsResponse | null>(null);
  const [brief, setBrief] = useState<GlobalBriefResponse | null>(null);
  const [hasGeminiKey, setHasGeminiKey] = useState(false);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefUpdating, setBriefUpdating] = useState(false);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [emerging, setEmerging] = useState<EmergingTheaterCandidate[]>([]);
  const [showAddCustom, setShowAddCustom] = useState(false);
  const [customName, setCustomName] = useState("");
  const [customKeywords, setCustomKeywords] = useState("");
  const [customLat, setCustomLat] = useState("20.0");
  const [customLng, setCustomLng] = useState("0.0");
  const [customBusy, setCustomBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [telemetryPulse, setTelemetryPulse] = useState<TelemetryPulseResponse | null>(null);
  type DeskTab = "radar" | "crosscheck" | "odds" | "markets" | "telemetry";
  const [deskTab, setDeskTab] = useState<DeskTab>("radar");
  const [expandedTheater, setExpandedTheater] = useState<string | null>(null);
  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);
  const lowerTabsRef = useRef<HTMLDivElement | null>(null);

  const jumpToTab = (tab: DeskTab) => {
    setDeskTab(tab);
    window.requestAnimationFrame(() => {
      lowerTabsRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  };

  const loadData = useCallback(async () => {
    const myReqId = ++reqIdRef.current;
    const [fp, mk, pm, gb, tr, ccOv, tp] = await Promise.all([
      sitroomApi.getFlashpoints(false),
      sitroomApi.getMarketImpact(false),
      sitroomApi.getPredictionMarkets("all", 14, false).catch(() => null),
      sitroomApi.getGlobalBrief().catch(() => ({ brief: null, has_gemini_key: false })),
      sitroomApi.getLocalTriage().catch(() => ({ triage: null })),
      sitroomApi.getThreatCrossCheckOverview(false).catch(() => null),
      sitroomApi.getTelemetryPulse("global", false).catch(() => null),
    ]);
    if (myReqId !== reqIdRef.current) return;
    setRadar(fp);
    setMarket(mk);
    setPmData(pm);
    setBrief(gb.brief ?? null);
    setHasGeminiKey(Boolean(gb.has_gemini_key));
    setEmerging(tr?.triage?.emerging_theaters ?? []);
    if (tp) setTelemetryPulse(tp);
    if (ccOv) {
      setGlobalCrossCheck(ccOv.global_check);
      const map: Record<string, TheaterCrossCheckCompact> = {};
      for (const row of ccOv.theaters) {
        map[row.theater] = row;
      }
      setTheaterCrossMap(map);
    }
  }, []);

  const handleRecheckOverview = async () => {
    setCcLoading(true);
    try {
      const ccOv = await sitroomApi.getThreatCrossCheckOverview(true);
      setGlobalCrossCheck(ccOv.global_check);
      const map: Record<string, TheaterCrossCheckCompact> = {};
      for (const row of ccOv.theaters) {
        map[row.theater] = row;
      }
      setTheaterCrossMap(map);
    } catch {
      // ignore non-fatal error
    } finally {
      setCcLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadData();
    }
  }, [refresh.revision, loadData]);

  const handleGenerateBrief = async (force: boolean, localOnly = false) => {
    setBriefLoading(true);
    setBriefError(null);
    try {
      const res = await sitroomApi.generateGlobalBrief(force, localOnly);
      setBrief(res);
    } catch (err) {
      setBriefError(err instanceof Error ? err.message : "Failed to generate Global Morning Brief");
    } finally {
      setBriefLoading(false);
    }
  };

  const handleUpdateBrief = async (localOnly = false) => {
    setBriefUpdating(true);
    setBriefError(null);
    try {
      const res = await sitroomApi.augmentGlobalBrief(localOnly);
      setBrief(res);
    } catch (err) {
      setBriefError(err instanceof Error ? err.message : "Failed to update Global Brief");
    } finally {
      setBriefUpdating(false);
    }
  };

  const handleTrackEmerging = async (cand: EmergingTheaterCandidate) => {
    setCustomBusy(cand.suggested_id);
    setNotice(null);
    try {
      const created = await sitroomApi.createCustomTheater({
        theater_id: cand.suggested_id,
        name: cand.name,
        short_name: cand.short_name,
        description: cand.description || cand.rationale,
        center_lat: cand.center_lat,
        center_lng: cand.center_lng,
        keywords: cand.keywords,
        gdelt_query: cand.gdelt_query,
      });
      setNotice(`Now tracking "${created.name}" as a live Briefcase theater.`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const handleCreateCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!customName.trim()) return;
    setCustomBusy("__manual__");
    setNotice(null);
    try {
      const kws = customKeywords
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const created = await sitroomApi.createCustomTheater({
        name: customName.trim(),
        keywords: kws.length > 0 ? kws : [customName.trim()],
        center_lat: Number(customLat) || 20,
        center_lng: Number(customLng) || 0,
      });
      setCustomName("");
      setCustomKeywords("");
      setShowAddCustom(false);
      setNotice(`Added custom theater "${created.name}".`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const handleDeleteCustom = async (theaterId: string, name: string) => {
    setCustomBusy(theaterId);
    setNotice(null);
    try {
      await sitroomApi.deleteCustomTheater(theaterId);
      setNotice(`Removed custom theater "${name}".`);
      await loadData();
    } finally {
      setCustomBusy(null);
    }
  };

  const trackedIds = new Set((radar?.alerts ?? []).map((a) => a.theater));
  const trackedNamesLower = new Set((radar?.alerts ?? []).map((a) => a.name.toLowerCase()));
  const untrackedEmerging = emerging.filter(
    (e) => !trackedIds.has(e.suggested_id) && !trackedNamesLower.has(e.name.toLowerCase())
  );

  const deskHud = useMemo(() => {
    const alerts = radar?.alerts ?? [];
    const topAlert =
      alerts.length > 0
        ? [...alerts].sort((a, b) => b.escalation_score - a.escalation_score)[0]
        : null;
    const livePosture =
      brief?.current_posture || brief?.overall_posture || topAlert?.alert_level || "ELEVATED";
    const movers = pmData?.movers ?? pmData?.markets ?? [];
    const topMover =
      movers.length > 0
        ? [...movers].sort(
            (a, b) => Math.abs(b.change_24h_pts ?? 0) - Math.abs(a.change_24h_pts ?? 0)
          )[0]
        : null;
    const keyProxyOrder = ["CL=F", "GLD", "^VIX", "ITA"];
    const keyProxies = keyProxyOrder
      .map((sym) => (market?.proxies ?? []).find((p) => p.symbol === sym))
      .filter((x): x is NonNullable<typeof x> => Boolean(x));
    return { topAlert, livePosture, topMover, keyProxies };
  }, [radar?.alerts, brief?.current_posture, brief?.overall_posture, pmData?.movers, pmData?.markets, market?.proxies]);

  const marketsTabCount =
    !market?.alpha_locked && (market?.portfolio_exposures?.length ?? 0) > 0
      ? `${market?.portfolio_exposures.length} exposed`
      : `${market?.proxies?.length ?? 0} proxies`;

  const fabAlerts = telemetryPulse?.fab_zone_alerts ?? [];
  const criticalOutages = (telemetryPulse?.outages ?? []).filter((o) => o.level === "critical");
  const swKpMax = telemetryPulse?.space_weather?.kp_max_24h ?? 0;
  const telemetryAlertBadge =
    fabAlerts.length +
    criticalOutages.length +
    (swKpMax >= 6 ? 1 : 0) +
    (telemetryPulse?.federal_register?.length ?? 0);

  return (
    <div className="space-y-4">
      {/* Sticky Situation Desk Command Bar + 4-Cell HUD */}
      <div className="sticky top-0 z-[15] -mx-1 px-1 pt-1 pb-1 bg-[#0b1120]/95 backdrop-blur-md">
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
          <div className="px-3.5 py-2 flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <Flame className="w-4 h-4 text-rose-400 shrink-0" />
              <span className="text-sm font-semibold text-slate-100">Situation Desk</span>
              <span className="text-[11px] text-slate-400 hidden sm:inline truncate">
                Global PDB, flashpoint radar, odds &amp; book impact
              </span>
              {fabAlerts.length > 0 && (
                <button
                  type="button"
                  onClick={() => jumpToTab("telemetry")}
                  className="px-2 py-0.5 rounded-md bg-rose-500/20 border border-rose-500/45 text-[10px] font-bold text-rose-200 animate-pulse"
                >
                  Fab-Zone Quake ({fabAlerts.length})
                </button>
              )}
              {criticalOutages.length > 0 && (
                <button
                  type="button"
                  onClick={() => jumpToTab("telemetry")}
                  className="px-2 py-0.5 rounded-md bg-amber-500/15 border border-amber-500/40 text-[10px] font-semibold text-amber-200"
                >
                  IODA Blackouts: {criticalOutages.length}
                </button>
              )}
              {swKpMax >= 6 && (
                <button
                  type="button"
                  onClick={() => jumpToTab("telemetry")}
                  className="px-2 py-0.5 rounded-md bg-cyan-500/15 border border-cyan-500/40 text-[10px] font-semibold text-cyan-200"
                >
                  NOAA {telemetryPulse?.space_weather?.storm_scale}
                </button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  const opening = !showAddCustom;
                  setShowAddCustom(opening);
                  if (opening) jumpToTab("radar");
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold transition"
              >
                <Plus className="w-3.5 h-3.5" />
                Track Custom Theater
              </button>
              <RefreshControls refresh={refresh} fallbackUpdatedAt={radar?.updated_at} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 divide-y sm:divide-y-0 xl:divide-x divide-slate-800/80">
            <button
              type="button"
              onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
              className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1"
            >
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                  <Globe className="w-3 h-3 text-amber-400" />
                  Global Posture
                </span>
                <span className="text-slate-500">
                  {brief?.updates?.length ? `+${brief.updates.length} check-in` : "Briefcase Desk"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`px-2 py-0.5 rounded border text-[11px] font-bold ${alertBadgeStyle(
                    deskHud.livePosture
                  )}`}
                >
                  {deskHud.livePosture}
                </span>
                <span className="text-[11px] text-slate-400 truncate">
                  {radar?.alerts.length ?? 0} tracked theaters
                </span>
              </div>
            </button>

            <button
              type="button"
              onClick={() => deskHud.topAlert && onOpenSitRep(deskHud.topAlert.theater)}
              className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1 group"
            >
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                  <Flame className="w-3 h-3 text-rose-400" />
                  Top Escalation
                </span>
                <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition" />
              </div>
              {deskHud.topAlert ? (
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-xs font-bold text-slate-100 truncate">
                    {deskHud.topAlert.short_name || deskHud.topAlert.name}
                  </span>
                  <span className="text-xs font-bold tabular-nums text-rose-300 shrink-0">
                    {deskHud.topAlert.escalation_score}/100 ({deskHud.topAlert.surge_pct_24h >= 0 ? "+" : ""}
                    {deskHud.topAlert.surge_pct_24h.toFixed(0)}%)
                  </span>
                </div>
              ) : (
                <span className="text-[11px] text-slate-500">Loading flashpoints...</span>
              )}
            </button>

            <button
              type="button"
              onClick={() => jumpToTab("odds")}
              className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1 group"
            >
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                  <Activity className="w-3 h-3 text-cyan-400" />
                  24h Odds Mover
                </span>
                <span className="inline-flex items-center gap-1">
                  {deskHud.topMover && (
                    <span className="text-cyan-300 font-semibold tabular-nums">
                      {deskHud.topMover.yes_prob.toFixed(0)}% YES
                    </span>
                  )}
                  <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition" />
                </span>
              </div>
              {deskHud.topMover ? (
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[11px] font-medium text-slate-200 truncate">
                    {deskHud.topMover.title}
                  </span>
                  {deskHud.topMover.change_24h_pts != null && (
                    <span
                      className={`text-[11px] font-bold tabular-nums shrink-0 ${
                        deskHud.topMover.change_24h_pts >= 0 ? "text-emerald-400" : "text-rose-400"
                      }`}
                    >
                      {deskHud.topMover.change_24h_pts >= 0 ? "+" : ""}
                      {deskHud.topMover.change_24h_pts.toFixed(1)}p
                    </span>
                  )}
                </div>
              ) : (
                <span className="text-[11px] text-slate-500">No odds contracts loaded</span>
              )}
            </button>

            <button
              type="button"
              onClick={() => jumpToTab("markets")}
              className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1 group"
            >
              <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                  <TrendingUp className="w-3 h-3 text-emerald-400" />
                  Proxies &amp; Book
                </span>
                <span className="inline-flex items-center gap-1 text-[10px] text-cyan-300">
                  {!market?.alpha_locked && (market?.portfolio_exposures?.length ?? 0) > 0
                    ? `${market?.portfolio_exposures.length} exposed`
                    : "Book & Proxies"}
                  <ArrowRight className="w-3 h-3 text-slate-500 group-hover:text-cyan-400 transition" />
                </span>
              </div>
              {deskHud.keyProxies.length > 0 ? (
                <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[10.5px] tabular-nums">
                  {deskHud.keyProxies.map((p) => {
                    const up = (p.change_pct ?? 0) >= 0;
                    return (
                      <span key={p.symbol} className="inline-flex items-center gap-1">
                        <span className="text-slate-400">{p.symbol}</span>
                        <span className={`font-semibold ${up ? "text-emerald-400" : "text-rose-400"}`}>
                          {p.change_pct != null ? `${up ? "+" : ""}${(p.change_pct * 100).toFixed(1)}%` : "—"}
                        </span>
                      </span>
                    );
                  })}
                </div>
              ) : (
                <span className="text-[11px] text-slate-500">Loading market proxies...</span>
              )}
            </button>
          </div>
        </div>
      </div>

      <div className="relative isolate space-y-4">
        {/* Watch Alerts (Desk-scoped) */}
        <WatchAlertsBar
          refreshRevision={refresh.revision}
          onLocateOnMap={onLocateOnMap}
          onOpenSitRep={onOpenSitRep}
        />

        {/* Full-Width Living Global Brief ("PDB") Mode */}
        <GlobalBriefCard
          brief={brief}
          hasGeminiKey={hasGeminiKey}
          loading={briefLoading}
          updating={briefUpdating}
          error={briefError}
          intelUpdatedAt={refresh.status?.last_rss_at ?? radar?.updated_at}
          exposedHoldings={market?.portfolio_exposures}
          alphaLocked={market?.alpha_locked}
          onGenerate={handleGenerateBrief}
          onUpdate={handleUpdateBrief}
          onNavigateHash={onNavigateHash}
        />

        {/* Lower Desk Folder Tabs */}
        <div
          ref={lowerTabsRef}
          className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden"
        >
          <div className="px-3 pt-2 flex flex-wrap items-center justify-between gap-2 bg-slate-950/35 border-b border-slate-800/80">
            <div className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                onClick={() => setDeskTab("radar")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-t-lg border border-b-0 text-xs font-semibold transition ${
                  deskTab === "radar"
                    ? "bg-[#0d1424] border-slate-700 text-cyan-200 -mb-px pb-[7px]"
                    : "bg-slate-900/40 border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                <span>Flashpoint Radar</span>
                <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-[10px] tabular-nums text-slate-300">
                  {radar?.alerts.length ?? 0}
                </span>
                {untrackedEmerging.length > 0 && (
                  <span className="px-1.5 py-0.2 rounded bg-emerald-500/15 border border-emerald-500/40 text-[10px] font-bold text-emerald-300">
                    +{untrackedEmerging.length} new
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setDeskTab("crosscheck")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-t-lg border border-b-0 text-xs font-semibold transition ${
                  deskTab === "crosscheck"
                    ? "bg-[#0d1424] border-slate-700 text-cyan-200 -mb-px pb-[7px]"
                    : "bg-slate-900/40 border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                <span>Cross-Check</span>
                {globalCrossCheck?.verdict_label && (
                  <span
                    className={`px-1.5 py-0.2 rounded border text-[10px] font-semibold ${crossCheckVerdictStyle(
                      globalCrossCheck.verdict
                    )}`}
                  >
                    {globalCrossCheck.verdict_label}
                  </span>
                )}
              </button>

              <button
                type="button"
                onClick={() => setDeskTab("odds")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-t-lg border border-b-0 text-xs font-semibold transition ${
                  deskTab === "odds"
                    ? "bg-[#0d1424] border-slate-700 text-cyan-200 -mb-px pb-[7px]"
                    : "bg-slate-900/40 border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                <span>Prediction Odds</span>
                <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-[10px] tabular-nums text-slate-300">
                  {pmData?.markets.length ?? 0}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setDeskTab("markets")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-t-lg border border-b-0 text-xs font-semibold transition ${
                  deskTab === "markets"
                    ? "bg-[#0d1424] border-slate-700 text-cyan-200 -mb-px pb-[7px]"
                    : "bg-slate-900/40 border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                <span>Markets &amp; Book</span>
                <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-[10px] tabular-nums text-slate-300">
                  {marketsTabCount}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setDeskTab("telemetry")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-t-lg border border-b-0 text-xs font-semibold transition ${
                  deskTab === "telemetry"
                    ? "bg-[#0d1424] border-slate-700 text-cyan-200 -mb-px pb-[7px]"
                    : "bg-slate-900/40 border-transparent text-slate-400 hover:text-slate-200"
                }`}
              >
                <span>Physical &amp; Filings</span>
                <span className="px-1.5 py-0.2 rounded bg-slate-900 border border-slate-700 text-[10px] tabular-nums text-slate-300">
                  {telemetryAlertBadge}
                </span>
              </button>
            </div>

            {deskTab === "radar" && (
              <span className="hidden lg:inline text-[11px] text-slate-500 pb-1.5">
                Click any theater row for headlines &amp; market channels
              </span>
            )}
          </div>

          <div className="p-4 space-y-4">
            {deskTab === "radar" && (
              <>
                {notice && (
                  <div className="px-3.5 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-200">
                    {notice}
                  </div>
                )}

                {showAddCustom && (
                  <form
                    onSubmit={(e) => void handleCreateCustom(e)}
                    className="bg-slate-950/60 border border-cyan-500/35 rounded-xl p-3.5 grid grid-cols-1 sm:grid-cols-6 gap-2.5 text-xs"
                  >
                    <input
                      type="text"
                      value={customName}
                      onChange={(e) => setCustomName(e.target.value)}
                      placeholder="Theater Name (e.g. Arctic Shipping)"
                      className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                    />
                    <input
                      type="text"
                      value={customKeywords}
                      onChange={(e) => setCustomKeywords(e.target.value)}
                      placeholder="Keywords (comma-separated: arctic, svalbard, icebreaker)"
                      className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                    />
                    <input
                      type="number"
                      step="0.1"
                      value={customLat}
                      onChange={(e) => setCustomLat(e.target.value)}
                      placeholder="Lat"
                      className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                    />
                    <div className="flex gap-2">
                      <input
                        type="number"
                        step="0.1"
                        value={customLng}
                        onChange={(e) => setCustomLng(e.target.value)}
                        placeholder="Lng"
                        className="w-20 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
                      />
                      <button
                        type="submit"
                        disabled={customBusy !== null || !customName.trim()}
                        className="flex-1 px-3 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold disabled:opacity-50"
                      >
                        Add
                      </button>
                    </div>
                  </form>
                )}

                {untrackedEmerging.length > 0 && (
                  <div className="bg-slate-950/60 border border-emerald-500/35 rounded-xl p-3.5 space-y-2.5">
                    <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
                      <Radar className="w-4 h-4" />
                      Emerging Flashpoint Discovery (Local Gemma 4 Triage)
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      {untrackedEmerging.map((cand) => (
                        <div
                          key={cand.suggested_id}
                          className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 flex flex-col justify-between gap-2.5 text-xs"
                        >
                          <div className="space-y-1.5">
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-semibold text-slate-100">{cand.name}</span>
                              <span
                                className={`px-1.5 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadgeStyle(
                                  cand.severity
                                )}`}
                              >
                                {cand.severity} · {cand.source_count}
                              </span>
                            </div>
                            {cand.rationale && <p className="text-[11px] text-slate-300">{cand.rationale}</p>}
                            <div className="flex flex-wrap gap-1">
                              {cand.keywords.slice(0, 4).map((kw) => (
                                <span
                                  key={kw}
                                  className="px-1.5 py-0.2 rounded bg-slate-950 border border-slate-800 text-[10px] text-cyan-300"
                                >
                                  {kw}
                                </span>
                              ))}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={customBusy !== null}
                            onClick={() => void handleTrackEmerging(cand)}
                            className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold disabled:opacity-50"
                          >
                            <Plus className="w-3.5 h-3.5" />
                            Track as Theater
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Compact Ranked Escalation Ladder */}
                <div className="rounded-lg border border-slate-800 divide-y divide-slate-800/80 overflow-hidden bg-slate-950/30">
                  <div className="hidden md:grid md:grid-cols-12 gap-3 px-3.5 py-2 bg-slate-900/80 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    <div className="col-span-4">Theater</div>
                    <div className="col-span-2">Posture &amp; Score</div>
                    <div className="col-span-1 text-right">24h Surge</div>
                    <div className="col-span-1 text-right">Tone</div>
                    <div className="col-span-2">Cross-Check</div>
                    <div className="col-span-2 text-right">Actions</div>
                  </div>

                  {(radar?.alerts ?? []).length === 0 ? (
                    <div className="p-6 text-center text-xs text-slate-500">
                      Loading tracked theaters...
                    </div>
                  ) : (
                    (radar?.alerts ?? []).map((a) => {
                      const isExpanded = expandedTheater === a.theater;
                      const cross = theaterCrossMap[a.theater];
                      return (
                        <div key={a.theater} className="transition-colors">
                          <div
                            role="button"
                            tabIndex={0}
                            onClick={() => setExpandedTheater((prev) => (prev === a.theater ? null : a.theater))}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                setExpandedTheater((prev) => (prev === a.theater ? null : a.theater));
                              }
                            }}
                            className="px-3.5 py-2.5 grid grid-cols-1 md:grid-cols-12 items-center gap-2 md:gap-3 hover:bg-slate-900/65 cursor-pointer text-xs"
                          >
                            <div className="md:col-span-4 flex items-center gap-2 min-w-0">
                              {isExpanded ? (
                                <ChevronDown className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                              ) : (
                                <ChevronRight className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                              )}
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5">
                                  <span className="font-semibold text-slate-100 truncate">{a.name}</span>
                                  {a.is_custom && (
                                    <span className="px-1.5 py-0.2 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300 uppercase shrink-0">
                                      Custom
                                    </span>
                                  )}
                                </div>
                                <div className="text-[10.5px] text-slate-500 tabular-nums">
                                  {a.events_24h} events 24h · 7D avg {a.prior_daily_avg}/d
                                </div>
                              </div>
                            </div>

                            <div className="md:col-span-2 flex items-center">
                              <span
                                className={`px-2 py-0.5 rounded border text-[10px] font-bold tabular-nums ${alertBadgeStyle(
                                  a.alert_level
                                )}`}
                              >
                                {a.alert_level} · {a.escalation_score}
                              </span>
                            </div>

                            <div
                              className={`md:col-span-1 md:text-right font-bold tabular-nums ${
                                a.surge_pct_24h >= 25
                                  ? "text-rose-400"
                                  : a.surge_pct_24h >= 0
                                  ? "text-amber-300"
                                  : "text-emerald-400"
                              }`}
                            >
                              <span className="md:hidden text-[10px] text-slate-500 font-normal mr-1">Surge:</span>
                              {a.surge_pct_24h >= 0 ? "+" : ""}
                              {a.surge_pct_24h.toFixed(1)}%
                            </div>

                            <div className="md:col-span-1 md:text-right font-mono tabular-nums text-slate-300">
                              <span className="md:hidden text-[10px] text-slate-500 font-sans mr-1">Tone:</span>
                              {a.avg_tone != null ? a.avg_tone.toFixed(2) : "—"}
                            </div>

                            <div className="md:col-span-2 flex items-center">
                              {cross ? (
                                <span
                                  title={`Calibrated ${cross.calibrated_score}/100 vs Media ${cross.media_score}/100`}
                                  className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${crossCheckVerdictStyle(
                                    cross.verdict
                                  )}`}
                                >
                                  {cross.verdict_label}
                                </span>
                              ) : (
                                <span className="text-[11px] text-slate-600">—</span>
                              )}
                            </div>

                            <div
                              className="md:col-span-2 flex items-center justify-end gap-1.5"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <button
                                type="button"
                                onClick={() => onLocateOnMap(a.theater)}
                                title="Locate on Command Map"
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-[11px] font-medium"
                              >
                                <MapPin className="w-3 h-3" />
                                <span className="hidden lg:inline">Map</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => onOpenSitRep(a.theater)}
                                title="Open Theater SitRep"
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-[11px] font-semibold"
                              >
                                <ShieldAlert className="w-3 h-3" />
                                <span>SitRep</span>
                              </button>
                              {a.is_custom && (
                                <button
                                  type="button"
                                  disabled={customBusy !== null}
                                  onClick={() => void handleDeleteCustom(a.theater, a.name)}
                                  title="Remove custom theater"
                                  className="p-1 rounded bg-slate-900 hover:bg-rose-500/20 border border-slate-700 text-slate-400 hover:text-rose-300"
                                >
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                          </div>

                          {isExpanded && (
                            <div className="bg-slate-950/60 border-t border-slate-800/80 px-4 py-3 space-y-2.5 text-xs">
                              {a.top_headlines.length > 0 && (
                                <div className="space-y-1">
                                  <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                                    Triggering Headlines
                                  </div>
                                  <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
                                    {a.top_headlines.map((h, i) => (
                                      <li key={i}>{h}</li>
                                    ))}
                                  </ul>
                                </div>
                              )}
                              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                                <div className="flex flex-wrap gap-1">
                                  {a.market_channels.map((ch) => (
                                    <span
                                      key={ch}
                                      className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-300"
                                    >
                                      {ch}
                                    </span>
                                  ))}
                                </div>
                                <div className="flex items-center gap-2">
                                  <button
                                    type="button"
                                    onClick={() => onLocateOnMap(a.theater)}
                                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-[11px] font-medium"
                                  >
                                    <MapPin className="w-3 h-3" />
                                    Locate on Map
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => onOpenSitRep(a.theater)}
                                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-200 text-[11px] font-semibold"
                                  >
                                    <ShieldAlert className="w-3 h-3" />
                                    Open Full SitRep
                                  </button>
                                </div>
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>
              </>
            )}

            {deskTab === "crosscheck" && (
              <ThreatCrossCheckPanel
                data={globalCrossCheck}
                loading={!globalCrossCheck && !radar}
                rechecking={ccLoading}
                onRecheck={() => void handleRecheckOverview()}
              />
            )}

            {deskTab === "odds" && (
              <PredictionMarketsPanel
                title="Prediction Market Odds (Polymarket & Kalshi)"
                subtitle="Live geopolitical, tariff, and macro probability pricing"
                markets={pmData?.markets ?? []}
                movers={pmData?.movers ?? []}
                showTheaterTag
                degraded={pmData?.degraded}
              />
            )}

            {deskTab === "markets" && (
              <MarketImpactStrip
                data={market}
                onSelectSymbol={onNavigateHash ? (sym) => onNavigateHash(`#/stock/${sym}`) : undefined}
              />
            )}

            {deskTab === "telemetry" && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
                {/* 1. Federal Register EO / OFAC / BIS */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                      <FileText className="w-4 h-4 text-cyan-400" />
                      Federal Register (EO / OFAC / BIS)
                    </span>
                    <span className="text-[10.5px] text-slate-500">
                      {telemetryPulse?.federal_register?.length ?? 0} official filings
                    </span>
                  </div>
                  {(telemetryPulse?.federal_register?.length ?? 0) === 0 ? (
                    <div className="text-[11px] text-slate-500 py-3">
                      No recent Federal Register Executive Orders, OFAC sanctions, or BIS notices loaded.
                    </div>
                  ) : (
                    <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                      {(telemetryPulse?.federal_register ?? []).slice(0, 10).map((doc) => (
                        <a
                          key={doc.document_number}
                          href={doc.url}
                          target="_blank"
                          rel="noreferrer"
                          className="block rounded-lg border border-slate-800/80 bg-slate-900/60 hover:border-cyan-500/40 p-2.5 space-y-1 transition"
                        >
                          <div className="flex items-center justify-between gap-2 text-[10px]">
                            <span
                              className={`px-1.5 py-0.2 rounded border font-semibold uppercase ${
                                doc.category === "bis_export_control"
                                  ? "bg-rose-500/15 border-rose-500/35 text-rose-200"
                                  : doc.category === "ofac_sanctions"
                                  ? "bg-amber-500/15 border-amber-500/35 text-amber-200"
                                  : "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
                              }`}
                            >
                              {doc.category === "bis_export_control"
                                ? "BIS Export Control"
                                : doc.category === "ofac_sanctions"
                                ? "OFAC Sanctions"
                                : "Executive Order"}
                            </span>
                            <span className="text-slate-400 tabular-nums inline-flex items-center gap-1">
                              {doc.publication_date}
                              <ExternalLink className="w-3 h-3" />
                            </span>
                          </div>
                          <div className="text-xs font-medium text-slate-100 leading-snug line-clamp-2">
                            {doc.title}
                          </div>
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {/* 2. IODA Global Internet Blackouts */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                      <WifiOff className="w-4 h-4 text-amber-400" />
                      IODA Global Internet Blackouts
                    </span>
                    <span className="text-[10.5px] text-slate-500">
                      {telemetryPulse?.outages?.length ?? 0} active alerts
                    </span>
                  </div>
                  {(telemetryPulse?.outages?.length ?? 0) === 0 ? (
                    <div className="text-[11px] text-slate-500 py-3">
                      No active country-level BGP or probing outages detected across tracked feeds.
                    </div>
                  ) : (
                    <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                      {(telemetryPulse?.outages ?? []).slice(0, 12).map((o) => (
                        <a
                          key={o.id}
                          href={o.url}
                          target="_blank"
                          rel="noreferrer"
                          className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-900/60 hover:border-amber-500/40 px-3 py-2 transition"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold text-slate-100">
                                {o.country_name} ({o.country_code})
                              </span>
                              <span
                                className={`px-1.5 py-0.2 rounded border text-[9.5px] font-bold uppercase ${
                                  o.level === "critical"
                                    ? "bg-rose-500/15 border-rose-500/40 text-rose-200"
                                    : "bg-amber-500/15 border-amber-500/40 text-amber-200"
                                }`}
                              >
                                {o.level}
                              </span>
                            </div>
                            <div className="text-[10.5px] text-slate-400">
                              {THEATER_LABELS[o.theater] || o.theater} · {o.datasource}
                              {o.condition ? ` (${o.condition})` : ""}
                            </div>
                          </div>
                          <span className="text-[10px] text-slate-500 shrink-0 inline-flex items-center gap-1">
                            {formatRelativeTime(o.detected_at)}
                            <ExternalLink className="w-3 h-3" />
                          </span>
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {/* 3. USGS Earthquakes & NASA EONET Physical Hazards */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                      <Radio className="w-4 h-4 text-orange-400" />
                      Seismic &amp; Natural Hazards (USGS M4.5+ / NASA EONET)
                    </span>
                    <button
                      type="button"
                      onClick={() => onLocateOnMap("global")}
                      className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:text-cyan-200 font-medium"
                    >
                      <MapPin className="w-3 h-3" />
                      Map Layer
                    </button>
                  </div>
                  {(telemetryPulse?.hazards?.length ?? 0) === 0 ? (
                    <div className="text-[11px] text-slate-500 py-3">No recent seismic or hazard events loaded.</div>
                  ) : (
                    <div className="space-y-1.5 max-h-60 overflow-y-auto pr-1">
                      {(telemetryPulse?.hazards ?? []).slice(0, 10).map((h) => (
                        <a
                          key={h.id}
                          href={h.url}
                          target="_blank"
                          rel="noreferrer"
                          className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/80 bg-slate-900/60 hover:border-orange-500/40 px-3 py-2 transition"
                        >
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="font-medium text-slate-100 truncate">{h.title}</span>
                              {h.fab_zone_risk && (
                                <span className="px-1.5 py-0.2 rounded bg-rose-500/20 border border-rose-500/45 text-[9.5px] font-bold text-rose-200">
                                  FAB ZONE
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              {h.category} · {THEATER_LABELS[h.theater] || h.theater}
                            </div>
                          </div>
                          <span className="text-[10px] text-slate-500 shrink-0">
                            {formatRelativeTime(h.occurred_at)}
                          </span>
                        </a>
                      ))}
                    </div>
                  )}
                </div>

                {/* 4. NOAA Space Weather & Live Mil Air Quick Card */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-3.5 space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                      <Zap className="w-4 h-4 text-sky-400" />
                      NOAA Space Weather &amp; Live Mil Air (ADS-B)
                    </span>
                    <button
                      type="button"
                      onClick={() => onLocateOnMap("global")}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/35 text-[11px] text-sky-200 font-medium"
                    >
                      <Plane className="w-3 h-3" />
                      Open Map Mil Air
                    </button>
                  </div>

                  <div className="grid grid-cols-3 gap-2">
                    <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
                      <div className="text-[10px] uppercase text-slate-500">Current Kp</div>
                      <div className="text-sm font-bold text-slate-100 tabular-nums mt-0.5">
                        {telemetryPulse?.space_weather?.kp_index ?? "—"}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
                      <div className="text-[10px] uppercase text-slate-500">24h Peak Storm</div>
                      <div className="text-sm font-bold text-cyan-300 mt-0.5">
                        {telemetryPulse?.space_weather?.storm_label ?? "—"}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
                      <div className="text-[10px] uppercase text-slate-500">Cached Mil Air</div>
                      <div className="text-sm font-bold text-slate-100 tabular-nums mt-0.5">
                        {telemetryPulse?.mil_air_total != null ? `${telemetryPulse.mil_air_total} ac` : "On-demand"}
                      </div>
                    </div>
                  </div>

                  {(telemetryPulse?.space_weather?.alerts?.length ?? 0) > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                        Latest SWPC Bulletins
                      </div>
                      {(telemetryPulse?.space_weather?.alerts ?? []).slice(0, 3).map((al, idx) => (
                        <div
                          key={`${al.product_id}-${idx}`}
                          className="rounded-lg border border-slate-800 bg-slate-900/50 px-2.5 py-1.5 text-[11px] text-slate-300"
                        >
                          <div className="font-semibold text-slate-100">{al.headline}</div>
                          <div className="text-[10px] text-slate-400 line-clamp-1">{al.summary}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
