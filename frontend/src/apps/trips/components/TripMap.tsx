import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { TripItemRecord } from "../types";

interface Props {
  centerLat: number;
  centerLon: number;
  items: TripItemRecord[];
  routeGeometry?: [number, number][] | null;
  height?: number;
}

const CAT_COLOR: Record<string, string> = {
  sports: "#10b981",
  museum: "#a78bfa",
  dining: "#f59e0b",
  hotel: "#38bdf8",
  flight: "#f472b6",
  attraction: "#22d3ee",
  event: "#fb7185",
};

function esc(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export const TripMap: React.FC<Props> = ({
  centerLat,
  centerLon,
  items,
  routeGeometry,
  height = 420,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileGroupRef = useRef<L.LayerGroup | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const [basemap, setBasemap] = useState<"streets" | "dark" | "satellite">("streets");

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const map = L.map(el, {
      center: [centerLat, centerLon],
      zoom: 12,
      zoomControl: true,
    });
    const tileGroup = L.layerGroup().addTo(map);
    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    tileGroupRef.current = tileGroup;
    layerRef.current = group;

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            map.invalidateSize({ animate: false });
          })
        : null;
    observer?.observe(el);

    const rafId = requestAnimationFrame(() => {
      map.invalidateSize({ animate: false });
    });
    const timerId = window.setTimeout(() => {
      map.invalidateSize({ animate: false });
    }, 150);

    return () => {
      cancelAnimationFrame(rafId);
      window.clearTimeout(timerId);
      observer?.disconnect();
      map.remove();
      mapRef.current = null;
      tileGroupRef.current = null;
      layerRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const tileGroup = tileGroupRef.current;
    if (!tileGroup) return;
    tileGroup.clearLayers();

    if (basemap === "streets") {
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        keepBuffer: 4,
        updateWhenIdle: false,
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(tileGroup);
    } else if (basemap === "dark") {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
          keepBuffer: 4,
          updateWhenIdle: false,
          attribution: "Tiles &copy; Esri",
        }
      ).addTo(tileGroup);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 16,
          keepBuffer: 4,
          updateWhenIdle: false,
          opacity: 0.85,
        }
      ).addTo(tileGroup);
    } else {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 17,
          keepBuffer: 4,
          updateWhenIdle: false,
          attribution: "Imagery &copy; Esri",
        }
      ).addTo(tileGroup);
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 17,
          keepBuffer: 4,
          updateWhenIdle: false,
          opacity: 0.85,
        }
      ).addTo(tileGroup);
    }
  }, [basemap]);

  useEffect(() => {
    const map = mapRef.current;
    const group = layerRef.current;
    if (!map || !group) return;
    group.clearLayers();

    if (routeGeometry && routeGeometry.length >= 2) {
      L.polyline(routeGeometry, {
        color: "#38bdf8",
        weight: 3.5,
        opacity: 0.8,
        dashArray: "6 5",
      }).addTo(group);
    }

    const bounds: [number, number][] = [];
    const geoItems = items.filter((it) => it.lat != null && it.lon != null);
    geoItems.forEach((it, idx) => {
      const lat = Number(it.lat);
      const lon = Number(it.lon);
      bounds.push([lat, lon]);
      const bg = CAT_COLOR[it.category] || "#22d3ee";
      const icon = L.divIcon({
        className: "tripdesk-marker",
        html: `<div style="background:${bg};color:#020617;border:2px solid #f8fafc;width:24px;height:24px;border-radius:9999px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:800;box-shadow:0 2px 6px rgba(0,0,0,0.45);">${idx + 1}</div>`,
        iconSize: [24, 24],
        iconAnchor: [12, 12],
      });
      const marker = L.marker([lat, lon], { icon });
      marker.bindPopup(
        `<div style="font-family:system-ui,sans-serif;font-size:12px;color:#0f172a;min-width:160px;">
          <strong>#${idx + 1} ${esc(it.title)}</strong><br/>
          <span style="color:#475569;text-transform:uppercase;font-size:10px;">${esc(it.category)}${it.start_time ? ` · ${esc(it.start_time)}` : ""}</span><br/>
          ${it.venue_name ? `<span>${esc(it.venue_name)}</span>` : ""}
        </div>`
      );
      marker.addTo(group);
    });

    map.invalidateSize({ animate: false });
    if (bounds.length >= 2) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14, animate: false });
    } else if (bounds.length === 1) {
      map.setView(bounds[0], 13, { animate: false });
    } else {
      map.setView([centerLat, centerLon], 12, { animate: false });
    }
  }, [centerLat, centerLon, items, routeGeometry]);

  return (
    <div className="relative">
      <div className="absolute top-2.5 right-2.5 z-[500] inline-flex rounded-lg bg-slate-950/90 border border-slate-700/80 p-0.5 text-[10.5px] shadow-lg backdrop-blur-sm">
        {(
          [
            ["streets", "Streets"],
            ["dark", "Dark"],
            ["satellite", "Satellite"],
          ] as const
        ).map(([mode, label]) => (
          <button
            key={mode}
            type="button"
            onClick={() => setBasemap(mode)}
            className={`px-2 py-1 rounded-md font-semibold transition-colors ${
              basemap === mode
                ? "bg-sky-500 text-slate-950"
                : "text-slate-300 hover:text-white hover:bg-slate-800/80"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      <div
        ref={containerRef}
        style={{ height: `${height}px`, width: "100%" }}
        className="rounded-xl overflow-hidden border border-slate-800 bg-slate-950"
      />
    </div>
  );
};
