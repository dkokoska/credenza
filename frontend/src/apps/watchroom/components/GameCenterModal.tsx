import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Bookmark,
  Check,
  ExternalLink,
  Film,
  Play,
  RefreshCw,
  Tv,
  X,
} from "lucide-react";
import {
  openStreamWindow,
  serviceBadgeCls,
  serviceLabel,
  watchroomApi,
} from "../api";
import type {
  SportsGameCenterResponse,
  SportsHighlightItem,
  TvDeviceItem,
} from "../types";

interface Props {
  target: { league: string; eventId: string } | null;
  activeTv: TvDeviceItem | null;
  onClose: () => void;
  onQueueChanged?: () => void;
}

function formatDuration(sec?: number | null): string {
  if (!sec || sec <= 0) return "";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

function formatStartTime(iso: string): string {
  if (!iso) return "TBD";
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  return new Date(ts).toLocaleString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export const GameCenterModal: React.FC<Props> = ({
  target,
  activeTv,
  onClose,
  onQueueChanged,
}) => {
  const [data, setData] = useState<SportsGameCenterResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [activeClip, setActiveClip] = useState<SportsHighlightItem | null>(null);
  const [tvMsg, setTvMsg] = useState<string | null>(null);
  const [queuedItemId, setQueuedItemId] = useState<number | null>(null);

  const loadGameCenter = useCallback(
    async (force = false) => {
      if (!target) return;
      setLoading(true);
      setErr(null);
      setTvMsg(null);
      try {
        const res = await watchroomApi.getSportsGameCenter(
          target.league,
          target.eventId,
          force
        );
        setData(res);
        setActiveClip(res.highlights[0] ?? null);
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Could not load GameCenter");
      } finally {
        setLoading(false);
      }
    },
    [target]
  );

  useEffect(() => {
    let cancelled = false;
    setQueuedItemId(null);
    if (target) {
      void loadGameCenter(false);
      const extKey = `${target.league}:${target.eventId}`;
      watchroomApi
        .getQueue()
        .then((qList) => {
          if (cancelled) return;
          const match = qList.find(
            (q) =>
              (q.media_type === "sports" || q.source === "espn") &&
              String(q.external_id) === extKey
          );
          setQueuedItemId(match ? match.id : null);
        })
        .catch(() => {
          // non-fatal
        });
    } else {
      setData(null);
      setActiveClip(null);
    }
    return () => {
      cancelled = true;
    };
  }, [target, loadGameCenter]);

  const handleQueueGame = async () => {
    if (!data) return;
    if (queuedItemId != null) {
      await watchroomApi.deleteQueue(queuedItemId);
      setQueuedItemId(null);
      onQueueChanged?.();
      return;
    }
    const posterUrl =
      (data.home?.is_favorite ? data.home.logo_url : data.away?.logo_url) ||
      data.home?.logo_url ||
      data.away?.logo_url ||
      null;
    const summaryParts = [
      data.league_name,
      data.state === "live" ? "LIVE" : formatStartTime(data.start_time),
      data.broadcasts.join(", "),
      data.venue || "",
    ].filter(Boolean);
    const created = await watchroomApi.upsertQueue({
      source: "espn",
      media_type: "sports",
      external_id: `${data.league}:${data.event_id}`,
      title: data.name,
      poster_url: posterUrl,
      overview: summaryParts.join(" · "),
      year: data.start_time,
      services: data.matched_services,
      status: data.state === "live" ? "watching" : "want",
      notes: data.watch_url || data.gamecast_url || "",
    });
    setQueuedItemId(created.id);
    onQueueChanged?.();
  };

  if (!target) return null;

  const handleLaunchTv = async (serviceId: string) => {
    if (!activeTv) {
      setTvMsg("Select or pair a Fire TV or Google TV Streamer first.");
      return;
    }
    setTvMsg(null);
    try {
      const res = await watchroomApi.launchTvApp(activeTv.id, serviceId);
      setTvMsg(res.message);
    } catch (e) {
      setTvMsg(e instanceof Error ? e.message : "TV launch failed");
    }
  };

  const away = data?.away;
  const home = data?.home;
  const isLive = data?.state === "live";

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-6 overflow-y-auto"
      onClick={onClose}
    >
      <div
        className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-5xl w-full max-h-[92vh] overflow-y-auto shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header Bar */}
        <div className="p-4 sm:p-5 border-b border-slate-800 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 font-semibold text-slate-200 uppercase">
                {data?.league_name || target.league.toUpperCase()}
              </span>
              {isLive ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-rose-500/20 border border-rose-500/45 text-rose-200 font-semibold">
                  <span className="w-1.5 h-1.5 rounded-full bg-rose-400 animate-pulse" />
                  LIVE · {data?.status_detail}
                </span>
              ) : (
                <span className="text-slate-400">
                  {data?.status_detail || (data ? formatStartTime(data.start_time) : "")}
                </span>
              )}
              {data?.venue && (
                <span className="text-slate-500 hidden md:inline">· {data.venue}</span>
              )}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={loading}
                onClick={() => void loadGameCenter(true)}
                title="Refresh GameCenter"
                className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 disabled:opacity-50"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              </button>
              <button
                type="button"
                onClick={onClose}
                title="Close GameCenter"
                className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Matchup Scoreboard */}
          {data && (
            <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
              <div className="md:col-span-7 flex items-center justify-between gap-4 bg-slate-900/60 border border-slate-800 rounded-xl p-3.5">
                {/* Away */}
                <div className="flex items-center gap-2.5 min-w-0 flex-1">
                  {away?.logo_url && (
                    <img
                      src={away.logo_url}
                      alt={away.abbr}
                      className="w-10 h-10 object-contain shrink-0"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-slate-100 truncate">
                      {away?.rank ? `#${away.rank} ` : ""}
                      {away?.short_name || away?.name || "Away"}
                    </div>
                    {away?.record && (
                      <div className="text-[11px] text-slate-400">{away.record}</div>
                    )}
                  </div>
                </div>

                {/* Score */}
                <div className="flex items-center gap-3 font-mono text-2xl font-bold tabular-nums shrink-0">
                  <span className={away?.winner ? "text-emerald-300" : "text-slate-100"}>
                    {away?.score ?? "-"}
                  </span>
                  <span className="text-slate-600 text-base">@</span>
                  <span className={home?.winner ? "text-emerald-300" : "text-slate-100"}>
                    {home?.score ?? "-"}
                  </span>
                </div>

                {/* Home */}
                <div className="flex items-center justify-end gap-2.5 min-w-0 flex-1 text-right">
                  <div className="min-w-0">
                    <div className="text-sm font-bold text-slate-100 truncate">
                      {home?.rank ? `#${home.rank} ` : ""}
                      {home?.short_name || home?.name || "Home"}
                    </div>
                    {home?.record && (
                      <div className="text-[11px] text-slate-400">{home.record}</div>
                    )}
                  </div>
                  {home?.logo_url && (
                    <img
                      src={home.logo_url}
                      alt={home.abbr}
                      className="w-10 h-10 object-contain shrink-0"
                    />
                  )}
                </div>
              </div>

              {/* Stream & TV Action Bar */}
              <div className="md:col-span-5 flex flex-col gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  {data.broadcasts.map((b) => (
                    <span
                      key={b}
                      className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 font-medium"
                    >
                      {b}
                    </span>
                  ))}
                  {data.matched_services.map((sid) => (
                    <span
                      key={sid}
                      className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${serviceBadgeCls(
                        sid
                      )}`}
                    >
                      {serviceLabel(sid)}
                    </span>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {data.watch_url && (
                    <button
                      type="button"
                      onClick={() => openStreamWindow(data.watch_url!)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold"
                    >
                      <Play className="w-3.5 h-3.5" />
                      <span>Play in Browser Window</span>
                    </button>
                  )}
                  {data.primary_service && (
                    <button
                      type="button"
                      onClick={() => void handleLaunchTv(data.primary_service!)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/45 text-cyan-200 font-medium"
                    >
                      <Tv className="w-3.5 h-3.5" />
                      <span>Watch on TV</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleQueueGame()}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-medium ${
                      queuedItemId != null
                        ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                        : "bg-violet-500/20 hover:bg-violet-500/30 border-violet-500/45 text-violet-200"
                    }`}
                  >
                    {queuedItemId != null ? <Check className="w-3.5 h-3.5" /> : <Bookmark className="w-3.5 h-3.5" />}
                    <span>{queuedItemId != null ? "Queued" : "+ Queue"}</span>
                  </button>
                  {data.gamecast_url && (
                    <a
                      href={data.gamecast_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200"
                    >
                      <span>ESPN</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  )}
                </div>

                {tvMsg && <div className="text-[11px] text-cyan-300">{tvMsg}</div>}
              </div>
            </div>
          )}
        </div>

        <div className="p-4 sm:p-5 space-y-5">
          {loading && !data && (
            <div className="py-12 text-center text-xs text-slate-400">
              Loading live GameCenter box score, plays, and video highlights...
            </div>
          )}
          {err && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {err}
            </div>
          )}

          {data && (
            <>
              {/* In-App Video Highlights Player */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-slate-200">
                    <Film className="w-3.5 h-3.5 text-cyan-400" />
                    <span>
                      In-App Highlights ({data.highlights.length})
                    </span>
                  </span>
                  {activeClip?.duration_sec && (
                    <span className="text-slate-400 font-mono">
                      {formatDuration(activeClip.duration_sec)}
                    </span>
                  )}
                </div>

                {activeClip ? (
                  <div className="space-y-2.5">
                    <video
                      key={activeClip.video_url}
                      src={activeClip.video_url}
                      poster={activeClip.thumbnail_url ?? undefined}
                      controls
                      playsInline
                      className="w-full aspect-video rounded-xl bg-black border border-slate-800"
                    />
                    <div className="text-xs space-y-0.5">
                      <div className="font-semibold text-slate-100">{activeClip.title}</div>
                      {activeClip.description && (
                        <div className="text-slate-400">{activeClip.description}</div>
                      )}
                    </div>
                    {data.highlights.length > 1 && (
                      <div className="flex gap-2 overflow-x-auto pb-1">
                        {data.highlights.map((clip) => (
                          <button
                            key={clip.id}
                            type="button"
                            onClick={() => setActiveClip(clip)}
                            className={`w-44 shrink-0 text-left rounded-lg border p-2 transition ${
                              activeClip.id === clip.id
                                ? "bg-cyan-500/15 border-cyan-400/60 text-slate-100"
                                : "bg-slate-900/70 border-slate-800 text-slate-300 hover:border-slate-700"
                            }`}
                          >
                            {clip.thumbnail_url && (
                              <img
                                src={clip.thumbnail_url}
                                alt={clip.title}
                                className="w-full h-20 object-cover rounded mb-1.5"
                              />
                            )}
                            <div className="text-[11px] font-medium line-clamp-2">
                              {clip.title}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <span className="text-slate-400">
                      No direct MP4 highlight clips are available from ESPN yet for this matchup.
                    </span>
                    {data.watch_url && (
                      <button
                        type="button"
                        onClick={() => openStreamWindow(data.watch_url!)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-emerald-200 font-medium"
                      >
                        <Play className="w-3.5 h-3.5" />
                        <span>Open Live Stream Window</span>
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Win Probability Bar */}
              {data.win_prob_away != null && data.win_prob_home != null && (
                <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-cyan-300">
                      {away?.abbr || "Away"} {data.win_prob_away.toFixed(1)}%
                    </span>
                    <span className="text-slate-400 uppercase tracking-wider text-[10px]">
                      Win Probability
                    </span>
                    <span className="font-semibold text-violet-300">
                      {home?.abbr || "Home"} {data.win_prob_home.toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-800 overflow-hidden flex">
                    <div
                      className="h-full bg-cyan-500"
                      style={{ width: `${data.win_prob_away}%` }}
                    />
                    <div
                      className="h-full bg-violet-500"
                      style={{ width: `${data.win_prob_home}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Scoring Plays & Team Box Stats */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                <div className="lg:col-span-6 bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
                  <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-200">
                    <Activity className="w-3.5 h-3.5 text-emerald-400" />
                    <span>Scoring &amp; Key Plays ({data.scoring_plays.length})</span>
                  </div>
                  {data.scoring_plays.length === 0 ? (
                    <div className="text-xs text-slate-500 py-3">
                      No scoring plays recorded yet.
                    </div>
                  ) : (
                    <div className="max-h-72 overflow-y-auto space-y-2 pr-1">
                      {data.scoring_plays.map((p) => (
                        <div
                          key={p.id}
                          className="p-2.5 rounded-lg bg-slate-950/60 border border-slate-800/80 text-xs space-y-1"
                        >
                          <div className="flex items-center justify-between gap-2 text-[11px]">
                            <div className="flex items-center gap-1.5">
                              {p.team_logo && (
                                <img
                                  src={p.team_logo}
                                  alt={p.team_abbr || ""}
                                  className="w-4 h-4 object-contain"
                                />
                              )}
                              <span className="font-semibold text-cyan-300">
                                {p.team_abbr || ""}
                              </span>
                              <span className="text-slate-400">
                                {p.period} {p.clock}
                              </span>
                            </div>
                            {p.score_text && (
                              <span className="font-mono font-semibold text-slate-200">
                                {p.score_text}
                              </span>
                            )}
                          </div>
                          <div className="text-slate-300 leading-snug">{p.text}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="lg:col-span-6 space-y-4">
                  {/* Team Stats */}
                  <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between text-xs font-semibold uppercase tracking-wider text-slate-200">
                      <span>Team Stats</span>
                      <span className="text-[11px] text-slate-400 font-mono">
                        {away?.abbr || "AWAY"} · {home?.abbr || "HOME"}
                      </span>
                    </div>
                    {data.team_stats.length === 0 ? (
                      <div className="text-xs text-slate-500 py-3">
                        Team box score stats not posted yet.
                      </div>
                    ) : (
                      <div className="space-y-1.5 text-xs">
                        {data.team_stats.map((row) => (
                          <div
                            key={row.label}
                            className="grid grid-cols-3 gap-2 py-1 border-b border-slate-800/70 last:border-0"
                          >
                            <span className="font-mono text-slate-200">{row.away_value}</span>
                            <span className="text-center text-slate-400 text-[11px] truncate">
                              {row.label}
                            </span>
                            <span className="font-mono text-right text-slate-200">
                              {row.home_value}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Game Leaders */}
                  {data.leaders.length > 0 && (
                    <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-2.5">
                      <div className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                        Statistical Leaders
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                        {data.leaders.map((ldr, idx) => (
                          <div
                            key={`${ldr.category}-${idx}`}
                            className="flex items-center gap-2 p-2 rounded-lg bg-slate-950/60 border border-slate-800/80"
                          >
                            {ldr.headshot_url && (
                              <img
                                src={ldr.headshot_url}
                                alt={ldr.athlete_name}
                                className="w-8 h-8 rounded-full object-cover bg-slate-800 shrink-0"
                              />
                            )}
                            <div className="min-w-0">
                              <div className="text-[10px] text-slate-400 uppercase">
                                {ldr.team_abbr ? `${ldr.team_abbr} · ` : ""}
                                {ldr.category}
                              </div>
                              <div className="font-semibold text-slate-100 truncate">
                                {ldr.athlete_name}
                              </div>
                              <div className="text-[11px] text-cyan-300 truncate">
                                {ldr.display_value}
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
