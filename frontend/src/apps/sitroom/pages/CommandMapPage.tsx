import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Activity, Database, ExternalLink, Layers, Pause, Plane, Play, Radio, RotateCcw, Route, ShieldAlert, WifiOff, X } from "lucide-react";
import {
  CATEGORY_LABELS,
  THEATER_LABELS,
  buildOsintLinks,
  formatRelativeTime,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { ConvergenceAlertsStrip } from "../components/ConvergenceAlertsStrip";
import { PinToCaseButton } from "../components/PinToCaseButton";
import { TacticalMap } from "../components/TacticalMap";
import { IS_DEMO_MODE } from "../../../demo/isDemo";
import type {
  AcledMapPointsResponse,
  ConflictEvent,
  ConvergenceResponse,
  MapResponse,
  MilAirResponse,
  PhysicalHazardsResponse,
  StrategicSite,
  TheaterCrossCheckCompact,
} from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  theater: string;
  onChangeTheater: (theaterId: string) => void;
  onOpenSitRep: (theaterId: string) => void;
  onNavigateHash?: (hash: string) => void;
  refresh: SitRoomRefreshHandle;
}

const CROSSCHECK_DOT_COLOR: Record<string, string> = {
  CONFIRMED_HIGH: "bg-rose-400",
  UNDER_REPORTED: "bg-amber-400",
  LOCALIZED_SIGNAL: "bg-cyan-400",
  ELEVATED_WATCH: "bg-sky-400",
  CALM_CONFIRMED: "bg-emerald-400",
};

function theaterPostureButtonClass(alertLevel: string, active: boolean): string {
  const lvl = (alertLevel || "").toUpperCase();
  let tone =
    "bg-slate-900/80 border-slate-700/80 text-slate-300 hover:bg-slate-800";
  if (lvl === "CRITICAL") {
    tone = "bg-rose-500/20 border-rose-500/50 text-rose-100 hover:bg-rose-500/30";
  } else if (lvl === "HIGH") {
    tone = "bg-orange-500/20 border-orange-500/45 text-orange-100 hover:bg-orange-500/30";
  } else if (lvl === "ELEVATED") {
    tone = "bg-indigo-500/20 border-indigo-500/45 text-indigo-100 hover:bg-indigo-500/30";
  }
  return active ? `${tone} ring-1 ring-slate-100/80 border-slate-200/80 shadow-sm font-semibold` : tone;
}

