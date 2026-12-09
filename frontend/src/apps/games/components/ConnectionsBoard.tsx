import React, { useEffect, useMemo, useRef, useState } from "react";
import { RefreshCw, Shuffle, Trophy, XCircle } from "lucide-react";
import type { ConnectionsProjected, ProjectedRoom } from "../types";
import { PuzzlePictureCard } from "./PuzzlePictureCard";

interface Props {
  room: ProjectedRoom;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
}

const GROUP_STYLE: Record<string, string> = {
  yellow: "bg-amber-400 text-slate-950 border-amber-300",
  green: "bg-emerald-500 text-slate-950 border-emerald-400",
  blue: "bg-sky-500 text-slate-950 border-sky-400",
  purple: "bg-violet-500 text-white border-violet-400",
};

export const ConnectionsBoard: React.FC<Props> = ({ room, onAction }) => {
  const { puzzle, state } = room as ProjectedRoom<ConnectionsProjected["puzzle"], ConnectionsProjected["state"]>;
  const [shuffleOrder, setShuffleOrder] = useState<string[] | null>(null);
  const [localSelection, setLocalSelection] = useState<string[]>(state.my_selection || []);
  const prevTileSetRef = useRef<Set<string>>(new Set(puzzle.tiles || []));

  useEffect(() => {
    setLocalSelection(state.my_selection || []);
  }, [state.my_selection]);

  useEffect(() => {
    const curTiles = puzzle.tiles || [];
    const hasBrandNewTile = curTiles.some((t) => !prevTileSetRef.current.has(t));
    if (hasBrandNewTile) {
      setShuffleOrder(null);
    }
    prevTileSetRef.current = new Set(curTiles);
  }, [puzzle.tiles]);

  const selected = localSelection;
  const tiles = useMemo(() => {
    const base = puzzle.tiles || [];
    if (!shuffleOrder) return base;
    const baseSet = new Set(base);
    const ordered = shuffleOrder.filter((t) => baseSet.has(t));
    const missing = base.filter((t) => !ordered.includes(t));
    return [...ordered, ...missing];
  }, [puzzle.tiles, shuffleOrder]);

  const partnerTileDots = useMemo(() => {
    const map: Record<string, string[]> = {};
    Object.values(state.partner_selections || {}).forEach((arr) => {
      arr.forEach((tile) => {
        if (!map[tile]) map[tile] = [];
        map[tile].push("partner");
      });
    });
    return map;
  }, [state.partner_selections]);

  const toggleTile = (tile: string) => {
    if (state.finished) return;
    let next: string[];
    if (selected.includes(tile)) {
      next = selected.filter((t) => t !== tile);
    } else if (selected.length < 4) {
      next = [...selected, tile];
    } else {
      return;
    }
    setLocalSelection(next);
    onAction("select_tiles", { tiles: next });
  };

  const handleShuffle = () => {
    const arr = [...tiles];
    for (let i = arr.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [arr[i], arr[j]] = [arr[j], arr[i]];
    }
    setShuffleOrder(arr);
  };

  const solvedCats = new Set((state.solved_groups || []).map((g) => g.category));
  const displayGroups =
    state.finished && puzzle.groups?.length === 4 ? puzzle.groups : state.solved_groups;

  return (
    <div className="space-y-3.5 max-w-xl mx-auto select-none">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div>
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          <span className="ml-2 px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase text-[10px]">
            {room.mode === "race" ? "Race" : "Co-op"}
          </span>
        </div>
        <div className="flex items-center gap-1.5 text-slate-400">
          <span>Mistakes left:</span>
          <div className="flex items-center gap-1">
            {[0, 1, 2, 3].map((i) => (
              <span
                key={i}
                className={`w-2.5 h-2.5 rounded-full ${
                  i < state.mistakes_left ? "bg-emerald-400" : "bg-slate-700"
                }`}
              />
            ))}
          </div>
        </div>
      </div>

      <PuzzlePictureCard
        imageUrl={puzzle.image_data_url}
        caption={puzzle.image_caption}
        subject={puzzle.image_subject}
      />

      {/* Partner Race Progress */}
      {room.mode === "race" && state.partner_progress && state.partner_progress.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {state.partner_progress.map((pp) => (
            <div
              key={pp.id}
              className="px-3 py-1.5 rounded-lg bg-[#0d1424] border border-slate-800 text-xs text-slate-300"
            >
              <strong className="text-slate-100">{pp.name}:</strong> {pp.solved_count}/4 groups ·{" "}
              {pp.mistakes_left} lives
            </div>
          ))}
        </div>
      )}

      {state.last_feedback && (
        <div className="px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs font-semibold text-center text-amber-200">
          {state.last_feedback}
        </div>
      )}

      {room.mode === "race" && state.winner_name && !state.finished && (
        <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs text-amber-200 font-semibold text-center">
          {state.winner_name} solved all 4 groups! Finish your board — remaining groups stay hidden.
        </div>
      )}

      {state.finished && (
        <div
          className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-2 text-sm font-semibold ${
            state.solved_groups.length === 4
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
              : "bg-rose-500/15 border-rose-500/40 text-rose-200"
          }`}
        >
          <span className="flex items-center gap-2">
            {state.solved_groups.length === 4 ? (
              <Trophy className="w-5 h-5 text-emerald-400 shrink-0" />
            ) : (
              <XCircle className="w-5 h-5 text-rose-400 shrink-0" />
            )}
            <span>
              {state.solved_groups.length === 4
                ? room.mode === "race" && state.winner_name
                  ? `All 4 categories solved! (Winner: ${state.winner_name})`
                  : "All 4 categories solved!"
                : "Out of mistakes — here are the remaining groups."}
            </span>
          </span>
          <button
            type="button"
            onClick={() => onAction("new_round")}
            className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold shrink-0"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Play Again</span>
          </button>
        </div>
      )}

      {/* Solved (or revealed) category banners */}
      <div className="space-y-2">
        {displayGroups.map((grp) => (
          <div
            key={grp.category}
            className={`rounded-xl border px-4 py-3 text-center ${
              GROUP_STYLE[grp.color] || GROUP_STYLE.yellow
            } ${!solvedCats.has(grp.category) ? "opacity-85" : ""}`}
          >
            <div className="text-xs font-extrabold uppercase tracking-wider">{grp.category}</div>
            <div className="text-sm font-semibold mt-0.5">{grp.items.join(" · ")}</div>
          </div>
        ))}
      </div>

      {/* Remaining 4xN Tile Grid */}
      {!state.finished && tiles.length > 0 && (
        <div className="grid grid-cols-4 gap-2">
          {tiles.map((tile) => {
            const isSel = selected.includes(tile);
            const partnerCount = partnerTileDots[tile]?.length || 0;
            return (
              <button
                key={tile}
                type="button"
                onClick={() => toggleTile(tile)}
                className={`relative min-h-[64px] px-1.5 py-2 rounded-xl border font-bold text-xs sm:text-sm uppercase tracking-tight flex items-center justify-center text-center transition ${
                  isSel
                    ? "bg-emerald-500/25 border-emerald-400 text-emerald-100 scale-[0.98]"
                    : "bg-[#0d1424] hover:bg-slate-800 border-slate-700 text-slate-100"
                }`}
              >
                <span className="break-words leading-tight">{tile}</span>
                {partnerCount > 0 && (
                  <span
                    className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-violet-400"
                    title="Partner selected"
                  />
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Action Buttons */}
      {!state.finished && (
        <div className="flex flex-wrap items-center justify-center gap-2 pt-1">
          <button
            type="button"
            onClick={handleShuffle}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200"
          >
            <Shuffle className="w-3.5 h-3.5" />
            <span>Shuffle</span>
          </button>
          <button
            type="button"
            disabled={selected.length === 0}
            onClick={() => {
              setLocalSelection([]);
              onAction("select_tiles", { tiles: [] });
            }}
            className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-xs font-semibold text-slate-200"
          >
            Deselect All
          </button>
          <button
            type="button"
            disabled={selected.length !== 4}
            onClick={() => onAction("submit_group", { tiles: selected })}
            className="px-5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-40 text-slate-950 text-xs font-bold transition"
          >
            Submit ({selected.length}/4)
          </button>
        </div>
      )}
    </div>
  );
};
