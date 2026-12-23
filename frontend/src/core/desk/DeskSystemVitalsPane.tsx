import React from "react";
import { Cpu, HardDrive, Network, Server } from "lucide-react";
import type { SystemVitalsResponse } from "../types";
import type { DeskTheme } from "./deskThemes";
import type { DeskVitalsHistory } from "./useDeskVitals";

interface DeskSystemVitalsPaneProps {
  theme: DeskTheme;
  vitals: SystemVitalsResponse | null;
  history: DeskVitalsHistory;
  loading?: boolean;
  error?: string | null;
}

function fmtNetRate(kbps: number): string {
  if (!Number.isFinite(kbps) || kbps <= 0) return "0 Kbps";
  if (kbps >= 1000) return `${(kbps / 1000).toFixed(1)} Mbps`;
  if (kbps >= 100) return `${Math.round(kbps)} Kbps`;
  return `${kbps.toFixed(1)} Kbps`;
}

function fmtCtx(ctx: number | null | undefined): string {
  if (!ctx || ctx <= 0) return "";
  if (ctx >= 1024) return `${Math.round(ctx / 1024)}K ctx`;
  return `${ctx} ctx`;
}

function tempColorClass(tempC: number | null | undefined): string {
  if (tempC == null) return "text-slate-300";
  if (tempC >= 78) return "text-rose-400";
  if (tempC >= 60) return "text-amber-300";
  return "text-emerald-300";
}

function diskBarColor(pct: number): string {
  if (pct >= 90) return "bg-rose-500";
  if (pct >= 75) return "bg-amber-400";
  return "bg-sky-400";
}

interface MiniSparklineProps {
  values: number[];
  stroke: string;
  fill: string;
  maxValue?: number;
  secondaryValues?: number[];
  secondaryStroke?: string;
}

