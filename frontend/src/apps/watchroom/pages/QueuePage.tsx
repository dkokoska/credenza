import React, { useCallback, useEffect, useState } from "react";
import { Activity, Award, Bookmark, Play, Sparkles, Star, Trash2, Trophy, Tv } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { openStreamWindow, serviceBadgeCls, serviceLabel, serviceWebUrl, watchroomApi } from "../api";
import { GameCenterModal } from "../components/GameCenterModal";
import { WatchWrappedPanel } from "../components/WatchWrappedPanel";
import type { QueueItem, SubscriptionItem, TonightResponse, TvDeviceItem } from "../types";

function formatQueueDateOrYear(raw?: string | null): string | null {
  if (!raw) return null;
  if (/^\d{4}$/.test(raw.trim())) return raw.trim();
  const ts = Date.parse(raw);
  if (Number.isNaN(ts)) return raw;
  return new Date(ts).toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

interface Props {
  subscriptions: SubscriptionItem[];
  activeTv: TvDeviceItem | null;
  queueRevision: number;
  onOpenTitle: (source: string, mediaType: string, externalId: string) => void;
  onQueueChanged: () => void;
}

export const QueuePage: React.FC<Props> = ({
  subscriptions,
  activeTv,
  queueRevision,
  onOpenTitle,
  onQueueChanged,
}) => {
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [statusTab, setStatusTab] = useState<"all" | "watching" | "want" | "completed">("all");
  const [loading, setLoading] = useState(true);

  const [mood, setMood] = useState("");
  const [tonightService, setTonightService] = useState("all");
  const [tonightFormat, setTonightFormat] = useState("all");
  const [maxMinutes, setMaxMinutes] = useState<string>("");
  const [includeCuratedLists, setIncludeCuratedLists] = useState(true);
  const [tonightRes, setTonightRes] = useState<TonightResponse | null>(null);
  const [tonightLoading, setTonightLoading] = useState(false);
  const [tonightErr, setTonightErr] = useState<string | null>(null);
  const [tvStatus, setTvStatus] = useState<string | null>(null);
  const [selectedGame, setSelectedGame] = useState<{
    league: string;
    eventId: string;
  } | null>(null);
  const [wrappedOpen, setWrappedOpen] = useState(false);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const res = await watchroomApi.getQueue();
      setQueue(res);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue, queueRevision]);

  const handleStatusChange = async (item: QueueItem, status: string) => {
    await watchroomApi.updateQueue(item.id, { status });
    onQueueChanged();
  };

  const handleRate = async (item: QueueItem, rating: number) => {
    await watchroomApi.updateQueue(item.id, { user_rating: rating });
    onQueueChanged();
  };

  const handleDelete = async (id: number) => {
    await watchroomApi.deleteQueue(id);
    onQueueChanged();
  };

  const handleRecommendTonight = async (e: React.FormEvent) => {
    e.preventDefault();
    setTonightLoading(true);
    setTonightErr(null);
    try {
      const parsedMin = maxMinutes.trim() ? parseInt(maxMinutes, 10) : null;
      const res = await watchroomApi.recommendTonight({
        mood,
        max_runtime_min: parsedMin && !Number.isNaN(parsedMin) ? parsedMin : null,
        media_type: tonightFormat,
        service: tonightService,
        include_curated_lists: includeCuratedLists,
      });
      setTonightRes(res);
    } catch (e2) {
      setTonightErr(e2 instanceof Error ? e2.message : "Could not run Tonight Concierge");
    } finally {
      setTonightLoading(false);
    }
  };

  const resolveServiceId = (serviceName: string): string | null => {
    const low = (serviceName || "").toLowerCase();
    const found = subscriptions.find(
      (s) =>
        s.service_id === low ||
        s.name.toLowerCase() === low ||
        low.includes(s.service_id)
    );
    return found ? found.service_id : null;
  };

  const handleLaunchServiceOnTv = async (serviceName: string) => {
    if (!activeTv) {
      setTvStatus("Add a Fire TV or Google TV Streamer device in the TV Remotes tab first.");
      return;
    }
    const sid = resolveServiceId(serviceName);
    if (!sid) return;
    try {
      const res = await watchroomApi.launchTvApp(activeTv.id, sid);
      setTvStatus(res.message);
    } catch (e) {
      setTvStatus(e instanceof Error ? e.message : "Failed to launch TV app");
    }
  };

  const visible = statusTab === "all" ? queue : queue.filter((q) => q.status === statusTab);

  return (
    <div className="space-y-5">
      {/* Gemini Tonight Concierge */}
      <div className="bg-[#0d1424] border border-violet-500/30 rounded-xl p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-violet-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Gemini &ldquo;What Should I Watch Tonight?&rdquo; Concierge
              </h2>
              <p className="text-[11px] text-slate-400">
                Tailored picks filtered to your active subscriptions, watchlist queue, and mood
              </p>
            </div>
          </div>
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeCuratedLists}
              onChange={(e) => setIncludeCuratedLists(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900 text-violet-500"
            />
            <span>Include Curated Lists</span>
          </label>
        </div>

        <form onSubmit={handleRecommendTonight} className="grid grid-cols-1 md:grid-cols-12 gap-2 text-xs">
          <input
            type="text"
            value={mood}
            onChange={(e) => setMood(e.target.value)}
            placeholder="Mood or vibe (e.g. tense espionage thriller, smart 30-min comedy)..."
            className="md:col-span-5 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100 placeholder:text-slate-500"
          />
          <select
            value={tonightService}
            onChange={(e) => setTonightService(e.target.value)}
            className="md:col-span-2 px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">All Active Subs</option>
            {subscriptions.filter((s) => s.enabled).map((s) => (
              <option key={s.service_id} value={s.service_id}>
                {s.name}
              </option>
            ))}
          </select>
          <select
            value={tonightFormat}
            onChange={(e) => setTonightFormat(e.target.value)}
            className="md:col-span-2 px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">Series or Movie</option>
            <option value="tv">Series Only</option>
            <option value="movie">Movies Only</option>
          </select>
          <input
            type="number"
            min={15}
            max={240}
            value={maxMinutes}
            onChange={(e) => setMaxMinutes(e.target.value)}
            placeholder="Max min"
            className="md:col-span-1 px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-slate-100"
          />
          <button
            type="submit"
            disabled={tonightLoading}
            className="md:col-span-2 px-3 py-2 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-semibold disabled:opacity-50"
          >
            {tonightLoading ? "Curating..." : "Pick Tonight"}
          </button>
        </form>

        {tonightErr && <div className="text-xs text-rose-400">{tonightErr}</div>}
        {tvStatus && <div className="text-xs text-cyan-300">{tvStatus}</div>}

        {tonightRes && (
          <div className="space-y-3 pt-1">
            <div className="text-xs text-violet-200 font-medium">{tonightRes.mood_summary}</div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {tonightRes.picks.map((p, idx) => (
                <div
                  key={idx}
                  className="bg-slate-900/70 border border-slate-800 rounded-lg p-3 space-y-1.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100">{p.title}</span>
                    <div className="flex items-center gap-1.5">
                      <span className="px-2 py-0.5 rounded bg-violet-500/20 border border-violet-500/35 text-[10px] text-violet-200 font-semibold">
                        {p.service}
                      </span>
                      {resolveServiceId(p.service) && (
                        <button
                          type="button"
                          onClick={() =>
                            openStreamWindow(
                              serviceWebUrl(resolveServiceId(p.service)!, { title: p.title })
                            )
                          }
                          title={`Search & Play ${p.title} on ${p.service}`}
                          className="p-1 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200"
                        >
                          <Play className="w-3 h-3" />
                        </button>
                      )}
                      {activeTv && (
                        <button
                          type="button"
                          onClick={() => void handleLaunchServiceOnTv(p.service)}
                          title={`Open ${p.service} on TV`}
                          className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-cyan-300"
                        >
                          <Tv className="w-3 h-3" />
                        </button>
                      )}
                    </div>
                  </div>
                  <p className="text-slate-300 leading-snug">{p.pitch}</p>
                  <div className="text-[11px] text-slate-400">{p.why_it_fits}</div>
                  {p.time_commitment && (
                    <div className="text-[10px] text-slate-500">{p.time_commitment}</div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Watchlist Tabs */}
      <FolderTabShell
        accent="violet"
        ariaLabel="Queue status filter"
        activeTab={statusTab}
        onTabChange={(id) => setStatusTab(id as "all" | "watching" | "want" | "completed")}
        tabs={[
          { id: "all", label: "All", icon: <Bookmark className="w-3.5 h-3.5 text-violet-400" /> },
          { id: "watching", label: "Watching" },
          { id: "want", label: "Want" },
          { id: "completed", label: "Completed" },
        ]}
        rightSlot={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setWrappedOpen(true)}
              className="px-2.5 py-1 rounded-lg bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/35 text-violet-200 text-[11px] font-semibold inline-flex items-center gap-1 transition"
            >
              <Award className="w-3.5 h-3.5" />
              Wrapped &amp; $/mo
            </button>
            <span className="text-[11px] font-mono text-slate-400 tabular-nums">
              {visible.length} title{visible.length === 1 ? "" : "s"}
            </span>
          </div>
        }
      />

      {/* Queue List */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
        {visible.map((item) => {
          const isSports = item.media_type === "sports" || item.source === "espn";
          const [sportLeague, sportEventId] = isSports
            ? item.external_id.split(":")
            : ["", ""];
          const canOpenGameCenter = Boolean(
            isSports && sportLeague && sportEventId && sportLeague !== "indycar"
          );
          const openItem = () => {
            if (canOpenGameCenter) {
              setSelectedGame({ league: sportLeague, eventId: sportEventId });
            } else if (!isSports) {
              onOpenTitle(item.source, item.media_type, item.external_id);
            }
          };
          const sportsPlayUrl =
            isSports && item.notes && item.notes.startsWith("http")
              ? item.notes
              : item.services.length > 0
              ? serviceWebUrl(item.services[0], { title: item.title, liveSports: isSports })
              : null;
          const watchedCnt = item.watched_episodes.length;
          const pct =
            item.total_episodes > 0
              ? Math.min(100, Math.round((watchedCnt / item.total_episodes) * 100))
              : 0;
          return (
            <div
              key={item.id}
              className={`bg-[#0d1424] border rounded-xl p-3.5 flex gap-3.5 ${
                isSports ? "border-cyan-500/35" : "border-slate-800"
              }`}
            >
              {item.poster_url ? (
                <img
                  src={item.poster_url}
                  alt={item.title}
                  onClick={openItem}
                  className={`w-20 h-28 rounded-lg border border-slate-800 shrink-0 ${
                    canOpenGameCenter || !isSports ? "cursor-pointer" : ""
                  } ${isSports ? "object-contain p-2 bg-slate-900" : "object-cover"}`}
                />
              ) : (
                <div
                  onClick={openItem}
                  className={`w-20 h-28 rounded-lg bg-slate-900 border border-slate-800 flex flex-col items-center justify-center gap-1 text-[10px] text-slate-400 text-center p-1.5 shrink-0 ${
                    canOpenGameCenter || !isSports ? "cursor-pointer" : ""
                  }`}
                >
                  {isSports && <Trophy className="w-5 h-5 text-amber-400" />}
                  <span className="line-clamp-3">{item.title}</span>
                </div>
              )}

              <div className="flex-1 min-w-0 space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <button
                    type="button"
                    onClick={openItem}
                    className="text-left text-sm font-semibold text-slate-100 hover:text-violet-300 truncate"
                  >
                    {item.title}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(item.id)}
                    title="Remove from queue"
                    className="p-1 text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                  <span
                    className={`px-1.5 py-0.5 rounded uppercase font-semibold inline-flex items-center gap-1 ${
                      isSports
                        ? "bg-amber-500/20 border border-amber-500/40 text-amber-200"
                        : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {isSports && <Trophy className="w-2.5 h-2.5" />}
                    {item.media_type}
                  </span>
                  {item.year && (
                    <span className="text-slate-400">{formatQueueDateOrYear(item.year)}</span>
                  )}
                  {item.services.map((sid) => (
                    <span key={sid} className={`px-1.5 py-0.5 rounded border ${serviceBadgeCls(sid)}`}>
                      {serviceLabel(sid)}
                    </span>
                  ))}
                  {sportsPlayUrl && (
                    <button
                      type="button"
                      onClick={() => openStreamWindow(sportsPlayUrl)}
                      title={
                        isSports
                          ? "Open live stream in pop-out browser window"
                          : `Search & Play ${item.title} on ${serviceLabel(item.services[0])}`
                      }
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/40 text-emerald-200 font-semibold"
                    >
                      <Play className="w-2.5 h-2.5" />
                      Play
                    </button>
                  )}
                  {isSports && canOpenGameCenter && (
                    <button
                      type="button"
                      onClick={() => setSelectedGame({ league: sportLeague, eventId: sportEventId })}
                      title="Open in-app GameCenter"
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-cyan-200 font-semibold"
                    >
                      <Activity className="w-2.5 h-2.5" />
                      GameCenter
                    </button>
                  )}
                  {isSports && activeTv && item.services.length > 0 && (
                    <button
                      type="button"
                      onClick={() => void handleLaunchServiceOnTv(item.services[0])}
                      title={`Open ${serviceLabel(item.services[0])} on ${activeTv.name}`}
                      className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 font-semibold"
                    >
                      <Tv className="w-2.5 h-2.5" />
                      TV
                    </button>
                  )}
                </div>

                {isSports && item.overview && (
                  <div className="text-[11px] text-slate-400 truncate">{item.overview}</div>
                )}

                {item.media_type === "tv" && (
                  <div className="space-y-1">
                    <div className="flex justify-between text-[10px] text-slate-400 tabular-nums">
                      <span>Episodes watched: {watchedCnt}{item.total_episodes > 0 ? ` / ${item.total_episodes}` : ""}</span>
                      {item.total_episodes > 0 && <span>{pct}%</span>}
                    </div>
                    {item.total_episodes > 0 && (
                      <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                        <div className="h-full bg-emerald-500 rounded-full" style={{ width: `${pct}%` }} />
                      </div>
                    )}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <select
                    value={item.status}
                    onChange={(e) => void handleStatusChange(item, e.target.value)}
                    className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
                  >
                    <option value="want">Want to Watch</option>
                    <option value="watching">Watching</option>
                    <option value="completed">Completed</option>
                  </select>

                  <div className="flex items-center gap-0.5">
                    {[1, 2, 3, 4, 5].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => void handleRate(item, n)}
                        title={`Rate ${n} stars`}
                        className="p-0.5"
                      >
                        <Star
                          className={`w-3.5 h-3.5 ${
                            (item.user_rating ?? 0) >= n
                              ? "fill-amber-400 text-amber-400"
                              : "text-slate-600"
                          }`}
                        />
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {!loading && visible.length === 0 && (
        <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-8 text-center text-xs text-slate-500">
          Your queue is empty here. Click any poster in Discover or + Queue on any Sports game to track it.
        </div>
      )}

      <GameCenterModal
        target={selectedGame}
        activeTv={activeTv}
        onClose={() => setSelectedGame(null)}
        onQueueChanged={onQueueChanged}
      />
      <WatchWrappedPanel
        open={wrappedOpen}
        onClose={() => setWrappedOpen(false)}
        onSubscriptionsChanged={onQueueChanged}
      />
    </div>
  );
};
