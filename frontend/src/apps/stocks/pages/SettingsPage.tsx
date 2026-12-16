import React, { useEffect, useState } from "react";
import { CheckCircle2, Save, ShieldCheck, Sliders } from "lucide-react";
import { api } from "../api";
import {
  guardrailPrefsFromSettings,
  saveGuardrailPrefs,
} from "../components/LeanGuardrailsStrip";
import type { GuardrailSettings, PillarWeights, SettingsModel } from "../types";

interface Props {
  onSaved: () => void;
}

const PRESETS: Record<string, PillarWeights> = {
  "Balanced GARP": { valuation: 30, growth: 25, health: 20, technical: 25 },
  "Value Focus": { valuation: 45, growth: 15, health: 25, technical: 15 },
  "Growth & Momentum": { valuation: 15, growth: 45, health: 15, technical: 25 },
};

export const SettingsPage: React.FC<Props> = ({ onSaved }) => {
  const [settings, setSettings] = useState<SettingsModel | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(false);
  const [savingGuardrails, setSavingGuardrails] = useState(false);
  const [savedGuardrailsMsg, setSavedGuardrailsMsg] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadSettings = () => {
    setErrorMsg(null);
    api
      .getSettings()
      .then((res) => {
        setSettings(res);
        if (res.guardrails) {
          saveGuardrailPrefs(guardrailPrefsFromSettings(res.guardrails));
        }
      })
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : "Failed to load settings"));
  };

  useEffect(() => {
    loadSettings();
  }, []);

  if (!settings) {
    if (errorMsg) {
      return (
        <div className="max-w-xl py-8 space-y-3">
          <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
            {errorMsg}
          </div>
          <button
            type="button"
            onClick={loadSettings}
            className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 font-medium"
          >
            Retry
          </button>
        </div>
      );
    }
    return <div className="py-10 text-center text-sm text-slate-400">Loading settings...</div>;
  }

  const totalWeight =
    settings.weights.valuation +
    settings.weights.growth +
    settings.weights.health +
    settings.weights.technical;

  const updateWeight = (key: keyof PillarWeights, val: number) => {
    setSettings({
      ...settings,
      weights: { ...settings.weights, [key]: val },
    });
  };

  const gr: GuardrailSettings = settings.guardrails ?? {
    max_position_pct: 15,
    min_cash_buffer_usd: 0,
    min_rr: 1.5,
    endgame_cash_months: 24,
    endgame_irmaa_cliff_usd: 212000,
  };

  const updateGuardrail = <K extends keyof GuardrailSettings>(key: K, val: number) => {
    setSettings({
      ...settings,
      guardrails: { ...gr, [key]: Number.isFinite(val) ? val : 0 },
    });
  };

  const handleSaveGuardrails = async () => {
    setSavingGuardrails(true);
    setSavedGuardrailsMsg(false);
    setErrorMsg(null);
    try {
      const updated = await api.saveGuardrailDefaults(gr);
      setSettings((prev) => (prev ? { ...prev, guardrails: updated } : prev));
      saveGuardrailPrefs(guardrailPrefsFromSettings(updated));
      setSavedGuardrailsMsg(true);
      setTimeout(() => setSavedGuardrailsMsg(false), 3000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save guardrail defaults");
    } finally {
      setSavingGuardrails(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setSavedMsg(false);
    setErrorMsg(null);
    try {
      // Normalize weights to 100 before saving
      const sum = totalWeight > 0 ? totalWeight : 100;
      const normalized: SettingsModel = {
        thresholds: settings.thresholds,
        refresh_interval_minutes: settings.refresh_interval_minutes,
        guardrails: gr,
        weights: {
          valuation: Math.round((settings.weights.valuation / sum) * 100),
          growth: Math.round((settings.weights.growth / sum) * 100),
          health: Math.round((settings.weights.health / sum) * 100),
          technical: Math.round((settings.weights.technical / sum) * 100),
        },
      };
      const updated = await api.saveSettings(normalized);
      setSettings(updated);
      if (updated.guardrails) {
        saveGuardrailPrefs(guardrailPrefsFromSettings(updated.guardrails));
      }
      setSavedMsg(true);
      onSaved();
      setTimeout(() => setSavedMsg(false), 3000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {errorMsg}
        </div>
      )}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sliders className="w-4 h-4 text-cyan-400" />
            <h2 className="text-base font-semibold text-slate-100">Quantitative Pillar Weights</h2>
          </div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(PRESETS).map(([name, w]) => (
              <button
                key={name}
                onClick={() => setSettings({ ...settings, weights: w })}
                className="px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
              >
                {name}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-4 pt-2">
          {(
            [
              { key: "valuation", label: "Valuation (PEG, Fwd P/E, P/CF, Yield vs 4Y)" },
              { key: "growth", label: "Growth & Momentum (EPS/Rev/EBITDA Gr, Beats, 3M/3Y)" },
              { key: "health", label: "Financial Health (Debt/FCF, LT Debt/Cap, Cash, Beta, Short %)" },
              { key: "technical", label: "Technical Entry (RSI-14, 52W Pullback, SMA 50/200, MACD)" },
            ] as const
          ).map((row) => (
            <div key={row.key} className="space-y-1">
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">{row.label}</span>
                <span className="font-bold tabular-nums text-cyan-300">
                  {settings.weights[row.key]}%
                </span>
              </div>
              <input
                type="range"
                min={0}
                max={100}
                value={settings.weights[row.key]}
                onChange={(e) => updateWeight(row.key, Number(e.target.value))}
                className="w-full accent-cyan-400"
              />
            </div>
          ))}
        </div>

        <div className="text-xs text-slate-400">
          Raw sum: <span className="font-semibold text-slate-200">{totalWeight}%</span>{" "}
          (auto-normalized to 100% on save)
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <h2 className="text-base font-semibold text-slate-100">
          Signal Thresholds & Auto-Refresh
        </h2>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <label className="space-y-1">
            <span className="text-emerald-300 block font-medium">Strong Buy Threshold</span>
            <input
              type="number"
              value={settings.thresholds.strong_buy}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  thresholds: { ...settings.thresholds, strong_buy: Number(e.target.value) },
                })
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-cyan-300 block font-medium">Buy Threshold</span>
            <input
              type="number"
              value={settings.thresholds.buy}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  thresholds: { ...settings.thresholds, buy: Number(e.target.value) },
                })
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
          <label className="space-y-1">
            <span className="text-amber-300 block font-medium">Hold / Watch Threshold</span>
            <input
              type="number"
              value={settings.thresholds.hold}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  thresholds: { ...settings.thresholds, hold: Number(e.target.value) },
                })
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs pt-2">
          <label className="space-y-1">
            <span className="text-slate-300 block">Full Technicals &amp; Rescore Interval (minutes)</span>
            <input
              type="number"
              min={1}
              value={settings.refresh_interval_minutes}
              onChange={(e) =>
                setSettings({ ...settings, refresh_interval_minutes: Math.max(1, Number(e.target.value)) })
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            />
            <span className="text-[11px] text-slate-400 block pt-0.5">
              Synced with System Settings (1Y technicals &amp; scores). Fast Work-Hours ticker refresh is configured in System Settings.
            </span>
          </label>
        </div>
        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {saving ? "Saving & Rescoring..." : "Save Settings & Rescore Watchlist"}
          </button>

          {savedMsg && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
              <CheckCircle2 className="w-4 h-4" /> Saved!
            </span>
          )}
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
            <h2 className="text-base font-semibold text-slate-100">
              Lean 4 Guardrail Defaults
            </h2>
          </div>
          <p className="text-xs text-slate-400">
            Saved in SQLite and shared across Portfolio trades, Pre-Buy promotions, Endgame checks, and Metis stress tests.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Max Position Weight (%)</span>
            <input
              type="number"
              step="0.5"
              min={1}
              max={100}
              value={gr.max_position_pct}
              onChange={(e) => updateGuardrail("max_position_pct", Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Min Cash Buffer ($)</span>
            <input
              type="number"
              step="500"
              min={0}
              value={gr.min_cash_buffer_usd}
              onChange={(e) => updateGuardrail("min_cash_buffer_usd", Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Min Trade Plan R/R (x)</span>
            <input
              type="number"
              step="0.25"
              min={0.5}
              max={20}
              value={gr.min_rr}
              onChange={(e) => updateGuardrail("min_rr", Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Endgame Min Cash Buffer (months)</span>
            <input
              type="number"
              step="1"
              min={0}
              max={120}
              value={gr.endgame_cash_months}
              onChange={(e) => updateGuardrail("endgame_cash_months", Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Endgame MFJ IRMAA Cliff ($/yr)</span>
            <input
              type="number"
              step="1000"
              min={0}
              value={gr.endgame_irmaa_cliff_usd}
              onChange={(e) => updateGuardrail("endgame_irmaa_cliff_usd", Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
        </div>

        <div className="flex items-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => void handleSaveGuardrails()}
            disabled={savingGuardrails}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {savingGuardrails ? "Saving..." : "Save Guardrail Defaults"}
          </button>

          {savedGuardrailsMsg && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
              <CheckCircle2 className="w-4 h-4" /> Guardrail defaults saved!
            </span>
          )}
        </div>
      </div>
    </div>
  );
};
