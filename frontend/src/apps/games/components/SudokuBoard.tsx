import React, { useEffect, useState } from "react";
import { Eraser, Lightbulb, Pencil, RefreshCw, RotateCcw, Trophy } from "lucide-react";
import type { ProjectedRoom, SudokuProjected } from "../types";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
  onCursor: (payload: Record<string, unknown>) => void;
}

const CURSOR_RING: Record<string, string> = {
  emerald: "ring-2 ring-inset ring-emerald-400",
  violet: "ring-2 ring-inset ring-violet-400",
  amber: "ring-2 ring-inset ring-amber-400",
  sky: "ring-2 ring-inset ring-sky-400",
};

export const SudokuBoard: React.FC<Props> = ({ room, playerId, onAction, onCursor }) => {
  const { puzzle, state } = room as ProjectedRoom<SudokuProjected["puzzle"], SudokuProjected["state"]>;
  const [selected, setSelected] = useState<[number, number] | null>(null);
  const [notesMode, setNotesMode] = useState(false);

  useEffect(() => {
    setSelected(null);
    setNotesMode(false);
  }, [puzzle.givens]);

  const givens = puzzle.givens;
  const board = state.board;
  const notes = state.notes;
  const wrongSet = new Set((state.wrong_cells || []).map(([r, c]) => `${r},${c}`));
  const selectedVal = selected ? board[selected[0]][selected[1]] : 0;

  const partnerCursors = new Map<string, { name: string; color: string }>();
  if (room.mode === "coop" && state.cursors) {
    Object.entries(state.cursors).forEach(([pid, cur]) => {
      if (pid !== playerId && cur.row !== null && cur.col !== null) {
        partnerCursors.set(`${cur.row},${cur.col}`, { name: cur.name, color: cur.color });
      }
    });
  }

  const handleDigit = (digit: number) => {
    if (!selected || room.status === "completed") return;
    const [r, c] = selected;
    if (givens[r][c] !== 0) return;
    if (notesMode && digit !== 0) {
      if (board[r][c] === 0) {
        onAction("toggle_note", { row: r, col: c, value: digit });
      }
    } else {
      onAction("set_cell", { row: r, col: c, value: digit });
    }
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        document.activeElement &&
        ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
      ) {
        return;
      }
      if (!selected) return;
      const [r, c] = selected;
      if (e.key >= "1" && e.key <= "9") {
        e.preventDefault();
        handleDigit(Number(e.key));
      } else if (e.key === "Backspace" || e.key === "Delete" || e.key === "0") {
        e.preventDefault();
        handleDigit(0);
      } else if (e.key === "n" || e.key === "N") {
        setNotesMode((m) => !m);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        const nr = Math.max(0, r - 1);
        setSelected([nr, c]);
        onCursor({ row: nr, col: c });
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        const nr = Math.min(8, r + 1);
        setSelected([nr, c]);
        onCursor({ row: nr, col: c });
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        const nc = Math.max(0, c - 1);
        setSelected([r, nc]);
        onCursor({ row: r, col: nc });
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        const nc = Math.min(8, c + 1);
        setSelected([r, nc]);
        onCursor({ row: r, col: nc });
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  // Remaining count per digit 1-9
  const digitCounts = new Array(10).fill(0);
  for (let r = 0; r < 9; r++) {
    for (let c = 0; c < 9; c++) {
      const v = board[r][c];
      if (v >= 1 && v <= 9 && !wrongSet.has(`${r},${c}`)) {
        digitCounts[v]++;
      }
    }
  }

  return (
    <div className="space-y-3 select-none">
      {/* Header stats */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div>
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          <span className="ml-2 px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase text-[10px]">
            {room.mode === "race" ? "Race" : "Co-op"}
          </span>
        </div>
        <div className="flex items-center gap-3 text-slate-400">
          <span>
            Mistakes:{" "}
            <strong className={state.mistakes > 0 ? "text-rose-300" : "text-slate-200"}>
              {state.mistakes}
            </strong>
          </span>
          <span>
            Hints: <strong className="text-slate-200">{state.hints_used}</strong>
          </span>
        </div>
      </div>

      {/* Partner Race Progress Bars */}
      {room.mode === "race" && state.partner_progress && state.partner_progress.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {state.partner_progress.map((pp) => (
            <div
              key={pp.id}
              className="bg-[#0d1424] border border-slate-800 rounded-lg px-3 py-2 space-y-1"
            >
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-200">
                  {pp.name}
                  {pp.id === playerId ? " (You)" : ""}
                </span>
                <span className="text-slate-400">
                  {pp.finished ? "Solved!" : `${pp.pct}%`} · {pp.mistakes} err
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-emerald-400 transition-all duration-300"
                  style={{ width: `${pp.pct}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Win Banner */}
      {room.status === "completed" && (
        <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-emerald-200">
          <span className="flex items-center gap-2">
            <Trophy className="w-5 h-5 text-emerald-400 shrink-0" />
            <span>
              {room.mode === "race" && state.winner_name
                ? `${state.winner_name} won the Sudoku race!`
                : "Sudoku Solved!"}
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

      {/* Smart Hint Explanation */}
      {state.last_hint && (
        <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-start gap-2">
          <Lightbulb className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
          <span>{state.last_hint.reason}</span>
        </div>
      )}

      {/* 9x9 Grid */}
      <div className="max-w-[440px] mx-auto w-full aspect-square bg-slate-950 border-2 border-slate-500 rounded-xl overflow-hidden grid grid-cols-9">
        {board.map((row, r) =>
          row.map((val, c) => {
            const isGiven = givens[r][c] !== 0;
            const isWrong = wrongSet.has(`${r},${c}`);
            const isSelected = selected?.[0] === r && selected?.[1] === c;
            const samePeer =
              selected &&
              (selected[0] === r ||
                selected[1] === c ||
                (Math.floor(selected[0] / 3) === Math.floor(r / 3) &&
                  Math.floor(selected[1] / 3) === Math.floor(c / 3)));
            const sameDigit = selectedVal !== 0 && val === selectedVal && !isSelected;
            const pCursor = partnerCursors.get(`${r},${c}`);
            const cellNotes = notes?.[r]?.[c] || [];

            const borderRight =
              c === 2 || c === 5
                ? "border-r-2 border-r-slate-500"
                : c < 8
                ? "border-r border-r-slate-800"
                : "";
            const borderBottom =
              r === 2 || r === 5
                ? "border-b-2 border-b-slate-500"
                : r < 8
                ? "border-b border-b-slate-800"
                : "";

            let bgCls = "bg-slate-950";
            if (isSelected) bgCls = "bg-cyan-500/25";
            else if (sameDigit) bgCls = "bg-emerald-500/20";
            else if (samePeer) bgCls = "bg-slate-900/90";

            return (
              <button
                key={`${r}-${c}`}
                type="button"
                onClick={() => {
                  setSelected([r, c]);
                  onCursor({ row: r, col: c });
                }}
                className={`relative flex items-center justify-center aspect-square ${borderRight} ${borderBottom} ${bgCls} ${
                  pCursor && !isSelected ? CURSOR_RING[pCursor.color] || CURSOR_RING.violet : ""
                } focus:outline-none transition-colors`}
              >
                {val !== 0 ? (
                  <span
                    className={`text-lg sm:text-xl font-bold ${
                      isGiven
                        ? "text-slate-100"
                        : isWrong
                        ? "text-rose-400"
                        : "text-cyan-300"
                    }`}
                  >
                    {val}
                  </span>
                ) : cellNotes.length > 0 ? (
                  <div className="grid grid-cols-3 w-full h-full p-0.5 text-[9px] leading-none text-slate-400">
                    {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => (
                      <span key={n} className="flex items-center justify-center">
                        {cellNotes.includes(n) ? n : ""}
                      </span>
                    ))}
                  </div>
                ) : null}
              </button>
            );
          })
        )}
      </div>

      {/* Controls & Thumb Keypad */}
      <div className="max-w-[440px] mx-auto w-full space-y-2.5">
        <div className="grid grid-cols-4 gap-2">
          <button
            type="button"
            disabled={room.status === "completed"}
            onClick={() => onAction("undo")}
            className="flex flex-col items-center justify-center gap-0.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700 text-[11px] font-medium text-slate-300"
          >
            <RotateCcw className="w-4 h-4" />
            <span>Undo</span>
          </button>
          <button
            type="button"
            disabled={room.status === "completed"}
            onClick={() => handleDigit(0)}
            className="flex flex-col items-center justify-center gap-0.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700 text-[11px] font-medium text-slate-300"
          >
            <Eraser className="w-4 h-4" />
            <span>Erase</span>
          </button>
          <button
            type="button"
            disabled={room.status === "completed"}
            onClick={() => setNotesMode((m) => !m)}
            className={`flex flex-col items-center justify-center gap-0.5 py-2 rounded-xl border text-[11px] font-medium disabled:opacity-40 transition ${
              notesMode
                ? "bg-cyan-500/20 border-cyan-500 text-cyan-200"
                : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-300"
            }`}
          >
            <Pencil className="w-4 h-4" />
            <span>{notesMode ? "Notes ON" : "Notes"}</span>
          </button>
          <button
            type="button"
            disabled={room.status === "completed"}
            onClick={() => onAction("hint")}
            className="flex flex-col items-center justify-center gap-0.5 py-2 rounded-xl bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-40 border border-amber-500/35 text-[11px] font-medium text-amber-200"
          >
            <Lightbulb className="w-4 h-4" />
            <span>Hint</span>
          </button>
        </div>

        <div className="grid grid-cols-9 gap-1.5">
          {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((d) => {
            const done = digitCounts[d] >= 9;
            return (
              <button
                key={d}
                type="button"
                onClick={() => handleDigit(d)}
                className={`py-2.5 sm:py-3 rounded-xl border text-base sm:text-lg font-bold transition ${
                  done
                    ? "bg-slate-900/40 border-slate-800 text-slate-600"
                    : "bg-[#0d1424] hover:bg-slate-800 active:bg-cyan-500/20 border-slate-700 text-slate-100"
                }`}
              >
                {d}
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
