import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Delete,
  Eye,
  Navigation,
  Pencil,
  SkipForward,
  Trophy,
  Volume2,
  VolumeX,
} from "lucide-react";
import type { CrosswordClue, CrosswordProjected, ProjectedRoom } from "../types";
import { PuzzlePictureCard } from "./PuzzlePictureCard";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
  onCursor: (payload: Record<string, unknown>) => void;
}

type SchemeId = "paper" | "coffee" | "botanical" | "sunset" | "midnight";

interface ColorScheme {
  id: SchemeId;
  label: string;
  swatch: string;
  frameCls: string;
  blockBg: string;
  cellBg: string;
  wordBg: string;
  selectedBg: string;
  textColor: string;
  pencilTextColor: string;
  numColor: string;
  borderColor: string;
  wrongText: string;
  revealedText: string;
}

const COLOR_SCHEMES: Record<SchemeId, ColorScheme> = {
  paper: {
    id: "paper",
    label: "NYT Paper",
    swatch: "#f8fafc",
    frameCls: "border-slate-500 shadow-lg",
    blockBg: "#0f172a",
    cellBg: "#fbf9f5",
    wordBg: "#bae6fd",
    selectedBg: "#fde047",
    textColor: "#0f172a",
    pencilTextColor: "#475569",
    numColor: "#1e293b",
    borderColor: "#475569",
    wrongText: "#e11d48",
    revealedText: "#0284c7",
  },
  coffee: {
    id: "coffee",
    label: "Coffeehouse",
    swatch: "#d4a373",
    frameCls: "border-amber-800 shadow-lg",
    blockBg: "#24160e",
    cellBg: "#f5ebe0",
    wordBg: "#e6ccb2",
    selectedBg: "#f4a261",
    textColor: "#2b1d14",
    pencilTextColor: "#7f5539",
    numColor: "#4a2c18",
    borderColor: "#7f5539",
    wrongText: "#dc2626",
    revealedText: "#b45309",
  },
  botanical: {
    id: "botanical",
    label: "Botanical",
    swatch: "#4ade80",
    frameCls: "border-emerald-700 shadow-lg",
    blockBg: "#0c1f14",
    cellBg: "#edf5ec",
    wordBg: "#bbf7d0",
    selectedBg: "#fde68a",
    textColor: "#143020",
    pencilTextColor: "#4a6b57",
    numColor: "#1e462f",
    borderColor: "#2d5a3f",
    wrongText: "#e11d48",
    revealedText: "#059669",
  },
  sunset: {
    id: "sunset",
    label: "Retro Sunset",
    swatch: "#ec4899",
    frameCls: "border-fuchsia-500/80 shadow-lg",
    blockBg: "#12061c",
    cellBg: "#2a1540",
    wordBg: "#6b21a8",
    selectedBg: "#db2777",
    textColor: "#fef3c7",
    pencilTextColor: "#d8b4fe",
    numColor: "#fbcfe8",
    borderColor: "#a855f7",
    wrongText: "#fb7185",
    revealedText: "#fbbf24",
  },
  midnight: {
    id: "midnight",
    label: "Midnight Neon",
    swatch: "#22d3ee",
    frameCls: "border-slate-500",
    blockBg: "#0b1120",
    cellBg: "#131c31",
    wordBg: "#065f46",
    selectedBg: "#0891b2",
    textColor: "#f8fafc",
    pencilTextColor: "#94a3b8",
    numColor: "#cbd5e1",
    borderColor: "#64748b",
    wrongText: "#fb7185",
    revealedText: "#fbbf24",
  },
};

const SCHEME_KEY = "gameroom_crossword_theme";
const SOUND_KEY = "gameroom_crossword_sound";

const QWERTY_ROWS = [
  ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P"],
  ["A", "S", "D", "F", "G", "H", "J", "K", "L"],
  ["Z", "X", "C", "V", "B", "N", "M", "BACK"],
];

const REACTIONS = [
  { emoji: "🙋", text: "Help on this clue!", label: "🙋 Help" },
  { emoji: "🔥", text: "Nice solve!", label: "🔥 Nice!" },
  { emoji: "🤔", text: "Tricky one...", label: "🤔 Hmm" },
  { emoji: "💡", text: "Wait — got an idea!", label: "💡 Idea!" },
];

const CURSOR_RING: Record<string, string> = {
  emerald: "ring-2 ring-inset ring-emerald-400",
  violet: "ring-2 ring-inset ring-violet-400",
  amber: "ring-2 ring-inset ring-amber-400",
  sky: "ring-2 ring-inset ring-sky-400",
};

