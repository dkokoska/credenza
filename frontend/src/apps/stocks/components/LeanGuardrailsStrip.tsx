import React, { useState } from "react";
import { Loader2, ShieldAlert, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { api } from "../api";
import type { GuardrailSettings, GuardrailVerifyResponse } from "../types";

export interface GuardrailPrefs {
  maxPositionPct: number;
  minCashBufferUsd: number;
  minRr: number;
  endgameCashMonths: number;
  endgameIrmaaCliffUsd: number;
}

const GUARDRAIL_PREFS_KEY = "credenza_lean_guardrails_prefs";

const DEFAULT_GUARDRAIL_PREFS: GuardrailPrefs = {
  maxPositionPct: 15,
  minCashBufferUsd: 0,
  minRr: 1.5,
  endgameCashMonths: 24,
  endgameIrmaaCliffUsd: 212000,
};

let serverSyncTimer: number | null = null;

export function guardrailPrefsFromSettings(s: GuardrailSettings): GuardrailPrefs {
  return {
    maxPositionPct: Math.min(100, Math.max(1, s.max_position_pct)),
    minCashBufferUsd: Math.max(0, s.min_cash_buffer_usd),
    minRr: Math.max(0.5, s.min_rr),
    endgameCashMonths: Math.max(0, Math.round(s.endgame_cash_months)),
    endgameIrmaaCliffUsd: Math.max(0, s.endgame_irmaa_cliff_usd),
  };
}

export function guardrailPrefsToSettings(p: GuardrailPrefs): GuardrailSettings {
  return {
    max_position_pct: p.maxPositionPct,
    min_cash_buffer_usd: p.minCashBufferUsd,
    min_rr: p.minRr,
    endgame_cash_months: p.endgameCashMonths,
    endgame_irmaa_cliff_usd: p.endgameIrmaaCliffUsd,
  };
}

export function loadGuardrailPrefs(): GuardrailPrefs {
  try {
    const raw = window.localStorage.getItem(GUARDRAIL_PREFS_KEY);
    if (!raw) return { ...DEFAULT_GUARDRAIL_PREFS };
    const parsed = JSON.parse(raw) as Partial<GuardrailPrefs>;
    return {
      maxPositionPct:
        typeof parsed.maxPositionPct === "number" && Number.isFinite(parsed.maxPositionPct)
          ? Math.min(100, Math.max(1, parsed.maxPositionPct))
          : DEFAULT_GUARDRAIL_PREFS.maxPositionPct,
      minCashBufferUsd:
        typeof parsed.minCashBufferUsd === "number" && Number.isFinite(parsed.minCashBufferUsd)
          ? Math.max(0, parsed.minCashBufferUsd)
          : DEFAULT_GUARDRAIL_PREFS.minCashBufferUsd,
      minRr:
        typeof parsed.minRr === "number" && Number.isFinite(parsed.minRr)
          ? Math.max(0.5, parsed.minRr)
          : DEFAULT_GUARDRAIL_PREFS.minRr,
      endgameCashMonths:
        typeof parsed.endgameCashMonths === "number" && Number.isFinite(parsed.endgameCashMonths)
          ? Math.max(0, Math.round(parsed.endgameCashMonths))
          : DEFAULT_GUARDRAIL_PREFS.endgameCashMonths,
      endgameIrmaaCliffUsd:
        typeof parsed.endgameIrmaaCliffUsd === "number" && Number.isFinite(parsed.endgameIrmaaCliffUsd)
          ? Math.max(0, parsed.endgameIrmaaCliffUsd)
          : DEFAULT_GUARDRAIL_PREFS.endgameIrmaaCliffUsd,
    };
  } catch {
    return { ...DEFAULT_GUARDRAIL_PREFS };
  }
}

export function saveGuardrailPrefs(patch: Partial<GuardrailPrefs>): GuardrailPrefs {
  const next = { ...loadGuardrailPrefs(), ...patch };
  try {
    window.localStorage.setItem(GUARDRAIL_PREFS_KEY, JSON.stringify(next));
  } catch {
    // ignore storage errors
  }
  return next;
}

export async function syncGuardrailPrefsFromServer(): Promise<GuardrailPrefs> {
  try {
    const remote = await api.getGuardrailDefaults();
    return saveGuardrailPrefs(guardrailPrefsFromSettings(remote));
  } catch {
    return loadGuardrailPrefs();
  }
}

export function persistGuardrailPrefsToServer(patch: Partial<GuardrailPrefs>): void {
  const next = saveGuardrailPrefs(patch);
  if (serverSyncTimer !== null) {
    window.clearTimeout(serverSyncTimer);
  }
  serverSyncTimer = window.setTimeout(() => {
    serverSyncTimer = null;
    void api.saveGuardrailDefaults(guardrailPrefsToSettings(next)).catch(() => {
      // non-fatal
    });
  }, 450);
}

interface LeanGuardrailsStripProps {
  title?: string;
  result: GuardrailVerifyResponse | null;
  loading?: boolean;
  passSummary: string;
  metaText?: string;
  controls?: React.ReactNode;
  compact?: boolean;
}

export const LeanGuardrailsStrip: React.FC<LeanGuardrailsStripProps> = ({
  title = "Lean 4 Guardrails",
  result,
  loading = false,
  passSummary,
  metaText,
  controls,
  compact = false,
}) => {
  const [showControls, setShowControls] = useState(false);

  const isFailed = Boolean(result && !result.passed);
  const isPassed = Boolean(result && result.passed);

  const containerTone = isFailed
    ? "bg-amber-500/10 border-amber-500/40"
    : isPassed
    ? "bg-emerald-500/8 border-emerald-500/30"
    : "bg-slate-950/70 border-slate-800";

  const engineLabel =
    result?.engine === "lean4_verified"
      ? "Lean 4 Verified"
      : result
      ? "Exact-Int Fallback"
      : null;

  const engineBadgeTone =
    result?.engine === "lean4_verified"
      ? "bg-cyan-500/15 border-cyan-500/35 text-cyan-200"
      : "bg-slate-800/80 border-slate-700 text-slate-300";

  return (
    <div
      className={`rounded-xl border ${containerTone} ${
        compact ? "px-3 py-2 space-y-1.5" : "px-3.5 py-2.5 space-y-2"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {isFailed ? (
            <ShieldAlert className="w-3.5 h-3.5 text-amber-300 shrink-0" />
          ) : (
            <ShieldCheck
              className={`w-3.5 h-3.5 shrink-0 ${
                isPassed ? "text-emerald-400" : "text-slate-400"
              }`}
            />
          )}
          <span className="text-[11px] font-bold text-slate-100">{title}</span>
          {engineLabel && (
            <span
              className={`px-1.5 py-0.5 rounded border text-[9px] font-semibold tracking-wide ${engineBadgeTone}`}
            >
              {engineLabel}
            </span>
          )}
          {isFailed && (
            <span className="px-1.5 py-0.5 rounded border border-amber-500/40 bg-amber-500/15 text-[9px] font-semibold text-amber-200">
              Advisory
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          {metaText && <span className="tabular-nums">{metaText}</span>}
          {loading && <Loader2 className="w-3 h-3 animate-spin text-cyan-400" />}
          {controls && (
            <button
              type="button"
              onClick={() => setShowControls((prev) => !prev)}
              className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] transition ${
                showControls
                  ? "bg-cyan-500/15 border-cyan-500/40 text-cyan-200"
                  : "bg-slate-900/80 border-slate-700 text-slate-300 hover:text-white"
              }`}
              title="Adjust guardrail thresholds"
            >
              <SlidersHorizontal className="w-2.5 h-2.5" />
              Thresholds
            </button>
          )}
        </div>
      </div>

      {isPassed && (
        <div className="text-[11px] text-emerald-200/90 leading-snug">{passSummary}</div>
      )}

      {isFailed && result && (
        <ul className="space-y-1 text-[11px] text-amber-200 leading-snug">
          {result.violations.map((v, idx) => (
            <li key={`${v.rule}-${idx}`} className="flex flex-wrap items-center gap-1.5">
              <span>• {v.message}</span>
              <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-900/90 border border-amber-500/30 text-amber-200">
                {v.theorem_ref}
              </span>
            </li>
          ))}
        </ul>
      )}

      {!result && loading && (
        <div className="text-[11px] text-slate-400">Checking formally verified guardrails...</div>
      )}

      {showControls && controls && (
        <div className="border-t border-slate-800/80 pt-2 mt-1.5">{controls}</div>
      )}
    </div>
  );
};
