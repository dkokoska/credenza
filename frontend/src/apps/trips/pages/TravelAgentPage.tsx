import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  Lightbulb,
  MessageSquarePlus,
  Mic,
  Play,
  Plus,
  Send,
  Sparkles,
  Star,
  Trash2,
} from "lucide-react";
import { LiveVoicePanel } from "../../../core/components/LiveVoicePanel";
import { tripsApi } from "../api";
import type {
  TripAgentMessageRecord,
  TripAgentSuggestedStop,
  TripAgentThreadSummary,
  TripSummaryRecord,
} from "../types";

interface Props {
  activeTrip: TripSummaryRecord | null;
  onTripMutated: () => void;
  onTripCreated: (tripId: number) => void;
}

const SAMPLE_PROMPTS = [
  {
    id: "ballpark_museums",
    tag: "Sports + Culture",
    title: "Plan a Ballpark & Museums Weekend",
    build: (tr: TripSummaryRecord | null) =>
      tr
        ? `Check MLB/sports games and top museums in ${tr.destination_city}, ${tr.destination_state} between ${tr.start_date} and ${tr.end_date}, factor in the weather forecast, and design a well-paced neighborhood plan with dinner spots near the stadium.`
        : "Plan a 3-day Boston trip centered around a Red Sox game at Fenway Park, the Museum of Fine Arts, and North End Italian dining.",
  },
  {
    id: "games_on_dates",
    tag: "Live Sports Hunt",
    title: "What Games or Concerts Overlap My Dates?",
    build: (tr: TripSummaryRecord | null) =>
      tr
        ? `Search all MLB, NBA, NHL, NFL, MLS games and live concerts in ${tr.destination_city} from ${tr.start_date} to ${tr.end_date}. Rank the best options and suggest pre-game dining nearby.`
        : "Find all MLB games happening next weekend in Chicago and New York, and recommend the best single matchup to attend.",
  },
  {
    id: "optimize_trip",
    tag: "Route Optimization",
    title: "Audit & Optimize My Itinerary Route",
    build: (tr: TripSummaryRecord | null) =>
      tr
        ? `Inspect my active trip #${tr.id} (${tr.name}), check driving distances between stops, optimize Day 1 and Day 2 routes to cut backtracking, and summarize my daily walking/driving flow.`
        : "Review my active itinerary and suggest how to group stops by neighborhood to minimize cross-town transit.",
  },
  {
    id: "rain_backup",
    tag: "Weather Pivot",
    title: "Check Weather & Build a Rain-Day Backup",
    build: (tr: TripSummaryRecord | null) =>
      tr
        ? `Fetch the weather forecast for ${tr.destination_city} (${tr.start_date} to ${tr.end_date}) and suggest great indoor museums, food halls, and attractions in case of rain.`
        : "Check weather for Chicago next weekend and recommend an indoor museum & food backup plan.",
  },
  {
    id: "mlb_roadtrip",
    tag: "Road Trip",
    title: "2-City Midwest MLB Ballpark Road Trip",
    build: () =>
      "Find overlapping MLB home games between Chicago, Milwaukee, and Cleveland next week, calculate real driving times between those cities, and sketch a 4-day multi-ballpark road trip.",
  },
  {
    id: "budget_pack",
    tag: "Logistics",
    title: "Budget Check & Smart Packing Audit",
    build: (tr: TripSummaryRecord | null) =>
      tr
        ? `Look at trip #${tr.id} (${tr.name}), check weather and stadium/museum rules, tell me if my $${tr.budget_usd} budget looks realistic, and add any missing essentials to my packing list.`
        : "Audit my trip budget for 3 days in a major U.S. city with 1 ballgame, 2 museums, and dining.",
  },
];

