import React, { Suspense, useEffect, useState } from "react";
import {
  Cloud,
  Droplets,
  Gauge,
  MapPin,
  RefreshCw,
  Sun,
  Sunrise,
  Wind,
} from "lucide-react";
import { metisApi } from "../metis/api";
import type { MetisController } from "../metis/useMetisController";
import type { MetisMoodEngine } from "../metis/useMetisMoodEngine";
import { MetisMoodBar, MetisMoodDropdown } from "../components/MetisMoodBar";
import { MetisAstrolabeOrb, MetisPortraitStage, type MetisMood } from "./../components/MetisPresence";
import type { DeskWeatherResponse } from "../types";
import type { DeskTheme } from "./deskThemes";
import { WeatherIcon } from "./deskUtils";

const Metis3DStage = React.lazy(() =>
  import("../components/Metis3DStage").then((m) => ({ default: m.Metis3DStage }))
);

export type DeskLeftPaneMode = "metis" | "weather";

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
  paneMode: DeskLeftPaneMode;
  onChangePaneMode: (mode: DeskLeftPaneMode) => void;
  metisController: MetisController;
  weather: DeskWeatherResponse | null;
  weatherLoading: boolean;
  weatherError: string | null;
  onRefreshWeather: () => void;
  moodEngine?: MetisMoodEngine;
  onNavigateHash?: (hash: string) => void;
  onOpenDebateHash?: (hash: string) => void;
}

