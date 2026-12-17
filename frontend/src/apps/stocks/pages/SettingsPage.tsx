import React, { useEffect, useState } from "react";
import { Activity, BookOpen, CheckCircle2, History, Plus, RefreshCw, RotateCcw, Save, ShieldCheck, Sliders, X } from "lucide-react";
import { FolderTabShell } from "../../../core/components/FolderTabBar";
import { api } from "../api";
import {
  guardrailPrefsFromSettings,
  saveGuardrailPrefs,
} from "../components/LeanGuardrailsStrip";
import type {
  GuardrailSettings,
  InvestorProfileSettings,
  PillarWeights,
  ScoringChangeHistoryItem,
  ScoringOverviewResponse,
  SettingsModel,
} from "../types";

interface Props {
  onSaved: () => void;
  onSelectStock?: (symbol: string) => void;
  focusSection?: string;
  focusNonce?: number;
}

const PRESETS: Record<string, PillarWeights> = {
  "Balanced GARP": { valuation: 30, growth: 25, health: 20, technical: 25 },
  "Value Focus": { valuation: 45, growth: 15, health: 25, technical: 15 },
  "Growth & Momentum": { valuation: 15, growth: 45, health: 15, technical: 25 },
};

function fmtDateTimeShort(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function weightsMatch(a: PillarWeights, b: PillarWeights): boolean {
  return (
    Math.round(a.valuation) === Math.round(b.valuation) &&
    Math.round(a.growth) === Math.round(b.growth) &&
    Math.round(a.health) === Math.round(b.health) &&
    Math.round(a.technical) === Math.round(b.technical)
  );
}

type SettingsTab = "scoring" | "guardrails" | "playbook";

export const SettingsPage: React.FC<Props> = ({
  onSaved,
  onSelectStock,
  focusSection,
  focusNonce,
}) => {
  const [activeTab, setActiveTab] = useState<SettingsTab>("scoring");
  const [settings, setSettings] = useState<SettingsModel | null>(null);
  const [overview, setOverview] = useState<ScoringOverviewResponse | null>(null);
  const [loadedBanner, setLoadedBanner] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState(false);
  const [savingGuardrails, setSavingGuardrails] = useState(false);
  const [savedGuardrailsMsg, setSavedGuardrailsMsg] = useState(false);
  const [savingPlaybook, setSavingPlaybook] = useState(false);
  const [savedPlaybookMsg, setSavedPlaybookMsg] = useState(false);
  const [syncingMetis, setSyncingMetis] = useState(false);
  const [newRuleText, setNewRuleText] = useState("");
  const [newExclusionText, setNewExclusionText] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadSettings = () => {
    setErrorMsg(null);
    Promise.all([api.getSettings(), api.getScoringOverview(20).catch(() => null)])
      .then(([res, ov]) => {
        setSettings(res);
        if (ov) setOverview(ov);
        if (res.guardrails) {
          saveGuardrailPrefs(guardrailPrefsFromSettings(res.guardrails));
        }
      })
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : "Failed to load settings"));
  };

  useEffect(() => {
    loadSettings();
  }, []);

  useEffect(() => {
    if (focusSection === "playbook") {
      setActiveTab("playbook");
      if (settings) {
        setTimeout(() => {
          document.getElementById("investor-playbook")?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          });
        }, 60);
      }
    }
  }, [focusSection, focusNonce, settings]);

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

  const rawPlaybook = settings.investor_profile;
  const playbook: InvestorProfileSettings = {
    permanent_cash_buffer_usd: rawPlaybook?.permanent_cash_buffer_usd ?? 250000,
    max_sector_weight_pct: rawPlaybook?.max_sector_weight_pct ?? 35,
    target_beta_min: rawPlaybook?.target_beta_min ?? 0.85,
    target_beta_max: rawPlaybook?.target_beta_max ?? 1.15,
    min_upside_to_base_pct: rawPlaybook?.min_upside_to_base_pct ?? 18,
    min_asymmetry_rr: rawPlaybook?.min_asymmetry_rr ?? 1.75,
    max_holdings: rawPlaybook?.max_holdings ?? 19,
    max_core_weight_pct: rawPlaybook?.max_core_weight_pct ?? 15,
    max_swing_weight_pct: rawPlaybook?.max_swing_weight_pct ?? 6,
    min_position_weight_pct: rawPlaybook?.min_position_weight_pct ?? 2,
    cash_buffer_flexible: rawPlaybook?.cash_buffer_flexible ?? true,
    entry_pacing_style: rawPlaybook?.entry_pacing_style ?? "opportunistic_conviction",
    no_fly_exclusions: rawPlaybook?.no_fly_exclusions ?? [
      "No Chinese ADRs / high-geopolitical-delisting-risk foreign stocks",
    ],
    playbook_rules: rawPlaybook?.playbook_rules ?? [],
  };

  type PlaybookNumericKey =
    | "permanent_cash_buffer_usd"
    | "max_sector_weight_pct"
    | "target_beta_min"
    | "target_beta_max"
    | "min_upside_to_base_pct"
    | "min_asymmetry_rr"
    | "max_holdings"
    | "max_core_weight_pct"
    | "max_swing_weight_pct"
    | "min_position_weight_pct";

  const updatePlaybookField = (key: PlaybookNumericKey, val: number) => {
    setSettings({
      ...settings,
      investor_profile: { ...playbook, [key]: Number.isFinite(val) ? val : 0 },
    });
  };

  const handleAddExclusion = () => {
    const clean = newExclusionText.trim();
    if (!clean) return;
    const cur = playbook.no_fly_exclusions ?? [];
    if (cur.some((x) => x.toLowerCase() === clean.toLowerCase())) {
      setNewExclusionText("");
      return;
    }
    setSettings({
      ...settings,
      investor_profile: {
        ...playbook,
        no_fly_exclusions: [...cur, clean],
      },
    });
    setNewExclusionText("");
  };

  const handleRemoveExclusion = (idx: number) => {
    setSettings({
      ...settings,
      investor_profile: {
        ...playbook,
        no_fly_exclusions: (playbook.no_fly_exclusions ?? []).filter((_, i) => i !== idx),
      },
    });
  };

  const handleAddPlaybookRule = () => {
    const clean = newRuleText.trim();
    if (!clean) return;
    setSettings({
      ...settings,
      investor_profile: {
        ...playbook,
        playbook_rules: [...playbook.playbook_rules, clean],
      },
    });
    setNewRuleText("");
  };

  const handleRemovePlaybookRule = (idx: number) => {
    setSettings({
      ...settings,
      investor_profile: {
        ...playbook,
        playbook_rules: playbook.playbook_rules.filter((_, i) => i !== idx),
      },
    });
  };

  const handleSavePlaybook = async () => {
    setSavingPlaybook(true);
    setSavedPlaybookMsg(false);
    setErrorMsg(null);
    try {
      const updated = await api.saveInvestorPlaybook(playbook);
      setSettings((prev) => (prev ? { ...prev, investor_profile: updated } : prev));
      setSavedPlaybookMsg(true);
      onSaved();
      setTimeout(() => setSavedPlaybookMsg(false), 3000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save Investor Playbook");
    } finally {
      setSavingPlaybook(false);
    }
  };

  const handleSyncMetisRules = async () => {
    setSyncingMetis(true);
    setErrorMsg(null);
    try {
      const updated = await api.importMetisPlaybookRules();
      setSettings((prev) => (prev ? { ...prev, investor_profile: updated } : prev));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to sync rules from Metis");
    } finally {
      setSyncingMetis(false);
    }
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
      setLoadedBanner(null);
      if (updated.guardrails) {
        saveGuardrailPrefs(guardrailPrefsFromSettings(updated.guardrails));
      }
      api
        .getScoringOverview(20)
        .then((ov) => setOverview(ov))
        .catch(() => {
          // non-fatal overview refresh
        });
      setSavedMsg(true);
      onSaved();
      setTimeout(() => setSavedMsg(false), 3000);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save settings");
    } finally {
      setSaving(false);
    }
  };

  const handleLoadHistoryItem = (item: ScoringChangeHistoryItem) => {
    setSettings({
      ...settings,
      weights: { ...item.weights },
      thresholds: { ...item.thresholds },
      refresh_interval_minutes: item.refresh_interval_minutes,
    });
    setLoadedBanner(
      `Loaded ${item.preset_label} settings from ${fmtDateTimeShort(item.changed_at)} — click Save Settings & Rescore Watchlist to apply.`
    );
  };

  const liveSnapshot = overview?.current;
  const liveWeights = liveSnapshot?.weights;
  const liveThresholds = liveSnapshot?.thresholds;
  const isDirty = Boolean(
    liveWeights &&
      liveThresholds &&
      (!weightsMatch(settings.weights, liveWeights) ||
        Math.round(settings.thresholds.strong_buy) !== Math.round(liveThresholds.strong_buy) ||
        Math.round(settings.thresholds.buy) !== Math.round(liveThresholds.buy) ||
        Math.round(settings.thresholds.hold) !== Math.round(liveThresholds.hold) ||
        settings.refresh_interval_minutes !== (liveSnapshot?.refresh_interval_minutes ?? settings.refresh_interval_minutes))
  );

  const tierTotal = liveSnapshot
    ? (liveSnapshot.tier_counts["Strong Buy"] ?? 0) +
      (liveSnapshot.tier_counts["Buy"] ?? 0) +
      (liveSnapshot.tier_counts["Hold / Watch"] ?? 0) +
      (liveSnapshot.tier_counts["Caution"] ?? 0)
    : 0;

  return (
    <div className="max-w-4xl space-y-5">
      <FolderTabShell
        ariaLabel="Scoring Settings sections"
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as SettingsTab)}
        tabs={[
          {
            id: "scoring",
            label: "Scoring & Weights",
            icon: <Sliders className="w-3.5 h-3.5" />,
            badge: liveSnapshot ? (
              <span className="px-1.5 py-0.5 rounded bg-slate-950/80 text-[10px] text-slate-300 tabular-nums">
                {liveSnapshot.scored_count} scored
              </span>
            ) : undefined,
            dotColor: isDirty ? "amber" : undefined,
            dotTitle: isDirty ? "Unsaved weight/threshold changes" : undefined,
          },
          {
            id: "guardrails",
            label: "Guardrails",
            icon: <ShieldCheck className="w-3.5 h-3.5" />,
          },
          {
            id: "playbook",
            label: "Investor Playbook",
            icon: <BookOpen className="w-3.5 h-3.5" />,
          },
        ]}
      />

      {errorMsg && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/35 text-xs text-rose-300">
          {errorMsg}
        </div>
      )}

      {activeTab === "scoring" && (
      <div className="space-y-6">
      {liveSnapshot && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 flex-wrap">
              <Activity className="w-4 h-4 text-emerald-400" />
              <h2 className="text-base font-semibold text-slate-100">Currently Scored Universe</h2>
              <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-[11px] font-semibold text-cyan-300">
                {liveSnapshot.preset_label}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 tabular-nums">
              {liveSnapshot.scored_count} / {liveSnapshot.total_tracked} scored
              {liveSnapshot.avg_score != null ? ` · Avg ${liveSnapshot.avg_score.toFixed(1)}` : ""}
              {liveSnapshot.last_scored_at ? ` · Updated ${fmtDateTimeShort(liveSnapshot.last_scored_at)}` : ""}
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-950/70 border border-slate-800/90 text-[11px] text-slate-300 font-mono tabular-nums">
            <span>
              Live Weights:{" "}
              <strong className="text-cyan-300">
                Val {Math.round(liveSnapshot.weights.valuation)}% · Growth {Math.round(liveSnapshot.weights.growth)}% ·
                Health {Math.round(liveSnapshot.weights.health)}% · Tech {Math.round(liveSnapshot.weights.technical)}%
              </strong>
            </span>
            <span className="text-slate-400">
              SB ≥ {Math.round(liveSnapshot.thresholds.strong_buy)} · Buy ≥{" "}
              {Math.round(liveSnapshot.thresholds.buy)} · Hold ≥ {Math.round(liveSnapshot.thresholds.hold)}
            </span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            {(
              [
                {
                  tier: "Strong Buy",
                  cls: "border-emerald-500/35 bg-emerald-500/10 text-emerald-300",
                },
                {
                  tier: "Buy",
                  cls: "border-cyan-500/35 bg-cyan-500/10 text-cyan-300",
                },
                {
                  tier: "Hold / Watch",
                  cls: "border-amber-500/35 bg-amber-500/10 text-amber-300",
                },
                {
                  tier: "Caution",
                  cls: "border-rose-500/35 bg-rose-500/10 text-rose-300",
                },
              ] as const
            ).map(({ tier, cls }) => {
              const cnt = liveSnapshot.tier_counts[tier] ?? 0;
              const pct = tierTotal > 0 ? Math.round((cnt / tierTotal) * 100) : 0;
              return (
                <div key={tier} className={`px-3 py-2 rounded-lg border ${cls} flex items-baseline justify-between gap-2`}>
                  <span className="text-[11px] font-medium truncate">{tier}</span>
                  <span className="font-bold tabular-nums">
                    {cnt} <span className="text-[10px] opacity-70 font-normal">({pct}%)</span>
                  </span>
                </div>
              );
            })}
          </div>

          {tierTotal > 0 && (
            <div className="h-1.5 w-full rounded-full overflow-hidden bg-slate-950 flex">
              {(
                [
                  { tier: "Strong Buy", bar: "bg-emerald-400" },
                  { tier: "Buy", bar: "bg-cyan-400" },
                  { tier: "Hold / Watch", bar: "bg-amber-400" },
                  { tier: "Caution", bar: "bg-rose-400" },
                ] as const
              ).map(({ tier, bar }) => {
                const cnt = liveSnapshot.tier_counts[tier] ?? 0;
                if (cnt <= 0) return null;
                return (
                  <div
                    key={tier}
                    className={bar}
                    style={{ width: `${(cnt / tierTotal) * 100}%` }}
                    title={`${tier}: ${cnt}`}
                  />
                );
              })}
            </div>
          )}

          {liveSnapshot.top_stocks.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
              <span className="text-slate-400 mr-1">Top Scored:</span>
              {liveSnapshot.top_stocks.map((st) => (
                <button
                  key={st.symbol}
                  type="button"
                  onClick={() => onSelectStock?.(st.symbol)}
                  title={`${st.name || st.symbol} — ${st.signal_tier} (${st.composite_score.toFixed(1)})`}
                  className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-slate-950 border border-slate-800 hover:border-cyan-500/45 text-slate-200 font-mono transition"
                >
                  <span className="font-bold text-cyan-300">{st.symbol}</span>
                  <span className="tabular-nums text-emerald-300 font-semibold">
                    {st.composite_score.toFixed(1)}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {loadedBanner && (
        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-200 flex items-center justify-between gap-3">
          <span>{loadedBanner}</span>
          <button
            type="button"
            onClick={() => setLoadedBanner(null)}
            className="text-[11px] text-amber-300 hover:underline shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sliders className="w-4 h-4 text-cyan-400" />
            <h2 className="text-base font-semibold text-slate-100">Quantitative Pillar Weights</h2>
          </div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(PRESETS).map(([name, w]) => {
              const activePreset = weightsMatch(settings.weights, w);
              return (
                <button
                  key={name}
                  type="button"
                  onClick={() => {
                    setSettings({ ...settings, weights: w });
                    setLoadedBanner(null);
                  }}
                  className={`px-2.5 py-1 rounded-md text-xs border transition ${
                    activePreset
                      ? "bg-cyan-500/15 border-cyan-500/50 text-cyan-200 font-semibold"
                      : "bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700"
                  }`}
                >
                  {name}
                </button>
              );
            })}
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
          ).map((row) => {
            const liveVal = liveWeights ? Math.round(liveWeights[row.key]) : null;
            const draftVal = Math.round(settings.weights[row.key]);
            const changedFromLive = liveVal !== null && liveVal !== draftVal;
            return (
              <div key={row.key} className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-300">{row.label}</span>
                  <span className="flex items-center gap-2">
                    {changedFromLive && (
                      <span className="text-[10.5px] text-amber-300/90 tabular-nums">
                        (live: {liveVal}%)
                      </span>
                    )}
                    <span className="font-bold tabular-nums text-cyan-300">
                      {settings.weights[row.key]}%
                    </span>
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
            );
          })}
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
        <div className="flex flex-wrap items-center gap-3 pt-2">
          <button
            onClick={handleSave}
            disabled={saving}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {saving ? "Saving & Rescoring..." : "Save Settings & Rescore Watchlist"}
          </button>

          {isDirty && !saving && (
            <span className="text-[11px] text-amber-300 font-medium">
              Unsaved scoring edits pending
            </span>
          )}

          {savedMsg && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
              <CheckCircle2 className="w-4 h-4" /> Saved &amp; rescored!
            </span>
          )}
        </div>
      </div>

      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-cyan-400" />
            <h2 className="text-base font-semibold text-slate-100">Recent Scoring Changes</h2>
          </div>
          {overview && (
            <span className="text-[11px] text-slate-400">
              {overview.history.length === 0
                ? "No changes recorded yet"
                : `${overview.history.length} recent save${overview.history.length === 1 ? "" : "s"}`}
            </span>
          )}
        </div>

        {!overview || overview.history.length === 0 ? (
          <div className="text-xs text-slate-400 py-2">
            Each time you click <strong className="text-slate-200">Save Settings &amp; Rescore Watchlist</strong>, the parameter diff and resulting Strong Buy / Buy counts are logged here so you can compare runs or load a prior profile in one click.
          </div>
        ) : (
          <div className="divide-y divide-slate-800/80 max-h-80 overflow-y-auto pr-1">
            {overview.history.map((item) => {
              const sb = item.tier_counts["Strong Buy"] ?? 0;
              const buy = item.tier_counts["Buy"] ?? 0;
              const hold = item.tier_counts["Hold / Watch"] ?? 0;
              const caut = item.tier_counts["Caution"] ?? 0;
              return (
                <div key={item.id} className="py-2.5 first:pt-1 last:pb-1 space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <span className="font-mono text-[11px] text-slate-400 shrink-0">
                        {fmtDateTimeShort(item.changed_at)}
                      </span>
                      <span className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[10.5px] font-semibold text-cyan-300 shrink-0">
                        {item.preset_label}
                      </span>
                      <span className="text-slate-200 font-medium truncate">
                        {item.summary}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleLoadHistoryItem(item)}
                      title="Load these weights and thresholds into the editor"
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-700 bg-slate-950 hover:border-cyan-500/50 hover:text-cyan-200 text-[11px] text-slate-300 transition shrink-0"
                    >
                      <RotateCcw className="w-3 h-3" />
                      <span>Load</span>
                    </button>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono tabular-nums text-slate-400">
                    <span>
                      {Math.round(item.weights.valuation)}/{Math.round(item.weights.growth)}/
                      {Math.round(item.weights.health)}/{Math.round(item.weights.technical)} · SB ≥{" "}
                      {Math.round(item.thresholds.strong_buy)} · Buy ≥{" "}
                      {Math.round(item.thresholds.buy)} · Hold ≥ {Math.round(item.thresholds.hold)}
                    </span>
                    <span>
                      <span className="text-emerald-300">{sb} SB</span> ·{" "}
                      <span className="text-cyan-300">{buy} Buy</span> ·{" "}
                      <span className="text-amber-300">{hold} Hold</span> ·{" "}
                      <span className="text-rose-300">{caut} Caut</span>
                      {item.avg_score != null ? ` · Avg ${item.avg_score.toFixed(1)}` : ""}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      </div>
      )}

      {activeTab === "guardrails" && (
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
      )}

      {/* Investor Playbook & Style */}
      {activeTab === "playbook" && (
      <div
        id="investor-playbook"
        className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-cyan-400" />
              <h2 className="text-base font-semibold text-slate-100">
                Investor Playbook & Personal Style
              </h2>
            </div>
            <p className="text-xs text-slate-400">
              Separates your Opportunistic Barbell safety reserve from deployable equity cash, enforces sector/beta & buy hurdles, and syncs personal rules across Alpha AI & Metis.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void handleSyncMetisRules()}
            disabled={syncingMetis}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 font-medium disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${syncingMetis ? "animate-spin text-cyan-400" : ""}`} />
            {syncingMetis ? "Syncing..." : "Sync from Metis"}
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <label className="space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-slate-300 font-medium">Target Cash Reserve ($)</span>
              <label className="inline-flex items-center gap-1 text-[10.5px] text-slate-400 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={playbook.cash_buffer_flexible ?? true}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      investor_profile: { ...playbook, cash_buffer_flexible: e.target.checked },
                    })
                  }
                  className="rounded border-slate-600 bg-slate-950 text-cyan-500"
                />
                Soft target
              </label>
            </div>
            <input
              type="number"
              step="5000"
              min={0}
              value={playbook.permanent_cash_buffer_usd}
              onChange={(e) =>
                updatePlaybookField("permanent_cash_buffer_usd", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">
              {(playbook.cash_buffer_flexible ?? true)
                ? "Soft target for patient deployment; flexible for strong dislocations."
                : "Hard untouched reserve; equity sizing uses Cash − Buffer."}
            </span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Max Sector Weight (%)</span>
            <input
              type="number"
              step="1"
              min={5}
              max={100}
              value={playbook.max_sector_weight_pct}
              onChange={(e) =>
                updatePlaybookField("max_sector_weight_pct", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">
              Flags Portfolio, Alerts &amp; Metis when breached.
            </span>
          </label>
          <div className="space-y-1">
            <span className="text-slate-300 block font-medium">Target Portfolio Beta</span>
            <div className="grid grid-cols-2 gap-2">
              <input
                type="number"
                step="0.05"
                min={0.1}
                max={3.0}
                value={playbook.target_beta_min}
                onChange={(e) =>
                  updatePlaybookField("target_beta_min", Number(e.target.value))
                }
                aria-label="Target beta min"
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
              />
              <input
                type="number"
                step="0.05"
                min={0.2}
                max={3.5}
                value={playbook.target_beta_max}
                onChange={(e) =>
                  updatePlaybookField("target_beta_max", Number(e.target.value))
                }
                aria-label="Target beta max"
                className="w-full px-2.5 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
              />
            </div>
            <span className="text-[10px] text-slate-500 block">Min / Max comfort band</span>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Max Holdings Cap</span>
            <input
              type="number"
              step="1"
              min={3}
              max={100}
              value={playbook.max_holdings ?? 19}
              onChange={(e) =>
                updatePlaybookField("max_holdings", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">
              Triggers One-In / One-Out near cap.
            </span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Max Core Pos (%)</span>
            <input
              type="number"
              step="0.5"
              min={2}
              max={50}
              value={playbook.max_core_weight_pct ?? 15}
              onChange={(e) =>
                updatePlaybookField("max_core_weight_pct", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">Single Core winner limit.</span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Max Swing / Turn (%)</span>
            <input
              type="number"
              step="0.5"
              min={1}
              max={35}
              value={playbook.max_swing_weight_pct ?? 6}
              onChange={(e) =>
                updatePlaybookField("max_swing_weight_pct", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">Swing &amp; Turnaround ceiling.</span>
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Min Pos Floor (%)</span>
            <input
              type="number"
              step="0.5"
              min={0}
              max={15}
              value={playbook.min_position_weight_pct ?? 2}
              onChange={(e) =>
                updatePlaybookField("min_position_weight_pct", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
            <span className="text-[10px] text-slate-500 block">Scale up or consolidate below.</span>
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Min Buy Hurdle — Upside to Base PT (%)</span>
            <input
              type="number"
              step="1"
              min={0}
              max={200}
              value={playbook.min_upside_to_base_pct}
              onChange={(e) =>
                updatePlaybookField("min_upside_to_base_pct", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Min Buy Hurdle — Asymmetry R/R (x)</span>
            <input
              type="number"
              step="0.25"
              min={0.5}
              max={15}
              value={playbook.min_asymmetry_rr}
              onChange={(e) =>
                updatePlaybookField("min_asymmetry_rr", Number(e.target.value))
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 tabular-nums"
            />
          </label>
          <label className="space-y-1">
            <span className="text-slate-300 block font-medium">Entry &amp; Profit Pacing</span>
            <select
              value={playbook.entry_pacing_style ?? "opportunistic_conviction"}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  investor_profile: { ...playbook, entry_pacing_style: e.target.value },
                })
              }
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100"
            >
              <option value="opportunistic_conviction">Opportunistic Full-Conviction</option>
              <option value="staggered_earnings_aware">Staggered &amp; Earnings-Aware</option>
              <option value="defensive_strict">Strict Defensive</option>
            </select>
          </label>
        </div>

        {/* Hard No-Fly Exclusions */}
        <div className="space-y-2 pt-1">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-200 font-semibold">
              Hard No-Fly Exclusions ({(playbook.no_fly_exclusions ?? []).length})
            </span>
            <span className="text-[11px] text-slate-400">
              Automatic skips across Antechamber Ranker &amp; Portfolio Audit
            </span>
          </div>
          {(playbook.no_fly_exclusions ?? []).length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {(playbook.no_fly_exclusions ?? []).map((ex, idx) => (
                <span
                  key={`${idx}-${ex.slice(0, 16)}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-500/12 border border-rose-500/35 text-[11px] text-rose-200"
                >
                  <span>{ex}</span>
                  <button
                    type="button"
                    onClick={() => handleRemoveExclusion(idx)}
                    title="Remove exclusion"
                    className="text-rose-300/80 hover:text-rose-100"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </span>
              ))}
            </div>
          )}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={newExclusionText}
              onChange={(e) => setNewExclusionText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleAddExclusion();
                }
              }}
              placeholder="Add exclusion (e.g. No leveraged ETFs, No negative-FCF companies)..."
              className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-rose-500/60"
            />
            <button
              type="button"
              onClick={handleAddExclusion}
              disabled={!newExclusionText.trim()}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 font-medium disabled:opacity-40"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Skip
            </button>
          </div>
        </div>

        {/* Keep Me Honest Playbook Rules */}
        <div className="space-y-2 pt-1">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-200 font-semibold">
              Keep Me Honest — Personal Playbook Rules ({playbook.playbook_rules.length})
            </span>
            <span className="text-[11px] text-slate-400">
              Injected into Morning Brief, Stock Memos, Pre-Buy Ranker & Metis Stress-Tests
            </span>
          </div>

          {playbook.playbook_rules.length > 0 && (
            <div className="space-y-1.5">
              {playbook.playbook_rules.map((rule, idx) => (
                <div
                  key={`${idx}-${rule.slice(0, 20)}`}
                  className="flex items-start justify-between gap-2 px-3 py-2 rounded-lg bg-slate-950/75 border border-slate-800 text-xs text-slate-200"
                >
                  <span className="leading-relaxed">
                    <span className="text-cyan-400 font-mono mr-1.5">{idx + 1}.</span>
                    {rule}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleRemovePlaybookRule(idx)}
                    title="Remove rule"
                    className="p-0.5 rounded text-slate-500 hover:text-rose-400 shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="flex items-center gap-2">
            <input
              type="text"
              value={newRuleText}
              onChange={(e) => setNewRuleText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  handleAddPlaybookRule();
                }
              }}
              placeholder="Add personal rule (e.g. Challenge chasing extended breakouts >5% above entry)..."
              className="flex-1 px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={handleAddPlaybookRule}
              disabled={!newRuleText.trim()}
              className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs text-slate-200 font-medium disabled:opacity-40"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Rule
            </button>
          </div>
        </div>

        <div className="flex items-center gap-3 pt-1">
          <button
            type="button"
            onClick={() => void handleSavePlaybook()}
            disabled={savingPlaybook}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-semibold disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            {savingPlaybook ? "Saving..." : "Save Playbook & Sync AI"}
          </button>

          {savedPlaybookMsg && (
            <span className="inline-flex items-center gap-1 text-xs text-emerald-400 font-medium">
              <CheckCircle2 className="w-4 h-4" /> Investor Playbook saved!
            </span>
          )}
        </div>
      </div>
      )}
    </div>
  );
};
