import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Camera,
  Check,
  Compass,
  Copy,
  Gamepad2,
  Grid3X3,
  LayoutGrid,
  Play,
  Puzzle,
  RefreshCw,
  Scale,
  Sparkles,
  Trash2,
  Trophy,
  Type,
  User,
  Users,
  Wifi,
} from "lucide-react";
import type { AppShellProps } from "../../core/types";
import { StandardAgentWorkspace } from "../../core/components/StandardAgentWorkspace";
import { gamesApi } from "./api";
import { AiJudgeModal } from "./components/AiJudgeModal";
import { ConnectionsBoard } from "./components/ConnectionsBoard";
import { CrosswordBoard } from "./components/CrosswordBoard";
import { RoomBar } from "./components/RoomBar";
import { SpectrumGame } from "./components/SpectrumGame";
import { SudokuBoard } from "./components/SudokuBoard";
import { ThemeGeneratorModal, type CrosswordSizeKey } from "./components/ThemeGeneratorModal";
import { TriviaGame } from "./components/TriviaGame";
import { WordHuntGame } from "./components/WordHuntGame";
import { WordleBoard } from "./components/WordleBoard";
import { useGameRoom } from "./hooks/useGameRoom";
import type {
  CustomPuzzleSummary,
  GameHistoryEntry,
  GamesStatusResponse,
  GameType,
  RoomSummary,
  ScoreboardSummary,
} from "./types";

const TAB_FOR_GAME: Record<GameType, string> = {
  connections: "#/games/connections",
  crossword: "#/games/crossword",
  spectrum: "#/games/spectrum",
  sudoku: "#/games/sudoku",
  trivia: "#/games/trivia",
  wordhunt: "#/games/wordhunt",
  wordle: "#/games/wordle",
};

