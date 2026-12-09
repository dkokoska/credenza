import React, { useEffect, useRef, useState } from "react";
import { ExternalLink, MapPin, Plus, Search, Star } from "lucide-react";
import { tripsApi } from "../api";
import type { PlaceItem, PlacesSearchResponse, TripSummaryRecord, UsCityItem } from "../types";

interface Props {
  activeTrip: TripSummaryRecord | null;
  usCities: UsCityItem[];
  onAddedToTrip: () => void;
}

const CATEGORIES = [
  { id: "museum", label: "Museums & Art" },
  { id: "attraction", label: "Top Attractions" },
  { id: "dining", label: "Dining & Food" },
  { id: "nightlife", label: "Breweries & Bars" },
  { id: "park", label: "Parks & Waterfront" },
  { id: "coffee", label: "Coffee & Bakeries" },
  { id: "hotel", label: "Hotels" },
];

export const ExplorePlacesPage: React.FC<Props> = ({ activeTrip, usCities, onAddedToTrip }) => {
  const [city, setCity] = useState(activeTrip?.destination_city || "Chicago");
  const [stateCode, setStateCode] = useState(activeTrip?.destination_state || "IL");
  const [category, setCategory] = useState("museum");
  const [query, setQuery] = useState("");
  const [targetDay, setTargetDay] = useState(1);

  const [res, setRes] = useState<PlacesSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const reqSeqRef = useRef(0);

  useEffect(() => {
    if (activeTrip) {
      setCity(activeTrip.destination_city);
      setStateCode(activeTrip.destination_state);
    }
  }, [activeTrip]);

  const handleSearch = async (force = false) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setErr(null);
    try {
      const cityMeta = usCities.find(
        (c) => c.city.toLowerCase() === city.toLowerCase()
      );
      const data = await tripsApi.searchPlaces({
        city,
        state: stateCode,
        lat: cityMeta?.lat,
        lon: cityMeta?.lon,
        category,
        query: query.trim(),
        force,
      });
      if (seq === reqSeqRef.current) {
        setRes(data);
      }
    } catch (e) {
      if (seq === reqSeqRef.current) {
        setErr(e instanceof Error ? e.message : "Could not search places");
      }
    } finally {
      if (seq === reqSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    void handleSearch(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city, category]);

  const handleAddPlace = async (p: PlaceItem) => {
    if (!activeTrip) return;
    const mappedCat =
      category === "museum" || category === "dining" || category === "hotel"
        ? category
        : "attraction";
    try {
      await tripsApi.addItem(activeTrip.id, {
        day_number: targetDay,
        category: mappedCat,
        title: p.name,
        venue_name: p.name,
        address: p.address,
        lat: p.lat,
        lon: p.lon,
        external_url: p.maps_url || p.website,
        notes: [p.rating ? `Rated ${p.rating}★` : "", p.hours_summary].filter(Boolean).join(" · "),
      });
      setAddedIds((prev) => ({ ...prev, [p.place_id]: true }));
      onAddedToTrip();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not add place");
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <MapPin className="w-4 h-4 text-violet-400" />
              U.S. Museums, Attractions &amp; Dining Explorer
            </h2>
            <p className="text-[11px] text-slate-400">
              Uses Google Places API (New) when configured for ratings/hours/price tiers, or OpenStreetMap Overpass automatically.
            </p>
          </div>
          {res && (
            <span className="px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-[11px] text-cyan-300">
              Source: {res.source_used}
            </span>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          {CATEGORIES.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setCategory(c.id)}
              className={`px-3 py-1 rounded-lg border font-semibold transition ${
                category === c.id
                  ? "bg-violet-500/20 border-violet-400 text-violet-200"
                  : "bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200"
              }`}
            >
              {c.label}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSearch(true);
          }}
          className="grid grid-cols-1 sm:grid-cols-6 gap-2.5"
        >
          <select
            value={`${city}|${stateCode}`}
            onChange={(e) => {
              const [c, s] = e.target.value.split("|");
              setCity(c);
              setStateCode(s);
            }}
            className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          >
            {usCities.map((c) => (
              <option key={`${c.city}-${c.state}`} value={`${c.city}|${c.state}`}>
                {c.city}, {c.state}
              </option>
            ))}
          </select>

          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter keyword (e.g. Italian Beef, Science, Rooftop)..."
            className="sm:col-span-2 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />

          <select
            value={targetDay}
            onChange={(e) => setTargetDay(Number(e.target.value))}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          >
            {[1, 2, 3, 4, 5, 6, 7].map((d) => (
              <option key={d} value={d}>
                Add to Day {d}
              </option>
            ))}
          </select>

          <button
            type="submit"
            disabled={loading}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-semibold disabled:opacity-50"
          >
            <Search className="w-3.5 h-3.5" />
            {loading ? "Searching..." : "Explore"}
          </button>
        </form>

        {err && <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{err}</div>}
        {res?.warnings && res.warnings.length > 0 && (
          <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
            {res.warnings.join(" | ")}
          </div>
        )}
      </div>

      {loading ? (
        <div className="py-10 text-center text-xs text-slate-400">Discovering {category} highlights in {city}...</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
          {(res?.places ?? []).map((p) => (
            <div
              key={p.place_id}
              className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5"
            >
              <div className="space-y-1.5">
                <div className="flex items-start justify-between gap-2">
                  <span className="px-2 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-violet-200 text-[10px] font-semibold">
                    {p.category}
                  </span>
                  {p.rating != null && (
                    <span className="inline-flex items-center gap-1 text-amber-300 font-bold text-[11px]">
                      <Star className="w-3 h-3 fill-amber-300" />
                      {p.rating.toFixed(1)}
                      {p.review_count ? (
                        <span className="text-slate-400 font-normal">({p.review_count})</span>
                      ) : null}
                    </span>
                  )}
                </div>

                <div className="font-bold text-slate-100 text-[13px] flex items-center gap-2">
                  <span>{p.name}</span>
                  {p.price_tier && <span className="text-emerald-300 text-[11px]">{p.price_tier}</span>}
                </div>
                {p.address && <div className="text-[11px] text-slate-400">{p.address}</div>}
                {p.summary && <p className="text-[11px] text-slate-300 leading-snug">{p.summary}</p>}
                {p.hours_summary && <div className="text-[10px] text-cyan-300">{p.hours_summary}</div>}
              </div>

              <div className="flex items-center gap-2 pt-1">
                {activeTrip && (
                  <button
                    type="button"
                    disabled={Boolean(addedIds[p.place_id])}
                    onClick={() => void handleAddPlace(p)}
                    className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px] disabled:opacity-60"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    {addedIds[p.place_id] ? `Added to Day ${targetDay}` : `Add to Day ${targetDay}`}
                  </button>
                )}
                {(p.maps_url || p.website) && (
                  <a
                    href={p.website || p.maps_url}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 inline-flex items-center gap-1 text-[11px]"
                  >
                    Details <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
