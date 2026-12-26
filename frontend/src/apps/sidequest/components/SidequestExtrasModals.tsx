import React, { useEffect, useState } from "react";
import { AlertTriangle, Award, Loader2, Upload, X } from "lucide-react";
import { sidequestApi } from "../api";

interface ImportProps {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}

export const SidequestExternalImportModal: React.FC<ImportProps> = ({ open, onClose, onImported }) => {
  const [platform, setPlatform] = useState("epic");
  const [fmt, setFmt] = useState<"auto" | "csv" | "json" | "text">("auto");
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{
    imported: number;
    updated: number;
    duplicates_found: Array<{ title: string; imported_on: string; also_on: string[] }>;
    wishlist_overlaps: Array<{ title: string; owned_on: string; wishlist_title: string; price_formatted: string }>;
  } | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!content.trim()) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await sidequestApi.importExternalLibrary({ platform, format: fmt, content });
      setResult(res);
      onImported();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-xl rounded-2xl border border-slate-700 bg-[#0b1120] p-4 space-y-3 shadow-2xl text-xs">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
          <div className="flex items-center gap-2">
            <Upload className="w-4 h-4 text-emerald-400" />
            <h2 className="text-sm font-bold text-slate-100">Import External Store Library</h2>
          </div>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-100">
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="grid grid-cols-2 gap-2.5">
            <label className="space-y-1">
              <span className="text-slate-400 block">Store / Platform</span>
              <select
                value={platform}
                onChange={(e) => setPlatform(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="epic">Epic Games</option>
                <option value="gog">GOG</option>
                <option value="xbox">Xbox / Game Pass</option>
                <option value="playstation">PlayStation</option>
                <option value="itch">itch.io</option>
                <option value="nintendo">Nintendo</option>
                <option value="other">Other</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-slate-400 block">Format</span>
              <select
                value={fmt}
                onChange={(e) => setFmt(e.target.value as "auto" | "csv" | "json" | "text")}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
              >
                <option value="auto">Auto-detect</option>
                <option value="text">One title per line</option>
                <option value="csv">CSV (title,hours,status)</option>
                <option value="json">JSON array</option>
              </select>
            </label>
          </div>
          <textarea
            rows={7}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder={"Hades\nControl\nDisco Elysium"}
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 font-mono text-[11px] text-slate-100 focus:outline-none focus:border-emerald-500/60"
          />
          {error && <div className="text-rose-300">{error}</div>}
          {result && (
            <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3 space-y-1.5 text-emerald-200">
              <div className="font-semibold">
                Imported {result.imported} new · Updated {result.updated} existing
              </div>
              {result.duplicates_found.length > 0 && (
                <div className="text-amber-200 flex items-start gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                  <span>
                    Cross-store duplicates: {result.duplicates_found.map((d) => `${d.title} (also on ${d.also_on.join(", ")})`).join(" · ")}
                  </span>
                </div>
              )}
              {result.wishlist_overlaps.length > 0 && (
                <div className="text-cyan-200">
                  Already wishlisted on Steam: {result.wishlist_overlaps.map((w) => w.title).join(", ")}
                </div>
              )}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose} className="px-3 py-1.5 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800">
              Close
            </button>
            <button
              type="submit"
              disabled={busy || !content.trim()}
              className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-bold inline-flex items-center gap-1.5"
            >
              {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              Import Games
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

interface WrappedProps {
  open: boolean;
  onClose: () => void;
}

export const SidequestWrappedModal: React.FC<WrappedProps> = ({ open, onClose }) => {
  const [data, setData] = useState<Awaited<ReturnType<typeof sidequestApi.getLibraryWrapped>> | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    sidequestApi
      .getLibraryWrapped()
      .then((res) => {
        if (active) setData(res);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-3"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-3xl max-h-[85vh] rounded-2xl border border-slate-700 bg-[#0b1120] flex flex-col overflow-hidden shadow-2xl text-xs">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Award className="w-4 h-4 text-amber-400" />
            <h2 className="text-sm font-bold text-slate-100">Gaming Wrapped &amp; Overlap Audit</h2>
          </div>
          <button type="button" onClick={onClose} className="p-1 text-slate-400 hover:text-slate-100">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {loading || !data ? (
            <div className="py-16 text-center text-slate-400">
              <Loader2 className="w-4 h-4 animate-spin inline mr-2" />
              Calculating library Wrapped…
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Total Games</div>
                  <div className="text-lg font-bold text-slate-100 tabular-nums mt-0.5">{data.total_games}</div>
                  <div className="text-[10px] text-slate-500">{data.played_games_count} played</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Hours Logged</div>
                  <div className="text-lg font-bold text-cyan-300 tabular-nums mt-0.5">{data.total_hours.toLocaleString()}</div>
                  <div className="text-[10px] text-slate-500">median {data.median_played_hours}h</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Completion Rate</div>
                  <div className="text-lg font-bold text-emerald-300 tabular-nums mt-0.5">{data.completion_rate_pct}%</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                  <div className="text-[10px] uppercase text-slate-400 font-semibold">Cross-Store Dupes</div>
                  <div className="text-lg font-bold text-amber-300 tabular-nums mt-0.5">{data.cross_store_duplicates.length}</div>
                  <div className="text-[10px] text-slate-500">{data.wishlist_overlaps.length} wishlist overlaps</div>
                </div>
              </div>

              {(data.cross_store_duplicates.length > 0 || data.wishlist_overlaps.length > 0) && (
                <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 space-y-1.5 text-amber-200">
                  {data.cross_store_duplicates.map((d) => (
                    <div key={d.title}>Duplicate owned: <strong>{d.title}</strong> ({d.platforms.join(" + ")})</div>
                  ))}
                  {data.wishlist_overlaps.map((w) => (
                    <div key={w.title}>Save money — <strong>{w.title}</strong> is on your Steam Wishlist but already owned on {w.owned_on.join(", ")}</div>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Most Played</div>
                  {data.top_played.slice(0, 6).map((g) => (
                    <div key={g.id} className="flex items-center justify-between gap-2">
                      <span className="truncate text-slate-200 font-medium">{g.title}</span>
                      <span className="text-cyan-300 font-mono tabular-nums shrink-0">{g.hours}h</span>
                    </div>
                  ))}
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Top Genres by Hours</div>
                  {data.top_genres.slice(0, 6).map((g) => (
                    <div key={g.genre} className="flex items-center justify-between gap-2">
                      <span className="truncate text-slate-200">{g.genre}</span>
                      <span className="text-emerald-300 font-mono tabular-nums shrink-0">{g.hours}h</span>
                    </div>
                  ))}
                </div>
              </div>

              {data.hidden_gems.length > 0 && (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-3 space-y-2">
                  <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Unplayed Hidden Gems (82+ Critic)</div>
                  <div className="flex flex-wrap gap-1.5">
                    {data.hidden_gems.map((g) => (
                      <span key={g.id} className="px-2 py-1 rounded bg-slate-950 border border-slate-700 text-slate-200">
                        {g.title} <span className="text-amber-300 font-mono">{g.critic_score}</span>
                      </span>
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
