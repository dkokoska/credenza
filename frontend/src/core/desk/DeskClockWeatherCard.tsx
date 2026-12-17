import React, { useRef, useState } from "react";
import {
  Bell,
  BellOff,
  Cloud,
  Droplets,
  Gauge,
  MapPin,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Sun,
  Sunrise,
  Timer as TimerIcon,
  Wind,
} from "lucide-react";
import type { DeskWeatherResponse } from "../types";
import type { DeskTheme } from "./deskThemes";
import { WeatherIcon, formatTimerMs } from "./deskUtils";

function fmtIsoShortTime(iso?: string | null): string {
  if (!iso) return "—";
  const m = String(iso).match(/T(\d{2}):(\d{2})/);
  if (!m) return String(iso);
  const h24 = Number(m[1]);
  const mins = m[2];
  const suffix = h24 >= 12 ? "p" : "a";
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${mins}${suffix}`;
}

function fmtIsoHourLabel(iso?: string | null): string {
  if (!iso) return "";
  const m = String(iso).match(/T(\d{2})/);
  if (!m) return "";
  const h24 = Number(m[1]);
  const suffix = h24 >= 12 ? "p" : "a";
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}${suffix}`;
}

function uvLabel(uv?: number | null): string {
  if (uv == null) return "—";
  const tag = uv >= 8 ? "V.High" : uv >= 6 ? "High" : uv >= 3 ? "Mod" : "Low";
  return `${uv.toFixed(1)} ${tag}`;
}

interface DeskClockWeatherCardProps {
  theme: DeskTheme;
  remainingMs: number;
  timerRunning: boolean;
  timerDone: boolean;
  timerMuted: boolean;
  timerLabel: string;
  timerPct?: number;
  timerDurationSec: number;
  onToggleMute: () => void;
  onScrubTimerMinutes: (minutes: number) => void;
  onToggleTimerRun: () => void;
  onResetTimer: () => void;
  weather: DeskWeatherResponse | null;
  weatherLoading: boolean;
  weatherError: string | null;
  onRefreshWeather: () => void;
}