let _cwSharedAudioCtx: AudioContext | null = null;

function playSynthTones(freqs: number[], durationSec = 0.14) {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    if (!_cwSharedAudioCtx || _cwSharedAudioCtx.state === "closed") {
      _cwSharedAudioCtx = new AudioCtx();
    }
    if (_cwSharedAudioCtx.state === "suspended") {
      _cwSharedAudioCtx.resume().catch(() => {});
    }
    const ctx = _cwSharedAudioCtx;
    freqs.forEach((f, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.value = f;
      const start = ctx.currentTime + idx * 0.075;
      gain.gain.setValueAtTime(0.06, start);
      gain.gain.exponentialRampToValueAtTime(0.001, start + durationSec);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      osc.stop(start + durationSec + 0.02);
    });
  } catch {
    // ignore Web Audio block
  }
}

export const CrosswordBoard: React.FC<Props> = ({ room, playerId, onAction, onCursor }) => {
  const { puzzle, state } = room as ProjectedRoom<
    CrosswordProjected["puzzle"],
    CrosswordProjected["state"]
  >;
  const rows = puzzle.rows;
  const cols = puzzle.cols;
  const mask = puzzle.mask;
  const grid = state.grid;
  const wrongSet = new Set((state.checked_wrong || []).map(([r, c]) => `${r},${c}`));
  const revealedSet = new Set((state.revealed_cells || []).map(([r, c]) => `${r},${c}`));
  const pencilSet = new Set((state.pencil_cells || []).map(([r, c]) => `${r},${c}`));
  const starterSet = new Set((state.starter_cells || []).map(([r, c]) => `${r},${c}`));
  const cwDiff = (puzzle.difficulty || "medium").toLowerCase();
  const solvedClueSet = new Set(state.solved_clue_keys || []);
  const filledClueSet = new Set(state.filled_clue_keys || []);

  const [schemeId, setSchemeId] = useState<SchemeId>(() => {
    try {
      const saved = localStorage.getItem(SCHEME_KEY) as SchemeId;
      return saved && COLOR_SCHEMES[saved] ? saved : "paper";
    } catch {
      return "paper";
    }
  });
  const scheme = COLOR_SCHEMES[schemeId];

  const [soundOn, setSoundOn] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SOUND_KEY) !== "false";
    } catch {
      return true;
    }
  });

  const [pencilMode, setPencilMode] = useState(false);
  const [autoSkip, setAutoSkip] = useState(true);
  const [direction, setDirection] = useState<"across" | "down">("across");
  const [selected, setSelected] = useState<[number, number]>(() => {
    const first = puzzle.clues.across?.[0] || puzzle.clues.down?.[0];
    return first ? [first.row, first.col] : [0, 0];
  });
  const [elapsedSec, setElapsedSec] = useState(0);
  const [flashWordBadge, setFlashWordBadge] = useState<string | null>(null);
  const [dismissedPingId, setDismissedPingId] = useState<string | null>(null);

  const prevSolvedCountRef = useRef<number>((state.solved_clue_keys || []).length);
  const prevPingIdRef = useRef<string | null>(state.last_ping?.id || null);
  const prevStatusRef = useRef<string>(room.status);
  const flashTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (flashTimerRef.current !== null) {
        window.clearTimeout(flashTimerRef.current);
      }
    };
  }, []);

  const allClues = useMemo(
    () => [...(puzzle.clues.across || []), ...(puzzle.clues.down || [])],
    [puzzle.clues]
  );

  // Reset cursor & refs when a new board loads
  useEffect(() => {
    const first = puzzle.clues.across?.[0] || puzzle.clues.down?.[0];
    if (first) {
      setSelected([first.row, first.col]);
      setDirection(first.direction);
    } else {
      setSelected([0, 0]);
    }
    prevSolvedCountRef.current = (state.solved_clue_keys || []).length;
    prevPingIdRef.current = state.last_ping?.id || null;
    prevStatusRef.current = room.status;
    setFlashWordBadge(null);
  }, [puzzle.title, puzzle.rows, puzzle.cols]);

  // Clamp selected inside bounds whenever rows/cols shrink
  useEffect(() => {
    setSelected(([r, c]) => [
      Math.max(0, Math.min(rows - 1, r)),
      Math.max(0, Math.min(cols - 1, c)),
    ]);
  }, [rows, cols]);

  // Elapsed timer
  useEffect(() => {
    if (room.status === "completed" && state.completed_duration_seconds != null) {
      setElapsedSec(state.completed_duration_seconds);
      return;
    }
    const updateElapsed = () => {
      const t0 = Date.parse(state.round_started_at || room.created_at || "");
      if (!Number.isNaN(t0)) {
        setElapsedSec(Math.max(0, Math.floor((Date.now() - t0) / 1000)));
      }
    };
    updateElapsed();
    if (room.status === "completed") return;
    const id = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(id);
  }, [state.round_started_at, state.completed_duration_seconds, room.created_at, room.status]);

  // Detect newly solved words & partner pings & victory fanfare
  useEffect(() => {
    const curCount = (state.solved_clue_keys || []).length;
    if (curCount > prevSolvedCountRef.current && room.status !== "completed") {
      if (soundOn) playSynthTones([523.25, 659.25], 0.14);
      setFlashWordBadge("Word Locked In!");
      if (flashTimerRef.current !== null) {
        window.clearTimeout(flashTimerRef.current);
      }
      flashTimerRef.current = window.setTimeout(() => {
        setFlashWordBadge(null);
        flashTimerRef.current = null;
      }, 1800);
    }
    prevSolvedCountRef.current = curCount;
  }, [state.solved_clue_keys, room.status, soundOn]);

  useEffect(() => {
    const pid = state.last_ping?.id || null;
    if (pid && pid !== prevPingIdRef.current) {
      if (state.last_ping?.from_player_id !== playerId && soundOn) {
        playSynthTones([587.33, 880], 0.12);
      }
      setDismissedPingId(null);
    }
    prevPingIdRef.current = pid;
  }, [state.last_ping, playerId, soundOn]);

  useEffect(() => {
    if (room.status === "completed" && prevStatusRef.current !== "completed" && soundOn) {
      playSynthTones([523.25, 659.25, 783.99, 1046.5], 0.22);
    }
    prevStatusRef.current = room.status;
  }, [room.status, soundOn]);

  const findClueAt = (r: number, c: number, dir: "across" | "down"): CrosswordClue | null =>
    (dir === "across" ? puzzle.clues.across : puzzle.clues.down).find((cl) =>
      dir === "across"
        ? cl.row === r && c >= cl.col && c < cl.col + cl.length
        : cl.col === c && r >= cl.row && r < cl.row + cl.length
    ) || null;

  const activeClue: CrosswordClue | null = useMemo(() => {
    const [sr, sc] = selected;
    return (
      findClueAt(sr, sc, direction) ||
      findClueAt(sr, sc, direction === "across" ? "down" : "across") ||
      null
    );
  }, [selected, direction, puzzle.clues]);

  const selectCell = (r: number, c: number, preferredDir: "across" | "down") => {
    if (mask[r]?.[c] === "#") return;
    const otherDir = preferredDir === "across" ? "down" : "across";
    const resolvedDir = findClueAt(r, c, preferredDir)
      ? preferredDir
      : findClueAt(r, c, otherDir)
      ? otherDir
      : preferredDir;
    setSelected([r, c]);
    setDirection(resolvedDir);
    onCursor({ row: r, col: c, dir: resolvedDir });
  };

  const toggleDirection = () => {
    const [sr, sc] = selected;
    const curDir = activeClue?.direction ?? direction;
    const otherDir = curDir === "across" ? "down" : "across";
    if (!findClueAt(sr, sc, otherDir)) return;
    setDirection(otherDir);
    onCursor({ row: sr, col: sc, dir: otherDir });
  };

  const selectClue = (cl: CrosswordClue) => {
    let targetR = cl.row;
    let targetC = cl.col;
    if (autoSkip) {
      const dr = cl.direction === "down" ? 1 : 0;
      const dc = cl.direction === "across" ? 1 : 0;
      for (let step = 0; step < cl.length; step++) {
        const rr = cl.row + step * dr;
        const cc = cl.col + step * dc;
        const keyRc = `${rr},${cc}`;
        if (!grid[rr]?.[cc] && !starterSet.has(keyRc) && !revealedSet.has(keyRc)) {
          targetR = rr;
          targetC = cc;
          break;
        }
      }
    }
    setDirection(cl.direction);
    setSelected([targetR, targetC]);
    onCursor({ row: targetR, col: targetC, dir: cl.direction });
  };

  const activeWordCells = useMemo(() => {
    const s = new Set<string>();
    if (!activeClue) return s;
    for (let i = 0; i < activeClue.length; i++) {
      const rr = activeClue.direction === "across" ? activeClue.row : activeClue.row + i;
      const cc = activeClue.direction === "across" ? activeClue.col + i : activeClue.col;
      s.add(`${rr},${cc}`);
    }
    return s;
  }, [activeClue]);

  const partnerCursors = new Map<string, { color: string; name: string }>();
  Object.entries(state.cursors || {}).forEach(([pid, cur]) => {
    if (pid !== playerId && cur.row !== null && cur.col !== null) {
      partnerCursors.set(`${cur.row},${cur.col}`, { color: cur.color, name: cur.name });
    }
  });

  const moveCursorAfterInput = (fromR: number, fromC: number) => {
    if (!activeClue) return;
    const dr = activeClue.direction === "down" ? 1 : 0;
    const dc = activeClue.direction === "across" ? 1 : 0;
    const curIdx =
      activeClue.direction === "across" ? fromC - activeClue.col : fromR - activeClue.row;

    setDirection(activeClue.direction);

    if (autoSkip) {
      for (let step = curIdx + 1; step < activeClue.length; step++) {
        const rr = activeClue.row + step * dr;
        const cc = activeClue.col + step * dc;
        const keyRc = `${rr},${cc}`;
        if (!grid[rr]?.[cc] && !starterSet.has(keyRc) && !revealedSet.has(keyRc)) {
          setSelected([rr, cc]);
          onCursor({ row: rr, col: cc, dir: activeClue.direction });
          return;
        }
      }
      return;
    }

    for (let step = curIdx + 1; step < activeClue.length; step++) {
      const rr = activeClue.row + step * dr;
      const cc = activeClue.col + step * dc;
      const keyRc = `${rr},${cc}`;
      if (!starterSet.has(keyRc) && !revealedSet.has(keyRc)) {
        setSelected([rr, cc]);
        onCursor({ row: rr, col: cc, dir: activeClue.direction });
        return;
      }
    }
    if (curIdx + 1 < activeClue.length) {
      const rr = activeClue.row + (curIdx + 1) * dr;
      const cc = activeClue.col + (curIdx + 1) * dc;
      setSelected([rr, cc]);
      onCursor({ row: rr, col: cc, dir: activeClue.direction });
    }
  };

  const stepCursorBack = () => {
    if (!activeClue) return null;
    const [sr, sc] = selected;
    const dr = activeClue.direction === "down" ? 1 : 0;
    const dc = activeClue.direction === "across" ? 1 : 0;
    const curIdx = activeClue.direction === "across" ? sc - activeClue.col : sr - activeClue.row;
    if (curIdx <= 0) return null;
    const nr = activeClue.row + (curIdx - 1) * dr;
    const nc = activeClue.col + (curIdx - 1) * dc;
    setDirection(activeClue.direction);
    setSelected([nr, nc]);
    onCursor({ row: nr, col: nc, dir: activeClue.direction });
    return [nr, nc] as [number, number];
  };

  const handleLetter = (key: string) => {
    if (room.status === "completed") return;
    const [sr, sc] = selected;
    if (sr < 0 || sr >= rows || sc < 0 || sc >= cols || mask[sr]?.[sc] === "#") return;
    const curKey = `${sr},${sc}`;
    if (starterSet.has(curKey) || revealedSet.has(curKey)) {
      if (key === "BACK") stepCursorBack();
      else if (key !== "DEL") moveCursorAfterInput(sr, sc);
      return;
    }
    if (key === "DEL") {
      if (grid[sr]?.[sc]) {
        onAction("set_cell", { row: sr, col: sc, value: "", pencil: false });
      }
      return;
    }
    if (key === "BACK") {
      if (grid[sr]?.[sc]) {
        onAction("set_cell", { row: sr, col: sc, value: "", pencil: false });
      } else {
        const prevCell = stepCursorBack();
        if (prevCell) {
          const prevKey = `${prevCell[0]},${prevCell[1]}`;
          if (!starterSet.has(prevKey) && !revealedSet.has(prevKey) && grid[prevCell[0]]?.[prevCell[1]]) {
            onAction("set_cell", { row: prevCell[0], col: prevCell[1], value: "", pencil: false });
          }
        }
      }
      return;
    }
    const ch = key.toUpperCase();
    if (ch.length === 1 && ch >= "A" && ch <= "Z") {
      onAction("set_cell", { row: sr, col: sc, value: ch, pencil: pencilMode });
      moveCursorAfterInput(sr, sc);
    }
  };

  const jumpClue = (delta: 1 | -1) => {
    if (allClues.length === 0) return;
    const idx = activeClue
      ? allClues.findIndex(
          (c) => c.number === activeClue.number && c.direction === activeClue.direction
        )
      : -1;
    const nextIdx = (idx + delta + allClues.length) % allClues.length;
    selectClue(allClues[nextIdx]);
  };

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        document.activeElement &&
        ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
      ) {
        return;
      }
      const curDir = activeClue?.direction ?? direction;
      if (e.key === "Backspace") {
        e.preventDefault();
        handleLetter("BACK");
      } else if (e.key === "Delete") {
        e.preventDefault();
        handleLetter("DEL");
      } else if (e.key === " " || e.key === "Tab") {
        e.preventDefault();
        if (e.key === "Tab") {
          jumpClue(e.shiftKey ? -1 : 1);
        } else {
          toggleDirection();
        }
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        for (let rr = selected[0] - 1; rr >= 0; rr--) {
          if (mask[rr]?.[selected[1]] !== "#") {
            selectCell(rr, selected[1], curDir);
            break;
          }
        }
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        for (let rr = selected[0] + 1; rr < rows; rr++) {
          if (mask[rr]?.[selected[1]] !== "#") {
            selectCell(rr, selected[1], curDir);
            break;
          }
        }
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        for (let cc = selected[1] - 1; cc >= 0; cc--) {
          if (mask[selected[0]]?.[cc] !== "#") {
            selectCell(selected[0], cc, curDir);
            break;
          }
        }
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        for (let cc = selected[1] + 1; cc < cols; cc++) {
          if (mask[selected[0]]?.[cc] !== "#") {
            selectCell(selected[0], cc, curDir);
            break;
          }
        }
      } else if (e.key.length === 1 && /^[a-zA-Z]$/.test(e.key)) {
        e.preventDefault();
        handleLetter(e.key);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const handleCellTap = (r: number, c: number) => {
    if (mask[r]?.[c] === "#") return;
    if (selected[0] === r && selected[1] === c) {
      toggleDirection();
    } else {
      selectCell(r, c, activeClue?.direction ?? direction);
    }
  };

  const wordCellsPayload = () => {
    if (!activeClue) return [];
    const pts: [number, number][] = [];
    for (let i = 0; i < activeClue.length; i++) {
      pts.push([
        activeClue.direction === "across" ? activeClue.row : activeClue.row + i,
        activeClue.direction === "across" ? activeClue.col + i : activeClue.col,
      ]);
    }
    return pts;
  };

  const selectScheme = (id: SchemeId) => {
    setSchemeId(id);
    try {
      localStorage.setItem(SCHEME_KEY, id);
    } catch {
      // ignore
    }
  };

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    try {
      localStorage.setItem(SOUND_KEY, next ? "true" : "false");
    } catch {
      // ignore
    }
  };

  const formatTimer = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  };

  const pctFilled =
    state.total_play_cells > 0
      ? Math.round((state.filled_count / state.total_play_cells) * 100)
      : 0;

  const gridMaxWidth =
    cols <= 7 ? "360px" : cols <= 9 ? "420px" : cols <= 11 ? "480px" : cols <= 13 ? "530px" : "580px";

  const showPingBanner =
    state.last_ping &&
    state.last_ping.id !== dismissedPingId &&
    state.last_ping.from_player_id !== playerId;

  return (
    <div className="space-y-3 select-none relative">
      <style>{`
        @keyframes cwConfettiFall {
          0% { transform: translateY(-10px) rotate(0deg); opacity: 1; }
          100% { transform: translateY(180px) rotate(360deg); opacity: 0; }
        }
      `}</style>

      {/* Header: Title, Progress, Timer, Color Scheme Switcher */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-bold text-slate-100">{puzzle.title}</span>
            <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[10px] font-semibold">
              {rows}×{cols} · {puzzle.theme}
            </span>
            <span
              className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                cwDiff === "easy"
                  ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/35"
                  : cwDiff === "hard"
                  ? "bg-rose-500/15 text-rose-300 border border-rose-500/35"
                  : "bg-cyan-500/15 text-cyan-300 border border-cyan-500/35"
              }`}
            >
              {cwDiff}
            </span>
            {flashWordBadge && (
              <span className="px-2 py-0.5 rounded-full bg-emerald-500/20 border border-emerald-400/50 text-emerald-200 text-[10px] font-bold animate-pulse">
                ✨ {flashWordBadge}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Color Scheme Picker */}
            <div className="flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 border border-slate-800">
              {(Object.values(COLOR_SCHEMES) as ColorScheme[]).map((sc) => (
                <button
                  key={sc.id}
                  type="button"
                  onClick={() => selectScheme(sc.id)}
                  title={`Theme: ${sc.label}`}
                  className={`w-4 h-4 rounded-full border transition ${
                    schemeId === sc.id
                      ? "ring-2 ring-cyan-400 scale-110 border-white"
                      : "border-slate-600 opacity-75 hover:opacity-100"
                  }`}
                  style={{ backgroundColor: sc.swatch }}
                />
              ))}
              <span className="ml-1 text-[10px] text-slate-300 hidden sm:inline">{scheme.label}</span>
            </div>

            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 border border-slate-800 font-mono text-[11px] text-slate-300">
              <Clock className="w-3 h-3 text-cyan-400" />
              {formatTimer(elapsedSec)}
            </span>

            <button
              type="button"
              onClick={toggleSound}
              title={soundOn ? "Mute chimes" : "Enable chimes"}
              className="p-1.5 rounded-lg bg-slate-900 border border-slate-800 text-slate-300 hover:text-slate-100"
            >
              {soundOn ? <Volume2 className="w-3.5 h-3.5 text-emerald-400" /> : <VolumeX className="w-3.5 h-3.5 text-slate-500" />}
            </button>
          </div>
        </div>

        {/* Progress Bar + Toolbar Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-1 min-w-[160px]">
            <div className="flex-1 h-1.5 rounded-full bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-emerald-400 transition-all duration-300"
                style={{ width: `${pctFilled}%` }}
              />
            </div>
            <span className="text-[11px] text-slate-400 font-mono shrink-0">
              {pctFilled}% ({solvedClueSet.size}/{allClues.length} words)
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setPencilMode((m) => !m)}
              className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs font-semibold transition ${
                pencilMode
                  ? "bg-amber-500/20 border-amber-400 text-amber-200"
                  : "bg-slate-800 border-slate-700 text-slate-300"
              }`}
              title="Toggle Pencil draft mode"
            >
              <Pencil className="w-3 h-3" />
              <span>{pencilMode ? "Pencil ON" : "Ink"}</span>
            </button>
            <button
              type="button"
              onClick={() => setAutoSkip((a) => !a)}
              className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs transition ${
                autoSkip
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                  : "bg-slate-800 border-slate-700 text-slate-400"
              }`}
              title="Skip already-filled squares when typing"
            >
              <SkipForward className="w-3 h-3" />
              <span className="hidden sm:inline">Skip Filled</span>
            </button>
            <button
              type="button"
              disabled={room.status === "completed"}
              onClick={() => onAction("check")}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 border border-slate-700 text-xs text-slate-200"
            >
              <CheckCircle2 className="w-3.5 h-3.5 text-cyan-400" />
              <span>Check</span>
            </button>
            <button
              type="button"
              disabled={room.status === "completed"}
              onClick={() => onAction("hint", { kind: "letter", row: selected[0], col: selected[1] })}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-40 border border-amber-500/35 text-xs text-amber-200"
            >
              <Eye className="w-3 h-3" />
              <span>Letter</span>
            </button>
            <button
              type="button"
              disabled={room.status === "completed"}
              onClick={() => onAction("hint", { kind: "word", cells: wordCellsPayload() })}
              className="px-2 py-1 rounded-lg bg-amber-500/10 hover:bg-amber-500/20 disabled:opacity-40 border border-amber-500/35 text-xs text-amber-200"
            >
              Word
            </button>
          </div>
        </div>
      </div>

      {/* Partner Ping Banner with Jump-to-Clue */}
      {showPingBanner && state.last_ping && (
        <div className="p-2.5 rounded-xl bg-violet-500/15 border border-violet-500/40 flex flex-wrap items-center justify-between gap-2 text-xs text-violet-100">
          <span>
            <strong>{state.last_ping.from_name}</strong> {state.last_ping.emoji} {state.last_ping.text}
          </span>
          <div className="flex items-center gap-1.5">
            {state.last_ping.row !== null && state.last_ping.col !== null && (
              <button
                type="button"
                onClick={() => {
                  const p = state.last_ping!;
                  setDirection(p.direction || "across");
                  setSelected([p.row!, p.col!]);
                  onCursor({ row: p.row!, col: p.col!, dir: p.direction || "across" });
                  setDismissedPingId(p.id);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-violet-500 hover:bg-violet-400 text-slate-950 font-bold"
              >
                <Navigation className="w-3 h-3" />
                <span>
                  Jump to {state.last_ping.clue_number} {state.last_ping.direction}
                </span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setDismissedPingId(state.last_ping!.id)}
              className="px-2 py-1 rounded-lg bg-slate-800 text-slate-300"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Win Confetti + Co-op Recap Banner */}
      {room.status === "completed" && (
        <div className="relative overflow-hidden p-4 rounded-2xl bg-emerald-500/15 border border-emerald-500/40 space-y-2">
          <div className="pointer-events-none absolute inset-x-0 top-0 flex justify-around">
            {["#34d399", "#fbbf24", "#38bdf8", "#f472b6", "#a78bfa", "#34d399", "#fbbf24"].map(
              (col, i) => (
                <span
                  key={i}
                  className="w-2 h-3 rounded-xs"
                  style={{
                    backgroundColor: col,
                    animation: `cwConfettiFall ${1.4 + (i % 3) * 0.4}s ease-out infinite`,
                    animationDelay: `${i * 0.12}s`,
                  }}
                />
              )
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-bold text-emerald-200">
              <Trophy className="w-5 h-5 text-emerald-400 shrink-0" />
              <span>Crossword Complete in {formatTimer(elapsedSec)}!</span>
            </div>
            <span className="text-xs text-emerald-300">Hints used: {state.hints_used}</span>
          </div>
          {state.contributions && state.contributions.length > 0 && (
            <div className="flex flex-wrap gap-2 text-xs">
              {state.contributions.map((ct) => (
                <span
                  key={ct.id}
                  className="px-2.5 py-1 rounded-lg bg-slate-950/60 border border-emerald-500/30 text-slate-200"
                >
                  <strong>{ct.name}:</strong> {ct.cells_filled} square(s)
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {state.status_msg && room.status !== "completed" && (
        <div className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-cyan-200">
          {state.status_msg}
        </div>
      )}

      <PuzzlePictureCard
        imageUrl={puzzle.image_data_url}
        caption={puzzle.image_caption}
        subject={puzzle.image_subject}
      />

      {/* Active Clue Bar + Quick Co-op Reactions */}
      <div className="space-y-2">
        <div className="bg-[#0d1424] border border-slate-700 rounded-xl px-2.5 py-2 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => jumpClue(-1)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 shrink-0"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <div
            className="flex-1 min-w-0 text-center cursor-pointer"
            onClick={toggleDirection}
          >
            {activeClue ? (
              <>
                <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-400 mr-1.5">
                  {activeClue.number} {activeClue.direction}
                </span>
                <span className="text-xs sm:text-sm font-medium text-slate-100">
                  {activeClue.clue}
                  {cwDiff !== "hard" ? ` (${activeClue.length})` : ""}
                </span>
              </>
            ) : (
              <span className="text-xs text-slate-400">Tap any square to start</span>
            )}
          </div>
          <button
            type="button"
            onClick={() => jumpClue(1)}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 shrink-0"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>

        {/* Quick Reaction Pills */}
        {room.status !== "completed" && (
          <div className="flex flex-wrap items-center justify-center gap-1.5">
            {REACTIONS.map((rx) => (
              <button
                key={rx.label}
                type="button"
                onClick={() =>
                  onAction("ping_clue", {
                    emoji: rx.emoji,
                    text: rx.text,
                    clue_number: activeClue?.number ?? null,
                    direction: activeClue?.direction ?? direction,
                    row: selected[0],
                    col: selected[1],
                  })
                }
                className="px-2.5 py-1 rounded-full bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] font-medium text-slate-300 transition"
              >
                {rx.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Grid + Clue Lists */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-7 space-y-3">
          <div
            className={`mx-auto w-full border-2 rounded-lg overflow-hidden grid ${scheme.frameCls}`}
            style={{
              maxWidth: gridMaxWidth,
              gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
              backgroundColor: scheme.blockBg,
            }}
          >
            {grid.map((row, r) =>
              row.map((letter, c) => {
                const isBlock = mask[r][c] === "#";
                if (isBlock) {
                  return (
                    <div
                      key={`${r}-${c}`}
                      className="aspect-square"
                      style={{
                        backgroundColor: scheme.blockBg,
                        border: `1px solid ${scheme.blockBg}`,
                      }}
                    />
                  );
                }
                const num = puzzle.numbers[r][c];
                const isSelected = selected[0] === r && selected[1] === c;
                const inWord = activeWordCells.has(`${r},${c}`);
                const isWrong = wrongSet.has(`${r},${c}`);
                const isRevealed = revealedSet.has(`${r},${c}`);
                const isPencil = pencilSet.has(`${r},${c}`);
                const isStarter = starterSet.has(`${r},${c}`);
                const pCur = partnerCursors.get(`${r},${c}`);

                const cellBackground = isSelected
                  ? scheme.selectedBg
                  : inWord
                  ? scheme.wordBg
                  : scheme.cellBg;

                const letterColor = isWrong
                  ? scheme.wrongText
                  : isStarter || isRevealed
                  ? scheme.revealedText
                  : isPencil
                  ? scheme.pencilTextColor
                  : scheme.textColor;

                const fontSizeCls =
                  cols <= 7
                    ? "text-lg sm:text-xl"
                    : cols <= 11
                    ? "text-sm sm:text-base"
                    : "text-xs sm:text-sm";

                return (
                  <button
                    key={`${r}-${c}`}
                    type="button"
                    onClick={() => handleCellTap(r, c)}
                    style={{
                      backgroundColor: cellBackground,
                      border: `1.5px solid ${scheme.borderColor}`,
                    }}
                    className={`relative aspect-square flex items-center justify-center ${
                      pCur && !isSelected ? CURSOR_RING[pCur.color] || CURSOR_RING.violet : ""
                    } focus:outline-none`}
                  >
                    {num > 0 && (
                      <span
                        className="absolute top-0.5 left-0.5 leading-none font-bold"
                        style={{
                          fontSize: cols >= 13 ? "8px" : "10px",
                          color: scheme.numColor,
                        }}
                      >
                        {num}
                      </span>
                    )}
                    {isPencil && letter && (
                      <span className="absolute top-0.5 right-0.5 w-1.5 h-1.5 rounded-full bg-amber-400" />
                    )}
                    <span
                      className={`font-bold ${fontSizeCls} ${isPencil ? "italic font-medium" : ""}`}
                      style={{ color: letterColor }}
                    >
                      {letter}
                    </span>
                  </button>
                );
              })
            )}
          </div>

          {/* Touch QWERTY keypad */}
          <div className="max-w-[460px] mx-auto w-full space-y-1.5">
            {QWERTY_ROWS.map((rowKeys, ri) => (
              <div key={ri} className="flex justify-center gap-1">
                {rowKeys.map((k) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => handleLetter(k)}
                    className={`${
                      k === "BACK" ? "px-3" : "flex-1 max-w-[40px]"
                    } h-10 rounded-lg bg-slate-800 hover:bg-slate-700 active:bg-cyan-500/25 border border-slate-700 text-xs sm:text-sm font-bold text-slate-100 flex items-center justify-center`}
                  >
                    {k === "BACK" ? <Delete className="w-4 h-4" /> : k}
                  </button>
                ))}
              </div>
            ))}
          </div>
        </div>

        {/* Across & Down Clue Lists with Auto-Strikethrough & Solved Checkmarks */}
        <div className="lg:col-span-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 gap-3">
          {(["across", "down"] as const).map((dirKey) => (
            <div
              key={dirKey}
              className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-1 max-h-72 overflow-y-auto"
            >
              <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-400 pb-1">
                {dirKey} ({puzzle.clues[dirKey].length})
              </div>
              {puzzle.clues[dirKey].map((cl) => {
                const isAct =
                  activeClue?.number === cl.number && activeClue?.direction === cl.direction;
                const ckey = `${cl.number}-${cl.direction}`;
                const isSolved = solvedClueSet.has(ckey);
                const isFilled = filledClueSet.has(ckey);
                return (
                  <button
                    key={`${dirKey}-${cl.number}`}
                    type="button"
                    onClick={() => selectClue(cl)}
                    className={`w-full text-left px-2 py-1 rounded-lg text-xs flex items-start justify-between gap-1.5 transition ${
                      isAct
                        ? "bg-emerald-500/15 text-emerald-200 border border-emerald-500/35"
                        : isFilled
                        ? "text-slate-500 hover:bg-slate-800/50 border border-transparent"
                        : "text-slate-300 hover:bg-slate-800/70 border border-transparent"
                    }`}
                  >
                    <span className={isFilled && !isAct ? "line-through" : ""}>
                      <span className="font-bold mr-1.5">{cl.number}.</span>
                      <span>{cl.clue}</span>
                    </span>
                    {isSolved && <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />}
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