export const DeskClockWeatherCard: React.FC<DeskClockWeatherCardProps> = ({
  theme,
  paneMode,
  onChangePaneMode,
  metisController,
  weather,
  weatherLoading,
  weatherError,
  onRefreshWeather,
  moodEngine,
  onNavigateHash,
  onOpenDebateHash,
}) => {
  const [avatarMode, setAvatarMode] = useState<"3d" | "portrait" | "orb" | "hybrid">("3d");
  const [vrmVersion, setVrmVersion] = useState(0);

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
        .catch(() => {
          // non-fatal
        });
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

  const metisIsSpeaking =
    metisController.liveStatus === "speaking" ||
    (metisController.ttsSpeaking && metisController.activeAudioSpeaker !== "opponent");
  const opponentIsSpeaking =
    metisController.ttsSpeaking && metisController.activeAudioSpeaker === "opponent";

  const currentMood: MetisMood =
    metisIsSpeaking
      ? "speaking"
      : opponentIsSpeaking ||
        metisController.liveStatus === "listening" ||
        metisController.tabListenActive
      ? "listening"
      : metisController.chatLoading || Boolean(metisController.streamStatus)
      ? "thinking"
      : metisController.inQuietHours
      ? "sleeping"
      : "idle";

  const isOnDuty =
    metisController.wakeListening || (metisController.onDuty && metisController.wakeSupported);
  const statusLabel =
    metisIsSpeaking
      ? "Speaking"
      : opponentIsSpeaking
      ? "Listening"
      : metisController.liveStatus === "listening"
      ? "Live Mic"
      : metisController.tabListenActive
      ? "Listening"
      : metisController.chatLoading || Boolean(metisController.streamStatus)
      ? "Thinking…"
      : isOnDuty
      ? "On Duty"
      : metisController.inQuietHours
      ? "Quiet"
      : "Standby";

  const use3dAvatar = avatarMode === "3d" || avatarMode === "hybrid";

  const hourlySlots = (weather?.hourly || []).slice(0, 6);
  const dailySlots = (weather?.daily || []).slice(0, 5);
  const hasHourlyPrecip = hourlySlots.some((h) => typeof h.precip_prob === "number" && h.precip_prob >= 10);
  const hasDailyPrecip = dailySlots.some((d) => typeof d.precip_prob === "number" && d.precip_prob >= 15);

  return (
    <section
      className={`lg:col-span-3 ${theme.cardBg} border ${theme.borderCls} rounded-2xl flex flex-col min-h-0 overflow-visible`}
    >
      {/* Compact Metis | Weather Tab Bar */}
      <div className={`shrink-0 flex items-center justify-between gap-2 px-3 py-2 border-b ${theme.dividerCls} rounded-t-2xl`}>
        <div
          className={`inline-flex items-center rounded-lg p-0.5 border ${theme.borderCls} bg-black/25 gap-0.5 text-xs`}
        >
          <button
            type="button"
            onClick={() => onChangePaneMode("metis")}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-semibold transition ${
              paneMode === "metis"
                ? "bg-amber-500/20 text-amber-200"
                : `${theme.textMuted} hover:text-white`
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                currentMood === "speaking"
                  ? "bg-[#d4a853] animate-pulse"
                  : currentMood === "listening"
                  ? "bg-[#38bdf8] animate-pulse"
                  : currentMood === "thinking"
                  ? "bg-violet-400 animate-ping"
                  : currentMood === "sleeping"
                  ? "bg-slate-600"
                  : isOnDuty
                  ? "bg-cyan-400/75"
                  : "bg-emerald-400/85"
              }`}
            />
            Metis
          </button>
          <button
            type="button"
            onClick={() => onChangePaneMode("weather")}
            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md font-semibold transition ${
              paneMode === "weather"
                ? "bg-sky-500/20 text-sky-200"
                : `${theme.textMuted} hover:text-white`
            }`}
          >
            <Cloud className="w-3.5 h-3.5 text-sky-400 shrink-0" />
            Weather
            {typeof weather?.temp_f === "number" && (
              <span className="tabular-nums opacity-85">{Math.round(weather.temp_f)}°</span>
            )}
          </button>
        </div>

        {paneMode === "metis" ? (
          <div className="flex items-center gap-1.5 shrink-0">
            {moodEngine && (
              <MetisMoodDropdown engine={moodEngine} theme={theme} align="right" />
            )}
            <span
              className={`rounded-full border px-2 py-0.5 text-[10.5px] font-semibold whitespace-nowrap shrink-0 ${
                currentMood === "speaking"
                  ? "bg-amber-500/20 border-amber-500/45 text-amber-200 animate-pulse"
                  : currentMood === "listening"
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-300"
                  : currentMood === "thinking"
                  ? "bg-violet-500/20 border-violet-500/40 text-violet-200"
                  : isOnDuty
                  ? "bg-cyan-500/10 border-cyan-500/30 text-cyan-300/90"
                  : `${theme.badgeCls} ${theme.textMuted}`
              }`}
            >
              {statusLabel}
            </span>
          </div>
        ) : (
          <button
            type="button"
            onClick={onRefreshWeather}
            title="Refresh local weather"
            className={`p-1 rounded border text-xs shrink-0 ${theme.badgeCls}`}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${weatherLoading ? "animate-spin" : ""}`} />
          </button>
        )}
      </div>

      {/* Body */}
      <div className="flex-1 min-h-0 flex flex-col rounded-b-2xl overflow-hidden">
        {paneMode === "metis" ? (
          <div className="flex-1 min-h-0 flex flex-col bg-[#060a14] overflow-hidden">
          <div
            className={`relative flex-1 min-h-0 w-full overflow-hidden bg-[#060a14] transition-shadow duration-500 ${
              currentMood === "speaking"
                ? "shadow-[inset_0_0_48px_rgba(212,168,83,0.18)]"
                : currentMood === "listening"
                ? "shadow-[inset_0_0_48px_rgba(56,189,248,0.18)]"
                : currentMood === "thinking"
                ? "shadow-[inset_0_0_40px_rgba(139,92,246,0.14)]"
                : ""
            }`}
          >
            {avatarMode === "orb" ? (
              <div className="h-full w-full flex items-center justify-center">
                <MetisAstrolabeOrb
                  mood={currentMood}
                  size={168}
                  getAudioEnergy={metisController.getAudioEnergy}
                />
              </div>
            ) : use3dAvatar ? (
              <Suspense
                fallback={
                  <MetisPortraitStage
                    mood={currentMood}
                    ambientMood={moodEngine?.mood}
                    backdropMode
                    statusLabel={metisController.streamStatus || undefined}
                    getAudioEnergy={metisController.getAudioEnergy}
                    className="h-full w-full"
                  />
                }
              >
                <Metis3DStage
                  mood={currentMood}
                  ambientMood={moodEngine?.mood}
                  backdropMode
                  vrmVersion={vrmVersion}
                  statusLabel={metisController.streamStatus || undefined}
                  getAudioEnergy={metisController.getAudioEnergy}
                  activeTtsEngine={metisController.lastTtsEngine}
                  className="h-full w-full"
                />
              </Suspense>
            ) : (
              <MetisPortraitStage
                mood={currentMood}
                ambientMood={moodEngine?.mood}
                backdropMode
                statusLabel={metisController.streamStatus || undefined}
                getAudioEnergy={metisController.getAudioEnergy}
                className="h-full w-full"
              />
            )}
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-[#060a14]/65 via-transparent to-transparent" />
          </div>
          {moodEngine && (
            <MetisMoodBar
              engine={moodEngine}
              theme={theme}
              compact
              hideMoodSelector
              onNavigateHash={onNavigateHash}
              onOpenDebateHash={onOpenDebateHash}
            />
          )}
          </div>
        ) : (
          <div className="flex-1 min-h-0 overflow-y-auto p-3.5 pt-2.5 flex flex-col justify-between gap-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            <div className="flex items-center justify-between gap-2">
              <div className={`inline-flex items-center gap-1.5 text-base 2xl:text-lg font-bold uppercase tracking-wider min-w-0 ${theme.accentText}`}>
                <MapPin className="w-4 h-4 shrink-0" />
                <span className="truncate">{weather?.location_label || "Current Location"}</span>
              </div>
              {dailySlots[0] && typeof dailySlots[0].temp_max_f === "number" && (
                <span className={`text-base 2xl:text-lg font-extrabold tabular-nums shrink-0 ${theme.textPrimary}`}>
                  H {Math.round(dailySlots[0].temp_max_f)}° <span className={theme.textMuted}>·</span> L{" "}
                  {typeof dailySlots[0].temp_min_f === "number"
                    ? `${Math.round(dailySlots[0].temp_min_f)}°`
                    : "--"}
                </span>
              )}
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
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5 min-w-0">
                <WeatherIcon code={weather.weather_code} isDay={weather.is_day} className="w-12 h-12 2xl:w-14 2xl:h-14 shrink-0" />
                <div className="min-w-0">
                  <div className={`text-4xl 2xl:text-5xl font-black tabular-nums leading-none ${theme.textPrimary}`}>
                    {Math.round(weather.temp_f)}°F
                  </div>
                  <div className={`text-base 2xl:text-lg font-semibold mt-0.5 truncate ${theme.accentText}`}>{weather.condition}</div>
                </div>
              </div>

              <div className={`text-right text-sm 2xl:text-base leading-snug space-y-0.5 tabular-nums shrink-0 ${theme.textSecondary}`}>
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
            <div className={`grid grid-cols-2 gap-x-5 gap-y-2 pt-2.5 border-t ${theme.dividerCls} tabular-nums`}>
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
              <div className={`grid grid-cols-6 gap-1 pt-2.5 border-t ${theme.dividerCls} tabular-nums`}>
                {hourlySlots.map((h) => (
                  <div
                    key={h.time}
                    className="py-1 text-center space-y-0.5"
                    title={`${fmtIsoShortTime(h.time)} · ${h.condition}${typeof h.precip_prob === "number" ? ` · ${h.precip_prob}% precip` : ""}`}
                  >
                    <div className={`text-xs 2xl:text-sm font-bold ${theme.textSecondary}`}>{fmtIsoHourLabel(h.time)}</div>
                    <WeatherIcon code={h.weather_code} isDay={weather.is_day} className="w-7 h-7 mx-auto" />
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
              className={`grid gap-1 pt-2.5 border-t ${theme.dividerCls} ${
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
                    className="py-1 text-center space-y-0.5"
                    title={`${d.condition}${typeof d.precip_prob === "number" ? ` · ${d.precip_prob}% precip` : ""}${typeof d.wind_max_mph === "number" ? ` · Wind ${Math.round(d.wind_max_mph)} mph` : ""}`}
                  >
                    <div
                      className={`text-xs 2xl:text-sm font-bold uppercase ${
                        idx === 0 ? theme.accentText : theme.textSecondary
                      }`}
                    >
                      {lbl}
                    </div>
                    <WeatherIcon code={d.weather_code} className="w-8 h-8 mx-auto" />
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
        )}
      </div>
    </section>
  );
};