export const GamesApp: React.FC<AppShellProps> = ({ activeTab, hash, onNavigateHash }) => {
  const {
    playerId,
    playerName,
    updatePlayerName,
    roomCode,
    room,
    wsConnected,
    loading: roomLoading,
    error: roomError,
    setError: setRoomError,
    createNewRoom,
    joinExistingRoom,
    leaveRoom,
    sendAction,
    sendCursor,
  } = useGameRoom();

  const [status, setStatus] = useState<GamesStatusResponse | null>(null);
  const [roomsList, setRoomsList] = useState<RoomSummary[]>([]);
  const [customPuzzles, setCustomPuzzles] = useState<CustomPuzzleSummary[]>([]);
  const [history, setHistory] = useState<GameHistoryEntry[]>([]);
  const [summary, setSummary] = useState<ScoreboardSummary | null>(null);

  const [nameInput, setNameInput] = useState(playerName);
  const [nameSaved, setNameSaved] = useState(false);
  const [joinInput, setJoinInput] = useState("");
  const [copiedHost, setCopiedHost] = useState(false);
  const [showAllRooms, setShowAllRooms] = useState(false);
  const [confirmDeleteRoom, setConfirmDeleteRoom] = useState<string | null>(null);
  const attemptedInviteRef = useRef<string | null>(null);

  useEffect(() => {
    setNameInput(playerName);
  }, [playerName]);

  useEffect(() => {
    if (!confirmDeleteRoom) return;
    const id = window.setTimeout(() => setConfirmDeleteRoom(null), 3000);
    return () => window.clearTimeout(id);
  }, [confirmDeleteRoom]);

  // Launcher preferences
  const [sudokuDiff, setSudokuDiff] = useState<"easy" | "medium" | "hard" | "expert">("medium");
  const [sudokuMode, setSudokuMode] = useState<"coop" | "race">("coop");
  const [sudokuDaily, setSudokuDaily] = useState(false);

  const [crosswordSize, setCrosswordSize] = useState<CrosswordSizeKey>("midi");
  const [crosswordDiff, setCrosswordDiff] = useState<"easy" | "medium" | "hard">("medium");
  const [crosswordPackIndex, setCrosswordPackIndex] = useState<string>("random");
  const [crosswordDaily, setCrosswordDaily] = useState(false);

  const [wordleMode, setWordleMode] = useState<"coop" | "race">("race");
  const [wordleDaily, setWordleDaily] = useState(false);

  const [connMode, setConnMode] = useState<"coop" | "race">("coop");
  const [connDaily, setConnDaily] = useState(false);

  const [triviaCategory, setTriviaCategory] = useState("mixed");

  const [boggleSize, setBoggleSize] = useState<4 | 5>(4);
  const [boggleSeconds, setBoggleSeconds] = useState<60 | 120 | 180>(120);
  const [boggleRounds, setBoggleRounds] = useState<1 | 3>(1);

  const [themeModalOpen, setThemeModalOpen] = useState(false);
  const [judgeModalOpen, setJudgeModalOpen] = useState(false);
  const [themeModalPicture, setThemeModalPicture] = useState(false);
  const [themeModalGame, setThemeModalGame] = useState<
    "crossword" | "connections" | "trivia" | "spectrum"
  >("connections");

  const refreshLobbyData = useCallback(async () => {
    try {
      const [st, rms, cust, hist] = await Promise.all([
        gamesApi.getStatus(),
        gamesApi.listRooms(),
        gamesApi.listCustomPuzzles(),
        gamesApi.getHistory(),
      ]);
      setStatus(st);
      setRoomsList(rms.rooms || []);
      setCustomPuzzles(cust.custom_puzzles || []);
      setHistory(hist.history || []);
      setSummary(hist.summary || null);
    } catch {
      // non-fatal background refresh
    }
  }, []);

  useEffect(() => {
    refreshLobbyData();
  }, [refreshLobbyData]);

  // Refresh lobby rooms periodically when browsing lobby
  useEffect(() => {
    if (activeTab !== "games_lobby" && activeTab !== "games_history") return;
    const id = window.setInterval(refreshLobbyData, 5000);
    return () => window.clearInterval(id);
  }, [activeTab, refreshLobbyData]);

  // Auto-join `#/games?room=XXXX` or `?room=XXXX` deep links (once per invite code)
  useEffect(() => {
    const qIdx = hash.indexOf("?");
    const hashParams = qIdx !== -1 ? new URLSearchParams(hash.slice(qIdx + 1)) : null;
    const searchParams = window.location.search ? new URLSearchParams(window.location.search) : null;
    const inviteCode = (
      hashParams?.get("room") ||
      searchParams?.get("room") ||
      ""
    )
      .trim()
      .toUpperCase();
    if (!inviteCode) {
      attemptedInviteRef.current = null;
      return;
    }
    if (inviteCode === room?.room_code) {
      if (qIdx !== -1) {
        onNavigateHash(TAB_FOR_GAME[room.game_type] || "#/games/lobby");
      }
      return;
    }
    if (attemptedInviteRef.current === inviteCode) return;
    attemptedInviteRef.current = inviteCode;

    joinExistingRoom(inviteCode).then((joined) => {
      if (searchParams?.get("room")) {
        const nextUrl = new URL(window.location.href);
        nextUrl.searchParams.delete("room");
        window.history.replaceState({}, "", nextUrl.toString());
      }
      if (joined) {
        onNavigateHash(TAB_FOR_GAME[joined.game_type] || "#/games/lobby");
      } else if (qIdx !== -1) {
        onNavigateHash("#/games/lobby");
      }
    });
  }, [hash, room?.room_code, room?.game_type, joinExistingRoom, onNavigateHash]);

  const handleLaunchGame = async (
    gameType: GameType,
    opts: { mode?: string; difficulty?: string; options?: Record<string, unknown> } = {}
  ) => {
    const created = await createNewRoom({
      game_type: gameType,
      mode: opts.mode,
      difficulty: opts.difficulty,
      options: opts.options,
    });
    if (created) {
      refreshLobbyData();
      onNavigateHash(TAB_FOR_GAME[created.game_type] || "#/games/lobby");
    }
  };

  const handleJoinRoomClick = async (code: string) => {
    const joined = await joinExistingRoom(code);
    if (joined) {
      setJoinInput("");
      onNavigateHash(TAB_FOR_GAME[joined.game_type] || "#/games/lobby");
    }
  };

  const portSuffix = window.location.port ? `:${window.location.port}` : "";
  const isLocalHost =
    window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1";
  const lanUrlDisplay =
    status && isLocalHost
      ? `${window.location.protocol}//${status.lan_ip}${portSuffix}/#/games`
      : `${window.location.origin}/#/games`;

  const handleCopyHostUrl = async () => {
    const url =
      status && isLocalHost
        ? `${window.location.protocol}//${status.lan_ip}${portSuffix}/#/games`
        : `${window.location.origin}/#/games`;
    try {
      await navigator.clipboard.writeText(url);
      setCopiedHost(true);
      setTimeout(() => setCopiedHost(false), 2000);
    } catch {
      window.prompt("Open this URL on your second phone/tablet:", url);
    }
  };

  // Determine whether the active room matches the currently selected tab
  const roomMatchesTab =
    !!room &&
    ((activeTab === "games_connections" && room.game_type === "connections") ||
      (activeTab === "games_crossword" && room.game_type === "crossword") ||
      (activeTab === "games_spectrum" && room.game_type === "spectrum") ||
      (activeTab === "games_sudoku" && room.game_type === "sudoku") ||
      (activeTab === "games_trivia" && room.game_type === "trivia") ||
      (activeTab === "games_wordhunt" && room.game_type === "wordhunt") ||
      (activeTab === "games_wordle" && room.game_type === "wordle"));

  const renderActiveBoard = () => {
    if (!room) return null;
    return (
      <div className="space-y-4">
        <RoomBar
          room={room}
          playerId={playerId}
          playerName={playerName}
          lanIp={status?.lan_ip || window.location.hostname}
          wsConnected={wsConnected}
          onUpdateName={updatePlayerName}
          onNewRound={() => sendAction("new_round")}
          onLeave={() => {
            leaveRoom();
            refreshLobbyData();
            onNavigateHash("#/games/lobby");
          }}
        />
        {room.game_type === "sudoku" && (
          <SudokuBoard
            key={room.room_code}
            room={room}
            playerId={playerId}
            onAction={sendAction}
            onCursor={sendCursor}
          />
        )}
        {room.game_type === "crossword" && (
          <CrosswordBoard
            key={room.room_code}
            room={room}
            playerId={playerId}
            onAction={sendAction}
            onCursor={sendCursor}
          />
        )}
        {room.game_type === "wordle" && (
          <WordleBoard key={room.room_code} room={room} playerId={playerId} onAction={sendAction} />
        )}
        {room.game_type === "connections" && (
          <ConnectionsBoard key={room.room_code} room={room} onAction={sendAction} />
        )}
        {room.game_type === "spectrum" && (
          <SpectrumGame key={room.room_code} room={room} playerId={playerId} onAction={sendAction} />
        )}
        {room.game_type === "trivia" && (
          <TriviaGame key={room.room_code} room={room} playerId={playerId} onAction={sendAction} />
        )}
        {room.game_type === "wordhunt" && (
          <WordHuntGame key={room.room_code} room={room} playerId={playerId} onAction={sendAction} />
        )}
      </div>
    );
  };

  return (
    <main className="flex-1 p-3 sm:p-5 lg:p-6 max-w-[1200px] w-full mx-auto space-y-5">
      {/* Global active-room return bar when browsing another tab */}
      {room && !roomMatchesTab && (
        <div className="bg-emerald-500/10 border border-emerald-500/35 rounded-xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-emerald-200">
            Active room <strong className="font-mono">{room.room_code}</strong> ({room.title}) is running in the background.
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onNavigateHash(TAB_FOR_GAME[room.game_type] || "#/games/lobby")}
              className="px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
            >
              Resume Room
            </button>
            <button
              type="button"
              onClick={() => {
                leaveRoom();
                refreshLobbyData();
              }}
              className="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs"
            >
              Leave
            </button>
          </div>
        </div>
      )}

      {roomError && (
        <div className="p-3 rounded-xl bg-rose-500/15 border border-rose-500/40 flex items-center justify-between gap-2 text-xs text-rose-200">
          <span>{roomError}</span>
          <button
            type="button"
            onClick={() => setRoomError(null)}
            className="px-2 py-0.5 rounded bg-rose-900/50 text-rose-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Active Game View */}
      {roomMatchesTab ? (
        renderActiveBoard()
      ) : activeTab === "games_sudoku" ? (
        /* SUDOKU LAUNCHER */
        <section className="max-w-2xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/15 border border-emerald-500/35 flex items-center justify-center text-emerald-300">
              <Grid3X3 className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-100">Sudoku (9×9)</h1>
              <p className="text-xs text-slate-400">
                Guaranteed single-solution boards, pencil notes, smart hints, and live Co-op or 2-phone Race.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300">Difficulty</label>
              <div className="grid grid-cols-2 gap-1.5">
                {(["easy", "medium", "hard", "expert"] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => setSudokuDiff(d)}
                    className={`py-2 rounded-lg border text-xs font-semibold capitalize ${
                      sudokuDiff === d
                        ? "bg-emerald-500/20 border-emerald-500 text-emerald-200"
                        : "bg-slate-900 border-slate-700 text-slate-300"
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300">2-Device Mode</label>
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() => setSudokuMode("coop")}
                  className={`py-2 px-2 rounded-lg border text-xs font-semibold ${
                    sudokuMode === "coop"
                      ? "bg-cyan-500/20 border-cyan-500 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-300"
                  }`}
                >
                  Co-op Shared Board
                </button>
                <button
                  type="button"
                  onClick={() => setSudokuMode("race")}
                  className={`py-2 px-2 rounded-lg border text-xs font-semibold ${
                    sudokuMode === "race"
                      ? "bg-violet-500/20 border-violet-500 text-violet-200"
                      : "bg-slate-900 border-slate-700 text-slate-300"
                  }`}
                >
                  Head-to-Head Race
                </button>
              </div>
              <label className="flex items-center gap-2 pt-1 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={sudokuDaily}
                  onChange={(e) => setSudokuDaily(e.target.checked)}
                  className="rounded border-slate-600 bg-slate-900"
                />
                <span>Use Today&apos;s Daily Board</span>
              </label>
            </div>
          </div>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("sudoku", {
                mode: sudokuMode,
                difficulty: sudokuDiff,
                options: { daily: sudokuDaily },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>Start Sudoku Room</span>
          </button>
        </section>
      ) : activeTab === "games_crossword" ? (
        /* CROSSWORD LAUNCHER */
        <section className="max-w-2xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300">
                <Puzzle className="w-5 h-5" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-slate-100">Couch Crosswords (Co-op)</h1>
                <p className="text-xs text-slate-400">
                  Solve side-by-side from two phones with live partner cursors and Across/Down clues.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setThemeModalGame("crossword");
                  setThemeModalPicture(true);
                  setThemeModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-xs font-semibold text-cyan-200"
              >
                <Camera className="w-3.5 h-3.5" />
                <span>Picture AI</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setThemeModalGame("crossword");
                  setThemeModalPicture(false);
                  setThemeModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-xs font-semibold text-violet-200"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>AI Theme</span>
              </button>
            </div>
          </div>

          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300">Board Size</label>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
              {(
                [
                  { id: "mini", label: "Mini", sub: "5–7×7 · 2 min" },
                  { id: "midi", label: "Midi", sub: "9×9 · 5 min" },
                  { id: "quick", label: "Quick", sub: "11×11 · 10 min" },
                  { id: "standard", label: "Standard", sub: "13×13 · 15 min" },
                  { id: "sunday", label: "Sunday", sub: "15×15 · Couch" },
                ] as const
              ).map((sz) => (
                <button
                  key={sz.id}
                  type="button"
                  onClick={() => setCrosswordSize(sz.id)}
                  className={`p-2.5 rounded-xl border text-left transition ${
                    crosswordSize === sz.id
                      ? "bg-emerald-500/15 border-emerald-500 text-emerald-200"
                      : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800/70"
                  }`}
                >
                  <div className="text-xs font-bold">{sz.label}</div>
                  <div className="text-[10px] text-slate-400">{sz.sub}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300">Difficulty</label>
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  { id: "easy", label: "Easy", sub: "Starter letters + shorter words" },
                  { id: "medium", label: "Medium", sub: "Classic balanced crossword" },
                  { id: "hard", label: "Hard", sub: "Richer vocab, no word-length hints" },
                ] as const
              ).map((df) => (
                <button
                  key={df.id}
                  type="button"
                  onClick={() => setCrosswordDiff(df.id)}
                  className={`p-2.5 rounded-xl border text-left transition ${
                    crosswordDiff === df.id
                      ? "bg-cyan-500/15 border-cyan-500 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800/70"
                  }`}
                >
                  <div className="text-xs font-bold">{df.label}</div>
                  <div className="text-[10px] text-slate-400">{df.sub}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center">
            <div className="space-y-1">
              <label className="text-xs font-semibold text-slate-300">Built-in Theme</label>
              <select
                value={crosswordPackIndex}
                onChange={(e) => setCrosswordPackIndex(e.target.value)}
                disabled={crosswordDaily}
                className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-200 disabled:opacity-50"
              >
                <option value="random">🎲 Surprise Me (Random Theme)</option>
                {(status?.crossword_themes || []).map((t) => (
                  <option key={t.index} value={String(t.index)}>
                    {t.title} — {t.theme}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer sm:pt-5">
              <input
                type="checkbox"
                checked={crosswordDaily}
                onChange={(e) => setCrosswordDaily(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900"
              />
              <span>Play Today&apos;s Daily Crossword</span>
            </label>
          </div>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("crossword", {
                mode: "coop",
                difficulty: crosswordDiff,
                options: {
                  size: crosswordSize,
                  difficulty: crosswordDiff,
                  daily: crosswordDaily,
                  ...(crosswordDaily || crosswordPackIndex === "random"
                    ? {}
                    : { pack_index: Number(crosswordPackIndex) }),
                },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>
              Start {crosswordDiff.charAt(0).toUpperCase() + crosswordDiff.slice(1)}{" "}
              {crosswordSize.charAt(0).toUpperCase() + crosswordSize.slice(1)} Crossword
            </span>
          </button>

          {/* Picture Crosswords Showcase */}
          {(status?.picture_packs || []).length > 0 && (
            <div className="pt-3 border-t border-slate-800 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-bold text-cyan-200">
                  <Camera className="w-3.5 h-3.5 text-cyan-400" />
                  <span>Picture Crosswords (Uses Selected Size &amp; Difficulty)</span>
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {(status?.picture_packs || []).map((pk) => (
                  <button
                    key={pk.index}
                    type="button"
                    disabled={roomLoading}
                    onClick={() =>
                      handleLaunchGame("crossword", {
                        mode: "coop",
                        difficulty: crosswordDiff,
                        options: {
                          size: crosswordSize,
                          difficulty: crosswordDiff,
                          picture_pack_index: pk.index,
                        },
                      })
                    }
                    className="p-2.5 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-cyan-500/40 text-left transition"
                  >
                    <div className="text-xs font-bold text-slate-100">{pk.title}</div>
                    <div className="text-[11px] text-slate-400">{pk.hint}</div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>
      ) : activeTab === "games_wordle" ? (
        /* WORDLE LAUNCHER */
        <section className="max-w-2xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-500/35 flex items-center justify-center text-amber-300">
              <Type className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-slate-100">Wordle (5-Letter)</h1>
              <p className="text-xs text-slate-400">
                Race the same secret word with live spoiler-free colored tile updates, or alternate turns in Co-op.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setWordleMode("race")}
              className={`p-3 rounded-xl border text-left ${
                wordleMode === "race"
                  ? "bg-violet-500/15 border-violet-500 text-violet-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <div className="text-sm font-bold">2-Phone Race</div>
              <div className="text-[11px] text-slate-400">Same secret word, see partner&apos;s color blocks live</div>
            </button>
            <button
              type="button"
              onClick={() => setWordleMode("coop")}
              className={`p-3 rounded-xl border text-left ${
                wordleMode === "coop"
                  ? "bg-emerald-500/15 border-emerald-500 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <div className="text-sm font-bold">Co-op Shared Board</div>
              <div className="text-[11px] text-slate-400">Solve 6 shared guesses together</div>
            </button>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={wordleDaily}
              onChange={(e) => setWordleDaily(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900"
            />
            <span>Use Today&apos;s Daily Word</span>
          </label>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("wordle", {
                mode: wordleMode,
                difficulty: wordleDaily ? "daily" : "unlimited",
                options: { daily: wordleDaily },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>Start Wordle Room</span>
          </button>
        </section>
      ) : activeTab === "games_connections" ? (
        /* CONNECTIONS LAUNCHER */
        <section className="max-w-2xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-violet-500/15 border border-violet-500/35 flex items-center justify-center text-violet-300">
                <LayoutGrid className="w-5 h-5" />
              </div>
              <div>
                <h1 className="text-lg font-bold text-slate-100">Connections (4×4)</h1>
                <p className="text-xs text-slate-400">
                  Group 16 words into 4 secret categories — 10 handcrafted packs plus unlimited AI themes.
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setThemeModalGame("connections");
                setThemeModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-xs font-semibold text-violet-200"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>AI Theme</span>
            </button>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setConnMode("coop")}
              className={`p-3 rounded-xl border text-left ${
                connMode === "coop"
                  ? "bg-emerald-500/15 border-emerald-500 text-emerald-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <div className="text-sm font-bold">Co-op Together</div>
              <div className="text-[11px] text-slate-400">See partner&apos;s highlighted tiles in real time</div>
            </button>
            <button
              type="button"
              onClick={() => setConnMode("race")}
              className={`p-3 rounded-xl border text-left ${
                connMode === "race"
                  ? "bg-violet-500/15 border-violet-500 text-violet-200"
                  : "bg-slate-900 border-slate-700 text-slate-300"
              }`}
            >
              <div className="text-sm font-bold">2-Phone Race</div>
              <div className="text-[11px] text-slate-400">First to solve all 4 categories wins</div>
            </button>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={connDaily}
              onChange={(e) => setConnDaily(e.target.checked)}
              className="rounded border-slate-600 bg-slate-900"
            />
            <span>Play Today&apos;s Daily Board</span>
          </label>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("connections", {
                mode: connMode,
                difficulty: connDaily ? "daily" : "standard",
                options: { daily: connDaily },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>Start Connections Room</span>
          </button>
        </section>
      ) : activeTab === "games_spectrum" ? (
        /* SPECTRUM LAUNCHER */
        <section className="max-w-xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-lg font-bold text-slate-100">Spectrum (Wavelength)</h1>
              <p className="text-xs text-slate-400">
                Clue Giver sees the secret target zone on their phone and drops a 1–3 word clue; Guesser slides the dial live until lock-in. Roles swap every round!
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setThemeModalGame("spectrum");
                setThemeModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-xs font-semibold text-violet-200 shrink-0"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>AI Theme</span>
            </button>
          </div>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() => handleLaunchGame("spectrum", { mode: "coop" })}
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>Play 10-Card Spectrum Deck</span>
          </button>
        </section>
      ) : activeTab === "games_trivia" ? (
        /* TRIVIA DUEL LAUNCHER */
        <section className="max-w-xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-lg font-bold text-slate-100">Trivia Duel</h1>
              <p className="text-xs text-slate-400">
                Both phones lock answers privately — zero peeking! Auto-reveals with fun facts &amp; streak bonuses once both lock in.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setThemeModalGame("trivia");
                setThemeModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-xs font-semibold text-violet-200 shrink-0"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>AI Theme</span>
            </button>
          </div>

          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-300">Category</label>
            <select
              value={triviaCategory}
              onChange={(e) => setTriviaCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-200"
            >
              <option value="mixed">Mixed Grab Bag</option>
              <option value="movies_tv">Movies &amp; TV</option>
              <option value="food_travel">Food &amp; Travel</option>
              <option value="science_nature">Science &amp; Nature</option>
              <option value="sports_history">Sports &amp; History</option>
              <option value="geography">World Geography</option>
            </select>
          </div>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("trivia", {
                mode: "duel",
                difficulty: triviaCategory,
                options: { category: triviaCategory },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>Start 8-Question Trivia Duel</span>
          </button>
        </section>
      ) : activeTab === "games_wordhunt" ? (
        /* WORD HUNT LAUNCHER */
        <section className="max-w-xl mx-auto bg-[#0d1424] border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h1 className="text-lg font-bold text-slate-100">Word Hunt (Boggle)</h1>
              <p className="text-xs text-slate-400">
                Swipe or tap words on the dice grid before the timer runs out. Duplicate words cancel out and missed gems are revealed after!
              </p>
            </div>
            <Users className="w-5 h-5 text-cyan-400 shrink-0" />
          </div>

          <div className="space-y-3">
            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300">Board Size</label>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setBoggleSize(4)}
                  className={`py-2 rounded-xl border font-semibold ${
                    boggleSize === 4
                      ? "bg-cyan-500/20 border-cyan-500 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  4×4 Classic (3+ letters)
                </button>
                <button
                  type="button"
                  onClick={() => setBoggleSize(5)}
                  className={`py-2 rounded-xl border font-semibold ${
                    boggleSize === 5
                      ? "bg-cyan-500/20 border-cyan-500 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  5×5 Big Boggle (4+ letters)
                </button>
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300">Round Timer</label>
              <div className="grid grid-cols-3 gap-2 text-xs">
                {([60, 120, 180] as const).map((sec) => (
                  <button
                    key={sec}
                    type="button"
                    onClick={() => setBoggleSeconds(sec)}
                    className={`py-2 rounded-xl border font-semibold ${
                      boggleSeconds === sec
                        ? "bg-emerald-500/20 border-emerald-500 text-emerald-200"
                        : "bg-slate-900 border-slate-700 text-slate-400"
                    }`}
                  >
                    {sec / 60} min
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-slate-300">Match Format</label>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => setBoggleRounds(1)}
                  className={`py-2 rounded-xl border font-semibold ${
                    boggleRounds === 1
                      ? "bg-violet-500/20 border-violet-500 text-violet-200"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  Single Round
                </button>
                <button
                  type="button"
                  onClick={() => setBoggleRounds(3)}
                  className={`py-2 rounded-xl border font-semibold ${
                    boggleRounds === 3
                      ? "bg-violet-500/20 border-violet-500 text-violet-200"
                      : "bg-slate-900 border-slate-700 text-slate-400"
                  }`}
                >
                  Best of 3
                </button>
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={roomLoading}
            onClick={() =>
              handleLaunchGame("wordhunt", {
                mode: "duel",
                difficulty: `${boggleSize}x${boggleSize}`,
                options: {
                  board_size: boggleSize,
                  duration_seconds: boggleSeconds,
                  total_rounds: boggleRounds,
                },
              })
            }
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-2"
          >
            <Play className="w-4 h-4" />
            <span>
              Start {boggleSize}×{boggleSize} Word Hunt ({boggleSeconds / 60}m
              {boggleRounds === 3 ? " · Bo3" : ""})
            </span>
          </button>
        </section>
      ) : activeTab === "games_agent" ? (
        /* GAME MASTER AI WORKSPACE */
        <StandardAgentWorkspace
          appId="games"
          enableVoice={false}
          context={{
            active_room_code: room?.room_code || null,
            active_game_type: room?.game_type || null,
            player_id: playerId,
            player_name: playerName,
          }}
          contextLabel={room ? `Active Room: ${room.room_code} (${room.title})` : undefined}
          onNavigateHash={onNavigateHash}
          onDataMutated={refreshLobbyData}
        />
      ) : activeTab === "games_history" ? (
        /* SCORES & SAVED CUSTOM THEMES */
        <div className="space-y-5">
          {/* Summary */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5">
              <div className="text-[11px] text-slate-400">Games Finished</div>
              <div className="text-2xl font-extrabold text-slate-100 mt-0.5">
                {summary?.total_games ?? 0}
              </div>
            </div>
            <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5">
              <div className="text-[11px] text-slate-400">Co-op Wins</div>
              <div className="text-2xl font-extrabold text-emerald-400 mt-0.5">
                {summary?.coop_wins ?? 0}
              </div>
            </div>
            {Object.entries(summary?.wins_by_player || {})
              .slice(0, 2)
              .map(([pname, wins]) => (
                <div key={pname} className="bg-[#0d1424] border border-slate-800 rounded-xl p-3.5">
                  <div className="text-[11px] text-slate-400 truncate">{pname} Wins</div>
                  <div className="text-2xl font-extrabold text-amber-400 mt-0.5">{wins}</div>
                </div>
              ))}
          </div>

          {/* Saved Custom Gemini Themes */}
          <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-100">Saved Custom Theme Puzzles</h2>
              <button
                type="button"
                onClick={() => {
                  setThemeModalGame("connections");
                  setThemeModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-bold"
              >
                <Sparkles className="w-3.5 h-3.5" />
                <span>Create New</span>
              </button>
            </div>
            {customPuzzles.length === 0 ? (
              <p className="text-xs text-slate-500">
                No custom puzzles generated yet. Click &quot;Create New&quot; to build a custom Crossword, Connections, Trivia, or Spectrum round on any topic.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {customPuzzles.map((cp) => (
                  <div
                    key={cp.id}
                    className="p-3 rounded-xl bg-slate-900/70 border border-slate-800 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-bold text-slate-100 truncate">{cp.title}</div>
                      <div className="text-[11px] text-slate-400 uppercase">
                        {cp.game_type} · {cp.theme}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        disabled={roomLoading}
                        onClick={() =>
                          handleLaunchGame(cp.game_type, {
                            options: { custom_puzzle_id: cp.id },
                          })
                        }
                        className="px-2.5 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                      >
                        Play
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await gamesApi.deleteCustomPuzzle(cp.id);
                            refreshLobbyData();
                          } catch (ex) {
                            setRoomError(ex instanceof Error ? ex.message : "Failed to delete custom puzzle.");
                          }
                        }}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-slate-800"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Match History */}
          <section className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
            <h2 className="text-sm font-bold text-slate-100">Recent Match Log</h2>
            {history.length === 0 ? (
              <p className="text-xs text-slate-500">Complete a game to start building your couch scoreboard!</p>
            ) : (
              <div className="space-y-2">
                {history.map((h) => (
                  <div
                    key={h.id}
                    className="px-3 py-2 rounded-xl bg-slate-900/60 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div>
                      <span className="font-bold text-slate-100">{h.title}</span>
                      <span className="ml-2 uppercase text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                        {h.game_type} · {h.mode}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 text-slate-300">
                      <span className="text-emerald-300 font-semibold">
                        {h.winner_name ? `Winner: ${h.winner_name}` : h.outcome}
                      </span>
                      <span className="text-slate-500">{h.duration_seconds}s</span>
                      <button
                        type="button"
                        aria-label="Delete match history entry"
                        title="Delete match"
                        onClick={async () => {
                          try {
                            await gamesApi.deleteHistoryEntry(h.id);
                            refreshLobbyData();
                          } catch (ex) {
                            setRoomError(ex instanceof Error ? ex.message : "Failed to delete match entry.");
                          }
                        }}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-slate-800 transition-colors"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : (
        /* COUCH LOBBY (DEFAULT VIEW) */
        <div className="space-y-5">
          {/* Top Wi-Fi Connect & Player Identity Bar */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <div className="lg:col-span-7 bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Gamepad2 className="w-5 h-5 text-emerald-400" />
                  <h1 className="text-base font-bold text-slate-100">Parlor · 2-Device Couch Play</h1>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setJudgeModalOpen(true)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-xs font-semibold text-emerald-200"
                  >
                    <Scale className="w-3.5 h-3.5" />
                    <span>Local AI Judge</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setThemeModalGame("connections");
                      setThemeModalOpen(true);
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-violet-500/15 hover:bg-violet-500/25 border border-violet-500/40 text-xs font-semibold text-violet-200"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>Custom AI Theme</span>
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {/* Player Name */}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    const saved = updatePlayerName(nameInput);
                    setNameInput(saved);
                    setNameSaved(true);
                    window.setTimeout(() => setNameSaved(false), 1800);
                  }}
                  className="flex items-center gap-1.5"
                >
                  <div className="relative flex-1">
                    <User className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" />
                    <input
                      type="text"
                      value={nameInput}
                      onChange={(e) => setNameInput(e.target.value)}
                      onBlur={() => {
                        const saved = updatePlayerName(nameInput);
                        setNameInput(saved);
                      }}
                      placeholder="Your Name"
                      className="w-full pl-8 pr-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                  <button
                    type="submit"
                    className={`px-2.5 py-1.5 rounded-xl border text-xs font-semibold transition ${
                      nameSaved
                        ? "bg-emerald-500/20 border-emerald-500 text-emerald-300"
                        : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                    }`}
                  >
                    {nameSaved ? "Saved!" : "Save"}
                  </button>
                </form>

                {/* Join by 4-letter Room Code */}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    handleJoinRoomClick(joinInput);
                  }}
                  className="flex items-center gap-1.5"
                >
                  <input
                    type="text"
                    maxLength={6}
                    value={joinInput}
                    onChange={(e) => setJoinInput(e.target.value.toUpperCase())}
                    placeholder="Room Code (e.g. ABCD)"
                    className="flex-1 px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-700 text-xs font-mono uppercase tracking-widest text-slate-100 placeholder:tracking-normal focus:outline-none focus:border-cyan-500"
                  />
                  <button
                    type="submit"
                    disabled={!joinInput.trim() || roomLoading}
                    className="px-3.5 py-1.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 disabled:opacity-40 text-slate-950 text-xs font-bold"
                  >
                    Join
                  </button>
                </form>
              </div>

              {/* LAN Phone URL Banner */}
              <div className="p-2.5 rounded-xl bg-slate-900/80 border border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <Wifi className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span className="text-slate-400 shrink-0">2nd Phone URL:</span>
                  <code className="text-cyan-300 font-mono truncate">{lanUrlDisplay}</code>
                </div>
                <button
                  type="button"
                  onClick={handleCopyHostUrl}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 font-medium shrink-0"
                >
                  {copiedHost ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                  <span>{copiedHost ? "Copied" : "Copy URL"}</span>
                </button>
              </div>
            </div>

            {/* Active Wi-Fi Rooms */}
            <div className="lg:col-span-5 bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wider text-slate-400">
                  Active Wi-Fi Rooms ({roomsList.length})
                </span>
                <button
                  type="button"
                  onClick={refreshLobbyData}
                  className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"
                  title="Refresh rooms"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                </button>
              </div>

              {roomsList.length === 0 ? (
                <div className="py-6 text-center text-xs text-slate-500">
                  No open rooms yet — start any game below and your partner can tap Join right here!
                </div>
              ) : (
                <div className="space-y-1.5">
                  <div className="space-y-1.5 max-h-48 overflow-y-auto">
                    {(showAllRooms ? roomsList : roomsList.slice(0, 6)).map((rm) => (
                      <div
                        key={rm.room_code}
                        className="px-2.5 py-2 rounded-xl bg-slate-900/70 border border-slate-800 flex items-center justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-emerald-300">
                              {rm.room_code}
                            </span>
                            <span className="text-xs font-semibold text-slate-100 truncate">
                              {rm.title}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-400 truncate">
                            {rm.players.map((p) => p.name).join(", ") || "Waiting"} ·{" "}
                            {rm.status === "completed" ? "Finished" : "Active"}
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            type="button"
                            disabled={roomLoading}
                            onClick={() => handleJoinRoomClick(rm.room_code)}
                            className="px-2.5 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                          >
                            Join
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (confirmDeleteRoom !== rm.room_code) {
                                setConfirmDeleteRoom(rm.room_code);
                                return;
                              }
                              setConfirmDeleteRoom(null);
                              try {
                                await gamesApi.deleteRoom(rm.room_code);
                                refreshLobbyData();
                              } catch (ex) {
                                setRoomError(ex instanceof Error ? ex.message : "Failed to close room.");
                              }
                            }}
                            className={`px-1.5 py-1 rounded-lg text-[11px] font-semibold transition ${
                              confirmDeleteRoom === rm.room_code
                                ? "bg-rose-500 text-white"
                                : "text-slate-500 hover:text-rose-300 hover:bg-slate-800"
                            }`}
                            title={confirmDeleteRoom === rm.room_code ? "Click again to confirm delete" : "Close room"}
                          >
                            {confirmDeleteRoom === rm.room_code ? "Confirm?" : <Trash2 className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                  {roomsList.length > 6 && (
                    <button
                      type="button"
                      onClick={() => setShowAllRooms((s) => !s)}
                      className="w-full py-1 text-[11px] font-semibold text-slate-400 hover:text-slate-200"
                    >
                      {showAllRooms ? "Show fewer rooms" : `Show all ${roomsList.length} rooms`}
                    </button>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* 7 Couch Game Launch Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {/* 1. Sudoku */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-emerald-400">
                    Co-op or Race
                  </span>
                  <Grid3X3 className="w-4 h-4 text-emerald-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Sudoku</h2>
                <p className="text-xs text-slate-400">
                  Pencil notes, smart logic hints &amp; live cursors or 2-phone percentage race.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() =>
                    handleLaunchGame("sudoku", { mode: "coop", difficulty: "medium" })
                  }
                  className="py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  Co-op Medium
                </button>
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/games/sudoku")}
                  className="py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  Options
                </button>
              </div>
            </div>

            {/* 2. Crosswords */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-cyan-400">
                    Co-op Shared Grid
                  </span>
                  <Puzzle className="w-4 h-4 text-cyan-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Crosswords</h2>
                <p className="text-xs text-slate-400">
                  Mini to 15×15 Sunday grids, 5 color themes, pencil notes, partner pings &amp; chimes.
                </p>
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() =>
                    handleLaunchGame("crossword", {
                      mode: "coop",
                      difficulty: "medium",
                      options: { size: "mini", difficulty: "medium" },
                    })
                  }
                  className="py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  Mini
                </button>
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() =>
                    handleLaunchGame("crossword", {
                      mode: "coop",
                      difficulty: "medium",
                      options: { size: "sunday", difficulty: "medium" },
                    })
                  }
                  className="py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  15×15
                </button>
                <button
                  type="button"
                  onClick={() => onNavigateHash("#/games/crossword")}
                  className="py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  All 5 Sizes
                </button>
              </div>
            </div>

            {/* 3. Wordle */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-amber-400">
                    Race or Co-op
                  </span>
                  <Type className="w-4 h-4 text-amber-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Wordle</h2>
                <p className="text-xs text-slate-400">
                  Spoiler-free 2-phone race on the same word, or challenge your partner with a custom 5-letter word.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("wordle", { mode: "race" })}
                  className="py-2 rounded-xl bg-amber-500 hover:bg-amber-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  Race Now
                </button>
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("wordle", { mode: "coop" })}
                  className="py-2 rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  Co-op
                </button>
              </div>
            </div>

            {/* 4. Connections */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-violet-400">
                    4×4 Categories
                  </span>
                  <LayoutGrid className="w-4 h-4 text-violet-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Connections</h2>
                <p className="text-xs text-slate-400">
                  Find 4 hidden groups of 4. See partner tile dots live in Co-op or race head-to-head.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("connections", { mode: "coop" })}
                  className="py-2 rounded-xl bg-violet-500 hover:bg-violet-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  Co-op Board
                </button>
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("connections", { mode: "race" })}
                  className="py-2 rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  Race
                </button>
              </div>
            </div>

            {/* 5. Spectrum */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-rose-400">
                    Wavelength-Style
                  </span>
                  <Compass className="w-4 h-4 text-rose-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Spectrum</h2>
                <p className="text-xs text-slate-400">
                  Only the Clue Giver&apos;s phone shows the secret dial target — give a clue and lock the needle together.
                </p>
              </div>
              <button
                type="button"
                disabled={roomLoading}
                onClick={() => handleLaunchGame("spectrum", { mode: "coop" })}
                className="w-full py-2 rounded-xl bg-rose-500 hover:bg-rose-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
              >
                Play Spectrum
              </button>
            </div>

            {/* 6. Trivia Duel & Word Hunt */}
            <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 flex flex-col justify-between space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-sky-400">
                    2-Device Duels
                  </span>
                  <Trophy className="w-4 h-4 text-sky-400" />
                </div>
                <h2 className="text-base font-bold text-slate-100">Trivia &amp; Word Hunt</h2>
                <p className="text-xs text-slate-400">
                  Private-pick 8-question Trivia Duel or 2-minute 4×4 Boggle sprint where duplicates cancel out.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("trivia", { mode: "duel" })}
                  className="py-2 rounded-xl bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 text-xs font-bold"
                >
                  Trivia Duel
                </button>
                <button
                  type="button"
                  disabled={roomLoading}
                  onClick={() => handleLaunchGame("wordhunt", { mode: "duel" })}
                  className="py-2 rounded-xl bg-slate-800 hover:bg-slate-700 disabled:opacity-50 border border-slate-700 text-slate-200 text-xs font-semibold"
                >
                  Word Hunt
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      <ThemeGeneratorModal
        open={themeModalOpen}
        geminiConfigured={status?.gemini_configured ?? false}
        initialGameType={themeModalGame}
        initialIncludePicture={themeModalPicture}
        onClose={() => {
          setThemeModalOpen(false);
          setThemeModalPicture(false);
        }}
        onLaunchCustomPuzzle={(gt, customId, sz) =>
          handleLaunchGame(gt, {
            mode: gt === "trivia" ? "duel" : "coop",
            difficulty: gt === "crossword" ? sz || "medium" : "medium",
            options: { custom_puzzle_id: customId },
          })
        }
      />
      <AiJudgeModal
        open={judgeModalOpen}
        defaultPlayerName={playerName}
        onClose={() => setJudgeModalOpen(false)}
      />
    </main>
  );
};
