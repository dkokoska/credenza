import React from "react";
import { Clock, Disc3, Heart, Play, Plus, RefreshCw, Search, Sparkles, X } from "lucide-react";
import type { SpotifyPlaylistItem } from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";
import type { LibraryCollection } from "./musicUtils";

interface SpotifyLeftRailProps {
  theme: DeskSurfaceTheme;
  searchQuery: string;
  onChangeSearchQuery: (val: string) => void;
  onSubmitSearch: (e?: React.FormEvent) => void;
  submittedSearchQuery: string;
  searchResultTotalCount: number;
  collection: LibraryCollection;
  onSelectCollection: (col: LibraryCollection) => void;
  likedCount: number;
  recentCount: number;
  savedAlbumsCount: number;
  madeForYou: SpotifyPlaylistItem[];
  selectedMix: SpotifyPlaylistItem | null;
  libraryLoading: boolean;
  showPinMixForm: boolean;
  onTogglePinMixForm: () => void;
  pinMixUrlInput: string;
  onChangePinMixUrlInput: (val: string) => void;
  pinMixBusy: boolean;
  pinMixError: string | null;
  onSubmitPinMix: (e?: React.FormEvent) => void;
  onRefreshLibrary: () => void;
  onLoadMixTracks: (mix: SpotifyPlaylistItem) => void;
  onUnpinMix: (mixId: string) => void;
  onPlayContext: (uri: string, title: string, subtitle?: string) => void;
}

