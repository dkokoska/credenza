import React, { useCallback, useEffect, useState } from "react";
import {
  Bookmark,
  Check,
  Film,
  Play,
  Sparkles,
  Star,
  Tv,
  X,
} from "lucide-react";
import { openStreamWindow, serviceBadgeCls, serviceLabel, serviceWebUrl, watchroomApi } from "../api";
import type {
  EpisodeItem,
  QueueItem,
  TitleBriefResponse,
  TitleDetailResponse,
  TvDeviceItem,
} from "../types";

interface Props {
  target: { source: string; mediaType: string; externalId: string } | null;
  activeTv: TvDeviceItem | null;
  onClose: () => void;
  onOpenTitle: (source: string, mediaType: string, externalId: string) => void;
  onQueueChanged: () => void;
}

export const TitleDetailModal: React.FC<Props> = ({
  target,
  activeTv,
  onClose,
  onOpenTitle,
  onQueueChanged,
}) => {
  const [detail, setDetail] = useState<TitleDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [selectedSeason, setSelectedSeason] = useState<number>(1);
  const [episodes, setEpisodes] = useState<EpisodeItem[]>([]);
  const [epLoading, setEpLoading] = useState(false);
  const [queueEntry, setQueueEntry] = useState<QueueItem | null>(null);
  const [activeTrailerKey, setActiveTrailerKey] = useState<string | null>(null);
  const [aiBrief, setAiBrief] = useState<TitleBriefResponse | null>(null);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiErr, setAiErr] = useState<string | null>(null);
  const [tvMsg, setTvMsg] = useState<string | null>(null);

  const loadDetail = useCallback(async () => {
    if (!target) return;
    setLoading(true);
    setErr(null);
    setAiBrief(null);
    setAiErr(null);
    setTvMsg(null);
    try {
      const res = await watchroomApi.getTitleDetail(
        target.source,
        target.mediaType,
        target.externalId
      );
      setDetail(res);
      setQueueEntry(res.queue_entry ?? null);
      setActiveTrailerKey(res.trailer_key ?? res.trailers[0]?.key ?? null);
      setEpisodes(res.episodes ?? []);
      setSelectedSeason(res.seasons[0]?.season_number ?? 1);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Failed to load title details");
    } finally {
      setLoading(false);
    }
  }, [target]);

  useEffect(() => {
    if (target) {
      void loadDetail();
    } else {
      setDetail(null);
    }
  }, [target, loadDetail]);

  if (!target) return null;

  const handleSelectSeason = async (seasonNum: number) => {
    setSelectedSeason(seasonNum);
    if (!detail) return;
    if (detail.source === "tmdb" && detail.media_type === "tv") {
      setEpLoading(true);
      try {
        const eps = await watchroomApi.getTmdbSeason(detail.external_id, seasonNum);
        setEpisodes(eps);
      } catch {
        // leave current episodes
      } finally {
        setEpLoading(false);
      }
    }
  };

  const ensureQueue = async (status = "watching"): Promise<QueueItem | null> => {
    if (!detail) return null;
    if (queueEntry) return queueEntry;
    const totalEps =
      detail.seasons.reduce((acc, s) => acc + (s.episode_count || 0), 0) ||
      detail.episodes.length;
    const created = await watchroomApi.upsertQueue({
      source: detail.source,
      media_type: detail.media_type,
      external_id: detail.external_id,
      title: detail.title,
      poster_url: detail.poster_url,
      backdrop_url: detail.backdrop_url,
      overview: detail.overview,
      year: detail.year,
      rating: detail.rating,
      services: detail.included_services,
      status,
      total_episodes: totalEps,
    });
    setQueueEntry(created);
    onQueueChanged();
    return created;
  };

  const handleSetQueueStatus = async (status: string) => {
    if (!detail) return;
    if (!queueEntry) {
      await ensureQueue(status);
      return;
    }
    const updated = await watchroomApi.updateQueue(queueEntry.id, { status });
    setQueueEntry(updated);
    onQueueChanged();
  };

  const handleRate = async (stars: number) => {
    const q = await ensureQueue("want");
    if (!q) return;
    const updated = await watchroomApi.updateQueue(q.id, { user_rating: stars });
    setQueueEntry(updated);
    onQueueChanged();
  };

  const handleToggleEpisode = async (epId: string) => {
    const q = await ensureQueue("watching");
    if (!q) return;
    const curr = new Set(q.watched_episodes || []);
    if (curr.has(epId)) curr.delete(epId);
    else curr.add(epId);
    const updated = await watchroomApi.updateQueue(q.id, {
      watched_episodes: Array.from(curr),
    });
    setQueueEntry(updated);
    onQueueChanged();
  };

  const handleAiBrief = async (force = false) => {
    if (!detail) return;
    setAiLoading(true);
    setAiErr(null);
    try {
      const res = await watchroomApi.generateTitleBrief(
        detail.source,
        detail.media_type,
        detail.external_id,
        force
      );
      setAiBrief(res);
    } catch (e) {
      setAiErr(e instanceof Error ? e.message : "Could not generate AI pitch");
    } finally {
      setAiLoading(false);
    }
  };

  const handleLaunchOnTv = async (serviceId: string) => {
    if (!activeTv) {
      setTvMsg("Add a Fire TV or Google TV Streamer device in the TV Remotes tab first.");
      return;
    }
    setTvMsg(null);
    try {
      const res = await watchroomApi.launchTvApp(activeTv.id, serviceId);
      setTvMsg(res.message);
    } catch (e) {
      setTvMsg(e instanceof Error ? e.message : "TV app launch failed");
    }
  };

  const handlePlayTrailerOnTv = async () => {
    if (!activeTv || !activeTrailerKey) {
      setTvMsg("Connect a Fire TV or Google TV Streamer device to cast this trailer.");
      return;
    }
    setTvMsg(null);
    try {
      const res = await watchroomApi.playTrailerOnTv(activeTv.id, activeTrailerKey);
      setTvMsg(res.message);
    } catch (e) {
      setTvMsg(e instanceof Error ? e.message : "Failed to cast trailer");
    }
  };

  const seasonEpisodes =
    detail?.source === "tvmaze"
      ? episodes.filter((e) => e.season === selectedSeason)
      : episodes;
  const watchedSet = new Set(queueEntry?.watched_episodes || []);

  return (
    <div
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-3 sm:p-6 overflow-y-auto"
      onClick={onClose}
    >
      <div
        className="bg-[#0d1424] border border-slate-700 rounded-2xl max-w-5xl w-full max-h-[92vh] overflow-y-auto shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Backdrop Banner */}
        <div className="relative h-44 sm:h-56 bg-slate-900 overflow-hidden">
          {detail?.backdrop_url && (
            <img
              src={detail.backdrop_url}
              alt={detail.title}
              className="w-full h-full object-cover opacity-45"
            />
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-[#0d1424] via-[#0d1424]/70 to-transparent" />
          <button
            type="button"
            onClick={onClose}
            title="Close title details"
            className="absolute top-3 right-3 p-2 rounded-lg bg-slate-900/80 hover:bg-slate-800 border border-slate-700 text-slate-300"
          >
            <X className="w-4 h-4" />
          </button>

          {detail && (
            <div className="absolute bottom-4 left-5 right-5 flex items-end gap-4">
              {detail.poster_url && (
                <img
                  src={detail.poster_url}
                  alt={detail.title}
                  className="hidden sm:block w-24 h-36 object-cover rounded-lg border border-slate-700 shadow-lg shrink-0"
                />
              )}
              <div className="min-w-0 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="px-2 py-0.5 rounded bg-violet-500/20 border border-violet-500/40 text-violet-200 font-semibold uppercase">
                    {detail.media_type === "tv" ? "Series" : "Movie"}
                  </span>
                  {detail.year && <span className="text-slate-300">{detail.year}</span>}
                  {detail.runtime && <span className="text-slate-400">· {detail.runtime} min</span>}
                  {detail.rating != null && (
                    <span className="inline-flex items-center gap-1 text-amber-300 font-semibold">
                      · ★ {detail.rating.toFixed(1)}
                    </span>
                  )}
                  {detail.status_label && (
                    <span className="text-slate-400">· {detail.status_label}</span>
                  )}
                </div>
                <h2 className="text-xl sm:text-2xl font-bold text-slate-100 truncate">
                  {detail.title}
                </h2>
                {detail.tagline && (
                  <p className="text-xs italic text-slate-400 truncate">{detail.tagline}</p>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="p-5 space-y-5">
          {loading && (
            <div className="py-12 text-center text-xs text-slate-400">
              Loading full streaming metadata, cast, and trailers...
            </div>
          )}
          {err && (
            <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
              {err}
            </div>
          )}

          {detail && !loading && (
            <>
              {/* Action & Availability Row */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
                <div className="lg:col-span-7 space-y-3">
                  <p className="text-xs leading-relaxed text-slate-300">
                    {detail.overview || "No synopsis available."}
                  </p>

                  <div className="flex flex-wrap gap-1.5">
                    {detail.genres.map((g) => (
                      <span
                        key={g}
                        className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-400"
                      >
                        {g}
                      </span>
                    ))}
                  </div>

                  {/* Included on Your Subs + Launch on Fire TV */}
                  <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-3 space-y-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="font-semibold uppercase tracking-wider text-emerald-300">
                        Included on Your Subscriptions
                      </span>
                      <span className="text-slate-500">
                        {detail.source === "tmdb" ? "US availability via TMDB / JustWatch" : "Matched via TVMaze"}
                      </span>
                    </div>

                    {detail.included_services.length > 0 ? (
                      <div className="flex flex-wrap items-center gap-2">
                        {detail.included_services.map((sid) => (
                          <div key={sid} className="inline-flex items-center gap-1.5">
                            <span
                              className={`px-2.5 py-1 rounded-lg border text-xs font-semibold ${serviceBadgeCls(
                                sid
                              )}`}
                            >
                              {serviceLabel(sid)}
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                openStreamWindow(
                                  serviceWebUrl(sid, {
                                    title: detail.title,
                                    directUrls: detail.direct_watch_urls,
                                  })
                                )
                              }
                              title={`Play ${detail.title} on ${serviceLabel(sid)}`}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/45 text-[11px] text-emerald-200"
                            >
                              <Play className="w-3 h-3" />
                              Play
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleLaunchOnTv(sid)}
                              title={`Launch ${serviceLabel(sid)} on ${activeTv ? activeTv.name : "TV"}`}
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-cyan-300"
                            >
                              <Tv className="w-3 h-3" />
                              Launch TV
                            </button>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className="text-xs text-slate-400">
                        Not flagged on your active subscriptions
                        {detail.other_providers.length > 0
                          ? ` — Other options: ${detail.other_providers.join(", ")}`
                          : "."}
                      </div>
                    )}

                    {tvMsg && <div className="text-[11px] text-cyan-300 pt-1">{tvMsg}</div>}
                  </div>
                </div>

                {/* Watchlist Controls */}
                <div className="lg:col-span-5 bg-slate-900/60 border border-slate-800 rounded-xl p-3.5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <Bookmark className="w-3.5 h-3.5 text-violet-400" />
                      My Queue &amp; Rating
                    </span>
                    {queueEntry && (
                      <span className="text-[11px] text-emerald-400 font-medium capitalize">
                        In Queue ({queueEntry.status})
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-3 gap-1.5 text-xs">
                    {(["want", "watching", "completed"] as const).map((st) => {
                      const active = queueEntry?.status === st;
                      return (
                        <button
                          key={st}
                          type="button"
                          onClick={() => void handleSetQueueStatus(st)}
                          className={`px-2 py-1.5 rounded-lg border capitalize font-medium transition ${
                            active
                              ? "bg-violet-500/25 border-violet-500/50 text-violet-100"
                              : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
                          }`}
                        >
                          {st}
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[11px] text-slate-400">Your Rating</span>
                    <div className="flex items-center gap-1">
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button
                          key={n}
                          type="button"
                          onClick={() => void handleRate(n)}
                          title={`Rate ${n} star${n === 1 ? "" : "s"}`}
                          className="p-0.5 text-amber-400 hover:scale-110 transition"
                        >
                          <Star
                            className={`w-4 h-4 ${
                              (queueEntry?.user_rating ?? 0) >= n
                                ? "fill-amber-400 text-amber-400"
                                : "text-slate-600"
                            }`}
                          />
                        </button>
                      ))}
                    </div>
                  </div>

                  <button
                    type="button"
                    disabled={aiLoading}
                    onClick={() => void handleAiBrief(Boolean(aiBrief))}
                    className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-gradient-to-r from-violet-500/25 to-fuchsia-500/25 hover:from-violet-500/35 hover:to-fuchsia-500/35 border border-violet-500/40 text-violet-100 text-xs font-semibold disabled:opacity-50"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    {aiLoading
                      ? "Generating Spoiler-Free Pitch..."
                      : aiBrief
                      ? "Refresh Gemini Pitch"
                      : "Gemini: Worth Watching?"}
                  </button>
                  {aiErr && <div className="text-[11px] text-rose-400">{aiErr}</div>}
                </div>
              </div>

              {/* Gemini Title Brief */}
              {aiBrief && (
                <div className="bg-slate-900/70 border border-violet-500/35 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="text-sm font-semibold text-violet-200">{aiBrief.one_line_hook}</div>
                    {aiBrief.binge_profile && (
                      <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] text-slate-300">
                        {aiBrief.binge_profile}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">{aiBrief.spoiler_free_pitch}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {aiBrief.vibe_tags.map((tag) => (
                      <span
                        key={tag}
                        className="px-2 py-0.5 rounded-full bg-violet-500/15 border border-violet-500/35 text-[10px] text-violet-200"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                    <div className="bg-slate-950/50 border border-slate-800 rounded-lg p-2.5 space-y-1">
                      <div className="text-[10px] font-semibold uppercase text-emerald-300">Watch If</div>
                      <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                        {aiBrief.watch_if.map((w, i) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="bg-slate-950/50 border border-slate-800 rounded-lg p-2.5 space-y-1">
                      <div className="text-[10px] font-semibold uppercase text-amber-300">Skip If</div>
                      <ul className="list-disc pl-4 space-y-0.5 text-slate-300">
                        {aiBrief.skip_if.map((s, i) => (
                          <li key={i}>{s}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              )}

              {/* Embedded Official Trailer */}
              {activeTrailerKey && (
                <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-200">
                      <Film className="w-4 h-4 text-rose-400" />
                      Official Trailer
                    </span>
                    <div className="flex items-center gap-2">
                      {detail.trailers.length > 1 && (
                        <select
                          value={activeTrailerKey}
                          onChange={(e) => setActiveTrailerKey(e.target.value)}
                          className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-xs text-slate-200"
                        >
                          {detail.trailers.map((t) => (
                            <option key={t.key} value={t.key}>
                              {t.name}
                            </option>
                          ))}
                        </select>
                      )}
                      <button
                        type="button"
                        onClick={() => void handlePlayTrailerOnTv()}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-cyan-200 text-xs font-semibold"
                      >
                        <Tv className="w-3.5 h-3.5" />
                        Play on {activeTv ? activeTv.name : "TV"}
                      </button>
                    </div>
                  </div>

                  <div className="aspect-video w-full rounded-lg overflow-hidden bg-black border border-slate-800">
                    <iframe
                      title={`${detail.title} Trailer`}
                      src={`https://www.youtube.com/embed/${activeTrailerKey}`}
                      className="w-full h-full"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                      allowFullScreen
                    />
                  </div>
                </div>
              )}

              {/* Seasons & Episode Checklist */}
              {detail.seasons.length > 0 && (
                <div className="bg-slate-900/60 border border-slate-800 rounded-xl p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                      Seasons &amp; Episode Tracker
                    </h3>
                    <div className="flex flex-wrap gap-1.5">
                      {detail.seasons.map((s) => (
                        <button
                          key={s.season_number}
                          type="button"
                          onClick={() => void handleSelectSeason(s.season_number)}
                          className={`px-2.5 py-1 rounded-lg border text-xs font-medium transition ${
                            selectedSeason === s.season_number
                              ? "bg-violet-500/25 border-violet-500/50 text-violet-200"
                              : "bg-slate-950 hover:bg-slate-800 border-slate-800 text-slate-400"
                          }`}
                        >
                          {s.name}
                        </button>
                      ))}
                    </div>
                  </div>

                  {epLoading ? (
                    <div className="py-4 text-center text-xs text-slate-400">
                      Loading season episodes...
                    </div>
                  ) : (
                    <div className="max-h-64 overflow-y-auto divide-y divide-slate-800/70">
                      {seasonEpisodes.map((ep) => {
                        const checked = watchedSet.has(ep.id);
                        return (
                          <div
                            key={ep.id}
                            className="py-2.5 flex items-start justify-between gap-3 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() => void handleToggleEpisode(ep.id)}
                              title={checked ? "Mark unwatched" : "Mark episode watched"}
                              className={`mt-0.5 w-5 h-5 rounded border flex items-center justify-center shrink-0 transition ${
                                checked
                                  ? "bg-emerald-500 border-emerald-400 text-slate-950"
                                  : "bg-slate-950 border-slate-700 text-transparent hover:border-slate-500"
                              }`}
                            >
                              <Check className="w-3.5 h-3.5" />
                            </button>
                            <div className="flex-1 min-w-0 space-y-0.5">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-[11px] text-violet-300">{ep.id}</span>
                                <span
                                  className={`font-medium ${
                                    checked ? "line-through text-slate-500" : "text-slate-100"
                                  }`}
                                >
                                  {ep.name}
                                </span>
                                {ep.airdate && (
                                  <span className="text-[10px] text-slate-500">· {ep.airdate}</span>
                                )}
                              </div>
                              {ep.summary && (
                                <p className="text-[11px] text-slate-400 line-clamp-2">{ep.summary}</p>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* Cast */}
              {detail.cast.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Top Cast
                  </h3>
                  <div className="flex gap-2.5 overflow-x-auto pb-1">
                    {detail.cast.map((c) => (
                      <div
                        key={`${c.name}-${c.character}`}
                        className="w-28 shrink-0 bg-slate-900/70 border border-slate-800 rounded-lg p-2 space-y-1.5"
                      >
                        {c.profile_url ? (
                          <img
                            src={c.profile_url}
                            alt={c.name}
                            className="w-full h-24 object-cover rounded"
                          />
                        ) : (
                          <div className="w-full h-24 rounded bg-slate-800 flex items-center justify-center text-xs text-slate-500">
                            {c.name.slice(0, 2)}
                          </div>
                        )}
                        <div className="text-[11px] font-medium text-slate-200 truncate">{c.name}</div>
                        {c.character && (
                          <div className="text-[10px] text-slate-500 truncate">{c.character}</div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Similar / Recommendations */}
              {detail.recommendations.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Similar Titles
                  </h3>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                    {detail.recommendations.map((rec) => (
                      <button
                        key={`${rec.source}-${rec.external_id}`}
                        type="button"
                        onClick={() => onOpenTitle(rec.source, rec.media_type, rec.external_id)}
                        className="text-left bg-slate-900/60 hover:bg-slate-800 border border-slate-800 rounded-lg p-2 flex items-center gap-2 transition"
                      >
                        {rec.poster_url && (
                          <img
                            src={rec.poster_url}
                            alt={rec.title}
                            className="w-10 h-14 object-cover rounded shrink-0"
                          />
                        )}
                        <div className="min-w-0">
                          <div className="text-xs font-medium text-slate-200 truncate">{rec.title}</div>
                          <div className="text-[10px] text-slate-500">
                            {rec.year || ""} {rec.rating != null ? `· ★ ${rec.rating}` : ""}
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
