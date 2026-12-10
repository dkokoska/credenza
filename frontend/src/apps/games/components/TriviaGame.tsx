import React, { useEffect, useState } from "react";
import { ArrowRight, Bot, CheckCircle2, Eye, Loader2, RefreshCw, Sparkles, Trophy, XCircle } from "lucide-react";
import { gamesApi } from "../api";
import type { ProjectedRoom, TriviaProjected } from "../types";
import { PuzzlePictureCard } from "./PuzzlePictureCard";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
}

const TriviaBotBar: React.FC<{
  roomCode: string;
  playerId: string;
  isRevealed: boolean;
  hasBotAnswered: boolean;
}> = ({ roomCode, playerId, isRevealed, hasBotAnswered }) => {
  const [busy, setBusy] = useState(false);
  const [difficulty, setDifficulty] = useState<"casual" | "sharp">("sharp");
  const [quip, setQuip] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const handleBotPlay = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await gamesApi.botPlay(roomCode, { player_id: playerId, difficulty });
      setQuip(res.quip ? `${res.bot_name}: "${res.quip}"` : "Local Bot locked in an answer.");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Local Bot failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-1.5">
      {!isRevealed && (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setDifficulty((d) => (d === "sharp" ? "casual" : "sharp"))}
            className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-700 text-[11px] font-semibold text-slate-300 hover:border-slate-500"
            title="Toggle Local Bot skill"
          >
            Bot: {difficulty === "sharp" ? "Sharp" : "Casual"}
          </button>
          <button
            type="button"
            disabled={busy || hasBotAnswered}
            onClick={handleBotPlay}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 disabled:opacity-50 border border-emerald-500/40 text-xs font-semibold text-emerald-200"
          >
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Bot className="w-3.5 h-3.5" />}
            <span>{hasBotAnswered ? "Bot Locked" : "Local Bot Answer"}</span>
          </button>
        </div>
      )}
      {quip && <div className="text-[11px] text-emerald-300/90 italic">{quip}</div>}
      {err && <div className="text-[11px] text-rose-300">{err}</div>}
    </div>
  );
};

const LETTERS = ["A", "B", "C", "D"];

