import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { ConflictEvent, StrategicSite, TacticalOverlay } from "../types";

type BasemapMode = "tactical" | "canvas" | "satellite";

interface Props {
  centerLat: number;
  centerLng: number;
  zoom: number;
  events: ConflictEvent[];
  sites: StrategicSite[];
  overlays?: TacticalOverlay[];
  showIncidents: boolean;
  showSites: boolean;
  showOverlays?: boolean;
  selectedId: string | null;
  selectedClusterKey?: string | null;
  onSelectEvent: (ev: ConflictEvent) => void;
  onSelectCluster?: (events: ConflictEvent[], locationName: string, clusterKey: string) => void;
  onSelectSite: (site: StrategicSite) => void;
}

function escHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function severityColor(sev: string): string {
  switch (sev.toLowerCase()) {
    case "critical":
      return "#f43f5e";
    case "high":
      return "#f97316";
    case "elevated":
      return "#f59e0b";
    default:
      return "#22d3ee";
  }
}

function siteColor(siteType: string): string {
  switch (siteType) {
    case "nuclear":
      return "#c084fc";
    case "chokepoint":
      return "#38bdf8";
    case "frontline":
      return "#fb7185";
    case "base":
      return "#facc15";
    default:
      return "#94a3b8";
  }
}

export const TacticalMap: React.FC<Props> = ({
  centerLat,
  centerLng,
  zoom,
  events,
  sites,
  overlays = [],
  showIncidents,
  showSites,
  showOverlays = true,
  selectedId,
  selectedClusterKey = null,
  onSelectEvent,
  onSelectCluster,
  onSelectSite,
}) => {
  const [basemap, setBasemap] = useState<BasemapMode>("tactical");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileGroupRef = useRef<L.LayerGroup | null>(null);
  const overlaysLayerRef = useRef<L.LayerGroup | null>(null);
  const incidentsLayerRef = useRef<L.LayerGroup | null>(null);
  const sitesLayerRef = useRef<L.LayerGroup | null>(null);
  const lastViewRef = useRef<string>("");

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [centerLat, centerLng],
      zoom,
      minZoom: 2,
      maxZoom: 16,
      worldCopyJump: true,
    });

    const tileGroup = L.layerGroup().addTo(map);
    const overlaysLayer = L.layerGroup().addTo(map);
    const incidentsLayer = L.layerGroup().addTo(map);
    const sitesLayer = L.layerGroup().addTo(map);

    mapRef.current = map;
    tileGroupRef.current = tileGroup;
    overlaysLayerRef.current = overlaysLayer;
    incidentsLayerRef.current = incidentsLayer;
    sitesLayerRef.current = sitesLayer;
    lastViewRef.current = `${centerLat}:${centerLng}:${zoom}`;

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            map.invalidateSize({ animate: false });
          })
        : null;
    if (observer && containerRef.current) {
      observer.observe(containerRef.current);
    }

    return () => {
      observer?.disconnect();
      map.remove();
      mapRef.current = null;
      tileGroupRef.current = null;
      overlaysLayerRef.current = null;
      incidentsLayerRef.current = null;
      sitesLayerRef.current = null;
    };
  }, []);

  useEffect(() => {
    const tileGroup = tileGroupRef.current;
    if (!tileGroup) return;
    tileGroup.clearLayers();

    if (basemap === "tactical") {
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(tileGroup);
    } else if (basemap === "canvas") {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
          attribution: "Tiles &copy; Esri",
        }
      ).addTo(tileGroup);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
          opacity: 0.85,
        }
      ).addTo(tileGroup);
    } else {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 17,
          attribution: "Imagery &copy; Esri",
        }
      ).addTo(tileGroup);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 17,
          opacity: 0.85,
        }
      ).addTo(tileGroup);
    }
  }, [basemap]);

  useEffect(() => {
    const layer = overlaysLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!showOverlays) return;

    for (const ov of overlays) {
      if (!ov.points || ov.points.length < 2) continue;
      const line = L.polyline(ov.points, {
        color: ov.color || "#38bdf8",
        weight: 2.5,
        opacity: 0.85,
        dashArray: ov.overlay_type === "frontline" ? "8 5" : "5 6",
      });
      line.bindTooltip(
        `<div style="max-width:250px;">
          <div style="font-weight:700;color:${escHtml(ov.color || "#38bdf8")};font-size:10px;text-transform:uppercase;">${escHtml(
          ov.overlay_type
        )}</div>
          <div style="font-weight:600;margin-top:1px;">${escHtml(ov.name)}</div>
          <div style="margin-top:2px;color:#cbd5e1;line-height:1.3;">${escHtml(ov.summary)}</div>
        </div>`,
        { sticky: true, opacity: 0.96, className: "sitroom-tooltip" }
      );
      line.addTo(layer);
    }
  }, [overlays, showOverlays]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const viewKey = `${centerLat}:${centerLng}:${zoom}`;
    if (lastViewRef.current !== viewKey) {
      lastViewRef.current = viewKey;
      map.flyTo([centerLat, centerLng], zoom, { duration: 0.75 });
    }
  }, [centerLat, centerLng, zoom]);

  useEffect(() => {
    const layer = incidentsLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!showIncidents) return;

    const clusters = new Map<string, ConflictEvent[]>();
    for (const ev of events) {
      const key = `${Math.round(ev.lat * 10) / 10}:${Math.round(ev.lng * 10) / 10}`;
      const list = clusters.get(key);
      if (list) {
        list.push(ev);
      } else {
        clusters.set(key, [ev]);
      }
    }

    for (const [clusterKey, items] of clusters.entries()) {
      items.sort((a, b) => b.severity_score - a.severity_score || b.mention_count - a.mention_count);
      const top = items[0];
      const color = severityColor(top.severity);
      const isCrit = top.severity.toLowerCase() === "critical";

      if (items.length === 1) {
        const isSelected = selectedId === top.id;
        const size = Math.min(20, Math.max(10, 10 + Math.floor(Math.log2(Math.max(1, top.mention_count)) * 2)));

        const icon = L.divIcon({
          className: "",
          iconSize: [size + 10, size + 10],
          iconAnchor: [(size + 10) / 2, (size + 10) / 2],
          html: `
            <div style="position:relative;width:${size + 10}px;height:${size + 10}px;display:flex;align-items:center;justify-content:center;">
              ${
                isCrit || isSelected
                  ? `<span class="sitroom-pulse-ring" style="position:absolute;inset:2px;border-radius:9999px;border:2px solid ${color};opacity:0.75;"></span>`
                  : ""
              }
              <span style="width:${size}px;height:${size}px;border-radius:9999px;background:${color};border:${
                isSelected ? "2px solid #ffffff" : "1.5px solid #090d16"
              };box-shadow:0 0 10px ${color}99;display:block;"></span>
            </div>
          `,
        });

        const marker = L.marker([top.lat, top.lng], { icon });
        marker.bindTooltip(
          `<div style="max-width:240px;">
            <div style="font-weight:700;color:${color};font-size:10px;text-transform:uppercase;">${escHtml(
            top.severity
          )} · ${escHtml(top.location_name)}</div>
            <div style="margin-top:2px;line-height:1.3;">${escHtml(top.title.slice(0, 110))}</div>
          </div>`,
          { direction: "top", opacity: 0.96, className: "sitroom-tooltip" }
        );
        marker.on("click", () => onSelectEvent(top));
        marker.addTo(layer);
      } else {
        const isSelected =
          selectedClusterKey === clusterKey || items.some((it) => it.id === selectedId);
        const size = Math.min(30, 22 + Math.floor(Math.log2(items.length) * 2));

        const icon = L.divIcon({
          className: "",
          iconSize: [size + 10, size + 10],
          iconAnchor: [(size + 10) / 2, (size + 10) / 2],
          html: `
            <div style="position:relative;width:${size + 10}px;height:${size + 10}px;display:flex;align-items:center;justify-content:center;">
              ${
                isCrit || isSelected
                  ? `<span class="sitroom-pulse-ring" style="position:absolute;inset:1px;border-radius:9999px;border:2px solid ${color};opacity:0.8;"></span>`
                  : ""
              }
              <span style="width:${size}px;height:${size}px;border-radius:9999px;background:${color}e6;border:${
                isSelected ? "2px solid #ffffff" : "1.5px solid #090d16"
              };box-shadow:0 0 12px ${color}aa;display:flex;align-items:center;justify-content:center;color:#ffffff;font-weight:800;font-size:${
                items.length >= 10 ? 10 : 11
              }px;line-height:1;">${items.length}</span>
            </div>
          `,
        });

        const previewHtml = items
          .slice(0, 2)
          .map(
            (it) =>
              `<div style="margin-top:3px;line-height:1.25;border-left:2px solid ${severityColor(
                it.severity
              )};padding-left:5px;">${escHtml(it.title.slice(0, 88))}</div>`
          )
          .join("");

        const marker = L.marker([top.lat, top.lng], { icon });
        marker.bindTooltip(
          `<div style="max-width:260px;">
            <div style="font-weight:700;color:${color};font-size:10px;text-transform:uppercase;">${items.length} DISPATCHES · ${escHtml(
            top.location_name
          )}</div>
            ${previewHtml}
          </div>`,
          { direction: "top", opacity: 0.96, className: "sitroom-tooltip" }
        );
        marker.on("click", () => {
          if (onSelectCluster) {
            onSelectCluster(items, top.location_name, clusterKey);
          } else {
            onSelectEvent(top);
          }
        });
        marker.addTo(layer);
      }
    }
  }, [events, showIncidents, selectedId, selectedClusterKey, onSelectEvent, onSelectCluster]);

  useEffect(() => {
    const layer = sitesLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!showSites) return;

    for (const site of sites) {
      const color = siteColor(site.site_type);
      const isSelected = selectedId === site.id;
      const icon = L.divIcon({
        className: "",
        iconSize: [18, 18],
        iconAnchor: [9, 9],
        html: `
          <div style="width:18px;height:18px;display:flex;align-items:center;justify-content:center;">
            <span style="width:11px;height:11px;transform:rotate(45deg);background:${color}33;border:${
              isSelected ? "2px solid #ffffff" : `2px solid ${color}`
            };box-shadow:0 0 8px ${color}66;display:block;"></span>
          </div>
        `,
      });

      const marker = L.marker([site.lat, site.lng], { icon });
      marker.bindTooltip(
        `<div>
          <div style="font-weight:700;color:${color};font-size:10px;text-transform:uppercase;">${escHtml(
          site.site_type
        )}</div>
          <div style="font-weight:600;">${escHtml(site.name)}</div>
        </div>`,
        { direction: "top", opacity: 0.96, className: "sitroom-tooltip" }
      );
      marker.on("click", () => onSelectSite(site));
      marker.addTo(layer);
    }
  }, [sites, showSites, selectedId, onSelectSite]);

  return (
    <div
      className={`relative rounded-xl overflow-hidden border border-slate-800 bg-[#070c17] ${
        basemap === "tactical" ? "sitroom-map-dark-tiles" : ""
      }`}
    >
      <div ref={containerRef} className="w-full h-[65vh] min-h-[540px] z-0" />

      {/* Top-Right Basemap Switcher */}
      <div className="absolute top-3 right-3 z-[400] inline-flex rounded-lg border border-slate-700/80 bg-slate-950/90 backdrop-blur-sm p-0.5 text-[11px] shadow-lg">
        {(
          [
            { id: "tactical", label: "Tactical Dark" },
            { id: "canvas", label: "Dark Canvas" },
            { id: "satellite", label: "Satellite" },
          ] as const
        ).map((m) => (
          <button
            key={m.id}
            type="button"
            onClick={() => setBasemap(m.id)}
            className={`px-2.5 py-1 rounded-md font-medium transition ${
              basemap === m.id
                ? "bg-slate-700 text-slate-100"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>

      {/* Bottom-Left Tactical Legend */}
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400] bg-slate-950/85 backdrop-blur-sm border border-slate-800 rounded-lg px-3 py-2 text-[10px] text-slate-300 flex flex-wrap items-center gap-3">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-rose-500 inline-block" /> Critical
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-orange-500 inline-block" /> High
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Elevated
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-cyan-400 inline-block" /> Moderate
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rotate-45 border-2 border-sky-400 inline-block" /> Chokepoint / Site
        </span>
        <span className="inline-flex items-center gap-1 text-slate-400">
          <span className="px-1 rounded-full bg-slate-800 border border-slate-600 text-[9px] font-bold text-slate-200">
            N
          </span>
          Clustered Pin
        </span>
      </div>
    </div>
  );
};
