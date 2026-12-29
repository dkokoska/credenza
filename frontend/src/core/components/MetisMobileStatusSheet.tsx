import React, { useEffect, useState } from "react";
import {
  Brain,
  CloudRain,
  Feather,
  Flame,
  Loader2,
  Mic,
  MicOff,
  Moon,
  Radio,
  ShieldAlert,
  Sparkles,
  Square,
  Sun,
  Volume2,
  VolumeX,
  Waves,
  X,
  Zap,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type { CalmSoundscapeMode } from "../metis/calmSoundscape";
import type { MetisAmbientMood } from "../metis/types";

const ON_DUTY_STORAGE_KEY = "credenza_metis_on_duty_v1";
const VOICE_VOLUME_STORAGE_KEY = "credenza_metis_voice_volume_v1";

interface Props {
  open: boolean;
  onClose: () => void;
  onNavigateHash: (hash: string) => void;
}

const MOOD_GRID: Array<{
  id: MetisAmbientMood;
  label: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
  activeCls: string;
}> = [
  {
    id: "lively",
    label: "Lively",
    desc: "YT & movers",
    icon: Zap,
    activeCls: "bg-cyan-500/20 border-cyan-400/60 text-cyan-200",
  },
  {
    id: "calm",
    label: "Calm",
    desc: "Quotes & memory",
    icon: Feather,
    activeCls: "bg-amber-500/20 border-amber-400/60 text-amber-200",
  },
  {
    id: "war_room",
    label: "War Room",
    desc: "Critical only",
    icon: ShieldAlert,
    activeCls: "bg-rose-500/20 border-rose-400/60 text-rose-200",
  },
  {
    id: "socratic",
    label: "Socratic",
    desc: "Thesis probes",
    icon: Brain,
    activeCls: "bg-violet-500/20 border-violet-400/60 text-violet-200",
  },
  {
    id: "radio_dj",
    label: "Radio DJ",
    desc: "Spotify FM",
    icon: Radio,
    activeCls: "bg-emerald-500/20 border-emerald-400/60 text-emerald-200",
  },
  {
    id: "silent",
    label: "Silent",
    desc: "No voice drops",
    icon: VolumeX,
    activeCls: "bg-slate-600/35 border-slate-400/60 text-slate-100",
  },
];

const SOUNDSCAPES: Array<{
  id: CalmSoundscapeMode;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "off", label: "Off", icon: VolumeX },
  { id: "rain", label: "Rain", icon: CloudRain },
  { id: "hearth", label: "Hearth", icon: Flame },
  { id: "hum", label: "Hum", icon: Waves },
];

function fmtHourEt(h: number): string {
  const hr = ((Number(h) || 0) % 24 + 24) % 24;
  if (hr === 0) return "12 AM";
  if (hr === 12) return "12 PM";
  return hr > 12 ? `${hr - 12} PM` : `${hr} AM`;
}

function fmtWakeTime(iso: string): string {
  if (!iso) return "7 AM ET";
  try {
    return new Date(iso).toLocaleTimeString("en-US", {
      timeZone: "America/New_York",
      hour: "numeric",
      minute: "2-digit",
    }) + " ET";
  } catch {
    return "7 AM ET";
  }
}

