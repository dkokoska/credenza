import React from "react";
import {
  Bell,
  BellOff,
  Clock,
  Droplets,
  MapPin,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Timer as TimerIcon,
  Wind,
} from "lucide-react";
import type { DeskWeatherResponse } from "../types";
import type { DeskTheme } from "./deskThemes";
import { WeatherIcon, formatTimerMs } from "./deskUtils";

interface DeskClockWeatherCardProps {
  theme: DeskTheme;
  marketSession: { label: string; detail: string; toneClass: string };
  use24h: boolean;
  onToggle24h: () => void;
  timeFormatted: string;
  dateFormatted: string;
  remainingMs: number;
  timerRunning: boolean;
  timerDone: boolean;
  timerMuted: boolean;
  timerLabel: string;
  customMinInput: string;
  timerPct: number;
  onToggleMute: () => void;
  onTimerMinutesInputChange: (raw: string) => void;
  onBlurTimerInput: () => void;
  onApplyMinutes: (minutesRaw: number, autoStart?: boolean) => void;
  onToggleTimerRun: () => void;
  onResetTimer: () => void;
  weather: DeskWeatherResponse | null;
  weatherLoading: boolean;
  weatherError: string | null;
  onRefreshWeather: () => void;
}

export const DeskClockWeatherCard: React.FC<DeskClockWeatherCardProps> = ({
  theme,
  marketSession,
  use24h,
  onToggle24h,
  timeFormatted,
  dateFormatted,
  remainingMs,
  timerRunning,
  timerDone,
  timerMuted,
  timerLabel,
  customMinInput,
  timerPct,
  onToggleMute,
  onTimerMinutesInputChange,
  onBlurTimerInput,
  onApplyMinutes,
  onToggleTimerRun,
  onResetTimer,
  weather,
  weatherLoading,
  weatherError,
  onRefreshWeather,
}) => {
  return (
    <section
      className={`lg:col-span-3 ${theme.cardBg} border ${
        timerDone
          ? "border-amber-400 shadow-[0_0_24px_rgba(251,191,36,0.2)]"
          : theme.borderCls
      } rounded-2xl p-3.5 flex flex-col justify-between gap-2 min-h-0 overflow-y-auto`}
    >
      {/* TOP: CLOCK & MARKET SESSION */}
      <div className="space-y-1">
        <div className="flex items-center justify-between gap-1.5">
          <div className={`inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider ${theme.accentText}`}>
            <Clock className="w-4 h-4" /> Time
          </div>
          <div className="flex items-center gap-1">
            <span className={`px-2 py-0.5 rounded-full border text-xs font-bold ${marketSession.toneClass}`}>
              {marketSession.label}
              {marketSession.detail ? ` · ${marketSession.detail}` : ""}
            </span>
            <button
              type="button"
              onClick={onToggle24h}
              className={`px-1.5 py-0.5 rounded border text-xs font-bold ${theme.badgeCls}`}
              title="Toggle 12h / 24h clock"
            >
              {use24h ? "24H" : "12H"}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-baseline justify-between gap-2 pt-0.5">
          <div className={`text-4xl 2xl:text-5xl font-black tracking-tight tabular-nums leading-none ${theme.textPrimary}`}>
            {timeFormatted}
          </div>
          <div className={`text-sm 2xl:text-base font-medium ${theme.textMuted}`}>{dateFormatted}</div>
        </div>
      </div>

      {/* MIDDLE: COMPACT EDITABLE QUICK TIMER (0-999m) */}
      <div className={`pt-2 border-t ${theme.dividerCls} space-y-1.5`}>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <div className="inline-flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider shrink-0 text-amber-300">
              <TimerIcon className="w-4 h-4" /> Timer
            </div>
            {timerLabel && (
              <span className={`px-2 py-0.5 rounded-md border text-xs font-semibold truncate max-w-[140px] ${theme.badgeCls}`}>
                {timerLabel}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1.5">
            {timerDone && (
              <span className="px-2 py-0.5 rounded border text-xs font-bold animate-pulse bg-amber-500/20 border-amber-400/50 text-amber-200">
                Time&apos;s Up!
              </span>
            )}
            <button
              type="button"
              onClick={onToggleMute}
              className={`p-1 rounded border ${
                timerMuted ? `${theme.badgeCls} ${theme.textMuted}` : `${theme.badgeCls} text-amber-400`
              }`}
              title={timerMuted ? "Unmute completion chime" : "Mute completion chime"}
            >
              {timerMuted ? <BellOff className="w-4 h-4" /> : <Bell className="w-4 h-4" />}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div
            className={`text-3xl 2xl:text-4xl font-black tracking-tight tabular-nums leading-none ${
              timerDone
                ? "text-amber-300 animate-pulse"
                : timerRunning
                ? theme.posText
                : theme.textPrimary
            }`}
          >
            {formatTimerMs(remainingMs)}
          </div>

          <div className="flex items-center gap-1.5">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const parsed = Number(customMinInput);
                if (Number.isFinite(parsed)) onApplyMinutes(parsed, true);
              }}
              className="inline-flex items-center gap-1"
              title="Edit minutes (0–999) and press Enter to start"
            >
              <input
                type="number"
                min={0}
                max={999}
                value={customMinInput}
                onChange={(e) => onTimerMinutesInputChange(e.target.value)}
                onBlur={onBlurTimerInput}
                className={`w-16 px-1.5 py-1 rounded-lg border text-base font-bold text-center tabular-nums focus:outline-none select-text ${theme.inputBg}`}
              />
              <span className={`text-sm font-bold ${theme.textMuted}`}>m</span>
            </form>

            <button
              type="button"
              onClick={onToggleTimerRun}
              className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-sm font-bold shadow transition ${
                timerRunning
                  ? "bg-amber-500 hover:bg-amber-400 text-slate-950"
                  : "bg-emerald-500 hover:bg-emerald-400 text-slate-950"
              }`}
            >
              {timerRunning ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              {timerRunning ? "Pause" : "Start"}
            </button>
            <button
              type="button"
              onClick={onResetTimer}
              title="Reset timer"
              className={`p-1.5 rounded-lg border ${theme.badgeCls}`}
            >
              <RotateCcw className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="h-2 rounded-full overflow-hidden bg-slate-950">
          <div
            className={`h-full transition-all ${
              timerDone ? "bg-amber-400" : timerRunning ? "bg-emerald-400" : "bg-cyan-400"
            }`}
            style={{ width: `${timerPct}%` }}
          />
        </div>
      </div>

      {/* BOTTOM: CURRENT-LOCATION WEATHER */}
      <div className={`pt-2 border-t ${theme.dividerCls} space-y-2`}>
        <div className="flex items-center justify-between gap-2">
          <div className={`inline-flex items-center gap-1.5 text-lg font-bold uppercase tracking-wider min-w-0 ${theme.accentText}`}>
            <MapPin className="w-5 h-5 shrink-0" />
            <span className="truncate">{weather?.location_label || "Current Location"}</span>
          </div>
          <button
            type="button"
            onClick={onRefreshWeather}
            title="Refresh local weather"
            className={`p-1 rounded border text-xs ${theme.badgeCls}`}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${weatherLoading ? "animate-spin" : ""}`} />
          </button>
        </div>

        {weatherLoading && !weather ? (
          <div className={`py-4 text-center text-lg ${theme.textMuted}`}>Detecting location &amp; weather...</div>
        ) : weatherError && !weather ? (
          <div className="py-3 text-center space-y-1.5 text-base text-rose-400">
            <div>{weatherError}</div>
            <button
              type="button"
              onClick={onRefreshWeather}
              className={`px-3 py-1 rounded border text-sm ${theme.badgeCls}`}
            >
              Retry
            </button>
          </div>
        ) : weather ? (
          <>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-3">
                <WeatherIcon code={weather.weather_code} isDay={weather.is_day} className="w-14 h-14 shrink-0" />
                <div>
                  <div className={`text-4xl 2xl:text-5xl font-black tabular-nums leading-none ${theme.textPrimary}`}>
                    {Math.round(weather.temp_f)}°F
                  </div>
                  <div className={`text-xl font-semibold mt-1 ${theme.accentText}`}>{weather.condition}</div>
                </div>
              </div>

              <div className={`text-right text-lg space-y-1 tabular-nums ${theme.textMuted}`}>
                {typeof weather.feels_like_f === "number" && (
                  <div>
                    Feels <span className={`font-semibold ${theme.textSecondary}`}>{Math.round(weather.feels_like_f)}°</span>
                  </div>
                )}
                {typeof weather.humidity_pct === "number" && (
                  <div className="inline-flex items-center justify-end gap-1 w-full">
                    <Droplets className="w-4 h-4 text-sky-400" />
                    <span className={`font-semibold ${theme.textSecondary}`}>{weather.humidity_pct}%</span>
                  </div>
                )}
                {typeof weather.wind_mph === "number" && (
                  <div className="inline-flex items-center justify-end gap-1 w-full">
                    <Wind className="w-4 h-4" />
                    <span className={`font-semibold ${theme.textSecondary}`}>{Math.round(weather.wind_mph)} mph</span>
                  </div>
                )}
              </div>
            </div>

            <div className="grid grid-cols-4 gap-1.5 pt-1">
              {(weather.daily || []).slice(0, 4).map((d, idx) => {
                const lbl =
                  idx === 0
                    ? "Today"
                    : new Date(`${d.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short" });
                return (
                  <div
                    key={d.date}
                    className={`rounded-lg ${theme.subCardBg} border ${theme.borderCls} p-1.5 text-center space-y-0.5`}
                    title={`${d.condition}${typeof d.precip_prob === "number" ? ` · ${d.precip_prob}% precip` : ""}`}
                  >
                    <div className={`text-sm font-bold uppercase ${theme.textMuted}`}>{lbl}</div>
                    <WeatherIcon code={d.weather_code} className="w-7 h-7 mx-auto" />
                    <div className={`text-lg font-bold tabular-nums ${theme.textPrimary}`}>
                      {typeof d.temp_max_f === "number" ? `${Math.round(d.temp_max_f)}°` : "--"}
                      <span className={`${theme.textMuted} font-normal`}>
                        /{typeof d.temp_min_f === "number" ? `${Math.round(d.temp_min_f)}°` : "--"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
};