export const DeskClockWeatherCard: React.FC<DeskClockWeatherCardProps> = ({
  theme,
  remainingMs,
  timerRunning,
  timerDone,
  timerMuted,
  timerLabel,
  timerDurationSec,
  onToggleMute,
  onScrubTimerMinutes,
  onToggleTimerRun,
  onResetTimer,
  weather,
  weatherLoading,
  weatherError,
  onRefreshWeather,
}) => {
  const [dragMin, setDragMin] = useState<number | null>(null);
  const dragMinRef = useRef<number | null>(null);
  const dragMaxRef = useRef<number | null>(null);
  const pointerActiveRef = useRef<boolean>(false);

  const currentMin = Math.max(remainingMs / 60_000, timerDurationSec / 60);
  const computedMaxMin = Math.min(999, Math.max(60, Math.ceil((currentMin + 1) / 30) * 30));
  const activeMaxMin = dragMaxRef.current ?? computedMaxMin;
  const displayMs = dragMin !== null ? dragMin * 60_000 : remainingMs;
  const sliderValueMin =
    dragMin !== null ? dragMin : Math.min(activeMaxMin, Math.max(0, Math.round(remainingMs / 60_000)));
  const barFillPct =
    activeMaxMin > 0
      ? Math.min(
          100,
          Math.max(0, ((dragMin !== null ? dragMin : remainingMs / 60_000) / activeMaxMin) * 100)
        )
      : 0;

  const commitDrag = () => {
    if (!pointerActiveRef.current) return;
    pointerActiveRef.current = false;
    const finalMin = dragMinRef.current;
    dragMinRef.current = null;
    dragMaxRef.current = null;
    setDragMin(null);
    if (finalMin !== null) {
      onScrubTimerMinutes(finalMin);
    }
  };

  const scaleTicks =
    activeMaxMin === 60
      ? [1, 15, 30, 45, 60]
      : [
          1,
          Math.round(activeMaxMin * 0.25),
          Math.round(activeMaxMin * 0.5),
          Math.round(activeMaxMin * 0.75),
          activeMaxMin,
        ];
  const hourlySlots = (weather?.hourly || []).slice(0, 6);
  const dailySlots = (weather?.daily || []).slice(0, 5);
  const hasHourlyPrecip = hourlySlots.some((h) => typeof h.precip_prob === "number" && h.precip_prob >= 10);
  const hasDailyPrecip = dailySlots.some((d) => typeof d.precip_prob === "number" && d.precip_prob >= 15);
  return (
    <section
      className={`lg:col-span-3 ${theme.cardBg} border ${
        timerDone
          ? "border-amber-400 shadow-[0_0_24px_rgba(251,191,36,0.2)]"
          : theme.borderCls
      } rounded-2xl p-3 flex flex-col gap-2 min-h-0 overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden`}
    >
      {/* TOP: COMPACT EDITABLE QUICK TIMER (0-999m) */}
      <div className="space-y-1">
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
            className={`text-3xl font-black tracking-tight tabular-nums leading-none ${
              timerDone && dragMin === null
                ? "text-amber-300 animate-pulse"
                : timerRunning
                ? theme.posText
                : theme.textPrimary
            }`}
          >
            {formatTimerMs(displayMs)}
          </div>

          <div className="flex items-center gap-1.5">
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

        <div className="space-y-0.5">
          <div
            className="relative h-4 flex items-center group cursor-ew-resize select-none"
            title="Drag or click bar to set or extend timer minutes"
          >
            <div className="w-full h-2.5 rounded-full bg-slate-950/90 border border-slate-800/80 overflow-hidden">
              <div
                className={`h-full rounded-full ${dragMin === null ? "transition-all duration-150" : "transition-none"} ${
                  timerDone && dragMin === null
                    ? "bg-amber-400"
                    : timerRunning
                    ? "bg-emerald-400"
                    : "bg-cyan-400"
                }`}
                style={{ width: `${barFillPct}%` }}
              />
            </div>
            <div
              className={`pointer-events-none absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-4 h-4 rounded-full border-2 border-slate-950 shadow-lg transition-transform ${
                dragMin !== null ? "scale-125" : "group-hover:scale-110"
              } ${
                timerDone && dragMin === null
                  ? "bg-amber-400"
                  : timerRunning
                  ? "bg-emerald-400"
                  : "bg-cyan-400"
              }`}
              style={{ left: `${barFillPct}%` }}
            />
            <input
              type="range"
              min={1}
              max={activeMaxMin}
              step={1}
              value={Math.max(1, sliderValueMin)}
              aria-label="Adjust timer minutes"
              onPointerDown={() => {
                pointerActiveRef.current = true;
                dragMaxRef.current = computedMaxMin;
                dragMinRef.current = null;
              }}
              onChange={(e) => {
                const val = Math.max(1, Math.min(999, Math.round(Number(e.target.value))));
                if (pointerActiveRef.current) {
                  dragMinRef.current = val;
                  setDragMin(val);
                } else {
                  onScrubTimerMinutes(val);
                }
              }}
              onPointerUp={commitDrag}
              onPointerCancel={commitDrag}
              onBlur={commitDrag}
              className="absolute inset-0 w-full h-full opacity-0 cursor-ew-resize"
            />
          </div>
          <div className={`flex items-center justify-between text-[11px] font-semibold tabular-nums px-0.5 ${theme.textSecondary}`}>
            {scaleTicks.map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => onScrubTimerMinutes(m)}
                title={`Set timer to ${m}m`}
                className="hover:text-cyan-300 transition"
              >
                {m}m
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* BOTTOM: CURRENT-LOCATION WEATHER (EXPANDED TO FILL HEIGHT) */}
      <div className={`pt-2 border-t ${theme.dividerCls} flex-1 flex flex-col justify-between gap-1.5`}>
        <div className="flex items-center justify-between gap-2">
          <div className={`inline-flex items-center gap-1.5 text-base 2xl:text-lg font-bold uppercase tracking-wider min-w-0 ${theme.accentText}`}>
            <MapPin className="w-4 h-4 shrink-0" />
            <span className="truncate">{weather?.location_label || "Current Location"}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {dailySlots[0] && typeof dailySlots[0].temp_max_f === "number" && (
              <span className={`text-base 2xl:text-lg font-extrabold tabular-nums ${theme.textPrimary}`}>
                H {Math.round(dailySlots[0].temp_max_f)}° <span className={theme.textMuted}>·</span> L{" "}
                {typeof dailySlots[0].temp_min_f === "number"
                  ? `${Math.round(dailySlots[0].temp_min_f)}°`
                  : "--"}
              </span>
            )}
            <button
              type="button"
              onClick={onRefreshWeather}
              title="Refresh local weather"
              className={`p-1 rounded border text-xs ${theme.badgeCls}`}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${weatherLoading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        {weatherLoading && !weather ? (
          <div className={`py-4 text-center text-base ${theme.textMuted}`}>Detecting location &amp; weather...</div>
        ) : weatherError && !weather ? (
          <div className="py-3 text-center space-y-1.5 text-sm text-rose-400">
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
              <div className="flex items-center gap-3 min-w-0">
                <WeatherIcon code={weather.weather_code} isDay={weather.is_day} className="w-14 h-14 shrink-0" />
                <div className="min-w-0">
                  <div className={`text-4xl 2xl:text-5xl font-black tabular-nums leading-none ${theme.textPrimary}`}>
                    {Math.round(weather.temp_f)}°F
                  </div>
                  <div className={`text-lg 2xl:text-xl font-semibold mt-0.5 truncate ${theme.accentText}`}>{weather.condition}</div>
                </div>
              </div>

              <div className={`text-right text-base leading-snug space-y-0.5 tabular-nums shrink-0 ${theme.textSecondary}`}>
                {typeof weather.feels_like_f === "number" && (
                  <div>
                    Feels <span className={`font-bold ${theme.textPrimary}`}>{Math.round(weather.feels_like_f)}°</span>
                  </div>
                )}
                {typeof weather.humidity_pct === "number" && (
                  <div className="inline-flex items-center justify-end gap-1 w-full">
                    <Droplets className="w-4 h-4 text-sky-400" />
                    <span className={`font-bold ${theme.textPrimary}`}>{weather.humidity_pct}% RH</span>
                  </div>
                )}
                {typeof weather.wind_mph === "number" && (
                  <div className="inline-flex items-center justify-end gap-1 w-full">
                    <Wind className="w-4 h-4" />
                    <span className={`font-bold ${theme.textPrimary}`}>
                      {Math.round(weather.wind_mph)} mph{weather.wind_dir ? ` ${weather.wind_dir}` : ""}
                      {typeof weather.wind_gusts_mph === "number" &&
                      weather.wind_gusts_mph > weather.wind_mph + 2
                        ? ` (G${Math.round(weather.wind_gusts_mph)})`
                        : ""}
                    </span>
                  </div>
                )}
              </div>
            </div>

            {/* 2x3 Borderless Telemetry Ledger */}
            <div className={`grid grid-cols-2 gap-x-5 gap-y-1 pt-1.5 border-t ${theme.dividerCls} tabular-nums`}>
              <div className="flex items-center justify-between gap-2">
                <span className={`text-sm font-semibold ${theme.textSecondary}`}>Rain</span>
                <span className={`text-base font-bold ${theme.textPrimary}`}>
                  {typeof dailySlots[0]?.precip_prob === "number" ? `${dailySlots[0].precip_prob}%` : "0%"}
                  {typeof weather.precip_in === "number" && weather.precip_in > 0 ? ` · ${weather.precip_in}"` : ""}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className={`text-sm font-semibold ${theme.textSecondary}`}>Dew Pt</span>
                <span className={`text-base font-bold ${theme.textPrimary}`}>
                  {typeof weather.dew_point_f === "number" ? `${Math.round(weather.dew_point_f)}°F` : "—"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className={`text-sm font-semibold inline-flex items-center gap-1.5 ${theme.textSecondary}`}>
                  <Sun className="w-4 h-4 text-amber-400" /> UV
                </span>
                <span className={`text-base font-bold ${theme.textPrimary}`}>{uvLabel(weather.uv_index)}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className={`text-sm font-semibold inline-flex items-center gap-1.5 ${theme.textSecondary}`}>
                  <Gauge className="w-4 h-4 text-cyan-400" /> Press
                </span>
                <span className={`text-base font-bold ${theme.textPrimary}`}>
                  {typeof weather.pressure_inhg === "number" ? `${weather.pressure_inhg.toFixed(2)}"` : "—"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className={`text-sm font-semibold inline-flex items-center gap-1.5 ${theme.textSecondary}`}>
                  <Cloud className="w-4 h-4 text-slate-300" /> Clouds
                </span>
                <span className={`text-base font-bold ${theme.textPrimary}`}>
                  {typeof weather.cloud_cover_pct === "number" ? `${weather.cloud_cover_pct}%` : "—"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-1.5">
                <span className={`text-sm font-semibold inline-flex items-center gap-1.5 shrink-0 ${theme.textSecondary}`}>
                  <Sunrise className="w-4 h-4 text-amber-300" /> Sun
                </span>
                <span className={`text-sm font-bold whitespace-nowrap ${theme.textPrimary}`}>
                  {weather.sunrise && weather.sunset
                    ? `${fmtIsoShortTime(weather.sunrise)}–${fmtIsoShortTime(weather.sunset)}`
                    : "—"}
                </span>
              </div>
            </div>

            {/* Next 12H Strip */}
            {hourlySlots.length > 0 && (
              <div className={`grid grid-cols-6 gap-1 pt-1.5 border-t ${theme.dividerCls} tabular-nums`}>
                {hourlySlots.map((h) => (
                  <div
                    key={h.time}
                    className="py-0.5 text-center space-y-0.5"
                    title={`${fmtIsoShortTime(h.time)} · ${h.condition}${typeof h.precip_prob === "number" ? ` · ${h.precip_prob}% precip` : ""}`}
                  >
                    <div className={`text-xs 2xl:text-sm font-bold ${theme.textSecondary}`}>{fmtIsoHourLabel(h.time)}</div>
                    <WeatherIcon code={h.weather_code} isDay={weather.is_day} className="w-6 h-6 mx-auto" />
                    <div className={`text-base font-bold leading-tight ${theme.textPrimary}`}>
                      {typeof h.temp_f === "number" ? `${Math.round(h.temp_f)}°` : "--"}
                    </div>
                    {hasHourlyPrecip && (
                      <div className="text-xs text-sky-400 font-semibold h-3.5 leading-none">
                        {typeof h.precip_prob === "number" && h.precip_prob >= 10 ? `${h.precip_prob}%` : ""}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* 5-Day Forecast Strip */}
            <div
              className={`grid gap-1 pt-1.5 border-t ${theme.dividerCls} ${
                dailySlots.length === 5 ? "grid-cols-5" : "grid-cols-4"
              }`}
            >
              {dailySlots.map((d, idx) => {
                const lbl =
                  idx === 0
                    ? "Today"
                    : new Date(`${d.date}T12:00:00`).toLocaleDateString("en-US", { weekday: "short" });
                return (
                  <div
                    key={d.date}
                    className="py-0.5 text-center space-y-0.5"
                    title={`${d.condition}${typeof d.precip_prob === "number" ? ` · ${d.precip_prob}% precip` : ""}${typeof d.wind_max_mph === "number" ? ` · Wind ${Math.round(d.wind_max_mph)} mph` : ""}`}
                  >
                    <div
                      className={`text-xs 2xl:text-sm font-bold uppercase ${
                        idx === 0 ? theme.accentText : theme.textSecondary
                      }`}
                    >
                      {lbl}
                    </div>
                    <WeatherIcon code={d.weather_code} className="w-7 h-7 mx-auto" />
                    <div className={`text-base font-bold tabular-nums leading-tight ${theme.textPrimary}`}>
                      {typeof d.temp_max_f === "number" ? `${Math.round(d.temp_max_f)}°` : "--"}
                      <span className={`${theme.textSecondary} font-semibold`}>
                        /{typeof d.temp_min_f === "number" ? `${Math.round(d.temp_min_f)}°` : "--"}
                      </span>
                    </div>
                    {hasDailyPrecip && (
                      <div className="text-xs text-sky-400 font-semibold h-3.5 leading-none tabular-nums">
                        {typeof d.precip_prob === "number" && d.precip_prob >= 15 ? `${d.precip_prob}%` : ""}
                      </div>
                    )}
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
