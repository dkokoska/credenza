import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Bot,
  Clock,
  Flag,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  RotateCw,
  Send,
  Sparkles,
  Trophy,
  Volume2,
  VolumeX,
} from "lucide-react";
import { gamesApi } from "../api";
import type { ProjectedRoom, WordHuntProjected, WordHuntWordItem } from "../types";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
}

const WordHuntBotBar: React.FC<{
  roomCode: string;
  playerId: string;
  isPaused: boolean;
}> = ({ roomCode, playerId, isPaused }) => {
  const [busy, setBusy] = useState(false);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const handleBotPlay = async () => {
    setBusy(true);
    setStatusNote(null);
    try {
      const res = await gamesApi.botPlay(roomCode, { player_id: playerId, difficulty: "sharp" });
      const count = res.submitted_words?.length ?? 0;
      setStatusNote(
        res.quip ? `Local Bot (+${count} words): "${res.quip}"` : `Local Bot submitted ${count} words.`
      );
    } catch (e) {
      setStatusNote(e instanceof Error ? e.message : "Local Bot failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="inline-flex items-center gap-1.5">
      <button
        type="button"
        disabled={busy || isPaused}
        onClick={handleBotPlay}
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold border bg-emerald-500/15 hover:bg-emerald-500/25 disabled:opacity-50 border-emerald-500/40 text-emerald-200 transition-colors"
        title={isPaused ? "Resume timer first" : "Have Local Bot submit a rival burst of words"}
      >
        {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Bot className="w-3.5 h-3.5" />}
        <span>Bot Rival</span>
      </button>
      {statusNote && (
        <span className="hidden sm:inline text-[11px] text-emerald-300/90 max-w-[220px] truncate" title={statusNote}>
          {statusNote}
        </span>
      )}
    </div>
  );
};

const SOUND_KEY = "gameroom_boggle_sound";
const BOGGLE_THEME_KEY = "gameroom_wordhunt_theme";

type BoggleThemeId = "wood" | "felt" | "neon" | "sunset";

interface BoggleTheme {
  id: BoggleThemeId;
  label: string;
  swatch: string;
  trayCls: string;
  wellCls: string;
  dieIdleCls: string;
  dieActivePlayCls: string;
  dieActiveResCls: string;
  dimpleIdleCls: string;
  dimpleActiveCls: string;
  badgePlayCls: string;
  badgeResCls: string;
  linePlay: string;
  lineRes: string;
  dotPlay: string;
  dotRes: string;
  barAccentCls: string;
}

const BOGGLE_THEMES: Record<BoggleThemeId, BoggleTheme> = {
  wood: {
    id: "wood",
    label: "Classic Wood",
    swatch: "#b45309",
    trayCls:
      "border-amber-600/75 bg-gradient-to-b from-amber-950 via-[#2a180d] to-[#1a0f08] shadow-[0_14px_34px_rgba(0,0,0,0.65),inset_0_1px_0_rgba(251,191,36,0.22)]",
    wellCls: "bg-[#120a05]/85 border border-amber-500/25 shadow-inner",
    dieIdleCls:
      "bg-gradient-to-b from-[#fffdf7] to-[#efe3c8] hover:from-white hover:to-[#f5ebd4] text-slate-900 border-amber-300/90 shadow-[0_4px_0_#9a7445]",
    dieActivePlayCls:
      "bg-gradient-to-b from-emerald-300 to-emerald-500 text-slate-950 border-emerald-200 translate-y-[2px] shadow-[0_2px_0_#047857]",
    dieActiveResCls:
      "bg-gradient-to-b from-amber-200 to-amber-400 text-slate-950 border-amber-100 translate-y-[2px] shadow-[0_2px_0_#b45309]",
    dimpleIdleCls: "bg-amber-900/[0.06] ring-1 ring-amber-900/10",
    dimpleActiveCls: "bg-white/25 ring-1 ring-white/40",
    badgePlayCls: "bg-slate-950/80 text-emerald-300",
    badgeResCls: "bg-slate-950/80 text-amber-200",
    linePlay: "rgba(16, 185, 129, 0.88)",
    lineRes: "rgba(245, 158, 11, 0.9)",
    dotPlay: "#10b981",
    dotRes: "#f59e0b",
    barAccentCls: "text-amber-200/80",
  },
  felt: {
    id: "felt",
    label: "Game Felt",
    swatch: "#059669",
    trayCls:
      "border-emerald-500/65 bg-gradient-to-b from-emerald-950 via-[#0a2920] to-[#061b15] shadow-[0_14px_34px_rgba(0,0,0,0.65),inset_0_1px_0_rgba(52,211,153,0.22)]",
    wellCls: "bg-[#041410]/85 border border-emerald-400/20 shadow-inner",
    dieIdleCls:
      "bg-gradient-to-b from-white to-slate-200 hover:to-slate-100 text-slate-900 border-slate-300 shadow-[0_4px_0_#475569]",
    dieActivePlayCls:
      "bg-gradient-to-b from-amber-300 to-amber-500 text-slate-950 border-amber-200 translate-y-[2px] shadow-[0_2px_0_#b45309]",
    dieActiveResCls:
      "bg-gradient-to-b from-cyan-300 to-cyan-500 text-slate-950 border-cyan-100 translate-y-[2px] shadow-[0_2px_0_#0e7490]",
    dimpleIdleCls: "bg-slate-900/[0.05] ring-1 ring-slate-900/10",
    dimpleActiveCls: "bg-white/25 ring-1 ring-white/40",
    badgePlayCls: "bg-slate-950/85 text-amber-300",
    badgeResCls: "bg-slate-950/85 text-cyan-200",
    linePlay: "rgba(245, 158, 11, 0.88)",
    lineRes: "rgba(34, 211, 238, 0.9)",
    dotPlay: "#f59e0b",
    dotRes: "#22d3ee",
    barAccentCls: "text-emerald-200/80",
  },
  neon: {
    id: "neon",
    label: "Midnight Neon",
    swatch: "#06b6d4",
    trayCls:
      "border-cyan-400/60 bg-gradient-to-b from-slate-900 via-[#0b132b] to-[#070b18] shadow-[0_14px_34px_rgba(6,182,212,0.18),inset_0_1px_0_rgba(34,211,238,0.22)]",
    wellCls: "bg-slate-950/90 border border-cyan-500/25 shadow-inner",
    dieIdleCls:
      "bg-gradient-to-b from-slate-800 to-slate-900 hover:from-slate-700 hover:to-slate-800 text-cyan-50 border-cyan-500/45 shadow-[0_4px_0_#0f172a]",
    dieActivePlayCls:
      "bg-gradient-to-b from-emerald-500/35 to-emerald-600/45 text-emerald-100 border-emerald-400 translate-y-[2px] shadow-[0_2px_0_#064e3b]",
    dieActiveResCls:
      "bg-gradient-to-b from-amber-500/35 to-amber-600/45 text-amber-100 border-amber-400 translate-y-[2px] shadow-[0_2px_0_#78350f]",
    dimpleIdleCls: "bg-cyan-400/[0.06] ring-1 ring-cyan-400/15",
    dimpleActiveCls: "bg-emerald-300/15 ring-1 ring-emerald-300/30",
    badgePlayCls: "bg-emerald-400 text-slate-950",
    badgeResCls: "bg-amber-400 text-slate-950",
    linePlay: "rgba(52, 211, 153, 0.85)",
    lineRes: "rgba(251, 191, 36, 0.88)",
    dotPlay: "#34d399",
    dotRes: "#fbbf24",
    barAccentCls: "text-cyan-200/80",
  },
  sunset: {
    id: "sunset",
    label: "Sunset Arcade",
    swatch: "#e11d48",
    trayCls:
      "border-rose-400/65 bg-gradient-to-b from-[#33112d] via-[#1f0c22] to-[#130616] shadow-[0_14px_34px_rgba(244,63,94,0.18),inset_0_1px_0_rgba(251,113,133,0.22)]",
    wellCls: "bg-[#110514]/85 border border-rose-400/25 shadow-inner",
    dieIdleCls:
      "bg-gradient-to-b from-[#fff7fb] to-[#f3dce9] hover:from-white hover:to-[#f8e6f0] text-slate-900 border-rose-200 shadow-[0_4px_0_#9d4b74]",
    dieActivePlayCls:
      "bg-gradient-to-b from-cyan-300 to-teal-400 text-slate-950 border-cyan-100 translate-y-[2px] shadow-[0_2px_0_#0e7490]",
    dieActiveResCls:
      "bg-gradient-to-b from-amber-300 to-orange-400 text-slate-950 border-amber-100 translate-y-[2px] shadow-[0_2px_0_#c2410c]",
    dimpleIdleCls: "bg-rose-900/[0.06] ring-1 ring-rose-900/10",
    dimpleActiveCls: "bg-white/25 ring-1 ring-white/40",
    badgePlayCls: "bg-slate-950/85 text-cyan-300",
    badgeResCls: "bg-slate-950/85 text-amber-200",
    linePlay: "rgba(34, 211, 238, 0.88)",
    lineRes: "rgba(251, 146, 60, 0.9)",
    dotPlay: "#22d3ee",
    dotRes: "#fb923c",
    barAccentCls: "text-rose-200/80",
  },
};

function estimateBogglePoints(len: number): number {
  if (len >= 8) return 11;
  if (len === 7) return 5;
  if (len === 6) return 3;
  if (len === 5) return 2;
  return 1;
}

let _sharedAudioCtx: AudioContext | null = null;

function getSharedAudioCtx(): AudioContext | null {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return null;
    if (!_sharedAudioCtx || _sharedAudioCtx.state === "closed") {
      _sharedAudioCtx = new AudioCtx();
    }
    if (_sharedAudioCtx.state === "suspended") {
      _sharedAudioCtx.resume().catch(() => {});
    }
    return _sharedAudioCtx;
  } catch {
    return null;
  }
}

function playTone(freq: number, duration = 0.08, gainPeak = 0.05) {
  try {
    const ctx = getSharedAudioCtx();
    if (!ctx) return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(gainPeak, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + duration + 0.02);
  } catch {
    // ignore
  }
}

function origToDisplay(r: number, c: number, n: number, rot: number): [number, number] {
  const m = ((rot % 4) + 4) % 4;
  if (m === 1) return [c, n - 1 - r];
  if (m === 2) return [n - 1 - r, n - 1 - c];
  if (m === 3) return [n - 1 - c, r];
  return [r, c];
}

function displayToOrig(dr: number, dc: number, n: number, rot: number): [number, number] {
  const m = ((rot % 4) + 4) % 4;
  if (m === 1) return [n - 1 - dc, dr];
  if (m === 2) return [n - 1 - dr, n - 1 - dc];
  if (m === 3) return [dc, n - 1 - dr];
  return [dr, dc];
}

export const WordHuntGame: React.FC<Props> = ({ room, playerId, onAction }) => {
  const { puzzle, state } = room as ProjectedRoom<
    WordHuntProjected["puzzle"],
    WordHuntProjected["state"]
  >;
  const n = puzzle.board_size || puzzle.board.length || 4;
  const minLen = state.min_word_len || puzzle.min_word_len || 3;

  const [chain, setChain] = useState<[number, number][]>([]);
  const [typedWord, setTypedWord] = useState("");
  const [rotation, setRotation] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState<number>(state.duration_seconds || 120);
  const [highlightWord, setHighlightWord] = useState<WordHuntWordItem | null>(null);
  const [shortSwipeMsg, setShortSwipeMsg] = useState<string | null>(null);
  const isPaused = Boolean(state.paused) && state.phase === "playing";
  const downWasTailRef = useRef(false);
  const [soundOn, setSoundOn] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SOUND_KEY) !== "false";
    } catch {
      return true;
    }
  });
  const [themeId, setThemeId] = useState<BoggleThemeId>(() => {
    try {
      const saved = localStorage.getItem(BOGGLE_THEME_KEY) as BoggleThemeId;
      return saved && BOGGLE_THEMES[saved] ? saved : "wood";
    } catch {
      return "wood";
    }
  });
  const theme = BOGGLE_THEMES[themeId];

  const selectTheme = (id: BoggleThemeId) => {
    setThemeId(id);
    try {
      localStorage.setItem(BOGGLE_THEME_KEY, id);
    } catch {
      // ignore
    }
  };

  const boardRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{ active: boolean; moved: boolean }>({ active: false, moved: false });
  const chainRef = useRef<[number, number][]>([]);
  const autoEndedRoundRef = useRef<number | null>(null);
  const prevFeedbackWordRef = useRef<string>("");

  useEffect(() => {
    chainRef.current = chain;
  }, [chain]);

  // Reset local trace state on new round
  useEffect(() => {
    setChain([]);
    setTypedWord("");
    setHighlightWord(null);
    autoEndedRoundRef.current = null;
  }, [state.round_index, state.round_started_at]);

  // Play sound on new word feedback
  useEffect(() => {
    const fb = state.last_feedback;
    if (!fb || !soundOn) return;
    const key = `${fb.word}:${fb.reason}:${state.my_words.length}`;
    if (key === prevFeedbackWordRef.current) return;
    prevFeedbackWordRef.current = key;
    if (fb.accepted) {
      playTone(587.33, 0.1, 0.055);
      window.setTimeout(() => playTone(783.99, 0.12, 0.055), 60);
    } else {
      playTone(210, 0.12, 0.04);
    }
  }, [state.last_feedback, state.my_words.length, soundOn]);

  // Synced countdown + auto-finish at 0:00
  useEffect(() => {
    if (state.phase !== "playing") return;
    if (state.paused) {
      setSecondsLeft(state.remaining_seconds_paused ?? state.duration_seconds ?? 120);
      return;
    }
    const tick = () => {
      const startedMs = Date.parse(state.round_started_at || "");
      const dur = state.duration_seconds || 120;
      if (Number.isNaN(startedMs)) {
        setSecondsLeft(dur);
        return;
      }
      const elapsed = Math.floor((Date.now() - startedMs) / 1000);
      const rem = Math.max(0, dur - elapsed);
      setSecondsLeft((prev) => {
        if (rem !== prev && rem <= 10 && rem >= 1 && soundOn) {
          playTone(rem === 1 ? 880 : 660, 0.05, 0.03);
        }
        return rem;
      });
      if (rem === 0 && autoEndedRoundRef.current !== state.round_index) {
        autoEndedRoundRef.current = state.round_index;
        if (soundOn) playTone(440, 0.25, 0.06);
        onAction("finish_round", { force: true });
      }
    };
    tick();
    const id = window.setInterval(tick, 500);
    return () => window.clearInterval(id);
  }, [
    state.phase,
    state.paused,
    state.remaining_seconds_paused,
    state.round_started_at,
    state.duration_seconds,
    state.round_index,
    soundOn,
    onAction,
  ]);

  const chainWord = chain.map(([r, c]) => puzzle.board[r][c]).join("");
  const currentWord = typedWord || chainWord;

  const isAdjacent = (a: [number, number], b: [number, number]) =>
    Math.abs(a[0] - b[0]) <= 1 && Math.abs(a[1] - b[1]) <= 1 && (a[0] !== b[0] || a[1] !== b[1]);

  const submitWordText = (rawWord: string) => {
    const w = rawWord.trim().toUpperCase();
    if (!w) return;
    onAction("submit_word", { word: w });
    setChain([]);
    setTypedWord("");
  };

  // Finger-swipe / drag-to-trace pointer handlers
  const resolvePointerCell = (
    clientX: number,
    clientY: number,
    requireInnerZone: boolean
  ): [number, number] | null => {
    const el = boardRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (
      clientX < rect.left ||
      clientX > rect.right ||
      clientY < rect.top ||
      clientY > rect.bottom
    ) {
      return null;
    }
    const gx = ((clientX - rect.left) / rect.width) * n;
    const gy = ((clientY - rect.top) / rect.height) * n;
    const dc = Math.min(n - 1, Math.max(0, Math.floor(gx)));
    const dr = Math.min(n - 1, Math.max(0, Math.floor(gy)));
    if (requireInnerZone) {
      const fx = gx - dc;
      const fy = gy - dr;
      if (fx < 0.16 || fx > 0.84 || fy < 0.16 || fy > 0.84) return null;
    }
    return displayToOrig(dr, dc, n, rotation);
  };

  const handleBoardPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (state.phase !== "playing" || isPaused) return;
    const cell = resolvePointerCell(e.clientX, e.clientY, false);
    if (!cell) return;
    dragRef.current = { active: true, moved: false };
    setTypedWord("");
    setShortSwipeMsg(null);
    const cur = chainRef.current;
    const isTail =
      cur.length > 0 && cur[cur.length - 1][0] === cell[0] && cur[cur.length - 1][1] === cell[1];
    downWasTailRef.current = isTail;
    if (isTail) {
      return;
    }
    if (cur.some(([rr, cc]) => rr === cell[0] && cc === cell[1])) {
      return;
    }
    if (cur.length === 0 || !isAdjacent(cur[cur.length - 1], cell)) {
      if (soundOn) playTone(330, 0.06, 0.04);
      setChain([cell]);
    } else {
      if (soundOn) playTone(330 * Math.pow(2, (cur.length + 1) / 12), 0.06, 0.04);
      setChain([...cur, cell]);
    }
  };

  useEffect(() => {
    const onMove = (e: PointerEvent) => {
      if (!dragRef.current.active || state.phase !== "playing" || isPaused) return;
      const cell = resolvePointerCell(e.clientX, e.clientY, true);
      if (!cell) return;
      const cur = chainRef.current;
      if (cur.length === 0) return;
      const [r, c] = cell;
      const last = cur[cur.length - 1];
      if (last[0] === r && last[1] === c) return;

      // Backtrack onto second-to-last tile
      if (cur.length >= 2) {
        const prev = cur[cur.length - 2];
        if (prev[0] === r && prev[1] === c) {
          dragRef.current.moved = true;
          setChain(cur.slice(0, -1));
          return;
        }
      }

      if (isAdjacent(last, cell) && !cur.some(([rr, cc]) => rr === r && cc === c)) {
        dragRef.current.moved = true;
        const nextChain: [number, number][] = [...cur, cell];
        if (soundOn) playTone(330 * Math.pow(2, nextChain.length / 12), 0.06, 0.04);
        setChain(nextChain);
      }
    };

    const onUp = () => {
      if (!dragRef.current.active) return;
      const wasDrag = dragRef.current.moved;
      const wasTail = downWasTailRef.current;
      dragRef.current = { active: false, moved: false };
      downWasTailRef.current = false;
      if (wasDrag && chainRef.current.length >= 2) {
        const traced = chainRef.current.map(([r, c]) => puzzle.board[r][c]).join("");
        if (traced.length >= minLen) {
          submitWordText(traced);
        } else {
          setChain([]);
          setShortSwipeMsg(`Words need at least ${minLen} letters.`);
          window.setTimeout(() => setShortSwipeMsg(null), 1500);
        }
      } else if (!wasDrag && wasTail && chainRef.current.length > 0) {
        setChain((prev) => prev.slice(0, -1));
      }
    };

    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
    };
  });

  const displayGrid = useMemo(() => {
    const out: { letter: string; r: number; c: number; dr: number; dc: number }[] = [];
    for (let dr = 0; dr < n; dr++) {
      for (let dc = 0; dc < n; dc++) {
        const [r, c] = displayToOrig(dr, dc, n, rotation);
        out.push({ letter: puzzle.board[r]?.[c] || "", r, c, dr, dc });
      }
    }
    return out;
  }, [puzzle.board, n, rotation]);

  const activePath =
    state.phase === "results" ? highlightWord?.path || [] : chain;

  const svgPoints = useMemo(() => {
    if (!activePath || activePath.length === 0) return "";
    return activePath
      .map(([origR, origC]) => {
        const [dr, dc] = origToDisplay(origR, origC, n, rotation);
        return `${dc * 100 + 50},${dr * 100 + 50}`;
      })
      .join(" ");
  }, [activePath, n, rotation]);

  const toggleSound = () => {
    const next = !soundOn;
    setSoundOn(next);
    try {
      localStorage.setItem(SOUND_KEY, next ? "true" : "false");
    } catch {
      // ignore
    }
  };

  const formatTime = (sec: number) => {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${m}:${String(s).padStart(2, "0")}`;
  };

  const hasMoreRounds = (state.round_index || 0) + 1 < (state.total_rounds || 1);

  return (
    <div className="space-y-4 max-w-xl mx-auto select-none">
      {/* Header & Countdown */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          {state.total_rounds > 1 && (
            <span className="px-2 py-0.5 rounded bg-violet-500/20 border border-violet-500/40 text-violet-200 font-bold text-[10px]">
              Round {state.round_index + 1} / {state.total_rounds}
            </span>
          )}
          <span className="text-[11px] text-slate-400">Min {minLen} letters</span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {/* Board Theme Swatches */}
          <div className="flex items-center gap-1 bg-slate-900 border border-slate-800 rounded-lg px-2 py-1 mr-0.5">
            {(Object.values(BOGGLE_THEMES) as BoggleTheme[]).map((th) => (
              <button
                key={th.id}
                type="button"
                onClick={() => selectTheme(th.id)}
                title={`Board Theme: ${th.label}`}
                className={`w-3.5 h-3.5 rounded-full border transition ${
                  themeId === th.id
                    ? "ring-2 ring-cyan-400 scale-110 border-white"
                    : "border-slate-600 opacity-75 hover:opacity-100"
                }`}
                style={{ backgroundColor: th.swatch }}
              />
            ))}
          </div>

          <button
            type="button"
            onClick={() => setRotation((r) => (r + 1) % 4)}
            title="Rotate board 90° (only on your screen)"
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-300 hover:text-slate-100"
          >
            <RotateCw className="w-3.5 h-3.5 text-cyan-400" />
            <span className="hidden sm:inline">Rotate</span>
          </button>

          <button
            type="button"
            onClick={toggleSound}
            className="p-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-300"
            title={soundOn ? "Mute sounds" : "Enable sounds"}
          >
            {soundOn ? (
              <Volume2 className="w-3.5 h-3.5 text-emerald-400" />
            ) : (
              <VolumeX className="w-3.5 h-3.5 text-slate-500" />
            )}
          </button>

          {state.phase === "playing" && (
            <>
              <WordHuntBotBar
                roomCode={room.room_code}
                playerId={playerId}
                isPaused={isPaused}
              />
              <button
                type="button"
                onClick={() => onAction("toggle_pause")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold border transition-colors ${
                  isPaused
                    ? "bg-emerald-500 hover:bg-emerald-400 border-emerald-400 text-slate-950"
                    : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                }`}
                title={isPaused ? "Resume timer" : "Pause timer"}
              >
                {isPaused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
                <span>{isPaused ? "Resume" : "Pause"}</span>
              </button>
            </>
          )}

          <div
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full font-mono font-bold border ${
              state.phase === "results"
                ? "bg-slate-800 border-slate-700 text-slate-300"
                : isPaused
                ? "bg-amber-500/20 border-amber-500/50 text-amber-200"
                : secondsLeft <= 10
                ? "bg-rose-500/25 border-rose-500 text-rose-200 animate-pulse"
                : "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
            }`}
          >
            <Clock className="w-3.5 h-3.5" />
            <span>
              {state.phase === "results"
                ? "Time Up"
                : isPaused
                ? `Paused · ${formatTime(secondsLeft)}`
                : formatTime(secondsLeft)}
            </span>
          </div>
        </div>
      </div>

      {/* Live Word Count & Series Score Pills */}
      <div className="flex flex-wrap gap-2">
        {room.players.map((p) => (
          <div
            key={p.id}
            className="px-3 py-1.5 rounded-lg bg-[#0d1424] border border-slate-800 text-xs text-slate-300 flex items-center gap-2"
          >
            <span>
              <strong className="text-slate-100">
                {p.name}
                {p.id === playerId ? " (You)" : ""}:
              </strong>{" "}
              {state.player_word_counts?.[p.id] ?? 0} words
            </span>
            {state.total_rounds > 1 && (
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-bold text-[10px]">
                {state.match_scores?.[p.id] ?? 0} match pts
              </span>
            )}
          </div>
        ))}
      </div>

      {/* Framed Boggle Tray + Recessed Dice Well + Live Trail */}
      <div
        className={`relative mx-auto w-full rounded-3xl border-[3px] p-3 sm:p-3.5 space-y-2.5 transition-colors ${theme.trayCls}`}
        style={{ maxWidth: n === 5 ? "406px" : "356px" }}
      >
        {/* Top Timer Progress Strip */}
        {(() => {
          const totalDur = Math.max(1, state.duration_seconds || 120);
          const pct =
            state.phase === "results" ? 0 : Math.min(100, Math.max(0, (secondsLeft / totalDur) * 100));
          const barCls =
            state.phase === "results"
              ? "bg-slate-600"
              : isPaused
              ? "bg-amber-400"
              : secondsLeft <= 10
              ? "bg-rose-500 animate-pulse"
              : pct <= 25
              ? "bg-amber-400"
              : "bg-emerald-400";
          return (
            <div className="h-1.5 w-full rounded-full bg-black/45 overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${barCls}`}
                style={{ width: `${pct}%` }}
              />
            </div>
          );
        })()}

        {/* Live Word Trace / Board Status Strip */}
        <div className="h-6 flex items-center justify-between gap-2 px-1">
          {state.phase === "playing" && currentWord ? (
            <div className="mx-auto inline-flex items-center gap-1.5 px-3 py-0.5 rounded-full bg-black/50 border border-white/15 text-xs font-mono font-extrabold tracking-widest text-white shadow">
              <span>{currentWord}</span>
              {currentWord.length >= minLen && (
                <span className="text-[10px] font-bold text-emerald-300">
                  +{estimateBogglePoints(currentWord.length)}
                </span>
              )}
            </div>
          ) : (
            <div className={`w-full flex items-center justify-between text-[10px] font-bold uppercase tracking-wider ${theme.barAccentCls}`}>
              <span>{n}×{n} Boggle Tray</span>
              <span>{minLen}+ Letter Words</span>
            </div>
          )}
        </div>

        {/* Recessed Dice Well */}
        <div className={`relative rounded-2xl p-2 sm:p-2.5 ${theme.wellCls}`}>
          <div
            ref={boardRef}
            onPointerDown={handleBoardPointerDown}
            className="relative w-full touch-none select-none grid gap-2 sm:gap-2.5"
            style={{
              gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))`,
            }}
          >
            {activePath.length > 0 && (
              <svg
                viewBox={`0 0 ${n * 100} ${n * 100}`}
                className="pointer-events-none absolute inset-0 w-full h-full z-10"
              >
                {activePath.length >= 2 && (
                  <>
                    <polyline
                      points={svgPoints}
                      fill="none"
                      stroke="rgba(2, 6, 23, 0.45)"
                      strokeWidth="18"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                    <polyline
                      points={svgPoints}
                      fill="none"
                      stroke={state.phase === "results" ? theme.lineRes : theme.linePlay}
                      strokeWidth="11"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </>
                )}
                {(() => {
                  const [dr0, dc0] = origToDisplay(activePath[0][0], activePath[0][1], n, rotation);
                  const [drLast, dcLast] = origToDisplay(
                    activePath[activePath.length - 1][0],
                    activePath[activePath.length - 1][1],
                    n,
                    rotation
                  );
                  const dotColor = state.phase === "results" ? theme.dotRes : theme.dotPlay;
                  return (
                    <>
                      <circle cx={dc0 * 100 + 50} cy={dr0 * 100 + 50} r="15" fill={dotColor} opacity="0.92" />
                      {activePath.length > 1 && (
                        <circle cx={dcLast * 100 + 50} cy={drLast * 100 + 50} r="13" fill={dotColor} opacity="0.92" />
                      )}
                    </>
                  );
                })()}
              </svg>
            )}

            {displayGrid.map(({ letter, r, c }) => {
              const pos = activePath.findIndex(([rr, cc]) => rr === r && cc === c);
              const isActive = pos !== -1;
              const isResults = state.phase === "results";
              const needsUnderline = ["M", "W", "N", "Z"].includes(letter);
              return (
                <button
                  key={`${r}-${c}`}
                  type="button"
                  className={`relative aspect-square rounded-2xl border-2 font-extrabold flex items-center justify-center transition-all duration-100 ${
                    n === 5
                      ? letter === "QU"
                        ? "text-base sm:text-lg"
                        : "text-xl sm:text-2xl"
                      : letter === "QU"
                      ? "text-lg sm:text-xl"
                      : "text-2xl sm:text-3xl"
                  } ${
                    isActive
                      ? isResults
                        ? theme.dieActiveResCls
                        : theme.dieActivePlayCls
                      : theme.dieIdleCls
                  }`}
                >
                  {/* Molded Boggle die circular center indentation */}
                  <span
                    className={`pointer-events-none absolute inset-1.5 rounded-full transition ${
                      isActive ? theme.dimpleActiveCls : theme.dimpleIdleCls
                    }`}
                  />
                  <span className="relative z-20 flex flex-col items-center leading-none">
                    <span>{letter === "QU" ? "Qu" : letter}</span>
                    {needsUnderline && (
                      <span className="mt-0.5 w-3 h-0.5 rounded-full bg-current opacity-45" />
                    )}
                  </span>
                  {isActive && (
                    <span
                      className={`absolute top-1 right-1 z-20 min-w-[16px] h-4 px-1 rounded-full text-[9px] font-extrabold flex items-center justify-center shadow ${
                        isResults ? theme.badgeResCls : theme.badgePlayCls
                      }`}
                    >
                      {pos + 1}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {isPaused && (
          <div className="absolute inset-0 z-30 rounded-3xl backdrop-blur-md bg-slate-950/85 border border-slate-700 flex flex-col items-center justify-center gap-3 p-4 text-center">
            <div className="text-sm font-extrabold text-amber-300">
              Paused by {state.paused_by || "Player"}
            </div>
            <p className="text-[11px] text-slate-400">
              Board hidden and timer frozen at {formatTime(secondsLeft)}.
            </p>
            <button
              type="button"
              onClick={() => onAction("toggle_pause")}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold shadow"
            >
              <Play className="w-3.5 h-3.5" />
              <span>Resume Match</span>
            </button>
          </div>
        )}
      </div>

      {/* Playing Controls */}
      {state.phase === "playing" && (
        <>
          <div className="text-center text-[11px] text-slate-400">
            {isPaused
              ? "Game paused — tap Resume to continue."
              : "Swipe across tiles with your finger, tap tiles to chain, or type below."}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!isPaused) submitWordText(currentWord);
            }}
            className="max-w-[370px] mx-auto space-y-2"
          >
            <div className="flex gap-2">
              <input
                type="text"
                disabled={isPaused}
                value={currentWord}
                onChange={(e) => {
                  setChain([]);
                  setTypedWord(e.target.value.toUpperCase().replace(/[^A-Z]/g, ""));
                }}
                placeholder={isPaused ? "Paused..." : `Swipe or type ${minLen}+ letters...`}
                className="flex-1 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-sm font-mono uppercase text-slate-100 focus:outline-none focus:border-emerald-500 disabled:opacity-50"
              />
              <button
                type="button"
                disabled={isPaused}
                onClick={() => {
                  setChain([]);
                  setTypedWord("");
                }}
                className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 disabled:opacity-50"
                title="Clear selection"
              >
                <RotateCcw className="w-4 h-4" />
              </button>
              <button
                type="submit"
                disabled={isPaused}
                className="px-4 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold inline-flex items-center gap-1 disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Add</span>
              </button>
            </div>

            {shortSwipeMsg && (
              <div className="text-xs font-medium text-center text-amber-300">
                {shortSwipeMsg}
              </div>
            )}

            {state.last_feedback && (
              <div
                className={`text-xs font-medium text-center ${
                  state.last_feedback.accepted ? "text-emerald-300" : "text-amber-300"
                }`}
              >
                {state.last_feedback.word}: {state.last_feedback.reason}
              </div>
            )}
          </form>

          {/* My Found Words */}
          <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-slate-300">
                Your Valid Words ({state.my_words.length})
              </span>
              {room.players.length > 1 ? (
                state.ready_finish?.[playerId] ? (
                  <button
                    type="button"
                    onClick={() => onAction("finish_round", { force: true })}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-500 hover:bg-rose-400 text-white text-xs font-bold"
                  >
                    <Flag className="w-3.5 h-3.5" />
                    <span>Waiting for Partner · Force End</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onAction("finish_round", { force: false })}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                  >
                    <Flag className="w-3.5 h-3.5" />
                    <span>End Round Early</span>
                  </button>
                )
              ) : (
                <button
                  type="button"
                  onClick={() => onAction("finish_round", { force: true })}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold"
                >
                  <Flag className="w-3.5 h-3.5" />
                  <span>End Round Now</span>
                </button>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {state.my_words.map((item) => (
                <span
                  key={item.word}
                  className="px-2 py-0.5 rounded-md bg-slate-900 border border-slate-700 text-xs font-mono text-slate-200"
                >
                  {item.word} <span className="text-emerald-400">+{item.points}</span>
                </span>
              ))}
              {state.my_words.length === 0 && (
                <span className="text-xs text-slate-500">
                  Dictionary-verified English words ({minLen}+ letters) score automatically!
                </span>
              )}
            </div>
          </div>
        </>
      )}

      {/* Results + Best Words Missed + Path Replay */}
      {state.phase === "results" && (
        <div className="space-y-3">
          <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm font-semibold text-emerald-200">
            <span className="flex items-center gap-2">
              <Trophy className="w-5 h-5 text-emerald-400 shrink-0" />
              <span>
                {hasMoreRounds
                  ? `Round ${state.round_index + 1} Complete! Tap any word below to replay its path.`
                  : state.winner_name === "Tie"
                  ? "Final Scores — It's a tie! Tap any word to trace its path."
                  : state.winner_name
                  ? `Winner: ${state.winner_name}! Tap any word to trace its path.`
                  : "Final Scores! Tap any word below to trace its path on the board."}
              </span>
            </span>
            <div className="flex items-center gap-2">
              {state.board_stats?.total_possible_words !== undefined && (
                <span className="text-xs text-emerald-300 font-mono">
                  Found {state.board_stats.found_unique_total ?? 0} of{" "}
                  {state.board_stats.total_possible_words} possible
                </span>
              )}
              {!hasMoreRounds && (
                <button
                  type="button"
                  onClick={() => onAction("new_round")}
                  className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold shrink-0"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Play Again</span>
                </button>
              )}
            </div>
          </div>

          {hasMoreRounds && (
            <button
              type="button"
              onClick={() => onAction("next_round")}
              className="w-full py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-1.5 transition"
            >
              <span>
                Start Round {state.round_index + 2} of {state.total_rounds}
              </span>
              <ArrowRight className="w-4 h-4" />
            </button>
          )}

          {/* Per-Player Round & Match Scores */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {room.players.map((p) => {
              const rec = state.reconciled?.[p.id] || {
                score: 0,
                unique_count: 0,
                words: [],
              };
              return (
                <div
                  key={p.id}
                  className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                    <div>
                      <div className="text-sm font-bold text-slate-100">{p.name}</div>
                      {state.total_rounds > 1 && (
                        <div className="text-[11px] text-slate-400">
                          Match Total: {state.match_scores?.[p.id] ?? 0} pts
                        </div>
                      )}
                    </div>
                    <span className="text-base font-extrabold text-emerald-400">
                      +{rec.score} pts
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {rec.words.map((w) => {
                      const isHi = highlightWord?.word === w.word;
                      return (
                        <button
                          key={w.word}
                          type="button"
                          onClick={() => setHighlightWord(isHi ? null : w)}
                          className={`px-2 py-0.5 rounded-md border text-xs font-mono transition ${
                            isHi
                              ? "bg-amber-500/30 border-amber-400 text-amber-100"
                              : w.shared
                              ? "bg-slate-900/50 border-slate-800 text-slate-500 line-through"
                              : "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/35 text-emerald-200"
                          }`}
                        >
                          {w.word} {!w.shared && `+${w.points}`}
                        </button>
                      );
                    })}
                    {rec.words.length === 0 && (
                      <span className="text-xs text-slate-500">No words found</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Best Words You Missed */}
          {(state.missed_words || []).length > 0 && (
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold text-amber-200 flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-amber-400" />
                  Best Words You Both Missed (Tap to Reveal Path)
                </span>
                {highlightWord && (
                  <button
                    type="button"
                    onClick={() => setHighlightWord(null)}
                    className="text-[11px] text-slate-400 hover:text-slate-200"
                  >
                    Clear Path
                  </button>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(state.missed_words || []).map((mw) => {
                  const isHi = highlightWord?.word === mw.word;
                  return (
                    <button
                      key={mw.word}
                      type="button"
                      onClick={() => setHighlightWord(isHi ? null : mw)}
                      className={`px-2.5 py-1 rounded-lg border text-xs font-mono transition ${
                        isHi
                          ? "bg-amber-500 text-slate-950 border-amber-300 font-bold"
                          : "bg-slate-900 hover:bg-slate-800 border-slate-700 text-slate-200"
                      }`}
                    >
                      {mw.word} <span className="opacity-75">+{mw.points}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
