import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { MapPin } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoItem } from "../types";

interface Props {
  onOpenLightbox: (id: number) => void;
}

type BasemapMode = "dark" | "streets" | "satellite";

function esc(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export const PhotoWorldMapView: React.FC<Props> = ({ onOpenLightbox }) => {
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapObjRef = useRef<L.Map | null>(null);
  const tileGroupRef = useRef<L.LayerGroup | null>(null);
  const markerLayerRef = useRef<L.LayerGroup | null>(null);
  const [items, setItems] = useState<PhotoItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [basemap, setBasemap] = useState<BasemapMode>("dark");

  useEffect(() => {
    setLoading(true);
    photosApi
      .listItems({ has_gps: true, limit: 500 })
      .then((res) => setItems(res.items))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const el = mapElRef.current;
    if (!el || mapObjRef.current) return;

    const map = L.map(el, { zoomControl: true, attributionControl: true }).setView(
      [39.5, -98.35],
      4
    );
    const tileGroup = L.layerGroup().addTo(map);
    const markerGroup = L.layerGroup().addTo(map);
    mapObjRef.current = map;
    tileGroupRef.current = tileGroup;
    markerLayerRef.current = markerGroup;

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
      mapObjRef.current = null;
      tileGroupRef.current = null;
      markerLayerRef.current = null;
    };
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
    } else if (basemap === "satellite") {
      L.tileLayer(
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        {
          maxZoom: 18,
          keepBuffer: 4,
          updateWhenIdle: false,
          attribution: "Tiles &copy; Esri",
        }
      ).addTo(tileGroup);
    } else {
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
    }
  }, [basemap]);

  useEffect(() => {
    const map = mapObjRef.current;
    const layer = markerLayerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    const bounds: [number, number][] = [];

    for (const it of items) {
      if (it.gps_lat == null || it.gps_lon == null) continue;
      const lat = Number(it.gps_lat);
      const lon = Number(it.gps_lon);
      bounds.push([lat, lon]);
      const marker = L.circleMarker([lat, lon], {
        radius: 7,
        color: "#fbbf24",
        weight: 2,
        fillColor: "#f43f5e",
        fillOpacity: 0.9,
      }).addTo(layer);

      const container = document.createElement("div");
      container.style.width = "170px";
      container.style.cursor = "pointer";
      container.innerHTML = `
        <div style="font-size:11px;font-weight:700;color:#0f172a;margin-bottom:4px;">${esc(
          it.location_label || it.filename
        )}</div>
        <img src="${photoThumbUrl(it.id, "sm", it.thumb_version)}" style="width:100%;height:96px;object-fit:cover;border-radius:6px;display:block;margin-bottom:4px;" />
        <div style="font-size:10px;color:#334155;">${esc(it.captured_date)} · Click to inspect</div>
      `;
      container.onclick = () => onOpenLightbox(it.id);
      marker.bindPopup(container);
    }

    if (bounds.length > 0) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 12 });
    }
  }, [items, onOpenLightbox]);

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl border border-slate-800 bg-[#0d1424] text-xs">
        <div className="flex items-center gap-2 font-semibold text-slate-200">
          <MapPin className="w-4 h-4 text-rose-400" />
          Geotagged Photo Atlas ({loading ? "Loading..." : `${items.length} shot(s) mapped offline`})
        </div>
        <div className="flex items-center gap-3">
          <span className="hidden md:inline text-[11px] text-slate-400">
            Reverse-geocoded offline from EXIF &amp; Takeout GPS sidecars
          </span>
          <div className="inline-flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-[11px]">
            {(["dark", "streets", "satellite"] as BasemapMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setBasemap(mode)}
                className={`px-2 py-0.5 rounded-md font-semibold capitalize transition ${
                  basemap === mode
                    ? "bg-amber-500/25 text-amber-200"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div
        ref={mapElRef}
        className="flex-1 min-h-[380px] rounded-xl border border-slate-800 overflow-hidden bg-slate-950"
      />
    </div>
  );
};
