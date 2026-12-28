import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import {
  ExternalLink,
  Loader2,
  Mic,
  MicOff,
  Square,
  Sun,
} from "lucide-react";
import { MetisMoodBar } from "../components/MetisMoodBar";
import { MetisAstrolabeOrb, MetisPortraitStage, type MetisMood } from "../components/MetisPresence";
import { metisApi } from "../metis/api";
import { useMetisController } from "../metis/useMetisController";
import { useMetisMoodEngine } from "../metis/useMetisMoodEngine";

const Metis3DStage = React.lazy(() =>
  import("../components/Metis3DStage").then((m) => ({ default: m.Metis3DStage }))
);

interface Props {
  onNavigateHash: (hash: string) => void;
}

export const MetisTotemPage: React.FC<Props> = ({ onNavigateHash }) => {
  const [now, setNow] = useState(() => new Date());
  const [use24h, setUse24h] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem("credenza_desk_clock_24h") === "1";
    } catch {
      return false;
    }
  });
  const [avatarMode, setAvatarMode] = useState<"3d" | "portrait" | "orb" | "hybrid">("3d");
  const [vrmVersion, setVrmVersion] = useState(0);
  const [noonerBusy, setNoonerBusy] = useState(false);

  const activeContext = useMemo(
    () => ({ active_app: "metis", view_mode: "totem" }),
    []
  );

  const controller = useMetisController({
    surface: "main",
    activeContext,
    onNavigateMain: onNavigateHash,
  });

  const moodEngine = useMetisMoodEngine({
    surface: "totem",
    controller,
    isBusy:
      controller.ttsSpeaking ||
      controller.liveStatus !== "idle" ||
      controller.chatLoading,
  });

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    let active = true;
    const syncConfig = () => {
      void metisApi
        .getConfig()
        .then((cfg) => {
          if (!active) return;
          const m = cfg?.avatar_mode;
          if (m === "3d" || m === "portrait" || m === "orb" || m === "hybrid") {
            setAvatarMode(m);
          } else {
            setAvatarMode("3d");
          }
        })
        .catch(() => undefined);
    };
    syncConfig();
    const onConfigUpdated = () => syncConfig();
    const onVrmUpdated = () => setVrmVersion((v) => v + 1);
    window.addEventListener("metis-config-updated", onConfigUpdated);
    window.addEventListener("metis-vrm-updated", onVrmUpdated);
    return () => {
      active = false;
      window.removeEventListener("metis-config-updated", onConfigUpdated);
      window.removeEventListener("metis-vrm-updated", onVrmUpdated);
    };
  }, []);

  const toggle24h = useCallback(() => {
    setUse24h((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("credenza_desk_clock_24h", next ? "1" : "0");
      } catch {
        // ignore
      }
      return next;
    });
  }, []);

  const metisIsSpeaking =
    controller.liveStatus === "speaking" ||
    (controller.ttsSpeaking && controller.activeAudioSpeaker !== "opponent");

  const currentMood: MetisMood = metisIsSpeaking
    ? "speaking"
    : controller.liveStatus === "listening" ||
      controller.wakeListening ||
      controller.tabListenActive
    ? "listening"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "thinking"
    : controller.inQuietHours
    ? "sleeping"
    : "idle";

  const statusLabel = metisIsSpeaking
    ? "Speaking"
    : controller.liveStatus === "listening"
    ? "Live Mic"
    : controller.chatLoading || Boolean(controller.streamStatus)
    ? "Thinking…"
    : controller.inQuietHours
    ? "Quiet"
    : "Standby";

  const timeStr = useMemo(() => {
    try {
      return now.toLocaleTimeString(undefined, {
        hour: "numeric",
        minute: "2-digit",
        hour12: !use24h,
      });
    } catch {
      return now.toTimeString().slice(0, 5);
    }
  }, [now, use24h]);

  const dateStr = useMemo(() => {
    try {
      return now.toLocaleDateString(undefined, {
        weekday: "short",
        month: "short",
        day: "numeric",
      });
    } catch {
      return "";
    }
  }, [now]);

  const handlePlayNooner = useCallback(async () => {
    if (noonerBusy) return;
    setNoonerBusy(true);
    try {
      const latest = await metisApi.getNoonerLatest();
      const ed = latest?.edition;
      if (ed && ed.has_audio) {
        const url = metisApi.getNoonerAudioUrl(ed.edition_date, "full");
        await controller.playAudioUrl(url, {
          messageId: `nooner-${ed.edition_date}`,
          speaker: "metis",
        });
        void metisApi.markNoonerPlayed(ed.edition_date).catch(() => undefined);
      } else {
        onNavigateHash("#/metis?tab=nooner");
      }
    } catch {
      onNavigateHash("#/metis?tab=nooner");
    } finally {
      setNoonerBusy(false);
    }
  }, [controller, noonerBusy, onNavigateHash]);

  const handleToggleTalk = useCallback(() => {
    if (controller.liveStatus !== "idle") {
      controller.stopLiveVoice(true);
    } else {
      void controller.startLiveVoice();
    }
  }, [controller]);

  const use3dAvatar = avatarMode === "3d" || avatarMode === "hybrid";

  return (
    <div className="h-screen w-screen overflow-hidden relative bg-[#060a14] flex flex-col select-none">
      {/* Full-bleed Observatory stage */}
      <div className="relative flex-1 min-h-0 w-full overflow-hidden">
        {avatarMode === "orb" ? (
          <div className="h-full w-full flex items-center justify-center">
            <MetisAstrolabeOrb
              mood={currentMood}
              size={220}
              getAudioEnergy={controller.getAudioEnergy}
            />
          </div>
        ) : use3dAvatar ? (
          <Suspense
            fallback={
              <MetisPortraitStage
                mood={currentMood}
                ambientMood={moodEngine.mood}
                backdropMode
                getAudioEnergy={controller.getAudioEnergy}
                className="h-full w-full"
              />
            }
          >
            <Metis3DStage
              mood={currentMood}
              ambientMood={moodEngine.mood}
              backdropMode
              vrmVersion={vrmVersion}
              getAudioEnergy={controller.getAudioEnergy}
              activeTtsEngine={controller.lastTtsEngine}
              className="h-full w-full"
            />
          </Suspense>
        ) : (
          <MetisPortraitStage
            mood={currentMood}
            ambientMood={moodEngine.mood}
            backdropMode
            getAudioEnergy={controller.getAudioEnergy}
            className="h-full w-full"
          />
        )}

        {/* Top floating clock + status + open Studio link */}
        <div className="pointer-events-none absolute top-0 left-0 right-0 p-3 flex items-start justify-between gap-2 bg-gradient-to-b from-[#060a14]/85 via-[#060a14]/35 to-transparent">
          <button
            type="button"
            onClick={toggle24h}
            title="Click to toggle 12h / 24h"
            className="pointer-events-auto text-left group"
          >
            <div className="text-3xl font-black tracking-tight tabular-nums text-slate-50 drop-shadow-[0_2px_10px_rgba(6,10,20,0.9)] group-hover:text-amber-100 transition">
              {timeStr}
            </div>
            {dateStr && (
              <div className="text-[11px] font-semibold tracking-wide text-amber-200/80 uppercase">
                {dateStr}
              </div>
            )}
          </button>

          <div className="pointer-events-auto flex items-center gap-1.5">
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold whitespace-nowrap backdrop-blur-sm ${
                currentMood === "speaking"
                  ? "bg-amber-500/20 border-amber-400/50 text-amber-200 animate-pulse"
                  : currentMood === "listening"
                  ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                  : currentMood === "thinking"
                  ? "bg-violet-500/20 border-violet-400/50 text-violet-200"
                  : "bg-slate-950/60 border-slate-700/80 text-slate-300"
              }`}
            >
              {statusLabel}
            </span>
            <button
              type="button"
              onClick={() => onNavigateHash("#/metis")}
              title="Open full Metis Studio"
              className="inline-flex items-center justify-center rounded-full border border-slate-700/80 bg-slate-950/65 p-1.5 text-slate-300 hover:text-amber-200 hover:border-amber-400/50 backdrop-blur-sm transition"
            >
              <ExternalLink className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Bottom floating quick-action pills */}
        <div className="pointer-events-none absolute bottom-2 left-0 right-0 px-3 flex items-center justify-center gap-2">
          <button
            type="button"
            disabled={noonerBusy}
            onClick={() => void handlePlayNooner()}
            className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-amber-400/45 bg-[#09101d]/85 hover:bg-amber-500/20 px-3 py-1.5 text-[11px] font-bold text-amber-200 backdrop-blur-md shadow-lg disabled:opacity-50 transition"
          >
            {noonerBusy ? (
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sun className="w-3.5 h-3.5 text-amber-300" />
            )}
            Play Nooner
          </button>

          <button
            type="button"
            onClick={handleToggleTalk}
            className={`pointer-events-auto inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-bold backdrop-blur-md shadow-lg transition ${
              controller.liveStatus !== "idle"
                ? "border-cyan-400/65 bg-cyan-500/25 text-cyan-100"
                : "border-cyan-500/40 bg-[#09101d]/85 hover:bg-cyan-500/20 text-cyan-200"
            }`}
          >
            {controller.liveStatus !== "idle" ? (
              <>
                <MicOff className="w-3.5 h-3.5" />
                End Talk
              </>
            ) : (
              <>
                <Mic className="w-3.5 h-3.5 text-cyan-300" />
                Talk
              </>
            )}
          </button>

          {controller.ttsSpeaking && (
            <button
              type="button"
              onClick={controller.stopTts}
              title="Stop Voice"
              className="pointer-events-auto inline-flex items-center gap-1 rounded-full border border-rose-400/50 bg-[#09101d]/85 hover:bg-rose-500/20 px-2.5 py-1.5 text-[11px] font-bold text-rose-200 backdrop-blur-md shadow-lg transition"
            >
              <Square className="w-3 h-3 fill-current" />
              Stop
            </button>
          )}
        </div>
      </div>

      {/* Compact Mood Dial, Inner Monologue & Calm Soundscape */}
      <MetisMoodBar
        engine={moodEngine}
        compact
        onNavigateHash={onNavigateHash}
      />
    </div>
  );
};
