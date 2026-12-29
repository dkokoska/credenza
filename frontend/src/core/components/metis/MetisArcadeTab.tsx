import React, { useState } from "react";
import { Compass, HelpCircle, Monitor, Trophy } from "lucide-react";
import { metisApi } from "../../metis/api";
import type { MetisController } from "../../metis/useMetisController";

export interface MetisArcadeTabProps {
  controller: MetisController;
  isStage: boolean;
  cls: {
    border: string;
    sub: string;
    textPrimary: string;
    textSecondary: string;
    input: string;
    badge: string;
    accentSoft: string;
    accentBtn: string;
  };
  onSwitchToChat: () => void;
}

export const MetisArcadeTab: React.FC<MetisArcadeTabProps> = ({
  controller,
  isStage,
  cls,
  onSwitchToChat,
}) => {
  const [arcadeInput, setArcadeInput] = useState("");
  const [arcadeTopic, setArcadeTopic] = useState("General");
  const [arcadeBusy, setArcadeBusy] = useState(false);
  const [arcadeMsg, setArcadeMsg] = useState<string | null>(null);
  const [sidequestQuery, setSidequestQuery] = useState("");

  const handleArcadeCall = async (
    action: "start" | "respond" | "hint" | "status" | "end",
    mode?: string
  ) => {
    setArcadeBusy(true);
    setArcadeMsg(null);
    try {
      const res = await metisApi.arcadeAction({
        action,
        mode,
        topic: arcadeTopic,
        user_input: action === "respond" ? arcadeInput : undefined,
      });
      if (action === "respond") setArcadeInput("");
      controller.setActiveGame(res.game);
      setArcadeMsg(res.message);
    } catch (err) {
      setArcadeMsg(err instanceof Error ? err.message : "Arcade request failed");
    } finally {
      setArcadeBusy(false);
    }
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-3 pr-1">
      {/* Interactive Arcade */}
      <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-3`}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Trophy className="w-4 h-4 text-amber-400" />
            <span className={`font-bold ${cls.textPrimary} ${isStage ? "text-lg" : "text-xs"}`}>
              Metis Interactive Arcade
            </span>
          </div>
          <select
            value={arcadeTopic}
            onChange={(e) => setArcadeTopic(e.target.value)}
            className={`px-2.5 py-1.5 rounded-lg border ${isStage ? "text-sm" : "text-xs"} ${cls.input}`}
          >
            {["General", "Markets", "Sports", "Gaming", "Science", "History"].map((t) => (
              <option key={t} value={t}>
                Topic: {t}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {(
            [
              { mode: "trivia_duel", label: "Trivia Duel" },
              { mode: "twenty_questions", label: "20 Questions" },
              { mode: "tactical_riddle", label: "Riddles" },
              { mode: "parlor_hint", label: "Parlor Coach" },
            ] as const
          ).map((m) => (
            <button
              key={m.mode}
              type="button"
              disabled={arcadeBusy}
              onClick={() => void handleArcadeCall("start", m.mode)}
              className={`px-3 py-2 rounded-lg border ${isStage ? "text-sm" : "text-xs"} font-semibold transition ${
                controller.activeGame?.mode === m.mode
                  ? cls.accentSoft
                  : `${cls.badge} ${cls.textSecondary} hover:brightness-125`
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        {controller.activeGame ? (
          <div className={`rounded-lg border ${cls.border} bg-slate-950/60 p-3 space-y-2.5`}>
            <div className={`flex items-center justify-between ${isStage ? "text-sm" : "text-xs"}`}>
              <span className="font-bold text-amber-300 uppercase">
                {controller.activeGame.mode.replace("_", " ")} · Round {controller.activeGame.round_num}
              </span>
              <span className="font-mono font-bold text-slate-200">
                You {controller.activeGame.score_user} – {controller.activeGame.score_metis} Metis
              </span>
            </div>
            {controller.activeGame.last_feedback && (
              <div className={`${isStage ? "text-sm" : "text-xs"} text-emerald-300`}>{controller.activeGame.last_feedback}</div>
            )}
            <div className={`${isStage ? "text-lg" : "text-sm"} font-medium ${cls.textPrimary}`}>
              {controller.activeGame.prompt_text}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (arcadeInput.trim()) void handleArcadeCall("respond");
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <input
                type="text"
                value={arcadeInput}
                onChange={(e) => setArcadeInput(e.target.value)}
                placeholder="Your answer or guess..."
                className={`flex-1 min-w-[160px] px-3 py-2 rounded-lg border ${isStage ? "text-base" : "text-xs"} select-text ${cls.input}`}
              />
              <button
                type="submit"
                disabled={arcadeBusy || !arcadeInput.trim()}
                className={`px-3.5 py-2 rounded-lg ${isStage ? "text-sm" : "text-xs"} font-bold disabled:opacity-50 ${cls.accentBtn}`}
              >
                Submit
              </button>
              <button
                type="button"
                disabled={arcadeBusy}
                onClick={() => void handleArcadeCall("hint")}
                className={`inline-flex items-center gap-1 px-2.5 py-2 rounded-lg border ${isStage ? "text-sm" : "text-xs"} ${cls.badge}`}
              >
                <HelpCircle className="w-3.5 h-3.5" /> Hint
              </button>
              <button
                type="button"
                disabled={arcadeBusy}
                onClick={() => void handleArcadeCall("end")}
                className={`px-2.5 py-2 rounded-lg border border-rose-500/40 bg-rose-500/15 text-rose-200 ${isStage ? "text-sm" : "text-xs"}`}
              >
                End
              </button>
            </form>
          </div>
        ) : (
          <div className={`${isStage ? "text-sm" : "text-xs"} text-slate-400`}>
            Pick a game above or say &ldquo;Metis, let&apos;s play Trivia Duel&rdquo;.
          </div>
        )}

        {arcadeMsg && <div className={`${isStage ? "text-sm" : "text-xs"} text-cyan-300`}>{arcadeMsg}</div>}
      </div>

      {/* Hands-Free Sidequest Co-Pilot */}
      <div className={`rounded-xl border ${cls.border} ${cls.sub} p-3.5 space-y-2.5`}>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Compass className="w-4 h-4 text-amber-400" />
            <span className={`font-bold ${cls.textPrimary} ${isStage ? "text-lg" : "text-xs"}`}>
              Sidequest Hands-Free Co-Pilot
            </span>
          </div>
          <button
            type="button"
            onClick={() => {
              if (controller.screenPeekActive) controller.stopScreenPeek();
              else void controller.startScreenPeek();
            }}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border ${isStage ? "text-sm" : "text-xs"} font-semibold ${
              controller.screenPeekActive
                ? "bg-emerald-500/20 border-emerald-500/40 text-emerald-200"
                : cls.badge
            }`}
          >
            <Monitor className="w-3.5 h-3.5" />
            {controller.screenPeekActive ? "Screen Peek ON" : "Share Game Screen"}
          </button>
        </div>
        <p className={`${isStage ? "text-sm" : "text-xs"} text-slate-400`}>
          While gaming on Monitor 1, say &ldquo;Metis, find nearest copper ore on Sidequest&rdquo; or ask right here to focus pins on Monitor 2.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const q = sidequestQuery.trim();
            if (!q) return;
            setSidequestQuery("");
            onSwitchToChat();
            void controller.sendChat(
              `In my active Sidequest game, help me with "${q}" spoiler-free and highlight matching pins on Monitor 2.`
            );
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={sidequestQuery}
            onChange={(e) => setSidequestQuery(e.target.value)}
            placeholder="Search Sidequest resource, quest, or crafting recipe..."
            className={`flex-1 px-3 py-2 rounded-lg border ${isStage ? "text-base" : "text-xs"} select-text ${cls.input}`}
          />
          <button type="submit" className={`px-3.5 py-2 rounded-lg ${isStage ? "text-sm" : "text-xs"} font-bold ${cls.accentBtn}`}>
            Ask &amp; Focus
          </button>
        </form>
      </div>
    </div>
  );
};
