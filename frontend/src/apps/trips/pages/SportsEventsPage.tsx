import React, { useEffect, useRef, useState } from "react";
import { Calendar, ExternalLink, Plus, Search, Ticket } from "lucide-react";
import { tripsApi } from "../api";
import type { EventItem, EventsSearchResponse, TripSummaryRecord, UsCityItem } from "../types";

interface Props {
  activeTrip: TripSummaryRecord | null;
  usCities: UsCityItem[];
  onAddedToTrip: () => void;
}

export const SportsEventsPage: React.FC<Props> = ({ activeTrip, usCities, onAddedToTrip }) => {
  const [city, setCity] = useState(activeTrip?.destination_city || "Chicago");
  const [stateCode, setStateCode] = useState(activeTrip?.destination_state || "IL");
  const [startDate, setStartDate] = useState(() => {
    if (activeTrip?.start_date) return activeTrip.start_date;
    const d = new Date();
    return d.toISOString().slice(0, 10);
  });
  const [endDate, setEndDate] = useState(() => {
    if (activeTrip?.end_date) return activeTrip.end_date;
    const d = new Date();
    d.setDate(d.getDate() + 4);
    return d.toISOString().slice(0, 10);
  });
  const [catFilter, setCatFilter] = useState<string>("all");
  const [targetDay, setTargetDay] = useState<number>(1);

  const [res, setRes] = useState<EventsSearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [addedIds, setAddedIds] = useState<Record<string, boolean>>({});
  const reqSeqRef = useRef(0);

  useEffect(() => {
    if (activeTrip) {
      setCity(activeTrip.destination_city);
      setStateCode(activeTrip.destination_state);
      setStartDate(activeTrip.start_date);
      setEndDate(activeTrip.end_date);
    }
  }, [activeTrip]);

  const handleSearch = async (force = false) => {
    const seq = ++reqSeqRef.current;
    setLoading(true);
    setErr(null);
    try {
      const data = await tripsApi.searchEvents({
        city,
        state: city === "ALL" ? "" : stateCode,
        start_date: startDate,
        end_date: endDate,
        categories: catFilter === "all" ? undefined : catFilter.split(",").map((s) => s.trim()).filter(Boolean),
        force,
      });
      if (seq === reqSeqRef.current) {
        setRes(data);
      }
    } catch (e) {
      if (seq === reqSeqRef.current) {
        setErr(e instanceof Error ? e.message : "Could not load sports/events schedule");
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
  }, [city, startDate, endDate, catFilter]);

  const handleAddEvent = async (ev: EventItem) => {
    if (!activeTrip) return;
    const timePart = ev.start_time.includes("T") ? ev.start_time.split("T")[1].slice(0, 5) : "";
    const sportsLeagues = new Set(["MLB", "MiLB", "NBA", "WNBA", "NHL", "NFL", "MLS", "NWSL", "NCAA", "IndyCar", "NASCAR", "PGA"]);
    try {
      await tripsApi.addItem(activeTrip.id, {
        day_number: targetDay,
        category: sportsLeagues.has(ev.league) || ev.category.toLowerCase().includes("sport") ? "sports" : "event",
        title: ev.title,
        start_time: timePart,
        venue_name: ev.venue,
        address: `${ev.city}, ${ev.state}`.trim(),
        lat: ev.lat ?? undefined,
        lon: ev.lon ?? undefined,
        cost_usd: ev.price_min ?? 0,
        external_url: ev.url,
        notes: `${ev.source} · ${ev.date}`,
      });
      setAddedIds((prev) => ({ ...prev, [ev.event_id]: true }));
      onAddedToTrip();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to add event to trip");
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
              <Ticket className="w-4 h-4 text-emerald-400" />
              U.S. Ballpark, Pro Sports &amp; Live Events Finder
            </h2>
            <p className="text-[11px] text-slate-400">
              Combines official MLB &amp; Minor League Baseball schedules, ESPN Pro/College/Racing/Golf feeds, and Gemini live-web concerts, comedy &amp; museum exhibits.
            </p>
          </div>
          {res && (
            <span className="text-[11px] text-slate-400">
              Sources: <strong className="text-emerald-300">{res.sources_used.join(", ")}</strong>
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-6 gap-2.5">
          <select
            value={city === "ALL" ? "ALL" : `${city}|${stateCode}`}
            onChange={(e) => {
              if (e.target.value === "ALL") {
                setCity("ALL");
                setStateCode("");
              } else {
                const [c, s] = e.target.value.split("|");
                setCity(c);
                setStateCode(s);
              }
            }}
            className="sm:col-span-2 px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          >
            <option value="ALL">⚾ All 30 MLB Ballparks (Road-Trip Hunt)</option>
            {usCities.map((c) => (
              <option key={`${c.city}-${c.state}`} value={`${c.city}|${c.state}`}>
                {c.city}, {c.state}
              </option>
            ))}
          </select>

          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />

          <select
            value={catFilter}
            onChange={(e) => setCatFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          >
            <option value="all">All Sports &amp; Live Shows</option>
            <option value="MLB">MLB Baseball</option>
            <option value="MiLB">Minor League Baseball (MiLB)</option>
            <option value="NBA,WNBA">NBA / WNBA Basketball</option>
            <option value="NHL">NHL Hockey</option>
            <option value="NFL,NCAA FB">NFL / NCAA Football</option>
            <option value="MLS,NWSL">MLS / NWSL Soccer</option>
            <option value="NCAA">All NCAA College Sports</option>
            <option value="IndyCar,NASCAR,PGA">IndyCar / NASCAR / PGA</option>
            <option value="Music">Concerts &amp; Live Music</option>
            <option value="Comedy,Theater,Arts">Comedy, Theater &amp; Exhibits</option>
          </select>

          <button
            type="button"
            disabled={loading}
            onClick={() => void handleSearch(true)}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold disabled:opacity-50"
          >
            <Search className="w-3.5 h-3.5" />
            {loading ? "Searching..." : "Search"}
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          {activeTrip ? (
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-300">
              <span>Add games/shows to:</span>
              <strong className="text-sky-300">{activeTrip.name}</strong>
              <span>on Day</span>
              <select
                value={targetDay}
                onChange={(e) => setTargetDay(Number(e.target.value))}
                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
              >
                {[1, 2, 3, 4, 5, 6, 7].map((d) => (
                  <option key={d} value={d}>
                    Day {d}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <span />
          )}
          {res?.city_ticket_links && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-slate-400">Browse tickets:</span>
              {res.city_ticket_links.seatgeek && (
                <a
                  href={res.city_ticket_links.seatgeek}
                  target="_blank"
                  rel="noreferrer"
                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-200 inline-flex items-center gap-1"
                >
                  SeatGeek <ExternalLink className="w-2.5 h-2.5" />
                </a>
              )}
              {res.city_ticket_links.stubhub && (
                <a
                  href={res.city_ticket_links.stubhub}
                  target="_blank"
                  rel="noreferrer"
                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-violet-200 inline-flex items-center gap-1"
                >
                  StubHub <ExternalLink className="w-2.5 h-2.5" />
                </a>
              )}
            </div>
          )}
        </div>

        {err && <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-rose-300">{err}</div>}
        {res?.warnings && res.warnings.length > 0 && (
          <div className="p-2 rounded-lg bg-amber-500/10 border border-amber-500/35 text-amber-200 text-[11px]">
            {res.warnings.join(" | ")}
          </div>
        )}
      </div>

      {loading ? (
        <div className="py-10 text-center text-xs text-slate-400">Checking live schedules &amp; events...</div>
      ) : res && res.events.length === 0 ? (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-400">
          No games or shows matched {city === "ALL" ? "MLB ballparks" : city} between {startDate} and {endDate}. Try expanding your dates or switching to All 30 MLB Ballparks.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
          {(res?.events ?? []).map((ev) => (
            <div
              key={ev.event_id}
              className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 flex flex-col justify-between gap-2.5"
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-1.5">
                  <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/40 text-emerald-200 text-[10px] font-bold">
                    {ev.category}
                  </span>
                  <span className="text-[10px] text-slate-400 font-mono">{ev.source}</span>
                </div>
                <div className="font-bold text-slate-100 text-[13px]">{ev.title}</div>
                <div className="text-[11px] text-slate-300">
                  {ev.venue} · {ev.city}{ev.state ? `, ${ev.state}` : ""}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[11px] text-cyan-300">
                  <span className="inline-flex items-center gap-1">
                    <Calendar className="w-3 h-3" />
                    {ev.date}
                  </span>
                  {ev.price_min != null && (
                    <span className="text-amber-300 font-semibold">
                      ${ev.price_min.toFixed(0)}
                      {ev.price_max && ev.price_max > ev.price_min ? `–$${ev.price_max.toFixed(0)}` : "+"}
                    </span>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                {activeTrip && (
                  <button
                    type="button"
                    disabled={Boolean(addedIds[ev.event_id])}
                    onClick={() => void handleAddEvent(ev)}
                    className="flex-1 min-w-[110px] inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px] disabled:opacity-60"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    {addedIds[ev.event_id] ? `Added to Day ${targetDay}` : `Add to Day ${targetDay}`}
                  </button>
                )}
                {ev.url && (
                  <a
                    href={ev.url}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200 inline-flex items-center gap-1 text-[10.5px]"
                  >
                    Info <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                {ev.ticket_links?.seatgeek && (
                  <a
                    href={ev.ticket_links.seatgeek}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-200 inline-flex items-center gap-1 text-[10.5px]"
                  >
                    SeatGeek <ExternalLink className="w-3 h-3" />
                  </a>
                )}
                {ev.ticket_links?.stubhub && (
                  <a
                    href={ev.ticket_links.stubhub}
                    target="_blank"
                    rel="noreferrer"
                    className="px-2 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-violet-200 inline-flex items-center gap-1 text-[10.5px]"
                  >
                    StubHub <ExternalLink className="w-3 h-3" />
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
