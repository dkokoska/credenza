import React, { useCallback, useEffect, useState } from "react";
import {
  Clock,
  ExternalLink,
  HardDrive,
  Loader2,
  Newspaper,
  RefreshCw,
  Trophy,
  Users,
  Wrench,
  X,
} from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestGameIntelResponse, SidequestLibraryGameItem } from "../types";

interface Props {
  libraryItem: SidequestLibraryGameItem;
  onItemUpdated?: (item: SidequestLibraryGameItem) => void;
}

export const SidequestGameIntelStrip: React.FC<Props> = ({ libraryItem, onItemUpdated }) => {
  const [intel, setIntel] = useState<SidequestGameIntelResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null);

  const loadIntel = useCallback(
    async (force = false) => {
      if (!libraryItem?.id || !libraryItem.steam_appid) return;
      setLoading(true);
      setErr(null);
      try {
        const res = await sidequestApi.getGameIntel(libraryItem.id, force);
        setIntel(res);
        if (onItemUpdated && res.library_item) {
          onItemUpdated(res.library_item);
        }
      } catch (e) {
        setErr(e instanceof Error ? e.message : "Could not load live game intel");
      } finally {
        setLoading(false);
      }
    },
    [libraryItem.id, libraryItem.steam_appid]
  );

  useEffect(() => {
    void loadIntel(false);
  }, [loadIntel]);

  const item = intel?.library_item || libraryItem;
  const ach = intel?.achievements;
  const pct =
    ach?.pct ?? (item.achievements_pct != null ? Number(item.achievements_pct) : null);
  const unlocked = ach?.unlocked ?? item.achievements_unlocked;
  const total = ach?.total ?? item.achievements_total;

  return (
    <section className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold uppercase tracking-wider text-[11px] text-amber-300">
            Live Game Intel &amp; Patch Feed
          </span>
          {item.franchise && (
            <span className="px-2 py-0.5 rounded bg-violet-500/15 border border-violet-500/35 text-[10px] font-semibold text-violet-200">
              {item.franchise}
            </span>
          )}
          {item.steam_deck_compat && (
            <span
              className={`px-2 py-0.5 rounded border text-[10px] font-semibold capitalize ${
                item.steam_deck_compat === "verified"
                  ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
                  : item.steam_deck_compat === "playable"
                  ? "bg-amber-500/15 border-amber-500/40 text-amber-200"
                  : "bg-slate-800 border-slate-700 text-slate-400"
              }`}
            >
              Deck: {item.steam_deck_compat}
            </span>
          )}
          {item.game_modes.slice(0, 3).map((m) => (
            <span
              key={m}
              className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[10px] text-slate-300"
            >
              {m}
            </span>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {intel?.links?.steam_store_url && (
            <a
              href={intel.links.steam_store_url}
              target="_blank"
              rel="noreferrer"
              className="px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 inline-flex items-center gap-1"
            >
              Steam <ExternalLink className="w-3 h-3" />
            </a>
          )}
          {intel?.links?.steamdb_url && (
            <a
              href={intel.links.steamdb_url}
              target="_blank"
              rel="noreferrer"
              className="px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 inline-flex items-center gap-1"
            >
              SteamDB <ExternalLink className="w-3 h-3" />
            </a>
          )}
          {intel?.links?.pcgw_url && (
            <a
              href={intel.links.pcgw_url}
              target="_blank"
              rel="noreferrer"
              className="px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-sky-300 inline-flex items-center gap-1"
            >
              PCGamingWiki <ExternalLink className="w-3 h-3" />
            </a>
          )}
          {intel?.links?.hltb_search_url && (
            <a
              href={intel.links.hltb_search_url}
              target="_blank"
              rel="noreferrer"
              className="px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-amber-300 inline-flex items-center gap-1"
            >
              HLTB <ExternalLink className="w-3 h-3" />
            </a>
          )}
          <button
            type="button"
            onClick={() => void loadIntel(true)}
            disabled={loading}
            title="Refresh live Steam players, achievements, news & PCGamingWiki"
            className="p-1.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <RefreshCw className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
      </div>

      {err && <div className="text-rose-400 text-[11px]">{err}</div>}

      {/* 4 Compact Stat Tiles */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2.5">
        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <Trophy className="w-3 h-3 text-amber-400" /> Achievements
          </div>
          {pct != null ? (
            <>
              <div className="font-bold text-slate-100 tabular-nums">
                {unlocked}/{total} ({pct}%)
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-amber-400 to-emerald-400"
                  style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                />
              </div>
            </>
          ) : (
            <div className="text-slate-500 text-[11px]">Sync Steam key for progress</div>
          )}
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <Clock className="w-3 h-3 text-cyan-400" /> Time to Beat (IGDB)
          </div>
          {item.ttb_normally_hr != null ? (
            <div className="font-bold text-slate-100 tabular-nums">
              Main ~{item.ttb_normally_hr}h
              {item.ttb_completely_hr != null && (
                <span className="text-slate-400 font-normal text-[11px]">
                  {" "}
                  · 100% ~{item.ttb_completely_hr}h
                </span>
              )}
            </div>
          ) : (
            <div className="text-slate-500 text-[11px]">Run IGDB enrich for hours</div>
          )}
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <Users className="w-3 h-3 text-emerald-400" /> Playing on Steam
          </div>
          <div className="font-bold text-slate-100 tabular-nums">
            {intel?.current_players != null
              ? `${intel.current_players.toLocaleString()} online`
              : "—"}
          </div>
          {intel?.pcgw?.engines && intel.pcgw.engines.length > 0 && (
            <div className="text-[10px] text-slate-400 truncate">
              <Wrench className="w-2.5 h-2.5 inline mr-1" />
              {intel.pcgw.engines.join(", ")}
            </div>
          )}
        </div>

        <div className="bg-slate-900/70 border border-slate-800 rounded-lg p-2.5 space-y-1">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
            <HardDrive className="w-3 h-3 text-sky-400" /> Scores &amp; Footprint
          </div>
          <div className="font-bold text-slate-100 tabular-nums">
            {item.critic_score != null ? `Critic ${item.critic_score}` : "Critic —"}
            {item.review_pct != null ? ` · Steam ${item.review_pct}%` : ""}
          </div>
          <div className="text-[10px] text-slate-400">
            {item.disk_size_gb > 0 ? `${item.disk_size_gb} GB on disk` : "Cloud / Not installed"}
          </div>
        </div>
      </div>

      {/* Rarest Achievements + Recent Steam Patch Notes */}
      {(ach?.rarest_unlocked?.length || intel?.news?.length) ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 pt-0.5">
          {ach && ach.rarest_unlocked.length > 0 && (
            <div className="lg:col-span-5 bg-slate-900/50 border border-slate-800/80 rounded-lg p-3 space-y-1.5">
              <div className="text-[10px] font-bold uppercase tracking-wider text-amber-300">
                Rarest Unlocked Achievements
              </div>
              {ach.rarest_unlocked.map((a) => (
                <div key={a.apiname} className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-200 truncate" title={a.description || a.name}>
                    {a.name}
                  </span>
                  {a.global_pct != null && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-200 text-[10px] tabular-nums shrink-0">
                      {a.global_pct}%
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          {intel && intel.news.length > 0 && (
            <div
              className={`${
                ach && ach.rarest_unlocked.length > 0 ? "lg:col-span-7" : "lg:col-span-12"
              } bg-slate-900/50 border border-slate-800/80 rounded-lg p-3 space-y-1.5`}
            >
              <div className="text-[10px] font-bold uppercase tracking-wider text-emerald-300 flex items-center gap-1">
                <Newspaper className="w-3 h-3" /> Latest Steam News &amp; Patch Notes
              </div>
              <div className="space-y-1.5">
                {intel.news.slice(0, 3).map((post) => (
                  <div key={post.gid || post.title} className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <a
                        href={post.url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-semibold text-slate-200 hover:text-amber-300 line-clamp-1"
                      >
                        {post.title}
                      </a>
                      {post.excerpt && (
                        <div className="text-[10px] text-slate-400 line-clamp-1">{post.excerpt}</div>
                      )}
                    </div>
                    <span className="text-[10px] text-slate-500 shrink-0">
                      {post.date_iso ? post.date_iso.slice(0, 10) : post.feedlabel}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : null}

      {/* Official Steam Screenshots Gallery */}
      {intel?.screenshots && intel.screenshots.length > 0 && (
        <div className="space-y-1.5 pt-0.5">
          <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
            Screenshots
          </div>
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            {intel.screenshots.map((shotUrl, sIdx) => (
              <button
                key={`${shotUrl}-${sIdx}`}
                type="button"
                onClick={() => setLightboxUrl(shotUrl)}
                className="h-24 sm:h-28 aspect-video rounded-lg overflow-hidden border border-slate-800 hover:border-amber-500/60 bg-slate-900 shrink-0 transition"
                title="View full screenshot"
              >
                <img
                  src={shotUrl}
                  alt={`${item.title} screenshot ${sIdx + 1}`}
                  className="w-full h-full object-cover"
                  loading="lazy"
                />
              </button>
            ))}
          </div>
        </div>
      )}

      {lightboxUrl && (
        <div
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setLightboxUrl(null)}
        >
          <div className="relative max-w-5xl max-h-[90vh] w-full flex items-center justify-center">
            <button
              type="button"
              onClick={() => setLightboxUrl(null)}
              className="absolute -top-3 -right-3 p-2 rounded-full bg-slate-900 border border-slate-700 text-slate-200 hover:text-amber-300 shadow-lg"
              aria-label="Close screenshot"
            >
              <X className="w-4 h-4" />
            </button>
            <img
              src={lightboxUrl}
              alt={item.title}
              className="max-w-full max-h-[85vh] rounded-xl border border-slate-700 object-contain shadow-2xl"
              onClick={(e) => e.stopPropagation()}
            />
          </div>
        </div>
      )}
    </section>
  );
};
