import React from "react";
import { ArrowLeft, Disc3, Heart, Loader2, Music, Play, RefreshCw, Sparkles } from "lucide-react";
import type {
  SpotifyAlbumItem,
  SpotifyArtistItem,
  SpotifyPlaylistItem,
  SpotifyTrackItem,
} from "../../types";
import type { DeskSurfaceTheme } from "../deskThemes";
import { type LibraryCollection, formatMs } from "./musicUtils";

interface SpotifyBrowseRailProps {
  theme: DeskSurfaceTheme;
  collection: LibraryCollection;
  selectedMix: SpotifyPlaylistItem | null;
  mixTracksRestricted: boolean;
  selectedAlbum: SpotifyAlbumItem | null;
  onClearSelectedAlbum: () => void;
  savedAlbums: SpotifyAlbumItem[];
  onOpenAlbum: (album: SpotifyAlbumItem) => void;
  submittedSearchQuery: string;
  searchError: string | null;
  searchResults: {
    artists: SpotifyArtistItem[];
    tracks: SpotifyTrackItem[];
    playlists: SpotifyPlaylistItem[];
    albums: SpotifyAlbumItem[];
  };
  activeTracks: SpotifyTrackItem[];
  activeTrackUri: string;
  libraryLoading: boolean;
  onRefreshLibrary: () => void;
  onPlayContext: (uri: string, title: string, subtitle?: string) => void;
  onPlayTrack: (track: SpotifyTrackItem, index: number, contextUri?: string, siblingUris?: string[]) => void;
  likedMap: Record<string, boolean>;
  likeBusyUri: string | null;
  onToggleLike: (track: SpotifyTrackItem) => void;
}

