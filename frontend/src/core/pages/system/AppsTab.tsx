import React from "react";
import { LayoutGrid } from "lucide-react";
import type { RegisteredAppMeta } from "../../types";

interface Props {
  registeredApps: RegisteredAppMeta[];
  enabledApps: Record<string, boolean>;
  enabledAppCount: number;
  onToggleApp: (appId: string) => void;
}

export const AppsTab: React.FC<Props> = ({
  registeredApps,
  enabledApps,
  enabledAppCount,
  onToggleApp,
}) => {
  return (
    <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <LayoutGrid className="w-4 h-4 text-indigo-400 shrink-0" />
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-100">Installed Apps</h2>
              <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-[10.5px] text-slate-300">
                {enabledAppCount} of {registeredApps.length} active
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">
              Choose which workspaces appear in the sidebar switcher
            </p>
          </div>
        </div>

        {enabledAppCount <= 1 && (
          <span className="text-[11px] text-amber-300/90">At least one app must stay enabled</span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {registeredApps.map((app) => {
          const isEnabled = enabledApps[app.id] ?? app.default_enabled;
          const locked = isEnabled && enabledAppCount <= 1;
          return (
            <div
              key={app.id}
              className={`flex items-start justify-between gap-3 p-3.5 rounded-xl border transition ${
                isEnabled
                  ? "bg-slate-950/60 border-slate-800"
                  : "bg-slate-950/25 border-slate-800/60 opacity-75"
              }`}
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-semibold text-slate-100">{app.name}</span>
                  <span className="text-[11px] text-slate-400">· {app.subtitle}</span>
                </div>
                <p className="text-xs text-slate-400 mt-1 line-clamp-2">{app.description}</p>
              </div>

              <button
                type="button"
                role="switch"
                aria-checked={isEnabled}
                disabled={locked}
                onClick={() => onToggleApp(app.id)}
                title={locked ? "At least one app must stay enabled" : isEnabled ? "Disable app" : "Enable app"}
                className={`relative mt-0.5 inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors disabled:opacity-45 disabled:cursor-not-allowed ${
                  isEnabled ? "bg-emerald-500" : "bg-slate-700"
                }`}
              >
                <span
                  className={`pointer-events-none inline-block h-4 w-4 transform rounded-full bg-white shadow transition ${
                    isEnabled ? "translate-x-4" : "translate-x-0"
                  }`}
                />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
