import React, { useEffect, useRef, useState } from "react";
import { CornerDownLeft, Delete, RefreshCw, Trophy } from "lucide-react";
import type { ProjectedRoom, WordleProjected, WordleStatus } from "../types";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
}

const KEY_ROWS = [
  ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P"],
  ["A", "S", "D", "F", "G", "H", "J", "K", "L"],
  ["ENTER", "Z", "X", "C", "V", "B", "N", "M", "BACK"],
];

const TILE_CLS: Record<WordleStatus, string> = {
  green: "bg-emerald-600 border-emerald-500 text-white",
  yellow: "bg-amber-500 border-amber-400 text-slate-950",
  gray: "bg-slate-700 border-slate-600 text-slate-200",
};

const RANK: Record<WordleStatus, number> = { gray: 1, yellow: 2, green: 3 };

export const WordleBoard: React.FC<Props> = ({ room, playerId, onAction }) => {
  const { puzzle, state } = room as ProjectedRoom<WordleProjected["puzzle"], WordleProjected["state"]>;
  const [draftLetters, setDraftLetters] = useState<string[]>(["", "", "", "", ""]);
  const [cursor, setCursor] = useState<number>(0);
  const [customWord, setCustomWord] = useState("");
  const [confirmCustom, setConfirmCustom] = useState(false);
  const [localMsg, setLocalMsg] = useState<string | null>(null);

  const guesses = state.guesses || [];
  const finished = state.won || state.lost;
  const isRowFull = draftLetters.every((ch) => ch.length === 1);
  const prevGuessesLenRef = useRef(guesses.length);
  const prevBoardKeyRef = useRef(`${room.room_code}:${puzzle.title}`);

  // Reset draft only when a new board starts or our own guess lands
  useEffect(() => {
    const boardKey = `${room.room_code}:${puzzle.title}`;
    if (boardKey !== prevBoardKeyRef.current || guesses.length === 0) {
      prevBoardKeyRef.current = boardKey;
      prevGuessesLenRef.current = guesses.length;
      setDraftLetters(["", "", "", "", ""]);
      setCursor(0);
      setLocalMsg(null);
      setConfirmCustom(false);
      return;
    }
    if (guesses.length > prevGuessesLenRef.current) {
      const latest = guesses[guesses.length - 1];
      const submittedByMe =
        room.mode === "race" || !latest?.by_player_id || latest.by_player_id === playerId;
      prevGuessesLenRef.current = guesses.length;
      if (submittedByMe) {
        setDraftLetters(["", "", "", "", ""]);
        setCursor(0);
        setLocalMsg(null);
      }
    }
  }, [guesses, puzzle.title, room.room_code, room.mode, playerId]);

  useEffect(() => {
    if (!confirmCustom) return;
    const id = window.setTimeout(() => setConfirmCustom(false), 3000);
    return () => window.clearTimeout(id);
  }, [confirmCustom]);

  const keyStates: Record<string, WordleStatus> = {};
  for (const row of guesses) {
    for (let i = 0; i < 5; i++) {
      const ch = row.word[i];
      const st = row.statuses[i];
      if (!keyStates[ch] || RANK[st] > RANK[keyStates[ch]]) {
        keyStates[ch] = st;
      }
    }
  }

  const handleKey = (key: string) => {
    if (finished) return;
    setLocalMsg(null);
    if (key === "BACK") {
      if (draftLetters[cursor]) {
        setDraftLetters((prev) => {
          const next = [...prev];
          next[cursor] = "";
          return next;
        });
      } else if (cursor > 0) {
        const prevIdx = cursor - 1;
        setDraftLetters((prev) => {
          const next = [...prev];
          next[prevIdx] = "";
          return next;
        });
        setCursor(prevIdx);
      }
      return;
    }
    if (key === "DEL") {
      setDraftLetters((prev) => {
        const next = [...prev];
        next[cursor] = "";
        return next;
      });
      return;
    }
    if (key === "LEFT") {
      setCursor((c) => Math.max(0, c - 1));
      return;
    }
    if (key === "RIGHT") {
      setCursor((c) => Math.min(4, c + 1));
      return;
    }
    if (key === "ENTER") {
      if (!isRowFull) {
        const firstEmpty = draftLetters.findIndex((ch) => !ch);
        if (firstEmpty !== -1) setCursor(firstEmpty);
        setLocalMsg("Need 5 letters");
        return;
      }
      onAction("submit_guess", { word: draftLetters.join("") });
      return;
    }
    if (key.length === 1 && key >= "A" && key <= "Z") {
      const next = [...draftLetters];
      next[cursor] = key;
      setDraftLetters(next);
      let nextPos = -1;
      for (let i = cursor + 1; i < 5; i++) {
        if (!next[i]) {
          nextPos = i;
          break;
        }
      }
      setCursor(nextPos !== -1 ? nextPos : Math.min(4, cursor + 1));
    }
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        document.activeElement &&
        ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName)
      ) {
        return;
      }
      if (e.key === "Enter") {
        e.preventDefault();
        handleKey("ENTER");
      } else if (e.key === "Backspace") {
        e.preventDefault();
        handleKey("BACK");
      } else if (e.key === "Delete") {
        e.preventDefault();
        handleKey("DEL");
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        handleKey("LEFT");
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        handleKey("RIGHT");
      } else if (e.key.length === 1 && /^[a-zA-Z]$/.test(e.key)) {
        e.preventDefault();
        handleKey(e.key.toUpperCase());
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  return (
    <div className="space-y-4 select-none max-w-xl mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div>
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          <span className="ml-2 px-2 py-0.5 rounded bg-slate-800 text-slate-300 uppercase text-[10px]">
            {room.mode === "race" ? "Race (Spoiler-Free)" : "Co-op"}
          </span>
        </div>
        <span className="text-slate-400">{guesses.length} / 6 guesses</span>
      </div>

      {/* Partner Spoiler-Free Progress in Race Mode */}
      {room.mode === "race" && state.partner_grids && state.partner_grids.length > 0 && (
        <div className="flex flex-wrap gap-3">
          {state.partner_grids.map((pg) => (
            <div
              key={pg.id}
              className="bg-[#0d1424] border border-slate-800 rounded-xl p-2.5 flex items-center gap-3"
            >
              <div className="text-xs space-y-0.5">
                <div className="font-semibold text-slate-200">{pg.name}</div>
                <div className="text-[11px] text-slate-400">
                  {pg.won ? `Won in ${pg.color_grid.length}!` : pg.lost ? "Used 6/6" : `${pg.color_grid.length}/6`}
                </div>
              </div>
              <div className="space-y-1">
                {Array.from({ length: 6 }).map((_, rIdx) => {
                  const rowCols = pg.color_grid[rIdx];
                  return (
                    <div key={rIdx} className="flex gap-1">
                      {Array.from({ length: 5 }).map((__, cIdx) => {
                        const st = rowCols?.[cIdx];
                        return (
                          <span
                            key={cIdx}
                            className={`w-2.5 h-2.5 rounded-xs ${
                              st === "green"
                                ? "bg-emerald-500"
                                : st === "yellow"
                                ? "bg-amber-400"
                                : st === "gray"
                                ? "bg-slate-600"
                                : "bg-slate-800"
                            }`}
                          />
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Race Winner In-Progress Notice */}
      {room.mode === "race" && state.winner_name && !finished && (
        <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/40 text-xs text-amber-200 font-semibold text-center">
          {state.winner_name} solved the word! Keep guessing to finish your own board — the answer stays hidden until you finish.
        </div>
      )}

      {/* Win/Loss Banner */}
      {(state.won || state.lost) && (
        <div
          className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-2 text-sm font-semibold ${
            state.won
              ? "bg-emerald-500/15 border-emerald-500/40 text-emerald-200"
              : "bg-rose-500/15 border-rose-500/40 text-rose-200"
          }`}
        >
          <span className="flex items-center gap-2">
            <Trophy className="w-4 h-4 shrink-0" />
            {state.won
              ? `Solved in ${guesses.length}/6! Word: ${puzzle.target}`
              : `Out of guesses! The word was ${puzzle.target}.`}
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

      {localMsg && (
        <div className="text-center text-xs font-semibold text-amber-300">{localMsg}</div>
      )}

      {/* 6x5 Wordle Grid + Side Enter Button */}
      <div className="flex items-center justify-center gap-3">
        <div className="space-y-1.5 w-full max-w-[300px]">
          {Array.from({ length: 6 }).map((_, rIdx) => {
            const submitted = guesses[rIdx];
            const isCurrent = !finished && rIdx === guesses.length;
            return (
              <div key={rIdx} className="grid grid-cols-5 gap-1.5">
                {Array.from({ length: 5 }).map((__, cIdx) => {
                  const ch = submitted
                    ? submitted.word[cIdx]
                    : isCurrent
                    ? draftLetters[cIdx] || ""
                    : "";
                  const st = submitted?.statuses[cIdx];
                  const isSelected = isCurrent && cIdx === cursor;

                  if (isCurrent) {
                    return (
                      <button
                        key={cIdx}
                        type="button"
                        aria-label={`Letter ${cIdx + 1}`}
                        onClick={() => {
                          setCursor(cIdx);
                          setLocalMsg(null);
                        }}
                        className={`relative aspect-square rounded-lg border-2 flex items-center justify-center text-2xl font-extrabold uppercase transition cursor-pointer ${
                          isSelected
                            ? "ring-2 ring-cyan-400 border-cyan-400 bg-slate-900 text-slate-100"
                            : ch
                            ? "bg-slate-900 border-slate-400 hover:border-slate-300 text-slate-100"
                            : "bg-slate-950 border-slate-800 hover:border-slate-500 text-slate-600"
                        }`}
                      >
                        {ch}
                        {!ch && isSelected && (
                          <span className="absolute bottom-2 w-4 h-0.5 rounded-full bg-cyan-400/80" />
                        )}
                      </button>
                    );
                  }

                  return (
                    <div
                      key={cIdx}
                      className={`aspect-square rounded-lg border-2 flex items-center justify-center text-2xl font-extrabold uppercase transition ${
                        st
                          ? TILE_CLS[st]
                          : ch
                          ? "bg-slate-900 border-slate-400 text-slate-100"
                          : "bg-slate-950 border-slate-800 text-slate-600"
                      }`}
                    >
                      {ch}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </div>

        <button
          type="button"
          aria-label="Submit guess"
          disabled={finished}
          onClick={() => handleKey("ENTER")}
          className={`flex flex-col items-center justify-center gap-1 px-3 py-4 rounded-xl border-2 text-xs font-bold shrink-0 transition ${
            isRowFull && !finished
              ? "bg-emerald-500 hover:bg-emerald-400 border-emerald-400 text-slate-950 shadow-lg shadow-emerald-500/20"
              : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300 disabled:opacity-40 disabled:pointer-events-none"
          }`}
        >
          <CornerDownLeft className="w-5 h-5" />
          <span>Enter</span>
        </button>
      </div>

      {/* QWERTY Touch Keyboard */}
      <div className="space-y-1.5 max-w-[440px] mx-auto">
        {KEY_ROWS.map((rk, ri) => (
          <div key={ri} className="flex justify-center gap-1">
            {rk.map((k) => {
              const st = keyStates[k];
              const isWide = k === "ENTER" || k === "BACK";
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => handleKey(k)}
                  className={`${
                    isWide ? "px-2.5 text-[11px]" : "flex-1 max-w-[40px] text-sm"
                  } h-11 rounded-lg border font-bold flex items-center justify-center transition ${
                    st
                      ? TILE_CLS[st]
                      : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-100"
                  }`}
                >
                  {k === "BACK" ? (
                    <Delete className="w-4 h-4" />
                  ) : k === "ENTER" ? (
                    <CornerDownLeft className="w-4 h-4" />
                  ) : (
                    k
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      {/* Optional: challenge partner with your own custom 5-letter word */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (customWord.length !== 5) return;
          if (guesses.length > 0 && !finished && !confirmCustom) {
            setConfirmCustom(true);
            return;
          }
          setConfirmCustom(false);
          onAction("new_round", { custom_word: customWord });
          setCustomWord("");
        }}
        className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 flex flex-wrap items-center gap-2"
      >
        <span className="text-xs text-slate-400">Send partner a custom 5-letter word:</span>
        <input
          type="password"
          autoComplete="off"
          maxLength={5}
          value={customWord}
          onChange={(e) => {
            setCustomWord(e.target.value.toUpperCase().replace(/[^A-Z]/g, ""));
            setConfirmCustom(false);
          }}
          placeholder="5-LETTER"
          className="w-28 px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono uppercase text-slate-100 focus:outline-none focus:border-emerald-500"
        />
        <button
          type="submit"
          disabled={customWord.length !== 5}
          className={`px-3 py-1 rounded-lg disabled:opacity-40 text-xs font-bold transition ${
            confirmCustom
              ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
              : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
          }`}
        >
          {confirmCustom ? "Confirm Reset & Launch?" : "Launch Custom Wordle"}
        </button>
      </form>
    </div>
  );
};
