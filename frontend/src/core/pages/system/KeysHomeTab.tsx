import React, { useState } from "react";
import { Compass, Eye, EyeOff, KeyRound, Lock, Shield } from "lucide-react";
import type { AlphaLockStatus } from "../../types";

interface ApiKeyRowProps {
  label: string;
  helper: string;
  configured?: boolean;
  masked?: string;
  optionalBadge?: string;
  placeholder: string;
  value: string;
  onChange: (val: string) => void;
  clearFlag: boolean;
  onSetClearFlag: (clear: boolean) => void;
}

const ApiKeyRow: React.FC<ApiKeyRowProps> = ({
  label,
  helper,
  configured,
  masked,
  optionalBadge,
  placeholder,
  value,
  onChange,
  clearFlag,
  onSetClearFlag,
}) => {
  const [editing, setEditing] = useState(false);
  const [revealed, setRevealed] = useState(false);

  const showInput = editing || !configured || Boolean(value.trim());

  return (
    <div className="py-3.5 first:pt-0 last:pb-0 space-y-2 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-slate-200 font-medium">{label}</div>
          <div className="text-[11px] text-slate-400 mt-0.5">{helper}</div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {configured && !clearFlag ? (
            <>
              <span className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/35 text-emerald-300 text-[11px] font-medium">
                Configured ({masked || "••••"})
              </span>
              {!showInput && (
                <button
                  type="button"
                  onClick={() => setEditing(true)}
                  className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] text-slate-200 transition"
                >
                  Replace
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  onSetClearFlag(true);
                  onChange("");
                  setEditing(false);
                }}
                className="text-[11px] text-rose-400 hover:text-rose-300 underline"
              >
                Clear
              </button>
            </>
          ) : clearFlag ? (
            <span className="text-[11px] text-amber-300">
              Will clear on Save{" "}
              <button
                type="button"
                onClick={() => onSetClearFlag(false)}
                className="underline ml-1 text-slate-300 hover:text-slate-100"
              >
                Undo
              </button>
            </span>
          ) : (
            <span className="text-[11px] text-slate-500">{optionalBadge || "Not configured"}</span>
          )}
        </div>
      </div>

      {showInput && !clearFlag && (
        <div className="flex items-center gap-2">
          <div className="relative flex-1">
            <input
              type={revealed ? "text" : "password"}
              value={value}
              onChange={(e) => {
                onChange(e.target.value);
                if (clearFlag) onSetClearFlag(false);
              }}
              placeholder={configured ? "Enter a new key to replace the saved key..." : placeholder}
              className="w-full pl-3 pr-10 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
            <button
              type="button"
              onClick={() => setRevealed((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
              title={revealed ? "Hide key" : "Show key"}
            >
              {revealed ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
          {configured && (
            <button
              type="button"
              onClick={() => {
                onChange("");
                setEditing(false);
                setRevealed(false);
              }}
              className="px-2.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[11px] text-slate-300 transition shrink-0"
            >
              Cancel
            </button>
          )}
        </div>
      )}
    </div>
  );
};

interface Props {
  geminiConfigured?: boolean;
  geminiMasked?: string;
  newGeminiKey: string;
  onChangeGeminiKey: (val: string) => void;
  clearGeminiKey: boolean;
  onSetClearGeminiKey: (clear: boolean) => void;
  tmdbConfigured?: boolean;
  tmdbMasked?: string;
  newTmdbKey: string;
  onChangeTmdbKey: (val: string) => void;
  clearTmdbKey: boolean;
  onSetClearTmdbKey: (clear: boolean) => void;
  gplacesConfigured?: boolean;
  gplacesMasked?: string;
  newGplacesKey: string;
  onChangeGplacesKey: (val: string) => void;
  clearGplacesKey: boolean;
  onSetClearGplacesKey: (clear: boolean) => void;
  tmConfigured?: boolean;
  tmMasked?: string;
  newTmKey: string;
  onChangeTmKey: (val: string) => void;
  clearTmKey: boolean;
  onSetClearTmKey: (clear: boolean) => void;
  npsConfigured?: boolean;
  npsMasked?: string;
  newNpsKey: string;
  onChangeNpsKey: (val: string) => void;
  clearNpsKey: boolean;
  onSetClearNpsKey: (clear: boolean) => void;
  homeCity: string;
  onChangeHomeCity: (city: string) => void;
  homeAirport: string;
  onChangeHomeAirport: (airport: string) => void;
  alphaLock?: AlphaLockStatus | null;
  onLockAlpha?: () => void;
  onOpenPinSettings?: () => void;
}

export const KeysHomeTab: React.FC<Props> = ({
  geminiConfigured,
  geminiMasked,
  newGeminiKey,
  onChangeGeminiKey,
  clearGeminiKey,
  onSetClearGeminiKey,
  tmdbConfigured,
  tmdbMasked,
  newTmdbKey,
  onChangeTmdbKey,
  clearTmdbKey,
  onSetClearTmdbKey,
  gplacesConfigured,
  gplacesMasked,
  newGplacesKey,
  onChangeGplacesKey,
  clearGplacesKey,
  onSetClearGplacesKey,
  tmConfigured,
  tmMasked,
  newTmKey,
  onChangeTmKey,
  clearTmKey,
  onSetClearTmKey,
  npsConfigured,
  npsMasked,
  newNpsKey,
  onChangeNpsKey,
  clearNpsKey,
  onSetClearNpsKey,
  homeCity,
  onChangeHomeCity,
  homeAirport,
  onChangeHomeAirport,
  alphaLock,
  onLockAlpha,
  onOpenPinSettings,
}) => {
  return (
    <div className="space-y-4">
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2.5">
          <KeyRound className="w-4 h-4 text-cyan-400 shrink-0" />
          <div>
            <h2 className="text-sm font-semibold text-slate-100">API Keys</h2>
            <p className="text-xs text-slate-400">
              Stored strictly in local SQLite — every workspace also works keyless out of the box
            </p>
          </div>
        </div>

        <div className="divide-y divide-slate-800/80">
          <ApiKeyRow
            label="Gemini API Key (Suite-Wide Cloud AI)"
            helper="Powers cloud AI agents, Live Voice, Deep Research, and cloud fallback across all 9 apps"
            configured={geminiConfigured}
            masked={geminiMasked}
            placeholder="AQ... or AIza..."
            value={newGeminiKey}
            onChange={onChangeGeminiKey}
            clearFlag={clearGeminiKey}
            onSetClearFlag={onSetClearGeminiKey}
          />
          <ApiKeyRow
            label="TMDB API Key (Tube)"
            helper="Free personal key from themoviedb.org/settings/api unlocks 8-service US streaming filters (v3 key or v4 Bearer token)"
            configured={tmdbConfigured}
            masked={tmdbMasked}
            optionalBadge="Optional (keyless mode active)"
            placeholder="TMDB v3 API key or v4 Read Access Token..."
            value={newTmdbKey}
            onChange={onChangeTmdbKey}
            clearFlag={clearTmdbKey}
            onSetClearFlag={onSetClearTmdbKey}
          />
          <ApiKeyRow
            label="Google Places API (New) Key (Wayfinder)"
            helper="Unlocks live ratings, review counts, hours & price tiers (falls back to OpenStreetMap if blank)"
            configured={gplacesConfigured}
            masked={gplacesMasked}
            optionalBadge="Optional (OSM active)"
            placeholder="AIza... (Places API New)"
            value={newGplacesKey}
            onChange={onChangeGplacesKey}
            clearFlag={clearGplacesKey}
            onSetClearFlag={onSetClearGplacesKey}
          />
          <ApiKeyRow
            label="Ticketmaster Discovery API Key (Wayfinder)"
            helper="Adds concerts, comedy, theater & secondary sports schedules alongside keyless MLB/ESPN feeds"
            configured={tmConfigured}
            masked={tmMasked}
            optionalBadge="Optional (MLB/ESPN active)"
            placeholder="Ticketmaster Consumer Key..."
            value={newTmKey}
            onChange={onChangeTmKey}
            clearFlag={clearTmKey}
            onSetClearFlag={onSetClearTmKey}
          />
          <ApiKeyRow
            label="National Park Service (NPS) API Key (Wayfinder)"
            helper="Optional free key from nps.gov/subjects/developer for live park alerts, campgrounds & trails"
            configured={npsConfigured}
            masked={npsMasked}
            optionalBadge="Optional (park directory active)"
            placeholder="NPS Developer API Key..."
            value={newNpsKey}
            onChange={onChangeNpsKey}
            clearFlag={clearNpsKey}
            onSetClearFlag={onSetClearNpsKey}
          />
        </div>
      </div>

      {/* Home Base */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2.5">
          <Compass className="w-4 h-4 text-emerald-400 shrink-0" />
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Home Base (Wayfinder &amp; Desk)</h2>
            <p className="text-xs text-slate-400">
              Used for default Desk weather, trip drive-time estimates, and airport flight links
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div>
            <label className="block text-[11px] text-slate-300 font-medium mb-1">
              Default Home City
            </label>
            <input
              type="text"
              value={homeCity}
              onChange={(e) => onChangeHomeCity(e.target.value)}
              placeholder="e.g. Pittsburgh, PA"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-300 font-medium mb-1">
              Default Home Airport
            </label>
            <input
              type="text"
              maxLength={4}
              value={homeAirport}
              onChange={(e) => onChangeHomeAirport(e.target.value.toUpperCase())}
              placeholder="e.g. PIT"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-slate-100 placeholder:text-slate-500 font-mono uppercase focus:outline-none focus:border-cyan-500"
            />
          </div>
        </div>
      </div>

      {/* Alpha Privacy Lock */}
      {(onLockAlpha || onOpenPinSettings) && (
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-start gap-2.5 min-w-0">
            <Shield className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">Alpha Privacy Lock</h2>
                <span
                  className={`px-2 py-0.5 rounded-full text-[10.5px] font-semibold border ${
                    alphaLock?.enabled
                      ? alphaLock.unlocked
                        ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                        : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                      : "bg-slate-800 border-slate-700 text-slate-400"
                  }`}
                >
                  {alphaLock?.enabled
                    ? alphaLock.unlocked
                      ? "PIN Enabled · Unlocked"
                      : "PIN Enabled · Locked"
                    : "PIN Not Set"}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Require a PIN to access Alpha holdings, balances, and trade actions, or lock Alpha immediately.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {alphaLock?.enabled && alphaLock.unlocked && onLockAlpha && (
              <button
                type="button"
                onClick={onLockAlpha}
                title="Lock Alpha now (requires PIN to re-open)"
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 hover:bg-amber-500/25 text-amber-200 text-xs font-semibold transition"
              >
                <Lock className="w-3.5 h-3.5" />
                Lock Alpha Now
              </button>
            )}
            {onOpenPinSettings && (
              <button
                type="button"
                onClick={onOpenPinSettings}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800/80 hover:bg-slate-700 text-slate-200 text-xs font-semibold transition"
              >
                <Shield className="w-3.5 h-3.5 text-cyan-400" />
                {alphaLock?.enabled ? "Manage PIN & Trusted Devices" : "Set Alpha PIN"}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