export const TravelAgentPage: React.FC<Props> = ({ activeTrip, onTripMutated, onTripCreated }) => {
  const [threads, setThreads] = useState<TripAgentThreadSummary[]>([]);
  const [activeThreadId, setActiveThreadId] = useState<number | null>(null);
  const [messages, setMessages] = useState<TripAgentMessageRecord[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [expandedTraces, setExpandedTraces] = useState<Record<number, boolean>>({});
  const [targetDay, setTargetDay] = useState(1);
  const [addedStops, setAddedStops] = useState<Record<string, boolean>>({});
  const [creatingMsgId, setCreatingMsgId] = useState<number | null>(null);
  const [createdByMsg, setCreatedByMsg] = useState<Record<number, { id: number; name: string; itemCount: number }>>({});
  const [showLiveVoice, setShowLiveVoice] = useState(false);

  const reqSeqRef = useRef(0);
  const endRef = useRef<HTMLDivElement>(null);

  const refreshThreads = useCallback(async () => {
    try {
      const list = await tripsApi.listAgentThreads();
      setThreads(list);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    void refreshThreads();
  }, [refreshThreads]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  const handleSelectThread = async (tid: number) => {
    const seq = ++reqSeqRef.current;
    setActiveThreadId(tid);
    setErr(null);
    try {
      const det = await tripsApi.getAgentThread(tid);
      if (seq === reqSeqRef.current) setMessages(det.messages);
    } catch (e) {
      if (seq === reqSeqRef.current) setErr(e instanceof Error ? e.message : "Could not load thread");
    }
  };

  const handleSend = async (override?: string) => {
    const clean = (override ?? draft).trim();
    if (!clean || sending) return;
    const seq = ++reqSeqRef.current;
    setSending(true);
    setErr(null);
    if (!override) setDraft("");

    const optMsg: TripAgentMessageRecord = {
      id: -Date.now(),
      thread_id: activeThreadId ?? 0,
      role: "user",
      content: clean,
      tool_steps: [],
      suggested_stops: [],
      model: "",
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optMsg]);

    try {
      const res = await tripsApi.chatWithAgent({
        message: clean,
        thread_id: activeThreadId,
        trip_id: activeTrip?.id ?? null,
      });
      if (seq !== reqSeqRef.current) return;
      setActiveThreadId(res.thread.id);
      const det = await tripsApi.getAgentThread(res.thread.id);
      if (seq !== reqSeqRef.current) return;
      setMessages(det.messages);
      await refreshThreads();
      if (
        res.message.tool_steps.some(
          (s) =>
            s.status === "ok" &&
            (s.tool === "add_itinerary_stop" ||
              s.tool === "add_expense_or_packing_item" ||
              s.tool === "optimize_itinerary_day" ||
              s.tool === "create_trip_with_itinerary")
        )
      ) {
        onTripMutated();
      }
    } catch (e) {
      if (seq === reqSeqRef.current) {
        setErr(e instanceof Error ? e.message : "Travel agent request failed");
        setMessages((prev) => prev.filter((m) => m.id !== optMsg.id));
      }
    } finally {
      if (seq === reqSeqRef.current) setSending(false);
    }
  };

  const handleAddSuggestedStop = async (st: TripAgentSuggestedStop, key: string) => {
    if (!activeTrip) return;
    try {
      await tripsApi.addItem(activeTrip.id, {
        day_number: targetDay,
        category: st.category || "attraction",
        title: st.title,
        venue_name: st.venue_name,
        address: st.address,
        lat: st.lat ?? undefined,
        lon: st.lon ?? undefined,
        external_url: st.external_url,
        notes: [st.source, st.date].filter(Boolean).join(" · "),
      });
      setAddedStops((prev) => ({ ...prev, [key]: true }));
      onTripMutated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not add suggested stop");
    }
  };

  const handleCreateTripFromMessage = async (msgId: number) => {
    if (creatingMsgId !== null || msgId <= 0) return;
    setCreatingMsgId(msgId);
    setErr(null);
    try {
      const det = await tripsApi.createTripFromAgentMessage(msgId);
      setCreatedByMsg((prev) => ({
        ...prev,
        [msgId]: { id: det.trip.id, name: det.trip.name, itemCount: det.items.length },
      }));
      onTripCreated(det.trip.id);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not build trip from agent response");
    } finally {
      setCreatingMsgId(null);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <aside className="lg:col-span-3 bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-3 text-xs">
        <button
          type="button"
          onClick={() => {
            ++reqSeqRef.current;
            setActiveThreadId(null);
            setMessages([]);
            setErr(null);
          }}
          className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold"
        >
          <MessageSquarePlus className="w-4 h-4" />
          New Trip Chat
        </button>

        {activeTrip && (
          <div className="p-2.5 rounded-lg bg-slate-900/75 border border-slate-800 text-[11px] space-y-1">
            <div className="text-slate-400">Active Trip Context:</div>
            <div className="font-semibold text-sky-200 truncate">{activeTrip.name}</div>
            <div className="text-slate-500">
              {activeTrip.destination_city}, {activeTrip.destination_state} · {activeTrip.start_date}
            </div>
            <div className="pt-1 flex items-center gap-1.5">
              <span>Quick-add stops to:</span>
              <select
                value={targetDay}
                onChange={(e) => setTargetDay(Number(e.target.value))}
                className="px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-100"
              >
                {[1, 2, 3, 4, 5, 6, 7].map((d) => (
                  <option key={d} value={d}>
                    Day {d}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="text-[10px] uppercase tracking-wider font-semibold text-slate-400 px-1">
            Saved Chats ({threads.length})
          </div>
          <div className="space-y-1 max-h-[380px] overflow-y-auto">
            {threads.map((t) => (
              <div
                key={t.id}
                onClick={() => void handleSelectThread(t.id)}
                className={`group flex items-center justify-between gap-1.5 px-2.5 py-2 rounded-lg border cursor-pointer ${
                  t.id === activeThreadId
                    ? "bg-sky-500/15 border-sky-500/45 text-sky-100"
                    : "bg-slate-900/60 hover:bg-slate-900 border-slate-800 text-slate-300"
                }`}
              >
                <div className="min-w-0">
                  <div className="font-medium truncate text-[11.5px]">{t.title}</div>
                  <div className="text-[9.5px] text-slate-500">{t.message_count} msgs</div>
                </div>
                <button
                  type="button"
                  onClick={async (e) => {
                    e.stopPropagation();
                    await tripsApi.deleteAgentThread(t.id);
                    if (activeThreadId === t.id) {
                      setActiveThreadId(null);
                      setMessages([]);
                    }
                    await refreshThreads();
                  }}
                  className="p-1 text-slate-500 hover:text-rose-300"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      </aside>

      <section className="lg:col-span-9 bg-[#0d1424] border border-slate-800 rounded-xl flex flex-col min-h-[620px] max-h-[78vh]">
        <div className="px-4 py-3 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2">
            <Bot className="w-5 h-5 text-sky-400" />
            <div>
              <div className="font-bold text-slate-100">Wayfinder AI Travel &amp; Sports Concierge</div>
              <div className="text-[10.5px] text-slate-400">
                Wired to live MLB/MiLB/ESPN/Live Shows, Google Places / OSM, OSRM routing, Open-Meteo weather &amp; your itinerary DB
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setShowLiveVoice((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-[11px] font-semibold transition ${
              showLiveVoice
                ? "bg-cyan-500/20 border-cyan-500/45 text-cyan-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-cyan-200"
            }`}
          >
            <Mic className="w-3.5 h-3.5" />
            {showLiveVoice ? "Hide Live Voice" : "Live Voice (Gemini 4 Live)"}
          </button>
        </div>

        {showLiveVoice && (
          <div className="p-3 border-b border-slate-800 bg-slate-950/50">
            <LiveVoicePanel
              app="trips"
              tripId={activeTrip?.id ?? null}
              onDataMutated={onTripMutated}
              onTranscriptSaved={async ({ thread_id }) => {
                await refreshThreads();
                await handleSelectThread(thread_id);
              }}
              onClose={() => setShowLiveVoice(false)}
            />
          </div>
        )}

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.length === 0 ? (
            <div className="space-y-4">
              <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-3.5 text-xs flex items-center gap-2 text-sky-200">
                <Lightbulb className="w-4 h-4 text-amber-300 shrink-0" />
                <span>Pick a sample prompt below to let the Travel Agent plan around your live trip dates, sports schedules, and weather.</span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                {SAMPLE_PROMPTS.map((sp) => (
                  <div key={sp.id} className="bg-slate-900/65 border border-slate-800 rounded-xl p-3 flex flex-col justify-between gap-2.5">
                    <div>
                      <span className="px-1.5 py-0.5 rounded bg-sky-500/15 border border-sky-500/35 text-sky-200 text-[9.5px] font-bold">
                        {sp.tag}
                      </span>
                      <div className="font-bold text-slate-100 text-[13px] mt-1">{sp.title}</div>
                      <div className="text-[11px] text-slate-400 mt-1 line-clamp-2">{sp.build(activeTrip)}</div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={sending}
                        onClick={() => void handleSend(sp.build(activeTrip))}
                        className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold text-[11px]"
                      >
                        <Play className="w-3.5 h-3.5" />
                        Run Prompt
                      </button>
                      <button
                        type="button"
                        onClick={() => setDraft(sp.build(activeTrip))}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 text-slate-200 text-[11px]"
                      >
                        Load
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="flex justify-end">
                  <div className="max-w-[82%] bg-sky-500/15 border border-sky-500/40 rounded-xl px-3.5 py-2.5 text-xs text-sky-50 whitespace-pre-wrap">
                    {m.content}
                  </div>
                </div>
              ) : (
                <div key={m.id} className="bg-slate-900/65 border border-slate-800 rounded-xl p-4 space-y-3 text-xs">
                  {m.tool_steps.length > 0 && (
                    <div className="bg-slate-950/75 border border-slate-800 rounded-lg text-[11px]">
                      <button
                        type="button"
                        onClick={() => setExpandedTraces((p) => ({ ...p, [m.id]: !p[m.id] }))}
                        className="w-full px-3 py-1.5 flex items-center justify-between text-slate-300"
                      >
                        <span className="inline-flex items-center gap-1.5">
                          <Cpu className="w-3.5 h-3.5 text-cyan-400" />
                          Executed {m.tool_steps.length} live data/route tool call{m.tool_steps.length === 1 ? "" : "s"}
                        </span>
                        {expandedTraces[m.id] ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                      </button>
                      {expandedTraces[m.id] && (
                        <div className="px-3 pb-2 pt-1 border-t border-slate-800 space-y-1">
                          {m.tool_steps.map((st, idx) => (
                            <div key={idx} className="flex items-center justify-between gap-2 text-[10.5px]">
                              <span className="truncate">
                                <code className="text-sky-300 mr-1.5">{st.tool}</code>
                                <span className="text-slate-400">{st.summary}</span>
                              </span>
                              <span className="text-slate-500 tabular-nums">{st.duration_ms}ms</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  <div className="text-slate-200 whitespace-pre-wrap leading-relaxed">{m.content}</div>

                  {m.suggested_stops.length > 0 && activeTrip && (
                    <div className="pt-2 border-t border-slate-800 grid grid-cols-1 md:grid-cols-2 gap-2">
                      {m.suggested_stops.map((st, idx) => {
                        const k = `${m.id}-${idx}`;
                        return (
                          <div key={k} className="bg-slate-950/80 border border-slate-800 rounded-lg p-2.5 flex items-center justify-between gap-2">
                            <div className="min-w-0">
                              <div className="font-semibold text-slate-100 truncate">{st.title}</div>
                              <div className="text-[10px] text-slate-400 truncate">
                                {st.venue_name || st.address}
                                {st.rating ? (
                                  <span className="text-amber-300 ml-1 inline-flex items-center gap-0.5">
                                    <Star className="w-2.5 h-2.5 fill-amber-300" />
                                    {st.rating}
                                  </span>
                                ) : null}
                              </div>
                            </div>
                            <button
                              type="button"
                              disabled={Boolean(addedStops[k])}
                              onClick={() => void handleAddSuggestedStop(st, k)}
                              className="px-2 py-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 text-[10px] font-semibold shrink-0 disabled:opacity-50"
                            >
                              <Plus className="w-3 h-3 inline mr-0.5" />
                              {addedStops[k] ? `Added D${targetDay}` : `Add D${targetDay}`}
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {m.id > 0 && (
                    <div className="pt-2.5 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-2">
                      {createdByMsg[m.id] ? (
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <span className="inline-flex items-center gap-1 text-emerald-300 font-semibold">
                            <Check className="w-3.5 h-3.5" />
                            Created trip ({createdByMsg[m.id].itemCount} stops)
                          </span>
                          <button
                            type="button"
                            onClick={() => onTripCreated(createdByMsg[m.id].id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/45 text-sky-200 font-semibold"
                          >
                            Open {createdByMsg[m.id].name}
                            <ArrowRight className="w-3 h-3" />
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={creatingMsgId !== null}
                          onClick={() => void handleCreateTripFromMessage(m.id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-semibold text-[11px] disabled:opacity-55"
                        >
                          <Sparkles className="w-3.5 h-3.5" />
                          {creatingMsgId === m.id ? "Building New Trip..." : "Create New Trip from This Plan"}
                        </button>
                      )}
                      <span className="text-[10px] text-slate-500">
                        Extracts stops, coordinates, budget &amp; packing list into a new trip
                      </span>
                    </div>
                  )}
                </div>
              )
            )
          )}

          {sending && (
            <div className="bg-slate-900/70 border border-sky-500/30 rounded-xl p-3 text-xs text-sky-200 flex items-center gap-2">
              <Bot className="w-4 h-4 animate-pulse" />
              <span>Checking schedules, Google Places / OSM, weather &amp; OSRM routes...</span>
            </div>
          )}
          {err && <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">{err}</div>}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend();
          }}
          className="p-3 border-t border-slate-800 flex items-end gap-2 bg-slate-950/60 rounded-b-xl"
        >
          <textarea
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder="Ask Wayfinder Agent to find ballgames, museums, optimize a day route, or build a weekend plan..."
            className="flex-1 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-100 resize-none"
          />
          <button
            type="submit"
            disabled={sending || !draft.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs disabled:opacity-50"
          >
            <Send className="w-3.5 h-3.5" />
            Send
          </button>
        </form>
      </section>
    </div>
  );
};
