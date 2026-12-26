import React, { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Camera, Compass, Globe, Loader2, MapPin, X } from "lucide-react";
import { tripsApi } from "../api";

export interface FootprintPlace {
  id: string;
  label: string;
  lat: number;
  lon: number;
  region_code: string;
  photo_count: number;
  trip_ids: number[];
  trip_titles: string[];
  years: number[];
  sample_thumbs: string[];
  sources: string[];
}

export interface FootprintStateItem {
  code: string;
  name: string;
  lat: number;
  lon: number;
  visited: boolean;
  sources: string[];
  is_manual: boolean;
  years: number[];
}

export interface TravelFootprintResponse {
  stats: {
    us_states_visited: number;
    us_states_total: number;
    countries_visited: number;
    total_places: number;
    total_gps_photos: number;
    est_miles_traveled: number;
  };
  us_states: FootprintStateItem[];
  countries: Array<{ code: string; name: string; sources: string[]; photo_count: number; trip_count: number; is_manual: boolean }>;
  places: FootprintPlace[];
  by_year: Array<{ year: number; photos: number; trips: number; states_count: number; states: string[] }>;
}

const ThumbImg: React.FC<{ src: string }> = ({ src }) => {
  const [err, setErr] = useState(false);
  if (err) return null;
  return (
    <img
      src={src}
      alt="Location sample"
      loading="lazy"
      onError={() => setErr(true)}
      className="w-14 h-14 rounded-lg object-cover border border-slate-700"
    />
  );
};

interface Props {
  onOpenItinerary?: (tripId: number) => void;
}

