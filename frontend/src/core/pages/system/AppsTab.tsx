import React from "react";
import { Check, LayoutGrid, Palette } from "lucide-react";
import { APP_CATEGORIES } from "../../registry";
import { CREDENZA_THEMES, type CredenzaThemeId } from "../../themes";
import type { RegisteredAppMeta } from "../../types";

interface Props {
  registeredApps: RegisteredAppMeta[];
  enabledApps: Record<string, boolean>;
  enabledAppCount: number;
  onToggleApp: (appId: string) => void;
  uiTheme: CredenzaThemeId;
  savedUiTheme: CredenzaThemeId;
  onSelectUiTheme: (theme: CredenzaThemeId) => void;
}

export const AppsTab: React.FC<Props> = ({
  registeredApps,
  enabledApps,
  enabledAppCount,
  onToggleApp,
  uiTheme,
  savedUiTheme,
  onSelectUiTheme,
}) => {
  return (
    <div className="space-y-5">
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Palette className="w-4 h-4 text-cyan-400 shrink-0" />
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">Suite Dark Theme</h2>
                {uiTheme !== savedUiTheme && (
                  <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/40 text-[10.5px] text-amber-200">
                    Previewing · Save Changes to keep
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Applies across the main Credenza suite — Companion Dock keeps its own independent theme.
              </p>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {CREDENZA_THEMES.map((t) => {
            const active = uiTheme === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onSelectUiTheme(t.id)}
                className={`text-left flex items-center gap-3 p-3 rounded-xl border transition ${
                  active
                    ? "bg-slate-950 border-cyan-400/70 ring-1 ring-cyan-400/35"
                    : "bg-slate-950/60 border-slate-800 hover:border-slate-700"
                }`}
              >
                <div
                  className="w-11 h-9 rounded-lg border shrink-0 p-1.5 flex flex-col justify-between"
                  style={{ backgroundColor: t.previewBg, borderColor: t.previewBorder }}
                >
                  <div className="flex items-center gap-1">
                    <span
                      className="w-2 h-2 rounded-full"
                      style={{ backgroundColor: t.previewAccent }}
                    />
                    <span
                      className="h-1 flex-1 rounded"
                      style={{ backgroundColor: t.previewBorder }}
                    />
                  </div>
                  <div
                    className="h-2.5 w-full rounded-sm"
                    style={{ backgroundColor: t.previewCard }}
                  />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="text-xs font-semibold text-slate-100 truncate">
                      {t.name}
                    </span>
                    {active && <Check className="w-3.5 h-3.5 text-cyan-400 shrink-0" />}
                  </div>
                  <p className="text-[11px] text-slate-400 truncate mt-0.5">{t.description}</p>
                </div>
              </button>
            );
          })}
        </div>
      </div>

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

      <div className="space-y-5">
        {APP_CATEGORIES.map((cat) => {
          const catApps = registeredApps.filter((a) => (a.category || "home") === cat.id);
          if (catApps.length === 0) return null;
          const catActive = catApps.filter((a) => enabledApps[a.id] ?? a.default_enabled).length;
          return (
            <div key={cat.id} className="space-y-2.5">
              <div className="flex items-center justify-between border-b border-slate-800/80 pb-1.5">
                <div className="flex items-center gap-2">
                  <span className={`w-2 h-2 rounded-full ${cat.dotCls}`} />
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-300">
                    {cat.label}
                  </h3>
                </div>
                <span className="text-[11px] font-mono text-slate-500">
                  {catActive}/{catApps.length} active
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {catApps.map((app) => {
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
        })}
      </div>
      </div>
    </div>
  );
};
