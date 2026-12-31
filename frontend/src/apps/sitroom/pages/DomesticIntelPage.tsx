import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  AlertTriangle as AlertIcon,
  CheckCircle2,
  ExternalLink,
  FileSearch,
  KeyRound,
  Loader2,
  MapPin,
  MessageSquareWarning,
  Plus,
  Radio,
  RefreshCw,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import {
  chatterVerdictStyle,
  directiveTierStyle,
  formatRelativeTime,
  alertBadgeStyle,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { TacticalMap } from "../components/TacticalMap";
import type {
  AcledConfigResponse,
  CivilDirectiveItem,
  ConflictEvent,
  DirectiveDossierResponse,
  DomesticEventItem,
  DomesticOverviewResponse,
  LocalAuthorityLink,
  LocalSafetyWatchResponse,
} from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  onLocateOnMap: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
}

type SectionTab = "ground_truth" | "directives" | "chatter" | "local_watch";
type EventFilter = "all" | "violent_intervention" | "peaceful" | "fema" | "infra";
type DirectiveFilter = "all" | "acute_order" | "elevated_advisory" | "standing_policy" | "primary_only" | "media_echo";

function tierLabel(tier: string): string {
  switch (tier) {
    case "acute_order":
      return "Acute Operational Order";
    case "elevated_advisory":
      return "Elevated Advisory";
    default:
      return "Standing Policy / 72h";
  }
}

function sourceTierLabel(st: string): string {
  if (st === "primary_agency") return "Primary Agency";
  if (st === "media_echo") return "Media Echo";
  return "Claim Check";
}

function categoryBadgeText(cat: string): string {
  switch (cat) {
    case "violent_unrest":
      return "Violent Unrest";
    case "protest_intervention":
      return "Protest w/ Intervention";
    case "peaceful_protest":
      return "Peaceful Protest";
    case "fema_declaration":
      return "OpenFEMA Declaration";
    case "cyber_infra":
      return "CISA ICS / Grid";
    default:
      return cat;
  }
}