export const SpotifyBrowseRail: React.FC<SpotifyBrowseRailProps> = ({
  theme,
  collection,
  selectedMix,
  mixTracksRestricted,
  selectedAlbum,
  onClearSelectedAlbum,
  savedAlbums,
  onOpenAlbum,
  submittedSearchQuery,
  searchError,
  searchResults,
  activeTracks,
  activeTrackUri,
  libraryLoading,
  onRefreshLibrary,
  onPlayContext,
  onPlayTrack,
  likedMap,
  likeBusyUri,
  onToggleLike,
}) => {
  return (
    <aside
      className={`w-[340px] xl:w-[400px] 2xl:w-[460px] shrink-0 border-l ${theme.borderCls} ${theme.cardBg} flex flex-col min-h-0`}
    >
      <div className={`px-3.5 py-2.5 border-b ${theme.dividerCls} flex items-center justify-between gap-2`}>
        <div className="min-w-0 flex items-center gap-2">
          {collection === "albums" && selectedAlbum && (
            <button
              type="button"
              onClick={onClearSelectedAlbum}
              className={`p-1.5 rounded-lg border hover:brightness-125 shrink-0 ${theme.badgeCls}`}
              title="Back to Saved Albums"
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
          )}
          <div className="min-w-0">
            <div className={`text-base font-bold truncate ${theme.textPrimary}`}>
              {collection === "liked"
                ? "Liked Songs"
                : collection === "recent"
                ? "Recently Played"
                : collection === "albums"
                ? selectedAlbum?.name || "Saved Albums"
                : collection === "search"
                ? `Search: "${submittedSearchQuery}"`
                : selectedMix?.name || "Made For You"}
            </div>
            <div className={`text-xs ${theme.textMuted}`}>
              {collection === "albums" && !selectedAlbum
                ? `${savedAlbums.length} albums`
                : collection === "search"
                ? `${searchResults.artists.length} artists · ${searchResults.albums.length} albums · ${activeTracks.length} tracks`
                : collection === "made_for_you" && mixTracksRestricted && activeTracks.length === 0
                ? selectedMix?.owner || "Spotify Mix"
                : `${activeTracks.length} tracks`}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {collection === "made_for_you" && selectedMix && (
            <button
              type="button"
              onClick={() =>
                onPlayContext(
                  selectedMix.uri,
                  selectedMix.name,
                  selectedMix.owner || "Made For You"
                )
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold"
            >
              <Play className="w-3.5 h-3.5 fill-current" /> Play Mix
            </button>
          )}
          {collection === "albums" && selectedAlbum && (
            <button
              type="button"
              onClick={() => onPlayContext(selectedAlbum.uri, selectedAlbum.name, selectedAlbum.artists)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold"
            >
              <Play className="w-3.5 h-3.5 fill-current" /> Play Album
            </button>
          )}
          <button
            type="button"
            onClick={onRefreshLibrary}
            disabled={libraryLoading}
            className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
            title="Refresh Spotify library"
          >
            <RefreshCw className={`w-4 h-4 ${libraryLoading ? "animate-spin text-emerald-400" : ""}`} />
          </button>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-1.5">
        {collection === "albums" && !selectedAlbum ? (
          savedAlbums.length === 0 ? (
            <div className={`text-sm text-center py-12 ${theme.textMuted}`}>
              {libraryLoading ? "Loading saved albums..." : "No saved albums yet."}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2.5">
              {savedAlbums.map((al) => (
                <div
                  key={al.id}
                  className={`group rounded-xl border p-2.5 flex flex-col gap-2 transition hover:brightness-110 ${theme.subCardBg} ${theme.borderCls}`}
                >
                  <div className="relative aspect-square rounded-lg overflow-hidden bg-black/40">
                    <button
                      type="button"
                      onClick={() => onOpenAlbum(al)}
                      className="w-full h-full block text-left"
                      title={`Open ${al.name}`}
                    >
                      {al.image_url ? (
                        <img src={al.image_url} alt={al.name} className="w-full h-full object-cover" />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center">
                          <Disc3 className={`w-10 h-10 ${theme.textMuted}`} />
                        </div>
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => onPlayContext(al.uri, al.name, al.artists)}
                      className="absolute bottom-2 right-2 w-8 h-8 rounded-full bg-emerald-500 text-slate-950 flex items-center justify-center shadow-lg opacity-0 group-hover:opacity-100 transition"
                      title={`Play ${al.name}`}
                    >
                      <Play className="w-4 h-4 fill-current ml-0.5" />
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenAlbum(al)}
                    className="text-left min-w-0"
                  >
                    <div className={`text-sm font-bold truncate ${theme.textPrimary}`}>{al.name}</div>
                    <div className={`text-xs truncate ${theme.textMuted}`}>{al.artists}</div>
                  </button>
                </div>
              ))}
            </div>
          )
        ) : (
          <>
            {collection === "search" && searchError && (
              <div className="p-3 rounded-xl border border-rose-500/40 bg-rose-500/15 text-rose-200 text-xs">
                {searchError}
              </div>
            )}

            {collection === "search" && searchResults.artists.length > 0 && (
              <div className="pb-2 mb-2 border-b border-white/10 space-y-1.5">
                <div className={`text-xs font-bold uppercase tracking-wider px-1 ${theme.textMuted}`}>Artists</div>
                <div className="flex gap-2 overflow-x-auto pb-1">
                  {searchResults.artists.slice(0, 8).map((ar) => (
                    <button
                      key={ar.id}
                      type="button"
                      onClick={() => onPlayContext(ar.uri, ar.name, "Artist")}
                      className={`w-28 shrink-0 p-2 rounded-xl border text-center hover:brightness-110 transition ${theme.subCardBg} ${theme.borderCls}`}
                      title={`Play ${ar.name} on Spotify`}
                    >
                      {ar.image_url ? (
                        <img
                          src={ar.image_url}
                          alt={ar.name}
                          className="w-16 h-16 mx-auto rounded-full object-cover mb-1.5 border border-white/10"
                        />
                      ) : (
                        <div className={`w-16 h-16 mx-auto rounded-full border flex items-center justify-center mb-1.5 ${theme.badgeCls}`}>
                          <Music className="w-6 h-6" />
                        </div>
                      )}
                      <div className={`text-xs font-bold truncate ${theme.textPrimary}`}>{ar.name}</div>
                      <div className="text-[10px] font-semibold text-emerald-400">Play Artist</div>
                    </button>
                  ))}
                </div>
              </div>
            )}

            {collection === "search" && searchResults.albums.length > 0 && (
              <div className="pb-2 mb-2 border-b border-white/10 space-y-1.5">
                <div className={`text-xs font-bold uppercase tracking-wider px-1 ${theme.textMuted}`}>Albums</div>
                <div className="flex gap-2 overflow-x-auto pb-1">
                  {searchResults.albums.slice(0, 10).map((al) => (
                    <div
                      key={al.id}
                      className={`group w-32 shrink-0 p-2 rounded-xl border hover:brightness-110 ${theme.subCardBg} ${theme.borderCls}`}
                    >
                      <div className="relative aspect-square rounded-lg overflow-hidden bg-black/40 mb-1.5">
                        <button
                          type="button"
                          onClick={() => onOpenAlbum(al)}
                          className="w-full h-full block"
                          title={`Open ${al.name}`}
                        >
                          {al.image_url ? (
                            <img src={al.image_url} alt={al.name} className="w-full h-full object-cover" />
                          ) : (
                            <div className="w-full h-full flex items-center justify-center">
                              <Disc3 className={`w-8 h-8 ${theme.textMuted}`} />
                            </div>
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => onPlayContext(al.uri, al.name, al.artists)}
                          className="absolute bottom-1.5 right-1.5 w-7 h-7 rounded-full bg-emerald-500 text-slate-950 flex items-center justify-center shadow opacity-0 group-hover:opacity-100 transition"
                          title={`Play ${al.name}`}
                        >
                          <Play className="w-3.5 h-3.5 fill-current ml-0.5" />
                        </button>
                      </div>
                      <button
                        type="button"
                        onClick={() => onOpenAlbum(al)}
                        className="w-full text-left"
                      >
                        <div className={`text-xs font-bold truncate ${theme.textPrimary}`}>{al.name}</div>
                        <div className={`text-[11px] truncate ${theme.textMuted}`}>{al.artists}</div>
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {libraryLoading && activeTracks.length === 0 ? (
              <div className={`flex items-center justify-center gap-2 py-12 text-sm ${theme.textMuted}`}>
                <Loader2 className="w-4 h-4 animate-spin" /> Loading tracks...
              </div>
            ) : collection === "made_for_you" && selectedMix && mixTracksRestricted && activeTracks.length === 0 ? (
              <div className="p-4 flex flex-col items-center text-center space-y-3">
                {selectedMix.image_url ? (
                  <img
                    src={selectedMix.image_url}
                    alt={selectedMix.name}
                    className="w-36 h-36 rounded-2xl object-cover shadow-xl border border-white/10"
                  />
                ) : (
                  <div className={`w-36 h-36 rounded-2xl border flex items-center justify-center ${theme.badgeCls}`}>
                    <Sparkles className="w-12 h-12 text-emerald-400" />
                  </div>
                )}
                <div className="space-y-1">
                  <h4 className={`text-lg font-extrabold ${theme.textPrimary}`}>{selectedMix.name}</h4>
                  {selectedMix.description && (
                    <p className={`text-xs leading-relaxed ${theme.textMuted}`}>{selectedMix.description}</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => onPlayContext(selectedMix.uri, selectedMix.name, "Made For You")}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-extrabold shadow-lg transition"
                >
                  <Play className="w-4 h-4 fill-current" /> Play Mix on Spotify
                </button>
                <p className={`text-[11px] leading-relaxed ${theme.textMuted}`}>
                  Hit Play to launch this Spotify mix directly — upcoming tracks appear live in Up Next.
                </p>
              </div>
            ) : activeTracks.length === 0 ? (
              <div className={`text-sm text-center py-12 ${theme.textMuted}`}>
                {collection === "search" ? "No matching tracks found." : "No tracks in this view yet."}
              </div>
            ) : (
              activeTracks.map((track, idx) => {
                const isCurrent = Boolean(activeTrackUri && activeTrackUri === track.uri);
                const contextUri =
                  collection === "made_for_you"
                    ? selectedMix?.uri
                    : collection === "albums"
                    ? selectedAlbum?.uri
                    : undefined;
                const urisSlice = !contextUri
                  ? activeTracks.slice(Math.max(0, idx), Math.min(activeTracks.length, idx + 40)).map((t) => t.uri)
                  : undefined;

                const trLiked = Boolean(likedMap[track.uri]);
                return (
                  <div
                    key={`${track.uri}-${idx}`}
                    className={`group w-full flex items-center gap-2 p-2 rounded-xl border transition ${
                      isCurrent
                        ? "bg-emerald-500/15 border-emerald-500/45"
                        : `${theme.subCardBg} ${theme.borderCls} hover:brightness-110`
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onPlayTrack(track, idx, contextUri, urisSlice)}
                      className="flex-1 min-w-0 flex items-center gap-3 text-left"
                    >
                      {track.album_art_url ? (
                        <img src={track.album_art_url} alt={track.name} className="w-10 h-10 rounded-lg object-cover shrink-0" />
                      ) : (
                        <div className={`w-10 h-10 rounded-lg border flex items-center justify-center shrink-0 ${theme.badgeCls}`}>
                          <Music className="w-4 h-4" />
                        </div>
                      )}
                      <div className="min-w-0 flex-1">
                        <div className={`text-sm font-bold truncate ${isCurrent ? "text-emerald-300" : theme.textPrimary}`}>
                          {track.name}
                        </div>
                        <div className={`text-xs truncate ${theme.textMuted}`}>
                          {track.artists}
                          {track.album_name ? ` · ${track.album_name}` : ""}
                        </div>
                      </div>
                    </button>
                    {track.uri.startsWith("spotify:track:") && (
                      <button
                        type="button"
                        onClick={() => onToggleLike(track)}
                        disabled={likeBusyUri === track.uri}
                        className={`p-1.5 rounded-lg transition shrink-0 ${
                          trLiked
                            ? "text-rose-400"
                            : `${theme.textMuted} opacity-40 group-hover:opacity-100 hover:text-rose-300`
                        }`}
                        title={trLiked ? "Remove from Spotify Liked Songs" : "Save to Spotify Liked Songs"}
                      >
                        <Heart className={`w-4 h-4 ${trLiked ? "fill-rose-400" : ""}`} />
                      </button>
                    )}
                    <div className={`text-xs tabular-nums shrink-0 ${theme.textMuted}`}>
                      {formatMs(track.duration_ms)}
                    </div>
                  </div>
                );
              })
            )}
          </>
        )}
      </div>
    </aside>
  );
};
