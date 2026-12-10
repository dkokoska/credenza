import React, { useEffect, useRef, useState } from "react";
import { BookOpen, Hammer, Layers, ListChecks, MapPin, Search, X } from "lucide-react";
import { sidequestApi } from "../api";
import type { SidequestSearchHit } from "../types";

interface Props {
  open: boolean;
  gameId: string;
  gameName: string;
  quickLookups?: string[];
  onClose: () => void;
  onSelectHit: (hit: SidequestSearchHit) => void;
}

const KIND_ICON: Record<string, React.ReactNode> = {
  pin: <MapPin className="w-3.5 h-3.5 text-amber-300" />,
  recipe: <Hammer className="w-3.5 h-3.5 text-emerald-300" />,
  tech: <Layers className="w-3.5 h-3.5 text-cyan-300" />,
  quest: <ListChecks className="w-3.5 h-3.5 text-indigo-300" />,
  journal: <BookOpen className="w-3.5 h-3.5 text-rose-300" />,
};

export const SidequestCommandPalette: React.FC<Props> = ({
  open,
  gameId,
  gameName,
  quickLookups,
  onClose,
  onSelectHit,
}) => {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SidequestSearchHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) {
      setQuery("");
      setHits([]);
      setSelectedIdx(0);
      return;
    }
    setTimeout(() => inputRef.current?.focus(), 20);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const clean = query.trim();
    if (!clean) {
      setHits([]);
      return;
    }
    const timer = setTimeout(() => {
      setLoading(true);
      sidequestApi
        .searchGame(gameId, clean)
        .then((res) => {
          setHits(res.hits);
          setSelectedIdx(0);
        })
        .catch(() => setHits([]))
        .finally(() => setLoading(false));
    }, 140);
    return () => clearTimeout(timer);
  }, [open, gameId, query]);

  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setSelectedIdx((i) => Math.min(Math.max(0, hits.length - 1), i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setSelectedIdx((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter" && hits[selectedIdx]) {
      e.preventDefault();
      onSelectHit(hits[selectedIdx]);
      onClose();
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/75 backdrop-blur-xs flex items-start justify-center pt-20 px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl bg-[#0d1424] border border-amber-500/40 rounded-2xl shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-slate-800">
          <Search className="w-4 h-4 text-amber-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={`Search ${gameName} pins, recipes, tech nodes, quests...`}
            className="flex-1 bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
          />
          <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-400">
            ESC
          </span>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="max-h-80 overflow-y-auto divide-y divide-slate-800/70">
          {!query.trim() ? (
            <div className="p-4 space-y-2 text-xs text-slate-400">
              <div className="text-[11px] uppercase tracking-wider font-semibold text-amber-300">
                Quick Lookups
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(quickLookups && quickLookups.length > 0
                  ? quickLookups
                  : ["Base", "Ore", "Boss", "Quest"]
                ).map(
                  (sample) => (
                    <button
                      key={sample}
                      type="button"
                      onClick={() => setQuery(sample)}
                      className="px-2.5 py-1 rounded-full bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-200"
                    >
                      {sample}
                    </button>
                  )
                )}
              </div>
            </div>
          ) : loading ? (
            <div className="p-6 text-center text-xs text-slate-400">Searching...</div>
          ) : hits.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No matches found for &ldquo;{query}&rdquo;.
            </div>
          ) : (
            hits.map((h, idx) => (
              <button
                key={`${h.kind}-${h.id}`}
                type="button"
                onClick={() => {
                  onSelectHit(h);
                  onClose();
                }}
                className={`w-full px-4 py-2.5 flex items-center justify-between gap-3 text-left transition ${
                  idx === selectedIdx ? "bg-amber-500/15" : "hover:bg-slate-800/50"
                }`}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  {KIND_ICON[h.kind] ?? <Search className="w-3.5 h-3.5 text-slate-400" />}
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-100 truncate">{h.title}</div>
                    <div className="text-[11px] text-slate-400 truncate">{h.subtitle}</div>
                  </div>
                </div>
                <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] uppercase text-slate-300 shrink-0">
                  {h.kind}
                </span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