export const DomesticIntelPage: React.FC<Props> = ({ onLocateOnMap, onNavigateHash, refresh }) => {
  const [section, setSection] = useState<SectionTab>("ground_truth");
  const [windowSpan, setWindowSpan] = useState<"7d" | "30d" | "90d">("90d");
  const [eventFilter, setEventFilter] = useState<EventFilter>("all");
  const [dirFilter, setDirFilter] = useState<DirectiveFilter>("all");
  const [overview, setOverview] = useState<DomesticOverviewResponse | null>(null);
  const [acledCfg, setAcledCfg] = useState<AcledConfigResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const [selectedEvent, setSelectedEvent] = useState<ConflictEvent | null>(null);

  // Directives claim check + 5-box dossier
  const [claimQuery, setClaimQuery] = useState("");
  const [dossier, setDossier] = useState<DirectiveDossierResponse | null>(null);
  const [dossierBusy, setDossierBusy] = useState(false);
  const [dossierErr, setDossierErr] = useState<string | null>(null);

  // Local & Campus Breaking Safety Watch
  const [localWatch, setLocalWatch] = useState<LocalSafetyWatchResponse | null>(null);
  const [localLoading, setLocalLoading] = useState(false);
  const [showWatchCfg, setShowWatchCfg] = useState(false);
  const [watchStateInput, setWatchStateInput] = useState("");
  const [watchLocsInput, setWatchLocsInput] = useState<string[]>([]);
  const [newWatchLoc, setNewWatchLoc] = useState("");
  const [watchLinksInput, setWatchLinksInput] = useState<LocalAuthorityLink[]>([]);
  const [newLinkTitle, setNewLinkTitle] = useState("");
  const [newLinkUrl, setNewLinkUrl] = useState("");
  const [watchSaveBusy, setWatchSaveBusy] = useState(false);
  const [watchMsg, setWatchMsg] = useState<string | null>(null);
  const [showGtBreakdown, setShowGtBreakdown] = useState(false);

  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);

  const syncWatchInputs = useCallback((lw: LocalSafetyWatchResponse) => {
    setWatchStateInput(lw.config.state_code || "");
    setWatchLocsInput(lw.config.locations || []);
    setWatchLinksInput(lw.config.authority_links || []);
  }, []);

  const loadData = useCallback(
    async (force = false) => {
      const myReq = ++reqIdRef.current;
      if (force) setRefreshing(true);
      else setLoading(true);
      setErrMsg(null);
      try {
        const [ov, ac, lw] = await Promise.all([
          sitroomApi.getDomesticOverview(windowSpan, force),
          sitroomApi.getAcledConfig().catch(() => null),
          sitroomApi.getLocalSafetyWatch(force).catch(() => null),
        ]);
        if (myReq !== reqIdRef.current) return;
        setOverview(ov);
        if (ac) setAcledCfg(ac);
        if (lw) {
          setLocalWatch(lw);
          syncWatchInputs(lw);
        }
      } catch (err) {
        if (myReq !== reqIdRef.current) return;
        setErrMsg(err instanceof Error ? err.message : "Failed to load US Domestic Ground Truth data");
      } finally {
        if (myReq === reqIdRef.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [windowSpan, syncWatchInputs]
  );

  // Follow-up silent reload if background stale-while-revalidate kicked off on the backend
  useEffect(() => {
    if (!overview?.stale_refreshing) return;
    const t = window.setTimeout(() => {
      sitroomApi
        .getDomesticOverview(windowSpan, false)
        .then((fresh) => {
          if (!fresh.stale_refreshing) setOverview(fresh);
        })
        .catch(() => {});
    }, 5500);
    return () => window.clearTimeout(t);
  }, [overview?.stale_refreshing, windowSpan]);

  const handleRefreshLocalWatch = async (force = true) => {
    setLocalLoading(true);
    setWatchMsg(null);
    try {
      const lw = await sitroomApi.getLocalSafetyWatch(force);
      setLocalWatch(lw);
      syncWatchInputs(lw);
    } catch (err) {
      setWatchMsg(err instanceof Error ? err.message : "Failed to refresh Local Safety Watch");
    } finally {
      setLocalLoading(false);
    }
  };

  const handleSaveWatchConfig = async (
    override?: { state_code?: string; locations?: string[]; authority_links?: LocalAuthorityLink[] }
  ) => {
    setWatchSaveBusy(true);
    setWatchMsg(null);
    try {
      const lw = await sitroomApi.saveLocalSafetyWatchConfig({
        state_code: (override?.state_code ?? watchStateInput).trim().toUpperCase(),
        locations: override?.locations ?? watchLocsInput,
        authority_links: override?.authority_links ?? watchLinksInput,
      });
      setLocalWatch(lw);
      syncWatchInputs(lw);
      setWatchMsg("Watch settings saved & refreshed.");
      setShowWatchCfg(false);
    } catch (err) {
      setWatchMsg(err instanceof Error ? err.message : "Failed to save Watch settings");
    } finally {
      setWatchSaveBusy(false);
    }
  };

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadData(false);
    }
  }, [refresh.revision, loadData]);

  const gt = overview?.ground_truth;
  const chatter = overview?.chatter;
  const directives = overview?.directives ?? [];

  const filteredDomEvents = useMemo<DomesticEventItem[]>(() => {
    const raw = gt?.events ?? [];
    if (eventFilter === "violent_intervention") {
      return raw.filter((e) => e.category === "violent_unrest" || e.category === "protest_intervention");
    }
    if (eventFilter === "peaceful") {
      return raw.filter((e) => e.category === "peaceful_protest");
    }
    if (eventFilter === "fema") {
      return raw.filter((e) => e.category === "fema_declaration");
    }
    if (eventFilter === "infra") {
      return raw.filter((e) => e.category === "cyber_infra");
    }
    return raw;
  }, [gt, eventFilter]);

  const mapEvents = useMemo<ConflictEvent[]>(
    () =>
      filteredDomEvents.map((e) => ({
        id: e.id,
        title: e.title,
        summary: e.summary,
        theater: "us_domestic",
        category: e.category,
        severity: e.severity,
        severity_score: e.severity_score,
        lat: e.lat,
        lng: e.lng,
        location_name: `${e.city}${e.state ? `, ${e.state}` : ""}`,
        source: e.source,
        source_type: e.category,
        url: e.url,
        published_at: e.published_at,
        mention_count: 1,
        related_links: [],
      })),
    [filteredDomEvents]
  );

  const selectedDomEvent = useMemo(
    () => (selectedEvent ? filteredDomEvents.find((e) => e.id === selectedEvent.id) ?? null : filteredDomEvents[0] ?? null),
    [selectedEvent, filteredDomEvents]
  );

  const filteredDirectives = useMemo<CivilDirectiveItem[]>(() => {
    if (dirFilter === "acute_order") return directives.filter((d) => d.tier === "acute_order");
    if (dirFilter === "elevated_advisory") return directives.filter((d) => d.tier === "elevated_advisory");
    if (dirFilter === "standing_policy") return directives.filter((d) => d.tier === "standing_policy");
    if (dirFilter === "primary_only") return directives.filter((d) => d.source_tier === "primary_agency");
    if (dirFilter === "media_echo") return directives.filter((d) => d.source_tier === "media_echo");
    return directives;
  }, [directives, dirFilter]);

  const handleAnalyzeClaim = async (payload: {
    directive_id?: string;
    title: string;
    url?: string;
    source_tier?: string;
    summary?: string;
    force?: boolean;
  }) => {
    const cleanTitle = payload.title.trim();
    if (!cleanTitle) return;
    setDossierBusy(true);
    setDossierErr(null);
    setSection("directives");
    try {
      const res = await sitroomApi.analyzeCivilDirective({ ...payload, title: cleanTitle });
      setDossier(res);
    } catch (err) {
      setDossierErr(err instanceof Error ? err.message : "Failed to analyze directive");
    } finally {
      setDossierBusy(false);
    }
  };

  const ntasStatus = gt?.ntas_status?.status || "quiet";
  const femaCount = gt?.fema_summary?.count_30d ?? 0;
  const icsCount = gt?.cisa_ics_summary?.count_14d ?? 0;
  const localAlertTotal = (localWatch?.nws_alerts.length ?? 0) + (localWatch?.breaking_items.length ?? 0);
  const localCritCount = localWatch?.active_critical_count ?? 0;

  return (
    <div className="space-y-4">
      <FolderTabShell
        sticky
        stickyTopClass="top-16"
        accent="rose"
        ariaLabel="Homeland views"
        activeTab={section}
        onTabChange={(id) => setSection(id as SectionTab)}
        topContent={
          <div className="p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                {chatter && (
                  <span
                    className={`px-2 py-0.5 rounded-md border text-[10px] font-bold ${chatterVerdictStyle(
                      chatter.verdict
                    )}`}
                  >
                    {chatter.verdict_label}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => onNavigateHash?.("#/sitroom/desk?tab=settings")}
                  title={
                    (acledCfg?.row_count ?? 0) > 0
                      ? `ACLED connected (${acledCfg?.row_count.toLocaleString()} historical rows) — manage in Situation Desk → Settings`
                      : "Manage ACLED Sync & CSV/XLSX Import in Situation Desk → Settings"
                  }
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-800 text-slate-400 hover:text-slate-200 text-xs font-medium transition"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  <span>ACLED</span>
                </button>
                <button
                  type="button"
                  onClick={() => onLocateOnMap("us_domestic")}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-xs font-medium"
                >
                  <MapPin className="w-3.5 h-3.5" />
                  Map
                </button>
                <button
                  type="button"
                  disabled={refreshing}
                  onClick={() => void loadData(true)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
                  <span>{refreshing ? "Refreshing..." : "Refresh Live"}</span>
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => setShowGtBreakdown((v) => !v)}
                title="Click to inspect Homeland Ground Truth score breakdown"
                className="rounded-lg bg-slate-900/75 hover:bg-slate-900 border border-slate-800 px-3 py-2 flex items-center justify-between gap-3 text-xs transition cursor-pointer text-left"
              >
                <span className="font-semibold text-emerald-300 inline-flex items-center gap-1.5 shrink-0">
                  <ShieldCheck className="w-3.5 h-3.5" /> Ground Truth
                  {gt?.alert_level && (
                    <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold ${alertBadgeStyle(gt.alert_level)}`}>
                      {gt.alert_level}
                    </span>
                  )}
                </span>
                <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      (gt?.ground_truth_index ?? 0) >= 58
                        ? "bg-rose-400"
                        : (gt?.ground_truth_index ?? 0) >= 38
                        ? "bg-amber-400"
                        : "bg-emerald-400"
                    }`}
                    style={{ width: `${Math.min(100, gt?.ground_truth_index ?? 0)}%` }}
                  />
                </div>
                <span className="font-bold tabular-nums text-slate-100 shrink-0">
                  {gt?.ground_truth_index ?? "—"}/100
                  {(gt?.score_breakdown ?? []).length > 0 && (
                    <span className="ml-1 text-[9.5px] text-cyan-400">{showGtBreakdown ? "▾" : "▸"}</span>
                  )}
                </span>
              </button>

              <div className="rounded-lg bg-slate-900/75 border border-slate-800 px-3 py-2 flex items-center justify-between gap-3 text-xs">
                <span className="font-semibold text-cyan-300 inline-flex items-center gap-1.5 shrink-0">
                  <MessageSquareWarning className="w-3.5 h-3.5" /> Quarantined Chatter
                </span>
                <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-cyan-400 transition-all"
                    style={{ width: `${Math.min(100, chatter?.chatter_index ?? 0)}%` }}
                  />
                </div>
                <span className="font-bold tabular-nums text-slate-100 shrink-0">{chatter?.chatter_index ?? "—"}/100</span>
              </div>
            </div>
            {showGtBreakdown && (gt?.score_breakdown ?? []).length > 0 && (
              <div className="pt-1 flex flex-wrap gap-1.5 text-[11px]">
                {(gt?.score_breakdown ?? []).map((comp) => (
                  <div
                    key={comp.label}
                    title={comp.detail || comp.label}
                    className={`inline-flex items-center gap-1.5 px-2 py-1 rounded border ${
                      comp.label === "Acute Floor"
                        ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                        : "bg-slate-950/70 border-slate-800 text-slate-300"
                    }`}
                  >
                    <span className="text-slate-400">{comp.label}</span>
                    <span className="font-bold tabular-nums text-slate-100">+{comp.points.toFixed(1)}</span>
                    {comp.detail && <span className="text-[10px] text-slate-500 hidden sm:inline">({comp.detail})</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
        }
        tabs={[
          { id: "ground_truth", label: "Ground Truth" },
          {
            id: "directives",
            label: "Civil Directives",
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {directives.length}
              </span>
            ),
          },
          {
            id: "chatter",
            label: "Chatter Boards",
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {chatter?.posts?.length ?? 0}
              </span>
            ),
          },
          {
            id: "local_watch",
            label: "Local & Campus",
            badge: (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {localAlertTotal}
              </span>
            ),
            dotColor: localCritCount > 0 ? "rose" : undefined,
            dotTitle: localCritCount > 0 ? `${localCritCount} critical local alert(s)` : undefined,
          },
        ]}
        rightSlot={
          <div className="flex items-center gap-1">
            {(["7d", "30d", "90d"] as const).map((w) => (
              <button
                key={w}
                type="button"
                onClick={() => setWindowSpan(w)}
                className={`px-2 py-0.5 rounded border text-[10.5px] font-semibold uppercase ${
                  windowSpan === w
                    ? "bg-slate-800 border-rose-500/50 text-rose-200"
                    : "bg-slate-900/60 border-slate-800 text-slate-400 hover:text-white"
                }`}
              >
                {w}
              </button>
            ))}
          </div>
        }
      />

      <div className="relative isolate z-0 space-y-4">
        {/* Federal Baseline Strip */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-[#0d1424] border border-slate-800 text-[11px]">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`px-2 py-0.5 rounded border font-semibold ${
                ntasStatus === "imminent"
                  ? "bg-rose-500/20 border-rose-500/50 text-rose-200"
                  : ntasStatus === "elevated"
                  ? "bg-amber-500/20 border-amber-500/50 text-amber-200"
                  : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
              }`}
            >
              DHS NTAS: {gt?.ntas_status?.level || "No Active Alert"}
            </span>
            <span className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-slate-200">
              OpenFEMA (30d): <b>{femaCount}</b> declarations ({gt?.fema_summary?.monthly_avg_90d ?? 0}/mo 90d avg)
            </span>
            <span className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-slate-200">
              CISA ICS (14d): <b>{icsCount}</b> advisories ({gt?.cisa_ics_summary?.grid_energy_14d ?? 0} energy/water)
            </span>
            {gt?.space_weather && (
              <span
                className={`px-2 py-0.5 rounded border ${
                  (gt.space_weather.kp_max_24h ?? 0) >= 5
                    ? "border-amber-500/40 bg-amber-500/15 text-amber-200"
                    : "border-slate-700 bg-slate-900 text-slate-300"
                }`}
              >
                NOAA Space: Kp <b>{gt.space_weather.kp_index ?? "—"}</b> ({gt.space_weather.storm_label})
              </span>
            )}
          </div>
          {overview?.updated_at && (
            <span className="text-[10.5px] text-slate-500 inline-flex items-center gap-1.5">
              {overview.stale_refreshing && (
                <span className="inline-flex items-center gap-1 text-cyan-300">
                  <Loader2 className="w-3 h-3 animate-spin" /> Syncing fresh feeds in background ·
                </span>
              )}
              <span>Updated {formatRelativeTime(overview.updated_at)}</span>
            </span>
          )}
        </div>

      {errMsg && (
        <div className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-200">
          <AlertIcon className="w-4 h-4 shrink-0" />
          <span>{errMsg}</span>
        </div>
      )}

      {/* SECTION 4: LOCAL & CAMPUS BREAKING SAFETY WATCH */}
      {section === "local_watch" && (
      <div
        className={`rounded-xl border p-4 space-y-3 ${
          (localWatch?.active_critical_count ?? 0) > 0
            ? "bg-rose-950/20 border-rose-500/45"
            : "bg-[#0d1424] border-slate-800"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Radio
              className={`w-4 h-4 shrink-0 ${
                (localWatch?.active_critical_count ?? 0) > 0 ? "text-rose-400 animate-pulse" : "text-amber-400"
              }`}
            />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-100">
              Local &amp; Campus Breaking Safety Watch
            </h3>
            {localWatch?.config.state_code && (
              <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10.5px] font-mono text-cyan-200">
                {localWatch.config.state_code}
              </span>
            )}
            {(localWatch?.active_critical_count ?? 0) > 0 && (
              <span className="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-500/50 text-[10.5px] font-bold text-rose-200">
                {localWatch!.active_critical_count} Critical Active
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setShowWatchCfg((v) => !v)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-slate-200"
            >
              <Settings className="w-3 h-3" />
              Watch Settings
            </button>
            <button
              type="button"
              disabled={localLoading}
              onClick={() => void handleRefreshLocalWatch(true)}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-[11px] font-semibold text-amber-200 disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${localLoading ? "animate-spin" : ""}`} />
              Check Now
            </button>
          </div>
        </div>

        {/* Official Authority Links Bar */}
        {localWatch && localWatch.authority_links.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            <span className="text-slate-400 mr-1">Official Portals:</span>
            {localWatch.authority_links.map((lk) => (
              <a
                key={lk.url}
                href={lk.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-cyan-500/35 bg-cyan-500/10 text-cyan-200 hover:bg-cyan-500/20 transition"
              >
                <span>{lk.title}</span>
                <ExternalLink className="w-2.5 h-2.5" />
              </a>
            ))}
          </div>
        )}

        {/* Watch Config Drawer */}
        {showWatchCfg && (
          <div className="rounded-xl border border-slate-700 bg-slate-950/90 p-3.5 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-slate-100">Configure Local &amp; Campus Alerts</span>
              <button
                type="button"
                disabled={watchSaveBusy}
                onClick={() => {
                  const nextLocs = Array.from(new Set([...watchLocsInput, "Indiana University", "Bloomington, IN"]));
                  setWatchStateInput("IN");
                  setWatchLocsInput(nextLocs);
                  void handleSaveWatchConfig({ state_code: "IN", locations: nextLocs });
                }}
                className="px-2.5 py-1 rounded-md border border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25 text-[11px] font-semibold"
              >
                + Quick Preset: Indiana University / Bloomington (IN)
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-[10.5px] uppercase tracking-wider text-slate-400 mb-1">
                  US State (NWS/IPAWS CAP)
                </label>
                <input
                  type="text"
                  maxLength={2}
                  value={watchStateInput}
                  onChange={(e) => setWatchStateInput(e.target.value.toUpperCase())}
                  placeholder="IN"
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-mono text-white uppercase"
                />
              </div>

              <div className="md:col-span-2">
                <label className="block text-[10.5px] uppercase tracking-wider text-slate-400 mb-1">
                  Watched Cities / Campuses (24h Safety Wire)
                </label>
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={newWatchLoc}
                    onChange={(e) => setNewWatchLoc(e.target.value)}
                    placeholder="e.g. Indiana University, Bloomington IN, Columbus OH"
                    className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      const clean = newWatchLoc.trim();
                      if (clean && !watchLocsInput.includes(clean)) {
                        setWatchLocsInput([...watchLocsInput, clean]);
                      }
                      setNewWatchLoc("");
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-200 hover:bg-slate-700"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add
                  </button>
                </div>
                {watchLocsInput.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mt-2">
                    {watchLocsInput.map((loc) => (
                      <span
                        key={loc}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] text-slate-200"
                      >
                        {loc}
                        <button
                          type="button"
                          onClick={() => setWatchLocsInput(watchLocsInput.filter((l) => l !== loc))}
                          className="text-slate-400 hover:text-rose-300"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="block text-[10.5px] uppercase tracking-wider text-slate-400">
                Custom Official Portals (optional)
              </label>
              <div className="flex flex-wrap gap-1.5">
                <input
                  type="text"
                  value={newLinkTitle}
                  onChange={(e) => setNewLinkTitle(e.target.value)}
                  placeholder="Label (e.g. County Sheriff / Emergency IU)"
                  className="flex-1 min-w-[160px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                />
                <input
                  type="url"
                  value={newLinkUrl}
                  onChange={(e) => setNewLinkUrl(e.target.value)}
                  placeholder="https://emergency.iu.edu"
                  className="flex-1 min-w-[200px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => {
                    const t = newLinkTitle.trim();
                    const u = newLinkUrl.trim();
                    if (t && u) {
                      setWatchLinksInput([...watchLinksInput, { title: t, url: u }]);
                      setNewLinkTitle("");
                      setNewLinkUrl("");
                    }
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-200 hover:bg-slate-700"
                >
                  Add Link
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <span className="text-[11px] text-cyan-300">{watchMsg || ""}</span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setShowWatchCfg(false)}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 text-slate-300 hover:text-white"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={watchSaveBusy}
                  onClick={() => void handleSaveWatchConfig()}
                  className="px-3.5 py-1.5 rounded-lg bg-emerald-500 text-slate-950 font-bold hover:bg-emerald-400 disabled:opacity-50"
                >
                  {watchSaveBusy ? "Saving..." : "Save & Scan"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Active Alerts + 24h Breaking Items */}
        {!localWatch ? (
          <div className="text-xs text-slate-400">Checking NWS/IPAWS &amp; local emergency wire...</div>
        ) : localWatch.config.locations.length === 0 && !localWatch.config.state_code ? (
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
            <span>No state or local campuses watched yet — click Watch Settings to monitor your area or IU.</span>
            <button
              type="button"
              onClick={() => setShowWatchCfg(true)}
              className="text-amber-300 font-semibold hover:underline"
            >
              Configure Area →
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
            {/* Left: NWS / IPAWS Civil & Weather Alerts */}
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-2">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                <span>NWS / IPAWS Civil &amp; Severe Alerts ({localWatch.config.state_code || "—"})</span>
                <span>{localWatch.nws_alerts.length} active</span>
              </div>
              {localWatch.nws_alerts.length === 0 ? (
                <div className="text-[11.5px] text-slate-400">
                  No active NWS or IPAWS alerts for {localWatch.config.state_code || "selected state"}.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                  {localWatch.nws_alerts.map((al) => (
                    <a
                      key={al.id}
                      href={al.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={`block rounded-lg border p-2 transition ${
                        al.category === "civil_emergency"
                          ? "border-rose-500/50 bg-rose-950/30 hover:border-rose-400"
                          : "border-slate-800 bg-slate-900/70 hover:border-slate-600"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`font-bold ${
                            al.category === "civil_emergency" ? "text-rose-200" : "text-amber-200"
                          }`}
                        >
                          {al.event}
                        </span>
                        <span className="text-[10px] uppercase font-mono text-slate-400">{al.severity}</span>
                      </div>
                      <div className="text-[11px] text-slate-300 line-clamp-2 mt-0.5">{al.headline}</div>
                      <div className="text-[10px] text-slate-500 mt-0.5 truncate">{al.area_desc}</div>
                    </a>
                  ))}
                </div>
              )}
            </div>

            {/* Right: 24h Local Breaking Life-Safety Wire */}
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-2">
              <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                <span>24h Local Life-Safety Wire ({localWatch.config.locations.join(", ") || "—"})</span>
                <span>{localWatch.breaking_items.length} alerts</span>
              </div>
              {localWatch.breaking_items.length === 0 ? (
                <div className="text-[11.5px] text-slate-400">
                  No verified 24h life-safety alerts (active shooter, shelter-in-place, lockdown, hazmat) matching{" "}
                  {localWatch.config.locations.join(", ") || "watched locations"}.
                </div>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                  {localWatch.breaking_items.map((item) => (
                    <a
                      key={item.id}
                      href={item.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className={`block rounded-lg border p-2 transition ${
                        item.severity === "critical"
                          ? "border-rose-500/50 bg-rose-950/30 hover:border-rose-400"
                          : "border-slate-800 bg-slate-900/70 hover:border-slate-600"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-[10px] uppercase font-mono">
                        <span className="text-amber-300 truncate">{item.matched_location}</span>
                        <span
                          className={
                            item.severity === "critical"
                              ? "text-rose-300 font-bold"
                              : "text-orange-300 font-semibold"
                          }
                        >
                          {item.severity}
                        </span>
                      </div>
                      <div className="font-semibold text-slate-100 mt-0.5 line-clamp-2">{item.title}</div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        {item.source} · {formatRelativeTime(item.published_at)}
                      </div>
                    </a>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      )}

      {/* SECTION 1: US UNREST & GROUND TRUTH */}
      {section === "ground_truth" && gt && (
        <div className="space-y-4">
          {/* Homeland Infrastructure & Wire Synthesis Spotlight */}
          {(gt.wire_syntheses ?? []).length > 0 && (
            <div className="rounded-xl border border-amber-500/35 bg-amber-950/15 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs font-bold uppercase tracking-wider text-amber-200">
                  <ShieldAlert className="w-4 h-4 text-amber-400" />
                  <span>Homeland Infrastructure &amp; Wire Alerts</span>
                  {(gt.infra_emergency_count ?? 0) > 0 && (
                    <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/45 text-[10px] text-amber-200">
                      {gt.infra_emergency_count} Infra Emergency
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onNavigateHash?.("#/sitroom/news?theater=us_domestic")}
                  className="text-[11px] text-cyan-300 hover:underline cursor-pointer"
                >
                  Intel Wire (US Domestic) →
                </button>
              </div>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5">
                {(gt.wire_syntheses ?? []).map((ws) => (
                  <div
                    key={ws.cluster_key}
                    className={`rounded-lg border p-3 space-y-1.5 text-xs ${
                      ws.local_state_match
                        ? "bg-rose-950/25 border-rose-500/50 ring-1 ring-rose-500/25"
                        : ws.infra_emergency
                        ? "bg-amber-950/25 border-amber-500/40"
                        : "bg-slate-950/60 border-slate-800"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {ws.local_state_match && (
                          <span className="px-1.5 py-0.5 rounded bg-rose-500/25 border border-rose-500/55 text-[9.5px] font-bold text-rose-100 uppercase">
                            State Match{localWatch?.config.state_code ? `: ${localWatch.config.state_code}` : ""}
                          </span>
                        )}
                        {ws.infra_emergency && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/45 text-[9.5px] font-bold text-amber-200 uppercase">
                            Infrastructure Emergency
                          </span>
                        )}
                        <span className={`px-1.5 py-0.5 rounded border text-[9.5px] font-bold uppercase ${severityBadgeStyle(ws.severity || "elevated")}`}>
                          {ws.severity || "elevated"}
                        </span>
                        {(ws.affected_states ?? []).map((st) => (
                          <span
                            key={st}
                            className={`px-1 py-0.5 rounded border text-[9.5px] font-bold ${
                              localWatch?.config.state_code === st
                                ? "bg-rose-500/25 border-rose-400 text-rose-100"
                                : "bg-slate-900 border-slate-700 text-slate-300"
                            }`}
                          >
                            {st}
                          </span>
                        ))}
                      </div>
                      <span className="text-[10px] font-mono text-slate-400">
                        {ws.corroboration_grade} · {ws.source_count} src
                      </span>
                    </div>
                    <div className="font-semibold text-slate-100 flex items-start justify-between gap-2">
                      <span>{ws.headline}</span>
                      {ws.lead_url && (
                        <a
                          href={ws.lead_url}
                          target="_blank"
                          rel="noreferrer"
                          className="shrink-0 text-cyan-400 hover:text-cyan-300"
                          title="Open lead source"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      )}
                    </div>
                    <p className="text-[11.5px] text-slate-300 leading-relaxed">{ws.what_happened}</p>
                    {ws.confirmed_points.length > 0 && (
                      <ul className="list-disc pl-4 text-[11px] text-slate-400 space-y-0.5">
                        {ws.confirmed_points.slice(0, 3).map((pt, i) => (
                          <li key={i}>{pt}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 4 KPI Cards */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
              <div className="text-[11px] text-slate-400">7D Verified Events vs 90D Weekly Avg</div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="text-2xl font-bold tabular-nums text-white">{gt.events_7d}</span>
                <span className="text-xs text-slate-400">vs {gt.baseline_weekly_avg_90d}/wk</span>
                <span
                  className={`text-xs font-bold ${
                    gt.vs_baseline_pct >= 25
                      ? "text-rose-400"
                      : gt.vs_baseline_pct >= 0
                      ? "text-amber-300"
                      : "text-emerald-400"
                  }`}
                >
                  ({gt.vs_baseline_pct >= 0 ? "+" : ""}
                  {gt.vs_baseline_pct.toFixed(1)}%)
                </span>
              </div>
              <div className="text-[11px] text-slate-500 mt-1">{gt.events_30d} events logged last 30d</div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-1.5">
              <div className="text-[11px] text-slate-400">Peaceful vs Violent Split</div>
              <div className="text-2xl font-bold tabular-nums text-emerald-300">{gt.peaceful_pct.toFixed(1)}% Peaceful</div>
              <div className="h-2 rounded-full bg-slate-800 overflow-hidden flex">
                <div className="bg-emerald-400 h-full" style={{ width: `${gt.peaceful_pct}%` }} />
                <div
                  className="bg-amber-400 h-full"
                  style={{
                    width: `${
                      (gt.intervention_count / Math.max(1, gt.peaceful_count + gt.intervention_count + gt.violent_count)) *
                      100
                    }%`,
                  }}
                />
                <div
                  className="bg-rose-500 h-full"
                  style={{
                    width: `${
                      (gt.violent_count / Math.max(1, gt.peaceful_count + gt.intervention_count + gt.violent_count)) *
                      100
                    }%`,
                  }}
                />
              </div>
              <div className="text-[10.5px] text-slate-400">
                {gt.peaceful_count} peaceful · {gt.intervention_count} intervention · {gt.violent_count} violent
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
              <div className="text-[11px] text-slate-400">OpenFEMA Federal Declarations</div>
              <div className="text-2xl font-bold tabular-nums text-slate-100 mt-1">{gt.fema_summary.count_30d ?? 0}</div>
              <div className="text-[11px] text-slate-500 mt-1">
                90d total: {gt.fema_summary.count_90d ?? 0} ({gt.fema_summary.monthly_avg_90d ?? 0}/mo avg)
              </div>
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4">
              <div className="text-[11px] text-slate-400">Attributed Actors &amp; Sources</div>
              <div className="text-2xl font-bold tabular-nums text-cyan-300 mt-1">{gt.top_actors.length}</div>
              <div className="text-[11px] text-slate-500 mt-1">
                ACLED: {gt.acled_configured ? "Connected" : "Keyless CCC + GDELT + FEMA"}
              </div>
            </div>
          </div>

          {/* US Map + Detail Drawer */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-8 bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                  U.S. Incident &amp; Declaration Map ({mapEvents.length} shown)
                </span>
                <div className="flex flex-wrap items-center gap-1">
                  {(
                    [
                      ["all", "All"],
                      ["violent_intervention", "Violent / Intervention"],
                      ["peaceful", "Peaceful"],
                      ["fema", "OpenFEMA"],
                      ["infra", "CISA ICS"],
                    ] as const
                  ).map(([fk, fl]) => (
                    <button
                      key={fk}
                      type="button"
                      onClick={() => setEventFilter(fk)}
                      className={`px-2 py-0.5 rounded border text-[10.5px] font-semibold ${
                        eventFilter === fk
                          ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                          : "bg-slate-900 border-slate-800 text-slate-400 hover:text-white"
                      }`}
                    >
                      {fl}
                    </button>
                  ))}
                </div>
              </div>

              <div className="rounded-lg overflow-hidden">
                <TacticalMap
                  centerLat={39.5}
                  centerLng={-98.35}
                  zoom={4}
                  heightClass="h-[360px]"
                  events={mapEvents}
                  sites={[]}
                  overlays={[]}
                  showIncidents={true}
                  showSites={false}
                  showOverlays={false}
                  selectedId={selectedDomEvent?.id ?? null}
                  onSelectEvent={setSelectedEvent}
                  onSelectSite={() => {}}
                />
              </div>
            </div>

            <div className="lg:col-span-4 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">Selected Ground Record</div>
              {selectedDomEvent ? (
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadgeStyle(selectedDomEvent.severity)}`}>
                      {selectedDomEvent.severity}
                    </span>
                    <span className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[10px] text-cyan-200">
                      {categoryBadgeText(selectedDomEvent.category)}
                    </span>
                  </div>
                  <div className="text-sm font-bold text-white leading-snug">{selectedDomEvent.title}</div>
                  <div className="text-xs text-slate-400 leading-relaxed">{selectedDomEvent.summary}</div>
                  <div className="text-[11px] text-slate-400 space-y-1 pt-1 border-t border-slate-800">
                    <div>
                      <b>Location:</b> {selectedDomEvent.city}
                      {selectedDomEvent.state ? `, ${selectedDomEvent.state}` : ""}
                    </div>
                    <div>
                      <b>Dataset:</b> {selectedDomEvent.source} · {formatRelativeTime(selectedDomEvent.published_at)}
                    </div>
                    {selectedDomEvent.actors.length > 0 && (
                      <div>
                        <b>Attributed Actors:</b> {selectedDomEvent.actors.join(", ")}
                      </div>
                    )}
                  </div>
                  {selectedDomEvent.url && (
                    <a
                      href={selectedDomEvent.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:underline"
                    >
                      Open Source Record <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>
              ) : (
                <div className="text-xs text-slate-500">No events match this filter yet.</div>
              )}
            </div>
          </div>

          {/* 90-Day Baseline vs Quarantined Chatter Chart */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <Activity className="w-4 h-4 text-cyan-400" />
                <span>{windowSpan.toUpperCase()} Verified Domestic Baseline vs. Quarantined Chatter</span>
              </div>
              <span className="text-[11px] text-slate-400">
                90d Daily Baseline Avg: {gt.daily_series[0]?.baseline_avg ?? 0}/day
              </span>
            </div>
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={gt.daily_series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="date" tick={{ fill: "#94a3b8", fontSize: 10 }} minTickGap={24} />
                  <YAxis tick={{ fill: "#94a3b8", fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{ backgroundColor: "#0f172a", borderColor: "#334155", fontSize: "12px" }}
                  />
                  <Bar dataKey="verified_events" name="Verified / Media Events" fill="#22d3ee" radius={[2, 2, 0, 0]} />
                  <Bar dataKey="violent_events" name="Violent / Intervention" fill="#f43f5e" radius={[2, 2, 0, 0]} />
                  <Line
                    type="monotone"
                    dataKey="baseline_avg"
                    name="90d Baseline Avg"
                    stroke="#10b981"
                    strokeDasharray="4 4"
                    dot={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="chatter_volume"
                    name="Quarantined Chatter Posts"
                    stroke="#f59e0b"
                    dot={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Where Issues Occur + Who Is Behind It */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <MapPin className="w-4 h-4 text-cyan-400" />
                <span>Where Issues Are Occurring (Top U.S. Cities)</span>
              </div>
              {gt.top_cities.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10.5px] uppercase text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-1.5 pr-2">City / State</th>
                        <th className="py-1.5 px-2 text-right">Total</th>
                        <th className="py-1.5 px-2 text-right">Peaceful</th>
                        <th className="py-1.5 px-2 text-right">Interv.</th>
                        <th className="py-1.5 pl-2 text-right">Violent</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {gt.top_cities.map((c) => (
                        <tr key={`${c.city}-${c.state}`} className="hover:bg-slate-900/60">
                          <td className="py-1.5 pr-2 font-medium text-slate-200">
                            {c.city}
                            {c.state ? `, ${c.state}` : ""}
                          </td>
                          <td className="py-1.5 px-2 text-right font-bold tabular-nums text-white">{c.total}</td>
                          <td className="py-1.5 px-2 text-right tabular-nums text-emerald-300">{c.peaceful}</td>
                          <td className="py-1.5 px-2 text-right tabular-nums text-amber-300">{c.intervention}</td>
                          <td className="py-1.5 pl-2 text-right tabular-nums text-rose-400">{c.violent}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="text-xs text-slate-500">No city-level incidents recorded in this window.</div>
              )}
            </div>

            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
                <Users className="w-4 h-4 text-amber-400" />
                <span>Who Is Attributed in Verified Datasets</span>
              </div>
              {gt.top_actors.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead className="text-[10.5px] uppercase text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="py-1.5 pr-2">Actor / Organization</th>
                        <th className="py-1.5 px-2 text-right">Events</th>
                        <th className="py-1.5 px-2 text-right">Violent / Interv.</th>
                        <th className="py-1.5 pl-2">Sources</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {gt.top_actors.map((a) => (
                        <tr key={a.actor} className="hover:bg-slate-900/60">
                          <td className="py-1.5 pr-2 font-medium text-slate-200">{a.actor}</td>
                          <td className="py-1.5 px-2 text-right font-bold tabular-nums text-white">{a.count}</td>
                          <td className="py-1.5 px-2 text-right tabular-nums text-rose-300">{a.violent_count}</td>
                          <td className="py-1.5 pl-2 text-[11px] text-slate-400">{a.sources.join(", ")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="text-xs text-slate-500">
                  No specific named organizations parsed from current events yet — add a free ACLED key for deep actor attribution.
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* SECTION 2: CIVIL DIRECTIVES & 3-DAY PREPAREDNESS DOSSIER */}
      {section === "directives" && (
        <div className="space-y-4">
          {/* Investigate Claim / Headline Bar */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-bold text-white">
                <FileSearch className="w-4 h-4 text-cyan-400" />
                <span>Investigate Any Directive, Rumor, or Supply Warning (5-Box Provenance Dossier)</span>
              </div>
              <button
                type="button"
                onClick={() => {
                  const preset = "Why are governments recommending a 3-day supply of food and water?";
                  setClaimQuery(preset);
                  void handleAnalyzeClaim({ title: preset, source_tier: "user_query" });
                }}
                className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/20"
              >
                Preset: Why 3-day food &amp; water supply?
              </button>
            </div>

            <div className="flex flex-wrap gap-2">
              <input
                type="text"
                value={claimQuery}
                onChange={(e) => setClaimQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    void handleAnalyzeClaim({ title: claimQuery, source_tier: "user_query" });
                  }
                }}
                placeholder='Paste a government directive or headline (e.g. "EU urges 72-hour survival kits")...'
                className="flex-1 min-w-[260px] rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2 text-xs text-white placeholder-slate-500"
              />
              <button
                type="button"
                disabled={dossierBusy || !claimQuery.trim()}
                onClick={() => void handleAnalyzeClaim({ title: claimQuery, source_tier: "user_query" })}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
              >
                {dossierBusy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FileSearch className="w-3.5 h-3.5" />}
                Run 5-Box Dossier
              </button>
            </div>
            {dossierErr && <div className="text-xs text-rose-300">{dossierErr}</div>}
          </div>

          {/* Active 5-Box Dossier Result */}
          {dossier && (
            <div className="bg-[#0d1424] border border-cyan-500/40 rounded-xl p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`px-2 py-0.5 rounded border text-[10.5px] font-bold ${directiveTierStyle(dossier.tier)}`}>
                      {tierLabel(dossier.tier)}
                    </span>
                    <span className="px-2 py-0.5 rounded border border-slate-700 bg-slate-900 text-[10.5px] text-slate-300">
                      {sourceTierLabel(dossier.source_tier)}
                    </span>
                    <span className="text-[10.5px] text-slate-500">Model: {dossier.model}</span>
                  </div>
                  <h3 className="text-sm font-bold text-white">{dossier.title}</h3>
                </div>
                <button
                  type="button"
                  onClick={() => setDossier(null)}
                  className="text-slate-400 hover:text-white"
                  title="Close dossier"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {[
                  ["1. Origin & Provenance", dossier.origin_and_provenance],
                  ["2. Why Say This Now?", dossier.why_now],
                  ["3. Threat Vector & Actors", dossier.threat_vector_and_actors],
                  ["4. Severity vs. Live Baseline", dossier.severity_vs_baseline],
                  ["5. What to Expect & Action", dossier.what_to_expect],
                ].map(([heading, body]) => (
                  <div key={heading} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 space-y-1">
                    <div className="text-[11px] font-bold uppercase tracking-wider text-cyan-300">{heading}</div>
                    <p className="text-xs text-slate-300 leading-relaxed">{body}</p>
                  </div>
                ))}
              </div>

              {dossier.primary_links.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800 text-[11px]">
                  <span className="text-slate-400 font-semibold mr-1">Primary Agency References:</span>
                  {dossier.primary_links.map((lk) => (
                    <a
                      key={`${lk.agency}-${lk.url}`}
                      href={lk.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 text-cyan-200 hover:border-cyan-500"
                    >
                      <span>{lk.agency || lk.title}</span>
                      <ExternalLink className="w-2.5 h-2.5" />
                    </a>
                  ))}
                </div>
              )}
              {dossier.confidence_note && (
                <div className="text-[11px] text-slate-500">{dossier.confidence_note}</div>
              )}
            </div>
          )}

          {/* Directive Filter Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                ["all", "All Items"],
                ["acute_order", "Acute Orders"],
                ["elevated_advisory", "Elevated Advisories"],
                ["standing_policy", "Standing Policy / 72h"],
                ["primary_only", "Primary Agencies Only"],
                ["media_echo", "Media Echoes"],
              ] as const
            ).map(([df, label]) => (
              <button
                key={df}
                type="button"
                onClick={() => setDirFilter(df)}
                className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold ${
                  dirFilter === df
                    ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                    : "bg-[#0d1424] border-slate-800 text-slate-400 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Directives List */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {filteredDirectives.map((d) => (
              <div key={d.id} className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2 flex flex-col justify-between">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className={`px-2 py-0.5 rounded border text-[10px] font-bold ${directiveTierStyle(d.tier)}`}>
                      {tierLabel(d.tier)}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${
                        d.source_tier === "primary_agency"
                          ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          : "bg-slate-900 border-slate-700 text-slate-300"
                      }`}
                    >
                      {d.agency_or_source} ({sourceTierLabel(d.source_tier)})
                    </span>
                    {d.is_recycled_guidance && (
                      <span className="px-2 py-0.5 rounded border border-amber-500/45 bg-amber-500/15 text-[10px] font-bold text-amber-200">
                        Recycled Standing Guidance
                      </span>
                    )}
                  </div>
                  <div className="text-xs font-bold text-slate-100 leading-snug">{d.title}</div>
                  <p className="text-[11px] text-slate-400 line-clamp-2">{d.summary}</p>
                  <div className="text-[11px] text-cyan-300/90">{d.provenance_note}</div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/70 text-[11px]">
                  <span className="text-slate-500">
                    Vector: {d.threat_vector.replace("_", " ")} · {formatRelativeTime(d.published_at)}
                  </span>
                  <div className="flex items-center gap-2">
                    {d.url && (
                      <a
                        href={d.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-slate-300 hover:text-cyan-300"
                      >
                        Source <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        void handleAnalyzeClaim({
                          directive_id: d.id,
                          title: d.title,
                          url: d.url,
                          source_tier: d.source_tier,
                          summary: d.summary,
                        })
                      }
                      className="rounded-md bg-cyan-500/15 border border-cyan-500/40 px-2.5 py-1 font-semibold text-cyan-200 hover:bg-cyan-500/25"
                    >
                      5-Box Dossier
                    </button>
                  </div>
                </div>
              </div>
            ))}
            {filteredDirectives.length === 0 && (
              <div className="col-span-full rounded-xl border border-slate-800 bg-[#0d1424] p-6 text-center text-xs text-slate-500">
                No directives matched this filter.
              </div>
            )}
          </div>
        </div>
      )}

      {/* SECTION 3: CHATTER VS REALITY BOARDS */}
      {section === "chatter" && chatter && (
        <div className="space-y-4">
          {/* Topic Corroboration Matrix */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-300">
              <ShieldAlert className="w-4 h-4 text-amber-400" />
              <span>Chatter Topic Corroboration Matrix (Quarantined)</span>
            </div>
            {chatter.top_chatter_topics.length > 0 ? (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {chatter.top_chatter_topics.map((t) => (
                  <div key={t.topic} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-slate-100">{t.topic}</span>
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded border text-[10px] font-bold ${
                          t.corroborated
                            ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-300"
                            : "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                        }`}
                      >
                        {t.corroborated ? <CheckCircle2 className="w-3 h-3" /> : <AlertTriangle className="w-3 h-3" />}
                        {t.corroborated ? "Corroborated" : "Unconfirmed Chatter"} ({t.post_count})
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400">{t.corroboration_note}</div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-xs text-slate-500">No clustered public chatter topics detected right now.</div>
            )}
          </div>

          {/* Polymarket Skin-in-the-Game Filter */}
          {chatter.polymarket_markets.length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                U.S. Domestic Prediction Odds (Skin-in-the-Game Filter)
              </div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                {chatter.polymarket_markets.map((m) => (
                  <a
                    key={m.id}
                    href={m.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 hover:border-cyan-500/50 transition space-y-1"
                  >
                    <div className="text-xs font-semibold text-slate-200 line-clamp-2">{m.title}</div>
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-bold text-violet-300">YES {m.yes_prob.toFixed(1)}%</span>
                      <span className="text-slate-500">${Math.round(m.volume_24h).toLocaleString()} 24h</span>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}

          {/* Raw Public Chatter Stream */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Public Chatter Stream (Lemmy + Mastodon + Hacker News — Read-Only Verification)
              </span>
              <span className="text-[11px] text-slate-500">{chatter.posts.length} posts</span>
            </div>
            <div className="space-y-2">
              {chatter.posts.map((p) => (
                <a
                  key={p.id}
                  href={p.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block rounded-lg border border-slate-800 bg-slate-950/75 p-3 hover:border-cyan-500/40 transition"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 mb-1">
                    <span className="font-semibold text-cyan-300">
                      {p.platform} · {p.board_or_handle}
                    </span>
                    <span>
                      Engagement: {p.engagement} · {formatRelativeTime(p.published_at)}
                    </span>
                  </div>
                  <div className="text-xs text-slate-200">{p.title_or_text}</div>
                </a>
              ))}
              {chatter.posts.length === 0 && (
                <div className="text-xs text-slate-500">No public board posts returned in this window.</div>
              )}
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
};
