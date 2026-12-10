import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { MapPin } from "lucide-react";
import { photoThumbUrl, photosApi } from "../api";
import type { PhotoItem } from "../types";

interface Props {
  onOpenLightbox: (id: number) => void;
}

export const PhotoWorldMapView: React.FC<Props> = ({ onOpenLightbox }) => {
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapObjRef = useRef<L.Map | null>(null);
  const [items, setItems] = useState<PhotoItem[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    photosApi
      .listItems({ has_gps: true, limit: 500 })
      .then((res) => setItems(res.items))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    const el = mapElRef.current;
    if (!el) return;
    if (!mapObjRef.current) {
      const m = L.map(el, { zoomControl: true, attributionControl: false }).setView([39.5, -98.35], 4);
      L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
        maxZoom: 18,
      }).addTo(m);
      mapObjRef.current = m;
    }
    const map = mapObjRef.current;
    const layer = L.layerGroup().addTo(map);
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
      container.innerHTML = `
        <div style="font-size:11px;font-weight:700;color:#0f172a;margin-bottom:4px;">${
          it.location_label || it.filename
        }</div>
        <img src="${photoThumbUrl(it.id, "sm", it.thumb_version)}" style="width:100%;height:96px;object-fit:cover;border-radius:6px;display:block;margin-bottom:4px;" />
        <div style="font-size:10px;color:#334155;">${it.captured_date} · Click to inspect</div>
      `;
      container.onclick = () => onOpenLightbox(it.id);
      marker.bindPopup(container);
    }

    if (bounds.length > 0) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 12 });
    }

    return () => {
      layer.remove();
    };
  }, [items, onOpenLightbox]);

  useEffect(() => {
    return () => {
      mapObjRef.current?.remove();
      mapObjRef.current = null;
    };
  }, []);

  return (
    <div className="flex-1 min-h-0 flex flex-col gap-2">
      <div className="flex items-center justify-between px-3 py-2 rounded-xl border border-slate-800 bg-[#0d1424] text-xs">
        <div className="flex items-center gap-2 font-semibold text-slate-200">
          <MapPin className="w-4 h-4 text-rose-400" />
          Geotagged Photo Atlas ({loading ? "Loading..." : `${items.length} shot(s) mapped offline`})
        </div>
        <span className="text-[11px] text-slate-400">
          Reverse-geocoded offline from EXIF &amp; Takeout GPS sidecars
        </span>
      </div>
      <div
        ref={mapElRef}
        className="flex-1 min-h-[380px] rounded-xl border border-slate-800 overflow-hidden bg-slate-950"
      />
    </div>
  );
};
