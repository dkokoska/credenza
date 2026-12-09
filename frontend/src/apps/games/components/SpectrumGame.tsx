import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Eye, EyeOff, RefreshCw, Send, Sparkles, Users } from "lucide-react";
import type { ProjectedRoom, SpectrumProjected } from "../types";
import { PuzzlePictureCard } from "./PuzzlePictureCard";

interface Props {
  room: ProjectedRoom;
  playerId: string;
  onAction: (action: string, payload?: Record<string, unknown>) => void;
}

function polarToCartesian(cx: number, cy: number, r: number, value0to100: number) {
  // Map 0 -> 180 deg (left) to 100 -> 0 deg (right)
  const angleRad = ((100 - value0to100) / 100) * Math.PI;
  return {
    x: cx + r * Math.cos(angleRad),
    y: cy - r * Math.sin(angleRad),
  };
}

function wedgePath(cx: number, cy: number, r: number, startVal: number, endVal: number): string {
  const s = Math.max(0, Math.min(100, startVal));
  const e = Math.max(0, Math.min(100, endVal));
  if (e <= s) return "";
  const p1 = polarToCartesian(cx, cy, r, s);
  const p2 = polarToCartesian(cx, cy, r, e);
  return `M ${cx} ${cy} L ${p1.x.toFixed(2)} ${p1.y.toFixed(2)} A ${r} ${r} 0 0 1 ${p2.x.toFixed(2)} ${p2.y.toFixed(2)} Z`;
}