export const TriviaGame: React.FC<Props> = ({ room, playerId, onAction }) => {
  const { puzzle, state } = room as ProjectedRoom<TriviaProjected["puzzle"], TriviaProjected["state"]>;
  const [confirmReveal, setConfirmReveal] = useState(false);

  const isRevealed = state.phase === "revealed";
  const isLast = state.q_index + 1 >= puzzle.total_questions;
  const allLocked =
    room.players.length > 0 && room.players.every((p) => Boolean(state.locked_players?.[p.id]));

  useEffect(() => {
    setConfirmReveal(false);
  }, [state.q_index, isRevealed]);

  useEffect(() => {
    if (!confirmReveal) return;
    const id = window.setTimeout(() => setConfirmReveal(false), 3000);
    return () => window.clearTimeout(id);
  }, [confirmReveal]);

  const handleRevealClick = () => {
    if (allLocked || room.players.length <= 1 || confirmReveal) {
      setConfirmReveal(false);
      onAction("reveal_question");
      return;
    }
    setConfirmReveal(true);
  };

  return (
    <div className="space-y-4 max-w-xl mx-auto select-none">
      {/* Header & Head-to-head Scoreboard */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div>
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          <span className="ml-2 text-slate-400">
            Question {state.q_index + 1} / {puzzle.total_questions}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
        {room.players.map((p) => {
          const score = state.scores?.[p.id] ?? 0;
          const locked = state.locked_players?.[p.id];
          const award = state.last_awards?.[p.id] ?? 0;
          const curStreak = state.streak?.[p.id] ?? 0;
          return (
            <div
              key={p.id}
              className="bg-[#0d1424] border border-slate-800 rounded-xl px-3 py-2 flex items-center justify-between gap-2"
            >
              <div className="min-w-0">
                <div className="text-xs font-semibold text-slate-200 truncate">
                  {p.name}
                  {p.id === playerId ? " (You)" : ""}
                </div>
                <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
                  <span>
                    {isRevealed
                      ? award > 0
                        ? `+${award} pts`
                        : "0 pts"
                      : locked
                      ? "Locked in ✓"
                      : "Thinking..."}
                  </span>
                  {curStreak >= 2 && (
                    <span className="px-1 py-0.2 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold">
                      {curStreak}x
                    </span>
                  )}
                </div>
              </div>
              <div className="text-lg font-extrabold text-emerald-400">{score}</div>
            </div>
          );
        })}
      </div>

      {/* Question Card */}
      <PuzzlePictureCard
        imageUrl={puzzle.image_data_url}
        caption={puzzle.image_caption}
        subject={puzzle.image_subject}
      />
      <div className="bg-[#0d1424] border border-slate-700 rounded-2xl p-4 sm:p-5 space-y-4">
        <div className="text-base sm:text-lg font-bold text-slate-100 leading-snug">
          {state.question}
        </div>

        <div className="space-y-2">
          {state.options.map((opt, idx) => {
            const isMine = state.my_answer === idx;
            const isCorrect = isRevealed && state.correct_index === idx;
            const isWrongMine = isRevealed && isMine && !isCorrect;

            const pickedByNames = isRevealed
              ? room.players
                  .filter((p) => state.all_answers?.[p.id] === idx)
                  .map((p) => p.name)
              : [];

            let btnCls =
              "bg-slate-900/90 hover:bg-slate-800 border-slate-700 text-slate-100";
            if (!isRevealed && isMine) {
              btnCls = "bg-cyan-500/20 border-cyan-400 text-cyan-100";
            } else if (isCorrect) {
              btnCls = "bg-emerald-500/20 border-emerald-400 text-emerald-100";
            } else if (isWrongMine) {
              btnCls = "bg-rose-500/20 border-rose-400 text-rose-100";
            }

            return (
              <button
                key={idx}
                type="button"
                disabled={isRevealed}
                onClick={() => onAction("lock_answer", { option_index: idx })}
                className={`w-full px-3.5 py-3 rounded-xl border text-left flex items-center justify-between gap-2 transition ${btnCls}`}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <span className="w-6 h-6 rounded-md bg-slate-800 border border-slate-700 text-xs font-bold flex items-center justify-center shrink-0">
                    {LETTERS[idx]}
                  </span>
                  <span className="text-sm font-medium">{opt}</span>
                </span>
                <span className="flex items-center gap-1.5 shrink-0">
                  {pickedByNames.map((nm, pIdx) => (
                    <span
                      key={`${nm}-${pIdx}`}
                      className="px-2 py-0.5 rounded-full bg-slate-950/80 border border-slate-700 text-[10px] text-slate-200"
                    >
                      {nm}
                    </span>
                  ))}
                  {isCorrect && <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
                  {isWrongMine && <XCircle className="w-4 h-4 text-rose-400" />}
                </span>
              </button>
            );
          })}
        </div>

        {/* Fun Fact & Next Controls */}
        {!isRevealed ? (
          <div className="space-y-2 pt-1">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
              <span>
                {state.my_answer !== null && state.my_answer !== undefined
                  ? "Answer locked! Waiting for partner (or reveal early)."
                  : "Tap an option to lock in your answer."}
              </span>
              <button
                type="button"
                onClick={handleRevealClick}
                className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border font-medium shrink-0 transition ${
                  confirmReveal
                    ? "bg-amber-500 hover:bg-amber-400 border-amber-400 text-slate-950 font-bold"
                    : "bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200"
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span>{confirmReveal ? "Confirm Reveal?" : "Reveal Now"}</span>
              </button>
            </div>
            <TriviaBotBar
              roomCode={room.room_code}
              playerId={playerId}
              isRevealed={isRevealed}
              hasBotAnswered={Boolean(state.locked_players?.bot_local)}
            />
          </div>
        ) : (
          <div className="space-y-3 pt-1">
            {state.fun_fact && (
              <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-100 flex items-start gap-2">
                <Sparkles className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                <span>{state.fun_fact}</span>
              </div>
            )}
            {room.status !== "completed" && !isLast && (
              <button
                type="button"
                onClick={() => onAction("next_question")}
                className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-1.5 transition"
              >
                <ArrowRight className="w-4 h-4" />
                <span>Next Question</span>
              </button>
            )}
          </div>
        )}
      </div>

      {room.status === "completed" && (
        <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-emerald-200">
          <span className="flex items-center gap-2">
            <Trophy className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>
              {state.winner_name === "Tie"
                ? "Trivia Duel complete — It's a tie!"
                : state.winner_name
                ? `Trivia Duel complete — Winner: ${state.winner_name}!`
                : "Trivia Duel complete!"}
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
    </div>
  );
};