const MiniSparkline: React.FC<MiniSparklineProps> = ({
  values,
  stroke,
  fill,
  maxValue,
  secondaryValues,
  secondaryStroke,
}) => {
  const width = 76;
  const height = 40;
  const padY = 2;

  const combinedMax = React.useMemo(() => {
    if (maxValue && maxValue > 0) return maxValue;
    let hi = 1;
    for (const v of values) if (v > hi) hi = v;
    if (secondaryValues) for (const v of secondaryValues) if (v > hi) hi = v;
    return hi * 1.15;
  }, [maxValue, values, secondaryValues]);

  const buildPath = (series: number[]) => {
    if (series.length === 0) return { line: "", area: "" };
    const pts = series.length === 1 ? [series[0], series[0]] : series;
    const step = width / Math.max(1, pts.length - 1);
    const coords = pts.map((v, i) => {
      const clamped = Math.max(0, Math.min(combinedMax, v));
      const x = i * step;
      const y = height - padY - (clamped / combinedMax) * (height - padY * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const line = `M ${coords.join(" L ")}`;
    const area = `${line} L ${width},${height} L 0,${height} Z`;
    return { line, area };
  };

  const main = buildPath(values);
  const sec = secondaryValues && secondaryStroke ? buildPath(secondaryValues) : null;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className="w-[74px] h-[38px] shrink-0 rounded-md border border-slate-700/70 bg-slate-950/75"
    >
      <line x1="0" y1={height / 2} x2={width} y2={height / 2} stroke="rgba(148,163,184,0.14)" strokeWidth="1" />
      {main.area && <path d={main.area} fill={fill} />}
      {main.line && <path d={main.line} fill="none" stroke={stroke} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" />}
      {sec && sec.line && (
        <path
          d={sec.line}
          fill="none"
          stroke={secondaryStroke}
          strokeWidth="1.4"
          strokeDasharray="2.5 2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
};

export const DeskSystemVitalsPane: React.FC<DeskSystemVitalsPaneProps> = ({
  theme,
  vitals,
  history,
  loading = false,
  error = null,
}) => {
  if (!vitals) {
    return (
      <div className={`flex-1 min-h-0 flex items-center justify-center rounded-xl border p-4 text-center text-sm ${theme.subCardBg} ${theme.borderCls} ${theme.textMuted}`}>
        {error ? `Vitals error: ${error}` : loading ? "Sampling host telemetry..." : "Waiting for system vitals..."}
      </div>
    );
  }

  const ollama = vitals.ollama;
  const activeOllamaModel = ollama?.loaded_models?.[0] ?? null;

  return (
    <div className="flex-1 min-h-0 overflow-y-auto space-y-2 pr-0.5 select-text">
      {/* CPU */}
      <div className={`flex items-center gap-2.5 rounded-xl border px-2.5 py-2 ${theme.subCardBg} ${theme.borderCls}`}>
        <MiniSparkline values={history.cpu} stroke="#22d3ee" fill="rgba(34,211,238,0.16)" maxValue={100} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className={`text-xs font-bold uppercase tracking-wide ${theme.textSecondary}`}>CPU</span>
            {vitals.cpu.cores_logical && (
              <span className={`text-[10px] tabular-nums ${theme.textMuted}`}>{vitals.cpu.cores_logical}T</span>
            )}
          </div>
          <div className={`text-sm font-bold tabular-nums leading-tight mt-0.5 ${theme.textPrimary}`}>
            {Math.round(vitals.cpu.percent)}%
            {vitals.cpu.freq_ghz != null && (
              <span className={`ml-1.5 text-xs font-medium ${theme.textMuted}`}>
                {vitals.cpu.freq_ghz.toFixed(2)} GHz
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Memory */}
      <div className={`flex items-center gap-2.5 rounded-xl border px-2.5 py-2 ${theme.subCardBg} ${theme.borderCls}`}>
        <MiniSparkline values={history.memory} stroke="#a78bfa" fill="rgba(167,139,250,0.18)" maxValue={100} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className={`text-xs font-bold uppercase tracking-wide ${theme.textSecondary}`}>Memory</span>
            <span className={`text-[11px] font-semibold tabular-nums ${theme.textMuted}`}>
              {Math.round(vitals.memory.percent)}%
            </span>
          </div>
          <div className={`text-sm font-bold tabular-nums leading-tight mt-0.5 ${theme.textPrimary}`}>
            {vitals.memory.used_gb.toFixed(1)}
            <span className={`text-xs font-medium ${theme.textMuted}`}> / {vitals.memory.total_gb.toFixed(1)} GB</span>
          </div>
        </div>
      </div>

      {/* NVIDIA GPU (RTX 5090 only) */}
      {vitals.gpu && (
        <div className={`rounded-xl border px-2.5 py-2 space-y-1.5 ${theme.subCardBg} ${theme.borderCls}`}>
          <div className="flex items-center gap-2.5">
            <MiniSparkline values={history.gpu} stroke="#34d399" fill="rgba(52,211,153,0.18)" maxValue={100} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <span className={`inline-flex items-center gap-1 text-xs font-bold truncate ${theme.textPrimary}`}>
                  <Cpu className="w-3 h-3 text-emerald-400 shrink-0" />
                  {vitals.gpu.short_name}
                </span>
                {vitals.gpu.temp_c != null && (
                  <span className={`text-xs font-bold tabular-nums shrink-0 ${tempColorClass(vitals.gpu.temp_c)}`}>
                    {Math.round(vitals.gpu.temp_c)}°C
                  </span>
                )}
              </div>
              <div className={`text-sm font-bold tabular-nums leading-tight mt-0.5 ${theme.textPrimary}`}>
                {Math.round(vitals.gpu.util_pct)}%
                <span className={`ml-1.5 text-xs font-medium ${theme.textMuted}`}>
                  VRAM {vitals.gpu.vram_used_gb.toFixed(1)}/{vitals.gpu.vram_total_gb.toFixed(0)} GB
                  {vitals.gpu.power_w != null ? ` · ${Math.round(vitals.gpu.power_w)}W` : ""}
                </span>
              </div>
            </div>
          </div>
          <div className="h-1.5 w-full rounded-full bg-slate-950/90 overflow-hidden">
            <div
              className="h-full rounded-full bg-emerald-400 transition-all duration-300"
              style={{ width: `${Math.max(2, Math.min(100, vitals.gpu.vram_pct))}%` }}
            />
          </div>
        </div>
      )}

      {/* Ethernet */}
      {vitals.network && (
        <div className={`flex items-center gap-2.5 rounded-xl border px-2.5 py-2 ${theme.subCardBg} ${theme.borderCls}`}>
          <MiniSparkline
            values={history.netRecv}
            stroke="#f472b6"
            fill="rgba(244,114,182,0.16)"
            secondaryValues={history.netSend}
            secondaryStroke="#fbbf24"
          />
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <Network className="w-3 h-3 text-pink-400 shrink-0" />
              <span className={`text-xs font-bold truncate ${theme.textSecondary}`}>{vitals.network.name}</span>
            </div>
            <div className="flex items-center gap-2 mt-0.5 text-[11px] font-semibold tabular-nums whitespace-nowrap">
              <span className="text-amber-300">S: {fmtNetRate(vitals.network.send_kbps)}</span>
              <span className="text-pink-300">R: {fmtNetRate(vitals.network.recv_kbps)}</span>
            </div>
          </div>
        </div>
      )}

      {/* Disks */}
      {vitals.disks.length > 0 && (
        <div className={`rounded-xl border px-2.5 py-2 space-y-1.5 ${theme.subCardBg} ${theme.borderCls}`}>
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className={`inline-flex items-center gap-1 font-bold uppercase tracking-wide ${theme.textSecondary}`}>
              <HardDrive className="w-3 h-3 text-sky-400" /> Storage
            </span>
            {vitals.disk_io && vitals.disk_io.read_mb_s != null && vitals.disk_io.write_mb_s != null && (
              <span className={`font-mono text-[10px] tabular-nums ${theme.textMuted}`}>
                R {vitals.disk_io.read_mb_s.toFixed(1)} · W {vitals.disk_io.write_mb_s.toFixed(1)} MB/s
              </span>
            )}
          </div>
          <div className="space-y-1.5">
            {vitals.disks.map((d) => (
              <div key={d.mountpoint} className="space-y-0.5">
                <div className="flex items-center justify-between text-[11px] tabular-nums">
                  <span className={`font-semibold ${theme.textPrimary}`}>{d.label}</span>
                  <span className={theme.textMuted}>
                    {d.free_gb >= 1000 ? `${(d.free_gb / 1024).toFixed(1)} TB` : `${Math.round(d.free_gb)} GB`} free · {Math.round(d.percent)}%
                  </span>
                </div>
                <div className="h-1 w-full rounded-full bg-slate-950/90 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${diskBarColor(d.percent)}`}
                    style={{ width: `${Math.max(2, Math.min(100, d.percent))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Ubuntu Ollama AI Node */}
      {ollama?.enabled && (
        <div className={`rounded-xl border px-2.5 py-2 space-y-1 ${theme.subCardBg} ${theme.borderCls}`}>
          <div className="flex items-center justify-between gap-2">
            <span className={`inline-flex items-center gap-1.5 text-[11px] font-bold truncate ${theme.textSecondary}`}>
              <Server className="w-3 h-3 text-emerald-400 shrink-0" />
              <span className="truncate">Ollama · {ollama.host_label}</span>
            </span>
            <span
              className={`inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded-full border shrink-0 ${
                ollama.reachable
                  ? activeOllamaModel
                    ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                    : "bg-amber-500/15 border-amber-500/35 text-amber-200"
                  : "bg-rose-500/15 border-rose-500/35 text-rose-300"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  ollama.reachable
                    ? activeOllamaModel
                      ? "bg-emerald-400"
                      : "bg-amber-300"
                    : "bg-rose-400"
                }`}
              />
              {ollama.reachable ? (activeOllamaModel ? "Hot" : "Idle") : "Offline"}
            </span>
          </div>

          {ollama.reachable ? (
            activeOllamaModel ? (
              <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                <span className={`font-semibold truncate ${theme.textPrimary}`}>{activeOllamaModel.name}</span>
                <span className={`shrink-0 tabular-nums text-[10px] ${theme.textMuted}`}>
                  {[
                    activeOllamaModel.gpu_pct != null ? `${Math.round(activeOllamaModel.gpu_pct)}% GPU` : "",
                    fmtCtx(activeOllamaModel.context_length),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </div>
            ) : (
              <div className={`text-[11px] truncate ${theme.textMuted}`}>
                No model loaded{ollama.configured_model ? ` · Default: ${ollama.configured_model}` : ""}
              </div>
            )
          ) : (
            <div className="text-[11px] text-rose-300/90 truncate">Unreachable ({ollama.host_label})</div>
          )}
        </div>
      )}
    </div>
  );
};