export const SpectrumGame: React.FC<Props> = ({ room, playerId, onAction }) => {
  const { puzzle, state } = room as ProjectedRoom<SpectrumProjected["puzzle"], SpectrumProjected["state"]>;
  const [clueDraft, setClueDraft] = useState(state.clue_text || "");
  const [hidePeek, setHidePeek] = useState(false);
  const [localDial, setLocalDial] = useState<number>(state.dial_position);
  const lastDialSentRef = useRef(0);

  useEffect(() => {
    setClueDraft(state.clue_text || "");
  }, [state.clue_text, state.round_index]);

  useEffect(() => {
    setHidePeek(false);
  }, [state.round_index]);

  useEffect(() => {
    setLocalDial(state.dial_position);
  }, [state.dial_position, state.round_index]);

  const isClueGiver = state.clue_giver_id === playerId;
  const twoPlayers = room.players.length >= 2;
  const dialLockedForMe = state.phase === "revealed" || (isClueGiver && twoPlayers);
  const clueGiverName =
    room.players.find((p) => p.id === state.clue_giver_id)?.name || "Clue Giver";
  const showWedges = state.target !== null && (state.phase === "revealed" || !hidePeek);
  const needlePos = polarToCartesian(160, 155, 118, localDial);
  const isLastRound = state.round_index + 1 >= puzzle.total_rounds;

  const handleDialChange = (val: number) => {
    setLocalDial(val);
    const now = Date.now();
    if (now - lastDialSentRef.current >= 120) {
      lastDialSentRef.current = now;
      onAction("set_dial", { position: val });
    }
  };

  const commitDial = (val: number) => {
    lastDialSentRef.current = Date.now();
    onAction("set_dial", { position: val });
  };

  const handleClueSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!clueDraft.trim()) return;
    onAction("set_clue", { clue: clueDraft.trim() });
  };

  return (
    <div className="space-y-4 max-w-xl mx-auto select-none">
      {/* Round & Score Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div>
          <span className="font-bold text-slate-100">{puzzle.title}</span>
          <span className="ml-2 text-slate-400">
            Round {state.round_num} / {puzzle.total_rounds}
          </span>
        </div>
        <div className="px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 font-bold">
          Team Score: {state.team_score}
        </div>
      </div>

      {!twoPlayers && room.status === "active" && (
        <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-center gap-2">
          <Users className="w-4 h-4 text-amber-400 shrink-0" />
          <span>Waiting for partner to join so you can alternate Clue Giver &amp; Guesser roles.</span>
        </div>
      )}

      {/* Role Banner */}
      <PuzzlePictureCard
        imageUrl={puzzle.image_data_url}
        caption={puzzle.image_caption}
        subject={puzzle.image_subject}
      />
      <div
        className={`p-3 rounded-xl border flex flex-wrap items-center justify-between gap-2 text-xs ${
          isClueGiver
            ? "bg-violet-500/15 border-violet-500/40 text-violet-200"
            : "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
        }`}
      >
        <div>
          {isClueGiver ? (
            <span>
              <strong>You are the Clue Giver!</strong> Give a 1–3 word clue pointing your partner toward the hidden target zone.
            </span>
          ) : (
            <span>
              <strong>You are the Guesser!</strong> Slide the needle based on{" "}
              <strong>{clueGiverName}</strong>&apos;s clue, then lock it in.
            </span>
          )}
        </div>
        {isClueGiver && state.phase === "guessing" && (
          <button
            type="button"
            onClick={() => setHidePeek((h) => !h)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-900/70 border border-slate-700 text-[11px] text-slate-200"
          >
            {hidePeek ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
            <span>{hidePeek ? "Show Target" : "Hide Screen"}</span>
          </button>
        )}
      </div>

      {/* Semicircular Wavelength Dial */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-2xl p-4 space-y-3">
        <div className="w-full max-w-[340px] mx-auto">
          <svg viewBox="0 0 320 175" className="w-full h-auto overflow-visible">
            {/* Base semicircle */}
            <path
              d={wedgePath(160, 155, 130, 0, 100)}
              fill="#0f172a"
              stroke="#334155"
              strokeWidth="2"
            />

            {/* Target zones when visible */}
            {showWedges && state.target !== null && (
              <>
                <path
                  d={wedgePath(160, 155, 128, state.target - 16, state.target + 16)}
                  fill="#0284c7"
                  opacity="0.7"
                />
                <path
                  d={wedgePath(160, 155, 128, state.target - 10, state.target + 10)}
                  fill="#f59e0b"
                  opacity="0.85"
                />
                <path
                  d={wedgePath(160, 155, 128, state.target - 4, state.target + 4)}
                  fill="#10b981"
                />
              </>
            )}

            {/* Inner hub cutout */}
            <circle cx="160" cy="155" r="22" fill="#0d1424" stroke="#334155" strokeWidth="2" />

            {/* Live Needle */}
            <line
              x1="160"
              y1="155"
              x2={needlePos.x}
              y2={needlePos.y}
              stroke="#f43f5e"
              strokeWidth="4"
              strokeLinecap="round"
            />
            <circle cx="160" cy="155" r="8" fill="#f43f5e" />
          </svg>
        </div>

        {/* Scale extremes */}
        <div className="grid grid-cols-2 gap-3 items-stretch">
          <div className="p-2.5 rounded-xl bg-sky-500/10 border border-sky-500/30 text-center">
            <div className="text-[10px] uppercase tracking-wider text-sky-400 font-bold">0 · Left</div>
            <div className="text-sm font-bold text-slate-100 mt-0.5">{state.left}</div>
          </div>
          <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-center">
            <div className="text-[10px] uppercase tracking-wider text-rose-400 font-bold">100 · Right</div>
            <div className="text-sm font-bold text-slate-100 mt-0.5">{state.right}</div>
          </div>
        </div>

        {/* Dial Slider */}
        <div className="space-y-1.5 pt-1">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>
              Dial Position
              {isClueGiver && twoPlayers && state.phase === "guessing" && " (Guesser controls needle)"}
            </span>
            <strong className="text-slate-100 font-mono">{localDial}</strong>
          </div>
          <input
            type="range"
            min={0}
            max={100}
            value={localDial}
            disabled={dialLockedForMe}
            onChange={(e) => handleDialChange(Number(e.target.value))}
            onPointerUp={(e) => commitDial(Number((e.target as HTMLInputElement).value))}
            onTouchEnd={(e) => commitDial(Number((e.target as HTMLInputElement).value))}
            onBlur={(e) => commitDial(Number(e.target.value))}
            className="w-full accent-rose-500 h-3 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
          />
        </div>
      </div>

      {/* Clue Display & Input */}
      <div className="bg-[#0d1424] border border-slate-800 rounded-xl p-4 space-y-3">
        {isClueGiver && state.phase === "guessing" ? (
          <div className="space-y-2">
            <form onSubmit={handleClueSubmit} className="flex gap-2">
              <input
                type="text"
                value={clueDraft}
                onChange={(e) => setClueDraft(e.target.value)}
                placeholder="Type a 1–3 word clue..."
                className="flex-1 px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-violet-500"
              />
              <button
                type="submit"
                disabled={!clueDraft.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-violet-500 hover:bg-violet-400 disabled:opacity-40 text-slate-950 text-xs font-bold"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Send</span>
              </button>
            </form>
            {state.clue_text && (
              <div className="text-[11px] text-emerald-300 font-medium">
                Clue live! &quot;{state.clue_text}&quot;
              </div>
            )}
          </div>
        ) : (
          <div className="text-center space-y-1">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
              {clueGiverName}&apos;s Clue
            </div>
            <div className="text-lg font-extrabold text-slate-100">
              {state.clue_text ? `"${state.clue_text}"` : "Waiting for clue..."}
            </div>
          </div>
        )}

        {state.phase === "guessing" && !(isClueGiver && twoPlayers) && (
          <button
            type="button"
            onClick={() => onAction("lock_guess", { position: localDial })}
            className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-1.5 transition"
          >
            <Check className="w-4 h-4" />
            <span>Lock In Guess ({localDial})</span>
          </button>
        )}

        {state.phase === "revealed" && (
          <div className="space-y-3 pt-1">
            <div className="p-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-center space-y-1">
              <div className="text-base font-extrabold text-emerald-200 flex items-center justify-center gap-1.5">
                <Sparkles className="w-4 h-4 text-emerald-400" />
                <span>{state.round_label}</span>
              </div>
              <div className="text-xs text-slate-300">
                Target was <strong>{state.target}</strong> · Dial landed at{" "}
                <strong>{state.dial_position}</strong>
              </div>
            </div>

            {!isLastRound ? (
              <button
                type="button"
                onClick={() => onAction("next_round")}
                className="w-full py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-1.5 transition"
              >
                <span>Next Card &amp; Swap Clue Giver</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            ) : (
              <div className="space-y-2.5">
                <div className="text-center text-xs text-emerald-300 font-semibold">
                  Deck complete! Final Team Score: {state.team_score}
                </div>
                {state.round_history && state.round_history.length > 0 && (
                  <div className="space-y-1 max-h-40 overflow-y-auto text-[11px] bg-slate-900/70 border border-slate-800 rounded-xl p-2.5">
                    {state.round_history.map((rh) => (
                      <div key={rh.round_num} className="flex items-center justify-between gap-2 text-slate-300">
                        <span className="truncate">
                          #{rh.round_num} {rh.left} ↔ {rh.right}{rh.clue ? ` ("${rh.clue}")` : ""}
                        </span>
                        <span className="font-mono text-emerald-300 shrink-0">+{rh.points}</span>
                      </div>
                    ))}
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => onAction("new_round")}
                  className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-bold inline-flex items-center justify-center gap-1.5 transition"
                >
                  <RefreshCw className="w-4 h-4" />
                  <span>Play Again</span>
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