export const SpotifyLeftRail: React.FC<SpotifyLeftRailProps> = ({
  theme,
  searchQuery,
  onChangeSearchQuery,
  onSubmitSearch,
  submittedSearchQuery,
  searchResultTotalCount,
  collection,
  onSelectCollection,
  likedCount,
  recentCount,
  savedAlbumsCount,
  madeForYou,
  selectedMix,
  libraryLoading,
  showPinMixForm,
  onTogglePinMixForm,
  pinMixUrlInput,
  onChangePinMixUrlInput,
  pinMixBusy,
  pinMixError,
  onSubmitPinMix,
  onRefreshLibrary,
  onLoadMixTracks,
  onUnpinMix,
  onPlayContext,
}) => {
  return (
    <aside
      className={`w-[300px] xl:w-[350px] 2xl:w-[410px] shrink-0 border-r ${theme.borderCls} ${theme.cardBg} flex flex-col min-h-0`}
    >
      <div className={`p-3.5 border-b ${theme.dividerCls} space-y-2.5`}>
        <form onSubmit={onSubmitSearch} className="flex items-center gap-2">
          <div className="relative flex-1 min-w-0">
            <Search className={`w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 ${theme.textMuted}`} />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onChangeSearchQuery(e.target.value)}
              placeholder="Search Spotify..."
              className={`w-full pl-9 pr-3 py-2 rounded-xl border text-base focus:outline-none select-text ${theme.inputBg}`}
            />
          </div>
          <button
            type="submit"
            className="px-3.5 py-2 rounded-xl bg-emerald-500/20 border border-emerald-500/40 text-emerald-200 text-sm font-bold hover:bg-emerald-500/30"
          >
            Go
          </button>
        </form>

        {/* UNIFIED VERTICAL NAV LIST */}
        <nav className="space-y-1.5">
          <button
            type="button"
            onClick={() => onSelectCollection("liked")}
            className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
              collection === "liked"
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
            }`}
          >
            <span className="inline-flex items-center gap-2.5">
              <Heart className={`w-5 h-5 ${collection === "liked" ? "text-emerald-300 fill-emerald-300" : "text-rose-400"}`} />
              Liked Songs
            </span>
            <span className={`text-sm tabular-nums ${theme.textMuted}`}>{likedCount}</span>
          </button>

          <button
            type="button"
            onClick={() => onSelectCollection("recent")}
            className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
              collection === "recent"
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
            }`}
          >
            <span className="inline-flex items-center gap-2.5">
              <Clock className="w-5 h-5 text-sky-400" />
              Recently Played
            </span>
            <span className={`text-sm tabular-nums ${theme.textMuted}`}>{recentCount}</span>
          </button>

          <button
            type="button"
            onClick={() => onSelectCollection("albums")}
            className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
              collection === "albums"
                ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
            }`}
          >
            <span className="inline-flex items-center gap-2.5">
              <Disc3 className="w-5 h-5 text-violet-400" />
              Saved Albums
            </span>
            <span className={`text-sm tabular-nums ${theme.textMuted}`}>{savedAlbumsCount}</span>
          </button>

          {submittedSearchQuery && (
            <button
              type="button"
              onClick={() => onSelectCollection("search")}
              className={`w-full flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-xl border text-base font-bold transition ${
                collection === "search"
                  ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200"
                  : `${theme.subCardBg} ${theme.borderCls} ${theme.textSecondary} hover:brightness-110`
              }`}
            >
              <span className="inline-flex items-center gap-2.5 min-w-0">
                <Search className="w-5 h-5 text-emerald-400 shrink-0" />
                <span className="truncate">&quot;{submittedSearchQuery}&quot;</span>
              </span>
              <span className={`text-sm tabular-nums ${theme.textMuted}`}>{searchResultTotalCount}</span>
            </button>
          )}
        </nav>
      </div>

      {/* MADE FOR YOU HEADER + PIN MIX DRAWER + LIST */}
      <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-1`}>
        <span className={`inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider ${theme.textMuted}`}>
          <Sparkles className="w-4 h-4 text-emerald-400" />
          Made For You ({madeForYou.length})
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onTogglePinMixForm}
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs font-bold ${
              showPinMixForm ? "bg-emerald-500/20 border-emerald-500/45 text-emerald-200" : theme.badgeCls
            }`}
            title="Pin your Discover Weekly / Daily Mix / Daylist Spotify URL"
          >
            <Plus className="w-3.5 h-3.5" /> Pin
          </button>
          <button
            type="button"
            onClick={onRefreshLibrary}
            disabled={libraryLoading}
            className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
            title="Refresh Made For You & library"
          >
            <RefreshCw className={`w-4 h-4 ${libraryLoading ? "animate-spin text-emerald-400" : ""}`} />
          </button>
        </div>
      </div>

      {showPinMixForm && (
        <form onSubmit={onSubmitPinMix} className={`p-2.5 border-b ${theme.dividerCls} space-y-1.5`}>
          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={pinMixUrlInput}
              onChange={(e) => onChangePinMixUrlInput(e.target.value)}
              placeholder="Paste Spotify mix URL or URI..."
              className={`flex-1 min-w-0 px-2.5 py-1.5 rounded-lg border text-sm focus:outline-none select-text ${theme.inputBg}`}
            />
            <button
              type="submit"
              disabled={pinMixBusy || !pinMixUrlInput.trim()}
              className="px-3 py-1.5 rounded-lg bg-emerald-500 text-slate-950 text-xs font-extrabold disabled:opacity-50 shrink-0"
            >
              {pinMixBusy ? "..." : "Add"}
            </button>
          </div>
          {pinMixError && <div className="text-xs text-rose-300">{pinMixError}</div>}
        </form>
      )}

      <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5">
        {madeForYou.length === 0 ? (
          <div className={`text-sm text-center py-5 px-3 space-y-2 ${theme.textMuted}`}>
            <p>
              {libraryLoading
                ? "Checking your Spotify library for Made For You mixes..."
                : "Only your own Spotify mixes show here."}
            </p>
            {!libraryLoading && (
              <p className="text-xs opacity-85 leading-relaxed">
                Click <span className="font-semibold text-emerald-300">+</span> on Discover Weekly / Daily Mix in Spotify, or hit <span className="font-semibold text-emerald-300">+ Pin</span> above and paste its link.
              </p>
            )}
          </div>
        ) : (
          madeForYou.map((mix) => {
            const selected = collection === "made_for_you" && selectedMix?.id === mix.id;
            return (
              <div
                key={mix.id}
                className={`group flex items-center gap-2 p-2 rounded-xl border transition ${
                  selected
                    ? "bg-emerald-500/15 border-emerald-500/45"
                    : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
                }`}
              >
                <button
                  type="button"
                  onClick={() => onLoadMixTracks(mix)}
                  className="flex-1 min-w-0 flex items-center gap-2.5 text-left"
                >
                  {mix.image_url ? (
                    <img src={mix.image_url} alt={mix.name} className="w-11 h-11 rounded-lg object-cover shrink-0" />
                  ) : (
                    <div className={`w-11 h-11 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                      <Sparkles className="w-5 h-5 text-emerald-400" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className={`text-base font-bold truncate ${selected ? "text-emerald-200" : theme.textPrimary}`}>
                      {mix.name}
                    </div>
                    <div className={`text-xs truncate ${theme.textMuted}`}>
                      {mix.track_count > 0 ? `${mix.track_count} tracks` : mix.pinned ? "Pinned Mix" : mix.owner || "Made For You"}
                    </div>
                  </div>
                </button>
                {mix.pinned && (
                  <button
                    type="button"
                    onClick={() => onUnpinMix(mix.id)}
                    className={`p-1.5 rounded-lg border opacity-0 group-hover:opacity-100 hover:text-rose-300 transition shrink-0 ${theme.badgeCls}`}
                    title={`Unpin ${mix.name}`}
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onPlayContext(mix.uri, mix.name, "Made For You")}
                  className="p-2 rounded-lg bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 opacity-75 group-hover:opacity-100 hover:bg-emerald-500 hover:text-slate-950 transition shrink-0"
                  title={`Play ${mix.name}`}
                >
                  <Play className="w-4 h-4 fill-current" />
                </button>
              </div>
            );
          })
        )}
      </div>
    </aside>
  );
};