export const MetisMobileStatusSheet: React.FC<Props> = ({ open, onClose, onNavigateHash }) => {
  const [mood, setMood] = useState<MetisAmbientMood>("calm");
  const [manualSleeping, setManualSleeping] = useState(false);
  const [sleepUntil, setSleepUntil] = useState("");
  const [inQuietHours, setInQuietHours] = useState(false);
  const [qhStart, setQhStart] = useState(3);
  const [qhEnd, setQhEnd] = useState(7);
  const [soundscape, setSoundscape] = useState<CalmSoundscapeMode>("off");
  const [onDuty, setOnDuty] = useState<boolean>(() => {
    try {
      return localStorage.getItem(ON_DUTY_STORAGE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [volume, setVolume] = useState<number>(() => {
    try {
      const raw = localStorage.getItem(VOICE_VOLUME_STORAGE_KEY);
      const n = raw != null ? parseFloat(raw) : 1.0;
      return Number.isFinite(n) ? Math.max(0, Math.min(1, n)) : 1.0;
    } catch {
      return 1.0;
    }
  });
  const [busy, setBusy] = useState(false);

  const loadState = async () => {
    try {
      const st = await metisApi.getState(0);
      const nextMood = (st.ambient_mood || st.config?.ambient_mood || "calm") as MetisAmbientMood;
      setMood(nextMood);
      setManualSleeping(Boolean(st.manual_sleeping));
      setSleepUntil(String(st.sleep_until || st.config?.sleep_until || ""));
      setInQuietHours(Boolean(st.in_quiet_hours));
      if (typeof st.config?.quiet_hours_start === "number") setQhStart(st.config.quiet_hours_start);
      if (typeof st.config?.quiet_hours_end === "number") setQhEnd(st.config.quiet_hours_end);
    } catch {
      // ignore offline transient error
    }
  };

  useEffect(() => {
    if (!open) return;
    void loadState();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const broadcast = (msg: Record<string, unknown>) => {
    try {
      if (typeof BroadcastChannel !== "undefined") {
        const ch = new BroadcastChannel("credenza-companion");
        ch.postMessage(msg);
        ch.close();
      }
    } catch {
      // ignore
    }
  };

  const handleToggleSleep = async () => {
    setBusy(true);
    try {
      const nextSleeping = !manualSleeping;
      const res = await metisApi.setSleep(nextSleeping, qhEnd || 7);
      setManualSleeping(Boolean(res.sleeping));
      setSleepUntil(String(res.sleep_until || ""));
      setMood(res.ambient_mood);
      setInQuietHours(Boolean(res.in_quiet_hours));
      if (res.sleeping) {
        setSoundscape("off");
        window.dispatchEvent(new CustomEvent("metis:set-soundscape", { detail: { mode: "off" } }));
      }
      window.dispatchEvent(new CustomEvent("metis:status-refresh"));
      broadcast({ type: "metis_status_refresh", mood: res.ambient_mood, sleeping: res.sleeping });
    } finally {
      setBusy(false);
    }
  };

  const handleSelectMood = async (next: MetisAmbientMood) => {
    setBusy(true);
    try {
      await metisApi.selectMood(next);
      setMood(next);
      if (manualSleeping && next !== "silent") {
        await metisApi.setSleep(false, qhEnd || 7);
        setManualSleeping(false);
        setSleepUntil("");
      }
      window.dispatchEvent(new CustomEvent("metis:status-refresh"));
      broadcast({ type: "metis_status_refresh", mood: next });
    } finally {
      setBusy(false);
    }
  };

  const handleSoundscape = (mode: CalmSoundscapeMode) => {
    setSoundscape(mode);
    window.dispatchEvent(new CustomEvent("metis:set-soundscape", { detail: { mode } }));
  };

  const handleToggleOnDuty = () => {
    const next = !onDuty;
    setOnDuty(next);
    try {
      localStorage.setItem(ON_DUTY_STORAGE_KEY, next ? "1" : "0");
    } catch {
      // ignore
    }
    broadcast({ type: "metis_on_duty", active: next });
    window.dispatchEvent(new CustomEvent("metis:on-duty-sync", { detail: { active: next } }));
  };

  const handleStopAll = () => {
    window.dispatchEvent(new CustomEvent("metis:stop-all"));
    broadcast({ type: "metis_stop_all", surface: "sheet" });
  };

  const handleVolumeChange = (nextVol: number) => {
    const clamped = Math.max(0, Math.min(1, nextVol));
    setVolume(clamped);
    try {
      localStorage.setItem(VOICE_VOLUME_STORAGE_KEY, String(clamped));
    } catch {
      // ignore
    }
    window.dispatchEvent(new CustomEvent("metis:voice-volume", { detail: { volume: clamped } }));
    broadcast({ type: "metis_voice_volume", volume: clamped });
  };

  if (!open) return null;

  const statusBadge = manualSleeping
    ? `Sleeping · wakes ${fmtWakeTime(sleepUntil)}`
    : inQuietHours
    ? `Quiet Hours (${fmtHourEt(qhStart)}–${fmtHourEt(qhEnd)} ET)`
    : `${MOOD_GRID.find((m) => m.id === mood)?.label || mood}`;

  return (
    <div className="fixed inset-0 z-[70] flex items-end sm:items-center justify-center">
      <div className="fixed inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Metis Status Controls"
        className="relative z-10 w-full sm:max-w-md max-h-[88dvh] overflow-y-auto overscroll-contain rounded-t-2xl sm:rounded-2xl border border-slate-700/90 bg-[#09101d] shadow-2xl p-4 pb-[max(1.25rem,env(safe-area-inset-bottom))] space-y-4"
      >
        {/* Drag handle (mobile) */}
        <div className="sm:hidden w-10 h-1 rounded-full bg-slate-700 mx-auto -mt-1 mb-1" />

        {/* Header */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-violet-600/80 to-amber-500/80 flex items-center justify-center shrink-0">
              {manualSleeping || inQuietHours ? (
                <Moon className="w-4 h-4 text-slate-950" />
              ) : (
                <Sparkles className="w-4 h-4 text-slate-950" />
              )}
            </div>
            <div className="min-w-0">
              <div className="text-sm font-bold text-slate-100 leading-tight">Metis Status</div>
              <div className="text-[11px] text-amber-300/90 truncate">{statusBadge}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Metis status"
            className="min-h-[40px] min-w-[40px] flex items-center justify-center rounded-xl border border-slate-800 bg-slate-900 text-slate-300 hover:text-white touch-manipulation"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 1-Tap Sleep / Wake Banner */}
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleToggleSleep()}
          className={`w-full min-h-[48px] px-4 rounded-xl border font-bold text-sm flex items-center justify-center gap-2 transition touch-manipulation disabled:opacity-60 ${
            manualSleeping
              ? "border-amber-400/60 bg-amber-500/20 text-amber-100 hover:bg-amber-500/30"
              : "border-indigo-400/50 bg-indigo-500/15 text-indigo-100 hover:bg-indigo-500/25"
          }`}
        >
          {busy ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : manualSleeping ? (
            <Sun className="w-4 h-4 text-amber-300" />
          ) : (
            <Moon className="w-4 h-4 text-indigo-300" />
          )}
          <span>
            {manualSleeping
              ? `Wake Metis Up (wakes ${fmtWakeTime(sleepUntil)})`
              : `Sleep Until ${fmtHourEt(qhEnd)} ET (Silent)`}
          </span>
        </button>

        {/* 6-Mood Tap Grid */}
        <div className="space-y-1.5">
          <div className="text-[10.5px] font-bold uppercase tracking-wider text-slate-400 px-0.5">
            Ambient Mood
          </div>
          <div className="grid grid-cols-2 gap-2">
            {MOOD_GRID.map((item) => {
              const Icon = item.icon;
              const active = mood === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSelectMood(item.id)}
                  className={`min-h-[48px] px-3 py-2 rounded-xl border flex items-center gap-2.5 text-left transition touch-manipulation ${
                    active
                      ? item.activeCls
                      : "border-slate-800 bg-slate-900/70 text-slate-300 hover:bg-slate-800/80"
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <div className="min-w-0">
                    <div className="text-xs font-bold leading-tight">{item.label}</div>
                    <div className="text-[10px] opacity-75 truncate">{item.desc}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Calm Soundscape Strip */}
        {mood === "calm" && (
          <div className="space-y-1.5">
            <div className="text-[10.5px] font-bold uppercase tracking-wider text-amber-300/80 px-0.5">
              Calm Soundscape
            </div>
            <div className="grid grid-cols-4 gap-1.5">
              {SOUNDSCAPES.map((s) => {
                const Icon = s.icon;
                const active = soundscape === s.id;
                return (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => handleSoundscape(s.id)}
                    className={`min-h-[42px] rounded-xl border text-[11px] font-semibold flex flex-col items-center justify-center gap-0.5 transition touch-manipulation ${
                      active
                        ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                        : "border-slate-800 bg-slate-900/70 text-slate-400 hover:text-slate-100"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{s.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Quick Voice & Presence Controls */}
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={handleToggleOnDuty}
              className={`min-h-[44px] rounded-xl border px-3 text-xs font-bold flex items-center justify-center gap-1.5 transition touch-manipulation ${
                onDuty
                  ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-200"
                  : "border-slate-700 bg-slate-900 text-slate-300"
              }`}
            >
              {onDuty ? <Mic className="w-4 h-4" /> : <MicOff className="w-4 h-4" />}
              <span>{onDuty ? "On Duty: ON" : "On Duty: OFF"}</span>
            </button>
            <button
              type="button"
              onClick={handleStopAll}
              className="min-h-[44px] rounded-xl border border-rose-500/45 bg-rose-500/15 hover:bg-rose-500/25 text-rose-200 px-3 text-xs font-bold flex items-center justify-center gap-1.5 transition touch-manipulation"
            >
              <Square className="w-3.5 h-3.5 fill-current" />
              <span>Stop Speaking</span>
            </button>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => handleVolumeChange(volume > 0 ? 0 : 1)}
              className="p-1.5 rounded-lg text-slate-300 hover:text-amber-200"
              aria-label={volume > 0 ? "Mute voice" : "Unmute voice"}
            >
              {volume === 0 ? <VolumeX className="w-4 h-4 text-rose-300" /> : <Volume2 className="w-4 h-4 text-amber-300" />}
            </button>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={volume}
              onChange={(e) => handleVolumeChange(parseFloat(e.target.value))}
              aria-label="Metis voice volume"
              className="flex-1 accent-amber-400 h-2 cursor-pointer"
            />
            <span className="font-mono text-xs text-slate-300 tabular-nums w-9 text-right">
              {Math.round(volume * 100)}%
            </span>
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-800/80 text-[11px] text-slate-400">
          <span>
            Quiet Hours: <strong className="text-slate-200">{fmtHourEt(qhStart)}–{fmtHourEt(qhEnd)} ET</strong>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                onClose();
                onNavigateHash("#/system");
                window.setTimeout(() => {
                  window.dispatchEvent(new CustomEvent("credenza:open-system-tab", { detail: "metis" }));
                }, 40);
              }}
              className="px-2.5 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-slate-200 font-semibold touch-manipulation"
            >
              Edit Hours
            </button>
            <button
              type="button"
              onClick={() => {
                onClose();
                onNavigateHash("#/metis");
              }}
              className="px-2.5 py-1.5 rounded-lg border border-amber-400/50 bg-amber-500/20 text-amber-200 font-semibold touch-manipulation"
            >
              Studio
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
