import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileText,
  Flame,
  FolderOpen,
  Globe,
  MapPin,
  Plane,
  Plus,
  Radar,
  Radio,
  RefreshCw,
  Settings,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  WifiOff,
  Zap,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import {
  THEATER_LABELS,
  alertBadgeStyle,
  crossCheckVerdictStyle,
  formatRelativeTime,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { BriefcaseSettingsTab } from "../components/BriefcaseSettingsTab";
import { ConvergenceAlertsStrip } from "../components/ConvergenceAlertsStrip";
import { GlobalBriefCard } from "../components/GlobalBriefCard";
import { MarketImpactStrip } from "../components/MarketImpactStrip";
import { PredictionMarketsPanel } from "../components/PredictionMarketsPanel";
import { ThreatCrossCheckPanel } from "../components/ThreatCrossCheckPanel";
import { DossiersPage } from "./DossiersPage";
import type {
  ConvergenceResponse,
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

export type DeskSectionTab = "brief" | "threats" | "dossiers" | "telemetry" | "settings";

interface Props {
  initialTab?: DeskSectionTab;
  onLocateOnMap: (theaterId: string) => void;
  onOpenSitRep: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
}

export const FlashpointsPage: React.FC<Props> = ({
  initialTab = "brief",
  onLocateOnMap,
  onOpenSitRep,
  onNavigateHash,
  refresh,
}) => {
  const [radar, setRadar] = useState<FlashpointsResponse | null>(null);
  const [globalCrossCheck, setGlobalCrossCheck] = useState<ThreatCrossCheckResponse | null>(null);
  const [theaterCrossMap, setTheaterCrossMap] = useState<Record<string, TheaterCrossCheckCompact>>({});
  const [ccLoading, setCcLoading] = useState(false);
  const [crossCheckOpen, setCrossCheckOpen] = useState(false);
  const [market, setMarket] = useState<MarketImpactResponse | null>(null);
  const [pmData, setPmData] = useState<PredictionMarketsResponse | null>(null);
  const [brief, setBrief] = useState<GlobalBriefResponse | null>(null);
  const [hasGeminiKey, setHasGeminiKey] = useState(false);
  const [briefLoading, setBriefLoading] = useState(false);
  const [briefUpdating, setBriefUpdating] = useState(false);
  const [briefError, setBriefError] = useState<string | null>(null);
  const [emerging, setEmerging] = useState<EmergingTheaterCandidate[]>([]);
  const [customBusy, setCustomBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [telemetryPulse, setTelemetryPulse] = useState<TelemetryPulseResponse | null>(null);
  const [convergence, setConvergence] = useState<ConvergenceResponse | null>(null);
  const [activeTab, setActiveTab] = useState<DeskSectionTab>(initialTab);
  const [expandedTheater, setExpandedTheater] = useState<string | null>(null);

  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);
  const marketsRef = useRef<HTMLDivElement | null>(null);
  const oddsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  const jumpToSection = (tab: DeskSectionTab, ref: React.RefObject<HTMLDivElement | null>) => {
    setActiveTab(tab);
    const nextHash = tab === "brief" ? "#/sitroom/desk" : `#/sitroom/desk?tab=${tab}`;
    if (onNavigateHash) {
      onNavigateHash(nextHash);
    }
    window.requestAnimationFrame(() => {
      ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };

  const loadData = useCallback(async () => {
    const myReqId = ++reqIdRef.current;
    const [fp, mk, pm, gb, tr, ccOv, tp, conv] = await Promise.all([
      sitroomApi.getFlashpoints(false),
      sitroomApi.getMarketImpact(false),
      sitroomApi.getPredictionMarkets("all", 14, false).catch(() => null),
      sitroomApi.getGlobalBrief().catch(() => ({ brief: null, has_gemini_key: false })),
      sitroomApi.getLocalTriage().catch(() => ({ triage: null })),
      sitroomApi.getThreatCrossCheckOverview(false).catch(() => null),
      sitroomApi.getTelemetryPulse("global", false).catch(() => null),
      sitroomApi.getConvergence("global").catch(() => null),
    ]);
    if (myReqId !== reqIdRef.current) return;
    setRadar(fp);
    setMarket(mk);
    setPmData(pm);
    setBrief(gb.brief ?? null);
    setHasGeminiKey(Boolean(gb.has_gemini_key));
    setEmerging(tr?.triage?.emerging_theaters ?? []);
    if (tp) setTelemetryPulse(tp);
    if (conv) setConvergence(conv);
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

  const trackedIds = new Set((radar?.alerts ?? []).map((a) => a.theater));
  const trackedNamesLower = new Set((radar?.alerts ?? []).map((a) => a.name.toLowerCase()));
  const untrackedEmerging = emerging.filter(
    (e) => !trackedIds.has(e.suggested_id) && !trackedNamesLower.has(e.name.toLowerCase())
  );

  const isBriefcaseStandalone = import.meta.env.VITE_BRIEFCASE_STANDALONE === "true";
  const exposedCount =
    !isBriefcaseStandalone && !market?.alpha_locked && (market?.portfolio_exposures?.length ?? 0) > 0
      ? market?.portfolio_exposures.length ?? 0
      : 0;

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
      <FolderTabShell
        sticky
        stickyTopClass="top-16"
        ariaLabel="Situation Desk sections"
        accent="rose"
        activeTab={activeTab}
        onTabChange={(id) => {
          const next = id as DeskSectionTab;
          setActiveTab(next);
          const nextHash = next === "brief" ? "#/sitroom/desk" : `#/sitroom/desk?tab=${next}`;
          if (onNavigateHash) {
            onNavigateHash(nextHash);
          }
        }}
        tabs={[
          {
            id: "brief",
            label: isBriefcaseStandalone ? "Brief & Markets" : "Brief & Book",
            badge:
              exposedCount > 0 ? (
                <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-[10px] font-semibold text-emerald-300 tabular-nums">
                  {exposedCount} exposed
                </span>
              ) : undefined,
          },
          {
            id: "threats",
            label: "Threats & Odds",
            badge: (
              <span className="inline-flex items-center gap-1">
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] tabular-nums text-slate-300">
                  {radar?.alerts.length ?? 0}
                </span>
                {untrackedEmerging.length > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-[10px] font-bold text-emerald-300">
                    +{untrackedEmerging.length} new
                  </span>
                )}
                {globalCrossCheck?.verdict_label && (
                  <span
                    className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-950/80 border border-slate-700/80 text-[10px] font-medium text-slate-200"
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        globalCrossCheck.verdict === "CONFIRMED_HIGH"
                          ? "bg-rose-400"
                          : globalCrossCheck.verdict === "SILENT_BUILDUP"
                          ? "bg-amber-400"
                          : globalCrossCheck.verdict === "MEDIA_NOISE"
                          ? "bg-cyan-400"
                          : globalCrossCheck.verdict === "ALIGNED"
                          ? "bg-emerald-400"
                          : "bg-slate-400"
                      }`}
                    />
                    {globalCrossCheck.verdict_label}
                  </span>
                )}
              </span>
            ),
          },
          {
            id: "dossiers",
            label: "Dossiers",
            icon: <FolderOpen className="w-3.5 h-3.5" />,
          },
          {
            id: "telemetry",
            label: "Physical & Filings",
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] tabular-nums text-slate-300">
                {telemetryAlertBadge}
              </span>
            ),
          },
          {
            id: "settings",
            label: "Settings",
            icon: <Settings className="w-3.5 h-3.5" />,
          },
        ]}
        rightSlot={
          fabAlerts.length > 0 || criticalOutages.length > 0 || swKpMax >= 6 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              {fabAlerts.length > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("telemetry")}
                  className="px-2 py-0.5 rounded-md bg-rose-500/20 border border-rose-500/45 text-[10px] font-bold text-rose-200 animate-pulse"
                >
                  Fab-Zone Quake ({fabAlerts.length})
                </button>
              )}
              {criticalOutages.length > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("telemetry")}
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-slate-900 hover:bg-slate-800 border border-slate-700/80 text-[10px] font-medium text-slate-300 transition"
                >
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                  IODA Blackouts: {criticalOutages.length}
                </button>
              )}
              {swKpMax >= 6 && (
                <button
                  type="button"
                  onClick={() => setActiveTab("telemetry")}
                  className="px-2 py-0.5 rounded-md bg-cyan-500/15 border border-cyan-500/40 text-[10px] font-semibold text-cyan-200"
                >
                  NOAA {telemetryPulse?.space_weather?.storm_scale}
                </button>
              )}
            </div>
          ) : undefined
        }
      />

      {activeTab === "brief" && (
        <div className="relative isolate z-0 space-y-4">
          {/* 4-Cell Command HUD */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 divide-y sm:divide-y-0 xl:divide-x divide-slate-800/80">
              <button
                type="button"
                onClick={() => setActiveTab("threats")}
                className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1 group"
              >
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                  <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                    <Globe className="w-3 h-3 text-cyan-400" />
                    Global Posture
                  </span>
                  <span className="text-slate-500 group-hover:text-cyan-400 transition">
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
                onClick={() => jumpToSection("threats", oddsRef)}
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
                onClick={() => jumpToSection("brief", marketsRef)}
                className="text-left px-3.5 py-2.5 hover:bg-slate-900/80 transition flex flex-col justify-between gap-1 group"
              >
                <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-slate-400">
                  <span className="inline-flex items-center gap-1 font-semibold text-slate-300">
                    <TrendingUp className="w-3 h-3 text-emerald-400" />
                    {isBriefcaseStandalone ? "Macro Proxies" : "Proxies & Book"}
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-cyan-300">
                    {isBriefcaseStandalone
                      ? "Commodities & ETFs"
                      : exposedCount > 0
                      ? `${exposedCount} exposed`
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

          <ConvergenceAlertsStrip
            alerts={convergence?.alerts ?? []}
            baselinesTracked={convergence?.baselines_tracked ?? 0}
            onLocateTheater={onLocateOnMap}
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
            standalone={isBriefcaseStandalone}
            onGenerate={handleGenerateBrief}
            onUpdate={handleUpdateBrief}
            onNavigateHash={onNavigateHash}
          />

          {/* Markets & Book */}
          <div ref={marketsRef} className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
            <MarketImpactStrip
              data={market}
              standalone={isBriefcaseStandalone}
              onSelectSymbol={
                !isBriefcaseStandalone && onNavigateHash
                  ? (sym) => onNavigateHash(`#/stock/${sym}`)
                  : undefined
              }
            />
          </div>
        </div>
      )}

      {activeTab === "threats" && (
        <div className="relative isolate z-0 space-y-4">
          {/* Compact Global Cross-Check Strip + Expandable Details */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                <ShieldCheck className="w-4 h-4 text-cyan-400 shrink-0" />
                <span className="font-semibold text-slate-100">Global Threat Cross-Check</span>
                {globalCrossCheck ? (
                  <>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${crossCheckVerdictStyle(
                        globalCrossCheck.verdict
                      )}`}
                    >
                      {globalCrossCheck.verdict_label}
                    </span>
                    <span className="text-[11px] text-slate-400 tabular-nums">
                      Calibrated <span className="text-slate-200 font-semibold">{globalCrossCheck.calibrated_score}/100</span>{" "}
                      vs Media <span className="text-slate-300">{globalCrossCheck.media_score}/100</span>
                    </span>
                  </>
                ) : (
                  <span className="text-[11px] text-slate-500">Triangulating physical vs media signal...</span>
                )}
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  disabled={ccLoading}
                  onClick={() => void handleRecheckOverview()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-200 font-medium disabled:opacity-50"
                >
                  <RefreshCw className={`w-3 h-3 ${ccLoading ? "animate-spin" : ""}`} />
                  Recheck
                </button>
                <button
                  type="button"
                  onClick={() => setCrossCheckOpen((v) => !v)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-cyan-300 font-medium"
                >
                  <span>{crossCheckOpen ? "Hide Details" : "Details"}</span>
                  <ChevronDown className={`w-3 h-3 transition-transform ${crossCheckOpen ? "rotate-180" : ""}`} />
                </button>
              </div>
            </div>

            {crossCheckOpen && (
              <div className="border-t border-slate-800 p-4">
                <ThreatCrossCheckPanel
                  data={globalCrossCheck}
                  loading={!globalCrossCheck && !radar}
                  rechecking={ccLoading}
                  onRecheck={() => void handleRecheckOverview()}
                />
              </div>
            )}
          </div>

          {/* Flashpoint Radar & Emerging Discovery */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-4">
            <div className="flex items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 font-semibold text-slate-100">
                <Radar className="w-4 h-4 text-rose-400" />
                <span>Flashpoint Escalation Ladder</span>
              </div>
              <span className="hidden sm:inline text-[11px] text-slate-500">
                Click any theater row for headlines &amp; market channels
              </span>
            </div>

            {notice && (
              <div className="px-3.5 py-2 rounded-lg bg-emerald-500/15 border border-emerald-500/40 text-xs text-emerald-200">
                {notice}
              </div>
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
                              className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-800 text-[10px] text-cyan-300"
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
                                <span className="px-1.5 py-0.5 rounded bg-cyan-500/15 border border-cyan-500/35 text-[9.5px] font-bold text-cyan-300 uppercase shrink-0">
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
          </div>

          {/* Prediction Market Odds */}
          <div ref={oddsRef} className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
            <PredictionMarketsPanel
              title="Prediction Market Odds (Polymarket & Kalshi)"
              subtitle="Live geopolitical, tariff, and macro probability pricing"
              markets={pmData?.markets ?? []}
              movers={pmData?.movers ?? []}
              showTheaterTag
              embedded
              degraded={pmData?.degraded}
            />
          </div>
        </div>
      )}

      {activeTab === "telemetry" && (
        <div className="relative isolate z-0 space-y-4">
          {/* Physical & Filings Telemetry Grid */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 text-xs">
              <div className="flex items-center gap-2 font-semibold text-slate-100">
                <Radio className="w-4 h-4 text-amber-400" />
                <span>Physical &amp; Filings</span>
                <span className="px-1.5 py-0.5 rounded bg-slate-950/80 border border-slate-800 text-[10px] tabular-nums text-slate-300">
                  {telemetryAlertBadge}
                </span>
              </div>
              <span className="hidden sm:inline text-[11px] text-slate-500">
                Federal Register · IODA Blackouts · USGS/EONET · NOAA SWPC
              </span>
            </div>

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
                            className={`px-1.5 py-0.5 rounded border font-semibold uppercase ${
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
                              className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold uppercase ${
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
                              <span className="px-1.5 py-0.5 rounded bg-rose-500/20 border border-rose-500/45 text-[9.5px] font-bold text-rose-200">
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
          </div>
        </div>
      )}

      {activeTab === "dossiers" && (
        <div className="relative isolate z-0">
          <DossiersPage onLocateOnMap={onLocateOnMap} />
        </div>
      )}

      {activeTab === "settings" && (
        <div className="relative isolate z-0">
          <BriefcaseSettingsTab
            refresh={refresh}
            onTheatersChanged={() => void loadData()}
          />
        </div>
      )}
    </div>
  );
};