export const CommandMapPage: React.FC<Props> = ({
  theater,
  onChangeTheater,
  onOpenSitRep,
  onNavigateHash,
  refresh,
}) => {
  const [windowSpan, setWindowSpan] = useState<"24h" | "72h" | "7d" | "30d">("72h");
  const [sevFilter, setSevFilter] = useState<"all" | "high_crit" | "critical">("high_crit");
  const [showIncidents, setShowIncidents] = useState(true);
  const [showSites, setShowSites] = useState(true);
  const [showOverlays, setShowOverlays] = useState(true);
  const [showAcled, setShowAcled] = useState(false);
  const [showMilAir, setShowMilAir] = useState(false);
  const [showGpsJamming, setShowGpsJamming] = useState(false);
  const [showHazards, setShowHazards] = useState(false);
  const [mapData, setMapData] = useState<MapResponse | null>(null);
  const [acledData, setAcledData] = useState<AcledMapPointsResponse | null>(null);
  const [milAirData, setMilAirData] = useState<MilAirResponse | null>(null);
  const [hazardsData, setHazardsData] = useState<PhysicalHazardsResponse | null>(null);
  const [convergenceData, setConvergenceData] = useState<ConvergenceResponse | null>(null);
  const [scrubPct, setScrubPct] = useState<number>(100);
  const [scrubPlaying, setScrubPlaying] = useState(false);
  const [scrubSpeed, setScrubSpeed] = useState<1 | 2>(1);
  const [dismissedFirstRun, setDismissedFirstRun] = useState(false);
  const [theaterCrossMap, setTheaterCrossMap] = useState<Record<string, TheaterCrossCheckCompact>>({});
  const [selectedEvent, setSelectedEvent] = useState<ConflictEvent | null>(null);
  const [selectedSite, setSelectedSite] = useState<StrategicSite | null>(null);
  const [selectedCluster, setSelectedCluster] = useState<{
    key: string;
    locationName: string;
    events: ConflictEvent[];
  } | null>(null);
  const reqIdRef = useRef(0);
  const prevRevisionRef = useRef(refresh.revision);

  const loadData = useCallback(
    async () => {
      const myReqId = ++reqIdRef.current;
      const [mRes, ccRes, acledRes, convRes] = await Promise.all([
        sitroomApi.getMap(theater, windowSpan, false),
        sitroomApi.getThreatCrossCheckOverview(false).catch(() => null),
        sitroomApi.getAcledMapPoints(theater, windowSpan === "30d" ? 5 : 4).catch(() => null),
        sitroomApi.getConvergence(theater).catch(() => null),
      ]);
      if (myReqId !== reqIdRef.current) return;
      setMapData(mRes);
      if (acledRes) setAcledData(acledRes);
      if (convRes) setConvergenceData(convRes);
      if (ccRes?.theaters) {
        const mapped: Record<string, TheaterCrossCheckCompact> = {};
        for (const item of ccRes.theaters) mapped[item.theater] = item;
        setTheaterCrossMap(mapped);
      }
      setSelectedEvent((prev) =>
        prev && mRes.events.some((e) => e.id === prev.id) ? prev : null
      );
      setSelectedSite(null);
      setSelectedCluster(null);
    },
    [theater, windowSpan]
  );

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (refresh.revision > prevRevisionRef.current) {
      prevRevisionRef.current = refresh.revision;
      void loadData();
    }
  }, [refresh.revision, loadData]);

  useEffect(() => {
    if (!showMilAir && !showGpsJamming) return;
    let cancelled = false;
    void sitroomApi
      .getMilAir(theater, false)
      .then((res) => {
        if (!cancelled) setMilAirData(res);
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [showMilAir, showGpsJamming, theater, refresh.revision]);

  useEffect(() => {
    setScrubPlaying(false);
    setScrubPct(100);
  }, [windowSpan, theater]);

  useEffect(() => {
    if (!scrubPlaying) return;
    const id = window.setInterval(() => {
      setScrubPct((prev) => {
        const next = prev + scrubSpeed * 2;
        if (next >= 100) {
          setScrubPlaying(false);
          return 100;
        }
        return next;
      });
    }, 350);
    return () => window.clearInterval(id);
  }, [scrubPlaying, scrubSpeed]);

  useEffect(() => {
    if (!showHazards) return;
    let cancelled = false;
    void sitroomApi
      .getPhysicalHazards(theater, false)
      .then((res) => {
        if (!cancelled) setHazardsData(res);
      })
      .catch(() => null);
    return () => {
      cancelled = true;
    };
  }, [showHazards, theater, refresh.revision]);

  const windowMs = useMemo(() => {
    if (windowSpan === "24h") return 24 * 3600_000;
    if (windowSpan === "7d") return 7 * 24 * 3600_000;
    if (windowSpan === "30d") return 30 * 24 * 3600_000;
    return 72 * 3600_000;
  }, [windowSpan]);

  const scrubCutoffMs = useMemo(() => {
    if (scrubPct >= 100) return null;
    const endMs = mapData?.updated_at ? Date.parse(mapData.updated_at) || Date.now() : Date.now();
    const startMs = endMs - windowMs;
    return startMs + (scrubPct / 100) * windowMs;
  }, [scrubPct, mapData?.updated_at, windowMs]);

  const scrubLabel = useMemo(() => {
    if (scrubCutoffMs == null) return "LIVE";
    return new Date(scrubCutoffMs).toLocaleString([], {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }, [scrubCutoffMs]);

  const visibleEvents = useMemo(() => {
    let raw = mapData?.events ?? [];
    if (scrubCutoffMs != null) {
      raw = raw.filter((e) => {
        if (!e.published_at) return true;
        const ts = Date.parse(e.published_at);
        return Number.isNaN(ts) || ts <= scrubCutoffMs;
      });
    }
    if (sevFilter === "critical") {
      return raw.filter((e) => e.severity === "critical");
    }
    if (sevFilter === "high_crit") {
      return raw.filter((e) => e.severity === "critical" || e.severity === "high");
    }
    return raw;
  }, [mapData, sevFilter, scrubCutoffMs]);

  const visibleHazards = useMemo(() => {
    const raw = hazardsData?.hazards ?? [];
    if (scrubCutoffMs == null) return raw;
    return raw.filter((h) => {
      if (!h.occurred_at) return true;
      const ts = Date.parse(h.occurred_at);
      return Number.isNaN(ts) || ts <= scrubCutoffMs;
    });
  }, [hazardsData?.hazards, scrubCutoffMs]);

  const visibleAcled = useMemo(() => {
    const raw = acledData?.points ?? [];
    if (scrubCutoffMs == null) return raw;
    return raw.filter((p) => {
      if (!p.latest_week) return true;
      const ts = Date.parse(p.latest_week);
      return Number.isNaN(ts) || ts <= scrubCutoffMs;
    });
  }, [acledData?.points, scrubCutoffMs]);

  const handleSelectEvent = useCallback((ev: ConflictEvent) => {
    setSelectedSite(null);
    setSelectedCluster(null);
    setSelectedEvent(ev);
  }, []);

  const handleSelectCluster = useCallback(
    (clusterEvents: ConflictEvent[], locationName: string, clusterKey: string) => {
      setSelectedSite(null);
      setSelectedEvent(null);
      setSelectedCluster({ key: clusterKey, locationName, events: clusterEvents });
    },
    []
  );

  const handleSelectSite = useCallback((site: StrategicSite) => {
    setSelectedEvent(null);
    setSelectedCluster(null);
    setSelectedSite(site);
  }, []);

  const selectedId = selectedEvent?.id ?? selectedSite?.id ?? null;

  const clearInspector = () => {
    setSelectedEvent(null);
    setSelectedSite(null);
    setSelectedCluster(null);
  };

  const mapLayerControls = (
    <div className="inline-flex flex-wrap items-center gap-1 rounded-lg border border-slate-700/80 bg-slate-950/85 backdrop-blur-md p-1 text-[11px] shadow-lg">
      <button
        type="button"
        onClick={() => setShowIncidents((v) => !v)}
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showIncidents
            ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Radio className="w-3 h-3" />
        Incidents
      </button>

      <button
        type="button"
        onClick={() => setShowSites((v) => !v)}
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showSites
            ? "bg-sky-500/15 border-sky-500/40 text-sky-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Layers className="w-3 h-3" />
        Chokepoints
      </button>

      <button
        type="button"
        onClick={() => setShowOverlays((v) => !v)}
        title="Toggle frontlines, DMZ, and maritime transit corridors"
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showOverlays
            ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Route className="w-3 h-3" />
        Corridors
      </button>

      <button
        type="button"
        onClick={() => setShowAcled((v) => !v)}
        title="Toggle ACLED Weekly Admin-1 hotspots layer (configure in Situation Desk → Settings)"
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showAcled
            ? "bg-purple-500/20 border-purple-500/40 text-purple-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Database className="w-3 h-3" />
        <span>ACLED</span>
        {(acledData?.points.length ?? 0) > 0 && (
          <span className="text-[10px] opacity-80 tabular-nums">({acledData?.points.length})</span>
        )}
      </button>

      <button
        type="button"
        onClick={() => setShowMilAir((v) => !v)}
        title="Toggle live military aviation transponders (ADSB.lol /v2/mil, cached 15m)"
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showMilAir
            ? "bg-sky-500/20 border-sky-500/40 text-sky-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Plane className="w-3 h-3" />
        <span>Mil Air</span>
        {showMilAir && (milAirData?.aircraft.length ?? 0) > 0 && (
          <span className="text-[10px] opacity-85 tabular-nums">({milAirData?.aircraft.length})</span>
        )}
      </button>

      <button
        type="button"
        onClick={() => setShowGpsJamming((v) => !v)}
        title="Toggle GPS Jamming / EW zones computed from live ADS-B nac_p/nic degradation (zero extra APIs)"
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showGpsJamming
            ? "bg-amber-500/20 border-amber-500/45 text-amber-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <WifiOff className="w-3 h-3" />
        <span>GPS Jam</span>
        {showGpsJamming && (milAirData?.gps_jamming_zones?.length ?? 0) > 0 && (
          <span className="text-[10px] opacity-85 tabular-nums">({milAirData?.gps_jamming_zones?.length})</span>
        )}
      </button>

      <button
        type="button"
        onClick={() => setShowHazards((v) => !v)}
        title="Toggle USGS M4.5+ earthquakes & NASA EONET natural hazards"
        className={`inline-flex items-center gap-1 px-2 py-1 rounded-md border transition ${
          showHazards
            ? "bg-orange-500/20 border-orange-500/40 text-orange-200"
            : "bg-transparent border-transparent text-slate-400 hover:text-slate-200"
        }`}
      >
        <Activity className="w-3 h-3" />
        <span>Hazards</span>
        {showHazards && (hazardsData?.hazards.length ?? 0) > 0 && (
          <span className="text-[10px] opacity-85 tabular-nums">({hazardsData?.hazards.length})</span>
        )}
      </button>
    </div>
  );

  const hasSelection = Boolean(selectedCluster || selectedSite || selectedEvent);
  const renderOsintLinks = (lat: number, lng: number, borderTop = true) => {
    const links = buildOsintLinks(lat, lng);
    return (
      <div
        className={`flex flex-wrap items-center gap-1.5 text-[10px] ${
          borderTop ? "pt-2 border-t border-slate-800/80" : "pt-1"
        }`}
      >
        <span className="inline-flex items-center gap-1 text-slate-500 mr-0.5">
          <Plane className="w-3 h-3" /> Live OSINT:
        </span>
        <a href={links.adsb} target="_blank" rel="noreferrer" className="px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-sky-300">
          ADS-B Flights
        </a>
        <a href={links.ais} target="_blank" rel="noreferrer" className="px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300">
          MarineTraffic
        </a>
        <a href={links.firms} target="_blank" rel="noreferrer" className="px-1.5 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-amber-300">
          NASA FIRMS
        </a>
      </div>
    );
  };
  const inspectorOverlay = hasSelection ? (
    <div className="w-[340px] max-w-full max-h-[calc(68vh-5rem)] overflow-y-auto rounded-xl border border-slate-700/90 bg-[#0d1424]/95 backdrop-blur-md shadow-2xl p-3.5 space-y-2.5">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          {selectedCluster ? (
            <span className="inline-flex px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-200 text-[10px] font-bold uppercase">
              {selectedCluster.events.length} Dispatches Clustered
            </span>
          ) : selectedSite ? (
            <span className="inline-flex px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/40 text-sky-300 text-[10px] font-bold uppercase">
              {selectedSite.site_type}
            </span>
          ) : selectedEvent ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                className={`px-2 py-0.5 rounded border text-[10px] font-bold uppercase ${severityBadgeStyle(
                  selectedEvent.severity
                )}`}
              >
                {selectedEvent.severity}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-300">
                {CATEGORY_LABELS[selectedEvent.category] || selectedEvent.category}
              </span>
              {selectedEvent.location_precision === "region_approx" && (
                <span
                  className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[10px] font-medium text-amber-200"
                  title="Approximate regional placement — no specific city or port named in dispatch"
                >
                  Region-level approx
                </span>
              )}
            </div>
          ) : null}
        </div>
        <button
          type="button"
          onClick={clearInspector}
          title="Close inspector"
          aria-label="Close inspector"
          className="p-1 rounded-md text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 transition shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {selectedCluster ? (
        <>
          <div className="flex items-center justify-between gap-2">
            <div className="text-sm font-semibold text-slate-100">{selectedCluster.locationName}</div>
            <button
              type="button"
              onClick={() => onOpenSitRep(selectedCluster.events[0]?.theater || theater)}
              className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold shrink-0"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              SitRep
            </button>
          </div>
          <div className="max-h-48 overflow-y-auto divide-y divide-slate-800/70 -mx-1 px-1">
            {selectedCluster.events.map((cev) => (
              <div key={cev.id} className="py-1.5 flex items-start justify-between gap-2">
                <button
                  type="button"
                  onClick={() => handleSelectEvent(cev)}
                  className="text-left flex-1 min-w-0 hover:text-cyan-200 transition"
                >
                  <div className="flex items-center gap-1.5 text-[10px] mb-0.5">
                    <span
                      className={`px-1 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(
                        cev.severity
                      )}`}
                    >
                      {cev.severity}
                    </span>
                    <span className="text-slate-500 truncate">{cev.source}</span>
                    {cev.location_precision === "region_approx" && (
                      <span
                        className="px-1 py-0.5 rounded bg-amber-500/15 border border-amber-500/35 text-[9px] font-medium text-amber-200 shrink-0"
                        title="Approximate regional placement — no specific city or port named in dispatch"
                      >
                        approx
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-200 line-clamp-2 leading-snug">
                    {cev.title}
                  </div>
                </button>
                {cev.url && (
                  <a
                    href={cev.url}
                    target="_blank"
                    rel="noreferrer"
                    title="Open source report"
                    className="p-1 text-cyan-300 hover:text-cyan-200 shrink-0"
                  >
                    <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </div>
            ))}
          </div>
          {selectedCluster.events[0] &&
            renderOsintLinks(selectedCluster.events[0].lat, selectedCluster.events[0].lng)}
        </>
      ) : selectedSite ? (
        <>
          <div className="flex items-baseline justify-between gap-2">
            <div className="text-sm font-semibold text-slate-100">{selectedSite.name}</div>
            <span className="text-[10.5px] text-slate-500 tabular-nums shrink-0">
              {selectedSite.lat.toFixed(2)}, {selectedSite.lng.toFixed(2)}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">{selectedSite.summary}</p>
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap gap-1">
              {selectedSite.market_channels.map((ch) => (
                <span
                  key={ch}
                  className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10px] text-slate-300 font-medium"
                >
                  {ch}
                </span>
              ))}
            </div>
            <div className="flex items-center gap-1.5">
              <PinToCaseButton
                compact
                item={{
                  item_type: "site",
                  title: selectedSite.name,
                  subtitle: selectedSite.summary,
                  source: "Strategic Site",
                  theater: selectedSite.theater,
                  severity: "elevated",
                  metadata: { lat: selectedSite.lat, lng: selectedSite.lng, site_type: selectedSite.site_type },
                }}
              />
              <button
                type="button"
                onClick={() => onOpenSitRep(selectedSite.theater)}
                className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold"
              >
                <ShieldAlert className="w-3.5 h-3.5" />
                Theater SitRep
              </button>
            </div>
          </div>
          {renderOsintLinks(selectedSite.lat, selectedSite.lng)}
        </>
      ) : selectedEvent ? (
        <>
          <div className="text-xs font-semibold text-slate-100 leading-snug">
            {selectedEvent.title}
          </div>
          <div className="text-[11px] text-slate-400">
            {selectedEvent.location_name} · {THEATER_LABELS[selectedEvent.theater] || selectedEvent.theater} ·{" "}
            <span className="text-slate-300">{selectedEvent.source}</span>
          </div>
          {selectedEvent.summary && (
            <p className="text-[11px] text-slate-400 line-clamp-3">{selectedEvent.summary}</p>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-800/80">
            <button
              type="button"
              onClick={() => onOpenSitRep(selectedEvent.theater)}
              className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold"
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              Theater SitRep
            </button>
            <div className="flex items-center gap-1.5">
              <PinToCaseButton
                compact
                item={{
                  item_type: "map_event",
                  title: selectedEvent.title,
                  subtitle: selectedEvent.summary || `${selectedEvent.location_name}`,
                  url: selectedEvent.url || "",
                  source: selectedEvent.source,
                  theater: selectedEvent.theater,
                  severity: selectedEvent.severity,
                  occurred_at: selectedEvent.published_at || "",
                  metadata: { lat: selectedEvent.lat, lng: selectedEvent.lng, location: selectedEvent.location_name },
                }}
              />
              {selectedEvent.url && (
                <a
                  href={selectedEvent.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] text-cyan-300 hover:text-cyan-200 font-medium"
                >
                  Source Report
                  <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>
          </div>
          {renderOsintLinks(selectedEvent.lat, selectedEvent.lng, false)}
        </>
      ) : null}
    </div>
  ) : null;

  const mapCornerBadge = mapData ? (
    <div
      title={`GDELT ${mapData.gdelt_count} · OSINT ${mapData.osint_count} · Sites ${mapData.sites.length}${
        showAcled && (acledData?.total_events ?? 0) > 0
          ? ` · ACLED ${acledData?.points.length ?? 0} (${acledData?.total_events.toLocaleString()} ev / 4w)`
          : ""
      }${mapData.updated_at ? ` · Updated ${formatRelativeTime(mapData.updated_at)}` : ""}`}
      className="bg-slate-950/85 backdrop-blur-sm border border-slate-800 rounded-lg px-2.5 py-1.5 text-[10px] text-slate-400 tabular-nums flex items-center gap-2"
    >
      <span>
        GDELT {mapData.gdelt_count} · OSINT {mapData.osint_count} · Sites {mapData.sites.length}
      </span>
      {mapData.degraded_sources.length > 0 && (
        <span className="text-amber-400">Fallback ({mapData.degraded_sources.join(", ")})</span>
      )}
      {showHazards && (hazardsData?.fab_zone_alerts.length ?? 0) > 0 && (
        <span className="text-rose-300 font-semibold">
          {hazardsData?.fab_zone_alerts.length} fab-zone!
        </span>
      )}
    </div>
  ) : null;

  return (
    <div className="space-y-4">
      {!IS_DEMO_MODE &&
        !dismissedFirstRun &&
        refresh.status &&
        refresh.status.articles_count === 0 &&
        !refresh.status.running && (
          <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 text-rose-100 min-w-0">
              <Radio className="w-4 h-4 text-rose-300 shrink-0" />
              <span>
                Fresh Briefcase database — no OSINT articles synced yet. Pull initial RSS, GDELT, market proxies &amp; telemetry now.
              </span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() =>
                  void refresh.triggerRefresh({ includeGdelt: true, includeMarket: true })
                }
                className="px-3 py-1 rounded-lg bg-rose-500 hover:bg-rose-400 text-slate-950 font-bold text-xs transition"
              >
                Sync All Feeds Now
              </button>
              <button
                type="button"
                onClick={() => setDismissedFirstRun(true)}
                className="p-1 rounded text-rose-200/70 hover:text-rose-100 hover:bg-rose-500/20"
                aria-label="Dismiss first-run sync prompt"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      {/* Slim Single-Row Theater Jump & Time/Severity Controls */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-2.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              mapData?.theaters ?? [
                { id: "global", short_name: "Global", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "iran_me", short_name: "Iran & ME", alert_level: "HIGH", escalation_score: 0 },
                { id: "ukraine", short_name: "Ukraine", alert_level: "HIGH", escalation_score: 0 },
                { id: "korea", short_name: "Korea", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "indo_pacific", short_name: "Indo-Pacific", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "africa_other", short_name: "Sudan / Red Sea", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "americas_latam", short_name: "Americas / Carib", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "us_domestic", short_name: "US Domestic", alert_level: "ELEVATED", escalation_score: 0 },
              ]
            ).map((th) => {
              const active = theater === th.id;
              const cc = theaterCrossMap[th.id];
              const dotClass = cc ? CROSSCHECK_DOT_COLOR[cc.verdict] || "bg-slate-400" : "";
              const tipParts = [
                `${th.short_name} · ${th.alert_level}${th.escalation_score > 0 ? ` (${th.escalation_score}/100)` : ""}`,
                cc ? `Cross-Check: ${cc.verdict_label} (${cc.calibrated_score}/100 vs Media ${cc.media_score}/100)` : null,
              ].filter(Boolean);
              return (
                <button
                  key={th.id}
                  type="button"
                  onClick={() => onChangeTheater(th.id)}
                  title={tipParts.join(" · ")}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs font-medium transition ${theaterPostureButtonClass(
                    th.alert_level,
                    active
                  )}`}
                >
                  {cc && <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${dotClass}`} />}
                  <span>{th.short_name}</span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs shrink-0">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5">
              {(["24h", "72h", "7d", "30d"] as const).map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowSpan(w)}
                  className={`px-2 py-1 rounded-md text-[11px] font-medium transition ${
                    windowSpan === w ? "bg-slate-700 text-slate-100" : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {w}
                </button>
              ))}
            </div>

            <select
              value={sevFilter}
              onChange={(e) => setSevFilter(e.target.value as "all" | "high_crit" | "critical")}
              className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
            >
              <option value="all">Severity: All ({mapData?.events.length ?? 0})</option>
              <option value="high_crit">Critical + High Only</option>
              <option value="critical">Critical Only</option>
            </select>
          </div>
        </div>
      </div>

      {/* Cross-Stream Convergence Strip */}
      <ConvergenceAlertsStrip
        alerts={convergenceData?.alerts ?? []}
        baselinesTracked={convergenceData?.baselines_tracked ?? 0}
        onLocateTheater={(tid) => onChangeTheater(tid)}
      />

      {/* Full-Width Tactical Map */}
      <TacticalMap
        centerLat={mapData?.center_lat ?? 24.0}
        centerLng={mapData?.center_lng ?? 34.0}
        zoom={mapData?.zoom ?? 2}
        events={visibleEvents}
        sites={mapData?.sites ?? []}
        overlays={mapData?.overlays ?? []}
        acledPoints={visibleAcled}
        milAir={milAirData?.aircraft ?? []}
        gpsJammingZones={milAirData?.gps_jamming_zones ?? []}
        hazards={visibleHazards}
        showIncidents={showIncidents}
        showSites={showSites}
        showOverlays={showOverlays}
        showAcled={showAcled}
        showMilAir={showMilAir}
        showGpsJamming={showGpsJamming}
        showHazards={showHazards}
        selectedId={selectedId}
        selectedClusterKey={selectedCluster?.key ?? null}
        heightClass="h-[68vh] min-h-[560px]"
        topControls={mapLayerControls}
        inspectorOverlay={inspectorOverlay}
        bottomRightBadge={mapCornerBadge}
        onSelectEvent={handleSelectEvent}
        onSelectCluster={handleSelectCluster}
        onSelectSite={handleSelectSite}
      />

      {/* Replay Timeline Scrubber */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3.5 py-2 flex flex-wrap items-center gap-3 text-xs">
        <div className="flex items-center gap-1.5 shrink-0">
          <button
            type="button"
            onClick={() => {
              if (scrubPct >= 100) setScrubPct(0);
              setScrubPlaying((v) => !v);
            }}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-300"
            title={scrubPlaying ? "Pause replay" : "Replay timeline"}
          >
            {scrubPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => setScrubSpeed((s) => (s === 1 ? 2 : 1))}
            className="px-1.5 py-1 rounded bg-slate-900 border border-slate-800 font-mono text-[10px] text-slate-300"
          >
            {scrubSpeed}×
          </button>
          <span className="text-[11px] font-semibold text-slate-400">Replay ({windowSpan})</span>
        </div>

        <input
          type="range"
          min={0}
          max={100}
          step={1}
          value={scrubPct}
          onChange={(e) => {
            setScrubPlaying(false);
            setScrubPct(Number(e.target.value));
          }}
          aria-label="Map timeline replay scrubber"
          className="flex-1 min-w-[160px] accent-rose-400 cursor-pointer"
        />

        <div className="flex items-center gap-2 shrink-0 text-[11px]">
          <span
            className={`px-2 py-0.5 rounded font-mono font-bold ${
              scrubPct >= 100
                ? "bg-emerald-500/15 border border-emerald-500/35 text-emerald-300"
                : "bg-amber-500/15 border border-amber-500/35 text-amber-200"
            }`}
          >
            {scrubLabel}
          </span>
          <span className="text-slate-400 tabular-nums">
            {visibleEvents.length} ev{showHazards ? ` · ${visibleHazards.length} hz` : ""}
          </span>
          {scrubPct < 100 && (
            <button
              type="button"
              onClick={() => {
                setScrubPlaying(false);
                setScrubPct(100);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[10px]"
            >
              <RotateCcw className="w-3 h-3" /> Live
            </button>
          )}
        </div>
      </div>

      {/* Full-Width Live Dispatches Below Map */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl flex flex-col overflow-hidden max-h-[300px]">
        <div className="px-3.5 py-2 border-b border-slate-800 flex items-center justify-between text-xs">
          <span className="font-semibold text-slate-200">
            Live Dispatches ({visibleEvents.length})
          </span>
          <span className="text-[11px] text-slate-500">Click to inspect &amp; highlight pin on map</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 gap-px bg-slate-800/40 overflow-y-auto">
          {visibleEvents.length === 0 ? (
            <div className="md:col-span-2 p-6 text-center text-xs text-slate-500 bg-[#0d1424]">
              {refresh.isRefreshing || !mapData
                ? "Loading tactical map telemetry..."
                : "No matching conflict events in window."}
            </div>
          ) : (
            visibleEvents.slice(0, 45).map((ev) => {
              const active = selectedEvent?.id === ev.id;
              return (
                <button
                  key={ev.id}
                  type="button"
                  onClick={() => handleSelectEvent(ev)}
                  className={`w-full text-left px-3.5 py-2.5 transition space-y-1 bg-[#0d1424] ${
                    active ? "bg-rose-500/10" : "hover:bg-slate-800/50"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 text-[10px]">
                    <span
                      className={`px-1.5 py-0.5 rounded border font-bold uppercase ${severityBadgeStyle(
                        ev.severity
                      )}`}
                    >
                      {ev.severity}
                    </span>
                    <span className="text-slate-500 truncate">
                      {ev.location_name} · {ev.source}
                    </span>
                  </div>
                  <div className="text-xs text-slate-200 line-clamp-2 leading-snug">{ev.title}</div>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
