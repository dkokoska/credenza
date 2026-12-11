import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Crosshair, ExternalLink, Layers, Plane, Radio, Route, ShieldAlert } from "lucide-react";
import {
  CATEGORY_LABELS,
  THEATER_LABELS,
  alertBadgeStyle,
  buildOsintLinks,
  formatRelativeTime,
  severityBadgeStyle,
  sitroomApi,
} from "../api";
import { MarketImpactStrip } from "../components/MarketImpactStrip";
import { RefreshControls } from "../components/RefreshControls";
import { TacticalMap } from "../components/TacticalMap";
import type { ConflictEvent, MapResponse, MarketImpactResponse, StrategicSite } from "../types";
import type { SitRoomRefreshHandle } from "../useSitRoomRefresh";

interface Props {
  theater: string;
  onChangeTheater: (theaterId: string) => void;
  onOpenSitRep: (theaterId: string) => void;
  refresh: SitRoomRefreshHandle;
}

export const CommandMapPage: React.FC<Props> = ({
  theater,
  onChangeTheater,
  onOpenSitRep,
  refresh,
}) => {
  const [windowSpan, setWindowSpan] = useState<"24h" | "72h" | "7d">("72h");
  const [sevFilter, setSevFilter] = useState<"all" | "high_crit" | "critical">("all");
  const [showIncidents, setShowIncidents] = useState(true);
  const [showSites, setShowSites] = useState(true);
  const [showOverlays, setShowOverlays] = useState(true);
  const [mapData, setMapData] = useState<MapResponse | null>(null);
  const [marketData, setMarketData] = useState<MarketImpactResponse | null>(null);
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
      const [mRes, mktRes] = await Promise.all([
        sitroomApi.getMap(theater, windowSpan, false),
        sitroomApi.getMarketImpact(false).catch(() => null),
      ]);
      if (myReqId !== reqIdRef.current) return;
      setMapData(mRes);
      if (mktRes) setMarketData(mktRes);
      setSelectedEvent((prev) => {
        if (prev && mRes.events.some((e) => e.id === prev.id)) return prev;
        return mRes.events[0] ?? null;
      });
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

  const visibleEvents = useMemo(() => {
    const raw = mapData?.events ?? [];
    if (sevFilter === "critical") {
      return raw.filter((e) => e.severity === "critical");
    }
    if (sevFilter === "high_crit") {
      return raw.filter((e) => e.severity === "critical" || e.severity === "high");
    }
    return raw;
  }, [mapData, sevFilter]);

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

  return (
    <div className="space-y-4">
      {/* Theater Jump & Map Controls */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3">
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
                { id: "americas_latam", short_name: "Americas / LatAm", alert_level: "ELEVATED", escalation_score: 0 },
                { id: "us_domestic", short_name: "US Domestic", alert_level: "ELEVATED", escalation_score: 0 },
              ]
            ).map((th) => {
              const active = theater === th.id;
              return (
                <button
                  key={th.id}
                  type="button"
                  onClick={() => onChangeTheater(th.id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition ${
                    active
                      ? "bg-rose-500/20 border-rose-500/50 text-rose-200 font-semibold"
                      : "bg-slate-900/70 hover:bg-slate-800 border-slate-800 text-slate-300"
                  }`}
                >
                  <span>{th.short_name}</span>
                  {th.escalation_score > 0 && (
                    <span
                      className={`px-1.5 py-0.2 rounded text-[9px] font-bold border ${alertBadgeStyle(
                        th.alert_level
                      )}`}
                    >
                      {th.escalation_score}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="inline-flex rounded-lg border border-slate-800 bg-slate-900/80 p-0.5">
              {(["24h", "72h", "7d"] as const).map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setWindowSpan(w)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-medium transition ${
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
              className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 text-xs"
            >
              <option value="all">Severity: All ({mapData?.events.length ?? 0})</option>
              <option value="high_crit">Critical + High Only</option>
              <option value="critical">Critical Only</option>
            </select>

            <button
              type="button"
              onClick={() => setShowIncidents((v) => !v)}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs transition ${
                showIncidents
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
            >
              <Radio className="w-3.5 h-3.5" />
              Incidents
            </button>

            <button
              type="button"
              onClick={() => setShowSites((v) => !v)}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs transition ${
                showSites
                  ? "bg-sky-500/15 border-sky-500/40 text-sky-200"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              Chokepoints
            </button>

            <button
              type="button"
              onClick={() => setShowOverlays((v) => !v)}
              title="Toggle frontlines, DMZ, and maritime transit corridors"
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs transition ${
                showOverlays
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                  : "bg-slate-900 border-slate-800 text-slate-500"
              }`}
            >
              <Route className="w-3.5 h-3.5" />
              Corridors
            </button>

            <RefreshControls refresh={refresh} fallbackUpdatedAt={mapData?.updated_at} />
          </div>
        </div>
      </div>

      {/* Full-Width Tactical Map */}
      <div className="space-y-2">
        <TacticalMap
          centerLat={mapData?.center_lat ?? 24.0}
          centerLng={mapData?.center_lng ?? 34.0}
          zoom={mapData?.zoom ?? 2}
          events={visibleEvents}
          sites={mapData?.sites ?? []}
          overlays={mapData?.overlays ?? []}
          showIncidents={showIncidents}
          showSites={showSites}
          showOverlays={showOverlays}
          selectedId={selectedId}
          selectedClusterKey={selectedCluster?.key ?? null}
          onSelectEvent={handleSelectEvent}
          onSelectCluster={handleSelectCluster}
          onSelectSite={handleSelectSite}
        />
        <div className="flex flex-wrap items-center justify-between gap-2 px-1 text-[11px] text-slate-500">
          <div className="flex items-center gap-3 tabular-nums">
            <span>GDELT Geo Pins: {mapData?.gdelt_count ?? 0}</span>
            <span>Geocoded OSINT Pins: {mapData?.osint_count ?? 0}</span>
            <span>Strategic Sites: {mapData?.sites.length ?? 0}</span>
          </div>
          <div className="flex items-center gap-2">
            {mapData && mapData.degraded_sources.length > 0 && (
              <span className="text-amber-400">
                Fallback active ({mapData.degraded_sources.join(", ")})
              </span>
            )}
            {mapData?.updated_at && <span>Updated {formatRelativeTime(mapData.updated_at)}</span>}
          </div>
        </div>
      </div>

      {/* Inspector + Live Dispatches Row */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Selected Target Inspector */}
        <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-2.5">
            {selectedCluster ? (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="px-2 py-0.5 rounded bg-rose-500/15 border border-rose-500/40 text-rose-200 text-[10px] font-bold uppercase">
                    {selectedCluster.events.length} Dispatches Clustered
                  </span>
                  <button
                    type="button"
                    onClick={() => onOpenSitRep(selectedCluster.events[0]?.theater || theater)}
                    className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold"
                  >
                    <ShieldAlert className="w-3.5 h-3.5" />
                    Theater SitRep
                  </button>
                </div>
                <div className="text-sm font-semibold text-slate-100">
                  {selectedCluster.locationName}
                </div>
                <div className="max-h-44 overflow-y-auto divide-y divide-slate-800/70 -mx-1 px-1">
                  {selectedCluster.events.map((cev) => (
                    <div key={cev.id} className="py-1.5 flex items-start justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => handleSelectEvent(cev)}
                        className="text-left flex-1 min-w-0 hover:text-cyan-200 transition"
                      >
                        <div className="flex items-center gap-1.5 text-[10px] mb-0.5">
                          <span
                            className={`px-1 py-0.2 rounded border font-bold uppercase ${severityBadgeStyle(
                              cev.severity
                            )}`}
                          >
                            {cev.severity}
                          </span>
                          <span className="text-slate-500 truncate">{cev.source}</span>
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
                {selectedCluster.events[0] && (() => {
                  const links = buildOsintLinks(selectedCluster.events[0].lat, selectedCluster.events[0].lng);
                  return (
                    <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80 text-[10px]">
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
                })()}
              </>
            ) : selectedSite ? (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/40 text-sky-300 text-[10px] font-bold uppercase">
                    {selectedSite.site_type}
                  </span>
                  <span className="text-[11px] text-slate-500 tabular-nums">
                    {selectedSite.lat.toFixed(2)}, {selectedSite.lng.toFixed(2)}
                  </span>
                </div>
                <div className="text-sm font-semibold text-slate-100">{selectedSite.name}</div>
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
                  <button
                    type="button"
                    onClick={() => onOpenSitRep(selectedSite.theater)}
                    className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold"
                  >
                    <ShieldAlert className="w-3.5 h-3.5" />
                    Open Theater SitRep
                  </button>
                </div>
                {(() => {
                  const links = buildOsintLinks(selectedSite.lat, selectedSite.lng);
                  return (
                    <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t border-slate-800/80 text-[10px]">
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
                })()}
              </>
            ) : selectedEvent ? (
              <>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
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
                  </div>
                  <span className="text-[11px] text-slate-500 tabular-nums">
                    {selectedEvent.lat.toFixed(2)}, {selectedEvent.lng.toFixed(2)}
                  </span>
                </div>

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

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-slate-800/80">
                  <button
                    type="button"
                    onClick={() => onOpenSitRep(selectedEvent.theater)}
                    className="inline-flex items-center gap-1 text-[11px] text-rose-300 hover:text-rose-200 font-semibold"
                  >
                    <ShieldAlert className="w-3.5 h-3.5" />
                    Theater SitRep
                  </button>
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
                {(() => {
                  const links = buildOsintLinks(selectedEvent.lat, selectedEvent.lng);
                  return (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1 text-[10px]">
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
                })()}
              </>
            ) : (
              <div className="text-xs text-slate-500 py-4 text-center flex items-center justify-center gap-2">
                <Crosshair className="w-4 h-4" />
                Click any map pin or strategic site to inspect telemetry.
              </div>
            )}
        </div>

        {/* Scrollable Event List */}
        <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-xl flex flex-col overflow-hidden max-h-[340px]">
            <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-200">
                Live Dispatches ({visibleEvents.length})
              </span>
              <span className="text-[11px] text-slate-500">Click to highlight pin</span>
            </div>
            <div className="divide-y divide-slate-800/70 overflow-y-auto">
              {visibleEvents.length === 0 ? (
                <div className="p-6 text-center text-xs text-slate-500">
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
                      className={`w-full text-left px-3.5 py-2.5 transition space-y-1 ${
                        active ? "bg-rose-500/10" : "hover:bg-slate-800/50"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 text-[10px]">
                        <span
                          className={`px-1.5 py-0.2 rounded border font-bold uppercase ${severityBadgeStyle(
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

      {/* Bottom Geopolitical Market Strip */}
      <MarketImpactStrip data={marketData} compact />
    </div>
  );
};
