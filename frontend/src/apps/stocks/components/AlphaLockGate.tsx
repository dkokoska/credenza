import React, { useState } from "react";
import { Lock, Unlock } from "lucide-react";
import { coreApi, notifyAlphaLockChanged } from "../../../core/api";
import type { AlphaLockStatus, AppManifest } from "../../../core/types";

interface Props {
  otherApps: AppManifest[];
  onSwitchApp: (app: AppManifest) => void;
  onUnlocked: (status: AlphaLockStatus) => void;
}

export const AlphaLockGate: React.FC<Props> = ({
  otherApps,
  onSwitchApp,
  onUnlocked,
}) => {
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = pin.trim();
    if (!clean) {
      setError("Enter your PIN.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const st = await coreApi.unlockAlpha(clean);
      setPin("");
      notifyAlphaLockChanged(st);
      onUnlocked(st);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to unlock Alpha");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto flex items-center justify-center">
      <div className="max-w-md w-full bg-[#0d1424] border border-slate-800 rounded-2xl p-6 shadow-2xl space-y-5">
        <div className="flex flex-col items-center text-center space-y-2.5">
          <div className="w-12 h-12 rounded-2xl bg-amber-500/15 border border-amber-500/35 flex items-center justify-center text-amber-300">
            <Lock className="w-6 h-6" />
          </div>
          <h1 className="text-lg font-bold text-slate-100">Alpha is Locked</h1>
          <p className="text-xs text-slate-400 leading-relaxed">
            Enter your PIN to unlock Alpha for this browser session. Closing the browser locks it automatically.
          </p>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3">
          <input
            type="password"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            placeholder="Enter Alpha PIN"
            autoFocus
            autoComplete="off"
            className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-700 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500 text-center tracking-[0.2em]"
          />

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300 text-center">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || !pin.trim()}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 text-xs font-bold transition disabled:opacity-45"
          >
            <Unlock className="w-4 h-4" />
            {busy ? "Unlocking..." : "Unlock Alpha"}
          </button>
        </form>

        {otherApps.length > 0 && (
          <div className="pt-3 border-t border-slate-800/80 space-y-2">
            <div className="text-[11px] font-medium text-slate-500 text-center">
              Other apps are open:
            </div>
            <div className="flex flex-wrap items-center justify-center gap-1.5">
              {otherApps.slice(0, 6).map((app) => (
                <button
                  key={app.id}
                  type="button"
                  onClick={() => onSwitchApp(app)}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700/80 text-xs font-medium text-slate-300 hover:text-slate-100 transition"
                >
                  <span className="shrink-0">{app.icon}</span>
                  <span>{app.name}</span>
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </main>
  );
};
