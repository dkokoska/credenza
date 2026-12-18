import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { TripIdeaRecord, TripSummaryRecord } from "../types";

interface Props {
  completedTrips: TripSummaryRecord[];
  bucketIdeas: TripIdeaRecord[];
  showBucketPins: boolean;
  selectedTripId?: number | null;
  onSelectTrip?: (tripId: number) => void;
  height?: number;
}

function esc(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export const BeenThereMap: React.FC<Props> = ({
  completedTrips,
  bucketIdeas,
  showBucketPins,
  selectedTripId = null,
  onSelectTrip,
  height = 330,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const tileGroupRef = useRef<L.LayerGroup | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);
  const [basemap, setBasemap] = useState<"dark" | "streets" | "satellite">("dark");

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const map = L.map(el, {
      center: [39.5, -98.35],
      zoom: 4,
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
  }, []);

  useEffect(() => {
    const tileGroup = tileGroupRef.current;
    if (!tileGroup) return;
    tileGroup.clearLayers();

    if (basemap === "streets") {
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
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

    const bounds: [number, number][] = [];

    if (showBucketPins) {
      for (const idea of bucketIdeas) {
        if (idea.priority === "visited" || idea.lat == null || idea.lon == null) continue;
        const pos: [number, number] = [idea.lat, idea.lon];
        bounds.push(pos);
        const icon = L.divIcon({
          className: "wayfinder-bucket-pin",
          html: `<div style="width:16px;height:16px;border-radius:4px;transform:rotate(45deg);background:#f59e0b;border:2px solid #0f172a;box-shadow:0 1px 6px rgba(0,0,0,0.65);"></div>`,
          iconSize: [16, 16],
          iconAnchor: [8, 8],
        });
        const m = L.marker(pos, { icon }).addTo(group);
        m.bindTooltip(
          `${esc(idea.destination_city)}${idea.destination_state ? `, ${esc(idea.destination_state)}` : ""} (Bucket List)`,
          { direction: "top", opacity: 0.92 }
        );
        m.bindPopup(
          `<div style="min-width:170px;color:#0f172a;font-family:sans-serif;font-size:12px;">
            <div style="font-size:10px;text-transform:uppercase;color:#b45309;font-weight:700;">Bucket List · ${esc(idea.priority === "next_up" ? "Next Up" : "Someday")}</div>
            <div style="font-weight:700;margin-top:2px;">${esc(idea.title)}</div>
            <div style="color:#475569;margin-top:2px;">${esc(idea.destination_city)}${idea.destination_state ? `, ${esc(idea.destination_state)}` : ""}</div>
            ${idea.target_season ? `<div style="color:#0369a1;margin-top:2px;">Best: ${esc(idea.target_season)}</div>` : ""}
          </div>`
        );
      }
    }

    for (const trip of completedTrips) {
      if (trip.dest_lat == null || trip.dest_lon == null) continue;
      const pos: [number, number] = [trip.dest_lat, trip.dest_lon];
      bounds.push(pos);
      const isSelected = selectedTripId === trip.id;
      const stars = trip.trip_rating ? `${"★".repeat(trip.trip_rating)}` : "✓";
      const icon = L.divIcon({
        className: "wayfinder-visited-pin",
        html: `<div style="width:${isSelected ? 30 : 24}px;height:${isSelected ? 30 : 24}px;border-radius:9999px;background:${isSelected ? "#38bdf8" : "#10b981"};color:#0f172a;font-weight:800;font-size:${trip.trip_rating ? 10 : 12}px;display:flex;align-items:center;justify-content:center;border:2.5px solid #f8fafc;box-shadow:0 2px 8px rgba(0,0,0,0.7);">${trip.trip_rating ? `${trip.trip_rating}★` : "✓"}</div>`,
        iconSize: [isSelected ? 30 : 24, isSelected ? 30 : 24],
        iconAnchor: [isSelected ? 15 : 12, isSelected ? 15 : 12],
      });
      const marker = L.marker(pos, { icon }).addTo(group);
      marker.bindTooltip(
        `${esc(trip.destination_city)}${trip.destination_state ? `, ${esc(trip.destination_state)}` : ""} · ${esc(trip.start_date.slice(0, 4))} ${stars}`,
        { direction: "top", opacity: 0.95 }
      );
      marker.bindPopup(
        `<div style="min-width:185px;color:#0f172a;font-family:sans-serif;font-size:12px;">
          <div style="font-size:10px;text-transform:uppercase;color:#047857;font-weight:700;">Visited · ${esc(trip.start_date.slice(0, 7))}</div>
          <div style="font-weight:700;margin-top:2px;">${esc(trip.name)}</div>
          <div style="color:#475569;margin-top:2px;">${esc(trip.destination_city)}${trip.destination_state ? `, ${esc(trip.destination_state)}` : ""}</div>
          ${trip.favorite_meal ? `<div style="margin-top:4px;color:#0f172a;"><strong>Fav meal:</strong> ${esc(trip.favorite_meal)}</div>` : ""}
        </div>`
      );
      if (onSelectTrip) {
        marker.on("click", () => onSelectTrip(trip.id));
      }
    }

    if (bounds.length >= 2) {
      map.fitBounds(bounds, { padding: [34, 34], maxZoom: 7 });
    } else if (bounds.length === 1) {
      map.setView(bounds[0], 6);
    } else {
      map.setView([39.5, -98.35], 4);
    }
  }, [completedTrips, bucketIdeas, showBucketPins, selectedTripId, onSelectTrip]);

  return (
    <div className="relative w-full rounded-xl overflow-hidden border border-slate-800 bg-slate-950" style={{ height }}>
      <div ref={containerRef} className="w-full h-full" />
      <div className="absolute top-2.5 right-2.5 z-[1000] flex items-center gap-1 bg-slate-950/90 border border-slate-700/80 rounded-lg p-1 backdrop-blur-sm">
        {(["dark", "streets", "satellite"] as const).map((b) => (
          <button
            key={b}
            type="button"
            onClick={() => setBasemap(b)}
            className={`px-2 py-0.5 rounded text-[11px] font-medium capitalize transition ${
              basemap === b
                ? "bg-emerald-500 text-slate-950 font-semibold"
                : "text-slate-300 hover:bg-slate-800"
            }`}
          >
            {b}
          </button>
        ))}
      </div>
      <div className="absolute bottom-2.5 left-2.5 z-[1000] flex items-center gap-2.5 bg-slate-950/90 border border-slate-800 rounded-lg px-2.5 py-1 text-[10.5px] text-slate-300 backdrop-blur-sm">
        <span className="inline-flex items-center gap-1">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 border border-white inline-block" />
          Been There ({completedTrips.length})
        </span>
        {showBucketPins && (
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm rotate-45 bg-amber-400 border border-slate-900 inline-block" />
            Bucket List
          </span>
        )}
      </div>
    </div>
  );
};