export const TravelFootprintView: React.FC<Props> = ({ onOpenItinerary }) => {
  const [data, setData] = useState<TravelFootprintResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedPlace, setSelectedPlace] = useState<FootprintPlace | null>(null);
  const [togglingState, setTogglingState] = useState<string | null>(null);
  const mapElRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersRef = useRef<L.LayerGroup | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await tripsApi.getTravelFootprint();
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (!mapElRef.current || mapRef.current) return;
    const map = L.map(mapElRef.current, {
      center: [37.5, -96.0],
      zoom: 4,
      zoomControl: true,
    });
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png", {
      maxZoom: 18,
      attribution: "&copy; OSM &copy; CARTO",
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    mapRef.current = map;
    markersRef.current = layer;

    const raf = window.requestAnimationFrame(() => map.invalidateSize({ animate: false }));
    return () => {
      window.cancelAnimationFrame(raf);
      map.remove();
      mapRef.current = null;
      markersRef.current = null;
    };
  }, [loading]);

  useEffect(() => {
    const group = markersRef.current;
    const map = mapRef.current;
    if (!group || !map || !data) return;
    group.clearLayers();
    const bounds: L.LatLngExpression[] = [];
    for (const p of data.places) {
      if (!Number.isFinite(p.lat) || !Number.isFinite(p.lon)) continue;
      const radius = Math.min(18, Math.max(6, 5 + Math.sqrt(Math.max(1, p.photo_count)) * 0.9));
      const color = p.sources.includes("trip") ? "#f59e0b" : "#22d3ee";
      const m = L.circleMarker([p.lat, p.lon], {
        radius,
        color,
        weight: 1.5,
        fillColor: color,
        fillOpacity: 0.45,
      });
      m.on("click", () => setSelectedPlace(p));
      m.bindTooltip(`${p.label} (${p.photo_count} photos${p.trip_ids.length ? `, ${p.trip_ids.length} trip` : ""})`, {
        direction: "top",
      });
      m.addTo(group);
      bounds.push([p.lat, p.lon]);
    }
    if (bounds.length >= 2) {
      map.fitBounds(L.latLngBounds(bounds), { padding: [30, 30], maxZoom: 7 });
    }
  }, [data]);

  const handleToggleState = async (st: FootprintStateItem) => {
    setTogglingState(st.code);
    try {
      if (st.is_manual) {
        await tripsApi.deleteManualVisitedPlace(st.code);
      } else if (!st.visited) {
        await tripsApi.saveManualVisitedPlace({ code: st.code, kind: "us_state", name: st.name });
      }
      await load();
    } finally {
      setTogglingState(null);
    }
  };

  if (loading) {
    return (
      <div className="py-16 text-center text-xs text-slate-400">
        <Loader2 className="w-4 h-4 animate-spin inline mr-2" />
        Building Travel Footprint from Wayfinder &amp; Darkroom GPS…
      </div>
    );
  }

  if (!data) {
    return <div className="py-12 text-center text-xs text-slate-500">Could not load Travel Footprint.</div>;
  }

  const pct50 = Math.round((data.stats.us_states_visited / Math.max(1, data.stats.us_states_total)) * 100);

  return (
    <div className="space-y-4">
      {/* KPI strip */}
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[10px] uppercase text-slate-400 font-semibold">U.S. States</div>
          <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">
            {data.stats.us_states_visited} / {data.stats.us_states_total}
          </div>
          <div className="h-1 bg-slate-800 rounded-full mt-1.5 overflow-hidden">
            <div className="h-full bg-cyan-400" style={{ width: `${pct50}%` }} />
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Countries / Terr.</div>
          <div className="text-lg font-bold text-emerald-300 tabular-nums mt-0.5">{data.stats.countries_visited}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Places Mapped</div>
          <div className="text-lg font-bold text-amber-300 tabular-nums mt-0.5">{data.stats.total_places}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[10px] uppercase text-slate-400 font-semibold">GPS Photos</div>
          <div className="text-lg font-bold text-slate-100 tabular-nums mt-0.5">{data.stats.total_gps_photos.toLocaleString()}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[10px] uppercase text-slate-400 font-semibold">Est. Miles</div>
          <div className="text-lg font-bold text-violet-300 tabular-nums mt-0.5">{data.stats.est_miles_traveled.toLocaleString()}</div>
        </div>
      </div>

      {/* Map */}
      <div className="relative isolate z-0 rounded-xl border border-slate-800 overflow-hidden bg-slate-950 h-[360px]">
        <div ref={mapElRef} className="w-full h-full" />
        {selectedPlace && (
          <div className="absolute bottom-3 left-3 z-[400] max-w-sm rounded-xl border border-slate-700 bg-[#0b1120]/95 backdrop-blur p-3 space-y-2 shadow-xl">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-xs font-bold text-slate-100 flex items-center gap-1">
                  <MapPin className="w-3.5 h-3.5 text-cyan-400" />
                  {selectedPlace.label}
                </div>
                <div className="text-[10.5px] text-slate-400">
                  {selectedPlace.photo_count} GPS photos
                  {selectedPlace.years.length > 0 ? ` · ${selectedPlace.years.join(", ")}` : ""}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedPlace(null)}
                className="p-0.5 text-slate-400 hover:text-slate-100"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            {selectedPlace.sample_thumbs.length > 0 && (
              <div className="flex gap-1.5 flex-wrap">
                {selectedPlace.sample_thumbs.map((t) => (
                  <ThumbImg key={t} src={t} />
                ))}
              </div>
            )}
            <div className="flex flex-wrap gap-1.5">
              {selectedPlace.photo_count > 0 && (
                <a
                  href="#/photos/explore"
                  className="px-2 py-1 rounded bg-cyan-500/15 border border-cyan-500/35 text-cyan-200 text-[10.5px] font-semibold inline-flex items-center gap-1"
                >
                  <Camera className="w-3 h-3" />
                  Open in Darkroom
                </a>
              )}
              {selectedPlace.trip_ids[0] && onOpenItinerary && (
                <button
                  type="button"
                  onClick={() => onOpenItinerary(selectedPlace.trip_ids[0])}
                  className="px-2 py-1 rounded bg-amber-500/15 border border-amber-500/35 text-amber-200 text-[10.5px] font-semibold inline-flex items-center gap-1"
                >
                  <Compass className="w-3 h-3" />
                  Open Trip
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {/* 50-State Grid */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            50-State Ledger <span className="text-slate-500 font-normal">(click any state to toggle manual visit)</span>
          </h3>
          <div className="flex items-center gap-3 text-[10px] text-slate-400">
            <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-cyan-400" />Photos</span>
            <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-400" />Trip</span>
            <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-emerald-400" />Manual</span>
          </div>
        </div>
        <div className="grid grid-cols-6 sm:grid-cols-10 md:grid-cols-[repeat(13,minmax(0,1fr))] gap-1.5">
          {data.us_states.map((st) => {
            const bg = !st.visited
              ? "bg-slate-950/70 border-slate-800 text-slate-500 hover:border-slate-600"
              : st.sources.includes("trip")
              ? "bg-amber-500/20 border-amber-500/40 text-amber-200"
              : st.sources.includes("photo")
              ? "bg-cyan-500/20 border-cyan-500/40 text-cyan-200"
              : "bg-emerald-500/20 border-emerald-500/40 text-emerald-200";
            return (
              <button
                key={st.code}
                type="button"
                disabled={togglingState === st.code}
                onClick={() => void handleToggleState(st)}
                title={`${st.name}${st.visited ? ` (${st.sources.join(", ")})` : " — click to mark visited"}`}
                className={`px-1 py-1.5 rounded-lg border text-[11px] font-bold transition ${bg}`}
              >
                {st.code}
              </button>
            );
          })}
        </div>
      </div>

      {/* Countries & By Year */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200 flex items-center gap-1.5">
            <Globe className="w-3.5 h-3.5 text-emerald-400" />
            Countries &amp; Territories
          </h3>
          {data.countries.length === 0 ? (
            <div className="text-xs text-slate-500">No international GPS photos logged yet.</div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {data.countries.map((c) => (
                <span
                  key={c.code}
                  className="px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-200 text-[11px] font-semibold"
                >
                  {c.name} · {c.photo_count}
                </span>
              ))}
            </div>
          )}
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2.5">
          <h3 className="text-xs font-bold uppercase tracking-wider text-slate-200">Year-by-Year</h3>
          <div className="space-y-1.5 max-h-40 overflow-y-auto text-[11px]">
            {data.by_year.map((y) => (
              <div key={y.year} className="flex items-center justify-between gap-2 px-2 py-1 rounded bg-slate-950/60 border border-slate-800/80">
                <span className="font-mono font-bold text-slate-200">{y.year}</span>
                <span className="text-slate-400">
                  {y.photos} photos · {y.trips} trips · {y.states_count} states
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
